"""E2E tests of the kanban board: moves within a column, status changes between columns, the closed column, and the view switch.

Drags are Playwright's synthetic mouse operations (``drag_to``); they do not go through the OS's drag and drop.
"""

import re
from collections.abc import Callable
from datetime import datetime
from pathlib import Path

import pytest
from playwright.sync_api import Locator, Page, Position, expect

from worqueue.store.ops import NewTask, TaskEdit, add_task, close_task, edit_task
from worqueue.store.queue import read_queue
from worqueue.store.task import read_task

pytestmark = pytest.mark.e2e


def add(data: Path, now: datetime, *statuses: str) -> None:
    """Create one task per status given, in order (IDs 1, 2, ...)."""
    for number, status in enumerate(statuses, start=1):
        add_task(data, NewTask(title=f"タスク {number}", kind="implement", status=status), now)


def column(page: Page, status: str) -> Locator:
    """Return the locator of the column of a status."""
    return page.locator(f'#board .column[data-status="{status}"]')


def card(page: Page, status: str, task_id: int) -> Locator:
    """Return the locator of a task's card in the column of a status."""
    return column(page, status).locator(f'.card[data-id="{task_id}"]')


def ids_in(page: Page, status: str) -> list[int]:
    """Return the IDs of the cards in a column, from the top."""
    return [int(i) for i in column(page, status).locator(".card").evaluate_all("cards => cards.map(c => c.dataset.id)")]


def open_board(page: Page, server: str) -> None:
    """Open the page on the board and wait for it to be drawn."""
    page.goto(f"{server}#kanban")
    expect(page.locator("#board")).to_be_visible()
    page.wait_for_load_state("networkidle")


def test_dropping_on_the_upper_half_of_a_card_puts_the_task_before_it(
    page: Page, server: str, data: Path, now: datetime, wait_for_write: Callable[[str, Callable[[], None]], None]
) -> None:
    """Within a column, a card dropped on another card's upper half goes just before it in the queue."""
    add(data, now, "todo", "todo", "todo")
    open_board(page, server)

    wait_for_write(
        "/api/tasks/3/move",
        lambda: card(page, "todo", 3).drag_to(card(page, "todo", 1), target_position={"x": 10, "y": 3}),
    )

    expect(column(page, "todo").locator(".card").first).to_have_attribute("data-id", "3")
    assert ids_in(page, "todo") == [3, 1, 2]
    assert read_queue(data) == [3, 1, 2]
    expect(page.locator("#error")).to_be_hidden()


def test_dropping_below_the_last_card_puts_the_task_after_it(
    page: Page, server: str, data: Path, now: datetime, lower_half: Callable[[Locator], Position]
) -> None:
    """Below the column's last card, the task goes just after it, past a task of another column in between."""
    add(data, now, "todo", "doing", "todo")
    open_board(page, server)

    target = card(page, "todo", 3)
    card(page, "todo", 1).drag_to(target, target_position=lower_half(target))

    expect(column(page, "todo").locator(".card").first).to_have_attribute("data-id", "3")
    assert ids_in(page, "todo") == [3, 1]
    assert read_queue(data) == [2, 3, 1]
    assert [read_task(data, i).status for i in (1, 2, 3)] == ["todo", "doing", "todo"]


def test_dropping_on_another_column_changes_only_the_status(page: Page, server: str, data: Path, now: datetime) -> None:
    """Between columns, the status changes and the queue keeps its order."""
    add(data, now, "todo", "todo")
    open_board(page, server)

    card(page, "todo", 2).drag_to(column(page, "doing"))

    expect(card(page, "doing", 2)).to_have_count(1)
    assert read_task(data, 2).status == "doing"
    assert read_task(data, 2).markdown.endswith("- 2026-11-24 09:10 状態 todo → doing\n")
    assert read_queue(data) == [1, 2]


def test_dropping_on_closed_completes_and_dropping_back_puts_it_at_the_bottom(
    page: Page, server: str, data: Path, now: datetime
) -> None:
    """Dropping on the closed column completes a task; dropping it back reopens it at the bottom of the queue."""
    add(data, now, "todo", "todo")
    open_board(page, server)

    card(page, "todo", 1).drag_to(column(page, "closed"))

    expect(card(page, "closed", 1)).to_have_count(1)
    assert read_task(data, 1).status == "done"
    assert read_queue(data) == [2]

    card(page, "closed", 1).drag_to(column(page, "waiting"))

    expect(card(page, "waiting", 1)).to_have_count(1)
    assert read_task(data, 1).status == "waiting"
    assert read_queue(data) == [2, 1]


