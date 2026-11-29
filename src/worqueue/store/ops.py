"""Operations on data/: tasks (add, list, show, log, close, move, edit, ...) and labels (list, show, edit, rename, delete).

The task ones are add, list(_closed), show, dependency_tasks, suggest, graph, log,
close, move, and edit; the label ones list_labels, show_label, existing_label,
edit_label (links and color), rename_label, and delete_label.
Writing ones lock, read, write, and commit as one step. ``TaskFilter`` is the
condition that ``wq list`` and the closed tasks of the Web UI narrow tasks by.
"""

from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import date, datetime
from pathlib import Path
from typing import Literal

from worqueue.store.config import load_config
from worqueue.store.errors import LabelExistsError, WorqueueError
from worqueue.store.ids import next_id, write_next_id
from worqueue.store.labels import LabelSettings, check_color, read_labels, write_labels
from worqueue.store.lock import LOCK_TIMEOUT_SECONDS, write_lock
from worqueue.store.queue import read_queue, write_queue
from worqueue.store.repo import check_git, commit, ensure_repo
from worqueue.store.suggest import Suggestion, judge_queue
from worqueue.store.task import (
    CLOSED_STATUSES,
    HISTORY_HEADING,
    KINDS,
    MY_ASSIGNEE,
    OPEN_STATUSES,
    STATUSES,
    Link,
    Task,
    append_history,
    body_of,
    check_label,
    check_link,
    checked_labels,
    checked_links,
    history_line,
    initial_markdown,
    read_task,
    replace_body,
    task_ids,
    task_path,
    write_task,
)
from worqueue.store.versions import FileVersion, check_versions


@dataclass(frozen=True)
class NewTask:
    """What the caller gives to create a task.

    Attributes
    ----------
    title : str
        One-line name. Surrounding whitespace is removed.
    kind : str
        ``manage`` or ``implement``.
    assignee : str
        ``me`` or a member's name.
    due : date or None
        Due date.
    depends_on : tuple of int
        IDs of existing tasks this task waits for. Duplicates keep the first.
    labels : tuple of str
        Label names, checked as ``check_label`` does. Duplicates keep the first.
    links : tuple of Link
        Links, checked as ``check_link`` does. A repeated location keeps the first.
    status : str
        Initial status, one of ``OPEN_STATUSES`` (a closed one would not be in the queue).
    body : str
        Description. Empty for none.
    based_on : int or None
        ID of an existing task (open or closed) this task is made from, for the
        history entry ``作成（<ID> をもとに）``. None for a task made from scratch.
    """

    title: str
    kind: str
    assignee: str = MY_ASSIGNEE
    due: date | None = None
    depends_on: tuple[int, ...] = ()
    labels: tuple[str, ...] = ()
    links: tuple[Link, ...] = ()
    status: str = "todo"
    body: str = ""
    based_on: int | None = None


def add_task(
    data: Path, new: NewTask, now: datetime, lock_timeout: float = LOCK_TIMEOUT_SECONDS
) -> tuple[Task, int]:
    """Create a task at the end of the queue and commit it.

    Parameters
    ----------
    data : Path
        The data/ directory. Created, and made a git repository, if needed.
    new : NewTask
        The task to create.
    now : datetime
        Creation time.
    lock_timeout : float
        Seconds to wait for the write lock.

    Returns
    -------
    tuple of (Task, int)
        The task created and its position among the tasks ``list_queue`` returns.

    Raises
    ------
    WorqueueError
        If the title, a label, or a link is invalid, a dependency or the task it is based on
        does not exist, data/ is malformed, git is unusable, the lock is not acquired, or the
        commit fails.
    """
    title = _one_line("タイトル", new.title)
    assignee = _one_line("担当", new.assignee)
    labels = checked_labels(new.labels)
    links = checked_links(new.links)
    if new.kind not in KINDS:
        raise WorqueueError(f"種別は {', '.join(KINDS)} のどれかにしてください: {new.kind}")
    if new.status not in OPEN_STATUSES:
        raise WorqueueError(f"作るタスクの状態は todo, doing, waiting のどれかにしてください: {new.status}")
    def prepare() -> tuple[tuple[Task, int], _Change]:
        depends_on = tuple(dict.fromkeys(new.depends_on))
        for dependency in depends_on:
            if not task_path(data, dependency).is_file():
                raise WorqueueError(f"タスク {dependency} がありません")
        if new.based_on is not None and not task_path(data, new.based_on).is_file():
            raise WorqueueError(f"タスク {new.based_on} がありません")
        queue = read_queue(data)
        position = len(_shown_tasks(data, queue)) + 1
        task = Task(
            id=next_id(data),
            title=title,
            status=new.status,
            kind=new.kind,
            assignee=assignee,
            due=new.due,
            depends_on=depends_on,
            labels=labels,
            links=links,
            created=now.astimezone().replace(microsecond=0).isoformat(),
            markdown=initial_markdown(new.body.strip(), now, _creation(new.based_on)),
        )

        def write() -> list[Path]:
            return [
                write_task(data, task),
                write_next_id(data, task.id + 1),
                write_queue(data, [*queue, task.id]),
            ]

        return (task, position), _Change(write, f"add {task.id}: {task.title}")

    return _write_locked(data, lock_timeout, prepare)


def list_queue(data: Path) -> list[Task]:
    """Return the tasks in the queue from the top, leaving out closed ones.

    Reads only: takes no lock and creates nothing.

    Parameters
    ----------
    data : Path
        The data/ directory. It may not exist.

    Returns
    -------
    list of Task
        Tasks in queue order. A task's position is its index plus one.

    Raises
    ------
    WorqueueError
        If ``queue.md`` or a task file in it is malformed or missing.
    """
    return _shown_tasks(data, read_queue(data))


def list_closed(data: Path) -> list[Task]:
    """Return the closed tasks (``done`` and ``canceled``), the largest ID first.

    Reads only: takes no lock and creates nothing.

    Parameters
    ----------
    data : Path
        The data/ directory. It may not exist.

    Returns
    -------
    list of Task
        Every task in ``tasks/`` whose status is one of ``CLOSED_STATUSES``, in or out of
        the queue.

    Raises
    ------
    WorqueueError
        If a task file (of any status) is malformed.
    """
    return [task for task in _all_tasks(data) if task.status in CLOSED_STATUSES]


@dataclass(frozen=True)
class Label:
    """A label: how many tasks have it, its links, and its color.

    Attributes
    ----------
    name : str
        The name.
    count : int
        The number of tasks in ``tasks/`` (closed ones too) with it.
    links : tuple of Link
        Its links in ``labels.yml``, in their order.
    color : str or None
        Its color in ``labels.yml`` (``#rrggbb``), or None.
    """

    name: str
    count: int
    links: tuple[Link, ...]
    color: str | None

    def summary(self) -> dict[str, object]:
        """Return the label's JSON object.

        Returns
        -------
        dict
            ``{"name", "count", "links", "color"}``, each link as ``Link.summary``
            returns it.
        """
        return {
            "name": self.name,
            "count": self.count,
            "links": [link.summary() for link in self.links],
            "color": self.color,
        }


