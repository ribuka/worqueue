"""E2E tests of the text buttons and the fields: their class, their height, and their states (see "ボタンと入力欄" in docs/spec.md)."""

import datetime as dt
from datetime import datetime
from pathlib import Path
from typing import Literal

import pytest
from playwright.sync_api import Locator, Page, expect

from worqueue.store.note_ops import NewNote, add_note
from worqueue.store.ops import NewTask, add_task
from worqueue.store.task import Link

pytestmark = pytest.mark.e2e

# The buttons with looks of their own, not text buttons (those of #image-viewer are left out apart). The sidebar's rows
# (.sidebar-row, .sidebar-label-filter, .sidebar-task) are rows of a list to choose from, as a menu's items; a note's
# task (.link-button) is a link, and the 外す of its person (.person > button) is a chip's.
NOT_TEXT_BUTTONS = (
    ".icon-button, .menu-item, .picker-create, .label, .format-letter, .color-swatch, .table-handle, .table-add,"
    " .link-open, .link-folder, .sidebar-row, .sidebar-label-filter, .sidebar-task, .link-button, .person > button"
)
# The text buttons shown on the page without the class btn, as the start of their HTML.
BUTTONS_WITHOUT_BTN = """(notText) => [...document.querySelectorAll("button")]
  .filter((b) => b.checkVisibility() && !b.closest("#image-viewer") && !b.matches(notText) && !b.classList.contains("btn"))
  .map((b) => b.outerHTML.slice(0, 120))"""


def style(locator: Locator, name: str) -> str:
    """Return the computed value of the CSS property ``name`` (camelCase) of the element of ``locator``."""
    return locator.evaluate("(element, name) => getComputedStyle(element)[name]", name)


def buttons_without_btn(page: Page) -> list[str]:
    """Return the text buttons shown on the page without the class ``btn``."""
    return page.evaluate(BUTTONS_WITHOUT_BTN, NOT_TEXT_BUTTONS)


def open_editing(page: Page, server: str) -> None:
    """Open the page and task 1 in the detail panel, in the edit mode."""
    page.goto(server)
    page.locator('#queue li[data-id="1"] .issue-title').click()
    expect(page.locator("#detail-title")).to_contain_text("#1")
    page.click("#detail-edit")
    expect(page.locator("#edit-form")).to_be_visible()


@pytest.fixture
def task(data: Path, now: datetime) -> None:
    """Add task 1 with a label (its chip and the settings' row) and a link (its 外す in the edit mode)."""
    add_task(data, NewTask(title="タスク", kind="implement", labels=("バグ",), links=(Link("https://example.com"),)), now)


def test_every_text_button_of_the_tasks_has_the_class_btn(page: Page, server: str, task: None) -> None:
    """The list, the board, the settings with a label's editor, the edit mode, and the two dialogs show no text button without btn."""
    found = []
    page.goto(server)
    expect(page.locator('#queue li[data-id="1"]')).to_be_visible()
    found += buttons_without_btn(page)
    page.goto(f"{server}#kanban")
    expect(page.locator('.card[data-id="1"]')).to_be_visible()
    found += buttons_without_btn(page)
    page.goto(f"{server}#settings")
    page.locator('#label-table tr[data-name="バグ"] .label-edit').click()
    expect(page.locator("#label-table .label-editor")).to_be_visible()
    found += buttons_without_btn(page)

    open_editing(page, server)
    found += buttons_without_btn(page)
    page.click("#format-bar .format-table")
    expect(page.locator("#table-dialog")).to_be_visible()
    found += buttons_without_btn(page)
    page.click("#table-cancel")
    page.fill("#edit-title", "変えたタイトル")
    page.click("#edit-cancel")
    expect(page.locator("#confirm-dialog")).to_be_visible()
    found += buttons_without_btn(page)

    assert found == []


def test_every_text_button_of_the_notes_has_the_class_btn(page: Page, server: str, data: Path, now: datetime) -> None:
    """The notes view, a note to read, and a note in the edit mode show no text button without btn."""
    add_task(data, NewTask(title="タスク", kind="implement"), now)
    note = NewNote(title="定例", date=dt.date(2026, 12, 1), people=("佐藤",), tasks=(1,), links=(Link("https://example.com"),))
    add_note(data, note, now)
    found = []

    page.goto(f"{server}#notes")
    page.locator('#note-list > li[data-id="1"]').click()
    expect(page.locator("#note-title")).to_contain_text("メモ 1")
    found += buttons_without_btn(page)
    page.click("#note-edit")
    expect(page.locator("#note-form")).to_be_visible()
    found += buttons_without_btn(page)

    assert found == []


def test_text_buttons_and_fields_are_32px_high(page: Page, server: str, task: None) -> None:
    """保存, キャンセル, the title, the status, and the filter's search are all 32px high."""
    open_editing(page, server)

    heights = {
        s: page.locator(s).evaluate("(e) => e.getBoundingClientRect().height")
        for s in ("#edit-save", "#edit-cancel", "#edit-title", "#edit-status", "#filter-search")
    }

    assert {s: h for s, h in heights.items() if not 32 <= h < 33} == {}


def test_a_button_looks_different_focused_hovered_pressed_and_disabled(page: Page, server: str, task: None) -> None:
    """キャンセル has a ring focused by Tab, a darker background hovered, and moves down 1px pressed; 保存 without changes fades."""
    page.emulate_media(color_scheme="light")
    open_editing(page, server)
    cancel = page.locator("#edit-cancel")
    save = page.locator("#edit-save")
    rest = style(cancel, "backgroundColor")

    page.locator("#edit-reason").focus()
    page.keyboard.press("Tab")
    expect(cancel).to_be_focused()
    expect(cancel).not_to_have_css("box-shadow", "none")
    page.locator("#edit-reason").focus()

    cancel.hover()
    expect(cancel).to_have_css("background-color", "rgb(239, 242, 245)")
    page.mouse.down()
    expect(cancel).to_have_css("transform", "matrix(1, 0, 0, 1, 0, 1)")
    # Released off the button, so that it is not clicked.
    page.mouse.move(0, 0)
    page.mouse.up()

    assert rest != "rgb(239, 242, 245)"
    expect(save).to_be_disabled()
    assert (style(save, "opacity"), style(save, "cursor")) == ("0.5", "not-allowed")


@pytest.mark.parametrize(("motion", "duration"), [("reduce", "0s"), ("no-preference", "0.12s, 0.12s, 0.12s, 0.12s")])
def test_the_states_change_at_once_where_motion_is_reduced(
    page: Page, server: str, motion: Literal["reduce", "no-preference"], duration: str
) -> None:
    """A button's states change in 120ms transitions, at once where the user reduces motion."""
    page.emulate_media(reduced_motion=motion)

    page.goto(server)

    assert style(page.locator("#add-button"), "transitionDuration") == duration
