"""
kenforma.drawing.binding.occ_attrs
==================================
Extract geometric attributes from a TopoDS_Face for binding.

This module is the "OCC half" of the face-binding pipeline. Given an
OCC face, it returns a dict containing:

  - ``kind``: surface kind name ('plane' / 'cylinder' / 'cone' /
    'sphere' / 'torus' / 'extruded_ellipse' / 'revolved_ellipse' /
    'extruded_hyperbola' / 'revolved_hyperbola' /
    'extruded_parabola' / 'revolved_parabola' /
    'extruded_bezier' / 'revolved_bezier' / 'extruded_bspline' /
    'revolved_bspline' /     'bezier_surface' /
    'bspline_surface' / 'canal' / 'pipe' / 'loft' /
    'hyperboloid' / 'paraboloid' / 'ellipsoid' /
    'hyperbolic_paraboloid' /
    'elliptic_paraboloid' /
    'elliptic_cone' /
    'elliptic_cylinder' /
    'hyperbolic_cylinder' /
    'parabolic_cylinder' /
    'hyperbolic_cone' /
    'parabolic_cone' /
    'other'). A right circular
    ``SurfaceOfExtrusion`` (circle
    extruded along its own axis) reports ``cylinder`` — the
    infinite surface is a cylinder; S1 naming still uses the
    OCC type prefix (``extrusion_N``). A line extruded along a
    non-parallel pull reports ``plane`` (normal = line × pull);
    S1 naming still uses ``extrusion_N``. A circle revolved about
    a line reports ``sphere`` (meridian) or ``torus`` (offset
    generating circle); a line revolved about a line reports
    ``cylinder`` (parallel offset) or ``cone`` (intersecting);
    S1 naming still uses ``revolution_N``. ``MakeFace`` of that
    leftover stores a ``RectangularTrimmedSurface`` (adaptor
    reports ``OtherSurface``); peel the trim and reuse the
    same circle / line / ellipse path.     An ``OffsetSurface``
    of a plane / cylinder / cone / sphere / torus reports that
    analytic (the offset equation); S1 naming still uses
    ``offset_N``. A cone offset slides the apex along the
    axis by ``offset / sin(α)`` (Wave 140 parked this).
    |α| ≈ 0 (cylinder-like) or |α| ≈ π/2 (plane-like)
    stays ``other`` so plane-phantom 0 stays 0. An
    ``OffsetSurface`` of a ``SurfaceOfLinearExtrusion``
    leftover (line → plane, circle → cylinder) reports
    that same analytic after the offset is applied; peel
    the rectangular trim first.     An ``OffsetSurface`` of a
    ``SurfaceOfRevolution`` leftover (circle → sphere /
    torus, line → cylinder / cone) peels the same wrap
    and reports that analytic after the offset. An
    ``OffsetSurface`` of a torus leftover peels the same
    wrap and reports the grown torus (minor radius grows;
    major stays). An ``OffsetSurface`` of a sphere leftover
    peels the same     wrap and reports the grown sphere
    (centre stays; radius grows). An ``OffsetSurface`` of
    a cone leftover (canonic cone, or revolution of an
    intersecting line) peels the same wrap and reports
    the slid cone (same axis and half-angle; apex slides
    by ``offset / sin(α)``).     An ``OffsetSurface`` of
    a plane leftover (canonic plane, or extrusion of a
    non-parallel line) peels the same wrap and reports
    the slid plane (point slides along the normal). An
    ``OffsetSurface`` of a cylinder leftover (canonic
    cylinder, or extrusion of a circle along its axis)
    peels the same wrap and reports the grown cylinder
    (radius grows; axis stays). An
    ``OffsetSurface`` of an extruded-ellipse leftover
    peels the same wrap and reports that extrusion
    plus the leftover offset (do not invent grown
    major / minor — the offset of an ellipse is not
    an ellipse). An ``OffsetSurface`` of a
    revolved-ellipse leftover peels the same wrap
    and reports that revolution plus the leftover
    offset (do not invent grown major / minor —
    the offset of a revolved ellipse is not a
    revolved ellipse).     An ``OffsetSurface`` of an
    extruded-hyperbola leftover peels the same wrap
    and reports that extrusion plus the leftover
    offset (do not invent grown major / minor —
    the offset of a hyperbola is not a hyperbola).
    An ``OffsetSurface`` of a revolved-hyperbola
    leftover peels the same wrap and reports that
    revolution plus the leftover offset (do not
    invent grown major / minor — the offset of a
    revolved hyperbola is not a revolved hyperbola).
    An ``OffsetSurface`` of an extruded-parabola
    leftover peels the same wrap and reports that
    extrusion plus the leftover offset (do not
    invent a grown focal — the offset of a
    parabola is not a parabola). An
    ``OffsetSurface`` of a revolved-parabola
    leftover peels the same wrap and reports that
    revolution plus the leftover offset (do not
    invent a grown focal — the offset of a
    revolved parabola is not a revolved parabola).
    An ``OffsetSurface`` of an extruded-bezier
    leftover peels the same wrap and reports that
    extrusion plus the leftover offset (do not
    invent grown poles — the offset of a bezier
    is not a bezier). An
    ``OffsetSurface`` of a revolved-bezier
    leftover peels the same wrap and reports that
    revolution plus the leftover offset (do not
    invent grown poles — the offset of a
    revolved bezier is not a revolved bezier).
    An ``OffsetSurface`` of an extruded-bspline
    leftover (multi-span; a single-span BSpline
    of the same poles is the Wave 157 / 158
    bezier leftover) peels the same wrap and
    reports that extrusion plus the leftover
    offset (do not invent grown poles / knots —
    the offset of a bspline is not a bspline).
    An ``OffsetSurface`` of a revolved-bspline
    leftover (multi-span; a single-span BSpline
    of the same poles is the Wave 157 / 158
    bezier leftover) peels the same wrap and
    reports that revolution plus the leftover
    offset (do not invent grown poles / knots —
    the offset of a revolved bspline is not a
    revolved bspline). An
    ``OffsetSurface`` of a BezierSurface leftover
    (a genuine 2-D patch; a single-span
    BSplineSurface of the same poles is this
    leftover, not a grown bezier) peels the same
    wrap and reports that patch plus the leftover
    offset (do not invent grown poles — the
    offset of a bezier patch is not a bezier
    patch). An
    ``OffsetSurface`` of a multi-span
    BSplineSurface leftover (a genuine 2-D
    patch; a single-span BSplineSurface of the
    same poles is the Wave 161 bezier leftover)
    peels the same wrap and reports that patch
    plus the leftover offset (do not invent
    grown poles / knots — the offset of a
    bspline patch is not a bspline patch). An
    ``OffsetSurface`` of a canal leftover
    (tapered-arc pipe; MakePipeShell leaves a
    BSpline that Wave 162 would otherwise claim)
    peels the same wrap and reports that canal
    plus the leftover offset (do not invent
    grown minor radii — the offset of a canal
    is not a grown canal). A canal BSpline
    stays on this path, not the Wave 162
    patch path (#999 honesty). An
    ``OffsetSurface`` of a pipe leftover
    (circular sections along a non-circular
    spine; MakePipeShell leaves a BSpline
    that Wave 162 would otherwise claim)
    peels the same wrap and reports that pipe
    plus the leftover offset (do not invent
    grown minor radii — the offset of a pipe
    is not a grown pipe). A pipe BSpline
    stays on this path, not the Wave 162
    patch path (#999 honesty). A circular
    spine stays on the canal / torus path.
    A linear spine stays on the cylinder /
    cone path. An
    ``OffsetSurface`` of a loft leftover
    (ThruSections / multi-section elliptical
    BSpline that Wave 162 would otherwise
    claim as a generic dish) peels the same
    wrap and reports that loft plus the
    leftover offset (do not invent grown
    loft sections — the offset of a loft is
    not a grown loft). A loft BSpline stays
    on this path, not the Wave 162 patch
    path (#999 honesty). Circular sections
    stay on the pipe / canal / torus /
    cylinder / cone path. An
    ``OffsetSurface`` of a nested
    ``OffsetSurface`` leftover (Offset∘Offset
    of a plane / cylinder / cone / sphere /
    torus) peels both wraps and reports the
    innermost analytic plus the leftover
    offset (do not invent grown radii — the
    offset of an offset analytic is not a
    grown analytic). A single Offset wrap
    stays on the Wave 140–150 path. An
    ``OffsetSurface`` of a hyperboloid leftover
    (SurfaceOfRevolution of a tilted skew line)
    peels the same wrap and reports that
    hyperboloid plus the leftover offset (do
    not invent a grown throat — the offset of
    a hyperboloid is not a grown hyperboloid).
    A cylinder / cone line-revolution stays
    first-class. A revolved-hyperbola curve
    stays on the #978 path. An
    ``OffsetSurface`` of a paraboloid leftover
    (SurfaceOfRevolution of an on-axis
    parabola — vertex on the axis, symmetry
    // the pull) peels the same wrap and
    reports that paraboloid plus the leftover
    offset (do not invent a grown focal —
    the offset of a paraboloid is not a
    grown paraboloid). An off-axis parabola
    stays on the #993 path. An
    ``OffsetSurface`` of an ellipsoid leftover
    (SurfaceOfRevolution of an on-axis
    ellipse — centre on the axis, major or
    minor // the pull) peels the same wrap
    and reports that ellipsoid plus the leftover
    offset (do not invent grown major / minor —
    the     offset of an ellipsoid is not a
    grown ellipsoid). An off-axis ellipse
    stays on the #967 path.     An
    ``OffsetSurface`` of a hyperbolic-
    paraboloid leftover (bilinear saddle
    — degree 1×1, 2×2 poles, not a plane
    and not a ruled extrusion) peels the
    same wrap and reports that saddle plus
    the leftover offset (do not invent
    grown poles — the offset of a
    hyperbolic paraboloid is not a grown
    hyperbolic paraboloid). An
    ``OffsetSurface`` of an elliptic-
    paraboloid leftover (degree 2×2,
    3×3 poles, constant second
    differences of the same sign —
    not a revolution paraboloid and
    not a bilinear saddle) peels the
    same wrap and reports that dish
    plus the leftover offset (do not
    invent grown poles — the offset
    of an elliptic paraboloid is not
    a grown elliptic paraboloid). An
    ``OffsetSurface`` of an elliptic-
    cone leftover (degree 2×1, 3×2
    poles, concurrent rulings to one
    apex, non-circular section — not
    a circular cone and not a ruled
    extrusion) peels the same wrap
    and reports that leftover plus
    the leftover offset (do not
    invent grown poles / semi-axes —
    the offset of an elliptic cone
    is not a grown elliptic cone). A
    circular cone stays on the #944
    / #913 path. A circular
    paraboloid of revolution stays
    on the #1065 path. A bilinear
    saddle stays on the #1077 path.
    A generic degree-2 dish stays on
    the #1022 path. A
    planar patch stays on the #947 /
    #896 plane path. A ruled BezierSurface
    with parallel rulings and a non-circular
    section is the Wave 173 elliptic-cylinder
    leftover (not a circular #956 cylinder,
    not a concurrent-ruling #1089 elliptic
    cone). A mid-pole outside the circular
    case is the Wave 174 hyperbolic-cylinder
    leftover. Equal radii whose mid-pole
    sits off the chord bisector is the
    Wave 175 parabolic-cylinder leftover
    (not a circular #956 cylinder). A
    concurrent-ruling leftover whose
    mid-pole sits outside the circular
    case is the Wave 176 hyperbolic-cone
    leftover (not a circular #944 cone,
    not a flattened #1089 elliptic cone).
    Equal radii whose mid-pole sits
    off the chord bisector is the Wave
    177 parabolic-cone leftover (not a
    circular #944 cone). An
    ``OffsetSurface`` of an ``other``
    leftover (oblique circle extrusion,
    tilted-circle revolution — named
    extrusion / revolution handles
    already refused) peels the same
    wrap and reports ``other`` plus the
    leftover offset. Bbox-only; do not
    invent an analytic kind. Canal /
    pipe / named leftovers stay
    first-class. A
    SurfaceOfLinearExtrusion of a
    bezier / bspline stays on the #999 /
    #1011 path. An equal-radius arc is the
    torus leftover.
    A parallel
    line-extrusion (the surface collapses to the line)
    stays ``other``.
  - geometry-specific parameters (normal + point for planes, axis +
    radius for cylinders, etc.)
  - 3D bounding box

The matching scorer in ``match.py`` consumes these attrs together with
the expected attrs derived from a NamedFace in ``expected.py``.

This file is OCC-dependent. Everything else in ``binding/`` is pure
Python and runs in the sandbox.
"""

from __future__ import annotations

import math
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    pass

#: Memo of :func:`occ_face_attrs`. A named-face walk used to classify
#: every OCC face of the solid once per named face (and
#: ``seam_split_groups`` classified them again). The iso-curve
#: samplers sit on that path, so the cost grew with the square of
#: the face count. The key is the TShape address, the composed
#: location's 3×4 fingerprint, the orientation, and the
#: un-located surface handle's pointer.
#: ``TopLoc_Location.HashCode()`` without an upper bound is a
#: weak key (pythonocc 7 vs 8; distinct placements can collide).
#: The fingerprint is the placement itself, so six located vanes
#: at 60° are six cache entries, not three paired angles.
#: ``BRep_Tool.Surface(face)`` (one argument) returns a new
#: located copy whenever that location is not identity, so the
#: pointer never repeats and the face never hits.
#: ``Surface(face, loc)`` returns the stored handle and the
#: composed location (the shape location times the location on
#: the TFace). A face moved to another location has a different
#: fingerprint and must not be served this face's values.
#: ``BRep_Builder.UpdateFace`` swaps the surface and keeps the
#: TShape, so a key without the surface pointer serves the old
#: radius. The pointer is identity, not a comparison of the
#: surface's values. The stored face, surface, and location are
#: held so a recycled address cannot alias another shape; a hit
#: also requires ``IsSame``, the same surface pointer, and
#: ``TopLoc_Location.IsEqual``.
#:
#: A tolerance-only ``BRep_Builder.UpdateFace(face, tol)`` changes
#: none of those, so the cached ``bbox`` keeps the padding from
#: the tolerance at the first read. Nothing in kenforma calls
#: that overload. The key does not include the tolerance.
_OCC_FACE_ATTRS_CACHE: dict = {}
_OCC_FACE_ATTRS_CACHE_MAX = 20000


def _occ_face_attrs_cache_key(occ_face, surf, loc):
    try:
        from kenforma.geometry.located import location_fingerprint

        return (
            int(occ_face.TShape().this),
            location_fingerprint(loc),
            int(occ_face.Orientation()),
            int(surf.this),
        )
    except Exception:
        return None


def _occ_face_attrs_cached(occ_face) -> dict:
    """``occ_face_attrs`` with a shape-identity memo.

    Returns a shallow copy. Callers may add keys; the memo keeps
    the dict it stored. A surface swap on the same TShape misses.
    A different composed location misses, so a moved face is not
    served another placement's point or bbox.

    A tolerance-only ``BRep_Builder.UpdateFace(face, tol)`` leaves
    this memo's ``bbox`` stale: the tolerance is not part of the
    key, and nothing in kenforma calls that overload.
    """
    surf, loc = _surface_and_location(occ_face)
    key = (
        _occ_face_attrs_cache_key(occ_face, surf, loc)
        if surf is not None else None
    )
    if key is not None:
        hit = _OCC_FACE_ATTRS_CACHE.get(key)
        if hit is not None:
            cached_face, cached_surf, cached_loc, attrs = hit
            try:
                same = (
                    cached_face.IsSame(occ_face)
                    and int(cached_face.Orientation())
                    == int(occ_face.Orientation())
                    and int(cached_surf.this) == int(surf.this)
                    and cached_loc.IsEqual(loc)
                )
            except Exception:
                same = False
            if same:
                return dict(attrs)
    attrs = _occ_face_attrs_uncached(occ_face)
    if key is not None:
        if len(_OCC_FACE_ATTRS_CACHE) >= _OCC_FACE_ATTRS_CACHE_MAX:
            _OCC_FACE_ATTRS_CACHE.clear()
        _OCC_FACE_ATTRS_CACHE[key] = (occ_face, surf, loc, dict(attrs))
    return dict(attrs)


def occ_face_attrs(occ_face) -> dict:
    return _occ_face_attrs_cached(occ_face)


