"""Bodies of the Web UI's requests (its writes, and the finding of a body's tables), and how they become the data layer's inputs."""

import base64
from datetime import date
from typing import Self

from pydantic import BaseModel, ConfigDict, model_validator

from worqueue.store.errors import WorqueueError
from worqueue.store.images import NewImage, pending_reference
from worqueue.store.label_ops import LabelEdit
from worqueue.store.ops import NewTask, TaskEdit
from worqueue.store.task import MY_ASSIGNEE, Link
from worqueue.web.opener import OpenAction

_NOT_NULL_EDIT_FIELDS = ("title", "status", "kind", "assignee", "depends_on", "labels", "links", "body", "images", "reason")


class _Body(BaseModel):
    """A request body: unknown keys are refused."""

    model_config = ConfigDict(extra="forbid")


class LinkBody(_Body):
    """A link of a task: its location and, if any, its name to show."""

    url: str
    title: str | None = None

    def to_link(self) -> Link:
        """Return the link, unchecked (the data layer checks it).

        Returns
        -------
        Link
            The same values.
        """
        return Link(self.url, self.title)


def _links(bodies: list[LinkBody]) -> tuple[Link, ...]:
    """Return the links of a request body."""
    return tuple(body.to_link() for body in bodies)


class ImageBody(_Body):
    """An image pasted or dropped into a body: the number of its pending reference and its content in base64."""

    id: str
    data: str


def _images(body: str | None, bodies: list[ImageBody]) -> tuple[NewImage, ...]:
    """Return the images ``body`` refers to, decoded; the others are left out unchecked (as ``place_images`` does).

    Raises ``WorqueueError`` if one of them is not base64.
    """
    if body is None:
        return ()
    images = []
    for image in bodies:
        if pending_reference(image.id) not in body:
            continue
        try:
            content = base64.b64decode(image.data, validate=True)
        except ValueError as error:  # binascii.Error, or a character that is not ASCII
            raise WorqueueError(f"画像 {image.id} を base64 として読めません") from error
        images.append(NewImage(image.id, content))
    return tuple(images)


class NewTaskBody(_Body):
    """``POST /api/tasks``: the task to create, as ``wq add`` takes it, and the task it is made from."""

    title: str
    kind: str
    assignee: str = MY_ASSIGNEE
    bucket: str | None = None
    due: date | None = None
    depends_on: list[int] = []
    labels: list[str] = []
    links: list[LinkBody] = []
    status: str = "todo"
    body: str = ""
    based_on: int | None = None
    images: list[ImageBody] = []

    def to_new_task(self) -> NewTask:
        """Return the task for ``add_task``.

        Returns
        -------
        NewTask
            The same values, with the images the body refers to decoded.

        Raises
        ------
        WorqueueError
            If an image the body refers to is not base64.
        """
        return NewTask(
            title=self.title,
            kind=self.kind,
            assignee=self.assignee,
            bucket=self.bucket,
            due=self.due,
            depends_on=tuple(self.depends_on),
            labels=tuple(self.labels),
            links=_links(self.links),
            status=self.status,
            body=self.body,
            based_on=self.based_on,
            images=_images(self.body, self.images),
        )


