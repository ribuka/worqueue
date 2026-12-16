"""E2E tests of the edit forms' row of 保存 and キャンセル (.form-actions) staying at the detail panel's bottom edge.

In the task's and the note's edit mode and draft, the row sticks at the panel's bottom edge while the form is shown
(Issue #183): with a long body, 保存 (作成) is seen and pressed without scrolling down to the form's end.
"""

import datetime as dt
from collections.abc import Callable
from datetime import datetime
from pathlib import Path

import pytest
from playwright.sync_api import Locator, Page, expect

from tests.e2e.conftest import BODY_CONTENT, BODY_EDITOR, READ_BOX, overlap
from worqueue.store.note import read_note
from worqueue.store.note_ops import NewNote, add_note
from worqueue.store.ops import NewTask, add_task
from worqueue.store.task import body_of, read_task

pytestmark = pytest.mark.e2e

# A body of 100 lines, far taller than the panel.
LONG_BODY = "\n".join(f"{n} 行目" for n in range(1, 101))
NOTE_BODY_CONTENT = "#note-edit-body .cm-content"
# How far above the panel's bottom edge 保存's bottom edge may be (Issue #183's acceptance criteria).
BOTTOM_GAP_PX = 16
# The labels that make the labels' popup as tall as it gets, and how far above the row its field is put.
POPUP_LABELS = tuple(f"ラベル{n}" for n in range(1, 16))
POPUP_ABOVE_PX = 120
# How far inside the row's edges the points read by elementFromPoint are.
EDGE_INSET_PX = 2

# Scrolls the panel given to its top.
SCROLL_TO_TOP = "(panel) => { panel.scrollTop = 0; }"
# The part of the panel given that its content is shown in (inside its borders), in the viewport.
READ_SHOWN = """(panel) => {
  const { top, left } = panel.getBoundingClientRect();
  return {
    top: top + panel.clientTop,
    bottom: top + panel.clientTop + panel.clientHeight,
    left: left + panel.clientLeft,
    right: left + panel.clientLeft + panel.clientWidth,
  };
}"""
# Whether the element at the point given ({x, y}) is the element given or in it.
HIT = "(element, { x, y }) => element.contains(document.elementFromPoint(x, y))"
# Whether the panel's topmost element at the point given ({x, y}) is the element given or in it: the elements outside
# the panel (the handle of its width over its left edge, panelwidth.js) are skipped.
HIT_IN_PANEL = """(element, { x, y }) => {
  const panel = element.closest(".detail");
  const shown = document.elementsFromPoint(x, y).find((hit) => panel.contains(hit));
  return element.contains(shown);
}"""
# The box of the body editor's cursor (its main selection's head) in the viewport, as the editor places it: the editor
# draws no cursor element of its own (no drawSelection), the browser draws the caret.
READ_CURSOR = """async (element) => {
  const { EditorView } = await import("/static/vendor/codemirror.js");
  const view = EditorView.findFromDOM(element);
  const { top, bottom, left, right } = view.coordsAtPos(view.state.selection.main.head);
  return { top, bottom, left, right };
}"""


def middle(box: dict[str, float]) -> dict[str, float]:
    """Return the middle point of a box (as READ_BOX reads it)."""
    return {"x": (box["left"] + box["right"]) / 2, "y": (box["top"] + box["bottom"]) / 2}


def expect_save_at_the_bottom(page: Page, panel: str, form: str, button: str) -> None:
    """Scroll the panel to its top and check that the button (保存 or キャンセル) is shown and pressable at its bottom edge.

    The form's end is below the shown part of the panel (the body is long), the button is inside the shown part with its
    bottom edge at most BOTTOM_GAP_PX above the panel's, and the element at its middle is the button (nothing covers it).
    """
    page.locator(panel).evaluate(SCROLL_TO_TOP)
    shown = page.locator(panel).evaluate(READ_SHOWN)
    outer = page.locator(panel).evaluate(READ_BOX)
    place = page.locator(button).evaluate(READ_BOX)
    assert page.locator(form).evaluate(READ_BOX)["bottom"] > shown["bottom"]
    assert shown["top"] <= place["top"] and place["bottom"] <= shown["bottom"]
    assert shown["left"] <= place["left"] and place["right"] <= shown["right"]
    assert outer["bottom"] - place["bottom"] <= BOTTOM_GAP_PX
    assert page.locator(button).evaluate(HIT, middle(place))


