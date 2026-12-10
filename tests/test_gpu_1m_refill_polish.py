"""
tests/test_gpu_1m_refill_polish.py
==================================
1M refill host polish after #715 fill/refill.

The compact live TLAS already packs its own ~2k lod buffer.
The full 2N−1 desired-cut / subtree-dead mark is not uploaded.
This file pins that skip-mark path. The card number of record
stays Lead #684 217.069 ms / 4.6 fps. This file does not invent
a fps. ``DEFAULT_COH_BUDGET`` and the 4 px / grid-8 gate are
not retuned. DualBrep / CADFS parked. Decision 9 is not this
file.
"""

from __future__ import annotations

import functools
import inspect

import numpy as np

from kenforma.gpu.coherence_lod import DEFAULT_COH_BUDGET
from kenforma.gpu.first_paint_lod import (
    FIRST_PAINT_LOD_MAX_LIVE,
    FIRST_PAINT_LOD_MIN_INSTANCES,
    cut_skip_for_first_paint,
    first_paint_grid_nodes,
    live_count_from_ids,
)
from kenforma.gpu.orbit_select import HostFillCache, cut_skip_for_orbit
from kenforma.gpu.pvs_lod import DEFAULT_GRID, DEFAULT_MIN_PX, View
from kenforma.ui.gl.camera import OrbitCamera


@functools.lru_cache(maxsize=1)
def _TEN_K_GRID():
    return first_paint_grid_nodes(10_000)


def _fit_view(nodes, width=1854, height=1131):
    bb = nodes[0].bbox
    cam = OrbitCamera()
    cam.fit(bb.min, bb.max, margin=2.0, min_distance=0.05)
    pos = tuple(float(c) for c in cam.position())
    tgt = tuple(float(c) for c in cam.target)
    return View(pos, tgt, float(cam.fov), int(width), int(height)), cam


class TestTheConstantsAreUntouched:
    def test_the_509_and_515_constants_are_untouched(self):
        assert DEFAULT_COH_BUDGET == 19
        assert DEFAULT_MIN_PX == 4.0
        assert DEFAULT_GRID == 8
        assert FIRST_PAINT_LOD_MIN_INSTANCES == 10_000
        assert FIRST_PAINT_LOD_MAX_LIVE == 1_000


class TestPinOnlyMatchesTheFullMarkSkip:
    def test_ten_thousand_same_live_skip(self):
        nodes = _TEN_K_GRID()
        view, _ = _fit_view(nodes)
        cache = HostFillCache()
        cache.bind(nodes)
        cut_full, skip_full, report_full = cut_skip_for_first_paint(
            nodes, view, p=view.cam_pos, index=cache.index,
            boxes=cache.boxes, full_cut=True)
        cut_pin, skip_pin, report_pin = cut_skip_for_first_paint(
            nodes, view, p=view.cam_pos, index=cache.index,
            boxes=cache.boxes, full_cut=False)
        assert report_full.used is True
        assert report_pin.used is True
        assert report_full.n_live == FIRST_PAINT_LOD_MAX_LIVE
        assert report_pin.n_live == FIRST_PAINT_LOD_MAX_LIVE
        assert cut_full is not None
        assert cut_pin is None
        assert report_pin.dead is None
        assert np.array_equal(
            np.asarray(report_full.live_ids),
            np.asarray(report_pin.live_ids))
        assert live_count_from_ids(10_000, report_pin.live_ids) == (
            FIRST_PAINT_LOD_MAX_LIVE)
        assert int(np.asarray(skip_pin, dtype=bool).reshape(-1).size) == 0
        assert int(np.asarray(skip_full, dtype=bool).reshape(-1).size) == 10_000


class TestOrbitRefillSkipsTheUnusedMark:
    def test_orbit_passes_full_cut_false(self):
        src = inspect.getsource(cut_skip_for_orbit)
        assert 'full_cut=False' in src
        assert 'cut_skip_for_first_paint' in src

    def test_ten_thousand_orbit_keeps_the_live_budget(self):
        nodes = _TEN_K_GRID()
        view, _ = _fit_view(nodes)
        cache = HostFillCache()
        cut, skip, report = cut_skip_for_orbit(
            nodes, view, cache=cache)
        assert report.used is True
        assert report.n_live == FIRST_PAINT_LOD_MAX_LIVE
        assert live_count_from_ids(10_000, report.live_ids) == (
            FIRST_PAINT_LOD_MAX_LIVE)
        assert int(np.asarray(skip, dtype=bool).reshape(-1).size) == 0
        assert cache.compact is not None and cache.compact.used
        assert cut is None or cache.compact.used
        assert cache.rows is not None
        assert cache.rows.size < 50_000
