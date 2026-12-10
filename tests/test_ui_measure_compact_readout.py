"""
tests/test_ui_measure_compact_readout.py
=======================================
Narrow Measure dock: Size X/Y/Z stay in the viewport at scroll zero
when min/max world coordinates are long and negative.

A 240 px panel with the existing large-negative AABB fixture must show
every Size label and its complete value inside the scroll viewport.
Long corners remain complete, selectable, and Copy-identical; they
scroll into view with real arrow-key events. The panel does not write
the part or push undo.

Offscreen grabs land at ``/tmp/batch-h-measure-*.png``.
"""

from __future__ import annotations

import os

import pytest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from ._qt import require_qt  # noqa: E402

require_qt()

from PyQt6.QtCore import QRect, Qt                         # noqa: E402
from PyQt6.QtGui import QFontDatabase, QFontInfo, QFontMetrics  # noqa: E402
from PyQt6.QtTest import QTest                             # noqa: E402
from PyQt6.QtWidgets import QApplication, QWidget          # noqa: E402

from kenforma.ui.app import application_stylesheet         # noqa: E402
from kenforma.ui.measure_tool import (                     # noqa: E402
    MeasureTool, PartMeasurer, _TABULAR_FAMILIES,
)
from kenforma.ui.theme import PALETTE_A, PALETTE_B, set_current_theme  # noqa: E402
from kenforma.units import UnitSystem                      # noqa: E402

from tests.test_ui_product_bounds import (                 # noqa: E402
    INCH_BOUNDS_20_30_40, LONG_SIGNED_BOUNDS,
    METRE_BOUNDS_20_30_40, MM_BOUNDS_20_30_40,
    _assert_bounds, _assert_resolved_tabular, _box, _flush,
    _group_values, _named_labels, _panel, _readout_scroll,
    _tab_destination, _teardown,
)


def _shot_h(tool, name: str) -> str:
    _flush(tool)
    path = f'/tmp/batch-h-measure-{name}.png'
    grabbed = tool.grab()
    assert not grabbed.isNull()
    assert grabbed.save(path), path
    assert os.path.isfile(path) and os.path.getsize(path) > 0
    return path


def _model_snapshot(part):
    return (
        list(part._undo_stack),
        list(part._redo_stack),
        list(part.features),
        tuple(node.name for node in part.features),
        part.bbox_si(),
        part.n_features,
        getattr(part, '_face_registry_dirty', None),
        getattr(part, '_undo_group_dirty', None),
    )


def _mapped_rect(widget, target) -> QRect:
    origin = widget.mapTo(target, widget.rect().topLeft())
    return QRect(origin, widget.size())


def _fully_in_viewport(widget, viewport) -> bool:
    assert widget.width() > 0 and widget.height() > 0
    mapped = _mapped_rect(widget, viewport)
    return viewport.rect().contains(mapped)


def _size_widgets(tool):
    names = _named_labels(tool, 'measureReadoutName')
    values = _named_labels(tool, 'measureReadoutValue')
    size_names = [
        name for name in names if name.text().startswith('Size ')
    ]
    size_values = _group_values(names, values, 'Size ')
    return size_names, size_values


def _coord_widgets(tool):
    names = _named_labels(tool, 'measureReadoutName')
    values = _named_labels(tool, 'measureReadoutValue')
    coord_names = [
        name for name in names
        if name.text().startswith('Min ') or name.text().startswith('Max ')
    ]
    coord_values = _group_values(names, values, 'Min ', 'Max ')
    return coord_names, coord_values


def _arrow_until_stop(qtbot, tool, scroll, key, *, limit=80):
    """Drive ``key`` until the horizontal bar stops. No setValue."""
    bar = scroll.horizontalScrollBar()
    last = bar.value()
    moved = False
    for _ in range(limit):
        qtbot.keyClick(scroll, key)
        _flush(tool)
        now = bar.value()
        if now != last:
            moved = True
            last = now
            continue
        break
    return bar.value(), moved


