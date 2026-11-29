"""Tests of reading and writing ``labels.yml``, and of checking a label's color."""

from pathlib import Path

import pytest

from worqueue.store.errors import WorqueueError
from worqueue.store.labels import LabelSettings, check_color, read_labels, write_labels
from worqueue.store.task import Link


@pytest.fixture
def data(data: Path) -> Path:
    """Return the temporary data/, created (``write_labels`` needs it)."""
    data.mkdir()
    return data


def labels_text(data: Path) -> str:
    """Return the text of ``labels.yml``."""
    return (data / "labels.yml").read_text(encoding="utf-8")


def test_a_missing_file_has_no_labels(data: Path) -> None:
    """Without ``labels.yml``, no label has links or a color."""
    assert read_labels(data) == {}


def test_written_links_read_back_the_same_in_the_order_of_the_names(data: Path) -> None:
    """The labels are written in the order of their names, each link ``url`` and its ``title`` if any."""
    labels = {
        "設計": LabelSettings((Link("C:\\work\\design"),)),
        "バグ": LabelSettings((Link("https://example.com/bugs", "バグの一覧"), Link("C:\\x"))),
        "123": LabelSettings((Link("https://a"),)),
    }

    write_labels(data, labels)

    assert labels_text(data) == (
        "'123':\n  links:\n  - {url: 'https://a'}\n"
        "バグ:\n  links:\n  - {url: 'https://example.com/bugs', title: バグの一覧}\n  - {url: 'C:\\x'}\n"
        "設計:\n  links:\n  - {url: 'C:\\work\\design'}\n"
    )
    assert (data / "labels.yml").read_bytes().count(b"\r") == 0
    assert read_labels(data) == {name: labels[name] for name in ("123", "バグ", "設計")}


def test_a_label_without_links_and_color_is_left_out_and_none_writes_an_empty_mapping(data: Path) -> None:
    """A label whose links became empty, without a color, has no key; when none is left the file is ``{}``."""
    write_labels(data, {"バグ": LabelSettings((Link("https://a"),)), "設計": LabelSettings()})

    assert labels_text(data) == "バグ:\n  links:\n  - {url: 'https://a'}\n"

    write_labels(data, {"バグ": LabelSettings()})

    assert labels_text(data) == "{}\n"
    assert read_labels(data) == {}


def test_a_color_reads_back_in_lower_case_and_a_label_with_only_a_color_has_no_links_key(data: Path) -> None:
    """A color checked from upper case reads back in lower case; a label with only a color keeps no ``links`` key."""
    labels = {
        "バグ": LabelSettings((Link("https://example.com/bugs", "バグの一覧"),), check_color("#D73A4A")),
        "調査": LabelSettings(color=check_color(" #0e8a16 ")),
    }

    write_labels(data, labels)

    assert labels_text(data) == (
        "バグ:\n  links:\n  - {url: 'https://example.com/bugs', title: バグの一覧}\n  color: '#d73a4a'\n"
        "調査: {color: '#0e8a16'}\n"
    )
    assert read_labels(data) == {
        "バグ": LabelSettings((Link("https://example.com/bugs", "バグの一覧"),), "#d73a4a"),
        "調査": LabelSettings(color="#0e8a16"),
    }


def test_taking_out_the_color_and_the_links_takes_the_key_out(data: Path) -> None:
    """Without its color, a label keeps only ``links``; without both, it has no key."""
    write_labels(data, {"バグ": LabelSettings((Link("https://a"),), "#d73a4a"), "調査": LabelSettings(color="#0e8a16")})

    write_labels(data, {"バグ": LabelSettings((Link("https://a"),)), "調査": LabelSettings()})

    assert labels_text(data) == "バグ:\n  links:\n  - {url: 'https://a'}\n"


