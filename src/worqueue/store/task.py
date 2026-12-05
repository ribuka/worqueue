"""The task type and reading and writing task files (``tasks/<ID>.md``).

``all_tasks`` reads every task file of ``tasks/``, the largest ID first.
"""

import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path, PureWindowsPath

import yaml

from worqueue.store.atomic import write_text_atomic
from worqueue.store.errors import WorqueueError

TASKS_DIR = "tasks"
STATUSES = ("todo", "doing", "waiting", "done", "canceled")
# The statuses of a task in the queue, and of one closed (done or given up).
OPEN_STATUSES = ("todo", "doing", "waiting")
CLOSED_STATUSES = ("done", "canceled")
KINDS = ("manage", "implement")
# The assignee of a task that is my own, not handed to a member.
MY_ASSIGNEE = "me"
HISTORY_HEADING = "## 履歴"
FIELD_NAMES = ("title", "status", "kind", "assignee", "bucket", "due", "depends_on", "labels", "links", "created")
# Keys a task file may leave out, read as their empty value: files written before labels, links, or buckets existed.
_OPTIONAL_FIELD_NAMES = ("bucket", "labels", "links")
# The bucket name that stands for no bucket, in what is shown and in filters, so no bucket may have it.
NO_BUCKET = "None"
# How a web link starts, compared without case; any other link is a Windows absolute path.
_WEB_PREFIXES = ("http://", "https://")
FRONT_MATTER_FENCE = "---"
# What a ``links`` value read from a YAML file must be, for its error messages.
LINKS_RULE = "links は url と任意の title を持つマッピングのリスト（url の重複なし）にしてください"
# A history entry's date; the time and the rest are free, so that lines written by hand count.
_HISTORY_DATE = re.compile(r"^- ([0-9]{4}-[0-9]{2}-[0-9]{2})(?:\s|$)")


@dataclass(frozen=True)
class Link:
    """A task's link: a web page, or a local file or folder, with an optional name to show.

    Attributes
    ----------
    url : str
        Where it points: an ``http(s)://`` URL or a Windows absolute path.
    title : str or None
        The name to show instead of ``url``, or None for none.
    """

    url: str
    title: str | None = None

    @property
    def is_web(self) -> bool:
        """Whether ``url`` is an ``http(s)://`` URL (otherwise it is a local path)."""
        return self.url.lower().startswith(_WEB_PREFIXES)

    def summary(self) -> dict[str, object]:
        """Return the link's JSON object.

        Returns
        -------
        dict
            ``{"url": <location>, "title": <name or None>}``.
        """
        return {"url": self.url, "title": self.title}


@dataclass(frozen=True)
class Task:
    """A task: the front matter fields and the Markdown after them.

    Attributes
    ----------
    id : int
        Task ID, the stem of the file name.
    title : str
        One-line name.
    status : str
        One of ``STATUSES``.
    kind : str
        One of ``KINDS``.
    assignee : str
        ``me`` or a member's name.
    bucket : str or None
        The bucket's name as ``check_bucket`` returns it, or None for none.
    due : date or None
        Due date.
    depends_on : tuple of int
        IDs of the tasks this task waits for.
    labels : tuple of str
        Label names in the order they were added, each as ``check_label`` returns it.
    links : tuple of Link
        Links in the order they were added, each as ``check_link`` returns it, their locations distinct.
    created : str
        Creation time as an ISO 8601 string with a time zone.
    markdown : str
        Everything after the closing ``---`` of the front matter (body and history).
    """

    id: int
    title: str
    status: str
    kind: str
    assignee: str
    bucket: str | None
    due: date | None
    depends_on: tuple[int, ...]
    labels: tuple[str, ...]
    links: tuple[Link, ...]
    created: str
    markdown: str

    def summary(self, position: int | None) -> dict[str, object]:
        """Return the task's JSON object for the CLI, without the body and history.

        Parameters
        ----------
        position : int or None
            1-based position among the tasks ``wq list`` shows, or None for a task
            it does not show (closed, or not in the queue).

        Returns
        -------
        dict
            The fields in the order of the documented JSON shape.
        """
        return {
            "id": self.id,
            "position": position,
            "title": self.title,
            "status": self.status,
            "kind": self.kind,
            "assignee": self.assignee,
            "bucket": self.bucket,
            "due": self.due.isoformat() if self.due else None,
            "depends_on": list(self.depends_on),
            "labels": list(self.labels),
            "links": [link.summary() for link in self.links],
            "created": self.created,
        }


