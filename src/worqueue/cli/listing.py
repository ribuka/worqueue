"""``wq list``: show the queue from the top, optionally narrowed by a condition."""

import argparse

from worqueue.cli.output import add_json_option, print_json
from worqueue.cli.table import render_table
from worqueue.store.ops import checked_filter, list_queue
from worqueue.store.paths import data_dir
from worqueue.store.task import KINDS, OPEN_STATUSES

HEADER = ["#", "ID", "STATUS", "KIND", "ASSIGNEE", "DUE", "LABELS", "TITLE"]
EMPTY_MESSAGE = "キューは空です"
NO_MATCH_MESSAGE = "条件に合うタスクはありません"


def register(subparsers: argparse._SubParsersAction) -> None:
    """Add ``wq list`` to the subcommands.

    Parameters
    ----------
    subparsers : argparse._SubParsersAction
        The subcommands of ``wq``.
    """
    parser = subparsers.add_parser("list", help="キューを上から表示する", description="キューを上から表示する")
    parser.add_argument(
        "--label", action="append", default=[], metavar="<名前>", help="このラベルをすべて持つタスク（繰り返し可）"
    )
    parser.add_argument("--assignee", metavar="<名前>", help="担当がこの名前のタスク")
    parser.add_argument("--kind", choices=KINDS, help="この種別のタスク")
    parser.add_argument("--status", choices=OPEN_STATUSES, help="この状態のタスク")
    parser.add_argument("--search", metavar="<文字>", help="タイトルにこの文字を含むタスク（大文字・小文字を区別しない）")
    add_json_option(parser)
    parser.set_defaults(run=run)


def run(args: argparse.Namespace) -> None:
    """Carry out ``wq list``.

    Parameters
    ----------
    args : argparse.Namespace
        Parsed arguments.
    """
    condition = checked_filter(
        labels=tuple(args.label), assignee=args.assignee, kind=args.kind, status=args.status, search=args.search
    )
    tasks = list_queue(data_dir())
    # Positions count the whole queue, so that they mean what ``wq move --to`` takes.
    shown = [(i, task) for i, task in enumerate(tasks, start=1) if condition.matches(task)]
    if args.json:
        print_json({"tasks": [task.summary(i) for i, task in shown]})
    elif not tasks:
        print(EMPTY_MESSAGE)
    elif not shown:
        print(NO_MATCH_MESSAGE)
    else:
        rows = [
            [
                str(i),
                str(t.id),
                t.status,
                t.kind,
                t.assignee,
                t.due.isoformat() if t.due else "-",
                ", ".join(t.labels) or "-",
                t.title,
            ]
            for i, t in shown
        ]
        print(render_table(HEADER, rows))
