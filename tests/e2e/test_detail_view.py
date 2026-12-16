"""E2E tests of the detail panel's reading mode: the fields, the HTML of the body and history, and 編集.

The body's HTML includes its frame and look, and its checkboxes, which write the body.
"""

import re
from collections.abc import Callable
from dataclasses import replace
from datetime import date, datetime
from pathlib import Path

import pytest
from playwright.sync_api import Locator, Page, Request, expect

from tests.e2e.conftest import HAS_FOCUS, READ_BODY_SELECTION, READ_BOX
from worqueue.store.note_ops import NewNote, add_note
from worqueue.store.ops import NewTask, add_task, close_task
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


def history_section(page: Page) -> Locator:
    """Return the folding of the history (``<details id="history-section">``)."""
    return page.locator("#history-section")


def toggle_history(page: Page) -> None:
    """Click the heading of the history, which unfolds or folds it."""
    page.click("#history-section > summary")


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


def test_edit_cancel_and_save_switch_between_the_modes(
    page: Page, server: str, data: Path, now: datetime, fill_body: Callable[[str], None]
) -> None:
    """編集 shows the form, キャンセル sends nothing and puts the values back, and 保存 shows the new values."""
    add_task(data, NewTask(title="元のタイトル", kind="implement", bucket="案件A", body="元の本文"), now)
    before = (data / "tasks" / "1.md").read_bytes()
    open_task(page, server, 1)

    page.click("#detail-edit")
    expect(page.locator("#edit-form")).to_be_visible()
    expect(page.locator("#detail-view")).to_be_hidden()

    page.fill("#edit-title", "変えたタイトル")
    page.click("#edit-cancel")
    page.click("#confirm-proceed")
    expect(page.locator("#detail-view")).to_be_visible()
    expect(page.locator("#edit-form")).to_be_hidden()
    assert (data / "tasks" / "1.md").read_bytes() == before
    page.click("#detail-edit")
    expect(page.locator("#edit-title")).to_have_value("元のタイトル")

    fill_body("**新しい**")
    page.click("#edit-save")
    expect(page.locator("#detail-view")).to_be_visible()
    expect(page.locator("#edit-form")).to_be_hidden()
    expect(page.locator("#detail-body strong")).to_have_text("新しい")
    assert body_of(read_task(data, 1).markdown) == "**新しい**"
    expect(page.locator("#error")).to_be_hidden()


def test_the_heading_has_the_icon_buttons_edit_base_collapse_and_close(
    page: Page, server: str, data: Path, now: datetime
) -> None:
    """To read, the heading has only icons (編集, このタスクをもとに作る, 詳細パネルを畳む, 閉じる); to edit, 畳む and 閉じる."""
    add_task(data, NewTask(title="タスク", kind="implement"), now)
    open_task(page, server, 1)
    buttons = page.locator(".detail-actions > button:visible")
    names = ["編集", "このタスクをもとに作る", "詳細パネルを畳む", "閉じる"]

    expect(buttons).to_have_count(4)
    for index, name in enumerate(names):
        expect(buttons.nth(index)).to_have_attribute("aria-label", name)
        expect(buttons.nth(index)).to_have_attribute("title", name)
        expect(buttons.nth(index)).to_have_text("")
        expect(buttons.nth(index).locator("svg")).to_have_count(1)
    expect(page.locator("#detail .task-menu")).to_have_count(0)

    page.click("#detail-edit")
    expect(buttons).to_have_count(2)
    expect(buttons.first).to_have_id("detail-collapse")
    expect(buttons.last).to_have_id("detail-close")
    page.click("#edit-cancel")
    expect(buttons).to_have_count(4)


def test_close_turns_red_on_hover_and_the_other_icons_do_not(
    page: Page, server: str, data: Path, now: datetime, style: Callable[[Locator, str], str]
) -> None:
    """The lines of 閉じる turn --danger on hover; those of 編集 do not."""
    add_task(data, NewTask(title="タスク", kind="implement"), now)
    open_task(page, server, 1)
    danger = "rgb(207, 34, 46)"

    assert style(page.locator("#detail-close"), "color") != danger
    page.hover("#detail-close")
    assert style(page.locator("#detail-close"), "color") == danger
    page.hover("#detail-edit")
    assert style(page.locator("#detail-edit"), "color") != danger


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


