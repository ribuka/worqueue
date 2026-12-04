"""E2E tests of the paste with formats into the body field (richpaste.js): htmlToMarkdown, and the editor's paste.

htmlToMarkdown is checked in the page, imported by ``page.evaluate`` (as formatting.js in ``test_body_format.py``),
without a JS test runner. Pastes are synthetic ``ClipboardEvent("paste")`` events with a ``DataTransfer`` made in the
page, dispatched on the editable element of the body field's editor; they do not go through the OS's clipboard.
"""

import base64
import re
from collections.abc import Callable
from datetime import datetime
from pathlib import Path

import pytest
from playwright.sync_api import Page, expect

from worqueue.store.ops import NewTask, add_task

pytestmark = pytest.mark.e2e

# The palette's colors that the colors of the cases are nearest to: the text color 赤 2 and the background 黄 2.
RED_2 = "#cc3336"
BACKGROUND_YELLOW_2 = "#f0e2ad"
RED = "color: rgb(200, 30, 30)"

# Each case: the HTML, and the Markdown expected.
CASES: list[tuple[str, str]] = [
    # Lists three deep, bullets and numbers mixed: one space after each marker, indented by the marker's width.
    (
        (
            "<ul><li>一<ul><li>二<ol><li>三</li><li>四</li></ol></li></ul></li><li>五</li></ul>"
            "<ol start='3'><li>六<ul><li>七</li></ul></li></ol>"
        ),
        "- 一\n  - 二\n    1. 三\n    2. 四\n- 五\n\n3. 六\n   - 七",
    ),
    # Bold and italic by their tags and styles; a bold tag of normal weight is not bold.
    (
        (
            "<b>b</b>、<strong>s</strong>、<span style='font-weight: 700'>w</span>、"
            "<b style='font-weight: normal'>n</b>、<i>i</i>、<span style='font-style: italic'>fi</span>"
        ),
        "**b**、**s**、**w**、n、*i*、*fi*",
    ),
    # Strikethrough and underline by their tags and styles; the same formats side by side are one.
    (
        (
            "<s>s</s> <del>d</del> <span style='text-decoration: line-through'>l</span> "
            "<u>u</u> <span style='text-decoration-line: underline'>ul</span>"
        ),
        "~~s d l~~ <u>u ul</u>",
    ),
    # Colors made the nearest of the palette; black, white (chroma below 0.04) and a light highlight have none.
    (
        (
            f"<span style='{RED}'>赤</span> <span style='background-color: #ffff00'>黄</span> "
            "<span style='color: #000'>黒</span> <span style='background-color: white'>白</span> "
            "<span style='background: rgba(255, 0, 0, 0.3)'>薄</span>"
        ),
        f'<span style="color: {RED_2}">赤</span> <span style="background-color: {BACKGROUND_YELLOW_2}">黄</span> 黒 白 薄',
    ),
    # A color over two lines is closed at the end of each line; formats nest in their order.
    (
        f"<p><span style='{RED}'>一行目<br>二行目</span></p>",
        f'<span style="color: {RED_2}">一行目</span>  \n<span style="color: {RED_2}">二行目</span>',
    ),
    (
        (
            "<p><a href='https://example.com/'><span style='background-color: #ffff00'><i><s>"
            f"<b style='{RED}'>"
            "全部</b></s></i></span></a></p>"
        ),
        (
            f'[<span style="background-color: {BACKGROUND_YELLOW_2}">'
            f'<span style="color: {RED_2}">~~***全部***~~</span></span>](https://example.com/)'
        ),
    ),
    # Underline between a color and strikethrough, and not inside a link (a link's own underline).
    (
        f"<p><s style='{RED}'><u>線</u></s> <a href='https://example.com/'><u>リンク</u></a></p>",
        f'<span style="color: {RED_2}"><u>~~線~~</u></span> [リンク](https://example.com/)',
    ),
    # Bold where `**` would not be read (just outside a symbol before a letter) is a tag; spaces go outside the marks.
    ("<p>これは<b>「重要」</b>です</p>", "これは<b>「重要」</b>です"),
    ("<p><b>a </b>b <b> c <i>d</i></b></p>", "**a** b **c *d***"),
    # Links of other schemes are their text; images are left out.
    (
        (
            "<p><a href='javascript:alert(1)'>危ない</a> <a href='https://example.com/a(b)'>安全</a>"
            "<a href='mailto:a@example.com'>メール</a><img src='x.png' alt='図'></p>"
        ),
        "危ない [安全](https://example.com/a%28b%29)[メール](mailto:a@example.com)",
    ),
    # A table without a heading row: its first row is the heading; a line break and `|` in a cell.
    (
        "<table><tr><td>a<br>b</td><td>c|d</td></tr><tr><td>1</td><td>2</td></tr></table>",
        "| a<br>b | c\\|d |\n| --- | --- |\n| 1 | 2 |",
    ),
    # A code block from `pre` (with `code` or not), inline code outside it.
    (
        "<pre>x = 1\n  y</pre><pre><code class='language-py'>print(1)</code></pre><p>use <code>x</code></p>",
        "```\nx = 1\n  y\n```\n\n```py\nprint(1)\n```\n\nuse `x`",
    ),
    # Scripts, styles and comments are left out; a tag written in the text is escaped.
    (
        (
            "<html><head><meta charset='utf-8'><style>p {}</style></head><body><!--StartFragment-->"
            "<script>alert(1)</script><p>&lt;u&gt;text&lt;/u&gt; *a*</p><!--EndFragment--></body></html>"
        ),
        "\\<u>text\\</u> \\*a\\*",
    ),
    # Headings and quotes; nothing but blanks is empty.
    ("<h2>見出し</h2><blockquote><p>引用 <b>太字</b></p></blockquote>", "## 見出し\n\n> 引用 **太字**"),
    ("<p> </p><img src='x.png'>", ""),
]

