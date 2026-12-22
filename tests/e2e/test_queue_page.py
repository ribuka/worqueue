"""E2E tests of the queue page: add (from the empty draft of 追加), drag to reorder, edit, log, done, and a stale save."""

import json
import re
from collections.abc import Callable
from datetime import date, datetime
from pathlib import Path

import pytest
from playwright.sync_api import Locator, Page, expect

from worqueue.store.ops import NewTask, TaskEdit, add_task, close_task, edit_task
from worqueue.store.queue import read_queue
from worqueue.store.task import body_of, read_task

pytestmark = pytest.mark.e2e


@pytest.fixture
def open_new(page: Page, pick_bucket: Callable[..., None]) -> Callable[..., None]:
    """Return the function that opens the empty draft by 追加 and types its title and kind, with the bucket 案件A."""

    def open_draft(title: str, kind: str = "implement") -> None:
        page.click("#add-button")
        expect(page.locator("#detail-title")).to_have_text("新しいタスク")
        page.fill("#edit-title", title)
        page.select_option("#edit-kind", kind)
        pick_bucket("案件A")

    return open_draft


@pytest.fixture
def add_on_page(page: Page, open_new: Callable[..., None]) -> Callable[..., None]:
    """Return the function that adds a task by the empty draft of 追加 (see open_new) and waits until it is read.

    It waits for the task's row, and for the detail panel to open it to read.
    """

    def add(title: str, kind: str = "implement") -> None:
        open_new(title, kind)
        page.click("#edit-save")
        expect(page.locator("#queue li", has_text=title)).to_have_count(1)
        expect(page.locator("#detail-title")).to_have_text(re.compile(rf"^{re.escape(title)} #\d+$"))
        expect(page.locator("#detail-view")).to_be_visible()

    return add


def row(page: Page, task_id: int) -> Locator:
    """Return the locator of a task's row."""
    return page.locator(f'#queue li[data-id="{task_id}"]')


def test_the_queue_page_adds_reorders_edits_logs_and_completes(
    page: Page, server: str, data: Path, add_on_page: Callable[..., None]
) -> None:
    """Each operation of the page is written to data/ and shown on the page."""
    page.goto(server)
    expect(page.locator("#queue-empty")).to_be_visible()

    add_on_page("一つ目", "manage")
    add_on_page("二つ目")
    expect(page.locator("#sidebar-ratio .sidebar-ratio-text")).to_have_text("管理 1（50%） / 実装 1（50%）")

    row(page, 2).drag_to(row(page, 1), target_position={"x": 20, "y": 2})
    expect(page.locator("#queue li").first).to_have_attribute("data-id", "2")
    assert read_queue(data) == [2, 1]

    row(page, 1).click()
    expect(page.locator("#detail-title")).to_have_text("一つ目 #1")
    expect(page.locator("#detail-view")).to_be_visible()
    page.click("#detail-edit")
    page.select_option("#edit-status", "doing")
    page.fill("#edit-reason", "着手")
    page.click("#edit-save")
    expect(page.locator("#history")).to_contain_text("状態 todo → doing: 着手")
    assert read_task(data, 1).status == "doing"

    page.click("#history-section > summary")
    page.fill("#log-content", "レビューを依頼した")
    page.click("#log-submit")
    expect(page.locator("#history")).to_contain_text("レビューを依頼した")

    page.click("#close-done")
    expect(page.locator("#detail-status")).to_have_text("✓ done（完了）")
    expect(page.locator("#detail")).to_be_visible()
    expect(row(page, 1)).to_have_count(0)
    assert read_task(data, 1).status == "done"
    expect(page.locator("#error")).to_be_hidden()


