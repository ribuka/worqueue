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
        "bucket: null\n"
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
            "bucket": None,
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
    [(" ", "ラベルが空です"), ("a\nb", "ラベルに改行は入れられません"), ("a,b", "ラベルに「,」は入れられません: a,b"),
     (".", "ラベルを「.」や「..」だけにはできません: .")],
    ids=["empty", "newline", "comma", "dot"],
)  # fmt: skip
def test_add_rejects_an_invalid_label_without_writing(wq: Callable, data: Path, label: str, message: str) -> None:
    """An invalid label is exit code 1, and nothing is created."""
    result = wq("add", "a", "--kind", "manage", "--label", "バグ", "--label", label)

    assert (result.code, result.out, result.err) == (1, "", f"{message}\n")
    assert not data.exists()


@pytest.fixture
def source(wq: Callable) -> int:
    """Return task 1: doing, with a bucket, a due date, a dependency (2), labels, a link, and a body."""
    wq(
        "add", "月次の報告", "--kind", "manage", "--assignee", "佐藤", "--bucket", "案件X", "--due", "2026-11-30",
        "--label", "定型",
        "--label", "報告", "--link", "https://example.com/a", "手順", "--body", "1. 集計する\n2. 送る",
    )  # fmt: skip
    wq("add", "集計の仕組み", "--kind", "implement")
    wq("edit", "1", "--add-depends-on", "2", "--status", "doing")
    return 1


def test_add_from_takes_over_every_field_but_the_status(wq: Callable, data: Path, now: datetime, source: int) -> None:
    """``wq add --from`` copies the fields and body, starts as todo, and leaves the source as it was."""
    before = (data / "tasks" / "1.md").read_bytes()

    result = wq("add", "--from", str(source), "--json")

    assert result.code == 0
    task = json.loads(result.out)["task"]
    keys = ("id", "title", "status", "kind", "assignee", "bucket", "due", "depends_on", "labels")
    assert {key: task[key] for key in keys} == {
        "id": 3,
        "title": "月次の報告",
        "status": "todo",
        "kind": "manage",
        "assignee": "佐藤",
        "bucket": "案件X",
        "due": "2026-11-30",
        "depends_on": [2],
        "labels": ["定型", "報告"],
    }
    assert task["links"] == [{"url": "https://example.com/a", "title": "手順"}]
    text = (data / "tasks" / "3.md").read_text(encoding="utf-8")
    assert text.endswith(
        f"---\n\n1. 集計する\n2. 送る\n\n## 履歴\n\n- {now.strftime('%Y-%m-%d %H:%M')} 作成（1 をもとに）\n"
    )
    assert (data / "tasks" / "1.md").read_bytes() == before


def test_add_from_replaces_the_fields_given(wq: Callable, source: int) -> None:
    """A title or option given replaces the source's value; a repeated option replaces the whole list."""
    result = wq("add", "新しい", "--from", str(source), "--label", "x", "--no-due", "--assignee", "me", "--json")

    assert result.code == 0
    task = json.loads(result.out)["task"]
    assert (task["title"], task["labels"], task["due"], task["assignee"]) == ("新しい", ["x"], None, "me")
    assert (task["depends_on"], task["kind"], task["bucket"]) == ([2], "manage", "案件X")


@pytest.mark.parametrize(
    ("args", "bucket"), [(["--bucket", " 案件Y "], "案件Y"), (["--no-bucket"], None)], ids=["bucket", "no-bucket"]
)
def test_add_from_replaces_or_drops_the_bucket(wq: Callable, source: int, args: list[str], bucket: str | None) -> None:
    """``--bucket`` replaces the source's bucket, and ``--no-bucket`` does not take it over."""
    result = wq("add", "--from", str(source), *args, "--json")

    assert (result.code, json.loads(result.out)["task"]["bucket"]) == (0, bucket)


def test_add_bucket_writes_the_bucket_stripped(wq: Callable, data: Path) -> None:
    """``wq add --bucket`` writes the name without surrounding whitespace; without it the bucket is null."""
    with_bucket = wq("add", "a", "--kind", "manage", "--bucket", " 案件X ", "--json")
    without = wq("add", "b", "--kind", "manage", "--json")

    assert json.loads(with_bucket.out)["task"]["bucket"] == "案件X"
    assert json.loads(without.out)["task"]["bucket"] is None
    assert "\nassignee: me\nbucket: 案件X\ndue: null\n" in (data / "tasks" / "1.md").read_text(encoding="utf-8")


@pytest.mark.parametrize(
    ("bucket", "message"),
    [(" ", "バケットが空です"), ("a,b", "バケットに「,」は入れられません: a,b"), ("None", "バケットを「None」にはできません: None")],
    ids=["empty", "comma", "none"],
)
def test_add_rejects_an_invalid_bucket_without_writing(wq: Callable, data: Path, bucket: str, message: str) -> None:
    """A bucket ``check_bucket`` refuses is exit code 1, and nothing is written."""
    result = wq("add", "a", "--kind", "manage", "--bucket", bucket)

    assert (result.code, result.out, result.err) == (1, "", f"{message}\n")
    assert not data.exists()


