"""Adaptive interactive paint gate.

Orbit / zoom / pan feed measured frame times to the adaptive
scale controller. A fast SDF stays at 1.0; a slow one steps
down to the floor, then idle restores full quality. These tests
do not open a GL context and do not load
``examples/castle_dice_tower.kenforma``.
"""

from __future__ import annotations

import inspect

import pytest

from kenforma.ui.gl.camera import OrbitCamera
from kenforma.ui.gl.adaptive_scale import (
    DEFAULT_SCALE_FLOOR,
    DWELL_FRAMES,
    INTERACTION_SCALE_ENABLED_KEY,
    apply_interaction_scale_settings,
)
from kenforma.ui.gl.dense_paint import (
    DENSE_PAINT_IDLE_MS,
    DENSE_PART_BOOL_OPS,
    DENSE_PART_EFFECTS_STATUS,
    DENSE_PART_GLSL_CHARS,
    DENSE_PART_RENDER_SCALE,
    SDF_BOOL_CALLS,
    SdfPaintCost,
    dense_effects_status_text,
    dense_render_scale,
    gated_dense_shade_mask,
    is_dense_sdf,
    sdf_bool_op_count,
    sdf_paint_cost,
    sdf_subtract_count,
)
from kenforma.ui.gl.shaders import (
    SHADE_ALL,
    SHADE_AO,
    SHADE_SHADOW,
    SHADE_TRANSPARENT,
)
from kenforma.ui.gl import viewport as viewport_mod
from kenforma.ui.gl.viewport import KenformaGLViewport

from ._viewport_api import _ViewportApi


def _glsl_with_subtracts(n: int, *, min_chars: int = 0) -> str:
    """Synthetic ``sdf_scene``: ``n`` subtracts, padded to ``min_chars``."""
    lines = [
        'float sdf_scene(vec3 p) {',
        '    float d = sdf_box(p, vec3(1.0));',
    ]
    lines.extend(f'    d = sdf_subtract(d, d{i});' for i in range(int(n)))
    lines.append('    return d;')
    lines.append('}')
    body = '\n'.join(lines)
    if len(body) < int(min_chars):
        body = body + '\n//' + ('x' * (int(min_chars) - len(body) - 3))
    return body


def _castle_class_glsl() -> str:
    """Castle tip compile is ~114 KB / ~164 ``sdf_subtract``."""
    return _glsl_with_subtracts(164, min_chars=114_000)


def _view(glsl: str = '', *, interacting: bool = False,
          shade_mask: int = SHADE_ALL, pick: bool = False,
          instances: int = 1):
    """Viewport methods on a plain object. No QOpenGLWidget."""
    view = _ViewportApi()
    view._shade_mask = shade_mask
    view._sdf_glsl = glsl
    view._dense_paint_interacting = interacting
    view._dense_paint_cost = None
    view._dense_paint_idle_timer = None
    view._adaptive_scale = None
    view._interaction_scale_by_doc = {}
    view._interaction_timing_owned = False
    view._gpu_timing_mode = None
    view._assembly_materials = [object()] * int(instances) if instances else []
    view._assembly_instances = view._assembly_materials
    view._part_ref = object() if instances == 1 else None
    view._pick_mode = pick
    view._camera_drag = None
    view._mouse_btn = None
    view._updates = 0
    view.update = lambda: setattr(view, '_updates', view._updates + 1)
    if interacting:
        KenformaGLViewport._interaction_scale_controller(view).begin()
    return view


def _drive_slow(view, n: int | None = None, ms: float = 40.0) -> float:
    """Feed slow GPU samples as if timer_query had reported them."""
    count = DWELL_FRAMES * 3 if n is None else int(n)
    for _ in range(count):
        KenformaGLViewport._note_interaction_frame(view, ms)
    return KenformaGLViewport.effective_render_scale(view)


