"""E2E tests of the scrolling while a row or a card is dragged.

The page scrolls up near the top bar and down near the screen's bottom; the board's columns that do not fit
scroll sideways near their ends. Elsewhere it does not scroll.

Drags are Playwright's synthetic mouse operations; they do not go through the OS's drag and drop.
"""

from datetime import datetime
from pathlib import Path

import pytest
from playwright.sync_api import Locator, Page, expect

from worqueue.store.ops import NewTask, add_task

pytestmark = pytest.mark.e2e

TASKS = 60
# How long a still pointer is left before the page is checked not to have scrolled, in milliseconds.
STILL_MS = 500
# The band at the screen's edge where Chrome itself scrolls in a drag (Playwright's too), in CSS pixels. The pointer
# is held outside it, so that what scrolls is the page's own scrolling.
BROWSER_EDGE = 20


def add_many(data: Path, now: datetime) -> None:
    """Create ``TASKS`` todo tasks."""
    for number in range(1, TASKS + 1):
        add_task(data, NewTask(title=f"タスク {number}", kind="implement", status="todo"), now)


def scroll_y(page: Page) -> float:
    """Return how far the page is scrolled down."""
    return page.evaluate("window.scrollY")


def bar_bottom(page: Page) -> float:
    """Return the bottom of the top bar in the viewport."""
    return page.evaluate("document.querySelector('header.bar').getBoundingClientRect().bottom")


def drag_to_y(page: Page, source: Locator, y: float) -> None:
    """Start dragging ``source`` and move the pointer to ``y`` (in the viewport), leaving the button pressed.

    The last small move stays on the element under the pointer: Playwright's drag fires dragover only on a move
    within one element, not on one that enters another. It is sideways, so that it does not cross the edge between
    two rows wherever ``y`` falls on them.
    """
    box = source.bounding_box()
    assert box is not None
    x = box["x"] + box["width"] / 2
    page.mouse.move(x, box["y"] + box["height"] / 2)
    page.mouse.down()
    page.mouse.move(x, box["y"] + box["height"] / 2 + 5)
    page.mouse.move(x + 1, y, steps=5)
    page.mouse.move(x, y)


def viewport_height(page: Page) -> int:
    """Return the height of the viewport."""
    size = page.viewport_size
    assert size is not None
    return size["height"]


def test_dragging_a_row_just_below_the_top_bar_scrolls_the_list_up(page: Page, server: str, data: Path, now: datetime) -> None:
    """At the bottom of a long list, holding a row just under the top bar scrolls up while the pointer stays still."""
    add_many(data, now)
    page.goto(server)
    expect(page.locator("#queue li")).to_have_count(TASKS)
    page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
    page.wait_for_function("window.scrollY > 0")
    start = scroll_y(page)

    drag_to_y(page, page.locator(f'#queue li[data-id="{TASKS}"]'), bar_bottom(page) + 5)
    page.wait_for_function(f"window.scrollY < {start - 200}")
    page.mouse.up()


def test_dragging_a_row_near_the_screen_bottom_scrolls_the_list_down(
    page: Page, server: str, data: Path, now: datetime
) -> None:
    """At the top of a long list, holding a row near the screen's bottom scrolls down."""
    add_many(data, now)
    page.goto(server)
    expect(page.locator("#queue li")).to_have_count(TASKS)
    assert scroll_y(page) == 0

    drag_to_y(page, page.locator('#queue li[data-id="1"]'), viewport_height(page) - BROWSER_EDGE - 10)
    page.wait_for_function("window.scrollY > 200")
    page.mouse.up()


def test_dragging_a_row_in_the_middle_of_the_screen_does_not_scroll(
    page: Page, server: str, data: Path, now: datetime
) -> None:
    """Away from the top bar and the screen's bottom, a still pointer leaves the page where it is."""
    add_many(data, now)
    page.goto(server)
    expect(page.locator("#queue li")).to_have_count(TASKS)
    page.evaluate("window.scrollTo(0, 400)")
    page.wait_for_function("window.scrollY === 400")

    drag_to_y(page, page.locator('#queue li[data-id="20"]'), viewport_height(page) / 2)
    page.wait_for_timeout(STILL_MS)
    assert scroll_y(page) == 400
    page.mouse.up()


def test_dragging_a_card_just_below_the_top_bar_scrolls_the_board_up(
    page: Page, server: str, data: Path, now: datetime
) -> None:
    """The board scrolls the same way as the list: a card held just under the top bar scrolls up."""
    add_many(data, now)
    page.goto(f"{server}#kanban")
    expect(page.locator("#board .card")).to_have_count(TASKS)
    page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
    page.wait_for_function("window.scrollY > 0")
    start = scroll_y(page)

    drag_to_y(page, page.locator(f'#board .card[data-id="{TASKS}"]'), bar_bottom(page) + 5)
    page.wait_for_function(f"window.scrollY < {start - 200}")
    page.mouse.up()


def test_dragging_a_card_near_the_right_end_of_the_bucket_columns_scrolls_them_sideways(
    page: Page, server: str, data: Path, now: datetime
) -> None:
    """Columns of 8 buckets scroll sideways inside the board, not the page; a card held near their right end scrolls them."""
    for number in range(1, 9):
        add_task(data, NewTask(title=f"タスク {number}", kind="implement", bucket=f"B{number}"), now)
    page.set_viewport_size({"width": 1280, "height": 800})
    page.add_init_script("localStorage.setItem('worqueue.board.columns', 'bucket')")
    page.goto(f"{server}#kanban")
    expect(page.locator("#board .column[data-group]")).to_have_count(8)
    columns = page.locator("#board .board-columns")
    assert columns.evaluate("c => c.scrollWidth > c.clientWidth")
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
    assert columns.evaluate("c => c.scrollLeft") == 0
    box = columns.bounding_box()
    assert box is not None

    drag_to_x(page, page.locator('#board .card[data-id="1"]'), box["x"] + box["width"] - BROWSER_EDGE)
    page.wait_for_function("document.querySelector('#board .board-columns').scrollLeft > 200")
    page.mouse.up()


def drag_to_x(page: Page, source: Locator, x: float) -> None:
    """Start dragging ``source`` and move the pointer to ``x`` (in the viewport) at its height, leaving the button pressed.

    As in ``drag_to_y``, the last small move stays on the element under the pointer. It is vertical, along the
    column, so that it does not cross the edge between two columns wherever ``x`` falls on them.
    """
    box = source.bounding_box()
    assert box is not None
    y = box["y"] + box["height"] / 2
    page.mouse.move(box["x"] + box["width"] / 2, y)
    page.mouse.down()
    page.mouse.move(box["x"] + box["width"] / 2 + 5, y)
    page.mouse.move(x, y + 1, steps=5)
    page.mouse.move(x, y)
