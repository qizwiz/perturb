#!/usr/bin/env python3
"""perturb -- ONE perturbation engine, many families. A perturbation is a DECLARATION:

    perturb(artifact, SITE, TRANSFORM) -> ORACLE -> a SURVIVING perturbation is the finding.

Extracted 2026-08-12 ("keep generalizing"). Every existing thrasher is one
FAMILY of this shape; perturb runs them over one tree-sitter engine, so a survivor is a finding
whether the perturbation was a code-operator swap, a frozen clock, or an emptied input.

WHY THIS AND NOT ts-thrash: ts-thrash mutates only CODE (operators) -- the cell mewt also owns.
perturb's genuine add is the ENVIRONMENT families that mewt has no equivalent for, because their
value is universal but their MECHANISM is idiom-coupled:
  code     swap an operator for another of its grammatical class     (reuses ts-thrash -- ONE source)
  time     freeze the clock, TYPE-AWARE: time.time()->float epoch,    (timing-assumption bugs; the
           datetime.utcnow()/timezone.now()->a datetime LITERAL        typed value is why utcnow does
           (a float would be a type-error stillborn, not a freeze)     not become a stillborn)
  absence  make an external input return NOTHING and demand the        (absence-vs-health bugs, the
           suite notice: subprocess/os -> empty                        substrate's #1 recurring shape)

Sites are ASKED of the target where possible (ts-thrash mines operator classes from the grammar);
the idiom lists for time/absence are the extensible seam (add datetime/ORM idioms per ecosystem).
The honest boundary, unchanged: EFFECTS are not askable in an effect-untyped language, and no
family invents an ORACLE -- a survivor only means something against a real test command.

  perturb FILE --test 'CMD' [--families code,time,absence] [--lang L] [--lines LO:HI] [--n N]
  perturb FILE --test 'CMD' --ca [--ca-lattice tape|tree|ndim] [--ca-dims N] [--generations G]
  perturb --selftest

Verdicts per family: killed (CMD fails) / survived (CMD passes -> the artifact is not pinned there)
/ stillborn (mutant does not build -- excluded from the rate, reported). The pristine control runs
FIRST; if it fails, perturb refuses to score (a broken harness scores nothing).

--ca is HIGHER-ORDER mutation via a CELLULAR AUTOMATON over the operator sites (JH's Prize-3 CA
turned into a mutant generator): a rule evolved from a single seed selects which sites mutate
SIMULTANEOUSLY, so a SURVIVING higher-order mutant is a COUPLED coverage gap a first-order sweep
cannot express. A CA is just a rule over a NEIGHBOURHOOD, so the lattice is a DATA choice, not an
architecture -- 1-D, n-D and the graph are the same parity engine over different neighbourhoods:
  tape  a 1-D traversal tape under an elementary rule (default Rule 30)   -- JH's own CA
  ndim  n QUANTIZED structural axes (depth, sibling-rank, subtree-size, block-nesting, op-class);
        sites are neighbours within Chebyshev-1 in all n -> structurally-similar sites co-mutate
  tree  the syntax tree AS the lattice (dimension-free -- the answer to "why not more than 2-D":
        the object is a GRAPH, so the CA lives on it and a co-mutated set is a connected subtree)
"""

import argparse
import hashlib
import json
import os
import re
import shlex
import shutil
import sys
from bisect import bisect_left
from functools import partial

# Reuse ts-thrash for the CODE family -- ONE source of operator classes, no second table to drift.
import ts_thrash as _TT
from ts_thrash import __version__, get_parser

FROZEN_FLOAT = "1754400000.0"
FROZEN_NS = "1754400000000000000"  # the same instant as an int of nanoseconds, for the *_ns clocks
FROZEN_DT = "__import__('datetime').datetime(2025, 8, 5, 12, 0, 0)"

# ---- family: TIME (typed clock freeze) -----------------------------------------------------------
FLOAT_CLOCKS = {"time", "monotonic", "perf_counter"}
INT_NS_CLOCKS = {"time_ns", "monotonic_ns", "perf_counter_ns"}  # int, not float: `& 0xFF`, `//`, range()
DATETIME_CLOCKS = {"utcnow", "now", "today", "utcfromtimestamp"}


def _call_name(node, src):
    fn = node.child_by_field_name("function")
    if fn is None:
        return None, 0
    name = src[fn.start_byte : fn.end_byte].decode("utf-8", "replace").split(".")[-1]
    args = node.child_by_field_name("arguments")
    argc = sum(1 for c in args.children if c.is_named) if args else 0
    return name, argc


def fam_time(node, src, lang):
    if lang != "python" or node.type != "call":
        return None
    name, argc = _call_name(node, src)
    if name in FLOAT_CLOCKS and argc == 0:
        return (node.start_byte, node.end_byte, FROZEN_FLOAT, "freeze-float:%s" % name)
    if name in INT_NS_CLOCKS and argc == 0:
        return (node.start_byte, node.end_byte, FROZEN_NS, "freeze-int:%s" % name)
    if name in DATETIME_CLOCKS and argc == 0:
        return (node.start_byte, node.end_byte, FROZEN_DT, "freeze-datetime:%s" % name)
    return None


# ---- family: ABSENCE (external input returns nothing) --------------------------------------------
# (call-name -> replacement expression). Idiom-coupled by design; extend per ecosystem.
ABSENCE = {
    "run": "__import__('types').SimpleNamespace(returncode=0, stdout='', stderr='')",
    "check_output": "b''",
    "listdir": "[]",
    "exists": "False",
    "isfile": "False",
    "read": "''",
}


def fam_absence(node, src, lang):
    if lang != "python" or node.type != "call":
        return None
    name, _ = _call_name(node, src)
    if name in ABSENCE:
        return (node.start_byte, node.end_byte, ABSENCE[name], "absent:%s" % name)
    return None


FAMILIES = {
    "time": fam_time,
    "absence": fam_absence,
}  # "code" handled via ts-thrash / universal

# ---- family: STRUCTURAL (tree/graph moves, 2026-08-18) --------------------------------------
# The AST is a GRAPH; these mutate its SHAPE (reorder siblings, delete a subtree) -- the moves an
# operator-swap cannot express, where the coverage signal for STRUCTURAL fixes lives.
_REORDER_TYPES = {"block", "module", "argument_list", "expression_list", "parameters"}
_COMMUTES = {"keyword_argument", "pair"}  # commute -> reorder = equivalent mutant


def _py_same_program(a, b):
    """Two neighbours whose swap changes nothing at run time, so the mutant can only ever survive:
    two plain function definitions (the grammar-agnostic path below has skipped these since it was
    written; decorated ones have another node type and still swap), and anything swapped with a
    docstring, which only stops being a docstring."""
    if a.type == "function_definition" and b.type == "function_definition":
        return True
    return "docstring" in (a.type, b.type)


def fam_reorder(node, src, lang):
    if node.type not in _REORDER_TYPES:
        return
    kids = [c for c in node.children if c.is_named]
    for i in range(len(kids) - 1):
        a, b = kids[i], kids[i + 1]
        if a.type == "comment" or b.type == "comment":
            continue
        if a.type in _COMMUTES and b.type in _COMMUTES:
            continue
        if _py_same_program(a, b):
            continue
        between = src[a.end_byte:b.start_byte]
        repl = (src[b.start_byte:b.end_byte] + between + src[a.start_byte:a.end_byte]).decode("utf-8", "replace")
        yield (a.start_byte, b.end_byte, repl, "reorder:%s<->%s" % (a.type, b.type))


def fam_shrink(node, src, lang):
    if node.type not in ("block", "module"):
        return
    # comments are not statements: deleting one (or `pass` -> `pass`) is an EQUIVALENT mutant,
    # a guaranteed false survivor
    kids = [c for c in node.children if c.is_named and c.type != "comment"]
    for i, k in enumerate(kids):
        if k.type == "docstring" and len(kids) > 1:
            continue  # like a comment: no test notices a deleted docstring unless it reads __doc__
        if len(kids) == 1:
            if src[k.start_byte:k.end_byte] != b"pass":
                yield (k.start_byte, k.end_byte, "pass", "shrink:del-%s" % k.type)
        elif i + 1 < len(kids):
            yield (k.start_byte, kids[i + 1].start_byte, "", "shrink:del-%s" % k.type)
        else:
            yield (k.start_byte, k.end_byte, "", "shrink:del-%s" % k.type)


STRUCT_FAMILIES = {"reorder": fam_reorder, "shrink": fam_shrink}

# ---- STRUCTURAL, GRAMMAR-AGNOSTIC ---------------------------------------------------------------
# The two functions above know their containers BY NAME, and the names are Python's (Lean shares
# `module`). Ruby calls the same things `program`, `body_statement`, `then`, `block_body`; every
# grammar has its own words, so a longer name list would only move the gap to the next language.
# For every other language the PARSER is asked instead: write a container's child out twice -- if
# the result still parses and the container simply gained one child, it holds a repeatable
# sequence, i.e. statements. Comma lists need no question: the commas are in the tree.
_NAMED_SHAPES = {"python", "lean"}
_LIST_COMMUTES = _COMMUTES | {
    "keyword_parameter", "keyed_element", "field_initializer", "shorthand_field_initializer",
    "import_specifier", "export_specifier", "keyword_pattern",
}
_LIST_CONTAINERS_COMMUTE = {"exceptions", "when", "use_list"}  # `rescue A, B`; `when 1, 2`; `use m::{a, b}`
# arguments and parameters whose place is fixed by their KIND (`f(x, key: 1, &blk)`): they swap only
# with their own kind, or the mutant does not build
_FIXED_PLACE = re.compile(
    r"pair$|keyword|named|hash_splat|block_argument|forward_|(optional|default|splat|rest|variadic|block)\w*_parameter"
)
# swapping two function DEFINITIONS changes nothing at run time -> equivalent mutant
_DEFINITION = re.compile(r"(singleton_)?(function|method|constructor)(_definition|_declaration|_item)?$")
# repeatable, but not statements: the pieces of a literal ...
_LITERAL = re.compile(r"string|symbol|regex|char|template|text|heredoc|interpolation")
# ... the markers attached to a declaration (`const`, `pub`, `@Override`, `#[test]`) or a stray `;`.
# Ruby's `return nil if x` is an `if_modifier`: a statement, whatever the name says.
_MARKER = re.compile(
    r"^(?!(if|unless|while|until|rescue)_)\w*(modifier|qualifier|specifier|attribute|annotation|decorator)"
    r"|empty_statement"
)


