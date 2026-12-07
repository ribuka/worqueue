"""E2E tests of the sidebar: its place, the buckets, the assignees, the labels, the ratio, its folding, and its footer.

The suggestions of the sidebar are tested with the other suggestions, in ``test_suggestions.py``.
"""

import importlib.metadata
import re
from datetime import datetime
from pathlib import Path

import pytest
from playwright.sync_api import Browser, Locator, Page, Route, expect

from worqueue.store.label_ops import LabelEdit, edit_label
from worqueue.store.ops import NewTask, add_task, close_task

pytestmark = pytest.mark.e2e

# The label of two open tasks and one closed task, and a label no task has.
BUG = "バグ"
EMPTY = "空"
# The version the footer shows, and the bytes of a megabyte it counts the memory in.
VERSION = importlib.metadata.version("worqueue")
MB = 1024 * 1024


@pytest.fixture
def team(data: Path, now: datetime) -> None:
    """Create a queue of me and two members (``top_n = 1``, so my task due today at the third place has a suggestion).

    From the top: 1 mine (todo, BUG), 2 mine (doing, manage), 3 mine (todo, due today), 4 佐藤's (manage, BUG),
    5 田中's (doing). Task 6 (BUG) is closed, and the label EMPTY has no task.
    """
    today = now.date()
    add_task(data, NewTask(title="一つ目", kind="implement", labels=(BUG,)), now)
    add_task(data, NewTask(title="二つ目", kind="manage", status="doing"), now)
    add_task(data, NewTask(title="三つ目", kind="implement", due=today), now)
    add_task(data, NewTask(title="振った", kind="manage", assignee="佐藤", labels=(BUG,)), now)
    add_task(data, NewTask(title="任せた", kind="implement", assignee="田中", status="doing"), now)
    add_task(data, NewTask(title="終わった", kind="implement", labels=(BUG,)), now)
    close_task(data, 6, "done", None, now)
    edit_label(data, EMPTY, LabelEdit(color="#aabbcc"))
    (data / "config.toml").write_text("[suggest]\ntop_n = 1\n", encoding="utf-8")


def open_page(page: Page, url: str) -> None:
    """Open a URL of the page and wait until it has read what it shows."""
    page.goto(url)
    page.wait_for_load_state("networkidle")


def hash_of(page: Page) -> str:
    """Return the page's hash, decoded."""
    return page.evaluate("decodeURIComponent(location.hash)")


@pytest.mark.usefixtures("team")
def test_the_sidebar_lists_its_sections_at_the_left_of_the_content(page: Page, server: str) -> None:
    """The five sections come in their order, and the sidebar pushes the list to its right."""
    open_page(page, server)

    titles = page.locator("#sidebar .sidebar-section > summary .sidebar-title")
    expect(titles).to_have_text(["指摘", "バケット", "ラベル", "担当", "比率"])
    sidebar = page.locator("#sidebar").bounding_box()
    queue = page.locator("#queue").bounding_box()
    assert sidebar is not None
    assert queue is not None
    assert sidebar["x"] + sidebar["width"] < queue["x"]


@pytest.mark.usefixtures("team")
def test_the_assignees_count_the_whole_queue_with_me_first(page: Page, server: str) -> None:
    """Each assignee shows its open, doing, and suggested tasks of the whole queue, even while the list is filtered."""
    open_page(page, f"{server}#?label={BUG}")

    rows = page.locator("#sidebar-assignee .sidebar-row")
    expect(rows.locator(".sidebar-name")).to_have_text(["自分", "佐藤", "田中"])
    expect(rows.locator(".sidebar-stats")).to_have_text(
        ["3 件 · doing 1 · 指摘 1", "1 件", "1 件 · doing 1"]
    )


