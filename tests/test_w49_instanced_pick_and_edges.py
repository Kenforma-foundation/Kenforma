"""Wave 49 PR 2/3 tests: GPU-instanced per-instance pick IDs, selection highlight, and crease edges."""

from __future__ import annotations

import ctypes
from pathlib import Path
from types import SimpleNamespace

import numpy as np

from kenforma.geometry.step_tessellate import ImportedMeshSet, TessellationMesh
from kenforma.gpu.face_pick import (
    decode_instance_id,
    miss_id_for_bits,
    pick_id_bits_for_count,
)
from kenforma.ui.gl._instanced_mesh_drawer import (
    _INSTANCED_FRAG_SRC,
    _INSTANCED_VERT_SRC,
    InstancedMeshDrawer,
    build_instanced_groups,
    encode_instance_pick_rgba,
    tag_meshes_with_instance_indices,
)

REPO_ROOT = Path(__file__).resolve().parent.parent


def test_encode_instance_pick_rgba_round_trips_with_face_pick_decoder() -> None:
    # 16-bit pack (CyberCar-scale assembly, N=468).
    bits16 = pick_id_bits_for_count(468)
    for iid in (0, 1, 42, 255, 256, 467):
        rgba_f = encode_instance_pick_rgba(iid, total_instances=468)
        rgba_u8 = tuple(int(round(c * 255.0)) for c in rgba_f)
        assert decode_instance_id(rgba_u8, bits=bits16) == iid

    miss_f = encode_instance_pick_rgba(-1, total_instances=468)
    miss_u8 = tuple(int(round(c * 255.0)) for c in miss_f)
    assert decode_instance_id(miss_u8, bits=bits16) == miss_id_for_bits(bits16)

    # 24-bit pack (large assembly, N=100_000).
    bits24 = pick_id_bits_for_count(100_000)
    for iid in (0, 255, 65535, 70000, 99999):
        rgba_f = encode_instance_pick_rgba(iid, total_instances=100_000)
        rgba_u8 = tuple(int(round(c * 255.0)) for c in rgba_f)
        assert decode_instance_id(rgba_u8, bits=bits24) == iid