def _occ_face_attrs_uncached(occ_face) -> dict:
    """Return a dict of attributes for an OCC ``TopoDS_Face``.

    Output shape::

        {
            'kind':   'plane' | 'cylinder' | 'cone' | 'sphere' | 'torus'
                      | 'extruded_ellipse' | 'revolved_ellipse'
                      | 'extruded_hyperbola' | 'revolved_hyperbola'
                      | 'extruded_parabola' | 'revolved_parabola'
                      | 'extruded_bezier' | 'revolved_bezier'
                      | 'extruded_bspline' | 'revolved_bspline'
                      | 'bezier_surface' | 'bspline_surface'
                      | 'canal' | 'pipe' | 'loft' | 'hyperboloid'
                      | 'paraboloid' | 'ellipsoid'
                      | 'hyperbolic_paraboloid'
                      | 'elliptic_paraboloid'
                      | 'elliptic_cone'
                      | 'elliptic_cylinder'
                      | 'hyperbolic_cylinder'
                      | 'parabolic_cylinder'
                      | 'hyperbolic_cone'
                      | 'parabolic_cone'
                      | 'other',
            # Wave 178: Offset of an other leftover
            # (unclassified extrusion / revolution)
            # stays other + leftover offset. Bbox-only.
            # Wave 179: Offset of a nested Offset-of-other
            # leftover (Offset∘Offset of that unclassified
            # leftover) stays other + leftover offset.
            # Wave 180: Offset of a triple-nested
            # Offset-of-other leftover (exactly 3 Offset
            # wraps) stays other + leftover offset.
            # Wave 181: Offset of a quadruple-nested
            # Offset-of-other leftover (exactly 4 Offset
            # wraps) stays other + leftover offset.
            # Wave 182: Offset of a quintuple-nested
            # Offset-of-other leftover (exactly 5 Offset
            # wraps) stays other + leftover offset.
            # Wave 183: Offset of a sextuple-nested
            # Offset-of-other leftover (exactly 6 Offset
            # wraps) stays other + leftover offset.
            # Wave 184: Offset of a septuple-nested
            # Offset-of-other leftover (exactly 7 Offset
            # wraps) stays other + leftover offset.
            # Wave 185: Offset of an octuple-nested
            # Offset-of-other leftover (exactly 8 Offset
            # wraps) stays other + leftover offset.
            # Wave 186: Offset of a nonuple-nested
            # Offset-of-other leftover (exactly 9 Offset
            # wraps) stays other + leftover offset.
            # Wave 187: Offset of a decuple-nested
            # Offset-of-other leftover (exactly 10 Offset
            # wraps) stays other + leftover offset.
            # Wave 188: Offset of an undecuple-nested
            # Offset-of-other leftover (exactly 11 Offset
            # wraps) stays other + leftover offset.
            # Wave 189: Offset of a duodecuple-nested
            # Offset-of-other leftover (exactly 12 Offset
            # wraps) stays other + leftover offset.
            # Wave 190: Offset of a tredecuple-nested
            # Offset-of-other leftover (exactly 13 Offset
            # wraps) stays other + leftover offset.
            # Wave 191: Offset of a quattuordecuple-nested
            # Offset-of-other leftover (exactly 14 Offset
            # wraps) stays other + leftover offset.
            # Wave 192: Offset of a quindecuple-nested
            # Offset-of-other leftover (exactly 15 Offset
            # wraps) stays other + leftover offset.
            # Wave 193: Offset of a sexdecuple-nested
            # Offset-of-other leftover (exactly 16 Offset
            # wraps) stays other + leftover offset.
            # Wave 194: Offset of a septdecuple-nested
            # Offset-of-other leftover (exactly 17 Offset
            # wraps) stays other + leftover offset.
            # Wave 195: Offset of an octodecuple-nested
            # Offset-of-other leftover (exactly 18 Offset
            # wraps) stays other + leftover offset.
            # Wave 196: Offset of a novemdecuple-nested
            # Offset-of-other leftover (exactly 19 Offset
            # wraps) stays other + leftover offset.
            # Wave 197: Offset of a vicenary-nested
            # Offset-of-other leftover (exactly 20 Offset
            # wraps) stays other + leftover offset.
            # Wave 198: Offset of an unviguple-nested
            # Offset-of-other leftover (exactly 21 Offset
            # wraps) stays other + leftover offset.
            # Wave 199: Offset of a duoviguple-nested
            # Offset-of-other leftover (exactly 22 Offset
            # wraps) stays other + leftover offset.
            # Wave 200: Offset of a treviguple-nested
            # Offset-of-other leftover (exactly 23 Offset
            # wraps) stays other + leftover offset.
            # Wave 201: Offset of a quattuorviguple-nested
            # Offset-of-other leftover (exactly 24 Offset
            # wraps) stays other + leftover offset.
            # Wave 202: Offset of a quinviguple-nested
            # Offset-of-other leftover (exactly 25 Offset wraps)
            # stays other + leftover offset.
            # Wave 203: Offset of a sexviguple-nested
            # Offset-of-other leftover (exactly 26 Offset wraps)
            # stays other + leftover offset.
            # Wave 204: Offset of a septviguple-nested
            # Offset-of-other leftover (exactly 27 Offset wraps)
            # stays other + leftover offset.
            # Wave 205: Offset of an octoviguple-nested
            # Offset-of-other leftover (exactly 28 Offset wraps)
            # stays other + leftover offset.
            # Wave 206: Offset of a novemviguple-nested
            # Offset-of-other leftover (exactly 29 Offset wraps)
            # stays other + leftover offset.
            # Wave 207: Offset of a trigintuple-nested
            # Offset-of-other leftover (exactly 30 Offset wraps)
            # stays other + leftover offset.
            # Wave 208: Offset of an untrigintuple-nested
            # Offset-of-other leftover (exactly 31 Offset wraps)
            # stays other + leftover offset.
            # Wave 210: Offset of a duotrigintuple-nested
            # Offset-of-other leftover (exactly 32 Offset wraps)
            # stays other + leftover offset.
            # Wave 211: Offset of a tretrigintuple-nested
            # Offset-of-other leftover (exactly 33 Offset wraps)
            # stays other + leftover offset.
            # Wave 212: Offset of a quattuortrigintuple-nested
            # Offset-of-other leftover (exactly 34 Offset wraps)
            # stays other + leftover offset.
            # Wave 213: Offset of a quintrigintuple-nested
            # Offset-of-other leftover (exactly 35 Offset wraps)
            # stays other + leftover offset.
            # Wave 214: Offset of a sextrigintuple-nested
            # Offset-of-other leftover (exactly 36 Offset wraps)
            # stays other + leftover offset.
            # Wave 215: Offset of a septtrigintuple-nested
            # Offset-of-other leftover (exactly 37 Offset wraps)
            # stays other + leftover offset.
            # Do not invent an analytic kind.
            # Wave 216: Offset of an octotrigintuple-nested
            # Offset-of-other leftover (exactly 38 Offset wraps)
            # stays other + leftover offset.
            # Wave 217: Offset of a novemtrigintuple-nested
            # Offset-of-other leftover (exactly 39 Offset wraps)
            # stays other + leftover offset.
            # Wave 219: Offset of a quadragintuple-nested
            # Offset-of-other leftover (exactly 40 Offset wraps)
            # stays other + leftover offset.
            # Wave 220: Offset of an unquadragintuple-nested
            # Offset-of-other leftover (exactly 41 Offset wraps)
            # stays other + leftover offset.
            # Wave 221: Offset of a duoquadragintuple-nested
            # Offset-of-other leftover (exactly 42 Offset wraps)
            # stays other + leftover offset.
            # Wave 222: Offset of a trequadragintuple-nested
            # Offset-of-other leftover (exactly 43 Offset wraps)
            # stays other + leftover offset.
            # Wave 223: Offset of a quattuorquadragintuple-nested
            # Offset-of-other leftover (exactly 44 Offset wraps)
            # stays other + leftover offset.
            # Wave 224: Offset of a quinquadragintuple-nested
            # Offset-of-other leftover (exactly 45 Offset wraps)
            # stays other + leftover offset.
            # Wave 225: Offset of a sexquadragintuple-nested
            # Offset-of-other leftover (exactly 46 Offset wraps)
            # stays other + leftover offset.
            # Wave 226: Offset of a septquadragintuple-nested
            # Offset-of-other leftover (exactly 47 Offset wraps)
            # stays other + leftover offset.
            # Wave 227: Offset of an octoquadragintuple-nested
            # Offset-of-other leftover (exactly 48 Offset wraps)
            # stays other + leftover offset.
            # Wave 228: Offset of a novemquadragintuple-nested
            # Offset-of-other leftover (exactly 49 Offset wraps)
            # stays other + leftover offset.
            # Wave 229: Offset of a quinquagintuple-nested
            # Offset-of-other leftover (exactly 50 Offset wraps)
            # stays other + leftover offset.
            # Wave 230: Offset of an unquinquagintuple-nested
            # Offset-of-other leftover (exactly 51 Offset wraps)
            # stays other + leftover offset.
            # Wave 231: Offset of a duoquinquagintuple-nested
            # Offset-of-other leftover (exactly 52 Offset wraps)
            # stays other + leftover offset.
            # Wave 232: Offset of a tresquinquagintuple-nested
            # Offset-of-other leftover (exactly 53 Offset wraps)
            # stays other + leftover offset.
            # Wave 233: Offset of a quattuorquinquagintuple-nested
            # Offset-of-other leftover (exactly 54 Offset wraps)
            # stays other + leftover offset.
            # Wave 234: Offset of a quinquinquagintuple-nested
            # Offset-of-other leftover (exactly 55 Offset wraps)
            # stays other + leftover offset.
            # Wave 235: Offset of a sexquinquagintuple-nested
            # Offset-of-other leftover (exactly 56 Offset wraps)
            # stays other + leftover offset.
            # Wave 236: Offset of a septquinquagintuple-nested
            # Offset-of-other leftover (exactly 57 Offset wraps)
            # stays other + leftover offset.
            # Wave 237: Offset of an octoquinquagintuple-nested
            # Offset-of-other leftover (exactly 58 Offset wraps)
            # stays other + leftover offset.
            # Wave 238: Offset of a novemquinquagintuple-nested
            # Offset-of-other leftover (exactly 59 Offset wraps)
            # stays other + leftover offset.
            # Wave 239: Offset of a sexagintuple-nested
            # Offset-of-other leftover (exactly 60 Offset wraps)
            # stays other + leftover offset.
            # Wave 240: Offset of an unsexagintuple-nested
            # Offset-of-other leftover (exactly 61 Offset wraps)
            # stays other + leftover offset.
            # Wave 241: Offset of a duosexagintuple-nested
            # Offset-of-other leftover (exactly 62 Offset wraps)
            # stays other + leftover offset.
            # Wave 242: Offset of a tressexagintuple-nested
            # Offset-of-other leftover (exactly 63 Offset wraps)
            # stays other + leftover offset.
            # Wave 243: Offset of a quattuorsexagintuple-nested
            # Offset-of-other leftover (exactly 64 Offset wraps)
            # stays other + leftover offset.
            # Wave 244: Offset of a quinsexagintuple-nested
            # Offset-of-other leftover (exactly 65 Offset wraps)
            # stays other + leftover offset.
            # Wave 245: Offset of a sexsexagintuple-nested
            # Offset-of-other leftover (exactly 66 Offset wraps)
            # stays other + leftover offset.
            # Wave 246: Offset of a septsexagintuple-nested
            # Offset-of-other leftover (exactly 67 Offset wraps)
            # stays other + leftover offset.
            # Wave 247: Offset of an octosexagintuple-nested
            # Offset-of-other leftover (exactly 68 Offset wraps)
            # stays other + leftover offset.
            # Wave 248: Offset of a novemsexagintuple-nested
            # Offset-of-other leftover (exactly 69 Offset wraps)
            # stays other + leftover offset.
            # Wave 249: Offset of a septuagintuple-nested
            # Offset-of-other leftover (exactly 70 Offset wraps)
            # stays other + leftover offset.
            # Wave 250: Offset of an unseptuagintuple-nested
            # Offset-of-other leftover (exactly 71 Offset wraps)
            # stays other + leftover offset.
            # Wave 251: Offset of a duoseptuagintuple-nested
            # Offset-of-other leftover (exactly 72 Offset wraps)
            # stays other + leftover offset.
            # Wave 252: Offset of a tresseptuagintuple-nested
            # Offset-of-other leftover (exactly 73 Offset wraps)
            # stays other + leftover offset.
            # Wave 253: Offset of a quattuorseptuagintuple-nested
            # Offset-of-other leftover (exactly 74 Offset wraps)
            # stays other + leftover offset.
            # Wave 254: Offset of a quinseptuagintuple-nested
            # Offset-of-other leftover (exactly 75 Offset wraps)
            # stays other + leftover offset.
            # Wave 255: Offset of a sexseptuagintuple-nested
            # Offset-of-other leftover (exactly 76 Offset wraps)
            # stays other + leftover offset.
            # Wave 256: Offset of a septseptuagintuple-nested
            # Offset-of-other leftover (exactly 77 Offset wraps)
            # stays other + leftover offset.
            # Wave 257: Offset of an octoseptuagintuple-nested
            # Offset-of-other leftover (exactly 78 Offset wraps)
            # stays other + leftover offset.
            # Wave 258: Offset of a novemseptuagintuple-nested
            # Offset-of-other leftover (exactly 79 Offset wraps)
            # stays other + leftover offset.
            # Wave 259: Offset of an octogintuple-nested
            # Offset-of-other leftover (exactly 80 Offset wraps)
            # stays other + leftover offset.
            # Wave 260: Offset of an unoctogintuple-nested
            # Offset-of-other leftover (exactly 81 Offset wraps)
            # stays other + leftover offset.
            # Wave 261: Offset of a duoctogintuple-nested
            # Offset-of-other leftover (exactly 82 Offset wraps)
            # stays other + leftover offset.
            # Wave 262: Offset of a tresoctogintuple-nested
            # Offset-of-other leftover (≥83 Offset wraps)
            # stays other + leftover offset.
            # A circle extruded along its axis reports 'cylinder'.
            # A line extruded along a non-parallel pull reports 'plane'.
            # A circle revolved about a line reports 'sphere' / 'torus'.
            # A line revolved about a line reports 'cylinder' / 'cone'.
            # A RectangularTrimmedSurface wrap of that leftover
            # peels to the same analytic (MakeFace / vendor STEP).
            # An OffsetSurface of a plane / cylinder / cone / sphere /
            # torus reports that analytic (offset applied). An
            # OffsetSurface of a SurfaceOfLinearExtrusion leftover
            # (line → plane, circle → cylinder) reports that
            # analytic after the offset. An OffsetSurface of a
            # SurfaceOfRevolution leftover (circle → sphere /
            # torus, line → cylinder / cone) reports that
            # analytic after the offset. An OffsetSurface of
            # a torus leftover reports the grown torus.
            # An OffsetSurface of a sphere leftover reports
            # the grown sphere. An OffsetSurface of a cone
            # leftover (canonic cone, or revolution of an
            # intersecting line) reports that slid cone
            # after the offset. An OffsetSurface of a
            # plane leftover (canonic plane, or extrusion
            # of a non-parallel line) reports that slid
            # plane after the offset. An OffsetSurface of
            # a cylinder leftover (canonic cylinder, or
            # extrusion of a circle along its axis)
            # reports that grown cylinder after the
            # offset. An OffsetSurface of an
            # extruded-ellipse leftover reports that
            # extrusion plus the leftover offset (do
            # not invent grown major / minor). An
            # OffsetSurface of an extruded-hyperbola
            # leftover reports that extrusion plus
            # the leftover offset (do not invent
            # grown major / minor). An
            # OffsetSurface of a revolved-hyperbola
            # leftover reports that revolution plus
            # the leftover offset (do not invent
            # grown major / minor). An
            # OffsetSurface of an extruded-parabola
            # leftover reports that extrusion plus
            # the leftover offset (do not invent
            # a grown focal). An
            # OffsetSurface of a revolved-parabola
            # leftover reports that revolution plus
            # the leftover offset (do not invent
            # a grown focal). An
            # OffsetSurface of an extruded-bezier
            # leftover reports that extrusion plus
            # the leftover offset (do not invent
            # grown poles). An
            # OffsetSurface of a revolved-bezier
            # leftover reports that revolution plus
            # the leftover offset (do not invent
            # grown poles). An
            # OffsetSurface of an extruded-bspline
            # leftover reports that extrusion plus
            # the leftover offset (do not invent
            # grown poles / knots). An
            # OffsetSurface of a revolved-bspline
            # leftover reports that revolution plus
            # the leftover offset (do not invent
            # grown poles / knots). An
            # OffsetSurface of a BezierSurface leftover
            # reports that patch plus the leftover
            # offset (do not invent grown poles). An
            # OffsetSurface of a multi-span
            # BSplineSurface leftover reports that
            # patch plus the leftover offset (do not
            # invent grown poles / knots). An
            # OffsetSurface of a canal leftover
            # reports that canal plus the leftover
            # offset (do not invent grown minor
            # radii). A revolved-ellipse basis
            # stays other. A near-plane or
            # near-cylinder cone offset stays other.
            'point':  (x, y, z),     # for planes (a point on the plane)
            'normal': (nx, ny, nz),  # for planes
            'axis':   (ax, ay, az),  # for cylinders/cones
            'radius': float,         # for cylinders/spheres
            'bbox':   (x0, y0, z0, x1, y1, z1),
        }

    Keys other than ``kind`` may be missing depending on surface
    kind. The scorer in ``match.py`` reads only what's relevant
    per kind, so partial dicts are safe.
    """
    from OCC.Core.BRepAdaptor import BRepAdaptor_Surface
    from OCC.Core.GeomAbs import (
        GeomAbs_Plane, GeomAbs_Cylinder, GeomAbs_Cone,
        GeomAbs_Sphere, GeomAbs_Torus, GeomAbs_SurfaceOfExtrusion,
        GeomAbs_SurfaceOfRevolution, GeomAbs_OffsetSurface,
        GeomAbs_Ellipse, GeomAbs_Circle, GeomAbs_Line,
        GeomAbs_Hyperbola, GeomAbs_Parabola,
        GeomAbs_BezierCurve, GeomAbs_BSplineCurve,
    )
    from OCC.Core.Bnd import Bnd_Box
    from OCC.Core.BRepBndLib import brepbndlib

    surf = BRepAdaptor_Surface(occ_face)
    kind = surf.GetType()

    # Always compute the 3D bbox — useful for tiebreaking when surface
    # kinds and positions match (e.g. two coaxial cylinders).
    bnd = Bnd_Box()
    brepbndlib.Add(occ_face, bnd)
    if not bnd.IsVoid():
        x0, y0, z0, x1, y1, z1 = bnd.Get()
        bbox = (x0, y0, z0, x1, y1, z1)
    else:
        bbox = None

    # Wave 140: unwrap RectangularTrimmedSurface and classify the
    # basis *before* trusting BRepAdaptor.GetType(). MakeFace of a
    # SurfaceOfRevolution stores a trim; the adaptor may report
    # OtherSurface or Revolution with an empty Axe. Prefer
    # BRep_Tool.Surface → peel → Geom_SurfaceOfRevolution.
    stored = _face_geom_surface(occ_face)
    if stored is not None and _geom_dynamic_name(stored) not in (
        'Geom_Plane',
        'Geom_CylindricalSurface',
        'Geom_ConicalSurface',
        'Geom_SphericalSurface',
        'Geom_ToroidalSurface',
    ):
        extracted = _geom_revolution_handle_as_analytic(stored, bbox)
        if extracted is not None:
            return _apply_plane_face_orientation(occ_face, extracted)
        # Wave 144: same peel-then-handle lesson for a
        # SurfaceOfLinearExtrusion leftover (and an Offset of
        # one). Adaptor type may be Extrusion / Offset /
        # OtherSurface with an empty Direction / BasisCurve.
        extracted = _geom_extrusion_handle_as_analytic(stored, bbox)
        if extracted is not None:
            return _apply_plane_face_orientation(occ_face, extracted)
        # Wave 145: Offset of a SurfaceOfRevolution leftover.
        # Adaptor type may be Revolution / Offset / OtherSurface
        # with an empty Axe (MakeFace of Offset(Revolution)).
        extracted = _offset_revolution_handle_as_analytic(stored, bbox)
        if extracted is not None:
            return _apply_plane_face_orientation(occ_face, extracted)
        # Wave 166: Offset of a nested OffsetSurface leftover
        # (Offset∘Offset of a five-analytic). Must run before
        # Wave 146–150 — those handlers call Surface() and
        # invent a grown analytic. Keep the leftover offset
        # as an identity field. Do not invent grown radii.
        extracted = _offset_nested_offset_handle_as_analytic(stored, bbox)
        if extracted is not None:
            return _apply_plane_face_orientation(occ_face, extracted)
        # Wave 146: Offset of a torus leftover whose Surface()
        # is a BSpline (vendor STEP of Offset(Torus)). Peel
        # RectangularTrimmed, classify the torus basis, apply
        # the offset. A five-analytic leftover that is already
        # canonic stays on the #896 path.
        extracted = _offset_torus_handle_as_analytic(stored, bbox)
        if extracted is not None:
            return _apply_plane_face_orientation(occ_face, extracted)
        # Wave 147: Offset of a sphere leftover whose Surface()
        # is a BSpline (vendor STEP of Offset(Sphere)). Peel
        # RectangularTrimmed, classify the sphere basis, apply
        # the offset. A five-analytic leftover that is already
        # canonic stays on the #896 path.
        extracted = _offset_sphere_handle_as_analytic(stored, bbox)
        if extracted is not None:
            return _apply_plane_face_orientation(occ_face, extracted)
        # Wave 148: Offset of a cone leftover whose Surface()
        # is a BSpline (vendor STEP of Offset(Cone), or
        # Offset of a SurfaceOfRevolution intersecting-line
        # leftover). Peel RectangularTrimmed, classify the
        # cone basis, apply the offset (apex slides). A
        # five-analytic leftover that is already canonic
        # stays on the #896 / #913 path.
        extracted = _offset_cone_handle_as_analytic(stored, bbox)
        if extracted is not None:
            return _apply_plane_face_orientation(occ_face, extracted)
        # Wave 149: Offset of a plane leftover whose Surface()
        # is a BSpline (vendor STEP of Offset(Plane), or
        # Offset of a SurfaceOfLinearExtrusion line leftover).
        # Peel RectangularTrimmed, classify the plane basis,
        # apply the offset (point slides). A five-analytic
        # leftover that is already canonic stays on the
        # #896 path. Cone / sphere / torus / cylinder
        # leftovers stay first-class.
        extracted = _offset_plane_handle_as_analytic(stored, bbox)
        if extracted is not None:
            return _apply_plane_face_orientation(occ_face, extracted)
        # Wave 150: Offset of a cylinder leftover whose
        # Surface() is a BSpline (vendor STEP of
        # Offset(Cylinder), or Offset of a
        # SurfaceOfLinearExtrusion circle leftover).
        # Peel RectangularTrimmed, classify the cylinder
        # basis, apply the offset (radius grows). A
        # five-analytic leftover that is already canonic
        # stays on the #896 path. Plane / cone / sphere /
        # torus leftovers stay first-class. #922 swapped
        # Offset of a revolution leftover for
        # MakeCylinder; this is the canonic / extrusion
        # leftover, not a redo of that path.
        extracted = _offset_cylinder_handle_as_analytic(stored, bbox)
        if extracted is not None:
            return _apply_plane_face_orientation(occ_face, extracted)
        # Wave 151: Offset of an extruded-ellipse leftover
        # whose Surface() is a BSpline (vendor STEP of
        # Offset(Extrusion(ellipse))). Peel
        # RectangularTrimmed, classify the extrusion
        # basis as extruded_ellipse, keep the leftover
        # offset as an identity field. Do not invent
        # grown major / minor. Plane / cylinder / cone
        # / sphere / torus leftovers stay first-class.
        extracted = _offset_extruded_ellipse_handle_as_analytic(stored, bbox)
        if extracted is not None:
            return _apply_plane_face_orientation(occ_face, extracted)
        # Wave 152: Offset of a revolved-ellipse leftover
        # whose Surface() is a BSpline (vendor STEP of
        # Offset(Revolution(ellipse))). Peel
        # RectangularTrimmed, classify the revolution
        # basis as revolved_ellipse, keep the leftover
        # offset as an identity field. Do not invent
        # grown major / minor. Plane / cylinder / cone
        # / sphere / torus / extruded-ellipse leftovers
        # stay first-class.
        extracted = _offset_revolved_ellipse_handle_as_analytic(stored, bbox)
        if extracted is not None:
            return _apply_plane_face_orientation(occ_face, extracted)
        # Wave 153: Offset of an extruded-hyperbola leftover
        # whose Surface() is a BSpline (vendor STEP of
        # Offset(Extrusion(hyperbola))). Peel
        # RectangularTrimmed, classify the extrusion
        # basis as extruded_hyperbola, keep the leftover
        # offset as an identity field. Do not invent
        # grown major / minor. Plane / cylinder / cone
        # / sphere / torus / ellipse leftovers stay
        # first-class.
        extracted = _offset_extruded_hyperbola_handle_as_analytic(stored, bbox)
        if extracted is not None:
            return _apply_plane_face_orientation(occ_face, extracted)
        # Wave 154: Offset of a revolved-hyperbola leftover
        # whose Surface() is a BSpline (vendor STEP of
        # Offset(Revolution(hyperbola))). Peel
        # RectangularTrimmed, classify the revolution
        # basis as revolved_hyperbola, keep the leftover
        # offset as an identity field. Do not invent
        # grown major / minor. Plane / cylinder / cone
        # / sphere / torus / ellipse / extruded-hyperbola
        # leftovers stay first-class.
        extracted = _offset_revolved_hyperbola_handle_as_analytic(stored, bbox)
        if extracted is not None:
            return _apply_plane_face_orientation(occ_face, extracted)
        # Wave 155: Offset of an extruded-parabola leftover
        # whose Surface() is a BSpline (vendor STEP of
        # Offset(Extrusion(parabola))). Peel
        # RectangularTrimmed, classify the extrusion
        # basis as extruded_parabola, keep the leftover
        # offset as an identity field. Do not invent
        # a grown focal. Plane / cylinder / cone /
        # sphere / torus / ellipse / hyperbola leftovers
        # stay first-class.
        extracted = _offset_extruded_parabola_handle_as_analytic(stored, bbox)
        if extracted is not None:
            return _apply_plane_face_orientation(occ_face, extracted)
        # Wave 156: Offset of a revolved-parabola leftover
        # whose Surface() is a BSpline (vendor STEP of
        # Offset(Revolution(parabola))). Peel
        # RectangularTrimmed, classify the revolution
        # basis as revolved_parabola, keep the leftover
        # offset as an identity field. Do not invent
        # a grown focal. Plane / cylinder / cone /
        # sphere / torus / ellipse / hyperbola /
        # extruded-parabola leftovers stay first-class.
        extracted = _offset_revolved_parabola_handle_as_analytic(stored, bbox)
        if extracted is not None:
            return _apply_plane_face_orientation(occ_face, extracted)
        # Wave 157: Offset of an extruded-bezier leftover
        # whose Surface() is a BSpline (vendor STEP of
        # Offset(Extrusion(bezier))). Peel
        # RectangularTrimmed, classify the extrusion
        # basis as extruded_bezier, keep the leftover
        # offset as an identity field. Do not invent
        # grown poles. Plane / cylinder / cone /
        # sphere / torus / ellipse / hyperbola /
        # parabola leftovers stay first-class.
        extracted = _offset_extruded_bezier_handle_as_analytic(stored, bbox)
        if extracted is not None:
            return _apply_plane_face_orientation(occ_face, extracted)
        # Wave 158: Offset of a revolved-bezier leftover
        # whose Surface() is a BSpline (vendor STEP of
        # Offset(Revolution(bezier))). Peel
        # RectangularTrimmed, classify the revolution
        # basis as revolved_bezier, keep the leftover
        # offset as an identity field. Do not invent
        # grown poles. Plane / cylinder / cone /
        # sphere / torus / ellipse / hyperbola /
        # parabola / extruded-bezier leftovers stay
        # first-class. STEP may store the leftover
        # bezier as a single-span BSpline of the same
        # poles — that is this leftover, not a grown
        # bezier (Wave 157 laptop ``4fe45923``).
        extracted = _offset_revolved_bezier_handle_as_analytic(stored, bbox)
        if extracted is not None:
            return _apply_plane_face_orientation(occ_face, extracted)
        # Wave 159: Offset of an extruded-bspline leftover
        # whose Surface() is a BSpline (vendor STEP of
        # Offset(Extrusion(bspline))). Peel
        # RectangularTrimmed, classify the extrusion
        # basis as extruded_bspline, keep the leftover
        # offset as an identity field. Do not invent
        # grown poles / knots. A single-span BSpline of
        # the same poles is the Wave 157 / 158 bezier
        # leftover — leave it on that path. Plane /
        # cylinder / cone / sphere / torus / ellipse /
        # hyperbola / parabola / bezier leftovers stay
        # first-class.
        extracted = _offset_extruded_bspline_handle_as_analytic(stored, bbox)
        if extracted is not None:
            return _apply_plane_face_orientation(occ_face, extracted)
        # Wave 160: Offset of a revolved-bspline leftover
        # whose Surface() is a BSpline (vendor STEP of
        # Offset(Revolution(bspline))). Peel
        # RectangularTrimmed, classify the revolution
        # basis as revolved_bspline, keep the leftover
        # offset as an identity field. Do not invent
        # grown poles / knots. A single-span BSpline of
        # the same poles is the Wave 157 / 158 bezier
        # leftover — leave it on that path. Plane /
        # cylinder / cone / sphere / torus / ellipse /
        # hyperbola / parabola / bezier / extruded-
        # bspline leftovers stay first-class.
        extracted = _offset_revolved_bspline_handle_as_analytic(stored, bbox)
        if extracted is not None:
            return _apply_plane_face_orientation(occ_face, extracted)
        # Wave 170: Offset of a hyperbolic-paraboloid
        # leftover (bilinear saddle). Ahead of
        # bezier_surface — a 2×2 non-planar patch is
        # this leftover, not a generic dish. Ahead of
        # canal / pipe — Offset-iso sampling can look
        # like a canal (laptop ``3dd75479``). A
        # degree-2 dish stays on Wave 161. A planar
        # patch stays on #947. A ruled extrusion
        # stays on #999. Do not invent grown poles.
        extracted = _offset_hyperbolic_paraboloid_handle_as_analytic(
            stored, bbox)
        if extracted is not None:
            return _apply_plane_face_orientation(occ_face, extracted)
        extracted = _hyperbolic_paraboloid_handle_as_analytic(stored, bbox)
        if extracted is not None:
            return _apply_plane_face_orientation(occ_face, extracted)
        # Wave 171: Offset of an elliptic-paraboloid
        # leftover (degree 2×2 dish). Ahead of
        # bezier_surface — a constant-second-difference
        # paraboloid is this leftover, not a generic
        # dish. Ahead of canal / pipe — Offset-iso
        # sampling can look like a canal (laptop
        # ``3dd75479``). A bilinear saddle stays on
        # #1077. A revolution paraboloid stays on
        # #1065. Do not invent grown poles.
        extracted = _offset_elliptic_paraboloid_handle_as_analytic(
            stored, bbox)
        if extracted is not None:
            return _apply_plane_face_orientation(occ_face, extracted)
        extracted = _elliptic_paraboloid_handle_as_analytic(stored, bbox)
        if extracted is not None:
            return _apply_plane_face_orientation(occ_face, extracted)
        # Wave 172: Offset of an elliptic-cone leftover
        # (degree 2×1, concurrent rulings). Ahead of
        # bezier_surface — a tapering elliptic section
        # is this leftover, not a generic dish. Ahead
        # of canal / pipe (laptop ``3dd75479``). A
        # circular cone stays on #944 / #913. A
        # degree-2 elliptic paraboloid stays on #1083.
        # Do not invent grown poles / semi-axes.
        extracted = _offset_elliptic_cone_handle_as_analytic(
            stored, bbox)
        if extracted is not None:
            return _apply_plane_face_orientation(occ_face, extracted)
        extracted = _elliptic_cone_handle_as_analytic(stored, bbox)
        if extracted is not None:
            return _apply_plane_face_orientation(occ_face, extracted)
        # Wave 173: Offset of an elliptic-cylinder
        # leftover (degree 2×1 / 1×2, parallel
        # rulings, non-circular section). Ahead of
        # bezier_surface — a 3×2 extrusion is this
        # leftover, not a generic dish. Ahead of
        # canal / pipe — Offset-iso sampling can
        # look like a canal (laptop ``3dd75479``).
        # A circular cylinder stays on #956. A
        # concurrent-ruling elliptic cone stays on
        # #1089. Do not invent grown poles.
        extracted = _offset_elliptic_cylinder_handle_as_analytic(
            stored, bbox)
        if extracted is not None:
            return _apply_plane_face_orientation(occ_face, extracted)
        extracted = _elliptic_cylinder_handle_as_analytic(stored, bbox)
        if extracted is not None:
            return _apply_plane_face_orientation(occ_face, extracted)
        # Wave 174: Offset of a hyperbolic-cylinder
        # leftover (degree 2×1, parallel rulings,
        # mid-pole outside the circular case). After
        # elliptic-cylinder — the flattened
        # complementary branch stays on #1094. Ahead
        # of bezier_surface / canal / pipe (laptop
        # ``3dd75479``). A circular cylinder stays
        # on #956. An elliptic cone stays on #1089.
        # Do not invent grown poles / semi-axes.
        extracted = _offset_hyperbolic_cylinder_handle_as_analytic(
            stored, bbox)
        if extracted is not None:
            return _apply_plane_face_orientation(occ_face, extracted)
        extracted = _hyperbolic_cylinder_handle_as_analytic(stored, bbox)
        if extracted is not None:
            return _apply_plane_face_orientation(occ_face, extracted)
        # Wave 175: Offset of a parabolic-cylinder
        # leftover (degree 2×1, parallel rulings,
        # equal radii, mid-pole off the chord
        # bisector). After hyperbolic-cylinder —
        # the opened complementary branch stays
        # on #1100. Ahead of bezier_surface /
        # canal / pipe (laptop ``3dd75479``).
        # A circular cylinder stays on #956.
        # A flattened elliptic cylinder stays
        # on #1094. An elliptic cone stays on
        # #1089. Do not invent grown poles.
        extracted = _offset_parabolic_cylinder_handle_as_analytic(
            stored, bbox)
        if extracted is not None:
            return _apply_plane_face_orientation(occ_face, extracted)
        extracted = _parabolic_cylinder_handle_as_analytic(stored, bbox)
        if extracted is not None:
            return _apply_plane_face_orientation(occ_face, extracted)
        # Wave 176: Offset of a hyperbolic-cone leftover
        # (degree 2×1, concurrent rulings, mid-pole
        # outside the circular case). After
        # parabolic-cylinder. Ahead of bezier_surface /
        # canal / pipe (laptop ``3dd75479``). A
        # circular cone stays on #944 / #913. A
        # flattened elliptic cone stays on #1089. Do
        # not invent grown poles / semi-axes.
        extracted = _offset_hyperbolic_cone_handle_as_analytic(
            stored, bbox)
        if extracted is not None:
            return _apply_plane_face_orientation(occ_face, extracted)
        extracted = _hyperbolic_cone_handle_as_analytic(stored, bbox)
        if extracted is not None:
            return _apply_plane_face_orientation(occ_face, extracted)
        # Wave 177: Offset of a parabolic-cone leftover
        # (degree 2×1, concurrent rulings, equal radii,
        # mid-pole off the chord bisector). After
        # hyperbolic-cone — the opened complementary
        # branch stays on #1113. Ahead of bezier_surface
        # / canal / pipe (laptop ``3dd75479``). A
        # circular cone stays on #944 / #913. A
        # flattened elliptic cone stays on #1089. Do
        # not invent grown poles / semi-axes.
        extracted = _offset_parabolic_cone_handle_as_analytic(
            stored, bbox)
        if extracted is not None:
            return _apply_plane_face_orientation(occ_face, extracted)
        extracted = _parabolic_cone_handle_as_analytic(stored, bbox)
        if extracted is not None:
            return _apply_plane_face_orientation(occ_face, extracted)
        # Wave 161: Offset of a BezierSurface leftover
        # whose Surface() is a BSpline (vendor STEP of
        # Offset(BezierSurface)). Peel RectangularTrimmed,
        # classify the patch as bezier_surface, keep the
        # leftover offset as an identity field. Do not
        # invent grown poles. A single-span BSplineSurface
        # of the same poles is this leftover — leave a
        # multi-span patch on the Wave 162 path. A planar
        # patch is the Wave 149 plane leftover. A ruled
        # patch is the Wave 157 extruded-bezier leftover.
        # Plane / cylinder / cone / sphere / torus /
        # ellipse / hyperbola / parabola / extruded-
        # bezier / revolved-bezier / extruded-bspline /
        # revolved-bspline leftovers stay first-class.
        extracted = _offset_bezier_surface_handle_as_analytic(stored, bbox)
        if extracted is not None:
            return _apply_plane_face_orientation(occ_face, extracted)
        # Standalone BezierSurface leftover (fillet-safe
        # dish). Offset identity is above; this is the
        # #962-style leftover the STEP fixture writes.
        extracted = _bezier_surface_handle_as_analytic(stored, bbox)
        if extracted is not None:
            return _apply_plane_face_orientation(occ_face, extracted)
        # Wave 167: Offset of a hyperboloid leftover
        # (SurfaceOfRevolution of a tilted skew line).
        # Ahead of canal / pipe — Offset-iso sampling of
        # this leftover can look like a canal (laptop
        # ``3dd75479``). Cylinder / cone line-revolutions
        # stay on #922 / #944. A revolved-hyperbola curve
        # stays on #978. Do not invent a grown throat.
        extracted = _offset_hyperboloid_handle_as_analytic(stored, bbox)
        if extracted is not None:
            return _apply_plane_face_orientation(occ_face, extracted)
        extracted = _hyperboloid_handle_as_analytic(stored, bbox)
        if extracted is not None:
            return _apply_plane_face_orientation(occ_face, extracted)
        # Wave 168: Offset of a paraboloid leftover
        # (SurfaceOfRevolution of an on-axis parabola).
        # Ahead of canal / pipe — Offset-iso sampling of
        # this leftover can look like a canal (laptop
        # ``3dd75479``). An off-axis parabola stays on
        # #993. Do not invent a grown focal.
        extracted = _offset_paraboloid_handle_as_analytic(stored, bbox)
        if extracted is not None:
            return _apply_plane_face_orientation(occ_face, extracted)
        extracted = _paraboloid_handle_as_analytic(stored, bbox)
        if extracted is not None:
            return _apply_plane_face_orientation(occ_face, extracted)
        # Wave 169: Offset of an ellipsoid leftover
        # (SurfaceOfRevolution of an on-axis ellipse).
        # Ahead of canal / pipe — Offset-iso sampling of
        # this leftover can look like a canal (laptop
        # ``3dd75479``). An off-axis ellipse stays on
        # #967. Do not invent grown major / minor.
        extracted = _offset_ellipsoid_handle_as_analytic(stored, bbox)
        if extracted is not None:
            return _apply_plane_face_orientation(occ_face, extracted)
        extracted = _ellipsoid_handle_as_analytic(stored, bbox)
        if extracted is not None:
            return _apply_plane_face_orientation(occ_face, extracted)
        # Wave 178: Offset of an other leftover.
        # Ahead of canal / pipe — Offset-iso sampling of
        # an unclassified extrusion / revolution can look
        # like a canal (laptop ``3dd75479``). After every
        # named leftover. Bbox-only; do not invent an
        # analytic kind. Offset-0 stays authored
        # (Housing.plane_0). A canal / pipe / loft /
        # dish BSpline basis stays on those paths.
        extracted = _offset_other_handle_as_analytic(stored, bbox)
        if extracted is not None:
            return _apply_plane_face_orientation(occ_face, extracted)
        # Depth-agnostic nest: one peel loop for every finite
        # depth >= 2. Trim is peeled before every wrap, offsets
        # accumulate, and nested cones are not apex-slid.
        extracted = _offset_nested_offset_other_handle_as_analytic(
            stored, bbox)
        if extracted is not None:
            return _apply_plane_face_orientation(occ_face, extracted)
        # Wave 209: Union / Difference / Intersection leftover
        # remnant identity after the Kernel boolean path.
        # After Wave 208 untrigintuple Offset-of-other, before
        # canal / pipe — leftover_kind refuse + this dispatch
        # so Offset-iso sampling cannot steal (laptop
        # ``3dd75479``). Kind stays other; do not invent an
        # analytic. An Offset wrap stays on Wave 178–357
        # (this handle refuses Geom_OffsetSurface). Offset-0
        # stays authored (Housing.plane_0). DualBrep/CADFS
        # parked. Not a redo of #1363.
        extracted = _boolean_union_handle_as_analytic(stored, bbox)
        if extracted is not None:
            return _apply_plane_face_orientation(occ_face, extracted)
        extracted = _boolean_difference_handle_as_analytic(stored, bbox)
        if extracted is not None:
            return _apply_plane_face_orientation(occ_face, extracted)
        extracted = _boolean_intersection_handle_as_analytic(stored, bbox)
        if extracted is not None:
            return _apply_plane_face_orientation(occ_face, extracted)
        # Wave 163: Offset of a canal leftover (tapered-arc
        # pipe). MakePipeShell leaves a BSpline that Wave
        # 162 would otherwise claim. Peel RectangularTrimmed,
        # classify as canal, keep the leftover offset as an
        # identity field. Do not invent grown minor radii.
        # An equal-radius arc is the torus leftover. A
        # dish BSplineSurface stays on the Wave 162 path.
        # A line-revolution leftover stays on Wave 167 /
        # #922 / #944 above. A paraboloid leftover stays
        # on Wave 168 above. An ellipsoid leftover stays
        # on Wave 169 above. A hyperbolic-paraboloid
        # leftover stays on Wave 170 above. An other
        # leftover Offset stays on Wave 178 above. A
        # nested Offset-of-other leftover stays on
        # Wave 179 above. A triple-nested
        # Offset-of-other leftover stays on Wave 180
        # above. A quadruple-nested Offset-of-other
        # leftover stays on Wave 181 above. A
        # quintuple-nested Offset-of-other leftover
        # stays on Wave 182 above. A sextuple-nested
        # Offset-of-other leftover stays on Wave 183
        # above. A septuple-nested Offset-of-other
        # leftover stays on Wave 184 above. An
        # octuple-nested Offset-of-other leftover
        # stays on Wave 185 above. A nonuple-nested
        # Offset-of-other leftover stays on Wave 186
        # above. A decuple-nested Offset-of-other
        # leftover stays on Wave 187 above. An
        # undecuple-nested Offset-of-other leftover
        # stays on Wave 188 above. A duodecuple-nested
        # Offset-of-other leftover stays on Wave 189
        # above. A tredecuple-nested Offset-of-other
        # leftover stays on Wave 190 above. A
        # quattuordecuple-nested Offset-of-other leftover
        # stays on Wave 191 above. A quindecuple-nested
        # Offset-of-other leftover stays on Wave 192
        # above. A sexdecuple-nested Offset-of-other
        # leftover stays on Wave 193 above. A
        # septdecuple-nested Offset-of-other leftover
        # stays on Wave 194 above. An
        # octodecuple-nested Offset-of-other leftover
        # stays on Wave 195 above. A
        # novemdecuple-nested Offset-of-other leftover
        # stays on Wave 196 above. A
        # vicenary-nested Offset-of-other leftover
        # stays on Wave 197 above. An
        # unviguple-nested Offset-of-other leftover
        # stays on Wave 198 above. A
        # duoviguple-nested Offset-of-other leftover
        # stays on Wave 199 above. A
        # treviguple-nested Offset-of-other leftover
        # stays on Wave 200 above.
        # A quattuorviguple-nested Offset-of-other leftover
        # stays on Wave 201 above.
        # A quinviguple-nested Offset-of-other leftover
        # stays on Wave 202 above.
        # A sexviguple-nested Offset-of-other leftover
        # stays on Wave 203 above.
        # A septviguple-nested Offset-of-other leftover
        # stays on Wave 204 above.
        # An octoviguple-nested Offset-of-other leftover
        # stays on Wave 205 above.
        # A novemviguple-nested Offset-of-other leftover
        # stays on Wave 206 above.
        # A trigintuple-nested Offset-of-other leftover
        # stays on Wave 207 above.
        # An untrigintuple-nested Offset-of-other leftover
        # stays on Wave 208 above.
        # A duotrigintuple-nested Offset-of-other leftover
        # stays on Wave 210 above.
        # A tretrigintuple-nested Offset-of-other leftover
        # stays on Wave 211 above.
        # A quattuortrigintuple-nested Offset-of-other leftover
        # stays on Wave 212 above.
        # A quintrigintuple-nested Offset-of-other leftover
        # stays on Wave 213 above.
        # A sextrigintuple-nested Offset-of-other leftover
        # stays on Wave 214 above.
        # A septtrigintuple-nested Offset-of-other leftover
        # stays on Wave 215 above.
        # Five-analytic adaptor types stay first-class.
        # An octotrigintuple-nested Offset-of-other leftover
        # stays on Wave 216 above.
        # A novemtrigintuple-nested Offset-of-other leftover
        # stays on Wave 217 above.
        # A quadragintuple-nested Offset-of-other leftover
        # stays on Wave 219 above.
        # An unquadragintuple-nested Offset-of-other leftover
        # stays on Wave 220 above.
        # A duoquadragintuple-nested Offset-of-other leftover
        # stays on Wave 221 above.
        # A trequadragintuple-nested Offset-of-other leftover
        # stays on Wave 222 above.
        # A quattuorquadragintuple-nested Offset-of-other leftover
        # stays on Wave 223 above.
        # A quinquadragintuple-nested Offset-of-other leftover
        # stays on Wave 224 above.
        # A sexquadragintuple-nested Offset-of-other leftover
        # stays on Wave 225 above.
        # A septquadragintuple-nested Offset-of-other leftover
        # stays on Wave 226 above.
        # An octoquadragintuple-nested Offset-of-other leftover
        # stays on Wave 227 above.
        # A novemquadragintuple-nested Offset-of-other leftover
        # stays on Wave 228 above.
        # A quinquagintuple-nested Offset-of-other leftover
        # stays on Wave 229 above.
        # An unquinquagintuple-nested Offset-of-other leftover
        # stays on Wave 230 above.
        # A duoquinquagintuple-nested Offset-of-other leftover
        # stays on Wave 231 above.
        # A tresquinquagintuple-nested Offset-of-other leftover
        # stays on Wave 232 above.
        # A quattuorquinquagintuple-nested Offset-of-other leftover
        # stays on Wave 233 above.
        # A quinquinquagintuple-nested Offset-of-other leftover
        # stays on Wave 234 above.
        # A sexquinquagintuple-nested Offset-of-other leftover
        # stays on Wave 235 above.
        # A septquinquagintuple-nested Offset-of-other leftover
        # stays on Wave 236 above.
        # An octoquinquagintuple-nested Offset-of-other leftover
        # stays on Wave 237 above.
        # A novemquinquagintuple-nested Offset-of-other leftover
        # stays on Wave 238 above.
        # A sexagintuple-nested Offset-of-other leftover
        # stays on Wave 239 above.
        # An unsexagintuple-nested Offset-of-other leftover
        # stays on Wave 240 above.
        # A duosexagintuple-nested Offset-of-other leftover
        # stays on Wave 241 above.
        # A tressexagintuple-nested Offset-of-other leftover
        # stays on Wave 242 above.
        # A quattuorsexagintuple-nested Offset-of-other leftover
        # stays on Wave 243 above.
        # A quinsexagintuple-nested Offset-of-other leftover
        # stays on Wave 244 above.
        # A sexsexagintuple-nested Offset-of-other leftover
        # stays on Wave 245 above.
        # A septsexagintuple-nested Offset-of-other leftover
        # stays on Wave 246 above.
        # An octosexagintuple-nested Offset-of-other leftover
        # stays on Wave 247 above.
        # A novemsexagintuple-nested Offset-of-other leftover
        # stays on Wave 248 above.
        # A septuagintuple-nested Offset-of-other leftover
        # stays on Wave 249 above.
        # An unseptuagintuple-nested Offset-of-other leftover
        # stays on Wave 250 above.
        # A duoseptuagintuple-nested Offset-of-other leftover
        # stays on Wave 251 above.
        # A tresseptuagintuple-nested Offset-of-other leftover
        # stays on Wave 252 above.
        # A quattuorseptuagintuple-nested Offset-of-other leftover
        # stays on Wave 253 above.
        # A quinseptuagintuple-nested Offset-of-other leftover
        # stays on Wave 254 above.
        # A sexseptuagintuple-nested Offset-of-other leftover
        # stays on Wave 255 above.
        # A septseptuagintuple-nested Offset-of-other leftover
        # stays on Wave 256 above.
        # An octoseptuagintuple-nested Offset-of-other leftover
        # stays on Wave 257 above.
        # A novemseptuagintuple-nested Offset-of-other leftover
        # stays on Wave 258 above.
        # An octogintuple-nested Offset-of-other leftover
        # stays on Wave 259 above.
        # An unoctogintuple-nested Offset-of-other leftover
        # stays on Wave 260 above.
        # A duoctogintuple-nested Offset-of-other leftover
        # stays on Wave 261 above.
        # A tresoctogintuple-nested Offset-of-other leftover
        # stays on Wave 262 above.
        # Canal / pipe Offset-iso sampling cannot steal a
        # cone leftover (laptop ``3dd75479`` / Wave 186).
        if kind not in (GeomAbs_Plane, GeomAbs_Cylinder, GeomAbs_Cone,
                        GeomAbs_Sphere, GeomAbs_Torus):
            extracted = _offset_canal_handle_as_analytic(stored, bbox)
            if extracted is not None:
                return _apply_plane_face_orientation(occ_face, extracted)
            extracted = _canal_handle_as_analytic(stored, bbox)
            if extracted is not None:
                return _apply_plane_face_orientation(occ_face, extracted)
            # Wave 164: Offset of a pipe leftover (circular
            # sections along a non-circular spine).
            # MakePipeShell leaves a BSpline that Wave
            # 162 would otherwise claim. Peel RectangularTrimmed,
            # classify as pipe, keep the leftover offset as an
            # identity field. Do not invent grown minor radii.
            # A circular spine is the canal / torus leftover.
            # A linear spine is the cylinder / cone leftover.
            # A dish BSplineSurface stays on the Wave 162 path.
            extracted = _offset_pipe_handle_as_analytic(stored, bbox)
            if extracted is not None:
                return _apply_plane_face_orientation(occ_face, extracted)
            extracted = _pipe_handle_as_analytic(stored, bbox)
            if extracted is not None:
                return _apply_plane_face_orientation(occ_face, extracted)
        # Wave 165: Offset of a loft leftover (ThruSections
        # / multi-section elliptical BSpline). Wave 162
        # would otherwise claim the dish. Peel
        # RectangularTrimmed, classify as loft, keep the
        # leftover offset as an identity field. Do not
        # invent grown loft sections. Circular sections
        # stay on the pipe / canal / torus / cylinder /
        # cone path. A dish BSplineSurface stays on the
        # Wave 162 path.
        extracted = _offset_loft_handle_as_analytic(stored, bbox)
        if extracted is not None:
            return _apply_plane_face_orientation(occ_face, extracted)
        extracted = _loft_handle_as_analytic(stored, bbox)
        if extracted is not None:
            return _apply_plane_face_orientation(occ_face, extracted)
        # Wave 166: Offset∘Offset of a five-analytic leftover
        # (MakeFace stores RectangularTrimmed around the
        # nested Offset). A single Offset wrap stays on
        # Wave 140–150 above. Do not invent grown radii.
        extracted = _offset_nested_offset_handle_as_analytic(stored, bbox)
        if extracted is not None:
            return _apply_plane_face_orientation(occ_face, extracted)
        # Wave 162: Offset of a multi-span BSplineSurface
        # leftover whose Surface() is a BSpline (vendor
        # STEP of Offset(BSplineSurface)). Peel
        # RectangularTrimmed, classify the patch as
        # bspline_surface, keep the leftover offset as
        # an identity field. Do not invent grown poles /
        # knots. A single-span BSplineSurface of the
        # same poles is the Wave 161 bezier leftover —
        # leave it on that path. A planar patch is the
        # Wave 149 plane leftover. A ruled patch is the
        # Wave 159 extruded-bspline leftover. A canal
        # leftover is Wave 163 above. A pipe leftover
        # is Wave 164 above. A loft leftover is Wave
        # 165 above. A hyperboloid leftover is Wave
        # 167 above. Plane /
        # cylinder / cone / sphere / torus / ellipse /
        # hyperbola / parabola / bezier / bspline-curve
        # leftovers stay first-class.
        extracted = _offset_bspline_surface_handle_as_analytic(stored, bbox)
        if extracted is not None:
            return _apply_plane_face_orientation(occ_face, extracted)
        # Standalone multi-span BSplineSurface leftover
        # (fillet-safe dish). Offset identity is above;
        # this is the #962-style leftover the STEP
        # fixture writes.
        extracted = _bspline_surface_handle_as_analytic(stored, bbox)
        if extracted is not None:
            return _apply_plane_face_orientation(occ_face, extracted)

    if kind == GeomAbs_Plane:
        plane = surf.Plane()
        loc = plane.Location()
        axis = plane.Axis().Direction()
        nx, ny, nz = axis.X(), axis.Y(), axis.Z()
        # Honor face orientation: BRepAdaptor_Surface returns the
        # intrinsic plane normal regardless of which side the face is
        # actually on. Two coplanar faces (top and bottom of a slab)
        # both have the same intrinsic normal direction; one is
        # REVERSED — flipping recovers the actual outward normal.
        # Without this, the matcher confuses Boss1.top with Boss1.bottom
        # because both report the same +Z normal.
        from OCC.Core.TopAbs import TopAbs_REVERSED
        if occ_face.Orientation() == TopAbs_REVERSED:
            nx, ny, nz = -nx, -ny, -nz
        # Use the face centroid projected onto the exact plane rather than
        # plane.Location(), which for imported STEP planes can lie far
        # outside the face (#4804).
        px, py, pz = float(loc.X()), float(loc.Y()), float(loc.Z())
        try:
            from OCC.Core.BRepGProp import brepgprop
            from OCC.Core.GProp import GProp_GProps
            gprops = GProp_GProps()
            brepgprop.SurfaceProperties(occ_face, gprops)
            if gprops.Mass() > 0.0:
                com = gprops.CentreOfMass()
                cx, cy, cz = float(com.X()), float(com.Y()), float(com.Z())
                signed_d = (cx - px) * nx + (cy - py) * ny + (cz - pz) * nz
                px = cx - signed_d * nx
                py = cy - signed_d * ny
                pz = cz - signed_d * nz
        except Exception:
            pass
        return {
            'kind':   'plane',
            'point':  (px, py, pz),
            'normal': (nx, ny, nz),
            'bbox':   bbox,
        }
    if kind == GeomAbs_Cylinder:
        cyl = surf.Cylinder()
        axis = cyl.Axis()
        loc = axis.Location()
        dir_ = axis.Direction()
        return {
            'kind':   'cylinder',
            'point':  (loc.X(), loc.Y(), loc.Z()),
            'axis':   (dir_.X(), dir_.Y(), dir_.Z()),
            'radius': cyl.Radius(),
            'bbox':   bbox,
        }
    if kind == GeomAbs_Cone:
        cone = surf.Cone()
        apex = cone.Apex()
        axis = cone.Axis().Direction()
        # gp_Cone signs SemiAngle by whether radius grows along
        # +axis. Identity and the line-revolution leftover use
        # magnitude (laptop ``3dd75479`` / Wave 186).
        return {
            'kind':       'cone',
            'apex':       (apex.X(), apex.Y(), apex.Z()),
            'axis':       (axis.X(), axis.Y(), axis.Z()),
            'half_angle': abs(float(cone.SemiAngle())),
            'bbox':       bbox,
        }
    if kind == GeomAbs_Sphere:
        sph = surf.Sphere()
        loc = sph.Location()
        return {
            'kind':   'sphere',
            'center': (loc.X(), loc.Y(), loc.Z()),
            'radius': sph.Radius(),
            'bbox':   bbox,
        }
    if kind == GeomAbs_Torus:
        tor = surf.Torus()
        loc = tor.Location()
        axis = tor.Axis().Direction()
        return {
            'kind':         'torus',
            'center':       (loc.X(), loc.Y(), loc.Z()),
            'axis':         (axis.X(), axis.Y(), axis.Z()),
            'major_radius': tor.MajorRadius(),
            'minor_radius': tor.MinorRadius(),
            'bbox':         bbox,
        }
    if kind == GeomAbs_SurfaceOfExtrusion:
        # A profile swept along a straight line. The kenforma ellipse
        # (vane / impeller) stays an extrusion; a circle extruded
        # along its own axis is a right cylinder that OCC often
        # leaves as SurfaceOfExtrusion (vendor STEP, MakePrism).
        # Remnant identity then used the ``other`` sampled path,
        # whose untrimmed UV bounds are infinite — so a fillet
        # unbound ``Housing.extrusion_N``. Read the circle back
        # and report the infinite cylinder; an oblique prism
        # (pull not parallel to the circle axis) stays ``other``.
        try:
            basis = surf.BasisCurve()
        except Exception:
            basis = None
        if basis is not None:
            if basis.GetType() == GeomAbs_Ellipse:
                elips = basis.Ellipse()
                loc = elips.Location()
                major = elips.XAxis().Direction()
                direction = surf.Direction()
                return {
                    'kind':      'extruded_ellipse',
                    'center':    (loc.X(), loc.Y(), loc.Z()),
                    'axis':      (direction.X(), direction.Y(), direction.Z()),
                    'major_dir': (major.X(), major.Y(), major.Z()),
                    'major':     elips.MajorRadius(),
                    'minor':     elips.MinorRadius(),
                    'bbox':      bbox,
                }
            if basis.GetType() == GeomAbs_Hyperbola:
                # A hyperbola swept along a line is a
                # hyperbolic cylinder that OCC often
                # leaves as SurfaceOfExtrusion (vendor
                # STEP, MakePrism of a hyperbola+chord
                # leftover). Remnant identity then used
                # the ``other`` sampled path, whose
                # untrimmed UV bounds are infinite — so
                # a fillet unbound ``Housing.extrusion_N``.
                hypr = basis.Hyperbola()
                loc = hypr.Location()
                major = hypr.XAxis().Direction()
                direction = surf.Direction()
                return {
                    'kind':      'extruded_hyperbola',
                    'center':    (loc.X(), loc.Y(), loc.Z()),
                    'axis':      (direction.X(), direction.Y(), direction.Z()),
                    'major_dir': (major.X(), major.Y(), major.Z()),
                    'major':     hypr.MajorRadius(),
                    'minor':     hypr.MinorRadius(),
                    'bbox':      bbox,
                }
            if basis.GetType() == GeomAbs_Parabola:
                # A parabola swept along a line is a
                # parabolic cylinder that OCC often
                # leaves as SurfaceOfExtrusion (vendor
                # STEP, MakePrism of a parabola+chord
                # leftover). Remnant identity then used
                # the ``other`` sampled path, whose
                # untrimmed UV bounds are infinite — so
                # a fillet unbound ``Housing.extrusion_N``.
                parab = basis.Parabola()
                loc = parab.Location()
                major = parab.XAxis().Direction()
                direction = surf.Direction()
                return {
                    'kind':      'extruded_parabola',
                    'center':    (loc.X(), loc.Y(), loc.Z()),
                    'axis':      (direction.X(), direction.Y(), direction.Z()),
                    'major_dir': (major.X(), major.Y(), major.Z()),
                    'focal':     parab.Focal(),
                    'bbox':      bbox,
                }
            if basis.GetType() in (GeomAbs_BezierCurve, GeomAbs_BSplineCurve):
                # A bezier swept along a line is a
                # bezier cylinder that OCC often
                # leaves as SurfaceOfExtrusion (vendor
                # STEP, MakePrism of a bezier+chord
                # leftover). STEP of that leftover
                # commonly stores the basis as a
                # single-span BSpline of the same
                # poles — not a grown bezier. Remnant
                # identity then used the ``other``
                # sampled path, whose untrimmed UV
                # bounds are infinite — so a fillet
                # unbound ``Housing.extrusion_N``.
                extracted = _extruded_bezier_from_adaptor(
                    surf, basis, bbox)
                if extracted is not None:
                    return extracted
                # Wave 159: a multi-span BSpline swept
                # along a line is this leftover. A
                # single-span BSpline of the same poles
                # already returned as extruded_bezier.
                extracted = _extruded_bspline_from_adaptor(
                    surf, basis, bbox)
                if extracted is not None:
                    return extracted
            if basis.GetType() == GeomAbs_Circle:
                extracted = _extruded_circle_as_cylinder(surf, basis, bbox)
                if extracted is not None:
                    return extracted
                # Oblique circle extrusion stays ``other``
                # (Wave 178 leftover). Leftover fields keep
                # ``Housing.extrusion_N`` after a fillet —
                # the sampled path sees infinite UV.
                try:
                    circ = basis.Circle()
                    loc = circ.Location()
                    axis = circ.Axis().Direction()
                    direction = surf.Direction()
                    extracted = other_circle_extrusion_leftover_attrs(
                        (loc.X(), loc.Y(), loc.Z()),
                        (axis.X(), axis.Y(), axis.Z()),
                        (direction.X(), direction.Y(), direction.Z()),
                        circ.Radius(),
                        bbox)
                except Exception:
                    extracted = None
                if extracted is not None:
                    return extracted
            if basis.GetType() == GeomAbs_Line:
                # A line swept along a non-parallel pull is a plane
                # that OCC often leaves as SurfaceOfExtrusion (vendor
                # STEP, MakePrism of a polygon, MakeFace of the leftover).
                # Remnant identity then used the ``other`` sampled path,
                # whose untrimmed UV bounds are infinite — so a fillet
                # unbound ``Housing.extrusion_N``. Read the line back
                # and report the infinite plane; a parallel pull
                # (degenerate) stays ``other``.
                extracted = _extruded_line_as_plane(surf, basis, bbox)
                if extracted is not None:
                    return _apply_plane_face_orientation(occ_face, extracted)
        # Adaptor type is Extrusion but Direction / BasisCurve
        # on the wrap is empty (MakeFace leftover). Prefer
        # BRep_Tool.Surface → peel → Geom_SurfaceOfLinearExtrusion.
        extracted = _geom_extrusion_handle_as_analytic(stored, bbox)
        if extracted is not None:
            return _apply_plane_face_orientation(occ_face, extracted)
        # Some other profile swept along a line; nothing to say about it
        # beyond its box.
        return {'kind': 'other', 'bbox': bbox}

    if kind == GeomAbs_SurfaceOfRevolution:
        # A profile spun about a line. Kenforma's closed-ellipse
        # revolve (dished head / revolved vane) keeps the basis
        # ellipse, so the generating oval can be read back. A
        # circle revolved about a line is a sphere (meridian)
        # or a torus (offset generating circle) that OCC often
        # leaves as SurfaceOfRevolution (vendor STEP, MakeRevol).
        # A line revolved about a line is a cylinder (parallel
        # offset) or a cone (intersecting generatrix) that OCC
        # likewise leaves as SurfaceOfRevolution. Remnant
        # identity then used the ``other`` sampled path, whose
        # untrimmed UV bounds are infinite — so a fillet unbound
        # ``Housing.revolution_N``. Read the circle / line back
        # and report the infinite analytic surface. A tilted
        # circle (axis neither // nor ⟂ the pull) stays ``other``.
        # A circle already a parallel (centre on axis, plane ⟂
        # pull) is degenerate and stays ``other``. A coincident
        # line stays ``other``. A perpendicular skew line
        # is a plane — do not invent one; stay ``other``.
        # A tilted skew line is a hyperboloid leftover
        # (Wave 167 Offset of that leftover keeps the
        # leftover offset; do not invent a grown throat).
        # A line
        # perpendicular to the axis through the apex is a plane
        # — do not invent one; stay ``other``.
        extracted = _adaptor_revolution_as_analytic(surf, bbox)
        if extracted is not None:
            return extracted
        # Wave 145: adaptor reports Revolution (sees through the
        # trim / offset) but the stored leftover is Offset of a
        # SurfaceOfRevolution. Classify the revolution basis,
        # then apply the offset — before dumping to other.
        extracted = _offset_revolution_handle_as_analytic(stored, bbox)
        if extracted is not None:
            return _apply_plane_face_orientation(occ_face, extracted)
        # MakeFace leftover: adaptor type is already Revolution
        # (GeomAdaptor sees through the trim) but Axe / BasisCurve
        # on the face adaptor is empty. Prefer BRep_Tool.Surface
        # → peel RectangularTrimmedSurface → Geom_SurfaceOfRevolution.
        extracted = _trimmed_revolution_as_analytic(occ_face, surf, bbox)
        if extracted is not None:
            return extracted
        return {'kind': 'other', 'bbox': bbox}

    if kind == GeomAbs_OffsetSurface:
        # Vendor STEP / MakeThickSolid leftover OffsetSurface of
        # an analytic. The ``other`` sampled path then saw
        # infinite UV bounds (cylinder / plane / sphere / torus
        # bases) and a fillet unbound ``Housing.offset_N``.
        # Read the basis back and apply the offset; a cone
        # is another cone (apex slides). An Offset of a
        # SurfaceOfLinearExtrusion leftover (line → plane,
        # circle → cylinder) reports that analytic. An
        # Offset of a SurfaceOfRevolution leftover (circle
        # → sphere / torus, line → cylinder / cone) reports
        # that analytic. An ellipse-extrusion, revolved-ellipse,
        # hyperbola-extrusion, revolved-hyperbola,
        # parabola-extrusion, revolved-parabola,
        # bezier-extrusion, revolved-bezier,
        # extruded-bspline, revolved-bspline,
        # BezierSurface, BSplineSurface, canal,
        # pipe, or
        # other basis stays ``other`` until the leftover
        # handle below.
        extracted = _offset_surface_as_analytic(occ_face, surf, bbox)
        if extracted is not None:
            return extracted
        return {'kind': 'other', 'bbox': bbox}

    # MakeFace(offset, umin, umax, vmin, vmax) stores a
    # RectangularTrimmedSurface around the OffsetSurface. The
    # adaptor then reports OtherSurface, not OffsetSurface, and
    # BRep_Tool.Surface has no Offset() until the trim is peeled.
    # Try the leftover anyway — BSpline / Bezier that are not
    # offsets return None and stay other.
    extracted = _offset_surface_as_analytic(occ_face, surf, bbox)
    if extracted is not None:
        return extracted

    # MakeFace of a SurfaceOfLinearExtrusion stores the same
    # RectangularTrimmedSurface wrap. The adaptor reports
    # OtherSurface, not SurfaceOfExtrusion, until the trim is
    # peeled. A line basis is the unused plane identity; a
    # circle / ellipse reuses the untrimmed extrusion path.
    extracted = _trimmed_extrusion_as_analytic(occ_face, surf, bbox)
    if extracted is not None:
        return extracted

    # MakeFace of a SurfaceOfRevolution stores the same wrap.
    # The adaptor reports OtherSurface, not SurfaceOfRevolution,
    # until the trim is peeled. Circle / line / ellipse reuse
    # the untrimmed revolution path. Not a redo of the
    # extruded-line peel (#902) or OffsetSurface peel (#896).
    extracted = _trimmed_revolution_as_analytic(occ_face, surf, bbox)
    if extracted is not None:
        return extracted

    # Wave 170: MakeFace of a hyperbolic-paraboloid
    # leftover (or Offset of one) stores a
    # RectangularTrimmed wrap. Ahead of bezier_surface
    # — a bilinear saddle is this leftover, not a
    # generic dish. Ahead of canal / pipe (laptop
    # ``3dd75479``). A degree-2 dish stays on Wave 161.
    extracted = _offset_hyperbolic_paraboloid_handle_as_analytic(
        stored, bbox)
    if extracted is not None:
        return _apply_plane_face_orientation(occ_face, extracted)
    extracted = _hyperbolic_paraboloid_handle_as_analytic(stored, bbox)
    if extracted is not None:
        return _apply_plane_face_orientation(occ_face, extracted)
    # Wave 171: MakeFace of an elliptic-paraboloid
    # leftover (or Offset of one). Ahead of
    # bezier_surface — a degree-2 elliptic
    # paraboloid is this leftover, not a generic
    # dish. Ahead of canal / pipe (laptop
    # ``3dd75479``). A bilinear saddle stays on
    # Wave 170. A revolution paraboloid stays on
    # Wave 168.
    extracted = _offset_elliptic_paraboloid_handle_as_analytic(
        stored, bbox)
    if extracted is not None:
        return _apply_plane_face_orientation(occ_face, extracted)
    extracted = _elliptic_paraboloid_handle_as_analytic(stored, bbox)
    if extracted is not None:
        return _apply_plane_face_orientation(occ_face, extracted)
    # Wave 172: MakeFace of an elliptic-cone leftover
    # (or Offset of one). Ahead of bezier_surface — a
    # degree 2×1 tapering elliptic section is this
    # leftover, not a generic dish. Ahead of canal /
    # pipe (laptop ``3dd75479``). A circular cone
    # stays on #944 / #913. An elliptic paraboloid
    # stays on Wave 171.
    extracted = _offset_elliptic_cone_handle_as_analytic(
        stored, bbox)
    if extracted is not None:
        return _apply_plane_face_orientation(occ_face, extracted)
    extracted = _elliptic_cone_handle_as_analytic(stored, bbox)
    if extracted is not None:
        return _apply_plane_face_orientation(occ_face, extracted)
    # Wave 173: MakeFace of an elliptic-cylinder leftover
    # (or Offset of one). Ahead of bezier_surface — a
    # 3×2 parallel-ruling leftover is this leftover, not
    # a generic dish. Ahead of canal / pipe (laptop
    # ``3dd75479``). A circular cylinder stays on #956.
    # A concurrent-ruling elliptic cone stays on #1089.
    extracted = _offset_elliptic_cylinder_handle_as_analytic(
        stored, bbox)
    if extracted is not None:
        return _apply_plane_face_orientation(occ_face, extracted)
    extracted = _elliptic_cylinder_handle_as_analytic(stored, bbox)
    if extracted is not None:
        return _apply_plane_face_orientation(occ_face, extracted)
    # Wave 174: MakeFace of a hyperbolic-cylinder leftover
    # (or Offset of one). After elliptic-cylinder — the
    # flattened complementary branch stays on #1094.
    # Ahead of bezier_surface / canal / pipe (laptop
    # ``3dd75479``). A circular cylinder stays on #956.
    # An elliptic cone stays on Wave 172.
    extracted = _offset_hyperbolic_cylinder_handle_as_analytic(
        stored, bbox)
    if extracted is not None:
        return _apply_plane_face_orientation(occ_face, extracted)
    extracted = _hyperbolic_cylinder_handle_as_analytic(stored, bbox)
    if extracted is not None:
        return _apply_plane_face_orientation(occ_face, extracted)
    # Wave 175: MakeFace of a parabolic-cylinder leftover
    # (or Offset of one). After hyperbolic-cylinder —
    # the opened complementary branch stays on #1100.
    # Ahead of bezier_surface / canal / pipe (laptop
    # ``3dd75479``). A circular cylinder stays on #956.
    # A flattened elliptic cylinder stays on #1094.
    # An elliptic cone stays on Wave 172.
    extracted = _offset_parabolic_cylinder_handle_as_analytic(
        stored, bbox)
    if extracted is not None:
        return _apply_plane_face_orientation(occ_face, extracted)
    extracted = _parabolic_cylinder_handle_as_analytic(stored, bbox)
    if extracted is not None:
        return _apply_plane_face_orientation(occ_face, extracted)
    # Wave 176: MakeFace of a hyperbolic-cone leftover
    # (or Offset of one). After parabolic-cylinder.
    # Ahead of bezier_surface / canal / pipe (laptop
    # ``3dd75479``). A circular cone stays on #944 /
    # #913. A flattened elliptic cone stays on Wave
    # 172. Do not invent grown poles / semi-axes.
    extracted = _offset_hyperbolic_cone_handle_as_analytic(
        stored, bbox)
    if extracted is not None:
        return _apply_plane_face_orientation(occ_face, extracted)
    extracted = _hyperbolic_cone_handle_as_analytic(stored, bbox)
    if extracted is not None:
        return _apply_plane_face_orientation(occ_face, extracted)
    # Wave 177: MakeFace of a parabolic-cone leftover
    # (or Offset of one). After hyperbolic-cone —
    # the opened complementary branch stays on #1113.
    # Ahead of bezier_surface / canal / pipe (laptop
    # ``3dd75479``). A circular cone stays on #944 /
    # #913. A flattened elliptic cone stays on Wave
    # 172. Do not invent grown poles / semi-axes.
    extracted = _offset_parabolic_cone_handle_as_analytic(
        stored, bbox)
    if extracted is not None:
        return _apply_plane_face_orientation(occ_face, extracted)
    extracted = _parabolic_cone_handle_as_analytic(stored, bbox)
    if extracted is not None:
        return _apply_plane_face_orientation(occ_face, extracted)
    # Wave 161: MakeFace of a BezierSurface leftover (or
    # Offset of one) stores a RectangularTrimmed wrap.
    # The adaptor reports OtherSurface / BSplineSurface.
    # Peel and classify before dumping to other.
    extracted = _offset_bezier_surface_handle_as_analytic(stored, bbox)
    if extracted is not None:
        return _apply_plane_face_orientation(occ_face, extracted)
    extracted = _bezier_surface_handle_as_analytic(stored, bbox)
    if extracted is not None:
        return _apply_plane_face_orientation(occ_face, extracted)
    # Wave 167: MakeFace of a hyperboloid leftover (or
    # Offset of one) stores the same wrap. Ahead of
    # canal / pipe — Offset-iso sampling of a skew-line
    # revolution can look like a canal (laptop
    # ``3dd75479``). Cylinder / cone line-revolutions
    # stay first-class. A revolved-hyperbola curve
    # stays on #978.
    extracted = _offset_hyperboloid_handle_as_analytic(stored, bbox)
    if extracted is not None:
        return _apply_plane_face_orientation(occ_face, extracted)
    extracted = _hyperboloid_handle_as_analytic(stored, bbox)
    if extracted is not None:
        return _apply_plane_face_orientation(occ_face, extracted)
    # Wave 168: MakeFace of a paraboloid leftover (or
    # Offset of one) stores the same wrap. Ahead of
    # canal / pipe — Offset-iso sampling of an on-axis
    # parabola revolution can look like a canal (laptop
    # ``3dd75479``). An off-axis parabola stays on #993.
    extracted = _offset_paraboloid_handle_as_analytic(stored, bbox)
    if extracted is not None:
        return _apply_plane_face_orientation(occ_face, extracted)
    extracted = _paraboloid_handle_as_analytic(stored, bbox)
    if extracted is not None:
        return _apply_plane_face_orientation(occ_face, extracted)
    # Wave 169: MakeFace of an ellipsoid leftover (or
    # Offset of one) stores the same wrap. Ahead of
    # canal / pipe — Offset-iso sampling of an on-axis
    # ellipse revolution can look like a canal (laptop
    # ``3dd75479``). An off-axis ellipse stays on #967.
    extracted = _offset_ellipsoid_handle_as_analytic(stored, bbox)
    if extracted is not None:
        return _apply_plane_face_orientation(occ_face, extracted)
    extracted = _ellipsoid_handle_as_analytic(stored, bbox)
    if extracted is not None:
        return _apply_plane_face_orientation(occ_face, extracted)
    # Wave 178: Offset of an other leftover. Ahead of
    # canal / pipe — Offset-iso sampling of an
    # unclassified extrusion / revolution can look
    # like a canal (laptop ``3dd75479``). After every
    # named leftover. Bbox-only; do not invent an
    # analytic kind. Offset-0 stays authored
    # (Housing.plane_0).
    extracted = _offset_other_handle_as_analytic(stored, bbox)
    if extracted is not None:
        return _apply_plane_face_orientation(occ_face, extracted)
    # Depth-agnostic nest: one peel loop for every finite
    # depth >= 2. Trim is peeled before every wrap, offsets
    # accumulate, and nested cones are not apex-slid.
    extracted = _offset_nested_offset_other_handle_as_analytic(
        stored, bbox)
    if extracted is not None:
        return _apply_plane_face_orientation(occ_face, extracted)
    # Wave 163: MakeFace of a canal leftover (or Offset
    # of one) stores a RectangularTrimmed wrap. The
    # adaptor reports OtherSurface / BSplineSurface.
    # A canal BSpline is this leftover, not Wave 162.
    # A line-revolution leftover stays on Wave 167 /
    # #922 / #944 above. A paraboloid leftover stays
    # on Wave 168 above. An ellipsoid leftover stays
    # on Wave 169 above. A hyperbolic-paraboloid leftover
    # stays on Wave 170 above. An other leftover
    # Offset stays on Wave 178 above. A nested
    # Offset-of-other leftover stays on Wave 179 above.
    # A triple-nested Offset-of-other leftover stays
    # on Wave 180 above. A quadruple-nested
    # Offset-of-other leftover stays on Wave 181 above.
    # A quintuple-nested Offset-of-other leftover
    # stays on Wave 182 above. A sextuple-nested
    # Offset-of-other leftover stays on Wave 183 above.
    # A septuple-nested Offset-of-other leftover
    # stays on Wave 184 above. An octuple-nested
    # Offset-of-other leftover stays on Wave 185 above.
    # A nonuple-nested Offset-of-other leftover
    # stays on Wave 186 above. A decuple-nested
    # Offset-of-other leftover stays on Wave 187
    # above. An undecuple-nested Offset-of-other
    # leftover stays on Wave 188 above. A
    # duodecuple-nested Offset-of-other leftover
    # stays on Wave 189 above. A tredecuple-nested
    # Offset-of-other leftover stays on Wave 190
    # above. A quattuordecuple-nested Offset-of-other
    # leftover stays on Wave 191 above. A
    # quindecuple-nested Offset-of-other leftover
    # stays on Wave 192 above. A sexdecuple-nested
    # Offset-of-other leftover stays on Wave 193
    # above. A septdecuple-nested Offset-of-other
    # leftover stays on Wave 194 above. An
    # octodecuple-nested Offset-of-other leftover
    # stays on Wave 195 above. A
    # novemdecuple-nested Offset-of-other leftover
    # stays on Wave 196 above. A
    # vicenary-nested Offset-of-other leftover
    # stays on Wave 197 above. An
    # unviguple-nested Offset-of-other leftover
    # stays on Wave 198 above. A
    # duoviguple-nested Offset-of-other leftover
    # stays on Wave 199 above. A
    # treviguple-nested Offset-of-other leftover
    # stays on Wave 200 above.
    # A quattuorviguple-nested Offset-of-other leftover
    # stays on Wave 201 above.
    # A quinviguple-nested Offset-of-other leftover
    # stays on Wave 202 above.
    # A sexviguple-nested Offset-of-other leftover
    # stays on Wave 203 above.
    # A septviguple-nested Offset-of-other leftover
    # stays on Wave 204 above.
    # An octoviguple-nested Offset-of-other leftover
    # stays on Wave 205 above.
    # A novemviguple-nested Offset-of-other leftover
    # stays on Wave 206 above.
    # A trigintuple-nested Offset-of-other leftover
    # stays on Wave 207 above.
    # An untrigintuple-nested Offset-of-other leftover
    # stays on Wave 208 above.
    # A duotrigintuple-nested Offset-of-other leftover
    # stays on Wave 210 above.
    # A tretrigintuple-nested Offset-of-other leftover
    # stays on Wave 211 above.
    # A quattuortrigintuple-nested Offset-of-other leftover
    # stays on Wave 212 above.
    # A quintrigintuple-nested Offset-of-other leftover
    # stays on Wave 213 above.
    # A sextrigintuple-nested Offset-of-other leftover
    # stays on Wave 214 above.
    # A septtrigintuple-nested Offset-of-other leftover
    # stays on Wave 215 above.
    # Five-analytic adaptor types stay first-class.
    # An octotrigintuple-nested Offset-of-other leftover
    # stays on Wave 216 above.
    # Canal / pipe Offset-iso sampling cannot steal a
    # cone leftover (laptop ``3dd75479`` / Wave 186).
    if kind not in (GeomAbs_Plane, GeomAbs_Cylinder, GeomAbs_Cone,
                    GeomAbs_Sphere, GeomAbs_Torus):
        extracted = _offset_canal_handle_as_analytic(stored, bbox)
        if extracted is not None:
            return _apply_plane_face_orientation(occ_face, extracted)
        extracted = _canal_handle_as_analytic(stored, bbox)
        if extracted is not None:
            return _apply_plane_face_orientation(occ_face, extracted)
        # Wave 164: MakeFace of a pipe leftover (or Offset
        # of one) stores a RectangularTrimmed wrap. The
        # adaptor reports OtherSurface / BSplineSurface.
        # A pipe BSpline is this leftover, not Wave 162.
        extracted = _offset_pipe_handle_as_analytic(stored, bbox)
        if extracted is not None:
            return _apply_plane_face_orientation(occ_face, extracted)
        extracted = _pipe_handle_as_analytic(stored, bbox)
        if extracted is not None:
            return _apply_plane_face_orientation(occ_face, extracted)
    # Wave 165: MakeFace of a loft leftover (or Offset
    # of one) stores a RectangularTrimmed wrap. The
    # adaptor reports OtherSurface / BSplineSurface.
    # A loft BSpline is this leftover, not Wave 162.
    extracted = _offset_loft_handle_as_analytic(stored, bbox)
    if extracted is not None:
        return _apply_plane_face_orientation(occ_face, extracted)
    extracted = _loft_handle_as_analytic(stored, bbox)
    if extracted is not None:
        return _apply_plane_face_orientation(occ_face, extracted)
    # Wave 166: MakeFace of Offset∘Offset of a
    # five-analytic leftover stores the same wrap.
    # A single Offset wrap stays on Wave 140–150.
    # Do not invent grown radii.
    extracted = _offset_nested_offset_handle_as_analytic(stored, bbox)
    if extracted is not None:
        return _apply_plane_face_orientation(occ_face, extracted)
    # Wave 162: MakeFace of a multi-span BSplineSurface
    # leftover (or Offset of one) stores the same wrap.
    # A single-span BSplineSurface of the same poles is
    # the Wave 161 leftover above. A canal leftover is
    # Wave 163 above. A pipe leftover is Wave 164 above.
    extracted = _offset_bspline_surface_handle_as_analytic(stored, bbox)
    if extracted is not None:
        return _apply_plane_face_orientation(occ_face, extracted)
    extracted = _bspline_surface_handle_as_analytic(stored, bbox)
    if extracted is not None:
        return _apply_plane_face_orientation(occ_face, extracted)

    # BSpline / Bezier / unexplained — we don't have specialised
    # attribute extraction for these. The matcher will fall back to
    # bbox-only comparison. Offset of an analytic is above.
    return {'kind': 'other', 'bbox': bbox}

