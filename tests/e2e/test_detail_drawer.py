"""E2E tests of where the detail panel lies: over the board, beside the list and the graph, fixed on the screen.

Over the board it leaves the columns' widths as they are. It starts at the layout's top (below the filter bar), or
once the page is scrolled, below the top bar; it reaches the screen's bottom and scrolls within itself.
"""

from datetime import datetime
from pathlib import Path

import pytest
from playwright.sync_api import Locator, Page, expect

from worqueue.store.ops import NewTask, add_task

pytestmark = pytest.mark.e2e

# The gap between the top bar's bottom and the panel's top once the page is scrolled, in CSS pixels.
GAP = 12
# The tolerance of a measured position, in CSS pixels.
TOLERANCE = 1
# Enough todo tasks for the board to scroll.
MANY = 60


def add(data: Path, now: datetime, title: str, status: str = "todo", body: str = "") -> None:
    """Create a task."""
    add_task(data, NewTask(title=title, kind="implement", status=status, body=body), now)


def add_many(data: Path, now: datetime) -> None:
    """Create ``MANY`` todo tasks (IDs 1 to ``MANY``)."""
    for number in range(1, MANY + 1):
        add(data, now, f"タスク {number}")


def long_body() -> str:
    """Return a body taller than the panel."""
    return "\n\n".join(f"段落 {n}" for n in range(1, 101))


def box(locator: Locator) -> dict[str, float]:
    """Return the box of an element in the viewport (``getBoundingClientRect``)."""
    return locator.evaluate(
        "e => { const r = e.getBoundingClientRect(); return {top: r.top, bottom: r.bottom, left: r.left, right: r.right}; }"
    )


def column_widths(page: Page) -> list[float]:
    """Return the widths of the board's columns, from the left."""
    return page.locator("#board .column").evaluate_all("cs => cs.map(c => c.getBoundingClientRect().width)")


def bar_bottom(page: Page) -> float:
    """Return the bottom of the top bar in the viewport."""
    return box(page.locator("header.bar"))["bottom"]


def open_last_card(page: Page) -> None:
    """Scroll the board down to its last card and open it."""
    last = page.locator(f'#board .card[data-id="{MANY}"]')
    last.scroll_into_view_if_needed()
    last.click()
    expect(page.locator("#detail-title")).to_contain_text(f"タスク {MANY}")
    assert page.evaluate("window.scrollY") > 0


def test_the_board_keeps_its_column_widths_under_the_panel(page: Page, server: str, data: Path, now: datetime) -> None:
    """Opening a card leaves every column's width as it was; the panel lies over the board's right."""
    add(data, now, "かんばんのタスク")
    page.goto(f"{server}#kanban")
    expect(page.locator('#board .card[data-id="1"]')).to_be_visible()
    before = column_widths(page)
    assert len(before) == 4

    page.locator('#board .card[data-id="1"]').click()
    expect(page.locator("#detail-title")).to_contain_text("かんばんのタスク")

    after = column_widths(page)
    assert all(abs(a - b) < TOLERANCE for a, b in zip(before, after, strict=True))
    assert box(page.locator("#detail"))["left"] < box(page.locator("#board"))["right"]


def test_the_list_makes_room_for_the_panel(page: Page, server: str, data: Path, now: datetime) -> None:
    """In the list, the rows end at the panel's left: the panel covers none of them."""
    add(data, now, "一覧のタスク")
    page.goto(server)
    page.locator('#queue li[data-id="1"] .issue-title').click()
    expect(page.locator("#detail-title")).to_contain_text("一覧のタスク")

    assert box(page.locator('#queue li[data-id="1"]'))["right"] <= box(page.locator("#detail"))["left"]


def test_the_graph_makes_room_for_the_panel(page: Page, server: str, data: Path, now: datetime) -> None:
    """In the graph, the graph ends at the panel's left: the panel covers none of it."""
    add(data, now, "図のタスク")
    page.goto(f"{server}#graph")
    page.locator('#graph .graph-isolated-task[data-id="1"]').click()
    expect(page.locator("#detail-title")).to_contain_text("図のタスク")

    assert box(page.locator("#graph"))["right"] <= box(page.locator("#detail"))["left"]


def test_the_panel_leaves_the_filter_bar_uncovered(page: Page, server: str, data: Path, now: datetime) -> None:
    """At the page's top the panel starts at the layout's top, below the filter bar: 条件をクリア stays clickable."""
    add(data, now, "絞り込みのタスク")
    page.goto(f"{server}#kanban?assignee=me")
    page.locator('#board .card[data-id="1"]').click()
    expect(page.locator("#detail-title")).to_contain_text("絞り込みのタスク")

    panel = box(page.locator("#detail"))
    assert panel["top"] >= box(page.locator("#filters"))["bottom"]
    assert abs(panel["top"] - box(page.locator("main.layout"))["top"]) <= TOLERANCE
    page.locator("#filter-clear").click()
    expect(page).to_have_url(f"{server}#kanban")