def check_label(name: str) -> str:
    """Return a label name to write, stripped and checked.

    Parameters
    ----------
    name : str
        The name as given.

    Returns
    -------
    str
        ``name`` without surrounding whitespace.

    Raises
    ------
    WorqueueError
        If the stripped name is empty, holds a line break or ``,``, or is exactly ``.`` or ``..``.
    """
    stripped = name.strip()
    if not stripped:
        raise WorqueueError("ラベルが空です")
    if "\n" in stripped or "\r" in stripped:
        raise WorqueueError("ラベルに改行は入れられません")
    if "," in stripped:
        raise WorqueueError(f"ラベルに「,」は入れられません: {stripped}")
    if stripped in (".", ".."):
        raise WorqueueError(f"ラベルを「.」や「..」だけにはできません: {stripped}")
    return stripped


def check_bucket(name: str) -> str:
    """Return a bucket name to write, stripped and checked.

    Parameters
    ----------
    name : str
        The name as given.

    Returns
    -------
    str
        ``name`` without surrounding whitespace.

    Raises
    ------
    WorqueueError
        If the stripped name is empty, holds a line break or ``,``, or is exactly
        ``.``, ``..``, or ``None`` (case sensitive).
    """
    stripped = name.strip()
    if not stripped:
        raise WorqueueError("バケットが空です")
    if _has_line_break(stripped):
        raise WorqueueError("バケットに改行は入れられません")
    if "," in stripped:
        raise WorqueueError(f"バケットに「,」は入れられません: {stripped}")
    if stripped in (".", ".."):
        raise WorqueueError(f"バケットを「.」や「..」だけにはできません: {stripped}")
    if stripped == NO_BUCKET:
        raise WorqueueError(f"バケットを「{NO_BUCKET}」にはできません: {stripped}")
    return stripped


def checked_labels(names: tuple[str, ...]) -> tuple[str, ...]:
    """Return label names to write, each as ``check_label`` returns it, duplicates keeping the first.

    Parameters
    ----------
    names : tuple of str
        The names as given.

    Returns
    -------
    tuple of str
        The checked names in their order, each once.

    Raises
    ------
    WorqueueError
        If a name is invalid, as ``check_label`` raises.
    """
    return tuple(dict.fromkeys(check_label(name) for name in names))


def check_link(url: str, title: str | None = None) -> Link:
    r"""Return a link to write, its location and name stripped and checked.

    Parameters
    ----------
    url : str
        The location as given: an ``http(s)://`` URL (in any case) or a Windows
        absolute path (``C:\...``, ``C:/...``, ``\\server\share\...``).
    title : str or None
        The name to show as given, or None for none.

    Returns
    -------
    Link
        ``url`` and ``title`` without surrounding whitespace.

    Raises
    ------
    WorqueueError
        If the stripped location is empty, holds a line break, or is neither an
        ``http(s)://`` URL nor a Windows absolute path, or the stripped name is
        empty or holds a line break.
    """
    link = Link(url.strip(), None if title is None else title.strip())
    if not link.url:
        raise WorqueueError("リンクの場所が空です")
    if _has_line_break(link.url):
        raise WorqueueError("リンクの場所に改行は入れられません")
    if not link.is_web and not PureWindowsPath(link.url).is_absolute():
        raise WorqueueError(f"リンクは http(s):// の URL か絶対パスにしてください: {link.url}")
    if link.title is not None and not link.title:
        raise WorqueueError("リンクの表示名が空です")
    if link.title is not None and _has_line_break(link.title):
        raise WorqueueError("リンクの表示名に改行は入れられません")
    return link


def checked_links(links: tuple[Link, ...]) -> tuple[Link, ...]:
    """Return links to write, each as ``check_link`` returns it, a repeated location keeping the first.

    Parameters
    ----------
    links : tuple of Link
        The links as given.

    Returns
    -------
    tuple of Link
        The checked links in their order, each location once.

    Raises
    ------
    WorqueueError
        If a link is invalid, as ``check_link`` raises.
    """
    checked: dict[str, Link] = {}
    for link in links:
        valid = check_link(link.url, link.title)
        checked.setdefault(valid.url, valid)
    return tuple(checked.values())


def _has_line_break(text: str) -> bool:
    """Return whether ``text`` holds LF or CR."""
    return "\n" in text or "\r" in text