def test_saving_a_task_changed_after_opening_it_shows_an_error(
    page: Page, server: str, data: Path, now: datetime, add_on_page: Callable[..., None]
) -> None:
    """A file changed after the page read it is not overwritten, and the error bar says so.

    The panel is closed and opened again, so that waiting for it waits for the read of the task before the file changes.
    """
    page.goto(server)
    add_on_page("タスク")
    page.click("#detail-close")
    expect(page.locator("#detail")).to_be_hidden()
    row(page, 1).click()
    expect(page.locator("#detail-view")).to_be_visible()
    edit_task(data, 1, TaskEdit(title="CLI で変えた"), None, now)
    after = (data / "tasks" / "1.md").read_bytes()

    page.click("#detail-edit")
    page.fill("#edit-title", "画面で変えた")
    page.click("#edit-save")

    expect(page.locator("#error")).to_contain_text("変わりました")
    expect(page.locator("#detail-view")).to_be_visible()
    page.click("#detail-edit")
    expect(page.locator("#edit-title")).to_have_value("CLI で変えた")
    assert (data / "tasks" / "1.md").read_bytes() == after


# The page's reads of task 1.
TASK_1_READS = re.compile(r"/api/tasks/1$")


def test_a_late_read_of_another_task_does_not_replace_the_open_one(
    page: Page, server: str, hold_reads: Callable, add_on_page: Callable[..., None]
) -> None:
    """Opening task 2 while task 1 is still being read keeps task 2 and what was typed for it."""
    page.goto(server)
    add_on_page("一つ目")
    add_on_page("二つ目")
    held = hold_reads(TASK_1_READS, row(page, 1).click)

    row(page, 2).click()
    expect(page.locator("#detail-title")).to_have_text("二つ目 #2")
    expect(page.locator("#detail-view")).to_be_visible()
    page.click("#detail-edit")
    page.fill("#edit-title", "入力中")
    held.release()
    page.wait_for_load_state("networkidle")

    expect(page.locator("#detail-title")).to_have_text("二つ目 #2")
    expect(page.locator("#edit-title")).to_have_value("入力中")


def test_a_late_read_does_not_reopen_a_closed_panel(
    page: Page, server: str, hold_reads: Callable, add_on_page: Callable[..., None]
) -> None:
    """Closing the panel while a task is being read keeps it closed."""
    page.goto(server)
    add_on_page("一つ目")
    add_on_page("二つ目")
    row(page, 2).click()
    expect(page.locator("#detail-view")).to_be_visible()
    held = hold_reads(TASK_1_READS, row(page, 1).click)

    page.click("#detail-close")
    held.release()
    page.wait_for_load_state("networkidle")

    expect(page.locator("#detail")).to_be_hidden()


def test_a_row_shows_the_title_and_its_chips_over_a_line_of_details(
    page: Page, server: str, data: Path, now: datetime
) -> None:
    """Like a list of GitHub issues: the title and the chips in the order added, then the position, ID, and fields."""
    add_task(data, NewTask(title="ログイン", kind="implement", due=date(2026, 12, 1), labels=("バグ", "画面")), now)
    page.goto(server)

    item = row(page, 1)
    expect(item.locator(".issue-title")).to_have_text("ログイン")
    expect(item.locator(".issue-head .label")).to_have_text(["バグ", "画面"])
    expect(item.locator(".issue-meta")).to_have_text("#1 · ID 1 · todo · 実装 · me · 期限 2026-12-01")
    expect(item.locator(".issue-meta .status-todo")).to_have_text("todo")


def test_a_row_shows_its_bucket_before_the_assignee_only_when_it_has_one(
    page: Page, server: str, data: Path, now: datetime
) -> None:
    """The bucket comes after the kind; a task without one shows nothing in its place, in the queue and the closed list."""
    add_task(data, NewTask(title="振る", kind="manage", assignee="佐藤", bucket="案件X", due=date(2026, 11, 27)), now)
    add_task(data, NewTask(title="無し", kind="implement"), now)
    add_task(data, NewTask(title="閉じた", kind="implement", bucket="案件Y"), now)
    add_task(data, NewTask(title="閉じた無し", kind="implement"), now)
    close_task(data, 3, "done", None, now)
    close_task(data, 4, "done", None, now)
    page.goto(server)

    expect(row(page, 1).locator(".issue-meta")).to_have_text("#1 · ID 1 · todo · 管理 · 案件X · 佐藤 · 期限 2026-11-27")
    expect(row(page, 2).locator(".issue-meta")).to_have_text("#2 · ID 2 · todo · 実装 · me")

    page.goto(f"{server}#?status=closed")
    expect(row(page, 3).locator(".issue-meta")).to_have_text("ID 3 · ✓ done · 実装 · 案件Y · me")
    expect(row(page, 4).locator(".issue-meta")).to_have_text("ID 4 · ✓ done · 実装 · me")