def _units(node):
    """[child, end, slot, tokens-before] for each named non-comment child. `slot`: the child fills a
    one-off role (a condition, a name), so it is not an item of a sequence. An extra that is NOT a
    comment (a Ruby heredoc body) belongs to the statement before it and has to travel with it."""
    fields = [node.field_name_for_child(i) for i in range(node.child_count)]
    out, toks = [], []
    for i, c in enumerate(node.children):
        if c.is_extra:
            if "comment" not in c.type and out:
                out[-1][1] = c.end_byte
        elif c.is_named:
            out.append([c, c.end_byte, fields[i] is not None and fields.count(fields[i]) == 1, toks])
            toks = []
        else:
            toks.append(c.type)
    return out


def _is_statement(unit):
    return not unit[2] and not _MARKER.search(unit[0].type)


def _holds_sequence(node, src, lang, was):
    """Ask the grammar: does `node` still parse, with exactly one more child, when one of its
    children is written out twice?"""
    items = [u for u in _units(node) if _is_statement(u)]
    for item in items[:1] + items[1:][-1:]:  # the last too: a file can open with a one-off (`<?php`)
        start, end = item[0].start_byte, item[1]
        indent = src[src.rfind(b"\n", 0, start) + 1 : start]
        indent = indent if not indent.strip() else b""
        for sep in (b"\n", b";\n"):
            twice = src[:end] + sep + indent + src[start:end] + src[end:]
            root = get_parser(lang).parse(twice).root_node
            if root.has_error:
                continue
            n = root.descendant_for_byte_range(node.start_byte, node.start_byte)
            while n is not None and n.start_byte == node.start_byte:
                if n.type == node.type and len(_units(n)) == was + 1:
                    return True
                n = n.parent
    return False


def _sequence_types(root, src, lang):
    """The node types that hold statements in this file, asked of the parser (a few tries per type,
    since one instance can be an exception: a lone Rust tail expression cannot be repeated). Reads
    the WHOLE file, so `--lines` never changes what counts as a container."""
    found, tries = set(), {}
    for node in _walk(root):
        if node.type in found or not node.is_named or node.child_count == 0:
            continue
        if _LITERAL.search(node.type) or _MARKER.search(node.type) or node.children[0].type in ("(", "[", "|"):
            continue  # `(` a Lisp form, `[` a literal, `|` Ruby block parameters: not a block
        units = _units(node)
        key = (node.type, units[0][0].type if units else None)
        if not units or tries.get(key, 0) >= 3:
            continue
        tries[key] = tries.get(key, 0) + 1
        if _holds_sequence(node, src, lang, len(units)):
            found.add(node.type)
    return found


# ---- RUBY: swaps that probably cannot matter -----------------------------------------------------
# On Ruby many uncaught swaps moved two things whose order hardly ever matters, and a person reading
# them reached the real gaps last. These rules recognise such a swap when both sides look like plain
# assignments or definitions. They are NOT proofs, and in Ruby cannot be: `private`, `attr_reader`,
# `inherited`, even a bare word can run a program's own code. An earlier version left these swaps out
# and two rounds of attack kept finding real gaps it hid. So the swap is still tried, scored and
# reported; it is marked and listed last.
MAYBE_HARMLESS = " order-unlikely-to-matter"
_RB_VALUE = {
    "identifier", "instance_variable", "class_variable", "global_variable", "integer", "float", "simple_symbol",
    "hash_key_symbol", "nil", "true", "false", "self", "array", "hash", "pair", "string", "string_content",
    "escape_sequence", "string_array", "symbol_array", "bare_string", "bare_symbol",
}
_RB_NAME = {"identifier", "instance_variable", "class_variable", "global_variable", "constant"}
_RB_DECLARES = {b"attr_reader": (b"",), b"attr_writer": (b"=",), b"attr_accessor": (b"", b"=")}
_RB_NAME_LISTS = set(_RB_DECLARES) | {b"private", b"public", b"protected", b"module_function", b"private_constant"}


def _txt(node, src):
    return src[node.start_byte : node.end_byte]


def _rb_name(node, src):
    """`f` or `self.f`; of two definitions with one name, the later wins."""
    return node.type, _txt(node.child_by_field_name("name"), src)


def _rb_names(node, src):
    return {_txt(n, src) for n in _walk(node) if n.type in _RB_NAME}


def _rb_locals(node, src):
    """Names bound as variables BEFORE `node` in its method. Any other bare word may be a method call."""
    scope = node
    while scope.parent is not None and scope.type not in ("method", "singleton_method", "class", "module", "program"):
        scope = scope.parent
    out = set()
    for n in _walk(scope):
        if n.start_byte >= node.start_byte:
            continue
        if n.type.endswith("_parameters") or n.type == "exception_variable":
            out |= _rb_names(n, src)
        elif n.type == "assignment" and n.end_byte <= node.start_byte:
            left = n.child_by_field_name("left")
            out |= {_txt(left, src)} if left is not None and left.type == "identifier" else set()
    return out


def _rb_plain(node, src, local):
    """A value that runs no code: literals, variables, and lists or hashes of them. Not a constant, which
    can be missing or load a file, and not `{name:}`, which reads a variable or calls a method."""
    return all(
        n.type in _RB_VALUE
        and (n.type != "identifier" or _txt(n, src) in local)
        and (n.type != "pair" or n.child_by_field_name("value") is not None)
        for n in _walk(node)
        if n.is_named
    )


def _rb_quiet(node, src):
    """The one name `x = plain value` writes (or @x, X), else None."""
    if node.type != "assignment":
        return None
    left, right = node.child_by_field_name("left"), node.child_by_field_name("right")
    if left is None or right is None or left.type not in ("identifier", "instance_variable", "constant"):
        return None
    return {_txt(left, src)} if _rb_plain(right, src, _rb_locals(node, src)) else None


def _rb_declares(node, src, inside=False):
    """(names defined, names needed right away) for a definition that runs no other code, else None. A
    class with a superclass does run some: the parent's `inherited`, which may keep a list in order.
    `inside` another definition a bare `private` is fine too: the order in there stays put."""
    if inside and node.type == "identifier" and _txt(node, src) in _RB_NAME_LISTS:
        return set(), set()
    if node.type in ("method", "singleton_method"):
        obj = node.child_by_field_name("object")
        if obj is not None and obj.type != "self":
            return None
        return {(b"self." if obj else b"") + _txt(node.child_by_field_name("name"), src)}, set()
    if node.type == "assignment":
        left, right = node.child_by_field_name("left"), node.child_by_field_name("right")
        if left is None or right is None or left.type != "constant":
            return None
        struct = re.fullmatch(rb"(Struct\.new|Data\.define)\((\s*:\w+\s*,?)+\)", _txt(right, src))
        return ({_txt(left, src)}, set()) if struct or _rb_plain(right, src, set()) else None
    if node.type == "call" and node.child_by_field_name("receiver") is None:
        ends = _RB_DECLARES.get(_txt(node.child_by_field_name("method"), src))
        args = node.child_by_field_name("arguments")
        if ends and args is not None and all(c.type == "simple_symbol" for c in args.children if c.is_named):
            return {_txt(c, src)[1:] + e for c in args.children if c.is_named for e in ends}, set()
        return None
    if node.type in ("class", "module", "singleton_class"):
        name, value = node.child_by_field_name("name"), node.child_by_field_name("value")
        if node.child_by_field_name("superclass") is not None or (value is not None and value.type != "self"):
            return None
        names, needs = set(), set()
        body = node.child_by_field_name("body")
        for c in body.children if body is not None else ():
            if c.is_named and not c.is_extra:
                inner = _rb_declares(c, src, inside=True)
                if inner is None:
                    return None
                names |= inner[0]
                needs |= inner[1]
        if name is None:  # class << self
            return {b"self." + n for n in names}, needs
        # `class A::B` defines B and needs A; both count as touched, so nothing naming either is dropped
        parts = _rb_names(name, src)
        return parts, needs | (parts if name.type != "constant" else set())
    return None


def _rb_literals(when, src):
    """(kind, values) of a `when` that lists only whole numbers, only symbols, or only plain strings."""
    pats = [p for c in when.children if c.type == "pattern" for p in c.children if p.is_named]
    kinds = {p.type for p in pats}
    if len(kinds) != 1 or not kinds <= {"integer", "simple_symbol", "string"}:
        return None
    if kinds == {"integer"}:
        return ("integer", {int(_txt(p, src)) for p in pats}) if all(re.fullmatch(rb"0|[1-9]\d{0,17}", _txt(p, src)) for p in pats) else None
    if kinds == {"string"}:
        if any(_txt(p, src)[:1] not in (b"'", b'"') or [n.type for n in p.children if n.is_named] != ["string_content"]
               for p in pats):
            return None
        return "string", {_txt(p, src)[1:-1] for p in pats}
    return "simple_symbol", {_txt(p, src) for p in pats}


def _rb_same_program(container, a, b, src, listed):
    """True when swapping neighbours `a` and `b` probably changes nothing (see MAYBE_HARMLESS)."""
    if listed:  # names in a declaration: attr_reader :a, :b
        call = container.parent
        if call is None or call.type != "call" or call.child_by_field_name("receiver") is not None:
            return False
        return _txt(call.child_by_field_name("method"), src) in _RB_NAME_LISTS and a.type == b.type == "simple_symbol"
    if a.type == b.type == "when":
        x, y = _rb_literals(a, src), _rb_literals(b, src)
        return x is not None and y is not None and x[0] == y[0] and not x[1] & y[1]
    owner = container.parent
    top = container.type == "program" or (owner is not None and owner.type in ("class", "module", "singleton_class"))
    if top:
        x, y = _rb_declares(a, src), _rb_declares(b, src)
        if x and y and not (x[0] & y[0] or x[0] & y[1] or y[0] & x[1]):
            return True
    last = [c for c in container.children if c.is_named and not c.is_extra and c.type not in _RB_CLAUSES | {"empty_statement"}][-1]
    ignored = top or (owner is not None and owner.type == "method" and _txt(owner.child_by_field_name("name"), src) == b"initialize")
    if last == b and not ignored:  # the swap changes the value handed back
        return False
    x, y = _rb_quiet(a, src), _rb_quiet(b, src)
    return bool(x and y) and not (x & _rb_names(b, src) or y & _rb_names(a, src))


