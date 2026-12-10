"""PATH mate: a point on one instance follows a line path on another.

``Assembly.mate_path(point, path)`` puts the point on the line segment.
With no percent or distance, the point may slide: the residual is the
clamped projection ``(p − p0) − clip(t, 0, 1)·(p1 − p0)`` in metres.
With ``percent`` or ``distance``, the point is pinned at that parameter
(three residuals: ``p − q``). Residuals are evaluated at the current
rotation with no rotation gradient.

Fixture (SI metres): a grounded rail with a 20 mm line along local +X,
and a free slider whose point starts 8 mm off the line. Every pin
below fails on main and on an l39_192 tree (no ``mate_path`` /
``MateType.PATH``). Pins 1–11 additionally fail on 065093ff by
assertion (unnormalized m² residual, infinite-line free mode,
unvalidated locks, loader bypass, JAX pad NaN, best-attempt noise).
"""

from __future__ import annotations

import math
import os
from pathlib import Path

import numpy as np
import pytest

import kenforma.assembly as kasm
from kenforma.assembly import (
    Assembly, MateConstraint, MateType, PartInstance,
)
try:
    from kenforma.assembly import PathRef, VertexRef
except ImportError:
    # Main / pre-l39_193 trees have no VertexRef / PathRef. Fail by
    # assertion in _require_api, not at collection.
    PathRef = None
    VertexRef = None
from kenforma.assembly.batched_mates import pack_assembly
from kenforma.assembly.solver import (
    _GLOBAL_CACHE, _compute_residuals, _mate_fingerprint, _pack_pose,
    solve_assembly,
)
from kenforma.assembly.subassembly import (
    SUBASSEMBLY_RIGID, SubassemblyInstance, _load_mates,
    collect_solve_mates, mates_to_dict,
)
from kenforma.units import UnitSystem, degree, mm

_UNITS = UnitSystem('mm', 'degree')
_ON_PATH_TOL_M = 1e-8
_ROT_TOL = 1e-8
_PATH_LEN_M = 0.020
_START = (0.005, 0.008, 0.003)  # metres: 5 mm along, 8 mm off, 3 mm off
_REQUIRE_JAX = 'KENFORMA_REQUIRE_JAX'
_HYPOT_8_3_MM = 0.008544003745317531  # hypot(8, 3) mm in metres


def _require_api():
    if not hasattr(Assembly, 'mate_path'):
        pytest.fail('Assembly.mate_path is missing on this tree')
    if not hasattr(MateType, 'PATH'):
        pytest.fail('MateType.PATH is missing on this tree')
    if not hasattr(kasm, 'VertexRef') or not hasattr(kasm, 'PathRef'):
        pytest.fail('VertexRef / PathRef are missing on this tree')


def _jax_or_skip():
    """``import jax``; skip without it, fail without it under _REQUIRE_JAX."""
    if os.environ.get(_REQUIRE_JAX) != '1':
        return pytest.importorskip('jax')
    try:
        import jax
    except ImportError as exc:
        pytest.fail(
            f'{_REQUIRE_JAX}=1 but jax does not import ({exc!r}); '
            'the JAX pins would skip and guard nothing')
    return jax



def _instance(name):
    return PartInstance(name=name, source_path=Path(f'{name}.kenforma'),
                        part=None, units=_UNITS)


def _world(inst, local):
    return (inst.transform @ np.append(np.asarray(local, float), 1.0))[:3]


def _rail_and_slider(name, *, start=_START, percent=None, distance=None,
                     length_m=_PATH_LEN_M, ground='rail',
                     rail_xyz=(0.0, 0.0, 0.0)):
    asm = Assembly(name, _UNITS, base_path=Path('/tmp'))
    rail = _instance('rail')
    slider = _instance('slider')
    asm._instances.extend((rail, slider))
    if ground == 'rail':
        asm.mate_fixed(rail, name='ground')
    elif ground == 'slider':
        asm.mate_fixed(slider, name='ground')
    if rail_xyz != (0.0, 0.0, 0.0):
        rail.translate(rail_xyz[0] * 1000.0 * mm,
                       rail_xyz[1] * 1000.0 * mm,
                       rail_xyz[2] * 1000.0 * mm)
    slider.translate(start[0] * 1000.0 * mm,
                     start[1] * 1000.0 * mm,
                     start[2] * 1000.0 * mm)
    point = slider.vertex('tip', point=np.zeros(3))
    path = rail.path('rail', points=np.array([
        [0.0, 0.0, 0.0],
        [length_m, 0.0, 0.0],
    ]))
    kw = {}
    if percent is not None:
        kw['percent'] = percent
    if distance is not None:
        kw['distance'] = distance
    mc = asm.mate_path(point, path, name='path', **kw)
    return asm, rail, slider, mc


def _point_on_slider(slider):
    return _world(slider, [0.0, 0.0, 0.0])


def _closed_segment_distance(p, p0, p1):
    """Euclidean distance from ``p`` to the closed segment ``[p0, p1]``."""
    p = np.asarray(p, dtype=float)
    p0 = np.asarray(p0, dtype=float)
    p1 = np.asarray(p1, dtype=float)
    d = p1 - p0
    t = float(np.dot(p - p0, d) / np.dot(d, d))
    t = min(max(t, 0.0), 1.0)
    return float(np.linalg.norm(p - (p0 + t * d)))


def _crossing_rails(name, *, start, lock_cross):
    """Grounded X rail [0, 20] mm plus a Y rail through x = 10 mm."""
    asm = Assembly(name, _UNITS, base_path=Path('/tmp'))
    rail, cross, slider = (
        _instance('rail'), _instance('cross'), _instance('slider'))
    asm._instances.extend((rail, cross, slider))
    asm.mate_fixed(rail, name='ground_rail')
    asm.mate_fixed(cross, name='ground_cross')
    slider.translate(start[0] * 1000.0 * mm,
                     start[1] * 1000.0 * mm,
                     start[2] * 1000.0 * mm)
    point = slider.vertex('tip', point=np.zeros(3))
    asm.mate_path(
        point,
        rail.path('x', points=np.array([
            [0.0, 0.0, 0.0], [_PATH_LEN_M, 0.0, 0.0],
        ])),
        name='path_x',
    )
    kw = {'percent': 0.5} if lock_cross else {}
    asm.mate_path(
        point,
        cross.path('y', points=np.array([
            [0.010, -0.005, 0.0], [0.010, 0.005, 0.0],
        ])),
        name='path_y',
        **kw,
    )
    return asm, slider


def test_mate_type_path_is_fourteen():
    _require_api()
    assert MateType.SYMMETRIC.value == 13
    assert MateType.PATH.name == 'PATH'
    assert MateType.PATH.value == 14


