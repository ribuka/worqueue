"""``wq note``: add, list, show, edit, and delete notes.

The subcommands are ``add``, ``list``, ``show``, ``edit``, and ``delete``.
"""

import argparse

from worqueue.cli import clock
from worqueue.cli.args import add_link_option, parse_date, parse_links
from worqueue.cli.output import add_json_option, print_json
from worqueue.cli.show import ARCHIVED_MARK, render_links
from worqueue.cli.table import render_table
from worqueue.store.errors import WorqueueError
from worqueue.store.note import Note
from worqueue.store.note_ops import (
    NOTE_STATES,
    NewNote,
    NoteEdit,
    add_note,
    changed_text,
    checked_note_filter,
    delete_note,
    edit_note,
    list_notes,
    note_tasks,
    show_note,
)
from worqueue.store.paths import data_dir

LIST_HEADER = ["ID", "DATE", "PEOPLE", "BUCKET", "LABELS", "TASKS", "TITLE"]
NO_NOTES_MESSAGE = "メモはありません"
NO_MATCH_MESSAGE = "条件に合うメモはありません"
LABEL_WIDTH = len("ARCHIVED: ")
# What ``wq note show`` writes for a related task without a file.
MISSING_TASK = "（ありません）"
# Options of ``wq note edit`` that change something; it needs at least one of them.
_EDIT_OPTIONS = (
    "title",
    "date",
    "add_person",
    "remove_person",
    "clear_people",
    "bucket",
    "no_bucket",
    "add_label",
    "remove_label",
    "clear_labels",
    "add_task",
    "remove_task",
    "clear_tasks",
    "add_link",
    "remove_link",
    "clear_links",
    "body",
    "archive",
    "unarchive",
)


def register(subparsers: argparse._SubParsersAction) -> None:
    """Add ``wq note`` and its subcommands to the subcommands.

    Parameters
    ----------
    subparsers : argparse._SubParsersAction
        The subcommands of ``wq``.
    """
    parser = subparsers.add_parser(
        "note",
        help="メモの作成・一覧・表示・変更・削除",
        description="会議やメールのメモを作り、一覧し、表示し、変え、削除する",
    )
    commands = parser.add_subparsers(title="コマンド", metavar="<command>", required=True)
    _register_add(commands)
    _register_list(commands)
    _register_show(commands)
    _register_edit(commands)
    _register_delete(commands)


def _register_add(commands: argparse._SubParsersAction) -> None:
    """Add ``wq note add``."""
    parser = commands.add_parser("add", help="メモを作る", description="メモを作る")
    parser.add_argument("title", nargs="?", metavar="<タイトル>", help="1 行のタイトル。省けば作成の時刻（YYYY-MM-DDTHH:MM:SS）")
    parser.add_argument("--date", type=parse_date, metavar="<YYYY-MM-DD>", help="会議やメールの日。既定は今日")
    parser.add_argument("--person", action="append", default=[], metavar="<名前>", help="参加者・相手（繰り返し可）")
    parser.add_argument("--bucket", metavar="<名前>", help="バケット")
    parser.add_argument("--label", action="append", default=[], metavar="<名前>", help="ラベル（繰り返し可）")
    parser.add_argument(
        "--task", type=int, action="append", default=[], metavar="<ID>", help="関連するタスクの ID（繰り返し可）"
    )
    add_link_option(parser, "--link", "リンク：URL か絶対パスと、任意の表示名（繰り返し可）")
    parser.add_argument("--body", metavar="<本文>", help="本文")
    add_json_option(parser)
    parser.set_defaults(run=lambda args: run_add(parser, args))


def _register_list(commands: argparse._SubParsersAction) -> None:
    """Add ``wq note list``."""
    parser = commands.add_parser(
        "list", help="メモの一覧", description="メモを日付の新しい順（同じ日は ID の大きい順）に出す"
    )
    parser.add_argument(
        "--person", action="append", default=[], metavar="<名前>", help="この人をすべて含むメモ（繰り返し可）"
    )
    parser.add_argument("--bucket", metavar="<名前>", help="バケットがこの名前のメモ（None ならバケットの無いメモ）")
    parser.add_argument(
        "--label", action="append", default=[], metavar="<名前>", help="このラベルをすべて持つメモ（繰り返し可）"
    )
    parser.add_argument(
        "--search", metavar="<文字>", help="タイトルか本文にこの文字を含むメモ（大文字・小文字を区別しない）"
    )
    parser.add_argument(
        "--state",
        choices=NOTE_STATES,
        default="active",
        help="active はアーカイブしていないメモ、archived はアーカイブしたメモ、all は両方。既定は active",
    )
    add_json_option(parser)
    parser.set_defaults(run=run_list)


