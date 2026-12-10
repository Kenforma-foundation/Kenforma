"""Nested assembly insert: insert_assembly / SubassemblyInstance.

Pins
----
* ``test_rigid_default_six_dof`` — a 10 mm parent move moves every
  child 10 mm (atol 1e-9).
* ``test_flexible_child_slider_driven`` — parent distance 25 → 30 mm
  moves the slider 5 mm (±1e-6); the base stays fixed.
* ``test_rigid_ignores_parent_drive`` — the same parent drive on a
  rigid insert is a ``SUBASSEMBLY_RIGID`` conflict and does not move
  the slider.
* ``test_toggle_one_undo`` — toggling ``flexible`` re-solves as one
  undo step.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

from kenforma.assembly import (
    SUBASSEMBLY_RIGID,
    Assembly,
    SubassemblyInstance,
    SubassemblyLoadError,
)
from kenforma.units import UnitSystem, degree, mm


_BLOCK = """\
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


_SLIDER = """\
from kenforma.assembly import Assembly
from kenforma.units import UnitSystem, mm

assembly = Assembly(name='slider', units=UnitSystem('mm', 'degree'))
base = assembly.insert('block.kenforma', name='base')
slider = assembly.insert('block.kenforma', name='slider')
base.fixed()
assembly.mate_fixed(base)
slider.translate(25.0 * mm, 0.0 * mm, 0.0 * mm)
assembly.mate_aligned(base.axis('X'), slider.axis('X'), name='slide_x')
assembly.mate_aligned(base.axis('Y'), slider.axis('Y'), name='slide_y')
assembly.mate_aligned(base.axis('Z'), slider.axis('Z'), name='slide_z')
assembly.mate_coincident(base.face('+Y'), slider.face('+Y'), name='lock_y')
assembly.mate_coincident(base.face('+Z'), slider.face('+Z'), name='lock_z')
"""


def _units():
    return UnitSystem(length=mm, angle=degree)


def _write_block(tmp_path: Path) -> Path:
    path = tmp_path / 'block.kenforma'
    path.write_text(_BLOCK, encoding='utf-8')
    return path


def _write_slider(tmp_path: Path) -> Path:
    _write_block(tmp_path)
    path = tmp_path / 'slider.kenforma'
    path.write_text(_SLIDER, encoding='utf-8')
    return path


def _parent(tmp_path: Path, *, flexible: bool = False, name: str = 'slide'):
    _write_slider(tmp_path)
    asm = Assembly(name='parent', units=_units(), base_path=tmp_path)
    sub = asm.insert_assembly('slider.kenforma', name=name, flexible=flexible)
    return asm, sub


def _translation(inst) -> np.ndarray:
    return np.asarray(inst.transform[:3, 3], dtype=float).copy()


def _history(asm):
    """Identity of both undo/redo stacks (history unchanged)."""
    return (
        tuple(id(item) for item in getattr(asm, '_undo_stack', ())),
        tuple(id(item) for item in getattr(asm, '_redo_stack', ())),
        tuple(getattr(asm, '_undo_labels', ())),
        tuple(getattr(asm, '_redo_labels', ())),
    )


class TestInsertAssemblyAPI:
    def test_returns_subassembly_instance_rigid_by_default(self, tmp_path):
        asm, sub = _parent(tmp_path)
        assert isinstance(sub, SubassemblyInstance)
        assert sub.flexible is False
        assert sub.name == 'slide'
        assert asm.subassemblies == [sub]
        assert asm.n_instances == 0
        assert sub.instance('base').name == 'slide.base'
        assert sub.instance('slider') is sub['slider']

    def test_refuses_a_part_file(self, tmp_path):
        _write_block(tmp_path)
        asm = Assembly(name='parent', units=_units(), base_path=tmp_path)
        with pytest.raises(SubassemblyLoadError, match='assembly file'):
            asm.insert_assembly('block.kenforma')
        assert asm.subassemblies == []

    def test_duplicate_name_refuses(self, tmp_path):
        asm, _ = _parent(tmp_path, name='slide')
        with pytest.raises(ValueError, match='already exists'):
            asm.insert_assembly('slider.kenforma', name='slide')


def test_rigid_default_six_dof(tmp_path):
    """10 mm parent move moves every child 10 mm (1e-9)."""
    _asm, sub = _parent(tmp_path, flexible=False)
    before = {
        'base': _translation(sub.instance('base')),
        'slider': _translation(sub.instance('slider')),
    }
    sub.translate(10.0 * mm, 0.0 * mm, 0.0 * mm)
    delta = np.array([0.010, 0.0, 0.0])
    np.testing.assert_allclose(
        _translation(sub.instance('base')), before['base'] + delta, atol=1e-9,
    )
    np.testing.assert_allclose(
        _translation(sub.instance('slider')),
        before['slider'] + delta,
        atol=1e-9,
    )
    np.testing.assert_allclose(sub.transform[:3, 3], delta, atol=1e-9)


def test_flexible_child_slider_driven(tmp_path):
    """Parent distance 25 → 30 mm moves the slider 5 mm; base is fixed."""
    asm, sub = _parent(tmp_path, flexible=True)
    drive = asm.mate_distance(
        sub.face('base', '+X'),
        sub.face('slider', '-X'),
        25.0 * mm,
        name='drive',
    )
    result = asm.solve()
    assert result.converged
    assert SUBASSEMBLY_RIGID not in (result.message or '')
    base_at_25 = _translation(sub.instance('base'))
    slider_at_25 = _translation(sub.instance('slider'))

    drive.offset_si = 0.030
    result = asm.solve()
    assert result.converged
    slider_at_30 = _translation(sub.instance('slider'))
    np.testing.assert_allclose(
        slider_at_30 - slider_at_25,
        np.array([0.005, 0.0, 0.0]),
        atol=1e-6,
    )
    np.testing.assert_allclose(
        _translation(sub.instance('base')), base_at_25, atol=1e-6,
    )


