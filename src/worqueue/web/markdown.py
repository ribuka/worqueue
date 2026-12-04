"""Reads the Markdown of a task's body and history as the detail panel does: the HTML it shows, and where the tables are.

CommonMark with tables and strikethrough, a line break for each newline in a paragraph, and GitHub's task lists
(``- [ ] a``, as checkboxes) and alerts (``> [!NOTE]``), with GitHub's class names. Raw HTML is escaped, links
whose URL is not safe (``javascript:`` and the like) are left as text, and every link opens in a new tab. An image
of data/images/ (``../images/<name>``, relative to the task's file) is shown from ``GET /api/images/<name>``. In a
table's cell, ``<br>`` is a line break. The only raw HTML read is the formats' tags, each paired with its closing tag in
the same paragraph, heading or cell and nested in order: an underline (``<u>``), bold (``<b>``, as ``**``), italic
(``<i>``, as ``*``), strikethrough (``<s>``, as ``~~``), and a color of the palette (``web/palette.py``) given to the text
or its background (``<span style="color: #rrggbb">``, ``<span style="background-color: #rrggbb">``), shown by its value
in each color scheme. The lines of each table are found by the same parser, so that the table dialog edits the lines the
panel shows as that table.
"""

import re
from dataclasses import dataclass

from markdown_it import MarkdownIt
from markdown_it.renderer import RendererHTML
from markdown_it.rules_core import StateCore
from markdown_it.rules_inline import StateInline
from markdown_it.token import Token
from markdown_it.utils import EnvType, OptionsDict

from worqueue.store.images import IMAGE_NAME, IMAGES_DIR
from worqueue.web.palette import BACKGROUND_COLORS, TEXT_COLORS

_PARSER = MarkdownIt("commonmark", {"html": False, "breaks": True}).enable(
    ["table", "strikethrough"]
)

# The mark that starts the paragraph of a task list item: ``[ ]``, ``[x]`` or ``[X]``, then one space or tab, then
# its text.
_TASK_MARK = re.compile(r"\[([ xX])\][ \t](?=.*\S)", re.DOTALL)
_TASK_MARK_LENGTH = 4
_LISTS = ("bullet_list_open", "ordered_list_open")

# A line break written in a table's cell (whose Markdown is one line): ``<br>``, ``<br/>`` or ``<br />``, any case.
_CELL_BREAK = re.compile(r"<br\s*/?>", re.IGNORECASE)
_CELLS = ("th_open", "td_open")

# A format's tag, any case: an opening one (an element's, or a color's span: its property and its color) or a closing
# one. A tag of another shape or with other attributes, or a color not in the palette, stays text. The case is ASCII's
# only, so that no other letter (``ſ``, ``İ``) is read as one of the tag's.
_FORMAT_TAG = re.compile(
    r"<(?P<open>u|b|i|s)>|</(?P<close>u|b|i|s|span)>"
    r'|<span style="(?P<property>color|background-color):[ ]?(?P<color>#[0-9a-f]{6});?">',
    re.IGNORECASE | re.ASCII,
)
# The palette of each property of a color's span: each color's light value to its dark one.
_PALETTES = {"color": TEXT_COLORS, "background-color": BACKGROUND_COLORS}
# The element each format's element is shown as: ``<b>`` as ``**`` does, ``<i>`` as ``*`` does.
_SHOWN_AS = {"u": "u", "b": "strong", "i": "em", "s": "s", "span": "span"}

# The first line of an alert's quote, e.g. ``[!NOTE]`` (any case), without its trailing spaces and tabs.
_ALERT_MARK = re.compile(r"\[!(NOTE|TIP|IMPORTANT|WARNING|CAUTION)\]", re.IGNORECASE)
_ICON_ATTRIBUTES = (
    'class="markdown-alert-icon" aria-hidden="true" viewBox="0 0 16 16" fill="none" stroke="currentColor"'
    ' stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"'
)
# Each kind of alert (lowercase): its title and the shapes of its icon, drawn like GitHub's.
_ALERTS = {
    "note": ("Note", '<circle cx="8" cy="8" r="6.25"/><path d="M8 7.25v3.75"/><path d="M8 5h.01"/>'),
    "tip": (
        "Tip",
        (
            '<path d="M5.5 9.75a4 4 0 1 1 5 0c-.6.5-.75 1-.75 1.75h-3.5c0-.75-.15-1.25-.75-1.75z"/>'
            '<path d="M6.25 13.75h3.5"/>'
        ),
    ),
    "important": (
        "Important",
        (
            '<path d="M2.25 3.25a1 1 0 0 1 1-1h9.5a1 1 0 0 1 1 1v7a1 1 0 0 1-1 1h-5.5l-3 2.5v-2.5h-1a1 1 0 0 1-1-1z"/>'
            '<path d="M8 4.75v3"/><path d="M8 9.5h.01"/>'
        ),
    ),
    "warning": (
        "Warning",
        (
            '<path d="M7.13 2.5a1 1 0 0 1 1.74 0l5.4 9.5a1 1 0 0 1-.87 1.5H2.6a1 1 0 0 1-.87-1.5z"/>'
            '<path d="M8 6.25v3"/><path d="M8 11.25h.01"/>'
        ),
    ),
    "caution": (
        "Caution",
        (
            '<path d="M5.4 1.75h5.2l3.65 3.65v5.2l-3.65 3.65H5.4l-3.65-3.65V5.4z"/>'
            '<path d="M8 4.75v3.5"/><path d="M8 10.75h.01"/>'
        ),
    ),
}


