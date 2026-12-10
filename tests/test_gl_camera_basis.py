"""
tests/test_gl_camera_basis.py
=============================
The raymarcher's camera basis has to stay finite when forward is
parallel to world up.

``kenforma/ui/gl/shaders.py`` builds

    right = normalize(cross(fwd, refUp))

with ``refUp`` world +Z when ``uCamUp`` is zero. That cross is
zero for a straight-up or straight-down view. ``normalize(0)`` is
NaN, so the frame is blank and picks break. ``OrbitCamera`` and
the ViewCube snap stay a tenth of a degree off the pole, which is
enough at the origin. At 0.01 m the leftover lateral offset is
about 1.7e-5 m, and float32 rounds it to zero once the target
sits near 1000 m. The look is then exactly ±Z and the NaN comes
back unless the fallback runs.

``kenforma.gpu.culling._basis`` falls back to +Y, then +X, when
``|cross(fwd, +Z)|`` is below 1e-9. The shader does the same
thing, and these tests are the Python mirror of that choice:
finite and orthonormal at the ±Z poles, the plain +Z cross
everywhere else, and the same right/up culling produces when the
fallback runs.

Nothing here needs a GPU. The llvmpipe compile runs in a child
process, so its EGL platform and software-rasterizer variables
never land in the worker, and it is skipped when no offscreen
context is available.
"""

from __future__ import annotations

import json
import math
import os
import re
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

from kenforma.gpu.culling import _basis as culling_basis
from kenforma.ui.gl.camera import OrbitCamera
from tests.llvmpipe_child import egl_initialized, prepare_llvmpipe_child_env

_X = np.array([1.0, 0.0, 0.0])
_Y = np.array([0.0, 1.0, 0.0])
_Z = np.array([0.0, 0.0, 1.0])
_POLE_EPS = 1e-9

_SHADERS = (
    Path(__file__).resolve().parents[1]
    / 'kenforma' / 'ui' / 'gl' / 'shaders.py'
)


def shader_basis(fwd) -> tuple:
    """``(forward, right, up)`` — the fragment shader when ``uCamUp`` is zero.

    ``fwd`` is the unnormalized ``uCamTarget - uCamPos``. Zero
    ``uCamUp`` is world +Z. The pole test is culling's: normalize
    ``cross(fwd, +Z)`` when its length is at least 1e-9, otherwise
    ``cross(fwd, +Y)``, and ``cross(fwd, +X)`` if that is also short.
    """
    fwd = np.asarray(fwd, dtype=np.float64)
    n = float(np.linalg.norm(fwd))
    if n == 0.0:
        raise ValueError('camera position and target coincide')
    fwd = fwd / n
    right = np.cross(fwd, _Z)
    if float(np.linalg.norm(right)) < _POLE_EPS:
        right = np.cross(fwd, _Y)
        if float(np.linalg.norm(right)) < _POLE_EPS:
            right = np.cross(fwd, _X)
    right = right / float(np.linalg.norm(right))
    up = np.cross(right, fwd)
    return fwd, right, up


def legacy_basis(fwd) -> tuple:
    """The pre-fallback basis: ``normalize(cross(fwd, +Z))``."""
    fwd = np.asarray(fwd, dtype=np.float64)
    fwd = fwd / np.linalg.norm(fwd)
    right = np.cross(fwd, _Z)
    right = right / np.linalg.norm(right)
    up = np.cross(right, fwd)
    return fwd, right, up


def _f32_pair(cam_pos, cam_target):
    """Eye and target the way ``glUniform3f`` delivers them."""
    eye = np.asarray(cam_pos, dtype=np.float32).astype(np.float64)
    tgt = np.asarray(cam_target, dtype=np.float32).astype(np.float64)
    return eye, tgt


def basis_from_uniforms(cam_pos, cam_target):
    eye, tgt = _f32_pair(cam_pos, cam_target)
    return shader_basis(tgt - eye)


