import contextlib
import io
import os
import signal
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable, Generator
from pathlib import Path
from typing import cast, final
from unittest import mock

import pytest

from ffman.errors import FfmanError
from ffman.media import run as run_module
from ffman.media.paths import partial_output
from ffman.media.run import (
    SIGNALS,
    Interrupted,
    Runner,
    cores,
    ffmpeg_args,
    first_line,
    install_signal_handlers,
    note,
    put,
)
from tests.support.processes import marked
from tests.support.terminal import Terminal


def test_ffmpeg_args_below_the_cap_unchanged() -> None:
    args = ["-i", "a.mkv", "-c:v", "ffv1", "o.mkv"]
    assert ffmpeg_args(args, 15) == args


def test_ffmpeg_args_past_the_cap() -> None:
    # bash's ffargs, cross-checked on 35 cases (1, 8, 15, 16, 31 cores)
    assert ffmpeg_args(["-i", "a.mkv", "-c:v", "ffv1", "o.mkv"], 32) == [
        "-filter_threads", "33", "-filter_complex_threads", "33",
        "-threads", "33", "-i", "a.mkv", "-c:v", "ffv1", "-threads", "33", "o.mkv",
    ]  # fmt: skip
    assert ffmpeg_args(["-i", "a", "-c:v", "libx264", "o.mp4"], 16) == [
        "-filter_threads", "17", "-filter_complex_threads", "17",
        "-threads", "17", "-i", "a", "-c:v", "libx264", "o.mp4",
    ]  # fmt: skip


