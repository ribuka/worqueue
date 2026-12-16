"""E2E tests of the fixture ``hold_writes``: it holds the page's writes of one method and lets the other requests go on."""

import re
from collections.abc import Callable
from datetime import datetime
from pathlib import Path

import pytest
from playwright.sync_api import Page, expect

from worqueue.store.ops import NewTask, add_task
from worqueue.store.task import read_task

pytestmark = pytest.mark.e2e

# Reads task 1 by the page's fetch, as the detail panel does, and returns the status; fails after 5 seconds.
READ_TASK_1 = """async () => {
  const response = await fetch("/api/tasks/1", { signal: AbortSignal.timeout(5000) });
  return response.status;
}"""


def test_a_held_patch_lets_a_get_of_the_same_url_go_on(
    page: Page, server: str, data: Path, now: datetime, hold_writes: Callable
) -> None:
    """While the PATCH of task 1 is held, the page's GET of task 1 is answered; the PATCH is sent once continued."""
    add_task(data, NewTask(title="タスク", kind="implement", bucket="案件A"), now)
    page.goto(server)
    page.locator('#queue li[data-id="1"] .issue-title').click()
    page.click("#detail-edit")
    page.fill("#edit-title", "新しいタイトル")

    held = hold_writes(re.compile(r"/api/tasks/1$"), "PATCH", lambda: page.click("#edit-save"))

    assert page.evaluate(READ_TASK_1) == 200
    assert [route.request.method for route in held.routes] == ["PATCH"]
    assert read_task(data, 1).title == "タスク"

    held.routes[0].continue_()

    expect(page.locator("#detail-title")).to_have_text("新しいタイトル #1")
    assert read_task(data, 1).title == "新しいタイトル"
