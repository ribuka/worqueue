"""E2E tests of the settings view (the labels and the editor of a name, color, and links) and the chips' colors."""

import re
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from urllib.parse import unquote

import pytest
from playwright.sync_api import Locator, Page, expect
from playwright.sync_api import TimeoutError as PlaywrightTimeoutError

from tests.e2e.conftest import EXPECT_TIMEOUT_SECONDS, WRITE_TIMEOUT_MS
from worqueue.store.label_ops import LabelEdit, edit_label
from worqueue.store.labels import read_labels
from worqueue.store.note_ops import NewNote, add_note
from worqueue.store.ops import NewTask, add_task
from worqueue.store.task import Link, read_task

pytestmark = pytest.mark.e2e


@pytest.fixture
def labels(data: Path, now: datetime) -> None:
    """Make tasks with the labels バグ (2) and 調査 (1), and the label 設計 only in ``labels.yml`` with one link."""
    add_task(data, NewTask(title="a", kind="implement", labels=("バグ", "調査")), now)
    add_task(data, NewTask(title="b", kind="implement", labels=("バグ",)), now)
    edit_label(data, "設計", LabelEdit(add_links=(Link("https://example.com/design", "設計書"),)))


def hash_of(page: Page) -> str:
    """Return the URL's hash, decoded."""
    return unquote(page.evaluate("location.hash"))


def label_row(page: Page, name: str) -> Locator:
    """Return the row of a label in the settings' table."""
    return page.locator(f'#label-table tr[data-name="{name}"]')


def editor(page: Page) -> Locator:
    """Return the open editor of a label."""
    return page.locator("#label-table .label-editor")


def write_and_wait(page: Page, action: Callable[[], None]) -> None:
    """Run an action in the open editor that writes, and wait until the settings read the labels again and redraw.

    The settings' redraw replaces every row, so the editor's row before the action leaving the page tells it.
    Waiting for the network to be idle does not: once the page has been idle, it does not wait again. The redraw is
    waited for as long as ``expect`` waits (Playwright's own wait for a function is 30 seconds).
    """
    row = page.locator("#label-table .label-editor-row").element_handle()
    with page.expect_response(lambda r: r.request.method != "GET", timeout=WRITE_TIMEOUT_MS):
        action()
    page.wait_for_function("row => !row.isConnected", arg=row, timeout=EXPECT_TIMEOUT_SECONDS * 1000)


def test_write_and_wait_waits_until_the_settings_read_the_labels_again(
    page: Page, server: str, data: Path, labels: None, hold_reads: Callable
) -> None:
    """While the settings' read of the labels after a write is held, write_and_wait does not return (it times out)."""
    page.goto(f"{server}#settings?edit=バグ")
    editor(page).locator(".label-link-url").fill("https://example.com/bug")

    def write() -> None:
        with pytest.raises(PlaywrightTimeoutError):
            write_and_wait(page, lambda: editor(page).get_by_role("button", name="追加").click())

    held = hold_reads(re.compile(r"/api/labels$"), write)

    assert read_labels(data)["バグ"].links == (Link("https://example.com/bug"),)
    held.release()
    expect(editor(page).locator(".links a")).to_have_text("https://example.com/bug")