@pytest.mark.usefixtures("team")
def test_an_assignee_toggles_its_condition_and_keeps_the_others(page: Page, server: str) -> None:
    """A press filters by the assignee, keeping the label; a second press takes the assignee away."""
    open_page(page, f"{server}#?label={BUG}")
    row = page.locator('#sidebar-assignee .sidebar-row[data-assignee="佐藤"]')

    row.click()
    expect(row).to_have_attribute("aria-pressed", "true")
    assert hash_of(page) == f"#?label={BUG}&assignee=佐藤"
    expect(page.locator("#queue li")).to_have_count(1)

    row.click()
    expect(row).to_have_attribute("aria-pressed", "false")
    assert hash_of(page) == f"#?label={BUG}"


@pytest.fixture
def buckets(data: Path, now: datetime) -> None:
    """Create a queue with buckets (``top_n = 1``, so task 3, due today at the third place, has a suggestion).

    From the top: 1 案件B (todo), 2 案件A (doing), 3 no bucket (due today), 4 案件A (佐藤's). Task 5 (案件C) is closed.
    """
    add_task(data, NewTask(title="一つ目", kind="implement", bucket="案件B"), now)
    add_task(data, NewTask(title="二つ目", kind="implement", bucket="案件A", status="doing"), now)
    add_task(data, NewTask(title="三つ目", kind="implement", due=now.date()), now)
    add_task(data, NewTask(title="振った", kind="manage", bucket="案件A", assignee="佐藤"), now)
    add_task(data, NewTask(title="終わった", kind="implement", bucket="案件C"), now)
    close_task(data, 5, "done", None, now)
    (data / "config.toml").write_text("[suggest]\ntop_n = 1\n", encoding="utf-8")


def bucket_row(page: Page, name: str) -> Locator:
    """Return the row of a bucket in the sidebar."""
    return page.locator(f'#sidebar-bucket .sidebar-row[data-bucket="{name}"]')


@pytest.mark.usefixtures("buckets")
def test_the_buckets_count_the_whole_queue_with_none_last(page: Page, server: str) -> None:
    """Each bucket of the open tasks shows its open, doing, and suggested tasks, even while the list is filtered.

    The names come in the order of sort(), then None for the tasks without one; a closed task's bucket is not listed.
    The counts are on a line below the name, without the ones that are 0.
    """
    open_page(page, f"{server}#?assignee=佐藤")

    rows = page.locator("#sidebar-bucket .sidebar-row")
    expect(rows.locator(".sidebar-name")).to_have_text(["案件A", "案件B", "None"])
    expect(rows.locator(".sidebar-stats")).to_have_text(
        ["2 件 · doing 1", "1 件", "1 件 · 指摘 1"]
    )
    name = rows.first.locator(".sidebar-name").bounding_box()
    stats = rows.first.locator(".sidebar-stats").bounding_box()
    assert name is not None
    assert stats is not None
    assert stats["y"] >= name["y"] + name["height"]
    assert stats["x"] == name["x"]
    for index in range(3):
        expect(rows.nth(index)).to_have_attribute("aria-pressed", "false")


@pytest.mark.usefixtures("buckets")
def test_a_bucket_toggles_its_condition_and_keeps_the_others(page: Page, server: str) -> None:
    """A press filters by the bucket (None by the tasks without one), keeping the assignee; a second press takes it away."""
    open_page(page, f"{server}#?assignee=me")

    bucket_row(page, "案件A").click()
    expect(bucket_row(page, "案件A")).to_have_attribute("aria-pressed", "true")
    assert hash_of(page) == "#?bucket=案件A&assignee=me"
    expect(page.locator("#queue li")).to_have_count(1)

    bucket_row(page, "None").click()
    expect(bucket_row(page, "None")).to_have_attribute("aria-pressed", "true")
    expect(bucket_row(page, "案件A")).to_have_attribute("aria-pressed", "false")
    assert hash_of(page) == "#?bucket=None&assignee=me"
    expect(page.locator("#queue li")).to_have_attribute("data-id", "3")

    bucket_row(page, "None").click()
    expect(bucket_row(page, "None")).to_have_attribute("aria-pressed", "false")
    assert hash_of(page) == "#?assignee=me"


