"""N3 from #3963 KR-B r2: orienting-mate tilt pins for PARALLEL/ANGLE + MIDPLANE.

The official ``test_midplane_follows_orienting_mate`` pins world-axis gap,
residual, and re-solve idempotence, not tilt. ANGLE(0)+MIDPLANE used to
leave 2.522e-4 rad on dense/numpy (cos-form residual is quadratic near
zero; identity-origin fallback then snapped b onto a). The linear
``na − s·nb`` residual drives tilt to ~0 on dense, numpy, and sparse.
Gap is pinned separately.

Do not edit ``tests/test_assembly_midplane_centres.py`` (l18_04).
"""

from __future__ import annotations

import numpy as np
import pytest

from kenforma.assembly.solver import solve_assembly
from kenforma.units import degree

from .test_assembly_midplane_centres import (
    _CENTRE_TOL_M,
    _GLOBAL_CACHE,
    _TILT_TOL_RAD,
    _grounded_rotated_b,
    _relative_tilt,
    _world_axis_gap,
)


# S1 authored offset of b: rotate_z(40°) then translate (15, 7, 80) mm.
# ANGLE(0) on +X consumes the 40° (X-normals align); MIDPLANE on +X
# consumes the X-centre. Y=7 mm and Z=80 mm stay. Identity-origin
# fallback wrote t = 0. Pose pin 1e-8 m matches the tilt pin (1e-8 rad)
# and solver tol; 1e-6 m would still pass a millimetre-scale snap of Y.
_B_Y_M = 0.007
_B_Z_M = 0.080


def _solve_orienting(backend, orient, name):
    """PARALLEL or ANGLE(0) + MIDPLANE on the S1 grounded-a fixture."""
    asm, a, b = _grounded_rotated_b(name)
    if orient == 'parallel':
        asm.mate_parallel(a.face('+X'), b.face('+X'), name='par')
    else:
        asm.mate_angle(a.face('+X'), b.face('+X'), 0 * degree, name='ang')
    asm.mate_midplane(a.face('+X'), b.face('+X'), name='mid')
    axis_idx = int(np.argmax(np.abs(a.face('+X').normal_world)))
    _GLOBAL_CACHE.clear(asm)
    result = solve_assembly(asm, backend=backend)
    assert result.converged, result.summary()
    return a, b, axis_idx, result


def _assert_angle_pose_kept(b, result):
    """Cold start; Y=7 mm and Z=80 mm kept; not snapped to the origin.

    Pose bound is a literal 1e-8 m against the *measured* translation
    (QA2 N1 / N5). Mutant M4 (``_POSE_TOL_M = 1e-3``) is not killed
    by pinning the named constant to itself.
    """
    assert result.warm_start is False
    assert getattr(result, 'start', 'cold') == 'cold'
    t = np.asarray(b.transform[:3, 3], dtype=float)
    # MIDPLANE on +X drives tx → 0 (octant-box X centres coincide).
    # The identity-origin snap also writes tx = 0, but it zeros ty/tz
    # and drops the 40° start; those are the pins that kill it.
    assert abs(float(t[1]) - _B_Y_M) <= 1e-8, t
    assert abs(float(t[2]) - _B_Z_M) <= 1e-8, t


def _measured_tilt_from_target(na, nb, angle_rad: float) -> float:
    """Unsigned leftover from the requested angle, from a solved pose.

    ``arccos(na·nb) − |θ|``. Not ``arccos(|dot|)``: leftover 1e-2 rad
    from 180° is 1e-2, and a parallel landing at 180° is π, not 0.
    """
    c = float(np.clip(np.dot(na, nb), -1.0, 1.0))
    return abs(float(np.arccos(c)) - abs(float(angle_rad)))


@pytest.mark.parametrize('backend, orient', [
    ('dense', 'parallel'),
    ('dense', 'angle'),
    ('numpy', 'parallel'),
    ('numpy', 'angle'),
    ('sparse', 'parallel'),
    ('sparse', 'angle'),
])
def test_midplane_orienting_mate_tilt(backend, orient):
    """PARALLEL or ANGLE(0) may rotate; remaining tilt must meet the bound."""
    a, b, _axis_idx, result = _solve_orienting(
        backend, orient, f's1_tilt_{orient}_{backend}')
    na = a.face('+X').normal_world
    nb = b.face('+X').normal_world
    if orient == 'angle':
        # QA2 N1: pin the MEASURED leftover, not the named constant.
        tilt = _measured_tilt_from_target(na, nb, 0.0)
        assert tilt <= 1e-8, f'{orient} {backend} measured tilt {tilt}'
        _assert_angle_pose_kept(b, result)
    else:
        tilt = _relative_tilt(na, nb)
        assert tilt <= _TILT_TOL_RAD, f'{orient} {backend} tilt {tilt}'


@pytest.mark.parametrize('backend, orient', [
    ('dense', 'parallel'),
    ('dense', 'angle'),
    ('numpy', 'parallel'),
    ('numpy', 'angle'),
    ('sparse', 'parallel'),
    ('sparse', 'angle'),
])
def test_midplane_orienting_mate_gap_stays_near_zero(backend, orient):
    """World-axis midplane gap stays ~0 even when ANGLE tilt does not."""
    a, b, axis_idx, result = _solve_orienting(
        backend, orient, f's1_gap_{orient}_{backend}')
    gap = _world_axis_gap(a, b, axis_idx)
    assert gap <= _CENTRE_TOL_M, f'{orient} {backend} world-axis gap {gap}'
    if orient == 'angle':
        _assert_angle_pose_kept(b, result)
