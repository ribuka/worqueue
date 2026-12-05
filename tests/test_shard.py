"""Tests of the ``--shard I/N`` option of ``tests/conftest.py``, which CI uses to split the E2E tests into jobs."""

import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[1]
SHARDS = 3


def run_pytest(*args: str) -> subprocess.CompletedProcess[str]:
    """Run ``pytest tests/e2e -m e2e -q`` with ``args`` added in a process of its own, and return the finished process.

    Parameters
    ----------
    *args : str
        The arguments added to ``pytest tests/e2e -m e2e -q -p no:cacheprovider``.

    Returns
    -------
    subprocess.CompletedProcess[str]
        The process, with its stdout and stderr as text.
    """
    command = [sys.executable, "-m", "pytest", "tests/e2e", "-m", "e2e", "-q", "-p", "no:cacheprovider", *args]
    return subprocess.run(command, cwd=ROOT, capture_output=True, text=True, encoding="utf-8", check=False)


def collected_ids(*args: str) -> list[str]:
    """Return the IDs of the E2E tests collected with ``args`` added, in collection order."""
    result = run_pytest("--collect-only", *args)
    assert result.returncode == 0, result.stdout + result.stderr
    return [line for line in result.stdout.splitlines() if "::" in line]


def test_each_shard_takes_every_nth_test_in_collection_order() -> None:
    """Each run of ``1/N`` to ``N/N`` keeps the tests whose position, divided by N, leaves I - 1: together, all once."""
    every = collected_ids()

    for index in range(1, SHARDS + 1):
        assert collected_ids("--shard", f"{index}/{SHARDS}") == every[index - 1 :: SHARDS]


@pytest.mark.parametrize(
    ("value", "workers"), [("0/3", []), ("4/3", []), ("x", []), ("x", ["-n", "1"])], ids=["0", "over", "x", "xdist"]
)
def test_a_wrong_shard_is_a_usage_error(value: str, workers: list[str]) -> None:
    """A value that is not ``I/N`` with ``1 <= I <= N`` stops pytest with its usage error, naming the value, with xdist too.

    It runs the tests rather than only collecting them: xdist starts no workers with ``--collect-only``.
    """
    result = run_pytest("--shard", value, *workers)

    assert result.returncode == pytest.ExitCode.USAGE_ERROR
    assert f"--shard must be I/N with 1 <= I <= N: {value}" in result.stdout + result.stderr
