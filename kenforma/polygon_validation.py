"""
Polygon (closed polyline) validation.

Closed polylines back kenforma's most flexible 2D primitive — equation-
driven profiles (volutes, airfoils, cam lobes, impeller meridional
contours) all flow through SketchPolyline. The SDF emitter computes
inside/outside via even-odd winding tests; a degenerate or self-
intersecting polyline produces a well-defined SDF that almost never
matches what the user intended.

This module checks polylines at construction time and reports problems
either as a raised ValueError (clearly broken geometry) or as a list of
warning strings (probably wrong but not impossible).

The thresholds are tuned for kenforma's typical scale (mm and inches,
parts roughly 0.1 mm to 10 m). All inputs here are already converted
to SI metres.
"""

from __future__ import annotations

from typing import Optional


# Position tolerance: two points within this distance are considered
# coincident. 1 nanometre — well below any real CAD tolerance, so this
# only catches genuine duplicates, not legitimate close-but-distinct
# vertices on a high-resolution curve.
_POSITION_EPS_SI = 1e-9          # 1 nm
_POSITION_EPS_SQ = _POSITION_EPS_SI * _POSITION_EPS_SI

# Area tolerance: a polygon with absolute signed area below this is
# treated as fully collinear / zero-area. Scaled to be ~ (1 nm)²
# so even a 1-micron-wide polygon with reasonable height passes.
_AREA_EPS_SI = 1e-18             # m²


# ── Result type ───────────────────────────────────────────────────────────────

class PolylineValidationResult:
    """Aggregate result of validating a polyline.

    Fields
    ------
    errors : list[str]
        Conditions that make the polyline unbuildable. Caller should
        raise on a non-empty errors list.
    warnings : list[str]
        Conditions that are probably wrong but might be intentional.
        Caller should surface these as runtime warnings.
    """
    __slots__ = ('errors', 'warnings')

    def __init__(self):
        self.errors:   list[str] = []
        self.warnings: list[str] = []

    @property
    def ok(self) -> bool:
        """True iff there are no errors. Warnings are non-fatal."""
        return not self.errors


# ── Geometry helpers ──────────────────────────────────────────────────────────

def _dist_sq(p: tuple, q: tuple) -> float:
    """Squared distance between two 2D points."""
    dx = p[0] - q[0]
    dy = p[1] - q[1]
    return dx * dx + dy * dy


def _signed_area_2x(points: list) -> float:
    """Shoelace signed area, returned as 2 × actual area.
    Positive → CCW winding; negative → CW; zero → degenerate."""
    n = len(points)
    if n < 3:
        return 0.0
    s = 0.0
    for i in range(n):
        x0, y0 = points[i]
        x1, y1 = points[(i + 1) % n]
        s += x0 * y1 - x1 * y0
    return s


def _orient(p: tuple, q: tuple, r: tuple) -> float:
    """Cross product (q-p) × (r-p).
    > 0: p, q, r are counterclockwise
    < 0: p, q, r are clockwise
    = 0: p, q, r are collinear
    """
    return (q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0])


def _on_segment(p: tuple, q: tuple, r: tuple) -> bool:
    """Given three collinear points p, q, r, check if q lies on segment pr."""
    return (
        min(p[0], r[0]) <= q[0] <= max(p[0], r[0]) and
        min(p[1], r[1]) <= q[1] <= max(p[1], r[1])
    )


def _segments_intersect(
    a: tuple, b: tuple, c: tuple, d: tuple,
    *,
    shared_endpoint: bool = False,
) -> bool:
    """True iff segment ab properly crosses segment cd.

    When `shared_endpoint` is True, the caller knows the segments share
    an endpoint already (adjacent edges in a polyline); we then only
    flag intersection if one segment's interior crosses the other's
    interior, not the shared endpoint contact.

    Standard CCW orientation test for proper intersection. Collinear-
    overlap intersection is also detected via the on-segment check.
    """
    o1 = _orient(a, b, c)
    o2 = _orient(a, b, d)
    o3 = _orient(c, d, a)
    o4 = _orient(c, d, b)

    # Proper intersection: o1 and o2 have opposite signs AND
    # o3 and o4 have opposite signs.
    if ((o1 > 0) != (o2 > 0)) and ((o3 > 0) != (o4 > 0)):
        if shared_endpoint:
            # Could be a T-intersection where one endpoint touches the
            # interior of the other segment. We don't flag those — they
            # come up legitimately in spiral profiles where consecutive
            # edges revisit space.
            return False
        return True

    # Collinear overlap cases (orientation == 0 and on segment).
    if o1 == 0 and _on_segment(a, c, b): return not shared_endpoint
    if o2 == 0 and _on_segment(a, d, b): return not shared_endpoint
    if o3 == 0 and _on_segment(c, a, d): return not shared_endpoint
    if o4 == 0 and _on_segment(c, b, d): return not shared_endpoint
    return False


