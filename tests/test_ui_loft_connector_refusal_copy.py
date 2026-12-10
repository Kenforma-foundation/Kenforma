"""
tests/test_ui_loft_connector_refusal_copy.py
===========================================
Grammatical loft-connector type refusals, and Apply focus on the
offending connector cell.

Copy pins are exact literals written here — not the imported
CONNECTOR_MUST_BE_POINT constant. Focus tests show a real dialog in
Connectors mode. UXC reviews wording and focus in futuristic_blue
and ubuntu_purple; this file does not author a UXC verdict.

Offscreen screenshots: /tmp/batch-l4-loft-refusal-*.png
"""

from __future__ import annotations

import os

import pytest

from ._qt import require_qt

require_qt()

from PyQt6.QtCore import QEvent                                    # noqa: E402
from PyQt6.QtGui import QPalette                                   # noqa: E402
from PyQt6.QtWidgets import QApplication, QPushButton              # noqa: E402

from kenforma.ui.picking import Refusal                            # noqa: E402
from kenforma.ui.product_loft_options import (                     # noqa: E402
    CONNECTOR_LIMIT,
    MAX_CONNECTORS,
    ConnectorPoint,
    LoftAdvancedWrite,
    apply_loft_advanced,
    parse_loft_advanced,
)
from kenforma.ui.product_loft_options_dialog import (              # noqa: E402
    LoftOptionsDialog,
)
from kenforma.ui.theme import (                                    # noqa: E402
    PALETTE_A_NAME,
    PALETTE_B_NAME,
    current_theme,
    set_current_theme,
)
from tests.test_ui_loft_options_panel import (                     # noqa: E402
    _HEADER,
    _LIVE,
    _ZERO,
    _host,
    _run,
)


_FIX = 'Pick a sketch point or vertex.'
_SHOT = '/tmp/batch-l4-loft-refusal-{palette}.png'


@pytest.fixture
def qapp():
    yield QApplication.instance() or QApplication([])


def _c2_source(binding: str) -> str:
    return _HEADER + binding + "part.loft(s0, s1, name='Duct')\n"


def _c2_write(source, part):
    return LoftAdvancedWrite(
        name='Duct',
        connectors=((
            ConnectorPoint(kind='name', name='C2'),
            ConnectorPoint(kind='name', name='C2'),
        ),),
        live_sketches=_LIVE,
        snapshot_source=source,
        part=part,
    )


def _assert_type_refusal(got, message: str) -> None:
    assert isinstance(got, Refusal)
    assert got.message == message
    assert str(got) == message + ' ' + _FIX


def _apply_c2(binding: str):
    source = _c2_source(binding)
    original = source
    part = _run(source)
    got = apply_loft_advanced(source, _c2_write(source, part))
    assert source == original
    return got, source, part, original


def _snapshot_app(app):
    return app.styleSheet(), QPalette(app.palette()), current_theme()


def _assert_app_unchanged(app, sheet, palette, theme) -> None:
    assert app.styleSheet() == sheet
    assert app.palette() == palette
    assert current_theme().name == theme.name


def _close_dialog(dlg) -> None:
    if dlg is None:
        return
    dlg.close()
    dlg.deleteLater()
    QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete.value)


def _focus_is_table(dlg, focus) -> bool:
    if focus is None:
        return False
    if focus is dlg._error:
        return False
    return focus is dlg._table or dlg._table.isAncestorOf(focus)


def test_connector_line_refusal_copy():
    binding = (
        '_lines = []\n'
        '@part.sketch(part.XY_plane, name="hold")\n'
        'def hold(sk):\n'
        '    p = sk.point(0 * mm, 0 * mm, name="hp")\n'
        '    q = sk.point(10 * mm, 0 * mm, name="hq")\n'
        '    _lines.append(sk.line(p, q, name="C2"))\n'
        '    return sk\n'
        'hold()\n'
        'C2 = _lines[0]\n'
    )
    got, source, _part, original = _apply_c2(binding)
    _assert_type_refusal(
        got,
        "Connector 'C2' must be a sketch point or vertex; got a line.",
    )
    assert source == original