def task_path(data: Path, task_id: int) -> Path:
    """Return the path of a task's file.

    Parameters
    ----------
    data : Path
        The data/ directory.
    task_id : int
        Task ID.

    Returns
    -------
    Path
        ``data/tasks/<ID>.md``.
    """
    return data / TASKS_DIR / f"{task_id}.md"


def task_ids(data: Path) -> list[int]:
    """Return the IDs of the task files in ``data/tasks``.

    Parameters
    ----------
    data : Path
        The data/ directory.

    Returns
    -------
    list of int
        IDs of files named ``<digits>.md``, in no particular order.
    """
    tasks_dir = data / TASKS_DIR
    if not tasks_dir.is_dir():
        return []
    return [int(p.stem) for p in tasks_dir.glob("*.md") if p.stem.isdigit()]


def all_tasks(data: Path) -> list[Task]:
    """Read every task file in ``tasks/``, the largest ID first.

    Parameters
    ----------
    data : Path
        The data/ directory. It may not exist.

    Returns
    -------
    list of Task
        The tasks of every status, the largest ID first.

    Raises
    ------
    WorqueueError
        If a task file is malformed.
    """
    return [read_task(data, task_id) for task_id in sorted(task_ids(data), reverse=True)]


def initial_markdown(body: str, created_at: datetime, creation: str = "作成") -> str:
    """Return the Markdown of a new task: the body and a history with one entry.

    Parameters
    ----------
    body : str
        Description. Empty for none.
    created_at : datetime
        Creation time, written in local time.
    creation : str
        Content of the history entry.

    Returns
    -------
    str
        Markdown to put after the front matter.
    """
    body_part = f"{body}\n\n" if body else ""
    return f"\n{body_part}{HISTORY_HEADING}\n\n{history_line(created_at, creation)}\n"


def history_line(at: datetime, content: str) -> str:
    """Return one history entry.

    Parameters
    ----------
    at : datetime
        Time of the entry, written in local time.
    content : str
        What happened.

    Returns
    -------
    str
        ``- <YYYY-MM-DD HH:MM> <content>``.
    """
    return f"- {at.astimezone().strftime('%Y-%m-%d %H:%M')} {content}"


def append_history(markdown: str, line: str) -> str:
    """Return ``markdown`` with one history entry added at its end.

    Parameters
    ----------
    markdown : str
        The Markdown after the front matter (body and history).
    line : str
        The entry, from ``history_line``.

    Returns
    -------
    str
        With a line that is just the history heading, the entry follows the last
        line (after a blank line when that line is the heading). Without one, a
        history heading and the entry are added after the Markdown.
    """
    stripped = markdown.rstrip("\n")
    lines = stripped.split("\n")
    if HISTORY_HEADING in lines:
        last = next(text for text in reversed(lines) if text.strip())
        separator = "\n\n" if last == HISTORY_HEADING else "\n"
        return f"{stripped}{separator}{line}\n"
    if not stripped:
        return f"\n{HISTORY_HEADING}\n\n{line}\n"
    return f"{stripped}\n\n{HISTORY_HEADING}\n\n{line}\n"


def history_dates(markdown: str) -> list[date]:
    """Return the dates of the history entries.

    Parameters
    ----------
    markdown : str
        The Markdown after the front matter (body and history).

    Returns
    -------
    list of date
        The date of each line after the first history heading line that starts with
        ``- <YYYY-MM-DD>``, in the order of the lines. Other lines, and dates that
        do not exist, are skipped. Empty without a history heading line.
    """
    _, history = _split_history(markdown)
    if history is None:
        return []
    dates: list[date] = []
    for line in history.split("\n"):
        match = _HISTORY_DATE.match(line)
        if match is None:
            continue
        try:
            dates.append(date.fromisoformat(match.group(1)))
        except ValueError:
            continue
    return dates


def body_of(markdown: str) -> str:
    """Return the body: the Markdown before the first history heading line.

    Parameters
    ----------
    markdown : str
        The Markdown after the front matter (body and history).

    Returns
    -------
    str
        The part before the first line that is just the history heading (all of
        ``markdown`` without one), stripped of surrounding whitespace.
    """
    body, _ = _split_history(markdown)
    return body.strip()


