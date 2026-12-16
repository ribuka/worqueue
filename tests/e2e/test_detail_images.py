"""E2E tests of images in the body: pasting and dropping them into the body field, saving them, and opening them.

Pastes and drops are synthetic events (``ClipboardEvent("paste")``, ``DragEvent("drop")``) with a ``DataTransfer``
of ``File`` objects made in the page; they do not go through the OS's clipboard or Explorer's drag and drop. They
are dispatched on the editable element of the body field's editor (CodeMirror), whose handlers read them.
"""

import base64
import re
from collections.abc import Callable
from datetime import datetime
from pathlib import Path

import pytest
from playwright.sync_api import Page, expect

from worqueue.store.ops import NewTask, add_task

pytestmark = pytest.mark.e2e

# Dispatches on the element a paste or a drop (`kind`) of the files described ([{name, type, base64 or size}]) and
# of the text, if any; returns whether the event was canceled (the browser's default left out).
DISPATCH = """(element, [kind, files, text]) => {
  const data = new DataTransfer();
  for (const file of files) {
    const content = file.base64 === undefined
      ? new Uint8Array(file.size)
      : Uint8Array.from(atob(file.base64), (c) => c.charCodeAt(0));
    data.items.add(new File([content], file.name, { type: file.type }));
  }
  if (text !== null) data.setData("text/plain", text);
  const init = { bubbles: true, cancelable: true };
  const event = kind === "paste"
    ? new ClipboardEvent("paste", { ...init, clipboardData: data })
    : new DragEvent("drop", { ...init, dataTransfer: data });
  element.dispatchEvent(event);
  return event.defaultPrevented;
}"""

# The first image of the body shown to read, once it is loaded.
LOADED_IMAGE = "() => { const i = document.querySelector('#detail-body img'); return i?.complete && i.naturalWidth > 0; }"


@pytest.fixture
def task(data: Path, now: datetime) -> None:
    """Create task 1, with a bucket and without a body."""
    add_task(data, NewTask(title="図のタスク", kind="implement", bucket="案件A"), now)


@pytest.fixture
def png(image_contents: dict[str, bytes]) -> dict:
    """Return the description of a PNG file that a browser can show, for ``dispatch``."""
    return {"name": "image.png", "type": "image/png", "base64": base64.b64encode(image_contents["png"]).decode()}


def dispatch(page: Page, kind: str, files: list[dict], text: str | None = None) -> bool:
    """Paste (``kind`` ``paste``) or drop (``drop``) ``files`` and ``text`` on the body field; return whether it was canceled."""
    return page.locator("#edit-body .cm-content").evaluate(DISPATCH, [kind, files, text])


def open_editing(page: Page, server: str) -> None:
    """Open the page and task 1 in the detail panel, in the edit mode."""
    page.goto(server)
    page.locator('#queue li[data-id="1"] .issue-title').click()
    expect(page.locator("#detail-title")).to_contain_text(" #1")
    page.click("#detail-edit")


def expect_saved_image(page: Page) -> None:
    """Expect the body shown to read to have an image of the API, loaded."""
    expect(page.locator("#detail-view")).to_be_visible()
    expect(page.locator("#detail-body img")).to_have_attribute("src", re.compile(r"^/api/images/"))
    page.wait_for_function(LOADED_IMAGE)


def test_a_pasted_image_is_saved_and_shown(
    page: Page, server: str, task: None, png: dict, expect_body: Callable[[str], None]
) -> None:
    """A pasted image is put as a pending reference with no alt text, and is shown once saved."""
    open_editing(page, server)

    assert dispatch(page, "paste", [png]) is True

    expect_body("![](pending-image:1)")
    expect(page.locator("#edit-save")).to_be_enabled()
    page.click("#edit-save")
    expect_saved_image(page)


def test_a_dropped_image_has_its_file_name_as_alt_text(
    page: Page, server: str, task: None, png: dict, expect_body: Callable[[str], None]
) -> None:
    """A dropped image is put with its file's name without the extension, and is shown once saved."""
    open_editing(page, server)

    assert dispatch(page, "drop", [{**png, "name": "構成図.png"}]) is True

    expect_body("![構成図](pending-image:1)")
    expect(page.locator("#edit-save")).to_be_enabled()
    page.click("#edit-save")
    expect_saved_image(page)
    expect(page.locator("#detail-body img")).to_have_attribute("alt", "構成図")


