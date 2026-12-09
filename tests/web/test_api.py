"""Tests of the Web UI's API: the JSON it returns and the writes it makes."""

import base64
import importlib.metadata
from collections.abc import Callable
from dataclasses import replace
from datetime import datetime, timedelta
from pathlib import Path
from urllib.parse import quote

import pytest
from fastapi.testclient import TestClient

from worqueue.store.images import MAX_IMAGE_BYTES
from worqueue.store.ops import (
    NewTask,
    TaskEdit,
    add_task,
    close_task,
    edit_task,
    suggest_queue,
)
from worqueue.store.queue import read_queue, write_queue
from worqueue.store.task import Task, initial_markdown, read_task, write_task
from worqueue.store.versions import file_version

Git = Callable[..., str]


def add(client: TestClient, title: str, **fields: object) -> int:
    """Create a task through the API and return its ID."""
    response = client.post("/api/tasks", json={"title": title, "kind": "implement", **fields})
    assert response.status_code == 201, response.text
    return response.json()["task"]["id"]


def version_of(client: TestClient, task_id: int) -> str:
    """Return the version of a task's file as ``GET /api/tasks/{id}`` gives it."""
    return client.get(f"/api/tasks/{task_id}").json()["version"]


def commit_count(git: Git, repo: Path) -> int:
    """Return the number of commits on HEAD."""
    return int(git(repo, "rev-list", "--count", "HEAD"))


def test_the_page_and_its_files_are_served(client: TestClient) -> None:
    """``/`` is the page and ``/static`` has its modules."""
    page = client.get("/")
    assert page.status_code == 200
    assert "Worqueue" in page.text
    assert client.get("/static/js/app.js").status_code == 200


@pytest.mark.parametrize("path", ["/", "/static/js/app.js", "/static/app.css", "/static/favicon.svg"])
def test_the_page_and_its_files_are_checked_before_each_use(client: TestClient, path: str) -> None:
    """The browser is told to ask before using its copy, so another version's server shows its own page."""
    response = client.get(path)
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-cache"


def test_an_unchanged_file_is_answered_304_with_the_same_cache_control(client: TestClient) -> None:
    """A copy the browser asks about with its ETag is still answered 304, and is told the same."""
    etag = client.get("/static/js/app.js").headers["etag"]
    response = client.get("/static/js/app.js", headers={"If-None-Match": etag})
    assert response.status_code == 304
    assert response.headers["cache-control"] == "no-cache"


def test_the_api_has_no_cache_control(client: TestClient) -> None:
    """The API's JSON is not changed: it has no ``Last-Modified``, so the browser asks each time."""
    assert "cache-control" not in client.get("/api/status").headers


def test_the_page_links_its_icon_and_the_icon_is_served(client: TestClient) -> None:
    """The page's icon is ``/static/favicon.svg``, served as SVG."""
    assert '<link rel="icon" href="/static/favicon.svg" type="image/svg+xml">' in client.get("/").text
    icon = client.get("/static/favicon.svg")
    assert icon.status_code == 200
    assert icon.headers["content-type"].startswith("image/svg+xml")


def test_the_server_tells_it_is_a_worqueue_and_its_data_without_creating_it(client: TestClient, data: Path) -> None:
    """``GET /api/server`` answers the app's name and the resolved data/, and creates nothing."""
    response = client.get("/api/server")

    assert response.status_code == 200
    assert response.json() == {"app": "worqueue", "data": str(data.resolve())}
    assert not data.exists()


def test_the_status_tells_the_version_and_the_memory_without_reading_data(client: TestClient, data: Path) -> None:
    """``GET /api/status`` answers the package's version, the resident memory in bytes, and the interval."""
    response = client.get("/api/status")

    assert response.status_code == 200
    status = response.json()
    assert status["version"] == importlib.metadata.version("worqueue")
    assert isinstance(status["memory_bytes"], int)
    assert status["memory_bytes"] > 0
    assert status["memory_refresh_seconds"] == 30
    assert not data.exists()


@pytest.mark.parametrize("memory_refresh_seconds", [0])
def test_the_status_without_a_refresh_reads_no_memory(client: TestClient) -> None:
    """With an interval of 0, the sidebar shows no memory: ``memory_bytes`` is null."""
    response = client.get("/api/status")

    assert response.status_code == 200
    assert response.json() == {
        "version": importlib.metadata.version("worqueue"),
        "memory_bytes": None,
        "memory_refresh_seconds": 0,
    }


def test_the_queue_of_a_new_data_is_empty(client: TestClient, data: Path) -> None:
    """Without data/, the queue is empty with the version of a missing ``queue.md``, and nothing is created."""
    assert client.get("/api/queue").json() == {"tasks": [], "version": "none", "task_versions": {}}
    assert not data.exists()


def test_the_queue_has_the_version_of_each_task_file(client: TestClient, data: Path) -> None:
    """``GET /api/queue`` answers the version of each task's file, keyed by the ID as a string."""
    add(client, "a")
    add(client, "b")

    versions = client.get("/api/queue").json()["task_versions"]

    assert versions == {"1": file_version(data / "tasks" / "1.md"), "2": file_version(data / "tasks" / "2.md")}


def test_the_closed_tasks_of_a_new_data_are_none(client: TestClient, data: Path) -> None:
    """Without data/, there are no closed tasks, and nothing is created."""
    assert client.get("/api/closed").json() == {
        "tasks": [],
        "total": 0,
        "counts": {"done": 0, "canceled": 0},
        "page": 1,
        "per_page": 100,
        "task_versions": {},
    }
    assert not data.exists()


def test_the_closed_tasks_are_the_largest_ids_first_with_the_total(client: TestClient, data: Path, now: datetime) -> None:
    """``GET /api/closed`` answers the done and canceled tasks, the largest ID first, with their total and versions."""
    for number in range(1, 5):
        add_task(data, NewTask(title=f"タスク {number}", kind="implement"), now)
    close_task(data, 2, "done", None, now)
    close_task(data, 3, "canceled", None, now)
    close_task(data, 4, "done", None, now)

    response = client.get("/api/closed").json()

    ids = [task["id"] for task in response["tasks"]]
    assert ids == [4, 3, 2]
    assert [task["status"] for task in response["tasks"]] == ["done", "canceled", "done"]
    assert all(task["position"] is None for task in response["tasks"])
    assert (response["total"], response["counts"]) == (3, {"done": 2, "canceled": 1})
    assert response["task_versions"] == {str(i): file_version(data / "tasks" / f"{i}.md") for i in ids}


@pytest.fixture
def many_closed(data: Path, now: datetime) -> None:
    """Write 101 closed tasks (100 done, 50 canceled) and an open one, 102."""
    for task_id in range(1, 102):
        write_done(data, now, task_id, f"Task {task_id}", (), status="canceled" if task_id == 50 else "done")
    write_done(data, now, 102, "Task 102", (), status="todo")


@pytest.mark.parametrize(
    ("query", "ids", "total"),
    [
        ("", list(range(101, 1, -1)), 101),
        ("page=1", list(range(101, 1, -1)), 101),
        ("page=2", [1], 101),
        ("page=3", [], 101),
        ("status=canceled", [50], 1),
        ("status=done", [i for i in range(101, 0, -1) if i != 50], 100),
        ("status=done&page=2", [], 100),
        ("status=canceled&page=2", [], 1),
    ],
    ids=["first", "page-1", "page-2", "after-the-last", "canceled", "done", "done-page-2", "canceled-page-2"],
)
def test_the_closed_tasks_come_in_pages_of_100(
    client: TestClient, data: Path, many_closed: None, query: str, ids: list[int], total: int
) -> None:
    """``GET /api/closed`` answers 100 tasks a page; ``counts`` leaves out the status condition."""
    response = client.get(f"/api/closed?{query}")

    assert response.status_code == 200, response.text
    body = response.json()
    assert [task["id"] for task in body["tasks"]] == ids
    assert (body["total"], body["counts"], body["per_page"]) == (total, {"done": 100, "canceled": 1}, 100)
    assert body["page"] == (int(query.rsplit("page=", 1)[1]) if "page=" in query else 1)
    assert body["task_versions"] == {str(i): file_version(data / "tasks" / f"{i}.md") for i in ids}


def test_adding_a_task_commits_it_and_shows_it_in_the_queue(client: TestClient, data: Path, git: Git) -> None:
    """``POST /api/tasks`` answers 201 with the task, as ``wq add --json``, and commits it."""
    add(client, "一つ目")
    response = client.post(
        "/api/tasks",
        json={"title": "二つ目", "kind": "manage", "assignee": "佐藤", "due": "2026-11-27", "depends_on": [1]},
    )

    assert response.status_code == 201
    task = response.json()["task"]
    assert task == {
        "id": 2,
        "position": 2,
        "title": "二つ目",
        "status": "todo",
        "kind": "manage",
        "assignee": "佐藤",
        "bucket": None,
        "due": "2026-11-27",
        "depends_on": [1],
        "labels": [],
        "links": [],
        "created": task["created"],
    }
    queue = client.get("/api/queue").json()
    assert [t["id"] for t in queue["tasks"]] == [1, 2]
    assert queue["version"] == file_version(data / "queue.md")
    assert commit_count(git, data) == 2


@pytest.mark.parametrize(
    "body",
    [
        {"title": "a"},
        {"title": "a", "kind": "manage", "due": "2026-11-31"},
        {"title": "a", "kind": "manage", "unknown": 1},
    ],
    ids=["no-kind", "bad-due", "unknown-key"],
)
def test_adding_a_malformed_task_is_422(client: TestClient, data: Path, body: dict) -> None:
    """A body of the wrong shape is answered with 422 and writes nothing."""
    assert client.post("/api/tasks", json=body).status_code == 422
    assert not data.exists()


def test_adding_an_invalid_task_is_400_with_the_message(client: TestClient) -> None:
    """A value the data layer refuses is answered with 400 and its message."""
    response = client.post("/api/tasks", json={"title": "  ", "kind": "manage"})

    assert response.status_code == 400
    assert response.json() == {"error": "タイトルが空です"}


def test_adding_a_task_with_labels_keeps_the_first_of_duplicates(client: TestClient) -> None:
    """``labels`` are stripped and kept in order, a duplicate once."""
    response = client.post("/api/tasks", json={"title": "a", "kind": "manage", "labels": [" バグ ", "調査", "バグ"]})

    assert response.status_code == 201
    assert response.json()["task"]["labels"] == ["バグ", "調査"]


def test_adding_a_task_with_an_invalid_label_is_400(client: TestClient, data: Path) -> None:
    """A label with a comma is answered with 400 and its message, and nothing is created."""
    response = client.post("/api/tasks", json={"title": "a", "kind": "manage", "labels": ["a,b"]})

    assert (response.status_code, response.json()) == (400, {"error": "ラベルに「,」は入れられません: a,b"})
    assert not data.exists()


def test_adding_a_task_with_a_label_of_only_a_dot_is_400(client: TestClient, data: Path) -> None:
    """A label that is exactly ``.`` is answered with 400 and its message, and nothing is created."""
    response = client.post("/api/tasks", json={"title": "a", "kind": "manage", "labels": ["."]})

    assert (response.status_code, response.json()) == (400, {"error": "ラベルを「.」や「..」だけにはできません: ."})
    assert not data.exists()


def test_a_task_has_its_markdown_body_and_version(client: TestClient, data: Path) -> None:
    """``GET /api/tasks/{id}`` gives the task as ``wq show --json``, its body, and its file's version."""
    add(client, "タスク", body="本文の行")

    response = client.get("/api/tasks/1").json()

    assert response["task"]["id"] == 1
    assert response["task"]["position"] == 1
    assert response["task"]["markdown"] == "本文の行\n\n## 履歴\n\n- 2026-11-24 09:10 作成"
    assert response["body"] == "本文の行"
    assert response["version"] == file_version(data / "tasks" / "1.md")


