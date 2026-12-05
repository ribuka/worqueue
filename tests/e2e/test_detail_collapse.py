"""E2E tests of folding the detail panel away (畳む) and showing it again (詳細パネルを開く, at the filter bar's right).

Folding hides the panel and keeps what it shows and all typed; #detail-expand shows it again as it was. Opening a task
or a draft shows the panel again (after asking, as before); a reading after a write from outside the panel, or the
view changing, does not. Drags are Playwright's synthetic mouse operations (``drag_to``).
"""

from datetime import datetime
from pathlib import Path

import pytest
from playwright.sync_api import Locator, Page, expect

from worqueue.store.ops import NewTask, add_task, close_task

pytestmark = pytest.mark.e2e

# The tolerance of a measured position, in CSS pixels.
TOLERANCE = 1
# How far right the list and the graph reach once the panel is folded, at least (the panel takes 446px and its gap).
ROOM = 400
# The hashes of the views with the panel.
VIEWS = {"list": "", "board": "#kanban", "graph": "#graph"}


def add(data: Path, now: datetime, title: str, body: str = "") -> None:
    """Create a task."""
    add_task(data, NewTask(title=title, kind="implement", body=body), now)


def box(locator: Locator) -> dict[str, float]:
    """Return the box of an element in the viewport (``getBoundingClientRect``)."""
    return locator.evaluate(
        "e => { const r = e.getBoundingClientRect(); return {top: r.top, bottom: r.bottom, left: r.left, right: r.right}; }"
    )


def middle(locator: Locator) -> float:
    """Return the vertical middle of an element in the viewport."""
    shape = box(locator)
    return (shape["top"] + shape["bottom"]) / 2


def item(page: Page, view: str, task_id: int) -> Locator:
    """Return what opens a task in a view: its row in the list, its card on the board, or its button in the graph.

    In the graph, it is the button in the line of the tasks without dependencies: the tasks here have none, so the
    graph draws no node.
    """
    if view == "list":
        return page.locator(f'#queue li[data-id="{task_id}"] .issue-title')
    if view == "board":
        return page.locator(f'#board .card[data-id="{task_id}"]')
    return page.locator(f'#graph .graph-isolated-task[data-id="{task_id}"]')


def open_view(page: Page, server: str, view: str) -> None:
    """Open the page on a view and wait for it to be read."""
    page.goto(f"{server}{VIEWS[view]}")
    page.wait_for_load_state("networkidle")


def open_task(page: Page, view: str, task_id: int, title: str) -> None:
    """Open a task in the panel from a view."""
    item(page, view, task_id).click()
    expect(page.locator("#detail-title")).to_have_text(f"{title} #{task_id}")


def fold(page: Page) -> None:
    """Fold the panel away and wait for it to be hidden."""
    page.click("#detail-collapse")
    expect(page.locator("#detail")).to_be_hidden()


def unfold(page: Page) -> None:
    """Show the folded panel again."""
    page.click("#detail-expand")
    expect(page.locator("#detail")).to_be_visible()


@pytest.mark.parametrize("view", ["list", "board", "graph"])
def test_folding_hides_the_panel_and_expanding_shows_it_again(
    page: Page, server: str, data: Path, now: datetime, view: str
) -> None:
    """畳む hides the panel and moves the focus to 詳細パネルを開く, which shows the same task again and focuses 畳む."""
    add(data, now, "畳むタスク")
    open_view(page, server, view)
    expand = page.locator("#detail-expand")
    open_task(page, view, 1, "畳むタスク")
    expect(page.locator("#detail-collapse")).to_have_attribute("aria-label", "詳細パネルを畳む")
    expect(expand).to_be_disabled()

    fold(page)
    expect(expand).to_be_enabled()
    expect(expand).to_be_focused()

    unfold(page)
    expect(page.locator("#detail-title")).to_have_text("畳むタスク #1")
    expect(expand).to_be_disabled()
    expect(page.locator("#detail-collapse")).to_be_focused()


@pytest.mark.parametrize(("view", "shown"), [("list", "#queue li"), ("graph", "#graph")])
def test_the_list_and_the_graph_take_the_room_of_the_folded_panel(
    page: Page, server: str, data: Path, now: datetime, view: str, shown: str
) -> None:
    """While the panel is folded, the list and the graph leave no room for it: they reach further right."""
    add(data, now, "幅のタスク")
    open_view(page, server, view)
    open_task(page, view, 1, "幅のタスク")
    before = box(page.locator(shown).first)["right"]

    fold(page)

    assert box(page.locator(shown).first)["right"] >= before + ROOM


