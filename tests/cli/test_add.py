"""Tests of ``wq add``."""

import json
from collections.abc import Callable
from datetime import datetime
from pathlib import Path

import pytest

Git = Callable[..., str]


def test_add_writes_the_task_queue_and_next_id_in_one_commit(
    wq: Callable, data: Path, now: datetime, git: Git
) -> None:
    """``wq add`` writes the task file, queue.md, and next_id in one commit."""
    result = wq(
        "add", "API の設計をレビューする", "--kind", "manage", "--assignee", "佐藤", "--due", "2026-11-27",
        "--body", "命名をそろえる",
    )  # fmt: skip

    assert result.code == 0
    assert result.out == "追加しました: 1 API の設計をレビューする（キューの 1 番目）\n"
    assert (data / "tasks" / "1.md").read_bytes().decode("utf-8") == (
        "---\n"
        "title: API の設計をレビューする\n"
        "status: todo\n"
        "kind: manage\n"
        "assignee: 佐藤\n"
        "due: 2026-11-27\n"
        "depends_on: []\n"
        "labels: []\n"
        "links: []\n"
        f"created: '{now.isoformat()}'\n"
        "---\n"
        "\n"
        "命名をそろえる\n"
        "\n"
        "## 履歴\n"
        "\n"
        f"- {now.strftime('%Y-%m-%d %H:%M')} 作成\n"
    )
    assert (data / "queue.md").read_bytes() == b"# Queue\n\n- 1\n"
    assert (data / "next_id").read_bytes() == b"2\n"
    assert git(data, "log", "--format=%s") == "add 1: API の設計をレビューする\n"


def test_add_json_prints_the_task(wq: Callable, now: datetime) -> None:
    """``wq add --json`` prints the task."""
    wq("add", "仕様を書く", "--kind", "implement")

    result = wq(
        "add", "API の設計をレビューする", "--kind", "manage", "--status", "waiting", "--depends-on", "1",
        "--depends-on", "1", "--json",
    )  # fmt: skip

    assert result.code == 0
    assert json.loads(result.out) == {
        "task": {
            "id": 2,
            "position": 2,
            "title": "API の設計をレビューする",
            "status": "waiting",
            "kind": "manage",
            "assignee": "me",
            "due": None,
            "depends_on": [1],
            "labels": [],
            "links": [],
            "created": now.isoformat(),
        }
    }


@pytest.mark.parametrize(
    "args",
    [
        ["--kind", "other"],
        [],
        ["--kind", "manage", "--status", "done"],
        ["--kind", "manage", "--status", "canceled"],
        ["--kind", "manage", "--due", "2026-11-31"],
        ["--kind", "manage", "--due", "2026-1-5"],
        ["--kind", "manage", "--depends-on", "x"],
    ],
)
def test_add_rejects_bad_arguments_with_exit_code_2(wq: Callable, data: Path, args: list[str]) -> None:
    """``wq add`` rejects bad arguments with exit code 2."""
    result = wq("add", "タスク", *args)

    assert result.code == 2
    assert result.err
    assert not data.exists()


def test_add_reports_a_missing_dependency(wq: Callable) -> None:
    """``wq add`` reports a missing dependency."""
    result = wq("add", "タスク", "--kind", "manage", "--depends-on", "99")

    assert (result.code, result.out, result.err) == (1, "", "タスク 99 がありません\n")


def test_add_json_reports_an_error_as_json(wq: Callable) -> None:
    """``wq add --json`` reports an error as json."""
    result = wq("add", "タスク", "--kind", "manage", "--depends-on", "99", "--json")

    assert result.code == 1
    assert result.out == ""
    assert json.loads(result.err) == {"error": "タスク 99 がありません"}


@pytest.mark.parametrize(("title", "message"), [(" ", "タイトルが空です"), ("a\nb", "タイトルに改行")])
def test_add_rejects_a_bad_title_with_exit_code_1(wq: Callable, data: Path, title: str, message: str) -> None:
    """``wq add`` rejects a bad title with exit code 1."""
    result = wq("add", title, "--kind", "manage")

    assert result.code == 1
    assert message in result.err
    assert not data.exists()


def test_add_label_keeps_the_order_and_the_first_of_duplicates(wq: Callable, data: Path) -> None:
    """``--label`` is stripped, kept in the given order, and given twice kept once."""
    result = wq("add", "a", "--kind", "manage", "--label", " バグ ", "--label", "調査", "--label", "バグ", "--json")

    assert result.code == 0
    assert json.loads(result.out)["task"]["labels"] == ["バグ", "調査"]
    assert "\ndepends_on: []\nlabels: [バグ, 調査]\nlinks: []\ncreated: " in (data / "tasks" / "1.md").read_text(encoding="utf-8")


def test_add_link_takes_a_location_and_an_optional_name(wq: Callable, data: Path) -> None:
    """``--link`` takes a location and a name or not, in the given order, a repeated location kept once."""
    result = wq(
        "add", "t", "--kind", "implement", "--link", "https://a", "設計書", "--link", r"C:\x", "--link", "https://a", "b",
        "--json",
    )  # fmt: skip

    assert result.code == 0
    assert json.loads(result.out)["task"]["links"] == [
        {"url": "https://a", "title": "設計書"},
        {"url": r"C:\x", "title": None},
    ]
    text = (data / "tasks" / "1.md").read_text(encoding="utf-8")
    assert "\nlinks:\n- {url: 'https://a', title: 設計書}\n- {url: 'C:\\x'}\ncreated: " in text


def test_add_link_with_three_values_is_a_usage_error(wq: Callable, data: Path) -> None:
    """``--link`` takes one or two values."""
    result = wq("add", "t", "--kind", "implement", "--link", "https://a", "b", "c")

    assert result.code == 2
    assert "--link は <場所> [<表示名>] にしてください" in result.err
    assert not data.exists()


def test_add_rejects_an_invalid_link_without_writing(wq: Callable, data: Path) -> None:
    """A link that is neither a web URL nor an absolute path is exit code 1, and nothing is created."""
    result = wq("add", "t", "--kind", "implement", "--link", r"relative\path")

    assert (result.code, result.out) == (1, "")
    assert result.err == "リンクは http(s):// の URL か絶対パスにしてください: relative\\path\n"
    assert not data.exists()


@pytest.mark.parametrize(
    ("label", "message"),
    [(" ", "ラベルが空です"), ("a\nb", "ラベルに改行は入れられません"), ("a,b", "ラベルに「,」は入れられません: a,b")],
    ids=["empty", "newline", "comma"],
)
def test_add_rejects_an_invalid_label_without_writing(wq: Callable, data: Path, label: str, message: str) -> None:
    """An invalid label is exit code 1, and nothing is created."""
    result = wq("add", "a", "--kind", "manage", "--label", "バグ", "--label", label)

    assert (result.code, result.out, result.err) == (1, "", f"{message}\n")
    assert not data.exists()
