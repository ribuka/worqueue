"""E2E tests of the buckets in the settings view: their table, renaming, and merging into a bucket after asking."""

import json
import re
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from urllib.parse import unquote

import pytest
from playwright.sync_api import Locator, Page, Request, expect

from worqueue.store.bucket_ops import BucketEdit, edit_bucket
from worqueue.store.buckets import read_buckets
from worqueue.store.note_ops import NewNote, add_note
from worqueue.store.ops import NewTask, add_task, close_task
from worqueue.store.task import Link, read_task

pytestmark = pytest.mark.e2e


@pytest.fixture
def buckets(data: Path, now: datetime) -> None:
    """Make 1 and the closed 2 in 案件B, 3 in 案件A, 4 in a/b, and 5 without a bucket."""
    add_task(data, NewTask(title="a", kind="implement", bucket="案件B"), now)
    add_task(data, NewTask(title="b", kind="implement", bucket="案件B"), now)
    add_task(data, NewTask(title="c", kind="implement", bucket="案件A"), now)
    add_task(data, NewTask(title="d", kind="implement", bucket="a/b"), now)
    add_task(data, NewTask(title="e", kind="implement"), now)
    close_task(data, 2, "done", None, now)


def bucket_row(page: Page, name: str) -> Locator:
    """Return the row of a bucket in the settings' table."""
    return page.locator(f'#bucket-table tr[data-name="{name}"]')


def rename_button(page: Page, name: str) -> Locator:
    """Return 名前を変える of a bucket."""
    return bucket_row(page, name).locator(".bucket-rename")


def record_renames(page: Page) -> list[tuple[str, dict]]:
    """Return the list the renames the page sends are appended to: the URL's path and the body."""
    renames: list[tuple[str, dict]] = []

    def record(request: Request) -> None:
        if request.method == "POST" and "/api/buckets/" in request.url:
            renames.append((request.url.split("/api/buckets/", 1)[1], json.loads(request.post_data or "{}")))

    page.on("request", record)
    return renames


def buckets_answer(name: str) -> str:
    """Return the body of GET /api/buckets with one bucket without links, `name`."""
    bucket = {"name": name, "count": 1, "note_count": 0, "links": []}
    return json.dumps({"buckets": [bucket], "version": "none"})


def open_settings(page: Page, server: str) -> None:
    """Open the settings and wait until the buckets are drawn."""
    page.goto(f"{server}#settings")
    page.wait_for_load_state("networkidle")


@pytest.mark.usefixtures("buckets")
def test_the_settings_list_every_bucket_after_the_labels(page: Page, server: str) -> None:
    """バケット follows ラベル; each bucket (closed tasks counted) has its count, its name to edit, and 名前を変える."""
    open_settings(page, server)

    expect(page.locator("#settings h2")).to_have_text(["ラベル", "バケット"])
    rows = page.locator("#bucket-table tr")
    expect(rows).to_have_count(3)
    assert rows.evaluate_all("rows => rows.map(r => r.dataset.name)") == ["a/b", "案件A", "案件B"]
    expect(bucket_row(page, "案件B").locator("td").nth(0)).to_have_text("案件B")
    expect(bucket_row(page, "案件B").locator("td").nth(1)).to_have_text("タスク 2 件・メモ 0 件")
    expect(bucket_row(page, "案件B").locator(".bucket-name")).to_have_value("案件B")
    expect(rename_button(page, "案件B")).to_have_attribute("type", "button")
    expect(rename_button(page, "案件B")).to_have_text("名前を変える")
    expect(page.locator("#bucket-table-empty")).to_be_hidden()
    assert page.evaluate("location.hash") == "#settings"


def test_the_settings_without_buckets_say_so(page: Page, server: str, data: Path, now: datetime) -> None:
    """No task with a bucket: バケットはありません."""
    add_task(data, NewTask(title="a", kind="implement"), now)
    open_settings(page, server)

    expect(page.locator("#bucket-table-empty")).to_have_text("バケットはありません")
    expect(page.locator("#bucket-table-empty")).to_be_visible()
    expect(page.locator("#bucket-table tr")).to_have_count(0)


