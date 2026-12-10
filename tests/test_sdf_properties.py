"""
Property-based tests for kenforma.gpu.sdf primitives (Tier 3.2).

The SDF kernel produces (signed) distance-to-surface values that the
raymarcher relies on for two properties:

  1. The value is the **distance** to the surface. If the SDF returns
     a value larger than the true distance, the raymarcher steps past
     the surface and produces holes in the render. If smaller, it just
     converges slower.
  2. The value is **Lipschitz with constant 1** in the input point —
     `|sdf(p) - sdf(q)| ≤ |p - q|`. This is the fundamental SDF
     property; everything else follows from it.

Property tests verify these against random points and primitive
parameters. Where a closed-form distance exists (box, sphere, cylinder),
we check the SDF output matches the analytic distance directly. For
boolean compositions, we verify the inside/outside sign convention
and the pointwise min/max identities.

What this catches
-----------------
The silent-wrong-geometry bug class at the kernel level. Build-order
(Tier 2.3) and polygon-validation (2.2) catch wrong inputs; assembly
properties (3.1) catch wrong pose composition. These catch the third
class: correct inputs and correct poses but a kernel bug producing a
wrong SDF value.

Search budget
-------------
Each property runs ~100 examples by default. Total runtime budget is
small (sub-second per property) because the SDF primitives are pure
numpy vectorized math.
"""

from __future__ import annotations

import math

import numpy as np
import pytest

hypothesis = pytest.importorskip("hypothesis")

from hypothesis import given, settings, assume, strategies as st

from kenforma.gpu.sdf import (
    sdf_box, sdf_cylinder, sdf_sphere,
    sdf_union, sdf_intersect, sdf_subtract,
    sdf_smooth_union,
)


# ── Hypothesis strategies ─────────────────────────────────────────────────────

# Point coordinates: ±10 m. Keeps numerical magnitudes reasonable
# (well within float64 precision) while exercising both inside and
# outside regions for the typical primitive sizes below.
_COORD = st.floats(
    min_value=-10.0, max_value=10.0,
    allow_nan=False, allow_infinity=False,
)

# Primitive sizes: 0.01 m (10 mm) to 5 m. Avoids zero-size primitives
# that have degenerate SDFs.
_SIZE = st.floats(
    min_value=0.01, max_value=5.0,
    allow_nan=False, allow_infinity=False,
)

# A 3D point as a tuple
_POINT = st.tuples(_COORD, _COORD, _COORD)


def _as_pt(t):
    """Convert (x, y, z) tuple → numpy array of shape (3,)."""
    return np.array(t, dtype=np.float64)


# ── Property 1: sdf_box matches analytic distance ─────────────────────────────

def _analytic_box_distance(p, half):
    """Closed-form signed distance to an origin-centered axis-aligned box.

    Standard formula (Inigo Quilez): the SDF of a box with half-extent
    h centered at origin at point p is::

        d = |p| - h          (component-wise)
        sdf = ‖max(d, 0)‖ + min(max(d), 0)

    Independent re-implementation here so the test isn't tautological."""
    p = np.asarray(p, dtype=np.float64)
    half = np.asarray(half, dtype=np.float64)
    d = np.abs(p) - half
    outside = np.linalg.norm(np.maximum(d, 0.0))
    inside  = min(max(d[0], d[1], d[2]), 0.0)
    return outside + inside


