"""Tests of ``wq bucket``: ``list`` and ``rename``."""

import json
from collections.abc import Callable
from pathlib import Path

import pytest

Git = Callable[..., str]


def commit_count(git: Git, data: Path) -> int:
    """Return the number of commits of data/."""
    return int(git(data, "rev-list", "--count", "HEAD"))


@pytest.fixture
def buckets(wq: Callable) -> None:
    """Create tasks 1 and 2 (done) in 案件X, 3 in 案件Y, and 4 without a bucket."""
    wq("add", "リリースの判断", "--kind", "manage", "--bucket", "案件X")
    wq("add", "終わった仕事", "--kind", "manage", "--bucket", "案件X")
    wq("close", "2")
    wq("add", "見積もる", "--kind", "implement", "--bucket", "案件Y")
    wq("add", "調べる", "--kind", "implement")


def test_list_prints_the_buckets_and_their_counts(wq: Callable, buckets: None) -> None:
    """``wq bucket list`` counts closed tasks too, in the order of the names, and leaves out tasks without one."""
    result = wq("bucket", "list")

    assert (result.code, result.out, result.err) == (0, "NAME   COUNT  NOTES\n案件X  2      0\n案件Y  1      0\n", "")
    assert json.loads(wq("bucket", "list", "--json").out) == {
        "buckets": [{"name": "案件X", "count": 2, "note_count": 0}, {"name": "案件Y", "count": 1, "note_count": 0}]
    }


def test_list_without_buckets_says_so_and_creates_nothing(wq: Callable, data: Path) -> None:
    """Without a bucket, the list says so (an empty list in JSON) and data/ is not created."""
    assert wq("bucket", "list").out == "バケットはありません\n"
    assert json.loads(wq("bucket", "list", "--json").out) == {"buckets": []}
    assert not data.exists()


def test_rename_renames_the_bucket_of_every_task_in_one_commit(
    wq: Callable, buckets: None, data: Path, git: Git
) -> None:
    """``wq bucket rename`` changes every task with the bucket (closed ones too) in one commit, without history."""
    before = (data / "tasks" / "1.md").read_text(encoding="utf-8")
    count = commit_count(git, data)

    result = wq("bucket", "rename", " 案件X ", "案件Z")

    assert (result.code, result.out, result.err) == (0, "名前を変えました: バケット 案件X → 案件Z（2 件のタスク、0 件のメモ）\n", "")
    assert (data / "tasks" / "1.md").read_text(encoding="utf-8") == before.replace("bucket: 案件X", "bucket: 案件Z")
    assert "bucket: 案件Z\n" in (data / "tasks" / "2.md").read_text(encoding="utf-8")
    assert commit_count(git, data) == count + 1
    assert git(data, "log", "-1", "--format=%s") == "bucket rename 案件X → 案件Z\n"
    assert sorted(git(data, "show", "--name-only", "--format=", "HEAD").split()) == ["tasks/1.md", "tasks/2.md"]


def test_rename_json_prints_the_bucket_and_the_tasks(wq: Callable, buckets: None, git: Git) -> None:
    """``--json`` prints the bucket under its new name and the IDs of the tasks changed, the smallest first."""
    result = wq("bucket", "rename", "案件X", "案件Z", "--json")

    assert json.loads(result.out) == {"bucket": {"name": "案件Z", "count": 2, "note_count": 0}, "tasks": [1, 2], "notes": []}


def test_rename_to_an_existing_bucket_needs_merge(wq: Callable, buckets: None, data: Path, git: Git) -> None:
    """A new name a task has is exit code 1 without ``--merge``, writing nothing; with it the two become one."""
    count = commit_count(git, data)

    refused = wq("bucket", "rename", "案件X", "案件Y")

    assert (refused.code, refused.out) == (1, "")
    assert refused.err == "バケット 案件Y はもうあります。まとめるには --merge を付けてください\n"
    assert commit_count(git, data) == count

    merged = wq("bucket", "rename", "案件X", "案件Y", "--merge")

    assert merged.out == "まとめました: バケット 案件X → 案件Y（2 件のタスク、0 件のメモ）\n"
    assert git(data, "log", "-1", "--format=%s") == "bucket merge 案件X → 案件Y\n"
    assert json.loads(wq("bucket", "list", "--json").out) == {"buckets": [{"name": "案件Y", "count": 3, "note_count": 0}]}


@pytest.mark.parametrize(
    ("args", "message"),
    [(["無い", "案件Z"], "バケット 無い がありません"), (["案件X", "None"], "バケットを「None」にはできません: None"),
     (["案件X", "a,b"], "バケットに「,」は入れられません: a,b")],
    ids=["missing", "none", "comma"],
)  # fmt: skip
def test_rename_refuses_a_missing_bucket_or_an_invalid_name(
    wq: Callable, buckets: None, data: Path, git: Git, args: list[str], message: str
) -> None:
    """A bucket no task has, or an invalid name, is exit code 1 and writes nothing."""
    count = commit_count(git, data)

    result = wq("bucket", "rename", *args)

    assert (result.code, result.out, result.err) == (1, "", f"{message}\n")
    assert commit_count(git, data) == count


def test_rename_to_the_same_name_commits_nothing(wq: Callable, buckets: None, data: Path, git: Git) -> None:
    """The same name changes no task and makes no commit."""
    count = commit_count(git, data)

    result = wq("bucket", "rename", "案件X", "案件X")

    assert (result.code, result.out) == (0, "名前を変えました: バケット 案件X → 案件X（0 件のタスク、0 件のメモ）\n")
    assert commit_count(git, data) == count


@pytest.mark.parametrize("args", [[], ["delete", "案件X"]], ids=["no-subcommand", "unknown-subcommand"])
def test_bucket_without_a_known_subcommand_exits_with_2(wq: Callable, args: list[str]) -> None:
    """``wq bucket`` alone, or with a subcommand it does not have, is a usage error."""
    assert wq("bucket", *args).code == 2


def test_buckets_only_notes_have_are_listed_and_renamed_with_their_counts(wq: Callable) -> None:
    """A bucket only notes have is listed with its note count and renamed; outputs name the notes."""
    wq("add", "t", "--kind", "implement", "--bucket", "案件X")
    wq("note", "add", "a", "--bucket", "案件X")
    wq("note", "add", "b", "--bucket", "案件Y")

    assert wq("bucket", "list").out == "NAME   COUNT  NOTES\n案件X  1      1\n案件Y  0      1\n"
    assert json.loads(wq("bucket", "list", "--json").out)["buckets"][1] == {"name": "案件Y", "count": 0, "note_count": 1}
    assert wq("bucket", "rename", "案件Y", "案件Z").out == "名前を変えました: バケット 案件Y → 案件Z（0 件のタスク、1 件のメモ）\n"
    assert json.loads(wq("bucket", "rename", "案件X", "案件Z", "--merge", "--json").out) == {
        "bucket": {"name": "案件Z", "count": 1, "note_count": 2},
        "tasks": [1],
        "notes": [1],
    }