def test_a_task_has_the_html_of_its_body_and_history(client: TestClient) -> None:
    """``GET /api/tasks/{id}`` gives the HTML of the body and of the history."""
    add(client, "タスク", body="**太字**")

    response = client.get("/api/tasks/1").json()

    assert response["body_html"] == "<p><strong>太字</strong></p>\n"
    assert response["history_html"] == "<ul>\n<li>2026-11-24 09:10 作成</li>\n</ul>\n"


def test_the_formats_tags_are_shown_in_the_body_and_the_history(client: TestClient, data: Path) -> None:
    """A format's tag (``<u>``) is shown as its HTML in ``body_html`` and in ``history_html``."""
    add(client, "タスク", body="本文の<u>a</u>")
    task = read_task(data, 1)
    write_task(data, replace(task, markdown=f"{task.markdown}\n- 履歴の<u>a</u>"))

    response = client.get("/api/tasks/1").json()

    assert "<p>本文の<u>a</u></p>" in response["body_html"]
    assert "履歴の<u>a</u>" in response["history_html"]


def test_only_the_checkboxes_of_the_body_can_be_checked(client: TestClient, data: Path) -> None:
    """The body's checkboxes have the line of their item in ``body``; those of the history are disabled."""
    add(client, "タスク", body="手順\n\n- [ ] a")
    task = read_task(data, 1)
    write_task(data, replace(task, markdown=f"{task.markdown}\n- [ ] 履歴の項目"))

    response = client.get("/api/tasks/1").json()

    assert response["body"].split("\n")[2] == "- [ ] a"
    assert 'data-line="2"' in response["body_html"]
    assert "disabled" not in response["body_html"]
    assert "task-list-item-checkbox" in response["history_html"]
    assert "disabled" in response["history_html"]
    assert "data-line" not in response["history_html"]


def test_the_tables_of_a_text_are_found(client: TestClient, data: Path) -> None:
    """``POST /api/markdown/tables`` gives the lines of each table of the text, and reads nothing of data/."""
    text = "メモ\n| a | b |\n| --- | --- |\n| 1 | 2 |\n\n- 項目\n\n  | c |\n  | - |\n"

    response = client.post("/api/markdown/tables", json={"text": text})

    assert response.status_code == 200
    assert response.json() == {
        "tables": [{"start": 1, "end": 4, "nested": False}, {"start": 7, "end": 9, "nested": True}]
    }
    assert not data.exists()


def test_a_text_without_tables_has_none(client: TestClient) -> None:
    """A text without tables gives an empty list."""
    assert client.post("/api/markdown/tables", json={"text": "本文"}).json() == {"tables": []}


@pytest.mark.parametrize("body", [{}, {"text": "a", "unknown": 1}], ids=["no-text", "unknown-key"])
def test_a_malformed_request_for_tables_is_422(client: TestClient, body: dict) -> None:
    """A body without ``text``, or with an unknown key, is refused."""
    assert client.post("/api/markdown/tables", json=body).status_code == 422


def test_a_task_has_its_dependencies_with_their_titles_and_statuses(client: TestClient, data: Path) -> None:
    """``dependencies`` follows ``depends_on``, with null title and status for one without a file."""
    for title in ("a", "b", "c"):
        add(client, title)
    add(client, "d", depends_on=[3, 2])
    client.post("/api/tasks/3/close", json={"version": version_of(client, 3), "status": "done"})
    write_task(data, replace(read_task(data, 4), depends_on=(3, 99, 2)))

    response = client.get("/api/tasks/4").json()

    assert response["dependencies"] == [
        {"id": 3, "title": "c", "status": "done"},
        {"id": 99, "title": None, "status": None},
        {"id": 2, "title": "b", "status": "todo"},
    ]


def test_a_task_with_a_malformed_dependency_is_400_naming_the_file(client: TestClient, data: Path) -> None:
    """A malformed dependency file is answered with 400 naming it."""
    add(client, "a")
    add(client, "b", depends_on=[1])
    client.post("/api/tasks/1/close", json={"version": version_of(client, 1), "status": "done"})
    (data / "tasks" / "1.md").write_text("broken", encoding="utf-8")  # out of the queue: only a dependency

    response = client.get("/api/tasks/2")

    assert response.status_code == 400
    assert "tasks/1.md" in response.json()["error"]


def test_a_missing_task_is_400(client: TestClient) -> None:
    """A task that does not exist is answered with 400 and the message of the data layer."""
    response = client.get("/api/tasks/9")

    assert response.status_code == 400
    assert response.json() == {"error": "タスク 9 がありません"}


def test_editing_changes_only_the_fields_given(client: TestClient, data: Path, git: Git) -> None:
    """``PATCH`` changes the fields given, keeps the others, and answers as ``wq edit --json``."""
    add(client, "タスク", assignee="佐藤", due="2026-11-27", body="本文")

    response = client.patch(
        "/api/tasks/1", json={"version": version_of(client, 1), "status": "doing", "due": None, "reason": "着手"}
    )

    assert response.status_code == 200
    assert response.json()["changed"] == ["status", "due"]
    assert response.json()["task"]["status"] == "doing"
    task = read_task(data, 1)
    assert (task.assignee, task.due, task.title) == ("佐藤", None, "タスク")
    assert task.markdown.endswith("- 2026-11-24 09:10 状態 todo → doing、期限 2026-11-27 → なし: 着手\n")
    assert commit_count(git, data) == 2


def test_editing_to_the_same_values_writes_nothing(client: TestClient, data: Path, git: Git) -> None:
    """Sending the current values changes nothing and commits nothing."""
    add(client, "タスク", body="本文")

    response = client.patch(
        "/api/tasks/1", json={"version": version_of(client, 1), "title": "タスク", "body": "本文", "depends_on": []}
    )

    assert response.json()["changed"] == []
    assert commit_count(git, data) == 1


@pytest.mark.parametrize(
    ("given", "expected"),
    [([3, 4], (3, 4)), ([4, 2], (2, 4)), ([], ())],
    ids=["replace", "keep-order-then-add", "clear"],
)
def test_editing_the_dependencies_takes_the_whole_list(
    client: TestClient, data: Path, given: list[int], expected: tuple[int, ...]
) -> None:
    """``depends_on`` is the new list: kept IDs stay in their order, new ones follow."""
    for title in ("a", "b", "c", "d"):
        add(client, title)
    add(client, "e", depends_on=[2, 3])

    response = client.patch("/api/tasks/5", json={"version": version_of(client, 5), "depends_on": given})

    assert response.status_code == 200, response.text
    assert read_task(data, 5).depends_on == expected


@pytest.mark.parametrize(
    ("given", "expected", "changed"),
    [
        (["急ぎ", " 新規 ", "バグ"], ["バグ", "急ぎ", "新規"], ["labels"]),
        (["バグ", "調査", "急ぎ"], ["バグ", "調査", "急ぎ"], []),
        ([], [], ["labels"]),
    ],
    ids=["keep-order-then-add", "same", "clear"],
)
def test_editing_the_labels_takes_the_whole_list(
    client: TestClient, data: Path, given: list[str], expected: list[str], changed: list[str]
) -> None:
    """``labels`` is the new list: kept names stay in their order, new ones follow."""
    add(client, "a", labels=["バグ", "調査", "急ぎ"])

    response = client.patch("/api/tasks/1", json={"version": version_of(client, 1), "labels": given})

    assert response.status_code == 200, response.text
    assert (response.json()["task"]["labels"], response.json()["changed"]) == (expected, changed)
    assert list(read_task(data, 1).labels) == expected


def test_editing_with_an_invalid_label_is_400(client: TestClient, data: Path) -> None:
    """A label the data layer refuses is answered with 400 and its message, and writes nothing."""
    add(client, "a")
    before = (data / "tasks" / "1.md").read_bytes()

    response = client.patch("/api/tasks/1", json={"version": version_of(client, 1), "labels": ["a,b"]})

    assert (response.status_code, response.json()) == (400, {"error": "ラベルに「,」は入れられません: a,b"})
    assert (data / "tasks" / "1.md").read_bytes() == before


def test_editing_keeps_a_dependency_whose_file_is_gone(client: TestClient, data: Path) -> None:
    """A kept dependency is not checked again, so a task deleted by hand can stay or be removed."""
    add(client, "a")
    add(client, "b")
    add(client, "c", depends_on=[1, 2])
    (data / "tasks" / "1.md").unlink()
    write_queue(data, [2, 3])

    response = client.patch("/api/tasks/3", json={"version": version_of(client, 3), "depends_on": [2]})

    assert response.status_code == 200, response.text
    assert read_task(data, 3).depends_on == (2,)


@pytest.mark.parametrize(
    "body",
    [
        {"title": None},
        {"depends_on": None},
        {"labels": None},
        {"labels": "バグ"},
        {"reason": None},
        {"due": "soon"},
        {"unknown": 1},
        {},
    ],
    ids=["null-title", "null-depends-on", "null-labels", "labels-not-a-list", "null-reason", "bad-due", "unknown-key",
         "no-version"],
)
def test_editing_with_a_malformed_body_is_422(client: TestClient, data: Path, body: dict) -> None:
    """A null where it is not allowed, a bad date, an unknown key, or no version is 422."""
    add(client, "タスク")
    before = (data / "tasks" / "1.md").read_bytes()
    version = {} if body == {} else {"version": version_of(client, 1)}

    assert client.patch("/api/tasks/1", json={**version, **body}).status_code == 422
    assert (data / "tasks" / "1.md").read_bytes() == before


@pytest.mark.parametrize("status", ["done", "canceled"])
def test_editing_to_a_closed_status_is_400(client: TestClient, status: str) -> None:
    """A closed status is not one to edit to (closing has its own route)."""
    add(client, "タスク")

    response = client.patch("/api/tasks/1", json={"version": version_of(client, 1), "status": status})

    assert response.status_code == 400
    assert "状態は todo, doing, waiting のどれか" in response.json()["error"]


def test_editing_a_file_changed_after_reading_is_409(client: TestClient, data: Path, now: datetime, git: Git) -> None:
    """A version read before another writer changed the file is answered with 409 and writes nothing."""
    add(client, "タスク")
    version = version_of(client, 1)
    edit_task(data, 1, TaskEdit(title="CLI で変えた"), None, now)
    after = (data / "tasks" / "1.md").read_bytes()

    response = client.patch("/api/tasks/1", json={"version": version, "title": "画面で変えた"})

    assert response.status_code == 409
    assert response.json() == {"error": "tasks/1.md は画面を読み込んだ後に変わりました。読み込み直してください"}
    assert (data / "tasks" / "1.md").read_bytes() == after
    assert commit_count(git, data) == 2


@pytest.mark.parametrize(
    "change",
    [lambda path: path.unlink(), lambda path: path.write_text("壊れたファイル", encoding="utf-8")],
    ids=["deleted", "broken"],
)
def test_editing_a_file_deleted_or_broken_after_reading_is_409(
    client: TestClient, data: Path, change: Callable[[Path], None]
) -> None:
    """The version is checked before the file is read, so a deleted or broken file is 409, not 400."""
    add(client, "a")
    add(client, "b")
    version = version_of(client, 2)
    change(data / "tasks" / "2.md")

    response = client.patch("/api/tasks/2", json={"version": version, "depends_on": [1]})

    assert response.status_code == 409
    assert response.json()["error"].startswith("tasks/2.md は画面を読み込んだ後に変わりました")


@pytest.mark.parametrize(
    ("path", "body"), [("log", {"content": "内容"}), ("close", {}), ("close", {"status": "canceled"})]
)
def test_log_and_close_refuse_a_stale_version(
    client: TestClient, data: Path, now: datetime, path: str, body: dict
) -> None:
    """``log`` and ``close`` check the task file's version too."""
    add(client, "タスク")
    version = version_of(client, 1)
    edit_task(data, 1, TaskEdit(title="CLI で変えた"), None, now)

    assert client.post(f"/api/tasks/1/{path}", json={"version": version, **body}).status_code == 409


