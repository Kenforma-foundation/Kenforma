"""Tests for the polygon convexity check and revolve axis-crossing
detection (Tier 3.3).

The Tier 2.2 polygon validator caught self-intersection and degenerate
geometry. Tier 3.3 adds two more checks that the SDF kernel can't
handle correctly:

1. ``is_polygon_convex`` — pure-geometry helper (no warning of its own;
   a categorization function intended for use by future fast-paths or
   callers that need to make decisions based on profile shape).
2. ``polygon_crosses_axis`` / ``signed_radial_extents`` — used by the
   revolve check to flag profiles whose vertices straddle the rotation
   axis. Such profiles silently render as if the offending vertices
   were reflected, because the SDF radial coordinate is non-negative.
"""

from __future__ import annotations

import math
import tempfile
from pathlib import Path
from typing import TYPE_CHECKING

import pytest

from kenforma.polygon_validation import (
    is_polygon_convex,
    polygon_crosses_axis,
    signed_radial_extents,
)

if TYPE_CHECKING:
    # Only for _run_source's return annotation below. KenformaRunner
    # itself stays a local import there and at its other use in this
    # file — unrelated to this rule, not touched.
    from kenforma.runner import RunResult


# ── Convexity check ───────────────────────────────────────────────────────────

class TestIsPolygonConvex:

    def test_unit_square_is_convex(self):
        assert is_polygon_convex(
            [(0, 0), (1, 0), (1, 1), (0, 1)]
        )

    def test_triangle_is_convex(self):
        assert is_polygon_convex([(0, 0), (1, 0), (0.5, 1)])

    def test_L_shape_is_not_convex(self):
        # Reflex angle at (1, 1)
        L = [(0, 0), (2, 0), (2, 1), (1, 1), (1, 2), (0, 2)]
        assert not is_polygon_convex(L)

    def test_U_shape_is_not_convex(self):
        # Two reflex angles
        U = [(0, 0), (3, 0), (3, 3), (2, 3),
             (2, 1), (1, 1), (1, 3), (0, 3)]
        assert not is_polygon_convex(U)

    def test_collinear_edge_does_not_break_convexity(self):
        # Square with an extra midpoint on the bottom edge — still convex
        sq_collinear = [(0, 0), (1, 0), (2, 0), (2, 1), (0, 1)]
        assert is_polygon_convex(sq_collinear)

    def test_too_few_points_is_not_convex(self):
        assert not is_polygon_convex([])
        assert not is_polygon_convex([(0, 0)])
        assert not is_polygon_convex([(0, 0), (1, 0)])

    def test_high_resolution_circle_is_convex(self):
        n = 64
        pts = [(math.cos(2 * math.pi * i / n),
                math.sin(2 * math.pi * i / n)) for i in range(n)]
        assert is_polygon_convex(pts)

    def test_star_shape_is_not_convex(self):
        # Standard 5-pointed star
        pts = []
        for i in range(10):
            r = 1.0 if i % 2 == 0 else 0.4
            ang = math.pi / 2 + i * math.pi / 5
            pts.append((r * math.cos(ang), r * math.sin(ang)))
        assert not is_polygon_convex(pts)


# ── Signed radial extents ─────────────────────────────────────────────────────

class TestSignedRadialExtents:

    def test_positive_side_polygon(self):
        # Y-axis is the rotation axis; polygon is in +x half-plane
        pts = [(0.5, 0), (1.0, 0), (1.0, 2), (0.5, 2)]
        lo, hi = signed_radial_extents(pts, (0, 0), (0, 1))
        assert lo == 0.5 and hi == 1.0

    def test_negative_side_polygon(self):
        # Polygon entirely on -x side
        pts = [(-2.0, 0), (-1.0, 0), (-1.0, 1), (-2.0, 1)]
        lo, hi = signed_radial_extents(pts, (0, 0), (0, 1))
        assert lo == -2.0 and hi == -1.0

    def test_crossing_polygon_brackets_zero(self):
        pts = [(-0.5, 0), (1.0, 0), (1.0, 1), (-0.5, 1)]
        lo, hi = signed_radial_extents(pts, (0, 0), (0, 1))
        assert lo < 0 and hi > 0

    def test_vertex_on_axis_does_not_count_as_crossing(self):
        # One vertex exactly on the axis at x=0
        pts = [(0, 0), (1, 0), (1, 1), (0, 1)]
        lo, hi = signed_radial_extents(pts, (0, 0), (0, 1))
        assert lo == 0.0 and hi == 1.0


# ── Axis-crossing check ───────────────────────────────────────────────────────

