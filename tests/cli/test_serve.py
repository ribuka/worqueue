"""Tests of ``wq serve``, with the server it would start and the browser replaced."""

import http.server
import json
import socket
import threading
import time
from collections.abc import Callable, Iterator
from datetime import datetime
from pathlib import Path

import pytest
import uvicorn
from fastapi import FastAPI
from fastapi.testclient import TestClient

from worqueue.cli import serve
from worqueue.web.app import create_app

START_TIMEOUT_SECONDS = 10


@pytest.fixture
def recorded(monkeypatch: pytest.MonkeyPatch) -> dict[str, list]:
    """Replace ``uvicorn.run`` and ``webbrowser.open`` with recorders, and return what they received."""
    calls: dict[str, list] = {"run": [], "open": []}
    monkeypatch.setattr(serve.uvicorn, "run", lambda app, **options: calls["run"].append((app, options)))
    monkeypatch.setattr(serve.webbrowser, "open", lambda url: calls["open"].append(url))
    return calls


@pytest.fixture
def started(recorded: dict[str, list], monkeypatch: pytest.MonkeyPatch) -> dict[str, list]:
    """Like ``recorded``, with no Worqueue on any port, so a real server on 8765 changes nothing."""
    monkeypatch.setattr(serve, "find_running", lambda port: None)
    return recorded


@pytest.fixture
def config(tmp_path: Path) -> Path:
    """Return the config/ of ``WORQUEUE_CONFIG`` (the autouse ``data`` fixture sets it), created."""
    config = tmp_path / "config"
    config.mkdir()
    return config


def serve_worqueue(data: Path, now: datetime) -> Iterator[int]:
    """Serve the app on ``data`` in a thread on a free port until the generator closes, and yield the port."""
    server = uvicorn.Server(
        uvicorn.Config(
            create_app(data, lambda: now, memory_refresh_seconds=30), host="127.0.0.1", port=0, log_level="warning"
        )
    )
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.monotonic() + START_TIMEOUT_SECONDS
    while not server.started:
        if time.monotonic() > deadline or not thread.is_alive():
            raise RuntimeError("the Web UI's server did not start")
        time.sleep(0.05)
    yield server.servers[0].sockets[0].getsockname()[1]
    server.should_exit = True
    thread.join(START_TIMEOUT_SECONDS)


@pytest.fixture
def running(data: Path, now: datetime) -> Iterator[int]:
    """Serve a Worqueue on the test's data/ and return its port."""
    yield from serve_worqueue(data, now)


@pytest.fixture
def other(tmp_path: Path, now: datetime) -> Iterator[tuple[int, Path]]:
    """Serve a Worqueue on a data/ other than the test's, and return its port and that data/."""
    other = tmp_path / "other"
    for port in serve_worqueue(other, now):
        yield port, other


@pytest.fixture
def free_port() -> int:
    """Return a port of 127.0.0.1 that nothing listens on."""
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class NotFound(http.server.BaseHTTPRequestHandler):
    """Answer every GET with 404, like a program other than Worqueue."""

    def do_GET(self) -> None:
        """Answer 404."""
        self.send_error(404)

    def log_message(self, format: str, *args: object) -> None:
        """Print nothing."""


def serve_http(handler: type[http.server.BaseHTTPRequestHandler]) -> Iterator[int]:
    """Serve ``handler`` in a thread on a free port until the generator closes, and yield the port."""
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield server.server_address[1]
    server.shutdown()
    server.server_close()


@pytest.fixture
def not_worqueue() -> Iterator[int]:
    """Serve a program that answers 404 on a free port, and return the port."""
    yield from serve_http(NotFound)


@pytest.fixture
def redirecting(data: Path) -> Iterator[int]:
    """Serve a program whose ``/api/server`` redirects to the JSON of a Worqueue of the test's data/."""
    body = json.dumps({"app": "worqueue", "data": str(data.resolve())}).encode("utf-8")

    class Redirect(http.server.BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            if self.path == "/api/server":
                self.send_response(302)
                self.send_header("Location", "/elsewhere")
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, format: str, *args: object) -> None:
            pass

    yield from serve_http(Redirect)


def test_serve_listens_on_localhost_and_opens_the_browser(
    wq: Callable, started: dict[str, list]
) -> None:
    """``wq serve`` serves on 127.0.0.1:8765, opens the URL, and prints it."""
    result = wq("serve")

    assert result.code == 0
    assert result.out == "Worqueue: http://127.0.0.1:8765/ （Ctrl+C で止める）\n"
    [(app, options)] = started["run"]
    assert isinstance(app, FastAPI)
    assert options == {"host": "127.0.0.1", "port": 8765}
    assert started["open"] == ["http://127.0.0.1:8765/"]


def test_serve_takes_a_port_and_can_leave_the_browser_closed(
    wq: Callable, started: dict[str, list]
) -> None:
    """``--port`` changes the port and the URL; ``--no-browser`` opens nothing."""
    result = wq("serve", "--port", "9000", "--no-browser", "--json")

    assert result.code == 0
    assert json.loads(result.out) == {"url": "http://127.0.0.1:9000/", "started": True}
    assert started["run"][0][1] == {"host": "127.0.0.1", "port": 9000}
    assert started["open"] == []


def test_serve_rejects_a_port_that_is_not_a_number(wq: Callable, started: dict[str, list]) -> None:
    """A port that is not an integer is an argument error."""
    assert wq("serve", "--port", "abc").code == 2
    assert started["run"] == []