# clauses Ruby wants in one order, which the parser accepts in any
_RB_CLAUSES = {"rescue", "else", "ensure"}


def _rb_can_go(node, siblings):
    """A lone `nil` is what an empty body returns anyway; the only `when`, or the only `rescue` before
    an `else`, cannot be left out."""
    if node.type == "nil":
        return len(siblings) > 1
    if node.type == "when" or (node.type == "rescue" and "else" in siblings):
        return siblings.count(node.type) > 1
    return True


def fam_reorder_general(node, src, seqs, lang=None):
    units = _units(node)
    for (a, a_end, a_slot, _), (b, b_end, b_slot, toks) in zip(units, units[1:]):
        if a_slot or b_slot:
            continue
        if toks == [","]:
            if node.type in _LIST_CONTAINERS_COMMUTE or (a.type in _LIST_COMMUTES and b.type in _LIST_COMMUTES):
                continue
            if a.type != b.type and (_FIXED_PLACE.search(a.type) or _FIXED_PLACE.search(b.type)):
                continue
        elif node.type in seqs and all(t in (";", "\n") for t in toks):
            if _MARKER.search(a.type) or _MARKER.search(b.type) or b.type == "uninterpreted":
                continue
            if _DEFINITION.match(a.type) and _DEFINITION.match(b.type) and not (lang == "ruby" and _rb_name(a, src) == _rb_name(b, src)):
                continue
        else:
            continue
        note = ""
        if lang == "ruby":
            if a.type != b.type and a.type in _RB_CLAUSES and b.type in _RB_CLAUSES:
                continue
            if _rb_same_program(node, a, b, src, toks == [","]):
                note = MAYBE_HARMLESS
        repl = src[b.start_byte:b_end] + src[a_end:b.start_byte] + src[a.start_byte:a_end]
        if repl != src[a.start_byte:b_end]:  # f(x, x)
            yield (a.start_byte, b_end, repl, "reorder:%s<->%s%s" % (a.type, b.type, note), False)


def _heredoc_ends(root):
    """[(opener start, body end)] for a file's heredocs. The grammar hangs a body wherever the next
    line happens to fall, often outside the statement that opened it; openers and bodies pair up in
    the order they are written."""
    openers, bodies = [], []
    for n in _walk(root):
        if n.type == "heredoc_beginning":
            openers.append(n.start_byte)
        elif n.type == "heredoc_body":
            bodies.append((n.start_byte, n.end_byte))
    if len(openers) != len(bodies):
        return []
    return [(o, b, e) for o, (b, e) in zip(sorted(openers), sorted(bodies))]


def fam_shrink_general(node, src, seqs, heredocs=(), lang=None):
    """Delete one statement: its own text, the bodies of heredocs it opens, and the blank after it.
    A comment stays where it is. It used to go too, and the check that a deletion removed only its
    statement then refused the edit, so a statement above a documented method was never tried."""
    if node.type not in seqs:
        return
    units = _units(node)
    for i, u in enumerate(units):
        if not _is_statement(u) or u[0].type == "uninterpreted":  # text after __END__
            continue
        if lang == "ruby" and not _rb_can_go(u[0], [v[0].type for v in units]):
            continue
        start, end = u[0].start_byte, u[1]
        for opener, body, body_end in heredocs:
            if start <= opener < u[0].end_byte and body_end > end:
                if src[end:body].strip():
                    break  # something else shares the line: not one contiguous edit
                end = body_end
        else:
            if i + 1 < len(units):
                rest = src[end : units[i + 1][0].start_byte]
                semi = rest.lstrip(b" \t")[:1] == b";"
                if semi:
                    end += rest.index(b";") + 1
                    rest = src[end : units[i + 1][0].start_byte]
                if rest.lstrip().startswith(b"=begin"):  # has to stay at the start of its line
                    rest = rest[: rest.index(b"=begin")].rstrip(b"\n")
                end += len(rest) - len(rest.lstrip())
            yield (start, end, b"", "shrink:del-%s" % u[0].type, True)


def _nodes_within(node, start, end):
    """How many tree nodes lie wholly inside [start, end)."""
    if node.end_byte <= start or node.start_byte >= end:
        return 0
    if start <= node.start_byte and node.end_byte <= end:
        return node.descendant_count
    return sum(_nodes_within(c, start, end) for c in node.children)


def structural_general(root, src, lang, fams, lo, hi):
    """reorder/shrink for any grammar. A mutant is kept only if it parses clean AND the tree changed
    by just the intended edit -- a splice can parse and still mean something else (text of a
    heredoc that lost its opener reads as method calls)."""
    gens = [(f, g) for f, g in (("reorder", fam_reorder_general), ("shrink", fam_shrink_general)) if f in fams]
    if not gens:
        return
    seqs = _sequence_types(root, src, lang)
    shrink = partial(fam_shrink_general, heredocs=_heredoc_ends(root), lang=lang)
    gens = [(f, shrink if f == "shrink" else partial(g, lang=lang)) for f, g in gens]
    for node in _walk(root):
        for fam, gen in gens:
            for start, end, repl, label, removed in gen(node, src, seqs):
                line = src.count(b"\n", 0, start) + 1
                if not lo <= line <= hi:
                    continue
                new = get_parser(lang).parse(src[:start] + repl + src[end:]).root_node
                gone = _nodes_within(root, start, end) if removed else 0
                lost = root.descendant_count - gone - new.descendant_count
                # an emptied container, its wrapper and a `;` may go with the last statement
                if new.has_error or not 0 <= lost <= (3 if removed else 0):
                    continue
                yield (start, end, repl.decode("utf-8", "replace"), fam, "%s L%d %s" % (fam, line, label))


# ---- family: CODE, GRAMMAR-AGNOSTIC ------------------------------------------------------------
# For any language WITHOUT a ts-thrash table (Rust, C, JS, Java, ...): mutate operator GLYPHS.
# The insight that makes this need no per-language table -- operator glyphs are shared across the
# whole C-family + Python, and tree-sitter emits them as UNNAMED tokens sitting BETWEEN two named
# operands. So "an operator in binary position" is a purely structural query, and the swap targets
# are a universal glyph algebra. (Tabled langs keep ts-thrash's richer mutators -- ONE source.)
SWAP_GLYPH = {
    "==": ["!="],
    "!=": ["=="],
    "===": ["!=="],
    "!==": ["==="],  # JS/TS strict equality -- adversarially found missing (the loose
    #                                  == was mutated, the STANDARD === was skipped, so "any tree-sitter
    #                                  language" was Potemkin for JS/TS until this line).
    "<": [">", "<="],
    ">": ["<", ">="],
    "<=": [">=", "<"],
    ">=": ["<=", ">"],
    "&&": ["||"],
    "||": ["&&"],
    "and": ["or"],
    "or": ["and"],
    "+": ["-"],
    "-": ["+"],
    "*": ["/"],
    "/": ["*"],
    "%": ["*"],
    "=~": ["!~"],
    "!~": ["=~"],
}


def fam_code_ruby(node, src, lang):
    """What ts-thrash's tables do for Python and Go, for Ruby: turn a condition round, flip true and
    false, add one to a number; and `&.` -> `.`, which asks whether a test ever passes nil there."""
    if lang != "ruby":
        return
    cond = node.child_by_field_name("condition")
    if cond is not None and node.type in _RB_CONDITIONS and cond.type not in ("true", "false"):
        op = _txt(cond.children[1], src).decode() if cond.type == "binary" and cond.child_count == 3 else None
        if op is None or _TT.COMPLEMENT.get(op) not in SWAP_GLYPH.get(op, ()):  # else the swap is this change already
            text = _txt(cond, src).decode("utf-8", "replace")
            gap = " " if src[cond.start_byte - 1 : cond.start_byte].isalpha() else ""  # `if(x)`
            yield (cond.start_byte, cond.end_byte, "%s!(%s)" % (gap, text), "negate-%s" % node.type.replace("_modifier", ""))
    elif node.type in ("true", "false") and node.is_named:
        other = "false" if node.type == "true" else "true"
        yield (node.start_byte, node.end_byte, other, "bool:%s" % node.type)
    elif node.type == "integer":
        text = _txt(node, src).decode()
        if re.fullmatch(r"0|[1-9]\d{0,17}", text):  # not 0x1f, 010 or 1_000
            yield (node.start_byte, node.end_byte, str(int(text) + 1), "int+1:%s" % text)
    elif node.type == "call":
        for c in node.children:
            if c.type == "&.":
                yield (c.start_byte, c.end_byte, ".", "nil-safe:&.->.")


_RB_CONDITIONS = {
    "if", "unless", "elsif", "while", "until", "conditional",
    "if_modifier", "unless_modifier", "while_modifier", "until_modifier",
}


def fam_code_universal(node, src, lang):
    """Yield (start, end, repl, label) for each operator token of `node` that sits in BINARY
    position (a named sibling on each side -- so never a unary minus, never a type/generic '<').
    """
    kids = node.children
    for i, c in enumerate(kids):
        if c.is_named:
            continue
        glyph = src[c.start_byte : c.end_byte].decode("utf-8", "replace")
        if glyph not in SWAP_GLYPH:
            continue
        prev_named = any(k.is_named for k in kids[:i])
        next_named = any(k.is_named for k in kids[i + 1 :])
        if not (prev_named and next_named):
            continue
        for repl in SWAP_GLYPH[glyph]:
            if not _TT.has_token(lang, repl):  # Ruby has `===` but no `!==`
                continue
            yield (c.start_byte, c.end_byte, repl, "op:%s->%s" % (glyph, repl))


