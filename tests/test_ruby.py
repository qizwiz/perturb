"""reorder/shrink outside Python. Before, both looked for Python's node names, so on Ruby shrink
found no statements and reorder only saw call arguments. The parser is now asked which nodes hold
statements, so the same code has to work for grammars nobody listed."""
import json
import os
import shutil
import subprocess
import sys

import pytest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)

import perturb_cli as P  # noqa: E402
from ts_thrash import get_parser  # noqa: E402

RUBY = b'''require "json"

# a comment
module M
  class Rec < Base
    LIMIT = 3

    def initialize(name, age, dob: nil, &blk)
      @name = name
      # note
      @age = age
    end

    def sql(db)
      return nil if db.nil?
      q = <<~SQL
        SELECT 1
      SQL
      run(db, q, 1, 1, a: 1, b: 2)
      "done"
    end

    def kind(x)
      case x
      when 1, 2 then :a
      when 3 then :b
      else :c
      end
    rescue ArgumentError, TypeError => e
      log(e)
      [1, 2].each { |v, w| puts "#{v} #{w}"; x += v }
    end
  end
end
'''


def _mutants(src, lang, fams=("reorder", "shrink"), lo=1, hi=10**9):
    cands = P.candidates(src, get_parser(lang).parse(src), lang, list(fams), lo, hi)
    return [(c[4].split(" ", 2)[2], src[:c[0]] + c[2].encode() + src[c[1]:], c) for c in cands]


def _labels(*a, **k):
    return [m[0] for m in _mutants(*a, **k)]


def test_every_ruby_mutant_parses_and_differs():
    muts = _mutants(RUBY, "ruby")
    assert len(muts) > 30
    for label, m, _ in muts:
        assert P._parses_clean(m, "ruby"), label
        assert m != RUBY, "no-op mutant: " + label


@pytest.mark.skipif(not shutil.which("ruby"), reason="needs ruby")
def test_ruby_itself_accepts_every_mutant():
    # tree-sitter is more lenient than ruby, so ask ruby too
    for label, m, _ in _mutants(RUBY, "ruby", ("code", "reorder", "shrink")):
        r = subprocess.run(["ruby", "-c"], input=m, capture_output=True)
        assert r.returncode == 0, "%s\n%s" % (label, r.stderr.decode())


def test_ruby_statements_are_found_at_every_level():
    labels = _labels(RUBY, "ruby")
    for want in ("shrink:del-if_modifier",  # `return nil if ...` is a statement despite its name
                 "shrink:del-string",  # a method's return value
                 "shrink:del-when", "shrink:del-rescue", "shrink:del-operator_assignment",
                 "reorder:assignment<->assignment", "reorder:if_modifier<->assignment", "reorder:when<->when"):
        assert want in labels, want


def test_ruby_skips_what_is_equivalent_or_cannot_build():
    labels = " ".join(_labels(RUBY, "ruby"))
    assert "method<->method" not in labels  # order of definitions
    assert "comment" not in labels
    assert "pair<->pair" not in labels
    assert "constant<->constant" not in labels  # rescue A, B
    assert "keyword_parameter" not in labels and "block_parameter" not in labels
    assert "integer<->pair" not in labels  # f(1, a: 1)
    swaps = [m for m in _mutants(RUBY, "ruby") if m[0] == "reorder:integer<->integer"]
    assert len(swaps) == 1, "only [1, 2]: `when 1, 2` commutes and `run(.., 1, 1)` is a no-op"


def test_heredoc_body_travels_with_its_statement():
    muts = [m for label, m, _ in _mutants(RUBY, "ruby") if label == "shrink:del-assignment" and b"<<~SQL" not in m]
    assert muts and all(b"SELECT 1" not in m for m in muts), "an orphaned body reads as method calls"


