"""Tests for 6-DOF Stewart-Gough hexapod kinematics & statics (Sprint 87 Track 1)."""

from __future__ import annotations

import subprocess
import sys

import pytest

from kenforma.assembly.hexapod_kinematics import (
    HexapodPose,
    HexapodSpec,
    evaluate_hexapod_workspace,
    solve_hexapod_ik,
)


def test_hexapod_nominal_symmetry_and_vertical_load() -> None:
    spec = HexapodSpec()
    res = solve_hexapod_ik(
        spec,
        HexapodPose(),
        external_wrench_n_nm=(0.0, 0.0, -600.0, 0.0, 0.0, 0.0),
    )
    assert res.is_feasible is True
    assert res.within_stroke is True
    assert res.within_joint_limits is True
    # All 6 legs equal at nominal pose
    assert max(res.leg_lengths_mm) - min(res.leg_lengths_mm) < 1e-6
    assert all(abs(s) < 1e-6 for s in res.stroke_extensions_mm)
    # Well-conditioned Jacobian
    assert 1.0 <= res.jacobian_condition_number < 10.0
    assert res.manipulability > 0.1
    # Equal upward support force across all 6 legs (> 100 N each due to leg tilt)
    assert max(res.actuator_forces_n) - min(res.actuator_forces_n) < 1e-6
    assert res.actuator_forces_n[0] > 100.0
    assert res.actuator_force_sf > 30.0


def test_hexapod_6dof_pose_and_workspace_limits() -> None:
    spec = HexapodSpec()
    tilted = solve_hexapod_ik(
        spec,
        HexapodPose(tx_mm=20.0, ty_mm=-15.0, tz_mm=15.0, rx_deg=5.0, ry_deg=-4.0, rz_deg=8.0),
    )
    assert tilted.is_feasible is True
    assert max(tilted.leg_lengths_mm) > min(tilted.leg_lengths_mm)

    # Extreme out-of-stroke pose must be flagged infeasible
    extreme = solve_hexapod_ik(spec, HexapodPose(tz_mm=250.0))
    assert extreme.within_stroke is False
    assert extreme.is_feasible is False

    ws = evaluate_hexapod_workspace(spec)
    assert ws.max_tx_mm > 30.0
    assert ws.max_ty_mm > 30.0
    assert ws.max_tz_up_mm > 30.0
    assert ws.max_tz_down_mm > 20.0
    assert ws.max_roll_deg > 8.0
    assert ws.max_yaw_deg > 10.0


def test_hexapod_validation_and_zero_occ_probe() -> None:
    with pytest.raises(TypeError, match='Quantity'):
        solve_hexapod_ik(HexapodSpec(base_radius=220.0), HexapodPose())  # type: ignore[arg-type]

    code = (
        'import sys\n'
        'from kenforma.assembly.hexapod_kinematics import HexapodPose, HexapodSpec, solve_hexapod_ik\n'
        'r = solve_hexapod_ik(HexapodSpec(), HexapodPose())\n'
        'assert r.is_feasible\n'
        'bad = [m for m in sys.modules if m.startswith(("OCC", "PyQt6", "OpenGL"))]\n'
        'assert not bad, bad\n'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr
