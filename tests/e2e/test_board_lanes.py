"""E2E tests of the board's lanes (rows by bucket and by assignee across the status columns).

The choice of the rows kept in localStorage and its tie to the columns, the lanes and their cells, the heights and
widths of the cells, the counts of the lanes, their folding, the drags along a lane, down a column, within a cell, and
across both, and the closed tasks of each lane.

Drags are Playwright's synthetic mouse operations (``drag_to``); they do not go through the OS's drag and drop.
"""

from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from typing import Any

import pytest
from playwright.sync_api import Locator, Page, Position, expect

from worqueue.store.ops import NewTask, add_task, close_task
from worqueue.store.queue import read_queue
from worqueue.store.task import read_task

pytestmark = pytest.mark.e2e

ROWS_KEY = "worqueue.board.rows"


def add(data: Path, now: datetime, *tasks: dict[str, Any]) -> None:
    """Create one task per dict of fields given (``status``, ``bucket``, ``assignee``), in order (IDs 1, 2, ...)."""
    for number, fields in enumerate(tasks, start=1):
        add_task(data, NewTask(title=f"タスク {number}", kind="implement", **fields), now)


def keep_rows(page: Page, kind: str) -> None:
    """Make every page the test opens start with the rows of ``kind`` kept in localStorage."""
    page.add_init_script(f"localStorage.setItem('{ROWS_KEY}', '{kind}')")


def open_board(page: Page, server: str, query: str = "") -> None:
    """Open the page on the board (with the filter's query, if any) and wait for it to be drawn."""
    page.goto(f"{server}#kanban{query}")
    expect(page.locator("#board")).to_be_visible()
    page.wait_for_load_state("networkidle")


def lane(page: Page, value: str) -> Locator:
    """Return the locator of the lane of ``value``."""
    return page.locator(f'#board .lane[data-lane="{value}"]')


def lanes(page: Page) -> list[str]:
    """Return the values of the lanes shown, from the top."""
    return page.locator("#board .lane").evaluate_all("lanes => lanes.map(l => l.dataset.lane)")


def cell(page: Page, value: str, status: str) -> Locator:
    """Return the locator of the cell of the lane of ``value`` and the column of ``status`` (or ``closed``)."""
    return lane(page, value).locator(f'.cell[data-status="{status}"]')


def ids_in(page: Page, value: str, status: str) -> list[int]:
    """Return the IDs of the cards of a cell, from the top."""
    cards = cell(page, value, status).locator(".card")
    return [int(i) for i in cards.evaluate_all("cards => cards.map(c => c.dataset.id)")]


def card(page: Page, value: str, status: str, task_id: int) -> Locator:
    """Return the locator of a task's card in a cell."""
    return cell(page, value, status).locator(f'.card[data-id="{task_id}"]')


def count(page: Page, value: str) -> Locator:
    """Return the locator of the count in the heading of the lane of ``value``."""
    return lane(page, value).locator(".lane-count")


def test_the_rows_are_kept_in_local_storage_and_chosen_only_by_status_columns(
    page: Page, server: str, data: Path, now: datetime
) -> None:
    """行: バケット draws lanes and is kept; with the columns by assignee the rows cannot be chosen and none are drawn."""
    add(data, now, {"bucket": "A"})
    open_board(page, server)
    rows = page.locator("#board-rows-choice")
    expect(rows.locator('button[data-rows="none"]')).to_have_attribute("aria-pressed", "true")
    expect(page.locator("#board .lane")).to_have_count(0)

    rows.locator('button[data-rows="bucket"]').click()

    expect(lane(page, "A")).to_be_visible()
    expect(rows.locator('button[data-rows="bucket"]')).to_have_attribute("aria-pressed", "true")
    expect(page.locator('#board .column[data-status="todo"]')).to_be_hidden()
    assert page.evaluate(f"localStorage.getItem('{ROWS_KEY}')") == "bucket"
    assert page.evaluate("location.hash") == "#kanban"
    page.reload()
    expect(lane(page, "A")).to_be_visible()

    page.locator('#board-columns-choice button[data-columns="assignee"]').click()

    expect(page.locator('#board .column[data-group="me"]')).to_be_visible()
    expect(page.locator("#board .lane")).to_have_count(0)
    for button in rows.locator("button").all():
        expect(button).to_be_disabled()
    expect(rows).to_have_attribute("title", "列が状態のときだけ選べます")
    assert page.evaluate(f"localStorage.getItem('{ROWS_KEY}')") == "bucket"

    page.locator('#board-columns-choice button[data-columns="status"]').click()

    expect(lane(page, "A")).to_be_visible()
    expect(rows.locator('button[data-rows="bucket"]')).to_be_enabled()
    expect(rows).not_to_have_attribute("title", "列が状態のときだけ選べます")


