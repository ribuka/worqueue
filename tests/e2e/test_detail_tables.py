"""E2E tests of the table dialog, its model (table.js), and its entries; and of a wide table shown.

The entries are the body field's table button and the edit button of a table shown; the dialog's grid has ＋, the
handles with their menus and drags, and Tab; its format bar formats the cell focused last; it asks before discarding
changes.

Hovers and drags are Playwright's synthetic mouse operations (``hover``, ``drag_to``); they do not go through the OS's
drag and drop.
"""

from collections.abc import Callable
from dataclasses import replace
from datetime import datetime
from pathlib import Path

import pytest
from playwright.sync_api import Dialog, Error, Locator, Page, Position, expect

from worqueue.store.ops import NewTask, add_task, close_task
from worqueue.store.task import body_of, read_task, write_task

pytestmark = pytest.mark.e2e

# A table written by hand with its widths aligned, between two paragraphs.
ALIGNED = "前\n\n| 項目   | 担当 |\n| ------ | :--: |\n| 設計書 | 佐藤 |\n\n後"
# The same table with one cell changed, written back by the dialog.
COMPACT = "前\n\n| 項目 | 担当 |\n| --- | :---: |\n| 設計書 | 鈴木 |\n\n後"


def body(data: Path, task_id: int = 1) -> str:
    """Return the body of a task's file."""
    return body_of(read_task(data, task_id).markdown)


def open_task(page: Page, url: str, task_id: int = 1) -> None:
    """Open a URL of the page and the task's row in the detail panel, to read."""
    page.goto(url)
    page.locator(f'#queue li[data-id="{task_id}"] .issue-title').click()
    expect(page.locator("#detail-title")).to_contain_text(f"#{task_id}")


def open_editing(page: Page, server: str, task_id: int = 1) -> None:
    """Open the task in the detail panel, in the edit mode."""
    open_task(page, server, task_id)
    page.click("#detail-edit")


def cell(page: Page, row: int, column: int) -> Locator:
    """Return the field of the dialog's cell at ``row`` (-1 for the header) and ``column``."""
    return page.locator(f'#table-grid tr[data-row="{row}"] .table-cell[data-column="{column}"]')


def handle(page: Page, kind: str, index: int) -> Locator:
    """Return the handle of the dialog's row (``kind`` ``row``, under the header) or column at ``index``."""
    return page.locator(f'#table-grid .{kind}-handle[data-index="{index}"]')


def menu_item(page: Page, name: str) -> Locator:
    """Return an item of the open menu of a handle."""
    return page.locator(".table-menu .menu-item", has_text=name)


def open_dialog_on(
    page: Page, server: str, data: Path, now: datetime, text: str, offset: int, put_cursor: Callable[[int], None]
) -> None:
    """Make task 1 with body ``text``, edit it, and open the dialog with the cursor put at ``offset`` by ``put_cursor``."""
    add_task(data, NewTask(title="表", kind="implement", bucket="案件A", body=text), now)
    open_editing(page, server)
    put_cursor(offset)
    page.click("#format-bar .format-table")
    expect(page.locator("#table-dialog")).to_be_visible()


# Parses each of `lines` lists, writes it back, and parses it again: [table, lines, table again] for each.
ROUND_TRIP = """async (cases) => {
  const { parseTable, serializeTable } = await import('/static/js/table.js');
  return cases.map((lines) => {
    const table = parseTable(lines);
    const written = serializeTable(table);
    return [table, written, parseTable(written)];
  });
}"""


