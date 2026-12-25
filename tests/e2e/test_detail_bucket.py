"""E2E tests of the bucket in the detail panel: to read with its panel, picked from GET /api/buckets, saved if changed."""

import json
import re
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from urllib.parse import unquote

import pytest
from playwright.sync_api import Locator, Page, Request, expect

from worqueue.store.bucket_ops import BucketEdit, edit_bucket
from worqueue.store.note_ops import NewNote, add_note
from worqueue.store.ops import NewTask, add_task, close_task
from worqueue.store.task import Link, read_task

pytestmark = pytest.mark.e2e


@pytest.fixture
def buckets(data: Path, now: datetime) -> None:
    """Create 1 (案件B), 2 (no bucket), and the closed 3 (案件A)."""
    add_task(data, NewTask(title="一つ目", kind="implement", bucket="案件B"), now)
    add_task(data, NewTask(title="二つ目", kind="implement"), now)
    add_task(data, NewTask(title="閉じた", kind="implement", bucket="案件A"), now)
    close_task(data, 3, "done", None, now)


def record_bodies(page: Page, method: str) -> list[dict]:
    """Return the list the bodies of the page's requests of ``method`` to /api/tasks are appended to, as they are sent."""
    bodies: list[dict] = []

    def record(request: Request) -> None:
        if request.method == method and "/api/tasks" in request.url:
            bodies.append(json.loads(request.post_data or "{}"))

    page.on("request", record)
    return bodies


def open_task(page: Page, server: str, task_id: int) -> None:
    """Open the page and the task's row in the detail panel."""
    page.goto(server)
    page.locator(f'#queue li[data-id="{task_id}"] .issue-title').click()
    expect(page.locator("#detail")).to_be_visible()


def bucket_value(page: Page) -> Locator:
    """Return the value of バケット in the reading mode."""
    return page.locator("#detail-fields dt", has_text="バケット").locator("xpath=following-sibling::dd[1]")


def save(page: Page) -> None:
    """Press 保存 and wait until the panel shows the task saved to read."""
    with page.expect_response(lambda response: response.request.method == "PATCH"):
        page.click("#edit-save")
    expect(page.locator("#edit-form")).to_be_hidden()


def choices(page: Page) -> Locator:
    """Return the rows of the bucket popup of the edit form that pick a bucket (not the one that makes it)."""
    return page.locator("#edit-bucket-menu .menu-item")


def picked(page: Page) -> Locator:
    """Return the chip of the bucket picked in the edit form."""
    return page.locator("#edit-bucket-chips .bucket-chip")


def pick(page: Page, text: str) -> None:
    """Open the bucket popup of the edit form and pick the row ``text``."""
    page.click("#edit-bucket")
    page.locator("#edit-bucket-menu .menu-item").filter(has_text=re.compile(f"^{re.escape(text)}$")).click()
    expect(page.locator("#edit-bucket-menu .menu-body")).to_be_hidden()


@pytest.mark.usefixtures("buckets")
def test_the_reading_mode_shows_the_bucket_after_the_kind_or_none(page: Page, server: str) -> None:
    """バケット comes between 種別 and 担当, as a chip without ▾ (not looking like a field to change), or None."""
    open_task(page, server, 1)
    expect(page.locator("#detail-fields dt:visible")).to_have_text(
        ["状態", "種別", "バケット", "担当", "期限", "依存先", "ラベル", "リンク"]
    )
    expect(bucket_value(page)).to_have_text("案件B")
    summary = bucket_value(page).locator("summary")
    expect(summary).to_have_class("bucket-chip")
    assert summary.evaluate("node => getComputedStyle(node, '::after').content") == "none"

    page.locator('#queue li[data-id="2"] .issue-title').click()
    expect(bucket_value(page)).to_have_text("None")


def expect_bucket_asked(page: Page) -> None:
    """Expect the error that a bucket must be picked, with the focus on the bucket field's button."""
    expect(page.locator("#error")).to_have_text("バケットを選んでください")
    expect(page.locator("#edit-bucket")).to_be_focused()


