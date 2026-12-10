"""
tests/test_ui_measure_compact_stacking.py
========================================
Pin Measure compact-row stacking at a narrow bound, the 80 px clamp,
and ``_overflow_row`` head-list / comma-count routing.

Closes the #3851 UI MEDIUM (narrow-width ``TopToBottom`` untested) and
the two LOW routing survivors (Centre of mass head-list; comma count).
Production ``kenforma/ui/measure_tool.py`` is not edited.

Optional offscreen grabs land at ``/tmp/batch-l3-measure-stack-*.png``.
"""

from __future__ import annotations

import os

import pytest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from ._qt import require_qt  # noqa: E402

require_qt()

from PyQt6.QtCore import QEvent, QRect, Qt                 # noqa: E402
from PyQt6.QtGui import QPalette                           # noqa: E402
from PyQt6.QtWidgets import (                              # noqa: E402
    QApplication, QBoxLayout, QLabel, QScrollArea, QWidget,
)

from kenforma.color import ColorRegistry                   # noqa: E402
from kenforma.part import Material, Part                   # noqa: E402
from kenforma.ui.measure_tool import (                     # noqa: E402
    MeasureTool, _overflow_row,
)
from kenforma.ui.theme import current_theme, set_current_theme  # noqa: E402
from kenforma.units import UnitSystem, mm                  # noqa: E402


_SIZE_VALUES_20_30_40 = ('20.000 mm', '30.000 mm', '40.000 mm')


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


def _flush(tool) -> None:
    app = QApplication.instance()
    if app is not None:
        app.processEvents()
    tool.updateGeometry()
    tool.repaint()
    if app is not None:
        app.processEvents()


def _teardown(tool) -> None:
    """Close, deleteLater, and flush DeferredDelete (#3868 L1)."""
    if tool is None:
        return
    app = QApplication.instance()
    try:
        tool.close()
    except RuntimeError:
        pass
    try:
        tool.deleteLater()
    except RuntimeError:
        pass
    if app is not None:
        QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete.value)
        app.processEvents()


def _panel(part):
    tool = MeasureTool(units=getattr(part, 'units', None))
    tool.resize(400, 320)
    tool.show()
    assert tool.bind_part(part) is True
    return tool


def _readout_scroll(tool):
    return tool.findChild(QScrollArea, 'measureReadoutScroll')


def _compact_host_and_rows(readout):
    host = readout.findChild(QWidget, 'measureReadoutCompact')
    assert host is not None
    layout = host.layout()
    rows = []
    for i in range(layout.count()):
        item = layout.itemAt(i)
        row = item.widget() if item is not None else None
        if row is None:
            continue
        box = row.layout()
        if not isinstance(box, QBoxLayout):
            continue
        name = row.findChild(QLabel, 'measureReadoutName')
        amount = row.findChild(QLabel, 'measureReadoutValue')
        if name is None or amount is None:
            continue
        rows.append((row, box, name, amount))
    assert rows
    return host, rows


def _inline_need(box, name, amount) -> int:
    """Live name and value extents plus the row gap.

    Built from the widgets' sizeHints and the layout spacing, not copied
    from ``_apply_compact_direction``'s three-term sum (name + gap + value).
    """
    extents = [child.sizeHint().width() for child in (name, amount)]
    return sum(extents) + box.spacing()


def _size_x_row(rows):
    for row, box, name, amount in rows:
        if name.text() == 'Size X (world axes):':
            return row, box, name, amount
    raise AssertionError('no Size X compact row')


def _assert_name_before_value(rows) -> None:
    for _row, box, name, amount in rows:
        ordered = []
        for i in range(box.count()):
            item = box.itemAt(i)
            widget = item.widget() if item is not None else None
            if widget is not None:
                ordered.append(widget)
        assert ordered == [name, amount]


def _mapped_rect(widget, target) -> QRect:
    origin = widget.mapTo(target, widget.rect().topLeft())
    return QRect(origin, widget.size())


def _size_value_texts(rows) -> list[str]:
    return [
        amount.text()
        for _row, _box, name, amount in rows
        if name.text().startswith('Size ')
    ]


def _shot(tool, name: str) -> str:
    _flush(tool)
    path = f'/tmp/batch-l3-measure-stack-{name}.png'
    grabbed = tool.grab()
    assert not grabbed.isNull()
    assert grabbed.save(path), path
    assert os.path.isfile(path) and os.path.getsize(path) > 0
    return path


@pytest.mark.parametrize(
    ('label', 'value', 'expected'),
    [
        ('Min (world axes):', '1', True),
        ('Max (world axes):', '1', True),
        ('Centre of mass:', '0.000 mm', True),
        ('Size X:', '1.000, 2.000, 3.000 mm', True),
        ('Size X:', '20.000 mm', False),
        ('Volume:', '1,000.000 mm³', False),
        ('Centre of mass', '0', True),
    ],
)
def test_overflow_row_routes_head_list_and_comma_count(label, value, expected):
    assert _overflow_row(label, value) is expected