def test_lone_statement_is_removed_not_replaced_by_python():
    src = b"def f\n  g\nend\ndef h\n  a\n  b\nend\n"
    muts = [m for label, m, c in _mutants(src, "ruby", ("shrink",)) if src[c[0]:c[1]] == b"g"]
    assert muts and b"pass" not in muts[0]


def test_line_range_does_not_change_what_a_mutant_is():
    whole = {c[:3] for _, _, c in _mutants(RUBY, "ruby")}
    by_line = {c[:3] for n in range(1, 40) for _, _, c in _mutants(RUBY, "ruby", lo=n, hi=n)}
    assert whole == by_line, "--lines (and so every report's reproduction command) must agree"


def test_operator_swap_stays_inside_the_grammar():
    ops = _labels(b"x = 1 if A === b\ny = 2 if a == b\n", "ruby", ("code",))
    assert ops == ["op:==->!="], "Ruby has === but no !=="


OTHERS = {
    "javascript": b"function f(a, b) {\n  g(a, b);\n  h(b);\n  return a;\n}\n",
    "typescript": b"function f(a: number, b: number): number {\n  g(a, b);\n  h(b);\n  return a;\n}\n",
    "go": b"package m\n\nfunc f(a, b int) int {\n\tg(a, b)\n\th(b)\n\treturn a\n}\n",
    "rust": b"fn f(a: i32, b: i32) {\n    g(a, b);\n    h(b);\n    k(a);\n}\n",
    "java": b"class A {\n  int f(int a, int b) {\n    g(a, b);\n    // c\n    h(b);\n    return a;\n  }\n}\n",
    "c": b"int f(int a, int b) {\n  g(a, b);\n  h(b);\n  return a;\n}\n",
    "php": b"<?php\nfunction f($a, $b) {\n  g($a, $b);\n  h($b);\n  return $a;\n}\n",
    "lua": b"function f(a, b)\n  g(a, b)\n  h(b)\n  return a\nend\n",
    "elixir": b"defmodule M do\n  def f(a, b) do\n    g(a, b)\n    h(b)\n    a\n  end\nend\n",
}


@pytest.mark.parametrize("lang", sorted(OTHERS))
def test_other_grammars_need_no_table(lang):
    src = OTHERS[lang]
    muts = _mutants(src, lang)
    texts = [m for _, m, _ in muts]
    assert all(P._parses_clean(m, lang) and m != src for m in texts)
    assert any(b"h(" not in m and b"h($" not in m and b"g(" in m for m in texts), "cannot delete h(b)"
    assert any(0 < m.find(b"h(") < m.find(b"g(") for m in texts), "cannot swap g and h"
    assert not any("comment" in label for label, _, _ in muts)


@pytest.mark.skipif(not shutil.which("ruby"), reason="needs ruby")
def test_end_to_end_on_a_ruby_file(tmp_path):
    for f in ("parser.rb", "check.rb"):
        shutil.copy(os.path.join(REPO, "demos", "ruby_guard", f), tmp_path)
    before = (tmp_path / "parser.rb").read_bytes()
    out = subprocess.run(
        [sys.executable, os.path.join(REPO, "perturb"), "parser.rb", "--test", "ruby check.rb",
         "--families", "code,reorder,shrink", "--n", "99"],  # no --lang: .rb is recognized
        cwd=tmp_path, capture_output=True, text=True,
    ).stdout
    done = json.loads(out.splitlines()[-1])
    assert set(done["by_family"]) == {"code", "reorder", "shrink"}, out
    # the check never passes an empty name, so removing that guard goes unnoticed
    assert "shrink L3 shrink:del-if_modifier" in done["survivors"], out
    assert (tmp_path / "parser.rb").read_bytes() == before


def test_ruby_syntax_error_is_stillborn():
    out = "parser.rb:3: syntax error, unexpected `end' (SyntaxError)"
    assert P.classify_verdict(1, out, P._stillborn_marks("ruby")) == "stillborn"
    assert P.classify_verdict(1, "assertion failed", P._stillborn_marks("ruby")) == "killed"
