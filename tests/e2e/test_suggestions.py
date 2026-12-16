"""E2E tests of the reorder suggestions on the page: the line of each row and card, the sidebar's section, and errors."""

from datetime import date, datetime, timedelta
from pathlib import Path

import pytest
from playwright.sync_api import Locator, Page, expect

from worqueue.store.ops import NewTask, TaskEdit, add_task, close_task, edit_task

pytestmark = pytest.mark.e2e

# How long before the server's ``now`` the tasks are written, so a member's task is stale.
EARLIER = timedelta(days=9)
# The label of the tasks the filtered count is read with.
LABEL = "絞る"


@pytest.fixture
def expected(data: Path, now: datetime) -> dict[int, str]:
    """Create a queue with each kind of suggestion (``top_n = 1``) and return the line of each suggested task by ID.

    Task 1 is done. From the top: task 2 (waits for 3; no suggestion), and tasks 3 to 10, of which 10 has none.
    Tasks 4, 9, and 10 have the label ``LABEL``.
    """
    earlier = now - EARLIER

    def make(task: NewTask) -> None:
        add_task(data, task, earlier)

    def due(days: int) -> date:
        return now.date() + timedelta(days=days)

    make(NewTask(title="終わった仕事", kind="implement"))
    make(NewTask(title="上のタスク", kind="implement"))
    make(NewTask(title="待たれている", kind="implement"))
    make(NewTask(title="期限まで 2 日", kind="implement", due=due(2), labels=(LABEL,)))
    make(NewTask(title="期限は今日", kind="implement", due=due(0)))
    make(NewTask(title="期限を過ぎた", kind="implement", due=due(-1)))
    make(NewTask(title="着手できる", kind="implement", bucket="案件A", depends_on=(1,)))
    make(NewTask(title="止まっている", kind="manage", assignee="佐藤"))
    make(NewTask(title="二つの指摘", kind="implement", due=due(3), depends_on=(1,), labels=(LABEL,)))
    make(NewTask(title="指摘なし", kind="implement", labels=(LABEL,)))
    edit_task(data, 2, TaskEdit(add_depends_on=(3,)), None, earlier)
    close_task(data, 1, "done", None, earlier)
    (data / "config.toml").write_text("[suggest]\ntop_n = 1\n", encoding="utf-8")
    since = (now - EARLIER).date().isoformat()
    return {
        3: "指摘: 上の 2 が待っている",
        4: f"指摘: 期限まで 2 日（{due(2)}）",
        5: f"指摘: 期限は今日（{due(0)}）",
        6: f"指摘: 期限を 1 日過ぎた（{due(-1)}）",
        7: "指摘: 着手できる（依存先がすべて閉じた）",
        8: f"指摘: 追記が 9 日ない（{since} から）",
        9: f"指摘: 期限まで 3 日（{due(3)}） · 着手できる（依存先がすべて閉じた）",
    }


def open_page(page: Page, url: str) -> None:
    """Open a URL of the page and wait until it has read what it shows."""
    page.goto(url)
    page.wait_for_load_state("networkidle")


def test_each_row_shows_its_suggestions_in_the_words_of_wq_suggest(
    page: Page, server: str, expected: dict[int, str]
) -> None:
    """A row with suggestions has a third line of them; a row without has none."""
    open_page(page, server)

    expect(page.locator("#queue li")).to_have_count(9)
    for task_id in range(2, 11):
        line = page.locator(f'#queue li[data-id="{task_id}"] .issue-suggest')
        if task_id in expected:
            expect(line).to_have_text(expected[task_id])
        else:
            expect(line).to_have_count(0)


def test_each_card_shows_the_same_suggestions(page: Page, server: str, expected: dict[int, str]) -> None:
    """The cards of the board have the lines of the rows; a card without suggestions has none."""
    open_page(page, f"{server}#kanban")

    expect(page.locator("#board .card")).to_have_count(10)
    for task_id in range(1, 11):
        line = page.locator(f'#board .card[data-id="{task_id}"] .card-suggest')
        if task_id in expected:
            expect(line).to_have_text(expected[task_id])
        else:
            expect(line).to_have_count(0)


def sidebar_count(page: Page) -> Locator:
    """Return the count in the summary of the sidebar's section of suggestions."""
    return page.locator("#sidebar-suggest > summary .sidebar-count")


def group(page: Page, kind: str) -> Locator:
    """Return the sidebar's group of suggestions of a kind of reason."""
    return page.locator(f'#sidebar-suggest .sidebar-group[data-kind="{kind}"]')


def test_the_sidebar_groups_the_suggested_tasks_by_reason(page: Page, server: str, expected: dict[int, str]) -> None:
    """Each reason has its group of tasks in queue order; a task with two reasons is in both, and empty groups are not shown."""
    open_page(page, server)

    expect(page.locator("#sidebar-suggest .sidebar-group > summary")).to_have_text(
        ["期限が近いのに下 4", "着手できるようになった 2", "振ったまま更新がない 1", "他が待っている 1"]
    )
    expect(group(page, "due_soon").locator(".sidebar-task")).to_have_text(
        ["#4 期限まで 2 日", "#5 期限は今日", "#6 期限を過ぎた", "#9 二つの指摘"]
    )
    expect(group(page, "unblocked").locator(".sidebar-task")).to_have_text(["#7 着手できる", "#9 二つの指摘"])
    expect(group(page, "stale").locator(".sidebar-task")).to_have_text(["#8 止まっている"])
    expect(group(page, "blocking").locator(".sidebar-task")).to_have_text(["#3 待たれている"])
    expect(group(page, "blocking").locator(".sidebar-task")).to_have_attribute("title", "上の 2 が待っている")