def test_rigid_ignores_parent_drive(tmp_path):
    """A parent drive of a rigid child pair is SUBASSEMBLY_RIGID."""
    from kenforma.assembly.solver import _free_instances_for_floppy
    from kenforma.assembly.subassembly import (
        collect_solve_instances, collect_solve_mates,
    )

    asm, sub = _parent(tmp_path, flexible=False)
    slider_before = _translation(sub.instance('slider'))
    base_before = _translation(sub.instance('base'))
    asm.mate_distance(
        sub.instance('base').face('+X'),
        sub.instance('slider').face('-X'),
        30.0 * mm,
        name='drive',
    )
    mates, conflicts = collect_solve_mates(asm)
    assert SUBASSEMBLY_RIGID in conflicts
    assert 'drive' not in {m.name for m in mates}
    solve_insts = collect_solve_instances(asm)
    assert [i.name for i in solve_insts] == [sub.name]
    free = _free_instances_for_floppy(asm)
    free_names = {i.name for i in free}
    assert free_names == {sub.name}
    assert sub.instance('slider').name not in free_names
    assert sub.instance('base').name not in free_names
    result = asm.solve()
    assert SUBASSEMBLY_RIGID in (result.message or '')
    np.testing.assert_allclose(
        _translation(sub.instance('slider')), slider_before, atol=1e-9,
    )
    np.testing.assert_allclose(
        _translation(sub.instance('base')), base_before, atol=1e-9,
    )


def test_toggle_one_undo(tmp_path):
    """Toggling flexible re-solves as one undo step."""
    asm, sub = _parent(tmp_path, flexible=False)
    asm.mate_distance(
        sub.face('base', '+X'),
        sub.face('slider', '-X'),
        25.0 * mm,
        name='drive',
    )
    poses_before = {
        'base': _translation(sub.instance('base')),
        'slider': _translation(sub.instance('slider')),
        'sub': np.array(sub.transform, copy=True),
    }
    asm._undo_stack.clear()
    asm._undo_labels.clear()
    asm._redo_stack.clear()
    asm._redo_labels.clear()

    sub.flexible = True
    assert sub.flexible is True
    assert len(asm._undo_stack) == 1
    assert asm.can_undo is True

    assert asm.undo() is True
    assert sub.flexible is False
    np.testing.assert_allclose(
        _translation(sub.instance('base')), poses_before['base'], atol=1e-9,
    )
    np.testing.assert_allclose(
        _translation(sub.instance('slider')),
        poses_before['slider'],
        atol=1e-9,
    )
    np.testing.assert_allclose(sub.transform, poses_before['sub'], atol=1e-9)
    assert asm.can_undo is False


_EMPTY = """\
from kenforma.assembly import Assembly
from kenforma.units import UnitSystem

assembly = Assembly(name='empty', units=UnitSystem('mm', 'degree'))
"""


_MID = """\
from kenforma.assembly import Assembly
from kenforma.units import UnitSystem, mm

assembly = Assembly(name='mid', units=UnitSystem('mm', 'degree'))
inner = assembly.insert_assembly(
    'slider.kenforma', name='inner', flexible={flexible},
)
"""


def _write_empty(tmp_path: Path) -> Path:
    path = tmp_path / 'empty.kenforma'
    path.write_text(_EMPTY, encoding='utf-8')
    return path


def _write_mid(tmp_path: Path, *, inner_flexible: bool) -> Path:
    _write_slider(tmp_path)
    path = tmp_path / 'mid.kenforma'
    path.write_text(
        _MID.format(flexible='True' if inner_flexible else 'False'),
        encoding='utf-8',
    )
    return path


def test_two_level_rigid_rotated_frame(tmp_path):
    """2-level rigid: T_outer @ T_inner @ local, including a 90° frame."""
    _write_mid(tmp_path, inner_flexible=False)
    parent = Assembly(name='root', units=_units(), base_path=tmp_path)
    outer = parent.insert_assembly('mid.kenforma', name='outer')
    assert outer.flexible is False
    inner = outer.subassembly('inner')
    assert inner.flexible is False
    leaves = {
        'base': outer.instance('base'),
        'slider': outer.instance('slider'),
    }
    before = {n: inst.transform.copy() for n, inst in leaves.items()}
    before_inner = inner.transform.copy()

    outer.set_pose(10.0 * mm, 0.0 * mm, 0.0 * mm, rz=90 * degree)
    T = outer.transform
    for name, old in before.items():
        np.testing.assert_allclose(
            leaves[name].transform, T @ old, atol=1e-9,
        )
    np.testing.assert_allclose(inner.transform, T @ before_inner, atol=1e-9)
    # 90° about Z: old +X becomes +Y, plus the 10 mm translation.
    slider_old = before['slider'][:3, 3]
    expected = T[:3, :3] @ slider_old + T[:3, 3]
    np.testing.assert_allclose(
        _translation(outer.instance('slider')), expected, atol=1e-9,
    )


