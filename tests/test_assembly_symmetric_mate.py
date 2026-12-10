"""SYMMETRIC mate: two faces mirrored about a plane on a third instance.

``Assembly.mate_symmetric(face_a, face_b, plane)`` drives the midpoint
of the two face points onto the plane along the plane's normal. It is
evaluated at the current rotation with no rotation gradient, so it
never tilts a part.

Fixture (SI metres): a grounded YZ plane at x = 0, a grounded face A
whose point sits at world x = 10 mm, and a free face B that starts at
world x = 30 mm (plus a y/z offset). After a solve, B's face point is
at x = −10 mm (the mirror of A) and its authored rotation is unchanged.
Every pin below fails on main (no ``mate_symmetric`` / ``MateType.SYMMETRIC``).
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

import kenforma.assembly as kasm
from kenforma.assembly import (
    Assembly, FaceRef, MateConstraint, MateType, PartInstance,
)
from kenforma.assembly.batched_mates import numpy_value_and_grad, pack_assembly
from kenforma.assembly.solver import (
    _GLOBAL_CACHE, _compute_residuals, _mate_fingerprint, _pack_pose,
    solve_assembly,
)
from kenforma.assembly.subassembly import (
    SUBASSEMBLY_RIGID, SubassemblyInstance, _load_mates, collect_solve_mates,
    mates_to_dict,
)
from kenforma.gpu.sparse_mate_solver import SparseMateProblem
from kenforma.units import UnitSystem, degree, mm

_UNITS = UnitSystem('mm', 'degree')
_MIRROR_TOL_M = 1e-8
_ROT_TOL = 1e-8
_A_X_M = 0.010
_B_START = (0.030, 0.004, 0.005)  # metres


def _require_api():
    """Fail by assertion on a tree that has no symmetric mate (main)."""
    if not hasattr(Assembly, 'mate_symmetric'):
        pytest.fail('Assembly.mate_symmetric is missing on this tree')
    if not hasattr(MateType, 'SYMMETRIC'):
        pytest.fail('MateType.SYMMETRIC is missing on this tree')



def _instance(name):
    return PartInstance(name=name, source_path=Path(f'{name}.kenforma'),
                        part=None, units=_UNITS)


def _x_face(inst, name, x_m, sign=1.0):
    return inst.face(
        name,
        normal=np.array([sign, 0.0, 0.0]),
        point=np.array([x_m, 0.0, 0.0]),
    )


def _world(inst, local):
    return (inst.transform @ np.append(np.asarray(local, float), 1.0))[:3]


def _mirror_assembly(name, *, rz=0.0, start=_B_START):
    """Grounded plane at x=0 and grounded A at 10 mm; B starts at *start*."""
    asm = Assembly(name, _UNITS, base_path=Path('/tmp'))
    plane = _instance('plane')
    a = _instance('left')
    b = _instance('right')
    asm._instances.extend((plane, a, b))
    asm.mate_fixed(plane, name='ground_plane')
    asm.mate_fixed(a, name='ground_left')
    # Translate first, then rotate about the origin, so the 10 mm
    # offset of A stays along the plane's normal after rz.
    a.translate(_A_X_M * 1000.0 * mm, 0.0 * mm, 0.0 * mm)
    b.translate(start[0] * 1000.0 * mm,
                start[1] * 1000.0 * mm,
                start[2] * 1000.0 * mm)
    if rz:
        plane.rotate_z(rz * degree)
        a.rotate_z(rz * degree)
        b.rotate_z(rz * degree)
    fa = _x_face(a, '+X', 0.0)
    fb = _x_face(b, '+X', 0.0)
    fp = _x_face(plane, '+X', 0.0)
    mc = asm.mate_symmetric(fa, fb, fp, name='sym')
    return asm, plane, a, b, mc


def _signed_mid_gap(plane, a, b):
    """dot((p_a + p_b)/2 − p_plane, n_plane). Zero means mirrored."""
    n = plane.transform[:3, :3] @ np.array([1.0, 0.0, 0.0])
    mid = 0.5 * (_world(a, [0.0, 0.0, 0.0]) + _world(b, [0.0, 0.0, 0.0]))
    return float(np.dot(mid - _world(plane, [0.0, 0.0, 0.0]), n))


def test_mate_type_symmetric_is_thirteen():
    _require_api()
    assert MateType.SYMMETRIC.name == 'SYMMETRIC'
    assert MateType.SYMMETRIC.value == 13
    assert MateType.WIDTH.value == 12


def test_mate_symmetric_records_three_faces():
    _require_api()
    asm, plane, a, b, mc = _mirror_assembly('record')
    assert mc.kind == MateType.SYMMETRIC
    assert mc.entity_a.instance is a
    assert mc.entity_b.instance is b
    assert mc.entity_plane.instance is plane
    # Start: mid x = (10+30)/2 = 20 mm, plane at 0, n = +X → 0.020 m.
    assert mc.residual() == pytest.approx(0.020, abs=1e-12)


@pytest.mark.parametrize('backend', ['dense', 'numpy', 'sparse'])
@pytest.mark.parametrize('rz', [0.0, 90.0])
def test_symmetric_mirrors_the_free_face_across_the_plane(backend, rz):
    _require_api()
    asm, plane, a, b, mc = _mirror_assembly(
        f'mirror_{backend}_{int(rz)}', rz=rz)
    R_b0 = b.transform[:3, :3].copy()
    start_x = _world(b, [0.0, 0.0, 0.0])
    _GLOBAL_CACHE.clear(asm)
    result = solve_assembly(asm, backend=backend)
    assert result.converged, result.summary()
    assert result.n_constraints == 1
    assert abs(_signed_mid_gap(plane, a, b)) <= _MIRROR_TOL_M
    # The free face sits at the mirror of A along the plane normal.
    n = plane.transform[:3, :3] @ np.array([1.0, 0.0, 0.0])
    pa = _world(a, [0.0, 0.0, 0.0])
    pb = _world(b, [0.0, 0.0, 0.0])
    pp = _world(plane, [0.0, 0.0, 0.0])
    da = float(np.dot(pa - pp, n))
    db = float(np.dot(pb - pp, n))
    assert db == pytest.approx(-da, abs=_MIRROR_TOL_M)
    assert abs(da) == pytest.approx(_A_X_M, abs=_MIRROR_TOL_M)
    # The part actually moved off its start pose along the constraint.
    assert abs(float(np.dot(pb - start_x, n))) > 1e-4
    np.testing.assert_allclose(b.transform[:3, :3], R_b0, atol=_ROT_TOL)


def test_numpy_residual_matches_the_mate_residual():
    _require_api()
    asm, plane, a, b, mc = _mirror_assembly('resid')
    free = [b]
    x = np.concatenate([_pack_pose(i) for i in free])
    T = {i.name: i.transform for i in (plane, a, b)}
    r = _compute_residuals(x, free, T, [mc])
    assert r.shape == (1,)
    assert float(r[0]) == pytest.approx(mc.residual(), abs=1e-15)


def test_batched_pack_puts_symmetric_in_its_own_bucket():
    _require_api()
    asm, plane, a, b, mc = _mirror_assembly('pack')
    free = [b]
    fixed = {plane.name: plane.transform, a.name: a.transform}
    pack = pack_assembly(free, fixed, list(asm.mates), pad=False)
    assert pack.n_residuals == 1
    g = pack.mates['symmetric']
    assert int(g['mask'].sum()) == 1
    assert pack.mates['midplane']['mask'].size == 0 or int(
        pack.mates['midplane']['mask'].sum()) == 0


def test_symmetric_is_a_sparse_auto_kind():
    _require_api()
    from kenforma.assembly.solver import _SPARSE_AUTO_KIND_NAMES
    assert 'SYMMETRIC' in _SPARSE_AUTO_KIND_NAMES


def test_fingerprint_sees_the_plane():
    _require_api()
    asm, plane, a, b, mc = _mirror_assembly('fp')
    fp = _mate_fingerprint(asm)
    sym = [row for row in fp if row[2] == 'SYMMETRIC'][0]
    assert len(sym) == 4  # a, b, kind, plane


def test_symmetric_round_trips_through_the_mate_dump():
    _require_api()
    asm, plane, a, b, mc = _mirror_assembly('dump')
    rows = mates_to_dict(asm)
    rec = [r for r in rows if r['kind'] == 'SYMMETRIC'][0]
    assert rec['entity_plane']['name'] == '+X'
    assert rec['entity_plane']['point_local'] == [0.0, 0.0, 0.0]
    assert 'entity_a2' not in rec and 'entity_b2' not in rec
    asm2 = Assembly('dump2', _UNITS, base_path=Path('/tmp'))
    plane2, a2, b2 = _instance('plane'), _instance('left'), _instance('right')
    plane2.transform = plane.transform.copy()
    a2.transform = a.transform.copy()
    b2.transform = b.transform.copy()
    asm2._instances.extend((plane2, a2, b2))
    _load_mates(asm2, rows)
    got = [m for m in asm2.mates if m.kind == MateType.SYMMETRIC][0]
    assert got.entity_plane.instance is plane2
    np.testing.assert_allclose(got.entity_plane.point_local, [0.0, 0.0, 0.0])
    assert got.residual() == pytest.approx(mc.residual(), abs=1e-15)


def test_a_symmetric_row_missing_its_plane_is_refused_on_load():
    _require_api()
    from kenforma.assembly.subassembly import SubassemblyLoadError
    asm, plane, a, b, mc = _mirror_assembly('dump_bad')
    rows = [r for r in mates_to_dict(asm) if r['kind'] == 'SYMMETRIC']
    rows[0].pop('entity_plane')
    asm2 = Assembly('dump_bad2', _UNITS, base_path=Path('/tmp'))
    asm2._instances.extend((_instance('plane'), _instance('left'),
                            _instance('right')))
    with pytest.raises(SubassemblyLoadError, match='plane'):
        _load_mates(asm2, rows)


def test_other_mate_dumps_gain_no_symmetric_keys():
    _require_api()
    asm = Assembly('plain', _UNITS, base_path=Path('/tmp'))
    a = _instance('a')
    b = _instance('b')
    asm._instances.extend((a, b))
    asm.mate_midplane(a.face('+X'), b.face('+X'), name='mid')
    asm.mate_coincident(a.face('+Z'), b.face('-Z'), name='flush')
    for rec in mates_to_dict(asm):
        assert 'entity_plane' not in rec
        assert 'entity_a2' not in rec and 'entity_b2' not in rec


def test_symmetric_refuses_an_axis():
    _require_api()
    asm, plane, a, b, mc = _mirror_assembly('type')
    # Drop the recorded mate so the refusal is clean.
    asm._mates.clear()
    with pytest.raises(TypeError) as exc:
        asm.mate_symmetric(a.face('+X'), b.axis('Z'), plane.face('+X'))
    assert str(exc.value) == kasm.SYMMETRIC_NEEDS_FACES
    assert [m for m in asm.mates if m.kind == MateType.SYMMETRIC] == []


def test_symmetric_refuses_two_faces_on_one_instance():
    _require_api()
    asm, plane, a, b, mc = _mirror_assembly('same')
    asm._mates.clear()
    with pytest.raises(ValueError) as exc:
        asm.mate_symmetric(a.face('+X'), a.face('-X'), plane.face('+X'))
    assert str(exc.value) == kasm.SYMMETRIC_FACES_DIFFERENT_INSTANCES


def test_symmetric_refuses_a_plane_on_one_of_the_faces():
    _require_api()
    asm, plane, a, b, mc = _mirror_assembly('third')
    asm._mates.clear()
    with pytest.raises(ValueError) as exc:
        asm.mate_symmetric(a.face('+X'), b.face('+X'), a.face('+Y'))
    assert str(exc.value) == kasm.SYMMETRIC_PLANE_THIRD_INSTANCE


def test_save_reload_resolve_keeps_the_pose():
    _require_api()
    asm, plane, a, b, mc = _mirror_assembly('pose_rt')
    _GLOBAL_CACHE.clear(asm)
    result = solve_assembly(asm, backend='numpy')
    assert result.converged, result.summary()
    pose_b = b.transform.copy()
    rows = mates_to_dict(asm)
    asm2 = Assembly('pose_rt2', _UNITS, base_path=Path('/tmp'))
    plane2, a2, b2 = _instance('plane'), _instance('left'), _instance('right')
    a2.translate(_A_X_M * 1000.0 * mm, 0.0 * mm, 0.0 * mm)
    b2.translate(_B_START[0] * 1000.0 * mm,
                 _B_START[1] * 1000.0 * mm,
                 _B_START[2] * 1000.0 * mm)
    asm2._instances.extend((plane2, a2, b2))
    _load_mates(asm2, rows)
    _GLOBAL_CACHE.clear(asm2)
    result2 = solve_assembly(asm2, backend='numpy')
    assert result2.converged, result2.summary()
    np.testing.assert_allclose(b2.transform, pose_b, atol=1e-12)
    assert abs(_signed_mid_gap(plane2, a2, b2)) <= _MIRROR_TOL_M


def test_unknown_mate_kind_is_refused_without_min_reader_bump(monkeypatch):
    """Base readers refuse kind SYMMETRIC; this dump does not bump min_reader."""
    _require_api()
    from kenforma.assembly.external import (
        ASSEMBLY_READER_VERSION, dump_assembly_min_reader,
    )
    from kenforma.assembly.subassembly import SubassemblyLoadError
    asm, plane, a, b, mc = _mirror_assembly('old_reader')
    assert ASSEMBLY_READER_VERSION == 1
    assert dump_assembly_min_reader(asm) is None
    rows = [dict(r) for r in mates_to_dict(asm) if r['kind'] == 'SYMMETRIC']
    assert rows[0]['kind'] == 'SYMMETRIC'

    class _BaseMateType:
        def __getitem__(self, name):
            if name == 'SYMMETRIC':
                raise KeyError(name)
            return MateType[name]

    monkeypatch.setattr(kasm, 'MateType', _BaseMateType())
    asm2 = Assembly('old_reader2', _UNITS, base_path=Path('/tmp'))
    asm2._instances.extend((_instance('plane'), _instance('left'),
                            _instance('right')))
    with pytest.raises(
            SubassemblyLoadError, match="unknown mate kind 'SYMMETRIC'"):
        _load_mates(asm2, rows)


def test_non_symmetric_fingerprint_has_no_plane_slot():
    _require_api()
    asm = Assembly('plain_fp', _UNITS, base_path=Path('/tmp'))
    a = _instance('a')
    b = _instance('b')
    asm._instances.extend((a, b))
    asm.mate_midplane(a.face('+X'), b.face('+X'), name='mid')
    fp = _mate_fingerprint(asm)
    assert all(len(row) == 3 for row in fp)


def test_unrolled_jax_graph_has_a_symmetric_row():
    _require_api()
    pytest.importorskip('jax')
    asm, plane, a, b, mc = _mirror_assembly('unrolled')
    _GLOBAL_CACHE.clear(asm)
    result = solve_assembly(asm, backend='dense', graph='unrolled')
    assert result.converged, result.summary()
    assert abs(_signed_mid_gap(plane, a, b)) <= _MIRROR_TOL_M


def _rigid_insert(parent, leaf, name):
    """Part-less rigid subassembly owning *leaf*."""
    child = Assembly(name, _UNITS, base_path=Path('/tmp'))
    child._instances.append(leaf)
    sub = SubassemblyInstance(
        name, Path(f'{name}.kenforma'), child, parent, flexible=False,
    )
    child._host_assembly = parent
    parent._subassemblies.append(sub)
    return sub


def _assert_mirrored(plane_leaf, a_leaf, b_leaf, R_b0, start_pb):
    n = plane_leaf.transform[:3, :3] @ np.array([1.0, 0.0, 0.0])
    pa = _world(a_leaf, [0.0, 0.0, 0.0])
    pb = _world(b_leaf, [0.0, 0.0, 0.0])
    pp = _world(plane_leaf, [0.0, 0.0, 0.0])
    da = float(np.dot(pa - pp, n))
    db = float(np.dot(pb - pp, n))
    assert db == pytest.approx(-da, abs=_MIRROR_TOL_M)
    assert abs(_signed_mid_gap(plane_leaf, a_leaf, b_leaf)) <= _MIRROR_TOL_M
    assert abs(float(np.dot(pb - start_pb, n))) > 1e-4
    np.testing.assert_allclose(
        b_leaf.transform[:3, :3], R_b0, atol=_ROT_TOL)


@pytest.mark.parametrize('backend', ['dense', 'numpy', 'sparse'])
def test_symmetric_on_a_rigid_subassembly_mirrors_and_keeps_the_plane(backend):
    """Parent SYMMETRIC onto B inside a rigid insert rewrites entity_b.

    The free body is the rigid sub, and B's world face point must land
    at the mirror of A, not merely report CONVERGED.
    """
    _require_api()
    parent = Assembly(f'rigid_b_{backend}', _UNITS, base_path=Path('/tmp'))
    plane = _instance('plane')
    a = _instance('left')
    b = _instance('right')
    parent._instances.extend((plane, a))
    b_sub = _rigid_insert(parent, b, 'right_asm')
    parent.mate_fixed(plane, name='ground_plane')
    parent.mate_fixed(a, name='ground_left')
    a.translate(_A_X_M * 1000.0 * mm, 0.0 * mm, 0.0 * mm)
    b_sub.translate(_B_START[0] * 1000.0 * mm,
                    _B_START[1] * 1000.0 * mm,
                    _B_START[2] * 1000.0 * mm)
    parent.mate_symmetric(
        _x_face(a, '+X', 0.0), _x_face(b, '+X', 0.0),
        _x_face(plane, '+X', 0.0), name='sym')
    rewritten, conflicts = collect_solve_mates(parent)
    assert conflicts == []
    mc = [m for m in rewritten if m.kind == MateType.SYMMETRIC][0]
    assert isinstance(mc.entity_plane, FaceRef)
    assert mc.entity_plane.instance is plane
    assert mc.entity_b.instance is b_sub
    assert mc.entity_a.instance is a
    R_b0 = b.transform[:3, :3].copy()
    start_pb = _world(b, [0.0, 0.0, 0.0]).copy()
    _GLOBAL_CACHE.clear(parent)
    result = solve_assembly(parent, backend=backend)
    assert result.converged, result.summary()
    assert result.n_constraints == 1
    _assert_mirrored(plane, a, b, R_b0, start_pb)


@pytest.mark.parametrize('backend', ['dense', 'numpy', 'sparse'])
def test_symmetric_with_plane_inside_a_rigid_insert_keeps_entity_plane(backend):
    """A plane inside a rigid insert must be rewritten onto that body."""
    _require_api()
    parent = Assembly(f'rigid_plane_{backend}', _UNITS, base_path=Path('/tmp'))
    plane = _instance('plane')
    a = _instance('left')
    b = _instance('right')
    parent._instances.extend((a, b))
    plane_sub = _rigid_insert(parent, plane, 'plane_asm')
    parent.mate_fixed(plane_sub, name='ground_plane')
    parent.mate_fixed(a, name='ground_left')
    a.translate(_A_X_M * 1000.0 * mm, 0.0 * mm, 0.0 * mm)
    b.translate(_B_START[0] * 1000.0 * mm,
                _B_START[1] * 1000.0 * mm,
                _B_START[2] * 1000.0 * mm)
    parent.mate_symmetric(
        _x_face(a, '+X', 0.0), _x_face(b, '+X', 0.0),
        _x_face(plane, '+X', 0.0), name='sym')
    rewritten, conflicts = collect_solve_mates(parent)
    assert conflicts == []
    mc = [m for m in rewritten if m.kind == MateType.SYMMETRIC][0]
    assert mc.entity_plane.instance is plane_sub
    assert mc.entity_a.instance is a
    assert mc.entity_b.instance is b
    R_b0 = b.transform[:3, :3].copy()
    start_pb = _world(b, [0.0, 0.0, 0.0]).copy()
    _GLOBAL_CACHE.clear(parent)
    result = solve_assembly(parent, backend=backend)
    assert result.converged, result.summary()
    assert result.n_constraints == 1
    _assert_mirrored(plane, a, b, R_b0, start_pb)


@pytest.mark.parametrize('backend', ['dense', 'numpy', 'sparse'])
def test_symmetric_spanning_two_rigid_inserts_mirrors_and_keeps_all_three(
        backend):
    """SYMMETRIC between two rigid inserts, plane on the parent."""
    _require_api()
    parent = Assembly(f'two_rigid_{backend}', _UNITS, base_path=Path('/tmp'))
    plane = _instance('plane')
    a = _instance('left')
    b = _instance('right')
    parent._instances.append(plane)
    a_sub = _rigid_insert(parent, a, 'left_asm')
    b_sub = _rigid_insert(parent, b, 'right_asm')
    parent.mate_fixed(plane, name='ground_plane')
    parent.mate_fixed(a_sub, name='ground_left')
    a_sub.translate(_A_X_M * 1000.0 * mm, 0.0 * mm, 0.0 * mm)
    b_sub.translate(_B_START[0] * 1000.0 * mm,
                    _B_START[1] * 1000.0 * mm,
                    _B_START[2] * 1000.0 * mm)
    parent.mate_symmetric(
        _x_face(a, '+X', 0.0), _x_face(b, '+X', 0.0),
        _x_face(plane, '+X', 0.0), name='sym')
    rewritten, conflicts = collect_solve_mates(parent)
    assert conflicts == []
    mc = [m for m in rewritten if m.kind == MateType.SYMMETRIC][0]
    assert mc.entity_a.instance is a_sub
    assert mc.entity_b.instance is b_sub
    assert mc.entity_plane.instance is plane
    R_b0 = b.transform[:3, :3].copy()
    start_pb = _world(b, [0.0, 0.0, 0.0]).copy()
    _GLOBAL_CACHE.clear(parent)
    result = solve_assembly(parent, backend=backend)
    assert result.converged, result.summary()
    assert result.n_constraints == 1
    _assert_mirrored(plane, a, b, R_b0, start_pb)


@pytest.mark.parametrize('backend', ['dense', 'numpy', 'sparse'])
def test_symmetric_missing_plane_is_not_silently_skipped(backend):
    """A SYMMETRIC row without entity_plane must refuse, not CONVERGED."""
    _require_api()
    asm = Assembly(f'incomplete_{backend}', _UNITS, base_path=Path('/tmp'))
    plane = _instance('plane')
    a = _instance('left')
    b = _instance('right')
    asm._instances.extend((plane, a, b))
    asm.mate_fixed(plane, name='ground_plane')
    asm.mate_fixed(a, name='ground_left')
    b.translate(30.0 * mm, 4.0 * mm, 5.0 * mm)
    asm._record_mate(MateConstraint(
        kind=MateType.SYMMETRIC,
        entity_a=_x_face(a, '+X', 0.0),
        entity_b=_x_face(b, '+X', 0.0),
        name='sym',
    ))
    with pytest.raises(ValueError) as exc:
        solve_assembly(asm, backend=backend)
    assert str(exc.value) == kasm.SYMMETRIC_MISSING_PLANE.format(name='sym')


def _rigid_insert_leaves(parent, leaves, name):
    """Part-less rigid subassembly owning every *leaf*."""
    child = Assembly(name, _UNITS, base_path=Path('/tmp'))
    child._instances.extend(leaves)
    sub = SubassemblyInstance(
        name, Path(f'{name}.kenforma'), child, parent, flexible=False,
    )
    child._host_assembly = parent
    parent._subassemblies.append(sub)
    return sub


@pytest.mark.parametrize('backend', ['dense', 'numpy', 'sparse'])
def test_symmetric_a_and_b_in_one_rigid_sub_with_external_plane(backend):
    """K1: A and B in one rigid insert, plane outside, must still constrain.

    The 2-entity ``sa is sb`` early return would drop this row, then
    every backend would report CONVERGED with n_constraints 0 while the
    mid-gap stayed 0.020 m. Rewrite A and B onto the rigid body and
    keep the plane; the sub centres on the plane.
    """
    _require_api()
    parent = Assembly(f'pair_rigid_{backend}', _UNITS, base_path=Path('/tmp'))
    plane = _instance('plane')
    a = _instance('left')
    b = _instance('right')
    parent._instances.append(plane)
    a.translate(_A_X_M * 1000.0 * mm, 0.0 * mm, 0.0 * mm)
    b.translate(_B_START[0] * 1000.0 * mm,
                _B_START[1] * 1000.0 * mm,
                _B_START[2] * 1000.0 * mm)
    pair = _rigid_insert_leaves(parent, [a, b], 'pair_asm')
    parent.mate_fixed(plane, name='ground_plane')
    parent.mate_symmetric(
        _x_face(a, '+X', 0.0), _x_face(b, '+X', 0.0),
        _x_face(plane, '+X', 0.0), name='sym')
    rewritten, conflicts = collect_solve_mates(parent)
    assert SUBASSEMBLY_RIGID not in conflicts
    mc = [m for m in rewritten if m.kind == MateType.SYMMETRIC][0]
    assert mc.entity_a.instance is pair
    assert mc.entity_b.instance is pair
    assert mc.entity_plane.instance is plane
    R_b0 = b.transform[:3, :3].copy()
    start_pb = _world(b, [0.0, 0.0, 0.0]).copy()
    start_gap = abs(_signed_mid_gap(plane, a, b))
    assert start_gap == pytest.approx(0.020, abs=1e-12)
    _GLOBAL_CACHE.clear(parent)
    result = solve_assembly(parent, backend=backend)
    assert result.converged, result.summary()
    assert result.n_constraints == 1, result.summary()
    _assert_mirrored(plane, a, b, R_b0, start_pb)
    assert abs(_signed_mid_gap(plane, a, b)) <= _MIRROR_TOL_M


@pytest.mark.parametrize('backend', ['dense', 'numpy', 'sparse'])
def test_symmetric_all_three_in_one_rigid_sub_is_not_silently_converged(
        backend):
    """A, B, and the plane inside one rigid insert cannot be satisfied.

    The row is kept (a 3-entity mate does not take the 2-entity drop) so
    the residual stays 0.020 m and the solve reports not-converged
    rather than CONVERGED with n_constraints 0.
    """
    _require_api()
    parent = Assembly(f'all_rigid_{backend}', _UNITS, base_path=Path('/tmp'))
    plane = _instance('plane')
    a = _instance('left')
    b = _instance('right')
    a.translate(_A_X_M * 1000.0 * mm, 0.0 * mm, 0.0 * mm)
    b.translate(_B_START[0] * 1000.0 * mm,
                _B_START[1] * 1000.0 * mm,
                _B_START[2] * 1000.0 * mm)
    _rigid_insert_leaves(parent, [plane, a, b], 'all_asm')
    parent.mate_symmetric(
        _x_face(a, '+X', 0.0), _x_face(b, '+X', 0.0),
        _x_face(plane, '+X', 0.0), name='sym')
    rewritten, conflicts = collect_solve_mates(parent)
    assert SUBASSEMBLY_RIGID not in conflicts
    assert [m.kind for m in rewritten if m.kind == MateType.SYMMETRIC]
    _GLOBAL_CACHE.clear(parent)
    result = solve_assembly(parent, backend=backend)
    gap = abs(_signed_mid_gap(plane, a, b))
    assert gap == pytest.approx(0.020, abs=1e-9)
    assert not result.converged, result.summary()
    assert result.n_constraints >= 1, result.summary()


def _offset_free_plane_assembly(name):
    """Dummy ground + three free bodies: offset points, distinct rotations."""
    asm = Assembly(name, _UNITS, base_path=Path('/tmp'))
    dummy = _instance('ground')
    plane = _instance('plane')
    a = _instance('left')
    b = _instance('right')
    asm._instances.extend((dummy, plane, a, b))
    asm.mate_fixed(dummy, name='ground')
    plane.translate(1.0 * mm, 2.0 * mm, -1.0 * mm)
    a.translate(_A_X_M * 1000.0 * mm, 1.0 * mm, 0.0 * mm)
    b.translate(_B_START[0] * 1000.0 * mm,
                _B_START[1] * 1000.0 * mm,
                _B_START[2] * 1000.0 * mm)
    plane.rotate_z(30.0 * degree)
    plane.rotate_x(-12.0 * degree)
    a.rotate_z(20.0 * degree)
    b.rotate_x(15.0 * degree)
    b.rotate_z(-8.0 * degree)
    fa = a.face(
        '+X', normal=np.array([1.0, 0.0, 0.0]),
        point=np.array([0.0, 0.002, 0.0]),
    )
    fb = b.face(
        '+X', normal=np.array([1.0, 0.0, 0.0]),
        point=np.array([0.0, -0.003, 0.001]),
    )
    fp = plane.face(
        '+X', normal=np.array([1.0, 0.0, 0.0]),
        point=np.array([0.0, 0.001, -0.002]),
    )
    mc = asm.mate_symmetric(fa, fb, fp, name='sym')
    return asm, dummy, plane, a, b, mc


def _sparse_fd_jacobian(prob, x, eps=1e-7):
    J = np.zeros((prob.n_residuals, prob.n_vars))
    for k in range(prob.n_vars):
        xp = x.copy()
        xp[k] += eps
        xm = x.copy()
        xm[k] -= eps
        J[:, k] = (prob.residuals(xp) - prob.residuals(xm)) / (2.0 * eps)
    return J


def test_offset_points_free_plane_sparse_jacobian_matches_fd():
    """K2: offset face points, distinct rotations, ungrounded plane.

    Sparse translation columns match a central-difference Jacobian of
    the residual; rotation columns of the analytic J are identically 0
    while FD rotation columns are not (stop-gradient is doing work).
    Numpy energy equals r² and its translation gradient equals 2 r J.
    """
    _require_api()
    asm, dummy, plane, a, b, mc = _offset_free_plane_assembly('k2_jac')
    free = [plane, a, b]
    allT = {i.name: i.transform.copy() for i in (dummy, plane, a, b)}
    x = np.concatenate([_pack_pose(i) for i in free])
    mates = [m for m in asm.mates if m.kind != MateType.FIXED]
    r_mate = np.array([mc.residual()])
    r_np = _compute_residuals(x, free, allT, mates)
    prob = SparseMateProblem(free, allT, mates)
    r_sp = prob.residuals(x)
    np.testing.assert_allclose(r_np, r_mate, atol=1e-15)
    np.testing.assert_allclose(r_sp, r_mate, atol=1e-15)
    assert r_sp.shape == (1,)
    assert abs(float(r_sp[0])) > 1e-4

    J = prob.jacobian(x).toarray()
    J_fd = _sparse_fd_jacobian(prob, x)
    assert J.shape == (1, 18)
    n_free = prob.n_vars // 6
    rot_fd = []
    for i in range(n_free):
        sl_t = slice(i * 6, i * 6 + 3)
        sl_r = slice(i * 6 + 3, i * 6 + 6)
        np.testing.assert_allclose(J[:, sl_t], J_fd[:, sl_t], atol=1e-9)
        np.testing.assert_allclose(J[:, sl_r], 0.0, atol=1e-15)
        rot_fd.append(np.linalg.norm(J_fd[:, sl_r]))
    assert max(rot_fd) > 1e-4

    pack = pack_assembly(
        free, {dummy.name: dummy.transform.copy()}, mates, pad=False)
    energy, grad = numpy_value_and_grad(x, pack)
    assert energy == pytest.approx(float(np.dot(r_np, r_np)), abs=1e-15)
    expected = 2.0 * float(r_np[0]) * J[0]
    trans = np.zeros(x.size, dtype=bool)
    trans[0::6] = trans[1::6] = trans[2::6] = True
    np.testing.assert_allclose(grad[trans], expected[trans], atol=1e-10)
    np.testing.assert_allclose(grad[~trans], 0.0, atol=1e-15)

    try:
        import jax
    except ImportError:
        return
    jax.config.update('jax_enable_x64', True)
    from kenforma.assembly.batched_mates import make_batched_objective
    pack_j = pack_assembly(
        free, {dummy.name: dummy.transform.copy()}, mates, pad=True)
    e_j, g_j = make_batched_objective(pack_j)(x)
    assert e_j == pytest.approx(energy, abs=1e-12)
    np.testing.assert_allclose(g_j[trans], grad[trans], atol=1e-9)
    np.testing.assert_allclose(g_j[~trans], 0.0, atol=1e-12)


@pytest.mark.parametrize('backend', ['dense', 'numpy', 'sparse'])
def test_offset_points_free_plane_solves_without_tilt(backend):
    """Same K2 fixture: one row, residual → 0, authored rotations held."""
    _require_api()
    asm, dummy, plane, a, b, mc = _offset_free_plane_assembly(
        f'k2_solve_{backend}')
    R0 = {
        'plane': plane.transform[:3, :3].copy(),
        'a': a.transform[:3, :3].copy(),
        'b': b.transform[:3, :3].copy(),
    }
    _GLOBAL_CACHE.clear(asm)
    result = solve_assembly(asm, backend=backend)
    assert result.converged, result.summary()
    assert result.n_constraints == 1
    assert abs(mc.residual()) <= _MIRROR_TOL_M
    np.testing.assert_allclose(plane.transform[:3, :3], R0['plane'], atol=_ROT_TOL)
    np.testing.assert_allclose(a.transform[:3, :3], R0['a'], atol=_ROT_TOL)
    np.testing.assert_allclose(b.transform[:3, :3], R0['b'], atol=_ROT_TOL)



def _direct_face(inst, name, normal, point=(0.0, 0.0, 0.0)):
    """A FaceRef that does not go through PartInstance.face()."""
    return FaceRef(
        instance=inst,
        name=name,
        normal_local=np.asarray(normal, dtype=float),
        point_local=np.asarray(point, dtype=float),
    )


def test_face_refuses_a_zero_normal():
    inst = _instance('p')
    with pytest.raises(ValueError) as exc:
        inst.face('plane', normal=np.array([0.0, 0.0, 0.0]),
                  point=np.array([0.0, 0.0, 0.0]))
    assert str(exc.value) == kasm.FACE_DEGENERATE_NORMAL


@pytest.mark.parametrize('normal', [
    np.array([1e-16, 0.0, 0.0]),
    np.array([0.0, 1e-13, 0.0]),
    np.array([np.nextafter(1e-12, 0.0), 0.0, 0.0]),
])
def test_face_refuses_a_near_zero_normal(normal):
    inst = _instance('p')
    with pytest.raises(ValueError) as exc:
        inst.face('plane', normal=normal, point=np.array([0.0, 0.0, 0.0]))
    assert str(exc.value) == kasm.FACE_DEGENERATE_NORMAL


@pytest.mark.parametrize('normal', [
    np.array([np.nan, 0.0, 0.0]),
    np.array([np.inf, 0.0, 0.0]),
    np.array([-np.inf, 0.0, 1.0]),
])
def test_face_refuses_a_non_finite_normal(normal):
    inst = _instance('p')
    with pytest.raises(ValueError) as exc:
        inst.face('plane', normal=normal, point=np.array([0.0, 0.0, 0.0]))
    assert str(exc.value) == kasm.FACE_DEGENERATE_NORMAL


def test_face_still_unitizes_a_non_unit_normal():
    inst = _instance('p')
    face = inst.face('plane', normal=np.array([2.0, 0.0, 0.0]),
                     point=np.array([0.0, 0.0, 0.0]))
    np.testing.assert_allclose(face.normal_local, [1.0, 0.0, 0.0], atol=1e-12)


def test_canonical_normal_refuses_a_zero_override():
    with pytest.raises(ValueError) as exc:
        PartInstance._canonical_normal('plane', [0.0, 0.0, 0.0])
    assert str(exc.value) == kasm.FACE_DEGENERATE_NORMAL


def test_mate_symmetric_refuses_a_zero_plane_normal():
    """KR-B N4: a zero plane normal is refused at authoring, not NaN later."""
    _require_api()
    asm, plane, a, b = _zero_plane_instances('zero_face')
    fa = _x_face(a, '+X', 0.0)
    fb = _x_face(b, '+X', 0.0)
    with pytest.raises(ValueError) as exc:
        asm.mate_symmetric(
            fa, fb,
            plane.face('plane', normal=np.array([0.0, 0.0, 0.0]),
                       point=np.array([0.0, 0.0, 0.0])),
            name='sym',
        )
    assert str(exc.value) == kasm.FACE_DEGENERATE_NORMAL


def test_mate_symmetric_refuses_a_direct_zero_plane_face_ref():
    """A raw FaceRef with a zero plane normal used to residual 0 and
    report CONVERGED. Refuse it at mate_symmetric."""
    _require_api()
    asm, plane, a, b = _zero_plane_instances('zero_direct')
    with pytest.raises(ValueError) as exc:
        asm.mate_symmetric(
            _direct_face(a, '+X', [1.0, 0.0, 0.0]),
            _direct_face(b, '+X', [1.0, 0.0, 0.0]),
            _direct_face(plane, 'plane', [0.0, 0.0, 0.0]),
            name='sym',
        )
    assert str(exc.value) == kasm.SYMMETRIC_DEGENERATE_NORMAL


def test_mate_symmetric_refuses_a_direct_near_zero_plane_face_ref():
    _require_api()
    asm, plane, a, b = _zero_plane_instances('near_direct')
    with pytest.raises(ValueError) as exc:
        asm.mate_symmetric(
            _direct_face(a, '+X', [1.0, 0.0, 0.0]),
            _direct_face(b, '+X', [1.0, 0.0, 0.0]),
            _direct_face(plane, 'plane', [1e-16, 0.0, 0.0]),
            name='sym',
        )
    assert str(exc.value) == kasm.SYMMETRIC_DEGENERATE_NORMAL


@pytest.mark.parametrize('normal', [
    np.array([np.nan, 0.0, 0.0]),
    np.array([np.inf, 0.0, 0.0]),
    np.array([-np.inf, 0.0, 1.0]),
])
def test_mate_symmetric_refuses_a_non_finite_plane_normal(normal):
    _require_api()
    asm, plane, a, b = _zero_plane_instances('nonfinite')
    with pytest.raises(ValueError) as exc:
        asm.mate_symmetric(
            _direct_face(a, '+X', [1.0, 0.0, 0.0]),
            _direct_face(b, '+X', [1.0, 0.0, 0.0]),
            _direct_face(plane, 'plane', normal),
            name='sym',
        )
    assert str(exc.value) == kasm.SYMMETRIC_DEGENERATE_NORMAL


def test_mate_symmetric_refuses_a_zero_normal_on_face_a():
    _require_api()
    asm, plane, a, b = _zero_plane_instances('zero_a')
    with pytest.raises(ValueError) as exc:
        asm.mate_symmetric(
            _direct_face(a, '+X', [0.0, 0.0, 0.0]),
            _direct_face(b, '+X', [1.0, 0.0, 0.0]),
            _direct_face(plane, 'plane', [1.0, 0.0, 0.0]),
            name='sym',
        )
    assert str(exc.value) == kasm.SYMMETRIC_DEGENERATE_NORMAL


def _zero_plane_instances(name):
    asm = Assembly(name, _UNITS, base_path=Path('/tmp'))
    plane = _instance('plane')
    a = _instance('left')
    b = _instance('right')
    asm._instances.extend((plane, a, b))
    asm.mate_fixed(plane, name='ground_plane')
    asm.mate_fixed(a, name='ground_left')
    a.translate(_A_X_M * 1000.0 * mm, 0.0 * mm, 0.0 * mm)
    b.translate(_B_START[0] * 1000.0 * mm,
                _B_START[1] * 1000.0 * mm,
                _B_START[2] * 1000.0 * mm)
    return asm, plane, a, b