@pytest.mark.usefixtures("buckets")
def test_a_bucket_on_the_board_filters_its_cards(page: Page, server: str) -> None:
    """The board filters by the bucket pressed, as the list does."""
    open_page(page, f"{server}#kanban")

    bucket_row(page, "案件B").click()

    assert hash_of(page) == "#kanban?bucket=案件B"
    expect(page.locator("#board .column:not([hidden]) .cards .card")).to_have_count(1)


@pytest.mark.usefixtures("buckets")
@pytest.mark.parametrize("view", ["graph", "settings"])
def test_a_bucket_on_the_graph_and_the_settings_goes_to_the_filtered_list(page: Page, server: str, view: str) -> None:
    """The graph and the settings do not filter: a bucket pressed there shows the list filtered by it."""
    open_page(page, f"{server}#{view}")

    bucket_row(page, "案件A").click()

    expect(page.locator("#list")).to_be_visible()
    assert hash_of(page) == "#?bucket=案件A"
    expect(page.locator("#queue li")).to_have_count(2)


def test_the_buckets_list_no_none_without_a_task_lacking_one_and_say_when_empty(
    page: Page, server: str, data: Path, now: datetime
) -> None:
    """An empty queue has タスクはありません; a queue whose tasks all have a bucket has no row None."""
    open_page(page, server)
    expect(page.locator("#sidebar-bucket .sidebar-body")).to_have_text("タスクはありません")

    add_task(data, NewTask(title="一つ目", kind="implement", bucket="案件A"), now)
    open_page(page, server)
    expect(page.locator("#sidebar-bucket .sidebar-row .sidebar-name")).to_have_text(["案件A"])


@pytest.mark.usefixtures("team")
def test_the_labels_count_the_open_tasks_and_toggle_their_condition(page: Page, server: str) -> None:
    """All the labels are listed, with the open tasks that have them; a press adds the label and a second one removes it."""
    open_page(page, server)

    rows = page.locator("#sidebar-label .sidebar-label")
    expect(rows.locator(".label")).to_have_text([BUG, EMPTY])
    expect(rows.locator(".sidebar-stats")).to_have_text(["2", "0"])

    pick = page.locator(f'#sidebar-label .sidebar-label[data-name="{BUG}"] .sidebar-label-filter')
    pick.click()
    expect(pick).to_have_attribute("aria-pressed", "true")
    assert hash_of(page) == f"#?label={BUG}"
    pick.click()
    expect(pick).to_have_attribute("aria-pressed", "false")
    assert hash_of(page) == ""


@pytest.mark.usefixtures("team")
def test_a_right_click_on_a_label_opens_its_editor(page: Page, server: str) -> None:
    """A right click opens the settings with the label's editor, without the browser's menu."""
    open_page(page, server)
    page.evaluate(
        """() => document.addEventListener("contextmenu", (event) => { window.menuPrevented = event.defaultPrevented; })"""
    )

    page.locator(f'#sidebar-label .sidebar-label[data-name="{BUG}"]').click(button="right")

    expect(page.locator("#settings")).to_be_visible()
    assert hash_of(page) == f"#settings?edit={BUG}"
    expect(page.locator(f'#label-table tr[data-name="{BUG}"] + tr.label-editor-row')).to_be_visible()
    assert page.evaluate("window.menuPrevented") is True


@pytest.mark.usefixtures("team")
def test_the_pencil_shows_on_hover_and_opens_the_editor(page: Page, server: str) -> None:
    """The pencil is not seen until the row is hovered, and opens the label's editor, also from the settings."""
    open_page(page, server)
    pencil = page.locator(f'#sidebar-label .sidebar-label[data-name="{EMPTY}"] .sidebar-label-edit')
    expect(pencil).to_have_css("opacity", "0")

    page.locator(f'#sidebar-label .sidebar-label[data-name="{EMPTY}"] .sidebar-label-filter').hover()
    expect(pencil).to_have_css("opacity", "1")
    pencil.click()
    assert hash_of(page) == f"#settings?edit={EMPTY}"

    page.locator(f'#sidebar-label .sidebar-label[data-name="{BUG}"] .sidebar-label-edit').click()
    assert hash_of(page) == f"#settings?edit={BUG}"
    expect(page.locator(f'#label-table tr[data-name="{BUG}"] + tr.label-editor-row')).to_be_visible()