@pytest.mark.usefixtures("buckets")
def test_rename_can_be_pressed_only_for_a_new_name(page: Page, server: str) -> None:
    """名前を変える is disabled while the name typed (stripped) is empty or the current one."""
    open_settings(page, server)
    name = bucket_row(page, "案件A").locator(".bucket-name")
    rename = rename_button(page, "案件A")
    expect(rename).to_be_disabled()

    name.fill("案件C")
    expect(rename).to_be_enabled()
    name.fill(" 案件A ")
    expect(rename).to_be_disabled()
    name.fill("  ")
    expect(rename).to_be_disabled()


@pytest.mark.usefixtures("buckets")
def test_renaming_to_a_new_name_writes_at_once(page: Page, server: str, data: Path) -> None:
    """A name that is not a bucket is sent without asking (merge false), the closed tasks too; the table is read again."""
    renames = record_renames(page)
    open_settings(page, server)
    bucket_row(page, "案件B").locator(".bucket-name").fill(" 案件C ")
    rename_button(page, "案件B").click()

    expect(bucket_row(page, "案件C").locator("td").nth(1)).to_have_text("タスク 2 件・メモ 0 件")
    expect(bucket_row(page, "案件B")).to_have_count(0)
    expect(page.locator("#confirm-dialog")).to_be_hidden()
    assert renames == [("%E6%A1%88%E4%BB%B6B/rename", {"name": "案件C", "merge": False})]
    assert read_task(data, 1).bucket == "案件C"
    assert read_task(data, 2).bucket == "案件C"


@pytest.mark.usefixtures("buckets")
def test_a_name_with_a_slash_is_sent_encoded(page: Page, server: str, data: Path) -> None:
    """The name in the path is percent-encoded, "/" too."""
    renames = record_renames(page)
    open_settings(page, server)
    bucket_row(page, "a/b").locator(".bucket-name").fill("c")
    rename_button(page, "a/b").click()

    expect(bucket_row(page, "c")).to_have_count(1)
    assert renames[0][0] == "a%2Fb/rename"
    assert read_task(data, 4).bucket == "c"


@pytest.mark.usefixtures("buckets")
def test_renaming_to_an_existing_name_asks_before_merging(page: Page, server: str, data: Path) -> None:
    """A name that is a bucket asks first: やめる sends nothing, まとめる merges the two (merge true)."""
    renames = record_renames(page)
    open_settings(page, server)
    bucket_row(page, "案件B").locator(".bucket-name").fill("案件A")
    rename_button(page, "案件B").click()

    dialog = page.locator("#confirm-dialog")
    expect(dialog.locator("#confirm-title")).to_have_text("「案件A」はもうあります")
    expect(dialog.locator("#confirm-message")).to_have_text(
        "「案件B」の 2 件のタスクと 0 件のメモを「案件A」にまとめ、リンクも合わせます"
    )
    expect(page.locator("#confirm-back")).to_have_text("やめる")
    expect(page.locator("#confirm-back")).to_be_focused()
    expect(page.locator("#confirm-proceed")).to_have_text("まとめる")
    expect(page.locator("#confirm-proceed")).to_contain_class("danger")
    page.click("#confirm-back")
    expect(dialog).to_be_hidden()
    page.wait_for_timeout(300)  # a rename would have been sent by now
    assert renames == []
    assert read_task(data, 1).bucket == "案件B"
    expect(bucket_row(page, "案件B").locator(".bucket-name")).to_have_value("案件A")

    rename_button(page, "案件B").click()
    page.click("#confirm-proceed")

    expect(bucket_row(page, "案件B")).to_have_count(0)
    expect(bucket_row(page, "案件A").locator("td").nth(1)).to_have_text("タスク 3 件・メモ 0 件")
    assert renames == [("%E6%A1%88%E4%BB%B6B/rename", {"name": "案件A", "merge": True})]
    assert [read_task(data, task_id).bucket for task_id in (1, 2, 3)] == ["案件A", "案件A", "案件A"]