occ_face_attrs.__doc__ = _occ_face_attrs_uncached.__doc__


#: Pull vs circle-axis must be this close to count as a right cylinder.
_CIRCLE_EXTRUSION_AXIS_TOL: float = 1e-6


#: Line vs pull must be this far from parallel to count as a plane.
#: A parallel leftover is a collapsed line, not a surface.
_LINE_EXTRUSION_AXIS_TOL: float = 1e-6


#: Circle-axis vs revolution-axis must be this close to count as
#: parallel (torus parallel) or perpendicular (meridian / torus).
_CIRCLE_REVOLUTION_AXIS_TOL: float = 1e-6

#: Centre-to-axis distance below this is "on the axis" (mm).
_CIRCLE_REVOLUTION_LENGTH_TOL: float = 1e-6


#: Line vs revolution-axis must be this close to count as parallel
#: (cylinder) or this far from π/2 to count as a real cone.
_LINE_REVOLUTION_AXIS_TOL: float = 1e-6

#: Line-to-axis distance below this is "intersects / coincident" (mm).
_LINE_REVOLUTION_LENGTH_TOL: float = 1e-6


# Conic surface-attribute helpers moved to _occ_*_cone.py / _occ_*_cylinder.py (re-exported below).

#: Leftover identity fields an Offset of an ``other``
#: leftover may carry. Kind stays ``other`` — do not
#: invent an analytic. Face bbox is not identity for
#: two RectangularTrimmed peels or a fillet remnant.
_OTHER_LEFTOVER_IDENTITY_KEYS = (
    'leftover', 'axis', 'axis_point', 'center', 'circle_axis', 'radius',
    'operation',
)