@pytest.fixture(autouse=True)
def _default_chrome(qapp):
    """Each pin starts from the platform font and no app sheet.

    The 240 px pins are sized for the default chrome. A test elsewhere on
    the same worker that leaves a larger app font (14 pt gives 26 px rows
    in a 144 px viewport) or an app sheet behind made them fail on hw.
    """
    app = qapp
    font, sheet = app.font(), app.styleSheet()
    app.setFont(QFontDatabase.systemFont(QFontDatabase.SystemFont.GeneralFont))
    app.setStyleSheet('')
    try:
        yield
    finally:
        app.setStyleSheet(sheet)
        app.setFont(font)


def _assert_size_fully_visible(tool) -> None:
    scroll = _readout_scroll(tool)
    viewport = scroll.viewport()
    size_names, size_values = _size_widgets(tool)
    assert len(size_names) == 3
    assert len(size_values) == 3
    for widget in (*size_names, *size_values):
        assert widget.isVisible()
        assert _fully_in_viewport(widget, viewport), (
            f'{widget.objectName()} {widget.text()!r} mapped='
            f'{_mapped_rect(widget, viewport)} vp={viewport.rect()}'
        )
    assert size_names[0].text() == 'Size X (world axes):'
    assert size_names[1].text() == 'Size Y (world axes):'
    assert size_names[2].text() == 'Size Z (world axes):'


@pytest.mark.xdist_group('real_display_focus')
def test_size_xyz_fully_visible_at_240px_scroll_zero(qtbot):
    part = _box(20.0, 30.0, 40.0, ox=-12345.0, oy=-6789.0)
    before = _model_snapshot(part)
    tool = _panel(qtbot, part)
    try:
        qtbot.mouseClick(tool.part_button, Qt.MouseButton.LeftButton)
        _assert_bounds(tool.readout, LONG_SIGNED_BOUNDS)
        assert tool.readout_label.text() == tool.readout
        assert '…' not in tool.readout
        assert '...' not in tool.readout
        tool.resize(240, 320)
        _flush(tool)
        scroll = _readout_scroll(tool)
        assert scroll.horizontalScrollBar().value() == 0
        assert scroll.verticalScrollBar().value() == 0
        _assert_size_fully_visible(tool)
        _, size_values = _size_widgets(tool)
        assert [value.text() for value in size_values] == [
            '20.000 mm', '30.000 mm', '40.000 mm',
        ]
        _coord_names, coord_values = _coord_widgets(tool)
        assert coord_values[0].text() == '-12345.000, -6789.000, 0.000 mm'
        assert coord_values[1].text() == '-12325.000, -6759.000, 40.000 mm'
        compact = tool.readout_label.findChild(
            QWidget, 'measureReadoutCompact')
        coords = tool.readout_label.findChild(
            QWidget, 'measureReadoutCoordinates')
        assert compact is not None and coords is not None
        assert compact.width() < coords.width()
        assert scroll.horizontalScrollBar().maximum() > 0
        _shot_h(tool, 'narrow-default')
        assert _model_snapshot(part) == before
    finally:
        _teardown(tool)


@pytest.mark.xdist_group('real_display_focus')
def test_normal_fractional_and_unit_readouts(qtbot):
    cases = (
        (UnitSystem('mm', 'degree'), MM_BOUNDS_20_30_40, '20.000 mm', 'mm'),
        (UnitSystem('inch', 'degree'), INCH_BOUNDS_20_30_40, '0.787 in', 'inch'),
        (UnitSystem('m', 'degree'), METRE_BOUNDS_20_30_40, '0.0200 m', 'metre'),
    )
    part = _box(20.0, 30.0, 40.0)
    before = _model_snapshot(part)
    tool = None
    try:
        for units, rows, size_x, shot in cases:
            _teardown(tool)
            tool = MeasureTool(PartMeasurer(part), units=units)
            qtbot.addWidget(tool)
            tool.resize(240, 320)
            tool.show()
            qtbot.mouseClick(tool.part_button, Qt.MouseButton.LeftButton)
            _assert_bounds(tool.readout, rows)
            _flush(tool)
            _assert_size_fully_visible(tool)
            _, size_values = _size_widgets(tool)
            assert size_values[0].text() == size_x
            qtbot.mouseClick(tool.copy_button, Qt.MouseButton.LeftButton)
            copied = QApplication.clipboard().text()
            assert copied == tool.readout
            _assert_bounds(copied, rows)
            _shot_h(tool, f'narrow-{shot}')
        assert _model_snapshot(part) == before
    finally:
        _teardown(tool)


