"""Unit tests for Hide & Transparency on OCC-routed / GPU-instanced assemblies."""

from __future__ import annotations

from types import SimpleNamespace

import numpy as np

from kenforma.geometry.step_tessellate import ImportedMeshSet, TessellationMesh
from kenforma.ui.assembly_actions import (
    DEFAULT_TRANSPARENT_ALPHA as TRANSPARENT_ALPHA,
    OPAQUE_ALPHA,
    toggle_hide,
    toggle_transparency,
)
from kenforma.ui.gl._instanced_mesh_drawer import (
    InstancedMeshDrawer,
    build_instanced_groups,
    sync_visibility_from_assembly,
    tag_meshes_with_instance_indices,
)


def _make_unit_tri_mesh(
    feature_name: str,
    *,
    prototype_key: str = 'proto_panel',
    instance_name: str | None = None,
    albedo: tuple[float, float, float] = (0.7, 0.2, 0.2),
    tx: float = 0.0,
) -> TessellationMesh:
    pos = np.array([[0.0, 0.0, 0.0], [1.0, 0.0, 0.0], [0.0, 1.0, 0.0]], dtype=np.float32)
    idx = np.array([[0, 1, 2]], dtype=np.int32)
    nrm = np.array([[0.0, 0.0, 1.0]], dtype=np.float32)
    xform = np.eye(4, dtype=np.float32)
    xform[0, 3] = tx
    return TessellationMesh(
        feature_name=feature_name,
        positions=pos,
        indices=idx,
        normals=nrm,
        albedo=albedo,
        prototype_key=prototype_key,
        instance_transform=xform,
        prototype_positions=pos,
        prototype_normals=nrm,
        instance_name=instance_name,
    )


def _make_fake_assembly():
    hood = SimpleNamespace(name='hood', part=object(), hidden=False, visible=True, transparency=1.0)
    fender = SimpleNamespace(name='fender', part=object(), hidden=False, visible=True, transparency=1.0)
    engine = SimpleNamespace(name='engine', part=object(), hidden=False, visible=True, transparency=1.0)
    body_sub = SimpleNamespace(
        name='body',
        hidden=False,
        visible=True,
        transparency=1.0,
        suppressed=False,
        assembly=SimpleNamespace(instances=[hood, fender], subassemblies=[]),
    )
    root = SimpleNamespace(
        instances=[engine],
        subassemblies=[body_sub],
    )
    meshes = ImportedMeshSet(
        meshes=[
            _make_unit_tri_mesh('engine.Engine', instance_name='engine', prototype_key='proto_eng', tx=0.0),
            _make_unit_tri_mesh('body.hood.Panel', instance_name='body.hood', prototype_key='proto_panel', tx=1.0),
            _make_unit_tri_mesh('body.fender.Panel', instance_name='body.fender', prototype_key='proto_panel', tx=2.0),
        ]
    )
    tag_meshes_with_instance_indices(meshes, root)
    return root, body_sub, hood, fender, engine, meshes


class _MockGL:
    GL_VERTEX_SHADER = 0x8B31
    GL_FRAGMENT_SHADER = 0x8B30
    GL_COMPILE_STATUS = 0x8B81
    GL_LINK_STATUS = 0x8B82
    GL_ARRAY_BUFFER = 0x8892
    GL_STATIC_DRAW = 0x88E4
    GL_FLOAT = 0x1406
    GL_FALSE = 0
    GL_TRUE = 1
    GL_TRIANGLES = 0x0004
    GL_BLEND = 0x0BE2
    GL_SRC_ALPHA = 0x0302
    GL_ONE_MINUS_SRC_ALPHA = 0x0303

    def __init__(self) -> None:
        self._id = 0
        self.calls: list[tuple] = []
        self.depth_mask = True
        self.blend_enabled = False
        self.draws: list[tuple[int, int, bool, bool]] = []

    def _next(self) -> int:
        self._id += 1
        return self._id

    def glCreateProgram(self): return self._next()
    def glCreateShader(self, _k): return self._next()
    def glShaderSource(self, *_a): pass
    def glCompileShader(self, *_a): pass
    def glGetShaderiv(self, *_a): return 1
    def glAttachShader(self, *_a): pass
    def glLinkProgram(self, *_a): pass
    def glGetProgramiv(self, *_a): return 1
    def glGetUniformLocation(self, _p, name): return abs(hash(name)) % 100 + 1
    def glGenVertexArrays(self, _n): return self._next()
    def glGenBuffers(self, _n): return self._next()
    def glBindVertexArray(self, _v): pass
    def glBindBuffer(self, *_a): pass
    def glBufferData(self, *_a): pass
    def glEnableVertexAttribArray(self, *_a): pass
    def glVertexAttribPointer(self, *_a): pass
    def glVertexAttribDivisor(self, *_a): pass
    def glUseProgram(self, *_a): pass
    def glUniformMatrix4fv(self, *_a): pass
    def glUniform3f(self, *_a): pass
    def glUniform4f(self, *_a): pass
    def glUniform1i(self, *_a): pass

    def glEnable(self, cap):
        if cap == self.GL_BLEND:
            self.blend_enabled = True
        self.calls.append(('enable', cap))

    def glDisable(self, cap):
        if cap == self.GL_BLEND:
            self.blend_enabled = False
        self.calls.append(('disable', cap))

    def glBlendFunc(self, s, d):
        self.calls.append(('blend_func', s, d))

    def glDepthMask(self, flag):
        self.depth_mask = bool(flag)
        self.calls.append(('depth_mask', bool(flag)))

    def glDrawArraysInstanced(self, _mode, _first, count, instances):
        self.draws.append((int(count), int(instances), self.blend_enabled, self.depth_mask))