def _orbit_uniforms(target, elevation, azimuth=0.0, distance=0.01):
    """Float32 eye/target for an orbit pose, via ``OrbitCamera``."""
    cam = OrbitCamera()
    cam.azimuth = float(azimuth)
    cam.elevation = float(elevation)
    cam.distance = float(distance)
    cam.target = np.asarray(target, dtype=np.float64)
    eye = np.asarray(cam.position(), dtype=np.float32)
    tgt = np.asarray(target, dtype=np.float32)
    return eye, tgt


def _assert_orthonormal(fwd, right, up, atol=1e-9):
    assert np.isfinite(fwd).all()
    assert np.isfinite(right).all()
    assert np.isfinite(up).all()
    assert np.linalg.norm(fwd) == pytest.approx(1.0, abs=atol)
    assert np.linalg.norm(right) == pytest.approx(1.0, abs=atol)
    assert np.linalg.norm(up) == pytest.approx(1.0, abs=atol)
    assert float(np.dot(fwd, right)) == pytest.approx(0.0, abs=atol)
    assert float(np.dot(fwd, up)) == pytest.approx(0.0, abs=atol)
    assert float(np.dot(right, up)) == pytest.approx(0.0, abs=atol)
    np.testing.assert_allclose(up, np.cross(right, fwd), atol=atol)


def _camera_basis_block() -> str:
    """The shader's basis, from the eye subtraction through the ray."""
    text = _SHADERS.read_text(encoding='utf-8')
    idx = text.find('uCamTarget - uCamPos')
    assert idx != -1, 'shader no longer subtracts uCamTarget - uCamPos'
    start = idx
    for _ in range(8):
        prev = text.rfind('\n', 0, start)
        if prev == -1:
            start = 0
            break
        start = prev
    end = text.find('vec3 rd', idx)
    assert end != -1, 'shader ray no longer follows the camera basis'
    return text[start:end]


class TestPoleBasis:
    """Exact ±Z, and the float32 collapse just off the pole."""

    @pytest.mark.parametrize('sign', [1.0, -1.0])
    def test_exact_pole_is_finite_and_orthonormal(self, sign):
        fwd, right, up = shader_basis((0.0, 0.0, sign))
        _assert_orthonormal(fwd, right, up)
        np.testing.assert_allclose(fwd, (0.0, 0.0, sign), atol=1e-12)

    @pytest.mark.parametrize('sign', [1.0, -1.0])
    def test_exact_pole_matches_culling_fallback(self, sign):
        eye = np.array([0.0, 0.0, 0.0])
        tgt = np.array([0.0, 0.0, sign])
        got = shader_basis(tgt - eye)
        want = culling_basis(eye, tgt)
        for g, w in zip(got, want):
            np.testing.assert_allclose(g, w, atol=1e-12)

    @pytest.mark.parametrize('elevation', [89.9, -89.9])
    @pytest.mark.parametrize('azimuth', [0.0, 30.0, 45.0])
    @pytest.mark.parametrize('target', [
        (0.0, 0.0, 0.0),
        (10.0, 10.0, 10.0),
        (1000.0, 1000.0, 1000.0),
    ])
    def test_89_9_degrees_stays_finite_at_any_target(
            self, elevation, azimuth, target):
        eye, tgt = _orbit_uniforms(target, elevation, azimuth)
        fwd, right, up = basis_from_uniforms(eye, tgt)
        _assert_orthonormal(fwd, right, up)
        cf, cr, cu = culling_basis(eye, tgt)
        np.testing.assert_allclose(fwd, cf, atol=1e-12)
        np.testing.assert_allclose(right, cr, atol=1e-12)
        np.testing.assert_allclose(up, cu, atol=1e-12)

    def test_far_target_at_89_9_is_the_pole_in_float32(self):
        """The lateral offset that survives at the origin rounds away at 1000 m.

        The along-view offset stays, so the float32 look is exactly
        −Z. Without the fallback, ``normalize(cross(fwd, +Z))`` is
        NaN. With it, right/up are culling's pole basis for that look.
        """
        eye, tgt = _orbit_uniforms((1000.0, 1000.0, 1000.0), 89.9, 0.0)
        diff = tgt.astype(np.float64) - eye.astype(np.float64)
        assert float(np.linalg.norm(diff)) > 0.0
        raw = np.cross(diff / np.linalg.norm(diff), _Z)
        assert float(np.linalg.norm(raw)) <= _POLE_EPS
        with np.errstate(invalid='ignore', divide='ignore'):
            _lf, legacy_right, legacy_up = legacy_basis(diff)
        assert not np.isfinite(legacy_right).all()
        assert not np.isfinite(legacy_up).all()

        fwd, right, up = basis_from_uniforms(eye, tgt)
        _assert_orthonormal(fwd, right, up)
        np.testing.assert_allclose(fwd, (0.0, 0.0, -1.0), atol=1e-12)
        _cf, cr, cu = culling_basis(
            np.array([0.0, 0.0, 1.0]), np.array([0.0, 0.0, 0.0]))
        np.testing.assert_allclose(right, cr, atol=1e-12)
        np.testing.assert_allclose(up, cu, atol=1e-12)

    @pytest.mark.parametrize('target', [(0.0, 0.0, 0.0), (10.0, 10.0, 10.0)])
    def test_near_target_at_89_9_keeps_the_non_pole_basis(self, target):
        eye, tgt = _orbit_uniforms(target, 89.9, 30.0)
        diff = tgt.astype(np.float64) - eye.astype(np.float64)
        unit = diff / np.linalg.norm(diff)
        assert float(np.linalg.norm(np.cross(unit, _Z))) > _POLE_EPS
        got = shader_basis(diff)
        old = legacy_basis(diff)
        for g, w in zip(got, old):
            np.testing.assert_allclose(g, w, atol=1e-12)


