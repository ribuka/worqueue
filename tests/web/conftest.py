"""Setup for Web UI server tests: a client of the app on the temporary data/."""

from collections.abc import Iterator
from datetime import datetime
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from worqueue.web.app import create_app
from worqueue.web.opener import Opener


@pytest.fixture
def memory_refresh_seconds() -> int:
    """Return the interval of the memory's reads the app is made with (a test overrides it to change it)."""
    return 30


@pytest.fixture
def client(data: Path, now: datetime, opener: Opener, memory_refresh_seconds: int) -> Iterator[TestClient]:
    """Return a client of the app on ``data``, as from 127.0.0.1, with the clock at ``now``, opening links with ``opener``."""
    app = create_app(data, lambda: now, opener, memory_refresh_seconds=memory_refresh_seconds)
    with TestClient(app, base_url="http://127.0.0.1") as client:
        yield client
