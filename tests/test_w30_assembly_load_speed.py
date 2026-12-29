"""Tests for Wave 30 PR 2/2: parallel unique-part OCC tessellation & single-pass load_assembly."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import patch

import numpy as np

from kenforma.geometry.step_tessellate import ImportedMeshSet, TessellationMesh
from kenforma.ui.gl._occ_assembly_parallel import (
    predict_assembly_occ_instances,
    tessellate_unique_parts_parallel,
)
from kenforma.ui.gl._occ_mesh_fallback import ViewportOccMesh, collect_assembly_occ_fallback
from kenforma.ui.gl.viewport import KenformaGLViewport


def _dummy_tess_mesh(feature_name: str) -> TessellationMesh:
    return TessellationMesh(
        feature_name=feature_name,
        positions=[[0.0, 0.0, 0.0], [1.0, 0.0, 0.0], [0.0, 1.0, 0.0]],
        indices=[[0, 1, 2]],
        normals=[[0.0, 0.0, 1.0]],
        bbox_si=((0.0, 0.0, 0.0), (1.0, 1.0, 0.0)),
    )


def _dummy_occ_mesh(name: str, key: str) -> ViewportOccMesh:
    return ViewportOccMesh(
        part_name=name,
        content_key=key,
        vertices_m=np.array([[0.0, 0.0, 0.0], [0.1, 0.0, 0.0], [0.0, 0.1, 0.0]], dtype=np.float32),
        indices=np.array([[0, 1, 2]], dtype=np.int32),
        normals=np.array([[0.0, 0.0, 1.0]], dtype=np.float32),
        bbox_si=((0.0, 0.0, 0.0), (0.1, 0.1, 0.0)),
        source='occ',
    )


def _make_part(name: str, kinds: list[str]) -> SimpleNamespace:
    return SimpleNamespace(
        name=name,
        features=[SimpleNamespace(name=f'F{i}', kind=k, suppressed=False) for i, k in enumerate(kinds)],
    )


def _make_inst(name: str, part: SimpleNamespace) -> SimpleNamespace:
    return SimpleNamespace(
        name=name, part=part, transform=np.eye(4),
        suppressed=False, hidden=False, visible=True, transparency=1.0,
    )


def test_predict_assembly_occ_instances_detects_complex_and_native_mesh_leaves() -> None:
    asm = SimpleNamespace(
        name='Vehicle',
        instances=[
            _make_inst('eng_0', _make_part('Engine', ['extrude'] * 20)),
            _make_inst('brk_0', _make_part('ImportedBracket', ['import_step'])),
            _make_inst('spc_0', _make_part('Spacer', ['extrude', 'fillet'])),
        ],
        subassemblies=[],
    )
    with patch('kenforma.ui.gl._viewport_mesh_disk_cache._occ_available_cached', return_value=True):
        assert predict_assembly_occ_instances(asm) == frozenset({'eng_0', 'brk_0'})


def test_parallel_unique_part_tessellation_deduplicates_and_preserves_leaf_order() -> None:
    part_a = _make_part('Wheel', ['import_step'])
    part_b = _make_part('Chassis', ['import_step'])
    part_c = _make_part('Hood', ['subd_hull'])
    asm = SimpleNamespace(
        name='Car',
        instances=[
            _make_inst('wheel_fl', part_a),
            _make_inst('chassis', part_b),
            _make_inst('wheel_fr', part_a),
            _make_inst('hood', part_c),
        ],
        subassemblies=[],
    )
    calls: list[str] = []

    def _fake_tess(part, *, linear_deflection_mm=None):
        calls.append(part.name)
        return _dummy_occ_mesh(part.name, f'key:{part.name}')

    with patch('kenforma.ui.gl._occ_mesh_fallback._content_key_for_part', side_effect=lambda p: f'key:{p.name}'), patch(
        'kenforma.ui.gl._occ_mesh_fallback.tessellate_part_for_viewport', side_effect=_fake_tess
    ):
        mesh_set, remaining = collect_assembly_occ_fallback(asm, (), linear_deflection_mm=0.5)

    assert remaining == []
    assert sorted(calls) == ['Chassis', 'Hood', 'Wheel']
    assert [m.feature_name for m in mesh_set.meshes] == [
        'wheel_fl.Wheel', 'chassis.Chassis', 'wheel_fr.Wheel', 'hood.Hood',
    ]


def test_tessellate_unique_parts_parallel_handles_single_and_empty() -> None:
    assert tessellate_unique_parts_parallel([], tessellate_fn=lambda *_a, **_k: None) == {}
    seen: list[str] = []
    res = tessellate_unique_parts_parallel(
        [('inst0', None, SimpleNamespace(name='Solo'), 'k0', 0.5)],
        tessellate_fn=lambda p, linear_deflection_mm=None: seen.append(p.name) or 'ok',
    )
    assert res == {('k0', 0.5): 'ok'} and seen == ['Solo']


def test_load_assembly_skips_second_update_when_pre_occ_matches_resolved_occ() -> None:
    update_calls: list[dict] = []

    class _StubCompiler:
        last_undrawn: list[tuple[str, str, str]] = []
        last_compile_stats = None
        last_bvh_nodes: list = []
        last_instance_transforms: list = []

        def update_assembly(self, _asm, **kwargs):
            update_calls.append(dict(kwargs))
            return 'float scene(vec3 p) { return 1.0; }'

    host = SimpleNamespace(
        _compiler=_StubCompiler(),
        _camera=SimpleNamespace(fit=lambda *_a, **_k: None, frame_empty_document=lambda: None),
        _overlay=None,
        _would_refit=lambda _a: False,
        _first_paint_lod_wanted=lambda _a: False,
        begin_interactive_lod=lambda **_k: None,
        _show_undrawn_notice=lambda _items: None,
        note_tlas_changed=lambda: None,
        _rebuild_shader=lambda: None,
        update=lambda: None,
    )
    asm = SimpleNamespace(name='FastAsm', instances=[], subassemblies=[])
    fake_meshes = ImportedMeshSet(meshes=[_dummy_tess_mesh('eng_0.Engine')])

    with patch('kenforma.ui.gl._occ_assembly_parallel.predict_assembly_occ_instances', return_value=frozenset({'eng_0'})), patch(
        'kenforma.ui.gl.imported_mesh.collect_assembly_imported_meshes', return_value=(fake_meshes, [])
    ), patch.object(KenformaGLViewport, '_release_sketch_pictures', lambda _s: None), patch.object(
        KenformaGLViewport, '_refresh_large_scene_status', lambda _s: None
    ):
        KenformaGLViewport.load_assembly(host, asm, keep_camera=True)

    assert update_calls == [{'skip_sdf_instances': frozenset({'eng_0'})}]

    update_calls.clear()
    extra_meshes = ImportedMeshSet(meshes=[_dummy_tess_mesh('eng_0.Engine'), _dummy_tess_mesh('extra_1.Wing')])
    with patch('kenforma.ui.gl._occ_assembly_parallel.predict_assembly_occ_instances', return_value=frozenset({'eng_0'})), patch(
        'kenforma.ui.gl.imported_mesh.collect_assembly_imported_meshes', return_value=(extra_meshes, [])
    ), patch.object(KenformaGLViewport, '_release_sketch_pictures', lambda _s: None), patch.object(
        KenformaGLViewport, '_refresh_large_scene_status', lambda _s: None
    ):
        KenformaGLViewport.load_assembly(host, asm, keep_camera=True)

    assert len(update_calls) == 2
    assert update_calls[1]['skip_sdf_instances'] == frozenset({'eng_0', 'extra_1'})