def test_connector_int64_refusal_copy():
    pytest.importorskip(
        'numpy',
        reason='numpy is required for the int64 connector copy pin',
    )
    got, source, _part, original = _apply_c2(
        'import numpy\nC2 = numpy.int64(3)\n')
    _assert_type_refusal(
        got,
        "Connector 'C2' must be a sketch point or vertex; got a number.",
    )
    assert source == original


def test_connector_uint8_refusal_copy():
    pytest.importorskip(
        'numpy',
        reason='numpy is required for the uint8 connector copy pin',
    )
    got, source, _part, original = _apply_c2(
        'import numpy\nC2 = numpy.uint8(3)\n')
    _assert_type_refusal(
        got,
        "Connector 'C2' must be a sketch point or vertex; got a number.",
    )
    assert source == original


def test_connector_ndarray_refusal_copy():
    pytest.importorskip(
        'numpy',
        reason='numpy is required for the ndarray connector copy pin',
    )
    got, source, _part, original = _apply_c2(
        'import numpy\nC2 = numpy.zeros(2)\n')
    _assert_type_refusal(
        got,
        "Connector 'C2' must be a sketch point or vertex; "
        'got a list of values.',
    )
    assert source == original


def test_connector_none_refusal_copy():
    got, source, _part, original = _apply_c2('C2 = None\n')
    _assert_type_refusal(
        got,
        "Connector 'C2' is empty; it must be a point.",
    )
    assert source == original


def test_connector_unbound_refusal_copy():
    got, source, _part, original = _apply_c2('')
    _assert_type_refusal(
        got,
        "Connector 'C2' must be a sketch point or vertex; "
        "got no value named 'C2' at this loft.",
    )
    assert source == original


def test_connector_unusable_point_refusal_copy():
    binding = (
        'from types import SimpleNamespace\n'
        "C2 = SimpleNamespace("
        "entity_type=type('E', (), {'name': 'POINT'})())\n"
    )
    got, source, _part, original = _apply_c2(binding)
    _assert_type_refusal(
        got,
        "Connector 'C2' must be a sketch point or vertex; "
        'got a point that the loft cannot use.',
    )
    assert source == original


def test_connector_quoted_string_refusal_copy():
    got, source, _part, original = _apply_c2("C2 = 'not a point'\n")
    _assert_type_refusal(
        got,
        "Connector 'C2' must be a sketch point or vertex; got a string.",
    )
    assert source == original


def test_connector_prefix_fail_refusal_copy():
    part = _run(_HEADER + "part.loft(s0, s1, name='Duct')\n")
    source = _HEADER + "C2 = 1 / 0\npart.loft(s0, s1, name='Duct')\n"
    original = source
    got = apply_loft_advanced(source, _c2_write(source, part))
    _assert_type_refusal(
        got,
        "Connector 'C2' must be a sketch point or vertex; "
        'got a value that the loft cannot use.',
    )
    assert source == original


def test_connector_arc_refusal_copy():
    binding = (
        'from types import SimpleNamespace\n'
        "C2 = SimpleNamespace("
        "entity_type=type('E', (), {'name': 'ARC'})())\n"
    )
    got, source, _part, original = _apply_c2(binding)
    _assert_type_refusal(
        got,
        "Connector 'C2' must be a sketch point or vertex; got an arc.",
    )
    assert source == original


def test_connector_dict_refusal_copy():
    got, source, _part, original = _apply_c2('C2 = {}\n')
    _assert_type_refusal(
        got,
        "Connector 'C2' must be a sketch point or vertex; "
        "got a value that isn't a point.",
    )
    assert source == original


def test_connector_user_class_refusal_copy():
    got, source, _part, original = _apply_c2(
        'class WeirdWidget:\n    pass\nC2 = WeirdWidget()\n')
    _assert_type_refusal(
        got,
        "Connector 'C2' must be a sketch point or vertex; "
        "got a value that isn't a point.",
    )
    assert source == original


def test_connector_bool_refusal_copy():
    got, source, _part, original = _apply_c2('C2 = True\n')
    _assert_type_refusal(
        got,
        "Connector 'C2' must be a sketch point or vertex; "
        "got a value that isn't a point.",
    )
    assert source == original


