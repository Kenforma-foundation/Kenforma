"""GPU-instanced GLSL 330 mesh drawer for repeated OCC assembly prototypes.

Groups ``TessellationMesh`` instances sharing a ``prototype_key`` into
:class:`InstancedMeshGroup` batches and draws each prototype once via
``glDrawArraysInstanced`` with per-instance ``mat4`` model rows and ``vec3``
albedo attributes (``glVertexAttribDivisor(..., 1)``).

Zero eager OCC, PyQt6, or OpenGL imports at module load.
"""

from __future__ import annotations

from collections import OrderedDict
import ctypes
from dataclasses import dataclass
from typing import Any

import numpy as np

_INSTANCED_VERT_SRC = """
#version 330
uniform mat4 uMVP;
layout(location = 0) in vec3 aPos;
layout(location = 1) in vec3 aNormal;
layout(location = 2) in vec4 aModelRow0;
layout(location = 3) in vec4 aModelRow1;
layout(location = 4) in vec4 aModelRow2;
layout(location = 5) in vec4 aModelRow3;
layout(location = 6) in vec3 aInstanceAlbedo;
layout(location = 7) in vec4 aInstancePickColor;
layout(location = 8) in float aInstanceId;
layout(location = 9) in float aInstanceAlpha;
out vec3 vNormal;
out vec3 vPos;
out vec3 vAlbedo;
out vec4 vPickColor;
out float vInstanceId;
out float vAlpha;
void main() {
    vec4 p = vec4(aPos, 1.0);
    vec3 wPos = vec3(dot(aModelRow0, p), dot(aModelRow1, p), dot(aModelRow2, p));
    vec3 wNrm = vec3(dot(aModelRow0.xyz, aNormal), dot(aModelRow1.xyz, aNormal), dot(aModelRow2.xyz, aNormal));
    vPos = wPos;
    vNormal = normalize(wNrm);
    vAlbedo = aInstanceAlbedo;
    vPickColor = aInstancePickColor;
    vInstanceId = aInstanceId;
    vAlpha = aInstanceAlpha;
    gl_Position = uMVP * vec4(wPos, 1.0);
}
"""

_INSTANCED_FRAG_SRC = """
#version 330
in vec3 vNormal;
in vec3 vPos;
in vec3 vAlbedo;
in vec4 vPickColor;
in float vInstanceId;
in float vAlpha;
uniform vec3 uCamPos;
uniform vec3 uAlbedo;
uniform int uUseOverrideAlbedo;
uniform int uClipEnabled;
uniform vec4 uClipPlane;
uniform int uFlatColor;
uniform int uPickPerInstance;
uniform int uSelectedInstance;
uniform vec3 uSelectTint;
uniform int uShowEdges;
out vec4 FragColor;
void main() {
    if (uClipEnabled != 0 && dot(vPos, uClipPlane.xyz) - uClipPlane.w > 0.0) { discard; }
    if (uPickPerInstance != 0) { FragColor = vPickColor; return; }
    vec3 baseCol = (uUseOverrideAlbedo != 0) ? uAlbedo : vAlbedo;
    if (uFlatColor != 0) { FragColor = vec4(baseCol, vAlpha); return; }
    if (uSelectedInstance >= 0 && int(vInstanceId + 0.5) == uSelectedInstance) {
        baseCol = mix(baseCol, uSelectTint, 0.55);
    }
    vec3 n = normalize(vNormal);
    vec3 l = normalize(uCamPos - vPos);
    vec3 lit = baseCol * max(abs(dot(n, l)), 0.18);
    if (uShowEdges != 0) {
        float crease = smoothstep(0.18, 0.45, length(fwidth(n)));
        lit *= (1.0 - 0.55 * crease);
    }
    FragColor = vec4(lit, vAlpha);
}
"""


def encode_instance_pick_rgba(
    instance_id: int, total_instances: int = 1
) -> tuple[float, float, float, float]:
    """Encode ``instance_id`` into normalized RGBA matching ``face_pick.decode_instance_id``."""
    from kenforma.gpu.face_pick import (
        PICK_ID_BITS_WIDE,
        encode_instance_id,
        miss_id_for_bits,
        pick_id_bits_for_count,
    )

    bits = pick_id_bits_for_count(max(1, int(total_instances)))
    if int(instance_id) < 0:
        return (1.0, 1.0, 0.0, 1.0) if bits == PICK_ID_BITS_WIDE else (1.0, 0.0, 0.0, 1.0)
    enc = encode_instance_id(int(instance_id), bits=bits)
    if bits == PICK_ID_BITS_WIDE:
        r, g, a = enc
        return (r / 255.0, g / 255.0, 0.0, a / 255.0)
    r, a = enc
    return (r / 255.0, 0.0, 0.0, a / 255.0)