#: Kernel Wave 209 boolean solids (#1373 ``BOOLEAN_BUILD_KINDS``)
#: — leftover remnant identity after Union / Difference /
#: Intersection. Kind stays ``other``. Do not invent an analytic.
#: Offset-of-other stays on Wave 178–357.
BOOLEAN_LEFTOVER_OPERATIONS = frozenset({
    'union', 'difference', 'intersection',
})


def _unclassified_extrusion_or_revolution_leftover(geom):
    """True when geom is (Offset of) an unclassified leftover.

    Wave 178: an oblique circle extrusion or a
    tilted-circle revolution is ``other`` — named
    leftover handles already refused. Peel
    RectangularTrimmed and Offset. Nested Offset of
    a five-analytic stays on Wave 166. Nested Offset
    of an other leftover is still this leftover
    (Wave 179 / Wave 180 / Wave 181 / Wave 182 /
    Wave 183 / Wave 184 / Wave 185 / Wave 186 /
    Wave 187 / Wave 188 / Wave 189 / Wave 190 /
    Wave 191 / Wave 192 / Wave 193 / Wave 194 /
    Wave 195 / Wave 196 / Wave 197 / Wave 198 /
    Wave 199 / Wave 200 / Wave 201 / Wave 202 /
    Wave 203 / Wave 204 / Wave 205 / Wave 206) —
    leftover_kind must refuse the Offset∘Offset, the
    3-wrap nest, the 4-wrap nest, the 5-wrap nest,
    the 6-wrap nest, the 7-wrap nest, the 8-wrap
    nest, the 9-wrap nest, the 10-wrap nest, the
    11-wrap nest, the 12-wrap nest, the 13-wrap
    nest, the 14-wrap nest, the 15-wrap nest, the
    16-wrap nest, the 17-wrap nest, the 18-wrap
    nest, the 19-wrap nest, the 20-wrap nest, the
    21-wrap nest, the 22-wrap nest, the
    23-wrap nest, the
    24-wrap nest, the
    25-wrap nest, the
    26-wrap nest, the
    27-wrap nest, the
    28-wrap nest, and the
    ≥29-wrap nest so
    canal / pipe Offset-iso sampling cannot steal
    (laptop ``3dd75479``).
    Canal / pipe Offset-iso sampling of this leftover
    looks like a canal; leftover_kind must refuse
    both the Offset wrap and the peeled basis so
    ``_offset_canal_handle`` cannot steal.
    """
    if geom is None:
        return False
    peeled = _peel_trimmed_surface(geom)
    target = peeled
    chain = _nested_offset_chain(peeled)
    if chain is not None:
        target = _peel_trimmed_surface(chain[0])
    else:
        offset_h = _downcast_offset_surface(peeled)
        if offset_h is not None:
            basis = _offset_basis_surface(offset_h)
            if basis is None:
                return False
            target = _peel_trimmed_surface(basis)
            if _downcast_offset_surface(target) is not None:
                return False
    if (_downcast_extrusion_surface(target) is None
            and _downcast_revolution_surface(target) is None):
        return False
    named = _geom_extrusion_handle_as_analytic(target)
    if named is None:
        named = _geom_revolution_handle_as_analytic(target)
    if named is not None and named.get('kind') not in (None, 'other'):
        return False
    return True