CONVERT = """async (cases) => {
  const { htmlToMarkdown } = await import('/static/js/richpaste.js');
  return cases.map((html) => htmlToMarkdown(html));
}"""
# Cancels the pastes the browser makes from the trusted keys before the editor sees them: they would use the flag of
# Ctrl+Shift+V before the paste dispatched, and put what an earlier test left in the browser's clipboard.
STOP_TRUSTED_PASTES = """() => document.addEventListener("paste", (event) => {
  if (!event.isTrusted) return;
  event.stopImmediatePropagation();
  event.preventDefault();
}, true)"""
# Writes to the clipboard the HTML and the plain text given.
WRITE_CLIPBOARD = """async ([html, text]) => navigator.clipboard.write([new ClipboardItem({
  "text/html": new Blob([html], { type: "text/html" }),
  "text/plain": new Blob([text], { type: "text/plain" }),
})])"""
# Dispatches on the element a paste of `data` ({type: text}) and of the files described ([{name, type, base64}]);
# returns whether the event was canceled.
PASTE = """(element, [data, files]) => {
  const transfer = new DataTransfer();
  for (const file of files) {
    const content = Uint8Array.from(atob(file.base64), (c) => c.charCodeAt(0));
    transfer.items.add(new File([content], file.name, { type: file.type }));
  }
  for (const [type, text] of Object.entries(data)) transfer.setData(type, text);
  const event = new ClipboardEvent("paste", { bubbles: true, cancelable: true, clipboardData: transfer });
  element.dispatchEvent(event);
  return event.defaultPrevented;
}"""

HTML = "<p><b>太字</b>と<i>斜体</i></p>"
PLAIN = "太字と斜体"


@pytest.fixture
def task(data: Path, now: datetime) -> None:
    """Create task 1, with the body ``前後``."""
    add_task(data, NewTask(title="貼り付け", kind="implement", body="前後"), now)


def open_editing(page: Page, server: str) -> None:
    """Open task 1 in the detail panel, in the edit mode."""
    page.goto(server)
    page.locator('#queue li[data-id="1"] .issue-title').click()
    expect(page.locator("#detail-title")).to_contain_text(" #1")
    page.click("#detail-edit")
    expect(page.locator("#edit-body .cm-content")).to_be_visible()


