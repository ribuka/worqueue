"""E2E tests of folding the detail panel away by a click outside it, and of #detail-expand telling what is unsaved.

A click outside the panel folds it as 畳む does, keeping all it shows and all typed; a click that opens a task or a
draft, a click in a dialog, and a selection dragged out of the panel do not. While the panel folded holds something
unsaved, #detail-expand is pale yellow and says so in its name.
"""

from datetime import datetime
from pathlib import Path

import pytest
from playwright.sync_api import Page, Route, expect

from worqueue.store.ops import NewTask, add_task

pytestmark = pytest.mark.e2e

# The names of #detail-expand.
EXPAND = "詳細パネルを開く"
EXPAND_UNSAVED = "詳細パネルを開く（未保存の変更があります）"


@pytest.fixture
def tasks(data: Path, now: datetime) -> None:
    """Create 1 and 2, with a body each."""
    add_task(data, NewTask(title="一つ目", kind="implement", body="一つ目の本文"), now)
    add_task(data, NewTask(title="二つ目", kind="implement", body="二つ目の本文"), now)


def open_task(page: Page, server: str, task_id: int, view: str = "") -> None:
    """Open the page on a view and a task's row (or card) in the panel."""
    page.goto(f"{server}{view}")
    page.wait_for_load_state("networkidle")
    row = f'#board .card[data-id="{task_id}"]' if view == "#kanban" else f'#queue li[data-id="{task_id}"] .issue-title'
    page.locator(row).click()
    expect(page.locator("#detail")).to_be_visible()


def expect_folded(page: Page, *, unsaved: bool) -> None:
    """Wait until the panel is folded, with #detail-expand marked when something unsaved is in it."""
    expand = page.locator("#detail-expand")
    expect(page.locator("#detail")).to_be_hidden()
    expect(expand).to_be_enabled()
    expect(expand).to_have_attribute("aria-label", EXPAND_UNSAVED if unsaved else EXPAND)
    expect(expand).to_have_attribute("title", EXPAND_UNSAVED if unsaved else EXPAND)
    if unsaved:
        expect(expand).to_have_attribute("data-unsaved", "")
    else:
        expect(expand).not_to_have_attribute("data-unsaved", "")


@pytest.mark.usefixtures("tasks")
@pytest.mark.parametrize("view", ["", "#kanban"])
def test_a_click_outside_folds_the_panel_and_keeps_the_focus_where_it_went(
    page: Page, server: str, view: str
) -> None:
    """A click on the search folds the panel without moving the focus from it; #detail-expand shows it again."""
    open_task(page, server, 1, view)

    page.click("#filter-search")

    expect_folded(page, unsaved=False)
    expect(page.locator("#filter-search")).to_be_focused()
    page.click("#detail-expand")
    expect(page.locator("#detail")).to_be_visible()
    expect(page.locator("#detail-title")).to_have_text("一つ目 #1")


@pytest.mark.usefixtures("tasks")
def test_a_click_on_another_task_opens_it_instead_of_folding(page: Page, server: str) -> None:
    """A row clicked while the panel is open shows that task; the sidebar's suggested task and 追加 too."""
    open_task(page, server, 1)

    page.locator('#queue li[data-id="2"] .issue-title').click()

    expect(page.locator("#detail-title")).to_have_text("二つ目 #2")
    page.wait_for_timeout(200)  # a fold would have run by now
    expect(page.locator("#detail")).to_be_visible()
    expect(page.locator("#detail-expand")).to_be_disabled()

    page.click("#add-button")
    expect(page.locator("#detail-title")).to_have_text("新しいタスク")
    page.wait_for_timeout(200)
    expect(page.locator("#detail")).to_be_visible()


