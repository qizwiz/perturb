"""The README's first demo is the first thing a new user runs, so it is run here word for word.

Every ```sh block between the demo markers is pasted into one shell, in a new directory, with a
`perturb` command on PATH; what it prints must be what the ```text blocks say it prints. Set
PERTURB_BIN to test an installed copy (scripts/stranger-test.sh does); otherwise the checkout runs."""
import os
import re
import stat
import subprocess
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _demo():
    with open(os.path.join(REPO, "README.md"), encoding="utf-8") as f:
        readme = f.read()
    (region,) = re.findall(r"<!-- demo:start -->(.*?)<!-- demo:end -->", readme, flags=re.S)
    blocks = re.findall(r"```(sh|text)\n(.*?)```", region, flags=re.S)
    script = "".join(body for kind, body in blocks if kind == "sh")
    expected = "".join(body for kind, body in blocks if kind == "text")
    return script, expected


def _bin_dir(tmp_path):
    """A directory holding `perturb`: the installed one if PERTURB_BIN names it, else this checkout."""
    installed = os.environ.get("PERTURB_BIN")
    if installed:
        return os.path.dirname(os.path.abspath(installed))
    d = tmp_path / "bin"
    d.mkdir()
    shim = d / "perturb"
    shim.write_text('#!/bin/sh\nexec "%s" "%s" "$@"\n' % (sys.executable, os.path.join(REPO, "perturb")))
    shim.chmod(shim.stat().st_mode | stat.S_IXUSR)
    return str(d)


def test_the_readme_has_a_demo_and_says_what_it_prints():
    script, expected = _demo()
    assert "perturb " in script and "the tests caught" in expected


def test_the_readme_demo_prints_what_the_readme_says(tmp_path):
    script, expected = _demo()
    env = dict(os.environ, PATH=_bin_dir(tmp_path) + os.pathsep + os.environ["PATH"])
    work = tmp_path / "work"
    work.mkdir()
    r = subprocess.run(
        ["bash", "-euo", "pipefail", "-c", script],
        cwd=work, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, timeout=300,
    )
    assert r.returncode == 0, r.stdout
    assert r.stdout == expected
    assert not list(work.rglob("*.perturb-orig")), "the demo left a backup behind"
