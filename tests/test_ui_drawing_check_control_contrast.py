"""
tests/test_ui_drawing_check_control_contrast.py
==============================================
Drawing Check Recheck boundary and findings-list keyboard focus.

#3849 restyled this panel from live chrome tokens. UXC then flagged
two residuals (not a new rendered repro of those RGB pairs):

- Recheck's 1 px ``line`` / ``button_border`` (``grid_minor``) on
  ``button_bg`` is 1.24:1 (futuristic_blue) and 1.22:1 (ubuntu_purple),
  below the 3:1 UI-component boundary.
- Local QSS cleared the list ``border`` and ``outline`` and painted
  ``::item:selected:focus`` the same as ``::item:selected``, so Tab
  from Recheck into the list had no separate focus cue.

This suite renders a real panel with findings, drives Recheck and the
list with Tab / Backtab / arrows, and scores **grab()** pixels plus
``QStyle`` / widget geometry — not QSS strings alone.

Limits (not a native certification)
-----------------------------------
``QT_QPA_PLATFORM=offscreen`` is a 2-D Qt paint. It is not a GPU
compositor and not the host OS focus ring. Anti-aliased corners and
glyph interiors are not used as fill/adjacent samples; strips sit on
straight edges, inset from corners. Palettes A/B are both dark
(futuristic_blue / ubuntu_purple), not a fabricated light/dark pair.
Action/text contrast already passed on #3849; this file does not claim
a blanket text failure.

UXC disposition: pending independent inspection of the PNGs under
``/tmp/batch-k-check-controls-*.png``. This file does not claim UXC
acceptance.
"""

from __future__ import annotations

import os
import statistics
from pathlib import Path

import pytest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from kenforma.ui.drawing_check_panel import (  # noqa: E402
    RECHECK_LABEL,
    BASIS_ATTR,
    CheckRow,
    _BASIS_TOKEN_ATTR,
    _SEEN_TOKEN_ATTR,
    check_generation,
    update_check_drawing_enabled,
)
from kenforma.ui.theme import (  # noqa: E402
    PALETTE_A,
    PALETTE_B,
    chrome_tokens,
    contrast_ratio,
    current_theme,
    set_current_theme,
)
from tests.test_ui_drawing_check_live_theme import (  # noqa: E402
    ENABLED_TIP,
    SOURCE,
    _findings_rows,
    _signal_host,
    _snapshot,
    _watch,
)
from tests.test_ui_drawing_check_panel import _qapp  # noqa: E402


SHOT_PREFIX = '/tmp/batch-k-check-controls'
TABLE_PATH = '/tmp/batch-k-check-controls-table.txt'
_TABLE_ROWS: list[str] = []

# Independent literals for sample geometry — not read from the panel
# module. The sheet uses a 2 px control/focus stroke and a 3 px row
# focus bar; corners are inset so AA does not become the "background".
_BORDER_PX = 2
_ROW_STROKE_PX = 3
_CORNER_INSET = 8
_BOUNDARY_MIN = 3.0
_TEXT_MIN = 4.5

# Decision 5 exact pins. Independent literals — not recomputed from
# Theme.grid_major / chrome_tokens()['accent'] / _chrome_paint at
# test time. A token drift in theme.py must turn these red.
_RECHECK_OBJECT = 'drawing-check-recheck'
_LIST_OBJECT = 'drawing-check-list'
_RECHECK_SELECTOR = 'QPushButton#drawing-check-recheck'
_LIST_SELECTOR = 'QListWidget#drawing-check-list'
_PINNED = {
    'futuristic_blue': {
        'control': '#52719C',
        'focus': '#3FA9FF',
        'fill': '#0E1A30',
        'adjacent': '#081022',
        'selected': '#1A2C4A',
    },
    'ubuntu_purple': {
        'control': '#8C5C82',
        'focus': '#E95420',
        'fill': '#300A24',
        'adjacent': '#2C001E',
        'selected': '#45193C',
    },
}

# Review-attributed inherited Recheck pair (UXC on #3849). Not a new
# rendered proof of those pixels.
_REVIEW_RECHECK_BORDER = {
    PALETTE_A.name: ('#1A2C4A', '#0E1A30', 1.24),
    PALETTE_B.name: ('#45193C', '#300A24', 1.22),
}


def _hex(color) -> str:
    if isinstance(color, str):
        raw = color.lstrip('#')
        return f'#{raw.upper()}'
    return f'#{color.red():02X}{color.green():02X}{color.blue():02X}'


def _flush(widget) -> None:
    from PyQt6.QtWidgets import QApplication

    widget.show()
    widget.raise_()
    app = QApplication.instance()
    if app is not None:
        app.processEvents()
        app.sendPostedEvents()
        app.processEvents()


def _shot(widget, name: str) -> str:
    _flush(widget)
    path = f'{SHOT_PREFIX}-{name}.png'
    grabbed = widget.grab()
    assert not grabbed.isNull(), name
    assert grabbed.save(path), path
    assert os.path.isfile(path) and os.path.getsize(path) > 0
    return path


def _record(line: str) -> None:
    _TABLE_ROWS.append(line)
    Path(TABLE_PATH).write_text('\n'.join(_TABLE_ROWS) + '\n', encoding='utf-8')


