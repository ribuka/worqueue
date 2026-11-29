"""E2E tests of the links in the detail panel: web links and the open buttons to read, and the rows to edit."""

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


def commit_count(git: Git, repo: Path) -> int:
    """Return how many commits ``repo`` has."""
    return int(git(repo, "rev-list", "--count", "HEAD").strip())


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
    local = page.locator("#detail-links li").nth(1)
    expect(local.locator(".link-name")).to_have_text(str(document))
    expect(local.locator(".link-name")).to_have_attribute("title", str(document))

    press_and_wait(page, local.locator(".link-open"))
    press_and_wait(page, page.locator("#detail-links li").nth(1).locator(".link-folder"))

    assert opened == [("open", str(document.resolve())), ("reveal", str(document.resolve()))]
    expect(page.locator("#error")).to_be_hidden()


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


def test_saving_unchanged_links_commits_nothing(page: Page, server: str, data: Path, now: datetime, git: Git) -> None:
    """Links as they were (an emptied name stays none) send no edit."""
    links = (Link("https://example.com/spec", "設計書"), Link("C:\\work"))
    add_task(data, NewTask(title="a", kind="implement", links=links), now)
    commits = commit_count(git, data)
    open_task(page, server, 1)

    page.click("#detail-edit")
    expect(row(page, 1).locator(".link-url")).to_have_value("C:\\work")
    row(page, 1).locator(".link-title").fill("  ")
    save(page)

    assert commit_count(git, data) == commits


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
