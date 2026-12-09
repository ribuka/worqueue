"""The Web UI's server: its routes on the data layer, the static page, and error responses.

Every write goes through ``worqueue.store.ops``, ``worqueue.store.note_ops``,
``worqueue.store.label_ops``, or ``worqueue.store.bucket_ops`` (one operation, one
commit), with the version of the file the page read, so a file changed after the page
read it is not overwritten (409); renaming a bucket takes no version, as it reads the
task and note files and ``buckets.yml`` again under the lock. Opening a task's, a
note's, a label's, or a bucket's local link checks the version the same way, so that
its index names the link the page showed.

A label's or a bucket's name is a path parameter that may hold ``/`` (``check_label``
and ``check_bucket`` allow it):
its routes take it with Starlette's ``path`` convertor, because the server decodes
``%2F`` before routing and a plain parameter matches no ``/``.
"""

import importlib.metadata
import os
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from typing import Annotated

import psutil
from fastapi import FastAPI, Query, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.responses import Response
from starlette.types import Scope

from worqueue.store.bucket_ops import (
    edit_bucket,
    list_buckets,
    rename_bucket,
    show_bucket,
)
from worqueue.store.buckets import buckets_path
from worqueue.store.errors import StaleError, WorqueueError
from worqueue.store.images import IMAGE_NAME, IMAGES_DIR
from worqueue.store.label_ops import (
    delete_label,
    edit_label,
    list_labels,
    rename_label,
    show_label,
)
from worqueue.store.labels import labels_path
from worqueue.store.note import note_path
from worqueue.store.note_ops import (
    add_note,
    checked_note_filter,
    delete_note,
    edit_note,
    list_notes,
    note_tasks,
    notes_of_task,
    show_note,
)
from worqueue.store.ops import (
    MoveTarget,
    add_task,
    checked_filter,
    close_task,
    dependency_tasks,
    edit_task,
    graph_tasks,
    list_closed,
    list_queue,
    log_task,
    move_task,
    show_task,
    suggest_queue,
)
from worqueue.store.queue import QUEUE_FILE, read_queue
from worqueue.store.task import (
    CLOSED_STATUSES,
    Link,
    Task,
    body_of,
    history_of,
    task_ids,
    task_path,
)
from worqueue.store.versions import (
    MISSING_VERSION,
    FileVersion,
    check_versions,
    file_version,
)
from worqueue.web.bodies import (
    BucketEditBody,
    BucketRenameBody,
    CloseBody,
    EditBody,
    LabelDeleteBody,
    LabelEditBody,
    LabelRenameBody,
    LogBody,
    MarkdownTablesBody,
    MoveBody,
    NewNoteBody,
    NewTaskBody,
    NoteDeleteBody,
    NoteEditBody,
    OpenLinkBody,
)
from worqueue.web.guard import RequestGuard
from worqueue.web.markdown import render_markdown, table_ranges
from worqueue.web.opener import Opener, SystemOpener, open_link

STATIC = Path(__file__).parent / "static"
# The ``Cache-Control`` of the page and its files: the browser asks the server before each use.
# Without it, the browser guesses from ``Last-Modified`` how long its copy stays fresh and uses it
# without asking, so a server of another version on the same port shows the old page (Issue #175).
PAGE_CACHE_CONTROL = "no-cache"
# How many matching closed tasks one page of ``GET /api/closed`` holds, the largest ID first.
CLOSED_PER_PAGE = 100
# How many closed tasks of each group ``GET /api/closed/groups`` answers, the largest ID first.
CLOSED_GROUP_SHOWN = 20
# The fields of a task ``GET /api/closed/groups`` groups the closed tasks by.
GROUP_FIELDS = ("bucket", "assignee")
# The ``app`` of ``GET /api/server``: tells ``wq serve`` that a server on the port is a Worqueue.
SERVER_APP = "worqueue"
# The media type of each extension of an image of data/images/.
IMAGE_TYPES = {"png": "image/png", "jpg": "image/jpeg", "gif": "image/gif", "webp": "image/webp"}


