"""Reading and writing ``labels.yml``: the links and the color of the labels that have any."""

import re
from dataclasses import dataclass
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
_LABEL_KEYS = ("links", "color")
# A color as written: ``#`` and six lowercase hexadecimal digits.
_COLOR = re.compile(r"#[0-9a-f]{6}")
_COLOR_RULE = "色は #rrggbb の形にしてください"


@dataclass(frozen=True)
class LabelSettings:
    """What ``labels.yml`` holds for one label.

    Attributes
    ----------
    links : tuple of Link
        Its links, in their order.
    color : str or None
        Its color as ``check_color`` returns it, or None for the color the Web UI
        picks from the name.
    """

    links: tuple[Link, ...] = ()
    color: str | None = None

    def is_empty(self) -> bool:
        """Return whether there is nothing to write for the label.

        Returns
        -------
        bool
            True without links and without a color.
        """
        return not self.links and self.color is None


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


def check_color(color: str) -> str:
    """Return a label's color as written: stripped and lowercased.

    Parameters
    ----------
    color : str
        The color, ``#rrggbb`` in either case.

    Returns
    -------
    str
        The color in lowercase.

    Raises
    ------
    WorqueueError
        ``色は #rrggbb の形にしてください: <値>`` if it is not ``#`` and six
        hexadecimal digits.
    """
    lowered = color.strip().lower()
    if not _COLOR.fullmatch(lowered):
        raise WorqueueError(f"{_COLOR_RULE}: {color}")
    return lowered


def read_labels(data: Path) -> dict[str, LabelSettings]:
    """Read the links and the color of each label from ``labels.yml``.

    Parameters
    ----------
    data : Path
        The data/ directory.

    Returns
    -------
    dict of str to LabelSettings
        Each label with links or a color, in the order of the file. Empty without
        the file; a label written with neither is left out.

    Raises
    ------
    WorqueueError
        If the file is not UTF-8 or YAML, is not a mapping of label names (as
        ``check_label`` returns them) to a mapping of ``links`` and ``color`` only,
        or has an invalid ``links`` or ``color``. The message names the file.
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
    if not isinstance(labels, dict):
        raise WorqueueError(f"{LABELS_FILE}: ラベルの名前とその項目の組ではありません")
    read = {name: _label_settings(name, fields) for name, fields in labels.items()}
    return {name: settings for name, settings in read.items() if not settings.is_empty()}


def _label_settings(name: object, fields: object) -> LabelSettings:
    """Return one label of ``labels.yml``, or raise naming the file and the label."""
    if not is_label_as_written(name):
        raise WorqueueError(
            f"{LABELS_FILE}: ラベルの名前は前後に空白が無く「,」と改行を含まず「.」「..」でない空でない文字列にしてください: {name!r}"
        )
    if not isinstance(fields, dict) or not set(fields) <= set(_LABEL_KEYS):
        raise WorqueueError(f"{LABELS_FILE}: {name}: {', '.join(_LABEL_KEYS)} だけを持つマッピングにしてください: {fields!r}")
    links = links_as_written(fields.get("links", []))
    if links is None:
        raise WorqueueError(f"{LABELS_FILE}: {name}: {LINKS_RULE}: {fields['links']!r}")
    color = fields.get("color")
    if color is not None and not (isinstance(color, str) and _COLOR.fullmatch(color)):
        raise WorqueueError(f"{LABELS_FILE}: {name}: {_COLOR_RULE}: {color!r}")
    return LabelSettings(links, color)


def write_labels(data: Path, labels: dict[str, LabelSettings]) -> Path:
    """Write ``labels.yml`` with the links and the color of each label.

    Parameters
    ----------
    data : Path
        The data/ directory. It must exist.
    labels : dict of str to LabelSettings
        Each label's links, each as ``check_link`` returns it, and color. A label
        with neither is left out, and empty links have no key; the labels are
        written in the order of their names, and the file is ``{}`` when none is left.

    Returns
    -------
    Path
        The file written.
    """
    written = {name: _label_fields(labels[name]) for name in sorted(labels) if not labels[name].is_empty()}
    path = labels_path(data)
    write_text_atomic(path, yaml.safe_dump(written, sort_keys=False, allow_unicode=True, default_flow_style=None))
    return path


def _label_fields(settings: LabelSettings) -> dict[str, object]:
    """Return the mapping of one label as ``labels.yml`` holds it."""
    fields: dict[str, object] = {}
    if settings.links:
        fields["links"] = [link_fields(link) for link in settings.links]
    if settings.color is not None:
        fields["color"] = settings.color
    return fields
