"""E2E tests of the data a test prepares: its writes run no git, and the page's writes still commit."""

from collections.abc import Callable
from datetime import datetime
from pathlib import Path

import pytest
from playwright.sync_api import Page, expect

from worqueue.store.ops import NewTask, add_task

pytestmark = pytest.mark.e2e


def test_a_task_the_test_adds_is_written_without_a_git_repository(data: Path, now: datetime) -> None:
    """A task added from the test's thread is written, and data/ does not become a git repository."""
    add_task(data, NewTask(title="一つ目", kind="implement"), now)

    assert (data / "tasks" / "1.md").is_file()
    assert not (data / ".git").exists()


def test_a_write_from_the_page_is_committed(
    page: Page, server: str, data: Path, now: datetime, git: Callable[..., str]
) -> None:
    """An entry of the history written from the page is committed, as the only commit of data/."""
    add_task(data, NewTask(title="一つ目", kind="implement"), now)
    page.goto(server)
    page.locator('#queue li[data-id="1"] .issue-title').click()
    expect(page.locator("#detail-title")).to_have_text("一つ目 #1")

    page.click("#history-section > summary")
    page.fill("#log-content", "メモ")
    page.click("#log-submit")
    expect(page.locator("#history")).to_contain_text("メモ")

    assert git(data, "log", "--format=%s").splitlines() == ["log 1: メモ"]