def test_the_closed_column_marks_done_and_canceled_and_moves_tasks_in_and_out(
    page: Page, server: str, data: Path, now: datetime
) -> None:
    """The closed column holds done (✓) and canceled (⊘) cards; a todo card dropped in is done, one dropped out reopens.

    The status filter shows only the closed column for closed, and all four columns by default.
    """
    add(data, now, "todo", "todo", "todo", "doing", "todo")
    close_task(data, 2, "done", None, now)
    close_task(data, 3, "canceled", None, now)
    open_board(page, server)

    closed = column(page, "closed")
    expect(closed.locator("h2")).to_have_text("closed 2")
    expect(closed.locator(".card-state")).to_have_text(["⊘", "✓"])
    expect(closed.locator(".card-state").first).to_have_attribute("title", "中止")
    expect(closed.locator(".card-state").first).to_have_attribute("aria-label", "中止")
    expect(closed.locator(".card-state").last).to_have_attribute("aria-label", "完了")

    card(page, "todo", 1).drag_to(closed)
    expect(closed.locator("h2")).to_have_text("closed 3")
    expect(card(page, "closed", 1).locator(".card-state")).to_have_text("✓")
    assert read_task(data, 1).status == "done"
    assert read_task(data, 1).markdown.endswith("- 2026-11-24 09:10 完了\n")

    card(page, "closed", 3).drag_to(column(page, "todo"))
    expect(card(page, "todo", 3)).to_have_count(1)
    assert read_task(data, 3).status == "todo"
    assert read_queue(data) == [4, 5, 3]

    card(page, "closed", 2).drag_to(closed)
    page.wait_for_load_state("networkidle")
    assert read_task(data, 2).status == "done"

    card(page, "closed", 2).click()
    expect(page.locator("#detail-title")).to_have_text("タスク 2 #2")

    for status in ("todo", "doing", "waiting", "closed"):
        expect(column(page, status)).to_be_visible()
    page.goto(f"{server}#kanban?status=closed")
    expect(column(page, "closed")).to_be_visible()
    for status in ("todo", "doing", "waiting"):
        expect(column(page, status)).to_be_hidden()


def test_a_card_shows_its_bucket_before_the_assignee_only_when_it_has_one(
    page: Page, server: str, data: Path, now: datetime
) -> None:
    """The bucket comes after the kind on the cards of the open and closed columns; none without one."""
    add_task(data, NewTask(title="振る", kind="manage", assignee="佐藤", bucket="案件X"), now)
    add_task(data, NewTask(title="無し", kind="implement"), now)
    add_task(data, NewTask(title="閉じた", kind="implement", bucket="案件Y"), now)
    close_task(data, 3, "done", None, now)
    open_board(page, server)

    expect(card(page, "todo", 1).locator(".card-meta")).to_have_text("管理 · 案件X · 佐藤")
    expect(card(page, "todo", 2).locator(".card-meta")).to_have_text("実装 · me")
    expect(card(page, "closed", 3).locator(".card-meta")).to_have_text("実装 · 案件Y · me")


def test_a_status_change_of_a_file_changed_after_reading_shows_an_error(
    page: Page, server: str, data: Path, now: datetime
) -> None:
    """A task file changed after the board read it is not overwritten; the error bar says so and the board is read again."""
    add(data, now, "todo")
    open_board(page, server)
    edit_task(data, 1, TaskEdit(status="waiting"), None, now)
    after = (data / "tasks" / "1.md").read_bytes()

    card(page, "todo", 1).drag_to(column(page, "doing"))

    expect(page.locator("#error")).to_contain_text("変わりました")
    expect(card(page, "waiting", 1)).to_have_count(1)
    assert (data / "tasks" / "1.md").read_bytes() == after


def test_the_view_is_kept_in_the_hash_and_a_card_opens_the_detail(
    page: Page, server: str, data: Path, now: datetime
) -> None:
    """The view buttons switch through the URL's hash, a reload keeps the view, and a card opens the detail."""
    add(data, now, "todo")
    page.goto(server)
    expect(page.locator("#list")).to_be_visible()

    page.click("#view-board")
    expect(page).to_have_url(f"{server}#kanban")
    expect(page.locator("#board")).to_be_visible()
    expect(page.locator("#list")).to_be_hidden()

    page.reload()
    expect(page.locator("#board")).to_be_visible()
    expect(page.locator("#list")).to_be_hidden()
    card(page, "todo", 1).click()
    expect(page.locator("#detail")).to_be_visible()

    page.click("#view-list")
    expect(page.locator("#list")).to_be_visible()
    expect(page.locator("#board")).to_be_hidden()