def _open_link_in_new_tab(
    self: RendererHTML, tokens: list[Token], idx: int, options: OptionsDict, env: EnvType
) -> str:
    """Render a link's opening tag with ``target="_blank" rel="noopener noreferrer"``."""
    tokens[idx].attrSet("target", "_blank")
    tokens[idx].attrSet("rel", "noopener noreferrer")
    return self.renderToken(tokens, idx, options, env)


def _image_from_api(self: RendererHTML, tokens: list[Token], idx: int, options: OptionsDict, env: EnvType) -> str:
    """Render an image, with ``src`` ``/api/images/<name>`` for ``../images/<name>`` (a name of ``IMAGE_NAME``)."""
    src = str(tokens[idx].attrGet("src") or "")
    prefix = f"../{IMAGES_DIR}/"
    if src.startswith(prefix) and IMAGE_NAME.fullmatch(src.removeprefix(prefix)):
        tokens[idx].attrSet("src", f"/api/images/{src.removeprefix(prefix)}")
    return self.image(tokens, idx, options, env)


def _table_with_its_lines(
    self: RendererHTML, tokens: list[Token], idx: int, options: OptionsDict, env: EnvType
) -> str:
    """Render a table's opening tag, with the lines of a top-level table when the text is checkable.

    ``data-line-start`` and ``data-line-end`` are the numbers (from 0) in the text of its first line and of the line
    after its last one: the lines the table dialog opens from the panel.
    """
    token = tokens[idx]
    if env["checkable"] and token.level == 0 and token.map:
        token.attrSet("data-line-start", str(token.map[0]))
        token.attrSet("data-line-end", str(token.map[1]))
    return self.renderToken(tokens, idx, options, env)


def _break_table_cells(state: StateCore) -> None:
    """Turn each ``<br>`` in the text of a table's cell into a line break; code and the text outside tables keep it."""
    tokens = state.tokens
    for idx in range(1, len(tokens)):
        if tokens[idx].type == "inline" and tokens[idx - 1].type in _CELLS:
            tokens[idx].children = [part for child in tokens[idx].children or [] for part in _split_breaks(child)]


def _split_breaks(token: Token) -> list[Token]:
    """Return a text token split at each ``<br>`` into its text and line breaks; any other token as it is."""
    if token.type != "text" or _CELL_BREAK.search(token.content) is None:
        return [token]
    parts: list[Token] = []
    for i, text in enumerate(_CELL_BREAK.split(token.content)):
        if i > 0:
            parts.append(Token("hardbreak", "br", 0))
        if text:
            parts.append(Token("text", "", 0, content=text))
    return parts


def _format_tag(state: StateInline, silent: bool) -> bool:
    """Read a format's tag (``_FORMAT_TAG``) at ``state.pos`` as a ``format_tag`` token.

    Its ``meta["tag"]`` is its element as written (``u``, ``b``, ``i``, ``s`` or ``span``, lowercase) and
    ``meta["open"]`` its opening HTML, or None for a closing tag. ``_pair_format_tags`` turns those not paired into
    text.
    """
    match = _FORMAT_TAG.match(state.src, state.pos)
    if match is None:
        return False
    opening = _opening_html(match)
    if opening is None and match.group("close") is None:
        return False
    if not silent:
        token = state.push("format_tag", "", 0)
        token.content = match.group(0)
        tag = match.group("open") or match.group("close") or "span"
        token.meta = {"tag": tag.lower(), "open": opening}
    state.pos = match.end()
    return True


