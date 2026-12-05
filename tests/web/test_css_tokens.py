"""Tests that app.css writes its type, spacing, corners, surfaces, and shadows with the tokens of ``:root`` (see "Web UI の見た目の基準" in docs/spec.md)."""

import re
from pathlib import Path

import pytest

import worqueue.web

APP_CSS = Path(worqueue.web.__file__).parent / "static" / "app.css"

COMMENT = re.compile(r"/\*.*?\*/", re.DOTALL)
RULE = re.compile(r"([^{}]+)\{([^{}]*)\}")

TEXT = r"var\(--text-(?:xs|sm|md|lg|xl)\)"
SPACE = r"var\(--space-(?:0-5|[1-6])\)"
RADIUS = r"var\(--radius-(?:sm|md|lg|full)\)"
NUMBER = r"\d+(?:\.\d+)?"
# A calc() of spacing: the space tokens and the detail panel's width, with unitless numbers and 1px (a border's width).
SPACE_CALC = rf"calc\((?:\s|[-+*/()]|{SPACE}|var\(--detail-width\)|1px|{NUMBER})+\)"

FONT_SIZE = re.compile(rf"{TEXT}|{NUMBER}%|{NUMBER}em|calc\({NUMBER}em / 15\)")
FONT_WEIGHT = re.compile(r"var\(--weight-(?:regular|bold)\)")
RADIUS_PART = re.compile(rf"0|50%|{RADIUS}")
SPACE_PART = re.compile(rf"0|auto|{SPACE}|{SPACE_CALC}")
SPACE_PART_IN_MARKDOWN = re.compile(rf"0|auto|{SPACE}|{SPACE_CALC}|-?{NUMBER}em")
# The rules that draw Markdown as .markdown does: .markdown's, and those of the body editor's live preview (its em
# values follow .markdown's).
MARKDOWN_SELECTOR = re.compile(r"\.markdown|\.body-editor \.cm-editor \.cm-md-")
SPACE_PROPERTIES = re.compile(r"(?:margin|padding)(?:-(?:top|right|bottom|left|inline|block)(?:-(?:start|end))?)?|(?:row-|column-)?gap")
# The shadows: none, a step of the tokens, the focus ring, or a line of the accent (a drop target's mark, a marked row).
LENGTH = r"0|-?\d+px"
BOX_SHADOW = re.compile(
    rf"none|var\(--shadow-(?:sm|md|lg)\)|var\(--focus-ring\)|(?:inset )?(?:{LENGTH}) (?:{LENGTH}) 0 var\(--accent\)"
)
SURFACE_PROPERTIES = re.compile(r"background(?:-color)?|fill")
# The system color Canvas (not CanvasText): the surfaces are the tokens instead.
CANVAS = re.compile(r"\bCanvas\b")


def declarations(css: str) -> list[tuple[str, str, str]]:
    """Return the ``(selector, property, value)`` of every declaration outside ``:root``.

    Parameters
    ----------
    css : str
        A style sheet of flat rules (app.css nests none; the rules inside an ``@media`` block are read as if outside it).

    Returns
    -------
    list[tuple[str, str, str]]
        The declarations in the order of the sheet.
    """
    found = []
    for selector, body in RULE.findall(COMMENT.sub("", css)):
        selector = " ".join(selector.split())
        if selector == ":root":
            continue
        for declaration in body.split(";"):
            name, colon, value = declaration.partition(":")
            if colon:
                found.append((selector, name.strip(), " ".join(value.split())))
    return found


def parts(value: str) -> list[str]:
    """Return the space-separated parts of a shorthand value, keeping each ``calc()`` whole.

    Parameters
    ----------
    value : str
        A declaration's value.

    Returns
    -------
    list[str]
        Its parts.
    """
    found = [""]
    depth = 0
    for char in value:
        depth += {"(": 1, ")": -1}.get(char, 0)
        if char == " " and depth == 0:
            found.append("")
        else:
            found[-1] += char
    return found


