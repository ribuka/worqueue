"""Operations on the buckets of data/ (list, show, edit, rename).

They are list_buckets, show_bucket, edit_bucket (links), and rename_bucket. A
bucket is a name that tasks or notes have, at most one per task or note, or that
``buckets.yml`` holds, with its links in ``buckets.yml``. Writing ones lock, read,
write, and commit as one step.
"""

from collections import Counter
from dataclasses import dataclass, replace
from pathlib import Path

from worqueue.store.buckets import read_buckets, write_buckets
from worqueue.store.errors import BucketExistsError, WorqueueError
from worqueue.store.list_edit import (
    check_list_options,
    edited_list,
    link_change,
    link_conflict,
    merged_links,
    resolved_links,
)
from worqueue.store.lock import LOCK_TIMEOUT_SECONDS
from worqueue.store.note import Note, all_notes, write_note
from worqueue.store.task import (
    Link,
    Task,
    all_tasks,
    check_bucket,
    check_link,
    checked_links,
    write_task,
)
from worqueue.store.versions import FileVersion
from worqueue.store.writing import Change, write_locked


@dataclass(frozen=True)
class Bucket:
    """A bucket: how many tasks and notes have it, and its links.

    Attributes
    ----------
    name : str
        The name.
    count : int
        The number of tasks in ``tasks/`` (closed ones too) with it.
    note_count : int
        The number of notes in ``notes/`` (archived ones too) with it.
    links : tuple of Link
        Its links in ``buckets.yml``, in their order.
    """

    name: str
    count: int
    note_count: int
    links: tuple[Link, ...]

    def summary(self) -> dict[str, object]:
        """Return the bucket's JSON object.

        Returns
        -------
        dict
            ``{"name", "count", "note_count", "links"}``, each link as
            ``Link.summary`` returns it.
        """
        return {
            "name": self.name,
            "count": self.count,
            "note_count": self.note_count,
            "links": [link.summary() for link in self.links],
        }


def list_buckets(data: Path) -> list[Bucket]:
    """Return the buckets of all the tasks and notes and of ``buckets.yml``, with their counts and links.

    Reads only: takes no lock and creates nothing.

    Parameters
    ----------
    data : Path
        The data/ directory. It may not exist.

    Returns
    -------
    list of Bucket
        Each bucket of a task in ``tasks/`` (closed ones too), of a note in
        ``notes/`` (archived ones too), or in ``buckets.yml`` (a count of 0 when no
        task or note has it), in the order of the names. Tasks and notes without a
        bucket are not counted.

    Raises
    ------
    WorqueueError
        If a task file, a note file, or ``buckets.yml`` is malformed.
    """
    counts = Counter(task.bucket for task in all_tasks(data) if task.bucket is not None)
    note_counts = Counter(note.bucket for note in all_notes(data) if note.bucket is not None)
    buckets = read_buckets(data)
    names = sorted(counts.keys() | note_counts.keys() | buckets.keys())
    return [Bucket(name, counts[name], note_counts[name], buckets.get(name, ())) for name in names]


def show_bucket(data: Path, name: str) -> Bucket:
    """Return one bucket, with how many tasks and notes have it, and its links.

    Reads only: takes no lock and creates nothing.

    Parameters
    ----------
    data : Path
        The data/ directory. It may not exist.
    name : str
        The bucket's name, checked as ``check_bucket`` does. A name that no task or
        note has and ``buckets.yml`` does not hold is a bucket with counts of 0 and
        no links.

    Returns
    -------
    Bucket
        The bucket.

    Raises
    ------
    WorqueueError
        If the name is invalid, or a task file, a note file, or ``buckets.yml`` is malformed.
    """
    name = check_bucket(name)
    links = read_buckets(data).get(name, ())
    return Bucket(name, _count(name, all_tasks(data)), _count(name, all_notes(data)), links)


@dataclass(frozen=True)
class BucketEdit:
    """How ``edit_bucket`` changes a bucket's links (as ``LabelEdit`` changes a label's).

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
    """

    add_links: tuple[Link, ...] = ()
    remove_links: tuple[str, ...] = ()
    clear_links: bool = False
    links: tuple[Link, ...] | None = None


