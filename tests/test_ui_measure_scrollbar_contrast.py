"""
tests/test_ui_measure_scrollbar_contrast.py
==========================================
Measure overflow scrollbar thumb/track and keyboard-focus contrast.

A real Measure panel is painted through the application stylesheet
and ``set_current_theme`` (the same path the rest of the UI uses).
Thumb and track colours are sampled from ``QWidget.grab()`` interiors
of ``QStyle`` subcontrol rects, then scored with WCAG contrast — not
from QSS string constants alone.

Limits (not a native certification)
-----------------------------------
``QT_QPA_PLATFORM=offscreen`` is a 2-D Qt paint. It is not a GPU
compositor, not libEGL display focus, and not the host OS scrollbar.
#3851's UXC note that native horizontal colours / platform focus rings
cannot be assigned RGB from source alone still holds for *native*
widgets; this panel paints a local Kenforma QSS override so offscreen
pixels can be sampled. UXC disposition: pending independent inspection
of the PNGs under ``/tmp/batch-j-measure-contrast-*.png``. This file
does not claim UXC acceptance.

Review-attributed inherited pair (not a new rendered repro): A normal
thumb ``#1A2C4A`` on ``#081022`` is 1.36:1; B ``#45193C`` on
``#2C001E`` is below 3:1. Hover of that inherited treatment is also
below 3:1. Actual palettes are ``futuristic_blue`` and
``ubuntu_purple``.
"""

from __future__ import annotations

import os
import statistics

import pytest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from ._qt import require_qt  # noqa: E402

require_qt()

from PyQt6.QtCore import QEvent, QPoint, QPointF, QRect, Qt  # noqa: E402
from PyQt6.QtGui import QColor, QHoverEvent, QPalette        # noqa: E402
from PyQt6.QtTest import QTest                               # noqa: E402
from PyQt6.QtWidgets import (                                # noqa: E402
    QApplication, QListWidget, QScrollArea, QScrollBar, QStyle,
    QStyleOptionSlider, QTextEdit, QWidget,
)

from kenforma.ui.app import application_stylesheet           # noqa: E402
from kenforma.ui.measure_tool import MeasureTool             # noqa: E402
from kenforma.ui.theme import (                              # noqa: E402
    PALETTE_A, PALETTE_B, contrast_ratio, current_theme, set_current_theme,
)
from kenforma.units import UnitSystem                        # noqa: E402

from tests.test_ui_product_bounds import (                   # noqa: E402
    LONG_SIGNED_BOUNDS, _assert_bounds, _box, _flush, _named_labels, _panel,
    _readout_scroll, _tab_destination, _teardown,
)


_SHOT_PREFIX = '/tmp/batch-j-measure-contrast'
_SCOPE_SHOT_PREFIX = '/tmp/batch-l-measure-scope'
_TABLE_PATH = '/tmp/batch-j-measure-contrast-table.txt'
_TABLE_ROWS: list[str] = []
_CONTRAST_MIN = 3.0

# Decision 5 exact pins. Independent literals — not recomputed from
# kenforma.ui.measure_tool._measure_overflow_colors / _MEASURE_FOCUS_RING_PX
# or from Theme.grid_major / mix_hex at test time.
_SCROLL_OBJECT_NAME = 'measureReadoutScroll'
_SCROLL_SCOPED_SELECTOR = 'QScrollArea#measureReadoutScroll'
_SCROLL_VBAR_OBJECT_NAME = 'measureReadoutVBar'
_SCROLL_HBAR_OBJECT_NAME = 'measureReadoutHBar'
# Literal rule heads from the readout stylesheet. Not derived from
# kenforma.ui.measure_tool._measure_readout_scroll_qss.
_EXPECTED_SCROLL_SELECTORS = [
    'QScrollArea#measureReadoutScroll',
    'QScrollBar#measureReadoutVBar:vertical',
    'QScrollBar#measureReadoutVBar::handle:vertical',
    'QScrollBar#measureReadoutVBar::handle:vertical:hover',
    'QScrollBar#measureReadoutVBar::handle:vertical:pressed',
    'QScrollBar#measureReadoutVBar::handle:vertical:disabled',
    'QScrollBar#measureReadoutVBar::add-line:vertical,\n'
    'QScrollBar#measureReadoutVBar::sub-line:vertical',
    'QScrollBar#measureReadoutVBar::add-page:vertical,\n'
    'QScrollBar#measureReadoutVBar::sub-page:vertical',
    'QScrollBar#measureReadoutHBar:horizontal',
    'QScrollBar#measureReadoutHBar::handle:horizontal',
    'QScrollBar#measureReadoutHBar::handle:horizontal:hover',
    'QScrollBar#measureReadoutHBar::handle:horizontal:pressed',
    'QScrollBar#measureReadoutHBar::handle:horizontal:disabled',
    'QScrollBar#measureReadoutHBar::add-line:horizontal,\n'
    'QScrollBar#measureReadoutHBar::sub-line:horizontal',
    'QScrollBar#measureReadoutHBar::add-page:horizontal,\n'
    'QScrollBar#measureReadoutHBar::sub-page:horizontal',
    'QScrollBar#measureReadoutVBar:disabled,\n'
    'QScrollBar#measureReadoutHBar:disabled',
]
_FOCUS_RING_PX = 2
_PINNED = {
    'futuristic_blue': {
        'track': '#081022',
        'thumb': '#52719C',
        'thumb_hover': '#8EA4C2',
        'thumb_pressed': '#738DB1',
        'focus': '#3FA9FF',
        'adjacent': '#0E1A30',
        # App-wide chrome after Batch L2 #1. Same Measure-proven tokens
        # as thumb/track; kept as a separate witness so a Measure-only
        # mutation still has an app-style pin to miss.
        'app_thumb': '#52719C',
        'app_track': '#081022',
    },
    'ubuntu_purple': {
        'track': '#2C001E',
        'thumb': '#8C5C82',
        'thumb_hover': '#BA9DB4',
        'thumb_pressed': '#A5809E',
        'focus': '#E95420',
        'adjacent': '#300A24',
        'app_thumb': '#8C5C82',
        'app_track': '#2C001E',
    },
}
# Review-attributed inherited pair (UXC on #3851). Not a new repro.
_REVIEW_INHERITED = {
    PALETTE_A.name: ('#1A2C4A', '#081022', 1.36),
    PALETTE_B.name: ('#45193C', '#2C001E', None),
}


