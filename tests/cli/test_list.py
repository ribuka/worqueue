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
        "#  ID  STATUS   KIND    ASSIGNEE  BUCKET  DUE         LABELS  TITLE\n"
        "1  1   doing    manage  me        -       2026-11-24  -       リリースの判断\n"
        "2  3   waiting  manage  佐藤      -       2026-11-27  -       API の設計をレビューする\n"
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
                "bucket": None,
                "due": "2026-11-24",
                "depends_on": [],
                "labels": [],
                "links": [],
                "created": now.isoformat(),
            },
            {
                "id": 3,
                "position": 2,
                "title": "API の設計をレビューする",
                "status": "waiting",
                "kind": "manage",
                "assignee": "佐藤",
                "bucket": None,
                "due": "2026-11-27",
                "depends_on": [1],
                "labels": [],
                "links": [],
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
    wq("close", "4")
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
    """The conditions all apply, closed tasks stay out, and positions are those of the whole queue."""
    result = wq("list", *args, "--json")

    assert result.code == 0
    assert [(task["position"], task["id"]) for task in json.loads(result.out)["tasks"]] == expected


def test_list_prints_the_labels_of_the_narrowed_queue(wq: Callable, labeled_tasks: None) -> None:
    """The table has the labels joined by commas, or ``-``, before the title."""
    result = wq("list", "--assignee", "佐藤")

    assert result.code == 0
    assert result.out == (
        "#  ID  STATUS   KIND       ASSIGNEE  BUCKET  DUE  LABELS  TITLE\n"
        "2  2   waiting  manage     佐藤      -       -    バグ    API の設計\n"
        "4  5   todo     implement  佐藤      -       -    -       ログを読む\n"
    )
    assert wq("list", "--label", "急ぎ").out.splitlines()[1:] == [
        "1  1   doing   manage     me        -       -    バグ, 急ぎ  リリースの判断",
        "3  3   todo    implement  me        -       -    急ぎ        Api のテスト",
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


@pytest.mark.parametrize(
    "args", [["--kind", "other"], ["--status", "closed"], ["--state", "done"]], ids=["kind", "status", "state"]
)
def test_list_rejects_a_kind_status_or_state_out_of_its_values(wq: Callable, args: list[str]) -> None:
    """A kind, status, or state that is not one of the values is an argument error."""
    assert wq("list", *args).code == 2


@pytest.fixture
def bucket_tasks(wq: Callable) -> None:
    """Create four open tasks (1 and 2 in 案件X, 3 without a bucket, 4 in 案件Y) and two closed (5 in 案件X, 6 without)."""
    wq("add", "リリースの判断", "--kind", "manage", "--assignee", "佐藤", "--bucket", "案件X")
    wq("add", "仕様を書く", "--kind", "implement", "--bucket", "案件X")
    wq("add", "調べる", "--kind", "implement")
    wq("add", "見積もる", "--kind", "manage", "--bucket", "案件Y")
    wq("add", "終わった仕事", "--kind", "manage", "--bucket", "案件X")
    wq("add", "やめた仕事", "--kind", "manage")
    wq("close", "5")
    wq("close", "6", "--as", "canceled")


@pytest.mark.parametrize(
    ("args", "expected"),
    [
        (["--bucket", " 案件X "], [1, 2]),
        (["--bucket", "None"], [3]),
        (["--bucket", "none"], []),
        (["--bucket", "案件X", "--assignee", "佐藤"], [1]),
        (["--bucket", "案件Y", "--bucket", "案件X"], [1, 2]),
        (["--state", "closed", "--bucket", "案件X"], [5]),
        (["--state", "closed", "--bucket", "None"], [6]),
        (["--state", "closed", "--bucket", "None", "--kind", "implement"], []),
    ],
    ids=["name", "no-bucket", "lowercase-none", "and", "last-one", "closed-name", "closed-no-bucket", "closed-and"],
)
def test_list_narrows_by_the_bucket(wq: Callable, bucket_tasks: None, args: list[str], expected: list[int]) -> None:
    """``--bucket`` matches the name exactly, ``None`` the tasks without a bucket, open or closed, with the other conditions."""
    result = wq("list", *args, "--json")

    assert result.code == 0
    assert [task["id"] for task in json.loads(result.out)["tasks"]] == expected


def test_list_prints_the_bucket_after_the_assignee(wq: Callable, bucket_tasks: None) -> None:
    """The table has the bucket, or ``-``, between the assignee and the due date."""
    assert wq("list", "--kind", "implement").out == (
        "#  ID  STATUS  KIND       ASSIGNEE  BUCKET  DUE  LABELS  TITLE\n"
        "2  2   todo    implement  me        案件X   -    -       仕様を書く\n"
        "3  3   todo    implement  me        -       -    -       調べる\n"
    )
    assert wq("list", "--state", "closed", "--bucket", "案件X").out.splitlines()[1:] == [
        "-  5   done    manage  me        案件X   -    -       終わった仕事",
    ]


def test_list_rejects_an_empty_bucket(wq: Callable, bucket_tasks: None) -> None:
    """A bucket that is empty after stripping is exit code 1."""
    result = wq("list", "--bucket", " ")

    assert (result.code, result.out, result.err) == (1, "", "バケットが空です\n")


@pytest.fixture
def closed_tasks(wq: Callable) -> None:
    """Create four tasks: 1 and 3 done, 2 canceled (labeled ``x``), and 4 left in the queue."""
    wq("add", "仕様を書く", "--kind", "implement", "--label", "x")
    wq("add", "旧 API の調査", "--kind", "manage", "--assignee", "佐藤", "--label", "x")
    wq("add", "見積もる", "--kind", "implement")
    wq("add", "まだの仕事", "--kind", "implement", "--label", "x")
    wq("close", "1")
    wq("close", "2", "--as", "canceled", "--reason", "不要")
    wq("close", "3")


def test_list_closed_prints_the_closed_tasks_the_largest_id_first(wq: Callable, closed_tasks: None) -> None:
    """``wq list --state closed`` prints every closed task, the largest ID first, without a position."""
    result = wq("list", "--state", "closed")

    assert result.code == 0
    assert result.out == (
        "#  ID  STATUS    KIND       ASSIGNEE  BUCKET  DUE  LABELS  TITLE\n"
        "-  3   done      implement  me        -       -    -       見積もる\n"
        "-  2   canceled  manage     佐藤      -       -    x       旧 API の調査\n"
        "-  1   done      implement  me        -       -    x       仕様を書く\n"
    )


@pytest.mark.parametrize(
    ("args", "expected"),
    [
        (["--state", "closed"], [3, 2, 1]),
        (["--status", "canceled"], [2]),
        (["--status", "done"], [3, 1]),
        (["--state", "closed", "--status", "done"], [3, 1]),
        (["--state", "closed", "--label", "x"], [2, 1]),
        (["--state", "closed", "--kind", "implement", "--label", "x"], [1]),
        (["--state", "closed", "--assignee", "佐藤"], [2]),
        (["--state", "closed", "--search", "api"], [2]),
        (["--label", "x"], [4]),
        (["--state", "open", "--status", "todo"], [4]),
    ],
    ids=[
        "closed",
        "status-canceled",
        "status-done",
        "closed-and-done",
        "closed-label",
        "closed-and",
        "closed-assignee",
        "closed-search",
        "open-by-default",
        "open-todo",
    ],
)
def test_list_narrows_by_state_and_the_conditions(
    wq: Callable, closed_tasks: None, args: list[str], expected: list[int]
) -> None:
    """``--state`` (or a closed ``--status``) picks the closed tasks, narrowed by every other condition."""
    result = wq("list", *args, "--json")

    assert result.code == 0
    tasks = json.loads(result.out)["tasks"]
    assert [task["id"] for task in tasks] == expected
    if expected != [4]:
        assert all(task["position"] is None for task in tasks)


@pytest.mark.parametrize(
    ("state", "status"),
    [("open", "done"), ("open", "canceled"), ("closed", "todo"), ("closed", "doing"), ("closed", "waiting")],
)
def test_list_rejects_a_state_that_does_not_fit_the_status(wq: Callable, state: str, status: str) -> None:
    """``--state`` and a ``--status`` of the other state is an argument error (exit code 2)."""
    result = wq("list", "--state", state, "--status", status)

    assert result.code == 2
    assert f"--state {state} と --status {status} は一緒に使えません" in result.err


def test_list_closed_says_when_there_is_no_closed_task(wq: Callable) -> None:
    """Without any closed task, ``--state closed`` says so whatever the condition."""
    wq("add", "まだの仕事", "--kind", "implement")

    assert wq("list", "--state", "closed").out == "閉じたタスクはありません\n"
    assert wq("list", "--status", "canceled", "--label", "x").out == "閉じたタスクはありません\n"
    assert json.loads(wq("list", "--state", "closed", "--json").out) == {"tasks": []}


def test_list_closed_says_when_no_closed_task_matches(wq: Callable, closed_tasks: None) -> None:
    """Closed tasks with none matching have the message of no match."""
    assert wq("list", "--state", "closed", "--label", "無い").out == "条件に合うタスクはありません\n"
    assert wq("list", "--status", "canceled", "--kind", "implement").out == "条件に合うタスクはありません\n"
