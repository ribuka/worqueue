"""``wq serve``: run the Web UI's server on 127.0.0.1 and open it in the browser.

When a Worqueue of the same data/ already serves on the port, it only opens that one.
"""

import argparse
import http.client
import json
import os
import sys
import urllib.request
import webbrowser
from pathlib import Path

import uvicorn

from worqueue.cli import clock
from worqueue.cli.output import add_json_option, print_json
from worqueue.cli.settings import config_dir, load_settings
from worqueue.store.errors import WorqueueError
from worqueue.store.paths import data_dir
from worqueue.web.app import SERVER_APP, create_app

HOST = "127.0.0.1"
# Seconds to wait for a server already on the port to answer ``GET /api/server``.
PROBE_TIMEOUT = 2


def register(subparsers: argparse._SubParsersAction) -> None:
    """Add ``wq serve`` to the subcommands.

    Parameters
    ----------
    subparsers : argparse._SubParsersAction
        The subcommands of ``wq``.
    """
    parser = subparsers.add_parser(
        "serve", help="Web UI のサーバーを立てる", description="Web UI のサーバーを 127.0.0.1 に立てる"
    )
    parser.add_argument(
        "--port",
        type=int,
        metavar="<番号>",
        help="待ち受けるポート。既定は config/settings.local.toml か config/settings.toml の [serve] port、無ければ 8765",
    )
    parser.add_argument("--no-browser", action="store_true", help="ブラウザを開かない")
    add_json_option(parser)
    parser.set_defaults(run=run)


def run(args: argparse.Namespace) -> None:
    """Carry out ``wq serve``: open a Worqueue of the same data/ already on the port, or serve until Ctrl+C.

    Parameters
    ----------
    args : argparse.Namespace
        Parsed arguments.

    Raises
    ------
    WorqueueError
        When a settings file is invalid, or a Worqueue of another data/ serves on the port.
    """
    settings = load_settings(config_dir())
    port = settings.serve.port if args.port is None else args.port
    url = f"http://{HOST}:{port}/"
    data = data_dir()
    running = find_running(port)
    if running is not None and not _same_place(running, data):
        raise WorqueueError(f"ポート {port} では別の data/ の Worqueue が動いています: {running.resolve()}")
    started = running is None
    if args.json:
        print_json({"url": url, "started": started})
    elif started:
        print(f"Worqueue: {url} （Ctrl+C で止める）")
    else:
        print(f"Worqueue: {url} はもう動いています")
    # Flush before serving blocks, so a reader of a pipe gets the URL now.
    sys.stdout.flush()
    if not args.no_browser:
        webbrowser.open(url)
    if started:
        app = create_app(data, lambda: clock.now(), memory_refresh_seconds=settings.serve.memory_refresh_seconds)
        uvicorn.run(app, host=HOST, port=port)


def find_running(port: int) -> Path | None:
    """Return the data/ of the Worqueue serving on 127.0.0.1 at ``port``, if one does.

    Parameters
    ----------
    port : int
        The port to ask.

    Returns
    -------
    Path or None
        The data/ that ``GET /api/server`` answers. None when nothing answers within
        ``PROBE_TIMEOUT`` seconds, or the answer is not 200 with the JSON of a Worqueue.
    """
    # Not ``build_opener``: it adds a proxy from the environment and follows redirects.
    # No proxy, as the server to ask is on this machine. No redirect, as only the first
    # answer of the port counts: a 3xx is not 200 even when it leads to a Worqueue.
    opener = urllib.request.OpenerDirector()
    for handler in (
        urllib.request.HTTPHandler(),
        urllib.request.HTTPErrorProcessor(),
        urllib.request.HTTPDefaultErrorHandler(),
    ):
        opener.add_handler(handler)
    try:
        with opener.open(f"http://{HOST}:{port}/api/server", timeout=PROBE_TIMEOUT) as response:
            if response.status != 200:
                return None
            body = json.loads(response.read())
    except (OSError, http.client.HTTPException, ValueError):
        # OSError covers a refused connection, a timeout, and an HTTP error status
        # (a 3xx too, as it is not followed); ValueError covers a body that is not UTF-8 JSON.
        return None
    if not isinstance(body, dict) or body.get("app") != SERVER_APP or not isinstance(body.get("data"), str):
        return None
    return Path(body["data"])


def _same_place(a: Path, b: Path) -> bool:
    """Tell whether two paths are the same place once resolved, ignoring case where the OS does."""
    return os.path.normcase(a.resolve()) == os.path.normcase(b.resolve())
