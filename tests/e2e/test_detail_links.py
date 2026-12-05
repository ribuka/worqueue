"""E2E tests of the links in the detail panel: web links and the open icons to read, in one line, and the rows to edit."""

from collections.abc import Callable
from datetime import datetime
from pathlib import Path

import pytest
from playwright.sync_api import Locator, Page, expect

from worqueue.store.ops import NewTask, add_task
from worqueue.store.task import Link, read_task

pytestmark = pytest.mark.e2e

Git = Callable[..., str]


def open_task(page: Page, server: str, task_id: int) -> None:
    """Open the page and the task's row in the detail panel."""
    page.goto(server)
    page.locator(f'#queue li[data-id="{task_id}"] .issue-title').click()
    expect(page.locator("#detail")).to_be_visible()


def press_and_wait(page: Page, button: Locator) -> None:
    """Press a link's open button and wait for the server's answer."""
    with page.expect_response(lambda response: "/links/" in response.url):
        button.click()


def row(page: Page, index: int) -> Locator:
    """Return a row of the links field of the edit form, from 0."""
    return page.locator("#edit-links .link-row").nth(index)


def save(page: Page) -> None:
    """Press 保存 and wait until the panel reads the task again (or shows an error)."""
    page.click("#edit-save")
    expect(page.locator("#edit-form")).to_be_hidden()


def test_a_web_link_opens_a_new_tab_and_a_local_one_has_open_buttons(
    page: Page, server: str, data: Path, now: datetime, tmp_path: Path, opened: list[tuple[str, str]]
) -> None:
    """A web link is an anchor to a new tab; 開く and フォルダを開く of a local link ask the server to open it."""
    document = tmp_path / "見積.xlsx"
    document.write_bytes(b"")
    links = (Link("https://example.com/spec", "設計書"), Link(str(document)))
    add_task(data, NewTask(title="リンクのあるタスク", kind="implement", links=links), now)

    open_task(page, server, 1)

    anchor = page.locator("#detail-links a")
    expect(anchor).to_have_text("設計書")
    expect(anchor).to_have_attribute("href", "https://example.com/spec")
    expect(anchor).to_have_attribute("target", "_blank")
    expect(anchor).to_have_attribute("rel", "noopener noreferrer")
    expect(anchor).to_have_attribute("title", "設計書\nhttps://example.com/spec")
    for index, kind in enumerate(("web", "excel")):
        first = page.locator("#detail-links li").nth(index).locator(":scope > :first-child")
        expect(first).to_have_class(f"link-kind link-kind-{kind}")
        expect(first).to_have_attribute("data-kind", kind)
        expect(first).to_have_attribute("aria-hidden", "true")
        expect(first.locator("svg")).to_have_count(1)
    local = page.locator("#detail-links li").nth(1)
    expect(local.locator(".link-name")).to_have_text(str(document))
    expect(local.locator(".link-name")).to_have_attribute("title", str(document))
    for selector, name in ((".link-open", "開く"), (".link-folder", "フォルダを開く")):
        expect(local.locator(selector)).to_have_attribute("aria-label", name)
        expect(local.locator(selector)).to_have_attribute("title", name)
        expect(local.locator(selector)).to_have_text("")
        expect(local.locator(f"{selector} svg")).to_have_count(1)
    assert left(local.locator(".link-open")) - right(local.locator(".link-name")) <= 4

    press_and_wait(page, local.locator(".link-open"))
    press_and_wait(page, page.locator("#detail-links li").nth(1).locator(".link-folder"))

    assert opened == [("open", str(document.resolve())), ("reveal", str(document.resolve()))]
    expect(page.locator("#error")).to_be_hidden()


def left(locator: Locator) -> float:
    """Return the x of the left edge of the element of ``locator``."""
    return locator.evaluate("(e) => e.getBoundingClientRect().left")


def right(locator: Locator) -> float:
    """Return the x of the right edge of the element of ``locator``."""
    return locator.evaluate("(e) => e.getBoundingClientRect().right")


def height(locator: Locator) -> float:
    """Return the height of the element of ``locator``."""
    return locator.evaluate("(e) => e.getBoundingClientRect().height")