def list_labels(data: Path) -> list[Label]:
    """Return the labels of all the tasks and of ``labels.yml``, with how many tasks have each, their links and color.

    Reads only: takes no lock and creates nothing.

    Parameters
    ----------
    data : Path
        The data/ directory. It may not exist.

    Returns
    -------
    list of Label
        Each label of a task in ``tasks/`` (closed ones too) or in ``labels.yml``
        (a count of 0 when no task has it), in the order of the names.

    Raises
    ------
    WorqueueError
        If a task file or ``labels.yml`` is malformed.
    """
    counts = Counter(label for task in _all_tasks(data) for label in task.labels)
    labels = read_labels(data)
    return [_label(name, counts[name], labels) for name in sorted(counts.keys() | labels.keys())]


def show_label(data: Path, name: str) -> Label:
    """Return one label, with how many tasks have it, its links and color.

    Reads only: takes no lock and creates nothing.

    Parameters
    ----------
    data : Path
        The data/ directory. It may not exist.
    name : str
        The label's name, checked as ``check_label`` does. A name that no task has
        and ``labels.yml`` does not hold is a label with a count of 0, no links,
        and no color.

    Returns
    -------
    Label
        The label.

    Raises
    ------
    WorqueueError
        If the name is invalid, or a task file or ``labels.yml`` is malformed.
    """
    name = check_label(name)
    return _label(name, _count(name, _all_tasks(data)), read_labels(data))


def _count(name: str, tasks: list[Task]) -> int:
    """Return how many of ``tasks`` have the label ``name``."""
    return sum(name in task.labels for task in tasks)


def _label(name: str, count: int, labels: dict[str, LabelSettings]) -> Label:
    """Return the label ``name`` that ``count`` tasks have, with its links and color of ``labels.yml`` as read."""
    settings = labels.get(name, LabelSettings())
    return Label(name, count, settings.links, settings.color)


def _all_tasks(data: Path) -> list[Task]:
    """Read every task file in ``tasks/``, the largest ID first."""
    return [read_task(data, task_id) for task_id in sorted(task_ids(data), reverse=True)]


@dataclass(frozen=True)
class TaskFilter:
    """A condition on tasks: a task matches when it meets every part given.

    The values are not checked here; ``checked_filter`` checks what a person or an
    agent typed.

    Attributes
    ----------
    labels : tuple of str
        Labels the task must all have.
    assignee : str or None
        The exact assignee.
    kind : str or None
        The kind.
    status : str or None
        The status.
    search : str or None
        Text the title must hold, compared after ``str.casefold``.
    """

    labels: tuple[str, ...] = ()
    assignee: str | None = None
    kind: str | None = None
    status: str | None = None
    search: str | None = None

    def matches(self, task: Task) -> bool:
        """Return whether ``task`` meets every part of the condition.

        Parameters
        ----------
        task : Task
            The task.

        Returns
        -------
        bool
            True if it has all ``labels``, equals each of ``assignee``, ``kind``,
            and ``status`` given, and its title holds ``search`` (if given).
        """
        return (
            all(label in task.labels for label in self.labels)
            and self.assignee in (None, task.assignee)
            and self.kind in (None, task.kind)
            and self.status in (None, task.status)
            and (self.search is None or self.search.casefold() in task.title.casefold())
        )


def checked_filter(
    labels: tuple[str, ...] = (),
    assignee: str | None = None,
    kind: str | None = None,
    status: str | None = None,
    search: str | None = None,
) -> TaskFilter:
    """Return the condition for values a person or an agent typed, stripped and checked.

    Parameters
    ----------
    labels : tuple of str
        Labels. Surrounding whitespace is removed.
    assignee : str or None
        Assignee. Surrounding whitespace is removed.
    kind : str or None
        One of ``KINDS``.
    status : str or None
        One of ``STATUSES``.
    search : str or None
        Text of the title. Surrounding whitespace is removed.

    Returns
    -------
    TaskFilter
        The condition.

    Raises
    ------
    WorqueueError
        If a label, the assignee, or the search text is empty after stripping, or
        the kind or status is not one of its values.
    """
    if kind is not None and kind not in KINDS:
        raise WorqueueError(f"種別は {', '.join(KINDS)} のどれかにしてください: {kind}")
    if status is not None and status not in STATUSES:
        raise WorqueueError(f"状態は {', '.join(STATUSES)} のどれかにしてください: {status}")
    return TaskFilter(
        labels=tuple(_filled("ラベル", label) for label in labels),
        assignee=None if assignee is None else _filled("担当", assignee),
        kind=kind,
        status=status,
        search=None if search is None else _filled("検索の文字", search),
    )


def _filled(label: str, value: str) -> str:
    """Return ``value`` stripped, or raise ``<label>が空です`` if nothing is left."""
    stripped = value.strip()
    if not stripped:
        raise WorqueueError(f"{label}が空です")
    return stripped


def show_task(data: Path, task_id: int) -> tuple[Task, int | None]:
    """Return a task and its position.

    Reads only: takes no lock and creates nothing.

    Parameters
    ----------
    data : Path
        The data/ directory. It may not exist.
    task_id : int
        Task ID.

    Returns
    -------
    tuple of (Task, int or None)
        The task, and its position among the tasks ``list_queue`` returns, or None
        if it is not among them (closed, or not in the queue).

    Raises
    ------
    WorqueueError
        If the task does not exist, or its file, ``queue.md``, or a task file in the
        queue is malformed or missing.
    """
    task = _existing_task(data, task_id)
    return task, _position(_shown_ids(data, read_queue(data)), task_id)


def dependency_tasks(data: Path, task: Task) -> list[tuple[int, Task | None]]:
    """Return the dependencies of a task with their tasks.

    Reads only: takes no lock and creates nothing.

    Parameters
    ----------
    data : Path
        The data/ directory.
    task : Task
        The task whose dependencies are read.

    Returns
    -------
    list of (int, Task or None)
        Each ID of ``task.depends_on`` in its order, with its task, or None if it has
        no file.

    Raises
    ------
    WorqueueError
        If the file of a dependency is malformed. The message names the file.
    """
    return [(i, read_task(data, i) if task_path(data, i).is_file() else None) for i in task.depends_on]


