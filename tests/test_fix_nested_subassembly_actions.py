"""Tests for nested subassembly instance lookup & viewport Hide/Transparent/Isolate actions."""

from __future__ import annotations

from types import SimpleNamespace

import numpy as np

from kenforma.geometry.step_tessellate import ImportedMeshSet, TessellationMesh
from kenforma.ui.assembly_actions import (
    ACTION_EXIT_ISOLATE,
    ACTION_HIDE,
    ACTION_ISOLATE,
    ACTION_TOGGLE_TRANSPARENCY,
    DEFAULT_TRANSPARENT_ALPHA,
    OPAQUE_ALPHA,
    VisibilitySession,
    collect_isolate_targets,
    find_assembly_instance,
)
from kenforma.ui.gl._instanced_mesh_drawer import (
    sync_visibility_from_assembly,
    tag_meshes_with_instance_indices,
)


def _make_mesh(feature_name: str, instance_name: str) -> TessellationMesh:
    pos = np.array([[0.0, 0.0, 0.0], [1.0, 0.0, 0.0], [0.0, 1.0, 0.0]], dtype=np.float32)
    idx = np.array([[0, 1, 2]], dtype=np.int32)
    nrm = np.array([[0.0, 0.0, 1.0]], dtype=np.float32)
    return TessellationMesh(
        feature_name=feature_name,
        positions=pos,
        indices=idx,
        normals=nrm,
        prototype_key='proto',
        instance_transform=np.eye(4, dtype=np.float32),
        prototype_positions=pos,
        prototype_normals=nrm,
        instance_name=instance_name,
    )


def _make_cybercar_like_master():
    hood = SimpleNamespace(name='Concept4_Hood', part=object(), hidden=False, visible=True, transparency=1.0)
    roof = SimpleNamespace(name='Concept4_Roof', part=object(), hidden=False, visible=True, transparency=1.0)
    engine = SimpleNamespace(name='Engine_Block', part=object(), hidden=False, visible=True, transparency=1.0)

    body_sub = SimpleNamespace(
        name='Body_Concept4',
        hidden=False,
        visible=True,
        transparency=1.0,
        suppressed=False,
        assembly=SimpleNamespace(instances=[hood, roof], subassemblies=[]),
    )
    power_sub = SimpleNamespace(
        name='Powertrain',
        hidden=False,
        visible=True,
        transparency=1.0,
        suppressed=False,
        assembly=SimpleNamespace(instances=[engine], subassemblies=[]),
    )
    # Subassembly-only master assembly (top-level instances == [])
    master = SimpleNamespace(instances=[], subassemblies=[body_sub, power_sub])

    meshes = ImportedMeshSet(
        meshes=[
            _make_mesh('Body_Concept4.Concept4_Hood.Hood', 'Body_Concept4.Concept4_Hood'),
            _make_mesh('Body_Concept4.Concept4_Roof.Roof', 'Body_Concept4.Concept4_Roof'),
            _make_mesh('Powertrain.Engine_Block.Block', 'Powertrain.Engine_Block'),
        ]
    )
    tag_meshes_with_instance_indices(meshes, master)
    return master, body_sub, power_sub, hood, roof, engine, meshes


def test_find_assembly_instance_and_mainwindow_nested_lookup() -> None:
    from kenforma.ui.mainwindow import KenformaMainWindow

    master, body_sub, _power_sub, hood, roof, engine, _meshes = _make_cybercar_like_master()

    assert find_assembly_instance(master, 'Body_Concept4.Concept4_Hood') is hood
    assert find_assembly_instance(master, 'Body_Concept4.Concept4_Roof') is roof
    assert find_assembly_instance(master, 'Powertrain.Engine_Block') is engine
    assert find_assembly_instance(master, 'Body_Concept4') is body_sub
    assert find_assembly_instance(master, 'Concept4_Hood') is hood
    assert find_assembly_instance(master, 'DoesNotExist') is None

    fake_mw = SimpleNamespace(
        _mate_result=SimpleNamespace(assembly=master),
        _viewport=SimpleNamespace(_assembly=master),
        _selected_instance_name='Body_Concept4.Concept4_Hood',
    )
    fake_mw._instance_named = lambda name: KenformaMainWindow._instance_named(fake_mw, name)

    assert KenformaMainWindow._instance_named(fake_mw, 'Body_Concept4.Concept4_Hood') is hood
    assert KenformaMainWindow._selected_instance(fake_mw) is hood

    # Also resolves via _viewport._assembly when _mate_result is None
    fake_mw._mate_result = None
    assert KenformaMainWindow._selected_instance(fake_mw) is hood


