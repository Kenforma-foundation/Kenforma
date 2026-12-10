"""WIDTH mate: a tab centred between two parallel faces (SolidWorks Width).

``Assembly.mate_width(a1, a2, b1, b2)`` drives the midpoint of the
``b`` face pair onto the midpoint of the ``a`` face pair along
``a1``'s normal. It reuses the MIDPLANE translational row (current R,
no rotation gradient), so it never tilts a part. Widths may differ;
no size is stored.

Fixture: Part-less instances with explicit face points (SI metres).
Slot ``a`` has walls at local x = 0 and x = 20 mm; tab ``b`` has sides
at local x = 0 and x = 6 mm. Centred means the tab's mid-plane
(3 mm local) sits on the slot's (10 mm), so ``b``'s world x
translation is 7 mm. Every pin below fails on main (no
``mate_width`` / ``MateType.WIDTH``).
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

import kenforma.assembly as kasm
from kenforma.assembly import Assembly, FaceRef, MateConstraint, MateType, PartInstance
from kenforma.assembly.batched_mates import pack_assembly
from kenforma.assembly.solver import (
    _GLOBAL_CACHE, _compute_residuals, _mate_fingerprint, _pack_pose,
    solve_assembly,
)
from kenforma.assembly.subassembly import (
    SubassemblyInstance, _load_mates, collect_solve_mates, mates_to_dict,
)
from kenforma.units import UnitSystem, degree, mm

_UNITS = UnitSystem('mm', 'degree')
_SLOT_M = 0.020
_TAB_M = 0.006
_CENTRE_TOL_M = 1e-8
_ROT_TOL = 1e-8


def _instance(name):
    return PartInstance(name=name, source_path=Path(f'{name}.kenforma'),
                        part=None, units=_UNITS)


def _x_pair(inst, width_m):
    """``(-X wall at 0, +X wall at width)`` as explicit FaceRefs."""
    return (
        inst.face('-X', normal=np.array([-1.0, 0.0, 0.0]),
                  point=np.array([0.0, 0.0, 0.0])),
        inst.face('+X', normal=np.array([1.0, 0.0, 0.0]),
                  point=np.array([width_m, 0.0, 0.0])),
    )


def _slot_and_tab(name, rz=0.0, start=(3.0, 4.0, 5.0)):
    asm = Assembly(name, _UNITS, base_path=Path('/tmp'))
    a = _instance('slot')
    b = _instance('tab')
    asm._instances.extend((a, b))
    asm.mate_fixed(a, name='ground')
    if rz:
        a.rotate_z(rz * degree)
        b.rotate_z(rz * degree)
    b.translate(start[0] * mm, start[1] * mm, start[2] * mm)
    a1, a2 = _x_pair(a, _SLOT_M)
    b1, b2 = _x_pair(b, _TAB_M)
    mc = asm.mate_width(a1, a2, b1, b2, name='width')
    return asm, a, b, mc


def _world(inst, local):
    return (inst.transform @ np.append(np.asarray(local, float), 1.0))[:3]


def _centre_gap(a, b):
    """Signed gap between the two pair midpoints along a's world +X."""
    n = a.transform[:3, :3] @ np.array([1.0, 0.0, 0.0])
    mid_a = _world(a, [_SLOT_M / 2, 0.0, 0.0])
    mid_b = _world(b, [_TAB_M / 2, 0.0, 0.0])
    return float(np.dot(mid_b - mid_a, n))


def test_mate_width_records_a_width_mate_with_four_faces():
    asm, a, b, mc = _slot_and_tab('record')
    assert mc.kind == MateType.WIDTH
    assert mc.entity_a.instance is a and mc.entity_a2.instance is a
    assert mc.entity_b.instance is b and mc.entity_b2.instance is b
    # Start: tab mid at 3 + 3 = 6 mm, slot mid at 10 mm; n = a1's
    # normal (-X), so dot(mid_b - mid_a, n) = +4 mm.
    assert mc.residual() == pytest.approx(0.004, abs=1e-12)