class TestSdfBoxMatchesAnalytic:

    @given(p=_POINT, hx=_SIZE, hy=_SIZE, hz=_SIZE)
    @settings(max_examples=100, deadline=500)
    def test_box_sdf_matches_analytic(self, p, hx, hy, hz):
        half = np.array([hx, hy, hz])
        actual   = float(sdf_box(_as_pt(p), half))
        expected = _analytic_box_distance(p, half)
        assert abs(actual - expected) < 1e-12

    @given(hx=_SIZE, hy=_SIZE, hz=_SIZE)
    @settings(max_examples=50, deadline=500)
    def test_box_at_origin_is_negative_half_min(self, hx, hy, hz):
        """At the origin (inside any positive-size box), the SDF should
        equal -min(half_x, half_y, half_z) — the perpendicular distance
        to the nearest face."""
        half = np.array([hx, hy, hz])
        val  = float(sdf_box(_as_pt((0.0, 0.0, 0.0)), half))
        assert abs(val - (-min(hx, hy, hz))) < 1e-12

    @given(p=_POINT, hx=_SIZE, hy=_SIZE, hz=_SIZE)
    @settings(max_examples=50, deadline=500)
    def test_box_reflection_symmetry_x(self, p, hx, hy, hz):
        """An origin-centered box is reflection-symmetric: sdf(p) = sdf(-p_x, p_y, p_z)."""
        half  = np.array([hx, hy, hz])
        p_pos = _as_pt(p)
        p_neg = _as_pt((-p[0], p[1], p[2]))
        a = float(sdf_box(p_pos, half))
        b = float(sdf_box(p_neg, half))
        assert abs(a - b) < 1e-12


# ── Property 2: sdf_sphere matches analytic distance ──────────────────────────

class TestSdfSphereMatchesAnalytic:

    @given(p=_POINT, r=_SIZE)
    @settings(max_examples=100, deadline=500)
    def test_sphere_sdf_matches_analytic(self, p, r):
        actual   = float(sdf_sphere(_as_pt(p), r))
        expected = math.sqrt(p[0]**2 + p[1]**2 + p[2]**2) - r
        assert abs(actual - expected) < 1e-12

    @given(r=_SIZE)
    @settings(max_examples=30, deadline=500)
    def test_sphere_origin_value_is_minus_r(self, r):
        """At the centre of a sphere of radius r, SDF = -r."""
        val = float(sdf_sphere(_as_pt((0.0, 0.0, 0.0)), r))
        assert abs(val - (-r)) < 1e-12

    @given(r=_SIZE, theta=st.floats(min_value=0.0, max_value=2*math.pi,
                                      allow_nan=False, allow_infinity=False),
           phi=st.floats(min_value=0.0, max_value=math.pi,
                          allow_nan=False, allow_infinity=False),
           rho=_SIZE)
    @settings(max_examples=50, deadline=500)
    def test_sphere_only_depends_on_radius(self, r, theta, phi, rho):
        """A sphere SDF depends only on ‖p‖, not on direction. Two points
        at the same distance from origin should produce the same SDF value."""
        # Two points at radial distance rho but different directions
        p1 = _as_pt((
            rho * math.sin(phi) * math.cos(theta),
            rho * math.sin(phi) * math.sin(theta),
            rho * math.cos(phi),
        ))
        # A different direction at the same magnitude
        p2 = _as_pt((rho, 0.0, 0.0))
        a = float(sdf_sphere(p1, r))
        b = float(sdf_sphere(p2, r))
        # Both should equal rho - r
        assert abs(a - b) < 1e-12


# ── Property 3: sdf_cylinder matches analytic ────────────────────────────────

def _analytic_cylinder_distance(p, r, h):
    """Closed-form signed distance to a Z-axis cylinder, half-height h."""
    p = np.asarray(p, dtype=np.float64)
    radial = math.sqrt(p[0]**2 + p[1]**2) - r
    axial  = abs(p[2]) - h
    d_max  = max(radial, axial)
    d_outside = math.sqrt(max(radial, 0.0)**2 + max(axial, 0.0)**2)
    return d_outside + min(d_max, 0.0)


