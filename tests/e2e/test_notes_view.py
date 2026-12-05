"""E2E tests of the notes view: switching to it, its list of notes, and its filter bar and hash."""

import datetime as dt
import re
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from urllib.parse import urlencode

import pytest
from playwright.sync_api import Page, expect

from worqueue.store.note_ops import NewNote, NoteEdit, add_note, edit_note
from worqueue.store.ops import NewTask, add_task

pytestmark = pytest.mark.e2e


@pytest.fixture
def notes(data: Path, now: datetime) -> None:
    """Create task 1 and notes 1 to 4 of differing dates, people, buckets, labels, and bodies; note 4 archived."""
    add_task(data, NewTask(title="タスク", kind="implement"), now)
    add_note(
        data,
        NewNote(
            title="定例",
            date=dt.date(2026, 12, 1),
            people=("佐藤", "鈴木"),
            bucket="案件X",
            labels=("設計",),
            tasks=(1,),
            body="API の命名",
        ),
        now,
    )
    add_note(
        data,
        NewNote(
            title="メール",
            date=dt.date(2026, 12, 3),
            people=("佐藤",),
            labels=("設計", "連絡"),
        ),
        now,
    )
    add_note(
        data, NewNote(title="雑談", date=dt.date(2026, 12, 2), body="ランチの話"), now
    )
    add_note(
        data,
        NewNote(
            title="古い会議",
            date=dt.date(2026, 11, 1),
            people=("鈴木",),
            bucket="案件X",
        ),
        now,
    )
    edit_note(data, 4, NoteEdit(archived=True), now)


def note_ids(page: Page) -> list[int]:
    """Return the IDs of the rows of the notes' list, in their order."""
    return [
        int(i)
        for i in page.locator("#note-list > li").evaluate_all(
            "rows => rows.map((r) => r.dataset.id)"
        )
    ]


def api_ids(page: Page, server: str, query: list[tuple[str, str]]) -> list[int]:
    """Return the IDs of the notes GET /api/notes returns for the query, in their order."""
    response = page.request.get(f"{server}api/notes?{urlencode(query)}")
    return [note["id"] for note in response.json()["notes"]]


def open_notes(page: Page, server: str, hash_: str = "#notes") -> None:
    """Open the page at the hash of the notes and wait until the list is drawn."""
    page.goto(server + hash_)
    expect(page.locator("#count")).to_contain_text("メモ ")


def pick(page: Page, menu: str, text: str) -> None:
    """Pick the item `text` of a menu of the notes' filter bar (a check of a picker, or a choice).

    The menu is opened unless open: a picker stays open after a check.
    """
    if page.locator(f"#{menu}[open]").count() == 0:
        page.click(f"#{menu} > summary")
    page.locator(f"#{menu} .menu-body").get_by_text(text, exact=True).click()


def test_the_notes_view_opens_by_its_button_and_lists_the_notes_by_date(
    page: Page, server: str, notes: None
) -> None:
    """メモ shows #notes: the notes not archived, the latest date first, each with its two lines; the sidebar stays."""
    page.goto(server)
    page.click("#view-notes")

    expect(page).to_have_url(f"{server}#notes")
    expect(page.locator("#view-notes")).to_have_attribute("aria-pressed", "true")
    expect(page.locator("#notes")).to_be_visible()
    expect(page.locator("#list")).to_be_hidden()
    expect(page.locator("#note-toolbar")).to_be_visible()
    expect(page.locator("#filters")).to_be_hidden()
    expect(page.locator("#sidebar")).to_be_visible()
    expect(page.locator("#count")).to_have_text("メモ 3 件")
    assert note_ids(page) == [2, 3, 1]
    first = page.locator('#note-list > li[data-id="1"]')
    expect(first.locator(".issue-head")).to_have_text("2026-12-01定例")
    expect(first.locator(".issue-meta")).to_have_text(
        "佐藤, 鈴木 · 案件X · 設計 · タスク 1"
    )
    expect(first.locator(".issue-meta .label")).to_have_text("設計")
    expect(page.locator('#note-list > li[data-id="3"] .issue-meta')).to_have_count(0)


def test_the_hash_opens_the_notes_view_with_an_archived_mark(
    page: Page, server: str, notes: None
) -> None:
    """#notes?state=all lists the archived note too, with アーカイブ before its title."""
    open_notes(page, server, "#notes?state=all")

    assert note_ids(page) == [2, 3, 1, 4]
    archived = page.locator('#note-list > li[data-id="4"] .issue-head')
    expect(archived).to_have_text("2026-11-01アーカイブ古い会議")
    expect(archived.locator(".note-archived")).to_have_text("アーカイブ")
    expect(page.locator('#note-list > li[data-id="1"] .note-archived')).to_have_count(0)


def test_the_list_says_when_there_is_no_note(
    page: Page, server: str, data: Path, now: datetime
) -> None:
    """Without notes the list says メモはありません; with a condition that none meets, 条件に合うメモはありません."""
    open_notes(page, server)
    expect(page.locator("#notes-empty")).to_have_text("メモはありません")

    add_note(data, NewNote(title="一つ"), now)
    open_notes(page, server, "#notes?q=無い文字")
    expect(page.locator("#notes-empty")).to_have_text("条件に合うメモはありません")
    expect(page.locator("#count")).to_have_text("メモ 0 件")