def test_the_bucket_lanes_are_in_the_order_of_the_names_with_none_last(
    page: Page, server: str, data: Path, now: datetime
) -> None:
    """The lanes are A, B, None; each cell has the lane's tasks of its status in queue order, without the bucket."""
    add(
        data,
        now,
        {"bucket": "B", "status": "todo"},
        {"bucket": "A", "status": "doing"},
        {"bucket": None, "status": "waiting"},
        {"bucket": "A", "status": "todo"},
        {"bucket": "A", "status": "todo", "assignee": "佐藤"},
        {"bucket": "B", "status": "doing"},
    )
    keep_rows(page, "bucket")
    open_board(page, server)

    assert lanes(page) == ["A", "B", "None"]
    cells = {value: [ids_in(page, value, s) for s in ("todo", "doing", "waiting")] for value in ("A", "B", "None")}
    assert cells == {"A": [[4, 5], [2], []], "B": [[1], [6], []], "None": [[], [], [3]]}
    headings = page.locator("#board .lane-header h2")
    expect(headings).to_have_text(["todo 3", "doing 2", "waiting 1", "closed 0"])
    expect(lane(page, "None").locator(".lane-name")).to_have_text("None")
    expect(card(page, "A", "todo", 5).locator(".card-meta")).to_have_text("実装 · 佐藤")
    expect(card(page, "None", "waiting", 3).locator(".card-meta")).to_have_text("実装 · me")


def test_the_assignee_lanes_have_me_first(page: Page, server: str, data: Path, now: datetime) -> None:
    """The lanes are 自分, then the others in the order of sort(); the assignee is not on the cards."""
    add(data, now, {"assignee": "加藤"}, {"assignee": "me", "bucket": "A"}, {"assignee": "佐藤"})
    keep_rows(page, "assignee")
    open_board(page, server)

    assert lanes(page) == ["me", "佐藤", "加藤"]
    expect(page.locator("#board .lane-name")).to_have_text(["自分", "佐藤", "加藤"])
    expect(card(page, "me", "todo", 2).locator(".card-meta")).to_have_text("実装 · A")


def test_an_empty_queue_shows_that_it_is_empty_under_the_headings(page: Page, server: str) -> None:
    """Without a value to show, the lanes say the queue is empty under the row of the columns' headings."""
    keep_rows(page, "bucket")
    open_board(page, server)

    expect(page.locator("#board .lanes .board-empty")).to_have_text("キューは空です")
    expect(page.locator("#board .lane")).to_have_count(0)
    expect(page.locator("#board .lane-header h2")).to_have_count(4)


def box(locator: Locator) -> dict[str, float]:
    """Return the ``getBoundingClientRect()`` of an element as a dict."""
    rect = "e => { const r = e.getBoundingClientRect(); return {left: r.left, top: r.top, width: r.width, height: r.height}; }"
    return locator.evaluate(rect)


