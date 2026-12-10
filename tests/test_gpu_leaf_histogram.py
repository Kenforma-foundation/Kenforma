"""
tests/test_gpu_leaf_histogram.py
================================
Leaf SDF evaluations per ray — the one number that settles stage 1's
diagnosis.

What was open
-------------
The box-distance bound made the starfighter 1.33x faster. A proxy in
``tests/test_bvh.py`` counted leaf evaluations falling 2.34x. Section 7
of docs/phase-r1-renderer-design.md inferred from those that leaf SDF
work is about a quarter of the frame, against about 0.7 from counting
operations, and recorded the disagreement as unresolved with warp
divergence in the unrolled ``_bvh_dispatch`` chain as the hypothesis.

The counter this file interprets answers it. The counts are pure shader
arithmetic, so the *ratio* between two runs is the same on any driver
and settles without a GPU; only the share of frame time needs the card.

What is checked here
--------------------
The decode, the statistics, and the encoding round trip — everything
that can be wrong about the interpretation. The GL half is a framebuffer
read and a uniform, and neither is testable in the cloud tier.
"""

from __future__ import annotations

import numpy as np
import pytest

from kenforma.gpu import leaf_histogram as lh


def _frame(counts, hits=None):
    """A debug framebuffer carrying these per-ray counts."""
    counts = np.asarray(counts, dtype=np.int64)
    if hits is None:
        hits = np.ones(counts.shape, dtype=bool)
    rgba = np.zeros((counts.size, 4), dtype=np.uint8)
    rgba[:, 0] = counts & 0xFF
    rgba[:, 1] = (counts >> 8) & 0xFF
    rgba[:, 2] = np.where(np.asarray(hits).ravel(), 255, 0)
    rgba[:, 3] = 255
    return rgba


class TestTheEncoding:
    """Sixteen bits, because a byte would wrap the busiest rays onto the
    quietest — the one failure that would invert the answer. Measured on
    the starfighter, the worst ray evaluates 2 249 leaves."""

    @pytest.mark.parametrize('n', [0, 1, 254, 255, 256, 2249, 65534, 65535])
    def test_the_round_trip_is_exact(self, n):
        r, g = lh.encode(n)
        assert int(lh.decode(np.array([[r, g, 255, 255]]))[0]) == n

    def test_a_byte_would_not_have_been_enough(self):
        """2 249 is what the starfighter's worst ray actually did."""
        assert 2249 > 255
        assert int(lh.decode(_frame([2249]))[0]) == 2249

    def test_the_ceiling_saturates_rather_than_wrapping(self):
        r, g = lh.encode(lh.MAX_COUNT + 5000)
        assert (r, g) == (255, 255)

    def test_a_negative_count_cannot_be_encoded(self):
        assert lh.encode(-3) == (0, 0)

    def test_the_low_byte_is_red_and_the_high_byte_green(self):
        """Pinned because the shader writes it the other way round just
        as easily, and the two are only wrong together at large counts —
        which is where it matters."""
        assert lh.encode(256) == (0, 1)
        assert lh.encode(1) == (1, 0)


class TestTheStatistics:

    def test_an_empty_frame_is_zeros_not_a_crash(self):
        stats = lh.summarise(np.zeros((0, 4), dtype=np.uint8))
        assert stats.rays == 0 and stats.total == 0

    def test_the_total_is_the_whole_frame(self):
        stats = lh.summarise(_frame([10, 20, 30]))
        assert stats.total == 60
        assert stats.mean == pytest.approx(20.0)

    def test_hits_and_misses_are_reported_apart(self):
        """A missing ray's leaf evaluations are wasted work — nothing was
        there — and the bound is aimed at them, so they are the column
        that should move most."""
        stats = lh.summarise(_frame([100, 100, 10, 10],
                                    hits=[True, True, False, False]))
        assert stats.hits == 2 and stats.misses == 2
        assert stats.hit_mean == pytest.approx(100.0)
        assert stats.miss_mean == pytest.approx(10.0)

    def test_all_misses_does_not_divide_by_zero(self):
        stats = lh.summarise(_frame([5, 7], hits=[False, False]))
        assert stats.hit_mean == 0.0
        assert stats.miss_mean == pytest.approx(6.0)

    def test_percentiles_land_where_they_should(self):
        stats = lh.summarise(_frame(list(range(1, 101))))
        assert stats.median == 50
        assert stats.p95 >= 95
        assert stats.max == 100

    def test_saturation_is_flagged_not_hidden(self):
        """A summary built from wrapped counts would report the busiest
        rays as the quietest. It has to say so."""
        stats = lh.summarise(_frame([lh.MAX_COUNT, 10]))
        assert stats.at_cap == 1
        assert stats.saturated

    def test_a_normal_frame_is_not_flagged(self):
        assert not lh.summarise(_frame([2249, 42])).saturated

    def test_the_hit_fraction(self):
        stats = lh.summarise(_frame([1, 1, 1, 1], hits=[1, 0, 0, 0]))
        assert stats.hit_fraction == pytest.approx(0.25)