def suggest_queue(data: Path, now: datetime) -> list[Suggestion]:
    """Return the tasks of the queue that should perhaps move up, with the reasons.

    Reads only: takes no lock and creates nothing.

    Parameters
    ----------
    data : Path
        The data/ directory. It may not exist.
    now : datetime
        Current time; its local date is today.

    Returns
    -------
    list of Suggestion
        One per task with at least one reason, in queue order.

    Raises
    ------
    WorqueueError
        If ``config.toml``, ``queue.md``, a task file in the queue, or the file of a
        dependency is malformed, or a task file in the queue is missing.
    """
    config = load_config(data).suggest
    tasks = list_queue(data)
    return judge_queue(tasks, _closed_dependencies(data, tasks), config, now.astimezone().date())


def graph_tasks(data: Path) -> tuple[list[Task], list[Task], list[int]]:
    """Return the tasks of the dependency graph: the queue and its direct dependencies.

    Reads only: takes no lock and creates nothing.

    Parameters
    ----------
    data : Path
        The data/ directory. It may not exist.

    Returns
    -------
    tuple of (list of Task, list of Task, list of int)
        The tasks ``list_queue`` returns (in queue order); the dependencies of those
        tasks that are not among them (closed ones, or ones not in ``queue.md``),
        the smallest ID first, each once; and the IDs of the dependencies without a
        file, the smallest first, each once. The dependencies of those dependencies
        are not followed.

    Raises
    ------
    WorqueueError
        If ``queue.md``, a task file in the queue, or the file of a dependency is
        malformed, or a task file in the queue is missing.
    """
    tasks = list_queue(data)
    outside, missing = _outside_dependencies(data, tasks)
    return tasks, outside, missing


def _closed_dependencies(data: Path, tasks: list[Task]) -> set[int]:
    """Return the IDs of the closed tasks that ``tasks`` depend on.

    ``tasks`` hold no closed task, so their own files are not read again. A
    dependency without a file is not known to be closed.
    """
    found, _ = _outside_dependencies(data, tasks)
    return {task.id for task in found if task.status in CLOSED_STATUSES}


def _outside_dependencies(data: Path, tasks: list[Task]) -> tuple[list[Task], list[int]]:
    """Read the dependencies of ``tasks`` that are not among them, the smallest ID first.

    Returns the tasks of those with a file and the IDs of those without one. The
    dependencies of those dependencies are not followed.
    """
    others = sorted({i for task in tasks for i in task.depends_on} - {task.id for task in tasks})
    missing = [i for i in others if not task_path(data, i).is_file()]
    return [read_task(data, i) for i in others if i not in missing], missing


def log_task(
    data: Path,
    task_id: int,
    content: str,
    now: datetime,
    lock_timeout: float = LOCK_TIMEOUT_SECONDS,
    *,
    expected: tuple[FileVersion, ...] = (),
) -> tuple[Task, int | None]:
    """Add one entry to a task's history and commit it.

    Parameters
    ----------
    data : Path
        The data/ directory.
    task_id : int
        Task ID. A closed task is accepted.
    content : str
        The entry. Surrounding whitespace is removed.
    now : datetime
        Time of the entry.
    lock_timeout : float
        Seconds to wait for the write lock.
    expected : tuple of FileVersion
        Versions of the files the caller read, checked under the lock before
        anything is read or written.

    Returns
    -------
    tuple of (Task, int or None)
        The task written and its position, as ``show_task`` returns.

    Raises
    ------
    WorqueueError
        If the content is empty or spans lines, the task does not exist, data/ is
        malformed, git is unusable, the lock is not acquired, or the commit fails.
        ``StaleError`` (a subclass) if a file of ``expected`` changed.
    """
    content = _one_line("内容", content)

    def prepare() -> tuple[tuple[Task, int | None], _Change]:
        task = _with_history(_existing_task(data, task_id), now, content)
        position = _position(_shown_ids(data, read_queue(data)), task_id)
        return (task, position), _Change(lambda: [write_task(data, task)], f"log {task_id}: {content}")

    return _write_locked(data, lock_timeout, prepare, expected)


# The history entry of closing a task, by the status it is closed as.
_CLOSE_ENTRIES = {"done": "完了", "canceled": "中止"}


def close_task(
    data: Path,
    task_id: int,
    status: str,
    reason: str | None,
    now: datetime,
    lock_timeout: float = LOCK_TIMEOUT_SECONDS,
    *,
    expected: tuple[FileVersion, ...] = (),
) -> Task:
    """Close a task as ``done`` or ``canceled``, take it out of the queue, and commit it.

    Parameters
    ----------
    data : Path
        The data/ directory.
    task_id : int
        Task ID.
    status : str
        The status to close it as, one of ``CLOSED_STATUSES``.
    reason : str or None
        Why, written in the history. Surrounding whitespace is removed.
    now : datetime
        Time of the history entry.
    lock_timeout : float
        Seconds to wait for the write lock.
    expected : tuple of FileVersion
        Versions of the files the caller read, checked under the lock before
        anything is read or written.

    Returns
    -------
    Task
        The task written.

    Raises
    ------
    WorqueueError
        If the status is not one of ``CLOSED_STATUSES``, the reason is empty or
        spans lines, the task does not exist or is already closed (as either
        status), data/ is malformed, git is unusable, the lock is not acquired, or
        the commit fails.
        ``StaleError`` (a subclass) if a file of ``expected`` changed.
    """
    if status not in CLOSED_STATUSES:
        raise WorqueueError(f"閉じる状態は {', '.join(CLOSED_STATUSES)} のどれかにしてください: {status}")
    reason = None if reason is None else _one_line("理由", reason)
    entry = _CLOSE_ENTRIES[status]

    def prepare() -> tuple[Task, _Change]:
        task = _existing_task(data, task_id)
        if task.status in CLOSED_STATUSES:
            raise WorqueueError(f"タスク {task_id} はもう閉じています（{task.status}）")
        queue = read_queue(data)
        task = _with_history(replace(task, status=status), now, entry if reason is None else f"{entry}: {reason}")

        def write() -> list[Path]:
            written = [write_task(data, task)]
            if task_id in queue:
                written.append(write_queue(data, [i for i in queue if i != task_id]))
            return written

        return task, _Change(write, f"close {task_id} ({status}): {task.title}")

    return _write_locked(data, lock_timeout, prepare, expected)


@dataclass(frozen=True)
class MoveTarget:
    """Where ``move_task`` puts a task.

    Attributes
    ----------
    where : {"to", "top", "bottom", "before", "after"}
        ``to``: position ``value``. ``top``, ``bottom``: the first or last position.
        ``before``, ``after``: just before or after task ``value``.
    value : int or None
        The position or task ID for ``to``, ``before``, and ``after``; None otherwise.
    """

    where: Literal["to", "top", "bottom", "before", "after"]
    value: int | None = None


