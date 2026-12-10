"""Tests for kenforma.tolerance.mechanism_stackup (pure-Python + NumPy, zero OCC/Qt)."""

from __future__ import annotations

import json
import math
import subprocess
import sys

import pytest

from kenforma.tolerance.mechanism_stackup import (
    FourBarToleranceResult,
    SliderCrankToleranceResult,
    analyze_four_bar_transmission,
    analyze_slider_crank_tolerance,
)
from kenforma.units import inch, mm


def test_slider_crank_tdc_exact_kinematics_and_partials() -> None:
    res = analyze_slider_crank_tolerance(
        crank_radius=25.0 * mm,
        crank_tol=0.05 * mm,
        rod_length=100.0 * mm,
        rod_tol=0.10 * mm,
        crank_angle_deg=0.0,
        angle_tol_deg=0.2,
        samples=4000,
        seed=42,
    )
    assert isinstance(res, SliderCrankToleranceResult)
    assert res.nominal_position_mm == pytest.approx(125.0, abs=1e-12)
    assert res.dx_dr == pytest.approx(1.0, abs=1e-12)
    assert res.dx_dL == pytest.approx(1.0, abs=1e-12)
    assert res.dx_dtheta_mm_per_rad == pytest.approx(0.0, abs=1e-12)
    assert res.dx_dtheta_mm_per_deg == pytest.approx(0.0, abs=1e-12)
    expected_rss = math.hypot(0.05, 0.10)
    assert res.rss_3sigma_mm == pytest.approx(expected_rss, rel=1e-12)
    assert res.variance_contributions_pct['crank_angle'] == pytest.approx(0.0, abs=1e-12)
    assert sum(res.variance_contributions_pct.values()) == pytest.approx(100.0, abs=1e-9)


def test_slider_crank_bdc_exact_kinematics_and_partials() -> None:
    res = analyze_slider_crank_tolerance(
        crank_radius=30.0 * mm,
        crank_tol=0.06 * mm,
        rod_length=120.0 * mm,
        rod_tol=0.08 * mm,
        crank_angle_deg=180.0,
        angle_tol_deg=0.1,
        samples=4000,
        seed=7,
    )
    assert res.nominal_position_mm == pytest.approx(90.0, abs=1e-12)
    assert res.dx_dr == pytest.approx(-1.0, abs=1e-12)
    assert res.dx_dL == pytest.approx(1.0, abs=1e-12)
    assert res.dx_dtheta_mm_per_rad == pytest.approx(0.0, abs=1e-12)
    assert res.rss_3sigma_mm == pytest.approx(math.hypot(0.06, 0.08), rel=1e-12)


def test_slider_crank_rss_vs_monte_carlo_and_finite_diff_partials() -> None:
    r, l_len, th = 40.0, 140.0, 60.0
    res = analyze_slider_crank_tolerance(
        crank_radius=r * mm,
        crank_tol=0.05 * mm,
        rod_length=l_len * mm,
        rod_tol=0.08 * mm,
        crank_angle_deg=th,
        angle_tol_deg=0.15,
        samples=10000,
        seed=123,
    )
    h = 1e-6

    def _x(rv: float, lv: float, th_deg: float) -> float:
        rad = math.radians(th_deg)
        return rv * math.cos(rad) + math.sqrt(lv * lv - (rv * math.sin(rad)) ** 2)

    fd_r = (_x(r + h, l_len, th) - _x(r - h, l_len, th)) / (2.0 * h)
    fd_l = (_x(r, l_len + h, th) - _x(r, l_len - h, th)) / (2.0 * h)
    fd_th_deg = (_x(r, l_len, th + h) - _x(r, l_len, th - h)) / (2.0 * h)

    assert res.dx_dr == pytest.approx(fd_r, rel=1e-7)
    assert res.dx_dL == pytest.approx(fd_l, rel=1e-7)
    assert res.dx_dtheta_mm_per_deg == pytest.approx(fd_th_deg, rel=1e-7)

    assert res.valid_samples == 10000
    assert res.mc_mean_mm == pytest.approx(res.nominal_position_mm, abs=5e-3)
    assert res.mc_3sigma_mm == pytest.approx(res.rss_3sigma_mm, rel=0.06)
    assert res.mc_min_mm < res.mc_mean_mm < res.mc_max_mm

    res_repeat = analyze_slider_crank_tolerance(
        crank_radius=r * mm,
        crank_tol=0.05 * mm,
        rod_length=l_len * mm,
        rod_tol=0.08 * mm,
        crank_angle_deg=th,
        angle_tol_deg=0.15,
        samples=10000,
        seed=123,
    )
    assert res_repeat.mc_mean_mm == res.mc_mean_mm
    assert res_repeat.mc_std_mm == res.mc_std_mm