def paste(page: Page, data: dict[str, str], files: list[dict] | None = None) -> bool:
    """Paste ``data`` and ``files`` on the body field; return whether the paste was canceled."""
    return page.locator("#edit-body .cm-content").evaluate(PASTE, [data, files or []])


def test_html_is_made_markdown_with_the_formats_of_the_body(page: Page, server: str) -> None:
    """The function htmlToMarkdown writes each case's blocks and formats as the body holds them."""
    page.goto(server)
    assert page.evaluate(CONVERT, [html for html, _ in CASES]) == [markdown for _, markdown in CASES]


def test_a_paste_of_html_puts_its_markdown_in_one_edit(
    page: Page, server: str, task: None, put_body_cursor: Callable[[int], None], expect_body: Callable[[str], None]
) -> None:
    """A paste with HTML puts its Markdown at the cursor: 保存 can be pressed, and Ctrl+Z takes it back."""
    open_editing(page, server)
    put_body_cursor(1)

    assert paste(page, {"text/html": HTML, "text/plain": PLAIN}) is True

    expect_body("前**太字**と*斜体*後")
    expect(page.locator("#edit-save")).to_be_enabled()
    page.keyboard.press("ControlOrMeta+z")
    expect_body("前後")


def test_ctrl_shift_v_leaves_the_paste_to_the_editor(
    page: Page, server: str, task: None, put_body_cursor: Callable[[int], None], expect_body: Callable[[str], None]
) -> None:
    """After Ctrl+Shift+V the paste is the editor's: its plain text. The flag is used once.

    The editor's paste (CodeMirror's) puts the event's ``text/plain`` itself, so a synthetic paste shows it.
    """
    open_editing(page, server)
    put_body_cursor(1)
    page.evaluate(STOP_TRUSTED_PASTES)

    page.keyboard.down("Control")
    page.keyboard.down("Shift")
    page.keyboard.down("V")
    paste(page, {"text/html": HTML, "text/plain": PLAIN})
    page.keyboard.up("V")
    page.keyboard.up("Shift")
    page.keyboard.up("Control")

    expect_body(f"前{PLAIN}後")
    paste(page, {"text/html": HTML, "text/plain": PLAIN})
    expect_body(f"前{PLAIN}**太字**と*斜体*後")


def test_a_paste_with_an_image_puts_only_the_image(
    page: Page,
    server: str,
    task: None,
    image_contents: dict[str, bytes],
    put_body_cursor: Callable[[int], None],
    expect_body: Callable[[str], None],
) -> None:
    """A paste with an image and HTML puts the image alone, as before."""
    open_editing(page, server)
    put_body_cursor(2)
    png = {"name": "image.png", "type": "image/png", "base64": base64.b64encode(image_contents["png"]).decode()}

    assert paste(page, {"text/html": HTML, "text/plain": PLAIN}, [png]) is True

    expect_body("前後![](pending-image:1)")
    expect(page.locator("#edit-save")).to_have_class(re.compile(r"\bdirty\b"))


def test_the_keys_paste_from_the_browsers_clipboard(
    page: Page, server: str, task: None, put_body_cursor: Callable[[int], None], expect_body: Callable[[str], None]
) -> None:
    """Ctrl+V pastes the HTML written to the clipboard as Markdown, Ctrl+Shift+V its plain text.

    The clipboard is the browser's (written by ``navigator.clipboard.write``), not the OS's.
    """
    page.context.grant_permissions(["clipboard-read", "clipboard-write"])
    open_editing(page, server)
    put_body_cursor(1)
    page.evaluate(WRITE_CLIPBOARD, [HTML, PLAIN])

    page.keyboard.press("ControlOrMeta+Shift+V")
    expect_body(f"前{PLAIN}後")
    page.keyboard.press("ControlOrMeta+V")
    expect_body(f"前{PLAIN}**太字**と*斜体*後")
