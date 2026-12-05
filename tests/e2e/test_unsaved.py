"""E2E tests of what the detail panel has typed and not saved: the color of 保存, and the dialog before discarding it.

Drags are Playwright's synthetic mouse operations (``drag_to``); they do not go through the OS's drag and drop.
"""

from collections.abc import Callable
from datetime import datetime
from pathlib import Path

import pytest
from playwright.sync_api import Dialog, Locator, Page, Route, expect

from worqueue.store.ops import NewTask, add_task
from worqueue.store.task import read_task

pytestmark = pytest.mark.e2e


@pytest.fixture
def tasks(data: Path, now: datetime) -> None:
    """Create tasks 1 to 3; task 3 has the label バグ, which the label picker then knows."""
    add_task(data, NewTask(title="一つ目", kind="implement"), now)
    add_task(data, NewTask(title="二つ目", kind="implement"), now)
    add_task(data, NewTask(title="三つ目", kind="implement", labels=("バグ",)), now)


def row(page: Page, task_id: int) -> Locator:
    """Return the locator of a task's row in the list."""
    return page.locator(f'#queue li[data-id="{task_id}"]')


def open_editing(page: Page, server: str, task_id: int) -> None:
    """Open the page and the task's row in the detail panel, in the edit mode."""
    page.goto(server)
    row(page, task_id).locator(".issue-title").click()
    expect(page.locator("#detail-title")).to_contain_text(f" #{task_id}")
    page.click("#detail-edit")


def type_into(page: Page, selector: str, text: str) -> None:
    """Type ``text`` at the end of an input, by the keyboard (which the browser counts as the user's)."""
    page.locator(selector).press("End")
    page.keyboard.type(text)


def test_save_is_dirty_and_enabled_only_while_the_form_has_changes(page: Page, server: str, tasks: None) -> None:
    """保存 is disabled until a field changes, again when it is put back, and the reason alone is no change."""
    save = page.locator("#edit-save")
    open_editing(page, server, 1)
    expect(save).to_be_disabled()

    type_into(page, "#edit-title", "x")
    expect(save).to_be_enabled()
    expect(save).to_contain_class("dirty")

    page.locator("#edit-title").press("Backspace")
    expect(save).to_be_disabled()
    expect(save).not_to_contain_class("dirty")

    page.fill("#edit-reason", "理由だけ")
    expect(save).to_be_disabled()

    page.click("#edit-labels")
    page.locator("#edit-labels-menu .picker-item", has_text="バグ").locator("input").check()
    expect(save).to_be_enabled()
    expect(save).to_contain_class("dirty")


def test_opening_another_task_asks_before_discarding(page: Page, server: str, data: Path, tasks: None) -> None:
    """編集に戻る keeps the form as typed; 破棄して移る opens the other task and writes nothing; no change, no dialog."""
    before = (data / "tasks" / "1.md").read_bytes()
    dialog = page.locator("#confirm-dialog")
    open_editing(page, server, 1)
    page.fill("#edit-title", "変えたタイトル")

    row(page, 2).locator(".issue-title").click()
    expect(dialog).to_be_visible()
    expect(page.locator("#confirm-message")).to_have_text("タイトル")
    expect(page.locator("#confirm-proceed")).to_have_text("破棄して移る")
    expect(page.locator("#confirm-back")).to_be_focused()
    page.click("#confirm-back")

    expect(dialog).to_be_hidden()
    expect(page.locator("#detail-title")).to_have_text("一つ目 #1")
    expect(page.locator("#edit-form")).to_be_visible()
    expect(page.locator("#edit-title")).to_have_value("変えたタイトル")

    row(page, 2).locator(".issue-title").click()
    page.click("#confirm-proceed")
    expect(page.locator("#detail-title")).to_have_text("二つ目 #2")
    assert (data / "tasks" / "1.md").read_bytes() == before

    row(page, 1).locator(".issue-title").click()
    expect(page.locator("#detail-title")).to_have_text("一つ目 #1")
    expect(dialog).to_be_hidden()


def test_close_cancel_and_the_panels_writes_ask_first(
    page: Page,
    server: str,
    data: Path,
    tasks: None,
    expect_body: Callable[[str], None],
    fill_body: Callable[[str], None],
) -> None:
    """閉じる, キャンセル, and 追記 ask while something else is unsaved; Esc and a click outside go back to editing."""
    before = (data / "tasks" / "1.md").read_bytes()
    dialog = page.locator("#confirm-dialog")
    open_editing(page, server, 1)
    fill_body("書きかけの本文")

    page.click("#detail-close")
    expect(page.locator("#confirm-message")).to_have_text("本文")
    page.keyboard.press("Escape")
    expect(dialog).to_be_hidden()
    expect(page.locator("#detail")).to_be_visible()
    page.click("#detail-close")
    page.mouse.click(5, 5)
    expect(dialog).to_be_hidden()
    expect_body("書きかけの本文")

    page.click("#edit-cancel")
    expect(page.locator("#confirm-proceed")).to_have_text("破棄する")
    page.click("#confirm-proceed")
    expect(page.locator("#detail-view")).to_be_visible()

    page.click("#detail-edit")
    page.fill("#edit-title", "変えたタイトル")
    page.click("#history-section > summary")
    page.fill("#log-content", "メモ")
    page.click("#log-submit")
    expect(page.locator("#confirm-message")).to_have_text("タイトル")
    page.click("#confirm-back")
    page.wait_for_load_state("networkidle")
    assert (data / "tasks" / "1.md").read_bytes() == before

    page.click("#edit-cancel")
    page.click("#confirm-proceed")
    expect(page.locator("#log-content")).to_have_value("メモ")
    page.click("#detail-close")
    expect(page.locator("#confirm-message")).to_have_text("履歴の追記")


