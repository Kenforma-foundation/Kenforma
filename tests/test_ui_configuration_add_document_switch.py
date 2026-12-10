"""
tests/test_ui_configuration_add_document_switch.py
==================================================
Pin ConfigurationPanel._honor_pending_add_focus so a source-mode Add
never selects a same-named row after the apply callback switches
documents. Display tier. Helpers are copied, not imported, from
``tests/test_ui_configuration_name_recovery.py``.
"""

from __future__ import annotations

import os

import pytest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from ._qt import require_qt                                  # noqa: E402

require_qt()

from PyQt6.QtCore import Qt                                  # noqa: E402
from PyQt6.QtGui import QPalette                             # noqa: E402
from PyQt6.QtTest import QTest                               # noqa: E402
from PyQt6.QtWidgets import QApplication                     # noqa: E402

from kenforma.assembly import Assembly                       # noqa: E402
from kenforma.part import Material, Part                     # noqa: E402
from kenforma.ui.configuration_panel import ConfigurationPanel  # noqa: E402
from kenforma.units import UnitSystem, degree, mm            # noqa: E402

pytestmark = pytest.mark.display


COMPACT_WIDTH = 220
PANEL_HEIGHT = 360

_CUBE_SOURCE = """\
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm

part = Part(
    name='block',
    units=UnitSystem('mm', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)
side = 10.0 * mm
zero = 0.0 * mm

@part.sketch(part.XY_plane, name='pad_profile')
def pad_profile(sk):
    sk.polyline(
        [(zero, zero), (side, zero), (side, side), (zero, side)],
        name='outline',
    )
    return sk

part.extrude(pad_profile, depth=10.0 * mm, name='Pad')
"""


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


@pytest.fixture
def panel(qapp):
    p = ConfigurationPanel()
    yield p
    try:
        p.close()
        p.deleteLater()
    except RuntimeError:
        pass
    QApplication.processEvents()


def _cube(*, thin=True):
    part = Part(
        units=UnitSystem(length=mm, angle=degree),
        name='config_block',
        material=Material.aluminum(),
    )
    zero = 0.0 * mm
    side = 10.0 * mm

    @part.sketch(part.XY_plane, name='pad_profile')
    def pad_profile(sk):
        sk.polyline(
            [(zero, zero), (side, zero), (side, side), (zero, side)],
            name='outline',
        )
        return sk

    part.extrude(pad_profile, depth=10.0 * mm, name='Pad')
    if thin:
        part.add_configuration('Thin')
        part.configure(
            'Thin',
            overrides={'Pad': {'depth': 4.0 * mm}},
        )
    return part


def _bind_source(panel, held):
    def apply_edit(edit):
        held['apply_calls'].append(edit)
        held['undo'].append(held['text'])
        held['text'] = edit.text
        callback = held.get('on_apply')
        if callable(callback):
            callback(edit)
        return held.get('apply_result', True)

    panel.bind_source(lambda: held['text'])
    panel.bind_apply(apply_edit)
    return apply_edit


def _show(panel, width=COMPACT_WIDTH, height=PANEL_HEIGHT):
    panel.setFixedWidth(width)
    panel.resize(width, height)
    panel.show()
    panel.raise_()
    QApplication.processEvents()
    panel._sync_action_layout(force=True)
    QApplication.processEvents()


def _snapshot_app(qapp):
    return qapp.styleSheet(), QPalette(qapp.palette())


def _assert_app_unchanged(qapp, stylesheet, palette):
    assert qapp.styleSheet() == stylesheet
    assert qapp.palette() == palette


def _type_add_name(panel, name: str) -> None:
    panel.begin_add()
    panel._name_edit.clear()
    panel._name_edit.setFocus(Qt.FocusReason.OtherFocusReason)
    QApplication.processEvents()
    QTest.keyClicks(panel._name_edit, name)
    QApplication.processEvents()


@pytest.mark.xdist_group('real_display_focus')
def test_switch_to_document_that_also_has_the_pending_name(panel, qapp):
    stylesheet, palette = _snapshot_app(qapp)
    part = _cube()
    other = Assembly(
        name='stack',
        units=UnitSystem(length=mm, angle=degree),
    )
    other.add_configuration('Collapsed')
    other.add_configuration('Wide')
    held = {'text': _CUBE_SOURCE, 'apply_calls': [], 'undo': []}
    held['on_apply'] = lambda _edit: panel.load(other)
    try:
        _bind_source(panel, held)
        panel.load(part)
        _show(panel)
        _type_add_name(panel, 'Wide')
        assert panel.commit_add() is True
        assert len(held['apply_calls']) == 1
        assert panel.target is other
        # Assembly always keeps Default; creation order on 1c73d976.
        assert panel.row_names() == ('Default', 'Collapsed', 'Wide')
        assert panel.selected_name() is None
        assert panel._name_edit.isHidden() is True
        assert panel._name_edit.hasFocus() is False
        assert QApplication.focusWidget() is not panel._name_edit
        _assert_app_unchanged(qapp, stylesheet, palette)
    finally:
        panel.close()
        panel.deleteLater()
        QApplication.processEvents()


@pytest.mark.xdist_group('real_display_focus')
def test_same_document_add_selects_the_new_row(panel, qapp):
    stylesheet, palette = _snapshot_app(qapp)
    part = _cube()
    held = {'text': _CUBE_SOURCE, 'apply_calls': [], 'undo': []}

    def on_apply(_edit):
        part.add_configuration('Wide')
        panel.load(part)

    held['on_apply'] = on_apply
    try:
        _bind_source(panel, held)
        panel.load(part)
        _show(panel)
        _type_add_name(panel, 'Wide')
        assert panel.commit_add() is True
        assert panel.selected_name() == 'Wide'
        assert panel.row_names().count('Wide') == 1
        _assert_app_unchanged(qapp, stylesheet, palette)
    finally:
        panel.close()
        panel.deleteLater()
        QApplication.processEvents()


@pytest.mark.xdist_group('real_display_focus')
def test_superset_with_extra_does_not_select_pending_name(panel, qapp):
    stylesheet, palette = _snapshot_app(qapp)
    part = _cube()
    extra = _cube()
    extra.add_configuration('Wide')
    extra.add_configuration('Extra')
    held = {'text': _CUBE_SOURCE, 'apply_calls': [], 'undo': []}
    held['on_apply'] = lambda _edit: panel.load(extra)
    try:
        _bind_source(panel, held)
        panel.load(part)
        _show(panel)
        _type_add_name(panel, 'Wide')
        assert panel.commit_add() is True
        # new - old == {'Wide', 'Extra'}; guard refuses the stale Add.
        assert panel.selected_name() is None
        assert panel.selected_name() != 'Wide'
        _assert_app_unchanged(qapp, stylesheet, palette)
    finally:
        panel.close()
        panel.deleteLater()
        QApplication.processEvents()
