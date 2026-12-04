"""``wq add``: create a task at the end of the queue, from scratch, from an existing task (``--from``), or from a note (``--note``)."""

import argparse
from dataclasses import replace

from worqueue.cli import clock
from worqueue.cli.args import add_link_option, parse_date, parse_links
from worqueue.cli.output import add_json_option, print_json
from worqueue.store.note_ops import show_note
from worqueue.store.ops import NewTask, add_task, show_task
from worqueue.store.paths import data_dir
from worqueue.store.task import KINDS, OPEN_STATUSES, Link, Task, body_of


def register(subparsers: argparse._SubParsersAction) -> None:
    """Add ``wq add`` to the subcommands.

    Parameters
    ----------
    subparsers : argparse._SubParsersAction
        The subcommands of ``wq``.
    """
    parser = subparsers.add_parser("add", help="タスクを作り、キューの末尾に入れる", description="タスクを作り、キューの末尾に入れる")
    parser.add_argument(
        "title", nargs="?", metavar="<タイトル>", help="1 行のタイトル。--from があれば省ける（省くともとのタイトル）"
    )
    source = parser.add_mutually_exclusive_group()
    source.add_argument(
        "--from", dest="based_on", type=int, metavar="<ID>", help="もとにするタスク。ほかの項目を省くと、もとの値を引き継ぐ"
    )
    source.add_argument(
        "--note", type=int, metavar="<ID>",
        help="もとにするメモ。バケットとラベルを引き継ぎ、作ったタスクをメモの関連するタスクに足す",
    )  # fmt: skip
    parser.add_argument(
        "--kind", choices=KINDS, help="manage（管理）か implement（実装）。--from が無ければ必須"
    )
    parser.add_argument("--assignee", metavar="<名前>", help="担当。既定は me（自分）")
    bucket = parser.add_mutually_exclusive_group()
    bucket.add_argument("--bucket", metavar="<名前>", help="バケット")
    bucket.add_argument("--no-bucket", action="store_true", help="バケットを引き継がない（--from か --note と一緒のときだけ）")
    due = parser.add_mutually_exclusive_group()
    due.add_argument("--due", type=parse_date, metavar="<YYYY-MM-DD>", help="期限")
    due.add_argument("--no-due", action="store_true", help="期限を引き継がない（--from と一緒のときだけ）")
    parser.add_argument(
        "--depends-on", type=int, action="append", default=[], metavar="<ID>",
        help="依存先のタスクの ID（繰り返し可。--from と一緒なら、もとの依存先を置き換える）",
    )  # fmt: skip
    parser.add_argument(
        "--label", action="append", default=[], metavar="<名前>",
        help="ラベル（繰り返し可。--from か --note と一緒なら、もとのラベルを置き換える）",
    )  # fmt: skip
    add_link_option(
        parser, "--link", "リンク：URL か絶対パスと、任意の表示名（繰り返し可。--from と一緒なら、もとのリンクを置き換える）"
    )
    parser.add_argument("--status", default="todo", choices=OPEN_STATUSES, help="状態。既定は todo")
    parser.add_argument("--body", metavar="<本文>", help="本文")
    add_json_option(parser)
    parser.set_defaults(run=lambda args: run(parser, args))


def run(parser: argparse.ArgumentParser, args: argparse.Namespace) -> None:
    """Carry out ``wq add``.

    Parameters
    ----------
    parser : argparse.ArgumentParser
        The parser of ``wq add``, to report a missing title or kind, ``--no-bucket``
        without ``--from`` or ``--note``, ``--no-due`` without ``--from``, and a
        ``--link`` with too many values.
    args : argparse.Namespace
        Parsed arguments.
    """
    links = parse_links(parser, "--link", args.link)
    data = data_dir()
    if args.based_on is not None:
        source = _source_values(show_task(data, args.based_on)[0])
    else:
        _check_without_source(parser, args)
        source = NewTask(title=args.title, kind=args.kind)
    if args.note is not None:
        note = show_note(data, args.note)
        source = replace(source, bucket=note.bucket, labels=note.labels)
    task, position = add_task(data, _new_task(args, links, source), now=clock.now())
    if args.json:
        print_json({"task": task.summary(position)})
    else:
        print(f"追加しました: {task.id} {task.title}（キューの {position} 番目）")


def _check_without_source(parser: argparse.ArgumentParser, args: argparse.Namespace) -> None:
    """Report, as a usage error, what ``wq add`` needs or refuses without ``--from``."""
    if args.title is None:
        parser.error("タイトルを指定してください")
    if args.kind is None:
        parser.error("--kind を指定してください")
    if args.no_bucket and args.note is None:
        parser.error("--no-bucket は --from か --note と一緒に使ってください")
    if args.no_due:
        parser.error("--no-due は --from と一緒に使ってください")


def _source_values(task: Task) -> NewTask:
    """Return the values a task made from ``task`` takes over: all its fields but the status and history."""
    return NewTask(
        title=task.title,
        kind=task.kind,
        assignee=task.assignee,
        bucket=task.bucket,
        due=task.due,
        depends_on=task.depends_on,
        labels=task.labels,
        links=task.links,
        body=body_of(task.markdown),
    )


def _new_task(args: argparse.Namespace, links: tuple[Link, ...], source: NewTask) -> NewTask:
    """Return ``source`` with the options given: a single option replaces a field, a repeated one the whole list."""
    return NewTask(
        title=_given(args.title, source.title),
        kind=_given(args.kind, source.kind),
        assignee=_given(args.assignee, source.assignee),
        bucket=None if args.no_bucket else _given(args.bucket, source.bucket),
        due=None if args.no_due else _given(args.due, source.due),
        depends_on=tuple(args.depends_on) or source.depends_on,
        labels=tuple(args.label) or source.labels,
        links=links or source.links,
        status=args.status,
        body=_given(args.body, source.body),
        based_on=args.based_on,
        note=args.note,
    )


def _given[T](value: T | None, default: T) -> T:
    """Return ``value``, or ``default`` if the option was not given."""
    return default if value is None else value
