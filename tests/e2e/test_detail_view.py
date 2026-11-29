"""E2E tests of the detail panel's reading mode: the fields and the HTML of the body and history, and 編集."""

from dataclasses import replace
from datetime import date, datetime
from pathlib import Path

import pytest
from playwright.sync_api import Locator, Page, expect

from worqueue.store.ops import NewTask, add_task
from worqueue.store.task import body_of, read_task, write_task

pytestmark = pytest.mark.e2e


def open_task(page: Page, server: str, task_id: int) -> None:
    """Open the page and the task's row in the detail panel."""
    page.goto(server)
    page.locator(f'#queue li[data-id="{task_id}"] .issue-title').click()
    expect(page.locator("#detail")).to_be_visible()


def field_value(page: Page, name: str) -> Locator:
    """Return the value of a field of the reading mode, by its name."""
    return page.locator("#detail-fields dt", has_text=name).locator("xpath=following-sibling::dd[1]")


def test_the_panel_opens_to_read_with_the_body_and_history_as_html(
    page: Page, server: str, data: Path, now: datetime
) -> None:
    """The body and history are HTML, the fields are shown, and the edit form is hidden."""
    add_task(data, NewTask(title="手順のあるタスク", kind="implement", body="## 手順\n\n- 一つ目"), now)

    open_task(page, server, 1)

    expect(page.locator("#detail-body h2")).to_have_text("手順")
    expect(page.locator("#detail-body li")).to_have_text("一つ目")
    expect(page.locator("#history li")).to_contain_text("作成")
    expect(page.locator("#edit-form")).to_be_hidden()
    expect(field_value(page, "状態")).to_have_text("todo")
    expect(field_value(page, "種別")).to_have_text("実装")
    expect(field_value(page, "担当")).to_have_text("me")
    expect(field_value(page, "期限")).to_have_text("なし")
    expect(field_value(page, "依存先")).to_have_text("なし")
    expect(field_value(page, "ラベル")).to_have_text("なし")


def test_the_fields_show_the_due_date_dependencies_and_labels(page: Page, server: str, data: Path, now: datetime) -> None:
    """A due date, dependencies (``#<ID> <title>``, or ``#<ID>（ファイルなし）``), and label chips are shown."""
    add_task(data, NewTask(title="一", kind="manage"), now)
    add_task(data, NewTask(title="二", kind="manage"), now)
    task = NewTask(
        title="三", kind="manage", assignee="佐藤", due=date(2026, 12, 1), depends_on=(1, 2), labels=("バグ", "画面")
    )
    add_task(data, task, now)
    write_task(data, replace(read_task(data, 3), depends_on=(1, 99, 2)))  # 99 has no file

    open_task(page, server, 3)

    expect(field_value(page, "種別")).to_have_text("管理")
    expect(field_value(page, "担当")).to_have_text("佐藤")
    expect(field_value(page, "期限")).to_have_text("2026-12-01")
    expect(field_value(page, "依存先")).to_have_text("#1 一, #99（ファイルなし）, #2 二")
    expect(field_value(page, "ラベル").locator(".label")).to_have_text(["バグ", "画面"])


def test_an_empty_body_says_so(page: Page, server: str, data: Path, now: datetime) -> None:
    """A task without a body says that it has none."""
    add_task(data, NewTask(title="本文なし", kind="implement"), now)

    open_task(page, server, 1)

    expect(page.locator("#detail-body")).to_have_text("本文はありません")


def test_edit_cancel_and_save_switch_between_the_modes(page: Page, server: str, data: Path, now: datetime) -> None:
    """編集 shows the form, キャンセル sends nothing and puts the values back, and 保存 shows the new values."""
    add_task(data, NewTask(title="元のタイトル", kind="implement", body="元の本文"), now)
    before = (data / "tasks" / "1.md").read_bytes()
    open_task(page, server, 1)

    page.click("#detail-edit")
    expect(page.locator("#edit-form")).to_be_visible()
    expect(page.locator("#detail-view")).to_be_hidden()

    page.fill("#edit-title", "変えたタイトル")
    page.click("#edit-cancel")
    page.click("#unsaved-discard")
    expect(page.locator("#detail-view")).to_be_visible()
    expect(page.locator("#edit-form")).to_be_hidden()
    assert (data / "tasks" / "1.md").read_bytes() == before
    page.click("#detail-edit")
    expect(page.locator("#edit-title")).to_have_value("元のタイトル")

    page.fill("#edit-body", "**新しい**")
    page.click("#edit-save")
    expect(page.locator("#detail-view")).to_be_visible()
    expect(page.locator("#edit-form")).to_be_hidden()
    expect(page.locator("#detail-body strong")).to_have_text("新しい")
    assert body_of(read_task(data, 1).markdown) == "**新しい**"
    expect(page.locator("#error")).to_be_hidden()


def test_an_error_of_the_input_keeps_the_form_and_what_was_typed(
    page: Page, server: str, data: Path, now: datetime
) -> None:
    """A save refused for its input (400) stays in the edit mode with what was typed."""
    add_task(data, NewTask(title="タスク", kind="implement"), now)
    open_task(page, server, 1)

    page.click("#detail-edit")
    page.fill("#edit-assignee", " ")
    page.click("#edit-save")

    expect(page.locator("#error")).to_be_visible()
    expect(page.locator("#edit-form")).to_be_visible()
    expect(page.locator("#edit-assignee")).to_have_value(" ")
