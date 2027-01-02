"""
kenforma.ui.gl.imported_mesh
============================
View-only triangle overlay for imported STEP bodies.

The SDF compiler stays a sphere tracer. This module tessellates the
foreign body and, when a GL context exists, draws the triangles with
the same camera the ray-marcher uses. No DualBrep, no mesh SDF.
"""

from __future__ import annotations

import math

import numpy as np

from kenforma.geometry.step_tessellate import (
    ImportedMeshSet,
    tessellate_imported_bodies,
)
from kenforma.ui.theme import default_face_albedo as _theme_face_albedo


def default_face_albedo(theme=None):
    """Imported-mesh face colour: live theme ``faces`` role."""
    return _theme_face_albedo(theme)


# Back-compat alias; the live function is :func:`default_face_albedo`.
_DEFAULT_ALBEDO = default_face_albedo()

_VERT_SRC = """
#version 330
uniform mat4 uMVP;
in vec3 aPos;
in vec3 aNormal;
out vec3 vNormal;
out vec3 vPos;
void main() {
    vPos = aPos;
    vNormal = aNormal;
    gl_Position = uMVP * vec4(aPos, 1.0);
}
"""

_FRAG_SRC = """
#version 330
in vec3 vNormal;
in vec3 vPos;
uniform vec3 uCamPos;
uniform vec3 uAlbedo;
uniform float uAlpha;
uniform int uClipEnabled;
uniform vec4 uClipPlane;
uniform int uFlatColor;
out vec4 FragColor;
void main() {
    if (uClipEnabled != 0
        && dot(vPos, uClipPlane.xyz) - uClipPlane.w > 0.0) {
        discard;
    }
    if (uFlatColor != 0) {
        FragColor = vec4(uAlbedo, uAlpha);
        return;
    }
    vec3 n = normalize(vNormal);
    vec3 l = normalize(uCamPos - vPos);
    float ndotl = max(abs(dot(n, l)), 0.18);
    FragColor = vec4(uAlbedo * ndotl, uAlpha);
}
"""

_pack_calls = 0


def pack_call_count() -> int:
    return _pack_calls


def reset_pack_calls() -> None:
    global _pack_calls
    _pack_calls = 0


def collect_imported_meshes(part, *, undrawn=None) -> ImportedMeshSet:
    """Tessellate active imported bodies (and OCC fallback meshes for skipped SDF features).

    A pairing mismatch (``zip(..., strict=True)``) or any other
    tessellate failure is recorded on ``ImportedMeshSet.errors`` so
    the overlay can show a message instead of going blank.
    """
    try:
        result = tessellate_imported_bodies(part)
    except ValueError as exc:
        return ImportedMeshSet(errors=[_overlay_failure(exc)])
    except Exception as exc:
        return ImportedMeshSet(errors=[_overlay_failure(exc)])

    if result.is_empty():
        try:
            from kenforma.ui.gl._occ_mesh_fallback import (
                has_occ_resolvable_undrawn,
                tessellate_part_for_viewport,
            )

            if undrawn is None:
                from kenforma.ui.gl.compiler import GlslSdfCompiler

                probe = GlslSdfCompiler(occ_fallback=False)
                probe.compile(part)
                undrawn_rows = probe.last_undrawn
            else:
                undrawn_rows = undrawn
            if has_occ_resolvable_undrawn(part, undrawn_rows):
                fb = tessellate_part_for_viewport(part)
                if fb is not None and not fb.n_triangles == 0:
                    result.meshes.append(fb.to_tessellation_mesh())
        except Exception:
            pass
    return result


def collect_assembly_imported_meshes(
    assembly,
    undrawn=(),
    *,
    linear_deflection_mm: float | None = None,
) -> tuple[ImportedMeshSet, list]:
    """Collect world-transformed OCC/Sub-D fallback meshes for assembly leaves."""
    try:
        from kenforma.ui.gl._occ_mesh_fallback import collect_assembly_occ_fallback

        return collect_assembly_occ_fallback(
            assembly, undrawn, linear_deflection_mm=linear_deflection_mm,
        )
    except Exception:
        return ImportedMeshSet(), list(undrawn or ())


