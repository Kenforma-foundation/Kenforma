"""
tests/test_shade_attribution.py
===============================
Shading-attribution instrumentation. Measurement only.

The shipping image stays the all-on shade mask, and debug mode 3 is
not in that shader. No GPU: the uniform, the compile switch, the
readback path and the timer-query objects are checked against the
source and a mocked GL.
"""

from __future__ import annotations

import inspect
import json

import pytest

from kenforma.ui.gl.shaders import (
    LEAF_PASSES,
    SHADE_ALL,
    SHADE_AO,
    SHADE_SHADOW,
    SHADE_TRANSPARENT,
    _FRAG_TEMPLATE,
    instrument_leaf_passes,
    instrument_transparent_fraction,
)
from kenforma.ui.gl.viewport import KenformaGLViewport

from ._viewport_api import _ViewportApi


def _view():
    """The viewport methods, on an object that is not a QOpenGLWidget."""
    view = _ViewportApi()
    view._shade_mask = SHADE_ALL
    view._leaf_pass_debug = False
    view._shader_builds = 0
    view._rebuilds = 0
    view.updates = 0

    def rebuild():
        view._rebuilds += 1
        view._shader_builds += 1

    def update():
        view.updates += 1

    view._rebuild_shader = rebuild
    view.update = update
    return view


def _pyopengl():
    """``OpenGL.GL``, or the capability skip when PyOpenGL is missing.

    GL is mocked in these tests, but the names they patch on
    ``kenforma.ui.gl.viewport`` exist only when PyOpenGL imports, and
    ``glFinish`` is patched on ``OpenGL.GL`` itself. PyOpenGL is in
    setup.py's ``ui`` extra, not ``dev``. The reason text is the one
    the llvmpipe children in ``tests/test_gl_camera_basis.py`` and
    ``tests/test_transparent_slab.py`` use. Only the import is
    guarded: an assertion after it still fails.
    """
    try:
        import OpenGL.GL as gl
    except Exception as exc:
        pytest.skip(f'PyOpenGL/EGL unavailable: {exc}')
    return gl


class TestTheShadeMaskUniform:
    """One int, three bits, referenced by the three passes it gates."""

    def test_the_uniform_is_declared(self):
        assert 'uniform int uShadeMask;' in _FRAG_TEMPLATE

    def test_the_bits_match_the_python_constants(self):
        assert f'const int SHADE_SHADOW      = {SHADE_SHADOW};' in _FRAG_TEMPLATE
        assert f'const int SHADE_AO          = {SHADE_AO};' in _FRAG_TEMPLATE
        assert (
            f'const int SHADE_TRANSPARENT = {SHADE_TRANSPARENT};'
            in _FRAG_TEMPLATE)
        assert SHADE_ALL == SHADE_SHADOW | SHADE_AO | SHADE_TRANSPARENT

    def test_shadow_ao_and_transparency_each_test_the_mask(self):
        ao = _FRAG_TEMPLATE.split('if ((uShadeMask & SHADE_AO) != 0)')[1]
        ao = ao.split('/*LEAF_PASS:ao_end*/')[0]
        assert 'calcAO(p, n, t)' in ao

        shadow = _FRAG_TEMPLATE.split(
            'if ((uShadeMask & SHADE_SHADOW) != 0)')[1]
        shadow = shadow.split('/*LEAF_PASS:shadow_end*/')[0]
        assert 'softShadow(' in shadow

        # The cap branch wraps before the mask, so a first-line split
        # on "if (alpha1 < 0.999" only sees "_frontIsCap". Both the
        # cap composite and the body else-if test SHADE_TRANSPARENT.
        # Only the body calls marchThroughTransparent.
        cap = _FRAG_TEMPLATE.split('if (alpha1 < kTransparentAlpha && _frontIsCap')[1]
        cap = cap.split('else if')[0]
        assert 'uShadeMask & SHADE_TRANSPARENT' in cap
        body = _FRAG_TEMPLATE.split('else if (alpha1 < kTransparentAlpha')[1]
        body = body.split('/*LEAF_PASS:trans_end*/')[0]
        assert 'uShadeMask & SHADE_TRANSPARENT' in body
        assert 'marchThroughTransparent(' in body

    def test_the_default_mask_is_every_bit(self):
        src = inspect.getsource(KenformaGLViewport.__init__)
        assert '_shade_mask' in src
        assert 'SHADE_ALL' in src

    def test_the_paint_uploads_the_uniform_after_the_local_import(self):
        """Same F823 constraint as uDebugMode: the function-local
        glUniform1i import shadows the module name for the whole
        function, so the upload has to sit below it."""
        src = inspect.getsource(KenformaGLViewport._paint_frame_body)
        assert "ul('uShadeMask')" in src
        assert src.index('from OpenGL.GL import glUniform1i') < src.index(
            "ul('uShadeMask')")