def create_app(
    data: Path, now: Callable[[], datetime], opener: Opener | None = None, *, memory_refresh_seconds: int
) -> FastAPI:
    """Return the Web UI's application for a data/ directory.

    Parameters
    ----------
    data : Path
        The data/ directory. It may not exist yet.
    now : Callable[[], datetime]
        Returns the current time: for the history entries of writes, and for the day
        the suggestions are judged on (its local date).
    opener : Opener or None
        Opens the tasks' local links; None for ``SystemOpener`` (Explorer and the
        default applications). Tests pass one that records the calls.
    memory_refresh_seconds : int
        Seconds between two reads of the server's memory by the sidebar (from the
        settings of ``wq serve``); 0 shows no memory and ``/api/status`` reads none.

    Returns
    -------
    FastAPI
        The application, with the page at ``/``, its files at ``/static``, and the
        API at ``/api``.
    """
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    app.add_middleware(RequestGuard)
    app.mount("/static", _RevalidatedStaticFiles(directory=STATIC), name="static")
    app.add_exception_handler(StaleError, _error_response(409))
    app.add_exception_handler(WorqueueError, _error_response(400))

    @app.get("/")
    def index() -> FileResponse:
        return FileResponse(STATIC / "index.html", headers={"Cache-Control": PAGE_CACHE_CONTROL})

    _add_read_routes(app, data, now)
    _add_closed_groups_route(app, data)
    _add_status_route(app, memory_refresh_seconds)
    _add_image_route(app, data)
    _add_markdown_route(app)
    _add_write_routes(app, data, now)
    _add_note_routes(app, data, now)
    _add_label_write_routes(app, data)
    _add_bucket_routes(app, data)
    _add_open_route(app, data, SystemOpener() if opener is None else opener)
    return app


class _RevalidatedStaticFiles(StaticFiles):
    """The page's files, each answer (200 or 304) with ``PAGE_CACHE_CONTROL``."""

    def file_response(
        self, full_path: str | os.PathLike[str], stat_result: os.stat_result, scope: Scope, status_code: int = 200
    ) -> Response:
        """Return Starlette's answer for a file, with ``Cache-Control`` added.

        Parameters
        ----------
        full_path : str or os.PathLike[str]
            The file.
        stat_result : os.stat_result
            Its status.
        scope : Scope
            The request.
        status_code : int
            The status of a full answer.

        Returns
        -------
        Response
            The file, or 304 when the request's ``If-None-Match`` or ``If-Modified-Since`` still holds.
        """
        response = super().file_response(full_path, stat_result, scope, status_code)
        response.headers["Cache-Control"] = PAGE_CACHE_CONTROL
        return response


def _add_status_route(app: FastAPI, memory_refresh_seconds: int) -> None:
    """Add the route of the server's status, shown at the bottom of the sidebar: its version and memory."""
    version = importlib.metadata.version("worqueue")

    @app.get("/api/status")
    def status() -> dict:
        # Reads nothing of data/, so it answers even without one.
        memory = None if memory_refresh_seconds == 0 else psutil.Process().memory_info().rss
        return {"version": version, "memory_bytes": memory, "memory_refresh_seconds": memory_refresh_seconds}