def actions_of(form: str, page: Page) -> Locator:
    """Return the row of 保存 and キャンセル of the form given."""
    return page.locator(f"{form} > .form-actions")


def type_long_body(page: Page, content: str) -> None:
    """Focus the body field whose editable element is given and insert LONG_BODY into it."""
    page.locator(content).click()
    page.keyboard.insert_text(LONG_BODY)


def open_task_editing(page: Page, server: str) -> None:
    """Open task 1 in the detail panel, in the edit mode."""
    page.goto(server)
    page.locator('#queue li[data-id="1"] .issue-title').click()
    expect(page.locator("#detail-title")).to_contain_text(" #1")
    page.click("#detail-edit")
    expect(page.locator(BODY_CONTENT)).to_be_visible()


@pytest.fixture
def long_task(data: Path, now: datetime) -> None:
    """Create task 1 with a body of 100 lines and a bucket, so that it can be saved."""
    add_task(data, NewTask(title="長い本文", kind="implement", bucket="案件A", body=LONG_BODY), now)


@pytest.mark.usefixtures("long_task")
def test_the_task_s_save_is_at_the_bottom_and_saves(page: Page, server: str, data: Path) -> None:
    """In the task's edit mode, 保存 is at the panel's bottom edge from its top, and saves there."""
    open_task_editing(page, server)
    page.locator(BODY_CONTENT).click()
    page.keyboard.press("ControlOrMeta+Home")
    page.keyboard.type("先頭")
    expect(page.locator("#edit-save")).to_be_enabled()

    expect_save_at_the_bottom(page, "#detail", "#edit-form", "#edit-save")
    expect_save_at_the_bottom(page, "#detail", "#edit-form", "#edit-cancel")
    page.click("#edit-save")

    expect(page.locator("#detail-view")).to_be_visible()
    assert body_of(read_task(data, 1).markdown) == "先頭" + LONG_BODY


@pytest.mark.usefixtures("long_task")
def test_the_row_hides_what_is_under_it(page: Page, server: str) -> None:
    """Near the row's left, right, and bottom edges, the panel's element at the point is the row.

    Nothing of the panel under the row shows beside it or below it.
    """
    open_task_editing(page, server)
    page.locator("#detail").evaluate(SCROLL_TO_TOP)
    actions = actions_of("#edit-form", page)
    box = actions.evaluate(READ_BOX)
    y = (box["top"] + box["bottom"]) / 2
    x = (box["left"] + box["right"]) / 2
    for point in (
        {"x": box["left"] + EDGE_INSET_PX, "y": y},
        {"x": box["right"] - EDGE_INSET_PX, "y": y},
        {"x": x, "y": box["bottom"] - EDGE_INSET_PX},
    ):
        assert actions.evaluate(HIT_IN_PANEL, point), point


@pytest.mark.usefixtures("long_task")
def test_the_cursor_typed_at_the_end_stays_above_the_row(page: Page, server: str) -> None:
    """Typing new lines at the end of a long body keeps the cursor's line above the row, not under it."""
    open_task_editing(page, server)
    page.locator(BODY_CONTENT).click()
    page.keyboard.press("ControlOrMeta+End")
    for _ in range(5):
        page.keyboard.press("Enter")
        page.keyboard.type("あ")

    cursor = page.locator(BODY_EDITOR).evaluate(READ_CURSOR)
    actions = actions_of("#edit-form", page).evaluate(READ_BOX)
    assert cursor["bottom"] < actions["top"]


