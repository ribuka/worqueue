"""E2E tests of the filter bar: the list and the board filtered, the count, the hash, and drags while filtered.

Drags are Playwright's synthetic mouse operations (``drag_to``); they do not go through the OS's drag and drop.
"""

import re
from datetime import datetime
from pathlib import Path
from urllib.parse import unquote

import pytest
from playwright.sync_api import Locator, Page, Position, Route, expect

from worqueue.store.ops import NewTask, add_task, close_task
from worqueue.store.queue import read_queue

pytestmark = pytest.mark.e2e


def make(
    data: Path,
    now: datetime,
    title: str,
    *,
    kind: str = "implement",
    assignee: str = "me",
    status: str = "todo",
    labels: tuple[str, ...] = (),
) -> None:
    """Create a task at the end of the queue."""
    add_task(
        data,
        NewTask(title=title, kind=kind, assignee=assignee, status=status, labels=labels),
        now,
    )


def expect_ids(items: Locator, ids: list[int]) -> None:
    """Wait until the elements are those of ``ids`` (``data-id``), from the top."""
    expect(items).to_have_count(len(ids))
    for index, task_id in enumerate(ids):
        expect(items.nth(index)).to_have_attribute("data-id", str(task_id))


def expect_rows(page: Page, ids: list[int]) -> None:
    """Wait until the list's rows are those of ``ids``, from the top."""
    expect_ids(page.locator("#queue li"), ids)


def expect_cards(page: Page, status: str, ids: list[int]) -> None:
    """Wait until the cards of a column of the board are those of ``ids``, from the top."""
    expect_ids(page.locator(f'#board .column[data-status="{status}"] .card'), ids)


def hash_of(page: Page) -> str:
    """Return the URL's hash, decoded."""
    return unquote(page.evaluate("location.hash"))


def open_page(page: Page, url: str) -> None:
    """Open a URL of the page and wait until it has read what it shows."""
    page.goto(url)
    page.wait_for_load_state("networkidle")


def choose(page: Page, menu: str, text: str) -> None:
    """Open one of the filter bar's menus and click the item of ``text``."""
    page.click(f"#{menu} > summary")
    page.locator(f"#{menu} .menu-item", has_text=text).click()


def check_label(page: Page, name: str) -> None:
    """Check a label in the filter bar's label menu (opening it), then close the menu with Esc."""
    if page.locator("#filter-label[open]").count() == 0:
        page.click("#filter-label > summary")
    page.locator("#filter-label .picker-item", has_text=name).locator("input").check()
    page.keyboard.press("Escape")


def lower_half(target: Locator) -> Position:
    """Return a position in the lower half of an element."""
    box = target.bounding_box()
    assert box is not None
    return {"x": 10, "y": box["height"] - 3}


@pytest.fixture
def four(data: Path, now: datetime) -> None:
    """Create four tasks to filter: two with バグ, two with 画面, two assignees, two kinds, a doing one."""
    make(data, now, "ログインのバグ", kind="manage", labels=("バグ", "画面"))
    make(data, now, "検索が遅い", assignee="佐藤", labels=("バグ",))
    make(data, now, "設計を書く", status="doing", labels=("画面",))
    make(data, now, "Bug report の整理")


@pytest.mark.usefixtures("four")
def test_labels_filter_the_list_with_all_of_them_and_stay_in_the_hash(page: Page, server: str) -> None:
    """A label checked and a chip clicked narrow the list to tasks with both; the count, ratio, and reload follow."""
    open_page(page, server)
    expect(page.locator("#count")).to_have_text("4 件")
    expect(page.locator("#filter-clear")).to_be_visible()
    expect(page.locator("#filter-clear")).to_be_disabled()

    check_label(page, "バグ")
    expect(page.locator("#filter-label > summary")).to_have_text("ラベル (1)")
    expect_rows(page, [1, 2])
    expect(page.locator("#count")).to_have_text("2 件 / 全 4 件")
    expect(page.locator("#ratio")).to_have_text("管理 1（50%） / 実装 1（50%）")
    assert hash_of(page) == "#?label=バグ"

    page.locator('#queue li[data-id="1"] .label', has_text="画面").click()
    expect_rows(page, [1])
    expect(page.locator("#detail")).to_be_hidden()
    assert hash_of(page) == "#?label=バグ&label=画面"

    page.reload()
    page.wait_for_load_state("networkidle")
    expect_rows(page, [1])
    expect(page.locator("#filter-label > summary")).to_have_text("ラベル (2)")
    expect(page.locator("#count")).to_have_text("1 件 / 全 4 件")

    page.click("#filter-clear")
    expect_rows(page, [1, 2, 3, 4])
    expect(page.locator("#count")).to_have_text("4 件")
    expect(page.locator("#filter-clear")).to_be_visible()
    expect(page.locator("#filter-clear")).to_be_disabled()
    assert hash_of(page) in ("", "#")


