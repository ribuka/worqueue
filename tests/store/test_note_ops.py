"""Tests of the operations on the notes of data/: adding, listing, editing, deleting, and the notes of a task."""

import re
from collections.abc import Callable
from dataclasses import replace
from datetime import date, datetime
from pathlib import Path

import pytest

from worqueue.store.errors import StaleError, WorqueueError
from worqueue.store.images import NewImage
from worqueue.store.note import note_path, read_note
from worqueue.store.note_ops import (
    NewNote,
    NoteEdit,
    NoteFilter,
    add_note,
    changed_text,
    checked_note_filter,
    delete_note,
    edit_note,
    list_notes,
    note_tasks,
    notes_of_task,
    show_note,
)
from worqueue.store.ops import NewTask, add_task, close_task
from worqueue.store.task import Link
from worqueue.store.versions import FileVersion, file_version

Git = Callable[..., str]


def add_task_id(data: Path, now: datetime, title: str = "タスク") -> int:
    """Create a task and return its ID."""
    task, _ = add_task(data, NewTask(title=title, kind="implement"), now)
    return task.id


def note(data: Path, now: datetime, **fields: object) -> int:
    """Create a note with ``add_note`` and return its ID."""
    return add_note(data, replace(NewNote(title="メモ"), **fields), now).id


def commit_count(git: Git, repo: Path) -> int:
    """Return the number of commits on HEAD."""
    return int(git(repo, "rev-list", "--count", "HEAD"))


def test_add_note_without_a_title_or_date_takes_the_creation_time(data: Path, now: datetime) -> None:
    """The title is the local creation time without a zone, the date its day; the note is not archived."""
    created = add_note(data, NewNote(), now)

    assert created == read_note(data, 1)
    assert (created.title, created.date, created.archived) == ("2026-11-24T09:10:00", date(2026, 11, 24), False)
    assert created.created == now.isoformat()
    assert (data / "next_note_id").read_text(encoding="utf-8") == "2\n"


def test_add_note_strips_checks_and_keeps_the_first_of_duplicates(data: Path, now: datetime) -> None:
    """Each value is checked as its rule says; repeated people, labels, tasks, and locations keep the first."""
    first = add_task_id(data, now)
    second = add_task_id(data, now)
    close_task(data, second, "done", None, now)
    new = NewNote(
        title=" 案件X 定例 ",
        date=date(2026, 12, 4),
        people=(" 佐藤 ", "鈴木", "佐藤"),
        bucket=" 案件X ",
        labels=("設計", " 設計 "),
        tasks=(second, first, second),
        links=(Link(" https://a ", " 招集 "), Link("https://a", "別")),
        body="\r\n本文\r\n2 行目\r\n\r\n",
    )

    created = add_note(data, new, now)

    assert (created.title, created.people, created.bucket, created.labels, created.tasks) == (
        "案件X 定例",
        ("佐藤", "鈴木"),
        "案件X",
        ("設計",),
        (second, first),
    )
    assert (created.links, created.body) == ((Link("https://a", "招集"),), "本文\n2 行目")


@pytest.mark.parametrize(
    ("new", "message"),
    [
        (NewNote(title=" "), "タイトルが空です"),
        (NewNote(title="a\nb"), "タイトルに改行は入れられません"),
        (NewNote(people=(" ",)), "人の名前が空です"),
        (NewNote(people=("a\nb",)), "人の名前に改行は入れられません"),
        (NewNote(people=("a,b",)), "人の名前に「,」は入れられません: a,b"),
        (NewNote(bucket="None"), "バケットを「None」にはできません: None"),
        (NewNote(labels=("a,b",)), "ラベルに「,」は入れられません: a,b"),
        (NewNote(links=(Link("relative"),)), "リンクは http(s):// の URL か絶対パスにしてください: relative"),
        (NewNote(tasks=(9,)), "タスク 9 がありません"),
    ],
)
def test_add_note_refuses_an_invalid_value_and_writes_nothing(
    data: Path, now: datetime, new: NewNote, message: str
) -> None:
    """An invalid value or a task without a file is an error before anything is written."""
    with pytest.raises(WorqueueError, match=f"^{re.escape(message)}$"):
        add_note(data, new, now)

    assert not (data / "notes").exists()
    assert not (data / "next_note_id").exists()