@pytest.mark.parametrize(
    ("menu", "items", "query", "hash_"),
    [
        pytest.param(
            "note-person",
            ["佐藤", "鈴木"],
            [("person", "佐藤"), ("person", "鈴木")],
            "#notes?person=%E4%BD%90%E8%97%A4&person=%E9%88%B4%E6%9C%A8",
            id="people-and",
        ),
        pytest.param(
            "note-bucket",
            ["案件X"],
            [("bucket", "案件X")],
            "#notes?bucket=%E6%A1%88%E4%BB%B6X",
            id="bucket",
        ),
        pytest.param(
            "note-bucket",
            ["None"],
            [("bucket", "None")],
            "#notes?bucket=None",
            id="no-bucket",
        ),
        pytest.param(
            "note-label",
            ["設計", "連絡"],
            [("label", "設計"), ("label", "連絡")],
            "#notes?label=%E8%A8%AD%E8%A8%88&label=%E9%80%A3%E7%B5%A1",
            id="labels-and",
        ),
        pytest.param(
            "note-state",
            ["アーカイブだけ"],
            [("state", "archived")],
            "#notes?state=archived",
            id="archived",
        ),
        pytest.param(
            "note-state", ["すべて"], [("state", "all")], "#notes?state=all", id="all"
        ),
    ],
)
def test_a_condition_of_the_bar_narrows_the_notes_as_the_api(
    page: Page,
    server: str,
    notes: None,
    menu: str,
    items: list[str],
    query: list[tuple[str, str]],
    hash_: str,
) -> None:
    """Each condition picked goes into the hash, the rows are those of GET /api/notes, and a reload keeps them."""
    open_notes(page, server)
    for item in items:
        pick(page, menu, item)

    expect(page).to_have_url(server + hash_)
    expected = api_ids(page, server, query)
    expect(page.locator("#note-list > li")).to_have_count(len(expected))
    assert note_ids(page) == expected
    page.reload()
    expect(page.locator("#note-list > li")).to_have_count(len(expected))
    assert note_ids(page) == expected


NOTE_READS = re.compile(r"/api/notes(\?|$)")


def test_a_second_person_picked_while_the_notes_load_keeps_the_first(
    page: Page,
    server: str,
    notes: None,
    hold_reads: Callable[[re.Pattern[str], Callable[[], None]], Callable[[], None]],
) -> None:
    """Picking 鈴木 before the reads for 佐藤 answer keeps both in the hash and lists the notes of both."""
    open_notes(page, server)
    release = hold_reads(NOTE_READS, lambda: pick(page, "note-person", "佐藤"))
    pick(page, "note-person", "鈴木")
    release()

    expect(page).to_have_url(server + "#notes?person=%E4%BD%90%E8%97%A4&person=%E9%88%B4%E6%9C%A8")
    expected = api_ids(page, server, [("person", "佐藤"), ("person", "鈴木")])
    expect(page.locator("#note-list > li")).to_have_count(len(expected))
    assert note_ids(page) == expected


def test_the_text_narrows_by_the_title_and_the_body(
    page: Page, server: str, notes: None
) -> None:
    """A text only in a body finds that note; the text goes into the hash as q."""
    open_notes(page, server)
    page.fill("#note-search", "ランチ")
    page.press("#note-search", "Enter")

    expect(page).to_have_url(server + "#notes?q=%E3%83%A9%E3%83%B3%E3%83%81")
    expect(page.locator("#note-list > li")).to_have_count(1)
    assert note_ids(page) == api_ids(page, server, [("q", "ランチ")]) == [3]


def test_the_bar_offers_the_values_of_every_note_and_clears(
    page: Page, server: str, notes: None
) -> None:
    """The menus offer the values of all the notes; クリア takes every condition out.

    The archived notes' values are offered too, and a value of the hash not among them.
    """
    open_notes(page, server, "#notes?person=%E7%94%B0%E4%B8%AD&state=all")
    page.click("#note-person > summary")
    names = page.locator("#note-person .picker-item").all_inner_texts()
    assert [name.split("\n")[0].strip() for name in names] == ["佐藤", "田中", "鈴木"]
    page.keyboard.press("Escape")
    page.click("#note-bucket > summary")
    expect(page.locator("#note-bucket .menu-item")).to_have_text(
        ["すべて", "案件X", "None"]
    )
    page.keyboard.press("Escape")

    page.click("#note-clear")
    expect(page).to_have_url(f"{server}#notes")
    expect(page.locator("#note-clear")).to_be_disabled()


def test_the_conditions_are_not_carried_between_the_notes_and_the_other_views(
    page: Page, server: str, notes: None
) -> None:
    """From the list with a label, メモ starts without conditions; from the notes with one, 一覧 starts without any."""
    page.goto(server + "#?label=%E8%A8%AD%E8%A8%88")
    expect(page.locator("#filter-label > summary")).to_have_text("ラベル (1)")
    page.click("#view-notes")
    expect(page).to_have_url(f"{server}#notes")
    expect(page.locator("#count")).to_have_text("メモ 3 件")

    pick(page, "note-label", "設計")
    expect(page).to_have_url(server + "#notes?label=%E8%A8%AD%E8%A8%88")
    page.click("#view-list")
    expect(page).to_have_url(f"{server}#")
    expect(page.locator("#filter-label > summary")).to_have_text("ラベル")
