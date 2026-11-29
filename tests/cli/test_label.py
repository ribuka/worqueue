"""Tests of ``wq label``: ``list``, ``show``, and ``edit``."""

import json
from collections.abc import Callable
from pathlib import Path

import pytest

Git = Callable[..., str]


def commit_count(git: Git, data: Path) -> int:
    """Return the number of commits of data/."""
    return int(git(data, "rev-list", "--count", "HEAD"))


def test_edit_adds_a_link_to_labels_yml_in_one_commit(wq: Callable, data: Path, git: Git) -> None:
    """``wq label edit --add-link`` writes ``labels.yml`` and commits it, even for a label no task has."""
    result = wq("label", "edit", "バグ", "--add-link", "https://a", "一覧")

    assert (result.code, result.out, result.err) == (0, "変えました: ラベル バグ（リンクを変更）\n", "")
    assert (data / "labels.yml").read_text(encoding="utf-8") == "バグ:\n  links:\n  - {url: 'https://a', title: 一覧}\n"
    assert git(data, "log", "-1", "--format=%s") == "label バグ: リンクを変更\n"
    # The first write of data/ also commits the .gitignore it creates.
    assert git(data, "show", "--name-only", "--format=", "HEAD").split() == [".gitignore", "labels.yml"]


def test_edit_changing_nothing_commits_nothing(wq: Callable, data: Path, git: Git) -> None:
    """The same ``--add-link`` again changes nothing: no write and no commit."""
    wq("label", "edit", "バグ", "--add-link", "https://a", "一覧")
    count = commit_count(git, data)

    result = wq("label", "edit", "バグ", "--add-link", "https://a", "一覧")

    assert (result.code, result.out) == (0, "変えませんでした: ラベル バグ（リンクは今と同じ）\n")
    assert commit_count(git, data) == count


def test_edit_retitles_removes_and_clears_links(wq: Callable, data: Path) -> None:
    """``--add-link`` of a location already there replaces its name; ``--remove-link`` and ``--clear-links`` take links out."""
    wq("label", "edit", "バグ", "--add-link", "https://a", "一覧", "--add-link", "C:\\x")

    wq("label", "edit", "バグ", "--add-link", "https://a", "--remove-link", " C:\\x ")
    assert json.loads(wq("label", "show", "バグ", "--json").out)["label"]["links"] == [{"url": "https://a", "title": None}]

    wq("label", "edit", "バグ", "--clear-links", "--add-link", "C:\\y", "y")
    assert json.loads(wq("label", "show", "バグ", "--json").out)["label"]["links"] == [{"url": "C:\\y", "title": "y"}]

    wq("label", "edit", "バグ", "--clear-links")
    assert (data / "labels.yml").read_text(encoding="utf-8") == "{}\n"


def test_edit_json_has_the_label_and_whether_it_changed(wq: Callable) -> None:
    """``--json`` prints the label and ``changed``."""
    wq("add", "a", "--kind", "manage", "--label", "バグ")

    first = json.loads(wq("label", "edit", "バグ", "--add-link", "https://a", "--json").out)
    again = json.loads(wq("label", "edit", "バグ", "--add-link", "https://a", "--json").out)

    label = {"name": "バグ", "count": 1, "links": [{"url": "https://a", "title": None}]}
    assert first == {"label": label, "changed": True}
    assert again == {"label": label, "changed": False}


@pytest.mark.parametrize(
    ("args", "message"),
    [
        (["バグ"], "変える項目を 1 つ以上指定してください"),
        (["バグ", "--add-link", "https://a", "a", "b"], "--add-link は <場所> [<表示名>] にしてください"),
        (["バグ", "--remove-link", "https://a", "--clear-links"], "not allowed with argument"),
    ],
    ids=["nothing", "three-values", "remove-and-clear"],
)
def test_edit_with_wrong_options_exits_with_2(wq: Callable, data: Path, args: list[str], message: str) -> None:
    """No option, too many values, or removing and clearing together is a usage error, writing nothing."""
    result = wq("label", "edit", *args)

    assert result.code == 2
    assert message in result.err
    assert not data.exists()