def _semantic_snapshot(part):
    return (
        list(part._undo_stack),
        list(part._redo_stack),
        tuple((node.name, node.kind) for node in part.features),
        tuple(part.bbox_si()),
        part.n_features,
        getattr(part, '_face_registry_dirty', None),
        getattr(part, '_undo_group_dirty', None),
    )


def _ui_snapshot(tool):
    scroll = _readout_scroll(tool)
    selected = tuple(
        label.selectedText()
        for label in _named_labels(tool, 'measureReadoutValue')
    )
    focused = QApplication.focusWidget()
    return (
        tool.readout,
        tool.readout_label.text(),
        selected,
        scroll.horizontalScrollBar().value(),
        scroll.verticalScrollBar().value(),
        focused is scroll or focused is scroll.viewport(),
        tool.copy_button.isEnabled(),
    )


def _record(line: str) -> None:
    _TABLE_ROWS.append(line)
    os.makedirs('/tmp', exist_ok=True)
    with open(_TABLE_PATH, 'w', encoding='utf-8') as handle:
        handle.write('\n'.join(_TABLE_ROWS) + '\n')


def _shot(widget, name: str) -> str:
    _flush(widget)
    path = f'{_SHOT_PREFIX}-{name}.png'
    grabbed = widget.grab()
    assert not grabbed.isNull()
    assert grabbed.save(path), path
    assert os.path.isfile(path) and os.path.getsize(path) > 0
    return path


def _scope_shot(widget, name: str) -> str:
    _flush(widget)
    path = f'{_SCOPE_SHOT_PREFIX}-{name}.png'
    grabbed = widget.grab()
    assert not grabbed.isNull()
    assert grabbed.save(path), path
    assert os.path.isfile(path) and os.path.getsize(path) > 0
    return path


def _qss_rule_heads(qss: str) -> list[str]:
    """Selector text of each rule: split before '{', then strip."""
    heads = []
    for chunk in qss.split('}'):
        if '{' not in chunk:
            continue
        head = chunk.split('{', 1)[0].strip()
        if head:
            heads.append(head)
    return heads


def _apply_theme(theme) -> None:
    set_current_theme(theme, settings=None)
    app = QApplication.instance()
    if app is not None:
        app.setStyleSheet(application_stylesheet(theme))
    app.processEvents()


def _hex(color) -> str:
    return f'#{color.red():02X}{color.green():02X}{color.blue():02X}'


def _median_hex(image, rect: QRect) -> str:
    """Median RGB of an interior patch. Skips empty / clipped rects."""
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


def _interior(rect: QRect, inset: int) -> QRect:
    inner = rect.adjusted(inset, inset, -inset, -inset)
    if inner.width() >= 1 and inner.height() >= 1:
        return inner
    return QRect(rect.center().x(), rect.center().y(), 1, 1)


def _bar_subcontrols(bar):
    """QStyle slider/groove rects without ``initStyleOption`` (C++-owned bars)."""
    opt = QStyleOptionSlider()
    opt.initFrom(bar)
    opt.orientation = bar.orientation()
    opt.minimum = bar.minimum()
    opt.maximum = bar.maximum()
    opt.sliderPosition = bar.sliderPosition()
    opt.sliderValue = bar.value()
    opt.singleStep = bar.singleStep()
    opt.pageStep = bar.pageStep()
    opt.upsideDown = bar.invertedAppearance()
    opt.rect = bar.rect()
    if bar.orientation() == Qt.Orientation.Horizontal:
        opt.state |= QStyle.StateFlag.State_Horizontal
    style = bar.style()
    groove = style.subControlRect(
        QStyle.ComplexControl.CC_ScrollBar,
        opt,
        QStyle.SubControl.SC_ScrollBarGroove,
        bar,
    )
    slider = style.subControlRect(
        QStyle.ComplexControl.CC_ScrollBar,
        opt,
        QStyle.SubControl.SC_ScrollBarSlider,
        bar,
    )
    return groove, slider


def _track_sample_rect(groove: QRect, slider: QRect, *, vertical: bool) -> QRect:
    if vertical:
        above = QRect(
            groove.x(), groove.y(),
            groove.width(), max(0, slider.y() - groove.y()),
        )
        below = QRect(
            groove.x(), slider.bottom() + 1,
            groove.width(), max(0, groove.bottom() - slider.bottom()),
        )
        region = above if above.height() >= below.height() else below
    else:
        left = QRect(
            groove.x(), groove.y(),
            max(0, slider.x() - groove.x()), groove.height(),
        )
        right = QRect(
            slider.right() + 1, groove.y(),
            max(0, groove.right() - slider.right()), groove.height(),
        )
        region = left if left.width() >= right.width() else right
    assert region.width() >= 2 and region.height() >= 2, (
        f'track sample too small: groove={groove} slider={slider} '
        f'region={region} vertical={vertical}'
    )
    return region


def _sample_bar(bar, *, vertical: bool) -> tuple[str, str, QRect, QRect]:
    _flush(bar)
    image = bar.grab()
    assert not image.isNull()
    groove, slider = _bar_subcontrols(bar)
    assert slider.width() > 0 and slider.height() > 0, slider
    assert groove.width() > 0 and groove.height() > 0, groove
    thumb = _median_hex(image, _interior(slider, 2))
    track = _median_hex(image, _interior(_track_sample_rect(
        groove, slider, vertical=vertical,
    ), 1))
    return thumb, track, groove, slider


def _leave_pointer(widget) -> None:
    QTest.mouseMove(widget, QPoint(1, 1))
    widget.setAttribute(Qt.WidgetAttribute.WA_UnderMouse, False)
    app = QApplication.instance()
    if app is not None:
        app.processEvents()


def _hover_bar(bar, pos: QPoint) -> None:
    bar.setAttribute(Qt.WidgetAttribute.WA_Hover, True)
    bar.setAttribute(Qt.WidgetAttribute.WA_UnderMouse, True)
    local = QPointF(pos)
    QApplication.sendEvent(
        bar,
        QHoverEvent(QEvent.Type.HoverEnter, local, local, QPointF(-1, -1)),
    )
    QApplication.sendEvent(
        bar,
        QHoverEvent(QEvent.Type.HoverMove, local, local, local),
    )
    QTest.mouseMove(bar, pos)
    app = QApplication.instance()
    if app is not None:
        app.processEvents()


