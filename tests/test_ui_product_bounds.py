"""
tests/test_ui_product_bounds.py
===============================
Measure > Part world-axis AABB readout, offscreen, pytest-qt.

Sizes and min/max come from ``Part.bbox_si`` on a real Part fixture,
converted into the document unit. That box is axis-aligned to the
document X/Y/Z axes, not the oriented minimum box. Copy places exactly
the displayed canonical plain text. The panel does not write the part
or push undo.

No viewport overlay and no OpenGL: the panel is label/value columns
inside a QScrollArea, plus QPushButton. ``QWidget.grab()`` under
``QT_QPA_PLATFORM=offscreen`` is a 2D Qt paint, so these screenshots
cannot prove a GL frame. They land at ``/tmp/fu_3812_*.png``.
"""

from __future__ import annotations

import math
import os

import pytest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from ._qt import require_qt  # noqa: E402

require_qt()

from PyQt6.QtCore import Qt                                # noqa: E402
from PyQt6.QtGui import QFontDatabase, QFontInfo, QFontMetrics  # noqa: E402
from PyQt6.QtWidgets import QApplication, QLabel, QScrollArea, QWidget  # noqa: E402

from kenforma.color import ColorRegistry                   # noqa: E402
from kenforma.geometry.measure import MeasureError, MassProperties  # noqa: E402
from kenforma.part import Material, Part                   # noqa: E402
from kenforma.ui.measure_tool import (                     # noqa: E402
    AABB_TOOLTIP, BOUNDS_UNAVAILABLE, MAX_WORLD, MIN_WORLD, NO_BOUNDS,
    PARTIAL_BOUNDS, SIZE_X, SIZE_Y, SIZE_Z, MeasureTool, PartMeasurer,
    _TABULAR_FAMILIES,
)
from kenforma.units import Q_, UnitSystem, degree, meter, mm  # noqa: E402


# Independent wording oracles. Literals are the complete user-facing
# sentences; imported production constants may additionally test wiring.
MM_BOUNDS_20_30_40 = [
    'Size X (world axes): 20.000 mm',
    'Size Y (world axes): 30.000 mm',
    'Size Z (world axes): 40.000 mm',
    'Min (world axes): 0.000, 0.000, 0.000 mm',
    'Max (world axes): 20.000, 30.000, 40.000 mm',
]
# 20/30/40 mm ÷ 25.4 mm/in, three decimals at |m| >= 0.1.
INCH_BOUNDS_20_30_40 = [
    'Size X (world axes): 0.787 in',
    'Size Y (world axes): 1.181 in',
    'Size Z (world axes): 1.575 in',
    'Min (world axes): 0.000, 0.000, 0.000 in',
    'Max (world axes): 0.787, 1.181, 1.575 in',
]
# 20/30/40 mm ÷ 1000, three significant figures below 0.1 (0.0200 m).
METRE_BOUNDS_20_30_40 = [
    'Size X (world axes): 0.0200 m',
    'Size Y (world axes): 0.0300 m',
    'Size Z (world axes): 0.0400 m',
    'Min (world axes): 0.000, 0.000, 0.000 m',
    'Max (world axes): 0.0200, 0.0300, 0.0400 m',
]
NEGATIVE_ORIGIN_BOUNDS = [
    'Size X (world axes): 20.000 mm',
    'Size Y (world axes): 30.000 mm',
    'Size Z (world axes): 40.000 mm',
    'Min (world axes): -10.000, -5.000, 0.000 mm',
    'Max (world axes): 10.000, 25.000, 40.000 mm',
]
LONG_SIGNED_BOUNDS = [
    'Size X (world axes): 20.000 mm',
    'Size Y (world axes): 30.000 mm',
    'Size Z (world axes): 40.000 mm',
    'Min (world axes): -12345.000, -6789.000, 0.000 mm',
    'Max (world axes): -12325.000, -6759.000, 40.000 mm',
]
BUILD_FAILED_BOOM = 'The part did not build: boom'
EMPTY_BOUNDS_NOTICE = 'This part has no bounding box to report.'
PARTIAL_BOUNDS_NOTICE = 'Bounding box unavailable.'
UNAVAILABLE_BOUNDS_NOTICE = 'Bounding box is not available for this part.'

