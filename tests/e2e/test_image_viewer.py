"""E2E tests of the image viewer: opening, zooming and moving, closing, and copying an image of the body or history.

The wheel, the drags, and the keys are Playwright's synthetic input: a pinch of a real trackpad is not covered. The
clipboard is read back in the browser after its permissions are granted; a paste into another application through
the OS is not covered.
"""

import base64
import struct
import zlib
from collections.abc import Callable
from datetime import datetime
from pathlib import Path

import pytest
from playwright.sync_api import FloatRect, Locator, Page, expect

from worqueue.store.ops import NewTask, add_task, log_task

pytestmark = pytest.mark.e2e

# The image of the body: a PNG wider and taller than the stage, so that it is fitted below its own size.
NAME = "20261124T091000.png"
WIDTH = 2000
HEIGHT = 1000

# Returns, after the copy, the types of the clipboard's first item and the size of its PNG (null if none).
READ_CLIPBOARD = """async () => {
  const [item] = await navigator.clipboard.read();
  if (!item.types.includes("image/png")) return [item.types, null, null];
  const bitmap = await createImageBitmap(await item.getType("image/png"));
  return [item.types, bitmap.width, bitmap.height];
}"""

# Returns a JPEG of 400×300 made on a canvas, in base64.
JPEG_BASE64 = """() => {
  const canvas = document.createElement("canvas");
  canvas.width = 400;
  canvas.height = 300;
  const context = canvas.getContext("2d");
  context.fillStyle = "#4080c0";
  context.fillRect(0, 0, 400, 300);
  return canvas.toDataURL("image/jpeg").split(",")[1];
}"""


def png_content(width: int, height: int) -> bytes:
    """Return a PNG of one color of ``width`` × ``height`` pixels."""

    def chunk(kind: bytes, body: bytes) -> bytes:
        return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body))

    rows = (b"\x00" + b"\x40\x80\xc0" * width) * height
    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b"")


def put_image(data: Path, name: str, content: bytes) -> None:
    """Put ``content`` in ``data/images/<name>``, where the bodies' ``../images/<name>`` points."""
    images = data / "images"
    images.mkdir(exist_ok=True)
    (images / name).write_bytes(content)


@pytest.fixture
def image_task(data: Path, now: datetime) -> None:
    """Create task 1 whose body has the PNG ``NAME`` with the alt text ``構成図``."""
    add_task(data, NewTask(title="図のタスク", kind="implement", body=f"図\n\n![構成図](../images/{NAME})"), now)
    put_image(data, NAME, png_content(WIDTH, HEIGHT))


@pytest.fixture
def clipboard(page: Page) -> Callable[[], list]:
    """Grant the clipboard's permissions, and return the function that reads it as ``READ_CLIPBOARD``."""
    page.context.grant_permissions(["clipboard-read", "clipboard-write"])
    return lambda: page.evaluate(READ_CLIPBOARD)


def open_task(page: Page, server: str) -> None:
    """Open the page and task 1 in the detail panel, with the images of its body loaded."""
    page.goto(server)
    page.locator('#queue li[data-id="1"] .issue-title').click()
    expect(page.locator("#detail-title")).to_contain_text(" #1")
    expect(page.locator("#detail-body img")).to_have_js_property("complete", True)


def box(locator: Locator) -> FloatRect:
    """Return the bounding box of ``locator``, which must be shown."""
    rect = locator.bounding_box()
    assert rect is not None
    return rect


def fit_scale(page: Page, width: int = WIDTH, height: int = HEIGHT) -> float:
    """Return the scale that fits an image of ``width`` × ``height`` in the viewer's stage."""
    stage = box(page.locator("#image-viewer-stage"))
    return min(1, stage["width"] / width, stage["height"] / height)


def percent(scale: float) -> str:
    """Return how the bar shows ``scale``: rounded as ``Math.round``, with ``%``."""
    return f"{int(scale * 100 + 0.5)}%"


