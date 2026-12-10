"""Hover pick must not force a full turbojet frame (#3364).

Offscreen, GL monkeypatched. Each case below fails on main (bb4c9aee)
and passes with the pick-FBO / edge-trigger / throttle-rearm fix.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from kenforma.gpu import face_highlight as fh
from kenforma.ui.gl import viewport as viewport_mod
from kenforma.ui.gl.viewport import KenformaGLViewport

from ._viewport_api import _ViewportApi


WIDGET_FBO = 7
PICK_PIXEL = bytes((10, 20, 30, 255))


class _FakePickGL:
    """Records FBO binds, widget-pixel writes, and ``glGetUniformLocation``."""

    FRAMEBUFFER = 36160
    FRAMEBUFFER_BINDING = 36006
    FRAMEBUFFER_COMPLETE = 36053
    TEXTURE_2D = 3553
    RGBA8 = 32856
    RGBA = 6408
    UNSIGNED_BYTE = 5121
    NEAREST = 9728
    CLAMP_TO_EDGE = 33071
    COLOR_ATTACHMENT0 = 36064
    DEPTH_ATTACHMENT = 36096
    RENDERBUFFER = 36161
    DEPTH_COMPONENT24 = 33190
    TEXTURE_MIN_FILTER = 10241
    TEXTURE_MAG_FILTER = 10240
    TEXTURE_WRAP_S = 10242
    TEXTURE_WRAP_T = 10243
    COLOR_BUFFER_BIT = 16384
    DEPTH_BUFFER_BIT = 256
    SCISSOR_TEST = 3089

    def __init__(self, *, complete=True, widget_fbo=WIDGET_FBO):
        self.complete = complete
        self.widget_fbo = int(widget_fbo)
        self.bound = int(widget_fbo)
        self.binds = []
        self.uniform_lookups = []
        self.widget_writes = 0
        self.clears = []
        self.next_tex = 100
        self.next_fbo = 200
        self.next_rb = 300
        self.pixels = {int(widget_fbo): bytearray(b'\x11\x22\x33\x44')}
        self.deleted_fbos = []
        self.deleted_texs = []
        self.deleted_rbs = []
        self.created_fbos = []
        self.tex_sizes = {}
        self.rb_sizes = {}
        self.viewports = []
        self.bound_tex = 0
        self.bound_rb = 0
        self.scissor_disabled = 0

    def glGetIntegerv(self, enum):
        return self.bound

    def glGenTextures(self, n):
        self.next_tex += 1
        return self.next_tex

    def glGenFramebuffers(self, n):
        self.next_fbo += 1
        self.created_fbos.append(self.next_fbo)
        return self.next_fbo

    def glGenRenderbuffers(self, n):
        self.next_rb += 1
        return self.next_rb

    def glBindTexture(self, target, name=0):
        self.bound_tex = int(name)

    def glTexImage2D(self, target, level, internal, w, h, *rest):
        self.tex_sizes[self.bound_tex] = (int(w), int(h))

    def glTexParameteri(self, *a):
        pass

    def glBindRenderbuffer(self, target, name=0):
        self.bound_rb = int(name)

    def glRenderbufferStorage(self, target, fmt, w, h):
        self.rb_sizes[self.bound_rb] = (int(w), int(h))

    def glBindFramebuffer(self, target, name):
        self.bound = int(name)
        self.binds.append(int(name))

    def glFramebufferTexture2D(self, *a):
        pass

    def glFramebufferRenderbuffer(self, *a):
        pass

    def glCheckFramebufferStatus(self, target):
        return self.FRAMEBUFFER_COMPLETE if self.complete else 0

    def glDeleteFramebuffers(self, n, names):
        self.deleted_fbos.extend(int(x) for x in names)

    def glDeleteTextures(self, n, names):
        self.deleted_texs.extend(int(x) for x in names)

    def glDeleteRenderbuffers(self, n, names):
        self.deleted_rbs.extend(int(x) for x in names)

    def glEnable(self, *a):
        pass

    def glDisable(self, enum=None, *rest):
        if enum == self.SCISSOR_TEST:
            self.scissor_disabled += 1

    def glScissor(self, *a):
        pass

    def glClearColor(self, *a):
        pass

    def glClear(self, mask):
        self.clears.append((self.bound, mask))
        if self.bound == self.widget_fbo:
            self.widget_writes += 1
            self.pixels[self.widget_fbo] = bytearray(b'\xff\x00\x00\xff')
        else:
            self.pixels[self.bound] = bytearray(PICK_PIXEL)

    def glViewport(self, x, y, w, h):
        self.viewports.append((int(x), int(y), int(w), int(h)))

    def glReadPixels(self, x, y, w, h, fmt, typ):
        return bytes(self.pixels.get(self.bound, PICK_PIXEL))

    def glGetUniformLocation(self, prog, name):
        self.uniform_lookups.append((prog, name))
        return 1


def _install_pick_gl(monkeypatch, fake):
    names = (
        'glGetIntegerv', 'glGenTextures', 'glBindTexture', 'glTexImage2D',
        'glTexParameteri', 'glGenFramebuffers', 'glBindFramebuffer',
        'glFramebufferTexture2D', 'glCheckFramebufferStatus',
        'glDeleteFramebuffers', 'glDeleteTextures',
        'glGenRenderbuffers', 'glBindRenderbuffer', 'glRenderbufferStorage',
        'glFramebufferRenderbuffer', 'glDeleteRenderbuffers',
        'glEnable', 'glDisable', 'glScissor', 'glClearColor', 'glClear',
        'glReadPixels', 'glViewport', 'glGetUniformLocation',
    )
    for name in names:
        monkeypatch.setattr(
            viewport_mod, name, getattr(fake, name), raising=False)
    constants = {
        'GL_FRAMEBUFFER': fake.FRAMEBUFFER,
        'GL_FRAMEBUFFER_BINDING': fake.FRAMEBUFFER_BINDING,
        'GL_FRAMEBUFFER_COMPLETE': fake.FRAMEBUFFER_COMPLETE,
        'GL_TEXTURE_2D': fake.TEXTURE_2D,
        'GL_RGBA8': fake.RGBA8,
        'GL_RGBA': fake.RGBA,
        'GL_UNSIGNED_BYTE': fake.UNSIGNED_BYTE,
        'GL_NEAREST': fake.NEAREST,
        'GL_CLAMP_TO_EDGE': fake.CLAMP_TO_EDGE,
        'GL_COLOR_ATTACHMENT0': fake.COLOR_ATTACHMENT0,
        'GL_DEPTH_ATTACHMENT': fake.DEPTH_ATTACHMENT,
        'GL_RENDERBUFFER': fake.RENDERBUFFER,
        'GL_DEPTH_COMPONENT24': fake.DEPTH_COMPONENT24,
        'GL_TEXTURE_MIN_FILTER': fake.TEXTURE_MIN_FILTER,
        'GL_TEXTURE_MAG_FILTER': fake.TEXTURE_MAG_FILTER,
        'GL_TEXTURE_WRAP_S': fake.TEXTURE_WRAP_S,
        'GL_TEXTURE_WRAP_T': fake.TEXTURE_WRAP_T,
        'GL_COLOR_BUFFER_BIT': fake.COLOR_BUFFER_BIT,
        'GL_DEPTH_BUFFER_BIT': fake.DEPTH_BUFFER_BIT,
        'GL_SCISSOR_TEST': fake.SCISSOR_TEST,
    }
    for name, value in constants.items():
        monkeypatch.setattr(viewport_mod, name, value, raising=False)
    return fake


def _pick_view():
    view = _ViewportApi()
    view._program = 1
    view._error = None
    view._part_ref = object()
    view._assembly_instances = []
    view._pick_mode = False
    view._hover_picks = 0
    view._hover_march_paints = 0
    view._pick_ms_last = None
    view._pick_fbo = None
    view._pick_tex = None
    view._pick_depth = None
    view._pick_size = (0, 0)
    view._pick_prev_fbo = None
    view._uniform_cache = {}
    view._uniform_cache_program = None
    view.updates = 0
    view.isValid = lambda: True
    view.makeCurrent = lambda: None
    view.doneCurrent = lambda: None
    view.framebuffer_size = lambda: (64, 48)
    view.defaultFramebufferObject = lambda: WIDGET_FBO
    view.paintGL = lambda: None

    def update():
        view.updates += 1

    view.update = update
    return view


class _DepthGL:
    """Tracks ``GL_DEPTH_TEST`` so inherit/leak mutants have something to fail."""

    GL_DEPTH_TEST = 0x0B71

    def __init__(self, enabled):
        self.enabled = bool(enabled)
        self.ops = []

    def glIsEnabled(self, cap):
        return self.enabled

    def glEnable(self, cap):
        self.enabled = True
        self.ops.append('enable')

    def glDisable(self, cap):
        self.enabled = False
        self.ops.append('disable')


def _pick_import_depth_case(leftover, *, draw_fn=None):
    """Run a pick import draw against leftover depth state.

    ``draw_fn`` defaults to :meth:`KenformaGLViewport._draw_imported_meshes`.
    A drawer that omits ``depth_test=False`` inherits; a missing restore
    leaks the disable into ``after``.
    """
    gl = _DepthGL(leftover)
    during = []

    class Drawer:
        def draw(self, gl_mod, meshes, camera, w, h, **kw):
            # Record on the injected spy, not whatever module OpenGL
            # imported — hardware runners have PyOpenGL and no context.
            if kw.get('depth_test') is False:
                gl.glDisable(gl.GL_DEPTH_TEST)
            elif kw.get('depth_test') is True:
                gl.glEnable(gl.GL_DEPTH_TEST)
            during.append(gl.enabled)
            assert gl_mod is gl

    view = _pick_view()
    view._pick_mode = True
    view._imported_meshes = SimpleNamespace(is_empty=lambda: False)
    view._imported_mesh_drawer = Drawer()
    view._imported_gl = gl
    view._camera = object()
    view._assembly_instances = []
    view._pick_size = (80, 60)
    # Hardware/CPU runners import PyOpenGL. Force that branch here too
    # so an unhooked spy fails locally the way run 38000084024 did
    # (`during == []`), not only when OpenGL is missing.
    import sys
    import types
    planted = 'OpenGL.GL' not in sys.modules
    if planted:
        fake_gl = types.ModuleType('OpenGL.GL')
        fake_gl.GL_DEPTH_TEST = 0x0B71
        fake_pkg = types.ModuleType('OpenGL')
        fake_pkg.GL = fake_gl
        sys.modules['OpenGL'] = fake_pkg
        sys.modules['OpenGL.GL'] = fake_gl
    try:
        (draw_fn or KenformaGLViewport._draw_imported_meshes)(view)
        return leftover, during, gl.enabled
    finally:
        if planted:
            sys.modules.pop('OpenGL.GL', None)
            sys.modules.pop('OpenGL', None)


IMPORT_DEPTH_MUTANTS = (
    ('import_leak', '_restore_imported_depth'),
)


def _highlight_stub():
    class _Stub:
        set_hover_face = KenformaGLViewport.set_hover_face
        set_highlight_face = KenformaGLViewport.set_highlight_face
        _resolve_face = KenformaGLViewport._resolve_face
        _instance_at = KenformaGLViewport._instance_at
        _hover_face = None
        _highlight_face = None
        _assembly_instances = []
        _part_ref = None
        updates = 0

        def set_selected_instance(self, idx):
            pass

        def update(self):
            self.updates += 1

        def _face_attrs(self, instance_idx, identifier):
            return {
                'kind': 'plane',
                'point': (0.0, 0.0, 0.0),
                'normal': (0.0, 0.0, 1.0),
            }

    return _Stub()


class TestPickDoesNotScheduleAFrame:
    def test_pick_schedules_zero_update_calls(self, monkeypatch):
        """main: 1 (the 'repaint to undo the pick render' at 3731)."""
        fake = _install_pick_gl(monkeypatch, _FakePickGL())
        view = _pick_view()
        arr = KenformaGLViewport._read_pick_region(view, 2, 3, 1, 1)
        assert arr is not None
        assert view.updates == 0
        assert fake.widget_writes == 0
        assert view._pick_fbo is not None
        assert fake.binds[-1] == WIDGET_FBO


class TestFaceHighlightIsEdgeTriggered:
    def test_the_same_face_twice_repaints_once(self):
        """main: 2 — ``face_highlight()`` returns a new frozen object."""
        stub = _highlight_stub()
        a = fh.HighlightFace(fh.KIND_PLANE, (0.0, 0.0, 0.0), (0.0, 0.0, 1.0))
        b = fh.HighlightFace(fh.KIND_PLANE, (0.0, 0.0, 0.0), (0.0, 0.0, 1.0))
        assert a == b and a is not b
        assert stub.set_hover_face(0, a) is True
        assert stub.set_hover_face(0, b) is True
        assert stub.updates == 1
        assert stub.set_highlight_face(0, a) is True
        assert stub.set_highlight_face(0, b) is True
        assert stub.updates == 2

    def test_sixty_moves_over_one_face_repaint_at_most_once(self):
        """main: 1 update per pick (identity compare always misses)."""
        stub = _highlight_stub()
        for _ in range(60):
            stub.set_hover_face(0, 'Pad.top')
        assert stub.updates <= 1


class TestHoverStats:
    def test_hover_stats_counts_picks_and_last_ms(self, monkeypatch):
        _install_pick_gl(monkeypatch, _FakePickGL())
        view = _pick_view()
        KenformaGLViewport._read_pick_region(view, 2, 3, 1, 1)
        stats = KenformaGLViewport.hover_stats(view)
        assert stats['picks'] == 1
        assert stats['march_paints'] == 0
        assert stats['pick_ms_last'] is not None
        assert stats['pick_ms_last'] >= 0.0


class TestLeanPickPaint:
    def test_pick_paint_skips_frame_time_bookkeeping(self):
        recorded = []
        view = _ViewportApi()
        view._pick_mode = True
        view._paint_count = 0
        view._hover_march_paints = 0
        view._gpu_timing_mode = None
        view._sustained_remaining = 0
        view._last_draw_ms = None
        view._paint_frame = lambda: None
        view._attach_open_timing_record = lambda: None
        view._record_frame_time = lambda *a, **k: recorded.append(1)
        KenformaGLViewport.paintGL(view)
        assert recorded == []
        assert view._hover_march_paints == 0
        view._pick_mode = False
        KenformaGLViewport.paintGL(view)
        assert recorded == [1]
        assert view._hover_march_paints == 1

    def test_uniform_locations_are_cached_per_program(self, monkeypatch):
        calls = []
        monkeypatch.setattr(
            viewport_mod, 'glGetUniformLocation',
            lambda prog, name: calls.append((prog, name)) or 4,
            raising=False)
        view = _ViewportApi()
        view._program = 5
        view._uniform_cache = {}
        view._uniform_cache_program = None
        assert KenformaGLViewport._uniform_loc(view, 'uCamPos') == 4
        assert KenformaGLViewport._uniform_loc(view, 'uCamPos') == 4
        assert calls == [(5, 'uCamPos')]
        view._program = 6
        KenformaGLViewport._uniform_loc(view, 'uCamPos')
        assert calls == [(5, 'uCamPos'), (6, 'uCamPos')]

    def test_reused_program_name_after_compile_requeries(self, monkeypatch):
        """B1: drivers reuse freed names; a rebuild must drop stale locs."""
        lookups = []
        locations = {'uCamPos': 4}

        def get_loc(prog, name):
            lookups.append((prog, name))
            return locations[name]

        monkeypatch.setattr(
            viewport_mod, 'glGetUniformLocation', get_loc, raising=False)
        monkeypatch.setattr(
            viewport_mod, 'glCreateShader', lambda kind: 1, raising=False)
        monkeypatch.setattr(
            viewport_mod, 'glShaderSource', lambda *a: None, raising=False)
        monkeypatch.setattr(
            viewport_mod, 'glCompileShader', lambda *a: None, raising=False)
        monkeypatch.setattr(
            viewport_mod, 'glGetShaderiv', lambda *a: 1, raising=False)
        monkeypatch.setattr(
            viewport_mod, 'glDeleteShader', lambda *a: None, raising=False)
        monkeypatch.setattr(
            viewport_mod, 'glCreateProgram', lambda: 5, raising=False)
        monkeypatch.setattr(
            viewport_mod, 'glAttachShader', lambda *a: None, raising=False)
        monkeypatch.setattr(
            viewport_mod, 'glLinkProgram', lambda *a: None, raising=False)
        monkeypatch.setattr(
            viewport_mod, 'glGetProgramiv', lambda *a: 1, raising=False)
        monkeypatch.setattr(
            viewport_mod, 'GL_VERTEX_SHADER', 35633, raising=False)
        monkeypatch.setattr(
            viewport_mod, 'GL_FRAGMENT_SHADER', 35632, raising=False)
        monkeypatch.setattr(
            viewport_mod, 'GL_COMPILE_STATUS', 35713, raising=False)
        monkeypatch.setattr(
            viewport_mod, 'GL_LINK_STATUS', 35714, raising=False)
        view = _ViewportApi()
        view._program = 5
        view._uniform_cache = {}
        view._uniform_cache_program = None
        assert KenformaGLViewport._uniform_loc(view, 'uCamPos') == 4
        assert lookups == [(5, 'uCamPos')]
        locations['uCamPos'] = 17
        prog, err = KenformaGLViewport._compile_program(view, 'v', 'f')
        assert err is None and prog == 5
        assert view._uniform_cache == {}
        view._program = 5
        assert KenformaGLViewport._uniform_loc(view, 'uCamPos') == 17
        assert lookups == [(5, 'uCamPos'), (5, 'uCamPos')]


class TestBareMoveChurn:
    def test_twenty_bare_moves_do_not_repaint_overlay_or_viewcube(self):
        """main: 20 SketchOverlay.update() and 20 ViewCube repaints."""
        from ._qt import require_qt
        require_qt(allow_module_level=False)
        from kenforma.ui.viewport import KenformaViewport

        class Overlay:
            updates = 0
            _relation_hover_id = None
            _relation_hover_names = set()

            def update(self):
                self.updates += 1

            def set_relation_hover(self, hit):
                from kenforma.ui.sketch_overlay import SketchOverlay
                SketchOverlay.set_relation_hover(self, hit)

        class Chrome:
            updates = 0

            def update(self):
                self.updates += 1

        overlay = Overlay()

        class Host:
            _gl_widget = SimpleNamespace(_camera=SimpleNamespace(
                azimuth=0.4, elevation=0.3, distance=0.35,
                target=(0.0, 0.0, 0.0), view_up=None))
            _viewcube = Chrome()
            _axis_triad = Chrome()
            _viewcube_camera_key = None
            _tip = ''

            def _sketch_overlay(self):
                return overlay

            def _relation_chips_interactive(self):
                return False

            def _chip_tooltip_is_set(self):
                return KenformaViewport._chip_tooltip_is_set(self)

            def _clear_chip_tooltips(self):
                KenformaViewport._clear_chip_tooltips(self)

            def _camera_view_key(self):
                return KenformaViewport._camera_view_key(self)

            def setToolTip(self, tip):
                self._tip = tip

            def toolTip(self):
                return self._tip

        host = Host()
        key_fn = getattr(KenformaViewport, '_camera_view_key', None)
        if key_fn is not None:
            host._viewcube_camera_key = key_fn(host)
        for _ in range(20):
            KenformaViewport._refresh_viewcube(host)
            KenformaViewport._clear_chip_tooltips(host)
        assert overlay.updates == 0
        assert host._viewcube.updates == 0
        assert host._axis_triad.updates == 0


class TestFaceHudSkip:
    def test_set_face_hud_skips_a_no_op(self):
        from ._qt import require_qt
        require_qt(allow_module_level=False)
        from kenforma.ui.named_face_hud import FaceHud
        from kenforma.ui.viewport import KenformaViewport

        class Float:
            texts = []
            shown = 0

            def setText(self, text):
                self.texts.append(text)

            def setToolTip(self, tip):
                pass

            def show(self):
                self.shown += 1

            def raise_(self):
                pass

            def hide(self):
                pass

            def adjustSize(self):
                pass

            def width(self):
                return 10

            def height(self):
                return 8

            def move(self, *a):
                pass

        host = SimpleNamespace(
            _face_hud=None,
            _face_hud_float=Float(),
            _last_hover_pos=None,
        )
        host._place_face_hud_float = (
            lambda floating: KenformaViewport._place_face_hud_float(
                host, floating))
        hud = FaceHud(instance_name='pad', identifier='Pad.top', named=True)
        KenformaViewport.set_face_hud(host, hud, cursor=(4, 5))
        KenformaViewport.set_face_hud(host, FaceHud(
            instance_name='pad', identifier='Pad.top', named=True),
            cursor=(4, 5))
        assert host._face_hud_float.texts == ['Pad.top']
        assert host._face_hud_float.shown == 1


class TestPickFboResize:
    def test_pick_after_resize_rebuilds_the_fbo(self, monkeypatch):
        """B2 / QA2 #2: size change reallocates; same size does not."""
        fake = _install_pick_gl(monkeypatch, _FakePickGL())
        view = _pick_view()
        view.framebuffer_size = lambda: (640, 480)
        KenformaGLViewport._read_pick_region(view, 2, 3, 1, 1)
        first_fbo = view._pick_fbo
        first_tex = view._pick_tex
        first_rb = view._pick_depth
        assert view._pick_size == (640, 480)
        assert fake.tex_sizes[first_tex] == (640, 480)
        assert fake.rb_sizes[first_rb] == (640, 480)
        gens_after_first = list(fake.created_fbos)

        view.framebuffer_size = lambda: (800, 600)
        KenformaGLViewport._read_pick_region(view, 700, 500, 1, 1)
        assert view._pick_size == (800, 600)
        assert fake.tex_sizes[view._pick_tex] == (800, 600)
        assert fake.rb_sizes[view._pick_depth] == (800, 600)
        assert first_fbo in fake.deleted_fbos
        assert (0, 0, 800, 600) in fake.viewports
        assert fake.viewports[-1] == (0, 0, 800, 600)
        assert fake.binds[-1] == WIDGET_FBO
        assert view._pick_fbo != first_fbo or first_fbo in fake.deleted_fbos
        gens_after_resize = list(fake.created_fbos)
        assert len(gens_after_resize) > len(gens_after_first)

        KenformaGLViewport._read_pick_region(view, 700, 500, 1, 1)
        assert view._pick_size == (800, 600)
        assert fake.created_fbos == gens_after_resize


