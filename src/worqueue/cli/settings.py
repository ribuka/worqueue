"""Reading the application's settings in ``config/settings.toml`` and ``config/settings.local.toml``.

``settings.toml`` is tracked by the repository; ``settings.local.toml`` is not, and each
key it sets overrides the one of ``settings.toml``. Only ``wq serve`` reads them, so they
live in ``cli`` rather than in ``store``, the layer of the data.
"""

import os
import tomllib
from dataclasses import dataclass, field, fields
from pathlib import Path

import worqueue
from worqueue.store.errors import WorqueueError

CONFIG_ENV = "WORQUEUE_CONFIG"
SETTINGS_FILE = "settings.toml"
LOCAL_SETTINGS_FILE = "settings.local.toml"
MAX_PORT = 65535
# The longest wait between two reads of the memory: a browser's timer fires at once past about 24.8 days.
MAX_MEMORY_REFRESH_SECONDS = 86400

# The settings one file sets: table name to {key: value}, already checked.
Partial = dict[str, dict[str, int]]
# The bounds of the integer of each key of ``[serve]``, both included.
SERVE_BOUNDS = {"port": (1, MAX_PORT), "memory_refresh_seconds": (0, MAX_MEMORY_REFRESH_SECONDS)}


@dataclass(frozen=True)
class ServeSettings:
    """Settings of ``wq serve`` (``[serve]``).

    Attributes
    ----------
    port : int
        The port ``wq serve`` listens on when ``--port`` is not given.
    memory_refresh_seconds : int
        Seconds between two reads of the server's memory by the sidebar; 0 shows no memory.
    """

    port: int = 8765
    memory_refresh_seconds: int = 30


@dataclass(frozen=True)
class Settings:
    """All settings of the application.

    Attributes
    ----------
    serve : ServeSettings
        ``[serve]``.
    """

    serve: ServeSettings = field(default_factory=ServeSettings)


def config_dir() -> Path:
    """Return the config/ directory.

    Returns
    -------
    Path
        ``$WORQUEUE_CONFIG`` when it is set and not empty; otherwise ``config/``
        at the root of the repository that holds this package.
    """
    override = os.environ.get(CONFIG_ENV, "")
    if override:
        return Path(override)
    return Path(worqueue.__file__).resolve().parents[2] / "config"


def load_settings(config: Path) -> Settings:
    """Read ``settings.toml``, then ``settings.local.toml`` over it, key by key.

    Parameters
    ----------
    config : Path
        The config/ directory. It and either file may not exist.

    Returns
    -------
    Settings
        The settings: a key of ``settings.local.toml`` wins over the same key of
        ``settings.toml``, and a key neither sets has its default. A missing file,
        or a link to a missing file, counts as empty.

    Raises
    ------
    WorqueueError
        On a file that is not UTF-8, a TOML syntax error, an unknown table or key,
        or a value out of its key's bounds (``SERVE_BOUNDS``) or not an integer. The
        message names the file and, for a key, the key.
    """
    merged: Partial = {}
    for name in (SETTINGS_FILE, LOCAL_SETTINGS_FILE):
        for table, values in _read(config / name).items():
            merged.setdefault(table, {}).update(values)
    return Settings(serve=ServeSettings(**merged.get("serve", {})))


def _read(path: Path) -> Partial:
    """Read and check one settings file; a missing file sets nothing."""
    name = path.name
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return {}
    except UnicodeDecodeError:
        raise WorqueueError(f"{name}: UTF-8 として読めません") from None
    try:
        document = tomllib.loads(text)
    except tomllib.TOMLDecodeError as e:
        raise WorqueueError(f"{name} を読めません: {e}") from None
    unknown = [table for table in document if table != "serve"]
    if unknown:
        raise WorqueueError(f"{name} に未知のテーブルかキーがあります: {', '.join(unknown)}")
    if "serve" not in document:
        return {}
    return {"serve": _serve(name, document["serve"])}


def _serve(name: str, table: object) -> dict[str, int]:
    """Check ``[serve]`` of the file ``name`` and return the keys it sets."""
    if not isinstance(table, dict):
        raise WorqueueError(f"{name} の serve はテーブルにしてください")
    known = {f.name for f in fields(ServeSettings)}
    unknown = [f"serve.{key}" for key in table if key not in known]
    if unknown:
        raise WorqueueError(f"{name} に未知のキーがあります: {', '.join(unknown)}")
    values: dict[str, int] = {}
    for key, (low, high) in SERVE_BOUNDS.items():
        if key not in table:
            continue
        value = table[key]
        if not isinstance(value, int) or isinstance(value, bool) or not low <= value <= high:
            raise WorqueueError(f"{name} の serve.{key} は {low} から {high} の整数にしてください: {value!r}")
        values[key] = value
    return values
