# Pytest execution

## Mandatory

- Run pytest only outside the Codex Windows sandbox.
- Request out-of-sandbox execution before the first pytest run; do not try it in the sandbox first.
- If out-of-sandbox execution is unavailable or denied, do not run pytest; report it instead.
- NEVER change pytest temp-directory settings or test code merely to work around sandbox permission errors.

## Command

- Run the full test suite with "Run tests" in `AGENTS.md` ("Verification commands"), and the E2E tests with `uv run -m pytest -m e2e --tb=short -q -n auto`.
  - `-n auto` runs the tests in parallel with pytest-xdist, one worker per CPU core.
- Use `uv run -m pytest <test-path>` for a targeted run (one file or `-k`), without `-n`.
  - Starting the xdist workers makes a small run slower (measured in "CI" of `docs/spec.md`), so `-n auto` is not in `addopts`. `-s` and `--pdb` do not work under xdist.
- When you pass several files, keep the files of one directory together (or pass the directory itself).
  - Reason: if a file from another directory sits between two files of one directory, pytest does not give the later file the fixtures of that directory's `conftest.py`, and its tests fail with `fixture '<name>' not found`. This is pytest's behavior, not a bug in the test (verified 2026-12-03 with pytest 9.1.1: `tests/cli/test_add.py tests/test_layers.py tests/cli/test_close.py` fails with `fixture 'wq' not found`).
  - Run `tests/cli/test_add.py tests/cli/test_close.py tests/test_layers.py`, not `tests/cli/test_add.py tests/test_layers.py tests/cli/test_close.py`.
