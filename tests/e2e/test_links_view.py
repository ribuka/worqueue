"""E2E tests of the links view: its sections, which tasks, labels, and buckets it shows, and what its links do."""

from dataclasses import replace
from datetime import datetime
from pathlib import Path
from urllib.parse import unquote

import pytest
from playwright.sync_api import Locator, Page, expect

from worqueue.store.bucket_ops import BucketEdit, edit_bucket
from worqueue.store.label_ops import LabelEdit, edit_label
from worqueue.store.ops import NewTask, add_task, close_task
from worqueue.store.task import Link, read_task, write_task

pytestmark = pytest.mark.e2e


def open_page(page: Page, url: str) -> None:
    """Open a URL of the page and wait until it has read what it shows."""
    page.goto(url)
    page.wait_for_load_state("networkidle")


def hash_of(page: Page) -> str:
    """Return the URL's hash, decoded."""
    return unquote(page.evaluate("location.hash"))


def expect_ids(items: Locator, ids: list[int]) -> None:
    """Wait until the tasks of a section are those of ``ids``, from the top."""
    expect(items).to_have_count(len(ids))
    for index, task_id in enumerate(ids):
        expect(items.nth(index)).to_have_attribute("data-id", str(task_id))


def press_and_wait(page: Page, button: Locator) -> None:
    """Press a link's open button and wait for the server's answer."""
    with page.expect_response(lambda response: "/links/" in response.url):
        button.click()


@pytest.fixture
def document(tmp_path: Path) -> Path:
    """Return a local file to link to."""
    path = tmp_path / "見積.xlsx"
    path.write_bytes(b"")
    return path


@pytest.fixture
def tasks(data: Path, now: datetime, document: Path) -> None:
    """Make open tasks 1-3 and closed ones 4-6, and the labels バグ, 設計, and 調査.

    1 (佐藤, バグ) has a web link and a local one, 2 (バグ) none, 3 (me) one; 4 (done) and 6 (canceled) have one and
    5 (done) none. バグ has a web link (only on 1 and 2, which has none of its own), 設計 a link on no task, and 調査
    (on 3) none.
    """
    links = (Link("https://example.com/spec", "設計書"), Link(str(document)))
    add_task(data, NewTask(title="見積を出す", kind="manage", assignee="佐藤", labels=("バグ",), links=links), now)
    add_task(data, NewTask(title="バグを直す", kind="implement", labels=("バグ",)), now)
    add_task(data, NewTask(title="調べる", kind="implement", labels=("調査",), links=(Link("https://example.com/a"),)), now)
    add_task(data, NewTask(title="出した", kind="implement", links=(Link("https://example.com/b", "出したもの"),)), now)
    add_task(data, NewTask(title="終えた", kind="implement"), now)
    add_task(data, NewTask(title="やめた", kind="implement", links=(Link("https://example.com/c"),)), now)
    close_task(data, 4, "done", None, now)
    close_task(data, 5, "done", None, now)
    close_task(data, 6, "canceled", None, now)
    edit_label(data, "バグ", LabelEdit(add_links=(Link("https://example.com/bugs", "バグの一覧"),)))
    edit_label(data, "設計", LabelEdit(add_links=(Link("C:\\work\\design"),)))


@pytest.mark.usefixtures("tasks")
def test_the_links_button_shows_the_view_and_keeps_it_on_reload(page: Page, server: str) -> None:
    """リンク moves to #links, pressed and shown in place of the list; a reload opens it again."""
    open_page(page, server)

    page.click("#view-links")

    for _ in range(2):
        assert hash_of(page).startswith("#links")
        expect(page.locator("#view-links")).to_have_attribute("aria-pressed", "true")
        expect(page.locator("#view-list")).to_have_attribute("aria-pressed", "false")
        expect(page.locator("#links")).to_be_visible()
        expect(page.locator("#list")).to_be_hidden()
        expect(page.locator("#links-open .links-task")).to_have_count(2)
        page.reload()
        page.wait_for_load_state("networkidle")


