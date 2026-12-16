"""E2E tests of the body field's format bar (formatbar.js), its shortcuts and font size, and of formatting.js.

formatting.js's functions take the body's text and selection and return the change; they are checked in the page,
imported by ``page.evaluate`` (as table.js in ``test_detail_tables.py``), without a JS test runner.
"""

from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from typing import Literal

import pytest
from playwright.sync_api import Locator, Page, expect

from worqueue.store.note_ops import NewNote, add_note
from worqueue.store.ops import NewTask, add_task

pytestmark = pytest.mark.e2e

RED_2 = "#cc3336"
BLUE_1 = "#4b8efe"
BACKGROUND_RED_2 = "#ffd6d2"

# Each case: the function of formatting.js, the text, the selection (from, to), the values after them, and the text
# and selection expected (None for no change).
type Case = tuple[str, str, int, int, list[object], tuple[str, int, int] | None]
CASES: list[Case] = [
    # Bold: wrapped, taken away around the selection or at its ends, the marks of an empty selection.
    ("toggleBold", "これは重要です", 3, 5, [], ("これは**重要**です", 5, 7)),
    ("toggleBold", "これは「重要」です", 3, 7, [], ("これは<b>「重要」</b>です", 6, 10)),
    ("toggleBold", "a **b** c", 4, 5, [], ("a b c", 2, 3)),
    ("toggleBold", "a **b** c", 2, 7, [], ("a b c", 2, 3)),
    ("toggleBold", "これは<b>「重要」</b>です", 6, 10, [], ("これは「重要」です", 3, 7)),
    ("toggleBold", "a  b  c", 1, 6, [], ("a  **b**  c", 5, 6)),
    ("toggleBold", "ab", 1, 1, [], ("a****b", 3, 3)),
    ("toggleBold", "a****b", 3, 3, [], ("ab", 1, 1)),
    # The first line of a text starting with "\n"; a symbol outside the BMP (an emoji is `\p{S}`) by letters and spaces.
    ("toggleBold", "\na", 0, 0, [], ("****\na", 2, 2)),
    ("toggleBold", "a😀b", 1, 3, [], ("a<b>😀</b>b", 4, 6)),
    ("toggleBold", "a 😀 b", 2, 4, [], ("a **😀** b", 4, 6)),
    ("toggleBold", "😀a😀", 2, 3, [], ("😀**a**😀", 4, 5)),
    # Italic inside bold, and taken away from it.
    ("toggleItalic", "**a**", 2, 3, [], ("***a***", 3, 4)),
    ("toggleItalic", "***a***", 3, 4, [], ("**a**", 2, 3)),
    ("toggleItalic", "x「y」z", 1, 4, [], ("x<i>「y」</i>z", 4, 7)),
    ("toggleUnderline", "a b", 2, 3, [], ("a <u>b</u>", 5, 6)),
    ("toggleUnderline", "a <U>b</U>", 5, 6, [], ("a b", 2, 3)),
    ("toggleStrike", "a b", 2, 3, [], ("a ~~b~~", 4, 5)),
    ("toggleStrike", "x「y」z", 1, 4, [], ("x<s>「y」</s>z", 4, 7)),
    # Bold over several lines: each line's text after its marks, then taken away when every line has it.
    ("toggleBold", "- foo\n# bar \n\n> baz", 0, 18, [], ("- **foo**\n# **bar** \n\n> **baz**", 0, 31)),
    ("toggleBold", "- **foo**\n# **bar**\n\n> **baz**", 0, 29, [], ("- foo\n# bar\n\n> baz", 0, 18)),
    ("toggleBold", "- **foo**\n- bar", 0, 15, [], ("- **foo**\n- **bar**", 0, 19)),
    # Colors: given, replaced, taken away; a background nested in a text's color.
    ("setTextColor", "x red y", 2, 5, [RED_2], (f'x <span style="color: {RED_2}">red</span> y', 31, 34)),
    (
        "setTextColor",
        f'x <span style="color: {RED_2}">red</span> y',
        31,
        34,
        [BLUE_1],
        (f'x <span style="color: {BLUE_1}">red</span> y', 31, 34),
    ),
    ("setTextColor", f'x <span style="color: {RED_2}">red</span> y', 31, 34, [None], ("x red y", 2, 5)),
    ("setTextColor", "x red y", 2, 5, [None], None),
    (
        "setBackgroundColor",
        f'<span style="color: {RED_2}">x</span>',
        29,
        30,
        [BACKGROUND_RED_2],
        (f'<span style="color: {RED_2}"><span style="background-color: {BACKGROUND_RED_2}">x</span></span>', 69, 70),
    ),
    (
        "setTextColor",
        f'<span style="color: {RED_2}">a</span>\nb',
        0,
        39,
        [BLUE_1],
        (f'<span style="color: {BLUE_1}">a</span>\n<span style="color: {BLUE_1}">b</span>', 0, 75),
    ),
    # Headings: given, taken away when every line has that level, 標準.
    ("setHeading", "a\n\nb", 0, 4, [2], ("## a\n\n## b", 0, 10)),
    ("setHeading", "## a\n\n## b", 0, 10, [2], ("a\n\nb", 0, 4)),
    ("setHeading", "## a", 4, 4, [1], ("# a", 3, 3)),
    ("setHeading", "### a", 5, 5, [0], ("a", 1, 1)),
    # Lists: given (numbers counted at each indent), replaced, taken away.
    ("toggleList", "a\nb", 0, 3, ["bullet"], ("- a\n- b", 0, 7)),
    ("toggleList", "a\n  b\n  c\nd", 0, 11, ["number"], ("1. a\n  1. b\n  2. c\n2. d", 0, 23)),
    ("toggleList", "- a\n- b", 0, 7, ["task"], ("- [ ] a\n- [ ] b", 0, 15)),
    ("toggleList", "- [ ] a\n- [x] b", 0, 15, ["number"], ("1. a\n2. b", 0, 9)),
    ("toggleList", "- a\n* b", 0, 7, ["bullet"], ("a\nb", 0, 3)),
    ("toggleList", "1. a\n2. b", 0, 9, ["number"], ("a\nb", 0, 3)),
    ("toggleList", "- [ ] a", 7, 7, ["task"], ("a", 1, 1)),
    # Indent: by the width of the item before at the same indent (3 under `1. `), 2 outside a list; outdent.
    ("indentLines", "1. a\n1. b", 9, 9, [], ("1. a\n   1. b", 12, 12)),
    ("outdentLines", "1. a\n   1. b", 12, 12, [], ("1. a\n1. b", 9, 9)),
    ("indentLines", "a\nb", 3, 3, [], ("a\n  b", 5, 5)),
    ("outdentLines", "    a", 5, 5, [], ("  a", 3, 3)),
    ("outdentLines", "a", 1, 1, [], None),
    ("indentLines", "- a\n- b", 7, 7, [], ("- a\n  - b", 9, 9)),
    # Links: the selection's text, the URL in <> with spaces, `[` `]` escaped, the URL as text, no URL.
    ("insertLink", "see x", 4, 5, ["https://a.example/b c"], ("see [x](<https://a.example/b c>)", 32, 32)),
    ("insertLink", "see [x]", 4, 7, ["https://a.example"], ("see [\\[x\\]](https://a.example)", 30, 30)),
    ("insertLink", "see ", 4, 4, ["https://a.example"], ("see [https://a.example](https://a.example)", 42, 42)),
    ("insertLink", "see x", 4, 5, [" "], None),
    # Code: `` ` `` on one line, ``` lines around several (taken away when there).
    ("toggleCode", "a b c", 2, 3, [], ("a `b` c", 3, 4)),
    ("toggleCode", "a `b` c", 3, 4, [], ("a b c", 2, 3)),
    ("toggleCode", "a\nb", 0, 3, [], ("```\na\nb\n```", 0, 11)),
    ("toggleCode", "```\na\nb\n```", 4, 7, [], ("a\nb", 0, 3)),
    ("toggleCode", "```\na\nb\n```", 0, 11, [], ("a\nb", 0, 3)),
    # Quote: after the indent and before the list's marker, `>` on a blank line; taken away.
    ("toggleQuote", "a\n\n- b", 0, 6, [], ("> a\n>\n> - b", 0, 11)),
    ("toggleQuote", "> a\n>\n> - b", 0, 11, [], ("a\n\n- b", 0, 6)),
]

