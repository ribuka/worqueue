"""Operations on the tasks of data/ (add, list, show, log, close, move, edit, ...).

They are add, list(_closed), show, dependency_tasks, suggest, graph, log, close,
move, and edit. Writing ones lock, read, write, and commit as one step.
``TaskFilter`` is the condition that ``wq list`` and the closed tasks of the Web UI
narrow tasks by.
"""

from dataclasses import dataclass, replace
from datetime import date, datetime
from pathlib import Path
from typing import Literal

from worqueue.store.config import load_config
from worqueue.store.errors import WorqueueError
from worqueue.store.ids import next_id, write_next_id
from worqueue.store.images import NewImage, place_images, write_images
from worqueue.store.list_edit import (
    ListEdit,
    check_list_options,
    difference,
    edited_list,
    itself,
    link_change,
    link_conflict,
    resolved_links,
)
from worqueue.store.lock import LOCK_TIMEOUT_SECONDS
from worqueue.store.note import Note, existing_note, write_note
from worqueue.store.queue import read_queue, write_queue
from worqueue.store.suggest import Suggestion, judge_queue
from worqueue.store.task import (
    CLOSED_STATUSES,
    HISTORY_HEADING,
    KINDS,
    MY_ASSIGNEE,
    NO_BUCKET,
    OPEN_STATUSES,
    STATUSES,
    Link,
    Task,
    all_tasks,
    append_history,
    body_of,
    check_bucket,
    check_link,
    checked_labels,
    checked_links,
    history_line,
    initial_markdown,
    read_task,
    replace_body,
    task_path,
    write_task,
)
from worqueue.store.versions import FileVersion
from worqueue.store.writing import Change, write_locked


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
    bucket : str or None
        Bucket name, checked as ``check_bucket`` does. None for none.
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
    note : int or None
        ID of an existing note (archived or not) this task is made from, for the history
        entry ``作成（メモ <ID> をもとに）``; the task's ID is added to the end of the
        note's ``tasks`` unless already there. Not with ``based_on``. None for none.
    images : tuple of NewImage
        Images the body refers to by pending references, saved as ``place_images`` does.
    """

    title: str
    kind: str
    assignee: str = MY_ASSIGNEE
    bucket: str | None = None
    due: date | None = None
    depends_on: tuple[int, ...] = ()
    labels: tuple[str, ...] = ()
    links: tuple[Link, ...] = ()
    status: str = "todo"
    body: str = ""
    based_on: int | None = None
    note: int | None = None
    images: tuple[NewImage, ...] = ()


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
        If the title, the bucket, a label, or a link is invalid, a dependency, the task it is based on,
        or the note it is made from does not exist, an image the body refers to is invalid, data/ is
        malformed, git is unusable, the lock is not acquired, or the commit fails.
    ValueError
        If ``new`` sets both ``based_on`` and ``note``.
    """
    title = one_line("タイトル", new.title)
    assignee = one_line("担当", new.assignee)
    bucket = None if new.bucket is None else check_bucket(new.bucket)
    labels = checked_labels(new.labels)
    links = checked_links(new.links)
    if new.kind not in KINDS:
        raise WorqueueError(f"種別は {', '.join(KINDS)} のどれかにしてください: {new.kind}")
    if new.status not in OPEN_STATUSES:
        raise WorqueueError(f"作るタスクの状態は todo, doing, waiting のどれかにしてください: {new.status}")
    if new.based_on is not None and new.note is not None:
        raise ValueError("cannot set both based_on and note")

    def prepare() -> tuple[tuple[Task, int], Change]:
        depends_on = tuple(dict.fromkeys(new.depends_on))
        for dependency in depends_on:
            if not task_path(data, dependency).is_file():
                raise WorqueueError(f"タスク {dependency} がありません")
        if new.based_on is not None and not task_path(data, new.based_on).is_file():
            raise WorqueueError(f"タスク {new.based_on} がありません")
        note = None if new.note is None else existing_note(data, new.note)
        queue = read_queue(data)
        position = len(_shown_tasks(data, queue)) + 1
        body, images = place_images(data, new.body.strip(), new.images, now)
        task = Task(
            id=next_id(data),
            title=title,
            status=new.status,
            kind=new.kind,
            assignee=assignee,
            bucket=bucket,
            due=new.due,
            depends_on=depends_on,
            labels=labels,
            links=links,
            created=now.astimezone().replace(microsecond=0).isoformat(),
            markdown=initial_markdown(body, now, _creation(new.based_on, new.note)),
        )

        def write() -> list[Path]:
            return [
                *write_images(images),
                write_task(data, task),
                *([] if note is None else [write_note(data, _with_task(note, task.id))]),
                write_next_id(data, task.id + 1),
                write_queue(data, [*queue, task.id]),
            ]

        return (task, position), Change(write, f"add {task.id}: {task.title}")

    return write_locked(data, lock_timeout, prepare)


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
    return [task for task in all_tasks(data) if task.status in CLOSED_STATUSES]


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
    bucket : str or None
        The exact bucket.
    no_bucket : bool
        The task must have no bucket. Not with ``bucket``.
    kind : str or None
        The kind.
    status : str or None
        The status.
    search : str or None
        Text the title must hold, compared after ``str.casefold``.
    """

    labels: tuple[str, ...] = ()
    assignee: str | None = None
    bucket: str | None = None
    no_bucket: bool = False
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
            True if it has all ``labels``, equals each of ``assignee``, ``bucket``,
            ``kind``, and ``status`` given, has no bucket if ``no_bucket``, and its
            title holds ``search`` (if given).
        """
        return (
            all(label in task.labels for label in self.labels)
            and self.assignee in (None, task.assignee)
            and self.bucket in (None, task.bucket)
            and not (self.no_bucket and task.bucket is not None)
            and self.kind in (None, task.kind)
            and self.status in (None, task.status)
            and (self.search is None or self.search.casefold() in task.title.casefold())
        )


