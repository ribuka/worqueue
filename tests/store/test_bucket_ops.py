"""Tests of the operations on the buckets of data/: reading, editing the links, renaming, and committing."""

import re
from collections.abc import Callable
from dataclasses import replace
from datetime import datetime
from pathlib import Path

import pytest

from worqueue.store.bucket_ops import (
    Bucket,
    BucketEdit,
    edit_bucket,
    list_buckets,
    rename_bucket,
    show_bucket,
)
from worqueue.store.errors import BucketExistsError, StaleError, WorqueueError
from worqueue.store.note import read_note
from worqueue.store.note_ops import NewNote, NoteEdit, add_note, edit_note
from worqueue.store.ops import NewTask, add_task, close_task
from worqueue.store.task import Link, read_task
from worqueue.store.versions import FileVersion, file_version

Git = Callable[..., str]


def add(data: Path, now: datetime, title: str = "タスク", **fields: object) -> int:
    """Create a task with ``add_task`` and return its ID."""
    task, _ = add_task(data, replace(NewTask(title=title, kind="implement"), **fields), now)
    return task.id


def commit_count(git: Git, repo: Path) -> int:
    """Return the number of commits on HEAD."""
    return int(git(repo, "rev-list", "--count", "HEAD"))


@pytest.fixture
def bucket_tasks(data: Path, now: datetime) -> tuple[int, int, int, int]:
    """Create four tasks: 1 in 案件X, 2 in 案件X and done, 3 in 案件Y, and 4 without a bucket."""
    first = add(data, now, bucket="案件X")
    second = add(data, now, bucket="案件X")
    close_task(data, second, "done", None, now)
    third = add(data, now, bucket="案件Y")
    fourth = add(data, now)
    return first, second, third, fourth


def test_list_buckets_counts_every_task_by_name_without_the_tasks_lacking_one(
    data: Path, bucket_tasks: tuple[int, int, int, int]
) -> None:
    """Closed tasks are counted, names come in the order of the strings, and no bucket is not a bucket."""
    assert list_buckets(data) == [Bucket("案件X", 2, 0, ()), Bucket("案件Y", 1, 0, ())]
    assert [bucket.summary() for bucket in list_buckets(data)] == [
        {"name": "案件X", "count": 2, "note_count": 0, "links": []},
        {"name": "案件Y", "count": 1, "note_count": 0, "links": []},
    ]


def test_list_buckets_reads_without_creating_data(data: Path) -> None:
    """Without data/, there are no buckets and nothing is created."""
    assert list_buckets(data) == []
    assert not data.exists()


def test_show_bucket_counts_a_name_no_task_has_as_zero(data: Path, bucket_tasks: tuple[int, int, int, int]) -> None:
    """``show_bucket`` strips the name, and a name no task has is a bucket with a count of 0."""
    assert show_bucket(data, " 案件X ") == Bucket("案件X", 2, 0, ())
    assert show_bucket(data, "無い") == Bucket("無い", 0, 0, ())


def test_rename_bucket_renames_it_on_every_task_in_one_commit(
    data: Path, git: Git, bucket_tasks: tuple[int, int, int, int]
) -> None:
    """Every task with the bucket (closed ones too) gets the new name, without a history entry."""
    first, second, _, _ = bucket_tasks
    before = {task_id: read_task(data, task_id).markdown for task_id in bucket_tasks}
    count = commit_count(git, data)

    assert rename_bucket(data, " 案件X ", " 案件Z ", merge=False) == ([first, second], [], False)

    assert [read_task(data, task_id).bucket for task_id in bucket_tasks] == ["案件Z", "案件Z", "案件Y", None]
    assert {task_id: read_task(data, task_id).markdown for task_id in bucket_tasks} == before
    assert commit_count(git, data) == count + 1
    assert git(data, "log", "-1", "--format=%s") == "bucket rename 案件X → 案件Z\n"
    assert sorted(git(data, "show", "--name-only", "--format=", "HEAD").split()) == [
        f"tasks/{first}.md",
        f"tasks/{second}.md",
    ]
    assert git(data, "status", "--porcelain") == ""


def test_rename_bucket_to_an_existing_name_without_merge_writes_nothing(
    data: Path, git: Git, bucket_tasks: tuple[int, int, int, int]
) -> None:
    """A new name that a task has is ``BucketExistsError`` without ``merge``, and nothing is written."""
    count = commit_count(git, data)

    with pytest.raises(BucketExistsError, match="^バケット 案件Y はもうあります$"):
        rename_bucket(data, "案件X", "案件Y", merge=False)

    assert commit_count(git, data) == count
    assert read_task(data, bucket_tasks[0]).bucket == "案件X"