@pytest.mark.usefixtures("buckets")
def test_a_bucket_picked_is_saved(page: Page, server: str, data: Path) -> None:
    """The popup offers every bucket (closed tasks' too) and no なし; one picked is a chip, sent, and written."""
    edits = record_bodies(page, "PATCH")
    open_task(page, server, 2)
    page.click("#detail-edit")
    expect(picked(page)).to_have_count(0)
    expect(page.locator("#edit-bucket-chips")).to_be_hidden()
    page.click("#edit-bucket")
    expect(choices(page)).to_have_text(["案件A", "案件B"])
    page.click("#edit-bucket")

    pick(page, "案件A")
    expect(picked(page)).to_have_text("案件A")
    save(page)

    assert edits == [{"version": edits[0]["version"], "bucket": "案件A"}]
    assert read_task(data, 2).bucket == "案件A"
    expect(bucket_value(page)).to_have_text("案件A")

    page.click("#detail-edit")
    expect(picked(page)).to_have_text("案件A")
    page.click("#edit-bucket")
    expect(choices(page)).to_have_text(["案件A", "案件B"])
    expect(choices(page).first).to_have_attribute("aria-pressed", "true")


@pytest.mark.usefixtures("buckets")
def test_a_task_without_a_bucket_is_saved_only_once_one_is_picked(page: Page, server: str, data: Path) -> None:
    """保存 of a task without a bucket sends nothing and asks for one, keeping the edit form as typed (Issue #180)."""
    edits = record_bodies(page, "PATCH")
    open_task(page, server, 2)
    page.click("#detail-edit")
    page.fill("#edit-title", "名前を変えた")
    page.click("#edit-save")

    expect_bucket_asked(page)
    expect(page.locator("#edit-form")).to_be_visible()
    expect(page.locator("#edit-save")).to_have_text("保存")
    expect(page.locator("#edit-title")).to_have_value("名前を変えた")
    assert edits == []
    assert read_task(data, 2).title == "二つ目"

    pick(page, "案件A")
    save(page)
    assert (read_task(data, 2).title, read_task(data, 2).bucket) == ("名前を変えた", "案件A")


@pytest.mark.usefixtures("buckets")
def test_an_unchanged_bucket_is_not_sent(page: Page, server: str, data: Path, pick_bucket: Callable) -> None:
    """Saving another field sends no bucket; 保存 stays disabled while the bucket is picked back to its value."""
    edits = record_bodies(page, "PATCH")
    open_task(page, server, 1)
    page.click("#detail-edit")
    pick_bucket("案件C")
    expect(page.locator("#edit-save")).to_be_enabled()
    pick(page, "案件B")
    expect(page.locator("#edit-save")).to_be_disabled()

    page.fill("#edit-title", "名前を変えた")
    save(page)

    assert edits == [{"version": edits[0]["version"], "title": "名前を変えた"}]
    assert read_task(data, 1).bucket == "案件B"


@pytest.mark.usefixtures("buckets")
def test_the_input_narrows_the_buckets_and_makes_a_new_one(page: Page, server: str) -> None:
    """Typing narrows the names (without なし) and offers to make a new name; a name the server refuses is not offered."""
    open_task(page, server, 2)
    page.click("#detail-edit")
    page.click("#edit-bucket")

    page.fill("#edit-bucket-input", "a")
    expect(choices(page)).to_have_text(["案件A"])
    expect(page.locator("#edit-bucket-menu .picker-create")).to_have_text("「a」を作る")
    page.fill("#edit-bucket-input", " 案件A ")
    expect(page.locator("#edit-bucket-menu .picker-create")).to_have_count(0)
    for refused in ["None", "a,b", ".", ".."]:
        page.fill("#edit-bucket-input", refused)
        expect(page.locator("#edit-bucket-menu .picker-create")).to_have_count(0)

    page.fill("#edit-bucket-input", " 案件C ")
    page.locator("#edit-bucket-menu .picker-create").click()
    expect(page.locator("#edit-bucket-menu .menu-body")).to_be_hidden()
    expect(picked(page)).to_have_text("案件C")
    expect(page.locator("#edit-form")).to_be_visible()