@pytest.mark.parametrize(
    ("args", "message"),
    [
        (["a,b", "--add-link", "https://a"], "ラベルに「,」は入れられません: a,b"),
        (["バグ", "--add-link", "relative"], "リンクは http(s):// の URL か絶対パスにしてください: relative"),
        (["バグ", "--add-link", "https://a", "--remove-link", "https://a"], "リンク https://a を足しつつ外すことはできません"),
    ],
    ids=["name", "link", "add-and-remove"],
)  # fmt: skip
def test_edit_with_an_invalid_name_or_link_exits_with_1(wq: Callable, data: Path, args: list[str], message: str) -> None:
    """An invalid name or link is an error (exit 1, also as JSON), writing nothing."""
    result = wq("label", "edit", *args, "--json")

    assert (result.code, json.loads(result.err)) == (1, {"error": message})
    assert not data.exists()


def test_list_has_the_labels_of_tasks_and_those_with_links_only(wq: Callable) -> None:
    """``wq label list`` has each label of a task and each with links, with its count and number of links."""
    wq("add", "a", "--kind", "manage", "--label", "調査", "--label", "バグ")
    wq("add", "b", "--kind", "manage", "--label", "調査")
    wq("label", "edit", "設計", "--add-link", "C:\\design", "--add-link", "https://a")

    assert wq("label", "list").out == (
        "NAME  COUNT  LINKS\n"
        "バグ  1      0\n"
        "設計  0      2\n"
        "調査  2      0\n"
    )  # fmt: skip
    assert json.loads(wq("label", "list", "--json").out) == {
        "labels": [
            {"name": "バグ", "count": 1, "links": []},
            {"name": "設計", "count": 0, "links": [{"url": "C:\\design", "title": None}, {"url": "https://a", "title": None}]},
            {"name": "調査", "count": 2, "links": []},
        ]
    }


def test_list_without_labels_says_so(wq: Callable, data: Path) -> None:
    """With no label anywhere, ``wq label list`` prints one line (JSON an empty list) and creates nothing."""
    assert wq("label", "list").out == "ラベルはありません\n"
    assert json.loads(wq("label", "list", "--json").out) == {"labels": []}
    assert not data.exists()


def test_show_prints_the_name_count_and_links(wq: Callable) -> None:
    """``wq label show`` prints ``NAME:``, ``COUNT:``, and ``LINKS:`` as ``wq show`` writes links."""
    wq("add", "a", "--kind", "manage", "--label", "バグ")
    wq("label", "edit", "バグ", "--add-link", "https://example.com/bugs", "バグの一覧", "--add-link", "C:\\x")

    assert wq("label", "show", " バグ ").out == (
        "NAME:  バグ\n"
        "COUNT: 1\n"
        "LINKS: バグの一覧 https://example.com/bugs\n"
        "       C:\\x\n"
    )  # fmt: skip


def test_show_of_a_name_nowhere_has_no_count_and_no_links(wq: Callable, data: Path) -> None:
    """A name no task has and ``labels.yml`` does not hold is shown with 0 and no links, not an error."""
    assert wq("label", "show", "無い").out == "NAME:  無い\nCOUNT: 0\nLINKS: -\n"
    assert json.loads(wq("label", "show", "無い", "--json").out) == {"label": {"name": "無い", "count": 0, "links": []}}
    assert not data.exists()


def test_label_without_a_subcommand_exits_with_2(wq: Callable) -> None:
    """``wq label`` alone is a usage error."""
    assert wq("label").code == 2


def test_a_broken_labels_yml_is_an_error_naming_it(wq: Callable, data: Path) -> None:
    """A malformed ``labels.yml`` makes ``list``, ``show``, and ``edit`` exit with 1, naming the file."""
    data.mkdir()
    (data / "labels.yml").write_text("- a\n", encoding="utf-8")

    for args in (["list"], ["show", "a"], ["edit", "a", "--clear-links"]):
        result = wq("label", *args)
        assert (result.code, result.err) == (1, "labels.yml: ラベルの名前とその項目の組ではありません\n")