def test_a_drop_on_a_board_being_read_again_uses_the_versions_of_the_cards_shown(
    page: Page, server: str, data: Path, now: datetime, hold_reads: Callable
) -> None:
    """While the board is read again, a drop on its old cards carries their versions, not those read later."""
    add(data, now, "todo")
    open_board(page, server)
    edit_task(data, 1, TaskEdit(status="waiting"), None, now)
    after = (data / "tasks" / "1.md").read_bytes()
    page.click("#view-list")  # reads the queue again, with the new version of task 1
    expect(page.locator("#queue li").first).to_contain_text("waiting")

    held = hold_reads(re.compile(r"/api/queue$"), lambda: page.click("#view-board"))
    card(page, "todo", 1).drag_to(column(page, "doing"))

    expect(page.locator("#error")).to_contain_text("変わりました")
    assert (data / "tasks" / "1.md").read_bytes() == after
    held.release()


def widths(page: Page) -> dict[str, float]:
    """Return the width of each status column, by its status."""
    statuses = ("todo", "doing", "waiting", "closed")
    return {status: column(page, status).evaluate("c => c.getBoundingClientRect().width") for status in statuses}


def fold_button(page: Page) -> Locator:
    """Return the locator of the button that folds and opens the closed column."""
    return column(page, "closed").locator("h2 > .column-fold")


def test_the_closed_column_folds_into_a_strip_that_widens_the_others_and_opens_again(
    page: Page, server: str, data: Path, now: datetime
) -> None:
    """Folded, the closed column is a strip of 36px with its count and no cards; opened, it is as before."""
    add(data, now, "todo", "todo")
    close_task(data, 2, "done", None, now)
    open_board(page, server)
    before = widths(page)
    button = fold_button(page)
    expect(button).to_have_attribute("aria-expanded", "true")
    expect(button).to_have_attribute("aria-label", "closed の列を畳む")
    expect(button).to_have_attribute("title", "closed の列を畳む")

    button.click()

    folded = widths(page)
    assert folded["closed"] == 36
    assert folded["todo"] > before["todo"]
    expect(card(page, "closed", 2)).to_be_hidden()
    expect(column(page, "closed").locator(".column-count")).to_be_visible()
    expect(column(page, "closed").locator(".column-count")).to_have_text("1")
    expect(button).to_have_attribute("aria-expanded", "false")
    expect(button).to_have_attribute("aria-label", "closed の列を開く")
    expect(button).to_have_attribute("title", "closed の列を開く")

    button.click()

    assert widths(page) == before
    expect(card(page, "closed", 2)).to_be_visible()
    expect(button).to_have_attribute("aria-expanded", "true")
    expect(button).to_have_attribute("aria-label", "closed の列を畳む")


def test_the_closed_column_stays_folded_on_a_reload_and_opens_for_a_value_it_does_not_know(
    page: Page, server: str, data: Path, now: datetime
) -> None:
    """Whether the column is folded is kept in localStorage; a value other than open or folded opens it."""
    add(data, now, "todo", "todo")
    close_task(data, 2, "done", None, now)
    open_board(page, server)
    fold_button(page).click()
    assert page.evaluate("localStorage.getItem('worqueue.board.closed')") == "folded"

    page.reload()
    page.wait_for_load_state("networkidle")
    expect(fold_button(page)).to_have_attribute("aria-expanded", "false")
    expect(card(page, "closed", 2)).to_be_hidden()
    assert widths(page)["closed"] == 36

    page.evaluate("localStorage.setItem('worqueue.board.closed', 'xyz')")
    page.reload()
    page.wait_for_load_state("networkidle")
    expect(fold_button(page)).to_have_attribute("aria-expanded", "true")
    expect(card(page, "closed", 2)).to_be_visible()


def test_a_card_dropped_on_the_folded_closed_column_is_done(page: Page, server: str, data: Path, now: datetime) -> None:
    """The strip of the folded closed column still takes a drop, which completes the task."""
    add(data, now, "todo", "todo")
    open_board(page, server)
    fold_button(page).click()

    card(page, "todo", 1).drag_to(column(page, "closed"))

    expect(column(page, "closed").locator(".column-count")).to_have_text("1")
    assert read_task(data, 1).status == "done"
    assert read_queue(data) == [2]
    expect(card(page, "closed", 1)).to_be_hidden()


def test_a_filter_of_the_closed_tasks_shows_the_folded_column_open_without_the_button(
    page: Page, server: str, data: Path, now: datetime
) -> None:
    """With the closed column alone, it is open and has no button; back to the default filter, it is folded again."""
    add(data, now, "todo", "todo")
    close_task(data, 2, "done", None, now)
    open_board(page, server)
    fold_button(page).click()

    page.goto(f"{server}#kanban?status=closed")
    expect(card(page, "closed", 2)).to_be_visible()
    expect(page.locator("#board .column-fold")).to_have_count(0)
    page.goto(f"{server}#kanban?status=todo")
    expect(column(page, "closed")).to_be_hidden()

    page.goto(f"{server}#kanban")
    expect(fold_button(page)).to_have_attribute("aria-expanded", "false")
    expect(card(page, "closed", 2)).to_be_hidden()
