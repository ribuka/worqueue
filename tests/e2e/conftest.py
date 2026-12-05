"""E2E setup: the Web UI's server on a free port of 127.0.0.1, over the temporary data/ the test prepares without git."""

import logging
import re
import threading
import time
from collections.abc import Callable, Iterator
from datetime import UTC, datetime
from pathlib import Path

import pytest
import uvicorn
from playwright.sync_api import Locator, Page, Position, Route
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from worqueue.store import writing
from worqueue.web.app import create_app
from worqueue.web.opener import Opener

START_TIMEOUT_SECONDS = 10
# How long expect_body waits for the text, as Playwright's expect does by default.
EXPECT_TIMEOUT_SECONDS = 5
EXPECT_POLL_MS = 50
# How long hold_reads waits for a read to hold.
HOLD_TIMEOUT_MS = 5000
# The requests of the API the server answered, with their times (see timed): pytest shows them for a failed test.
SERVER_LOG = logging.getLogger("e2e.server")
SERVER_LOG.setLevel(logging.INFO)

# The body field of the detail panel's edit form: the element of its CodeMirror editor, and the editable element in it
# (which takes what is typed, filled, pasted and dropped).
BODY_EDITOR = "#edit-body .cm-editor"
BODY_CONTENT = "#edit-body .cm-content"
# The text of the CodeMirror editor whose element (.cm-editor) is given, read by the module the page loaded.
READ_BODY = """async (element) => {
  const { EditorView } = await import("/static/vendor/codemirror.js");
  return EditorView.findFromDOM(element).state.doc.toString();
}"""
# Focuses the CodeMirror editor whose element (.cm-editor) is given and selects [from, to).
SELECT = """async (element, [from, to]) => {
  const { EditorView } = await import("/static/vendor/codemirror.js");
  const view = EditorView.findFromDOM(element);
  view.focus();
  view.dispatch({ selection: { anchor: from, head: to } });
}"""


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
def style() -> Callable[[Locator, str], str]:
    """Return the function that reads one computed style property of an element.

    Returns
    -------
    Callable[[Locator, str], str]
        A function that returns `getComputedStyle(element)[name]` of the element of a locator, where `name` is the
        property's name in camel case (e.g. `"fontSize"`).
    """
    return lambda locator, name: locator.evaluate("(element, name) => getComputedStyle(element)[name]", name)


@pytest.fixture
def body_text(page: Page) -> Callable[[], str]:
    """Return the function that reads the text of the body field (a CodeMirror editor, bodyeditor.js) of the page."""
    return lambda: page.locator(BODY_EDITOR).evaluate(READ_BODY)


@pytest.fixture
def expect_body(page: Page, body_text: Callable[[], str]) -> Callable[[str], None]:
    """Return the function that waits until the text of the body field is the one given (failing after 5 seconds)."""

    def expect_text(text: str) -> None:
        deadline = time.monotonic() + EXPECT_TIMEOUT_SECONDS
        while (actual := body_text()) != text and time.monotonic() < deadline:
            page.wait_for_timeout(EXPECT_POLL_MS)
        assert actual == text

    return expect_text


@pytest.fixture
def fill_body(page: Page) -> Callable[[str], None]:
    """Return the function that replaces the text of the body field by the one given, as the keyboard would.

    It deletes all by the editor's keys (Ctrl+A, Delete), then inserts the text. Text typed or inserted by Playwright
    over several lines selected left an empty line after it, in a bare CodeMirror editor too (verified 2026-12-04 with
    Playwright 1.65.2 and Chrome).
    """

    def fill(text: str) -> None:
        page.locator(BODY_CONTENT).focus()
        page.keyboard.press("ControlOrMeta+a")
        page.keyboard.press("Delete")
        if text:
            page.keyboard.insert_text(text)

    return fill


@pytest.fixture
def put_body_cursor(page: Page) -> Callable[[int], None]:
    """Return the function that focuses the body field and puts its cursor at the offset given."""
    return lambda offset: page.locator(BODY_EDITOR).evaluate(SELECT, [offset, offset])


@pytest.fixture
def select_body(page: Page) -> Callable[[int, int], None]:
    """Return the function that focuses the body field and selects its characters [start, end) given."""
    return lambda start, end: page.locator(BODY_EDITOR).evaluate(SELECT, [start, end])