def style_of(target: Locator, prop: str) -> str:
    """Return a computed style property of an element."""
    return target.evaluate("(el, prop) => getComputedStyle(el)[prop]", prop)


@pytest.mark.usefixtures("four")
def test_the_clear_button_is_an_icon_at_the_right_end_and_is_disabled_without_conditions(
    page: Page, server: str
) -> None:
    """The clear button is always shown as a named icon at the bar's right end, faded and inert until a condition."""
    open_page(page, server)
    clear = page.locator("#filter-clear")
    expect(clear).to_have_attribute("aria-label", "条件をクリア")
    expect(clear).to_have_attribute("title", "条件をクリア")
    expect(clear).to_have_class(re.compile(r"\bicon-button\b"))
    assert clear.inner_text().strip() == ""
    expect(clear.locator("svg")).to_have_count(1)
    expect(page.get_by_role("button", name="条件をクリア")).to_have_count(1)
    assert page.evaluate("document.querySelector('#filters').lastElementChild.id") == "filter-clear"
    bar = page.locator("#filters").bounding_box()
    box = clear.bounding_box()
    assert bar is not None and box is not None
    assert abs((bar["x"] + bar["width"]) - (box["x"] + box["width"])) <= 1

    expect(clear).to_be_visible()
    expect(clear).to_be_disabled()
    assert style_of(clear, "opacity") == "0.35"
    assert style_of(clear, "cursor") == "default"
    page.click("#filter-clear", force=True)
    assert hash_of(page) in ("", "#")
    expect_rows(page, [1, 2, 3, 4])

    check_label(page, "バグ")
    expect_rows(page, [1, 2])
    expect(clear).to_be_enabled()
    assert style_of(clear, "opacity") == "1"
    assert style_of(clear, "cursor") == "pointer"
    clear.click()
    expect_rows(page, [1, 2, 3, 4])
    assert hash_of(page) in ("", "#")
    expect(clear).to_be_disabled()
    expect(page.locator("#filter-label > summary")).to_have_text("ラベル")

    open_page(page, f"{server}#?status=closed")
    expect(page.locator("#filter-status > summary")).to_have_text("状態: closed")
    expect(clear).to_be_enabled()


def test_the_status_menu_groups_open_and_closed_with_their_counts(
    page: Page, server: str, data: Path, now: datetime
) -> None:
    """The open and closed headings and their statuses are counted, and a heading picks all of its state."""
    for title, status in [("一", "todo"), ("二", "todo"), ("三", "doing"), ("四", "todo"), ("五", "todo"), ("六", "todo")]:
        make(data, now, title, status=status, labels=("バグ",) if title in ("一", "四") else ())
    close_task(data, 4, "done", None, now)
    close_task(data, 5, "done", None, now)
    close_task(data, 6, "canceled", None, now)
    open_page(page, server)
    expect(page.locator("#filter-status > summary")).to_have_text("状態: open")

    page.click("#filter-status > summary")
    rows = page.locator("#filter-status .menu-item")
    texts = ["● open", "todo", "doing", "waiting", "○ closed", "✓ done", "⊘ canceled"]
    expect(rows).to_have_text([f"{text}{count}" for text, count in zip(texts, [3, 2, 1, 0, 3, 2, 1], strict=True)])
    expect(rows.locator(".menu-count")).to_have_text(["3", "2", "1", "0", "3", "2", "1"])
    expect(page.locator("#filter-status .menu-group")).to_have_text([re.compile("^● open"), re.compile("^○ closed")])
    expect(page.locator("#filter-status .menu-sub")).to_have_count(5)
    expect(rows.first).to_have_attribute("aria-pressed", "true")

    page.locator("#filter-status .menu-group", has_text="closed").click()
    expect(page.locator("#filter-status > summary")).to_have_text("状態: closed")
    assert hash_of(page) == "#?status=closed"
    expect(page.locator("#filter-clear")).to_be_enabled()

    choose(page, "filter-status", "open")
    expect(page.locator("#filter-status > summary")).to_have_text("状態: open")
    assert hash_of(page) in ("", "#")
    expect(page.locator("#filter-clear")).to_be_visible()
    expect(page.locator("#filter-clear")).to_be_disabled()

    check_label(page, "バグ")
    page.click("#filter-status > summary")
    expect(rows.locator(".menu-count")).to_have_text(["1", "1", "0", "0", "1", "1", "0"])