def filter_resolved_part_undrawn(part, undrawn, meshes: ImportedMeshSet) -> list:
    """Drop OCC-resolvable undrawn notices once ``meshes`` carries a fallback mesh."""
    from kenforma.ui.gl._occ_mesh_fallback import (
        filter_resolved_part_undrawn as _filter_resolved_part_undrawn,
    )

    return _filter_resolved_part_undrawn(part, undrawn, meshes)


def _overlay_failure(exc: BaseException) -> str:
    return f'Imported overlay could not be drawn: {exc}'


def look_at_mvp(camera, width: int, height: int) -> np.ndarray:
    """Row-major 4×4 MVP matching the SDF ray-marcher's Z-up basis and fov scale.

    Uses :func:`kenforma.gpu.view_basis.pole_safe_basis` with
    :func:`kenforma.ui.gl.camera.screen_up` (world +Z default) and
    ``f = 2.0 / tan(fov / 2)`` so every 3D point projects to the exact
    same NDC ``(x, y)`` as ``shaders.py``'s ``uv = (frag - res*0.5)/res.y``.
    """
    from kenforma.gpu.view_basis import pole_safe_basis
    from kenforma.ui.gl.camera import screen_up

    eye = np.asarray(camera.position(), dtype=np.float64)
    target = np.asarray(camera.target, dtype=np.float64)
    ref_up = screen_up(camera)
    if ref_up is None:
        ref_up = (0.0, 0.0, 1.0)
    try:
        fwd, right, up = pole_safe_basis(eye, target, ref_up)
    except ValueError:
        fwd = np.array([0.0, 0.0, -1.0], dtype=np.float64)
        right = np.array([1.0, 0.0, 0.0], dtype=np.float64)
        up = np.array([0.0, 1.0, 0.0], dtype=np.float64)

    view = np.eye(4, dtype=np.float64)
    view[0, 0:3] = right
    view[1, 0:3] = up
    view[2, 0:3] = -fwd
    view[0, 3] = -float(np.dot(right, eye))
    view[1, 3] = -float(np.dot(up, eye))
    view[2, 3] = float(np.dot(fwd, eye))

    aspect = float(width) / float(height) if height else 1.0
    fov = float(getattr(camera, 'fov', 45.0))
    dist = float(getattr(camera, 'distance', 0.35))
    near = max(0.001, dist * 0.05)
    far = max(near + 1.0, dist * 20.0)
    proj = _perspective(fov, aspect, near, far)
    return np.ascontiguousarray(proj @ view, dtype=np.float32)


def _perspective(fov_deg: float, aspect: float, near: float, far: float
                 ) -> np.ndarray:
    """Perspective matrix matching the SDF ray-marcher's ``uv ± 0.5`` (``f = 2/tan``)."""
    f = 2.0 / math.tan(math.radians(fov_deg) * 0.5)
    m = np.zeros((4, 4), dtype=np.float64)
    m[0, 0] = f / (aspect if aspect else 1.0)
    m[1, 1] = f
    m[2, 2] = (far + near) / (near - far)
    m[2, 3] = (2.0 * far * near) / (near - far)
    m[3, 2] = -1.0
    return m


