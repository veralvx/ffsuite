# csan's Justfile for the workspace, its groups and aliases, with imi's `checks`, `cog`,
# `dprint-check`, `audit` and `release`. The commands are the workflows' (.github/workflows/):
# `just checks` runs checks.yml's -- in the dev shell with every test, ffmpeg's and the matrix --
# the style checks', security.yml's, mutation.yml's and, last, nix.yml's (`just nix`). Run them in
# `nix develop`.

alias check := checks
alias fmt := format
alias linter := lint
alias lints := lint
alias ruff-check := ruff-checks
alias test := pytest
alias tests := pytest
alias typing := static

[doc("List the recipes")]
[group("Misc")]
default:
    @just --list --unsorted

[doc("Format the code, the Markdown and the TOML (modifies files)")]
[group("Format")]
format:
    uv run --locked ruff format
    dprint fmt

[doc("Check the code's format")]
[group("Checks")]
[group("Ruff")]
format-check:
    uv run --locked ruff format --check

[doc("Run the linter (modifies nothing)")]
[group("Checks")]
[group("Ruff")]
lint:
    uv run --locked ruff check

[doc("format-check and lint")]
[group("Checks")]
[group("Ruff")]
ruff-checks: format-check lint

[doc("Types: basedpyright and ty")]
[group("Checks")]
static:
    uv run --locked basedpyright
    uv run --locked ty check

[doc("Dead code in the packages' sources")]
[group("Checks")]
vulture:
    uv run --locked vulture

[doc("The suite but the matrix, with its coverage")]
[group("Checks")]
[group("Tests")]
pytest:
    uv run --locked pytest -m "not slow" --cov -n auto

[doc("The combination matrix")]
[group("Checks")]
[group("Tests")]
matrix:
    uv run --locked pytest -m slow -n auto

# a mutant neither killed nor listed as equivalent fails it (tests/mutation), run from nothing
[doc("Mutation testing: just mutation [ffmeta] [subverter] [ffman], all three by default")]
[group("Checks")]
[group("Tests")]
[working-directory("packages/ffman")]
mutation *packages="subverter ffmeta ffman":
    uv run --locked python -m tests.mutation {{ packages }}

[doc("The lock matches the pyproject files")]
[group("Checks")]
lock-check:
    uv lock --check

[doc("Markdown and TOML formatted (dprint.json)")]
[group("Checks")]
[group("Style")]
dprint-check:
    dprint check

[doc("dprint's plugins to their latest (dprint.json), then the Markdown and TOML rechecked")]
[group("Style")]
dprint-update:
    dprint config update
    dprint check

[doc("Every commit conventional (cog.toml)")]
[group("Checks")]
[group("Style")]
cog:
    cog check

[doc("pip-audit over the lock, exported")]
[group("Checks")]
audit:
    #!/usr/bin/env bash
    set -euo pipefail
    requirements=$(mktemp)
    trap 'rm -f "$requirements"' EXIT
    uv export --locked --all-packages --all-groups --no-emit-workspace \
        --format requirements.txt --quiet --output-file "$requirements"
    uv run --locked --isolated --only-group audit \
        pip-audit --strict --disable-pip --require-hashes -r "$requirements"

# `nix` last: the one a machine without Nix cannot run -- every other has passed by then. Before
# it `mutation`, the slowest of all. The flake sees git's files only: a new file is
# invisible to it until `git add`ed.
[doc("Every check, the flake's last")]
[group("Checks")]
checks: lock-check ruff-checks static vulture pytest matrix dprint-check cog audit mutation nix

[doc("The flake: every system evaluated, this one's checks built")]
[group("Nix")]
nix:
    nix flake check --no-build --all-systems
    nix flake check

[doc("Every package's sdist and wheel into dist/, as publish.yml builds them (--no-sources)")]
[group("Misc")]
build:
    uv build --all-packages --no-sources

