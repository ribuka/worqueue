"""E2E tests of the settings view: opening it from the top bar, the table of the labels, and the editor of their links."""

from datetime import datetime
from pathlib import Path
from urllib.parse import unquote

import pytest
from playwright.sync_api import Locator, Page, expect

from worqueue.store.labels import read_label_links
from worqueue.store.ops import LinkEdit, NewTask, add_task, edit_label_links
from worqueue.store.task import Link

pytestmark = pytest.mark.e2e


@pytest.fixture
def labels(data: Path, now: datetime) -> None:
    """Make tasks with the labels バグ (2) and 調査 (1), and the label 設計 only in ``labels.yml`` with one link."""
    add_task(data, NewTask(title="a", kind="implement", labels=("バグ", "調査")), now)
    add_task(data, NewTask(title="b", kind="implement", labels=("バグ",)), now)
    edit_label_links(data, "設計", LinkEdit(add_links=(Link("https://example.com/design", "設計書"),)))


def hash_of(page: Page) -> str:
    """Return the URL's hash, decoded."""
    return unquote(page.evaluate("location.hash"))


def label_row(page: Page, name: str) -> Locator:
    """Return the row of a label in the settings' table."""
    return page.locator(f'#label-table tr[data-name="{name}"]')


def editor(page: Page) -> Locator:
    """Return the open editor of a label's links."""
    return page.locator("#label-table .label-editor")


def write_and_wait(page: Page, button: Locator) -> None:
    """Press a button that changes a label's links and wait until the settings read the labels again."""
    with page.expect_response(lambda r: r.request.method == "PATCH"):
        button.click()
    page.wait_for_load_state("networkidle")


def test_the_gear_opens_the_settings_with_every_label(page: Page, server: str, labels: None) -> None:
    """⚙ opens #settings without the filter: the filter bar and the add form hide, and every label is a row."""
    page.goto(f"{server}#?label=バグ")
    expect(page.locator("#label-links")).to_be_hidden()

    page.click("#settings-button")

    assert hash_of(page) == "#settings"
    expect(page.locator("#settings")).to_be_visible()
    expect(page.locator("#filters")).to_be_hidden()
    expect(page.locator("#add-form")).to_be_hidden()
    expect(page.locator("#list")).to_be_hidden()
    for button in ("#view-list", "#view-board", "#view-graph"):
        expect(page.locator(button)).to_have_attribute("aria-pressed", "false")
    rows = page.locator("#label-table tr")
    expect(rows).to_have_count(3)
    expect(rows.nth(0)).to_have_attribute("data-name", "バグ")
    expect(rows.nth(1)).to_have_attribute("data-name", "設計")
    expect(rows.nth(2)).to_have_attribute("data-name", "調査")
    expect(label_row(page, "バグ").locator("td")).to_have_text(["バグ", "2 件", "リンク 0", "編集"])
    expect(label_row(page, "設計").locator("td")).to_have_text(["設計", "0 件", "リンク 1", "編集"])
    expect(page.locator("#count")).to_have_text("2 件")

    page.click("#view-list")

    assert hash_of(page) == ""
    expect(page.locator("#queue li")).to_have_count(2)
    expect(page.locator("#filters")).to_be_visible()
    expect(page.locator("#filter-clear")).to_be_hidden()


def test_the_settings_without_labels_say_so(page: Page, server: str) -> None:
    """Without any label, the table is empty and says ラベルはありません."""
    page.goto(f"{server}#settings")

    expect(page.locator("#label-table-empty")).to_have_text("ラベルはありません")
    expect(page.locator("#label-table tr")).to_have_count(0)


