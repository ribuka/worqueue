"""E2E tests of the note's detail panel.

Reading, the draft, editing, archiving, deleting, the body's images and tables, its unsaved changes, and the draft of a
task made from the note.

What the panel saves is checked in the note's file (``read_note``) and the task's file (``read_task``).
"""

import base64
import datetime as dt
import re
from collections.abc import Callable
from datetime import datetime
from pathlib import Path

import pytest
from playwright.sync_api import Locator, Page, Request, expect

from tests.e2e.conftest import HAS_FOCUS, READ_BODY_SELECTION
from worqueue.store.note import note_path, read_note
from worqueue.store.note_ops import NewNote, NoteEdit, add_note, edit_note
from worqueue.store.ops import NewTask, add_task
from worqueue.store.task import Link, read_task

pytestmark = pytest.mark.e2e

# The note's body field: the element of its CodeMirror editor and the editable element in it.
NOTE_BODY_EDITOR = "#note-edit-body .cm-editor"
NOTE_BODY_CONTENT = "#note-edit-body .cm-content"
# Pastes on the element the files described ([{name, type, base64}]), as test_detail_images.py does.
PASTE = """(element, files) => {
  const data = new DataTransfer();
  for (const file of files) {
    const content = Uint8Array.from(atob(file.base64), (c) => c.charCodeAt(0));
    data.items.add(new File([content], file.name, { type: file.type }));
  }
  element.dispatchEvent(new ClipboardEvent("paste", { bubbles: true, cancelable: true, clipboardData: data }));
}"""


@pytest.fixture
def note(data: Path, now: datetime) -> None:
    """Create tasks 1 and 2 (task 2 without its file later is not needed) and note 1 related to task 1."""
    add_task(data, NewTask(title="一つ目", kind="implement"), now)
    add_task(data, NewTask(title="二つ目", kind="manage"), now)
    add_note(
        data,
        NewNote(
            title="定例",
            date=dt.date(2026, 12, 1),
            people=("佐藤", "鈴木"),
            bucket="案件X",
            labels=("設計",),
            tasks=(1,),
            links=(Link("https://example.com/mail", "招集メール"),),
            body="- [ ] 宿題\n\n合意した",
        ),
        now,
    )


def open_note(page: Page, server: str, note_id: int = 1) -> None:
    """Open the notes view and the note's row in its panel."""
    page.goto(f"{server}#notes")
    page.locator(f'#note-list > li[data-id="{note_id}"]').click()
    expect(page.locator("#note-title")).to_contain_text(f"メモ {note_id}")


def type_body(page: Page, text: str) -> None:
    """Put the cursor at the end of the note's body field and type ``text`` there."""
    page.locator(NOTE_BODY_CONTENT).click()
    page.keyboard.press("ControlOrMeta+End")
    page.keyboard.insert_text(text)


def test_a_row_opens_the_note_to_read_and_the_hash_names_it(
    page: Page, server: str, note: None
) -> None:
    """A click of a row shows the note to read, and the hash names it; 閉じる takes it out of the hash.

    The panel shows the note's fields, tasks, links, and body; the hash gets note=1 and the row is marked.
    """
    open_note(page, server)

    expect(page).to_have_url(f"{server}#notes?note=1")
    expect(page.locator("#note-title")).to_have_text("定例 メモ 1")
    expect(page.locator("#note-date")).to_have_text("2026-12-01")
    expect(page.locator("#note-people")).to_have_text("佐藤, 鈴木")
    expect(page.locator("#note-bucket-value")).to_have_text("案件X")
    expect(page.locator("#note-labels .label")).to_have_text(["設計"])
    expect(page.locator("#note-tasks li")).to_have_text(["1 todo 一つ目"])
    expect(page.locator("#note-links li")).to_have_text(["招集メール"])
    expect(page.locator("#note-body")).to_contain_text("合意した")
    expect(page.locator('#note-list > li[data-id="1"]')).to_have_attribute(
        "aria-current", "true"
    )
    expect(page.locator(".layout")).to_have_css("padding-right", "462px")

    page.click("#note-close")
    expect(page.locator("#note-detail")).to_be_hidden()
    expect(page).to_have_url(f"{server}#notes")


