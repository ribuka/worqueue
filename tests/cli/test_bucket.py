"""Tests of ``wq bucket``: ``list``, ``show``, ``edit``, and ``rename``."""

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

    assert (result.code, result.out, result.err) == (0, "NAME   COUNT  NOTES  LINKS\n案件X  2      0      0\n案件Y  1      0      0\n", "")
    assert json.loads(wq("bucket", "list", "--json").out) == {
        "buckets": [
            {"name": "案件X", "count": 2, "note_count": 0, "links": []},
            {"name": "案件Y", "count": 1, "note_count": 0, "links": []},
        ]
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

    assert json.loads(result.out) == {
        "bucket": {"name": "案件Z", "count": 2, "note_count": 0, "links": []},
        "tasks": [1, 2],
        "notes": [],
    }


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
    assert json.loads(wq("bucket", "list", "--json").out) == {"buckets": [{"name": "案件Y", "count": 3, "note_count": 0, "links": []}]}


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

    assert wq("bucket", "list").out == "NAME   COUNT  NOTES  LINKS\n案件X  1      1      0\n案件Y  0      1      0\n"
    assert json.loads(wq("bucket", "list", "--json").out)["buckets"][1] == {"name": "案件Y", "count": 0, "note_count": 1, "links": []}
    assert wq("bucket", "rename", "案件Y", "案件Z").out == "名前を変えました: バケット 案件Y → 案件Z（0 件のタスク、1 件のメモ）\n"
    assert json.loads(wq("bucket", "rename", "案件X", "案件Z", "--merge", "--json").out) == {
        "bucket": {"name": "案件Z", "count": 1, "note_count": 2, "links": []},
        "tasks": [1],
        "notes": [1],
    }


def test_edit_adds_a_link_to_buckets_yml_in_one_commit(wq: Callable, data: Path, git: Git) -> None:
    """``wq bucket edit --add-link`` writes ``buckets.yml`` and commits it, even for a bucket no task has."""
    result = wq("bucket", "edit", "案件X", "--add-link", "https://a", "ポータル")

    assert (result.code, result.out, result.err) == (0, "変えました: バケット 案件X（リンクを変更）\n", "")
    assert (data / "buckets.yml").read_text(encoding="utf-8") == "案件X:\n  links:\n  - {url: 'https://a', title: ポータル}\n"
    assert git(data, "log", "-1", "--format=%s") == "bucket 案件X: リンクを変更\n"
    # The first write of data/ also commits the .gitignore it creates.
    assert git(data, "show", "--name-only", "--format=", "HEAD").split() == [".gitignore", "buckets.yml"]


def test_edit_changing_nothing_commits_nothing(wq: Callable, data: Path, git: Git) -> None:
    """The same ``--add-link`` again changes nothing: no write and no commit."""
    wq("bucket", "edit", "案件X", "--add-link", "https://a", "ポータル")
    count = commit_count(git, data)

    result = wq("bucket", "edit", "案件X", "--add-link", "https://a", "ポータル")

    assert (result.code, result.out) == (0, "変えませんでした: バケット 案件X（リンクは今と同じ）\n")
    assert commit_count(git, data) == count


def test_edit_retitles_removes_and_clears_links(wq: Callable, data: Path) -> None:
    """``--add-link`` of a location already there replaces its name; ``--remove-link`` and ``--clear-links`` take links out."""
    wq("bucket", "edit", "案件X", "--add-link", "https://a", "ポータル", "--add-link", "C:\\x")

    wq("bucket", "edit", "案件X", "--add-link", "https://a", "--remove-link", " C:\\x ")
    assert json.loads(wq("bucket", "show", "案件X", "--json").out)["bucket"]["links"] == [{"url": "https://a", "title": None}]

    wq("bucket", "edit", "案件X", "--clear-links", "--add-link", "C:\\y", "y")
    assert json.loads(wq("bucket", "show", "案件X", "--json").out)["bucket"]["links"] == [{"url": "C:\\y", "title": "y"}]

    wq("bucket", "edit", "案件X", "--clear-links")
    assert (data / "buckets.yml").read_text(encoding="utf-8") == "{}\n"
    assert wq("bucket", "list").out == "バケットはありません\n"


def test_edit_json_has_the_bucket_and_whether_it_changed(wq: Callable) -> None:
    """``--json`` prints the bucket as ``show_bucket`` reads it after the write, and ``changed``."""
    wq("add", "a", "--kind", "manage", "--bucket", "案件X")

    first = json.loads(wq("bucket", "edit", " 案件X ", "--add-link", "https://a", "--json").out)
    again = json.loads(wq("bucket", "edit", "案件X", "--add-link", "https://a", "--json").out)

    bucket = {"name": "案件X", "count": 1, "note_count": 0, "links": [{"url": "https://a", "title": None}]}
    assert first == {"bucket": bucket, "changed": True}
    assert again == {"bucket": bucket, "changed": False}


@pytest.mark.parametrize(
    ("args", "message"),
    [
        (["案件X"], "変える項目を 1 つ以上指定してください"),
        (["案件X", "--add-link", "https://a", "a", "b"], "--add-link は <場所> [<表示名>] にしてください"),
        (["案件X", "--remove-link", "https://a", "--clear-links"], "not allowed with argument"),
    ],
    ids=["nothing", "three-values", "remove-and-clear"],
)
def test_edit_with_wrong_options_exits_with_2(wq: Callable, data: Path, args: list[str], message: str) -> None:
    """No option, too many values, or removing and clearing together is a usage error, writing nothing."""
    result = wq("bucket", "edit", *args)

    assert result.code == 2
    assert message in result.err
    assert not data.exists()


@pytest.mark.parametrize(
    ("args", "message"),
    [
        (["a,b", "--add-link", "https://a"], "バケットに「,」は入れられません: a,b"),
        (["None", "--add-link", "https://a"], "バケットを「None」にはできません: None"),
        (["案件X", "--add-link", "relative"], "リンクは http(s):// の URL か絶対パスにしてください: relative"),
        (["案件X", "--add-link", "https://a", "--remove-link", "https://a"], "リンク https://a を足しつつ外すことはできません"),
    ],
    ids=["comma", "none", "link", "add-and-remove"],
)  # fmt: skip
def test_edit_with_an_invalid_name_or_link_exits_with_1(wq: Callable, data: Path, args: list[str], message: str) -> None:
    """An invalid name or link is an error (exit 1, also as JSON), writing nothing."""
    result = wq("bucket", "edit", *args, "--json")

    assert (result.code, json.loads(result.err)) == (1, {"error": message})
    assert not data.exists()


def test_list_has_the_buckets_of_tasks_and_those_with_links_only(wq: Callable) -> None:
    """``wq bucket list`` has each bucket of a task and each with links, with its counts and number of links."""
    wq("add", "a", "--kind", "manage", "--bucket", "案件X")
    wq("bucket", "edit", "案件X", "--add-link", "https://x")
    wq("bucket", "edit", "チーム", "--add-link", "C:\\team", "--add-link", "https://t", "共有")

    assert wq("bucket", "list").out == (
        "NAME    COUNT  NOTES  LINKS\n"
        "チーム  0      0      2\n"
        "案件X   1      0      1\n"
    )  # fmt: skip
    assert json.loads(wq("bucket", "list", "--json").out) == {
        "buckets": [
            {"name": "チーム", "count": 0, "note_count": 0, "links": [{"url": "C:\\team", "title": None}, {"url": "https://t", "title": "共有"}]},
            {"name": "案件X", "count": 1, "note_count": 0, "links": [{"url": "https://x", "title": None}]},
        ]
    }  # fmt: skip


def test_show_prints_the_name_counts_and_links(wq: Callable) -> None:
    """``wq bucket show`` prints ``NAME:``, ``COUNT:``, ``NOTES:``, and ``LINKS:`` as ``wq show`` writes links."""
    wq("add", "a", "--kind", "manage", "--bucket", "案件X")
    wq("note", "add", "b", "--bucket", "案件X")
    wq("bucket", "edit", "案件X", "--add-link", "https://example.com/x", "案件Xのポータル", "--add-link", "C:\\x")

    assert wq("bucket", "show", " 案件X ").out == (
        "NAME:  案件X\n"
        "COUNT: 1\n"
        "NOTES: 1\n"
        "LINKS: 案件Xのポータル https://example.com/x\n"
        "       C:\\x\n"
    )  # fmt: skip
    assert json.loads(wq("bucket", "show", "案件X", "--json").out) == {
        "bucket": {
            "name": "案件X",
            "count": 1,
            "note_count": 1,
            "links": [{"url": "https://example.com/x", "title": "案件Xのポータル"}, {"url": "C:\\x", "title": None}],
        }
    }


def test_show_of_a_name_nowhere_has_no_count_and_no_links(wq: Callable, data: Path) -> None:
    """A name no task or note has and ``buckets.yml`` does not hold is shown with 0 and no links, creating nothing."""
    assert wq("bucket", "show", "無い").out == "NAME:  無い\nCOUNT: 0\nNOTES: 0\nLINKS: -\n"
    assert json.loads(wq("bucket", "show", "無い", "--json").out) == {
        "bucket": {"name": "無い", "count": 0, "note_count": 0, "links": []}
    }
    assert not data.exists()


@pytest.mark.parametrize(("name", "message"), [("None", "バケットを「None」にはできません: None"), (" ", "バケットが空です")])
def test_show_of_an_invalid_name_exits_with_1(wq: Callable, data: Path, name: str, message: str) -> None:
    """An invalid name is exit code 1, creating nothing."""
    result = wq("bucket", "show", name)

    assert (result.code, result.out, result.err) == (1, "", f"{message}\n")
    assert not data.exists()


def test_rename_json_has_the_links_moved_to_the_new_name(wq: Callable, buckets: None, data: Path) -> None:
    """Renaming a bucket with links moves them, and ``--json`` has them under the new name."""
    wq("bucket", "edit", "案件X", "--add-link", "https://x", "ポータル")

    result = wq("bucket", "rename", "案件X", "案件Z", "--json")

    assert json.loads(result.out) == {
        "bucket": {"name": "案件Z", "count": 2, "note_count": 0, "links": [{"url": "https://x", "title": "ポータル"}]},
        "tasks": [1, 2],
        "notes": [],
    }
    assert "案件X" not in (data / "buckets.yml").read_text(encoding="utf-8")


def test_a_broken_buckets_yml_is_an_error_naming_it(wq: Callable, data: Path) -> None:
    """A malformed ``buckets.yml`` makes ``wq bucket list`` exit with 1, naming the file."""
    data.mkdir()
    (data / "buckets.yml").write_text("- 案件X\n", encoding="utf-8")

    result = wq("bucket", "list")

    assert (result.code, result.err) == (1, "buckets.yml: バケットの名前とその項目の組ではありません\n")
