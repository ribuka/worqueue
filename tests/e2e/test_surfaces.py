"""E2E tests of the surfaces and shadows of the page in both color schemes (see "Web UI の見た目の基準" in docs/spec.md)."""

import re
from datetime import datetime
from pathlib import Path
from typing import Literal

import pytest
from playwright.sync_api import Locator, Page, expect

from worqueue.store.ops import NewTask, add_task

pytestmark = pytest.mark.e2e

WHITE = "rgb(255, 255, 255)"
LIGHT = {
    "body": "rgb(246, 248, 250)",
    ".sidebar": "rgb(246, 248, 250)",
    "header.bar": WHITE,
    "#queue": WHITE,
    "#detail": WHITE,
    ".column": "rgb(239, 242, 245)",
    ".card": WHITE,
}
DARK = {
    "body": "rgb(1, 4, 9)",
    ".sidebar": "rgb(1, 4, 9)",
    "header.bar": "rgb(13, 17, 23)",
    "#queue": "rgb(13, 17, 23)",
    "#detail": "rgb(21, 27, 35)",
    ".column": "rgb(21, 27, 35)",
    ".card": "rgb(13, 17, 23)",
}
# The elements placed or floating, each with a shadow.
SHADOWED = ("header.bar", "#queue", "#detail", ".card")


def style(locator: Locator, name: str) -> str:
    """Return the computed value of the CSS property ``name`` (camelCase) of the element of ``locator``."""
    return locator.evaluate("(element, name) => getComputedStyle(element)[name]", name)


def surfaces(page: Page, selectors: tuple[str, ...]) -> dict[str, tuple[str, str]]:
    """Return the ``(backgroundColor, boxShadow)`` of the first element of each selector."""
    return {s: (style(page.locator(s).first, "backgroundColor"), style(page.locator(s).first, "boxShadow")) for s in selectors}


@pytest.mark.parametrize(("scheme", "expected"), [("light", LIGHT), ("dark", DARK)])
def test_the_ground_the_panels_and_what_floats_differ_in_brightness(
    page: Page, server: str, data: Path, now: datetime, scheme: Literal["light", "dark"], expected: dict[str, str]
) -> None:
    """The ground, the panels, the board's columns, and the detail panel have their surfaces' colors, the placed ones shadows.

    The ground is the body and the sidebar; the panels are the top bar, the list, and the cards. The top bar, the list,
    the cards, and the detail panel have shadows.
    """
    add_task(data, NewTask(title="タスク", kind="implement"), now)
    page.emulate_media(color_scheme=scheme)

    page.goto(server)
    page.locator('#queue li[data-id="1"] .issue-title').click()
    expect(page.locator("#detail")).to_be_visible()
    shown = surfaces(page, ("body", ".sidebar", "header.bar", "#queue", "#detail"))
    page.goto(f"{server}#kanban")
    expect(page.locator('.card[data-id="1"]')).to_be_visible()
    shown |= surfaces(page, (".column", ".card"))

    assert {selector: background for selector, (background, _) in shown.items()} == expected
    assert [shown[selector][1] for selector in SHADOWED if shown[selector][1] == "none"] == []


def test_a_card_under_the_pointer_is_lifted_by_the_middle_shadow(page: Page, server: str, data: Path, now: datetime) -> None:
    """Hovering a card changes its shadow to --shadow-md (0 3px 8px), and leaves its background as the other cards'."""
    add_task(data, NewTask(title="タスク", kind="implement"), now)
    page.emulate_media(color_scheme="light")
    page.goto(f"{server}#kanban")
    card = page.locator('.card[data-id="1"]')
    expect(card).to_be_visible()
    before = style(card, "boxShadow")

    card.hover()

    expect(card).to_have_css("box-shadow", re.compile(r"3px 8px"))
    assert style(card, "boxShadow") != before
    assert style(card, "backgroundColor") == WHITE