def test_logging_adds_a_history_entry(client: TestClient, data: Path) -> None:
    """``log`` adds the entry and answers the task with its position."""
    add(client, "タスク")

    response = client.post("/api/tasks/1/log", json={"version": version_of(client, 1), "content": "佐藤さんに確認"})

    assert response.status_code == 200
    assert response.json()["task"]["position"] == 1
    assert read_task(data, 1).markdown.endswith("- 2026-11-24 09:10 佐藤さんに確認\n")


@pytest.mark.parametrize(
    ("status", "entry"), [(None, "完了: 理由を書いた"), ("done", "完了: 理由を書いた"), ("canceled", "中止: 理由を書いた")]
)
def test_close_takes_the_task_out_of_the_queue(client: TestClient, data: Path, status: str | None, entry: str) -> None:
    """``close`` closes the task as ``status`` (``done`` when left out) and answers it without a position."""
    add(client, "a")
    add(client, "b")
    body = {"version": version_of(client, 1), "reason": "理由を書いた"}

    response = client.post("/api/tasks/1/close", json=body if status is None else {**body, "status": status})

    assert response.status_code == 200
    assert response.json()["task"]["status"] == (status or "done")
    assert response.json()["task"]["position"] is None
    assert read_queue(data) == [2]
    assert read_task(data, 1).status == (status or "done")
    assert read_task(data, 1).markdown.endswith(f"- 2026-11-24 09:10 {entry}\n")


def test_close_with_a_status_that_is_not_closed_is_400(client: TestClient, data: Path) -> None:
    """``close`` refuses a status other than ``done`` and ``canceled`` and writes nothing."""
    add(client, "a")
    before = (data / "tasks" / "1.md").read_bytes()

    response = client.post("/api/tasks/1/close", json={"version": version_of(client, 1), "status": "todo"})

    assert (response.status_code, response.json()) == (
        400,
        {"error": "閉じる状態は done, canceled のどれかにしてください: todo"},
    )
    assert (data / "tasks" / "1.md").read_bytes() == before


@pytest.mark.parametrize(
    ("task_id", "before", "order", "start", "end"),
    [(3, 1, [3, 1, 2], 3, 1), (1, 3, [2, 1, 3], 1, 2), (1, None, [2, 3, 1], 1, 3)],
    ids=["up", "down", "bottom"],
)
def test_moving_puts_the_task_before_another_or_at_the_bottom(
    client: TestClient, data: Path, task_id: int, before: int | None, order: list[int], start: int, end: int
) -> None:
    """``move`` puts the task before ``before``, or at the bottom for null, and answers as ``wq move --json``."""
    for title in ("a", "b", "c"):
        add(client, title)
    version = client.get("/api/queue").json()["version"]

    response = client.post(f"/api/tasks/{task_id}/move", json={"version": version, "before": before})

    assert response.status_code == 200, response.text
    assert response.json()["from"] == start
    assert response.json()["task"]["position"] == end
    assert read_queue(data) == order


def test_moving_needs_before_even_when_null(client: TestClient) -> None:
    """``before`` must be given; null is the bottom, a missing key is 422."""
    add(client, "a")
    version = client.get("/api/queue").json()["version"]

    assert client.post("/api/tasks/1/move", json={"version": version}).status_code == 422


def test_moving_with_a_queue_changed_after_reading_is_409(client: TestClient, data: Path) -> None:
    """A version of ``queue.md`` read before it changed is answered with 409."""
    for title in ("a", "b", "c"):
        add(client, title)
    version = client.get("/api/queue").json()["version"]
    add(client, "d")

    response = client.post("/api/tasks/1/move", json={"version": version, "before": None})

    assert response.status_code == 409
    assert response.json()["error"].startswith("queue.md は画面を読み込んだ後に変わりました")
    assert read_queue(data) == [1, 2, 3, 4]


def test_moving_before_itself_is_400(client: TestClient) -> None:
    """Moving a task before itself is refused by the data layer."""
    add(client, "a")
    add(client, "b")
    version = client.get("/api/queue").json()["version"]

    assert client.post("/api/tasks/1/move", json={"version": version, "before": 1}).status_code == 400


def write_done(data: Path, now: datetime, task_id: int, title: str, labels: tuple[str, ...], **fields: object) -> None:
    """Write the file of a ``done`` task without a commit, as many as a test needs quickly."""
    task = Task(
        id=task_id,
        title=title,
        status="done",
        kind="implement",
        assignee="me",
        bucket=None,
        due=None,
        depends_on=(),
        labels=labels,
        links=(),
        created=now.isoformat(),
        markdown=initial_markdown("", now),
    )
    write_task(data, replace(task, **fields))


def test_the_labels_of_a_new_data_are_none(client: TestClient, data: Path) -> None:
    """Without data/, there are no labels, ``labels.yml`` has the version of a missing file, and nothing is created."""
    assert client.get("/api/labels").json() == {"labels": [], "version": "none"}
    assert not data.exists()


def test_the_labels_are_counted_over_all_tasks_in_the_order_of_the_names(client: TestClient, data: Path) -> None:
    """``GET /api/labels`` counts the labels of every task, closed ones too, sorted by name."""
    add(client, "a", labels=["調査", "バグ"])
    add(client, "b", labels=["バグ"])
    add(client, "c")
    add(client, "d", labels=["Bug"])
    client.post("/api/tasks/2/close", json={"version": version_of(client, 2)})

    assert client.get("/api/labels").json()["labels"] == [
        {"name": "Bug", "count": 1, "note_count": 0, "links": [], "color": None},
        {"name": "バグ", "count": 2, "note_count": 0, "links": [], "color": None},
        {"name": "調査", "count": 1, "note_count": 0, "links": [], "color": None},
    ]


def label_links(client: TestClient, name: str, links: list[dict], version: str | None = None) -> tuple[int, dict]:
    """Set a label's whole links with ``PATCH /api/labels/{name}`` (the current version, or ``version``)."""
    body = {"version": client.get("/api/labels").json()["version"] if version is None else version, "links": links}
    response = client.patch(f"/api/labels/{quote(name, safe='')}", json=body)
    return response.status_code, response.json()


def test_the_labels_have_their_links_and_those_only_in_labels_yml(client: TestClient, data: Path) -> None:
    """``GET /api/labels`` has each label's links and the version of ``labels.yml``; a label of no task has 0."""
    add(client, "a", labels=["バグ"])
    label_links(client, "設計", [{"url": "C:\\design"}])
    label_links(client, "バグ", [{"url": "https://a", "title": "一覧"}])

    assert client.get("/api/labels").json() == {
        "labels": [
            {"name": "バグ", "count": 1, "note_count": 0, "links": [{"url": "https://a", "title": "一覧"}], "color": None},
            {"name": "設計", "count": 0, "note_count": 0, "links": [{"url": "C:\\design", "title": None}], "color": None},
        ],
        "version": file_version(data / "labels.yml"),
    }


def test_patching_a_label_writes_its_whole_links_in_one_commit(client: TestClient, data: Path, git: Git) -> None:
    """``PATCH /api/labels/<percent-encoded name>`` sets the links, commits ``labels.yml``, and answers them."""
    response = client.patch(
        "/api/labels/%E3%83%90%E3%82%B0",
        json={"version": "none", "links": [{"url": " https://a ", "title": "一覧"}, {"url": "C:\\x"}]},
    )

    links = [{"url": "https://a", "title": "一覧"}, {"url": "C:\\x", "title": None}]
    assert (response.status_code, response.json()) == (200, {"name": "バグ", "links": links, "color": None})
    assert git(data, "log", "-1", "--format=%s") == "label バグ: リンクを変更\n"
    count = commit_count(git, data)
    assert label_links(client, "バグ", [{"url": "C:\\x"}]) == (200, {"name": "バグ", "links": links[1:], "color": None})
    assert label_links(client, "バグ", []) == (200, {"name": "バグ", "links": [], "color": None})
    assert (data / "labels.yml").read_text(encoding="utf-8") == "{}\n"
    assert commit_count(git, data) == count + 2


@pytest.mark.parametrize("name", ["a/b", "/a", "a/links/0/open", "50%", "a?b#c"])
def test_a_label_name_with_url_characters_is_patched_and_opened(
    client: TestClient, tmp_path: Path, opened: list[tuple[str, str]], name: str
) -> None:
    """A name with ``/``, ``%``, ``?``, or ``#``, percent-encoded, names the label in both routes."""
    document = tmp_path / "見積.xlsx"
    document.write_bytes(b"")

    assert label_links(client, name, [{"url": str(document)}])[0] == 200
    version = client.get("/api/labels").json()["version"]
    body = {"version": version, "action": "open"}
    response = client.post(f"/api/labels/{quote(name, safe='')}/links/0/open", json=body)

    assert (response.status_code, response.json()) == (200, {"opened": str(document)})
    assert opened == [("open", str(document.resolve()))]
    assert client.get("/api/labels").json()["labels"][0]["name"] == name


def test_patching_a_label_with_an_old_version_is_409(client: TestClient, data: Path, git: Git) -> None:
    """A ``labels.yml`` changed after the page read it is not overwritten."""
    label_links(client, "バグ", [{"url": "https://a"}])
    old = client.get("/api/labels").json()["version"]
    label_links(client, "設計", [{"url": "https://b"}])
    count = commit_count(git, data)

    status, body = label_links(client, "バグ", [], version=old)

    assert status == 409
    assert body["error"].startswith("labels.yml は画面を読み込んだ後に変わりました")
    assert commit_count(git, data) == count


@pytest.mark.parametrize(
    ("name", "links", "message"),
    [("a,b", [], "ラベルに「,」は入れられません: a,b"),
     ("バグ", [{"url": "relative"}], "リンクは http(s):// の URL か絶対パスにしてください: relative")],
    ids=["name", "link"],
)  # fmt: skip
def test_patching_a_label_with_an_invalid_name_or_link_is_400(
    client: TestClient, data: Path, name: str, links: list, message: str
) -> None:
    """A name or link the data layer refuses is 400 with its message, and nothing is created."""
    assert label_links(client, name, links) == (400, {"error": message})
    assert not data.exists()


@pytest.mark.parametrize(
    "body",
    [{"links": []}, {"version": "none"}, {"version": "none", "links": [{"title": "a"}]},
     {"version": "none", "links": [], "x": 1}, {"version": "none", "links": None},
     {"version": "none", "links": None, "color": "#d73a4a"}, {"version": "none", "color": 1}],
    ids=["no-version", "no-links-or-color", "no-url", "unknown-key", "null-links", "null-links-with-color",
         "color-not-a-string"],
)  # fmt: skip
def test_patching_a_label_with_a_malformed_body_is_422(client: TestClient, data: Path, body: dict) -> None:
    """A body without ``version``, without both ``links`` and ``color``, or with null ``links`` is 422, as is a bad key."""
    assert client.patch("/api/labels/a", json=body).status_code == 422
    assert not data.exists()


def test_opening_a_label_link_checks_the_version_the_index_and_programs(
    client: TestClient, tmp_path: Path, opened: list[tuple[str, str]]
) -> None:
    """A label's links open as a task's do: ``folder`` reveals, a program is refused, an old version is 409."""
    document, program = tmp_path / "見積.xlsx", tmp_path / "setup.exe"
    document.write_bytes(b"")
    program.write_bytes(b"")
    label_links(client, "バグ", [{"url": str(document)}, {"url": str(program)}, {"url": "https://a"}])
    version = client.get("/api/labels").json()["version"]

    def open_link(index: int, action: str, at: str = version) -> tuple[int, dict]:
        body = {"version": at, "action": action}
        response = client.post(f"/api/labels/%E3%83%90%E3%82%B0/links/{index}/open", json=body)
        return response.status_code, response.json()

    assert open_link(0, "folder") == (200, {"opened": str(document)})
    assert open_link(0, "open") == (200, {"opened": str(document)})
    assert open_link(1, "open") == (400, {"error": f"実行ファイルは開けません: {program}"})
    assert open_link(2, "open") == (400, {"error": "ウェブのリンクはブラウザで開いてください"})
    assert open_link(3, "open") == (400, {"error": "リンク 3 がありません"})
    assert open_link(0, "open", "old")[0] == 409
    assert opened == [("reveal", str(document.resolve())), ("open", str(document.resolve()))]


