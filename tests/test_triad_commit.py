"""Assembly placement edits for Move. Plain tier. No Qt."""

from __future__ import annotations

import os

import numpy as np

from kenforma.assembly import Assembly, MateType
from kenforma.ui.triad_commit import (
    MOVE_START,
    SELECT_COMPONENT,
    commit_move,
)
from kenforma.ui.triad_input import begin_move
from kenforma.units import UnitSystem


def _apply(source: str, edits) -> str:
    text = source
    for start, end, expected, replacement in sorted(
            edits, key=lambda item: item[0], reverse=True):
        assert text[start:end] == expected
        text = text[:start] + replacement + text[end:]
    return text


def _part(tmp: str) -> None:
    path = os.path.join(tmp, 'a.kenforma')
    with open(path, 'w', encoding='utf-8') as handle:
        handle.write(
            'from kenforma.units import UnitSystem\n'
            'from kenforma.part import Part\n'
            "units = UnitSystem('mm', 'degree')\n"
            "part = Part(name='a', units=units)\n")


def _run(source: str, tmp: str):
    namespace = {'__name__': 'assembly_file'}
    exec(compile(source, 'assembly.kenforma', 'exec'), namespace)
    return namespace['asm']


def _source(tmp: str, body: str) -> str:
    return (
        'from kenforma.units import UnitSystem, mm, degree\n'
        'from kenforma.assembly import Assembly\n'
        "units = UnitSystem('mm', 'degree')\n"
        f"asm = Assembly(name='t', units=units, base_path={tmp!r})\n"
        "bracket = asm.insert('a.kenforma', name='bracket')\n"
        + body
    )


def _close(got, expected) -> None:
    assert np.allclose(got, expected, atol=1e-9, rtol=0.0)


def test_an_assembly_with_nothing_selected_asks_for_a_component():
    host = type('Host', (), {'_triad_session': None})()

    class _Assembly:
        instances = ()

    message = begin_move(host, assembly=_Assembly(), instance=None)
    assert message == SELECT_COMPONENT
    assert message == 'Select a component first, then choose Move.'
    assert host._triad_session is None
    started = begin_move(host, assembly=_Assembly(), instance=type(
        'Inst', (), {'name': 'bracket', 'transform': None})())
    assert started == MOVE_START
    assert started == (
        'Move. Drag a handle or type a number. Enter commits. Esc cancels.')


def test_translate_round_trip(tmp_path):
    _part(str(tmp_path))
    source = _source(str(tmp_path), 'bracket.translate(10 * mm, 0 * mm, 0 * mm)\n')
    result = commit_move(source, 'bracket', translate_mm=(12.0, 0.0, 0.0))
    assert result.refusal is None
    assert result.warning is None
    updated = _apply(source, result.edits)
    assert '22.0 * mm' in updated
    asm = _run(updated, str(tmp_path))
    _close(asm.instances[0].transform, result.preview)


def test_same_axis_rotate_round_trip(tmp_path):
    _part(str(tmp_path))
    source = _source(str(tmp_path), 'bracket.rotate_z(10 * degree)\n')
    result = commit_move(
        source, 'bracket', rotate_deg=5.0, rotate_axis='z')
    assert result.refusal is None
    updated = _apply(source, result.edits)
    assert 'rotate_z(15.0 * degree)' in updated
    assert 'set_pose' not in updated
    asm = _run(updated, str(tmp_path))
    _close(asm.instances[0].transform, result.preview)


def test_mixed_session_is_one_set_pose(tmp_path):
    _part(str(tmp_path))
    source = _source(
        str(tmp_path),
        'bracket.rotate_z(10 * degree)\n'
        'bracket.translate(10 * mm, 0 * mm, 0 * mm)\n')
    result = commit_move(
        source, 'bracket',
        translate_mm=(12.0, 0.0, 0.0),
        rotate_deg=5.0, rotate_axis='x')
    assert result.refusal is None
    updated = _apply(source, result.edits)
    assert updated.count('set_pose') == 1
    assert 'rotate_z' not in updated
    assert 'translate' not in updated
    asm = _run(updated, str(tmp_path))
    _close(asm.instances[0].transform, result.preview)