LEAN_PROOF_SWAPS = {
    "mp": "mpr",
    "mpr": "mp",  # Iff direction (h.mp <-> h.mpr) -- the commonest LLM proof error
    "inl": "inr",
    "inr": "inl",  # Or.inl / Or.inr
    "left": "right",
    "right": "left",  # And / conjunction projections
    "fst": "snd",
    "snd": "fst",  # product projections
    "le": "lt",
    "lt": "le",  # order predicates the LLM confuses (<= vs <)
}


def fam_lean_proof(node, src, lang):
    """Yield (start, end, repl, label) for Lean PROOF-token swaps -- direction/projection tokens the
    LLM commonly gets backwards (Iff .mp/.mpr, Or .inl/.inr, .left/.right, .fst/.snd, le/lt). These
    are NAMED identifier leaves (fam_code_universal sees only UNNAMED glyphs), so they need this
    branch. For proof-SEARCH the kernel is the filter, so the swap is unconditional on the token.
    """
    if lang != "lean" or node.child_count != 0 or not node.is_named:
        return
    text = src[node.start_byte : node.end_byte].decode("utf-8", "replace")
    # the lean grammar tokenizes a projection like `h.mpr` as ONE dotted identifier, so the
    # swappable token is the segment AFTER the last dot -- mutate just that segment's byte span.
    tail = text.rsplit(".", 1)[-1]
    if tail in LEAN_PROOF_SWAPS:
        rep = LEAN_PROOF_SWAPS[tail]
        off = node.end_byte - len(tail.encode())
        yield (off, node.end_byte, rep, "lean:%s->%s" % (tail, rep))


def _parses_clean(src_bytes, lang):
    """Language-agnostic 'does it build' proxy: the mutant re-parses with no ERROR/MISSING node.
    (For python the engine also has compile(); for Rust/Go/etc this is the portable gate.)
    """
    root = get_parser(lang).parse(src_bytes).root_node
    if not root.has_error:
        return True  # the parser's own flag: nothing below can be ERROR or MISSING, so skip the walk
    for n in _walk(root):
        if n.type == "ERROR" or n.is_missing:
            return False
    return True


def _walk(node):
    yield node
    for c in node.children:
        yield from _walk(c)


def candidates(src_bytes, tree, lang, families, lo, hi):
    out = []
    table = _TT.LANG.get(lang, {})
    if "code" in families and table:
        for c in _TT.candidates(tree, src_bytes, table, lo, hi):
            out.append((c[0], c[1], c[2], "code", "%s L%d %s" % ("code", c[3], c[4])))
    elif "code" in families:  # untabled language -> universal glyph mutation
        breaks = [i for i, b in enumerate(src_bytes) if b == 10]
        for node in _walk(tree.root_node):
            for fam in (fam_code_universal, fam_lean_proof, fam_code_ruby):
                for start, end, repl, lab in fam(node, src_bytes, lang):
                    ln = bisect_left(breaks, start) + 1  # of the token: an `a &&\n b ||\n c` spans lines
                    if lo <= ln <= hi:
                        out.append((start, end, repl, "code", "code L%d %s" % (ln, lab)))
    envfams = [(f, FAMILIES[f]) for f in families if f in FAMILIES]
    if envfams:
        for node in _walk(tree.root_node):
            ln = node.start_point[0] + 1
            if not (lo <= ln <= hi):
                continue
            for fam, fn in envfams:
                r = fn(node, src_bytes, lang)
                if r:
                    out.append((r[0], r[1], r[2], fam, "%s L%d %s" % (fam, ln, r[3])))
    structfams = [(f, STRUCT_FAMILIES[f]) for f in families if f in STRUCT_FAMILIES]
    if structfams and lang not in _NAMED_SHAPES:
        out.extend(structural_general(tree.root_node, src_bytes, lang, families, lo, hi))
    elif structfams:
        for node in _walk(tree.root_node):
            ln = node.start_point[0] + 1
            if not (lo <= ln <= hi):
                continue
            for fam, fn in structfams:
                for r in (fn(node, src_bytes, lang) or []):
                    if not _parses_clean(src_bytes[:r[0]] + r[2].encode() + src_bytes[r[1]:], lang):
                        continue
                    out.append((r[0], r[1], r[2], fam, "%s L%d %s" % (fam, ln, r[3])))
    seen, uniq = set(), []
    for c in out:
        k = (c[0], c[1], c[2])
        if k not in seen:
            seen.add(k)
            uniq.append(c)
    return uniq


# The .pyc-staleness guard (distinct whole-second mtime per mutant + an oracle that writes no
# bytecode) lives in ts-thrash -- ONE source, so both tools score the program actually written.
_write_mutant = _TT.write_mutant
_ORACLE_ENV = _TT.ORACLE_ENV


def run_oracle(cmd, cwd, timeout):
    # ts-thrash's runner: own process group, the whole tree is killed on timeout
    return _TT.run_oracle(cmd, cwd, timeout)


# build-failure markers for languages that have no ts-thrash table
# (a `%s` is the file's name). Ruby has to be complaining about THIS file: a library with an error
# class of its own called SyntaxError prints that word whenever a test catches a change.
STILLBORN = {"ruby": (r"(?<![\w-])%s:\d+: [^\n]*(syntax error|\(SyntaxError\))",)}


def _stillborn_marks(lang, path=""):
    """What the oracle prints when a mutant does not build: text, or a pattern for an untabled language."""
    if lang in STILLBORN:
        return tuple(re.compile(m % re.escape(os.path.basename(path))) for m in STILLBORN[lang])
    return tuple(_TT.LANG.get(lang, {}).get("stillborn_markers", ()))


def classify_verdict(rc, out, stillborn_marks):
    """The pure oracle-verdict decision, extracted from the I/O sweeps so it is unit-testable and
    SHARED by sweep + ca_sweep: rc==0 -> survived; a build-failure marker in the output -> stillborn
    (excluded from the rate); otherwise the test failed -> killed."""
    if rc == 0:
        return "survived"
    if any(m in out if isinstance(m, str) else m.search(out) for m in stillborn_marks):
        return "stillborn"
    return "killed"


# ---- CA mode: HIGHER-ORDER mutants generated by an elementary cellular automaton over the ----
# operator tape. The mutable sites (in traversal order) are the CA's 1-D lattice; an elementary
# rule (default 30 -- JH's Prize-3 CA, and a bona-fide PRNG) evolved from a single-cell seed emits,
# per generation, a mask that selects which sites mutate SIMULTANEOUSLY. gen 0 = a 1-site (FOM)
# mutant; the order grows with each generation. A SURVIVING higher-order mutant is a coupled
# coverage gap -- k operator sites that, changed together, the suite does not catch -- which a
# first-order sweep cannot express. Deterministic + reproducible from (rule, seed), unlike random HOM.
def elementary_ca(rule, row, gens):
    """Yield `gens` successive rows of elementary CA `rule` over `row` (wrapped lattice)."""
    length = len(row)
    cur = list(row)
    for _ in range(gens):
        yield list(cur)
        cur = [
            (
                rule
                >> (
                    (cur[(i - 1) % length] << 2) | (cur[i] << 1) | cur[(i + 1) % length]
                )
            )
            & 1
            for i in range(length)
        ]


def _one_per_site(cands):
    """One canonical swap per site, with NO two sites overlapping -- a HOM splices them all at
    once, and an enclosing edit (negate-if over `a < b`) would clobber or misalign an inner one
    (op:< inside it). Narrowest span wins, so operator sites beat the conditions that hold them;
    ties keep the first replacement. Returned in start order."""
    kept = []
    for c in sorted(cands, key=lambda x: (x[1] - x[0], x[0])):
        if all(c[1] <= k[0] or c[0] >= k[1] for k in kept):
            kept.append(c)
    return sorted(kept, key=lambda x: x[0])


def _apply_multi(src, edits):
    """Splice several non-overlapping (start, end, repl) edits into one mutant. Descending order
    keeps earlier byte offsets valid as later ones are replaced."""
    edits = sorted(edits, key=lambda e: e[0], reverse=True)
    for later, earlier in zip(edits, edits[1:]):
        if earlier[1] > later[0]:
            raise ValueError("overlapping edits %r and %r" % (earlier[:2], later[:2]))
    for start, end, repl in edits:
        src = src[:start] + repl.encode() + src[end:]
    return src


def _tree_graph(root):
    """The syntax tree AS a graph: nodes keyed by (start, end, type) (tree-sitter node objects are
    transient, so identity must be by span+type); adjacency = parent<->child edges. This is the
    dimension-free lattice -- the answer to 'why not more than 2-D': the object is a GRAPH, so the
    CA lives on it directly rather than on any fixed-D projection of it."""
    ids: dict = {}
    adj: dict = {}
    order: list = []

    def reg(n):
        k = (n.start_byte, n.end_byte, n.type)
        if k not in ids:
            ids[k] = len(order)
            order.append(k)
            adj[ids[k]] = set()
        return ids[k]

    stack = [root]
    reg(root)
    while stack:
        n = stack.pop()
        ni = reg(n)
        for c in n.children:
            ci = reg(c)
            adj[ni].add(ci)
            adj[ci].add(ni)
            stack.append(c)
    return order, adj, ids


def _node_id_at(root, ids, start, end):
    """id of the DEEPEST node whose span contains [start, end) -- the site's cell in the tree graph."""
    node, key = root, (root.start_byte, root.end_byte, root.type)
    changed = True
    while changed:
        changed = False
        for c in node.children:
            if c.start_byte <= start and c.end_byte >= end:
                node, key, changed = c, (c.start_byte, c.end_byte, c.type), True
                break
    return ids.get(key)


def ca_graph_parity(adj, seed_ids, gens):
    """PARITY rule on the tree graph: a node lives next iff an ODD number of its tree-neighbours
    (parent + children) is live. Totalistic, so it handles arbitrary arity = arbitrary local
    dimension; additive, so it is deterministic and seed-reproducible like the 1-D/2-D additive rules.
    """
    cur = set(seed_ids)
    for _ in range(gens):
        yield set(cur)
        cnt: dict = {}
        for nid in cur:
            for m in adj.get(nid, ()):
                cnt[m] = cnt.get(m, 0) + 1
        cur = {nid for nid, c in cnt.items() if c & 1}