_BOUNDS_HEADS = (
    'Size X (world axes):',
    'Size Y (world axes):',
    'Size Z (world axes):',
    'Min (world axes):',
    'Max (world axes):',
)


def _teardown(tool) -> None:
    """Close the panel. No main window, so not ``_ui_window.closing``."""
    if tool is None:
        return
    try:
        tool.close()
    except RuntimeError:
        pass


def _box(width=20.0, depth=30.0, height=40.0, *, ox=0.0, oy=0.0):
    """A rectangular block, millimetres, growing in +Z."""
    part = Part(
        name='block',
        units=UnitSystem('mm', 'degree'),
        material=Material.aluminum(),
        registry=ColorRegistry(),
    )

    @part.sketch(part.XY_plane)
    def outline(sk):
        sk.polyline(
            [
                (ox * mm, oy * mm),
                ((ox + width) * mm, oy * mm),
                ((ox + width) * mm, (oy + depth) * mm),
                (ox * mm, (oy + depth) * mm),
            ],
            name='outline',
        )
        return sk

    part.extrude(outline, depth=height * mm, name='Block')
    return part


def _empty():
    return Part(
        name='empty',
        units=UnitSystem('mm', 'degree'),
        material=Material.aluminum(),
        registry=ColorRegistry(),
    )


def _aabb_mm(part):
    lo_si, hi_si = part.bbox_si()
    lo = tuple(float(Q_(v, meter).to(mm).magnitude) for v in lo_si)
    hi = tuple(float(Q_(v, meter).to(mm).magnitude) for v in hi_si)
    return lo, hi


def _bounds_rows(text: str) -> list:
    """Every Size/Min/Max world-axes row, in file order."""
    return [
        line for line in text.splitlines()
        if line.startswith(_BOUNDS_HEADS)
    ]


def _bounds_block(text: str) -> list:
    """Contiguous Size X … Max run; extra or reordered rows fail equality."""
    lines = text.splitlines()
    start = None
    for i, line in enumerate(lines):
        if line.startswith('Size X (world axes):'):
            start = i
            break
    if start is None:
        return []
    block = []
    for line in lines[start:]:
        if line.startswith(_BOUNDS_HEADS):
            block.append(line)
        elif block:
            break
    return block


def _assert_bounds(text: str, expected: list) -> None:
    assert _bounds_block(text) == expected
    assert _bounds_rows(text) == expected


def _flush(tool) -> None:
    app = QApplication.instance()
    if app is not None:
        app.processEvents()
    tool.updateGeometry()
    tool.repaint()
    if app is not None:
        app.processEvents()


def _shot(tool, name: str) -> str:
    _flush(tool)
    path = f'/tmp/fu_3812_{name}.png'
    grabbed = tool.grab()
    assert not grabbed.isNull()
    assert grabbed.save(path), path
    assert os.path.isfile(path) and os.path.getsize(path) > 0
    return path


def _panel(qtbot, part, units=None):
    display = units if units is not None else getattr(part, 'units', None)
    tool = MeasureTool(units=display)
    qtbot.addWidget(tool)
    tool.resize(400, 320)
    tool.show()
    assert tool.bind_part(part) is True
    return tool


def _readout_scroll(tool):
    return tool.findChild(QScrollArea, 'measureReadoutScroll')


def _named_labels(tool, object_name: str) -> list:
    return [
        child for child in tool.readout_label.findChildren(QLabel)
        if child.objectName() == object_name
    ]