def test_the_body_is_in_a_frame_with_headings_and_rules_like_github(
    page: Page, server: str, data: Path, now: datetime, style: Callable[[Locator, str], str]
) -> None:
    """Only the body has a frame; h1 is largest, h2 and h3 are of one size (h1 and h2 underlined); a rule is thick."""
    add_task(data, NewTask(title="見出しのあるタスク", kind="implement", body="# 一\n\n二\n---\n\n文\n\n***\n\n### 三"), now)

    open_task(page, server, 1)

    body = page.locator("#detail-body")
    expect(body.locator("h2")).to_have_text("二")
    assert (style(body, "borderTopWidth"), style(body, "borderTopStyle")) == ("1px", "solid")
    assert style(body, "borderTopLeftRadius") == "6px"
    assert style(page.locator("#history"), "borderTopWidth") == "0px"
    headings = [body.locator(tag) for tag in ("h1", "h2", "h3")]
    assert [style(heading, "fontSize") for heading in headings] == ["20px", "17px", "17px"]
    assert [style(heading, "borderBottomWidth") for heading in headings] == ["1px", "1px", "0px"]
    assert style(body.locator("hr"), "height") == "3.75px"


def test_an_empty_body_is_in_the_frame_too(
    page: Page, server: str, data: Path, now: datetime, style: Callable[[Locator, str], str]
) -> None:
    """The frame is drawn around 本文はありません as well."""
    add_task(data, NewTask(title="本文なし", kind="implement"), now)

    open_task(page, server, 1)

    body = page.locator("#detail-body")
    expect(body.locator("p.muted")).to_have_text("本文はありません")
    assert style(body, "borderTopWidth") == "1px"


def test_ctrl_a_after_a_click_on_the_body_selects_only_the_body(
    page: Page, server: str, data: Path, now: datetime, selection: Callable[[Locator], tuple[str, bool]]
) -> None:
    """Ctrl+A (⌘+A) after a click on the body selects its content and nothing outside it, such as the title."""
    add_task(data, NewTask(title="選ぶタスク", kind="implement", body="一つ目の段落\n\n二つ目の段落"), now)
    open_task(page, server, 1)
    body = page.locator("#detail-body")

    body.get_by_text("二つ目の段落").click()
    page.keyboard.press("ControlOrMeta+a")

    text, within = selection(body)
    assert text == re.sub(r"\s+", "", body.inner_text())
    assert within
    assert "選ぶタスク" not in text


def test_ctrl_a_on_a_checkbox_of_the_body_selects_only_the_body(
    page: Page, server: str, data: Path, now: datetime, selection: Callable[[Locator], tuple[str, bool]]
) -> None:
    """With the focus on a checkbox of the body (focused, as a click would write the body), Ctrl+A selects the body."""
    add_task(data, NewTask(title="選ぶタスク", kind="implement", body="手順\n\n- [ ] 一つ目\n- [x] 二つ目"), now)
    open_task(page, server, 1)
    body = page.locator("#detail-body")

    body.locator("input.task-list-item-checkbox").first.focus()
    page.keyboard.press("ControlOrMeta+a")

    text, within = selection(body)
    assert text == re.sub(r"\s+", "", body.inner_text())
    assert within
    assert "選ぶタスク" not in text


def test_ctrl_a_with_the_focus_outside_the_body_selects_the_page(
    page: Page, server: str, data: Path, now: datetime, selection: Callable[[Locator], tuple[str, bool]]
) -> None:
    """After a click on the body and then on the title, Ctrl+A is the browser's: it selects the title too."""
    add_task(data, NewTask(title="選ぶタスク", kind="implement", body="一つ目の段落\n\n二つ目の段落"), now)
    open_task(page, server, 1)
    body = page.locator("#detail-body")

    body.get_by_text("二つ目の段落").click()
    page.locator("#detail-title").click()
    page.keyboard.press("ControlOrMeta+a")

    text, within = selection(body)
    assert "選ぶタスク" in text
    assert not within


def test_a_click_on_the_body_draws_no_focus_ring(
    page: Page, server: str, data: Path, now: datetime, style: Callable[[Locator, str], str]
) -> None:
    """The body takes the focus by a click without an outline, so it looks as before."""
    add_task(data, NewTask(title="選ぶタスク", kind="implement", body="一つ目の段落"), now)
    open_task(page, server, 1)
    body = page.locator("#detail-body")

    body.get_by_text("一つ目の段落").click()

    expect(body).to_be_focused()
    assert style(body, "outlineStyle") == "none"