def _add_read_routes(app: FastAPI, data: Path, now: Callable[[], datetime]) -> None:
    """Add the routes that read: the server, the queue, the suggestions, the closed tasks, the graph, the labels, and one task."""
    # Versions are read before the content: a change in between makes them stale, never newer.

    @app.get("/api/server")
    def server() -> dict:
        # ``wq serve`` asks this before listening, to find a Worqueue already serving the same data/.
        return {"app": SERVER_APP, "data": str(data.resolve())}

    @app.get("/api/queue")
    def queue() -> dict:
        version = file_version(data / QUEUE_FILE)
        versions = _task_versions(data, read_queue(data))
        tasks = list_queue(data)
        return {
            "tasks": [task.summary(i) for i, task in enumerate(tasks, start=1)],
            "version": version,
            "task_versions": {str(task.id): versions.get(task.id, MISSING_VERSION) for task in tasks},
        }

    @app.get("/api/suggest")
    def suggest() -> dict:
        # The JSON of ``wq suggest --json``.
        return {
            "suggestions": [
                {"task": s.task.summary(s.position), "reasons": [reason.summary() for reason in s.reasons]}
                for s in suggest_queue(data, now())
            ]
        }

    @app.get("/api/closed")
    def closed(
        label: Annotated[list[str] | None, Query()] = None,
        assignee: str | None = None,
        bucket: str | None = None,
        kind: str | None = None,
        q: str | None = None,
        status: str | None = None,
        page: int = 1,
    ) -> dict:
        if page < 1:
            raise WorqueueError(f"ページは 1 以上にしてください: {page}")
        versions, matching, tasks = _read_closed(data, tuple(label or ()), assignee, bucket, kind, q, status)
        start = (page - 1) * CLOSED_PER_PAGE
        shown = tasks[start : start + CLOSED_PER_PAGE]
        return {
            "tasks": [task.summary(None) for task in shown],
            "total": len(tasks),
            "counts": {s: sum(task.status == s for task in matching) for s in CLOSED_STATUSES},
            "page": page,
            "per_page": CLOSED_PER_PAGE,
            "task_versions": {str(task.id): versions.get(task.id, MISSING_VERSION) for task in shown},
        }

    @app.get("/api/graph")
    def graph() -> dict:
        queue, outside, missing = graph_tasks(data)
        return {
            "tasks": [task.summary(i) for i, task in enumerate(queue, start=1)] + [task.summary(None) for task in outside],
            "missing": missing,
        }

    @app.get("/api/labels")
    def labels() -> dict:
        version = file_version(labels_path(data))
        return {"labels": [label.summary() for label in list_labels(data)], "version": version}

    @app.get("/api/tasks/{task_id}")
    def task(task_id: int) -> dict:
        version = file_version(task_path(data, task_id))
        found, position = show_task(data, task_id)
        body = body_of(found.markdown)
        return {
            "task": {**found.summary(position), "markdown": found.markdown.strip("\n")},
            "body": body,
            "version": version,
            "body_html": render_markdown(body, checkable=True),
            "history_html": render_markdown(history_of(found.markdown)),
            "dependencies": _task_references(dependency_tasks(data, found)),
            "notes": [note.brief() for note in notes_of_task(data, task_id)],
        }


def _add_closed_groups_route(app: FastAPI, data: Path) -> None:
    """Add the route that reads the closed tasks grouped by a bucket or an assignee (the board's value columns)."""

    @app.get("/api/closed/groups")
    def closed_groups(
        by: str,
        label: Annotated[list[str] | None, Query()] = None,
        assignee: str | None = None,
        bucket: str | None = None,
        kind: str | None = None,
        q: str | None = None,
        status: str | None = None,
    ) -> dict:
        if by not in GROUP_FIELDS:
            raise WorqueueError(f"グループは {', '.join(GROUP_FIELDS)} のどれかにしてください: {by}")
        versions, _, tasks = _read_closed(data, tuple(label or ()), assignee, bucket, kind, q, status)
        groups: dict[str | None, list[Task]] = {}
        for task in tasks:
            groups.setdefault(getattr(task, by), []).append(task)
        # The names in Python's order of strings, the tasks without a bucket (None) last.
        values = sorted(groups, key=lambda value: (value is None, value or ""))
        shown = [task for value in values for task in groups[value][:CLOSED_GROUP_SHOWN]]
        return {
            "groups": [
                {
                    "value": value,
                    "total": len(groups[value]),
                    "tasks": [task.summary(None) for task in groups[value][:CLOSED_GROUP_SHOWN]],
                }
                for value in values
            ],
            "task_versions": {str(task.id): versions.get(task.id, MISSING_VERSION) for task in shown},
        }


