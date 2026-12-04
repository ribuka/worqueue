"""``wq list``: show the queue from the top, or the closed tasks, optionally narrowed by a condition."""

import argparse

from worqueue.cli.output import add_json_option, print_json
from worqueue.cli.table import render_table
from worqueue.store.ops import checked_filter, list_closed, list_queue
from worqueue.store.paths import data_dir
from worqueue.store.task import CLOSED_STATUSES, KINDS, STATUSES, Task

HEADER = ["#", "ID", "STATUS", "KIND", "ASSIGNEE", "BUCKET", "DUE", "LABELS", "TITLE"]
EMPTY_MESSAGE = "キューは空です"
NO_CLOSED_MESSAGE = "閉じたタスクはありません"
NO_MATCH_MESSAGE = "条件に合うタスクはありません"
STATES = ("open", "closed")


def register(subparsers: argparse._SubParsersAction) -> None:
    """Add ``wq list`` to the subcommands.

    Parameters
    ----------
    subparsers : argparse._SubParsersAction
        The subcommands of ``wq``.
    """
    parser = subparsers.add_parser("list", help="キューを上から（または閉じたタスクを）表示する", description="キューを上から（または閉じたタスクを）表示する")
    parser.add_argument(
        "--state",
        choices=STATES,
        help="open はキュー、closed は閉じたタスク（ID の大きい順）。既定は --status が done か canceled なら closed、ほかは open",
    )
    parser.add_argument(
        "--label", action="append", default=[], metavar="<名前>", help="このラベルをすべて持つタスク（繰り返し可）"
    )
    parser.add_argument("--assignee", metavar="<名前>", help="担当がこの名前のタスク")
    parser.add_argument("--bucket", metavar="<名前>", help="バケットがこの名前のタスク（None ならバケットの無いタスク）")
    parser.add_argument("--kind", choices=KINDS, help="この種別のタスク")
    parser.add_argument("--status", choices=STATUSES, help="この状態のタスク")
    parser.add_argument("--search", metavar="<文字>", help="タイトルにこの文字を含むタスク（大文字・小文字を区別しない）")
    add_json_option(parser)
    parser.set_defaults(run=lambda args: run(parser, args))


def run(parser: argparse.ArgumentParser, args: argparse.Namespace) -> None:
    """Carry out ``wq list``.

    Parameters
    ----------
    parser : argparse.ArgumentParser
        The parser of ``wq list``, to report a state that does not fit the status.
    args : argparse.Namespace
        Parsed arguments.
    """
    status_state = None if args.status is None else ("closed" if args.status in CLOSED_STATUSES else "open")
    if args.state is not None and status_state not in (None, args.state):
        parser.error(f"--state {args.state} と --status {args.status} は一緒に使えません")
    condition = checked_filter(
        labels=tuple(args.label),
        assignee=args.assignee,
        bucket=args.bucket,
        kind=args.kind,
        status=args.status,
        search=args.search,
    )
    if (args.state or status_state) == "closed":
        tasks = list_closed(data_dir())
        shown: list[tuple[int | None, Task]] = [(None, task) for task in tasks if condition.matches(task)]
        empty_message = NO_CLOSED_MESSAGE
    else:
        tasks = list_queue(data_dir())
        # Positions count the whole queue, so that they mean what ``wq move --to`` takes.
        shown = [(i, task) for i, task in enumerate(tasks, start=1) if condition.matches(task)]
        empty_message = EMPTY_MESSAGE
    if args.json:
        print_json({"tasks": [task.summary(i) for i, task in shown]})
    elif not tasks:
        print(empty_message)
    elif not shown:
        print(NO_MATCH_MESSAGE)
    else:
        print(render_table(HEADER, [_row(i, task) for i, task in shown]))


def _row(position: int | None, task: Task) -> list[str]:
    """Return the cells of one task's row; ``-`` for no position or an empty field."""
    return [
        "-" if position is None else str(position),
        str(task.id),
        task.status,
        task.kind,
        task.assignee,
        task.bucket or "-",
        task.due.isoformat() if task.due else "-",
        ", ".join(task.labels) or "-",
        task.title,
    ]
