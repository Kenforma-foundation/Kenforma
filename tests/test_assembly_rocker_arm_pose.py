"""Tolerance pose pins for examples/rocker_arm.kenforma.

Replaces the env-dependent sha256 of np.round(T, 12) that lived on
the rocker_arm row of tests/test_assembly_hinge_apart.py (KR-B #3964
N1 / #3950 N3). Y is free; X, Z and rotation sit on constrained
nominals. Each test solves its own copy (no module-level solve cache).

ROCKER_POSE_ATOL_M = 1e-7 for rocker/push_rod X and Z vs the
nominals, and for push_rod.y − rocker.y vs 0. Reason: ten times the
solver tol 1e-8; about 4x the observed ≤ 2.3e-8 distance from
nominal; 100x the observed ≤ 1e-9 env difference. A real pose
regression (a mate dropped, or a wrong sign or distance) moves
these by mm, not by 1e-7.

ROCKER_ROT_ATOL = 1e-7 for each rotation block vs np.eye(3). Reason:
the same margins (observed ≤ 2.2e-8).

ROCKER_Y_BAND_M = 1e-4 for rocker Y and push_rod Y vs
ROCKER_Y_CENTRE_M = 4.76e-3 (both environments sit 4.0e-6 and
5.3e-6 from it). Reason: Y is the free direction. The env
difference is 9.25e-6 and the dense/sparse backend spread is up to
4.7e-5 (test_gpu_sparse_mate_solver.py), so 1e-4 is the existing
rocker tolerance on main. It only says the free direction did not
run away. Do NOT tighten it.

base_plate: np.array_equal(T, np.eye(4)) (the anchor).
"""

from __future__ import annotations

import math
from pathlib import Path

import numpy as np
import pytest

from kenforma.assembly.solver import solve_assembly
from kenforma.runner import KenformaRunner


_EXAMPLES = Path(__file__).resolve().parents[1] / 'examples'
_ROCKER_ARM = _EXAMPLES / 'rocker_arm.kenforma'

ROCKER_POSE_ATOL_M = 1e-7
ROCKER_ROT_ATOL = 1e-7
ROCKER_Y_BAND_M = 1e-4
ROCKER_Y_CENTRE_M = 4.76e-3

# Constrained nominals: inch literals converted once to SI.
ROCKER_X_NOM_M = 0.1143       # 4.5 in
ROCKER_Z_NOM_M = 0.009525     # 0.375 in
PUSH_ROD_Z_NOM_M = 0.015875   # 0.625 in

_IDENTITY4 = np.eye(4)
_IDENTITY3 = np.eye(3)
_LAST_ROW = np.array([0.0, 0.0, 0.0, 1.0])


def _named_transforms(asm) -> dict[str, np.ndarray]:
    return {
        inst.name: np.array(inst.transform, dtype=np.float64, copy=True)
        for inst in asm.instances
    }


def pose_pins_hold(transforms: dict[str, np.ndarray]) -> bool:
    """True when every SPEC-3 pose pin holds, keyed by instance name."""
    base = transforms['base_plate']
    if not np.array_equal(base, _IDENTITY4):
        return False
    rocker = transforms['rocker']
    rod = transforms['push_rod']
    atol = ROCKER_POSE_ATOL_M
    if abs(rocker[0, 3] - ROCKER_X_NOM_M) > atol:
        return False
    if abs(rocker[2, 3] - ROCKER_Z_NOM_M) > atol:
        return False
    if abs(rod[0, 3] - ROCKER_X_NOM_M) > atol:
        return False
    if abs(rod[2, 3] - PUSH_ROD_Z_NOM_M) > atol:
        return False
    if abs(rod[1, 3] - rocker[1, 3]) > atol:
        return False
    if np.max(np.abs(rocker[:3, :3] - _IDENTITY3)) > ROCKER_ROT_ATOL:
        return False
    if np.max(np.abs(rod[:3, :3] - _IDENTITY3)) > ROCKER_ROT_ATOL:
        return False
    if abs(rocker[1, 3] - ROCKER_Y_CENTRE_M) > ROCKER_Y_BAND_M:
        return False
    if abs(rod[1, 3] - ROCKER_Y_CENTRE_M) > ROCKER_Y_BAND_M:
        return False
    for T in (base, rocker, rod):
        if not np.array_equal(T[3], _LAST_ROW):
            return False
    return True