def _add_image_route(app: FastAPI, data: Path) -> None:
    """Add the route that reads an image of the bodies from data/images/: no lock, nothing created."""

    @app.get("/api/images/{name}", response_model=None)
    def image(name: str) -> FileResponse | JSONResponse:
        # Only a name of IMAGE_NAME: no other file of data/ can be named.
        match = IMAGE_NAME.fullmatch(name)
        path = data / IMAGES_DIR / name
        if match is None or not path.is_file():
            return JSONResponse({"error": f"画像がありません: {name}"}, status_code=404)
        return FileResponse(path, media_type=IMAGE_TYPES[match.group(2)])


def _add_markdown_route(app: FastAPI) -> None:
    """Add the route that finds the tables of a body typed, for the table dialog: it reads nothing of data/."""

    @app.post("/api/markdown/tables")
    def tables(body: MarkdownTablesBody) -> dict:
        return {
            "tables": [
                {"start": table.start, "end": table.end, "nested": table.nested} for table in table_ranges(body.text)
            ]
        }


def _add_write_routes(app: FastAPI, data: Path, now: Callable[[], datetime]) -> None:
    """Add the routes that write a task: add, edit, log, close, and move."""

    def task_file(task_id: int, version: str) -> tuple[FileVersion, ...]:
        return (FileVersion(task_path(data, task_id), version),)

    @app.post("/api/tasks", status_code=201)
    def add(body: NewTaskBody) -> dict:
        created, position = add_task(data, body.to_new_task(), now())
        return {"task": created.summary(position)}

    @app.patch("/api/tasks/{task_id}")
    def edit(task_id: int, body: EditBody) -> dict:
        expected = task_file(task_id, body.version)
        result = edit_task(data, task_id, body.to_edit(), body.reason, now(), expected=expected)
        return {"task": result.task.summary(result.position), "changed": list(result.changed)}

    @app.post("/api/tasks/{task_id}/log")
    def log(task_id: int, body: LogBody) -> dict:
        logged, position = log_task(data, task_id, body.content, now(), expected=task_file(task_id, body.version))
        return {"task": logged.summary(position)}

    @app.post("/api/tasks/{task_id}/close")
    def close(task_id: int, body: CloseBody) -> dict:
        expected = task_file(task_id, body.version)
        closed = close_task(data, task_id, body.status, body.reason, now(), expected=expected)
        return {"task": closed.summary(None)}

    @app.post("/api/tasks/{task_id}/move")
    def move(task_id: int, body: MoveBody) -> dict:
        target = MoveTarget("bottom") if body.before is None else MoveTarget("before", body.before)
        expected = (FileVersion(data / QUEUE_FILE, body.version),)
        moved, start, end = move_task(data, task_id, target, None, now(), expected=expected)
        return {"task": moved.summary(end), "from": start}


