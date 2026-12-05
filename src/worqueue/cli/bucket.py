"""``wq bucket``: list the buckets, show one, change its links, and rename it.

The subcommands are ``list``, ``show``, ``edit``, and ``rename``.
"""

import argparse

from worqueue.cli.args import add_link_option, parse_links
from worqueue.cli.output import add_json_option, print_json
from worqueue.cli.show import render_links
from worqueue.cli.table import render_table
from worqueue.store.bucket_ops import (
    BucketEdit,
    edit_bucket,
    list_buckets,
    rename_bucket,
    show_bucket,
)
from worqueue.store.errors import BucketExistsError, WorqueueError
from worqueue.store.paths import data_dir

LABEL_WIDTH = len("COUNT: ")
NO_BUCKETS_MESSAGE = "バケットはありません"
# Options of ``wq bucket edit`` that change something; it needs at least one of them.
_EDIT_OPTIONS = ("add_link", "remove_link", "clear_links")


def register(subparsers: argparse._SubParsersAction) -> None:
    """Add ``wq bucket`` and its subcommands to the subcommands.

    Parameters
    ----------
    subparsers : argparse._SubParsersAction
        The subcommands of ``wq``.
    """
    parser = subparsers.add_parser(
        "bucket",
        help="バケットの一覧・表示・リンクの変更・名前の変更",
        description="バケットを一覧し、表示し、リンクを変え、名前を変える",
    )
    commands = parser.add_subparsers(title="コマンド", metavar="<command>", required=True)
    _register_list(commands)
    _register_show(commands)
    _register_edit(commands)
    _register_rename(commands)


def _register_list(commands: argparse._SubParsersAction) -> None:
    """Add ``wq bucket list``."""
    parser = commands.add_parser(
        "list",
        help="バケットの一覧",
        description="タスク（閉じたものも）とメモ（アーカイブしたものも）に付いているバケットと、buckets.yml にあるバケットを、"
        "それを持つタスクとメモの数とリンクの数とともに名前の順に出す",
    )
    add_json_option(parser)
    parser.set_defaults(run=run_list)


def _register_show(commands: argparse._SubParsersAction) -> None:
    """Add ``wq bucket show``."""
    parser = commands.add_parser(
        "show", help="1 つのバケットを表示する", description="バケットの付いているタスクとメモの数とリンクを出す"
    )
    parser.add_argument("name", metavar="<名前>", help="バケットの名前")
    add_json_option(parser)
    parser.set_defaults(run=run_show)


def _register_edit(commands: argparse._SubParsersAction) -> None:
    """Add ``wq bucket edit``."""
    parser = commands.add_parser("edit", help="バケットのリンクを変える", description="バケットのリンクを足し・外す")
    parser.add_argument("name", metavar="<名前>", help="バケットの名前（どのタスクにも付いていなくてよい）")
    add_link_option(
        parser, "--add-link", "リンクを足す。もうある場所なら、その表示名を置き換える（省けば表示名なし。繰り返し可）"
    )
    removal = parser.add_mutually_exclusive_group()
    removal.add_argument("--remove-link", action="append", default=[], metavar="<場所>", help="リンクを外す（繰り返し可）")
    removal.add_argument("--clear-links", action="store_true", help="リンクを空にする（--add-link と一緒なら置き換え）")
    add_json_option(parser)
    parser.set_defaults(run=lambda args: run_edit(parser, args))


def _register_rename(commands: argparse._SubParsersAction) -> None:
    """Add ``wq bucket rename``."""
    parser = commands.add_parser(
        "rename",
        help="バケットの名前を変える",
        description="バケットの名前を、それを持つすべてのタスク（閉じたものも）とメモ（アーカイブしたものも）で変える（1 コミット）",
    )
    parser.add_argument("old", metavar="<旧>", help="今の名前")
    parser.add_argument("new", metavar="<新>", help="新しい名前")
    parser.add_argument("--merge", action="store_true", help="新しい名前がもうあれば、1 つにまとめる")
    add_json_option(parser)
    parser.set_defaults(run=run_rename)


def run_list(args: argparse.Namespace) -> None:
    """Carry out ``wq bucket list``.

    Parameters
    ----------
    args : argparse.Namespace
        Parsed arguments.
    """
    buckets = list_buckets(data_dir())
    if args.json:
        print_json({"buckets": [bucket.summary() for bucket in buckets]})
        return
    if not buckets:
        print(NO_BUCKETS_MESSAGE)
        return
    rows = [[bucket.name, str(bucket.count), str(bucket.note_count), str(len(bucket.links))] for bucket in buckets]
    print(render_table(["NAME", "COUNT", "NOTES", "LINKS"], rows))


def run_show(args: argparse.Namespace) -> None:
    """Carry out ``wq bucket show``.

    Parameters
    ----------
    args : argparse.Namespace
        Parsed arguments.
    """
    bucket = show_bucket(data_dir(), args.name)
    if args.json:
        print_json({"bucket": bucket.summary()})
        return
    fields = [
        ("NAME", bucket.name),
        ("COUNT", str(bucket.count)),
        ("NOTES", str(bucket.note_count)),
        ("LINKS", render_links(bucket.links, LABEL_WIDTH)),
    ]
    print("\n".join(f"{name + ':':<{LABEL_WIDTH}}{value}" for name, value in fields))


def run_edit(parser: argparse.ArgumentParser, args: argparse.Namespace) -> None:
    """Carry out ``wq bucket edit``.

    Parameters
    ----------
    parser : argparse.ArgumentParser
        The parser of ``wq bucket edit``, to report a call that changes nothing or an
        ``--add-link`` with too many values.
    args : argparse.Namespace
        Parsed arguments.
    """
    if not any(getattr(args, name) not in (False, []) for name in _EDIT_OPTIONS):
        parser.error("変える項目を 1 つ以上指定してください")
    change = BucketEdit(
        add_links=parse_links(parser, "--add-link", args.add_link),
        remove_links=tuple(args.remove_link),
        clear_links=args.clear_links,
    )
    data = data_dir()
    _, changed = edit_bucket(data, args.name, change)
    bucket = show_bucket(data, args.name)
    if args.json:
        print_json({"bucket": bucket.summary(), "changed": changed})
    elif changed:
        print(f"変えました: バケット {bucket.name}（リンクを変更）")
    else:
        print(f"変えませんでした: バケット {bucket.name}（リンクは今と同じ）")


def run_rename(args: argparse.Namespace) -> None:
    """Carry out ``wq bucket rename``.

    Parameters
    ----------
    args : argparse.Namespace
        Parsed arguments.

    Raises
    ------
    WorqueueError
        If the new name is already a bucket without ``--merge``, with how to merge.
    """
    data = data_dir()
    try:
        tasks, notes, merged = rename_bucket(data, args.old, args.new, args.merge)
    except BucketExistsError as e:
        raise WorqueueError(f"{e}。まとめるには --merge を付けてください") from None
    bucket = show_bucket(data, args.new)
    if args.json:
        print_json({"bucket": bucket.summary(), "tasks": tasks, "notes": notes})
        return
    done = "まとめました" if merged else "名前を変えました"
    print(f"{done}: バケット {args.old.strip()} → {bucket.name}（{len(tasks)} 件のタスク、{len(notes)} 件のメモ）")
