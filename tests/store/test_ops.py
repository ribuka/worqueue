"""Tests of the operations on data/: locking, writing, and committing."""

import inspect
from collections.abc import Callable
from dataclasses import replace
from datetime import date, datetime
from pathlib import Path

import pytest
from filelock import FileLock

from worqueue.store.errors import StaleError, WorqueueError
from worqueue.store.lock import write_lock
from worqueue.store.note import read_note
from worqueue.store.note_ops import NewNote, NoteEdit, add_note, edit_note
from worqueue.store.ops import (
    MoveTarget,
    NewTask,
    TaskEdit,
    add_task,
    checked_filter,
    close_task,
    dependency_tasks,
    edit_task,
    graph_tasks,
    list_closed,
    list_queue,
    log_task,
    move_task,
    show_task,
)
from worqueue.store.queue import read_queue, write_queue
from worqueue.store.task import read_task, write_task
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


@pytest.mark.real_git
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


@pytest.mark.real_git
def test_add_task_stops_before_writing_without_git(
    data: Path, monkeypatch: pytest.MonkeyPatch, now: datetime
) -> None:
    """``add_task`` stops before writing without git."""
    monkeypatch.setenv("PATH", "")

    with pytest.raises(WorqueueError, match="git が見つかりません"):
        add(data, now)

    assert not data.exists()


@pytest.mark.real_git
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


@pytest.mark.parametrize(
    ("typed", "matching"),
    [(" 案件X ", ["案件X"]), ("None", [None]), ("none", ["none"])],
    ids=["name", "no-bucket", "lowercase-none"],
)
def test_checked_filter_narrows_by_the_bucket(data: Path, now: datetime, typed: str, matching: list) -> None:
    """A bucket is matched exactly; the text ``None`` matches the tasks without a bucket."""
    for bucket in ("案件X", "none", None, "案件Y"):
        add(data, now, bucket=bucket)
    condition = checked_filter(bucket=typed)

    assert [task.bucket for task in list_queue(data) if condition.matches(task)] == matching


def test_checked_filter_ands_the_bucket_with_the_other_parts(data: Path, now: datetime) -> None:
    """The bucket narrows together with the other parts of the condition."""
    add(data, now, bucket="案件X", assignee="佐藤")
    add(data, now, bucket="案件X")
    add(data, now, assignee="佐藤")
    condition = checked_filter(bucket="案件X", assignee="佐藤")

    assert [task.id for task in list_queue(data) if condition.matches(task)] == [1]


def test_checked_filter_rejects_an_empty_bucket() -> None:
    """A bucket that is empty after stripping is an error."""
    with pytest.raises(WorqueueError, match="^バケットが空です$"):
        checked_filter(bucket=" ")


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
        TaskEdit(bucket="案件X", clear_bucket=True),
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
        "bucket",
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


def test_edit_task_sets_changes_and_clears_the_bucket(data: Path, now: datetime) -> None:
    """The bucket is checked, and its change is written with ``None`` for no bucket."""
    task_id = add(data, now)

    set_bucket = edit_task(data, task_id, TaskEdit(bucket=" 案件X "), None, now)
    changed = edit_task(data, task_id, TaskEdit(bucket="案件Y"), None, now)
    cleared = edit_task(data, task_id, TaskEdit(clear_bucket=True), None, now)

    assert (set_bucket.changed, set_bucket.description) == (("bucket",), "バケット None → 案件X")
    assert changed.description == "バケット 案件X → 案件Y"
    assert (cleared.task.bucket, cleared.description) == (None, "バケット 案件Y → None")
    assert read_task(data, task_id).bucket is None


def test_edit_task_rejects_an_invalid_bucket_without_writing(data: Path, now: datetime) -> None:
    """A bucket ``check_bucket`` refuses is an error before anything is read or written."""
    task_id = add(data, now)
    before = read_task(data, task_id)

    with pytest.raises(WorqueueError, match="^バケットを「None」にはできません: None$"):
        edit_task(data, task_id, TaskEdit(bucket="None"), None, now)
    assert read_task(data, task_id) == before


def test_add_task_checks_the_bucket(data: Path, now: datetime) -> None:
    """``add_task`` writes the bucket stripped, and refuses one ``check_bucket`` refuses."""
    task, _ = add_task(data, NewTask(title="タスク", kind="implement", bucket=" 案件X "), now)

    assert read_task(data, task.id).bucket == "案件X"
    with pytest.raises(WorqueueError, match="^バケットに「,」は入れられません: a,b$"):
        add_task(data, NewTask(title="タスク", kind="implement", bucket="a,b"), now)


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


def test_add_task_from_a_note_adds_it_to_the_note_in_one_commit(data: Path, now: datetime, git: Git) -> None:
    """The task's ID goes to the end of the note's tasks (an archived note too), named in the history, in one commit."""
    other = add(data, now)
    note = add_note(data, NewNote(title="定例", tasks=(other,)), now)
    edit_note(data, note.id, NoteEdit(archived=True), now)
    count = commit_count(git, data)

    task, _ = add_task(data, NewTask(title="宿題", kind="implement", note=note.id), now)

    assert task.markdown.endswith(f"## 履歴\n\n- {now.strftime('%Y-%m-%d %H:%M')} 作成（メモ {note.id} をもとに）\n")
    assert read_note(data, note.id).tasks == (other, task.id)
    assert commit_count(git, data) == count + 1
    assert git(data, "log", "-1", "--format=%s") == f"add {task.id}: 宿題\n"
    assert sorted(git(data, "show", "--name-only", "--format=", "HEAD").split()) == [
        "next_id",
        f"notes/{note.id}.md",
        "queue.md",
        f"tasks/{task.id}.md",
    ]


def test_add_task_rejects_a_missing_note_without_writing(data: Path, now: datetime) -> None:
    """``add_task`` rejects ``note`` naming no note, and writes nothing."""
    with pytest.raises(WorqueueError, match="^メモ 5 がありません$"):
        add(data, now, note=5)

    assert not (data / "tasks").exists()


def test_add_task_refuses_both_a_task_and_a_note_to_base_on(data: Path, now: datetime) -> None:
    """``based_on`` and ``note`` are exclusive."""
    with pytest.raises(ValueError, match="based_on and note"):
        add(data, now, based_on=1, note=1)