def test_opening_a_link_of_a_label_without_links_is_400(client: TestClient) -> None:
    """A label with no links (or no such label) has no link 0."""
    response = client.post("/api/labels/a/links/0/open", json={"version": "none", "action": "open"})

    assert (response.status_code, response.json()) == (400, {"error": "リンク 0 がありません"})


def test_the_labels_with_a_broken_labels_yml_are_400(client: TestClient, data: Path) -> None:
    """A ``labels.yml`` that cannot be read makes the labels 400, naming it."""
    data.mkdir()
    (data / "labels.yml").write_text("- a\n", encoding="utf-8")

    response = client.get("/api/labels")

    assert response.status_code == 400
    assert response.json()["error"].startswith("labels.yml: ")


def test_the_labels_with_a_broken_task_file_are_400(client: TestClient, data: Path) -> None:
    """A task file that cannot be read makes the labels 400, as the closed tasks."""
    add(client, "a")
    (data / "tasks" / "1.md").write_text("broken", encoding="utf-8")

    response = client.get("/api/labels")

    assert response.status_code == 400
    assert response.json()["error"].startswith("tasks/1.md: ")


@pytest.mark.parametrize(
    ("query", "ids", "total"),
    [
        ("label=バグ&label=調査", list(range(25, 0, -1)), 25),
        ("label=調査", list(range(25, 0, -1)), 25),
        ("label=%20バグ%20", list(range(30, 0, -1)), 30),
        ("assignee=佐藤", [30, 25, 20, 15, 10, 5], 6),
        ("kind=manage", [7], 1),
        ("q=TASK%201", [19, 18, 17, 16, 15, 14, 13, 12, 11, 10, 1], 11),
        ("label=バグ&assignee=佐藤&q=task%202", [25, 20], 2),
    ],
    ids=["two-labels", "label", "stripped-label", "assignee", "kind", "search", "and"],
)
def test_the_closed_tasks_are_narrowed_by_the_conditions(
    client: TestClient, data: Path, now: datetime, query: str, ids: list[int], total: int
) -> None:
    """``GET /api/closed`` answers the matching closed tasks, the largest ID first, and how many match."""
    for task_id in range(1, 31):
        write_done(
            data,
            now,
            task_id,
            f"Task {task_id}",
            ("バグ", "調査") if task_id <= 25 else ("バグ",),
            assignee="佐藤" if task_id % 5 == 0 else "me",
            kind="manage" if task_id == 7 else "implement",
        )

    response = client.get(f"/api/closed?{query}")

    assert response.status_code == 200, response.text
    body = response.json()
    assert ([task["id"] for task in body["tasks"]], body["total"]) == (ids, total)
    assert body["counts"] == {"done": total, "canceled": 0}
    assert body["task_versions"] == {str(i): file_version(data / "tasks" / f"{i}.md") for i in ids}


@pytest.mark.parametrize(
    ("query", "message"),
    [
        ("kind=x", "種別は manage, implement のどれかにしてください: x"),
        ("label=%20", "ラベルが空です"),
        ("assignee=", "担当が空です"),
        ("q=%20", "検索の文字が空です"),
        ("status=todo", "状態は done, canceled のどれかにしてください: todo"),
        ("status=x", "状態は done, canceled のどれかにしてください: x"),
        ("page=0", "ページは 1 以上にしてください: 0"),
        ("page=-1", "ページは 1 以上にしてください: -1"),
    ],
    ids=["kind", "label", "assignee", "search", "open-status", "status", "page-0", "page-negative"],
)
def test_the_closed_tasks_with_a_bad_condition_are_400(client: TestClient, query: str, message: str) -> None:
    """A kind or status out of its values, an empty label, assignee, or search text, or a page below 1 is 400."""
    response = client.get(f"/api/closed?{query}")

    assert (response.status_code, response.json()) == (400, {"error": message})


def test_the_closed_tasks_with_a_page_that_is_not_an_integer_are_422(client: TestClient) -> None:
    """A page that is not an integer is refused by FastAPI (422)."""
    assert client.get("/api/closed?page=x").status_code == 422


def test_the_closed_tasks_with_a_broken_task_file_are_400(client: TestClient, data: Path) -> None:
    """A task file that cannot be read makes the closed tasks 400."""
    add(client, "a")
    (data / "tasks" / "1.md").write_text("broken", encoding="utf-8")

    response = client.get("/api/closed")

    assert response.status_code == 400
    assert response.json()["error"].startswith("tasks/1.md: ")


def make_suggested_queue(data: Path, now: datetime) -> None:
    """Create, 9 days before ``now``, a queue with each kind of suggestion (with ``top_n = 1``).

    From the top: task 2 (waits for 3, so 3 is ``blocking``), task 3, and task 4 (a member's, due 2 days after
    ``now``, waiting for the ``done`` task 1: ``due_soon``, ``unblocked``, and ``stale``).
    """
    earlier = now - timedelta(days=9)
    add_task(data, NewTask(title="終わった仕事", kind="implement"), earlier)
    add_task(data, NewTask(title="API を作る", kind="implement"), earlier)
    add_task(data, NewTask(title="仕様を書く", kind="implement"), earlier)
    due = (now + timedelta(days=2)).date()
    add_task(data, NewTask(title="レビューする", kind="manage", assignee="佐藤", due=due, depends_on=(1,)), earlier)
    edit_task(data, 2, TaskEdit(add_depends_on=(3,)), None, earlier)
    close_task(data, 1, "done", None, earlier)
    (data / "config.toml").write_text("[suggest]\ntop_n = 1\n", encoding="utf-8")


def test_the_suggestions_are_those_of_wq_suggest_json(client: TestClient, data: Path, now: datetime) -> None:
    """``GET /api/suggest`` answers the JSON of ``wq suggest --json`` for the same data and time."""
    make_suggested_queue(data, now)
    expected = {
        "suggestions": [
            {"task": s.task.summary(s.position), "reasons": [reason.summary() for reason in s.reasons]}
            for s in suggest_queue(data, now)
        ]
    }

    response = client.get("/api/suggest")

    assert response.status_code == 200
    assert response.json() == expected
    kinds = {s["task"]["id"]: [r["kind"] for r in s["reasons"]] for s in response.json()["suggestions"]}
    assert kinds == {3: ["blocking"], 4: ["due_soon", "unblocked", "stale"]}


def test_a_queue_without_suggestions_has_none(client: TestClient) -> None:
    """A queue whose tasks have no reason answers no suggestions."""
    add(client, "a")

    assert client.get("/api/suggest").json() == {"suggestions": []}


def test_the_suggestions_of_a_new_data_are_none(client: TestClient, data: Path) -> None:
    """Without data/, there are no suggestions, and nothing is created."""
    response = client.get("/api/suggest")

    assert response.status_code == 200
    assert response.json() == {"suggestions": []}
    assert not data.exists()


def test_a_bad_config_is_400_for_the_suggestions_but_not_for_the_queue(client: TestClient, data: Path) -> None:
    """A ``config.toml`` that cannot be read fails ``GET /api/suggest`` only; the queue is still read."""
    add(client, "a")
    (data / "config.toml").write_text("[suggest\n", encoding="utf-8")

    suggest = client.get("/api/suggest")

    assert suggest.status_code == 400
    assert "config.toml" in suggest.json()["error"]
    assert client.get("/api/queue").status_code == 200


def set_dependencies(data: Path, depends: dict[int, tuple[int, ...]]) -> None:
    """Set the dependencies of tasks in their files, as a hand edit does (without checking them)."""
    for task_id, depends_on in depends.items():
        write_task(data, replace(read_task(data, task_id), depends_on=depends_on))


def test_the_graph_of_a_new_data_is_empty(client: TestClient, data: Path) -> None:
    """Without data/, the graph has no tasks, and nothing is created."""
    response = client.get("/api/graph")

    assert response.status_code == 200
    assert response.json() == {"tasks": [], "missing": []}
    assert not data.exists()


def test_the_graph_has_the_queue_then_its_direct_dependencies_out_of_it(client: TestClient, data: Path) -> None:
    """``GET /api/graph`` answers the queue, then each direct dependency out of it once, and the missing IDs."""
    for title in ["一", "二", "三", "四", "五", "六"]:
        add(client, title)
    client.post("/api/tasks/1/close", json={"version": version_of(client, 1)})
    # 6 and 4 share the dependencies 1 (done) and 3 (todo, out of queue.md); 3 depends on 5 (out of queue.md).
    set_dependencies(data, {6: (3, 1, 9), 4: (3, 1), 3: (5,)})
    write_queue(data, [6, 4, 2])
    expected = [
        *(read_task(data, i).summary(position) for position, i in enumerate([6, 4, 2], start=1)),
        *(read_task(data, i).summary(None) for i in [1, 3]),
    ]

    response = client.get("/api/graph")

    assert response.status_code == 200
    assert response.json() == {"tasks": expected, "missing": [9]}


def test_the_graph_with_a_broken_dependency_file_is_400(client: TestClient, data: Path) -> None:
    """A dependency's file that cannot be read makes the graph 400 with the file's name."""
    add(client, "a")
    add(client, "b", depends_on=[1])
    write_queue(data, [2])
    (data / "tasks" / "1.md").write_text("broken", encoding="utf-8")

    response = client.get("/api/graph")

    assert response.status_code == 400
    assert "tasks/1.md" in response.json()["error"]


def test_adding_a_task_based_on_another_names_it_in_the_history(client: TestClient) -> None:
    """``based_on`` is written in the history entry of the task created."""
    source = add(client, "月次の報告")

    created = add(client, "月次の報告（12 月）", based_on=source)

    assert f"作成（{source} をもとに）" in client.get(f"/api/tasks/{created}").json()["history_html"]


def test_adding_a_task_based_on_a_missing_task_is_400(client: TestClient, data: Path) -> None:
    """``based_on`` naming no task is answered with 400, and nothing is created."""
    response = client.post("/api/tasks", json={"title": "a", "kind": "manage", "based_on": 99})

    assert (response.status_code, response.json()) == (400, {"error": "タスク 99 がありません"})
    assert not (data / "tasks").exists()


def label_write(client: TestClient, method: str, path: str, body: dict, version: str | None = None) -> tuple[int, dict]:
    """Send a write of a label with the current version of ``labels.yml`` (or ``version``) in the body."""
    current = client.get("/api/labels").json()["version"] if version is None else version
    response = client.request(method, path, json={"version": current, **body})
    return response.status_code, response.json()


def test_patching_a_label_color_writes_it_in_lower_case_and_null_takes_it_out(
    client: TestClient, data: Path, git: Git
) -> None:
    """``color`` is set without ``links`` (which keeps them); ``color: null`` goes back to the automatic one."""
    label_links(client, "バグ", [{"url": "https://a"}])

    assert label_write(client, "PATCH", "/api/labels/バグ", {"color": "#0E8A16"}) == (
        200,
        {"name": "バグ", "links": [{"url": "https://a", "title": None}], "color": "#0e8a16"},
    )
    assert git(data, "log", "-1", "--format=%s") == "label バグ: 色を変更\n"
    assert client.get("/api/labels").json()["labels"][0]["color"] == "#0e8a16"
    assert label_write(client, "PATCH", "/api/labels/バグ", {"color": None})[1]["color"] is None
    assert (data / "labels.yml").read_text(encoding="utf-8") == "バグ:\n  links:\n  - {url: 'https://a'}\n"
    assert label_write(client, "PATCH", "/api/labels/バグ", {"color": "red"}) == (
        400,
        {"error": "色は #rrggbb の形にしてください: red"},
    )