@pytest.mark.usefixtures("long_task")
def test_a_popup_of_the_form_is_above_the_row(page: Page, server: str, data: Path, now: datetime) -> None:
    """The labels' popup opened near the panel's bottom is drawn above the row where they overlap.

    Task 2 has POPUP_LABELS labels, so that the popup is as tall as it gets (its max-height).
    """
    add_task(data, NewTask(title="ラベルの多いタスク", kind="implement", labels=POPUP_LABELS), now)
    open_task_editing(page, server)
    summary = page.locator("#edit-labels")
    actions = actions_of("#edit-form", page)
    # Scrolls the panel so that the labels' field ends POPUP_ABOVE_PX above the row (the panel's top is as far as it
    # goes: then the field is a little higher).
    page.locator("#detail").evaluate(
        "(panel, by) => { panel.scrollTop += by; }",
        summary.evaluate(READ_BOX)["bottom"] - (actions.evaluate(READ_BOX)["top"] - POPUP_ABOVE_PX),
    )
    summary.click()
    popup = page.locator("#edit-labels-menu > .menu-body")
    expect(popup.locator(".picker-item")).to_have_count(len(POPUP_LABELS))

    shown = popup.evaluate(READ_BOX)
    row = actions.evaluate(READ_BOX)
    assert overlap(shown, row)
    point = {
        "x": (max(shown["left"], row["left"]) + min(shown["right"], row["right"])) / 2,
        "y": (max(shown["top"], row["top"]) + min(shown["bottom"], row["bottom"])) / 2,
    }
    assert popup.evaluate(HIT, point)


def test_the_task_draft_s_create_is_at_the_bottom_and_creates(
    page: Page, server: str, data: Path, pick_bucket: Callable
) -> None:
    """In the task's draft with a body of 100 lines, 作成 is at the panel's bottom edge from its top, and creates."""
    page.goto(server)
    page.click("#add-button")
    page.fill("#edit-title", "下書き")
    pick_bucket("案件A")
    type_long_body(page, BODY_CONTENT)

    expect_save_at_the_bottom(page, "#detail", "#edit-form", "#edit-save")
    page.click("#edit-save")

    expect(page.locator("#detail-view")).to_be_visible()
    assert body_of(read_task(data, 1).markdown) == LONG_BODY


def test_the_note_s_save_is_at_the_bottom_and_saves(page: Page, server: str, data: Path, now: datetime) -> None:
    """In the note's edit mode with a body of 100 lines, 保存 is at the panel's bottom edge from its top, and saves."""
    add_note(data, NewNote(title="長いメモ", date=dt.date(2026, 12, 1), bucket="案件X", body=LONG_BODY), now)
    page.goto(f"{server}#notes")
    page.locator('#note-list > li[data-id="1"]').click()
    page.click("#note-edit")
    page.locator(NOTE_BODY_CONTENT).click()
    page.keyboard.press("ControlOrMeta+Home")
    page.keyboard.type("先頭")
    expect(page.locator("#note-save")).to_be_enabled()

    expect_save_at_the_bottom(page, "#note-detail", "#note-form", "#note-save")
    page.click("#note-save")

    expect(page.locator("#note-view")).to_be_visible()
    assert read_note(data, 1).body == "先頭" + LONG_BODY


def test_the_note_draft_s_create_is_at_the_bottom_and_creates(
    page: Page, server: str, data: Path, pick_bucket: Callable
) -> None:
    """In the note's draft with a body of 100 lines, 作成 is at the panel's bottom edge from its top, and creates."""
    page.goto(f"{server}#notes")
    page.click("#add-button")
    pick_bucket("案件Y", "note-edit-bucket")
    type_long_body(page, NOTE_BODY_CONTENT)

    expect_save_at_the_bottom(page, "#note-detail", "#note-form", "#note-save")
    page.click("#note-save")

    expect(page.locator("#note-view")).to_be_visible()
    assert read_note(data, 1).body == LONG_BODY
