"""E2E tests of the context menu of the body field (bodymenu.js): its items, and how it opens and closes.

The clipboard is the browser's, read and written by ``navigator.clipboard`` once the context has the permissions; it
does not go through the OS's clipboard.
"""

from collections.abc import Callable
from datetime import datetime
from pathlib import Path

import pytest
from playwright.sync_api import Page, expect

from worqueue.store.ops import NewTask, add_task

pytestmark = pytest.mark.e2e

MENU = "#body-menu"
BODY = "前後"

# The point of the screen at the position given of the body field's editor (just right of it, in its line).
POINT_AT = """async (element, at) => {
  const { EditorView } = await import("/static/vendor/codemirror.js");
  const { left, top, bottom } = EditorView.findFromDOM(element).coordsAtPos(at);
  return { x: left + 1, y: (top + bottom) / 2 };
}"""
# The selection of the body field's editor: [from, to].
SELECTION = """async (element) => {
  const { EditorView } = await import("/static/vendor/codemirror.js");
  const { from, to } = EditorView.findFromDOM(element).state.selection.main;
  return [from, to];
}"""
# Writes to the clipboard the HTML and the plain text given.
WRITE_CLIPBOARD = """async ([html, text]) => navigator.clipboard.write([new ClipboardItem({
  "text/html": new Blob([html], { type: "text/html" }),
  "text/plain": new Blob([text], { type: "text/plain" }),
})])"""
# Whether the clipboard's text becomes the one given within 5 seconds (`wait_for_function` does not wait for a Promise).
CLIPBOARD_BECOMES = """async (text) => {
  for (let i = 0; i < 100; i++) {
    if ((await navigator.clipboard.readText()) === text) return true;
    await new Promise((resolve) => setTimeout(resolve, 50));
  }
  return false;
}"""
# Makes reading the clipboard fail as when it is refused.
REFUSE_READ = """() => {
  navigator.clipboard.read = () => Promise.reject(new DOMException("Read permission denied.", "NotAllowedError"));
}"""


@pytest.fixture
def task(data: Path, now: datetime) -> None:
    """Create task 1, with the body ``前後``."""
    add_task(data, NewTask(title="メニュー", kind="implement", body=BODY), now)


# Makes reading and writing the clipboard wait until `window.settleClipboard()` is called: then the reads give
# "貼った" (as an item of plain text) and the writes succeed.
HOLD_CLIPBOARD = """() => {
  let settle;
  const settled = new Promise((resolve) => { settle = resolve; });
  window.settleClipboard = settle;
  const item = { types: ["text/plain"], getType: async () => new Blob(["貼った"], { type: "text/plain" }) };
  navigator.clipboard.read = () => settled.then(() => [item]);
  navigator.clipboard.readText = () => settled.then(() => "貼った");
  navigator.clipboard.writeText = () => settled;
}"""
# Makes the clipboard API missing, as in a browser without it.
NO_CLIPBOARD = "() => Object.defineProperty(navigator, 'clipboard', { value: undefined })"


@pytest.fixture
def clipboard(page: Page) -> None:
    """Let the page read and write the clipboard."""
    page.context.grant_permissions(["clipboard-read", "clipboard-write"])


def open_editing(page: Page, server: str) -> None:
    """Open task 1 in the detail panel, in the edit mode."""
    page.goto(server)
    page.locator('#queue li[data-id="1"] .issue-title').click()
    expect(page.locator("#detail-title")).to_contain_text(" #1")
    page.click("#detail-edit")
    expect(page.locator("#edit-body .cm-content")).to_be_visible()


def right_click(page: Page, at: int, modifiers: list | None = None) -> None:
    """Right click the body field at position ``at``."""
    point = page.locator("#edit-body .cm-editor").evaluate(POINT_AT, at)
    for key in modifiers or []:
        page.keyboard.down(key)
    page.mouse.click(point["x"], point["y"], button="right")
    for key in modifiers or []:
        page.keyboard.up(key)


def choose(page: Page, at: int, label: str) -> None:
    """Open the menu at position ``at`` and press its item ``label``."""
    right_click(page, at)
    page.locator(MENU).get_by_role("menuitem", name=label, exact=True).click()
    expect(page.locator(MENU)).to_be_hidden()


def expect_clipboard(page: Page, text: str) -> None:
    """Wait until the clipboard's text is ``text`` (an item writes it after the menu has closed)."""
    assert page.evaluate(CLIPBOARD_BECOMES, text) is True


def selection(page: Page) -> list[int]:
    """Return the selection of the body field: [from, to]."""
    return page.locator("#edit-body .cm-editor").evaluate(SELECTION)


def test_the_menu_opens_at_the_pointer_and_cut_and_copy_need_a_selection(
    page: Page, server: str, task: None, put_body_cursor: Callable[[int], None]
) -> None:
    """A right click outside the selection moves the cursor there; 切り取り and コピー are disabled without a selection."""
    open_editing(page, server)
    put_body_cursor(0)

    right_click(page, 2)

    menu = page.locator(MENU)
    expect(menu).to_be_visible()
    assert selection(page) == [2, 2]
    for label, disabled in [("切り取り", True), ("コピー", True), ("貼り付け", False), ("すべて選択", False)]:
        item = menu.get_by_role("menuitem", name=label, exact=True)
        expect(item).to_be_disabled() if disabled else expect(item).to_be_enabled()