def _assert_resolved_tabular(label) -> None:
    """Prove the painted face is mono, not only the requested flag."""
    font = label.font()
    info = QFontInfo(font)
    metrics = QFontMetrics(font)
    families = set(QFontDatabase.families())
    available = [name for name in _TABULAR_FAMILIES if name in families]
    if not available:
        available = [
            QFontDatabase.systemFont(
                QFontDatabase.SystemFont.FixedFont,
            ).family(),
        ]
    zero = metrics.horizontalAdvance('0')
    eight = metrics.horizontalAdvance('8')
    one = metrics.horizontalAdvance('1')
    assert zero > 0
    assert zero == eight == one
    assert info.fixedPitch() is True or (zero == eight == one)
    asked = font.family()
    resolved = info.family()
    assert asked in available or resolved in available or zero == eight


def _group_values(names, values, *prefixes):
    return [
        value for name, value in zip(names, values)
        if any(name.text().startswith(prefix) for prefix in prefixes)
    ]


def _tab_destination(qtbot, start, *, reverse=False):
    """Send Tab/Shift+Tab and return the widget that actually took focus."""
    app = QApplication.instance()
    start.setFocus(Qt.FocusReason.TabFocusReason)
    if app is not None:
        app.processEvents()
    if reverse:
        qtbot.keyClick(start, Qt.Key.Key_Backtab)
    else:
        qtbot.keyClick(start, Qt.Key.Key_Tab)
    if app is not None:
        app.processEvents()
    focused = QApplication.focusWidget()
    if focused is not None:
        return focused
    # Offscreen often reports focusWidget() None after a key. Qt's Tab
    # machinery still moves the chain.
    start.setFocus(Qt.FocusReason.TabFocusReason)
    if app is not None:
        app.processEvents()
    if reverse:
        start.focusPreviousChild()
    else:
        start.focusNextChild()
    if app is not None:
        app.processEvents()
    return QApplication.focusWidget()


def test_existing_part_button_shows_bounds(qtbot):
    part = _box()
    lo, hi = _aabb_mm(part)
    assert hi[0] - lo[0] == pytest.approx(20.0, abs=1e-6)
    tool = _panel(qtbot, part)
    try:
        assert tool.part_button.isVisible()
        assert tool.part_button.isEnabled()
        assert tool.part_button.toolTip() == AABB_TOOLTIP
        qtbot.mouseClick(tool.part_button, Qt.MouseButton.LeftButton)
        text = tool.readout
        _assert_bounds(text, MM_BOUNDS_20_30_40)
        assert SIZE_X == 'Size X (world axes)'
        assert SIZE_Y == 'Size Y (world axes)'
        assert SIZE_Z == 'Size Z (world axes)'
        assert MIN_WORLD == 'Min (world axes)'
        assert MAX_WORLD == 'Max (world axes)'
        assert tool.readout_label.text() == text
        assert tool.readout_label.toolTip() == AABB_TOOLTIP
        _shot(tool, 'wide_mm')
        tool.resize(240, 320)
        _shot(tool, 'narrow_mm')
        _shot(tool, 'readout')
    finally:
        _teardown(tool)


def test_box20_30_40_extents_and_minmax(qtbot):
    part = _box(20.0, 30.0, 40.0)
    lo, hi = part.bbox_si()
    assert lo == pytest.approx((0.0, 0.0, 0.0), abs=1e-9)
    assert hi == pytest.approx((0.020, 0.030, 0.040), abs=1e-9)
    tool = _panel(qtbot, part)
    try:
        qtbot.mouseClick(tool.part_button, Qt.MouseButton.LeftButton)
        _assert_bounds(tool.readout, MM_BOUNDS_20_30_40)

        shifted = _box(20.0, 30.0, 40.0, ox=-10.0, oy=-5.0)
        slo, shi = shifted.bbox_si()
        assert slo[0] < 0.0 and slo[1] < 0.0
        assert (shi[0] - slo[0], shi[1] - slo[1], shi[2] - slo[2]) == pytest.approx(
            (0.020, 0.030, 0.040), abs=1e-9,
        )
        assert tool.bind_part(shifted) is True
        _assert_bounds(tool.readout, NEGATIVE_ORIGIN_BOUNDS)
    finally:
        _teardown(tool)