@pytest.mark.xdist_group('real_display_focus')
def test_keyboard_scroll_reaches_coordinates_and_returns(qtbot):
    part = _box(20.0, 30.0, 40.0, ox=-12345.0, oy=-6789.0)
    before = _model_snapshot(part)
    tool = _panel(qtbot, part)
    try:
        qtbot.mouseClick(tool.part_button, Qt.MouseButton.LeftButton)
        tool.resize(240, 320)
        _flush(tool)
        scroll = _readout_scroll(tool)
        viewport = scroll.viewport()
        bar = scroll.horizontalScrollBar()
        assert bar.value() == 0
        _assert_size_fully_visible(tool)

        scroll.setFocus(Qt.FocusReason.TabFocusReason)
        _flush(tool)
        start = bar.value()
        value, moved = _arrow_until_stop(
            qtbot, tool, scroll, Qt.Key.Key_Right)
        assert moved
        assert value > start
        assert value == bar.maximum()
        _, coord_values = _coord_widgets(tool)
        end = coord_values[-1]
        mapped_end = _mapped_rect(end, viewport)
        assert viewport.rect().intersects(mapped_end)
        assert mapped_end.right() <= viewport.rect().right() + 1
        _shot_h(tool, 'scrolled-coordinates')

        back, back_moved = _arrow_until_stop(
            qtbot, tool, scroll, Qt.Key.Key_Left)
        assert back_moved
        assert back == bar.minimum() == 0
        _assert_size_fully_visible(tool)

        for value_label in _named_labels(tool, 'measureReadoutValue'):
            _assert_resolved_tabular(value_label)
            info = QFontInfo(value_label.font())
            metrics = QFontMetrics(value_label.font())
            families = set(QFontDatabase.families())
            available = [
                name for name in _TABULAR_FAMILIES if name in families
            ]
            assert available or QFontDatabase.systemFont(
                QFontDatabase.SystemFont.FixedFont,
            ).family()
            assert info.fixedPitch() or (
                metrics.horizontalAdvance('0')
                == metrics.horizontalAdvance('8')
            )

        QTest.mouseClick(
            _size_widgets(tool)[1][0], Qt.MouseButton.LeftButton)
        _flush(tool)
        assert _tab_destination(qtbot, scroll) is tool.copy_button
        tool.copy_button.setFocus(Qt.FocusReason.TabFocusReason)
        assert _tab_destination(qtbot, tool.copy_button) is tool.part_button
        tool.part_button.setFocus(Qt.FocusReason.TabFocusReason)
        assert _tab_destination(
            qtbot, tool.part_button, reverse=True,
        ) is tool.copy_button

        qtbot.mouseClick(tool.copy_button, Qt.MouseButton.LeftButton)
        assert QApplication.clipboard().text() == tool.readout
        _assert_bounds(tool.readout, LONG_SIGNED_BOUNDS)

        tool.setFocus()
        qtbot.keyClick(tool, Qt.Key.Key_Escape)
        assert tool.readout == ''
        assert not tool._showing_part
        assert _model_snapshot(part) == before
    finally:
        _teardown(tool)


@pytest.mark.xdist_group('real_display_focus')
def test_themes_narrow_scrolled_and_focus_screenshots(qtbot):
    part = _box(20.0, 30.0, 40.0, ox=-12345.0, oy=-6789.0)
    before = _model_snapshot(part)
    app = QApplication.instance()
    previous = application_stylesheet()
    previous_theme = None
    try:
        from kenforma.ui.theme import current_theme
        previous_theme = current_theme()
    except Exception:
        previous_theme = PALETTE_A
    tool = _panel(qtbot, part)
    try:
        qtbot.mouseClick(tool.part_button, Qt.MouseButton.LeftButton)
        tool.resize(240, 320)
        _flush(tool)
        scroll = _readout_scroll(tool)
        for key, theme in (('a', PALETTE_A), ('b', PALETTE_B)):
            set_current_theme(theme, settings=None)
            app.setStyleSheet(application_stylesheet(theme))
            _flush(tool)
            # Theme QSS can relayout; pin scroll zero then prove sizes.
            qtbot.keyClick(scroll, Qt.Key.Key_Home)
            _flush(tool)
            assert scroll.horizontalScrollBar().value() == 0
            _assert_size_fully_visible(tool)
            _shot_h(tool, f'narrow-{key}')
            scroll.setFocus(Qt.FocusReason.TabFocusReason)
            _flush(tool)
            _shot_h(tool, f'focus-{key}')
            _arrow_until_stop(qtbot, tool, scroll, Qt.Key.Key_Right)
            assert scroll.horizontalScrollBar().value() == (
                scroll.horizontalScrollBar().maximum()
            )
            _shot_h(tool, f'scrolled-{key}')
            _arrow_until_stop(qtbot, tool, scroll, Qt.Key.Key_Left)
            assert scroll.horizontalScrollBar().value() == 0
            _assert_size_fully_visible(tool)
        assert _model_snapshot(part) == before
    finally:
        set_current_theme(previous_theme, settings=None)
        if app is not None:
            app.setStyleSheet(previous)
        _teardown(tool)


