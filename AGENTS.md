# Working on ffsuite

The workspace (uv's, its root no project of its own) of three packages under `packages/`:
ffman, the command line, and its libraries ffmeta and subverter. Read ffman's
[`README.md`](packages/ffman/README.md) for what it does, the spec
([`ffman-spec.md`](docs/ffman-spec.md)) for the command
line's contract, and [`docs/decisions.md`](docs/decisions.md) for
why each behaviour is what it is -- each row names the module it lives in.
The agent skills for the formats ffman reads and writes -- cue sheets,
ffmetadata, Vorbis comments, SubRip, WebVTT, ASS, LRC, the whisper tools' transcripts --, the
mappings between them and the effects (`vfx-*`) are in
[`.agents/skills/`](.agents/skills/README.md), with their rules; ffmeta's tests
read them as oracles.

## Layout

| Path                                                           | What                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                           |
| -------------------------------------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `packages/ffman/src/ffman/cli.py`, `options.py`, `__main__.py` | the command line: the option registry and its parser; the entry, Windows refused first                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                         |
| `packages/ffman/src/ffman/jobs/`                               | `convert/`: one module a flow, chosen by `dispatch.py`; the effects' `passes.py`, the `render.py`, the `output.py` they share; what flows share (`subtitles.py`, `tagging.py`, `covers.py`, `cuesheet.py`, `fonts.py`); `carried.py` the folders the package carries (fonts, presets); `options.py` validates the command line. `meta/`: `ffman meta` -- its options, its run, the IO it shares with convert. `text.py`: a text file written, metadata's or subtitles'                                                                                                                                                                                                                                                                                                                                                                                                                                                                                         |
| `packages/ffman/src/ffman/plan/`                               | the pure decisions: the flow, the outputs, the streams, YouTube; sizes (`geometry.py`), encoders (`encode.py`); what a job asks (`request.py`)                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                 |
| `packages/ffman/src/ffman/effects/`                            | the effects: the registry (`__init__.py`), one module an effect, their stages (`stages.py`)                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                    |
| `packages/ffman/src/ffman/subs/`                               | transcripts in (`ingest.py`, through subverter's readers; `normalize.py`), placement (`layout.py`), ASS and SRT out                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                            |
| `packages/ffmeta/src/ffmeta/`                                  | ffmeta, its own package: metadata files (ffmetadata, Vorbis comments, cue sheets): their one model (`model.py`: tags as written, exact times, a cue's disc); one module a format (`ffmetadata.py`, `vorbis.py`, `cue.py`), `convert.py` between them, `fields.py` the one table both map by, `files.py` a file's format by its name, `edit.py` `meta`'s edits, `chapters.py` its chapters, `time.py` its one time syntax; `_errors.py` its refusal, `_values.py` its rounding                                                                                                                                                                                                                                                                                                                                                                                                                                                                                  |
| `packages/subverter/src/subverter/`                            | subverter, its own package: transcripts read into one model, and written from it -- `readers/` one module a format (`cues.py`: the cue blocks SubRip and WebVTT share, each grammar its own; `utf8.py`: a character joined across texts; `words.py`: the words a text's own marks time), `transcript.py` the types, `script.py` an ASS's lines as libass reads them (ffman's burn's too), `styled/` each markup read into one form (runs, their looks, a place; `css.py`: a WebVTT's `STYLE`; `colours.py`), `writers/` one module a format or kind (`parts.py`: what each is given, the notes of what it cannot hold; `words.py`: a cue's words where its text holds them), `markup.py` how its texts are marked up (`Markup`), their tags (`untagged`, `unclosed`), character references (`decoded`) and a SubRip's text as ffmpeg and libass draw it (`drawn`); `_errors.py` its refusal, `shown` and a note's count (`counted`), `_values.py` its rounding |
| `packages/ffman/src/ffman/graph/`                              | filtergraphs, as data: the model, the resize, light, GIF; what the source holds (`source.py`), an AVIF's or a HEIC's tiles and alpha put together (`still.py`), a script over a transparent one (`script.py`), the sizes they read (`sizes.py`)                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                |
| `packages/ffman/src/ffman/media/`                              | ffprobe's JSON (`probe.py`), a FLAC's Vorbis comments and whether it holds a cue sheet (`flac.py`), an AVIF's or a HEIC's picture by its boxes (`heif.py`) and by its streams (`still.py`), running tools (`run.py`), paths (`paths.py`: file URLs, the partial file)                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                          |
| `packages/ffman/src/ffman/errors.py`, `values.py`              | what all may use: the one error (the notes that led to it, told first) and `PROG`, `REFUSALS` (ffman's and its libraries': each worded `ffman: error:`), a refusal at a file's line, input quoted (`shown`), a message's control characters escaped (`escaped`), value checks                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                  |
| `packages/ffman/tests/`                                        | ffman's unit and property tests; `suite/`, the bash suites ported (ids `S…`: run.sh's, `M…`: matrix.sh's); `test_workspace.py`, the outcome harness and the mutation gate (`mutation/`), the repository's own; `recorded/`, what ffman writes held whole (`test_recorded.py`)                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                  |
| `packages/ffman/tests/support/`                                | ffman's shared measures (numpy), media helpers, Hypothesis strategies                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                          |
| `packages/{ffmeta,subverter}/tests/`                           | each library's own tests, no package (`--import-mode=importlib`): ffmeta's with `ffmeta_support` (strategies, examples, its oracles' tools) and the pinned-tool fixtures; subverter's with `subverter_support` (files of every source at random, the recorded conversions: `recorded/`); `test_imports.py` in each: itself and the standard library alone. One run from the root takes all three trees; each sdist runs its own                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                |
| `flake.nix`, `nix/`                                            | the flake (Linux, Apple silicon): the packages (`packages.nix`: the runtime, the wrapper), the images (`image.nix`, Linux's: `image` FDK's ffmpeg, never published; `image-free` nixpkgs', `image.yml`'s), the checks (`checks.nix`; `installed.sh`, the installed binary's), the dev shell (`shell.nix`)                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                      |
| `justfile` `cog.toml` `dprint.json` `.pre-commit-config.yaml`  | the tooling (CONTRIBUTING.md): the checks and the release as recipes; Conventional Commits and the packages' tags; their changelogs, `cliff.toml` (git-cliff's); Markdown and TOML formatting; the hooks                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                       |
| `.github/`                                                     | the workflows, each from its source (csan's, imi's); `package-tag.sh`, a package's tag read as its package (publish's); Dependabot (GitHub Actions alone); the issue and pull request templates                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                |
| `docs/`                                                        | the spec, `decisions.md` (a row a behaviour), `upgrading.md` (a nixpkgs bump's re-checks), the port's records (`ffman-python.md`, the plan; `ffman-phase6.md`; `ffman-from-bash.md`)                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                           |

## The checks

`nix develop` gives the toolchain at the flake's pin -- uv on nixpkgs' Python 3.15, the default (its own
downloads off), ruff, basedpyright, nixfmt, nixf-diagnose, deadnix, shellcheck, just, dprint, cocogitto, pre-commit --
and ffman's runtime. In it, `uv sync --locked` once: the dev group, pinned to the
same nixpkgs' versions, so a uv run's verdict is Nix's (basedpyright resolves numpy's stubs, and
numpy 2.4's and 2.5's differ; ruff's `ALL` grows with each release). Then:

```sh
just ruff-checks   # lint and format
just vulture       # dead code: src only, [tool.vulture]
just static        # types: basedpyright and ty
just pytest        # the suite but the matrix, covered: line and branch, 95% the floor
just matrix        # the matrix, in parallel
just mutation      # mutmut over each package (below), from nothing
just checks        # all of these, the lock, dprint, cog, pip-audit and, last, `just nix`
```

Each recipe's command is in the `justfile`. `pre-commit install` adds the hooks: ruff, dprint
and the lock before a commit, and its message conventional (`cog.toml`).

On NixOS, the wheels' executables (ruff, ty, basedpyright's node) need `programs.nix-ld.enable`,
and numpy's libraries the dev shell's `LD_LIBRARY_PATH`: run the checks in it. Without Nix,
`uv sync --locked` gives the same tools, and ffmpeg and the runtime are the host's (the tests that
run ffmpeg and metaflac ask for ffmpeg 9 or later and the pin's metaflac 1.5; `-m "not ffmpeg"`
leaves each out, the conftests marking every test that takes either fixture). `nix fmt` formats the Nix files.

`nix flake check` (`just nix`) runs the same, each on Python 3.14 and 3.15 (pytest against the
installed packages): `tests-*`, `matrix-*`, `types-*`, `vulture-*`, and `installed-*` -- the built
binary through its wrapper alone (`nix/installed.sh`), which nothing else reaches: the suite calls
`main()` in-process; `lint` once (ruff, nixfmt, nixf-diagnose, `deadnix -L`, shellcheck: no interpreter); `pins`, every pin in
the dependency groups, and uv's `required-version`, this nixpkgs' version -- Dependabot moves none
of them. At a nixpkgs bump,
the tools' behaviour ffman holds to, re-checked: [`docs/upgrading.md`](docs/upgrading.md).

GitHub runs them too (`.github/workflows/`): `checks.yml`, the dev group's tools on 3.14 and 3.15
without ffmpeg (`-m "not ffmpeg and not slow"`) and `uv lock --check`; `nix.yml`, `nix
flake check` built on x86_64 and aarch64 Linux and Apple silicon and evaluated for all three at
once, and on a pull request the outcome report against its base; `security.yml`, pip-audit over the
lock, daily; on a package's tag (`ffmeta-v0.2.0`), `publish.yml`: the package built once, then PyPI
through Trusted Publishing and its GitHub release, of the same files; on ffman's, `image.yml` too:
`image-free` to GHCR. `just release` cuts that tag, the package's `CHANGELOG.md` written by
git-cliff (CONTRIBUTING.md). The commit messages and the Markdown and TOML formatting:
`style-check-cocogitto.yml`, `style-check-dprint.yml`; a pull request's new actions,
`dependency-review.yml`; auto-merge for Dependabot's patch and minor updates,
`dependabot-automerge.yml`. Weekly, `just mutation`: `mutation.yml`.

## The outcome report

What ffman does, recorded, so a change shows exactly what it changes (phase 6's
proof: [`ffman-phase6.md`](docs/ffman-phase6.md)). In the dev
shell, from `packages/ffman`:

```sh
uv run python -m tests.outcome compare HEAD   # HEAD's src and this tree's: identical, same graph, or changed
```

It runs a fixed corpus (`packages/ffman/tests/outcome/corpus.py`: 707 cases, every flow, effect,
transcript and refusal) under `--dry-run` and records each case's exit status,
stdout (the commands), stderr (notes, refusals) and work files (the ASS and SRT
ffman writes) -- not pixels, which are the suite's. "Same graph": a filtergraph
whose text differs where ffmpeg reads it the same. Exit 3 on any change, each
one's diff printed; `report SRC OUT` and `diff OLD NEW` are its halves. A pull request's job
(`nix.yml`) then passes, with a warning and the changed cases in its summary: red, the report
itself failed. It fails (exit 1), never records, when it cannot vouch for a case: a work directory printed
but not captured, a capture that fails, a `src` without its `pyproject.toml`, a path it cannot
name (beyond `[A-Za-z0-9._/-]`: a checkout's `ffsuite (1)`).
Its burns measure their lines by ffman's own fonts, copied from `ffman/fonts`:
the same on every machine.

Its reach, measured (coverage over every case): 96% of `src`, at 341 cases (phase 6, §7) --
the corpus has grown since: measure it again. The rest is what
`--dry-run` cannot reach -- real writes and partial files, signals and process
groups, a tool that fails, an ffmpeg without an encoder, ffprobe's non-JSON --
internal invariants, and the camcorder's clock fallback (a case there would
read the clock). Each case runs under `python -S`: the commit's own code and
`pyproject.toml`, never an installed ffman. A new path ffman gains needs a case:
measure again when the corpus or the code changes. A branch within one line (a
conditional expression) is invisible to coverage: find its cases by their output.

## Mutation testing

Coverage says a line ran; a mutant says a test would see it change. `just mutation` (one package:
`just mutation ffmeta`) runs mutmut over each package's `src`, its configuration in the package's
`pyproject.toml`, and judges what survives
([`tests/mutation`](packages/ffman/tests/mutation/judge.py)): **every mutant is killed, or
equivalent**. Equivalent -- no input tells it from its source -- is one of three kinds, by rule
(`cast`'s type, `zip`'s `strict=True`, a codec's name in another case), or an entry of the package's
list (`tests/mutation/equivalent/<package>.toml`): its function, its line before and after, and
why. Exit 1 on any other survivor, on a mutant no test reaches, and on an entry gone stale.

A survivor, in order: a test that fails on it, worked from the rule, not from a run; else simpler
code, where the source decides nothing by it; only then an entry. Never a pragma: it blinds its
whole line, unseen. ffman's run needs the dev shell (its ffmpeg) and takes the quick tests alone:
not `tests/suite`, nor a test marked `heavy` -- so what a constant or an argument does is asserted
where it is made, not by its pixels alone. mutmut mutates no module's top level and no decorated
function but a lone `staticmethod` or `classmethod`: what stands there (a property, a context
manager) is held by its tests and coverage alone. No test module calls a mutated function as it
loads (a parametrize's value, a constant): mutmut's forced failure would leave the module half
loaded, and every mutant its tests reach unjudged (`suspicious`).

Each run is from nothing: mutmut's second run keeps a kill though the constant, callee, helper or
fixture it rests on changed. While at work, from `packages/ffman`, `uv run python -m
tests.mutation --again ffmeta` keeps the last results (`packages/*/mutants`, untracked): quick, and
no verdict.

One kind of test is from a run: what ffman writes for its tools -- a job's commands, a graph, an
ASS script -- and its help, whole, as `packages/ffman/tests/fixtures/recorded` holds them
(`tests/recorded`; its tools stood in for, so no ffmpeg is needed). A deliberate change records
them anew, `uv run python -m tests.recorded` from `packages/ffman`, and its diff is read, line by
line, as the change. subverter's conversions are held so too, a file of each source into every
target (`packages/subverter/tests/recorded`): `uv run python -m subverter_support` from that
`tests`.

## Rules

- **Behaviour is the contract.** A change to what ffman does needs a `feat` or
  `fix` commit whose subject states it -- its changelog entry: git-cliff writes
  each package's `CHANGELOG.md` from its commits at a release, never by hand --
  a test that fails on the old behaviour, and a `docs/decisions.md` row (the
  plan's G4: [`ffman-python.md`](docs/ffman-python.md)). The port's own changes
  from the bash ffman: `docs/ffman-from-bash.md`.
- **Layers** ([phase 6](docs/ffman-phase6.md) §3): imports point down, never in a cycle; only
  the media layer starts processes; planners and graphs touch no file --
  `packages/ffman/tests/test_architecture.py` holds them; a new module gets a layer there, and
  a move that closes an exception strikes it.
- **Runtime: the standard library only.** External tools come through
  `PATH`, which the wrapper sets to `runtime` (`nix/packages.nix`) and
  nothing else: a new tool joins that list, and a job in `nix/installed.sh`.
- **Types are complete** (`typeCheckingMode = "all"`, failing on warnings).
  `Any` stays at a boundary: narrowed at once where the data is foreign -- ffprobe's and the
  transcripts' JSON (`media/probe.py`, `subverter/readers/whisper.py`), typeshed's own (one, in
  `cli.py`) -- and cast where it is the repository's own: `pyproject.toml`, read when no
  metadata is installed (`__init__.py`).
- **Numbers carry provenance**: a measured or sourced number is a named constant with its
  source, or has its source where it stands -- its comment (a `noqa: PLR2004` one's reason), its
  module's docstring, or its `docs/decisions.md` row.
- **Comments hold what is essential**: what the code cannot say -- a decision, its source, a
  constraint -- concise and precise, never the code restated. A change that falsifies one
  rewrites it.
- **NumPy is for the tests.** Its stubs (2.5) type an index and some
  reductions as `Any`: cast where the value is made, or use the typed helpers in
  `packages/ffman/tests/support/measures.py`.
- **Coverage 100%**, line and branch, with no exclusions (the floor in
  `pyproject.toml` is 95).
- **A warning fails the suite** (`filterwarnings = ["error"]`): a pipe or file a
  test opens is closed -- `subprocess.Popen` as a context manager. A leaked pipe
  went unseen until it was made so. pytest is strict too (`strict = true`): an unknown marker or
  option, an xfail that passes, a repeated parametrize id each fail.
- **Tests run in the Nix sandbox**: no network, no writable `HOME`, no
  `/usr/bin/env` -- a script a test writes begins `#!/bin/sh`, or is bypassed
  silently.
- **Markers**: `ffmpeg`, a pinned tool needed (ffmpeg, metaflac) -- by hand, or by the fixture a
  test takes (the conftests); `slow`, the combination matrix (its own
  check); `heavy`, half a second or more: not the mutation run's. A marked test's parameter ids are the bash checks they port.
- **Documents**: no badges in a README (the owner's). dprint's plugins are pinned by version in
  `dprint.json`, as every tool, but kept at their latest releases, not nixpkgs' (the owner's):
  `just dprint-update`.