def test_a_table_is_read_and_written_back_without_losing_text(page: Page, server: str) -> None:
    r"""``parseTable`` reads the cells (``\|``, ``<br>``), alignments and widths; ``serializeTable`` writes them back."""
    page.goto(server)
    cases = [
        ["a | b", "--- | ---", "1 | 2"],
        ["| x\\|y | 改<br>行 |", "| :-- | :-: |", "| z | w<BR/>v |"],
        ["| a | b | c | d |", "| --- | :--- | :---: | ---: |"],
        ["| a | b |", "| - | - |", "| 1 | 2 | 3 |", "| 4 |"],
    ]

    results = page.evaluate(ROUND_TRIP, cases)

    assert [table for table, _, _ in results] == [
        {"header": ["a", "b"], "align": [None, None], "rows": [["1", "2"]]},
        {"header": ["x|y", "改\n行"], "align": ["left", "center"], "rows": [["z", "w\nv"]]},
        {"header": ["a", "b", "c", "d"], "align": [None, "left", "center", "right"], "rows": []},
        {"header": ["a", "b", ""], "align": [None, None, None], "rows": [["1", "2", "3"], ["4", "", ""]]},
    ]
    assert results[1][1] == ["| x\\|y | 改<br>行 |", "| :--- | :---: |", "| z | w<br>v |"]
    assert results[2][1][1] == "| --- | :--- | :---: | ---: |"
    assert results[3][1] == ["| a | b |  |", "| --- | --- | --- |", "| 1 | 2 | 3 |", "| 4 |  |  |"]
    assert all(table == again for table, _, again in results)


def test_a_new_table_goes_after_the_cursors_line_and_is_saved(
    page: Page,
    server: str,
    data: Path,
    now: datetime,
    expect_body: Callable[[str], None],
    put_body_cursor: Callable[[int], None],
) -> None:
    """Outside a table, the button opens a new 3 × (header + 2) table; OK puts it after the line, between empty lines."""
    open_dialog_on(page, server, data, now, "メモ\n続き", 1, put_body_cursor)
    expect(page.locator("#table-grid .table-cell")).to_have_count(9)
    expect(cell(page, -1, 0)).to_be_focused()

    cell(page, -1, 0).fill("項目")
    cell(page, 0, 0).fill("設計書")
    page.click("#table-ok")

    expect(page.locator("#table-dialog")).to_be_hidden()
    table = "| 項目 |  |  |\n| --- | --- | --- |\n| 設計書 |  |  |\n|  |  |  |"
    expect_body(f"メモ\n\n{table}\n\n続き")
    expect(page.locator("#edit-save")).to_be_enabled()
    page.click("#edit-save")
    expect(page.locator("#detail-body table")).to_be_visible()
    assert body(data) == f"メモ\n\n{table}\n\n続き"


def test_a_table_put_in_an_empty_draft_is_created_with_it(
    page: Page, server: str, data: Path, pick_bucket: Callable
) -> None:
    """In an empty draft, the table is the whole body of the task created."""
    page.goto(server)
    page.click("#add-button")
    page.fill("#edit-title", "表の下書き")
    pick_bucket("案件A")

    page.click("#format-bar .format-table")
    cell(page, -1, 0).fill("a")
    page.click("#table-ok")
    page.click("#edit-save")

    expect(page.locator("#detail-title")).to_contain_text("表の下書き")
    assert body(data) == "| a |  |  |\n| --- | --- | --- |\n|  |  |  |\n|  |  |  |"


def test_a_table_the_cursor_is_in_is_written_back_in_its_place(
    page: Page,
    server: str,
    data: Path,
    now: datetime,
    expect_body: Callable[[str], None],
    put_body_cursor: Callable[[int], None],
) -> None:
    """Inside a table, the button opens it; OK writes only its lines back, compact, and leaves the rest as it was."""
    open_dialog_on(page, server, data, now, ALIGNED, ALIGNED.index("設計書"), put_body_cursor)
    expect(cell(page, 0, 1)).to_have_value("佐藤")

    cell(page, 0, 1).fill("鈴木")
    page.click("#table-ok")

    expect_body(COMPACT)


def test_ok_without_changes_leaves_the_table_as_written(
    page: Page,
    server: str,
    data: Path,
    now: datetime,
    expect_body: Callable[[str], None],
    put_body_cursor: Callable[[int], None],
) -> None:
    """OK on an unchanged table writes nothing: the aligned table stays, and there is nothing to save."""
    open_dialog_on(page, server, data, now, ALIGNED, ALIGNED.index("項目"), put_body_cursor)

    page.click("#table-ok")

    expect(page.locator("#table-dialog")).to_be_hidden()
    expect_body(ALIGNED)
    expect(page.locator("#edit-save")).to_be_disabled()


