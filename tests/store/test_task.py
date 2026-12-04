"""Tests of reading and writing task files."""

from dataclasses import replace
from datetime import date, datetime
from pathlib import Path

import pytest

from worqueue.store.errors import WorqueueError
from worqueue.store.task import (
    Link,
    Task,
    append_history,
    body_of,
    check_bucket,
    check_label,
    check_link,
    checked_links,
    history_of,
    initial_markdown,
    read_task,
    replace_body,
    task_ids,
    task_path,
    write_task,
)


def make_task(now: datetime, **changes: object) -> Task:
    """Return a task created at ``now`` with every field set, changed by ``changes``."""
    task = Task(
        id=42,
        title="API の設計をレビューする",
        status="todo",
        kind="manage",
        assignee="me",
        bucket=None,
        due=date(2026, 11, 27),
        depends_on=(38,),
        labels=(),
        links=(),
        created="2026-11-24T09:10:00+09:00",
        markdown=initial_markdown("API のエンドポイントの命名をそろえる。", now),
    )
    return replace(task, **changes)


def test_write_task_writes_the_documented_form(data: Path, now: datetime) -> None:
    """``write_task`` writes the documented form."""
    write_task(data, make_task(now))

    stamp = now.strftime("%Y-%m-%d %H:%M")
    assert task_path(data, 42).read_bytes().decode("utf-8") == (
        "---\n"
        "title: API の設計をレビューする\n"
        "status: todo\n"
        "kind: manage\n"
        "assignee: me\n"
        "bucket: null\n"
        "due: 2026-11-27\n"
        "depends_on: [38]\n"
        "labels: []\n"
        "links: []\n"
        "created: '2026-11-24T09:10:00+09:00'\n"
        "---\n"
        "\n"
        "API のエンドポイントの命名をそろえる。\n"
        "\n"
        "## 履歴\n"
        "\n"
        f"- {stamp} 作成\n"
    )


def test_write_task_without_values_writes_null_and_empty_list(data: Path, now: datetime) -> None:
    """``write_task`` without values writes null and empty list."""
    write_task(data, make_task(now, due=None, depends_on=(), markdown=initial_markdown("", now)))

    text = task_path(data, 42).read_text(encoding="utf-8")
    assert "due: null\n" in text
    assert "depends_on: []\n" in text
    assert "labels: []\n" in text
    assert "---\n\n## 履歴\n\n- " in text


def test_read_task_returns_what_was_written(data: Path, now: datetime) -> None:
    """``read_task`` returns what was written."""
    task = make_task(now)
    write_task(data, task)

    assert read_task(data, 42) == task


def test_read_task_returns_the_labels_that_were_written(data: Path, now: datetime) -> None:
    """Label names YAML would read as other values come back as the same strings, in their order."""
    task = make_task(now, labels=("バグ", "a: b", "123", "yes", "null", "[x]", "調査 中"))
    write_task(data, task)

    assert read_task(data, 42) == task


def test_read_task_takes_a_file_without_labels_as_none(data: Path, now: datetime) -> None:
    """A file written before labels existed is read with no labels."""
    write_task(data, make_task(now))
    path = task_path(data, 42)
    path.write_text(path.read_text(encoding="utf-8").replace("labels: []\n", ""), encoding="utf-8")

    assert read_task(data, 42).labels == ()


@pytest.mark.parametrize(
    "labels",
    ["バグ", "null", "[1]", "['']", "[' ']", "[' バグ']", "['バグ ']", "['a,b']", '["a\\nb"]', '["a\\rb"]', "[バグ, バグ]",
     "['.']", "['..']"],
    ids=["not-a-list", "null", "not-a-string", "empty", "blank", "leading-space", "trailing-space", "comma", "newline",
         "carriage-return", "duplicate", "dot", "dot-dot"],
)  # fmt: skip
def test_read_task_rejects_invalid_labels(data: Path, now: datetime, labels: str) -> None:
    """Labels that are not distinct names as ``check_label`` returns them are an error naming the file."""
    write_task(data, make_task(now))
    path = task_path(data, 42)
    path.write_text(path.read_text(encoding="utf-8").replace("labels: []", f"labels: {labels}"), encoding="utf-8")

    with pytest.raises(WorqueueError, match=r"^tasks/42\.md: labels は") as excinfo:
        read_task(data, 42)
    assert "「,」と改行を含まず「.」「..」でない空でない文字列のリスト（重複なし）にしてください" in str(excinfo.value)


