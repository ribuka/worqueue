"""E2E tests of the board's columns by bucket and by assignee.

The choice kept in localStorage, the columns and their cards, the accordion of the closed tasks, the drags between
and within the columns, and the status filter.

Drags are Playwright's synthetic mouse operations (``drag_to``); they do not go through the OS's drag and drop.
"""

from datetime import datetime
from pathlib import Path
from typing import Any

import pytest
from playwright.sync_api import Locator, Page, expect

from worqueue.store.ops import NewTask, TaskEdit, add_task, close_task, edit_task
from worqueue.store.queue import read_queue
from worqueue.store.task import read_task

pytestmark = pytest.mark.e2e

STORAGE_KEY = "worqueue.board.columns"


def add(data: Path, now: datetime, *tasks: dict[str, Any]) -> None:
    """Create one task per dict of fields given (``status``, ``bucket``, ``assignee``), in order (IDs 1, 2, ...)."""
    for number, fields in enumerate(tasks, start=1):
        add_task(data, NewTask(title=f"タスク {number}", kind="implement", **fields), now)


def keep_columns(page: Page, kind: str) -> None:
    """Make every page the test opens start with the columns of ``kind`` kept in localStorage."""
    page.add_init_script(f"localStorage.setItem('{STORAGE_KEY}', '{kind}')")


def open_board(page: Page, server: str, query: str = "") -> None:
    """Open the page on the board (with the filter's query, if any) and wait for it to be drawn."""
    page.goto(f"{server}#kanban{query}")
    expect(page.locator("#board")).to_be_visible()
    page.wait_for_load_state("networkidle")


def column(page: Page, value: str) -> Locator:
    """Return the locator of the value column of ``value``."""
    return page.locator(f'#board .column[data-group="{value}"]')


def groups(page: Page) -> list[str]:
    """Return the values of the value columns shown, from the left."""
    return page.locator("#board .column[data-group]").evaluate_all("columns => columns.map(c => c.dataset.group)")


def open_ids(page: Page, value: str) -> list[int]:
    """Return the IDs of the cards of a value column out of its accordion, from the top."""
    cards = column(page, value).locator(":scope > .cards > .card")
    return [int(i) for i in cards.evaluate_all("cards => cards.map(c => c.dataset.id)")]


def card(page: Page, value: str, task_id: int) -> Locator:
    """Return the locator of a task's card in the value column of ``value``."""
    return column(page, value).locator(f'.card[data-id="{task_id}"]')


def accordion(page: Page, value: str) -> Locator:
    """Return the locator of the accordion of the closed tasks of a value column."""
    return column(page, value).locator("details.column-closed")


def test_the_choice_of_the_columns_is_kept_in_local_storage_not_in_the_hash(
    page: Page, server: str, data: Path, now: datetime
) -> None:
    """バケット is pressed and kept in localStorage; the hash stays, and a reload or a view switch keeps the columns."""
    add(data, now, {"bucket": "A"})
    open_board(page, server)
    choice = page.locator("#board-columns-choice")
    expect(choice.locator('button[data-columns="status"]')).to_have_attribute("aria-pressed", "true")

    choice.locator('button[data-columns="bucket"]').click()

    expect(choice.locator('button[data-columns="bucket"]')).to_have_attribute("aria-pressed", "true")
    expect(choice.locator('button[data-columns="status"]')).to_have_attribute("aria-pressed", "false")
    expect(column(page, "A")).to_be_visible()
    expect(page.locator('#board .column[data-status="todo"]')).to_be_hidden()
    assert page.evaluate(f"localStorage.getItem('{STORAGE_KEY}')") == "bucket"
    assert page.evaluate("location.hash") == "#kanban"

    page.reload()
    expect(column(page, "A")).to_be_visible()
    page.click("#view-list")
    expect(page.locator("#list")).to_be_visible()
    page.click("#view-board")
    expect(column(page, "A")).to_be_visible()
    expect(page.locator(".board-columns")).to_have_attribute("data-columns", "bucket")


