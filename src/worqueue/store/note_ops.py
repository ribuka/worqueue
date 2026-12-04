"""Operations on the notes of data/ (add, list, show, edit, delete, and the notes of a task).

They are add_note, list_notes, show_note, note_tasks, edit_note, delete_note, and
notes_of_task. Writing ones lock, read, write, and commit as one step
(``writing.py``). ``NoteFilter`` is the condition that ``wq note list`` and
``GET /api/notes`` narrow notes by. A note's relations (its tasks, labels, and
bucket) are written only in the note's file; the other side finds them by reading
every note.
"""

import datetime as dt
from dataclasses import dataclass, replace
from datetime import datetime
from pathlib import Path

from worqueue.store.errors import WorqueueError
from worqueue.store.ids import next_note_id, write_next_note_id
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
from worqueue.store.note import (
    Note,
    all_notes,
    check_person,
    existing_note,
    note_path,
    write_note,
)
from worqueue.store.ops import filled, one_line
from worqueue.store.task import (
    NO_BUCKET,
    Link,
    Task,
    check_bucket,
    check_link,
    checked_labels,
    checked_links,
    read_task,
    task_path,
)
from worqueue.store.versions import FileVersion
from worqueue.store.writing import Change, write_locked

# The states ``NoteFilter`` narrows by: not archived, archived, or both.
NOTE_STATES = ("active", "archived", "all")
# The time a note without a title is named by, in local time.
DEFAULT_TITLE_FORMAT = "%Y-%m-%dT%H:%M:%S"


@dataclass(frozen=True)
class NewNote:
    """What the caller gives to create a note.

    Attributes
    ----------
    title : str or None
        One-line name. Surrounding whitespace is removed. None for the creation time
        (``YYYY-MM-DDTHH:MM:SS`` in local time).
    date : date or None
        The day of the meeting or the mail. None for the day of creation (local time).
    people : tuple of str
        Names, checked as ``check_person`` does. Duplicates keep the first.
    bucket : str or None
        Bucket name, checked as ``check_bucket`` does. None for none.
    labels : tuple of str
        Label names, checked as ``check_label`` does. Duplicates keep the first.
    tasks : tuple of int
        IDs of existing tasks (open or closed). Duplicates keep the first.
    links : tuple of Link
        Links, checked as ``check_link`` does. A repeated location keeps the first.
    body : str
        The body. Line ends become LF and surrounding whitespace is removed.
    images : tuple of NewImage
        Images the body refers to by pending references, saved as ``place_images`` does.
    """

    title: str | None = None
    date: dt.date | None = None
    people: tuple[str, ...] = ()
    bucket: str | None = None
    labels: tuple[str, ...] = ()
    tasks: tuple[int, ...] = ()
    links: tuple[Link, ...] = ()
    body: str = ""
    images: tuple[NewImage, ...] = ()


def add_note(data: Path, new: NewNote, now: datetime, lock_timeout: float = LOCK_TIMEOUT_SECONDS) -> Note:
    """Create a note and commit it.

    Parameters
    ----------
    data : Path
        The data/ directory. Created, and made a git repository, if needed.
    new : NewNote
        The note to create.
    now : datetime
        Creation time.
    lock_timeout : float
        Seconds to wait for the write lock.

    Returns
    -------
    Note
        The note created, not archived.

    Raises
    ------
    WorqueueError
        If the title, a person, the bucket, a label, or a link is invalid, a task does
        not exist, an image the body refers to is invalid, data/ is malformed, git is
        unusable, the lock is not acquired, or the commit fails.
    """
    local = now.astimezone()
    title = local.strftime(DEFAULT_TITLE_FORMAT) if new.title is None else one_line("タイトル", new.title)
    people = _checked_people(new.people)
    bucket = None if new.bucket is None else check_bucket(new.bucket)
    labels = checked_labels(new.labels)
    links = checked_links(new.links)
    tasks = tuple(dict.fromkeys(new.tasks))

    def prepare() -> tuple[Note, Change]:
        _check_tasks_exist(data, tasks)
        body, images = place_images(data, _checked_body(new.body), new.images, now)
        note = Note(
            id=next_note_id(data),
            title=title,
            date=local.date() if new.date is None else new.date,
            people=people,
            bucket=bucket,
            labels=labels,
            tasks=tasks,
            links=links,
            archived=False,
            created=local.replace(microsecond=0).isoformat(),
            body=body,
        )

        def write() -> list[Path]:
            return [*write_images(images), write_note(data, note), write_next_note_id(data, note.id + 1)]

        return note, Change(write, f"note add {note.id}: {note.title}")

    return write_locked(data, lock_timeout, prepare)


