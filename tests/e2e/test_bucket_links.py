"""E2E tests of the links of the filter's bucket below the filter bar."""

from datetime import datetime
from pathlib import Path

import pytest
from playwright.sync_api import Page, expect

from worqueue.store.bucket_ops import BucketEdit, edit_bucket
from worqueue.store.label_ops import LabelEdit, edit_label
from worqueue.store.ops import NewTask, add_task
from worqueue.store.task import Link

pytestmark = pytest.mark.e2e


@pytest.fixture
def document(tmp_path: Path) -> Path:
    """Return a local file to link to."""
    path = tmp_path / "見積.xlsx"
    path.write_bytes(b"")
    return path


@pytest.fixture
def buckets(data: Path, now: datetime, document: Path) -> None:
    """Make 1 in 案件A (a web link and a local one, and the label バグ with a link), 2 in 案件B (none), 3 without one."""
    add_task(data, NewTask(title="見積を出す", kind="implement", bucket="案件A", labels=("バグ",)), now)
    add_task(data, NewTask(title="調べる", kind="implement", bucket="案件B"), now)
    add_task(data, NewTask(title="片づける", kind="implement"), now)
    links = (Link("https://example.com/a", "案件Aのポータル"), Link(str(document)))
    edit_bucket(data, "案件A", BucketEdit(add_links=links))
    edit_label(data, "バグ", LabelEdit(add_links=(Link("https://example.com/bugs", "バグの一覧"),)))


@pytest.mark.usefixtures("buckets")
def test_the_filter_bar_shows_the_links_of_its_bucket(
    page: Page, server: str, document: Path, opened: list[tuple[str, str]]
) -> None:
    """A bucket by its name with links shows them below the bar on the list and the board, to open."""
    page.goto(f"{server}#?bucket=案件A")

    bar = page.locator("#bucket-links")
    expect(bar).to_be_visible()
    expect(bar).to_have_class("label-links")
    expect(bar.locator(".label-links-head")).to_have_text("案件A のリンク:")
    expect(bar.locator("a")).to_have_text("案件Aのポータル")
    expect(bar.locator("a")).to_have_attribute("target", "_blank")
    expect(bar.locator(".link-open")).to_have_text(str(document))
    with page.expect_response(lambda r: "/api/buckets/%E6%A1%88%E4%BB%B6A/links/1/open" in r.url):
        bar.locator(".link-folder").click()
    assert opened == [("reveal", str(document.resolve()))]
    expect(page.locator("#error")).to_be_hidden()

    page.goto(f"{server}#kanban?bucket=案件A")
    expect(bar).to_be_visible()


@pytest.mark.usefixtures("buckets")
def test_the_bucket_links_are_hidden_without_a_bucket_with_links_and_on_other_views(page: Page, server: str) -> None:
    """None, a bucket without links, no bucket, the graph, the links view, the notes, and the settings show none."""
    bar = page.locator("#bucket-links")
    shown = {
        "#?bucket=None": "#queue li",
        "#?bucket=案件B": "#queue li",
        "#": "#queue li",
        "#graph?bucket=案件A": "#graph .graph-isolated-task",
        "#links?bucket=案件A": "#links-buckets .links-bucket",
        "#notes": "#notes-empty",
        "#settings": "#bucket-table tr",
    }
    for hash_, drawn in shown.items():
        page.goto(f"{server}{hash_}")
        expect(page.locator(drawn).first).to_be_visible()
        expect(bar).to_be_hidden()


@pytest.mark.usefixtures("buckets")
def test_the_bucket_links_come_before_the_label_links(page: Page, server: str) -> None:
    """With a bucket and one label, both with links, the bucket's are above the label's."""
    page.goto(f"{server}#?bucket=案件A&label=バグ")

    expect(page.locator("#bucket-links")).to_be_visible()
    expect(page.locator("#label-links")).to_be_visible()
    expect(page.locator("#bucket-links + #label-links")).to_have_count(1)
    bucket_box = page.locator("#bucket-links").bounding_box()
    label_box = page.locator("#label-links").bounding_box()
    assert bucket_box is not None
    assert label_box is not None
    assert bucket_box["y"] < label_box["y"]
