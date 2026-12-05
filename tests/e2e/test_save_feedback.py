"""E2E tests of a write of a detail panel in progress and its success told by the toast (see "Web UI の詳細パネル" in docs/spec.md).

The writes are held by ``page.route`` to read the panel while they run, then continued (or answered by the test).
"""

import datetime as dt
from collections.abc import Callable
from datetime import datetime
from pathlib import Path

import pytest
from playwright.sync_api import Locator, Page, Route, expect

from worqueue.store.note_ops import NewNote, add_note
from worqueue.store.ops import NewTask, add_task, close_task
from worqueue.store.task import read_task

pytestmark = pytest.mark.e2e

# How long a test waits for a request to be held, in steps of HELD_POLL_MS.
HELD_POLLS = 100
HELD_POLL_MS = 50


def hold(page: Page, pattern: str, method: str) -> list[Route]:
    """Hold the page's requests of ``method`` to ``pattern`` until the test continues them; let the others through.

    Parameters
    ----------
    page : Page
        The page whose requests are routed.
    pattern : str
        The glob of the URLs routed.
    method : str
        The method of the requests held.

    Returns
    -------
    list[Route]
        The held requests, appended as they are sent.
    """
    held: list[Route] = []
    page.route(pattern, lambda route: held.append(route) if route.request.method == method else route.continue_())
    return held


def wait_held(page: Page, held: list[Route]) -> None:
    """Wait until a request is held in ``held``.

    Parameters
    ----------
    page : Page
        The page that sends it.
    held : list[Route]
        The list of ``hold``.
    """
    for _ in range(HELD_POLLS):
        if held:
            return
        page.wait_for_timeout(HELD_POLL_MS)
    raise AssertionError("no request was held")


def style(locator: Locator, name: str) -> str:
    """Return the computed value of the CSS property ``name`` (camelCase) of the element of ``locator``."""
    return locator.evaluate("(element, name) => getComputedStyle(element)[name]", name)


def has_attribute(locator: Locator, name: str) -> bool:
    """Return whether the element of ``locator`` has the attribute ``name``."""
    return locator.evaluate("(element, name) => element.hasAttribute(name)", name)


def open_task(page: Page, url: str) -> None:
    """Open a URL of the page and task 1's row in the detail panel."""
    page.goto(url)
    page.locator('#queue li[data-id="1"] .issue-title').click()
    expect(page.locator("#detail-title")).to_contain_text("#1")


def open_editing(page: Page, server: str) -> None:
    """Open task 1 in the detail panel, in the edit mode."""
    open_task(page, server)
    page.click("#detail-edit")
    expect(page.locator("#edit-form")).to_be_visible()


def expect_toast(page: Page, text: str) -> None:
    """Expect the toast to show ``text``, then to be hidden within 3 seconds."""
    toast = page.locator("#toast")
    expect(toast).to_be_visible()
    expect(toast).to_have_text(text)
    expect(toast).to_be_hidden(timeout=3000)


@pytest.fixture
def task(data: Path, now: datetime) -> None:
    """Add task 1, open."""
    add_task(data, NewTask(title="タスク", kind="implement"), now)


def test_saving_shows_its_progress_and_sends_once(page: Page, server: str, data: Path, task: None) -> None:
    """While its PATCH is held, 保存 is busy (保存中…, a spinner) and disabled, キャンセル too, and the form inert; a second click sends nothing."""
    open_editing(page, server)
    patches = hold(page, "**/api/tasks/1", "PATCH")
    page.fill("#edit-title", "新しいタイトル")

    page.click("#edit-save")
    wait_held(page, patches)

    save = page.locator("#edit-save")
    expect(save).to_be_disabled()
    expect(save).to_have_attribute("aria-busy", "true")
    expect(save).to_have_text("保存中…")
    expect(save.locator(".spinner")).to_be_visible()
    expect(page.locator("#edit-cancel")).to_be_disabled()
    expect(page.locator("#edit-form")).to_have_js_property("inert", True)
    save.click(force=True)
    page.wait_for_timeout(300)
    assert len(patches) == 1

    patches[0].continue_()

    expect(page.locator("#detail-view")).to_be_visible()
    expect(page.locator("#edit-form")).to_be_hidden()
    expect(page.locator("#detail-title")).to_have_text("新しいタイトル #1")
    expect_toast(page, "保存しました")
    assert read_task(data, 1).title == "新しいタイトル"


