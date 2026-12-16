"""E2E tests of the width of the detail panels (the task's and the note's): dragged by the handle, kept across loads.

Drags are Playwright's synthetic mouse operations; the widths are of the panel's content (--detail-width).
"""

from datetime import datetime
from pathlib import Path

import pytest
from playwright.sync_api import Page, expect

from worqueue.store.note_ops import NewNote, add_note
from worqueue.store.ops import NewTask, add_task

pytestmark = pytest.mark.e2e

# The default width, the narrowest, and the share of the window's width that is the widest.
DEFAULT = 420
MIN_WIDTH = 360
MAX_SHARE = 0.6


@pytest.fixture(autouse=True)
def task(data: Path, now: datetime) -> None:
    """Create 1."""
    add_task(data, NewTask(title="一つ目", kind="implement"), now)


@pytest.fixture
def note(data: Path, now: datetime) -> None:
    """Create note 1."""
    add_note(data, NewNote(title="定例"), now)


def open_task(page: Page, server: str) -> None:
    """Open the page and task 1 in the panel."""
    page.goto(server)
    page.locator('#queue li[data-id="1"] .issue-title').click()
    expect(page.locator("#detail")).to_be_visible()


def open_note(page: Page, server: str) -> None:
    """Open the page on the notes' view and note 1 in its panel."""
    page.goto(f"{server}#notes")
    page.locator('#note-list > li[data-id="1"]').click()
    expect(page.locator("#note-detail")).to_be_visible()


def width(page: Page, panel: str = "#detail") -> float:
    """Return the width of the content of the panel ``panel`` (a selector)."""
    return page.locator(panel).evaluate("node => parseFloat(getComputedStyle(node).width)")


def drag_by(page: Page, dx: float) -> None:
    """Drag the handle sideways by ``dx`` CSS pixels (negative: to the left)."""
    handle = page.locator("#detail-resize").bounding_box()
    assert handle is not None
    x = handle["x"] + handle["width"] / 2
    y = handle["y"] + handle["height"] / 2
    page.mouse.move(x, y)
    page.mouse.down()
    page.mouse.move(x + dx, y, steps=5)
    page.mouse.up()


def test_the_handle_sits_on_the_left_edge_of_the_panel_shown(page: Page, server: str) -> None:
    """The handle is over the panel's left edge while the panel is shown, and hidden while it is folded or closed."""
    open_task(page, server)
    handle = page.locator("#detail-resize")
    expect(handle).to_be_visible()
    edge = page.locator("#detail").bounding_box()
    box = handle.bounding_box()
    assert edge is not None
    assert box is not None
    assert box["x"] < edge["x"] < box["x"] + box["width"]
    expect(handle).to_have_attribute("aria-valuenow", str(DEFAULT))

    page.click("#detail-collapse")
    expect(handle).to_be_hidden()
    page.click("#detail-expand")
    expect(handle).to_be_visible()
    page.click("#detail-close")
    expect(handle).to_be_hidden()


def test_a_drag_widens_the_panel_and_the_width_is_kept_across_loads(page: Page, server: str) -> None:
    """Dragging the edge left widens the panel (and the room the list makes for it) without folding it."""
    open_task(page, server)
    padding = page.locator("main.layout").evaluate("node => parseFloat(getComputedStyle(node).paddingRight)")

    drag_by(page, -100)

    assert width(page) == pytest.approx(DEFAULT + 100, abs=1)
    after = page.locator("main.layout").evaluate("node => parseFloat(getComputedStyle(node).paddingRight)")
    assert after == pytest.approx(padding + 100, abs=1)
    page.wait_for_timeout(200)  # a fold would have run by now
    expect(page.locator("#detail")).to_be_visible()

    open_task(page, server)
    assert width(page) == pytest.approx(DEFAULT + 100, abs=1)