def test_mate_path_records_a_vertex_and_a_line():
    _require_api()
    asm, rail, slider, mc = _rail_and_slider('record')
    assert mc.kind == MateType.PATH
    assert isinstance(mc.entity_a, VertexRef)
    assert isinstance(mc.entity_b, PathRef)
    assert mc.entity_a.instance is slider
    assert mc.entity_b.instance is rail
    assert mc.path_percent is None and mc.path_distance_si is None
    # Start: point at (5, 8, 3) mm, path along X from 0 to 20 mm.
    # |r| = dist to the segment = hypot(8, 3) mm, not the m² cross.
    expected = math.hypot(_START[1], _START[2])
    assert mc.residual() == pytest.approx(expected, abs=1e-15)
    assert mc.residual() == pytest.approx(_HYPOT_8_3_MM, abs=1e-15)


@pytest.mark.parametrize('backend', ['dense', 'numpy', 'sparse'])
def test_free_path_moves_the_point_onto_the_line(backend):
    _require_api()
    asm, rail, slider, mc = _rail_and_slider(f'free_{backend}')
    R0 = slider.transform[:3, :3].copy()
    start = _point_on_slider(slider).copy()
    _GLOBAL_CACHE.clear(asm)
    result = solve_assembly(asm, backend=backend)
    assert result.converged, result.summary()
    assert result.n_constraints == 3
    p = _point_on_slider(slider)
    # Closed segment: y and z are 0; x stays on [p0, p1].
    assert abs(p[1]) <= _ON_PATH_TOL_M
    assert abs(p[2]) <= _ON_PATH_TOL_M
    assert -_ON_PATH_TOL_M <= p[0] <= _PATH_LEN_M + _ON_PATH_TOL_M
    # The slider actually moved off its start (it was 8 mm off the line).
    assert abs(p[1] - start[1]) > 1e-4
    np.testing.assert_allclose(slider.transform[:3, :3], R0, atol=_ROT_TOL)


@pytest.mark.parametrize('backend', ['dense', 'numpy', 'sparse'])
def test_locked_percent_pins_the_point_at_midpath(backend):
    _require_api()
    asm, rail, slider, mc = _rail_and_slider(
        f'pct_{backend}', percent=0.5)
    assert mc.path_percent == pytest.approx(0.5)
    start = _point_on_slider(slider).copy()
    _GLOBAL_CACHE.clear(asm)
    result = solve_assembly(asm, backend=backend)
    assert result.converged, result.summary()
    assert result.n_constraints == 3
    p = _point_on_slider(slider)
    np.testing.assert_allclose(p, [0.010, 0.0, 0.0], atol=_ON_PATH_TOL_M)
    assert abs(p[0] - start[0]) > 1e-4 or abs(p[1] - start[1]) > 1e-4


@pytest.mark.parametrize('backend', ['dense', 'numpy', 'sparse'])
def test_locked_distance_pins_the_point_five_mm_along(backend):
    _require_api()
    asm, rail, slider, mc = _rail_and_slider(
        f'dist_{backend}', distance=5.0 * mm)
    assert mc.path_distance_si == pytest.approx(0.005)
    _GLOBAL_CACHE.clear(asm)
    result = solve_assembly(asm, backend=backend)
    assert result.converged, result.summary()
    p = _point_on_slider(slider)
    np.testing.assert_allclose(p, [0.005, 0.0, 0.0], atol=_ON_PATH_TOL_M)


@pytest.mark.parametrize('backend', ['dense', 'numpy', 'sparse'])
def test_offset_point_plus_tilt_lands_on_the_path(backend):
    """KRB N1 for path: point_local offset and a 20° Rz so R @ p is nontrivial.

    The residual still has no rotation gradient (stop_gradient / J_R = 0,
    same as SYMMETRIC). Translation must still put the offset point on
    the locked mid-path, and the authored tilt must be held.
    """
    _require_api()
    offset = np.array([0.0, 0.002, 0.0])  # 2 mm in the part frame
    asm = Assembly(f'tilt_{backend}', _UNITS, base_path=Path('/tmp'))
    rail, slider = _instance('rail'), _instance('slider')
    asm._instances.extend((rail, slider))
    asm.mate_fixed(rail, name='ground')
    slider.rotate_z(20.0 * degree)
    slider.translate(_START[0] * 1000.0 * mm,
                     _START[1] * 1000.0 * mm,
                     _START[2] * 1000.0 * mm)
    point = slider.vertex('tip', point=offset)
    path = rail.path('rail', points=np.array([
        [0.0, 0.0, 0.0], [_PATH_LEN_M, 0.0, 0.0],
    ]))
    asm.mate_path(point, path, name='path', percent=0.5)
    R0 = slider.transform[:3, :3].copy()
    start = _world(slider, offset).copy()
    _GLOBAL_CACHE.clear(asm)
    result = solve_assembly(asm, backend=backend)
    assert result.converged, result.summary()
    assert result.n_constraints == 3
    p = _world(slider, offset)
    np.testing.assert_allclose(p, [0.010, 0.0, 0.0], atol=_ON_PATH_TOL_M)
    assert np.linalg.norm(p - start) > 1e-4
    np.testing.assert_allclose(slider.transform[:3, :3], R0, atol=_ROT_TOL)



def test_numpy_residual_matches_the_mate_residual():
    _require_api()
    asm, rail, slider, mc = _rail_and_slider('resid')
    free = [slider]
    x = np.concatenate([_pack_pose(i) for i in free])
    T = {i.name: i.transform for i in (rail, slider)}
    r = _compute_residuals(x, free, T, [mc])
    assert r.shape == (3,)
    assert float(np.linalg.norm(r)) == pytest.approx(mc.residual(), abs=1e-15)


def test_batched_pack_puts_path_in_its_own_bucket():
    _require_api()
    asm, rail, slider, mc = _rail_and_slider('pack')
    pack = pack_assembly(
        [slider], {rail.name: rail.transform}, list(asm.mates), pad=False)
    assert pack.n_residuals == 3
    assert int(pack.mates['path']['mask'].sum()) == 1


def test_path_is_a_sparse_auto_kind():
    _require_api()
    from kenforma.assembly.solver import _SPARSE_AUTO_KIND_NAMES
    assert 'PATH' in _SPARSE_AUTO_KIND_NAMES


