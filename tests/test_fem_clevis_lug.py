"""Tests for FEM v17 welded lug & clevis pin-joint analysis."""

from __future__ import annotations

import json
import subprocess
import sys

import pytest

from kenforma.fem.clevis_lug import (
    LUG_MATERIALS,
    ClevisLugGeometry,
    LugMaterial,
    analyze_clevis_lug,
    sweep_lug_oblique_envelope,
)
from kenforma.units import inch, mm


def test_axial_failure_modes_govern_expected_geometries() -> None:
    # 1. Narrow lug (W/D = 1.4, e/D = 2.2) -> net-section tension governs
    narrow = ClevisLugGeometry(
        hole_diameter=10.0 * mm,
        outer_width=14.0 * mm,
        edge_distance=22.0 * mm,
        lug_thickness=8.0 * mm,
    )
    res_net = analyze_clevis_lug(narrow, applied_load_n=5000.0, load_angle_deg=0.0)
    assert res_net.governing_mode == 'net_section_tension'
    assert res_net.is_acceptable
    assert any('W/D' in w for w in res_net.warnings)

    # 2. Short edge distance (e/D = 0.85, W/D = 3.0) -> shear tear-out or bearing, low e/D warning
    short_edge = ClevisLugGeometry(
        hole_diameter=10.0 * mm,
        outer_width=35.0 * mm,
        edge_distance=8.5 * mm,
        lug_thickness=8.0 * mm,
    )
    res_tear = analyze_clevis_lug(
        short_edge,
        lug_material='al_7075_t6',
        pin_material='steel_17_4ph',
        applied_load_n=5000.0,
    )
    assert res_tear.governing_mode in ('shear_tear_out', 'pin_hole_bearing')
    assert any('e/D' in w for w in res_tear.warnings)

    # 3. Generous lug (W/D = 3.5, e/D = 2.5) -> pin-hole bearing governs over net/tear-out
    generous = ClevisLugGeometry(
        hole_diameter=12.0 * mm,
        outer_width=42.0 * mm,
        edge_distance=30.0 * mm,
        lug_thickness=10.0 * mm,
    )
    res_br = analyze_clevis_lug(
        generous,
        lug_material='al_6061_t6',
        pin_material='steel_17_4ph',
        applied_load_n=10000.0,
    )
    assert res_br.governing_mode == 'pin_hole_bearing'
    assert res_br.margin_of_safety > 0.0


def test_pin_double_shear_and_pin_bending_modes() -> None:
    # Small aluminum pin in thick steel lug -> pin double shear governs
    geom_shear = ClevisLugGeometry(
        hole_diameter=10.0 * mm,
        outer_width=32.0 * mm,
        edge_distance=22.0 * mm,
        lug_thickness=14.0 * mm,
        pin_diameter=6.0 * mm,
        clevis_gap=0.0 * mm,
        clevis_ear_thickness=4.0 * mm,
    )
    res_ps = analyze_clevis_lug(
        geom_shear,
        lug_material='steel_17_4ph',
        pin_material='al_6061_t6',
        applied_load_n=8000.0,
    )
    assert res_ps.governing_mode in ('pin_double_shear', 'pin_bending')
    assert res_ps.pin_shear_ratio > res_ps.axial_ratio

    # Large clevis gap -> pin bending dominates over pin shear
    geom_bend = ClevisLugGeometry(
        hole_diameter=10.0 * mm,
        outer_width=32.0 * mm,
        edge_distance=22.0 * mm,
        lug_thickness=12.0 * mm,
        pin_diameter=8.0 * mm,
        clevis_gap=12.0 * mm,
        clevis_ear_thickness=6.0 * mm,
    )
    res_pb = analyze_clevis_lug(
        geom_bend,
        lug_material='steel_17_4ph',
        pin_material='al_6061_t6',
        applied_load_n=8000.0,
    )
    assert res_pb.governing_mode == 'pin_bending'
    assert res_pb.pin_bending_ratio > res_pb.pin_shear_ratio