@pytest.mark.usefixtures("buckets")
def test_a_draft_is_created_only_with_a_bucket(page: Page, server: str, data: Path, pick_bucket: Callable) -> None:
    """作成 of an empty draft needs a bucket (Issue #180); the draft offers the buckets without なし.

    Without one, it sends nothing and asks for one, keeping the draft as typed; once one is picked, it is created with
    it.
    """
    adds = record_bodies(page, "POST")
    page.goto(server)
    page.click("#add-button")
    page.click("#edit-bucket")
    expect(choices(page)).to_have_text(["案件A", "案件B"])
    page.click("#edit-bucket")
    expect(picked(page)).to_have_count(0)
    page.fill("#edit-title", "バケット無し")
    page.click("#edit-save")

    expect_bucket_asked(page)
    expect(page.locator("#edit-form")).to_be_visible()
    expect(page.locator("#edit-save")).to_have_text("作成")
    expect(page.locator("#edit-title")).to_have_value("バケット無し")
    assert adds == []

    page.fill("#edit-title", "バケット付き")
    pick_bucket("案件X")
    page.click("#edit-save")
    expect(bucket_value(page)).to_have_text("案件X")

    assert [add["bucket"] for add in adds] == ["案件X"]
    assert (read_task(data, 4).title, read_task(data, 4).bucket) == ("バケット付き", "案件X")


@pytest.mark.usefixtures("buckets")
def test_a_draft_made_from_a_task_starts_with_its_bucket(page: Page, server: str) -> None:
    """このタスクをもとに作る fills the bucket of the task it is made from."""
    open_task(page, server, 1)
    page.click("#detail-base")
    expect(picked(page)).to_have_text("案件B")


@pytest.mark.usefixtures("buckets")
def test_a_failed_read_of_the_buckets_shows_its_error_and_still_makes_one(
    page: Page, server: str, data: Path, pick_bucket: Callable
) -> None:
    """The error bar shows why the buckets could not be read, and no bucket is offered; a name typed is still saved."""
    page.route(
        "**/api/buckets",
        lambda route: route.fulfill(status=500, content_type="application/json", body='{"error": "読めません"}'),
    )
    open_task(page, server, 2)
    page.click("#detail-edit")
    page.click("#edit-bucket")

    expect(page.locator("#error")).to_have_text("読めません")
    expect(choices(page)).to_have_count(0)
    page.click("#edit-bucket")
    pick_bucket("案件A")
    save(page)
    assert read_task(data, 2).bucket == "案件A"


@pytest.mark.usefixtures("buckets")
def test_only_the_latest_read_of_the_buckets_is_offered(page: Page, server: str, hold_reads: Callable) -> None:
    """A read started on an earlier opening of the popup, answered after a later one, is dropped."""
    open_task(page, server, 2)
    page.wait_for_load_state("networkidle")  # the page's own read of the buckets
    page.click("#detail-edit")

    def open_the_popup_twice() -> None:
        page.click("#edit-bucket")
        page.click("#edit-bucket")
        page.click("#edit-bucket")

    held = hold_reads(re.compile(r"/api/buckets$"), open_the_popup_twice, count=2).routes
    assert len(held) == 2

    held[1].fulfill(content_type="application/json", body='{"buckets": [{"name": "新しい", "count": 1}]}')
    expect(choices(page)).to_have_text(["新しい"])
    with page.expect_response("**/api/buckets"):
        held[0].fulfill(content_type="application/json", body='{"buckets": [{"name": "古い", "count": 1}]}')
    page.wait_for_timeout(300)  # the late answer would have been drawn by now
    expect(choices(page)).to_have_text(["新しい"])


@pytest.fixture
def answer_during_a_press(page: Page, server: str, buckets: None, hold_reads: Callable) -> None:
    """Press the row that makes 案件A in the bucket popup of task 2, and let its read, which has 案件A, be answered.

    The pointer is still down on the row when the test starts (Issue #201).
    """
    open_task(page, server, 2)
    page.wait_for_load_state("networkidle")  # the page's own read of the buckets
    page.click("#detail-edit")
    held = hold_reads(re.compile(r"/api/buckets$"), lambda: page.click("#edit-bucket"))
    page.fill("#edit-bucket-input", "案件A")
    page.locator("#edit-bucket-menu .picker-create").hover()
    page.mouse.down()
    with page.expect_response("**/api/buckets"):
        held.release()
    page.wait_for_timeout(300)  # the answer would have been drawn by now


