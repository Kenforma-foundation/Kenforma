"""Ruled two-guide skin: numpy segment-vs-triangle guard (issue #3332)."""

from __future__ import annotations

import time

import numpy as np
import pytest

from kenforma.export._loft_skin import (
    bspline_geom_from_nodes_3d, first_ruled_skin_crossing, orient_side_le_te)
from kenforma.export.step import FeatureBuildError, FeatureEvaluator


def _naca_ring(n=61, chord=40.0, thick=2.0):
    nu = n // 2 + 1
    up = [(chord * t, 0.0 if t in (0.0, 1.0) else thick * 4 * t * (1 - t), 0.0)
          for t in (i / (nu - 1) for i in range(nu))]
    lo = [(chord * t, -thick * 4 * t * (1 - t), 0.0)
          for t in (1 - (j + 1) / (n - nu + 1) for j in range(n - nu))]
    return np.asarray(up + lo, float)


def _pierce_stations():
    return [[(0, 0, z), (8, 0, z), (8, 0.5, z), (0, 0.5, z)] for z in (0, 8)] + [
        [(3, y, z), (5, y, z), (5, y + 0.5, z), (3, y + 0.5, z)]
        for y, z in ((-4, 3), (4, 5))]


def _four_deg_crossing_stations():
    hub = np.array([(0, 0, 0), (40, 0, 0), (20, 12, 0), (20, -12, 0)], float)
    sh = np.array([(0, 30, 2.1), (40, -30, 2.1), (20, 12, 2.1), (20, -12, 2.1)],
                  float)
    return [(1 - t) * hub + t * sh for t in (k / 10 for k in range(11))]


def _adjacent_band_stations():
    a = np.linspace(0, 2 * np.pi, 16, endpoint=False)

    def ring(z, dx=0.0):
        return np.c_[dx + 10 * np.cos(a), 10 * np.sin(a), np.full(16, z)]
    return [ring(0), ring(10), ring(5, 8)]


def test_four_deg_rails_hit_the_skin_crossing_guard():
    assert first_ruled_skin_crossing(_four_deg_crossing_stations()) is not None


def test_adjacent_bands_that_pierce_are_a_crossing():
    assert first_ruled_skin_crossing(_adjacent_band_stations()) == (0, 2)


@pytest.mark.timing
def test_skin_cross_guard_under_0_1s_on_61x20_blade():
    ring = _naca_ring(61)
    assert len(ring) == 61
    t0 = time.perf_counter()
    hit = first_ruled_skin_crossing(
        [ring + (0.0, 0.0, float(k)) for k in range(20)])
    elapsed = time.perf_counter() - t0
    assert hit is None and elapsed < 0.1
    print(f'guard_timing_s={elapsed:.6f}')


def test_refuse_skin_self_crossing_uses_the_pinned_sentence():
    ev = FeatureEvaluator.__new__(FeatureEvaluator)
    ev._SKIN_CROSS_GUARD = True
    stations = _pierce_stations()
    with pytest.raises(FeatureBuildError) as caught:
        ev._refuse_skin_self_crossing(
            type('N', (), {'name': 'Blade'})(), stations)
    assert str(caught.value) == FeatureEvaluator._skin_self_crossing_message(
        'Blade', *first_ruled_skin_crossing(stations))


def test_repeated_spline_nodes_raise_feature_build_error():
    with pytest.raises(FeatureBuildError) as caught:
        bspline_geom_from_nodes_3d(
            [(0, 0, 0), (1, 0.5, 0), (1, 0.5, 0), (2, 0.3, 0), (3, 0, 0)])
    assert str(caught.value) == (
        'a two-guide spline loft side cannot repeat a node')


def test_orient_side_le_te_reverses_when_start_is_te():
    assert orient_side_le_te(
        [(2, 0, 0), (1, 1, 0), (0, 0, 0)], (0, 0, 0), (2, 0, 0)
    ) == [(0, 0, 0), (1, 1, 0), (2, 0, 0)]