def test_a_card_far_down_opens_the_panel_on_the_screen(page: Page, server: str, data: Path, now: datetime) -> None:
    """A card opened at the bottom of a long column shows the panel below the top bar, within the screen."""
    add_many(data, now)
    page.goto(f"{server}#kanban")

    open_last_card(page)

    panel = box(page.locator("#detail"))
    assert abs(panel["top"] - bar_bottom(page) - GAP) <= TOLERANCE
    size = page.viewport_size
    assert size is not None
    assert panel["bottom"] <= size["height"]
    expect(page.locator("#detail-title")).to_be_in_viewport()


def test_a_long_panel_scrolls_within_itself(page: Page, server: str, data: Path, now: datetime) -> None:
    """A body taller than the panel scrolls within the panel, down to its last controls."""
    add(data, now, "長い本文", body=long_body())
    page.goto(f"{server}#kanban")
    page.locator('#board .card[data-id="1"]').click()
    expect(page.locator("#detail-body")).to_contain_text("段落 100")
    panel = page.locator("#detail")
    assert panel.evaluate("e => e.scrollHeight > e.clientHeight")

    panel.evaluate("e => { e.scrollTop = e.scrollHeight; }")

    expect(page.locator("#close-form")).to_be_in_viewport()


def test_the_heading_stays_at_the_panels_top(page: Page, server: str, data: Path, now: datetime) -> None:
    """The title and the buttons stay at the panel's top edge while a long panel is scrolled, and still work."""
    add(data, now, "長い本文", body=long_body())
    page.goto(f"{server}#kanban")
    page.locator('#board .card[data-id="1"]').click()
    expect(page.locator("#detail-body")).to_contain_text("段落 100")
    panel = page.locator("#detail")

    panel.evaluate("e => { e.scrollTop = e.scrollHeight; }")

    assert panel.evaluate("e => e.scrollTop") > 0
    head = page.locator("#detail .detail-head")
    inner_top = panel.evaluate("e => e.getBoundingClientRect().top + e.clientTop")
    assert abs(box(head)["top"] - inner_top) <= TOLERANCE
    page.locator("#detail-edit").click()
    expect(page.locator("#edit-form")).to_be_visible()


def test_the_id_follows_the_title_in_gray_and_smaller(page: Page, server: str, data: Path, now: datetime) -> None:
    """The heading shows the title, then the ID as "#<ID>" in the muted color and a smaller font (as GitHub's issues)."""
    add(data, now, "見出しのタスク")
    page.goto(f"{server}#kanban")

    page.locator('#board .card[data-id="1"]').click()

    expect(page.locator("#detail-title")).to_have_text("見出しのタスク #1")
    number = page.locator("#detail-title .detail-id")
    expect(number).to_have_text("#1")
    style = number.evaluate(
        "e => { const s = getComputedStyle(e), t = getComputedStyle(e.parentElement);"
        " return {size: parseFloat(s.fontSize), titleSize: parseFloat(t.fontSize),"
        " color: s.color, titleColor: t.color}; }"
    )
    assert style["size"] < style["titleSize"]
    assert style["color"] != style["titleColor"]


def test_the_panel_follows_a_wrapped_top_bar(page: Page, server: str, data: Path, now: datetime) -> None:
    """When the top bar wraps to more lines on a narrow screen, the scrolled panel's top stays below it."""
    add_many(data, now)
    page.goto(f"{server}#kanban")
    expect(page.locator('#board .card[data-id="1"]')).to_be_visible()
    wide = bar_bottom(page)
    page.set_viewport_size({"width": 400, "height": 720})
    page.wait_for_function(f"document.querySelector('header.bar').getBoundingClientRect().bottom > {wide}")

    open_last_card(page)

    assert abs(box(page.locator("#detail"))["top"] - bar_bottom(page) - GAP) <= TOLERANCE


def test_another_task_opens_at_the_panels_top(page: Page, server: str, data: Path, now: datetime) -> None:
    """Opening another long task from a panel scrolled down shows the new task from the panel's top."""
    add(data, now, "一つ目", body=long_body())
    add(data, now, "二つ目", body=long_body())
    page.goto(f"{server}#kanban")
    page.locator('#board .card[data-id="1"]').click()
    expect(page.locator("#detail-body")).to_contain_text("段落 100")
    page.locator("#detail").evaluate("e => { e.scrollTop = e.scrollHeight; }")

    page.locator('#board .card[data-id="2"]').click()

    expect(page.locator("#detail-title")).to_contain_text("二つ目")
    assert page.locator("#detail").evaluate("e => e.scrollTop") == 0
    expect(page.locator("#detail-title")).to_be_in_viewport()


def test_a_write_keeps_where_the_panel_was_scrolled(page: Page, server: str, data: Path, now: datetime) -> None:
    """追記 at the panel's bottom reads the task again where the panel was scrolled, not from its top."""
    add(data, now, "長い本文", body=long_body())
    page.goto(f"{server}#kanban")
    page.locator('#board .card[data-id="1"]').click()
    expect(page.locator("#detail-body")).to_contain_text("段落 100")
    page.locator("#history-section > summary").click()
    panel = page.locator("#detail")
    panel.evaluate("e => { e.scrollTop = e.scrollHeight; }")

    page.locator("#log-content").fill("進めた")
    page.locator("#log-submit").click()

    expect(page.locator("#history")).to_contain_text("進めた")
    assert panel.evaluate("e => e.scrollTop") > 0