def _opening_html(match: re.Match[str]) -> str | None:
    """Return the HTML an opening format's tag is shown as; None for a closing tag or a color not in the palette."""
    if match.group("open") is not None:
        return f"<{_SHOWN_AS[match.group('open').lower()]}>"
    if match.group("property") is None:
        return None
    prop, light = match.group("property").lower(), match.group("color").lower()
    dark = _PALETTES[prop].get(light)
    return None if dark is None else f'<span style="{prop}: light-dark({light}, {dark})">'


def _pair_format_tags(state: StateCore) -> None:
    """Turn into text each format's tag not paired in its inline text (a paragraph, a heading, a cell)."""
    for token in state.tokens:
        if token.type == "inline":
            _pair_tags_of(token.children or [])


def _pair_tags_of(children: list[Token]) -> None:
    """Pair the format's tags of one inline text from the left, and turn the rest (with their raw markup) into text.

    A closing tag is paired with the innermost tag still open when it is of the same element, and is not paired
    otherwise. An image's text (its ``alt``) is paired on its own.
    """
    opened: list[Token] = []
    paired: set[int] = set()
    for child in children:
        if child.type == "image":
            _pair_tags_of(child.children or [])
        if child.type != "format_tag":
            continue
        if child.meta["open"] is not None:
            opened.append(child)
        elif opened and opened[-1].meta["tag"] == child.meta["tag"]:
            paired.update((id(opened.pop()), id(child)))
    for child in children:
        if child.type == "format_tag" and id(child) not in paired:
            child.type = "text"


def _render_format_tag(
    self: RendererHTML,  # noqa: ARG001 - markdown-it-py passes the renderer to each rule
    tokens: list[Token],
    idx: int,
    options: OptionsDict,  # noqa: ARG001 - markdown-it-py passes the options to each rule
    env: EnvType,  # noqa: ARG001 - markdown-it-py passes the environment to each rule
) -> str:
    """Render a format's tag paired by ``_pair_format_tags``: its opening HTML, or the closing tag it is shown as."""
    meta = tokens[idx].meta
    return meta["open"] or f"</{_SHOWN_AS[meta['tag']]}>"


def _mark_task_items(state: StateCore) -> None:
    """Strip the mark of each task list item's paragraph and give the item and its list GitHub's classes.

    The paragraph's ``inline`` token keeps the checkbox to put in front of its text (in ``meta["checkbox"]``),
    which ``_insert_checkboxes`` adds once the text is parsed.
    """
    tokens = state.tokens
    for idx in range(2, len(tokens)):
        item, paragraph, inline = tokens[idx - 2 : idx + 1]
        if (item.type, paragraph.type, inline.type) != ("list_item_open", "paragraph_open", "inline"):
            continue
        match = _TASK_MARK.match(inline.content)
        if match is None:
            continue
        inline.content = inline.content[_TASK_MARK_LENGTH:]
        line = paragraph.map[0] if state.env["checkable"] and paragraph.map else None
        inline.meta["checkbox"] = _checkbox(checked=match.group(1) != " ", line=line)
        item.attrSet("class", "task-list-item")
        _parent_list(tokens, idx - 2).attrSet("class", "contains-task-list")


def _checkbox(*, checked: bool, line: int | None) -> str:
    """Return the HTML of a task list item's checkbox: with ``data-line`` if it can be checked, else disabled."""
    attributes = ' checked=""' if checked else ""
    attributes += ' disabled=""' if line is None else f' data-line="{line}"'
    return f'<input type="checkbox" class="task-list-item-checkbox"{attributes}> '


def _parent_list(tokens: list[Token], item: int) -> Token:
    """Return the opening token of the list that holds the list item opened at ``tokens[item]``."""
    level = tokens[item].level - 1
    return next(t for t in reversed(tokens[:item]) if t.level == level and t.type in _LISTS)


def _insert_checkboxes(state: StateCore) -> None:
    """Put the checkbox ``_mark_task_items`` kept in front of the parsed text of each task list item."""
    for token in state.tokens:
        if token.type == "inline" and "checkbox" in token.meta:
            checkbox = Token("html_inline", "", 0, content=token.meta["checkbox"])
            token.children = [checkbox, *(token.children or [])]


def _make_alerts(state: StateCore) -> None:
    """Turn each top-level quote that starts with an alert's mark (``[!NOTE]`` alone on its line) into an alert."""
    tokens = state.tokens
    idx = 0
    while idx < len(tokens):
        if tokens[idx].type == "blockquote_open" and tokens[idx].level == 0:
            _make_alert(tokens, idx)
        idx += 1