def open_viewer(page: Page, server: str) -> None:
    """Open task 1 and show the first image of its body in the viewer, fitted."""
    open_task(page, server)
    page.locator("#detail-body img").click()
    expect(page.locator("#image-viewer")).to_be_visible()
    expect(page.locator("#image-viewer-zoom")).to_have_text(percent(fit_scale(page)))


def center(rect: FloatRect) -> tuple[float, float]:
    """Return the center of ``rect``."""
    return rect["x"] + rect["width"] / 2, rect["y"] + rect["height"] / 2


def test_clicking_an_image_opens_the_viewer_fitted_in_the_same_tab(page: Page, server: str, image_task: None) -> None:
    """The viewer opens in the page (no new tab) with the image's src, fitted and centered, and its alt in the bar."""
    open_viewer(page, server)

    assert len(page.context.pages) == 1
    src = page.locator("#detail-body img").evaluate("(image) => image.src")
    expect(page.locator("#image-viewer-image")).to_have_js_property("src", src)
    expect(page.locator("#image-viewer-title")).to_have_text("構成図")
    expect(page.locator("#image-viewer")).to_have_attribute("aria-label", "構成図")
    image_x, image_y = center(box(page.locator("#image-viewer-image")))
    stage_x, stage_y = center(box(page.locator("#image-viewer-stage")))
    assert abs(image_x - stage_x) <= 1
    assert abs(image_y - stage_y) <= 1


def test_an_image_of_the_history_opens_the_viewer(page: Page, server: str, data: Path, now: datetime) -> None:
    """An image of an entry of the history opens in the viewer too."""
    add_task(data, NewTask(title="図のタスク", kind="implement"), now)
    log_task(data, 1, f"![履歴の図](../images/{NAME})", now)
    put_image(data, NAME, png_content(WIDTH, HEIGHT))
    page.goto(server)
    page.locator('#queue li[data-id="1"] .issue-title').click()
    page.click("#history-section > summary")
    image = page.locator("#history img")
    expect(image).to_have_js_property("complete", True)

    image.click()

    expect(page.locator("#image-viewer")).to_be_visible()
    expect(page.locator("#image-viewer-image")).to_have_js_property("src", image.evaluate("(i) => i.src"))
    expect(page.locator("#image-viewer-title")).to_have_text("履歴の図")


def test_an_image_in_a_link_opens_the_link_not_the_viewer(page: Page, server: str, data: Path, now: datetime) -> None:
    """An image in a link is left to the link: the viewer does not open."""
    body = f"[![図](../images/{NAME})](https://example.com/)"
    add_task(data, NewTask(title="リンクの図", kind="implement", body=body), now)
    put_image(data, NAME, png_content(WIDTH, HEIGHT))
    page.context.route("https://example.com/**", lambda route: route.fulfill(body="example"))
    open_task(page, server)

    with page.context.expect_page():
        page.locator("#detail-body img").click()

    expect(page.locator("#image-viewer")).to_be_hidden()


def test_the_wheel_zooms_around_the_pointer(page: Page, server: str, image_task: None) -> None:
    """The wheel zooms by 1.1 for 100 of deltaY, keeping the point of the image under the pointer in place."""
    open_viewer(page, server)
    fit = fit_scale(page)
    image = page.locator("#image-viewer-image")
    before = box(image)
    x, y = before["x"] + 300, before["y"] + 200
    page.mouse.move(x, y)

    page.mouse.wheel(0, -100)

    expect(page.locator("#image-viewer-zoom")).to_have_text(percent(fit * 1.1))
    after = box(image)
    assert abs((x - after["x"]) / after["width"] - (x - before["x"]) / before["width"]) <= 0.01
    assert abs((y - after["y"]) / after["height"] - (y - before["y"]) / before["height"]) <= 0.01

    page.mouse.wheel(0, 100)
    page.mouse.wheel(0, 100)

    expect(page.locator("#image-viewer-zoom")).to_have_text(percent(fit / 1.1))