@pytest.mark.parametrize('backend', ['dense', 'numpy', 'sparse'])
@pytest.mark.parametrize('rz', [0.0, 90.0])
def test_width_centres_a_narrower_tab_in_the_slot(backend, rz):
    asm, a, b, mc = _slot_and_tab(f'centre_{backend}_{int(rz)}', rz=rz)
    R_a0 = a.transform[:3, :3].copy()
    R_b0 = b.transform[:3, :3].copy()
    if rz:
        assert abs(float(R_a0[0, 1])) > 0.5  # authored Rz, not identity
    assert abs(_centre_gap(a, b)) > 1e-3
    _GLOBAL_CACHE.clear(asm)
    result = solve_assembly(asm, backend=backend)
    assert result.converged, result.summary()
    assert abs(_centre_gap(a, b)) <= _CENTRE_TOL_M
    assert abs(asm.mate_residuals()['width']) <= _CENTRE_TOL_M
    # Equal side gaps: 7 mm each for a 6 mm tab in a 20 mm slot.
    n = a.transform[:3, :3] @ np.array([1.0, 0.0, 0.0])
    left = float(np.dot(_world(b, [0, 0, 0]) - _world(a, [0, 0, 0]), n))
    right = float(np.dot(_world(a, [_SLOT_M, 0, 0])
                         - _world(b, [_TAB_M, 0, 0]), n))
    assert left == pytest.approx(0.007, abs=1e-8)
    assert right == pytest.approx(0.007, abs=1e-8)
    # Translational only: the tab keeps its authored rotation.
    np.testing.assert_allclose(a.transform[:3, :3], R_a0, atol=_ROT_TOL)
    np.testing.assert_allclose(b.transform[:3, :3], R_b0, atol=_ROT_TOL)


def test_numpy_residual_matches_the_mate_residual():
    asm, a, b, mc = _slot_and_tab('numpy_row', rz=30.0)
    free = [b]
    all_T = {i.name: i.transform.copy() for i in asm.instances}
    x0 = _pack_pose(b)
    rows = _compute_residuals(x0, free, all_T, asm.mates)
    assert rows.shape == (1,)
    assert rows[0] == pytest.approx(mc.residual(), abs=1e-12)


def test_batched_pack_puts_width_in_the_midplane_bucket():
    asm, a, b, mc = _slot_and_tab('pack')
    pack = pack_assembly([b], {'slot': a.transform.copy()}, asm.mates,
                         pad=False)
    g = pack.mates['midplane']
    np.testing.assert_allclose(g['pa'][0], [_SLOT_M / 2, 0.0, 0.0],
                               atol=1e-15)
    np.testing.assert_allclose(g['pb'][0], [_TAB_M / 2, 0.0, 0.0],
                               atol=1e-15)
    np.testing.assert_allclose(g['na'][0], [-1.0, 0.0, 0.0], atol=1e-15)


def test_width_is_a_sparse_auto_kind():
    from kenforma.assembly.solver import _SPARSE_AUTO_KIND_NAMES
    assert 'WIDTH' in _SPARSE_AUTO_KIND_NAMES


def test_fingerprint_sees_the_second_faces():
    asm1, a1, b1, _ = _slot_and_tab('fp1')
    asm2 = Assembly('fp2', _UNITS, base_path=Path('/tmp'))
    a = _instance('slot')
    b = _instance('tab')
    asm2._instances.extend((a, b))
    b.translate(3.0 * mm, 4.0 * mm, 5.0 * mm)
    asm2.mate_fixed(a, name='ground')
    s1, _ = _x_pair(a, _SLOT_M)
    _, wider = _x_pair(a, 0.030)
    t1, t2 = _x_pair(b, _TAB_M)
    asm2.mate_width(s1, wider, t1, t2, name='width')
    assert _mate_fingerprint(asm1) != _mate_fingerprint(asm2)