def test_the_hash_opens_the_note_and_a_missing_one_shows_an_error(
    page: Page, server: str, note: None
) -> None:
    """Loading #notes?note=1 opens note 1; loading #notes?note=9 shows the error and no panel.

    #notes?note=9 is loaded from another page, not by going to it and reloading: the page that showed note 1 reads
    note 9 on the hashchange and, closing the panel, drops it from the hash, which can come before the reload, which
    then loads #notes (Issue #140).
    """
    page.goto(f"{server}#notes?note=1")
    expect(page.locator("#note-title")).to_contain_text("定例")

    page.goto("about:blank")
    page.goto(f"{server}#notes?note=9")
    expect(page.locator("#error")).to_have_text("メモ 9 がありません")
    expect(page.locator("#note-detail")).to_be_hidden()


# The time the draft is opened at in the tests of its title (the browser's local time), and the title it starts with.
DRAFT_OPENED = datetime(2026, 12, 16, 14, 3, 27).astimezone()
DRAFT_TITLE = "2026-12-16T14:03:27_"


def is_note_add(request: Request) -> bool:
    """Return whether the request creates a note (``POST /api/notes``)."""
    return request.method == "POST" and request.url.endswith("/api/notes")


def open_draft_at(page: Page, server: str, opened: datetime) -> Locator:
    """Open the notes view and its draft with the browser's clock fixed at ``opened``; return the draft's title field."""
    page.clock.set_fixed_time(opened)
    page.goto(f"{server}#notes")
    page.click("#add-button")
    title = page.locator("#note-edit-title")
    expect(title).to_have_value(DRAFT_TITLE)
    return title


def test_a_draft_with_an_emptied_title_is_created_with_the_time(
    page: Page, server: str, data: Path, now: datetime, pick_bucket: Callable
) -> None:
    """追加 of the notes view opens the draft; 作成 with the title emptied sends none: the server writes the time.

    The draft has today's date; the note created is shown to read with the hash naming it.
    """
    page.goto(f"{server}#notes")
    page.click("#add-button")
    expect(page.locator("#note-title")).to_have_text("新しいメモ")
    expect(page.locator("#note-edit-date")).to_have_value(
        datetime.now().astimezone().date().isoformat()
    )
    expect(page.locator("#note-save")).to_have_text("作成")
    page.fill("#note-edit-title", "")
    page.fill("#note-edit-date", "2026-12-04")
    page.fill("#note-edit-person", "佐藤")
    page.press("#note-edit-person", "Enter")
    pick_bucket("案件Y", "note-edit-bucket")
    type_body(page, "本文の文字")
    with page.expect_request(is_note_add) as add:
        page.click("#note-save")

    sent = add.value.post_data_json
    assert sent is not None
    assert "title" not in sent
    expect(page.locator("#note-view")).to_be_visible()
    expect(page).to_have_url(f"{server}#notes?note=1")
    saved = read_note(data, 1)
    assert saved.title == now.strftime("%Y-%m-%dT%H:%M:%S")
    assert (saved.date, saved.people, saved.bucket, saved.body) == (
        dt.date(2026, 12, 4),
        ("佐藤",),
        "案件Y",
        "本文の文字",
    )
    expect(page.locator("#note-list > li")).to_have_count(1)


def test_the_draft_title_starts_with_the_time_muted_and_what_is_typed_goes_on_after_it(
    page: Page, server: str, data: Path, style: Callable[[Locator, str], str], pick_bucket: Callable
) -> None:
    """The draft's title starts as the time it is opened and ``_``, muted, with the cursor at its end (Issue #181).

    What is typed goes on after the ``_`` in the usual color (as the date field's), and is the title of the note.
    """
    title = open_draft_at(page, server, DRAFT_OPENED)
    expect(title).to_be_focused()
    assert title.evaluate("(input) => [input.selectionStart, input.selectionEnd]") == [20, 20]
    expect(title).to_have_attribute("data-prefilled", "")
    muted = style(title, "color")
    usual = style(page.locator("#note-edit-date"), "color")
    assert muted != usual

    page.keyboard.type("定例")
    expect(title).to_have_value(f"{DRAFT_TITLE}定例")
    expect(title).not_to_have_attribute("data-prefilled", re.compile(".*"))
    assert style(title, "color") == usual
    pick_bucket("案件Y", "note-edit-bucket")
    page.click("#note-save")

    expect(page.locator("#note-view")).to_be_visible()
    assert read_note(data, 1).title == "2026-12-16T14:03:27_定例"