def test_two_level_flexible_rotated_frame(tmp_path):
    """2-level flexible: parent drive moves the grandchild slider 5 mm."""
    _write_mid(tmp_path, inner_flexible=True)
    parent = Assembly(name='root', units=_units(), base_path=tmp_path)
    outer = parent.insert_assembly(
        'mid.kenforma', name='outer', flexible=True,
    )
    assert outer.flexible is True
    assert outer.subassembly('inner').flexible is True
    outer.set_pose(0.0 * mm, 0.0 * mm, 0.0 * mm, rz=90 * degree)
    drive = parent.mate_distance(
        outer.face('base', '+X'),
        outer.face('slider', '-X'),
        25.0 * mm,
        name='drive',
    )
    result = parent.solve()
    assert result.converged
    slider_25 = _translation(outer.instance('slider'))
    base_25 = _translation(outer.instance('base'))
    drive.offset_si = 0.030
    result = parent.solve()
    assert result.converged
    # Rotated 90° about Z: part +X is world +Y.
    np.testing.assert_allclose(
        _translation(outer.instance('slider')) - slider_25,
        np.array([0.0, 0.005, 0.0]),
        atol=1e-6,
    )
    np.testing.assert_allclose(
        _translation(outer.instance('base')), base_25, atol=1e-6,
    )


def test_rigid_in_flexible_rotated_parent(tmp_path):
    """Outer flexible, inner rigid, parent 90°: internals frozen, T@local."""
    from kenforma.assembly.subassembly import (
        collect_solve_instances, collect_solve_mates,
    )

    _write_mid(tmp_path, inner_flexible=False)
    parent = Assembly(name='root', units=_units(), base_path=tmp_path)
    outer = parent.insert_assembly(
        'mid.kenforma', name='outer', flexible=True,
    )
    inner = outer.subassembly('inner')
    assert outer.flexible is True
    assert inner.flexible is False
    leaves = {
        'base': outer.instance('base'),
        'slider': outer.instance('slider'),
    }
    before = {n: inst.transform.copy() for n, inst in leaves.items()}

    outer.set_pose(10.0 * mm, 0.0 * mm, 0.0 * mm, rz=90 * degree)
    T = outer.transform
    for name, old in before.items():
        np.testing.assert_allclose(
            leaves[name].transform, T @ old, atol=1e-9,
        )
    with pytest.raises(AssertionError):
        np.testing.assert_allclose(
            leaves['slider'].transform, before['slider'] @ T, atol=1e-9,
        )

    names = {i.name for i in collect_solve_instances(parent)}
    assert inner.name in names
    assert outer.instance('slider').name not in names
    parent.mate_distance(
        outer.face('base', '+X'),
        outer.face('slider', '-X'),
        30.0 * mm,
        name='drive',
    )
    _mates, conflicts = collect_solve_mates(parent)
    assert SUBASSEMBLY_RIGID in conflicts
    slider_before = _translation(outer.instance('slider'))
    result = parent.solve()
    assert SUBASSEMBLY_RIGID in (result.message or '')
    np.testing.assert_allclose(
        _translation(outer.instance('slider')), slider_before, atol=1e-9,
    )


def test_flexible_in_rigid_rotated_parent(tmp_path):
    """Outer rigid, inner flexible: grandchildren stay frozen; T@local."""
    from kenforma.assembly.subassembly import (
        collect_solve_instances, collect_solve_mates,
    )

    _write_mid(tmp_path, inner_flexible=True)
    parent = Assembly(name='root', units=_units(), base_path=tmp_path)
    outer = parent.insert_assembly('mid.kenforma', name='outer')
    inner = outer.subassembly('inner')
    assert outer.flexible is False
    assert inner.flexible is True
    leaves = {
        'base': outer.instance('base'),
        'slider': outer.instance('slider'),
    }
    before = {n: inst.transform.copy() for n, inst in leaves.items()}
    before_inner = inner.transform.copy()

    outer.set_pose(10.0 * mm, 0.0 * mm, 0.0 * mm, rz=90 * degree)
    T = outer.transform
    for name, old in before.items():
        np.testing.assert_allclose(
            leaves[name].transform, T @ old, atol=1e-9,
        )
    np.testing.assert_allclose(inner.transform, T @ before_inner, atol=1e-9)
    with pytest.raises(AssertionError):
        np.testing.assert_allclose(
            leaves['slider'].transform, before['slider'] @ T, atol=1e-9,
        )

    names = {i.name for i in collect_solve_instances(parent)}
    assert names == {outer.name}
    parent.mate_distance(
        outer.face('base', '+X'),
        outer.face('slider', '-X'),
        30.0 * mm,
        name='drive',
    )
    _mates, conflicts = collect_solve_mates(parent)
    assert SUBASSEMBLY_RIGID in conflicts
    slider_before = _translation(outer.instance('slider'))
    result = parent.solve()
    assert SUBASSEMBLY_RIGID in (result.message or '')
    np.testing.assert_allclose(
        _translation(outer.instance('slider')), slider_before, atol=1e-9,
    )


def test_to_dict_from_dict_roundtrip(tmp_path):
    """Save/load keeps the subassembly and the flexible flag."""
    asm, sub = _parent(tmp_path, flexible=True)
    sub.translate(10.0 * mm, 0.0 * mm, 0.0 * mm)
    payload = asm.to_dict()
    row = payload['subassemblies'][0]
    assert row['flexible'] is True
    assert row['name'] == 'slide'
    assert row['source'] == 'slider.kenforma'
    loaded = Assembly.from_dict(
        payload, units=_units(), base_path=tmp_path,
    )
    assert len(loaded.subassemblies) == 1
    got = loaded.subassemblies[0]
    assert got.flexible is True
    np.testing.assert_allclose(got.transform, sub.transform, atol=1e-9)
    np.testing.assert_allclose(
        _translation(got.instance('slider')),
        _translation(sub.instance('slider')),
        atol=1e-9,
    )


def test_from_dict_old_file_without_subassemblies(tmp_path):
    """Old dumps with no subassemblies key still load, rigid-empty."""
    payload = {
        'name': 'legacy',
        'instances': [],
        'mates': [],
    }
    loaded = Assembly.from_dict(
        payload, units=_units(), base_path=tmp_path,
    )
    assert loaded.name == 'legacy'
    assert loaded.subassemblies == []
    assert 'subassemblies' not in payload