class TestNonPoleUnchanged:
    def test_random_directions_match_the_old_cross(self):
        rng = np.random.default_rng(2556)
        seen = 0
        for _ in range(80):
            fwd = rng.normal(size=3)
            fwd = fwd / np.linalg.norm(fwd)
            if abs(float(fwd[2])) > 0.99:
                continue
            got = shader_basis(fwd)
            old = legacy_basis(fwd)
            _assert_orthonormal(*got)
            for g, w in zip(got, old):
                np.testing.assert_allclose(g, w, atol=1e-12)
            seen += 1
        assert seen >= 40

    def test_just_off_the_epsilon_matches_culling_on_both_sides(self):
        eye = np.zeros(3)
        for scale in (1e-12, 1e-6):
            tgt = np.array([scale, 0.0, 1.0])
            got = shader_basis(tgt - eye)
            want = culling_basis(eye, tgt)
            for g, w in zip(got, want):
                np.testing.assert_allclose(g, w, atol=1e-12)
        # The wide one is the ordinary normalize(cross) path.
        wide = np.array([1e-6, 0.0, 1.0])
        for g, w in zip(shader_basis(wide), legacy_basis(wide)):
            np.testing.assert_allclose(g, w, atol=1e-12)


class TestShaderSource:
    def test_fallback_sits_on_the_camera_basis(self):
        block = _camera_basis_block()
        assert re.search(
            r'refUp\s*=\s*vec3\s*\(\s*0\.0\s*,\s*0\.0\s*,\s*1\.0\s*\)',
            block,
        ), block
        assert re.search(r'1e-9', block), block
        assert re.search(
            r'cross\s*\(\s*fwd\s*,\s*vec3\s*\(\s*0\.0\s*,\s*1\.0\s*,\s*0\.0\s*\)\s*\)',
            block,
        ), block
        assert re.search(
            r'cross\s*\(\s*fwd\s*,\s*vec3\s*\(\s*1\.0\s*,\s*0\.0\s*,\s*0\.0\s*\)\s*\)',
            block,
        ), block
        assert re.search(r'fallback', block, re.IGNORECASE), block