class TestSdfCylinderMatchesAnalytic:

    @given(p=_POINT, r=_SIZE, h=_SIZE)
    @settings(max_examples=100, deadline=500)
    def test_cylinder_sdf_matches_analytic(self, p, r, h):
        actual   = float(sdf_cylinder(_as_pt(p), r, h))
        expected = _analytic_cylinder_distance(p, r, h)
        assert abs(actual - expected) < 1e-12

    @given(r=_SIZE, h=_SIZE,
           theta=st.floats(min_value=0.0, max_value=2*math.pi,
                            allow_nan=False, allow_infinity=False))
    @settings(max_examples=50, deadline=500)
    def test_cylinder_rotation_invariant_around_z(self, r, h, theta):
        """A Z-axis cylinder is rotationally symmetric around Z. Rotating
        a point around Z should produce the same SDF value."""
        # Pick a point off-axis
        p0 = _as_pt((1.5, 0.0, 0.3))
        # Rotate around Z by theta
        c, s = math.cos(theta), math.sin(theta)
        p1 = _as_pt((
            c * p0[0] - s * p0[1],
            s * p0[0] + c * p0[1],
            p0[2],
        ))
        a = float(sdf_cylinder(p0, r, h))
        b = float(sdf_cylinder(p1, r, h))
        assert abs(a - b) < 1e-10

    @given(r=_SIZE, h=_SIZE)
    @settings(max_examples=30, deadline=500)
    def test_cylinder_origin_value_is_min_r_h(self, r, h):
        """At the center of a cylinder, SDF = -min(r, h) — distance to
        nearest surface (curved side or end cap)."""
        val = float(sdf_cylinder(_as_pt((0.0, 0.0, 0.0)), r, h))
        assert abs(val - (-min(r, h))) < 1e-12


# ── Property 4: Lipschitz bound (the fundamental SDF property) ────────────────

class TestLipschitzBound:
    """For any SDF f and any two points p, q: |f(p) - f(q)| ≤ |p - q|.

    Geometrically: the SDF can't claim "I'm 5 m from a surface" if a
    surface is actually 1 m away. Raymarchers step by `sdf` units at
    each iteration; a Lipschitz violation means the marcher overshoots
    the surface and produces holes in the render.

    We test with a small tolerance (1e-10) to allow for numerical noise
    in the corner-distance and inside-distance branches of the SDFs.
    """

    @given(p=_POINT, q=_POINT, hx=_SIZE, hy=_SIZE, hz=_SIZE)
    @settings(max_examples=100, deadline=500)
    def test_box_lipschitz(self, p, q, hx, hy, hz):
        half = np.array([hx, hy, hz])
        fp = float(sdf_box(_as_pt(p), half))
        fq = float(sdf_box(_as_pt(q), half))
        dist = math.sqrt(sum((p[i] - q[i])**2 for i in range(3)))
        assert abs(fp - fq) <= dist + 1e-10, (
            f"Box Lipschitz violation: |f(p)-f(q)|={abs(fp-fq):.6e}, "
            f"|p-q|={dist:.6e}, ratio={abs(fp-fq)/max(dist,1e-30):.6f}"
        )

    @given(p=_POINT, q=_POINT, r=_SIZE)
    @settings(max_examples=100, deadline=500)
    def test_sphere_lipschitz(self, p, q, r):
        fp = float(sdf_sphere(_as_pt(p), r))
        fq = float(sdf_sphere(_as_pt(q), r))
        dist = math.sqrt(sum((p[i] - q[i])**2 for i in range(3)))
        assert abs(fp - fq) <= dist + 1e-10

    @given(p=_POINT, q=_POINT, r=_SIZE, h=_SIZE)
    @settings(max_examples=100, deadline=500)
    def test_cylinder_lipschitz(self, p, q, r, h):
        fp = float(sdf_cylinder(_as_pt(p), r, h))
        fq = float(sdf_cylinder(_as_pt(q), r, h))
        dist = math.sqrt(sum((p[i] - q[i])**2 for i in range(3)))
        assert abs(fp - fq) <= dist + 1e-10


# ── Property 5: Boolean operator identities ───────────────────────────────────