@pytest.mark.usefixtures("answer_during_a_press")
def test_a_row_pressed_while_the_buckets_are_answered_is_picked(page: Page) -> None:
    """The answer does not replace the row between its press and its release, which would lose the click."""
    page.mouse.up()

    expect(picked(page)).to_have_text("案件A")
    expect(page.locator("#edit-bucket-menu .menu-body")).to_be_hidden()


@pytest.mark.usefixtures("answer_during_a_press")
def test_the_buckets_answered_during_a_press_are_offered_once_it_ends(page: Page) -> None:
    """A press released off its row picks nothing, and the popup then offers the buckets answered meanwhile."""
    page.locator("#edit-bucket-input").hover()
    page.mouse.up()

    expect(choices(page)).to_have_text(["案件A"])
    expect(page.locator("#edit-bucket-menu .picker-create")).to_have_count(0)
    expect(picked(page)).to_have_count(0)


def test_the_bucket_opens_its_panel_with_its_links_notes_and_editor(
    page: Page, server: str, data: Path, now: datetime, tmp_path: Path, opened: list[tuple[str, str]]
) -> None:
    """The bucket to read opens its links to open (no 外す), このバケットのメモ, and このバケットを編集; Esc closes it."""
    document = tmp_path / "見積.xlsx"
    document.write_bytes(b"")
    add_task(data, NewTask(title="一つ目", kind="implement", bucket="案件B"), now)
    edit_bucket(data, "案件B", BucketEdit(add_links=(Link("https://example.com/b", "ポータル"), Link(str(document)))))
    add_note(data, NewNote(title="定例", bucket="案件B"), now)
    open_task(page, server, 1)

    menu = bucket_value(page).locator("details.bucket-menu")
    expect(menu.locator("summary")).to_have_text("案件B")
    menu.locator("summary").click()

    panel = page.locator("#bucket-panel")
    expect(panel).to_be_visible()
    expect(panel).to_have_class("menu-body")
    expect(panel.locator(".bucket-panel-head")).to_have_text("案件B のリンク")
    expect(panel.locator(".links a")).to_have_text("ポータル")
    expect(panel.locator(".link-name")).to_have_text(str(document))
    expect(panel.locator(".link-remove")).to_have_count(0)
    notes = panel.locator(".bucket-panel-notes")
    expect(notes).to_have_text("このバケットのメモ（1 件）")
    expect(notes).to_have_attribute("href", "#notes?bucket=%E6%A1%88%E4%BB%B6B")
    expect(panel.locator(":scope > a")).to_have_text(["このバケットのメモ（1 件）", "このバケットを編集"])
    with page.expect_response(lambda r: "/api/buckets/%E6%A1%88%E4%BB%B6B/links/1/open" in r.url):
        panel.locator(".link-folder").click()
    assert opened == [("reveal", str(document.resolve()))]
    expect(panel).to_be_visible()
    expect(page.locator("#error")).to_be_hidden()

    page.keyboard.press("Escape")
    expect(panel).to_be_hidden()
    menu.locator("summary").click()
    page.click("#detail-title")  # outside the popup but in the detail panel: a click outside the panel folds it
    expect(panel).to_be_hidden()

    menu.locator("summary").click()
    page.locator("#bucket-panel .bucket-panel-edit").click()

    assert unquote(page.evaluate("location.hash")) == "#settings?bucket=案件B"
    expect(page.locator("#bucket-table .bucket-editor .links a")).to_have_text("ポータル")
    expect(page.locator("#bucket-panel")).to_be_hidden()
    expect(page.locator("#detail")).to_be_hidden()


@pytest.mark.usefixtures("buckets")
def test_a_bucket_without_links_or_notes_has_its_panel_with_none(page: Page, server: str) -> None:
    """A bucket only of tasks has なし for its links and no このバケットのメモ; no bucket is only the text None."""
    open_task(page, server, 1)
    bucket_value(page).locator("summary").click()

    expect(page.locator("#bucket-panel .links")).to_have_text("なし")
    expect(page.locator("#bucket-panel .bucket-panel-edit")).to_be_visible()
    expect(page.locator("#bucket-panel .bucket-panel-notes")).to_be_hidden()

    page.locator('#queue li[data-id="2"] .issue-title').click()
    expect(bucket_value(page)).to_have_text("None")
    expect(bucket_value(page).locator("details, summary, button, a")).to_have_count(0)