def test_a_card_under_the_folded_panel_opens(page: Page, server: str, data: Path, now: datetime) -> None:
    """On the board, a card of the closed column, under the panel, can be clicked once the panel is folded."""
    add(data, now, "開くタスク")
    add(data, now, "完了したタスク")
    close_task(data, 2, "done", None, now)
    open_view(page, server, "board")
    closed = page.locator('#board .column[data-status="closed"] .card[data-id="2"]')
    open_task(page, "board", 1, "開くタスク")
    assert box(closed)["right"] > box(page.locator("#detail"))["left"]

    fold(page)
    closed.click()

    expect(page.locator("#detail")).to_be_visible()
    expect(page.locator("#detail-title")).to_have_text("完了したタスク #2")
    expect(page.locator("#detail-expand")).to_be_disabled()


def test_folding_keeps_the_edit_form_as_typed(page: Page, server: str, data: Path, now: datetime) -> None:
    """A title changed in the edit form stays after folding and showing again, with no dialog; popups are closed."""
    add(data, now, "編集するタスク")
    open_view(page, server, "list")
    open_task(page, "list", 1, "編集するタスク")
    page.click("#detail-edit")
    page.fill("#edit-title", "変えたタイトル")
    page.click("#edit-labels")
    expect(page.locator("#edit-labels-menu")).to_have_attribute("open", "")

    fold(page)
    unfold(page)

    expect(page.locator("#confirm-dialog")).to_be_hidden()
    expect(page.locator("#edit-labels-menu")).not_to_have_attribute("open", "")
    expect(page.locator("#edit-form")).to_be_visible()
    expect(page.locator("#detail-view")).to_be_hidden()
    expect(page.locator("#edit-title")).to_have_value("変えたタイトル")


def test_folding_keeps_the_history_unfolded(page: Page, server: str, data: Path, now: datetime) -> None:
    """The history unfolded stays unfolded after folding the panel and showing it again (it is not a popup)."""
    add(data, now, "履歴を開くタスク")
    open_view(page, server, "list")
    open_task(page, "list", 1, "履歴を開くタスク")
    page.click("#history-section > summary")
    expect(page.locator("#history li")).to_be_visible()

    fold(page)
    unfold(page)

    expect(page.locator("#history-section")).to_have_js_property("open", True)
    expect(page.locator("#history li")).to_contain_text("作成")
    expect(page.locator("#history li")).to_be_visible()


def test_folding_keeps_a_draft_as_typed(page: Page, server: str) -> None:
    """A draft of 追加 stays as typed after folding and showing again, with no dialog."""
    page.goto(server)
    page.click("#add-button")
    page.fill("#edit-title", "下書きのタイトル")

    fold(page)
    unfold(page)

    expect(page.locator("#confirm-dialog")).to_be_hidden()
    expect(page.locator("#edit-title")).to_have_value("下書きのタイトル")
    expect(page.locator("#edit-save")).to_have_text("作成")


def test_showing_again_puts_back_where_the_panel_was_scrolled(
    page: Page, server: str, data: Path, now: datetime
) -> None:
    """The panel shown again is scrolled where it was when folded."""
    add(data, now, "長い本文", body="\n\n".join(f"段落 {n}" for n in range(1, 101)))
    open_view(page, server, "list")
    open_task(page, "list", 1, "長い本文")
    panel = page.locator("#detail")
    panel.evaluate("e => { e.scrollTop = e.scrollHeight / 2; }")
    scrolled = panel.evaluate("e => e.scrollTop")
    assert scrolled > 0

    fold(page)
    unfold(page)

    assert abs(panel.evaluate("e => e.scrollTop") - scrolled) < TOLERANCE


def test_opening_another_task_shows_the_folded_panel(page: Page, server: str, data: Path, now: datetime) -> None:
    """Clicking another task while folded shows the panel with it."""
    add(data, now, "一つ目")
    add(data, now, "二つ目")
    open_view(page, server, "list")
    open_task(page, "list", 1, "一つ目")
    fold(page)

    item(page, "list", 2).click()

    expect(page.locator("#detail")).to_be_visible()
    expect(page.locator("#detail-title")).to_have_text("二つ目 #2")
    expect(page.locator("#detail-expand")).to_be_disabled()


