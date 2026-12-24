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
      [1, 2].each { |v, w| puts "#{v} #{w}"; x *= w; x += v }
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
                 "reorder:if_modifier<->assignment", "reorder:operator_assignment<->operator_assignment"):
        assert want in labels, want


def test_ruby_skips_what_is_equivalent_or_cannot_build():
    labels = " ".join(_labels(RUBY, "ruby"))
    assert "method<->method" not in labels  # order of differently named definitions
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
    assert [o for o in ops if o.startswith("op:")] == ["op:==->!="], "Ruby has === but no !=="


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
    marks = P._stillborn_marks("ruby", "lib/parser.rb")
    for out in ("/x/parser.rb:3: syntax error, unexpected `end' (SyntaxError)",
                "/x/parser.rb:3: syntax errors found (SyntaxError)",
                "/x/parser.rb:9: else without rescue is useless (SyntaxError)"):
        assert P.classify_verdict(1, out, marks) == "stillborn", out
    # a library's own SyntaxError, raised because the test caught the change
    for out in ("assertion failed", "[Mini::SyntaxError] exception expected, not nothing raised",
                "parser.rb:12:in `parse': too short (Mini::SyntaxError)", "other.rb:3: syntax error, unexpected",
                "test_parser.rb:3: syntax error, unexpected"):
        assert P.classify_verdict(1, out, marks) == "killed", out


def _deleted(src, label):
    return [m for got, m, _ in _mutants(src, "ruby", ("shrink",)) if got == "shrink:del-" + label]


def test_statement_above_a_documented_method_is_deleted_and_the_comment_stays():
    doc = b"".join(b"  # line %d\n" % i for i in range(9))
    src = b"class A\n  def f\n    g\n  end\n\n" + doc + b"  def h\n    1\n  end\nend\n"
    muts = _deleted(src, "method")
    assert len(muts) == 2
    assert b"def f" not in muts[0] and doc.strip() in muts[0] and b"def h" in muts[0]


@pytest.mark.parametrize("src", [
    b"def f\n  run(<<~S)\n    a #{id} b\n  S\nend\ndef g\n  1\nend\n",  # interpolated, and the only statement
    b"def f\n  run(<<~S, <<~T)\n    a\n  S\n    b\n  T\n  z\nend\n",  # two bodies
])
def test_heredocs_leave_with_their_statement(src):
    (mut,) = [m for m in _deleted(src, "call")]
    assert b"<<~" not in mut and b"  S\n" not in mut and b"  T\n" not in mut
    assert P._parses_clean(mut, "ruby")


def test_text_after_end_is_left_alone():
    src = b"b = 1; c = 2\n__END__\nhi there\n"
    muts = [m for _, m, _ in _mutants(src, "ruby")]
    assert len(muts) == 3 and all(m.endswith(b"__END__\nhi there\n") for m in muts)


def test_operator_line_is_its_own():
    src = b"x = 1\ny = a > 1 &&\n  b > 2 ||\n  c == 3\n"
    labels = [c[4] for _, _, c in _mutants(src, "ruby", ("code",))]
    assert "code L3 op:||->&&" in labels and "code L4 op:==->!=" in labels
    assert len(set(labels)) == len(labels)


def test_failing_test_command_is_explained_on_stderr(tmp_path):
    (tmp_path / "lib").mkdir()
    (tmp_path / "lib" / "a.rb").write_text("x = 1\n")
    r = subprocess.run([sys.executable, os.path.join(REPO, "perturb"), "lib/a.rb", "--test", "false"],
                       cwd=tmp_path, capture_output=True, text=True)
    assert r.returncode == 2 and "--cwd" in r.stderr and str(tmp_path / "lib") in r.stderr


def _swaps(src):
    return [label for label, _, _ in _mutants(src, "ruby", ("reorder",))]


@pytest.mark.parametrize("src", [
    "class A\n  def initialize(a, b)\n    @a = a\n    @b = b\n  end\nend\n",
    "class A\n  attr_reader :a, :b\n  LIMIT = 3\n  def f\n    1\n  end\nend\n",
    "module B\n  X = 1\nend\nclass C\n  def f\n    B\n  end\nend\n",
    "P = Struct.new(:a, :b)\nLIMIT = 3\n",
    "def f(a)\n  x = a\n  y = 2\n  nil\nend\n",
    "case x\nwhen 1 then :a\nwhen 2, 3 then :b\nend\n",
    "case x\nwhen 'a' then 1\nwhen \"b\" then 2\nend\n",
])
def test_ruby_marks_swaps_that_probably_cannot_matter(src):
    def order(label):
        return label not in ("reorder:identifier<->identifier", "reorder:simple_symbol<->simple_symbol",
                             "reorder:assignment<->nil")
    swaps = [s for s in _swaps(src.encode()) if order(s)]
    assert swaps and all(s.endswith(P.MAYBE_HARMLESS) for s in swaps), swaps  # tried, not hidden