def test_serve_writes_to_data_with_the_clock_of_the_cli(
    wq: Callable, started: dict[str, list], data: Path
) -> None:
    """The app served writes to the data/ of ``WORQUEUE_DATA`` with the CLI's clock."""
    wq("serve", "--no-browser")
    [(app, _)] = started["run"]

    with TestClient(app, base_url="http://127.0.0.1") as client:
        created = client.post("/api/tasks", json={"title": "タスク", "kind": "manage"}).json()["task"]

    assert (data / "tasks" / "1.md").is_file()
    assert datetime.fromisoformat(created["created"]) == datetime(2026, 11, 24, 9, 10, 0).astimezone()


def test_serve_opens_a_worqueue_of_the_same_data_already_running(
    wq: Callable, recorded: dict[str, list], running: int
) -> None:
    """With a Worqueue of the same data/ on the port, ``wq serve`` only opens it and exits with 0."""
    result = wq("serve", "--port", str(running))

    assert result.code == 0
    assert result.out == f"Worqueue: http://127.0.0.1:{running}/ はもう動いています\n"
    assert recorded["open"] == [f"http://127.0.0.1:{running}/"]
    assert recorded["run"] == []


def test_serve_already_running_can_leave_the_browser_closed_and_print_json(
    wq: Callable, recorded: dict[str, list], running: int
) -> None:
    """Already running, ``--no-browser`` opens nothing and ``--json`` says it was not started."""
    result = wq("serve", "--port", str(running), "--no-browser", "--json")

    assert result.code == 0
    assert json.loads(result.out) == {"url": f"http://127.0.0.1:{running}/", "started": False}
    assert recorded["open"] == []
    assert recorded["run"] == []


@pytest.mark.parametrize("port_fixture", ["free_port", "not_worqueue", "redirecting"])
def test_serve_listens_when_no_worqueue_answers_on_the_port(
    wq: Callable, recorded: dict[str, list], request: pytest.FixtureRequest, port_fixture: str
) -> None:
    """Nothing on the port, a program answering 404, or one redirecting to a Worqueue's JSON: ``wq serve`` serves there itself."""
    port = request.getfixturevalue(port_fixture)

    result = wq("serve", "--port", str(port), "--json", "--no-browser")

    assert result.code == 0
    assert json.loads(result.out) == {"url": f"http://127.0.0.1:{port}/", "started": True}
    [(_, options)] = recorded["run"]
    assert options == {"host": "127.0.0.1", "port": port}


@pytest.mark.parametrize("as_json", [False, True])
def test_serve_refuses_a_worqueue_of_another_data_on_the_port(
    wq: Callable, recorded: dict[str, list], other: tuple[int, Path], as_json: bool
) -> None:
    """A Worqueue of another data/ on the port is an error naming that data/; nothing opens or serves."""
    port, other_data = other

    result = wq("serve", "--port", str(port), *(["--json"] if as_json else []))

    message = f"ポート {port} では別の data/ の Worqueue が動いています: {other_data.resolve()}"
    assert result.code == 1
    assert result.out == ""
    assert (json.loads(result.err) if as_json else result.err) == ({"error": message} if as_json else message + "\n")
    assert recorded["open"] == []
    assert recorded["run"] == []


@pytest.mark.parametrize(
    ("files", "argv", "port"),
    [
        ({"settings.toml": 9100}, [], 9100),
        ({"settings.toml": 9100, "settings.local.toml": 9150}, [], 9150),
        ({"settings.local.toml": 9150}, [], 9150),
        ({"settings.toml": 9100, "settings.local.toml": 9150}, ["--port", "9200"], 9200),
    ],
)
def test_serve_takes_its_default_port_from_the_settings(
    wq: Callable, started: dict[str, list], config: Path, files: dict[str, int], argv: list[str], port: int
) -> None:
    """``settings.local.toml`` overrides ``settings.toml``, and ``--port`` overrides both."""
    for name, value in files.items():
        (config / name).write_text(f"[serve]\nport = {value}\n", encoding="utf-8")

    result = wq("serve", "--no-browser", *argv)

    assert result.code == 0
    assert started["run"][0][1] == {"host": "127.0.0.1", "port": port}


def test_serve_gives_the_app_the_memory_refresh_of_the_settings(
    wq: Callable, started: dict[str, list], config: Path
) -> None:
    """The app served answers the interval of ``settings.toml`` in ``GET /api/status``."""
    (config / "settings.toml").write_text("[serve]\nmemory_refresh_seconds = 5\n", encoding="utf-8")

    result = wq("serve", "--no-browser")

    assert result.code == 0
    with TestClient(started["run"][0][0], base_url="http://127.0.0.1") as client:
        assert client.get("/api/status").json()["memory_refresh_seconds"] == 5


@pytest.mark.parametrize("name", ["settings.toml", "settings.local.toml"])
@pytest.mark.parametrize(
    ("content", "key"),
    [
        ("[foo]\n", "foo"),
        ('[serve]\nhost = "x"\n', "serve.host"),
        ("[serve]\nport = true\n", "serve.port"),
        ("[serve]\nport = 0\n", "serve.port"),
        ("[serve]\nport = 65536\n", "serve.port"),
        ('[serve]\nport = "8765"\n', "serve.port"),
        ("[serve\n", None),
        ("[serve]\nport = 9000 # ポート\n".encode("cp932"), None),
    ],
)
def test_serve_stops_on_an_invalid_settings_file(
    wq: Callable, started: dict[str, list], config: Path, name: str, content: str | bytes, key: str | None
) -> None:
    """An invalid settings file is an error naming the file and the key; nothing opens or serves."""
    path = config / name
    if isinstance(content, bytes):
        path.write_bytes(content)
    else:
        path.write_text(content, encoding="utf-8")

    result = wq("serve")

    assert result.code == 1
    assert name in result.err
    if name == "settings.toml":
        assert "settings.local.toml" not in result.err
    if key is not None:
        assert key in result.err
    assert started["run"] == []
    assert started["open"] == []