class TestDensityThresholds:
    def test_named_constants_are_castle_class(self):
        assert DENSE_PART_GLSL_CHARS == 80_000
        assert DENSE_PART_BOOL_OPS == 100
        assert DENSE_PART_RENDER_SCALE == 0.5
        assert DENSE_PAINT_IDLE_MS == 200
        assert 'sdf_subtract(' in SDF_BOOL_CALLS

    def test_castle_class_body_is_dense(self):
        glsl = _castle_class_glsl()
        cost = sdf_paint_cost(glsl)
        assert isinstance(cost, SdfPaintCost)
        assert cost.glsl_chars >= 114_000
        assert cost.subtract_ops == 164
        assert cost.bool_ops == 164
        assert cost.dense is True
        assert is_dense_sdf(glsl) is True

    def test_bool_count_alone_trips_the_gate(self):
        glsl = _glsl_with_subtracts(DENSE_PART_BOOL_OPS)
        assert len(glsl) < DENSE_PART_GLSL_CHARS
        assert sdf_bool_op_count(glsl) == DENSE_PART_BOOL_OPS
        assert is_dense_sdf(glsl) is True

    def test_glsl_size_alone_trips_the_gate(self):
        glsl = _glsl_with_subtracts(0, min_chars=DENSE_PART_GLSL_CHARS)
        assert sdf_bool_op_count(glsl) == 0
        assert sdf_subtract_count(glsl) == 0
        assert len(glsl) >= DENSE_PART_GLSL_CHARS
        assert is_dense_sdf(glsl) is True

    def test_dense_plate_class_stays_below(self):
        # #503 plate: 9,157 chars / 64 holes. Must not inherit this gate.
        glsl = _glsl_with_subtracts(64, min_chars=9_157)
        cost = sdf_paint_cost(glsl)
        assert cost.subtract_ops == 64
        assert cost.glsl_chars < DENSE_PART_GLSL_CHARS
        assert cost.bool_ops < DENSE_PART_BOOL_OPS
        assert cost.dense is False
        assert is_dense_sdf(glsl) is False

    def test_empty_and_small_bodies_are_not_dense(self):
        assert is_dense_sdf('') is False
        assert is_dense_sdf(None) is False
        assert sdf_paint_cost('float sdf_scene(vec3 p) { return 1.0; }').dense is False

    def test_intersect_sharp_is_not_counted_as_intersect(self):
        src = 'float d = sdf_intersect_sharp(a, b);'
        assert sdf_bool_op_count(src) == 0


class TestPureGateFunctions:
    def test_idle_or_full_scale_leaves_requested_mask(self):
        assert gated_dense_shade_mask(
            SHADE_ALL, interacting=False, dense=True) == SHADE_ALL
        assert gated_dense_shade_mask(
            SHADE_ALL, interacting=True, dense=True) == SHADE_ALL
        assert gated_dense_shade_mask(
            SHADE_ALL, interacting=True, dense=False) == SHADE_ALL
        assert dense_render_scale(interacting=False, dense=True) == 1.0
        assert dense_render_scale(interacting=True, dense=True) == 1.0
        assert dense_effects_status_text(interacting=False, dense=True) == ''
        assert dense_effects_status_text(interacting=True, dense=True) == ''

    def test_reduced_scale_or_over_target_clears_shadow_and_ao(self):
        assert gated_dense_shade_mask(
            SHADE_ALL, interacting=True, scale=0.75
        ) == SHADE_TRANSPARENT
        assert gated_dense_shade_mask(
            SHADE_ALL, interacting=True, scale=1.0, over_target=True
        ) == SHADE_TRANSPARENT
        assert dense_render_scale(
            interacting=True, scale=DEFAULT_SCALE_FLOOR
        ) == DEFAULT_SCALE_FLOOR
        text = dense_effects_status_text(
            interacting=True, scale=DEFAULT_SCALE_FLOOR)
        assert text == DENSE_PART_EFFECTS_STATUS
        assert 'navigating' in text.lower()


