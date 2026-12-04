"""Tests of the operations on the labels of data/: reading, writing, and committing."""

import re
from collections.abc import Callable
from dataclasses import replace
from datetime import datetime
from pathlib import Path

import pytest

from worqueue.store.errors import LabelExistsError, StaleError, WorqueueError
from worqueue.store.label_ops import (
    Label,
    LabelEdit,
    delete_label,
    edit_label,
    existing_label,
    list_labels,
    rename_label,
    show_label,
)
from worqueue.store.labels import LabelSettings
from worqueue.store.note import read_note
from worqueue.store.note_ops import NewNote, NoteEdit, add_note, edit_note
from worqueue.store.ops import (
    NewTask,
    add_task,
    close_task,
)
from worqueue.store.task import Link, read_task
from worqueue.store.versions import FileVersion, file_version

Git = Callable[..., str]


def add(data: Path, now: datetime, title: str = "タスク", **fields: object) -> int:
    """Create a task with ``add_task`` and return its ID."""
    task, _ = add_task(data, replace(NewTask(title=title, kind="implement"), **fields), now)
    return task.id


def commit_count(git: Git, repo: Path) -> int:
    """Return the number of commits on HEAD."""
    return int(git(repo, "rev-list", "--count", "HEAD"))


def test_edit_label_writes_labels_yml_in_one_commit_without_touching_tasks(data: Path, now: datetime, git: Git) -> None:
    """Changing a label's links writes only ``labels.yml`` and commits it; the label needs no task."""
    add(data, now, labels=("バグ",))
    before = (data / "tasks" / "1.md").read_text(encoding="utf-8")

    settings, changed = edit_label(data, " バグ ", LabelEdit(add_links=(Link(" https://a ", "一覧"), Link("C:\\x"))))
    edit_label(data, "設計", LabelEdit(add_links=(Link("C:\\design"),)))

    assert (settings, changed) == (LabelSettings((Link("https://a", "一覧"), Link("C:\\x"))), ("links",))
    assert git(data, "log", "-2", "--format=%s") == "label 設計: リンクを変更\nlabel バグ: リンクを変更\n"
    assert git(data, "show", "--name-only", "--format=", "HEAD").split() == ["labels.yml"]
    assert (data / "tasks" / "1.md").read_text(encoding="utf-8") == before


def test_edit_label_changing_nothing_writes_nothing(data: Path, now: datetime, git: Git) -> None:
    """Adding a link that is already there as it is, removing one that is not, or the same color commits nothing."""
    edit_label(data, "バグ", LabelEdit(add_links=(Link("https://a", "一覧"),), color="#d73a4a"))
    count = commit_count(git, data)

    assert edit_label(data, "バグ", LabelEdit(add_links=(Link("https://a", "一覧"),), color="#D73A4A")) == (
        LabelSettings((Link("https://a", "一覧"),), "#d73a4a"),
        (),
    )
    assert edit_label(data, "調査", LabelEdit(remove_links=("https://b",), clear_color=True)) == (LabelSettings(), ())
    assert commit_count(git, data) == count
    assert not (data / "labels.yml").read_text(encoding="utf-8").count("調査")


@pytest.mark.parametrize(
    ("change", "expected"),
    [
        (LabelEdit(add_links=(Link("https://a", "新しい名前"),)), (Link("https://a", "新しい名前"), Link("C:\\x"))),
        (LabelEdit(remove_links=("https://a",)), (Link("C:\\x"),)),
        (LabelEdit(clear_links=True, add_links=(Link("https://b"),)), (Link("https://b"),)),
        (LabelEdit(links=(Link("https://b"), Link("C:\\x", "x"), Link("https://a"))), (Link("https://a"), Link("C:\\x", "x"), Link("https://b"))),
    ],
    ids=["retitle", "remove", "replace", "whole"],
)  # fmt: skip
def test_edit_label_changes_the_links_as_wq_edit_does(data: Path, change: LabelEdit, expected: tuple) -> None:
    """The links change as a task's links do: a location added again takes the new name where it is."""
    edit_label(data, "バグ", LabelEdit(add_links=(Link("https://a", "一覧"), Link("C:\\x"))))

    assert edit_label(data, "バグ", change) == (LabelSettings(expected), ("links",))
    assert list_labels(data) == [Label("バグ", 0, 0, expected, None)]


