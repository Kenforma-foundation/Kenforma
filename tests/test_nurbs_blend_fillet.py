"""Tests for rolling-ball and G2/G3 variable-radius NURBS blend surfaces."""

from __future__ import annotations

from pathlib import Path

import pytest

from kenforma.features.nurbs_blend_fillet import (
    BlendContinuity,
    TrimmedPatchPairSpec,
    VariableRadiusLaw,
    build_nurbs_blend_fillet,
)


@pytest.mark.parametrize(
    "continuity",
    [BlendContinuity.G1_ROLLING_BALL, BlendContinuity.G2_CURVATURE, BlendContinuity.G3_TORSION],
)
def test_blend_continuity_modes_and_variable_radius(continuity: BlendContinuity) -> None:
    spec = TrimmedPatchPairSpec(
        spine_length_mm=60.0,
        dihedral_angle_deg=90.0,
        continuity=continuity,
        radius_law=VariableRadiusLaw(r_start_mm=3.0, r_end_mm=9.0, law_type="cubic_s"),
    )
    res = build_nurbs_blend_fillet(spec, build_occ=False)
    assert res.surface_area_mm2 > 200.0
    assert res.rail_left_length_mm > 60.0
    assert abs(res.rail_left_length_mm - res.rail_right_length_mm) < 1e-6
    assert res.max_g1_angle_err_deg < 1e-4
    assert abs(res.min_radius_mm - 3.0) < 1e-9
    assert abs(res.max_radius_mm - 9.0) < 1e-9
    if continuity in (BlendContinuity.G2_CURVATURE, BlendContinuity.G3_TORSION):
        # Collinear boundary control legs yield exact zero boundary curvature
        assert res.max_g2_curvature_ratio_err < 1e-9


def test_radius_laws_and_determinism() -> None:
    lin = VariableRadiusLaw(2.0, 6.0, law_type="linear")
    quad = VariableRadiusLaw(2.0, 6.0, r_mid_mm=8.0, law_type="quadratic")
    assert abs(lin.evaluate(0.5) - 4.0) < 1e-9
    assert abs(quad.evaluate(0.5) - 6.0) < 1e-9

    spec = TrimmedPatchPairSpec(radius_law=quad)
    r1 = build_nurbs_blend_fillet(spec)
    r2 = build_nurbs_blend_fillet(spec)
    assert r1.sha256 == r2.sha256

    with pytest.raises(ValueError):
        VariableRadiusLaw(-1.0, 4.0)
    with pytest.raises(ValueError):
        TrimmedPatchPairSpec(dihedral_angle_deg=10.0)


@pytest.mark.occ
def test_nurbs_blend_occ_bspline_and_step_export(tmp_path: Path) -> None:
    spec = TrimmedPatchPairSpec(
        spine_length_mm=50.0,
        dihedral_angle_deg=100.0,
        continuity=BlendContinuity.G2_CURVATURE,
        radius_law=VariableRadiusLaw(4.0, 7.0, law_type="cubic_s"),
        n_u=9,
        n_v=7,
    )
    step_out = tmp_path / "nurbs_blend.step"
    res = build_nurbs_blend_fillet(spec, build_occ=True, step_path=str(step_out))
    assert res.occ_face is not None
    assert res.occ_valid is True
    assert res.step_exported is True
    assert step_out.exists() and step_out.stat().st_size > 400
