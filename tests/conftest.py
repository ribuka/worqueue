"""Shared test setup: a temporary data/, a git isolated from the user's configuration and run only where checked, a recording opener, and the --shard option that splits a run."""

import base64
import subprocess
from collections.abc import Callable
from datetime import datetime
from pathlib import Path

import pytest

from worqueue.cli.settings import CONFIG_ENV
from worqueue.store import writing
from worqueue.store.paths import DATA_ENV

# Marks a test whose store writes run git although it does not request the ``git`` fixture.
REAL_GIT_MARKER = "real_git"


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


def check_nothing(data: Path) -> None:
    """Check nothing, in place of the store's ``check_git``."""


def make_no_repo(data: Path) -> list[Path]:
    """Make no repository and return a new empty list of files to commit, in place of the store's ``ensure_repo``."""
    return []


def commit_nothing(data: Path, paths: list[Path], message: str) -> None:
    """Commit nothing, in place of the store's ``commit``."""


@pytest.fixture(autouse=True)
def git_in_store_writes(request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch) -> bool:
    """Make the store's writes run git only in a test that requests ``git`` or is marked ``real_git``; return whether they do.

    Each write starts git four times (checking it, adding, and committing), which took 9 of every 10 seconds of the
    tests. A test that checks the commits reads them with the ``git`` fixture, so the other tests' writes commit
    nothing: their files are written, and data/ does not become a git repository. A test that checks git's own
    behavior without reading the commits is marked ``real_git``. ``writing`` imported the names from ``repo``, so
    they are replaced in ``writing``. The E2E tests extend this fixture with their own of the same name.
    """
    if "git" in request.fixturenames or request.node.get_closest_marker(REAL_GIT_MARKER):
        return True
    monkeypatch.setattr(writing, "check_git", check_nothing)
    monkeypatch.setattr(writing, "ensure_repo", make_no_repo)
    monkeypatch.setattr(writing, "commit", commit_nothing)
    return False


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


def parse_shard(value: str) -> tuple[int, int]:
    """Return the shard ``(index, count)`` that the value ``I/N`` of ``--shard`` names.

    Parameters
    ----------
    value : str
        The value of ``--shard``, e.g. ``"2/3"``.

    Returns
    -------
    tuple[int, int]
        The 1-based index of the shard and the number of shards.

    Raises
    ------
    pytest.UsageError
        If the value is not ``I/N`` with integers ``1 <= I <= N``.
    """
    index, _, count = value.partition("/")
    if not (index.isdecimal() and count.isdecimal() and 1 <= int(index) <= int(count)):
        raise pytest.UsageError(f"--shard must be I/N with 1 <= I <= N: {value}")
    return int(index), int(count)


def pytest_addoption(parser: pytest.Parser) -> None:
    """Add ``--shard I/N``, which runs only the I-th of N shards of the tests selected (CI splits the E2E tests)."""
    parser.addoption(
        "--shard",
        metavar="I/N",
        help="run only the tests whose position in collection order, divided by N, leaves I - 1",
    )


def pytest_configure(config: pytest.Config) -> None:
    """Check the value of ``--shard`` before the run starts, so a wrong one stops pytest with its usage error.

    Checking it only when the tests are collected would raise in the xdist workers, and the controller would stop with
    an internal error instead.
    """
    value = config.getoption("shard")
    if value is not None:
        parse_shard(value)


@pytest.hookimpl(trylast=True)
def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    """Keep only the tests of the shard ``--shard`` names, among those left after ``-m`` and ``-k``.

    The tests are numbered from 0 in collection order, the same in every run and every xdist worker, so the runs of
    ``1/N`` to ``N/N`` split the tests without overlap or gap, and the adjacent tests of one file go to different shards.
    """
    value = config.getoption("shard")
    if value is None:
        return
    index, count = parse_shard(value)
    kept: list[pytest.Item] = []
    deselected: list[pytest.Item] = []
    for position, item in enumerate(items):
        (kept if position % count == index - 1 else deselected).append(item)
    config.hook.pytest_deselected(items=deselected)
    items[:] = kept