@pytest.mark.xdist_group('real_display_focus')
def test_refresh_copy_layout_leave_model_untouched(qtbot):
    part = _box(20.0, 30.0, 40.0, ox=-12345.0, oy=-6789.0)
    before = _model_snapshot(part)
    tool = _panel(qtbot, part)
    try:
        qtbot.mouseClick(tool.part_button, Qt.MouseButton.LeftButton)
        tool.resize(240, 280)
        _flush(tool)
        assert tool.bind_part(part) is True
        qtbot.mouseClick(tool.copy_button, Qt.MouseButton.LeftButton)
        scroll = _readout_scroll(tool)
        scroll.setFocus(Qt.FocusReason.TabFocusReason)
        qtbot.keyClick(scroll, Qt.Key.Key_Right)
        _flush(tool)
        tool.resize(400, 360)
        _flush(tool)
        tool.resize(240, 320)
        _flush(tool)
        scroll.setFocus(Qt.FocusReason.TabFocusReason)
        qtbot.keyClick(scroll, Qt.Key.Key_Home)
        _flush(tool)
        assert scroll.horizontalScrollBar().value() == 0
        _assert_size_fully_visible(tool)
        assert _model_snapshot(part) == before
        _assert_bounds(tool.readout, LONG_SIGNED_BOUNDS)
    finally:
        _teardown(tool)


# #4143 FU1: in a lone run nothing leaks, so dropping _default_chrome
# still passed. These plant the leak the fixture exists for. A class
# fixture is set up before the function-scoped autouse one, so the leak is
# already there when _default_chrome starts, as it is after another file.
_LEAKS = {
    'font_14pt': ('font', 14),
    'sheet_26px': ('sheet', '* { font-size: 26px; }'),
}


def _leak_in_place(app, kind, value):
    if kind == 'font':
        return app.font().pointSize() == value
    return app.styleSheet() == value


@pytest.fixture(scope='class', params=sorted(_LEAKS))
def _leaked_chrome(request):
    app = QApplication.instance()
    font, sheet = app.font(), app.styleSheet()
    kind, value = _LEAKS[request.param]
    if kind == 'font':
        leaked = app.font()
        leaked.setPointSize(value)
        app.setFont(leaked)
    else:
        app.setStyleSheet(value)
    try:
        # The leak is live before any pin runs, so a plant that does
        # nothing cannot leave the pins green (#4148 UI F1).
        assert _leak_in_place(app, kind, value)
        yield request.param
        # _default_chrome put back what it found, not hard-coded defaults.
        assert _leak_in_place(app, kind, value)
    finally:
        app.setStyleSheet(sheet)
        app.setFont(font)


@pytest.mark.xdist_group('real_display_focus')
class TestAChromeLeakFromAnotherFile:
    def test_size_xyz_still_fully_visible_at_240px(self, _leaked_chrome,
                                                   qtbot):
        test_size_xyz_fully_visible_at_240px_scroll_zero(qtbot)

    def test_each_pin_starts_from_default_chrome(self, _leaked_chrome, qapp):
        assert qapp.styleSheet() == ''
        assert qapp.font() == QFontDatabase.systemFont(
            QFontDatabase.SystemFont.GeneralFont)

