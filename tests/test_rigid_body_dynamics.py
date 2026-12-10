"""Tests for multibody rigid-body dynamics with Baumgarte constraints (Sprint 116 Track 1)."""

from __future__ import annotations

import subprocess
import sys

from kenforma.assembly.rigid_body_dynamics import (
    DistanceJoint2D,
    RigidBody2D,
    SpringDamper2D,
    simulate_multibody_dynamics,
)


def test_pendulum_with_baumgarte_constraint_and_motor() -> None:
    # Pendulum mass m=2 kg at (L=0.5 m, 0.0) pinned to origin (0, 0)
    bodies = [RigidBody2D('Bob', mass_kg=2.0, pos_xy_m=(0.5, 0.0))]
    joints = [
        DistanceJoint2D(
            joint_id='Pivot_1',
            body_a=0,
            body_b=-1,
            length_m=0.5,
            anchor_xy_m=(0.0, 0.0),
            motor_tangential_force_n=0.0,
        ),
    ]
    res = simulate_multibody_dynamics(bodies, joints=joints, dt_s=0.001, n_steps=400)
    assert res.n_steps == 400
    # Baumgarte stabilization keeps rigid-link length error tiny (< 1 mm)
    assert res.max_constraint_error_m < 1e-3
    # Pendulum swings downward under gravity (y < 0) and generates > m*g reaction at bottom
    assert res.final_positions_xy_m[0][1] < -0.1
    assert res.peak_joint_reaction_n > 20.0


def test_damped_spring_mass_energy_dissipation_and_zero_occ_probe() -> None:
    bodies = [RigidBody2D('Slider', mass_kg=1.5, pos_xy_m=(0.0, -0.3))]
    springs = [
        SpringDamper2D(
            body_a=0,
            body_b=-1,
            stiffness_n_m=180.0,
            damping_n_s_m=6.0,
            rest_length_m=0.15,
            ground_anchor_xy_m=(0.0, 0.0),
        ),
    ]
    res = simulate_multibody_dynamics(bodies, springs=springs, dt_s=0.002, n_steps=200)
    assert res.final_total_energy_j < res.initial_total_energy_j

    code = (
        'import sys\n'
        'import kenforma.sketch\n'
        'from kenforma.assembly.rigid_body_dynamics import RigidBody2D, simulate_multibody_dynamics\n'
        'r = simulate_multibody_dynamics([RigidBody2D("B1", 1.0, (0.0, 1.0))], n_steps=5)\n'
        'assert r.n_steps == 5\n'
        'bad = [m for m in sys.modules if m.startswith(("OCC", "PyQt6", "OpenGL"))]\n'
        'assert not bad, bad\n'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr
