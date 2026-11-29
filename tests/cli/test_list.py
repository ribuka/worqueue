"""Tests of ``wq list``."""

import json
from collections.abc import Callable
from datetime import datetime
from pathlib import Path

import pytest


@pytest.fixture
def three_tasks(wq: Callable, data: Path) -> None:
    """Create three tasks and mark the second ``done`` by hand, leaving it in queue.md."""
    wq("add", "リリースの判断", "--kind", "manage", "--status", "doing", "--due", "2026-11-24")
    wq("add", "終わった仕事", "--kind", "implement")
    wq("add", "API の設計をレビューする", "--kind", "manage", "--assignee", "佐藤", "--status", "waiting",
       "--due", "2026-11-27", "--depends-on", "1")  # fmt: skip
    path = data / "tasks" / "2.md"
    path.write_text(path.read_text(encoding="utf-8").replace("status: todo", "status: done"), encoding="utf-8")


def test_list_prints_the_queue_as_an_aligned_table(wq: Callable, three_tasks: None) -> None:
    """``wq list`` prints the queue as an aligned table."""
    result = wq("list")

    assert result.code == 0
    assert result.out == (
        "#  ID  STATUS   KIND    ASSIGNEE  DUE         LABELS  TITLE\n"
        "1  1   doing    manage  me        2026-11-24  -       リリースの判断\n"
        "2  3   waiting  manage  佐藤      2026-11-27  -       API の設計をレビューする\n"
    )


def test_list_json_prints_the_shown_tasks(wq: Callable, three_tasks: None, now: datetime) -> None:
    """``wq list --json`` prints the shown tasks."""
    result = wq("list", "--json")

    assert result.code == 0
    assert json.loads(result.out) == {
        "tasks": [
            {
                "id": 1,
                "position": 1,
                "title": "リリースの判断",
                "status": "doing",
                "kind": "manage",
                "assignee": "me",
                "due": "2026-11-24",
                "depends_on": [],
                "labels": [],
                "created": now.isoformat(),
            },
            {
                "id": 3,
                "position": 2,
                "title": "API の設計をレビューする",
                "status": "waiting",
                "kind": "manage",
                "assignee": "佐藤",
                "due": "2026-11-27",
                "depends_on": [1],
                "labels": [],
                "created": now.isoformat(),
            },
        ]
    }


def test_list_does_not_write(wq: Callable, three_tasks: None, data: Path, git: Callable[..., str]) -> None:
    """``wq list`` does not write."""
    before = git(data, "status", "--porcelain")

    wq("list")

    assert git(data, "status", "--porcelain") == before
    assert git(data, "rev-list", "--count", "HEAD") == "3\n"


@pytest.mark.parametrize("args", [[], ["--json"]])
def test_list_without_data_is_empty_and_creates_nothing(wq: Callable, data: Path, args: list[str]) -> None:
    """``wq list`` without data is empty and creates nothing."""
    result = wq("list", *args)

    assert result.code == 0
    assert result.out == ("キューは空です\n" if not args else '{\n  "tasks": []\n}\n')
    assert not data.exists()


@pytest.mark.parametrize(
    ("old", "new"),
    [("---\ntitle:", "title:"), ("due: 2026-11-27", "due: 2026-11-31")],
    ids=["no-front-matter", "impossible-date"],
)
def test_list_reports_a_broken_task_file(wq: Callable, three_tasks: None, data: Path, old: str, new: str) -> None:
    """``wq list`` reports a broken task file as a JSON error naming the file."""
    path = data / "tasks" / "3.md"
    path.write_text(path.read_text(encoding="utf-8").replace(old, new, 1), encoding="utf-8")

    result = wq("list", "--json")

    assert result.code == 1
    assert "tasks/3.md" in json.loads(result.err)["error"]


def test_list_reports_a_bad_queue_line(wq: Callable, three_tasks: None, data: Path) -> None:
    """``wq list`` reports a bad queue line."""
    queue = data / "queue.md"
    queue.write_text(queue.read_text(encoding="utf-8") + "* 4\n", encoding="utf-8")

    result = wq("list")

    assert result.code == 1
    assert "queue.md の 6 行目" in result.err


def test_list_reports_a_queued_task_without_a_file(wq: Callable, three_tasks: None, data: Path) -> None:
    """``wq list`` reports a queued task without a file."""
    (data / "tasks" / "3.md").unlink()

    result = wq("list")

    assert result.code == 1
    assert "タスク 3" in result.err


