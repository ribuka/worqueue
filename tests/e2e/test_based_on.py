"""E2E tests of making a task from another: the ⋯ of a row and a card, the copy icon of the detail panel, the draft.

Drags are Playwright's synthetic mouse operations (``drag_to``); they do not go through the OS's drag and drop.
"""

from collections.abc import Callable
from datetime import date, datetime
from pathlib import Path

import pytest
from playwright.sync_api import Locator, Page, Route, expect

from worqueue.store.ops import NewTask, add_task, close_task
from worqueue.store.queue import read_queue
from worqueue.store.task import body_of, read_task, task_ids

pytestmark = pytest.mark.e2e

BASE = "このタスクをもとに作る"


@pytest.fixture
def source(data: Path, now: datetime) -> int:
    """Create task 1, with a body, labels, and a due date, and task 2 after it; return 1."""
    task = NewTask(
        title="月次の報告", kind="manage", assignee="佐藤", due=date(2026, 11, 30), labels=("定型", "報告"),
        body="1. 集計する\n2. 送る",
    )  # fmt: skip
    add_task(data, task, now)
    add_task(data, NewTask(title="ほかのタスク", kind="implement"), now)
    return 1


def row(page: Page, task_id: int) -> Locator:
    """Return the locator of a task's row in the list."""
    return page.locator(f'#queue li[data-id="{task_id}"]')


def card(page: Page, status: str, task_id: int) -> Locator:
    """Return the locator of a task's card in the column of a status."""
    return page.locator(f'#board .column[data-status="{status}"] .card[data-id="{task_id}"]')


def base_on(menu: Locator) -> None:
    """Open a ⋯ menu and pick このタスクをもとに作る."""
    menu.locator('summary[aria-label="メニュー"]').click()
    menu.get_by_role("button", name=BASE).click()


def test_the_draft_from_a_row_is_created_at_the_bottom_and_opened_to_read(
    page: Page, server: str, data: Path, source: int, expect_body: Callable[[str], None]
) -> None:
    """⋯ opens only its menu; the draft has the source's values and 作成 adds the task at the bottom, opened to read."""
    page.goto(server)
    row(page, source).locator('summary[aria-label="メニュー"]').click()

    expect(row(page, source).get_by_role("button", name=BASE)).to_be_visible()
    expect(page.locator("#detail")).to_be_hidden()

    row(page, source).get_by_role("button", name=BASE).click()

    expect(page.locator("#detail-title")).to_have_text(f"新しいタスク（{source} をもとに）")
    expect(page.locator("#edit-title")).to_have_value("月次の報告")
    expect_body("1. 集計する\n2. 送る")
    expect(page.locator("#edit-labels-chips .label")).to_have_text(["定型", "報告"])
    expect(page.locator("#edit-kind")).to_have_value("manage")
    expect(page.locator("#edit-assignee")).to_have_value("佐藤")
    expect(page.locator("#edit-due")).to_have_value("2026-11-30")
    expect(page.locator("#edit-status")).to_have_value("todo")
    expect(page.locator("#edit-save")).to_have_text("作成")
    for hidden in ("#detail-edit", "#detail-base", "#edit-reason-field", "#detail-view", "#history", "#log-form"):
        expect(page.locator(hidden)).to_be_hidden()

    page.locator("#edit-title").fill("月次の報告（12 月）")
    page.locator("#edit-save").click()

    expect(page.locator("#detail-title")).to_have_text("月次の報告（12 月） #3")
    expect(page.locator("#detail-view")).to_be_visible()
    expect(page.locator("#history li")).to_contain_text(f"作成（{source} をもとに）")
    expect(page.locator("#queue li").last).to_have_attribute("data-id", "3")
    created = read_task(data, 3)
    assert (created.title, created.labels, body_of(created.markdown)) == (
        "月次の報告（12 月）",
        ("定型", "報告"),
        "1. 集計する\n2. 送る",
    )
    assert read_queue(data) == [1, 2, 3]


def test_cancel_discards_the_draft_and_creates_nothing(page: Page, server: str, data: Path, source: int) -> None:
    """キャンセル asks, as a draft is always unsaved; 破棄する closes the panel, and no file is added."""
    page.goto(server)
    base_on(row(page, source))
    expect(page.locator("#edit-save")).to_have_text("作成")

    page.locator("#edit-cancel").click()
    expect(page.locator("#confirm-message")).to_have_text("新しいタスク")
    expect(page.locator("#confirm-proceed")).to_have_text("破棄する")
    page.locator("#confirm-proceed").click()

    expect(page.locator("#detail")).to_be_hidden()
    assert task_ids(data) == [1, 2]


def test_a_drag_from_the_menu_moves_nothing(page: Page, server: str, data: Path, source: int) -> None:
    """A drag that starts on ⋯ does not move the row."""
    page.goto(server)

    row(page, 2).locator('summary[aria-label="メニュー"]').drag_to(row(page, source), target_position={"x": 20, "y": 2})

    expect(page.locator("#queue li").first).to_have_attribute("data-id", "1")
    assert read_queue(data) == [1, 2]


