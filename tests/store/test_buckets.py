"""Tests of reading and writing ``buckets.yml``."""

from pathlib import Path

import pytest

from worqueue.store.buckets import read_buckets, write_buckets
from worqueue.store.errors import WorqueueError
from worqueue.store.task import Link

NAME_RULE = "buckets.yml: バケットの名前は前後に空白が無く「,」と改行を含まず「.」「..」「None」でない空でない文字列にしてください: "


@pytest.fixture
def data(data: Path) -> Path:
    """Return the temporary data/, created (``write_buckets`` needs it)."""
    data.mkdir()
    return data


def buckets_text(data: Path) -> str:
    """Return the text of ``buckets.yml``."""
    return (data / "buckets.yml").read_text(encoding="utf-8")


def test_a_missing_file_has_no_buckets(data: Path) -> None:
    """Without ``buckets.yml``, no bucket has links."""
    assert read_buckets(data) == {}


def test_written_links_read_back_the_same_in_the_order_of_the_names(data: Path) -> None:
    """The buckets are written in the order of their names, each link ``url`` and its ``title`` if any."""
    buckets = {
        "案件X": (Link("https://example.com/projects/x", "案件Xのポータル"), Link("C:\\work\\projects\\x")),
        "チーム": (Link("C:\\team"),),
        "123": (Link("https://a"),),
    }

    write_buckets(data, buckets)

    assert buckets_text(data) == (
        "'123':\n  links:\n  - {url: 'https://a'}\n"
        "チーム:\n  links:\n  - {url: 'C:\\team'}\n"
        "案件X:\n  links:\n  - {url: 'https://example.com/projects/x', title: 案件Xのポータル}\n"
        "  - {url: 'C:\\work\\projects\\x'}\n"
    )
    assert (data / "buckets.yml").read_bytes().count(b"\r") == 0
    assert read_buckets(data) == {name: buckets[name] for name in ("123", "チーム", "案件X")}


def test_a_bucket_without_links_is_left_out_and_none_writes_an_empty_mapping(data: Path) -> None:
    """A bucket whose links became empty has no key; when none is left the file is ``{}``."""
    write_buckets(data, {"案件X": (Link("https://a"),), "案件Y": ()})

    assert buckets_text(data) == "案件X:\n  links:\n  - {url: 'https://a'}\n"

    write_buckets(data, {"案件X": ()})

    assert buckets_text(data) == "{}\n"
    assert read_buckets(data) == {}


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("- 案件X\n", "buckets.yml: バケットの名前とその項目の組ではありません"),
        ("", "buckets.yml: バケットの名前とその項目の組ではありません"),
        ("null\n", "buckets.yml: バケットの名前とその項目の組ではありません"),
        ("案件X:\n  links: []\n  color: '#d73a4a'\n", "buckets.yml: 案件X: links だけを持つマッピングにしてください: "),
        ("案件X: [https://a]\n", "buckets.yml: 案件X: links だけを持つマッピングにしてください: "),
        ("'a,b':\n  links: []\n", f"{NAME_RULE}'a,b'"),
        ("'.':\n  links: []\n", f"{NAME_RULE}'.'"),
        ("'..':\n  links: []\n", f"{NAME_RULE}'..'"),
        ("None:\n  links: []\n", f"{NAME_RULE}'None'"),
        ("' 案件X':\n  links: []\n", f"{NAME_RULE}' 案件X'"),
        ("'':\n  links: []\n", f"{NAME_RULE}''"),
        ("1:\n  links: []\n", f"{NAME_RULE}1"),
        ("案件X:\n  links: [{url: relative}]\n", "buckets.yml: 案件X: links は url と任意の title を持つマッピングのリスト"),
        ("案件X:\n  links: https://a\n", "buckets.yml: 案件X: links は url と任意の title を持つマッピングのリスト"),
        ("案件X: [\n", "buckets.yml: YAML を読めません: "),
    ],
    ids=[
        "list",
        "empty",
        "null",
        "unknown-key",
        "not-a-mapping",
        "comma",
        "dot",
        "dot-dot",
        "none",
        "spaces",
        "empty-name",
        "not-a-string",
        "bad-link",
        "links-not-a-list",
        "yaml",
    ],
)
def test_a_malformed_file_is_an_error_naming_it(data: Path, text: str, message: str) -> None:
    """A file that is not bucket names mapped to ``links`` is an error whose message starts with ``buckets.yml``."""
    (data / "buckets.yml").write_text(text, encoding="utf-8")

    with pytest.raises(WorqueueError) as error:
        read_buckets(data)

    assert str(error.value).startswith(message)


def test_a_file_that_is_not_utf8_is_an_error_naming_it(data: Path) -> None:
    """``buckets.yml`` in another encoding is an error naming it."""
    (data / "buckets.yml").write_bytes("案件X: {}\n".encode("cp932"))

    with pytest.raises(WorqueueError, match=r"^buckets\.yml: UTF-8 として読めません$"):
        read_buckets(data)


def test_a_bucket_written_with_no_links_reads_as_none(data: Path) -> None:
    """A bucket written by hand with empty ``links`` (or none) is left out, as the writer leaves it out."""
    (data / "buckets.yml").write_text(
        "案件X:\n  links: []\n案件Y: {}\n案件Z:\n  links: [{url: 'https://a', title: null}]\n", encoding="utf-8"
    )

    assert read_buckets(data) == {"案件Z": (Link("https://a"),)}