class TestTheReport:

    def test_a_scene_with_no_bvh_says_so(self):
        """Below the BVH threshold a flat union is emitted, there is no
        _bvh_leaf, and the honest count is zero. A silent zero would read
        as a suspiciously efficient frame."""
        out = lh.format_report(lh.summarise(_frame([0, 0, 0])))
        assert 'no BVH' in out

    def test_a_saturated_frame_warns(self):
        out = lh.format_report(lh.summarise(_frame([lh.MAX_COUNT])))
        assert 'lower bound' in out

    def test_the_numbers_reach_the_report(self):
        out = lh.format_report(lh.summarise(_frame([10, 30])))
        assert '40' in out and 'mean 20.0' in out

    def test_no_rays_prints_something(self):
        assert 'no rays' in lh.format_report(
            lh.summarise(np.zeros((0, 4), dtype=np.uint8)))


class TestNodeVisitsAreReportedWithTheLeafCount:
    """``--leaves`` is what printed Lead's 135.0M and 193.3M. The same
    summary has to name TLAS node visits, or a worse tree and a
    culling miss look the same."""

    def test_the_report_names_the_visit_total(self):
        from dataclasses import replace

        from kenforma.bvh import AABB, BVHBuilder, BVHGlslEmitter
        from kenforma.ui.gl.shaders import _FRAG_TEMPLATE
        from kenforma.ui.gl.viewport import KenformaGLViewport

        stats = replace(
            lh.summarise(_frame([10, 30])),
            node_visits=1_584)
        text = lh.format_report(stats)
        assert 'tlas nodes' in text
        assert '1,584' in text
        assert '40' in text
        bare = lh.format_report(lh.summarise(_frame([10, 30])))
        assert 'tlas nodes' not in bare

        assert 'int _nodeVisits;' in _FRAG_TEMPLATE
        assert '_nodeVisits = 0;' in _FRAG_TEMPLATE
        mode = _FRAG_TEMPLATE[_FRAG_TEMPLATE.index('uDebugMode == 5'):]
        mode = mode[:mode.index('return;')]
        assert 'clamp(_nodeVisits, 0, 65535)' in mode
        assert 'float(_nv & 255)' in mode
        assert 'float(_nv >> 8)' in mode

        parts = [(i, AABB(min=[float(i), 0.0, 0.0],
                          max=[float(i) + 0.1, 0.1, 0.1]))
                 for i in range(6)]
        _pre, scene = BVHGlslEmitter(
            BVHBuilder().build(parts), ['return 1.0;'] * 6).emit()
        pop = scene.index('_stk[--_sp]')
        inc = scene.index('_nodeVisits++;')
        reject = scene.index('if (_bd2 > d * d) continue;')
        assert pop < inc < reject

        class _Host:
            def capture_leaf_counts(self):
                return _frame([10, 30])

            def capture_node_visit_counts(self):
                return _frame([100, 200])

        got = KenformaGLViewport.leaf_count_stats(_Host())
        assert got.total == 40
        assert got.node_visits == 300
        assert '300' in lh.format_report(got)
        assert 'tlas nodes' in lh.format_report(got)

    def test_the_node_visit_writer_is_mode_5_not_mode_4(self):
        """Mode 4 is the transparent-pixel fraction (#2596). The
        shipping template must not contain that branch, and the
        visit counter has to be the mode the viewport uploads."""
        from kenforma.ui.gl.shaders import _FRAG_TEMPLATE
        from kenforma.ui.gl.viewport import KenformaGLViewport

        assert 'uDebugMode == 4' not in _FRAG_TEMPLATE
        writer = _FRAG_TEMPLATE[_FRAG_TEMPLATE.index('uDebugMode == 5'):]
        writer = writer[:writer.index('return;')]
        assert '_nodeVisits' in writer
        assert 'clamp(_nodeVisits, 0, 65535)' in writer

        class _Host:
            _debug_steps = False
            _debug_leaf_passes = False
            _debug_leaves = False
            _debug_node_visits = True

        assert KenformaGLViewport._debug_mode_value(_Host()) == 5
        _Host._debug_node_visits = False
        assert KenformaGLViewport._debug_mode_value(_Host()) == 0