def test_a_draft_title_left_as_it_starts_is_created_as_the_time(
    page: Page, server: str, data: Path, pick_bucket: Callable
) -> None:
    """作成 with nothing typed in the draft's title sends the time it was opened, without the ``_`` (Issue #181)."""
    open_draft_at(page, server, DRAFT_OPENED)
    pick_bucket("案件Y", "note-edit-bucket")
    with page.expect_request(is_note_add) as add:
        page.click("#note-save")

    sent = add.value.post_data_json
    assert sent is not None
    assert sent["title"] == "2026-12-16T14:03:27"
    expect(page.locator("#note-view")).to_be_visible()
    assert read_note(data, 1).title == "2026-12-16T14:03:27"


def test_the_edit_form_title_is_not_prefilled(page: Page, server: str, note: None) -> None:
    """The edit form of a note opened after the draft shows its title as it is, not muted (Issue #181)."""
    open_draft_at(page, server, DRAFT_OPENED)
    page.locator('#note-list > li[data-id="1"]').click()
    page.click("#confirm-proceed")
    expect(page.locator("#note-title")).to_contain_text("メモ 1")
    page.click("#note-edit")

    title = page.locator("#note-edit-title")
    expect(title).to_have_value("定例")
    expect(title).not_to_have_attribute("data-prefilled", re.compile(".*"))


def test_editing_saves_the_changed_fields(
    page: Page, server: str, data: Path, note: None
) -> None:
    """保存 sends the changes (a person out, a label and a task in, the body) and shows the note to read again."""
    open_note(page, server)
    page.click("#note-edit")
    expect(page.locator("#note-save")).to_be_disabled()
    page.fill("#note-edit-title", "定例（改）")
    page.click('#note-edit-people button[aria-label="鈴木 を外す"]')
    page.click("#note-edit-labels-menu > summary")
    page.fill("#note-edit-labels-input", "議事録")
    page.press("#note-edit-labels-input", "Enter")
    page.keyboard.press("Escape")
    page.click("#note-edit-tasks-menu > summary")
    page.locator("#note-edit-tasks-menu .picker-item", has_text="二つ目").locator(
        "input"
    ).check()
    page.keyboard.press("Escape")
    type_body(page, "\n追記")
    expect(page.locator("#note-save")).to_be_enabled()
    page.click("#note-save")

    expect(page.locator("#note-view")).to_be_visible()
    expect(page.locator("#note-title")).to_contain_text("定例（改）")
    saved = read_note(data, 1)
    assert (saved.title, saved.people, saved.labels, saved.tasks) == (
        "定例（改）",
        ("佐藤",),
        ("設計", "議事録"),
        (1, 2),
    )
    assert saved.body == "- [ ] 宿題\n\n合意した\n追記"


def test_an_empty_title_is_refused_and_kept(
    page: Page, server: str, data: Path, note: None
) -> None:
    """Saving an empty title shows the server's error and leaves the form as typed."""
    open_note(page, server)
    page.click("#note-edit")
    page.fill("#note-edit-title", "")
    page.click("#note-save")

    expect(page.locator("#error")).not_to_be_empty()
    expect(page.locator("#note-form")).to_be_visible()
    assert read_note(data, 1).title == "定例"


def expect_bucket_asked(page: Page) -> None:
    """Expect the error that a bucket must be picked, with the focus on the note's bucket field's button."""
    expect(page.locator("#error")).to_have_text("バケットを選んでください")
    expect(page.locator("#note-edit-bucket")).to_be_focused()


