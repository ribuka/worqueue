"""``wq label``: list the labels, show one, and change a label's links (``list``, ``show``, ``edit``)."""

import argparse

from worqueue.cli.args import add_link_option, parse_links
from worqueue.cli.output import add_json_option, print_json
from worqueue.cli.show import render_links
from worqueue.cli.table import render_table
from worqueue.store.ops import LinkEdit, edit_label_links, list_labels, show_label
from worqueue.store.paths import data_dir

LABEL_WIDTH = len("COUNT: ")
NO_LABELS_MESSAGE = "ラベルはありません"
# Options of ``wq label edit`` that change something; it needs at least one of them.
_EDIT_OPTIONS = ("add_link", "remove_link", "clear_links")


def register(subparsers: argparse._SubParsersAction) -> None:
    """Add ``wq label`` and its subcommands to the subcommands.

    Parameters
    ----------
    subparsers : argparse._SubParsersAction
        The subcommands of ``wq``.
    """
    parser = subparsers.add_parser("label", help="ラベルの一覧・表示・リンクの変更", description="ラベルを一覧し、表示し、リンクを変える")
    commands = parser.add_subparsers(title="コマンド", metavar="<command>", required=True)
    _register_list(commands)
    _register_show(commands)
    _register_edit(commands)


def _register_list(commands: argparse._SubParsersAction) -> None:
    """Add ``wq label list``."""
    parser = commands.add_parser(
        "list", help="ラベルの一覧", description="タスクに付いているラベルと、リンクを持つラベルを名前の順に出す"
    )
    add_json_option(parser)
    parser.set_defaults(run=run_list)


def _register_show(commands: argparse._SubParsersAction) -> None:
    """Add ``wq label show``."""
    parser = commands.add_parser("show", help="1 つのラベルを表示する", description="ラベルの付いているタスクの数とリンクを出す")
    parser.add_argument("name", metavar="<名前>", help="ラベルの名前")
    add_json_option(parser)
    parser.set_defaults(run=run_show)


def _register_edit(commands: argparse._SubParsersAction) -> None:
    """Add ``wq label edit``."""
    parser = commands.add_parser("edit", help="ラベルのリンクを変える", description="ラベルのリンクを足し・外す")
    parser.add_argument("name", metavar="<名前>", help="ラベルの名前（どのタスクにも付いていなくてよい）")
    add_link_option(
        parser, "--add-link", "リンクを足す。もうある場所なら、その表示名を置き換える（省けば表示名なし。繰り返し可）"
    )
    removal = parser.add_mutually_exclusive_group()
    removal.add_argument("--remove-link", action="append", default=[], metavar="<場所>", help="リンクを外す（繰り返し可）")
    removal.add_argument("--clear-links", action="store_true", help="リンクを空にする（--add-link と一緒なら置き換え）")
    add_json_option(parser)
    parser.set_defaults(run=lambda args: run_edit(parser, args))


def run_list(args: argparse.Namespace) -> None:
    """Carry out ``wq label list``.

    Parameters
    ----------
    args : argparse.Namespace
        Parsed arguments.
    """
    labels = list_labels(data_dir())
    if args.json:
        print_json({"labels": [label.summary() for label in labels]})
        return
    if not labels:
        print(NO_LABELS_MESSAGE)
        return
    print(render_table(["NAME", "COUNT", "LINKS"], [[label.name, str(label.count), str(len(label.links))] for label in labels]))


def run_show(args: argparse.Namespace) -> None:
    """Carry out ``wq label show``.

    Parameters
    ----------
    args : argparse.Namespace
        Parsed arguments.
    """
    label = show_label(data_dir(), args.name)
    if args.json:
        print_json({"label": label.summary()})
        return
    fields = [("NAME", label.name), ("COUNT", str(label.count)), ("LINKS", render_links(label.links, LABEL_WIDTH))]
    print("\n".join(f"{name + ':':<{LABEL_WIDTH}}{value}" for name, value in fields))


def run_edit(parser: argparse.ArgumentParser, args: argparse.Namespace) -> None:
    """Carry out ``wq label edit``.

    Parameters
    ----------
    parser : argparse.ArgumentParser
        The parser of ``wq label edit``, to report a call that changes nothing or an
        ``--add-link`` with too many values.
    args : argparse.Namespace
        Parsed arguments.
    """
    if not any(getattr(args, name) not in (False, []) for name in _EDIT_OPTIONS):
        parser.error("変える項目を 1 つ以上指定してください")
    change = LinkEdit(
        add_links=parse_links(parser, "--add-link", args.add_link),
        remove_links=tuple(args.remove_link),
        clear_links=args.clear_links,
    )
    data = data_dir()
    _, changed = edit_label_links(data, args.name, change)
    label = show_label(data, args.name)
    if args.json:
        print_json({"label": label.summary(), "changed": changed})
    elif changed:
        print(f"変えました: ラベル {label.name}（リンクを変更）")
    else:
        print(f"変えませんでした: ラベル {label.name}（リンクは今と同じ）")