def test_edit_label_sets_and_takes_out_the_color_with_the_links_in_one_commit(data: Path, git: Git) -> None:
    """A color is written in lower case with the links in one commit; taking it out keeps the links."""
    settings, changed = edit_label(data, "バグ", LabelEdit(add_links=(Link("https://a"),), color="#0E8A16"))

    assert (settings, changed) == (LabelSettings((Link("https://a"),), "#0e8a16"), ("links", "color"))
    assert git(data, "log", "-1", "--format=%s") == "label バグ: リンクを変更、色を変更\n"

    assert edit_label(data, "バグ", LabelEdit(color="#d73a4a")) == (LabelSettings((Link("https://a"),), "#d73a4a"), ("color",))
    assert git(data, "log", "-1", "--format=%s") == "label バグ: 色を変更\n"
    assert edit_label(data, "バグ", LabelEdit(clear_color=True)) == (LabelSettings((Link("https://a"),)), ("color",))
    assert (data / "labels.yml").read_text(encoding="utf-8") == "バグ:\n  links:\n  - {url: 'https://a'}\n"


def test_edit_label_removing_the_last_link_takes_the_label_out(data: Path, git: Git) -> None:
    """A label whose last link is removed leaves ``labels.yml``, which is ``{}`` when no label is left."""
    edit_label(data, "バグ", LabelEdit(add_links=(Link("https://a"),)))

    edit_label(data, "バグ", LabelEdit(clear_links=True))

    assert (data / "labels.yml").read_text(encoding="utf-8") == "{}\n"
    assert git(data, "status", "--porcelain") == ""


def test_edit_label_keeps_a_label_with_only_a_color(data: Path) -> None:
    """A label without links but with a color stays in ``labels.yml``, without a ``links`` key."""
    edit_label(data, "バグ", LabelEdit(add_links=(Link("https://a"),), color="#d73a4a"))

    edit_label(data, "バグ", LabelEdit(clear_links=True))

    assert (data / "labels.yml").read_text(encoding="utf-8") == "バグ: {color: '#d73a4a'}\n"
    assert show_label(data, "バグ") == Label("バグ", 0, 0, (), "#d73a4a")


@pytest.mark.parametrize(
    ("name", "change", "message"),
    [
        ("a,b", LabelEdit(add_links=(Link("https://a"),)), "ラベルに「,」は入れられません: a,b"),
        ("バグ", LabelEdit(add_links=(Link("relative"),)), "リンクは http(s):// の URL か絶対パスにしてください: relative"),
        ("バグ", LabelEdit(remove_links=("relative",)), "リンクは http(s):// の URL か絶対パスにしてください: relative"),
        ("バグ", LabelEdit(add_links=(Link("https://a"),), remove_links=(" https://a",)), "リンク https://a を足しつつ外すことはできません"),
        ("バグ", LabelEdit(color="red"), "色は #rrggbb の形にしてください: red"),
        ("バグ", LabelEdit(color="#fff"), "色は #rrggbb の形にしてください: #fff"),
    ],
    ids=["name", "add", "remove", "both", "color-name", "short-color"],
)  # fmt: skip
def test_edit_label_refuses_invalid_input_writing_nothing(data: Path, name: str, change: LabelEdit, message: str) -> None:
    """An invalid name, link, or color, or a location both added and removed, is an error before anything is written."""
    with pytest.raises(WorqueueError, match=f"^{re.escape(message)}$"):
        edit_label(data, name, change)

    assert not data.exists()