def test_the_markdown_syntax_of_a_dropped_name_is_escaped(
    page: Page, server: str, task: None, png: dict, expect_body: Callable[[str], None]
) -> None:
    """Brackets and other syntax in a dropped file's name are escaped: the image is shown with that name as alt."""
    open_editing(page, server)

    dispatch(page, "drop", [{**png, "name": "[図]*強調*_a_`b`~~c~~&amp;<d>.png"}])

    expect_body(r"![\[図\]\*強調\*\_a\_\`b\`\~\~c\~\~\&amp;\<d>](pending-image:1)")
    page.click("#edit-save")
    expect_saved_image(page)
    expect(page.locator("#detail-body img")).to_have_attribute("alt", "[図]*強調*_a_`b`~~c~~&amp;<d>")


def test_an_image_pasted_in_an_empty_draft_is_created_with_it(
    page: Page, server: str, png: dict, expect_body: Callable[[str], None], pick_bucket: Callable
) -> None:
    """作成 of an empty draft sends the images its body refers to."""
    page.goto(server)
    page.click("#add-button")
    page.fill("#edit-title", "新しい図")
    pick_bucket("案件A")

    dispatch(page, "paste", [png])

    expect_body("![](pending-image:1)")
    page.click("#edit-save")
    expect(page.locator("#detail-title")).to_contain_text("新しい図")
    expect_saved_image(page)


@pytest.mark.parametrize(
    ("kind", "file", "error"),
    [
        ("drop", {"name": "a.txt", "type": "text/plain", "base64": "YQ=="}, "画像は PNG・JPEG・GIF・WebP にしてください: a.txt"),
        ("drop", {"name": "big.png", "type": "image/png", "size": 11 * 1024 * 1024}, "画像が大きすぎます（10MB まで）: big.png"),
        ("paste", {"name": "image.png", "type": "image/png", "size": 11 * 1024 * 1024}, "画像が大きすぎます（10MB まで）: 貼り付けた画像"),
    ],
    ids=["other-file", "too-large-drop", "too-large-paste"],
)  # fmt: skip
def test_a_refused_file_is_not_put_and_its_error_is_shown(
    page: Page,
    server: str,
    task: None,
    kind: str,
    file: dict,
    error: str,
    expect_body: Callable[[str], None],
    fill_body: Callable[[str], None],
) -> None:
    """A file of another type, or an image larger than 10MB, leaves the body as it is and shows why."""
    open_editing(page, server)
    fill_body("本文")

    dispatch(page, kind, [file])

    expect(page.locator("#error")).to_have_text(error)
    expect_body("本文")
    expect(page.locator("#edit-save")).to_be_enabled()  # only by 本文 typed


def test_a_paste_without_images_is_left_to_the_editor(
    page: Page, server: str, task: None, expect_body: Callable[[str], None]
) -> None:
    """A paste of text alone is left to the editor, which pastes the text, and no image is put."""
    open_editing(page, server)

    dispatch(page, "paste", [], "文字")

    expect_body("文字")
    expect(page.locator("#error")).to_be_hidden()


def test_a_saved_image_opens_in_a_new_tab_with_ctrl(
    page: Page,
    server: str,
    task: None,
    png: dict,
    expect_body: Callable[[str], None],
    wait_for_write: Callable[[str, Callable[[], None]], None],
) -> None:
    """Ctrl+clicking an image of the body shown to read opens its ``/api/images/`` URL in a new page, not the viewer."""
    open_editing(page, server)
    dispatch(page, "paste", [png])
    expect_body("![](pending-image:1)")
    wait_for_write("/api/tasks/1", lambda: page.click("#edit-save"))
    expect_saved_image(page)
    image = page.locator("#detail-body img")
    src = image.evaluate("(element) => element.src")

    with page.context.expect_page() as opened:
        image.click(modifiers=["ControlOrMeta"])

    new_page = opened.value
    new_page.wait_for_load_state()
    assert re.search(r"/api/images/[0-9]{8}T[0-9]{6}\.png$", src)
    assert new_page.url == src
    expect(page.locator("#image-viewer")).to_be_hidden()