def test_four_bar_grashof_and_loop_closure_and_transmission_bounds() -> None:
    l1, l2, l3, l4, th2 = 100.0, 40.0, 90.0, 70.0, 60.0
    res = analyze_four_bar_transmission(
        ground_len=l1 * mm,
        crank_len=l2 * mm,
        coupler_len=l3 * mm,
        rocker_len=l4 * mm,
        crank_angle_deg=th2,
        link_tols_mm=(0.05, 0.05, 0.10, 0.05),
        samples=6000,
        seed=42,
    )
    assert isinstance(res, FourBarToleranceResult)
    assert res.is_grashof is True
    assert res.grashof_type == 'crank-rocker'
    assert res.grashof_margin_mm == pytest.approx((90.0 + 70.0) - (40.0 + 100.0), abs=1e-12)
    assert 0.0 < res.nominal_transmission_angle_deg < 180.0

    # Verify vector loop closure to machine precision
    r2 = math.radians(th2)
    r3 = math.radians(res.nominal_theta3_deg)
    r4 = math.radians(res.nominal_theta4_deg)
    assert l2 * math.cos(r2) + l3 * math.cos(r3) == pytest.approx(l1 + l4 * math.cos(r4), abs=1e-10)
    assert l2 * math.sin(r2) + l3 * math.sin(r3) == pytest.approx(l4 * math.sin(r4), abs=1e-10)

    # Verify transmission angle via law of cosines
    d_sq = l1 * l1 + l2 * l2 - 2.0 * l1 * l2 * math.cos(r2)
    expected_mu = math.degrees(math.acos((l3 * l3 + l4 * l4 - d_sq) / (2.0 * l3 * l4)))
    assert res.nominal_transmission_angle_deg == pytest.approx(expected_mu, abs=1e-10)

    # MC vs RSS agreement and sensitivity ranking
    assert res.valid_samples == 6000
    assert 3.0 * res.mc_theta4_std_deg == pytest.approx(res.rss_theta4_3sigma_deg, rel=0.07)
    assert 3.0 * res.mc_mu_std_deg == pytest.approx(res.rss_mu_3sigma_deg, rel=0.07)
    assert sum(res.theta4_variance_contributions_pct.values()) == pytest.approx(100.0, abs=1e-9)
    assert len(res.sensitivity_ranking) == 4
    top_link = res.sensitivity_ranking[0]
    assert res.theta4_variance_contributions_pct[top_link] == max(
        res.theta4_variance_contributions_pct.values()
    )


@pytest.mark.parametrize(
    ('links', 'expected_grashof', 'expected_type'),
    [
        ((40.0, 80.0, 90.0, 70.0), True, 'double-crank'),
        ((100.0, 70.0, 40.0, 90.0), True, 'double-rocker'),
        ((100.0, 50.0, 80.0, 70.0), True, 'change-point'),
        ((100.0, 60.0, 70.0, 80.0), False, 'non-grashof'),
    ],
)
def test_four_bar_grashof_classifications(
    links: tuple[float, float, float, float],
    expected_grashof: bool,
    expected_type: str,
) -> None:
    res = analyze_four_bar_transmission(
        ground_len=links[0] * mm,
        crank_len=links[1] * mm,
        coupler_len=links[2] * mm,
        rocker_len=links[3] * mm,
        crank_angle_deg=90.0,
        link_tols_mm={'ground': 0.02, 'crank': 0.02, 'coupler': 0.02, 'rocker': 0.02},
        samples=500,
        seed=11,
    )
    assert res.is_grashof is expected_grashof
    assert res.grashof_type == expected_type


