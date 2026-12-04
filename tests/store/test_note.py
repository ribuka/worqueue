"""Tests of reading and writing note files and of checking people's names."""

from dataclasses import replace
from datetime import date, datetime
from pathlib import Path

import pytest

from worqueue.store.errors import WorqueueError
from worqueue.store.note import (
    Note,
    all_notes,
    check_person,
    existing_note,
    note_ids,
    note_path,
    read_note,
    write_note,
)
from worqueue.store.task import Link


def make_note(now: datetime, **changes: object) -> Note:
    """Return note 12 created at ``now`` with every field set, changed by ``changes``."""
    note = Note(
        id=12,
        title="案件X 定例",
        date=date(2026, 12, 4),
        people=("佐藤", "鈴木"),
        bucket="案件X",
        labels=("設計",),
        tasks=(42, 45),
        links=(Link("https://example.com/mail/1", "招集メール"),),
        archived=False,
        created=now.isoformat(),
        body="API の命名をそろえる方針で合意。",
    )
    return replace(note, **changes)


def test_write_note_writes_the_documented_form(data: Path, now: datetime) -> None:
    """Every key is written in its order, the links in flow style, and the body between two newlines."""
    path = write_note(data, make_note(now))

    assert path == data / "notes" / "12.md"
    assert path.read_bytes().decode("utf-8") == (
        "---\n"
        "title: 案件X 定例\n"
        "date: 2026-12-04\n"
        "people: [佐藤, 鈴木]\n"
        "bucket: 案件X\n"
        "labels: [設計]\n"
        "tasks: [42, 45]\n"
        "links:\n"
        "- {url: 'https://example.com/mail/1', title: 招集メール}\n"
        "archived: false\n"
        f"created: '{now.isoformat()}'\n"
        "---\n"
        "\n"
        "API の命名をそろえる方針で合意。\n"
    )


def test_write_note_without_values_writes_null_empty_lists_and_one_newline(data: Path, now: datetime) -> None:
    """Empty fields are still written, and an empty body is a single newline."""
    note = make_note(now, people=(), bucket=None, labels=(), tasks=(), links=(), archived=True, body="")

    text = write_note(data, note).read_text(encoding="utf-8")

    assert "people: []\nbucket: null\nlabels: []\ntasks: []\nlinks: []\narchived: true\n" in text
    assert text.endswith("---\n\n")


@pytest.mark.parametrize(
    "changes",
    [
        {},
        {"people": (), "bucket": None, "labels": (), "tasks": (), "links": (), "archived": True, "body": ""},
        {"body": "1 行目\n\n- 項目\n---\n2 行目"},
    ],
    ids=["all", "empty", "body-with-a-fence"],
)
def test_read_note_returns_what_was_written(data: Path, now: datetime, changes: dict) -> None:
    """Writing and reading a note gives the same note, with all fields or empty ones."""
    note = make_note(now, **changes)
    write_note(data, note)

    assert read_note(data, 12) == note


def test_read_note_strips_the_body_and_takes_unquoted_created(data: Path, now: datetime) -> None:
    """The body is the Markdown after the front matter stripped; YAML's datetime is kept as an ISO string."""
    write_note(data, make_note(now))
    path = note_path(data, 12)
    text = path.read_text(encoding="utf-8").replace(f"'{now.isoformat()}'", now.isoformat())
    path.write_text(text.replace("\nAPI", "\n\n  API") + "\n\n", encoding="utf-8")

    note = read_note(data, 12)

    assert (note.body, note.created) == ("API の命名をそろえる方針で合意。", now.isoformat())


def test_read_note_accepts_ids_of_tasks_without_a_file(data: Path, now: datetime) -> None:
    """A related task deleted by hand is no error: the note keeps its ID."""
    write_note(data, make_note(now, tasks=(999,)))

    assert read_note(data, 12).tasks == (999,)


@pytest.mark.parametrize(
    "key", ["title", "date", "people", "bucket", "labels", "tasks", "links", "archived", "created"]
)
def test_read_note_rejects_a_missing_key(data: Path, now: datetime, key: str) -> None:
    """Every key is required, ``bucket`` and the lists too."""
    write_note(data, make_note(now))
    path = note_path(data, 12)
    lines = path.read_text(encoding="utf-8").split("\n")
    start = next(i for i, line in enumerate(lines) if line.startswith(f"{key}:"))
    end = start + 2 if key == "links" else start + 1
    path.write_text("\n".join(lines[:start] + lines[end:]), encoding="utf-8")

    with pytest.raises(WorqueueError, match=rf"^notes/12\.md: front matter にキーがありません: {key}$"):
        read_note(data, 12)


