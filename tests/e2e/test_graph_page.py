"""E2E tests of the dependency graph: the view switch, the layout and arrows, the line of the tasks without any, clicks.

They also check the counts on the nodes, the cycles, and the lighting of a hovered node's chain.
"""

import re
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
    """Create one task per title at the end of the queue (IDs 1, 2, ... on a new data/), with a bucket."""
    for title in titles:
        add_task(data, NewTask(title=title, kind="implement", bucket="案件A", labels=labels), now)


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


def box_of(page: Page, task_id: int) -> dict[str, float]:
    """Return the x, y, width, and height of a node's box (not its bar) in the SVG."""
    return node(page, task_id).locator("rect:not(.graph-bar)").evaluate(
        "r => ({x: r.x.baseVal.value, y: r.y.baseVal.value, width: r.width.baseVal.value, height: r.height.baseVal.value})"
    )


def x_of(page: Page, task_id: int) -> float:
    """Return the x of a node's box in the SVG."""
    return box_of(page, task_id)["x"]


def y_of(page: Page, task_id: int) -> float:
    """Return the y of a node's box in the SVG."""
    return box_of(page, task_id)["y"]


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
    expect(page.locator("#graph .graph-isolated-task")).to_have_count(3)

    page.click("#view-list")

    expect(page.locator("#queue li")).to_have_count(2)
    assert unquote(page.evaluate("location.hash")) == "#?label=バグ"
    expect(page.locator("#filters")).to_be_visible()
    expect(page.locator("#count")).to_have_text("2 件 / 全 3 件")


def test_a_dependency_is_left_of_its_dependent_with_an_arrow_to_it(
    page: Page, server: str, data: Path, now: datetime
) -> None:
    """With C → B → A (C depends on B, B on A) and D alone, the columns go A, B, C, and D is in the line below."""
    make(data, now, "A", "B", "C", "D")
    set_dependencies(data, {2: (1,), 3: (2,)})
    open_graph(page, f"{server}#graph")

    expect(node(page, 3)).to_have_count(1)
    expect(node(page, 4)).to_have_count(0)
    expect(page.locator("#graph .graph-isolated")).to_have_text("依存関係の無いタスク（1 件）: #4 D")
    assert x_of(page, 1) < x_of(page, 2) < x_of(page, 3)
    edges = page.locator("#graph .graph-edge")
    pairs = edges.evaluate_all("paths => paths.map(p => [p.dataset.from, p.dataset.to])")
    assert sorted(pairs) == [["1", "2"], ["2", "3"]]
    assert edges.evaluate_all("paths => paths.map(p => p.tagName)") == ["path", "path"]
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
    for task_id in (1, 4, 9):
        expect(node(page, task_id).locator("rect.graph-bar")).to_have_count(1)


def test_a_long_title_is_cut_with_its_whole_in_the_tooltip(page: Page, server: str, data: Path, now: datetime) -> None:
    """A title too long for the node ends with "…", and the node's <title> has all of it."""
    title = "とても長いタイトル" * 10
    make(data, now, title, "依存先")
    set_dependencies(data, {1: (2,)})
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
    assert page.locator("#graph .graph-edge").evaluate_all("paths => paths.map(p => p.tagName)") == ["path", "path"]
    expect(page.locator("#error")).to_be_hidden()
    assert errors == []


def test_an_empty_queue_says_so(page: Page, server: str) -> None:
    """With no task, the graph says the queue is empty."""
    open_graph(page, f"{server}#graph")

    expect(page.locator("#graph .graph-empty")).to_have_text("キューは空です")
    expect(page.locator("#graph .graph-node")).to_have_count(0)
    expect(page.locator("#graph .graph-scroll")).to_be_hidden()
    expect(page.locator("#graph .graph-no-edges")).to_be_hidden()
    expect(page.locator("#graph .graph-isolated")).to_be_hidden()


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
    expect(node(page, 2)).to_have_count(0)

    page.locator("#graph .graph-isolated-task", has_text="二").click()
    expect(page.locator("#detail-title")).to_have_text("二 #2")
    page.click("#detail-edit")
    page.click("#edit-depends")
    page.locator("#edit-depends-menu .picker-item", has_text="一").locator("input").check()
    page.click("#edit-save")

    expect(edge(page, 1, 2)).to_have_count(1)
    assert read_task(data, 2).depends_on == (1,)


def test_the_tasks_without_dependencies_are_in_a_line_below_the_graph(
    page: Page, server: str, data: Path, now: datetime
) -> None:
    """Tasks without any arrow are not drawn but listed below the graph in their order, each opening its task."""
    make(data, now, "A", "B", "C", "D", "E")
    set_dependencies(data, {2: (1,)})
    open_graph(page, f"{server}#graph")

    expect(page.locator("#graph .graph-node")).to_have_count(2)
    expect(node(page, 1)).to_have_count(1)
    expect(node(page, 2)).to_have_count(1)
    expect(page.locator("#graph .graph-isolated")).to_have_text("依存関係の無いタスク（3 件）: #3 C、#4 D、#5 E")
    expect(page.locator("#graph .graph-no-edges")).to_be_hidden()

    page.locator("#graph .graph-isolated-task", has_text="#4 D").click()
    expect(page.locator("#detail-title")).to_have_text("D #4")