def test_patching_a_label_color_with_an_old_version_is_409(client: TestClient, data: Path, git: Git) -> None:
    """The color is not written over a ``labels.yml`` changed after the page read it."""
    old = client.get("/api/labels").json()["version"]
    label_links(client, "設計", [{"url": "https://b"}])
    count = commit_count(git, data)

    assert label_write(client, "PATCH", "/api/labels/バグ", {"color": "#d73a4a"}, version=old)[0] == 409
    assert commit_count(git, data) == count


@pytest.fixture
def bugs(client: TestClient) -> None:
    """Make task 1 with ``Bug``, a closed task 2 with ``Bug`` and ``調査``, task 3 with ``バグ``, and a link of ``Bug``."""
    add(client, "a", labels=["Bug"])
    add(client, "b", labels=["Bug", "調査"])
    add(client, "c", labels=["バグ"])
    client.post("/api/tasks/2/close", json={"version": version_of(client, 2)})
    label_links(client, "Bug", [{"url": "https://a"}])


@pytest.mark.usefixtures("bugs")
def test_renaming_a_label_answers_as_wq_label_rename_json(client: TestClient, data: Path, git: Git) -> None:
    """``POST /api/labels/{name}/rename`` renames on every task and in ``labels.yml``, answering the label and tasks."""
    assert label_write(client, "POST", "/api/labels/Bug/rename", {"name": " 不具合 "}) == (
        200,
        {"label": {"name": "不具合", "count": 2, "note_count": 0, "links": [{"url": "https://a", "title": None}], "color": None}, "tasks": [1, 2], "notes": []},
    )
    assert [read_task(data, task_id).labels for task_id in (1, 2)] == [("不具合",), ("不具合", "調査")]
    assert git(data, "log", "-1", "--format=%s") == "label rename Bug → 不具合\n"


@pytest.mark.usefixtures("bugs")
def test_renaming_a_label_to_an_existing_name_needs_merge(client: TestClient, data: Path, git: Git) -> None:
    """A name that is a label is 400 without ``merge``; with it, the two become one."""
    count = commit_count(git, data)

    assert label_write(client, "POST", "/api/labels/Bug/rename", {"name": "バグ", "merge": False}) == (
        400,
        {"error": "ラベル バグ はもうあります"},
    )
    assert commit_count(git, data) == count

    status, body = label_write(client, "POST", "/api/labels/Bug/rename", {"name": "バグ", "merge": True})

    assert (status, body["tasks"], body["label"]["count"]) == (200, [1, 2], 3)
    assert git(data, "log", "-1", "--format=%s") == "label merge Bug → バグ\n"


@pytest.mark.usefixtures("bugs")
def test_deleting_a_label_answers_as_wq_label_delete_json(client: TestClient, data: Path, git: Git) -> None:
    """``POST /api/labels/{name}/delete`` takes the label off every task and out of ``labels.yml``."""
    assert label_write(client, "POST", "/api/labels/Bug/delete", {}) == (200, {"name": "Bug", "tasks": [1, 2], "notes": []})
    assert [read_task(data, task_id).labels for task_id in (1, 2)] == [(), ("調査",)]
    assert [label["name"] for label in client.get("/api/labels").json()["labels"]] == ["バグ", "調査"]
    assert git(data, "log", "-1", "--format=%s") == "label delete Bug\n"
    assert label_write(client, "POST", "/api/labels/Bug/delete", {}) == (400, {"error": "ラベル Bug がありません"})


@pytest.mark.usefixtures("bugs")
@pytest.mark.parametrize(
    ("path", "body"),
    [("/api/labels/Bug/rename", {"name": "不具合"}), ("/api/labels/Bug/delete", {})],
    ids=["rename", "delete"],
)
def test_renaming_or_deleting_a_label_with_an_old_version_is_409(
    client: TestClient, data: Path, git: Git, path: str, body: dict
) -> None:
    """A ``labels.yml`` changed after the page read it is 409, and no task is written."""
    old = client.get("/api/labels").json()["version"]
    label_links(client, "設計", [{"url": "https://b"}])
    count = commit_count(git, data)

    assert label_write(client, "POST", path, body, version=old)[0] == 409
    assert commit_count(git, data) == count
    assert read_task(data, 1).labels == ("Bug",)


@pytest.mark.parametrize("name", ["a/b", "a/rename", "a/delete", "a/links/0/open", "50%"])
def test_a_label_name_with_url_characters_is_renamed_and_deleted(client: TestClient, name: str) -> None:
    """A name with ``/`` (even one that ends as another route does) or ``%``, percent-encoded, names the label."""
    add(client, "a", labels=[name])

    assert label_write(client, "POST", f"/api/labels/{quote(name, safe='')}/rename", {"name": f"{name}2"})[0] == 200
    assert label_write(client, "POST", f"/api/labels/{quote(name + '2', safe='')}/delete", {}) == (
        200,
        {"name": f"{name}2", "tasks": [1], "notes": []},
    )


@pytest.mark.parametrize(
    ("path", "body"),
    [("/api/labels/a/rename", {"version": "none"}), ("/api/labels/a/rename", {"version": "none", "name": "b", "x": 1}),
     ("/api/labels/a/delete", {}), ("/api/labels/a/delete", {"version": "none", "x": 1})],
    ids=["rename-no-name", "rename-unknown-key", "delete-no-version", "delete-unknown-key"],
)  # fmt: skip
def test_renaming_or_deleting_with_a_malformed_body_is_422(client: TestClient, data: Path, path: str, body: dict) -> None:
    """A body without its required keys, or with an unknown key, is 422."""
    assert client.post(path, json=body).status_code == 422
    assert not data.exists()


def b64(content: bytes) -> str:
    """Return ``content`` in base64, as the page sends an image."""
    return base64.b64encode(content).decode("ascii")


@pytest.mark.parametrize(
    ("images", "message"),
    [
        ([{"id": "0", "data": b64(b"GIF89a")}], "画像の番号は 1 以上の整数にしてください: 0"),
        ([{"id": "1", "data": b64(b"GIF89a")}, {"id": "1", "data": b64(b"GIF89a")}], "画像の番号 1 が重なっています"),
        ([{"id": "1", "data": "あ"}], "画像 1 を base64 として読めません"),
        ([{"id": "1", "data": "a*b="}], "画像 1 を base64 として読めません"),
        ([{"id": "1", "data": b64(b"GIF89a" + bytes(MAX_IMAGE_BYTES))}], "画像 1 が大きすぎます（10MB まで）"),
        ([{"id": "1", "data": b64("テキスト".encode())}], "画像 1 は PNG・JPEG・GIF・WebP にしてください"),
    ],
    ids=["number", "duplicate", "not-ascii", "not-base64", "too-large", "text"],
)
def test_editing_with_an_invalid_image_is_400_and_writes_nothing(
    client: TestClient, data: Path, git: Git, images: list[dict], message: str
) -> None:
    """An invalid image the body refers to is refused with its message; nothing is written or committed."""
    add(client, "タスク", body="本文")
    before = (data / "tasks" / "1.md").read_bytes()
    body = "図\n" + "".join(f"![](pending-image:{image['id']})" for image in images)

    response = client.patch("/api/tasks/1", json={"version": version_of(client, 1), "body": body, "images": images})

    assert response.status_code == 400
    assert response.json() == {"error": message}
    assert (data / "tasks" / "1.md").read_bytes() == before
    assert commit_count(git, data) == 1
    assert not (data / "images").exists()


def test_editing_with_images_the_body_does_not_refer_to_leaves_them_out_unchecked(
    client: TestClient, data: Path
) -> None:
    """An image without its reference in the body is not decoded or checked."""
    add(client, "タスク")

    response = client.patch(
        "/api/tasks/1", json={"version": version_of(client, 1), "body": "本文", "images": [{"id": "1", "data": "!"}]}
    )

    assert response.status_code == 200
    assert not (data / "images").exists()


def test_editing_with_null_images_is_422(client: TestClient) -> None:
    """``images`` may not be null."""
    add(client, "タスク")

    response = client.patch("/api/tasks/1", json={"version": version_of(client, 1), "body": "x", "images": None})

    assert response.status_code == 422


def test_adding_a_task_with_an_image_writes_it(client: TestClient, data: Path, image_contents: dict[str, bytes]) -> None:
    """``POST /api/tasks`` saves the images its body refers to, which then refers to their places."""
    response = client.post(
        "/api/tasks",
        json={
            "title": "図",
            "kind": "implement",
            "body": "![](pending-image:1)",
            "images": [{"id": "1", "data": b64(image_contents["png"])}],
        },
    )

    assert response.status_code == 201
    body = client.get("/api/tasks/1").json()["body"]
    name = body.removeprefix("![](../images/").removesuffix(")")
    assert body == f"![](../images/{name})"
    assert (data / "images" / name).read_bytes() == image_contents["png"]


@pytest.mark.parametrize(
    ("extension", "media_type"),
    [("png", "image/png"), ("jpg", "image/jpeg"), ("gif", "image/gif"), ("webp", "image/webp")],
)
def test_an_image_saved_is_served_with_its_type(
    client: TestClient, image_contents: dict[str, bytes], extension: str, media_type: str
) -> None:
    """``GET /api/images/{name}`` returns an image saved with a body, with the media type of its extension."""
    add(client, "タスク")
    client.patch(
        "/api/tasks/1",
        json={
            "version": version_of(client, 1),
            "body": "![](pending-image:1)",
            "images": [{"id": "1", "data": b64(image_contents[extension])}],
        },
    )
    body = client.get("/api/tasks/1").json()["body"]
    name = body.removeprefix("![](../images/").removesuffix(")")

    response = client.get(f"/api/images/{name}")

    assert name.endswith(f".{extension}")
    assert response.status_code == 200
    assert response.content == image_contents[extension]
    assert response.headers["content-type"] == media_type


@pytest.mark.parametrize(
    "name",
    ["20261202T153012.png", "..%2Ftasks%2F1.md", "x.svg", "20261202T153012.svg", "20261202T153012-01.png", "1.md"],
)
def test_an_image_missing_or_of_another_name_is_404(client: TestClient, data: Path, name: str) -> None:
    """Only an existing file of data/images/ named as an image is served."""
    add(client, "タスク")
    images = data / "images"
    images.mkdir()
    for other in ("x.svg", "20261202T153012.svg", "20261202T153012-01.png", "1.md"):
        (images / other).write_bytes(b"<svg></svg>")

    response = client.get(f"/api/images/{name}")

    assert response.status_code == 404


def test_adding_a_task_with_a_bucket_and_editing_it(client: TestClient, data: Path, git: Git) -> None:
    """``POST`` takes a bucket (null by default); ``PATCH`` changes it, ``null`` takes it out, and leaving it out keeps it."""
    assert client.post("/api/tasks", json={"title": "a", "kind": "manage"}).json()["task"]["bucket"] is None
    created = client.post("/api/tasks", json={"title": "b", "kind": "manage", "bucket": " 案件X "})
    assert (created.status_code, created.json()["task"]["bucket"]) == (201, "案件X")

    changed = client.patch("/api/tasks/2", json={"version": version_of(client, 2), "bucket": "案件Y"})
    kept = client.patch("/api/tasks/2", json={"version": version_of(client, 2), "title": "c"})
    cleared = client.patch("/api/tasks/2", json={"version": version_of(client, 2), "bucket": None})

    assert (changed.json()["changed"], changed.json()["task"]["bucket"]) == (["bucket"], "案件Y")
    assert (kept.json()["changed"], kept.json()["task"]["bucket"]) == (["title"], "案件Y")
    assert (cleared.json()["changed"], cleared.json()["task"]["bucket"]) == (["bucket"], None)
    assert read_task(data, 2).markdown.endswith("- 2026-11-24 09:10 バケット 案件Y → None\n")
    assert git(data, "log", "-1", "--format=%s") == "edit 2: バケット 案件Y → None\n"


