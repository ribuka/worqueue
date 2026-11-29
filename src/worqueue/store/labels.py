"""Reading and writing ``labels.yml``: the links of the labels that have any."""

from pathlib import Path

import yaml

from worqueue.store.atomic import write_text_atomic
from worqueue.store.errors import WorqueueError
from worqueue.store.task import (
    LINKS_RULE,
    Link,
    is_label_as_written,
    link_fields,
    links_as_written,
)

LABELS_FILE = "labels.yml"
# The keys a label of ``labels.yml`` may have.
_LABEL_KEYS = ("links",)


def labels_path(data: Path) -> Path:
    """Return the path of ``labels.yml``.

    Parameters
    ----------
    data : Path
        The data/ directory.

    Returns
    -------
    Path
        ``data/labels.yml``.
    """
    return data / LABELS_FILE


def read_label_links(data: Path) -> dict[str, tuple[Link, ...]]:
    """Read the links of each label from ``labels.yml``.

    Parameters
    ----------
    data : Path
        The data/ directory.

    Returns
    -------
    dict of str to tuple of Link
        Each label with links and its links in their order, in the order of the
        file. Empty without the file; a label written with no links is left out.

    Raises
    ------
    WorqueueError
        If the file is not UTF-8 or YAML, is not a mapping of label names (as
        ``check_label`` returns them) to a mapping of ``links`` only, or has an
        invalid ``links``. The message names the file.
    """
    try:
        text = labels_path(data).read_text(encoding="utf-8")
    except FileNotFoundError:
        return {}
    except UnicodeDecodeError:
        raise WorqueueError(f"{LABELS_FILE}: UTF-8 として読めません") from None
    try:
        labels = yaml.safe_load(text)
    except (yaml.YAMLError, ValueError) as e:
        # Building a date that does not exist raises ValueError.
        raise WorqueueError(f"{LABELS_FILE}: YAML を読めません: {e}") from None
    if labels is None:
        return {}
    if not isinstance(labels, dict):
        raise WorqueueError(f"{LABELS_FILE}: ラベルの名前とその項目の組ではありません")
    read = {name: _label_links(name, fields) for name, fields in labels.items()}
    return {name: links for name, links in read.items() if links}


def _label_links(name: object, fields: object) -> tuple[Link, ...]:
    """Return the links of one label of ``labels.yml``, or raise naming the file and the label."""
    if not is_label_as_written(name):
        raise WorqueueError(
            f"{LABELS_FILE}: ラベルの名前は前後に空白が無く「,」と改行を含まない空でない文字列にしてください: {name!r}"
        )
    if not isinstance(fields, dict) or not set(fields) <= set(_LABEL_KEYS):
        raise WorqueueError(f"{LABELS_FILE}: {name}: {', '.join(_LABEL_KEYS)} だけを持つマッピングにしてください: {fields!r}")
    links = links_as_written(fields.get("links", []))
    if links is None:
        raise WorqueueError(f"{LABELS_FILE}: {name}: {LINKS_RULE}: {fields['links']!r}")
    return links


def write_label_links(data: Path, links: dict[str, tuple[Link, ...]]) -> Path:
    """Write ``labels.yml`` with the links of each label.

    Parameters
    ----------
    data : Path
        The data/ directory. It must exist.
    links : dict of str to tuple of Link
        Each label's links, each as ``check_link`` returns it. A label with no
        links is left out; the labels are written in the order of their names, and
        the file is ``{}`` when none has links.

    Returns
    -------
    Path
        The file written.
    """
    labels = {name: {"links": [link_fields(link) for link in links[name]]} for name in sorted(links) if links[name]}
    path = labels_path(data)
    write_text_atomic(path, yaml.safe_dump(labels, sort_keys=False, allow_unicode=True, default_flow_style=None))
    return path
