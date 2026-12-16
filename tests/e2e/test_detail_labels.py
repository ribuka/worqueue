"""E2E tests of the labels in the detail panel: picking, creating, refusing "," and saving only what changed."""

import json
from collections.abc import Callable
from datetime import datetime
from pathlib import Path

import pytest
from playwright.sync_api import Locator, Page, Request, expect

from worqueue.store.ops import NewTask, add_task
from worqueue.store.task import read_task

pytestmark = pytest.mark.e2e


def item(page: Page, name: str) -> Locator:
    """Return the checkbox of a label in the detail panel's popup."""
    return page.locator("#edit-labels-menu .picker-item", has_text=name).locator("input")


def test_labels_are_picked_and_created_in_the_popup_and_saved_alone(
    page: Page, server: str, data: Path, now: datetime
) -> None:
    """Unchecking, checking, and creating with Enter show at once; saving sends only the labels and writes them."""
    add_task(data, NewTask(title="ログイン", kind="implement", bucket="案件A", labels=("バグ", "画面")), now)
    add_task(data, NewTask(title="調べる", kind="implement", labels=("調査",)), now)
    before = (data / "tasks" / "1.md").read_bytes()
    edits: list[dict] = []

    def record(request: Request) -> None:
        if request.method == "PATCH":
            edits.append(json.loads(request.post_data or "{}"))

    page.on("request", record)
    page.goto(server)
    page.locator('#queue li[data-id="1"] .issue-title').click()
    page.click("#detail-edit")
    chips = page.locator("#edit-labels-chips .label")
    expect(chips).to_have_text(["バグ", "画面"])

    page.click("#edit-labels")
    expect(page.locator("#edit-labels-menu .picker-item")).to_have_count(3)
    item(page, "バグ").uncheck()
    item(page, "調査").check()
    expect(chips).to_have_text(["画面", "調査"])

    page.fill("#edit-labels-input", " 新規 ")
    expect(page.locator("#edit-labels-menu .picker-create")).to_have_text("「新規」を作る")
    page.press("#edit-labels-input", "Enter")
    expect(chips).to_have_text(["画面", "調査", "新規"])
    expect(page.locator("#edit-labels-input")).to_have_value("")
    assert (data / "tasks" / "1.md").read_bytes() == before  # Enter does not submit the form

    page.keyboard.press("Escape")
    expect(page.locator("#edit-labels-menu .menu-body")).to_be_hidden()
    page.click("#edit-save")

    expect(page.locator("#history")).to_contain_text("ラベル")
    assert read_task(data, 1).labels == ("画面", "調査", "新規")
    assert read_task(data, 1).markdown.endswith("- 2026-11-24 09:10 ラベル バグ, 画面 → 画面, 調査, 新規\n")
    assert [set(edit) for edit in edits] == [{"version", "labels"}]
    expect(page.locator("#error")).to_be_hidden()


def test_a_name_with_a_comma_cannot_be_created(page: Page, server: str, data: Path, now: datetime) -> None:
    """A name with "," shows why under the input and adds nothing, with Enter or otherwise."""
    add_task(data, NewTask(title="ログイン", kind="implement"), now)
    page.goto(server)
    page.locator('#queue li[data-id="1"] .issue-title').click()
    page.click("#detail-edit")
    page.click("#edit-labels")

    page.fill("#edit-labels-input", "a,b")
    expect(page.locator("#edit-labels-menu .picker-message")).to_have_text("「,」は使えません")
    expect(page.locator("#edit-labels-menu .picker-message")).to_be_visible()
    expect(page.locator("#edit-labels-menu .picker-create")).to_have_count(0)
    page.press("#edit-labels-input", "Enter")

    expect(page.locator("#edit-labels-chips .label")).to_have_count(0)
    page.keyboard.press("Escape")
    expect(page.locator("#edit-save")).to_be_disabled()
    assert read_task(data, 1).labels == ()


@pytest.mark.parametrize("name", [" . ", ".."])
def test_a_name_of_only_dots_cannot_be_created(page: Page, server: str, data: Path, now: datetime, name: str) -> None:
    """A name that is exactly "." or ".." (after trimming) is not offered and adds nothing, with Enter or otherwise."""
    add_task(data, NewTask(title="ログイン", kind="implement"), now)
    page.goto(server)
    page.locator('#queue li[data-id="1"] .issue-title').click()
    page.click("#detail-edit")
    page.click("#edit-labels")

    page.fill("#edit-labels-input", name)
    expect(page.locator("#edit-labels-menu .picker-create")).to_have_count(0)
    page.press("#edit-labels-input", "Enter")

    expect(page.locator("#edit-labels-chips .label")).to_have_count(0)
    page.fill("#edit-labels-input", "...")
    expect(page.locator("#edit-labels-menu .picker-create")).to_have_text("「...」を作る")


def test_many_labels_are_in_one_line_under_the_picker_scrolled_sideways(
    page: Page, server: str, data: Path, now: datetime, style: Callable[[Locator, str], str]
) -> None:
    """Twelve long labels stay in one line under ラベルを編集, scroll sideways, and widen neither field nor panel."""
    add_task(data, NewTask(title="多い", kind="implement", labels=tuple(f"長いラベルの名前{i:02d}" for i in range(12))), now)
    page.goto(server)
    page.locator('#queue li[data-id="1"] .issue-title').click()
    page.click("#detail-edit")
    chips = page.locator("#edit-labels-chips .label")
    expect(chips).to_have_count(12)

    tops = {*chips.evaluate_all("(chips) => chips.map((chip) => chip.getBoundingClientRect().top)")}
    assert len(tops) == 1
    assert tops.pop() >= page.locator("#edit-labels").evaluate("(e) => e.getBoundingClientRect().bottom")
    assert page.locator("#edit-labels-chips").evaluate("(e) => e.scrollWidth > e.clientWidth")
    detail = page.locator("#detail")
    assert style(detail, "width") == "420px"
    assert detail.evaluate("(e) => e.scrollWidth <= e.clientWidth")


def test_the_chips_of_no_label_are_hidden(page: Page, server: str, data: Path, now: datetime) -> None:
    """Without a label, the place of the chips is not shown."""
    add_task(data, NewTask(title="なし", kind="implement"), now)
    page.goto(server)
    page.locator('#queue li[data-id="1"] .issue-title').click()
    page.click("#detail-edit")

    expect(page.locator("#edit-labels")).to_be_visible()
    expect(page.locator("#edit-labels-chips")).to_be_hidden()
