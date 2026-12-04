"""Tests of ``wq note``: ``add``, ``list``, ``show``, ``edit``, and ``delete``."""

import json
from collections.abc import Callable
from datetime import datetime
from pathlib import Path

import pytest

Git = Callable[..., str]


def commit_count(git: Git, data: Path) -> int:
    """Return the number of commits on HEAD of data/."""
    return int(git(data, "rev-list", "--count", "HEAD"))


def test_note_alone_is_a_usage_error(wq: Callable) -> None:
    """``wq note`` needs a subcommand."""
    result = wq("note")

    assert result.code == 2
    assert "required" in result.err


def test_add_without_a_title_or_date_uses_the_clock_and_commits_once(
    wq: Callable, data: Path, now: datetime, git: Git
) -> None:
    """The title is the creation time as ``YYYY-MM-DDTHH:MM:SS``, the date its day; one commit names the note."""
    result = wq("note", "add")

    assert (result.code, result.out, result.err) == (0, "追加しました: メモ 1 2026-11-24T09:10:00\n", "")
    shown = json.loads(wq("note", "show", "1", "--json").out)["note"]
    assert (shown["title"], shown["date"], shown["archived"], shown["created"]) == (
        "2026-11-24T09:10:00", "2026-11-24", False, now.isoformat(),
    )  # fmt: skip
    assert git(data, "log", "--format=%s") == "note add 1: 2026-11-24T09:10:00\n"
    assert sorted(git(data, "show", "--name-only", "--format=", "HEAD").split()) == [".gitignore", "next_note_id", "notes/1.md"]


def test_add_takes_every_option_and_prints_json(wq: Callable, now: datetime) -> None:
    """Each option is stripped and checked; repeated ones keep the first; a closed task can be related."""
    wq("add", "API の設計", "--kind", "manage")
    wq("add", "見積もり", "--kind", "manage")
    wq("close", "2")

    result = wq(
        "note", "add", " 案件X 定例 ", "--date", "2026-12-04", "--person", " 佐藤 ", "--person", "鈴木",
        "--person", "佐藤", "--bucket", " 案件X ", "--label", "設計", "--label", "設計", "--task", "2",
        "--task", "1", "--task", "2", "--link", "https://example.com/mail/1", "招集メール",
        "--body", "\n合意した。\n", "--json",
    )  # fmt: skip

    assert result.code == 0
    assert json.loads(result.out) == {
        "note": {
            "id": 1,
            "title": "案件X 定例",
            "date": "2026-12-04",
            "people": ["佐藤", "鈴木"],
            "bucket": "案件X",
            "labels": ["設計"],
            "tasks": [2, 1],
            "links": [{"url": "https://example.com/mail/1", "title": "招集メール"}],
            "archived": False,
            "created": now.isoformat(),
        }
    }
    assert json.loads(wq("note", "show", "1", "--json").out)["note"]["body"] == "合意した。"


@pytest.mark.parametrize(
    ("args", "message"),
    [
        (["--task", "9"], "タスク 9 がありません"),
        (["--person", " "], "人の名前が空です"),
        (["--person", "佐\n藤"], "人の名前に改行は入れられません"),
        (["--person", "佐藤,鈴木"], "人の名前に「,」は入れられません: 佐藤,鈴木"),
        (["--bucket", "None"], "バケットを「None」にはできません: None"),
        (["--label", "a,b"], "ラベルに「,」は入れられません: a,b"),
        (["--link", "mail"], "リンクは http(s):// の URL か絶対パスにしてください: mail"),
        ([" "], "タイトルが空です"),
        (["a\nb"], "タイトルに改行は入れられません"),
    ],
    ids=["task", "person-empty", "person-line", "person-comma", "bucket", "label", "link", "title-empty", "title-line"],
)
def test_add_refuses_an_invalid_value_with_exit_code_1(wq: Callable, data: Path, args: list[str], message: str) -> None:
    """An invalid value is exit code 1 with its message, and no note is written (tasks are checked under the lock)."""
    result = wq("note", "add", *args)

    assert (result.code, result.out, result.err) == (1, "", f"{message}\n")
    assert not (data / "notes").exists()
    assert not (data / "next_note_id").exists()


@pytest.mark.parametrize("args", [["--date", "2026-12-32"], ["--date", "12/04"], ["--task", "a"]])
def test_add_refuses_a_malformed_argument_with_exit_code_2(wq: Callable, args: list[str]) -> None:
    """A malformed date or task ID is a usage error."""
    assert wq("note", "add", *args).code == 2


