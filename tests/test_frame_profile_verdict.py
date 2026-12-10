"""Verdict rules for the micro_turbojet frame script.

Synthetic inputs only. Lead's laptop pass (GPU 101.3 ms full, 36.2 ms
half, CPU 1.6 ms, wall about 995 ms, pixel ratio 4) is fragment:
gpu is well above twice the CPU time, and f is about 0.86. That wall
time is the harness wait and must not become cadence.
"""

from __future__ import annotations

import importlib.util
import math
import subprocess
import sys
import time
from pathlib import Path

import pytest

from ._viewport_api import _ViewportApi

_SCRIPT = (
    Path(__file__).resolve().parents[1]
    / 'scripts' / 'profile_micro_turbojet_frame.py'
)


def _load():
    spec = importlib.util.spec_from_file_location(
        'profile_micro_turbojet_frame', _SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


_frame = _load()


def _pyopengl():
    """``OpenGL.GL``, or the capability skip when PyOpenGL is missing.

    GL is mocked, but ``glFinish`` is patched on ``OpenGL.GL`` itself.
    PyOpenGL is in setup.py's ``ui`` extra, not ``dev``. The reason
    text is the one the llvmpipe children in
    ``tests/test_gl_camera_basis.py`` and ``tests/test_transparent_slab.py``
    use. Only the import is guarded: an assertion after it still fails.
    """
    try:
        import OpenGL.GL as gl
    except Exception as exc:
        pytest.skip(f'PyOpenGL/EGL unavailable: {exc}')
    return gl


def _lead_ratio() -> float:
    return 101.3 / 36.2


def _lead_fraction() -> float:
    return _frame.pixel_scale_fraction(_lead_ratio(), 4.0)


def test_importing_the_script_does_not_force_gl_debug():
    proc = subprocess.run(
        [
            sys.executable, '-c',
            'import importlib.util, os\n'
            'os.environ.pop("KENFORMA_GL_DEBUG", None)\n'
            f'spec = importlib.util.spec_from_file_location('
            f'"frame_profile", r"{_SCRIPT}")\n'
            'mod = importlib.util.module_from_spec(spec)\n'
            'spec.loader.exec_module(mod)\n'
            'raise SystemExit(0 if os.environ.get("KENFORMA_GL_DEBUG") is None else 1)\n',
        ],
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert proc.returncode == 0, proc.stderr


def test_fragment_when_gpu_time_scales_with_pixels():
    got = _frame.classify_bottleneck(
        gpu_full=80.0, gpu_half=20.0, pixel_ratio=4.0, cpu_ms=1.6,
        wall_ms=20.0, drive='update', timeouts=0,
    )
    assert got['verdict'] == 'fragment'
    assert got['pixel_scale_fraction'] == 1.0
    assert got['gpu_ratio_full_over_half'] == 4.0
    assert got['resolution_independent_ms'] == 0.0
    assert got['per_pixel_ms'] == 80.0


def test_cpu_uses_paintgl_time_even_when_the_gpu_ratio_is_large():
    """cpu_ms >= GPU ms is CPU-bound when the frame is not GPU-bound."""
    got = _frame.classify_bottleneck(
        gpu_full=40.0, gpu_half=10.0, pixel_ratio=4.0, cpu_ms=40.0,
    )
    assert got['gpu_ratio_full_over_half'] == 4.0
    assert got['verdict'] == 'CPU paint path'


def test_lead_laptop_numbers_are_fragment_and_never_cadence():
    got = _frame.classify_bottleneck(
        gpu_full=101.3, gpu_half=36.2, pixel_ratio=4.0, cpu_ms=1.6,
        wall_ms=995.0, wait_ms=0.0, drive='update', timeouts=0,
    )
    assert got['verdict'] == 'fragment'
    assert got['verdict'] != 'cadence'
    assert math.isclose(got['gpu_ratio_full_over_half'], _lead_ratio())
    fraction = got['pixel_scale_fraction']
    assert math.isclose(fraction, _lead_fraction())
    assert math.isclose(fraction, 0.86, abs_tol=0.01)
    assert math.isclose(
        got['resolution_independent_ms'], 101.3 * (1.0 - fraction))
    assert math.isclose(got['per_pixel_ms'], 101.3 * fraction)


def test_mixed_when_f_is_below_the_fragment_bar():
    """r = 2 at p = 4 gives f = 2/3, under 0.8. A long wall stays mixed."""
    got = _frame.classify_bottleneck(
        gpu_full=50.0, gpu_half=25.0, pixel_ratio=4.0, cpu_ms=1.0,
        wall_ms=995.0, wait_ms=0.0, drive='update', timeouts=0,
    )
    assert got['verdict'] == 'mixed'
    assert got['verdict'] != 'cadence'
    assert math.isclose(got['pixel_scale_fraction'], (2.0 / 3.0))
    assert math.isclose(got['resolution_independent_ms'], 50.0 / 3.0)
    assert math.isclose(got['per_pixel_ms'], 100.0 / 3.0)


def test_tier_mismatch_is_inconclusive():
    got = _frame.classify_bottleneck(
        gpu_full=101.3, gpu_half=36.2, pixel_ratio=4.0, cpu_ms=1.6,
        wall_ms=995.0, drive='update', timeouts=0, tiers_differ=True,
    )
    assert got['verdict'] == 'inconclusive'
    assert got['reason'] == 'tiers changed with resolution'
    assert math.isclose(got['pixel_scale_fraction'], _lead_fraction())


def test_cadence_only_for_an_update_drive_with_no_timeout():
    """Between the CPU and GPU bars, a long harness wait can be cadence."""
    common = dict(
        gpu_full=10.0, gpu_half=None, pixel_ratio=None, cpu_ms=6.0,
        wait_ms=1.0, wall_ms=30.0,
    )
    grabbed = _frame.classify_bottleneck(**common, drive='grab', timeouts=0)
    assert grabbed['verdict'] == 'unmeasured'
    timed_out = _frame.classify_bottleneck(**common, drive='update', timeouts=1)
    assert timed_out['verdict'] == 'unmeasured'
    short = _frame.classify_bottleneck(
        **{**common, 'wall_ms': 10.0}, drive='update', timeouts=0)
    assert short['verdict'] == 'unmeasured'
    paced = _frame.classify_bottleneck(**common, drive='update', timeouts=0)
    assert paced['verdict'] == 'cadence'
    assert 'harness' in paced['reason']


def test_paired_frames_detect_a_tier_change():
    full = [{'tiers': {'traced': 24, 'bricked': 0, 'skipped': 6, 'other': 0},
             'gpu_ms': 101.3}]
    half = [{'tiers': {'traced': 18, 'bricked': 0, 'skipped': 12, 'other': 0},
             'gpu_ms': 36.2}]
    compared = _frame.frames_trace_same(full, half)
    assert compared['compared'] is True
    assert compared['same'] is False
    assert compared['tier_mismatches'] == 1
    same = _frame.frames_trace_same(full, full)
    assert same['same'] is True


def test_paired_gpu_ratio_is_the_median_of_frame_ratios():
    full = [{'gpu_ms': 10.0}, {'gpu_ms': 40.0}]
    half = [{'gpu_ms': 5.0}, {'gpu_ms': 10.0}]
    assert _frame.median_paired_gpu_ratio(full, half) == 3.0


def test_hide_uses_the_renderer_skipped_count():
    full = {'traced': 24, 'bricked': 0, 'skipped': 6, 'other': 0}
    untouched = {'traced': 24, 'bricked': 0, 'skipped': 6, 'other': 0}
    missed = _frame.hide_effect(full, untouched, applied=6)
    assert missed['hide_took_effect'] is False
    assert missed['plain'].startswith('hide not applied')
    assert 'SDF cost' in missed['delta_measures']
    moved = {'traced': 18, 'bricked': 0, 'skipped': 12, 'other': 0}
    hit = _frame.hide_effect(full, moved, applied=6)
    assert hit['hide_took_effect'] is True
    assert hit['plain'].startswith('hide took effect')


def test_four_vblanks_is_possible_vsync_quantisation():
    assert _frame.possible_vsync_quantisation(66.7, 16.7, 60.0) is True
    # Lead's sweep does not sit on two vblank multiples.
    assert _frame.possible_vsync_quantisation(101.3, 36.2, 60.0) is False


def test_harness_cadence_requires_update_and_no_timeout():
    update = {'timeouts': 0, 'rows': [{'drive': 'update'}, {'drive': 'update'}]}
    grab = {'timeouts': 0, 'rows': [{'drive': 'grab'}]}
    timed_out = {'timeouts': 1, 'rows': [{'drive': 'update'}, {'timeout': True}]}
    assert _frame.harness_cadence_measurable(update) is True
    assert _frame.harness_cadence_measurable(grab) is False
    assert _frame.harness_cadence_measurable(timed_out) is False


def test_summary_prints_the_split_and_the_harness():
    verdict = _frame.classify_bottleneck(
        gpu_full=101.3, gpu_half=36.2, pixel_ratio=4.0, cpu_ms=1.6,
        wall_ms=995.0, wait_ms=4.0, drive='update', timeouts=0,
    )
    text = _frame.one_screen({
        'representative': True,
        'painted': True,
        'platform': 'xcb',
        'gl': {'renderer': 'NVIDIA'},
        'full': {
            'drive': 'update',
            'timeouts': 0,
            'framebuffer': [1280, 720],
            'gpu_ms': {'median': 101.3, 'n': 10},
            'cpu_ms': {'median': 1.6, 'n': 10},
            'wait_ms': {'median': 4.0, 'n': 10},
            'wall_ms': {'median': 995.0, 'n': 10},
            'instances': 30,
        },
        'half': {
            'framebuffer': [640, 360],
            'gpu_ms': {'median': 36.2, 'n': 10},
        },
        'display': {'refresh_hz': 60.0, 'swap_interval': 1},
        'bottleneck': verdict,
        'fps_readout': {
            'counts': '1000 / gpu_median_ms',
            'references': ['fps_from_gpu_median_ms'],
            'reading_of_15': '',
        },
    })
    assert 'bottleneck: fragment' in text
    assert 'bottleneck: cadence' not in text
    assert 'f 0.857' in text
    assert 'resolution-independent 14.500 ms' in text
    assert 'per-pixel 86.800 ms' in text
    assert 'drive update' in text
    assert 'timeouts 0' in text
    assert '995.000 ms median' in text
    assert 'platform: xcb' in text
    assert 'refresh 60.0 Hz' in text
    assert 'swap interval 1' in text


def _clock(pstate, gr, max_gr=3090.0):
    return {
        'status': 'ok',
        'pstate': pstate,
        'clocks_gr_mhz': gr,
        'clocks_gr_max_mhz': max_gr,
        'clocks_mem_mhz': 405.0,
    }


def _rows(clocks):
    return [{'clock': clock} for clock in clocks]


def test_drive_mode_defaults_to_sustained_and_keeps_update():
    assert _frame.resolve_drive(None) == 'sustained'
    assert _frame.resolve_drive('sustained') == 'sustained'
    assert _frame.resolve_drive('update') == 'update'
    try:
        _frame.resolve_drive('grab')
    except ValueError as exc:
        assert 'sustained' in str(exc)
    else:
        raise AssertionError('grab should not be a drive')
    sustained = _frame.orbit_plan('sustained', frames=240, warmup_s=0.5)
    assert sustained['drive'] == 'sustained'
    assert sustained['back_to_back'] is True
    assert sustained['discard_warmup_s'] >= 2.0
    assert sustained['record_frames'] == 240
    paced = _frame.orbit_plan('update', frames=240, warmup_s=5.0)
    assert paced['drive'] == 'update'
    assert paced['back_to_back'] is False
    assert paced['discard_warmup_s'] == 0.0
    args = _frame._build_parser().parse_args([])
    assert args.drive == 'sustained'


def test_clock_guard_withholds_the_verdict_when_clocks_drop():
    full = _clock('P0', 3090.0)
    down = _clock('P8', 502.0)
    low = _clock('P0', 1853.0)  # just under 60% of 3090
    at_floor = _clock('P0', 1854.0)  # 60% is still sustained
    assert _frame.frame_at_full_clocks(at_floor) is True
    assert _frame.frame_at_full_clocks(low) is False
    assert _frame.frame_at_full_clocks({'status': 'unavailable'}) is None
    # 77% of max is a power-capped laptop clock, above the 0.6 floor.
    assert _frame.frame_at_full_clocks(_clock('P4', 0.77 * 3090.0)) is True

    held = _frame.clock_guard(_rows([full] * 8 + [down] * 2))
    assert held['bad_fraction'] == 0.2
    assert held['trustworthy'] is True
    assert held['line'] is None

    dropped = _frame.clock_guard(_rows([full] * 7 + [down] * 3))
    assert dropped['bad_fraction'] == 0.3
    assert dropped['trustworthy'] is False
    assert dropped['line'] == 'clocks not sustained: numbers not trustworthy'

    slow = _frame.clock_guard(_rows([low] * 3 + [full] * 7))
    assert slow['line'] == 'clocks not sustained: numbers not trustworthy'

    unknown_rows = _rows([{'status': 'unavailable'}] * 10)
    unknown = _frame.clock_guard(unknown_rows)
    assert unknown['trustworthy'] is False
    assert unknown['usable_frames'] == 0
    assert unknown['recorded_frames'] == 10
    assert unknown['line'] == 'clocks unknown: 0/10 usable, verdict withheld'

    # Exactly half the frames known is enough coverage to judge.
    # 40% of those usable frames down-clocked must fail. Dividing by
    # every recorded frame would have left this at exactly 20%.
    unknown_clock = {'status': 'unavailable'}
    mixed_rows = _rows(
        [unknown_clock] * 5 + [full] * 3 + [down] * 2)
    mixed = _frame.clock_guard(mixed_rows)
    assert mixed['usable_frames'] == 5
    assert mixed['recorded_frames'] == 10
    assert mixed['bad_frames'] == 2
    assert mixed['bad_fraction'] == 0.4
    assert mixed['trustworthy'] is False
    assert mixed['line'] == 'clocks not sustained: numbers not trustworthy'
    covered = _frame.clock_guard(_rows([unknown_clock] * 5 + [full] * 5))
    assert covered['trustworthy'] is True
    assert covered['line'] is None

    verdict = _frame.classify_bottleneck(
        gpu_full=101.3, gpu_half=36.2, pixel_ratio=4.0, cpu_ms=1.6,
        wall_ms=995.0, drive='update', timeouts=0,
    )
    assert verdict['verdict'] == 'fragment'
    kept = _frame.emit_bottleneck(verdict, _rows([full] * 10))
    assert kept['bottleneck']['verdict'] == 'fragment'
    withheld = _frame.emit_bottleneck(verdict, _rows([down] * 10))
    assert withheld['bottleneck'] is None
    assert withheld['clock_guard']['line'].startswith('clocks not sustained')
    vacuous = _frame.emit_bottleneck(verdict, unknown_rows)
    assert vacuous['bottleneck'] is None
    assert vacuous['verdict_line'] == (
        'clocks unknown: 0/10 usable, verdict withheld')
    diluted = _frame.emit_bottleneck(verdict, mixed_rows)
    assert diluted['bottleneck'] is None
    assert diluted['verdict_line'].startswith('clocks not sustained')


def test_summary_names_unsustained_clocks_and_gpu_spread():
    text = _frame.one_screen({
        'representative': True,
        'painted': True,
        'platform': 'xcb',
        'gl': {'renderer': 'NVIDIA'},
        'full': {
            'drive': 'sustained',
            'timeouts': 0,
            'framebuffer': [1280, 720],
            'gpu_ms': {
                'min': 9.85, 'median': 101.3, 'p95': 119.6, 'n': 240,
            },
            'cpu_ms': {'median': 1.64, 'n': 240},
            'wait_ms': {'median': 12.0, 'n': 240},
            'wall_ms': {'median': 20.0, 'n': 240},
        },
        'half': {'gpu_ms': {'min': 2.74, 'median': 36.2, 'p95': 40.0, 'n': 240}},
        'full_rows': [{'clock': _clock('P8', 502.0)}],
        'clocks': {'backend': 'nvidia-smi'},
        'clock_guard': {
            'bad_frames': 240,
            'recorded_frames': 240,
            'line': 'clocks not sustained: numbers not trustworthy',
        },
        'bottleneck': None,
        'display': {'refresh_hz': 60.0, 'swap_interval': 1},
        'fps_readout': {
            'counts': '1000 / gpu_median_ms',
            'references': ['fps_from_gpu_median_ms'],
            'reading_of_15': '',
        },
    })
    assert 'clocks not sustained: numbers not trustworthy' in text
    assert 'bottleneck:' not in text
    assert 'min 9.850 ms, median 101.300 ms, p95 119.600 ms' in text
    assert 'pstate P8' in text


def _exposed(swap):
    return {
        'swapInterval': swap,
        'isVisible': True,
        'isExposed': True,
        'refreshRate': 60.0,
        'screen': 'eDP-1',
    }


def test_timing_environment_is_unavailable_until_the_viewport_has_it():
    assert _frame.read_timing_environment(object()) == 'unavailable'

    class _View:
        def timing_environment(self):
            return {'swapInterval': 0, 'isExposed': True}

    got = _frame.read_timing_environment(_View())
    assert got['swapInterval'] == 0
    assert got['isExposed'] is True
    assert got['isVisible'] == 'unavailable'
    assert got['refreshRate'] == 'unavailable'
    assert got['screen'] == 'unavailable'
    assert got['windowState'] == 'unavailable'
    assert got['isActiveWindow'] == 'unavailable'
    # #2583 stores the effective interval in swapInterval itself.
    assert got['effectiveSwapInterval'] == 0
    assert got['effectiveSwapIntervalSource'] == (
        'timing_environment.swapInterval')

    class _Measured:
        def timing_environment(self):
            return {
                'swapInterval': 0,
                'isVisible': True,
                'isExposed': True,
                'windowState': 1,
                'isActiveWindow': False,
                'refreshRate': 60.0,
                'screen': 'eDP-1',
            }

        def gpu_query_accounting(self):
            return {'late': 7, 'dropped': 2}

    measured = _frame.read_timing_environment(_Measured())
    assert measured['windowState'] == 1
    assert measured['isActiveWindow'] is False
    assert measured['isExposed'] is True
    assert measured['effectiveSwapInterval'] == 0
    accounted = _frame.query_read_accounting(_Measured())
    assert accounted['mode'] == 'nonblocking'
    assert accounted['wait_label'] is None
    assert accounted['late'] == 7
    assert accounted['dropped'] == 2

    class _Aliased:
        def timing_environment(self):
            return {
                'swapInterval': 1,
                'swapIntervalEffective': 0,
                'window_state': 'WindowActive',
                'is_active_window': True,
                'isExposed': True,
            }

    aliased = _frame.read_timing_environment(_Aliased())
    assert aliased['effectiveSwapInterval'] == 0
    assert aliased['windowState'] == 'WindowActive'
    assert aliased['isActiveWindow'] is True
    assert aliased['swapInterval'] == 1


def test_sustained_calls_run_sustained_and_update_stays_selected():
    class _Sustained:
        def run_sustained(self, n, warmup_s):
            return [{'gpu_ms': 10.0, 't': 1.0}]

    class _Plain:
        pass

    chosen = _frame.select_orbit_drive(_Sustained(), 'sustained')
    assert chosen['drive'] == 'sustained'
    assert chosen['uses_run_sustained'] is True
    assert 'no swap' in chosen['label']
    try:
        _frame.select_orbit_drive(_Plain(), 'sustained')
    except RuntimeError as exc:
        assert 'run_sustained' in str(exc)
        assert 'will not fall back' in str(exc)
    else:
        raise AssertionError('missing run_sustained did not fail')
    paced = _frame.select_orbit_drive(_Sustained(), 'update')
    assert paced['drive'] == 'update'
    assert paced['label'] == 'update'

    calls = []

    class _Records(list):
        wall_ms_per_frame = 1.0

    class _View:
        def reset_frame_times(self):
            calls.append('reset')

        def run_sustained(self, n, warmup_s):
            calls.append(('run', n, warmup_s))
            return _Records([{
                'gpu_ms': 1.0, 'cpu_ms': 0.1, 't': 2.0, 'throttle_ms': 0.0,
            }])

        def update(self):
            calls.append('update')

    result = _frame.orbit_frames(
        _View(), None, 4, 1.0, drive='sustained', warmup_s=0.1)
    assert result['drive_mode'] == 'sustained'
    assert 'no swap' in result['drive_label']
    assert ('run', 4, 2.0) in calls
    assert 'update' not in calls
    assert result['rows'][0]['drive'] == 'sustained'
    assert result['discarded_warmup']['via'] == 'run_sustained'


def test_update_drive_withholds_the_verdict_when_swap_paced():
    verdict = _frame.classify_bottleneck(
        gpu_full=101.3, gpu_half=36.2, pixel_ratio=4.0, cpu_ms=1.6,
    )
    assert verdict['verdict'] == 'fragment'
    rows = [{'clock': _clock('P0', 3090.0)}]
    hidden = _frame.emit_bottleneck(
        verdict, rows, drive='update',
        environment={**_exposed(0), 'isExposed': False},
    )
    assert hidden['bottleneck'] is None
    assert hidden['verdict_line'] == 'verdict withheld'
    assert 'not exposed' in hidden['verdict_reason']
    swapping = _frame.emit_bottleneck(
        verdict, rows, drive='update', environment=_exposed(1),
    )
    assert swapping['bottleneck'] is None
    assert swapping['verdict_line'] == 'verdict withheld'
    assert 'swapInterval' in swapping['verdict_reason']
    missing = _frame.emit_bottleneck(
        verdict, rows, drive='update', environment='unavailable',
    )
    assert missing['verdict_line'] == 'verdict withheld'
    assert 'unavailable' in missing['verdict_reason']
    clear = _frame.emit_bottleneck(
        verdict, rows, drive='update', environment=_exposed(0),
    )
    assert clear['bottleneck']['verdict'] == 'fragment'
    assert clear['verdict_line'] is None
    # paintGL with no swap is not the exposure gate, even if hidden.
    # The sustained throughput gate still has to pass on its own.
    direct = _frame.emit_bottleneck(
        verdict, rows, drive='sustained',
        environment={**_exposed(1), 'isExposed': False},
        query_reads={'mode': 'nonblocking', 'dropped': 0, 'late': 480},
        wall_ms_per_frame=101.3, paint_ms=101.3,
    )
    assert direct['bottleneck']['verdict'] == 'fragment'
    assert direct['verdict_reason'] is None
    # Effective interval wins over the format value.
    effective = _frame.emit_bottleneck(
        verdict, rows, drive='update',
        environment={**_exposed(1), 'effectiveSwapInterval': 0},
    )
    assert effective['bottleneck']['verdict'] == 'fragment'
    paced_effective = _frame.emit_bottleneck(
        verdict, rows, drive='update',
        environment={**_exposed(0), 'effectiveSwapInterval': 1},
    )
    assert paced_effective['verdict_line'] == 'verdict withheld'
    assert 'effective swapInterval' in paced_effective['verdict_reason']


def test_blocking_query_read_withholds_when_it_dwarfs_gpu_time():
    """Lead: __GL_SYNC_TO_VBLANK=0 and wait still 993.5 ms on 101 ms GPU."""
    verdict = _frame.classify_bottleneck(
        gpu_full=101.3, gpu_half=36.2, pixel_ratio=4.0, cpu_ms=1.6,
    )
    assert verdict['verdict'] == 'fragment'
    blocking = _frame.query_read_accounting(object())
    assert blocking['mode'] == 'blocking'
    assert blocking['wait_label'] == 'blocking query-read wait'
    assert blocking['late'] is None
    assert blocking['dropped'] is None
    rows = [{'clock': _clock('P0', 3090.0)}]
    withheld = _frame.emit_bottleneck(
        verdict, rows, drive='update', environment=_exposed(0),
        query_reads=blocking, wait_ms=993.5, gpu_ms=101.3,
    )
    assert withheld['bottleneck'] is None
    assert withheld['verdict_line'] == 'verdict withheld'
    assert 'blocking query-read wait exceeds 5× the GPU time' in (
        withheld['verdict_reason'])
    # Exactly five times stays a verdict.
    kept = _frame.emit_bottleneck(
        verdict, rows, drive='update', environment=_exposed(0),
        query_reads=blocking, wait_ms=5 * 101.3, gpu_ms=101.3,
    )
    assert kept['bottleneck']['verdict'] == 'fragment'

    class _Late:
        def queries_nonblocking(self):
            return True

        def late_query_count(self):
            return 2

        def dropped_query_count(self):
            return 0

    late = _frame.query_read_accounting(_Late())
    assert late['mode'] == 'nonblocking'
    assert late['wait_label'] is None
    assert late['late'] == 2
    assert late['dropped'] == 0
    still = _frame.emit_bottleneck(
        verdict, rows, drive='update', environment=_exposed(0),
        query_reads=late, wait_ms=993.5, gpu_ms=101.3,
    )
    assert still['bottleneck']['verdict'] == 'fragment'
    # Both gates, when they apply, are named.
    both = _frame.emit_bottleneck(
        verdict, rows, drive='update',
        environment={**_exposed(0), 'isExposed': False},
        query_reads=blocking, wait_ms=993.5, gpu_ms=101.3,
    )
    assert 'not exposed' in both['verdict_reason']
    assert 'blocking query-read wait' in both['verdict_reason']


def test_summary_labels_the_blocking_query_read_and_novsync():
    text = _frame.one_screen({
        'representative': True,
        'painted': True,
        'platform': 'xcb',
        'gl': {'renderer': 'NVIDIA'},
        'full': {
            'drive': 'update',
            'timeouts': 0,
            'gpu_ms': {'min': 9.85, 'median': 101.3, 'p95': 119.6, 'n': 4},
            'cpu_ms': {'median': 1.64, 'n': 4},
            'wait_ms': {'median': 993.5, 'n': 4},
            'wall_ms': {'median': 1000.1, 'n': 4},
        },
        'query_reads': {
            'mode': 'blocking',
            'wait_label': 'blocking query-read wait',
            'late': None,
            'dropped': None,
        },
        'novsync': {
            'novsync': True,
            '__GL_SYNC_TO_VBLANK': '0',
            'requested_swap_interval': 0,
            'swap_interval_request': 'requested',
        },
        'timing_environment': {
            'swapInterval': 0,
            'effectiveSwapInterval': 0,
            'windowState': 'WindowActive',
            'isActiveWindow': True,
            'isVisible': True,
            'isExposed': True,
            'refreshRate': 60.0,
            'screen': 'eDP-1',
        },
        'bottleneck': {'verdict': 'fragment', 'reason': 'f=0.86'},
        'display': {'refresh_hz': 60.0, 'swap_interval': 0},
        'fps_readout': {
            'counts': '1000 / gpu_median_ms',
            'references': ['fps_from_gpu_median_ms'],
            'reading_of_15': '',
        },
    })
    assert '993.500 ms median (n=4) blocking query-read wait' in text
    assert 'windowState WindowActive' in text
    assert 'isActiveWindow True' in text
    assert 'effectiveSwapInterval 0' in text
    assert "__GL_SYNC_TO_VBLANK '0'" in text
    assert 'requested swap interval 0' in text

    late = _frame.one_screen({
        'representative': True,
        'painted': True,
        'drive_mode': 'update',
        'full': {
            'drive': 'update',
            'gpu_ms': {'median': 10}, 'cpu_ms': {}, 'wait_ms': {},
        },
        'query_reads': {
            'mode': 'nonblocking', 'wait_label': None,
            'late': 4, 'dropped': 1,
        },
        'fps_readout': {
            'counts': '1000 / gpu_median_ms',
            'references': ['fps_from_gpu_median_ms'],
            'reading_of_15': '',
        },
    })
    assert 'query reads on the swap-paced path  late 4  dropped 1' in late
    assert 'blocking query-read wait' not in late


def test_sustained_gate_ignores_late_and_checks_dropped_and_wall():
    """late ≈ 2n is the elapsed query plus the draw query, by design."""
    verdict = _frame.classify_bottleneck(
        gpu_full=101.3, gpu_half=36.2, pixel_ratio=4.0, cpu_ms=1.6,
    )
    assert verdict['verdict'] == 'fragment'
    rows = [{'clock': _clock('P0', 3090.0), 'paint_ms': 101.3,
             'throttle_ms': 4.0}]
    reads = {'mode': 'nonblocking', 'dropped': 0, 'late': 480}
    held = _frame.emit_bottleneck(
        verdict, rows, drive='sustained', environment=_exposed(0),
        query_reads=reads, wall_ms_per_frame=101.3 * 1.05, paint_ms=101.3,
    )
    assert held['bottleneck']['verdict'] == 'fragment'
    assert held['verdict_reason'] is None
    # Just outside 5% withholds, and the reason does not mention late.
    outside = _frame.emit_bottleneck(
        verdict, rows, drive='sustained', environment=_exposed(0),
        query_reads=reads,
        wall_ms_per_frame=101.3 * 1.05 + 0.01, paint_ms=101.3,
    )
    assert outside['verdict_line'] == 'verdict withheld'
    assert 'not within 5%' in outside['verdict_reason']
    assert 'late' not in outside['verdict_reason']
    dropped = _frame.emit_bottleneck(
        verdict, rows, drive='sustained', environment=_exposed(0),
        query_reads={'mode': 'nonblocking', 'dropped': 2, 'late': 480},
        wall_ms_per_frame=101.3, paint_ms=101.3,
    )
    assert dropped['bottleneck'] is None
    assert 'query results dropped (2)' in dropped['verdict_reason']
    assert 'late' not in dropped['verdict_reason']
    missing = _frame.emit_bottleneck(
        verdict, rows, drive='sustained', environment=_exposed(0),
        query_reads={'mode': 'blocking', 'dropped': None, 'late': None},
        wall_ms_per_frame=None, paint_ms=None,
    )
    assert 'gpu_query_accounting unavailable' in missing['verdict_reason']
    assert 'wall_ms_per_frame or paint_ms unavailable' in missing['verdict_reason']
    # The same late count does not withhold an exposed, swap-interval-0 update.
    paced = _frame.emit_bottleneck(
        verdict, rows, drive='update', environment=_exposed(0),
        query_reads=reads, wait_ms=1.0, gpu_ms=101.3,
        wall_ms_per_frame=1000.0, paint_ms=101.3,
    )
    assert paced['bottleneck']['verdict'] == 'fragment'

    text = _frame.one_screen({
        'representative': True,
        'painted': True,
        'drive_mode': 'sustained',
        'full': {
            'drive': 'sustained',
            'gpu_ms': {'median': 101.3, 'min': 100.0, 'p95': 110.0, 'n': 240},
            'paint_ms': {'median': 101.3, 'n': 240},
            'throttle_ms': {'median': 3.5, 'n': 240},
            'cpu_ms': {'median': 1.6, 'n': 240},
            'wait_ms': {'median': 0.2, 'n': 240},
            'wall_ms_per_frame': 102.0,
        },
        'query_reads': {
            'mode': 'nonblocking', 'late': 480, 'dropped': 0,
            'late_scope': 'not a sustained gate',
        },
        'fps_readout': {
            'counts': '1000 / gpu_median_ms',
            'references': ['fps_from_gpu_median_ms'],
            'reading_of_15': '',
        },
    })
    assert 'throttle_ms 3.500 ms median (n=240)' in text
    assert 'blocking read of the oldest query slot' in text
    assert 'paint_ms 101.300 ms median (n=240)' in text
    assert 'sustained gate  dropped 0' in text
    assert 'late is not a gate' in text
    assert 'swap-paced path' not in text

    class _Burst(list):
        def __init__(self):
            super().__init__([{
                'paint_ms': 40.0,
                'cpu_ms': 1.0,
                'throttle_ms': 2.5,
                'wait_ms': 0.1,
                't': 3.0,
            }])
            self.wall_ms_per_frame = 41.0

    class _View:
        def reset_frame_times(self):
            return None

        def run_sustained(self, n, warmup_s):
            return _Burst()

    result = _frame.orbit_frames(
        _View(), None, 1, 1.0, drive='sustained', warmup_s=2.0)
    assert result['wall_ms_per_frame'] == 41.0
    assert result['rows'][0]['paint_ms'] == 40.0
    assert result['rows'][0]['gpu_ms'] == 40.0
    assert result['rows'][0]['throttle_ms'] == 2.5
    summary = _frame.run_summary(result)
    assert summary['paint_ms']['median'] == 40.0
    assert summary['throttle_ms']['median'] == 2.5
    assert summary['wall_ms_per_frame'] == 41.0


def test_novsync_sets_the_env_and_requests_swap_interval_before_the_app():
    env = {}
    off = _frame.novsync_request(False, environ=env)
    assert '__GL_SYNC_TO_VBLANK' not in env
    assert off['requested_swap_interval'] is None
    assert off['novsync'] is False
    on = _frame.novsync_request(True, environ=env)
    assert env['__GL_SYNC_TO_VBLANK'] == '0'
    assert on['__GL_SYNC_TO_VBLANK'] == '0'
    assert on['requested_swap_interval'] == 0
    seen = []
    assert _frame.apply_requested_swap_interval(
        True, application_exists=False,
        set_swap_interval=seen.append,
    ) == 'requested'
    assert seen == [0]
    assert _frame.apply_requested_swap_interval(
        True, application_exists=True, set_swap_interval=seen.append,
    ) == 'too late: QApplication already exists'
    assert seen == [0]
    assert _frame.apply_requested_swap_interval(
        False, application_exists=False, set_swap_interval=seen.append,
    ) == 'not requested'
    args = _frame._build_parser().parse_args(['--novsync'])
    assert args.novsync is True
    assert _frame._build_parser().parse_args([]).novsync is False

    class _Cls:
        _measurement_swap_interval = None

    assert _frame.arm_viewport_swap_interval(_Cls, True) == 'class default 0'
    assert _Cls._measurement_swap_interval == 0
    assert _frame.arm_viewport_swap_interval(object, False) == 'not requested'
    assert _frame.arm_viewport_swap_interval(object, True) == (
        'no measurement interval on this viewport')

    class _Viewport:
        def __init__(self):
            self.called = False

        def request_measurement_swap_interval(self):
            self.called = True
            return 0

    widget = _Viewport()
    assert _frame.request_widget_swap_interval(widget, True) == (
        'request_measurement_swap_interval')
    assert widget.called is True

    class _Format:
        def __init__(self):
            self.interval = None

        def setSwapInterval(self, value):
            self.interval = value

    class _PlainViewport:
        def __init__(self):
            self.fmt = _Format()
            self.applied = None

        def format(self):
            return self.fmt

        def setFormat(self, fmt):
            self.applied = fmt

    plain = _PlainViewport()
    assert _frame.request_widget_swap_interval(plain, True) == 'widget format'
    assert plain.applied is plain.fmt
    assert plain.fmt.interval == 0


def test_summary_prints_verdict_withheld_and_the_reason():
    text = _frame.one_screen({
        'representative': True,
        'painted': True,
        'platform': 'xcb',
        'gl': {'renderer': 'NVIDIA'},
        'drive_label': 'update',
        'full': {
            'drive': 'update',
            'timeouts': 0,
            'gpu_ms': {'min': 9.85, 'median': 101.3, 'p95': 119.6, 'n': 4},
            'cpu_ms': {'median': 1.64, 'n': 4},
            'wait_ms': {'median': 994.8, 'n': 4},
            'wall_ms': {'median': 1000.1, 'n': 4},
        },
        'verdict_line': 'verdict withheld',
        'verdict_reason': 'window is not exposed; swapInterval is 1, not 0',
        'bottleneck': None,
        'display': {'refresh_hz': 60.0, 'swap_interval': 1},
        'fps_readout': {
            'counts': '1000 / gpu_median_ms',
            'references': ['fps_from_gpu_median_ms'],
            'reading_of_15': '',
        },
    })
    assert 'verdict withheld' in text
    assert 'window is not exposed' in text
    assert 'swapInterval is 1, not 0' in text
    assert 'bottleneck:' not in text
    assert 'harness drive update' in text
    assert 'timing environment unavailable' in text


def test_clock_samples_join_frames_by_timestamp():
    samples = [
        {'t': 10.0, 'status': 'ok', 'pstate': 'P8',
         'clocks_gr_mhz': 502.0, 'backend': 'nvidia-smi'},
        {'t': 10.2, 'status': 'ok', 'pstate': 'P0',
         'clocks_gr_mhz': 2700.0, 'backend': 'nvidia-smi'},
        {'t': 10.4, 'status': 'ok', 'pstate': 'P0',
         'clocks_gr_mhz': 2800.0, 'backend': 'nvidia-smi'},
    ]
    joined = _frame.join_clocks_by_time([10.05, 10.25, 9.0], samples)
    assert joined[0]['pstate'] == 'P8'
    assert joined[0]['clocks_gr_mhz'] == 502.0
    assert joined[1]['pstate'] == 'P0'
    assert joined[1]['clocks_gr_mhz'] == 2700.0
    assert joined[2]['status'] == 'unavailable'
    rows = [{'t': 10.05}, {'t': 10.25}, {'t': 9.0}]
    _frame.stamp_rows_with_clocks(rows, samples)
    assert rows[0]['clock']['pstate'] == 'P8'
    assert rows[1]['clock']['pstate'] == 'P0'
    assert rows[2]['clock']['status'] == 'unavailable'


def test_smi_sampler_starts_one_process_not_one_per_frame():
    starts = []

    class _Proc:
        def __init__(self):
            self.stdout = iter(['P8, 502, 405\n', 'P0, 2500, 7000\n'])

        def terminate(self):
            return None

        def wait(self, timeout=None):
            return 0

        def kill(self):
            return None

    def popen(argv, **_kwargs):
        starts.append(list(argv))
        return _Proc()

    sampler = _frame.GpuClockSampler(popen=popen, force_backend='nvidia-smi')
    sampler.start()
    sampler.stop()
    assert starts == [_frame.smi_loop_command()]
    assert len(starts) == 1
    assert [row['pstate'] for row in sampler.samples] == ['P8', 'P0']
    assert sampler.samples[0]['clocks_gr_mhz'] == 502.0
    assert sampler.samples[0]['clocks_mem_mhz'] == 405.0
    # A 3-field row has no max, so the ratio floor cannot say.
    assert sampler.samples[0]['clocks_gr_max_mhz'] is None


def test_sections_are_opt_in_and_leave_an_external_flag_alone():
    env = {}
    assert _frame.apply_section_debug(False, environ=env) is False
    assert 'KENFORMA_GL_DEBUG' not in env
    env['KENFORMA_GL_DEBUG'] = '0'
    assert _frame.apply_section_debug(False, environ=env) is False
    assert env['KENFORMA_GL_DEBUG'] == '0'
    env['KENFORMA_GL_DEBUG'] = '1'
    assert _frame.apply_section_debug(False, environ=env) is True
    assert env['KENFORMA_GL_DEBUG'] == '1'
    env['KENFORMA_GL_DEBUG'] = 'no'
    assert _frame.apply_section_debug(True, environ=env) is True
    assert env['KENFORMA_GL_DEBUG'] == '1'
    parser = _frame._build_parser()
    assert parser.parse_args([]).sections is False
    assert parser.parse_args(['--sections']).sections is True

    verdict = _frame.classify_bottleneck(
        gpu_full=101.3, gpu_half=36.2, pixel_ratio=4.0, cpu_ms=1.6,
    )
    rows = [{'clock': _clock('P0', 3090.0)}]
    reads = {'mode': 'nonblocking', 'dropped': 0, 'late': 480}
    withheld = _frame.emit_bottleneck(
        verdict, rows, drive='sustained', environment=_exposed(0),
        query_reads=reads, wall_ms_per_frame=101.3, paint_ms=101.3,
        gl_debug=True,
    )
    assert withheld['bottleneck'] is None
    assert withheld['verdict_line'] == 'verdict withheld'
    assert 'sections/debug paint is on' in withheld['verdict_reason']
    clear = _frame.emit_bottleneck(
        verdict, rows, drive='sustained', environment=_exposed(0),
        query_reads=reads, wall_ms_per_frame=101.3, paint_ms=101.3,
        gl_debug=False,
    )
    assert clear['bottleneck']['verdict'] == 'fragment'
    # Sections may be recorded on the swap-paced path.
    paced = _frame.emit_bottleneck(
        verdict, rows, drive='update', environment=_exposed(0),
        query_reads={'mode': 'blocking', 'dropped': None, 'late': None},
        wait_ms=1.0, gpu_ms=101.3, gl_debug=True,
    )
    assert paced['bottleneck']['verdict'] == 'fragment'


def test_label_overlay_time_is_kept_only_for_its_paint():
    from kenforma.ui.gl.viewport import KenformaGLViewport
    from kenforma.ui import sketch_overlay as overlay_mod

    class _Overlay:
        def __init__(self, ms, count):
            self._debug_paint_ms = ms
            self._debug_paint_count = count

    class _View:
        def __init__(self, count, overlay):
            self._debug_paint_ms = {'clear_ms': 0.4}
            self._overlay = overlay
            self._count = count

        def paint_count(self):
            return self._count

    fresh = KenformaGLViewport.debug_paint_ms(
        _View(7, _Overlay(1.25, 7)))
    assert fresh['label_overlay_ms'] == 1.25
    assert fresh['label_overlay_paint_count'] == 7
    stale = KenformaGLViewport.debug_paint_ms(
        _View(8, _Overlay(1.25, 7)))
    assert 'label_overlay_ms' not in stale

    matched = _frame._as_sustained_row({
        'paint_ms': 40.0,
        'paint_index': 3,
        'label_overlay_ms': 1.25,
        'label_overlay_paint_count': 3,
    })
    assert matched['label_overlay_ms'] == 1.25
    dropped = _frame._as_sustained_row({
        'paint_ms': 40.0,
        'paint_index': 9,
        'label_overlay_ms': 1.25,
        'label_overlay_paint_count': 3,
    })
    assert 'label_overlay_ms' not in dropped
    unstamped = _frame._as_sustained_row({
        'paint_ms': 40.0,
        'paint_index': 9,
        'label_overlay_ms': 1.25,
    })
    assert 'label_overlay_ms' not in unstamped

    source = Path(overlay_mod.__file__).read_text(encoding='utf-8')
    body = source.split('def paintEvent', 1)[1].split('\n    def ', 1)[0]
    assert 'os.environ' not in body
    assert '_gl_debug_enabled' in body


def test_sustained_verdict_uses_the_real_viewport_api(monkeypatch):
    """run_sustained, accounting, wall, and throttle from the viewport.

    GL is mocked. The widget is not constructed: offscreen aborts on
    QOpenGLWidget. The methods are the ones on KenformaGLViewport.
    """
    gl = _pyopengl()
    from kenforma.ui.gl.viewport import KenformaGLViewport

    monkeypatch.setattr(gl, 'glFinish', lambda: None)

    view = _ViewportApi()
    view._sustained_remaining = 0
    view._paint_count = 0
    view._gpu_timing_mode = None
    view._gpu_timing_method = None
    view._gpu_fallback_reason = None
    view._last_draw_ms = None
    view._frame_times_ms = []
    view._gpu_times_ms = []
    view._gpu_wait_ms = []
    view._gpu_draw_times_ms = []
    view._frame_records = []
    view._debug_paint_ms = {}
    view._gpu_results_late = 0
    view._gpu_results_dropped = 0
    view.updates = 0

    def _update():
        view.updates += 1

    view.update = _update
    view.makeCurrent = lambda: None
    view.doneCurrent = lambda: None
    view._paint_frame = lambda: None

    def _stamp(cpu_ms, gpu_ms, wait_ms, draw_ms=None):
        KenformaGLViewport._record_frame_time(view, 1.6, 101.3, 0.2, 80.0)

    view._record_frame_time = _stamp
    # Paint's own clocks would make wall a few microseconds. Hold the
    # viewport clock so wall_ms_per_frame equals the mocked GPU time.
    # The timed section reads perf_counter once to start, four times
    # inside each paintGL, and once after the last paint. That is
    # 4*n+1 steps. Warm-up reads the same clock and is then discarded.
    n_frames = 4
    steps = 4 * n_frames + 1
    step_s = 101.3 * n_frames / (steps * 1000.0)
    ticks = {'n': 0}

    def perf_counter():
        ticks['n'] += 1
        return 1000.0 + ticks['n'] * step_s

    monkeypatch.setattr(
        'kenforma.ui.gl.viewport.time.perf_counter', perf_counter)
    result = _frame.orbit_frames(
        view, None, n_frames, 1.0, drive='sustained', warmup_s=0.0)

    assert view.updates == 0
    assert len(result['rows']) == 4
    assert result['wall_ms_per_frame'] == view.wall_ms_per_frame()
    assert result['rows'][0]['paint_ms'] == 101.3
    assert result['rows'][0]['gpu_ms'] == 101.3
    assert result['rows'][0]['throttle_ms'] == 0.0
    reads = _frame.sustained_query_reads(view)
    assert reads == {
        'mode': 'nonblocking',
        'wait_label': None,
        'late': 0,
        'dropped': 0,
    }
    try:
        _frame.sustained_query_reads(object())
    except RuntimeError as exc:
        assert 'gpu_query_accounting' in str(exc)
    else:
        raise AssertionError('missing gpu_query_accounting did not fail')
    summary = _frame.run_summary(result)
    # The orbit mock does not sample the GPU. A row with no clock is
    # not coverage, so stamp a sustained P4 clock before the verdict.
    for row in result['rows']:
        row['clock'] = _clock('P4', 0.85 * 3090.0)
    verdict = _frame.classify_bottleneck(
        gpu_full=summary['gpu_ms']['median'],
        gpu_half=36.2,
        pixel_ratio=4.0,
        cpu_ms=summary['cpu_ms']['median'],
    )
    emitted = _frame.emit_bottleneck(
        verdict,
        result['rows'],
        drive='sustained',
        environment={
            'isExposed': True,
            'swapInterval': 0,
            'effectiveSwapInterval': 0,
        },
        query_reads=reads,
        wall_ms_per_frame=result['wall_ms_per_frame'],
        paint_ms=summary['paint_ms']['median'],
        gl_debug=False,
    )
    assert verdict['verdict'] == 'fragment'
    assert emitted['bottleneck']['verdict'] == 'fragment'
    assert emitted['verdict_reason'] is None
    # The wall the viewport computed has to be the gate input. A clock
    # that drifted off the mocked 101.3 ms fails here rather than
    # silently using another number.
    assert math.isclose(result['wall_ms_per_frame'], 101.3, rel_tol=0, abs_tol=1e-6)


def test_help_names_the_run_conditions():
    text = _frame._build_parser().format_help()
    assert '__GL_SYNC_TO_VBLANK=0' in text
    assert 'foreground and unoccluded' in text
    assert 'AC power' in text


def test_smi_query_field_order_matches_the_parser():
    """The query list and the parser indexes are one contract.

    Changing the ``nvidia-smi`` field list without the parser, or the
    parser indexes without the query, fails this test.
    """
    query = next(
        part for part in _frame.smi_loop_command()
        if part.startswith('--query-gpu='))
    fields = query.split('=', 1)[1].split(',')
    assert fields == [
        'pstate', 'clocks.gr', 'clocks.mem',
        'clocks.max.gr', 'clocks.max.mem',
        'clocks_event_reasons.gpu_idle',
        'clocks_event_reasons.hw_slowdown',
        'clocks_event_reasons.sw_power_cap',
    ]
    got = _frame.parse_nvidia_smi_line('P4, 111, 222, 333, 444\n')
    assert [got['pstate'], got['clocks_gr_mhz'], got['clocks_mem_mhz'],
            got['clocks_gr_max_mhz'], got['clocks_mem_max_mhz']] == [
                'P4', 111.0, 222.0, 333.0, 444.0]
    assert got['clock_reasons'] == {
        'gpu_idle': None, 'hw_slowdown': None, 'sw_power_cap': None,
    }


def test_graphics_clock_ratio_accepts_any_pstate():
    """P4 at 85% of max is a full clock. P-state is not the gate."""
    max_gr = 3090.0
    at_85 = _frame.parse_nvidia_smi_line(
        f'P4, {0.85 * max_gr}, 7000, {max_gr}, 8000\n')
    at_70 = _frame.parse_nvidia_smi_line(
        f'P4, {0.70 * max_gr}, 7000, {max_gr}, 8000\n')
    at_50 = _frame.parse_nvidia_smi_line(
        f'P4, {0.50 * max_gr}, 7000, {max_gr}, 8000\n')
    at_max = _frame.parse_nvidia_smi_line(
        f'P0, {max_gr}, 7000, {max_gr}, 8000\n')
    assert _frame.frame_at_full_clocks(at_85) is True
    # 70% used to fail the 80% floor. It is above 60%, so it passes.
    assert _frame.frame_at_full_clocks(at_70) is True
    assert _frame.frame_at_full_clocks(at_50) is False
    assert _frame.frame_at_full_clocks(at_max) is True
    # No clocks.max.gr column: the sample cannot say. It is not a
    # rejection and it is not a pass.
    missing_max = _frame.parse_nvidia_smi_line('P4, 2626, 7000\n')
    assert missing_max['clocks_gr_max_mhz'] is None
    assert _frame.frame_at_full_clocks(missing_max) is None
    assert _frame.frame_at_full_clocks({
        'status': 'ok', 'pstate': 'P0', 'clocks_gr_mhz': max_gr,
    }) is None


def _sustained_view(sections=None):
    class _Records(list):
        wall_ms_per_frame = 40.0

    class _View:
        def reset_frame_times(self):
            return None

        def run_sustained(self, n, warmup_s):
            return _Records([{
                'paint_ms': 40.0,
                'cpu_ms': 1.0,
                'gpu_ms': 40.0,
                'throttle_ms': 0.0,
                'wait_ms': 0.1,
                't': 1.0,
            }])

        def framebuffer_size(self):
            return (1280, 720)

        @property
        def last_tier_counts(self):
            return {
                'traced': 24, 'bricked': 0, 'skipped': 6, 'other': 0,
            }

        def debug_paint_ms(self):
            return dict(sections or {})

    return _View()


def test_default_sustained_drive_records_tiers_pixels_and_compares():
    full = _frame.orbit_frames(_sustained_view(), None, 1, 1.0)
    half = _frame.orbit_frames(_sustained_view(), None, 1, 1.0)
    assert full['drive_mode'] == 'sustained'
    assert half['drive_mode'] == 'sustained'
    summary = _frame.run_summary(full)
    assert summary['last_tier_counts'] == {
        'traced': 24, 'bricked': 0, 'skipped': 6, 'other': 0,
    }
    assert summary['instances'] == 30
    assert summary['pixels'] == 1280 * 720
    compared = _frame.frames_trace_same(full['rows'], half['rows'])
    assert compared['compared'] is True
    assert compared['same'] is True


def test_sustained_rows_include_debug_paint_sections():
    view = _sustained_view({'upload_ms': 2.5, 'cull_tier_ms': 0.4})
    result = _frame.orbit_frames(view, None, 1, 1.0, drive='sustained')
    assert result['rows'][0]['upload_ms'] == 2.5
    assert result['rows'][0]['cull_tier_ms'] == 0.4
    summary = _frame.run_summary(result)
    assert summary['upload_ms']['median'] == 2.5


def test_p4_laptop_clocks_print_a_bottleneck():
    """Recorded smi lines at P4 and 85% of max still emit a verdict."""
    max_gr = 3090.0
    line = f'P4, {0.85 * max_gr}, 7000, {max_gr}, 8000\n'
    clock = _frame.parse_nvidia_smi_line(line)
    assert clock['pstate'] == 'P4'
    assert _frame.frame_at_full_clocks(clock) is True
    rows = []
    for i in range(4):
        rows.append({
            't': 1000.0 + i,
            'drive': 'sustained',
            'cpu_ms': 1.6,
            'gpu_ms': 101.3,
            'paint_ms': 101.3,
            'wait_ms': 0.2,
            'throttle_ms': 1.0,
            'tiers': {
                'traced': 24, 'bricked': 0, 'skipped': 6, 'other': 0,
            },
            'framebuffer': [1280, 720],
        })
    _frame.stamp_rows_with_clocks(rows, [{'t': 999.0, **clock}])
    assert rows[0]['clock']['pstate'] == 'P4'
    verdict = _frame.classify_bottleneck(
        gpu_full=101.3, gpu_half=36.2, pixel_ratio=4.0, cpu_ms=1.6,
    )
    assert verdict['verdict'] == 'fragment'
    emitted = _frame.emit_bottleneck(
        verdict, rows, drive='sustained',
        environment={
            'isExposed': True, 'swapInterval': 0,
            'effectiveSwapInterval': 0,
        },
        query_reads={'mode': 'nonblocking', 'dropped': 0, 'late': 8},
        wall_ms_per_frame=101.3, paint_ms=101.3, gpu_ms=101.3,
        wait_ms=0.2, gl_debug=False,
    )
    assert emitted['bottleneck']['verdict'] == 'fragment'
    assert emitted['verdict_line'] is None
    text = _frame.one_screen({
        'representative': True,
        'painted': True,
        'platform': 'xcb',
        'gl': {'renderer': 'NVIDIA'},
        'drive_mode': 'sustained',
        'drive_label': 'sustained: paintGL back to back, no swap',
        'full': {
            'drive': 'sustained',
            'timeouts': 0,
            'framebuffer': [1280, 720],
            'gpu_ms': {'min': 101.3, 'median': 101.3, 'p95': 101.3, 'n': 4},
            'cpu_ms': {'median': 1.6, 'n': 4},
            'wait_ms': {'median': 0.2, 'n': 4},
            'paint_ms': {'median': 101.3, 'n': 4},
            'wall_ms_per_frame': 101.3,
            'last_tier_counts': rows[0]['tiers'],
            'instances': 30,
        },
        'half': {
            'framebuffer': [640, 360],
            'gpu_ms': {'median': 36.2, 'n': 4},
        },
        'full_rows': rows,
        'clocks': {'backend': 'nvidia-smi'},
        'clock_guard': emitted['clock_guard'],
        'bottleneck': emitted['bottleneck'],
        'query_reads': {
            'mode': 'nonblocking', 'dropped': 0, 'late': 8,
            'late_scope': 'not a sustained gate',
        },
        'display': {'refresh_hz': 60.0, 'swap_interval': 0},
        'fps_readout': {
            'counts': '1000 / gpu_median_ms',
            'references': ['fps_from_gpu_median_ms'],
            'reading_of_15': '',
        },
    })
    assert 'bottleneck: fragment' in text
    assert 'clocks not sustained' not in text
    assert 'clocks unknown' not in text
    assert 'verdict withheld' not in text
    assert 'gr/max median 0.850 p10 0.850' in text
    assert 'usable 4/4' in text


def test_clock_event_reasons_count_idle_and_slowdown_not_power_cap():
    """gpu_idle and hw_slowdown are bad. sw_power_cap is not."""
    max_gr = 3090.0
    gr = 0.85 * max_gr

    def row(idle, slow, cap, graphics=gr):
        return (
            f'P4, {graphics}, 7000, {max_gr}, 8000, '
            f'{idle}, {slow}, {cap}\n'
        )

    idle = _frame.parse_nvidia_smi_line(row('Active', 'Not Active', 'Not Active'))
    assert idle['clock_reasons'] == {
        'gpu_idle': True, 'hw_slowdown': False, 'sw_power_cap': False,
    }
    assert _frame.frame_at_full_clocks(idle) is False

    slow = _frame.parse_nvidia_smi_line(row('Not Active', 'Active', 'Active'))
    assert slow['clock_reasons']['hw_slowdown'] is True
    assert slow['clock_reasons']['sw_power_cap'] is True
    assert _frame.frame_at_full_clocks(slow) is False

    cap = _frame.parse_nvidia_smi_line(
        row('Not Active', 'Not Active', 'Active', graphics=0.77 * max_gr))
    assert cap['clock_reasons']['sw_power_cap'] is True
    assert _frame.frame_at_full_clocks(cap) is True
    guard = _frame.clock_guard(_rows([cap] * 10))
    assert guard['trustworthy'] is True
    assert guard['line'] is None

    # A power cap does not excuse a clock under the 0.6 floor.
    low_cap = _frame.parse_nvidia_smi_line(
        row('Not Active', 'Not Active', 'Active', graphics=0.50 * max_gr))
    assert _frame.frame_at_full_clocks(low_cap) is False

    # Idle is bad even when the ratio itself is missing.
    idle_only = {
        'status': 'ok',
        'pstate': 'P8',
        'clock_reasons': {
            'gpu_idle': True, 'hw_slowdown': None, 'sw_power_cap': None,
        },
    }
    assert _frame.frame_at_full_clocks(idle_only) is False


def test_nvml_reason_mask_and_smi_prefix_fallback():
    from types import SimpleNamespace

    event = SimpleNamespace(
        nvmlClocksEventReasonGpuIdle=0x1,
        nvmlClocksEventReasonHwSlowdown=0x8,
        nvmlClocksEventReasonSwPowerCap=0x4,
    )
    assert _frame.clock_reasons_from_mask(0x1 | 0x4, event) == {
        'gpu_idle': True, 'hw_slowdown': False, 'sw_power_cap': True,
    }
    throttle = SimpleNamespace(
        nvmlClocksThrottleReasonGpuIdle=0x1,
        nvmlClocksThrottleReasonHwSlowdown=0x8,
        nvmlClocksThrottleReasonSwPowerCap=0x4,
    )
    assert _frame.clock_reasons_from_mask(0x8, throttle)['hw_slowdown'] is True
    # No names on the module: the stable bits still decode.
    assert _frame.clock_reasons_from_mask(0x8, object())['hw_slowdown'] is True

    calls = []

    def run_throttle(argv, **_kwargs):
        calls.append(argv[1])
        if 'clocks_event_reasons' in argv[1]:
            return SimpleNamespace(returncode=1, stdout='', stderr='not a valid field')
        return SimpleNamespace(
            returncode=0,
            stdout='P4, 2400, 7000, 3090, 8000, Not Active, Not Active, Active\n',
            stderr='',
        )

    assert _frame.probe_smi_reason_prefix(run=run_throttle) == 'clocks_throttle_reasons'
    assert any('clocks_throttle_reasons.sw_power_cap' in part for part in calls)
    query = _frame.smi_loop_command('clocks_throttle_reasons')[1]
    assert 'clocks_throttle_reasons.gpu_idle' in query
    assert 'clocks_event_reasons' not in query

    def run_none(argv, **_kwargs):
        raise OSError('nvidia-smi missing')

    assert _frame.probe_smi_reason_prefix(run=run_none) is None
    bare = _frame.smi_loop_command(None)[1]
    assert 'clocks_event_reasons' not in bare
    assert 'clocks_throttle_reasons' not in bare
    assert bare.endswith('clocks.max.gr,clocks.max.mem') or (
        'clocks.max.mem' in bare and 'gpu_idle' not in bare)


def test_thin_clock_coverage_prints_clocks_unknown():
    """Under half the frames usable: the page withholds, with counts."""
    rows = _rows([{'status': 'unavailable'}] * 6 + [_clock('P4', 0.85 * 3090.0)] * 4)
    guard = _frame.clock_guard(rows)
    assert guard['usable_frames'] == 4
    assert guard['recorded_frames'] == 10
    assert guard['trustworthy'] is False
    assert guard['line'] == 'clocks unknown: 4/10 usable, verdict withheld'
    text = _frame.one_screen({
        'representative': True,
        'painted': True,
        'platform': 'xcb',
        'gl': {'renderer': 'NVIDIA'},
        'full': {
            'drive': 'sustained',
            'timeouts': 0,
            'framebuffer': [1280, 720],
            'gpu_ms': {'median': 101.3, 'n': 10},
            'cpu_ms': {'median': 1.6, 'n': 10},
        },
        'half': {'gpu_ms': {'median': 36.2, 'n': 10}},
        'full_rows': rows,
        'clocks': {'backend': 'nvidia-smi'},
        'clock_guard': guard,
        'bottleneck': None,
        'display': {'refresh_hz': 60.0, 'swap_interval': 0},
        'fps_readout': {
            'counts': '1000 / gpu_median_ms',
            'references': ['fps_from_gpu_median_ms'],
            'reading_of_15': '',
        },
    })
    assert 'clocks unknown: 4/10 usable, verdict withheld' in text
    assert 'bottleneck:' not in text


def test_nvidia_smi_csv_parses_pstate_and_clocks():
    got = _frame.parse_nvidia_smi_line('P8, 502, 405, 3090, 7001\n')
    assert got['status'] == 'ok'
    assert got['pstate'] == 'P8'
    assert got['clocks_gr_mhz'] == 502.0
    assert got['clocks_gr_max_mhz'] == 3090.0
    assert got['clocks_mem_mhz'] == 405.0
    missing = _frame.parse_nvidia_smi_line('')
    assert missing['status'] == 'unavailable'


def test_paint_debug_clock_uses_the_cached_flag(monkeypatch):
    from kenforma.ui.gl import viewport as vp
    monkeypatch.setattr(vp, '_gl_debug_enabled', lambda: False)
    assert vp._paint_debug_clock() is vp._NO_PAINT_DEBUG
    monkeypatch.setattr(vp, '_gl_debug_enabled', lambda: True)
    clock = vp._paint_debug_clock()
    assert isinstance(clock, vp._PaintDebug)
    # The clock itself must not read the environment on each paint.
    source = Path(vp.__file__).read_text(encoding='utf-8')
    body = source.split('def _paint_debug_clock', 1)[1].split('\ndef ', 1)[0]
    assert 'os.environ' not in body
    assert 'imported_mesh_ms' in source
    assert "section('overlay_ms')" not in source


def test_sustained_pass_stamps_each_frame_onto_its_smi_sample():
    """240 frames over several samples must not share one timestamp.

    ``usable`` counts frames whose joined clock is a real sample. An
    unavailable reading in the stream is not one of those frames.
    """
    frames = 240
    wall_ms = 100.0
    now = time.time()

    class _Records(list):
        wall_ms_per_frame = wall_ms

    class _View:
        def reset_frame_times(self):
            return None

        def run_sustained(self, n, warmup_s):
            return _Records([
                {
                    'gpu_ms': 16.0,
                    'paint_ms': 16.0,
                    'cpu_ms': 1.0,
                    'throttle_ms': 0.0,
                }
                for _ in range(n)
            ])

    span_s = (frames - 1) * wall_ms / 1000.0
    grs = (2000.0, 2300.0, 2500.0, 2700.0, 2800.0)
    samples = []
    stamp = now - span_s - 1.0
    index = 0
    while stamp <= now + 2.0:
        samples.append({
            't': stamp,
            'status': 'ok',
            'pstate': 'P4',
            'clocks_gr_mhz': grs[index % len(grs)],
            'clocks_gr_max_mhz': 3090.0,
            'backend': 'nvidia-smi',
        })
        index += 1
        stamp += 0.5
    samples.append({
        't': now - span_s * 0.5,
        'status': 'unavailable',
        'backend': 'nvidia-smi',
    })

    class _Sampler:
        pass

    sampler = _Sampler()
    sampler.samples = samples
    result = _frame.orbit_frames(
        _View(), None, frames, 1.0, drive='sustained', warmup_s=0.0,
        sampler=sampler,
    )
    rows = result['rows']
    assert len(rows) == frames
    assert len({row['t'] for row in rows}) > 1
    guard = _frame.clock_guard(rows)
    real = sum(
        1 for row in rows
        if _frame.frame_at_full_clocks(row.get('clock')) is not None
    )
    assert real == frames
    assert guard['usable_frames'] == real
    assert guard['recorded_frames'] == frames
    joined = {
        row['clock']['t']
        for row in rows
        if (row.get('clock') or {}).get('status') == 'ok'
    }
    assert len(joined) > 1
    assert guard['gr_over_max_median'] != guard['gr_over_max_p10']