def test_the_bucket_columns_are_in_the_order_of_the_names_with_none_last(
    page: Page, server: str, data: Path, now: datetime
) -> None:
    """The columns are A, B, None; each has its open tasks in queue order with their status, without the bucket."""
    add(
        data,
        now,
        {"bucket": "B", "status": "todo"},
        {"bucket": "A", "status": "doing"},
        {"bucket": None, "status": "waiting"},
        {"bucket": "A", "status": "todo"},
        {"bucket": "B", "status": "waiting", "assignee": "佐藤"},
    )
    keep_columns(page, "bucket")
    open_board(page, server)

    assert groups(page) == ["A", "B", "None"]
    assert [open_ids(page, value) for value in ("A", "B", "None")] == [[2, 4], [1, 5], [3]]
    expect(column(page, "A").locator("h2")).to_have_text("A 2")
    expect(column(page, "None").locator("h2")).to_have_text("None 1")
    expect(card(page, "A", 2).locator(".card-meta")).to_have_text("doing · 実装 · me")
    expect(card(page, "B", 5).locator(".card-meta")).to_have_text("waiting · 実装 · 佐藤")
    expect(card(page, "B", 5).locator(".card-meta .status")).to_have_class("status status-waiting")
    expect(page.locator(".board-empty")).to_be_hidden()


def test_the_assignee_columns_have_me_first_and_no_none(page: Page, server: str, data: Path, now: datetime) -> None:
    """The columns are 自分, then the others in the order of sort(); the assignee is not on the cards."""
    add(data, now, {"assignee": "加藤"}, {"assignee": "me", "bucket": "A"}, {"assignee": "佐藤"})
    keep_columns(page, "assignee")
    open_board(page, server)

    assert groups(page) == ["me", "佐藤", "加藤"]
    headings = page.locator("#board .column[data-group] h2")
    expect(headings).to_have_text(["自分 1", "佐藤 1", "加藤 1"])
    expect(card(page, "me", 2).locator(".card-meta")).to_have_text("todo · 実装 · A")


def test_an_empty_queue_shows_that_it_is_empty(page: Page, server: str) -> None:
    """Without a value to show, the board says the queue is empty instead of the columns."""
    keep_columns(page, "bucket")
    open_board(page, server)

    expect(page.locator(".board-empty")).to_have_text("キューは空です")
    expect(page.locator("#board .column[data-group]")).to_have_count(0)
    expect(page.locator('#board .column[data-status="todo"]')).to_be_hidden()


def test_the_accordion_of_the_closed_tasks_is_folded_and_kept_open_on_the_page(
    page: Page, server: str, data: Path, now: datetime
) -> None:
    """The accordion of closed 22 件 starts folded and shows 20 cards and ほか 2 件; opened, it stays open after a write, not a reload."""
    add(data, now, {"bucket": "B"}, {"bucket": "B"}, *({"bucket": "A"} for _ in range(23)))
    for task_id in range(4, 26):
        close_task(data, task_id, "done", None, now)
    keep_columns(page, "bucket")
    open_board(page, server)
    folded = accordion(page, "A")

    expect(folded.locator(":scope > summary")).to_have_text("closed 22 件")
    expect(folded).not_to_have_attribute("open", "")
    expect(accordion(page, "B")).to_have_count(0)
    folded.locator(":scope > summary").click()
    expect(folded).to_have_attribute("open", "")
    expect(folded.locator(".card")).to_have_count(20)
    expect(folded.locator(".card").first).to_have_attribute("data-id", "25")
    expect(folded.locator(".more")).to_have_text("ほか 2 件")

    card(page, "B", 2).drag_to(card(page, "B", 1), target_position={"x": 10, "y": 3})
    expect(column(page, "B").locator(":scope > .cards > .card").first).to_have_attribute("data-id", "2")
    assert read_queue(data) == [2, 1, 3]
    expect(accordion(page, "A")).to_have_attribute("open", "")

    page.reload()
    expect(accordion(page, "A").locator(":scope > summary")).to_have_text("closed 22 件")
    expect(accordion(page, "A")).not_to_have_attribute("open", "")