class TestTheComparison:
    """The ratio is what stage 1 turns on, and it is pure shader
    arithmetic — the same on llvmpipe and on an RTX."""

    def test_the_ratio_is_before_over_after(self):
        before = lh.summarise(_frame([200] * 10))
        after = lh.summarise(_frame([100] * 10))
        assert '2.00x' in lh.compare(before, after)

    def test_an_empty_run_is_refused_rather_than_divided_by(self):
        empty = lh.summarise(_frame([0, 0]))
        assert 'not computable' in lh.compare(empty, empty)

    def test_the_starfighter_numbers_reproduce_the_measured_ratio(self):
        """The measurement of record, from `--leaves` at 1854x1131:
        263 477 176 evaluations with the bound off, 127 659 524 with it
        on. Pinned so the arithmetic behind the correction in
        docs/phase-r1-renderer-design.md §7 is reproducible rather than
        asserted."""
        text = lh.compare(
            lh.LeafStats(0, 0, 0, 263_477_176, 0.0, 0, 0, 0, 0, 0.0, 0.0),
            lh.LeafStats(0, 0, 0, 127_659_524, 0.0, 0, 0, 0, 0, 0.0, 0.0))
        assert '2.06x' in text


class TestTheInferenceItSettles:
    """Section 7 asked for one number and wrote down the formula it would
    be fed into. The formula was wrong, and this is the arithmetic that
    shows it — kept here rather than in prose so it cannot drift.

    With ``A`` the per-frame cost that K does not touch and ``B`` the
    leaf SDF evaluation it substitutes away, turning the bound on takes
    ``A + B`` to ``A + B/R``. So for ``f = B/(A+B)``

        speedup = 1 / ((1 - f) + f/R)

    Section 7 used ``speedup = 1 + f·(R - 1)``, which agrees only at
    ``f = 1``.
    """

    @staticmethod
    def _share(speedup, ratio):
        return (1 - 1 / speedup) / (1 - 1 / ratio)

    def test_the_two_formulas_agree_only_when_leaves_are_everything(self):
        assert self._share(2.0, 2.0) == pytest.approx(1.0)

    def test_and_disagree_everywhere_else(self):
        """f = 0.5 and R = 2 is a true speedup of 1.33; the old formula
        says 1.5."""
        true_speedup = 1 / ((1 - 0.5) + 0.5 / 2)
        assert true_speedup == pytest.approx(4 / 3)
        assert 1 + 0.5 * (2 - 1) == pytest.approx(1.5)

    def test_the_laptop_share_is_about_half_not_a_quarter(self):
        """1.33x measured on the card, against the 2.06x leaf reduction
        measured offscreen. Section 7's 0.25 came from the wrong formula
        and the proxy's optimistic ratio together."""
        assert self._share(1.33, 2.0639) == pytest.approx(0.48, abs=0.01)

    def test_the_proxy_was_optimistic(self):
        assert 2.34 / 2.0639 == pytest.approx(1.13, abs=0.01)
