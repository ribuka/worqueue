"""E2E setup: the Web UI's server on a free port of 127.0.0.1, over the temporary data/ the test prepares without git."""

import threading
import time
from collections.abc import Callable, Iterator
from datetime import datetime
from pathlib import Path

import pytest
import uvicorn
from playwright.sync_api import Locator, Position

from worqueue.store import writing
from worqueue.web.app import create_app
from worqueue.web.opener import Opener

START_TIMEOUT_SECONDS = 10


def skipped_on[**P, R](thread: int, function: Callable[P, R], skipped: Callable[[], R]) -> Callable[P, R]:
    """Return ``function`` made to return ``skipped()`` instead of running when called on the thread ``thread``.

    Parameters
    ----------
    thread : int
        The ``threading.get_ident()`` of the thread where ``function`` does not run.
    function : Callable
        The function to run on the other threads.
    skipped : Callable
        Makes the value returned on ``thread``, made anew at each call.

    Returns
    -------
    Callable
        The function that runs ``function`` only on the other threads.
    """

    def run(*args: P.args, **kwargs: P.kwargs) -> R:
        if threading.get_ident() == thread:
            return skipped()
        return function(*args, **kwargs)

    return run


@pytest.fixture(autouse=True)
def git_in_store_writes(monkeypatch: pytest.MonkeyPatch) -> None:
    """Make the store's writes called on the test's thread run no git; the server's writes still commit.

    This replaces the fixture of the same name in ``tests/conftest.py``, which decides by the ``git`` fixture.
    A test prepares its data with the store's operations, and each starts git four times (checking it, adding, and
    committing), which took about 4 of every 10 seconds of the E2E tests. The server runs its writes on other
    threads, so what the page writes is committed as without the tests. ``writing`` imported the names from
    ``repo``, so they are replaced in ``writing``.
    """
    thread = threading.get_ident()
    monkeypatch.setattr(writing, "check_git", skipped_on(thread, writing.check_git, lambda: None))
    monkeypatch.setattr(writing, "ensure_repo", skipped_on(thread, writing.ensure_repo, list))
    monkeypatch.setattr(writing, "commit", skipped_on(thread, writing.commit, lambda: None))


@pytest.fixture
def memory_refresh_seconds() -> int:
    """Return the interval of the memory's reads the server is made with (a test overrides it to change it)."""
    return 30


@pytest.fixture
def lower_half() -> Callable[[Locator], Position]:
    """Return the function that gives the position a drag drops on, in the lower half of an element.

    Returns
    -------
    Callable[[Locator], Position]
        A function that returns, for an element, the position 10px from its left edge and 3px above its bottom edge.
    """

    def position(target: Locator) -> Position:
        box = target.bounding_box()
        assert box is not None
        return {"x": 10, "y": box["height"] - 3}

    return position


@pytest.fixture
def server(data: Path, now: datetime, opener: Opener, memory_refresh_seconds: int) -> Iterator[str]:
    """Serve the app on ``data`` in a thread until the test ends, and return its URL."""
    app = create_app(data, lambda: now, opener, memory_refresh_seconds=memory_refresh_seconds)
    config = uvicorn.Config(app, host="127.0.0.1", port=0, log_level="warning")
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.monotonic() + START_TIMEOUT_SECONDS
    while not server.started:
        if time.monotonic() > deadline or not thread.is_alive():
            raise RuntimeError("the Web UI's server did not start")
        time.sleep(0.05)
    port = server.servers[0].sockets[0].getsockname()[1]
    yield f"http://127.0.0.1:{port}/"
    server.should_exit = True
    thread.join(START_TIMEOUT_SECONDS)
