"""E2E setup: the Web UI's server on a free port of 127.0.0.1, over the temporary data/ the test prepares without git."""

import logging
import re
import socket
import threading
import time
from collections.abc import Callable, Container, Iterator
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urlsplit

import pytest
import uvicorn
from playwright.sync_api import Locator, Page, Position, Response, Route, expect
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from worqueue.store import writing
from worqueue.web.app import create_app
from worqueue.web.opener import Opener

START_TIMEOUT_SECONDS = 10
# The ports from 1024 up that Chrome refuses to open (net::ERR_UNSAFE_PORT), found by fetching every port from 1024 to
# 65535 in Chrome 158 (2026-12-05). The OS gives them to a socket bound to port 0 when its range of dynamic ports starts
# below them (Windows, from 1024 on a machine whose range was changed).
CHROME_UNSAFE_PORTS = frozenset(
    {1719, 1720, 1723, 2049, 3659, 4045, 5060, 5061, 6000, 6566, 6665, 6666, 6667, 6668, 6669, 6697, 10080}
)
# How long expect_body waits for the text, as Playwright's expect does by default.
EXPECT_TIMEOUT_SECONDS = 5
EXPECT_POLL_MS = 50
# How long hold_reads and hold_writes wait for a request to hold.
HOLD_TIMEOUT_MS = 5000
# How long wait_for_write waits for the server to answer a write of the page.
WRITE_TIMEOUT_MS = 30_000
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
# The box of the element given in the viewport (its getBoundingClientRect).
READ_BOX = """(element) => {
  const { top, bottom, left, right } = element.getBoundingClientRect();
  return { top, bottom, left, right };
}"""
# The selection ({from, to}) of the CodeMirror editor whose element (.cm-editor) is given.
READ_BODY_SELECTION = """async (element) => {
  const { EditorView } = await import("/static/vendor/codemirror.js");
  const { from, to } = EditorView.findFromDOM(element).state.selection.main;
  return { from, to };
}"""
# Whether the focus is in the element given.
HAS_FOCUS = "(element) => element.contains(document.activeElement)"
# Where 本文を編集 may be on the body's frame: its middle this far from the frame's top line at most, and its right edge
# this far inside the frame's right edge (8px by app.css).
BODY_EDIT_MIDDLE_PX = 2
BODY_EDIT_INSET_PX = (4, 12)
# The page's selection with whitespace removed, and whether both of its ends are in the element given.
READ_SELECTION = """(element) => {
  const selection = window.getSelection();
  return {
    text: selection.toString().replace(/\\s+/g, ""),
    within: element.contains(selection.anchorNode) && element.contains(selection.focusNode),
  };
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
def git_in_store_writes(git_in_store_writes: bool, monkeypatch: pytest.MonkeyPatch) -> bool:
    """Make the store's writes run git only for the page, in a test where ``tests/conftest.py`` lets them run it.

    This extends the fixture of the same name in ``tests/conftest.py``, which lets the writes run git only in a test
    that requests ``git`` or is marked ``real_git``; in the other tests, neither the test's writes nor the page's
    (the server's) run git. In a test where they run it, the writes called on the test's thread run no git: a test
    prepares its data with the store's operations, and each starts git four times (checking it, adding, and
    committing), which took about 4 of every 10 seconds of the E2E tests. The server runs its writes on other
    threads, so what the page writes is committed as without the tests. ``writing`` imported the names from
    ``repo``, so they are replaced in ``writing``.

    Returns
    -------
    bool
        Whether the page's writes run git.
    """
    if not git_in_store_writes:
        return False
    thread = threading.get_ident()
    monkeypatch.setattr(writing, "check_git", skipped_on(thread, writing.check_git, lambda: None))
    monkeypatch.setattr(writing, "ensure_repo", skipped_on(thread, writing.ensure_repo, list))
    monkeypatch.setattr(writing, "commit", skipped_on(thread, writing.commit, lambda: None))
    return True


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
def selection(page: Page) -> Callable[[Locator], tuple[str, bool]]:
    """Return the function that reads the page's selection in relation to an element.

    Returns
    -------
    Callable[[Locator], tuple[str, bool]]
        A function that returns the text selected in the page with whitespace removed, and whether both ends of the
        selection (its anchor and focus) are in the element of the locator.
    """

    def read(locator: Locator) -> tuple[str, bool]:
        found = locator.evaluate(READ_SELECTION)
        return found["text"], found["within"]

    return read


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


def overlap(one: dict[str, float], other: dict[str, float]) -> bool:
    """Return whether two boxes (as READ_BOX reads them) overlap."""
    return (
        one["left"] < other["right"]
        and other["left"] < one["right"]
        and one["top"] < other["bottom"]
        and other["top"] < one["bottom"]
    )


@pytest.fixture
def expect_on_body_frame() -> Callable[[Locator, Locator, Locator], None]:
    """Return the function that checks that 本文を編集 is on the top line of the body's frame, near its right corner.

    The function takes the button, the body (the element with the frame), and the element above the frame. It asserts
    that the button's vertical middle is on the body's top edge (within BODY_EDIT_MIDDLE_PX), that its right edge is
    BODY_EDIT_INSET_PX inside the body's, and that it overlaps neither the body's first element nor the element above.
    """

    def check(button: Locator, body: Locator, above: Locator) -> None:
        place = button.evaluate(READ_BOX)
        frame = body.evaluate(READ_BOX)
        assert abs((place["top"] + place["bottom"]) / 2 - frame["top"]) <= BODY_EDIT_MIDDLE_PX
        low, high = BODY_EDIT_INSET_PX
        assert low <= frame["right"] - place["right"] <= high
        assert not overlap(place, body.locator(":scope > :first-child").evaluate(READ_BOX))
        assert not overlap(place, above.evaluate(READ_BOX))

    return check


@pytest.fixture
def pick_bucket(page: Page) -> Callable[..., None]:
    """Return the function that picks a bucket in an edit form, as 保存 and 作成 need one (Issue #180).

    The function takes the bucket's name and the id of the field's button (``edit-bucket`` for the task's form, the
    default; ``note-edit-bucket`` for the note's). It types the name in the field's popup and clicks the row of that
    name, or the row that makes it while no bucket read has it (the popup offers the buckets once its read is answered).
    """

    def pick(name: str, field: str = "edit-bucket") -> None:
        page.click(f"#{field}")
        page.fill(f"#{field}-input", name)
        rows = page.locator(f"#{field}-menu").locator(".menu-item, .picker-create")
        rows.filter(has_text=re.compile(f"^(「{re.escape(name)}」を作る|{re.escape(name)})$")).first.click()
        expect(page.locator(f"#{field}-chips .bucket-chip")).to_have_text(name)

    return pick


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


@dataclass(frozen=True)
class HeldRequests:
    """The requests ``hold_reads`` or ``hold_writes`` held.

    Attributes
    ----------
    routes : list[Route]
        The held requests, in the order the page sent them. A test may answer each itself (``continue_``,
        ``fulfill``) instead of calling ``release``.
    release : Callable[[], None]
        Lets the held requests go on, and every later one.
    """

    routes: list[Route]
    release: Callable[[], None]


def hold_requests(
    page: Page, url: re.Pattern[str], holds: Callable[[Route, int], bool], action: Callable[[], None], count: int
) -> HeldRequests:
    """Hold the page's requests to ``url`` that ``holds`` picks from before ``action`` runs, and wait for ``count``.

    Parameters
    ----------
    page : Page
        The page whose requests are routed.
    url : re.Pattern[str]
        The URLs of the requests routed.
    holds : Callable[[Route, int], bool]
        Whether to hold a request, given its route and how many requests are held already; one not held goes on.
    action : Callable[[], None]
        Makes the page send the requests.
    count : int
        How many held requests to wait for.

    Returns
    -------
    HeldRequests
        The held requests, once ``count`` are held.

    Raises
    ------
    AssertionError
        If fewer than ``count`` requests are held in 5 seconds.
    """
    held: list[Route] = []
    holding = True

    def handle(route: Route) -> None:
        if holding and holds(route, len(held)):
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
        if len(held) >= count:
            return HeldRequests(held, release)
        page.wait_for_timeout(EXPECT_POLL_MS)
    raise AssertionError(f"{len(held)} of {count} requests to {url.pattern} were held")


@pytest.fixture
def hold_reads(page: Page) -> Callable[..., HeldRequests]:
    """Return the function that holds the page's reads of the URLs given from before the action given runs.

    The function takes the URLs (``re.Pattern[str]``) and the action, and optionally ``count`` (how many reads to wait
    for, 1 by default) and ``at_most`` (how many reads to hold; the later ones go on, as if released; all by default).
    It runs the action, waits until ``count`` reads are held (failing after 5 seconds), and returns the
    ``HeldRequests``. It holds the requests of every method to the URLs.
    """

    def hold_the_reads(
        url: re.Pattern[str], action: Callable[[], None], count: int = 1, at_most: int | None = None
    ) -> HeldRequests:
        return hold_requests(page, url, lambda _route, held: at_most is None or held < at_most, action, count)

    return hold_the_reads


@pytest.fixture
def hold_writes(page: Page) -> Callable[..., HeldRequests]:
    """Return the function that holds the page's writes of a method to the URLs given from before the action given runs.

    The function takes the URLs (``re.Pattern[str]``), the method of the writes held (e.g. ``"PATCH"``), the action,
    and optionally ``count`` (how many writes to wait for, 1 by default). The requests of the other methods to the
    URLs (e.g. ``GET`` of the same task) go on. It runs the action, waits until ``count`` writes are held (failing
    after 5 seconds), and returns the ``HeldRequests``.
    """

    def hold_the_writes(url: re.Pattern[str], method: str, action: Callable[[], None], count: int = 1) -> HeldRequests:
        return hold_requests(page, url, lambda route, _held: route.request.method == method, action, count)

    return hold_the_writes


@pytest.fixture
def press_while_answered(page: Page) -> Callable[[Locator, HeldRequests, re.Pattern[str]], None]:
    """Return the function that presses a row and lets the reads held be answered before the pointer is released.

    The function takes the row, the ``HeldRequests`` of ``hold_reads``, and the URLs held. When it returns, the page has
    handled the answer and the pointer is still down on the row: the test releases it (``page.mouse.up()``), after
    moving it off the row or not.
    """

    def press(row: Locator, held: HeldRequests, url: re.Pattern[str]) -> None:
        row.hover()
        page.mouse.down()
        with page.expect_response(url):
            held.release()
        page.wait_for_timeout(300)  # the answer would have been drawn by now

    return press


def bound_socket(refused: Container[int]) -> socket.socket:
    """Return a socket bound to a free port of 127.0.0.1 the OS chose, other than the ports ``refused``.

    The sockets bound to a refused port stay bound until a port is found, so that the OS does not give it again.

    Parameters
    ----------
    refused : Container[int]
        The ports the socket must not be bound to.

    Returns
    -------
    socket.socket
        The bound socket, not yet listening.
    """
    skipped: list[socket.socket] = []
    try:
        while True:
            sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            sock.bind(("127.0.0.1", 0))
            if sock.getsockname()[1] not in refused:
                return sock
            skipped.append(sock)
    finally:
        for sock in skipped:
            sock.close()


@pytest.fixture
def wait_for_write(page: Page) -> Callable[[str, Callable[[], None]], None]:
    """Return the function that runs the action given and waits until the server answers the page's write to a path.

    The function takes the path of the API (e.g. ``/api/tasks/1``) and the action that makes the page write to it
    (any method but ``GET``), and fails if no answer comes in 30 seconds. A check that follows a write waits for it
    with this first: a write that commits to data/'s git took over 5 seconds, Playwright's wait for ``expect``, on
    CI's slow runners (Issue #151), and ``expect``'s wait stays 5 seconds for the other checks.
    """

    def wait(path: str, action: Callable[[], None]) -> None:
        def is_write(response: Response) -> bool:
            return response.request.method != "GET" and urlsplit(response.url).path == path

        with page.expect_response(is_write, timeout=WRITE_TIMEOUT_MS):
            action()

    return wait


@pytest.fixture
def refused_ports() -> Container[int]:
    """Return the ports the server is not served on (a test overrides it to change them)."""
    return CHROME_UNSAFE_PORTS


@pytest.fixture
def server(
    data: Path, now: datetime, opener: Opener, memory_refresh_seconds: int, refused_ports: Container[int]
) -> Iterator[str]:
    """Serve the app on ``data`` in a thread until the test ends, and return its URL.

    The port is one the OS chose, other than those Chrome refuses to open (``refused_ports``).
    """
    app = create_app(data, lambda: now, opener, memory_refresh_seconds=memory_refresh_seconds)
    config = uvicorn.Config(timed(app), log_level="warning")
    server = uvicorn.Server(config)
    sock = bound_socket(refused_ports)
    thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
    thread.start()
    deadline = time.monotonic() + START_TIMEOUT_SECONDS
    while not server.started:
        if time.monotonic() > deadline or not thread.is_alive():
            raise RuntimeError("the Web UI's server did not start")
        time.sleep(0.05)
    yield f"http://127.0.0.1:{sock.getsockname()[1]}/"
    server.should_exit = True
    thread.join(START_TIMEOUT_SECONDS)
    sock.close()