def test_rename_bucket_with_merge_makes_one_bucket(data: Path, git: Git, bucket_tasks: tuple[int, int, int, int]) -> None:
    """Merging moves the tasks of the old bucket into the existing one, with the commit of a merge."""
    first, second, _, _ = bucket_tasks

    assert rename_bucket(data, "案件X", "案件Y", merge=True) == ([first, second], [], True)

    assert list_buckets(data) == [Bucket("案件Y", 3, 0, ())]
    assert git(data, "log", "-1", "--format=%s") == "bucket merge 案件X → 案件Y\n"


def test_rename_bucket_with_merge_to_a_new_name_is_a_rename(
    data: Path, git: Git, bucket_tasks: tuple[int, int, int, int]
) -> None:
    """``merge`` with a name no task has renames, with the commit of a rename."""
    assert rename_bucket(data, "案件Y", "案件Z", merge=True) == ([bucket_tasks[2]], [], False)

    assert git(data, "log", "-1", "--format=%s") == "bucket rename 案件Y → 案件Z\n"


def test_rename_bucket_to_the_same_name_writes_nothing(
    data: Path, git: Git, bucket_tasks: tuple[int, int, int, int]
) -> None:
    """The same name (after stripping) changes no task and makes no commit."""
    count = commit_count(git, data)

    assert rename_bucket(data, "案件X", " 案件X ", merge=False) == ([], [], False)

    assert commit_count(git, data) == count


@pytest.mark.parametrize(
    ("old", "new", "message"),
    [("無い", "案件Z", "バケット 無い がありません"), ("案件X", "None", "バケットを「None」にはできません: None"),
     (" ", "案件Z", "バケットが空です")],
    ids=["missing", "invalid-new", "empty-old"],
)  # fmt: skip
def test_rename_bucket_refuses_a_missing_bucket_or_an_invalid_name(
    data: Path, git: Git, bucket_tasks: tuple[int, int, int, int], old: str, new: str, message: str
) -> None:
    """A bucket that no task has, or an invalid name, writes nothing."""
    count = commit_count(git, data)

    with pytest.raises(WorqueueError, match=f"^{re.escape(message)}$"):
        rename_bucket(data, old, new, merge=False)

    assert commit_count(git, data) == count


def add_note_with(data: Path, now: datetime, **fields: object) -> int:
    """Create a note with ``add_note`` and return its ID."""
    return add_note(data, replace(NewNote(title="メモ"), **fields), now).id


def test_buckets_count_the_notes_apart_and_include_names_only_notes_have(data: Path, now: datetime) -> None:
    """``note_count`` counts the notes (archived ones too); a name only notes have is a bucket."""
    add(data, now, bucket="案件X")
    add_note_with(data, now, bucket="案件X")
    archived = add_note_with(data, now, bucket="案件Y")
    edit_note(data, archived, NoteEdit(archived=True), now)
    add_note_with(data, now)

    assert list_buckets(data) == [Bucket("案件X", 1, 1, ()), Bucket("案件Y", 0, 1, ())]
    assert show_bucket(data, "案件Y").summary() == {"name": "案件Y", "count": 0, "note_count": 1, "links": []}


def test_rename_bucket_renames_it_on_the_notes_too_in_one_commit(data: Path, now: datetime, git: Git) -> None:
    """A name only notes have can be renamed; a name only notes have is already a bucket."""
    task = add(data, now, bucket="案件X")
    note = add_note_with(data, now, bucket="案件X")
    only_note = add_note_with(data, now, bucket="案件Y")
    count = commit_count(git, data)

    with pytest.raises(BucketExistsError, match="バケット 案件Y はもうあります"):
        rename_bucket(data, "案件X", "案件Y", merge=False)
    assert rename_bucket(data, "案件X", "案件Y", merge=True) == ([task], [note], True)

    assert [read_note(data, i).bucket for i in (note, only_note)] == ["案件Y", "案件Y"]
    assert commit_count(git, data) == count + 1
    assert sorted(git(data, "show", "--name-only", "--format=", "HEAD").split()) == [f"notes/{note}.md", f"tasks/{task}.md"]
    assert rename_bucket(data, "案件Y", "案件Z", merge=False) == ([task], [note, only_note], False)


def buckets_text(data: Path) -> str:
    """Return the text of ``buckets.yml``."""
    return (data / "buckets.yml").read_text(encoding="utf-8")


