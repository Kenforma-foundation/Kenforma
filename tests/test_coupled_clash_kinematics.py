"""Tests for Live OCC Assembly SE(3) Trajectory Clash & Swept Envelope Kinematics."""

from __future__ import annotations

import json
import subprocess
import sys

import pytest

from kenforma.assembly.coupled_clash_kinematics import (
    generate_linear_rotary_trajectory,
    sweep_assembly_clash_kinematics,
)


def test_trajectory_generation_and_zero_occ_import_hygiene():
    traj = generate_linear_rotary_trajectory(n_steps=6, duration_s=2.0, end_xyz_mm=(50.0, 0.0, 0.0), end_rz_deg=90.0)
    assert len(traj) == 6
    assert traj[0].t_s == pytest.approx(0.0)
    assert traj[-1].t_s == pytest.approx(2.0)
    assert traj[-1].tx_mm == pytest.approx(50.0)
    assert traj[-1].rz_deg == pytest.approx(90.0)

    with pytest.raises(ValueError, match='n_steps'):
        generate_linear_rotary_trajectory(n_steps=1)

    code = (
        'import sys, kenforma.assembly.coupled_clash_kinematics; '
        'bad = [m for m in sys.modules if m.startswith(("OCC", "PyQt6", "OpenGL"))]; '
        'assert not bad, f"Forbidden eager imports: {bad}"'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr


@pytest.mark.occ
def test_occ_se3_sweep_detects_clear_vs_clashing_trajectories():
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox
    from OCC.Core.gp import gp_Pnt

    arm = BRepPrimAPI_MakeBox(gp_Pnt(0.0, 0.0, 0.0), 10.0, 10.0, 10.0).Shape()
    pillar = BRepPrimAPI_MakeBox(gp_Pnt(25.0, 0.0, 0.0), 10.0, 10.0, 10.0).Shape()

    # Clear trajectory (moves in +Y away from pillar)
    clear_traj = generate_linear_rotary_trajectory(n_steps=5, start_xyz_mm=(0.0, 0.0, 0.0), end_xyz_mm=(0.0, 30.0, 0.0))
    res_clear = sweep_assembly_clash_kinematics(arm, pillar, clear_traj, trajectory_name='ClearPath')
    assert res_clear.clash_detected is False
    assert res_clear.min_clearance_mm == pytest.approx(15.0, abs=1e-2)
    assert res_clear.swept_envelope_volume_mm3 == pytest.approx(10.0 * 40.0 * 10.0, rel=1e-2)

    # Clashing trajectory (moves in +X right through pillar)
    clash_traj = generate_linear_rotary_trajectory(n_steps=7, start_xyz_mm=(0.0, 0.0, 0.0), end_xyz_mm=(30.0, 0.0, 0.0))
    res_clash = sweep_assembly_clash_kinematics(arm, pillar, clash_traj, trajectory_name='ClashPath')
    assert res_clash.clash_detected is True
    assert res_clash.first_clash_time_s is not None
    assert res_clash.peak_clash_volume_mm3 > 100.0
    assert json.dumps(res_clash.to_dict())
