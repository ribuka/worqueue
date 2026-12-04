"""Operations on the buckets of data/ (list, show, rename).

They are list_buckets, show_bucket, and rename_bucket. A bucket is a name that
tasks or notes have, at most one per task or note; no file defines them. Writing
ones lock, read, write, and commit as one step.
"""

from collections import Counter
from dataclasses import dataclass, replace
from pathlib import Path

from worqueue.store.errors import BucketExistsError, WorqueueError
from worqueue.store.lock import LOCK_TIMEOUT_SECONDS
from worqueue.store.note import Note, all_notes, write_note
from worqueue.store.task import Task, all_tasks, check_bucket, write_task
from worqueue.store.writing import Change, write_locked


@dataclass(frozen=True)
class Bucket:
    """A bucket: its name and how many tasks and notes have it.

    Attributes
    ----------
    name : str
        The name.
    count : int
        The number of tasks in ``tasks/`` (closed ones too) with it.
    note_count : int
        The number of notes in ``notes/`` (archived ones too) with it.
    """

    name: str
    count: int
    note_count: int

    def summary(self) -> dict[str, object]:
        """Return the bucket's JSON object.

        Returns
        -------
        dict
            ``{"name", "count", "note_count"}``.
        """
        return {"name": self.name, "count": self.count, "note_count": self.note_count}


def list_buckets(data: Path) -> list[Bucket]:
    """Return the buckets of all the tasks and notes, with how many tasks and notes have each.

    Reads only: takes no lock and creates nothing.

    Parameters
    ----------
    data : Path
        The data/ directory. It may not exist.

    Returns
    -------
    list of Bucket
        Each bucket of a task in ``tasks/`` (closed ones too) or a note in ``notes/``
        (archived ones too), in the order of the names. Tasks and notes without a
        bucket are not counted.

    Raises
    ------
    WorqueueError
        If a task file or a note file is malformed.
    """
    counts = Counter(task.bucket for task in all_tasks(data) if task.bucket is not None)
    note_counts = Counter(note.bucket for note in all_notes(data) if note.bucket is not None)
    return [Bucket(name, counts[name], note_counts[name]) for name in sorted(counts.keys() | note_counts.keys())]


def show_bucket(data: Path, name: str) -> Bucket:
    """Return one bucket, with how many tasks and notes have it.

    Reads only: takes no lock and creates nothing.

    Parameters
    ----------
    data : Path
        The data/ directory. It may not exist.
    name : str
        The bucket's name, checked as ``check_bucket`` does. A name that no task or
        note has is a bucket with counts of 0.

    Returns
    -------
    Bucket
        The bucket.

    Raises
    ------
    WorqueueError
        If the name is invalid or a task file or a note file is malformed.
    """
    name = check_bucket(name)
    return Bucket(name, _count(name, all_tasks(data)), _count(name, all_notes(data)))


def rename_bucket(
    data: Path,
    old: str,
    new: str,
    merge: bool,
    lock_timeout: float = LOCK_TIMEOUT_SECONDS,
) -> tuple[list[int], list[int], bool]:
    """Rename a bucket on every task (closed ones too) and note (archived ones too), in one commit.

    No task's history is written. The same name writes and commits nothing. The
    task and note files are read again under the lock, so no versions are checked.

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
        If a name is invalid, no task or note has ``old``, a task file or a note
        file is malformed, git is unusable, the lock is not acquired, or the commit
        fails. ``BucketExistsError`` (a subclass) if a task or a note has ``new``
        and ``merge`` is false.
    """
    old = check_bucket(old)
    new = check_bucket(new)
    if new == old:
        return [], [], False

    def prepare() -> tuple[tuple[list[int], list[int], bool], Change]:
        tasks = all_tasks(data)
        notes = all_notes(data)
        if _count(old, tasks) + _count(old, notes) == 0:
            raise WorqueueError(f"バケット {old} がありません")
        exists = _count(new, tasks) + _count(new, notes) > 0
        if exists and not merge:
            raise BucketExistsError(f"バケット {new} はもうあります")
        changed = sorted((replace(task, bucket=new) for task in tasks if task.bucket == old), key=lambda task: task.id)
        changed_notes = sorted((replace(note, bucket=new) for note in notes if note.bucket == old), key=lambda note: note.id)

        def write() -> list[Path]:
            return [*(write_task(data, task) for task in changed), *(write_note(data, note) for note in changed_notes)]

        message = f"bucket {'merge' if exists else 'rename'} {old} → {new}"
        return ([task.id for task in changed], [note.id for note in changed_notes], exists), Change(write, message)

    return write_locked(data, lock_timeout, prepare)


def _count(name: str, items: list[Task] | list[Note]) -> int:
    """Return how many of ``items`` (tasks or notes) have the bucket ``name``."""
    return sum(item.bucket == name for item in items)
