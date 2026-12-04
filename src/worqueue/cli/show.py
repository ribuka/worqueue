"""``wq show``: show one task's fields, the notes related to it, its body, and its history."""

import argparse

from worqueue.cli.output import add_json_option, print_json
from worqueue.store.note import Note
from worqueue.store.note_ops import notes_of_task
from worqueue.store.ops import show_task
from worqueue.store.paths import data_dir
from worqueue.store.task import Link, Task

LABEL_WIDTH = len("DEPENDS_ON: ")
# The mark of an archived note, in what is shown.
ARCHIVED_MARK = "[アーカイブ]"


def register(subparsers: argparse._SubParsersAction) -> None:
    """Add ``wq show`` to the subcommands.

    Parameters
    ----------
    subparsers : argparse._SubParsersAction
        The subcommands of ``wq``.
    """
    parser = subparsers.add_parser(
        "show", help="1 件の項目・本文・履歴を表示する", description="1 件の項目・本文・履歴を表示する"
    )
    parser.add_argument("id", type=int, metavar="<ID>", help="タスクの ID")
    add_json_option(parser)
    parser.set_defaults(run=run)


def run(args: argparse.Namespace) -> None:
    """Carry out ``wq show``.

    Parameters
    ----------
    args : argparse.Namespace
        Parsed arguments.
    """
    data = data_dir()
    task, position = show_task(data, args.id)
    notes = notes_of_task(data, args.id)
    markdown = task.markdown.strip("\n")
    if args.json:
        print_json({"task": {**task.summary(position), "markdown": markdown}, "notes": [note.brief() for note in notes]})
        return
    print(render_fields(task, position, notes))
    if markdown:
        print()
        print(markdown)


def render_fields(task: Task, position: int | None, notes: list[Note]) -> str:
    """Return the lines of a task's fields, each ``<NAME>:`` padded to one width.

    Parameters
    ----------
    task : Task
        The task.
    position : int or None
        Its position, or None for none.
    notes : list of Note
        The notes related to it.

    Returns
    -------
    str
        The lines, without a trailing newline. ``LINKS:`` has one link a line and
        ``NOTES:`` one note a line, the lines after their first indented to the values.
    """
    fields = [
        ("ID", str(task.id)),
        ("TITLE", task.title),
        ("STATUS", task.status),
        ("KIND", task.kind),
        ("ASSIGNEE", task.assignee),
        ("BUCKET", task.bucket or "-"),
        ("DUE", task.due.isoformat() if task.due else "-"),
        ("DEPENDS_ON", ", ".join(map(str, task.depends_on)) or "-"),
        ("LABELS", ", ".join(task.labels) or "-"),
        ("LINKS", render_links(task.links, LABEL_WIDTH)),
        ("NOTES", ("\n" + " " * LABEL_WIDTH).join(map(_note_text, notes)) or "-"),
        ("CREATED", task.created),
        ("POSITION", "-" if position is None else str(position)),
    ]
    return "\n".join(f"{name + ':':<{LABEL_WIDTH}}{value}" for name, value in fields)


def _note_text(note: Note) -> str:
    """Return a note as ``wq show`` writes it: ``<ID> <日付> <タイトル>``, and `` [アーカイブ]`` if archived."""
    text = f"{note.id} {note.date.isoformat()} {note.title}"
    return f"{text} {ARCHIVED_MARK}" if note.archived else text


def render_links(links: tuple[Link, ...], indent: int) -> str:
    """Return the value of a ``LINKS:`` line: one link a line, the lines after the first indented.

    Parameters
    ----------
    links : tuple of Link
        The links.
    indent : int
        The width of the names before the values, to indent the lines after the first.

    Returns
    -------
    str
        Each link as ``<表示名> <場所>`` (the location alone without a name), or ``-`` without links.
    """
    return ("\n" + " " * indent).join(map(_link_text, links)) or "-"


def _link_text(link: Link) -> str:
    """Return a link as ``wq show`` writes it: ``<表示名> <場所>``, or the location alone without a name."""
    return link.url if link.title is None else f"{link.title} {link.url}"