def move_task(
    data: Path,
    task_id: int,
    target: MoveTarget,
    reason: str | None,
    now: datetime,
    lock_timeout: float = LOCK_TIMEOUT_SECONDS,
    *,
    expected: tuple[FileVersion, ...] = (),
) -> tuple[Task, int, int]:
    """Move a task within the queue and commit it.

    Positions count the tasks ``list_queue`` returns. Lines of closed tasks left in
    ``queue.md`` keep their order relative to the other lines. Moving a task to where
    it is writes and commits nothing.

    Parameters
    ----------
    data : Path
        The data/ directory.
    task_id : int
        Task ID.
    target : MoveTarget
        Where to move it.
    reason : str or None
        Why, written in the history when the task moves. Surrounding whitespace is
        removed.
    now : datetime
        Time of the history entry.
    lock_timeout : float
        Seconds to wait for the write lock.
    expected : tuple of FileVersion
        Versions of the files the caller read, checked under the lock before
        anything is read or written.

    Returns
    -------
    tuple of (Task, int, int)
        The task, its position before the move, and its position after it.

    Raises
    ------
    WorqueueError
        If the reason is empty or spans lines, a task does not exist or has no
        position, the target is out of range or the task itself, data/ is malformed,
        git is unusable, the lock is not acquired, or the commit fails.
        ``StaleError`` (a subclass) if a file of ``expected`` changed.
    """
    reason = None if reason is None else _one_line("理由", reason)

    def prepare() -> tuple[tuple[Task, int, int], _Change | None]:
        task = _existing_task(data, task_id)
        queue = read_queue(data)
        shown = _shown_ids(data, queue)
        if task_id not in shown:
            raise WorqueueError(f"タスク {task_id} はキューにありません")
        others = [i for i in shown if i != task_id]
        index = _target_index(data, task_id, target, shown, others)
        start, end = shown.index(task_id) + 1, index + 1
        if start == end:
            return (task, start, end), None
        rest = [i for i in queue if i != task_id]
        at = rest.index(others[index]) if index < len(others) else len(rest)
        new_queue = [*rest[:at], task_id, *rest[at:]]
        if reason is not None:
            task = _with_history(task, now, f"移動 {start} → {end}: {reason}")

        def write() -> list[Path]:
            written = [write_task(data, task)] if reason is not None else []
            written.append(write_queue(data, new_queue))
            return written

        return (task, start, end), _Change(write, f"move {task_id}: {start} → {end}")

    return _write_locked(data, lock_timeout, prepare, expected)


def _target_index(data: Path, task_id: int, target: MoveTarget, shown: list[int], others: list[int]) -> int:
    """Return the index in ``others`` (``shown`` without the task) to move the task to."""
    if target.where == "top":
        return 0
    if target.where == "bottom":
        return len(others)
    value = target.value
    if value is None:
        raise ValueError(f"MoveTarget({target.where!r}) needs a value")
    if target.where == "to":
        if not 1 <= value <= len(shown):
            raise WorqueueError(f"位置は 1 から {len(shown)} までにしてください: {value}")
        return value - 1
    if not task_path(data, value).is_file():
        raise WorqueueError(f"タスク {value} がありません")
    if value not in shown:
        raise WorqueueError(f"タスク {value} はキューにありません")
    if value == task_id:
        raise WorqueueError(f"タスク {task_id} 自身の前後には動かせません")
    return others.index(value) + (1 if target.where == "after" else 0)


@dataclass(frozen=True)
class TaskEdit:
    """What ``edit_task`` changes. Fields left at their defaults keep the task's value.

    Attributes
    ----------
    title : str or None
        New title. Surrounding whitespace is removed.
    status : str or None
        New status, one of ``OPEN_STATUSES`` (``close_task`` closes a task).
    kind : str or None
        New kind, one of ``KINDS``.
    assignee : str or None
        New assignee. Surrounding whitespace is removed.
    due : date or None
        New due date.
    clear_due : bool
        Remove the due date. Not with ``due``.
    add_depends_on : tuple of int
        IDs to add to the end of the dependencies, in order, unless already there.
    remove_depends_on : tuple of int
        IDs to take out of the dependencies. Not with ``clear_depends_on``.
    clear_depends_on : bool
        Start the dependencies from none (then ``add_depends_on`` replaces them).
    depends_on : tuple of int or None
        The whole new list of dependencies, resolved against the file read under the
        lock: IDs not in it are removed, and IDs not yet there are added (and
        checked) in order. Not with ``add_depends_on``, ``remove_depends_on``, or
        ``clear_depends_on``.
    add_labels : tuple of str
        Label names to add to the end of the labels, in order, unless already there.
    remove_labels : tuple of str
        Label names to take out of the labels. Not with ``clear_labels``.
    clear_labels : bool
        Start the labels from none (then ``add_labels`` replaces them).
    labels : tuple of str or None
        The whole new list of labels, resolved against the file read under the lock
        as ``depends_on`` is. Not with ``add_labels``, ``remove_labels``, or
        ``clear_labels``. Every label name of the edit is checked as
        ``check_label`` does.
    add_links : tuple of Link
        Links to add to the end of the links, in order. A link whose location is
        already there replaces that link (its name) where it is.
    remove_links : tuple of str
        Locations of the links to take out. Not with ``clear_links``.
    clear_links : bool
        Start the links from none (then ``add_links`` replaces them).
    links : tuple of Link or None
        The whole new list of links, resolved against the file read under the lock:
        the links whose location is not in it are removed, the others keep their
        place and take its name, and new locations are added in order. Not with
        ``add_links``, ``remove_links``, or ``clear_links``. Every link and location
        of the edit is checked as ``check_link`` does, so locations are compared
        stripped.
    body : str or None
        New body, replacing the Markdown before the history. Surrounding whitespace
        is removed; empty for none.
    """

    title: str | None = None
    status: str | None = None
    kind: str | None = None
    assignee: str | None = None
    due: date | None = None
    clear_due: bool = False
    add_depends_on: tuple[int, ...] = ()
    remove_depends_on: tuple[int, ...] = ()
    clear_depends_on: bool = False
    depends_on: tuple[int, ...] | None = None
    add_labels: tuple[str, ...] = ()
    remove_labels: tuple[str, ...] = ()
    clear_labels: bool = False
    labels: tuple[str, ...] | None = None
    add_links: tuple[Link, ...] = ()
    remove_links: tuple[str, ...] = ()
    clear_links: bool = False
    links: tuple[Link, ...] | None = None
    body: str | None = None


EDIT_FIELDS = ("title", "status", "kind", "assignee", "due", "depends_on", "labels", "links", "body")


