"""E2E tests of the detail panel when the view changes: it closes, after asking when something typed is unsaved."""

from datetime import datetime
from pathlib import Path

import pytest
from playwright.sync_api import Locator, Page, Route, expect

from worqueue.store.ops import NewTask, add_task

pytestmark = pytest.mark.e2e

# Counts the calls of showModal (in window.shownModals), to tell that no dialog was shown at all.
COUNT_MODALS = """
window.shownModals = 0;
const showModal = HTMLDialogElement.prototype.showModal;
HTMLDialogElement.prototype.showModal = function () {
  window.shownModals++;
  return showModal.call(this);
};
"""


@pytest.fixture
def tasks(data: Path, now: datetime) -> None:
    """Create tasks 1 (with the label バグ) and 2."""
    add_task(data, NewTask(title="一つ目", kind="implement", labels=("バグ",)), now)
    add_task(data, NewTask(title="二つ目", kind="implement"), now)


def row(page: Page, task_id: int) -> Locator:
    """Return the locator of a task's row in the list."""
    return page.locator(f'#queue li[data-id="{task_id}"]')


def card(page: Page, task_id: int) -> Locator:
    """Return the locator of a task's card on the board."""
    return page.locator(f'#board .card[data-id="{task_id}"]')


def graph_task(page: Page, task_id: int) -> Locator:
    """Return what opens a task in the graph: its button in the line of the tasks without dependencies.

    The tasks of ``tasks`` have none, so the graph draws no node.
    """
    return page.locator(f'#graph .graph-isolated-task[data-id="{task_id}"]')


def expect_opened(page: Page, task_id: int) -> None:
    """Wait until the detail panel shows the task."""
    expect(page.locator("#detail")).to_be_visible()
    expect(page.locator("#detail-title")).to_contain_text(f" #{task_id}")


def open_row(page: Page, task_id: int) -> None:
    """Open the task's row of the list in the detail panel."""
    row(page, task_id).locator(".issue-title").click()
    expect_opened(page, task_id)


def go_to_board_and_back(page: Page, server: str) -> str:
    """Open the page, move to the board and back to the list by the buttons; return the URL of the list."""
    page.goto(server)
    page.click("#view-board")
    expect(page.locator("#board")).to_be_visible()
    page.click("#view-list")
    expect(page.locator("#list")).to_be_visible()
    return page.evaluate("location.href")


def test_the_buttons_close_the_panel_from_any_view_without_asking(page: Page, server: str, tasks: None) -> None:
    """With nothing unsaved, each view's button and ⚙ close the panel, and no dialog is shown."""
    page.add_init_script(COUNT_MODALS)
    detail = page.locator("#detail")
    page.goto(server)

    open_row(page, 1)
    page.click("#view-board")
    expect(page.locator("#board")).to_be_visible()
    expect(detail).to_be_hidden()

    card(page, 1).locator(".card-title").click()
    expect_opened(page, 1)
    page.click("#view-graph")
    expect(page.locator("#graph")).to_be_visible()
    expect(detail).to_be_hidden()

    graph_task(page, 1).click()
    expect_opened(page, 1)
    page.click("#view-list")
    expect(page.locator("#list")).to_be_visible()
    expect(detail).to_be_hidden()

    open_row(page, 1)
    page.click("#settings-button")
    expect(page.locator("#settings")).to_be_visible()
    expect(detail).to_be_hidden()
    assert page.evaluate("window.shownModals") == 0


def test_a_change_of_the_filter_keeps_the_panel_open(page: Page, server: str, tasks: None) -> None:
    """A hash that keeps the view (a filter) leaves the panel open, without asking."""
    page.goto(server)
    open_row(page, 1)

    page.evaluate("location.hash = '#?kind=implement'")

    expect(page.locator("#count")).to_have_text("2 件 / 全 2 件")
    expect(row(page, 1)).to_be_visible()
    expect(page.locator("#detail")).to_be_visible()
    expect(page.locator("#detail-title")).to_have_text("一つ目 #1")
    expect(page.locator("#confirm-dialog")).to_be_hidden()


def test_the_browsers_back_closes_the_panel(page: Page, server: str, tasks: None) -> None:
    """The browser's back to another view closes the panel."""
    page.goto(server)
    page.click("#view-board")
    card(page, 1).locator(".card-title").click()
    expect_opened(page, 1)

    page.go_back()

    expect(page.locator("#list")).to_be_visible()
    expect(page.locator("#detail")).to_be_hidden()


def test_edit_this_label_closes_the_panel(page: Page, server: str, tasks: None) -> None:
    """このラベルを編集 of the label panel moves to the settings and closes the panel."""
    page.goto(server)
    open_row(page, 1)
    page.locator("#detail-labels summary", has_text="バグ").click()

    page.locator(".label-panel-edit").click()

    expect(page.locator("#settings")).to_be_visible()
    assert page.evaluate("location.hash").startswith("#settings?edit=")
    expect(page.locator("#detail")).to_be_hidden()


