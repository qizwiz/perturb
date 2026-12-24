# Changelog

What changed in each version, newest first. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/); versions follow
[Semantic Versioning](https://semver.org/). Until 1.0 a minor version (0.x) may change the
command-line flags, the JSON events or the report format, and this file will say so.

## [0.3.0] - 2026-12-24

### Added

- Ruby: the `code` family turns conditions round, flips `true` and `false`, adds one to plain whole numbers, and
  makes `&.` a plain `.`; `=~` and `!~` swap wherever a grammar has both
- the end of a run lists the survivors in words, deletions first, in place of a line of labels
- a test command that fails on the unchanged file is explained on stderr, with the folder it ran in

### Changed

- Ruby: without `--families` the default is now `code,shrink`; finding the statements makes a run on a
  file of thousands of lines start more slowly (about 20 seconds for 2,300 lines)
- deleting a statement leaves the comment after it in place, so those changes have new ids in the report
  (every language without a name table)
- Ruby: a swap that probably cannot matter (two plain assignments, two definitions) is marked
  `order-unlikely-to-matter` and listed last

### Fixed

- a statement above a long comment, or one that opens an unusual heredoc, was never deleted (Ruby and
  the other languages without a name table)
- Ruby: a caught change was thrown away as "does not build" when the library has its own `SyntaxError`
- Ruby: text after `__END__` could be moved or run; a lone `when` or a `rescue` before `else` was removed
- an operator on a continued line was reported at the line its expression starts on

## [0.2.0] - 2026-12-23

### Added

- oracle: the time limit follows the suite instead of a fixed 180 seconds
- report: a sampled run says it is a sample

### Fixed

- structural: Python no longer swaps two plain functions or touches a docstring
- code: do not negate a lone comparison the operator swap already negates

### Changed

- structural: ask the parser whether a mutant has errors before walking its tree

### Docs, tests and build

- tell the release kit where the version lives

## [0.1.0] - 2026-12-23

The first tagged version. Everything before it lived on `main` without a version.

### What is in it

- Five kinds of change (`--families`): `code` (operator swaps), `reorder` and `shrink` (structural),
  `time` and `absence` (environment, Python).
- Operator swaps in any language `tree-sitter-language-pack` ships: a table for Python, Go, Bash and
  Emacs Lisp, operators read off the grammar for JavaScript and TypeScript, one shared set of swaps
  for the rest. `reorder` and `shrink` work on Ruby and other grammars by asking the parser which
  nodes hold statements.
- `--ca`: higher-order (coupled) mutants chosen by a cellular automaton over the mutation sites, on a
  1-D tape, n structural axes, or the syntax tree itself.
- `--search`: the loop run backwards. The original is expected to fail and a survivor is a repair
  (the Lean proof-repair demo).
- `--report` (stable, content-derived ids, a diff and a reproduction command per mutant) and
  `--stryker` (validates against the Stryker `mutation-testing-elements` schema).
- `ts-thrash`, the operator-only tool perturb's `code` family is built on, as a second command.

### Added for this release

- `--version`, and help text for every option.
- A one-line plain summary on stderr at the end of a run. stdout is unchanged: still one JSON object
  per line.
- The README opens with a one-minute demo, and `tests/test_readme_demo.py` runs that demo word for
  word.
- `scripts/stranger-test.sh`: builds the packages, installs into an empty environment and runs the
  selftests, the README demo and the test suite from the source archive. CI runs it on Linux and
  macOS.
- `CHANGELOG.md`, `RELEASING.md`.

### Fixed

- The source archive now holds the tests' data, the demos and `requirements.txt`, so the tests pass
  from it.
- Packaging metadata uses the current form for the license. The old form stops building in
  February 2027.

### Fixed earlier on `main` (from the git history)

- A new install failed at import after `tree-sitter-language-pack` 2.0; both dependencies are now
  declared and the pack is capped below 3.
- Mutants written within the same second could be scored against stale bytecode (`.pyc`), so
  killable mutants read as survived.
- A leftover backup from a killed run is never overwritten; a symlinked target is restored through
  the link; the restored original is dated after every mutant.
- A test command that times out has its whole process tree killed, and a daemon that escapes the
  kill cannot block the run.
- `--search`: a rejected repair candidate is scored killed, not survived.
- `--ca`: overlapping sites are never spliced into one mutant.
- `shrink` no longer emits equivalent mutants; `time` freezes `*_ns` clocks to an integer.
- `--n` below 1 is rejected instead of crashing; the `./perturb` and `./ts-thrash` shims pass on the
  exit status.