class TestSetShadeMaskDoesNotRecompile:

    def test_changing_the_mask_does_not_rebuild(self):
        view = _view()
        mask = KenformaGLViewport.set_shade_mask(
            view, shadow=False, ao=True, transparent=True)
        assert mask == SHADE_AO | SHADE_TRANSPARENT
        assert view.shade_mask() == mask
        assert view._rebuilds == 0
        assert view.shader_build_count() == 0
        # A repaint, so the new uniform is visible. Not a compile.
        assert view.updates == 1

    def test_the_all_on_call_is_the_shipping_mask(self):
        view = _view()
        assert KenformaGLViewport.set_shade_mask(
            view, shadow=True, ao=True, transparent=True) == SHADE_ALL
        assert view._rebuilds == 0

    def test_the_method_does_not_name_the_rebuilder(self):
        names = KenformaGLViewport.set_shade_mask.__code__.co_names
        assert '_rebuild_shader' not in names
        assert '_shader_builds' not in names


class TestLeafPassDebugIsCompiledOnlyWhenSelected:

    def test_the_shipping_template_has_no_mode_3_branch(self):
        assert 'uDebugMode == 3' not in _FRAG_TEMPLATE
        assert 'uDebugMode == 4' not in _FRAG_TEMPLATE
        assert 'uDebugMode == 3' not in instrument_leaf_passes(
            _FRAG_TEMPLATE, False)
        assert 'uDebugMode == 4' not in instrument_transparent_fraction(
            _FRAG_TEMPLATE, False)

    def test_selecting_it_compiles_the_branch_and_nothing_else_does(self):
        view = _view()
        KenformaGLViewport.set_shade_mask(view, shadow=False)
        assert view._rebuilds == 0
        KenformaGLViewport.set_leaf_pass_debug(view, True)
        assert view._rebuilds == 1
        assert view.leaf_pass_debug() is True
        # The same selection again is not another compile.
        KenformaGLViewport.set_leaf_pass_debug(view, True)
        assert view._rebuilds == 1
        KenformaGLViewport.set_shade_mask(view, ao=False)
        assert view._rebuilds == 1
        KenformaGLViewport.set_leaf_pass_debug(view, False)
        assert view._rebuilds == 2
        assert view.leaf_pass_debug() is False

    def test_the_rebuild_splices_only_while_the_flag_is_on(self):
        src = inspect.getsource(KenformaGLViewport._rebuild_shader)
        assert 'instrument_leaf_passes' in src
        assert '_leaf_pass_debug' in src
        assert 'instrument_transparent_fraction' in src
        assert '_transparent_fraction_debug' in src

    def test_the_instrumented_shader_writes_every_pass(self):
        src = instrument_leaf_passes(_FRAG_TEMPLATE, True)
        assert '/*LEAF_PASS:' not in src
        assert 'uDebugMode == 3' in src
        assert 'uniform int uLeafPass;' in src
        # Same 16-bit packing mode 2 already uses, so the existing
        # readback interprets it.
        assert 'float(_le & 255) / 255.0' in src
        assert 'float(_le >> 8) / 255.0' in src
        # Second-shade AO and shadow must not also land in the first
        # hit's buckets.
        assert 'if (_leafSecondShade == 0)' in src
        # Pass 7 is the counter after every pass, not a second primary.
        assert 'if (uLeafPass == 7) return _leafEvals;' in src
        for index, name in enumerate(LEAF_PASSES):
            if name == 'primary':
                assert 'return _leafPrimary;' in src
            elif name != 'all':
                assert f'uLeafPass == {index}' in src

    def test_the_readback_is_the_leaf_count_path(self):
        src = inspect.getsource(KenformaGLViewport.capture_leaf_pass_totals)
        assert '_capture_debug_frame' in src
        assert "'_debug_leaf_passes'" in src
        assert 'summarise' in src
        assert 'LEAF_PASSES' in src
        assert '_leaf_pass_index' in src
        # Turning the compile on for the capture puts it back after.
        assert 'set_leaf_pass_debug' in src


class TestTheDrawTimerQuery:

    def test_the_draw_query_is_created_and_read(self, monkeypatch):
        import ctypes

        import kenforma.ui.gl.viewport as vp
        _pyopengl()

        created = []
        counters = []
        began = []
        ended = []

        def gen(n):
            start = len(created) + 1
            ids = list(range(start, start + n))
            created.extend(ids)
            return ids

        def begin(target, query):
            began.append(int(query))

        def end(target):
            ended.append(int(target))

        def counter(query, target):
            counters.append(int(query))

        store = {}

        def read(query, pname, ptr):
            val = store.get(int(query), 0)
            ctypes.cast(ptr, ctypes.POINTER(ctypes.c_uint64)).contents.value = val

        monkeypatch.setattr(vp, 'glGenQueries', gen)
        monkeypatch.setattr(vp, 'glBeginQuery', begin)
        monkeypatch.setattr(vp, 'glEndQuery', end)
        monkeypatch.setattr(vp, 'glQueryCounter', counter)
        monkeypatch.setattr(vp, 'glGetQueryObjectui64v', read)
        monkeypatch.setattr(vp, '_TIMER_QUERY_AVAILABLE', True)
        monkeypatch.setattr(vp, '_TIMESTAMP_QUERY_AVAILABLE', True)
        monkeypatch.setattr(vp, 'GL_TIMESTAMP', 0x8E28)

        view = _view()
        view._gpu_timing_mode = 'timer_query'
        view._gpu_timing_method = None
        view._gpu_fallback_reason = None
        view._gpu_query = None
        view._gpu_draw_query = None
        view._draw_query_pending = False
        view._last_draw_ms = None
        view._record_gpu_fallback = (
            KenformaGLViewport._record_gpu_fallback.__get__(view))

        KenformaGLViewport._begin_gpu_timing(view)
        KenformaGLViewport._begin_draw_timing(view)
        KenformaGLViewport._end_draw_timing(view)

        # Query 1 is the whole-paint elapsed time, 10 ms. Queries 2 and
        # 3 are the draw timestamps, 4 ms apart.
        store[1] = 10_000_000
        store[2] = 5_000_000_000
        store[3] = 5_004_000_000
        import time
        paint_ms = KenformaGLViewport._end_gpu_timing(
            view, view._gpu_query, time.perf_counter())

        assert paint_ms == pytest.approx(10.0)
        assert view._last_draw_ms == pytest.approx(4.0)
        assert created == [1, 2, 3]
        assert began == [1]
        assert counters == [2, 3]
        assert ended == [vp.GL_TIME_ELAPSED]
        assert view.gpu_timing_method() == 'timer_query'
        assert view.gpu_fallback_reason() is None

    def test_the_sdf_draw_is_what_the_second_query_wraps(self):
        src = inspect.getsource(KenformaGLViewport._paint_frame_body)
        begin = src.index('_begin_draw_timing')
        draw = src.index('glDrawArrays')
        end = src.index('_end_draw_timing')
        meshes = src.index('_draw_imported_meshes')
        assert begin < draw < end < meshes