def test_the_editor_adds_opens_and_removes_links_writing_each_time(
    page: Page, server: str, data: Path, labels: None, tmp_path: Path, opened: list[tuple[str, str]]
) -> None:
    """編集 opens the editor in the hash; 追加 and 外す write labels.yml at once; 開く asks the server to open."""
    document = tmp_path / "見積.xlsx"
    document.write_bytes(b"")
    page.goto(f"{server}#settings")

    label_row(page, "バグ").get_by_role("button", name="編集").click()

    assert hash_of(page) == "#settings?edit=バグ"
    expect(editor(page).locator(".links")).to_have_text("なし")
    expect(editor(page).locator(".label-link-title")).to_have_attribute("placeholder", "表示名（任意）")
    editor(page).locator(".label-link-url").fill(str(document))
    editor(page).locator(".label-link-title").fill("見積")
    write_and_wait(page, editor(page).get_by_role("button", name="追加"))

    expect(editor(page).locator(".links li .link-name")).to_have_text("見積")
    expect(label_row(page, "バグ").locator("td").nth(2)).to_have_text("リンク 1")
    expect(label_row(page, "バグ").get_by_role("button")).to_have_text("閉じる")
    assert read_label_links(data)["バグ"] == (Link(str(document), "見積"),)

    with page.expect_response(lambda r: "/links/0/open" in r.url):
        editor(page).locator(".link-open").click()
    assert opened == [("open", str(document.resolve()))]

    page.reload()
    expect(editor(page).locator(".links li .link-name")).to_have_text("見積")

    write_and_wait(page, editor(page).get_by_role("button", name="外す"))

    expect(editor(page).locator(".links")).to_have_text("なし")
    assert "バグ" not in read_label_links(data)
    expect(page.locator("#error")).to_be_hidden()


def test_one_editor_is_open_at_a_time_and_closes_again(page: Page, server: str, labels: None) -> None:
    """編集 of another row moves the editor there; 閉じる closes it; an unknown name in the hash opens none."""
    page.goto(f"{server}#settings?edit=設計")
    expect(editor(page).locator(".links a")).to_have_text("設計書")

    label_row(page, "調査").get_by_role("button", name="編集").click()

    assert hash_of(page) == "#settings?edit=調査"
    expect(editor(page)).to_have_count(1)
    expect(page.locator("#label-table tr").nth(3)).to_have_class("label-editor-row")
    label_row(page, "調査").get_by_role("button", name="閉じる").click()

    assert hash_of(page) == "#settings"
    expect(editor(page)).to_have_count(0)

    page.goto(f"{server}#settings?edit=無い")
    expect(page.locator("#label-table tr")).to_have_count(3)
    expect(editor(page)).to_have_count(0)


def test_adding_a_location_already_there_replaces_its_name(page: Page, server: str, data: Path, labels: None) -> None:
    """追加 of a location the label has replaces that link's name where it is, as ``--add-link`` does."""
    edit_label_links(data, "設計", LinkEdit(add_links=(Link("https://b"),)))
    page.goto(f"{server}#settings?edit=設計")
    expect(editor(page).locator(".links a")).to_have_text(["設計書", "https://b"])

    editor(page).locator(".label-link-url").fill("https://example.com/design")
    editor(page).locator(".label-link-title").fill("新しい名前")
    write_and_wait(page, editor(page).get_by_role("button", name="追加"))

    expect(editor(page).locator(".links a")).to_have_text(["新しい名前", "https://b"])
    assert read_label_links(data)["設計"] == (Link("https://example.com/design", "新しい名前"), Link("https://b"))


def test_adding_an_invalid_link_shows_the_error_and_keeps_what_was_typed(
    page: Page, server: str, data: Path, labels: None
) -> None:
    """A location the server refuses shows its message in the error bar, and nothing is written."""
    page.goto(f"{server}#settings?edit=バグ")
    editor(page).locator(".label-link-url").fill("relative")

    editor(page).get_by_role("button", name="追加").click()

    expect(page.locator("#error")).to_have_text("リンクは http(s):// の URL か絶対パスにしてください: relative")
    expect(editor(page).locator(".label-link-url")).to_have_value("relative")
    assert "バグ" not in read_label_links(data)