def test_rotated_box_is_world_aabb(qtbot):
    part = _box(20.0, 30.0, 40.0)
    part.set_pose(0 * mm, 0 * mm, 0 * mm, rz=45 * degree)
    lo, hi = _aabb_mm(part)
    span = (hi[0] - lo[0], hi[1] - lo[1], hi[2] - lo[2])
    world_xy = 25.0 * math.sqrt(2.0)
    assert span[0] == pytest.approx(span[1], abs=1e-4)
    assert span[0] == pytest.approx(world_xy, abs=1e-3)
    assert span[0] > 30.0
    assert span[2] == pytest.approx(40.0, abs=1e-4)
    # Oriented min-box of this solid is still 20×30×40; the readout is not.
    assert span[0] != pytest.approx(20.0, abs=0.5)
    assert span[1] != pytest.approx(30.0, abs=0.5)
    tool = _panel(qtbot, part)
    try:
        qtbot.mouseClick(tool.part_button, Qt.MouseButton.LeftButton)
        rows = _bounds_rows(tool.readout)
        assert len(rows) == 5
        assert rows[2] == 'Size Z (world axes): 40.000 mm'
        assert rows[0].startswith('Size X (world axes): ')
        assert rows[1].startswith('Size Y (world axes): ')
        size_x = float(rows[0].split()[-2])
        size_y = float(rows[1].split()[-2])
        assert size_x == pytest.approx(world_xy, abs=5e-3)
        assert size_y == pytest.approx(world_xy, abs=5e-3)
        assert rows != MM_BOUNDS_20_30_40
        assert 'oriented' in tool.part_button.toolTip().lower()
        assert 'world-axis' in tool.part_button.toolTip().lower()
        assert 'Size X (world axes): 20.000 mm' not in tool.readout
        assert 'Size Y (world axes): 30.000 mm' not in tool.readout
    finally:
        _teardown(tool)


def test_mm_inch_m_conversions(qtbot):
    part = _box(20.0, 30.0, 40.0)
    expected = (
        (UnitSystem('mm', 'degree'), MM_BOUNDS_20_30_40, 'wide_mm_units'),
        (UnitSystem('inch', 'degree'), INCH_BOUNDS_20_30_40, 'wide_inch'),
        (UnitSystem('m', 'degree'), METRE_BOUNDS_20_30_40, 'wide_metre'),
    )
    texts = []
    tool = None
    try:
        for units, rows, shot_name in expected:
            _teardown(tool)
            tool = MeasureTool(PartMeasurer(part), units=units)
            qtbot.addWidget(tool)
            tool.resize(400, 320)
            tool.show()
            qtbot.mouseClick(tool.part_button, Qt.MouseButton.LeftButton)
            _assert_bounds(tool.readout, rows)
            qtbot.mouseClick(tool.copy_button, Qt.MouseButton.LeftButton)
            assert QApplication.clipboard().text() == tool.readout
            assert '<' not in tool.readout
            _shot(tool, shot_name)
            if rows is INCH_BOUNDS_20_30_40:
                tool.resize(240, 320)
                _shot(tool, 'narrow_inch')
            texts.append(tool.readout)
        assert len(set(texts)) == 3
    finally:
        _teardown(tool)