@pytest.mark.usefixtures("four")
def test_the_assignee_kind_status_and_search_filter_the_list(page: Page, server: str) -> None:
    """Each menu narrows the list and names its choice; the search is trimmed and ignores case."""
    open_page(page, server)

    choose(page, "filter-assignee", "佐藤")
    expect(page.locator("#filter-assignee > summary")).to_have_text("担当: 佐藤")
    expect_rows(page, [2])
    choose(page, "filter-assignee", "すべて")
    expect(page.locator("#filter-assignee > summary")).to_have_text("担当")

    choose(page, "filter-kind", "管理")
    expect_rows(page, [1])
    choose(page, "filter-kind", "すべて")
    expect_rows(page, [1, 2, 3, 4])

    choose(page, "filter-status", "doing")
    expect(page.locator("#filter-status > summary")).to_have_text("状態: doing")
    expect_rows(page, [3])
    page.click("#filter-clear")
    expect_rows(page, [1, 2, 3, 4])

    page.fill("#filter-search", "  BUG ")
    page.press("#filter-search", "Enter")
    expect_rows(page, [4])
    assert hash_of(page) == "#?q=BUG"

    page.fill("#filter-search", "存在しない")
    page.press("#filter-search", "Enter")
    expect(page.locator("#queue-empty")).to_have_text("条件に合うタスクはありません")
    expect(page.locator("#queue-empty")).to_be_visible()


def test_a_hash_with_unknown_or_blank_values_is_ignored(page: Page, server: str, data: Path, now: datetime) -> None:
    """Unknown keys, a kind or status not among its values (``open`` too), a page with the open tasks, and blank values.

    They filter nothing and show no error.
    """
    make(data, now, "一つ目")
    open_page(page, f"{server}#?label=%20&assignee=&q=%20&kind=x&status=open&page=2&foo=1")

    expect_rows(page, [1])
    expect(page.locator("#count")).to_have_text("1 件")
    page.click("#view-board")
    page.wait_for_load_state("networkidle")
    expect_cards(page, "todo", [1])
    expect(page.locator("#error")).to_be_hidden()


@pytest.fixture
def between(data: Path, now: datetime) -> None:
    """Create the queue 1 2 3 4, where 1 and 3 have バグ and 2 and 4 do not."""
    for number in range(1, 5):
        make(data, now, f"タスク {number}", labels=("バグ",) if number % 2 else ())


@pytest.mark.usefixtures("between")
def test_a_row_dropped_below_the_last_row_shown_goes_just_after_it(page: Page, server: str, data: Path) -> None:
    """While filtered, below the last row shown, the row goes after it, before the next task of the queue."""
    open_page(page, f"{server}#?label=バグ")
    target = page.locator('#queue li[data-id="3"]')

    page.locator('#queue li[data-id="1"]').drag_to(target, target_position=lower_half(target))

    expect(page.locator("#queue li").first).to_have_attribute("data-id", "3")
    assert read_queue(data) == [2, 3, 1, 4]


@pytest.mark.usefixtures("between")
def test_a_row_dropped_on_the_upper_half_of_a_row_shown_goes_before_it(page: Page, server: str, data: Path) -> None:
    """While filtered, on the upper half of a row shown, the row goes just before it."""
    open_page(page, f"{server}#?label=バグ")

    page.locator('#queue li[data-id="3"]').drag_to(
        page.locator('#queue li[data-id="1"]'), target_position={"x": 10, "y": 3}
    )

    expect(page.locator("#queue li").first).to_have_attribute("data-id", "3")
    assert read_queue(data) == [3, 1, 2, 4]


