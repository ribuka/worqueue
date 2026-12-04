"""Tests of allocating task IDs and note IDs."""

from pathlib import Path

import pytest

from worqueue.store.errors import WorqueueError
from worqueue.store.ids import next_id, next_note_id, write_next_id, write_next_note_id


def make_task_file(data: Path, task_id: int) -> None:
    """Create an (empty) task file; ``next_id`` looks only at the names."""
    (data / "tasks").mkdir(parents=True, exist_ok=True)
    (data / "tasks" / f"{task_id}.md").write_text("", encoding="utf-8")


def test_next_id_starts_at_one(data: Path) -> None:
    """``next_id`` starts at one."""
    assert next_id(data) == 1


def test_next_id_uses_the_file(data: Path) -> None:
    """``next_id`` uses the file."""
    data.mkdir()
    write_next_id(data, 43)

    assert (data / "next_id").read_bytes() == b"43\n"
    assert next_id(data) == 43


def test_next_id_follows_task_files_without_the_file(data: Path) -> None:
    """``next_id`` follows task files without the file."""
    make_task_file(data, 5)

    assert next_id(data) == 6


@pytest.mark.parametrize(("stored", "expected"), [(3, 6), (9, 9)])
def test_next_id_takes_the_larger(data: Path, stored: int, expected: int) -> None:
    """``next_id`` takes the larger."""
    make_task_file(data, 5)
    write_next_id(data, stored)

    assert next_id(data) == expected


@pytest.mark.parametrize("text", ["", "abc\n", "0\n", "-1\n"])
def test_next_id_rejects_a_bad_file(data: Path, text: str) -> None:
    """``next_id`` rejects a bad file."""
    data.mkdir()
    (data / "next_id").write_text(text, encoding="utf-8")

    with pytest.raises(WorqueueError, match="next_id"):
        next_id(data)


def make_note_file(data: Path, note_id: int) -> None:
    """Create an (empty) note file; ``next_note_id`` looks only at the names."""
    (data / "notes").mkdir(parents=True, exist_ok=True)
    (data / "notes" / f"{note_id}.md").write_text("", encoding="utf-8")


def test_next_note_id_starts_at_one_apart_from_the_tasks(data: Path) -> None:
    """Notes are numbered apart from the tasks: tasks and ``next_id`` do not move it."""
    make_task_file(data, 5)
    write_next_id(data, 9)

    assert next_note_id(data) == 1


def test_next_note_id_follows_the_file_and_the_note_files(data: Path) -> None:
    """Without ``next_note_id`` it follows ``notes/``; with it, the larger counts, as ``next_id`` does."""
    make_note_file(data, 3)
    assert next_note_id(data) == 4

    write_next_note_id(data, 7)
    assert (data / "next_note_id").read_bytes() == b"7\n"
    assert next_note_id(data) == 7
    assert next_id(data) == 1


def test_next_note_id_rejects_a_bad_file(data: Path) -> None:
    """A value that is not a positive integer names ``next_note_id``."""
    data.mkdir()
    (data / "next_note_id").write_text("0\n", encoding="utf-8")

    with pytest.raises(WorqueueError, match="next_note_id が 1 以上の整数ではありません"):
        next_note_id(data)
