"""Tests for Wave B PR B1/3: zero-copy NumPy TessellationMesh & fast OCC meshes."""

from __future__ import annotations

import math

import numpy as np
import pytest

from kenforma.geometry.step_tessellate import (
    ImportedMeshSet,
    TessellationMesh,
    _transformed_overlay_mesh,
    tessellate_shape,
)
from kenforma.ui.gl._occ_mesh_fallback import ViewportOccMesh, transform_occ_mesh
from kenforma.ui.gl.imported_mesh import packed_arrays


def _proto_occ_mesh() -> ViewportOccMesh:
    verts = np.array(
        [[0.0, 0.0, 0.0], [1.0, 0.0, 0.0], [0.0, 2.0, 0.0]],
        dtype=np.float32,
    )
    tris = np.array([[0, 1, 2]], dtype=np.int32)
    nrms = np.array([[0.0, 0.0, 1.0]], dtype=np.float32)
    return ViewportOccMesh(
        part_name='tri_part',
        content_key='k1',
        vertices_m=verts,
        indices=tris,
        normals=nrms,
        bbox_si=((0.0, 0.0, 0.0), (1.0, 2.0, 0.0)),
        source='occ',
        albedo=(0.4, 0.5, 0.6),
    )


def test_viewport_occ_mesh_to_tessellation_mesh_is_zero_copy_numpy():
    """to_tessellation_mesh() returns contiguous float32/int32 NumPy arrays with zero copy."""
    proto = _proto_occ_mesh()
    tm = proto.to_tessellation_mesh()
    assert isinstance(tm.positions, np.ndarray) and tm.positions.dtype == np.float32
    assert isinstance(tm.indices, np.ndarray) and tm.indices.dtype == np.int32
    assert isinstance(tm.normals, np.ndarray) and tm.normals.dtype == np.float32
    assert np.shares_memory(tm.positions, proto.vertices_m)
    assert np.shares_memory(tm.indices, proto.indices)
    assert np.shares_memory(tm.normals, proto.normals)
    assert tm.n_vertices == 3 and tm.n_triangles == 1 and not tm.is_empty()


def test_transform_occ_mesh_shares_prototype_indices_and_transforms_accurately():
    """Repeated transformed instances share prototype indices and match exact world coords."""
    proto = _proto_occ_mesh()
    m_id = transform_occ_mesh(proto, np.eye(4), feature_name='inst0.tri_part')
    assert m_id.indices is proto.indices
    assert np.shares_memory(m_id.positions, proto.vertices_m)

    # 90 deg rotation around X + translation (10, 20, 30)
    c, s = math.cos(math.pi / 2.0), math.sin(math.pi / 2.0)
    xf = np.array([
        [1.0, 0.0, 0.0, 10.0],
        [0.0, c, -s, 20.0],
        [0.0, s, c, 30.0],
        [0.0, 0.0, 0.0, 1.0],
    ], dtype=np.float64)
    m_rot = transform_occ_mesh(proto, xf, feature_name='inst1.tri_part')
    assert m_rot.indices is proto.indices
    assert isinstance(m_rot.positions, np.ndarray) and m_rot.positions.dtype == np.float32
    assert isinstance(m_rot.normals, np.ndarray) and m_rot.normals.dtype == np.float32
    assert m_rot.positions[2] == pytest.approx([10.0, 20.0, 32.0], abs=1e-5)
    assert m_rot.normals[0] == pytest.approx([0.0, -1.0, 0.0], abs=1e-5)
    assert m_rot.bbox_si[0] == pytest.approx((10.0, 20.0, 30.0), abs=1e-5)
    assert m_rot.bbox_si[1] == pytest.approx((11.0, 20.0, 32.0), abs=1e-5)


def test_packed_arrays_and_transformed_overlay_mesh_preserve_exact_parity():
    """Vectorized packed_arrays() and _transformed_overlay_mesh() handle ndarray & list meshes."""
    np_mesh = _proto_occ_mesh().to_tessellation_mesh()
    list_mesh = TessellationMesh(
        feature_name='list_tri',
        positions=[(0.0, 0.0, 1.0), (2.0, 0.0, 1.0), (0.0, 2.0, 1.0)],
        indices=[(0, 1, 2)],
        normals=[(0.0, 0.0, 1.0)],
        bbox_si=((0.0, 0.0, 1.0), (2.0, 2.0, 1.0)),
        albedo=(0.8, 0.2, 0.1),
    )
    packed = packed_arrays(ImportedMeshSet([np_mesh, list_mesh]))
    assert packed is not None
    pos, nrm = packed
    assert pos.shape == (6, 3) and pos.dtype == np.float32 and pos.flags.c_contiguous
    assert nrm.shape == (6, 3) and nrm.dtype == np.float32 and nrm.flags.c_contiguous
    assert pos[1] == pytest.approx([1.0, 0.0, 0.0], abs=1e-6)
    assert pos[4] == pytest.approx([2.0, 0.0, 1.0], abs=1e-6)
    assert np.allclose(nrm, [0.0, 0.0, 1.0], atol=1e-6)

    moved = _transformed_overlay_mesh(
        np_mesh, np.eye(3, dtype=np.float64), np.array([1.0, 2.0, 3.0]),
    )
    assert moved.indices is np_mesh.indices
    assert moved.albedo == np_mesh.albedo
    assert moved.positions[0] == pytest.approx([1.0, 2.0, 3.0], abs=1e-5)


@pytest.mark.occ
def test_tessellate_shape_occ_returns_numpy_backed_mesh():
    """Live OCC tessellate_shape() returns contiguous NumPy arrays ready for packed_arrays()."""
    prim = pytest.importorskip('OCC.Core.BRepPrimAPI')
    box = prim.BRepPrimAPI_MakeBox(20.0, 10.0, 5.0).Shape()
    mesh = tessellate_shape(box, deflection_mm=0.5)
    assert isinstance(mesh.positions, np.ndarray) and mesh.positions.dtype == np.float32
    assert isinstance(mesh.indices, np.ndarray) and mesh.indices.dtype == np.int32
    assert isinstance(mesh.normals, np.ndarray) and mesh.normals.dtype == np.float32
    assert mesh.n_triangles >= 12
    packed = packed_arrays(ImportedMeshSet([mesh]))
    assert packed is not None
    assert packed[0].shape == (mesh.n_triangles * 3, 3)
    assert packed[1].shape == (mesh.n_triangles * 3, 3)