@pytest.mark.usefixtures("tasks")
def test_the_sections_fold_and_stay_folded_after_a_reload(page: Page, server: str) -> None:
    """Label related comes before Job related; a folded section stays folded after a reload, the others open."""
    open_page(page, f"{server}#links")
    assert page.evaluate(
        "document.querySelector('#links-labels').compareDocumentPosition(document.querySelector('#links-jobs'))"
        " & Node.DOCUMENT_POSITION_FOLLOWING"
    )
    expect(page.locator("#links-labels > summary")).to_have_text("Label related（1）")
    expect(page.locator("#links-open > summary")).to_have_text("Open（2）")
    expect(page.locator("#links-closed > summary")).to_have_text("Closed（2）")

    page.click("#links-open > summary")
    expect(page.locator("#links-open")).not_to_have_attribute("open", "")
    # The toggle event that keeps it comes after the attribute changes.
    page.wait_for_function("localStorage.getItem('worqueue.links.open') === 'collapsed'")
    page.reload()
    page.wait_for_load_state("networkidle")

    expect(page.locator("#links-open")).not_to_have_attribute("open", "")
    for section in ("#links-labels", "#links-jobs", "#links-closed"):
        expect(page.locator(section)).to_have_attribute("open", "")


@pytest.mark.usefixtures("tasks")
def test_open_has_the_matching_tasks_with_links_in_the_queue_order(page: Page, server: str, document: Path) -> None:
    """Open has the open tasks with links (1 and 3, not 2), each with its place, title, chips, and links."""
    open_page(page, f"{server}#links")

    tasks = page.locator("#links-open .links-task")
    expect_ids(tasks, [1, 3])
    first = tasks.nth(0)
    expect(first.locator(".links-place")).to_have_text("#1 · ID 1")
    expect(first.locator(".links-task-title")).to_have_text("見積を出す")
    expect(first.locator(".labels > *")).to_have_text(["バグ"])
    expect(first.locator(".links li")).to_have_count(2)
    expect(first.locator(".links a")).to_have_text("設計書")
    expect(first.locator(".link-name")).to_have_text(str(document))
    expect(first.locator(".link-remove")).to_have_count(0)

    open_page(page, f"{server}#links?assignee=佐藤")

    expect_ids(tasks, [1])


@pytest.mark.usefixtures("tasks")
def test_open_and_closed_show_by_the_status_as_the_board_does(page: Page, server: str) -> None:
    """Both by default, only Open for an open status, only Closed for a closed one; Closed is the largest ID first."""
    open_page(page, f"{server}#links")
    expect(page.locator("#links-open")).to_be_visible()
    expect(page.locator("#links-closed")).to_be_visible()
    closed = page.locator("#links-closed .links-task")
    expect_ids(closed, [6, 4])
    expect(closed.locator(".links-place")).to_have_text(["⊘ ID 6", "✓ ID 4"])
    expect(closed.nth(0).locator(".links-place .status")).to_have_class("status status-canceled")
    expect(closed.nth(1).locator(".links-place .status")).to_have_class("status status-done")

    open_page(page, f"{server}#links?status=todo")
    expect(page.locator("#links-open")).to_be_visible()
    expect(page.locator("#links-closed")).to_be_hidden()

    open_page(page, f"{server}#links?status=closed")
    expect(page.locator("#links-open")).to_be_hidden()
    expect_ids(closed, [6, 4])
    expect(page.locator("#count")).to_have_text("closed 3 件")

    open_page(page, f"{server}#links?status=done")
    expect_ids(closed, [4])


@pytest.mark.usefixtures("tasks")
def test_label_related_has_the_labels_with_links_of_the_matching_tasks(page: Page, server: str) -> None:
    """Only バグ (with links, on a matching task); with label=バグ it shows though no バグ task has links of its own."""
    open_page(page, f"{server}#links")

    labels = page.locator("#links-labels .links-label")
    expect(labels).to_have_count(1)
    expect(labels.nth(0)).to_have_attribute("data-name", "バグ")
    expect(labels.nth(0).locator(".links a")).to_have_text("バグの一覧")

    open_page(page, f"{server}#links?label=バグ&kind=implement")

    expect(labels).to_have_count(1)
    expect(page.locator("#links-open .links-task")).to_have_count(0)
    expect(page.locator("#links-open .links-empty")).to_have_text("リンクのあるタスクはありません")

    open_page(page, f"{server}#links?label=調査")

    expect(labels).to_have_count(0)
    expect(page.locator("#links-labels .links-empty")).to_have_text("リンクのあるラベルはありません")