def tag_meshes_with_instance_indices(meshes: Any, assembly: Any) -> int:
    """Attach 0-based ``instance_index``, ``instance_name``, ``hidden``, and ``alpha``."""
    if meshes is None or assembly is None:
        return 0
    from kenforma.ui.gl._occ_assembly_parallel import (
        iter_all_assembly_leaves_with_visibility,
    )

    name_to_info: dict[str, tuple[int, str, bool, float]] = {}
    for idx, (qual_name, inst, eff_hidden, eff_alpha) in enumerate(
        iter_all_assembly_leaves_with_visibility(assembly)
    ):
        raw = str(getattr(inst, 'name', '') or '')
        info = (idx, qual_name or raw, eff_hidden, eff_alpha)
        if qual_name and qual_name not in name_to_info:
            name_to_info[qual_name] = info
        if raw and raw not in name_to_info:
            name_to_info[raw] = info

    tagged = 0
    for mesh in getattr(meshes, 'meshes', ()) or ():
        iname = str(getattr(mesh, 'instance_name', '') or '')
        fname = str(getattr(mesh, 'feature_name', '') or '')
        prefix = iname or (fname.rsplit('.', 1)[0] if '.' in fname else fname)
        info = name_to_info.get(prefix, name_to_info.get(prefix.rsplit('.', 1)[-1]))
        if info is not None:
            mesh.instance_index = info[0]
            mesh.instance_name = info[1]
            mesh.hidden = info[2]
            mesh.alpha = info[3]
            tagged += 1
        else:
            mesh.instance_index = -1
    return tagged


def sync_visibility_from_assembly(meshes: Any, assembly: Any) -> bool:
    """Sync per-mesh ``hidden`` and ``alpha`` from ``assembly`` in O(N) without re-tessellating.

    Bumps ``meshes.visibility_version`` when any instance changed state so
    ``InstancedMeshDrawer`` / ``ImportedMeshDrawer`` rebuild only their lightweight
    instance attribute buffers on the next paint.
    """
    if meshes is None or assembly is None:
        return False
    from kenforma.ui.gl._occ_assembly_parallel import (
        iter_all_assembly_leaves_with_visibility,
    )

    state_by_name: dict[str, tuple[bool, float]] = {}
    for qual_name, inst, eff_hidden, eff_alpha in iter_all_assembly_leaves_with_visibility(
        assembly
    ):
        raw = str(getattr(inst, 'name', '') or '')
        state = (bool(eff_hidden), float(eff_alpha))
        if qual_name:
            state_by_name[qual_name] = state
        if raw and raw not in state_by_name:
            state_by_name[raw] = state

    changed = False
    for mesh in getattr(meshes, 'meshes', ()) or ():
        iname = str(getattr(mesh, 'instance_name', '') or '')
        fname = str(getattr(mesh, 'feature_name', '') or '')
        prefix = iname or (fname.rsplit('.', 1)[0] if '.' in fname else fname)
        state = state_by_name.get(prefix, state_by_name.get(prefix.rsplit('.', 1)[-1]))
        if state is None:
            continue
        new_hidden, new_alpha = state
        old_hidden = bool(getattr(mesh, 'hidden', False))
        old_alpha = float(getattr(mesh, 'alpha', 1.0))
        if old_hidden != new_hidden or abs(old_alpha - new_alpha) > 1e-6:
            mesh.hidden = new_hidden
            mesh.alpha = new_alpha
            changed = True

    if changed:
        meshes.visibility_version = int(getattr(meshes, 'visibility_version', 0)) + 1
    return changed