@dataclass(frozen=True)
class NoteFilter:
    """A condition on notes: a note matches when it meets every part given.

    The values are not checked here; ``checked_note_filter`` checks what a person or
    an agent typed.

    Attributes
    ----------
    people : tuple of str
        People the note must all have.
    bucket : str or None
        The exact bucket.
    no_bucket : bool
        The note must have no bucket. Not with ``bucket``.
    labels : tuple of str
        Labels the note must all have.
    search : str or None
        Text the title or the body must hold, compared after ``str.casefold``.
    state : str
        One of ``NOTE_STATES``: ``active`` (not archived), ``archived``, or ``all``.
    """

    people: tuple[str, ...] = ()
    bucket: str | None = None
    no_bucket: bool = False
    labels: tuple[str, ...] = ()
    search: str | None = None
    state: str = "active"

    def matches(self, note: Note) -> bool:
        """Return whether ``note`` meets every part of the condition.

        Parameters
        ----------
        note : Note
            The note.

        Returns
        -------
        bool
            True if it has all ``people`` and ``labels``, equals ``bucket`` (if
            given), has no bucket if ``no_bucket``, its title or body holds ``search``
            (if given), and it is in ``state``.
        """
        return (
            all(person in note.people for person in self.people)
            and self.bucket in (None, note.bucket)
            and not (self.no_bucket and note.bucket is not None)
            and all(label in note.labels for label in self.labels)
            and (self.search is None or _holds(note, self.search))
            and (self.state == "all" or note.archived == (self.state == "archived"))
        )


def _holds(note: Note, text: str) -> bool:
    """Return whether the title or the body of ``note`` holds ``text``, compared after ``str.casefold``."""
    folded = text.casefold()
    return folded in note.title.casefold() or folded in note.body.casefold()


def checked_note_filter(
    people: tuple[str, ...] = (),
    bucket: str | None = None,
    labels: tuple[str, ...] = (),
    search: str | None = None,
    state: str = "active",
) -> NoteFilter:
    """Return the condition for values a person or an agent typed, stripped and checked.

    The names are not checked as ``check_person`` and the others do, as ``wq list``
    does not check them: a name no note has matches nothing.

    Parameters
    ----------
    people : tuple of str
        People. Surrounding whitespace is removed.
    bucket : str or None
        Bucket. Surrounding whitespace is removed; ``None`` (the text) means the
        notes without a bucket.
    labels : tuple of str
        Labels. Surrounding whitespace is removed.
    search : str or None
        Text of the title or the body. Surrounding whitespace is removed.
    state : str
        One of ``NOTE_STATES``.

    Returns
    -------
    NoteFilter
        The condition.

    Raises
    ------
    WorqueueError
        If a person, the bucket, a label, or the search text is empty after
        stripping, or the state is not one of ``NOTE_STATES``.
    """
    if state not in NOTE_STATES:
        raise WorqueueError(f"状態は {', '.join(NOTE_STATES)} のどれかにしてください: {state}")
    bucket = None if bucket is None else filled("バケット", bucket)
    return NoteFilter(
        people=tuple(filled("人の名前", person) for person in people),
        bucket=None if bucket == NO_BUCKET else bucket,
        no_bucket=bucket == NO_BUCKET,
        labels=tuple(filled("ラベル", label) for label in labels),
        search=None if search is None else filled("検索の文字", search),
        state=state,
    )


def list_notes(data: Path) -> list[Note]:
    """Return every note (archived ones too), the latest date first and, on one date, the largest ID first.

    Reads only: takes no lock and creates nothing.

    Parameters
    ----------
    data : Path
        The data/ directory. It may not exist.

    Returns
    -------
    list of Note
        The notes in the order ``wq note list`` shows them; narrow them with ``NoteFilter.matches``.

    Raises
    ------
    WorqueueError
        If a note file is malformed.
    """
    return sorted(all_notes(data), key=lambda note: (note.date, note.id), reverse=True)