def test_width_round_trips_through_the_mate_dump():
    asm, a, b, mc = _slot_and_tab('dump')
    rows = mates_to_dict(asm)
    rec = [r for r in rows if r['kind'] == 'WIDTH'][0]
    assert rec['entity_a2']['point_local'] == [_SLOT_M, 0.0, 0.0]
    assert rec['entity_b2']['point_local'] == [_TAB_M, 0.0, 0.0]
    asm2 = Assembly('dump2', _UNITS, base_path=Path('/tmp'))
    asm2._instances.extend((a, b))
    _load_mates(asm2, rows)
    got = [m for m in asm2.mates if m.kind == MateType.WIDTH][0]
    np.testing.assert_allclose(got.entity_a2.point_local, [_SLOT_M, 0, 0])
    np.testing.assert_allclose(got.entity_b2.point_local, [_TAB_M, 0, 0])
    assert got.residual() == pytest.approx(mc.residual(), abs=1e-15)


def test_a_width_row_missing_its_second_face_is_refused():
    from kenforma.assembly.subassembly import SubassemblyLoadError
    asm, a, b, mc = _slot_and_tab('dump_bad')
    rows = [r for r in mates_to_dict(asm) if r['kind'] == 'WIDTH']
    rows[0].pop('entity_b2')
    asm2 = Assembly('dump_bad2', _UNITS, base_path=Path('/tmp'))
    asm2._instances.extend((a, b))
    with pytest.raises(SubassemblyLoadError, match='second part'):
        _load_mates(asm2, rows)


def test_other_mate_dumps_gain_no_width_keys():
    asm = Assembly('plain', _UNITS, base_path=Path('/tmp'))
    a = _instance('a')
    b = _instance('b')
    asm._instances.extend((a, b))
    asm.mate_midplane(a.face('+X'), b.face('+X'), name='mid')
    asm.mate_coincident(a.face('+Z'), b.face('-Z'), name='flush')
    for rec in mates_to_dict(asm):
        assert 'entity_a2' not in rec and 'entity_b2' not in rec


def _pairs():
    asm = Assembly('refuse', _UNITS, base_path=Path('/tmp'))
    a = _instance('slot')
    b = _instance('tab')
    c = _instance('other')
    asm._instances.extend((a, b, c))
    return asm, a, b, c


def test_width_refuses_a_pair_that_is_not_parallel():
    asm, a, b, _ = _pairs()
    a1, _ = _x_pair(a, _SLOT_M)
    side = a.face('+Y', normal=np.array([0.0, 1.0, 0.0]),
                  point=np.array([0.0, 0.01, 0.0]))
    b1, b2 = _x_pair(b, _TAB_M)
    with pytest.raises(ValueError) as exc:
        asm.mate_width(a1, side, b1, b2)
    assert str(exc.value) == kasm.WIDTH_PAIR_NOT_PARALLEL.format(
        a='-X', b='+Y')
    assert asm.mates == []


def test_width_refuses_a_pair_in_one_plane():
    asm, a, b, _ = _pairs()
    a1, a2 = _x_pair(a, _SLOT_M)
    flat = b.face('+X', normal=np.array([1.0, 0.0, 0.0]),
                  point=np.array([0.0, 0.002, 0.0]))
    b1, _ = _x_pair(b, _TAB_M)
    with pytest.raises(ValueError) as exc:
        asm.mate_width(a1, a2, b1, flat)
    assert str(exc.value) == kasm.WIDTH_PAIR_ONE_PLANE.format(
        a='-X', b='+X')


def test_width_refuses_a_pair_split_across_instances():
    asm, a, b, c = _pairs()
    a1, _ = _x_pair(a, _SLOT_M)
    _, c2 = _x_pair(c, _SLOT_M)
    b1, b2 = _x_pair(b, _TAB_M)
    with pytest.raises(ValueError) as exc:
        asm.mate_width(a1, c2, b1, b2)
    assert str(exc.value) == kasm.WIDTH_PAIR_SAME_INSTANCE


def test_width_refuses_both_pairs_on_one_instance():
    asm, a, b, _ = _pairs()
    a1, a2 = _x_pair(a, _SLOT_M)
    with pytest.raises(ValueError) as exc:
        asm.mate_width(a1, a2, a1, a2)
    assert str(exc.value) == kasm.WIDTH_PAIRS_DIFFERENT_INSTANCES


def test_width_refuses_an_axis():
    asm, a, b, _ = _pairs()
    a1, a2 = _x_pair(a, _SLOT_M)
    b1, _ = _x_pair(b, _TAB_M)
    with pytest.raises(TypeError) as exc:
        asm.mate_width(a1, a2, b1, b.axis('Z'))
    assert str(exc.value) == kasm.WIDTH_NEEDS_FACES


