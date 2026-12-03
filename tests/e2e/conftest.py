"""E2E setup: the Web UI's server on a free port of 127.0.0.1, over the temporary data/."""

import threading
import time
from collections.abc import Callable, Iterator
from datetime import datetime
from pathlib import Path

import pytest
import uvicorn
from playwright.sync_api import Locator, Position

from worqueue.web.app import create_app
from worqueue.web.opener import Opener

START_TIMEOUT_SECONDS = 10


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