@pytest.fixture
def notes(wq: Callable) -> None:
    """Create notes 1 to 5 across dates, people, buckets, labels, and bodies, and archive note 5."""
    wq("note", "add", "古い定例", "--date", "2026-12-01", "--person", "佐藤", "--bucket", "案件X")
    wq("note", "add", "設計の会議", "--date", "2026-12-04", "--person", "佐藤", "--person", "鈴木",
       "--label", "設計", "--label", "API")  # fmt: skip
    wq("note", "add", "Review", "--date", "2026-12-04", "--person", "鈴木", "--label", "設計")
    wq("note", "add", "--date", "2026-12-03", "--body", "議事録: API の命名")
    wq("note", "add", "終わった件", "--date", "2026-12-05", "--bucket", "案件X")
    wq("note", "edit", "5", "--archive")


def test_list_prints_the_table_latest_date_first(wq: Callable, notes: None) -> None:
    """The latest date comes first, then the larger ID; empty values are ``-``; archived notes are left out."""
    result = wq("note", "list")

    assert (result.code, result.err) == (0, "")
    assert result.out == (
        "ID  DATE        PEOPLE      BUCKET  LABELS     TASKS  TITLE\n"
        "3   2026-12-04  鈴木        -       設計       -      Review\n"
        "2   2026-12-04  佐藤, 鈴木  -       設計, API  -      設計の会議\n"
        "4   2026-12-03  -           -       -          -      2026-11-24T09:10:00\n"
        "1   2026-12-01  佐藤        案件X   -          -      古い定例\n"
    )


@pytest.mark.parametrize(
    ("args", "ids"),
    [
        (["--state", "archived"], [5]),
        (["--state", "all"], [5, 3, 2, 4, 1]),
        (["--person", "佐藤"], [2, 1]),
        (["--person", " 佐藤 ", "--person", "鈴木"], [2]),
        (["--label", "設計", "--label", "API"], [2]),
        (["--bucket", "案件X", "--state", "all"], [5, 1]),
        (["--bucket", "None"], [3, 2, 4]),
        (["--search", "api"], [4]),
        (["--search", "REVIEW"], [3]),
        (["--person", "鈴木", "--search", "定例"], []),
    ],
)
def test_list_narrows_by_every_condition_given(wq: Callable, notes: None, args: list[str], ids: list[int]) -> None:
    """People and labels must all be there; the search looks at the title and the body without case."""
    result = wq("note", "list", *args, "--json")

    assert [note["id"] for note in json.loads(result.out)["notes"]] == ids


def test_list_marks_archived_notes_before_the_title(wq: Callable, notes: None) -> None:
    """With archived notes shown, their title starts with ``[アーカイブ]``."""
    result = wq("note", "list", "--state", "all", "--bucket", "案件X")

    assert result.out.splitlines()[1:] == [
        "5   2026-12-05  -       案件X   -       -      [アーカイブ] 終わった件",
        "1   2026-12-01  佐藤    案件X   -       -      古い定例",
    ]


def test_list_says_when_there_are_no_notes_or_none_match(wq: Callable, data: Path) -> None:
    """No notes at all (even with a condition) and no matching notes have their own messages; nothing is created."""
    assert wq("note", "list", "--person", "佐藤").out == "メモはありません\n"
    assert json.loads(wq("note", "list", "--json").out) == {"notes": []}
    assert not data.exists()

    wq("note", "add", "a")
    wq("note", "edit", "1", "--archive")

    assert wq("note", "list").out == "条件に合うメモはありません\n"


@pytest.mark.parametrize(
    ("args", "message"),
    [
        (["--person", " "], "人の名前が空です"),
        (["--bucket", ""], "バケットが空です"),
        (["--label", " "], "ラベルが空です"),
        (["--search", " "], "検索の文字が空です"),
    ],
)
def test_list_refuses_an_empty_condition(wq: Callable, args: list[str], message: str) -> None:
    """An empty condition is exit code 1."""
    result = wq("note", "list", *args)

    assert (result.code, result.err) == (1, f"{message}\n")


def test_list_refuses_an_unknown_state(wq: Callable) -> None:
    """``--state`` takes only its three values."""
    assert wq("note", "list", "--state", "open").code == 2


def test_show_prints_the_fields_the_tasks_and_the_body(wq: Callable, data: Path, now: datetime) -> None:
    """Names are padded to ``ARCHIVED:``; each task is ``<ID> <状態> <タイトル>``, one without a file marked."""
    wq("add", "API の設計をレビューする", "--kind", "manage", "--status", "doing")
    wq("add", "消すタスク", "--kind", "manage")
    wq("note", "add", "案件X 定例", "--date", "2026-12-04", "--person", "佐藤", "--person", "鈴木",
       "--bucket", "案件X", "--label", "設計", "--task", "1", "--task", "2",
       "--link", "https://example.com/mail/1", "招集メール", "--link", r"C:\x", "--body", "合意した。")  # fmt: skip
    (data / "tasks" / "2.md").unlink()

    result = wq("note", "show", "1")

    assert (result.code, result.err) == (0, "")
    assert result.out == (
        "ID:       1\n"
        "TITLE:    案件X 定例\n"
        "DATE:     2026-12-04\n"
        "PEOPLE:   佐藤, 鈴木\n"
        "BUCKET:   案件X\n"
        "LABELS:   設計\n"
        "TASKS:    1 doing API の設計をレビューする\n"
        "          2 （ありません）\n"
        "LINKS:    招集メール https://example.com/mail/1\n"
        "          C:\\x\n"
        "ARCHIVED: no\n"
        f"CREATED:  {now.isoformat()}\n"
        "\n"
        "合意した。\n"
    )