def test_edit_label_refuses_a_stale_labels_yml(data: Path, git: Git) -> None:
    """A ``labels.yml`` changed after the caller read it is ``StaleError``, and nothing is written."""
    edit_label(data, "バグ", LabelEdit(add_links=(Link("https://a"),)))
    path = data / "labels.yml"
    read = file_version(path)
    edit_label(data, "設計", LabelEdit(add_links=(Link("https://b"),)))
    count = commit_count(git, data)

    with pytest.raises(StaleError, match=r"^labels\.yml は画面を読み込んだ後に変わりました"):
        edit_label(data, "バグ", LabelEdit(links=()), expected=(FileVersion(path, read),))

    assert commit_count(git, data) == count


def test_edit_label_refuses_contradicting_options(data: Path) -> None:
    """Removing and clearing, the whole list with another option, or a color and none is a caller's mistake."""
    with pytest.raises(ValueError, match="remove_links and clear_links"):
        edit_label(data, "バグ", LabelEdit(remove_links=("https://a",), clear_links=True))
    with pytest.raises(ValueError, match="links with another links option"):
        edit_label(data, "バグ", LabelEdit(links=(), clear_links=True))
    with pytest.raises(ValueError, match="color and clear_color"):
        edit_label(data, "バグ", LabelEdit(color="#d73a4a", clear_color=True))


def test_list_labels_has_the_labels_of_tasks_and_of_labels_yml(data: Path, now: datetime) -> None:
    """Labels only in ``labels.yml`` have a count of 0; all are in the order of the names."""
    add(data, now, labels=("バグ", "調査"))
    add(data, now, labels=("バグ",))
    edit_label(data, "設計", LabelEdit(add_links=(Link("C:\\design"),)))
    edit_label(data, "バグ", LabelEdit(add_links=(Link("https://a"),)))
    edit_label(data, "色", LabelEdit(color="#d73a4a"))

    assert list_labels(data) == [
        Label("バグ", 2, 0, (Link("https://a"),), None),
        Label("色", 0, 0, (), "#d73a4a"),
        Label("設計", 0, 0, (Link("C:\\design"),), None),
        Label("調査", 1, 0, (), None),
    ]
    assert list_labels(data)[0].summary() == {
        "name": "バグ",
        "count": 2,
        "note_count": 0,
        "links": [{"url": "https://a", "title": None}],
        "color": None,
    }


def test_show_label_has_any_name_even_one_nowhere(data: Path, now: datetime) -> None:
    """``show_label`` counts the tasks with the name and reads its links and color; an unknown name has 0 and none."""
    add(data, now, labels=("バグ",))
    edit_label(data, "バグ", LabelEdit(add_links=(Link("https://a"),), color="#d73a4a"))

    assert show_label(data, " バグ ") == Label("バグ", 1, 0, (Link("https://a"),), "#d73a4a")
    assert show_label(data, "無い") == Label("無い", 0, 0, (), None)
    with pytest.raises(WorqueueError, match="^ラベルが空です$"):
        show_label(data, " ")


def test_existing_label_refuses_a_name_nowhere(data: Path, now: datetime) -> None:
    """``existing_label`` is ``show_label`` for a label a task has or ``labels.yml`` holds, an error otherwise."""
    add(data, now, labels=("バグ",))
    edit_label(data, "設計", LabelEdit(color="#d73a4a"))

    assert existing_label(data, " バグ ") == Label("バグ", 1, 0, (), None)
    assert existing_label(data, "設計") == Label("設計", 0, 0, (), "#d73a4a")
    with pytest.raises(WorqueueError, match="^ラベル 無い がありません$"):
        existing_label(data, "無い")


@pytest.fixture
def bug_tasks(data: Path, now: datetime) -> tuple[int, int, int]:
    """Make an open task 1 and a closed task 2 with ``Bug`` (2 also ``調査``), a task 3 without, and a link of ``Bug``."""
    first = add(data, now, labels=("設計", "Bug", "調査"))
    second = add(data, now, labels=("Bug",))
    close_task(data, second, "done", None, now)
    third = add(data, now, labels=("調査",))
    edit_label(data, "Bug", LabelEdit(add_links=(Link("https://example.com/bugs", "一覧"),)))
    return first, second, third


