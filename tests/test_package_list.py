"""Tests that the list in "パッケージ構成" of ``docs/spec.md`` matches the package's files."""

from pathlib import Path

import worqueue

PACKAGE_DIR = Path(worqueue.__file__).parent
SPEC_PATH = PACKAGE_DIR.parent.parent / "docs" / "spec.md"
HEADING = "## パッケージ構成"
FENCE = "```"
COMPARED_SUFFIXES = (".py", ".js")


def package_list_block(spec_text: str) -> list[str]:
    """Return the lines of the first code block after the "パッケージ構成" heading.

    Parameters
    ----------
    spec_text : str
        The text of ``docs/spec.md``.

    Returns
    -------
    list[str]
        The lines between the opening and closing fences, without the fences.
    """
    lines = spec_text.splitlines()
    start = next(i for i, line in enumerate(lines) if line.startswith(HEADING))
    opening = next(i for i in range(start + 1, len(lines)) if lines[i].startswith(FENCE))
    closing = next(i for i in range(opening + 1, len(lines)) if lines[i].startswith(FENCE))
    return lines[opening + 1 : closing]


def listed_files(spec_text: str) -> set[str]:
    """Return the ``.py`` and ``.js`` files the "パッケージ構成" list names.

    Each line's leading spaces are its depth and its first word is its name. A name ending in ``/`` is a
    directory that holds the deeper lines below it; a name ending in ``.py`` or ``.js`` is a file in the
    directories above it. Other names are not compared.

    Parameters
    ----------
    spec_text : str
        The text of ``docs/spec.md``.

    Returns
    -------
    set[str]
        The files as paths joined with ``/``, starting with the top directory (e.g. ``src/worqueue/cli/app.py``).
    """
    files: set[str] = set()
    parents: list[tuple[int, str]] = []
    for line in package_list_block(spec_text):
        if not line.strip():
            continue
        depth = len(line) - len(line.lstrip(" "))
        name = line.split()[0]
        while parents and parents[-1][0] >= depth:
            parents.pop()
        if name.endswith("/"):
            parents.append((depth, name))
        elif name.endswith(COMPARED_SUFFIXES):
            files.add("".join(parent for _, parent in parents) + name)
    return files


def actual_files(package_dir: Path) -> set[str]:
    """Return the package's ``.py`` and ``.js`` files, without the subpackages' ``__init__.py``.

    Parameters
    ----------
    package_dir : Path
        The directory of the ``worqueue`` package (``src/worqueue``).

    Returns
    -------
    set[str]
        The files as paths joined with ``/``, starting with ``src/worqueue/``.
    """
    root = package_dir.parent.parent
    return {
        path.relative_to(root).as_posix()
        for path in package_dir.rglob("*")
        if path.is_file()
        and path.suffix in COMPARED_SUFFIXES
        and not (path.name == "__init__.py" and path.parent != package_dir)
    }


def test_listed_files_reads_nested_directories_and_slashed_names() -> None:
    """Nested directories and names with ``/`` join their parents; other names are not compared."""
    spec_text = """\
# Spec

```
not/
  before.py      a block before the heading
```

## パッケージ構成（日付）

```
src/pkg/
  __init__.py      docstring
  sub/             a subpackage
    mod.py         a module
    static/        index.html、app.css、js/
      js/app.js    the app
      index.html   not compared
  top.py           back at the top
```

```
src/pkg/
  after.py         a later block
```
"""

    assert listed_files(spec_text) == {
        "src/pkg/__init__.py",
        "src/pkg/sub/mod.py",
        "src/pkg/sub/static/js/app.js",
        "src/pkg/top.py",
    }


def test_package_list_matches_files() -> None:
    """The "パッケージ構成" list in ``docs/spec.md`` names every ``.py`` and ``.js`` file and no others."""
    listed = listed_files(SPEC_PATH.read_text(encoding="utf-8"))
    actual = actual_files(PACKAGE_DIR)

    not_listed = sorted(actual - listed)
    missing = sorted(listed - actual)
    assert not not_listed and not missing, (
        f"Files not in the list of docs/spec.md: {not_listed}; listed files that do not exist: {missing}"
    )