def _ungrounded_k1(name):
    """Nothing grounded, a at Rz90 and b at Rz-90 (antiparallel pairs)."""
    asm = Assembly(name, _UNITS, base_path=Path('/tmp'))
    a = _instance('slot')
    b = _instance('tab')
    asm._instances.extend((a, b))
    a.rotate_z(90.0 * degree)
    b.rotate_z(-90.0 * degree)
    b.translate(15.0 * mm, 2.0 * mm, 80.0 * mm)
    a1, a2 = _x_pair(a, _SLOT_M)
    b1, b2 = _x_pair(b, _TAB_M)
    asm.mate_width(a1, a2, b1, b2, name='width')
    return asm, a, b


@pytest.mark.parametrize('backend', ['dense', 'numpy', 'sparse'])
def test_ungrounded_rotated_width_centres_without_tilt(backend):
    asm, a, b = _ungrounded_k1(f'k1_{backend}')
    R_a0 = a.transform[:3, :3].copy()
    R_b0 = b.transform[:3, :3].copy()
    _GLOBAL_CACHE.clear(asm)
    result = solve_assembly(asm, backend=backend)
    assert result.converged, result.summary()
    assert abs(asm.mate_residuals()['width']) <= _CENTRE_TOL_M
    np.testing.assert_allclose(a.transform[:3, :3], R_a0, atol=_ROT_TOL)
    np.testing.assert_allclose(b.transform[:3, :3], R_b0, atol=_ROT_TOL)


def test_unrolled_jax_graph_has_a_width_row():
    pytest.importorskip('jax')
    asm, a, b, mc = _slot_and_tab('unrolled')
    _GLOBAL_CACHE.clear(asm)
    result = solve_assembly(asm, backend='dense', graph='unrolled')
    assert result.converged, result.summary()
    assert abs(_centre_gap(a, b)) <= _CENTRE_TOL_M


def test_ten_mm_tab_centres_in_a_twenty_mm_slot():
    """Review pin: a 10 mm tab in a 20 mm slot, equal 5 mm gaps, no tilt."""
    tab_m = 0.010
    asm = Assembly('ten', _UNITS, base_path=Path('/tmp'))
    a = _instance('slot')
    b = _instance('tab')
    asm._instances.extend((a, b))
    asm.mate_fixed(a, name='ground')
    b.translate(3.0 * mm, 4.0 * mm, 5.0 * mm)
    a1, a2 = _x_pair(a, _SLOT_M)
    b1, b2 = _x_pair(b, tab_m)
    asm.mate_width(a1, a2, b1, b2, name='width')
    R_a0 = a.transform[:3, :3].copy()
    R_b0 = b.transform[:3, :3].copy()
    _GLOBAL_CACHE.clear(asm)
    result = solve_assembly(asm, backend='numpy')
    assert result.converged, result.summary()
    n = a.transform[:3, :3] @ np.array([1.0, 0.0, 0.0])
    mid_a = _world(a, [_SLOT_M / 2, 0.0, 0.0])
    mid_b = _world(b, [tab_m / 2, 0.0, 0.0])
    assert abs(float(np.dot(mid_b - mid_a, n))) <= _CENTRE_TOL_M
    left = float(np.dot(_world(b, [0, 0, 0]) - _world(a, [0, 0, 0]), n))
    right = float(np.dot(_world(a, [_SLOT_M, 0, 0])
                         - _world(b, [tab_m, 0, 0]), n))
    assert left == pytest.approx(0.005, abs=1e-8)
    assert right == pytest.approx(0.005, abs=1e-8)
    np.testing.assert_allclose(a.transform[:3, :3], R_a0, atol=_ROT_TOL)
    np.testing.assert_allclose(b.transform[:3, :3], R_b0, atol=_ROT_TOL)