class TestBooleanOperatorIdentities:
    """sdf_union/intersect/subtract are pointwise min/max — these
    identities hold for ANY scalar pair, not just SDF outputs.

    They're called per-sample (potentially millions of times per render),
    so a vectorization regression would produce subtle silent errors.
    These property tests catch any departure from the documented
    pointwise definitions.
    """

    @given(a=st.floats(min_value=-100, max_value=100,
                        allow_nan=False, allow_infinity=False),
           b=st.floats(min_value=-100, max_value=100,
                        allow_nan=False, allow_infinity=False))
    @settings(max_examples=100, deadline=500)
    def test_union_is_pointwise_min(self, a, b):
        a_arr = np.array([a])
        b_arr = np.array([b])
        assert float(sdf_union(a_arr, b_arr)[0]) == min(a, b)

    @given(a=st.floats(min_value=-100, max_value=100,
                        allow_nan=False, allow_infinity=False),
           b=st.floats(min_value=-100, max_value=100,
                        allow_nan=False, allow_infinity=False))
    @settings(max_examples=100, deadline=500)
    def test_intersect_is_pointwise_max(self, a, b):
        a_arr = np.array([a])
        b_arr = np.array([b])
        assert float(sdf_intersect(a_arr, b_arr)[0]) == max(a, b)

    @given(a=st.floats(min_value=-100, max_value=100,
                        allow_nan=False, allow_infinity=False),
           b=st.floats(min_value=-100, max_value=100,
                        allow_nan=False, allow_infinity=False))
    @settings(max_examples=100, deadline=500)
    def test_subtract_is_max_a_neg_b(self, a, b):
        """A - B = max(A, -B). A point is in A∖B iff it's in A and not in B."""
        a_arr = np.array([a])
        b_arr = np.array([b])
        assert float(sdf_subtract(a_arr, b_arr)[0]) == max(a, -b)

    @given(a=st.floats(min_value=-100, max_value=100,
                        allow_nan=False, allow_infinity=False),
           b=st.floats(min_value=-100, max_value=100,
                        allow_nan=False, allow_infinity=False))
    @settings(max_examples=50, deadline=500)
    def test_union_commutative(self, a, b):
        a_arr = np.array([a])
        b_arr = np.array([b])
        assert sdf_union(a_arr, b_arr)[0] == sdf_union(b_arr, a_arr)[0]

    @given(a=st.floats(min_value=-100, max_value=100,
                        allow_nan=False, allow_infinity=False),
           b=st.floats(min_value=-100, max_value=100,
                        allow_nan=False, allow_infinity=False))
    @settings(max_examples=50, deadline=500)
    def test_intersect_commutative(self, a, b):
        a_arr = np.array([a])
        b_arr = np.array([b])
        assert sdf_intersect(a_arr, b_arr)[0] == sdf_intersect(b_arr, a_arr)[0]


# ── Property 6: Composed inside/outside sign convention ───────────────────────

class TestInsideOutsideSignConvention:
    """A point inside the boolean composition should produce sdf < 0;
    a point outside should produce sdf > 0. This is the contract the
    raymarcher uses to decide hit vs miss."""

    @given(r1=_SIZE, r2=_SIZE)
    @settings(max_examples=50, deadline=500)
    def test_union_inside_one_means_inside_union(self, r1, r2):
        """If a point is strictly inside sphere A, it's inside A ∪ B
        regardless of where B is."""
        # Point at origin — inside sphere of radius r1 centered at origin
        p = _as_pt((0.0, 0.0, 0.0))
        a = sdf_sphere(p, r1)
        # B is far away (a small sphere at distance 100)
        p_far = _as_pt((-100.0, 0.0, 0.0))
        b = sdf_sphere(p_far, r2)
        u = float(sdf_union(np.array([a]), np.array([b]))[0])
        assert u < 0, f"Origin inside sphere of radius {r1} should give sdf<0, got {u}"

    @given(hx=_SIZE, hy=_SIZE, hz=_SIZE)
    @settings(max_examples=50, deadline=500)
    def test_intersect_outside_one_means_outside_intersect(self, hx, hy, hz):
        """If a point is strictly outside box A, it's outside A ∩ B
        regardless of B. Sample a point far from origin (clearly outside)."""
        # Point at (100, 100, 100) — way outside any box of half-size ≤ 5
        p = _as_pt((100.0, 100.0, 100.0))
        a = sdf_box(p, np.array([hx, hy, hz]))
        b = sdf_box(p, np.array([hx, hy, hz]))   # second copy doesn't matter
        i = float(sdf_intersect(np.array([a]), np.array([b]))[0])
        assert i > 0


