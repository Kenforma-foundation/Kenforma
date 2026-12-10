"""
tests/test_gpu_nurbs_gwn.py
===========================
Curved containment spike vs the shipping AABB / PVS proxy.

Spainhour / Whitlock / Weiss (arXiv 2605.19200): adaptive NURBS
subdivision + moment-packed BVH. This file is the evidence, not a
product hook. Default ``pvs_lod.host_gate`` is still AABB-centre;
opt-in occupancy is `tests/test_gpu_gwn_host_gate.py`. The GLSL
emit is untouched.

Two kinds of test, named for the done-when:

* **Failing current approach.** AABB (and AABB-centre PVS) over-contain
  a ring hole and a half-ring bay. Those tests assert the disagreement
  — they pass because the shipping proxy is wrong on those points.
* **Passing spike.** Direct GWN and the moment BVH put those points
  outside, agree with each other on a grid, and use far-field Taylor
  on some nodes.

No DualBrep. No GPU. No STATUS / ROADMAP edit.
"""

from __future__ import annotations

import math

import numpy as np
import pytest

from kenforma.gpu.nurbs_gwn import (
    CONTAINMENT_THRESHOLD,
    DEFAULT_BETA,
    DEFAULT_SPLIT_FRAC,
    QueryStats,
    aabb_contains,
    adaptive_subdivide,
    approx_winding,
    build_gwn_index,
    chord_moments,
    chord_winding,
    compare_pvs_cells,
    contains_winding,
    curve_moments,
    direct_winding,
    direct_winding_all,
    line_segment,
    measure_containment,
    nurbs_annulus,
    nurbs_circle,
    nurbs_circle_grid,
    nurbs_half_annulus,
    union_aabb,
)


# ── Paper constants ──────────────────────────────────────────────────────────


class TestPaperDefaults:
    def test_split_is_the_ten_percent_heuristic(self):
        assert DEFAULT_SPLIT_FRAC == 0.10

    def test_beta_is_the_cad_default(self):
        assert DEFAULT_BETA == 2.0

    def test_containment_is_half(self):
        assert CONTAINMENT_THRESHOLD == 0.5


# ── NURBS circle is exact, not a cubic guess ─────────────────────────────────


class TestNurbsCircle:
    def test_four_quadratic_rationals(self):
        arcs = nurbs_circle((0.0, 0.0), 2.0)
        assert len(arcs) == 4
        for a in arcs:
            assert a.degree == 2
            assert a.weights[1] == pytest.approx(math.sqrt(2.0) * 0.5)

    def test_evaluates_on_the_circle(self):
        arcs = nurbs_circle((1.0, -2.0), 3.0)
        for a in arcs:
            for t in (0.0, 0.25, 0.5, 0.75, 1.0):
                p = a.evaluate(t)
                r = math.hypot(p[0] - 1.0, p[1] + 2.0)
                assert r == pytest.approx(3.0, abs=1e-12)

    def test_split_preserves_the_circle(self):
        arc = nurbs_circle()[0]
        left, right = arc.split(0.4)
        mid = arc.evaluate(0.4)
        assert left.end() == pytest.approx(mid)
        assert right.start() == pytest.approx(mid)
        assert math.hypot(*left.evaluate(0.5)) == pytest.approx(1.0)


# ── Direct GWN ───────────────────────────────────────────────────────────────


class TestDirectGwn:
    def test_a_unit_circle_is_inside_at_the_origin(self):
        w = direct_winding_all(nurbs_circle(), (0.0, 0.0))
        assert w == pytest.approx(1.0, abs=1e-9)
        assert contains_winding(w)

    def test_a_unit_circle_is_outside_at_two(self):
        w = direct_winding_all(nurbs_circle(), (2.0, 0.0))
        assert w == pytest.approx(0.0, abs=1e-9)
        assert not contains_winding(w)

    def test_the_annulus_wall_is_inside(self):
        curves = nurbs_annulus(r_in=0.5, r_out=1.0)
        w = direct_winding_all(curves, (0.75, 0.0))
        assert w == pytest.approx(1.0, abs=1e-8)
        assert contains_winding(w)

    def test_the_annulus_hole_is_outside(self):
        curves = nurbs_annulus(r_in=0.5, r_out=1.0)
        w = direct_winding_all(curves, (0.0, 0.0))
        assert w == pytest.approx(0.0, abs=1e-8)
        assert not contains_winding(w)

    def test_the_half_annulus_wall_is_inside(self):
        curves = nurbs_half_annulus(r_in=1.0, r_out=2.0)
        w = direct_winding_all(curves, (0.0, 1.5))
        assert w == pytest.approx(1.0, abs=1e-8)
        assert contains_winding(w)

    def test_the_half_annulus_bay_is_outside(self):
        curves = nurbs_half_annulus(r_in=1.0, r_out=2.0)
        w = direct_winding_all(curves, (0.0, 0.4))
        assert w == pytest.approx(0.0, abs=2e-8)
        assert not contains_winding(w)

    def test_outside_the_aabb_uses_the_chord(self):
        seg = line_segment((-1.0, 0.0), (1.0, 0.0))
        q = (0.0, 10.0)
        assert direct_winding(seg, q) == pytest.approx(chord_winding(
            (-1.0, 0.0), (1.0, 0.0), q))