def test_path_round_trips_through_the_mate_dump():
    _require_api()
    asm, rail, slider, mc = _rail_and_slider('dump', percent=0.25)
    rows = mates_to_dict(asm)
    rec = [r for r in rows if r['kind'] == 'PATH'][0]
    assert rec['entity_a']['kind'] == 'vertex'
    assert rec['entity_b']['kind'] == 'path'
    assert rec['entity_b']['points_local'] == [
        [0.0, 0.0, 0.0], [_PATH_LEN_M, 0.0, 0.0]]
    assert rec['percent'] == pytest.approx(0.25)
    assert 'distance_si' not in rec
    asm2 = Assembly('dump2', _UNITS, base_path=Path('/tmp'))
    r2, s2 = _instance('rail'), _instance('slider')
    r2.transform = rail.transform.copy()
    s2.transform = slider.transform.copy()
    asm2._instances.extend((r2, s2))
    _load_mates(asm2, rows)
    got = [m for m in asm2.mates if m.kind == MateType.PATH][0]
    assert isinstance(got.entity_a, VertexRef)
    assert isinstance(got.entity_b, PathRef)
    assert got.path_percent == pytest.approx(0.25)
    assert got.residual() == pytest.approx(mc.residual(), abs=1e-15)


def test_a_path_row_missing_its_path_is_refused_on_load():
    _require_api()
    from kenforma.assembly.subassembly import SubassemblyLoadError
    asm, rail, slider, mc = _rail_and_slider('dump_bad')
    rows = [r for r in mates_to_dict(asm) if r['kind'] == 'PATH']
    rows[0].pop('entity_b')
    asm2 = Assembly('dump_bad2', _UNITS, base_path=Path('/tmp'))
    asm2._instances.extend((_instance('rail'), _instance('slider')))
    with pytest.raises(SubassemblyLoadError, match='second part'):
        _load_mates(asm2, rows)


def test_other_mate_dumps_gain_no_path_keys():
    _require_api()
    asm = Assembly('plain', _UNITS, base_path=Path('/tmp'))
    a, b = _instance('a'), _instance('b')
    asm._instances.extend((a, b))
    asm.mate_midplane(a.face('+X'), b.face('+X'), name='mid')
    for rec in mates_to_dict(asm):
        assert rec.get('entity_a', {}).get('kind') != 'vertex'
        assert rec.get('entity_b', {}).get('kind') != 'path'
        assert 'percent' not in rec and 'distance_si' not in rec
        assert 'entity_plane' not in rec


def test_path_refuses_a_face_as_the_point():
    _require_api()
    asm, rail, slider, mc = _rail_and_slider('type')
    asm._mates.clear()
    path = rail.path('rail', points=np.array([[0.0, 0, 0], [_PATH_LEN_M, 0, 0]]))
    with pytest.raises(TypeError) as exc:
        asm.mate_path(slider.face('+X'), path)
    assert str(exc.value) == kasm.PATH_NEEDS_VERTEX_AND_PATH


def test_path_refuses_the_same_instance():
    _require_api()
    asm, rail, slider, mc = _rail_and_slider('same')
    asm._mates.clear()
    with pytest.raises(ValueError) as exc:
        asm.mate_path(
            rail.vertex('p', point=np.zeros(3)),
            rail.path('rail', points=np.array([[0.0, 0, 0], [_PATH_LEN_M, 0, 0]])),
        )
    assert str(exc.value) == kasm.PATH_DIFFERENT_INSTANCES


def test_path_refuses_a_single_point_polyline():
    _require_api()
    asm, rail, slider, mc = _rail_and_slider('n1')
    asm._mates.clear()
    with pytest.raises(ValueError) as exc:
        asm.mate_path(
            slider.vertex('tip', point=np.zeros(3)),
            rail.path('rail', points=np.array([[0.0, 0.0, 0.0]])),
        )
    assert str(exc.value) == kasm.PATH_LINE_SEGMENT_ONLY


def test_path_refuses_a_zero_length_segment():
    """KRB N4 for path: a degenerate segment is refused at authoring."""
    _require_api()
    asm, rail, slider, mc = _rail_and_slider('degen')
    asm._mates.clear()
    with pytest.raises(ValueError) as exc:
        asm.mate_path(
            slider.vertex('tip', point=np.zeros(3)),
            rail.path('rail', points=np.array([
                [0.0, 0.0, 0.0],
                [0.0, 0.0, 0.0],
            ])),
            name='degen',
        )
    assert str(exc.value) == kasm.PATH_DEGENERATE_SEGMENT
    assert [m for m in asm.mates if m.kind == MateType.PATH] == []


@pytest.mark.parametrize('backend', ['dense', 'numpy', 'sparse'])
def test_degenerate_path_does_not_emit_nan_residuals(backend):
    """A recorded zero-length PATH raises the same code; residuals are not NaN."""
    _require_api()
    asm = Assembly(f'degen_{backend}', _UNITS, base_path=Path('/tmp'))
    rail, slider = _instance('rail'), _instance('slider')
    asm._instances.extend((rail, slider))
    asm.mate_fixed(rail, name='ground')
    slider.translate(5.0 * mm, 8.0 * mm, 3.0 * mm)
    mc = MateConstraint(
        kind=MateType.PATH,
        entity_a=slider.vertex('tip', point=np.zeros(3)),
        entity_b=rail.path('rail', points=np.array([
            [0.0, 0.0, 0.0],
            [0.0, 0.0, 0.0],
        ])),
        name='degen',
    )
    asm._record_mate(mc)
    with pytest.raises(ValueError) as exc:
        residual = mc.residual()
        assert not np.isnan(residual)
        raise AssertionError('residual was %r, not refused' % residual)
    assert str(exc.value) == kasm.PATH_DEGENERATE_SEGMENT
    with pytest.raises(ValueError) as exc:
        result = solve_assembly(asm, backend=backend)
        r = np.asarray(getattr(result, 'residuals', None), dtype=float)
        assert not np.isnan(r).any()
        raise AssertionError('solve returned %s, not refused' % result.summary())
    assert str(exc.value) == kasm.PATH_DEGENERATE_SEGMENT


def test_path_refuses_percent_and_distance_together():
    _require_api()
    asm, rail, slider, mc = _rail_and_slider('both')
    asm._mates.clear()
    with pytest.raises(ValueError) as exc:
        asm.mate_path(
            slider.vertex('tip', point=np.zeros(3)),
            rail.path('rail', points=np.array([[0.0, 0, 0], [_PATH_LEN_M, 0, 0]])),
            percent=0.5, distance=5.0 * mm,
        )
    assert str(exc.value) == kasm.PATH_PERCENT_OR_DISTANCE


def test_path_refuses_a_percent_outside_zero_one():
    _require_api()
    asm, rail, slider, mc = _rail_and_slider('rng')
    asm._mates.clear()
    with pytest.raises(ValueError) as exc:
        asm.mate_path(
            slider.vertex('tip', point=np.zeros(3)),
            rail.path('rail', points=np.array([[0.0, 0, 0], [_PATH_LEN_M, 0, 0]])),
            percent=1.5,
        )
    assert str(exc.value) == kasm.PATH_PERCENT_RANGE