def is_allowed(selector: str, name: str, value: str) -> bool:
    """Return whether a declaration follows the token rules (properties the rules do not cover always do).

    Parameters
    ----------
    selector : str
        The rule's selector.
    name : str
        The property.
    value : str
        The value.

    Returns
    -------
    bool
        False when the property is covered and the value is not written with the tokens or an allowed exception.
    """
    if name == "font-size":
        return FONT_SIZE.fullmatch(value) is not None
    if name == "font-weight":
        return FONT_WEIGHT.fullmatch(value) is not None
    if name == "border-radius":
        return all(RADIUS_PART.fullmatch(part) for part in parts(value))
    if SPACE_PROPERTIES.fullmatch(name):
        allowed = SPACE_PART_IN_MARKDOWN if MARKDOWN_SELECTOR.match(selector) else SPACE_PART
        return all(allowed.fullmatch(part) for part in parts(value))
    if name == "box-shadow":
        return BOX_SHADOW.fullmatch(value) is not None
    if SURFACE_PROPERTIES.fullmatch(name):
        return CANVAS.search(value) is None
    return True


def violations(css: str) -> list[str]:
    """Return the declarations of ``css`` that break the token rules, as ``selector { property: value }``.

    Parameters
    ----------
    css : str
        A style sheet.

    Returns
    -------
    list[str]
        One line per breaking declaration.
    """
    return [f"{s} {{ {n}: {v} }}" for s, n, v in declarations(css) if not is_allowed(s, n, v)]


def test_app_css_follows_the_token_rules() -> None:
    """Every type, spacing, corner, and shadow value outside ``:root`` is a token or an exception; no background is Canvas.

    The values are the font sizes, weights, corners, margins, paddings, gaps, and shadows; the backgrounds are those of
    ``background`` and ``fill``.
    """
    assert violations(APP_CSS.read_text(encoding="utf-8")) == []


@pytest.mark.parametrize(
    "rule",
    [
        ".x { font-size: 14px; }",
        ".x { font-weight: bold; }",
        ".x { font-weight: 500; }",
        ".x { border-radius: 3px; }",
        ".x { border-radius: var(--radius-md) 6px; }",
        ".x { margin: 0 6px; }",
        ".x { padding-left: 13px; }",
        ".x { gap: 2px; }",
        ".x { margin: 0.2em; }",
        ".body-editor .x { margin: 0.2em; }",
        ".x { padding: calc(var(--space-2) + 3px); }",
        ".x { background: Canvas; }",
        ".x { background-color: Canvas; }",
        ".x { fill: Canvas; }",
        ".x { fill: color-mix(in srgb, var(--accent) 8%, Canvas); }",
        ".x { box-shadow: 0 4px 12px rgb(0 0 0 / 20%); }",
        ".x { box-shadow: 0 1px 2px var(--accent); }",
        ".x { box-shadow: var(--shadow-sm), var(--shadow-md); }",
    ],
)
def test_a_value_off_the_tokens_is_found(rule: str) -> None:
    """A value written off the tokens, added to app.css outside ``:root``, is reported."""
    assert violations(APP_CSS.read_text(encoding="utf-8") + rule) == [rule.replace(";", "").replace("  ", " ")]


@pytest.mark.parametrize(
    "rule",
    [
        ":root { font-size: 14px; }",
        ".x { margin: 0 calc(-1 * var(--space-4)); }",
        ".x { padding-right: calc(var(--detail-width) + 2 * var(--space-3) + 2 * 1px + var(--space-4)); }",
        ".x { border-radius: var(--radius-md) var(--radius-md) 0 0; }",
        ".markdown li { margin: 0 0.2em 0.25em -1.4em; }",
        ".body-editor .cm-editor .cm-md-x { padding-bottom: 0.3em; }",
        ".x { font-size: calc(17em / 15); }",
        ".x { line-height: 18px; }",
        ".x { box-shadow: none; }",
        ".x { box-shadow: var(--shadow-lg); }",
        ".x { box-shadow: var(--focus-ring); }",
        ".x { box-shadow: inset 3px 0 0 var(--accent); }",
        ".x { box-shadow: 0 -3px 0 var(--accent); }",
        ".x { background: var(--surface-inset); }",
        ".x { fill: CanvasText; }",
        ".x { color: Canvas; }",
    ],
)
def test_a_value_on_the_tokens_passes(rule: str) -> None:
    """Values the rules allow, and properties they do not cover, are not reported."""
    assert violations(rule) == []