def _mesh_draw_ranges(meshes: ImportedMeshSet, default_albedo: tuple) -> list:
    """Group consecutive visible meshes by (albedo, alpha) into ``(vertex_offset, vertex_count, rgb, alpha)``."""
    ranges = []
    offset = 0
    for mesh in meshes:
        if bool(getattr(mesh, 'hidden', False)):
            continue
        alpha = float(getattr(mesh, 'alpha', 1.0))
        if alpha <= 1e-4:
            continue
        alpha = min(1.0, alpha)
        vcount = int(len(mesh.indices)) * 3
        if vcount <= 0:
            continue
        rgb = getattr(mesh, 'albedo', None) or default_albedo
        rgb_t = (float(rgb[0]), float(rgb[1]), float(rgb[2]))
        if ranges and ranges[-1][2] == rgb_t and abs(ranges[-1][3] - alpha) < 1e-6:
            prev_off, prev_cnt, _, _ = ranges[-1]
            ranges[-1] = (prev_off, prev_cnt + vcount, rgb_t, alpha)
        else:
            ranges.append((offset, vcount, rgb_t, alpha))
        offset += vcount
    return ranges


def packed_arrays(meshes: ImportedMeshSet):
    """Concatenate visible meshes into GL-uploadable arrays via vectorized NumPy indexing, or ``None``."""
    if meshes is None or meshes.is_empty():
        return None
    pos_chunks = []
    nrm_chunks = []
    for mesh in meshes:
        if bool(getattr(mesh, 'hidden', False)):
            continue
        if float(getattr(mesh, 'alpha', 1.0)) <= 1e-4:
            continue
        idx = np.asarray(mesh.indices, dtype=np.int32)
        if idx.size == 0:
            continue
        idx = idx.reshape(-1, 3)
        pos = np.asarray(mesh.positions, dtype=np.float32).reshape(-1, 3)
        nrm = np.asarray(mesh.normals, dtype=np.float32).reshape(-1, 3)
        n_tri = min(idx.shape[0], nrm.shape[0])
        if n_tri <= 0:
            continue
        pos_chunks.append(pos[idx[:n_tri].reshape(-1)])
        nrm_chunks.append(np.repeat(nrm[:n_tri], 3, axis=0))
    if not pos_chunks:
        return None
    if len(pos_chunks) == 1:
        return (
            np.ascontiguousarray(pos_chunks[0], dtype=np.float32),
            np.ascontiguousarray(nrm_chunks[0], dtype=np.float32),
        )
    return (
        np.ascontiguousarray(np.concatenate(pos_chunks, axis=0), dtype=np.float32),
        np.ascontiguousarray(np.concatenate(nrm_chunks, axis=0), dtype=np.float32),
    )


def _set_imported_depth(gl, depth_test: bool) -> bool:
    """Set ``GL_DEPTH_TEST`` explicitly; return the prior enable flag."""
    cap = getattr(gl, 'GL_DEPTH_TEST', 0x0B71)
    try:
        prev = bool(gl.glIsEnabled(cap))
    except Exception:
        prev = False
    if depth_test:
        gl.glEnable(cap)
    else:
        gl.glDisable(cap)
    return prev


def _restore_imported_depth(gl, prev: bool) -> None:
    """Put ``GL_DEPTH_TEST`` back so a pick draw cannot leak on or off."""
    cap = getattr(gl, 'GL_DEPTH_TEST', 0x0B71)
    if prev:
        gl.glEnable(cap)
    else:
        gl.glDisable(cap)