def show_note(data: Path, note_id: int) -> Note:
    """Return a note.

    Reads only: takes no lock and creates nothing.

    Parameters
    ----------
    data : Path
        The data/ directory. It may not exist.
    note_id : int
        Note ID.

    Returns
    -------
    Note
        The note.

    Raises
    ------
    WorqueueError
        If the note does not exist (``メモ <ID> がありません``) or its file is malformed.
    """
    return existing_note(data, note_id)


def note_tasks(data: Path, note: Note) -> list[tuple[int, Task | None]]:
    """Return the related tasks of a note.

    Reads only: takes no lock and creates nothing.

    Parameters
    ----------
    data : Path
        The data/ directory.
    note : Note
        The note.

    Returns
    -------
    list of (int, Task or None)
        Each ID of ``note.tasks`` in its order, with its task, or None if it has no file.

    Raises
    ------
    WorqueueError
        If the file of a task is malformed. The message names the file.
    """
    return [(i, read_task(data, i) if task_path(data, i).is_file() else None) for i in note.tasks]


def notes_of_task(data: Path, task_id: int) -> list[Note]:
    """Return the notes related to a task: those whose ``tasks`` hold its ID.

    Reads only: takes no lock and creates nothing. Every note file is read.

    Parameters
    ----------
    data : Path
        The data/ directory. It may not exist.
    task_id : int
        Task ID.

    Returns
    -------
    list of Note
        The notes, archived ones too, in the order of ``list_notes``.

    Raises
    ------
    WorqueueError
        If a note file is malformed.
    """
    return [note for note in list_notes(data) if task_id in note.tasks]


@dataclass(frozen=True)
class NoteEdit:
    """What ``edit_note`` changes. Fields left at their defaults keep the note's value.

    Each list field (``people``, ``labels``, ``tasks``, ``links``) changes as a task's
    labels do in ``TaskEdit``: items to add, keys to remove, a clear, or the whole new
    list resolved against the file read under the lock (not with the other three).

    Attributes
    ----------
    title : str or None
        New title. Surrounding whitespace is removed.
    date : date or None
        New date.
    add_people, remove_people : tuple of str
        Names to add and to remove, checked as ``check_person`` does.
    clear_people : bool
        Start the people from none.
    people : tuple of str or None
        The whole new list of people.
    bucket : str or None
        New bucket, checked as ``check_bucket`` does.
    clear_bucket : bool
        Remove the bucket. Not with ``bucket``.
    add_labels, remove_labels : tuple of str
        Label names to add and to remove, checked as ``check_label`` does.
    clear_labels : bool
        Start the labels from none.
    labels : tuple of str or None
        The whole new list of labels.
    add_tasks, remove_tasks : tuple of int
        Task IDs to add (each must have a file) and to remove (need not).
    clear_tasks : bool
        Start the tasks from none.
    tasks : tuple of int or None
        The whole new list of tasks; the IDs not yet there must have a file.
    add_links : tuple of Link
        Links to add. A link whose location is already there replaces that link.
    remove_links : tuple of str
        Locations of the links to take out.
    clear_links : bool
        Start the links from none.
    links : tuple of Link or None
        The whole new list of links.
    body : str or None
        New body. Line ends become LF and surrounding whitespace is removed.
    images : tuple of NewImage
        Images ``body`` refers to by pending references. Ignored without ``body``.
    archived : bool or None
        Archive (True) or bring back (False) the note.
    """

    title: str | None = None
    date: dt.date | None = None
    add_people: tuple[str, ...] = ()
    remove_people: tuple[str, ...] = ()
    clear_people: bool = False
    people: tuple[str, ...] | None = None
    bucket: str | None = None
    clear_bucket: bool = False
    add_labels: tuple[str, ...] = ()
    remove_labels: tuple[str, ...] = ()
    clear_labels: bool = False
    labels: tuple[str, ...] | None = None
    add_tasks: tuple[int, ...] = ()
    remove_tasks: tuple[int, ...] = ()
    clear_tasks: bool = False
    tasks: tuple[int, ...] | None = None
    add_links: tuple[Link, ...] = ()
    remove_links: tuple[str, ...] = ()
    clear_links: bool = False
    links: tuple[Link, ...] | None = None
    body: str | None = None
    images: tuple[NewImage, ...] = ()
    archived: bool | None = None


# The fields ``edit_note`` changes, in the order they are named, with their names in messages.
NOTE_EDIT_FIELDS = {
    "title": "タイトル",
    "date": "日付",
    "people": "人",
    "bucket": "バケット",
    "labels": "ラベル",
    "tasks": "タスク",
    "links": "リンク",
    "body": "本文",
    "archived": "アーカイブ",
}