# ── Property 7: smooth-union limit and bound ──────────────────────────────────

class TestSmoothUnionLimit:
    """sdf_smooth_union(a, b, k) approaches min(a, b) as k → 0, and is
    always ≤ min(a, b). The smooth union's purpose is organic blending;
    it should never report a *larger* distance than the hard union
    (that would make the raymarcher overshoot the blended surface)."""

    @given(a=st.floats(min_value=-10, max_value=10,
                        allow_nan=False, allow_infinity=False),
           b=st.floats(min_value=-10, max_value=10,
                        allow_nan=False, allow_infinity=False))
    @settings(max_examples=50, deadline=500)
    def test_smooth_union_approaches_min_as_k_shrinks(self, a, b):
        a_arr = np.array([a])
        b_arr = np.array([b])
        hard = float(sdf_union(a_arr, b_arr)[0])
        soft = float(sdf_smooth_union(a_arr, b_arr, k=1e-5)[0])
        assert abs(soft - hard) < 1e-3

    @given(a=st.floats(min_value=-10, max_value=10,
                        allow_nan=False, allow_infinity=False),
           b=st.floats(min_value=-10, max_value=10,
                        allow_nan=False, allow_infinity=False),
           k=st.floats(min_value=0.01, max_value=2.0,
                        allow_nan=False, allow_infinity=False))
    @settings(max_examples=50, deadline=500)
    def test_smooth_union_at_most_hard_union(self, a, b, k):
        """sdf_smooth_union ≤ min(a, b) — the smin polynomial only ever
        rounds the corner inward, never outward."""
        a_arr = np.array([a])
        b_arr = np.array([b])
        hard = float(sdf_union(a_arr, b_arr)[0])
        soft = float(sdf_smooth_union(a_arr, b_arr, k=k)[0])
        # Within float precision the smin can be equal to hard at points
        # far from the seam; otherwise strictly less. Allow a small
        # numerical slack.
        assert soft <= hard + 1e-12


# ── Property 8: vectorization correctness ─────────────────────────────────────

class TestVectorizationCorrectness:
    """The SDF primitives accept array inputs of arbitrary shape (..., 3)
    and broadcast cleanly. A batched call on N points must give the
    same numerical answer as N independent scalar calls."""

    @given(pts=st.lists(_POINT, min_size=1, max_size=20),
           hx=_SIZE, hy=_SIZE, hz=_SIZE)
    @settings(max_examples=30, deadline=1000)
    def test_box_batched_equals_scalar(self, pts, hx, hy, hz):
        half = np.array([hx, hy, hz])
        batched = sdf_box(np.array(pts, dtype=np.float64), half)
        scalar  = np.array([sdf_box(_as_pt(p), half) for p in pts])
        np.testing.assert_allclose(batched, scalar, atol=1e-14)

    @given(pts=st.lists(_POINT, min_size=1, max_size=20), r=_SIZE)
    @settings(max_examples=30, deadline=1000)
    def test_sphere_batched_equals_scalar(self, pts, r):
        batched = sdf_sphere(np.array(pts, dtype=np.float64), r)
        scalar  = np.array([sdf_sphere(_as_pt(p), r) for p in pts])
        np.testing.assert_allclose(batched, scalar, atol=1e-14)

    @given(pts=st.lists(_POINT, min_size=1, max_size=20), r=_SIZE, h=_SIZE)
    @settings(max_examples=30, deadline=1000)
    def test_cylinder_batched_equals_scalar(self, pts, r, h):
        batched = sdf_cylinder(np.array(pts, dtype=np.float64), r, h)
        scalar  = np.array([sdf_cylinder(_as_pt(p), r, h) for p in pts])
        np.testing.assert_allclose(batched, scalar, atol=1e-14)