@pytest.mark.parametrize(
    ("args", "message"),
    [
        (["--kind", "implement"], "タイトルを指定してください"),
        (["t"], "--kind を指定してください"),
        (["t", "--no-due", "--kind", "implement"], "--no-due は --from と一緒に使ってください"),
        (["--from", "1", "--due", "2026-12-01", "--no-due"], "not allowed with argument"),
        (["t", "--no-bucket", "--kind", "implement"], "--no-bucket は --from か --note と一緒に使ってください"),
        (["--from", "1", "--bucket", "案件X", "--no-bucket"], "not allowed with argument"),
    ],
    ids=["no-title", "no-kind", "no-due-without-from", "due-and-no-due", "no-bucket-without-from",
         "bucket-and-no-bucket"],
)  # fmt: skip
def test_add_from_misuse_is_a_usage_error(wq: Callable, data: Path, args: list[str], message: str) -> None:
    """Without ``--from`` the title and kind are required and ``--no-bucket`` and ``--no-due`` are refused.

    ``--bucket`` excludes ``--no-bucket``, and ``--due`` excludes ``--no-due``.
    """
    result = wq("add", *args)

    assert result.code == 2
    assert message in result.err
    assert not data.exists()


def test_add_from_a_missing_task_is_exit_code_1(wq: Callable, data: Path) -> None:
    """``--from`` naming no task is exit code 1."""
    result = wq("add", "--from", "99")

    assert (result.code, result.out, result.err) == (1, "", "タスク 99 がありません\n")


@pytest.fixture
def note(wq: Callable) -> None:
    """Create note 1 in bucket 案件X with labels 設計 and API, related to no task yet."""
    wq("note", "add", "定例", "--bucket", "案件X", "--label", "設計", "--label", "API", "--link", "https://a")


def test_add_note_takes_over_the_bucket_and_labels_and_adds_the_task_to_the_note(
    wq: Callable, data: Path, now: datetime, git: Git, note: None
) -> None:
    """Only the bucket and the labels come from the note; the task and the note are written in one commit."""
    count = int(git(data, "rev-list", "--count", "HEAD"))

    result = wq("add", "宿題", "--kind", "implement", "--note", "1", "--json")

    task = json.loads(result.out)["task"]
    assert (result.code, task["bucket"], task["labels"], task["links"], task["title"]) == (
        0, "案件X", ["設計", "API"], [], "宿題",
    )  # fmt: skip
    assert json.loads(wq("note", "show", "1", "--json").out)["note"]["tasks"] == [1]
    assert json.loads(wq("show", "1", "--json").out)["task"]["markdown"].endswith(
        f"{now.strftime('%Y-%m-%d %H:%M')} 作成（メモ 1 をもとに）"
    )
    assert int(git(data, "rev-list", "--count", "HEAD")) == count + 1


@pytest.mark.parametrize(
    ("args", "bucket", "labels"),
    [
        (["--bucket", "案件Y"], "案件Y", ["設計", "API"]),
        (["--no-bucket"], None, ["設計", "API"]),
        (["--label", "調査"], "案件X", ["調査"]),
    ],
)
def test_add_note_replaces_the_bucket_or_labels_given(
    wq: Callable, note: None, args: list[str], bucket: str | None, labels: list[str]
) -> None:
    """``--bucket`` and ``--no-bucket`` replace the bucket; any ``--label`` replaces the labels."""
    task = json.loads(wq("add", "宿題", "--kind", "manage", "--note", "1", *args, "--json").out)["task"]

    assert (task["bucket"], task["labels"]) == (bucket, labels)


def test_add_note_from_an_archived_note(wq: Callable, note: None) -> None:
    """An archived note can be made a task from."""
    wq("note", "edit", "1", "--archive")

    result = wq("add", "宿題", "--kind", "manage", "--note", "1")

    assert (result.code, result.out) == (0, "追加しました: 1 宿題（キューの 1 番目）\n")


@pytest.mark.parametrize(
    ("args", "message"),
    [
        (["t", "--kind", "manage", "--note", "1", "--from", "1"], "not allowed with argument"),
        (["--kind", "manage", "--note", "1"], "タイトルを指定してください"),
        (["t", "--note", "1"], "--kind を指定してください"),
        (["t", "--kind", "manage", "--note", "1", "--no-due"], "--no-due は --from と一緒に使ってください"),
    ],
    ids=["with-from", "no-title", "no-kind", "no-due"],
)
def test_add_note_misuse_is_a_usage_error(wq: Callable, data: Path, args: list[str], message: str) -> None:
    """``--note`` excludes ``--from``, and still needs a title and a kind."""
    result = wq("add", *args)

    assert (result.code, message in result.err) == (2, True)
    assert not data.exists()


def test_add_note_of_a_missing_note_is_exit_code_1(wq: Callable, data: Path) -> None:
    """``--note`` naming no note is exit code 1, and nothing is written."""
    result = wq("add", "t", "--kind", "manage", "--note", "3")

    assert (result.code, result.out, result.err) == (1, "", "メモ 3 がありません\n")
    assert not data.exists()
