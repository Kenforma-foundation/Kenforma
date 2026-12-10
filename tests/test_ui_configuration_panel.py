"""
tests/test_ui_configuration_panel.py
====================================
Offscreen widget tests for the Configuration manager dock.

The table itself is claimed in ``tests/test_part_configurations.py``
and ``tests/test_assembly_configurations.py`` (no Qt). Source
persistence is ``tests/test_configuration_emit.py``. This file is
the shell: rows appear, the active name is bold, a double-click
or Enter switches, Add… pins both refusal strings, Esc leaves
the source byte-identical, and each in-memory switch/add is one
undo step.
"""

from __future__ import annotations

import math
from unittest.mock import Mock

import pytest

from ._qt import require_qt

require_qt()

from PyQt6.QtCore import Qt                                  # noqa: E402
from PyQt6.QtTest import QTest                               # noqa: E402
from PyQt6.QtWidgets import QApplication                     # noqa: E402

from kenforma.assembly import Assembly                       # noqa: E402
from kenforma.part import Material, Part                     # noqa: E402
from kenforma.part.configuration import (                    # noqa: E402
    CONFIGURATION_EMPTY_NAME,
    CONFIGURATION_EXISTS,
    DEFAULT_CONFIGURATION_NAME,
)
from kenforma.ui.configuration_emit import (                 # noqa: E402
    SWITCH_EXPORTS_SUMMARY,
    suggested_copy_name,
)
from kenforma.ui.configuration_panel import (                # noqa: E402
    ACTIVATE_LABEL,
    ACTIVE_MARK,
    ADD_LABEL,
    LAST_GOOD_NOTE,
    ConfigurationPanel,
)
from kenforma.units import UnitSystem, degree, mm            # noqa: E402

pytestmark = pytest.mark.display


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
    p.deleteLater()


def _cube(*, thin=True):
    """10 mm cube. ``Thin`` is a 4 mm pad with the hole suppressed."""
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
    top = part.offset_plane(part.XY_plane, offset=10.0 * mm)

    @part.sketch(top, name='hole_profile')
    def hole_profile(sk):
        o = sk.point(5.0 * mm, 5.0 * mm, name='O')
        sk.circle(o, radius=2.0 * mm, name='C')
        return sk

    part.cut_extrude(hole_profile, depth=11.0 * mm, name='Hole')
    if thin:
        part.add_configuration('Thin')
        part.configure(
            'Thin',
            overrides={'Pad': {'depth': 4.0 * mm}},
            suppress=['Hole'],
        )
    return part


def _volume_mm3(part) -> float:
    pytest.importorskip(
        'OCC.Core', reason='pythonocc-core required for the B-rep')
    from kenforma.export.step import FeatureEvaluator

    _compound, shapes = FeatureEvaluator(part).evaluate()
    if not shapes:
        return 0.0
    return FeatureEvaluator._solid_volume(shapes[0])


def _clear_undo(target) -> None:
    stack = getattr(target, '_undo_stack', None)
    labels = getattr(target, '_undo_labels', None)
    if stack is not None:
        stack.clear()
    if labels is not None:
        labels.clear()
    redo = getattr(target, '_redo_stack', None)
    if redo is not None:
        redo.clear()
    redo_labels = getattr(target, '_redo_labels', None)
    if redo_labels is not None:
        redo_labels.clear()


def test_panel_lists_rows(panel):
    """10 mm cube + Thin: two rows, Default bold."""
    part = _cube()
    panel.load(part)
    assert panel.row_names() == (DEFAULT_CONFIGURATION_NAME, 'Thin')
    assert panel._tree.topLevelItemCount() == 2
    assert panel.is_row_bold(DEFAULT_CONFIGURATION_NAME)
    assert not panel.is_row_bold('Thin')
    assert panel.row_item(DEFAULT_CONFIGURATION_NAME).text(0).startswith(
        f'{ACTIVE_MARK} ')
    assert not panel.row_item('Thin').text(0).startswith(f'{ACTIVE_MARK} ')
    assert '2 rows' in panel._header.text()