def test_oblique_interaction_and_envelope_sweep() -> None:
    geom = ClevisLugGeometry(
        hole_diameter=12.0 * mm,
        outer_width=30.0 * mm,
        edge_distance=20.0 * mm,
        lug_thickness=8.0 * mm,
    )
    res45 = analyze_clevis_lug(geom, applied_load_n=12000.0, load_angle_deg=45.0)
    expected_sum = (res45.axial_ratio ** 1.6) + (res45.transverse_ratio ** 1.6)
    assert res45.oblique_interaction_sum == pytest.approx(expected_sum, rel=1e-9)
    assert res45.governing_mode == 'oblique_interaction'

    res90 = analyze_clevis_lug(geom, applied_load_n=12000.0, load_angle_deg=90.0)
    assert res90.axial_load_n == pytest.approx(0.0, abs=1e-9)
    assert res90.governing_mode == 'transverse_hoop_tension'

    env = sweep_lug_oblique_envelope(geom, applied_load_n=12000.0)
    assert len(env) == 7
    assert env[0]['load_angle_deg'] == 0.0
    assert env[-1]['load_angle_deg'] == 90.0

    # Heavy overload triggers negative MS warning
    overloaded = analyze_clevis_lug(geom, applied_load_n=250000.0, load_angle_deg=30.0)
    assert not overloaded.is_acceptable
    assert overloaded.margin_of_safety < 0.0
    assert any('Negative margin of safety' in w for w in overloaded.warnings)


def test_pint_inch_mm_parity_and_json_roundtrip() -> None:
    geom_mm = ClevisLugGeometry(
        hole_diameter=25.4 * mm,
        outer_width=63.5 * mm,
        edge_distance=38.1 * mm,
        lug_thickness=12.7 * mm,
        clevis_gap=1.27 * mm,
    )
    geom_in = ClevisLugGeometry(
        hole_diameter=1.0 * inch,
        outer_width=2.5 * inch,
        edge_distance=1.5 * inch,
        lug_thickness=0.5 * inch,
        clevis_gap=0.05 * inch,
    )
    r_mm = analyze_clevis_lug(geom_mm, applied_load_n=20000.0, load_angle_deg=30.0)
    r_in = analyze_clevis_lug(geom_in, applied_load_n=20000.0, load_angle_deg=30.0)
    assert r_mm.margin_of_safety == pytest.approx(r_in.margin_of_safety, rel=1e-9)
    assert r_mm.oblique_interaction_sum == pytest.approx(
        r_in.oblique_interaction_sum, rel=1e-9
    )

    payload = json.loads(json.dumps(r_mm.to_dict()))
    assert payload['governing_mode'] == r_mm.governing_mode
    assert isinstance(payload['warnings'], list)
    assert len(LUG_MATERIALS) >= 6
    assert LugMaterial('Custom', 500.0, 400.0, 300.0, 800.0, 600.0).to_dict()['name'] == 'Custom'


def test_validation_refusals() -> None:
    # Bare float instead of Pint Quantity -> TypeError
    bad_bare = ClevisLugGeometry(10.0, 30.0 * mm, 20.0 * mm, 8.0 * mm)
    with pytest.raises(TypeError):
        analyze_clevis_lug(bad_bare)

    # W <= D -> ValueError
    bad_w = ClevisLugGeometry(10.0 * mm, 10.0 * mm, 20.0 * mm, 8.0 * mm)
    with pytest.raises(ValueError):
        analyze_clevis_lug(bad_w)

    # e <= D/2 -> ValueError
    bad_e = ClevisLugGeometry(10.0 * mm, 30.0 * mm, 5.0 * mm, 8.0 * mm)
    with pytest.raises(ValueError):
        analyze_clevis_lug(bad_e)

    # pin > hole -> ValueError
    bad_pin = ClevisLugGeometry(
        10.0 * mm, 30.0 * mm, 20.0 * mm, 8.0 * mm, pin_diameter=12.0 * mm
    )
    with pytest.raises(ValueError):
        analyze_clevis_lug(bad_pin)

    # Invalid angle & unknown material
    good = ClevisLugGeometry(10.0 * mm, 30.0 * mm, 20.0 * mm, 8.0 * mm)
    with pytest.raises(ValueError):
        analyze_clevis_lug(good, load_angle_deg=95.0)
    with pytest.raises(ValueError):
        analyze_clevis_lug(good, lug_material='unobtanium')


def test_fresh_subprocess_zero_occ_qt_gl() -> None:
    code = (
        'import sys\n'
        'import kenforma.fem.clevis_lug\n'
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