@pytest.mark.parametrize("color", ["red", "#fff", "#d73a4", "#d73a4a0", "d73a4a", "#g73a4a", ""])
def test_a_color_not_of_six_hexadecimal_digits_is_an_error(color: str) -> None:
    """A color must be ``#`` and six hexadecimal digits."""
    with pytest.raises(WorqueueError, match=f"^色は #rrggbb の形にしてください: {color}$"):
        check_color(color)


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("- バグ\n", "labels.yml: ラベルの名前とその項目の組ではありません"),
        ("", "labels.yml: ラベルの名前とその項目の組ではありません"),
        ("null\n", "labels.yml: ラベルの名前とその項目の組ではありません"),
        ("~\n", "labels.yml: ラベルの名前とその項目の組ではありません"),
        ("バグ:\n  links: []\n  title: x\n", "labels.yml: バグ: links, color だけを持つマッピングにしてください: "),
        ("バグ: [https://a]\n", "labels.yml: バグ: links, color だけを持つマッピングにしてください: "),
        ("'a,b':\n  links: []\n",
         "labels.yml: ラベルの名前は前後に空白が無く「,」と改行を含まず「.」「..」でない空でない文字列にしてください: 'a,b'"),
        ("'.':\n  links: []\n",
         "labels.yml: ラベルの名前は前後に空白が無く「,」と改行を含まず「.」「..」でない空でない文字列にしてください: '.'"),
        ("'..':\n  links: []\n",
         "labels.yml: ラベルの名前は前後に空白が無く「,」と改行を含まず「.」「..」でない空でない文字列にしてください: '..'"),
        ("' バグ':\n  links: []\n", "labels.yml: ラベルの名前は前後に空白が無く"),
        ("1:\n  links: []\n", "labels.yml: ラベルの名前は前後に空白が無く"),
        ("バグ:\n  links: [{url: relative}]\n", "labels.yml: バグ: links は url と任意の title を持つマッピングのリスト"),
        ("バグ:\n  links: https://a\n", "labels.yml: バグ: links は url と任意の title を持つマッピングのリスト"),
        ("バグ:\n  color: red\n", "labels.yml: バグ: 色は #rrggbb の形にしてください: 'red'"),
        ("バグ:\n  color: '#D73A4A'\n", "labels.yml: バグ: 色は #rrggbb の形にしてください: '#D73A4A'"),
        ("バグ:\n  color: 0xd73a4a\n", "labels.yml: バグ: 色は #rrggbb の形にしてください: 14105162"),
        ("バグ: [\n", "labels.yml: YAML を読めません: "),
    ],
    ids=[
        "list",
        "empty",
        "null",
        "tilde",
        "unknown-key",
        "not-a-mapping",
        "comma",
        "dot",
        "dot-dot",
        "spaces",
        "not-a-string",
        "bad-link",
        "links-not-a-list",
        "bad-color",
        "upper-case-color",
        "number-color",
        "yaml",
    ],
)
def test_a_malformed_file_is_an_error_naming_it(data: Path, text: str, message: str) -> None:
    """A file that is not label names mapped to ``links`` and ``color`` is an error whose message starts with ``labels.yml``."""
    (data / "labels.yml").write_text(text, encoding="utf-8")

    with pytest.raises(WorqueueError) as error:
        read_labels(data)

    assert str(error.value).startswith(message)


def test_a_file_that_is_not_utf8_is_an_error_naming_it(data: Path) -> None:
    """``labels.yml`` in another encoding is an error naming it."""
    (data / "labels.yml").write_bytes("バグ: {}\n".encode("cp932"))

    with pytest.raises(WorqueueError, match=r"^labels\.yml: UTF-8 として読めません$"):
        read_labels(data)


def test_a_label_written_with_no_links_and_no_color_reads_as_none(data: Path) -> None:
    """A label written by hand with empty ``links`` (or none) and no color is left out, as the writer leaves it out."""
    (data / "labels.yml").write_text(
        "バグ:\n  links: []\n設計: {}\n調査:\n  links: [{url: 'https://a', title: null}]\n色:\n  links: []\n  color: null\n",
        encoding="utf-8",
    )

    assert read_labels(data) == {"調査": LabelSettings((Link("https://a"),))}