def test_body_edit_sits_on_the_top_line_of_the_body_frame(
    page: Page, server: str, data: Path, now: datetime, expect_on_body_frame: Callable[[Locator, Locator, Locator], None]
) -> None:
    """本文を編集 is on the frame's top line near its right corner, over neither the body's text nor the fields."""
    add_task(data, NewTask(title="本文のあるタスク", kind="implement", body="本文の最初の段落"), now)

    open_task(page, server, 1)

    button = page.locator("#detail-body-edit")
    expect(button).to_be_visible()
    expect(button).to_have_attribute("aria-label", "本文を編集")
    expect(button).to_have_attribute("title", "本文を編集")
    expect(button.locator("svg")).to_have_count(1)
    expect_on_body_frame(button, page.locator("#detail-body"), page.locator("#detail-fields"))


@pytest.mark.parametrize("field_was", ["below", "above"])
def test_body_edit_edits_with_the_focus_at_the_start_of_the_body_shown(
    page: Page, server: str, data: Path, now: datetime, field_was: str
) -> None:
    """本文を編集 edits with the cursor at the start of the body, and the panel scrolls its field's top into view.

    The field is first out of view: below the panel's bottom (a low window), or above under the heading's row (the
    notes of the task, shown only to read, are taller than the edit form's fields before the body).
    """
    body = "\n\n".join(f"段落 {number}" for number in range(1, 81))
    add_task(data, NewTask(title="本文の長いタスク", kind="implement", body=body), now)
    if field_was == "below":
        page.set_viewport_size({"width": 1280, "height": 480})
    else:
        for number in range(1, 41):
            add_note(data, NewNote(title=f"会議 {number}", date=date(2026, 12, 1), tasks=(1,)), now)
    open_task(page, server, 1)
    page.locator("#detail-body-edit").evaluate("(button) => button.scrollIntoView({ block: 'start' })")

    page.click("#detail-body-edit")

    expect(page.locator("#edit-form")).to_be_visible()
    expect(page.locator("#detail-view")).to_be_hidden()
    editor = page.locator("#edit-body")
    assert editor.evaluate(HAS_FOCUS)
    assert editor.locator(".cm-editor").evaluate(READ_BODY_SELECTION) == {"from": 0, "to": 0}
    top = editor.evaluate(READ_BOX)["top"]
    assert page.locator("#detail .detail-head").evaluate(READ_BOX)["bottom"] <= top
    assert top < page.locator("#detail").evaluate(READ_BOX)["bottom"]


@pytest.mark.parametrize("closed", [False, True], ids=["without-body", "done"])
def test_body_edit_is_there_for_an_empty_body_and_a_closed_task(
    page: Page, server: str, data: Path, now: datetime, closed: bool
) -> None:
    """本文を編集 is shown with 本文はありません and for a done task, and shows the edit form."""
    add_task(data, NewTask(title="本文なし", kind="implement"), now)
    if closed:
        close_task(data, 1, "done", None, now)
    open_task(page, f"{server}#?status=closed" if closed else server, 1)

    expect(page.locator("#detail-body")).to_have_text("本文はありません")
    expect(page.locator("#detail-body-edit")).to_be_visible()
    page.click("#detail-body-edit")
    expect(page.locator("#edit-form")).to_be_visible()


def test_a_checkbox_of_the_body_checks_its_item_in_the_body(page: Page, server: str, data: Path, now: datetime) -> None:
    """Clicking a checkbox saves the body with only that item's mark toggled, adds 本文を変更, and redraws it."""
    add_task(data, NewTask(title="手順のあるタスク", kind="implement", body="手順\n\n- [ ] 一つ目\n- [x] 二つ目"), now)
    open_task(page, server, 1)
    first = page.locator("#detail-body li", has_text="一つ目").locator("input")
    second = page.locator("#detail-body li", has_text="二つ目").locator("input")

    first.click()

    expect(page.locator("#history")).to_contain_text("本文を変更")
    expect(first).to_be_checked()
    assert body_of(read_task(data, 1).markdown) == "手順\n\n- [x] 一つ目\n- [x] 二つ目"

    second.click()

    expect(second).not_to_be_checked()
    expect(page.locator("#history li", has_text="本文を変更")).to_have_count(2)
    assert body_of(read_task(data, 1).markdown) == "手順\n\n- [x] 一つ目\n- [ ] 二つ目"
    expect(page.locator("#error")).to_be_hidden()