def _assembled_fragment() -> str:
    from kenforma.gpu.brick_shader import BRICK_FETCH_GLSL
    from kenforma.gpu.face_highlight import face_highlight_glsl
    from kenforma.gpu.material_texture import material_fetch_glsl
    from kenforma.ui.gl.shaders import _FRAG_TEMPLATE, apply_frag_template
    return apply_frag_template(_FRAG_TEMPLATE, {
        'SDF_SCENE': 'float sdf_scene(vec3 p) { return 1e9; }',
        'SDF_INSTANCE_ID_STUB': '\nint sdf_instance_id(vec3 p) { return 0; }\n',
        'BRICK_FETCH': BRICK_FETCH_GLSL,
        'FACE_HIGHLIGHT': face_highlight_glsl(),
        'MATERIAL_FETCH': material_fetch_glsl(),
    })


class _NoLlvmPipe(Exception):
    pass


# Set only in the child. PyOpenGL locks its platform on first import,
# and these three variables are process-wide, so a worker that imported
# OpenGL after this test would otherwise stay on EGL / llvmpipe.
_LLVMPIPE_ENV = {
    'PYOPENGL_PLATFORM': 'egl',
    'LIBGL_ALWAYS_SOFTWARE': '1',
    'GALLIUM_DRIVER': 'llvmpipe',
}

_LLVMPIPE_CHILD_BOOT = """
import importlib.util
import sys
path = sys.argv[1]
spec = importlib.util.spec_from_file_location('gl_camera_basis_child', path)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
mod.llvmpipe_child_main()
"""