@pytest.mark.usefixtures("tasks")
def test_unsaved_edits_fold_with_the_expand_button_marked(page: Page, server: str) -> None:
    """Edits typed fold away with the panel; #detail-expand is pale yellow until it shows them again, as typed."""
    open_task(page, server, 1)
    page.click("#detail-edit")
    page.fill("#edit-title", "直した")

    page.click("#filter-search")

    expect_folded(page, unsaved=True)
    expect(page.locator("#detail-expand")).to_have_css("background-color", "rgb(255, 243, 176)")
    page.click("#detail-expand")
    expect(page.locator("#edit-title")).to_have_value("直した")
    expect(page.locator("#detail-expand")).not_to_have_attribute("data-unsaved", "")
    expect(page.locator("#detail-expand")).to_have_attribute("aria-label", EXPAND)

    page.click("#detail-collapse")
    expect_folded(page, unsaved=True)


@pytest.mark.usefixtures("tasks")
def test_a_draft_folds_with_the_expand_button_marked(page: Page, server: str) -> None:
    """A draft is always unsaved: a click outside folds it with #detail-expand marked."""
    page.goto(server)
    page.click("#add-button")
    page.fill("#edit-title", "書きかけ")

    page.click("#filter-search")

    expect_folded(page, unsaved=True)


@pytest.mark.usefixtures("tasks")
def test_a_click_in_the_confirmation_does_not_fold(page: Page, server: str) -> None:
    """Another task opened over unsaved edits asks first; 編集に戻る leaves the panel shown as it was."""
    open_task(page, server, 1)
    page.click("#detail-edit")
    page.fill("#edit-title", "直した")

    page.locator('#queue li[data-id="2"] .issue-title').click()
    expect(page.locator("#confirm-dialog")).to_be_visible()
    page.click("#confirm-back")

    page.wait_for_timeout(200)
    expect(page.locator("#detail")).to_be_visible()
    expect(page.locator("#edit-title")).to_have_value("直した")


@pytest.mark.usefixtures("tasks")
def test_a_selection_dragged_out_of_the_panel_does_not_fold(page: Page, server: str) -> None:
    """Text selected from the body to outside the panel keeps it shown."""
    open_task(page, server, 1)
    body = page.locator("#detail-body p").bounding_box()
    assert body is not None

    page.mouse.move(body["x"] + 2, body["y"] + body["height"] / 2)
    page.mouse.down()
    page.mouse.move(20, body["y"] + body["height"] / 2, steps=5)
    page.mouse.up()

    page.wait_for_timeout(200)
    expect(page.locator("#detail")).to_be_visible()


@pytest.mark.usefixtures("tasks")
def test_a_click_inside_the_panel_keeps_it(page: Page, server: str) -> None:
    """A click on the panel's own fields (closing a popup of it) does not fold it."""
    open_task(page, server, 1)

    page.click("#detail-title")
    page.locator("#detail-body").click()

    page.wait_for_timeout(200)
    expect(page.locator("#detail")).to_be_visible()


@pytest.mark.usefixtures("tasks")
def test_a_save_answered_while_folded_takes_the_mark_away(page: Page, server: str) -> None:
    """Folded while 保存 waits for its answer, the panel is marked; once saved, the mark goes (nothing is unsaved)."""
    held: list[Route] = []

    def hold_the_save(route: Route) -> None:
        if route.request.method == "PATCH":
            held.append(route)
        else:
            route.continue_()

    page.route("**/api/tasks/1", hold_the_save)
    open_task(page, server, 1)
    page.click("#detail-edit")
    page.fill("#edit-title", "直した")
    with page.expect_request(lambda request: request.method == "PATCH"):
        page.click("#edit-save")

    page.click("#filter-search")
    expect_folded(page, unsaved=True)
    held[0].continue_()

    expect(page.locator("#detail-expand")).not_to_have_attribute("data-unsaved", "")
    expect(page.locator("#detail-expand")).to_have_attribute("aria-label", EXPAND)
    page.click("#detail-expand")
    expect(page.locator("#detail-title")).to_have_text("直した #1")