def _prepare_table() -> None:
    if _TABLE_ROWS:
        return
    _record('Drawing Check Recheck / findings-list contrast (offscreen Qt paint)')
    _record('UXC disposition: pending independent inspection; not UXC-accepted')
    _record(
        'Platform: QT_QPA_PLATFORM=offscreen; not native OS focus-ring '
        'certification. Sample strips are straight edges inset from corners; '
        'glyph interiors and anti-aliased radii are not fill/adjacent samples.'
    )
    _record(
        'Sampling: Recheck/list left inner border pixel of a 2 px stroke '
        f'(x = geom.x()+1, y inset {_CORNER_INSET} px); Recheck fill is a '
        '6×4 pad patch at (geom.x()+8, geom.y()+5) above the label; adjacent '
        'is a 3×8 panel patch 5 px left of the control; selected-row fill is '
        'visualItemRect mapped onto the panel, inset 12 px from the left to '
        'clear the 3 px focus bar; row-stroke is the left 3 px of that rect.'
    )
    for name, (border, fill, ratio) in _REVIEW_RECHECK_BORDER.items():
        _record(
            f'Review-attributed inherited Recheck {name}: {border} on {fill} '
            f'is {ratio:.2f}:1 (grid_minor / button_bg; below 3:1)'
        )


def _median_hex(image, rect) -> str:
    from PyQt6.QtCore import QRect

    if hasattr(image, 'toImage'):
        image = image.toImage()
    dpr = float(image.devicePixelRatio() or 1.0)
    x0 = max(0, int(round(rect.x() * dpr)))
    y0 = max(0, int(round(rect.y() * dpr)))
    x1 = min(image.width(), int(round((rect.x() + rect.width()) * dpr)))
    y1 = min(image.height(), int(round((rect.y() + rect.height()) * dpr)))
    if x1 <= x0 or y1 <= y0:
        cx = min(max(int(round(rect.center().x() * dpr)), 0), image.width() - 1)
        cy = min(max(int(round(rect.center().y() * dpr)), 0), image.height() - 1)
        return _hex(image.pixelColor(cx, cy))
    reds, greens, blues = [], [], []
    for y in range(y0, y1):
        for x in range(x0, x1):
            pixel = image.pixelColor(x, y)
            reds.append(pixel.red())
            greens.append(pixel.green())
            blues.append(pixel.blue())
    return '#%02X%02X%02X' % (
        int(statistics.median(reds)),
        int(statistics.median(greens)),
        int(statistics.median(blues)),
    )


def _assert_ratio(fg: str, bg: str, *, label: str, minimum: float) -> float:
    ratio = contrast_ratio(fg, bg)
    assert ratio >= minimum, (
        f'{label}: sampled {fg} on {bg} is {ratio:.2f}:1 '
        f'(need ≥{minimum}:1)'
    )
    return ratio


def _assert_hex(actual: str, expected: str, *, label: str) -> None:
    assert actual.upper() == expected.upper(), (
        f'{label}: sampled {actual} != pinned {expected}'
    )


def _palette_groups():
    from PyQt6.QtGui import QPalette

    return (
        QPalette.ColorGroup.Active,
        QPalette.ColorGroup.Inactive,
        QPalette.ColorGroup.Disabled,
    )


def _palette_roles():
    from PyQt6.QtGui import QPalette

    roles = []
    seen = set()
    for role in QPalette.ColorRole:
        if role == QPalette.ColorRole.NColorRoles:
            continue
        key = int(role.value)
        if key in seen:
            continue
        seen.add(key)
        roles.append(role)
    return tuple(roles)


def _palette_snapshot(palette) -> tuple:
    """Every Active/Inactive/Disabled role colour. Independent of QSS."""
    rows = []
    for group in _palette_groups():
        for role in _palette_roles():
            color = palette.color(group, role)
            rows.append((
                group.name, role.name,
                int(color.red()), int(color.green()),
                int(color.blue()), int(color.alpha()),
            ))
    assert rows
    return tuple(rows)


def _assert_palette_identical(before, after, *, label: str) -> None:
    if before == after:
        return
    diffs = [
        f'{old[0]}.{old[1]} #{old[2]:02X}{old[3]:02X}{old[4]:02X}'
        f'→#{new[2]:02X}{new[3]:02X}{new[4]:02X}'
        for old, new in zip(before, after)
        if old != new
    ]
    raise AssertionError(
        f'{label}: QPalette changed ({len(diffs)} roles): '
        + '; '.join(diffs[:12])
    )


def _qss_block(css: str, selector: str) -> str:
    """First `selector { ... }` body. Selector must include the objectName."""
    needle = selector + ' {'
    low = css.lower()
    i = low.find(needle.lower())
    assert i >= 0, f'missing scoped rule {selector}'
    j = css.find('}', i)
    assert j > i, selector
    return css[i:j + 1]


def _assert_scoped_idle_2px(css: str, pins: dict) -> None:
    """Exact 2 px idle border on Recheck AND the list, pinned hex."""
    control = f'border: 2px solid {pins["control"]}'
    recheck = _qss_block(css, _RECHECK_SELECTOR)
    listing = _qss_block(css, _LIST_SELECTOR)
    assert control.lower() in recheck.lower(), recheck
    assert control.lower() in listing.lower(), listing
    assert 'QPushButton {' not in css.replace(_RECHECK_SELECTOR, '')
    assert 'QListWidget {' not in css.replace(_LIST_SELECTOR, '')
    assert _RECHECK_SELECTOR in css
    assert _LIST_SELECTOR in css


