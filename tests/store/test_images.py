"""Tests of the images of task bodies: their types, their names, and saving them with the body in one commit."""

from collections.abc import Callable
from datetime import datetime
from pathlib import Path

import pytest

from worqueue.store.errors import WorqueueError
from worqueue.store.images import MAX_IMAGE_BYTES, NewImage, image_extension
from worqueue.store.ops import NewTask, TaskEdit, add_task, edit_task
from worqueue.store.task import body_of, read_task

Git = Callable[..., str]

# The time of the saves: the names of the images start with it.
SAVED = datetime.fromisoformat("2026-12-02T15:30:12+09:00")


@pytest.fixture
def task(data: Path, now: datetime) -> int:
    """Create a task without a body and return its ID."""
    created, _ = add_task(data, NewTask(title="タスク", kind="implement"), now)
    return created.id


def commit_count(git: Git, repo: Path) -> int:
    """Return the number of commits on HEAD."""
    return int(git(repo, "rev-list", "--count", "HEAD"))


def committed_files(git: Git, repo: Path) -> set[str]:
    """Return the files the last commit changed."""
    return set(git(repo, "show", "--name-only", "--format=", "HEAD").split())


@pytest.mark.parametrize(
    ("content", "extension"),
    [
        (bytes.fromhex("89504e470d0a1a0a") + b"x", "png"),
        (bytes.fromhex("ffd8ff") + b"x", "jpg"),
        (b"GIF87a", "gif"),
        (b"GIF89a", "gif"),
        (b"RIFF" + bytes(4) + b"WEBP", "webp"),
        (b"", None),
        (b"RIFF" + bytes(4) + b"WAVE", None),
        (b"RIFF" + bytes(3), None),
        (b"<svg></svg>", None),
    ],
    ids=["png", "jpeg", "gif87a", "gif89a", "webp", "empty", "riff-not-webp", "short-riff", "svg"],
)
def test_the_type_of_an_image_is_told_by_its_first_bytes(content: bytes, extension: str | None) -> None:
    """PNG, JPEG, GIF, and WebP are told by their first bytes; anything else is none of them."""
    assert image_extension(content) == extension


def test_images_the_body_refers_to_are_written_with_it_in_one_commit(
    data: Path, task: int, image_contents: dict[str, bytes], git: Git
) -> None:
    """Each image gets the time of the save as its name, then -2, ..., and the body refers to its place."""
    png, jpg = image_contents["png"], image_contents["jpg"]
    before = commit_count(git, data)
    edit = TaskEdit(
        body="a\n![](pending-image:1)\n![x](pending-image:2)", images=(NewImage("1", png), NewImage("2", jpg))
    )

    edit_task(data, task, edit, None, SAVED)

    assert body_of(read_task(data, task).markdown) == (
        "a\n![](../images/20261202T153012.png)\n![x](../images/20261202T153012-2.jpg)"
    )
    assert (data / "images" / "20261202T153012.png").read_bytes() == png
    assert (data / "images" / "20261202T153012-2.jpg").read_bytes() == jpg
    assert commit_count(git, data) == before + 1
    assert committed_files(git, data) == {
        "images/20261202T153012.png",
        "images/20261202T153012-2.jpg",
        f"tasks/{task}.md",
    }


def test_a_taken_stem_is_avoided_whatever_its_extension(
    data: Path, task: int, image_contents: dict[str, bytes]
) -> None:
    """An image of the same time and another type is neither overwritten nor reused: the new one is -2."""
    images = data / "images"
    images.mkdir()
    (images / "20261202T153012.gif").write_bytes(image_contents["gif"])

    edit_task(data, task, TaskEdit(body="![](pending-image:1)", images=(NewImage("1", image_contents["png"]),)), None, SAVED)

    assert body_of(read_task(data, task).markdown) == "![](../images/20261202T153012-2.png)"
    assert (images / "20261202T153012-2.png").read_bytes() == image_contents["png"]
    assert (images / "20261202T153012.gif").read_bytes() == image_contents["gif"]


def test_an_image_the_body_does_not_refer_to_is_neither_checked_nor_written(data: Path, task: int) -> None:
    """An image whose reference was taken out of the body is left out, even if it is no image."""
    edit_task(data, task, TaskEdit(body="本文", images=(NewImage("1", b"not an image"),)), None, SAVED)

    assert body_of(read_task(data, task).markdown) == "本文"
    assert not (data / "images").exists()


def test_a_pending_reference_without_its_image_stays_as_text(data: Path, task: int) -> None:
    """A pending reference to a number not sent is left as it is."""
    edit_task(data, task, TaskEdit(body="![](pending-image:3)"), None, SAVED)

    assert body_of(read_task(data, task).markdown) == "![](pending-image:3)"


@pytest.mark.parametrize(
    ("images", "message"),
    [
        ((NewImage("0", b"GIF89a"),), "画像の番号は 1 以上の整数にしてください: 0"),
        ((NewImage("1", b"GIF89a"), NewImage("1", b"GIF89a")), "画像の番号 1 が重なっています"),
        ((NewImage("1", b"GIF89a" + bytes(MAX_IMAGE_BYTES)),), "画像 1 が大きすぎます（10MB まで）"),
        ((NewImage("1", b"text"),), "画像 1 は PNG・JPEG・GIF・WebP にしてください"),
    ],
    ids=["number", "duplicate", "too-large", "not-an-image"],
)
def test_an_invalid_image_writes_nothing(
    data: Path, task: int, git: Git, images: tuple[NewImage, ...], message: str
) -> None:
    """An invalid image the body refers to is refused before anything is written."""
    before = read_task(data, task).markdown
    commits = commit_count(git, data)
    body = "".join(f"![](pending-image:{image.id})" for image in images)

    with pytest.raises(WorqueueError, match=f"^{message}$"):
        edit_task(data, task, TaskEdit(body=body, images=images), None, SAVED)

    assert read_task(data, task).markdown == before
    assert commit_count(git, data) == commits
    assert not (data / "images").exists()


def test_an_image_of_exactly_the_largest_size_is_taken(data: Path, task: int) -> None:
    """An image of ``MAX_IMAGE_BYTES`` bytes is not too large."""
    content = b"GIF89a" + bytes(MAX_IMAGE_BYTES - len(b"GIF89a"))

    edit_task(data, task, TaskEdit(body="![](pending-image:1)", images=(NewImage("1", content),)), None, SAVED)

    assert (data / "images" / "20261202T153012.gif").stat().st_size == MAX_IMAGE_BYTES


def test_adding_a_task_writes_its_images_in_its_commit(data: Path, image_contents: dict[str, bytes], git: Git) -> None:
    """``add_task`` puts the images in the commit that creates the task."""
    new = NewTask(
        title="図", kind="implement", body="![構成図](pending-image:1)", images=(NewImage("1", image_contents["webp"]),)
    )

    created, _ = add_task(data, new, SAVED)

    assert body_of(created.markdown) == "![構成図](../images/20261202T153012.webp)"
    assert (data / "images" / "20261202T153012.webp").read_bytes() == image_contents["webp"]
    assert committed_files(git, data) == {
        "images/20261202T153012.webp",
        f"tasks/{created.id}.md",
        "next_id",
        "queue.md",
        ".gitignore",
    }