@pytest.mark.parametrize(
    ("old", "new", "key"),
    [
        ("archived: false", "archived: false\nowner: me", "未知のキー"),
        ("title: 案件X 定例", "title: ''", "title"),
        ("title: 案件X 定例", 'title: "前半\\r後半"', "title"),
        ("title: 案件X 定例", 'title: "前半\\n後半"', "title"),
        ("date: 2026-12-04", "date: 2026/12/04", "date"),
        ("date: 2026-12-04", "date: 2026-12-04 10:00:00", "date"),
        ("date: 2026-12-04", "date: null", "date"),
        ("date: 2026-12-04", "date: 2026-12-32", "YAML"),
        ("people: [佐藤, 鈴木]", "people: ['佐藤,鈴木']", "people"),
        ("people: [佐藤, 鈴木]", "people: [佐藤, 佐藤]", "people"),
        ("people: [佐藤, 鈴木]", "people: [' 佐藤']", "people"),
        ("people: [佐藤, 鈴木]", "people: ['']", "people"),
        ("people: [佐藤, 鈴木]", "people: 佐藤", "people"),
        ("bucket: 案件X", "bucket: None", "bucket"),
        ("bucket: 案件X", "bucket: 'a,b'", "bucket"),
        ("labels: [設計]", "labels: [設計, 設計]", "labels"),
        ("tasks: [42, 45]", "tasks: [42, 42]", "tasks"),
        ("tasks: [42, 45]", "tasks: [a]", "tasks"),
        ("tasks: [42, 45]", "tasks: [true]", "tasks"),
        ("tasks: [42, 45]", "tasks: [1.5]", "tasks"),
        ("tasks: [42, 45]", "tasks: 42", "tasks"),
        ("- {url: 'https://example.com/mail/1', title: 招集メール}", "- {url: 'mail'}", "links"),
        ("archived: false", "archived: 'no'", "archived"),
        ("archived: false", "archived: 0", "archived"),
        ("archived: false", "archived: null", "archived"),
    ],
)
def test_read_note_rejects_an_invalid_value(data: Path, now: datetime, old: str, new: str, key: str) -> None:
    """A value against its rule is an error that names the file and the key."""
    write_note(data, make_note(now))
    path = note_path(data, 12)
    text = path.read_text(encoding="utf-8")
    assert old in text
    path.write_text(text.replace(old, new), encoding="utf-8")

    with pytest.raises(WorqueueError, match=r"^notes/12\.md: ") as excinfo:
        read_note(data, 12)
    assert key in str(excinfo.value)


def test_read_note_rejects_created_without_a_time_zone(data: Path, now: datetime) -> None:
    """``created`` needs a time zone."""
    write_note(data, make_note(now, created="2026-12-04T18:00:00"))

    with pytest.raises(WorqueueError, match=r"^notes/12\.md: created は"):
        read_note(data, 12)


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("title: x\n", "front matter（先頭の ---）がありません"),
        ("---\ntitle: x\n", "front matter が閉じていません"),
    ],
)
def test_read_note_rejects_a_broken_front_matter(data: Path, text: str, message: str) -> None:
    """A file without a closed front matter is an error that names the file."""
    path = note_path(data, 3)
    path.parent.mkdir(parents=True)
    path.write_text(text, encoding="utf-8")

    with pytest.raises(WorqueueError, match=rf"^notes/3\.md: {message}"):
        read_note(data, 3)


def test_read_note_reports_a_missing_file(data: Path) -> None:
    """``read_note`` names the missing file; ``existing_note`` says the note does not exist."""
    with pytest.raises(WorqueueError, match=r"メモ 7 のファイルがありません: notes/7\.md"):
        read_note(data, 7)
    with pytest.raises(WorqueueError, match=r"^メモ 7 がありません$"):
        existing_note(data, 7)


def test_note_ids_and_all_notes_read_numbered_files_only(data: Path, now: datetime) -> None:
    """Files not named ``<digits>.md`` are not notes; ``all_notes`` reads the largest ID first."""
    assert (note_ids(data), all_notes(data)) == ([], [])
    for note_id in (2, 10, 1):
        write_note(data, make_note(now, id=note_id))
    (data / "notes" / "memo.md").write_text("", encoding="utf-8")

    assert sorted(note_ids(data)) == [1, 2, 10]
    assert [note.id for note in all_notes(data)] == [10, 2, 1]


def test_summary_and_brief_are_the_documented_json(now: datetime) -> None:
    """The note's JSON has no body; the short one has the ID, title, date, and archived."""
    note = make_note(now)

    assert note.summary() == {
        "id": 12,
        "title": "案件X 定例",
        "date": "2026-12-04",
        "people": ["佐藤", "鈴木"],
        "bucket": "案件X",
        "labels": ["設計"],
        "tasks": [42, 45],
        "links": [{"url": "https://example.com/mail/1", "title": "招集メール"}],
        "archived": False,
        "created": now.isoformat(),
    }
    assert note.brief() == {"id": 12, "title": "案件X 定例", "date": "2026-12-04", "archived": False}


@pytest.mark.parametrize(
    ("name", "message"),
    [
        ("  ", "人の名前が空です"),
        ("佐\n藤", "人の名前に改行は入れられません"),
        ("佐\r藤", "人の名前に改行は入れられません"),
        ("佐藤, 鈴木", "人の名前に「,」は入れられません: 佐藤, 鈴木"),
    ],
)
def test_check_person_rejects_an_invalid_name(name: str, message: str) -> None:
    """Empty, a line break, and ``,`` are refused, in this order."""
    with pytest.raises(WorqueueError, match=f"^{message}$"):
        check_person(name)


@pytest.mark.parametrize("name", [".", "..", "None", "a/b", "Sato San"])
def test_check_person_strips_and_accepts_other_names(name: str) -> None:
    """Dots, ``None``, and inner spaces are names (no path holds them); surrounding whitespace is removed."""
    assert check_person(f" {name} ") == name