# Applies each case's function of formatting.js and returns [text, selectionFrom, selectionTo] or null.
APPLY = """async (cases) => {
  const formatting = await import('/static/js/formatting.js');
  return cases.map(([name, text, from, to, values]) => {
    const change = formatting[name](text, from, to, ...values);
    if (change === null) return null;
    const changed = text.slice(0, change.from) + change.insert + text.slice(change.to);
    return [changed, change.selectionFrom, change.selectionTo];
  });
}"""
# Whether each line given (text, from, to) is in a list's items (where Tab indents).
IN_LIST_ITEMS = """async (cases) => {
  const { inListItems } = await import('/static/js/formatting.js');
  return cases.map(([text, from, to]) => inListItems(text, from, to));
}"""
# The tops of the format bar's controls (its buttons and menus) and its scroll and client widths.
BAR_LAYOUT = """(bar) => ({
  tops: [...bar.children].filter((child) => child.matches('button, details')).map((child) => child.offsetTop),
  scrollWidth: bar.scrollWidth,
  clientWidth: bar.clientWidth,
})"""

# The color and opacity of each of the format bar's 15 controls (its buttons and its menus' <summary>), the color of
# an element in CanvasText beside the bar (the body's text color, in the same color scheme), the background of each
# separator, and that of an element in --muted beside the bar with the --border background (the separator's before).
BAR_COLORS = """(bar) => {
  const reference = document.createElement('span');
  bar.parentElement.append(reference);
  reference.style.color = 'CanvasText';
  const canvasText = getComputedStyle(reference).color;
  reference.style.color = 'var(--muted)';
  reference.style.background = 'var(--border)';
  const mutedBorder = getComputedStyle(reference).backgroundColor;
  reference.remove();
  const controls = [...bar.querySelectorAll(':scope > button, :scope > details > summary')].map((control) => {
    const style = getComputedStyle(control);
    return { label: control.getAttribute('aria-label'), color: style.color, opacity: style.opacity };
  });
  const separators = [...bar.querySelectorAll('.format-separator')].map((s) => getComputedStyle(s).backgroundColor);
  return { canvasText, controls, mutedBorder, separators };
}"""