def test_add_note_commits_images_note_and_next_note_id_in_one_commit(
    data: Path, now: datetime, git: Git, image_contents: dict[str, bytes]
) -> None:
    """The images of the body go to data/images/, referred to as from ``notes/<ID>.md``, in one commit."""
    created = add_note(
        data,
        NewNote(title="図", body="![図](pending-image:1)", images=(NewImage("1", image_contents["png"]),)),
        now,
    )

    assert created.body == "![図](../images/20261124T091000.png)"
    assert git(data, "log", "--format=%s") == "note add 1: 図\n"
    assert sorted(git(data, "show", "--name-only", "--format=", "HEAD").split()) == [
        ".gitignore",
        "images/20261124T091000.png",
        "next_note_id",
        "notes/1.md",
    ]


def test_note_ids_go_on_after_a_delete_and_apart_from_the_tasks(data: Path, now: datetime) -> None:
    """Tasks do not take note IDs, and a deleted note's ID is not used again."""
    add_task_id(data, now)
    add_task_id(data, now)
    assert note(data, now) == 1
    assert note(data, now) == 2

    delete_note(data, 2)

    assert note(data, now) == 3


@pytest.fixture
def listed(data: Path, now: datetime) -> dict[str, int]:
    """Create notes to list, across dates, people, buckets, labels, bodies, and archiving."""
    ids = {
        "old": note(data, now, title="古い定例", date=date(2026, 12, 1), people=("佐藤",), bucket="案件X"),
        "both": note(data, now, date=date(2026, 12, 4), people=("佐藤", "鈴木"), labels=("設計", "API")),
        "same_day": note(data, now, title="Review", date=date(2026, 12, 4), people=("鈴木",), labels=("設計",)),
        "body": note(data, now, date=date(2026, 12, 3), body="議事録: API の命名"),
        "archived": note(data, now, title="終わった件", date=date(2026, 12, 5), bucket="案件X"),
    }
    edit_note(data, ids["archived"], NoteEdit(archived=True), now)
    return ids


def ids_matching(data: Path, condition: NoteFilter) -> list[int]:
    """Return the IDs of the notes ``condition`` matches, in the order of ``list_notes``."""
    return [n.id for n in list_notes(data) if condition.matches(n)]


def test_list_notes_puts_the_latest_date_first_and_the_larger_id_first_on_one_date(
    data: Path, listed: dict[str, int]
) -> None:
    """The order is the date, newest first, then the ID, largest first; archived notes are in the list."""
    assert [n.id for n in list_notes(data)] == [
        listed["archived"],
        listed["same_day"],
        listed["both"],
        listed["body"],
        listed["old"],
    ]


def test_list_notes_reads_without_creating_data(data: Path) -> None:
    """Without data/, there are no notes and nothing is created."""
    assert list_notes(data) == []
    assert not data.exists()


@pytest.mark.parametrize(
    ("condition", "names"),
    [
        (NoteFilter(), ["same_day", "both", "body", "old"]),
        (NoteFilter(state="archived"), ["archived"]),
        (NoteFilter(state="all"), ["archived", "same_day", "both", "body", "old"]),
        (NoteFilter(people=("佐藤",)), ["both", "old"]),
        (NoteFilter(people=("佐藤", "鈴木")), ["both"]),
        (NoteFilter(labels=("設計", "API")), ["both"]),
        (NoteFilter(bucket="案件X", state="all"), ["archived", "old"]),
        (NoteFilter(no_bucket=True), ["same_day", "both", "body"]),
        (NoteFilter(search="api"), ["body"]),
        (NoteFilter(search="review"), ["same_day"]),
        (NoteFilter(search="定例", people=("鈴木",)), []),
    ],
)
def test_note_filter_matches_every_part_given(
    data: Path, listed: dict[str, int], condition: NoteFilter, names: list[str]
) -> None:
    """People and labels are all needed, the search looks at the title and the body without case, and the state narrows."""
    assert ids_matching(data, condition) == [listed[name] for name in names]