class ImportedMeshDrawer:
    """Owns the overlay program and VBO. Created on first paint."""

    def __init__(self):
        self._program = None
        self._vao = None
        self._pos_vbo = None
        self._nrm_vbo = None
        self._n_vertices = 0
        self._upload_key = None
        self._gpu_key = None
        self._packed = None
        self._instanced = None
        self._uniform_locs = {}
        self._ranges_cache = (None, None)
        self.pack_count = 0

    def ensure_packed(self, meshes: ImportedMeshSet):
        """Pack once per upload key. N paints of one load → 1 pack."""
        global _pack_calls
        key = (
            id(meshes),
            getattr(meshes, 'n_triangles', 0),
            int(getattr(meshes, 'visibility_version', 0)),
        )
        if key != self._upload_key or self._packed is None:
            self._packed = packed_arrays(meshes)
            self._upload_key = key
            self._gpu_key = None
            self.pack_count += 1
            _pack_calls += 1
        return self._packed

    def draw(self, gl, meshes: ImportedMeshSet, camera, width, height,
             *, albedo=None, depth_test=False, mvp=None,
             clip_plane=None, flat_color=False,
             pick_per_instance=False, selected_instance=-1,
             select_tint=(0.20, 0.55, 1.0), show_edges=True) -> int:
        """Draw and return the triangle count uploaded, or 0."""
        explicit_albedo = albedo is not None
        if albedo is None:
            albedo = default_face_albedo()
        from kenforma.ui.gl._instanced_mesh_drawer import (
            InstancedMeshDrawer, should_use_instanced_draw, supports_instancing,
        )
        if should_use_instanced_draw(meshes) and supports_instancing(gl):
            self._instanced = self._instanced or InstancedMeshDrawer()
            prev_depth = _set_imported_depth(gl, depth_test)
            try:
                if depth_test:
                    if getattr(gl, 'glDepthFunc', None) is not None: gl.glDepthFunc(getattr(gl, 'GL_LEQUAL', 0x0203))
                    gl.glDepthMask(gl.GL_TRUE)
                inst_res = self._instanced.draw(
                    gl, meshes, camera, look_at_mvp(camera, width, height) if mvp is None else mvp,
                    albedo=albedo, use_override_albedo=explicit_albedo, clip_plane=clip_plane,
                    flat_color=flat_color, pick_per_instance=pick_per_instance,
                    selected_instance=selected_instance, select_tint=select_tint, show_edges=show_edges)
            finally:
                _restore_imported_depth(gl, prev_depth)
            if inst_res is not None and not inst_res[1]:
                return inst_res[0]
        packed = self.ensure_packed(meshes)
        if packed is None:
            return 0
        positions, normals = packed
        if self._program is None:
            if not self._build_program(gl):
                return 0
        if self._gpu_key != self._upload_key:
            self._upload(gl, positions, normals)
            self._gpu_key = self._upload_key
        if self._n_vertices == 0:
            return 0

        if mvp is None:
            mvp = look_at_mvp(camera, width, height)
        eye = camera.position()
        locs = self._uniform_locs
        gl.glUseProgram(self._program)
        gl.glUniformMatrix4fv(locs['uMVP'], 1, gl.GL_TRUE, np.ascontiguousarray(mvp, dtype=np.float32))
        gl.glUniform3f(locs['uCamPos'], float(eye[0]), float(eye[1]), float(eye[2]))
        albedo_loc = locs['uAlbedo']
        alpha_loc = locs.get('uAlpha', -1)
        u1f = getattr(gl, 'glUniform1f', None)
        gl.glUniform3f(albedo_loc, float(albedo[0]), float(albedo[1]), float(albedo[2]))
        if alpha_loc != -1 and callable(u1f):
            u1f(alpha_loc, 1.0)
        if locs['uFlatColor'] != -1:
            gl.glUniform1i(locs['uFlatColor'], 1 if flat_color else 0)
        if locs['uClipEnabled'] != -1:
            gl.glUniform1i(locs['uClipEnabled'], 0 if clip_plane is None else 1)
        if locs['uClipPlane'] != -1:
            p = clip_plane or (0.0, 0.0, 1.0, 0.0)
            gl.glUniform4f(locs['uClipPlane'], float(p[0]), float(p[1]), float(p[2]), float(p[3]))
        prev_depth = _set_imported_depth(gl, depth_test)
        try:
            if depth_test:
                if getattr(gl, 'glDepthFunc', None) is not None:
                    gl.glDepthFunc(getattr(gl, 'GL_LEQUAL', 0x0203))
                gl.glDepthMask(gl.GL_TRUE)
            gl.glBindVertexArray(self._vao)
            if flat_color or explicit_albedo:
                gl.glDrawArrays(gl.GL_TRIANGLES, 0, self._n_vertices)
            else:
                rkey = (self._upload_key, albedo)
                if self._ranges_cache[0] != rkey:
                    self._ranges_cache = (rkey, _mesh_draw_ranges(meshes, albedo))
                opaque_ranges = [r for r in self._ranges_cache[1] if r[3] >= 0.999]
                trans_ranges = [r for r in self._ranges_cache[1] if r[3] < 0.999]
                for start, count, rgb, alpha in opaque_ranges:
                    gl.glUniform3f(albedo_loc, rgb[0], rgb[1], rgb[2])
                    if alpha_loc != -1 and callable(u1f):
                        u1f(alpha_loc, alpha)
                    gl.glDrawArrays(gl.GL_TRIANGLES, start, count)
                if trans_ranges:
                    blend_cap = getattr(gl, 'GL_BLEND', 0x0BE2)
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
                        for start, count, rgb, alpha in trans_ranges:
                            gl.glUniform3f(albedo_loc, rgb[0], rgb[1], rgb[2])
                            if alpha_loc != -1 and callable(u1f):
                                u1f(alpha_loc, alpha)
                            gl.glDrawArrays(gl.GL_TRIANGLES, start, count)
                    finally:
                        if callable(getattr(gl, 'glDepthMask', None)):
                            gl.glDepthMask(getattr(gl, 'GL_TRUE', 1))
                        if callable(getattr(gl, 'glDisable', None)):
                            gl.glDisable(blend_cap)
            gl.glBindVertexArray(0)
            return self._n_vertices // 3
        finally:
            _restore_imported_depth(gl, prev_depth)

    def _build_program(self, gl) -> bool:
        vs = _compile(gl, gl.GL_VERTEX_SHADER, _VERT_SRC)
        fs = _compile(gl, gl.GL_FRAGMENT_SHADER, _FRAG_SRC)
        if vs is None or fs is None:
            return False
        prog = gl.glCreateProgram()
        gl.glAttachShader(prog, vs)
        gl.glAttachShader(prog, fs)
        gl.glLinkProgram(prog)
        if not gl.glGetProgramiv(prog, gl.GL_LINK_STATUS):
            return False
        self._program = prog
        self._uniform_locs = {
            n: int(gl.glGetUniformLocation(prog, n))
            for n in ('uMVP', 'uCamPos', 'uAlbedo', 'uAlpha', 'uFlatColor', 'uClipEnabled', 'uClipPlane')
        }
        return True

    def _upload(self, gl, positions, normals) -> None:
        if self._vao is None:
            self._vao = int(gl.glGenVertexArrays(1))
            self._pos_vbo = int(gl.glGenBuffers(1))
            self._nrm_vbo = int(gl.glGenBuffers(1))
        self._n_vertices = int(len(positions))
        gl.glBindVertexArray(self._vao)
        _buffer_attrib(gl, self._pos_vbo, 0, positions)
        _buffer_attrib(gl, self._nrm_vbo, 1, normals)
        gl.glBindVertexArray(0)


def _compile(gl, kind, src):
    shader = gl.glCreateShader(kind)
    gl.glShaderSource(shader, src)
    gl.glCompileShader(shader)
    if not gl.glGetShaderiv(shader, gl.GL_COMPILE_STATUS):
        return None
    return shader


def _buffer_attrib(gl, vbo, location, data) -> None:
    import ctypes
    from kenforma.ui.gl._instanced_mesh_drawer import _resolve_vertex_attrib_pointer
    gl.glBindBuffer(gl.GL_ARRAY_BUFFER, vbo)
    gl.glBufferData(gl.GL_ARRAY_BUFFER, data.nbytes, data, gl.GL_STATIC_DRAW)
    gl.glEnableVertexAttribArray(location)
    _resolve_vertex_attrib_pointer(gl)(location, 3, gl.GL_FLOAT, gl.GL_FALSE, 0, ctypes.c_void_p(0))