@pytest.mark.usefixtures("buckets")
def test_a_refused_name_shows_the_error_and_keeps_what_was_typed(page: Page, server: str, data: Path) -> None:
    """The server's 400 for a name it refuses is in the error bar; the name typed stays."""
    open_settings(page, server)
    name = bucket_row(page, "案件A").locator(".bucket-name")
    name.fill("None")
    rename_button(page, "案件A").click()

    expect(page.locator("#error")).to_have_text("バケットを「None」にはできません: None")
    expect(name).to_have_value("None")
    assert read_task(data, 3).bucket == "案件A"


@pytest.mark.usefixtures("buckets")
def test_a_rename_reads_the_list_and_the_sidebar_again(page: Page, server: str) -> None:
    """After a rename, the sidebar and the filter bar of the list show the new name."""
    open_settings(page, server)
    bucket_row(page, "案件A").locator(".bucket-name").fill("案件Z")
    rename_button(page, "案件A").click()

    expect(page.locator('#sidebar-bucket .sidebar-row[data-bucket="案件Z"]')).to_have_count(1)
    page.click("#view-list")
    expect(page.locator('#queue li[data-id="3"] .issue-meta')).to_contain_text("案件Z")


@pytest.mark.usefixtures("buckets")
def test_only_the_latest_read_of_the_buckets_is_drawn(page: Page, server: str, hold_reads: Callable) -> None:
    """A read started when the settings were opened, answered after a later one, is dropped."""
    page.goto(server)
    page.wait_for_load_state("networkidle")  # the page's own read of the buckets, for the filter bar's links

    def open_settings_twice() -> None:
        page.goto(f"{server}#settings")
        page.goto(f"{server}#settings?edit=x")

    held = hold_reads(re.compile(r"/api/buckets$"), open_settings_twice, count=2).routes
    assert len(held) == 2

    held[1].fulfill(content_type="application/json", body=buckets_answer("新しい"))
    expect(bucket_row(page, "新しい")).to_have_count(1)
    with page.expect_response("**/api/buckets"):
        held[0].fulfill(content_type="application/json", body=buckets_answer("古い"))
    page.wait_for_timeout(300)  # the late answer would have been drawn by now
    expect(page.locator("#bucket-table tr")).to_have_count(1)
    expect(bucket_row(page, "新しい")).to_have_count(1)


@pytest.mark.usefixtures("buckets")
def test_the_bucket_table_counts_the_notes_and_links_to_them(
    page: Page, server: str, data: Path, now: datetime
) -> None:
    """The count of a bucket is `タスク <n> 件・メモ <m> 件`, and its merge names the notes too.

    The notes' count is a link to #notes?bucket=<name> when 1 or more.
    """
    add_note(data, NewNote(title="定例", bucket="案件B"), now)
    add_note(data, NewNote(title="雑談", bucket="案件B"), now)
    open_settings(page, server)

    counts = bucket_row(page, "案件B").locator("td").nth(1)
    expect(counts).to_have_text("タスク 2 件・メモ 2 件")
    expect(counts.locator("a")).to_have_attribute(
        "href", "#notes?bucket=%E6%A1%88%E4%BB%B6B"
    )
    expect(bucket_row(page, "案件A").locator("td").nth(1).locator("a")).to_have_count(0)

    bucket_row(page, "案件B").locator(".bucket-name").fill("案件A")
    rename_button(page, "案件B").click()
    expect(page.locator("#confirm-message")).to_have_text(
        "「案件B」の 2 件のタスクと 2 件のメモを「案件A」にまとめ、リンクも合わせます"
    )
    page.click("#confirm-back")

    counts.locator("a").click()
    expect(page.locator("#notes")).to_be_visible()
    expect(page.locator("#note-bucket > summary")).to_have_text("バケット: 案件B")
    expect(page.locator("#note-list > li")).to_have_count(2)