def test_a_note_is_created_and_saved_only_with_a_bucket(
    page: Page, server: str, data: Path, now: datetime, pick_bucket: Callable
) -> None:
    """A note is created and saved only with a bucket (Issue #180); its popup offers the buckets without なし.

    作成 of the draft and 保存 of a note without a bucket send nothing and ask for one, keeping the form as typed; a
    bucket picked saves it.
    """
    add_note(data, NewNote(title="バケット無し", date=dt.date(2026, 12, 1)), now)
    add_note(data, NewNote(title="バケット付き", date=dt.date(2026, 12, 2), bucket="案件X"), now)
    adds: list[str] = []
    page.on("request", lambda r: adds.append(r.url) if r.method == "POST" and r.url.endswith("/api/notes") else None)
    page.goto(f"{server}#notes")
    page.click("#add-button")
    page.fill("#note-edit-title", "下書き")
    page.click("#note-save")

    expect_bucket_asked(page)
    expect(page.locator("#note-save")).to_have_text("作成")
    expect(page.locator("#note-edit-title")).to_have_value("下書き")
    assert adds == []

    page.locator('#note-list > li[data-id="1"]').click()
    page.click("#confirm-proceed")
    expect(page.locator("#note-title")).to_contain_text("メモ 1")
    page.click("#note-edit")
    page.click("#note-edit-bucket")
    expect(page.locator("#note-edit-bucket-menu .menu-item")).to_have_text(["案件X"])
    page.click("#note-edit-bucket")
    page.fill("#note-edit-title", "名前を変えた")
    page.click("#note-save")

    expect_bucket_asked(page)
    expect(page.locator("#note-form")).to_be_visible()
    expect(page.locator("#note-save")).to_have_text("保存")
    expect(page.locator("#note-edit-title")).to_have_value("名前を変えた")
    assert read_note(data, 1).title == "バケット無し"

    pick_bucket("案件X", "note-edit-bucket")
    page.click("#note-save")

    expect(page.locator("#note-view")).to_be_visible()
    assert (read_note(data, 1).title, read_note(data, 1).bucket) == ("名前を変えた", "案件X")


def test_archive_and_unarchive_write_at_once(
    page: Page, server: str, data: Path, note: None
) -> None:
    """アーカイブ archives the note without asking (the panel stays, its row leaves the list); アーカイブを戻す undoes it."""
    open_note(page, server)
    page.click("#note-archive")

    expect(page.locator("#note-archive")).to_have_text("アーカイブを戻す")
    expect(page.locator("#note-title .note-archived")).to_have_text("アーカイブ")
    expect(page.locator("#note-list > li")).to_have_count(0)
    expect(page.locator("#note-detail")).to_be_visible()
    assert read_note(data, 1).archived

    page.click("#note-archive")
    expect(page.locator("#note-archive")).to_have_text("アーカイブ")
    expect(page.locator("#note-list > li")).to_have_count(1)
    assert not read_note(data, 1).archived


def test_delete_asks_and_removes_the_file(page: Page, server: str, data: Path) -> None:
    """削除 asks with the note's title; やめる keeps it, 削除する removes its file and closes the panel.

    The note is created through the server, so that the test still passes if it runs git (by requesting ``git``): the
    server's delete then records the file's removal in git, which refuses a file the test's writes did not commit.
    """
    page.request.post(f"{server}api/notes", data={"title": "定例"})
    open_note(page, server)
    page.click("#note-delete")
    expect(page.locator("#confirm-title")).to_have_text("メモ「定例」を削除しますか")
    expect(page.locator("#confirm-message")).to_have_text(
        "本文の画像のファイルは残ります。data/ の git から戻せます"
    )
    expect(page.locator("#confirm-back")).to_have_text("やめる")
    expect(page.locator("#confirm-back")).to_be_focused()
    expect(page.locator("#confirm-proceed")).to_have_text("削除する")
    page.click("#confirm-back")
    assert note_path(data, 1).exists()

    page.click("#note-delete")
    page.click("#confirm-proceed")
    expect(page.locator("#note-detail")).to_be_hidden()
    expect(page.locator("#note-list > li")).to_have_count(0)
    assert not note_path(data, 1).exists()
    expect(page).to_have_url(f"{server}#notes")


def test_body_edit_on_the_body_frame_edits_with_the_focus_at_the_start_of_the_body(
    page: Page, server: str, note: None, expect_on_body_frame: Callable[[Locator, Locator, Locator], None]
) -> None:
    """本文を編集 is on the top line of the body's frame, under the buttons, and edits with the cursor in the body."""
    open_note(page, server)
    button = page.locator("#note-body-edit")
    expect(button).to_have_attribute("aria-label", "本文を編集")
    expect_on_body_frame(button, page.locator("#note-body"), page.locator(".note-actions"))

    button.click()

    expect(page.locator("#note-form")).to_be_visible()
    expect(page.locator("#note-view")).to_be_hidden()
    editor = page.locator("#note-edit-body")
    assert editor.evaluate(HAS_FOCUS)
    assert page.locator(NOTE_BODY_EDITOR).evaluate(READ_BODY_SELECTION) == {"from": 0, "to": 0}


