"""E2E tests of where the store's writes run git: never on the test's thread, and for the page only where it is checked."""

from collections.abc import Callable
from datetime import datetime
from pathlib import Path

import pytest
from playwright.sync_api import Page, expect

from worqueue.store.ops import NewTask, add_task

pytestmark = pytest.mark.e2e


def fill_log(page: Page, server: str, data: Path, now: datetime) -> None:
    """Create task 1, open it in the detail panel, and fill an entry of its history to write (``メモ``)."""
    add_task(data, NewTask(title="一つ目", kind="implement"), now)
    page.goto(server)
    page.locator('#queue li[data-id="1"] .issue-title').click()
    expect(page.locator("#detail-title")).to_have_text("一つ目 #1")
    page.click("#history-section > summary")
    page.fill("#log-content", "メモ")


def test_a_task_the_test_adds_is_written_without_a_git_repository(
    data: Path, now: datetime, git: Callable[..., str]
) -> None:
    """A task added from the test's thread is written, and data/ does not become a git repository, with ``git`` too."""
    add_task(data, NewTask(title="一つ目", kind="implement"), now)

    assert (data / "tasks" / "1.md").is_file()
    assert not (data / ".git").exists()


def test_a_write_from_the_page_is_committed_in_a_test_with_git(
    page: Page,
    server: str,
    data: Path,
    now: datetime,
    git: Callable[..., str],
    wait_for_write: Callable[[str, Callable[[], None]], None],
) -> None:
    """In a test that requests ``git``, an entry of the history written from the page is the only commit of data/."""
    fill_log(page, server, data, now)

    wait_for_write("/api/tasks/1/log", lambda: page.click("#log-submit"))

    expect(page.locator("#history")).to_contain_text("メモ")
    assert git(data, "log", "--format=%s").splitlines() == ["log 1: メモ"]


def test_a_write_from_the_page_is_not_committed_in_a_test_without_git(
    page: Page, server: str, data: Path, now: datetime
) -> None:
    """In a test that does not request ``git``, an entry written from the page is written, and nothing is committed."""
    fill_log(page, server, data, now)

    page.click("#log-submit")

    expect(page.locator("#history")).to_contain_text("メモ")
    assert "メモ" in (data / "tasks" / "1.md").read_text(encoding="utf-8")
    assert not (data / ".git").exists()