def checked_filter(
    labels: tuple[str, ...] = (),
    assignee: str | None = None,
    bucket: str | None = None,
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
    bucket : str or None
        Bucket. Surrounding whitespace is removed; ``None`` (the text) means
        the tasks without a bucket.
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
        If a label, the assignee, the bucket, or the search text is empty after stripping, or
        the kind or status is not one of its values.
    """
    if kind is not None and kind not in KINDS:
        raise WorqueueError(f"種別は {', '.join(KINDS)} のどれかにしてください: {kind}")
    if status is not None and status not in STATUSES:
        raise WorqueueError(f"状態は {', '.join(STATUSES)} のどれかにしてください: {status}")
    bucket = None if bucket is None else filled("バケット", bucket)
    return TaskFilter(
        labels=tuple(filled("ラベル", label) for label in labels),
        assignee=None if assignee is None else filled("担当", assignee),
        bucket=None if bucket == NO_BUCKET else bucket,
        no_bucket=bucket == NO_BUCKET,
        kind=kind,
        status=status,
        search=None if search is None else filled("検索の文字", search),
    )


def filled(label: str, value: str) -> str:
    """Return a value a person or an agent typed, stripped, or raise if nothing is left.

    Parameters
    ----------
    label : str
        What the value is, for the message.
    value : str
        The value as given.

    Returns
    -------
    str
        ``value`` without surrounding whitespace.

    Raises
    ------
    WorqueueError
        ``<label>が空です`` if the stripped value is empty.
    """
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
    content = one_line("内容", content)

    def prepare() -> tuple[tuple[Task, int | None], Change]:
        task = _with_history(_existing_task(data, task_id), now, content)
        position = _position(_shown_ids(data, read_queue(data)), task_id)
        return (task, position), Change(lambda: [write_task(data, task)], f"log {task_id}: {content}")

    return write_locked(data, lock_timeout, prepare, expected)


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
    reason = None if reason is None else one_line("理由", reason)
    entry = _CLOSE_ENTRIES[status]

    def prepare() -> tuple[Task, Change]:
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

        return task, Change(write, f"close {task_id} ({status}): {task.title}")

    return write_locked(data, lock_timeout, prepare, expected)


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
    reason = None if reason is None else one_line("理由", reason)

    def prepare() -> tuple[tuple[Task, int, int], Change | None]:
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

        return (task, start, end), Change(write, f"move {task_id}: {start} → {end}")

    return write_locked(data, lock_timeout, prepare, expected)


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
    bucket : str or None
        New bucket, checked as ``check_bucket`` does.
    clear_bucket : bool
        Remove the bucket. Not with ``bucket``.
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
    images : tuple of NewImage
        Images ``body`` refers to by pending references, saved as ``place_images`` does.
        Ignored without ``body``.
    """

    title: str | None = None
    status: str | None = None
    kind: str | None = None
    assignee: str | None = None
    bucket: str | None = None
    clear_bucket: bool = False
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
    images: tuple[NewImage, ...] = ()


EDIT_FIELDS = ("title", "status", "kind", "assignee", "bucket", "due", "depends_on", "labels", "links", "body")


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
# How a field written with its values shows no value, when not ``なし``: no bucket is shown as ``None``.
_NONE_TEXTS = {"bucket": NO_BUCKET}
_FIELD_LABELS = {
    "title": "タイトル",
    "status": "状態",
    "kind": "種別",
    "assignee": "担当",
    "bucket": "バケット",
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
        exist, or makes a cycle, an image the body refers to is invalid, the task does
        not exist, data/ is malformed, git is
        unusable, the lock is not acquired, or the commit fails.
        ``StaleError`` (a subclass) if a file of ``expected`` changed.
    ValueError
        If ``edit`` sets both ``bucket`` and ``clear_bucket``, both ``due`` and ``clear_due``, both ``remove_depends_on``
        and ``clear_depends_on``, or ``depends_on`` with another dependency option,
        or the same for the labels or the links.
    """
    edit = replace(
        edit,
        title=_optional_one_line("タイトル", edit.title),
        assignee=_optional_one_line("担当", edit.assignee),
        bucket=None if edit.bucket is None else check_bucket(edit.bucket),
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

    def prepare() -> tuple[EditResult, Change | None]:
        task = _existing_task(data, task_id)
        resolved = _resolved(edit, task)
        _check_new_dependencies(data, task_id, resolved.add_depends_on)
        images: list[tuple[Path, bytes]] = []
        if resolved.body is not None:
            body, images = place_images(data, resolved.body, resolved.images, now)
            resolved = replace(resolved, body=body)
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
            written = [*write_images(images), write_task(data, edited)]
            if reopened:
                written.append(write_queue(data, new_queue))
            return written

        result = EditResult(edited, position, changed, description)
        return result, Change(write, f"edit {task_id}: {description}")

    return write_locked(data, lock_timeout, prepare, expected)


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
    if edit.bucket is not None and edit.clear_bucket:
        raise ValueError("cannot set both bucket and clear_bucket")
    if edit.due is not None and edit.clear_due:
        raise ValueError("cannot set both due and clear_due")
    check_list_options(
        "depends_on",
        _dependency_change(edit),
        lambda dependency: f"タスク {dependency} を依存先に足しつつ外すことはできません",
    )
    check_list_options("labels", _label_change(edit), lambda label: f"ラベル {label} を足しつつ外すことはできません")
    check_list_options("links", link_change(edit), link_conflict)
    if edit.status is not None and edit.status not in OPEN_STATUSES:
        raise WorqueueError(f"状態は {', '.join(OPEN_STATUSES)} のどれかにしてください: {edit.status}")
    if edit.kind is not None and edit.kind not in KINDS:
        raise WorqueueError(f"種別は {', '.join(KINDS)} のどれかにしてください: {edit.kind}")


def _dependency_change(edit: TaskEdit) -> ListEdit[int, int]:
    """Return how ``edit`` changes ``depends_on``."""
    return ListEdit(edit.add_depends_on, edit.remove_depends_on, edit.clear_depends_on, edit.depends_on, itself)


def _label_change(edit: TaskEdit) -> ListEdit[str, str]:
    """Return how ``edit`` changes ``labels``."""
    return ListEdit(edit.add_labels, edit.remove_labels, edit.clear_labels, edit.labels, itself)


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
        bucket=None if edit.clear_bucket else task.bucket if edit.bucket is None else edit.bucket,
        due=None if edit.clear_due else task.due if edit.due is None else edit.due,
        depends_on=edited_list(task.depends_on, _dependency_change(edit)),
        labels=edited_list(task.labels, _label_change(edit)),
        links=edited_list(task.links, link_change(edit)),
        markdown=markdown,
    )


def _resolved(edit: TaskEdit, task: Task) -> TaskEdit:
    """Return ``edit`` with the whole ``depends_on``, ``labels``, and ``links`` turned into what to remove and add."""
    if edit.depends_on is not None:
        add, remove = difference(task.depends_on, _dependency_change(edit))
        edit = replace(edit, depends_on=None, add_depends_on=add, remove_depends_on=remove)
    if edit.labels is not None:
        add, remove = difference(task.labels, _label_change(edit))
        edit = replace(edit, labels=None, add_labels=add, remove_labels=remove)
    return resolved_links(edit, task.links)


def _field_value(task: Task, name: str) -> object:
    """Return the value of one of ``EDIT_FIELDS``; the body is the Markdown."""
    return task.markdown if name == "body" else getattr(task, name)


def _describe_change(name: str, before: Task, after: Task) -> str:
    """Return how one field changed, as written in the history and the commit message."""
    if name in _UNDESCRIBED_FIELDS:
        return _UNDESCRIBED_FIELDS[name]
    none_text = _NONE_TEXTS.get(name, "なし")
    before_text = _field_text(getattr(before, name), none_text)
    after_text = _field_text(getattr(after, name), none_text)
    return f"{_FIELD_LABELS[name]} {before_text} → {after_text}"


def _field_text(value: object, none_text: str) -> str:
    """Return a field's value as text: ``none_text`` for none, IDs or label names joined by ``, ``."""
    if value is None or value == ():
        return none_text
    if isinstance(value, tuple):
        return ", ".join(str(v) for v in value)
    return str(value)


def _optional_one_line(label: str, value: str | None) -> str | None:
    """Return None for None, else ``value`` checked as ``_one_line`` does."""
    return None if value is None else one_line(label, value)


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


def _creation(based_on: int | None, note: int | None) -> str:
    """Return the history entry of a new task, naming the task or the note it is made from if any."""
    if note is not None:
        return f"作成（メモ {note} をもとに）"
    return "作成" if based_on is None else f"作成（{based_on} をもとに）"


def _with_task(note: Note, task_id: int) -> Note:
    """Return ``note`` with ``task_id`` at the end of its tasks, unless already there."""
    return note if task_id in note.tasks else replace(note, tasks=(*note.tasks, task_id))


def one_line(label: str, value: str) -> str:
    """Return a one-line value (a title, a reason), stripped, or raise if it is empty or spans lines.

    Parameters
    ----------
    label : str
        What the value is, for the messages.
    value : str
        The value as given.

    Returns
    -------
    str
        ``value`` without surrounding whitespace.

    Raises
    ------
    WorqueueError
        ``<label>が空です`` or ``<label>に改行は入れられません``.
    """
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
