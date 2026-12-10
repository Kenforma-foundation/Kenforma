"""Tests for Curvature-Weighted Adaptive Tessellation Triangle-Budget Allocator."""

from __future__ import annotations

import pytest

from kenforma.geometry.adaptive_tess_budget import (
    FaceCurvatureSpec,
    allocate_tessellation_budget,
)


def test_curvature_weighted_budget_favors_fillets_over_planes_and_respects_vram_cap() -> None:
    faces = [
        FaceCurvatureSpec("Pad.top", "plane", area_mm2=2500.0, max_curvature_inv_mm=0.0),
        FaceCurvatureSpec("Pad.bottom", "plane", area_mm2=2500.0, max_curvature_inv_mm=0.0),
        FaceCurvatureSpec("Bore.wall", "cylinder", area_mm2=600.0, max_curvature_inv_mm=0.10),
        FaceCurvatureSpec("Fillet.r2", "torus", area_mm2=400.0, max_curvature_inv_mm=0.50, importance=1.5),
    ]
    plan = allocate_tessellation_budget(faces, vram_budget_bytes=36_000, bytes_per_triangle=36)
    assert plan.triangle_budget == 1000
    assert plan.within_budget is True
    assert plan.total_allocated_triangles <= 1000
    assert plan.estimated_vram_bytes <= 36_000

    by_id = {a.face_id: a for a in plan.allocations}
    # Planar faces stay at minimal 2 triangles
    assert by_id["Pad.top"].allocated_triangles == 2
    assert by_id["Pad.bottom"].allocated_triangles == 2
    # High-curvature fillet gets tighter deflection than planar faces
    assert by_id["Fillet.r2"].allocated_triangles > by_id["Pad.top"].allocated_triangles
    assert by_id["Fillet.r2"].linear_deflection_mm < by_id["Pad.top"].linear_deflection_mm


def test_validation_errors() -> None:
    with pytest.raises(ValueError, match="bytes_per_triangle"):
        allocate_tessellation_budget([], bytes_per_triangle=0)
    with pytest.raises(ValueError, match="Invalid FaceCurvatureSpec"):
        allocate_tessellation_budget([FaceCurvatureSpec("Bad", "plane", area_mm2=-1.0)])