def test_a_refused_save_ends_its_progress_without_the_toast(page: Page, server: str, task: None) -> None:
    """A PATCH answered 400 leaves the edit mode with what was typed and 保存 as it was, shows the error, and no toast."""
    open_editing(page, server)
    page.route(
        "**/api/tasks/1",
        lambda route: (
            route.fulfill(status=400, json={"error": "タイトルが長すぎます"})
            if route.request.method == "PATCH"
            else route.continue_()
        ),
    )
    page.fill("#edit-title", "新しいタイトル")

    page.click("#edit-save")

    expect(page.locator("#error")).to_have_text("タイトルが長すぎます")
    save = page.locator("#edit-save")
    expect(page.locator("#edit-form")).to_be_visible()
    expect(save).to_have_text("保存")
    expect(save).to_be_enabled()
    assert not has_attribute(save, "aria-busy")
    expect(page.locator("#edit-form")).to_have_js_property("inert", False)
    expect(page.locator("#edit-title")).to_have_value("新しいタイトル")
    page.wait_for_timeout(300)
    expect(page.locator("#toast")).to_be_hidden()


def test_creating_a_draft_shows_its_progress_and_the_toast(page: Page, server: str, data: Path, task: None) -> None:
    """作成 of an empty draft is busy as 作成中… while its POST is held, and tells 作成しました once created."""
    page.goto(server)
    expect(page.locator('#queue li[data-id="1"]')).to_be_visible()
    page.click("#add-button")
    page.fill("#edit-title", "新しいタスク")
    posts = hold(page, "**/api/tasks", "POST")

    page.click("#edit-save")
    wait_held(page, posts)

    save = page.locator("#edit-save")
    expect(save).to_have_attribute("aria-busy", "true")
    expect(save).to_be_disabled()
    expect(save).to_have_text("作成中…")

    posts[0].continue_()

    expect(page.locator("#detail-title")).to_have_text("新しいタスク #2")
    expect_toast(page, "作成しました")
    assert read_task(data, 2).title == "新しいタスク"


def log(page: Page) -> None:
    """Open the history and send an entry by 追記."""
    page.click("#history-section > summary")
    page.fill("#log-content", "進めた")
    page.click("#log-submit")


@pytest.mark.parametrize(
    ("press", "button", "pattern", "method", "told"),
    [
        (log, "#log-submit", "**/api/tasks/1/log", "POST", "追記しました"),
        (lambda page: page.click("#close-done"), "#close-done", "**/api/tasks/1/close", "POST", "完了にしました"),
        (lambda page: page.click("#close-cancel"), "#close-cancel", "**/api/tasks/1/close", "POST", "中止にしました"),
        # Enter in the reason sends the close form as by its first button, 完了にする.
        (lambda page: page.press("#close-reason", "Enter"), "#close-done", "**/api/tasks/1/close", "POST", "完了にしました"),
    ],
    ids=["log", "done", "cancel", "enter-in-reason"],
)
def test_the_buttons_of_the_record_show_their_progress_and_the_toast(
    page: Page,
    server: str,
    task: None,
    press: Callable[[Page], None],
    button: str,
    pattern: str,
    method: str,
    told: str,
) -> None:
    """追記, 完了にする, and 中止にする are busy and disabled while their write is held, then tell it in the toast."""
    open_task(page, server)
    held = hold(page, pattern, method)

    press(page)
    wait_held(page, held)

    expect(page.locator(button)).to_have_attribute("aria-busy", "true")
    expect(page.locator(button)).to_be_disabled()
    expect(page.locator(button).locator(".spinner")).to_be_visible()
    for other in ("#log-submit", "#close-done", "#close-cancel"):
        expect(page.locator(other)).to_be_disabled()

    held[0].continue_()

    expect_toast(page, told)
    assert not has_attribute(page.locator(button), "aria-busy")


def test_reopening_shows_its_progress_and_the_toast(page: Page, server: str, data: Path, now: datetime) -> None:
    """開き直す is busy and disabled while its PATCH is held, then tells 開き直しました."""
    add_task(data, NewTask(title="終えた", kind="implement"), now)
    close_task(data, 1, "done", None, now)
    open_task(page, f"{server}#?status=closed")
    patches = hold(page, "**/api/tasks/1", "PATCH")

    page.click("#reopen")
    wait_held(page, patches)

    expect(page.locator("#reopen")).to_have_attribute("aria-busy", "true")
    expect(page.locator("#reopen")).to_be_disabled()

    patches[0].continue_()

    expect(page.locator("#detail-status")).to_have_text("todo")
    expect_toast(page, "開き直しました")


def test_save_can_be_pressed_only_with_changes(page: Page, server: str, task: None) -> None:
    """保存 is disabled and faded with nothing changed; once the title changes, it is the green main button, not dirty."""
    page.emulate_media(color_scheme="light")
    open_editing(page, server)
    save = page.locator("#edit-save")

    expect(save).to_be_disabled()
    assert style(save, "opacity") == "0.5"

    page.fill("#edit-title", "新しいタイトル")

    expect(save).to_be_enabled()
    expect(save).to_have_css("background-color", "rgb(31, 136, 61)")
    assert "dirty" not in (save.get_attribute("class") or "").split()