def test_copy_refresh_error_and_esc(qtbot, monkeypatch):
    first = _box(20.0, 30.0, 40.0)
    second = _box(10.0, 10.0, 10.0)
    tool = _panel(qtbot, first)
    try:
        qtbot.mouseClick(tool.part_button, Qt.MouseButton.LeftButton)
        qtbot.mouseClick(tool.copy_button, Qt.MouseButton.LeftButton)
        assert QApplication.clipboard().text() == tool.readout
        _assert_bounds(tool.readout, MM_BOUNDS_20_30_40)

        # Offscreen Qt often does not report hasFocus(); the Tab chain
        # is still the product path (Copy → Part, Shift+Tab reverse).
        assert tool.copy_button.focusPolicy() != Qt.FocusPolicy.NoFocus
        assert tool.part_button.focusPolicy() != Qt.FocusPolicy.NoFocus
        assert tool.focusPolicy() == Qt.FocusPolicy.StrongFocus

        def _walk(start, step, target):
            widget = start
            for _ in range(32):
                widget = step(widget)
                if widget is target:
                    return True
                if widget is start or widget is None:
                    return False
            return False

        assert _walk(
            tool.copy_button, lambda w: w.nextInFocusChain(), tool.part_button,
        )
        assert _walk(
            tool.part_button,
            lambda w: w.previousInFocusChain(),
            tool.copy_button,
        )
        qtbot.keyClick(tool.copy_button, Qt.Key.Key_Tab)
        qtbot.keyClick(tool.part_button, Qt.Key.Key_Backtab)

        assert tool.bind_part(second) is True
        assert _bounds_rows(tool.readout)[0] == 'Size X (world axes): 10.000 mm'
        assert 'Size X (world axes): 20.000 mm' not in tool.readout

        empty = _empty()
        assert empty.bbox_si() == ((0.0, 0.0, 0.0), (0.0, 0.0, 0.0))
        assert tool.bind_part(empty) is True
        assert tool.readout == ''
        assert tool._status.text() == EMPTY_BOUNDS_NOTICE
        assert tool._status.text() == NO_BOUNDS
        assert tool._status.isVisible()
        _shot(tool, 'error')

        tool.setFocus()
        qtbot.keyClick(tool, Qt.Key.Key_Escape)
        assert tool.readout == ''
        assert tool._status.text() == ''
        assert not tool._showing_part

        class _Failed:
            def part_lines(self):
                raise MeasureError('build_failed', BUILD_FAILED_BOOM)

        tool.set_measurer(_Failed(), units=UnitSystem('mm', 'degree'))
        qtbot.mouseClick(tool.part_button, Qt.MouseButton.LeftButton)
        assert tool.readout == ''
        assert tool._status.text() == BUILD_FAILED_BOOM

        broken = _box(20.0, 30.0, 40.0)
        monkeypatch.setattr(
            broken, 'bbox_si',
            lambda: ((float('nan'), 0.0, 0.0), (0.02, 0.03, 0.04)),
        )
        tool.set_measurer(
            PartMeasurer(broken), units=UnitSystem('mm', 'degree'),
        )
        qtbot.mouseClick(tool.part_button, Qt.MouseButton.LeftButton)
        assert 'nan' not in tool.readout.lower()
        assert 'inf' not in tool.readout.lower()
        assert 'Size X (world axes):' not in tool.readout
        assert tool._status.isVisible()
        if 'Volume:' in tool.readout:
            assert tool._status.text() == PARTIAL_BOUNDS_NOTICE
            assert tool._status.text() == PARTIAL_BOUNDS
        else:
            assert BOUNDS_UNAVAILABLE == UNAVAILABLE_BOUNDS_NOTICE
            assert tool._status.text() == (
                'OpenCASCADE is not available, so this measurement cannot '
                'be computed.'
            )
        assert math.isnan(broken.bbox_si()[0][0])
    finally:
        _teardown(tool)


def test_source_and_undo_unchanged(qtbot):
    part = _box(20.0, 30.0, 40.0)
    undo = list(part._undo_stack)
    redo = list(part._redo_stack)
    features = list(part.features)
    names = tuple(node.name for node in part.features)
    bbox = part.bbox_si()
    tool = _panel(qtbot, part)
    try:
        qtbot.mouseClick(tool.part_button, Qt.MouseButton.LeftButton)
        qtbot.mouseClick(tool.copy_button, Qt.MouseButton.LeftButton)
        assert tool.bind_part(part) is True
        tool.setFocus()
        qtbot.keyClick(tool, Qt.Key.Key_Escape)
        assert list(part._undo_stack) == undo
        assert list(part._redo_stack) == redo
        assert list(part.features) == features
        assert tuple(node.name for node in part.features) == names
        assert part.bbox_si() == bbox
        assert part.n_features == len(features)
    finally:
        _teardown(tool)