def test_local_links_of_tasks_and_labels_open(
    page: Page, server: str, data: Path, now: datetime, document: Path, opened: list[tuple[str, str]]
) -> None:
    """開く and フォルダを開く of a task's local link and 開く of a label's ask the server; web links open a new tab."""
    links = (Link("https://example.com/spec", "設計書"), Link(str(document)))
    add_task(data, NewTask(title="見積を出す", kind="implement", labels=("設計",), links=links), now)
    edit_label(data, "設計", LabelEdit(add_links=(Link(str(document.parent)),)))
    open_page(page, f"{server}#links")
    task = page.locator("#links-open .links-task").nth(0)
    label = page.locator("#links-labels .links-label").nth(0)

    expect(task.locator(".links a")).to_have_attribute("target", "_blank")
    press_and_wait(page, task.locator(".link-open"))
    press_and_wait(page, task.locator(".link-folder"))
    press_and_wait(page, label.locator(".link-open"))

    assert opened == [
        ("open", str(document.resolve())),
        ("reveal", str(document.resolve())),
        ("open", str(document.parent.resolve())),
    ]
    expect(page.locator("#error")).to_be_hidden()


@pytest.mark.usefixtures("tasks")
def test_a_title_opens_the_detail_a_chip_filters_and_edit_goes_to_the_settings(page: Page, server: str) -> None:
    """The title opens the task in the detail panel; a chip adds its label; このラベルを編集 opens its editor."""
    open_page(page, f"{server}#links")
    task = page.locator('#links-open .links-task[data-id="3"]')

    task.locator(".links-task-title").click()
    expect(page.locator("#detail")).to_be_visible()
    expect(page.locator("#detail-title")).to_contain_text("調べる")

    task.locator(".labels > *", has_text="調査").click()
    expect(page.locator("#links-open .links-task")).to_have_count(1)
    assert hash_of(page) == "#links?label=調査"

    open_page(page, f"{server}#links")
    page.locator('#links-labels .links-label[data-name="バグ"] .links-label-edit').click()
    expect(page.locator("#settings")).to_be_visible()
    assert hash_of(page) == "#settings?edit=バグ"


@pytest.mark.usefixtures("tasks")
def test_the_label_links_below_the_filter_bar_are_not_shown(page: Page, server: str) -> None:
    """The filter's only label shows its links below the filter bar on the list, not on the links view."""
    open_page(page, f"{server}#?label=バグ")
    expect(page.locator("#label-links")).to_be_visible()

    open_page(page, f"{server}#links?label=バグ")
    expect(page.locator("#links-labels .links-label")).to_have_count(1)
    expect(page.locator("#label-links")).to_be_hidden()


def test_the_lines_without_anything_to_show(page: Page, server: str) -> None:
    """With no task at all: キューは空です, リンクのあるラベルはありません, and 閉じたタスクはありません."""
    open_page(page, f"{server}#links")

    expect(page.locator("#links-open .links-empty")).to_have_text("キューは空です")
    expect(page.locator("#links-labels .links-empty")).to_have_text("リンクのあるラベルはありません")
    expect(page.locator("#links-closed .links-empty")).to_have_text("閉じたタスクはありません")
    expect(page.locator("#links-closed .pager")).to_be_hidden()
    expect(page.locator("#links-closed .links-closed-more")).to_be_hidden()


def test_more_than_a_page_of_closed_tasks(page: Page, server: str, data: Path, now: datetime) -> None:
    """By default Closed shows the first page and a line to the rest; with status=closed it has the list's pager."""
    add_task(data, NewTask(title="閉じたタスク1", kind="implement", links=(Link("https://example.com/1"),)), now)
    close_task(data, 1, "done", None, now)
    first = read_task(data, 1)
    for task_id in range(2, 151):
        links = first.links if task_id == 2 else ()
        write_task(data, replace(first, id=task_id, title=f"閉じたタスク{task_id}", links=links))
    open_page(page, f"{server}#links")

    closed = page.locator("#links-closed .links-task")
    expect(closed).to_have_count(0)
    expect(page.locator("#links-closed .links-empty")).to_have_text("このページにリンクのあるタスクはありません")
    expect(page.locator("#links-closed .pager")).to_be_hidden()
    more = page.locator("#links-closed .links-closed-more")
    expect(more).to_have_text("ほか 50 件の閉じたタスクは closed で絞ると見られます")

    more.click()
    assert hash_of(page) == "#links?status=closed"
    pager = page.locator("#links-closed .pager")
    expect(pager.locator(".pager-range")).to_have_text("1–100 / 全 150 件")
    expect(more).to_be_hidden()

    pager.locator(".pager-next").click()
    assert hash_of(page) == "#links?status=closed&page=2"
    expect(pager.locator(".pager-range")).to_have_text("101–150 / 全 150 件")
    expect_ids(closed, [2, 1])