def _witness_scroll(qtbot) -> QScrollArea:
    scroll = QScrollArea()
    scroll.setObjectName('nonMeasureWitnessScroll')
    inner = QWidget()
    inner.setMinimumSize(640, 640)
    scroll.setWidget(inner)
    scroll.setWidgetResizable(False)
    scroll.resize(140, 140)
    qtbot.addWidget(scroll)
    scroll.show()
    _flush(scroll)
    return scroll


def _overflow_tool(qtbot, part):
    tool = _panel(qtbot, part)
    qtbot.mouseClick(tool.part_button, Qt.MouseButton.LeftButton)
    tool.resize(240, 150)
    _flush(tool)
    scroll = _readout_scroll(tool)
    assert scroll is not None
    assert scroll.horizontalScrollBar().maximum() > 0
    assert scroll.verticalScrollBar().maximum() > 0
    return tool, scroll


def _assert_ratio(fg: str, bg: str, *, label: str, minimum: float = _CONTRAST_MIN) -> float:
    ratio = contrast_ratio(fg, bg)
    assert ratio >= minimum, (
        f'{label}: sampled {fg} on {bg} is {ratio:.2f}:1 (need ≥{minimum}:1)'
    )
    return ratio


def _assert_hex(actual: str, expected: str, *, label: str) -> None:
    assert actual.upper() == expected.upper(), (
        f'{label}: sampled {actual} != pinned {expected}'
    )


def _palette_groups():
    return (
        QPalette.ColorGroup.Active,
        QPalette.ColorGroup.Inactive,
        QPalette.ColorGroup.Disabled,
    )


def _palette_roles():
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


def _focus_ring_rects(scroll_geom: QRect) -> tuple:
    """2 px strips just outside the readout scroll. Width is a test literal."""
    width = _FOCUS_RING_PX
    g = scroll_geom
    return (
        QRect(g.x() - width, g.y() - width, g.width() + 2 * width, width),
        QRect(g.x() - width, g.y() + g.height(), g.width() + 2 * width, width),
        QRect(g.x() - width, g.y(), width, g.height()),
        QRect(g.x() + g.width(), g.y(), width, g.height()),
    )


def _sample_focus_ring(tool, scroll) -> tuple[str, str]:
    """Median hex of the 2 px left ring strip and the panel pixel outside it."""
    _flush(tool)
    image = tool.grab()
    assert not image.isNull()
    _top, _bottom, left, _right = _focus_ring_rects(scroll.geometry())
    assert left.width() == _FOCUS_RING_PX == 2
    ring = _median_hex(image, _interior(left, 0).adjusted(0, 6, 0, -6))
    adjacent = QRect(left.x() - 2, left.y() + 8, 2, 8)
    if adjacent.x() < 0:
        adjacent.moveLeft(0)
    return ring, _median_hex(image, adjacent)


def _assert_scoped_measure_qss(scroll, pins: dict) -> None:
    qss = scroll.styleSheet()
    assert scroll.objectName() == _SCROLL_OBJECT_NAME
    assert scroll.verticalScrollBar().objectName() == _SCROLL_VBAR_OBJECT_NAME
    assert scroll.horizontalScrollBar().objectName() == _SCROLL_HBAR_OBJECT_NAME
    assert _qss_rule_heads(qss) == _EXPECTED_SCROLL_SELECTORS
    assert 'QScrollBar#measureReadoutVBar::handle:vertical:hover' in qss
    assert 'QScrollBar#measureReadoutVBar::handle:vertical:pressed' in qss
    assert 'QScrollBar#measureReadoutHBar::handle:horizontal:hover' in qss
    assert 'QScrollBar#measureReadoutHBar::handle:horizontal:pressed' in qss
    assert f'background-color: {pins["track"]}' in qss
    assert f'background-color: {pins["thumb"]}' in qss
    assert f'background-color: {pins["thumb_hover"]}' in qss
    assert f'background-color: {pins["thumb_pressed"]}' in qss


def _switch_theme(theme) -> None:
    """Normal theme path only. Does not rewrite the app sheet afterwards."""
    set_current_theme(theme, settings=None)
    app = QApplication.instance()
    if app is not None:
        app.processEvents()


def _make_witness(parent=None) -> QScrollArea:
    scroll = QScrollArea(parent)
    scroll.setObjectName('nonMeasureWitnessScroll')
    inner = QWidget()
    inner.setMinimumSize(640, 640)
    scroll.setWidget(inner)
    scroll.setWidgetResizable(False)
    return scroll


def _close_leftover_measure_widgets() -> None:
    """Destroy Measure panels left by earlier tests in this QApplication."""
    app = QApplication.instance()
    if app is None:
        return
    leftovers = [
        widget for widget in app.allWidgets()
        if isinstance(widget, MeasureTool)
    ]
    for widget in leftovers:
        try:
            widget.close()
        except RuntimeError:
            pass
        try:
            widget.setParent(None)
            widget.deleteLater()
        except RuntimeError:
            pass
    app.processEvents()


def _reset_app_palette(app) -> None:
    app.setPalette(app.style().standardPalette())
    app.processEvents()


def _prepare_table_header() -> None:
    if _TABLE_ROWS:
        return
    _record('Measure overflow contrast samples (offscreen Qt paint)')
    _record('UXC disposition: pending independent inspection; not UXC-accepted')
    _record(
        'Platform: QT_QPA_PLATFORM=offscreen; not native scrollbar certification'
    )
    for name, (thumb, track, ratio) in _REVIEW_INHERITED.items():
        shown = f'{ratio:.2f}:1' if ratio is not None else 'below 3:1'
        _record(
            f'Review-attributed inherited {name}: {thumb} on {track} is {shown}'
        )