@dataclass(frozen=True)
class EditResult:
    """What ``edit_task`` did.

    Attributes
    ----------
    task : Task
        The task after the edit.
    position : int or None
        Its position, as ``show_task`` returns.
    changed : tuple of str
        Names of the changed fields in the order of ``EDIT_FIELDS``. Empty when
        nothing changed.
    description : str
        How the fields changed, as written in the history (without the reason) and
        the commit message. Empty when nothing changed.
    """

    task: Task
    position: int | None
    changed: tuple[str, ...]
    description: str
# Fields whose change is written without the values before and after: long, and kept in data/'s git.
_UNDESCRIBED_FIELDS = {"links": "リンクを変更", "body": "本文を変更"}
_FIELD_LABELS = {
    "title": "タイトル",
    "status": "状態",
    "kind": "種別",
    "assignee": "担当",
    "due": "期限",
    "depends_on": "依存先",
    "labels": "ラベル",
}


def edit_task(
    data: Path,
    task_id: int,
    edit: TaskEdit,
    reason: str | None,
    now: datetime,
    lock_timeout: float = LOCK_TIMEOUT_SECONDS,
    *,
    expected: tuple[FileVersion, ...] = (),
) -> EditResult:
    """Change a task's fields or body, write what changed in its history, and commit it.

    Changing nothing (every new value equals the current one) writes and commits
    nothing. Changing a closed task to an open status appends it to the queue
    unless ``queue.md`` already has it.

    Parameters
    ----------
    data : Path
        The data/ directory.
    task_id : int
        Task ID. A closed task, or one out of the queue, is accepted.
    edit : TaskEdit
        What to change.
    reason : str or None
        Why, written at the end of the history entry when something changes.
        Surrounding whitespace is removed.
    now : datetime
        Time of the history entry.
    lock_timeout : float
        Seconds to wait for the write lock.
    expected : tuple of FileVersion
        Versions of the files the caller read, checked under the lock before
        anything is read or written.

    Returns
    -------
    EditResult
        The task after the edit, its position, the changed fields, and how they
        changed.

    Raises
    ------
    WorqueueError
        If a value, a label name, or a link is invalid, a label or a link's location
        is both added and removed,
        a dependency to add is the task itself, does not
        exist, or makes a cycle, the task does not exist, data/ is malformed, git is
        unusable, the lock is not acquired, or the commit fails.
        ``StaleError`` (a subclass) if a file of ``expected`` changed.
    ValueError
        If ``edit`` sets both ``due`` and ``clear_due``, both ``remove_depends_on``
        and ``clear_depends_on``, or ``depends_on`` with another dependency option,
        or the same for the labels or the links.
    """
    edit = replace(
        edit,
        title=_optional_one_line("タイトル", edit.title),
        assignee=_optional_one_line("担当", edit.assignee),
        add_labels=checked_labels(edit.add_labels),
        remove_labels=checked_labels(edit.remove_labels),
        labels=None if edit.labels is None else checked_labels(edit.labels),
        add_links=checked_links(edit.add_links),
        remove_links=tuple(dict.fromkeys(check_link(url).url for url in edit.remove_links)),
        links=None if edit.links is None else checked_links(edit.links),
    )
    reason = _optional_one_line("理由", reason)
    edit = replace(edit, body=_checked_body(edit.body))
    _check_edit_options(edit)

    def prepare() -> tuple[EditResult, _Change | None]:
        task = _existing_task(data, task_id)
        resolved = _resolved(edit, task)
        _check_new_dependencies(data, task_id, resolved.add_depends_on)
        edited = _edited(task, resolved)
        changed = tuple(name for name in EDIT_FIELDS if _field_value(task, name) != _field_value(edited, name))
        queue = read_queue(data)
        if not changed:
            return EditResult(task, _position(_shown_ids(data, queue, task), task_id), (), ""), None
        description = "、".join(_describe_change(name, task, edited) for name in changed)
        edited = _with_history(edited, now, description if reason is None else f"{description}: {reason}")
        reopened = task.status in CLOSED_STATUSES and edited.status not in CLOSED_STATUSES and task_id not in queue
        new_queue = [*queue, task_id] if reopened else queue
        position = _position(_shown_ids(data, new_queue, edited), task_id)

        def write() -> list[Path]:
            written = [write_task(data, edited)]
            if reopened:
                written.append(write_queue(data, new_queue))
            return written

        result = EditResult(edited, position, changed, description)
        return result, _Change(write, f"edit {task_id}: {description}")

    return _write_locked(data, lock_timeout, prepare, expected)


def _checked_body(body: str | None) -> str | None:
    """Return ``body`` with LF line ends and stripped, or raise if it has a history heading line.

    CRLF and CR become LF first: files are written with LF and read with universal
    newlines, so a heading ending with CR would otherwise pass here and split the
    body when the file is read again.
    """
    if body is None:
        return None
    stripped = body.replace("\r\n", "\n").replace("\r", "\n").strip()
    if HISTORY_HEADING in stripped.split("\n"):
        raise WorqueueError(f"本文に「{HISTORY_HEADING}」の行は入れられません")
    return stripped


def _check_edit_options(edit: TaskEdit) -> None:
    """Raise if ``edit`` has an invalid status or kind, or contradicting options."""
    if edit.due is not None and edit.clear_due:
        raise ValueError("cannot set both due and clear_due")
    _check_list_options(
        "depends_on",
        _dependency_change(edit),
        lambda dependency: f"タスク {dependency} を依存先に足しつつ外すことはできません",
    )
    _check_list_options("labels", _label_change(edit), lambda label: f"ラベル {label} を足しつつ外すことはできません")
    _check_list_options("links", _link_change(edit), _link_conflict)
    if edit.status is not None and edit.status not in OPEN_STATUSES:
        raise WorqueueError(f"状態は {', '.join(OPEN_STATUSES)} のどれかにしてください: {edit.status}")
    if edit.kind is not None and edit.kind not in KINDS:
        raise WorqueueError(f"種別は {', '.join(KINDS)} のどれかにしてください: {edit.kind}")


@dataclass(frozen=True)
class _ListEdit[T, K]:
    """How ``TaskEdit`` changes one list field (``depends_on``, ``labels``, or ``links``).

    Items are told apart by ``key``: the item itself, or a link's location.

    Attributes
    ----------
    add : tuple
        Items to add to the end, in order. One whose key is already there replaces
        that item where it is.
    remove : tuple
        Keys of the items to take out.
    clear : bool
        Start from an empty list.
    whole : tuple or None
        The whole new list, resolved against the file read under the lock.
    key : Callable
        Returns an item's key.
    """

    add: tuple[T, ...]
    remove: tuple[K, ...]
    clear: bool
    whole: tuple[T, ...] | None
    key: Callable[[T], K]


def _itself[T](item: T) -> T:
    """Return ``item``: the key of an item told apart by its value."""
    return item


