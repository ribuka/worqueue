"""Shared test setup: a temporary data/, a git isolated from the user's configuration, and a recording opener."""

import base64
import subprocess
from collections.abc import Callable
from datetime import datetime
from pathlib import Path

import pytest

from worqueue.cli.settings import CONFIG_ENV
from worqueue.store.paths import DATA_ENV


@pytest.fixture(autouse=True)
def data(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Point ``WORQUEUE_DATA`` and ``WORQUEUE_CONFIG`` at temporary places and isolate git from the user's settings.

    Every test gets this, so no test can write to the real data/ or read the real
    config/. Neither directory is created: the code under test creates data/ when it
    writes, and a test that needs settings writes them to ``tmp_path / "config"``.
    """
    data = tmp_path / "data"
    monkeypatch.setenv(DATA_ENV, str(data))
    monkeypatch.setenv(CONFIG_ENV, str(tmp_path / "config"))
    gitconfig = tmp_path / "gitconfig"
    gitconfig.write_text("", encoding="utf-8")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(gitconfig))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    for role in ("AUTHOR", "COMMITTER"):
        monkeypatch.setenv(f"GIT_{role}_NAME", "Test")
        monkeypatch.setenv(f"GIT_{role}_EMAIL", "test@example.com")
    return data


@pytest.fixture
def now() -> datetime:
    """Return a fixed time in the local time zone, as the CLI passes ``datetime.now().astimezone()``."""
    return datetime(2026, 11, 24, 9, 10, 0).astimezone()


@pytest.fixture
def git() -> Callable[..., str]:
    """Return a function that runs git in a directory and returns its stdout."""

    def run(cwd: Path, *args: str) -> str:
        result = subprocess.run(
            ["git", "-C", str(cwd), *args], capture_output=True, encoding="utf-8", check=True
        )
        return result.stdout

    return run



# A PNG image of 1 x 1 pixel, which a browser can show.
PNG_BASE64 = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="


@pytest.fixture
def image_contents() -> dict[str, bytes]:
    """Return content of each type of image the bodies take, by extension: a real PNG, and the others' first bytes."""
    return {
        "png": base64.b64decode(PNG_BASE64),
        "jpg": bytes.fromhex("ffd8ffe0") + b"jpeg",
        "gif": b"GIF89a gif",
        "webp": b"RIFF" + bytes(4) + b"WEBPVP8 ",
    }


class RecordingOpener:
    """An ``Opener`` that records what it is asked to open in a list instead of opening it."""

    def __init__(self, calls: list[tuple[str, str]]) -> None:
        self.calls = calls

    def open(self, path: str) -> None:
        """Record ``("open", path)``."""
        self.calls.append(("open", path))

    def reveal(self, path: str) -> None:
        """Record ``("reveal", path)``."""
        self.calls.append(("reveal", path))


@pytest.fixture
def opened() -> list[tuple[str, str]]:
    """Return the calls the ``opener`` fixture records: ``("open", path)`` or ``("reveal", path)``, in order."""
    return []


@pytest.fixture
def opener(opened: list[tuple[str, str]]) -> RecordingOpener:
    """Return an opener for the Web UI's app that records into ``opened``, so no test starts Explorer."""
    return RecordingOpener(opened)