@pytest.mark.xdist_group('real_display_focus')
def test_overflow_thumb_track_focus_both_palettes(qtbot):
    _prepare_table_header()
    part = _box(20.0, 30.0, 40.0, ox=-12345.0, oy=-6789.0)
    before = _semantic_snapshot(part)
    app = QApplication.instance()
    previous_sheet = app.styleSheet() if app is not None else ''
    previous_palette = QPalette(app.palette()) if app is not None else None
    previous_theme = current_theme()
    tool = None
    witness = None
    try:
        _apply_theme(PALETTE_A)
        witness = _witness_scroll(qtbot)
        witness_sheet_before = witness.styleSheet()
        tool, scroll = _overflow_tool(qtbot, part)
        _assert_bounds(tool.readout, LONG_SIGNED_BOUNDS)
        assert app.styleSheet() == application_stylesheet(PALETTE_A)
        assert _SCROLL_SCOPED_SELECTOR not in (app.styleSheet() or '')
        _assert_scoped_measure_qss(scroll, _PINNED[PALETTE_A.name])
        assert witness.styleSheet() == witness_sheet_before == ''

        values = _named_labels(tool, 'measureReadoutValue')
        assert values
        values[0].setSelection(0, min(4, len(values[0].text())))
        held_selection = values[0].selectedText()
        assert held_selection

        for theme in (PALETTE_A, PALETTE_B):
            _apply_theme(theme)
            _flush(tool)
            assert current_theme().name == theme.name
            pins = _PINNED[theme.name]
            _assert_scoped_measure_qss(scroll, pins)
            _shot(tool, f'{theme.name}-overflow')
            _leave_pointer(tool)
            _shot(tool, f'{theme.name}-normal')

            for axis, bar in (
                ('v', scroll.verticalScrollBar()),
                ('h', scroll.horizontalScrollBar()),
            ):
                vertical = axis == 'v'
                _leave_pointer(bar)
                thumb, track, groove, slider = _sample_bar(
                    bar, vertical=vertical)
                _assert_hex(thumb, pins['thumb'], label=f'{theme.name} {axis} thumb')
                _assert_hex(track, pins['track'], label=f'{theme.name} {axis} track')
                ratio = _assert_ratio(
                    thumb, track, label=f'{theme.name} {axis} normal')
                _record(
                    f'{theme.name} {axis} normal sampled thumb={thumb} '
                    f'track={track} ratio={ratio:.2f}:1 '
                    f'(pinned {pins["thumb"]} / {pins["track"]})'
                )
                _shot(bar, f'{theme.name}-normal-{axis}')

                pos = slider.center()
                _hover_bar(bar, pos)
                hover_thumb, hover_track, _, _ = _sample_bar(
                    bar, vertical=vertical)
                _assert_hex(
                    hover_thumb, pins['thumb_hover'],
                    label=f'{theme.name} {axis} hover thumb')
                _assert_hex(
                    hover_track, pins['track'],
                    label=f'{theme.name} {axis} hover track')
                hover_ratio = _assert_ratio(
                    hover_thumb, hover_track,
                    label=f'{theme.name} {axis} hover')
                _record(
                    f'{theme.name} {axis} hover sampled thumb={hover_thumb} '
                    f'track={hover_track} ratio={hover_ratio:.2f}:1 '
                    f'(pinned {pins["thumb_hover"]} / {pins["track"]})'
                )
                _shot(bar, f'{theme.name}-hover-{axis}')
                if axis == 'v':
                    _shot(tool, f'{theme.name}-hover')
                _leave_pointer(bar)

                QTest.mousePress(
                    bar, Qt.MouseButton.LeftButton, pos=pos)
                _flush(bar)
                press_thumb, press_track, _, _ = _sample_bar(
                    bar, vertical=vertical)
                _assert_hex(
                    press_thumb, pins['thumb_pressed'],
                    label=f'{theme.name} {axis} pressed thumb')
                _assert_hex(
                    press_track, pins['track'],
                    label=f'{theme.name} {axis} pressed track')
                press_ratio = _assert_ratio(
                    press_thumb, press_track,
                    label=f'{theme.name} {axis} pressed')
                _record(
                    f'{theme.name} {axis} pressed sampled thumb={press_thumb} '
                    f'track={press_track} ratio={press_ratio:.2f}:1 '
                    f'(pinned {pins["thumb_pressed"]} / {pins["track"]})'
                )
                _shot(bar, f'{theme.name}-pressed-{axis}')
                if axis == 'v':
                    _shot(tool, f'{theme.name}-pressed')
                QTest.mouseRelease(
                    bar, Qt.MouseButton.LeftButton, pos=pos)
                _leave_pointer(bar)
                del groove

            scroll.setFocus(Qt.FocusReason.TabFocusReason)
            _flush(tool)
            assert scroll.hasFocus() or scroll.viewport().hasFocus()
            focus_hex, adj_hex = _sample_focus_ring(tool, scroll)
            _assert_hex(
                focus_hex, pins['focus'], label=f'{theme.name} focus ring')
            _assert_hex(
                adj_hex, pins['adjacent'], label=f'{theme.name} focus adjacent')
            focus_ratio = _assert_ratio(
                focus_hex, adj_hex, label=f'{theme.name} focus/adjacent')
            _record(
                f'{theme.name} focus sampled ring={focus_hex} '
                f'adjacent={adj_hex} ratio={focus_ratio:.2f}:1 '
                f'(pinned {pins["focus"]} / {pins["adjacent"]}; '
                f'ring_px={_FOCUS_RING_PX})'
            )
            _shot(tool, f'{theme.name}-focus')
            assert values[0].selectedText() == held_selection

        w_bar = witness.verticalScrollBar()
        w_thumb, w_track, _, _ = _sample_bar(w_bar, vertical=True)
        m_thumb, m_track, _, _ = _sample_bar(
            scroll.verticalScrollBar(), vertical=True)
        b_pins = _PINNED[PALETTE_B.name]
        _assert_hex(w_thumb, b_pins['app_thumb'], label='witness thumb')
        _assert_hex(w_track, b_pins['app_track'], label='witness track')
        _assert_hex(m_thumb, b_pins['thumb'], label='measure thumb after B')
        assert witness.styleSheet() == ''
        assert w_bar.objectName() == ''
        assert w_bar.styleSheet() == ''
        assert scroll.verticalScrollBar().objectName() == _SCROLL_VBAR_OBJECT_NAME
        assert _SCROLL_SCOPED_SELECTOR not in (app.styleSheet() or '')
        # Colours now match by design (app chrome uses the same tokens).
        # Leak detection is objectName / local QSS / app-sheet isolation.
        _record(
            f'witness non-Measure vbar sampled thumb={w_thumb} '
            f'track={w_track} ratio={contrast_ratio(w_thumb, w_track):.2f}:1 '
            f'(must not match Measure {m_thumb} / {m_track})'
        )
        _shot(witness, 'witness-non-measure')
        qtbot.mouseClick(tool.copy_button, Qt.MouseButton.LeftButton)
        assert QApplication.clipboard().text() == tool.readout
        assert _semantic_snapshot(part) == before
    finally:
        set_current_theme(previous_theme, settings=None)
        if app is not None:
            app.setStyleSheet(previous_sheet)
            if previous_palette is not None:
                app.setPalette(previous_palette)
        _teardown(tool)


