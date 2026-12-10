"""
Thin pane in front of a plate, on llvmpipe.

Copied from #2599 ``tests/test_gl_section_display.py`` at ``c13ea356``:
``test_transparent_slab_still_shows_the_plate_a_millimetre_behind_it``
and the child that draws it. #2599 drops this when it reverts its
``marchThroughTransparent`` edit. The exit walk is this branch's.

A 0.6 mm glass pane must not jump over the plate 0.6 mm behind its
back face. The old 2 mm exit step landed past that plate, so the pane
composited against the sky. The plate is the warm body; the pane is
cool. Seeing the plate keeps blue from running away from red.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from tests.llvmpipe_child import egl_initialized, prepare_llvmpipe_child_env

REPO = Path(__file__).resolve().parents[1]
_LLVMPIPE_ENV = {
    'PYOPENGL_PLATFORM': 'egl',
    'LIBGL_ALWAYS_SOFTWARE': '1',
    'GALLIUM_DRIVER': 'llvmpipe',
}

_CHILD_CACHE: dict = {}


def _run_child(kind: str) -> dict:
    cached = _CHILD_CACHE.get(kind)
    if cached is not None:
        return cached
    env = os.environ.copy()
    env.update(_LLVMPIPE_ENV)
    prepare_llvmpipe_child_env(env)
    env['PYTHONPATH'] = str(REPO) + os.pathsep + env.get('PYTHONPATH', '')
    proc = subprocess.run(
        [sys.executable, '-m', 'tests.test_transparent_slab', kind],
        cwd=str(REPO),
        env=env,
        capture_output=True,
        text=True,
        timeout=180,
    )
    if proc.returncode == 2:
        reason = 'llvmpipe unavailable'
        for line in proc.stdout.splitlines():
            if line.startswith('SLAB_JSON '):
                reason = json.loads(line[len('SLAB_JSON '):]).get(
                    'reason', reason)
        pytest.skip(reason)
    assert proc.returncode == 0, proc.stderr or proc.stdout
    payload = None
    for line in proc.stdout.splitlines():
        if line.startswith('SLAB_JSON '):
            payload = json.loads(line[len('SLAB_JSON '):])
    assert payload is not None, proc.stdout
    assert payload['status'] == 'ok', payload
    _CHILD_CACHE[kind] = payload
    return payload


def test_transparent_slab_still_shows_the_plate_a_millimetre_behind_it():
    """A 0.6 mm glass pane must not jump over the plate behind it.

    The plate is the warm body; the pane is cool. Seeing the plate
    keeps blue within 40 of red. A march that misses, the pane over
    the sky, is the bluer of the two. The normal tap is
    ``calcNormal(p, t)``, which is what this bound was written for.
    """
    data = _run_child('slab')
    red, _green, blue = data['center']
    assert red > 74, (red, _green, blue)
    assert blue < red + 40, (red, _green, blue)


# ── Child process. Pytest imports this module; only __main__ draws. ─────────

def _child_slab() -> dict:
    """Cool pane, 0.6 mm thick, 0.8 mm in front of a warm plate."""
    import numpy as np
    try:
        from OpenGL.GL import (
            GL_DEPTH_TEST, GL_RGBA, GL_UNSIGNED_BYTE,
            glClearColor, glEnable, glGenVertexArrays, glReadPixels,
            glViewport,
        )
    except Exception as exc:
        raise _NoLlvmPipe(f'PyOpenGL/EGL unavailable: {exc}') from exc

    from kenforma.assembly import Assembly, PartInstance
    from kenforma.part import Material, Part
    from kenforma.ui.gl.viewport import KenformaGLViewport
    from kenforma.units import UnitSystem, mm

    w, h = 640, 480
    _egl_context()
    view = _host(w, h)
    glEnable(GL_DEPTH_TEST)
    glClearColor(*KenformaGLViewport.BACKGROUND_RGBA)
    glViewport(0, 0, w, h)
    view._vao = glGenVertexArrays(1)

    def box(name, x0, y0, x1, y1, depth, hue):
        units = UnitSystem('mm', 'degree')
        part = Part(
            name=name, units=units, material=Material.aluminum(),
            color_hue=hue)

        @part.sketch(part.XY_plane)
        def profile(sk, x0=x0, y0=y0, x1=x1, y1=y1):
            sk.polyline([
                (x0 * mm, y0 * mm),
                (x1 * mm, y0 * mm),
                (x1 * mm, y1 * mm),
                (x0 * mm, y1 * mm),
            ])
            return sk

        part.extrude(profile, depth=depth * mm, name='Solid')
        return part

    units = UnitSystem('mm', 'degree')
    assembly = Assembly(name='slab', units=units, base_path=Path('/tmp'))
    plate = box('plate', 0, 0, 40, 30, 0.4, 25.0)
    pane = box('pane', 2, 2, 38, 28, 0.6, 200.0)
    back = PartInstance('plate', Path('plate.kenforma'), plate, units)
    back.transform = np.eye(4)
    back.transform[2, 3] = 0.0020
    back._initial_transform = back.transform.copy()
    front = PartInstance('pane', Path('pane.kenforma'), pane, units)
    front.transform = np.eye(4)
    front.transform[2, 3] = 0.0030
    front._initial_transform = front.transform.copy()
    front.set_transparency(0.35)
    assembly._instances.extend([back, front])
    view.load_assembly(assembly)
    if view._error:
        raise AssertionError(view._error[:1500])
    cam = view._camera
    # Main's azimuth 0, elevation 0: eye on +Z, looking along -Z,
    # straight at the stacked pane and plate.
    from tests.main_y_up_pose import aim_main_y_up
    cam.target = np.array([0.020, 0.015, 0.003])
    cam.distance = 0.05
    aim_main_y_up(cam, 0.0, 0.0)
    view._clip_plane = None
    view._paint_frame()
    if view._error:
        raise AssertionError(view._error[:1500])
    buf = glReadPixels(0, 0, w, h, GL_RGBA, GL_UNSIGNED_BYTE)
    rgb = np.flipud(np.frombuffer(buf, dtype=np.uint8).reshape(h, w, 4))
    center = [int(v) for v in rgb[h // 2, w // 2, :3]]
    return {'status': 'ok', 'center': center}


def _egl_context():
    from ctypes import c_int

    try:
        from OpenGL.EGL import (
            EGL_ALPHA_SIZE, EGL_BLUE_SIZE, EGL_CONTEXT_MAJOR_VERSION,
            EGL_CONTEXT_MINOR_VERSION, EGL_CONTEXT_OPENGL_CORE_PROFILE_BIT,
            EGL_CONTEXT_OPENGL_PROFILE_MASK, EGL_DEFAULT_DISPLAY, EGL_GREEN_SIZE,
            EGL_HEIGHT, EGL_NONE, EGL_NO_CONTEXT, EGL_OPENGL_API, EGL_OPENGL_BIT,
            EGL_PBUFFER_BIT, EGL_RED_SIZE, EGL_RENDERABLE_TYPE, EGL_SURFACE_TYPE,
            EGL_WIDTH, EGLConfig, eglBindAPI, eglChooseConfig, eglCreateContext,
            eglCreatePbufferSurface, eglGetDisplay, eglInitialize, eglMakeCurrent,
        )
        from OpenGL.GL import (
            GL_COLOR_ATTACHMENT0, GL_FRAMEBUFFER, GL_FRAMEBUFFER_COMPLETE,
            GL_NEAREST, GL_RENDERER, GL_RGBA, GL_RGBA8, GL_TEXTURE_2D,
            GL_TEXTURE_MAG_FILTER, GL_TEXTURE_MIN_FILTER, GL_UNSIGNED_BYTE,
            glBindFramebuffer, glBindTexture, glCheckFramebufferStatus,
            glFramebufferTexture2D, glGenFramebuffers, glGenTextures,
            glGetString, glTexImage2D, glTexParameteri,
        )
    except Exception as exc:
        raise _NoLlvmPipe(f'PyOpenGL/EGL unavailable: {exc}') from exc

    dpy = eglGetDisplay(EGL_DEFAULT_DISPLAY)
    if not egl_initialized(eglInitialize, dpy, c_int(), c_int()):
        raise _NoLlvmPipe('eglInitialize failed')
    if not eglBindAPI(EGL_OPENGL_API):
        raise _NoLlvmPipe('eglBindAPI failed')
    attribs = (c_int * 13)(
        EGL_SURFACE_TYPE, EGL_PBUFFER_BIT,
        EGL_RENDERABLE_TYPE, EGL_OPENGL_BIT,
        EGL_RED_SIZE, 8, EGL_GREEN_SIZE, 8,
        EGL_BLUE_SIZE, 8, EGL_ALPHA_SIZE, 8, EGL_NONE)
    num = c_int()
    configs = (EGLConfig * 1)()
    if not eglChooseConfig(dpy, attribs, configs, 1, num) or num.value < 1:
        raise _NoLlvmPipe('no EGL config')
    ctx_attribs = (c_int * 7)(
        EGL_CONTEXT_MAJOR_VERSION, 3,
        EGL_CONTEXT_MINOR_VERSION, 3,
        EGL_CONTEXT_OPENGL_PROFILE_MASK, EGL_CONTEXT_OPENGL_CORE_PROFILE_BIT,
        EGL_NONE)
    ctx = eglCreateContext(dpy, configs[0], EGL_NO_CONTEXT, ctx_attribs)
    surf = eglCreatePbufferSurface(
        dpy, configs[0], (c_int * 5)(EGL_WIDTH, 16, EGL_HEIGHT, 16, EGL_NONE))
    if not ctx or not surf or not eglMakeCurrent(dpy, surf, surf, ctx):
        raise _NoLlvmPipe('could not make context current')
    renderer = glGetString(GL_RENDERER) or b''
    if b'llvmpipe' not in bytes(renderer).lower():
        raise _NoLlvmPipe(f'renderer is not llvmpipe: {renderer!r}')
    color = glGenTextures(1)
    glBindTexture(GL_TEXTURE_2D, color)
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_NEAREST)
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_NEAREST)
    glTexImage2D(
        GL_TEXTURE_2D, 0, GL_RGBA8, 640, 480, 0, GL_RGBA, GL_UNSIGNED_BYTE,
        None)
    fbo = glGenFramebuffers(1)
    glBindFramebuffer(GL_FRAMEBUFFER, fbo)
    glFramebufferTexture2D(
        GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT0, GL_TEXTURE_2D, color, 0)
    if glCheckFramebufferStatus(GL_FRAMEBUFFER) != GL_FRAMEBUFFER_COMPLETE:
        raise _NoLlvmPipe('fbo incomplete')


class _NoLlvmPipe(RuntimeError):
    pass


class _Sig:
    def emit(self, *args, **kwargs):
        return None

    def connect(self, *args, **kwargs):
        return None


def _host(w, h):
    from kenforma.ui.gl.camera import OrbitCamera
    from kenforma.ui.gl.compiler import GlslSdfCompiler
    from kenforma.ui.gl.shaders import SHADE_ALL

    from ._viewport_api import _ViewportApi

    view = _ViewportApi()
    view.isValid = lambda: True
    view.makeCurrent = lambda: None
    view.doneCurrent = lambda: None
    view.update = lambda: None
    view.width = lambda: w
    view.height = lambda: h
    view.devicePixelRatioF = lambda: 1.0
    view.shaderCompileFailed = _Sig()
    view.shaderCompileSucceeded = _Sig()
    view._program = None
    view._vao = None
    view._camera = OrbitCamera()
    view._assembly = None
    view._frame_times_ms = []
    view._gpu_times_ms = []
    view._gpu_wait_ms = []
    view._paint_count = 0
    view._gpu_timing_mode = None
    view._gpu_timing_method = None
    view._gpu_fallback_reason = None
    view._gpu_query = None
    view._gpu_draw_query = None
    view._draw_query_pending = False
    view._last_draw_ms = None
    view._gpu_pending = []
    view._gpu_open_slot = None
    view._gpu_results_late = 0
    view._gpu_results_dropped = 0
    view._swap_interval_requested = None
    view._gpu_draw_times_ms = []
    view._frame_records = []
    view._sustained_remaining = 0
    view._shader_builds = 0
    view._shade_mask = SHADE_ALL
    view._leaf_pass_debug = False
    view._debug_leaf_passes = False
    view._leaf_pass_index = 0
    view._transparent_fraction_debug = False
    view._debug_transparent_fraction = False
    view._compiler = GlslSdfCompiler()
    view._imported_meshes = None
    view._imported_mesh_drawer = None
    view._last_upload_plan = None
    view._last_mouse = None
    view._mouse_btn = None
    view._camera_drag = None
    view._sdf_glsl = 'float sdf_scene(vec3 p) { return 1.0; }\n'
    view._part_name = 'No geometry'
    view._part_ref = None
    view._error = None
    view._pick_mode = False
    view._debug_steps = False
    view._debug_leaves = False
    view._material_tex = None
    view._material_tex_target = None
    view._transform_tex = None
    view._transform_tex_target = None
    view._transforms_pending = None
    view._transforms_uploaded = None
    view._brick_cache = None
    view._brick_tex = {}
    view._brick_uploaded = None
    view._bvh_nodes_pending = None
    view._bvh_tex = None
    view._bvh_tex_target = None
    view._bvh_uploaded = None
    view._lod_tex = None
    view._lod_tex_target = None
    view._lod_uploaded = None
    view._orbit_fill_cache = None
    view._lod_skip_instances = None
    view._lod_live_ids = None
    view._lod_orbit_key = None
    view._material_uploaded = None
    view._last_tier_counts = {}
    view._selected_instance = -1
    view._selected_instance_count = 0
    view._selected_list = []
    view._multi_emphasis = False
    view._box_filter = 'auto'
    view._highlight_face = None
    view._hover_face = None
    view._emphasis_colors = None
    view._clip_plane = None
    view._press_pos = None
    view._box_current = None
    view._box_band = None
    view._press_time = None
    view._assembly_instances = []
    view._assembly_materials = []
    view._assembly_transparencies = []
    view._assembly_bounds = []
    view._overlay = None
    return view


def _child_main(kind: str) -> None:
    try:
        if kind == 'slab':
            payload = _child_slab()
        else:
            raise SystemExit(f'unknown kind {kind}')
    except (_NoLlvmPipe, pytest.skip.Exception) as exc:
        print('SLAB_JSON ' + json.dumps({
            'status': 'skip', 'reason': str(exc)}), flush=True)
        raise SystemExit(2)
    print('SLAB_JSON ' + json.dumps(payload), flush=True)


if __name__ == '__main__':
    _child_main(sys.argv[1] if len(sys.argv) > 1 else 'slab')