def changed_text(changed: tuple[str, ...]) -> str:
    """Return how ``edit_note`` names the fields it changed: ``<名前>、<名前>を変更``.

    Parameters
    ----------
    changed : tuple of str
        Keys of ``NOTE_EDIT_FIELDS``, at least one, in its order.

    Returns
    -------
    str
        Their names joined by ``、``, then ``を変更``.
    """
    return f"{'、'.join(NOTE_EDIT_FIELDS[name] for name in changed)}を変更"


def edit_note(
    data: Path,
    note_id: int,
    edit: NoteEdit,
    now: datetime,
    lock_timeout: float = LOCK_TIMEOUT_SECONDS,
    *,
    expected: tuple[FileVersion, ...] = (),
) -> tuple[Note, tuple[str, ...]]:
    """Change a note's fields or body and commit it.

    Changing nothing (every new value equals the current one, lists in their order
    too) writes and commits nothing.

    Parameters
    ----------
    data : Path
        The data/ directory.
    note_id : int
        Note ID. An archived note is accepted.
    edit : NoteEdit
        What to change.
    now : datetime
        The time of the save, for the names of the images.
    lock_timeout : float
        Seconds to wait for the write lock.
    expected : tuple of FileVersion
        Versions of the files the caller read, checked under the lock first.

    Returns
    -------
    tuple of (Note, tuple of str)
        The note after the edit, and the keys of ``NOTE_EDIT_FIELDS`` that changed,
        in its order (none when nothing changed).

    Raises
    ------
    WorqueueError
        If a value is invalid, an item is both added and removed, a task to add does
        not exist, an image the body refers to is invalid, the note does not exist,
        data/ is malformed, git is unusable, the lock is not acquired, or the commit
        fails. ``StaleError`` (a subclass) if a file of ``expected`` changed.
    ValueError
        If ``edit`` sets both ``bucket`` and ``clear_bucket``, or contradicting
        options of a list field.
    """
    edit = _checked_edit(edit)

    def prepare() -> tuple[tuple[Note, tuple[str, ...]], Change | None]:
        note = existing_note(data, note_id)
        resolved = _resolved(edit, note)
        _check_tasks_exist(data, resolved.add_tasks)
        images: list[tuple[Path, bytes]] = []
        if resolved.body is not None:
            body, images = place_images(data, resolved.body, resolved.images, now)
            resolved = replace(resolved, body=body)
        edited = _edited(note, resolved)
        changed = tuple(name for name in NOTE_EDIT_FIELDS if getattr(note, name) != getattr(edited, name))
        if not changed:
            return (note, ()), None

        def write() -> list[Path]:
            return [*write_images(images), write_note(data, edited)]

        return (edited, changed), Change(write, f"note edit {note_id}: {changed_text(changed)}")

    return write_locked(data, lock_timeout, prepare, expected)


def delete_note(
    data: Path,
    note_id: int,
    lock_timeout: float = LOCK_TIMEOUT_SECONDS,
    *,
    expected: tuple[FileVersion, ...] = (),
) -> Note:
    """Delete a note's file and commit it.

    The images its body refers to and ``next_note_id`` are left as they are, so the
    ID is not used again.

    Parameters
    ----------
    data : Path
        The data/ directory.
    note_id : int
        Note ID.
    lock_timeout : float
        Seconds to wait for the write lock.
    expected : tuple of FileVersion
        Versions of the files the caller read, checked under the lock first.

    Returns
    -------
    Note
        The note deleted.

    Raises
    ------
    WorqueueError
        If the note does not exist or is malformed, git is unusable, the lock is not
        acquired, or the commit fails. ``StaleError`` (a subclass) if a file of
        ``expected`` changed.
    """

    def prepare() -> tuple[Note, Change]:
        note = existing_note(data, note_id)

        def write() -> list[Path]:
            path = note_path(data, note_id)
            path.unlink()
            return [path]

        return note, Change(write, f"note delete {note_id}: {note.title}")

    return write_locked(data, lock_timeout, prepare, expected)


def _checked_people(names: tuple[str, ...]) -> tuple[str, ...]:
    """Return names, each as ``check_person`` returns it, duplicates keeping the first."""
    return tuple(dict.fromkeys(check_person(name) for name in names))