def test_save_reload_resolve_keeps_the_pose():
    asm, a, b, mc = _slot_and_tab('pose_rt')
    _GLOBAL_CACHE.clear(asm)
    result = solve_assembly(asm, backend='numpy')
    assert result.converged, result.summary()
    pose_a = a.transform.copy()
    pose_b = b.transform.copy()
    rows = mates_to_dict(asm)
    asm2 = Assembly('pose_rt2', _UNITS, base_path=Path('/tmp'))
    a2 = _instance('slot')
    b2 = _instance('tab')
    b2.translate(3.0 * mm, 4.0 * mm, 5.0 * mm)
    asm2._instances.extend((a2, b2))
    _load_mates(asm2, rows)
    _GLOBAL_CACHE.clear(asm2)
    result2 = solve_assembly(asm2, backend='numpy')
    assert result2.converged, result2.summary()
    np.testing.assert_allclose(a2.transform, pose_a, atol=1e-12)
    np.testing.assert_allclose(b2.transform, pose_b, atol=1e-12)


def test_unknown_mate_kind_is_refused_without_min_reader_bump(monkeypatch):
    """Base readers refuse kind WIDTH; this dump does not bump min_reader.

    ``_load_mates`` looks up ``MateType[kind_name]``. A base tree has no
    ``WIDTH`` member, so a tip WIDTH dump raises
    ``SubassemblyLoadError: Assembly.from_dict: unknown mate kind 'WIDTH'.``
    Hide WIDTH on the live enum so that same path fires here.
    """
    from kenforma.assembly.external import (
        ASSEMBLY_READER_VERSION, dump_assembly_min_reader,
    )
    from kenforma.assembly.subassembly import SubassemblyLoadError
    asm, a, b, mc = _slot_and_tab('old_reader')
    assert ASSEMBLY_READER_VERSION == 1
    assert dump_assembly_min_reader(asm) is None
    rows = [dict(r) for r in mates_to_dict(asm) if r['kind'] == 'WIDTH']
    assert rows[0]['kind'] == 'WIDTH'

    class _BaseMateType:
        def __getitem__(self, name):
            if name == 'WIDTH':
                raise KeyError(name)
            return MateType[name]

    monkeypatch.setattr(kasm, 'MateType', _BaseMateType())
    asm2 = Assembly('old_reader2', _UNITS, base_path=Path('/tmp'))
    asm2._instances.extend((a, b))
    with pytest.raises(
            SubassemblyLoadError, match="unknown mate kind 'WIDTH'"):
        _load_mates(asm2, rows)


def test_non_width_fingerprint_has_no_second_face_slots():
    asm = Assembly('fp_plain', _UNITS, base_path=Path('/tmp'))
    a = _instance('a')
    b = _instance('b')
    asm._instances.extend((a, b))
    asm.mate_midplane(a.face('+X'), b.face('+X'), name='mid')
    fp = _mate_fingerprint(asm)
    assert len(fp) == 1
    assert len(fp[0]) == 3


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


def _assert_centred_no_tilt(slot_leaf, tab_leaf, slot_m, tab_m, R_slot0, R_tab0):
    n = slot_leaf.transform[:3, :3] @ np.array([1.0, 0.0, 0.0])
    mid_a = _world(slot_leaf, [slot_m / 2, 0.0, 0.0])
    mid_b = _world(tab_leaf, [tab_m / 2, 0.0, 0.0])
    assert abs(float(np.dot(mid_b - mid_a, n))) <= _CENTRE_TOL_M
    left = float(np.dot(_world(tab_leaf, [0, 0, 0])
                        - _world(slot_leaf, [0, 0, 0]), n))
    right = float(np.dot(_world(slot_leaf, [slot_m, 0, 0])
                         - _world(tab_leaf, [tab_m, 0, 0]), n))
    gap = (slot_m - tab_m) / 2.0
    assert left == pytest.approx(gap, abs=1e-8)
    assert right == pytest.approx(gap, abs=1e-8)
    np.testing.assert_allclose(
        slot_leaf.transform[:3, :3], R_slot0, atol=_ROT_TOL)
    np.testing.assert_allclose(
        tab_leaf.transform[:3, :3], R_tab0, atol=_ROT_TOL)


