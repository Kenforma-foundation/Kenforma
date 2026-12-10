"""Tests for CAM v12 helical thread milling & ISO G84 rigid tapping."""

from __future__ import annotations

import json
import subprocess
import sys

import pytest

from kenforma.cam.thread_milling import (
    THREAD_MATERIALS,
    RigidTapSpec,
    ThreadMillSpec,
    plan_rigid_tapping,
    plan_thread_milling,
)
from kenforma.units import inch, mm


def test_internal_thread_milling_kinematics_and_multipass() -> None:
    spec_sp = ThreadMillSpec(
        major_diameter=12.0 * mm,
        pitch=1.75 * mm,
        thread_depth=18.0 * mm,
        cutter_diameter=8.0 * mm,
        flutes=3,
        thread_type='internal',
        hand='right',
        cut_direction='climb',
        cutter_style='single_point',
        radial_passes=3,
        material='al_6061_t6',
    )
    res_sp = plan_thread_milling(spec_sp)
    assert res_sp.gcode_arc == 'G03'
    assert res_sp.z_direction == 'bottom_up'
    assert len(res_sp.passes) == 3

    # Final pass centerline feedrate: F_c = F_edge * (D_major - D_cutter) / D_major
    expected_fc = res_sp.peripheral_feed_mm_min * (12.0 - 8.0) / 12.0
    assert res_sp.final_centerline_feed_mm_min == pytest.approx(expected_fc, rel=1e-9)
    assert res_sp.final_path_diameter_mm == pytest.approx(4.0, rel=1e-9)

    # Equal chip-area progression means radial step shrinks on each pass
    steps = [p.radial_depth_mm for p in res_sp.passes]
    assert steps[0] > steps[1] > steps[2]
    assert sum(steps) == pytest.approx(res_sp.radial_thread_height_mm, rel=1e-9)

    # Multi-form cutter completes in ~1.25 turns -> significantly faster than single-point
    spec_mf = ThreadMillSpec(
        major_diameter=12.0 * mm,
        pitch=1.75 * mm,
        thread_depth=18.0 * mm,
        cutter_diameter=8.0 * mm,
        flutes=3,
        cutter_style='multi_form',
        radial_passes=3,
        material='al_6061_t6',
    )
    res_mf = plan_thread_milling(spec_mf)
    assert res_mf.helical_turns_per_pass == pytest.approx(1.25)
    assert res_mf.estimated_cycle_time_s < res_sp.estimated_cycle_time_s

    # Conventional internal right-hand flips to G02 top_down
    res_conv = plan_thread_milling(
        ThreadMillSpec(
            major_diameter=12.0 * mm,
            pitch=1.75 * mm,
            thread_depth=18.0 * mm,
            cutter_diameter=8.0 * mm,
            cut_direction='conventional',
        )
    )
    assert res_conv.gcode_arc == 'G02'
    assert res_conv.z_direction == 'top_down'


def test_external_thread_milling_feed_upscaling() -> None:
    res = plan_thread_milling(
        ThreadMillSpec(
            major_diameter=16.0 * mm,
            pitch=2.0 * mm,
            thread_depth=20.0 * mm,
            cutter_diameter=10.0 * mm,
            thread_type='external',
            hand='right',
            cut_direction='climb',
            radial_passes=2,
            material='steel_4140',
        )
    )
    assert res.gcode_arc == 'G02'
    assert res.z_direction == 'top_down'
    # External centerline path is larger than thread diameter -> centerline feed > peripheral feed
    assert res.final_centerline_feed_mm_min > res.peripheral_feed_mm_min
    assert any('G02' in line for line in res.gcode_lines)