def test_checked_note_filter_strips_and_reads_none_as_no_bucket() -> None:
    """Values are stripped but not checked as names; the bucket ``None`` is the notes without one."""
    assert checked_note_filter(people=(" 佐 藤 ",), bucket=" None ", labels=(" a,b ",), search=" x ") == NoteFilter(
        people=("佐 藤",), no_bucket=True, labels=("a,b",), search="x"
    )


@pytest.mark.parametrize(
    ("arguments", "message"),
    [
        ({"people": (" ",)}, "人の名前が空です"),
        ({"bucket": " "}, "バケットが空です"),
        ({"labels": ("",)}, "ラベルが空です"),
        ({"search": " "}, "検索の文字が空です"),
        ({"state": "open"}, "状態は active, archived, all のどれかにしてください: open"),
    ],
)
def test_checked_note_filter_refuses_empty_values_and_an_unknown_state(arguments: dict, message: str) -> None:
    """An empty value or an unknown state is an error."""
    with pytest.raises(WorqueueError, match=f"^{message}$"):
        checked_note_filter(**arguments)


def test_show_note_and_note_tasks_tell_missing_tasks_apart(data: Path, now: datetime) -> None:
    """A note's tasks come in its order, a task without a file as None."""
    task_id = add_task_id(data, now, "設計")
    note_id = note(data, now, tasks=(task_id,))
    path = note_path(data, note_id)
    path.write_text(path.read_text(encoding="utf-8").replace(f"tasks: [{task_id}]", f"tasks: [7, {task_id}]"), "utf-8")

    found = show_note(data, note_id)

    assert [(i, None if task is None else task.title) for i, task in note_tasks(data, found)] == [(7, None), (1, "設計")]
    with pytest.raises(WorqueueError, match="^メモ 9 がありません$"):
        show_note(data, 9)


def test_notes_of_task_finds_the_notes_holding_its_id_archived_too(data: Path, now: datetime) -> None:
    """Only notes whose ``tasks`` hold the ID, in the order of ``list_notes``."""
    task_id = add_task_id(data, now)
    other = add_task_id(data, now)
    early = note(data, now, date=date(2026, 12, 1), tasks=(task_id,))
    late = note(data, now, date=date(2026, 12, 2), tasks=(other, task_id))
    note(data, now, tasks=(other,))
    edit_note(data, early, NoteEdit(archived=True), now)

    assert [n.id for n in notes_of_task(data, task_id)] == [late, early]
    assert notes_of_task(data, 99) == []


@pytest.fixture
def edited(data: Path, now: datetime) -> int:
    """Create tasks 1 and 2 and a note with every field set."""
    add_task_id(data, now)
    add_task_id(data, now)
    return note(
        data,
        now,
        date=date(2026, 12, 4),
        people=("佐藤", "鈴木"),
        bucket="案件X",
        labels=("設計",),
        tasks=(1,),
        links=(Link("https://a", "A"),),
        body="本文",
    )