# ── Main validator ────────────────────────────────────────────────────────────

def validate_polyline(
    points_si: list,
    *,
    name: str = '<polyline>',
) -> PolylineValidationResult:
    """Validate a closed polyline.

    Parameters
    ----------
    points_si
        List of (x, y) tuples in SI metres. The polyline is treated as
        closed — last point auto-connects to first.
    name
        Name used in error messages so the user can locate the offender
        in the source file.

    Returns
    -------
    PolylineValidationResult
        ``.errors`` lists fatal problems. ``.warnings`` lists probable
        problems. ``.ok`` is True iff errors is empty.
    """
    result = PolylineValidationResult()
    n = len(points_si)

    # ── 1. Point count ───────────────────────────────────────────────────────
    if n < 3:
        result.errors.append(
            f"Polyline '{name}' has {n} point(s). A closed polyline needs "
            f"at least 3 distinct points to define an area."
        )
        return result   # remaining checks meaningless

    # ── 2. Explicit closing point ────────────────────────────────────────────
    # Kenforma auto-closes by wrapping last → first. If the user has
    # already written the closing point, the last edge has length 0
    # and the GLSL SDF emitter produces wrong winding numbers.
    if _dist_sq(points_si[0], points_si[-1]) < _POSITION_EPS_SQ:
        result.warnings.append(
            f"Polyline '{name}' starts and ends at the same point — "
            f"kenforma auto-closes the polyline by wrapping the last "
            f"vertex to the first, so an explicit closing point creates "
            f"a degenerate zero-length edge. Remove the trailing duplicate."
        )

    # ── 3. Consecutive duplicate points ──────────────────────────────────────
    # Each duplicate creates a zero-length edge → degenerate SDF normal.
    duplicate_indices = []
    for i in range(n):
        j = (i + 1) % n
        if i == n - 1:
            # The wrap-around case is the explicit-close check above —
            # skip here to avoid double-reporting.
            continue
        if _dist_sq(points_si[i], points_si[j]) < _POSITION_EPS_SQ:
            duplicate_indices.append(i)
    if duplicate_indices:
        if len(duplicate_indices) == 1:
            result.warnings.append(
                f"Polyline '{name}' has a duplicate consecutive point at "
                f"index {duplicate_indices[0]}. This creates a zero-length "
                f"edge; remove one of the duplicates."
            )
        else:
            result.warnings.append(
                f"Polyline '{name}' has {len(duplicate_indices)} duplicate "
                f"consecutive point pairs (at indices "
                f"{duplicate_indices[:5]}{'…' if len(duplicate_indices) > 5 else ''}). "
                f"Each creates a zero-length edge."
            )

    # ── 4. Self-intersection ─────────────────────────────────────────────────
    # Done BEFORE the zero-area check because some self-intersecting
    # polylines (e.g. an hourglass) have signed area = 0 by cancellation —
    # the even-odd-rule rendered area is nonzero, so we want to report
    # self-intersection rather than "zero area".
    #
    # O(n²) pairwise edge check. For n up to a few hundred this is fine
    # (< 1 ms). If sketches grow much larger, swap to a sweep-line
    # algorithm — but YAGNI for now.
    #
    # For each pair of non-adjacent edges, test proper intersection.
    # Edges are (i, i+1) wrapping; adjacency means sharing an endpoint.
    intersections: list[tuple[int, int]] = []
    for i in range(n):
        a = points_si[i]
        b = points_si[(i + 1) % n]
        for j in range(i + 2, n):
            # Skip the wrap-around pair (edge 0 and edge n-1 are adjacent
            # through point 0).
            if i == 0 and j == n - 1:
                continue
            c = points_si[j]
            d = points_si[(j + 1) % n]
            if _segments_intersect(a, b, c, d, shared_endpoint=False):
                intersections.append((i, j))
                # Bail out after finding several so the warning isn't
                # a wall of text on highly self-tangled inputs.
                if len(intersections) >= 5:
                    break
        if len(intersections) >= 5:
            break

    if intersections:
        pairs = ', '.join(f'({i}-{i+1}) × ({j}-{(j+1) % n})'
                          for i, j in intersections)
        result.warnings.append(
            f"Polyline '{name}' is self-intersecting at edge pair(s): "
            f"{pairs}. The SDF will use even-odd winding which probably "
            f"isn't what you want — split the profile into two sketches "
            f"or reorder vertices so the polyline traces a simple closed "
            f"curve."
        )

    # ── 5. Zero-area / fully collinear ───────────────────────────────────────
    # Skip when self-intersection was already reported — a self-intersecting
    # polygon may have signed area = 0 by cancellation but is not actually
    # degenerate.
    if not intersections:
        area_2x = _signed_area_2x(points_si)
        if abs(area_2x) < 2.0 * _AREA_EPS_SI:
            result.errors.append(
                f"Polyline '{name}' has zero (or near-zero) area — all "
                f"points lie on a single line. A closed polyline needs to "
                f"enclose a non-zero region."
            )

    return result