class TestSustainedFramesAndClockSlot:

    def _driven(self):
        view = _view()
        view._sustained_remaining = 0
        view._paint_count = 0
        view._gpu_timing_mode = None
        view._gpu_timing_method = None
        view._last_draw_ms = None
        view._frame_times_ms = []
        view._gpu_times_ms = []
        view._gpu_wait_ms = []
        view._gpu_draw_times_ms = []
        view._frame_records = []
        view._paint_frame = lambda: None
        return view

    def test_request_queues_back_to_back_paints(self):
        view = self._driven()
        KenformaGLViewport.request_sustained_frames(view, 3)
        assert view.sustained_frames_remaining() == 3
        assert view.updates == 1
        KenformaGLViewport.paintGL(view)
        assert view.sustained_frames_remaining() == 2
        assert view.updates == 2
        KenformaGLViewport.paintGL(view)
        KenformaGLViewport.paintGL(view)
        assert view.sustained_frames_remaining() == 0
        # The last paint does not post another one.
        assert view.updates == 3

    def test_zero_cancels(self):
        view = self._driven()
        KenformaGLViewport.request_sustained_frames(view, 4)
        KenformaGLViewport.request_sustained_frames(view, 0)
        assert view.sustained_frames_remaining() == 0

    def test_the_harness_fills_pstate_and_clocks_on_the_frame(self):
        view = self._driven()
        KenformaGLViewport.paintGL(view)
        KenformaGLViewport._record_frame_time(view, 1.5, 10.0, 9.0, 8.0)
        # paintGL already recorded one row; the explicit call is a
        # second frame with both clocks present.
        KenformaGLViewport.fill_frame_clocks(
            view, pstate=8, gr=502.0, mem=405.0)
        row = view.frame_records()[-1]
        assert row['paint_ms'] == 10.0
        assert row['draw_ms'] == 8.0
        assert row['pstate'] == 8
        assert row['gr'] == 502.0
        assert row['mem'] == 405.0
        assert view.gpu_paint_times_ms() == [10.0]
        assert view.gpu_draw_times_ms() == [8.0]

    def test_a_frame_with_no_clocks_keeps_the_slot_empty(self):
        view = self._driven()
        KenformaGLViewport.paintGL(view)
        row = view.frame_records()[0]
        assert row['pstate'] is None
        assert row['gr'] is None
        assert row['mem'] is None

    def test_filling_before_any_paint_is_an_error(self):
        view = self._driven()
        with pytest.raises(IndexError):
            KenformaGLViewport.fill_frame_clocks(view, pstate=0, gr=0, mem=0)


