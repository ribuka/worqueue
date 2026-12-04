"""The note type and reading and writing note files (``notes/<ID>.md``).

A note is a one-off record (a meeting, a mail) apart from the tasks: no status, no
queue, and no history. ``all_notes`` reads every note file of ``notes/``.
"""

from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path

import yaml

from worqueue.store.atomic import write_text_atomic
from worqueue.store.errors import WorqueueError
from worqueue.store.task import (
    FRONT_MATTER_FENCE,
    InvalidFileError,
    Link,
    bucket_field,
    created_field,
    labels_field,
    link_fields,
    links_field,
    one_line_field,
    parse_file,
    read_front_matter,
)

NOTES_DIR = "notes"
FIELD_NAMES = ("title", "date", "people", "bucket", "labels", "tasks", "links", "archived", "created")


@dataclass(frozen=True)
class Note:
    """A note: the front matter fields and the body after them.

    Attributes
    ----------
    id : int
        Note ID, the stem of the file name. Numbered apart from the tasks.
    title : str
        One-line name.
    date : date
        The day of the meeting or the mail.
    people : tuple of str
        The people in it, in the order they were added, each as ``check_person`` returns it.
    bucket : str or None
        The bucket's name as ``check_bucket`` returns it, or None for none.
    labels : tuple of str
        Label names in the order they were added, each as ``check_label`` returns it.
    tasks : tuple of int
        IDs of the related tasks in the order they were added. A task may have no file
        (deleted by hand).
    links : tuple of Link
        Links in the order they were added, their locations distinct.
    archived : bool
        Whether it is archived (left out of the notes listed by default).
    created : str
        Creation time as an ISO 8601 string with a time zone.
    body : str
        The Markdown after the front matter, stripped.
    """

    id: int
    title: str
    date: date
    people: tuple[str, ...]
    bucket: str | None
    labels: tuple[str, ...]
    tasks: tuple[int, ...]
    links: tuple[Link, ...]
    archived: bool
    created: str
    body: str

    def summary(self) -> dict[str, object]:
        """Return the note's JSON object, without the body.

        Returns
        -------
        dict
            The fields in the order of the documented JSON shape.
        """
        return {
            "id": self.id,
            "title": self.title,
            "date": self.date.isoformat(),
            "people": list(self.people),
            "bucket": self.bucket,
            "labels": list(self.labels),
            "tasks": list(self.tasks),
            "links": [link.summary() for link in self.links],
            "archived": self.archived,
            "created": self.created,
        }

    def brief(self) -> dict[str, object]:
        """Return the note's short JSON object, as the notes of a task list it.

        Returns
        -------
        dict
            ``{"id", "title", "date", "archived"}``.
        """
        return {"id": self.id, "title": self.title, "date": self.date.isoformat(), "archived": self.archived}


def check_person(name: str) -> str:
    """Return a person's name to write, stripped and checked.

    Parameters
    ----------
    name : str
        The name as given.

    Returns
    -------
    str
        ``name`` without surrounding whitespace.

    Raises
    ------
    WorqueueError
        If the stripped name is empty, holds a line break, or holds ``,``.
    """
    stripped = name.strip()
    if not stripped:
        raise WorqueueError("人の名前が空です")
    if "\n" in stripped or "\r" in stripped:
        raise WorqueueError("人の名前に改行は入れられません")
    if "," in stripped:
        raise WorqueueError(f"人の名前に「,」は入れられません: {stripped}")
    return stripped


def note_path(data: Path, note_id: int) -> Path:
    """Return the path of a note's file.

    Parameters
    ----------
    data : Path
        The data/ directory.
    note_id : int
        Note ID.

    Returns
    -------
    Path
        ``data/notes/<ID>.md``.
    """
    return data / NOTES_DIR / f"{note_id}.md"


def note_ids(data: Path) -> list[int]:
    """Return the IDs of the note files in ``data/notes``.

    Parameters
    ----------
    data : Path
        The data/ directory.

    Returns
    -------
    list of int
        IDs of files named ``<digits>.md``, in no particular order.
    """
    notes_dir = data / NOTES_DIR
    if not notes_dir.is_dir():
        return []
    return [int(p.stem) for p in notes_dir.glob("*.md") if p.stem.isdigit()]