def _link_location(link: Link) -> str:
    """Return a link's location: the key a link is told apart by."""
    return link.url


def _dependency_change(edit: TaskEdit) -> _ListEdit[int, int]:
    """Return how ``edit`` changes ``depends_on``."""
    return _ListEdit(edit.add_depends_on, edit.remove_depends_on, edit.clear_depends_on, edit.depends_on, _itself)


def _label_change(edit: TaskEdit) -> _ListEdit[str, str]:
    """Return how ``edit`` changes ``labels``."""
    return _ListEdit(edit.add_labels, edit.remove_labels, edit.clear_labels, edit.labels, _itself)


def _link_change(edit: "TaskEdit | LabelEdit") -> _ListEdit[Link, str]:
    """Return how ``edit`` changes ``links``."""
    return _ListEdit(edit.add_links, edit.remove_links, edit.clear_links, edit.links, _link_location)


def _check_list_options[T, K](field: str, change: _ListEdit[T, K], conflict: Callable[[K], str]) -> None:
    """Raise if ``change`` has contradicting options for ``field``.

    ``ValueError`` for options a caller must not combine; ``WorqueueError`` with
    ``conflict(key)`` for an item both added and removed.
    """
    if change.remove and change.clear:
        raise ValueError(f"cannot set both remove_{field} and clear_{field}")
    if change.whole is not None and (change.add or change.remove or change.clear):
        raise ValueError(f"cannot set {field} with another {field} option")
    for item in change.add:
        if change.key(item) in change.remove:
            raise WorqueueError(conflict(change.key(item)))


def _check_new_dependencies(data: Path, task_id: int, dependencies: tuple[int, ...]) -> None:
    """Raise if a dependency to add is the task itself, does not exist, or leads back to the task."""
    for dependency in dependencies:
        if dependency == task_id:
            raise WorqueueError(f"タスク {task_id} は自分自身に依存できません")
        if not task_path(data, dependency).is_file():
            raise WorqueueError(f"タスク {dependency} がありません")
        path = _dependency_path(data, dependency, task_id, set())
        if path is not None:
            raise WorqueueError(f"依存が循環します: {' → '.join(str(i) for i in [task_id, *path])}")


def _dependency_path(data: Path, start: int, goal: int, seen: set[int]) -> list[int] | None:
    """Return the IDs from ``start`` to ``goal`` following ``depends_on`` depth first, or None.

    A task without a file is a dead end. ``seen`` holds the tasks already followed.
    """
    if start == goal:
        return [start]
    if start in seen or not task_path(data, start).is_file():
        return None
    seen.add(start)
    for dependency in read_task(data, start).depends_on:
        rest = _dependency_path(data, dependency, goal, seen)
        if rest is not None:
            return [start, *rest]
    return None


def _edited(task: Task, edit: TaskEdit) -> Task:
    """Return ``task`` with the values of ``edit``, before the history entry."""
    markdown = task.markdown
    if edit.body is not None and edit.body != body_of(markdown):
        markdown = replace_body(markdown, edit.body)
    return replace(
        task,
        title=task.title if edit.title is None else edit.title,
        status=task.status if edit.status is None else edit.status,
        kind=task.kind if edit.kind is None else edit.kind,
        assignee=task.assignee if edit.assignee is None else edit.assignee,
        due=None if edit.clear_due else task.due if edit.due is None else edit.due,
        depends_on=_edited_list(task.depends_on, _dependency_change(edit)),
        labels=_edited_list(task.labels, _label_change(edit)),
        links=_edited_list(task.links, _link_change(edit)),
        markdown=markdown,
    )


def _resolved(edit: TaskEdit, task: Task) -> TaskEdit:
    """Return ``edit`` with the whole ``depends_on``, ``labels``, and ``links`` turned into what to remove and add."""
    if edit.depends_on is not None:
        add, remove = _difference(task.depends_on, _dependency_change(edit))
        edit = replace(edit, depends_on=None, add_depends_on=add, remove_depends_on=remove)
    if edit.labels is not None:
        add, remove = _difference(task.labels, _label_change(edit))
        edit = replace(edit, labels=None, add_labels=add, remove_labels=remove)
    return _resolved_links(edit, task.links)


def _resolved_links[E: (TaskEdit, LabelEdit)](edit: E, current: tuple[Link, ...]) -> E:
    """Return ``edit`` with the whole ``links`` turned into what to remove from ``current`` and add."""
    if edit.links is None:
        return edit
    add, remove = _difference(current, _link_change(edit))
    return replace(edit, links=None, add_links=add, remove_links=remove)


def _difference[T, K](current: tuple[T, ...], change: _ListEdit[T, K]) -> tuple[tuple[T, ...], tuple[K, ...]]:
    """Return what turns ``current`` into ``change.whole``: the items to add, and the keys to remove.

    The items of the whole list not in ``current`` are added (one whose key is
    already there replaces that item), and the keys of ``current`` not in the whole
    list are removed.
    """
    whole = change.whole or ()
    keys = {change.key(i) for i in whole}
    return tuple(i for i in whole if i not in current), tuple(change.key(i) for i in current if change.key(i) not in keys)


def _edited_list[T, K](current: tuple[T, ...], change: _ListEdit[T, K]) -> tuple[T, ...]:
    """Return a list field after ``change``: clear, remove, replace the items whose key is added, then add the rest.

    Of the items added with the same key, the first counts.
    """
    if not (change.clear or change.remove or change.add):
        return current
    added: dict[K, T] = {}
    for item in change.add:
        added.setdefault(change.key(item), item)
    kept = () if change.clear else tuple(added.get(change.key(i), i) for i in current if change.key(i) not in change.remove)
    kept_keys = {change.key(i) for i in kept}
    return kept + tuple(item for key, item in added.items() if key not in kept_keys)


def _field_value(task: Task, name: str) -> object:
    """Return the value of one of ``EDIT_FIELDS``; the body is the Markdown."""
    return task.markdown if name == "body" else getattr(task, name)


def _describe_change(name: str, before: Task, after: Task) -> str:
    """Return how one field changed, as written in the history and the commit message."""
    if name in _UNDESCRIBED_FIELDS:
        return _UNDESCRIBED_FIELDS[name]
    return f"{_FIELD_LABELS[name]} {_field_text(getattr(before, name))} → {_field_text(getattr(after, name))}"


def _field_text(value: object) -> str:
    """Return a field's value as text: ``なし`` for none, IDs or label names joined by ``, ``."""
    if value is None or value == ():
        return "なし"
    if isinstance(value, tuple):
        return ", ".join(str(v) for v in value)
    return str(value)


