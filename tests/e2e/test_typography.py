"""E2E tests of the page's type: its font, its base size and line height, and the sizes of its headings."""

from datetime import datetime
from pathlib import Path

import pytest
from playwright.sync_api import Locator, Page, expect

from worqueue.store.ops import NewTask, add_task

pytestmark = pytest.mark.e2e


def style(locator: Locator, name: str) -> str:
    """Return the computed value of the CSS property ``name`` (camelCase) of the element of ``locator``."""
    return locator.evaluate("(element, name) => getComputedStyle(element)[name]", name)


def test_the_page_is_in_the_japanese_font_at_15px(page: Page, server: str, data: Path, now: datetime) -> None:
    """The list's body is in BIZ UDPGothic first, 15px with lines of 1.6 (24px)."""
    add_task(data, NewTask(title="タスク", kind="implement"), now)

    page.goto(server)
    expect(page.locator('#queue li[data-id="1"]')).to_be_visible()

    body = page.locator("body")
    assert style(body, "fontFamily").startswith('"BIZ UDPGothic"')
    assert (style(body, "fontSize"), style(body, "lineHeight")) == ("15px", "24px")


def test_every_bold_is_600(page: Page, server: str, data: Path, now: datetime) -> None:
    """The headings and the body's bold, which the browser makes 700, are 600 as the rest of the bold."""
    add_task(data, NewTask(title="太字のタスク", kind="implement", body="# 見出し\n\n**太字**"), now)

    page.goto(server)
    page.locator('#queue li[data-id="1"] .issue-title').click()
    expect(page.locator("#detail-body h1")).to_have_text("見出し")

    shown = [".bar h1", "#detail-title", "#detail-body h1", "#detail-body strong"]
    assert [style(page.locator(selector), "fontWeight") for selector in shown] == ["600"] * len(shown)


def test_the_headings_are_in_the_sizes_of_their_steps(page: Page, server: str, data: Path, now: datetime) -> None:
    """The panel's title and the top bar's Worqueue are 17px; the body's h1 to h6 are 20, 17, 17, 15, 13, and 13px."""
    body = "\n\n".join(f"{'#' * level} 見出し{level}" for level in range(1, 7))
    add_task(data, NewTask(title="見出しのあるタスク", kind="implement", body=body), now)

    page.goto(server)
    page.locator('#queue li[data-id="1"] .issue-title').click()
    expect(page.locator("#detail-body h6")).to_have_text("見出し6")

    assert style(page.locator("#detail-title"), "fontSize") == "17px"
    assert style(page.locator(".bar h1"), "fontSize") == "17px"
    headings = [page.locator(f"#detail-body h{level}") for level in range(1, 7)]
    assert [style(heading, "fontSize") for heading in headings] == ["20px", "17px", "17px", "15px", "13px", "13px"]