def test_save_reload_resolve_keeps_the_pose():
    _require_api()
    asm, rail, slider, mc = _rail_and_slider('pose_rt', percent=0.5)
    _GLOBAL_CACHE.clear(asm)
    result = solve_assembly(asm, backend='numpy')
    assert result.converged, result.summary()
    pose = slider.transform.copy()
    rows = mates_to_dict(asm)
    asm2 = Assembly('pose_rt2', _UNITS, base_path=Path('/tmp'))
    r2, s2 = _instance('rail'), _instance('slider')
    s2.translate(_START[0] * 1000.0 * mm,
                 _START[1] * 1000.0 * mm,
                 _START[2] * 1000.0 * mm)
    asm2._instances.extend((r2, s2))
    _load_mates(asm2, rows)
    _GLOBAL_CACHE.clear(asm2)
    result2 = solve_assembly(asm2, backend='numpy')
    assert result2.converged, result2.summary()
    np.testing.assert_allclose(s2.transform, pose, atol=1e-12)


def test_unknown_mate_kind_is_refused_without_min_reader_bump(monkeypatch):
    _require_api()
    from kenforma.assembly.external import (
        ASSEMBLY_READER_VERSION, dump_assembly_min_reader,
    )
    from kenforma.assembly.subassembly import SubassemblyLoadError
    asm, rail, slider, mc = _rail_and_slider('old_reader')
    assert ASSEMBLY_READER_VERSION == 1
    assert dump_assembly_min_reader(asm) is None
    rows = [dict(r) for r in mates_to_dict(asm) if r['kind'] == 'PATH']

    class _BaseMateType:
        def __getitem__(self, name):
            if name == 'PATH':
                raise KeyError(name)
            return MateType[name]

    monkeypatch.setattr(kasm, 'MateType', _BaseMateType())
    asm2 = Assembly('old_reader2', _UNITS, base_path=Path('/tmp'))
    asm2._instances.extend((_instance('rail'), _instance('slider')))
    with pytest.raises(
            SubassemblyLoadError, match="unknown mate kind 'PATH'"):
        _load_mates(asm2, rows)


def test_non_path_fingerprint_has_no_path_slots():
    _require_api()
    asm = Assembly('plain_fp', _UNITS, base_path=Path('/tmp'))
    a, b = _instance('a'), _instance('b')
    asm._instances.extend((a, b))
    asm.mate_midplane(a.face('+X'), b.face('+X'), name='mid')
    fp = _mate_fingerprint(asm)
    assert all(len(row) == 3 for row in fp)


def test_unrolled_jax_graph_has_a_path_row():
    _require_api()
    _jax_or_skip()
    asm, rail, slider, mc = _rail_and_slider('unrolled', percent=0.5)
    _GLOBAL_CACHE.clear(asm)
    result = solve_assembly(asm, backend='dense', graph='unrolled')
    assert result.converged, result.summary()
    np.testing.assert_allclose(
        _point_on_slider(slider), [0.010, 0.0, 0.0], atol=_ON_PATH_TOL_M)


def _rigid_insert(parent, leaf, name):
    child = Assembly(name, _UNITS, base_path=Path('/tmp'))
    child._instances.append(leaf)
    sub = SubassemblyInstance(
        name, Path(f'{name}.kenforma'), child, parent, flexible=False,
    )
    child._host_assembly = parent
    parent._subassemblies.append(sub)
    return sub


@pytest.mark.parametrize('backend', ['dense', 'numpy', 'sparse'])
def test_path_on_a_rigid_subassembly_moves_the_point_and_keeps_refs(backend):
    """Path inside a rigid rail insert is rewritten onto the body.

    The slider must actually land on the path, not merely CONVERGED.
    """
    _require_api()
    parent = Assembly(f'rigid_rail_{backend}', _UNITS, base_path=Path('/tmp'))
    rail = _instance('rail')
    slider = _instance('slider')
    parent._instances.append(slider)
    rail_sub = _rigid_insert(parent, rail, 'rail_asm')
    parent.mate_fixed(rail_sub, name='ground')
    slider.translate(_START[0] * 1000.0 * mm,
                     _START[1] * 1000.0 * mm,
                     _START[2] * 1000.0 * mm)
    point = slider.vertex('tip', point=np.zeros(3))
    path = rail.path('rail', points=np.array([
        [0.0, 0.0, 0.0], [_PATH_LEN_M, 0.0, 0.0],
    ]))
    parent.mate_path(point, path, name='path', percent=0.5)
    rewritten, conflicts = collect_solve_mates(parent)
    assert conflicts == []
    mc = [m for m in rewritten if m.kind == MateType.PATH][0]
    assert isinstance(mc.entity_a, VertexRef)
    assert isinstance(mc.entity_b, PathRef)
    assert mc.entity_a.instance is slider
    assert mc.entity_b.instance is rail_sub
    start = _point_on_slider(slider).copy()
    R0 = slider.transform[:3, :3].copy()
    _GLOBAL_CACHE.clear(parent)
    result = solve_assembly(parent, backend=backend)
    assert result.converged, result.summary()
    assert result.n_constraints == 3
    p = _point_on_slider(slider)
    np.testing.assert_allclose(p, [0.010, 0.0, 0.0], atol=_ON_PATH_TOL_M)
    assert np.linalg.norm(p - start) > 1e-4
    np.testing.assert_allclose(slider.transform[:3, :3], R0, atol=_ROT_TOL)


@pytest.mark.parametrize('backend', ['dense', 'numpy', 'sparse'])
def test_path_with_slider_inside_a_rigid_insert_moves_the_body(backend):
    """Slider inside a rigid insert: the sub's pose must carry the point."""
    _require_api()
    parent = Assembly(f'rigid_slider_{backend}', _UNITS, base_path=Path('/tmp'))
    rail = _instance('rail')
    slider = _instance('slider')
    parent._instances.append(rail)
    slider_sub = _rigid_insert(parent, slider, 'slider_asm')
    parent.mate_fixed(rail, name='ground')
    slider_sub.translate(_START[0] * 1000.0 * mm,
                         _START[1] * 1000.0 * mm,
                         _START[2] * 1000.0 * mm)
    parent.mate_path(
        slider.vertex('tip', point=np.zeros(3)),
        rail.path('rail', points=np.array([
            [0.0, 0.0, 0.0], [_PATH_LEN_M, 0.0, 0.0],
        ])),
        name='path', percent=0.5,
    )
    rewritten, conflicts = collect_solve_mates(parent)
    assert conflicts == []
    mc = [m for m in rewritten if m.kind == MateType.PATH][0]
    assert mc.entity_a.instance is slider_sub
    assert mc.entity_b.instance is rail
    start = _point_on_slider(slider).copy()
    _GLOBAL_CACHE.clear(parent)
    result = solve_assembly(parent, backend=backend)
    assert result.converged, result.summary()
    assert result.n_constraints == 3
    p = _point_on_slider(slider)
    np.testing.assert_allclose(p, [0.010, 0.0, 0.0], atol=_ON_PATH_TOL_M)
    assert np.linalg.norm(p - start) > 1e-4