def test_the_gear_opens_the_settings_with_every_label(page: Page, server: str, labels: None) -> None:
    """⚙ opens #settings without the filter: the filter bar and 追加 hide, and every label is a row."""
    page.goto(f"{server}#?label=バグ")

    page.click("#settings-button")

    assert hash_of(page) == "#settings"
    expect(page.locator("#settings")).to_be_visible()
    expect(page.locator("#filters")).to_be_hidden()
    expect(page.locator("#add-button")).to_be_hidden()
    expect(page.locator("#list")).to_be_hidden()
    for button in ("#view-list", "#view-board", "#view-graph"):
        expect(page.locator(button)).to_have_attribute("aria-pressed", "false")
    rows = page.locator("#label-table tr")
    expect(rows).to_have_count(3)
    expect(rows.nth(0)).to_have_attribute("data-name", "バグ")
    expect(rows.nth(1)).to_have_attribute("data-name", "設計")
    expect(rows.nth(2)).to_have_attribute("data-name", "調査")
    expect(label_row(page, "バグ").locator("td")).to_have_text(["バグ", "タスク 2 件・メモ 0 件", "リンク 0", "編集"])
    expect(label_row(page, "設計").locator("td")).to_have_text(["設計", "タスク 0 件・メモ 0 件", "リンク 1", "編集"])
    expect(page.locator("#count")).to_have_text("2 件")

    page.click("#view-list")

    assert hash_of(page) == ""
    expect(page.locator("#queue li")).to_have_count(2)
    expect(page.locator("#filters")).to_be_visible()
    expect(page.locator("#filter-clear")).to_be_visible()
    expect(page.locator("#filter-clear")).to_be_disabled()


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
    write_and_wait(page, lambda: editor(page).get_by_role("button", name="追加").click())

    expect(editor(page).locator(".links li .link-name")).to_have_text("見積")
    expect(editor(page).get_by_role("button", name="開く", exact=True)).to_have_class(re.compile(r"\bicon-button\b"))
    expect(editor(page).locator(".link-open svg")).to_have_count(1)
    expect(editor(page).locator(".links li > :first-child")).to_have_attribute("data-kind", "excel")
    expect(editor(page).locator(".links li > :last-child")).to_have_text("外す")
    expect(label_row(page, "バグ").locator("td").nth(2)).to_have_text("リンク 1")
    expect(label_row(page, "バグ").get_by_role("button")).to_have_text("閉じる")
    assert read_labels(data)["バグ"].links == (Link(str(document), "見積"),)

    with page.expect_response(lambda r: "/links/0/open" in r.url):
        editor(page).locator(".link-open").click()
    assert opened == [("open", str(document.resolve()))]

    page.reload()
    expect(editor(page).locator(".links li .link-name")).to_have_text("見積")

    write_and_wait(page, lambda: editor(page).get_by_role("button", name="外す").click())

    expect(editor(page).locator(".links")).to_have_text("なし")
    assert "バグ" not in read_labels(data)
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
    edit_label(data, "設計", LabelEdit(add_links=(Link("https://b"),)))
    page.goto(f"{server}#settings?edit=設計")
    expect(editor(page).locator(".links a")).to_have_text(["設計書", "https://b"])

    editor(page).locator(".label-link-url").fill("https://example.com/design")
    editor(page).locator(".label-link-title").fill("新しい名前")
    write_and_wait(page, lambda: editor(page).get_by_role("button", name="追加").click())

    expect(editor(page).locator(".links a")).to_have_text(["新しい名前", "https://b"])
    assert read_labels(data)["設計"].links == (Link("https://example.com/design", "新しい名前"), Link("https://b"))


def test_adding_an_invalid_link_shows_the_error_and_keeps_what_was_typed(
    page: Page, server: str, data: Path, labels: None
) -> None:
    """A location the server refuses shows its message in the error bar, and nothing is written."""
    page.goto(f"{server}#settings?edit=バグ")
    editor(page).locator(".label-link-url").fill("relative")

    editor(page).get_by_role("button", name="追加").click()

    expect(page.locator("#error")).to_have_text("リンクは http(s):// の URL か絶対パスにしてください: relative")
    expect(editor(page).locator(".label-link-url")).to_have_value("relative")
    assert "バグ" not in read_labels(data)


# A dark color (GitHub's bug), whose chips read in white, and a light one, whose chips read in black.
DARK, DARK_RGB = "#d73a4a", "rgb(215, 58, 74)"
LIGHT, LIGHT_RGB = "#f9f9a0", "rgb(249, 249, 160)"
WHITE, BLACK = "rgb(255, 255, 255)", "rgb(0, 0, 0)"


@pytest.fixture
def colored(data: Path, now: datetime) -> None:
    """Make a task with the labels バグ (dark), 薄い (light), and 調査 (no color)."""
    add_task(data, NewTask(title="a", kind="implement", labels=("バグ", "薄い", "調査")), now)
    edit_label(data, "バグ", LabelEdit(color=DARK))
    edit_label(data, "薄い", LabelEdit(color=LIGHT))


def expect_colors(chip: Locator, background: str, text: str) -> None:
    """Expect a chip's background and text colors."""
    expect(chip).to_have_css("background-color", background)
    expect(chip).to_have_css("color", text)


@pytest.mark.usefixtures("colored")
def test_a_chip_of_a_label_with_a_color_has_it_everywhere(page: Page, server: str) -> None:
    """A label's color is its chips' background, read in black or white, on the list, the detail panel, and the board.

    A label without a color keeps its class ``label-<n>``.
    """
    page.goto(server)
    row = page.locator('#queue li[data-id="1"]')
    expect_colors(row.locator(".label", has_text="バグ"), DARK_RGB, WHITE)
    expect_colors(row.locator(".label", has_text="薄い"), LIGHT_RGB, BLACK)
    expect(row.locator(".label", has_text="調査")).to_have_class(re.compile(r"\blabel-[0-7]\b"))
    expect(row.locator(".label", has_text="バグ")).not_to_have_class(re.compile(r"\blabel-[0-7]\b"))

    row.locator(".issue-title").click()
    expect_colors(page.locator("#detail-labels summary", has_text="バグ"), DARK_RGB, WHITE)
    expect_colors(page.locator("#detail-labels summary", has_text="薄い"), LIGHT_RGB, BLACK)

    page.click("#view-board")
    card = page.locator('#board .card[data-id="1"]')
    expect_colors(card.locator(".label", has_text="バグ"), DARK_RGB, WHITE)
    expect_colors(card.locator(".label", has_text="薄い"), LIGHT_RGB, BLACK)