def test_the_spinner_stays_still_with_reduced_motion(page: Page, server: str, task: None) -> None:
    """With the reduced motion preferred, the spinner of a busy 保存 is shown without its animation."""
    page.emulate_media(reduced_motion="reduce")
    open_editing(page, server)
    patches = hold(page, "**/api/tasks/1", "PATCH")
    page.fill("#edit-title", "新しいタイトル")

    page.press("#edit-title", "Enter")
    wait_held(page, patches)

    spinner = page.locator("#edit-save .spinner")
    expect(spinner).to_be_visible()
    assert style(spinner, "animationName") == "none"
    patches[0].continue_()
    expect_toast(page, "保存しました")


def test_saving_a_note_shows_its_progress_and_the_toast(page: Page, server: str, data: Path, now: datetime) -> None:
    """The note's 保存 is busy as 保存中… while its PATCH is held, with キャンセル disabled and the form inert, then tells 保存しました."""
    add_note(data, NewNote(title="定例", date=dt.date(2026, 12, 1)), now)
    page.goto(f"{server}#notes?note=1")
    page.click("#note-edit")
    patches = hold(page, "**/api/notes/1", "PATCH")
    page.fill("#note-edit-title", "週次の定例")

    page.click("#note-save")
    wait_held(page, patches)

    save = page.locator("#note-save")
    expect(save).to_have_attribute("aria-busy", "true")
    expect(save).to_be_disabled()
    expect(save).to_have_text("保存中…")
    expect(page.locator("#note-cancel")).to_be_disabled()
    expect(page.locator("#note-form")).to_have_js_property("inert", True)

    patches[0].continue_()

    expect(page.locator("#note-form")).to_be_hidden()
    expect_toast(page, "保存しました")


def test_opening_another_task_while_saving_ends_the_progress(page: Page, server: str, data: Path, now: datetime) -> None:
    """Task 2 opened while task 1's PATCH is held can be edited at once; the save goes on and still tells 保存しました."""
    add_task(data, NewTask(title="タスク", kind="implement"), now)
    add_task(data, NewTask(title="別のタスク", kind="implement"), now)
    open_editing(page, server)
    patches = hold(page, "**/api/tasks/1", "PATCH")
    page.fill("#edit-title", "新しいタイトル")
    page.click("#edit-save")
    wait_held(page, patches)

    page.locator('#queue li[data-id="2"] .issue-title').click()
    page.click("#confirm-proceed")  # the title typed is still unsaved while it is sent
    expect(page.locator("#detail-title")).to_have_text("別のタスク #2")
    page.click("#detail-edit")

    save = page.locator("#edit-save")
    expect(page.locator("#edit-form")).to_have_js_property("inert", False)
    expect(save).to_have_text("保存")
    expect(save).to_be_disabled()
    assert not has_attribute(save, "aria-busy")
    expect(page.locator("#edit-cancel")).to_be_enabled()
    page.fill("#edit-title", "別のタスク（改）")
    expect(save).to_be_enabled()

    patches[0].continue_()

    expect_toast(page, "保存しました")
    assert read_task(data, 1).title == "新しいタイトル"


def test_what_is_typed_in_another_task_opened_while_saving_is_kept(
    page: Page, server: str, data: Path, now: datetime
) -> None:
    """The title typed in task 2, opened while task 1's PATCH is held, stays once the save is done; the queue reads it."""
    add_task(data, NewTask(title="タスク", kind="implement"), now)
    add_task(data, NewTask(title="別のタスク", kind="implement"), now)
    open_editing(page, server)
    patches = hold(page, "**/api/tasks/1", "PATCH")
    page.fill("#edit-title", "新しいタイトル")
    page.click("#edit-save")
    wait_held(page, patches)
    page.locator('#queue li[data-id="2"] .issue-title').click()
    page.click("#confirm-proceed")  # the title typed is still unsaved while it is sent
    expect(page.locator("#detail-title")).to_have_text("別のタスク #2")
    page.click("#detail-edit")
    page.fill("#edit-title", "別のタスク（改）")

    patches[0].continue_()

    expect_toast(page, "保存しました")  # told once the page is read again
    expect(page.locator('#queue li[data-id="1"] .issue-title')).to_have_text("新しいタイトル")
    expect(page.locator("#detail-title")).to_have_text("別のタスク #2")
    expect(page.locator("#edit-form")).to_be_visible()
    expect(page.locator("#edit-title")).to_have_value("別のタスク（改）")
