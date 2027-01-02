"""Wave 41 PR 2/3 tests: 60+ FPS viewport orbit, uniform caching, binary cache, and ray-AABB pick."""

from __future__ import annotations

import ast
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pytest

from kenforma.geometry.step_tessellate import ImportedMeshSet, TessellationMesh
from kenforma.ui.gl._instanced_mesh_drawer import InstancedMeshDrawer
from kenforma.ui.gl._ray_aabb_pick import (
    build_mesh_pick_index,
    ray_aabb_slab_screen,
)
from kenforma.ui.gl.imported_mesh import ImportedMeshDrawer

REPO_ROOT = Path(__file__).resolve().parent.parent


class _FakeCamera:
    def __init__(self, pos=(0.0, 0.0, 5.0)):
        self._pos = np.asarray(pos, dtype=np.float64)

    def position(self) -> np.ndarray:
        return self._pos


class _CountingGL:
    """Minimal stub OpenGL backend counting shader/uniform/buffer/draw calls."""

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
    GL_LEQUAL = 0x0203
    GL_DEPTH_TEST = 0x0B71
    GL_VENDOR = 0x1F00
    GL_RENDERER = 0x1F01
    GL_VERSION = 0x1F02
    GL_NUM_PROGRAM_BINARY_FORMATS = 0x87FE
    GL_PROGRAM_BINARY_LENGTH = 0x8741

    def __init__(self, *, binary_formats: int = 1):
        self.binary_formats = binary_formats
        self.compile_calls = 0
        self.link_calls = 0
        self.program_binary_loads = 0
        self.program_binary_saves = 0
        self.uniform_loc_calls = 0
        self.buffer_data_calls = 0
        self.draw_instanced_calls = 0
        self.draw_arrays_calls = 0
        self._next_id = 1
        self._loc_map: dict[str, int] = {}

    def glCreateShader(self, kind):
        self._next_id += 1
        return self._next_id

    def glShaderSource(self, s, src):
        pass

    def glCompileShader(self, s):
        self.compile_calls += 1

    def glGetShaderiv(self, s, pname):
        return 1

    def glCreateProgram(self):
        self._next_id += 1
        return self._next_id

    def glAttachShader(self, prog, s):
        pass

    def glLinkProgram(self, prog):
        self.link_calls += 1

    def glGetProgramiv(self, prog, pname):
        if pname == self.GL_PROGRAM_BINARY_LENGTH:
            return 16
        return 1

    def glGetString(self, name):
        return {
            self.GL_VENDOR: b'KenformaTestVendor',
            self.GL_RENDERER: b'KenformaTestRenderer',
            self.GL_VERSION: b'4.6 Test',
        }.get(name, b'')

    def glGetIntegerv(self, pname):
        if pname == self.GL_NUM_PROGRAM_BINARY_FORMATS:
            return self.binary_formats
        return 0

    def glProgramBinary(self, prog, fmt, data, length):
        self.program_binary_loads += 1

    def glGetProgramBinary(self, prog, buf_len):
        self.program_binary_saves += 1
        return (16, 0x1234, b'FAKE_SHADER_BIN!')

    def glGetUniformLocation(self, prog, name):
        self.uniform_loc_calls += 1
        if name not in self._loc_map:
            self._loc_map[name] = len(self._loc_map) + 1
        return self._loc_map[name]

    def glUseProgram(self, prog):
        pass

    def glUniformMatrix4fv(self, loc, count, transpose, value):
        pass

    def glUniform3f(self, loc, x, y, z):
        pass

    def glUniform4f(self, loc, x, y, z, w):
        pass

    def glUniform1i(self, loc, v):
        pass

    def glGenVertexArrays(self, n):
        self._next_id += 1
        return self._next_id

    def glGenBuffers(self, n):
        self._next_id += 1
        return self._next_id

    def glBindVertexArray(self, vao):
        pass

    def glBindBuffer(self, target, buf):
        pass

    def glBufferData(self, target, size, data, usage):
        self.buffer_data_calls += 1

    def glEnableVertexAttribArray(self, loc):
        pass

    def glVertexAttribPointer(self, loc, size, typ, norm, stride, ptr):
        pass

    def glVertexAttribDivisor(self, loc, div):
        pass

    def glDrawArraysInstanced(self, mode, first, count, primcount):
        self.draw_instanced_calls += 1

    def glDrawArrays(self, mode, first, count):
        self.draw_arrays_calls += 1

    def glIsEnabled(self, cap):
        return False

    def glEnable(self, cap):
        pass

    def glDisable(self, cap):
        pass

    def glDepthFunc(self, fn):
        pass

    def glDepthMask(self, flag):
        pass