def _rigid_insert_leaves(parent, leaves, name):
    child = Assembly(name, _UNITS, base_path=Path('/tmp'))
    child._instances.extend(leaves)
    sub = SubassemblyInstance(
        name, Path(f'{name}.kenforma'), child, parent, flexible=False,
    )
    child._host_assembly = parent
    parent._subassemblies.append(sub)
    return sub


@pytest.mark.parametrize('backend', ['dense', 'numpy', 'sparse'])
def test_path_both_in_one_rigid_sub_is_not_silently_converged(backend):
    """K1 for path: vertex and path inside one rigid insert stay a row.

    Dropping the two-entity ``sa is sb`` row would report CONVERGED
    with n_constraints 0 while the point stayed 8 mm off the line.
    Keep the residual; the rigid pose cannot satisfy it.
    """
    _require_api()
    parent = Assembly(f'all_rigid_{backend}', _UNITS, base_path=Path('/tmp'))
    rail = _instance('rail')
    slider = _instance('slider')
    slider.translate(_START[0] * 1000.0 * mm,
                     _START[1] * 1000.0 * mm,
                     _START[2] * 1000.0 * mm)
    sub = _rigid_insert_leaves(parent, [rail, slider], 'pair_asm')
    parent.mate_path(
        slider.vertex('tip', point=np.zeros(3)),
        rail.path('rail', points=np.array([
            [0.0, 0.0, 0.0], [_PATH_LEN_M, 0.0, 0.0],
        ])),
        name='path', percent=0.5,
    )
    rewritten, conflicts = collect_solve_mates(parent)
    assert SUBASSEMBLY_RIGID not in conflicts
    mc = [m for m in rewritten if m.kind == MateType.PATH][0]
    assert isinstance(mc.entity_a, VertexRef)
    assert isinstance(mc.entity_b, PathRef)
    assert mc.entity_a.instance is mc.entity_b.instance
    start_err = np.linalg.norm(np.array(_START) - np.array([0.010, 0.0, 0.0]))
    T0 = sub.transform.copy()
    _GLOBAL_CACHE.clear(parent)
    result = solve_assembly(parent, backend=backend)
    p = _point_on_slider(slider)
    q = _world(rail, [0.010, 0.0, 0.0])
    assert np.linalg.norm(p - q) == pytest.approx(start_err, abs=1e-9)
    np.testing.assert_allclose(sub.transform, T0, atol=1e-15)
    assert _GLOBAL_CACHE.get(parent) is None
    assert not result.converged, result.summary()
    assert result.n_constraints >= 3, result.summary()


@pytest.mark.parametrize('backend', ['dense', 'numpy', 'sparse'])
def test_path_missing_entities_is_not_silently_skipped(backend):
    """A PATH row without its path must refuse, not CONVERGED with 0 rows."""
    _require_api()
    asm = Assembly(f'incomplete_{backend}', _UNITS, base_path=Path('/tmp'))
    rail, slider = _instance('rail'), _instance('slider')
    asm._instances.extend((rail, slider))
    asm.mate_fixed(rail, name='ground')
    slider.translate(5.0 * mm, 8.0 * mm, 3.0 * mm)
    asm._record_mate(MateConstraint(
        kind=MateType.PATH,
        entity_a=slider.vertex('tip', point=np.zeros(3)),
        name='path',
    ))
    with pytest.raises(ValueError) as exc:
        solve_assembly(asm, backend=backend)
    assert str(exc.value) == kasm.PATH_MISSING_ENTITIES.format(name='path')


# ── Fix-round 1 pins (fail on 065093ff by assertion) ─────────────────────────


@pytest.mark.parametrize('backend', ['dense', 'numpy', 'sparse'])
def test_one_mm_rail_with_a_millimetre_offset_solves_onto_the_segment(backend):
    """Pin 2 / S1: a 1 mm rail, start (0.4, 1, 0) mm, free, must move."""
    _require_api()
    asm, rail, slider, mc = _rail_and_slider(
        f's1_1mm_{backend}',
        start=(0.0004, 0.001, 0.0),
        length_m=0.001,
    )
    _GLOBAL_CACHE.clear(asm)
    result = solve_assembly(asm, backend=backend)
    assert result.converged, result.summary()
    p = _point_on_slider(slider)
    np.testing.assert_allclose(p, [0.0004, 0.0, 0.0], atol=_ON_PATH_TOL_M)


@pytest.mark.parametrize('backend', ['dense', 'numpy', 'sparse'])
def test_one_um_rail_with_a_millimetre_offset_solves_onto_the_segment(backend):
    """Pin 3 / S1: a 1 µm rail, start (0, 1, 0) mm, free, segment dist < 1e-8."""
    _require_api()
    asm, rail, slider, mc = _rail_and_slider(
        f's1_1um_{backend}',
        start=(0.0, 0.001, 0.0),
        length_m=1e-6,
    )
    _GLOBAL_CACHE.clear(asm)
    result = solve_assembly(asm, backend=backend)
    assert result.converged, result.summary()
    p = _point_on_slider(slider)
    d = p - np.array([0.0, 0.0, 0.0])
    # Closed segment [0, 1e-6] on +X; nearest point is the origin.
    assert float(np.linalg.norm(d)) < _ON_PATH_TOL_M


@pytest.mark.parametrize('backend', ['dense', 'numpy', 'sparse'])
def test_free_rigid_sub_one_mm_rail_one_mm_off_is_not_converged(backend):
    """Pin 4 / K1+S1: both in one free rigid sub, 1 mm rail, 1 mm off."""
    _require_api()
    parent = Assembly(f'k1_1mm_{backend}', _UNITS, base_path=Path('/tmp'))
    rail, slider = _instance('rail'), _instance('slider')
    slider.translate(0.0 * mm, 1.0 * mm, 0.0 * mm)
    sub = _rigid_insert_leaves(parent, [rail, slider], 'pair_asm')
    parent.mate_path(
        slider.vertex('tip', point=np.zeros(3)),
        rail.path('rail', points=np.array([
            [0.0, 0.0, 0.0], [0.001, 0.0, 0.0],
        ])),
        name='path',
    )
    T0 = sub.transform.copy()
    _GLOBAL_CACHE.clear(parent)
    result = solve_assembly(parent, backend=backend)
    assert not result.converged, result.summary()
    assert result.residual == pytest.approx(1e-3 / math.sqrt(3.0), rel=1e-6)
    np.testing.assert_allclose(sub.transform, T0, atol=1e-15)
    assert _GLOBAL_CACHE.get(parent) is None