def open_editing(page: Page, server: str) -> None:
    """Open task 1 in the detail panel, in the edit mode."""
    page.goto(server)
    page.locator('#queue li[data-id="1"] .issue-title').click()
    expect(page.locator("#detail-title")).to_contain_text(" #1")
    page.click("#detail-edit")
    expect(page.locator("#edit-body .cm-content")).to_be_visible()


def test_formatting_returns_the_text_and_selection_of_each_format(page: Page, server: str) -> None:
    """Each format wraps, replaces or takes away as formatting.js decides, and moves the selection with the text."""
    page.goto(server)
    results = page.evaluate(APPLY, [[name, text, start, end, values] for name, text, start, end, values, _ in CASES])
    failed = [
        (name, text, start, end, values, expected, actual)
        for (name, text, start, end, values, expected), actual in zip(CASES, results, strict=True)
        if (None if actual is None else tuple(actual)) != expected
    ]
    assert failed == []


def test_tab_indents_only_lines_that_are_all_list_items(page: Page, server: str) -> None:
    """The lines of the selection not blank (the cursor's line when empty) must all be list items."""
    page.goto(server)
    cases = [("- a\n- b", 7, 7), ("- a\nb", 0, 5), ("a", 1, 1), ("- a\n\n1. b", 0, 9), ("- a\n\n", 5, 5)]
    assert page.evaluate(IN_LIST_ITEMS, cases) == [True, False, False, True, False]


