"""Tests for deterministic triangle-mesh repair pipeline."""

from __future__ import annotations

import pytest

from kenforma.export.mesh_repair_pipeline import repair_triangle_mesh


def test_repair_welds_removes_degenerates_fills_hole_and_unifies_winding() -> None:
    # Unit tetrahedron (10x10x10) with duplicated vertex, degenerate tri, flipped tri, and 1 missing face!
    verts = [
        (0.0, 0.0, 0.0),
        (10.0, 0.0, 0.0),
        (0.0, 10.0, 0.0),
        (0.0, 0.0, 10.0),
        (0.0, 0.0, 10.00001),  # duplicate of vertex 3 within weld_tol=1e-4
    ]
    tris = [
        (0, 2, 1),
        (0, 1, 4),
        (2, 1, 3),  # intentionally flipped winding!
        # missing face (2, 0, 3) -> creates 1 triangular hole!
        (0, 0, 1),  # degenerate triangle!
    ]
    rep = repair_triangle_mesh(verts, tris, weld_tol_mm=1e-4, fill_holes=True)
    assert rep.welded_vertex_count == 1
    assert rep.removed_degenerate_count == 1
    assert rep.holes_filled == 1
    assert rep.non_manifold_edge_count == 0
    assert rep.naked_edge_count == 0
    assert rep.is_watertight is True
    assert abs(rep.signed_volume_mm3 - (1000.0 / 6.0)) < 1e-2


def test_repair_determinism_and_validation() -> None:
    verts = [(0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0)]
    tris = [(0, 2, 1), (0, 1, 3), (1, 2, 3), (2, 0, 3)]
    r1 = repair_triangle_mesh(verts, tris)
    r2 = repair_triangle_mesh(verts, tris)
    assert r1.sha256 == r2.sha256
    assert r1.is_watertight is True

    with pytest.raises(ValueError):
        repair_triangle_mesh([], tris)