class TestViewportInteractivePath:
    """Fails if the viewport ignores density or the interacting flag."""

    def test_castle_class_interaction_starts_full_then_steps_down(self):
        view = _view(_castle_class_glsl())
        assert KenformaGLViewport.is_dense_part_sdf(view) is True
        assert KenformaGLViewport.effective_shade_mask(view) == SHADE_ALL
        assert KenformaGLViewport.effective_render_scale(view) == 1.0
        w, h, scale = KenformaGLViewport._paint_target_size(view, 1000, 800)
        assert scale == 1.0
        assert (w, h) == (1000, 800)

        assert KenformaGLViewport.begin_dense_interactive_paint(view) is True
        assert KenformaGLViewport._dense_interactive_gate_on(view) is True
        # First frames stay full quality until a slow sample arrives.
        assert KenformaGLViewport.effective_shade_mask(view) == SHADE_ALL
        assert KenformaGLViewport.effective_render_scale(view) == 1.0
        assert KenformaGLViewport.large_scene_status_text(view) == ''

        assert _drive_slow(view) == DEFAULT_SCALE_FLOOR
        assert KenformaGLViewport.effective_shade_mask(view) == SHADE_TRANSPARENT
        w, h, scale = KenformaGLViewport._paint_target_size(view, 1000, 800)
        assert scale == DEFAULT_SCALE_FLOOR
        assert (w, h) == (650, 520)
        assert KenformaGLViewport.large_scene_status_text(view) == (
            DENSE_PART_EFFECTS_STATUS)
        # Second begin does not re-flip.
        assert KenformaGLViewport.begin_dense_interactive_paint(view) is False

        assert KenformaGLViewport.end_dense_interactive_paint(view) is True
        assert KenformaGLViewport._dense_interactive_gate_on(view) is False
        assert KenformaGLViewport.effective_shade_mask(view) == SHADE_ALL
        assert KenformaGLViewport.effective_render_scale(view) == 1.0
        assert view._updates >= 1
        assert KenformaGLViewport.end_dense_interactive_paint(view) is False

    def test_small_sdf_stays_full_quality_on_fast_frames(self):
        view = _view(_glsl_with_subtracts(8))
        assert KenformaGLViewport.is_dense_part_sdf(view) is False
        assert KenformaGLViewport.begin_dense_interactive_paint(view) is True
        assert view._dense_paint_interacting is True
        for _ in range(8):
            KenformaGLViewport._note_interaction_frame(view, 8.0)
        assert KenformaGLViewport.effective_shade_mask(view) == SHADE_ALL
        assert KenformaGLViewport.effective_render_scale(view) == 1.0

    def test_alternating_frames_do_not_toggle_shadows_ao(self):
        view = _view(_glsl_with_subtracts(8))
        KenformaGLViewport.begin_dense_interactive_paint(view)
        masks = []
        for ms in (25.0, 10.0) * 16:
            KenformaGLViewport._note_interaction_frame(view, ms)
            masks.append(KenformaGLViewport.effective_shade_mask(view))
        assert set(masks) == {SHADE_ALL}
        assert KenformaGLViewport.effective_render_scale(view) == 1.0
        flips = sum(a != b for a, b in zip(masks, masks[1:]))
        assert flips == 0

    def test_small_sdf_steps_down_when_frames_are_slow(self):
        view = _view(_glsl_with_subtracts(8))
        KenformaGLViewport.begin_dense_interactive_paint(view)
        assert _drive_slow(view) == DEFAULT_SCALE_FLOOR
        assert KenformaGLViewport.effective_shade_mask(view) == SHADE_TRANSPARENT

    def test_next_gesture_starts_one_rung_higher_than_remembered(self):
        view = _view(_glsl_with_subtracts(8))
        KenformaGLViewport.begin_dense_interactive_paint(view)
        _drive_slow(view)
        KenformaGLViewport.end_dense_interactive_paint(view)
        assert KenformaGLViewport.effective_render_scale(view) == 1.0
        KenformaGLViewport.begin_dense_interactive_paint(view)
        assert KenformaGLViewport.effective_render_scale(view) == 0.75

    def test_off_switch_pins_the_scale_at_one(self):
        view = _view(_glsl_with_subtracts(8))

        class Store:
            def value(self, key, default=None):
                if key == INTERACTION_SCALE_ENABLED_KEY:
                    return False
                return default

        apply_interaction_scale_settings(view, Store())
        KenformaGLViewport.begin_dense_interactive_paint(view)
        assert _drive_slow(view) == 1.0
        assert KenformaGLViewport.effective_render_scale(view) == 1.0
        assert KenformaGLViewport.effective_shade_mask(view) == SHADE_ALL
        w, h, scale = KenformaGLViewport._paint_target_size(view, 1000, 800)
        assert scale == 1.0
        assert (w, h) == (1000, 800)

    def test_selection_stays_full_resolution_while_interacting(self):
        view = _view(_glsl_with_subtracts(8), interacting=True)
        _drive_slow(view)
        assert KenformaGLViewport.effective_render_scale(view) == (
            DEFAULT_SCALE_FLOOR)
        w, h, scale = KenformaGLViewport._paint_target_size(view, 1000, 800)
        assert scale == DEFAULT_SCALE_FLOOR
        assert (w, h) == (650, 520)
        view._selected_instance = 0
        w, h, scale = KenformaGLViewport._paint_target_size(view, 1000, 800)
        assert scale == 1.0
        assert (w, h) == (1000, 800)
        assert KenformaGLViewport._has_selection_overlay(view) is True

    def test_selection_does_not_bypass_large_scene_scale(self):
        view = _view(
            _castle_class_glsl(), interacting=True, instances=1_000_000)
        view._selected_instance = 0
        w, h, scale = KenformaGLViewport._paint_target_size(view, 1000, 800)
        assert scale == 0.5
        assert (w, h) == (500, 400)
        assert KenformaGLViewport._has_selection_overlay(view) is True

    def test_forced_full_res_frames_tag_painted_scale_and_hold_controller(self):
        view = _view(_glsl_with_subtracts(8), interacting=True)
        _drive_slow(view)
        ctrl = KenformaGLViewport._interaction_scale_controller(view)
        held = ctrl.scale
        assert held == DEFAULT_SCALE_FLOOR
        view._selected_instance = 0
        _, _, painted = KenformaGLViewport._paint_target_size(view, 1000, 800)
        assert painted == 1.0
        view._gpu_open_slot = {}
        KenformaGLViewport._tag_open_timing_slot(view)
        assert view._gpu_open_slot['interaction_scale'] == painted
        assert view._gpu_open_slot['interaction_epoch'] == ctrl.epoch
        for _ in range(20):
            KenformaGLViewport._note_interaction_frame(view, 40.0)
        assert ctrl.scale == held
        assert KenformaGLViewport.effective_render_scale(view) == held
        KenformaGLViewport.end_dense_interactive_paint(view)
        assert KenformaGLViewport._remembered_interaction_scale(view) == held

    def test_triad_and_selection_overlays_paint_after_scale_blit(self):
        frame = inspect.getsource(KenformaGLViewport._paint_frame)
        assert frame.index('_end_scale_target') < frame.index(
            '_paint_full_res_overlays')
        overlays = inspect.getsource(KenformaGLViewport._paint_full_res_overlays)
        assert 'draw_triad_gl' in overlays
        body = inspect.getsource(KenformaGLViewport._paint_frame_body)
        assert '_full_res_overlays_pending' in body
        target = inspect.getsource(KenformaGLViewport._paint_target_size)
        assert '_has_selection_overlay' in target

    def test_scaled_scene_draws_triad_after_blit_at_full_res(self):
        view = _view(_glsl_with_subtracts(8), interacting=True)
        _drive_slow(view)
        assert KenformaGLViewport.effective_render_scale(view) == (
            DEFAULT_SCALE_FLOOR)
        order = []
        view.framebuffer_size = lambda: (1000, 800)
        view._select_clip_program = lambda: None
        view._tag_open_timing_slot = lambda *a, **k: None
        view._refresh_large_scene_status = lambda: ''
        view._begin_scale_target = (
            lambda w, h: order.append(('begin', w, h)) or True)
        view._end_scale_target = (
            lambda *a: order.append(('end', a[0], a[1], a[2], a[3])))
        view._paint_frame_body = (
            lambda clock, w, h: order.append((
                'body', w, h,
                bool(view._full_res_overlays_pending))))
        view._paint_full_res_overlays = (
            lambda clock, w, h: order.append(('overlays', w, h)))
        KenformaGLViewport._paint_frame(view)
        assert order[0] == ('begin', 650, 520)
        assert order[1] == ('body', 650, 520, True)
        assert view._full_res_overlays_pending is False
        assert order[2] == ('end', 650, 520, 1000, 800)
        assert order[3] == ('overlays', 1000, 800)

    def test_instance_zero_selection_still_uploads_through_overlay_paint(
            self, monkeypatch):
        """Laptop QA: castle instance 0 was byte-identical to no selection.

        The tint is in-shader. The overlay pass is triad-only.
        ``_paint_frame_body`` must upload instance 0 as 0 while
        overlays are pending (``0 or -1`` is -1 in Python).
        """
        view = _view(
            _castle_class_glsl(), interacting=True, instances=1_000_000)
        view._selected_instance = 0
        order = []
        view.framebuffer_size = lambda: (1000, 800)
        view._select_clip_program = lambda: None
        view._tag_open_timing_slot = lambda *a, **k: None
        view._refresh_large_scene_status = lambda: ''
        view._begin_scale_target = lambda w, h: True
        view._end_scale_target = lambda *a: order.append(('end',) + a)
        view._paint_full_res_overlays = (
            lambda clock, w, h: order.append((
                'overlays', view._selected_instance, w, h)))

        def body(clock, w, h):
            order.append((
                'body', view._selected_instance,
                bool(view._full_res_overlays_pending), w, h))

        view._paint_frame_body = body
        KenformaGLViewport._paint_frame(view)
        assert order[0] == ('body', 0, True, 500, 400)
        assert order[1][0] == 'end'
        assert order[2] == ('overlays', 0, 1000, 800)

        host = _view(_castle_class_glsl(), interacting=True, instances=0)
        host._selected_instance = 0
        host._program = 7
        host._error = None
        host._vao = 1
        host._full_res_overlays_pending = True
        host._camera = OrbitCamera()
        host.pick_depth_scale = lambda: 1.0
        names = {}
        asked = []

        def ul(name):
            asked.append(name)
            loc = names.setdefault(name, len(names) + 1)
            return loc

        host._uniform_loc = ul
        host._set_theme_uniforms = lambda _ul: None
        host._set_clip_uniforms = lambda _ul: None
        host._set_cap_uniforms = lambda _ul: None
        host._rebind_resident_textures = lambda: None
        host._begin_draw_timing = lambda: None
        host._end_draw_timing = lambda: None
        host._draw_imported_meshes = lambda: None
        host._commit_paint_debug = lambda clock: None
        uploaded = {}

        def rec_1i(loc, value, *a):
            inv = {v: k for k, v in names.items()}
            uploaded[inv.get(loc, loc)] = int(value)

        gl = pytest.importorskip('OpenGL.GL')
        monkeypatch.setattr(gl, 'glUniform1i', rec_1i)
        for name in (
                'glClear', 'glUseProgram', 'glBindVertexArray',
                'glUniform3f', 'glUniform2f', 'glUniform1f',
                'glUniform1iv', 'glUniformMatrix4fv', 'glDrawArrays',
                'glEnable', 'glDepthFunc'):
            monkeypatch.setattr(
                viewport_mod, name, lambda *a, **k: None, raising=False)
        from kenforma.ui.gl.viewport import _paint_debug_clock
        KenformaGLViewport._paint_frame_body(
            host, _paint_debug_clock(), 500, 400)
        assert uploaded.get('uSelectedInstance') == 0
        assert 'uSelPartColor' in asked
        body = inspect.getsource(KenformaGLViewport._paint_frame_body)
        assert '_set_highlight_uniforms' in body
        overlays = inspect.getsource(
            KenformaGLViewport._paint_full_res_overlays)
        assert 'uSelectedInstance' not in overlays
        assert '_set_highlight_uniforms' not in overlays

    def test_overlays_bind_widget_fbo_and_full_viewport_after_real_blit(
            self, monkeypatch):
        from kenforma.ui.gl import triad_draw

        class FakeGL:
            FRAMEBUFFER = 36160
            READ_FRAMEBUFFER = 36008
            DRAW_FRAMEBUFFER = 36009
            COLOR_BUFFER_BIT = 16384
            LINEAR = 9729

            def __init__(self):
                self.bound = 7
                self.binds = []
                self.viewports = []
                self.blits = []

            def glBindFramebuffer(self, target, name):
                self.bound = int(name)
                self.binds.append((int(target), int(name)))

            def glViewport(self, x, y, w, h):
                self.viewports.append((int(x), int(y), int(w), int(h)))

            def glBlitFramebuffer(self, *a):
                self.blits.append(a)

            def glGetIntegerv(self, enum):
                return self.bound

        fake = FakeGL()
        for name in (
                'glBindFramebuffer', 'glViewport', 'glBlitFramebuffer',
                'glGetIntegerv'):
            monkeypatch.setattr(
                viewport_mod, name, getattr(fake, name), raising=False)
        monkeypatch.setattr(
            viewport_mod, 'GL_FRAMEBUFFER', fake.FRAMEBUFFER, raising=False)
        monkeypatch.setattr(
            viewport_mod, 'GL_READ_FRAMEBUFFER', fake.READ_FRAMEBUFFER,
            raising=False)
        monkeypatch.setattr(
            viewport_mod, 'GL_DRAW_FRAMEBUFFER', fake.DRAW_FRAMEBUFFER,
            raising=False)
        monkeypatch.setattr(
            viewport_mod, 'GL_COLOR_BUFFER_BIT', fake.COLOR_BUFFER_BIT,
            raising=False)
        monkeypatch.setattr(
            viewport_mod, 'GL_LINEAR', fake.LINEAR, raising=False)

        view = _view(_glsl_with_subtracts(8), interacting=True)
        _drive_slow(view)
        view.framebuffer_size = lambda: (1000, 800)
        view.defaultFramebufferObject = lambda: 7
        view._scale_fbo = 201
        view._scale_tex = 101
        view._scale_size = (650, 520)
        view._scale_prev_fbo = 7
        view._select_clip_program = lambda: None
        view._tag_open_timing_slot = lambda *a, **k: None
        view._refresh_large_scene_status = lambda: ''
        view._begin_scale_target = lambda w, h: True
        view._paint_frame_body = lambda *a, **k: None

        triad_at = []

        def spy(widget):
            triad_at.append((
                fake.bound,
                fake.viewports[-1] if fake.viewports else None,
            ))

        monkeypatch.setattr(triad_draw, 'draw_triad_gl', spy)
        KenformaGLViewport._paint_frame(view)
        assert fake.blits
        assert triad_at == [(7, (0, 0, 1000, 800))]
        assert fake.binds[-1][1] == 7
        assert fake.viewports[-1] == (0, 0, 1000, 800)

    def test_pick_stays_full_resolution_while_interacting(self):
        view = _view(_castle_class_glsl(), interacting=True, pick=True)
        _drive_slow(view)
        w, h, scale = KenformaGLViewport._paint_target_size(view, 1000, 800)
        assert scale == 1.0
        assert (w, h) == (1000, 800)
        # Lighting still drops — pick IDs do not use the shadow march.
        assert (KenformaGLViewport.effective_shade_mask(view)
                & (SHADE_SHADOW | SHADE_AO)) == 0

    @pytest.mark.parametrize('flag', KenformaGLViewport.READBACK_SCALE_FLAGS)
    def test_each_readback_flag_forces_scale_1_while_interacting(self, flag):
        view = _view(_castle_class_glsl(), interacting=True)
        setattr(view, flag, True)
        w, h, scale = KenformaGLViewport._paint_target_size(view, 1000, 800)
        assert scale == 1.0
        assert (w, h) == (1000, 800)

    def test_large_scene_still_wins_on_n(self):
        view = _view(_castle_class_glsl(), instances=1_000_000)
        assert KenformaGLViewport.effective_render_scale(view) == 0.5
        assert KenformaGLViewport.effective_shade_mask(view) == SHADE_TRANSPARENT
        assert 'very large' in KenformaGLViewport.large_scene_status_text(
            view).lower()