@pytest.fixture
def labeled_tasks(wq: Callable) -> None:
    """Create four tasks in the queue with labels, assignees, kinds, and statuses, and one done task."""
    wq("add", "リリースの判断", "--kind", "manage", "--status", "doing", "--label", "バグ", "--label", "急ぎ")
    wq("add", "API の設計", "--kind", "manage", "--assignee", "佐藤", "--status", "waiting", "--label", "バグ")
    wq("add", "Api のテスト", "--kind", "implement", "--label", "急ぎ")
    wq("add", "終わったバグ", "--kind", "manage", "--label", "バグ")
    wq("done", "4")
    wq("add", "ログを読む", "--kind", "implement", "--assignee", "佐藤")


@pytest.mark.parametrize(
    ("args", "expected"),
    [
        (["--label", "バグ"], [(1, 1), (2, 2)]),
        (["--label", "バグ", "--label", " 急ぎ "], [(1, 1)]),
        (["--label", "Bug"], []),
        (["--assignee", " 佐藤 "], [(2, 2), (4, 5)]),
        (["--kind", "implement"], [(3, 3), (4, 5)]),
        (["--status", "todo"], [(3, 3), (4, 5)]),
        (["--search", "  api "], [(2, 2), (3, 3)]),
        (["--kind", "manage", "--assignee", "佐藤", "--label", "バグ"], [(2, 2)]),
    ],
    ids=["label", "all-labels", "label-case", "assignee", "kind", "status", "search", "and"],
)
def test_list_narrows_the_queue_and_keeps_the_positions(
    wq: Callable, labeled_tasks: None, args: list[str], expected: list[tuple[int, int]]
) -> None:
    """The conditions all apply, ``done`` tasks stay out, and positions are those of the whole queue."""
    result = wq("list", *args, "--json")

    assert result.code == 0
    assert [(task["position"], task["id"]) for task in json.loads(result.out)["tasks"]] == expected


def test_list_prints_the_labels_of_the_narrowed_queue(wq: Callable, labeled_tasks: None) -> None:
    """The table has the labels joined by commas, or ``-``, before the title."""
    result = wq("list", "--assignee", "佐藤")

    assert result.code == 0
    assert result.out == (
        "#  ID  STATUS   KIND       ASSIGNEE  DUE  LABELS  TITLE\n"
        "2  2   waiting  manage     佐藤      -    バグ    API の設計\n"
        "4  5   todo     implement  佐藤      -    -       ログを読む\n"
    )
    assert wq("list", "--label", "急ぎ").out.splitlines()[1:] == [
        "1  1   doing   manage     me        -    バグ, 急ぎ  リリースの判断",
        "3  3   todo    implement  me        -    急ぎ        Api のテスト",
    ]


def test_list_says_when_no_task_matches(wq: Callable, labeled_tasks: None) -> None:
    """A queue with tasks but none matching has its own message, and an empty list in JSON."""
    assert wq("list", "--label", "無い").out == "条件に合うタスクはありません\n"
    assert json.loads(wq("list", "--label", "無い", "--json").out) == {"tasks": []}


def test_list_of_an_empty_queue_with_a_condition_says_the_queue_is_empty(wq: Callable) -> None:
    """An empty queue is reported as empty whatever the condition."""
    assert wq("list", "--label", "バグ").out == "キューは空です\n"


@pytest.mark.parametrize(
    ("args", "message"),
    [(["--label", " "], "ラベルが空です"), (["--assignee", ""], "担当が空です"), (["--search", " "], "検索の文字が空です")],
    ids=["label", "assignee", "search"],
)
def test_list_rejects_an_empty_condition(wq: Callable, labeled_tasks: None, args: list[str], message: str) -> None:
    """An empty label, assignee, or search text is exit code 1."""
    result = wq("list", *args)

    assert (result.code, result.out, result.err) == (1, "", f"{message}\n")


@pytest.mark.parametrize("args", [["--kind", "other"], ["--status", "done"]], ids=["kind", "status"])
def test_list_rejects_a_kind_or_status_out_of_its_values(wq: Callable, args: list[str]) -> None:
    """A kind or status that is not one of the values (``done`` included) is an argument error."""
    assert wq("list", *args).code == 2
