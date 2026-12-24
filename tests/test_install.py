"""A new install broke because the language pack dropped a function perturb imported and nothing
here pinned or tested the version. The CI `fresh-install` job is the real guard; these keep the
two dependency lists from drifting and the pack's API behind one import."""
import os
import tomllib

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _read(*parts):
    with open(os.path.join(REPO, *parts), encoding="utf-8") as f:
        return f.read()


def test_requirements_match_pyproject():
    declared = tomllib.loads(_read("pyproject.toml"))["project"]["dependencies"]
    assert sorted(_read("requirements.txt").split()) == sorted(declared)


def test_language_pack_is_capped_below_the_next_major():
    (pack,) = [ln for ln in _read("requirements.txt").splitlines() if ln.startswith("tree-sitter-language-pack")]
    assert "<" in pack, "an uncapped pack is what broke every new install"


def test_only_one_function_of_the_pack_is_used():
    used = [ln.strip() for f in ("perturb_cli.py", "ts_thrash.py") for ln in _read(f).splitlines()
            if "import" in ln and "tree_sitter_language_pack" in ln]
    assert used == ["from tree_sitter_language_pack import get_language as _get_language"]


def test_the_version_in_code_matches_pyproject():
    declared = tomllib.loads(_read("pyproject.toml"))["project"]["version"]
    (line,) = [ln for ln in _read("ts_thrash.py").splitlines() if ln.startswith("__version__")]
    assert line == '__version__ = "%s"' % declared


def test_the_changelog_has_an_entry_for_this_version():
    declared = tomllib.loads(_read("pyproject.toml"))["project"]["version"]
    assert ("## [%s]" % declared) in _read("CHANGELOG.md")