@pytest.mark.xdist_group('real_display_focus')
def test_measure_overflow_chrome_does_not_leak_to_app_or_sibling(qtbot):
    """HIGH 1: scoped Measure QSS must not land on the app or the window.

    A sibling non-Measure QScrollArea is created in the same window
    *before* Measure, so a mutation that moves the rule to
    QApplication or to the top-level window changes that sibling's
    sampled thumb/track. The app stylesheet must stay byte-identical
    through Measure construction and an A→B→A theme cycle.
    """
    _prepare_table_header()
    part = _box(20.0, 30.0, 40.0, ox=-12345.0, oy=-6789.0)
    before = _semantic_snapshot(part)
    app = QApplication.instance()
    previous_sheet = app.styleSheet() if app is not None else ''
    previous_palette = QPalette(app.palette()) if app is not None else None
    previous_theme = current_theme()
    host = None
    tool = None
    try:
        _close_leftover_measure_widgets()
        _reset_app_palette(app)
        app_palette_before = _palette_snapshot(app.palette())
        _assert_palette_identical(
            app_palette_before,
            _palette_snapshot(app.style().standardPalette()),
            label='no-leak baseline equals standardPalette')

        set_current_theme(PALETTE_A, settings=None)
        app.setStyleSheet(application_stylesheet(PALETTE_A))
        a_sheet = application_stylesheet(PALETTE_A)
        assert app.styleSheet() == a_sheet

        host = QWidget()
        host.setObjectName('measureContrastHost')
        witness = _make_witness(host)
        witness.setGeometry(256, 8, 136, 154)
        host.resize(408, 178)
        qtbot.addWidget(host)
        host.show()
        _flush(host)
        sheet_before_measure = app.styleSheet()
        assert sheet_before_measure == a_sheet
        _assert_palette_identical(
            app_palette_before, _palette_snapshot(app.palette()),
            label='app palette after theme, before Measure')
        witness_palette_before = _palette_snapshot(witness.palette())
        witness_bar_palette_before = _palette_snapshot(
            witness.verticalScrollBar().palette())
        witness_sheet = witness.styleSheet()
        witness_style_name = type(witness.style()).__name__
        assert witness_sheet == ''
        w_thumb, w_track, _, _ = _sample_bar(
            witness.verticalScrollBar(), vertical=True)
        a_pins = _PINNED[PALETTE_A.name]
        _assert_hex(w_thumb, a_pins['app_thumb'], label='pre-measure witness thumb')
        _assert_hex(w_track, a_pins['app_track'], label='pre-measure witness track')

        tool = MeasureTool(units=part.units, parent=host)
        tool.setGeometry(8, 8, 240, 154)
        tool.show()
        assert tool.bind_part(part) is True
        qtbot.mouseClick(tool.part_button, Qt.MouseButton.LeftButton)
        tool.setGeometry(8, 8, 240, 154)
        _flush(host)

        assert app.styleSheet() == sheet_before_measure
        assert app.styleSheet() == a_sheet
        _assert_palette_identical(
            app_palette_before, _palette_snapshot(app.palette()),
            label='app palette after Measure build')
        _assert_palette_identical(
            witness_palette_before, _palette_snapshot(witness.palette()),
            label='witness palette after Measure build')
        _assert_palette_identical(
            witness_bar_palette_before,
            _palette_snapshot(witness.verticalScrollBar().palette()),
            label='witness bar palette after Measure build')
        assert _SCROLL_SCOPED_SELECTOR not in app.styleSheet()
        assert host.styleSheet() == ''
        assert tool.styleSheet() == ''
        scroll = _readout_scroll(tool)
        assert scroll is not None
        _assert_scoped_measure_qss(scroll, a_pins)
        assert witness.styleSheet() == witness_sheet == ''
        assert type(witness.style()).__name__ == witness_style_name
        w2_thumb, w2_track, _, _ = _sample_bar(
            witness.verticalScrollBar(), vertical=True)
        assert (w2_thumb, w2_track) == (w_thumb, w_track)
        _assert_hex(w2_thumb, a_pins['app_thumb'], label='post-measure witness thumb')
        m_thumb, m_track, _, _ = _sample_bar(
            scroll.verticalScrollBar(), vertical=True)
        _assert_hex(m_thumb, a_pins['thumb'], label='same-window measure thumb')
        _assert_hex(m_track, a_pins['track'], label='same-window measure track')
        assert witness.verticalScrollBar().objectName() == ''
        assert scroll.verticalScrollBar().objectName() == _SCROLL_VBAR_OBJECT_NAME
        assert witness.styleSheet() == ''
        assert _SCROLL_SCOPED_SELECTOR in scroll.styleSheet()
        assert _SCROLL_SCOPED_SELECTOR not in app.styleSheet()

        _switch_theme(PALETTE_B)
        _flush(host)
        b_sheet = application_stylesheet(PALETTE_B)
        assert app.styleSheet() == b_sheet
        assert _SCROLL_SCOPED_SELECTOR not in app.styleSheet()
        assert host.styleSheet() == ''
        assert tool.styleSheet() == ''
        assert witness.styleSheet() == ''
        b_pins = _PINNED[PALETTE_B.name]
        _assert_scoped_measure_qss(scroll, b_pins)
        wb_thumb, wb_track, _, _ = _sample_bar(
            witness.verticalScrollBar(), vertical=True)
        _assert_hex(wb_thumb, b_pins['app_thumb'], label='B witness thumb')
        _assert_hex(wb_track, b_pins['app_track'], label='B witness track')
        mb_thumb, mb_track, _, _ = _sample_bar(
            scroll.verticalScrollBar(), vertical=True)
        _assert_hex(mb_thumb, b_pins['thumb'], label='B measure thumb')
        _assert_hex(mb_track, b_pins['track'], label='B measure track')

        _switch_theme(PALETTE_A)
        _flush(host)
        assert app.styleSheet() == a_sheet
        assert app.styleSheet() == sheet_before_measure
        _assert_palette_identical(
            app_palette_before, _palette_snapshot(app.palette()),
            label='app palette after A→B→A')
        _assert_palette_identical(
            witness_palette_before, _palette_snapshot(witness.palette()),
            label='witness palette after A→B→A')
        _assert_palette_identical(
            witness_bar_palette_before,
            _palette_snapshot(witness.verticalScrollBar().palette()),
            label='witness bar palette after A→B→A')
        assert host.styleSheet() == ''
        assert witness.styleSheet() == ''
        wa_thumb, wa_track, _, _ = _sample_bar(
            witness.verticalScrollBar(), vertical=True)
        assert (wa_thumb, wa_track) == (w_thumb, w_track)
        ma_thumb, ma_track, _, _ = _sample_bar(
            scroll.verticalScrollBar(), vertical=True)
        _assert_hex(ma_thumb, a_pins['thumb'], label='A-return measure thumb')
        _record(
            'no-leak same-window witness stayed inherited '
            f'A {w_thumb}/{w_track} → B {wb_thumb}/{wb_track} → A {wa_thumb}/{wa_track}; '
            f'app stylesheet byte-identical to application_stylesheet at each step'
        )
        assert _semantic_snapshot(part) == before
        _shot(host, 'no-leak-same-window')
    finally:
        set_current_theme(previous_theme, settings=None)
        if app is not None:
            app.setStyleSheet(previous_sheet)
            if previous_palette is not None:
                app.setPalette(previous_palette)
        if tool is not None:
            _teardown(tool)
        if host is not None:
            try:
                host.close()
            except RuntimeError:
                pass