def _add_note_routes(app: FastAPI, data: Path, now: Callable[[], datetime]) -> None:
    """Add the routes of the notes: list, read one, add, edit, and delete."""

    def note_file(note_id: int, version: str) -> tuple[FileVersion, ...]:
        return (FileVersion(note_path(data, note_id), version),)

    # The JSON of ``wq note list --json``.
    @app.get("/api/notes")
    def notes(
        person: Annotated[list[str] | None, Query()] = None,
        bucket: str | None = None,
        label: Annotated[list[str] | None, Query()] = None,
        q: str | None = None,
        state: str = "active",
    ) -> dict:
        condition = checked_note_filter(
            people=tuple(person or ()), bucket=bucket, labels=tuple(label or ()), search=q, state=state
        )
        return {"notes": [note.summary() for note in list_notes(data) if condition.matches(note)]}

    @app.get("/api/notes/{note_id}")
    def note(note_id: int) -> dict:
        version = file_version(note_path(data, note_id))
        found = show_note(data, note_id)
        return {
            "note": {**found.summary(), "body": found.body},
            "body": found.body,
            "version": version,
            "body_html": render_markdown(found.body, checkable=True),
            "tasks": _task_references(note_tasks(data, found)),
        }

    @app.post("/api/notes", status_code=201)
    def add(body: NewNoteBody) -> dict:
        return {"note": add_note(data, body.to_new_note(), now()).summary()}

    @app.patch("/api/notes/{note_id}")
    def edit(note_id: int, body: NoteEditBody) -> dict:
        edited, changed = edit_note(data, note_id, body.to_edit(), now(), expected=note_file(note_id, body.version))
        return {"note": edited.summary(), "changed": list(changed)}

    @app.post("/api/notes/{note_id}/delete")
    def delete(note_id: int, body: NoteDeleteBody) -> dict:
        return {"id": delete_note(data, note_id, expected=note_file(note_id, body.version)).id}


def _add_label_write_routes(app: FastAPI, data: Path) -> None:
    """Add the routes that write a label: edit (its links and color), rename, and delete."""

    def labels_file(version: str) -> tuple[FileVersion, ...]:
        return (FileVersion(labels_path(data), version),)

    @app.patch("/api/labels/{name:path}")
    def edit_one_label(name: str, body: LabelEditBody) -> dict:
        settings, _ = edit_label(data, name, body.to_edit(), expected=labels_file(body.version))
        return {"name": name.strip(), "links": [link.summary() for link in settings.links], "color": settings.color}

    # The JSON of ``wq label rename --json`` and ``wq label delete --json``.
    @app.post("/api/labels/{name:path}/rename")
    def rename(name: str, body: LabelRenameBody) -> dict:
        tasks, notes, _ = rename_label(data, name, body.name, body.merge, expected=labels_file(body.version))
        return {"label": show_label(data, body.name).summary(), "tasks": tasks, "notes": notes}

    @app.post("/api/labels/{name:path}/delete")
    def delete(name: str, body: LabelDeleteBody) -> dict:
        tasks, notes = delete_label(data, name, expected=labels_file(body.version))
        return {"name": name.strip(), "tasks": tasks, "notes": notes}


def _add_bucket_routes(app: FastAPI, data: Path) -> None:
    """Add the routes of the buckets: list them, edit one's links, and rename one."""

    # The JSON of ``wq bucket list --json``, and the version of ``buckets.yml``.
    @app.get("/api/buckets")
    def buckets() -> dict:
        version = file_version(buckets_path(data))
        return {"buckets": [bucket.summary() for bucket in list_buckets(data)], "version": version}

    @app.patch("/api/buckets/{name:path}")
    def edit_one_bucket(name: str, body: BucketEditBody) -> dict:
        expected = (FileVersion(buckets_path(data), body.version),)
        links, _ = edit_bucket(data, name, body.to_edit(), expected=expected)
        return {"name": name.strip(), "links": [link.summary() for link in links]}

    # The JSON of ``wq bucket rename --json``.
    @app.post("/api/buckets/{name:path}/rename")
    def rename_one_bucket(name: str, body: BucketRenameBody) -> dict:
        tasks, notes, _ = rename_bucket(data, name, body.name, body.merge)
        return {"bucket": show_bucket(data, body.name).summary(), "tasks": tasks, "notes": notes}