class TestSwaplessSustainedDrive:
    """The measurement drive calls paintGL and does not swap."""

    def _ready(self, monkeypatch):
        view = TestSustainedFramesAndClockSlot()._driven()
        view.made = 0
        view.done = 0
        view.swaps = []

        def make_current():
            view.made += 1

        def done_current():
            view.done += 1

        def swap():
            view.swaps.append('swapBuffers')

        view.makeCurrent = make_current
        view.doneCurrent = done_current
        view.swapBuffers = swap

        gl = _pyopengl()
        view.finishes = []
        monkeypatch.setattr(
            gl, 'glFinish', lambda: view.finishes.append('glFinish'))
        return view

    def test_run_sustained_never_calls_swap_buffers(self, monkeypatch):
        view = self._ready(monkeypatch)
        view._sustained_remaining = 4
        rows = KenformaGLViewport.run_sustained(view, 3, 0.0)
        assert view.swaps == []
        assert view.updates == 0
        assert view.sustained_frames_remaining() == 0
        assert view.made == 1
        assert view.done == 1
        assert len(rows) == 3
        assert len(view.finishes) == 3
        assert view.paint_count() == 3
        # The queued update()-drive was cancelled, not consumed as swaps.
        assert 'swapBuffers' not in (
            KenformaGLViewport.run_sustained.__code__.co_names)
        assert 'update' not in (
            KenformaGLViewport.run_sustained.__code__.co_names)

    def test_warmup_frames_are_dropped_from_the_timed_records(
            self, monkeypatch):
        view = self._ready(monkeypatch)
        clock = {'t': 0.0}

        def perf_counter():
            clock['t'] += 0.01
            return clock['t']

        monkeypatch.setattr(
            'kenforma.ui.gl.viewport.time.perf_counter', perf_counter)
        rows = KenformaGLViewport.run_sustained(view, 2, 0.05)
        assert len(rows) == 2
        # Warm-up entered paintGL, then reset_frame_times dropped it.
        assert view.paint_count() > 2
        assert view.swaps == []
        assert view.updates == 0

    def test_returned_rows_are_what_fill_frame_clocks_writes(
            self, monkeypatch):
        view = self._ready(monkeypatch)
        rows = KenformaGLViewport.run_sustained(view, 2, 0.0)
        for row in rows:
            assert set(row) >= {
                'paint_ms', 'draw_ms', 'pstate', 'gr', 'mem'}
        KenformaGLViewport.fill_frame_clocks(
            view, pstate=0, gr=1800.0, mem=7000.0, index=0)
        assert rows[0]['pstate'] == 0
        assert rows[0]['gr'] == 1800.0
        assert rows[0]['mem'] == 7000.0
        assert rows[1]['pstate'] is None

    def test_a_timer_query_wait_is_not_followed_by_glfinish(
            self, monkeypatch):
        view = self._ready(monkeypatch)
        view._gpu_timing_method = 'timer_query'
        KenformaGLViewport.run_sustained(view, 2, 0.0)
        assert view.finishes == []
        assert view.swaps == []

    def test_negative_n_is_rejected_before_the_context(self, monkeypatch):
        view = self._ready(monkeypatch)
        with pytest.raises(ValueError):
            KenformaGLViewport.run_sustained(view, -1, 0.0)
        assert view.made == 0
        assert view.swaps == []


class TestTimingEnvironment:
    """The harness JSON records the conditions of the run."""

    def test_the_keys_are_present_and_json_serialisable(self):
        view = _view()
        env = KenformaGLViewport.timing_environment(view)
        assert set(env) == {
            'swapInterval', 'isVisible', 'isExposed',
            'windowState', 'isActiveWindow',
            'refreshRate', 'screen',
            'glRenderer', 'glVendor', 'glVersion'}
        json.dumps(env)
        assert env['swapInterval'] is None
        assert env['isExposed'] is None
        assert env['windowState'] is None
        assert env['isActiveWindow'] is None
        assert env['screen'] is None
        assert env['glRenderer'] == ''
        assert env['glVendor'] == ''
        assert env['glVersion'] == ''

    def test_it_reads_the_format_the_handle_and_the_screen(self):
        view = _view()

        class _Format:
            def swapInterval(self):
                return 0

        class _Handle:
            def isExposed(self):
                return True

        class _Screen:
            def refreshRate(self):
                return 144.0

            def name(self):
                return 'DP-1'

        view.format = lambda: _Format()
        view.isVisible = lambda: False
        view.windowHandle = lambda: _Handle()
        view.windowState = lambda: 2
        view.isActiveWindow = lambda: True
        view.screen = lambda: _Screen()
        env = KenformaGLViewport.timing_environment(view)
        assert env == {
            'swapInterval': 0,
            'isVisible': False,
            'isExposed': True,
            'windowState': 2,
            'isActiveWindow': True,
            'refreshRate': 144.0,
            'screen': 'DP-1',
            'glRenderer': '',
            'glVendor': '',
            'glVersion': '',
        }
        json.dumps(env)

    def test_a_missing_window_handle_leaves_exposure_empty(self):
        view = _view()
        view.format = lambda: None
        view.isVisible = lambda: True
        view.windowHandle = lambda: None
        view.screen = lambda: None
        env = KenformaGLViewport.timing_environment(view)
        assert env['isVisible'] is True
        assert env['isExposed'] is None
        assert env['swapInterval'] is None
        assert env['refreshRate'] is None
        json.dumps(env)


class TestDefaultsStayTheShippingImage:

    def test_the_shipping_shader_and_mask_are_unchanged(self, monkeypatch):
        assert 'uniform int uShadeMask;' in _FRAG_TEMPLATE
        assert 'uDebugMode == 3' not in _FRAG_TEMPLATE
        view = TestSwaplessSustainedDrive()._ready(monkeypatch)
        assert view.shade_mask() == SHADE_ALL
        KenformaGLViewport.run_sustained(view, 1, 0.0)
        assert view.shade_mask() == SHADE_ALL
        assert view._rebuilds == 0
        assert view.shader_build_count() == 0

    def test_the_update_path_is_documented_as_swap_paced(self):
        text = KenformaGLViewport.request_sustained_frames.__doc__
        assert 'swap-paced' in text
        assert 'swapInterval' in text
        assert 'run_sustained' in text
        sustained = KenformaGLViewport.run_sustained.__doc__
        assert 'swap-paced' in sustained
        assert 'swapInterval' in sustained
        env = KenformaGLViewport.timing_environment.__doc__
        assert 'swap-paced' in env
        assert 'swapInterval' in env
        assert 'windowState' in env
        assert 'isActiveWindow' in env