@pytest.mark.parametrize(
    ("name", "message"),
    [("", "ラベルが空です"), (" \t", "ラベルが空です"), ("a\nb", "ラベルに改行は入れられません"),
     ("a\rb", "ラベルに改行は入れられません"), (" a,b ", "ラベルに「,」は入れられません: a,b"),
     (" .., ", "ラベルに「,」は入れられません: ..,"), (".", "ラベルを「.」や「..」だけにはできません: ."),
     ("..", "ラベルを「.」や「..」だけにはできません: .."), (" . ", "ラベルを「.」や「..」だけにはできません: .")],
    ids=["empty", "blank", "newline", "carriage-return", "comma", "comma-before-dots", "dot", "dot-dot", "spaced-dot"],
)  # fmt: skip
def test_check_label_rejects_an_invalid_name(name: str, message: str) -> None:
    """``check_label`` refuses an empty name, a line break, a comma, and a name that is exactly ``.`` or ``..``."""
    with pytest.raises(WorqueueError) as excinfo:
        check_label(name)
    assert str(excinfo.value) == message


@pytest.mark.parametrize("name", ["...", ".a", "a.", "a/..", "../a", "a.b"])
def test_check_label_accepts_a_name_with_dots_that_is_not_only_dots(name: str) -> None:
    """Only a name that is exactly ``.`` or ``..`` is refused; other names with ``.`` pass unchanged."""
    assert check_label(name) == name


def test_check_label_strips_the_name_and_keeps_case_and_inner_spaces() -> None:
    """``check_label`` removes surrounding whitespace only."""
    assert check_label("  Bug 調査 ") == "Bug 調査"


@pytest.mark.parametrize("bucket", ["案件X", "a: b", "123", "null", "none", "a/b"])
def test_read_task_returns_the_bucket_that_was_written(data: Path, now: datetime, bucket: str) -> None:
    """A bucket name YAML would read as another value comes back as the same string, after ``assignee``."""
    task = make_task(now, bucket=bucket)
    write_task(data, task)

    assert read_task(data, 42) == task
    lines = task_path(data, 42).read_text(encoding="utf-8").split("\n")
    assert lines[lines.index("assignee: me") + 1].startswith("bucket: ")


def test_write_task_without_a_bucket_writes_null_and_reads_it_back(data: Path, now: datetime) -> None:
    """No bucket is written ``bucket: null`` between ``assignee`` and ``due``, and read as None."""
    write_task(data, make_task(now, bucket=None))

    assert "assignee: me\nbucket: null\ndue: 2026-11-27\n" in task_path(data, 42).read_text(encoding="utf-8")
    assert read_task(data, 42).bucket is None


def test_read_task_takes_a_file_without_a_bucket_as_none(data: Path, now: datetime) -> None:
    """A file written before buckets existed is read with no bucket."""
    write_task(data, make_task(now, bucket="案件X"))
    path = task_path(data, 42)
    path.write_text(path.read_text(encoding="utf-8").replace("bucket: 案件X\n", ""), encoding="utf-8")

    assert read_task(data, 42).bucket is None