def _other_leftover_kind(geom, bbox=None):
    """``other`` when ``geom`` is an Offset of an unclassified
extrusion / revolution, at any finite nest depth, else ``None``.

A zero combined offset is not this leftover.
    """
    if geom is None:
        return None
    found = _offset_other_handle_as_analytic(geom, bbox)
    if found is not None and found.get('kind') == 'other':
        try:
            delta = float(found.get('offset') or 0.0)
        except (TypeError, ValueError):
            delta = 0.0
        if abs(delta) > _OFFSET_RADIUS_EPS_MM:
            return 'other'
    # Depth-agnostic nest: one peel loop for every finite
    # depth >= 2. Trim is peeled before every wrap, offsets
    # accumulate, and nested cones are not apex-slid.
    found = _offset_nested_offset_other_handle_as_analytic(geom, bbox)
    if found is not None and found.get('kind') == 'other':
        try:
            delta = float(found.get('offset') or 0.0)
        except (TypeError, ValueError):
            delta = 0.0
        if abs(delta) > _OFFSET_RADIUS_EPS_MM:
            return 'other'
    if _boolean_leftover_kind(geom, bbox) is not None:
        return 'other'
    if _unclassified_extrusion_or_revolution_leftover(geom):
        return 'other'
    return None

def _boolean_leftover_kind(geom, bbox=None):
    """Kind of a boolean leftover remnant, or ``None``.

    Wave 209: peel RectangularTrimmed. An unclassified
    leftover wall after Union / Difference /
    Intersection is ``other`` — not a canal, pipe,
    or named analytic. An Offset wrap of that leftover
    stays on Wave 178–357. Canal / pipe Offset-iso
    sampling must not steal this remnant (laptop
    ``3dd75479``). DualBrep / CADFS parked.
    """
    if geom is None:
        return None
    for handle in (
            _boolean_union_handle_as_analytic,
            _boolean_difference_handle_as_analytic,
            _boolean_intersection_handle_as_analytic,
    ):
        found = handle(geom, bbox)
        if found is not None and found.get('kind') == 'other':
            return 'other'
    return None

#: Offset that collapses a cylinder / sphere / torus (mm). Wider
#: than a nanometre so a near-zero leftover from a too-thick
#: shell stays ``other`` rather than a zero-radius analytic.
_OFFSET_RADIUS_EPS_MM: float = 1e-9

#: |sin(α)| / |cos(α)| this small is a cylinder-like or
#: plane-like cone. Stay ``other`` — do not invent a
#: cylinder or a plane (plane-phantom 0).
_OFFSET_CONE_ANGLE_EPS: float = 1e-6

#: Analytic kinds an OffsetSurface leftover may report.
#: Wave 140 shipped plane / cylinder / sphere / torus;
#: cone is the unused apex-slide (Wave 143). Wave 145
#: reuses these kinds for Offset of a revolution leftover.
_OFFSET_ANALYTIC_KINDS: frozenset[str] = frozenset({
    'plane', 'cylinder', 'cone', 'sphere', 'torus',
})

def offset_analytic_attrs(basis, offset_mm, bbox=None):
    """Analytic attrs of an offset plane / cylinder / cone / sphere / torus.

    ``OffsetSurface`` of those five is the same infinite
    surface with the offset applied:

      * plane — point slides along the normal by ``offset_mm``
      * cylinder / sphere — radius grows by ``offset_mm``
      * torus — minor radius grows by ``offset_mm``; major
        stays (the tube centreline does not move)
      * cone — same axis and half-angle; the apex slides
        along the axis by ``offset / sin(α)``. Meridian
        section: the outward normal is ``(cos α, −sin α)``
        in ``(r, z)``, so a positive offset fattens the
        cone and the tip moves opposite the opening.

    A non-positive radius after the offset is degenerate and
    returns ``None``. |sin(α)| or |cos(α)| below
    ``_OFFSET_CONE_ANGLE_EPS`` is a cylinder-like or
    plane-like leftover — stay ``other`` (plane-phantom 0).
    An ellipse-extrusion, revolved-ellipse,
    hyperbola-extrusion, or other basis is not this
    surface — including an OffsetSurface of an
    extruded-ellipse leftover, an OffsetSurface of a
    revolved-ellipse leftover, or an OffsetSurface of
    an extruded-hyperbola leftover.
    A line-extrusion or circle-extrusion leftover is
    classified as a plane or cylinder first, then this
    gate applies the offset. A circle-revolution or
    line-revolution leftover is classified as a sphere
    / torus / cylinder / cone first, then this gate
    applies the offset. Opposite slab planes never take
    this path (they are not offsets of each other).
    Pure so the sandbox can pin the gate without OCC.
    """
    if not isinstance(basis, dict):
        return None
    try:
        delta = float(offset_mm)
    except (TypeError, ValueError):
        return None
    kind = basis.get('kind')
    if kind == 'plane':
        normal = _dir3(basis.get('normal'))
        point = basis.get('point')
        if normal is None or point is None:
            return None
        try:
            loc = tuple(float(c) for c in point)
        except (TypeError, ValueError):
            return None
        if len(loc) != 3:
            return None
        return {
            'kind':   'plane',
            'point':  tuple(loc[i] + delta * normal[i] for i in range(3)),
            'normal': normal,
            'bbox':   bbox,
        }
    if kind == 'cylinder':
        axis = _dir3(basis.get('axis'))
        point = basis.get('point')
        radius = basis.get('radius')
        if axis is None or point is None or radius is None:
            return None
        try:
            loc = tuple(float(c) for c in point)
            new_radius = float(radius) + delta
        except (TypeError, ValueError):
            return None
        if len(loc) != 3 or new_radius <= _OFFSET_RADIUS_EPS_MM:
            return None
        return {
            'kind':   'cylinder',
            'point':  loc,
            'axis':   axis,
            'radius': new_radius,
            'bbox':   bbox,
        }
    if kind == 'sphere':
        center = basis.get('center')
        radius = basis.get('radius')
        if center is None or radius is None:
            return None
        try:
            loc = tuple(float(c) for c in center)
            new_radius = float(radius) + delta
        except (TypeError, ValueError):
            return None
        if len(loc) != 3 or new_radius <= _OFFSET_RADIUS_EPS_MM:
            return None
        return {
            'kind':   'sphere',
            'center': loc,
            'radius': new_radius,
            'bbox':   bbox,
        }
    if kind == 'torus':
        center = basis.get('center')
        axis = _dir3(basis.get('axis'))
        major = basis.get('major_radius')
        minor = basis.get('minor_radius')
        if center is None or axis is None or major is None or minor is None:
            return None
        try:
            loc = tuple(float(c) for c in center)
            new_minor = float(minor) + delta
            major_r = float(major)
        except (TypeError, ValueError):
            return None
        if (len(loc) != 3 or new_minor <= _OFFSET_RADIUS_EPS_MM
                or major_r <= _OFFSET_RADIUS_EPS_MM):
            return None
        return {
            'kind':         'torus',
            'center':       loc,
            'axis':         axis,
            'major_radius': major_r,
            'minor_radius': new_minor,
            'bbox':         bbox,
        }
    if kind == 'cone':
        axis = _dir3(basis.get('axis'))
        apex = basis.get('apex')
        half = basis.get('half_angle')
        if axis is None or apex is None or half is None:
            return None
        try:
            loc = tuple(float(c) for c in apex)
            alpha = float(half)
        except (TypeError, ValueError):
            return None
        if len(loc) != 3:
            return None
        sine = math.sin(alpha)
        cosine = math.cos(alpha)
        # |α| ≈ 0 is a cylinder; |α| ≈ π/2 is a plane.
        # Wave 140 parked the whole cone path for this reason.
        if (abs(sine) < _OFFSET_CONE_ANGLE_EPS
                or abs(cosine) < _OFFSET_CONE_ANGLE_EPS):
            return None
        slide = delta / sine
        return {
            'kind':       'cone',
            'apex':       tuple(loc[i] - slide * axis[i] for i in range(3)),
            'axis':       axis,
            'half_angle': alpha,
            'bbox':       bbox,
        }
    return None

def offset_nested_offset_attrs(basis, offset_mm, bbox=None):
    """Identity for Offset of a nested OffsetSurface leftover.

    Wave 166: Offset∘Offset of a five-analytic leftover is
    not a grown analytic. Do **not** invent grown radii /
    slid points / slid apices — that is the Wave 140–150
    single-Offset path (:func:`offset_analytic_attrs`).
    Identity is the innermost analytic + leftover offset
    (inner + outer deltas combined). A collapsed branch
    (``radius + offset ≤ 0`` on a cylinder / sphere /
    torus tube) stays ``other``. A single Offset of an
    analytic stays on Wave 140–150. A loft / pipe /
    canal / ellipse leftover stays on Wave 151–165.
    Opposite slab planes never take this path. Pure so
    the sandbox can pin the gate without OCC.
    """
    if not isinstance(basis, dict):
        return None
    kind = basis.get('kind')
    if kind not in _OFFSET_ANALYTIC_KINDS:
        return None
    try:
        delta = float(offset_mm)
    except (TypeError, ValueError):
        return None
    try:
        existing = float(basis.get('offset') or 0.0)
    except (TypeError, ValueError):
        existing = 0.0
    combined = delta + existing
    # Offset-0 is the authored leftover, not a rebuild.
    # Wave 158 laptop ``b0a1ff41`` lost Housing.plane_0
    # when that swap replaced authored meridians.
    if abs(combined) <= _OFFSET_RADIUS_EPS_MM:
        return None
    if kind == 'plane':
        if _dir3(basis.get('normal')) is None or basis.get('point') is None:
            return None
        try:
            loc = tuple(float(c) for c in basis['point'])
        except (TypeError, ValueError):
            return None
        if len(loc) != 3:
            return None
        out = {
            'kind':   'plane',
            'point':  loc,
            'normal': _dir3(basis.get('normal')),
            'offset': combined,
            'bbox':   bbox if bbox is not None else basis.get('bbox'),
        }
        return out
    if kind == 'cylinder':
        axis = _dir3(basis.get('axis'))
        if axis is None or basis.get('point') is None:
            return None
        try:
            loc = tuple(float(c) for c in basis['point'])
            radius = float(basis['radius'])
        except (TypeError, ValueError, KeyError):
            return None
        if len(loc) != 3 or radius + combined <= _OFFSET_RADIUS_EPS_MM:
            return None
        return {
            'kind':   'cylinder',
            'point':  loc,
            'axis':   axis,
            'radius': radius,
            'offset': combined,
            'bbox':   bbox if bbox is not None else basis.get('bbox'),
        }
    if kind == 'sphere':
        if basis.get('center') is None:
            return None
        try:
            loc = tuple(float(c) for c in basis['center'])
            radius = float(basis['radius'])
        except (TypeError, ValueError, KeyError):
            return None
        if len(loc) != 3 or radius + combined <= _OFFSET_RADIUS_EPS_MM:
            return None
        return {
            'kind':   'sphere',
            'center': loc,
            'radius': radius,
            'offset': combined,
            'bbox':   bbox if bbox is not None else basis.get('bbox'),
        }
    if kind == 'torus':
        axis = _dir3(basis.get('axis'))
        if axis is None or basis.get('center') is None:
            return None
        try:
            loc = tuple(float(c) for c in basis['center'])
            major_r = float(basis['major_radius'])
            minor_r = float(basis['minor_radius'])
        except (TypeError, ValueError, KeyError):
            return None
        if (len(loc) != 3 or major_r <= _OFFSET_RADIUS_EPS_MM
                or minor_r + combined <= _OFFSET_RADIUS_EPS_MM):
            return None
        return {
            'kind':         'torus',
            'center':       loc,
            'axis':         axis,
            'major_radius': major_r,
            'minor_radius': minor_r,
            'offset':       combined,
            'bbox':         bbox if bbox is not None else basis.get('bbox'),
        }
    if kind == 'cone':
        axis = _dir3(basis.get('axis'))
        if axis is None or basis.get('apex') is None:
            return None
        try:
            loc = tuple(float(c) for c in basis['apex'])
            alpha = float(basis['half_angle'])
        except (TypeError, ValueError, KeyError):
            return None
        if len(loc) != 3:
            return None
        sine = math.sin(alpha)
        cosine = math.cos(alpha)
        # |α| ≈ 0 is a cylinder; |α| ≈ π/2 is a plane.
        # Do not invent either (plane-phantom 0).
        if (abs(sine) < _OFFSET_CONE_ANGLE_EPS
                or abs(cosine) < _OFFSET_CONE_ANGLE_EPS):
            return None
        return {
            'kind':       'cone',
            'apex':       loc,
            'axis':       axis,
            'half_angle': alpha,
            'offset':     combined,
            'bbox':       bbox if bbox is not None else basis.get('bbox'),
        }
    return None

class NestedOffsetCycleError(ValueError):
    """Offset basis walk revisited a surface."""

class NestedOffsetDepthError(ValueError):
    """Offset nest exceeded ``_NESTED_OFFSET_DEPTH_LIMIT``.

    The old ``range(285)`` walk returned None past 284 wraps.
    Finite nests deeper than that still bind. Only a runaway
    walk raises.
    """

#: Safety cap for a non-repeating but unbounded wrap generator.
#: Depths 285, 300, and 1000 are under this and bind.
_NESTED_OFFSET_DEPTH_LIMIT = 100_000

