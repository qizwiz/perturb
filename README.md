# perturb

Would your tests notice if the code were wrong? perturb finds out. It makes one small change to a
source file (`<` becomes `>=`, a statement is deleted, the clock is frozen), runs your test command,
and repeats; at the end your file is as it was. Every change your tests still pass is reported as a
*survivor*: a place where the code could be wrong and nothing would tell you.

That is mutation testing. perturb is built on [tree-sitter](https://tree-sitter.github.io/) and
differs from most mutation tools in three ways:

- **It changes shape, not only operators.** It treats the syntax tree as a graph: it swaps neighbouring
  statements and deletes them, in Python, Ruby, JavaScript, Go, Rust and more (see
  [Language support](#language-support)).
- **It changes the environment, not only the code.** It freezes the clock and makes outside inputs
  come back empty (Python today).
- **Your command is the judge, and the loop runs both ways.** `--test` is any shell command. Start
  from something that *fails* and `--search` turns a survivor into a **repair**, for example a broken
  Lean proof fixed by a token swap the Lean kernel accepts.

## Try it in a minute

Needs Python 3.11 or newer, on Linux or macOS.

```sh
pipx install git+https://github.com/qizwiz/perturb.git
```

(No pipx? `python3 -m venv .venv && .venv/bin/pip install git+https://github.com/qizwiz/perturb.git`,
then use `.venv/bin/perturb`. perturb is not on PyPI: the package called `perturb` there is a different
project.)

Now paste this. It writes a six-line function and a check that runs every line of it:

<!-- demo:start -->
```sh
mkdir perturb-demo && cd perturb-demo
cat > discount.py <<'EOF'
def apply_discount(price, pct):
    if pct < 0:
        pct = 0
    if pct > 100:
        pct = 100
    return price * (1 - pct / 100)
EOF
cat > check.py <<'EOF'
from discount import apply_discount

assert isinstance(apply_discount(100, 10), float)
assert isinstance(apply_discount(100, -5), float)
assert isinstance(apply_discount(100, 150), float)
EOF
python3 check.py && echo "the check passes"
perturb discount.py --test 'python3 check.py' > first.jsonl
```

```text
the check passes
perturb: the tests caught 0 of 9 changes (0% killed). 9 survived:
  discount.py:2  changed  < -> >=  in  if pct < 0:
  discount.py:2  changed  0 -> 1  in  if pct < 0:
  discount.py:3  changed  0 -> 1  in  pct = 0
  discount.py:4  changed  > -> <=  in  if pct > 100:
  discount.py:4  changed  100 -> 101  in  if pct > 100:
  discount.py:5  changed  100 -> 101  in  pct = 100
  discount.py:6  changed  1 -> 2  in  return price * (1 - pct / 100)
  discount.py:6  changed  - -> +  in  return price * (1 - pct / 100)
  discount.py:6  changed  100 -> 101  in  return price * (1 - pct / 100)
```

The check passes and covers every line, yet perturb made 9 changes and none was noticed: the check
only asks whether the answer is a float. Make it ask for values and run again:

```sh
cat >> check.py <<'EOF'
assert apply_discount(100, 10) == 90.0
assert apply_discount(100, -5) == 100.0
assert apply_discount(100, 150) == 0.0
EOF
perturb discount.py --test 'python3 check.py' > second.jsonl
```

```text
perturb: the tests caught 7 of 9 changes (78% killed). 2 survived:
  discount.py:2  changed  0 -> 1  in  if pct < 0:
  discount.py:4  changed  100 -> 101  in  if pct > 100:
```
<!-- demo:end -->

Two are left. The first turned `pct < 0` into `pct < 1`, and no check uses a discount between
0 and 1 percent. That is the next test to write. Add a test, kill a survivor: that loop is the
workflow. (This demo is run word for word by `tests/test_readme_demo.py`, so it cannot go stale.)

### Reading the output

- The one-line summary goes to stderr. Everything else is one JSON object per line on stdout
  (`first.jsonl` above): one `mutant` event per change, then a `done` event with the totals.
  [docs/output.md](docs/output.md) describes every field.
- A label such as `code L2 op:<->>=` reads: family `code`, line 2, the operator `<` became `>=`.
- **killed**: your command failed, so the change was noticed. **survived**: your command still
  passed. **stillborn**: the changed file does not build; it is not counted.
- A change can make your tests loop forever. Each run gets ten times as long as the unchanged
  suite took, and at least 10 seconds, then it is stopped and counted as killed. `--timeout SECS`
  sets the limit yourself.
- perturb tries at most 20 changes by default, spread over the file. When that is fewer than the
  file has, the summary says so ("This is a sample: 20 of 148 possible changes were tried") and
  names the `--n` that tries them all. A score from a sample is an estimate.

### What happens to your file

perturb edits the file **in place** while it runs, because your test command has to see each change,
and writes the original back when the run ends, also after an error or Ctrl-C. Until then the
original is kept beside it as `FILE.perturb-orig`. If a run is killed outright, that copy is your
original: move it back over the file. perturb refuses to start while a leftover copy is there, so it
cannot overwrite it. Run it on a committed tree all the same.

## The kinds of change

| family | what it does |
|---|---|
| `code` | swap an operator for another of its grammatical class (`==`→`!=`, `and`→`or`, `+`→`-`, …) |
| `reorder` | swap neighbouring statements / positional args (skips commutative kwargs & dict pairs) — *structural* |
| `shrink` | delete a statement, down to emptying a block — *structural* |
| `time` | freeze the clock, **type-aware** (`time.time()`→a float epoch; `datetime.utcnow()`→a datetime literal) |
| `absence` | make an external input (`subprocess.run`, a file read) return nothing |

The default is `code,time,absence`, and `code,shrink` for a Ruby file. Ask for the structural ones with
`--families code,reorder,shrink`.

The `code` family reuses [ts-thrash](./ts-thrash)'s operator classes (bundled here) so there is one
source of truth and no drift. perturb also has a **cellular-automaton mode** (`--ca`) for higher-order
(coupled) mutants over the mutation sites, and a **proof-repair search mode** (`--search`) that
inverts the gate: with a *failing* pristine and a kernel oracle (e.g. a Lean/type checker), a
*surviving* mutant is a **repair**.

The architecture is **language-general** — tree-sitter parses everything — but the *coverage is not
uniform*, and this README won't pretend otherwise. Generic operator mutation and the structural
families (`reorder`/`shrink`) need no per-language table; the `time` and `absence` families are
Python-specific today.

## Language support

`language-general` means the *pipeline* (parse → find sites → splice → reparse) can run on any grammar
[`tree-sitter-language-pack`](https://github.com/xberg-io/tree-sitter-language-pack) ships. It does
**not** mean every family is meaningful everywhere. What is actually tested:

| Language | `code` | `reorder`/`shrink` | `time`/`absence` | proof tokens |
|---|---|:---:|:---:|:---:|
| Python | operator table | ✓ | ✓ | — |
| Ruby | generic, plus conditions, `true`/`false`, numbers and `&.` | ✓ | — | — |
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

**Ruby** gets a few rules of its own. A swap of two plain assignments, two definitions, two literal
`when` clauses or two names in an `attr_reader` is tried like any other, but marked
`order-unlikely-to-matter` and listed last: usually nobody could notice it, and in Ruby nobody can be
sure. Changes Ruby would not parse, such as removing the only `when`, are left out. Nearly every change is
valid Ruby (`ruby` itself accepted all 40,984 made from 260 library files); one that is not is reported as
stillborn and left out of the score. Without
`--families`, a Ruby file gets `code,shrink`. In a gem, add `--cwd .` so your test command runs from
the gem's root:

```sh
perturb lib/my_gem.rb --cwd . --test 'ruby -Ilib -Itest test/test_my_gem.rb'
```

A `.rb` file is recognized as Ruby; Python, Go, Bash, Emacs Lisp, JavaScript and TypeScript files are
recognized too. Pass `--lang` for the rest.

The only oracle perturb **ships** is the reparse (a malformed mutant is stillborn, not counted).
Compile-gating, type-gating, or kernel-gating is whatever command you hand to `--test` — that is the
point: truth lives in the oracle, not in perturb.

## Install

```sh
pipx install git+https://github.com/qizwiz/perturb.git   # gives you the `perturb` command
```

A released version is installed by its tag, for example
`pipx install git+https://github.com/qizwiz/perturb.git@v0.2.0`; [CHANGELOG.md](CHANGELOG.md) says what
each one changed.

Or from a checkout — `./perturb` works without installing:

```sh
git clone https://github.com/qizwiz/perturb && cd perturb
pip install -r requirements.txt
./perturb --selftest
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

## Known limits

- A survivor is a question, not a verdict. Some survivors are *equivalent*: the changed program
  behaves the same (two independent assignments swapped), and no test could tell them apart. A person
  still has to read the list.
- `time` and `absence` exist for Python only.
- In Lean, `reorder` and `shrink` reach the top level of the file only.
- Linux and macOS are tested. Windows is not.
- The first run needs a network connection (see Install).

## Working on perturb

```sh
pip install -e '.[test]'
python3 -m pytest tests -q        # the test suite
./scripts/stranger-test.sh        # build, install into an empty environment, run this README's demo
```

[RELEASING.md](RELEASING.md) is the checklist for cutting a version.

## License

MIT © Jonathan Hill