def test_the_add_form_is_gone(page: Page, server: str) -> None:
    """The row of the add form (title, kind, assignee, due, 追加) is no longer on the page."""
    page.goto(server)

    expect(page.locator("#add-button")).to_be_visible()
    expect(page.locator("#add-form")).to_have_count(0)


@pytest.mark.parametrize("view", ["", "#kanban", "#graph"])
def test_the_add_button_shows_on_every_view_but_the_settings(page: Page, server: str, view: str) -> None:
    """追加 is in the top bar of the list, the board, and the graph."""
    page.goto(f"{server}{view}")

    expect(page.locator("header.bar #add-button")).to_be_visible()


def test_the_add_button_opens_an_empty_draft_with_the_focus_on_the_title(
    page: Page, server: str, expect_body: Callable[[str], None]
) -> None:
    """追加 opens the draft of a new task with the defaults, sent by 作成, and nothing of a task yet."""
    page.goto(server)
    page.click("#add-button")

    expect(page.locator("#detail")).to_be_visible()
    expect(page.locator("#detail-title")).to_have_text("新しいタスク")
    expect(page.locator("#edit-title")).to_have_value("")
    expect(page.locator("#edit-title")).to_be_focused()
    expect(page.locator("#edit-status")).to_have_value("todo")
    expect(page.locator("#edit-kind")).to_have_value("implement")
    expect(page.locator("#edit-assignee")).to_have_value("me")
    expect(page.locator("#edit-due")).to_have_value("")
    expect_body("")
    expect(page.locator("#edit-depends-chips")).to_be_empty()
    expect(page.locator("#edit-labels-chips")).to_be_empty()
    expect(page.locator("#edit-links li")).to_have_count(0)
    expect(page.locator("#edit-save")).to_have_text("作成")
    expect(page.locator("#edit-save")).to_be_enabled()
    for hidden in (
        "#detail-record",
        "#edit-reason-field",
        "#detail-edit",
        "#detail-base",
        "#detail-view",
    ):
        expect(page.locator(hidden)).to_be_hidden()


def test_creating_the_empty_draft_adds_the_task_as_typed(
    page: Page, server: str, data: Path, now: datetime, fill_body: Callable[[str], None], open_new: Callable[..., None]
) -> None:
    """作成 adds the task at the bottom of the queue with the fields typed, not based on any, and opens it to read."""
    add_task(data, NewTask(title="既存", kind="implement"), now)
    page.goto(server)
    open_new("新しく作る", "manage")
    page.fill("#edit-assignee", "佐藤")
    page.fill("#edit-due", "2026-12-24")
    fill_body("本文")
    page.click("#edit-save")

    expect(page.locator("#detail-view")).to_be_visible()
    expect(page.locator("#detail-title")).to_have_text("新しく作る #2")
    expect(row(page, 2)).to_have_count(1)
    assert read_queue(data) == [1, 2]
    task = read_task(data, 2)
    assert (task.title, task.kind, task.assignee, task.due, task.status) == (
        "新しく作る",
        "manage",
        "佐藤",
        date(2026, 12, 24),
        "todo",
    )
    assert body_of(task.markdown) == "本文"
    expect(page.locator("#history")).to_contain_text("作成")
    expect(page.locator("#history")).not_to_contain_text("作成（")
    expect(page.locator("#error")).to_be_hidden()


def test_an_empty_draft_without_a_title_is_not_sent(page: Page, server: str, data: Path) -> None:
    """作成 with no title is stopped by the browser: nothing is sent, and the draft stays."""
    page.goto(server)
    page.click("#add-button")
    page.click("#edit-save")
    page.wait_for_load_state("networkidle")

    assert read_queue(data) == []
    expect(page.locator("#detail-title")).to_have_text("新しいタスク")
    expect(page.locator("#edit-form")).to_be_visible()