def test_the_width_stays_between_the_narrowest_and_a_share_of_the_window(page: Page, server: str) -> None:
    """The panel is never narrower than 360px nor wider than 60% of the window."""
    open_task(page, server)
    window = page.evaluate("window.innerWidth")

    drag_by(page, 200)
    assert width(page) == MIN_WIDTH

    drag_by(page, -window)
    assert width(page) == round(window * MAX_SHARE)
    expect(page.locator("#detail-resize")).to_have_attribute("aria-valuemax", str(round(window * MAX_SHARE)))


def test_a_double_click_puts_back_the_default_width(page: Page, server: str) -> None:
    """A double click on the handle puts back 420px and forgets the width chosen."""
    open_task(page, server)
    drag_by(page, -80)

    page.locator("#detail-resize").dblclick()

    assert width(page) == DEFAULT
    open_task(page, server)
    assert width(page) == DEFAULT


def test_the_arrow_keys_move_the_edge(page: Page, server: str) -> None:
    """← widens the panel by 16px and → narrows it, from the handle focused."""
    open_task(page, server)
    page.locator("#detail-resize").focus()

    page.keyboard.press("ArrowLeft")
    assert width(page) == DEFAULT + 16
    page.keyboard.press("ArrowRight")
    page.keyboard.press("ArrowRight")
    assert width(page) == DEFAULT - 16
    expect(page.locator("#detail-resize")).to_have_attribute("aria-valuenow", str(DEFAULT - 16))


def test_the_default_width_is_kept_within_a_narrow_window(page: Page, server: str) -> None:
    """Without a width chosen, a narrow window narrows the panel to 60% of it; widening it puts back 420px."""
    page.set_viewport_size({"width": 640, "height": 720})
    open_task(page, server)
    assert width(page) == round(640 * MAX_SHARE)
    expect(page.locator("#detail-resize")).to_have_attribute("aria-valuenow", str(round(640 * MAX_SHARE)))

    page.set_viewport_size({"width": 1280, "height": 720})
    expect(page.locator("#detail-resize")).to_have_attribute("aria-valuenow", str(DEFAULT))
    assert width(page) == DEFAULT

    drag_by(page, -100)
    page.set_viewport_size({"width": 640, "height": 720})
    expect(page.locator("#detail-resize")).to_have_attribute("aria-valuenow", str(round(640 * MAX_SHARE)))
    page.locator("#detail-resize").dblclick()
    assert width(page) == round(640 * MAX_SHARE)


@pytest.mark.usefixtures("note")
def test_the_handle_sits_on_the_left_edge_of_the_note_panel_shown(page: Page, server: str) -> None:
    """The handle is over the note's panel's left edge while it is shown, and hidden while it is folded or closed."""
    open_note(page, server)
    handle = page.locator("#detail-resize")
    expect(handle).to_be_visible()
    edge = page.locator("#note-detail").bounding_box()
    box = handle.bounding_box()
    assert edge is not None
    assert box is not None
    assert box["x"] < edge["x"] < box["x"] + box["width"]

    page.click("#note-collapse")
    expect(handle).to_be_hidden()
    page.click("#detail-expand")
    expect(handle).to_be_visible()
    page.click("#note-close")
    expect(handle).to_be_hidden()


@pytest.mark.usefixtures("note")
def test_a_drag_on_the_note_panel_widens_it_and_the_task_panel(page: Page, server: str) -> None:
    """Dragging the note's panel's edge left widens it and the room the list makes; the task's panel gets the width.

    The window (1280px) is wide enough that 60% of it is above the width dragged to.
    """
    open_note(page, server)
    padding = page.locator("main.layout").evaluate("node => parseFloat(getComputedStyle(node).paddingRight)")

    drag_by(page, -100)

    assert width(page, "#note-detail") == pytest.approx(DEFAULT + 100, abs=1)
    after = page.locator("main.layout").evaluate("node => parseFloat(getComputedStyle(node).paddingRight)")
    assert after == pytest.approx(padding + 100, abs=1)
    expect(page.locator("#note-detail")).to_be_visible()

    open_task(page, server)
    assert width(page) == pytest.approx(DEFAULT + 100, abs=1)
