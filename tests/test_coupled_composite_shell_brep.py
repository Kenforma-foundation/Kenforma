"""Tests for live OCC B-Rep composite CLT (ABD stiffness), Tsai-Wu & ILSS engine."""
from __future__ import annotations

import pytest

from kenforma.fem.coupled_composite_shell_brep import (
    analyze_brep_composite_shell,
    evaluate_composite_layup,
)


def test_zero_occ_quasi_isotropic_clt_and_tsai_wu() -> None:
    qi = evaluate_composite_layup(
        ply_angles_deg=(0.0, 45.0, -45.0, 90.0, 90.0, -45.0, 45.0, 0.0),
        nx_n_per_mm=200.0,
        shear_v_n_per_mm=25.0,
    )
    assert abs(qi.a11_n_per_mm - qi.a22_n_per_mm) < 1e-3
    assert qi.ex_eff_mpa > 50000.0
    assert qi.fpf_reserve_factor > 1.5
    assert qi.ilss_sf > 1.5
    assert qi.passed is True


@pytest.mark.occ
def test_live_occ_cylindrical_fuselage_shell_clt() -> None:
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeCylinder

    shell_body = BRepPrimAPI_MakeCylinder(150.0, 300.0).Shape()
    rep = analyze_brep_composite_shell(
        shell_body,
        ply_angles_deg=(0.0, 45.0, -45.0, 90.0, 90.0, -45.0, 45.0, 0.0),
        nx_n_per_mm=150.0,
        shear_v_n_per_mm=15.0,
    )
    assert rep.min_curvature_radius_mm is not None
    assert abs(rep.min_curvature_radius_mm - 150.0) < 1e-2
    assert rep.shell_area_mm2 > 200000.0
    assert rep.laminate_mass_kg > 0.3
    assert rep.passed is True