@pytest.mark.xdist_group('real_display_focus')
def test_measure_focus_ring_absent_when_unfocused(qtbot):
    """HIGH 2: the 2 px accent ring is painted only while the readout has focus.

    After focus moves to Copy or a same-window sibling, the independently
    located ring pixels must return to the panel colour. An always-on
    paintEvent mutant keeps #3FA9FF / #E95420 there and fails.
    """
    _prepare_table_header()
    part = _box(20.0, 30.0, 40.0, ox=-12345.0, oy=-6789.0)
    before = _semantic_snapshot(part)
    app = QApplication.instance()
    previous_sheet = app.styleSheet() if app is not None else ''
    previous_palette = QPalette(app.palette()) if app is not None else None
    previous_theme = current_theme()
    host = None
    tool = None
    try:
        set_current_theme(PALETTE_A, settings=None)
        app.setStyleSheet(application_stylesheet(PALETTE_A))
        host = QWidget()
        host.setObjectName('measureFocusHost')
        witness = _make_witness(host)
        witness.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        witness.setGeometry(256, 8, 136, 154)
        host.resize(408, 178)
        qtbot.addWidget(host)
        host.show()
        tool = MeasureTool(units=part.units, parent=host)
        tool.setGeometry(8, 8, 240, 154)
        tool.show()
        assert tool.bind_part(part) is True
        qtbot.mouseClick(tool.part_button, Qt.MouseButton.LeftButton)
        tool.setGeometry(8, 8, 240, 154)
        _flush(host)
        scroll = _readout_scroll(tool)
        assert scroll is not None
        copy = tool.copy_button

        for theme in (PALETTE_A, PALETTE_B):
            _switch_theme(theme)
            if app.styleSheet() != application_stylesheet(theme):
                app.setStyleSheet(application_stylesheet(theme))
            _flush(host)
            pins = _PINNED[theme.name]

            scroll.setFocus(Qt.FocusReason.TabFocusReason)
            _flush(tool)
            assert scroll.hasFocus() or scroll.viewport().hasFocus()
            ring, adjacent = _sample_focus_ring(tool, scroll)
            _assert_hex(ring, pins['focus'], label=f'{theme.name} focused ring')
            _assert_hex(
                adjacent, pins['adjacent'],
                label=f'{theme.name} focused adjacent')

            copy.setFocus(Qt.FocusReason.TabFocusReason)
            _flush(tool)
            assert not scroll.hasFocus()
            assert not scroll.viewport().hasFocus()
            focused = QApplication.focusWidget()
            assert focused is copy or focused is not scroll
            ring_copy, adj_copy = _sample_focus_ring(tool, scroll)
            _assert_hex(
                ring_copy, pins['adjacent'],
                label=f'{theme.name} unfocused-on-Copy ring')
            _assert_hex(
                adj_copy, pins['adjacent'],
                label=f'{theme.name} unfocused-on-Copy adjacent')
            assert ring_copy.upper() != pins['focus'].upper()

            witness.setFocus(Qt.FocusReason.TabFocusReason)
            _flush(host)
            assert not scroll.hasFocus()
            assert not scroll.viewport().hasFocus()
            focused = QApplication.focusWidget()
            assert focused is witness or focused is witness.viewport()
            ring_sib, adj_sib = _sample_focus_ring(tool, scroll)
            _assert_hex(
                ring_sib, pins['adjacent'],
                label=f'{theme.name} unfocused-on-sibling ring')
            _assert_hex(
                adj_sib, pins['adjacent'],
                label=f'{theme.name} unfocused-on-sibling adjacent')
            assert ring_sib.upper() != pins['focus'].upper()
            _shot(tool, f'{theme.name}-unfocused')

        assert _semantic_snapshot(part) == before
    finally:
        set_current_theme(previous_theme, settings=None)
        if app is not None:
            app.setStyleSheet(previous_sheet)
            if previous_palette is not None:
                app.setPalette(previous_palette)
        if tool is not None:
            _teardown(tool)
        if host is not None:
            try:
                host.close()
            except RuntimeError:
                pass


