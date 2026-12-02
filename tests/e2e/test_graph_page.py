"""E2E tests of the dependency graph: the view switch, the columns and arrows, the counts, cycles, and clicks."""

from dataclasses import replace
from datetime import datetime
from pathlib import Path
from urllib.parse import unquote

import pytest
from playwright.sync_api import Locator, Page, expect

from worqueue.store.ops import NewTask, add_task, close_task
from worqueue.store.queue import write_queue
from worqueue.store.task import read_task, write_task

pytestmark = pytest.mark.e2e


def make(data: Path, now: datetime, *titles: str, labels: tuple[str, ...] = ()) -> None:
    """Create one task per title at the end of the queue (IDs 1, 2, ... on a new data/)."""
    for title in titles:
        add_task(data, NewTask(title=title, kind="implement", labels=labels), now)


def set_dependencies(data: Path, depends: dict[int, tuple[int, ...]]) -> None:
    """Set the dependencies of tasks in their files, as a hand edit does (without checking them)."""
    for task_id, depends_on in depends.items():
        write_task(data, replace(read_task(data, task_id), depends_on=depends_on))


def node(page: Page, task_id: int) -> Locator:
    """Return the locator of a node of the graph."""
    return page.locator(f'#graph .graph-node[data-id="{task_id}"]')


def edge(page: Page, source: int, target: int) -> Locator:
    """Return the locator of the arrow from ``source`` to ``target``."""
    return page.locator(f'#graph .graph-edge[data-from="{source}"][data-to="{target}"]')


def x_of(page: Page, task_id: int) -> float:
    """Return the x of a node's box in the SVG."""
    value = node(page, task_id).locator("rect").get_attribute("x")
    assert value is not None
    return float(value)


def open_graph(page: Page, url: str) -> None:
    """Open a URL of the graph and wait until it has read what it shows."""
    page.goto(url)
    expect(page.locator("#graph")).to_be_visible()
    page.wait_for_load_state("networkidle")


def test_the_graph_hides_the_filter_bar_and_keeps_the_filter_for_the_list(
    page: Page, server: str, data: Path, now: datetime
) -> None:
    """``#graph?label=…`` shows the graph without the filter bar, counts the whole queue, and the list gets the filter back."""
    make(data, now, "バグの一", "バグの二", labels=("バグ",))
    make(data, now, "その他")
    open_graph(page, f"{server}#graph?label=バグ")

    expect(page.locator("#view-graph")).to_have_attribute("aria-pressed", "true")
    expect(page.locator("#view-list")).to_have_attribute("aria-pressed", "false")
    expect(page.locator("#filters")).to_be_hidden()
    expect(page.locator("#list")).to_be_hidden()
    expect(page.locator("#count")).to_have_text("3 件")
    expect(page.locator("#graph .graph-node")).to_have_count(3)

    page.click("#view-list")

    expect(page.locator("#queue li")).to_have_count(2)
    assert unquote(page.evaluate("location.hash")) == "#?label=バグ"
    expect(page.locator("#filters")).to_be_visible()
    expect(page.locator("#count")).to_have_text("2 件 / 全 3 件")


def test_a_dependency_is_left_of_its_dependent_with_an_arrow_to_it(
    page: Page, server: str, data: Path, now: datetime
) -> None:
    """With C → B → A (C depends on B, B on A) and D alone, the columns go A, B, C, with D beside A."""
    make(data, now, "A", "B", "C", "D")
    set_dependencies(data, {2: (1,), 3: (2,)})
    open_graph(page, f"{server}#graph")

    expect(node(page, 4)).to_have_count(1)
    assert x_of(page, 1) < x_of(page, 2) < x_of(page, 3)
    assert x_of(page, 4) == x_of(page, 1)
    edges = page.locator("#graph .graph-edge")
    pairs = edges.evaluate_all("lines => lines.map(l => [l.dataset.from, l.dataset.to])")
    assert sorted(pairs) == [["1", "2"], ["2", "3"]]
    expect(page.locator("#graph .graph-back")).to_have_count(0)


def test_the_nodes_show_what_waits_and_the_dependencies_out_of_the_queue(
    page: Page, server: str, data: Path, now: datetime
) -> None:
    """A node shows how many tasks it waits for and how many wait for it; done and missing dependencies differ."""
    make(data, now, "待たれる", "一つ目", "二つ目", "終わった", "待つ")
    close_task(data, 4, "done", None, now)
    set_dependencies(data, {2: (1,), 3: (1,), 5: (4, 9)})
    open_graph(page, f"{server}#graph")

    expect(node(page, 1)).to_contain_text("#1 · ID 1 · todo · 待たれ 2")
    expect(node(page, 5)).to_contain_text("ID 5 · todo · 待ち 1")
    expect(node(page, 5)).not_to_contain_text("待たれ")
    expect(node(page, 4)).to_have_class("graph-node graph-outside status-done graph-open")
    expect(node(page, 4)).to_contain_text("ID 4 · done")
    expect(node(page, 4)).not_to_contain_text("#")
    expect(node(page, 9)).to_have_class("graph-node graph-missing")
    expect(node(page, 9).locator("text")).to_have_text("ID 9（ファイルなし）")
    expect(edge(page, 4, 5)).to_have_count(1)
    expect(edge(page, 9, 5)).to_have_count(1)