def test_a_checkbox_of_the_body_is_saved(
    page: Page, server: str, data: Path, note: None
) -> None:
    """A checkbox of a task list in the body shown saves the body with the item checked."""
    open_note(page, server)
    page.locator("#note-body input.task-list-item-checkbox").click()

    expect(page.locator("#note-body input.task-list-item-checkbox")).to_be_checked()
    assert read_note(data, 1).body.startswith("- [x] 宿題")


def test_ctrl_a_after_a_click_on_the_body_selects_only_the_body(
    page: Page, server: str, note: None, selection: Callable[[Locator], tuple[str, bool]]
) -> None:
    """Ctrl+A (⌘+A) after a click on the note's body selects its content and nothing outside it, such as the title."""
    open_note(page, server)
    body = page.locator("#note-body")

    body.get_by_text("合意した").click()
    page.keyboard.press("ControlOrMeta+a")

    text, within = selection(body)
    assert text == re.sub(r"\s+", "", body.inner_text())
    assert within
    assert "定例" not in text


def test_unsaved_changes_are_asked_before_another_note_or_view(
    page: Page, server: str, data: Path, now: datetime, note: None
) -> None:
    """With the title changed, opening another note and changing the view ask first; 編集に戻る keeps all."""
    add_note(data, NewNote(title="別のメモ", date=dt.date(2026, 11, 1)), now)
    open_note(page, server)
    page.click("#note-edit")
    page.fill("#note-edit-title", "打ちかけ")

    page.locator('#note-list > li[data-id="2"]').click()
    expect(page.locator("#confirm-message")).to_have_text("タイトル")
    page.click("#confirm-back")
    expect(page.locator("#note-edit-title")).to_have_value("打ちかけ")
    expect(page).to_have_url(f"{server}#notes?note=1")

    page.click("#view-list")
    expect(page.locator("#confirm-message")).to_have_text("タイトル")
    page.click("#confirm-back")
    expect(page).to_have_url(f"{server}#notes?note=1")

    page.locator('#note-list > li[data-id="2"]').click()
    page.click("#confirm-proceed")
    expect(page.locator("#note-title")).to_contain_text("別のメモ")
    expect(page).to_have_url(f"{server}#notes?note=2")


def test_what_is_typed_in_another_note_opened_while_saving_is_kept(
    page: Page, server: str, data: Path, now: datetime, note: None, hold_writes: Callable
) -> None:
    """The title typed in note 2, opened while note 1's PATCH is held, stays once the save is done; the list reads it."""
    add_note(data, NewNote(title="別のメモ", date=dt.date(2026, 11, 1)), now)
    open_note(page, server)
    page.click("#note-edit")
    page.fill("#note-edit-title", "定例（改）")
    held = hold_writes(re.compile(r"/api/notes/1$"), "PATCH", lambda: page.click("#note-save"))
    expect(page.locator("#note-save")).to_have_text("保存中…")
    page.locator('#note-list > li[data-id="2"]').click()
    page.click("#confirm-proceed")  # the title typed is still unsaved while it is sent
    expect(page.locator("#note-title")).to_contain_text("別のメモ")
    page.click("#note-edit")
    page.fill("#note-edit-title", "別のメモ（改）")
    assert len(held.routes) == 1

    held.routes[0].continue_()

    expect(page.locator("#toast")).to_have_text("保存しました")  # told once the page is read again
    expect(page.locator('#note-list > li[data-id="1"] .issue-title')).to_have_text("定例（改）")
    expect(page.locator("#note-title")).to_contain_text("別のメモ")
    expect(page.locator("#note-form")).to_be_visible()
    expect(page.locator("#note-edit-title")).to_have_value("別のメモ（改）")


def test_a_pasted_image_is_saved_with_the_body(
    page: Page, server: str, data: Path, note: None, image_contents: dict[str, bytes]
) -> None:
    """An image pasted into the note's body is saved in images/ and the body refers to it."""
    open_note(page, server)
    page.click("#note-edit")
    page.locator(NOTE_BODY_CONTENT).click()
    page.keyboard.press("ControlOrMeta+End")
    png = {
        "name": "image.png",
        "type": "image/png",
        "base64": base64.b64encode(image_contents["png"]).decode(),
    }
    page.locator(NOTE_BODY_CONTENT).evaluate(PASTE, [png])
    expect(page.locator(NOTE_BODY_EDITOR)).to_contain_text("pending-image:1")
    page.click("#note-save")

    expect(page.locator("#note-view")).to_be_visible()
    expect(page.locator("#note-body img")).to_have_attribute(
        "src", re.compile(r"^/api/images/")
    )
    names = [path.name for path in (data / "images").iterdir()]
    assert len(names) == 1
    assert f"](../images/{names[0]})" in read_note(data, 1).body