def test_a_click_on_a_menu_closes_the_menu_open_in_another_row(page: Page, server: str, source: int) -> None:
    """Opening ⋯ of a row closes the ⋯ menu of another row, though its click does not reach the rows."""
    page.goto(server)
    row(page, source).locator('summary[aria-label="メニュー"]').click()

    row(page, 2).locator('summary[aria-label="メニュー"]').click()

    expect(row(page, source).get_by_role("button", name=BASE)).to_be_hidden()
    expect(row(page, 2).get_by_role("button", name=BASE)).to_be_visible()


def test_the_draft_opens_from_a_card_and_from_the_detail_panel(page: Page, server: str, source: int) -> None:
    """A card's ⋯ and the copy icon in the detail panel's heading open the draft too."""
    page.goto(f"{server}#kanban")
    base_on(card(page, "todo", source))

    expect(page.locator("#detail-title")).to_have_text(f"新しいタスク（{source} をもとに）")

    card(page, "todo", 2).locator(".card-title").click()
    page.locator("#confirm-proceed").click()  # the draft is discarded
    expect(page.locator("#detail-title")).to_have_text("ほかのタスク #2")
    page.locator("#detail-base").click()

    expect(page.locator("#detail-title")).to_have_text("新しいタスク（2 をもとに）")
    expect(page.locator("#edit-title")).to_have_value("ほかのタスク")


def test_a_closed_task_is_a_source_from_its_row_and_its_card(
    page: Page, server: str, data: Path, now: datetime, source: int
) -> None:
    """A closed task's row and card in the closed column have ⋯, and its draft starts as todo."""
    close_task(data, source, "done", None, now)
    page.goto(f"{server}#?status=closed")
    base_on(row(page, source))

    expect(page.locator("#detail-title")).to_have_text(f"新しいタスク（{source} をもとに）")
    expect(page.locator("#edit-status")).to_have_value("todo")

    page.goto(f"{server}#kanban")
    # Changing the view asks before discarding the draft of the row.
    page.click("#confirm-proceed")
    base_on(card(page, "closed", source))

    expect(page.locator("#detail-title")).to_have_text(f"新しいタスク（{source} をもとに）")


def test_a_refused_draft_keeps_what_was_typed(
    page: Page, server: str, source: int, expect_body: Callable[[str], None], fill_body: Callable[[str], None]
) -> None:
    """A draft the server refuses (400) stays open with what was typed, and shows the error."""
    page.goto(server)
    base_on(row(page, source))
    page.locator("#edit-assignee").fill("  ")
    fill_body("書きかけ")

    page.locator("#edit-save").click()

    expect(page.locator("#error")).to_have_text("担当が空です")
    expect(page.locator("#edit-save")).to_have_text("作成")
    expect_body("書きかけ")


def hold_creations(page: Page) -> list[Route]:
    """Hold the page's ``POST /api/tasks`` until the test continues them; return the held requests."""
    held: list[Route] = []
    page.route("**/api/tasks", lambda route: held.append(route))
    return held


def create_held(page: Page, server: str, source: int) -> list[Route]:
    """Open the draft from the source's row and press 作成, its creation held; return the held request."""
    page.goto(server)
    held = hold_creations(page)
    base_on(row(page, source))
    page.locator("#edit-save").click()
    for _ in range(100):
        if held:
            return held
        page.wait_for_timeout(50)
    raise AssertionError("no creation was held")


def test_a_late_creation_does_not_replace_a_draft_opened_after_it(
    page: Page, server: str, source: int, expect_body: Callable[[str], None], fill_body: Callable[[str], None]
) -> None:
    """Opening another draft while the first is being created keeps the second and what was typed in it."""
    held = create_held(page, server, source)

    base_on(row(page, 2))
    page.locator("#confirm-proceed").click()  # the draft being created is still unsaved
    expect(page.locator("#detail-title")).to_have_text("新しいタスク（2 をもとに）")
    fill_body("入力中")
    held[0].continue_()
    page.wait_for_load_state("networkidle")

    expect(page.locator("#detail-title")).to_have_text("新しいタスク（2 をもとに）")
    expect_body("入力中")
    expect(row(page, 3)).to_be_visible()


def test_a_late_creation_does_not_reopen_a_closed_panel(page: Page, server: str, source: int) -> None:
    """Closing the panel while the draft is being created keeps it closed."""
    held = create_held(page, server, source)

    page.locator("#detail-close").click()
    page.locator("#confirm-proceed").click()
    held[0].continue_()
    page.wait_for_load_state("networkidle")

    expect(page.locator("#detail")).to_be_hidden()
    expect(row(page, 3)).to_be_visible()