def test_a_long_title_is_cut_with_its_whole_in_the_tooltip(page: Page, server: str, data: Path, now: datetime) -> None:
    """A title too long for the node ends with "…", and the node's <title> has all of it."""
    title = "とても長いタイトル" * 10
    make(data, now, title)
    open_graph(page, f"{server}#graph")

    shown = node(page, 1).locator(".graph-title").text_content()
    assert shown is not None
    assert shown.endswith("…")
    assert title.startswith(shown[:-1])
    expect(node(page, 1).locator("title")).to_contain_text(title)


def test_a_cycle_is_drawn_and_named(page: Page, server: str, data: Path, now: datetime) -> None:
    """Two tasks that depend on each other are both drawn, with the back edge apart and the cycle named."""
    errors: list[str] = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    make(data, now, "一", "二")
    set_dependencies(data, {1: (2,), 2: (1,)})
    open_graph(page, f"{server}#graph")

    expect(page.locator("#graph .graph-node")).to_have_count(2)
    expect(page.locator("#graph .graph-back")).to_have_count(1)
    expect(page.locator("#graph .graph-back")).to_have_attribute("data-from", "2")
    expect(page.locator("#graph .graph-cycle")).to_have_text(["循環があります: 1 → 2 → 1"])
    expect(page.locator("#error")).to_be_hidden()
    assert errors == []


def test_an_empty_queue_says_so(page: Page, server: str) -> None:
    """With no task, the graph says the queue is empty."""
    open_graph(page, f"{server}#graph")

    expect(page.locator("#graph .graph-empty")).to_have_text("キューは空です")
    expect(page.locator("#graph .graph-node")).to_have_count(0)


def test_clicking_a_node_opens_its_task(page: Page, server: str, data: Path, now: datetime) -> None:
    """A node of the queue and one of a dependency out of it open the detail; one without a file does not."""
    make(data, now, "キューの外", "キューの中")
    set_dependencies(data, {2: (1, 9)})
    write_queue(data, [2])
    open_graph(page, f"{server}#graph")

    node(page, 9).click()
    expect(page.locator("#detail")).to_be_hidden()

    node(page, 2).click()
    expect(page.locator("#detail-title")).to_have_text("キューの中 #2")

    node(page, 1).click()
    expect(page.locator("#detail-title")).to_have_text("キューの外 #1")


def test_a_canceled_dependency_is_drawn_and_clicked_as_a_done_one(
    page: Page, server: str, data: Path, now: datetime
) -> None:
    """A canceled dependency is faint out of the queue, not counted in what waits, and its click opens it."""
    make(data, now, "やめた", "終わった", "待つ")
    close_task(data, 1, "canceled", None, now)
    close_task(data, 2, "done", None, now)
    set_dependencies(data, {3: (1, 2)})
    open_graph(page, f"{server}#graph")

    expect(node(page, 1)).to_have_class("graph-node graph-outside status-canceled graph-open")
    expect(node(page, 1)).to_contain_text("ID 1 · canceled")
    expect(node(page, 3)).to_contain_text("ID 3 · todo")
    expect(node(page, 3)).not_to_contain_text("待ち")
    expect(edge(page, 1, 3)).to_have_count(1)

    node(page, 1).click()
    expect(page.locator("#detail-title")).to_have_text("やめた #1")
    expect(page.locator("#detail-status")).to_have_text("⊘ canceled（中止）")


def test_a_dependency_saved_in_the_detail_is_drawn(page: Page, server: str, data: Path, now: datetime) -> None:
    """After a save on the graph adds a dependency, the graph is read again with the new arrow."""
    make(data, now, "一", "二")
    open_graph(page, f"{server}#graph")
    expect(node(page, 2)).to_have_count(1)

    node(page, 2).click()
    expect(page.locator("#detail-title")).to_have_text("二 #2")
    page.click("#detail-edit")
    page.click("#edit-depends")
    page.locator("#edit-depends-menu .picker-item", has_text="一").locator("input").check()
    page.click("#edit-save")

    expect(edge(page, 1, 2)).to_have_count(1)
    assert read_task(data, 2).depends_on == (1,)