def test_connector_empty_class_instance_refusal_copy():
    got, source, _part, original = _apply_c2(
        'class Empty:\n    pass\nC2 = Empty()\n')
    _assert_type_refusal(
        got,
        "Connector 'C2' must be a sketch point or vertex; "
        "got a value that isn't a point.",
    )
    assert source == original
    assert 'is empty' not in str(got)


def _line_c2_source() -> str:
    return _c2_source(
        '_lines = []\n'
        '@part.sketch(part.XY_plane, name="hold")\n'
        'def hold(sk):\n'
        '    p = sk.point(0 * mm, 0 * mm, name="hp")\n'
        '    q = sk.point(10 * mm, 0 * mm, name="hq")\n'
        '    _lines.append(sk.line(p, q, name="C2"))\n'
        '    return sk\n'
        'hold()\n'
        'C2 = _lines[0]\n'
    )


@pytest.mark.xdist_group('real_display_focus')
def test_cell_grammar_refusal_focuses_bad_cell(qapp):
    sheet, palette, theme = _snapshot_app(qapp)
    dialogs = []
    try:
        source = _HEADER + "part.loft(s0, s1, name='Duct')\n"
        original = source
        part = _run(source)
        host = _host(source, part)
        snap = parse_loft_advanced(source, 'Duct')
        assert not isinstance(snap, Refusal)
        from kenforma.ui.app import application_stylesheet

        for name in (PALETTE_A_NAME, PALETTE_B_NAME):
            set_current_theme(name, settings=None)
            qapp.setStyleSheet(application_stylesheet(current_theme()))
            dlg = LoftOptionsDialog(
                host, snapshot=snap, live_sketches=_LIVE, part=part)
            dialogs.append(dlg)
            dlg.set_connectors([(_ZERO, _ZERO), (_ZERO, _ZERO)])
            dlg._table.item(1, 0).setText('1, 2, 3 mm')
            dlg._table.setCurrentCell(0, 1)
            dlg._apply_theme()
            dlg.show()
            QApplication.processEvents()
            dlg._apply_btn.click()
            QApplication.processEvents()
            assert dlg.committed() is False
            assert dlg._error.isVisible()
            assert dlg._table.currentRow() == 1
            assert dlg._table.currentColumn() == 0
            focus = QApplication.focusWidget()
            assert focus is not dlg._error
            assert _focus_is_table(dlg, focus)
            assert dlg._table.accessibleDescription() == dlg._error.text()
            assert host._editor.text() == original
            assert host._editor.replace_calls == []
            assert host._dirty is False
            assert host.reruns == 0
            assert host._source_undo.can_undo is False
            path = _SHOT.format(palette=name)
            grabbed = dlg.grab()
            assert not grabbed.isNull(), name
            assert grabbed.save(path), path
            assert os.path.isfile(path) and os.path.getsize(path) > 0
        for dlg in dialogs:
            _close_dialog(dlg)
        dialogs.clear()
        set_current_theme(theme, settings=None)
        qapp.setStyleSheet(sheet)
        qapp.setPalette(palette)
        _assert_app_unchanged(qapp, sheet, palette, theme)
    finally:
        for dlg in dialogs:
            _close_dialog(dlg)
        set_current_theme(theme, settings=None)
        qapp.setStyleSheet(sheet)
        qapp.setPalette(palette)


@pytest.mark.xdist_group('real_display_focus')
def test_named_connector_type_refusal_focuses_name_cell(qapp):
    sheet, palette, theme = _snapshot_app(qapp)
    dlg = None
    try:
        source = _line_c2_source()
        original = source
        part = _run(source)
        host = _host(source, part)
        snap = parse_loft_advanced(source, 'Duct')
        assert not isinstance(snap, Refusal)
        dlg = LoftOptionsDialog(
            host, snapshot=snap, live_sketches=_LIVE, part=part)
        dlg.set_connectors([
            (_ZERO, _ZERO),
            (ConnectorPoint(kind='name', name='C2'), _ZERO),
        ])
        dlg._table.setCurrentCell(0, 1)
        dlg.show()
        QApplication.processEvents()
        assert dlg.apply_advanced() is False
        assert dlg._error.isVisible()
        assert dlg._error.text() == (
            "Connector 'C2' must be a sketch point or vertex; got a line. "
            'Pick a sketch point or vertex.')
        assert dlg._table.currentRow() == 1
        assert dlg._table.currentColumn() == 0
        focus = QApplication.focusWidget()
        assert focus is not dlg._error
        assert _focus_is_table(dlg, focus)
        assert dlg._table.accessibleDescription() == dlg._error.text()
        assert host._editor.text() == original
        assert host._editor.replace_calls == []
        assert host._dirty is False
        assert host.reruns == 0
        assert host._source_undo.can_undo is False
        _assert_app_unchanged(qapp, sheet, palette, theme)
    finally:
        _close_dialog(dlg)
        set_current_theme(theme, settings=None)
        qapp.setStyleSheet(sheet)
        qapp.setPalette(palette)


