"""
tests/test_ui_explode_panel_auto.py
==================================
Auto Explode… on the Exploded Views dock.

The kernel call is ``Assembly.auto_explode``
(``tests/test_assembly_explode.py``). This file is the chrome: a
3-instance assembly gains a row ``auto`` whose apply hash matches a
direct ``auto_explode`` + ``apply_explode``; a second use defaults
to ``auto_2``; about-axis emits ``axis=``; distance 0 and a
duplicate name are pinned refusals; one undo is byte-identical;
a part document keeps the dock disabled.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from ._qt import require_qt

require_qt()

from PyQt6.QtWidgets import QApplication                     # noqa: E402

from kenforma.assembly import Assembly, PartInstance         # noqa: E402
from kenforma.assembly.explode import (                      # noqa: E402
    apply_explode,
    explode_state_hash,
)
from kenforma.part import Material, Part                     # noqa: E402
from kenforma.ui.explode_panel import (                      # noqa: E402
    AUTO_EXPLODE_LABEL,
    DEFAULT_AUTO_DISTANCE,
    DEFAULT_AUTO_NAME,
    DEFAULT_AUTO_UNIT,
    MODE_ABOUT_AXIS_LABEL,
    MODE_RADIAL_LABEL,
    PART_ONLY_TOOLTIP,
    REFUSE_DISTANCE,
    REFUSE_DUPLICATE,
    ExplodePanel,
    auto_explode_source_line,
    explode_active_name,
    explode_view_rows,
    insert_auto_explode_line,
    next_auto_explode_name,
)
from kenforma.ui.undo_scope import ChromeUndoStack           # noqa: E402
from kenforma.units import UnitSystem, degree, mm            # noqa: E402

pytestmark = pytest.mark.display


_ASM_SOURCE = (
    '# Classification: UNCONTROLLED\n'
    'from kenforma.assembly import Assembly\n'
    'from kenforma.units import UnitSystem, mm\n'
    "asm = Assembly(name='explode_case')\n"
)

_ASM_WITH_MATE = (
    _ASM_SOURCE
    + "asm.mate_aligned(a.axis('Z'), b.axis('Z'), name='along_z')\n"
)


class _Cube:
    def __init__(self, name='cube', side=0.010):
        self.name = name
        self._side = float(side)

    def bbox_si(self):
        s = self._side
        return (0.0, 0.0, 0.0), (s, s, s)


def _units():
    return UnitSystem('mm', 'degree')


def _attach(assembly, name, tx=0.0, ty=0.0, tz=0.0, part=None):
    inst = PartInstance(name, Path(f'{name}.kenforma'), part, assembly._units)
    inst.transform[0, 3] = float(tx)
    inst.transform[1, 3] = float(ty)
    inst.transform[2, 3] = float(tz)
    inst._initial_transform = inst.transform.copy()
    inst._assembly = assembly
    assembly._bind_visibility_clock(inst)
    inst._slot_index = len(assembly._instances)
    assembly._instances.append(inst)
    return inst


def _three_instance_assembly(*, mates=False):
    asm = Assembly(name='explode_case', units=_units())
    a = _attach(asm, 'a', tx=0.0, ty=0.0, part=_Cube('a'))
    b = _attach(asm, 'b', tx=0.020, ty=0.0, part=_Cube('b'))
    _attach(asm, 'c', tx=0.010, ty=0.020, part=_Cube('c'))
    if mates:
        asm.mate_aligned(a.axis('Z'), b.axis('Z'), name='along_z')
    return asm


def _part():
    part = Part(
        units=UnitSystem(length=mm, angle=degree),
        name='block',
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
    return part


def _bind_source(panel, held):
    panel.bind_source(lambda: held['text'])
    panel.bind_apply(lambda edit: held.update(text=edit.text) or True)
    return held


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


@pytest.fixture
def panel(qapp):
    p = ExplodePanel()
    yield p
    p.deleteLater()


def test_auto_explode_source_line_is_the_public_call():
    assert auto_explode_source_line() == (
        "asm.auto_explode(name='auto', mode='radial', distance=50.0 * mm)")
    about = auto_explode_source_line(
        'asm', 'spread', mode='mate_axis',
        distance='50.0 * mm', axis="'+Z'",
    )
    assert "mode='mate_axis'" in about
    assert 'axis=' in about
    assert about.startswith('asm.auto_explode(')


def test_next_name_is_auto_then_auto_2():
    assert next_auto_explode_name(()) == 'auto'
    assert next_auto_explode_name(('auto',)) == 'auto_2'
    assert next_auto_explode_name(('auto', 'auto_2')) == 'auto_3'


def test_insert_lands_after_the_last_explode_view_or_mate():
    with_mate = insert_auto_explode_line(
        _ASM_WITH_MATE, auto_explode_source_line())
    mate_at = with_mate.rfind('mate_aligned')
    call_at = with_mate.rfind('auto_explode')
    assert mate_at != -1 and call_at > mate_at
    with_view = (
        _ASM_WITH_MATE
        + "asm.explode_view('service').step("
        "instances=['c'], direction='+Z', distance=20.0 * mm)\n"
    )
    out = insert_auto_explode_line(with_view, auto_explode_source_line())
    assert out.rfind('auto_explode') > out.rfind('explode_view')


def test_three_instances_gain_a_row_auto_matching_direct_apply(panel):
    asm = _three_instance_assembly()
    held = {'text': _ASM_SOURCE}
    _bind_source(panel, held)
    panel.load(asm)
    panel.apply_auto_explode()
    assert explode_view_rows(asm) == ('auto',)
    assert panel.row_names() == ('auto',)
    assert explode_active_name(asm) == 'auto'
    assert "asm.auto_explode(name='auto', mode='radial'" in held['text']
    via = explode_state_hash(asm)

    other = _three_instance_assembly()
    other.auto_explode(
        name='auto', mode='radial', distance=50.0 * mm)
    apply_explode(other, 'auto')
    assert explode_state_hash(other) == via


def test_second_use_defaults_to_auto_2(panel):
    asm = _three_instance_assembly()
    held = {'text': _ASM_SOURCE}
    _bind_source(panel, held)
    panel.load(asm)
    panel.apply_auto_explode()
    assert panel.row_names() == ('auto',)
    panel.begin_auto_explode()
    assert panel._auto_name.text() == 'auto_2'
    panel.commit_auto_explode()
    assert panel.row_names() == ('auto', 'auto_2')
    assert explode_active_name(asm) == 'auto_2'
    assert "name='auto_2'" in held['text']


def test_about_axis_emits_axis(panel):
    asm = _three_instance_assembly(mates=True)
    held = {'text': _ASM_WITH_MATE}
    _bind_source(panel, held)
    panel.load(asm)
    panel.apply_auto_explode(mode='mate_axis', axis='along_z')
    assert 'axis=' in held['text']
    assert "mode='mate_axis'" in held['text']
    line = [
        row for row in held['text'].splitlines()
        if 'auto_explode' in row
    ][-1]
    assert 'axis=' in line


def test_distance_zero_is_refused(panel):
    asm = _three_instance_assembly()
    held = {'text': _ASM_SOURCE}
    _bind_source(panel, held)
    panel.load(asm)
    with pytest.raises(ValueError, match=REFUSE_DISTANCE):
        panel.apply_auto_explode(distance=0)
    assert panel.row_names() == ()
    assert held['text'] == _ASM_SOURCE
    with pytest.raises(ValueError, match=REFUSE_DISTANCE):
        panel.apply_auto_explode(distance=-1)


def test_duplicate_name_is_refused(panel):
    asm = _three_instance_assembly()
    held = {'text': _ASM_SOURCE}
    _bind_source(panel, held)
    panel.load(asm)
    panel.apply_auto_explode(name='auto')
    before = held['text']
    with pytest.raises(ValueError, match=REFUSE_DUPLICATE.format(name='auto')):
        panel.apply_auto_explode(name='auto')
    assert panel.row_names() == ('auto',)
    assert held['text'] == before


def test_undo_is_byte_identical_and_restores_the_previous_view(panel):
    asm = _three_instance_assembly()
    asm.explode_view('service').step(
        instances=['c'], direction='+Z', distance=20.0 * mm,
    )
    held = {'text': _ASM_SOURCE}
    chrome = ChromeUndoStack()
    _bind_source(panel, held)
    panel.bind_chrome(chrome)
    panel.load(asm)
    panel.apply_named_view('service')
    assert explode_active_name(asm) == 'service'
    source_before_auto = held['text']
    panel.apply_auto_explode()
    assert held['text'] != source_before_auto
    assert 'auto_explode' in held['text']
    assert explode_active_name(asm) == 'auto'
    assert chrome.undo() is True
    assert held['text'] == source_before_auto == _ASM_SOURCE
    assert explode_active_name(asm) == 'service'
    assert explode_view_rows(asm) == ('service',)


def test_part_only_keeps_the_dock_disabled(panel):
    panel.load_part(_part())
    assert panel.part_only is True
    assert panel.isEnabled() is False
    assert panel.toolTip() == PART_ONLY_TOOLTIP
    assert panel._auto_btn.isEnabled() is False
    with pytest.raises(RuntimeError, match=PART_ONLY_TOOLTIP):
        panel.apply_auto_explode()


def test_decision_5_auto_explode_strings_are_pinned():
    assert AUTO_EXPLODE_LABEL == 'Auto Explode…'
    assert MODE_RADIAL_LABEL == 'Radial'
    assert MODE_ABOUT_AXIS_LABEL == 'About axis'
    assert DEFAULT_AUTO_NAME == 'auto'
    assert DEFAULT_AUTO_DISTANCE == 50.0
    assert DEFAULT_AUTO_UNIT == 'mm'
    assert REFUSE_DISTANCE == (
        'Explode step distance must be a positive finite length.')
    assert REFUSE_DUPLICATE == 'Explode view {name!r} already exists.'
    assert REFUSE_DUPLICATE.format(name='auto') == (
        "Explode view 'auto' already exists.")


def test_form_defaults_and_labels(panel):
    asm = _three_instance_assembly(mates=True)
    panel.load(asm)
    assert panel._auto_btn.text() == AUTO_EXPLODE_LABEL
    panel.begin_auto_explode()
    assert panel._auto_name.text() == 'auto'
    assert panel._auto_mode.currentText() == MODE_RADIAL_LABEL
    assert panel._auto_distance.text() == '50.0'
    assert panel._auto_unit.currentData() == 'mm'
    assert panel._auto_axis.findData('along_z') >= 0
    assert panel._auto_axis.isHidden()
    panel._auto_mode.setCurrentIndex(
        panel._auto_mode.findData('mate_axis'))
    assert panel._auto_mode.currentText() == MODE_ABOUT_AXIS_LABEL
    assert not panel._auto_axis.isHidden()
