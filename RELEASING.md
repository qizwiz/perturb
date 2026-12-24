# Releasing perturb

A release is a tag on `main` that a stranger can install and use from the README alone. Each step
either passes or stops the release.

## Before the tag

1. **Pick the version.** Bug fixes only: 0.1.0 → 0.1.1. A new flag or family, or any change to the
   flags, the JSON events (`docs/output.md`) or the report format: 0.1.x → 0.2.0.
2. **Write it in two places:** `version` in `pyproject.toml` and `__version__` in `ts_thrash.py`.
   `tests/test_install.py` fails if they differ.
3. **CHANGELOG.md:** give the new version its own heading with today's date, in words a user would
   recognize. The same test fails if the version has no heading.
4. **Run the gate, from a clean tree:**

   ```sh
   git status --short            # must print nothing
   python3 -m pytest tests -q
   ./scripts/stranger-test.sh    # build, install into an empty environment, README demo, tests from the archive
   ```

5. **Read the top of the README as someone who has never seen the project.** If the demo's output
   changed, the test in step 4 has already told you; paste the new output into the README.
6. **Push `main` and wait for CI** to pass on Linux and macOS.

## The tag

```sh
git tag -a v0.1.0 -m "perturb 0.1.0"
git push origin v0.1.0
```

Then on GitHub: Releases → Draft a new release → choose the tag, paste that version's section of
CHANGELOG.md, attach the two files `stranger-test.sh` left in `dist/`.

## After the tag

Be the stranger once more, from the public address, in a new directory on another machine if you can:

```sh
pipx install --force git+https://github.com/qizwiz/perturb.git@v0.1.0
perturb --version
```

and paste the README's demo.

## PyPI (not set up)

`pip install perturb` installs **someone else's project**: the name was taken on PyPI in
September 2026. To publish there, choose another distribution name, change only `name` in
`pyproject.toml` (the commands stay `perturb` and `ts-thrash`), rerun the gate, and upload the files
in `dist/` with `twine upload`. Until then the README's install line, from GitHub, is the only one.