def test_the_cells_of_a_lane_are_as_high_as_the_fullest_and_as_wide_as_their_heading(
    page: Page, server: str, data: Path, now: datetime
) -> None:
    """With 3 cards in todo and 1 in doing, every cell of the lane has the same top and height, which holds the 3."""
    add(data, now, *({"bucket": "A"} for _ in range(3)), {"bucket": "A", "status": "doing"})
    keep_rows(page, "bucket")
    open_board(page, server)

    cells = [box(cell(page, "A", status)) for status in ("todo", "doing", "waiting", "closed")]
    assert {(c["top"], c["height"]) for c in cells} == {(cells[0]["top"], cells[0]["height"])}
    cards = [box(c) for c in cell(page, "A", "todo").locator(".card").all()]
    assert cells[0]["height"] >= sum(c["height"] for c in cards)
    for status, own in zip(("todo", "doing", "waiting", "closed"), cells, strict=True):
        heading = box(page.locator(f'#board .lane-header h2[data-status="{status}"]'))
        assert (heading["left"], heading["width"]) == (own["left"], own["width"])


@pytest.fixture
def counted(data: Path, now: datetime, page: Page) -> None:
    """Create open tasks in A (todo, doing, doing, waiting) and B (todo), and closed ones in A (2) and B (1)."""
    add(
        data,
        now,
        {"bucket": "A"},
        {"bucket": "A", "status": "doing"},
        {"bucket": "A", "status": "doing"},
        {"bucket": "A", "status": "waiting"},
        {"bucket": "B"},
        {"bucket": "A"},
        {"bucket": "A"},
        {"bucket": "B"},
    )
    for task_id in (6, 7, 8):
        close_task(data, task_id, "done", None, now)
    keep_rows(page, "bucket")


@pytest.mark.usefixtures("counted")
@pytest.mark.parametrize(
    ("query", "statuses", "texts"),
    [
        ("", ["todo", "doing", "waiting", "closed"], ["4 件 · closed 2 件", "1 件 · closed 1 件"]),
        ("?status=doing", ["doing"], ["2 件", "0 件"]),
        ("?status=closed", ["closed"], ["0 件 · closed 2 件", "0 件 · closed 1 件"]),
    ],
    ids=["open", "doing", "closed"],
)
def test_a_lane_counts_its_open_tasks_and_its_closed_ones_when_shown(
    page: Page, server: str, query: str, statuses: list[str], texts: list[str]
) -> None:
    """The count is `<n> 件` of the cells shown, then ` · closed <m> 件` when the closed column is shown."""
    open_board(page, server, query)

    assert lanes(page) == ["A", "B"]
    expect(page.locator("#board .lane-count")).to_have_text(texts)
    headings = page.locator("#board .lane-header h2").evaluate_all("hs => hs.map(h => h.dataset.status)")
    assert headings == statuses
    for value in ("A", "B"):
        expect(lane(page, value).locator(".cell")).to_have_count(len(statuses))


def test_a_folded_lane_stays_folded_after_a_write_and_opens_on_a_reload(
    page: Page, server: str, data: Path, now: datetime
) -> None:
    """A lane folded by its heading keeps its cells hidden after a drop in another lane, and is open after a reload."""
    add(data, now, {"bucket": "A"}, {"bucket": "B"})
    keep_rows(page, "bucket")
    open_board(page, server)

    lane(page, "A").locator(".lane-head").click()
    expect(lane(page, "A")).not_to_have_attribute("open", "")
    expect(cell(page, "A", "todo")).to_be_hidden()
    card(page, "B", "todo", 2).drag_to(cell(page, "B", "doing"))

    expect(card(page, "B", "doing", 2)).to_be_visible()
    assert read_task(data, 2).status == "doing"
    expect(lane(page, "A")).not_to_have_attribute("open", "")
    expect(cell(page, "A", "todo")).to_be_hidden()

    page.reload()
    expect(lane(page, "A")).to_have_attribute("open", "")
    expect(card(page, "A", "todo", 1)).to_be_visible()