def hash_of(page: Page) -> str:
    """Return the URL's hash, decoded."""
    return unquote(page.evaluate("location.hash"))


def bucket_editor(page: Page) -> Locator:
    """Return the open editor of a bucket."""
    return page.locator("#bucket-table .bucket-editor")


def links_count(page: Page, name: str) -> Locator:
    """Return the cell of how many links a bucket has."""
    return bucket_row(page, name).locator("td").nth(2)


@pytest.mark.usefixtures("buckets")
def test_the_bucket_editor_adds_renames_opens_and_removes_links_writing_each_time(
    page: Page, server: str, data: Path, tmp_path: Path, opened: list[tuple[str, str]]
) -> None:
    """編集 opens the editor in the hash; 追加 (a location already there renames it) and 外す write buckets.yml at once."""
    document = tmp_path / "見積.xlsx"
    document.write_bytes(b"")
    open_settings(page, server)
    expect(links_count(page, "案件B")).to_have_text("リンク 0")
    toggle = bucket_row(page, "案件B").locator(".bucket-edit")
    expect(toggle).to_have_attribute("type", "button")

    toggle.click()

    assert hash_of(page) == "#settings?bucket=案件B"
    expect(page.locator("#bucket-table tr").nth(3)).to_have_class("bucket-editor-row")
    expect(bucket_editor(page).locator("h3")).to_have_text("リンク")
    expect(bucket_editor(page).locator(".links")).to_have_text("なし")
    expect(bucket_editor(page).locator(".bucket-link-title")).to_have_attribute("placeholder", "表示名（任意）")
    bucket_editor(page).locator(".bucket-link-url").fill("https://example.com/x")
    bucket_editor(page).locator(".bucket-link-title").fill("ポータル")
    bucket_editor(page).get_by_role("button", name="追加").click()
    expect(links_count(page, "案件B")).to_have_text("リンク 1")
    bucket_editor(page).locator(".bucket-link-url").fill(str(document))
    bucket_editor(page).locator(".bucket-link-url").press("Enter")

    expect(links_count(page, "案件B")).to_have_text("リンク 2")
    expect(bucket_editor(page).locator(".links a")).to_have_text("ポータル")
    expect(bucket_editor(page).locator(".links .link-name")).to_have_text(str(document))
    expect(bucket_editor(page).locator(".links li > :last-child")).to_have_text(["外す", "外す"])
    expect(bucket_row(page, "案件B").locator(".bucket-edit")).to_have_text("閉じる")
    assert read_buckets(data)["案件B"] == (Link("https://example.com/x", "ポータル"), Link(str(document)))

    bucket_editor(page).locator(".bucket-link-url").fill("https://example.com/x")
    bucket_editor(page).locator(".bucket-link-title").fill("新しい名前")
    bucket_editor(page).get_by_role("button", name="追加").click()
    expect(bucket_editor(page).locator(".links a")).to_have_text("新しい名前")
    assert read_buckets(data)["案件B"] == (Link("https://example.com/x", "新しい名前"), Link(str(document)))

    with page.expect_response(lambda r: "/api/buckets/%E6%A1%88%E4%BB%B6B/links/1/open" in r.url):
        bucket_editor(page).locator(".link-open").click()
    assert opened == [("open", str(document.resolve()))]

    page.reload()
    bucket_editor(page).get_by_role("button", name="外す").first.click()
    expect(links_count(page, "案件B")).to_have_text("リンク 1")
    expect(bucket_editor(page).locator(".links .link-name")).to_have_text(str(document))
    assert read_buckets(data)["案件B"] == (Link(str(document)),)
    bucket_editor(page).get_by_role("button", name="外す").click()

    expect(links_count(page, "案件B")).to_have_text("リンク 0")
    expect(bucket_editor(page).locator(".links")).to_have_text("なし")
    assert "案件B" not in read_buckets(data)
    expect(page.locator("#error")).to_be_hidden()

    bucket_row(page, "案件B").locator(".bucket-edit").click()
    assert hash_of(page) == "#settings"
    expect(bucket_editor(page)).to_have_count(0)