def _checked_body(body: str) -> str:
    """Return ``body`` with LF line ends, stripped."""
    return body.replace("\r\n", "\n").replace("\r", "\n").strip()


def _check_tasks_exist(data: Path, tasks: tuple[int, ...]) -> None:
    """Raise ``タスク <ID> がありません`` for the first of ``tasks`` without a file."""
    for task_id in tasks:
        if not task_path(data, task_id).is_file():
            raise WorqueueError(f"タスク {task_id} がありません")


def _checked_edit(edit: NoteEdit) -> NoteEdit:
    """Return ``edit`` with its values stripped and checked, or raise for contradicting options."""
    edit = replace(
        edit,
        title=None if edit.title is None else one_line("タイトル", edit.title),
        add_people=_checked_people(edit.add_people),
        remove_people=_checked_people(edit.remove_people),
        people=None if edit.people is None else _checked_people(edit.people),
        bucket=None if edit.bucket is None else check_bucket(edit.bucket),
        add_labels=checked_labels(edit.add_labels),
        remove_labels=checked_labels(edit.remove_labels),
        labels=None if edit.labels is None else checked_labels(edit.labels),
        add_tasks=tuple(dict.fromkeys(edit.add_tasks)),
        remove_tasks=tuple(dict.fromkeys(edit.remove_tasks)),
        tasks=None if edit.tasks is None else tuple(dict.fromkeys(edit.tasks)),
        add_links=checked_links(edit.add_links),
        remove_links=tuple(dict.fromkeys(check_link(url).url for url in edit.remove_links)),
        links=None if edit.links is None else checked_links(edit.links),
        body=None if edit.body is None else _checked_body(edit.body),
    )
    if edit.bucket is not None and edit.clear_bucket:
        raise ValueError("cannot set both bucket and clear_bucket")
    check_list_options("people", _people_change(edit), lambda name: f"人 {name} を足しつつ外すことはできません")
    check_list_options("labels", _label_change(edit), lambda label: f"ラベル {label} を足しつつ外すことはできません")
    check_list_options("tasks", _task_change(edit), lambda task_id: f"タスク {task_id} を足しつつ外すことはできません")
    check_list_options("links", link_change(edit), link_conflict)
    return edit


def _people_change(edit: NoteEdit) -> ListEdit[str, str]:
    """Return how ``edit`` changes ``people``."""
    return ListEdit(edit.add_people, edit.remove_people, edit.clear_people, edit.people, itself)


def _label_change(edit: NoteEdit) -> ListEdit[str, str]:
    """Return how ``edit`` changes ``labels``."""
    return ListEdit(edit.add_labels, edit.remove_labels, edit.clear_labels, edit.labels, itself)


def _task_change(edit: NoteEdit) -> ListEdit[int, int]:
    """Return how ``edit`` changes ``tasks``."""
    return ListEdit(edit.add_tasks, edit.remove_tasks, edit.clear_tasks, edit.tasks, itself)


def _resolved(edit: NoteEdit, note: Note) -> NoteEdit:
    """Return ``edit`` with each whole list turned into what to remove from ``note`` and add."""
    if edit.people is not None:
        add, remove = difference(note.people, _people_change(edit))
        edit = replace(edit, people=None, add_people=add, remove_people=remove)
    if edit.labels is not None:
        add, remove = difference(note.labels, _label_change(edit))
        edit = replace(edit, labels=None, add_labels=add, remove_labels=remove)
    if edit.tasks is not None:
        add, remove = difference(note.tasks, _task_change(edit))
        edit = replace(edit, tasks=None, add_tasks=add, remove_tasks=remove)
    return resolved_links(edit, note.links)


def _edited(note: Note, edit: NoteEdit) -> Note:
    """Return ``note`` with the values of ``edit``, which has no whole list."""
    return replace(
        note,
        title=note.title if edit.title is None else edit.title,
        date=note.date if edit.date is None else edit.date,
        people=edited_list(note.people, _people_change(edit)),
        bucket=None if edit.clear_bucket else note.bucket if edit.bucket is None else edit.bucket,
        labels=edited_list(note.labels, _label_change(edit)),
        tasks=edited_list(note.tasks, _task_change(edit)),
        links=edited_list(note.links, link_change(edit)),
        body=note.body if edit.body is None else edit.body,
        archived=note.archived if edit.archived is None else edit.archived,
    )