def test_width_on_a_rigid_subassembly_centres_and_keeps_a2_b2():
    """Parent WIDTH onto a slot inside a rigid insert carries a2/b2."""
    parent = Assembly('rigid_sub', _UNITS, base_path=Path('/tmp'))
    slot = _instance('slot')
    tab = _instance('tab')
    parent._instances.append(tab)
    slot_sub = _rigid_insert(parent, slot, 'inner')
    parent.mate_fixed(slot_sub, name='ground')
    tab.translate(3.0 * mm, 4.0 * mm, 5.0 * mm)
    a1, a2 = _x_pair(slot, _SLOT_M)
    b1, b2 = _x_pair(tab, _TAB_M)
    parent.mate_width(a1, a2, b1, b2, name='width')
    rewritten, conflicts = collect_solve_mates(parent)
    assert conflicts == []
    width_m = [m for m in rewritten if m.kind == MateType.WIDTH][0]
    assert isinstance(width_m.entity_a2, FaceRef)
    assert isinstance(width_m.entity_b2, FaceRef)
    assert width_m.entity_a2.instance is slot_sub
    assert width_m.entity_b2.instance is tab
    R_slot0 = slot.transform[:3, :3].copy()
    R_tab0 = tab.transform[:3, :3].copy()
    _GLOBAL_CACHE.clear(parent)
    result = solve_assembly(parent, backend='numpy')
    assert result.converged, result.summary()
    assert result.n_constraints > 0
    _assert_centred_no_tilt(slot, tab, _SLOT_M, _TAB_M, R_slot0, R_tab0)


def test_width_spanning_two_rigid_inserts_centres_and_keeps_a2_b2():
    """WIDTH between two rigid inserts rewrites both pairs onto the bodies."""
    parent = Assembly('two_rigid', _UNITS, base_path=Path('/tmp'))
    slot = _instance('slot')
    tab = _instance('tab')
    slot_sub = _rigid_insert(parent, slot, 'slot_asm')
    tab_sub = _rigid_insert(parent, tab, 'tab_asm')
    parent.mate_fixed(slot_sub, name='ground')
    tab_sub.translate(3.0 * mm, 4.0 * mm, 5.0 * mm)
    a1, a2 = _x_pair(slot, _SLOT_M)
    b1, b2 = _x_pair(tab, _TAB_M)
    parent.mate_width(a1, a2, b1, b2, name='width')
    rewritten, conflicts = collect_solve_mates(parent)
    assert conflicts == []
    width_m = [m for m in rewritten if m.kind == MateType.WIDTH][0]
    assert isinstance(width_m.entity_a2, FaceRef)
    assert isinstance(width_m.entity_b2, FaceRef)
    assert width_m.entity_a.instance is slot_sub
    assert width_m.entity_a2.instance is slot_sub
    assert width_m.entity_b.instance is tab_sub
    assert width_m.entity_b2.instance is tab_sub
    R_slot0 = slot.transform[:3, :3].copy()
    R_tab0 = tab.transform[:3, :3].copy()
    _GLOBAL_CACHE.clear(parent)
    result = solve_assembly(parent, backend='numpy')
    assert result.converged, result.summary()
    assert result.n_constraints > 0
    _assert_centred_no_tilt(slot, tab, _SLOT_M, _TAB_M, R_slot0, R_tab0)


def test_width_missing_second_faces_is_not_silently_skipped():
    """A WIDTH row without a2/b2 must refuse, not CONVERGED with 0 rows."""
    asm = Assembly('incomplete', _UNITS, base_path=Path('/tmp'))
    a = _instance('slot')
    b = _instance('tab')
    asm._instances.extend((a, b))
    asm.mate_fixed(a, name='ground')
    b.translate(3.0 * mm, 4.0 * mm, 5.0 * mm)
    a1, _a2 = _x_pair(a, _SLOT_M)
    b1, _b2 = _x_pair(b, _TAB_M)
    asm._record_mate(MateConstraint(
        kind=MateType.WIDTH, entity_a=a1, entity_b=b1, name='width',
    ))
    with pytest.raises(ValueError) as exc:
        solve_assembly(asm, backend='numpy')
    assert str(exc.value) == kasm.WIDTH_MISSING_SECOND_FACES.format(
        name='width')