@pytest.mark.usefixtures("buckets")
def test_one_editor_of_a_label_or_a_bucket_is_open_at_a_time(page: Page, server: str, data: Path, now: datetime) -> None:
    """編集 of a label closes the editor of a bucket, and back; an unknown bucket in the hash opens none."""
    add_task(data, NewTask(title="f", kind="implement", labels=("バグ",)), now)
    page.goto(f"{server}#settings?bucket=案件A")
    expect(bucket_editor(page)).to_have_count(1)

    page.locator('#label-table tr[data-name="バグ"] .label-edit').click()

    assert hash_of(page) == "#settings?edit=バグ"
    expect(page.locator("#label-table .label-editor")).to_have_count(1)
    expect(bucket_editor(page)).to_have_count(0)
    bucket_row(page, "a/b").locator(".bucket-edit").click()

    assert hash_of(page) == "#settings?bucket=a/b"
    expect(bucket_editor(page)).to_have_count(1)
    expect(page.locator("#bucket-table tr").nth(1)).to_have_class("bucket-editor-row")
    expect(page.locator("#label-table .label-editor")).to_have_count(0)

    page.goto(f"{server}#settings?bucket=無い")
    expect(page.locator("#bucket-table tr")).to_have_count(3)
    expect(bucket_editor(page)).to_have_count(0)


@pytest.mark.usefixtures("buckets")
def test_renaming_a_bucket_whose_editor_is_open_keeps_it_open(page: Page, server: str, data: Path) -> None:
    """The editor of a bucket renamed moves to the new name in the hash, and stays open."""
    edit_bucket(data, "案件A", BucketEdit(add_links=(Link("https://a"),)))
    page.goto(f"{server}#settings?bucket=案件A")
    expect(bucket_editor(page).locator(".links a")).to_have_text("https://a")

    bucket_row(page, "案件A").locator(".bucket-name").fill("案件Z")
    rename_button(page, "案件A").click()

    expect(bucket_row(page, "案件Z").locator(".bucket-edit")).to_have_text("閉じる")
    assert hash_of(page) == "#settings?bucket=案件Z"
    expect(bucket_editor(page).locator(".links a")).to_have_text("https://a")
    assert read_buckets(data) == {"案件Z": (Link("https://a"),)}


@pytest.mark.usefixtures("buckets")
def test_merging_buckets_says_the_links_are_merged_too(page: Page, server: str) -> None:
    """The question before merging names the links."""
    open_settings(page, server)
    bucket_row(page, "案件B").locator(".bucket-name").fill("案件A")
    rename_button(page, "案件B").click()

    expect(page.locator("#confirm-message")).to_have_text(
        "「案件B」の 2 件のタスクと 0 件のメモを「案件A」にまとめ、リンクも合わせます"
    )


@pytest.mark.usefixtures("buckets")
def test_adding_a_link_after_buckets_yml_changed_shows_the_error_and_reads_again(
    page: Page, server: str, data: Path
) -> None:
    """buckets.yml changed after the settings read it: nothing is written (409), and the links written are drawn."""
    page.goto(f"{server}#settings?bucket=案件A")
    expect(bucket_editor(page).locator(".links")).to_have_text("なし")
    edit_bucket(data, "案件A", BucketEdit(add_links=(Link("https://from-the-test"),)))

    bucket_editor(page).locator(".bucket-link-url").fill("https://from-the-page")
    bucket_editor(page).get_by_role("button", name="追加").click()

    expect(page.locator("#error")).to_have_text("buckets.yml は画面を読み込んだ後に変わりました。読み込み直してください")
    expect(bucket_editor(page).locator(".links a")).to_have_text("https://from-the-test")
    assert read_buckets(data) == {"案件A": (Link("https://from-the-test"),)}