def _solved_assembly(path: str):
    """Path A is KenformaRunner(solve_assembly=False) then solve_assembly.

    Path B is the default runner and uses r.assembly_solve_result.
    """
    if path == 'A':
        loaded = KenformaRunner(solve_assembly=False).run(str(_ROCKER_ARM))
        assert loaded.errors == []
        asm = loaded.assembly
        assert asm is not None
        kinds = {m.kind.name for m in asm.mates}
        assert 'HINGE' not in kinds
        result = solve_assembly(asm)
        assert result.converged and result.residual <= 1e-8
        return asm
    loaded = KenformaRunner().run(str(_ROCKER_ARM))
    assert loaded.errors == []
    asm = loaded.assembly
    assert asm is not None
    sr = loaded.assembly_solve_result
    assert sr is not None
    assert sr.converged and sr.residual <= 1e-8
    return asm


def test_rocker_pose_literals():
    assert ROCKER_POSE_ATOL_M == 1e-7
    assert ROCKER_ROT_ATOL == 1e-7
    assert ROCKER_Y_BAND_M == 1e-4
    assert ROCKER_Y_CENTRE_M == 4.76e-3
    assert ROCKER_X_NOM_M == 0.1143
    assert ROCKER_Z_NOM_M == 0.009525
    assert PUSH_ROD_Z_NOM_M == 0.015875


def test_rocker_arm_removed_from_example_digest_table():
    from tests.test_assembly_hinge_apart import _EXAMPLE_TRANSFORM_SHA256
    assert 'rocker_arm.kenforma' not in _EXAMPLE_TRANSFORM_SHA256
    assert len(_EXAMPLE_TRANSFORM_SHA256) == 4


@pytest.mark.parametrize('path', ['A', 'B'])
def test_rocker_arm_pose_pins(path):
    transforms = _named_transforms(_solved_assembly(path))
    base = transforms['base_plate']
    if not np.array_equal(base, _IDENTITY4):
        pytest.fail(
            'base_plate is not exact identity; do not loosen the pin. '
            f'value=\n{base!r}'
        )
    assert pose_pins_hold(transforms) is True


def test_mutant_rocker_x_plus_1e_6_m_rejected():
    transforms = _named_transforms(_solved_assembly('A'))
    transforms['rocker'][0, 3] += 1e-6
    rejected = not pose_pins_hold(transforms)
    assert rejected is True


def test_mutant_rocker_x_plus_1e_9_m_accepted():
    transforms = _named_transforms(_solved_assembly('A'))
    transforms['rocker'][0, 3] += 1e-9
    rejected = not pose_pins_hold(transforms)
    assert rejected is False


def test_mutant_push_rod_rotated_1e_6_rad_about_x_rejected():
    transforms = _named_transforms(_solved_assembly('A'))
    angle = 1e-6
    c, s = math.cos(angle), math.sin(angle)
    rx = np.array([[1.0, 0.0, 0.0],
                   [0.0, c, -s],
                   [0.0, s, c]], dtype=np.float64)
    rod = transforms['push_rod']
    rod[:3, :3] = rx @ rod[:3, :3]
    rejected = not pose_pins_hold(transforms)
    assert rejected is True


def test_mutant_rocker_y_plus_2e_4_m_rejected_by_band():
    transforms = _named_transforms(_solved_assembly('A'))
    # Shift both Ys so the concentric dy pin still holds; the band rejects.
    transforms['rocker'][1, 3] += 2e-4
    transforms['push_rod'][1, 3] += 2e-4
    rejected = not pose_pins_hold(transforms)
    assert rejected is True


def test_mutant_rocker_y_plus_env_delta_accepted():
    transforms = _named_transforms(_solved_assembly('A'))
    dy = 9.25e-6  # measured Planner vs KR-B free-Y difference
    transforms['rocker'][1, 3] += dy
    transforms['push_rod'][1, 3] += dy
    rejected = not pose_pins_hold(transforms)
    assert rejected is False
