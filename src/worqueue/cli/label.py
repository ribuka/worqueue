"""``wq label``: list the labels, show one, change its links and color, rename it, and delete it.

The subcommands are ``list``, ``show``, ``edit``, ``rename``, and ``delete``.
"""

import argparse

from worqueue.cli.args import add_link_option, parse_links
from worqueue.cli.output import add_json_option, print_json
from worqueue.cli.show import render_links
from worqueue.cli.table import render_table
from worqueue.store.errors import LabelExistsError, WorqueueError
from worqueue.store.label_ops import (
    LABEL_CHANGES,
    LabelEdit,
    delete_label,
    edit_label,
    existing_label,
    list_labels,
    rename_label,
    show_label,
)
from worqueue.store.paths import data_dir

LABEL_WIDTH = len("COUNT: ")
NO_LABELS_MESSAGE = "ラベルはありません"
# What ``wq label list`` and ``show`` print for a label without a color.
NO_COLOR = "-"
# Options of ``wq label edit`` that change something; it needs at least one of them.
_EDIT_OPTIONS = ("add_link", "remove_link", "clear_links", "color", "no_color")
# The name of each part of a label that ``wq label edit`` reports as unchanged.
_UNCHANGED_NAMES = {"links": "リンク", "color": "色"}


def register(subparsers: argparse._SubParsersAction) -> None:
    """Add ``wq label`` and its subcommands to the subcommands.

    Parameters
    ----------
    subparsers : argparse._SubParsersAction
        The subcommands of ``wq``.
    """
    parser = subparsers.add_parser(
        "label",
        help="ラベルの一覧・表示・変更・名前の変更・削除",
        description="ラベルを一覧し、表示し、リンクと色を変え、名前を変え、削除する",
    )
    commands = parser.add_subparsers(title="コマンド", metavar="<command>", required=True)
    _register_list(commands)
    _register_show(commands)
    _register_edit(commands)
    _register_rename(commands)
    _register_delete(commands)


def _register_list(commands: argparse._SubParsersAction) -> None:
    """Add ``wq label list``."""
    parser = commands.add_parser(
        "list", help="ラベルの一覧", description="タスクとメモに付いているラベルと、labels.yml にあるラベルを名前の順に出す"
    )
    add_json_option(parser)
    parser.set_defaults(run=run_list)


def _register_show(commands: argparse._SubParsersAction) -> None:
    """Add ``wq label show``."""
    parser = commands.add_parser(
        "show", help="1 つのラベルを表示する", description="ラベルの付いているタスクとメモの数と色とリンクを出す"
    )
    parser.add_argument("name", metavar="<名前>", help="ラベルの名前")
    add_json_option(parser)
    parser.set_defaults(run=run_show)


def _register_edit(commands: argparse._SubParsersAction) -> None:
    """Add ``wq label edit``."""
    parser = commands.add_parser("edit", help="ラベルのリンクと色を変える", description="ラベルのリンクを足し・外し、色を変える")
    parser.add_argument("name", metavar="<名前>", help="ラベルの名前（どのタスクにも付いていなくてよい）")
    add_link_option(
        parser, "--add-link", "リンクを足す。もうある場所なら、その表示名を置き換える（省けば表示名なし。繰り返し可）"
    )
    removal = parser.add_mutually_exclusive_group()
    removal.add_argument("--remove-link", action="append", default=[], metavar="<場所>", help="リンクを外す（繰り返し可）")
    removal.add_argument("--clear-links", action="store_true", help="リンクを空にする（--add-link と一緒なら置き換え）")
    color = parser.add_mutually_exclusive_group()
    color.add_argument("--color", metavar="<#rrggbb>", help="色（# と 16 進の 6 桁）")
    color.add_argument("--no-color", action="store_true", help="色を外す（Web UI が名前から決める色に戻す）")
    add_json_option(parser)
    parser.set_defaults(run=lambda args: run_edit(parser, args))


def _register_rename(commands: argparse._SubParsersAction) -> None:
    """Add ``wq label rename``."""
    parser = commands.add_parser(
        "rename",
        help="ラベルの名前を変える",
        description="ラベルの名前を、それを持つすべてのタスク（閉じたものも）とメモ（アーカイブしたものも）と labels.yml で変える（1 コミット）",
    )
    parser.add_argument("old", metavar="<旧>", help="今の名前")
    parser.add_argument("new", metavar="<新>", help="新しい名前")
    parser.add_argument("--merge", action="store_true", help="新しい名前がもうあれば、1 つにまとめる")
    add_json_option(parser)
    parser.set_defaults(run=run_rename)


