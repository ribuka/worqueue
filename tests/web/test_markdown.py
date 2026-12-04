"""Tests of turning a task's Markdown into HTML, and of finding its tables."""

import json
import re

import pytest

from worqueue.web.markdown import TableRange, render_markdown, table_ranges
from worqueue.web.palette import PALETTE

# A paragraph, a table right after it (with a row without ``|``), and a table in a list.
TABLES = "メモ\n| a | b |\n| --- | --- |\n| 1 | 2 |\n続き\n\n- 項目\n\n  | c |\n  | - |\n"


def test_a_top_level_table_has_its_lines_when_checkable() -> None:
    """With ``checkable``, a top-level table has its lines in the text; a table in a list has none."""
    html = render_markdown(TABLES, checkable=True)

    assert re.findall(r"<table[^>]*>", html) == ['<table data-line-start="1" data-line-end="5">', "<table>"]


def test_a_table_has_no_lines_unless_checkable() -> None:
    """The tables of the history have no lines: the table dialog opens only those of the body."""
    assert "data-line" not in render_markdown(TABLES)


def test_the_tables_are_found_as_they_are_shown() -> None:
    """``table_ranges`` gives every table's lines as markdown-it-py reads them, and whether it is nested."""
    assert table_ranges(TABLES) == [TableRange(1, 5, nested=False), TableRange(8, 10, nested=True)]


def test_a_text_without_tables_has_no_ranges() -> None:
    """A text without tables has none."""
    assert table_ranges("本文\n\n- a") == []


@pytest.mark.parametrize("checkable", [True, False])
@pytest.mark.parametrize("mark", ["<br>", "<BR/>", "<br />"])
def test_a_br_in_a_cell_is_a_line_break(mark: str, checkable: bool) -> None:
    """``<br>`` (any case, with or without the slash) in a table's cell is a line break, in the body and the history."""
    html = render_markdown(f"| a |\n| - |\n| ・x{mark}・y |", checkable=checkable)

    assert "<td>・x<br />\n・y</td>" in html


@pytest.mark.parametrize(
    ("text", "html"),
    [
        ("a<br>b", "<p>a&lt;br&gt;b</p>"),
        ("| a |\n| - |\n| `x<br>` |", "<td><code>x&lt;br&gt;</code></td>"),
        ('| a |\n| - |\n| <b class="x">x</b> |', "<td>&lt;b class=&quot;x&quot;&gt;x&lt;/b&gt;</td>"),
    ],
    ids=["outside-a-table", "in-code", "other-html"],
)
def test_other_html_stays_text(text: str, html: str) -> None:
    """``<br>`` outside a table or in code, and any other HTML in a cell, are shown as text."""
    assert html in render_markdown(text)


@pytest.mark.parametrize(
    ("text", "html"),
    [
        ("# 見出し", "<h1>見出し</h1>"),
        ("- a", "<li>a</li>"),
        ("| a |\n| - |\n| b |", "<table>"),
        ("~~x~~", "<s>x</s>"),
        ("`code`", "<code>code</code>"),
        ("```\nprint(1)\n```", "<pre><code>print(1)\n</code></pre>"),
    ],
    ids=["heading", "list", "table", "strikethrough", "code", "code-block"],
)
def test_markdown_becomes_html(text: str, html: str) -> None:
    """Headings, lists, tables, strikethrough, and code become their HTML."""
    assert html in render_markdown(text)


def test_raw_html_is_escaped() -> None:
    """Raw HTML is shown as text, not as tags."""
    html = render_markdown("<script>alert(1)</script>")

    assert "&lt;script&gt;" in html
    assert "<script>" not in html


def test_a_script_url_is_not_a_link() -> None:
    """A ``javascript:`` URL does not become a link."""
    html = render_markdown("[x](javascript:alert(1))")

    assert "href" not in html
    assert "<a" not in html


@pytest.mark.parametrize("text", ["[x](https://example.com)", "<https://example.com>"], ids=["inline", "autolink"])
def test_a_link_opens_in_a_new_tab(text: str) -> None:
    """Every link opens in a new tab, without the opener."""
    html = render_markdown(text)

    assert '<a href="https://example.com" target="_blank" rel="noopener noreferrer">' in html


def test_a_bare_url_is_not_a_link() -> None:
    """A URL alone is text: linkify is off."""
    assert "<a" not in render_markdown("https://example.com")


def test_empty_text_is_empty_html() -> None:
    """Empty Markdown gives empty HTML."""
    assert render_markdown("") == ""


def test_a_newline_in_a_paragraph_is_a_line_break() -> None:
    """A single newline breaks the line, as in GitHub's issues."""
    assert render_markdown("一行目\n二行目") == "<p>一行目<br />\n二行目</p>\n"


