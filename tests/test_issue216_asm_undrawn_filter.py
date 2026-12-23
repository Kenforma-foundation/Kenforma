"""Tests for Issue #216 (assembly OCC-fallback undrawn filtering) & #224 rigid pose inverse."""

from __future__ import annotations

import math
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np
import pytest

from kenforma.geometry.step_tessellate import ImportedMeshSet, TessellationMesh
from kenforma.ui.gl._occ_mesh_fallback import filter_resolved_assembly_undrawn
from kenforma.ui.gl.viewport import KenformaGLViewport


def _dummy_mesh(feature_name: str) -> TessellationMesh:
    return TessellationMesh(
        feature_name=feature_name,
        positions=[[0.0, 0.0, 0.0], [1.0, 0.0, 0.0], [0.0, 1.0, 0.0]],
        indices=[[0, 1, 2]],
        normals=[[0.0, 0.0, 1.0]],
        bbox_si=((0.0, 0.0, 0.0), (1.0, 1.0, 0.0)),
    )


def test_filter_resolved_assembly_undrawn_clears_angled_cut_for_occ_rendered_instance() -> None:
    meshes = ImportedMeshSet(meshes=[_dummy_mesh('block_in.CylinderBlock')])
    undrawn = [
        ('block_in.WaterPort9', 'cut_extrude', 'angled datum plane'),
        ('block_in.WaterPort10', 'cut_extrude', 'angled datum plane'),
        ('block_in.NeckLoft', 'loft', 'loft not in SDF'),
        ('unrendered_cap.Port1', 'cut_extrude', 'angled datum plane'),
        ('block_in.AngledRef', 'extrude', 'sketch on angled datum plane'),
    ]
    remaining = filter_resolved_assembly_undrawn(undrawn, meshes)
    assert remaining == [
        ('unrendered_cap.Port1', 'cut_extrude', 'angled datum plane'),
        ('block_in.AngledRef', 'extrude', 'sketch on angled datum plane'),
    ]


def test_filter_resolved_assembly_undrawn_handles_nested_prefix_and_empty_meshes() -> None:
    undrawn = [
        ('sub.block_in.WaterPort9', 'cut_extrude', 'angled datum plane'),
        ('block_in.WaterPort10', 'cut_extrude', 'angled datum plane'),
        ('other.Boss1', 'extrude', 'unsupported profile'),
    ]
    assert filter_resolved_assembly_undrawn(undrawn, ImportedMeshSet()) == undrawn

    meshes = ImportedMeshSet(meshes=[_dummy_mesh('sub.block_in.BlockPart')])
    remaining = filter_resolved_assembly_undrawn(undrawn, meshes)
    assert remaining == [('other.Boss1', 'extrude', 'unsupported profile')]


def test_load_assembly_filters_occ_resolved_undrawn_notices() -> None:
    shown_notices: list[list[tuple[str, str, str]]] = []
    fake_mesh_set = ImportedMeshSet(meshes=[_dummy_mesh('block_in.BlockPart')])
    raw_undrawn = [
        ('block_in.WaterPort9', 'cut_extrude', 'angled datum plane'),
        ('missing_part.Port2', 'cut_extrude', 'angled datum plane'),
    ]

    class _StubCompiler:
        last_undrawn = list(raw_undrawn)
        last_compile_stats = None
        last_bvh_nodes = []
        last_instance_transforms = []

        def update_assembly(self, _asm, **_kw):
            return 'float scene(vec3 p) { return 1.0; }'

    class _StubCamera:
        def fit(self, *_a, **_k):
            pass

        def frame_empty_document(self):
            pass

    host = SimpleNamespace(
        _compiler=_StubCompiler(),
        _camera=_StubCamera(),
        _overlay=None,
        _would_refit=lambda _a: False,
        _first_paint_lod_wanted=lambda _a: False,
        begin_interactive_lod=lambda **_k: None,
        _show_undrawn_notice=lambda items: shown_notices.append(list(items)),
        note_tlas_changed=lambda: None,
        _rebuild_shader=lambda: None,
        update=lambda: None,
    )
    asm = SimpleNamespace(name='TestAsm', instances=[], subassemblies=[])

    with patch(
        'kenforma.ui.gl.imported_mesh.collect_assembly_imported_meshes',
        return_value=(fake_mesh_set, raw_undrawn),
    ), patch.object(KenformaGLViewport, '_release_sketch_pictures', lambda _s: None), patch.object(
        KenformaGLViewport, '_refresh_large_scene_status', lambda _s: None
    ):
        KenformaGLViewport.load_assembly(host, asm, keep_camera=True)

    assert shown_notices[-1] == [('missing_part.Port2', 'cut_extrude', 'angled datum plane')]


def test_part_pose_inverse_uses_analytic_rigid_inverse_without_lapack() -> None:
    theta = math.radians(37.0)
    c, s = math.cos(theta), math.sin(theta)
    pose = np.array(
        [
            [c, -s, 0.0, 0.125],
            [s, c, 0.0, -0.450],
            [0.0, 0.0, 1.0, 0.800],
            [0.0, 0.0, 0.0, 1.0],
        ],
        dtype=np.float64,
    )
    expected = np.linalg.inv(pose).astype(np.float32)

    host = SimpleNamespace(_part_ref=SimpleNamespace(_pose=pose), _triad_session=None)
    with patch('numpy.linalg.inv', side_effect=AssertionError('LAPACK inv must not be called on rigid pose')):
        inv = KenformaGLViewport._part_pose_inverse(host)

    assert inv.dtype == np.float32
    np.testing.assert_allclose(inv, expected, atol=1e-6)

    # Identity pose when no part is loaded also avoids LAPACK
    empty_host = SimpleNamespace(_part_ref=None, _triad_session=None)
    with patch('numpy.linalg.inv', side_effect=AssertionError('LAPACK inv must not be called on identity')):
        ident = KenformaGLViewport._part_pose_inverse(empty_host)
    np.testing.assert_allclose(ident, np.eye(4, dtype=np.float32), atol=1e-6)


def test_part_pose_inverse_falls_back_to_numpy_inv_for_non_rigid_matrix() -> None:
    scaled = np.diag([2.0, 3.0, 4.0, 1.0])
    host = SimpleNamespace(_part_ref=SimpleNamespace(_pose=scaled), _triad_session=None)
    inv = KenformaGLViewport._part_pose_inverse(host)
    np.testing.assert_allclose(inv, np.diag([0.5, 1.0 / 3.0, 0.25, 1.0]).astype(np.float32), atol=1e-6)
