"""One write operation on data/: check git, lock, check the versions, prepare, write, and commit."""

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from worqueue.store.lock import write_lock
from worqueue.store.repo import check_git, commit, ensure_repo
from worqueue.store.versions import FileVersion, check_versions


@dataclass(frozen=True)
class Change:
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


def write_locked[T](
    data: Path,
    lock_timeout: float,
    prepare: Callable[[], tuple[T, Change | None]],
    expected: tuple[FileVersion, ...] = (),
) -> T:
    """Run one write operation: check git, lock, check the versions, prepare, write, and commit.

    ``expected`` is checked first under the lock, raising ``StaleError`` before
    anything is written. ``prepare`` runs under the lock after it. It reads the files
    again and checks the input, raising before anything is written, and returns the
    operation's result with the change to make, or ``None`` to write and commit nothing.

    Parameters
    ----------
    data : Path
        The data/ directory. Created if missing.
    lock_timeout : float
        Seconds to wait for the write lock.
    prepare : Callable
        Returns the operation's result and the change to make, or ``None``.
    expected : tuple of FileVersion
        Versions of the files the caller read, checked under the lock first.

    Returns
    -------
    T
        The result ``prepare`` returned.

    Raises
    ------
    WorqueueError
        If git is unusable, the lock is not acquired, ``prepare`` raises it, or the
        commit fails. ``StaleError`` (a subclass) if a file of ``expected`` changed.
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