@pytest.mark.parametrize('backend', ['dense', 'numpy', 'sparse'])
def test_grounded_rigid_sub_one_um_rail_one_mm_off_is_not_converged(backend):
    """Pin 5 / K1+S1: no-free-instances branch, 1 µm rail, 1 mm off."""
    _require_api()
    parent = Assembly(f'k1_gnd_{backend}', _UNITS, base_path=Path('/tmp'))
    rail, slider = _instance('rail'), _instance('slider')
    slider.translate(0.0 * mm, 1.0 * mm, 0.0 * mm)
    sub = _rigid_insert_leaves(parent, [rail, slider], 'pair_asm')
    parent.mate_fixed(sub, name='ground')
    parent.mate_path(
        slider.vertex('tip', point=np.zeros(3)),
        rail.path('rail', points=np.array([
            [0.0, 0.0, 0.0], [1e-6, 0.0, 0.0],
        ])),
        name='path',
    )
    _GLOBAL_CACHE.clear(parent)
    result = solve_assembly(parent, backend=backend)
    assert result.n_free_instances == 0
    assert not result.converged, result.summary()
    assert result.residual > 1e-4, result.summary()


@pytest.mark.parametrize('backend', ['dense', 'numpy', 'sparse'])
@pytest.mark.parametrize('start', [
    (0.030, 0.008, 0.003),
    (-0.005, 0.008, 0.003),
])
def test_free_start_past_an_end_clamps_to_the_closed_segment(backend, start):
    """Pin 6 / N1: a free start past either end lands on the closed segment.

    Any point of the segment is a valid free solution. The pin is on
    the segment (distance < 1e-8 m), not on a particular end.
    """
    _require_api()
    asm, rail, slider, mc = _rail_and_slider(
        f'n1_end_{backend}_{start[0]}', start=start)
    _GLOBAL_CACHE.clear(asm)
    result = solve_assembly(asm, backend=backend)
    assert result.converged, result.summary()
    p = _point_on_slider(slider)
    assert _closed_segment_distance(
        p, [0.0, 0.0, 0.0], [_PATH_LEN_M, 0.0, 0.0]) < _ON_PATH_TOL_M
    start_p = np.asarray(start, dtype=float)
    assert _closed_segment_distance(
        start_p, [0.0, 0.0, 0.0], [_PATH_LEN_M, 0.0, 0.0]) > 1e-4


@pytest.mark.parametrize('backend', ['dense', 'numpy', 'sparse'])
@pytest.mark.parametrize('grounded', [False, True])
def test_rigid_sub_point_past_p1_is_not_converged(backend, grounded):
    """Pin 7 / N1+K1: on the line past p1, residual 10 mm, not CONVERGED."""
    _require_api()
    tag = 'gnd' if grounded else 'free'
    parent = Assembly(f'n1_past_{tag}_{backend}', _UNITS, base_path=Path('/tmp'))
    rail, slider = _instance('rail'), _instance('slider')
    slider.translate(30.0 * mm, 0.0 * mm, 0.0 * mm)
    sub = _rigid_insert_leaves(parent, [rail, slider], 'pair_asm')
    if grounded:
        parent.mate_fixed(sub, name='ground')
    parent.mate_path(
        slider.vertex('tip', point=np.zeros(3)),
        rail.path('rail', points=np.array([
            [0.0, 0.0, 0.0], [_PATH_LEN_M, 0.0, 0.0],
        ])),
        name='path',
    )
    rewritten, _conflicts = collect_solve_mates(parent)
    mc = [m for m in rewritten if m.kind == MateType.PATH][0]
    assert mc.residual() == pytest.approx(0.010, abs=1e-15)
    T0 = sub.transform.copy()
    _GLOBAL_CACHE.clear(parent)
    result = solve_assembly(parent, backend=backend)
    assert not result.converged, result.summary()
    assert mc.residual() == pytest.approx(0.010, abs=1e-12)
    np.testing.assert_allclose(sub.transform, T0, atol=1e-15)


def test_distance_outside_the_segment_is_refused():
    """Pin 8 / N1: distance 25 mm, −5 mm, nan raise; 0 and 20 mm are ends."""
    _require_api()
    asm, rail, slider, mc = _rail_and_slider('dist_rng')
    asm._mates.clear()
    point = slider.vertex('tip', point=np.zeros(3))
    path = rail.path('rail', points=np.array([
        [0.0, 0.0, 0.0], [_PATH_LEN_M, 0.0, 0.0],
    ]))
    for bad in (25.0 * mm, -5.0 * mm, float('nan') * mm):
        with pytest.raises(ValueError) as exc:
            asm.mate_path(point, path, distance=bad)
        assert str(exc.value) == kasm.PATH_DISTANCE_RANGE
    for good, expected in ((0.0 * mm, 0.0), (20.0 * mm, _PATH_LEN_M)):
        asm._mates.clear()
        asm.mate_path(point, path, name='path', distance=good)
        _GLOBAL_CACHE.clear(asm)
        result = solve_assembly(asm, backend='numpy')
        assert result.converged, result.summary()
        np.testing.assert_allclose(
            _point_on_slider(slider), [expected, 0.0, 0.0],
            atol=_ON_PATH_TOL_M)


def test_percent_nan_is_refused():
    """Pin 9 / L1: percent=nan raises PATH_PERCENT_RANGE."""
    _require_api()
    asm, rail, slider, mc = _rail_and_slider('pct_nan')
    asm._mates.clear()
    with pytest.raises(ValueError) as exc:
        asm.mate_path(
            slider.vertex('tip', point=np.zeros(3)),
            rail.path('rail', points=np.array([
                [0.0, 0.0, 0.0], [_PATH_LEN_M, 0.0, 0.0],
            ])),
            percent=float('nan'),
        )
    assert str(exc.value) == kasm.PATH_PERCENT_RANGE


def test_percent_true_and_string_are_refused():
    """L1: percent=True and percent='0.5' are not numeric unit-interval values."""
    _require_api()
    asm, rail, slider, mc = _rail_and_slider('pct_type')
    asm._mates.clear()
    point = slider.vertex('tip', point=np.zeros(3))
    path = rail.path('rail', points=np.array([
        [0.0, 0.0, 0.0], [_PATH_LEN_M, 0.0, 0.0],
    ]))
    for bad in (True, '0.5'):
        with pytest.raises(ValueError) as exc:
            asm.mate_path(point, path, percent=bad)
        assert str(exc.value) == kasm.PATH_PERCENT_RANGE