class TestFailedPickAllocCleansUp:
    def test_incomplete_alloc_frees_names_and_restores_widget_fbo(
            self, monkeypatch):
        fake = _install_pick_gl(monkeypatch, _FakePickGL(complete=False))
        view = _pick_view()
        view.framebuffer_size = lambda: (64, 48)
        ok = KenformaGLViewport._alloc_pick_target(view, 64, 48)
        assert ok is False
        assert view._pick_fbo is None
        assert view._pick_tex is None
        assert view._pick_depth is None
        assert fake.deleted_fbos
        assert fake.deleted_texs
        assert fake.deleted_rbs
        assert fake.binds[-1] == WIDGET_FBO


class TestViewportRestoreAfterPick:
    def test_end_pick_target_restores_widget_viewport(self, monkeypatch):
        fake = _install_pick_gl(monkeypatch, _FakePickGL())
        view = _pick_view()
        view.framebuffer_size = lambda: (64, 48)
        KenformaGLViewport._read_pick_region(view, 2, 3, 1, 1)
        assert fake.viewports[-1] == (0, 0, 64, 48)
        assert fake.binds[-1] == WIDGET_FBO
        assert fake.scissor_disabled >= 1


class TestTriadSkippedInPick:
    def test_pick_paint_skips_the_triad(self, monkeypatch):
        drawn = []

        def _draw(host):
            drawn.append('triad')

        class _Clock:
            def section(self, _name):
                return self

            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

        monkeypatch.setattr(
            'kenforma.ui.gl.triad_draw.draw_triad_gl', _draw, raising=False)
        monkeypatch.setattr(
            viewport_mod, 'glClear', lambda *a: None, raising=False)
        monkeypatch.setattr(
            viewport_mod, 'GL_COLOR_BUFFER_BIT', 1, raising=False)
        monkeypatch.setattr(
            viewport_mod, 'GL_DEPTH_BUFFER_BIT', 2, raising=False)
        view = _ViewportApi()
        view._pick_mode = True
        view._program = None
        view._error = 'no program'
        view._commit_paint_debug = lambda clock: None
        KenformaGLViewport._paint_frame_body(view, _Clock(), 64, 48)
        assert drawn == []
        view._pick_mode = False
        KenformaGLViewport._paint_frame_body(view, _Clock(), 64, 48)
        assert drawn == ['triad']


