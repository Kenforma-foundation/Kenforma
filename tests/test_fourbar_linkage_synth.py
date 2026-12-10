"""Tests for planar 4-bar and slider-crank kinematic synthesis."""

from __future__ import annotations

import pytest

from kenforma.assembly.fourbar_linkage_synth import (
    FourBarSpec,
    GrashofClass,
    analyze_fourbar_kinematics,
    analyze_slider_crank,
    classify_grashof,
    synthesize_freudenstein_3pt,
)


def test_crank_rocker_grashof_and_transmission_angle() -> None:
    spec = FourBarSpec(
        a_crank_mm=25.0,
        b_coupler_mm=85.0,
        c_rocker_mm=65.0,
        d_ground_mm=90.0,
        coupler_pt_r_mm=45.0,
        coupler_pt_alpha_deg=20.0,
    )
    g_cls, is_g = classify_grashof(spec)
    assert g_cls == GrashofClass.CRANK_ROCKER
    assert is_g is True

    res = analyze_fourbar_kinematics(spec, n_steps=72)
    assert res.valid_samples == 72
    assert res.transmission_angle_ok is True
    assert res.min_transmission_angle_deg >= 35.0
    assert res.rocker_sweep_deg > 30.0
    assert len(res.coupler_curve_xy_mm) == 72


def test_freudenstein_3pt_and_slider_crank() -> None:
    synth = synthesize_freudenstein_3pt((30.0, 60.0, 90.0), (50.0, 75.0, 105.0), d_ground_mm=100.0)
    assert synth.a_crank_mm > 0.0 and synth.b_coupler_mm > 0.0 and synth.c_rocker_mm > 0.0

    sc1 = analyze_slider_crank(r_crank_mm=30.0, l_rod_mm=120.0, offset_e_mm=0.0)
    sc2 = analyze_slider_crank(r_crank_mm=30.0, l_rod_mm=120.0, offset_e_mm=0.0)
    assert sc1.sha256 == sc2.sha256
    assert abs(sc1.stroke_mm - 60.0) < 1e-6
    assert sc1.is_valid_crank_rotation is True
    assert sc1.max_pressure_angle_deg < 20.0

    with pytest.raises(ValueError):
        FourBarSpec(-1.0, 10.0, 10.0, 10.0)
