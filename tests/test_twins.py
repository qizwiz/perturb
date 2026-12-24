"""`if a == b` negated is `if a != b`. The operator swap already makes that program, so the
negate-if beside it was the same mutant twice: run twice, counted twice in the score. On cachetools'
main module that was 30 of 148 operator mutants, each with the same verdict as its twin."""
import perturb_cli as P


def _labels(code):
    src = code.encode()
    return [c[4].split(" ", 2)[2] for c in P.candidates(src, P.get_parser("python").parse(src), "python", ["code"], 1, 99)]


def test_a_lone_comparison_is_not_negated_twice():
    for op, twin in (("==", "!="), ("<", ">="), ("in", "not in"), ("is", "is not")):
        labels = _labels("def f(a, b):\n    if a %s b:\n        return 1\n    return 2\n" % op)
        assert "op:%s->%s" % (op, twin) in labels, labels
        assert "negate-if" not in labels, labels


def test_other_conditions_are_still_negated():
    for cond in ("a", "f(a)", "a == b and b", "a < b < 3", "(a == b)"):
        labels = _labels("def f(a, b):\n    if %s:\n        return 1\n    return 2\n" % cond)
        assert "negate-if" in labels, (cond, labels)


def test_no_twin_no_drop():
    # `is not` has no operator swap in the table, so its negation is the only mutant of the test
    labels = _labels("def f(a, b):\n    if a is not b:\n        return 1\n    return 2\n")
    assert "negate-if" in labels and not [x for x in labels if x.startswith("op:")], labels