def test_the_table_dialog_inserts_a_table_into_the_body(
    page: Page, server: str, data: Path, note: None
) -> None:
    """The table button of the note's format bar opens the table dialog; OK puts the table in the body, saved."""
    open_note(page, server)
    page.click("#note-edit")
    page.locator(NOTE_BODY_CONTENT).click()
    page.keyboard.press("ControlOrMeta+End")
    page.click("#note-format-bar .format-table")
    expect(page.locator("#table-dialog")).to_be_visible()
    page.click("#table-ok")
    page.click("#note-save")

    expect(page.locator("#note-body table")).to_have_count(1)
    assert "| --- |" in read_note(data, 1).body


def test_make_task_opens_a_draft_from_the_note_and_links_them(
    page: Page, server: str, data: Path, now: datetime, note: None
) -> None:
    """タスクを作る opens a task's draft from the note; 作成 adds the task to the note's tasks.

    The note's panel closes and the draft has the note's bucket and labels; the task's history has
    `作成（メモ 1 をもとに）`.
    """
    edit_note(data, 1, NoteEdit(archived=False), now)
    open_note(page, server)
    page.click("#note-make-task")

    expect(page.locator("#note-detail")).to_be_hidden()
    expect(page.locator("#detail")).to_be_visible()
    expect(page.locator("#detail-title")).to_have_text("メモ 1 から作る")
    expect(page.locator("#edit-bucket-chips .bucket-chip")).to_have_text("案件X")
    expect(page.locator("#edit-labels-chips .label")).to_have_text(["設計"])
    page.fill("#edit-title", "宿題をやる")
    page.click("#edit-save")

    expect(page.locator("#detail-title")).to_contain_text(" #3")
    expect(page.locator("#detail-notes li")).to_have_text(["2026-12-01 定例"])
    task = read_task(data, 3)
    assert (task.bucket, task.labels) == ("案件X", ("設計",))
    assert "作成（メモ 1 をもとに）" in task.markdown
    assert read_note(data, 1).tasks == (1, 3)
    expect(page.locator('#note-list > li[data-id="1"] .issue-meta')).to_contain_text(
        "タスク 2"
    )


def test_the_note_panel_folds_and_shows_again(
    page: Page, server: str, note: None
) -> None:
    """畳む hides the note's panel keeping it; #detail-expand shows it again."""
    open_note(page, server)
    page.click("#note-collapse")

    expect(page.locator("#note-detail")).to_be_hidden()
    expect(page.locator("#detail-expand")).to_be_enabled()
    page.click("#detail-expand")
    expect(page.locator("#note-detail")).to_be_visible()
    expect(page.locator("#detail-expand")).to_be_disabled()


def test_a_row_shows_a_folded_panel_again_with_its_note(
    page: Page, server: str, data: Path, now: datetime
) -> None:
    """With the panel of a note folded, a click of another row shows the panel again with that note."""
    add_note(data, NewNote(title="一つ目のメモ", date=dt.date(2026, 12, 1)), now)
    add_note(data, NewNote(title="二つ目のメモ", date=dt.date(2026, 12, 2)), now)
    open_note(page, server, 1)
    page.click("#note-collapse")
    expect(page.locator("#note-detail")).to_be_hidden()

    page.locator('#note-list > li[data-id="2"]').click()
    expect(page.locator("#note-detail")).to_be_visible()
    expect(page.locator("#note-title")).to_contain_text("二つ目のメモ")
    expect(page.locator("#detail-expand")).to_be_disabled()


def test_the_back_of_the_browser_leaves_the_notes_for_the_view_before(
    page: Page, server: str, note: None
) -> None:
    """From the list, a note opened by its link of the task panel closes on the browser's back, which shows the list."""
    page.goto(server)
    page.locator('#queue li[data-id="1"] .issue-title').click()
    page.locator("#detail-notes a").nth(0).click()
    expect(page.locator("#note-title")).to_contain_text("定例")

    page.go_back()
    expect(page).to_have_url(server)
    expect(page.locator("#list")).to_be_visible()
    expect(page.locator("#note-detail")).to_be_hidden()
    expect(page.locator("#view-list")).to_have_attribute("aria-pressed", "true")
