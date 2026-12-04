"""Tests of the operations on the buckets of data/: reading, renaming, and committing."""

import re
from collections.abc import Callable
from dataclasses import replace
from datetime import datetime
from pathlib import Path

import pytest

from worqueue.store.bucket_ops import Bucket, list_buckets, rename_bucket, show_bucket
from worqueue.store.errors import BucketExistsError, WorqueueError
from worqueue.store.note import read_note
from worqueue.store.note_ops import NewNote, NoteEdit, add_note, edit_note
from worqueue.store.ops import NewTask, add_task, close_task
from worqueue.store.task import read_task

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
    assert list_buckets(data) == [Bucket("案件X", 2, 0), Bucket("案件Y", 1, 0)]
    assert [bucket.summary() for bucket in list_buckets(data)] == [
        {"name": "案件X", "count": 2, "note_count": 0},
        {"name": "案件Y", "count": 1, "note_count": 0},
    ]


def test_list_buckets_reads_without_creating_data(data: Path) -> None:
    """Without data/, there are no buckets and nothing is created."""
    assert list_buckets(data) == []
    assert not data.exists()


def test_show_bucket_counts_a_name_no_task_has_as_zero(data: Path, bucket_tasks: tuple[int, int, int, int]) -> None:
    """``show_bucket`` strips the name, and a name no task has is a bucket with a count of 0."""
    assert show_bucket(data, " 案件X ") == Bucket("案件X", 2, 0)
    assert show_bucket(data, "無い") == Bucket("無い", 0, 0)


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

    assert list_buckets(data) == [Bucket("案件Y", 3, 0)]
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

    assert list_buckets(data) == [Bucket("案件X", 1, 1), Bucket("案件Y", 0, 1)]
    assert show_bucket(data, "案件Y").summary() == {"name": "案件Y", "count": 0, "note_count": 1}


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