class TestImportedMeshOccludesInPick:
    def test_imported_pick_albedo_is_the_reserved_miss(self):
        from kenforma.gpu.face_pick import decode_pick_pixel

        view = _ViewportApi()
        view._assembly_instances = []
        assert KenformaGLViewport._imported_pick_albedo(view) == (1.0, 0.0, 0.0)
        idx, _dist, _why = decode_pick_pixel((255, 0, 0, 255), 1.0)
        assert idx == -1
        view._assembly_instances = [object()] * 65536
        assert KenformaGLViewport._imported_pick_albedo(view) == (1.0, 1.0, 0.0)
        idx, _dist, _why = decode_pick_pixel(
            (255, 255, 0, 255), 1.0, bits=24)
        assert idx == -1

    def test_pick_draws_imports_as_reserved_id(self):
        calls = []

        class Drawer:
            def draw(self, gl, meshes, camera, w, h, **kw):
                calls.append((kw, w, h))

        view = _ViewportApi()
        view._pick_mode = True
        view._imported_meshes = SimpleNamespace(is_empty=lambda: False)
        view._imported_mesh_drawer = Drawer()
        view._camera = object()
        view._assembly_instances = []
        view._pick_size = (80, 60)
        view.framebuffer_size = lambda: (64, 48)
        KenformaGLViewport._draw_imported_meshes(view)
        assert calls
        kw, w, h = calls[0]
        assert kw.get('flat_color') is True
        assert kw.get('depth_test') is False
        assert kw.get('albedo') == (1.0, 0.0, 0.0)
        assert (w, h) == (80, 60)

    def test_pick_import_does_not_inherit_or_leak_depth_state(self):
        """Pick draw sets depth off explicitly and restores leftover state."""
        leftover_on, during_on, after_on = _pick_import_depth_case(True)
        assert leftover_on is True
        assert during_on == [False]
        assert after_on is True
        leftover_off, during_off, after_off = _pick_import_depth_case(False)
        assert leftover_off is False
        assert during_off == [False]
        assert after_off is False

    def test_each_import_depth_mutant_fails_the_pin(self, monkeypatch):
        """Mutant row: a pick draw that leaks leftover depth state."""
        from kenforma.ui.gl import imported_mesh as im

        for name, attr in IMPORT_DEPTH_MUTANTS:
            monkeypatch.setattr(im, attr, lambda gl, prev: None)
            leftover, during, after = _pick_import_depth_case(True)
            leaked = after is not leftover or during != [False]
            monkeypatch.undo()
            assert leaked, f'mutant survived: {name}'

    def test_hover_over_imported_mesh_is_a_miss_not_a_face_behind(self):
        from kenforma.gpu.face_pick import decode_pick_pixel

        # Reserved miss overwrites the SDF id that would have been behind.
        behind = (0, 10, 20, 0)  # instance 0 with a depth
        idx, dist, _why = decode_pick_pixel(behind, 1.0)
        assert idx == 0 and dist is not None
        occluder = (255, 0, 0, 255)
        idx, dist, _why = decode_pick_pixel(occluder, 1.0)
        assert idx == -1
        assert dist is None