def checkboxes(html: str) -> list[str]:
    """Return the ``<input>`` tags of ``html``."""
    return re.findall(r"<input [^>]*>", html)


def test_a_task_list_has_checkboxes_with_github_classes() -> None:
    """``[ ]`` is an unchecked box, ``[x]`` and ``[X]`` checked ones, and the marks are gone."""
    html = render_markdown("- [ ] a\n- [x] b\n- [X] c")

    assert '<ul class="contains-task-list">' in html
    assert html.count('<li class="task-list-item">') == 3
    boxes = checkboxes(html)
    assert len(boxes) == 3
    assert all('type="checkbox"' in box and 'class="task-list-item-checkbox"' in box for box in boxes)
    assert ["checked" in box for box in boxes] == [False, True, True]
    assert "[ ]" not in html
    assert "[x]" not in html
    assert "[X]" not in html


@pytest.mark.parametrize(
    ("text", "item"),
    [
        ("1. [ ] a", '<ol class="contains-task-list">\n<li class="task-list-item">'),
        ("1) [ ] a", '<ol class="contains-task-list">\n<li class="task-list-item">'),
        ("* [ ] a", '<ul class="contains-task-list">\n<li class="task-list-item">'),
        ("- a\n  - [ ] b", '<ul class="contains-task-list">\n<li class="task-list-item">'),
        ("> - [ ] a", '<blockquote>\n<ul class="contains-task-list">\n<li class="task-list-item">'),
        ("- [ ]\ta", '<ul class="contains-task-list">\n<li class="task-list-item">'),
    ],
    ids=["ordered", "ordered-paren", "asterisk", "nested", "in-a-quote", "tab"],
)
def test_task_list_items_are_found_in_any_list(text: str, item: str) -> None:
    """Items of ordered lists, nested lists, and lists in a quote are task list items too."""
    html = render_markdown(text)

    assert item in html
    assert len(checkboxes(html)) == 1


def test_the_text_after_the_mark_is_markdown() -> None:
    """What follows the checkbox is converted as Markdown."""
    html = render_markdown("- [ ] **太字**")

    assert re.search(r'<li class="task-list-item"><input [^>]*> <strong>太字</strong></li>', html)


def test_a_list_may_mix_task_items_and_others() -> None:
    """An item without the mark stays a plain item in a task list."""
    html = render_markdown("- [ ] a\n- b")

    assert '<ul class="contains-task-list">' in html
    assert "<li>b</li>" in html


@pytest.mark.parametrize(
    ("text", "html"),
    [
        ("- [ ]", "<li>[ ]</li>"),
        ("- [ ]a", "<li>[ ]a</li>"),
        ("- [-] a", "<li>[-] a</li>"),
        ("- a [ ] b", "<li>a [ ] b</li>"),
        ("```\n- [ ] a\n```", "<pre><code>- [ ] a\n</code></pre>"),
        ("[ ] a", "<p>[ ] a</p>"),
    ],
    ids=["no-text", "no-space", "other-mark", "not-first", "code-block", "not-a-list"],
)
def test_other_brackets_are_not_task_list_items(text: str, html: str) -> None:
    """A mark without text, space, or list, another mark, a mark later in the item, and code stay as text."""
    rendered = render_markdown(text)

    assert html in rendered
    assert "<input" not in rendered
    assert "task-list" not in rendered


def test_checkboxes_are_disabled_unless_checkable() -> None:
    """By default a checkbox is disabled and has no ``data-line``."""
    (box,) = checkboxes(render_markdown("- [ ] a"))

    assert "disabled" in box
    assert "data-line" not in box


@pytest.mark.parametrize(
    ("text", "lines"),
    [
        ("本文\n\n- [ ] a", ["2"]),
        ("- [ ] a\n- [x] b", ["0", "1"]),
        ("前\n\n> 引用\n>\n> - [ ] a", ["4"]),
        ("- a\n  - [ ] b\n\n1. [ ] c", ["1", "3"]),
    ],
    ids=["after-a-paragraph", "two-items", "in-a-quote", "nested-and-ordered"],
)
def test_checkable_checkboxes_have_the_line_of_their_item(text: str, lines: list[str]) -> None:
    """With ``checkable``, a checkbox is enabled and ``data-line`` is the index of its line in ``text``."""
    html = render_markdown(text, checkable=True)

    assert re.findall(r'data-line="(\d+)"', html) == lines
    assert len(checkboxes(html)) == len(lines)
    assert "disabled" not in html



