"""Tests of ``wq label``: ``list``, ``show``, ``edit``, ``rename``, and ``delete``."""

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

    label = {"name": "バグ", "count": 1, "note_count": 0, "links": [{"url": "https://a", "title": None}], "color": None}
    assert first == {"label": label, "changed": True}
    assert again == {"label": label, "changed": False}


@pytest.mark.parametrize(
    ("args", "message"),
    [
        (["バグ"], "変える項目を 1 つ以上指定してください"),
        (["バグ", "--add-link", "https://a", "a", "b"], "--add-link は <場所> [<表示名>] にしてください"),
        (["バグ", "--remove-link", "https://a", "--clear-links"], "not allowed with argument"),
        (["バグ", "--color", "#d73a4a", "--no-color"], "not allowed with argument"),
    ],
    ids=["nothing", "three-values", "remove-and-clear", "color-and-no-color"],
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
        (["バグ", "--color", "red"], "色は #rrggbb の形にしてください: red"),
        (["バグ", "--color", "#fff"], "色は #rrggbb の形にしてください: #fff"),
    ],
    ids=["name", "link", "add-and-remove", "color-name", "short-color"],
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
    wq("label", "edit", "調査", "--color", "#0E8A16")

    assert wq("label", "list").out == (
        "NAME  COUNT  NOTES  COLOR    LINKS\n"
        "バグ  1      0      -        0\n"
        "設計  0      0      -        2\n"
        "調査  2      0      #0e8a16  0\n"
    )  # fmt: skip
    assert json.loads(wq("label", "list", "--json").out) == {
        "labels": [
            {"name": "バグ", "count": 1, "note_count": 0, "links": [], "color": None},
            {"name": "設計", "count": 0, "note_count": 0, "links": [{"url": "C:\\design", "title": None}, {"url": "https://a", "title": None}], "color": None},
            {"name": "調査", "count": 2, "note_count": 0, "links": [], "color": "#0e8a16"},
        ]
    }


def test_list_without_labels_says_so(wq: Callable, data: Path) -> None:
    """With no label anywhere, ``wq label list`` prints one line (JSON an empty list) and creates nothing."""
    assert wq("label", "list").out == "ラベルはありません\n"
    assert json.loads(wq("label", "list", "--json").out) == {"labels": []}
    assert not data.exists()


def test_show_prints_the_name_count_and_links(wq: Callable) -> None:
    """``wq label show`` prints ``NAME:``, ``COUNT:``, ``COLOR:``, and ``LINKS:`` as ``wq show`` writes links."""
    wq("add", "a", "--kind", "manage", "--label", "バグ")
    wq("label", "edit", "バグ", "--add-link", "https://example.com/bugs", "バグの一覧", "--add-link", "C:\\x", "--color", "#d73a4a")

    assert wq("label", "show", " バグ ").out == (
        "NAME:  バグ\n"
        "COUNT: 1\n"
        "NOTES: 0\n"
        "COLOR: #d73a4a\n"
        "LINKS: バグの一覧 https://example.com/bugs\n"
        "       C:\\x\n"
    )  # fmt: skip


def test_show_of_a_name_nowhere_has_no_count_and_no_links(wq: Callable, data: Path) -> None:
    """A name no task has and ``labels.yml`` does not hold is shown with 0, no color, and no links, not an error."""
    assert wq("label", "show", "無い").out == "NAME:  無い\nCOUNT: 0\nNOTES: 0\nCOLOR: -\nLINKS: -\n"
    assert json.loads(wq("label", "show", "無い", "--json").out) == {
        "label": {"name": "無い", "count": 0, "note_count": 0, "links": [], "color": None}
    }
    assert not data.exists()


def test_label_without_a_subcommand_exits_with_2(wq: Callable) -> None:
    """``wq label`` alone is a usage error."""
    assert wq("label").code == 2


def test_a_broken_labels_yml_is_an_error_naming_it(wq: Callable, data: Path) -> None:
    """A malformed ``labels.yml`` makes every subcommand exit with 1, naming the file."""
    data.mkdir()
    (data / "labels.yml").write_text("- a\n", encoding="utf-8")

    for args in (["list"], ["show", "a"], ["edit", "a", "--clear-links"], ["rename", "a", "b"], ["delete", "a", "--yes"]):
        result = wq("label", *args)
        assert (result.code, result.err) == (1, "labels.yml: ラベルの名前とその項目の組ではありません\n")