def test_a_drop_along_a_lane_changes_only_the_status(page: Page, server: str, data: Path, now: datetime) -> None:
    """In a lane, todo → doing changes the status, todo → closed completes, and closed → waiting reopens at the end."""
    add(data, now, {"bucket": "A"}, {"bucket": "A"}, {"bucket": "B"})
    keep_rows(page, "bucket")
    open_board(page, server)

    card(page, "A", "todo", 1).drag_to(cell(page, "A", "doing"))
    expect(card(page, "A", "doing", 1)).to_be_visible()
    assert (read_task(data, 1).status, read_task(data, 1).bucket) == ("doing", "A")
    assert read_queue(data) == [1, 2, 3]

    card(page, "A", "todo", 2).drag_to(cell(page, "A", "closed"))
    expect(card(page, "A", "closed", 2)).to_be_visible()
    assert read_task(data, 2).status == "done"
    assert read_queue(data) == [1, 3]

    card(page, "A", "closed", 2).drag_to(cell(page, "A", "waiting"))
    expect(card(page, "A", "waiting", 2)).to_be_visible()
    assert (read_task(data, 2).status, read_task(data, 2).bucket) == ("waiting", "A")
    assert read_queue(data) == [1, 3, 2]
    expect(page.locator("#error")).to_be_hidden()


def test_a_drop_down_a_column_changes_only_the_bucket(page: Page, server: str, data: Path, now: datetime) -> None:
    """Down the doing column from A to None the bucket is taken off; a closed task moves to B's closed cell, still done."""
    add(data, now, {"bucket": "A", "status": "doing"}, {"bucket": None}, {"bucket": "B"}, {"bucket": "A"}, {"bucket": "A"})
    close_task(data, 4, "done", None, now)
    keep_rows(page, "bucket")
    open_board(page, server)

    card(page, "A", "doing", 1).drag_to(cell(page, "None", "doing"))
    expect(card(page, "None", "doing", 1)).to_be_visible()
    assert (read_task(data, 1).bucket, read_task(data, 1).status) == (None, "doing")
    assert read_queue(data) == [1, 2, 3, 5]

    card(page, "A", "closed", 4).drag_to(cell(page, "B", "closed"))
    expect(card(page, "B", "closed", 4)).to_be_visible()
    assert (read_task(data, 4).bucket, read_task(data, 4).status) == ("B", "done")
    expect(cell(page, "A", "closed").locator(".card")).to_have_count(0)
    expect(page.locator("#error")).to_be_hidden()


def test_a_drop_down_a_column_of_the_assignee_lanes_changes_only_the_assignee(
    page: Page, server: str, data: Path, now: datetime
) -> None:
    """From 自分 to 佐藤 in the waiting column, the assignee changes without asking; the status and the queue stay."""
    add(data, now, {"assignee": "me", "status": "waiting"}, {"assignee": "佐藤"})
    keep_rows(page, "assignee")
    open_board(page, server)

    card(page, "me", "waiting", 1).drag_to(cell(page, "佐藤", "waiting"))

    expect(card(page, "佐藤", "waiting", 1)).to_be_visible()
    assert (read_task(data, 1).assignee, read_task(data, 1).status) == ("佐藤", "waiting")
    assert read_queue(data) == [1, 2]


def test_a_drop_within_a_cell_moves_the_task_in_the_queue(
    page: Page, server: str, data: Path, now: datetime, lower_half: Callable[[Locator], Position]
) -> None:
    """Within a cell, a card goes before the card it is dropped on, or after the cell's last one (before 2 of B)."""
    add(data, now, {"bucket": "A"}, {"bucket": "B"}, {"bucket": "A"}, {"bucket": "A", "status": "doing"})
    keep_rows(page, "bucket")
    open_board(page, server)

    card(page, "A", "todo", 3).drag_to(card(page, "A", "todo", 1), target_position={"x": 10, "y": 3})
    expect(cell(page, "A", "todo").locator(".card").first).to_have_attribute("data-id", "3")
    assert read_queue(data) == [3, 1, 2, 4]

    target = card(page, "A", "todo", 1)
    card(page, "A", "todo", 3).drag_to(target, target_position=lower_half(target))
    expect(cell(page, "A", "todo").locator(".card").first).to_have_attribute("data-id", "1")
    assert read_queue(data) == [1, 3, 2, 4]
    assert (read_task(data, 3).status, read_task(data, 3).bucket) == ("todo", "A")


