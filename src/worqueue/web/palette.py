"""The colors a task's body may give its text and the background of its text, read from ``static/palette.json``.

The same file is meant for the edit form too (its color menus, and the colors of a paste), so that the server and the
page share one list. Each color is written in the body as its value in the light scheme, and shown in the dark scheme
by its own value there.
"""

import json
from pathlib import Path

PALETTE = Path(__file__).parent / "static" / "palette.json"


def _dark_of(kind: str) -> dict[str, str]:
    """Return each color of ``kind`` (``text`` or ``background``): its light value (lowercase) to its dark one."""
    palette = json.loads(PALETTE.read_text(encoding="utf-8"))
    return {color["light"]: color["dark"] for color in palette[kind]}


TEXT_COLORS = _dark_of("text")
BACKGROUND_COLORS = _dark_of("background")
