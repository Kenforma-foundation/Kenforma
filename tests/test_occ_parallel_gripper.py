"""Tests for OCC Robotic Gripper Parallel-Jaw Mechanism & Pinch-Force Builder."""

from __future__ import annotations

import json
import math
from pathlib import Path
import subprocess
import sys

import pytest

from kenforma.assembly.occ_parallel_gripper import (
    GRAVITY_M_S2,
    ParallelGripperSpec,
    analyze_parallel_gripper,
    build_parallel_gripper_occ,
)
from kenforma.units import inch, mm


def test_zero_occ_qt_gl_import_probe() -> None:
    """Importing occ_parallel_gripper must pull zero OCC, PyQt6, or OpenGL."""
    code = (
        "import sys; "
        "import kenforma.assembly.occ_parallel_gripper as pg; "
        "bad = [m for m in sys.modules if m.startswith(('OCC', 'PyQt6', 'OpenGL'))]; "
        "assert not bad, f'Forbidden imports loaded: {bad}'"
    )
    proc = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr or proc.stdout


def test_pneumatic_and_servo_pinch_grasp_and_cantilever() -> None:
    """Pneumatic & servo modes compute exact pinch force, grasp SF, bending stress & deflection."""
    spec_p = ParallelGripperSpec(
        actuator_mode="pneumatic",
        pneumatic_bore=32.0 * mm,
        supply_pressure_kpa=600.0,
        mech_efficiency=0.85,
        payload_mass_kg=2.0,
        vertical_accel_m_s2=5.0,
        lateral_accel_m_s2=4.0,
        friction_coeff=0.25,
    )
    rp = analyze_parallel_gripper(spec_p)
    exp_pinch = 0.85 * 0.6 * (0.25 * math.pi * 32.0 ** 2)
    exp_inertia = 2.0 * math.hypot(GRAVITY_M_S2 + 5.0, 4.0)
    assert rp.pinch_force_per_jaw_n == pytest.approx(exp_pinch, rel=1e-12)
    assert rp.payload_inertia_load_n == pytest.approx(exp_inertia, rel=1e-12)
    assert rp.grasp_safety_factor == pytest.approx((2.0 * 0.25 * exp_pinch) / exp_inertia, rel=1e-12)
    assert rp.finger_bending_sf > 2.0
    assert rp.finger_tip_deflection_mm > 0.0
    assert rp.max_aperture_mm == pytest.approx(10.0 + 32.0)
    assert rp.passes_design is True

    rs = analyze_parallel_gripper(ParallelGripperSpec(actuator_mode="servo", servo_force_n=250.0, mech_efficiency=0.9))
    assert rs.pinch_force_per_jaw_n == pytest.approx(225.0, rel=1e-12)

    payload = json.loads(json.dumps(rp.to_dict()))
    assert payload["pinch_force_per_jaw_n"] == pytest.approx(exp_pinch)


def test_pint_inch_mm_parity_and_validation_refusals() -> None:
    """Inch and mm specs produce identical results; invalid inputs raise TypeError/ValueError."""
    r_mm = analyze_parallel_gripper(
        ParallelGripperSpec(
            body_width=101.6 * mm,
            body_depth=50.8 * mm,
            body_height=50.8 * mm,
            stroke_per_jaw=12.7 * mm,
            min_aperture=12.7 * mm,
            finger_length=50.8 * mm,
            finger_thickness=12.7 * mm,
            finger_width=25.4 * mm,
            step_length=12.7 * mm,
            step_extra_thickness=6.35 * mm,
            pneumatic_bore=25.4 * mm,
        )
    )
    r_in = analyze_parallel_gripper(
        ParallelGripperSpec(
            body_width=4.0 * inch,
            body_depth=2.0 * inch,
            body_height=2.0 * inch,
            stroke_per_jaw=0.5 * inch,
            min_aperture=0.5 * inch,
            finger_length=2.0 * inch,
            finger_thickness=0.5 * inch,
            finger_width=1.0 * inch,
            step_length=0.5 * inch,
            step_extra_thickness=0.25 * inch,
            pneumatic_bore=1.0 * inch,
        )
    )
    assert r_in.pinch_force_per_jaw_n == pytest.approx(r_mm.pinch_force_per_jaw_n, rel=1e-9)
    assert r_in.analytical_total_volume_mm3 == pytest.approx(r_mm.analytical_total_volume_mm3, rel=1e-9)

    with pytest.raises(TypeError, match="Pint length Quantity"):
        analyze_parallel_gripper(ParallelGripperSpec(finger_length=65.0))  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="step_length"):
        analyze_parallel_gripper(ParallelGripperSpec(step_length=70.0 * mm, finger_length=65.0 * mm))
    with pytest.raises(ValueError, match="actuator_mode"):
        analyze_parallel_gripper(ParallelGripperSpec(actuator_mode="hydraulic"))
    with pytest.raises(ValueError, match="opening_frac"):
        build_parallel_gripper_occ(ParallelGripperSpec(), opening_frac=1.2)


@pytest.mark.occ
def test_occ_parallel_gripper_validity_volume_opening_and_step(tmp_path: Path) -> None:
    """Closed and open gripper compounds are valid, volume-invariant, and export STEP."""
    spec = ParallelGripperSpec()
    step_file = tmp_path / "parallel_gripper.step"
    r_closed = build_parallel_gripper_occ(spec, opening_frac=0.0, step_out=step_file)
    r_open = build_parallel_gripper_occ(spec, opening_frac=1.0)

    assert r_closed.valid is True
    assert r_open.valid is True
    assert r_closed.solid_count == 3
    assert r_closed.aperture_mm == pytest.approx(10.0)
    assert r_open.aperture_mm == pytest.approx(42.0)

    assert r_closed.part_volumes_mm3["actuator_body"] == pytest.approx(
        r_closed.analysis.analytical_body_volume_mm3, rel=1e-4
    )
    assert r_closed.part_volumes_mm3["left_jaw_finger"] == pytest.approx(
        r_closed.analysis.analytical_finger_volume_mm3, rel=1e-4
    )
    assert r_closed.total_volume_mm3 == pytest.approx(r_closed.analysis.analytical_total_volume_mm3, rel=1e-4)
    assert r_open.total_volume_mm3 == pytest.approx(r_closed.total_volume_mm3, rel=1e-6)

    xmin, ymin, zmin, xmax, ymax, zmax = r_closed.bbox_mm
    assert zmin == pytest.approx(0.0, abs=0.1)
    assert zmax == pytest.approx(48.0 + 65.0, abs=0.1)
    assert xmax - xmin == pytest.approx(90.0, abs=0.1)
    assert ymax - ymin == pytest.approx(42.0, abs=0.1)
    assert step_file.exists() and step_file.stat().st_size > 1000

    payload = json.loads(json.dumps(r_closed.to_dict()))
    assert payload["valid"] is True
    assert payload["solid_count"] == 3
