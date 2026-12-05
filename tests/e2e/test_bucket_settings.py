"""E2E tests of the buckets in the settings view: their table, renaming, and merging into a bucket after asking."""

import json
from datetime import datetime
from pathlib import Path

import pytest
from playwright.sync_api import Locator, Page, Request, Route, expect

from worqueue.store.note_ops import NewNote, add_note
from worqueue.store.ops import NewTask, add_task, close_task
from worqueue.store.task import read_task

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
    expect(dialog.locator("#confirm-message")).to_have_text("「案件B」の 2 件のタスクと 0 件のメモを「案件A」にまとめます")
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
def test_only_the_latest_read_of_the_buckets_is_drawn(page: Page, server: str) -> None:
    """A read started when the settings were opened, answered after a later one, is dropped."""
    held: list[Route] = []
    page.route("**/api/buckets", lambda route: held.append(route))
    page.goto(f"{server}#settings")
    page.goto(f"{server}#settings?edit=x")
    for _ in range(100):
        if len(held) == 2:
            break
        page.wait_for_timeout(50)
    assert len(held) == 2

    held[1].fulfill(content_type="application/json", body='{"buckets": [{"name": "新しい", "count": 1}]}')
    expect(bucket_row(page, "新しい")).to_have_count(1)
    with page.expect_response("**/api/buckets"):
        held[0].fulfill(content_type="application/json", body='{"buckets": [{"name": "古い", "count": 1}]}')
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
        "「案件B」の 2 件のタスクと 2 件のメモを「案件A」にまとめます"
    )
    page.click("#confirm-back")

    counts.locator("a").click()
    expect(page.locator("#notes")).to_be_visible()
    expect(page.locator("#note-bucket > summary")).to_have_text("バケット: 案件B")
    expect(page.locator("#note-list > li")).to_have_count(2)