@pytest.mark.parametrize(
    ("control", "factor"),
    [("#image-viewer-zoom-in", 1.25), ("#image-viewer-zoom-out", 1 / 1.25), ("+", 1.25), ("=", 1.25), ("-", 1 / 1.25)],
)
def test_a_button_or_a_key_zooms_by_a_step(page: Page, server: str, image_task: None, control: str, factor: float) -> None:
    """The buttons and keys of zooming multiply the scale by 1.25 or divide it by 1.25."""
    open_viewer(page, server)
    fit = fit_scale(page)

    if control.startswith("#"):
        page.click(control)
    else:
        page.keyboard.press(control)

    expect(page.locator("#image-viewer-zoom")).to_have_text(percent(fit * factor))


def test_the_scale_goes_to_its_own_size_and_back_to_fitted(page: Page, server: str, image_task: None) -> None:
    """The scale shown sets 100%, and 画面に合わせる and the 0 key fit the image again."""
    open_viewer(page, server)
    zoom = page.locator("#image-viewer-zoom")
    fitted = percent(fit_scale(page))

    zoom.click()
    expect(zoom).to_have_text("100%")
    page.click("#image-viewer-fit")
    expect(zoom).to_have_text(fitted)
    zoom.click()
    page.keyboard.press("0")
    expect(zoom).to_have_text(fitted)


def test_the_scale_stops_at_its_limits(page: Page, server: str, image_task: None) -> None:
    """Zooming stops at 1000% and at 10%."""
    open_viewer(page, server)
    zoom = page.locator("#image-viewer-zoom")

    for _ in range(30):
        page.keyboard.press("+")
    expect(zoom).to_have_text("1000%")
    for _ in range(30):
        page.keyboard.press("-")
    expect(zoom).to_have_text("10%")


def drag(page: Page, start: tuple[float, float], end: tuple[float, float], steps: int = 5) -> None:
    """Drag the mouse with its main button from ``start`` to ``end`` in ``steps`` moves."""
    page.mouse.move(*start)
    page.mouse.down()
    page.mouse.move(*end, steps=steps)
    page.mouse.up()


def test_a_zoomed_image_moves_with_a_drag_in_its_limits(page: Page, server: str, image_task: None) -> None:
    """At 100%, a drag moves the image, until its left edge reaches the stage's center."""
    open_viewer(page, server)
    page.click("#image-viewer-zoom")
    image = page.locator("#image-viewer-image")
    stage = box(page.locator("#image-viewer-stage"))
    before = box(image)
    x, y = center(stage)

    drag(page, (x, y), (x + 100, y))

    assert abs(box(image)["x"] - (before["x"] + 100)) <= 1

    # The first move stays in the page, so that the drag starts (and captures the pointer) before leaving it.
    drag(page, (x, y), (x + 5000, y), steps=50)

    assert abs(box(image)["x"] - (stage["x"] + stage["width"] / 2)) <= 1
    expect(page.locator("#image-viewer")).to_be_visible()


def test_a_press_released_outside_the_stage_does_not_move_the_image_later(
    page: Page, server: str, image_task: None
) -> None:
    """A press released on the bar before it became a drag ends: moving back over the stage does not move the image."""
    open_viewer(page, server)
    page.click("#image-viewer-zoom")
    image = page.locator("#image-viewer-image")
    stage = box(page.locator("#image-viewer-stage"))
    before = box(image)
    x = stage["x"] + stage["width"] / 2

    page.mouse.move(x, stage["y"] + 1)
    page.mouse.down()
    page.mouse.move(x, stage["y"] - 1)
    page.mouse.up()
    page.mouse.move(x, stage["y"] + 100, steps=5)
    page.mouse.move(x + 100, stage["y"] + 100, steps=5)

    after = box(image)
    assert abs(after["x"] - before["x"]) <= 1
    assert abs(after["y"] - before["y"]) <= 1