@pytest.mark.xdist_group('real_display_focus')
def test_live_theme_switch_preserves_readout_scroll_and_model(qtbot):
    _prepare_table_header()
    part = _box(20.0, 30.0, 40.0, ox=-12345.0, oy=-6789.0)
    before = _semantic_snapshot(part)
    app = QApplication.instance()
    previous_sheet = app.styleSheet() if app is not None else ''
    previous_palette = QPalette(app.palette()) if app is not None else None
    previous_theme = current_theme()
    tool = None
    try:
        _apply_theme(PALETTE_A)
        tool, scroll = _overflow_tool(qtbot, part)
        readout = tool.readout
        _assert_bounds(readout, LONG_SIGNED_BOUNDS)
        values = _named_labels(tool, 'measureReadoutValue')
        values[0].setSelection(0, min(3, len(values[0].text())))
        held = values[0].selectedText()
        scroll.setFocus(Qt.FocusReason.TabFocusReason)
        qtbot.keyClick(scroll, Qt.Key.Key_Right)
        qtbot.keyClick(scroll, Qt.Key.Key_Down)
        _flush(tool)
        h_mid = scroll.horizontalScrollBar().value()
        v_mid = scroll.verticalScrollBar().value()
        assert h_mid > 0 and v_mid > 0
        ui_before = _ui_snapshot(tool)
        model_id = id(tool._measurer)

        sampled = []
        for theme in (PALETTE_B, PALETTE_A, PALETTE_B, PALETTE_A):
            _apply_theme(theme)
            _flush(tool)
            assert tool.readout == readout
            assert tool.readout_label.text() == readout
            assert values[0].selectedText() == held
            assert scroll.horizontalScrollBar().value() == h_mid
            assert scroll.verticalScrollBar().value() == v_mid
            assert scroll.hasFocus() or scroll.viewport().hasFocus()
            assert tool._measurer is not None
            assert id(tool._measurer) == model_id
            assert tool._showing_part is True
            pins = _PINNED[theme.name]
            _assert_scoped_measure_qss(scroll, pins)
            thumb, track, _, _ = _sample_bar(
                scroll.verticalScrollBar(), vertical=True)
            _assert_hex(thumb, pins['thumb'], label=f'live {theme.name} thumb')
            _assert_hex(track, pins['track'], label=f'live {theme.name} track')
            ratio = _assert_ratio(
                thumb, track, label=f'live {theme.name} v normal')
            sampled.append((theme.name, thumb, track, ratio))
            _shot(tool, f'live-{theme.name}-{len(sampled)}')

        assert sampled[0][0] == PALETTE_B.name
        assert sampled[1][0] == PALETTE_A.name
        assert sampled[2][0] == PALETTE_B.name
        assert sampled[3][0] == PALETTE_A.name
        assert sampled[0][1] == sampled[2][1]
        assert sampled[1][1] == sampled[3][1]
        assert sampled[0][1] != sampled[1][1]
        _record(
            'live A->B->A sampled v-thumbs: '
            + ', '.join(
                f'{name}={thumb} ({ratio:.2f}:1)'
                for name, thumb, _track, ratio in sampled
            )
        )
        qtbot.mouseClick(tool.copy_button, Qt.MouseButton.LeftButton)
        assert QApplication.clipboard().text() == readout
        assert _ui_snapshot(tool)[0] == ui_before[0]
        assert _semantic_snapshot(part) == before
    finally:
        set_current_theme(previous_theme, settings=None)
        if app is not None:
            app.setStyleSheet(previous_sheet)
            if previous_palette is not None:
                app.setPalette(previous_palette)
        _teardown(tool)


@pytest.mark.xdist_group('real_display_focus')
def test_keyboard_scroll_copy_tab_and_units_unchanged(qtbot):
    _prepare_table_header()
    part = _box(20.0, 30.0, 40.0, ox=-12345.0, oy=-6789.0)
    before = _semantic_snapshot(part)
    app = QApplication.instance()
    previous_sheet = app.styleSheet() if app is not None else ''
    previous_palette = QPalette(app.palette()) if app is not None else None
    previous_theme = current_theme()
    tool = None
    try:
        _apply_theme(PALETTE_A)
        tool, scroll = _overflow_tool(qtbot, part)
        assert isinstance(tool._units, UnitSystem)
        _assert_bounds(tool.readout, LONG_SIGNED_BOUNDS)
        hbar = scroll.horizontalScrollBar()
        vbar = scroll.verticalScrollBar()
        scroll.setFocus(Qt.FocusReason.TabFocusReason)
        _flush(tool)

        start_h, start_v = hbar.value(), vbar.value()
        qtbot.keyClick(scroll, Qt.Key.Key_Right)
        qtbot.keyClick(scroll, Qt.Key.Key_Down)
        _flush(tool)
        assert hbar.value() > start_h
        assert vbar.value() > start_v
        qtbot.keyClick(scroll, Qt.Key.Key_PageDown)
        qtbot.keyClick(scroll, Qt.Key.Key_End)
        _flush(tool)
        assert hbar.value() == hbar.maximum()
        qtbot.keyClick(scroll, Qt.Key.Key_PageUp)
        qtbot.keyClick(scroll, Qt.Key.Key_Up)
        qtbot.keyClick(scroll, Qt.Key.Key_Home)
        _flush(tool)
        assert hbar.value() == hbar.minimum() == 0

        assert _tab_destination(qtbot, scroll) is tool.copy_button
        tool.copy_button.setFocus(Qt.FocusReason.TabFocusReason)
        assert _tab_destination(qtbot, tool.copy_button) is tool.part_button

        qtbot.mouseClick(tool.copy_button, Qt.MouseButton.LeftButton)
        copied = QApplication.clipboard().text()
        assert copied == tool.readout
        _assert_bounds(copied, LONG_SIGNED_BOUNDS)
        _shot(tool, 'keyboard-home')
        assert _semantic_snapshot(part) == before
    finally:
        set_current_theme(previous_theme, settings=None)
        if app is not None:
            app.setStyleSheet(previous_sheet)
            if previous_palette is not None:
                app.setPalette(previous_palette)
        _teardown(tool)


def _nested_readout_scroll(parent) -> QScrollArea:
    nested = QScrollArea(parent)
    inner = QWidget()
    inner.setMinimumSize(640, 640)
    nested.setWidget(inner)
    nested.setWidgetResizable(False)
    nested.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOn)
    nested.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOn)
    nested.resize(140, 140)
    nested.show()
    _flush(nested)
    return nested


def _forced_list(parent=None) -> QListWidget:
    widget = QListWidget(parent)
    widget.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOn)
    widget.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOn)
    for index in range(40):
        widget.addItem(('wide item %02d ' % index) * 8)
    widget.resize(140, 140)
    widget.show()
    _flush(widget)
    return widget


def _forced_text(parent=None) -> QTextEdit:
    widget = QTextEdit(parent)
    widget.setLineWrapMode(QTextEdit.LineWrapMode.NoWrap)
    widget.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOn)
    widget.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOn)
    widget.setPlainText(
        '\n'.join(('long line %02d ' % index) * 12 for index in range(40)))
    widget.resize(140, 140)
    widget.show()
    _flush(widget)
    return widget


def _assert_app_style_bar(
    bar, pins: dict, *, vertical: bool, label: str, reference=None,
):
    """Nested bars must match app chrome, not Measure-scoped selectors.

    Application QSS now styles both orientations with the Measure-proven
    tokens (``app_thumb`` / ``app_track``). Horizontal bars are no longer
    the unstyled 1:1 ``adjacent`` pair. Measure still wins on its two
    named bars via local objectName QSS.
    """
    assert bar.objectName() == '', f'{label}: objectName={bar.objectName()!r}'
    assert bar.styleSheet() == '', f'{label}: stylesheet={bar.styleSheet()!r}'
    _leave_pointer(bar)
    thumb, track, _, _ = _sample_bar(bar, vertical=vertical)
    _assert_hex(thumb, pins['app_thumb'], label=f'{label} thumb')
    _assert_hex(track, pins['app_track'], label=f'{label} track')
    if reference is not None:
        _leave_pointer(reference)
        ref_thumb, ref_track, _, _ = _sample_bar(
            reference, vertical=vertical)
        assert (thumb, track) == (ref_thumb, ref_track), (
            f'{label}: sampled {thumb}/{track} != app-style reference '
            f'{ref_thumb}/{ref_track}'
        )
    return thumb, track


