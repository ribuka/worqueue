"""E2E tests of the body field's editor (bodyeditor.js) and its live preview (livepreview.js).

The editor holds the body's text and changes nothing not edited; on the lines without the cursor, the marks and the
formats' tags are hidden and their text shown in its format.
"""

from collections.abc import Callable
from datetime import datetime
from pathlib import Path

import pytest
from playwright.sync_api import Locator, Page, expect

from worqueue.store.ops import NewTask, add_task

pytestmark = pytest.mark.e2e

# A body of the kinds of writing the editor must keep as written (#112's sample.md): lists of `-`, `*` and `+`, `1)`,
# nesting by 2, 3 and 4 spaces, a task list, an alert, a table with columns not aligned and `<br>`, `~~~`, `_a_`,
# `\*`, a color's span, `<u>`, and `**` after a punctuation mark.
WRITTEN = """# 手順

- ハイフン
* 星
+ 足す

1) 一つ目
2) 二つ目

- 親
  - 字下げ 2
     - 字下げ 3
         - 字下げ 4

- [ ] やること
- [x] 済んだこと

> [!NOTE]
> 気をつけること

| 項目 | 担当|
|---|:-:|
| 設計書 | 佐藤<br>鈴木 |

~~~
code
~~~

_斜体_ と \\*星\\* と <span style="color: #cc3336">赤</span> と <u>下線</u>

**「重要」**です"""
# The line of WRITTEN that the test edits.
EDITED_LINE = WRITTEN.split("\n").index("**「重要」**です")

# The computed style of an element: `[property]` of getComputedStyle.
STYLE = "(element, property) => getComputedStyle(element)[property]"
# The rgb of 赤 2 of the text's palette in the light scheme (#cc3336).
RED_2 = "rgb(204, 51, 54)"


def open_editing(page: Page, server: str) -> None:
    """Open task 1 in the detail panel, in the edit mode."""
    page.goto(server)
    page.locator('#queue li[data-id="1"] .issue-title').click()
    expect(page.locator("#detail-title")).to_contain_text(" #1")
    page.click("#detail-edit")
    expect(page.locator("#edit-body .cm-content")).to_be_visible()


def line(page: Page, index: int) -> Locator:
    """Return the editor's line at ``index`` (from 0)."""
    return page.locator("#edit-body .cm-line").nth(index)


def style(element: Locator, prop: str) -> str:
    """Return the computed value of the CSS property ``prop`` (in camelCase) of ``element``."""
    return element.evaluate(STYLE, prop)


def offset_of_line(text: str, index: int) -> int:
    """Return the offset in ``text`` of the start of its line at ``index``."""
    return sum(len(line) + 1 for line in text.split("\n")[:index])


def test_opening_changes_nothing_and_an_edit_changes_only_its_line(
    page: Page,
    server: str,
    data: Path,
    now: datetime,
    put_body_cursor: Callable[[int], None],
    expect_body: Callable[[str], None],
) -> None:
    """Opened as it is, the body is unsaved in nothing; one character typed changes only its line once saved."""
    add_task(data, NewTask(title="本文", kind="implement", body=WRITTEN), now)
    open_editing(page, server)
    before = page.request.get(f"{server}api/tasks/1").json()["body"]

    expect(page.locator("#edit-save")).to_be_disabled()
    expect_body(before)

    put_body_cursor(offset_of_line(before, EDITED_LINE + 1) - 1)
    page.keyboard.type("！")
    expect(page.locator("#edit-save")).to_be_enabled()
    page.click("#edit-save")
    expect(page.locator("#detail-view")).to_be_visible()

    after = page.request.get(f"{server}api/tasks/1").json()["body"]
    changed = [
        (i, old, new) for i, (old, new) in enumerate(zip(before.split("\n"), after.split("\n"), strict=True)) if old != new
    ]
    assert changed == [(EDITED_LINE, "**「重要」**です", "**「重要」**です！")]


FORMATTED = """**太字**

<u>下線</u>

<span style="color: #cc3336">赤</span>

# 見出し

最後の行"""
# The text each formatted line of FORMATTED shows without the cursor.
SHOWN = {0: "太字", 2: "下線", 4: "赤", 6: "見出し"}


