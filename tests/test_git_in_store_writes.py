"""Tests of the shared setup's ``git_in_store_writes``: the store's writes run git only where a test checks it."""

from collections.abc import Callable
from datetime import datetime
from pathlib import Path

import pytest

from worqueue.store.ops import NewTask, add_task


def test_a_write_of_a_test_without_git_is_not_committed(data: Path, now: datetime) -> None:
    """A test that does not request ``git`` writes the task, and data/ does not become a git repository."""
    add_task(data, NewTask(title="一つ目", kind="implement"), now)

    assert (data / "tasks" / "1.md").is_file()
    assert not (data / ".git").exists()


def test_a_write_of_a_test_with_git_is_committed(data: Path, now: datetime, git: Callable[..., str]) -> None:
    """A test that requests ``git`` commits each write, as without the tests."""
    add_task(data, NewTask(title="一つ目", kind="implement"), now)
    add_task(data, NewTask(title="二つ目", kind="implement"), now)

    assert git(data, "rev-list", "--count", "HEAD") == "2\n"


@pytest.mark.real_git
def test_a_write_of_a_test_marked_real_git_is_committed(data: Path, now: datetime) -> None:
    """A test marked ``real_git`` commits its writes without requesting ``git``: the branch ``main`` has a commit."""
    add_task(data, NewTask(title="一つ目", kind="implement"), now)

    assert (data / ".git" / "refs" / "heads" / "main").is_file()