def test_a_checkbox_asks_before_discarding_an_unsaved_entry(page: Page, server: str, data: Path, now: datetime) -> None:
    """With an entry of the history typed, a checkbox asks first; going back writes nothing and keeps the entry."""
    add_task(data, NewTask(title="タスク", kind="implement", body="- [ ] 一つ目"), now)
    before = (data / "tasks" / "1.md").read_bytes()
    open_task(page, server, 1)
    toggle_history(page)
    page.fill("#log-content", "打ちかけ")

    page.locator("#detail-body .task-list-item-checkbox").click()

    expect(page.locator("#confirm-dialog")).to_be_visible()
    expect(page.locator("#confirm-message")).to_have_text("履歴の追記")
    page.click("#confirm-back")
    expect(page.locator("#confirm-dialog")).to_be_hidden()
    expect(page.locator("#log-content")).to_have_value("打ちかけ")
    expect(page.locator("#detail-body .task-list-item-checkbox")).not_to_be_checked()
    assert (data / "tasks" / "1.md").read_bytes() == before


def test_a_checkbox_does_nothing_while_a_write_of_the_panel_runs(
    page: Page, server: str, data: Path, now: datetime, hold_writes: Callable
) -> None:
    """While an entry is being sent, a checkbox sends nothing (追記 is disabled meanwhile, so one entry is sent)."""
    add_task(data, NewTask(title="タスク", kind="implement", body="- [ ] 一つ目"), now)
    open_task(page, server, 1)
    edits: list[Request] = []
    page.on("request", lambda request: edits.append(request) if request.method == "PATCH" else None)
    toggle_history(page)
    page.fill("#log-content", "一回目")
    held = hold_writes(re.compile(r"/api/tasks/1/log$"), "POST", lambda: page.click("#log-submit"))
    assert len(held.routes) == 1

    page.locator("#detail-body .task-list-item-checkbox").click()
    page.wait_for_timeout(300)

    assert edits == []
    held.routes[0].continue_()
    expect(page.locator("#history")).to_contain_text("一回目")
    assert len(held.routes) == 1
    assert body_of(read_task(data, 1).markdown) == "- [ ] 一つ目"
    expect(page.locator("#error")).to_be_hidden()


def test_a_checkbox_of_the_history_is_disabled(page: Page, server: str, data: Path, now: datetime) -> None:
    """A task list item written in the history has a checkbox that cannot be checked."""
    add_task(data, NewTask(title="タスク", kind="implement"), now)
    task = read_task(data, 1)
    write_task(data, replace(task, markdown=f"{task.markdown}\n- [ ] 履歴の項目"))

    open_task(page, server, 1)

    expect(page.locator("#history .task-list-item-checkbox")).to_be_disabled()


def test_an_alert_has_its_title_and_icon(page: Page, server: str, data: Path, now: datetime) -> None:
    """``> [!WARNING]`` is shown as an alert titled Warning with an icon, without the mark."""
    add_task(data, NewTask(title="注意のあるタスク", kind="implement", body="> [!WARNING]\n> 気をつける"), now)

    open_task(page, server, 1)

    alert = page.locator("#detail-body .markdown-alert-warning")
    expect(alert.locator(".markdown-alert-title")).to_have_text("Warning")
    expect(alert.locator(".markdown-alert-title svg")).to_have_count(1)
    expect(alert).to_contain_text("気をつける")
    expect(alert).not_to_contain_text("[!WARNING]")


def test_the_history_is_folded_when_a_task_is_opened_and_its_heading_unfolds_and_folds_it(
    page: Page, server: str, data: Path, now: datetime
) -> None:
    """Opening a task shows the heading 履歴 with the history folded; a click unfolds it, another folds it."""
    add_task(data, NewTask(title="履歴のあるタスク", kind="implement"), now)

    open_task(page, server, 1)

    expect(history_section(page)).to_have_js_property("open", False)
    expect(page.locator("#history")).to_be_hidden()
    expect(page.locator("#history-section > summary")).to_be_visible()
    expect(page.locator("#history-section > summary")).to_have_text("履歴")

    toggle_history(page)
    expect(page.locator("#history li")).to_be_visible()
    expect(page.locator("#history li")).to_contain_text("作成")

    toggle_history(page)
    expect(page.locator("#history")).to_be_hidden()