def test_insert_assembly_one_undo(tmp_path):
    """insert_assembly is one undo entry; undo drops the insert."""
    _write_slider(tmp_path)
    asm = Assembly(name='parent', units=_units(), base_path=tmp_path)
    assert asm._undo_stack == []
    sub = asm.insert_assembly('slider.kenforma', name='slide')
    assert len(asm._undo_stack) == 1
    assert asm.subassemblies == [sub]
    assert asm.undo() is True
    assert asm.subassemblies == []
    assert asm.can_undo is False


def test_missing_child_raises(tmp_path):
    asm = Assembly(name='parent', units=_units(), base_path=tmp_path)
    with pytest.raises(SubassemblyLoadError, match='does not exist'):
        asm.insert_assembly('missing.kenforma')
    assert asm.subassemblies == []


def test_cycle_a_b_a_refuses(tmp_path):
    """A inserts B inserts A: a named cycle, nothing is inserted."""
    _write_slider(tmp_path)
    (tmp_path / 'b.kenforma').write_text(
        "from kenforma.assembly import Assembly\n"
        "from kenforma.units import UnitSystem\n"
        "assembly = Assembly(name='B', units=UnitSystem('mm', 'degree'))\n"
        "assembly.insert_assembly('a.kenforma', name='A')\n",
        encoding='utf-8',
    )
    (tmp_path / 'a.kenforma').write_text(
        "from kenforma.assembly import Assembly\n"
        "from kenforma.units import UnitSystem\n"
        "assembly = Assembly(name='A', units=UnitSystem('mm', 'degree'))\n"
        "assembly.insert_assembly('b.kenforma', name='B')\n",
        encoding='utf-8',
    )
    asm = Assembly(name='root', units=_units(), base_path=tmp_path)
    with pytest.raises(SubassemblyLoadError, match=r'cycle:.*a\.kenforma.*b\.kenforma.*a\.kenforma'):
        asm.insert_assembly('a.kenforma', name='A')
    assert asm.subassemblies == []


def test_broken_child_raises(tmp_path):
    (tmp_path / 'broken.kenforma').write_text(
        'this is not python {\n', encoding='utf-8',
    )
    asm = Assembly(name='parent', units=_units(), base_path=tmp_path)
    with pytest.raises(SubassemblyLoadError, match='failed'):
        asm.insert_assembly('broken.kenforma')
    assert asm.subassemblies == []


def test_empty_subassembly(tmp_path):
    _write_empty(tmp_path)
    asm = Assembly(name='parent', units=_units(), base_path=tmp_path)
    sub = asm.insert_assembly('empty.kenforma', name='empty')
    assert sub.assembly.n_instances == 0
    assert sub.assembly.subassemblies == []
    sub.translate(10.0 * mm, 0.0 * mm, 0.0 * mm)
    np.testing.assert_allclose(sub.transform[:3, 3], [0.010, 0.0, 0.0], atol=1e-9)
    result = asm.solve()
    assert result.converged


def test_flexible_redundant_mates(tmp_path):
    """Two identical parent distances still converge in flexible mode."""
    asm, sub = _parent(tmp_path, flexible=True)
    asm.mate_distance(
        sub.face('base', '+X'),
        sub.face('slider', '-X'),
        25.0 * mm,
        name='drive',
    )
    asm.mate_distance(
        sub.face('base', '+X'),
        sub.face('slider', '-X'),
        25.0 * mm,
        name='drive_dup',
    )
    result = asm.solve()
    assert result.converged
    assert SUBASSEMBLY_RIGID not in (result.message or '')


def test_flexible_to_rigid_recapture(tmp_path):
    """Switching flexible → rigid freezes the solved relative pose."""
    asm, sub = _parent(tmp_path, flexible=True)
    drive = asm.mate_distance(
        sub.face('base', '+X'),
        sub.face('slider', '-X'),
        25.0 * mm,
        name='drive',
    )
    asm.solve()
    drive.offset_si = 0.030
    asm.solve()
    rel = (
        _translation(sub.instance('slider'))
        - _translation(sub.instance('base'))
    )
    sub.flexible = False
    assert sub.flexible is False
    base_before = _translation(sub.instance('base'))
    sub.translate(10.0 * mm, 0.0 * mm, 0.0 * mm)
    new_rel = (
        _translation(sub.instance('slider'))
        - _translation(sub.instance('base'))
    )
    np.testing.assert_allclose(new_rel, rel, atol=1e-6)
    np.testing.assert_allclose(
        _translation(sub.instance('base')),
        base_before + np.array([0.010, 0.0, 0.0]),
        atol=1e-9,
    )


_A = """\
from kenforma.assembly import Assembly
from kenforma.units import UnitSystem

assembly = Assembly(name='A', units=UnitSystem('mm', 'degree'))
assembly.insert_assembly('b.kenforma', name='B', flexible={flexible})
"""

_B = """\
from kenforma.assembly import Assembly
from kenforma.units import UnitSystem

assembly = Assembly(name='B', units=UnitSystem('mm', 'degree'))
assembly.insert_assembly('slider.kenforma', name='C', flexible={flexible})
"""


def _write_abc(tmp_path: Path, *, flexible: bool) -> None:
    _write_slider(tmp_path)
    flag = 'True' if flexible else 'False'
    (tmp_path / 'b.kenforma').write_text(
        _B.format(flexible=flag), encoding='utf-8',
    )
    (tmp_path / 'a.kenforma').write_text(
        _A.format(flexible=flag), encoding='utf-8',
    )