def test_a_table_in_a_list_is_refused(
    page: Page, server: str, data: Path, now: datetime, put_body_cursor: Callable[[int], None]
) -> None:
    """In a table of a list, the button shows an error and opens no dialog."""
    text = "- 項目\n\n  | a |\n  | - |\n  | b |"
    add_task(data, NewTask(title="表", kind="implement", body=text), now)
    open_editing(page, server)
    put_body_cursor(text.index("| b"))

    page.click("#format-bar .format-table")

    expect(page.locator("#error")).to_have_text("箇条書き・引用の中の表はダイアログで編集できません")
    expect(page.locator("#table-dialog")).to_be_hidden()


def test_the_edges_add_a_row_and_a_column_at_the_end(
    page: Page,
    server: str,
    data: Path,
    now: datetime,
    expect_body: Callable[[str], None],
    put_body_cursor: Callable[[int], None],
) -> None:
    """The ＋ shows on hover, and adds a row or a column at the end; the header row has no handle."""
    open_dialog_on(page, server, data, now, "| a | b |\n| - | - |\n| 1 | 2 |", 0, put_body_cursor)
    expect(page.locator('#table-grid tr[data-row="-1"] .row-handle')).to_have_count(0)
    expect(page.locator("#table-add-row")).to_have_css("opacity", "0")

    page.hover("#table-add-row")
    expect(page.locator("#table-add-row")).to_have_css("opacity", "1")
    page.click("#table-add-row")
    expect(cell(page, 1, 0)).to_be_focused()
    page.hover("#table-add-column")
    expect(page.locator("#table-add-column")).to_have_css("opacity", "1")
    page.click("#table-add-column")
    expect(cell(page, -1, 2)).to_be_focused()
    page.click("#table-ok")

    expect_body(
        "| a | b |  |\n| --- | --- | --- |\n| 1 | 2 |  |\n|  |  |  |"
    )


def test_the_handles_menus_add_remove_and_align(
    page: Page,
    server: str,
    data: Path,
    now: datetime,
    expect_body: Callable[[str], None],
    put_body_cursor: Callable[[int], None],
) -> None:
    """A handle shows on hover of its row or column; its menu adds, removes, and aligns."""
    open_dialog_on(page, server, data, now, "| a | b |\n| - | - |\n| 1 | 2 |\n| 3 | 4 |", 0, put_body_cursor)
    cell(page, 0, 0).hover()
    expect(handle(page, "row", 0)).to_have_css("opacity", "1")
    expect(handle(page, "row", 1)).to_have_css("opacity", "0")
    expect(handle(page, "column", 0)).to_have_css("opacity", "1")

    handle(page, "row", 0).click()
    menu_item(page, "上に行を追加").click()
    handle(page, "row", 2).click()
    menu_item(page, "行を削除").click()
    handle(page, "column", 1).click()
    menu_item(page, "右寄せ").click()
    handle(page, "column", 0).click()
    expect(menu_item(page, "揃えなし")).to_have_attribute("aria-pressed", "true")
    menu_item(page, "右に列を追加").click()
    handle(page, "column", 0).click()
    menu_item(page, "列を削除").click()
    page.click("#table-ok")

    expect_body("|  | b |\n| --- | ---: |\n|  |  |\n|  | 2 |")


def test_the_only_column_cannot_be_removed(
    page: Page, server: str, data: Path, now: datetime, put_body_cursor: Callable[[int], None]
) -> None:
    """列を削除 is disabled for the only column, and Esc closes the menu before the dialog."""
    open_dialog_on(page, server, data, now, "| a |\n| - |", 0, put_body_cursor)

    handle(page, "column", 0).click()

    expect(menu_item(page, "列を削除")).to_be_disabled()
    page.keyboard.press("Escape")
    expect(page.locator(".table-menu")).to_have_count(0)
    expect(page.locator("#table-dialog")).to_be_visible()