def _nested_offset_chain(geom, *, min_wraps=2, max_wraps=None):
    """Innermost non-Offset geom plus the summed offset, or ``None``.

Peel ``RectangularTrimmedSurface`` before every
``Geom_OffsetSurface`` wrap. Any finite depth is accepted.
A cycle raises ``NestedOffsetCycleError``. A walk longer
than ``_NESTED_OFFSET_DEPTH_LIMIT`` raises
``NestedOffsetDepthError``. Neither path returns None:
the old ``range(285)`` cap is gone. Fewer than
``min_wraps`` wraps (a single Offset by default) stays on
the single-wrap handlers.
    """
    if geom is None:
        return None
    try:
        floor = int(min_wraps)
    except (TypeError, ValueError):
        return None
    if floor < 1:
        return None
    ceiling = None
    if max_wraps is not None:
        try:
            ceiling = int(max_wraps)
        except (TypeError, ValueError):
            return None
        if ceiling < floor:
            return None
    current = _peel_trimmed_surface(geom)
    deltas = []
    innermost = None
    # pythonocc hands back a fresh proxy on every BasisSurface()
    # call. Storing only id() lets a freed proxy's id be reused
    # and raises a false NestedOffsetCycleError. The list keeps
    # each surface alive so its id stays unique for this walk.
    seen_ids = set()
    seen_refs = []
    while True:
        current = _peel_trimmed_surface(current)
        marker = id(current)
        if marker in seen_ids:
            raise NestedOffsetCycleError(
                'nested Offset walk revisited a surface; '
                'refusing to return None for a non-finite nest')
        seen_ids.add(marker)
        seen_refs.append(current)
        offset_h = _downcast_offset_surface(current)
        if offset_h is None:
            innermost = current
            break
        delta = _offset_distance(offset_h)
        if delta is None:
            return None
        deltas.append(delta)
        if len(deltas) > _NESTED_OFFSET_DEPTH_LIMIT:
            raise NestedOffsetDepthError(
                'nested Offset walk exceeded '
                f'{_NESTED_OFFSET_DEPTH_LIMIT} wraps; '
                'this is a runaway, not a silent miss')
        nxt = _offset_basis_surface(offset_h)
        if nxt is None:
            return None
        current = nxt
    if innermost is None or len(deltas) < floor:
        return None
    if ceiling is not None and len(deltas) > ceiling:
        return None
    combined = 0.0
    for delta in deltas:
        combined += delta
    return innermost, combined

def _offset_nested_offset_handle_as_analytic(geom, bbox=None):
    """Attrs from Offset of a nested OffsetSurface leftover, or ``None``.

    Wave 166: unwrap ``RectangularTrimmedSurface`` and walk
    nested ``Geom_OffsetSurface`` wraps. Classify the
    innermost surface as a five-analytic leftover, then
    keep the combined leftover offset as an identity
    field. Do **not** invent grown radii / slid points /
    slid apices — Offset∘Offset of an analytic is not a
    grown analytic (plane-phantom 0 / Decision 9 style:
    do not invent an analytic). A single Offset wrap
    stays on the Wave 140–150 path. A loft / pipe /
    canal / ellipse leftover stays first-class. A
    collapsed branch stays ``other``. Opposite slab
    planes never take this path. Not a redo of
    OffsetLoftLeftover (#1047),
    OffsetPipeLeftover (#1040),
    OffsetCanalLeftover (#1035),
    OffsetBSplineSurfaceLeftover (#1028),
    OffsetBezierSurfaceLeftover (#1022),
    OffsetRevolvedBsplineLeftover (#1016),
    OffsetExtrudedBsplineLeftover (#1011),
    OffsetRevolvedBezierLeftover (#1005),
    OffsetExtrudedBezierLeftover (#999),
    OffsetRevolvedParabolaLeftover (#993),
    OffsetExtrudedParabolaLeftover (#987),
    OffsetRevolvedHyperbolaLeftover (#978),
    OffsetExtrudedHyperbolaLeftover (#974),
    OffsetRevolvedEllipseLeftover (#967),
    OffsetExtrudedEllipseLeftover (#962),
    OffsetCylinderLeftover (#956), OffsetPlaneLeftover
    (#947), OffsetConeLeftover (#944), OffsetSphere
    (#938), OffsetTorus (#931), OffsetRevolution (#922),
    OffsetExtrusion (#915), or OffsetCone (#913).
    """
    if geom is None:
        return None
    peeled = _peel_trimmed_surface(geom)
    chain = _nested_offset_chain(peeled)
    if chain is not None:
        innermost, combined = chain
        if abs(combined) <= _OFFSET_RADIUS_EPS_MM:
            return None
        # Classify the innermost leftover without applying
        # the offset again — do not invent a grown radius.
        inner = _geom_surface_analytic_attrs(innermost)
        if inner is None or inner.get('kind') not in _OFFSET_ANALYTIC_KINDS:
            return None
        # A leftover that already carries an offset field
        # (Wave 151–165) stays on that path.
        try:
            existing = float(inner.get('offset') or 0.0)
        except (TypeError, ValueError):
            existing = 0.0
        if abs(existing) > _OFFSET_RADIUS_EPS_MM:
            return None
        return offset_nested_offset_attrs(inner, combined, bbox)
    # A single Offset wrap stays on Wave 140–150. A
    # canonic leftover (no Offset wrap) is not this
    # leftover — Offset identity stays in-memory.
    return None

def offset_nested_offset_other_attrs(basis, offset_mm, bbox=None):
    """Identity for an Offset nest of an ``other`` leftover.

Any depth shares this dict. Kind stays ``other``. Offsets
add. Do not invent an analytic, and do not apex-slide.
Offset-0 is the authored leftover. Named analytic bases
return ``None`` so those paths stay first-class.
    """
    if not isinstance(basis, dict):
        return None
    if basis.get('kind') != 'other':
        return None
    try:
        delta = float(offset_mm)
    except (TypeError, ValueError):
        return None
    try:
        existing = float(basis.get('offset') or 0.0)
    except (TypeError, ValueError):
        existing = 0.0
    combined = delta + existing
    if abs(combined) <= _OFFSET_RADIUS_EPS_MM:
        return None
    out = {'kind': 'other', 'offset': combined}
    for key in _OTHER_LEFTOVER_IDENTITY_KEYS:
        if basis.get(key) is not None:
            out[key] = basis[key]
    if bbox is not None:
        out['bbox'] = bbox
    elif basis.get('bbox') is not None:
        out['bbox'] = basis['bbox']
    return out

def _offset_nested_offset_other_handle_as_analytic(
        geom, bbox=None, *, min_wraps=2, max_wraps=None):
    """Attrs from a nested Offset of an ``other`` leftover, or ``None``.

One peel loop for every depth >= ``min_wraps`` (default 2).
Trim is peeled before every wrap. The combined offset is
the sum of the wraps. Nested cones are not apex-slid.
A named extrusion / revolution leftover (kind other than
``other``) returns ``None``.
    """
    if geom is None:
        return None
    peeled = _peel_trimmed_surface(geom)
    chain = _nested_offset_chain(
        peeled, min_wraps=min_wraps, max_wraps=max_wraps)
    if chain is None:
        return None
    innermost, combined = chain
    if abs(combined) <= _OFFSET_RADIUS_EPS_MM:
        return None
    innermost = _peel_trimmed_surface(innermost)
    if (_downcast_extrusion_surface(innermost) is None
            and _downcast_revolution_surface(innermost) is None):
        return None
    named = _geom_extrusion_handle_as_analytic(innermost)
    if named is None:
        named = _geom_revolution_handle_as_analytic(innermost)
    if named is not None and named.get('kind') not in (None, 'other'):
        return None
    leftover_basis = {'kind': 'other'}
    if bbox is not None:
        leftover_basis['bbox'] = bbox
    if named is not None and named.get('kind') == 'other':
        leftover_basis.update(
            {key: named[key] for key in _OTHER_LEFTOVER_IDENTITY_KEYS
             if named.get(key) is not None})
        leftover_basis['kind'] = 'other'
    return offset_nested_offset_other_attrs(leftover_basis, combined, bbox)


#: |axis · tangent| this close to 1 means a section axis
#: follows the canal spine. Wider than a nanometre so a
#: MakePipeShell BSpline leftover still classifies.
_CANAL_AXIS_DOT: float = 1e-3

#: Relative radius residual for a linear-radius canal.
#: MakePipeShell approximates; do not invent a canal from
#: a dish leftover.
_CANAL_RADIUS_REL: float = 0.05


def boolean_leftover_attrs(basis, operation, bbox=None):
    """Identity for a leftover wall after Union / Difference / Intersection.

    Wave 209: the remnant of an unclassified leftover
    (oblique circle extrusion, tilted-circle revolution)
    after a Kernel boolean is still ``other``. Do **not**
    invent an analytic kind. Identity is leftover fields
    + ``operation``. Face bbox is not identity — two
    RectangularTrimmed peels and a fillet remnant of
    ``Housing.extrusion_N`` disagree. An Offset wrap
    stays on Wave 178–357. A named leftover basis
    (plane / cylinder / cone / sphere / torus / curve
    leftovers / dishes / canal / pipe / loft / quadrics)
    returns ``None`` so those paths stay first-class.
    ``smooth_union`` is not this leftover. Offset-0 is
    the authored leftover, not a rebuild — Wave 158
    laptop ``b0a1ff41`` lost ``Housing.plane_0``.
    Opposite slab planes never take this path. Pure so
    the sandbox can pin the gate without OCC. DualBrep /
    CADFS parked. Not a redo of #1363.
    """
    if not isinstance(basis, dict):
        return None
    if basis.get('kind') != 'other':
        return None
    leftover = basis.get('leftover')
    if leftover not in ('extrusion', 'revolution'):
        return None
    try:
        existing = float(basis.get('offset') or 0.0)
    except (TypeError, ValueError):
        existing = 0.0
    if abs(existing) > _OFFSET_RADIUS_EPS_MM:
        return None
    op = str(operation or '').strip().lower()
    from kenforma.geometry._propagation import BOOLEAN_BUILD_KINDS
    if op not in BOOLEAN_BUILD_KINDS or op not in BOOLEAN_LEFTOVER_OPERATIONS:
        return None
    already = str(basis.get('operation') or '').strip().lower()
    if already and already != op:
        return None
    out = {'kind': 'other', 'leftover': leftover, 'operation': op}
    for key in _OTHER_LEFTOVER_IDENTITY_KEYS:
        if key in ('leftover', 'operation'):
            continue
        if basis.get(key) is not None:
            out[key] = basis[key]
    if bbox is not None:
        out['bbox'] = bbox
    elif basis.get('bbox') is not None:
        out['bbox'] = basis['bbox']
    return out

def boolean_union_leftover_attrs(basis, bbox=None):
    """Identity for a leftover wall after Union. See ``boolean_leftover_attrs``."""
    return boolean_leftover_attrs(basis, 'union', bbox)

def boolean_difference_leftover_attrs(basis, bbox=None):
    """Identity for a leftover wall after Difference."""
    return boolean_leftover_attrs(basis, 'difference', bbox)

def boolean_intersection_leftover_attrs(basis, bbox=None):
    """Identity for a leftover wall after Intersection."""
    return boolean_leftover_attrs(basis, 'intersection', bbox)


def _offset_surface_as_analytic(occ_face, surf, bbox):
    """Analytic attrs for an OffsetSurface leftover, or ``None``.

    ``MakeFace(offset, umin, umax, vmin, vmax)`` stores a
    ``RectangularTrimmedSurface`` around the offset. The adaptor
    may still report ``OffsetSurface``, but ``BRep_Tool.Surface``
    then has no ``Offset()`` / ``BasisSurface()`` until the trim
    is peeled and the handle is downcast. Prefer
    ``Geom_OffsetSurface.Surface()`` (equivalent canonic, offset
    already applied) so a fillet that replaces the leftover with
    a cylinder or cone still matches the imported remnant.
    Missing wraps return ``None`` so the caller can fall
    through to ``other``. Peel the rectangular trim first
    (Wave 140 / 142). A near-plane or near-cylinder cone,
    or an unexplained basis, is ``None`` rather than a
    guessed plane.
    """
    candidates = []
    stored = _face_geom_surface(occ_face)
    if stored is not None:
        candidates.append(stored)
    adaptor_geom = _adaptor_stored_surface(surf)
    if adaptor_geom is not None:
        candidates.append(adaptor_geom)

    for geom in candidates:
        extracted = _offset_geom_as_analytic(geom, bbox)
        if extracted is not None:
            return _apply_plane_face_orientation(occ_face, extracted)

    # Adaptor OffsetValue + BasisSurface — BasisSurface on the
    # wrap may be an Adaptor3d, not a Geom_Surface.
    try:
        offset = _adaptor_offset_distance(surf)
        basis = _adaptor_offset_basis(surf)
    except Exception:
        offset, basis = None, None
    if offset is not None and basis is not None:
        basis_geom = _geom_from_maybe_adaptor(basis)
        basis_attrs = _geom_surface_analytic_attrs(
            basis_geom if basis_geom is not None else basis)
        predicted = offset_analytic_attrs(basis_attrs, offset, bbox)
        if predicted is not None:
            return _apply_plane_face_orientation(occ_face, predicted)
    return None

def _offset_geom_as_analytic(geom, bbox):
    """Analytic attrs from a stored / peeled OffsetSurface, or ``None``."""
    peeled = _peel_trimmed_surface(geom)
    # Wave 166: Offset∘Offset of a five-analytic leftover
    # before Wave 145–150 invent a grown canonic via
    # Surface(). Keep the leftover offset as an identity
    # field. Do not invent grown radii.
    extracted = _offset_nested_offset_handle_as_analytic(peeled, bbox)
    if extracted is not None:
        return extracted
    # Wave 145: Offset of a SurfaceOfRevolution leftover
    # before the equivalent-canonic path. OCC Surface() of
    # a non-canonic basis may return a BSpline approximation;
    # classify the revolution, then apply the offset.
    extracted = _offset_revolution_handle_as_analytic(peeled, bbox)
    if extracted is not None:
        return extracted
    # Wave 146: Offset of a torus leftover whose Surface()
    # is a BSpline. Revolution torus already returned above.
    extracted = _offset_torus_handle_as_analytic(peeled, bbox)
    if extracted is not None:
        return extracted
    # Wave 147: Offset of a sphere leftover whose Surface()
    # is a BSpline. Revolution sphere already returned above.
    extracted = _offset_sphere_handle_as_analytic(peeled, bbox)
    if extracted is not None:
        return extracted
    # Wave 148: Offset of a cone leftover whose Surface()
    # is a BSpline. Revolution cone already returned above.
    extracted = _offset_cone_handle_as_analytic(peeled, bbox)
    if extracted is not None:
        return extracted
    # Wave 149: Offset of a plane leftover whose Surface()
    # is a BSpline. Extrusion-plane leftover already
    # classified above via the extrusion handle.
    extracted = _offset_plane_handle_as_analytic(peeled, bbox)
    if extracted is not None:
        return extracted
    # Wave 150: Offset of a cylinder leftover whose
    # Surface() is a BSpline. Revolution / extrusion
    # cylinder leftover already classified above.
    extracted = _offset_cylinder_handle_as_analytic(peeled, bbox)
    if extracted is not None:
        return extracted
    # Wave 151: Offset of an extruded-ellipse leftover.
    # Five-analytic leftovers already classified above.
    extracted = _offset_extruded_ellipse_handle_as_analytic(peeled, bbox)
    if extracted is not None:
        return extracted
    # Wave 152: Offset of a revolved-ellipse leftover.
    # Extruded-ellipse leftovers already classified above.
    extracted = _offset_revolved_ellipse_handle_as_analytic(peeled, bbox)
    if extracted is not None:
        return extracted
    # Wave 153: Offset of an extruded-hyperbola leftover.
    # Ellipse leftovers already classified above.
    extracted = _offset_extruded_hyperbola_handle_as_analytic(peeled, bbox)
    if extracted is not None:
        return extracted
    # Wave 154: Offset of a revolved-hyperbola leftover.
    # Extruded-hyperbola leftovers already classified above.
    extracted = _offset_revolved_hyperbola_handle_as_analytic(peeled, bbox)
    if extracted is not None:
        return extracted
    # Wave 155: Offset of an extruded-parabola leftover.
    # Hyperbola leftovers already classified above.
    extracted = _offset_extruded_parabola_handle_as_analytic(peeled, bbox)
    if extracted is not None:
        return extracted
    # Wave 156: Offset of a revolved-parabola leftover.
    # Extruded-parabola leftovers already classified above.
    extracted = _offset_revolved_parabola_handle_as_analytic(peeled, bbox)
    if extracted is not None:
        return extracted
    # Wave 157: Offset of an extruded-bezier leftover.
    # Parabola leftovers already classified above.
    extracted = _offset_extruded_bezier_handle_as_analytic(peeled, bbox)
    if extracted is not None:
        return extracted
    # Wave 158: Offset of a revolved-bezier leftover.
    # Extruded-bezier leftovers already classified above.
    extracted = _offset_revolved_bezier_handle_as_analytic(peeled, bbox)
    if extracted is not None:
        return extracted
    # Wave 159: Offset of an extruded-bspline leftover.
    # Bezier leftovers already classified above.
    extracted = _offset_extruded_bspline_handle_as_analytic(peeled, bbox)
    if extracted is not None:
        return extracted
    # Wave 160: Offset of a revolved-bspline leftover.
    # Extruded-bspline leftovers already classified above.
    extracted = _offset_revolved_bspline_handle_as_analytic(peeled, bbox)
    if extracted is not None:
        return extracted
    # Wave 170: Offset of a hyperbolic-paraboloid leftover.
    # Ahead of bezier_surface — a bilinear saddle is this
    # leftover, not a generic dish. Ahead of canal / pipe.
    extracted = _offset_hyperbolic_paraboloid_handle_as_analytic(
        peeled, bbox)
    if extracted is not None:
        return extracted
    # Wave 171: Offset of an elliptic-paraboloid leftover.
    # Ahead of bezier_surface — a degree-2 elliptic
    # paraboloid is this leftover, not a generic dish.
    # Ahead of canal / pipe (laptop ``3dd75479``).
    extracted = _offset_elliptic_paraboloid_handle_as_analytic(
        peeled, bbox)
    if extracted is not None:
        return extracted
    # Wave 172: Offset of an elliptic-cone leftover.
    # Ahead of bezier_surface — a degree 2×1 tapering
    # elliptic section is this leftover, not a generic
    # dish. Ahead of canal / pipe (laptop ``3dd75479``).
    extracted = _offset_elliptic_cone_handle_as_analytic(
        peeled, bbox)
    if extracted is not None:
        return extracted
    # Wave 173: Offset of an elliptic-cylinder leftover.
    # Ahead of bezier_surface — a 3×2 parallel-ruling
    # leftover is this leftover, not a generic dish.
    # Ahead of canal / pipe (laptop ``3dd75479``).
    extracted = _offset_elliptic_cylinder_handle_as_analytic(
        peeled, bbox)
    if extracted is not None:
        return extracted
    # Wave 174: Offset of a hyperbolic-cylinder leftover.
    # After elliptic-cylinder. Ahead of bezier_surface /
    # canal / pipe (laptop ``3dd75479``).
    extracted = _offset_hyperbolic_cylinder_handle_as_analytic(
        peeled, bbox)
    if extracted is not None:
        return extracted
    # Wave 175: Offset of a parabolic-cylinder leftover.
    # After hyperbolic-cylinder. Ahead of bezier_surface /
    # canal / pipe (laptop ``3dd75479``).
    extracted = _offset_parabolic_cylinder_handle_as_analytic(
        peeled, bbox)
    if extracted is not None:
        return extracted
    # Wave 176: Offset of a hyperbolic-cone leftover.
    # After parabolic-cylinder. Ahead of bezier_surface /
    # canal / pipe (laptop ``3dd75479``).
    extracted = _offset_hyperbolic_cone_handle_as_analytic(
        peeled, bbox)
    if extracted is not None:
        return extracted
    # Wave 177: Offset of a parabolic-cone leftover.
    # After hyperbolic-cone. Ahead of bezier_surface /
    # canal / pipe (laptop ``3dd75479``).
    extracted = _offset_parabolic_cone_handle_as_analytic(
        peeled, bbox)
    if extracted is not None:
        return extracted
    # Wave 161: Offset of a BezierSurface leftover.
    # Curve-based leftovers already classified above.
    extracted = _offset_bezier_surface_handle_as_analytic(peeled, bbox)
    if extracted is not None:
        return extracted
    # Wave 167: Offset of a hyperboloid leftover.
    # Ahead of canal / pipe — Offset-iso sampling of a
    # skew-line revolution can look like a canal
    # (laptop ``3dd75479``). Do not invent a grown
    # throat. Cylinder / cone leftovers stay first-class.
    # A revolved-hyperbola leftover stays on #978.
    extracted = _offset_hyperboloid_handle_as_analytic(peeled, bbox)
    if extracted is not None:
        return extracted
    # Wave 168: Offset of a paraboloid leftover.
    # Ahead of canal / pipe — Offset-iso sampling of an
    # on-axis parabola revolution can look like a canal
    # (laptop ``3dd75479``). Do not invent a grown
    # focal. An off-axis parabola stays on #993.
    extracted = _offset_paraboloid_handle_as_analytic(peeled, bbox)
    if extracted is not None:
        return extracted
    # Wave 169: Offset of an ellipsoid leftover.
    # Ahead of canal / pipe — Offset-iso sampling of an
    # on-axis ellipse revolution can look like a canal
    # (laptop ``3dd75479``). Do not invent grown
    # major / minor. An off-axis ellipse stays on #967.
    extracted = _offset_ellipsoid_handle_as_analytic(peeled, bbox)
    if extracted is not None:
        return extracted
    # Wave 178: Offset of an other leftover. Ahead of
    # canal / pipe — Offset-iso sampling of an
    # unclassified extrusion / revolution can look
    # like a canal (laptop ``3dd75479``). After every
    # named leftover. Bbox-only; do not invent an
    # analytic kind. Offset-0 stays authored
    # (Housing.plane_0).
    extracted = _offset_other_handle_as_analytic(peeled, bbox)
    if extracted is not None:
        return extracted
    # Depth-agnostic nest: one peel loop for every finite
    # depth >= 2. Trim is peeled before every wrap, offsets
    # accumulate, and nested cones are not apex-slid.
    extracted = _offset_nested_offset_other_handle_as_analytic(
        peeled, bbox)
    if extracted is not None:
        return extracted
    # Wave 163: Offset of a canal leftover. A canal BSpline
    # is this leftover, not Wave 162. A line-revolution
    # leftover stays on Wave 167 / #922 / #944 above.
    # A paraboloid leftover stays on Wave 168 above.
    # An ellipsoid leftover stays on Wave 169 above.
    # A hyperbolic-paraboloid leftover stays on Wave 170
    # above. An other leftover Offset stays on Wave 178
    # above. A nested Offset-of-other leftover stays on
    # Wave 179 above. A triple-nested Offset-of-other
    # leftover stays on Wave 180 above. A
    # quadruple-nested Offset-of-other leftover stays
    # on Wave 181 above. A quintuple-nested
    # Offset-of-other leftover stays on Wave 182 above.
    # A sextuple-nested Offset-of-other leftover stays
    # on Wave 183 above. A septuple-nested
    # Offset-of-other leftover stays on Wave 184 above.
    # An octuple-nested Offset-of-other leftover
    # stays on Wave 185 above. A nonuple-nested
    # Offset-of-other leftover stays on Wave 186
    # above. A decuple-nested Offset-of-other
    # leftover stays on Wave 187 above. An
    # undecuple-nested Offset-of-other leftover
    # stays on Wave 188 above. A duodecuple-nested
    # Offset-of-other leftover stays on Wave 189
    # above. A tredecuple-nested Offset-of-other leftover
    # stays on Wave 190 above. A quattuordecuple-nested
    # Offset-of-other leftover stays on Wave 191 above.
    # A quindecuple-nested Offset-of-other leftover
    # stays on Wave 192 above. A sexdecuple-nested
    # Offset-of-other leftover stays on Wave 193
    # above. A septdecuple-nested Offset-of-other
    # leftover stays on Wave 194 above. An
    # octodecuple-nested Offset-of-other leftover
    # stays on Wave 195 above. A
    # novemdecuple-nested Offset-of-other leftover
    # stays on Wave 196 above. A
    # vicenary-nested Offset-of-other leftover
    # stays on Wave 197 above. An
    # unviguple-nested Offset-of-other leftover
    # stays on Wave 198 above. A
    # duoviguple-nested Offset-of-other leftover
    # stays on Wave 199 above. A
    # treviguple-nested Offset-of-other leftover
    # stays on Wave 200 above.
    # A quattuorviguple-nested Offset-of-other leftover
    # stays on Wave 201 above.
    # A quinviguple-nested Offset-of-other leftover
    # stays on Wave 202 above.
    # A sexviguple-nested Offset-of-other leftover
    # stays on Wave 203 above.
    # A septviguple-nested Offset-of-other leftover
    # stays on Wave 204 above.
    # An octoviguple-nested Offset-of-other leftover
    # stays on Wave 205 above.
    # A novemviguple-nested Offset-of-other leftover
    # stays on Wave 206 above.
    # A trigintuple-nested Offset-of-other leftover
    # stays on Wave 207 above.
    # An untrigintuple-nested Offset-of-other leftover
    # stays on Wave 208 above.
    # A duotrigintuple-nested Offset-of-other leftover
    # stays on Wave 210 above.
    # A tretrigintuple-nested Offset-of-other leftover
    # stays on Wave 211 above.
    # A quattuortrigintuple-nested Offset-of-other leftover
    # stays on Wave 212 above.
    extracted = _offset_canal_handle_as_analytic(peeled, bbox)
    if extracted is not None:
        return extracted
    # Wave 164: Offset of a pipe leftover. A pipe BSpline
    # is this leftover, not Wave 162. A circular spine
    # is the canal leftover above.
    extracted = _offset_pipe_handle_as_analytic(peeled, bbox)
    if extracted is not None:
        return extracted
    # Wave 165: Offset of a loft leftover. A loft BSpline
    # is this leftover, not Wave 162. Circular sections
    # stay on the pipe / canal leftover above.
    extracted = _offset_loft_handle_as_analytic(peeled, bbox)
    if extracted is not None:
        return extracted
    # Wave 166: Offset∘Offset of a five-analytic leftover.
    # A single Offset wrap stays on Wave 140–150 above.
    # Do not invent grown radii.
    extracted = _offset_nested_offset_handle_as_analytic(peeled, bbox)
    if extracted is not None:
        return extracted
    # Wave 162: Offset of a multi-span BSplineSurface leftover.
    # BezierSurface leftovers already classified above.
    extracted = _offset_bspline_surface_handle_as_analytic(peeled, bbox)
    if extracted is not None:
        return extracted
    offset_h = _downcast_offset_surface(peeled)
    if offset_h is None:
        # Already canonic (fillet / STEP replaced the leftover).
        attrs = _geom_surface_analytic_attrs(peeled)
        if attrs is not None and attrs.get('kind') in _OFFSET_ANALYTIC_KINDS:
            out = dict(attrs)
            out['bbox'] = bbox
            return out
        return None
    equivalent = _offset_equivalent_surface(offset_h)
    if equivalent is not None:
        attrs = _geom_surface_analytic_attrs(equivalent)
        if attrs is not None and attrs.get('kind') in _OFFSET_ANALYTIC_KINDS:
            out = dict(attrs)
            out['bbox'] = bbox
            return out
    delta = _offset_distance(offset_h)
    basis = _offset_basis_surface(offset_h)
    if delta is None or basis is None:
        return None
    if _downcast_offset_surface(_peel_trimmed_surface(basis)) is not None:
        # Nested wraps belong to the peel loop. Do not
        # apex-slide or grow them one delta at a time.
        return None
    basis_attrs = _geom_surface_analytic_attrs(basis)
    return offset_analytic_attrs(basis_attrs, delta, bbox)