def _draw_pole_on_llvmpipe():
    """Compile the shipping fragment shader and draw a pole ray.

    Returns ``(renderer, pixels)`` for a 4×4 RGBA32F framebuffer.
    The scene SDF is a miss, so the pixel is the background written
    from the camera ray. A NaN basis comes back as non-finite pixels.

    Call this only from :func:`llvmpipe_child_main`. The parent test
    never imports OpenGL.
    """
    try:
        from OpenGL.EGL import (
            EGL_ALPHA_SIZE,
            EGL_BLUE_SIZE,
            EGL_CONTEXT_MAJOR_VERSION,
            EGL_CONTEXT_MINOR_VERSION,
            EGL_CONTEXT_OPENGL_CORE_PROFILE_BIT,
            EGL_CONTEXT_OPENGL_PROFILE_MASK,
            EGL_DEFAULT_DISPLAY,
            EGL_GREEN_SIZE,
            EGL_HEIGHT,
            EGL_NONE,
            EGL_NO_CONTEXT,
            EGL_NO_SURFACE,
            EGL_OPENGL_API,
            EGL_OPENGL_BIT,
            EGL_PBUFFER_BIT,
            EGL_RED_SIZE,
            EGL_RENDERABLE_TYPE,
            EGL_SURFACE_TYPE,
            EGL_WIDTH,
            EGLConfig,
            eglBindAPI,
            eglChooseConfig,
            eglCreateContext,
            eglCreatePbufferSurface,
            eglDestroyContext,
            eglDestroySurface,
            eglGetDisplay,
            eglInitialize,
            eglMakeCurrent,
            eglTerminate,
        )
        from OpenGL.GL import (
            GL_COLOR_ATTACHMENT0,
            GL_COMPILE_STATUS,
            GL_FLOAT,
            GL_FRAGMENT_SHADER,
            GL_FRAMEBUFFER,
            GL_FRAMEBUFFER_COMPLETE,
            GL_LINK_STATUS,
            GL_NEAREST,
            GL_RENDERER,
            GL_RGBA,
            GL_RGBA32F,
            GL_TEXTURE_2D,
            GL_TEXTURE_MAG_FILTER,
            GL_TEXTURE_MIN_FILTER,
            GL_TRIANGLES,
            GL_VERTEX_SHADER,
            glAttachShader,
            glBindFramebuffer,
            glBindTexture,
            glBindVertexArray,
            glCheckFramebufferStatus,
            glCompileShader,
            glCreateProgram,
            glCreateShader,
            glDrawArrays,
            glFramebufferTexture2D,
            glGenFramebuffers,
            glGenTextures,
            glGenVertexArrays,
            glGetProgramInfoLog,
            glGetShaderInfoLog,
            glGetShaderiv,
            glGetProgramiv,
            glGetString,
            glGetUniformLocation,
            glLinkProgram,
            glReadPixels,
            glShaderSource,
            glTexImage2D,
            glTexParameteri,
            glUniform1f,
            glUniform2f,
            glUniform3f,
            glUseProgram,
            glViewport,
        )
    except Exception as exc:
        raise _NoLlvmPipe(f'PyOpenGL/EGL unavailable: {exc}') from exc

    from ctypes import c_int

    from kenforma.ui.gl.shaders import _VERT_SRC

    dpy = eglGetDisplay(EGL_DEFAULT_DISPLAY)
    if not egl_initialized(eglInitialize, dpy, c_int(), c_int()):
        raise _NoLlvmPipe('eglInitialize failed')
    # Release before the child exits so EGL teardown does not write
    # a driver error over the JSON on stderr. The parent never makes
    # a context current.
    ctx = None
    surf = None
    try:
        if not eglBindAPI(EGL_OPENGL_API):
            raise _NoLlvmPipe('eglBindAPI(OpenGL) failed')
        config_attribs = (c_int * 13)(
            EGL_SURFACE_TYPE, EGL_PBUFFER_BIT,
            EGL_RENDERABLE_TYPE, EGL_OPENGL_BIT,
            EGL_RED_SIZE, 8, EGL_GREEN_SIZE, 8,
            EGL_BLUE_SIZE, 8, EGL_ALPHA_SIZE, 8,
            EGL_NONE,
        )
        num = c_int()
        configs = (EGLConfig * 1)()
        if not eglChooseConfig(dpy, config_attribs, configs, 1, num) or num.value < 1:
            raise _NoLlvmPipe('no EGL pbuffer config')
        ctx_attribs = (c_int * 7)(
            EGL_CONTEXT_MAJOR_VERSION, 3,
            EGL_CONTEXT_MINOR_VERSION, 3,
            EGL_CONTEXT_OPENGL_PROFILE_MASK, EGL_CONTEXT_OPENGL_CORE_PROFILE_BIT,
            EGL_NONE,
        )
        ctx = eglCreateContext(dpy, configs[0], EGL_NO_CONTEXT, ctx_attribs)
        surf = eglCreatePbufferSurface(
            dpy, configs[0], (c_int * 5)(EGL_WIDTH, 16, EGL_HEIGHT, 16, EGL_NONE))
        if not ctx or not surf or not eglMakeCurrent(dpy, surf, surf, ctx):
            raise _NoLlvmPipe('could not make an EGL 3.3 context current')

        renderer = glGetString(GL_RENDERER) or b''
        if b'llvmpipe' not in renderer.lower():
            raise _NoLlvmPipe(f'renderer is not llvmpipe: {renderer!r}')

        def _compile(kind, src):
            shader = glCreateShader(kind)
            glShaderSource(shader, src)
            glCompileShader(shader)
            ok = c_int()
            glGetShaderiv(shader, GL_COMPILE_STATUS, ok)
            if not ok.value:
                log = glGetShaderInfoLog(shader)
                text = log.decode() if isinstance(log, bytes) else str(log)
                raise AssertionError(text)
            return shader

        prog = glCreateProgram()
        glAttachShader(prog, _compile(GL_VERTEX_SHADER, _VERT_SRC))
        glAttachShader(prog, _compile(GL_FRAGMENT_SHADER, _assembled_fragment()))
        glLinkProgram(prog)
        linked = c_int()
        glGetProgramiv(prog, GL_LINK_STATUS, linked)
        if not linked.value:
            log = glGetProgramInfoLog(prog)
            text = log.decode() if isinstance(log, bytes) else str(log)
            raise AssertionError(text)

        side = 4
        tex = int(glGenTextures(1))
        glBindTexture(GL_TEXTURE_2D, tex)
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_NEAREST)
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_NEAREST)
        glTexImage2D(
            GL_TEXTURE_2D, 0, GL_RGBA32F, side, side, 0, GL_RGBA, GL_FLOAT, None)
        fbo = int(glGenFramebuffers(1))
        glBindFramebuffer(GL_FRAMEBUFFER, fbo)
        glFramebufferTexture2D(
            GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT0, GL_TEXTURE_2D, tex, 0)
        if glCheckFramebufferStatus(GL_FRAMEBUFFER) != GL_FRAMEBUFFER_COMPLETE:
            raise AssertionError('pole framebuffer is incomplete')
        vao = int(glGenVertexArrays(1))
        glBindVertexArray(vao)
        glViewport(0, 0, side, side)
        glUseProgram(prog)

        # Looking down −Z, target far enough that the 89.9° lateral
        # offset is gone in float32. The center ray is fwd; the corners
        # multiply right and up, so a NaN basis cannot hide at uv = 0.
        eye, tgt = _orbit_uniforms((1000.0, 1000.0, 1000.0), 89.9, 0.0, 0.01)
        glUniform3f(glGetUniformLocation(prog, 'uCamPos'),
                    float(eye[0]), float(eye[1]), float(eye[2]))
        glUniform3f(glGetUniformLocation(prog, 'uCamTarget'),
                    float(tgt[0]), float(tgt[1]), float(tgt[2]))
        glUniform2f(glGetUniformLocation(prog, 'uResolution'),
                    float(side), float(side))
        glUniform1f(glGetUniformLocation(prog, 'uFov'), 45.0)
        glDrawArrays(GL_TRIANGLES, 0, 3)
        pixels = np.array(glReadPixels(0, 0, side, side, GL_RGBA, GL_FLOAT),
                          dtype=np.float32)
        return renderer, pixels.reshape(side, side, 4)
    finally:
        eglMakeCurrent(dpy, EGL_NO_SURFACE, EGL_NO_SURFACE, EGL_NO_CONTEXT)
        if surf:
            eglDestroySurface(dpy, surf)
        if ctx:
            eglDestroyContext(dpy, ctx)
        eglTerminate(dpy)