def test_a_drag_of_a_handle_moves_its_row_or_column(
    page: Page,
    server: str,
    data: Path,
    now: datetime,
    lower_half: Callable[[Locator], Position],
    expect_body: Callable[[str], None],
    put_body_cursor: Callable[[int], None],
) -> None:
    """A row's handle dropped on the lower half of a row goes after it; a column's on the left half of one, before it."""
    open_dialog_on(page, server, data, now, "| a | b | c |\n| - | :-: | - |\n| 1 | 2 | 3 |\n| 4 | 5 | 6 |", 0, put_body_cursor)
    first_row = cell(page, 0, 0)
    last_cell = cell(page, 1, 0)

    first_row.hover()
    handle(page, "row", 0).drag_to(last_cell, target_position=lower_half(last_cell))
    cell(page, 0, 0).hover()
    handle(page, "column", 1).drag_to(cell(page, 0, 0), target_position={"x": 3, "y": 5})
    page.click("#table-ok")

    expect_body(
        "| b | a | c |\n| :---: | --- | --- |\n| 5 | 4 | 6 |\n| 2 | 1 | 3 |"
    )


def test_a_row_is_not_dropped_on_the_header(
    page: Page,
    server: str,
    data: Path,
    now: datetime,
    expect_body: Callable[[str], None],
    put_body_cursor: Callable[[int], None],
) -> None:
    """The header row takes no drop of a row: dropping on it changes nothing."""
    text = "| a |\n| - |\n| 1 |\n| 2 |"
    open_dialog_on(page, server, data, now, text, 0, put_body_cursor)

    cell(page, 1, 0).hover()
    handle(page, "row", 1).drag_to(cell(page, -1, 0), target_position={"x": 10, "y": 3})
    page.click("#table-ok")

    expect_body(text)


def test_tab_moves_between_cells_and_adds_a_row_at_the_end(
    page: Page,
    server: str,
    data: Path,
    now: datetime,
    expect_body: Callable[[str], None],
    put_body_cursor: Callable[[int], None],
) -> None:
    """Tab and Shift+Tab move by cell, Tab in the last cell adds a row, and a newline in a cell is written as ``<br>``."""
    open_dialog_on(page, server, data, now, "| a | b |\n| - | - |\n| 1 | 2 |", 0, put_body_cursor)

    page.keyboard.press("Shift+Tab")
    expect(cell(page, -1, 0)).to_be_focused()
    for expected in [(-1, 1), (0, 0), (0, 1)]:
        page.keyboard.press("Tab")
        expect(cell(page, *expected)).to_be_focused()
    page.keyboard.press("Shift+Tab")
    expect(cell(page, 0, 0)).to_be_focused()
    page.keyboard.press("Tab")
    page.keyboard.press("Tab")
    expect(cell(page, 1, 0)).to_be_focused()
    page.keyboard.type("x")
    page.keyboard.press("Enter")
    page.keyboard.type("y")
    page.click("#table-ok")

    expect_body("| a | b |\n| --- | --- |\n| 1 | 2 |\n| x<br>y |  |")


def test_closing_with_changes_asks_and_a_click_outside_does_nothing(
    page: Page,
    server: str,
    data: Path,
    now: datetime,
    expect_body: Callable[[str], None],
    put_body_cursor: Callable[[int], None],
) -> None:
    """キャンセル and Esc ask before discarding changes; 編集に戻る keeps them; a click outside never closes it."""
    text = "| a |\n| - |"
    open_dialog_on(page, server, data, now, text, 0, put_body_cursor)
    cell(page, -1, 0).fill("変更")

    page.mouse.click(5, 5)
    expect(page.locator("#table-dialog")).to_be_visible()
    page.click("#table-cancel")
    expect(page.locator("#confirm-title")).to_have_text("保存していない変更があります")
    expect(page.locator("#confirm-message")).to_have_text("表")
    page.click("#confirm-back")
    expect(page.locator("#table-dialog")).to_be_visible()
    expect(cell(page, -1, 0)).to_have_value("変更")
    cell(page, -1, 0).focus()
    page.keyboard.press("Escape")
    page.click("#confirm-proceed")

    expect(page.locator("#table-dialog")).to_be_hidden()
    expect_body(text)