@dataclass
class InstancedMeshGroup:
    """One prototype geometry paired with K per-instance transforms, albedos, and alphas."""

    prototype_key: str
    positions: np.ndarray   # (M*3, 3) float32 local prototype vertices
    normals: np.ndarray     # (M*3, 3) float32 local prototype normals
    transforms: np.ndarray  # (K, 4, 4) float32 row-major model matrices
    albedos: np.ndarray     # (K, 3) float32 per-instance RGB albedos
    pick_colors: np.ndarray | None = None   # (K, 4) float32 per-instance RGBA pick IDs
    instance_ids: np.ndarray | None = None  # (K,) float32 per-instance 0-based indices
    alphas: np.ndarray | None = None        # (K,) float32 per-instance alpha in (0, 1]
    is_transparent: bool = False

    @property
    def n_instances(self) -> int: return int(self.transforms.shape[0])
    @property
    def n_vertices(self) -> int: return int(self.positions.shape[0])
    @property
    def n_triangles(self) -> int: return int(self.positions.shape[0]) // 3
    @property
    def total_triangles(self) -> int: return self.n_triangles * self.n_instances


def supports_instancing(gl: Any) -> bool:
    """True when ``gl`` exposes ``glDrawArraysInstanced`` and ``glVertexAttribDivisor``."""
    return callable(getattr(gl, 'glDrawArraysInstanced', None)) and callable(getattr(gl, 'glVertexAttribDivisor', None))


def should_use_instanced_draw(meshes: Any) -> bool:
    """True when ``meshes`` has at least one repeated prototype (count >= 2)."""
    if meshes is None or meshes.is_empty():
        return False
    seen: set[str] = set()
    for mesh in meshes:
        pkey = getattr(mesh, 'prototype_key', None)
        if not pkey or getattr(mesh, 'prototype_positions', None) is None:
            continue
        if pkey in seen:
            return True
        seen.add(pkey)
    return False


def _unpack_prototype(mesh: Any) -> tuple[np.ndarray, np.ndarray] | None:
    idx = np.asarray(mesh.indices, dtype=np.int32)
    if idx.size == 0:
        return None
    idx = idx.reshape(-1, 3)
    pos = np.asarray(mesh.prototype_positions, dtype=np.float32).reshape(-1, 3)
    nrm = np.asarray(mesh.prototype_normals, dtype=np.float32).reshape(-1, 3)
    n_tri = min(idx.shape[0], nrm.shape[0])
    if n_tri <= 0:
        return None
    return (
        np.ascontiguousarray(pos[idx[:n_tri].reshape(-1)], dtype=np.float32),
        np.ascontiguousarray(np.repeat(nrm[:n_tri], 3, axis=0), dtype=np.float32),
    )


def build_instanced_groups(
    meshes: Any,
    default_albedo: tuple[float, float, float] = (0.7, 0.72, 0.75),
) -> tuple[list[InstancedMeshGroup], list[Any]]:
    """Collapse visible repeated prototypes into opaque/transparent ``InstancedMeshGroup`` batches."""
    buckets: OrderedDict[
        tuple[str, bool],
        tuple[Any, list[np.ndarray], list[tuple[float, float, float]], list[int], list[float]],
    ] = OrderedDict()
    ungrouped: list[Any] = []
    mesh_list = list(meshes)
    total_instances = max(1, len(mesh_list))
    for mesh in mesh_list:
        if bool(getattr(mesh, 'hidden', False)):
            continue
        alpha = float(getattr(mesh, 'alpha', 1.0))
        if alpha <= 1e-4:
            continue
        alpha = min(1.0, alpha)
        is_trans = alpha < 0.999
        pkey = getattr(mesh, 'prototype_key', None)
        ppos, pnrm = getattr(mesh, 'prototype_positions', None), getattr(mesh, 'prototype_normals', None)
        xform = getattr(mesh, 'instance_transform', None)
        if not pkey or ppos is None or pnrm is None or xform is None:
            ungrouped.append(mesh)
            continue
        mat = np.asarray(xform, dtype=np.float32)
        if mat.shape != (4, 4):
            mat = np.eye(4, dtype=np.float32)
        rgb = getattr(mesh, 'albedo', None) or default_albedo
        rgb_t = (float(rgb[0]), float(rgb[1]), float(rgb[2]))
        inst_id = int(getattr(mesh, 'instance_index', -1))
        bkey = (str(pkey), is_trans)
        if bkey not in buckets:
            buckets[bkey] = (mesh, [mat], [rgb_t], [inst_id], [alpha])
        else:
            buckets[bkey][1].append(mat)
            buckets[bkey][2].append(rgb_t)
            buckets[bkey][3].append(inst_id)
            buckets[bkey][4].append(alpha)

    groups: list[InstancedMeshGroup] = []
    for (pkey, is_trans), (proto_mesh, mats, rgbs, inst_ids, alphas) in buckets.items():
        unpacked = _unpack_prototype(proto_mesh)
        if unpacked is None:
            continue
        has_ids = any(i >= 0 for i in inst_ids)
        pick_cols = (
            np.ascontiguousarray(
                np.asarray(
                    [encode_instance_pick_rgba(i, total_instances) for i in inst_ids],
                    dtype=np.float32,
                ).reshape(-1, 4)
            )
            if has_ids else None
        )
        id_arr = (
            np.ascontiguousarray(np.asarray(inst_ids, dtype=np.float32))
            if has_ids else None
        )
        alpha_arr = np.ascontiguousarray(np.asarray(alphas, dtype=np.float32))
        groups.append(InstancedMeshGroup(
            prototype_key=pkey, positions=unpacked[0], normals=unpacked[1],
            transforms=np.ascontiguousarray(np.stack(mats, axis=0), dtype=np.float32),
            albedos=np.ascontiguousarray(np.asarray(rgbs, dtype=np.float32).reshape(-1, 3)),
            pick_colors=pick_cols,
            instance_ids=id_arr,
            alphas=alpha_arr,
            is_transparent=is_trans,
        ))
    return groups, ungrouped