def test_adding_asks_before_discarding_what_the_panel_has_typed(
    page: Page, server: str, data: Path, now: datetime
) -> None:
    """編集に戻る keeps what was typed; 破棄して移る opens the empty draft in its place."""
    add_task(data, NewTask(title="一つ目", kind="implement"), now)
    page.goto(server)
    row(page, 1).click()
    expect(page.locator("#detail-view")).to_be_visible()
    page.click("#detail-edit")
    page.fill("#edit-title", "変えたタイトル")

    page.click("#add-button")
    expect(page.locator("#confirm-dialog")).to_be_visible()
    expect(page.locator("#confirm-proceed")).to_have_text("破棄して移る")
    page.click("#confirm-back")
    expect(page.locator("#confirm-dialog")).to_be_hidden()
    expect(page.locator("#detail-title")).to_have_text("一つ目 #1")
    expect(page.locator("#edit-title")).to_have_value("変えたタイトル")

    page.click("#add-button")
    page.click("#confirm-proceed")
    expect(page.locator("#detail-title")).to_have_text("新しいタスク")
    expect(page.locator("#edit-title")).to_have_value("")
    assert read_task(data, 1).title == "一つ目"


def test_adding_again_asks_before_discarding_the_draft(page: Page, server: str, open_new: Callable[..., None]) -> None:
    """A draft is always unsaved: 追加 while it is shown asks first, and 破棄して移る opens a new empty one."""
    page.goto(server)
    open_new("打ちかけ")

    page.click("#add-button")
    expect(page.locator("#confirm-message")).to_have_text("新しいタスク")
    page.click("#confirm-proceed")
    expect(page.locator("#edit-title")).to_have_value("")


def test_a_refused_add_shows_the_error_and_keeps_the_draft(
    page: Page, server: str, open_new: Callable[..., None]
) -> None:
    """A 400 for 作成 is shown in the error bar; the draft stays as typed."""
    page.goto(server)
    page.route(
        "**/api/tasks",
        lambda route: route.fulfill(status=400, content_type="application/json", body=json.dumps({"error": "断った"}))
        if route.request.method == "POST"
        else route.continue_(),
    )
    open_new("断られる")
    page.click("#edit-save")

    expect(page.locator("#error")).to_contain_text("断った")
    expect(page.locator("#detail-title")).to_have_text("新しいタスク")
    expect(page.locator("#edit-title")).to_have_value("断られる")


# The page's adds.
ADDS = re.compile(r"/api/tasks$")


def test_a_task_opened_while_adding_is_not_replaced_by_the_added_one(
    page: Page, server: str, data: Path, now: datetime, hold_writes: Callable, open_new: Callable[..., None]
) -> None:
    """Opening and editing task 1 (discarding the draft) while 作成 is answered keeps it; the row is added."""
    add_task(data, NewTask(title="既存", kind="implement"), now)
    page.goto(server)
    open_new("作る")
    held = hold_writes(ADDS, "POST", lambda: page.click("#edit-save"))

    row(page, 1).click()
    page.click("#confirm-proceed")
    expect(page.locator("#detail-view")).to_be_visible()
    page.click("#detail-edit")
    page.fill("#edit-title", "入力中")
    held.routes[0].continue_()

    expect(row(page, 2)).to_have_count(1)
    page.wait_for_load_state("networkidle")
    expect(page.locator("#detail-title")).to_have_text("既存 #1")
    expect(page.locator("#edit-title")).to_have_value("入力中")


def test_a_panel_closed_while_adding_is_not_reopened(
    page: Page, server: str, hold_writes: Callable, open_new: Callable[..., None]
) -> None:
    """Closing the panel (discarding the draft) while 作成 is answered keeps it closed; the row is added."""
    page.goto(server)
    open_new("作る")
    held = hold_writes(ADDS, "POST", lambda: page.click("#edit-save"))

    page.click("#detail-close")
    page.click("#confirm-proceed")
    held.routes[0].continue_()

    expect(row(page, 1)).to_have_count(1)
    page.wait_for_load_state("networkidle")
    expect(page.locator("#detail")).to_be_hidden()