class TestTimerQueriesDoNotBlockPaint:
    """paintGL polls GL_QUERY_RESULT_AVAILABLE and does not stall."""

    def _timed(self, monkeypatch):
        import ctypes

        import kenforma.ui.gl.viewport as vp
        _pyopengl()

        view = TestSustainedFramesAndClockSlot()._driven()
        view._gpu_timing_mode = 'timer_query'
        view._gpu_timing_method = None
        view._gpu_fallback_reason = None
        view._gpu_query = None
        view._gpu_draw_query = None
        view._draw_query_pending = False
        view._gpu_pending = []
        view._gpu_open_slot = None
        view._gpu_results_late = 0
        view._gpu_results_dropped = 0
        view._gpu_free_elapsed = []
        view._gpu_free_draw = []
        view._record_gpu_fallback = (
            KenformaGLViewport._record_gpu_fallback.__get__(view))

        created = []
        issued = {}
        values = {}
        frame = {'n': -1}
        blocking = []

        def gen(n):
            start = len(created) + 1
            ids = list(range(start, start + n))
            created.extend(ids)
            return ids

        def begin(target, query):
            q = int(query)
            # 10 ms, 20 ms, 30 ms on paints 0, 1, 2. The id may be
            # reused once the previous result has been read.
            values[q] = (frame['n'] + 1) * 10_000_000

        def end(target):
            issued[view._gpu_query] = frame['n']

        stamp_calls = []

        def counter(query, target):
            q = int(query)
            issued[q] = frame['n']
            stamp_calls.append(q)
            # Odd calls are the start timestamp, even calls the end.
            # 4 ms, 8 ms, 12 ms on paints 0, 1, 2.
            if len(stamp_calls) % 2 == 1:
                values[q] = 1_000_000_000
            else:
                values[q] = 1_000_000_000 + (frame['n'] + 1) * 4_000_000

        def read(query, pname, ptr):
            q = int(query)
            ready = issued.get(q, 10**9) < frame['n']
            if int(pname) == int(vp.GL_QUERY_RESULT_AVAILABLE):
                val = 1 if ready else 0
            elif int(pname) == int(vp.GL_QUERY_RESULT):
                if not ready:
                    blocking.append(q)
                    raise AssertionError(
                        f'GL_QUERY_RESULT read while query {q} is not available')
                val = values[q]
            else:
                raise AssertionError(f'unexpected pname {pname}')
            ctypes.cast(
                ptr, ctypes.POINTER(ctypes.c_uint64)).contents.value = val

        def paint_frame():
            KenformaGLViewport._begin_draw_timing(view)
            KenformaGLViewport._end_draw_timing(view)

        view._paint_frame = paint_frame
        monkeypatch.setattr(vp, 'glGenQueries', gen)
        monkeypatch.setattr(vp, 'glBeginQuery', begin)
        monkeypatch.setattr(vp, 'glEndQuery', end)
        monkeypatch.setattr(vp, 'glQueryCounter', counter)
        monkeypatch.setattr(vp, 'glGetQueryObjectui64v', read)
        monkeypatch.setattr(vp, '_TIMER_QUERY_AVAILABLE', True)
        monkeypatch.setattr(vp, '_TIMESTAMP_QUERY_AVAILABLE', True)
        monkeypatch.setattr(vp, 'GL_TIMESTAMP', 0x8E28)

        def paint():
            frame['n'] += 1
            KenformaGLViewport.paintGL(view)

        def release_all():
            # The finish collection's glFinish makes every issued
            # result ready, then the blocking read is allowed to run.
            for q in list(issued):
                issued[q] = -1

        view._paint_one = paint
        view._release_queries = release_all
        view._blocking_reads = blocking
        return view

    def test_results_arrive_one_frame_late_and_in_order(self, monkeypatch):
        view = self._timed(monkeypatch)
        view._paint_one()
        assert view._blocking_reads == []
        assert view.frame_records()[0]['paint_ms'] is None
        assert view.frame_records()[0]['draw_ms'] is None
        assert view.gpu_query_accounting()['dropped'] == 0

        view._paint_one()
        assert view._blocking_reads == []
        rows = view.frame_records()
        assert rows[0]['paint_ms'] == pytest.approx(10.0)
        assert rows[0]['draw_ms'] == pytest.approx(4.0)
        assert rows[1]['paint_ms'] is None
        assert rows[1]['draw_ms'] is None

        view._paint_one()
        assert view._blocking_reads == []
        rows = view.frame_records()
        assert rows[0]['paint_ms'] == pytest.approx(10.0)
        assert rows[1]['paint_ms'] == pytest.approx(20.0)
        assert rows[2]['paint_ms'] is None
        assert rows[0]['draw_ms'] == pytest.approx(4.0)
        assert rows[1]['draw_ms'] == pytest.approx(8.0)
        assert rows[2]['draw_ms'] is None
        assert view.gpu_query_accounting()['late'] >= 1
        assert view.gpu_query_accounting()['dropped'] == 0

        import OpenGL.GL as gl
        monkeypatch.setattr(gl, 'glFinish', view._release_queries)
        KenformaGLViewport.finish_gpu_queries(view)
        rows = view.frame_records()
        assert [row['paint_ms'] for row in rows] == pytest.approx(
            [10.0, 20.0, 30.0])
        assert [row['draw_ms'] for row in rows] == pytest.approx(
            [4.0, 8.0, 12.0])
        assert view._blocking_reads == []
        assert view.gpu_query_accounting()['dropped'] == 0