def test_tag_meshes_with_instance_indices_and_instanced_upload_uniforms() -> None:
    local_pos = np.array([[0.0, 0.0, 0.0], [1.0, 0.0, 0.0], [0.0, 1.0, 0.0]], dtype=np.float32)
    local_nrm = np.array([[0.0, 0.0, 1.0]], dtype=np.float32)
    idx = np.array([[0, 1, 2]], dtype=np.int32)

    meshes = ImportedMeshSet([
        TessellationMesh(
            feature_name=f'wheel_{k}.rim',
            positions=local_pos,
            normals=local_nrm,
            indices=idx,
            albedo=(0.4, 0.4, 0.4),
            prototype_key='wheel_rim',
            prototype_positions=local_pos,
            prototype_normals=local_nrm,
            instance_transform=np.eye(4, dtype=np.float32),
        )
        for k in range(4)
    ])
    fake_asm = SimpleNamespace(
        instances=[
            SimpleNamespace(name=f'wheel_{k}', part=object(), visible=True, hidden=False)
            for k in range(4)
        ],
        subassemblies=[],
    )

    tagged = tag_meshes_with_instance_indices(meshes, fake_asm)
    assert tagged == 4
    assert [m.instance_index for m in meshes.meshes] == [0, 1, 2, 3]

    groups, ungrouped = build_instanced_groups(meshes)
    assert not ungrouped
    assert len(groups) == 1
    grp = groups[0]
    assert grp.pick_colors is not None and grp.pick_colors.shape == (4, 4)
    assert grp.instance_ids is not None and grp.instance_ids.tolist() == [0.0, 1.0, 2.0, 3.0]

    # Spy GL capturing vertex attrib uploads + uniform writes across shaded and pick draws.
    vap_locs: list[tuple[int, int, object]] = []
    uniform_1i: dict[str, int] = {}
    uniform_3f: dict[str, tuple[float, float, float]] = {}
    loc_to_name: dict[int, str] = {}

    class _SpyGL:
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

        def __init__(self) -> None:
            self._id = 0
            self._locs: dict[str, int] = {}

        def _next(self) -> int:
            self._id += 1
            return self._id

        def glCreateShader(self, _k): return self._next()
        def glShaderSource(self, _s, _src): pass
        def glCompileShader(self, _s): pass
        def glGetShaderiv(self, _s, _p): return 1
        def glCreateProgram(self): return self._next()
        def glAttachShader(self, _p, _s): pass
        def glLinkProgram(self, _p): pass
        def glGetProgramiv(self, _p, _k): return 1
        def glUseProgram(self, _p): pass
        def glGenVertexArrays(self, _n): return self._next()
        def glGenBuffers(self, _n): return self._next()
        def glBindVertexArray(self, _v): pass
        def glBindBuffer(self, _t, _b): pass
        def glBufferData(self, _t, _sz, _d, _u): pass
        def glEnableVertexAttribArray(self, _loc): pass
        def glVertexAttribDivisor(self, _loc, _d): pass
        def glDrawArraysInstanced(self, _m, _f, _c, _p): pass
        def glUniformMatrix4fv(self, _l, _c, _t, _v): pass
        def glUniform4f(self, _l, _x, _y, _z, _w): pass

        def glGetUniformLocation(self, _p, name: str) -> int:
            if name not in self._locs:
                lid = len(self._locs) + 1
                self._locs[name] = lid
                loc_to_name[lid] = name
            return self._locs[name]

        def glUniform1i(self, loc: int, val: int) -> None:
            uniform_1i[loc_to_name[loc]] = int(val)

        def glUniform3f(self, loc: int, x: float, y: float, z: float) -> None:
            uniform_3f[loc_to_name[loc]] = (float(x), float(y), float(z))

        def glVertexAttribPointer(self, loc, size, _typ, _norm, _stride, ptr) -> None:
            vap_locs.append((loc, size, ptr))

    gl = _SpyGL()
    cam = SimpleNamespace(position=lambda: np.array([0.0, 0.0, 5.0]))
    mvp = np.eye(4, dtype=np.float32)
    drawer = InstancedMeshDrawer()

    # Shaded draw with instance 2 selected and crease edges enabled.
    res = drawer.draw(
        gl, meshes, cam, mvp,
        albedo=(0.7, 0.7, 0.7), use_override_albedo=False,
        selected_instance=2, select_tint=(0.1, 0.6, 1.0), show_edges=True,
    )
    assert res is not None and res[0] == 4
    # Locations 7 (vec4 pick color) and 8 (float instance id) uploaded with ctypes.c_void_p!
    loc_map = {loc: (size, ptr) for loc, size, ptr in vap_locs}
    assert 7 in loc_map and loc_map[7][0] == 4 and isinstance(loc_map[7][1], ctypes.c_void_p)
    assert 8 in loc_map and loc_map[8][0] == 1 and isinstance(loc_map[8][1], ctypes.c_void_p)
    assert uniform_1i['uPickPerInstance'] == 0
    assert uniform_1i['uSelectedInstance'] == 2
    assert uniform_1i['uShowEdges'] == 1
    assert uniform_3f['uSelectTint'] == (0.1, 0.6, 1.0)

    # Pick pass: uPickPerInstance=1, uShowEdges=0.
    drawer.draw(
        gl, meshes, cam, mvp,
        albedo=(1.0, 0.0, 0.0), use_override_albedo=True,
        flat_color=True, pick_per_instance=True, show_edges=True,
    )
    assert uniform_1i['uPickPerInstance'] == 1
    assert uniform_1i['uShowEdges'] == 0


def test_instanced_shaders_and_viewport_wire_pick_selection_and_crease_edges() -> None:
    assert 'layout(location = 7) in vec4 aInstancePickColor;' in _INSTANCED_VERT_SRC
    assert 'layout(location = 8) in float aInstanceId;' in _INSTANCED_VERT_SRC
    assert 'uPickPerInstance' in _INSTANCED_FRAG_SRC
    assert 'uSelectedInstance' in _INSTANCED_FRAG_SRC
    assert 'uSelectTint' in _INSTANCED_FRAG_SRC
    assert 'uShowEdges' in _INSTANCED_FRAG_SRC
    assert 'fwidth(n)' in _INSTANCED_FRAG_SRC

    vp_src = (REPO_ROOT / 'kenforma' / 'ui' / 'gl' / 'viewport.py').read_text(encoding='utf-8')
    assert 'tag_meshes_with_instance_indices' in vp_src
    assert "'pick_per_instance': True" in vp_src
    assert "'selected_instance': sel_idx" in vp_src
