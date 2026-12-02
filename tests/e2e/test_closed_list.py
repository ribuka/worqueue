"""E2E tests of the list of the closed tasks: its rows, the top bar, its pages, and what it says when empty."""

from dataclasses import replace
from datetime import datetime
from pathlib import Path
from urllib.parse import unquote

import pytest
from playwright.sync_api import Page, expect

from worqueue.store.ops import NewTask, add_task, close_task
from worqueue.store.task import read_task, write_task

pytestmark = pytest.mark.e2e


def open_page(page: Page, url: str) -> None:
    """Open a URL of the page and wait until it has read what it shows."""
    page.goto(url)
    page.wait_for_load_state("networkidle")


def hash_of(page: Page) -> str:
    """Return the URL's hash, decoded."""
    return unquote(page.evaluate("location.hash"))


def expect_row_ids(page: Page, ids: list[int]) -> None:
    """Wait until the list's rows are those of ``ids``, from the top."""
    rows = page.locator("#queue li")
    expect(rows).to_have_count(len(ids))
    for index, task_id in enumerate(ids):
        expect(rows.nth(index)).to_have_attribute("data-id", str(task_id))


@pytest.fixture
def three_closed(data: Path, now: datetime) -> None:
    """Create a todo task (1) and three closed ones: done (2), canceled (3), and done (4) with a label."""
    for title, labels in [("開いている", ()), ("終えた", ()), ("やめた", ()), ("ラベル付き", ("バグ",))]:
        add_task(data, NewTask(title=title, kind="implement", labels=labels), now)
    close_task(data, 2, "done", None, now)
    close_task(data, 3, "canceled", None, now)
    close_task(data, 4, "done", None, now)


@pytest.mark.usefixtures("three_closed")
def test_the_closed_tasks_are_listed_with_their_marks_without_drags(page: Page, server: str) -> None:
    """The closed tasks come the largest ID first, marked, without a position or a drag; a click opens the detail."""
    open_page(page, f"{server}#?status=closed")

    expect_row_ids(page, [4, 3, 2])
    meta = page.locator("#queue li .issue-meta")
    expect(meta).to_have_text(
        ["ID 4 · ✓ done · 実装 · me", "ID 3 · ⊘ canceled · 実装 · me", "ID 2 · ✓ done · 実装 · me"]
    )
    expect(meta.nth(0).locator(".status")).to_have_class("status status-done")
    expect(meta.nth(1).locator(".status")).to_have_class("status status-canceled")
    for index in range(3):
        expect(page.locator("#queue li").nth(index)).not_to_have_attribute("draggable", "true")
    expect(page.locator("#queue .issue-suggest")).to_have_count(0)
    expect(page.locator("#count")).to_have_text("closed 3 件")
    expect(page.locator("#ratio")).to_be_hidden()
    expect(page.locator("#suggest-count")).to_be_hidden()
    expect(page.locator("#closed-pager")).to_be_hidden()

    page.locator('#queue li[data-id="3"]').click()
    expect(page.locator("#detail-title")).to_have_text("やめた #3")

    page.locator('#queue li[data-id="4"] .label', has_text="バグ").click()
    expect_row_ids(page, [4])
    assert hash_of(page) == "#?label=バグ&status=closed"
    expect(page.locator("#count")).to_have_text("closed 1 件")

    open_page(page, f"{server}#?status=canceled")
    expect_row_ids(page, [3])
    expect(page.locator("#filter-status > summary")).to_have_text("状態: canceled")

    page.click("#filter-clear")
    expect_row_ids(page, [1])
    expect(page.locator("#ratio")).to_be_visible()
    expect(page.locator("#count")).to_have_text("1 件")


def test_more_than_a_hundred_closed_tasks_are_listed_by_pages(
    page: Page, server: str, data: Path, now: datetime
) -> None:
    """With 150 closed tasks, the list shows 100 per page; 次へ and 前へ move, and a new condition goes to page 1."""
    add_task(data, NewTask(title="閉じたタスク1", kind="implement"), now)
    close_task(data, 1, "done", None, now)
    first = read_task(data, 1)
    for task_id in range(2, 151):
        write_task(data, replace(first, id=task_id, title=f"閉じたタスク{task_id}"))
    open_page(page, server)

    page.click("#filter-status > summary")
    page.locator("#filter-status .menu-group", has_text="closed").click()
    expect(page.locator("#queue li")).to_have_count(100)
    expect(page.locator("#queue li").first).to_have_attribute("data-id", "150")
    expect(page.locator("#closed-range")).to_have_text("1–100 / 全 150 件")
    expect(page.locator("#closed-prev")).to_be_disabled()
    expect(page.locator("#closed-next")).to_be_enabled()

    page.click("#closed-next")
    expect(page.locator("#queue li")).to_have_count(50)
    expect(page.locator("#queue li").first).to_have_attribute("data-id", "50")
    assert hash_of(page) == "#?status=closed&page=2"
    expect(page.locator("#closed-range")).to_have_text("101–150 / 全 150 件")
    expect(page.locator("#closed-next")).to_be_disabled()
    expect(page.locator("#closed-prev")).to_be_enabled()

    page.reload()
    page.wait_for_load_state("networkidle")
    expect(page.locator("#closed-range")).to_have_text("101–150 / 全 150 件")

    page.fill("#filter-search", "タスク14")
    page.press("#filter-search", "Enter")
    expect(page.locator("#queue li")).to_have_count(11)
    expect(page.locator("#queue li").first).to_have_attribute("data-id", "149")
    expect(page.locator("#closed-pager")).to_be_hidden()
    assert hash_of(page) == "#?status=closed&q=タスク14"

    open_page(page, f"{server}#?status=closed&page=2")
    page.click("#closed-prev")
    expect(page.locator("#queue li")).to_have_count(100)
    assert hash_of(page) == "#?status=closed"


@pytest.mark.usefixtures("three_closed")
def test_a_page_past_the_last_and_an_unmatched_filter_say_nothing_matches(page: Page, server: str) -> None:
    """A page past the last one and a filter no closed task matches say 条件に合うタスクはありません."""
    open_page(page, f"{server}#?status=closed&page=3")
    expect(page.locator("#queue li")).to_have_count(0)
    expect(page.locator("#queue-empty")).to_have_text("条件に合うタスクはありません")

    open_page(page, f"{server}#?status=closed&q=存在しない")
    expect(page.locator("#queue-empty")).to_have_text("条件に合うタスクはありません")
    expect(page.locator("#count")).to_have_text("closed 0 件")
    expect(page.locator("#error")).to_be_hidden()


def test_no_closed_task_says_so(page: Page, server: str, data: Path, now: datetime) -> None:
    """With no closed task and no other condition, the list says 閉じたタスクはありません."""
    add_task(data, NewTask(title="開いている", kind="implement"), now)
    open_page(page, f"{server}#?status=done")

    expect(page.locator("#queue li")).to_have_count(0)
    expect(page.locator("#queue-empty")).to_have_text("閉じたタスクはありません")
    expect(page.locator("#queue-empty")).to_be_visible()
