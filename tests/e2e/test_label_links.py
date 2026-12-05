"""E2E tests of a label's links outside the settings: the label panel of the detail panel and the filter bar's links."""

import re
from datetime import datetime
from pathlib import Path
from urllib.parse import unquote

import pytest
from playwright.sync_api import Page, expect

from worqueue.store.label_ops import LabelEdit, edit_label
from worqueue.store.note_ops import NewNote, add_note
from worqueue.store.ops import NewTask, add_task
from worqueue.store.task import Link

pytestmark = pytest.mark.e2e


@pytest.fixture
def document(tmp_path: Path) -> Path:
    """Return a local file to link to."""
    path = tmp_path / "見積.xlsx"
    path.write_bytes(b"")
    return path


@pytest.fixture
def labels(data: Path, now: datetime, document: Path) -> None:
    """Make a task with the labels バグ and 調査; バグ has a web link and a local one, 調査 none."""
    add_task(data, NewTask(title="バグを直す", kind="implement", labels=("バグ", "調査")), now)
    add_task(data, NewTask(title="調べる", kind="implement", labels=("調査",)), now)
    links = (Link("https://example.com/bugs", "バグの一覧"), Link(str(document)))
    edit_label(data, "バグ", LabelEdit(add_links=links))


def open_task(page: Page, server: str, task_id: int) -> None:
    """Open the page and the task's row in the detail panel."""
    page.goto(server)
    page.locator(f'#queue li[data-id="{task_id}"] .issue-title').click()
    expect(page.locator("#detail")).to_be_visible()


def test_a_chip_of_the_detail_panel_opens_the_label_panel(
    page: Page, server: str, labels: None, document: Path, opened: list[tuple[str, str]]
) -> None:
    """The chip opens its links to open (no 外す); Esc closes the panel; a label without links has なし."""
    open_task(page, server, 1)

    page.locator("#detail-labels summary", has_text="バグ").click()

    panel = page.locator("#label-panel")
    expect(panel).to_be_visible()
    expect(panel.locator(".label-panel-head")).to_have_text("バグ のリンク")
    expect(panel.locator(".links a")).to_have_text("バグの一覧")
    expect(panel.locator(".links a")).to_have_attribute("target", "_blank")
    expect(panel.locator(".link-name")).to_have_text(str(document))
    expect(panel.locator(".link-remove")).to_have_count(0)
    kinds = panel.locator(".links li > :first-child")
    expect(kinds).to_have_count(2)
    expect(kinds.nth(0)).to_have_attribute("data-kind", "web")
    expect(kinds.nth(1)).to_have_attribute("data-kind", "excel")
    expect(panel.get_by_role("button", name="開く", exact=True)).to_have_class(re.compile(r"\bicon-button\b"))
    expect(panel.locator(".link-open svg")).to_have_count(1)
    with page.expect_response(lambda r: "/links/1/open" in r.url):
        panel.locator(".link-open").click()
    assert opened == [("open", str(document.resolve()))]
    expect(panel).to_be_visible()

    page.keyboard.press("Escape")
    expect(panel).to_be_hidden()

    page.locator("#detail-labels summary", has_text="調査").click()
    expect(page.locator("#label-panel .links")).to_have_text("なし")
    page.mouse.click(5, 5)
    expect(page.locator("#label-panel")).to_be_hidden()
    expect(page.locator("#error")).to_be_hidden()


def test_edit_this_label_moves_to_its_editor_in_the_settings(page: Page, server: str, labels: None) -> None:
    """このラベルを編集 opens the settings with the label's editor; the label panel and the detail panel close."""
    open_task(page, server, 1)
    page.locator("#detail-labels summary", has_text="バグ").click()

    page.get_by_role("link", name="このラベルを編集").click()

    assert unquote(page.evaluate("location.hash")) == "#settings?edit=バグ"
    expect(page.locator("#settings")).to_be_visible()
    expect(page.locator("#label-table .label-editor .links a")).to_have_text("バグの一覧")
    expect(page.locator("#label-panel")).to_be_hidden()
    expect(page.locator("#detail")).to_be_hidden()


def test_the_filter_bar_shows_the_links_of_its_only_label(
    page: Page, server: str, labels: None, document: Path, opened: list[tuple[str, str]]
) -> None:
    """With exactly one label with links in the filter, its links are below the bar; otherwise they are hidden."""
    page.goto(f"{server}#?label=バグ")

    bar = page.locator("#label-links")
    expect(bar).to_be_visible()
    expect(bar.locator(".label-links-head")).to_have_text("バグ のリンク:")
    expect(bar.locator("a")).to_have_text("バグの一覧")
    expect(bar.locator(".link-open")).to_have_text(str(document))
    kinds = bar.locator(".inline-link > :first-child")
    expect(kinds).to_have_count(2)
    expect(kinds.nth(0)).to_have_attribute("data-kind", "web")
    expect(kinds.nth(1)).to_have_attribute("data-kind", "excel")
    with page.expect_response(lambda r: "/links/1/open" in r.url):
        bar.locator(".link-folder").click()
    assert opened == [("reveal", str(document.resolve()))]

    page.goto(f"{server}#kanban?label=バグ")
    expect(bar).to_be_visible()

    shown = {"#?label=バグ&label=調査": "#queue li", "#?label=調査": "#queue li", "#": "#queue li", "#graph?label=バグ": "#graph .graph-isolated-task"}  # fmt: skip
    for hash_, drawn in shown.items():
        page.goto(f"{server}{hash_}")
        expect(page.locator(drawn).first).to_be_visible()
        expect(bar).to_be_hidden()


def test_the_label_panel_links_to_the_notes_of_the_label(
    page: Page, server: str, data: Path, now: datetime, labels: None
) -> None:
    """このラベルのメモ（<m> 件）, before このラベルを編集, shows only for a label of notes and opens the notes with it."""
    add_note(data, NewNote(title="定例", labels=("バグ",)), now)
    add_note(data, NewNote(title="雑談", labels=("バグ",)), now)
    open_task(page, server, 1)

    page.locator("#detail-labels summary", has_text="調査").click()
    expect(page.locator("#label-panel .label-panel-edit")).to_be_visible()
    expect(page.locator("#label-panel .label-panel-notes")).to_be_hidden()
    page.keyboard.press("Escape")

    page.locator("#detail-labels summary", has_text="バグ").click()
    notes = page.locator("#label-panel .label-panel-notes")
    expect(notes).to_have_text("このラベルのメモ（2 件）")
    expect(notes).to_have_attribute("href", "#notes?label=%E3%83%90%E3%82%B0")
    expect(page.locator("#label-panel > a")).to_have_text(
        ["このラベルのメモ（2 件）", "このラベルを編集"]
    )
    notes.click()
    expect(page.locator("#notes")).to_be_visible()
    expect(page.locator("#note-label > summary")).to_have_text("ラベル (1)")
    expect(page.locator("#note-list > li")).to_have_count(2)
