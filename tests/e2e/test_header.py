"""E2E tests of the top bar: it holds the view buttons and stays at the top of the screen, opaque and edge to edge, while the page scrolls."""

from datetime import datetime
from pathlib import Path

import pytest
from playwright.sync_api import Page, expect

from worqueue.store.ops import NewTask, add_task

pytestmark = pytest.mark.e2e

TASKS = 60


def add_many(data: Path, now: datetime, kind: str) -> None:
    """Create ``TASKS`` tasks of a kind, all todo."""
    for number in range(1, TASKS + 1):
        add_task(data, NewTask(title=f"タスク {number}", kind=kind, status="todo"), now)


def scroll_to_bottom(page: Page) -> None:
    """Scroll the page to its bottom and check that it did scroll."""
    page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
    page.wait_for_function("window.scrollY > 0")
    assert page.evaluate("window.scrollY") > 0


def bar_top(page: Page) -> float:
    """Return the top of the top bar in the viewport."""
    return page.evaluate("document.querySelector('header.bar').getBoundingClientRect().top")


def hit_at_center(page: Page, selector: str) -> bool:
    """Return whether the point at an element's center hits the element (or a descendant), not something over it."""
    return page.evaluate(
        """selector => {
            const target = document.querySelector(selector);
            const box = target.getBoundingClientRect();
            const hit = document.elementFromPoint(box.left + box.width / 2, box.top + box.height / 2);
            return target.contains(hit);
        }""",
        selector,
    )


def test_the_view_buttons_are_in_the_top_bar_only(page: Page, server: str) -> None:
    """The three view buttons are inside the top bar, and no view switch is left outside it."""
    page.goto(server)

    for button in ("#view-list", "#view-board", "#view-graph"):
        expect(page.locator(f"header.bar {button}")).to_have_count(1)
    assert page.locator("nav.views:not(header.bar nav.views)").count() == 0


def test_the_top_bar_stays_at_the_top_of_the_scrolled_list(page: Page, server: str, data: Path, now: datetime) -> None:
    """At the bottom of a long list, the top bar is still at the top, its kanban button can be pressed, and it switches."""
    add_many(data, now, "implement")
    page.goto(server)
    expect(page.locator("#count")).to_have_text(f"{TASKS} 件")

    scroll_to_bottom(page)

    assert bar_top(page) == 0
    assert hit_at_center(page, "#view-board")
    page.click("#view-board")
    expect(page).to_have_url(f"{server}#kanban")
    expect(page.locator("#view-board")).to_have_attribute("aria-pressed", "true")


def test_the_top_bar_stays_at_the_top_of_the_scrolled_board(page: Page, server: str, data: Path, now: datetime) -> None:
    """At the bottom of a long board, the top bar is still at the top, and its list button can be pressed."""
    add_many(data, now, "implement")
    page.goto(f"{server}#kanban")
    expect(page.locator('#board .column[data-status="todo"] .card')).to_have_count(TASKS)

    scroll_to_bottom(page)

    assert bar_top(page) == 0
    assert hit_at_center(page, "#view-list")
    page.click("#view-list")
    expect(page.locator("#view-list")).to_have_attribute("aria-pressed", "true")
    assert page.evaluate("location.hash") == ""


def test_the_scrolled_top_bar_is_opaque_and_reaches_the_screen_edges(
    page: Page, server: str, data: Path, now: datetime
) -> None:
    """The fixed bar has a background of its own and covers the whole width, so the scrolled content shows neither in it nor beside it."""
    add_many(data, now, "implement")
    page.goto(server)
    expect(page.locator("#count")).to_have_text(f"{TASKS} 件")
    scroll_to_bottom(page)

    background = page.evaluate("getComputedStyle(document.querySelector('header.bar')).backgroundColor")
    assert background not in ("rgba(0, 0, 0, 0)", "transparent")
    edges = page.evaluate(
        """() => {
            const bar = document.querySelector('header.bar');
            const box = bar.getBoundingClientRect();
            const width = document.documentElement.clientWidth;
            const middle = box.top + box.height / 2;
            return {
                left: box.left,
                width: box.width,
                clientWidth: width,
                leftHit: bar.contains(document.elementFromPoint(2, middle)),
                rightHit: bar.contains(document.elementFromPoint(width - 2, middle)),
            };
        }"""
    )
    assert edges["left"] == 0
    assert edges["width"] == edges["clientWidth"]
    assert edges["leftHit"]
    assert edges["rightHit"]