@pytest.mark.xdist_group('real_display_focus')
def test_none_connector_type_refusal_focuses_name_cell(qapp):
    sheet, palette, theme = _snapshot_app(qapp)
    dlg = None
    try:
        source = _c2_source('C2 = None\n')
        original = source
        part = _run(source)
        host = _host(source, part)
        snap = parse_loft_advanced(source, 'Duct')
        assert not isinstance(snap, Refusal)
        dlg = LoftOptionsDialog(
            host, snapshot=snap, live_sketches=_LIVE, part=part)
        dlg.set_connectors([
            (_ZERO, _ZERO),
            (ConnectorPoint(kind='name', name='C2'), _ZERO),
        ])
        dlg._table.setCurrentCell(0, 1)
        dlg.show()
        QApplication.processEvents()
        assert dlg.apply_advanced() is False
        assert dlg._error.isVisible()
        assert dlg._error.text() == (
            "Connector 'C2' is empty; it must be a point. "
            'Pick a sketch point or vertex.')
        assert dlg._table.currentRow() == 1
        assert dlg._table.currentColumn() == 0
        focus = QApplication.focusWidget()
        assert focus is not dlg._error
        assert _focus_is_table(dlg, focus)
        assert dlg._table.accessibleDescription() == dlg._error.text()
        assert host._editor.text() == original
        assert host._editor.replace_calls == []
        assert host._dirty is False
        assert host.reruns == 0
        _assert_app_unchanged(qapp, sheet, palette, theme)
    finally:
        _close_dialog(dlg)
        set_current_theme(theme, settings=None)
        qapp.setStyleSheet(sheet)
        qapp.setPalette(palette)


@pytest.mark.xdist_group('real_display_focus')
def test_stale_refused_cell_does_not_steal_focus_on_row_limit(qapp):
    sheet, palette, theme = _snapshot_app(qapp)
    dlg = None
    try:
        source = _HEADER + "part.loft(s0, s1, name='Duct')\n"
        original = source
        part = _run(source)
        host = _host(source, part)
        snap = parse_loft_advanced(source, 'Duct')
        assert not isinstance(snap, Refusal)
        dlg = LoftOptionsDialog(
            host, snapshot=snap, live_sketches=_LIVE, part=part)
        dlg.set_connectors([(_ZERO, _ZERO)] * MAX_CONNECTORS)
        dlg._table.item(1, 0).setText('1, 2, 3 mm')
        dlg._table.setCurrentCell(0, 1)
        dlg.show()
        QApplication.processEvents()
        dlg._apply_btn.click()
        QApplication.processEvents()
        assert dlg.committed() is False
        assert dlg._table.currentRow() == 1
        assert dlg._table.currentColumn() == 0
        dlg._table.item(1, 0).setText('0, 0')
        dlg._table.setCurrentCell(0, 1)
        QApplication.processEvents()
        add = dlg.findChild(QPushButton, 'loftAdvancedConnectorAdd')
        assert add is not None
        add.click()
        QApplication.processEvents()
        assert CONNECTOR_LIMIT.format(max=MAX_CONNECTORS) in dlg._error.text()
        assert dlg._table.currentRow() == 0
        assert dlg._table.currentColumn() == 1
        assert dlg._refused_cell is None
        assert host._editor.text() == original
        assert host._editor.replace_calls == []
        assert host._dirty is False
        assert host.reruns == 0
        _assert_app_unchanged(qapp, sheet, palette, theme)
    finally:
        _close_dialog(dlg)
        set_current_theme(theme, settings=None)
        qapp.setStyleSheet(sheet)
        qapp.setPalette(palette)