def _resolve_vertex_attrib_pointer(gl: Any):
    """Bypass PyOpenGL's contextdata wrapper on real ``OpenGL.*`` modules."""
    if str(getattr(gl, '__name__', '')).startswith('OpenGL.'):
        try:
            from OpenGL.raw.GL.VERSION.GL_2_0 import glVertexAttribPointer
            return glVertexAttribPointer
        except ImportError:
            pass
    return gl.glVertexAttribPointer


def _compile_shader(gl: Any, kind: Any, src: str):
    shader = gl.glCreateShader(kind)
    gl.glShaderSource(shader, src)
    gl.glCompileShader(shader)
    return shader if gl.glGetShaderiv(shader, gl.GL_COMPILE_STATUS) else None


class InstancedMeshDrawer:
    """Draws ``InstancedMeshGroup`` batches with ``glDrawArraysInstanced``."""

    def __init__(self) -> None:
        self._program = None
        self._uniform_locs: dict[str, int] = {}
        self._upload_key = None
        self._gpu_batches: list[dict[str, Any]] = []
        self._ungrouped: list[Any] = []
        self.upload_count = 0

    def _cache_uniform_locations(self, gl: Any, prog: Any) -> None:
        names = (
            'uMVP', 'uCamPos', 'uAlbedo', 'uUseOverrideAlbedo',
            'uFlatColor', 'uClipEnabled', 'uClipPlane',
            'uPickPerInstance', 'uSelectedInstance', 'uSelectTint', 'uShowEdges',
        )
        self._uniform_locs = {
            name: int(gl.glGetUniformLocation(prog, name)) for name in names
        }

    def _build_program(self, gl: Any) -> bool:
        from kenforma.ui.gl._shader_binary_cache import (
            try_load_program_binary,
            try_save_program_binary,
        )

        prog = gl.glCreateProgram()
        if try_load_program_binary(gl, prog, _INSTANCED_VERT_SRC, _INSTANCED_FRAG_SRC):
            self._program = prog
            self._cache_uniform_locations(gl, prog)
            return True
        vs = _compile_shader(gl, gl.GL_VERTEX_SHADER, _INSTANCED_VERT_SRC)
        fs = _compile_shader(gl, gl.GL_FRAGMENT_SHADER, _INSTANCED_FRAG_SRC)
        if vs is None or fs is None:
            return False
        gl.glAttachShader(prog, vs)
        gl.glAttachShader(prog, fs)
        gl.glLinkProgram(prog)
        if not gl.glGetProgramiv(prog, gl.GL_LINK_STATUS):
            return False
        try_save_program_binary(gl, prog, _INSTANCED_VERT_SRC, _INSTANCED_FRAG_SRC)
        self._program = prog
        self._cache_uniform_locations(gl, prog)
        return True

    def _upload_groups(self, gl: Any, groups: list[InstancedMeshGroup]) -> None:
        self._gpu_batches = []
        vap = _resolve_vertex_attrib_pointer(gl)
        for grp in groups:
            vao = int(gl.glGenVertexArrays(1))
            vbos = [int(gl.glGenBuffers(1)) for _ in range(4)]
            gl.glBindVertexArray(vao)
            for loc, vbo, data in ((0, vbos[0], grp.positions), (1, vbos[1], grp.normals)):
                gl.glBindBuffer(gl.GL_ARRAY_BUFFER, vbo)
                gl.glBufferData(gl.GL_ARRAY_BUFFER, data.nbytes, data, gl.GL_STATIC_DRAW)
                gl.glEnableVertexAttribArray(loc)
                vap(loc, 3, gl.GL_FLOAT, gl.GL_FALSE, 0, ctypes.c_void_p(0))
                gl.glVertexAttribDivisor(loc, 0)
            gl.glBindBuffer(gl.GL_ARRAY_BUFFER, vbos[2])
            gl.glBufferData(gl.GL_ARRAY_BUFFER, grp.transforms.nbytes, grp.transforms, gl.GL_STATIC_DRAW)
            for row in range(4):
                loc = 2 + row
                gl.glEnableVertexAttribArray(loc)
                vap(loc, 4, gl.GL_FLOAT, gl.GL_FALSE, 64, ctypes.c_void_p(row * 16))
                gl.glVertexAttribDivisor(loc, 1)
            gl.glBindBuffer(gl.GL_ARRAY_BUFFER, vbos[3])
            gl.glBufferData(gl.GL_ARRAY_BUFFER, grp.albedos.nbytes, grp.albedos, gl.GL_STATIC_DRAW)
            gl.glEnableVertexAttribArray(6)
            vap(6, 3, gl.GL_FLOAT, gl.GL_FALSE, 0, ctypes.c_void_p(0))
            gl.glVertexAttribDivisor(6, 1)
            if grp.pick_colors is not None:
                p_vbo = int(gl.glGenBuffers(1))
                gl.glBindBuffer(gl.GL_ARRAY_BUFFER, p_vbo)
                gl.glBufferData(gl.GL_ARRAY_BUFFER, grp.pick_colors.nbytes, grp.pick_colors, gl.GL_STATIC_DRAW)
                gl.glEnableVertexAttribArray(7)
                vap(7, 4, gl.GL_FLOAT, gl.GL_FALSE, 0, ctypes.c_void_p(0))
                gl.glVertexAttribDivisor(7, 1)
            if grp.instance_ids is not None:
                id_vbo = int(gl.glGenBuffers(1))
                gl.glBindBuffer(gl.GL_ARRAY_BUFFER, id_vbo)
                gl.glBufferData(gl.GL_ARRAY_BUFFER, grp.instance_ids.nbytes, grp.instance_ids, gl.GL_STATIC_DRAW)
                gl.glEnableVertexAttribArray(8)
                vap(8, 1, gl.GL_FLOAT, gl.GL_FALSE, 0, ctypes.c_void_p(0))
                gl.glVertexAttribDivisor(8, 1)
            alpha_arr = (
                grp.alphas
                if grp.alphas is not None
                else np.ones(grp.n_instances, dtype=np.float32)
            )
            a_vbo = int(gl.glGenBuffers(1))
            gl.glBindBuffer(gl.GL_ARRAY_BUFFER, a_vbo)
            gl.glBufferData(gl.GL_ARRAY_BUFFER, alpha_arr.nbytes, alpha_arr, gl.GL_STATIC_DRAW)
            gl.glEnableVertexAttribArray(9)
            vap(9, 1, gl.GL_FLOAT, gl.GL_FALSE, 0, ctypes.c_void_p(0))
            gl.glVertexAttribDivisor(9, 1)
            gl.glBindVertexArray(0)
            self._gpu_batches.append({
                'vao': vao, 'n_vertices': grp.n_vertices,
                'n_instances': grp.n_instances, 'total_triangles': grp.total_triangles,
                'is_transparent': bool(grp.is_transparent),
            })
        self.upload_count += 1

    def draw(
        self, gl: Any, meshes: Any, camera: Any, mvp: np.ndarray,
        *, albedo: tuple[float, float, float], use_override_albedo: bool,
        clip_plane=None, flat_color: bool = False,
        pick_per_instance: bool = False,
        selected_instance: int = -1,
        select_tint: tuple[float, float, float] = (0.20, 0.55, 1.0),
        show_edges: bool = True,
    ) -> tuple[int, list[Any]] | None:
        """Draw instanced groups (opaque pass then transparent pass) and return ``(tris, ungrouped)``."""
        if not supports_instancing(gl) or (self._program is None and not self._build_program(gl)):
            return None
        key = (
            id(meshes),
            getattr(meshes, 'n_triangles', 0),
            int(getattr(meshes, 'visibility_version', 0)),
        )
        if key != self._upload_key:
            groups, ungrouped = build_instanced_groups(meshes, default_albedo=albedo)
            self._upload_groups(gl, groups) if groups else setattr(self, '_gpu_batches', [])
            self._ungrouped = ungrouped
            self._upload_key = key

        if not self._gpu_batches:
            return 0, self._ungrouped

        eye = camera.position()
        locs = self._uniform_locs
        gl.glUseProgram(self._program)
        gl.glUniformMatrix4fv(locs['uMVP'], 1, gl.GL_TRUE, np.ascontiguousarray(mvp, dtype=np.float32))
        gl.glUniform3f(locs['uCamPos'], float(eye[0]), float(eye[1]), float(eye[2]))
        gl.glUniform3f(locs['uAlbedo'], float(albedo[0]), float(albedo[1]), float(albedo[2]))
        for name, val in (
            ('uUseOverrideAlbedo', 1 if (use_override_albedo or flat_color) else 0),
            ('uFlatColor', 1 if flat_color else 0),
            ('uClipEnabled', 0 if clip_plane is None else 1),
            ('uPickPerInstance', 1 if pick_per_instance else 0),
            ('uSelectedInstance', int(selected_instance)),
            ('uShowEdges', 1 if (show_edges and not flat_color and not pick_per_instance) else 0),
        ):
            loc = locs.get(name, -1)
            if loc != -1:
                gl.glUniform1i(loc, val)
        tloc = locs.get('uSelectTint', -1)
        if tloc != -1:
            gl.glUniform3f(tloc, float(select_tint[0]), float(select_tint[1]), float(select_tint[2]))
        ploc = locs.get('uClipPlane', -1)
        if ploc != -1:
            p = clip_plane or (0.0, 0.0, 1.0, 0.0)
            gl.glUniform4f(ploc, float(p[0]), float(p[1]), float(p[2]), float(p[3]))

        total_tris = 0
        opaque_batches = (
            self._gpu_batches
            if pick_per_instance
            else [b for b in self._gpu_batches if not b.get('is_transparent', False)]
        )
        trans_batches = (
            []
            if pick_per_instance
            else [b for b in self._gpu_batches if b.get('is_transparent', False)]
        )

        # Pass 1: opaque instances (or all visible instances during pick pass)
        blend_cap = getattr(gl, 'GL_BLEND', 0x0BE2)
        if callable(getattr(gl, 'glDisable', None)):
            gl.glDisable(blend_cap)
        if callable(getattr(gl, 'glDepthMask', None)):
            gl.glDepthMask(getattr(gl, 'GL_TRUE', 1))
        for batch in opaque_batches:
            gl.glBindVertexArray(batch['vao'])
            gl.glDrawArraysInstanced(gl.GL_TRIANGLES, 0, batch['n_vertices'], batch['n_instances'])
            total_tris += batch['total_triangles']

        # Pass 2: transparent instances with alpha blending and depth writes off
        if trans_batches:
            try:
                if callable(getattr(gl, 'glEnable', None)):
                    gl.glEnable(blend_cap)
                if callable(getattr(gl, 'glBlendFunc', None)):
                    gl.glBlendFunc(
                        getattr(gl, 'GL_SRC_ALPHA', 0x0302),
                        getattr(gl, 'GL_ONE_MINUS_SRC_ALPHA', 0x0303),
                    )
                if callable(getattr(gl, 'glDepthMask', None)):
                    gl.glDepthMask(getattr(gl, 'GL_FALSE', 0))
                for batch in trans_batches:
                    gl.glBindVertexArray(batch['vao'])
                    gl.glDrawArraysInstanced(gl.GL_TRIANGLES, 0, batch['n_vertices'], batch['n_instances'])
                    total_tris += batch['total_triangles']
            finally:
                if callable(getattr(gl, 'glDepthMask', None)):
                    gl.glDepthMask(getattr(gl, 'GL_TRUE', 1))
                if callable(getattr(gl, 'glDisable', None)):
                    gl.glDisable(blend_cap)

        gl.glBindVertexArray(0)
        return total_tris, self._ungrouped