def test_a_fitted_image_does_not_move_with_a_drag(page: Page, server: str, image_task: None) -> None:
    """A fitted image stays where it is under a drag."""
    open_viewer(page, server)
    image = page.locator("#image-viewer-image")
    before = box(image)
    x, y = center(before)

    drag(page, (x, y), (x + 100, y + 100))

    after = box(image)
    assert abs(after["x"] - before["x"]) <= 1
    assert abs(after["y"] - before["y"]) <= 1


def test_a_double_click_switches_between_fitted_and_its_own_size(page: Page, server: str, image_task: None) -> None:
    """A double click on a fitted image shows it at 100%, and another fits it again."""
    open_viewer(page, server)
    zoom = page.locator("#image-viewer-zoom")
    fitted = percent(fit_scale(page))
    image = page.locator("#image-viewer-image")

    image.dblclick()
    expect(zoom).to_have_text("100%")
    x, y = center(box(page.locator("#image-viewer-stage")))
    page.mouse.dblclick(x, y)
    expect(zoom).to_have_text(fitted)


def test_a_fitted_image_is_fitted_again_when_the_screen_changes(page: Page, server: str, image_task: None) -> None:
    """A fitted image is fitted to the new size of the screen."""
    open_viewer(page, server)

    page.set_viewport_size({"width": 800, "height": 600})

    expect(page.locator("#image-viewer-zoom")).to_have_text(percent(fit_scale(page)))


@pytest.mark.parametrize("way", ["escape", "close", "outside"])
def test_the_viewer_closes(page: Page, server: str, image_task: None, way: str) -> None:
    """Esc, × and a click outside the image close the viewer."""
    open_viewer(page, server)
    page.keyboard.press("-")
    expect(page.locator("#image-viewer-zoom")).to_have_text(percent(fit_scale(page) / 1.25))

    if way == "escape":
        page.keyboard.press("Escape")
    elif way == "close":
        page.click("#image-viewer-close")
    else:
        stage = box(page.locator("#image-viewer-stage"))
        page.mouse.click(stage["x"] + 10, stage["y"] + 10)

    expect(page.locator("#image-viewer")).to_be_hidden()


def test_a_click_on_the_image_or_a_drag_off_it_does_not_close_the_viewer(
    page: Page, server: str, image_task: None
) -> None:
    """A click on the image, and a drag from it ending outside it, leave the viewer open."""
    open_viewer(page, server)
    page.keyboard.press("-")
    image = box(page.locator("#image-viewer-image"))
    stage = box(page.locator("#image-viewer-stage"))

    page.mouse.click(*center(image))
    drag(page, center(image), (stage["x"] + 10, stage["y"] + 10))

    expect(page.locator("#image-viewer")).to_be_visible()


def test_a_change_of_the_hash_closes_the_viewer(page: Page, server: str, image_task: None) -> None:
    """Changing the hash (as the browser's back does) closes the viewer."""
    open_viewer(page, server)

    page.evaluate("location.hash = '#board'")

    expect(page.locator("#image-viewer")).to_be_hidden()


def test_the_copy_button_copies_the_png_and_shows_a_check(
    page: Page, server: str, image_task: None, clipboard: Callable[[], list]
) -> None:
    """The copy button puts the image as PNG at its own size, and shows ✓ (コピーしました) for 2 seconds."""
    open_viewer(page, server)
    button = page.locator("#image-viewer-copy")

    button.click()

    expect(button).to_have_attribute("aria-label", "コピーしました")
    expect(button).to_have_class("icon-button copied")
    assert clipboard() == [["image/png"], WIDTH, HEIGHT]
    expect(button).to_have_attribute("aria-label", "画像をコピー", timeout=3000)
    expect(button).to_have_class("icon-button")