def _column_hex(widget, x: int, *, y=None) -> str:
    """Median of a short vertical run at widget-local column ``x``."""
    from PyQt6.QtCore import QRect

    _flush(widget)
    image = widget.grab()
    assert not image.isNull()
    if y is None:
        y = max(_CORNER_INSET, widget.height() // 2)
    strip = QRect(int(x), int(y) - 4, 1, 8)
    return _median_hex(image, strip)


def _assert_two_px_border(widget, border: str, fill: str, *, label: str) -> None:
    """Columns 0 and 1 are the 2 px stroke; column 2 is fill. Not a substring."""
    c0 = _column_hex(widget, 0)
    c1 = _column_hex(widget, 1)
    c2 = _column_hex(widget, 2)
    _assert_hex(c0, border, label=f'{label} x0')
    _assert_hex(c1, border, label=f'{label} x1')
    _assert_hex(c2, fill, label=f'{label} x2')


def _image_fingerprint(widget) -> bytes:
    from PyQt6.QtCore import QBuffer, QByteArray
    from PyQt6.QtGui import QImageWriter

    _flush(widget)
    grabbed = widget.grab()
    assert not grabbed.isNull()
    buf = QByteArray()
    buffer = QBuffer(buf)
    writer = QImageWriter(buffer, b'PNG')
    assert writer.write(grabbed.toImage())
    return bytes(buf)


def _role(widget, role, group=None) -> str:
    pal = widget.palette()
    if group is None:
        return _hex(pal.color(role))
    return _hex(pal.color(group, role))


def _contents_rect(button):
    """QStyle push-button contents; used to stay off the label glyphs."""
    from PyQt6.QtWidgets import QStyle, QStyleOptionButton

    opt = QStyleOptionButton()
    opt.initFrom(button)
    opt.text = button.text()
    opt.rect = button.rect()
    return button.style().subElementRect(
        QStyle.SubElement.SE_PushButtonContents, opt, button)


def _recheck_samples(panel):
    """Border / fill / adjacent from a panel grab of Recheck.

    Border: 1 px-wide inner column of the 2 px left stroke, corners
    inset. Fill: pad patch left of ``SE_PushButtonContents`` and above
    the baseline. Adjacent: panel chrome 5 px left of the button.
    """
    from PyQt6.QtCore import QRect

    _flush(panel)
    image = panel.grab()
    assert not image.isNull()
    geom = panel._recheck.geometry()
    contents = _contents_rect(panel._recheck)
    contents.moveTopLeft(geom.topLeft() + contents.topLeft())
    border = QRect(
        geom.x() + 1, geom.y() + _CORNER_INSET,
        1, max(1, geom.height() - 2 * _CORNER_INSET),
    )
    fill_x = geom.x() + _BORDER_PX + 4
    fill_y = geom.y() + 4
    if contents.x() > fill_x + 4:
        fill_w = min(6, contents.x() - fill_x - 1)
    else:
        fill_w = 4
    fill = QRect(fill_x, fill_y, max(2, fill_w), 4)
    adjacent_x = max(0, geom.x() - 5)
    adjacent = QRect(
        adjacent_x, geom.y() + max(0, geom.height() // 2 - 4), 3, 8)
    return (
        _median_hex(image, border),
        _median_hex(image, fill),
        _median_hex(image, adjacent),
    )


def _list_border_samples(panel):
    """List frame border / interior / adjacent from a panel grab."""
    from PyQt6.QtCore import QRect

    _flush(panel)
    image = panel.grab()
    assert not image.isNull()
    geom = panel._list.geometry()
    border = QRect(
        geom.x() + 1, geom.y() + _CORNER_INSET,
        1, max(1, min(24, geom.height() - 2 * _CORNER_INSET)),
    )
    interior = QRect(
        geom.x() + 10, geom.y() + 4, 8, 4)
    adjacent_x = max(0, geom.x() - 5)
    adjacent = QRect(
        adjacent_x, geom.y() + 10, 3, 8)
    return (
        _median_hex(image, border),
        _median_hex(image, interior),
        _median_hex(image, adjacent),
    )


def _row_samples(panel, row: int):
    """Selected-row fill and left-edge stroke in panel coordinates."""
    from PyQt6.QtCore import QRect

    _flush(panel)
    image = panel.grab()
    assert not image.isNull()
    item = panel._list.item(row)
    assert item is not None
    local = panel._list.visualItemRect(item)
    top_left = panel._list.viewport().mapTo(panel, local.topLeft())
    geom = QRect(top_left, local.size())
    stroke = QRect(
        geom.x(), geom.y() + 2, _ROW_STROKE_PX, max(1, geom.height() - 4))
    fill = QRect(
        geom.x() + 12, geom.y() + 2, 10, max(1, geom.height() - 4))
    return _median_hex(image, stroke), _median_hex(image, fill)


def _leave_pointer(widget) -> None:
    from PyQt6.QtCore import QPoint, Qt
    from PyQt6.QtTest import QTest
    from PyQt6.QtWidgets import QApplication

    QTest.mouseMove(widget, QPoint(1, 1))
    widget.setAttribute(Qt.WidgetAttribute.WA_UnderMouse, False)
    app = QApplication.instance()
    if app is not None:
        app.processEvents()


def _hover_recheck(panel) -> None:
    from PyQt6.QtCore import QEvent, QPoint, QPointF, Qt
    from PyQt6.QtGui import QHoverEvent
    from PyQt6.QtTest import QTest
    from PyQt6.QtWidgets import QApplication

    button = panel._recheck
    button.setAttribute(Qt.WidgetAttribute.WA_Hover, True)
    button.setAttribute(Qt.WidgetAttribute.WA_UnderMouse, True)
    pos = QPoint(button.width() // 2, button.height() // 2)
    local = QPointF(pos)
    QApplication.sendEvent(
        button,
        QHoverEvent(QEvent.Type.HoverEnter, local, local, QPointF(-1, -1)),
    )
    QApplication.sendEvent(
        button,
        QHoverEvent(QEvent.Type.HoverMove, local, local, local),
    )
    QTest.mouseMove(button, pos)
    app = QApplication.instance()
    if app is not None:
        app.processEvents()


def _list_holds_focus(panel) -> bool:
    from PyQt6.QtWidgets import QApplication

    focused = QApplication.focusWidget()
    return (
        panel._list.hasFocus()
        or focused is panel._list
        or focused is panel._list.viewport()
    )


def _tab(qtbot, widget, *, back=False) -> None:
    """Send Tab/Backtab. Offscreen often keeps focusWidget() put; then
    walk the same chain Qt's Tab machinery uses (see product_bounds).
    """
    from PyQt6.QtCore import Qt
    from PyQt6.QtWidgets import QApplication

    widget.setFocus(Qt.FocusReason.TabFocusReason)
    app = QApplication.instance()
    if app is not None:
        app.processEvents()
    key = Qt.Key.Key_Backtab if back else Qt.Key.Key_Tab
    qtbot.keyClick(widget, key)
    if app is not None:
        app.processEvents()
        app.sendPostedEvents()
        app.processEvents()
    focused = QApplication.focusWidget()
    if focused is widget or focused is None:
        if back:
            widget.focusPreviousChild()
        else:
            widget.focusNextChild()
        if app is not None:
            app.processEvents()


def _arrow_down(qtbot, widget) -> None:
    from PyQt6.QtCore import Qt
    from PyQt6.QtWidgets import QApplication

    qtbot.keyClick(widget, Qt.Key.Key_Down)
    app = QApplication.instance()
    if app is not None:
        app.processEvents()
        app.sendPostedEvents()
        app.processEvents()


def _close_stray_drawing_check_panels(app) -> None:
    """Drop leftover panels so a later theme switch cannot leak first.

    qtbot cleanup is function-scoped and may leave ``deleteLater``
    widgets alive. Those still receive ``StyleChange`` and would paint
    a leak into QApplication before this test snapshots the baseline.
    """
    from kenforma.ui.drawing_check_panel import DrawingCheckPanel
    from kenforma.ui.qt_alive import qt_alive

    try:
        from PyQt6 import sip
    except ImportError:
        sip = None
    if app is None:
        return
    for widget in list(app.allWidgets()):
        if sip is not None:
            try:
                if sip.isdeleted(widget):
                    continue
            except RuntimeError:
                continue
        try:
            if not isinstance(widget, DrawingCheckPanel):
                continue
        except RuntimeError:
            continue
        if not qt_alive(widget):
            continue
        try:
            widget.hide()
            widget.close()
            widget.deleteLater()
        except RuntimeError:
            continue
    from PyQt6.QtCore import QEvent

    app.processEvents()
    app.sendPostedEvents()
    app.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    app.processEvents()


def _panel(qtbot, host=None):
    from kenforma.ui.drawing_check_panel import DrawingCheckPanel

    panel = DrawingCheckPanel(host)
    qtbot.addWidget(panel)
    panel.resize(400, 320)
    panel.show()
    if host is not None:
        host._drawing_check_panel = panel
    rows = _findings_rows() + [
        CheckRow(f'Finding {i}', f'item {i}') for i in range(6)
    ]
    panel.set_rows(rows)
    panel._list.setCurrentRow(0)
    _flush(panel)
    return panel


@pytest.fixture
def live_app(qtbot):
    from PyQt6.QtCore import QEvent
    from PyQt6.QtGui import QPalette
    from PyQt6.QtWidgets import QApplication

    app = _qapp()
    _close_stray_drawing_check_panels(app)
    previous = current_theme()
    previous_sheet = app.styleSheet()
    previous_palette = QPalette(app.palette())
    # Snapshot-as-found is for teardown. Reset to a pristine
    # reference so the leak-test baseline does not inherit whatever
    # earlier files left on the app palette.
    app.setPalette(app.style().standardPalette())
    app.processEvents()
    # Prime B then A after leftovers are gone so the stylesheet is
    # application_stylesheet(A) even when the session was already on A.
    # The leak test then snapshots without switching first.
    set_current_theme(PALETTE_B, settings=None)
    app.processEvents()
    set_current_theme(PALETTE_A, settings=None)
    app.processEvents()
    yield app
    _close_stray_drawing_check_panels(app)
    QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete.value)
    app.processEvents()
    set_current_theme(previous, settings=None)
    app.setStyleSheet(previous_sheet)
    app.setPalette(previous_palette)
    app.processEvents()


def test_live_app_palette_baseline_equals_standard_palette(live_app):
    """Leak-test baseline rows match the pristine reference after A priming."""
    app_rows = _palette_snapshot(live_app.palette())
    reference_rows = _palette_snapshot(live_app.style().standardPalette())
    _assert_palette_identical(
        app_rows,
        reference_rows,
        label='live_app baseline equals standardPalette after A priming',
    )


def test_recheck_and_list_focus_boundaries_both_palettes(qtbot, live_app):
    """Recheck unfocused/hover/focus and list selected vs keyboard-focus."""
    from PyQt6.QtGui import QPalette
    from PyQt6.QtWidgets import QApplication

    _prepare_table()
    panel = _panel(qtbot)
    assert panel._recheck.text() == RECHECK_LABEL
    assert panel._list.count() >= 2
    assert panel._list.isVisible()

    for theme in (PALETTE_A, PALETTE_B):
        set_current_theme(theme, settings=None)
        live_app.processEvents()
        _flush(panel)
        tokens = chrome_tokens(theme)
        name = theme.name
        pins = _PINNED[name]
        css = panel.styleSheet()
        css_l = css.lower()
        assert panel._recheck.objectName() == _RECHECK_OBJECT
        assert panel._list.objectName() == _LIST_OBJECT
        _assert_scoped_idle_2px(css, pins)
        assert pins['control'].lower() in css_l
        assert pins['focus'].lower() in css_l
        assert 'outline: none' in css_l
        assert 'border: none' not in css_l
        assert (
            f'::item:selected {{ background-color: {tokens["checked_bg"]}; '
            f'color: {tokens["checked_fg"]}; }}'
        ).lower() in css_l
        focus_recheck = _qss_block(css, f'{_RECHECK_SELECTOR}:focus')
        focus_list = _qss_block(css, f'{_LIST_SELECTOR}:focus')
        assert f'border: 2px solid {pins["focus"]}'.lower() in focus_recheck.lower()
        assert f'border: 2px solid {pins["focus"]}'.lower() in focus_list.lower()

        panel._list.setCurrentRow(0)
        _leave_pointer(panel._recheck)
        panel._recheck.setFocus()
        live_app.processEvents()
        _tab(qtbot, panel._recheck)
        assert _list_holds_focus(panel), QApplication.focusWidget()
        _arrow_down(qtbot, panel._list)
        assert panel._list.currentRow() == 1
        _shot(panel, f'{name}-list-focused')

        list_border, list_fill, list_adj = _list_border_samples(panel)
        row_stroke, row_fill = _row_samples(panel, 1)
        _assert_hex(list_border, pins['focus'], label=f'{name} list focus border')
        _assert_hex(list_fill, pins['fill'], label=f'{name} list focus fill')
        _assert_hex(list_adj, pins['adjacent'], label=f'{name} list focus adjacent')
        _assert_hex(row_stroke, pins['focus'], label=f'{name} row focus stroke')
        _assert_hex(row_fill, pins['selected'], label=f'{name} row focus fill')
        _assert_two_px_border(
            panel._list, pins['focus'], pins['fill'],
            label=f'{name} list focused 2px')
        focus_list_ratio = _assert_ratio(
            list_border, list_fill, label=f'{name} list focus/fill',
            minimum=_BOUNDARY_MIN)
        focus_list_adj = _assert_ratio(
            list_border, list_adj, label=f'{name} list focus/adjacent',
            minimum=_BOUNDARY_MIN)
        _assert_ratio(
            row_stroke, row_fill, label=f'{name} row focus stroke',
            minimum=_BOUNDARY_MIN)
        list_text = _role(panel._list, QPalette.ColorRole.Text)
        selected_text = _role(panel._list, QPalette.ColorRole.HighlightedText)
        _assert_ratio(
            list_text, list_fill, label=f'{name} list text',
            minimum=_TEXT_MIN)
        _assert_ratio(
            selected_text, row_fill, label=f'{name} selected text',
            minimum=_TEXT_MIN)
        _record(
            f'{name} list focused border={list_border} fill={list_fill} '
            f'adjacent={list_adj} border/fill={focus_list_ratio:.2f}:1 '
            f'border/adjacent={focus_list_adj:.2f}:1 '
            f'row_stroke={row_stroke} row_fill={row_fill}'
        )

        _tab(qtbot, panel._list, back=True)
        live_app.processEvents()
        focused = QApplication.focusWidget()
        assert focused is panel._recheck or panel._recheck.hasFocus(), focused
        assert panel._list.currentRow() == 1
        assert not _list_holds_focus(panel)
        _shot(panel, f'{name}-recheck-focused-selected-unfocused')

        rec_border, rec_fill, rec_adj = _recheck_samples(panel)
        _assert_hex(rec_border, pins['focus'], label=f'{name} Recheck focus border')
        _assert_hex(rec_fill, pins['fill'], label=f'{name} Recheck focus fill')
        _assert_hex(rec_adj, pins['adjacent'], label=f'{name} Recheck focus adjacent')
        _assert_two_px_border(
            panel._recheck, pins['focus'], pins['fill'],
            label=f'{name} Recheck focused 2px')
        rec_focus_fill = _assert_ratio(
            rec_border, rec_fill, label=f'{name} Recheck focus/fill',
            minimum=_BOUNDARY_MIN)
        rec_focus_adj = _assert_ratio(
            rec_border, rec_adj, label=f'{name} Recheck focus/adjacent',
            minimum=_BOUNDARY_MIN)
        rec_fg = _role(panel._recheck, QPalette.ColorRole.ButtonText)
        _assert_ratio(
            rec_fg, rec_fill, label=f'{name} Recheck focus text',
            minimum=_TEXT_MIN)
        unfocused_list_border, _, _ = _list_border_samples(panel)
        unfocused_stroke, unfocused_row = _row_samples(panel, 1)
        _assert_hex(
            unfocused_list_border, pins['control'],
            label=f'{name} list unfocused border')
        _assert_hex(
            unfocused_row, pins['selected'],
            label=f'{name} list unfocused selected fill')
        _assert_two_px_border(
            panel._list, pins['control'], pins['fill'],
            label=f'{name} list unfocused 2px')
        _assert_ratio(
            unfocused_list_border, list_fill,
            label=f'{name} list unfocused/fill', minimum=_BOUNDARY_MIN)
        assert unfocused_list_border != list_border, (
            f'{name}: list focus border {list_border} must differ from '
            f'unfocused {unfocused_list_border}'
        )
        assert unfocused_stroke != row_stroke or contrast_ratio(
            unfocused_stroke, unfocused_row) < _BOUNDARY_MIN, (
            f'{name}: unfocused selected row should not keep the focus stroke '
            f'({unfocused_stroke} vs focused {row_stroke})'
        )
        _record(
            f'{name} Recheck focused border={rec_border} fill={rec_fill} '
            f'adjacent={rec_adj} border/fill={rec_focus_fill:.2f}:1 '
            f'border/adjacent={rec_focus_adj:.2f}:1; '
            f'list unfocused border={unfocused_list_border} '
            f'selected_fill={unfocused_row} stroke={unfocused_stroke}'
        )

        _tab(qtbot, panel._recheck)
        _tab(qtbot, panel._list, back=True)
        _leave_pointer(panel._recheck)
        # Recheck focused from Backtab; now move focus to the list so
        # Recheck is sampled unfocused without setFocus on Recheck.
        _tab(qtbot, panel._recheck)
        assert _list_holds_focus(panel)
        _leave_pointer(panel._recheck)
        _shot(panel, f'{name}-recheck-unfocused')
        idle_border, idle_fill, idle_adj = _recheck_samples(panel)
        _assert_hex(idle_border, pins['control'], label=f'{name} Recheck idle border')
        _assert_hex(idle_fill, pins['fill'], label=f'{name} Recheck idle fill')
        _assert_hex(idle_adj, pins['adjacent'], label=f'{name} Recheck idle adjacent')
        _assert_two_px_border(
            panel._recheck, pins['control'], pins['fill'],
            label=f'{name} Recheck idle 2px')
        idle_fill_r = _assert_ratio(
            idle_border, idle_fill, label=f'{name} Recheck idle/fill',
            minimum=_BOUNDARY_MIN)
        idle_adj_r = _assert_ratio(
            idle_border, idle_adj, label=f'{name} Recheck idle/adjacent',
            minimum=_BOUNDARY_MIN)
        idle_fg = _role(panel._recheck, QPalette.ColorRole.ButtonText)
        _assert_ratio(
            idle_fg, idle_fill, label=f'{name} Recheck idle text',
            minimum=_TEXT_MIN)
        assert idle_border != rec_border, (
            f'{name}: Recheck focus {rec_border} must differ from '
            f'unfocused {idle_border}'
        )
        _record(
            f'{name} Recheck unfocused border={idle_border} fill={idle_fill} '
            f'adjacent={idle_adj} border/fill={idle_fill_r:.2f}:1 '
            f'border/adjacent={idle_adj_r:.2f}:1'
        )

        _hover_recheck(panel)
        _shot(panel, f'{name}-recheck-hover')
        hover_border, hover_fill, hover_adj = _recheck_samples(panel)
        hover_fill_r = _assert_ratio(
            hover_border, hover_fill, label=f'{name} Recheck hover/fill',
            minimum=_BOUNDARY_MIN)
        hover_adj_r = _assert_ratio(
            hover_border, hover_adj, label=f'{name} Recheck hover/adjacent',
            minimum=_BOUNDARY_MIN)
        hover_fg = _role(panel._recheck, QPalette.ColorRole.ButtonText)
        # Hover inverts the fill; palette ButtonText may still be the
        # idle ink, so score the QSS hover pair from sampled fill vs
        # the live hover foreground token (not a glyph sample).
        hover_fg_token = _hex(tokens['button_hover_fg'])
        _assert_ratio(
            hover_fg_token, hover_fill, label=f'{name} Recheck hover text',
            minimum=_TEXT_MIN)
        assert hover_fill != idle_fill, (
            f'{name}: Recheck hover fill {hover_fill} must differ from '
            f'idle {idle_fill}'
        )
        _record(
            f'{name} Recheck hover border={hover_border} fill={hover_fill} '
            f'adjacent={hover_adj} border/fill={hover_fill_r:.2f}:1 '
            f'border/adjacent={hover_adj_r:.2f}:1 '
            f'palette_ButtonText={hover_fg}'
        )
        _leave_pointer(panel._recheck)

        panel.setEnabled(False)
        _flush(panel)
        _shot(panel, f'{name}-disabled')
        assert not panel._recheck.isEnabled()
        dis_border, dis_fill, dis_adj = _recheck_samples(panel)
        dis_fg = _role(
            panel._recheck, QPalette.ColorRole.ButtonText,
            QPalette.ColorGroup.Disabled)
        _assert_ratio(
            dis_fg, dis_fill, label=f'{name} Recheck disabled text',
            minimum=_TEXT_MIN)
        _record(
            f'{name} Recheck disabled border={dis_border} fill={dis_fill} '
            f'adjacent={dis_adj} text={dis_fg}'
        )
        panel.setEnabled(True)
        _flush(panel)

    assert os.path.isfile(TABLE_PATH)


def test_space_and_return_still_activate(qtbot, live_app):
    """Keyboard activation is preserved: Space on Recheck, Return on a row."""
    from PyQt6.QtCore import Qt
    from PyQt6.QtTest import QTest

    jumped = []
    panel = _panel(qtbot)
    panel._jump = lambda row: jumped.append(row.kind_label)
    clicks = []
    panel._recheck.clicked.connect(lambda: clicks.append('recheck'))
    panel._list.setCurrentRow(0)
    panel._recheck.setFocus(Qt.FocusReason.TabFocusReason)
    live_app.processEvents()
    _tab(qtbot, panel._recheck)
    assert _list_holds_focus(panel)
    QTest.keyClick(panel._list, Qt.Key.Key_Return)
    live_app.processEvents()
    assert jumped, 'Return on the focused findings list must activate the row'
    _tab(qtbot, panel._list, back=True)
    assert panel._recheck.hasFocus()
    QTest.keyClick(panel._recheck, Qt.Key.Key_Space)
    live_app.processEvents()
    assert clicks, 'Space on focused Recheck must click'


def test_disabled_document_keeps_available_semantics(qtbot, live_app):
    from pathlib import Path as _Path

    host = _signal_host(path=_Path('part.kenforma'))
    panel = _panel(qtbot, host)
    update_check_drawing_enabled(host)
    assert not panel.isEnabled()
    assert not panel._recheck.isEnabled()
    assert not host._check_drawing_action.isEnabled()
    host._file_path = _Path('sheet.kendraw')
    update_check_drawing_enabled(host)
    assert panel.isEnabled()
    assert panel._recheck.isEnabled()
    assert host._check_drawing_action.isEnabled()
    assert host._check_drawing_action.toolTip() == ENABLED_TIP


def test_live_theme_updates_cues_without_recheck(qtbot, live_app, monkeypatch):
    """Same-instance A→B→A restyles Recheck/list cues; no rebuild."""
    import kenforma.drawing.commands as commands

    checks = []
    real_check = commands.check

    def spy_check(drawing):
        checks.append(drawing)
        return real_check(drawing)

    monkeypatch.setattr(commands, 'check', spy_check)
    from tests.test_ui_drawing_check_panel import (
        _drawing_with_unshown_dim_and_placeholder_revision,
    )
    drawing = _drawing_with_unshown_dim_and_placeholder_revision()
    host = _signal_host(drawing=drawing)
    panel = _panel(qtbot, host)
    update_check_drawing_enabled(host)
    panel.set_rows(
        [CheckRow(f'Finding {i}', f'item {i}') for i in range(24)]
    )
    panel._list.setCurrentRow(7)
    bar = panel._list.verticalScrollBar()
    bar.setValue(max(1, bar.maximum() // 2))
    live_app.processEvents()
    panel._recheck.setFocus()
    live_app.processEvents()
    _tab(qtbot, panel._recheck)
    assert _list_holds_focus(panel)
    _arrow_down(qtbot, panel._list)
    builds = {'count': 0}
    real_build = panel._build

    def spy_build():
        builds['count'] += 1
        return real_build()

    panel._build = spy_build
    receivers_before = host.receivers(host.document_changed)
    rec = _watch(panel)
    before = _snapshot(host, panel)
    css_a = panel.styleSheet()
    paint_a = dict(panel._live_paint)
    checks.clear()
    _shot(panel, 'aba-a')

    set_current_theme(PALETTE_B, settings=None)
    live_app.processEvents()
    _flush(panel)
    css_b = panel.styleSheet()
    assert css_b != css_a
    assert panel._live_paint != paint_a
    b_pins = _PINNED[PALETTE_B.name]
    a_pins = _PINNED[PALETTE_A.name]
    assert b_pins['focus'].lower() in css_b.lower()
    assert b_pins['control'].lower() in css_b.lower()
    _assert_scoped_idle_2px(css_b, b_pins)
    _shot(panel, 'aba-b')
    list_border_b, _, _ = _list_border_samples(panel)
    _assert_hex(list_border_b, b_pins['focus'], label='A→B list focus border')

    set_current_theme(PALETTE_A, settings=None)
    live_app.processEvents()
    _flush(panel)
    after = _snapshot(host, panel)
    assert after == before
    assert rec['recheck'] == 0
    assert rec['observe'] == 0
    assert builds['count'] == 0
    assert checks == []
    assert host.receivers(host.document_changed) == receivers_before
    assert panel._live_paint == paint_a
    assert host._editor.text() == SOURCE
    assert getattr(host, BASIS_ATTR, None) == before['basis']
    assert getattr(host, _BASIS_TOKEN_ATTR, None) == before['basis_token']
    assert getattr(host, _SEEN_TOKEN_ATTR, None) == before['seen']
    assert check_generation(host) == before['generation']
    assert _list_holds_focus(panel)
    list_border_a, _, _ = _list_border_samples(panel)
    _assert_hex(list_border_a, a_pins['focus'], label='A→B→A list focus border')
    assert list_border_a != list_border_b
    _assert_scoped_idle_2px(panel.styleSheet(), a_pins)
    _shot(panel, 'aba-a-return')
    _record(
        f'A→B→A list focus border A={list_border_a} B={list_border_b}; '
        f'recheck={rec["recheck"]} observe={rec["observe"]} '
        f'build={builds["count"]} checks={len(checks)}'
    )
    assert os.path.isfile(TABLE_PATH)


def test_drawing_check_chrome_does_not_leak_to_app_or_sibling(qtbot, live_app):
    """HIGH 1: panel QSS/palette must not land on the app or a sibling.

    Snapshot application stylesheet bytes and every Active/Inactive/
    Disabled QPalette role before this test's panel exists, after
    leftover panels from earlier tests are destroyed. A sibling
    QPushButton and QListWidget live in the same window, outside the
    panel, at a fixed geometry. Both the app and those siblings must
    be identical after construction and after A→B→A. An unrelated
    QPushButton / QListWidget *inside* the panel must not pick up
    grid_major (unscoped-selector mutant). Generic palette equality
    must catch any role change; there is no colour-literal Highlight
    pin.
    """
    from PyQt6.QtGui import QPalette
    from PyQt6.QtWidgets import QApplication, QListWidget, QPushButton, QWidget
    from kenforma.ui.drawing_check_panel import DrawingCheckPanel

    _prepare_table()
    app = QApplication.instance()
    previous_sheet = app.styleSheet()
    previous_palette = QPalette(app.palette())
    host = None
    try:
        _close_stray_drawing_check_panels(app)
        sheet_before = app.styleSheet()
        app_pal_before = _palette_snapshot(app.palette())

        host = QWidget()
        host.setObjectName('drawingCheckContrastHost')
        host.resize(640, 340)
        sib_btn = QPushButton('witness-button', host)
        sib_btn.setObjectName('drawingCheckWitnessButton')
        sib_btn.setGeometry(420, 8, 200, 32)
        sib_list = QListWidget(host)
        sib_list.setObjectName('drawingCheckWitnessList')
        sib_list.setGeometry(420, 48, 200, 240)
        sib_list.addItem('outside row')
        qtbot.addWidget(host)
        host.show()
        _flush(host)

        sib_btn_pal_before = _palette_snapshot(sib_btn.palette())
        sib_list_pal_before = _palette_snapshot(sib_list.palette())
        sib_btn_sheet = sib_btn.styleSheet()
        sib_list_sheet = sib_list.styleSheet()
        sib_btn_fp = _image_fingerprint(sib_btn)
        sib_list_fp = _image_fingerprint(sib_list)
        sib_btn_x0 = _column_hex(sib_btn, 0)
        sib_list_x0 = _column_hex(sib_list, 0)
        assert sib_btn_sheet == ''
        assert sib_list_sheet == ''

        panel = DrawingCheckPanel()
        panel.setParent(host)
        panel.setGeometry(8, 8, 400, 320)
        panel.show()
        panel.set_rows(_findings_rows() + [
            CheckRow(f'Finding {i}', f'item {i}') for i in range(6)
        ])
        panel._list.setCurrentRow(0)
        _flush(host)

        inner_btn = QPushButton('inner', panel)
        inner_btn.setObjectName('drawingCheckInnerButton')
        inner_btn.setGeometry(12, 292, 88, 24)
        inner_list = QListWidget(panel)
        inner_list.setObjectName('drawingCheckInnerList')
        inner_list.setGeometry(108, 292, 88, 24)
        inner_list.addItem('inner')
        inner_btn.show()
        inner_list.show()
        _flush(host)

        assert app.styleSheet() == sheet_before
        _assert_palette_identical(
            app_pal_before, _palette_snapshot(app.palette()),
            label='app palette after panel')
        _assert_palette_identical(
            sib_btn_pal_before, _palette_snapshot(sib_btn.palette()),
            label='sibling button palette after panel')
        _assert_palette_identical(
            sib_list_pal_before, _palette_snapshot(sib_list.palette()),
            label='sibling list palette after panel')
        assert sib_btn.styleSheet() == sib_btn_sheet == ''
        assert sib_list.styleSheet() == sib_list_sheet == ''
        assert _image_fingerprint(sib_btn) == sib_btn_fp
        assert _image_fingerprint(sib_list) == sib_list_fp
        assert _column_hex(sib_btn, 0) == sib_btn_x0
        assert _column_hex(sib_list, 0) == sib_list_x0

        a_pins = _PINNED[PALETTE_A.name]
        css = panel.styleSheet()
        _assert_scoped_idle_2px(css, a_pins)
        _assert_two_px_border(
            panel._recheck, a_pins['control'], a_pins['fill'],
            label='leak-test Recheck idle 2px')
        _assert_two_px_border(
            panel._list, a_pins['control'], a_pins['fill'],
            label='leak-test list idle 2px')
        inner_btn_x0 = _column_hex(inner_btn, 0)
        inner_list_x0 = _column_hex(inner_list, 0)
        assert inner_btn_x0.upper() != a_pins['control'].upper(), inner_btn_x0
        assert inner_btn_x0.upper() != a_pins['focus'].upper(), inner_btn_x0
        assert inner_list_x0.upper() != a_pins['control'].upper(), inner_list_x0
        assert inner_list_x0.upper() != a_pins['focus'].upper(), inner_list_x0

        set_current_theme(PALETTE_B, settings=None)
        live_app.processEvents()
        _flush(host)
        b_pins = _PINNED[PALETTE_B.name]
        _assert_scoped_idle_2px(panel.styleSheet(), b_pins)
        assert _column_hex(inner_btn, 0).upper() != b_pins['control'].upper()
        assert _column_hex(inner_list, 0).upper() != b_pins['control'].upper()
        set_current_theme(PALETTE_A, settings=None)
        live_app.processEvents()
        _flush(host)

        assert app.styleSheet() == sheet_before
        _assert_palette_identical(
            app_pal_before, _palette_snapshot(app.palette()),
            label='app palette after A→B→A')
        _assert_palette_identical(
            sib_btn_pal_before, _palette_snapshot(sib_btn.palette()),
            label='sibling button palette after A→B→A')
        _assert_palette_identical(
            sib_list_pal_before, _palette_snapshot(sib_list.palette()),
            label='sibling list palette after A→B→A')
        assert sib_btn.styleSheet() == ''
        assert sib_list.styleSheet() == ''
        assert _image_fingerprint(sib_btn) == sib_btn_fp
        assert _image_fingerprint(sib_list) == sib_list_fp
        assert _column_hex(sib_btn, 0) == sib_btn_x0
        assert _column_hex(sib_list, 0) == sib_list_x0
        _assert_scoped_idle_2px(panel.styleSheet(), a_pins)
        _shot(host, 'no-leak-same-window')
        _record(
            'no-leak same-window: app stylesheet and palette identical '
            'after build and A→B→A; sibling button/list pixels unchanged; '
            f'inner button x0={inner_btn_x0} inner list x0={inner_list_x0}'
        )
    finally:
        set_current_theme(PALETTE_A, settings=None)
        app.setStyleSheet(previous_sheet)
        app.setPalette(previous_palette)
        if host is not None:
            try:
                host.close()
            except RuntimeError:
                pass