@pytest.fixture
def buckets(data: Path, now: datetime, document: Path) -> None:
    """Make 1 in 案件A (links), 2 in 案件B (none), the closed 3 in 案件C (links), and 案件D (links) on no task."""
    add_task(data, NewTask(title="見積を出す", kind="manage", bucket="案件A"), now)
    add_task(data, NewTask(title="調べる", kind="implement", bucket="案件B"), now)
    add_task(data, NewTask(title="出した", kind="implement", bucket="案件C"), now)
    close_task(data, 3, "done", None, now)
    edit_bucket(data, "案件A", BucketEdit(add_links=(Link("https://example.com/a", "ポータル"), Link(str(document)))))
    edit_bucket(data, "案件C", BucketEdit(add_links=(Link("https://example.com/c"),)))
    edit_bucket(data, "案件D", BucketEdit(add_links=(Link("https://example.com/d"),)))


@pytest.mark.usefixtures("buckets")
def test_bucket_related_comes_first_with_the_buckets_with_links_of_the_matching_tasks(
    page: Page, server: str, document: Path
) -> None:
    """Bucket related, before Label related, has 案件A and 案件C (not 案件B without links, nor 案件D on no task)."""
    open_page(page, f"{server}#links")

    sections = page.locator("#links > details")
    assert sections.evaluate_all("sections => sections.map(s => s.id)") == ["links-buckets", "links-labels", "links-jobs"]
    expect(page.locator("#links-buckets > summary")).to_have_text("Bucket related（2）")
    items = page.locator("#links-buckets .links-bucket")
    assert items.evaluate_all("items => items.map(i => i.dataset.name)") == ["案件A", "案件C"]
    first = items.nth(0)
    expect(first.locator(".links-bucket-name")).to_have_text("案件A")
    expect(first.locator(".links-bucket-edit")).to_have_text("このバケットを編集")
    expect(first.locator(".links-bucket-edit")).to_have_attribute("href", "#settings?bucket=%E6%A1%88%E4%BB%B6A")
    expect(first.locator(".links a")).to_have_text("ポータル")
    expect(first.locator(".link-name")).to_have_text(str(document))
    expect(first.locator(".link-remove")).to_have_count(0)

    open_page(page, f"{server}#links?status=todo")
    assert items.evaluate_all("items => items.map(i => i.dataset.name)") == ["案件A"]

    open_page(page, f"{server}#links?bucket=案件B")
    expect(items).to_have_count(0)
    expect(page.locator("#links-buckets > summary")).to_have_text("Bucket related（0）")
    expect(page.locator("#links-buckets .links-empty")).to_have_text("リンクのあるバケットはありません")


@pytest.mark.usefixtures("buckets")
def test_bucket_related_folds_and_stays_folded(page: Page, server: str) -> None:
    """Folding Bucket related keeps it in worqueue.links.buckets, folded after a reload."""
    open_page(page, f"{server}#links")
    expect(page.locator("#links-buckets")).to_have_attribute("open", "")

    page.click("#links-buckets > summary")
    page.wait_for_function("localStorage.getItem('worqueue.links.buckets') === 'collapsed'")
    page.reload()
    page.wait_for_load_state("networkidle")

    expect(page.locator("#links-buckets")).not_to_have_attribute("open", "")
    expect(page.locator("#links-labels")).to_have_attribute("open", "")


@pytest.mark.usefixtures("buckets")
def test_a_bucket_name_narrows_to_it_and_its_links_open(
    page: Page, server: str, document: Path, opened: list[tuple[str, str]]
) -> None:
    """The name sets the bucket, keeping the other conditions; 開く asks the server; このバケットを編集 opens its editor."""
    open_page(page, f"{server}#links?kind=manage")
    bucket = page.locator('#links-buckets .links-bucket[data-name="案件A"]')
    press_and_wait(page, bucket.locator(".link-open"))
    assert opened == [("open", str(document.resolve()))]
    expect(page.locator("#bucket-links")).to_be_hidden()

    bucket.locator(".links-bucket-name").click()

    expect(page.locator("#filter-bucket > summary")).to_have_text("バケット: 案件A")
    assert hash_of(page) == "#links?bucket=案件A&kind=manage"
    expect(page.locator("#bucket-links")).to_be_hidden()

    bucket.locator(".links-bucket-edit").click()
    expect(page.locator("#settings")).to_be_visible()
    assert hash_of(page) == "#settings?bucket=案件A"
    expect(page.locator("#bucket-table .bucket-editor .links a")).to_have_text("ポータル")
