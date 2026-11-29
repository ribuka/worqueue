"""Tests of the links of a task through the Web UI's API: adding, editing, and opening them."""

from collections.abc import Callable
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from worqueue.store.task import Link, read_task

Git = Callable[..., str]


def add(client: TestClient, links: list[dict]) -> int:
    """Create a task with ``links`` through the API and return its ID."""
    response = client.post("/api/tasks", json={"title": "a", "kind": "implement", "links": links})
    assert response.status_code == 201, response.text
    return response.json()["task"]["id"]


def version_of(client: TestClient, task_id: int) -> str:
    """Return the version of a task's file as ``GET /api/tasks/{id}`` gives it."""
    return client.get(f"/api/tasks/{task_id}").json()["version"]


def open_link(client: TestClient, index: int, action: str, version: str | None = None) -> tuple[int, dict]:
    """Ask to open link ``index`` of task 1 with the current version (or ``version``); return the status and JSON."""
    body = {"version": version_of(client, 1) if version is None else version, "action": action}
    response = client.post(f"/api/tasks/1/links/{index}/open", json=body)
    return response.status_code, response.json()


def test_adding_a_task_with_links_keeps_the_first_of_a_location(client: TestClient, data: Path) -> None:
    """``links`` are stripped and kept in order, a repeated location once; every task JSON has them."""
    add(client, [{"url": " https://a ", "title": " 設計書 "}, {"url": "C:\\x"}, {"url": "https://a", "title": "b"}])

    expected = [{"url": "https://a", "title": "設計書"}, {"url": "C:\\x", "title": None}]
    assert client.get("/api/tasks/1").json()["task"]["links"] == expected
    assert client.get("/api/queue").json()["tasks"][0]["links"] == expected
    assert read_task(data, 1).links == (Link("https://a", "設計書"), Link("C:\\x"))


@pytest.mark.parametrize(
    ("links", "message"),
    [([{"url": "relative"}], "リンクは http(s):// の URL か絶対パスにしてください: relative"),
     ([{"url": "https://a", "title": ""}], "リンクの表示名が空です")],
    ids=["relative", "empty-title"],
)  # fmt: skip
def test_adding_a_task_with_an_invalid_link_is_400(client: TestClient, data: Path, links: list, message: str) -> None:
    """A link the data layer refuses is answered with 400 and its message, and nothing is created."""
    response = client.post("/api/tasks", json={"title": "a", "kind": "manage", "links": links})

    assert (response.status_code, response.json()) == (400, {"error": message})
    assert not data.exists()


@pytest.mark.parametrize(
    ("given", "expected", "changed"),
    [
        ([{"url": "https://new"}, {"url": "C:\\y", "title": "新しい名前"}, {"url": "https://a", "title": "設計書"}],
         [Link("https://a", "設計書"), Link("C:\\y", "新しい名前"), Link("https://new")], ["links"]),
        ([{"url": "https://a", "title": "設計書"}, {"url": "C:\\x"}, {"url": "C:\\y", "title": "y"}],
         [Link("https://a", "設計書"), Link("C:\\x"), Link("C:\\y", "y")], []),
        ([], [], ["links"]),
    ],
    ids=["keep-order-retitle-then-add", "same", "clear"],
)  # fmt: skip
def test_editing_the_links_takes_the_whole_list(
    client: TestClient, data: Path, git: Git, given: list[dict], expected: list[Link], changed: list[str]
) -> None:
    """``links`` is the new list: kept locations stay in their order with the names sent, new ones follow."""
    add(client, [{"url": "https://a", "title": "設計書"}, {"url": "C:\\x"}, {"url": "C:\\y", "title": "y"}])

    response = client.patch("/api/tasks/1", json={"version": version_of(client, 1), "links": given})

    assert response.status_code == 200, response.text
    assert response.json()["changed"] == changed
    assert list(read_task(data, 1).links) == expected
    if changed:
        assert git(data, "log", "-1", "--format=%s") == "edit 1: リンクを変更\n"