def history_of(markdown: str) -> str:
    """Return the history: the Markdown after the first history heading line.

    Parameters
    ----------
    markdown : str
        The Markdown after the front matter (body and history).

    Returns
    -------
    str
        The part after the first line that is just the history heading, stripped of
        surrounding whitespace. Empty without such a line.
    """
    _, history = _split_history(markdown)
    if history is None:
        return ""
    return history.removeprefix(HISTORY_HEADING).strip()


def replace_body(markdown: str, body: str) -> str:
    """Return ``markdown`` with its body replaced and its history kept as it is.

    Parameters
    ----------
    markdown : str
        The Markdown after the front matter (body and history).
    body : str
        The new body, already stripped. Empty for none.

    Returns
    -------
    str
        With a history heading line: a newline, the body and a blank line (if the
        body is not empty), and everything from the heading line on. Without one:
        the body between two newlines, or a single newline for an empty body.
    """
    _, history = _split_history(markdown)
    if history is None:
        return f"\n{body}\n" if body else "\n"
    body_part = f"{body}\n\n" if body else ""
    return f"\n{body_part}{history}"


def _split_history(markdown: str) -> tuple[str, str | None]:
    """Split ``markdown`` at its first history heading line: (before it, from it on, or None)."""
    lines = markdown.split("\n")
    if HISTORY_HEADING not in lines:
        return markdown, None
    at = lines.index(HISTORY_HEADING)
    return "\n".join(lines[:at]), "\n".join(lines[at:])


def write_task(data: Path, task: Task) -> Path:
    """Write a task's file.

    Parameters
    ----------
    data : Path
        The data/ directory.
    task : Task
        Task to write.

    Returns
    -------
    Path
        The file written.
    """
    fields = {
        "title": task.title,
        "status": task.status,
        "kind": task.kind,
        "assignee": task.assignee,
        "bucket": task.bucket,
        "due": task.due,
        "depends_on": list(task.depends_on),
        "labels": list(task.labels),
        "links": [link_fields(link) for link in task.links],
        "created": task.created,
    }
    front_matter = yaml.safe_dump(fields, sort_keys=False, allow_unicode=True, default_flow_style=None)
    path = task_path(data, task.id)
    path.parent.mkdir(parents=True, exist_ok=True)
    write_text_atomic(path, f"{FRONT_MATTER_FENCE}\n{front_matter}{FRONT_MATTER_FENCE}\n{task.markdown}")
    return path


def link_fields(link: Link) -> dict[str, str]:
    """Return a link as a YAML file holds it: ``url``, and ``title`` only when it has one.

    Parameters
    ----------
    link : Link
        The link.

    Returns
    -------
    dict
        ``{"url": <location>}``, with ``"title"`` when the link has a name.
    """
    return {"url": link.url} if link.title is None else {"url": link.url, "title": link.title}


def read_task(data: Path, task_id: int) -> Task:
    """Read a task's file.

    Parameters
    ----------
    data : Path
        The data/ directory.
    task_id : int
        Task ID.

    Returns
    -------
    Task
        The task.

    Raises
    ------
    WorqueueError
        If the file is missing or malformed. The message names the file.
    """
    path = task_path(data, task_id)
    return parse_file(
        path, f"{TASKS_DIR}/{path.name}", f"タスク {task_id} のファイルがありません", lambda text: _parse_task(task_id, text)
    )


def parse_file[T](path: Path, name: str, missing: str, parse: Callable[[str], T]) -> T:
    """Read a file of data/ as UTF-8 and parse it, naming the file in every error.

    Parameters
    ----------
    path : Path
        The file.
    name : str
        The file's name relative to data/, such as ``tasks/1.md``.
    missing : str
        The error of a missing file, before ``: <name>``.
    parse : Callable
        Parses the text, raising ``InvalidFileError`` for a problem in it.

    Returns
    -------
    T
        What ``parse`` returned.

    Raises
    ------
    WorqueueError
        If the file is missing (``<missing>: <name>``), not UTF-8, or ``parse`` raises
        ``InvalidFileError`` (``<name>: <problem>``).
    """
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        raise WorqueueError(f"{missing}: {name}") from None
    except UnicodeDecodeError:
        raise WorqueueError(f"{name}: UTF-8 として読めません") from None
    try:
        return parse(text)
    except InvalidFileError as e:
        raise WorqueueError(f"{name}: {e}") from None


class InvalidFileError(Exception):
    """A problem in a file's text, reported with the file name by ``parse_file``."""


