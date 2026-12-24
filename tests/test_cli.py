"""What a person meets first: --help, --version, and one plain line of summary. The summary goes to
stderr so the JSON stream on stdout stays exactly what scripts already read."""
import json
import os
import subprocess
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PERTURB = [sys.executable, os.path.join(REPO, "perturb")]

SRC = "def f(a, b):\n    return a + b\n"


def _run(tmp_path, check):
    (tmp_path / "m.py").write_text(SRC)
    (tmp_path / "check.py").write_text(check)
    return subprocess.run(
        PERTURB + [str(tmp_path / "m.py"), "--test", "%s check.py" % sys.executable],
        capture_output=True, text=True, timeout=120,
    )


def test_version_is_printed():
    for shim in ("perturb", "ts-thrash"):
        r = subprocess.run([sys.executable, os.path.join(REPO, shim), "--version"], capture_output=True, text=True)
        assert r.returncode == 0 and r.stdout.startswith(shim + " "), r.stdout + r.stderr


def test_help_explains_every_option():
    r = subprocess.run(PERTURB + ["--help"], capture_output=True, text=True)
    assert r.returncode == 0
    for needle in ("--test CMD", "exits non-zero", "edited in place", "--selftest", "survivor"):
        assert needle in r.stdout, needle


def test_summary_is_on_stderr_and_stdout_is_only_json(tmp_path):
    r = _run(tmp_path, "from m import f\nassert f(2, 3) == 5\n")
    assert r.returncode == 0, r.stderr
    events = [json.loads(ln) for ln in r.stdout.splitlines()]
    done = events[-1]
    assert done["event"] == "done" and done["survivors"] == []
    assert r.stderr.strip() == "perturb: the tests caught %d of %d changes (100%% killed)." % (done["killed"], done["scored"])


def test_summary_names_survivors(tmp_path):
    r = _run(tmp_path, "from m import f\nf(2, 3)\n")
    done = json.loads(r.stdout.splitlines()[-1])
    assert done["killed"] == 0 and done["survivors"]
    assert "(0% killed)" in r.stderr and "m.py:2  changed  + -> -  in  return a + b" in r.stderr


def test_survivors_are_read_deletions_first_and_the_list_is_capped(tmp_path):
    body = "".join("    a%d = b + %d\n" % (i, i) for i in range(9))
    (tmp_path / "m.py").write_text("def f(b):\n" + body + "    return 1\n")
    (tmp_path / "check.py").write_text("import m\n")
    cmd = PERTURB + [str(tmp_path / "m.py"), "--test", "%s check.py" % sys.executable]
    cmd += ["--n", "60", "--families", "code,reorder,shrink"]
    err = subprocess.run(cmd, capture_output=True, text=True, timeout=120).stderr.splitlines()
    kinds = [ln.split()[1] for ln in err if ln.startswith("  ") and "m.py:" in ln]
    assert len(kinds) == 12 and kinds[0] == "deleted" and kinds == sorted(kinds, key=["deleted", "changed", "swapped"].index)
    assert any("more; --report FILE" in ln for ln in err)


def test_a_sampled_run_says_it_is_a_sample(tmp_path):
    # twelve operators, --n 3: the score covers a quarter of the file and has to say so
    (tmp_path / "m.py").write_text("def f(a, b):\n" + "".join("    a = a + b\n" for _ in range(12)) + "    return a\n")
    (tmp_path / "check.py").write_text("from m import f\nassert f(1, 1) == 13\n")
    cmd = PERTURB + [str(tmp_path / "m.py"), "--test", "%s check.py" % sys.executable]
    r = subprocess.run(cmd + ["--n", "3"], capture_output=True, text=True, timeout=120)
    events = [json.loads(ln) for ln in r.stdout.splitlines()]
    cand, done = events[1], events[-1]
    assert cand["total"] == 3 and cand["possible"] > 3
    assert done["tried"] == 3 and done["possible"] == cand["possible"]
    assert "this is a sample: 3 of %d possible changes were tried" % cand["possible"] in r.stderr
    full = subprocess.run(cmd + ["--n", str(cand["possible"])], capture_output=True, text=True, timeout=120)
    assert "sample" not in full.stderr


def test_a_change_that_hangs_costs_seconds_not_minutes(tmp_path):
    # `i = i + 1` -> `i = i - 1` never ends the loop. The limit follows the suite (well under a
    # second here, so the 10-second floor), where it used to be 180 seconds for every hang.
    import time
    (tmp_path / "m.py").write_text("def count(n):\n    i = 0\n    while i != n:\n        i = i + 1\n    return i\n")
    (tmp_path / "check.py").write_text("from m import count\nassert count(3) == 3\n")
    t0 = time.monotonic()
    r = subprocess.run(
        PERTURB + [str(tmp_path / "m.py"), "--test", "%s check.py" % sys.executable, "--lines", "4:4"],
        capture_output=True, text=True, timeout=170,
    )
    events = [json.loads(ln) for ln in r.stdout.splitlines()]
    assert events[0]["limit"] == 10
    hung = [e for e in events if e["event"] == "mutant" and e["secs"] >= 10]
    assert hung and all(e["verdict"] == "killed" for e in hung)
    assert time.monotonic() - t0 < 150


def test_a_reader_that_leaves_early_does_not_cost_the_report(tmp_path):
    (tmp_path / "m.py").write_text(SRC)
    (tmp_path / "check.py").write_text("import m\n")
    cmd = PERTURB + [str(tmp_path / "m.py"), "--test", "%s check.py" % sys.executable, "--report", str(tmp_path / "r.json")]
    p = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    p.stderr.close()  # nobody reads the summary: writing it fails
    p.wait(timeout=120)
    assert json.loads((tmp_path / "r.json").read_text())["mutants"]
    assert (tmp_path / "m.py").read_text() == SRC