def llvmpipe_child_main():
    """Entry point for the subprocess. One JSON object on stdout."""
    try:
        renderer, pixels = _draw_pole_on_llvmpipe()
    except (_NoLlvmPipe, pytest.skip.Exception) as exc:
        print(json.dumps({'status': 'skip', 'reason': str(exc)}), flush=True)
        raise SystemExit(2)
    if isinstance(renderer, bytes):
        renderer = renderer.decode()
    print(json.dumps({
        'status': 'ok',
        'renderer': str(renderer),
        'pixels': np.asarray(pixels, dtype=np.float64).tolist(),
    }), flush=True)


def _run_llvmpipe_child():
    """Draw in a child whose env carries the EGL variables."""
    repo = Path(__file__).resolve().parents[1]
    env = os.environ.copy()
    env.update(_LLVMPIPE_ENV)
    prepare_llvmpipe_child_env(env)
    return subprocess.run(
        [sys.executable, '-c', _LLVMPIPE_CHILD_BOOT,
         str(Path(__file__).resolve())],
        cwd=str(repo),
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
    )


def test_shader_compiles_and_pole_pixels_are_finite_on_llvmpipe():
    before = {key: os.environ.get(key) for key in _LLVMPIPE_ENV}
    proc = _run_llvmpipe_child()
    after = {key: os.environ.get(key) for key in _LLVMPIPE_ENV}
    assert after == before
    if proc.returncode == 2:
        reason = 'llvmpipe unavailable'
        try:
            reason = json.loads(proc.stdout)['reason']
        except (json.JSONDecodeError, KeyError):
            reason = (proc.stdout or proc.stderr or reason).strip()
        pytest.skip(reason)
    assert proc.returncode == 0, proc.stderr or proc.stdout
    payload = json.loads(proc.stdout)
    pixels = np.asarray(payload['pixels'], dtype=np.float64)
    assert 'llvmpipe' in payload['renderer'].lower()
    assert pixels.shape == (4, 4, 4)
    assert np.isfinite(pixels).all(), pixels