@pytest.mark.parametrize(
    "body",
    [{"links": None}, {"links": [{"title": "a"}]}, {"links": [{"url": "https://a", "name": "a"}]}],
    ids=["null", "no-url", "unknown-key"],
)
def test_editing_with_malformed_links_is_422(client: TestClient, data: Path, body: dict) -> None:
    """Null links, a link without a location, or with an unknown key is 422, and nothing is written."""
    add(client, [])
    before = (data / "tasks" / "1.md").read_bytes()

    response = client.patch("/api/tasks/1", json={"version": version_of(client, 1), **body})

    assert response.status_code == 422
    assert (data / "tasks" / "1.md").read_bytes() == before


@pytest.fixture
def files(tmp_path: Path) -> Path:
    """Return a folder (under ``tmp_path``, so on a drive) with a document and a program in it."""
    folder = tmp_path / "資料"
    folder.mkdir()
    (folder / "見積.xlsx").write_bytes(b"")
    (folder / "setup.EXE").write_bytes(b"")
    return folder


def test_open_opens_a_file_and_a_folder_and_folder_reveals_it(
    client: TestClient, files: Path, opened: list[tuple[str, str]]
) -> None:
    """``open`` opens a file or a folder itself; ``folder`` shows it selected in its folder."""
    add(client, [{"url": str(files / "見積.xlsx")}, {"url": str(files), "title": "資料"}])
    document, folder = str((files / "見積.xlsx").resolve()), str(files.resolve())

    assert open_link(client, 0, "open") == (200, {"opened": str(files / "見積.xlsx")})
    assert open_link(client, 1, "open") == (200, {"opened": str(files)})
    assert open_link(client, 0, "folder") == (200, {"opened": str(files / "見積.xlsx")})
    assert opened == [("open", document), ("open", folder), ("reveal", document)]


def test_open_refuses_a_program_but_folder_shows_it(
    client: TestClient, files: Path, opened: list[tuple[str, str]]
) -> None:
    """A file with a blocked suffix (in any case) is not opened, but its folder can be."""
    program = str(files / "setup.EXE")
    add(client, [{"url": program}])

    assert open_link(client, 0, "open") == (400, {"error": f"実行ファイルは開けません: {program}"})
    assert opened == []
    assert open_link(client, 0, "folder") == (200, {"opened": program})
    assert opened == [("reveal", str((files / "setup.EXE").resolve()))]


def test_open_refuses_a_program_named_with_a_trailing_dot(
    client: TestClient, files: Path, opened: list[tuple[str, str]]
) -> None:
    """A location Windows reads as a program (``setup.exe.``) is checked as the file it names."""
    add(client, [{"url": f"{files / 'setup.EXE'}."}])

    assert open_link(client, 0, "open")[0] == 400
    assert opened == []


@pytest.mark.parametrize(
    ("link", "index", "message"),
    [({"url": "https://a"}, 0, "ウェブのリンクはブラウザで開いてください"),
     ({"url": "C:\\worqueue-test-missing\\x.txt"}, 0, "ファイルがありません: C:\\worqueue-test-missing\\x.txt"),
     ({"url": "https://a"}, 1, "リンク 1 がありません")],
    ids=["web", "missing", "out-of-range"],
)  # fmt: skip
def test_open_refuses_a_link_it_cannot_open(
    client: TestClient, opened: list[tuple[str, str]], link: dict, index: int, message: str
) -> None:
    """A web link, a location that does not exist, and an index without a link are 400, and nothing is opened."""
    add(client, [link])

    for action in ("open", "folder"):
        assert open_link(client, index, action) == (400, {"error": message})
    assert opened == []


def test_open_with_an_old_version_is_409(client: TestClient, files: Path, opened: list[tuple[str, str]]) -> None:
    """A version other than the file's is 409, so an index read before a change opens nothing."""
    add(client, [{"url": str(files)}])
    old = version_of(client, 1)
    client.patch("/api/tasks/1", json={"version": old, "title": "b"})

    status, body = open_link(client, 0, "open", version=old)

    assert (status, body) == (409, {"error": "tasks/1.md は画面を読み込んだ後に変わりました。読み込み直してください"})
    assert opened == []


@pytest.mark.parametrize("body", [{"version": "x", "action": "run"}, {"action": "open"}], ids=["action", "no-version"])
def test_open_with_a_malformed_body_is_422(client: TestClient, files: Path, body: dict) -> None:
    """An unknown action or no version is 422."""
    add(client, [{"url": str(files)}])

    assert client.post("/api/tasks/1/links/0/open", json=body).status_code == 422