class TestSwapIntervalZeroIsRequested:

    def test_the_measurement_path_asks_for_swap_interval_zero(self, monkeypatch):
        import sys
        import types

        installed = {}

        class _Format:
            def __init__(self):
                self._interval = -1
                self._major = 2

            def majorVersion(self):
                return self._major

            def setVersion(self, major, minor):
                self._major = major

            def setProfile(self, profile):
                self._profile = profile

            def setSamples(self, samples):
                self._samples = samples

            def setSwapInterval(self, interval):
                self._interval = int(interval)

            def swapInterval(self):
                return self._interval

            def samples(self):
                return getattr(self, '_samples', 0)

        class _QSurfaceFormat(_Format):
            class OpenGLContextProfile:
                CoreProfile = 1

            @staticmethod
            def defaultFormat():
                current = _Format()
                current._major = 3
                current._interval = 1
                return current

            @staticmethod
            def setDefaultFormat(fmt):
                installed['default'] = fmt

        qtgui = types.ModuleType('PyQt6.QtGui')
        qtgui.QSurfaceFormat = _QSurfaceFormat
        monkeypatch.setitem(sys.modules, 'PyQt6.QtGui', qtgui)

        monkeypatch.setattr(
            KenformaGLViewport, '_measurement_swap_interval', None)
        view = _view()
        view.context = lambda: None
        view.setFormat = lambda fmt: installed.setdefault('widget', fmt)
        assert KenformaGLViewport.request_measurement_swap_interval(view) == 0
        assert installed['default'].swapInterval() == 0
        assert installed['widget'].swapInterval() == 0

        # A context that already exists cannot be reformatted. The
        # default format is still asked for 0; the widget format is not
        # replaced. timing_environment reports the effective interval.
        class _Ctx:
            def isValid(self):
                return True

            def format(self):
                live = _Format()
                live._interval = 1
                return live

        view.context = lambda: _Ctx()
        installed.clear()
        KenformaGLViewport.request_measurement_swap_interval(view)
        assert installed['default'].swapInterval() == 0
        assert 'widget' not in installed
        assert KenformaGLViewport.timing_environment(view)['swapInterval'] == 1


class TestRunaheadThrottle:
    """The CPU may sit two frames ahead, and no further."""

    def test_the_oldest_slot_is_read_and_wall_time_includes_the_finish(
            self, monkeypatch):
        import ctypes

        import kenforma.ui.gl.viewport as vp
        _pyopengl()

        view = TestSustainedFramesAndClockSlot()._driven()
        view._gpu_timing_mode = 'timer_query'
        view._gpu_timing_method = None
        view._gpu_fallback_reason = None
        view._gpu_query = None
        view._gpu_pending = []
        view._gpu_open_slot = None
        view._gpu_results_late = 0
        view._gpu_results_dropped = 0
        view._gpu_free_elapsed = []
        view._gpu_free_draw = []
        view._record_gpu_fallback = (
            KenformaGLViewport._record_gpu_fallback.__get__(view))
        view.makeCurrent = lambda: None
        view.doneCurrent = lambda: None
        view.swapBuffers = lambda: (_ for _ in ()).throw(
            AssertionError('swap'))

        created = []
        clock = {'t': 0.0}
        phase = {'finish': False}
        before_finish = []

        def gen(n):
            start = len(created) + 1
            ids = list(range(start, start + n))
            created.extend(ids)
            return ids

        def read(query, pname, ptr):
            if int(pname) == int(vp.GL_QUERY_RESULT_AVAILABLE):
                val = 0
            elif int(pname) == int(vp.GL_QUERY_RESULT):
                if not phase['finish']:
                    before_finish.append(int(query))
                clock['t'] += 0.05
                val = 10_000_000
            else:
                raise AssertionError(pname)
            ctypes.cast(
                ptr, ctypes.POINTER(ctypes.c_uint64)).contents.value = val

        def perf():
            return clock['t']

        depths = []

        def paint():
            depths.append(len(view._gpu_pending))
            KenformaGLViewport.paintGL(view)

        view.paintGL = paint
        monkeypatch.setattr(vp, 'glGenQueries', gen)
        monkeypatch.setattr(vp, 'glBeginQuery', lambda *a: None)
        monkeypatch.setattr(vp, 'glEndQuery', lambda *a: None)
        monkeypatch.setattr(vp, 'glGetQueryObjectui64v', read)
        monkeypatch.setattr(vp, '_TIMER_QUERY_AVAILABLE', True)
        monkeypatch.setattr(
            'kenforma.ui.gl.viewport.time.perf_counter', perf)

        import OpenGL.GL as gl

        def finish():
            phase['finish'] = True

        monkeypatch.setattr(gl, 'glFinish', finish)

        rows = KenformaGLViewport.run_sustained(view, 4, 0.0)
        # Before each paint the queue is 0, 1, 2, then the throttle
        # has already taken the oldest, so the fourth paint still sees 2.
        assert depths == [0, 1, 2, 2]
        assert before_finish == [1]
        assert [row['throttle_ms'] for row in rows] == pytest.approx(
            [0.0, 0.0, 0.0, 50.0])
        assert rows.wall_ms_per_frame == pytest.approx(50.0)
        assert view.wall_ms_per_frame() == pytest.approx(50.0)
        assert view.gpu_query_accounting()['dropped'] == 0
        assert 'results, not frames' in (
            KenformaGLViewport.gpu_query_accounting.__doc__)