def test_mass_success_keeps_partial_bounds_warning(qtbot, monkeypatch):
    from kenforma.ui import measure_tool as module

    part = _box(20.0, 30.0, 40.0)
    monkeypatch.setattr(
        module, 'mass_properties',
        lambda _part, density=None: MassProperties(
            8000.0, 2800.0, (10.0, 15.0, 20.0), None,
        ),
    )
    tool = _panel(qtbot, part)
    try:
        monkeypatch.setattr(
            part, 'bbox_si',
            lambda: ((0.0, 0.0, 0.0), (0.0, 0.0, 0.0)),
        )
        qtbot.mouseClick(tool.part_button, Qt.MouseButton.LeftButton)
        assert 'Volume:' in tool.readout
        assert 'Surface area:' in tool.readout
        assert 'Centre of mass:' in tool.readout
        assert 'Size X (world axes):' not in tool.readout
        assert tool._status.text() == PARTIAL_BOUNDS_NOTICE
        assert tool._status.text() == PARTIAL_BOUNDS
        assert tool._status.isVisible()
        assert tool.copy_button.isEnabled()
        _shot(tool, 'partial')

        monkeypatch.setattr(
            part, 'bbox_si',
            lambda: ((float('nan'), 0.0, 0.0), (0.02, 0.03, 0.04)),
        )
        assert tool.bind_part(part) is True
        assert 'Volume:' in tool.readout
        assert 'nan' not in tool.readout.lower()
        assert 'Size X (world axes):' not in tool.readout
        assert tool._status.text() == PARTIAL_BOUNDS_NOTICE
        assert tool._status.isVisible()
    finally:
        _teardown(tool)


def test_same_object_bind_refreshes_part_and_units(qtbot):
    part = _box(20.0, 30.0, 40.0)
    tool = _panel(qtbot, part)
    try:
        qtbot.mouseClick(tool.part_button, Qt.MouseButton.LeftButton)
        _assert_bounds(tool.readout, MM_BOUNDS_20_30_40)
        part._units = UnitSystem('inch', 'degree')
        assert tool.bind_part(part) is True
        _assert_bounds(tool.readout, INCH_BOUNDS_20_30_40)
        size_x = next(
            line for line in tool.readout.splitlines()
            if line.startswith('Size X (world axes):')
        )
        assert size_x.endswith(' in')
        assert 'mm' not in size_x
        before = tool.readout
        part.set_pose(0 * mm, 0 * mm, 0 * mm, rz=45 * degree)
        assert tool.bind_part(part) is True
        assert tool.readout != before
        assert _bounds_rows(tool.readout) != INCH_BOUNDS_20_30_40
        assert len(_bounds_rows(tool.readout)) == 5
        assert 'Size X (world axes):' in tool.readout
    finally:
        _teardown(tool)