def test_save_asks_before_discarding_an_entry_of_the_history(page: Page, server: str, data: Path, tasks: None) -> None:
    """保存 reads the panel again after it, so an entry typed for the history is named first."""
    open_editing(page, server, 1)
    page.fill("#edit-title", "変えたタイトル")
    page.click("#history-section > summary")
    page.fill("#log-content", "メモ")

    page.click("#edit-save")
    expect(page.locator("#confirm-message")).to_have_text("履歴の追記")
    page.click("#confirm-proceed")

    expect(page.locator("#detail-title")).to_have_text("変えたタイトル #1")
    expect(page.locator("#log-content")).to_have_value("")
    assert "メモ" not in read_task(data, 1).markdown


def test_the_discard_button_is_white_on_red(page: Page, server: str, tasks: None) -> None:
    """破棄 is read in white on the color of --danger."""
    open_editing(page, server, 1)
    page.fill("#edit-title", "変えたタイトル")
    page.click("#detail-close")
    discard = page.locator("#confirm-proceed")
    expect(discard).to_be_visible()

    danger = page.evaluate(
        """() => {
          const probe = document.createElement("div");
          probe.style.backgroundColor = "var(--danger)";
          document.body.append(probe);
          const color = getComputedStyle(probe).backgroundColor;
          probe.remove();
          return color;
        }"""
    )
    assert danger == "rgb(207, 34, 46)"
    expect(discard).to_have_css("background-color", danger)
    expect(discard).to_have_css("color", "rgb(255, 255, 255)")


def unload_dialogs(page: Page) -> list[str]:
    """Record the types of the page's dialogs, dismissing each; return the list they are added to."""
    types: list[str] = []

    def dismiss(dialog: Dialog) -> None:
        types.append(dialog.type)
        dialog.dismiss()

    page.on("dialog", dismiss)
    return types


def test_leaving_the_page_with_unsaved_changes_asks_the_browser(page: Page, server: str, tasks: None) -> None:
    """Closing the page with a changed title raises beforeunload."""
    types = unload_dialogs(page)
    open_editing(page, server, 1)
    type_into(page, "#edit-title", "x")

    page.close(run_before_unload=True)
    for _ in range(100):
        if types:
            break
        page.wait_for_timeout(50)

    assert types == ["beforeunload"]


def test_leaving_the_page_without_changes_does_not_ask(page: Page, server: str, tasks: None) -> None:
    """Closing the page with nothing unsaved closes it without a dialog."""
    types = unload_dialogs(page)
    open_editing(page, server, 1)
    type_into(page, "#edit-title", "x")
    page.locator("#edit-title").press("Backspace")

    with page.expect_event("close"):
        page.close(run_before_unload=True)

    assert types == []


def test_a_write_outside_the_panel_keeps_what_is_typed(page: Page, server: str, data: Path, tasks: None) -> None:
    """A drag in the list leaves the unsaved form and its version as they are: 保存 then writes it."""
    open_editing(page, server, 1)
    page.fill("#edit-title", "変えたタイトル")

    row(page, 3).drag_to(row(page, 2), target_position={"x": 20, "y": 2})
    expect(page.locator("#queue li").nth(1)).to_have_attribute("data-id", "3")
    page.wait_for_load_state("networkidle")
    expect(page.locator("#edit-title")).to_have_value("変えたタイトル")

    page.click("#edit-save")
    expect(page.locator("#detail-title")).to_have_text("変えたタイトル #1")
    expect(page.locator("#error")).to_be_hidden()
    assert read_task(data, 1).title == "変えたタイトル"


def test_what_is_typed_while_the_panel_is_read_again_is_kept(page: Page, server: str, data: Path, tasks: None) -> None:
    """Typing before the read after a write from outside is answered keeps what is typed and its version."""
    open_editing(page, server, 1)
    page.click("#history-section > summary")
    held: list[Route] = []

    def hold_first(route: Route) -> None:
        if held:
            route.continue_()
        else:
            held.append(route)

    page.route("**/api/tasks/1", hold_first)

    row(page, 3).drag_to(row(page, 2), target_position={"x": 20, "y": 2})
    for _ in range(100):
        if held:
            break
        page.wait_for_timeout(50)
    assert held, "the panel was not read again"
    page.fill("#edit-title", "変えたタイトル")
    page.fill("#log-content", "メモ")
    held[0].continue_()
    page.wait_for_load_state("networkidle")

    expect(page.locator("#edit-title")).to_have_value("変えたタイトル")
    expect(page.locator("#log-content")).to_have_value("メモ")
    page.fill("#log-content", "")
    page.click("#edit-save")
    expect(page.locator("#detail-title")).to_have_text("変えたタイトル #1")
    expect(page.locator("#error")).to_be_hidden()
    assert read_task(data, 1).title == "変えたタイトル"