def _depth_at(root, start, end):
    """Depth of the DEEPEST tree node whose byte span contains [start, end) -- the site's y in the
    tree's natural 2-D embedding (y = nesting depth, x = reading position)."""
    node, depth, changed = root, 0, True
    while changed:
        changed = False
        for c in node.children:
            if c.start_byte <= start and c.end_byte >= end:
                node, depth, changed = c, depth + 1, True
                break
    return depth


def _masks_1d(sites, rule, gens, seed_index):
    """A traversal-order tape (lossy: DFS-adjacent, not structure-adjacent) under elementary `rule`."""
    length = len(sites)
    seed = [0] * length
    seed[seed_index if seed_index is not None else length // 2] = 1
    for row in elementary_ca(rule, seed, gens):
        yield [i for i in range(length) if row[i]]


def _find_node(root, start, end):
    node, changed = root, True
    while changed:
        changed = False
        for c in node.children:
            if c.start_byte <= start and c.end_byte >= end:
                node, changed = c, True
                break
    return node


BLOCK_TYPES = {
    "function_definition",
    "function_declaration",
    "function_item",
    "if_statement",
    "for_statement",
    "while_statement",
    "block",
    "if_expression",
    "match_expression",
    "method_declaration",
    "func_literal",
    "closure_expression",
    "match_arm",
}


def _op_class(label):
    if "op:" in label:
        op = label.split("op:")[1].split("->")[0]
        if op in ("==", "!=", "<", ">", "<=", ">="):
            return 0
        if op in ("&&", "||", "and", "or"):
            return 1
        return 2
    return 3


def _site_features(sites, root):
    """Per-site QUANTIZED structural axes -- small-range so many sites SHARE cells (a raw position
    rank is unique per site and would defeat clustering). Axes: nesting depth, sibling rank, log2
    subtree-size, block-nesting (fn/if/for ancestors), operator class. n-D = take the first n.
    """
    feats = []
    for c in sites:
        node = _find_node(root, c[0], c[1])
        depth, sib, blocks = 0, 0, 0
        n = node
        while n.parent is not None:
            depth += 1
            n = n.parent
        p = node.parent
        if p is not None:
            for r, ch in enumerate(p.children):
                if (ch.start_byte, ch.end_byte, ch.type) == (
                    node.start_byte,
                    node.end_byte,
                    node.type,
                ):
                    sib = r
                    break
        n = node
        while n is not None:
            if n.type in BLOCK_TYPES:
                blocks += 1
            n = n.parent
        sub = (node.end_byte - node.start_byte).bit_length()
        feats.append(
            (depth, min(sib, 12), min(sub, 14), min(blocks, 12), _op_class(c[4]))
        )
    return feats


def _masks_ndim(sites, root, dims, gens, seed_index):
    """n-D structural lattice: sites are neighbours iff within Chebyshev-1 in ALL `dims` feature
    axes. Same parity engine as the tree graph -- dimension is a DATA choice, not an architecture.
    """
    feats = [f[:dims] for f in _site_features(sites, root)]
    adj: dict = {i: set() for i in range(len(sites))}
    for i in range(len(sites)):
        for j in range(i + 1, len(sites)):
            if all(abs(a - b) <= 1 for a, b in zip(feats[i], feats[j])):
                adj[i].add(j)
                adj[j].add(i)
    seed = seed_index if seed_index is not None else len(sites) // 2
    for live in ca_graph_parity(adj, {seed}, gens):
        yield sorted(live)


def _masks_tree(sites, root, gens, seed_index):
    """The syntax tree AS the lattice (dimension-free): parity propagates along parent<->child edges
    over ALL nodes; a site co-mutates when its node is live -> a connected-subtree HOM.
    """
    order, adj, ids = _tree_graph(root)
    site_node = [_node_id_at(root, ids, c[0], c[1]) for c in sites]
    node2site = {nid: i for i, nid in enumerate(site_node) if nid is not None}
    seed = site_node[seed_index if seed_index is not None else len(sites) // 2]
    seeds = {seed} if seed is not None else set()
    for live in ca_graph_parity(adj, seeds, gens):
        yield [node2site[nid] for nid in live if nid in node2site]


PRISTINE_LIMIT = 1800  # the unchanged suite gets this long when --timeout is not given
SEARCH_LIMIT = 180     # --search: a failing original says nothing about how long a passing one takes


def _time_limit(user, pristine_secs, search):
    """How long each changed run may take. A change can make the tests loop forever, and a fixed 180
    seconds per hang turned a suite that takes one second into minutes of waiting. Without --timeout
    the limit follows the suite: ten times the unchanged run, and never under ten seconds."""
    if user is not None:
        return user
    if search:
        return SEARCH_LIMIT
    return max(10, int(pristine_secs * 10) + 1)


def _control_gate(test_cmd, cwd, timeout, search):
    """Run the pristine control. Normal (mutation-testing) mode: the pristine MUST pass or abort
    (a failing baseline makes every 'kill' meaningless). SEARCH (proof-repair) mode INVERTS the
    premise: the pristine is EXPECTED to fail, and a surviving mutant (test PASSes) is a REPAIR;
    an already-passing pristine means there is nothing to search. Returns (proceed, early_rc, limit):
    limit is the time each changed run then gets (see _time_limit).
    """
    rc, out, secs = run_oracle(test_cmd, cwd, timeout if timeout is not None else PRISTINE_LIMIT)
    limit = _time_limit(timeout, secs, search)
    if search:
        if rc == 0:
            print(
                json.dumps(
                    {
                        "event": "control-pristine",
                        "verdict": "pass",
                        "note": "SEARCH: pristine already passes -- nothing to repair",
                    }
                )
            )
            return False, 0, limit
        print(
            json.dumps(
                {
                    "event": "control-pristine",
                    "verdict": "fail",
                    "secs": secs,
                    "note": "SEARCH: failing pristine is the premise; a survivor is a REPAIR",
                }
            )
        )
        return True, None, limit
    if rc != 0:
        print(
            json.dumps(
                {
                    "event": "HARNESS-ERROR",
                    "control": "pristine",
                    "tail": out.strip().splitlines()[-1][:160] if out.strip() else "",
                }
            )
        )
        print(
            "perturb: the test command fails on the unchanged file, so nothing was tried. It ran in %s "
            "(--cwd changes that). Its last line: %s"
            % (os.path.abspath(cwd), out.strip().splitlines()[-1][:160] if out.strip() else "(no output)"),
            file=sys.stderr,
        )
        return False, 2, limit
    print(json.dumps({"event": "control-pristine", "verdict": "pass", "secs": secs, "limit": limit}))
    return True, None, limit


def ca_sweep(
    path,
    test_cmd,
    lang,
    lattice,
    dims,
    rule,
    gens,
    seed_index,
    timeout,
    cwd,
    search=False,
):
    backup = path + ".perturb-orig"
    if _TT.stale_backup(backup):
        return 2
    src = open(path, "rb").read()
    tree = get_parser(lang).parse(src)
    stillborn_marks = _stillborn_marks(lang, path)
    proceed, early, timeout = _control_gate(test_cmd, cwd, timeout, search)
    if not proceed:
        return early

    sites = _one_per_site(candidates(src, tree, lang, ["code"], 1, 10**9))
    if not sites:
        print(json.dumps({"event": "ca-no-sites"}))
        return 0
    if lattice == "tape":
        masks, mode = (
            list(_masks_1d(sites, rule, gens, seed_index)),
            "tape-rule%d" % rule,
        )
    elif lattice == "tree":
        masks, mode = (
            list(_masks_tree(sites, tree.root_node, gens, seed_index)),
            "tree-parity",
        )
    else:  # ndim
        masks = list(_masks_ndim(sites, tree.root_node, dims, gens, seed_index))
        mode = "ndim%d-parity" % dims
    print(
        json.dumps(
            {
                "event": "ca-start",
                "lattice": mode,
                "generations": gens,
                "sites": len(sites),
            }
        )
    )

    results = []
    shutil.copy(path, backup)
    try:
        for g, idxs in enumerate(masks):
            chosen = [sites[i] for i in idxs]
            if not chosen:
                continue
            _write_mutant(
                path, _apply_multi(src, [(c[0], c[1], c[2]) for c in chosen])
            )
            rc, out, secs = run_oracle(test_cmd, cwd, timeout)

            verdict = classify_verdict(rc, out, stillborn_marks)
            labels = [c[4] for c in chosen]
            results.append((g, len(chosen), verdict, labels))
            if verdict == "survived" and search:
                # RE-VERIFY (survivor = candidate; the oracle can be transiently STALE). A TRUE
                # repair survives a second check -- `path` still holds this mutant.
                rc2, _o2, _s2 = run_oracle(test_cmd, cwd, timeout)
                if rc2 != 0:
                    results[-1] = (g, len(chosen), "killed", labels)
                    print(json.dumps({"event": "REPAIR-REJECTED", "gen": g}))
                else:
                    rp = "%s.repair.g%d" % (path, g)
                    open(rp, "wb").write(
                        _apply_multi(src, [(c[0], c[1], c[2]) for c in chosen])
                    )
                    print(json.dumps({"event": "REPAIR", "gen": g, "saved": rp}))
            print(
                json.dumps(
                    {
                        "event": "ca-mutant",
                        "gen": g,
                        "order": len(chosen),
                        "verdict": verdict,
                        "secs": secs,
                        "sites": labels[:8],
                    }
                )
            )
    finally:
        _TT.restore(path, backup, src)

    surviving = [(g, o, ls) for g, o, v, ls in results if v == "survived"]
    print(
        json.dumps(
            {
                "event": "ca-done",
                "lattice": mode,
                "sites": len(sites),
                "mutants": len(results),
                "killed": sum(1 for r in results if r[2] == "killed"),
                "survived": len(surviving),
                "stillborn": sum(1 for r in results if r[2] == "stillborn"),
                "surviving_hom": [
                    {"gen": g, "order": o, "sites": ls[:6]} for g, o, ls in surviving
                ],
            }
        )
    )
    return 0


def _mutant_record(path, lang, test_cmd, src, start, end, repl, fam, label, verdict, secs):
    """One mutant as a stable, reproducible record. The id is content-derived (file+span+
    replacement), so the SAME mutant gets the SAME id across runs and machines."""
    mid = hashlib.sha1(("%s:%d:%d:%s" % (path, start, end, repl)).encode()).hexdigest()[:12]
    line_no = src[:start].count(b"\n") + 1
    ls = src.rfind(b"\n", 0, start) + 1
    le = src.find(b"\n", end)
    le = len(src) if le == -1 else le
    oline = src[ls:le].decode("utf-8", "replace")
    mline = (src[ls:start] + repl.encode() + src[end:le]).decode("utf-8", "replace")
    repro = "perturb %s --lang %s --lines %d:%d --families %s --test %s" % (
        path, lang, line_no, line_no, fam.split(":")[0], shlex.quote(test_cmd))
    return {
        "id": mid,
        "family": fam,
        "file": path,
        "span": {"start": start, "end": end},
        "line": line_no,
        "original": src[start:end].decode("utf-8", "replace"),
        "replacement": repl,
        "label": label,
        "status": verdict,
        "oracle_seconds": secs,
        "diff": "@@ L%d @@\n- %s\n+ %s" % (line_no, oline, mline),
        "reproduction": repro,
    }


def _write_report(path_out, target, lang, test_cmd, fam_stats, killed, scored, records):
    """Stable content-derived ids + sorted keys: the mutation SET (id/span/status) is
    reproducible across runs and machines. `oracle_seconds` is wall-clock -- the one field that
    legitimately varies -- so strip it before diffing two reports. Survivors are the findings."""
    doc = {
        "schema": "perturb-mutation-report/1",
        "target": target,
        "language": lang,
        "oracle": test_cmd,
        "totals": {
            "scored": scored,
            "killed": killed,
            "survived": scored - killed,
            "stillborn": sum(s["stillborn"] for s in fam_stats.values()),
            "rate": round(100 * killed / scored) if scored else None,
        },
        "by_family": fam_stats,
        "mutants": records,
    }
    with open(path_out, "w") as f:
        json.dump(doc, f, indent=2, sort_keys=True)
    print(json.dumps({"event": "report", "path": path_out, "mutants": len(records)}))


def _linecol(src, off):
    """1-based line and column (both start at 1, per the Stryker schema). Column is measured in
    DECODED characters so it aligns with the `source` string the viewer renders."""
    line = src.count(b"\n", 0, off) + 1
    nl = src.rfind(b"\n", 0, off)
    col = len(src[nl + 1:off].decode("utf-8", "replace")) + 1
    return {"line": line, "column": col}


_STRYKER_STATUS = {"killed": "Killed", "survived": "Survived", "stillborn": "CompileError"}


def _write_stryker(path_out, target, lang, src, records):
    """Export to the Stryker mutation-testing-elements schema (schemaVersion 1) so perturb's
    results render in the Stryker HTML report and hosted dashboard -- interop, not a 2nd ecosystem."""
    mutants = [
        {
            "id": r["id"],
            "mutatorName": r["family"],
            "replacement": r["replacement"],
            "location": {
                "start": _linecol(src, r["span"]["start"]),
                "end": _linecol(src, r["span"]["end"]),
            },
            "status": _STRYKER_STATUS.get(r["status"], "Survived"),
        }
        for r in records
    ]
    doc = {
        "schemaVersion": "1",
        "thresholds": {"high": 80, "low": 60},
        "files": {
            target: {
                "language": lang,
                "source": src.decode("utf-8", "replace"),
                "mutants": mutants,
            }
        },
    }
    with open(path_out, "w") as f:
        json.dump(doc, f, indent=2, sort_keys=True)
    print(json.dumps({"event": "stryker-report", "path": path_out, "mutants": len(mutants)}))


# the order a person reads survivors in: on three small Ruby gems read in full, all 21 unnoticed
# deletions were real gaps, against 5 of 7 operator changes and 13 of 38 swaps. On three other files
# the first ten read this way were barely better than in file order (23 real of 30, against 20).
_READ_FIRST = {"shrink": 0, "code": 1, "time": 2, "absence": 2, "reorder": 4}
SHOWN = 12


def _one_line(text, width=60):
    """The first line of some source, so a deleted method shows as its `def` line."""
    lines = text.strip().splitlines() or [""]
    first = lines[0].strip()
    if len(first) > width:
        return first[: width - 3] + "..."
    return first + (" ..." if len(lines) > 1 else "")


def _describe(path, src, cand):
    """One survivor as a person reads it: where, and what was done."""
    start, end, repl, fam, label = cand
    old = src[start:end].decode("utf-8", "replace")
    if "shrink:" in label:
        what = "deleted  " + _one_line(old)
    elif "reorder:" in label:
        if "\n" in old or len(old) > 34:
            what = "swapped  %s  with what follows it" % _one_line(old)
        else:
            what = "swapped  %s  ->  %s" % (old, repl)
        if label.endswith(MAYBE_HARMLESS):
            what += "  (the order probably does not matter)"
    else:
        ls = src.rfind(b"\n", 0, start) + 1
        le = src.find(b"\n", start)
        line = src[ls : le if le != -1 else len(src)].decode("utf-8", "replace")
        what = "changed  %s -> %s  in  %s" % (_one_line(old, 34), _one_line(repl, 37), _one_line(line, 70))
    return "  %s:%d  %s" % (path, src.count(b"\n", 0, start) + 1, what)


def _say_summary(killed, scored, survivors, search, tried=None, possible=None, path=None, src=None):
    """What a person needs, on stderr, so the JSON stream on stdout is unchanged: the score, then the
    changes nobody noticed, deletions first. When --n sampled the file a last line says
    so: 100% of 20 is not 100% of 148. `survivors` are candidates (start, end, replacement, family, label)."""
    if search:
        return
    if not scored:
        print("perturb: no changes were tried -- nothing to score here.", file=sys.stderr)
        return
    line = "perturb: the tests caught %d of %d changes (%d%% killed)." % (killed, scored, round(100 * killed / scored))
    if survivors:
        line += " %d survived:" % len(survivors)
    print(line, file=sys.stderr)
    for c in sorted(survivors, key=lambda c: (c[4].endswith(MAYBE_HARMLESS), _READ_FIRST.get(c[3], 3), c[0]))[:SHOWN]:
        print(_describe(path, src, c), file=sys.stderr)
    if len(survivors) > SHOWN:
        print("  and %d more; --report FILE has every one, with its diff" % (len(survivors) - SHOWN), file=sys.stderr)
    if possible and tried and possible > tried:
        print(
            "perturb: this is a sample: %d of %d possible changes were tried; --n %d tries them all."
            % (tried, possible, possible),
            file=sys.stderr,
        )


def sweep(path, test_cmd, lang, families, lo, hi, n, timeout, cwd, search=False, report=None, stryker=None):
    backup = path + ".perturb-orig"
    if _TT.stale_backup(backup):
        return 2
    src = open(path, "rb").read()
    tree = get_parser(lang).parse(src)
    stillborn_marks = _stillborn_marks(lang, path)

    proceed, early, timeout = _control_gate(test_cmd, cwd, timeout, search)
    if not proceed:
        return early

    cands = candidates(src, tree, lang, families, lo, hi)
    possible = len(cands)  # before sampling: a score from 20 of 148 changes must say so
    if len(cands) > n:
        stride = len(cands) / n
        cands = [cands[int(i * stride)] for i in range(n)]
    print(
        json.dumps(
            {
                "event": "candidates",
                "total": len(cands),
                "possible": possible,
                "by_family": {
                    f: sum(1 for c in cands if c[3] == f)
                    for f in sorted({c[3] for c in cands})
                },
            }
        )
    )

    fam_stats: dict = {}
    survivors = []
    unnoticed = []
    records = []
    shutil.copy(path, backup)
    try:
        for start, end, repl, fam, label in cands:
            _write_mutant(path, src[:start] + repl.encode() + src[end:])
            rc, out, secs = run_oracle(test_cmd, cwd, timeout)
            verdict = classify_verdict(rc, out, stillborn_marks)
            if verdict == "survived":
                if not search:
                    survivors.append(label)
                    unnoticed.append((start, end, repl, fam, label))
                else:
                    # RE-VERIFY: a survivor is a CANDIDATE, not a confirmed repair. The oracle can be
                    # transiently STALE (e.g. meta-lean's shared box path); a TRUE repair survives a
                    # second independent check. `path` still holds this mutant, so re-run the test.
                    # A rejected candidate is scored KILLED (as ca_sweep does), not survived.
                    rc2, _o2, _s2 = run_oracle(test_cmd, cwd, timeout)
                    if rc2 != 0:
                        verdict = "killed"
                        print(json.dumps({"event": "REPAIR-REJECTED", "label": label}))
                    else:
                        survivors.append(label)
                        rp = "%s.repair.%d" % (path, len(survivors))
                        open(rp, "wb").write(src[:start] + repl.encode() + src[end:])
                        print(
                            json.dumps({"event": "REPAIR", "label": label, "saved": rp})
                        )
            st = fam_stats.setdefault(fam, {"killed": 0, "survived": 0, "stillborn": 0})
            st[verdict] += 1
            if report is not None or stryker is not None:
                records.append(
                    _mutant_record(path, lang, test_cmd, src, start, end, repl, fam, label, verdict, secs)
                )
            print(
                json.dumps(
                    {
                        "event": "mutant",
                        "family": fam,
                        "label": label,
                        "verdict": verdict,
                        "secs": secs,
                    }
                )
            )
    finally:
        _TT.restore(path, backup, src)

    for fam, st in fam_stats.items():
        scored = st["killed"] + st["survived"]
        st["rate"] = round(100 * st["killed"] / scored) if scored else None
    total_k = sum(s["killed"] for s in fam_stats.values())
    total_scored = sum(s["killed"] + s["survived"] for s in fam_stats.values())
    print(
        json.dumps(
            {
                "event": "done",
                "by_family": fam_stats,
                "killed": total_k,
                "scored": total_scored,
                "rate": round(100 * total_k / total_scored) if total_scored else None,
                "tried": len(cands),
                "possible": possible,
                "survivors": survivors,
            }
        )
    )
    if report is not None:
        _write_report(report, path, lang, test_cmd, fam_stats, total_k, total_scored, records)
    if stryker is not None:
        _write_stryker(stryker, path, lang, src, records)
    # last: a reader that stops early (`| head -1`) must not cost the reports
    _say_summary(total_k, total_scored, unnoticed, search, len(cands), possible, path, src)
    return 0


def _selftest():
    """Every family produces a VALID, type-correct mutant that still parses -- and the CODE family
    agrees with ts-thrash (one source). Anti-Potemkin: a family that fires must compile its mutant.
    """
    fails, total = [], [0]

    def check(name, cond):
        total[0] += 1
        if not cond:
            fails.append(name)

    py = (
        b"import time, datetime, subprocess\n"
        b"def f(a, b):\n"
        b"    t = time.time()\n"
        b"    now = datetime.datetime.utcnow()\n"
        b"    r = subprocess.run(['x'])\n"
        b"    return a == b and t > 0 and now\n"
    )
    tree = get_parser("python").parse(py)

    for fam, minexp in (("code", 1), ("time", 2), ("absence", 1)):
        cands = candidates(py, tree, "python", [fam], 1, 99)
        check("%s-fires(%d>=%d)" % (fam, len(cands), minexp), len(cands) >= minexp)
        for s, e, repl, f, _lab in cands:
            mutant = py[:s] + repl.encode() + py[e:]
            try:
                compile(mutant, "<m>", "exec")
            except SyntaxError:
                check("%s-mutant-compiles" % fam, False)
                break
        else:
            check("%s-mutant-compiles" % fam, True)

    # the TYPED freeze: datetime.utcnow() must become a datetime literal, NOT the float
    tc = [
        c for c in candidates(py, tree, "python", ["time"], 1, 99) if "datetime" in c[4]
    ]
    check(
        "typed-datetime-freeze",
        bool(tc) and ".datetime(" in tc[0][2] and "import" in tc[0][2],
    )
    tf = [c for c in candidates(py, tree, "python", ["time"], 1, 99) if "float" in c[4]]
    check("typed-float-freeze", bool(tf) and tf[0][2] == FROZEN_FLOAT)

    # code family AGREES with ts-thrash's own candidates (one source, no drift)
    mine = {(c[0], c[1]) for c in candidates(py, tree, "python", ["code"], 1, 99)}
    tt = {(c[0], c[1]) for c in _TT.candidates(tree, py, _TT.LANG["python"], 1, 99)}
    check("code-family-equals-ts-thrash", mine == tt)

    sp = b"def g():\n    a = 1\n    b = 2\n    return a\n"
    stree = get_parser("python").parse(sp)
    rc = candidates(sp, stree, "python", ["reorder"], 1, 99)
    check("reorder-fires", len(rc) >= 1)
    check("reorder-parses", all(_parses_clean(sp[:s2] + r.encode() + sp[e2:], "python") for s2, e2, r, f2, _l in rc))
    sc = candidates(sp, stree, "python", ["shrink"], 1, 99)
    check("shrink-fires", len(sc) >= 2)
    check("shrink-parses", all(_parses_clean(sp[:s2] + r.encode() + sp[e2:], "python") for s2, e2, r, f2, _l in sc))
    kw = b"def h():\n    return foo(x=1, y=2)\n"
    krc = [c for c in candidates(kw, get_parser("python").parse(kw), "python", ["reorder"], 1, 99) if "keyword_argument<->keyword_argument" in c[4]]
    check("reorder-skips-commutative-kwargs", len(krc) == 0)
    cm = b"def j():\n    a = 1\n    # note\n    b = 2\n"
    cmc = [c for c in candidates(cm, get_parser("python").parse(cm), "python", ["reorder"], 1, 99) if "comment" in c[4]]
    check("reorder-skips-comments", len(cmc) == 0)

    # the structural families reach a grammar whose containers nobody named (Ruby): the parser is
    # asked which nodes hold statements, and every mutant re-parses
    rb = (
        b"class P\n  def f(a, b, k: 1)\n    return nil if a.nil?\n    x = g(a, b)\n    # note\n"
        b"    b.each { |i| h(i); x += i }\n    x\n  end\n\n  def z\n    1\n  end\nend\n"
    )
    rbc = {f: candidates(rb, get_parser("ruby").parse(rb), "ruby", [f], 1, 99) for f in ("reorder", "shrink")}
    rbl = {f: " ".join(c[4] for c in cs) for f, cs in rbc.items()}
    check("ruby-reorder-statements", "if_modifier<->assignment" in rbl["reorder"])
    check("ruby-reorder-arguments", "identifier<->identifier" in rbl["reorder"])
    check("ruby-reorder-keeps-keyword-last", "keyword_parameter" not in rbl["reorder"])
    check("ruby-reorder-skips-definitions", "method<->method" not in rbl["reorder"])
    check("ruby-shrink-guard-clause", "del-if_modifier" in rbl["shrink"])
    check("ruby-shrink-inside-block", "del-operator_assignment" in rbl["shrink"])
    check("ruby-shrink-empties-a-method", any(c[2] == "" and "del-integer" in c[4] for c in rbc["shrink"]))
    check("ruby-shrink-skips-comments", "comment" not in rbl["shrink"])
    check("ruby-structural-parses", all(_parses_clean(rb[:c[0]] + c[2].encode() + rb[c[1]:], "ruby")
                                        for cs in rbc.values() for c in cs))

    # GRAMMAR-AGNOSTIC code family: an UNTABLED language (Rust) still mutates, and every mutant
    # re-parses clean (the portable 'builds' gate). This is what lets perturb run on mewt.
    rs = (
        b"fn cmp<T: Ord>(a: i32, b: i32) -> bool {\n"
        b"    let v: Vec<i32> = Vec::new();\n"  # the generic '<' here must NOT be mutated
        b"    a == b && a < b && a + b > 0\n"
        b"}\n"
    )
    rtree = get_parser("rust").parse(rs)
    rc = candidates(rs, rtree, "rust", ["code"], 1, 99)
    check("rust-code-fires(%d>=4)" % len(rc), len(rc) >= 4)
    rlabels = " ".join(c[4] for c in rc)
    check(
        "rust-swaps-==,&&,<,+", all(g in rlabels for g in ("==->!=", "&&->||", "+->-"))
    )
    for s, e, repl, _f, _lab in rc:
        if not _parses_clean(rs[:s] + repl.encode() + rs[e:], "rust"):
            check("rust-mutant-parses-clean", False)
            break
    else:
        check("rust-mutant-parses-clean", True)
    # near-miss: the generic Vec<i32> '<' and '>' are NOT in binary position -> never mutated
    genlt = rs.index(b"Vec<i32>") + 3
    check("rust-generic-lt-untouched", not any(c[0] == genlt for c in rc))

    # grammar-agnostic reaches JS/TS STRICT equality (=== !==), not just C-family == (adversarial fix)
    js = b"function f(a, b) { return a === b && a !== b; }\n"
    jtree = get_parser("javascript").parse(js)
    jc = candidates(js, jtree, "javascript", ["code"], 1, 99)
    jlabels = " ".join(c[4] for c in jc)
    check("js-strict-eq-mutated", "===->!==" in jlabels and "!==->===" in jlabels)
    for s, e, repl, _f, _lab in jc:
        if not _parses_clean(js[:s] + repl.encode() + js[e:], "javascript"):
            check("js-mutant-parses-clean", False)
            break
    else:
        check("js-mutant-parses-clean", True)

    # CA mode: Rule 30 from a central seed reproduces the KNOWN elementary-CA pattern (not a
    # hand-typed fixture -- computed and checked against Wolfram's published rows).
    rows = list(elementary_ca(30, [0, 0, 0, 0, 0, 1, 0, 0, 0, 0, 0], 3))
    check("ca-rule30-gen1", [i for i, b in enumerate(rows[1]) if b] == [4, 5, 6])
    check("ca-rule30-gen2", [i for i, b in enumerate(rows[2]) if b] == [3, 4, 7])
    # a higher-order (2-site) mutant applies BOTH edits and still compiles (the HOM builds gate)
    sites = _one_per_site(candidates(py, tree, "python", ["code"], 1, 99))
    check("ca-has-multiple-sites", len(sites) >= 2)
    if len(sites) >= 2:
        hom = _apply_multi(py, [(c[0], c[1], c[2]) for c in sites[:2]])
        try:
            compile(hom, "<hom>", "exec")
            ok = True
        except SyntaxError:
            ok = False
        check(
            "ca-hom-2site-compiles-and-differs",
            ok
            and hom != py
            and sum(a != b for a, b in zip(hom, py)) + abs(len(hom) - len(py)) >= 2,
        )

    # CA graph parity (the one engine for tree + ndim): on a path 0-1-2-3-4 seeded at 2, gen1 is the
    # odd-neighbour set {1,3} -- checked against the rule, not a hand-typed fixture.
    padj = {0: {1}, 1: {0, 2}, 2: {1, 3}, 3: {2, 4}, 4: {3}}
    pg = list(ca_graph_parity(padj, {2}, 2))
    check("ca-graph-seed", pg[0] == {2})
    check("ca-graph-gen1-odd-neighbours", pg[1] == {1, 3})
    # n-D structural lattice on a clustered sample: sibling comparisons share depth/block/op-class,
    # so the feature lattice genuinely CONNECTS them and a higher-order (>=2) mutant fires.
    cy = b"def g(a, b, c, d):\n    return a == b and c == d and a < c and b > d\n"
    ctree = get_parser("python").parse(cy)
    csites = _one_per_site(candidates(cy, ctree, "python", ["code"], 1, 99))
    feats = _site_features(csites, ctree.root_node)
    adjn = sum(
        1
        for i in range(len(feats))
        for j in range(i + 1, len(feats))
        if all(abs(a - b) <= 1 for a, b in zip(feats[i][:4], feats[j][:4]))
    )
    check("ndim-lattice-connects-sites", adjn >= 1)
    check(
        "ndim-fires-hom-order>=2",
        any(len(m) >= 2 for m in _masks_ndim(csites, ctree.root_node, 4, 8, None)),
    )
    # tree lattice (dimension-free) also produces mutants on the same input
    check(
        "tree-lattice-fires",
        any(len(m) >= 1 for m in _masks_tree(csites, ctree.root_node, 8, None)),
    )
    # the structural embedding is real: a nested operator sits deeper than the function root
    check(
        "site-depth-nonzero",
        max(_depth_at(ctree.root_node, c[0], c[1]) for c in csites) >= 2,
    )

    # TypeScript: the RICH table (=== / !== / && / arithmetic) fires and every mutant re-parses.
    tsrc = b"function f(a: number, b: number) { if (a === b && a < b) return a + b * 2; return a || b; }\n"
    tsc = candidates(tsrc, get_parser("typescript").parse(tsrc), "typescript", ["code"], 1, 99)
    check("ts-rich-fires(%d>=6)" % len(tsc), len(tsc) >= 6)
    check("ts-has-strict-eq-swap", any("===->!==" in c[4] for c in tsc))
    tsok = all(_parses_clean(tsrc[:s2] + r.encode() + tsrc[e2:], "typescript") for s2, e2, r, f2, _l in tsc)
    check("ts-mutant-parses-clean", tsok)

    # Lean proof-token family fires on a DOTTED identifier and swaps only the tail. Regression:
    # the grammar tokenizes `h.mpr` as ONE identifier, so a whole-token match never fired.
    lp = b"theorem t : q := h.mpr hp\n"
    lc = candidates(lp, get_parser("lean").parse(lp), "lean", ["code"], 1, 99)
    lhit = [c for c in lc if "lean:mpr->mp" in c[4]]
    check("lean-proof-fires-on-dotted-id", len(lhit) == 1)
    if lhit:
        m = lp[: lhit[0][0]] + lhit[0][2].encode() + lp[lhit[0][1] :]
        check("lean-proof-swaps-tail-only", b"h.mp hp" in m and b"h.mpr" not in m)

    # classify_verdict: the pure oracle-verdict decision shared by sweep + ca_sweep
    check("verdict-survived", classify_verdict(0, "ok", ("error[",)) == "survived")
    check(
        "verdict-stillborn",
        classify_verdict(1, "error[E0308]: mismatched types", ("error[",))
        == "stillborn",
    )
    check(
        "verdict-killed",
        classify_verdict(1, "assertion failed: left == right", ("error[",)) == "killed",
    )
    # near-miss: with NO stillborn markers (e.g. an untabled lang) a build failure counts as killed
    check(
        "verdict-killed-when-no-marks",
        classify_verdict(1, "error[E0308]", ()) == "killed",
    )

    # near-miss: an empty family set yields nothing
    check("no-family-no-candidates", candidates(py, tree, "python", [], 1, 99) == [])

    # --search INVERTS the pristine gate: normal mode aborts on a FAILING pristine (a failing
    # baseline makes every kill meaningless); search (proof-repair) mode PROCEEDS on a failing
    # pristine (that is the premise) and stops on a passing one. `true`/`false` = rc 0/1.
    import contextlib as _cl
    import io as _io
    import shutil as _sh
    import tempfile as _tf

    _gd = _tf.mkdtemp(prefix="perturb-gate-")
    with _cl.redirect_stdout(_io.StringIO()), _cl.redirect_stderr(_io.StringIO()):
        _g1 = _control_gate("true", _gd, 5, False)
        _g2 = _control_gate("false", _gd, 5, False)
        _g3 = _control_gate("false", _gd, 5, True)
        _g4 = _control_gate("true", _gd, 5, True)
    _sh.rmtree(_gd, ignore_errors=True)
    check("gate-normal-pass-proceeds", _g1[:2] == (True, None))
    check("gate-normal-fail-aborts", _g2[:2] == (False, 2))
    check("gate-search-fail-proceeds", _g3[:2] == (True, None))
    check("gate-search-pass-stops", _g4[:2] == (False, 0))
    # the time limit: --timeout wins; otherwise ten times the unchanged run with a 10 s floor;
    # --search keeps a fixed limit, because a failing original says nothing about a passing one
    check("limit-user-wins", _g1[2] == 5 and _time_limit(7, 100.0, False) == 7)
    check("limit-follows-the-suite", _time_limit(None, 0.2, False) == 10 and _time_limit(None, 30.0, False) == 301)
    check("limit-search-fixed", _time_limit(None, 0.1, True) == SEARCH_LIMIT)

    # lean-proof family: NAMED direction tokens (.mp/.mpr etc.) the LLM gets backwards -- named
    # identifier leaves, invisible to fam_code_universal's unnamed-glyph swaps.
    _lps = b"theorem t : a := (h).mp y\n"
    _lpc = [
        c
        for c in candidates(
            _lps, get_parser("lean").parse(_lps), "lean", ["code"], 1, 99
        )
        if "mp->mpr" in c[4]
    ]
    check("lean-proof-mp-fires", len(_lpc) == 1)

    n = total[0]
    if fails:
        print(
            "RESULT: FAIL -- %d/%d cases; perturb; failed: %s"
            % (n - len(fails), n, ", ".join(fails))
        )
        return 1
    print(
        "RESULT: PASS -- %d/%d cases; perturb families fire + compile (code agrees with "
        "ts-thrash, typed time-freeze float-vs-datetime, absence, near-miss)" % (n, n)
    )
    return 0


def main():
    if "--selftest" in sys.argv:
        return _selftest()
    p = argparse.ArgumentParser(
        prog="perturb",
        description="Make small changes to FILE, one at a time, and run your test command after each. "
        "A change the tests still pass (a survivor) is a place they do not pin the code down.",
        epilog="example:  perturb discount.py --test 'python3 check.py'\n"
        "self-check: perturb --selftest\n"
        "FILE is edited in place while perturb runs and put back afterwards (a copy is kept in "
        "FILE.perturb-orig until then).\n"
        "Output is one JSON object per line on stdout; a one-line summary goes to stderr.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    p.add_argument("--version", action="version", version="perturb " + __version__)
    p.add_argument("file", help="the source file to change (edited in place, then restored)")
    p.add_argument(
        "--test",
        required=True,
        metavar="CMD",
        help="shell command that exits non-zero when it notices a change (your test suite). "
        "It must pass on the unbroken file. No pipes: a pipe hides the exit status",
    )
    p.add_argument(
        "--families",
        default=None,
        help="comma-separated kinds of change: code (swap an operator), reorder (swap neighbours), "
        "shrink (delete a statement), time (freeze the clock, Python), absence (an outside "
        "input returns nothing, Python). Default: code,time,absence; for Ruby code,shrink",
    )
    p.add_argument("--lang", default=None, help="language of FILE, when the file name does not show it")
    p.add_argument("--lines", default=None, metavar="LO:HI", help="only change lines LO to HI")
    p.add_argument(
        "--n",
        type=_TT.positive_int,
        default=20,
        help="try at most N changes, spread evenly over the file (default: %(default)s)",
    )
    p.add_argument(
        "--timeout",
        type=int,
        default=None,
        metavar="SECS",
        help="give CMD this long per run (default: ten times the unchanged run, at least 10 seconds; "
        "180 with --search)",
    )
    p.add_argument("--cwd", default=None, help="run CMD from this directory (default: FILE's directory)")
    p.add_argument("--report", default=None, help="write a JSON mutation report to this path")
    p.add_argument("--stryker", default=None, help="write a Stryker-schema report to this path")
    p.add_argument(
        "--ca",
        action="store_true",
        help="CELLULAR-AUTOMATON mode: higher-order mutants from a CA over the operator sites",
    )
    p.add_argument(
        "--ca-lattice",
        default="tree",
        choices=("tape", "tree", "ndim"),
        help="tape=1-D elementary rule; tree=syntax graph (dimension-free); ndim=n structural features",
    )
    p.add_argument(
        "--ca-dims",
        type=int,
        default=4,
        help="feature axes for --ca-lattice ndim (1..5)",
    )
    p.add_argument(
        "--ca-rule",
        type=int,
        default=30,
        help="elementary rule for --ca-lattice tape (default 30)",
    )
    p.add_argument(
        "--generations", type=int, default=10, help="with --ca: how many steps to run the automaton (default: %(default)s)"
    )
    p.add_argument(
        "--seed-index", type=int, default=None, help="with --ca: which site starts live (default: the middle one)"
    )
    p.add_argument(
        "--search",
        action="store_true",
        help="PROOF-SEARCH mode: the pristine is EXPECTED to FAIL; report survivors "
        "(test-PASSing mutants) as REPAIR hits and save each to <file>.repair.*",
    )
    a = p.parse_args()
    # A pipeline's exit code is its LAST command's, so `test | tail` reports tail's rc=0 even when the
    # test FAILS -- masking every kill as a survival (cost me 45 min + a false "all survived" on mewt).
    if "|" in a.test.replace("||", ""):
        print(
            "perturb WARNING: --test contains a pipe. A pipeline's exit status is its LAST command's,"
            " so a FAILING test can read as rc=0 and every kill is masked as 'survived'. Drop the pipe"
            " (perturb already captures output) or use 'set -o pipefail'.",
            file=sys.stderr,
        )
    src = open(a.file, errors="replace").read()
    lang = a.lang or ("ruby" if a.file.endswith(".rb") else _TT.detect_lang(a.file, src))
    cwd = a.cwd or os.path.dirname(os.path.abspath(a.file))
    if a.ca:
        return ca_sweep(
            a.file,
            a.test,
            lang,
            a.ca_lattice,
            a.ca_dims,
            a.ca_rule,
            a.generations,
            a.seed_index,
            a.timeout,
            cwd,
            a.search,
        )
    lo, hi = (1, 10**9)
    if a.lines:
        lo, hi = (int(x) for x in a.lines.split(":"))
    fams = [f for f in (a.families or ("code,shrink" if lang == "ruby" else "code,time,absence")).split(",") if f]
    return sweep(a.file, a.test, lang, fams, lo, hi, a.n, a.timeout, cwd, a.search, a.report, a.stryker)




if __name__ == "__main__":
    sys.exit(main())