def test_a_line_without_the_cursor_shows_its_formats_and_hides_their_marks(
    page: Page,
    server: str,
    data: Path,
    now: datetime,
    put_body_cursor: Callable[[int], None],
    body_text: Callable[[], str],
) -> None:
    """Without the cursor, `**`, the tags and `# ` are hidden and the text is bold, underlined, red and larger."""
    add_task(data, NewTask(title="書式", kind="implement", body=FORMATTED), now)
    open_editing(page, server)
    put_body_cursor(len(FORMATTED))

    for index, shown in SHOWN.items():
        expect(line(page, index)).to_have_text(shown)
    assert style(line(page, 0).locator(".cm-md-strong"), "fontWeight") == "700"
    assert style(line(page, 2).locator(".cm-md-underline"), "textDecorationLine") == "underline"
    assert style(line(page, 4).locator("span[style]"), "color") == RED_2
    assert float(style(line(page, 6), "fontSize").removesuffix("px")) > float(
        style(line(page, 8), "fontSize").removesuffix("px")
    )
    assert style(line(page, 6), "fontWeight") == "600"
    assert body_text() == FORMATTED


@pytest.mark.parametrize(
    ("index", "written"),
    [(0, "**太字**"), (2, "<u>下線</u>"), (4, '<span style="color: #cc3336">赤</span>'), (6, "# 見出し")],
    ids=["bold", "underline", "color", "heading"],
)
def test_the_line_with_the_cursor_shows_its_marks(
    page: Page,
    server: str,
    data: Path,
    now: datetime,
    put_body_cursor: Callable[[int], None],
    body_text: Callable[[], str],
    index: int,
    written: str,
) -> None:
    """With the cursor on it, a line shows its marks and tags as written; the other lines keep their formats."""
    add_task(data, NewTask(title="書式", kind="implement", body=FORMATTED), now)
    open_editing(page, server)
    put_body_cursor(offset_of_line(FORMATTED, index) + 1)

    expect(line(page, index)).to_have_text(written)
    other = 2 if index == 0 else 0
    expect(line(page, other)).to_have_text(SHOWN[other])
    assert body_text() == FORMATTED


def test_a_color_not_in_the_palette_and_a_tag_not_paired_stay_text(
    page: Page, server: str, data: Path, now: datetime, put_body_cursor: Callable[[int], None]
) -> None:
    """A span of a color not in the palette and a tag without its closing tag show as written, as the body shown."""
    text = '<span style="color: #123456">x</span>\n\n<u>a\n\n最後の行'
    add_task(data, NewTask(title="書式", kind="implement", body=text), now)
    open_editing(page, server)
    put_body_cursor(len(text))

    expect(line(page, 0)).to_have_text('<span style="color: #123456">x</span>')
    expect(line(page, 2)).to_have_text("<u>a")


def test_a_tag_alone_on_its_line_is_paired_in_its_paragraph(
    page: Page, server: str, data: Path, now: datetime, put_body_cursor: Callable[[int], None]
) -> None:
    """Tags alone on their lines are in their paragraph, as the server reads them (no HTML block): hidden, in format."""
    text = "<u>\n下線\n</u>\n\n最後の行"
    add_task(data, NewTask(title="書式", kind="implement", body=text), now)
    open_editing(page, server)
    put_body_cursor(len(text))

    expect(line(page, 0)).to_have_text("")
    expect(line(page, 1)).to_have_text("下線")
    assert style(line(page, 1).locator(".cm-md-underline"), "textDecorationLine") == "underline"
    expect(line(page, 2)).to_have_text("")


def test_the_checkbox_of_a_task_list_item_toggles_its_mark(
    page: Page,
    server: str,
    data: Path,
    now: datetime,
    put_body_cursor: Callable[[int], None],
    expect_body: Callable[[str], None],
) -> None:
    """The checkbox of `[ ]` puts `[x]` in the text, unsaved; Ctrl+Z takes it back."""
    text = "- [ ] a\n\n最後の行"
    add_task(data, NewTask(title="チェック", kind="implement", body=text), now)
    open_editing(page, server)
    put_body_cursor(len(text))
    expect(page.locator("#edit-save")).to_be_disabled()

    page.locator("#edit-body .cm-md-checkbox").click()

    expect_body("- [x] a\n\n最後の行")
    expect(page.locator("#edit-body .cm-md-checkbox")).to_be_checked()
    expect(page.locator("#edit-save")).to_be_enabled()
    page.keyboard.press("ControlOrMeta+z")
    expect_body("- [ ] a\n\n最後の行")