@pytest.mark.xdist_group('real_display_focus')
def test_columns_align_and_overflow_is_reachable(qtbot):
    part = _box(20.0, 30.0, 40.0, ox=-12345.0, oy=-6789.0)
    undo = list(part._undo_stack)
    redo = list(part._redo_stack)
    features = list(part.features)
    bbox = part.bbox_si()
    tool = _panel(qtbot, part)
    try:
        qtbot.mouseClick(tool.part_button, Qt.MouseButton.LeftButton)
        _assert_bounds(tool.readout, LONG_SIGNED_BOUNDS)
        assert tool.readout_label.text() == tool.readout
        assert '…' not in tool.readout
        assert '...' not in tool.readout
        assert '<' not in tool.readout

        values = _named_labels(tool, 'measureReadoutValue')
        names = _named_labels(tool, 'measureReadoutName')
        assert len(values) >= 5
        assert len(names) == len(values)
        _flush(tool)
        compact = tool.readout_label.findChild(QWidget, 'measureReadoutCompact')
        coords = tool.readout_label.findChild(
            QWidget, 'measureReadoutCoordinates')
        assert compact is not None
        assert coords is not None
        size_values = _group_values(names, values, 'Size ')
        coord_values = _group_values(names, values, 'Min ', 'Max ')
        assert len(size_values) == 3
        assert len(coord_values) == 2
        compact_lefts = {
            value.mapTo(compact, value.rect().topLeft()).x()
            for value in size_values
        }
        compact_widths = {value.width() for value in size_values}
        assert len(compact_lefts) == 1
        assert len(compact_widths) == 1
        coord_lefts = {
            value.mapTo(coords, value.rect().topLeft()).x()
            for value in coord_values
        }
        coord_widths = {value.width() for value in coord_values}
        assert len(coord_lefts) == 1
        assert len(coord_widths) == 1
        assert compact.width() < coords.width()
        size_right = size_values[0].mapTo(
            tool.readout_label, size_values[0].rect().topRight(),
        ).x()
        coord_right = coord_values[0].mapTo(
            tool.readout_label, coord_values[0].rect().topRight(),
        ).x()
        assert size_right < coord_right
        for name, value in zip(names, values):
            if name.parentWidget() is value.parentWidget():
                assert name.geometry().right() <= value.geometry().left()
        for value in values:
            assert value.alignment() & Qt.AlignmentFlag.AlignRight
            _assert_resolved_tabular(value)
            assert not value.wordWrap()
            flags = value.textInteractionFlags()
            assert flags & Qt.TextInteractionFlag.TextSelectableByMouse
        min_value = coord_values[0].text()
        max_value = coord_values[1].text()
        assert min_value == '-12345.000, -6789.000, 0.000 mm'
        assert max_value == '-12325.000, -6759.000, 40.000 mm'

        scroll = _readout_scroll(tool)
        assert scroll is not None
        tool.resize(240, 280)
        _flush(tool)
        bar = scroll.horizontalScrollBar()
        assert bar.maximum() > 0
        _shot(tool, 'long_signed')

        before = bar.value()
        scroll.setFocus(Qt.FocusReason.TabFocusReason)
        _flush(tool)
        qtbot.keyClick(scroll, Qt.Key.Key_Right)
        qtbot.keyClick(scroll, Qt.Key.Key_Right)
        _flush(tool)
        assert bar.value() > before

        qtbot.mouseClick(tool.copy_button, Qt.MouseButton.LeftButton)
        copied = QApplication.clipboard().text()
        assert copied == tool.readout
        assert copied == tool.readout_label.text()
        _assert_bounds(copied, LONG_SIGNED_BOUNDS)

        scroll.setFocus(Qt.FocusReason.TabFocusReason)
        _shot(tool, 'focus_readout')
        assert _tab_destination(qtbot, scroll) is tool.copy_button
        tool.copy_button.setFocus(Qt.FocusReason.TabFocusReason)
        _shot(tool, 'focus_copy')
        assert _tab_destination(qtbot, tool.copy_button) is tool.part_button
        tool.part_button.setFocus(Qt.FocusReason.TabFocusReason)
        _shot(tool, 'focus_part')
        assert _tab_destination(
            qtbot, tool.part_button, reverse=True,
        ) is tool.copy_button

        tool.setFocus()
        qtbot.keyClick(tool, Qt.Key.Key_Escape)
        assert tool.readout == ''
        assert tool.readout_label.text() == ''
        assert not tool._showing_part
        assert list(part._undo_stack) == undo
        assert list(part._redo_stack) == redo
        assert list(part.features) == features
        assert part.bbox_si() == bbox
    finally:
        _teardown(tool)
