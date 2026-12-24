#!/usr/bin/env bash
# The release gate: be a stranger.
#   1. build the wheel and the source archive from this tree
#   2. install the wheel into an empty environment, with an empty grammar cache
#   3. run the installed commands' selftests and the README's demo, word for word
#   4. unpack the source archive somewhere else and run the whole test suite from it
# Nothing here uses the checkout after step 1, so a file missing from the packages fails the run.
# Only files git tracks are built: `git add` a new file before you run this.
# Needs: python3 (3.11+), network. Leaves the built packages in dist/.
set -euo pipefail
REPO="$(cd "$(dirname "$0")/.." && pwd)"
PYTHON="${PYTHON:-python3}"
WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT
say() { printf '\n### %s\n' "$*"; }

say "1. build"
# Build from a copy that holds only the files git tracks: an untracked file cannot leak into the
# packages, and neither can a stale *.egg-info from an earlier build (setuptools reuses its file list).
mkdir "$WORK/tree"
if git -C "$REPO" rev-parse --is-inside-work-tree >/dev/null 2>&1; then
  (cd "$REPO" && git ls-files -z | tar --null -T - -cf -) | tar -xf - -C "$WORK/tree"
else
  (cd "$REPO" && tar --exclude='*.egg-info' --exclude=dist --exclude=build -cf - .) | tar -xf - -C "$WORK/tree"
fi
"$PYTHON" -m venv "$WORK/build"
"$WORK/build/bin/pip" install -q build twine
rm -rf "$REPO/dist"
"$WORK/build/bin/python" -m build --outdir "$REPO/dist" "$WORK/tree" > "$WORK/build.log" 2>&1 || { cat "$WORK/build.log"; exit 1; }
if grep -i "deprecat" "$WORK/build.log"; then echo "the build warns about something deprecated"; exit 1; fi
"$WORK/build/bin/twine" check --strict "$REPO"/dist/*
WHEEL="$(ls "$REPO"/dist/*.whl)"; SDIST="$(ls "$REPO"/dist/*.tar.gz)"

say "2. install the wheel into an empty environment"
export XDG_CACHE_HOME="$WORK/cache"   # a new user has no grammars yet
"$PYTHON" -m venv "$WORK/new"
"$WORK/new/bin/pip" install -q --no-cache-dir "$WHEEL"
cd "$WORK"

say "3. installed commands"
new/bin/perturb --version
new/bin/perturb --selftest | tail -1
new/bin/ts-thrash --selftest | tail -1

say "4. the test suite, from the unpacked source archive, against the installed copy"
mkdir "$WORK/src" && tar -xzf "$SDIST" -C "$WORK/src" --strip-components=1
"$WORK/new/bin/pip" install -q --no-cache-dir pytest jsonschema
cd "$WORK/src"
PERTURB_BIN="$WORK/new/bin/perturb" "$WORK/new/bin/python" -m pytest tests -q

say "PASS: a stranger can install this and the README's demo prints what the README says"
