"""Argument types and options shared by the subcommands of ``wq``."""

import argparse
import re
from datetime import date

from worqueue.store.task import Link

_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def parse_date(text: str) -> date:
    """Parse a date argument such as ``--due``: a valid date in the ``YYYY-MM-DD`` form.

    Parameters
    ----------
    text : str
        The argument.

    Returns
    -------
    date
        The date.

    Raises
    ------
    argparse.ArgumentTypeError
        If ``text`` is not a valid date in the ``YYYY-MM-DD`` form.
    """
    try:
        if _DATE.match(text):
            return date.fromisoformat(text)
    except ValueError:
        pass
    raise argparse.ArgumentTypeError(f"YYYY-MM-DD の形の日付にしてください: {text}")


def add_link_option(parser: argparse.ArgumentParser, flag: str, help_text: str) -> None:
    """Add a repeatable option that takes a link: ``<flag> <場所> [<表示名>]``.

    Parameters
    ----------
    parser : argparse.ArgumentParser
        The subcommand's parser.
    flag : str
        The option, such as ``--link``.
    help_text : str
        Its help.
    """
    parser.add_argument(flag, nargs="+", action="append", default=[], metavar=("<場所>", "<表示名>"), help=help_text)


def parse_links(parser: argparse.ArgumentParser, flag: str, values: list[list[str]]) -> tuple[Link, ...]:
    """Return the links given to an option added by ``add_link_option``, unchecked.

    Parameters
    ----------
    parser : argparse.ArgumentParser
        The subcommand's parser, to report an option with too many values.
    flag : str
        The option.
    values : list of list of str
        The values of each use of the option.

    Returns
    -------
    tuple of Link
        One link per use: its location and its name, or None without one.
    """
    if any(len(value) > 2 for value in values):
        parser.error(f"{flag} は <場所> [<表示名>] にしてください")
    return tuple(Link(value[0], value[1] if len(value) == 2 else None) for value in values)