@pytest.mark.xdist_group('real_display_focus')
def test_nested_scrollbar_inside_readout_keeps_app_or_default_style(qtbot):
    """A bar nested in the readout subtree must keep the app scrollbar style."""
    _prepare_table_header()
    part = _box(20.0, 30.0, 40.0, ox=-12345.0, oy=-6789.0)
    before = _semantic_snapshot(part)
    app = QApplication.instance()
    previous_sheet = app.styleSheet() if app is not None else ''
    previous_palette = QPalette(app.palette()) if app is not None else None
    previous_theme = current_theme()
    tool = None
    try:
        _apply_theme(PALETTE_A)
        tool, scroll = _overflow_tool(qtbot, part)
        inner = scroll.widget()
        nested = _nested_readout_scroll(inner)
        nested.setGeometry(8, 8, 140, 140)
        nested_list = _forced_list(inner)
        nested_list.setGeometry(8, 8, 140, 140)
        nested_text = _forced_text(inner)
        nested_text.setGeometry(8, 152, 140, 140)
        ref_scroll = _nested_readout_scroll(None)
        qtbot.addWidget(ref_scroll)
        ref_list = _forced_list()
        qtbot.addWidget(ref_list)
        ref_text = _forced_text()
        qtbot.addWidget(ref_text)
        _flush(inner)
        assert nested.verticalScrollBar().maximum() > 0
        assert nested.horizontalScrollBar().maximum() > 0
        assert nested_list.verticalScrollBar().maximum() > 0
        assert nested_text.verticalScrollBar().maximum() > 0

        sampled_list_v = []
        for theme in (PALETTE_A, PALETTE_B, PALETTE_A):
            _apply_theme(theme)
            _flush(tool)
            _flush(nested)
            _flush(nested_list)
            _flush(nested_text)
            pins = _PINNED[theme.name]
            _assert_scoped_measure_qss(scroll, pins)
            assert inner.styleSheet() == ''
            assert nested.styleSheet() == ''
            assert nested_list.styleSheet() == ''
            assert nested_text.styleSheet() == ''
            assert nested_list.objectName() == ''
            assert nested_text.objectName() == ''

            measure_v = scroll.verticalScrollBar()
            measure_h = scroll.horizontalScrollBar()
            _leave_pointer(measure_v)
            _leave_pointer(measure_h)
            m_thumb, m_track, _, _ = _sample_bar(measure_v, vertical=True)
            _assert_hex(
                m_thumb, pins['thumb'],
                label=f'{theme.name} measure v thumb with nested child')
            _assert_hex(
                m_track, pins['track'],
                label=f'{theme.name} measure v track with nested child')
            mh_thumb, mh_track, _, _ = _sample_bar(measure_h, vertical=False)
            _assert_hex(
                mh_thumb, pins['thumb'],
                label=f'{theme.name} measure h thumb with nested child')
            _assert_hex(
                mh_track, pins['track'],
                label=f'{theme.name} measure h track with nested child')

            nested_bars = (
                ('scroll v', nested.verticalScrollBar(),
                 ref_scroll.verticalScrollBar(), True),
                ('scroll h', nested.horizontalScrollBar(),
                 ref_scroll.horizontalScrollBar(), False),
                ('list v', nested_list.verticalScrollBar(),
                 ref_list.verticalScrollBar(), True),
                ('list h', nested_list.horizontalScrollBar(),
                 ref_list.horizontalScrollBar(), False),
                ('text v', nested_text.verticalScrollBar(),
                 ref_text.verticalScrollBar(), True),
                ('text h', nested_text.horizontalScrollBar(),
                 ref_text.horizontalScrollBar(), False),
            )
            nested_samples = []
            for name, bar, reference, vertical in nested_bars:
                thumb, track = _assert_app_style_bar(
                    bar, pins, vertical=vertical, reference=reference,
                    label=f'{theme.name} nested {name}')
                nested_samples.append((thumb, track))
            lv_thumb, lv_track = nested_samples[2]
            sampled_list_v.append((theme.name, lv_thumb, lv_track))
            assert type(nested_list.style()).__name__ == type(
                ref_list.style()).__name__
            assert type(nested_text.style()).__name__ == type(
                ref_text.style()).__name__
            _record(
                f'{theme.name} nested-in-readout list vbar thumb={lv_thumb} '
                f'track={lv_track} (Measure {m_thumb}/{m_track}); '
                f'objectName={nested_list.verticalScrollBar().objectName()!r}'
            )
            _scope_shot(tool, f'{theme.name}-readout')
            _scope_shot(measure_v, f'{theme.name}-measure-v')
            _scope_shot(measure_h, f'{theme.name}-measure-h')
            _scope_shot(nested_list, f'{theme.name}-nested-list')
            _scope_shot(nested_list.verticalScrollBar(), f'{theme.name}-nested-v')

        assert sampled_list_v[0][0] == PALETTE_A.name
        assert sampled_list_v[1][0] == PALETTE_B.name
        assert sampled_list_v[2][0] == PALETTE_A.name
        assert sampled_list_v[0][1:] == sampled_list_v[2][1:]
        assert sampled_list_v[0][1:] != sampled_list_v[1][1:]

        replacement = QScrollBar()
        scroll.setVerticalScrollBar(replacement)
        _flush(scroll)
        assert scroll.verticalScrollBar() is replacement
        assert replacement.objectName() == _SCROLL_VBAR_OBJECT_NAME
        r_thumb, r_track, _, _ = _sample_bar(replacement, vertical=True)
        a_pins = _PINNED[PALETTE_A.name]
        _assert_hex(r_thumb, a_pins['thumb'], label='replaced vbar thumb')
        _assert_hex(r_track, a_pins['track'], label='replaced vbar track')
        assert _semantic_snapshot(part) == before
    finally:
        set_current_theme(previous_theme, settings=None)
        if app is not None:
            app.setStyleSheet(previous_sheet)
            if previous_palette is not None:
                app.setPalette(previous_palette)
        _teardown(tool)