def _register_delete(commands: argparse._SubParsersAction) -> None:
    """Add ``wq label delete``."""
    parser = commands.add_parser(
        "delete",
        help="ラベルを削除する",
        description="ラベルを、それを持つすべてのタスク（閉じたものも）とメモ（アーカイブしたものも）から外し、labels.yml から消す（1 コミット）",
    )
    parser.add_argument("name", metavar="<名前>", help="ラベルの名前")
    parser.add_argument("--yes", action="store_true", help="削除する（無ければ何もしない）")
    add_json_option(parser)
    parser.set_defaults(run=run_delete)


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
    rows = [
        [label.name, str(label.count), str(label.note_count), label.color or NO_COLOR, str(len(label.links))]
        for label in labels
    ]
    print(render_table(["NAME", "COUNT", "NOTES", "COLOR", "LINKS"], rows))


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
    fields = [
        ("NAME", label.name),
        ("COUNT", str(label.count)),
        ("NOTES", str(label.note_count)),
        ("COLOR", label.color or NO_COLOR),
        ("LINKS", render_links(label.links, LABEL_WIDTH)),
    ]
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
    if not any(getattr(args, name) not in (None, False, []) for name in _EDIT_OPTIONS):
        parser.error("変える項目を 1 つ以上指定してください")
    change = LabelEdit(
        add_links=parse_links(parser, "--add-link", args.add_link),
        remove_links=tuple(args.remove_link),
        clear_links=args.clear_links,
        color=args.color,
        clear_color=args.no_color,
    )
    data = data_dir()
    _, changed = edit_label(data, args.name, change)
    label = show_label(data, args.name)
    if args.json:
        print_json({"label": label.summary(), "changed": bool(changed)})
    elif changed:
        print(f"変えました: ラベル {label.name}（{'、'.join(LABEL_CHANGES[key] for key in changed)}）")
    else:
        print(f"変えませんでした: ラベル {label.name}（{'と'.join(_asked(change))}は今と同じ）")


def _asked(change: LabelEdit) -> list[str]:
    """Return the names of the parts of a label that ``change`` asks to change, in the order of ``LABEL_CHANGES``."""
    asked = {
        "links": bool(change.add_links or change.remove_links or change.clear_links),
        "color": change.color is not None or change.clear_color,
    }
    return [_UNCHANGED_NAMES[key] for key in LABEL_CHANGES if asked[key]]


def run_rename(args: argparse.Namespace) -> None:
    """Carry out ``wq label rename``.

    Parameters
    ----------
    args : argparse.Namespace
        Parsed arguments.

    Raises
    ------
    WorqueueError
        If the new name is already a label without ``--merge``, with how to merge.
    """
    data = data_dir()
    try:
        tasks, notes, merged = rename_label(data, args.old, args.new, args.merge)
    except LabelExistsError as e:
        raise WorqueueError(f"{e}。まとめるには --merge を付けてください") from None
    label = show_label(data, args.new)
    if args.json:
        print_json({"label": label.summary(), "tasks": tasks, "notes": notes})
        return
    done = "まとめました" if merged else "名前を変えました"
    print(f"{done}: ラベル {args.old.strip()} → {label.name}（{len(tasks)} 件のタスク、{len(notes)} 件のメモ）")


def run_delete(args: argparse.Namespace) -> None:
    """Carry out ``wq label delete``: without ``--yes``, refuse naming how many tasks and notes have the label.

    Parameters
    ----------
    args : argparse.Namespace
        Parsed arguments.

    Raises
    ------
    WorqueueError
        Without ``--yes`` (after checking that the label exists), writing nothing.
    """
    data = data_dir()
    if not args.yes:
        label = existing_label(data, args.name)
        raise WorqueueError(
            f"ラベル {label.name} は {label.count} 件のタスクと {label.note_count} 件のメモに付いています。"
            "削除するには --yes を付けてください"
        )
    tasks, notes = delete_label(data, args.name)
    name = args.name.strip()
    if args.json:
        print_json({"name": name, "tasks": tasks, "notes": notes})
        return
    print(f"削除しました: ラベル {name}（{len(tasks)} 件のタスク、{len(notes)} 件のメモから外しました）")