def confirm_dialog(page: Page) -> Locator:
    """Return the confirmation dialog."""
    return page.locator("#confirm-dialog")


def test_renaming_to_a_new_name_writes_at_once_and_opens_its_editor(page: Page, server: str, data: Path, now: datetime) -> None:
    """名前を変える with a name that is not a label renames without asking; the hash opens the new name's editor."""
    add_task(data, NewTask(title="a", kind="implement", labels=("Bug",)), now)
    page.goto(f"{server}#settings?edit=Bug")
    rename = editor(page).get_by_role("button", name="名前を変える")
    expect(rename).to_be_disabled()

    editor(page).locator(".label-name").fill(" バグ ")
    expect(rename).to_be_enabled()
    rename.click()

    expect(label_row(page, "バグ")).to_be_visible()
    expect(editor(page).locator(".label-name")).to_have_value("バグ")
    assert hash_of(page) == "#settings?edit=バグ"
    expect(confirm_dialog(page)).to_be_hidden()
    assert read_task(data, 1).labels == ("バグ",)


def test_renaming_to_an_existing_name_asks_before_merging(page: Page, server: str, data: Path, now: datetime) -> None:
    """A name that is a label asks first: やめる writes nothing, まとめる (red with white text) merges the two."""
    add_task(data, NewTask(title="a", kind="implement", labels=("bug",)), now)
    add_task(data, NewTask(title="b", kind="implement", labels=("バグ",)), now)
    edit_label(data, "bug", LabelEdit(add_links=(Link("https://a"),)))
    page.goto(f"{server}#settings?edit=bug")
    editor(page).locator(".label-name").fill("バグ")

    editor(page).get_by_role("button", name="名前を変える").click()

    expect(confirm_dialog(page).locator("#confirm-title")).to_have_text("「バグ」はもうあります")
    expect(confirm_dialog(page).locator("#confirm-message")).to_have_text("「bug」を付けた 1 件のタスクと 0 件のメモを「バグ」にまとめ、リンクも合わせます")
    expect(page.locator("#confirm-back")).to_have_text("やめる")
    expect(page.locator("#confirm-back")).to_be_focused()
    page.click("#confirm-back")
    expect(confirm_dialog(page)).to_be_hidden()
    assert read_task(data, 1).labels == ("bug",)

    editor(page).get_by_role("button", name="名前を変える").click()
    merge = page.locator("#confirm-proceed")
    expect(merge).to_have_text("まとめる")
    expect_colors(merge, "rgb(207, 34, 46)", WHITE)
    merge.click()

    expect(label_row(page, "bug")).to_have_count(0)
    expect(label_row(page, "バグ").locator("td").nth(1)).to_have_text("タスク 2 件・メモ 0 件")
    assert hash_of(page) == "#settings?edit=バグ"
    assert read_task(data, 1).labels == ("バグ",)
    assert read_labels(data)["バグ"].links == (Link("https://a"),)


@pytest.mark.usefixtures("labels")
def test_choosing_a_color_paints_the_chip_and_auto_takes_it_out(
    page: Page, server: str, data: Path, style: Callable[[Locator, str], str]
) -> None:
    """A color chosen is written and paints the chip; 自動に戻す (only while there is a color) goes back to the class."""
    page.goto(f"{server}#settings?edit=バグ")
    auto = editor(page).get_by_role("button", name="自動に戻す")
    expect(auto).to_be_disabled()
    background = style(label_row(page, "バグ").locator(".label"), "backgroundColor")
    red, green, blue = (int(c) for c in re.findall(r"\d+", background))
    expect(editor(page).locator(".label-color")).to_have_value(f"#{red:02x}{green:02x}{blue:02x}")

    write_and_wait(page, lambda: editor(page).locator(".label-color").fill("#D73A4A"))

    expect_colors(label_row(page, "バグ").locator(".label"), DARK_RGB, WHITE)
    expect(auto).to_be_enabled()
    assert read_labels(data)["バグ"].color == DARK

    write_and_wait(page, lambda: editor(page).get_by_role("button", name="自動に戻す").click())

    expect(label_row(page, "バグ").locator(".label")).to_have_class(re.compile(r"\blabel-[0-7]\b"))
    assert "バグ" not in read_labels(data)