def test_closing_without_changes_does_not_ask(
    page: Page, server: str, data: Path, now: datetime, put_body_cursor: Callable[[int], None]
) -> None:
    """キャンセル of an unchanged table closes it at once."""
    open_dialog_on(page, server, data, now, "| a |\n| - |", 0, put_body_cursor)

    page.click("#table-cancel")

    expect(page.locator("#table-dialog")).to_be_hidden()
    expect(page.locator("#confirm-dialog")).to_be_hidden()


@pytest.mark.parametrize("closed", [False, True], ids=["open", "closed"])
def test_a_table_shown_is_saved_at_once_from_its_edit_button(
    page: Page, server: str, data: Path, now: datetime, closed: bool
) -> None:
    """The edit button shows on hover of a table shown; OK with changes saves the body, and stays in the reading mode."""
    add_task(data, NewTask(title="表", kind="implement", body="前\n\n| a |\n| - |\n| 1 |"), now)
    if closed:
        close_task(data, 1, "done", None, now)
    open_task(page, f"{server}#?status=closed" if closed else server)
    button = page.locator("#detail-body .table-edit")
    expect(button).to_have_css("opacity", "0")

    page.hover("#detail-body table")
    expect(button).to_have_css("opacity", "1")
    button.click()
    page.click("#table-add-row")
    page.keyboard.type("2")
    page.click("#table-ok")

    expect(page.locator("#detail-body tbody tr")).to_have_count(2)
    expect(page.locator("#detail-view")).to_be_visible()
    expect(page.locator("#history li", has_text="本文を変更")).to_have_count(1)
    assert body(data) == "前\n\n| a |\n| --- |\n| 1 |\n| 2 |"


def test_ok_without_changes_on_a_table_shown_sends_nothing(page: Page, server: str, data: Path, now: datetime) -> None:
    """OK on an unchanged table shown writes nothing."""
    add_task(data, NewTask(title="表", kind="implement", body="| a |\n| - |"), now)
    open_task(page, server)

    page.hover("#detail-body table")
    page.click("#detail-body .table-edit")
    page.click("#table-ok")

    expect(page.locator("#table-dialog")).to_be_hidden()
    page.locator("#history-section > summary").click()
    expect(page.locator("#history li")).to_have_count(1)
    assert body(data) == "| a |\n| - |"


def test_only_top_level_tables_of_the_body_have_an_edit_button(
    page: Page, server: str, data: Path, now: datetime
) -> None:
    """A table in a list, and a table of the history, have no edit button."""
    add_task(data, NewTask(title="表", kind="implement", body="| a |\n| - |\n\n- 項目\n\n  | b |\n  | - |"), now)
    task = read_task(data, 1)
    write_task(data, replace(task, markdown=f"{task.markdown.rstrip()}\n\n| c |\n| - |\n"))

    open_task(page, server)

    expect(page.locator("#detail-body table")).to_have_count(2)
    expect(page.locator("#detail-body .table-edit")).to_have_count(1)
    expect(page.locator("#history table")).to_have_count(1)
    expect(page.locator("#history .table-edit")).to_have_count(0)


def test_a_wide_table_scrolls_inside_the_panel(page: Page, server: str, data: Path, now: datetime) -> None:
    """A table wider than the panel scrolls sideways by itself, within the body's frame."""
    row = "| " + " | ".join("長いセルの文字" * 3 for _ in range(8)) + " |"
    add_task(data, NewTask(title="広い表", kind="implement", body=f"{row}\n|{' - |' * 8}\n{row}"), now)
    open_task(page, server)

    sizes = page.locator("#detail-body table").evaluate(
        """(table) => ({
          scroll: table.scrollWidth,
          client: table.clientWidth,
          right: table.getBoundingClientRect().right,
          frame: table.closest('#detail-body').getBoundingClientRect().right,
        })"""
    )

    assert sizes["scroll"] > sizes["client"]
    assert sizes["right"] <= sizes["frame"]