@pytest.mark.parametrize(
    ("bucket", "message"),
    [(" ", "バケットが空です"), ("None", "バケットを「None」にはできません: None"), (".", "バケットを「.」や「..」だけにはできません: .")],
    ids=["empty", "none", "dot"],
)
def test_adding_or_editing_with_an_invalid_bucket_is_400(client: TestClient, data: Path, bucket: str, message: str) -> None:
    """A bucket ``check_bucket`` refuses is 400 with its message, and nothing is written."""
    add(client, "a")
    before = (data / "tasks" / "1.md").read_bytes()

    added = client.post("/api/tasks", json={"title": "b", "kind": "manage", "bucket": bucket})
    edited = client.patch("/api/tasks/1", json={"version": version_of(client, 1), "bucket": bucket})

    assert (added.status_code, added.json()) == (400, {"error": message})
    assert (edited.status_code, edited.json()) == (400, {"error": message})
    assert (data / "tasks" / "1.md").read_bytes() == before
    assert not (data / "tasks" / "2.md").exists()


@pytest.mark.parametrize(
    ("query", "ids", "counts"),
    [
        ("bucket=%20案件X%20", [5, 3, 1], {"done": 2, "canceled": 1}),
        ("bucket=None", [6, 4, 2], {"done": 3, "canceled": 0}),
        ("bucket=none", [], {"done": 0, "canceled": 0}),
        ("bucket=案件X&status=done", [5, 3], {"done": 2, "canceled": 1}),
        ("bucket=案件X&label=バグ", [3], {"done": 1, "canceled": 0}),
    ],
    ids=["name", "no-bucket", "lowercase-none", "status", "and"],
)
def test_the_closed_tasks_are_narrowed_by_the_bucket(
    client: TestClient, data: Path, now: datetime, query: str, ids: list[int], counts: dict[str, int]
) -> None:
    """``bucket`` narrows as ``wq list --bucket`` does, and ``counts`` counts with it but without the status."""
    for task_id in range(1, 7):
        write_done(
            data,
            now,
            task_id,
            f"Task {task_id}",
            ("バグ",) if task_id == 3 else (),
            bucket="案件X" if task_id % 2 else None,
            status="canceled" if task_id == 1 else "done",
        )

    body = client.get(f"/api/closed?{query}").json()

    assert ([task["id"] for task in body["tasks"]], body["counts"]) == (ids, counts)
    assert all(task["bucket"] == ("案件X" if task["id"] % 2 else None) for task in body["tasks"])


def test_the_closed_tasks_with_an_empty_bucket_are_400(client: TestClient) -> None:
    """A bucket that is empty after stripping is 400."""
    response = client.get("/api/closed?bucket=%20")

    assert (response.status_code, response.json()) == (400, {"error": "バケットが空です"})


def groups_of(body: dict) -> list[tuple[str | None, int, list[int]]]:
    """Return the groups of ``GET /api/closed/groups`` as (value, total, IDs of the tasks)."""
    return [(group["value"], group["total"], [task["id"] for task in group["tasks"]]) for group in body["groups"]]


def test_the_closed_groups_of_a_new_data_are_none(client: TestClient, data: Path) -> None:
    """Without data/, there are no groups, and nothing is created."""
    assert client.get("/api/closed/groups?by=bucket").json() == {"groups": [], "task_versions": {}}
    assert not data.exists()


def test_the_closed_groups_by_bucket_are_in_the_order_of_the_names_with_none_last(
    client: TestClient, data: Path, now: datetime
) -> None:
    """The closed tasks are grouped by bucket: the names in order, the tasks without one last; open tasks are left out."""
    buckets = {1: "B", 2: None, 3: "A", 4: "B", 5: "C", 6: None}
    for task_id, bucket in buckets.items():
        write_done(data, now, task_id, f"Task {task_id}", (), bucket=bucket, status="todo" if task_id == 5 else "done")

    response = client.get("/api/closed/groups?by=bucket")

    assert response.status_code == 200, response.text
    body = response.json()
    assert groups_of(body) == [("A", 1, [3]), ("B", 2, [4, 1]), (None, 2, [6, 2])]
    assert all(task["position"] is None for group in body["groups"] for task in group["tasks"])
    ids = [1, 2, 3, 4, 6]
    assert body["task_versions"] == {str(i): file_version(data / "tasks" / f"{i}.md") for i in ids}


def test_the_closed_groups_by_assignee_have_no_group_without_a_value(
    client: TestClient, data: Path, now: datetime
) -> None:
    """By assignee, the groups are the assignees in Python's order of strings."""
    for task_id, assignee in {1: "佐藤", 2: "me", 3: "加藤", 4: "me"}.items():
        write_done(data, now, task_id, f"Task {task_id}", (), assignee=assignee)

    body = client.get("/api/closed/groups?by=assignee").json()

    assert groups_of(body) == [("me", 2, [4, 2]), ("佐藤", 1, [1]), ("加藤", 1, [3])]


@pytest.mark.parametrize(
    ("query", "groups"),
    [
        ("label=バグ", [("A", 1, [3]), (None, 1, [2])]),
        ("bucket=None", [(None, 2, [4, 2])]),
        ("status=done", [("A", 1, [3]), (None, 1, [4])]),
        ("status=canceled", [("A", 1, [1]), (None, 1, [2])]),
    ],
    ids=["label", "no-bucket", "done", "canceled"],
)
def test_the_closed_groups_are_narrowed_by_the_conditions(
    client: TestClient, data: Path, now: datetime, query: str, groups: list[tuple[str | None, int, list[int]]]
) -> None:
    """The conditions of ``GET /api/closed`` narrow the tasks of the groups, and a group without one is left out."""
    for task_id in range(1, 5):
        write_done(
            data,
            now,
            task_id,
            f"Task {task_id}",
            ("バグ",) if task_id in (2, 3) else (),
            bucket="A" if task_id % 2 else None,
            status="canceled" if task_id <= 2 else "done",
        )

    body = client.get(f"/api/closed/groups?by=bucket&{query}").json()

    assert groups_of(body) == groups


def test_a_closed_group_answers_its_20_largest_ids_and_its_total(client: TestClient, data: Path, now: datetime) -> None:
    """A group of more than 20 tasks answers its 20 largest IDs, with the versions of only those, and its total."""
    for task_id in range(1, 24):
        write_done(data, now, task_id, f"Task {task_id}", (), bucket="A")

    body = client.get("/api/closed/groups?by=bucket").json()

    assert groups_of(body) == [("A", 23, list(range(23, 3, -1)))]
    assert sorted(int(i) for i in body["task_versions"]) == list(range(4, 24))


@pytest.mark.parametrize(
    ("query", "message"),
    [
        ("by=status", "グループは bucket, assignee のどれかにしてください: status"),
        ("by=bucket&status=todo", "状態は done, canceled のどれかにしてください: todo"),
        ("by=bucket&bucket=%20", "バケットが空です"),
        ("by=assignee&kind=x", "種別は manage, implement のどれかにしてください: x"),
    ],
    ids=["by", "open-status", "bucket", "kind"],
)
def test_the_closed_groups_with_a_bad_query_are_400(client: TestClient, query: str, message: str) -> None:
    """A field to group by out of bucket and assignee, or a condition ``GET /api/closed`` refuses, is 400."""
    response = client.get(f"/api/closed/groups?{query}")

    assert (response.status_code, response.json()) == (400, {"error": message})


def test_the_closed_groups_without_a_field_are_422(client: TestClient) -> None:
    """Without ``by``, FastAPI refuses the query (422)."""
    assert client.get("/api/closed/groups").status_code == 422


def test_the_closed_groups_with_a_broken_task_file_are_400(client: TestClient, data: Path) -> None:
    """A task file that cannot be read makes the groups 400."""
    add(client, "a")
    (data / "tasks" / "1.md").write_text("broken", encoding="utf-8")

    response = client.get("/api/closed/groups?by=bucket")

    assert response.status_code == 400
    assert response.json()["error"].startswith("tasks/1.md: ")


def test_the_buckets_answer_as_wq_bucket_list_json(client: TestClient, data: Path) -> None:
    """``GET /api/buckets`` counts every task's bucket (closed ones too); without data/ it creates nothing."""
    assert client.get("/api/buckets").json() == {"buckets": [], "version": "none"}
    assert not data.exists()
    add(client, "a", bucket="案件Y")
    add(client, "b", bucket="案件X")
    add(client, "c")
    client.post("/api/tasks/2/close", json={"version": version_of(client, 2)})

    assert client.get("/api/buckets").json() == {
        "buckets": [{"name": "案件X", "count": 1, "note_count": 0, "links": []}, {"name": "案件Y", "count": 1, "note_count": 0, "links": []}],
        "version": "none",
    }  # fmt: skip


def test_the_buckets_with_a_broken_task_file_are_400(client: TestClient, data: Path) -> None:
    """A task file that cannot be read makes the buckets 400."""
    add(client, "a")
    (data / "tasks" / "1.md").write_text("broken", encoding="utf-8")

    response = client.get("/api/buckets")

    assert response.status_code == 400
    assert response.json()["error"].startswith("tasks/1.md: ")


def bucket_links(client: TestClient, name: str, links: list[dict], version: str | None = None) -> tuple[int, dict]:
    """Set a bucket's whole links with ``PATCH /api/buckets/{name}`` (the current version, or ``version``)."""
    body = {"version": client.get("/api/buckets").json()["version"] if version is None else version, "links": links}
    response = client.patch(f"/api/buckets/{quote(name, safe='')}", json=body)
    return response.status_code, response.json()


def test_the_buckets_have_their_links_and_those_only_in_buckets_yml(client: TestClient, data: Path) -> None:
    """``GET /api/buckets`` has each bucket's links and the version of ``buckets.yml``; a bucket of no task has 0."""
    add(client, "a", bucket="案件X")
    bucket_links(client, "チーム", [{"url": "C:\\team"}])
    bucket_links(client, "案件X", [{"url": "https://a", "title": "ポータル"}])

    assert client.get("/api/buckets").json() == {
        "buckets": [
            {"name": "チーム", "count": 0, "note_count": 0, "links": [{"url": "C:\\team", "title": None}]},
            {"name": "案件X", "count": 1, "note_count": 0, "links": [{"url": "https://a", "title": "ポータル"}]},
        ],
        "version": file_version(data / "buckets.yml"),
    }


def test_patching_a_bucket_writes_its_whole_links_in_one_commit(client: TestClient, data: Path, git: Git) -> None:
    """``PATCH /api/buckets/<percent-encoded name>`` sets the links, commits ``buckets.yml``, and answers them."""
    response = client.patch(
        f"/api/buckets/{quote(' 案件X ', safe='')}",
        json={"version": "none", "links": [{"url": " https://a ", "title": "ポータル"}, {"url": "C:\\x"}]},
    )

    links = [{"url": "https://a", "title": "ポータル"}, {"url": "C:\\x", "title": None}]
    assert (response.status_code, response.json()) == (200, {"name": "案件X", "links": links})
    assert git(data, "log", "-1", "--format=%s") == "bucket 案件X: リンクを変更\n"
    assert git(data, "show", "--name-only", "--format=", "HEAD").split()[-1] == "buckets.yml"
    count = commit_count(git, data)
    assert bucket_links(client, "案件X", links[1:]) == (200, {"name": "案件X", "links": links[1:]})
    assert bucket_links(client, "案件X", links[1:]) == (200, {"name": "案件X", "links": links[1:]})
    assert bucket_links(client, "案件X", []) == (200, {"name": "案件X", "links": []})
    assert (data / "buckets.yml").read_text(encoding="utf-8") == "{}\n"
    assert commit_count(git, data) == count + 2