def test_inch_mm_pint_parity_and_json_roundtrip() -> None:
    sc_mm = analyze_slider_crank_tolerance(
        crank_radius=25.4 * mm,
        crank_tol=0.254 * mm,
        rod_length=101.6 * mm,
        rod_tol=0.508 * mm,
        crank_angle_deg=45.0,
        angle_tol_deg=0.1,
        samples=1000,
        seed=99,
    )
    sc_in = analyze_slider_crank_tolerance(
        crank_radius=1.0 * inch,
        crank_tol=0.01 * inch,
        rod_length=4.0 * inch,
        rod_tol=0.02 * inch,
        crank_angle_deg=45.0,
        angle_tol_deg=0.1,
        samples=1000,
        seed=99,
    )
    assert sc_in.nominal_position_mm == pytest.approx(sc_mm.nominal_position_mm, rel=1e-12)
    assert sc_in.rss_3sigma_mm == pytest.approx(sc_mm.rss_3sigma_mm, rel=1e-12)
    assert sc_in.mc_mean_mm == pytest.approx(sc_mm.mc_mean_mm, rel=1e-12)
    assert json.loads(json.dumps(sc_in.to_dict()))['nominal_position_mm'] == pytest.approx(
        sc_mm.nominal_position_mm, rel=1e-12
    )

    fb_mm = analyze_four_bar_transmission(
        ground_len=101.6 * mm,
        crank_len=50.8 * mm,
        coupler_len=101.6 * mm,
        rocker_len=76.2 * mm,
        crank_angle_deg=75.0,
        link_tols_mm=(0.0254, 0.0254, 0.0254, 0.0254),
        samples=1000,
        seed=55,
    )
    fb_in = analyze_four_bar_transmission(
        ground_len=4.0 * inch,
        crank_len=2.0 * inch,
        coupler_len=4.0 * inch,
        rocker_len=3.0 * inch,
        crank_angle_deg=75.0,
        link_tols_mm=(0.001 * inch, 0.001 * inch, 0.001 * inch, 0.001 * inch),
        samples=1000,
        seed=55,
    )
    assert fb_in.nominal_theta4_deg == pytest.approx(fb_mm.nominal_theta4_deg, rel=1e-12)
    assert fb_in.nominal_transmission_angle_deg == pytest.approx(
        fb_mm.nominal_transmission_angle_deg, rel=1e-12
    )
    assert fb_in.mc_theta4_mean_deg == pytest.approx(fb_mm.mc_theta4_mean_deg, rel=1e-12)
    fb_payload = json.loads(json.dumps(fb_in.to_dict()))
    assert fb_payload['grashof_type'] == fb_mm.grashof_type
    assert fb_payload['sensitivity_ranking'] == list(fb_mm.sensitivity_ranking)


def test_refusals_invalid_types_and_geometry() -> None:
    # Bare floats rejected with TypeError
    with pytest.raises(TypeError):
        analyze_slider_crank_tolerance(25.0, 0.05 * mm, 100.0 * mm, 0.1 * mm, 30.0)
    with pytest.raises(TypeError):
        analyze_four_bar_transmission(100.0, 40.0 * mm, 90.0 * mm, 70.0 * mm, 60.0, (0.1,) * 4)
    with pytest.raises(TypeError):
        analyze_four_bar_transmission(
            100.0 * mm, 40.0 * mm, 90.0 * mm, 70.0 * mm, 60.0, 0.1  # type: ignore[arg-type]
        )

    # Rod <= crank rejected with ValueError
    with pytest.raises(ValueError, match='strictly greater'):
        analyze_slider_crank_tolerance(50.0 * mm, 0.05 * mm, 50.0 * mm, 0.05 * mm, 30.0)

    # Negative tolerances and too few samples rejected
    with pytest.raises(ValueError, match='>= 0'):
        analyze_slider_crank_tolerance(20.0 * mm, -0.05 * mm, 80.0 * mm, 0.05 * mm, 30.0)
    with pytest.raises(ValueError, match='>= 10'):
        analyze_slider_crank_tolerance(20.0 * mm, 0.05 * mm, 80.0 * mm, 0.05 * mm, 30.0, samples=5)

    # Unclosed 4-bar configuration rejected
    with pytest.raises(ValueError, match='does not close'):
        analyze_four_bar_transmission(
            ground_len=200.0 * mm,
            crank_len=20.0 * mm,
            coupler_len=30.0 * mm,
            rocker_len=40.0 * mm,
            crank_angle_deg=90.0,
            link_tols_mm=(0.05, 0.05, 0.05, 0.05),
        )

    # Wrong length link_tols_mm rejected
    with pytest.raises(ValueError, match='4 entries'):
        analyze_four_bar_transmission(
            ground_len=100.0 * mm,
            crank_len=40.0 * mm,
            coupler_len=90.0 * mm,
            rocker_len=70.0 * mm,
            crank_angle_deg=60.0,
            link_tols_mm=(0.05, 0.05),
        )


def test_zero_occ_qt_opengl_import_hygiene() -> None:
    code = (
        'import sys; '
        'import kenforma.tolerance.mechanism_stackup as m; '
        'bad = [k for k in sys.modules if k.startswith(("OCC", "PyQt", "OpenGL"))]; '
        'assert not bad, f"Unexpected heavy imports: {bad}"; '
        'assert hasattr(m, "analyze_slider_crank_tolerance")'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr or proc.stdout
