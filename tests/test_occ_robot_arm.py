"""Tests for OCC 6-DOF robotic arm DH kinematics, Jacobian, statics & B-Rep builder."""

from __future__ import annotations

import subprocess
import sys

import numpy as np
import pytest

from kenforma.assembly.occ_robot_arm import (
    DHLinkSpec,
    OCCRobotArmResult,
    build_robot_arm_occ,
    compute_static_joint_torques,
    default_6dof_industrial_arm,
    forward_kinematics,
    solve_inverse_kinematics_dls,
)
from kenforma.units import mm


def test_zero_occ_qt_opengl_import_probe():
    code = (
        'import sys\n'
        'from kenforma.assembly.occ_robot_arm import default_6dof_industrial_arm, '
        'forward_kinematics, compute_static_joint_torques, solve_inverse_kinematics_dls, build_robot_arm_occ\n'
        'assert callable(build_robot_arm_occ)\n'
        'bad = [m for m in sys.modules if m == "OCC" or m.startswith(("OCC.", "PyQt6", "OpenGL"))]\n'
        'assert not bad, f"Unexpected heavy imports: {bad}"\n'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr + proc.stdout


def test_fk_jacobian_manipulability_and_static_torques():
    arm = default_6dof_industrial_arm()
    fk = forward_kinematics(arm, [0.0, 30.0, -45.0, 15.0, 40.0, 0.0])
    assert len(fk.joint_positions_mm) == 7
    assert fk.manipulability > 0.0
    assert fk.near_singularity is False
    rot = np.asarray(fk.end_effector_rot_3x3)
    assert np.allclose(rot @ rot.T, np.eye(3), atol=1e-9)
    assert fk.to_dict()['manipulability'] > 0.0

    # Downward payload force at EE must generate non-zero holding torque at shoulder J2
    tq = compute_static_joint_torques(arm, [0.0, 0.0, 0.0, 0.0, 0.0, 0.0], payload_wrench_n_nm=(0.0, 0.0, -100.0, 0.0, 0.0, 0.0))
    assert tq.max_abs_torque_nm > 50.0
    assert abs(tq.total_torques_nm[1]) > abs(tq.total_torques_nm[5])
    assert tq.to_dict()['max_abs_torque_nm'] == pytest.approx(tq.max_abs_torque_nm, rel=1e-4)


def test_dls_inverse_kinematics_converges_to_reachable_target():
    arm = default_6dof_industrial_arm()
    target_fk = forward_kinematics(arm, [25.0, 40.0, -55.0, 10.0, 30.0, 0.0])
    ik = solve_inverse_kinematics_dls(arm, target_fk.end_effector_pos_mm, initial_angles_deg=[10.0, 20.0, -30.0, 0.0, 15.0, 0.0])
    assert ik.converged is True
    assert ik.position_error_mm < 0.1
    assert ik.to_dict()['converged'] is True


def test_validation_refusals():
    with pytest.raises(TypeError, match='Pint length Quantity'):
        DHLinkSpec('bad', 100.0, 0.0, 0.0 * mm)
    with pytest.raises(ValueError, match='Expected 6 joint angles'):
        forward_kinematics(default_6dof_industrial_arm(), [0.0, 0.0])


@pytest.mark.occ
def test_occ_robot_arm_valid_volume_and_bbox():
    res = build_robot_arm_occ(joint_angles_deg=(0.0, 35.0, -45.0, 15.0, 30.0, 0.0))
    assert isinstance(res, OCCRobotArmResult)
    assert res.valid is True
    assert res.part_count == 12
    assert res.total_volume_mm3 > 1.0e6
    xmin, ymin, zmin, xmax, ymax, zmax = res.bbox_mm
    assert (xmax - xmin) > 400.0
    assert (zmax - zmin) > 400.0
    assert res.to_dict()['valid'] is True