def test_the_log_form_is_folded_with_the_history_and_close_is_not(
    page: Page, server: str, data: Path, now: datetime
) -> None:
    """Folded, the entry is hidden and 完了にする shown; unfolded, the entry is under the history and logs into it."""
    add_task(data, NewTask(title="追記するタスク", kind="implement"), now)
    open_task(page, server, 1)

    for name in ("#log-content", "#log-submit"):
        expect(page.locator(name)).to_be_hidden()
    expect(page.locator("#close-done")).to_be_visible()

    toggle_history(page)
    expect(page.locator("#history-section > #history + #log-form")).to_have_count(1)
    for name in ("#log-content", "#log-submit"):
        expect(page.locator(name)).to_be_visible()
    page.fill("#log-content", "展開して追記")
    page.click("#log-submit")

    expect(page.locator("#history li", has_text="展開して追記")).to_be_visible()
    expect(page.locator("#log-content")).to_have_value("")
    expect(history_section(page)).to_have_js_property("open", True)


def test_reopen_is_shown_with_the_history_folded(page: Page, server: str, data: Path, now: datetime) -> None:
    """For a closed task with the history folded, 開き直す is shown and the entry is hidden."""
    add_task(data, NewTask(title="終えた", kind="implement"), now)
    close_task(data, 1, "done", None, now)
    open_task(page, f"{server}#?status=closed", 1)

    expect(history_section(page)).to_have_js_property("open", False)
    expect(page.locator("#reopen")).to_be_visible()
    expect(page.locator("#log-content")).to_be_hidden()


def test_an_entry_typed_and_folded_is_kept_and_asked_about(page: Page, server: str, data: Path, now: datetime) -> None:
    """Folding keeps a typed entry; closing the panel asks about it, and 編集に戻る keeps it and the history folded."""
    add_task(data, NewTask(title="打ちかけのタスク", kind="implement"), now)
    open_task(page, server, 1)
    toggle_history(page)
    page.fill("#log-content", "打ちかけ")
    toggle_history(page)
    expect(page.locator("#log-content")).to_be_hidden()

    page.click("#detail-close")

    expect(page.locator("#confirm-dialog")).to_be_visible()
    expect(page.locator("#confirm-message")).to_have_text("履歴の追記")
    page.click("#confirm-back")
    expect(page.locator("#confirm-dialog")).to_be_hidden()
    expect(page.locator("#detail")).to_be_visible()
    expect(history_section(page)).to_have_js_property("open", False)
    toggle_history(page)
    expect(page.locator("#log-content")).to_have_value("打ちかけ")


def test_a_reading_again_keeps_the_history_unfolded(page: Page, server: str, data: Path, now: datetime) -> None:
    """Logging with the history unfolded reads the task again and keeps it unfolded, showing the line logged."""
    add_task(data, NewTask(title="展開して追記するタスク", kind="implement"), now)
    open_task(page, server, 1)
    toggle_history(page)
    expect(page.locator("#history")).to_be_visible()

    page.fill("#log-content", "展開して追記")
    page.click("#log-submit")

    expect(page.locator("#history li", has_text="展開して追記")).to_be_visible()
    expect(page.locator("#log-content")).to_have_value("")
    expect(history_section(page)).to_have_js_property("open", True)


def test_opening_another_task_folds_the_history(page: Page, server: str, data: Path, now: datetime) -> None:
    """The history and its entry unfolded for a task are folded when another task is opened."""
    add_task(data, NewTask(title="一つ目", kind="implement"), now)
    add_task(data, NewTask(title="二つ目", kind="implement"), now)
    open_task(page, server, 1)
    toggle_history(page)
    expect(history_section(page)).to_have_js_property("open", True)

    page.locator('#queue li[data-id="2"] .issue-title').click()

    expect(page.locator("#detail-title")).to_have_text("二つ目 #2")
    expect(history_section(page)).to_have_js_property("open", False)
    expect(page.locator("#history")).to_be_hidden()
    expect(page.locator("#log-content")).to_be_hidden()


def test_esc_and_a_click_outside_the_panel_keep_the_history_unfolded(
    page: Page, server: str, data: Path, now: datetime
) -> None:
    """The history is not a drop-down menu: Esc and a click on the list's empty room leave it unfolded."""
    add_task(data, NewTask(title="外をクリックするタスク", kind="implement"), now)
    open_task(page, server, 1)
    toggle_history(page)
    expect(history_section(page)).to_have_js_property("open", True)

    page.keyboard.press("Escape")
    row = page.locator('#queue li[data-id="1"]').bounding_box()
    assert row is not None
    page.mouse.click(row["x"] + 10, row["y"] + row["height"] + 40)

    expect(history_section(page)).to_have_js_property("open", True)
    expect(page.locator("#detail-title")).to_have_text("外をクリックするタスク #1")