def test_the_context_menu_copies_the_image(
    page: Page, server: str, image_task: None, clipboard: Callable[[], list]
) -> None:
    """A right click on the image opens the menu, whose 画像をコピー copies the image and closes the menu."""
    open_viewer(page, server)
    menu = page.locator("#image-viewer-menu")

    page.locator("#image-viewer-image").click(button="right")
    expect(menu).to_be_visible()
    menu.get_by_role("menuitem", name="画像をコピー").click()

    expect(page.locator("#image-viewer-copy")).to_have_attribute("aria-label", "コピーしました")
    expect(menu).to_be_hidden()
    assert clipboard() == [["image/png"], WIDTH, HEIGHT]


def test_ctrl_c_copies_the_image(page: Page, server: str, image_task: None, clipboard: Callable[[], list]) -> None:
    """Ctrl+C (⌘+C) copies the image while the viewer is open."""
    open_viewer(page, server)
    page.evaluate("navigator.clipboard.writeText('文字')")

    page.keyboard.press("ControlOrMeta+c")

    expect(page.locator("#image-viewer-copy")).to_have_attribute("aria-label", "コピーしました")
    assert clipboard() == [["image/png"], WIDTH, HEIGHT]


def test_an_image_other_than_png_is_copied_as_png(
    page: Page, server: str, data: Path, now: datetime, clipboard: Callable[[], list]
) -> None:
    """A JPEG is drawn on a canvas and copied as PNG of the same size."""
    page.goto(server)
    name = "20261124T091000.jpg"
    content = base64.b64decode(page.evaluate(JPEG_BASE64))
    add_task(data, NewTask(title="JPEG", kind="implement", body=f"![写真](../images/{name})"), now)
    put_image(data, name, content)
    open_task(page, server)
    page.locator("#detail-body img").click()

    page.click("#image-viewer-copy")

    expect(page.locator("#image-viewer-copy")).to_have_attribute("aria-label", "コピーしました")
    assert clipboard() == [["image/png"], 400, 300]


def test_a_failed_copy_is_shown_in_a_toast(page: Page, server: str, image_task: None) -> None:
    """A failed copy shows its reason in the toast for 5 seconds, and the copy button stays as it is."""
    page.add_init_script("navigator.clipboard.write = () => Promise.reject(new Error('拒否'));")
    open_viewer(page, server)
    toast = page.locator("#image-viewer-toast")

    page.click("#image-viewer-copy")

    expect(toast).to_be_visible()
    expect(toast).to_have_text("コピーできませんでした: 拒否")
    expect(page.locator("#image-viewer-copy")).to_have_attribute("aria-label", "画像をコピー")
    expect(toast).to_be_hidden(timeout=6000)


@pytest.mark.parametrize("way", ["button", "menu"])
def test_the_image_opens_in_a_new_tab_from_the_viewer(page: Page, server: str, image_task: None, way: str) -> None:
    """新しいタブで開く of the bar and of the menu opens the image's URL in a new tab; the viewer stays open."""
    open_viewer(page, server)
    src = page.locator("#image-viewer-image").evaluate("(image) => image.src")

    with page.context.expect_page() as opened:
        if way == "button":
            page.click("#image-viewer-open")
        else:
            page.locator("#image-viewer-image").click(button="right")
            page.locator("#image-viewer-menu").get_by_role("menuitem", name="新しいタブで開く").click()

    assert opened.value.url == src
    expect(page.locator("#image-viewer")).to_be_visible()


def test_escape_with_the_menu_open_closes_only_the_menu(page: Page, server: str, image_task: None) -> None:
    """Esc while the menu is open closes the menu and leaves the viewer open."""
    open_viewer(page, server)
    page.locator("#image-viewer-image").click(button="right")
    expect(page.locator("#image-viewer-menu")).to_be_visible()

    page.keyboard.press("Escape")

    expect(page.locator("#image-viewer-menu")).to_be_hidden()
    expect(page.locator("#image-viewer")).to_be_visible()
