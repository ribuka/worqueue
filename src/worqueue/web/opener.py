"""Opening a task's local link on this computer: the file or folder itself, or its folder in Explorer.

The server opens them because a page in the browser cannot open ``file://``.
``open_link`` decides what may be opened; an ``Opener`` does the opening, so that
tests pass one that records the calls instead of starting Explorer or an application.
"""

import os
import subprocess
from pathlib import Path
from typing import Literal, Protocol

from worqueue.store.errors import WorqueueError
from worqueue.store.task import Link

# Suffixes (lower case) of the files ``open`` refuses: they run programs. ``.lnk`` and
# ``.url`` can point at one, so they are refused too, shortcuts to folders included.
BLOCKED_SUFFIXES = frozenset(
    {
        ".exe", ".com", ".bat", ".cmd", ".ps1", ".psm1", ".vbs", ".vbe", ".js", ".jse", ".wsf", ".wsh", ".msi",
        ".msp", ".msc", ".scr", ".hta", ".cpl", ".lnk", ".url", ".reg", ".pif", ".jar", ".application", ".appref-ms",
    }
)

type OpenAction = Literal["open", "folder"]


class Opener(Protocol):
    """Opens local paths on this computer."""

    def open(self, path: str) -> None:
        """Open a file with its default application, or a folder in Explorer.

        Parameters
        ----------
        path : str
            An absolute path that exists.
        """
        ...

    def reveal(self, path: str) -> None:
        """Open the folder holding a file or folder in Explorer, with it selected.

        Parameters
        ----------
        path : str
            An absolute path that exists.
        """
        ...


class SystemOpener:
    """The real ``Opener``: ``os.startfile`` and ``explorer /select,``."""

    def open(self, path: str) -> None:
        """Open ``path`` as Explorer does on a double click.

        Parameters
        ----------
        path : str
            An absolute path that exists.
        """
        os.startfile(path)

    def reveal(self, path: str) -> None:
        """Open Explorer on the folder holding ``path``, with it selected.

        Parameters
        ----------
        path : str
            An absolute path that exists.
        """
        subprocess.Popen(["explorer", f"/select,{path}"])


def open_link(link: Link, action: OpenAction, opener: Opener) -> None:
    """Open a task's local link: the file or folder itself (``open``), or its folder (``folder``).

    Parameters
    ----------
    link : Link
        The link, as read from the task's file.
    action : {"open", "folder"}
        ``open`` opens a folder in Explorer and a file with its default
        application; ``folder`` opens the folder holding it with it selected.
    opener : Opener
        Does the opening.

    Raises
    ------
    WorqueueError
        If the link is a web link, its location does not exist, or ``open`` is
        asked for a file whose suffix is one of ``BLOCKED_SUFFIXES``.

    Notes
    -----
    The opener gets the location resolved to the file it names (``Path.resolve``),
    and the suffix is checked on that: Windows drops a trailing ``.`` from a name,
    and a symbolic link may point at another file, so the location as written could
    otherwise open a program behind another suffix.
    """
    if link.is_web:
        raise WorqueueError("ウェブのリンクはブラウザで開いてください")
    try:
        path = Path(link.url).resolve(strict=True)
    except OSError:
        raise WorqueueError(f"ファイルがありません: {link.url}") from None
    if action == "folder":
        opener.reveal(str(path))
        return
    if not path.is_dir() and path.suffix.lower() in BLOCKED_SUFFIXES:
        raise WorqueueError(f"実行ファイルは開けません: {link.url}")
    opener.open(str(path))