def test_three_level_rigid_rotated_frame(tmp_path):
    """A⊃B⊃C rigid: A.B.C names and T_A @ local; wrong order fails."""
    _write_abc(tmp_path, flexible=False)
    parent = Assembly(name='root', units=_units(), base_path=tmp_path)
    a = parent.insert_assembly('a.kenforma', name='A')
    assert a.instance('base').name == 'A.B.C.base'
    assert a.instance('slider').name == 'A.B.C.slider'
    assert a.subassembly('B').name == 'A.B'
    assert a.subassembly('C').name == 'A.B.C'

    slider = a.instance('slider')
    before = slider.transform.copy()
    before_b = a.subassembly('B').transform.copy()
    before_c = a.subassembly('C').transform.copy()
    a.set_pose(10.0 * mm, 5.0 * mm, 0.0 * mm, rz=90 * degree)
    T = a.transform
    np.testing.assert_allclose(slider.transform, T @ before, atol=1e-9)
    np.testing.assert_allclose(a.subassembly('B').transform, T @ before_b, atol=1e-9)
    np.testing.assert_allclose(a.subassembly('C').transform, T @ before_c, atol=1e-9)
    # Translations commute; a rotation plus an off-origin child does not.
    with pytest.raises(AssertionError):
        np.testing.assert_allclose(slider.transform, before @ T, atol=1e-9)


def test_three_level_flexible_and_undo(tmp_path):
    """A⊃B⊃C flexible flatten, and undo drops every level."""
    _write_abc(tmp_path, flexible=True)
    parent = Assembly(name='root', units=_units(), base_path=tmp_path)
    a = parent.insert_assembly('a.kenforma', name='A', flexible=True)
    assert a.flexible is True
    assert a.subassembly('B').flexible is True
    assert a.subassembly('C').flexible is True
    drive = parent.mate_distance(
        a.face('base', '+X'),
        a.face('slider', '-X'),
        25.0 * mm,
        name='drive',
    )
    result = parent.solve()
    assert result.converged
    slider_25 = _translation(a.instance('slider'))
    drive.offset_si = 0.030
    result = parent.solve()
    assert result.converged
    np.testing.assert_allclose(
        _translation(a.instance('slider')) - slider_25,
        np.array([0.005, 0.0, 0.0]),
        atol=1e-6,
    )
    parent._undo_stack.clear()
    parent._undo_labels.clear()
    parent._redo_stack.clear()
    parent._redo_labels.clear()
    b = a.subassembly('B')
    b.flexible = False
    assert b.flexible is False
    assert len(parent._undo_stack) == 1
    assert parent.undo() is True
    assert b.flexible is True
    a2 = parent.insert_assembly('a.kenforma', name='A2', flexible=True)
    assert a2.instance('base').name == 'A2.B.C.base'
    assert parent.undo() is True
    assert all(s.name != 'A2' for s in parent.subassemblies)
    assert a.instance('base').name == 'A.B.C.base'


def test_grounded_child_in_rigid(tmp_path):
    """A child mate_fixed does not freeze the part against a rigid parent move."""
    from kenforma.assembly.subassembly import collect_solve_instances

    asm, sub = _parent(tmp_path, flexible=False)
    base = sub.instance('base')
    before = _translation(base)
    names = [i.name for i in collect_solve_instances(asm)]
    assert base.name not in names
    assert sub.name in names
    sub.translate(10.0 * mm, 0.0 * mm, 0.0 * mm)
    np.testing.assert_allclose(
        _translation(base), before + np.array([0.010, 0.0, 0.0]), atol=1e-9,
    )


def test_to_dict_hash_sees_insert_and_toggle(tmp_path):
    """to_dict carries flexible; the assembly hash moves on insert and toggle."""
    from kenforma.geometry.assembly_hashing import assembly_geometry_hash

    _write_slider(tmp_path)
    asm = Assembly(name='parent', units=_units(), base_path=tmp_path)
    empty = asm.to_dict()
    assert empty['subassemblies'] == []
    before = assembly_geometry_hash(asm)
    sub = asm.insert_assembly('slider.kenforma', name='slide')
    payload = asm.to_dict()
    assert payload['subassemblies'][0]['flexible'] is False
    after_insert = assembly_geometry_hash(asm)
    assert after_insert != before
    sub.flexible = True
    assert asm.to_dict()['subassemblies'][0]['flexible'] is True
    assert assembly_geometry_hash(asm) != after_insert


def test_hash_sees_child_content_and_relative_path(tmp_path):
    """Parent hash includes child parts/mates/poses and the relative path."""
    import shutil

    from kenforma.geometry.assembly_hashing import assembly_geometry_hash

    _write_slider(tmp_path)
    asm, sub = _parent(tmp_path, flexible=True)
    before = assembly_geometry_hash(asm)
    for mate in sub.assembly.mates:
        if mate.name == 'lock_y':
            mate.offset_si = 0.001
            break
    after_edit = assembly_geometry_hash(asm)
    assert after_edit != before
    sub.instance('slider').translate(5.0 * mm, 0.0 * mm, 0.0 * mm)
    assert assembly_geometry_hash(asm) != after_edit

    other = tmp_path / 'other'
    other.mkdir()
    shutil.copy(tmp_path / 'slider.kenforma', other / 'slider.kenforma')
    shutil.copy(tmp_path / 'block.kenforma', other / 'block.kenforma')
    alt = Assembly(name='parent', units=_units(), base_path=tmp_path)
    alt.insert_assembly('other/slider.kenforma', name='slide', flexible=True)
    assert assembly_geometry_hash(alt) != before