def test_edit_bucket_writes_buckets_yml_in_one_commit_without_touching_tasks(data: Path, now: datetime, git: Git) -> None:
    """Changing a bucket's links writes only ``buckets.yml`` and commits it; the bucket needs no task."""
    add(data, now, bucket="案件X")
    before = (data / "tasks" / "1.md").read_text(encoding="utf-8")

    result = edit_bucket(data, " 案件X ", BucketEdit(add_links=(Link(" https://a ", "ポータル"), Link("C:\\x"))))
    edit_bucket(data, "案件Y", BucketEdit(add_links=(Link("C:\\y"),)))

    assert result == ((Link("https://a", "ポータル"), Link("C:\\x")), True)
    assert git(data, "log", "-2", "--format=%s") == "bucket 案件Y: リンクを変更\nbucket 案件X: リンクを変更\n"
    assert git(data, "show", "--name-only", "--format=", "HEAD").split() == ["buckets.yml"]
    assert (data / "tasks" / "1.md").read_text(encoding="utf-8") == before
    assert git(data, "status", "--porcelain") == ""


def test_edit_bucket_changing_nothing_writes_nothing(data: Path, git: Git) -> None:
    """Adding a link that is already there as it is, or removing one that is not, commits nothing."""
    edit_bucket(data, "案件X", BucketEdit(add_links=(Link("https://a", "ポータル"),)))
    count = commit_count(git, data)

    assert edit_bucket(data, "案件X", BucketEdit(add_links=(Link("https://a", "ポータル"),))) == (
        (Link("https://a", "ポータル"),),
        False,
    )
    assert edit_bucket(data, "案件Y", BucketEdit(remove_links=("https://b",))) == ((), False)
    assert commit_count(git, data) == count
    assert "案件Y" not in buckets_text(data)


@pytest.mark.parametrize(
    ("change", "expected"),
    [
        (BucketEdit(add_links=(Link("https://a", "新しい名前"),)), (Link("https://a", "新しい名前"), Link("C:\\x"))),
        (BucketEdit(remove_links=("https://a",)), (Link("C:\\x"),)),
        (BucketEdit(clear_links=True, add_links=(Link("https://b"),)), (Link("https://b"),)),
        (BucketEdit(links=(Link("https://b"), Link("C:\\x", "x"), Link("https://a"))), (Link("https://a"), Link("C:\\x", "x"), Link("https://b"))),
    ],
    ids=["retitle", "remove", "replace", "whole"],
)  # fmt: skip
def test_edit_bucket_changes_the_links_as_wq_label_edit_does(data: Path, change: BucketEdit, expected: tuple) -> None:
    """The links change as a label's links do: a location added again takes the new name where it is."""
    edit_bucket(data, "案件X", BucketEdit(add_links=(Link("https://a", "ポータル"), Link("C:\\x"))))

    assert edit_bucket(data, "案件X", change) == (expected, True)
    assert list_buckets(data) == [Bucket("案件X", 0, 0, expected)]


def test_edit_bucket_clearing_the_last_link_takes_the_bucket_out(data: Path, git: Git) -> None:
    """A bucket whose links are cleared leaves ``buckets.yml``, which is ``{}`` when no bucket is left, and the list."""
    edit_bucket(data, "案件X", BucketEdit(add_links=(Link("https://a"),)))

    assert edit_bucket(data, "案件X", BucketEdit(clear_links=True)) == ((), True)

    assert buckets_text(data) == "{}\n"
    assert list_buckets(data) == []
    assert git(data, "status", "--porcelain") == ""


@pytest.mark.parametrize(
    ("name", "change", "message"),
    [
        ("a,b", BucketEdit(add_links=(Link("https://a"),)), "バケットに「,」は入れられません: a,b"),
        ("None", BucketEdit(add_links=(Link("https://a"),)), "バケットを「None」にはできません: None"),
        ("案件X", BucketEdit(add_links=(Link("relative"),)), "リンクは http(s):// の URL か絶対パスにしてください: relative"),
        ("案件X", BucketEdit(remove_links=("relative",)), "リンクは http(s):// の URL か絶対パスにしてください: relative"),
        ("案件X", BucketEdit(add_links=(Link("https://a"),), remove_links=(" https://a",)), "リンク https://a を足しつつ外すことはできません"),
    ],
    ids=["name", "none", "add", "remove", "both"],
)  # fmt: skip
def test_edit_bucket_refuses_invalid_input_writing_nothing(data: Path, name: str, change: BucketEdit, message: str) -> None:
    """An invalid name or link, or a location both added and removed, is an error before anything is written."""
    with pytest.raises(WorqueueError, match=f"^{re.escape(message)}$"):
        edit_bucket(data, name, change)

    assert not data.exists()


