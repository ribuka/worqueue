"""E2E tests of the dependencies in the detail panel: the candidates, the closed tasks found, the chips, and saving."""

import json
import re
from collections.abc import Callable
from dataclasses import replace
from datetime import datetime
from pathlib import Path

import pytest
from playwright.sync_api import Locator, Page, Request, expect

from worqueue.store.ops import NewTask, add_task, close_task
from worqueue.store.task import read_task, write_task

pytestmark = pytest.mark.e2e

Git = Callable[..., str]
TITLES = ("設計", "実装", "レビュー", "リリース")


def make(data: Path, now: datetime, *titles: str) -> None:
    """Add a task of each title, in order, with a bucket (保存 needs one)."""
    for title in titles:
        add_task(data, NewTask(title=title, kind="implement", bucket="案件A"), now)


def set_dependencies(data: Path, task_id: int, depends_on: tuple[int, ...]) -> None:
    """Write a task's dependencies in its file by hand (no check, no commit)."""
    write_task(data, replace(read_task(data, task_id), depends_on=depends_on))


def open_editing(page: Page, server: str, task_id: int) -> None:
    """Open the page, the task in the detail panel, and its edit form."""
    page.goto(server)
    page.locator(f'#queue li[data-id="{task_id}"] .issue-title').click()
    page.click("#detail-edit")


def rows(page: Page) -> Locator:
    """Return the rows of the dependencies popup, headings included."""
    return page.locator("#edit-depends-menu .picker-list > li")


def box(page: Page, task_id: int) -> Locator:
    """Return the checkbox of a task's row in the dependencies popup."""
    return page.locator("#edit-depends-menu .picker-item", has_text=re.compile(rf"^#{task_id}(?!\d)")).locator("input")


def chips(page: Page) -> Locator:
    """Return the dependency chips of the edit form."""
    return page.locator("#edit-depends-chips .dependency")


def test_the_queue_is_listed_without_the_task_and_narrowed_by_id_or_title(
    page: Page, server: str, data: Path, now: datetime
) -> None:
    """The other tasks of the queue come in queue order; "#3" keeps ID 3, a part of a title keeps its task."""
    make(data, now, *TITLES)
    open_editing(page, server, 2)

    page.click("#edit-depends")
    expect(page.locator("#edit-depends-menu .dependency-id")).to_have_text(["#1", "#3", "#4"])

    page.fill("#edit-depends-input", "#3")
    expect(page.locator("#edit-depends-menu .dependency-id")).to_have_text(["#3"])
    page.fill("#edit-depends-input", "リリ")
    expect(page.locator("#edit-depends-menu .dependency-title")).to_have_text(["リリース"])
    page.fill("#edit-depends-input", "該当なし")
    expect(rows(page)).to_have_text(["候補はありません"])


def test_closed_tasks_are_searched_only_when_typed_and_can_be_picked(
    page: Page, server: str, data: Path, now: datetime
) -> None:
    """A done task is found by its title or its ID under 閉じたタスク, and picking it saves it as a dependency."""
    make(data, now, "設計", "実装", "旧仕様の整理")
    close_task(data, 3, "done", None, now)
    open_editing(page, server, 2)

    page.click("#edit-depends")
    expect(page.locator("#edit-depends-menu .dependency-id")).to_have_text(["#1"])
    page.wait_for_timeout(500)  # a search would have been read by now
    expect(rows(page).filter(has_text="閉じたタスク")).to_have_count(0)

    page.fill("#edit-depends-input", "旧仕様")
    expect(rows(page)).to_have_text(["閉じたタスク", re.compile(r"^#3旧仕様の整理✓ done$")])
    page.fill("#edit-depends-input", "3")
    expect(rows(page)).to_have_text(["閉じたタスク", re.compile(r"^#3旧仕様の整理✓ done$")])

    box(page, 3).check()
    expect(chips(page)).to_have_text(["#3 旧仕様の整理"])
    expect(rows(page)).to_have_text(["キューに無い依存先", re.compile(r"^#3旧仕様の整理")])
    page.keyboard.press("Escape")
    page.click("#edit-save")

    expect(page.locator("#detail-depends-on")).to_have_text("#3 旧仕様の整理")
    assert read_task(data, 2).depends_on == (3,)