def test_rename_label_renames_it_on_every_task_and_in_labels_yml_in_one_commit(
    data: Path, git: Git, bug_tasks: tuple[int, int, int]
) -> None:
    """Every task with the label (closed ones too) has the new name in its place, without a history entry."""
    first, second, third = bug_tasks
    before = {task_id: read_task(data, task_id).markdown for task_id in bug_tasks}
    count = commit_count(git, data)

    assert rename_label(data, " Bug ", " バグ ", merge=False) == ([first, second], [], False)

    assert read_task(data, first).labels == ("設計", "バグ", "調査")
    assert read_task(data, second).labels == ("バグ",)
    assert {task_id: read_task(data, task_id).markdown for task_id in bug_tasks} == before
    assert show_label(data, "バグ") == Label("バグ", 2, 0, (Link("https://example.com/bugs", "一覧"),), None)
    assert "Bug" not in (data / "labels.yml").read_text(encoding="utf-8")
    assert commit_count(git, data) == count + 1
    assert git(data, "log", "-1", "--format=%s") == "label rename Bug → バグ\n"
    assert sorted(git(data, "show", "--name-only", "--format=", "HEAD").split()) == [
        "labels.yml",
        f"tasks/{first}.md",
        f"tasks/{second}.md",
    ]
    assert git(data, "status", "--porcelain") == ""
    assert read_task(data, third).labels == ("調査",)


def test_rename_label_only_on_tasks_leaves_labels_yml_alone(data: Path, git: Git, bug_tasks: tuple[int, int, int]) -> None:
    """A label only on tasks renames them; ``labels.yml``, which does not hold it, is not written."""
    first, second, third = bug_tasks

    assert rename_label(data, "調査", "investigation", merge=False) == ([first, third], [], False)

    assert git(data, "show", "--name-only", "--format=", "HEAD").split() == [f"tasks/{first}.md", f"tasks/{third}.md"]
    assert read_task(data, first).labels == ("設計", "Bug", "investigation")
    assert read_task(data, second).labels == ("Bug",)


def test_rename_label_to_the_same_name_writes_nothing(data: Path, git: Git, bug_tasks: tuple[int, int, int]) -> None:
    """The same name (after stripping) does nothing."""
    count = commit_count(git, data)

    assert rename_label(data, "Bug", " Bug ", merge=False) == ([], [], False)

    assert commit_count(git, data) == count


@pytest.fixture
def two_bugs(data: Path, now: datetime) -> int:
    """Make ``bug`` (link A, no color) and ``バグ`` (link B, ``#d73a4a``) and a task with ``バグ`` then ``bug``."""
    edit_label(data, "bug", LabelEdit(add_links=(Link("https://a", "A"), Link("https://b", "B 古い"))))
    edit_label(data, "バグ", LabelEdit(add_links=(Link("https://b", "B"),), color="#d73a4a"))
    return add(data, now, labels=("バグ", "調査", "bug"))


def test_rename_label_refuses_an_existing_name_without_merge(data: Path, git: Git, two_bugs: int) -> None:
    """A new name that is a label (of a task or of ``labels.yml``) is ``LabelExistsError`` without ``merge``."""
    count = commit_count(git, data)
    text = (data / "labels.yml").read_text(encoding="utf-8")

    with pytest.raises(LabelExistsError, match="^ラベル バグ はもうあります$"):
        rename_label(data, "bug", "バグ", merge=False)
    with pytest.raises(LabelExistsError, match="^ラベル 調査 はもうあります$"):
        rename_label(data, "bug", "調査", merge=False)

    assert commit_count(git, data) == count
    assert (data / "labels.yml").read_text(encoding="utf-8") == text
    assert read_task(data, two_bugs).labels == ("バグ", "調査", "bug")