class TestPolygonCrossesAxis:

    def test_positive_side_does_not_cross(self):
        pts = [(0.5, 0), (1.0, 0), (1.0, 2), (0.5, 2)]
        assert not polygon_crosses_axis(pts, (0, 0), (0, 1))

    def test_crossing_polygon_detected(self):
        pts = [(-0.5, 0), (1.0, 0), (1.0, 1), (-0.5, 1)]
        assert polygon_crosses_axis(pts, (0, 0), (0, 1))

    def test_touching_axis_does_not_cross(self):
        # Vertex exactly on the axis — touch, not cross
        pts = [(0, 0), (1, 0), (1, 1), (0, 1)]
        assert not polygon_crosses_axis(pts, (0, 0), (0, 1))

    def test_eps_tolerance(self):
        # Vertex 0.5 nm to the negative side — should not be flagged
        pts = [(-5e-10, 0), (1, 0), (1, 1), (-5e-10, 1)]
        assert not polygon_crosses_axis(pts, (0, 0), (0, 1), eps=1e-9)
        # Same vertex but 2 nm to the negative side AND a positive vertex —
        # at default eps=1e-9 this is "crossing"
        pts = [(-2e-9, 0), (1, 0), (1, 1), (-2e-9, 1)]
        assert polygon_crosses_axis(pts, (0, 0), (0, 1), eps=1e-9)

    def test_arbitrary_axis_direction(self):
        # Diagonal axis: y = x. Polygon in upper-left quadrant straddles it.
        # axis_dir = (1, 1) / sqrt(2)
        pts = [(0, 1), (0.5, 1), (0.5, 2), (0, 2)]
        # All these are above the y=x line → no crossing
        assert not polygon_crosses_axis(pts, (0, 0), (1, 1))
        # Add a vertex below the line
        pts_cross = pts + [(2, 0)]
        assert polygon_crosses_axis(pts_cross, (0, 0), (1, 1))


# ── End-to-end: revolve warning fires ─────────────────────────────────────────

# Source for a revolve with a polyline crossing the rotation axis
_CROSSING_SRC = """
from kenforma.units import UnitSystem, inch, degree
from kenforma.part  import Part, Material
from kenforma.color import ColorRegistry

units = UnitSystem('inch', 'degree')
reg   = ColorRegistry()

part = Part(name='crosser', units=units, material=Material.aluminum(),
            registry=reg, color_hue=200.0)

@part.sketch(part.XZ_plane)
def crossing(sk):
    sk.polyline([
        (-0.5, 0.0),
        (1.0,  0.0),
        (1.0,  1.0),
        (-0.5, 1.0),
    ] * inch, name='crosser_pl')
    return sk

Body = part.revolve(crossing, axis=part.axis.Z, angle=360 * degree, name='Body')
"""


# Source for a normal revolve that should NOT trigger any warning
_CLEAN_SRC = """
from kenforma.units import UnitSystem, inch, degree
from kenforma.part  import Part, Material
from kenforma.color import ColorRegistry

units = UnitSystem('inch', 'degree')
reg   = ColorRegistry()

part = Part(name='clean', units=units, material=Material.aluminum(),
            registry=reg, color_hue=200.0)

@part.sketch(part.XZ_plane)
def good_profile(sk):
    sk.polyline([
        (0.5, 0.0),
        (1.0, 0.0),
        (1.0, 1.0),
        (0.5, 1.0),
    ] * inch, name='good_pl')
    return sk

Body = part.revolve(good_profile, axis=part.axis.Z, angle=360 * degree, name='Body')
"""


def _run_source(src: str) -> 'RunResult':
    from kenforma.runner import KenformaRunner
    with tempfile.NamedTemporaryFile(suffix='.kenforma', mode='w', delete=False) as f:
        f.write(src)
        path = f.name
    return KenformaRunner().run(path)


class TestRevolveAxisCrossingWarning:

    def test_axis_crossing_polygon_produces_warning(self):
        res = _run_source(_CROSSING_SRC)
        assert res.errors == []
        axis_warnings = [w for w in res.warnings
                         if 'axis' in w.lower() and 'revolve' in w.lower()]
        assert len(axis_warnings) == 1
        assert "crosser_pl" in axis_warnings[0]
        assert "Body" in axis_warnings[0]

    def test_clean_revolve_produces_no_axis_warning(self):
        res = _run_source(_CLEAN_SRC)
        assert res.errors == []
        axis_warnings = [w for w in res.warnings
                         if 'axis' in w.lower() and 'revolve' in w.lower()]
        assert axis_warnings == []

    def test_all_shipped_examples_have_no_axis_crossing_warnings(self):
        """All 26 shipped examples should compile without any
        revolve-axis-crossing warnings. If a future example legitimately
        needs to be split across the axis, that example should be updated;
        this regression gate keeps the default surface clean."""
        import os
        from kenforma.runner import KenformaRunner

        examples_dir = os.path.abspath(
            os.path.join(os.path.dirname(__file__), '..', 'examples')
        )
        if not os.path.isdir(examples_dir):
            pytest.skip(f"examples dir not found: {examples_dir}")

        false_positives = []
        for f in sorted(os.listdir(examples_dir)):
            if not f.endswith('.kenforma'):
                continue
            res = KenformaRunner().run(os.path.join(examples_dir, f))
            for w in res.warnings:
                if 'axis' in w.lower() and 'revolve' in w.lower() and 'side' in w.lower():
                    false_positives.append((f, w))

        assert not false_positives, (
            "Tier 3.3 axis-crossing check fired on shipped examples:\n"
            + "\n".join(f"  {f}: {w}" for f, w in false_positives)
        )