def test_a_queue_without_dependencies_shows_no_empty_graph(page: Page, server: str, data: Path, now: datetime) -> None:
    """With tasks but no arrow, the graph's box is hidden: it says there is none, above the line of the tasks."""
    make(data, now, "一", "二")
    open_graph(page, f"{server}#graph")

    expect(page.locator("#graph .graph-no-edges")).to_have_text("依存関係のあるタスクはありません")
    expect(page.locator("#graph .graph-isolated")).to_contain_text("（2 件）")
    expect(page.locator("#graph .graph-scroll")).to_be_hidden()
    expect(page.locator("#graph .graph-empty")).to_be_hidden()


def test_groups_not_connected_are_stacked_apart(page: Page, server: str, data: Path, now: datetime) -> None:
    """The group of the first task in the queue is above the other, at least 36px apart."""
    make(data, now, "A", "B", "C", "D")
    set_dependencies(data, {3: (1,), 4: (2,)})
    open_graph(page, f"{server}#graph")

    expect(page.locator("#graph .graph-node")).to_have_count(4)
    boxes = {task_id: box_of(page, task_id) for task_id in (1, 2, 3, 4)}
    first_bottom = max(boxes[i]["y"] + boxes[i]["height"] for i in (1, 3))
    second_top = min(boxes[i]["y"] for i in (2, 4))
    assert first_bottom + 36 <= second_top


def test_the_columns_are_ordered_to_cut_the_crossings(page: Page, server: str, data: Path, now: datetime) -> None:
    """With C on B and D on A and B (one group; A → D and B → C cross in queue order), A → D and B → C do not cross."""
    make(data, now, "A", "B", "C", "D")
    set_dependencies(data, {3: (2,), 4: (1, 2)})
    open_graph(page, f"{server}#graph")

    expect(page.locator("#graph .graph-node")).to_have_count(4)
    expect(page.locator("#graph .graph-edge")).to_have_count(3)
    y = {task_id: y_of(page, task_id) for task_id in (1, 2, 3, 4)}
    assert (y[1] < y[2]) == (y[4] < y[3])


# The points along the arrow A → D (every 2px, without its 2px at each end) that are inside a node's box (1px
# inside its border), as [x, y, node ID].
POINTS_IN_BOXES = """
() => {
  const path = document.querySelector('#graph path.graph-edge[data-from="1"][data-to="4"]');
  const boxes = [...document.querySelectorAll("#graph .graph-node")].map((g) => {
    const r = g.querySelector("rect:not(.graph-bar)");
    return {id: g.dataset.id, x: r.x.baseVal.value, y: r.y.baseVal.value,
            width: r.width.baseVal.value, height: r.height.baseVal.value};
  });
  const length = path.getTotalLength();
  const inside = [];
  for (let at = 2; at <= length - 2; at += 2) {
    const p = path.getPointAtLength(at);
    for (const b of boxes) {
      if (p.x > b.x + 1 && p.x < b.x + b.width - 1 && p.y > b.y + 1 && p.y < b.y + b.height - 1) {
        inside.push([p.x, p.y, b.id]);
      }
    }
  }
  return inside;
}
"""


def test_an_arrow_across_columns_passes_between_the_nodes(page: Page, server: str, data: Path, now: datetime) -> None:
    """The arrow A → D, across the columns of B and C, goes through no node's box."""
    make(data, now, "A", "B", "C", "D", "E")
    set_dependencies(data, {2: (1,), 3: (2,), 4: (1, 3), 5: (2,)})
    open_graph(page, f"{server}#graph")

    expect(edge(page, 1, 4)).to_have_count(1)
    assert x_of(page, 1) < x_of(page, 2) < x_of(page, 3) < x_of(page, 4)
    assert page.evaluate(POINTS_IN_BOXES) == []


def test_a_task_that_depends_on_itself_is_a_cycle_of_one_node(
    page: Page, server: str, data: Path, now: datetime
) -> None:
    """A task written to depend on itself is drawn alone with its back edge, and the cycle is named."""
    errors: list[str] = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    make(data, now, "自分待ち")
    set_dependencies(data, {1: (1,)})
    open_graph(page, f"{server}#graph")

    expect(node(page, 1)).to_have_count(1)
    expect(page.locator("#graph .graph-back")).to_have_count(1)
    expect(page.locator("#graph .graph-cycle")).to_have_text(["循環があります: 1 → 1"])
    expect(page.locator("#error")).to_be_hidden()
    assert errors == []


def test_hovering_a_node_lights_its_chain(page: Page, server: str, data: Path, now: datetime) -> None:
    """Over B (of A → B → C), A, B, C and their arrows are lit, not the group D → E; moving off ends it."""
    make(data, now, "A", "B", "C", "D", "E")
    set_dependencies(data, {2: (1,), 3: (2,), 5: (4,)})
    open_graph(page, f"{server}#graph")
    svg = page.locator("#graph .graph-svg")

    node(page, 2).hover()

    expect(svg).to_have_class("graph-svg graph-focus")
    for task_id in (1, 2, 3):
        expect(node(page, task_id)).to_have_class(re.compile(r"\bgraph-lit\b"))
    for task_id in (4, 5):
        expect(node(page, task_id)).not_to_have_class(re.compile(r"\bgraph-lit\b"))
    expect(edge(page, 1, 2)).to_have_class(re.compile(r"\bgraph-lit\b"))
    expect(edge(page, 2, 3)).to_have_class(re.compile(r"\bgraph-lit\b"))
    expect(edge(page, 4, 5)).not_to_have_class(re.compile(r"\bgraph-lit\b"))

    page.mouse.move(0, 0)

    expect(svg).to_have_class("graph-svg")