@pytest.mark.parametrize(
    ("mark", "kind", "title"),
    [
        ("NOTE", "note", "Note"),
        ("TIP", "tip", "Tip"),
        ("IMPORTANT", "important", "Important"),
        ("WARNING", "warning", "Warning"),
        ("CAUTION", "caution", "Caution"),
        ("note", "note", "Note"),
    ],
    ids=["note", "tip", "important", "warning", "caution", "lowercase"],
)
def test_an_alert_is_a_div_with_a_title_and_an_icon(mark: str, kind: str, title: str) -> None:
    """A quote that starts with ``[!<kind>]`` alone on its line is GitHub's alert, without the mark."""
    html = render_markdown(f"> [!{mark}]\n> 中身")

    assert re.fullmatch(
        rf'<div class="markdown-alert markdown-alert-{kind}">\n'
        rf'<p class="markdown-alert-title"><svg class="markdown-alert-icon" [^>]*>.*</svg>{title}</p>\n'
        r"<p>中身</p>\n</div>\n",
        html,
    )
    assert "[!" not in html


def test_the_line_of_the_mark_alone_in_its_paragraph_goes_with_its_paragraph() -> None:
    """``> [!NOTE]`` then an empty line in the quote leaves no empty paragraph; the blocks after are converted."""
    html = render_markdown("> [!NOTE]  \n>\n> 文\n>\n> - a")

    assert re.fullmatch(
        r'<div class="markdown-alert markdown-alert-note">\n<p class="markdown-alert-title">.*</p>\n'
        r"<p>文</p>\n<ul>\n<li>a</li>\n</ul>\n</div>\n",
        html,
    )


@pytest.mark.parametrize(
    "text",
    ["> [!NOTE] 文", "> [!NOTE]", "> [!INFO]\n> 文", "- > [!NOTE]\n  > 文", "> > [!NOTE]\n> > 文"],
    ids=["text-on-the-line", "nothing-after", "other-kind", "in-a-list", "in-a-quote"],
)
def test_other_quotes_are_not_alerts(text: str) -> None:
    """A mark with text after it, without content, of another kind, or not at the top level leaves a quote."""
    html = render_markdown(text)

    assert "<blockquote>" in html
    assert "[!" in html
    assert "markdown-alert" not in html


@pytest.mark.parametrize("checkable", [False, True])
@pytest.mark.parametrize(
    ("text", "html"),
    [
        ("![a](../images/20261202T153012.png)", '<p><img src="/api/images/20261202T153012.png" alt="a" /></p>\n'),
        ("![a](../images/x.png)", '<p><img src="../images/x.png" alt="a" /></p>\n'),
        ("![a](https://example.com/x.png)", '<p><img src="https://example.com/x.png" alt="a" /></p>\n'),
    ],
    ids=["saved-image", "other-name", "web"],
)
def test_only_an_image_of_data_images_is_shown_from_the_api(text: str, html: str, checkable: bool) -> None:
    """``../images/<name>`` with a name of a saved image becomes ``/api/images/<name>``; other images stay as they are."""
    assert render_markdown(text, checkable=checkable) == html


RED_2 = "light-dark(#cc3336, #f47b74)"


@pytest.mark.parametrize(
    ("text", "html"),
    [
        ("a <u>b</u> c", "<p>a <u>b</u> c</p>\n"),
        ("<b>「重要」</b>です", "<p><strong>「重要」</strong>です</p>\n"),
        ("<i>a</i>", "<p><em>a</em></p>\n"),
        ("<s>a</s>", "<p><s>a</s></p>\n"),
        ('<span style="color: #cc3336">a</span>', f'<p><span style="color: {RED_2}">a</span></p>\n'),
        (
            '<span style="background-color: #ffd6d2">a</span>',
            '<p><span style="background-color: light-dark(#ffd6d2, #4d2623)">a</span></p>\n',
        ),
        ('<SPAN STYLE="COLOR:#CC3336;">a</SPAN>', f'<p><span style="color: {RED_2}">a</span></p>\n'),
        (
            '**<span style="color: #cc3336">a</span>**',
            f'<p><strong><span style="color: {RED_2}">a</span></strong></p>\n',
        ),
        ("| a |\n| - |\n| <u>b</u> |", "<td><u>b</u></td>"),
        ("# <u>a</u>", "<h1><u>a</u></h1>\n"),
        ("<U><b>a</b></U>", "<p><u><strong>a</strong></u></p>\n"),
        ("<u>a\nb</u>", "<p><u>a<br />\nb</u></p>\n"),
        ("<u>**a</u>**", "<p><u><strong>a</u></strong></p>\n"),
        ("[<u>a</u>](https://example.com)", 'rel="noopener noreferrer"><u>a</u></a>'),
    ],
    ids=[
        "underline",
        "bold-outside-the-marks",
        "italic",
        "strikethrough",
        "text-color",
        "background-color",
        "uppercase-and-semicolon",
        "color-in-bold",
        "in-a-cell",
        "in-a-heading",
        "nested",
        "over-a-line-break",
        "crossing-emphasis",
        "in-a-link",
    ],
)
def test_a_paired_format_tag_is_shown_as_its_html(text: str, html: str) -> None:
    """``<u>``, ``<b>``, ``<i>``, ``<s>`` and the palette's colors paired in one inline text are shown formatted."""
    assert html in render_markdown(text)


