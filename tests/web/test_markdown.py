"""Tests of turning a task's Markdown into HTML."""

import pytest

from worqueue.web.markdown import render_markdown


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
