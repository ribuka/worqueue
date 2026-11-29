"""Tests of reading and writing ``labels.yml``."""

from pathlib import Path

import pytest

from worqueue.store.errors import WorqueueError
from worqueue.store.labels import read_label_links, write_label_links
from worqueue.store.task import Link


@pytest.fixture
def data(data: Path) -> Path:
    """Return the temporary data/, created (``write_label_links`` needs it)."""
    data.mkdir()
    return data


def labels_text(data: Path) -> str:
    """Return the text of ``labels.yml``."""
    return (data / "labels.yml").read_text(encoding="utf-8")


def test_a_missing_file_has_no_labels(data: Path) -> None:
    """Without ``labels.yml``, no label has links."""
    assert read_label_links(data) == {}


def test_written_links_read_back_the_same_in_the_order_of_the_names(data: Path) -> None:
    """The labels are written in the order of their names, each link ``url`` and its ``title`` if any."""
    links = {
        "設計": (Link("C:\\work\\design"),),
        "バグ": (Link("https://example.com/bugs", "バグの一覧"), Link("C:\\x")),
        "123": (Link("https://a"),),
    }

    write_label_links(data, links)

    assert labels_text(data) == (
        "'123':\n  links:\n  - {url: 'https://a'}\n"
        "バグ:\n  links:\n  - {url: 'https://example.com/bugs', title: バグの一覧}\n  - {url: 'C:\\x'}\n"
        "設計:\n  links:\n  - {url: 'C:\\work\\design'}\n"
    )
    assert (data / "labels.yml").read_bytes().count(b"\r") == 0
    assert read_label_links(data) == {name: links[name] for name in ("123", "バグ", "設計")}


def test_a_label_without_links_is_left_out_and_none_writes_an_empty_mapping(data: Path) -> None:
    """A label whose links became empty has no key; when none is left the file is ``{}``."""
    write_label_links(data, {"バグ": (Link("https://a"),), "設計": ()})

    assert labels_text(data) == "バグ:\n  links:\n  - {url: 'https://a'}\n"

    write_label_links(data, {"バグ": ()})

    assert labels_text(data) == "{}\n"
    assert read_label_links(data) == {}


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("- バグ\n", "labels.yml: ラベルの名前とその項目の組ではありません"),
        ("", "labels.yml: ラベルの名前とその項目の組ではありません"),
        ("null\n", "labels.yml: ラベルの名前とその項目の組ではありません"),
        ("~\n", "labels.yml: ラベルの名前とその項目の組ではありません"),
        ("バグ:\n  links: []\n  color: red\n", "labels.yml: バグ: links だけを持つマッピングにしてください: "),
        ("バグ: [https://a]\n", "labels.yml: バグ: links だけを持つマッピングにしてください: "),
        ("'a,b':\n  links: []\n", "labels.yml: ラベルの名前は前後に空白が無く「,」と改行を含まない空でない文字列にしてください: 'a,b'"),
        ("' バグ':\n  links: []\n", "labels.yml: ラベルの名前は前後に空白が無く"),
        ("1:\n  links: []\n", "labels.yml: ラベルの名前は前後に空白が無く"),
        ("バグ:\n  links: [{url: relative}]\n", "labels.yml: バグ: links は url と任意の title を持つマッピングのリスト"),
        ("バグ:\n  links: https://a\n", "labels.yml: バグ: links は url と任意の title を持つマッピングのリスト"),
        ("バグ: [\n", "labels.yml: YAML を読めません: "),
    ],
    ids=["list", "empty", "null", "tilde", "unknown-key", "not-a-mapping", "comma", "spaces", "not-a-string", "bad-link", "links-not-a-list", "yaml"],
)
def test_a_malformed_file_is_an_error_naming_it(data: Path, text: str, message: str) -> None:
    """A file that is not label names mapped to ``links`` is an error whose message starts with ``labels.yml``."""
    (data / "labels.yml").write_text(text, encoding="utf-8")

    with pytest.raises(WorqueueError) as error:
        read_label_links(data)

    assert str(error.value).startswith(message)


def test_a_file_that_is_not_utf8_is_an_error_naming_it(data: Path) -> None:
    """``labels.yml`` in another encoding is an error naming it."""
    (data / "labels.yml").write_bytes("バグ: {}\n".encode("cp932"))

    with pytest.raises(WorqueueError, match=r"^labels\.yml: UTF-8 として読めません$"):
        read_label_links(data)


def test_a_label_written_with_no_links_reads_as_none(data: Path) -> None:
    """A label written by hand with empty ``links`` (or none) is left out, as the writer leaves it out."""
    (data / "labels.yml").write_text("バグ:\n  links: []\n設計: {}\n調査:\n  links: [{url: 'https://a', title: null}]\n", encoding="utf-8")

    assert read_label_links(data) == {"調査": (Link("https://a"),)}