def test_a_new_text_drops_the_closed_tasks_found_before_even_when_its_search_fails(
    page: Page, server: str, data: Path, now: datetime
) -> None:
    """The closed tasks found for the text before are not left to pick, and a failed search shows its error."""
    make(data, now, "設計", "実装", "旧仕様の整理")
    close_task(data, 3, "done", None, now)
    open_editing(page, server, 2)
    page.click("#edit-depends")
    page.fill("#edit-depends-input", "旧仕様")
    expect(rows(page)).to_have_text(["閉じたタスク", re.compile(r"^#3旧仕様の整理")])

    page.route("**/api/closed?*", lambda route: route.fulfill(status=500, json={"error": "検索に失敗しました"}))
    page.fill("#edit-depends-input", "別の語")

    expect(rows(page)).to_have_text(["候補はありません"])
    expect(page.locator("#error")).to_have_text("検索に失敗しました")
    expect(rows(page)).to_have_text(["候補はありません"])


def test_the_chips_follow_the_picks_and_saving_sends_the_whole_list(
    page: Page, server: str, data: Path, now: datetime
) -> None:
    """Picks show at once, the save keeps the old order with new ones after, and an unchanged form cannot be saved."""
    make(data, now, *TITLES)
    add_task(data, NewTask(title="依存する", kind="implement", bucket="案件A", depends_on=(3,)), now)
    edits: list[dict] = []

    def record(request: Request) -> None:
        if request.method == "PATCH":
            edits.append(json.loads(request.post_data or "{}"))

    page.on("request", record)
    open_editing(page, server, 5)
    expect(chips(page)).to_have_text(["#3 レビュー"])

    page.click("#edit-depends")
    box(page, 1).check()
    box(page, 3).uncheck()
    box(page, 4).check()
    expect(chips(page)).to_have_text(["#1 設計", "#4 リリース"])
    page.press("#edit-depends-input", "Enter")
    page.keyboard.press("Escape")
    assert read_task(data, 5).depends_on == (3,)  # Enter does not submit the form
    page.click("#edit-save")

    expect(page.locator("#detail-depends-on")).to_have_text("#1 設計, #4 リリース")
    assert read_task(data, 5).depends_on == (1, 4)
    assert [set(edit) for edit in edits] == [{"version", "depends_on"}]

    page.click("#detail-edit")
    expect(page.locator("#edit-save")).to_be_disabled()
    expect(page.locator("#error")).to_be_hidden()


def test_a_dependency_without_a_file_is_listed_out_of_the_queue_and_can_be_removed(
    page: Page, server: str, data: Path, now: datetime
) -> None:
    """A dependency without a file has its own chip and checked row under キューに無い依存先, and can be removed."""
    make(data, now, "設計")
    set_dependencies(data, 1, (99,))
    open_editing(page, server, 1)
    expect(chips(page)).to_have_text(["#99（ファイルなし）"])

    page.click("#edit-depends")
    expect(rows(page)).to_have_text(["キューに無い依存先", "#99（ファイルなし）"])
    expect(box(page, 99)).to_be_checked()
    box(page, 99).click()  # its row goes away: it is neither picked nor in the queue
    expect(chips(page)).to_have_count(0)
    expect(rows(page)).to_have_text(["候補はありません"])
    page.keyboard.press("Escape")
    page.click("#edit-save")

    expect(page.locator("#detail-depends-on")).to_have_text("なし")
    assert read_task(data, 1).depends_on == ()


def test_a_cycle_shows_the_server_error_and_writes_nothing(page: Page, server: str, data: Path, now: datetime) -> None:
    """Picking a task that depends on this one is listed, and its save is refused with the server's message."""
    make(data, now, "設計", "実装")
    set_dependencies(data, 1, (2,))
    before = (data / "tasks" / "2.md").read_bytes()
    open_editing(page, server, 2)

    page.click("#edit-depends")
    box(page, 1).check()
    page.keyboard.press("Escape")
    page.click("#edit-save")

    expect(page.locator("#error")).to_contain_text("依存が循環します: ")
    expect(page.locator("#edit-form")).to_be_visible()
    expect(chips(page)).to_have_text(["#1 設計"])
    assert (data / "tasks" / "2.md").read_bytes() == before