def test_nan_path_points_are_refused():
    """L1: a NaN vertex or path coordinate is refused at authoring."""
    _require_api()
    asm, rail, slider, mc = _rail_and_slider('nan_pts')
    asm._mates.clear()
    path = rail.path('rail', points=np.array([
        [0.0, 0.0, 0.0], [_PATH_LEN_M, 0.0, 0.0],
    ]))
    with pytest.raises(ValueError) as exc:
        asm.mate_path(
            slider.vertex('tip', point=np.array([float('nan'), 0.0, 0.0])),
            path,
        )
    assert str(exc.value) == kasm.PATH_FINITE_GEOMETRY
    with pytest.raises(ValueError) as exc:
        asm.mate_path(
            slider.vertex('tip', point=np.zeros(3)),
            rail.path('rail', points=np.array([
                [float('nan'), 0.0, 0.0], [_PATH_LEN_M, 0.0, 0.0],
            ])),
        )
    assert str(exc.value) == kasm.PATH_FINITE_GEOMETRY


def _load_path_row():
    asm, rail, slider, mc = _rail_and_slider('load_src', percent=0.25)
    rows = [dict(r) for r in mates_to_dict(asm) if r['kind'] == 'PATH']
    return rows[0], slider.transform.copy()


def _load_into_fresh(rec, pose):
    from kenforma.assembly.subassembly import SubassemblyLoadError
    asm2 = Assembly('load_dst', _UNITS, base_path=Path('/tmp'))
    r2, s2 = _instance('rail'), _instance('slider')
    s2.transform = pose.copy()
    asm2._instances.extend((r2, s2))
    _GLOBAL_CACHE.clear(asm2)
    with pytest.raises(SubassemblyLoadError):
        _load_mates(asm2, [rec])
    np.testing.assert_allclose(s2.transform, pose)
    assert _GLOBAL_CACHE.get(asm2) is None
    assert [m for m in asm2.mates if m.kind == MateType.PATH] == []


@pytest.mark.parametrize('mutate', [
    'percent_1_5',
    'distance_si_025',
    'both_keys',
    'three_points',
    'one_point',
])
def test_load_refuses_path_rows_mate_path_would_refuse(mutate):
    """Pin 10 / M2: loader runs mate_path checks before pose or cache write."""
    _require_api()
    rec, pose = _load_path_row()
    if mutate == 'percent_1_5':
        rec['percent'] = 1.5
    elif mutate == 'distance_si_025':
        rec.pop('percent', None)
        rec['distance_si'] = 0.025
    elif mutate == 'both_keys':
        rec['distance_si'] = 0.005
    elif mutate == 'three_points':
        rec['entity_b']['points_local'] = [
            [0.0, 0.0, 0.0], [0.010, 0.0, 0.0], [_PATH_LEN_M, 0.0, 0.0],
        ]
    elif mutate == 'one_point':
        rec['entity_b']['points_local'] = [[0.0, 0.0, 0.0]]
    _load_into_fresh(rec, pose)


@pytest.mark.parametrize('backend', ['dense', 'numpy'])
def test_rail_not_at_the_world_origin_uses_segment_direction(backend):
    """Pin 11 / R1: rail at (0, 10, 0) mm; residual is metres, solve follows d."""
    _require_api()
    rail_xyz = (0.0, 0.010, 0.0)
    start = (0.005, 0.018, 0.003)
    asm, rail, slider, mc = _rail_and_slider(
        f'r1_{backend}', start=start, rail_xyz=rail_xyz)
    assert mc.residual() == pytest.approx(_HYPOT_8_3_MM, abs=1e-15)
    _GLOBAL_CACHE.clear(asm)
    result = solve_assembly(asm, backend=backend)
    assert result.converged, result.summary()
    p = _point_on_slider(slider)
    assert abs(p[1] - 0.010) <= _ON_PATH_TOL_M
    assert abs(p[2]) <= _ON_PATH_TOL_M
    assert -_ON_PATH_TOL_M <= p[0] <= _PATH_LEN_M + _ON_PATH_TOL_M


@pytest.mark.parametrize('backend', ['dense', 'numpy', 'sparse'])
def test_free_rail_moves_to_a_grounded_slider(backend):
    """Pin 11 / N2+Z3: path-side gradient; rail translates, slider stays."""
    _require_api()
    start = (0.005, 0.008, 0.003)
    asm, rail, slider, mc = _rail_and_slider(
        f'n2_{backend}', start=start, ground='slider')
    T_slider = slider.transform.copy()
    _GLOBAL_CACHE.clear(asm)
    result = solve_assembly(asm, backend=backend)
    assert result.converged, result.summary()
    np.testing.assert_allclose(slider.transform, T_slider, atol=1e-12)
    p = _point_on_slider(slider)
    p0 = _world(rail, [0.0, 0.0, 0.0])
    p1 = _world(rail, [_PATH_LEN_M, 0.0, 0.0])
    d = p1 - p0
    t = float(np.dot(p - p0, d) / np.dot(d, d))
    t = min(max(t, 0.0), 1.0)
    np.testing.assert_allclose(p, p0 + t * d, atol=_ON_PATH_TOL_M)


@pytest.mark.parametrize('backend', ['dense', 'numpy', 'sparse'])
def test_rail_leaf_pose_is_rewritten_onto_the_rigid_sub(backend):
    """Pin 11 / K1c: non-identity leaf; percent 0.5 lands at rewritten mid."""
    _require_api()
    parent = Assembly(f'k1c_{backend}', _UNITS, base_path=Path('/tmp'))
    rail, slider = _instance('rail'), _instance('slider')
    rail.translate(5.0 * mm, 0.0 * mm, 0.0 * mm)
    parent._instances.append(slider)
    rail_sub = _rigid_insert(parent, rail, 'rail_asm')
    parent.mate_fixed(rail_sub, name='ground')
    slider.translate(_START[0] * 1000.0 * mm,
                     _START[1] * 1000.0 * mm,
                     _START[2] * 1000.0 * mm)
    parent.mate_path(
        slider.vertex('tip', point=np.zeros(3)),
        rail.path('rail', points=np.array([
            [0.0, 0.0, 0.0], [_PATH_LEN_M, 0.0, 0.0],
        ])),
        name='path', percent=0.5,
    )
    rewritten, conflicts = collect_solve_mates(parent)
    assert conflicts == []
    mc = [m for m in rewritten if m.kind == MateType.PATH][0]
    np.testing.assert_allclose(
        mc.entity_b.points_local,
        np.array([[0.005, 0.0, 0.0], [0.025, 0.0, 0.0]]),
        atol=1e-15,
    )
    _GLOBAL_CACHE.clear(parent)
    result = solve_assembly(parent, backend=backend)
    assert result.converged, result.summary()
    np.testing.assert_allclose(
        _point_on_slider(slider), [0.015, 0.0, 0.0], atol=_ON_PATH_TOL_M)