class TestWarmupAccountingResets:

    def test_reset_zeros_the_counters_and_a_suppressed_slot_is_not_late(
            self, monkeypatch):
        import ctypes

        import kenforma.ui.gl.viewport as vp
        _pyopengl()

        view = TestSustainedFramesAndClockSlot()._driven()
        view._gpu_results_late = 7
        view._gpu_results_dropped = 3
        view._gpu_free_elapsed = []
        view._gpu_free_draw = []
        view._gpu_pending = [{
            'query': 1,
            'draw': None,
            'record': {'paint_ms': None},
            'issued_paint': 1,
            'elapsed_read': False,
            'draw_read': False,
            'elapsed_ms': None,
            'draw_ms': None,
            'suppress': False,
        }]
        KenformaGLViewport.reset_frame_times(view)
        assert view.gpu_query_accounting() == {'late': 0, 'dropped': 0}
        assert view._frame_records == []
        assert view._gpu_pending[0]['suppress'] is True

        def read(query, pname, ptr):
            ctypes.cast(
                ptr, ctypes.POINTER(ctypes.c_uint64)).contents.value = (
                    5_000_000)
        monkeypatch.setattr(vp, 'glGetQueryObjectui64v', read)
        done = KenformaGLViewport._consume_slot(
            view, view._gpu_pending[0], True, None)
        assert done is True
        assert view.gpu_query_accounting()['late'] == 0
        assert view._gpu_times_ms == []


class TestDroppedFramesDoNotLeakQueries:

    def test_no_open_slot_allocates_nothing(self, monkeypatch):
        import ctypes

        import kenforma.ui.gl.viewport as vp
        _pyopengl()

        view = TestSustainedFramesAndClockSlot()._driven()
        view._gpu_timing_mode = 'timer_query'
        view._gpu_timing_method = None
        view._gpu_fallback_reason = None
        view._gpu_query = None
        view._gpu_open_slot = None
        view._gpu_results_late = 0
        view._gpu_results_dropped = 0
        view._gpu_free_elapsed = []
        view._gpu_free_draw = [(50, 51)]
        view._draw_query_pending = False
        view._record_gpu_fallback = (
            KenformaGLViewport._record_gpu_fallback.__get__(view))
        view._gpu_pending = [
            {'query': i, 'elapsed_read': False, 'draw': None,
             'suppress': False}
            for i in range(KenformaGLViewport._GPU_QUERY_INFLIGHT)]

        created = []

        def gen(n):
            start = len(created) + 1
            ids = list(range(start, start + n))
            created.extend(ids)
            return ids

        def read(query, pname, ptr):
            ctypes.cast(
                ptr, ctypes.POINTER(ctypes.c_uint64)).contents.value = 0

        monkeypatch.setattr(vp, 'glGenQueries', gen)
        monkeypatch.setattr(vp, 'glBeginQuery', lambda *a: None)
        monkeypatch.setattr(vp, 'glGetQueryObjectui64v', read)
        monkeypatch.setattr(vp, '_TIMER_QUERY_AVAILABLE', True)
        monkeypatch.setattr(vp, '_TIMESTAMP_QUERY_AVAILABLE', True)
        monkeypatch.setattr(vp, 'GL_TIMESTAMP', 0x8E28)

        for _ in range(30):
            assert KenformaGLViewport._begin_gpu_timing(view) is None
            KenformaGLViewport._begin_draw_timing(view)
        assert created == []
        assert view._gpu_free_draw == [(50, 51)]
        assert view.gpu_query_accounting()['dropped'] == 30

    def test_a_failed_end_counter_returns_the_pair(self, monkeypatch):
        import kenforma.ui.gl.viewport as vp
        _pyopengl()

        view = TestSustainedFramesAndClockSlot()._driven()
        view._gpu_timing_mode = 'timer_query'
        view._gpu_free_draw = []
        view._gpu_free_elapsed = []
        view._draw_query_pending = True
        pair = (7, 8)
        view._gpu_draw_query = pair
        view._gpu_open_slot = {
            'query': 1, 'draw': pair, 'elapsed_read': False,
            'draw_read': False,
        }

        def boom(*_a):
            raise RuntimeError('end counter failed')

        monkeypatch.setattr(vp, 'glQueryCounter', boom)
        KenformaGLViewport._end_draw_timing(view)
        assert view._gpu_open_slot['draw'] is None
        assert view._gpu_free_draw == [pair]
        # The next frame reuses it. Nothing new is allocated.
        created = []
        monkeypatch.setattr(
            vp, 'glGenQueries',
            lambda n: created.append(n) or list(range(n)))
        monkeypatch.setattr(vp, 'glQueryCounter', lambda *a: None)
        monkeypatch.setattr(vp, '_TIMESTAMP_QUERY_AVAILABLE', True)
        monkeypatch.setattr(vp, 'GL_TIMESTAMP', 0x8E28)
        KenformaGLViewport._begin_draw_timing(view)
        assert created == []
        assert view._gpu_open_slot['draw'] == pair