def all_notes(data: Path) -> list[Note]:
    """Read every note file in ``notes/``, the largest ID first.

    Parameters
    ----------
    data : Path
        The data/ directory. It may not exist.

    Returns
    -------
    list of Note
        The notes, archived ones too, the largest ID first.

    Raises
    ------
    WorqueueError
        If a note file is malformed.
    """
    return [read_note(data, note_id) for note_id in sorted(note_ids(data), reverse=True)]


def read_note(data: Path, note_id: int) -> Note:
    """Read a note's file.

    Parameters
    ----------
    data : Path
        The data/ directory.
    note_id : int
        Note ID.

    Returns
    -------
    Note
        The note.

    Raises
    ------
    WorqueueError
        If the file is missing or malformed. The message names the file.
    """
    path = note_path(data, note_id)
    return parse_file(
        path, f"{NOTES_DIR}/{path.name}", f"メモ {note_id} のファイルがありません", lambda text: _parse_note(note_id, text)
    )


def existing_note(data: Path, note_id: int) -> Note:
    """Read a note, or raise ``メモ <ID> がありません`` if its file does not exist.

    Parameters
    ----------
    data : Path
        The data/ directory.
    note_id : int
        Note ID.

    Returns
    -------
    Note
        The note.

    Raises
    ------
    WorqueueError
        If the file does not exist or is malformed.
    """
    if not note_path(data, note_id).is_file():
        raise WorqueueError(f"メモ {note_id} がありません")
    return read_note(data, note_id)


def write_note(data: Path, note: Note) -> Path:
    """Write a note's file.

    Parameters
    ----------
    data : Path
        The data/ directory.
    note : Note
        Note to write. Its body is written between two newlines, or as one newline when empty.

    Returns
    -------
    Path
        The file written.
    """
    fields = {
        "title": note.title,
        "date": note.date,
        "people": list(note.people),
        "bucket": note.bucket,
        "labels": list(note.labels),
        "tasks": list(note.tasks),
        "links": [link_fields(link) for link in note.links],
        "archived": note.archived,
        "created": note.created,
    }
    front_matter = yaml.safe_dump(fields, sort_keys=False, allow_unicode=True, default_flow_style=None)
    body = f"\n{note.body}\n" if note.body else "\n"
    path = note_path(data, note.id)
    path.parent.mkdir(parents=True, exist_ok=True)
    write_text_atomic(path, f"{FRONT_MATTER_FENCE}\n{front_matter}{FRONT_MATTER_FENCE}\n{body}")
    return path


def _parse_note(note_id: int, text: str) -> Note:
    """Parse a note file's text."""
    fields, markdown = read_front_matter(text, FIELD_NAMES, ())
    return Note(
        id=note_id,
        title=one_line_field(fields, "title"),
        date=_date(fields["date"]),
        people=_people(fields["people"]),
        bucket=bucket_field(fields["bucket"]),
        labels=labels_field(fields["labels"]),
        tasks=_tasks(fields["tasks"]),
        links=links_field(fields["links"]),
        archived=_archived(fields["archived"]),
        created=created_field(fields["created"]),
        body=markdown.strip(),
    )


def _date(value: object) -> date:
    """Return the ``date`` field: a date without a time."""
    if isinstance(value, datetime) or not isinstance(value, date):
        raise InvalidFileError(f"date は日付（YYYY-MM-DD）にしてください: {value!r}")
    return value


def _people(value: object) -> tuple[str, ...]:
    """Return the ``people`` field: a list of distinct names that ``check_person`` keeps as they are."""
    if not isinstance(value, list) or not all(_is_person_as_written(v) for v in value) or len(set(value)) != len(value):
        raise InvalidFileError(f"people は「,」と改行を含まない空でない文字列のリスト（重複なし）にしてください: {value!r}")
    return tuple(value)


def _is_person_as_written(value: object) -> bool:
    """Return whether ``value`` is a string that ``check_person`` returns unchanged."""
    if not isinstance(value, str):
        return False
    try:
        return check_person(value) == value
    except WorqueueError:
        return False


def _tasks(value: object) -> tuple[int, ...]:
    """Return the ``tasks`` field: a list of distinct integers."""
    if (
        not isinstance(value, list)
        or not all(isinstance(v, int) and not isinstance(v, bool) for v in value)
        or len(set(value)) != len(value)
    ):
        raise InvalidFileError(f"tasks は整数のリスト（重複なし）にしてください: {value!r}")
    return tuple(value)


def _archived(value: object) -> bool:
    """Return the ``archived`` field: true or false."""
    if not isinstance(value, bool):
        raise InvalidFileError(f"archived は true か false にしてください: {value!r}")
    return value