def test_unrolled_jax_distance_lock_is_not_read_as_percent():
    """Pin 11 / J1: unrolled graph, distance=5 mm lands at 5 mm, not 0.1 mm."""
    _require_api()
    _jax_or_skip()
    asm, rail, slider, mc = _rail_and_slider(
        'j1_unrolled', distance=5.0 * mm)
    assert mc.path_distance_si == pytest.approx(0.005)
    _GLOBAL_CACHE.clear(asm)
    result = solve_assembly(asm, backend='dense', graph='unrolled')
    assert result.converged, result.summary()
    np.testing.assert_allclose(
        _point_on_slider(slider), [0.005, 0.0, 0.0], atol=_ON_PATH_TOL_M)


@pytest.mark.parametrize('backend', ['dense', 'numpy', 'sparse'])
def test_best_attempt_keeps_the_start_on_a_noise_win(backend):
    """Pin 11 / K3: ~1e-18 'win' on an invariant residual does not apply."""
    _require_api()
    parent = Assembly(f'k3_noise_{backend}', _UNITS, base_path=Path('/tmp'))
    rail, slider = _instance('rail'), _instance('slider')
    slider.translate(0.0 * mm, 1.0 * mm, 0.0 * mm)
    sub = _rigid_insert_leaves(parent, [rail, slider], 'pair_asm')
    parent.mate_path(
        slider.vertex('tip', point=np.zeros(3)),
        rail.path('rail', points=np.array([
            [0.0, 0.0, 0.0], [0.001, 0.0, 0.0],
        ])),
        name='path',
    )
    T0 = sub.transform.copy()
    _GLOBAL_CACHE.clear(parent)
    result = solve_assembly(parent, backend=backend)
    assert not result.converged, result.summary()
    np.testing.assert_allclose(sub.transform, T0, atol=1e-15)
    assert _GLOBAL_CACHE.get(parent) is None


@pytest.mark.parametrize('backend', ['dense', 'numpy', 'sparse'])
def test_best_attempt_applies_when_clearly_better(backend):
    """Pin 11 / K3: conflicting locks apply a real improvement, not CONVERGED."""
    _require_api()
    asm, rail, slider, mc = _rail_and_slider(f'k3_win_{backend}', percent=0.0)
    point = slider.vertex('tip', point=np.zeros(3))
    path = rail.path('rail', points=np.array([
        [0.0, 0.0, 0.0], [_PATH_LEN_M, 0.0, 0.0],
    ]))
    asm.mate_path(point, path, name='path_end', percent=1.0)
    start = _point_on_slider(slider).copy()
    _GLOBAL_CACHE.clear(asm)
    result = solve_assembly(asm, backend=backend)
    assert not result.converged, result.summary()
    p = _point_on_slider(slider)
    mid = np.array([0.010, 0.0, 0.0])
    assert float(np.linalg.norm(p - mid)) < float(np.linalg.norm(start - mid))
    assert float(np.linalg.norm(p - start)) > 1e-4
    assert _GLOBAL_CACHE.get(asm) is not None


def test_jax_padded_path_energy_has_a_finite_metre_gradient():
    """B1: pad rows must not NaN the JAX grad; after S1 it is 2·r in metres."""
    _require_api()
    jax = _jax_or_skip()
    jax.config.update('jax_enable_x64', True)
    from kenforma.assembly.batched_mates import (
        make_batched_objective, numpy_value_and_grad,
    )
    asm, rail, slider, mc = _rail_and_slider('g')
    free = [slider]
    x = np.concatenate([_pack_pose(i) for i in free])
    fixed = {rail.name: rail.transform}
    mates = list(asm.mates)
    _e_np, g_np = numpy_value_and_grad(
        x, pack_assembly(free, fixed, mates, pad=False))
    _e_j, g_j = make_batched_objective(
        pack_assembly(free, fixed, mates, pad=True))(x)
    assert np.isfinite(g_j).all(), g_j
    np.testing.assert_allclose(np.asarray(g_j), g_np, atol=1e-9)
    expected = np.array([0.0, 0.016, 0.006, 0.0, 0.0, 0.0])
    np.testing.assert_allclose(np.asarray(g_j), expected, atol=1e-9)
    np.testing.assert_allclose(g_np, expected, atol=1e-9)


@pytest.mark.parametrize('backend', ['dense', 'numpy', 'sparse'])
@pytest.mark.parametrize('start', [
    (0.030, 0.008, 0.003),
    (-0.005, 0.008, 0.003),
])
@pytest.mark.parametrize('lock_cross', [True, False])
def test_path_pull_back_does_not_unsatisfy_a_second_path(
        backend, start, lock_cross):
    """P1: a second PATH at x = 10 mm must stay satisfied after a past-end start.

    On dd84b2d7 the free-path pull-back snapped to an end, reported
    CONVERGED, and left the crossing lock 10 mm off (or the other free
    PATH 5 mm off). Never CONVERGED while a mate is unsatisfied.
    """
    _require_api()
    tag = 'lock' if lock_cross else 'free'
    asm, slider = _crossing_rails(
        f'p1_{tag}_{backend}_{start[0]}', start=start, lock_cross=lock_cross)
    _GLOBAL_CACHE.clear(asm)
    result = solve_assembly(asm, backend=backend)
    assert result.converged, result.summary()
    np.testing.assert_allclose(
        _point_on_slider(slider), [0.010, 0.0, 0.0], atol=_ON_PATH_TOL_M)
    for name, value in result.residuals.items():
        assert abs(float(value)) < _ON_PATH_TOL_M, (name, result.summary())


def test_numpy_free_path_does_not_lock_to_p0():
    """L3 N4: numpy free residual is not the lock-to-p0 residual.

    Start is 5 mm along a 20 mm rail; the nearest point is (5, 0, 0) mm,
    not the first endpoint.
    """
    _require_api()
    asm, rail, slider, mc = _rail_and_slider('n4_numpy')
    _GLOBAL_CACHE.clear(asm)
    result = solve_assembly(asm, backend='numpy')
    assert result.converged, result.summary()
    np.testing.assert_allclose(
        _point_on_slider(slider), [0.005, 0.0, 0.0], atol=_ON_PATH_TOL_M)


def test_unrolled_jax_free_start_past_an_end_clamps():
    """L3 J2: unrolled JAX free residual clips t, so a past-end start
    lands on the closed segment, not on the infinite line.
    """
    _require_api()
    _jax_or_skip()
    asm, rail, slider, mc = _rail_and_slider(
        'j2_unrolled', start=(0.030, 0.008, 0.003))
    _GLOBAL_CACHE.clear(asm)
    result = solve_assembly(asm, backend='dense', graph='unrolled')
    assert result.converged, result.summary()
    p = _point_on_slider(slider)
    assert _closed_segment_distance(
        p, [0.0, 0.0, 0.0], [_PATH_LEN_M, 0.0, 0.0]) < _ON_PATH_TOL_M