def test_the_format_bar_fits_its_buttons_in_one_row(page: Page, server: str, data: Path, now: datetime) -> None:
    """The 15 buttons and menus of the format bar are on one row within the panel's width."""
    add_task(data, NewTask(title="本文", kind="implement"), now)
    open_editing(page, server)

    layout = page.locator("#format-bar").evaluate(BAR_LAYOUT)
    assert len(layout["tops"]) == 15
    assert len(set(layout["tops"])) == 1
    assert layout["scrollWidth"] <= layout["clientWidth"]
    expect(page.locator("#format-bar .format-table")).to_be_visible()
    expect(page.locator("#format-bar .format-color .color-swatch")).to_have_count(44)


@pytest.mark.parametrize("scheme", ["light", "dark"])
def test_the_format_bar_draws_its_buttons_in_the_text_color(
    page: Page, server: str, data: Path, now: datetime, scheme: Literal["light", "dark"]
) -> None:
    """The 15 controls of the format bar of a task and of a note are in CanvasText, not faded as if disabled.

    The separators keep the --border of the bar's --muted.
    """
    add_task(data, NewTask(title="本文", kind="implement"), now)
    add_note(data, NewNote(title="定例"), now)
    page.emulate_media(color_scheme=scheme)
    open_editing(page, server)
    page.mouse.move(0, 0)
    task_colors = page.locator("#format-bar").evaluate(BAR_COLORS)

    page.goto(f"{server}#notes")
    page.locator('#note-list > li[data-id="1"]').click()
    page.click("#note-edit")
    expect(page.locator("#note-edit-body .cm-content")).to_be_visible()
    page.mouse.move(0, 0)
    note_colors = page.locator("#note-format-bar").evaluate(BAR_COLORS)

    for colors in (task_colors, note_colors):
        assert len(colors["controls"]) == 15
        expected = {"color": colors["canvasText"], "opacity": "1"}
        assert [c for c in colors["controls"] if {"color": c["color"], "opacity": c["opacity"]} != expected] == []
        assert colors["separators"] == [colors["mutedBorder"]] * 2


@pytest.mark.parametrize("menu", ["format-heading", "format-color", "format-background", "format-link", "format-more"])
def test_a_menu_of_the_format_bar_opens_within_the_panel(
    page: Page, server: str, data: Path, now: datetime, menu: str
) -> None:
    """A menu opened from the format bar does not pass the panel's sides (those at its right end open to the left)."""
    add_task(data, NewTask(title="本文", kind="implement"), now)
    open_editing(page, server)

    page.click(f"#format-bar .{menu} > summary")
    body = page.locator(f"#format-bar .{menu} > .menu-body").bounding_box()
    panel = page.locator("#detail").bounding_box()
    assert body is not None
    assert panel is not None
    assert panel["x"] <= body["x"]
    assert body["x"] + body["width"] <= panel["x"] + panel["width"]