def test_a_drop_on_another_bucket_column_changes_only_the_bucket(
    page: Page, server: str, data: Path, now: datetime
) -> None:
    """Between the bucket columns the bucket changes (None takes it off); the status and the queue's order stay."""
    add(data, now, {"bucket": "A", "status": "doing"}, {"bucket": "B"}, {"bucket": None}, {"bucket": "A"})
    keep_columns(page, "bucket")
    open_board(page, server)

    card(page, "A", 1).drag_to(column(page, "B"))
    expect(card(page, "B", 1)).to_be_visible()
    assert (read_task(data, 1).bucket, read_task(data, 1).status) == ("B", "doing")

    card(page, "A", 4).drag_to(column(page, "None"))
    expect(card(page, "None", 4)).to_be_visible()
    expect(column(page, "A")).to_have_count(0)
    assert (read_task(data, 4).bucket, read_task(data, 4).status) == (None, "todo")
    assert read_queue(data) == [1, 2, 3, 4]
    expect(page.locator("#error")).to_be_hidden()


def test_a_drop_on_another_assignee_column_changes_only_the_assignee(
    page: Page, server: str, data: Path, now: datetime
) -> None:
    """From 自分 to 佐藤, the assignee changes without asking; the status and the queue's order stay."""
    add(data, now, {"assignee": "me", "status": "waiting"}, {"assignee": "佐藤"})
    keep_columns(page, "assignee")
    open_board(page, server)

    card(page, "me", 1).drag_to(column(page, "佐藤"))

    expect(card(page, "佐藤", 1)).to_be_visible()
    assert (read_task(data, 1).assignee, read_task(data, 1).status) == ("佐藤", "waiting")
    assert read_queue(data) == [1, 2]


def test_a_closed_card_moves_to_another_column_and_stays_closed(
    page: Page, server: str, data: Path, now: datetime
) -> None:
    """A card of the accordion dropped on another column changes its bucket and stays done."""
    add(data, now, {"bucket": "A"}, {"bucket": "A"}, {"bucket": "B"})
    close_task(data, 2, "done", None, now)
    keep_columns(page, "bucket")
    open_board(page, server)
    accordion(page, "A").locator(":scope > summary").click()

    card(page, "A", 2).drag_to(column(page, "B"))

    expect(accordion(page, "B").locator(":scope > summary")).to_have_text("closed 1 件")
    assert (read_task(data, 2).bucket, read_task(data, 2).status) == ("B", "done")
    assert read_queue(data) == [1, 3]


def test_a_drop_on_the_columns_own_accordion_does_not_close_the_task(
    page: Page, server: str, data: Path, now: datetime
) -> None:
    """On its own column's accordion, an open task goes after the column's last card and stays open."""
    add(data, now, {"bucket": "A"}, {"bucket": "B"}, {"bucket": "A"}, {"bucket": "A"})
    close_task(data, 4, "done", None, now)
    keep_columns(page, "bucket")
    open_board(page, server)

    card(page, "A", 1).drag_to(accordion(page, "A").locator(":scope > summary"))

    expect(column(page, "A").locator(":scope > .cards > .card").first).to_have_attribute("data-id", "3")
    assert read_queue(data) == [2, 3, 1]
    assert read_task(data, 1).status == "todo"
    expect(accordion(page, "A").locator(":scope > summary")).to_have_text("closed 1 件")


def test_a_drop_within_a_column_moves_the_task_in_the_queue(
    page: Page, server: str, data: Path, now: datetime
) -> None:
    """Within a column, a card dropped on another card's upper half goes just before it in the queue."""
    add(data, now, {"bucket": "A"}, {"bucket": "B"}, {"bucket": "A"})
    keep_columns(page, "bucket")
    open_board(page, server)

    card(page, "A", 3).drag_to(card(page, "A", 1), target_position={"x": 10, "y": 3})

    expect(column(page, "A").locator(":scope > .cards > .card").first).to_have_attribute("data-id", "3")
    assert read_queue(data) == [3, 1, 2]
    assert read_task(data, 3).bucket == "A"