def test_going_back_to_editing_leaves_the_panel_folded(page: Page, server: str, data: Path, now: datetime) -> None:
    """With unsaved changes, opening another task while folded asks first; 編集に戻る keeps the panel folded as typed."""
    add(data, now, "一つ目")
    add(data, now, "二つ目")
    open_view(page, server, "list")
    open_task(page, "list", 1, "一つ目")
    page.click("#detail-edit")
    page.fill("#edit-title", "変えたタイトル")
    fold(page)

    item(page, "list", 2).click()
    expect(page.locator("#confirm-dialog")).to_be_visible()
    page.click("#confirm-back")

    expect(page.locator("#confirm-dialog")).to_be_hidden()
    expect(page.locator("#detail")).to_be_hidden()
    expect(page.locator("#detail-expand")).to_be_enabled()
    unfold(page)
    expect(page.locator("#detail-title")).to_have_text("一つ目 #1")
    expect(page.locator("#edit-title")).to_have_value("変えたタイトル")


def test_a_write_outside_the_panel_keeps_it_folded(page: Page, server: str, data: Path, now: datetime) -> None:
    """Moving another card on the board reads the panel again but leaves it folded."""
    add(data, now, "開いたタスク")
    add(data, now, "動かすタスク")
    open_view(page, server, "board")
    open_task(page, "board", 1, "開いたタスク")
    fold(page)

    page.locator('#board .column[data-status="todo"] .card[data-id="2"]').drag_to(
        page.locator('#board .column[data-status="doing"]')
    )

    expect(page.locator('#board .column[data-status="doing"] .card[data-id="2"]')).to_be_visible()
    page.wait_for_load_state("networkidle")
    expect(page.locator("#detail")).to_be_hidden()
    expect(page.locator("#detail-expand")).to_be_enabled()


def test_changing_the_view_closes_the_folded_panel(page: Page, server: str, data: Path, now: datetime) -> None:
    """Another view closes the folded panel (詳細パネルを開く is disabled again); going back does not open it."""
    add(data, now, "見方のタスク")
    open_view(page, server, "list")
    open_task(page, "list", 1, "見方のタスク")
    fold(page)

    page.click("#view-board")
    expect(page.locator("#board")).to_be_visible()
    expect(page.locator("#detail")).to_be_hidden()
    expect(page.locator("#detail-expand")).to_be_disabled()

    page.click("#view-list")
    expect(page.locator("#list")).to_be_visible()
    page.wait_for_load_state("networkidle")
    expect(page.locator("#detail")).to_be_hidden()
    expect(page.locator("#detail-expand")).to_be_disabled()


def test_the_expand_button_is_at_the_filter_bars_right_in_every_view(
    page: Page, server: str, data: Path, now: datetime
) -> None:
    """詳細パネルを開く follows 条件をクリア in every view, at the same place in the graph, where the filter bar is hidden.

    It is always there and disabled until the panel is folded; the settings hide the row.
    """
    add(data, now, "場所のタスク")
    expand = page.locator("#detail-expand")
    places = {}
    for view in VIEWS:
        open_view(page, server, view)
        expect(page.locator("#toolbar > #filters + #detail-expand")).to_have_count(1)
        expect(expand).to_be_visible()
        expect(expand).to_be_disabled()
        if view == "graph":
            expect(page.locator("#filters")).to_be_hidden()
        else:
            clear = page.locator("#filter-clear")
            assert box(expand)["left"] > box(clear)["right"]
            assert abs(middle(expand) - middle(clear)) < TOLERANCE
        places[view] = box(expand)
    for view in ("board", "graph"):
        assert abs(places[view]["right"] - places["list"]["right"]) < TOLERANCE
        assert abs(places[view]["top"] - places["list"]["top"]) < TOLERANCE

    open_view(page, server, "list")
    open_task(page, "list", 1, "場所のタスク")
    expect(expand).to_be_disabled()
    fold(page)
    expect(expand).to_be_enabled()

    page.click("#settings-button")
    expect(page.locator("#settings")).to_be_visible()
    expect(page.locator("#toolbar")).to_be_hidden()