# ── Failing current approach (AABB / PVS) ────────────────────────────────────


class TestAabbOvercontains:
    """The shipping proxy. These pass *because* AABB is wrong."""

    def test_aabb_calls_the_annulus_hole_inside(self):
        curves = nurbs_annulus(r_in=2.0, r_out=3.0)
        scene = union_aabb([c.aabb() for c in curves])
        hole = (0.0, 0.0)
        assert aabb_contains(scene, hole)
        assert not contains_winding(direct_winding_all(curves, hole))

    def test_aabb_calls_the_half_annulus_bay_inside(self):
        curves = nurbs_half_annulus(r_in=1.0, r_out=2.0)
        scene = union_aabb([c.aabb() for c in curves])
        bay = (0.0, 0.4)
        assert aabb_contains(scene, bay)
        assert not contains_winding(direct_winding_all(curves, bay))

    def test_aabb_agrees_on_a_filled_circle_interior(self):
        curves = nurbs_circle(radius=1.0)
        scene = union_aabb([c.aabb() for c in curves])
        q = (0.1, -0.2)
        assert aabb_contains(scene, q)
        assert contains_winding(direct_winding_all(curves, q))


class TestPvsAabbCentreMissesTheRing:
    """``host_gate`` bins an instance by its AABB centre.

    For a centred ring that centre is the hole. Curved containment
    occupies the wall cells, not that cell.
    """

    def test_the_aabb_centre_cell_is_empty_of_gwn_interior(self):
        index = build_gwn_index(nurbs_annulus(r_in=2.0, r_out=3.0))
        report = compare_pvs_cells(index, grid=8, samples=33)
        assert report.aabb_center_cell not in report.gwn_cells
        assert report.hole_has_gwn_interior is False
        assert len(report.gwn_cells) >= 1


# ── Passing spike (subdivision + moment BVH) ─────────────────────────────────


class TestAdaptiveSubdivision:
    def test_a_quadrant_is_split_under_the_ten_percent_rule(self):
        arcs = nurbs_circle(radius=1.0)
        scene = union_aabb([c.aabb() for c in arcs])
        # One quadrant's hull is half the scene diagonal (0.5 > 0.10).
        assert arcs[0].aabb().diagonal() > 0.10 * scene.diagonal()
        pieces = adaptive_subdivide(arcs, split_frac=0.10, scene=scene)
        assert len(pieces) > len(arcs)
        limit = 0.10 * scene.diagonal() + 1e-12
        assert max(p.aabb().diagonal() for p in pieces) <= limit

    def test_split_does_not_change_direct_gwn(self):
        curves = nurbs_annulus(r_in=0.5, r_out=1.0)
        scene = union_aabb([c.aabb() for c in curves])
        pieces = adaptive_subdivide(curves, scene=scene)
        q = (0.75, 0.1)
        assert direct_winding_all(pieces, q) == pytest.approx(
            direct_winding_all(curves, q), abs=1e-10)


class TestMomentPackedBvh:
    def test_the_annulus_hole_is_outside(self):
        index = build_gwn_index(nurbs_annulus(r_in=0.5, r_out=1.0))
        assert index.contains((0.75, 0.0))
        assert not index.contains((0.0, 0.0))

    def test_the_half_annulus_bay_is_outside(self):
        index = build_gwn_index(nurbs_half_annulus(r_in=1.0, r_out=2.0))
        assert index.contains((0.0, 1.5))
        assert not index.contains((0.0, 0.4))

    def test_far_queries_use_taylor(self):
        index = build_gwn_index(nurbs_circle(radius=1.0))
        stats = QueryStats()
        w = index.winding((40.0, 0.0), stats)
        assert w == pytest.approx(0.0, abs=1e-6)
        assert stats.n_taylor >= 1
        assert stats.n_direct == 0

    def test_a_grid_matches_direct_containment(self):
        index = build_gwn_index(nurbs_annulus(r_in=1.0, r_out=2.0))
        report = measure_containment(index, n=17)
        assert report.gwn_vs_direct == 0
        assert report.aabb_false_neg == 0
        assert report.aabb_false_pos > 0
        assert report.max_abs_err < 0.5
        assert report.taylor_uses >= 1

    def test_moments_of_a_segment_match_the_closed_form(self):
        a, b = (-1.0, 0.0), (1.0, 0.0)
        m = chord_moments(a, b)
        # ∫ n = R90(b−a) = (0, −2)
        assert m.m0 == pytest.approx(np.array([0.0, -2.0]))
        assert curve_moments(line_segment(a, b)).m0 == pytest.approx(m.m0)