@pytest.mark.parametrize(
    "bucket",
    ["''", "' '", "' 案件X'", "a,b", '"a\\nb"', '"a\\rb"', "'.'", "'..'", "None", "1", "[案件X]"],
    ids=["empty", "blank", "leading-space", "comma", "newline", "carriage-return", "dot", "dot-dot", "none", "number",
         "list"],
)  # fmt: skip
def test_read_task_rejects_an_invalid_bucket(data: Path, now: datetime, bucket: str) -> None:
    """A bucket that is neither null nor a name as ``check_bucket`` returns it is an error naming the file."""
    write_task(data, make_task(now))
    path = task_path(data, 42)
    path.write_text(path.read_text(encoding="utf-8").replace("bucket: null", f"bucket: {bucket}"), encoding="utf-8")

    with pytest.raises(WorqueueError) as excinfo:
        read_task(data, 42)
    rule = "bucket は「,」と改行を含まず「.」「..」「None」でない空でない文字列か null にしてください"
    assert str(excinfo.value).startswith(f"tasks/42.md: {rule}: ")


@pytest.mark.parametrize(
    ("name", "message"),
    [("", "バケットが空です"), (" \t", "バケットが空です"), ("a\nb", "バケットに改行は入れられません"),
     ("a\rb", "バケットに改行は入れられません"), (" a,b ", "バケットに「,」は入れられません: a,b"),
     ("None,", "バケットに「,」は入れられません: None,"), (".", "バケットを「.」や「..」だけにはできません: ."),
     (" .. ", "バケットを「.」や「..」だけにはできません: .."), ("None", "バケットを「None」にはできません: None"),
     (" None ", "バケットを「None」にはできません: None")],
    ids=["empty", "blank", "newline", "carriage-return", "comma", "comma-before-none", "dot", "dot-dot", "none",
         "spaced-none"],
)  # fmt: skip
def test_check_bucket_rejects_an_invalid_name(name: str, message: str) -> None:
    """``check_bucket`` refuses, in this order, an empty name, a line break, a comma, only dots, and ``None``."""
    with pytest.raises(WorqueueError) as excinfo:
        check_bucket(name)
    assert str(excinfo.value) == message


@pytest.mark.parametrize("name", ["none", "NONE", "Nones", "...", "a/b"])
def test_check_bucket_accepts_other_names_case_sensitively(name: str) -> None:
    """Only exactly ``None`` is refused (case sensitive); other names pass unchanged."""
    assert check_bucket(name) == name


def test_check_bucket_strips_the_name_and_keeps_inner_spaces() -> None:
    """``check_bucket`` removes surrounding whitespace only."""
    assert check_bucket("  案件 X ") == "案件 X"


def test_write_task_writes_links_in_flow_style_and_reads_them_back(data: Path, now: datetime) -> None:
    """Links are written one mapping a line, ``title`` only when there is one, and read back the same."""
    links = (Link("https://example.com/spec", "設計書"), Link("C:\\work\\見積.xlsx"), Link("\\\\srv\\share\\x", "共有"))
    task = make_task(now, links=links)
    write_task(data, task)

    assert (
        "\nlabels: []\nlinks:\n- {url: 'https://example.com/spec', title: 設計書}\n- {url: 'C:\\work\\見積.xlsx'}\n"
        "- {url: \\\\srv\\share\\x, title: 共有}\ncreated: "
    ) in task_path(data, 42).read_text(encoding="utf-8")
    assert read_task(data, 42) == task
    assert task.summary(None)["links"] == [
        {"url": "https://example.com/spec", "title": "設計書"},
        {"url": "C:\\work\\見積.xlsx", "title": None},
        {"url": "\\\\srv\\share\\x", "title": "共有"},
    ]


def test_read_task_takes_a_file_without_links_as_none(data: Path, now: datetime) -> None:
    """A file written before links existed is read with no links."""
    write_task(data, make_task(now))
    path = task_path(data, 42)
    path.write_text(path.read_text(encoding="utf-8").replace("links: []\n", ""), encoding="utf-8")

    assert read_task(data, 42).links == ()