def _shader_mirror_ray(px, py, width, height, cam_pos, cam_target, fov_deg,
                       u_cam_up):
    """Fragment-shader ray when ``uCamUp`` is the uploaded screen up.

    Same construction as ``main()``: ``pole_safe_basis`` with that
    reference, then ``normalize(fwd + tan(fov/2) * (uv.x*right + uv.y*up))``.
    """
    from kenforma.gpu.view_basis import pole_safe_basis

    ro = np.asarray(cam_pos, dtype=np.float64)
    fwd, right, up = pole_safe_basis(cam_pos, cam_target, u_cam_up)
    uv_x = (px - width * 0.5) / height
    uv_y = (py - height * 0.5) / height
    scale = math.tan(math.radians(float(fov_deg) * 0.5))
    rd = fwd + scale * (uv_x * right + uv_y * up)
    return ro, rd / np.linalg.norm(rd)


def test_rolled_corner_ray_matches_ucamup_and_is_not_tier_skip():
    """A stored roll is the shader's ``uCamUp``.

    Front (eye on −Y) with ``view_up=(1,0,0)`` is not the turntable
    up. The viewport's corner pixel must be that shader ray, and an
    instance on it must stay out of ``TIER_SKIP``. The default +Z
    basis skips that same box.
    """
    import kenforma.gpu.face_pick as face_pick
    from kenforma.gpu.culling import TIER_SKIP, TIER_TRACE, select_tiers
    from kenforma.ui.gl.camera import screen_up
    from kenforma.ui.gl.viewport import KenformaGLViewport
    from kenforma.ui.viewcube import up_vector

    cam = OrbitCamera()
    cam.azimuth = 0.0
    cam.elevation = 0.0
    cam.distance = 2.0
    cam.target = np.zeros(3)
    cam.view_up = (1.0, 0.0, 0.0)
    uploaded = screen_up(cam)
    assert np.allclose(uploaded, (1.0, 0.0, 0.0))
    assert not np.allclose(uploaded, up_vector(0.0, 0.0))
    look = np.asarray(cam.target, dtype=np.float64) - np.asarray(cam.position())
    assert abs(float(np.dot(look, uploaded))) < 1e-9

    width, height = 1600, 900
    px, py = width - 0.5, height - 0.5
    mirror_ro, mirror_rd = _shader_mirror_ray(
        px, py, width, height, cam.position(), cam.target, cam.fov, uploaded)
    plain_ro, plain_rd = face_pick.camera_ray(
        px, py, width, height, cam.position(), cam.target, cam.fov)
    assert not np.allclose(mirror_rd, plain_rd)

    captured = {}
    real = face_pick.camera_ray

    def _wrapped(*args, **kwargs):
        captured['args'] = args
        captured['kwargs'] = kwargs
        return real(*args, **kwargs)

    face_pick.camera_ray = _wrapped
    try:
        # Top-right framebuffer pixel. Qt's origin is the top, so
        # my = 0 and mx = width - 1 at dpr 1.
        hit = KenformaGLViewport.pick_instance_host(
            type('V', (), {
                '_hidden_tlas_nodes': (type('N', (), {'part_idx': -1})(),),
                '_camera': cam,
                'devicePixelRatioF': lambda self: 1.0,
                'framebuffer_size': lambda self: (width, height),
                'height': lambda self: height,
            })(),
            width - 1,
            0,
        )
    finally:
        face_pick.camera_ray = real

    assert hit == -1
    assert captured['kwargs']['up'] == uploaded
    got_ro, got_rd = real(*captured['args'], **captured['kwargs'])
    assert np.allclose(got_ro, mirror_ro)
    assert np.allclose(got_rd, mirror_rd)

    point = np.asarray(mirror_ro) + np.asarray(mirror_rd) * 12.0
    half = 0.02
    bounds = [((point - half).tolist(), (point + half).tolist())]
    stub = type('S', (), {
        '_assembly_bounds': bounds,
        '_lod_skip_instances': None,
        '_lod_live_ids': None,
        '_brick_cache': None,
        '_camera': cam,
    })()
    tiers = KenformaGLViewport.instance_tiers(stub, width, height)
    assert tiers == [TIER_TRACE]
    skipped = select_tiers(
        bounds, cam.position(), cam.target, float(cam.fov), width, height)
    assert skipped == [TIER_SKIP]