def test_hash_stable_across_copied_tree(tmp_path):
    """A copy of the whole assembly tree keeps the same digest."""
    import shutil

    from kenforma.geometry.assembly_hashing import assembly_geometry_hash

    _write_slider(tmp_path)
    asm = Assembly(name='parent', units=_units(), base_path=tmp_path)
    asm.insert_assembly('slider.kenforma', name='slide', flexible=True)
    original = assembly_geometry_hash(asm)

    dest = tmp_path / 'mirror'
    dest.mkdir()
    shutil.copy(tmp_path / 'slider.kenforma', dest / 'slider.kenforma')
    shutil.copy(tmp_path / 'block.kenforma', dest / 'block.kenforma')
    twin = Assembly(name='parent', units=_units(), base_path=dest)
    twin.insert_assembly('slider.kenforma', name='slide', flexible=True)
    assert assembly_geometry_hash(twin) == original


def test_insert_undo_redo_recreates(tmp_path):
    """Redo re-reads the child from disk and re-points parent mates."""
    _write_slider(tmp_path)
    asm = Assembly(name='parent', units=_units(), base_path=tmp_path)
    sub = asm.insert_assembly('slider.kenforma', name='slide', flexible=True)
    sub.translate(10.0 * mm, 0.0 * mm, 0.0 * mm)
    drive = asm.mate_distance(
        sub.face('base', '+X'),
        sub.face('slider', '-X'),
        25.0 * mm,
        name='drive',
    )
    dropped_base = sub.instance('base')
    dropped_slider = sub.instance('slider')
    assert drive.entity_a.instance is dropped_base
    assert asm.undo() is True
    assert asm.subassemblies == []
    assert asm.can_redo is True
    assert asm.redo() is True
    got = asm.subassemblies[0]
    assert got.name == 'slide'
    assert got.instance('base').name == 'slide.base'
    live_base = got.instance('base')
    live_slider = got.instance('slider')
    assert live_base is not dropped_base
    assert live_slider is not dropped_slider
    assert drive.entity_a.instance is live_base
    assert drive.entity_b.instance is live_slider
    np.testing.assert_allclose(
        got.transform[:3, 3], np.array([0.010, 0.0, 0.0]), atol=1e-9,
    )
    np.testing.assert_allclose(
        _translation(got.instance('base')),
        _translation(sub.instance('base')),
        atol=1e-9,
    )
    result = asm.solve()
    assert result.converged
    gap = float(np.dot(
        drive.entity_b.point_world - drive.entity_a.point_world,
        drive.entity_a.normal_world,
    ))
    assert gap == pytest.approx(0.025, abs=1e-6)


_SLIDER_BASE_ONLY = """\
from kenforma.assembly import Assembly
from kenforma.units import UnitSystem, mm

assembly = Assembly(name='slider', units=UnitSystem('mm', 'degree'))
base = assembly.insert('block.kenforma', name='base')
base.fixed()
assembly.mate_fixed(base)
"""


_BLOCK_XZ = """\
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

@part.sketch(part.XZ_plane, name='pad_profile')
def pad_profile(sk):
    sk.polyline(
        [(zero, zero), (side, zero), (side, side), (zero, side)],
        name='outline',
    )
    return sk

part.extrude(pad_profile, depth=10.0 * mm, name='Pad')
"""


def test_redo_missing_mated_part_raises(tmp_path):
    """Redo refuses a parent mate whose child part was removed."""
    _write_slider(tmp_path)
    asm = Assembly(name='parent', units=_units(), base_path=tmp_path)
    sub = asm.insert_assembly('slider.kenforma', name='slide', flexible=True)
    drive = asm.mate_distance(
        sub.face('base', '+X'),
        sub.face('slider', '-X'),
        25.0 * mm,
        name='drive',
    )
    dropped = sub.instance('slider')
    assert asm.undo() is True
    assert asm.can_redo is True
    history = _history(asm)
    (tmp_path / 'slider.kenforma').write_text(_SLIDER_BASE_ONLY, encoding='utf-8')
    with pytest.raises(SubassemblyLoadError, match='missing'):
        asm.redo()
    assert asm.can_redo is True
    assert _history(asm) == history
    assert asm.subassemblies == []
    assert drive.entity_b.instance is dropped
    asm.solve()
    asm.to_dict()
    (tmp_path / 'slider.kenforma').write_text(_SLIDER, encoding='utf-8')
    assert asm.redo() is True
    assert asm.subassemblies[0].name == 'slide'
    assert asm.can_redo is False


def test_redo_renamed_face_raises(tmp_path):
    """Redo refuses a parent mate whose child face was renamed."""
    _write_slider(tmp_path)
    asm = Assembly(name='parent', units=_units(), base_path=tmp_path)
    sub = asm.insert_assembly('slider.kenforma', name='slide', flexible=True)
    drive = asm.mate_distance(
        sub.face('base', 'Pad.top'),
        sub.face('slider', 'Pad.bottom'),
        25.0 * mm,
        name='drive',
    )
    assert asm.undo() is True
    assert asm.can_redo is True
    history = _history(asm)
    (tmp_path / 'block.kenforma').write_text(
        _BLOCK.replace("name='Pad'", "name='Boss'"),
        encoding='utf-8',
    )
    with pytest.raises(SubassemblyLoadError, match='could not be refreshed'):
        asm.redo()
    assert asm.can_redo is True
    assert _history(asm) == history
    assert asm.subassemblies == []
    assert drive.entity_a.instance is sub.instance('base')
    asm.solve()
    asm.to_dict()
    (tmp_path / 'block.kenforma').write_text(_BLOCK, encoding='utf-8')
    assert asm.redo() is True
    assert asm.subassemblies[0].name == 'slide'
    assert asm.can_redo is False


