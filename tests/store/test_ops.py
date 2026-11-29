"""Tests of the operations on data/: locking, writing, and committing."""

import inspect
import re
from collections.abc import Callable
from dataclasses import replace
from datetime import date, datetime
from pathlib import Path

import pytest
from filelock import FileLock

from worqueue.store.errors import LabelExistsError, StaleError, WorqueueError
from worqueue.store.labels import LabelSettings
from worqueue.store.lock import write_lock
from worqueue.store.ops import (
    Label,
    LabelEdit,
    MoveTarget,
    NewTask,
    TaskEdit,
    add_task,
    checked_filter,
    close_task,
    delete_label,
    dependency_tasks,
    edit_label,
    edit_task,
    existing_label,
    graph_tasks,
    list_closed,
    list_labels,
    list_queue,
    log_task,
    move_task,
    rename_label,
    show_label,
    show_task,
)
from worqueue.store.queue import read_queue, write_queue
from worqueue.store.task import Link, read_task, write_task
from worqueue.store.versions import FileVersion, file_version

Git = Callable[..., str]


def add(data: Path, now: datetime, title: str = "タスク", **fields: object) -> int:
    """Create a task with ``add_task`` and return its ID."""
    task, _ = add_task(data, replace(NewTask(title=title, kind="implement"), **fields), now)
    return task.id


def commit_count(git: Git, repo: Path) -> int:
    """Return the number of commits on HEAD."""
    return int(git(repo, "rev-list", "--count", "HEAD"))


def test_add_task_makes_data_a_repository_inside_another_repository(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, now: datetime, git: Git
) -> None:
    """``add_task`` makes data a repository inside another repository."""
    outer = tmp_path / "outer"
    outer.mkdir()
    git(outer, "init", "-q", "-b", "main")
    git(outer, "commit", "-q", "--allow-empty", "-m", "outer")
    data = outer / "data"

    add(data, now)

    assert (data / ".git").is_dir()
    assert (data / ".gitignore").read_bytes() == b".lock\n"
    assert commit_count(git, outer) == 1
    assert git(outer, "status", "--porcelain") == "?? data/\n"
    assert git(data, "status", "--porcelain") == ""
    assert git(data, "ls-files").split() == [".gitignore", "next_id", "queue.md", "tasks/1.md"]


def test_add_task_commits_only_the_files_it_wrote(data: Path, now: datetime, git: Git) -> None:
    """``add_task`` commits only the files it wrote."""
    add(data, now, "1 つ目")
    edited = data / "tasks" / "1.md"
    edited.write_bytes(edited.read_bytes() + "- 手で足した行\n".encode())

    add(data, now, "2 つ目")

    changed = git(data, "show", "--name-only", "--format=", "HEAD").split()
    assert sorted(changed) == ["next_id", "queue.md", "tasks/2.md"]
    assert git(data, "log", "-1", "--format=%s") == "add 2: 2 つ目\n"
    assert git(data, "status", "--porcelain") == " M tasks/1.md\n"


def test_add_task_does_not_reuse_a_deleted_id(data: Path, now: datetime) -> None:
    """``add_task`` does not reuse a deleted id."""
    add(data, now)
    add(data, now)
    # Deleting a task by hand means deleting its file and its line in queue.md;
    # a queued ID without a file is an error for every operation that reads the queue.
    (data / "tasks" / "2.md").unlink()
    write_queue(data, [1])

    assert add(data, now) == 3


def test_add_task_without_next_id_follows_the_task_files(data: Path, now: datetime) -> None:
    """``add_task`` without ``next_id`` follows the task files."""
    add(data, now)
    add(data, now)
    (data / "next_id").unlink()

    assert add(data, now) == 3
    assert (data / "next_id").read_text(encoding="utf-8") == "4\n"


def test_add_task_appends_to_the_queue_and_reports_the_shown_position(data: Path, now: datetime) -> None:
    """``add_task`` appends to the queue and reports the shown position."""
    add(data, now)
    add(data, now)
    done = data / "tasks" / "1.md"
    done.write_text(done.read_text(encoding="utf-8").replace("status: todo", "status: done"), encoding="utf-8")

    task, position = add_task(data, NewTask(title="3 つ目", kind="manage", depends_on=(1, 2, 1)), now)

    assert read_queue(data) == [1, 2, 3]
    assert position == 2
    assert task.depends_on == (1, 2)


def test_add_task_waits_for_the_lock_and_writes_nothing_on_timeout(data: Path, now: datetime) -> None:
    """``add_task`` waits for the lock and writes nothing on timeout."""
    add(data, now)
    with FileLock(data / ".lock"), pytest.raises(WorqueueError, match="ロック"):
        add_task(data, NewTask(title="待つ", kind="manage"), now, lock_timeout=0.1)

    assert sorted(p.name for p in (data / "tasks").iterdir()) == ["1.md"]
    assert read_queue(data) == [1]


def test_the_lock_waits_ten_seconds_by_default() -> None:
    """The lock waits ten seconds by default."""
    assert inspect.signature(add_task).parameters["lock_timeout"].default == 10
    assert inspect.signature(write_lock).parameters["timeout"].default == 10


def test_add_task_rejects_a_missing_dependency_without_writing(data: Path, now: datetime) -> None:
    """``add_task`` rejects a missing dependency without writing."""
    with pytest.raises(WorqueueError, match="タスク 99 がありません"):
        add(data, now, depends_on=(99,))

    assert not (data / "tasks").exists()
    assert not (data / ".git").exists()


@pytest.mark.parametrize(
    ("fields", "message"),
    [
        ({"title": "  "}, "タイトルが空です"),
        ({"title": "1 行目\n2 行目"}, "タイトルに改行"),
        ({"assignee": ""}, "担当が空です"),
        ({"kind": "other"}, "種別"),
        ({"status": "done"}, "状態"),
        ({"status": "canceled"}, "状態"),
    ],
)
def test_add_task_rejects_bad_fields_without_writing(
    data: Path, now: datetime, fields: dict[str, str], message: str
) -> None:
    """``add_task`` rejects bad fields without writing."""
    with pytest.raises(WorqueueError, match=message):
        add(data, now, **fields)

    assert not data.exists()