def test_read_task_takes_a_null_title_as_none(data: Path, now: datetime) -> None:
    """A link written by hand with ``title: null`` has no name."""
    write_task(data, make_task(now))
    path = task_path(data, 42)
    path.write_text(path.read_text(encoding="utf-8").replace("links: []", "links: [{url: 'C:/x', title: null}]"), encoding="utf-8")

    assert read_task(data, 42).links == (Link("C:/x"),)


@pytest.mark.parametrize(
    "links",
    ["https://a", "null", "[https://a]", "[{title: a}]", "[{url: 1}]", "[{url: 'https://a', title: 1}]",
     "[{url: 'https://a', name: a}]", "[{url: 'relative\\x'}]", "[{url: 'file:///C:/x'}]", "[{url: ' https://a'}]",
     "[{url: 'https://a', title: ''}]", "[{url: 'https://a'}, {url: 'https://a', title: b}]"],
    ids=["not-a-list", "null", "not-a-mapping", "no-url", "url-not-a-string", "title-not-a-string", "unknown-key",
         "relative", "file-url", "leading-space", "empty-title", "duplicate"],
)  # fmt: skip
def test_read_task_rejects_invalid_links(data: Path, now: datetime, links: str) -> None:
    """Links that are not distinct links as ``check_link`` returns them are an error naming the file."""
    write_task(data, make_task(now))
    path = task_path(data, 42)
    path.write_text(path.read_text(encoding="utf-8").replace("links: []", f"links: {links}"), encoding="utf-8")

    with pytest.raises(WorqueueError, match=r"^tasks/42\.md: links は url と任意の title を持つマッピングのリスト"):
        read_task(data, 42)


@pytest.mark.parametrize(
    ("url", "title", "message"),
    [("", None, "リンクの場所が空です"), (" \t", None, "リンクの場所が空です"),
     ("C:\\a\nb", None, "リンクの場所に改行は入れられません"), ("C:\\a\rb", None, "リンクの場所に改行は入れられません"),
     ("relative\\path", None, "リンクは http(s):// の URL か絶対パスにしてください: relative\\path"),
     ("file:///C:/x", None, "リンクは http(s):// の URL か絶対パスにしてください: file:///C:/x"),
     ("C:x", None, "リンクは http(s):// の URL か絶対パスにしてください: C:x"),
     ("\\x", None, "リンクは http(s):// の URL か絶対パスにしてください: \\x"),
     ("https://a", " ", "リンクの表示名が空です"), ("https://a", "a\nb", "リンクの表示名に改行は入れられません")],
    ids=["empty", "blank", "newline", "carriage-return", "relative", "file-url", "drive-relative", "rooted",
         "blank-title", "title-newline"],
)  # fmt: skip
def test_check_link_rejects_an_invalid_link(url: str, title: str | None, message: str) -> None:
    """``check_link`` refuses an empty location, a line break, a location that is neither, and an empty name."""
    with pytest.raises(WorqueueError) as excinfo:
        check_link(url, title)
    assert str(excinfo.value) == message


@pytest.mark.parametrize(
    ("url", "web"),
    [("https://example.com", True), ("HTTP://example.com", True), ("C:\\x", False), ("C:/x", False),
     ("\\\\srv\\share\\x", False), ("//srv/share/x", False)],
)  # fmt: skip
def test_check_link_takes_a_web_url_and_a_windows_absolute_path(url: str, web: bool) -> None:
    """``http(s)://`` in any case is a web link; drive and UNC paths are local ones."""
    link = check_link(f" {url} ", " 名前 ")

    assert (link, link.is_web) == (Link(url, "名前"), web)


def test_checked_links_keeps_the_first_of_a_repeated_location() -> None:
    """A location given twice keeps its first link, compared stripped."""
    links = (Link("https://a", "1"), Link("C:\\x"), Link(" https://a ", "2"))

    assert checked_links(links) == (Link("https://a", "1"), Link("C:\\x"))