def test_edit_note_changes_each_field_in_one_commit(data: Path, now: datetime, git: Git, edited: int) -> None:
    """The changed fields are named in their order in the commit message."""
    count = commit_count(git, data)
    edit = NoteEdit(
        title=" 新しい ",
        date=date(2026, 12, 5),
        add_people=("田中",),
        remove_people=("佐藤",),
        clear_bucket=True,
        clear_labels=True,
        add_tasks=(2,),
        add_links=(Link("https://a", "B"),),
        body="\r\n新しい本文\r\n",
        archived=True,
    )

    after, changed = edit_note(data, edited, edit, now)

    assert changed == ("title", "date", "people", "bucket", "labels", "tasks", "links", "body", "archived")
    assert after == read_note(data, edited)
    assert (after.title, after.date, after.people, after.bucket, after.labels, after.tasks) == (
        "新しい",
        date(2026, 12, 5),
        ("鈴木", "田中"),
        None,
        (),
        (1, 2),
    )
    assert (after.links, after.body, after.archived) == ((Link("https://a", "B"),), "新しい本文", True)
    assert commit_count(git, data) == count + 1
    assert git(data, "log", "-1", "--format=%s") == (
        f"note edit {edited}: タイトル、日付、人、バケット、ラベル、タスク、リンク、本文、アーカイブを変更\n"
    )


def test_edit_note_changing_nothing_writes_and_commits_nothing(
    data: Path, now: datetime, git: Git, edited: int
) -> None:
    """Values equal to the current ones, lists in their order too, change nothing."""
    before = note_path(data, edited).read_bytes()
    count = commit_count(git, data)
    edit = NoteEdit(title="メモ", add_people=("佐藤",), bucket="案件X", tasks=(1,), body=" 本文 ", archived=False)

    assert edit_note(data, edited, edit, now) == (read_note(data, edited), ())
    assert note_path(data, edited).read_bytes() == before
    assert commit_count(git, data) == count


def test_edit_note_compares_the_order_of_lists(data: Path, now: datetime, edited: int) -> None:
    """The same items in another order (cleared and added again) are a change."""
    _, changed = edit_note(data, edited, NoteEdit(clear_people=True, add_people=("鈴木", "佐藤")), now)

    assert changed == ("people",)
    assert changed_text(changed) == "人を変更"


def test_edit_note_whole_lists_are_resolved_against_the_file(data: Path, now: datetime, edited: int) -> None:
    """A whole list keeps the items still there in place and adds the new ones at the end."""
    edit = NoteEdit(people=("田中", "鈴木"), labels=("API",), tasks=(2, 1), links=(Link("https://b"),))

    after, _ = edit_note(data, edited, edit, now)

    assert (after.people, after.labels, after.tasks, after.links) == (("鈴木", "田中"), ("API",), (1, 2), (Link("https://b"),))


def test_edit_note_whole_lists_in_another_order_change_nothing(data: Path, now: datetime, edited: int) -> None:
    """As the task ``PATCH``, a whole list holding the same items in another order is no change."""
    edit_note(data, edited, NoteEdit(people=("鈴木", "田中"), tasks=(1, 2)), now)
    before = note_path(data, edited).read_bytes()

    after, changed = edit_note(data, edited, NoteEdit(people=("田中", "鈴木"), tasks=(2, 1)), now)

    assert (changed, after.people, after.tasks) == ((), ("鈴木", "田中"), (1, 2))
    assert note_path(data, edited).read_bytes() == before


def test_edit_note_removes_a_task_without_a_file_but_adds_only_existing_ones(
    data: Path, now: datetime, edited: int
) -> None:
    """A task deleted by hand can be removed; a task to add must have a file."""
    path = note_path(data, edited)
    path.write_text(path.read_text(encoding="utf-8").replace("tasks: [1]", "tasks: [1, 7]"), encoding="utf-8")

    after, _ = edit_note(data, edited, NoteEdit(remove_tasks=(7,)), now)
    assert after.tasks == (1,)
    with pytest.raises(WorqueueError, match="^タスク 8 がありません$"):
        edit_note(data, edited, NoteEdit(add_tasks=(8,)), now)
    with pytest.raises(WorqueueError, match="^タスク 8 がありません$"):
        edit_note(data, edited, NoteEdit(tasks=(1, 8)), now)