def test_a_long_link_is_cut_in_one_line_with_its_full_text_on_hover(
    page: Page, server: str, data: Path, now: datetime, tmp_path: Path, style: Callable[[Locator, str], str]
) -> None:
    """A local and a web link of a 200-character name are one line, cut with … inside the panel, full on hover.

    Each line is as high as that of a short link of its kind; the text on hover is the name and the location.
    """
    long_name = "長い表示名" * 40
    links = (
        Link(str(tmp_path / "短い.xlsx")),
        Link(str(tmp_path / "長い.xlsx"), long_name),
        Link("https://example.com/short"),
        Link("https://example.com/long", long_name),
    )
    add_task(data, NewTask(title="長いリンク", kind="implement", links=links), now)

    open_task(page, server, 1)

    items = page.locator("#detail-links li")
    expect(items).to_have_count(4)
    for short, long, text in ((0, 1, ".link-name"), (2, 3, "a")):
        cut = items.nth(long).locator(text)
        assert height(items.nth(long)) == height(items.nth(short))
        assert cut.evaluate("(e) => e.scrollWidth > e.clientWidth")
        assert style(cut, "textOverflow") == "ellipsis"
        expect(cut).to_have_attribute("title", f"{long_name}\n{links[long].url}")
        assert items.nth(long).locator(".link-kind").evaluate("(e) => e.getBoundingClientRect().width") == 14
    assert right(items.nth(1).locator(".link-folder")) <= right(page.locator("#detail"))


def test_a_task_without_links_shows_none(page: Page, server: str, data: Path, now: datetime) -> None:
    """Without links, the field says なし."""
    add_task(data, NewTask(title="リンクのないタスク", kind="implement"), now)

    open_task(page, server, 1)

    expect(page.locator("#detail-links")).to_have_text("なし")


def test_opening_a_program_shows_the_error(
    page: Page, server: str, data: Path, now: datetime, tmp_path: Path, opened: list[tuple[str, str]]
) -> None:
    """The server's refusal is shown in the error bar, and nothing is opened."""
    program = tmp_path / "setup.exe"
    program.write_bytes(b"")
    add_task(data, NewTask(title="a", kind="implement", links=(Link(str(program)),)), now)
    open_task(page, server, 1)

    press_and_wait(page, page.locator("#detail-links .link-open"))

    expect(page.locator("#error")).to_contain_text(f"実行ファイルは開けません: {program}")
    assert opened == []


def test_links_are_added_renamed_and_removed_in_the_edit_form(
    page: Page, server: str, data: Path, now: datetime, git: Git
) -> None:
    """リンクを追加 adds a row; a row's name can change; 削除 takes it out; each 保存 writes the links."""
    add_task(data, NewTask(title="a", kind="implement"), now)
    open_task(page, server, 1)

    page.click("#detail-edit")
    page.click("#add-link")
    row(page, 0).locator(".link-url").fill("https://example.com/spec")
    row(page, 0).locator(".link-title").fill("設計書")
    page.click("#add-link")
    row(page, 1).locator(".link-title").fill("場所のない行")
    save(page)
    expect(page.locator("#detail-links a")).to_have_text("設計書")
    assert read_task(data, 1).links == (Link("https://example.com/spec", "設計書"),)

    page.click("#detail-edit")
    expect(row(page, 0).locator(".link-title")).to_have_attribute("placeholder", "表示名（任意）")
    expect(page.locator("#edit-links .link-kind")).to_have_count(0)
    row(page, 0).locator(".link-title").fill("仕様")
    save(page)
    expect(page.locator("#detail-links a")).to_have_text("仕様")
    assert read_task(data, 1).links == (Link("https://example.com/spec", "仕様"),)

    page.click("#detail-edit")
    row(page, 0).locator(".link-remove").click()
    save(page)
    expect(page.locator("#detail-links")).to_have_text("なし")
    assert read_task(data, 1).links == ()
    assert read_task(data, 1).markdown.endswith("- 2026-11-24 09:10 リンクを変更\n")
    expect(page.locator("#error")).to_be_hidden()


def test_unchanged_links_cannot_be_saved(page: Page, server: str, data: Path, now: datetime) -> None:
    """Links as they were (an emptied name stays none) are no change: 保存 stays disabled."""
    links = (Link("https://example.com/spec", "設計書"), Link("C:\\work"))
    add_task(data, NewTask(title="a", kind="implement", links=links), now)
    open_task(page, server, 1)

    page.click("#detail-edit")
    expect(row(page, 1).locator(".link-url")).to_have_value("C:\\work")
    row(page, 1).locator(".link-title").fill("  ")

    expect(page.locator("#edit-save")).to_be_disabled()


def test_an_invalid_location_shows_the_error(page: Page, server: str, data: Path, now: datetime) -> None:
    """A location the server refuses is shown in the error bar, and nothing is written."""
    add_task(data, NewTask(title="a", kind="implement"), now)
    before = (data / "tasks" / "1.md").read_bytes()
    open_task(page, server, 1)

    page.click("#detail-edit")
    page.click("#add-link")
    row(page, 0).locator(".link-url").fill("relative")
    page.click("#edit-save")

    expect(page.locator("#error")).to_contain_text("リンクは http(s):// の URL か絶対パスにしてください: relative")
    assert (data / "tasks" / "1.md").read_bytes() == before
