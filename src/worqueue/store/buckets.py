"""Reading and writing ``buckets.yml``: the links of the buckets that have any."""

from pathlib import Path

import yaml

from worqueue.store.atomic import write_text_atomic
from worqueue.store.errors import WorqueueError
from worqueue.store.task import (
    LINKS_RULE,
    Link,
    is_bucket_as_written,
    link_fields,
    links_as_written,
)

BUCKETS_FILE = "buckets.yml"
# The keys a bucket of ``buckets.yml`` may have.
_BUCKET_KEYS = ("links",)


def buckets_path(data: Path) -> Path:
    """Return the path of ``buckets.yml``.

    Parameters
    ----------
    data : Path
        The data/ directory.

    Returns
    -------
    Path
        ``data/buckets.yml``.
    """
    return data / BUCKETS_FILE


def read_buckets(data: Path) -> dict[str, tuple[Link, ...]]:
    """Read the links of each bucket from ``buckets.yml``.

    Parameters
    ----------
    data : Path
        The data/ directory.

    Returns
    -------
    dict of str to tuple of Link
        Each bucket with links, in the order of the file. Empty without the file;
        a bucket written without links (or with ``links: []``) is left out.

    Raises
    ------
    WorqueueError
        If the file is not UTF-8 or YAML, is not a mapping of bucket names (as
        ``check_bucket`` returns them) to a mapping of ``links`` only, or has an
        invalid ``links``. The message names the file.
    """
    try:
        text = buckets_path(data).read_text(encoding="utf-8")
    except FileNotFoundError:
        return {}
    except UnicodeDecodeError:
        raise WorqueueError(f"{BUCKETS_FILE}: UTF-8 として読めません") from None
    try:
        buckets = yaml.safe_load(text)
    except (yaml.YAMLError, ValueError) as e:
        # Building a date that does not exist raises ValueError.
        raise WorqueueError(f"{BUCKETS_FILE}: YAML を読めません: {e}") from None
    if not isinstance(buckets, dict):
        raise WorqueueError(f"{BUCKETS_FILE}: バケットの名前とその項目の組ではありません")
    read = {name: _bucket_links(name, fields) for name, fields in buckets.items()}
    return {name: links for name, links in read.items() if links}


def _bucket_links(name: object, fields: object) -> tuple[Link, ...]:
    """Return the links of one bucket of ``buckets.yml``, or raise naming the file and the bucket."""
    if not is_bucket_as_written(name):
        raise WorqueueError(
            f"{BUCKETS_FILE}: バケットの名前は前後に空白が無く「,」と改行を含まず「.」「..」「None」でない空でない文字列にしてください: {name!r}"
        )
    if not isinstance(fields, dict) or not set(fields) <= set(_BUCKET_KEYS):
        raise WorqueueError(f"{BUCKETS_FILE}: {name}: {', '.join(_BUCKET_KEYS)} だけを持つマッピングにしてください: {fields!r}")
    links = links_as_written(fields.get("links", []))
    if links is None:
        raise WorqueueError(f"{BUCKETS_FILE}: {name}: {LINKS_RULE}: {fields['links']!r}")
    return links


def write_buckets(data: Path, buckets: dict[str, tuple[Link, ...]]) -> Path:
    """Write ``buckets.yml`` with the links of each bucket.

    Parameters
    ----------
    data : Path
        The data/ directory. It must exist.
    buckets : dict of str to tuple of Link
        Each bucket's links, each as ``check_link`` returns it. A bucket without
        links is left out; the buckets are written in the order of their names, and
        the file is ``{}`` when none is left.

    Returns
    -------
    Path
        The file written.
    """
    written = {name: {"links": [link_fields(link) for link in buckets[name]]} for name in sorted(buckets) if buckets[name]}
    path = buckets_path(data)
    write_text_atomic(path, yaml.safe_dump(written, sort_keys=False, allow_unicode=True, default_flow_style=None))
    return path
