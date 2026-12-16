"""E2E tests of closing and reopening in the detail panel: 完了にする, 中止にする, 開き直す, and a closed task's edit."""

from datetime import datetime
from pathlib import Path

import pytest
from playwright.sync_api import Page, expect

from worqueue.store.ops import NewTask, add_task, close_task
from worqueue.store.queue import read_queue
from worqueue.store.task import read_task

pytestmark = pytest.mark.e2e


def open_task(page: Page, url: str, task_id: int) -> None:
    """Open a URL of the page and the task's row in the detail panel."""
    page.goto(url)
    page.locator(f'#queue li[data-id="{task_id}"] .issue-title').click()
    expect(page.locator("#detail-title")).to_contain_text(str(task_id))


def test_canceling_and_reopening_keep_the_panel_open(page: Page, server: str, data: Path, now: datetime) -> None:
    """中止にする closes the task with its reason and shows it closed; 開き直す puts it back at the queue's bottom."""
    add_task(data, NewTask(title="作業", kind="implement", status="doing"), now)
    add_task(data, NewTask(title="次", kind="implement"), now)
    open_task(page, server, 1)
    expect(page.locator("#reopen")).to_be_hidden()

    page.fill("#close-reason", "不要")
    page.click("#close-cancel")

    expect(page.locator("#detail-status")).to_have_text("⊘ canceled（中止）")
    expect(page.locator("#history")).to_contain_text("中止: 不要")
    expect(page.locator("#close-form")).to_be_hidden()
    expect(page.locator("#reopen")).to_be_visible()
    expect(page.locator('#queue li[data-id="1"]')).to_have_count(0)
    assert read_task(data, 1).status == "canceled"
    assert read_queue(data) == [2]

    page.click("#reopen")

    expect(page.locator("#detail-status")).to_have_text("todo")
    expect(page.locator("#close-form")).to_be_visible()
    expect(page.locator("#close-reason")).to_have_value("")
    expect(page.locator("#reopen")).to_be_hidden()
    expect(page.locator("#queue li").last).to_have_attribute("data-id", "1")
    assert read_task(data, 1).status == "todo"
    assert read_queue(data) == [2, 1]
    expect(page.locator("#error")).to_be_hidden()


def test_a_closed_task_is_edited_without_its_status_and_can_be_logged(
    page: Page, server: str, data: Path, now: datetime
) -> None:
    """A done task opened from the closed list shows its status as text in the edit form and saves other fields."""
    add_task(data, NewTask(title="終えた", kind="implement", bucket="案件A"), now)
    close_task(data, 1, "done", None, now)
    open_task(page, f"{server}#?status=closed", 1)
    expect(page.locator("#detail-status")).to_have_text("✓ done（完了）")
    expect(page.locator("#close-form")).to_be_hidden()

    page.click("#detail-edit")
    expect(page.locator("#edit-status")).to_be_hidden()
    expect(page.locator("#edit-status-closed")).to_have_text("✓ done（完了）")
    page.fill("#edit-title", "終えた作業")
    page.click("#edit-save")

    expect(page.locator("#detail-title")).to_have_text("終えた作業 #1")
    assert read_task(data, 1).title == "終えた作業"
    assert read_task(data, 1).status == "done"

    page.click("#history-section > summary")
    page.fill("#log-content", "あとで振り返る")
    page.click("#log-submit")
    expect(page.locator("#history")).to_contain_text("あとで振り返る")
    expect(page.locator("#error")).to_be_hidden()


def test_completing_keeps_the_panel_open_on_the_done_task(page: Page, server: str, data: Path, now: datetime) -> None:
    """完了にする closes the task as done without a reason, and the panel then offers 開き直す."""
    add_task(data, NewTask(title="作業", kind="implement"), now)
    open_task(page, server, 1)

    page.click("#close-done")

    expect(page.locator("#detail-status")).to_have_text("✓ done（完了）")
    expect(page.locator("#reopen")).to_be_visible()
    assert read_task(data, 1).status == "done"
    assert read_task(data, 1).markdown.endswith("- 2026-11-24 09:10 完了\n")