def test_copy_and_cut_write_the_selection(
    page: Page,
    server: str,
    task: None,
    clipboard: None,
    select_body: Callable[[int, int], None],
    expect_body: Callable[[str], None],
) -> None:
    """コピー writes the selection to the clipboard; 切り取り also takes it away, in one edit."""
    open_editing(page, server)
    select_body(0, 1)

    choose(page, 0, "コピー")

    assert selection(page) == [0, 1]
    expect_clipboard(page, "前")
    select_body(1, 2)
    choose(page, 1, "切り取り")
    expect_body("前")
    expect_clipboard(page, "後")
    expect(page.locator("#edit-save")).to_be_enabled()


def test_paste_puts_the_html_as_markdown_and_plain_paste_its_text(
    page: Page,
    server: str,
    task: None,
    clipboard: None,
    put_body_cursor: Callable[[int], None],
    expect_body: Callable[[str], None],
) -> None:
    """貼り付け puts the clipboard's HTML made Markdown; プレーンテキストとして貼り付け its plain text."""
    open_editing(page, server)
    page.evaluate(WRITE_CLIPBOARD, ["<b>太字</b>と<i>斜体</i>", "太字と斜体"])
    put_body_cursor(1)

    choose(page, 1, "貼り付け")

    expect_body("前**太字**と*斜体*後")
    put_body_cursor(0)
    choose(page, 0, "プレーンテキストとして貼り付け")
    expect_body("太字と斜体前**太字**と*斜体*後")


def test_select_all_selects_the_whole_body(
    page: Page, server: str, task: None, put_body_cursor: Callable[[int], None]
) -> None:
    """すべて選択 selects all the body's text."""
    open_editing(page, server)
    put_body_cursor(1)

    choose(page, 0, "すべて選択")

    assert selection(page) == [0, len(BODY)]


def test_the_menu_closes_on_esc_and_a_click_outside(
    page: Page, server: str, task: None, put_body_cursor: Callable[[int], None]
) -> None:
    """Esc and a click outside the menu close it; a right click with Shift leaves the browser's menu."""
    open_editing(page, server)
    put_body_cursor(0)
    menu = page.locator(MENU)

    right_click(page, 0)
    expect(menu).to_be_visible()
    page.keyboard.press("Escape")
    expect(menu).to_be_hidden()

    right_click(page, 0)
    expect(menu).to_be_visible()
    page.click("#edit-title")
    expect(menu).to_be_hidden()

    right_click(page, 0, ["Shift"])
    expect(menu).to_be_hidden()


def test_a_clipboard_not_read_shows_why_and_leaves_the_body(
    page: Page, server: str, task: None, put_body_cursor: Callable[[int], None], expect_body: Callable[[str], None]
) -> None:
    """When reading the clipboard is refused, 貼り付け shows the reason and changes nothing."""
    open_editing(page, server)
    page.evaluate(REFUSE_READ)
    put_body_cursor(1)

    choose(page, 1, "貼り付け")

    expect(page.locator("#error")).to_have_text("クリップボードを読めませんでした: Read permission denied.")
    expect_body(BODY)


@pytest.mark.parametrize(("label", "start", "end"), [("貼り付け", 1, 1), ("プレーンテキストとして貼り付け", 1, 1), ("切り取り", 0, 1)])
def test_an_item_still_waiting_for_the_clipboard_leaves_the_next_task(
    page: Page,
    server: str,
    task: None,
    data: Path,
    now: datetime,
    select_body: Callable[[int, int], None],
    expect_body: Callable[[str], None],
    label: str,
    start: int,
    end: int,
) -> None:
    """An item whose clipboard is read or written once another task is opened changes nothing in that task's body."""
    add_task(data, NewTask(title="次のタスク", kind="implement", body=BODY), now)
    open_editing(page, server)
    page.evaluate(HOLD_CLIPBOARD)
    select_body(start, end)
    choose(page, start, label)

    page.locator('#queue li[data-id="2"] .issue-title').click()
    expect(page.locator("#detail-title")).to_contain_text(" #2")
    page.click("#detail-edit")
    page.evaluate("window.settleClipboard()")

    page.wait_for_timeout(200)
    expect_body(BODY)
    expect(page.locator("#edit-save")).to_be_disabled()


def test_a_missing_clipboard_api_shows_why(
    page: Page, server: str, task: None, select_body: Callable[[int, int], None]
) -> None:
    """Without the clipboard API, コピー shows the reason in the error band."""
    open_editing(page, server)
    page.evaluate(NO_CLIPBOARD)
    select_body(0, 1)

    choose(page, 0, "コピー")

    expect(page.locator("#error")).to_contain_text("クリップボードに書けませんでした: ")