@pytest.mark.parametrize(
    ("edit", "message"),
    [
        (NoteEdit(add_people=("佐藤",), remove_people=(" 佐藤 ",)), "人 佐藤 を足しつつ外すことはできません"),
        (NoteEdit(add_tasks=(2,), remove_tasks=(2,)), "タスク 2 を足しつつ外すことはできません"),
        (NoteEdit(add_labels=("a",), remove_labels=("a",)), "ラベル a を足しつつ外すことはできません"),
        (NoteEdit(add_links=(Link("https://a"),), remove_links=("https://a",)), "リンク https://a を足しつつ外すことはできません"),
        (NoteEdit(title=""), "タイトルが空です"),
        (NoteEdit(add_people=("a,b",)), "人の名前に「,」は入れられません: a,b"),
    ],
)
def test_edit_note_refuses_contradicting_or_invalid_values(
    data: Path, now: datetime, edited: int, edit: NoteEdit, message: str
) -> None:
    """An item both added and removed, or an invalid value, is an error and nothing is written."""
    before = note_path(data, edited).read_bytes()

    with pytest.raises(WorqueueError, match=f"^{message}$"):
        edit_note(data, edited, edit, now)
    assert note_path(data, edited).read_bytes() == before


@pytest.mark.parametrize(
    "edit",
    [
        NoteEdit(bucket="a", clear_bucket=True),
        NoteEdit(remove_people=("a",), clear_people=True),
        NoteEdit(tasks=(1,), add_tasks=(2,)),
    ],
)
def test_edit_note_refuses_options_a_caller_must_not_combine(data: Path, now: datetime, edited: int, edit: NoteEdit) -> None:
    """Exclusive options are a programming error."""
    with pytest.raises(ValueError, match="cannot set"):
        edit_note(data, edited, edit, now)


def test_edit_note_refuses_a_missing_note_and_a_stale_version(data: Path, now: datetime, edited: int) -> None:
    """A note without a file, or one changed after it was read, is not written."""
    with pytest.raises(WorqueueError, match="^メモ 9 がありません$"):
        edit_note(data, 9, NoteEdit(title="x"), now)
    path = note_path(data, edited)
    read = file_version(path)
    edit_note(data, edited, NoteEdit(title="別の画面"), now)

    with pytest.raises(StaleError):
        edit_note(data, edited, NoteEdit(title="古い画面"), now, expected=(FileVersion(path, read),))
    assert read_note(data, edited).title == "別の画面"


def test_delete_note_removes_only_its_file_in_one_commit(
    data: Path, now: datetime, git: Git, image_contents: dict[str, bytes]
) -> None:
    """The images of its body and ``next_note_id`` stay; the commit names the note."""
    images = (NewImage("1", image_contents["png"]),)
    note_id = note(data, now, title="図のメモ", body="![図](pending-image:1)", images=images)
    count = commit_count(git, data)

    deleted = delete_note(data, note_id)

    assert deleted.title == "図のメモ"
    assert not note_path(data, note_id).exists()
    assert (data / "images" / "20261124T091000.png").is_file()
    assert (data / "next_note_id").read_text(encoding="utf-8") == "2\n"
    assert commit_count(git, data) == count + 1
    assert git(data, "log", "-1", "--format=%s") == f"note delete {note_id}: 図のメモ\n"
    assert git(data, "show", "--name-status", "--format=", "HEAD") == f"D\tnotes/{note_id}.md\n"
    assert git(data, "status", "--porcelain") == ""


def test_delete_note_refuses_a_missing_note_and_a_stale_version(data: Path, now: datetime) -> None:
    """A note without a file, or one changed after it was read, is not deleted."""
    with pytest.raises(WorqueueError, match="^メモ 1 がありません$"):
        delete_note(data, 1)
    note_id = note(data, now)
    path = note_path(data, note_id)
    read = file_version(path)
    edit_note(data, note_id, NoteEdit(title="別の画面"), now)

    with pytest.raises(StaleError):
        delete_note(data, note_id, expected=(FileVersion(path, read),))
    assert path.is_file()