def test_show_of_an_empty_archived_note_prints_dashes_and_no_body(wq: Callable, now: datetime) -> None:
    """Empty values are ``-``, an archived note is ``yes``, and an empty body prints no blank line."""
    wq("note", "add", "空")
    wq("note", "edit", "1", "--archive")

    result = wq("note", "show", "1")

    assert result.out == (
        "ID:       1\nTITLE:    空\nDATE:     2026-11-24\nPEOPLE:   -\nBUCKET:   -\nLABELS:   -\n"
        f"TASKS:    -\nLINKS:    -\nARCHIVED: yes\nCREATED:  {now.isoformat()}\n"
    )
    assert json.loads(wq("note", "show", "1", "--json").out)["note"] == {
        "id": 1, "title": "空", "date": "2026-11-24", "people": [], "bucket": None, "labels": [], "tasks": [],
        "links": [], "archived": True, "created": now.isoformat(), "body": "",
    }  # fmt: skip


def test_show_of_a_missing_note_is_exit_code_1(wq: Callable) -> None:
    """A note without a file is ``メモ <ID> がありません``."""
    result = wq("note", "show", "3", "--json")

    assert (result.code, result.err) == (1, '{"error": "メモ 3 がありません"}\n')


@pytest.fixture
def edited(wq: Callable) -> None:
    """Create tasks 1 and 2 and note 1 with people, a bucket, a label, task 1, a link, and a body."""
    wq("add", "a", "--kind", "manage")
    wq("add", "b", "--kind", "manage")
    wq("note", "add", "定例", "--person", "佐藤", "--person", "鈴木", "--bucket", "案件X", "--label", "設計",
       "--task", "1", "--link", "https://a", "--body", "本文")  # fmt: skip


def test_edit_changes_the_fields_in_one_commit(wq: Callable, data: Path, git: Git, edited: None) -> None:
    """The changed fields are named in their order in the output and the commit."""
    count = commit_count(git, data)

    result = wq(
        "note", "edit", "1", "--title", "新しい定例", "--date", "2026-12-05", "--add-person", "田中",
        "--remove-person", "佐藤", "--no-bucket", "--clear-labels", "--add-task", "2", "--remove-task", "1",
        "--add-link", "https://b", "B", "--body", "新しい本文", "--archive",
    )  # fmt: skip

    assert (result.code, result.out) == (
        0, "変えました: メモ 1 新しい定例（タイトル、日付、人、バケット、ラベル、タスク、リンク、本文、アーカイブを変更）\n",
    )  # fmt: skip
    note = json.loads(wq("note", "show", "1", "--json").out)["note"]
    assert (note["people"], note["bucket"], note["labels"], note["tasks"], note["archived"]) == (
        ["鈴木", "田中"], None, [], [2], True,
    )  # fmt: skip
    assert [link["url"] for link in note["links"]] == ["https://a", "https://b"]
    assert commit_count(git, data) == count + 1
    assert git(data, "log", "-1", "--format=%s") == (
        "note edit 1: タイトル、日付、人、バケット、ラベル、タスク、リンク、本文、アーカイブを変更\n"
    )


def test_edit_json_prints_the_note_and_the_changed_fields(wq: Callable, edited: None) -> None:
    """``--json`` prints the note and the names of the changed fields, also when nothing changed."""
    changed = json.loads(wq("note", "edit", "1", "--add-person", "田中", "--clear-tasks", "--json").out)
    same = json.loads(wq("note", "edit", "1", "--bucket", "案件X", "--json").out)

    assert (changed["note"]["people"], changed["note"]["tasks"], changed["changed"]) == (
        ["佐藤", "鈴木", "田中"], [], ["people", "tasks"],
    )  # fmt: skip
    assert (same["note"]["bucket"], same["changed"]) == ("案件X", [])


