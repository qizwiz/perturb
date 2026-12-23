# perturb

A **program-perturbation kernel** built on [tree-sitter](https://tree-sitter.github.io/): it generates
code, structural, and environment faults, delegates truth to an external oracle, and can invert the
mutation loop into constrained proof/program repair. One perturbation is a declaration —
`perturb(artifact, SITE, TRANSFORM) → ORACLE` — and a *surviving* mutant is a finding: a place your
test suite can't tell the mutated program from the original.

The architecture is **language-general** — tree-sitter parses everything — but the *coverage is not
uniform*, and this README won't pretend otherwise (see [Language support](#language-support)). Generic
operator mutation and the structural families (`reorder`/`shrink`) need no per-language table and are
tested on eleven languages; the `time` and `absence` families are Python-specific today.

Where most mutation tools only swap operators, perturb treats the AST as a **graph** and mutates its
*shape*, and it can perturb the **environment**, not just the code:

| family | what it does |
|---|---|
| `code` | swap an operator for another of its grammatical class (`==`→`!=`, `and`→`or`, `+`→`-`, …) |
| `reorder` | swap neighbouring statements / positional args (skips commutative kwargs & dict pairs) — *structural* |
| `shrink` | delete a statement, down to emptying a block — *structural* |
| `time` | freeze the clock, **type-aware** (`time.time()`→a float epoch; `datetime.utcnow()`→a datetime literal) |
| `absence` | make an external input (`subprocess.run`, a file read) return nothing |

The `code` family reuses [ts-thrash](./ts-thrash)'s operator classes (bundled here) so there is one
source of truth and no drift. It also has a **cellular-automaton mode** (`--ca`) for higher-order
(coupled) mutants over the mutation sites, and a **proof-repair search mode** (`--search`) that
inverts the gate: with a *failing* pristine and a kernel oracle (e.g. a Lean/type checker), a
*surviving* mutant is a **repair**.

## Language support

`language-general` means the *pipeline* (parse → find sites → splice → reparse) can run on any grammar
[`tree-sitter-language-pack`](https://github.com/xberg-io/tree-sitter-language-pack) ships. It does
**not** mean every family is meaningful everywhere. What is actually tested:

| Language | `code` | `reorder`/`shrink` | `time`/`absence` | proof tokens |
|---|---|:---:|:---:|:---:|
| Python | operator table | ✓ | ✓ | — |
| Ruby | generic | ✓ (every mutant also checked with `ruby -c`) | — | — |
| JavaScript, TypeScript | derived from the grammar | ✓ | — | — |
| Go | operator table | ✓ | — | — |
| Bash, Emacs Lisp | operator table | not tested | — | — |
| Rust | generic | ✓ | — | — |
| C, Java, PHP, Lua, Elixir | generic, not tested | ✓ | — | — |
| Lean | generic | top level of the file only | — | ✓ (`.mp`/`.mpr`, `.inl`/`.inr`, …) |
| any other grammar | generic, not tested | not tested | — | — |

Three ways to find operators: a small **table**; **derived**, where the operators are read off the
grammar and each thrashes to every sibling in its class; and **generic**, one set of glyph swaps
(`==`→`!=`, `<`→`>`, `&&`→`||`, `+`→`-`, …) shared by every language without a table, limited to
operators the grammar has.

`reorder` and `shrink` know Python's and Lean's containers by name. For every other language perturb
*asks the parser*: it writes a node's child out twice, and if the result still parses with exactly one
more child, that node holds statements. A mutant is kept only if it re-parses and the tree changed by
just the intended edit. In a Lisp only top-level forms are touched.

A `.rb` file is recognized as Ruby; Python, Go, Bash, Emacs Lisp, JavaScript and TypeScript files are
recognized too. Pass `--lang` for the rest.

The only oracle perturb **ships** is the reparse (a malformed mutant is stillborn, not counted).
Compile-gating, type-gating, or kernel-gating is whatever command you hand to `--test` — that is the
point: truth lives in the oracle, not in perturb.

## Install

```sh
pipx install git+https://github.com/qizwiz/perturb.git   # gives you the `perturb` command
```

or from a checkout — `./perturb` works without installing:

```sh
git clone https://github.com/qizwiz/perturb && cd perturb
pip install -r requirements.txt
```

Needs Python 3.11 or newer. The language pack downloads grammars from its GitHub releases the first time
they are needed and caches them, so the first run needs a network connection.

## Usage

(The examples use `./perturb` from a checkout; an installed copy is plain `perturb`.)

```sh
./perturb FILE --test 'CMD' [--families code,reorder,shrink,time,absence] [--lang LANG] [--lines LO:HI] [--n N]
```

`--test` is the **oracle**: a shell command that exits non-zero when a mutant is *killed* (e.g. your
test suite). A mutant the command still passes is a **survivor** — a coverage gap. Example:

```sh
./perturb mymodule.py --test 'pytest tests/test_mymodule.py -q' --families code,reorder,shrink
```

Higher-order / structural search over the mutation graph:

```sh
./perturb mymodule.py --test 'pytest -q' --ca --ca-lattice ndim
```

A structured, reproducible report -- stable content-derived ids, spans, a diff and a
reproduction command per mutant (see [docs/output.md](docs/output.md)):

```sh
./perturb mymodule.py --test 'pytest -q' --report mutation.json
```

Or a **Stryker-compatible** report -- it validates against the real `mutation-testing-elements`
schema (checked in CI), so it loads in the [Stryker dashboard](https://dashboard.stryker-mutator.io):

```sh
./perturb mymodule.py --test 'pytest -q' --stryker report.json
```

## It passes its own mutation test

`./perturb --selftest` runs its discrimination cases: every family fires and compiles a valid mutant,
the `code` family agrees with ts-thrash, the typed time-freeze is type-correct, and the structural
families skip equivalent (commutative) mutants.

perturb is also pointed at its *own* source with its *own* selftest as the oracle (a self-hosting
mutation test — see [`demos/self_hosting`](demos/self_hosting)). That is not a slogan: it found a real
scoring bug. Python stores a source file's mtime at one-second resolution in the `.pyc` header, so
mutants written in the same second reused stale bytecode and killable mutants were scored *survived*,
non-deterministically. `tests/test_determinism.py` guards the fix.

## Demos

- [`demos/green_ai_suite`](demos/green_ai_suite) — an AI-style test suite with **100% line coverage**
  but a **0% mutation score**, next to a targeted suite (same coverage) that kills the mutants. The gap
  coverage can't see. `./demos/green_ai_suite/run.sh`.
- [`demos/ruby_guard`](demos/ruby_guard) — a small Ruby parser whose check passes. Deleting its guard
  clause survives, because the check never tries an empty name.
  `./perturb demos/ruby_guard/parser.rb --test 'ruby check.rb' --families code,reorder,shrink`.
- [`demos/self_hosting`](demos/self_hosting) — perturb mutation-testing its own engine.
  `./demos/self_hosting/run.sh`.
- [`docs/case-study-stryker.md`](docs/case-study-stryker.md) — perturb on **Stryker** itself (the
  mutation-tester, mutation-tested): 65% on `deep-merge.ts` vs Stryker's own suite, real survivors,
  all via TypeScript operators derived from the grammar.
- [`docs/case-study-cachetools.md`](docs/case-study-cachetools.md) — perturb on **cachetools**
  (a real, 312-test library): a 98% mutation score, a schema-valid Stryker report on real code, and
  an honestly-triaged survivor.
- [`demos/lean_proof_repair`](demos/lean_proof_repair) — perturb run *backwards* (`--search`): a
  broken Lean proof, repaired by a single token swap the **Lean kernel** certifies — the one thing no
  operator-only mutation tool does (needs Lean 4). `./demos/lean_proof_repair/run.sh`.

## Design

A perturbation is a byte-span splice — `(start, end, replacement, label)` — validated by re-parsing
(a malformed mutant is stillborn, not counted). Adding a language means, at most, adding an operator table;
adding a *kind* of mutation means adding a family (one generator function). The honest boundary: **no
family invents an oracle** — a survivor only means something against a real test command.

## License

MIT © Jonathan Hill