class TestTransparentPixelFraction:
    """Debug mode 4 counts pixels that enter the transparent layer.

    Not a leaf pass. The shipping shader does not contain it. The
    count itself is a framebuffer interpretation and needs no GL.
    """

    def test_selecting_it_compiles_mode_4_and_nothing_else_does(self):
        view = _view()
        KenformaGLViewport.set_shade_mask(view, transparent=False)
        assert view._rebuilds == 0
        KenformaGLViewport.set_transparent_fraction_debug(view, True)
        assert view._rebuilds == 1
        assert view.transparent_fraction_debug() is True
        KenformaGLViewport.set_transparent_fraction_debug(view, True)
        assert view._rebuilds == 1
        KenformaGLViewport.set_leaf_pass_debug(view, True)
        assert view._rebuilds == 2
        KenformaGLViewport.set_transparent_fraction_debug(view, False)
        assert view._rebuilds == 3
        assert view.transparent_fraction_debug() is False

    def test_the_instrumented_shader_writes_red_for_a_transparent_front(self):
        src = instrument_transparent_fraction(_FRAG_TEMPLATE, True)
        assert '/*TRANSPARENT_FRACTION*/' not in src
        assert 'uDebugMode == 4' in src
        assert 'alpha1 < kTransparentAlpha' in src
        # Misses return before this branch, as background. Hits write
        # alpha 1 so an unwritten pixel is still detectable.
        assert 'fragColor = vec4(alpha1 < kTransparentAlpha && _frontIsCap == 0 ? 1.0 : 0.0, 1.0, 0.0, 1.0);' in src

    def test_mode_4_is_the_fraction_capture_flag(self):
        view = _view()
        view._debug_steps = False
        view._debug_leaf_passes = False
        view._debug_leaves = False
        view._debug_transparent_fraction = True
        assert KenformaGLViewport._debug_mode_value(view) == 4
        view._debug_transparent_fraction = False
        assert KenformaGLViewport._debug_mode_value(view) == 0

    def test_mode_4_and_mode_5_map_to_distinct_shader_branches(self):
        """#2596 owns mode 4. #2585 owns mode 5. Neither number moves."""
        view = _view()
        view._debug_steps = False
        view._debug_leaf_passes = False
        view._debug_leaves = False
        view._debug_node_visits = False
        view._debug_transparent_fraction = True
        mode4 = KenformaGLViewport._debug_mode_value(view)
        view._debug_transparent_fraction = False
        view._debug_node_visits = True
        mode5 = KenformaGLViewport._debug_mode_value(view)
        assert mode4 == 4
        assert mode5 == 5
        assert mode4 != mode5

        fraction = instrument_transparent_fraction(_FRAG_TEMPLATE, True)
        assert 'uDebugMode == 4' in fraction
        assert 'alpha1 < kTransparentAlpha' in fraction
        assert 'uDebugMode == 4' not in _FRAG_TEMPLATE
        mode5_branch = _FRAG_TEMPLATE[
            _FRAG_TEMPLATE.index('uDebugMode == 5'):]
        mode5_branch = mode5_branch[:mode5_branch.index('return;')]
        assert '_nodeVisits' in mode5_branch

    def test_the_capture_is_one_readback_and_puts_the_shader_back(self):
        src = inspect.getsource(
            KenformaGLViewport.capture_transparent_pixel_fraction)
        assert '_capture_debug_frame' in src
        assert 'set_transparent_fraction_debug' in src
        assert 'transparent_pixel_fraction' in src
        assert '_debug_transparent_fraction' in src

    def test_red_255_is_a_transparent_pixel_and_the_background_is_not(self):
        import numpy as np

        from kenforma.gpu.transparent_fraction import transparent_pixel_fraction

        rgba = np.zeros((2, 2, 4), dtype=np.uint8)
        rgba[..., 3] = 255
        rgba[0, 0, 0] = 255          # transparent front hit
        rgba[0, 1, 0] = 0            # opaque front hit
        rgba[1, 0, 0] = 30           # background red, not a hit
        rgba[1, 1, 0] = 254          # one short of the flag
        got = transparent_pixel_fraction(rgba)
        assert got.pixels == 4
        assert got.transparent == 1
        assert got.fraction == 0.25

    def test_the_measurement_script_matches_the_laptop_recipe(self):
        """Lead's command line. Swap interval before the window is
        shown, then the five masks, then the two headless captures.
        """
        from pathlib import Path
        text = (
            Path(__file__).resolve().parents[1]
            / 'scripts' / 'measure_transparent_layer.py').read_text(encoding='utf-8')
        assert text.index('request_measurement_swap_interval') < text.index(
            '.show()')
        assert 'run_sustained' in text
        assert 'warmup_s' in text
        assert '240' in text
        assert '1280' in text
        assert '720' in text
        assert 'micro_turbojet' in text
        for name in (
                'transparent-off', 'shadow-off', 'AO-off', 'all-off'):
            assert name in text
        assert text.index('run_sustained') < text.index(
            'capture_leaf_pass_totals')
        assert text.index('capture_leaf_pass_totals') < text.index(
            'capture_transparent_pixel_fraction')
        assert 'Lead to fill' in text
