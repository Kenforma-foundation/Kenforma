"""
tests/test_gpu_step_histogram.py
================================
Tests for ``kenforma.gpu.step_histogram`` — the pure half of the
steps-per-ray instrumentation (Phase R1 stage 0).

Why this is worth testing without a GPU
---------------------------------------
The GL half is a framebuffer read: render one frame with ``uDebugMode``
set, ``glReadPixels`` it back. Everything that can be *wrong* is in the
interpretation — the shader writes ``steps - 1`` so that 1..256 fits in a
byte, and an off-by-one here would misreport how close the tracer runs to
its budget, which is the single number the stage-1 decision turns on. So
the encoding is pinned on both sides: these tests own the decode, and
``TestTheShaderWritesWhatThisModuleReads`` checks the shader still writes
what they assume.

Nothing here needs CUDA, a display, or PyOpenGL.
"""

from __future__ import annotations

import numpy as np
import pytest

from kenforma.gpu.step_histogram import (
    MAX_STEPS,
    StepStats,
    format_report,
    histogram,
    summarise,
)


def _frame(steps, hits=None):
    """A debug framebuffer with the given per-ray step counts.

    Written the way the shader writes it: red is ``steps - 1``, green is
    the hit flag. Tests state step counts in the units a reader thinks
    in (1..256), and this does the encoding once.
    """
    steps = np.asarray(steps, dtype=np.int32).ravel()
    if hits is None:
        hits = np.ones_like(steps, dtype=bool)
    rgba = np.zeros((steps.size, 4), dtype=np.uint8)
    rgba[:, 0] = (steps - 1).astype(np.uint8)
    rgba[:, 1] = np.where(np.asarray(hits).ravel(), 255, 0)
    rgba[:, 3] = 255
    return rgba


class TestTheOffByOne:
    """The encoding is the whole risk. 256 possible step counts do not
    fit in a byte if the first one is 1, so the shader subtracts one."""

    def test_one_step_decodes_as_one(self):
        assert summarise(_frame([1])).max == 1

    def test_the_cap_decodes_as_the_cap(self):
        assert summarise(_frame([MAX_STEPS])).max == MAX_STEPS

    def test_the_cap_is_the_largest_representable_value(self):
        """If MAX_STEPS ever exceeds 256 this encoding silently wraps,
        and the histogram would report short rays. Fail loudly instead."""
        assert MAX_STEPS <= 256

    def test_a_ray_at_the_cap_is_counted_as_at_the_cap(self):
        s = summarise(_frame([MAX_STEPS, 10, 10, 10]))
        assert s.at_cap == 1
        assert s.at_cap_fraction == pytest.approx(0.25)

    def test_a_ray_one_short_of_the_cap_is_not(self):
        assert summarise(_frame([MAX_STEPS - 1])).at_cap == 0


class TestHitsAndMisses:
    """Separated because they mean different things: a miss at the cap is
    budget spent marching through empty space, which an early exit
    reclaims for free; a hit at the cap is geometry the tracer could not
    resolve."""

    def test_the_green_channel_splits_them(self):
        s = summarise(_frame([5, 5, 5, 5], hits=[True, True, False, False]))
        assert (s.hits, s.misses) == (2, 2)
        assert s.hit_fraction == pytest.approx(0.5)

    def test_hits_and_misses_cover_every_ray(self):
        s = summarise(_frame(range(1, 33), hits=[True, False] * 16))
        assert s.hits + s.misses == s.rays == 32


class TestTheStatistics:

    def test_mean_median_and_p95(self):
        s = summarise(_frame(list(range(1, 101))))
        assert s.rays == 100
        assert s.mean == pytest.approx(50.5)
        assert s.median == 50            # numpy's 50.5 truncated to int
        assert s.p95 == 95
        assert s.max == 100

    def test_a_uniform_frame_has_no_spread(self):
        s = summarise(_frame([42] * 64))
        assert (s.mean, s.median, s.p95, s.max) == (42.0, 42, 42, 42)

    def test_an_empty_frame_is_not_a_division_by_zero(self):
        s = summarise(np.zeros((0, 4), dtype=np.uint8))
        assert s.rays == 0
        assert s.hit_fraction == 0.0
        assert s.at_cap_fraction == 0.0


class TestTheHistogram:

    def test_it_has_one_bucket_per_representable_step_count(self):
        assert histogram(_frame([1])).shape == (256,)

    def test_bucket_i_means_i_plus_one_steps(self):
        h = histogram(_frame([1, 1, 1, 7]))
        assert h[0] == 3        # three rays of 1 step
        assert h[6] == 1        # one ray of 7 steps
        assert h.sum() == 4

    def test_the_counts_sum_to_the_ray_count(self):
        s = summarise(_frame(np.random.randint(1, 257, size=1000)))
        assert int(s.counts.sum()) == s.rays == 1000


class TestShapesItAccepts:
    """The viewport hands over an (h, w, 4) array; a caller with a flat
    readback should not have to know that."""

    def test_a_two_dimensional_image(self):
        img = _frame([3] * 12).reshape(3, 4, 4)
        assert summarise(img).rays == 12

    def test_a_flat_buffer(self):
        assert summarise(_frame([3] * 12).ravel()).rays == 12

    def test_raw_bytes_from_a_readback(self):
        assert summarise(bytearray(_frame([3] * 8).tobytes())).rays == 8