@pytest.mark.parametrize("name", ["a/b", "/a", "a/links/0/open", "50%", "a?b#c"])
def test_a_bucket_name_with_url_characters_is_patched_and_opened(
    client: TestClient, tmp_path: Path, opened: list[tuple[str, str]], name: str
) -> None:
    """A name with ``/``, ``%``, ``?``, or ``#``, percent-encoded, names the bucket in both routes."""
    document = tmp_path / "見積.xlsx"
    document.write_bytes(b"")

    assert bucket_links(client, name, [{"url": str(document)}])[0] == 200
    version = client.get("/api/buckets").json()["version"]
    body = {"version": version, "action": "open"}
    response = client.post(f"/api/buckets/{quote(name, safe='')}/links/0/open", json=body)

    assert (response.status_code, response.json()) == (200, {"opened": str(document)})
    assert opened == [("open", str(document.resolve()))]
    assert client.get("/api/buckets").json()["buckets"][0]["name"] == name


def test_patching_a_bucket_with_an_old_version_is_409(client: TestClient, data: Path, git: Git) -> None:
    """A ``buckets.yml`` changed after the page read it is not overwritten."""
    bucket_links(client, "案件X", [{"url": "https://a"}])
    old = client.get("/api/buckets").json()["version"]
    bucket_links(client, "案件Y", [{"url": "https://b"}])
    count = commit_count(git, data)

    status, body = bucket_links(client, "案件X", [], version=old)

    assert status == 409
    assert body["error"].startswith("buckets.yml は画面を読み込んだ後に変わりました")
    assert commit_count(git, data) == count


@pytest.mark.parametrize(
    ("name", "links", "message"),
    [("a,b", [], "バケットに「,」は入れられません: a,b"),
     ("None", [], "バケットを「None」にはできません: None"),
     ("案件X", [{"url": "relative"}], "リンクは http(s):// の URL か絶対パスにしてください: relative")],
    ids=["name", "none", "link"],
)  # fmt: skip
def test_patching_a_bucket_with_an_invalid_name_or_link_is_400(
    client: TestClient, data: Path, name: str, links: list, message: str
) -> None:
    """A name or link the data layer refuses is 400 with its message, and nothing is created."""
    assert bucket_links(client, name, links, version="none") == (400, {"error": message})
    assert not data.exists()


@pytest.mark.parametrize(
    "body",
    [{"links": []}, {"version": "none"}, {"version": "none", "links": None},
     {"version": "none", "links": [{"title": "a"}]}, {"version": "none", "links": [], "x": 1}],
    ids=["no-version", "no-links", "null-links", "no-url", "unknown-key"],
)  # fmt: skip
def test_patching_a_bucket_with_a_malformed_body_is_422(client: TestClient, data: Path, body: dict) -> None:
    """A body without ``version`` or ``links``, with null ``links``, or with a bad key is 422."""
    assert client.patch("/api/buckets/a", json=body).status_code == 422
    assert not data.exists()


def test_opening_a_bucket_link_checks_the_version_the_index_and_programs(
    client: TestClient, tmp_path: Path, opened: list[tuple[str, str]]
) -> None:
    """A bucket's links open as a label's do: ``folder`` reveals, a program is refused, an old version is 409."""
    document, program = tmp_path / "見積.xlsx", tmp_path / "setup.exe"
    document.write_bytes(b"")
    program.write_bytes(b"")
    bucket_links(client, "案件X", [{"url": str(document)}, {"url": str(program)}, {"url": "https://a"}])
    version = client.get("/api/buckets").json()["version"]

    def open_link(index: int, action: str, at: str = version) -> tuple[int, dict]:
        body = {"version": at, "action": action}
        response = client.post(f"/api/buckets/{quote('案件X', safe='')}/links/{index}/open", json=body)
        return response.status_code, response.json()

    assert open_link(0, "folder") == (200, {"opened": str(document)})
    assert open_link(0, "open") == (200, {"opened": str(document)})
    assert open_link(1, "open") == (400, {"error": f"実行ファイルは開けません: {program}"})
    assert open_link(2, "open") == (400, {"error": "ウェブのリンクはブラウザで開いてください"})
    assert open_link(3, "open") == (400, {"error": "リンク 3 がありません"})
    assert open_link(-1, "open") == (400, {"error": "リンク -1 がありません"})
    assert open_link(0, "open", "old")[0] == 409
    assert opened == [("reveal", str(document.resolve())), ("open", str(document.resolve()))]


def test_opening_a_link_of_a_bucket_without_links_is_400(client: TestClient) -> None:
    """A bucket with no links (or no such bucket) has no link 0."""
    response = client.post("/api/buckets/a/links/0/open", json={"version": "none", "action": "open"})

    assert (response.status_code, response.json()) == (400, {"error": "リンク 0 がありません"})


def test_the_buckets_with_a_broken_buckets_yml_are_400(client: TestClient, data: Path) -> None:
    """A ``buckets.yml`` that cannot be read makes the buckets 400, naming it."""
    data.mkdir()
    (data / "buckets.yml").write_text("- a\n", encoding="utf-8")

    response = client.get("/api/buckets")

    assert (response.status_code, response.json()) == (400, {"error": "buckets.yml: バケットの名前とその項目の組ではありません"})


def test_renaming_a_bucket_with_links_moves_them_in_the_answer(client: TestClient, data: Path) -> None:
    """``POST /api/buckets/{name}/rename`` moves the links of ``buckets.yml``, and its answer has them."""
    add(client, "a", bucket="案件X")
    bucket_links(client, "案件X", [{"url": "https://a"}])

    response = client.post("/api/buckets/案件X/rename", json={"name": "案件Z"})

    links = [{"url": "https://a", "title": None}]
    assert response.json() == {"bucket": {"name": "案件Z", "count": 1, "note_count": 0, "links": links}, "tasks": [1], "notes": []}
    assert "案件X" not in (data / "buckets.yml").read_text(encoding="utf-8")


@pytest.fixture
def buckets(client: TestClient) -> None:
    """Make task 1 in 案件X, a closed task 2 in 案件X, and task 3 in 案件Y."""
    add(client, "a", bucket="案件X")
    add(client, "b", bucket="案件X")
    add(client, "c", bucket="案件Y")
    client.post("/api/tasks/2/close", json={"version": version_of(client, 2)})


@pytest.mark.usefixtures("buckets")
def test_renaming_a_bucket_answers_as_wq_bucket_rename_json(client: TestClient, data: Path, git: Git) -> None:
    """``POST /api/buckets/{name}/rename`` renames on every task, answering the bucket and the tasks."""
    response = client.post("/api/buckets/案件X/rename", json={"name": " 案件Z "})

    assert (response.status_code, response.json()) == (200, {"bucket": {"name": "案件Z", "count": 2, "note_count": 0, "links": []}, "tasks": [1, 2], "notes": []})
    assert [read_task(data, task_id).bucket for task_id in (1, 2, 3)] == ["案件Z", "案件Z", "案件Y"]
    assert git(data, "log", "-1", "--format=%s") == "bucket rename 案件X → 案件Z\n"


@pytest.mark.usefixtures("buckets")
def test_renaming_a_bucket_to_an_existing_name_needs_merge(client: TestClient, data: Path, git: Git) -> None:
    """A name a task has is 400 without ``merge``; with it, the two become one."""
    count = commit_count(git, data)

    refused = client.post("/api/buckets/案件X/rename", json={"name": "案件Y", "merge": False})

    assert (refused.status_code, refused.json()) == (400, {"error": "バケット 案件Y はもうあります"})
    assert commit_count(git, data) == count

    merged = client.post("/api/buckets/案件X/rename", json={"name": "案件Y", "merge": True})

    assert (merged.status_code, merged.json()) == (200, {"bucket": {"name": "案件Y", "count": 3, "note_count": 0, "links": []}, "tasks": [1, 2], "notes": []})
    assert git(data, "log", "-1", "--format=%s") == "bucket merge 案件X → 案件Y\n"


@pytest.mark.usefixtures("buckets")
@pytest.mark.parametrize(
    ("path", "name", "message"),
    [("/api/buckets/無い/rename", "案件Z", "バケット 無い がありません"),
     ("/api/buckets/案件X/rename", "None", "バケットを「None」にはできません: None"),
     ("/api/buckets/%20/rename", "案件Z", "バケットが空です")],
    ids=["missing", "invalid-new", "empty-old"],
)  # fmt: skip
def test_renaming_a_missing_bucket_or_to_an_invalid_name_is_400(
    client: TestClient, data: Path, git: Git, path: str, name: str, message: str
) -> None:
    """A bucket no task has, or an invalid name, is 400 and writes nothing."""
    count = commit_count(git, data)

    response = client.post(path, json={"name": name})

    assert (response.status_code, response.json()) == (400, {"error": message})
    assert commit_count(git, data) == count


@pytest.mark.parametrize("name", ["a/b", "a/rename", "50%"])
def test_a_bucket_name_with_url_characters_is_renamed(client: TestClient, data: Path, name: str) -> None:
    """A name with ``/`` (even one that ends as the route does) or ``%``, percent-encoded, names the bucket."""
    add(client, "a", bucket=name)

    response = client.post(f"/api/buckets/{quote(name, safe='')}/rename", json={"name": f"{name}2"})

    assert (response.status_code, response.json()["tasks"]) == (200, [1])
    assert read_task(data, 1).bucket == f"{name}2"


@pytest.mark.parametrize("body", [{}, {"name": "b", "x": 1}, {"name": "b", "version": "none"}], ids=["no-name", "unknown-key", "version"])
def test_renaming_a_bucket_with_a_malformed_body_is_422(client: TestClient, data: Path, body: dict) -> None:
    """A body without ``name``, or with a key it does not take, is refused by FastAPI (422)."""
    add(client, "a", bucket="案件X")

    assert client.post("/api/buckets/案件X/rename", json=body).status_code == 422
    assert read_task(data, 1).bucket == "案件X"


def add_note_by_api(client: TestClient, **fields: object) -> dict:
    """Create a note through the API and return its JSON."""
    response = client.post("/api/notes", json=fields)
    assert response.status_code == 201, response.text
    return response.json()["note"]


def note_version(client: TestClient, note_id: int) -> str:
    """Return the version of a note's file as ``GET /api/notes/{id}`` gives it."""
    return client.get(f"/api/notes/{note_id}").json()["version"]


def test_adding_a_note_commits_it_and_answers_as_wq_note_add_json(
    client: TestClient, data: Path, now: datetime, git: Git
) -> None:
    """Every field may be left out: the title is the creation time; the answer is 201 with the note."""
    response = client.post("/api/notes", json={})

    assert (response.status_code, response.json()) == (
        201,
        {
            "note": {
                "id": 1, "title": "2026-11-24T09:10:00", "date": "2026-11-24", "people": [], "bucket": None,
                "labels": [], "tasks": [], "links": [], "archived": False, "created": now.isoformat(),
            }
        },
    )  # fmt: skip
    assert git(data, "log", "--format=%s") == "note add 1: 2026-11-24T09:10:00\n"


def test_a_note_has_its_body_version_html_and_tasks(client: TestClient, data: Path) -> None:
    """``GET /api/notes/{id}`` gives the note with its body, its version, its body's HTML, and its tasks."""
    add(client, "設計", status="doing")
    add(client, "消す")
    add_note_by_api(client, title="定例", date="2026-12-04", people=["佐藤"], bucket="案件X", labels=["設計"],
                    tasks=[1, 2], links=[{"url": "https://a", "title": "A"}], body="**太字**")  # fmt: skip
    (data / "tasks" / "2.md").unlink()

    response = client.get("/api/notes/1").json()

    assert response["note"] == {
        "id": 1, "title": "定例", "date": "2026-12-04", "people": ["佐藤"], "bucket": "案件X", "labels": ["設計"],
        "tasks": [1, 2], "links": [{"url": "https://a", "title": "A"}], "archived": False,
        "created": response["note"]["created"], "body": "**太字**",
    }  # fmt: skip
    assert (response["body"], response["version"]) == ("**太字**", file_version(data / "notes" / "1.md"))
    assert "<strong>太字</strong>" in response["body_html"]
    assert response["tasks"] == [{"id": 1, "title": "設計", "status": "doing"}, {"id": 2, "title": None, "status": None}]


