"""Allocating task IDs (``next_id``) and note IDs (``next_note_id``) so that an ID is never reused."""

from collections.abc import Iterable
from pathlib import Path

from worqueue.store.atomic import write_text_atomic
from worqueue.store.errors import WorqueueError
from worqueue.store.note import note_ids
from worqueue.store.task import task_ids

NEXT_ID_FILE = "next_id"
NEXT_NOTE_ID_FILE = "next_note_id"


def next_id(data: Path) -> int:
    """Return the ID for the next task.

    Parameters
    ----------
    data : Path
        The data/ directory.

    Returns
    -------
    int
        The larger of the value in ``next_id`` and the largest ID in ``tasks/`` plus one;
        1 when neither exists.

    Raises
    ------
    WorqueueError
        If ``next_id`` does not hold a positive integer.
    """
    return _next(data, NEXT_ID_FILE, task_ids(data))


def write_next_id(data: Path, value: int) -> Path:
    """Write the ID for the next task.

    Parameters
    ----------
    data : Path
        The data/ directory.
    value : int
        The next ID.

    Returns
    -------
    Path
        The file written.
    """
    return _write(data, NEXT_ID_FILE, value)


def next_note_id(data: Path) -> int:
    """Return the ID for the next note.

    Parameters
    ----------
    data : Path
        The data/ directory.

    Returns
    -------
    int
        The larger of the value in ``next_note_id`` and the largest ID in ``notes/`` plus
        one; 1 when neither exists.

    Raises
    ------
    WorqueueError
        If ``next_note_id`` does not hold a positive integer.
    """
    return _next(data, NEXT_NOTE_ID_FILE, note_ids(data))


def write_next_note_id(data: Path, value: int) -> Path:
    """Write the ID for the next note.

    Parameters
    ----------
    data : Path
        The data/ directory.
    value : int
        The next ID.

    Returns
    -------
    Path
        The file written.
    """
    return _write(data, NEXT_NOTE_ID_FILE, value)


def _next(data: Path, file_name: str, ids: Iterable[int]) -> int:
    """Return the larger of the value in ``data/<file_name>`` and the largest of ``ids`` plus one (1 for neither)."""
    after_files = max(ids, default=0) + 1
    path = data / file_name
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return after_files
    except UnicodeDecodeError:
        raise WorqueueError(f"{file_name}: UTF-8 として読めません") from None
    value = text.strip()
    if not value.isdigit() or int(value) < 1:
        raise WorqueueError(f"{file_name} が 1 以上の整数ではありません: {value!r}")
    return max(after_files, int(value))


def _write(data: Path, file_name: str, value: int) -> Path:
    """Write ``value`` and a newline to ``data/<file_name>``."""
    path = data / file_name
    write_text_atomic(path, f"{value}\n")
    return path