class TestCameraWiring:
    def test_orbit_pan_zoom_call_begin(self):
        moved = inspect.getsource(KenformaGLViewport._on_camera_moved)
        assert 'begin_dense_interactive_paint' in moved
        init = inspect.getsource(KenformaGLViewport.__init__)
        assert '_install_dense_paint_gate' in init
        install = inspect.getsource(KenformaGLViewport._install_dense_paint_gate)
        assert 'cam.pan' in install
        assert 'cam.zoom' in install
        assert 'cam.fit' not in install
        release = inspect.getsource(KenformaGLViewport.mouseReleaseEvent)
        assert 'end_dense_interactive_paint' in release
        begin = inspect.getsource(KenformaGLViewport.begin_dense_interactive_paint)
        assert 'is_dense_part_sdf' not in begin
        assert '_ensure_interaction_timing' in begin
        record = inspect.getsource(KenformaGLViewport._record_frame_time)
        assert '_note_interaction_frame' not in record
        store = inspect.getsource(KenformaGLViewport._store_elapsed)
        assert '_note_interaction_frame' in store
        assert 'interaction_scale' in store
        fallback = inspect.getsource(KenformaGLViewport._record_gpu_fallback)
        assert 'stays at 1.0' in fallback
        assert 'CPU wall time' not in fallback
        doc = inspect.getsource(KenformaGLViewport._interaction_document)
        assert 'id(' not in doc
        cache = inspect.getsource(KenformaGLViewport._interaction_scale_cache)
        assert 'WeakKeyDictionary' in cache
        paint = inspect.getsource(KenformaGLViewport._paint_frame)
        assert paint.index('_end_scale_target') < paint.index(
            '_paint_full_res_overlays')
        assert '_full_res_overlays_pending' in paint
        overlays = inspect.getsource(
            KenformaGLViewport._paint_full_res_overlays)
        assert 'draw_triad_gl' in overlays
        target = inspect.getsource(KenformaGLViewport._paint_target_size)
        assert '_has_selection_overlay' in target
        from pathlib import Path
        root = Path(__file__).resolve().parents[1]
        menu = (root / 'kenforma' / 'ui' / 'mainwindow.py').read_text(
            encoding='utf-8')
        assert "act('&Preferences…', self._show_preferences)" in menu
        prefs = (root / 'kenforma' / 'ui' / 'preferences.py').read_text(
            encoding='utf-8')
        assert 'Adaptive interaction resolution' in prefs
        assert INTERACTION_SCALE_ENABLED_KEY in prefs
        assert 'shadows/AO' in prefs

    def test_zoom_and_pan_flip_the_gate_on_a_dense_sdf(self):
        cam = OrbitCamera()
        view = _view(_castle_class_glsl())
        view._camera = cam
        KenformaGLViewport._install_dense_paint_gate(view)
        assert view._dense_paint_interacting is False
        cam.zoom(-1.0)
        assert view._dense_paint_interacting is True
        KenformaGLViewport.end_dense_interactive_paint(view)
        assert view._dense_paint_interacting is False
        cam.pan(4.0, 0.0)
        assert view._dense_paint_interacting is True

    def test_fit_does_not_flip_the_gate(self):
        cam = OrbitCamera()
        view = _view(_castle_class_glsl())
        view._camera = cam
        KenformaGLViewport._install_dense_paint_gate(view)
        cam.fit((0.0, 0.0, 0.0), (0.04, 0.04, 0.02))
        assert view._dense_paint_interacting is False

    def test_held_orbit_cancels_the_idle_timer(self, monkeypatch):
        cancelled = []
        monkeypatch.setattr(
            KenformaGLViewport, '_cancel_dense_paint_idle',
            lambda self: cancelled.append('cancel'))
        monkeypatch.setattr(
            KenformaGLViewport, '_arm_dense_paint_idle',
            lambda self: cancelled.append('arm'))
        view = _view(_castle_class_glsl())
        view._camera_drag = 'orbit'
        view._mouse_btn = object()
        KenformaGLViewport.begin_dense_interactive_paint(view)
        assert cancelled == ['cancel']

    def test_scale_target_kept_while_dense_interacting(self):
        src = inspect.getsource(
            KenformaGLViewport._release_scale_target_if_unused)
        assert '_dense_interactive_gate_on' in src

    def test_upscale_uses_linear_filtering(self):
        alloc = inspect.getsource(KenformaGLViewport._alloc_scale_target)
        blit = inspect.getsource(KenformaGLViewport._end_scale_target)
        assert 'GL_LINEAR' in alloc
        assert 'GL_LINEAR' in blit

    def test_zoom_flips_the_gate_on_a_small_sdf(self):
        cam = OrbitCamera()
        view = _view(_glsl_with_subtracts(8))
        view._camera = cam
        KenformaGLViewport._install_dense_paint_gate(view)
        cam.zoom(-1.0)
        assert view._dense_paint_interacting is True
        assert KenformaGLViewport.effective_render_scale(view) == 1.0

    def test_one_observe_per_timed_frame_from_store_elapsed(self):
        view = _view(_glsl_with_subtracts(8))
        KenformaGLViewport.begin_dense_interactive_paint(view)
        ctrl = KenformaGLViewport._interaction_scale_controller(view)
        calls = []
        real = ctrl.observe

        def counted(frame_ms, **kwargs):
            calls.append((frame_ms, kwargs))
            return real(frame_ms, **kwargs)

        ctrl.observe = counted
        view._frame_times_ms = []
        view._gpu_times_ms = []
        view._gpu_wait_ms = []
        view._gpu_draw_times_ms = []
        view._frame_records = []
        view._paint_count = 1
        slot = {
            'elapsed_ms': 40.0,
            'suppress': False,
            'record': {'paint_ms': None},
            'interaction_scale': 1.0,
            'interaction_epoch': ctrl.epoch,
        }
        KenformaGLViewport._store_elapsed(view, slot)
        KenformaGLViewport._record_frame_time(view, 2.0, 40.0)
        assert len(calls) == 1
        assert calls[0][0] == 40.0
        assert calls[0][1]['rendered_scale'] == 1.0
        assert calls[0][1]['epoch'] == ctrl.epoch

    def test_cpu_submit_time_does_not_step_down(self):
        view = _view(_glsl_with_subtracts(8))
        KenformaGLViewport.begin_dense_interactive_paint(view)
        view._frame_times_ms = []
        view._gpu_times_ms = []
        view._gpu_wait_ms = []
        view._gpu_draw_times_ms = []
        view._frame_records = []
        view._paint_count = 1
        for _ in range(DWELL_FRAMES * 3):
            KenformaGLViewport._record_frame_time(view, 2.0, None)
        assert KenformaGLViewport.effective_render_scale(view) == 1.0

    def test_stale_timer_sample_is_dropped(self):
        view = _view(_glsl_with_subtracts(8))
        KenformaGLViewport.begin_dense_interactive_paint(view)
        ctrl = KenformaGLViewport._interaction_scale_controller(view)
        epoch = ctrl.epoch
        _drive_slow(view, n=DWELL_FRAMES)
        assert KenformaGLViewport.effective_render_scale(view) == 0.85
        KenformaGLViewport._note_interaction_frame(
            view, 40.0, rendered_scale=1.0, epoch=epoch)
        assert KenformaGLViewport.effective_render_scale(view) == 0.85
