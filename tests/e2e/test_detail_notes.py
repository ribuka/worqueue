"""E2E tests of the way between the two detail panels.

The notes of a task in its panel, the tasks of a note in its panel, and the rule that the two panels are never open
together.
"""

import datetime as dt
from datetime import datetime
from pathlib import Path

import pytest
from playwright.sync_api import Page, expect

from worqueue.store.note_ops import NewNote, NoteEdit, add_note, edit_note
from worqueue.store.ops import NewTask, add_task, close_task
from worqueue.store.task import task_path

pytestmark = pytest.mark.e2e


@pytest.fixture
def linked(data: Path, now: datetime) -> None:
    """Create tasks 1, 2 (closed, then its file removed), and 3; note 1 (tasks 1 and 2) and note 2 (task 1, archived)."""
    add_task(data, NewTask(title="一つ目", kind="implement"), now)
    add_task(data, NewTask(title="消したタスク", kind="implement"), now)
    add_task(data, NewTask(title="メモの無いタスク", kind="implement"), now)
    add_note(data, NewNote(title="定例", date=dt.date(2026, 12, 2), tasks=(1, 2)), now)
    add_note(
        data, NewNote(title="古い会議", date=dt.date(2026, 11, 1), tasks=(1,)), now
    )
    edit_note(data, 2, NoteEdit(archived=True), now)
    close_task(data, 2, "done", None, now)
    task_path(data, 2).unlink()


def open_task(page: Page, server: str, task_id: int) -> None:
    """Open the list and the task's row in the detail panel."""
    page.goto(server)
    page.locator(f'#queue li[data-id="{task_id}"] .issue-title').click()
    expect(page.locator("#detail-title")).to_contain_text(f" #{task_id}")


def test_the_task_panel_lists_its_notes_with_the_archived_mark(
    page: Page, server: str, linked: None
) -> None:
    """メモ after the links lists the task's notes; a task without notes has no such field.

    Each is `<date> <title>` linking to #notes?note=<ID>, the archived one marked.
    """
    open_task(page, server, 1)

    expect(page.locator("#detail-notes-term")).to_be_visible()
    notes = page.locator("#detail-notes a")
    expect(notes).to_have_text(["2026-12-02 定例", "アーカイブ 2026-11-01 古い会議"])
    expect(notes.nth(0)).to_have_attribute("href", "#notes?note=1")
    expect(notes.nth(1).locator(".note-archived")).to_have_text("アーカイブ")

    page.locator('#queue li[data-id="3"] .issue-title').click()
    expect(page.locator("#detail-title")).to_contain_text(" #3")
    expect(page.locator("#detail-notes-term")).to_be_hidden()
    expect(page.locator("#detail-notes-field")).to_be_hidden()


def test_a_note_of_the_task_opens_in_the_notes_view_closing_the_task_panel(
    page: Page, server: str, linked: None
) -> None:
    """A click of a note of the task panel moves to the notes view with that note open and the task panel closed."""
    open_task(page, server, 1)
    page.locator("#detail-notes a").nth(0).click()

    expect(page).to_have_url(f"{server}#notes?note=1")
    expect(page.locator("#notes")).to_be_visible()
    expect(page.locator("#note-title")).to_contain_text("定例")
    expect(page.locator("#detail")).to_be_hidden()


def test_a_task_of_the_note_opens_in_the_task_panel_closing_the_note_panel(
    page: Page, server: str, linked: None
) -> None:
    """A task of the note opens in the task panel; the note's panel closes and note leaves the hash.

    A task without a file is not a button. Back in the task panel, its note opens the note's panel again, closing the
    task's.
    """
    page.goto(f"{server}#notes?note=1")
    tasks = page.locator("#note-tasks li")
    expect(tasks).to_have_text(["1 todo 一つ目", "2（ありません）"])
    expect(tasks.nth(1).locator("button")).to_have_count(0)
    tasks.nth(0).locator("button").click()

    expect(page.locator("#detail-title")).to_contain_text(" #1")
    expect(page.locator("#note-detail")).to_be_hidden()
    expect(page).to_have_url(f"{server}#notes")

    page.locator("#detail-notes a").nth(0).click()
    expect(page.locator("#note-title")).to_contain_text("定例")
    expect(page.locator("#detail")).to_be_hidden()
    expect(page).to_have_url(f"{server}#notes?note=1")


def test_the_add_button_of_the_notes_opens_a_note_draft_in_place_of_the_task(
    page: Page, server: str, linked: None
) -> None:
    """With a task open on the notes view, 追加 opens the note's draft and closes the task panel."""
    page.goto(f"{server}#notes?note=1")
    page.locator("#note-tasks button").click()
    expect(page.locator("#detail")).to_be_visible()
    page.click("#add-button")

    expect(page.locator("#note-title")).to_have_text("新しいメモ")
    expect(page.locator("#detail")).to_be_hidden()


def test_a_note_link_asks_before_discarding_the_task_typed(
    page: Page, server: str, linked: None
) -> None:
    """With an entry of the history typed, the task's note link asks first; 編集に戻る stays on the list as typed."""
    open_task(page, server, 1)
    page.click("#history-section > summary")
    page.fill("#log-content", "打ちかけ")
    page.locator("#detail-notes a").nth(0).click()

    expect(page.locator("#confirm-message")).to_have_text("履歴の追記")
    page.click("#confirm-back")
    expect(page.locator("#log-content")).to_have_value("打ちかけ")
    expect(page).to_have_url(server)
    expect(page.locator("#list")).to_be_visible()