def test_redo_reads_live_axis(tmp_path):
    """Redo re-reads a parent axis mate from the live part."""
    _write_slider(tmp_path)
    asm = Assembly(name='parent', units=_units(), base_path=tmp_path)
    sub = asm.insert_assembly('slider.kenforma', name='slide', flexible=True)
    align = asm.mate_aligned(
        sub.axis('base', 'X'),
        sub.axis('slider', 'X'),
        name='ax',
    )
    dropped = sub.instance('base')
    assert asm.undo() is True
    assert asm.redo() is True
    live = asm.subassemblies[0].instance('base')
    assert live is not dropped
    assert align.entity_a.instance is live
    expected = live.axis('X').direction_local
    np.testing.assert_allclose(align.entity_a.direction_local, expected, atol=1e-9)
    result = asm.solve()
    assert result.converged


def test_relative_source_cross_drive_fallback(tmp_path, monkeypatch):
    """os.path.relpath ValueError falls back to an absolute posix path."""
    import os

    from kenforma.geometry.assembly_hashing import relative_assembly_source

    _write_slider(tmp_path)
    asm, sub = _parent(tmp_path)

    def _boom(path, start=None):
        raise ValueError('path is on other drive')

    monkeypatch.setattr(os.path, 'relpath', _boom)
    got = relative_assembly_source(sub.source_path, asm)
    assert got == Path(sub.source_path).resolve().as_posix()


def test_redo_reads_live_face_normal(tmp_path):
    """Redo re-reads the mated face normal from the live part."""
    _write_slider(tmp_path)
    asm = Assembly(name='parent', units=_units(), base_path=tmp_path)
    sub = asm.insert_assembly('slider.kenforma', name='slide', flexible=True)
    drive = asm.mate_distance(
        sub.face('base', 'Pad.top'),
        sub.face('slider', 'Pad.bottom'),
        25.0 * mm,
        name='drive',
    )
    old_normal = np.array(drive.entity_a.normal_local, copy=True)
    assert asm.undo() is True
    (tmp_path / 'block.kenforma').write_text(_BLOCK_XZ, encoding='utf-8')
    assert asm.redo() is True
    live = asm.subassemblies[0].instance('base')
    expected = live.face('Pad.top').normal_local
    assert not np.allclose(expected, old_normal)
    np.testing.assert_allclose(drive.entity_a.normal_local, expected, atol=1e-9)
    assert drive.entity_a.instance is live


def test_hash_stable_across_sibling_shared_folder(tmp_path):
    """A ../shared child stays relative; two trees share the digest."""
    import shutil

    from kenforma.geometry.assembly_hashing import (
        assembly_geometry_hash, relative_assembly_source,
    )

    _write_slider(tmp_path)

    def _tree(root: Path):
        shared = root / 'shared'
        parent = root / 'proj'
        shared.mkdir(parents=True)
        parent.mkdir()
        shutil.copy(tmp_path / 'slider.kenforma', shared / 'slider.kenforma')
        shutil.copy(tmp_path / 'block.kenforma', shared / 'block.kenforma')
        asm = Assembly(name='parent', units=_units(), base_path=parent)
        asm.insert_assembly('../shared/slider.kenforma', name='slide', flexible=True)
        return asm

    a = _tree(tmp_path / 'tree_a')
    b = _tree(tmp_path / 'tree_b')
    assert relative_assembly_source(
        a.subassemblies[0].source_path, a,
    ) == '../shared/slider.kenforma'
    assert assembly_geometry_hash(a) == assembly_geometry_hash(b)


def test_from_dict_absolute_source_still_loads(tmp_path):
    """An old dump with an absolute child source still loads."""
    _write_slider(tmp_path)
    payload = {
        'name': 'parent',
        'instances': [],
        'mates': [],
        'subassemblies': [{
            'name': 'slide',
            'source': str((tmp_path / 'slider.kenforma').resolve()),
            'flexible': False,
        }],
    }
    loaded = Assembly.from_dict(payload, units=_units(), base_path=tmp_path)
    assert loaded.subassemblies[0].name == 'slide'
    assert loaded.subassemblies[0].instance('base').name == 'slide.base'


def test_from_dict_restores_parent_mates(tmp_path):
    """from_dict restores parent mates that bind subassembly faces."""
    asm, sub = _parent(tmp_path, flexible=True)
    asm.mate_distance(
        sub.face('base', '+X'),
        sub.face('slider', '-X'),
        25.0 * mm,
        name='drive',
    )
    payload = asm.to_dict()
    row = payload['mates'][0]
    assert row['name'] == 'drive'
    assert row['entity_a']['instance'] == 'slide.base'
    assert row['entity_b']['instance'] == 'slide.slider'
    loaded = Assembly.from_dict(
        payload, units=_units(), base_path=tmp_path,
    )
    assert loaded.n_mates == 1
    mate = loaded.mates[0]
    assert mate.name == 'drive'
    assert mate.entity_a.instance.name == 'slide.base'
    assert mate.entity_b.instance.name == 'slide.slider'
    assert mate.offset_si == pytest.approx(0.025)
    result = loaded.solve()
    assert result.converged


def _drive_payload(tmp_path):
    asm, sub = _parent(tmp_path, flexible=True)
    asm.mate_distance(
        sub.face('base', '+X'),
        sub.face('slider', '-X'),
        25.0 * mm,
        name='drive',
    )
    return asm.to_dict()


def test_from_dict_unknown_mate_kind_raises(tmp_path):
    payload = _drive_payload(tmp_path)
    payload['mates'][0]['kind'] = 'WOBBLE'
    with pytest.raises(SubassemblyLoadError, match='unknown mate kind'):
        Assembly.from_dict(payload, units=_units(), base_path=tmp_path)


def test_from_dict_missing_first_part_raises(tmp_path):
    payload = _drive_payload(tmp_path)
    payload['mates'][0]['entity_a']['instance'] = 'missing_first'
    with pytest.raises(SubassemblyLoadError, match='first part'):
        Assembly.from_dict(payload, units=_units(), base_path=tmp_path)