def test_the_sidebar_counts_the_tasks_with_suggestions_of_the_whole_queue(
    page: Page, server: str, expected: dict[int, str]
) -> None:
    """The section counts the tasks with suggestions (not the reasons) of the whole queue, even while filtered."""
    open_page(page, server)
    expect(sidebar_count(page)).to_have_text(str(len(expected)))

    open_page(page, f"{server}#?label={LABEL}")
    expect(page.locator("#queue li")).to_have_count(3)
    expect(sidebar_count(page)).to_have_text(str(len(expected)))


def test_the_sidebar_without_suggestions_says_so(page: Page, server: str, data: Path, now: datetime) -> None:
    """A queue without suggestions shows a count of 0 and no group."""
    add_task(data, NewTask(title="指摘なし", kind="implement"), now)

    open_page(page, server)

    expect(page.locator("#queue li")).to_have_count(1)
    expect(sidebar_count(page)).to_have_text("0")
    expect(page.locator("#sidebar-suggest .sidebar-empty")).to_have_text("指摘はありません")
    expect(page.locator("#sidebar-suggest .sidebar-group")).to_have_count(0)


@pytest.mark.usefixtures("expected")
def test_a_suggested_task_opens_and_scrolls_to_its_row(page: Page, server: str) -> None:
    """A task pressed in the sidebar opens in the detail panel, and its row below the screen comes into view."""
    page.set_viewport_size({"width": 1280, "height": 400})
    open_page(page, server)
    row = page.locator('#queue li[data-id="9"]')
    expect(row).not_to_be_in_viewport()

    group(page, "unblocked").locator('.sidebar-task[data-id="9"]').click()

    expect(page.locator("#detail-title")).to_have_text("二つの指摘 #9")
    expect(row).to_be_in_viewport()


@pytest.mark.usefixtures("expected")
def test_a_suggested_task_hidden_by_the_filter_opens_without_changing_it(page: Page, server: str) -> None:
    """A task the filter hides opens in the detail panel only; the filter stays."""
    open_page(page, f"{server}#?assignee=佐藤")
    expect(page.locator("#queue li")).to_have_count(1)

    group(page, "unblocked").locator('.sidebar-task[data-id="7"]').click()

    expect(page.locator("#detail-title")).to_have_text("着手できる #7")
    assert page.evaluate("decodeURIComponent(location.hash)") == "#?assignee=佐藤"
    expect(page.locator("#queue li")).to_have_count(1)


@pytest.mark.usefixtures("expected")
def test_a_suggested_task_pressed_on_the_settings_opens_on_the_list(page: Page, server: str) -> None:
    """The settings keep the detail panel closed: a task pressed there opens on the list, and stays open after the hashchange."""
    open_page(page, f"{server}#settings")

    group(page, "stale").locator('.sidebar-task[data-id="8"]').click()

    expect(page.locator("#list")).to_be_visible()
    expect(page.locator("#detail-title")).to_have_text("止まっている #8")
    page.wait_for_load_state("networkidle")
    expect(page.locator("#detail")).to_be_visible()


@pytest.mark.usefixtures("expected")
def test_a_suggested_task_opens_on_the_board(page: Page, server: str) -> None:
    """On the board, a task pressed in the sidebar opens in the detail panel."""
    open_page(page, f"{server}#kanban")

    group(page, "blocking").locator('.sidebar-task[data-id="3"]').click()

    expect(page.locator("#detail-title")).to_have_text("待たれている #3")


def test_suggestions_that_cannot_be_read_leave_the_queue_shown(
    page: Page, server: str, data: Path, expected: dict[int, str]
) -> None:
    """A bad ``config.toml`` shows its error; the rows are shown without suggestions and the sidebar says so."""
    (data / "config.toml").write_text("[suggest\n", encoding="utf-8")

    open_page(page, server)

    expect(page.locator("#error")).to_contain_text("config.toml")
    expect(page.locator("#queue li")).to_have_count(9)
    expect(page.locator(".issue-suggest")).to_have_count(0)
    expect(page.locator("#sidebar-suggest > summary")).to_have_text("指摘")
    expect(page.locator("#sidebar-suggest .sidebar-empty")).to_have_text("指摘を読み込めませんでした")


def test_a_write_reads_the_suggestions_again(page: Page, server: str, expected: dict[int, str]) -> None:
    """Saving an unblocked task as my doing one takes its suggestion away, and the sidebar's count goes down by one."""
    open_page(page, server)
    row = page.locator('#queue li[data-id="7"]')
    expect(row.locator(".issue-suggest")).to_have_text(expected[7])

    row.click()
    page.click("#detail-edit")
    page.select_option("#edit-status", "doing")
    page.click("#edit-save")

    expect(row.locator(".issue-suggest")).to_have_count(0)
    expect(sidebar_count(page)).to_have_text(str(len(expected) - 1))