def test_a_bucket_change_of_a_file_changed_after_reading_shows_an_error(
    page: Page, server: str, data: Path, now: datetime
) -> None:
    """A task file changed after the board read it is not overwritten; the error bar says so and the board is read again."""
    add(data, now, {"bucket": "A"}, {"bucket": "B"})
    keep_columns(page, "bucket")
    open_board(page, server)
    edit_task(data, 1, TaskEdit(status="waiting"), None, now)
    after = (data / "tasks" / "1.md").read_bytes()

    card(page, "A", 1).drag_to(column(page, "B"))

    expect(page.locator("#error")).to_contain_text("変わりました")
    expect(card(page, "A", 1).locator(".card-meta .status")).to_have_text("waiting")
    assert (data / "tasks" / "1.md").read_bytes() == after


@pytest.fixture
def filtered(data: Path, now: datetime, page: Page) -> None:
    """Create open tasks in A (todo, doing) and B (doing), and closed ones in A (done, canceled) and B (done)."""
    add(
        data,
        now,
        {"bucket": "A"},
        {"bucket": "A", "status": "doing"},
        {"bucket": "B", "status": "doing"},
        {"bucket": "A"},
        {"bucket": "A"},
        {"bucket": "B"},
    )
    close_task(data, 4, "done", None, now)
    close_task(data, 5, "canceled", None, now)
    close_task(data, 6, "done", None, now)
    keep_columns(page, "bucket")


def counts(page: Page) -> list[str]:
    """Return the counts of the headings of the value columns, from the left."""
    return page.locator("#board .column[data-group] .column-count").all_text_contents()


@pytest.mark.usefixtures("filtered")
@pytest.mark.parametrize(
    ("query", "shown", "cards", "heading_counts", "accordions"),
    [
        ("", ["A", "B"], [[1, 2], [3]], ["2", "1"], 2),
        ("?bucket=A", ["A"], [[1, 2]], ["2"], 1),
        ("?bucket=C", ["C"], [[]], ["0"], 0),
        ("?status=doing", ["A", "B"], [[2], [3]], ["1", "1"], 0),
        ("?status=closed", ["A", "B"], [[5, 4], [6]], ["2", "1"], 0),
        ("?status=done", ["A", "B"], [[4], [6]], ["1", "1"], 0),
        ("?status=canceled", ["A", "B"], [[5], []], ["1", "0"], 0),
    ],
    ids=["open", "bucket", "bucket-not-in-the-queue", "doing", "closed", "done", "canceled"],
)
def test_the_filter_narrows_the_columns_and_their_cards(
    page: Page,
    server: str,
    query: str,
    shown: list[str],
    cards: list[list[int]],
    heading_counts: list[str],
    accordions: int,
) -> None:
    """The bucket of the filter leaves its column alone; an open status shows its tasks, a closed one its closed tasks."""
    open_board(page, server, query)

    expect(page.locator("#board .column[data-group]")).to_have_count(len(shown))
    assert groups(page) == shown
    assert [open_ids(page, value) for value in shown] == cards
    assert counts(page) == heading_counts
    expect(page.locator("#board .column-closed")).to_have_count(accordions)


def test_a_suggested_task_scrolls_to_its_card_in_the_value_columns(
    page: Page, server: str, data: Path, now: datetime
) -> None:
    """After switching from the status columns, a task pressed in the sidebar brings its card of a value column into view."""
    for number in range(1, 31):
        due = now.date() if number == 30 else None
        add_task(data, NewTask(title=f"タスク {number}", kind="implement", bucket="A", due=due), now)
    page.set_viewport_size({"width": 1280, "height": 400})
    open_board(page, server)
    expect(page.locator('#board .column[data-status="todo"] .card')).to_have_count(30)

    page.locator('#board-columns-choice button[data-columns="bucket"]').click()
    target = card(page, "A", 30)
    expect(target).to_be_attached()
    expect(target).not_to_be_in_viewport()
    page.locator('#sidebar-suggest .sidebar-task[data-id="30"]').click()

    expect(page.locator("#detail-title")).to_have_text("タスク 30 #30")
    expect(target).to_be_in_viewport()