def test_context_menu_hide_transparent_isolate_on_nested_leaf() -> None:
    from kenforma.ui.mainwindow import KenformaMainWindow

    master, _body_sub, _power_sub, hood, roof, engine, meshes = _make_cybercar_like_master()
    status_msgs: list[str] = []
    vis_session = VisibilitySession()
    sync_calls: list[str] = []

    class _FakeViewport:
        _assembly = master

        def _on_instance_transparency(self, inst, alpha):
            sync_calls.append(f'transparency:{inst.name}:{alpha}')
            sync_visibility_from_assembly(meshes, master)

        def _on_instance_visibility(self):
            sync_calls.append('visibility')
            sync_visibility_from_assembly(meshes, master)

    class _FakeAsmView:
        def trigger_action(self, key, inst):
            if key == ACTION_HIDE and inst is not None:
                inst.hidden = not bool(getattr(inst, 'hidden', False))
                vp._on_instance_visibility()
            elif key == ACTION_ISOLATE and inst is not None:
                targets = collect_isolate_targets(master, inst)
                vis_session.isolate(inst, targets)
                vp._on_instance_visibility()
            elif key == ACTION_EXIT_ISOLATE:
                vis_session.exit_isolate()
                vp._on_instance_visibility()

    vp = _FakeViewport()
    asm_view = _FakeAsmView()
    fake_mw = SimpleNamespace(
        _mate_result=SimpleNamespace(assembly=master),
        _viewport=vp,
        _statusbar=SimpleNamespace(show_message=lambda msg: status_msgs.append(msg)),
        _selected_instance_name='',  # No left-click selection beforehand!
        _assembly_view=lambda: asm_view,
        _act_on_sketch_canvas=lambda _k: False,
    )
    fake_mw._instance_named = lambda name: KenformaMainWindow._instance_named(fake_mw, name)
    fake_mw._selected_instance = lambda: KenformaMainWindow._selected_instance(fake_mw)
    fake_mw._move_instance = lambda target: KenformaMainWindow._move_instance(fake_mw, target)
    fake_mw._apply_instance_action = lambda key, inst: KenformaMainWindow._apply_instance_action(fake_mw, key, inst)

    target = SimpleNamespace(instance_name='Body_Concept4.Concept4_Hood')

    # 1) Right-click Transparent WITHOUT prior left-click selection
    KenformaMainWindow._act_on_viewport_entry(
        fake_mw, SimpleNamespace(key=ACTION_TOGGLE_TRANSPARENCY), target=target
    )
    assert abs(hood.transparency - DEFAULT_TRANSPARENT_ALPHA) < 1e-6
    hood_mesh = next(m for m in meshes if m.instance_name == 'Body_Concept4.Concept4_Hood')
    assert abs(hood_mesh.alpha - DEFAULT_TRANSPARENT_ALPHA) < 1e-6

    # Toggle back to opaque
    KenformaMainWindow._act_on_viewport_entry(
        fake_mw, SimpleNamespace(key=ACTION_TOGGLE_TRANSPARENCY), target=target
    )
    assert abs(hood.transparency - OPAQUE_ALPHA) < 1e-6
    assert abs(hood_mesh.alpha - OPAQUE_ALPHA) < 1e-6

    # 2) Right-click Hide on nested leaf
    KenformaMainWindow._act_on_viewport_entry(
        fake_mw, SimpleNamespace(key=ACTION_HIDE), target=target
    )
    assert hood.hidden is True
    assert hood_mesh.hidden is True

    # 3) Right-click Hide fallback when _assembly_view() is None
    fake_mw._assembly_view = lambda: None
    KenformaMainWindow._act_on_viewport_entry(
        fake_mw, SimpleNamespace(key=ACTION_HIDE), target=target
    )
    assert hood.hidden is False
    assert hood_mesh.hidden is False

    # 4) Right-click Isolate + Exit Isolate on subassembly-only master
    fake_mw._assembly_view = lambda: asm_view
    KenformaMainWindow._act_on_viewport_entry(
        fake_mw, SimpleNamespace(key=ACTION_ISOLATE), target=target
    )
    assert hood.hidden is False
    assert roof.hidden is True
    assert engine.hidden is True

    KenformaMainWindow._act_on_viewport_entry(
        fake_mw, SimpleNamespace(key=ACTION_EXIT_ISOLATE), target=None
    )
    assert hood.hidden is False
    assert roof.hidden is False
    assert engine.hidden is False
    assert len(sync_calls) >= 5


def test_collect_isolate_targets_handles_subassemblies_and_nested_leaves() -> None:
    master, body_sub, power_sub, hood, roof, engine, _meshes = _make_cybercar_like_master()

    # Isolating a top-level subassembly targets sibling top-level subassemblies
    sub_targets = collect_isolate_targets(master, body_sub)
    assert body_sub in sub_targets and power_sub in sub_targets

    # Isolating a nested leaf targets all leaves across all subassemblies
    leaf_targets = collect_isolate_targets(master, hood)
    assert leaf_targets == [hood, roof, engine]