def edit_bucket(
    data: Path,
    name: str,
    change: BucketEdit,
    lock_timeout: float = LOCK_TIMEOUT_SECONDS,
    *,
    expected: tuple[FileVersion, ...] = (),
) -> tuple[tuple[Link, ...], bool]:
    """Change a bucket's links in ``buckets.yml`` and commit it.

    Changing nothing writes and commits nothing. No task's history is written.

    Parameters
    ----------
    data : Path
        The data/ directory.
    name : str
        The bucket's name, checked as ``check_bucket`` does. No task or note needs
        to have it.
    change : BucketEdit
        How to change the links. Every link and location is checked as
        ``check_link`` does.
    lock_timeout : float
        Seconds to wait for the write lock.
    expected : tuple of FileVersion
        Versions of the files the caller read, checked under the lock first.

    Returns
    -------
    tuple of (tuple of Link, bool)
        The bucket's links after the change, and whether they changed.

    Raises
    ------
    WorqueueError
        If the name or a link is invalid, a location is both added and removed,
        ``buckets.yml`` is malformed, git is unusable, the lock is not acquired, or
        the commit fails. ``StaleError`` (a subclass) if a file of ``expected``
        changed.
    ValueError
        If ``change`` sets both ``remove_links`` and ``clear_links``, or ``links``
        with another link option.
    """
    name = check_bucket(name)
    change = replace(
        change,
        add_links=checked_links(change.add_links),
        remove_links=tuple(dict.fromkeys(check_link(url).url for url in change.remove_links)),
        links=None if change.links is None else checked_links(change.links),
    )
    check_list_options("links", link_change(change), link_conflict)

    def prepare() -> tuple[tuple[tuple[Link, ...], bool], Change | None]:
        buckets = read_buckets(data)
        current = buckets.get(name, ())
        after = edited_list(current, link_change(resolved_links(change, current)))
        if after == current:
            return (current, False), None
        message = f"bucket {name}: リンクを変更"
        return (after, True), Change(lambda: [write_buckets(data, {**buckets, name: after})], message)

    return write_locked(data, lock_timeout, prepare, expected)


def rename_bucket(
    data: Path,
    old: str,
    new: str,
    merge: bool,
    lock_timeout: float = LOCK_TIMEOUT_SECONDS,
) -> tuple[list[int], list[int], bool]:
    """Rename a bucket on every task (closed ones too), every note (archived ones too), and in ``buckets.yml``, in one commit.

    Merging into a bucket of ``buckets.yml`` puts the links of ``old`` whose
    location ``new`` lacks after those of ``new``. No task's history is written.
    The same name writes and commits nothing. The task and note files and
    ``buckets.yml`` are read again under the lock, so no versions are checked.

    Parameters
    ----------
    data : Path
        The data/ directory.
    old : str
        The bucket's name, checked as ``check_bucket`` does.
    new : str
        Its new name, checked as ``check_bucket`` does.
    merge : bool
        Whether ``new`` may already be a bucket (then the two become one).
    lock_timeout : float
        Seconds to wait for the write lock.

    Returns
    -------
    tuple of (list of int, list of int, bool)
        The IDs of the tasks changed and of the notes changed, each the smallest
        first, and whether ``new`` was already a bucket (the two were merged).

    Raises
    ------
    WorqueueError
        If a name is invalid, ``old`` is not a bucket, a task file, a note file, or
        ``buckets.yml`` is malformed, git is unusable, the lock is not acquired, or
        the commit fails. ``BucketExistsError`` (a subclass) if ``new`` is a bucket
        and ``merge`` is false.
    """
    old = check_bucket(old)
    new = check_bucket(new)
    if new == old:
        return [], [], False

    def prepare() -> tuple[tuple[list[int], list[int], bool], Change]:
        tasks = all_tasks(data)
        notes = all_notes(data)
        buckets = read_buckets(data)
        if old not in buckets and _count(old, tasks) + _count(old, notes) == 0:
            raise WorqueueError(f"バケット {old} がありません")
        exists = new in buckets or _count(new, tasks) + _count(new, notes) > 0
        if exists and not merge:
            raise BucketExistsError(f"バケット {new} はもうあります")
        changed = sorted((replace(task, bucket=new) for task in tasks if task.bucket == old), key=lambda task: task.id)
        changed_notes = sorted((replace(note, bucket=new) for note in notes if note.bucket == old), key=lambda note: note.id)
        kept = None
        if old in buckets:
            kept = {bucket: links for bucket, links in buckets.items() if bucket != old}
            kept[new] = merged_links(buckets.get(new, ()), buckets[old])

        def write() -> list[Path]:
            written = [*(write_task(data, task) for task in changed), *(write_note(data, note) for note in changed_notes)]
            if kept is not None:
                written.append(write_buckets(data, kept))
            return written

        message = f"bucket {'merge' if exists else 'rename'} {old} → {new}"
        return ([task.id for task in changed], [note.id for note in changed_notes], exists), Change(write, message)

    return write_locked(data, lock_timeout, prepare)


def _count(name: str, items: list[Task] | list[Note]) -> int:
    """Return how many of ``items`` (tasks or notes) have the bucket ``name``."""
    return sum(item.bucket == name for item in items)