def test_a_button_asks_first_and_back_to_editing_keeps_the_view(
    page: Page, server: str, data: Path, tasks: None
) -> None:
    """編集に戻る keeps the view, its URL, the history and the form; 破棄して移る closes and moves, writing nothing."""
    before = (data / "tasks" / "1.md").read_bytes()
    dialog = page.locator("#confirm-dialog")
    page.goto(server)
    open_row(page, 1)
    page.click("#detail-edit")
    page.fill("#edit-title", "変えたタイトル")
    history = page.evaluate("history.length")

    page.click("#view-board")
    expect(dialog).to_be_visible()
    expect(page.locator("#confirm-message")).to_have_text("タイトル")
    expect(page.locator("#confirm-proceed")).to_have_text("破棄して移る")
    page.click("#confirm-back")

    expect(dialog).to_be_hidden()
    expect(page.locator("#list")).to_be_visible()
    expect(page.locator("#board")).to_be_hidden()
    expect(page.locator("#view-list")).to_have_attribute("aria-pressed", "true")
    assert page.evaluate("location.hash") == ""
    assert page.evaluate("history.length") == history
    expect(page.locator("#edit-title")).to_have_value("変えたタイトル")

    page.click("#view-board")
    page.click("#confirm-proceed")

    expect(page.locator("#board")).to_be_visible()
    assert page.evaluate("location.hash") == "#kanban"
    expect(page.locator("#detail")).to_be_hidden()
    assert (data / "tasks" / "1.md").read_bytes() == before


def test_the_browsers_back_asks_first_and_back_to_editing_puts_the_url_back(
    page: Page, server: str, tasks: None
) -> None:
    """編集に戻る after the browser's back puts back the URL of the view shown, which stays with the form."""
    page.goto(server)
    page.click("#view-board")
    card(page, 1).locator(".card-title").click()
    expect_opened(page, 1)
    page.click("#detail-edit")
    page.fill("#edit-title", "変えたタイトル")

    page.go_back()
    expect(page.locator("#confirm-dialog")).to_be_visible()
    page.click("#confirm-back")

    expect(page).to_have_url(f"{server}#kanban")
    expect(page.locator("#board")).to_be_visible()
    expect(page.locator("#list")).to_be_hidden()
    expect(page.locator("#edit-title")).to_have_value("変えたタイトル")


def test_an_entry_of_the_history_and_a_draft_ask_first(page: Page, server: str, tasks: None) -> None:
    """An entry of the history typed and a draft also ask; 破棄して移る discards the draft, adding no task."""
    page.goto(server)
    open_row(page, 1)
    page.click("#history-section > summary")
    page.fill("#log-content", "メモ")

    page.click("#view-board")
    expect(page.locator("#confirm-message")).to_have_text("履歴の追記")
    page.click("#confirm-back")
    page.fill("#log-content", "")

    menu = row(page, 2).locator("details.menu")
    menu.locator('summary[aria-label="メニュー"]').click()
    menu.get_by_role("button", name="このタスクをもとに作る").click()
    expect(page.locator("#edit-form")).to_be_visible()
    page.click("#view-graph")
    expect(page.locator("#confirm-message")).to_have_text("新しいタスク")
    page.click("#confirm-proceed")

    expect(page.locator("#graph")).to_be_visible()
    expect(page.locator("#detail")).to_be_hidden()
    expect(page.locator("#count")).to_have_text("2 件")


def test_a_panel_read_answered_after_the_view_changed_does_not_open(page: Page, server: str, tasks: None) -> None:
    """The answer of an open still being read when the view changes is dropped: the panel stays closed."""
    held: list[Route] = []
    page.goto(server)
    page.route("**/api/tasks/1", lambda route: held.append(route))

    row(page, 1).locator(".issue-title").click()
    for _ in range(100):
        if held:
            break
        page.wait_for_timeout(50)
    assert held, "the panel was not read"
    page.click("#view-board")
    expect(page.locator("#board")).to_be_visible()
    held[0].continue_()
    page.wait_for_load_state("networkidle")

    expect(page.locator("#detail")).to_be_hidden()


def test_back_while_asking_for_the_view_asks_no_second_time(page: Page, server: str, tasks: None) -> None:
    """The browser's back while the view's dialog is open asks nothing more; 編集に戻る puts the URL back."""
    page.add_init_script(COUNT_MODALS)
    shown = go_to_board_and_back(page, server)
    open_row(page, 1)
    page.click("#detail-edit")
    page.fill("#edit-title", "変えたタイトル")

    page.click("#view-graph")
    expect(page.locator("#confirm-dialog")).to_be_visible()
    page.go_back()
    page.click("#confirm-back")

    expect(page.locator("#confirm-dialog")).to_be_hidden()
    expect(page).to_have_url(shown)
    expect(page.locator("#list")).to_be_visible()
    expect(page.locator("#edit-title")).to_have_value("変えたタイトル")
    assert page.evaluate("window.shownModals") == 1


def test_back_while_another_dialog_is_open_keeps_the_view_and_its_dialog(page: Page, server: str, tasks: None) -> None:
    """The browser's back while opening another task asks is refused (its URL put back); that dialog still decides."""
    page.add_init_script(COUNT_MODALS)
    shown = go_to_board_and_back(page, server)
    open_row(page, 1)
    page.click("#detail-edit")
    page.fill("#edit-title", "変えたタイトル")
    row(page, 2).locator(".issue-title").click()
    expect(page.locator("#confirm-dialog")).to_be_visible()

    page.go_back()

    expect(page).to_have_url(shown)
    expect(page.locator("#list")).to_be_visible()
    expect(page.locator("#confirm-dialog")).to_be_visible()
    page.click("#confirm-proceed")
    expect(page.locator("#detail-title")).to_have_text("二つ目 #2")
    expect(page.locator("#confirm-dialog")).to_be_hidden()
    assert page.evaluate("window.shownModals") == 1