def test_expression_and_function_and_two_assignments_refuse():
    source = (
        'GAP = 10 * mm\n'
        'bracket = asm.insert("a.kenforma", name="bracket")\n'
        'bracket.translate(GAP / 2, 0 * mm, 0 * mm)\n')
    result = commit_move(source, 'bracket', translate_mm=(1.0, 0.0, 0.0))
    assert result.edits == ()
    assert 'GAP / 2' in result.refusal
    assert result.refusal.endswith('Nothing was moved.')

    nested = (
        'def place():\n'
        '    bracket.translate(1 * mm, 0 * mm, 0 * mm)\n'
        'bracket = asm.insert("a.kenforma", name="bracket")\n')
    result = commit_move(nested, 'bracket', translate_mm=(1.0, 0.0, 0.0))
    assert 'line 2' in result.refusal
    assert result.edits == ()

    twice = (
        'bracket = asm.insert("a.kenforma", name="bracket")\n'
        'bracket = asm.insert("a.kenforma", name="bracket")\n')
    result = commit_move(twice, 'bracket', translate_mm=(1.0, 0.0, 0.0))
    assert 'line 1' in result.refusal and 'line 2' in result.refusal


def test_mate_fixed_warns_and_still_writes(tmp_path):
    _part(str(tmp_path))
    units = UnitSystem('mm', 'degree')
    asm = Assembly(name='t', units=units, base_path=str(tmp_path))
    inst = asm.insert('a.kenforma', name='bracket')
    asm.mate_fixed(inst)
    assert any(mate.kind == MateType.FIXED for mate in asm.mates)
    source = _source(str(tmp_path), 'bracket.translate(1 * mm, 0 * mm, 0 * mm)\n')
    result = commit_move(
        source, 'bracket', translate_mm=(2.0, 0.0, 0.0), assembly=asm)
    assert result.edits
    assert result.warning == (
        'Mates on bracket will pull it back on the next solve.')
    assert commit_move(
        source, 'bracket', translate_mm=(2.0, 0.0, 0.0)).warning is None


def test_a_free_slide_does_not_warn_and_a_locked_axis_does(tmp_path):
    from pathlib import Path

    from kenforma.assembly import PartInstance

    units = UnitSystem('mm', 'degree')
    base = PartInstance(
        name='base', source_path=Path('base.kenforma'),
        part=None, units=units)
    bracket = PartInstance(
        name='bracket', source_path=Path('a.kenforma'),
        part=None, units=units)
    assembly = Assembly(name='flush', units=units, base_path=str(tmp_path))
    assembly._instances.extend((base, bracket))
    assembly.mate_fixed(base)
    assembly.mate_coincident(base.face('+Z'), bracket.face('-Z'))
    assembly.mate_parallel(base.face('+Z'), bracket.face('-Z'))
    _part(str(tmp_path))
    source = _source(
        str(tmp_path), 'bracket.translate(1 * mm, 0 * mm, 0 * mm)\n')
    free = commit_move(
        source, 'bracket', translate_mm=(2.0, 0.0, 0.0), assembly=assembly)
    locked = commit_move(
        source, 'bracket', translate_mm=(0.0, 0.0, 2.0), assembly=assembly)
    assert free.warning is None and free.edits
    assert locked.edits
    assert locked.warning == (
        'Mates on bracket will pull it back on the next solve.')


def test_move_on_a_revolute_warns_without_raising(tmp_path):
    from pathlib import Path

    from kenforma.assembly import PartInstance

    units = UnitSystem('mm', 'degree')
    base = PartInstance(
        name='base', source_path=Path('base.kenforma'),
        part=None, units=units)
    bracket = PartInstance(
        name='bracket', source_path=Path('a.kenforma'),
        part=None, units=units)
    assembly = Assembly(name='hinge', units=units, base_path=str(tmp_path))
    assembly._instances.extend((base, bracket))
    assembly.mate_fixed(base)
    assembly.mate_concentric(base.axis('Z'), bracket.axis('Z'))
    assembly.mate_coincident(base.face('+Z'), bracket.face('-Z'))
    _part(str(tmp_path))
    source = _source(
        str(tmp_path), 'bracket.translate(0 * mm, 0 * mm, 0 * mm)\n')
    result = commit_move(
        source, 'bracket', translate_mm=(2.0, 0.0, 0.0), assembly=assembly)
    assert result.refusal is None
    assert result.warning == (
        'Mates on bracket will pull it back on the next solve.')
    spin = commit_move(
        source, 'bracket', rotate_deg=15.0, rotate_axis='z',
        assembly=assembly)
    assert spin.warning is None
    assert spin.edits


