"""Operations on the labels of data/ (list, show, existing, edit, rename, delete).

They are list_labels, show_label, existing_label, edit_label (links and color),
rename_label, and delete_label. A label is a name that tasks have, with its links and
color in ``labels.yml``. Writing ones lock, read, write, and commit as one step.
"""

from collections import Counter
from dataclasses import dataclass, replace
from pathlib import Path

from worqueue.store.errors import LabelExistsError, WorqueueError
from worqueue.store.labels import LabelSettings, check_color, read_labels, write_labels
from worqueue.store.list_edit import (
    check_list_options,
    edited_list,
    link_change,
    link_conflict,
    resolved_links,
)
from worqueue.store.lock import LOCK_TIMEOUT_SECONDS
from worqueue.store.task import (
    Link,
    Task,
    all_tasks,
    check_label,
    check_link,
    checked_links,
    write_task,
)
from worqueue.store.versions import FileVersion
from worqueue.store.writing import Change, write_locked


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
    counts = Counter(label for task in all_tasks(data) for label in task.labels)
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
    return _label(name, _count(name, all_tasks(data)), read_labels(data))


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
    tasks = all_tasks(data)
    labels = read_labels(data)
    _check_label_exists(name, tasks, labels)
    return _label(name, _count(name, tasks), labels)


def _count(name: str, tasks: list[Task]) -> int:
    """Return how many of ``tasks`` have the label ``name``."""
    return sum(name in task.labels for task in tasks)


def _label(name: str, count: int, labels: dict[str, LabelSettings]) -> Label:
    """Return the label ``name`` that ``count`` tasks have, with its links and color of ``labels.yml`` as read."""
    settings = labels.get(name, LabelSettings())
    return Label(name, count, settings.links, settings.color)


def _check_label_exists(name: str, tasks: list[Task], labels: dict[str, LabelSettings]) -> None:
    """Raise ``ラベル <名前> がありません`` unless a task has the label or ``labels.yml`` holds it."""
    if name not in labels and _count(name, tasks) == 0:
        raise WorqueueError(f"ラベル {name} がありません")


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
    check_list_options("links", link_change(change), link_conflict)

    def prepare() -> tuple[tuple[LabelSettings, tuple[str, ...]], Change | None]:
        labels = read_labels(data)
        current = labels.get(name, LabelSettings())
        after = LabelSettings(
            edited_list(current.links, link_change(resolved_links(change, current.links))),
            None if change.clear_color else change.color or current.color,
        )
        changed = tuple(key for key in LABEL_CHANGES if getattr(after, key) != getattr(current, key))
        if not changed:
            return (current, ()), None
        message = f"label {name}: {'、'.join(LABEL_CHANGES[key] for key in changed)}"
        return (after, changed), Change(lambda: [write_labels(data, {**labels, name: after})], message)

    return write_locked(data, lock_timeout, prepare, expected)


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

    def prepare() -> tuple[tuple[list[int], bool], Change | None]:
        tasks = all_tasks(data)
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

    return write_locked(data, lock_timeout, prepare, expected)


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

    def prepare() -> tuple[list[int], Change | None]:
        tasks = all_tasks(data)
        labels = read_labels(data)
        _check_label_exists(name, tasks, labels)
        changed = [
            replace(task, labels=tuple(label for label in task.labels if label != name))
            for task in tasks
            if name in task.labels
        ]
        kept = {label: settings for label, settings in labels.items() if label != name} if name in labels else None
        return _label_tasks_change(data, changed, kept, f"label delete {name}")

    return write_locked(data, lock_timeout, prepare, expected)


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
) -> tuple[list[int], "Change"]:
    """Return the IDs of ``tasks`` and the change that writes them and, unless None, ``labels.yml``."""
    tasks = sorted(tasks, key=lambda task: task.id)

    def write() -> list[Path]:
        written = [write_task(data, task) for task in tasks]
        if labels is not None:
            written.append(write_labels(data, labels))
        return written

    return [task.id for task in tasks], Change(write, message)