def _geom_surface_analytic_attrs(geom, *, _depth: int = 0):
    """Plane / cylinder / cone / sphere / torus attrs from a ``Geom_Surface``.

    Peel a rectangular trim first. Nested ``OffsetSurface``
    prefers the equivalent canonic, then Offset + basis
    (depth-capped). A cone is returned so
    :func:`offset_analytic_attrs` can slide the apex (or
    refuse a near-plane / near-cylinder leftover). A peeled
    ``SurfaceOfRevolution`` leftover reports the same analytic
    as :func:`_geom_revolution_handle_as_analytic`. A peeled
    ``SurfaceOfLinearExtrusion`` leftover reports the same
    analytic as :func:`_geom_extrusion_handle_as_analytic`
    (line → plane, circle → cylinder, ellipse stays
    ``extruded_ellipse`` so the offset gate can refuse).
    An Offset of a ``SurfaceOfRevolution`` leftover
    (Wave 145) reports the offset analytic via
    :func:`_offset_revolution_handle_as_analytic`.
    An Offset of a sphere leftover (Wave 147) reports
    the grown sphere via
    :func:`_offset_sphere_handle_as_analytic`.
    An Offset of a cone leftover (Wave 148) reports
    the slid cone via
    :func:`_offset_cone_handle_as_analytic`.
    An Offset of a plane leftover (Wave 149) reports
    the slid plane via
    :func:`_offset_plane_handle_as_analytic`.
    An Offset of a cylinder leftover (Wave 150) reports
    the grown cylinder via
    :func:`_offset_cylinder_handle_as_analytic`.
    An Offset of an extruded-ellipse leftover (Wave 151)
    reports that extrusion plus the leftover offset via
    :func:`_offset_extruded_ellipse_handle_as_analytic`.
    An Offset of a revolved-ellipse leftover (Wave 152)
    reports that revolution plus the leftover offset via
    :func:`_offset_revolved_ellipse_handle_as_analytic`.
    An Offset of an extruded-hyperbola leftover (Wave 153)
    reports that extrusion plus the leftover offset via
    :func:`_offset_extruded_hyperbola_handle_as_analytic`.
    An Offset of a revolved-hyperbola leftover (Wave 154)
    reports that revolution plus the leftover offset via
    :func:`_offset_revolved_hyperbola_handle_as_analytic`.
    An Offset of an extruded-parabola leftover (Wave 155)
    reports that extrusion plus the leftover offset via
    :func:`_offset_extruded_parabola_handle_as_analytic`.
    An Offset of a revolved-parabola leftover (Wave 156)
    reports that revolution plus the leftover offset via
    :func:`_offset_revolved_parabola_handle_as_analytic`.
    An Offset of an extruded-bezier leftover (Wave 157)
    reports that extrusion plus the leftover offset via
    :func:`_offset_extruded_bezier_handle_as_analytic`.
    An Offset of a revolved-bezier leftover (Wave 158)
    reports that revolution plus the leftover offset via
    :func:`_offset_revolved_bezier_handle_as_analytic`.
    An Offset of an extruded-bspline leftover (Wave 159)
    reports that extrusion plus the leftover offset via
    :func:`_offset_extruded_bspline_handle_as_analytic`.
    An Offset of a revolved-bspline leftover (Wave 160)
    reports that revolution plus the leftover offset via
    :func:`_offset_revolved_bspline_handle_as_analytic`.
    An Offset of a BezierSurface leftover (Wave 161)
    reports that patch plus the leftover offset via
    :func:`_offset_bezier_surface_handle_as_analytic`.
    An Offset of a multi-span BSplineSurface leftover
    (Wave 162) reports that patch plus the leftover
    offset via
    :func:`_offset_bspline_surface_handle_as_analytic`.
    An Offset of a canal leftover (Wave 163) reports
    that canal plus the leftover offset via
    :func:`_offset_canal_handle_as_analytic`.
    An Offset of a pipe leftover (Wave 164) reports
    that pipe plus the leftover offset via
    :func:`_offset_pipe_handle_as_analytic`.
    An Offset of a loft leftover (Wave 165) reports
    that loft plus the leftover offset via
    :func:`_offset_loft_handle_as_analytic`.
    An Offset of a nested OffsetSurface leftover
    (Wave 166) reports the innermost analytic plus
    the leftover offset via
    :func:`_offset_nested_offset_handle_as_analytic`
    (do not invent grown radii).
    An Offset of a hyperboloid leftover
    (Wave 167) reports that hyperboloid plus
    the leftover offset via
    :func:`_offset_hyperboloid_handle_as_analytic`
    (do not invent a grown throat).
    An Offset of a paraboloid leftover
    (Wave 168) reports that paraboloid plus
    the leftover offset via
    :func:`_offset_paraboloid_handle_as_analytic`
    (do not invent a grown focal).
    An Offset of an ellipsoid leftover
    (Wave 169) reports that ellipsoid plus
    the leftover offset via
    :func:`_offset_ellipsoid_handle_as_analytic`
    (do not invent grown major / minor).
    An Offset of a hyperbolic-paraboloid leftover
    (Wave 170) reports that saddle plus
    the leftover offset via
    :func:`_offset_hyperbolic_paraboloid_handle_as_analytic`
    (do not invent grown poles).
    An Offset of an elliptic-paraboloid leftover
    (Wave 171) reports that dish plus
    the leftover offset via
    :func:`_offset_elliptic_paraboloid_handle_as_analytic`
    (do not invent grown poles).
    An Offset of an elliptic-cone leftover
    (Wave 172) reports that leftover plus
    the leftover offset via
    :func:`_offset_elliptic_cone_handle_as_analytic`
    (do not invent grown poles / semi-axes).
    An Offset of an elliptic-cylinder leftover
    (Wave 173) reports that leftover plus
    the leftover offset via
    :func:`_offset_elliptic_cylinder_handle_as_analytic`
    (do not invent grown poles / semi-axes).
    An Offset of a hyperbolic-cylinder leftover
    (Wave 174) reports that leftover plus
    the leftover offset via
    :func:`_offset_hyperbolic_cylinder_handle_as_analytic`
    (do not invent grown poles / semi-axes).
    An Offset of a parabolic-cylinder leftover
    (Wave 175) reports that leftover plus
    the leftover offset via
    :func:`_offset_parabolic_cylinder_handle_as_analytic`
    (do not invent grown poles / semi-axes).
    An Offset of a hyperbolic-cone leftover
    (Wave 176) reports that leftover plus
    the leftover offset via
    :func:`_offset_hyperbolic_cone_handle_as_analytic`
    (do not invent grown poles / semi-axes).
    An Offset of a parabolic-cone leftover
    (Wave 177) reports that leftover plus
    the leftover offset via
    :func:`_offset_parabolic_cone_handle_as_analytic`
    (do not invent grown poles / semi-axes).
    Missing wraps return ``None``. No face-orientation
    flip — the offset face applies that itself.
    """
    if geom is None or _depth > 6:
        return None
    geom = _peel_trimmed_surface(geom)
    from OCC.Core.GeomAbs import (
        GeomAbs_Cone,
        GeomAbs_Cylinder,
        GeomAbs_OffsetSurface,
        GeomAbs_Plane,
        GeomAbs_Sphere,
        GeomAbs_Torus,
    )
    from OCC.Core.GeomAdaptor import GeomAdaptor_Surface

    try:
        adapt = GeomAdaptor_Surface(geom)
        kind = adapt.GetType()
    except Exception:
        return None
    if kind == GeomAbs_OffsetSurface:
        # Wave 166: Offset∘Offset of a five-analytic leftover
        # before Wave 145–150 invent a grown canonic via
        # Surface(). Keep the leftover offset as an identity
        # field. Do not invent grown radii.
        extracted = _offset_nested_offset_handle_as_analytic(geom)
        if extracted is not None:
            out = dict(extracted)
            out.pop('bbox', None)
            return out
        # Wave 145: Offset of a revolution leftover before
        # equivalent-canonic (BSpline approximation).
        extracted = _offset_revolution_handle_as_analytic(geom)
        if extracted is not None:
            out = dict(extracted)
            out.pop('bbox', None)
            return out
        extracted = _offset_torus_handle_as_analytic(geom)
        if extracted is not None:
            out = dict(extracted)
            out.pop('bbox', None)
            return out
        extracted = _offset_sphere_handle_as_analytic(geom)
        if extracted is not None:
            out = dict(extracted)
            out.pop('bbox', None)
            return out
        extracted = _offset_cone_handle_as_analytic(geom)
        if extracted is not None:
            out = dict(extracted)
            out.pop('bbox', None)
            return out
        extracted = _offset_plane_handle_as_analytic(geom)
        if extracted is not None:
            out = dict(extracted)
            out.pop('bbox', None)
            return out
        extracted = _offset_cylinder_handle_as_analytic(geom)
        if extracted is not None:
            out = dict(extracted)
            out.pop('bbox', None)
            return out
        extracted = _offset_extruded_ellipse_handle_as_analytic(geom)
        if extracted is not None:
            out = dict(extracted)
            out.pop('bbox', None)
            return out
        extracted = _offset_revolved_ellipse_handle_as_analytic(geom)
        if extracted is not None:
            out = dict(extracted)
            out.pop('bbox', None)
            return out
        extracted = _offset_extruded_hyperbola_handle_as_analytic(geom)
        if extracted is not None:
            out = dict(extracted)
            out.pop('bbox', None)
            return out
        extracted = _offset_revolved_hyperbola_handle_as_analytic(geom)
        if extracted is not None:
            out = dict(extracted)
            out.pop('bbox', None)
            return out
        extracted = _offset_extruded_parabola_handle_as_analytic(geom)
        if extracted is not None:
            out = dict(extracted)
            out.pop('bbox', None)
            return out
        extracted = _offset_revolved_parabola_handle_as_analytic(geom)
        if extracted is not None:
            out = dict(extracted)
            out.pop('bbox', None)
            return out
        extracted = _offset_extruded_bezier_handle_as_analytic(geom)
        if extracted is not None:
            out = dict(extracted)
            out.pop('bbox', None)
            return out
        extracted = _offset_revolved_bezier_handle_as_analytic(geom)
        if extracted is not None:
            out = dict(extracted)
            out.pop('bbox', None)
            return out
        extracted = _offset_extruded_bspline_handle_as_analytic(geom)
        if extracted is not None:
            out = dict(extracted)
            out.pop('bbox', None)
            return out
        extracted = _offset_revolved_bspline_handle_as_analytic(geom)
        if extracted is not None:
            out = dict(extracted)
            out.pop('bbox', None)
            return out
        extracted = _offset_hyperbolic_paraboloid_handle_as_analytic(geom)
        if extracted is not None:
            out = dict(extracted)
            out.pop('bbox', None)
            return out
        extracted = _offset_elliptic_paraboloid_handle_as_analytic(geom)
        if extracted is not None:
            out = dict(extracted)
            out.pop('bbox', None)
            return out
        extracted = _offset_elliptic_cone_handle_as_analytic(geom)
        if extracted is not None:
            out = dict(extracted)
            out.pop('bbox', None)
            return out
        extracted = _offset_elliptic_cylinder_handle_as_analytic(geom)
        if extracted is not None:
            out = dict(extracted)
            out.pop('bbox', None)
            return out
        extracted = _offset_hyperbolic_cylinder_handle_as_analytic(geom)
        if extracted is not None:
            out = dict(extracted)
            out.pop('bbox', None)
            return out
        extracted = _offset_parabolic_cylinder_handle_as_analytic(geom)
        if extracted is not None:
            out = dict(extracted)
            out.pop('bbox', None)
            return out
        extracted = _offset_hyperbolic_cone_handle_as_analytic(geom)
        if extracted is not None:
            out = dict(extracted)
            out.pop('bbox', None)
            return out
        extracted = _offset_parabolic_cone_handle_as_analytic(geom)
        if extracted is not None:
            out = dict(extracted)
            out.pop('bbox', None)
            return out
        extracted = _offset_bezier_surface_handle_as_analytic(geom)
        if extracted is not None:
            out = dict(extracted)
            out.pop('bbox', None)
            return out
        extracted = _offset_hyperboloid_handle_as_analytic(geom)
        if extracted is not None:
            out = dict(extracted)
            out.pop('bbox', None)
            return out
        extracted = _offset_paraboloid_handle_as_analytic(geom)
        if extracted is not None:
            out = dict(extracted)
            out.pop('bbox', None)
            return out
        extracted = _offset_ellipsoid_handle_as_analytic(geom)
        if extracted is not None:
            out = dict(extracted)
            out.pop('bbox', None)
            return out
        extracted = _offset_other_handle_as_analytic(geom)
        if extracted is not None:
            out = dict(extracted)
            out.pop('bbox', None)
            return out
        # Depth-agnostic nest: one peel loop for every finite
        # depth >= 2. Trim is peeled before every wrap, offsets
        # accumulate, and nested cones are not apex-slid.
        extracted = _offset_nested_offset_other_handle_as_analytic(geom)
        if extracted is not None:
            out = dict(extracted)
            out.pop('bbox', None)
            return out
        extracted = _offset_canal_handle_as_analytic(geom)
        if extracted is not None:
            out = dict(extracted)
            out.pop('bbox', None)
            return out
        extracted = _offset_pipe_handle_as_analytic(geom)
        if extracted is not None:
            out = dict(extracted)
            out.pop('bbox', None)
            return out
        extracted = _offset_loft_handle_as_analytic(geom)
        if extracted is not None:
            out = dict(extracted)
            out.pop('bbox', None)
            return out
        extracted = _offset_bspline_surface_handle_as_analytic(geom)
        if extracted is not None:
            out = dict(extracted)
            out.pop('bbox', None)
            return out
        offset_h = _downcast_offset_surface(geom)
        if offset_h is not None:
            equivalent = _offset_equivalent_surface(offset_h)
            if equivalent is not None:
                return _geom_surface_analytic_attrs(
                    equivalent, _depth=_depth + 1)
        inner_off = _offset_distance(offset_h if offset_h is not None else geom)
        inner_basis = _offset_basis_surface(
            offset_h if offset_h is not None else geom)
        if inner_off is None or inner_basis is None:
            return None
        if _downcast_offset_surface(_peel_trimmed_surface(inner_basis)) is not None:
            # Nested wraps belong to the peel loop. Do not
            # apex-slide or grow them one delta at a time.
            return None
        inner = _geom_surface_analytic_attrs(inner_basis, _depth=_depth + 1)
        return offset_analytic_attrs(inner, inner_off)
    if kind == GeomAbs_Plane:
        try:
            plane = adapt.Plane()
            loc = plane.Location()
            axis = plane.Axis().Direction()
        except Exception:
            return None
        return {
            'kind':   'plane',
            'point':  (loc.X(), loc.Y(), loc.Z()),
            'normal': (axis.X(), axis.Y(), axis.Z()),
        }
    if kind == GeomAbs_Cylinder:
        try:
            cyl = adapt.Cylinder()
            axis = cyl.Axis()
            loc = axis.Location()
            dir_ = axis.Direction()
            radius = cyl.Radius()
        except Exception:
            return None
        return {
            'kind':   'cylinder',
            'point':  (loc.X(), loc.Y(), loc.Z()),
            'axis':   (dir_.X(), dir_.Y(), dir_.Z()),
            'radius': radius,
        }
    if kind == GeomAbs_Sphere:
        try:
            sph = adapt.Sphere()
            loc = sph.Location()
            radius = sph.Radius()
        except Exception:
            return None
        return {
            'kind':   'sphere',
            'center': (loc.X(), loc.Y(), loc.Z()),
            'radius': radius,
        }
    if kind == GeomAbs_Torus:
        try:
            tor = adapt.Torus()
            loc = tor.Location()
            axis = tor.Axis().Direction()
            major = tor.MajorRadius()
            minor = tor.MinorRadius()
        except Exception:
            return None
        return {
            'kind':         'torus',
            'center':       (loc.X(), loc.Y(), loc.Z()),
            'axis':         (axis.X(), axis.Y(), axis.Z()),
            'major_radius': major,
            'minor_radius': minor,
        }
    if kind == GeomAbs_Cone:
        try:
            cone = adapt.Cone()
            apex = cone.Apex()
            axis = cone.Axis().Direction()
            half = abs(float(cone.SemiAngle()))
        except Exception:
            return None
        return {
            'kind':       'cone',
            'apex':       (apex.X(), apex.Y(), apex.Z()),
            'axis':       (axis.X(), axis.Y(), axis.Z()),
            'half_angle': half,
        }
    # Wave 140: after peel, a MakeFace leftover is a
    # SurfaceOfRevolution whose adaptor type may still be
    # OtherSurface. Read the geom handle.
    extracted = _geom_revolution_handle_as_analytic(geom)
    if extracted is not None:
        out = dict(extracted)
        out.pop('bbox', None)
        return out
    # Wave 144: same peel-then-handle for a
    # SurfaceOfLinearExtrusion leftover (OffsetSurface of
    # a line / circle extrusion). An ellipse stays
    # extruded_ellipse so offset_analytic_attrs can refuse.
    extracted = _geom_extrusion_handle_as_analytic(geom)
    if extracted is not None:
        out = dict(extracted)
        out.pop('bbox', None)
        return out
    # Wave 170: a bilinear saddle is the hyperbolic-
    # paraboloid leftover, not a generic dish. Ahead
    # of Wave 161 / canal / pipe.
    extracted = _hyperbolic_paraboloid_handle_as_analytic(geom)
    if extracted is not None:
        out = dict(extracted)
        out.pop('bbox', None)
        return out
    extracted = _offset_hyperbolic_paraboloid_handle_as_analytic(geom)
    if extracted is not None:
        out = dict(extracted)
        out.pop('bbox', None)
        return out
    # Wave 171: a degree-2 elliptic paraboloid is this
    # leftover, not a generic dish. Ahead of Wave 161 /
    # canal / pipe. A revolution paraboloid stays on
    # Wave 168. A bilinear saddle stays on Wave 170.
    extracted = _elliptic_paraboloid_handle_as_analytic(geom)
    if extracted is not None:
        out = dict(extracted)
        out.pop('bbox', None)
        return out
    extracted = _offset_elliptic_paraboloid_handle_as_analytic(geom)
    if extracted is not None:
        out = dict(extracted)
        out.pop('bbox', None)
        return out
    # Wave 172: a degree 2×1 elliptic cone is this
    # leftover, not a generic dish. Ahead of Wave 161 /
    # canal / pipe. A circular cone stays on #944.
    # An elliptic paraboloid stays on Wave 171.
    extracted = _elliptic_cone_handle_as_analytic(geom)
    if extracted is not None:
        out = dict(extracted)
        out.pop('bbox', None)
        return out
    extracted = _offset_elliptic_cone_handle_as_analytic(geom)
    if extracted is not None:
        out = dict(extracted)
        out.pop('bbox', None)
        return out
    # Wave 173: a degree 2×1 elliptic cylinder is this
    # leftover, not a generic dish. Ahead of Wave 161 /
    # canal / pipe. A circular cylinder stays on #956.
    # A concurrent-ruling elliptic cone stays on #1089.
    extracted = _elliptic_cylinder_handle_as_analytic(geom)
    if extracted is not None:
        out = dict(extracted)
        out.pop('bbox', None)
        return out
    extracted = _offset_elliptic_cylinder_handle_as_analytic(geom)
    if extracted is not None:
        out = dict(extracted)
        out.pop('bbox', None)
        return out
    # Wave 174: a degree 2×1 hyperbolic cylinder is this
    # leftover, not a generic dish. After Wave 173
    # elliptic-cylinder. Ahead of Wave 161 / canal /
    # pipe. A circular cylinder stays on #956. An
    # elliptic cone stays on Wave 172.
    extracted = _hyperbolic_cylinder_handle_as_analytic(geom)
    if extracted is not None:
        out = dict(extracted)
        out.pop('bbox', None)
        return out
    extracted = _offset_hyperbolic_cylinder_handle_as_analytic(geom)
    if extracted is not None:
        out = dict(extracted)
        out.pop('bbox', None)
        return out
    # Wave 175: a degree 2×1 parabolic cylinder is this
    # leftover, not a generic dish. After Wave 174
    # hyperbolic-cylinder. Ahead of Wave 161 / canal /
    # pipe. A circular cylinder stays on #956. An
    # elliptic cylinder stays on Wave 173. An
    # elliptic cone stays on Wave 172.
    extracted = _parabolic_cylinder_handle_as_analytic(geom)
    if extracted is not None:
        out = dict(extracted)
        out.pop('bbox', None)
        return out
    extracted = _offset_parabolic_cylinder_handle_as_analytic(geom)
    if extracted is not None:
        out = dict(extracted)
        out.pop('bbox', None)
        return out
    # Wave 176: a degree 2×1 hyperbolic cone is this
    # leftover, not a generic dish. After Wave 175
    # parabolic-cylinder. Ahead of Wave 161 / canal /
    # pipe. A circular cone stays on #944. A
    # flattened elliptic cone stays on Wave 172.
    extracted = _hyperbolic_cone_handle_as_analytic(geom)
    if extracted is not None:
        out = dict(extracted)
        out.pop('bbox', None)
        return out
    extracted = _offset_hyperbolic_cone_handle_as_analytic(geom)
    if extracted is not None:
        out = dict(extracted)
        out.pop('bbox', None)
        return out
    # Wave 177: a degree 2×1 parabolic cone is this
    # leftover, not a generic dish. After Wave 176
    # hyperbolic-cone. Ahead of Wave 161 / canal /
    # pipe. A circular cone stays on #944. A
    # flattened elliptic cone stays on Wave 172.
    # An opened hyperbolic cone stays on Wave 176.
    extracted = _parabolic_cone_handle_as_analytic(geom)
    if extracted is not None:
        out = dict(extracted)
        out.pop('bbox', None)
        return out
    extracted = _offset_parabolic_cone_handle_as_analytic(geom)
    if extracted is not None:
        out = dict(extracted)
        out.pop('bbox', None)
        return out
    # Wave 161: a MakeFace leftover BezierSurface (or
    # single-span BSplineSurface of the same poles).
    extracted = _bezier_surface_handle_as_analytic(geom)
    if extracted is not None:
        out = dict(extracted)
        out.pop('bbox', None)
        return out
    extracted = _offset_bezier_surface_handle_as_analytic(geom)
    if extracted is not None:
        out = dict(extracted)
        out.pop('bbox', None)
        return out
    # Wave 167: a hyperboloid leftover is not a
    # canal / pipe. Ahead of Wave 163 / 164 — Offset-iso
    # sampling of a skew-line revolution can look like
    # a canal (laptop ``3dd75479``). Do not invent a
    # grown throat.
    extracted = _hyperboloid_handle_as_analytic(geom)
    if extracted is not None:
        out = dict(extracted)
        out.pop('bbox', None)
        return out
    extracted = _offset_hyperboloid_handle_as_analytic(geom)
    if extracted is not None:
        out = dict(extracted)
        out.pop('bbox', None)
        return out
    # Wave 168: a paraboloid leftover is not a
    # canal / pipe. Ahead of Wave 163 / 164 — Offset-iso
    # sampling of an on-axis parabola revolution can
    # look like a canal (laptop ``3dd75479``). Do not
    # invent a grown focal. An off-axis parabola
    # stays on #993.
    extracted = _paraboloid_handle_as_analytic(geom)
    if extracted is not None:
        out = dict(extracted)
        out.pop('bbox', None)
        return out
    extracted = _offset_paraboloid_handle_as_analytic(geom)
    if extracted is not None:
        out = dict(extracted)
        out.pop('bbox', None)
        return out
    # Wave 169: an ellipsoid leftover is not a
    # canal / pipe. Ahead of Wave 163 / 164 — Offset-iso
    # sampling of an on-axis ellipse revolution can
    # look like a canal (laptop ``3dd75479``). Do not
    # invent grown major / minor. An off-axis ellipse
    # stays on #967.
    extracted = _ellipsoid_handle_as_analytic(geom)
    if extracted is not None:
        out = dict(extracted)
        out.pop('bbox', None)
        return out
    extracted = _offset_ellipsoid_handle_as_analytic(geom)
    if extracted is not None:
        out = dict(extracted)
        out.pop('bbox', None)
        return out
    # Wave 178: Offset of an other leftover. Ahead of
    # canal / pipe — Offset-iso sampling of an
    # unclassified extrusion / revolution can look
    # like a canal (laptop ``3dd75479``). After every
    # named leftover. Bbox-only; do not invent an
    # analytic kind.
    extracted = _offset_other_handle_as_analytic(geom)
    if extracted is not None:
        out = dict(extracted)
        out.pop('bbox', None)
        return out
    # Depth-agnostic nest: one peel loop for every finite
    # depth >= 2. Trim is peeled before every wrap, offsets
    # accumulate, and nested cones are not apex-slid.
    extracted = _offset_nested_offset_other_handle_as_analytic(geom)
    if extracted is not None:
        out = dict(extracted)
        out.pop('bbox', None)
        return out
    # Wave 163: a canal leftover is not a general patch.
    extracted = _canal_handle_as_analytic(geom)
    if extracted is not None:
        out = dict(extracted)
        out.pop('bbox', None)
        return out
    extracted = _offset_canal_handle_as_analytic(geom)
    if extracted is not None:
        out = dict(extracted)
        out.pop('bbox', None)
        return out
    # Wave 164: a pipe leftover is not a general patch.
    extracted = _pipe_handle_as_analytic(geom)
    if extracted is not None:
        out = dict(extracted)
        out.pop('bbox', None)
        return out
    extracted = _offset_pipe_handle_as_analytic(geom)
    if extracted is not None:
        out = dict(extracted)
        out.pop('bbox', None)
        return out
    # Wave 165: a loft leftover is not a general patch.
    extracted = _loft_handle_as_analytic(geom)
    if extracted is not None:
        out = dict(extracted)
        out.pop('bbox', None)
        return out
    extracted = _offset_loft_handle_as_analytic(geom)
    if extracted is not None:
        out = dict(extracted)
        out.pop('bbox', None)
        return out
    # Wave 166: Offset∘Offset of a five-analytic leftover
    # is not a grown analytic. Do not invent grown radii.
    extracted = _offset_nested_offset_handle_as_analytic(geom)
    if extracted is not None:
        out = dict(extracted)
        out.pop('bbox', None)
        return out
    # Wave 162: a MakeFace leftover multi-span
    # BSplineSurface. Single-span stays on Wave 161.
    extracted = _bspline_surface_handle_as_analytic(geom)
    if extracted is not None:
        out = dict(extracted)
        out.pop('bbox', None)
        return out
    extracted = _offset_bspline_surface_handle_as_analytic(geom)
    if extracted is not None:
        out = dict(extracted)
        out.pop('bbox', None)
        return out
    return None