[doc("Release a package: just release ffmeta minor (major, minor or patch) -- no tests: CI's")]
[group("Misc")]
release package semver:
    #!/usr/bin/env bash
    set -euo pipefail
    package="{{ package }}"
    # a clean main, refused before anything runs (cog would refuse either, but only at its bump)
    if [ "$(git branch --show-current)" != main ] || [ -n "$(git status --porcelain)" ]; then
        echo "error: a release is cut from main, clean" >&2; exit 1
    fi
    # no tests here: what is released is origin's main, which CI has checked (CONTRIBUTING.md)
    git fetch --tags origin
    if [ "$(git rev-parse HEAD)" != "$(git rev-parse origin/main)" ]; then
        echo "error: main is not origin/main: push (and let CI pass) or pull first" >&2; exit 1
    fi
    # cog counts from the package's latest tag (0.0.0 before its first), so the version the
    # package carries is tagged on origin
    current=$(uv version --package "$package" --short)
    if ! git ls-remote --exit-code --tags origin "refs/tags/$package-v$current" >/dev/null; then
        echo "error: $package-v$current is not on origin: tag it and push it first" >&2; exit 1
    fi
    tag=$(cog bump --package "$package" --{{ semver }} --dry-run)
    next=${tag#"$package-v"}
    if [ "$next" = "$current" ] || ! printf '%s\n' "$current" "$next" | sort -C -V; then
        echo "error: $tag is not above $package $current" >&2; exit 1
    fi
    # cog takes the bump asked, its commits' breaking change or not (measured): below 1.0 one takes a
    # minor at least, as the ranges of ffman's requirements (`<0.2`) have it; from 1.0, a major
    if git log "$package-v$current..HEAD" --format='%s%n%b' -- "packages/$package" |
        grep -E '^[a-z]+(\([^)]*\))?!: |^BREAKING[ -]CHANGE: ' >&2; then
        IFS=. read -r major minor _ <<<"$current"
        if [ "$major" = 0 ]; then least="0.$((minor + 1)).0"; else least="$((major + 1)).0.0"; fi
        if ! printf '%s\n' "$least" "$next" | sort -C -V; then
            echo "error: $package has breaking changes since $current: $least at least" >&2; exit 1
        fi
    fi
    # ffman's requirements, which uv's lock ignores for a workspace member (measured): a library's
    # next version within ffman's range; for ffman, each library released as the workspace holds
    # it -- tagged, and on PyPI (a file not yanked: the Simple API's JSON, PEP 691) -- and ffman's
    # range admitting that release, its floor: ffman is tested with it alone, and pip keeps an
    # older one installed that the range admits (its upgrade strategy, only-if-needed).
    # RELEASE_INDEX_URL names another index than PyPI's (a test's)
    RELEASE_INDEX_URL="${RELEASE_INDEX_URL:-https://pypi.org/simple/}" \
        uv run --locked python - "$package" "$next" <<'EOF'
    import json
    import os
    import subprocess
    import sys
    import tomllib
    import urllib.error
    import urllib.request
    from pathlib import Path

    from packaging.requirements import Requirement
    from packaging.utils import parse_sdist_filename, parse_wheel_filename
    from packaging.version import Version

    INDEX = os.environ["RELEASE_INDEX_URL"].rstrip("/")


    def project(name):
        text = Path(f"packages/{name}/pyproject.toml").read_text(encoding="utf-8")
        return tomllib.loads(text)["project"]


    def on_pypi(name, version):
        accept = {"Accept": "application/vnd.pypi.simple.v1+json"}
        request = urllib.request.Request(f"{INDEX}/{name}/", headers=accept)
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                files = json.load(response)["files"]
        except urllib.error.HTTPError as error:
            if error.code == 404:  # no such project
                return False
            raise
        for file in files:
            filename = file["filename"]
            parse = parse_wheel_filename if filename.endswith(".whl") else parse_sdist_filename
            try:
                found = parse(filename)[1]
            except ValueError:  # neither a wheel nor an sdist (an egg): never pip's here
                continue
            if found == version and not file["yanked"]:
                return True
        return False


    package, upcoming = sys.argv[1], Version(sys.argv[2])
    requires = {r.name: r for r in map(Requirement, project("ffman")["dependencies"])}
    errors = []
    if package in requires and not requires[package].specifier.contains(upcoming):
        errors.append(f"ffman requires {requires[package]}, not {upcoming}: widen it first")
    if package == "ffman":
        for name, req in requires.items():
            version = Version(project(name)["version"])
            tag, src = f"{name}-v{version}", f"packages/{name}/src"
            diff = ["git", "diff", "--quiet", tag, "HEAD", "--", src]
            # 1: changed; 128: no such tag (git's own message aside: the one below says it)
            if subprocess.run(diff, check=False, stderr=subprocess.DEVNULL).returncode:
                errors.append(f"{src} is not {tag}'s (or no such tag): release {name} first")
            else:
                try:
                    if not on_pypi(name, version):
                        missing = f"{name} {version} is not on {INDEX}, or only yanked"
                        errors.append(f"{missing}: see {tag}'s Publish run")
                except (urllib.error.URLError, TimeoutError, ValueError, KeyError) as error:
                    errors.append(f"{INDEX}, asked for {name}: {error!r}")
            floors = [Version(s.version) for s in req.specifier if s.operator == ">="]
            if not req.specifier.contains(version):
                errors.append(f"ffman requires {req}, not {name} {version}: widen it")
            elif not any(floor >= version for floor in floors):
                errors.append(f"ffman requires {req}: raise its floor to {version}")
    sys.exit("\n".join(f"error: {e}" for e in errors) or None)
    EOF
    cog bump --package "$package" --{{ semver }} --annotated "$package {{{{version}}"
    # made, the commit and the tag, pushed together -- that tag alone: --follow-tags would take any
    # other local one too, and more than three at once start no workflow (GitHub's push event). A
    # failed push is retried as it is, never the bump -- unless origin moved meanwhile (refused,
    # not a fast-forward): then drop the tag and the bump's commit, pull, and release again
    git push --atomic origin main "refs/tags/$tag"

[doc("git-cliff over a package's commits (cliff.toml); --unreleased: its next section")]
[group("Misc")]
changelog package *args:
    uv run --locked --isolated --only-group release git-cliff --offline --config cliff.toml \
        --include-path "packages/{{ package }}/**" --tag-pattern "^{{ package }}-v" {{ args }}