def test_a_missing_note_is_400(client: TestClient, data: Path) -> None:
    """A note without a file is answered with 400 and nothing is created."""
    response = client.get("/api/notes/3")

    assert (response.status_code, response.json()) == (400, {"error": "メモ 3 がありません"})
    assert not data.exists()


def test_the_notes_are_narrowed_as_wq_note_list_json(client: TestClient) -> None:
    """``GET /api/notes`` takes the conditions of ``wq note list``, ``q`` for ``--search``, active by default."""
    add_note_by_api(client, title="a", date="2026-12-01", people=["佐藤"], bucket="案件X", labels=["設計"])
    add_note_by_api(client, title="b", date="2026-12-03", people=["佐藤", "鈴木"], labels=["設計", "API"])
    add_note_by_api(client, title="c", date="2026-12-02", body="API の命名")
    client.patch("/api/notes/3", json={"version": note_version(client, 3), "archived": True})

    def ids(query: str = "") -> list[int]:
        response = client.get(f"/api/notes{query}")
        assert response.status_code == 200, response.text
        return [note["id"] for note in response.json()["notes"]]

    assert ids() == [2, 1]
    assert ids("?state=all") == [2, 3, 1]
    assert ids("?state=archived") == [3]
    assert ids("?person=佐藤&person=鈴木") == [2]
    assert ids("?label=設計&label=API") == [2]
    assert ids("?bucket=None") == [2]
    assert ids("?bucket=案件X") == [1]
    assert ids("?q=api&state=all") == [3]
    shown = client.get("/api/notes/2").json()["note"]
    assert client.get("/api/notes").json()["notes"][0] == {key: value for key, value in shown.items() if key != "body"}


@pytest.mark.parametrize(
    ("query", "message"),
    [("?state=open", "状態は active, archived, all のどれかにしてください: open"), ("?person=%20", "人の名前が空です")],
)
def test_narrowing_the_notes_by_an_invalid_condition_is_400(client: TestClient, query: str, message: str) -> None:
    """An unknown state or an empty value is 400."""
    response = client.get(f"/api/notes{query}")

    assert (response.status_code, response.json()) == (400, {"error": message})


def test_adding_a_note_with_an_image_replaces_its_pending_reference(
    client: TestClient, data: Path, image_contents: dict[str, bytes]
) -> None:
    """The images the body refers to are saved and referred to as from ``notes/<ID>.md``."""
    add_note_by_api(client, body="![](pending-image:1)", images=[{"id": "1", "data": b64(image_contents["png"])}])

    body = client.get("/api/notes/1").json()["body"]

    assert body == "![](../images/20261124T091000.png)"
    assert (data / "images" / "20261124T091000.png").read_bytes() == image_contents["png"]


@pytest.mark.parametrize(
    ("body", "status", "error"),
    [
        ({"tasks": [9]}, 400, "タスク 9 がありません"),
        ({"people": ["a,b"]}, 400, "人の名前に「,」は入れられません: a,b"),
        ({"title": " "}, 400, "タイトルが空です"),
        ({"date": "2026-13-01"}, 422, None),
        ({"owner": "me"}, 422, None),
        ({"people": "佐藤"}, 422, None),
    ],
)
def test_adding_an_invalid_note_is_400_or_422(
    client: TestClient, data: Path, body: dict, status: int, error: str | None
) -> None:
    """A value against a rule is 400 with the message; a body of the wrong shape is 422; no note is written."""
    response = client.post("/api/notes", json=body)

    assert response.status_code == status
    if error is not None:
        assert response.json() == {"error": error}
    assert not (data / "notes").exists()


def test_patching_a_note_replaces_whole_lists_and_answers_the_changed_fields(
    client: TestClient, data: Path, git: Git, image_contents: dict[str, bytes]
) -> None:
    """Lists are replaced whole, ``bucket: null`` removes the bucket, and the images of the body are saved."""
    add(client, "a")
    add(client, "b")
    add_note_by_api(client, title="定例", people=["佐藤"], bucket="案件X", tasks=[1])
    count = commit_count(git, data)
    body = {
        "version": note_version(client, 1), "title": "新", "date": "2026-12-05", "people": ["鈴木", "佐藤"],
        "bucket": None, "labels": ["設計"], "tasks": [2], "links": [{"url": "https://a"}],
        "body": "![](pending-image:1)", "images": [{"id": "1", "data": b64(image_contents["png"])}], "archived": True,
    }  # fmt: skip

    response = client.patch("/api/notes/1", json=body)

    assert response.status_code == 200, response.text
    note = response.json()["note"]
    assert response.json()["changed"] == [
        "title", "date", "people", "bucket", "labels", "tasks", "links", "body", "archived",
    ]  # fmt: skip
    assert (note["people"], note["bucket"], note["tasks"], note["archived"]) == (["佐藤", "鈴木"], None, [2], True)
    assert client.get("/api/notes/1").json()["body"] == "![](../images/20261124T091000.png)"
    assert commit_count(git, data) == count + 1


def test_patching_a_note_with_nothing_changed_answers_no_changed_fields(client: TestClient, data: Path, git: Git) -> None:
    """The same values write and commit nothing."""
    add_note_by_api(client, title="定例", bucket="案件X")
    count = commit_count(git, data)

    response = client.patch("/api/notes/1", json={"version": note_version(client, 1), "title": "定例", "bucket": "案件X"})

    assert (response.status_code, response.json()["changed"]) == (200, [])
    assert commit_count(git, data) == count


@pytest.mark.parametrize(
    "body",
    [{}, {"version": "v", "people": None}, {"version": "v", "archived": None}, {"version": "v", "owner": "me"}],
)
def test_patching_a_note_with_a_malformed_body_is_422(client: TestClient, body: dict) -> None:
    """No version, a null where it is not allowed, or an unknown key is 422."""
    add_note_by_api(client)

    assert client.patch("/api/notes/1", json=body).status_code == 422


def test_patching_or_deleting_a_note_changed_after_reading_is_409(client: TestClient, data: Path) -> None:
    """A version read before another writer changed the note is answered with 409 and writes nothing."""
    add_note_by_api(client, title="定例")
    read = note_version(client, 1)
    client.patch("/api/notes/1", json={"version": read, "title": "別の画面"})

    patched = client.patch("/api/notes/1", json={"version": read, "title": "古い画面"})
    deleted = client.post("/api/notes/1/delete", json={"version": read})

    assert (patched.status_code, deleted.status_code) == (409, 409)
    assert "notes/1.md は画面を読み込んだ後に変わりました" in patched.json()["error"]
    assert client.get("/api/notes/1").json()["note"]["title"] == "別の画面"


def test_deleting_a_note_answers_its_id(client: TestClient, data: Path, git: Git) -> None:
    """``POST /api/notes/{id}/delete`` deletes the file in one commit and answers as ``wq note delete --json``."""
    add_note_by_api(client, title="定例")

    response = client.post("/api/notes/1/delete", json={"version": note_version(client, 1)})

    assert (response.status_code, response.json()) == (200, {"id": 1})
    assert not (data / "notes" / "1.md").exists()
    assert git(data, "log", "-1", "--format=%s") == "note delete 1: 定例\n"
    assert client.post("/api/notes/1/delete", json={"version": "none"}).json() == {"error": "メモ 1 がありません"}


def test_opening_a_note_link_checks_the_version_and_the_index(
    client: TestClient, tmp_path: Path, opened: list[tuple[str, str]]
) -> None:
    """A note's links open as a task's do; an old version is 409 and a missing index 400."""
    document = tmp_path / "議事録.docx"
    document.write_bytes(b"")
    add_note_by_api(client, links=[{"url": str(document)}, {"url": "https://a"}])
    version = note_version(client, 1)

    def open_link(index: int, action: str, at: str = version) -> tuple[int, dict]:
        response = client.post(f"/api/notes/1/links/{index}/open", json={"version": at, "action": action})
        return response.status_code, response.json()

    assert open_link(0, "folder") == (200, {"opened": str(document)})
    assert open_link(1, "open") == (400, {"error": "ウェブのリンクはブラウザで開いてください"})
    assert open_link(2, "open") == (400, {"error": "リンク 2 がありません"})
    assert open_link(0, "open", "old")[0] == 409
    assert opened == [("reveal", str(document.resolve()))]


def test_a_task_has_the_notes_related_to_it(client: TestClient) -> None:
    """``GET /api/tasks/{id}`` adds the notes as ``wq show --json``, archived ones too; the task's JSON is unchanged."""
    add(client, "設計")
    add_note_by_api(client, title="定例", date="2026-12-01", tasks=[1])
    add_note_by_api(client, title="メール", date="2026-12-04", tasks=[1])
    client.patch("/api/notes/1", json={"version": note_version(client, 1), "archived": True})

    response = client.get("/api/tasks/1").json()

    assert response["notes"] == [
        {"id": 2, "title": "メール", "date": "2026-12-04", "archived": False},
        {"id": 1, "title": "定例", "date": "2026-12-01", "archived": True},
    ]
    assert "notes" not in response["task"]
    assert "notes" not in client.get("/api/queue").json()["tasks"][0]


def test_adding_a_task_from_a_note_adds_it_to_the_note(client: TestClient, data: Path, git: Git) -> None:
    """``note`` names the note in the history and adds the task to its tasks, in one commit; nothing is taken over."""
    add_note_by_api(client, title="定例", bucket="案件X", labels=["設計"])
    count = commit_count(git, data)

    created = add(client, "宿題", note=1)

    task = client.get(f"/api/tasks/{created}").json()["task"]
    assert task["markdown"].endswith("作成（メモ 1 をもとに）")
    assert (task["bucket"], task["labels"]) == (None, [])
    assert client.get("/api/notes/1").json()["note"]["tasks"] == [created]
    assert commit_count(git, data) == count + 1


@pytest.mark.parametrize(
    ("fields", "error"),
    [({"based_on": 1, "note": 1}, "based_on と note は一緒に使えません"), ({"note": 4}, "メモ 4 がありません")],
)
def test_adding_a_task_from_a_note_wrongly_is_400(client: TestClient, data: Path, fields: dict, error: str) -> None:
    """``based_on`` with ``note``, or a missing note, is 400 and writes no task."""
    response = client.post("/api/tasks", json={"title": "t", "kind": "manage", **fields})

    assert (response.status_code, response.json()) == (400, {"error": error})
    assert not (data / "tasks").exists()


def test_labels_and_buckets_count_the_notes_and_their_writes_answer_the_notes(client: TestClient) -> None:
    """Names only notes have are labels and buckets; rename and delete answer the notes changed."""
    add(client, "t", labels=["設計"], bucket="案件X")
    add_note_by_api(client, labels=["会議"], bucket="案件Y")
    version = client.get("/api/labels").json()["version"]

    assert client.get("/api/labels").json()["labels"] == [
        {"name": "会議", "count": 0, "note_count": 1, "links": [], "color": None},
        {"name": "設計", "count": 1, "note_count": 0, "links": [], "color": None},
    ]
    assert client.get("/api/buckets").json()["buckets"][1] == {"name": "案件Y", "count": 0, "note_count": 1, "links": []}
    renamed = client.post("/api/labels/会議/rename", json={"version": version, "name": "定例"}).json()
    assert (renamed["label"]["note_count"], renamed["tasks"], renamed["notes"]) == (1, [], [1])
    deleted = client.post("/api/labels/定例/delete", json={"version": version}).json()
    assert deleted == {"name": "定例", "tasks": [], "notes": [1]}
    bucket = client.post("/api/buckets/案件Y/rename", json={"name": "案件X", "merge": True}).json()
    assert bucket == {"bucket": {"name": "案件X", "count": 1, "note_count": 1, "links": []}, "tasks": [], "notes": [1]}