def _register_show(commands: argparse._SubParsersAction) -> None:
    """Add ``wq note show``."""
    parser = commands.add_parser("show", help="1 件のメモを表示する", description="メモの項目と本文を表示する")
    parser.add_argument("id", type=int, metavar="<ID>", help="メモの ID")
    add_json_option(parser)
    parser.set_defaults(run=run_show)


def _register_edit(commands: argparse._SubParsersAction) -> None:
    """Add ``wq note edit``."""
    parser = commands.add_parser("edit", help="メモを変える", description="メモの項目や本文を変え、アーカイブする・戻す")
    parser.add_argument("id", type=int, metavar="<ID>", help="メモの ID")
    parser.add_argument("--title", metavar="<タイトル>", help="タイトル")
    parser.add_argument("--date", type=parse_date, metavar="<YYYY-MM-DD>", help="日付")
    _add_list_options(parser, "person", "people", "<名前>", "人", str)
    bucket = parser.add_mutually_exclusive_group()
    bucket.add_argument("--bucket", metavar="<名前>", help="バケット")
    bucket.add_argument("--no-bucket", action="store_true", help="バケットを外す")
    _add_list_options(parser, "label", "labels", "<名前>", "ラベル", str)
    _add_list_options(parser, "task", "tasks", "<ID>", "関連するタスク", int)
    add_link_option(
        parser, "--add-link", "リンクを足す。もうある場所なら、その表示名を置き換える（省けば表示名なし。繰り返し可）"
    )
    link_removal = parser.add_mutually_exclusive_group()
    link_removal.add_argument(
        "--remove-link", action="append", default=[], metavar="<場所>", help="リンクを外す（繰り返し可）"
    )
    link_removal.add_argument("--clear-links", action="store_true", help="リンクを空にする（--add-link と一緒なら置き換え）")
    parser.add_argument("--body", metavar="<本文>", help="本文を置き換える")
    archive = parser.add_mutually_exclusive_group()
    archive.add_argument("--archive", action="store_true", help="アーカイブする")
    archive.add_argument("--unarchive", action="store_true", help="アーカイブから戻す")
    add_json_option(parser)
    parser.set_defaults(run=lambda args: run_edit(parser, args))


def _add_list_options(
    parser: argparse.ArgumentParser, item: str, items: str, metavar: str, name: str, value_type: type
) -> None:
    """Add ``--add-<item>``, ``--remove-<item>``, and ``--clear-<items>`` (the last two exclusive)."""
    parser.add_argument(
        f"--add-{item}", type=value_type, action="append", default=[], metavar=metavar, help=f"{name}を足す（繰り返し可）"
    )
    removal = parser.add_mutually_exclusive_group()
    removal.add_argument(
        f"--remove-{item}", type=value_type, action="append", default=[], metavar=metavar, help=f"{name}から外す（繰り返し可）"
    )
    removal.add_argument(
        f"--clear-{items}", action="store_true", help=f"{name}を空にする（--add-{item} と一緒なら置き換え）"
    )


def _register_delete(commands: argparse._SubParsersAction) -> None:
    """Add ``wq note delete``."""
    parser = commands.add_parser("delete", help="メモを削除する", description="メモのファイルを消す（1 コミット）")
    parser.add_argument("id", type=int, metavar="<ID>", help="メモの ID")
    parser.add_argument("--yes", action="store_true", help="削除する（無ければ何もしない）")
    add_json_option(parser)
    parser.set_defaults(run=run_delete)


def run_add(parser: argparse.ArgumentParser, args: argparse.Namespace) -> None:
    """Carry out ``wq note add``.

    Parameters
    ----------
    parser : argparse.ArgumentParser
        The parser of ``wq note add``, to report a ``--link`` with too many values.
    args : argparse.Namespace
        Parsed arguments.
    """
    new = NewNote(
        title=args.title,
        date=args.date,
        people=tuple(args.person),
        bucket=args.bucket,
        labels=tuple(args.label),
        tasks=tuple(args.task),
        links=parse_links(parser, "--link", args.link),
        body=args.body or "",
    )
    note = add_note(data_dir(), new, now=clock.now())
    if args.json:
        print_json({"note": note.summary()})
    else:
        print(f"追加しました: メモ {note.id} {note.title}")