class TestTaylorAgreesWithAFarChord:
    def test_zeroth_order_matches_a_far_horizontal_segment(self):
        a, b = (-1.0, 0.0), (1.0, 0.0)
        m = chord_moments(a, b)
        x0 = m.centroid()
        m0, m1c, m2c = m.centered(x0)
        q = (0.0, 20.0)
        approx = approx_winding(q, x0, m0, m1c, m2c)
        exact = chord_winding(a, b, q)
        assert approx == pytest.approx(exact, abs=5e-4)


# ── Measured notes (cloud CPU, this process) ─────────────────────────────────


class TestMeasuredNotes:
    """Numbers the PR body quotes. Clocks are this box, not the card."""

    def test_the_annulus_grid_is_the_record(self):
        index = build_gwn_index(nurbs_annulus(r_in=2.0, r_out=3.0))
        report = measure_containment(index, n=33)
        pvs = compare_pvs_cells(index, grid=8, samples=33)
        # Honest shape of the result, not a fps claim.
        assert report.n == 33 * 33
        assert report.aabb_inside > report.gwn_inside
        assert report.aabb_false_pos == report.aabb_inside - report.gwn_inside
        assert report.aabb_false_neg == 0
        assert report.gwn_vs_direct == 0
        assert pvs.aabb_center_cell not in pvs.gwn_cells
        # Subdivision actually happened.
        assert len(index.curves) > 8
        # Far-field is not a no-op on this grid.
        assert report.taylor_uses > 0
        # Print once so a ``-s`` run is the measured table.
        print(
            '\nNURBS/GWN containment spike (cloud CPU, 33×33 annulus)\n'
            f'  leaves={len(index.curves)}  nodes={len(index.nodes)}\n'
            f'  AABB in={report.aabb_inside}  GWN in={report.gwn_inside}  '
            f'AABB false-pos={report.aabb_false_pos}\n'
            f'  GWN vs direct disagreements={report.gwn_vs_direct}  '
            f'max |Δw|={report.max_abs_err:.3e}\n'
            f'  taylor={report.taylor_uses}  direct={report.direct_uses}  '
            f'visited={report.visited}\n'
            f'  aabb_ms={report.aabb_ms:.3f}  gwn_ms={report.gwn_ms:.3f}  '
            f'direct_ms={report.direct_ms:.3f}\n'
            f'  PVS AABB-centre cell={pvs.aabb_center_cell}  '
            f'GWN cells={len(pvs.gwn_cells)}  '
            f'centre in GWN? {pvs.hole_has_gwn_interior}'
        )

    def test_an_8x8_grid_is_where_the_bvh_pays(self):
        """Paper: agglomeration loses on <10 primitives; wins on many.

        The single annulus is the containment fixture. This grid is
        the query-time fixture. Clocks stay printed, not gated — a
        loaded box can invert 2.9×.
        """
        index = build_gwn_index(nurbs_circle_grid(8, 8, spacing=4.0, radius=0.8))
        report = measure_containment(index, n=21)
        assert report.gwn_vs_direct == 0
        assert report.aabb_false_neg == 0
        assert report.aabb_false_pos > 0
        assert report.taylor_uses > report.direct_uses
        assert len(index.curves) == 256
        print(
            '\nNURBS/GWN 8×8 circle grid (cloud CPU, 21×21)\n'
            f'  leaves={len(index.curves)}  nodes={len(index.nodes)}\n'
            f'  AABB in={report.aabb_inside}  GWN in={report.gwn_inside}  '
            f'AABB false-pos={report.aabb_false_pos}\n'
            f'  GWN vs direct disagreements={report.gwn_vs_direct}  '
            f'max |Δw|={report.max_abs_err:.3e}\n'
            f'  taylor={report.taylor_uses}  direct={report.direct_uses}  '
            f'visited={report.visited}\n'
            f'  aabb_ms={report.aabb_ms:.3f}  gwn_ms={report.gwn_ms:.3f}  '
            f'direct_ms={report.direct_ms:.3f}  '
            f'speedup={report.direct_ms / report.gwn_ms:.2f}×'
        )
