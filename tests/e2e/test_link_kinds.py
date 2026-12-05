"""E2E tests of the icons of the links' kinds: how a link's location decides its kind, their shapes, and colors."""

from collections.abc import Callable
from datetime import datetime
from pathlib import Path

import pytest
from playwright.sync_api import Locator, Page, expect

from worqueue.store.ops import NewTask, add_task
from worqueue.store.task import Link

pytestmark = pytest.mark.e2e

# The kind of each location: every extension of each kind, in either case, and the edges of telling them apart.
KINDS = {
    "web": ["https://example.com/spec", "http://example.com", "https://notbox.com/", "https://box.com.example.com/"],
    "box": ["https://app.box.com/s/abc", "https://example.app.box.com/folder/1", "HTTPS://BOX.COM/x"],
    "folder": [
        "C:\\",
        "C:\\work\\",
        "C:/work/",
        "C:\\work",
        "\\\\server\\share",
        "C:\\work\\.gitignore",
        "C:\\work\\報告 v1.2 final",
        "C:\\work\\Makefile",
        "C:\\work\\a.",
        "C:\\work\\a.toolongext",
    ],
    "file": ["C:\\work\\v1.2", "C:\\work\\a.exe", "C:\\work\\a.json", "C:\\work\\a.lnk"],
    "powerpoint": ["ppt", "pptx", "pptm", "pps", "ppsx", "pot", "potx"],
    "excel": ["xls", "xlsx", "xlsm", "xlsb", "xlt", "xltx", "csv"],
    "word": ["doc", "docx", "docm", "dot", "dotx", "rtf"],
    "pdf": ["pdf"],
    "image": ["png", "jpg", "jpeg", "gif", "bmp", "svg", "webp", "tif", "tiff", "ico", "heic"],
    "text": ["txt", "md", "markdown", "log"],
    "archive": ["zip", "7z", "rar", "tar", "gz", "tgz", "bz2", "xz"],
    "video": ["mp4", "mov", "avi", "mkv", "wmv", "webm", "m4v"],
    "audio": ["mp3", "wav", "m4a", "aac", "flac", "ogg", "wma"],
}

# The colors (light, dark) of the kinds with one of their own; the others have the muted color of the text.
COLORS = {
    "box": ("rgb(0, 97, 213)", "rgb(76, 154, 255)"),
    "folder": ("rgb(154, 103, 0)", "rgb(210, 153, 34)"),
    "powerpoint": ("rgb(196, 62, 28)", "rgb(240, 136, 62)"),
    "excel": ("rgb(16, 124, 65)", "rgb(63, 185, 80)"),
    "word": ("rgb(24, 90, 189)", "rgb(88, 166, 255)"),
    "pdf": ("rgb(207, 34, 46)", "rgb(248, 81, 73)"),
    "image": ("rgb(130, 80, 223)", "rgb(163, 113, 247)"),
    "video": ("rgb(191, 57, 137)", "rgb(219, 97, 162)"),
    "audio": ("rgb(27, 124, 131)", "rgb(57, 197, 207)"),
}
MUTED = ("web", "text", "archive", "file")

# One location of each kind, in the order of the task's links.
ONE_OF_EACH = {
    "web": "https://example.com/spec",
    "box": "https://app.box.com/s/abc",
    "folder": "C:\\work\\設計",
    "file": "C:\\work\\a.exe",
    "powerpoint": "C:\\work\\a.pptx",
    "excel": "C:\\work\\a.xlsx",
    "word": "C:\\work\\a.docx",
    "pdf": "C:\\work\\a.pdf",
    "image": "C:\\work\\a.png",
    "text": "C:\\work\\a.md",
    "archive": "C:\\work\\a.zip",
    "video": "C:\\work\\a.mp4",
    "audio": "C:\\work\\a.mp3",
}


def locations(kind: str, cases: list[str]) -> list[str]:
    """Return the locations of the cases of a kind: an extension as a file with it, in lower and upper case."""
    if "\\" in cases[0] or "/" in cases[0]:
        return cases
    return [f"C:\\work\\資料.{case}" for case in cases] + [f"C:\\work\\資料.{case.upper()}" for case in cases]


def test_the_kind_of_a_link_comes_from_its_location(page: Page, server: str) -> None:
    """Box by its host, a folder without an extension, a file's kind by its extension in either case."""
    page.goto(server)
    expected = {url: kind for kind, cases in KINDS.items() for url in locations(kind, cases)}

    kinds = page.evaluate(
        "async (urls) => { const { linkKind } = await import('/static/js/links.js'); return urls.map(linkKind); }",
        list(expected),
    )

    assert dict(zip(expected, kinds, strict=True)) == expected


@pytest.fixture
def every_kind(data: Path, now: datetime) -> None:
    """Make a task with a link of each kind (a local path need not be there)."""
    links = tuple(Link(url) for url in ONE_OF_EACH.values())
    add_task(data, NewTask(title="種類のリンク", kind="implement", links=links), now)


def open_task(page: Page, server: str) -> None:
    """Open the page and the task in the detail panel."""
    page.goto(server)
    page.locator('#queue li[data-id="1"] .issue-title').click()
    expect(page.locator("#detail")).to_be_visible()


def test_each_kind_has_an_icon_of_its_own_unlike_the_buttons(page: Page, server: str, every_kind: None) -> None:
    """The 13 kinds' icons differ from each other and from the icons of 開く and フォルダを開く."""
    open_task(page, server)

    icons = page.locator("#detail-links .link-kind")
    expect(icons).to_have_count(len(ONE_OF_EACH))
    assert [icons.nth(i).get_attribute("data-kind") for i in range(len(ONE_OF_EACH))] == list(ONE_OF_EACH)
    shapes = [icons.nth(i).locator("svg").inner_html() for i in range(len(ONE_OF_EACH))]
    assert len(set(shapes)) == len(ONE_OF_EACH)
    buttons = {page.locator(f"#detail-links {selector} svg").first.inner_html() for selector in (".link-open", ".link-folder")}  # fmt: skip
    assert len(buttons) == 2
    assert buttons.isdisjoint(shapes)


def colors(page: Page, style: Callable[[Locator, str], str]) -> dict[str, str]:
    """Return the color of each kind's icon in the detail panel."""
    icons = page.locator("#detail-links .link-kind")
    return {
        icons.nth(i).get_attribute("data-kind") or "": style(icons.nth(i), "color")
        for i in range(icons.count())
    }


def test_the_kinds_have_their_colors_in_either_scheme(
    page: Page, server: str, every_kind: None, style: Callable[[Locator, str], str]
) -> None:
    """A kind with a color has it, lighter in the dark scheme; the others share the muted color."""
    page.emulate_media(color_scheme="light")
    open_task(page, server)
    expect(page.locator("#detail-links .link-kind")).to_have_count(len(ONE_OF_EACH))

    light = colors(page, style)

    assert {kind: light[kind] for kind in COLORS} == {kind: pair[0] for kind, pair in COLORS.items()}
    assert len({light[kind] for kind in MUTED}) == 1
    assert light["web"] not in {pair[0] for pair in COLORS.values()}

    page.emulate_media(color_scheme="dark")

    dark = colors(page, style)
    assert {kind: dark[kind] for kind in COLORS} == {kind: pair[1] for kind, pair in COLORS.items()}