@pytest.mark.usefixtures("labels")
def test_deleting_asks_with_the_count_and_closes_the_editor(page: Page, server: str, data: Path) -> None:
    """削除 asks naming how many tasks have the label; 削除する takes it off them and the hash closes the editor."""
    page.goto(f"{server}#settings?edit=バグ")
    expect(editor(page).get_by_role("button", name="削除")).to_have_class(re.compile(r"\bdanger\b"))

    editor(page).get_by_role("button", name="削除").click()

    expect(page.locator("#confirm-message")).to_have_text("ラベル「バグ」を 2 件のタスクと 0 件のメモから外し、リンクと色も消します")
    expect(page.locator("#confirm-proceed")).to_have_text("削除する")
    page.click("#confirm-proceed")

    expect(label_row(page, "バグ")).to_have_count(0)
    assert hash_of(page) == "#settings"
    assert [read_task(data, task_id).labels for task_id in (1, 2)] == [("調査",), ()]

    page.goto(f"{server}#settings?edit=設計")
    editor(page).get_by_role("button", name="削除").click()
    expect(page.locator("#confirm-message")).to_have_text("ラベル「設計」のリンクと色を消します")


@pytest.mark.usefixtures("colored")
def test_an_older_read_of_the_labels_answered_late_keeps_the_new_color(
    page: Page, server: str, data: Path, hold_reads: Callable
) -> None:
    """An older read of the labels answered after a color change's refresh does not put the old color back.

    The older read is the detail panel's picker, opened before the change.
    """
    page.goto(server)
    page.locator('#queue li[data-id="1"] .issue-title').click()
    page.click("#detail-edit")
    held = hold_reads(re.compile(r"/api/labels$"), lambda: page.click("#edit-labels"), at_most=1)
    route = held.routes[0]
    old = route.fetch()  # the labels before the change
    page.evaluate("location.hash = '#settings?edit=薄い'")
    with page.expect_response(lambda r: r.request.method == "PATCH"):
        editor(page).locator(".label-color").fill("#0e8a16")
    expect_colors(label_row(page, "薄い").locator(".label"), "rgb(14, 138, 22)", WHITE)

    route.fulfill(response=old)

    expect(page.locator("#edit-labels-menu .picker-item")).to_have_count(3)
    expect_colors(label_row(page, "薄い").locator(".label"), "rgb(14, 138, 22)", WHITE)
    expect_colors(page.locator("#edit-labels-chips .label", has_text="薄い"), "rgb(14, 138, 22)", WHITE)


def test_the_label_table_counts_the_notes_and_links_to_them(
    page: Page, server: str, data: Path, now: datetime, labels: None
) -> None:
    """The count of a label is `タスク <n> 件・メモ <m> 件`, and its merge and deletion name the notes too.

    The notes' count is a link to #notes?label=<name> when 1 or more.
    """
    add_note(data, NewNote(title="定例", labels=("バグ", "議事録")), now)
    page.goto(f"{server}#settings")

    counts = label_row(page, "バグ").locator("td").nth(1)
    expect(counts).to_have_text("タスク 2 件・メモ 1 件")
    expect(counts.locator("a")).to_have_attribute(
        "href", "#notes?label=%E3%83%90%E3%82%B0"
    )
    expect(label_row(page, "議事録").locator("td").nth(1)).to_have_text(
        "タスク 0 件・メモ 1 件"
    )
    expect(label_row(page, "調査").locator("td").nth(1).locator("a")).to_have_count(0)

    label_row(page, "議事録").locator(".label-edit").click()
    editor(page).locator(".label-name").fill("バグ")
    editor(page).locator(".label-rename").click()
    expect(page.locator("#confirm-message")).to_have_text(
        "「議事録」を付けた 0 件のタスクと 1 件のメモを「バグ」にまとめ、リンクも合わせます"
    )
    page.click("#confirm-back")
    editor(page).locator(".label-delete").click()
    expect(page.locator("#confirm-message")).to_have_text(
        "ラベル「議事録」を 0 件のタスクと 1 件のメモから外し、リンクと色も消します"
    )
    page.click("#confirm-back")

    counts.locator("a").click()
    expect(page.locator("#notes")).to_be_visible()
    expect(page.locator("#note-list > li")).to_have_count(1)
