"""The images of task bodies in data/images/: checking them, naming them, and putting them in a body.

An image comes with the body that refers to it by a pending reference,
``![<alt>](pending-image:<id>)``. When the body is saved, each image it refers to
gets a name from the time of the save and is written to ``data/images/``, and its
references become ``![<alt>](../images/<name>)`` (relative to ``tasks/<ID>.md``).
"""

import re
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from worqueue.store.atomic import write_bytes_atomic
from worqueue.store.errors import WorqueueError

IMAGES_DIR = "images"
# The largest image accepted, in bytes.
MAX_IMAGE_BYTES = 10 * 1024 * 1024
# The name of an image of data/images/: the time of the save, a number from 2 if that time is taken, and its type.
IMAGE_NAME = re.compile(r"[0-9]{8}T[0-9]{6}(-[1-9][0-9]*)?\.(png|jpg|gif|webp)")
_STEM_FORMAT = "%Y%m%dT%H%M%S"
_PENDING_ID = re.compile(r"[1-9][0-9]*")
# The first bytes of each type of image, and the extension of its name.
_SIGNATURES = (
    (b"\x89PNG\r\n\x1a\n", "png"),
    (b"\xff\xd8\xff", "jpg"),
    (b"GIF87a", "gif"),
    (b"GIF89a", "gif"),
)
_WEBP_LENGTH = 12


@dataclass(frozen=True)
class NewImage:
    """An image to save with a body, which refers to it by ``pending_reference(id)``.

    Attributes
    ----------
    id : str
        The number of its pending reference: an integer from 1, as a string.
    content : bytes
        The file's content.
    """

    id: str
    content: bytes


def pending_reference(image_id: str) -> str:
    """Return the end of the pending reference to image ``image_id`` that a body holds: ``](pending-image:<id>)``.

    Parameters
    ----------
    image_id : str
        The number of the image.

    Returns
    -------
    str
        The text replaced by the image's place when the body is saved.
    """
    return f"](pending-image:{image_id})"


def image_extension(content: bytes) -> str | None:
    """Return the extension of an image's name by its first bytes, or None if it is no PNG, JPEG, GIF, or WebP.

    Parameters
    ----------
    content : bytes
        The image's content.

    Returns
    -------
    str or None
        ``png``, ``jpg``, ``gif``, or ``webp``; None for any other content (empty too).
    """
    for signature, extension in _SIGNATURES:
        if content.startswith(signature):
            return extension
    if len(content) >= _WEBP_LENGTH and content[:4] == b"RIFF" and content[8:12] == b"WEBP":
        return "webp"
    return None


def place_images(
    data: Path, body: str, images: Sequence[NewImage], now: datetime
) -> tuple[str, list[tuple[Path, bytes]]]:
    """Name the images ``body`` refers to, and return the body referring to their places and the files to write.

    Call it under the write lock: the names are chosen from the files of
    ``data/images/``. An image the body does not refer to is left out before
    anything is checked.

    Parameters
    ----------
    data : Path
        The data/ directory.
    body : str
        The body, with pending references.
    images : Sequence of NewImage
        The images, in the order they were put in the body.
    now : datetime
        The time of the save: each name is ``<yyyymmddThhmmss>``, then ``-2``, ``-3``, ... while that
        stem is taken by a file of ``data/images/`` (of any extension) or by an earlier image of the call.

    Returns
    -------
    tuple of (str, list of tuple of (Path, bytes))
        The body with each pending reference of the images replaced by ``](../images/<name>)``, and
        each image's file and content, in the order of ``images``.

    Raises
    ------
    WorqueueError
        If an image the body refers to has an ID that is no integer from 1, the same ID as another,
        more than ``MAX_IMAGE_BYTES`` bytes, or no PNG, JPEG, GIF, or WebP content.
    """
    referred = [image for image in images if pending_reference(image.id) in body]
    extensions = _checked_extensions(referred)
    taken = _taken_stems(data / IMAGES_DIR)
    stem = now.strftime(_STEM_FORMAT)
    files = []
    for image, extension in zip(referred, extensions, strict=True):
        name = f"{_free_stem(stem, taken)}.{extension}"
        taken.add(name.rsplit(".", 1)[0])
        body = body.replace(pending_reference(image.id), f"](../{IMAGES_DIR}/{name})")
        files.append((data / IMAGES_DIR / name, image.content))
    return body, files


def write_images(files: list[tuple[Path, bytes]]) -> list[Path]:
    """Write the files ``place_images`` returned, creating ``data/images/`` if needed.

    Parameters
    ----------
    files : list of tuple of (Path, bytes)
        Each file and its content.

    Returns
    -------
    list of Path
        The files written, in order.
    """
    for path, content in files:
        path.parent.mkdir(exist_ok=True)
        write_bytes_atomic(path, content)
    return [path for path, _ in files]


def _checked_extensions(images: list[NewImage]) -> list[str]:
    """Return the extension of each image's name, or raise if an ID or an image is invalid."""
    seen = set()
    extensions = []
    for image in images:
        if _PENDING_ID.fullmatch(image.id) is None:
            raise WorqueueError(f"画像の番号は 1 以上の整数にしてください: {image.id}")
        if image.id in seen:
            raise WorqueueError(f"画像の番号 {image.id} が重なっています")
        seen.add(image.id)
        if len(image.content) > MAX_IMAGE_BYTES:
            raise WorqueueError(f"画像 {image.id} が大きすぎます（10MB まで）")
        extension = image_extension(image.content)
        if extension is None:
            raise WorqueueError(f"画像 {image.id} は PNG・JPEG・GIF・WebP にしてください")
        extensions.append(extension)
    return extensions


def _taken_stems(directory: Path) -> set[str]:
    """Return the names without extension of the files of ``directory`` (none if it does not exist)."""
    if not directory.is_dir():
        return set()
    return {path.stem for path in directory.iterdir()}


def _free_stem(stem: str, taken: set[str]) -> str:
    """Return ``stem``, or the first of ``<stem>-2``, ``<stem>-3``, ... not in ``taken``."""
    candidate = stem
    number = 1
    while candidate in taken:
        number += 1
        candidate = f"{stem}-{number}"
    return candidate