def test_an_offset_hinge_warns_unless_the_spin_is_about_its_axis(tmp_path):
    from pathlib import Path

    from kenforma.assembly import PartInstance

    units = UnitSystem('mm', 'degree')
    base = PartInstance(
        name='base', source_path=Path('base.kenforma'),
        part=None, units=units)
    bracket = PartInstance(
        name='bracket', source_path=Path('a.kenforma'),
        part=None, units=units)
    assembly = Assembly(name='hinge', units=units, base_path=str(tmp_path))
    assembly._instances.extend((base, bracket))
    assembly.mate_fixed(base)
    offset = (0.1, 0.05, 0.0)
    assembly.mate_concentric(
        base.axis('Z', point=np.array(offset)),
        bracket.axis('Z', point=np.array(offset)))
    assembly.mate_coincident(base.face('+Z'), bracket.face('-Z'))
    _part(str(tmp_path))
    source = _source(
        str(tmp_path), 'bracket.rotate_z(0 * degree)\n')
    warned = 'Mates on bracket will pull it back on the next solve.'
    about_triad = commit_move(
        source, 'bracket', rotate_deg=10.0, rotate_axis='z',
        assembly=assembly)
    assert about_triad.warning == warned
    assert about_triad.edits
    about_hinge = commit_move(
        source, 'bracket', rotate_deg=10.0, rotate_axis='z',
        assembly=assembly, pivot=offset)
    assert about_hinge.warning is None
    assert about_hinge.edits

    plane = Assembly(name='flush', units=units, base_path=str(tmp_path))
    plate = PartInstance(
        name='bracket', source_path=Path('a.kenforma'),
        part=None, units=units)
    fixed = PartInstance(
        name='base', source_path=Path('base.kenforma'),
        part=None, units=units)
    plane._instances.extend((fixed, plate))
    plane.mate_fixed(fixed)
    plane.mate_coincident(fixed.face('+Z'), plate.face('-Z'))
    plane.mate_parallel(fixed.face('+Z'), plate.face('-Z'))
    along = commit_move(
        source, 'bracket', translate_mm=(2.0, 0.0, 0.0), assembly=plane)
    off = commit_move(
        source, 'bracket', translate_mm=(0.0, 0.0, 2.0), assembly=plane)
    assert along.warning is None and along.edits
    assert off.warning == warned
    assert off.edits


def test_two_rings_on_a_hinge_warn(tmp_path):
    from pathlib import Path

    from kenforma.assembly import PartInstance
    from kenforma.ui.triad_session import TriadSession

    units = UnitSystem('mm', 'degree')
    base = PartInstance(
        name='base', source_path=Path('base.kenforma'),
        part=None, units=units)
    bracket = PartInstance(
        name='bracket', source_path=Path('a.kenforma'),
        part=None, units=units)
    assembly = Assembly(name='hinge', units=units, base_path=str(tmp_path))
    assembly._instances.extend((base, bracket))
    assembly.mate_fixed(base)
    assembly.mate_concentric(base.axis('Z'), bracket.axis('Z'))
    assembly.mate_coincident(base.face('+Z'), bracket.face('-Z'))
    _part(str(tmp_path))
    source = _source(
        str(tmp_path), 'bracket.rotate_z(0 * degree)\n')
    session = TriadSession(name='bracket', origin=(0.0, 0.0, 0.0))
    session.rotate_axis = 'z'
    session.rotate_deg = 15.0
    session.handle = 'rz'
    session._remember_base()
    session._add_rotation('x', 10.0)
    result = commit_move(
        source, 'bracket', assembly=assembly,
        rotation=session.pending_rotation)
    assert result.warning == (
        'Mates on bracket will pull it back on the next solve.')
    assert result.edits


