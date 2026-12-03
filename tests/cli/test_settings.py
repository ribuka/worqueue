"""Tests of reading ``config/settings.toml`` and ``config/settings.local.toml``."""

from pathlib import Path

import pytest

from worqueue.cli.settings import (
    CONFIG_ENV,
    ServeSettings,
    Settings,
    config_dir,
    load_settings,
)
from worqueue.store.errors import WorqueueError


@pytest.fixture
def config(tmp_path: Path) -> Path:
    """Return an empty config/ directory."""
    config = tmp_path / "config"
    config.mkdir()
    return config


def write(config: Path, name: str, port: int) -> None:
    """Write ``[serve] port`` to a settings file."""
    (config / name).write_text(f"[serve]\nport = {port}\n", encoding="utf-8")


def test_config_dir_is_the_one_of_the_environment(tmp_path: Path) -> None:
    """The autouse ``data`` fixture points ``WORQUEUE_CONFIG`` at the test's own directory."""
    assert config_dir() == tmp_path / "config"


def test_config_dir_is_the_one_of_the_repository_without_the_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    """Without ``WORQUEUE_CONFIG``, config/ is at the root of the repository, next to src/."""
    monkeypatch.delenv(CONFIG_ENV)

    assert config_dir() == Path(__file__).resolve().parents[2] / "config"


def test_missing_files_and_directory_are_the_defaults(tmp_path: Path) -> None:
    """Without config/ or either file, every setting has its default."""
    assert load_settings(tmp_path / "config") == Settings(serve=ServeSettings(port=8765, memory_refresh_seconds=30))


def test_a_table_without_keys_is_the_defaults(config: Path) -> None:
    """An empty ``[serve]`` sets nothing."""
    (config / "settings.toml").write_text("[serve]\n", encoding="utf-8")

    assert load_settings(config).serve.port == 8765


def test_the_local_file_overrides_the_tracked_one(config: Path) -> None:
    """A key of ``settings.local.toml`` wins over the same key of ``settings.toml``."""
    write(config, "settings.toml", 9100)
    write(config, "settings.local.toml", 9150)

    assert load_settings(config).serve.port == 9150


def test_an_empty_local_file_keeps_the_tracked_values(config: Path) -> None:
    """``settings.local.toml`` overrides only the keys it sets."""
    write(config, "settings.toml", 9100)
    (config / "settings.local.toml").write_text("[serve]\n", encoding="utf-8")

    assert load_settings(config).serve.port == 9100


@pytest.mark.parametrize(("tracked", "port"), [(None, 8765), (9100, 9100)])
def test_a_dangling_link_of_the_local_file_counts_as_missing(config: Path, tracked: int | None, port: int) -> None:
    """``settings.local.toml`` linking to a missing file is no file: ``settings.toml`` or the defaults apply."""
    if tracked is not None:
        write(config, "settings.toml", tracked)
    try:
        (config / "settings.local.toml").symlink_to(config.parent / "missing" / "settings.local.toml")
    except OSError as e:
        pytest.skip(f"this environment cannot create a symbolic link (Developer Mode or administrator rights): {e}")

    assert load_settings(config).serve.port == port


@pytest.mark.parametrize("name", ["settings.toml", "settings.local.toml"])
@pytest.mark.parametrize(
    ("content", "message"),
    [
        ("[foo]\n", "{name} に未知のテーブルかキーがあります: foo"),
        ('[serve]\nhost = "x"\n', "{name} に未知のキーがあります: serve.host"),
        ('serve = "x"\n', "{name} の serve はテーブルにしてください"),
        ("[serve]\nport = true\n", "{name} の serve.port は 1 から 65535 の整数にしてください: True"),
        ("[serve]\nport = 0\n", "{name} の serve.port は 1 から 65535 の整数にしてください: 0"),
        ("[serve]\nport = 65536\n", "{name} の serve.port は 1 から 65535 の整数にしてください: 65536"),
        ('[serve]\nport = "8765"\n', "{name} の serve.port は 1 から 65535 の整数にしてください: '8765'"),
        ("[serve]\nport = 1.5\n", "{name} の serve.port は 1 から 65535 の整数にしてください: 1.5"),
        (
            "[serve]\nmemory_refresh_seconds = -1\n",
            "{name} の serve.memory_refresh_seconds は 0 から 86400 の整数にしてください: -1",
        ),
        (
            "[serve]\nmemory_refresh_seconds = 86401\n",
            "{name} の serve.memory_refresh_seconds は 0 から 86400 の整数にしてください: 86401",
        ),
        (
            "[serve]\nmemory_refresh_seconds = true\n",
            "{name} の serve.memory_refresh_seconds は 0 から 86400 の整数にしてください: True",
        ),
        (
            '[serve]\nmemory_refresh_seconds = "30"\n',
            "{name} の serve.memory_refresh_seconds は 0 から 86400 の整数にしてください: '30'",
        ),
    ],
)
def test_an_invalid_key_is_an_error_naming_the_file_and_the_key(
    config: Path, name: str, content: str, message: str
) -> None:
    """An unknown table or key, or a value out of its key's bounds or not an integer, is an error."""
    (config / name).write_text(content, encoding="utf-8")

    with pytest.raises(WorqueueError) as raised:
        load_settings(config)

    assert str(raised.value) == message.format(name=name)


@pytest.mark.parametrize("name", ["settings.toml", "settings.local.toml"])
@pytest.mark.parametrize("seconds", [0, 86400])
def test_the_bounds_of_the_memory_refresh_are_valid(config: Path, name: str, seconds: int) -> None:
    """0 (no memory shown) and 86400 (a day) are intervals of the memory's reads."""
    (config / name).write_text(f"[serve]\nmemory_refresh_seconds = {seconds}\n", encoding="utf-8")

    assert load_settings(config).serve.memory_refresh_seconds == seconds


def test_the_local_file_overrides_the_memory_refresh_key_by_key(config: Path) -> None:
    """``settings.local.toml`` overrides the interval of ``settings.toml`` and keeps its port."""
    (config / "settings.toml").write_text("[serve]\nport = 9100\nmemory_refresh_seconds = 10\n", encoding="utf-8")
    (config / "settings.local.toml").write_text("[serve]\nmemory_refresh_seconds = 60\n", encoding="utf-8")

    assert load_settings(config).serve == ServeSettings(port=9100, memory_refresh_seconds=60)


@pytest.mark.parametrize("name", ["settings.toml", "settings.local.toml"])
def test_the_bounds_of_the_port_are_valid(config: Path, name: str) -> None:
    """1 and 65535 are ports."""
    write(config, name, 1)
    assert load_settings(config).serve.port == 1
    write(config, name, 65535)
    assert load_settings(config).serve.port == 65535


@pytest.mark.parametrize("name", ["settings.toml", "settings.local.toml"])
def test_a_toml_syntax_error_is_an_error_naming_the_file(config: Path, name: str) -> None:
    """A file that is not TOML is an error."""
    (config / name).write_text("[serve\n", encoding="utf-8")

    with pytest.raises(WorqueueError, match=rf"^{name} を読めません: "):
        load_settings(config)


@pytest.mark.parametrize("name", ["settings.toml", "settings.local.toml"])
def test_a_file_that_is_not_utf8_is_an_error_naming_the_file(config: Path, name: str) -> None:
    """A file that is not UTF-8 is an error."""
    (config / name).write_bytes("[serve]\nport = 9000 # ポート\n".encode("cp932"))

    with pytest.raises(WorqueueError) as raised:
        load_settings(config)

    assert str(raised.value) == f"{name}: UTF-8 として読めません"