@pytest.mark.parametrize(
    ("act", "formatted"),
    [
        pytest.param(lambda page: page.click('#format-bar [data-format="bold"]'), "abc **def** g", id="B"),
        pytest.param(lambda page: page.keyboard.press("ControlOrMeta+i"), "abc *def* g", id="Ctrl+I"),
        pytest.param(
            lambda page: (page.click("#format-bar .format-color > summary"), page.click('[aria-label="文字色: 赤 2"]')),
            f'abc <span style="color: {RED_2}">def</span> g',
            id="赤 2",
        ),
        pytest.param(
            lambda page: (
                page.click("#format-bar .format-link > summary"),
                page.fill("#format-bar .format-link input", "https://example.com"),
                page.click("#format-bar .format-link button"),
            ),
            "abc [def](https://example.com) g",
            id="リンク",
        ),
        pytest.param(
            lambda page: (
                page.keyboard.press("ControlOrMeta+k"),
                expect(page.locator("#format-bar .format-link input")).to_be_focused(),
                page.keyboard.insert_text("https://example.com"),
                page.keyboard.press("Enter"),
            ),
            "abc [def](https://example.com) g",
            id="Ctrl+K",
        ),
        pytest.param(
            lambda page: (page.click("#format-bar .format-more > summary"), page.click('#format-bar .format-more [data-format="quote"]')),
            "> abc def g",
            id="引用",
        ),
    ],
)
def test_a_format_changes_the_body_unsaved_and_undo_takes_it_back(
    page: Page,
    server: str,
    data: Path,
    now: datetime,
    expect_body: Callable[[str], None],
    select_body: Callable[[int, int], None],
    act: Callable[[Page], object],
    formatted: str,
) -> None:
    """A button or shortcut formats the selection in one edit: 保存 can be pressed, and Ctrl+Z takes it back at once."""
    add_task(data, NewTask(title="本文", kind="implement", body="abc def g"), now)
    open_editing(page, server)
    expect(page.locator("#edit-save")).to_be_disabled()

    select_body(4, 7)
    act(page)
    expect_body(formatted)
    expect(page.locator("#edit-form")).to_be_visible()
    expect(page.locator("#edit-save")).to_be_enabled()
    expect(page.locator("#edit-body .cm-content")).to_be_focused()

    page.keyboard.press("ControlOrMeta+z")
    expect_body("abc def g")


def test_tab_indents_a_list_item_and_moves_on_from_other_lines(
    page: Page,
    server: str,
    data: Path,
    now: datetime,
    expect_body: Callable[[str], None],
    fill_body: Callable[[str], None],
    put_body_cursor: Callable[[int], None],
) -> None:
    """On a list's item Tab and Shift+Tab indent and outdent it; on a sentence Tab moves to the next field."""
    add_task(data, NewTask(title="本文", kind="implement", body="- a\n- b"), now)
    open_editing(page, server)

    put_body_cursor(7)
    page.keyboard.press("Tab")
    expect_body("- a\n  - b")
    expect(page.locator("#edit-body .cm-content")).to_be_focused()
    page.keyboard.press("Shift+Tab")
    expect_body("- a\n- b")

    fill_body("文")
    put_body_cursor(1)
    page.keyboard.press("Tab")
    expect(page.locator("#edit-reason")).to_be_focused()
    expect_body("文")


def test_the_font_size_chosen_is_kept_and_a_bad_one_is_small(
    page: Page, server: str, data: Path, now: datetime, style: Callable[[Locator, str], str]
) -> None:
    """小・中・大 make the editor's text 13, 15, and 17px; 大 is kept on a reload; the body shown keeps its size."""
    add_task(data, NewTask(title="本文", kind="implement", body="# 見出し\n\n本文"), now)
    open_editing(page, server)
    assert style(page.locator("#edit-body .cm-content"), "fontSize") == "13px"
    page.click("#edit-cancel")
    shown = style(page.locator("#detail-body p"), "fontSize")
    page.click("#detail-edit")

    page.click("#format-bar .format-more > summary")
    page.click('#format-bar .format-more [data-font-size="medium"]')
    assert style(page.locator("#edit-body .cm-content"), "fontSize") == "15px"
    page.click("#format-bar .format-more > summary")
    page.click('#format-bar .format-more [data-font-size="large"]')
    assert style(page.locator("#edit-body .cm-content"), "fontSize") == "17px"
    page.click("#format-bar .format-more > summary")
    expect(page.locator('#format-bar .format-more [data-font-size="large"]')).to_have_attribute("aria-pressed", "true")
    expect(page.locator('#format-bar .format-more [data-font-size="small"]')).to_have_attribute("aria-pressed", "false")
    page.keyboard.press("Escape")

    page.reload()
    open_editing(page, server)
    assert style(page.locator("#edit-body .cm-content"), "fontSize") == "17px"
    page.click("#edit-cancel")
    assert style(page.locator("#detail-body p"), "fontSize") == shown

    page.evaluate("localStorage.setItem('worqueue.bodyFontSize', 'x')")
    page.reload()
    open_editing(page, server)
    assert style(page.locator("#edit-body .cm-content"), "fontSize") == "13px"