@pytest.mark.xdist_group('real_display_focus')
def test_compact_rows_stack_at_bound_80_relax_at_4000_and_clamp(qtbot):
    app = QApplication.instance()
    assert app is not None
    previous_sheet = app.styleSheet()
    previous_palette = QPalette(app.palette())
    previous_theme = current_theme()
    part = _box(20.0, 30.0, 40.0)
    tool = None
    try:
        tool = _panel(part)
        qtbot.mouseClick(tool.part_button, Qt.MouseButton.LeftButton)
        _flush(tool)
        readout = tool.readout_label
        scroll = _readout_scroll(tool)
        viewport = scroll.viewport()

        readout.set_compact_bound(80)
        _flush(tool)
        host, rows = _compact_host_and_rows(readout)

        def _size_rows(rows_):
            return [
                (row, box, name, amount)
                for row, box, name, amount in rows_
                if name.text().startswith('Size ')
            ]

        size_rows = _size_rows(rows)
        if not any(
            box.direction() == QBoxLayout.Direction.TopToBottom
            for _row, box, _name, _amount in size_rows
        ):
            _teardown(tool)
            tool = None
            part = _box(20.0, 30.0, 40.0, ox=-12345.0, oy=-6789.0)
            tool = _panel(part)
            qtbot.mouseClick(tool.part_button, Qt.MouseButton.LeftButton)
            _flush(tool)
            readout = tool.readout_label
            scroll = _readout_scroll(tool)
            viewport = scroll.viewport()
            readout.set_compact_bound(80)
            _flush(tool)
            host, rows = _compact_host_and_rows(readout)
            size_rows = _size_rows(rows)
        assert [
            name.text() for _row, _box, name, _amount in size_rows
        ] == [
            'Size X (world axes):',
            'Size Y (world axes):',
            'Size Z (world axes):',
        ]
        for _row, box, _name, _amount in size_rows:
            assert box.direction() == QBoxLayout.Direction.TopToBottom
            assert box.stretch(1) == 0
            assert box.spacing() == 8
        for _row, box, name, amount in rows:
            if name.text().startswith('Size '):
                continue
            if _inline_need(box, name, amount) > 80:
                assert box.direction() == QBoxLayout.Direction.TopToBottom
                assert box.stretch(1) == 0
        _assert_name_before_value(rows)
        _row, _layout, _name, amount = size_rows[0]
        assert amount.width() > 0 and amount.height() > 0
        mapped = _mapped_rect(amount, viewport)
        assert viewport.rect().contains(mapped), (
            f'stacked value {amount.text()!r} mapped={mapped} '
            f'vp={viewport.rect()}'
        )
        assert _size_value_texts(rows) == list(_SIZE_VALUES_20_30_40)
        _shot(tool, 'stacked-80')

        _row, box, name, amount = _size_x_row(rows)
        need = _inline_need(box, name, amount)
        assert need > 80
        readout.set_compact_bound(need)
        _flush(tool)
        host, rows = _compact_host_and_rows(readout)
        assert host.maximumWidth() == need
        _row, box, name, amount = _size_x_row(rows)
        assert _inline_need(box, name, amount) == need
        assert box.direction() == QBoxLayout.Direction.LeftToRight
        assert box.stretch(1) == 1
        _assert_name_before_value(rows)

        readout.set_compact_bound(need - 1)
        _flush(tool)
        host, rows = _compact_host_and_rows(readout)
        assert host.maximumWidth() == need - 1
        _row, box, name, amount = _size_x_row(rows)
        assert _inline_need(box, name, amount) == need
        assert box.direction() == QBoxLayout.Direction.TopToBottom
        assert box.stretch(1) == 0
        _assert_name_before_value(rows)

        readout.set_compact_bound(4000)
        _flush(tool)
        host, rows = _compact_host_and_rows(readout)
        for _row, box, _name, _amount in rows:
            assert box.direction() == QBoxLayout.Direction.LeftToRight
            assert box.stretch(1) == 1
        _assert_name_before_value(rows)
        assert _size_value_texts(rows) == list(_SIZE_VALUES_20_30_40)
        _shot(tool, 'side-by-side-4000')

        readout.set_compact_bound(10)
        assert host.maximumWidth() == 80
        readout.set_compact_bound(0)
        readout.set_compact_bound(-5)
        assert host.maximumWidth() == 80

        assert app.styleSheet() == previous_sheet
        assert app.palette() == previous_palette
        assert current_theme().name == previous_theme.name
    finally:
        set_current_theme(previous_theme, settings=None)
        app.setStyleSheet(previous_sheet)
        app.setPalette(previous_palette)
        _teardown(tool)