class TestTheReport:

    def test_it_names_the_things_a_reader_needs(self):
        text = format_report(summarise(_frame([1, 2, 3, MAX_STEPS])))
        assert 'rays' in text
        assert 'steps/ray' in text
        assert 'at the cap' in text

    def test_the_label_is_included(self):
        assert 'starfighter' in format_report(summarise(_frame([4])),
                                              label='starfighter')

    def test_an_empty_frame_says_so_rather_than_printing_zeros(self):
        text = format_report(summarise(np.zeros((0, 4), dtype=np.uint8)))
        assert 'no rays' in text

    def test_every_ray_appears_in_some_bin(self):
        """A binned histogram that drops the last bucket would understate
        exactly the tail the measurement exists to find."""
        stats = summarise(_frame(list(range(1, MAX_STEPS + 1))))
        text = format_report(stats, bins=8)
        rows = [ln for ln in text.splitlines() if ln.strip()[:1].isdigit()]
        total = sum(int(ln.split()[1].replace(',', '')) for ln in rows)
        assert total == MAX_STEPS

    def test_the_last_bin_reaches_the_cap(self):
        text = format_report(summarise(_frame([MAX_STEPS])), bins=8)
        assert f'-{MAX_STEPS}' in text

    def test_it_does_not_crash_on_a_single_ray(self):
        assert format_report(summarise(_frame([1])))


class TestTheShaderWritesWhatThisModuleReads:
    """Both halves of the encoding, checked against each other. If the
    shader stops subtracting one, or writes the count somewhere other
    than red, this module keeps returning plausible numbers that are
    wrong — which is the failure mode a benchmark cannot afford."""

    @staticmethod
    def _debug_branch() -> str:
        from kenforma.ui.gl.shaders import _FRAG_TEMPLATE
        i = _FRAG_TEMPLATE.index('uDebugMode == 1')
        return _FRAG_TEMPLATE[i:i + 400]

    def test_the_shader_has_a_debug_mode(self):
        from kenforma.ui.gl.shaders import _FRAG_TEMPLATE
        assert 'uniform int   uDebugMode;' in _FRAG_TEMPLATE

    def test_it_writes_steps_minus_one(self):
        assert 'primary_steps - 1' in self._debug_branch()

    def test_it_normalises_by_255(self):
        assert '255.0' in self._debug_branch()

    def test_the_hit_flag_goes_in_green(self):
        """fragColor = vec4(red, green, ...) — the hit test is the second
        component, which is what summarise() reads."""
        body = self._debug_branch()
        body = body[body.index('fragColor'):]
        assert 't < 0.0 ? 0.0 : 1.0' in body
        assert body.index('t < 0.0') > body.index('clamp(primary_steps - 1')

    def test_the_counted_march_is_the_shipping_march(self):
        """A debug instrument that walks a different loop from the one
        being shipped measures the instrument, and one that marches a
        second time measures a second frame. ``main`` calls
        ``march_counted`` once and the debug branch reads that count.

        The function holds two loops, split by the clip uniform: the
        no-section loop and the section loop. One of them runs. The
        idle compile folds the uniform off and deletes the other.
        """
        from kenforma.ui.gl.shaders import _FRAG_TEMPLATE
        primary = _FRAG_TEMPLATE[
            _FRAG_TEMPLATE.index('float march_counted'):
            _FRAG_TEMPLATE.index('float marchThroughTransparent')]
        assert primary.count('for (int i = 0; i < MAX_STEPS; i++)') == 2
        assert 'if (uClipEnabled == 0)' in primary
        assert primary.count('steps = i + 1;') == 2

        main = _FRAG_TEMPLATE[_FRAG_TEMPLATE.index('void main()'):]
        assert main.count('march_counted(ro, rd') == 1
        assert main.index('march_counted(ro, rd') < main.index('uDebugMode')

    def test_the_secondary_march_is_not_counted(self):
        """marchThroughTransparent has its own loop and the debug mode
        does not see it, so a transparent scene's totals are primary rays
        only. Pinned so the report's wording stays true rather than
        quietly over-claiming."""
        from kenforma.ui.gl.shaders import _FRAG_TEMPLATE
        secondary = _FRAG_TEMPLATE[
            _FRAG_TEMPLATE.index('float marchThroughTransparent'):]
        body = secondary[:secondary.index('\n}')]
        assert 'for (int i = 0; i < MAX_STEPS; i++)' in body
        assert 'march_counted' not in body

    def test_the_cap_matches(self):
        from kenforma.ui.gl.shaders import _FRAG_TEMPLATE
        assert f'MAX_STEPS = {MAX_STEPS};' in _FRAG_TEMPLATE


class TestStepStatsIsInert:

    def test_it_is_frozen(self):
        s = summarise(_frame([2]))
        with pytest.raises(Exception):
            s.rays = 99

    def test_its_repr_does_not_dump_256_counts(self):
        assert 'counts' not in repr(summarise(_frame([2])))


def test_stepstats_is_importable_without_pyopengl():
    """The module is imported by the benchmark's report path and by the
    tests; it must not drag in the GL stack."""
    import kenforma.gpu.step_histogram as m
    assert 'OpenGL' not in getattr(m, '__dict__', {})
    assert StepStats is m.StepStats