def test_hide_leaf_and_subassembly_excludes_from_draw_and_pick_batches() -> None:
    root, body_sub, hood, _fender, _engine, meshes = _make_fake_assembly()

    # Initially all 3 visible -> 2 groups (proto_eng: 1, proto_panel: 2)
    groups, _ = build_instanced_groups(meshes)
    assert sum(g.n_instances for g in groups) == 3

    # Hide leaf instance 'hood'
    toggle_hide(hood)
    assert meshes.sync_visibility_from_assembly(root) is True
    assert meshes.visibility_version == 1
    # Second sync with no changes is a no-op
    assert meshes.sync_visibility_from_assembly(root) is False
    assert meshes.visibility_version == 1

    groups, _ = build_instanced_groups(meshes)
    assert sum(g.n_instances for g in groups) == 2

    # Hide parent subassembly 'body' -> both hood and fender hidden, only engine remains
    toggle_hide(hood)  # restore hood first
    body_sub.hidden = True
    assert meshes.sync_visibility_from_assembly(root) is True
    groups, _ = build_instanced_groups(meshes)
    assert sum(g.n_instances for g in groups) == 1
    assert groups[0].prototype_key == 'proto_eng'

    # Unhide subassembly -> all 3 back with 0 re-tessellation
    body_sub.hidden = False
    assert meshes.sync_visibility_from_assembly(root) is True
    groups, _ = build_instanced_groups(meshes)
    assert sum(g.n_instances for g in groups) == 3


def test_transparency_two_pass_rendering_and_state_restore() -> None:
    root, body_sub, hood, _fender, _engine, meshes = _make_fake_assembly()
    gl = _MockGL()
    drawer = InstancedMeshDrawer()
    cam = SimpleNamespace(position=lambda: (0.0, -5.0, 2.0))
    mvp = np.eye(4, dtype=np.float32)

    # Make hood transparent (matches assembly_actions.TRANSPARENT_ALPHA)
    alpha = toggle_transparency(hood)
    assert abs(alpha - TRANSPARENT_ALPHA) < 1e-6
    assert sync_visibility_from_assembly(meshes, root) is True

    groups, _ = build_instanced_groups(meshes)
    opaque_grps = [g for g in groups if not g.is_transparent]
    trans_grps = [g for g in groups if g.is_transparent]
    assert sum(g.n_instances for g in opaque_grps) == 2  # engine + fender
    assert sum(g.n_instances for g in trans_grps) == 1   # hood
    assert abs(float(trans_grps[0].alphas[0]) - TRANSPARENT_ALPHA) < 1e-6

    tris, _ = drawer.draw(gl, meshes, cam, mvp, albedo=(0.7, 0.7, 0.7), use_override_albedo=False)
    assert tris == 3
    # Pass 1 draws opaque (blend=False, depth_mask=True); Pass 2 draws transparent (blend=True, depth_mask=False)
    assert any(blend is False and dmask is True for _, _, blend, dmask in gl.draws)
    assert any(blend is True and dmask is False for _, _, blend, dmask in gl.draws)
    # State must be cleanly restored after draw
    assert gl.blend_enabled is False
    assert gl.depth_mask is True

    # Toggle back to opaque -> all 3 back in opaque pass, 0 transparent draws
    alpha2 = toggle_transparency(hood)
    assert abs(alpha2 - OPAQUE_ALPHA) < 1e-6
    assert sync_visibility_from_assembly(meshes, root) is True
    gl.draws.clear()
    drawer.draw(gl, meshes, cam, mvp, albedo=(0.7, 0.7, 0.7), use_override_albedo=False)
    assert all(blend is False and dmask is True for _, _, blend, dmask in gl.draws)

    # Subassembly transparency propagates to all child leaves
    body_sub.transparency = 0.25
    assert sync_visibility_from_assembly(meshes, root) is True
    groups, _ = build_instanced_groups(meshes)
    trans_grps = [g for g in groups if g.is_transparent]
    assert sum(g.n_instances for g in trans_grps) == 2


def test_ui_transparency_hook_syncs_occ_routed_without_reload() -> None:
    from kenforma.ui.viewport import KenformaViewport

    root, _body_sub, hood, _fender, _engine, meshes = _make_fake_assembly()
    calls: list[str] = []

    class _FakeGLWidget:
        _assembly_occ_mesh_routed = True
        _imported_meshes = meshes

        def sync_imported_mesh_visibility(self, asm=None):
            calls.append('sync_occ')
            return sync_visibility_from_assembly(self._imported_meshes, asm)

        def load_assembly(self, *_a, **_kw):
            calls.append('load_assembly')

        def update(self):
            calls.append('update')

    fake_panel = SimpleNamespace(
        _gl_widget=_FakeGLWidget(),
        _assembly=root,
        document_camera_fitted=True,
    )
    hood.transparency = TRANSPARENT_ALPHA
    KenformaViewport._on_instance_transparency(fake_panel, hood, TRANSPARENT_ALPHA)

    assert calls == ['sync_occ', 'update']
    assert 'load_assembly' not in calls
    hood_mesh = next(m for m in meshes if m.instance_name == 'body.hood')
    assert abs(hood_mesh.alpha - TRANSPARENT_ALPHA) < 1e-6