@pytest.mark.usefixtures("between")
def test_a_card_dropped_below_the_last_card_shown_goes_just_after_it(page: Page, server: str, data: Path) -> None:
    """While filtered, below a column's last card shown, the card goes after it, before the next task of the queue."""
    open_page(page, f"{server}#kanban?label=バグ")
    expect_cards(page, "todo", [1, 3])
    target = page.locator('#board .card[data-id="3"]')

    page.locator('#board .card[data-id="1"]').drag_to(target, target_position=lower_half(target))

    expect(page.locator('#board .column[data-status="todo"] .card').first).to_have_attribute("data-id", "3")
    assert read_queue(data) == [2, 3, 1, 4]


@pytest.mark.usefixtures("between")
def test_a_card_dropped_on_the_upper_half_of_a_card_shown_goes_before_it(page: Page, server: str, data: Path) -> None:
    """While filtered, on the upper half of a card shown, the card goes just before it."""
    open_page(page, f"{server}#kanban?label=バグ")

    page.locator('#board .card[data-id="3"]').drag_to(
        page.locator('#board .card[data-id="1"]'), target_position={"x": 10, "y": 3}
    )

    expect(page.locator('#board .column[data-status="todo"] .card').first).to_have_attribute("data-id", "3")
    assert read_queue(data) == [3, 1, 2, 4]


def test_the_board_filters_its_columns_and_reads_the_closed_tasks_filtered(
    page: Page, server: str, data: Path, now: datetime
) -> None:
    """The board shows only matching cards, closed ones read filtered (20 and the rest counted), or one status's column.

    A canceled task that matches is in the closed column with the done ones.
    """
    make(data, now, "合う todo", labels=("バグ",))
    make(data, now, "合わない todo")
    make(data, now, "合う doing", status="doing", labels=("バグ",))
    for number in range(22):
        make(data, now, f"完了 {number}", labels=("バグ",))
    make(data, now, "合わない完了")
    make(data, now, "中止", labels=("バグ",))
    for task_id in range(4, 27):
        close_task(data, task_id, "done", None, now)
    close_task(data, 27, "canceled", None, now)

    open_page(page, f"{server}#kanban?label=バグ")
    expect_cards(page, "todo", [1])
    expect_cards(page, "doing", [3])
    closed = page.locator('#board .column[data-status="closed"]')
    expect(closed.locator(".column-count")).to_have_text("23")
    expect(closed.locator(".more")).to_have_text("ほか 3 件")
    expect_cards(page, "closed", [27, *range(25, 6, -1)])

    open_page(page, f"{server}#kanban?status=doing")
    for status in ("todo", "waiting", "closed"):
        expect(page.locator(f'#board .column[data-status="{status}"]')).to_be_hidden()
    expect(page.locator('#board .column[data-status="doing"]')).to_be_visible()
    expect_cards(page, "doing", [3])


def test_a_read_for_an_earlier_filter_answered_late_is_not_drawn(
    page: Page, server: str, data: Path, now: datetime
) -> None:
    """When the filter changes while the closed tasks are read, a late answer for the earlier filter is dropped."""
    make(data, now, "A のタスク", labels=("A",))
    make(data, now, "B のタスク", labels=("B",))
    for task_id in (1, 2):
        close_task(data, task_id, "done", None, now)
    open_page(page, f"{server}#kanban")
    held: list[Route] = []
    page.route(re.compile(r"/api/closed\?label=A&page=1$"), lambda route: held.append(route))

    page.evaluate("location.hash = '#kanban?label=A'")
    for _ in range(100):
        if held:
            break
        page.wait_for_timeout(50)
    assert held, "the read for label A was not held"
    page.evaluate("location.hash = '#kanban?label=B'")
    expect_cards(page, "closed", [2])
    with page.expect_response(re.compile(r"/api/closed\?label=A&page=1$")):
        held[0].continue_()
    page.wait_for_timeout(300)  # lets the page handle the late answer

    expect_cards(page, "closed", [2])
    expect(page.locator('#board .column[data-status="closed"] .column-count')).to_have_text("1")
