"""Host tests for tools/gpu_orbit_sweep.py.

No GL context. No castle_dice_tower load. The paint path is
laptop-only; these tests pin the matrix, the boolean prefix
truncation, and the QA command.
"""

from __future__ import annotations

import importlib.util
import re
from pathlib import Path

from kenforma.ui.gl.large_scene import scaled_target_size
from kenforma.ui.gl.shaders import SHADE_AO, SHADE_SHADOW, SHADE_TRANSPARENT

SCRIPT = Path(__file__).resolve().parents[1] / 'tools' / 'gpu_orbit_sweep.py'


def _load():
    spec = importlib.util.spec_from_file_location('gpu_orbit_sweep', SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


sweep = _load()


def _glsl(n_subtract: int, *, prefix: str = '') -> str:
    lines = [
        'float sdf_scene(vec3 p) {',
        '    float d = sdf_box(p, vec3(1.0));',
    ]
    for i in range(int(n_subtract)):
        lines.append(f'    float d{i} = sdf_sphere(p - vec3({i}.0), 0.2);')
        lines.append(f'    float m{i} = sdf_subtract(d, d{i});')
        lines.append(f'    d = m{i};')
    lines.append('    return d;')
    lines.append('}')
    body = '\n'.join(lines)
    if prefix:
        body = prefix + body
    return body


def _tree_glsl() -> str:
    """Two parallel unions joined at the root. Prefix-cut can go dead."""
    return '\n'.join([
        'float sdf_scene(vec3 p) {',
        '    float a = sdf_box(p, vec3(1.0));',
        '    float b = sdf_sphere(p, 0.5);',
        '    float left = sdf_union(a, b);',
        '    float c = sdf_box(p - vec3(2.0, 0.0, 0.0), vec3(1.0));',
        '    float d = sdf_sphere(p - vec3(3.0, 0.0, 0.0), 0.5);',
        '    float right = sdf_union(c, d);',
        '    float e = sdf_cylinder(p, vec2(0.2, 1.0));',
        '    float cut = sdf_subtract(right, e);',
        '    float root = sdf_union(left, cut);',
        '    return root;',
        '}',
    ])


class TestLaptopCommand:
    def test_argv_matches_the_doc_baseline(self):
        assert sweep.laptop_sweep_argv() == [
            '--paint',
            '--width', '1854',
            '--height', '1131',
            '--timing', 'timer_query',
            '--shadows', 'off',
            '--ao', 'off',
        ]

    def test_command_unsets_qpa_and_names_the_script(self):
        cmd = sweep.laptop_sweep_command()
        assert 'env -u QT_QPA_PLATFORM' in cmd
        assert 'tools/gpu_orbit_sweep.py' in cmd
        assert '--timing timer_query' in cmd
        assert '--shadows off' in cmd
        assert '--ao off' in cmd
        assert '--paint' in cmd


class TestScaleAndPixels:
    def test_default_scales_are_the_brief(self):
        assert sweep.RENDER_SCALES == (1.0, 0.75, 0.6, 0.5, 0.25)

    def test_pixels_follow_scaled_target_size(self):
        for scale in sweep.RENDER_SCALES:
            w, h = scaled_target_size(1854, 1131, scale)
            assert sweep.pixels_after_scale(1854, 1131, scale) == w * h

    def test_full_scale_is_the_window(self):
        assert sweep.pixels_after_scale(1854, 1131, 1.0) == 1854 * 1131


class TestBooleanTruncation:
    def test_full_fraction_is_a_no_op(self):
        glsl = _glsl(8)
        out, kept, original = sweep.truncate_sdf_booleans(glsl, 1.0)
        assert original == 8
        assert kept == 8
        assert out == glsl

    def test_half_keeps_a_prefix(self):
        glsl = _glsl(8)
        out, kept, original = sweep.truncate_sdf_booleans(glsl, 0.5)
        assert original == 8
        assert kept == 4
        assert 'sdf_subtract' in out
        assert out.count('sdf_subtract(') == 4
        assert 'return m3;' in out

    def test_quarter_keeps_two_of_eight(self):
        glsl = _glsl(8)
        _out, kept, original = sweep.truncate_sdf_booleans(glsl, 0.25)
        assert original == 8
        assert kept == 2

    def test_truncated_body_still_has_a_return(self):
        glsl = _glsl(4)
        out, kept, _original = sweep.truncate_sdf_booleans(glsl, 0.5)
        assert kept == 2
        assert 'return' in out
        assert out.strip().endswith('}')

    def test_later_result_vars_are_not_referenced(self):
        glsl = _glsl(6)
        out, kept, _original = sweep.truncate_sdf_booleans(glsl, 0.5)
        assert kept == 3
        assert 'm5' not in out
        assert 'd5' not in out
        assert 'm2' in out

    def test_count_matches_dense_paint_gate(self):
        glsl = (
            'd = sdf_subtract(d, a);\n'
            'd = sdf_union(d, b);\n'
            'd = sdf_intersect(d, c);\n'
            'd = sdf_smooth_union(d, e, 0.1);\n'
            'd = sdf_intersect_sharp(d, f);\n'
        )
        assert sweep.count_sdf_booleans(glsl) == 4

    def test_parallel_branch_is_dead_stripped_and_live_count_is_honest(self):
        glsl = _tree_glsl()
        live_full, textual, ret = sweep.count_live_sdf_booleans(glsl)
        assert textual == 4
        assert live_full == 4
        assert ret == 'root'
        report = sweep.truncate_sdf_boolean_report(glsl, 0.5)
        # First two live-to-root bools are left and right. Returning
        # right drops left: that union does not feed the result.
        assert report['bools_prefix'] == 2
        assert report['live_bools'] == 1
        assert 'sdf_union(a, b)' not in report['glsl']
        assert 'sdf_union(c, d)' in report['glsl']
        assert 'return right;' in report['glsl']
        live_out, textual_out, _ret = sweep.count_live_sdf_booleans(
            report['glsl'])
        assert live_out == textual_out == report['live_bools']
        assert live_out == 1

    def test_every_emitted_boolean_reaches_return(self):
        glsl = _tree_glsl()
        report = sweep.truncate_sdf_boolean_report(glsl, 0.25)
        live, textual, _ret = sweep.count_live_sdf_booleans(report['glsl'])
        assert live == textual
        assert live == report['live_bools']
        assert live >= 1


class TestMatrix:
    def test_castle_is_five_by_three(self):
        cells = sweep.planned_cells(scenes=('castle',))
        assert len(cells) == 15
        scales = {c['render_scale'] for c in cells}
        fracs = {c['boolean_fraction'] for c in cells}
        assert scales == set(sweep.RENDER_SCALES)
        assert fracs == set(sweep.BOOLEAN_FRACTIONS)
        assert all(c['boolean_feasible'] for c in cells)

    def test_one_m_drops_the_boolean_axis(self):
        cells = sweep.planned_cells(scenes=('1m',))
        assert len(cells) == 5
        assert {c['render_scale'] for c in cells} == set(sweep.RENDER_SCALES)
        assert all(c['boolean_fraction'] is None for c in cells)
        assert all(c['boolean_feasible'] is False for c in cells)

    def test_both_scenes_are_twenty_cells(self):
        cells = sweep.planned_cells()
        assert len(cells) == 20

    def test_one_m_assembly_is_built_once_in_paint(self):
        import inspect
        src = inspect.getsource(sweep.run_paint)
        before, after = src.split('for cell in planned_cells')
        assert before.count('_synthetic_assembly(') == 1
        assert after.count('_synthetic_assembly(') == 0

    def test_product_is_none_when_bools_are_na(self):
        assert sweep.pixel_boolean_product(100, None) is None
        assert sweep.pixel_boolean_product(100, 4) == 400


class TestShadeAndSteps:
    def test_off_clears_shadow_and_ao(self):
        mask = sweep.shade_mask_bits(False, False)
        assert mask & SHADE_SHADOW == 0
        assert mask & SHADE_AO == 0
        assert mask & SHADE_TRANSPARENT

    def test_on_sets_both_effect_bits(self):
        mask = sweep.shade_mask_bits(True, True)
        assert mask & SHADE_SHADOW
        assert mask & SHADE_AO

    def test_raymarch_cap_matches_the_shader(self):
        from kenforma.gpu.step_histogram import MAX_STEPS
        from kenforma.ui.gl import shaders
        assert sweep.RAYMARCH_MAX_STEPS == 256
        assert sweep.RAYMARCH_MAX_STEPS == MAX_STEPS
        assert 'const int   MAX_STEPS = 256;' in shaders._FRAG_TEMPLATE


class TestHostOnlyDoesNotOpenGl:
    def test_importing_the_script_does_not_need_qt(self):
        src = SCRIPT.read_text(encoding='utf-8')
        assert 'QApplication' in src
        # Construction is inside _qt_app / run_paint, not import.
        assert 'QApplication([' not in src.split('def _qt_app')[0]


def test_script_is_executable_help():
    import subprocess
    import sys
    proc = subprocess.run(
        [sys.executable, str(SCRIPT), '--help'],
        capture_output=True, text=True, timeout=30,
    )
    assert proc.returncode == 0, proc.stderr
    assert '--paint' in proc.stdout
    assert 'timer_query' in proc.stdout


class TestVsyncOff:
    def test_apply_novsync_sets_the_driver_flag(self):
        env = {}
        rec = sweep.apply_novsync(env)
        assert env['__GL_SYNC_TO_VBLANK'] == '0'
        assert rec['vsync'] is False
        assert rec['requested_swap_interval'] == 0
        assert rec['__GL_SYNC_TO_VBLANK'] == '0'

    def test_existing_paint_flags_are_unchanged(self):
        argv = sweep.laptop_sweep_argv()
        assert argv == [
            '--paint',
            '--width', '1854',
            '--height', '1131',
            '--timing', 'timer_query',
            '--shadows', 'off',
            '--ao', 'off',
        ]


class TestPercentiles:
    def test_nearest_rank_matches_the_viewport_formula(self):
        times = [float(i) for i in range(1, 21)]
        stats = sweep.summarise_times(times)
        n = 20
        assert stats['n'] == n
        assert stats['median'] == times[int(round(0.50 * (n - 1)))]
        assert stats['p95'] == times[int(round(0.95 * (n - 1)))]
        assert sweep.PERCENTILE_METHOD == 'nearest-rank'

    def test_p95_is_not_meaningful_under_twenty_frames(self):
        assert sweep.P95_MIN_FRAMES == 20
        assert sweep.p95_is_meaningful(20) is True
        assert sweep.p95_is_meaningful(19) is False
        assert sweep.p95_is_meaningful(3) is False
        assert sweep.p95_is_meaningful(None) is False


class TestWarmupDrainAndGpuLimitedFps:
    def test_warmup_queries_are_drained_before_the_timed_window(self):
        events = []

        class FakeCam:
            def orbit(self, *_args):
                events.append('orbit')

        class FakeView:
            def __init__(self):
                self._paints = 0
                self._times = []
                self._drained = False
                self._camera = FakeCam()
                self._dense_paint_interacting = False

            def paint_count(self):
                return self._paints

            def update(self):
                self._paints += 1
                self._times.append(999.0 if not self._drained else 10.0)
                events.append('paint')

            def enable_gpu_timing(self, mode):
                events.append(('enable', mode))

            def disable_gpu_timing(self):
                events.append('disable')

            def gpu_timing_method(self):
                return 'timer_query'

            def _poll_ready_queries(self, block=False):
                events.append(('drain', block))
                self._drained = True

            def reset_frame_times(self):
                events.append('reset')
                self._times.clear()

            def gpu_frame_time_stats(self):
                return sweep.summarise_times(self._times)

        view = FakeView()
        app = type('App', (), {'processEvents': staticmethod(lambda: None)})()
        row = sweep._orbit_gpu_median(
            view, app, frames=20, warmup=2,
            timing='timer_query', drive='update',
        )
        assert ('drain', True) in events
        assert events.index(('drain', True)) < events.index('reset')
        assert row['orbit_gpu_n'] == 20
        assert row['orbit_gpu_ms'] == 10.0
        assert row['orbit_gpu_p95_ms'] == 10.0
        assert row['orbit_gpu_p95_meaningful'] is True
        assert row['orbit_fps_gpu_limited'] == 100.0
        assert row['orbit_fps'] == 100.0
        assert row['percentile_method'] == 'nearest-rank'
        assert row['warmup_queries_drained'] == 'poll_block'

    def test_smoke_p95_is_flagged_not_meaningful(self):
        class FakeCam:
            def orbit(self, *_args):
                return None

        class FakeView:
            def __init__(self):
                self._paints = 0
                self._times = []
                self._camera = FakeCam()
                self._dense_paint_interacting = False

            def paint_count(self):
                return self._paints

            def update(self):
                self._paints += 1
                self._times.append(10.0)

            def enable_gpu_timing(self, _mode):
                return None

            def disable_gpu_timing(self):
                return None

            def gpu_timing_method(self):
                return 'timer_query'

            def _poll_ready_queries(self, block=False):
                return None

            def reset_frame_times(self):
                self._times.clear()

            def gpu_frame_time_stats(self):
                return sweep.summarise_times(self._times)

        view = FakeView()
        app = type('App', (), {'processEvents': staticmethod(lambda: None)})()
        row = sweep._orbit_gpu_median(
            view, app, frames=3, warmup=1,
            timing='timer_query', drive='update',
        )
        assert row['orbit_gpu_n'] == 3
        assert row['orbit_gpu_p95_meaningful'] is False
        assert row['orbit_gpu_p95_ms'] is None
        assert row['orbit_fps_kind'] == 'gpu-limited'
        assert row['orbit_fps_gpu_limited'] == 100.0


def _poly_glsl() -> str:
    """Castle-shaped helpers: local ``d`` / ``s`` plus a numbered seed."""
    return '\n'.join([
        'float _poly1(vec2 q) {',
        '    float d = dot(q - vec2(0.0,0.0), q - vec2(0.0,0.0));',
        '    float s = 1.0;',
        '    _sdPolygonEdge(q, vec2(0.0,0.0), vec2(1.0,0.0), d, s);',
        '    return s * sqrt(d);',
        '}',
        'float sdf_scene(vec3 p) {',
        '    float d1 = _poly1(p.xy);',
        '    float d2 = sdf_sphere(p, 0.2);',
        '    float m0 = sdf_subtract(d1, d2);',
        '    float d131 = sdf_sphere(p - vec3(1.0, 0.0, 0.0), 0.1);',
        '    float m1 = sdf_subtract(m0, d131);',
        '    return m1;',
        '}',
    ])


class TestDefUseClosure:
    def test_helper_locals_stay_with_the_calls_that_read_them(self):
        report = sweep.truncate_sdf_boolean_report(_poly_glsl(), 0.5)
        body = report['glsl']
        assert 'float d =' in body
        assert 'float s = 1.0;' in body
        assert '_sdPolygonEdge' in body
        assert 'return s * sqrt(d);' in body
        assert 'return m0;' in body
        assert 'd131' not in body
        assert report['compile_ok'] is True
        assert sweep.undeclared_glsl_idents(body) == []

    def test_helper_return_is_not_rewritten_to_the_scene_var(self):
        report = sweep.truncate_sdf_boolean_report(_poly_glsl(), 0.25)
        helper = report['glsl'].split('float sdf_scene')[0]
        assert 'return m0;' not in helper
        assert 'return d131;' not in helper
        assert 'return s * sqrt(d);' in helper

    def test_scientific_notation_is_not_an_ident(self):
        glsl = '\n'.join([
            'float sdf_scene(vec3 p) {',
            '    float d = sdf_box(p, vec3(1.000000000e-03));',
            '    return d;',
            '}',
        ])
        assert sweep.undeclared_glsl_idents(glsl) == []

    def test_open_helper_is_reported_as_a_compile_error(self):

        open_helper = '\n'.join([
            'float _poly1(vec2 q) {',
            '    _sdPolygonEdge(q, vec2(0.0,0.0), vec2(1.0,0.0), d, s);',
            '    return s * sqrt(d);',
            '}',
            'float sdf_scene(vec3 p) {',
            '    float a = _poly1(p.xy);',
            '    return a;',
            '}',
        ])
        err = sweep.check_truncated_glsl(open_helper)
        assert err is not None
        assert 'd' in err or 's' in err
        missing = sweep.undeclared_glsl_idents(open_helper)
        assert 'd' in missing
        assert 's' in missing


class TestSkipFailedProgram:
    def test_inject_does_not_rebuild_when_the_body_is_open(self):
        events = []

        class FakeView:
            def __init__(self):
                self._error = None
                self._program = object()

            def _rebuild_shader(self):
                events.append('rebuild')

        open_helper = '\n'.join([
            'float _poly1(vec2 q) {',
            '    _sdPolygonEdge(q, vec2(0.0,0.0), vec2(1.0,0.0), d, s);',
            '    return s * sqrt(d);',
            '}',
            'float sdf_scene(vec3 p) {',
            '    float a = _poly1(p.xy);',
            '    return a;',
            '}',
        ])
        view = FakeView()
        err = sweep._inject_truncated_glsl(view, open_helper)
        assert err is not None
        assert events == []
        assert view._program is None
        assert view._error == err

    def test_failed_rebuild_clears_the_program_and_does_not_time(self):
        class FakeView:
            def __init__(self):
                self._error = None
                self._program = object()
                self.painted = False

            def _rebuild_shader(self):
                self._error = 'C1503: undefined variable d'

            def update(self):
                self.painted = True
                raise AssertionError('must not draw with a failed program')

        view = FakeView()
        err = sweep._inject_truncated_glsl(view, _poly_glsl())
        assert err is not None
        assert 'C1503' in err
        assert view._program is None
        assert view.painted is False

    def test_failed_cell_has_no_orbit_time(self):
        cell = {
            'scene': 'castle',
            'render_scale': 0.75,
            'boolean_fraction': 0.25,
            'bools': 44,
            'live_bools': 44,
        }
        row = sweep.failed_cell_record(
            cell, width=1854, height=1131,
            shadow=False, ao=False,
            error='C1503: undefined variable d',
        )
        assert row['compile_ok'] is False
        assert row['skipped'] is True
        assert row['orbit_gpu_ms'] is None
        assert row['orbit_fps'] is None
        assert 'C1503' in row['compile_error']
        assert row['step_count_stats'] is None


class TestIncrementalJson:
    def test_write_replaces_atomically_and_keeps_step_stats(self, tmp_path):
        path = tmp_path / 'sweep.json'
        report = {'cells': [], 'step_count_stats': {}}
        sweep.write_sweep_json(path, report)
        report['cells'].append({
            'scene': 'castle',
            'render_scale': 0.75,
            'boolean_fraction': 0.25,
            'step_count_stats': {'mean': 12.0, 'rays': 10},
        })
        sweep.attach_step_count_stats(report)
        sweep.write_sweep_json(path, report)
        data = __import__('json').loads(path.read_text(encoding='utf-8'))
        assert len(data['cells']) == 1
        assert data['cells'][0]['step_count_stats']['mean'] == 12.0
        assert data['step_count_stats']['castle:0.75:0.25']['rays'] == 10

    def test_paint_loop_writes_json_after_each_cell(self):
        import inspect
        src = inspect.getsource(sweep.run_paint)
        before, after = src.split('for cell in planned_cells')
        assert before.count('write_sweep_json(') == 1
        assert after.count('write_sweep_json(') >= 2
        assert 'attach_step_count_stats' in after


class TestSwapIntervalUnknown:
    def test_missing_read_is_unknown_not_dashes(self):
        assert sweep.coerce_swap_interval(None) == 'unknown'
        assert sweep.coerce_swap_interval('--') == 'unknown'
        assert sweep.coerce_swap_interval(0) == 0
        assert sweep.read_effective_swap_interval(None) == 'unknown'

        class Empty:
            pass

        assert sweep.read_effective_swap_interval(Empty()) == 'unknown'

    def test_timing_environment_none_is_unknown(self):
        class View:
            def timing_environment(self):
                return {'swapInterval': None}

            def _effective_swap_interval(self):
                return None

        assert sweep.read_effective_swap_interval(View()) == 'unknown'

    def test_host_only_records_unknown(self):
        src = __import__('inspect').getsource(sweep.run_host_only)
        assert "swap_interval'] = UNKNOWN_SWAP_INTERVAL" in src or \
            "UNKNOWN_SWAP_INTERVAL" in src

    def test_print_report_does_not_show_dashes_for_effective(self):
        import io
        from contextlib import redirect_stdout
        report = {
            'mode': 'host-only',
            'command': 'x',
            'width': 1,
            'height': 1,
            'shadows': False,
            'ao': False,
            'vsync': False,
            'requested_swap_interval': 0,
            'swap_interval': 'unknown',
            'percentile_method': 'nearest-rank',
            'p95_min_frames': 20,
            'raymarch_max_steps': 256,
            'scenes': {},
            'cells': [],
        }
        buf = io.StringIO()
        with redirect_stdout(buf):
            sweep.print_report(report)
        text = buf.getvalue()
        assert 'effective unknown' in text
        assert 'effective --' not in text


class TestCastleTruncationCompiles:
    """Real castle SDF at 25 / 50 / 75 %. Loads the example once."""

    @classmethod
    def setup_class(cls):
        cls.glsl = sweep.compile_castle_glsl()

    def test_full_field_declares_every_used_ident(self):
        assert sweep.undeclared_glsl_idents(self.glsl) == []

    def test_twenty_five_fifty_seventy_five_are_closed(self):
        for frac in (0.25, 0.5, 0.75):
            report = sweep.truncate_sdf_boolean_report(self.glsl, frac)
            missing = sweep.undeclared_glsl_idents(report['glsl'])
            assert missing == [], (
                f'{int(frac * 100)}% undefined {missing!r}: '
                f'{report.get("compile_error")}'
            )
            assert report['compile_ok'] is True
            assert 'float d =' in report['glsl']
            assert 'float s = 1.0;' in report['glsl']
            helpers = report['glsl'].split('float sdf_scene')[0]
            assert 'return s * sqrt(d);' in helpers
            scene = report['glsl'][report['glsl'].find('float sdf_scene'):]
            assert 'return s * sqrt(d);' not in scene
            assert re.search(r'^\s*return\s+', scene, re.M)