def test_many_dependencies_are_in_one_line_under_the_picker_scrolled_sideways(
    page: Page, server: str, data: Path, now: datetime, style: Callable[[Locator, str], str]
) -> None:
    """Eight long dependencies stay in one line under 依存先を編集, scroll sideways, and widen neither field nor panel."""
    make(data, now, *(f"とても長いタイトルの依存先のタスク {i}" for i in range(8)), "依存する")
    set_dependencies(data, 9, tuple(range(1, 9)))
    open_editing(page, server, 9)
    expect(chips(page)).to_have_count(8)

    tops = {*chips(page).evaluate_all("(chips) => chips.map((chip) => chip.getBoundingClientRect().top)")}
    assert len(tops) == 1
    assert tops.pop() >= page.locator("#edit-depends").evaluate("(e) => e.getBoundingClientRect().bottom")
    assert page.locator("#edit-depends-chips").evaluate("(e) => e.scrollWidth > e.clientWidth")
    detail = page.locator("#detail")
    assert style(detail, "width") == "420px"
    assert detail.evaluate("(e) => e.scrollWidth <= e.clientWidth")


def test_the_chips_of_no_dependency_are_hidden(page: Page, server: str, data: Path, now: datetime) -> None:
    """Without a dependency, the place of the chips is not shown."""
    make(data, now, "ひとつ")
    open_editing(page, server, 1)

    expect(page.locator("#edit-depends")).to_be_visible()
    expect(page.locator("#edit-depends-chips")).to_be_hidden()


def test_a_dependency_pressed_while_the_queue_is_answered_is_removed(
    page: Page, server: str, data: Path, now: datetime, hold_reads: Callable, press_while_answered: Callable
) -> None:
    """The answer of the queue does not replace the row between its press and its release (Issue #204)."""
    make(data, now, "設計", "実装")
    set_dependencies(data, 2, (1,))
    open_editing(page, server, 2)
    expect(chips(page)).to_have_text(["#1 設計"])
    page.wait_for_load_state("networkidle")  # the page's own reads of the queue

    url = re.compile(r"/api/queue$")
    held = hold_reads(url, lambda: page.click("#edit-depends"))
    press_while_answered(page.locator("#edit-depends-menu .picker-item"), held, url)
    page.mouse.up()

    expect(chips(page)).to_have_count(0)
    expect(rows(page)).to_have_text([re.compile(r"^#1設計")])
    expect(box(page, 1)).not_to_be_checked()


@pytest.fixture
def answer_of_a_search_during_a_press(
    page: Page, server: str, data: Path, now: datetime, hold_reads: Callable, press_while_answered: Callable
) -> None:
    """Press the row of 1 (設計) in the popup of task 2, and let the search for 設計, which has the closed 3, be answered.

    The pointer is still down on the row when the test starts (Issue #204).
    """
    make(data, now, "設計", "実装", "旧設計")
    close_task(data, 3, "done", None, now)
    open_editing(page, server, 2)
    page.click("#edit-depends")
    expect(rows(page)).to_have_text([re.compile(r"^#1設計")])

    url = re.compile(r"/api/closed\?")
    held = hold_reads(url, lambda: page.fill("#edit-depends-input", "設計"))
    press_while_answered(page.locator("#edit-depends-menu .picker-item"), held, url)


@pytest.mark.usefixtures("answer_of_a_search_during_a_press")
def test_a_task_pressed_while_the_search_is_answered_is_picked(page: Page) -> None:
    """The answer of the search does not replace the row between its press and its release, and is shown after it."""
    page.mouse.up()

    expect(chips(page)).to_have_text(["#1 設計"])
    expect(rows(page)).to_have_text([re.compile(r"^#1設計"), "閉じたタスク", re.compile(r"^#3旧設計")])
    expect(box(page, 1)).to_be_checked()


@pytest.mark.usefixtures("answer_of_a_search_during_a_press")
def test_the_closed_tasks_answered_during_a_press_are_listed_once_it_ends(page: Page) -> None:
    """A press released off its row picks nothing, and the popup then lists the closed tasks answered meanwhile."""
    page.locator("#edit-depends-input").hover()
    page.mouse.up()

    expect(rows(page)).to_have_text([re.compile(r"^#1設計"), "閉じたタスク", re.compile(r"^#3旧設計")])
    expect(chips(page)).to_have_count(0)