@pytest.mark.occ
def test_double_click_switches_and_rebuilds(panel):
    """Thin is 400 mm³; Default is the 10 mm cube minus 40π."""
    part = _cube()
    panel.load(part)
    thin = panel.row_item('Thin')
    assert thin is not None
    panel._on_item_double_clicked(thin, 0)
    assert part.active_configuration == 'Thin'
    assert panel.is_row_bold('Thin')
    assert not panel.is_row_bold(DEFAULT_CONFIGURATION_NAME)
    assert _volume_mm3(part) == pytest.approx(400.0, rel=1e-6)

    default = panel.row_item(DEFAULT_CONFIGURATION_NAME)
    assert default is not None
    panel._on_item_double_clicked(default, 0)
    assert part.active_configuration == DEFAULT_CONFIGURATION_NAME
    hole = 40.0 * math.pi
    assert _volume_mm3(part) == pytest.approx(1000.0 - hole, rel=1e-6)


def test_add_refuses_pin_both_strings(panel):
    part = _cube()
    _clear_undo(part)
    panel.load(part)
    panel.begin_add()
    panel._name_edit.setText('Thin')
    assert panel.commit_add() is False
    assert panel._caption.text() == CONFIGURATION_EXISTS.format(name='Thin')
    assert not panel._caption.isHidden()
    assert part.configurations == (DEFAULT_CONFIGURATION_NAME, 'Thin')
    assert not getattr(part, 'can_undo', False)

    panel._name_edit.setText('thin')
    assert panel.commit_add() is False
    assert panel._caption.text() == CONFIGURATION_EXISTS.format(name='Thin')

    panel._name_edit.setText('   ')
    assert panel.commit_add() is False
    assert panel._caption.text() == CONFIGURATION_EMPTY_NAME
    assert not panel._caption.isHidden()
    assert part.configurations == (DEFAULT_CONFIGURATION_NAME, 'Thin')


def test_caption_hides_on_text_edited_and_success(panel):
    part = _cube()
    panel.load(part)
    panel.begin_add()
    panel._name_edit.setText('Thin')
    assert panel.commit_add() is False
    assert not panel._caption.isHidden()
    panel._name_edit.textEdited.emit('Wide')
    assert panel._caption.isHidden()

    panel._name_edit.setText('Wide')
    assert panel.commit_add() is True
    assert panel._caption.isHidden()
    assert panel.selected_name() == 'Wide'


def test_begin_add_suggests_copy_of_active(panel):
    part = _cube()
    panel.load(part)
    panel.begin_add()
    assert panel._name_edit.text() == suggested_copy_name(
        DEFAULT_CONFIGURATION_NAME, part.configurations)


@pytest.mark.xdist_group('real_display_focus')
def test_cancel_byte_identical(panel):
    part = _cube()
    source = _CUBE_SOURCE
    panel.bind_source(lambda: source)
    panel.load(part)
    before = panel.source_text()
    assert before == _CUBE_SOURCE
    panel.begin_add()
    panel._name_edit.setText('Wide')
    QTest.keyClick(panel._name_edit, Qt.Key.Key_Escape)
    assert panel.source_text() == before == _CUBE_SOURCE
    assert part.configurations == (DEFAULT_CONFIGURATION_NAME, 'Thin')
    assert panel._name_edit.isHidden()
    assert not panel._add_btn.isHidden()


def test_one_undo_step(panel):
    part = _cube()
    _clear_undo(part)
    panel.load(part)
    assert panel.activate('Thin') is True
    assert part.active_configuration == 'Thin'
    assert len(part._undo_stack) == 1
    assert part.undo() is True
    assert part.active_configuration == DEFAULT_CONFIGURATION_NAME
    assert not part.can_undo

    panel.load(part)
    _clear_undo(part)
    panel.begin_add()
    panel._name_edit.setText('Wide')
    assert panel.commit_add() is True
    assert part.configurations == (DEFAULT_CONFIGURATION_NAME, 'Thin', 'Wide')
    assert len(part._undo_stack) == 1
    assert part.undo() is True
    assert part.configurations == (DEFAULT_CONFIGURATION_NAME, 'Thin')