def test_edit_changing_nothing_writes_no_commit(wq: Callable, data: Path, git: Git, edited: None) -> None:
    """Values equal to the current ones write nothing."""
    count = commit_count(git, data)

    result = wq("note", "edit", "1", "--title", "定例", "--add-person", "佐藤", "--unarchive", "--body", " 本文 ")

    assert (result.code, result.out) == (0, "変えませんでした: メモ 1 定例（どの項目も今と同じ）\n")
    assert commit_count(git, data) == count


def test_edit_removes_a_task_without_a_file(wq: Callable, data: Path, edited: None) -> None:
    """A task deleted by hand can be removed from the note."""
    (data / "tasks" / "1.md").unlink()

    result = wq("note", "edit", "1", "--remove-task", "1")

    assert (result.code, result.out) == (0, "変えました: メモ 1 定例（タスクを変更）\n")


@pytest.mark.parametrize(
    ("args", "message"),
    [
        (["--add-task", "9"], "タスク 9 がありません"),
        (["--add-person", "田中", "--remove-person", "田中"], "人 田中 を足しつつ外すことはできません"),
        (["--add-task", "2", "--remove-task", "2"], "タスク 2 を足しつつ外すことはできません"),
        (["--add-label", "a", "--remove-label", "a"], "ラベル a を足しつつ外すことはできません"),
        (["--add-link", "https://c", "--remove-link", "https://c"], "リンク https://c を足しつつ外すことはできません"),
        (["--title", " "], "タイトルが空です"),
        (["--add-person", "a,b"], "人の名前に「,」は入れられません: a,b"),
    ],
)
def test_edit_refuses_an_invalid_edit_with_exit_code_1(
    wq: Callable, data: Path, edited: None, args: list[str], message: str
) -> None:
    """A task to add without a file, an item both added and removed, or an invalid value writes nothing."""
    before = (data / "notes" / "1.md").read_bytes()

    result = wq("note", "edit", "1", *args)

    assert (result.code, result.err) == (1, f"{message}\n")
    assert (data / "notes" / "1.md").read_bytes() == before


@pytest.mark.parametrize(
    ("args", "message"),
    [
        ([], "変える項目を 1 つ以上指定してください"),
        (["--bucket", "a", "--no-bucket"], "not allowed with argument"),
        (["--archive", "--unarchive"], "not allowed with argument"),
        (["--remove-person", "a", "--clear-people"], "not allowed with argument"),
        (["--remove-task", "1", "--clear-tasks"], "not allowed with argument"),
        (["--remove-label", "a", "--clear-labels"], "not allowed with argument"),
        (["--remove-link", "https://a", "--clear-links"], "not allowed with argument"),
    ],
)
def test_edit_misuse_is_a_usage_error(wq: Callable, edited: None, args: list[str], message: str) -> None:
    """An edit without a change and exclusive options are exit code 2."""
    result = wq("note", "edit", "1", *args)

    assert (result.code, message in result.err) == (2, True)


def test_edit_of_a_missing_note_is_exit_code_1(wq: Callable) -> None:
    """A note without a file is ``メモ <ID> がありません``."""
    assert wq("note", "edit", "2", "--archive").err == "メモ 2 がありません\n"


def test_delete_needs_yes_and_writes_nothing_without_it(wq: Callable, data: Path, git: Git, edited: None) -> None:
    """Without ``--yes`` the note stays; a missing note is reported with or without it."""
    count = commit_count(git, data)

    refused = wq("note", "delete", "1")

    assert (refused.code, refused.err) == (1, "メモ 1 を削除するには --yes を付けてください\n")
    assert (data / "notes" / "1.md").is_file()
    assert commit_count(git, data) == count
    assert wq("note", "delete", "2").err == "メモ 2 がありません\n"
    assert wq("note", "delete", "2", "--yes").err == "メモ 2 がありません\n"


def test_delete_with_yes_removes_only_the_note_file_in_one_commit(
    wq: Callable, data: Path, git: Git, image_contents: dict[str, bytes]
) -> None:
    """The note file goes in one commit; its images and ``next_note_id`` stay, so the next note is 2."""
    wq("note", "add", "図のメモ")
    (data / "images").mkdir()
    (data / "images" / "20261124T091000.png").write_bytes(image_contents["png"])
    wq("note", "edit", "1", "--body", "![図](../images/20261124T091000.png)")
    count = commit_count(git, data)

    result = wq("note", "delete", "1", "--yes")

    assert (result.code, result.out) == (0, "削除しました: メモ 1 図のメモ\n")
    assert not (data / "notes" / "1.md").exists()
    assert (data / "images" / "20261124T091000.png").is_file()
    assert commit_count(git, data) == count + 1
    assert git(data, "log", "-1", "--format=%s") == "note delete 1: 図のメモ\n"
    assert json.loads(wq("note", "add", "--json").out)["note"]["id"] == 2
    assert json.loads(wq("note", "delete", "2", "--yes", "--json").out) == {"id": 2}