def timed(app: ASGIApp) -> ASGIApp:
    """Return ``app`` made to log, for each request of the API, when it started and how long the server took to answer it.

    The time is in UTC, as the lines of the CI log. The static files are not logged (the trace of the page has them).
    The lines go to the logger ``e2e.server`` at INFO, which pytest shows under "Captured log call" of a failed test:
    with the trace of the page, they tell a slow answer of the server from a page that did not ask or did not draw.

    Parameters
    ----------
    app : ASGIApp
        The app of the Web UI.

    Returns
    -------
    ASGIApp
        The app that runs ``app`` and logs each request once it is answered (or fails).
    """

    async def run(scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or not scope["path"].startswith("/api/"):
            await app(scope, receive, send)
            return
        started = datetime.now(UTC)
        start = time.perf_counter()
        status = None

        async def sending(message: Message) -> None:
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
            await send(message)

        try:
            await app(scope, receive, sending)
        finally:
            query = scope["query_string"].decode()
            SERVER_LOG.info(
                "%s %s %s%s -> %s in %.0f ms",
                started.strftime("%H:%M:%S.%f")[:-3],
                scope["method"],
                scope["path"],
                f"?{query}" if query else "",
                status,
                (time.perf_counter() - start) * 1000,
            )

    return run


@pytest.fixture
def hold_reads(page: Page) -> Callable[[re.Pattern[str], Callable[[], None]], Callable[[], None]]:
    """Return the function that holds the page's reads of the URLs given from before the action given runs.

    It runs the action, waits until a read is held (failing after 5 seconds), and returns the function that lets the
    held reads go, and every later one.
    """

    def hold(url: re.Pattern[str], action: Callable[[], None]) -> Callable[[], None]:
        held: list[Route] = []
        holding = True

        def handle(route: Route) -> None:
            if holding:
                held.append(route)
            else:
                route.continue_()

        def release() -> None:
            nonlocal holding
            holding = False
            for route in held:
                route.continue_()

        page.route(url, handle)
        action()
        for _ in range(HOLD_TIMEOUT_MS // EXPECT_POLL_MS):
            if held:
                return release
            page.wait_for_timeout(EXPECT_POLL_MS)
        raise AssertionError(f"no read of {url.pattern} was held")

    return hold


@pytest.fixture
def server(data: Path, now: datetime, opener: Opener, memory_refresh_seconds: int) -> Iterator[str]:
    """Serve the app on ``data`` in a thread until the test ends, and return its URL."""
    app = create_app(data, lambda: now, opener, memory_refresh_seconds=memory_refresh_seconds)
    config = uvicorn.Config(timed(app), host="127.0.0.1", port=0, log_level="warning")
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


# TEMPORARY (Issue #151 investigation): every API request and git command of the E2E run, per xdist worker.
import os as _os

from worqueue.store import repo as _repo

_PROBE = Path("test-results") / f"probe-{_os.environ.get('PYTEST_XDIST_WORKER', 'main')}.log"
_PROBE.parent.mkdir(exist_ok=True)
_PROBE_HANDLER = logging.FileHandler(_PROBE, encoding="utf-8")
_PROBE_HANDLER.setFormatter(logging.Formatter("%(message)s"))
SERVER_LOG.addHandler(_PROBE_HANDLER)


@pytest.fixture(autouse=True)
def _probe(request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    run = _repo._run

    def timed_run(args, cwd, env=None):  # noqa: ANN001, ANN202
        start = time.perf_counter()
        result = run(args, cwd, env)
        SERVER_LOG.info(
            "%s GIT %s thread=%s in %.0f ms",
            datetime.now(UTC).strftime("%H:%M:%S.%f")[:-3],
            " ".join(a for a in args if not a.startswith(("C:", "D:", "/"))),
            threading.current_thread().name,
            (time.perf_counter() - start) * 1000,
        )
        return result

    monkeypatch.setattr(_repo, "_run", timed_run)
    SERVER_LOG.info("TEST START %s", request.node.nodeid)
    yield
    SERVER_LOG.info("TEST END %s", request.node.nodeid)