def test_cores_is_nprocs_with_openmp(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("OMP_NUM_THREADS", "7")
    assert cores() == 7
    monkeypatch.setenv("OMP_THREAD_LIMIT", "3")
    assert cores() == 3


def test_cores_without_nproc_counts_as_python_does(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("PATH", "/nonexistent")
    monkeypatch.setattr(
        os, "process_cpu_count", lambda: 4
    )  # PYTHON_CPU_COUNT is read at startup alone
    assert cores() == 4
    assert (
        capsys.readouterr().err == "ffman: nproc not found: 4 processors, as Python counts them\n"
    )


def test_cores_without_any_count_is_one(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("PATH", "/nonexistent")
    monkeypatch.setattr(os, "process_cpu_count", lambda: None)
    assert cores() == 1
    assert capsys.readouterr().err == "ffman: nproc not found: 1 processor, as Python counts them\n"


def test_cores_when_nproc_fails(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    _ = (tmp_path / "nproc").write_text("#!/bin/sh\necho 4\nexit 1\n")
    (tmp_path / "nproc").chmod(0o755)
    monkeypatch.setenv("PATH", str(tmp_path))
    monkeypatch.setattr(os, "process_cpu_count", lambda: 2)
    assert cores() == 2
    assert (
        capsys.readouterr().err
        == "ffman: nproc gave no count: 2 processors, as Python counts them\n"
    )


def test_a_runner_counts_on_first_use_alone(monkeypatch: pytest.MonkeyPatch) -> None:
    asked: list[int] = []

    def counted() -> int:
        asked.append(1)
        return 6

    monkeypatch.setattr(run_module, "cores", counted)
    with Runner(dry_run=True) as runner:
        assert asked == []  # a job running no ffmpeg never asks, never notes
        assert (runner.cores, runner.cores, asked) == (6, 6, [1])  # once


def test_workdir_is_made_once_and_removed(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TMPDIR", str(tmp_path))
    with Runner(dry_run=False, cores=1) as runner:
        workdir = runner.workdir
        assert workdir.parent == tmp_path
        assert workdir.name.startswith("ffman.")
        assert runner.workdir == workdir
        _ = (workdir / "x").write_text("x")
        assert runner.cores == 1  # as given: nproc not asked
    assert not workdir.exists()
    with runner:
        assert runner.workdir != workdir  # another job's: its own
        runner.workdir.rmdir()  # gone before the end: no crash


def test_an_unsafe_tmpdir_falls_back_to_tmp(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    unsafe = tmp_path / "with space"
    unsafe.mkdir()
    monkeypatch.setenv("TMPDIR", str(unsafe))
    with Runner(dry_run=False, cores=1) as runner:
        assert runner.workdir.parent == Path("/tmp")  # noqa: S108 -- the fallback under test


def test_dry_run_prints_what_writes_and_runs_what_reads(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    made = tmp_path / "made"
    with Runner(dry_run=True, cores=1) as runner:
        assert runner.run(["touch", str(made)]) == 0
        assert runner.capture(["echo", "read"]).stdout == "read\n"
    assert not made.exists()
    assert capsys.readouterr().out == f"touch {made}\n"


@pytest.mark.parametrize(("terminal", "printed"), [(True, "\\x1b"), (False, "\x1b")])
def test_a_dry_runs_command_to_a_terminal_escapes_its_control_characters(
    monkeypatch: pytest.MonkeyPatch,
    terminal: bool,
    printed: str,
) -> None:
    """To a terminal, as ``note`` writes them; to a pipe, the exact command a script reads."""
    stdout = Terminal() if terminal else io.StringIO()
    monkeypatch.setattr(sys, "stdout", stdout)
    with Runner(dry_run=True, cores=1) as runner:
        assert runner.run(["touch", "a\x1b[31m.mkv"]) == 0
    assert stdout.getvalue() == f"touch 'a{printed}[31m.mkv'\n"


def test_a_line_to_a_terminal_is_written_as_a_note_is(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """A control character, and a name's byte not UTF-8 (``os.fsdecode``'s), escaped alike."""
    terminal = Terminal()
    monkeypatch.setattr(sys, "stdout", terminal)
    put("a\udc9bb\x1b")
    note("a\udc9bb\x1b")
    assert terminal.getvalue() == "a\\udc9bb\\x1b\n"
    assert capsys.readouterr().err == f"ffman: {terminal.getvalue()}"


def test_ffmpeg_command_and_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    with Runner(dry_run=True, cores=1) as runner:
        runner.ffmpeg(["-i", "in put.mkv", "o.mkv"])
    assert capsys.readouterr().out == (
        "ffmpeg -hide_banner -nostdin -loglevel error -stats -y -i 'in put.mkv' o.mkv\n"
    )
    fake = tmp_path / "ffmpeg"
    _ = fake.write_text("#!/bin/sh\nexit 1\n")
    fake.chmod(0o755)
    monkeypatch.setenv("PATH", f"{tmp_path}:{os.environ['PATH']}")
    with (
        Runner(dry_run=False, cores=1) as runner,
        pytest.raises(FfmanError, match=r"^ffmpeg failed \(its message is above\)$"),
    ):
        runner.ffmpeg(["-i", "x"])


def test_interrupted_status() -> None:
    assert Interrupted(signal.SIGINT).status == 130
    assert Interrupted(signal.SIGTERM).status == 143
    assert Interrupted(signal.SIGHUP).status == 129


# Real processes, real signals: a job holding a work directory and a partial,
# running a process tree (a leader and a background grandchild in its group).
JOB = """
import pathlib, sys
try:  # measured here too; coverage's .pth would do it, but Nix puts it on PYTHONPATH, not a site dir
    import coverage
except ImportError:
    pass
else:
    coverage.process_startup()
from ffman.media.paths import partial_output
from ffman.media.run import Interrupted, Runner, install_signal_handlers
install_signal_handlers()
try:
    with Runner(dry_run=False, cores=1) as runner, partial_output(pathlib.Path(sys.argv[1])) as partial:
        print(runner.workdir, partial, flush=True)
        runner.run(["sh", "-c", sys.argv[2]])
except Interrupted as stop:
    sys.exit(stop.status)
"""


def gone_within(marker: str, seconds: float) -> bool:
    """Whether the tree's live processes (a zombie keeps no arguments) end within ``seconds``."""
    deadline = time.monotonic() + seconds
    while marked(marker, program="sleep ") and time.monotonic() < deadline:
        time.sleep(0.05)
    return not marked(marker, program="sleep ")


@pytest.fixture
def heard() -> Generator[None]:
    """No signal ignored: a suite run by ``nohup`` ignores SIGHUP, one behind a script's ``&`` SIGINT."""
    deaf = [sig for sig in SIGNALS if signal.getsignal(sig) == signal.SIG_IGN]
    for sig in deaf:
        _ = signal.signal(sig, signal.SIG_DFL)
    yield
    for sig in deaf:
        _ = signal.signal(sig, signal.SIG_IGN)


@pytest.mark.usefixtures("heard")
@pytest.mark.parametrize(
    ("sig", "status", "tree", "honours_term"),
    [
        (signal.SIGTERM, 143, "sleep {m} & exec sleep {m}", True),
        (signal.SIGINT, 130, "sleep {m} & exec sleep {m}", True),
        (signal.SIGHUP, 129, "sleep {m} & exec sleep {m}", True),
        (signal.SIGTERM, 143, "trap '' TERM; sleep {m} & sleep {m}; wait", False),
    ],
)
@pytest.mark.heavy
def test_a_signal_stops_the_tree_and_cleans_up(
    tmp_path: Path, sig: int, status: int, tree: str, honours_term: bool
) -> None:
    marker = f"{600 + os.getpid()}.{sig}{len(tree)}"
    with subprocess.Popen(  # noqa: S603 -- the test's own interpreter and script
        [sys.executable, "-c", JOB, str(tmp_path / "out.mkv"), tree.format(m=marker)],
        stdout=subprocess.PIPE,
        text=True,
    ) as job:  # closes its pipe and waits: unclosed, a ResourceWarning
        try:
            assert job.stdout is not None
            # basedpyright reads Any here, ty str
            line = cast("str", job.stdout.readline())  # ty: ignore[redundant-cast]
            workdir, partial = map(Path, line.split())
            deadline = time.monotonic() + 5
            while len(marked(marker, program="sleep ")) < 2 and time.monotonic() < deadline:
                time.sleep(0.05)
            assert len(marked(marker, program="sleep ")) == 2, "the tree did not start"
            start = time.monotonic()
            job.send_signal(sig)
            # TERM reaches the whole group at once; a tree ignoring it lives until the KILL,
            # after bash's 10 polls of 0.3 s. (ffman's exit also waits, within those 3 s, for
            # PID 1 to reap the orphans' zombies: measured, not assumed; so did bash's kill -0.)
            # 2 s parts the two with a second each side -- the KILL comes no sooner than 3 s
            # (each poll sleeps at least its 0.3 s) -- where 1 s failed a TERM on a loaded macOS
            # builder (nix.yml #11, at 6b6dbb0; #8 to #10, the same code, passed)
            assert gone_within(marker, 2.0) is honours_term
            assert job.wait(timeout=10) == status
            elapsed = time.monotonic() - start
            # 3 s of polls, and room for a loaded builder (macOS CI's took 4.009 s)
            assert elapsed <= 6.0, elapsed
            if not honours_term:
                assert elapsed >= 2.8, elapsed
            assert marked(marker) == []  # the job is gone: anything left is a leak
            assert not workdir.exists()
            assert not partial.exists()
            assert not (tmp_path / "out.mkv").exists()
        finally:  # a failed check fails here, not after the tree's 600 s: nothing outlives it
            for pid in marked(marker):
                with contextlib.suppress(ProcessLookupError):  # gone since the listing
                    os.kill(pid, signal.SIGKILL)
            job.kill()


def test_a_stop_survives_macos_refusing_a_group_of_zombies(monkeypatch: pytest.MonkeyPatch) -> None:
    # macOS's killpg gives EPERM where Linux signals a zombie; here every call does. The tool
    # signals ffman (this process) once it is surely waited on, then exits: the stop that
    # follows polls a group that killpg refuses, and still ends in Interrupted
    def refused(_group: int, _sig: int) -> None:
        raise PermissionError(1, "Operation not permitted")

    monkeypatch.setattr(os, "killpg", refused)
    monkeypatch.setattr(run_module, "_POLL_SECONDS", 0.01)
    previous = {sig: signal.getsignal(sig) for sig in SIGNALS}
    try:
        install_signal_handlers()
        # its own: a default one would end the tests, not fail one
        assert signal.getsignal(signal.SIGTERM) != previous[signal.SIGTERM]
        with Runner(dry_run=False, cores=1) as runner, pytest.raises(Interrupted) as stop:
            _ = runner.run(["sh", "-c", "sleep 0.2; kill -TERM $PPID"])
        assert stop.value.status == 143
    finally:
        for sig, handler in previous.items():
            if handler is not None:
                _ = signal.signal(sig, handler)


def test_the_first_signal_resets_the_handlers() -> None:
    previous = {sig: signal.signal(sig, signal.SIG_DFL) for sig in SIGNALS}
    try:
        install_signal_handlers()
        # its own, seen before one is raised: a default SIGHUP would end the tests, not fail one
        assert all(signal.getsignal(sig) != signal.SIG_DFL for sig in SIGNALS)
        with pytest.raises(Interrupted) as stop:
            _ = signal.raise_signal(signal.SIGHUP)
        assert stop.value.status == 129
        # a second signal now acts at once, as after bash's `trap -`
        assert all(signal.getsignal(sig) == signal.SIG_DFL for sig in SIGNALS)
    finally:
        for sig, handler in previous.items():
            if handler is not None:
                _ = signal.signal(sig, handler)


def test_a_signal_ignored_stays_ignored() -> None:
    """``nohup``'s SIGHUP: ffman ended by one, its job lost."""
    previous = {sig: signal.signal(sig, signal.SIG_DFL) for sig in SIGNALS}
    try:
        _ = signal.signal(signal.SIGHUP, signal.SIG_IGN)
        install_signal_handlers()
        _ = signal.raise_signal(signal.SIGHUP)  # nothing
        with pytest.raises(Interrupted):
            _ = signal.raise_signal(signal.SIGTERM)
        assert signal.getsignal(signal.SIGHUP) == signal.SIG_IGN  # past another's too
        assert signal.getsignal(signal.SIGINT) == signal.SIG_DFL
    finally:
        for sig, handler in previous.items():
            if handler is not None:
                _ = signal.signal(sig, handler)


@pytest.fixture
def handled(heard: None) -> Generator[None]:
    """ffman's handlers in place, the tests' own after."""
    assert heard is None  # a fixture for what it does first
    previous = {sig: signal.getsignal(sig) for sig in SIGNALS}
    install_signal_handlers()
    yield
    for sig, handler in previous.items():
        _ = signal.signal(sig, handler)


@pytest.mark.usefixtures("handled")
def test_a_signal_while_a_tool_starts_stops_it(monkeypatch: pytest.MonkeyPatch) -> None:
    """Raised at once, it left the tool running, its handle not yet returned (macOS CI, 2026-12)."""
    tree = Tree(0, zombies=False)

    def started(*_args: object, **_kwargs: object) -> Tree:
        _ = signal.raise_signal(signal.SIGTERM)
        return tree

    monkeypatch.setattr(subprocess, "Popen", started)
    monkeypatch.setattr(os, "killpg", tree.killpg)
    with Runner(dry_run=False, cores=1) as runner, pytest.raises(Interrupted) as stop:
        _ = runner.run(["tool"])
    assert stop.value.status == 143
    assert tree.calls[0] == ("signal", signal.SIGTERM)
    assert tree.calls[-1] == ("wait", tree.pid)
    install_signal_handlers()  # the next is held no more
    with pytest.raises(Interrupted) as stop:
        _ = signal.raise_signal(signal.SIGINT)
    assert stop.value.status == 130


@pytest.mark.usefixtures("handled")
def test_a_signal_while_a_tool_fails_to_start_is_the_end(monkeypatch: pytest.MonkeyPatch) -> None:
    def absent(*_args: object, **_kwargs: object) -> None:
        _ = signal.raise_signal(signal.SIGHUP)
        raise FileNotFoundError

    monkeypatch.setattr(subprocess, "Popen", absent)
    with Runner(dry_run=False, cores=1) as runner, pytest.raises(Interrupted) as stop:
        _ = runner.run(["tool"])
    assert stop.value.status == 129


def test_a_partial_that_cannot_be_made_is_its_own_error(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(tempfile, "mkstemp", mock.Mock(side_effect=PermissionError("no")))
    with pytest.raises(PermissionError, match="no"), partial_output(tmp_path / "o.mkv"):
        pytest.fail("the job went on")


@pytest.mark.usefixtures("handled")
@pytest.mark.parametrize("made", ["mkdtemp", "mkstemp"])
def test_a_signal_while_a_file_is_made_leaves_none(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, made: str
) -> None:
    monkeypatch.setenv("TMPDIR", str(tmp_path))
    make = cast("Callable[..., object]", getattr(tempfile, made))

    def interrupted(**given: object) -> object:
        path = make(**given)
        _ = signal.raise_signal(signal.SIGTERM)
        return path

    def job() -> None:
        with Runner(dry_run=False, cores=1) as runner, partial_output(tmp_path / "o.mkv"):
            _ = runner.workdir
            pytest.fail("the job went on")

    monkeypatch.setattr(tempfile, made, interrupted)
    with pytest.raises(Interrupted):
        job()
    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize(
    ("stderr", "line"),
    [("\n  one \ntwo\n", "one"), ("", "ffmpeg failed"), (" \n", "ffmpeg failed")],
)
def test_why_ffmpeg_failed_is_its_first_line_that_says_anything(stderr: str, line: str) -> None:
    assert first_line(stderr) == line


def test_capture_survives_bytes_that_are_not_utf8() -> None:
    with Runner(dry_run=False, cores=1) as runner:
        assert runner.capture(["printf", r"a\377b"]).stdout == "a\ufffdb"  # as jq: U+FFFD


def test_a_tool_s_process(capfd: pytest.CaptureFixture[str]) -> None:
    """No terminal to read, a group of its own to be stopped by, its text UTF-8 in any locale."""
    argv = ["printf", "a"]
    with (
        mock.patch.object(subprocess, "Popen", wraps=subprocess.Popen) as popen,
        Runner(dry_run=False, cores=1) as runner,
    ):
        done = runner.capture(argv)
        given = cast("dict[str, object]", popen.call_args.kwargs)
        assert (cast("list[str]", done.args), done.returncode) == (argv, 0)
        assert (done.stdout, done.stderr, capfd.readouterr().out) == ("a", "", "")
        assert (given["stdin"], given["process_group"], given["encoding"]) == (
            subprocess.DEVNULL,
            0,
            "utf-8",
        )
        assert runner.run(argv) == 0
        assert capfd.readouterr().out == "a"  # the terminal's


@final
class Tree:
    """A tool's process group, stood in for: how it is stopped, call by call."""

    def __init__(self, polls: int, *, zombies: bool) -> None:
        self.pid, self.polls, self.calls = 4242, polls, list[tuple[str, int]]()
        self.zombies = zombies

    def communicate(self) -> None:
        raise Interrupted(signal.SIGTERM)

    def poll(self) -> None:
        self.calls.append(("poll", self.pid))

    def wait(self) -> None:
        self.calls.append(("wait", self.pid))

    def killpg(self, group: int, sig: int) -> None:
        assert group == self.pid
        self.calls.append(("signal", int(sig)))
        if sig != signal.SIGTERM:
            self.polls -= 1
            if self.polls < 0:
                raise ProcessLookupError
        if self.zombies:
            raise PermissionError


@pytest.mark.parametrize("zombies", [False, True])  # macOS refuses a group of them: still there
@pytest.mark.parametrize(("lives", "asked"), [(2, 3), (99, 10)])
def test_a_tree_is_termed_polled_and_killed(
    monkeypatch: pytest.MonkeyPatch, lives: int, asked: int, zombies: bool
) -> None:
    """TERM; 0 (is any of it there?) until none is, 10 times at most, its leader reaped each
    time; KILL, for a group that outlived them, and none left a zombie."""
    tree = Tree(lives, zombies=zombies)

    def started(*_args: object, **_kwargs: object) -> Tree:
        return tree

    monkeypatch.setattr(subprocess, "Popen", started)
    monkeypatch.setattr(os, "killpg", tree.killpg)
    monkeypatch.setattr(run_module, "_POLL_SECONDS", 0)
    with Runner(dry_run=False, cores=1) as runner, pytest.raises(Interrupted) as stop:
        _ = runner.run(["tool"])
    assert stop.value.args == (signal.SIGTERM,)
    assert tree.calls == [
        ("signal", signal.SIGTERM),
        *[("poll", tree.pid), ("signal", 0)] * asked,
        ("signal", signal.SIGKILL),
        ("wait", tree.pid),
    ]