def unload_dialogs(page: Page) -> list[str]:
    """Record the types of the page's dialogs, dismissing each; return the list they are added to."""
    types: list[str] = []

    def dismiss(dialog: Dialog) -> None:
        types.append(dialog.type)
        dialog.dismiss()

    page.on("dialog", dismiss)
    return types



def open_dialog_from_a_table_shown(
    page: Page, server: str, data: Path, now: datetime, text: str = "| a |\n| - |"
) -> None:
    """Make task 1 with body ``text`` (a table), open it to read, and open the dialog with the header's first cell focused."""
    add_task(data, NewTask(title="表", kind="implement", body=text), now)
    open_task(page, server)
    page.hover("#detail-body table")
    page.click("#detail-body .table-edit")
    cell(page, -1, 0).click()


def test_leaving_the_page_with_changes_in_the_dialog_asks_the_browser(
    page: Page, server: str, data: Path, now: datetime
) -> None:
    """A table changed in the dialog (not yet OK: nothing in the panel is unsaved) makes leaving the page ask."""
    types = unload_dialogs(page)
    open_dialog_from_a_table_shown(page, server, data, now)
    page.keyboard.type("変更")

    page.close(run_before_unload=True)
    for _ in range(100):
        if types:
            break
        page.wait_for_timeout(50)

    assert types == ["beforeunload"]


def test_leaving_the_page_with_an_unchanged_dialog_does_not_ask(
    page: Page, server: str, data: Path, now: datetime
) -> None:
    """With the dialog open and its table unchanged, the page closes without a dialog."""
    types = unload_dialogs(page)
    open_dialog_from_a_table_shown(page, server, data, now)

    with page.expect_event("close"):
        page.close(run_before_unload=True)

    assert types == []


# The controls of the dialog's format bar in their order, a separator as "|".
BAR_CONTROLS = """(bar) => [...bar.children].map((child) =>
  child.matches(".format-separator") ? "|" : (child.matches("details") ? child.querySelector("summary") : child)
    .getAttribute("aria-label"))"""
# The table of the format bar's tests: one row with an empty first cell.
FORMAT_TABLE = "| 項目 | 担当 |\n| --- | --- |\n|  | 佐藤 |"


def format_button(page: Page, name: str) -> Locator:
    """Return a button, or a menu's summary, of the dialog's format bar by its name."""
    return page.locator(f'#table-format-bar [aria-label="{name}"]')


def select_cell(page: Page, row: int, column: int, text: str) -> Locator:
    """Type ``text`` into the empty cell at ``row`` and ``column``, select it all, and return the cell."""
    field = cell(page, row, column)
    field.click()
    page.keyboard.type(text)
    page.keyboard.press("ControlOrMeta+a")
    return field


def test_the_dialog_has_a_format_bar_of_the_formats_a_cell_holds(
    page: Page, server: str, data: Path, now: datetime
) -> None:
    """The bar holds the 8 formats of a paragraph's text in their groups, and no other button."""
    open_dialog_from_a_table_shown(page, server, data, now)

    assert page.locator("#table-format-bar").evaluate(BAR_CONTROLS) == [
        "太字", "斜体", "下線", "取り消し線", "|", "文字色", "背景色", "|", "リンク", "コード"
    ]  # fmt: skip
    expect(page.locator("#table-format-bar")).to_have_attribute("role", "toolbar")
    expect(format_button(page, "太字")).to_have_attribute("title", "太字（Ctrl+B）")
    expect(page.locator("#table-format-bar .format-color .color-swatch")).to_have_count(44)


# The HTML of the parts both format bars have, in the bar given, without the colors' swatches and the side the link's
# menu opens to.
SHARED_PARTS = """(bar) => ['[data-format="bold"]', '[data-format="italic"]', '[data-format="underline"]',
  '[data-format="strike"]', '.format-color', '.format-background', '.format-link'].map((selector) => {
  const part = bar.querySelector(selector).cloneNode(true);
  part.querySelector('.color-grid')?.replaceChildren();
  part.classList.remove('format-menu-end');
  return part.outerHTML;
})"""