def _parse_task(task_id: int, text: str) -> Task:
    """Parse a task file's text."""
    fields, markdown = read_front_matter(text, FIELD_NAMES, _OPTIONAL_FIELD_NAMES)
    return Task(
        id=task_id,
        title=one_line_field(fields, "title"),
        status=_choice(fields, "status", STATUSES),
        kind=_choice(fields, "kind", KINDS),
        assignee=one_line_field(fields, "assignee"),
        bucket=bucket_field(fields.get("bucket")),
        due=_due(fields["due"]),
        depends_on=_depends_on(fields["depends_on"]),
        labels=labels_field(fields.get("labels", [])),
        links=links_field(fields.get("links", [])),
        created=created_field(fields["created"]),
        markdown=markdown,
    )


def read_front_matter(text: str, field_names: tuple[str, ...], optional: tuple[str, ...]) -> tuple[dict, str]:
    """Return the keys and values of a file's front matter and the Markdown after it.

    Parameters
    ----------
    text : str
        The file's text, starting with a ``---`` line.
    field_names : tuple of str
        The keys the front matter may have.
    optional : tuple of str
        Those of ``field_names`` it may leave out.

    Returns
    -------
    tuple of (dict, str)
        The values read by YAML, and everything after the closing ``---`` line.

    Raises
    ------
    InvalidFileError
        If the front matter is missing, not closed, not YAML, not a mapping, lacks a
        key that is not optional, or has a key not in ``field_names``.
    """
    front_matter, markdown = _split_front_matter(text)
    try:
        fields = yaml.safe_load(front_matter)
    except (yaml.YAMLError, ValueError) as e:
        # Building a date or time that does not exist (due: 2026-11-31) raises ValueError.
        raise InvalidFileError(f"front matter の YAML を読めません: {e}") from None
    if not isinstance(fields, dict):
        raise InvalidFileError("front matter がキーと値の組ではありません")
    missing = [k for k in field_names if k not in fields and k not in optional]
    if missing:
        raise InvalidFileError(f"front matter にキーがありません: {', '.join(missing)}")
    unknown = [str(k) for k in fields if k not in field_names]
    if unknown:
        raise InvalidFileError(f"front matter に未知のキーがあります: {', '.join(unknown)}")
    return fields, markdown


def _split_front_matter(text: str) -> tuple[str, str]:
    """Split a file into the front matter and the Markdown after it."""
    lines = text.split("\n")
    if lines[0] != FRONT_MATTER_FENCE:
        raise InvalidFileError("front matter（先頭の ---）がありません")
    for i, line in enumerate(lines[1:], start=1):
        if line == FRONT_MATTER_FENCE:
            return "\n".join(lines[1:i]), "\n".join(lines[i + 1 :])
    raise InvalidFileError("front matter が閉じていません（2 つ目の --- がありません）")


def one_line_field(fields: dict, key: str) -> str:
    """Return a field whose value must be a non-empty one-line string.

    Parameters
    ----------
    fields : dict
        The front matter's keys and values.
    key : str
        The field's key.

    Returns
    -------
    str
        The value as written.

    Raises
    ------
    InvalidFileError
        If the value is not a string, is empty after stripping, or holds a line break (LF or CR).
    """
    value = fields[key]
    if not isinstance(value, str) or not value.strip() or "\n" in value or "\r" in value:
        raise InvalidFileError(f"{key} は空でない 1 行の文字列にしてください: {value!r}")
    return value


def _choice(fields: dict, key: str, choices: tuple[str, ...]) -> str:
    """Return a field whose value must be one of ``choices``."""
    value = fields[key]
    if value not in choices:
        raise InvalidFileError(f"{key} は {', '.join(choices)} のどれかにしてください: {value!r}")
    return value


def _due(value: object) -> date | None:
    """Return the ``due`` field: a date or None."""
    if value is None:
        return None
    if isinstance(value, datetime) or not isinstance(value, date):
        raise InvalidFileError(f"due は日付（YYYY-MM-DD）か null にしてください: {value!r}")
    return value


def bucket_field(value: object) -> str | None:
    """Return the ``bucket`` field: None, or a name that ``check_bucket`` keeps as it is.

    Parameters
    ----------
    value : object
        The value read.

    Returns
    -------
    str or None
        The name, or None for none.

    Raises
    ------
    InvalidFileError
        If the value is neither None nor such a name.
    """
    if value is None:
        return None
    if not isinstance(value, str) or not is_bucket_as_written(value):
        raise InvalidFileError(f"bucket は「,」と改行を含まず「.」「..」「None」でない空でない文字列か null にしてください: {value!r}")
    return value


