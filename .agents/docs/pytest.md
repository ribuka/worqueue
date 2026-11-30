# Pytest execution

## Mandatory

- Run pytest only outside the Codex Windows sandbox.
- Request out-of-sandbox execution before the first pytest run; do not try it in the sandbox first.
- If out-of-sandbox execution is unavailable or denied, do not run pytest; report it instead.
- NEVER change pytest temp-directory settings or test code merely to work around sandbox permission errors.

## Command

- Use `uv run -m pytest -n auto` for the full test suite, and `uv run -m pytest -m e2e -n auto` for the E2E tests.
  - `-n auto` runs the tests in parallel with pytest-xdist, one worker per CPU core.
- Use `uv run -m pytest <test-path>` (without `-n`) for a targeted test.
  - Starting the workers costs more than it saves on a few tests (`tests/store/test_ids.py`: 0.09 s without `-n`, 1.9 s with `-n auto` on 12 cores), so `-n auto` is not in `addopts`.