def test_the_dialogs_format_bar_has_the_same_parts_as_the_bodys(
    page: Page, server: str, data: Path, now: datetime
) -> None:
    """The parts both bars have are the same HTML."""
    open_dialog_from_a_table_shown(page, server, data, now)

    parts = page.locator("#table-format-bar").evaluate(SHARED_PARTS)
    assert parts == page.locator("#format-bar").evaluate(SHARED_PARTS)


# Fills a format bar of the dialog's template with one more place, which names `name`.
FILL_WITH_PLACE = """async (name) => {
  const { createCellFormatBar } = await import('/static/js/formatbar.js');
  const place = document.createElement('span');
  place.className = 'format-from';
  place.dataset.from = name;
  document.getElementById('table-format-bar-template').content.append(place);
  createCellFormatBar(document.createElement('div'), () => null);
}"""


def test_a_place_that_names_no_part_of_the_bodys_format_bar_is_an_error(page: Page, server: str) -> None:
    """A mistake in the dialog's template does not silently lose a button."""
    page.goto(server)

    with pytest.raises(Error, match='no part for .format-from "bald"'):
        page.evaluate(FILL_WITH_PLACE, "bald")


# Fills a format bar of the dialog's template after the bold button has gone from the body's.
FILL_WITHOUT_BOLD = """async () => {
  const { createCellFormatBar } = await import('/static/js/formatbar.js');
  document.getElementById('format-bar-template').content.querySelector('[data-format="bold"]').remove();
  createCellFormatBar(document.createElement('div'), () => null);
}"""


def test_a_part_gone_from_the_bodys_format_bar_is_an_error(page: Page, server: str) -> None:
    """A part removed from the body's template does not silently go from the dialog's bar, which still names it."""
    page.goto(server)

    with pytest.raises(Error, match='no part for .format-from "bold"'):
        page.evaluate(FILL_WITHOUT_BOLD)


def test_the_format_bar_formats_the_cell_and_ok_puts_it_in_the_body(
    page: Page, server: str, data: Path, now: datetime
) -> None:
    """太字 wraps the cell's selection and takes it away again; a color wraps it; OK saves the row with it."""
    open_dialog_from_a_table_shown(page, server, data, now, FORMAT_TABLE)
    field = select_cell(page, 0, 0, "重要")

    format_button(page, "太字").click()
    expect(field).to_have_value("**重要**")
    expect(field).to_be_focused()
    format_button(page, "太字").click()
    expect(field).to_have_value("重要")
    format_button(page, "文字色").click()
    page.click('#table-format-bar [aria-label="文字色: 赤 2"]')
    expect(field).to_have_value('<span style="color: #cc3336">重要</span>')
    page.click("#table-ok")

    expect(page.locator("#table-dialog")).to_be_hidden()
    expect(page.locator("#history li", has_text="本文を変更")).to_have_count(1)
    assert body(data) == '| 項目 | 担当 |\n| --- | --- |\n| <span style="color: #cc3336">重要</span> | 佐藤 |'


def test_ctrl_b_in_a_cell_is_bold_and_ctrl_z_takes_it_back_at_once(
    page: Page, server: str, data: Path, now: datetime
) -> None:
    """Ctrl+B formats the cell's selection as one edit of the browser's undo."""
    open_dialog_from_a_table_shown(page, server, data, now, FORMAT_TABLE)
    field = select_cell(page, 0, 0, "abc")

    page.keyboard.press("ControlOrMeta+b")
    expect(field).to_have_value("**abc**")
    page.keyboard.press("ControlOrMeta+z")
    expect(field).to_have_value("abc")


