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
    assert "(0% killed)" in r.stderr and done["survivors"][0] in r.stderr