@pytest.fixture
def no_global_committer(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Leave git without a committer unless a repository's local settings give one."""
    (tmp_path / "gitconfig").write_text("[user]\n\tuseConfigOnly = true\n", encoding="utf-8")
    for role in ("AUTHOR", "COMMITTER"):
        monkeypatch.delenv(f"GIT_{role}_NAME")
        monkeypatch.delenv(f"GIT_{role}_EMAIL")


def set_local_committer(git: Git, repo: Path) -> None:
    """Set the committer in a repository's local settings."""
    git(repo, "config", "user.name", "Local")
    git(repo, "config", "user.email", "local@example.com")


def test_add_task_stops_before_writing_when_git_has_no_committer(
    data: Path, now: datetime, no_global_committer: None
) -> None:
    """``add_task`` stops before writing when git has no committer."""
    with pytest.raises(WorqueueError, match="コミットする人"):
        add(data, now)

    assert not data.exists()


@pytest.mark.parametrize("data_exists", [False, True])
def test_add_task_ignores_the_committer_of_a_repository_around_a_new_data(
    tmp_path: Path, now: datetime, git: Git, no_global_committer: None, data_exists: bool
) -> None:
    """``add_task`` ignores the committer of a repository around a new data/, which it would not inherit."""
    outer = tmp_path / "outer"
    outer.mkdir()
    git(outer, "init", "-q", "-b", "main")
    set_local_committer(git, outer)
    data = outer / "data"
    if data_exists:
        data.mkdir()

    with pytest.raises(WorqueueError, match="コミットする人"):
        add(data, now)

    assert not (data / "tasks").exists()
    assert not (data / ".git").exists()


def test_add_task_uses_the_committer_of_the_data_repository(
    data: Path, now: datetime, git: Git, no_global_committer: None
) -> None:
    """``add_task`` uses the committer set in the data/ repository's local settings."""
    data.mkdir()
    git(data, "init", "-q", "-b", "main")
    set_local_committer(git, data)

    add(data, now)

    assert git(data, "log", "--format=%cn") == "Local\n"


def test_add_task_stops_before_writing_without_git(
    data: Path, monkeypatch: pytest.MonkeyPatch, now: datetime
) -> None:
    """``add_task`` stops before writing without git."""
    monkeypatch.setenv("PATH", "")

    with pytest.raises(WorqueueError, match="git が見つかりません"):
        add(data, now)

    assert not data.exists()


def test_add_task_keeps_the_files_when_the_commit_fails(data: Path, now: datetime) -> None:
    """``add_task`` keeps the files when the commit fails."""
    add(data, now)
    hook = data / ".git" / "hooks" / "pre-commit"
    hook.write_text("#!/bin/sh\nexit 1\n", encoding="utf-8")
    hook.chmod(0o755)

    with pytest.raises(WorqueueError, match="ファイルは書きましたが、data/ の git にコミットできませんでした"):
        add(data, now, "2 つ目")

    assert (data / "tasks" / "2.md").is_file()
    assert read_queue(data) == [1, 2]


def test_list_queue_reads_without_creating_data(data: Path) -> None:
    """``list_queue`` reads without creating data."""
    assert list_queue(data) == []
    assert not data.exists()


def test_list_queue_reports_a_queued_task_without_a_file(data: Path, now: datetime) -> None:
    """``list_queue`` reports a queued task without a file."""
    add(data, now)
    (data / "tasks" / "1.md").unlink()

    with pytest.raises(WorqueueError, match="タスク 1 のファイルがありません"):
        list_queue(data)


def mark_done_by_hand(data: Path, task_id: int, status: str = "done") -> None:
    """Set a task's status to a closed one in its file, leaving it in ``queue.md``."""
    write_task(data, replace(read_task(data, task_id), status=status))


def test_list_queue_leaves_out_closed_tasks_left_in_queue_md(data: Path, now: datetime) -> None:
    """``list_queue`` leaves out ``done`` and ``canceled`` tasks left in ``queue.md``."""
    for _ in range(3):
        add(data, now)
    mark_done_by_hand(data, 1)
    mark_done_by_hand(data, 3, "canceled")

    assert [task.id for task in list_queue(data)] == [2]
    assert read_queue(data) == [1, 2, 3]


def test_list_closed_reads_without_creating_data(data: Path) -> None:
    """``list_closed`` reads without creating data."""
    assert list_closed(data) == []
    assert not data.exists()


def test_list_closed_returns_the_closed_tasks_the_largest_id_first(data: Path, now: datetime) -> None:
    """``list_closed`` returns done and canceled tasks in or out of the queue, the largest ID first, and no others."""
    for title in ["一", "二", "三", "四", "五", "六"]:
        add(data, now, title)
    close_task(data, 1, "done", None, now)
    close_task(data, 4, "canceled", None, now)
    mark_done_by_hand(data, 2)
    mark_done_by_hand(data, 6, "canceled")
    write_queue(data, [2, 3, 6])  # 5 is left out of the queue without being closed

    assert [(task.id, task.status) for task in list_closed(data)] == [
        (6, "canceled"),
        (4, "canceled"),
        (2, "done"),
        (1, "done"),
    ]
    assert read_queue(data) == [2, 3, 6]


def test_close_task_rejects_a_status_that_is_not_closed_without_writing(data: Path, now: datetime, git: Git) -> None:
    """``close_task`` takes only ``done`` and ``canceled``, with a ``WorqueueError`` (the API sends the value)."""
    add(data, now)

    with pytest.raises(WorqueueError, match="閉じる状態は done, canceled のどれかにしてください: todo"):
        close_task(data, 1, "todo", None, now)

    assert read_task(data, 1).status == "todo"
    assert commit_count(git, data) == 1


@pytest.mark.parametrize("status", ["todo", "doing", "waiting", "done", "canceled"])
def test_checked_filter_takes_every_status(status: str) -> None:
    """``checked_filter`` takes the closed statuses too."""
    assert checked_filter(status=status).status == status


def test_checked_filter_rejects_an_unknown_status() -> None:
    """``checked_filter`` names the five statuses for one that is none of them."""
    with pytest.raises(WorqueueError, match="状態は todo, doing, waiting, done, canceled のどれかにしてください: x"):
        checked_filter(status="x")


@pytest.mark.parametrize(
    "operation",
    [
        lambda data, now: move_task(data, 1, MoveTarget("bottom"), "理由", now, lock_timeout=0.1),
        lambda data, now: close_task(data, 1, "done", "理由", now, lock_timeout=0.1),
        lambda data, now: log_task(data, 1, "内容", now, lock_timeout=0.1),
        lambda data, now: edit_task(data, 1, TaskEdit(status="doing"), "理由", now, lock_timeout=0.1),
    ],
    ids=["move", "close", "log", "edit"],
)
def test_writing_operations_write_nothing_without_the_lock(
    data: Path, now: datetime, git: Git, operation: Callable[[Path, datetime], object]
) -> None:
    """Writing operations write nothing without the lock."""
    add(data, now)
    add(data, now)
    files = {p.name: p.read_bytes() for p in (data / "tasks").iterdir()}
    queue = (data / "queue.md").read_bytes()

    with FileLock(data / ".lock"), pytest.raises(WorqueueError, match="ロック"):
        operation(data, now)

    assert {p.name: p.read_bytes() for p in (data / "tasks").iterdir()} == files
    assert (data / "queue.md").read_bytes() == queue
    assert commit_count(git, data) == 2


def test_writing_operations_default_to_the_ten_second_lock() -> None:
    """Writing operations default to the ten-second lock."""
    for operation in (move_task, close_task, log_task, edit_task):
        assert inspect.signature(operation).parameters["lock_timeout"].default == 10


def test_show_task_has_no_position_for_a_done_task_or_one_out_of_the_queue(data: Path, now: datetime) -> None:
    """``show_task`` has no position for a done task or one out of the queue."""
    for _ in range(3):
        add(data, now)
    mark_done_by_hand(data, 1)
    write_queue(data, [1, 2])

    assert [show_task(data, task_id)[1] for task_id in (1, 2, 3)] == [None, 1, None]


def test_dependency_tasks_keeps_the_order_and_has_none_for_a_missing_file(data: Path, now: datetime) -> None:
    """``dependency_tasks`` follows ``depends_on`` and gives None for a dependency without a file."""
    for _ in range(3):
        add(data, now)
    mark_done_by_hand(data, 2)
    (data / "tasks" / "3.md").unlink()
    task = replace(read_task(data, 1), depends_on=(2, 3))

    found = dependency_tasks(data, task)

    assert [(i, None if t is None else t.status) for i, t in found] == [(2, "done"), (3, None)]


def test_dependency_tasks_names_a_malformed_file(data: Path, now: datetime) -> None:
    """A malformed dependency file is an error naming it."""
    for _ in range(2):
        add(data, now)
    (data / "tasks" / "2.md").write_text("broken", encoding="utf-8")
    task = replace(read_task(data, 1), depends_on=(2,))

    with pytest.raises(WorqueueError, match="tasks/2.md"):
        dependency_tasks(data, task)


def test_graph_tasks_reads_without_creating_data(data: Path) -> None:
    """``graph_tasks`` reads without creating data."""
    assert graph_tasks(data) == ([], [], [])
    assert not data.exists()


def test_graph_tasks_adds_the_direct_dependencies_out_of_the_queue_once(data: Path, now: datetime) -> None:
    """The dependencies out of the queue come once, the smallest ID first, without their own dependencies."""
    for _ in range(6):
        add(data, now)
    depends = {6: (3, 1, 9), 4: (3, 1), 3: (5,)}
    for task_id, depends_on in depends.items():
        write_task(data, replace(read_task(data, task_id), depends_on=depends_on))
    mark_done_by_hand(data, 1)
    write_queue(data, [6, 1, 4, 2])  # 3 and 5 are out of queue.md; 9 has no file

    queue, outside, missing = graph_tasks(data)

    assert [task.id for task in queue] == [6, 4, 2]
    assert [task.id for task in outside] == [1, 3]
    assert missing == [9]


@pytest.mark.parametrize(
    ("task_id", "target", "positions", "queue"),
    [
        (4, MoveTarget("top"), (3, 1), [4, 1, 2, 3, 5]),
        (1, MoveTarget("bottom"), (1, 4), [2, 3, 4, 5, 1]),
        (1, MoveTarget("to", 2), (1, 2), [2, 3, 1, 4, 5]),
        (5, MoveTarget("before", 3), (4, 2), [1, 2, 5, 3, 4]),
        (1, MoveTarget("after", 3), (1, 2), [2, 3, 1, 4, 5]),
    ],
    ids=["top", "bottom", "to", "before", "after"],
)
def test_move_task_counts_positions_without_done_tasks_and_keeps_their_lines(
    data: Path,
    now: datetime,
    task_id: int,
    target: MoveTarget,
    positions: tuple[int, int],
    queue: list[int],
) -> None:
    """``move_task`` counts positions without done tasks and keeps their lines."""
    for _ in range(5):
        add(data, now)
    mark_done_by_hand(data, 2)

    _, start, end = move_task(data, task_id, target, None, now)

    assert (start, end) == positions
    assert read_queue(data) == queue
    assert [t.id for t in list_queue(data)] == [i for i in queue if i != 2]


def test_move_task_to_the_same_position_writes_and_commits_nothing(data: Path, now: datetime, git: Git) -> None:
    """``move_task`` to the same position writes and commits nothing."""
    add(data, now)
    add(data, now)
    before = (data / "tasks" / "2.md").read_bytes()

    task, start, end = move_task(data, 2, MoveTarget("bottom"), "理由", now)

    assert (task.id, start, end) == (2, 2, 2)
    assert (data / "tasks" / "2.md").read_bytes() == before
    assert read_queue(data) == [1, 2]
    assert commit_count(git, data) == 2
    assert git(data, "status", "--porcelain") == ""


@pytest.mark.parametrize(
    ("edit", "depends_on"),
    [
        (TaskEdit(add_depends_on=(4, 2, 4)), (2, 3, 4)),
        (TaskEdit(remove_depends_on=(3, 4)), (2,)),
        (TaskEdit(clear_depends_on=True), ()),
        (TaskEdit(clear_depends_on=True, add_depends_on=(4, 2)), (4, 2)),
        (TaskEdit(remove_depends_on=(2,), add_depends_on=(4,)), (3, 4)),
        (TaskEdit(depends_on=(4, 3)), (3, 4)),
        (TaskEdit(depends_on=()), ()),
    ],
    ids=[
        "add-keeps-order-and-skips-present",
        "remove-ignores-absent",
        "clear",
        "clear-and-add-replaces",
        "remove-then-add",
        "whole-list-keeps-then-adds",
        "whole-list-empty",
    ],
)
def test_edit_task_changes_the_dependencies_in_order(
    data: Path, now: datetime, edit: TaskEdit, depends_on: tuple[int, ...]
) -> None:
    """``edit_task`` clears, removes, then adds dependencies, keeping the order."""
    for _ in range(4):
        add(data, now)
    add(data, now, depends_on=(2, 3))

    result = edit_task(data, 5, edit, None, now)

    assert result.task.depends_on == depends_on
    assert read_task(data, 5).depends_on == depends_on
    assert result.changed == ("depends_on",)


def test_edit_task_follows_dependencies_past_a_missing_file(data: Path, now: datetime) -> None:
    """A dependency without a file is a dead end for the cycle check, and can be removed."""
    add(data, now)
    add(data, now)
    add(data, now, depends_on=(1,))
    write_task(data, replace(read_task(data, 2), depends_on=(9,)))
    (data / "tasks" / "1.md").unlink()
    write_queue(data, [2, 3])

    result = edit_task(data, 3, TaskEdit(add_depends_on=(2,), remove_depends_on=(1,)), None, now)

    assert result.task.depends_on == (2,)


def test_edit_task_checks_only_the_new_ids_of_a_whole_dependency_list(data: Path, now: datetime) -> None:
    """With ``depends_on``, a kept dependency without a file stays, and a new missing one is refused."""
    add(data, now)
    add(data, now)
    add(data, now, depends_on=(1,))
    (data / "tasks" / "1.md").unlink()
    write_queue(data, [2, 3])

    assert edit_task(data, 3, TaskEdit(depends_on=(1, 2)), None, now).task.depends_on == (1, 2)
    with pytest.raises(WorqueueError, match="タスク 9 がありません"):
        edit_task(data, 3, TaskEdit(depends_on=(1, 2, 9)), None, now)


@pytest.mark.parametrize("closed", ["done", "canceled"])
def test_edit_task_keeps_a_closed_task_out_of_the_queue_unless_reopened(
    data: Path, now: datetime, git: Git, closed: str
) -> None:
    """Editing a closed task's other fields leaves the queue; changing its status appends it."""
    add(data, now)
    add(data, now)
    close_task(data, 1, closed, None, now)

    result = edit_task(data, 1, TaskEdit(title="新しいタイトル"), None, now)

    assert (result.task.status, result.position, result.changed) == (closed, None, ("title",))
    assert read_queue(data) == [2]

    result = edit_task(data, 1, TaskEdit(status="waiting"), None, now)

    assert (result.task.status, result.position, result.changed) == ("waiting", 2, ("status",))
    assert result.description == f"状態 {closed} → waiting"
    assert read_queue(data) == [2, 1]
    assert sorted(git(data, "show", "--name-only", "--format=", "HEAD").split()) == ["queue.md", "tasks/1.md"]


def test_edit_task_reopens_a_done_task_left_in_the_queue_where_it_is(data: Path, now: datetime) -> None:
    """A done task left in ``queue.md`` by hand comes back at its line."""
    for _ in range(3):
        add(data, now)
    mark_done_by_hand(data, 2)
    queue = (data / "queue.md").read_bytes()

    assert edit_task(data, 2, TaskEdit(status="todo"), None, now).position == 2
    assert (data / "queue.md").read_bytes() == queue


@pytest.mark.parametrize(
    "edit",
    [
        TaskEdit(due=date(2026, 12, 1), clear_due=True),
        TaskEdit(remove_depends_on=(1,), clear_depends_on=True),
        TaskEdit(depends_on=(1,), add_depends_on=(2,)),
        TaskEdit(depends_on=(), clear_depends_on=True),
        TaskEdit(remove_labels=("バグ",), clear_labels=True),
        TaskEdit(labels=("バグ",), add_labels=("調査",)),
        TaskEdit(labels=(), remove_labels=("バグ",)),
        TaskEdit(labels=(), clear_labels=True),
    ],
    ids=[
        "due",
        "depends_on",
        "whole-list-and-add",
        "whole-list-and-clear",
        "labels",
        "whole-labels-and-add",
        "whole-labels-and-remove",
        "whole-labels-and-clear",
    ],
)
def test_edit_task_rejects_contradicting_options(data: Path, now: datetime, edit: TaskEdit) -> None:
    """``edit_task`` rejects setting and clearing the same field as a caller's error."""
    add(data, now)

    with pytest.raises(ValueError, match="^cannot set "):
        edit_task(data, 1, edit, None, now)


@pytest.mark.parametrize("status", ["done", "canceled"])
def test_edit_task_rejects_a_closed_status(data: Path, now: datetime, status: str) -> None:
    """``edit_task`` leaves closing a task to ``close_task``."""
    add(data, now)

    with pytest.raises(WorqueueError, match=f"状態は todo, doing, waiting のどれかにしてください: {status}"):
        edit_task(data, 1, TaskEdit(status=status), None, now)



def task_version(data: Path, task_id: int) -> FileVersion:
    """Return the current version of a task's file."""
    path = data / "tasks" / f"{task_id}.md"
    return FileVersion(path, file_version(path))


def queue_version(data: Path) -> FileVersion:
    """Return the current version of ``queue.md``."""
    return FileVersion(data / "queue.md", file_version(data / "queue.md"))


def change_task(data: Path, now: datetime) -> None:
    """Change task 1's file, as another writer would."""
    edit_task(data, 1, TaskEdit(title="別の人が変えた"), None, now)


def change_queue(data: Path, now: datetime) -> None:
    """Change ``queue.md``, as another writer would."""
    move_task(data, 2, MoveTarget("top"), None, now)


VERSIONED_OPERATIONS = [
    pytest.param(
        lambda data, now, expected: edit_task(data, 1, TaskEdit(status="doing"), None, now, expected=expected),
        lambda data: task_version(data, 1),
        change_task,
        id="edit",
    ),
    pytest.param(
        lambda data, now, expected: log_task(data, 1, "内容", now, expected=expected),
        lambda data: task_version(data, 1),
        change_task,
        id="log",
    ),
    pytest.param(
        lambda data, now, expected: close_task(data, 1, "done", None, now, expected=expected),
        lambda data: task_version(data, 1),
        change_task,
        id="close",
    ),
    pytest.param(
        lambda data, now, expected: move_task(data, 1, MoveTarget("bottom"), None, now, expected=expected),
        queue_version,
        change_queue,
        id="move",
    ),
]


@pytest.mark.parametrize(("operation", "version_of", "change"), VERSIONED_OPERATIONS)
def test_writing_operations_refuse_a_stale_version_without_writing(
    data: Path,
    now: datetime,
    git: Git,
    operation: Callable[..., object],
    version_of: Callable[[Path], FileVersion],
    change: Callable[[Path, datetime], None],
) -> None:
    """A version read before the file changed makes the operation write nothing."""
    add(data, now)
    add(data, now)
    stale = version_of(data)
    change(data, now)
    files = {p.name: p.read_bytes() for p in (data / "tasks").iterdir()}
    queue = (data / "queue.md").read_bytes()
    commits = commit_count(git, data)

    with pytest.raises(StaleError, match="変わりました"):
        operation(data, now, (stale,))

    assert {p.name: p.read_bytes() for p in (data / "tasks").iterdir()} == files
    assert (data / "queue.md").read_bytes() == queue
    assert commit_count(git, data) == commits


@pytest.mark.parametrize(("operation", "version_of", "change"), VERSIONED_OPERATIONS)
def test_writing_operations_write_with_the_current_version(
    data: Path,
    now: datetime,
    git: Git,
    operation: Callable[..., object],
    version_of: Callable[[Path], FileVersion],
    change: Callable[[Path, datetime], None],
) -> None:
    """The current version lets the operation write and commit as without one."""
    add(data, now)
    add(data, now)

    operation(data, now, (version_of(data),))

    assert commit_count(git, data) == 3


def test_add_task_based_on_a_closed_task_names_it_in_the_history(data: Path, now: datetime) -> None:
    """A task made from another (closed or not) writes ``作成（<ID> をもとに）`` as its only history entry."""
    source = add(data, now, body="手順")
    close_task(data, source, "done", None, now)

    task, _ = add_task(data, NewTask(title="次", kind="implement", based_on=source), now)

    assert task.markdown.endswith(f"## 履歴\n\n- {now.strftime('%Y-%m-%d %H:%M')} 作成（{source} をもとに）\n")


def test_add_task_rejects_a_missing_task_to_base_on_without_writing(data: Path, now: datetime) -> None:
    """``add_task`` rejects ``based_on`` naming no task, and writes nothing."""
    with pytest.raises(WorqueueError, match="タスク 99 がありません"):
        add(data, now, based_on=99)

    assert not (data / "tasks").exists()


def test_edit_label_writes_labels_yml_in_one_commit_without_touching_tasks(data: Path, now: datetime, git: Git) -> None:
    """Changing a label's links writes only ``labels.yml`` and commits it; the label needs no task."""
    add(data, now, labels=("バグ",))
    before = (data / "tasks" / "1.md").read_text(encoding="utf-8")

    settings, changed = edit_label(data, " バグ ", LabelEdit(add_links=(Link(" https://a ", "一覧"), Link("C:\\x"))))
    edit_label(data, "設計", LabelEdit(add_links=(Link("C:\\design"),)))

    assert (settings, changed) == (LabelSettings((Link("https://a", "一覧"), Link("C:\\x"))), ("links",))
    assert git(data, "log", "-2", "--format=%s") == "label 設計: リンクを変更\nlabel バグ: リンクを変更\n"
    assert git(data, "show", "--name-only", "--format=", "HEAD").split() == ["labels.yml"]
    assert (data / "tasks" / "1.md").read_text(encoding="utf-8") == before


def test_edit_label_changing_nothing_writes_nothing(data: Path, now: datetime, git: Git) -> None:
    """Adding a link that is already there as it is, removing one that is not, or the same color commits nothing."""
    edit_label(data, "バグ", LabelEdit(add_links=(Link("https://a", "一覧"),), color="#d73a4a"))
    count = commit_count(git, data)

    assert edit_label(data, "バグ", LabelEdit(add_links=(Link("https://a", "一覧"),), color="#D73A4A")) == (
        LabelSettings((Link("https://a", "一覧"),), "#d73a4a"),
        (),
    )
    assert edit_label(data, "調査", LabelEdit(remove_links=("https://b",), clear_color=True)) == (LabelSettings(), ())
    assert commit_count(git, data) == count
    assert not (data / "labels.yml").read_text(encoding="utf-8").count("調査")


@pytest.mark.parametrize(
    ("change", "expected"),
    [
        (LabelEdit(add_links=(Link("https://a", "新しい名前"),)), (Link("https://a", "新しい名前"), Link("C:\\x"))),
        (LabelEdit(remove_links=("https://a",)), (Link("C:\\x"),)),
        (LabelEdit(clear_links=True, add_links=(Link("https://b"),)), (Link("https://b"),)),
        (LabelEdit(links=(Link("https://b"), Link("C:\\x", "x"), Link("https://a"))), (Link("https://a"), Link("C:\\x", "x"), Link("https://b"))),
    ],
    ids=["retitle", "remove", "replace", "whole"],
)  # fmt: skip
def test_edit_label_changes_the_links_as_wq_edit_does(data: Path, change: LabelEdit, expected: tuple) -> None:
    """The links change as a task's links do: a location added again takes the new name where it is."""
    edit_label(data, "バグ", LabelEdit(add_links=(Link("https://a", "一覧"), Link("C:\\x"))))

    assert edit_label(data, "バグ", change) == (LabelSettings(expected), ("links",))
    assert list_labels(data) == [Label("バグ", 0, expected, None)]


def test_edit_label_sets_and_takes_out_the_color_with_the_links_in_one_commit(data: Path, git: Git) -> None:
    """A color is written in lower case with the links in one commit; taking it out keeps the links."""
    settings, changed = edit_label(data, "バグ", LabelEdit(add_links=(Link("https://a"),), color="#0E8A16"))

    assert (settings, changed) == (LabelSettings((Link("https://a"),), "#0e8a16"), ("links", "color"))
    assert git(data, "log", "-1", "--format=%s") == "label バグ: リンクを変更、色を変更\n"

    assert edit_label(data, "バグ", LabelEdit(color="#d73a4a")) == (LabelSettings((Link("https://a"),), "#d73a4a"), ("color",))
    assert git(data, "log", "-1", "--format=%s") == "label バグ: 色を変更\n"
    assert edit_label(data, "バグ", LabelEdit(clear_color=True)) == (LabelSettings((Link("https://a"),)), ("color",))
    assert (data / "labels.yml").read_text(encoding="utf-8") == "バグ:\n  links:\n  - {url: 'https://a'}\n"


def test_edit_label_removing_the_last_link_takes_the_label_out(data: Path, git: Git) -> None:
    """A label whose last link is removed leaves ``labels.yml``, which is ``{}`` when no label is left."""
    edit_label(data, "バグ", LabelEdit(add_links=(Link("https://a"),)))

    edit_label(data, "バグ", LabelEdit(clear_links=True))

    assert (data / "labels.yml").read_text(encoding="utf-8") == "{}\n"
    assert git(data, "status", "--porcelain") == ""


def test_edit_label_keeps_a_label_with_only_a_color(data: Path) -> None:
    """A label without links but with a color stays in ``labels.yml``, without a ``links`` key."""
    edit_label(data, "バグ", LabelEdit(add_links=(Link("https://a"),), color="#d73a4a"))

    edit_label(data, "バグ", LabelEdit(clear_links=True))

    assert (data / "labels.yml").read_text(encoding="utf-8") == "バグ: {color: '#d73a4a'}\n"
    assert show_label(data, "バグ") == Label("バグ", 0, (), "#d73a4a")


@pytest.mark.parametrize(
    ("name", "change", "message"),
    [
        ("a,b", LabelEdit(add_links=(Link("https://a"),)), "ラベルに「,」は入れられません: a,b"),
        ("バグ", LabelEdit(add_links=(Link("relative"),)), "リンクは http(s):// の URL か絶対パスにしてください: relative"),
        ("バグ", LabelEdit(remove_links=("relative",)), "リンクは http(s):// の URL か絶対パスにしてください: relative"),
        ("バグ", LabelEdit(add_links=(Link("https://a"),), remove_links=(" https://a",)), "リンク https://a を足しつつ外すことはできません"),
        ("バグ", LabelEdit(color="red"), "色は #rrggbb の形にしてください: red"),
        ("バグ", LabelEdit(color="#fff"), "色は #rrggbb の形にしてください: #fff"),
    ],
    ids=["name", "add", "remove", "both", "color-name", "short-color"],
)  # fmt: skip
def test_edit_label_refuses_invalid_input_writing_nothing(data: Path, name: str, change: LabelEdit, message: str) -> None:
    """An invalid name, link, or color, or a location both added and removed, is an error before anything is written."""
    with pytest.raises(WorqueueError, match=f"^{re.escape(message)}$"):
        edit_label(data, name, change)

    assert not data.exists()


def test_edit_label_refuses_a_stale_labels_yml(data: Path, git: Git) -> None:
    """A ``labels.yml`` changed after the caller read it is ``StaleError``, and nothing is written."""
    edit_label(data, "バグ", LabelEdit(add_links=(Link("https://a"),)))
    path = data / "labels.yml"
    read = file_version(path)
    edit_label(data, "設計", LabelEdit(add_links=(Link("https://b"),)))
    count = commit_count(git, data)

    with pytest.raises(StaleError, match=r"^labels\.yml は画面を読み込んだ後に変わりました"):
        edit_label(data, "バグ", LabelEdit(links=()), expected=(FileVersion(path, read),))

    assert commit_count(git, data) == count


def test_edit_label_refuses_contradicting_options(data: Path) -> None:
    """Removing and clearing, the whole list with another option, or a color and none is a caller's mistake."""
    with pytest.raises(ValueError, match="remove_links and clear_links"):
        edit_label(data, "バグ", LabelEdit(remove_links=("https://a",), clear_links=True))
    with pytest.raises(ValueError, match="links with another links option"):
        edit_label(data, "バグ", LabelEdit(links=(), clear_links=True))
    with pytest.raises(ValueError, match="color and clear_color"):
        edit_label(data, "バグ", LabelEdit(color="#d73a4a", clear_color=True))


def test_list_labels_has_the_labels_of_tasks_and_of_labels_yml(data: Path, now: datetime) -> None:
    """Labels only in ``labels.yml`` have a count of 0; all are in the order of the names."""
    add(data, now, labels=("バグ", "調査"))
    add(data, now, labels=("バグ",))
    edit_label(data, "設計", LabelEdit(add_links=(Link("C:\\design"),)))
    edit_label(data, "バグ", LabelEdit(add_links=(Link("https://a"),)))
    edit_label(data, "色", LabelEdit(color="#d73a4a"))

    assert list_labels(data) == [
        Label("バグ", 2, (Link("https://a"),), None),
        Label("色", 0, (), "#d73a4a"),
        Label("設計", 0, (Link("C:\\design"),), None),
        Label("調査", 1, (), None),
    ]
    assert list_labels(data)[0].summary() == {
        "name": "バグ",
        "count": 2,
        "links": [{"url": "https://a", "title": None}],
        "color": None,
    }


def test_show_label_has_any_name_even_one_nowhere(data: Path, now: datetime) -> None:
    """``show_label`` counts the tasks with the name and reads its links and color; an unknown name has 0 and none."""
    add(data, now, labels=("バグ",))
    edit_label(data, "バグ", LabelEdit(add_links=(Link("https://a"),), color="#d73a4a"))

    assert show_label(data, " バグ ") == Label("バグ", 1, (Link("https://a"),), "#d73a4a")
    assert show_label(data, "無い") == Label("無い", 0, (), None)
    with pytest.raises(WorqueueError, match="^ラベルが空です$"):
        show_label(data, " ")


def test_existing_label_refuses_a_name_nowhere(data: Path, now: datetime) -> None:
    """``existing_label`` is ``show_label`` for a label a task has or ``labels.yml`` holds, an error otherwise."""
    add(data, now, labels=("バグ",))
    edit_label(data, "設計", LabelEdit(color="#d73a4a"))

    assert existing_label(data, " バグ ") == Label("バグ", 1, (), None)
    assert existing_label(data, "設計") == Label("設計", 0, (), "#d73a4a")
    with pytest.raises(WorqueueError, match="^ラベル 無い がありません$"):
        existing_label(data, "無い")


@pytest.fixture
def bug_tasks(data: Path, now: datetime) -> tuple[int, int, int]:
    """Make an open task 1 and a closed task 2 with ``Bug`` (2 also ``調査``), a task 3 without, and a link of ``Bug``."""
    first = add(data, now, labels=("設計", "Bug", "調査"))
    second = add(data, now, labels=("Bug",))
    close_task(data, second, "done", None, now)
    third = add(data, now, labels=("調査",))
    edit_label(data, "Bug", LabelEdit(add_links=(Link("https://example.com/bugs", "一覧"),)))
    return first, second, third


def test_rename_label_renames_it_on_every_task_and_in_labels_yml_in_one_commit(
    data: Path, git: Git, bug_tasks: tuple[int, int, int]
) -> None:
    """Every task with the label (closed ones too) has the new name in its place, without a history entry."""
    first, second, third = bug_tasks
    before = {task_id: read_task(data, task_id).markdown for task_id in bug_tasks}
    count = commit_count(git, data)

    assert rename_label(data, " Bug ", " バグ ", merge=False) == ([first, second], False)

    assert read_task(data, first).labels == ("設計", "バグ", "調査")
    assert read_task(data, second).labels == ("バグ",)
    assert {task_id: read_task(data, task_id).markdown for task_id in bug_tasks} == before
    assert show_label(data, "バグ") == Label("バグ", 2, (Link("https://example.com/bugs", "一覧"),), None)
    assert "Bug" not in (data / "labels.yml").read_text(encoding="utf-8")
    assert commit_count(git, data) == count + 1
    assert git(data, "log", "-1", "--format=%s") == "label rename Bug → バグ\n"
    assert sorted(git(data, "show", "--name-only", "--format=", "HEAD").split()) == [
        "labels.yml",
        f"tasks/{first}.md",
        f"tasks/{second}.md",
    ]
    assert git(data, "status", "--porcelain") == ""
    assert read_task(data, third).labels == ("調査",)


def test_rename_label_only_on_tasks_leaves_labels_yml_alone(data: Path, git: Git, bug_tasks: tuple[int, int, int]) -> None:
    """A label only on tasks renames them; ``labels.yml``, which does not hold it, is not written."""
    first, second, third = bug_tasks

    assert rename_label(data, "調査", "investigation", merge=False) == ([first, third], False)

    assert git(data, "show", "--name-only", "--format=", "HEAD").split() == [f"tasks/{first}.md", f"tasks/{third}.md"]
    assert read_task(data, first).labels == ("設計", "Bug", "investigation")
    assert read_task(data, second).labels == ("Bug",)


def test_rename_label_to_the_same_name_writes_nothing(data: Path, git: Git, bug_tasks: tuple[int, int, int]) -> None:
    """The same name (after stripping) does nothing."""
    count = commit_count(git, data)

    assert rename_label(data, "Bug", " Bug ", merge=False) == ([], False)

    assert commit_count(git, data) == count


@pytest.fixture
def two_bugs(data: Path, now: datetime) -> int:
    """Make ``bug`` (link A, no color) and ``バグ`` (link B, ``#d73a4a``) and a task with ``バグ`` then ``bug``."""
    edit_label(data, "bug", LabelEdit(add_links=(Link("https://a", "A"), Link("https://b", "B 古い"))))
    edit_label(data, "バグ", LabelEdit(add_links=(Link("https://b", "B"),), color="#d73a4a"))
    return add(data, now, labels=("バグ", "調査", "bug"))


def test_rename_label_refuses_an_existing_name_without_merge(data: Path, git: Git, two_bugs: int) -> None:
    """A new name that is a label (of a task or of ``labels.yml``) is ``LabelExistsError`` without ``merge``."""
    count = commit_count(git, data)
    text = (data / "labels.yml").read_text(encoding="utf-8")

    with pytest.raises(LabelExistsError, match="^ラベル バグ はもうあります$"):
        rename_label(data, "bug", "バグ", merge=False)
    with pytest.raises(LabelExistsError, match="^ラベル 調査 はもうあります$"):
        rename_label(data, "bug", "調査", merge=False)

    assert commit_count(git, data) == count
    assert (data / "labels.yml").read_text(encoding="utf-8") == text
    assert read_task(data, two_bugs).labels == ("バグ", "調査", "bug")


def test_rename_label_with_merge_makes_one_label(data: Path, git: Git, two_bugs: int) -> None:
    """Merging keeps one ``バグ`` where it is, its links then those of ``bug`` it lacks, and its color."""
    assert rename_label(data, "bug", "バグ", merge=True) == ([two_bugs], True)

    assert read_task(data, two_bugs).labels == ("バグ", "調査")
    assert show_label(data, "バグ") == Label("バグ", 1, (Link("https://b", "B"), Link("https://a", "A")), "#d73a4a")
    assert "bug" not in (data / "labels.yml").read_text(encoding="utf-8")
    assert git(data, "log", "-1", "--format=%s") == "label merge bug → バグ\n"


def test_rename_label_merging_into_a_label_without_a_color_takes_the_old_color(data: Path, now: datetime) -> None:
    """When the label merged into has no color, the merged label's color is kept."""
    edit_label(data, "bug", LabelEdit(color="#0e8a16"))
    add(data, now, labels=("バグ",))

    rename_label(data, "bug", "バグ", merge=True)

    assert show_label(data, "バグ") == Label("バグ", 1, (), "#0e8a16")


def test_rename_label_with_merge_to_a_new_name_is_a_rename(data: Path, git: Git, bug_tasks: tuple[int, int, int]) -> None:
    """``merge`` with a name that is not a label renames, with the commit of a rename."""
    assert rename_label(data, "Bug", "バグ", merge=True) == ([bug_tasks[0], bug_tasks[1]], False)

    assert git(data, "log", "-1", "--format=%s") == "label rename Bug → バグ\n"


@pytest.mark.parametrize(
    ("old", "new", "message"),
    [("無い", "バグ", "ラベル 無い がありません"), ("Bug", "a,b", "ラベルに「,」は入れられません: a,b"), (" ", "バグ", "ラベルが空です")],
    ids=["missing", "invalid-new", "empty-old"],
)
def test_rename_label_refuses_a_missing_label_or_an_invalid_name(
    data: Path, git: Git, bug_tasks: tuple[int, int, int], old: str, new: str, message: str
) -> None:
    """A label that no task has and ``labels.yml`` does not hold, or an invalid name, writes nothing."""
    count = commit_count(git, data)

    with pytest.raises(WorqueueError, match=f"^{re.escape(message)}$"):
        rename_label(data, old, new, merge=False)

    assert commit_count(git, data) == count


def test_rename_label_refuses_a_stale_labels_yml(data: Path, git: Git, bug_tasks: tuple[int, int, int]) -> None:
    """A ``labels.yml`` changed after the caller read it is ``StaleError``, and nothing is written."""
    path = data / "labels.yml"
    read = file_version(path)
    edit_label(data, "設計", LabelEdit(color="#d73a4a"))
    count = commit_count(git, data)

    with pytest.raises(StaleError):
        rename_label(data, "Bug", "バグ", merge=False, expected=(FileVersion(path, read),))

    assert commit_count(git, data) == count
    assert read_task(data, bug_tasks[0]).labels == ("設計", "Bug", "調査")


def test_delete_label_takes_it_off_every_task_and_out_of_labels_yml_in_one_commit(
    data: Path, git: Git, bug_tasks: tuple[int, int, int]
) -> None:
    """Every task with the label (closed ones too) loses it without a history entry, and ``labels.yml`` loses it."""
    first, second, _ = bug_tasks
    before = {task_id: read_task(data, task_id).markdown for task_id in bug_tasks}
    count = commit_count(git, data)

    assert delete_label(data, " Bug ") == [first, second]

    assert read_task(data, first).labels == ("設計", "調査")
    assert read_task(data, second).labels == ()
    assert {task_id: read_task(data, task_id).markdown for task_id in bug_tasks} == before
    assert (data / "labels.yml").read_text(encoding="utf-8") == "{}\n"
    assert commit_count(git, data) == count + 1
    assert git(data, "log", "-1", "--format=%s") == "label delete Bug\n"
    assert [label.name for label in list_labels(data)] == ["設計", "調査"]


def test_delete_label_of_labels_yml_only_writes_only_it(data: Path, git: Git) -> None:
    """A label that no task has, only in ``labels.yml``, is taken out of it alone."""
    edit_label(data, "色", LabelEdit(color="#d73a4a"))

    assert delete_label(data, "色") == []

    assert git(data, "show", "--name-only", "--format=", "HEAD").split() == ["labels.yml"]
    assert list_labels(data) == []


def test_delete_label_refuses_a_missing_label(data: Path, git: Git, bug_tasks: tuple[int, int, int]) -> None:
    """A label that no task has and ``labels.yml`` does not hold is an error, and nothing is written."""
    count = commit_count(git, data)

    with pytest.raises(WorqueueError, match="^ラベル 無い がありません$"):
        delete_label(data, "無い")

    assert commit_count(git, data) == count


def test_delete_label_refuses_a_stale_labels_yml(data: Path, git: Git, bug_tasks: tuple[int, int, int]) -> None:
    """A ``labels.yml`` changed after the caller read it is ``StaleError``, and nothing is written."""
    path = data / "labels.yml"
    read = file_version(path)
    edit_label(data, "設計", LabelEdit(color="#d73a4a"))

    with pytest.raises(StaleError):
        delete_label(data, "Bug", expected=(FileVersion(path, read),))

    assert read_task(data, bug_tasks[0]).labels == ("設計", "Bug", "調査")