@pytest.mark.parametrize("opened", ["button", "Ctrl+K"])
def test_a_link_is_put_from_its_input_and_enter_keeps_the_dialog(
    page: Page, server: str, data: Path, now: datetime, opened: str
) -> None:
    """The link's input (opened by its button or Ctrl+K) puts the link of the selection; its Enter closes no dialog."""
    open_dialog_from_a_table_shown(page, server, data, now, FORMAT_TABLE)
    field = select_cell(page, 0, 0, "サイト")

    if opened == "button":
        format_button(page, "リンク").click()
    else:
        page.keyboard.press("ControlOrMeta+k")
    expect(page.locator("#table-format-bar .format-link input")).to_be_focused()
    page.keyboard.type("https://example.com")
    page.keyboard.press("Enter")

    expect(field).to_have_value("[サイト](https://example.com)")
    expect(field).to_be_focused()
    expect(page.locator("#table-dialog")).to_be_visible()


def test_esc_with_a_menu_open_closes_only_the_menu(page: Page, server: str, data: Path, now: datetime) -> None:
    """Esc closes the open menu of the format bar and gives the focus back to the cell; the dialog stays open."""
    open_dialog_from_a_table_shown(page, server, data, now, FORMAT_TABLE)
    field = cell(page, 0, 1)
    field.click()

    format_button(page, "背景色").click()
    expect(page.locator("#table-format-bar .format-background")).to_have_attribute("open", "")
    page.keyboard.press("Escape")

    expect(page.locator("#table-format-bar details[open]")).to_have_count(0)
    expect(page.locator("#table-dialog")).to_be_visible()
    expect(field).to_be_focused()


def test_the_format_bar_formats_the_header_when_the_cell_focused_has_left(
    page: Page,
    server: str,
    data: Path,
    now: datetime,
    lower_half: Callable[[Locator], Position],
) -> None:
    """After the grid is drawn again without a focus (a drop), the bar formats the header's first cell.

    The cell drawn again has its cursor at the end of its text.
    """
    open_dialog_from_a_table_shown(page, server, data, now, "| a |\n| - |\n| 1 |\n| 2 |")
    cell(page, 1, 0).click()

    cell(page, 0, 0).hover()
    handle(page, "row", 0).drag_to(cell(page, 1, 0), target_position=lower_half(cell(page, 1, 0)))
    expect(cell(page, 0, 0)).to_have_value("2")
    format_button(page, "太字").click()

    expect(cell(page, -1, 0)).to_have_value("a****")
    expect(cell(page, -1, 0)).to_be_focused()


# Whether the points just inside the corners of the element are on it (no other element covers them).
UNCOVERED = """(element) => {
  const box = element.getBoundingClientRect();
  return [[box.left + 2, box.top + 2], [box.right - 2, box.top + 2], [box.left + 2, box.bottom - 2],
    [box.right - 2, box.bottom - 2]].every(([x, y]) => element.contains(document.elementFromPoint(x, y)));
}"""


@pytest.mark.parametrize("text", ["", "| a |\n| - |"], ids=["new", "smallest"])
@pytest.mark.parametrize("menu", ["format-color", "format-background", "format-link"])
def test_a_menu_of_the_format_bar_shows_whole_in_the_dialog(
    page: Page, server: str, data: Path, now: datetime, put_body_cursor: Callable[[int], None], menu: str, text: str
) -> None:
    """A menu of the format bar is within the dialog, on top of the grid.

    The dialogs are of a new table (3 columns) and of the smallest one (a header of 1 column).
    """
    open_dialog_on(page, server, data, now, text, 0, put_body_cursor)

    page.click(f"#table-format-bar .{menu} > summary")
    body_box = page.locator(f"#table-format-bar .{menu} > .menu-body").bounding_box()
    dialog = page.locator("#table-dialog").bounding_box()
    assert body_box is not None
    assert dialog is not None
    assert dialog["x"] <= body_box["x"]
    assert body_box["x"] + body_box["width"] <= dialog["x"] + dialog["width"]
    assert dialog["y"] <= body_box["y"]
    assert body_box["y"] + body_box["height"] <= dialog["y"] + dialog["height"]
    assert page.locator(f"#table-format-bar .{menu} > .menu-body").evaluate(UNCOVERED)