def _add_open_route(app: FastAPI, data: Path, opener: Opener) -> None:
    """Add the routes that open a task's, a note's, a label's, or a bucket's local link, named by its index in the file."""
    # Not a write: no lock. The version, checked after the read (a change in between
    # makes it stale), keeps the index on the link the page showed.

    def open_nth(links: tuple[Link, ...], index: int, body: OpenLinkBody) -> dict:
        if not 0 <= index < len(links):
            raise WorqueueError(f"リンク {index} がありません")
        open_link(links[index], body.action, opener)
        return {"opened": links[index].url}

    @app.post("/api/tasks/{task_id}/links/{index}/open")
    def open_task_link(task_id: int, index: int, body: OpenLinkBody) -> dict:
        found, _ = show_task(data, task_id)
        check_versions(data, (FileVersion(task_path(data, task_id), body.version),))
        return open_nth(found.links, index, body)

    @app.post("/api/notes/{note_id}/links/{index}/open")
    def open_note_link(note_id: int, index: int, body: OpenLinkBody) -> dict:
        found = show_note(data, note_id)
        check_versions(data, (FileVersion(note_path(data, note_id), body.version),))
        return open_nth(found.links, index, body)

    @app.post("/api/labels/{name:path}/links/{index}/open")
    def open_label_link(name: str, index: int, body: OpenLinkBody) -> dict:
        label = show_label(data, name)
        check_versions(data, (FileVersion(labels_path(data), body.version),))
        return open_nth(label.links, index, body)

    @app.post("/api/buckets/{name:path}/links/{index}/open")
    def open_bucket_link(name: str, index: int, body: OpenLinkBody) -> dict:
        bucket = show_bucket(data, name)
        check_versions(data, (FileVersion(buckets_path(data), body.version),))
        return open_nth(bucket.links, index, body)


def _read_closed(
    data: Path,
    labels: tuple[str, ...],
    assignee: str | None,
    bucket: str | None,
    kind: str | None,
    q: str | None,
    status: str | None,
) -> tuple[dict[int, str], list[Task], list[Task]]:
    """Return the versions of every task file, then the closed tasks that match the conditions, as the page asked.

    Reads only: takes no lock and creates nothing. The versions are read before the tasks, so a change in
    between makes them stale, never newer.

    Parameters
    ----------
    data : Path
        The data/ directory. It may not exist.
    labels : tuple of str
        Labels a task must all have.
    assignee, bucket, kind, q : str or None
        The assignee, the bucket (``None``, the text, for none), the kind, and the text of the title; None for any.
    status : str or None
        One of ``CLOSED_STATUSES``, or None for both.

    Returns
    -------
    tuple of (dict of int to str, list of Task, list of Task)
        The version of each task file by ID; the closed tasks that match the conditions but the status, the
        largest ID first; and those of them that match the status too.

    Raises
    ------
    WorqueueError
        If ``status`` is not one of ``CLOSED_STATUSES``, a condition is not valid (see ``checked_filter``), or a
        task file is malformed.
    """
    if status is not None and status not in CLOSED_STATUSES:
        raise WorqueueError(f"状態は {', '.join(CLOSED_STATUSES)} のどれかにしてください: {status}")
    condition = checked_filter(labels=labels, assignee=assignee, bucket=bucket, kind=kind, search=q)
    versions = _task_versions(data, task_ids(data))
    matching = [task for task in list_closed(data) if condition.matches(task)]
    return versions, matching, [task for task in matching if status in (None, task.status)]


def _task_references(tasks: list[tuple[int, Task | None]]) -> list[dict]:
    """Return the tasks a task depends on or a note relates to as ``{"id", "title", "status"}``, null for no file."""
    return [
        {"id": i, "title": None if task is None else task.title, "status": None if task is None else task.status}
        for i, task in tasks
    ]


def _task_versions(data: Path, ids: list[int]) -> dict[int, str]:
    """Return the version of each task file of ``ids``."""
    return {task_id: file_version(task_path(data, task_id)) for task_id in ids}


def _error_response(status_code: int) -> Callable[[Request, Exception], JSONResponse]:
    """Return an exception handler that answers ``{"error": <message>}`` with ``status_code``."""

    def handle(_: Request, error: Exception) -> JSONResponse:
        return JSONResponse({"error": str(error)}, status_code=status_code)

    return handle