def test_rename_label_with_merge_makes_one_label(data: Path, git: Git, two_bugs: int) -> None:
    """Merging keeps one ``バグ`` where it is, its links then those of ``bug`` it lacks, and its color."""
    assert rename_label(data, "bug", "バグ", merge=True) == ([two_bugs], [], True)

    assert read_task(data, two_bugs).labels == ("バグ", "調査")
    assert show_label(data, "バグ") == Label("バグ", 1, 0, (Link("https://b", "B"), Link("https://a", "A")), "#d73a4a")
    assert "bug" not in (data / "labels.yml").read_text(encoding="utf-8")
    assert git(data, "log", "-1", "--format=%s") == "label merge bug → バグ\n"


def test_rename_label_merging_into_a_label_without_a_color_takes_the_old_color(data: Path, now: datetime) -> None:
    """When the label merged into has no color, the merged label's color is kept."""
    edit_label(data, "bug", LabelEdit(color="#0e8a16"))
    add(data, now, labels=("バグ",))

    rename_label(data, "bug", "バグ", merge=True)

    assert show_label(data, "バグ") == Label("バグ", 1, 0, (), "#0e8a16")


def test_rename_label_with_merge_to_a_new_name_is_a_rename(data: Path, git: Git, bug_tasks: tuple[int, int, int]) -> None:
    """``merge`` with a name that is not a label renames, with the commit of a rename."""
    assert rename_label(data, "Bug", "バグ", merge=True) == ([bug_tasks[0], bug_tasks[1]], [], False)

    assert git(data, "log", "-1", "--format=%s") == "label rename Bug → バグ\n"


@pytest.mark.parametrize(
    ("old", "new", "message"),
    [("無い", "バグ", "ラベル 無い がありません"), ("Bug", "a,b", "ラベルに「,」は入れられません: a,b"), (" ", "バグ", "ラベルが空です")],
    ids=["missing", "invalid-new", "empty-old"],
)
def test_rename_label_refuses_a_missing_label_or_an_invalid_name(
    data: Path, git: Git, bug_tasks: tuple[int, int, int], old: str, new: str, message: str
) -> None:
    """A label that no task has and ``labels.yml`` does not hold, or an invalid name, writes nothing."""
    count = commit_count(git, data)

    with pytest.raises(WorqueueError, match=f"^{re.escape(message)}$"):
        rename_label(data, old, new, merge=False)

    assert commit_count(git, data) == count


def test_rename_label_refuses_a_stale_labels_yml(data: Path, git: Git, bug_tasks: tuple[int, int, int]) -> None:
    """A ``labels.yml`` changed after the caller read it is ``StaleError``, and nothing is written."""
    path = data / "labels.yml"
    read = file_version(path)
    edit_label(data, "設計", LabelEdit(color="#d73a4a"))
    count = commit_count(git, data)

    with pytest.raises(StaleError):
        rename_label(data, "Bug", "バグ", merge=False, expected=(FileVersion(path, read),))

    assert commit_count(git, data) == count
    assert read_task(data, bug_tasks[0]).labels == ("設計", "Bug", "調査")


def test_delete_label_takes_it_off_every_task_and_out_of_labels_yml_in_one_commit(
    data: Path, git: Git, bug_tasks: tuple[int, int, int]
) -> None:
    """Every task with the label (closed ones too) loses it without a history entry, and ``labels.yml`` loses it."""
    first, second, _ = bug_tasks
    before = {task_id: read_task(data, task_id).markdown for task_id in bug_tasks}
    count = commit_count(git, data)

    assert delete_label(data, " Bug ") == ([first, second], [])

    assert read_task(data, first).labels == ("設計", "調査")
    assert read_task(data, second).labels == ()
    assert {task_id: read_task(data, task_id).markdown for task_id in bug_tasks} == before
    assert (data / "labels.yml").read_text(encoding="utf-8") == "{}\n"
    assert commit_count(git, data) == count + 1
    assert git(data, "log", "-1", "--format=%s") == "label delete Bug\n"
    assert [label.name for label in list_labels(data)] == ["設計", "調査"]