def is_bucket_as_written(value: object) -> bool:
    """Return whether ``value`` read from a YAML file is a bucket name as written.

    Parameters
    ----------
    value : object
        The value read.

    Returns
    -------
    bool
        Whether it is a string that ``check_bucket`` returns unchanged.
    """
    if not isinstance(value, str):
        return False
    try:
        return check_bucket(value) == value
    except WorqueueError:
        return False


def _depends_on(value: object) -> tuple[int, ...]:
    """Return the ``depends_on`` field: a list of integers."""
    if not isinstance(value, list) or not all(isinstance(v, int) and not isinstance(v, bool) for v in value):
        raise InvalidFileError(f"depends_on は整数のリストにしてください: {value!r}")
    return tuple(value)


def labels_field(value: object) -> tuple[str, ...]:
    """Return the ``labels`` field: a list of distinct names that ``check_label`` keeps as they are.

    Parameters
    ----------
    value : object
        The value read.

    Returns
    -------
    tuple of str
        The names in their order.

    Raises
    ------
    InvalidFileError
        If the value is not such a list.
    """
    if not isinstance(value, list) or not all(is_label_as_written(v) for v in value) or len(set(value)) != len(value):
        raise InvalidFileError(f"labels は「,」と改行を含まず「.」「..」でない空でない文字列のリスト（重複なし）にしてください: {value!r}")
    return tuple(value)


def is_label_as_written(value: object) -> bool:
    """Return whether ``value`` read from a YAML file is a label name as written.

    Parameters
    ----------
    value : object
        The value read.

    Returns
    -------
    bool
        Whether it is a string that ``check_label`` returns unchanged.
    """
    if not isinstance(value, str):
        return False
    try:
        return check_label(value) == value
    except WorqueueError:
        return False


def links_field(value: object) -> tuple[Link, ...]:
    """Return the ``links`` field, as ``links_as_written`` reads it.

    Parameters
    ----------
    value : object
        The value read.

    Returns
    -------
    tuple of Link
        The links in their order.

    Raises
    ------
    InvalidFileError
        If ``links_as_written`` returns None for it.
    """
    links = links_as_written(value)
    if links is None:
        raise InvalidFileError(f"{LINKS_RULE}: {value!r}")
    return links


def links_as_written(value: object) -> tuple[Link, ...] | None:
    """Return the links of a ``links`` value read from a YAML file, or None unless it is valid.

    Parameters
    ----------
    value : object
        The value read.

    Returns
    -------
    tuple of Link or None
        The links in their order, when ``value`` is a list of mappings of ``url`` and
        an optional ``title`` (null for none) that ``check_link`` returns unchanged,
        their locations distinct; otherwise None.
    """
    links = [_link(v) for v in value] if isinstance(value, list) else [None]
    valid = tuple(link for link in links if link is not None)
    if len(valid) != len(links) or len({link.url for link in valid}) != len(valid):
        return None
    return valid


def _link(value: object) -> Link | None:
    """Return one link of the ``links`` field, or None unless it is ``url`` and an optional ``title`` as written.

    As written means ``check_link`` returns it unchanged; a ``title`` of null is no name.
    """
    if not isinstance(value, dict) or "url" not in value or not set(value) <= {"url", "title"}:
        return None
    link = Link(value["url"], value.get("title"))
    if not isinstance(link.url, str) or not isinstance(link.title, str | None):
        return None
    try:
        return link if check_link(link.url, link.title) == link else None
    except WorqueueError:
        return None


def created_field(value: object) -> str:
    """Return the ``created`` field as an ISO 8601 string, whether YAML made it a datetime or not.

    Parameters
    ----------
    value : object
        The value read.

    Returns
    -------
    str
        The time as an ISO 8601 string.

    Raises
    ------
    InvalidFileError
        If the value is not a time with a time zone.
    """
    parsed = value
    if isinstance(value, str):
        try:
            parsed = datetime.fromisoformat(value)
        except ValueError:
            parsed = None
    if not isinstance(parsed, datetime) or parsed.tzinfo is None:
        raise InvalidFileError(f"created はタイムゾーン付きの ISO 8601 の日時にしてください: {value!r}")
    return value if isinstance(value, str) else parsed.isoformat()