def test_edit_sets_the_color_with_the_links_in_one_commit(wq: Callable, data: Path, git: Git) -> None:
    """``--color`` is written in lower case, with ``--add-link`` in one commit; ``--no-color`` takes it out."""
    result = wq("label", "edit", "バグ", "--add-link", "https://a", "--color", "#D73A4A")

    assert (result.code, result.out) == (0, "変えました: ラベル バグ（リンクを変更、色を変更）\n")
    assert git(data, "log", "-1", "--format=%s") == "label バグ: リンクを変更、色を変更\n"
    assert json.loads(wq("label", "show", "バグ", "--json").out)["label"]["color"] == "#d73a4a"

    assert wq("label", "edit", "バグ", "--color", "#d73a4a").out == "変えませんでした: ラベル バグ（色は今と同じ）\n"
    assert wq("label", "edit", "バグ", "--no-color").out == "変えました: ラベル バグ（色を変更）\n"
    assert (data / "labels.yml").read_text(encoding="utf-8") == "バグ:\n  links:\n  - {url: 'https://a'}\n"
    assert wq("label", "edit", "バグ", "--add-link", "https://a", "--no-color").out == (
        "変えませんでした: ラベル バグ（リンクと色は今と同じ）\n"
    )


def task_labels(wq: Callable, task_id: int) -> list[str]:
    """Return the labels of a task, as ``wq show --json`` has them."""
    return json.loads(wq("show", str(task_id), "--json").out)["task"]["labels"]


def history_lines(data: Path, task_id: int) -> int:
    """Return the number of history entries of a task file."""
    return (data / "tasks" / f"{task_id}.md").read_text(encoding="utf-8").count("\n- ")


@pytest.fixture
def bugs(wq: Callable) -> None:
    """Make ``todo`` task 1 with ``調査`` and ``Bug``, ``done`` task 2 with ``Bug`` and ``調査``, and a link of ``Bug``."""
    wq("add", "a", "--kind", "manage", "--label", "調査", "--label", "Bug")
    wq("add", "b", "--kind", "manage", "--label", "Bug", "--label", "調査")
    wq("close", "2")
    wq("label", "edit", "Bug", "--add-link", "https://example.com/bugs")


@pytest.mark.usefixtures("bugs")
def test_rename_renames_the_label_of_every_task_in_one_commit(wq: Callable, data: Path, git: Git) -> None:
    """``wq label rename`` puts the new name in place on open and closed tasks and in ``labels.yml``, without history."""
    count = commit_count(git, data)
    history = [history_lines(data, 1), history_lines(data, 2)]

    result = wq("label", "rename", "Bug", "バグ")

    assert (result.code, result.out) == (0, "名前を変えました: ラベル Bug → バグ（2 件のタスク、0 件のメモ）\n")
    assert (task_labels(wq, 1), task_labels(wq, 2)) == (["調査", "バグ"], ["バグ", "調査"])
    assert (data / "labels.yml").read_text(encoding="utf-8") == "バグ:\n  links:\n  - {url: 'https://example.com/bugs'}\n"
    assert commit_count(git, data) == count + 1
    assert git(data, "log", "-1", "--format=%s") == "label rename Bug → バグ\n"
    assert [history_lines(data, 1), history_lines(data, 2)] == history


@pytest.mark.usefixtures("bugs")
def test_rename_json_has_the_new_label_and_the_tasks(wq: Callable) -> None:
    """``--json`` prints the label after the rename and the IDs of the tasks changed."""
    result = wq("label", "rename", "Bug", "バグ", "--json")

    assert json.loads(result.out) == {
        "label": {"name": "バグ", "count": 2, "note_count": 0, "links": [{"url": "https://example.com/bugs", "title": None}], "color": None},
        "tasks": [1, 2],
        "notes": [],
    }


@pytest.mark.usefixtures("bugs")
def test_rename_to_a_name_of_only_dots_exits_with_1(wq: Callable, data: Path, git: Git) -> None:
    """A new name that is exactly ``..`` is an error, writing nothing."""
    count = commit_count(git, data)

    result = wq("label", "rename", "Bug", "..")

    assert (result.code, result.err) == (1, "ラベルを「.」や「..」だけにはできません: ..\n")
    assert commit_count(git, data) == count
    assert task_labels(wq, 1) == ["調査", "Bug"]


@pytest.fixture
def two_bugs(wq: Callable) -> None:
    """Make ``bug`` (link A, no color) and ``バグ`` (link B, ``#d73a4a``), and task 1 with both."""
    wq("label", "edit", "bug", "--add-link", "https://a", "A")
    wq("label", "edit", "バグ", "--add-link", "https://b", "B", "--color", "#d73a4a")
    wq("add", "a", "--kind", "manage", "--label", "bug", "--label", "バグ")


@pytest.mark.usefixtures("two_bugs")
def test_rename_to_an_existing_name_needs_merge(wq: Callable, data: Path, git: Git) -> None:
    """Without ``--merge``, a name that is already a label exits with 1 and writes nothing."""
    count = commit_count(git, data)

    result = wq("label", "rename", "bug", "バグ")

    assert (result.code, result.err) == (1, "ラベル バグ はもうあります。まとめるには --merge を付けてください\n")
    assert commit_count(git, data) == count
    assert task_labels(wq, 1) == ["bug", "バグ"]