def test_rigid_tapping_g84_g74_and_torque_safety() -> None:
    tap_al = plan_rigid_tapping(
        RigidTapSpec(
            nominal_diameter=10.0 * mm,
            pitch=1.5 * mm,
            thread_depth=18.0 * mm,
            engagement_percent=75.0,
            tap_type='cutting',
            hand='right',
            material='al_6061_t6',
        )
    )
    assert tap_al.gcode_cycle == 'G84'
    assert tap_al.sync_feed_mm_min == pytest.approx(tap_al.spindle_rpm * 1.5, rel=1e-9)
    assert 8.5 < tap_al.tap_drill_diameter_mm < 9.0
    assert tap_al.is_safe
    assert any('G84' in line for line in tap_al.gcode_lines)

    # Forming tap needs larger pre-drill and has stronger fluted-less core
    tap_form = plan_rigid_tapping(
        RigidTapSpec(
            nominal_diameter=10.0 * mm,
            pitch=1.5 * mm,
            thread_depth=18.0 * mm,
            tap_type='forming',
            material='al_6061_t6',
        )
    )
    assert tap_form.tap_drill_diameter_mm > tap_al.tap_drill_diameter_mm
    assert tap_form.tap_breakage_torque_nm > tap_al.tap_breakage_torque_nm

    # Left-hand stainless tap -> G74 & much higher cutting torque than aluminum
    tap_ss = plan_rigid_tapping(
        RigidTapSpec(
            nominal_diameter=10.0 * mm,
            pitch=1.5 * mm,
            thread_depth=18.0 * mm,
            hand='left',
            material='stainless_316',
        )
    )
    assert tap_ss.gcode_cycle == 'G74'
    assert tap_ss.cutting_torque_nm > tap_al.cutting_torque_nm

    # Tiny weak-material tap in stainless at 90% engagement triggers safety warning
    tap_risk = plan_rigid_tapping(
        RigidTapSpec(
            nominal_diameter=4.0 * mm,
            pitch=1.0 * mm,
            thread_depth=12.0 * mm,
            engagement_percent=90.0,
            material='stainless_316',
            tap_ultimate_shear_mpa=500.0,
        )
    )
    assert not tap_risk.is_safe
    assert any('Low tap torque safety factor' in w for w in tap_risk.warnings)
    assert any('High thread engagement' in w for w in tap_risk.warnings)


def test_pint_inch_mm_parity_json_and_refusals() -> None:
    tm_mm = plan_thread_milling(
        ThreadMillSpec(12.7 * mm, 1.27 * mm, 25.4 * mm, 6.35 * mm)
    )
    tm_in = plan_thread_milling(
        ThreadMillSpec(0.5 * inch, 0.05 * inch, 1.0 * inch, 0.25 * inch)
    )
    assert tm_mm.final_centerline_feed_mm_min == pytest.approx(
        tm_in.final_centerline_feed_mm_min, rel=1e-9
    )

    rt_mm = plan_rigid_tapping(RigidTapSpec(12.7 * mm, 1.27 * mm, 25.4 * mm))
    rt_in = plan_rigid_tapping(RigidTapSpec(0.5 * inch, 0.05 * inch, 1.0 * inch))
    assert rt_mm.sync_feed_mm_min == pytest.approx(rt_in.sync_feed_mm_min, rel=1e-9)
    assert rt_mm.torque_safety_factor == pytest.approx(rt_in.torque_safety_factor, rel=1e-9)

    for obj in (tm_mm, rt_mm):
        payload = json.loads(json.dumps(obj.to_dict()))
        assert isinstance(payload['gcode_lines'], list)
        assert isinstance(payload['warnings'], list)
    assert len(THREAD_MATERIALS) >= 6

    # Bare float -> TypeError; oversized cutter for internal thread -> ValueError
    with pytest.raises(TypeError):
        plan_thread_milling(ThreadMillSpec(12.0, 1.75 * mm, 15.0 * mm, 8.0 * mm))
    with pytest.raises(ValueError):
        plan_thread_milling(ThreadMillSpec(10.0 * mm, 1.5 * mm, 15.0 * mm, 9.5 * mm))
    with pytest.raises(TypeError):
        plan_rigid_tapping(RigidTapSpec(10.0, 1.5 * mm, 15.0 * mm))
    with pytest.raises(ValueError):
        plan_rigid_tapping(RigidTapSpec(10.0 * mm, 1.5 * mm, 15.0 * mm, engagement_percent=99.0))


def test_fresh_subprocess_zero_occ_qt_gl() -> None:
    code = (
        'import sys\n'
        'import kenforma.cam.thread_milling\n'
        'loaded = [m for m in sys.modules if m.startswith(("OCC", "PyQt6", "OpenGL"))]\n'
        'assert not loaded, f"Unexpected heavy imports: {loaded}"\n'
    )
    proc = subprocess.run(
        [sys.executable, '-c', code],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
