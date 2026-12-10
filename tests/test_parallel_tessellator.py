"""Tests for Multi-Threaded OCC Tessellator, Vertex Welding & Normal Smoothing."""

from __future__ import annotations

import numpy as np
import pytest

from kenforma.geometry.parallel_tessellator import (
    compute_smooth_vertex_normals,
    tessellate_shapes_parallel,
    weld_mesh_vertices,
)


def test_vertex_welding_collapses_seam_duplicates_and_smooths_normals() -> None:
    # Two adjacent triangles sharing an edge with duplicated vertices
    verts = np.array(
        [
            [0.0, 0.0, 0.0],
            [1.0, 0.0, 0.0],
            [0.0, 1.0, 0.0],
            [1.00001, 0.0, 0.0],  # duplicate of vertex 1 within 1e-4
            [1.0, 1.0, 0.0],
            [0.0, 0.99999, 0.0],  # duplicate of vertex 2 within 1e-4
        ],
        dtype=np.float32,
    )
    idx = np.array([[0, 1, 2], [3, 4, 5]], dtype=np.uint32)
    welded = weld_mesh_vertices(verts, idx, weld_tol_mm=1e-3)
    assert welded.original_vertex_count == 6
    assert welded.welded_vertex_count == 4
    assert welded.reduction_ratio == pytest.approx(2.0 / 6.0)
    assert welded.indices.shape == (2, 3)
    assert np.allclose(welded.normals, np.array([[0.0, 0.0, 1.0]], dtype=np.float32), atol=1e-5)

    nrm = compute_smooth_vertex_normals(welded.vertices, welded.indices)
    norms = np.linalg.norm(nrm, axis=1)
    assert np.allclose(norms, 1.0, atol=1e-5)


@pytest.mark.occ
def test_parallel_occ_tessellation_welds_multi_solid_compound() -> None:
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox, BRepPrimAPI_MakeCylinder
    from OCC.Core.gp import gp_Ax2, gp_Dir, gp_Pnt

    s1 = BRepPrimAPI_MakeBox(20.0, 20.0, 10.0).Shape()
    s2 = BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(40.0, 0.0, 0.0), gp_Dir(0.0, 0.0, 1.0)), 8.0, 15.0).Shape()
    rep = tessellate_shapes_parallel([s1, s2], linear_deflection=0.5, angular_deflection=0.5, max_workers=2)
    assert rep.n_solids == 2
    assert rep.n_faces >= 9
    assert rep.worker_count == 2
    assert rep.mesh.welded_vertex_count < rep.mesh.original_vertex_count
    assert rep.mesh.indices.shape[0] > 0
    assert np.allclose(np.linalg.norm(rep.mesh.normals, axis=1), 1.0, atol=1e-4)
