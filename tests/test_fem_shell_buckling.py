"""Tests for kenforma.fem.shell_buckling (NASA SP-8007 cylinder & stiffened panel)."""

from __future__ import annotations

import json
import math
import subprocess
import sys

import pytest

from kenforma.fem.shell_buckling import (
    CylinderShellSpec,
    StiffenedPanelSpec,
    analyze_cylindrical_shell_buckling,
    analyze_stiffened_skin_panel,
    nasa_sp8007_axial_knockdown,
)
from kenforma.units import mm


def test_nasa_sp8007_knockdown_monotone_with_r_over_t() -> None:
    g100 = nasa_sp8007_axial_knockdown(100.0)
    g500 = nasa_sp8007_axial_knockdown(500.0)
    g1500 = nasa_sp8007_axial_knockdown(1500.0)
    expected_100 = 1.0 - 0.901 * (1.0 - math.exp(-10.0 / 16.0))
    assert g100 == pytest.approx(expected_100, rel=1e-9)
    assert 0.099 < g1500 < g500 < g100 < 1.0


def test_cylindrical_shell_combined_interaction_pass_and_fail() -> None:
    safe = analyze_cylindrical_shell_buckling(CylinderShellSpec(
        radius=500.0 * mm, thickness=4.0 * mm, length=1200.0 * mm,
        axial_load_n=250_000.0, bending_moment_nm=40_000.0,
        torque_nm=30_000.0, external_pressure_mpa=0.05,
    ))
    assert safe.passes_buckling is True
    assert safe.gamma_bending > safe.gamma_axial
    assert safe.interaction_index < 1.0
    assert safe.reserve_factor > 1.0
    assert safe.margin_of_safety > 0.0
    payload = json.loads(json.dumps(safe.to_dict()))
    assert payload['passes_buckling'] is True

    overloaded = analyze_cylindrical_shell_buckling(CylinderShellSpec(
        radius=500.0 * mm, thickness=2.0 * mm, length=1200.0 * mm,
        axial_load_n=900_000.0, bending_moment_nm=200_000.0,
        torque_nm=150_000.0, external_pressure_mpa=0.20,
    ))
    assert overloaded.passes_buckling is False
    assert overloaded.interaction_index > 1.0
    assert overloaded.margin_of_safety < 0.0


def test_external_pressure_and_torsion_buckling_scaling() -> None:
    short_cyl = analyze_cylindrical_shell_buckling(CylinderShellSpec(
        radius=400.0 * mm, thickness=3.0 * mm, length=600.0 * mm, external_pressure_mpa=0.05,
    ))
    long_cyl = analyze_cylindrical_shell_buckling(CylinderShellSpec(
        radius=400.0 * mm, thickness=3.0 * mm, length=2400.0 * mm, external_pressure_mpa=0.05,
    ))
    assert short_cyl.critical_ext_pressure_mpa > long_cyl.critical_ext_pressure_mpa
    assert short_cyl.critical_torsion_stress_mpa > long_cyl.critical_torsion_stress_mpa


def test_stiffened_skin_panel_curved_vs_flat_and_euler_johnson() -> None:
    flat = analyze_stiffened_skin_panel(StiffenedPanelSpec(
        panel_length=500.0 * mm, stringer_spacing=150.0 * mm, skin_thickness=1.8 * mm,
        stringer_flange_width=25.0 * mm, stringer_thickness=2.2 * mm,
        stringer_area_mm2=240.0, stringer_radius_gyration=12.0 * mm,
        running_load_nx_n_per_mm=220.0,
    ))
    curved = analyze_stiffened_skin_panel(StiffenedPanelSpec(
        panel_length=500.0 * mm, stringer_spacing=150.0 * mm, skin_thickness=1.8 * mm,
        stringer_flange_width=25.0 * mm, stringer_thickness=2.2 * mm,
        stringer_area_mm2=240.0, stringer_radius_gyration=12.0 * mm,
        running_load_nx_n_per_mm=220.0, curvature_radius=1800.0 * mm,
    ))
    assert flat.is_curved is False and curved.is_curved is True
    assert curved.skin_buckling_mpa > flat.skin_buckling_mpa
    assert flat.column_regime == 'johnson'
    assert flat.passes_design is True
    payload = json.loads(json.dumps(curved.to_dict()))
    assert payload['passes_design'] is True

    slender = analyze_stiffened_skin_panel(StiffenedPanelSpec(
        panel_length=1800.0 * mm, stringer_spacing=150.0 * mm, skin_thickness=1.8 * mm,
        stringer_flange_width=25.0 * mm, stringer_thickness=2.2 * mm,
        stringer_area_mm2=240.0, stringer_radius_gyration=10.0 * mm,
        running_load_nx_n_per_mm=220.0,
    ))
    assert slender.column_regime == 'euler'
    assert slender.column_allowable_mpa < flat.column_allowable_mpa


def test_validation_rejects_bare_numbers_and_thick_shells() -> None:
    with pytest.raises(TypeError, match='length Quantity'):
        analyze_cylindrical_shell_buckling(CylinderShellSpec(500.0, 4.0 * mm, 1200.0 * mm))
    with pytest.raises(ValueError, match='R/t >= 5.0'):
        analyze_cylindrical_shell_buckling(CylinderShellSpec(20.0 * mm, 10.0 * mm, 200.0 * mm))
    with pytest.raises(ValueError, match='skin_edge_condition'):
        analyze_stiffened_skin_panel(StiffenedPanelSpec(
            500.0 * mm, 150.0 * mm, 1.8 * mm, 25.0 * mm, 2.2 * mm,
            240.0, 12.0 * mm, 200.0, skin_edge_condition='invalid',
        ))


def test_zero_occ_qt_opengl_import_hygiene() -> None:
    code = (
        'import sys; '
        'import kenforma.fem.shell_buckling as m; '
        'bad = [k for k in sys.modules if k.startswith(("OCC", "PyQt", "OpenGL"))]; '
        'assert not bad, f"Unexpected heavy imports: {bad}"; '
        'assert hasattr(m, "analyze_cylindrical_shell_buckling")'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr or proc.stdout