def test_from_dict_missing_second_part_raises(tmp_path):
    payload = _drive_payload(tmp_path)
    payload['mates'][0]['entity_b']['instance'] = 'missing_second'
    with pytest.raises(SubassemblyLoadError, match='second part'):
        Assembly.from_dict(payload, units=_units(), base_path=tmp_path)


def test_from_dict_missing_normal_raises(tmp_path):
    payload = _drive_payload(tmp_path)
    del payload['mates'][0]['entity_a']['normal_local']
    with pytest.raises(SubassemblyLoadError, match='normal_local'):
        Assembly.from_dict(payload, units=_units(), base_path=tmp_path)


def test_from_dict_missing_point_raises(tmp_path):
    payload = _drive_payload(tmp_path)
    del payload['mates'][0]['entity_a']['point_local']
    with pytest.raises(SubassemblyLoadError, match='point_local'):
        Assembly.from_dict(payload, units=_units(), base_path=tmp_path)


def test_from_dict_dotted_name_refuses(tmp_path):
    """A child name containing '.' is refused, never truncated."""
    _write_slider(tmp_path)
    payload = {
        'name': 'parent',
        'instances': [],
        'mates': [],
        'subassemblies': [{
            'name': 'a.b',
            'source': str(tmp_path / 'slider.kenforma'),
            'flexible': False,
        }],
    }
    with pytest.raises(ValueError, match='must not contain'):
        Assembly.from_dict(payload, units=_units(), base_path=tmp_path)


def test_ambiguous_instance_lookup_raises(tmp_path):
    _write_slider(tmp_path)
    (tmp_path / 'pair.kenforma').write_text(
        "from kenforma.assembly import Assembly\n"
        "from kenforma.units import UnitSystem\n"
        "assembly = Assembly(name='pair', units=UnitSystem('mm', 'degree'))\n"
        "assembly.insert_assembly('slider.kenforma', name='left')\n"
        "assembly.insert_assembly('slider.kenforma', name='right')\n",
        encoding='utf-8',
    )
    parent = Assembly(name='root', units=_units(), base_path=tmp_path)
    pair = parent.insert_assembly('pair.kenforma', name='pair')
    with pytest.raises(KeyError, match='ambiguous'):
        pair.instance('base')


def test_pickle_round_trip(tmp_path):
    import pickle

    asm, sub = _parent(tmp_path, flexible=True)
    sub.translate(10.0 * mm, 0.0 * mm, 0.0 * mm)
    loaded = pickle.loads(pickle.dumps(asm))
    got = loaded.subassemblies[0]
    assert got.flexible is True
    assert got.name == 'slide'
    assert got._parent is loaded
    np.testing.assert_allclose(got.transform, sub.transform, atol=1e-9)
    np.testing.assert_allclose(
        _translation(got.instance('slider')),
        _translation(sub.instance('slider')),
        atol=1e-9,
    )


def test_mate_fixed_grounds_subassembly(tmp_path):
    from kenforma.assembly.solver import _grounded_names

    asm, sub = _parent(tmp_path, flexible=False)
    sub.translate(10.0 * mm, 0.0 * mm, 0.0 * mm)
    asm.mate_fixed(sub)
    assert sub.name in _grounded_names(asm)
    n_mates = asm.n_mates
    sub.fixed()
    assert asm.n_mates == n_mates
    assert sub.name in _grounded_names(asm)


def test_fixed_grounds_subassembly(tmp_path):
    from kenforma.assembly.solver import _grounded_names

    asm, sub = _parent(tmp_path, flexible=False)
    sub.translate(10.0 * mm, 0.0 * mm, 0.0 * mm)
    sub.fixed()
    np.testing.assert_allclose(sub.transform, np.eye(4), atol=1e-9)
    assert sub.name in _grounded_names(asm)


def test_insert_name_with_separator_refuses(tmp_path):
    _write_slider(tmp_path)
    asm = Assembly(name='parent', units=_units(), base_path=tmp_path)
    with pytest.raises(ValueError, match='must not contain'):
        asm.insert_assembly('slider.kenforma', name='a.b')


def test_rigid_pose_reapply_on_cancel_and_cache_hit(tmp_path):
    from kenforma.assembly.solver import solve_assembly

    _write_block(tmp_path)
    asm, sub = _parent(tmp_path, flexible=False)
    fixture = asm.insert('block.kenforma', name='fixture')
    fixture.fixed()
    asm.mate_fixed(fixture)
    asm.mate_distance(
        fixture.face('+X'),
        sub.face('base', '-X'),
        20.0 * mm,
        name='hold',
    )
    # Far enough that the first solve iterates and can cancel.
    sub.set_pose(80.0 * mm, 40.0 * mm, 0.0 * mm, rz=90 * degree)
    locals_ = {
        n: sub._local_poses[sub.instance(n).name]
        for n in ('base', 'slider')
    }

    def _corrupt():
        for name in ('base', 'slider'):
            sub.instance(name).transform = np.eye(4)

    _corrupt()
    cancelled = solve_assembly(asm, should_cancel=lambda: True)
    assert cancelled.cancelled
    for name, local in locals_.items():
        np.testing.assert_allclose(
            sub.instance(name).transform, sub.transform @ local, atol=1e-9,
        )

    seed = solve_assembly(asm)
    assert seed.converged
    _corrupt()
    warm = solve_assembly(asm)
    assert warm.warm_start is True
    assert warm.cancelled is False
    for name, local in locals_.items():
        np.testing.assert_allclose(
            sub.instance(name).transform, sub.transform @ local, atol=1e-9,
        )