# each of these was called harmless once, by a looser rule, and running both orders in ruby gives two answers
CAN_MATTER = {
    "ensure sees it": ("def f(w)\n  w.call\n  done = true\n  1\nensure\n  undo unless done\nend\n", "call<->assignment"),
    "rescue sees it": ("def f(n)\n  n.open\n  step = 2\n  g(step)\nrescue E\n  step\nend\n", "call<->assignment"),
    "next loop sees it": ("a.each do |l|\n  next if l.empty?\n  prev = l\n  1\nend\n", "if_modifier<->assignment"),
    "the call changes it": ("def f\n  @b = 1\n  out = @b\n  clear\n  out\nend\n", "assignment<->identifier"),
    "a lambda changes it": ("def f\n  n = 1\n  was = n\n  bump.call\n  [was, n]\nend\n", "assignment<->call"),
    "circle needs base": ("require_relative 'base'\nrequire_relative 'circle'\n", "call<->call"),
    "nested name": ("module G\n  X = 1\nend\nclass G::C\n  Y = 1\nend\n", "module<->class"),
    "inherited keeps a list": ("class J < F\nend\nclass A < F\nend\n", "class<->class"),
    "the later one wins": ("class A\n  class << self\n    attr_accessor :l\n  end\n  def self.l\n    1\n  end\nend\n", "singleton_class<->singleton_method"),
    "1 is 1.0": ("case x\nwhen 1 then :i\nwhen 1.0 then :f\nend\n", "when<->when"),
    "two quotes, one string": ("case x\nwhen 'a' then 1\nwhen \"a\" then 2\nend\n", "when<->when"),
    "an interpolated string": ("case x\nwhen 'a' then 1\nwhen \"#{y}\" then 2\nend\n", "when<->when"),
    "a class can be anything": ("case x\nwhen Integer then 1\nwhen Numeric then 2\nend\n", "when<->when"),
    "y needs x": ("def f(a)\n  x = a\n  y = x\n  g(x, y)\nend\n", "assignment<->assignment"),
    "same name": ("def f(a)\n  x = a\n  x = 2\n  g(x)\nend\n", "assignment<->assignment"),
    "bare words may be calls": ("def f\n  x = g\n  y = h\n  k(x, y)\nend\n", "assignment<->assignment"),
    "a variable only later": ("def f\n  x = g\n  y = 1\n  g = 2\n  k\nend\n", "assignment<->assignment"),
    "the value handed back": ("def f\n  x = 1\n  y = 2\nend\n", "assignment<->assignment"),
    "unknown class-body call": ("class A\n  register :a\n  register :b\nend\n", "call<->call"),
    "the value before ensure": ("def f\n  @a = 1\n  @b = 2\nensure\n  g\nend\n", "assignment<->assignment"),
    "hash shorthand": ("def f\n  s = 1\n  b = {s:}\n  g(b)\nend\n", "assignment<->assignment"),
    "method needs the def": ("def d(x)\n  x\nend\nD = method(:d)\n", "method<->assignment"),
    "private needs the def": ("class A\n  def self.b\n  end\n  class << self\n    private :b\n  end\nend\n", "singleton_method<->singleton_class"),
    "one name, the later wins": ("def f\n  1\nend\ndef f\n  2\nend\n", "method<->method"),
    "field order": ("P = Struct.new(:a, :b)\n", "simple_symbol<->simple_symbol"),
}


@pytest.mark.parametrize("name", sorted(CAN_MATTER))
def test_ruby_does_not_mark_swaps_that_can_matter(name):
    src, label = CAN_MATTER[name]
    assert "reorder:" + label in _swaps(src.encode()), name


@pytest.mark.parametrize("right", ["Struct.new(:a, :b).freeze", "Struct.new", "Data.define(:a) { def b; end }", "Class.new(Z)"])
def test_unusual_struct_lines_do_not_crash(right):
    assert "reorder:assignment<->assignment" in _swaps(("A = %s\nB = 1\n" % right).encode())


def test_conditions_that_touch_the_keyword_still_build():
    for src in (b"if(x)\n  y\nend\n", b"while(x)\n  y\nend\n", b"a if(x)\n"):
        muts = [m for label, m, _ in _mutants(src, "ruby", ("code",)) if label.startswith("negate")]
        assert muts and all(b" !((x))" in m for m in muts), muts
    assert _labels(b"while true\n  y\nend\n", "ruby", ("code",)) == ["bool:true"]


def test_ruby_leaves_out_deletions_that_change_nothing_or_cannot_build():
    src = b"begin\n  g\nrescue E\n  nil\nend\ncase x\nwhen 1 then a\nelse b\nend\n"
    labels = _labels(src, "ruby", ("shrink",))
    assert "shrink:del-nil" not in labels and "shrink:del-when" not in labels and "shrink:del-rescue" in labels


def test_ruby_code_family_reaches_conditions_literals_and_nil_safety():
    src = b"def f(x)\n  return true if x.ready?\n  x = 1 if x == 2\n  x&.go ? 10 : false\nend\n"
    labels = _labels(src, "ruby", ("code",))
    for want in ("negate-if", "bool:true", "bool:false", "int+1:10", "nil-safe:&.->.", "negate-conditional", "op:==->!="):
        assert want in labels, want
    assert labels.count("negate-if") == 1, "turning `x == 2` round is the == swap already"
    assert _labels(b"m =~ /a/\n", "ruby", ("code",)) == ["op:=~->!~"]
