"""Tests for kenforma.fem.api579_fad (API 579 Option-1 FAD & Leak-Before-Break)."""

from __future__ import annotations

import json
import subprocess
import sys

import pytest

from kenforma.fem.api579_fad import (
    FADAssessmentSpec,
    LBBSpec,
    analyze_api579_fad,
    analyze_leak_before_break,
    api579_option1_kr_limit,
)
from kenforma.units import mm


def test_option1_fad_locus_monotone_and_cutoff() -> None:
    k0 = api579_option1_kr_limit(0.0, 1.25)
    k05 = api579_option1_kr_limit(0.5, 1.25)
    k10 = api579_option1_kr_limit(1.0, 1.25)
    k_over = api579_option1_kr_limit(1.30, 1.25)
    assert k0 == pytest.approx(1.0, rel=1e-9)
    assert 0.0 < k10 < k05 < k0
    assert k_over == 0.0


def test_fad_through_wall_and_surface_crack_pass_and_fail() -> None:
    safe_surf = analyze_api579_fad(FADAssessmentSpec(
        crack_type='surface_semi_elliptical',
        wall_thickness=20.0 * mm,
        crack_half_length=15.0 * mm,
        crack_depth=4.0 * mm,
        primary_membrane_mpa=140.0,
        primary_bending_mpa=25.0,
        secondary_stress_mpa=40.0,
        yield_strength_mpa=350.0,
        uts_mpa=520.0,
        fracture_toughness_mpa_sqrt_m=110.0,
    ))
    assert safe_surf.is_acceptable is True
    assert safe_surf.reserve_factor > 1.0
    assert safe_surf.k_r < safe_surf.k_r_limit
    payload = json.loads(json.dumps(safe_surf.to_dict()))
    assert payload['is_acceptable'] is True

    overloaded = analyze_api579_fad(FADAssessmentSpec(
        crack_type='through_wall',
        wall_thickness=12.0 * mm,
        crack_half_length=60.0 * mm,
        primary_membrane_mpa=260.0,
        yield_strength_mpa=350.0,
        uts_mpa=500.0,
        fracture_toughness_mpa_sqrt_m=60.0,
        cylinder_radius=300.0 * mm,
    ))
    assert overloaded.folias_bulging_mt > 1.0
    assert overloaded.is_acceptable is False
    assert overloaded.reserve_factor < 1.0


def test_leak_before_break_tough_vs_brittle_pipe() -> None:
    tough = analyze_leak_before_break(LBBSpec(
        cylinder_radius=250.0 * mm,
        wall_thickness=15.0 * mm,
        internal_pressure_mpa=6.0,
        yield_strength_mpa=350.0,
        uts_mpa=520.0,
        fracture_toughness_mpa_sqrt_m=150.0,
        detectable_leak_rate_lpm=3.8,
    ))
    brittle = analyze_leak_before_break(LBBSpec(
        cylinder_radius=250.0 * mm,
        wall_thickness=15.0 * mm,
        internal_pressure_mpa=6.0,
        yield_strength_mpa=350.0,
        uts_mpa=520.0,
        fracture_toughness_mpa_sqrt_m=28.0,
        detectable_leak_rate_lpm=3.8,
    ))
    assert tough.passes_lbb is True
    assert tough.lbb_length_ratio >= 2.0
    assert brittle.critical_crack_length_2c_mm < tough.critical_crack_length_2c_mm
    assert brittle.lbb_length_ratio < tough.lbb_length_ratio
    payload = json.loads(json.dumps(tough.to_dict()))
    assert payload['passes_lbb'] is True


def test_validation_refuses_bare_numbers_and_deep_surface_crack() -> None:
    with pytest.raises(TypeError, match='length Quantity'):
        analyze_api579_fad(FADAssessmentSpec('through_wall', 20.0, 10.0 * mm, 100.0, 350.0, 500.0, 100.0))
    with pytest.raises(ValueError, match='crack_depth'):
        analyze_api579_fad(FADAssessmentSpec(
            'surface_semi_elliptical', 20.0 * mm, 10.0 * mm, 100.0, 350.0, 500.0, 100.0, crack_depth=25.0 * mm,
        ))


def test_zero_occ_qt_opengl_import_hygiene() -> None:
    code = (
        'import sys; '
        'import kenforma.fem.api579_fad as m; '
        'bad = [k for k in sys.modules if k.startswith(("OCC", "PyQt", "OpenGL"))]; '
        'assert not bad, f"Unexpected heavy imports: {bad}"; '
        'assert hasattr(m, "analyze_leak_before_break")'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr or proc.stdout