def run_list(args: argparse.Namespace) -> None:
    """Carry out ``wq note list``.

    Parameters
    ----------
    args : argparse.Namespace
        Parsed arguments.
    """
    condition = checked_note_filter(
        people=tuple(args.person), bucket=args.bucket, labels=tuple(args.label), search=args.search, state=args.state
    )
    notes = list_notes(data_dir())
    matching = [note for note in notes if condition.matches(note)]
    if args.json:
        print_json({"notes": [note.summary() for note in matching]})
        return
    if not matching:
        print(NO_MATCH_MESSAGE if notes else NO_NOTES_MESSAGE)
        return
    print(render_table(LIST_HEADER, [_list_row(note) for note in matching]))


def _list_row(note: Note) -> list[str]:
    """Return the cells of a note in ``wq note list``."""
    title = f"{ARCHIVED_MARK} {note.title}" if note.archived else note.title
    return [
        str(note.id),
        note.date.isoformat(),
        ", ".join(note.people) or "-",
        note.bucket or "-",
        ", ".join(note.labels) or "-",
        ", ".join(map(str, note.tasks)) or "-",
        title,
    ]


def run_show(args: argparse.Namespace) -> None:
    """Carry out ``wq note show``.

    Parameters
    ----------
    args : argparse.Namespace
        Parsed arguments.
    """
    data = data_dir()
    note = show_note(data, args.id)
    if args.json:
        print_json({"note": {**note.summary(), "body": note.body}})
        return
    tasks = [
        f"{task_id} {MISSING_TASK}" if task is None else f"{task_id} {task.status} {task.title}"
        for task_id, task in note_tasks(data, note)
    ]
    fields = [
        ("ID", str(note.id)),
        ("TITLE", note.title),
        ("DATE", note.date.isoformat()),
        ("PEOPLE", ", ".join(note.people) or "-"),
        ("BUCKET", note.bucket or "-"),
        ("LABELS", ", ".join(note.labels) or "-"),
        ("TASKS", ("\n" + " " * LABEL_WIDTH).join(tasks) or "-"),
        ("LINKS", render_links(note.links, LABEL_WIDTH)),
        ("ARCHIVED", "yes" if note.archived else "no"),
        ("CREATED", note.created),
    ]
    print("\n".join(f"{name + ':':<{LABEL_WIDTH}}{value}" for name, value in fields))
    if note.body:
        print()
        print(note.body)


def run_edit(parser: argparse.ArgumentParser, args: argparse.Namespace) -> None:
    """Carry out ``wq note edit``.

    Parameters
    ----------
    parser : argparse.ArgumentParser
        The parser of ``wq note edit``, to report a call that changes nothing or an
        ``--add-link`` with too many values.
    args : argparse.Namespace
        Parsed arguments.
    """
    if not any(getattr(args, name) not in (None, False, []) for name in _EDIT_OPTIONS):
        parser.error("変える項目を 1 つ以上指定してください")
    edit = NoteEdit(
        title=args.title,
        date=args.date,
        add_people=tuple(args.add_person),
        remove_people=tuple(args.remove_person),
        clear_people=args.clear_people,
        bucket=args.bucket,
        clear_bucket=args.no_bucket,
        add_labels=tuple(args.add_label),
        remove_labels=tuple(args.remove_label),
        clear_labels=args.clear_labels,
        add_tasks=tuple(args.add_task),
        remove_tasks=tuple(args.remove_task),
        clear_tasks=args.clear_tasks,
        add_links=parse_links(parser, "--add-link", args.add_link),
        remove_links=tuple(args.remove_link),
        clear_links=args.clear_links,
        body=args.body,
        archived=True if args.archive else False if args.unarchive else None,
    )
    note, changed = edit_note(data_dir(), args.id, edit, now=clock.now())
    if args.json:
        print_json({"note": note.summary(), "changed": list(changed)})
    elif changed:
        print(f"変えました: メモ {note.id} {note.title}（{changed_text(changed)}）")
    else:
        print(f"変えませんでした: メモ {note.id} {note.title}（どの項目も今と同じ）")


def run_delete(args: argparse.Namespace) -> None:
    """Carry out ``wq note delete``: without ``--yes``, refuse after checking that the note exists.

    Parameters
    ----------
    args : argparse.Namespace
        Parsed arguments.

    Raises
    ------
    WorqueueError
        Without ``--yes`` (after checking that the note exists), writing nothing.
    """
    data = data_dir()
    if not args.yes:
        show_note(data, args.id)
        raise WorqueueError(f"メモ {args.id} を削除するには --yes を付けてください")
    note = delete_note(data, args.id)
    if args.json:
        print_json({"id": note.id})
        return
    print(f"削除しました: メモ {note.id} {note.title}")