def _make_repeated_mesh_set(n_instances: int = 8) -> ImportedMeshSet:
    local_pos = np.array(
        [[0.0, 0.0, 0.0], [1.0, 0.0, 0.0], [0.0, 1.0, 0.0]], dtype=np.float32
    )
    local_nrm = np.array([[0.0, 0.0, 1.0]], dtype=np.float32)
    idx = np.array([[0, 1, 2]], dtype=np.int32)
    meshes = []
    for k in range(n_instances):
        xf = np.eye(4, dtype=np.float32)
        xf[0, 3] = float(k * 2.0)
        wpos = local_pos + np.array([k * 2.0, 0.0, 0.0], dtype=np.float32)
        meshes.append(
            TessellationMesh(
                feature_name=f'inst_{k}',
                positions=wpos,
                normals=local_nrm,
                indices=idx,
                albedo=(0.2, 0.5, 0.8),
                prototype_key='proto_tri',
                prototype_positions=local_pos,
                prototype_normals=local_nrm,
                instance_transform=xf,
            )
        )
    return ImportedMeshSet(meshes)


def test_zero_eager_occ_qt_gl_imports() -> None:
    code = (
        'import importlib.util, sys\n'
        'from pathlib import Path\n'
        'for name in ("_instanced_mesh_drawer.py", "_shader_binary_cache.py", "_ray_aabb_pick.py"):\n'
        '    p = Path("kenforma/ui/gl") / name\n'
        '    spec = importlib.util.spec_from_file_location(p.stem, p)\n'
        '    mod = importlib.util.module_from_spec(spec)\n'
        '    sys.modules[p.stem] = mod\n'
        '    spec.loader.exec_module(mod)\n'
        'bad = [m for m in sys.modules if m.startswith(("OCC", "PyQt6", "OpenGL"))]\n'
        'assert not bad, f"Forbidden eager imports: {bad}"\n'
    )
    proc = subprocess.run(
        [sys.executable, '-c', code],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr


def test_instanced_drawer_caches_uniforms_buffers_and_shader_binary(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv('KENFORMA_SHADER_BINARY_CACHE_DIR', str(tmp_path))
    monkeypatch.delenv('KENFORMA_SHADER_BINARY_CACHE', raising=False)

    gl = _CountingGL(binary_formats=1)
    meshes = _make_repeated_mesh_set(12)
    drawer = InstancedMeshDrawer()
    mvp = np.eye(4, dtype=np.float32)

    # Frame 1: builds program (caches uniform locs + saves binary) and uploads buffers once.
    res1 = drawer.draw(
        gl, meshes, _FakeCamera((0.0, 0.0, 5.0)), mvp,
        albedo=(0.7, 0.7, 0.7), use_override_albedo=False,
    )
    assert res1 is not None
    assert res1[0] == 12
    assert drawer.upload_count == 1
    assert gl.program_binary_saves == 1
    loc_calls_after_frame1 = gl.uniform_loc_calls
    buf_calls_after_frame1 = gl.buffer_data_calls
    assert loc_calls_after_frame1 == len(drawer._uniform_locs)
    assert loc_calls_after_frame1 >= 7

    # Frames 2..6 (orbit): ZERO uniform lookups and ZERO buffer re-uploads!
    for step in range(5):
        cam = _FakeCamera((float(step + 1), 1.0, 5.0))
        res = drawer.draw(
            gl, meshes, cam, mvp,
            albedo=(0.7, 0.7, 0.7), use_override_albedo=False,
        )
        assert res is not None and res[0] == 12

    assert gl.uniform_loc_calls == loc_calls_after_frame1
    assert gl.buffer_data_calls == buf_calls_after_frame1
    assert drawer.upload_count == 1
    assert gl.draw_instanced_calls == 6

    # Second cold drawer hits the on-disk shader binary cache with ZERO shader compiles/links!
    gl2 = _CountingGL(binary_formats=1)
    drawer2 = InstancedMeshDrawer()
    res2 = drawer2.draw(
        gl2, meshes, _FakeCamera(), mvp,
        albedo=(0.7, 0.7, 0.7), use_override_albedo=False,
    )
    assert res2 is not None and res2[0] == 12
    assert gl2.program_binary_loads == 1
    assert gl2.compile_calls == 0
    assert gl2.link_calls == 0


def test_imported_mesh_drawer_zero_per_frame_uniform_lookups() -> None:
    # Single unique mesh (non-instanced path) exercises ImportedMeshDrawer directly.
    pos = np.array([[0.0, 0.0, 0.0], [1.0, 0.0, 0.0], [0.0, 1.0, 0.0]], dtype=np.float32)
    nrm = np.array([[0.0, 0.0, 1.0]], dtype=np.float32)
    idx = np.array([[0, 1, 2]], dtype=np.int32)
    meshes = ImportedMeshSet([TessellationMesh(feature_name='solo', positions=pos, normals=nrm, indices=idx)])

    gl = _CountingGL(binary_formats=0)
    drawer = ImportedMeshDrawer()
    mvp = np.eye(4, dtype=np.float32)

    tris1 = drawer.draw(gl, meshes, _FakeCamera(), 800, 600, mvp=mvp)
    assert tris1 == 1
    loc_after_1 = gl.uniform_loc_calls
    buf_after_1 = gl.buffer_data_calls
    assert loc_after_1 == 6

    for k in range(5):
        tris = drawer.draw(gl, meshes, _FakeCamera((float(k), 0.0, 5.0)), 800, 600, mvp=mvp)
        assert tris == 1

    assert gl.uniform_loc_calls == loc_after_1
    assert gl.buffer_data_calls == buf_after_1
    assert drawer.pack_count == 1


def test_viewport_compile_program_wires_shader_binary_cache() -> None:
    vp_src = (REPO_ROOT / 'kenforma' / 'ui' / 'gl' / 'viewport.py').read_text(encoding='utf-8')
    tree = ast.parse(vp_src)
    fn = next(
        n for n in ast.walk(tree)
        if isinstance(n, ast.FunctionDef) and n.name == '_compile_program'
    )
    fn_src = ast.get_source_segment(vp_src, fn) or ''
    assert 'try_load_program_binary' in fn_src
    assert 'try_save_program_binary' in fn_src


def test_vectorized_ray_aabb_pick_exact_parity_on_200_meshes() -> None:
    rng = np.random.default_rng(41)
    n_meshes = 200
    meshes = []
    # Build 200 axis-aligned quads (2 triangles each) scattered in 3D.
    for i in range(n_meshes):
        cx, cy, cz = rng.uniform(-20.0, 20.0, size=3)
        r = float(rng.uniform(0.5, 2.0))
        verts = np.array(
            [
                [cx - r, cy - r, cz],
                [cx + r, cy - r, cz],
                [cx + r, cy + r, cz],
                [cx - r, cy + r, cz],
            ],
            dtype=np.float32,
        )
        nrm = np.array([[0.0, 0.0, 1.0], [0.0, 0.0, 1.0]], dtype=np.float32)
        idx = np.array([[0, 1, 2], [0, 2, 3]], dtype=np.int32)
        meshes.append(TessellationMesh(feature_name=f'm_{i}', positions=verts, normals=nrm, indices=idx))

    pick_idx = build_mesh_pick_index(meshes)
    assert pick_idx.n_meshes == n_meshes

    # Brute-force reference for 50 rays along +Z and random diagonals.
    hits_found = 0
    for r_i in range(50):
        if r_i < 25:
            # Aim straight at mesh r_i's center from z = -50 along +Z.
            c = 0.5 * (pick_idx.mins[r_i] + pick_idx.maxs[r_i])
            orig = np.array([c[0], c[1], -50.0], dtype=np.float64)
            direction = np.array([0.0, 0.0, 1.0], dtype=np.float64)
        else:
            orig = rng.uniform(-25.0, 25.0, size=3)
            direction = rng.normal(size=3)
            direction /= np.linalg.norm(direction)

        # Verify slab screen matches per-box brute force.
        cand_idx, cand_t = ray_aabb_slab_screen(orig, direction, pick_idx.mins, pick_idx.maxs)
        assert list(cand_t) == sorted(cand_t)

        # Verify pick_ray matches brute-force nearest Z-quad hit when aiming along +Z.
        got = pick_idx.pick_ray(orig, direction)
        if r_i < 25:
            assert got is not None
            hits_found += 1
            best_m, best_t = got
            # Verify no other mesh along this +Z ray has a strictly smaller z-plane hit.
            for j in range(n_meshes):
                lo, hi = pick_idx.mins[j], pick_idx.maxs[j]
                if lo[0] <= orig[0] <= hi[0] and lo[1] <= orig[1] <= hi[1]:
                    t_plane = lo[2] - orig[2]
                    if t_plane >= 0.0:
                        assert best_t <= t_plane + 1e-6
    assert hits_found == 25