@pytest.mark.usefixtures("team")
def test_an_assignee_on_the_graph_goes_to_the_filtered_list(page: Page, server: str) -> None:
    """The graph does not filter: an assignee pressed there shows the list filtered by it."""
    open_page(page, f"{server}#graph")

    page.locator('#sidebar-assignee .sidebar-row[data-assignee="田中"]').click()

    expect(page.locator("#list")).to_be_visible()
    assert hash_of(page) == "#?assignee=田中"
    expect(page.locator("#queue li")).to_have_count(1)


@pytest.mark.usefixtures("team")
def test_the_ratio_moved_from_the_top_bar_to_the_sidebar(page: Page, server: str) -> None:
    """The top bar keeps the filtered count only; the sidebar shows the ratio of the whole queue."""
    open_page(page, f"{server}#?assignee=me")

    expect(page.locator("#count")).to_have_text("3 件 / 全 5 件")
    expect(page.locator("#ratio")).to_have_count(0)
    expect(page.locator("#suggest-count")).to_have_count(0)
    expect(page.locator("#sidebar-ratio .sidebar-ratio-text")).to_have_text("管理 2（40%） / 実装 3（60%）")
    expect(page.locator("#sidebar-ratio .sidebar-ratio-bar > div")).to_have_count(2)


def test_an_empty_queue_has_no_ratio_bar(page: Page, server: str) -> None:
    """Without tasks, the sections say so and the ratio has no bar."""
    open_page(page, server)

    expect(page.locator("#sidebar-assignee .sidebar-empty")).to_have_text("タスクはありません")
    expect(page.locator("#sidebar-label .sidebar-empty")).to_have_text("ラベルはありません")
    expect(page.locator("#sidebar-ratio .sidebar-ratio-text")).to_have_text("管理 0 / 実装 0")
    expect(page.locator("#sidebar-ratio .sidebar-ratio-bar")).to_have_count(0)


@pytest.mark.usefixtures("team")
def test_the_folded_sidebar_keeps_the_count_of_suggestions_across_a_reload(page: Page, server: str) -> None:
    """Folded, the sidebar is a narrow strip with the count of suggestions, and stays folded after a reload."""
    open_page(page, server)
    toggle = page.locator("#sidebar-toggle")
    expect(toggle).to_have_attribute("aria-expanded", "true")
    expect(page.locator("#sidebar-badge")).to_be_hidden()

    toggle.click()

    expect(toggle).to_have_attribute("aria-expanded", "false")
    expect(toggle).to_have_attribute("aria-label", "サイドバーを開く")
    expect(page.locator("#sidebar .sidebar-sections")).to_be_hidden()
    expect(page.locator("#sidebar-badge")).to_have_text("1")
    box = page.locator("#sidebar").bounding_box()
    assert box is not None
    assert box["width"] == 40

    open_page(page, server)
    expect(page.locator("#sidebar-toggle")).to_have_attribute("aria-expanded", "false")
    page.locator("#sidebar-toggle").click()
    expect(page.locator("#sidebar .sidebar-sections")).to_be_visible()


def test_a_narrow_window_starts_folded(browser: Browser, server: str) -> None:
    """With nothing kept in localStorage, a window narrower than 1200px starts with the sidebar folded."""
    context = browser.new_context(viewport={"width": 1000, "height": 700})
    try:
        page = context.new_page()
        open_page(page, server)
        expect(page.locator("#sidebar-toggle")).to_have_attribute("aria-expanded", "false")
    finally:
        context.close()