def test_read_task_accepts_unquoted_created(data: Path, now: datetime) -> None:
    """``read_task`` accepts unquoted created."""
    write_task(data, make_task(now))
    path = task_path(data, 42)
    path.write_text(path.read_text(encoding="utf-8").replace("'2026-11-24T09:10:00+09:00'", "2026-11-24T09:10:00+09:00"), encoding="utf-8")

    assert read_task(data, 42).created == "2026-11-24T09:10:00+09:00"


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("title: x\n", "front matter（先頭の ---）がありません"),
        ("---\ntitle: x\n", "front matter が閉じていません"),
        ("---\ntitle: x\n---\n", "キーがありません: status, kind, assignee, due, depends_on, created"),
    ],
)
def test_read_task_rejects_a_broken_front_matter(data: Path, text: str, message: str) -> None:
    """``read_task`` rejects a broken front matter."""
    path = task_path(data, 1)
    path.parent.mkdir(parents=True)
    path.write_text(text, encoding="utf-8")

    with pytest.raises(WorqueueError, match=r"^tasks/1\.md: ") as excinfo:
        read_task(data, 1)
    assert message in str(excinfo.value)


@pytest.mark.parametrize(
    ("old", "new", "key"),
    [
        ("status: todo", "status: done!", "status"),
        ("kind: manage", "kind: other", "kind"),
        ("depends_on: [38]", "depends_on: [a]", "depends_on"),
        ("depends_on: [38]", "depends_on: 38", "depends_on"),
        ("due: 2026-11-27", "due: tomorrow", "due"),
        ("due: 2026-11-27", "due: 2026-11-31", "YAML"),
        ("title: API の設計をレビューする", "title: ''", "title"),
        ("title: API の設計をレビューする", 'title: "前半\\r後半"', "title"),
        ("assignee: me", 'assignee: "佐\\r藤"', "assignee"),
        ("created: '2026-11-24T09:10:00+09:00'", "created: '2026-11-24T09:10:00'", "created"),
        ("assignee: me", "assignee: me\nowner: me", "未知のキー"),
    ],
)
def test_read_task_rejects_an_invalid_value(data: Path, now: datetime, old: str, new: str, key: str) -> None:
    """``read_task`` rejects an invalid value."""
    write_task(data, make_task(now))
    path = task_path(data, 42)
    path.write_text(path.read_text(encoding="utf-8").replace(old, new), encoding="utf-8")

    with pytest.raises(WorqueueError, match=r"^tasks/42\.md: ") as excinfo:
        read_task(data, 42)
    assert key in str(excinfo.value)


def test_read_task_reports_a_missing_file(data: Path) -> None:
    """``read_task`` reports a missing file."""
    with pytest.raises(WorqueueError, match=r"タスク 7 のファイルがありません: tasks/7\.md"):
        read_task(data, 7)


def test_task_ids_lists_numbered_files_only(data: Path, now: datetime) -> None:
    """``task_ids`` lists numbered files only."""
    write_task(data, make_task(now, id=3))
    write_task(data, make_task(now, id=10))
    (data / "tasks" / "notes.md").write_text("", encoding="utf-8")

    assert sorted(task_ids(data)) == [3, 10]


LINE = "- 2026-11-25 10:00 足した"