@pytest.mark.usefixtures("two_bugs")
def test_rename_with_merge_makes_one_label(wq: Callable, data: Path, git: Git) -> None:
    """``--merge`` leaves one ``バグ`` on the task, its links then those of ``bug``, and its color."""
    result = wq("label", "rename", "bug", "バグ", "--merge")

    assert (result.code, result.out) == (0, "まとめました: ラベル bug → バグ（1 件のタスク、0 件のメモ）\n")
    assert task_labels(wq, 1) == ["バグ"]
    assert (data / "labels.yml").read_text(encoding="utf-8") == (
        "バグ:\n  links:\n  - {url: 'https://b', title: B}\n  - {url: 'https://a', title: A}\n  color: '#d73a4a'\n"
    )
    assert git(data, "log", "-1", "--format=%s") == "label merge bug → バグ\n"


@pytest.mark.usefixtures("bugs")
def test_delete_without_yes_writes_nothing(wq: Callable, data: Path, git: Git) -> None:
    """Without ``--yes``, ``wq label delete`` exits with 1 naming how many tasks have the label."""
    count = commit_count(git, data)

    result = wq("label", "delete", "調査")

    assert (result.code, result.err) == (1, "ラベル 調査 は 2 件のタスクと 0 件のメモに付いています。削除するには --yes を付けてください\n")
    assert commit_count(git, data) == count
    assert task_labels(wq, 1) == ["調査", "Bug"]


@pytest.mark.usefixtures("bugs")
def test_delete_with_yes_takes_the_label_off_every_task(wq: Callable, data: Path, git: Git) -> None:
    """``--yes`` takes the label off every task and out of ``labels.yml`` in one commit."""
    result = wq("label", "delete", "調査", "--yes")

    assert (result.code, result.out) == (0, "削除しました: ラベル 調査（2 件のタスク、0 件のメモから外しました）\n")
    assert (task_labels(wq, 1), task_labels(wq, 2)) == (["Bug"], ["Bug"])
    assert git(data, "log", "-1", "--format=%s") == "label delete 調査\n"

    assert json.loads(wq("label", "delete", "Bug", "--yes", "--json").out) == {"name": "Bug", "tasks": [1, 2], "notes": []}
    assert (data / "labels.yml").read_text(encoding="utf-8") == "{}\n"


def test_delete_needs_yes_even_for_a_label_no_task_has(wq: Callable, data: Path) -> None:
    """A label only in ``labels.yml`` also needs ``--yes``, with a count of 0."""
    wq("label", "edit", "色", "--color", "#d73a4a")

    result = wq("label", "delete", "色")

    assert (result.code, result.err) == (1, "ラベル 色 は 0 件のタスクと 0 件のメモに付いています。削除するには --yes を付けてください\n")
    assert json.loads(wq("label", "show", "色", "--json").out)["label"]["color"] == "#d73a4a"


@pytest.mark.parametrize("args", [["delete", "無い"], ["delete", "無い", "--yes"], ["rename", "無い", "バグ"]])
def test_delete_or_rename_of_a_label_nowhere_exits_with_1(wq: Callable, args: list[str]) -> None:
    """A label that no task has and ``labels.yml`` does not hold is an error, with ``--yes`` or without."""
    wq("add", "a", "--kind", "manage", "--label", "バグ")

    result = wq("label", *args)

    assert (result.code, result.err) == (1, "ラベル 無い がありません\n")


def test_labels_only_notes_have_are_listed_renamed_and_deleted_with_their_counts(
    wq: Callable, data: Path, git: Git
) -> None:
    """A label only notes have is listed with its note count, renamed, and deleted; outputs name the notes."""
    wq("add", "t", "--kind", "implement", "--label", "会議")
    wq("note", "add", "a", "--label", "会議")
    wq("note", "add", "b", "--label", "会議", "--label", "設計")
    count = commit_count(git, data)

    assert wq("label", "list").out == "NAME  COUNT  NOTES  COLOR  LINKS\n会議  1      2      -      0\n設計  0      1      -      0\n"
    assert wq("label", "show", "設計").out == "NAME:  設計\nCOUNT: 0\nNOTES: 1\nCOLOR: -\nLINKS: -\n"
    assert wq("label", "rename", "設計", "仕様").out == "名前を変えました: ラベル 設計 → 仕様（0 件のタスク、1 件のメモ）\n"
    renamed = json.loads(wq("label", "rename", "会議", "定例", "--json").out)
    assert (renamed["label"]["note_count"], renamed["tasks"], renamed["notes"]) == (2, [1], [1, 2])
    refused = wq("label", "delete", "定例")
    assert (refused.code, refused.err) == (1, "ラベル 定例 は 1 件のタスクと 2 件のメモに付いています。削除するには --yes を付けてください\n")
    assert json.loads(wq("label", "delete", "仕様", "--yes", "--json").out) == {"name": "仕様", "tasks": [], "notes": [2]}
    assert wq("label", "delete", "定例", "--yes").out == "削除しました: ラベル 定例（1 件のタスク、2 件のメモから外しました）\n"
    assert commit_count(git, data) == count + 4
    assert json.loads(wq("note", "show", "2", "--json").out)["note"]["labels"] == []