def count_status_reads(page: Page) -> list[str]:
    """Record each request of ``GET /api/status`` the page sends, and return the list it grows."""
    reads: list[str] = []
    page.on("request", lambda request: reads.append(request.url) if request.url.endswith("/api/status") else None)
    return reads


def answer_status(page: Page, answers: list[int | None]) -> None:
    """Answer the reads of ``GET /api/status`` in turn: each item a memory in bytes, or None for a 500; the last repeats."""
    left = list(answers)

    def handle(route: Route) -> None:
        memory = left.pop(0) if len(left) > 1 else left[0]
        if memory is None:
            route.fulfill(status=500, json={"error": "失敗"})
        else:
            route.fulfill(json={"version": VERSION, "memory_bytes": memory, "memory_refresh_seconds": 1})

    page.route("**/api/status", handle)


def test_the_footer_shows_the_version_and_the_memory_and_folds_away(page: Page, server: str) -> None:
    """The bottom of the sidebar shows the version and the server's memory; folding the sidebar hides it."""
    open_page(page, server)

    footer = page.locator("#sidebar-footer")
    expect(footer).to_have_text(re.compile(rf"^v{re.escape(VERSION)} · メモリ \d+ MB$"))

    page.click("#sidebar-toggle")
    expect(footer).to_be_hidden()


@pytest.mark.parametrize("memory_refresh_seconds", [1])
def test_the_memory_is_read_again_at_each_interval(page: Page, server: str) -> None:
    """With an interval of 1 second, a new memory shows within a few seconds."""
    answer_status(page, [10 * MB, 20 * MB])

    page.goto(server)

    footer = page.locator("#sidebar-footer")
    expect(footer).to_have_text(f"v{VERSION} · メモリ 10 MB")
    expect(footer).to_have_text(f"v{VERSION} · メモリ 20 MB", timeout=3000)


@pytest.mark.parametrize("memory_refresh_seconds", [0])
def test_an_interval_of_zero_shows_no_memory_and_reads_once(page: Page, server: str) -> None:
    """With an interval of 0, only the version shows and the status is not read again."""
    reads = count_status_reads(page)

    open_page(page, server)
    expect(page.locator("#sidebar-footer")).to_have_text(f"v{VERSION}")
    page.wait_for_timeout(2000)

    assert len(reads) == 1


@pytest.mark.parametrize("memory_refresh_seconds", [1])
def test_a_failed_read_shows_no_memory_until_the_next_one(page: Page, server: str) -> None:
    """A failed read shows "メモリ —" without the error bar, and the next read shows the memory again."""
    answer_status(page, [10 * MB, None, 30 * MB])

    page.goto(server)

    footer = page.locator("#sidebar-footer")
    expect(footer).to_have_text(f"v{VERSION} · メモリ 10 MB")
    expect(footer).to_have_text(f"v{VERSION} · メモリ —", timeout=3000)
    expect(page.locator("#error")).to_be_hidden()
    expect(footer).to_have_text(f"v{VERSION} · メモリ 30 MB", timeout=3000)


@pytest.mark.parametrize("memory_refresh_seconds", [1])
def test_a_hidden_tab_reads_nothing_until_shown_again(page: Page, server: str) -> None:
    """While the tab is hidden no read is sent; shown again, it reads at once.

    The visibility is replaced in the page with its event: the browser's own hiding of a tab (and its throttling of
    timers) is not exercised.
    """
    open_page(page, server)
    expect(page.locator("#sidebar-footer")).to_have_text(re.compile("MB$"))
    page.evaluate(
        """() => {
            window.shownState = "hidden";
            Object.defineProperty(document, "visibilityState", { configurable: true, get: () => window.shownState });
            document.dispatchEvent(new Event("visibilitychange"));
        }"""
    )
    reads = count_status_reads(page)
    page.wait_for_timeout(2000)
    assert reads == []

    page.evaluate(
        """() => {
            window.shownState = "visible";
            document.dispatchEvent(new Event("visibilitychange"));
        }"""
    )
    page.wait_for_timeout(300)
    assert len(reads) == 1