def test_set_pose_keeps_statements_between_placement_calls(tmp_path):
    _part(str(tmp_path))
    between = (
        "pin = asm.insert('a.kenforma', name='pin')\n"
        "asm.mate_coincident(pin.face('+Z'), bracket.face('-Z'))\n"
    )
    source = _source(
        str(tmp_path),
        'bracket.translate(10 * mm, 0 * mm, 0 * mm)\n'
        + between
        + 'bracket.rotate_z(30 * degree)\n')
    result = commit_move(
        source, 'bracket',
        translate_mm=(5.0, 0.0, 0.0),
        rotate_deg=10.0, rotate_axis='x')
    assert result.refusal is None
    updated = _apply(source, result.edits)
    assert between in updated
    assert updated.count(between) == 1
    assert 'bracket.translate' not in updated
    assert 'bracket.rotate_z' not in updated
    asm = _run(updated, str(tmp_path))
    bracket = next(inst for inst in asm.instances if inst.name == 'bracket')
    _close(bracket.transform, result.preview)


def test_drag_x_then_y_then_enter_writes_both(tmp_path):
    from kenforma.ui.triad_session import TriadSession

    _part(str(tmp_path))
    source = _source(
        str(tmp_path), 'bracket.translate(0 * mm, 0 * mm, 0 * mm)\n')
    session = TriadSession(name='bracket', origin=(0.0, 0.0, 0.0))

    class _Handle:
        def __init__(self, key):
            self.key = key
            self.kind = 'arrow'
            self.hittable = True
            self.screen = ((0.0, 0.0), (80.0, 0.0))

    assert session.press([_Handle('x')], 0.0, 0.0, (0.0, 1.0, 0.0), (1.0, 0.0, 0.0))
    session.drag((0.010, 1.0, 0.0), (1.0, 0.0, 0.0))
    assert session.press([_Handle('y')], 0.0, 0.0, (1.0, 0.0, 0.0), (0.0, 1.0, 0.0))
    session.drag((1.0, 0.005, 0.0), (0.0, 1.0, 0.0))
    assert session.translate_mm[0] == 10.0
    assert session.translate_mm[1] == 5.0
    result = commit_move(source, 'bracket', translate_mm=session.translate_mm)
    assert result.refusal is None
    updated = _apply(source, result.edits)
    assert '10.0 * mm, 5.0 * mm' in updated


def test_a_second_ring_axis_says_set_pose():
    from kenforma.ui.triad_session import SET_POSE_STATUS, TriadSession

    session = TriadSession(name='bracket', origin=(0.0, 0.0, 0.0))
    session.rotate_axis = 'z'
    session.rotate_deg = 15.0
    session.handle = 'rz'
    session._remember_base()
    session._add_rotation('x', 10.0)
    assert session.pending_rotation is not None
    assert session.status == SET_POSE_STATUS
    assert session.status == 'Move will write set_pose.'


def test_a_variable_in_another_slot_refuses():
    source = (
        "bracket = asm.insert('a.kenforma', name='bracket')\n"
        'bracket.translate(GAP, 0 * mm, 0 * mm)\n')
    result = commit_move(source, 'bracket', translate_mm=(0.0, 1.0, 0.0))
    assert result.edits == ()
    assert result.refusal == (
        'GAP on line 2 is an expression. Nothing was moved.')


def test_a_bare_zero_refuses():
    source = (
        "bracket = asm.insert('a.kenforma', name='bracket')\n"
        'bracket.translate(0, 0 * mm, 0 * mm)\n')
    result = commit_move(source, 'bracket', translate_mm=(0.0, 1.0, 0.0))
    assert result.edits == ()
    assert result.refusal == (
        "0 on line 2 has no unit, so Move can't edit it. Nothing was moved.")


def test_a_keyword_argument_refuses():
    source = (
        "bracket = asm.insert('a.kenforma', name='bracket')\n"
        'bracket.translate(x=10 * mm, y=0 * mm, z=0 * mm)\n')
    result = commit_move(source, 'bracket', translate_mm=(0.0, 1.0, 0.0))
    assert result.edits == ()
    assert result.refusal == (
        "Move can't edit keyword arguments yet (y= on line 2). "
        "Nothing was moved.")


def test_no_assembly_means_no_warning():
    source = 'bracket = asm.insert("a.kenforma", name="bracket")\n'
    result = commit_move(source, 'bracket', translate_mm=(1.0, 0.0, 0.0))
    assert result.warning is None
    assert result.edits
