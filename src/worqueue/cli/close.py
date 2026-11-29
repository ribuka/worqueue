"""``wq close``: close a task as ``done`` or ``canceled`` and take it out of the queue."""

import argparse

from worqueue.cli import clock
from worqueue.cli.output import add_json_option, print_json
from worqueue.store.ops import close_task
from worqueue.store.paths import data_dir
from worqueue.store.task import CLOSED_STATUSES

# What the output says the task was made, by the status it is closed as.
_CLOSED_MESSAGES = {"done": "完了にしました", "canceled": "中止にしました"}


def register(subparsers: argparse._SubParsersAction) -> None:
    """Add ``wq close`` to the subcommands.

    Parameters
    ----------
    subparsers : argparse._SubParsersAction
        The subcommands of ``wq``.
    """
    parser = subparsers.add_parser(
        "close", help="閉じて（完了か中止にして）キューから外す", description="閉じて（完了か中止にして）キューから外す"
    )
    parser.add_argument("id", type=int, metavar="<ID>", help="タスクの ID")
    parser.add_argument(
        "--as",
        dest="status",
        default="done",
        choices=CLOSED_STATUSES,
        help="閉じたときの状態（done は完了、canceled はやめた）。既定は done",
    )
    parser.add_argument("--reason", metavar="<理由>", help="履歴に書く理由")
    add_json_option(parser)
    parser.set_defaults(run=run)


def run(args: argparse.Namespace) -> None:
    """Carry out ``wq close``.

    Parameters
    ----------
    args : argparse.Namespace
        Parsed arguments.
    """
    task = close_task(data_dir(), args.id, args.status, args.reason, now=clock.now())
    if args.json:
        print_json({"task": task.summary(None)})
    else:
        print(f"{_CLOSED_MESSAGES[task.status]}: {task.id} {task.title}")