@pytest.mark.parametrize(
    ("text", "html"),
    [
        ('<span style="color: #123456">x</span>', "<p>&lt;span style=&quot;color: #123456&quot;&gt;x&lt;/span&gt;</p>\n"),
        ('<span style="color: red">x</span>', "<p>&lt;span style=&quot;color: red&quot;&gt;x&lt;/span&gt;</p>\n"),
        (
            '<span style="background-color: #cc3336">x</span>',
            "<p>&lt;span style=&quot;background-color: #cc3336&quot;&gt;x&lt;/span&gt;</p>\n",
        ),
        ("<u>a", "<p>&lt;u&gt;a</p>\n"),
        ("a</u>", "<p>a&lt;/u&gt;</p>\n"),
        (
            '<u><span style="color: #cc3336">x</u></span>',
            f'<p>&lt;u&gt;<span style="color: {RED_2}">x&lt;/u&gt;</span></p>\n',
        ),
        ("- <u>a\n- b</u>", "<ul>\n<li>&lt;u&gt;a</li>\n<li>b&lt;/u&gt;</li>\n</ul>\n"),
        ("<u>a\n\nb</u>", "<p>&lt;u&gt;a</p>\n<p>b&lt;/u&gt;</p>\n"),
        ("`<u>x</u>`", "<p><code>&lt;u&gt;x&lt;/u&gt;</code></p>\n"),
        ("```\n<u>x</u>\n```", "<pre><code>&lt;u&gt;x&lt;/u&gt;\n</code></pre>\n"),
        ("\\<u>x</u>", "<p>&lt;u&gt;x&lt;/u&gt;</p>\n"),
        ('<b class="x">x</b>', "<p>&lt;b class=&quot;x&quot;&gt;x&lt;/b&gt;</p>\n"),
        ("<span>x</span>", "<p>&lt;span&gt;x&lt;/span&gt;</p>\n"),
        ("<script>x</script>", "<p>&lt;script&gt;x&lt;/script&gt;</p>\n"),
        ("![<u>a](x.png)", '<p><img src="x.png" alt="&lt;u&gt;a" /></p>\n'),
        ("<ſ>x</ſ>", "<p>&lt;ſ&gt;x&lt;/ſ&gt;</p>\n"),
        ("<İ>x</ı>", "<p>&lt;İ&gt;x&lt;/ı&gt;</p>\n"),
        (
            '<span ſtyle="color: #cc3336">x</span>',
            "<p>&lt;span ſtyle=&quot;color: #cc3336&quot;&gt;x&lt;/span&gt;</p>\n",
        ),
    ],
    ids=[
        "color-not-in-the-palette",
        "color-by-name",
        "text-color-as-background",
        "not-closed",
        "not-opened",
        "not-nested-in-order",
        "over-two-list-items",
        "over-two-paragraphs",
        "in-code",
        "in-a-code-block",
        "escaped",
        "other-attributes",
        "span-without-a-color",
        "other-html",
        "in-an-image-alt",
        "long-s-as-s",
        "dotted-i-as-i",
        "long-s-in-style",
    ],
)
def test_other_tags_stay_text(text: str, html: str) -> None:
    """Tags not paired, colors not in the palette, other shapes and other HTML, code and escaped tags are text.

    In ``<u><span …>x</u></span>``, ``</u>`` closes while the span is open, so the underline's tags stay text; the
    span's are still paired.
    """
    assert render_markdown(text) == html


def test_the_palette_has_44_distinct_colors_of_each_kind() -> None:
    """``palette.json`` has 11 columns and 44 colors each of text and background, distinct lowercase ``#rrggbb``."""
    palette = json.loads(PALETTE.read_text(encoding="utf-8"))

    assert palette["columns"] == 11
    for kind in ("text", "background"):
        colors = palette[kind]
        assert len(colors) == 44
        assert len({color["light"] for color in colors}) == 44
        assert all(re.fullmatch(r"#[0-9a-f]{6}", color[scheme]) for color in colors for scheme in ("light", "dark"))