def test_a_diagonal_drop_writes_nothing(page: Page, server: str, data: Path, now: datetime) -> None:
    """From A's todo to B's doing nothing is sent: the task's file and queue.md stay, and the cell shows no mark."""
    add(data, now, {"bucket": "A"}, {"bucket": "B", "status": "doing"})
    keep_rows(page, "bucket")
    open_board(page, server)
    task = (data / "tasks" / "1.md").read_bytes()
    queue = (data / "queue.md").read_bytes()
    writes: list[str] = []
    page.on("request", lambda request: writes.append(request.url) if request.method != "GET" else None)

    card(page, "A", "todo", 1).drag_to(cell(page, "B", "doing"))
    page.wait_for_load_state("networkidle")

    assert writes == []
    expect(cell(page, "B", "doing")).not_to_have_class("cell drop-target")
    expect(card(page, "A", "todo", 1)).to_be_visible()
    assert (data / "tasks" / "1.md").read_bytes() == task
    assert (data / "queue.md").read_bytes() == queue


def test_the_closed_cell_of_each_lane_shows_its_20_newest(page: Page, server: str, data: Path, now: datetime) -> None:
    """With 22 closed tasks in A and 1 in B, A's closed cell shows 20 and ほか 2 件, B's shows its 1."""
    add(data, now, {"bucket": "B"}, {"bucket": "B"}, *({"bucket": "A"} for _ in range(23)))
    close_task(data, 2, "done", None, now)
    for task_id in range(4, 26):
        close_task(data, task_id, "done", None, now)
    keep_rows(page, "bucket")
    open_board(page, server)

    expect(cell(page, "A", "closed").locator(".card")).to_have_count(20)
    expect(cell(page, "A", "closed").locator(".card").first).to_have_attribute("data-id", "25")
    expect(cell(page, "A", "closed").locator(".more")).to_have_text("ほか 2 件")
    expect(cell(page, "B", "closed").locator(".card")).to_have_count(1)
    expect(cell(page, "B", "closed").locator(".more")).to_be_hidden()
    expect(count(page, "A")).to_have_text("1 件 · closed 22 件")
    expect(page.locator('#board .lane-header h2[data-status="closed"] .column-count')).to_have_text("23")


def test_folding_the_closed_column_makes_its_heading_and_cells_strips_that_take_a_drop(
    page: Page, server: str, data: Path, now: datetime
) -> None:
    """The closed heading's button folds it and every lane's closed cell into strips of 36px, which take a drop.

    A drop on a lane's strip completes the task, and the lanes' counts keep their closed tasks.
    """
    add(data, now, {"bucket": "A"}, {"bucket": "A"}, {"bucket": "B"}, {"bucket": "B"}, {"bucket": "A"})
    for task_id in (2, 4):
        close_task(data, task_id, "done", None, now)
    keep_rows(page, "bucket")
    open_board(page, server)
    heading = page.locator('#board .lane-header > h2[data-status="closed"]')
    button = heading.locator(".column-fold")
    expect(button).to_have_attribute("aria-expanded", "true")
    wide = box(cell(page, "A", "todo"))["width"]

    button.click()

    expect(button).to_have_attribute("aria-expanded", "false")
    expect(button).to_have_attribute("aria-label", "closed の列を開く")
    assert box(heading)["width"] == 36
    for value in ("A", "B"):
        assert box(cell(page, value, "closed"))["width"] == 36
        expect(cell(page, value, "closed").locator(".card")).to_be_hidden()
    assert box(cell(page, "A", "todo"))["width"] > wide
    expect(page.locator("#board .lane-count")).to_have_text(["2 件 · closed 1 件", "1 件 · closed 1 件"])

    card(page, "A", "todo", 1).drag_to(cell(page, "A", "closed"))

    expect(count(page, "A")).to_have_text("1 件 · closed 2 件")
    assert read_task(data, 1).status == "done"
    expect(button).to_have_attribute("aria-expanded", "false")