@pytest.mark.parametrize(
    ("markdown", "expected"),
    [
        (
            "\n本文\n\n## 履歴\n\n- 2026-11-24 09:10 作成\n",
            f"\n本文\n\n## 履歴\n\n- 2026-11-24 09:10 作成\n{LINE}\n",
        ),
        ("\n## 履歴\n\n- 2026-11-24 09:10 作成\n\n\n", f"\n## 履歴\n\n- 2026-11-24 09:10 作成\n{LINE}\n"),
        ("\n本文\n\n## 履歴\n", f"\n本文\n\n## 履歴\n\n{LINE}\n"),
        ("\n本文\n\n## 履歴\n\n", f"\n本文\n\n## 履歴\n\n{LINE}\n"),
        ("\n## 履歴\n\n- 作成\n\n### メモ\n\n手の行\n", f"\n## 履歴\n\n- 作成\n\n### メモ\n\n手の行\n{LINE}\n"),
        ("\n本文\n", f"\n本文\n\n## 履歴\n\n{LINE}\n"),
        ("\n本文の ## 履歴 は見出しでない", f"\n本文の ## 履歴 は見出しでない\n\n## 履歴\n\n{LINE}\n"),
        ("\n", f"\n## 履歴\n\n{LINE}\n"),
        ("", f"\n## 履歴\n\n{LINE}\n"),
    ],
    ids=[
        "after-entries",
        "trailing-blank-lines",
        "heading-last",
        "heading-last-with-blank",
        "after-other-text",
        "no-heading",
        "heading-text-inside-a-line",
        "empty-newline",
        "empty",
    ],
)
def test_append_history_adds_one_line_at_the_end(markdown: str, expected: str) -> None:
    """``append_history`` adds one line at the end."""
    assert append_history(markdown, LINE) == expected


HISTORY = "## 履歴\n\n- 2026-11-24 09:10 作成\n"


@pytest.mark.parametrize(
    ("markdown", "body", "expected"),
    [
        (f"\n古い本文\n\n{HISTORY}", "新しい本文", f"\n新しい本文\n\n{HISTORY}"),
        (f"\n古い本文\n\n{HISTORY}", "", f"\n{HISTORY}"),
        (f"\n{HISTORY}", "新しい本文", f"\n新しい本文\n\n{HISTORY}"),
        (
            f"\n古い\n\n{HISTORY}\n### メモ\n\n手の行\n",
            "新しい\n2 行目",
            f"\n新しい\n2 行目\n\n{HISTORY}\n### メモ\n\n手の行\n",
        ),
        ("\n古い本文\n", "新しい本文", "\n新しい本文\n"),
        ("\n古い本文\n", "", "\n"),
    ],
    ids=["replace", "to-empty", "from-empty", "keeps-text-after-history", "no-heading", "no-heading-to-empty"],
)
def test_replace_body_replaces_only_the_part_before_the_history(markdown: str, body: str, expected: str) -> None:
    """``replace_body`` replaces the part before the history heading and keeps the rest as it is."""
    assert replace_body(markdown, body) == expected
    assert body_of(expected) == body


@pytest.mark.parametrize(
    ("markdown", "body"),
    [
        (f"\n  本文\n\n2 段落目\n\n{HISTORY}", "本文\n\n2 段落目"),
        (f"\n{HISTORY}", ""),
        ("\n本文だけ\n", "本文だけ"),
        (f"\n本文\n\n{HISTORY}\n## 履歴\n\n- 手の行\n", "本文"),
    ],
    ids=["with-history", "empty", "no-heading", "second-heading"],
)
def test_body_of_returns_the_part_before_the_first_history_heading(markdown: str, body: str) -> None:
    """``body_of`` returns the stripped part before the first history heading."""
    assert body_of(markdown) == body


@pytest.mark.parametrize(
    ("markdown", "history"),
    [
        (f"\n本文\n\n{HISTORY}", "- 2026-11-24 09:10 作成"),
        ("\n本文だけ\n", ""),
        (f"\n{HISTORY}", "- 2026-11-24 09:10 作成"),
        (f"\n本文\n\n{HISTORY}\n## 履歴\n\n- 手の行\n", "- 2026-11-24 09:10 作成\n\n## 履歴\n\n- 手の行"),
    ],
    ids=["with-history", "no-heading", "empty-body", "second-heading"],
)
def test_history_of_returns_the_part_after_the_first_history_heading(markdown: str, history: str) -> None:
    """``history_of`` returns the stripped part after the first history heading, or "" without one."""
    assert history_of(markdown) == history


def test_summary_accepts_no_position(now: datetime) -> None:
    """``summary`` accepts no position."""
    assert make_task(now).summary(None)["position"] is None