class TestRearmTimerWiring:
    def _host(self):
        from ._qt import require_qt
        require_qt(allow_module_level=False)
        from kenforma.ui.hover import HoverThrottle
        from kenforma.ui.viewport import KenformaViewport

        class Timer:
            def __init__(self):
                self.interval = None
                self.started = 0
                self.stopped = 0

            def setSingleShot(self, _v):
                pass

            def setInterval(self, ms):
                self.interval = int(ms)

            def timeout(self):
                return SimpleNamespace(connect=lambda fn: None)

            def start(self):
                self.started += 1

            def stop(self):
                self.stopped += 1

        timer = Timer()
        host = SimpleNamespace(
            hover_throttle=HoverThrottle(),
            _hover_rearm_timer=timer,
            sketch_plane_picking=False,
            _sketch_plane=None,
        )
        host._start_hover_rearm_timer = (
            lambda ms=None: KenformaViewport._start_hover_rearm_timer(host, ms))
        host._cancel_hover_rearm_timer = (
            lambda: KenformaViewport._cancel_hover_rearm_timer(host))
        host._rearm_hover_after_pick = (
            lambda scheduled: KenformaViewport._rearm_hover_after_pick(
                host, scheduled))
        host._on_frame_presented = (
            lambda: KenformaViewport._on_frame_presented(host))
        host._hover_left = lambda: KenformaViewport._hover_left(host)
        host._clear_hover_tint = lambda: None
        host._set_entity_hover = lambda *_a: None
        host._sketch_overlay = lambda: SimpleNamespace(
            set_relation_hover=lambda *_a: None)
        host.setToolTip = lambda *_a: None
        host._set_trim_preview = lambda *_a: None
        host._set_snap_lock = lambda *_a: None
        host.set_face_hud = lambda *_a, **_k: None
        host.hover_face_changed = SimpleNamespace(
            emit=lambda *_a: None)
        host.face_hud = None
        return host, timer

    def test_unchanged_face_starts_sixteen_ms_timer(self):
        from kenforma.ui.hover import HoverThrottle

        host, timer = self._host()
        host.hover_throttle.moved((1, 1))
        host._rearm_hover_after_pick(False)
        assert timer.started == 1
        assert timer.interval == HoverThrottle.REARM_MS

    def test_changed_face_starts_the_watchdog(self):
        from kenforma.ui.hover import HoverThrottle

        host, timer = self._host()
        host.hover_throttle.moved((1, 1))
        host._rearm_hover_after_pick(True)
        assert timer.started == 1
        assert timer.interval == HoverThrottle.WATCHDOG_MS

    def test_frame_presented_cancels_the_timer(self):
        host, timer = self._host()
        host.hover_throttle.moved((1, 1))
        host._rearm_hover_after_pick(True)
        host._on_frame_presented()
        assert timer.stopped >= 1


@pytest.mark.gpu
def test_widget_framebuffer_pixel_unchanged_after_pick(monkeypatch):
    """hw tier: the widget FBO pixel at the cursor survives a pick.

    main: pick paints the miss sentinel into the widget framebuffer.
    """
    fake = _install_pick_gl(monkeypatch, _FakePickGL())
    view = _pick_view()
    before = bytes(fake.pixels[WIDGET_FBO])
    KenformaGLViewport._read_pick_region(view, 2, 3, 1, 1)
    after = bytes(fake.pixels[WIDGET_FBO])
    assert after == before
    assert fake.widget_writes == 0