@dataclass(frozen=True)
class LabelEdit:
    """How ``edit_label`` changes a label's links (as ``TaskEdit`` changes a task's) and color.

    Attributes
    ----------
    add_links : tuple of Link
        Links to add to the end, in order. A link whose location is already there
        replaces that link (its name) where it is.
    remove_links : tuple of str
        Locations of the links to take out. Not with ``clear_links``.
    clear_links : bool
        Start the links from none (then ``add_links`` replaces them).
    links : tuple of Link or None
        The whole new list of links, resolved against the file read under the lock
        as ``TaskEdit.links`` is. Not with the other three.
    color : str or None
        The new color, checked as ``check_color`` does; None keeps it.
    clear_color : bool
        Take the color out (back to the one the Web UI picks from the name). Not
        with ``color``.
    """

    add_links: tuple[Link, ...] = ()
    remove_links: tuple[str, ...] = ()
    clear_links: bool = False
    links: tuple[Link, ...] | None = None
    color: str | None = None
    clear_color: bool = False


# The text of each part of a label that ``edit_label`` changes, in the order they are joined.
LABEL_CHANGES = {"links": "リンクを変更", "color": "色を変更"}


def edit_label(
    data: Path,
    name: str,
    change: LabelEdit,
    lock_timeout: float = LOCK_TIMEOUT_SECONDS,
    *,
    expected: tuple[FileVersion, ...] = (),
) -> tuple[LabelSettings, tuple[str, ...]]:
    """Change a label's links and color in ``labels.yml`` and commit it.

    Changing nothing writes and commits nothing. No task's history is written.

    Parameters
    ----------
    data : Path
        The data/ directory.
    name : str
        The label's name, checked as ``check_label`` does. No task needs to have it.
    change : LabelEdit
        How to change the links and the color. Every link and location is checked
        as ``check_link`` does.
    lock_timeout : float
        Seconds to wait for the write lock.
    expected : tuple of FileVersion
        Versions of the files the caller read, checked under the lock first.

    Returns
    -------
    tuple of (LabelSettings, tuple of str)
        The label's links and color after the change, and the keys of
        ``LABEL_CHANGES`` that changed, in its order (none when nothing changed).

    Raises
    ------
    WorqueueError
        If the name, a link, or the color is invalid, a location is both added and
        removed, ``labels.yml`` is malformed, git is unusable, the lock is not
        acquired, or the commit fails. ``StaleError`` (a subclass) if a file of
        ``expected`` changed.
    ValueError
        If ``change`` sets both ``remove_links`` and ``clear_links``, ``links``
        with another link option, or both ``color`` and ``clear_color``.
    """
    name = check_label(name)
    if change.color is not None and change.clear_color:
        raise ValueError("color and clear_color are exclusive")
    change = replace(
        change,
        add_links=checked_links(change.add_links),
        remove_links=tuple(dict.fromkeys(check_link(url).url for url in change.remove_links)),
        links=None if change.links is None else checked_links(change.links),
        color=None if change.color is None else check_color(change.color),
    )
    _check_list_options("links", _link_change(change), _link_conflict)

    def prepare() -> tuple[tuple[LabelSettings, tuple[str, ...]], _Change | None]:
        labels = read_labels(data)
        current = labels.get(name, LabelSettings())
        after = LabelSettings(
            _edited_list(current.links, _link_change(_resolved_links(change, current.links))),
            None if change.clear_color else change.color or current.color,
        )
        changed = tuple(key for key in LABEL_CHANGES if getattr(after, key) != getattr(current, key))
        if not changed:
            return (current, ()), None
        message = f"label {name}: {'、'.join(LABEL_CHANGES[key] for key in changed)}"
        return (after, changed), _Change(lambda: [write_labels(data, {**labels, name: after})], message)

    return _write_locked(data, lock_timeout, prepare, expected)


def _link_conflict(url: str) -> str:
    """Return the error of a link's location both added and removed."""
    return f"リンク {url} を足しつつ外すことはできません"


def rename_label(
    data: Path,
    old: str,
    new: str,
    merge: bool,
    lock_timeout: float = LOCK_TIMEOUT_SECONDS,
    *,
    expected: tuple[FileVersion, ...] = (),
) -> tuple[list[int], bool]:
    """Rename a label on every task (closed ones too) and in ``labels.yml``, in one commit.

    A task that has both names keeps ``new`` where it is and loses ``old``; the
    others get ``new`` where ``old`` was. Merging into a label of ``labels.yml``
    puts the links of ``old`` whose location ``new`` lacks after those of ``new``,
    and keeps the color of ``new`` (that of ``old`` when ``new`` has none). No
    task's history is written. The same name writes and commits nothing.

    Parameters
    ----------
    data : Path
        The data/ directory.
    old : str
        The label's name, checked as ``check_label`` does.
    new : str
        Its new name, checked as ``check_label`` does.
    merge : bool
        Whether ``new`` may already be a label (then the two become one).
    lock_timeout : float
        Seconds to wait for the write lock.
    expected : tuple of FileVersion
        Versions of the files the caller read, checked under the lock first. The
        task files are not checked: they are read again under the lock.

    Returns
    -------
    tuple of (list of int, bool)
        The IDs of the tasks changed, the smallest first, and whether ``new`` was
        already a label (the two were merged).

    Raises
    ------
    WorqueueError
        If a name is invalid, ``old`` is not a label, a task file or ``labels.yml``
        is malformed, git is unusable, the lock is not acquired, or the commit
        fails. ``LabelExistsError`` (a subclass) if ``new`` is a label and ``merge``
        is false; ``StaleError`` (a subclass) if a file of ``expected`` changed.
    """
    old = check_label(old)
    new = check_label(new)
    if new == old:
        return [], False

    def prepare() -> tuple[tuple[list[int], bool], _Change | None]:
        tasks = _all_tasks(data)
        labels = read_labels(data)
        _check_label_exists(old, tasks, labels)
        exists = new in labels or any(new in task.labels for task in tasks)
        if exists and not merge:
            raise LabelExistsError(f"ラベル {new} はもうあります")
        changed = [replace(task, labels=_renamed(task.labels, old, new)) for task in tasks if old in task.labels]
        kept = None
        if old in labels:
            kept = {label: settings for label, settings in labels.items() if label != old}
            kept[new] = _merged(labels.get(new, LabelSettings()), labels[old])
        ids, change = _label_tasks_change(data, changed, kept, f"label {'merge' if exists else 'rename'} {old} → {new}")
        return (ids, exists), change

    return _write_locked(data, lock_timeout, prepare, expected)


