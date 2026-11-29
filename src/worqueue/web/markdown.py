"""Turns the Markdown of a task's body and history into the HTML the detail panel shows.

CommonMark with tables and strikethrough. Raw HTML is escaped, links whose URL is not
safe (``javascript:`` and the like) are left as text, and every link opens in a new tab.
"""

from markdown_it import MarkdownIt
from markdown_it.renderer import RendererHTML
from markdown_it.token import Token
from markdown_it.utils import EnvType, OptionsDict

_PARSER = MarkdownIt("commonmark", {"html": False}).enable(["table", "strikethrough"])


def _open_link_in_new_tab(
    self: RendererHTML, tokens: list[Token], idx: int, options: OptionsDict, env: EnvType
) -> str:
    """Render a link's opening tag with ``target="_blank" rel="noopener noreferrer"``."""
    tokens[idx].attrSet("target", "_blank")
    tokens[idx].attrSet("rel", "noopener noreferrer")
    return self.renderToken(tokens, idx, options, env)


_PARSER.add_render_rule("link_open", _open_link_in_new_tab)


def render_markdown(text: str) -> str:
    """Return the HTML of ``text``.

    Parameters
    ----------
    text : str
        Markdown: CommonMark with tables and strikethrough (``~~x~~``).

    Returns
    -------
    str
        The HTML. Raw HTML in ``text`` is escaped; a link with a URL that
        markdown-it-py's ``validateLink`` refuses is not a link; every link has
        ``target="_blank" rel="noopener noreferrer"``. Empty for empty ``text``.
    """
    return _PARSER.render(text)