# ── Seam-split surfaces ──────────────────────────────────────────────────────

#: Two surface parameters this close describe the same surface. Wider
#: than the catalog's ``RADIUS_TOLERANCE_MM`` because the two halves of
#: a split cylinder come out of a boolean, not out of the same sketch,
#: and OCC recomputes each half's geometry independently.
SURFACE_IDENTITY_TOL_MM: float = 1e-6

#: Decimal places for a direction component in a surface identity key.
#: Looser than the length tolerance because a unit vector's components
#: carry the accumulated error of whatever built them, and two pieces of
#: one swept ellipse can disagree in the last couple of digits of their
#: major direction while describing the same surface.
_DIRECTION_DIGITS: int = 5


# ── Wave 2 Live Wiring: TNP Binding v2, Dim Associativity & View Clipping ─────

def build_tnp_drawing_binder(drawing_id: str):
    """Create a Two-Layer ``TNPDrawingBinderV2`` for deterministic view entity binding."""
    from kenforma.drawing.binding.tnp_binding_v2 import TNPDrawingBinderV2
    return TNPDrawingBinderV2(drawing_id=drawing_id)


def make_tnp_entity_id(
    view_name: str,
    source_3d_face_id: str,
    kind: str,
    ordinal: int = 0,
) -> str:
    """Return a deterministic v2 TNP drawing entity ID for a projected 3D face."""
    from kenforma.drawing.binding.tnp_binding_v2 import make_deterministic_entity_id
    return make_deterministic_entity_id(view_name, source_3d_face_id, kind, ordinal=ordinal)


def reattach_drawing_dimensions(
    dimensions,
    rev_a_entities,
    rev_b_entities,
    *,
    lineage_map=None,
    pos_tol_mm: float = 5.0,
):
    """Re-attach Rev A drawing dimensions onto Rev B entities via ``dim_associativity_engine``."""
    from kenforma.drawing.binding.dim_associativity_engine import reattach_dimensions
    return reattach_dimensions(
        dimensions,
        rev_a_entities,
        rev_b_entities,
        lineage_map=lineage_map,
        pos_tol_mm=pos_tol_mm,
    )


def clip_drawing_view_segments(
    segments,
    *,
    mode: str = 'rect',
    rect_bounds_mm=None,
    circle_center_mm=None,
    circle_radius_mm: float = 10.0,
    cut_x_range_mm=None,
    residual_gap_mm: float = 5.0,
):
    """Clip or fold 2D projected drawing segments via ``view_clip_engine`` preserving TNP IDs."""
    from kenforma.drawing.binding.view_clip_engine import (
        apply_broken_view_fold_x,
        clip_view_to_detail_circle,
        clip_view_to_rect,
    )
    m = str(mode).strip().lower()
    if m == 'rect':
        if rect_bounds_mm is None or len(rect_bounds_mm) != 4:
            raise ValueError('rect mode requires rect_bounds_mm=(xmin, ymin, xmax, ymax)')
        xmin, ymin, xmax, ymax = rect_bounds_mm
        return clip_view_to_rect(segments, xmin_mm=xmin, ymin_mm=ymin, xmax_mm=xmax, ymax_mm=ymax)
    if m == 'circle':
        if circle_center_mm is None:
            raise ValueError('circle mode requires circle_center_mm=(cx, cy)')
        return clip_view_to_detail_circle(
            segments, center_mm=circle_center_mm, radius_mm=circle_radius_mm
        )
    if m == 'broken_x':
        if cut_x_range_mm is None or len(cut_x_range_mm) != 2:
            raise ValueError('broken_x mode requires cut_x_range_mm=(cut_xmin, cut_xmax)')
        return apply_broken_view_fold_x(
            segments,
            cut_xmin_mm=cut_x_range_mm[0],
            cut_xmax_mm=cut_x_range_mm[1],
            residual_gap_mm=residual_gap_mm,
        )
    raise ValueError(f'Unsupported clip mode {mode!r}; expected rect, circle, or broken_x')

# Wave 6A extracted helper modules (_occ_r3_*)
from kenforma.drawing.binding._occ_r3_1 import (  # noqa: E402, F401
    _surface_and_location,
    _revolved_ellipse_attrs,
    _revolved_hyperbola_attrs,
    _revolved_parabola_attrs,
    _dir3,
    circle_extrusion_cylinder_attrs,
    other_circle_extrusion_leftover_attrs,
    _extruded_circle_as_cylinder,
    line_extrusion_plane_attrs,
)
from kenforma.drawing.binding._occ_r3_2 import (  # noqa: E402, F401
    _extruded_line_as_plane,
    _adaptor_extrusion_as_analytic,
    _trimmed_extrusion_as_analytic,
    _adaptor_revolution_as_analytic,
    _trimmed_revolution_as_analytic,
    _downcast_extrusion_surface,
    _geom_direction,
    _downcast_revolution_surface,
    _geom_ax1,
)
from kenforma.drawing.binding._occ_r3_3 import (  # noqa: E402, F401
    _peel_trimmed_curve,
    _revolution_curve_as_analytic,
    _extrusion_curve_as_analytic,
    _extruded_bezier_from_adaptor,
)
from kenforma.drawing.binding._occ_r3_4 import (  # noqa: E402, F401
    _bezier_curve_identity,
    _extruded_bezier_from_curve,
    _extruded_bezier_attrs,
    _revolved_bezier_from_adaptor,
    _revolved_bezier_from_curve,
    _revolved_bezier_attrs,
    _parse_bezier_poles,
    _parse_bezier_weights,
    _parse_bspline_knots,
    _parse_bspline_mults,
)
from kenforma.drawing.binding._occ_r3_5 import (  # noqa: E402, F401
    _bspline_curve_identity,
    _extruded_bspline_from_adaptor,
    _extruded_bspline_from_curve,
    _extruded_bspline_attrs,
    _revolved_bspline_from_adaptor,
    _revolved_bspline_from_curve,
    _revolved_bspline_attrs,
)
from kenforma.drawing.binding._occ_r3_6 import (  # noqa: E402, F401
    _geom_extrusion_handle_as_analytic,
    _geom_revolution_handle_as_analytic,
    _offset_revolution_handle_as_analytic,
    _offset_torus_handle_as_analytic,
    _offset_sphere_handle_as_analytic,
)
from kenforma.drawing.binding._occ_r3_7 import (  # noqa: E402, F401
    _offset_cone_handle_as_analytic,
    _offset_plane_handle_as_analytic,
    _offset_cylinder_handle_as_analytic,
    _offset_extruded_ellipse_handle_as_analytic,
    _peel_offset_curve,
    _offset_curve_ellipse_extrusion_attrs,
)
from kenforma.drawing.binding._occ_r3_8 import (  # noqa: E402, F401
    _offset_revolved_ellipse_handle_as_analytic,
    _offset_curve_ellipse_revolution_attrs,
    _offset_extruded_hyperbola_handle_as_analytic,
    _offset_curve_hyperbola_extrusion_attrs,
    _offset_extruded_parabola_handle_as_analytic,
    _offset_curve_parabola_extrusion_attrs,
    _offset_extruded_bezier_handle_as_analytic,
)
from kenforma.drawing.binding._occ_r3_9 import (  # noqa: E402, F401
    _offset_curve_bezier_extrusion_attrs,
    _offset_extruded_bspline_handle_as_analytic,
    _offset_curve_bspline_extrusion_attrs,
    _offset_revolved_hyperbola_handle_as_analytic,
    _offset_curve_hyperbola_revolution_attrs,
    _offset_revolved_parabola_handle_as_analytic,
    _offset_curve_parabola_revolution_attrs,
)
from kenforma.drawing.binding._occ_r3_10 import (  # noqa: E402, F401
    _offset_revolved_bezier_handle_as_analytic,
    _offset_curve_bezier_revolution_attrs,
    _offset_revolved_bspline_handle_as_analytic,
    _offset_curve_bspline_revolution_attrs,
    circle_revolution_analytic_attrs,
    other_circle_revolution_leftover_attrs,
    _revolved_circle_as_analytic,
)
from kenforma.drawing.binding._occ_r3_11 import (  # noqa: E402, F401
    _cross3,
    line_revolution_analytic_attrs,
    _revolved_line_as_analytic,
    line_revolution_hyperboloid_attrs,
    offset_hyperboloid_attrs,
    _hyperboloid_handle_as_analytic,
    _offset_hyperboloid_handle_as_analytic,
    _line_revolution_leftover_kind,
)
from kenforma.drawing.binding._occ_r3_12 import (  # noqa: E402, F401
    _parab_symmetry_dir,
    parabola_revolution_paraboloid_attrs,
    offset_paraboloid_attrs,
    _paraboloid_handle_as_analytic,
    _offset_paraboloid_handle_as_analytic,
    _parabola_revolution_leftover_kind,
    ellipse_revolution_ellipsoid_attrs,
    offset_ellipsoid_attrs,
)
from kenforma.drawing.binding._occ_r3_13 import (  # noqa: E402, F401
    _ellipsoid_handle_as_analytic,
    _offset_ellipsoid_handle_as_analytic,
    _ellipse_revolution_leftover_kind,
    hyperbolic_paraboloid_attrs,
    offset_hyperbolic_paraboloid_attrs,
    _hyperbolic_paraboloid_handle_as_analytic,
    _offset_hyperbolic_paraboloid_handle_as_analytic,
    _hyperbolic_paraboloid_leftover_kind,
    _bezier_constant_second_diff,
)
from kenforma.drawing.binding._occ_r3_14 import (  # noqa: E402, F401
    _bezier22_eval,
    _poles_are_elliptic_paraboloid,
    elliptic_paraboloid_attrs,
    offset_elliptic_paraboloid_attrs,
    _elliptic_paraboloid_handle_as_analytic,
    _offset_elliptic_paraboloid_handle_as_analytic,
    _elliptic_paraboloid_leftover_kind,
    offset_other_attrs,
)
from kenforma.drawing.binding._occ_r3_15 import (  # noqa: E402, F401
    _offset_other_handle_as_analytic,
)
# Round 2 extracted helper families
from kenforma.drawing.binding._occ_boolean_leftover import (  # noqa: E402, F401
    _other_leftover_attrs_from_geom,
    _boolean_leftover_handle_as_analytic,
    _boolean_union_handle_as_analytic,
    _boolean_difference_handle_as_analytic,
    _boolean_intersection_handle_as_analytic,
)
from kenforma.drawing.binding._occ_offset_conics import (  # noqa: E402, F401
    offset_extruded_ellipse_attrs,
    offset_revolved_ellipse_attrs,
    offset_extruded_hyperbola_attrs,
    offset_revolved_hyperbola_attrs,
    offset_extruded_parabola_attrs,
)
from kenforma.drawing.binding._occ_offset_curves import (  # noqa: E402, F401
    offset_revolved_parabola_attrs,
    offset_extruded_bezier_attrs,
    offset_revolved_bezier_attrs,
    offset_extruded_bspline_attrs,
    offset_revolved_bspline_attrs,
)
from kenforma.drawing.binding._occ_bezier_surface import (  # noqa: E402, F401
    _parse_bezier_surface_poles,
    _parse_bezier_surface_weights,
    _bezier_surface_poles_are_planar,
    _bezier_surface_poles_are_extrusion,
    _bezier_surface_attrs,
    _bezier_surface_identity,
)
from kenforma.drawing.binding._occ_bezier_bspline_a import (  # noqa: E402, F401
    _bezier_surface_handle_as_analytic,
    _offset_bezier_surface_handle_as_analytic,
    offset_bezier_surface_attrs,
    _bspline_surface_attrs,
    _bspline_surface_identity,
)
from kenforma.drawing.binding._occ_bspline_surface import (  # noqa: E402, F401
    _bspline_surface_handle_as_analytic,
    _offset_bspline_surface_handle_as_analytic,
    offset_bspline_surface_attrs,
    _fit_circle_3d,
)
from kenforma.drawing.binding._occ_canal_surface import (  # noqa: E402, F401
    _circles_as_canal,
    _canal_attrs,
    _poles_as_canal,
    offset_canal_attrs,
    _canal_from_geom_surface,
)
from kenforma.drawing.binding._occ_canal_analytic import (  # noqa: E402, F401
    _canal_handle_as_analytic,
    _offset_canal_handle_as_analytic,
    _points_are_collinear,
    _circles_as_pipe,
)
from kenforma.drawing.binding._occ_pipe_surface import (  # noqa: E402, F401
    _pipe_attrs,
    _poles_as_pipe,
    offset_pipe_attrs,
    _pipe_from_geom_surface,
    _pipe_handle_as_analytic,
)
from kenforma.drawing.binding._occ_pipe_loft_a import (  # noqa: E402, F401
    _offset_pipe_handle_as_analytic,
    _normalize_loft_section,
    _fit_ellipse_3d,
    _ellipse_from_center_and_tips,
    _ellipses_as_loft,
    _sections_are_coplanar_loft,
    _sections_are_extruded_loft,
    _loft_attrs,
)
from kenforma.drawing.binding._occ_loft_surface import (  # noqa: E402, F401
    _loft_sections_from_attrs,
    _poles_as_loft,
    offset_loft_attrs,
    _loft_from_geom_surface,
    _loft_handle_as_analytic,
    _offset_loft_handle_as_analytic,
)
from kenforma.drawing.binding._occ_geom_adaptor import (  # noqa: E402, F401
    _apply_plane_face_orientation,
    _face_geom_surface,
    _adaptor_stored_surface,
    _adaptor_offset_distance,
    _adaptor_offset_basis,
    _geom_from_maybe_adaptor,
    _peel_trimmed_surface,
    _geom_dynamic_name,
    _handle_alive,
    _downcast_named,
    _downcast_offset_surface,
    _downcast_rectangular_trimmed,
    _offset_equivalent_surface,
    _offset_distance,
    _offset_basis_surface,
)
# Re-export extracted helper families so all occ_attrs.* symbols remain intact.
from kenforma.drawing.binding._occ_elliptic_cone import (  # noqa: E402, F401
    _normalize_elliptic_cone_sections,
    _row_is_point,
    _lines_meet,
    _point_on_line,
    _section_radii,
    _poles_are_elliptic_cone,
    elliptic_cone_attrs,
    offset_elliptic_cone_attrs,
    _elliptic_cone_handle_as_analytic,
    _offset_elliptic_cone_handle_as_analytic,
    _elliptic_cone_leftover_kind,
)
from kenforma.drawing.binding._occ_elliptic_cylinder import (  # noqa: E402, F401
    _normalize_elliptic_cylinder_sections,
    _elliptic_cylinder_row_is_point,
    _elliptic_cylinder_section_radii,
    _poles_are_elliptic_cylinder,
    elliptic_cylinder_attrs,
    offset_elliptic_cylinder_attrs,
    _elliptic_cylinder_handle_as_analytic,
    _offset_elliptic_cylinder_handle_as_analytic,
    _elliptic_cylinder_leftover_kind,
)
from kenforma.drawing.binding._occ_hyperbolic_cylinder import (  # noqa: E402, F401
    _normalize_hyperbolic_cylinder_sections,
    _hyperbolic_cylinder_row_is_point,
    _hyperbolic_cylinder_section_radii,
    _poles_are_hyperbolic_cylinder,
    hyperbolic_cylinder_attrs,
    offset_hyperbolic_cylinder_attrs,
    _hyperbolic_cylinder_handle_as_analytic,
    _offset_hyperbolic_cylinder_handle_as_analytic,
    _hyperbolic_cylinder_leftover_kind,
)
from kenforma.drawing.binding._occ_parabolic_cylinder import (  # noqa: E402, F401
    _normalize_parabolic_cylinder_sections,
    _parabolic_cylinder_row_is_point,
    _parabolic_cylinder_section_radii,
    _poles_are_parabolic_cylinder,
    parabolic_cylinder_attrs,
    offset_parabolic_cylinder_attrs,
    _parabolic_cylinder_handle_as_analytic,
    _offset_parabolic_cylinder_handle_as_analytic,
    _parabolic_cylinder_leftover_kind,
)
from kenforma.drawing.binding._occ_hyperbolic_cone import (  # noqa: E402, F401
    _normalize_hyperbolic_cone_sections,
    _hyperbolic_cone_row_is_point,
    _poles_are_hyperbolic_cone,
    hyperbolic_cone_attrs,
    offset_hyperbolic_cone_attrs,
    _hyperbolic_cone_handle_as_analytic,
    _offset_hyperbolic_cone_handle_as_analytic,
    _hyperbolic_cone_leftover_kind,
)
from kenforma.drawing.binding._occ_parabolic_cone import (  # noqa: E402, F401
    _normalize_parabolic_cone_sections,
    _parabolic_cone_row_is_point,
    _poles_are_parabolic_cone,
    parabolic_cone_attrs,
    offset_parabolic_cone_attrs,
    _parabolic_cone_handle_as_analytic,
    _offset_parabolic_cone_handle_as_analytic,
    _parabolic_cone_leftover_kind,
)
from kenforma.drawing.binding._occ_surface_identity import (  # noqa: E402, F401
    _surface_identity_key,
)
from kenforma.drawing.binding._occ_seam_groups import (  # noqa: E402, F401
    seam_split_groups,
)