def delete_label(
    data: Path,
    name: str,
    lock_timeout: float = LOCK_TIMEOUT_SECONDS,
    *,
    expected: tuple[FileVersion, ...] = (),
) -> list[int]:
    """Take a label off every task (closed ones too) and out of ``labels.yml``, in one commit.

    No task's history is written.

    Parameters
    ----------
    data : Path
        The data/ directory.
    name : str
        The label's name, checked as ``check_label`` does.
    lock_timeout : float
        Seconds to wait for the write lock.
    expected : tuple of FileVersion
        Versions of the files the caller read, checked under the lock first.

    Returns
    -------
    list of int
        The IDs of the tasks changed, the smallest first.

    Raises
    ------
    WorqueueError
        If the name is invalid or not a label, a task file or ``labels.yml`` is
        malformed, git is unusable, the lock is not acquired, or the commit fails.
        ``StaleError`` (a subclass) if a file of ``expected`` changed.
    """
    name = check_label(name)

    def prepare() -> tuple[list[int], _Change | None]:
        tasks = _all_tasks(data)
        labels = read_labels(data)
        _check_label_exists(name, tasks, labels)
        changed = [
            replace(task, labels=tuple(label for label in task.labels if label != name))
            for task in tasks
            if name in task.labels
        ]
        kept = {label: settings for label, settings in labels.items() if label != name} if name in labels else None
        return _label_tasks_change(data, changed, kept, f"label delete {name}")

    return _write_locked(data, lock_timeout, prepare, expected)


def existing_label(data: Path, name: str) -> Label:
    """Return a label as ``show_label`` does, or raise if no task has it and ``labels.yml`` does not hold it.

    Reads only: takes no lock and creates nothing.

    Parameters
    ----------
    data : Path
        The data/ directory. It may not exist.
    name : str
        The label's name, checked as ``check_label`` does.

    Returns
    -------
    Label
        The label.

    Raises
    ------
    WorqueueError
        If the name is invalid or not a label (``ラベル <名前> がありません``), or a
        task file or ``labels.yml`` is malformed.
    """
    name = check_label(name)
    tasks = _all_tasks(data)
    labels = read_labels(data)
    _check_label_exists(name, tasks, labels)
    return _label(name, _count(name, tasks), labels)


def _check_label_exists(name: str, tasks: list[Task], labels: dict[str, LabelSettings]) -> None:
    """Raise ``ラベル <名前> がありません`` unless a task has the label or ``labels.yml`` holds it."""
    if name not in labels and _count(name, tasks) == 0:
        raise WorqueueError(f"ラベル {name} がありません")


def _renamed(labels: tuple[str, ...], old: str, new: str) -> tuple[str, ...]:
    """Return a task's labels with ``old`` renamed to ``new``: in its place, or taken out when ``new`` is there."""
    if new in labels:
        return tuple(label for label in labels if label != old)
    return tuple(new if label == old else label for label in labels)


def _merged(kept: LabelSettings, merged: LabelSettings) -> LabelSettings:
    """Return ``kept`` with the links of ``merged`` whose location it lacks, and the color of ``merged`` if it has none."""
    locations = {link.url for link in kept.links}
    links = kept.links + tuple(link for link in merged.links if link.url not in locations)
    return LabelSettings(links, merged.color if kept.color is None else kept.color)


def _label_tasks_change(
    data: Path, tasks: list[Task], labels: dict[str, LabelSettings] | None, message: str
) -> tuple[list[int], "_Change"]:
    """Return the IDs of ``tasks`` and the change that writes them and, unless None, ``labels.yml``."""
    tasks = sorted(tasks, key=lambda task: task.id)

    def write() -> list[Path]:
        written = [write_task(data, task) for task in tasks]
        if labels is not None:
            written.append(write_labels(data, labels))
        return written

    return [task.id for task in tasks], _Change(write, message)


def _optional_one_line(label: str, value: str | None) -> str | None:
    """Return None for None, else ``value`` checked as ``_one_line`` does."""
    return None if value is None else _one_line(label, value)


def _existing_task(data: Path, task_id: int) -> Task:
    """Read a task, or raise ``タスク <ID> がありません`` if its file does not exist."""
    if not task_path(data, task_id).is_file():
        raise WorqueueError(f"タスク {task_id} がありません")
    return read_task(data, task_id)


def _with_history(task: Task, at: datetime, content: str) -> Task:
    """Return ``task`` with one history entry added."""
    return replace(task, markdown=append_history(task.markdown, history_line(at, content)))


def _position(shown: list[int], task_id: int) -> int | None:
    """Return the 1-based position of ``task_id`` in ``shown``, or None."""
    return shown.index(task_id) + 1 if task_id in shown else None


def _shown_ids(data: Path, queue: list[int], replacing: Task | None = None) -> list[int]:
    """Return the IDs of the tasks of ``queue`` that are not closed, as ``_shown_tasks`` reads them."""
    return [task.id for task in _shown_tasks(data, queue, replacing)]


@dataclass(frozen=True)
class _Change:
    """The files an operation writes and the message of its commit.

    Attributes
    ----------
    write : Callable[[], list[Path]]
        Writes the files, in order, and returns their paths.
    message : str
        Commit message.
    """

    write: Callable[[], list[Path]]
    message: str


def _write_locked[T](
    data: Path,
    lock_timeout: float,
    prepare: Callable[[], tuple[T, _Change | None]],
    expected: tuple[FileVersion, ...] = (),
) -> T:
    """Run one write operation: check git, lock, check the versions, prepare, write, and commit.

    ``expected`` is checked first under the lock, raising ``StaleError`` before
    anything is written. ``prepare`` runs under the lock after it. It reads the files
    again and checks the input, raising before anything is written, and returns the
    operation's result with the change to make, or ``None`` to write and commit nothing.
    """
    check_git(data)
    data.mkdir(parents=True, exist_ok=True)
    with write_lock(data, lock_timeout):
        check_versions(data, expected)
        result, change = prepare()
        if change is not None:
            written = ensure_repo(data)
            written.extend(change.write())
            commit(data, written, change.message)
    return result


def _creation(based_on: int | None) -> str:
    """Return the history entry of a new task, naming the task it is made from if any."""
    return "作成" if based_on is None else f"作成（{based_on} をもとに）"


def _one_line(label: str, value: str) -> str:
    """Return ``value`` stripped, or raise if it is empty or spans lines."""
    stripped = value.strip()
    if not stripped:
        raise WorqueueError(f"{label}が空です")
    if "\n" in stripped or "\r" in stripped:
        raise WorqueueError(f"{label}に改行は入れられません")
    return stripped


def _shown_tasks(data: Path, queue: list[int], replacing: Task | None = None) -> list[Task]:
    """Read the tasks of ``queue`` and keep those that are not closed.

    ``replacing``, when given, is used in place of the file of the task with its ID
    (a task about to be written).
    """
    tasks = [
        replacing if replacing is not None and task_id == replacing.id else read_task(data, task_id)
        for task_id in queue
    ]
    return [task for task in tasks if task.status not in CLOSED_STATUSES]