def test_edit_bucket_refuses_a_stale_buckets_yml(data: Path, git: Git) -> None:
    """A ``buckets.yml`` changed after the caller read it is ``StaleError``, and nothing is written."""
    edit_bucket(data, "案件X", BucketEdit(add_links=(Link("https://a"),)))
    path = data / "buckets.yml"
    read = file_version(path)
    edit_bucket(data, "案件Y", BucketEdit(add_links=(Link("https://b"),)))
    count = commit_count(git, data)
    text = buckets_text(data)

    with pytest.raises(StaleError, match=r"^buckets\.yml は画面を読み込んだ後に変わりました"):
        edit_bucket(data, "案件X", BucketEdit(links=()), expected=(FileVersion(path, read),))

    assert commit_count(git, data) == count
    assert buckets_text(data) == text


def test_edit_bucket_refuses_contradicting_options(data: Path) -> None:
    """Removing and clearing, or the whole list with another option, is a caller's mistake."""
    with pytest.raises(ValueError, match="remove_links and clear_links"):
        edit_bucket(data, "案件X", BucketEdit(remove_links=("https://a",), clear_links=True))
    with pytest.raises(ValueError, match="links with another links option"):
        edit_bucket(data, "案件X", BucketEdit(links=(), clear_links=True))


def test_a_bucket_only_buckets_yml_holds_is_listed_shown_and_renamed(data: Path, now: datetime, git: Git) -> None:
    """A bucket no task or note has, with links, has counts of 0; renaming it moves its key in ``buckets.yml``."""
    add(data, now, bucket="案件Y")
    links = (Link("https://a", "ポータル"),)
    edit_bucket(data, "案件X", BucketEdit(add_links=links))

    assert list_buckets(data) == [Bucket("案件X", 0, 0, links), Bucket("案件Y", 1, 0, ())]
    assert show_bucket(data, "案件X").summary() == {
        "name": "案件X",
        "count": 0,
        "note_count": 0,
        "links": [{"url": "https://a", "title": "ポータル"}],
    }

    with pytest.raises(BucketExistsError, match="^バケット 案件X はもうあります$"):
        rename_bucket(data, "案件Y", "案件X", merge=False)
    assert rename_bucket(data, "案件X", "案件Z", merge=False) == ([], [], False)

    assert buckets_text(data) == "案件Z:\n  links:\n  - {url: 'https://a', title: ポータル}\n"
    assert git(data, "log", "-1", "--format=%s") == "bucket rename 案件X → 案件Z\n"
    assert git(data, "show", "--name-only", "--format=", "HEAD").split() == ["buckets.yml"]


def test_rename_bucket_moves_its_links_with_the_tasks_and_notes_in_one_commit(data: Path, now: datetime, git: Git) -> None:
    """The links of the old name move to the new one, in the same commit as the tasks and the notes."""
    task = add(data, now, bucket="案件X")
    note = add_note_with(data, now, bucket="案件X")
    edit_bucket(data, "案件X", BucketEdit(add_links=(Link("https://a"),)))
    edit_bucket(data, "チーム", BucketEdit(add_links=(Link("C:\\team"),)))
    count = commit_count(git, data)

    assert rename_bucket(data, "案件X", "案件Z", merge=False) == ([task], [note], False)

    assert show_bucket(data, "案件Z") == Bucket("案件Z", 1, 1, (Link("https://a"),))
    assert show_bucket(data, "案件X") == Bucket("案件X", 0, 0, ())
    assert buckets_text(data) == "チーム:\n  links:\n  - {url: 'C:\\team'}\n案件Z:\n  links:\n  - {url: 'https://a'}\n"
    assert commit_count(git, data) == count + 1
    assert sorted(git(data, "show", "--name-only", "--format=", "HEAD").split()) == [
        "buckets.yml",
        f"notes/{note}.md",
        f"tasks/{task}.md",
    ]
    assert git(data, "status", "--porcelain") == ""


def test_rename_bucket_with_merge_puts_the_new_links_first_then_the_old_ones_it_lacks(
    data: Path, now: datetime, git: Git
) -> None:
    """Merging keeps the links of the new name, then those of the old name whose location it lacks."""
    task = add(data, now, bucket="案件X")
    add(data, now, bucket="案件Y")
    edit_bucket(data, "案件X", BucketEdit(add_links=(Link("https://a", "A"), Link("https://shared", "古い"))))
    edit_bucket(data, "案件Y", BucketEdit(add_links=(Link("https://shared", "新しい"), Link("https://b", "B"))))

    assert rename_bucket(data, "案件X", "案件Y", merge=True) == ([task], [], True)

    assert list_buckets(data) == [
        Bucket("案件Y", 2, 0, (Link("https://shared", "新しい"), Link("https://b", "B"), Link("https://a", "A")))
    ]
    assert "案件X" not in buckets_text(data)
    assert git(data, "log", "-1", "--format=%s") == "bucket merge 案件X → 案件Y\n"
    assert sorted(git(data, "show", "--name-only", "--format=", "HEAD").split()) == ["buckets.yml", f"tasks/{task}.md"]
