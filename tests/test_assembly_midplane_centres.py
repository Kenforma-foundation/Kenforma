"""MIDPLANE residual measures AABB centres, not origin projections.

K-1 from #3948: with both parts rotated and nothing grounded a 1-scalar
current-R residual *with a rotation gradient* can tilt a free instance.
Origin projections onto the ± faces then leave the true centres
0.04–0.13 mm apart along the mated world axis. ``_midplane_faces``
returns AABB-centre FaceRefs; the solver residual uses the current
rotation with no rotation gradient (``stop_gradient`` / zero J_R) so
the pair cannot tilt, while another mate may still rotate the part.
``PartInstance.face`` / ``_bounding_face_point`` stay origin-projection
so COINCIDENT / HINGE / DISTANCE do not change.

World-axis gap = |ca[axis] − cb[axis]| with axis = argmax(|n_start|).
Relative tilt = arccos(|na · nb|). Pins: gap <= 1e-8 m, tilt <= 1e-6 rad.

Measured on the (15, 0, 80) mm start (dense / numpy agree to ~1e-10 m):

* aRz90 / bRz−90 +Y/+Y (and the same −Y/−Y):
  main @ 87bb987ad  gap 1.314837e-4 m (0.1315 mm), tilt 2.193e-3 rad
  head @ 9a16643b   gap 2.40535e-4 m (0.2405 mm), tilt 3.459e-3 rad
* bothRz90 −Y/+Y:
  main @ 87bb987ad  gap 3.587807e-5 m (0.0359 mm), tilt 5.981e-4 rad
  head @ 9a16643b   gap 5.96518e-5 m (0.0597 mm), tilt 9.434e-4 rad

S1 (frozen start-R, e31962c0): a grounded, b at Rz40 + (15, 7, 80) mm,
PARALLEL or ANGLE(0) + MIDPLANE on +X: world-axis gap 17.53 mm,
``converged=True``, ``residual['mid']=1.75e-2``. Before #3963
(main @ 87bb987ad) PARALLEL already met the 1e-8 m gap pin, but
ANGLE(0) left a gap of 2.753e-5 m with tilt 1.377e-3 rad (#3963
KR-B r2 N3). These pins fail on e31962c0. No SHA digest pins.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

from kenforma.assembly import (
    Assembly, MateConstraint, MateType, PartInstance, _midplane_faces,
)
from kenforma.assembly.batched_mates import pack_assembly
from kenforma.assembly.solver import (
    _GLOBAL_CACHE, _compute_residuals, _mate_value_fingerprint,
    _pack_pose, solve_assembly,
)
from kenforma.gpu.sparse_mate_solver import SparseMateProblem
from kenforma.solver import assembly_from_aidl, emit_aidl
from kenforma.units import UnitSystem, degree, inch, mm

from .aidl_solve_fixtures import _centered_from_mates as _fixture_centered
from .test_aidl_emit import _centered_from_mates as _emit_centered


_UNITS = UnitSystem('mm', 'degree')
_INCH = UnitSystem('inch', 'degree')
_IDENTITY = np.eye(4)
_SIDE_M = 0.040
_CENTRE_TOL_M = 1e-8
_TILT_TOL_RAD = 1e-6

_EXAMPLES = Path(__file__).resolve().parents[1] / 'examples'


class _Box:
    """Duck-typed part: canonical faces read ``bbox_si`` only."""

    def __init__(self, lo, hi, name='box'):
        self.name = name
        self._bbox = (np.asarray(lo, dtype=float), np.asarray(hi, dtype=float))

    def bbox_si(self):
        return self._bbox


def _octant_box(name='box'):
    return _Box([0.0, 0.0, 0.0], [_SIDE_M, _SIDE_M, _SIDE_M], name=name)


def _instance(name, part=None, units=_UNITS):
    return PartInstance(
        name=name, source_path=Path(f'{name}.kenforma'),
        part=part, units=units,
    )


def _aabb_centre_world(inst):
    lo, hi = inst.part.bbox_si()
    local = 0.5 * (np.asarray(lo, dtype=float) + np.asarray(hi, dtype=float))
    return (inst.transform @ np.append(local, 1.0))[:3]


def _world_axis_gap(a, b, axis_idx):
    ca, cb = _aabb_centre_world(a), _aabb_centre_world(b)
    return abs(float(ca[axis_idx] - cb[axis_idx]))


def _relative_tilt(na, nb):
    c = abs(float(np.clip(np.dot(na, nb), -1.0, 1.0)))
    return float(np.arccos(c))


def _k1_pair(rz_a, rz_b, face_a, face_b, name='k1_midplane'):
    """First-octant boxes, UI two-box translation, nothing grounded."""
    asm = Assembly(name, _UNITS, base_path=Path('/tmp'))
    a = _instance('box_a', _octant_box('a'))
    b = _instance('box_b', _octant_box('b'))
    asm._instances.extend((a, b))
    a.rotate_z(rz_a * degree)
    b.rotate_z(rz_b * degree)
    b.translate(15.0 * mm, 0.0 * mm, 80.0 * mm)
    asm.mate_midplane(a.face(face_a), b.face(face_b), name='center')
    return asm, a, b


def _sparse_problem(asm):
    fixed = {
        m.entity_a.instance.name for m in asm.mates
        if m.kind == MateType.FIXED and m.entity_a is not None
    }
    free = [i for i in asm.instances if i.name not in fixed]
    all_T = {i.name: i.transform.copy() for i in asm.instances}
    x0 = np.concatenate([_pack_pose(i) for i in free])
    return SparseMateProblem(free, all_T, asm.mates), free, all_T, x0


# ── Face point contract ───────────────────────────────────────────────────────


def test_midplane_faces_use_aabb_centre_not_origin_projection():
    inst = _instance('box', _octant_box())
    plus, minus = _midplane_faces(inst, 'Y')
    np.testing.assert_allclose(plus.point_local, [_SIDE_M / 2, _SIDE_M, _SIDE_M / 2])
    np.testing.assert_allclose(minus.point_local, [_SIDE_M / 2, 0.0, _SIDE_M / 2])
    # face() itself stays the origin projection — other mates read this.
    np.testing.assert_array_equal(inst.face('+Y').point_local, [0.0, _SIDE_M, 0.0])
    np.testing.assert_array_equal(inst.face('-Y').point_local, [0.0, 0.0, 0.0])


def test_flat_sheet_uses_aabb_centre_not_origin():
    """Zero thickness on Z, extent on X/Y. ``np.all(hi <= lo)`` is False
    so the AABB centre is used. ``np.any`` would fall back to origin
    because hi[Z] == lo[Z]."""
    inst = _instance('sheet', _Box([0.0, 0.0, 0.0], [0.04, 0.04, 0.0]))
    plus, minus = _midplane_faces(inst, 'Z')
    np.testing.assert_allclose(plus.point_local, [0.02, 0.02, 0.0])
    np.testing.assert_allclose(minus.point_local, [0.02, 0.02, 0.0])


def test_partless_midplane_sits_at_the_origin():
    inst_a, inst_b = _instance('a', units=_INCH), _instance('b', units=_INCH)
    plus, minus = _midplane_faces(inst_a, 'X')
    np.testing.assert_array_equal(plus.point_local, [0.0, 0.0, 0.0])
    np.testing.assert_array_equal(minus.point_local, [0.0, 0.0, 0.0])
    mc = MateConstraint(
        kind=MateType.MIDPLANE,
        entity_a=inst_a.face('+X'),
        entity_b=inst_b.face('+X'),
    )
    assert mc.residual() == 0.0


@pytest.mark.parametrize('bbox', [
    None,
    (np.array([1.0, 1.0]), np.array([2.0, 2.0])),
    (np.array([np.nan, 0.0, 0.0]), np.array([1.0, 1.0, 1.0])),
    (np.array([1.0, 1.0, 1.0]), np.array([0.0, 0.0, 0.0])),
])
def test_midplane_faces_fall_back_to_origin_without_extent(bbox):
    class _Bad:
        def bbox_si(self):
            return bbox

    inst = _instance('bad') if bbox is None else _instance('bad', _Bad())
    plus, minus = _midplane_faces(inst, 'Z')
    np.testing.assert_array_equal(plus.point_local, [0.0, 0.0, 0.0])
    np.testing.assert_array_equal(minus.point_local, [0.0, 0.0, 0.0])


# ── Identity-pose pins (tests/test_assembly.py :328-350, :617-626) ────────────


def test_identity_pose_midplane_residuals_and_transforms():
    inst_a, inst_b = _instance('a', units=_INCH), _instance('b', units=_INCH)
    mc = MateConstraint(
        kind=MateType.MIDPLANE,
        entity_a=inst_a.face('+X'),
        entity_b=inst_b.face('+X'),
    )
    assert mc.residual() == pytest.approx(0.0, abs=1e-12)
    np.testing.assert_array_equal(inst_a.transform, _IDENTITY)
    np.testing.assert_array_equal(inst_b.transform, _IDENTITY)

    inst_b.translate(2.0 * inch, 0.0 * inch, 0.0 * inch)
    assert mc.residual() == pytest.approx(2.0 * 0.0254, rel=1e-9)


def test_span_free_when_centres_match():
    """Different extents, same midplane — residual 0; size is not invented."""

    class _Half:
        def __init__(self, half):
            self._half = float(half)

        def bbox_si(self):
            h = self._half
            return np.array([-h, -h, -h]), np.array([h, h, h])

    inst_a = _instance('a', _Half(0.01), units=_INCH)
    inst_b = _instance('b', _Half(0.04), units=_INCH)
    mc = MateConstraint(
        kind=MateType.MIDPLANE,
        entity_a=inst_a.face('+X'),
        entity_b=inst_b.face('+X'),
    )
    assert mc.residual() == pytest.approx(0.0, abs=1e-12)
    inst_b.translate(1.0 * inch, 0.0 * inch, 0.0 * inch)
    assert mc.residual() == pytest.approx(1.0 * 0.0254, rel=1e-9)


def test_identity_bracket_midplane_is_bit_identical_to_main():
    asm = Assembly(
        'midplane_identity_bracket', _INCH, base_path=_EXAMPLES)
    b = asm.insert('bracket.kenforma', name='b1')
    p = asm.insert('bracket.kenforma', name='b2')
    start_b = b.transform.copy()
    start_p = p.transform.copy()
    mc = asm.mate_midplane(b.face('+X'), p.face('+X'), name='cx')
    assert mc.kind == MateType.MIDPLANE
    assert mc.residual() == pytest.approx(0.0, abs=1e-12)
    np.testing.assert_array_equal(b.transform, start_b)
    np.testing.assert_array_equal(p.transform, start_p)
    np.testing.assert_array_equal(b.transform, _IDENTITY)
    np.testing.assert_array_equal(p.transform, _IDENTITY)
    _GLOBAL_CACHE.clear(asm)
    result = solve_assembly(asm, backend='dense')
    assert result.converged
    np.testing.assert_array_equal(b.transform, start_b)
    np.testing.assert_array_equal(p.transform, start_p)


# ── K-1: both rotated, nothing grounded ───────────────────────────────────────
#
# World-axis + tilt pins. Fail on main (origin projection, current-R
# tilt) and on 9a16643b (AABB centres, still current-R tilt). Sparse
# is included so a sparse-only bake-in drop fails (KR-B N1). See the
# module docstring for the measured millimetres.


_K1_CASES = [
    ('aRz90_bRzm90_+Y_+Y', 90.0, -90.0, '+Y', '+Y'),
    ('aRz90_bRzm90_-Y_-Y', 90.0, -90.0, '-Y', '-Y'),
    ('bothRz90_-Y_+Y', 90.0, 90.0, '-Y', '+Y'),
]


@pytest.mark.parametrize('backend', ['dense', 'numpy', 'sparse'])
@pytest.mark.parametrize('case, rz_a, rz_b, face_a, face_b', _K1_CASES)
def test_k1_world_axis_centres_and_no_tilt(
        backend, case, rz_a, rz_b, face_a, face_b):
    asm, a, b = _k1_pair(rz_a, rz_b, face_a, face_b, name=f'k1_{case}')
    n_start = a.face(face_a).normal_world.copy()
    axis_idx = int(np.argmax(np.abs(n_start)))
    R_a0 = a.transform[:3, :3].copy()
    R_b0 = b.transform[:3, :3].copy()
    assert abs(float(R_a0[0, 1])) > 0.5  # authored Rz, not identity
    _GLOBAL_CACHE.clear(asm)
    result = solve_assembly(asm, backend=backend)
    assert result.converged, result.summary()
    gap = _world_axis_gap(a, b, axis_idx)
    tilt = _relative_tilt(
        a.face(face_a).normal_world, b.face(face_b).normal_world,
    )
    assert gap <= _CENTRE_TOL_M, f'{case} {backend} world-axis gap {gap}'
    assert tilt <= _TILT_TOL_RAD, f'{case} {backend} tilt {tilt}'
    assert abs(asm.mate_residuals()['center']) <= _CENTRE_TOL_M
    # No rotation gradient: authored rotation is retained. A
    # pack_assembly origin revert still converges by translating;
    # the pack pin below kills that, and this kills an identity reset.
    np.testing.assert_allclose(a.transform[:3, :3], R_a0, atol=1e-8)
    np.testing.assert_allclose(b.transform[:3, :3], R_b0, atol=1e-8)
    assert not np.allclose(a.transform, _IDENTITY)


def test_numpy_pack_bakes_aabb_centre_not_origin():
    """KR-B N2: pack_assembly origin revert stores local [0, half, 0]."""
    asm, a, b = _k1_pair(90.0, -90.0, '+Y', '+Y', name='k1_pack')
    free = list(asm.instances)
    pack = pack_assembly(free, {}, asm.mates, pad=False)
    g = pack.mates['midplane']
    plus, minus = _midplane_faces(a, 'Y')
    expected = 0.5 * (plus.point_local + minus.point_local)
    np.testing.assert_allclose(g['pa'][0], expected, atol=1e-15)
    origin_mid = np.array([0.0, _SIDE_M / 2, 0.0])
    assert not np.allclose(g['pa'][0], origin_mid)


def _grounded_rotated_b(name):
    """S1 repro: a grounded, b at Rz40 + (15, 7, 80) mm."""
    asm = Assembly(name, _UNITS, base_path=Path('/tmp'))
    a = _instance('box_a', _octant_box('a'))
    b = _instance('box_b', _octant_box('b'))
    asm._instances.extend((a, b))
    asm.mate_fixed(a, name='anchor')
    b.rotate_z(40 * degree)
    b.translate(15.0 * mm, 7.0 * mm, 80.0 * mm)
    return asm, a, b


@pytest.mark.parametrize('backend', ['dense', 'numpy', 'sparse'])
@pytest.mark.parametrize('orient', ['parallel', 'angle'])
def test_midplane_follows_orienting_mate(backend, orient):
    """PARALLEL or ANGLE(0) may rotate; MIDPLANE tracks current R.

    Fails on e31962c0 (frozen start-R): world-axis gap 17.53 mm,
    residual['mid'] = 1.75e-2, re-solve moves the pose.
    """
    asm, a, b = _grounded_rotated_b(f's1_{orient}_{backend}')
    if orient == 'parallel':
        asm.mate_parallel(a.face('+X'), b.face('+X'), name='par')
    else:
        asm.mate_angle(a.face('+X'), b.face('+X'), 0 * degree, name='ang')
    asm.mate_midplane(a.face('+X'), b.face('+X'), name='mid')
    n_start = a.face('+X').normal_world.copy()
    axis_idx = int(np.argmax(np.abs(n_start)))
    _GLOBAL_CACHE.clear(asm)
    result = solve_assembly(asm, backend=backend)
    assert result.converged, result.summary()
    gap = _world_axis_gap(a, b, axis_idx)
    assert gap <= _CENTRE_TOL_M, f'{orient} {backend} world-axis gap {gap}'
    assert abs(asm.mate_residuals()['mid']) <= _CENTRE_TOL_M
    poses = [inst.transform.copy() for inst in asm.instances]
    result2 = solve_assembly(asm, backend=backend)
    assert result2.converged, result2.summary()
    for inst, T in zip(asm.instances, poses):
        np.testing.assert_allclose(inst.transform, T, atol=1e-12)


def test_midplane_warm_start_fingerprint_includes_off_axis_centre():
    """N3: first-octant off-axis extent moves the AABB centre."""
    asm, a, _b = _k1_pair(90.0, -90.0, '+Y', '+Y', name='k1_fp')
    fp1 = _mate_value_fingerprint(asm)
    a.part._bbox = (
        np.array([0.0, 0.0, 0.0]),
        np.array([0.080, _SIDE_M, _SIDE_M]),
    )
    fp2 = _mate_value_fingerprint(asm)
    assert fp1 != fp2


# ── Sparse / GPU parity (tests/test_gpu_sparse_mate_solver.py :520) ───────────


def test_sparse_midplane_parity_residual_matches_dense():
    asm = Assembly('midplane_parity', _INCH, base_path=Path('/tmp'))
    a, b = _instance('a', units=_INCH), _instance('b', units=_INCH)
    asm._instances.extend((a, b))
    asm.mate_fixed(a, name='anchor')
    from scipy.spatial.transform import Rotation
    T = np.eye(4)
    T[:3, :3] = Rotation.from_euler('XYZ', [0.10, -0.06, 0.08]).as_matrix()
    T[:3, 3] = [0.004, 0.018, 0.003]
    b.transform = T
    asm.mate_midplane(a.face('+Y'), b.face('+Y'), name='center')
    prob, free, all_T, x0 = _sparse_problem(asm)
    ref = _compute_residuals(x0, free, all_T, asm.mates)
    np.testing.assert_allclose(prob.residuals(x0), ref, atol=1e-15)


# ── AIDL Centered consume: identity, no SHA ───────────────────────────────────


@pytest.mark.parametrize('src_factory', [_emit_centered, _fixture_centered])
def test_aidl_centered_fixtures_stay_at_identity(src_factory):
    src = src_factory()
    text = emit_aidl(src)
    assert 'Centered' in text
    asm, skipped = assembly_from_aidl(text, source=src)
    assert skipped == []
    kinds = [m.kind.name for m in asm.mates]
    assert kinds == ['MIDPLANE', 'MIDPLANE']
    starts = [inst.transform.copy() for inst in asm.instances]
    result = solve_assembly(asm)
    assert result.converged
    for inst, start in zip(asm.instances, starts):
        np.testing.assert_allclose(inst.transform, start, atol=1e-8)
        np.testing.assert_allclose(inst.transform, _IDENTITY, atol=1e-8)