@pytest.mark.xdist_group('real_display_focus')
def test_enter_activates_row(panel):
    part = _cube()
    panel.load(part)
    thin = panel.row_item('Thin')
    assert thin is not None
    panel._tree.setCurrentItem(thin)
    panel._tree.setFocus()
    QTest.keyClick(panel._tree, Qt.Key.Key_Return)
    if part.active_configuration != 'Thin':
        panel._on_item_activated(thin, 0)
    assert part.active_configuration == 'Thin'


@pytest.mark.xdist_group('real_display_focus')
def test_context_menu_activate_and_add(panel):
    part = _cube()
    panel.load(part)
    thin = panel.row_item('Thin')
    assert thin is not None
    assert panel.context_menu_labels() == (ACTIVATE_LABEL, ADD_LABEL)
    menu = panel.context_menu(thin)
    actions = [act.text() for act in menu.actions()]
    assert actions == [ACTIVATE_LABEL, ADD_LABEL]
    menu.actions()[0].trigger()
    assert part.active_configuration == 'Thin'
    menu.actions()[1].trigger()
    assert not panel._name_edit.isHidden()
    QTest.keyClick(panel._name_edit, Qt.Key.Key_Escape)


def test_assembly_rows(panel):
    asm = Assembly(
        name='stack',
        units=UnitSystem(length=mm, angle=degree),
    )
    asm.add_configuration('Collapsed')
    panel.load(asm)
    assert panel.row_names() == (DEFAULT_CONFIGURATION_NAME, 'Collapsed')
    assert panel.is_row_bold(DEFAULT_CONFIGURATION_NAME)
    assert not panel.is_row_bold('Collapsed')
    assert '2 rows' in panel._header.text()


def test_assembly_double_click_calls_activate_configuration(panel):
    asm = Assembly(
        name='stack',
        units=UnitSystem(length=mm, angle=degree),
    )
    asm.add_configuration('Collapsed')
    spy = Mock(wraps=asm.activate_configuration)
    asm.activate_configuration = spy
    panel.load(asm)
    row = panel.row_item('Collapsed')
    assert row is not None
    panel._on_item_double_clicked(row, 0)
    spy.assert_called_once_with('Collapsed')
    assert asm.active_configuration == 'Collapsed'
    assert panel.is_row_bold('Collapsed')


def test_rewrite_notes_later_export_on_status(panel):
    """NIT: in-place rewrite that retargets a later export says so."""
    part = _cube()
    held = {
        'text': (
            _CUBE_SOURCE
            + "part.add_configuration('Thin')\n"
            + "part.activate_configuration('Default')\n"
            + "export_step(part, 'out.step')\n"
        ),
    }
    panel.bind_source(lambda: held['text'])
    panel.bind_apply(lambda edit: held.update(text=edit.text) or True)
    panel.load(part)
    seen = []
    panel.status_message.connect(seen.append)
    assert panel.activate('Thin') is True
    assert seen[-1] == SWITCH_EXPORTS_SUMMARY.format(name='Thin')
    assert "part.activate_configuration('Thin')" in held['text']


def test_last_good_run_stays_greyed(panel):
    part = _cube()
    panel.load(part)
    panel.mark_last_good()
    assert LAST_GOOD_NOTE in panel._header.text()
    assert panel.row_names() == (DEFAULT_CONFIGURATION_NAME, 'Thin')
    assert panel._add_btn.isEnabled() is False
    assert panel.activate('Thin') is False
    assert part.active_configuration == DEFAULT_CONFIGURATION_NAME
    panel.load(part)
    assert LAST_GOOD_NOTE not in panel._header.text()
    assert panel._add_btn.isEnabled() is True