def test_delete_label_of_labels_yml_only_writes_only_it(data: Path, git: Git) -> None:
    """A label that no task has, only in ``labels.yml``, is taken out of it alone."""
    edit_label(data, "色", LabelEdit(color="#d73a4a"))

    assert delete_label(data, "色") == ([], [])

    assert git(data, "show", "--name-only", "--format=", "HEAD").split() == ["labels.yml"]
    assert list_labels(data) == []


def test_delete_label_refuses_a_missing_label(data: Path, git: Git, bug_tasks: tuple[int, int, int]) -> None:
    """A label that no task has and ``labels.yml`` does not hold is an error, and nothing is written."""
    count = commit_count(git, data)

    with pytest.raises(WorqueueError, match="^ラベル 無い がありません$"):
        delete_label(data, "無い")

    assert commit_count(git, data) == count


def test_delete_label_refuses_a_stale_labels_yml(data: Path, git: Git, bug_tasks: tuple[int, int, int]) -> None:
    """A ``labels.yml`` changed after the caller read it is ``StaleError``, and nothing is written."""
    path = data / "labels.yml"
    read = file_version(path)
    edit_label(data, "設計", LabelEdit(color="#d73a4a"))

    with pytest.raises(StaleError):
        delete_label(data, "Bug", expected=(FileVersion(path, read),))

    assert read_task(data, bug_tasks[0]).labels == ("設計", "Bug", "調査")


def add_note_with(data: Path, now: datetime, **fields: object) -> int:
    """Create a note with ``add_note`` and return its ID."""
    return add_note(data, replace(NewNote(title="メモ"), **fields), now).id


def test_labels_count_the_notes_apart_and_include_names_only_notes_have(data: Path, now: datetime) -> None:
    """``note_count`` counts the notes (archived ones too); a name only notes have is a label."""
    add(data, now, labels=("バグ",))
    add_note_with(data, now, labels=("バグ", "会議"))
    archived = add_note_with(data, now, labels=("会議",))
    edit_note(data, archived, NoteEdit(archived=True), now)

    assert list_labels(data) == [Label("バグ", 1, 1, (), None), Label("会議", 0, 2, (), None)]
    assert show_label(data, "会議") == existing_label(data, "会議") == Label("会議", 0, 2, (), None)
    assert list_labels(data)[1].summary() == {"name": "会議", "count": 0, "note_count": 2, "links": [], "color": None}


def test_rename_label_renames_it_on_the_notes_too_in_one_commit(data: Path, now: datetime, git: Git) -> None:
    """A name only notes have can be renamed and merged; tasks and notes are written in one commit."""
    task = add(data, now, labels=("bug",))
    only_old = add_note_with(data, now, labels=("会議", "bug"))
    both = add_note_with(data, now, labels=("バグ", "bug"))
    count = commit_count(git, data)

    with pytest.raises(LabelExistsError, match="ラベル バグ はもうあります"):
        rename_label(data, "bug", "バグ", merge=False)
    assert rename_label(data, "bug", "バグ", merge=True) == ([task], [only_old, both], True)

    assert [read_note(data, i).labels for i in (only_old, both)] == [("会議", "バグ"), ("バグ",)]
    assert commit_count(git, data) == count + 1
    assert sorted(git(data, "show", "--name-only", "--format=", "HEAD").split()) == [
        f"notes/{only_old}.md",
        f"notes/{both}.md",
        f"tasks/{task}.md",
    ]
    assert rename_label(data, "会議", "定例", merge=False) == ([], [only_old], False)


def test_delete_label_takes_it_off_the_notes_too(data: Path, now: datetime, git: Git) -> None:
    """A name only notes have can be deleted; the notes changed are returned, the smallest first."""
    first = add_note_with(data, now, labels=("会議", "設計"))
    second = add_note_with(data, now, labels=("会議",))
    count = commit_count(git, data)

    assert delete_label(data, "会議") == ([], [first, second])

    assert [read_note(data, i).labels for i in (first, second)] == [("設計",), ()]
    assert commit_count(git, data) == count + 1
    assert git(data, "log", "-1", "--format=%s") == "label delete 会議\n"