class EditBody(_Body):
    """``PATCH /api/tasks/{id}``: the fields to change. A field left out keeps its value.

    ``bucket`` and ``due`` may be null (remove the bucket or the due date); the
    other fields may not.
    ``depends_on`` is the whole new list of dependencies, ``labels`` of labels,
    ``links`` of links. ``images`` are those pasted or dropped into ``body``.
    """

    version: str
    title: str | None = None
    status: str | None = None
    kind: str | None = None
    assignee: str | None = None
    bucket: str | None = None
    due: date | None = None
    depends_on: list[int] | None = None
    labels: list[str] | None = None
    links: list[LinkBody] | None = None
    body: str | None = None
    images: list[ImageBody] = []
    reason: str | None = None

    @model_validator(mode="after")
    def _refuse_nulls(self) -> Self:
        """Refuse null for a field given, except ``bucket`` and ``due``."""
        nulls = [name for name in _NOT_NULL_EDIT_FIELDS if name in self.model_fields_set and getattr(self, name) is None]
        if nulls:
            raise ValueError(f"null にできない項目です: {', '.join(nulls)}")
        return self

    def to_edit(self) -> TaskEdit:
        """Return the edit for ``edit_task``.

        Returns
        -------
        TaskEdit
            The fields given, with ``bucket: null`` as ``clear_bucket`` and
            ``due: null`` as ``clear_due``. ``depends_on``,
            ``labels``, and ``links`` are passed whole: ``edit_task`` resolves them
            against the file it reads under the lock, after checking the version.
            The images the body refers to are decoded.

        Raises
        ------
        WorqueueError
            If an image the body refers to is not base64.
        """
        return TaskEdit(
            title=self.title,
            status=self.status,
            kind=self.kind,
            assignee=self.assignee,
            bucket=self.bucket,
            clear_bucket="bucket" in self.model_fields_set and self.bucket is None,
            due=self.due,
            clear_due="due" in self.model_fields_set and self.due is None,
            depends_on=None if self.depends_on is None else tuple(self.depends_on),
            labels=None if self.labels is None else tuple(self.labels),
            links=None if self.links is None else _links(self.links),
            body=self.body,
            images=_images(self.body, self.images),
        )


class LabelEditBody(_Body):
    """``PATCH /api/labels/{name}``: the whole new list of a label's links, its color, or both.

    ``version`` is the version of ``labels.yml`` from ``GET /api/labels``. A field
    left out keeps its value; ``color: null`` takes the color out, ``links: null`` is
    refused. One of the two is needed.
    """

    version: str
    links: list[LinkBody] | None = None
    color: str | None = None

    @model_validator(mode="after")
    def _refuse_nothing(self) -> Self:
        """Refuse ``links: null``, and a body without ``links`` and ``color``."""
        if "links" in self.model_fields_set and self.links is None:
            raise ValueError("null にできない項目です: links")
        if not {"links", "color"} & self.model_fields_set:
            raise ValueError("links か color を指定してください")
        return self

    def to_edit(self) -> LabelEdit:
        """Return the edit for ``edit_label``, unchecked (the data layer checks it).

        Returns
        -------
        LabelEdit
            ``links`` whole (resolved against the file read under the lock), and
            ``color: null`` as ``clear_color``.
        """
        return LabelEdit(
            links=None if self.links is None else _links(self.links),
            color=self.color,
            clear_color="color" in self.model_fields_set and self.color is None,
        )


class LabelRenameBody(_Body):
    """``POST /api/labels/{name}/rename``: the new name, and whether to merge into a label that has it.

    ``version`` is the version of ``labels.yml`` from ``GET /api/labels``.
    """

    version: str
    name: str
    merge: bool = False


class BucketRenameBody(_Body):
    """``POST /api/buckets/{name}/rename``: the new name, and whether to merge into a bucket that has it.

    No version is taken: the task files are read again under the lock.
    """

    name: str
    merge: bool = False


class LabelDeleteBody(_Body):
    """``POST /api/labels/{name}/delete``: the version of ``labels.yml`` from ``GET /api/labels``."""

    version: str


class OpenLinkBody(_Body):
    """How to open a task's or a label's link, and the version of the file read.

    ``POST /api/tasks/{id}/links/{index}/open`` takes the version of the task file,
    ``POST /api/labels/{name}/links/{index}/open`` that of ``labels.yml``.
    """

    version: str
    action: OpenAction


class LogBody(_Body):
    """``POST /api/tasks/{id}/log``: one history entry."""

    version: str
    content: str


class CloseBody(_Body):
    """``POST /api/tasks/{id}/close``: the status to close the task as, and why, if given."""

    version: str
    status: str = "done"
    reason: str | None = None


class MoveBody(_Body):
    """``POST /api/tasks/{id}/move``: the task to put it before, or null for the bottom.

    ``version`` is the version of ``queue.md`` from ``GET /api/queue``.
    """

    version: str
    before: int | None


class MarkdownTablesBody(_Body):
    """The Markdown whose tables to find: the body typed in the edit form."""

    text: str