def _make_alert(tokens: list[Token], start: int) -> None:
    """Turn the quote opened at ``tokens[start]`` into an alert if it is one; leave it as it is otherwise.

    It is one when its first block is a paragraph whose first line is an alert's mark and there is something
    after that line. The mark is removed (with its paragraph, when it is alone in it), and a title is put first.
    """
    if tokens[start + 1].type != "paragraph_open":
        return
    inline = tokens[start + 2]
    first, newline, rest = inline.content.partition("\n")
    match = _ALERT_MARK.fullmatch(first.rstrip(" \t"))
    alone = not newline
    if match is None or (alone and tokens[start + 4].type == "blockquote_close"):
        return
    kind = match.group(1).lower()
    close = next(i for i in range(start, len(tokens)) if tokens[i].type == "blockquote_close" and tokens[i].level == 0)
    for token in (tokens[start], tokens[close]):
        token.tag = "div"
    tokens[start].attrSet("class", f"markdown-alert markdown-alert-{kind}")
    title, icon = _ALERTS[kind]
    heading = Token("html_block", "", 0, block=True)
    heading.content = f'<p class="markdown-alert-title"><svg {_ICON_ATTRIBUTES}>{icon}</svg>{title}</p>\n'
    if alone:
        tokens[start + 1 : start + 4] = [heading]
    else:
        inline.content = rest
        tokens.insert(start + 1, heading)


_PARSER.add_render_rule("link_open", _open_link_in_new_tab)
_PARSER.add_render_rule("image", _image_from_api)
_PARSER.add_render_rule("table_open", _table_with_its_lines)
_PARSER.add_render_rule("format_tag", _render_format_tag)
_PARSER.inline.ruler.before("html_inline", "format_tag", _format_tag)
_PARSER.core.ruler.before("inline", "task_items", _mark_task_items)
_PARSER.core.ruler.before("inline", "alerts", _make_alerts)
_PARSER.core.ruler.after("inline", "task_checkboxes", _insert_checkboxes)
# Before the text tokens are joined, so that a tag not paired joins the text around it.
_PARSER.core.ruler.before("text_join", "format_tags", _pair_format_tags)
# After the text tokens are joined, so that a ``<br>`` is never split across two of them.
_PARSER.core.ruler.after("text_join", "table_cell_breaks", _break_table_cells)


@dataclass(frozen=True)
class TableRange:
    """The lines of a table in a text: from ``start`` to before ``end`` (from 0); ``nested`` if not top-level."""

    start: int
    end: int
    nested: bool


def render_markdown(text: str, *, checkable: bool = False) -> str:
    """Return the HTML of ``text``.

    Parameters
    ----------
    text : str
        Markdown: CommonMark with tables, strikethrough (``~~x~~``), task lists (``- [ ] a``), alerts
        (``> [!NOTE]``), and the formats' tags (``<u>``, ``<b>``, ``<i>``, ``<s>``, and the palette's colors in
        ``<span style="color: #rrggbb">`` and ``<span style="background-color: #rrggbb">``).
    checkable : bool
        Whether the checkboxes of the task lists can be checked: each has ``data-line``, the number (from 0) in
        ``text`` of the first line of its item's paragraph. Otherwise they are ``disabled``.

    Returns
    -------
    str
        The HTML. Each newline in a paragraph, and each ``<br>`` in a table's cell, is a ``<br />``. With
        ``checkable``, each top-level table has ``data-line-start`` and ``data-line-end``, its lines in ``text``
        (from 0, the end excluded). Raw HTML in ``text`` is escaped, but for a format's tag paired with its closing
        tag in the same paragraph, heading or cell (nested in order with the other formats' tags): ``<u>`` and
        ``<s>`` stay, ``<b>`` is ``<strong>``, ``<i>`` is ``<em>``, and a color is
        ``<span style="color: light-dark(<light>, <dark>)">`` (or ``background-color``), its values in lowercase;
        a link with a URL
        that markdown-it-py's ``validateLink`` refuses is not a link; every link has
        ``target="_blank" rel="noopener noreferrer"``; a bare URL is not a link. Empty for empty ``text``.
    """
    return _PARSER.render(text, {"checkable": checkable})


def table_ranges(text: str) -> list[TableRange]:
    """Return the lines of every table in ``text``, in order, as ``render_markdown`` reads them.

    Parameters
    ----------
    text : str
        Markdown, such as the body typed in the edit form.

    Returns
    -------
    list[TableRange]
        Each table's lines (the ``map`` of its ``table_open``), ``nested`` for one in a list or a quote.
    """
    return [
        TableRange(token.map[0], token.map[1], nested=token.level > 0)
        for token in _PARSER.parse(text, {"checkable": False})
        if token.type == "table_open" and token.map
    ]