# ── Convexity check (Tier 3.3) ────────────────────────────────────────────────

# Collinearity tolerance for orientation tests when checking convexity.
# A cross product magnitude below this is treated as collinear, which
# is fine for convexity (a straight stretch of vertices doesn't break
# convexity).
_ORIENT_EPS = 1e-15


def is_polygon_convex(points_si: list) -> bool:
    """True iff the closed polyline traces a convex polygon.

    A polygon is convex iff all interior angles are ≤ 180°, which is
    equivalent to all consecutive-triplet cross products having the
    same sign (modulo zeros for collinear runs).

    Returns False if the polygon has fewer than 3 distinct points, or
    is self-intersecting. Returns True for triangles. Collinear edges
    are allowed — they don't break convexity.

    Parameters
    ----------
    points_si
        List of (x, y) tuples in any units (the test is sign-only,
        so units don't matter).

    Notes
    -----
    Doesn't detect self-intersection — that's a separate concern in
    `validate_polyline()`. A self-intersecting polygon could pass this
    convexity test if every triplet's cross product has the same sign,
    so callers should run `validate_polyline()` first if that matters.
    """
    n = len(points_si)
    if n < 3:
        return False

    sign_seen = 0   # +1 or -1, set on the first non-zero cross product
    for i in range(n):
        p = points_si[i]
        q = points_si[(i + 1) % n]
        r = points_si[(i + 2) % n]
        cross = _orient(p, q, r)
        if abs(cross) < _ORIENT_EPS:
            continue   # collinear triplet — doesn't break convexity
        s = 1 if cross > 0 else -1
        if sign_seen == 0:
            sign_seen = s
        elif s != sign_seen:
            return False   # sign flip → concave vertex found

    return True


def signed_radial_extents(
    points_si: list,
    axis_point: tuple,
    axis_dir:   tuple,
) -> tuple:
    """Return (min_signed, max_signed) perpendicular distances from polyline
    vertices to a 2D axis line, in the sketch plane.

    The polygon is entirely on one side of the axis iff `min_signed` and
    `max_signed` share a sign (both ≥ 0 or both ≤ 0). When they bracket
    zero, the polygon crosses the axis — a revolve cannot represent that
    correctly because the SDF's radial coordinate is always non-negative.

    Convention
    ----------
    "Signed radial distance" of a point P w.r.t. an axis line:
    project (P - axis_point) onto the direction perpendicular to
    `axis_dir` in the sketch plane. The sign of this projection
    indicates which half-plane of the axis P lies in. The specific
    rotation convention (clockwise vs counter-clockwise) doesn't
    affect the "polygon crosses the axis" question — that question
    only asks whether all signs agree.

    Parameters
    ----------
    points_si
        List of (x, y) tuples in the sketch plane, in SI metres.
    axis_point
        A point on the axis, in sketch-plane coords (2D).
    axis_dir
        Direction vector along the axis, in sketch-plane coords (2D).
        Need not be normalized.

    Returns
    -------
    (float, float)
        (min, max) signed perpendicular distances across all vertices.
        Returns (0.0, 0.0) for empty input.
    """
    if not points_si:
        return (0.0, 0.0)
    ax_x, ax_y = axis_point
    ad_x, ad_y = axis_dir
    norm = (ad_x * ad_x + ad_y * ad_y) ** 0.5 or 1.0
    ad_x /= norm
    ad_y /= norm
    # 90° clockwise rotation of (ad_x, ad_y) is (ad_y, -ad_x).
    # We use clockwise so an axis along +y gives perpendicular along +x.
    px_perp =  ad_y
    py_perp = -ad_x

    min_d =  float('inf')
    max_d = -float('inf')
    for p in points_si:
        d = (p[0] - ax_x) * px_perp + (p[1] - ax_y) * py_perp
        if d < min_d: min_d = d
        if d > max_d: max_d = d
    return (min_d, max_d)


def polygon_crosses_axis(
    points_si: list,
    axis_point: tuple,
    axis_dir:   tuple,
    eps: float = 1e-9,
) -> bool:
    """True iff the polygon has vertices on both sides of the axis line.

    Convenience wrapper around `signed_radial_extents`. The `eps`
    tolerance treats a polygon vertex within `eps` of the axis as
    "on the axis", not as crossing — that's correct for the common
    "polygon touches the axis at a point" case (e.g., a revolved
    profile whose innermost vertex sits exactly on the rotation axis).
    """
    min_d, max_d = signed_radial_extents(points_si, axis_point, axis_dir)
    return (min_d < -eps) and (max_d > eps)
