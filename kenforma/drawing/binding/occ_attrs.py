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


def _surface_and_location(occ_face):
    """The un-located surface handle and the location that places it.

    Identity of the surface is ``int(handle.this)`` — the pointer
    ``BRep_Tool`` hands back, not the cylinder's radius or any
    other value. The location is the composed ``TopLoc_Location``
    written by ``BRep_Tool.Surface(face, loc)``. One argument
    ``Surface(face)`` is a new located copy on every call when
    that location is not identity, and its pointer cannot be a
    memo key.
    """
    # Imports stay inside the try. The nest-loop tests install a
    # stand-in OCC that has no TopLoc and a one-argument Surface.
    # A failure here leaves the face uncached; the uncached read
    # still runs.
    try:
        from OCC.Core.BRep import BRep_Tool
        from OCC.Core.TopLoc import TopLoc_Location

        loc = TopLoc_Location()
        surf = BRep_Tool.Surface(occ_face, loc)
    except Exception:
        return None, None
    if surf is None:
        return None, None
    try:
        if surf.IsNull():
            return None, None
    except Exception:
        pass
    try:
        int(surf.this)
    except Exception:
        return None, None
    return surf, loc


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
    if stored is not None:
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

def _revolved_ellipse_attrs(surf, basis, bbox):
    """``revolved_ellipse`` / ``ellipsoid`` from a revolution adaptor.

    An on-axis ellipse (centre on the pull, major or
    minor // the pull) is the Wave 169 ellipsoid leftover.
    An off-axis ellipse stays ``revolved_ellipse``.
    ``Axe`` / ``Axis`` both appear on the wrap; missing either
    (or a basis that is not an ellipse) returns ``None`` so the
    caller can fall through to ``other``.
    """
    elips = basis.Ellipse()
    loc = elips.Location()
    major = elips.XAxis().Direction()
    minor = elips.YAxis().Direction()
    axe = None
    for name in ('Axe', 'Axis'):
        getter = getattr(surf, name, None)
        if not callable(getter):
            continue
        try:
            axe = getter()
        except Exception:
            continue
        if axe is not None:
            break
    if axe is None:
        return None
    try:
        ax_loc = axe.Location()
        ax_dir = axe.Direction()
    except Exception:
        return None
    found = ellipse_revolution_ellipsoid_attrs(
        (loc.X(), loc.Y(), loc.Z()),
        (major.X(), major.Y(), major.Z()),
        (minor.X(), minor.Y(), minor.Z()),
        (ax_loc.X(), ax_loc.Y(), ax_loc.Z()),
        (ax_dir.X(), ax_dir.Y(), ax_dir.Z()),
        elips.MajorRadius(),
        elips.MinorRadius(),
        bbox,
    )
    if found is not None:
        return found
    return {
        'kind':       'revolved_ellipse',
        'center':     (loc.X(), loc.Y(), loc.Z()),
        'axis':       (ax_dir.X(), ax_dir.Y(), ax_dir.Z()),
        'axis_point': (ax_loc.X(), ax_loc.Y(), ax_loc.Z()),
        'major_dir':  (major.X(), major.Y(), major.Z()),
        'major':      elips.MajorRadius(),
        'minor':      elips.MinorRadius(),
        'bbox':       bbox,
    }

def _revolved_hyperbola_attrs(surf, basis, bbox):
    """``revolved_hyperbola`` dict from a SurfaceOfRevolution adaptor.

    ``Axe`` / ``Axis`` both appear on the wrap; missing either
    (or a basis that is not a hyperbola) returns ``None`` so the
    caller can fall through to ``other``.
    """
    hypr = basis.Hyperbola()
    loc = hypr.Location()
    major = hypr.XAxis().Direction()
    axe = None
    for name in ('Axe', 'Axis'):
        getter = getattr(surf, name, None)
        if not callable(getter):
            continue
        try:
            axe = getter()
        except Exception:
            continue
        if axe is not None:
            break
    if axe is None:
        return None
    try:
        ax_loc = axe.Location()
        ax_dir = axe.Direction()
    except Exception:
        return None
    return {
        'kind':       'revolved_hyperbola',
        'center':     (loc.X(), loc.Y(), loc.Z()),
        'axis':       (ax_dir.X(), ax_dir.Y(), ax_dir.Z()),
        'axis_point': (ax_loc.X(), ax_loc.Y(), ax_loc.Z()),
        'major_dir':  (major.X(), major.Y(), major.Z()),
        'major':      hypr.MajorRadius(),
        'minor':      hypr.MinorRadius(),
        'bbox':       bbox,
    }

def _revolved_parabola_attrs(surf, basis, bbox):
    """``revolved_parabola`` / ``paraboloid`` from a revolution adaptor.

    An on-axis parabola (vertex on the pull, symmetry //
    the pull) is the Wave 168 paraboloid leftover.
    An off-axis parabola stays ``revolved_parabola``.
    ``Axe`` / ``Axis`` both appear on the wrap; missing
    either (or a basis that is not a parabola) returns
    ``None`` so the caller can fall through to ``other``.
    """
    parab = basis.Parabola()
    loc = parab.Location()
    major = parab.XAxis().Direction()
    axe = None
    for name in ('Axe', 'Axis'):
        getter = getattr(surf, name, None)
        if not callable(getter):
            continue
        try:
            axe = getter()
        except Exception:
            continue
        if axe is not None:
            break
    if axe is None:
        return None
    try:
        ax_loc = axe.Location()
        ax_dir = axe.Direction()
    except Exception:
        return None
    parab_axis = _parab_symmetry_dir(parab)
    if parab_axis is not None:
        found = parabola_revolution_paraboloid_attrs(
            (loc.X(), loc.Y(), loc.Z()),
            parab_axis,
            (ax_loc.X(), ax_loc.Y(), ax_loc.Z()),
            (ax_dir.X(), ax_dir.Y(), ax_dir.Z()),
            parab.Focal(),
            bbox,
        )
        if found is not None:
            return found
    return {
        'kind':       'revolved_parabola',
        'center':     (loc.X(), loc.Y(), loc.Z()),
        'axis':       (ax_dir.X(), ax_dir.Y(), ax_dir.Z()),
        'axis_point': (ax_loc.X(), ax_loc.Y(), ax_loc.Z()),
        'major_dir':  (major.X(), major.Y(), major.Z()),
        'focal':      parab.Focal(),
        'bbox':       bbox,
    }

#: Pull vs circle-axis must be this close to count as a right cylinder.
_CIRCLE_EXTRUSION_AXIS_TOL: float = 1e-6

def _dir3(vec):
    """Unit 3-vector, or ``None`` when the input is missing / zero."""
    if vec is None:
        return None
    try:
        length = math.sqrt(sum(float(c) * float(c) for c in vec))
    except (TypeError, ValueError):
        return None
    if length == 0.0:
        return None
    return tuple(float(c) / length for c in vec)

def circle_extrusion_cylinder_attrs(center, circle_axis, extrude_dir,
                                    radius, bbox=None):
    """Cylinder attrs when a circle is extruded along its own axis.

    A right circular cylinder. An oblique prism (pull not
    parallel to the circle axis) is not this surface and
    returns ``None`` so the caller can fall through to
    ``other``. Opposite slab planes never take this path.
    Pure so the sandbox can pin the gate without OCC.
    """
    axis = _dir3(circle_axis)
    pull = _dir3(extrude_dir)
    if axis is None or pull is None or center is None or radius is None:
        return None
    try:
        rad = float(radius)
    except (TypeError, ValueError):
        return None
    if rad <= 0.0:
        return None
    if abs(abs(sum(axis[i] * pull[i] for i in range(3))) - 1.0) > (
            _CIRCLE_EXTRUSION_AXIS_TOL):
        return None
    try:
        point = tuple(float(c) for c in center)
    except (TypeError, ValueError):
        return None
    if len(point) != 3:
        return None
    return {
        'kind':   'cylinder',
        'point':  point,
        'axis':   pull,
        'radius': rad,
        'bbox':   bbox,
    }

def other_circle_extrusion_leftover_attrs(center, circle_axis, extrude_dir,
                                          radius, bbox=None):
    """``other`` leftover identity for an oblique circle extrusion.

    Named cylinder already refused (pull not // the circle
    axis). Do **not** invent a kind — Wave 178 stays
    ``other``. Leftover fields (pull, circle, radius) are
    identity so two RectangularTrimmed peels and a fillet
    remnant of ``Housing.extrusion_N`` still match. Offset-0
    is the authored leftover (``Housing.plane_0`` is a
    plane, not this path). Opposite slab planes never take
    this path. Pure so the sandbox can pin the gate
    without OCC.
    """
    axis = _dir3(circle_axis)
    pull = _dir3(extrude_dir)
    if axis is None or pull is None or center is None or radius is None:
        return None
    try:
        rad = float(radius)
        point = tuple(float(c) for c in center)
    except (TypeError, ValueError):
        return None
    if rad <= 0.0 or len(point) != 3:
        return None
    if abs(abs(sum(axis[i] * pull[i] for i in range(3))) - 1.0) <= (
            _CIRCLE_EXTRUSION_AXIS_TOL):
        return None
    out = {
        'kind':        'other',
        'leftover':    'extrusion',
        'center':      point,
        'axis':        pull,
        'circle_axis': axis,
        'radius':      rad,
    }
    if bbox is not None:
        out['bbox'] = bbox
    return out

def _extruded_circle_as_cylinder(surf, basis, bbox):
    """``cylinder`` dict from a SurfaceOfExtrusion of a circle.

    Missing Circle / Direction / Axis wraps return ``None`` so
    the caller can fall through to ``other``.
    """
    try:
        circ = basis.Circle()
        loc = circ.Location()
        axis = circ.Axis().Direction()
        direction = surf.Direction()
        return circle_extrusion_cylinder_attrs(
            (loc.X(), loc.Y(), loc.Z()),
            (axis.X(), axis.Y(), axis.Z()),
            (direction.X(), direction.Y(), direction.Z()),
            circ.Radius(),
            bbox,
        )
    except Exception:
        return None

#: Line vs pull must be this far from parallel to count as a plane.
#: A parallel leftover is a collapsed line, not a surface.
_LINE_EXTRUSION_AXIS_TOL: float = 1e-6

def line_extrusion_plane_attrs(line_point, line_dir, extrude_dir, bbox=None):
    """Plane attrs when a line is extruded along a non-parallel pull.

    A line swept along a direction that is not parallel to the
    line is a plane (normal = line × pull). A parallel pull is
    degenerate — the leftover collapses to the line — and
    returns ``None`` so the caller can fall through to
    ``other``. Opposite slab planes never take this path; they
    are two faces, not one leftover. Pure so the sandbox can
    pin the gate without OCC.
    """
    generatrix = _dir3(line_dir)
    pull = _dir3(extrude_dir)
    if generatrix is None or pull is None or line_point is None:
        return None
    try:
        point = tuple(float(c) for c in line_point)
    except (TypeError, ValueError):
        return None
    if len(point) != 3:
        return None
    align = abs(sum(generatrix[i] * pull[i] for i in range(3)))
    if align >= 1.0 - _LINE_EXTRUSION_AXIS_TOL:
        return None
    normal = _dir3(_cross3(generatrix, pull))
    if normal is None:
        return None
    return {
        'kind':   'plane',
        'point':  point,
        'normal': normal,
        'bbox':   bbox,
    }

def _extruded_line_as_plane(surf, basis, bbox):
    """``plane`` dict from a SurfaceOfExtrusion of a line.

    Missing Line / Direction wraps return ``None`` so the
    caller can fall through to ``other``.
    """
    try:
        lin = basis.Line()
        loc = lin.Location()
        line_dir = lin.Direction()
        direction = surf.Direction()
        return line_extrusion_plane_attrs(
            (loc.X(), loc.Y(), loc.Z()),
            (line_dir.X(), line_dir.Y(), line_dir.Z()),
            (direction.X(), direction.Y(), direction.Z()),
            bbox,
        )
    except Exception:
        return None

def _adaptor_extrusion_as_analytic(surf, bbox):
    """Plane / cylinder / extruded_ellipse / extruded_hyperbola /
    extruded_parabola / extruded_bezier / extruded_bspline
    from an extrusion adaptor.

    Dispatches on the basis curve. Missing wraps or a profile
    this slice does not name return ``None``. A leftover
    bezier that STEP stored as a single-span BSpline is
    still that leftover — do not invent grown poles. A
    multi-span BSpline is the Wave 159 leftover.
    """
    from OCC.Core.GeomAbs import (
        GeomAbs_BezierCurve,
        GeomAbs_BSplineCurve,
        GeomAbs_Circle,
        GeomAbs_Ellipse,
        GeomAbs_Hyperbola,
        GeomAbs_Line,
        GeomAbs_Parabola,
    )

    try:
        basis = surf.BasisCurve()
    except Exception:
        return None
    if basis is None:
        return None
    try:
        kind = basis.GetType()
    except Exception:
        return None
    if kind == GeomAbs_Line:
        return _extruded_line_as_plane(surf, basis, bbox)
    if kind == GeomAbs_Circle:
        found = _extruded_circle_as_cylinder(surf, basis, bbox)
        if found is not None:
            return found
        try:
            circ = basis.Circle()
            loc = circ.Location()
            axis = circ.Axis().Direction()
            direction = surf.Direction()
        except Exception:
            return None
        return other_circle_extrusion_leftover_attrs(
            (loc.X(), loc.Y(), loc.Z()),
            (axis.X(), axis.Y(), axis.Z()),
            (direction.X(), direction.Y(), direction.Z()),
            circ.Radius(),
            bbox)
    if kind == GeomAbs_Ellipse:
        try:
            elips = basis.Ellipse()
            loc = elips.Location()
            major = elips.XAxis().Direction()
            direction = surf.Direction()
        except Exception:
            return None
        return {
            'kind':      'extruded_ellipse',
            'center':    (loc.X(), loc.Y(), loc.Z()),
            'axis':      (direction.X(), direction.Y(), direction.Z()),
            'major_dir': (major.X(), major.Y(), major.Z()),
            'major':     elips.MajorRadius(),
            'minor':     elips.MinorRadius(),
            'bbox':      bbox,
        }
    if kind == GeomAbs_Hyperbola:
        try:
            hypr = basis.Hyperbola()
            loc = hypr.Location()
            major = hypr.XAxis().Direction()
            direction = surf.Direction()
        except Exception:
            return None
        return {
            'kind':      'extruded_hyperbola',
            'center':    (loc.X(), loc.Y(), loc.Z()),
            'axis':      (direction.X(), direction.Y(), direction.Z()),
            'major_dir': (major.X(), major.Y(), major.Z()),
            'major':     hypr.MajorRadius(),
            'minor':     hypr.MinorRadius(),
            'bbox':      bbox,
        }
    if kind == GeomAbs_Parabola:
        try:
            parab = basis.Parabola()
            loc = parab.Location()
            major = parab.XAxis().Direction()
            direction = surf.Direction()
        except Exception:
            return None
        return {
            'kind':      'extruded_parabola',
            'center':    (loc.X(), loc.Y(), loc.Z()),
            'axis':      (direction.X(), direction.Y(), direction.Z()),
            'major_dir': (major.X(), major.Y(), major.Z()),
                    'focal':     parab.Focal(),
                    'bbox':      bbox,
                }
    if kind in (GeomAbs_BezierCurve, GeomAbs_BSplineCurve):
        found = _extruded_bezier_from_adaptor(surf, basis, bbox)
        if found is not None:
            return found
        return _extruded_bspline_from_adaptor(surf, basis, bbox)
    return None

def _trimmed_extrusion_as_analytic(occ_face, surf, bbox):
    """Analytic attrs for a trimmed SurfaceOfExtrusion leftover.

    ``MakeFace(extrusion, umin, umax, vmin, vmax)`` stores a
    ``RectangularTrimmedSurface`` around the leftover. The
    adaptor then reports ``OtherSurface``, not
    ``SurfaceOfExtrusion``, until the trim is peeled. A line
    basis is a plane; a circle along its axis is a cylinder;
    an ellipse stays ``extruded_ellipse``; a hyperbola
    stays ``extruded_hyperbola``;     a parabola stays
    ``extruded_parabola``; a bezier stays
    ``extruded_bezier``; a multi-span bspline
    stays ``extruded_bspline``. Missing wraps or a
    non-extrusion leftover return ``None``.
    """
    from OCC.Core.GeomAbs import GeomAbs_SurfaceOfExtrusion
    from OCC.Core.GeomAdaptor import GeomAdaptor_Surface

    candidates = []
    stored = _face_geom_surface(occ_face)
    if stored is not None:
        candidates.append(stored)
    adaptor_geom = _adaptor_stored_surface(surf)
    if adaptor_geom is not None:
        candidates.append(adaptor_geom)
    for geom in candidates:
        extracted = _geom_extrusion_handle_as_analytic(geom, bbox)
        if extracted is not None:
            return _apply_plane_face_orientation(occ_face, extracted)
        peeled = _peel_trimmed_surface(geom)
        try:
            adapt = GeomAdaptor_Surface(peeled)
            if adapt.GetType() != GeomAbs_SurfaceOfExtrusion:
                continue
        except Exception:
            continue
        extracted = _adaptor_extrusion_as_analytic(adapt, bbox)
        if extracted is not None:
            return _apply_plane_face_orientation(occ_face, extracted)
    return None

def _adaptor_revolution_as_analytic(surf, bbox):
    """Sphere / torus / cylinder / cone / revolved_ellipse /
    revolved_hyperbola / revolved_parabola / revolved_bezier /
    revolved_bspline from a revolution adaptor.

    Dispatches on the basis curve. Missing wraps or a profile
    this slice does not name return ``None``. A leftover
    bezier that STEP stored as a single-span BSpline is
    still this leftover — do not invent grown poles. A
    multi-span BSpline is the Wave 160 leftover.
    """
    from OCC.Core.GeomAbs import (
        GeomAbs_BezierCurve,
        GeomAbs_BSplineCurve,
        GeomAbs_Circle,
        GeomAbs_Ellipse,
        GeomAbs_Hyperbola,
        GeomAbs_Line,
        GeomAbs_Parabola,
    )

    try:
        basis = surf.BasisCurve()
    except Exception:
        return None
    if basis is None:
        return None
    try:
        kind = basis.GetType()
    except Exception:
        return None
    if kind == GeomAbs_Ellipse:
        return _revolved_ellipse_attrs(surf, basis, bbox)
    if kind == GeomAbs_Hyperbola:
        return _revolved_hyperbola_attrs(surf, basis, bbox)
    if kind == GeomAbs_Parabola:
        return _revolved_parabola_attrs(surf, basis, bbox)
    if kind in (GeomAbs_BezierCurve, GeomAbs_BSplineCurve):
        found = _revolved_bezier_from_adaptor(surf, basis, bbox)
        if found is not None:
            return found
        return _revolved_bspline_from_adaptor(surf, basis, bbox)
    if kind == GeomAbs_Circle:
        return _revolved_circle_as_analytic(surf, basis, bbox)
    if kind == GeomAbs_Line:
        return _revolved_line_as_analytic(surf, basis, bbox)
    return None

def _trimmed_revolution_as_analytic(occ_face, surf, bbox):
    """Analytic attrs for a trimmed SurfaceOfRevolution leftover.

    ``MakeFace(revolution, umin, umax, vmin, vmax)`` stores a
    ``RectangularTrimmedSurface`` around the leftover. Wave 140:
    peel that trim and classify the *basis* surface — the face
    adaptor may report ``OtherSurface`` or ``SurfaceOfRevolution``
    with an empty ``Axe`` / ``BasisCurve``. Read
    ``Geom_SurfaceOfRevolution.Axis`` / ``BasisCurve`` off the
    handle. A circle basis is a sphere or torus; a line basis
    is a cylinder or cone; an ellipse stays
    ``revolved_ellipse``; a hyperbola stays
    ``revolved_hyperbola``; a parabola stays
    ``revolved_parabola``; a bezier stays
    ``revolved_bezier``; a multi-span bspline stays
    ``revolved_bspline``. Missing wraps or a non-revolution
    leftover return ``None``. Not a redo of the extruded-line
    peel (#902). An Offset of that leftover is
    :func:`_offset_revolution_handle_as_analytic` (Wave 145).
    """
    from OCC.Core.GeomAbs import GeomAbs_SurfaceOfRevolution
    from OCC.Core.GeomAdaptor import GeomAdaptor_Surface

    candidates = []
    stored = _face_geom_surface(occ_face)
    if stored is not None:
        candidates.append(stored)
    adaptor_geom = _adaptor_stored_surface(surf)
    if adaptor_geom is not None:
        inner = _geom_from_maybe_adaptor(adaptor_geom)
        candidates.append(inner if inner is not None else adaptor_geom)
    for geom in candidates:
        extracted = _geom_revolution_handle_as_analytic(geom, bbox)
        if extracted is not None:
            return _apply_plane_face_orientation(occ_face, extracted)
        # Wave 145: stored leftover may be Offset of this
        # revolution (adaptor still says Revolution).
        extracted = _offset_revolution_handle_as_analytic(geom, bbox)
        if extracted is not None:
            return _apply_plane_face_orientation(occ_face, extracted)
        peeled = _peel_trimmed_surface(geom)
        try:
            adapt = GeomAdaptor_Surface(peeled)
            if adapt.GetType() != GeomAbs_SurfaceOfRevolution:
                continue
        except Exception:
            continue
        extracted = _adaptor_revolution_as_analytic(adapt, bbox)
        if extracted is not None:
            return _apply_plane_face_orientation(occ_face, extracted)
    return None

def _downcast_extrusion_surface(geom):
    """``Geom_SurfaceOfLinearExtrusion`` handle, or ``None``."""
    handle = _downcast_named(
        geom, 'Geom_SurfaceOfLinearExtrusion', 'SurfaceOfLinearExtrusion')
    if handle is not None:
        return handle
    handle = _downcast_named(
        geom, 'Geom_SurfaceOfLinearExtrusion', 'LinearExtrusion')
    if handle is not None:
        return handle
    name = _geom_dynamic_name(geom)
    if name and 'Extrusion' not in name:
        return None
    if name and 'Revolution' in name:
        return None
    # Direction + BasisCurve, no Offset (that is the leftover
    # OffsetSurface) and no Axis / Axe (that is a revolution).
    if (callable(getattr(geom, 'BasisCurve', None))
            and callable(getattr(geom, 'Direction', None))
            and not callable(getattr(geom, 'Offset', None))
            and not callable(getattr(geom, 'Axis', None))
            and not callable(getattr(geom, 'Axe', None))):
        return geom
    return None

def _geom_direction(obj):
    """``(dx, dy, dz)`` from ``Direction()``, or ``None``."""
    getter = getattr(obj, 'Direction', None)
    if not callable(getter):
        return None
    try:
        direction = getter()
    except Exception:
        return None
    if direction is None:
        return None
    try:
        return (
            float(direction.X()),
            float(direction.Y()),
            float(direction.Z()),
        )
    except Exception:
        return None

def _downcast_revolution_surface(geom):
    """``Geom_SurfaceOfRevolution`` handle, or ``None``."""
    handle = _downcast_named(
        geom, 'Geom_SurfaceOfRevolution', 'SurfaceOfRevolution')
    if handle is not None:
        return handle
    name = _geom_dynamic_name(geom)
    if name and 'Revolution' not in name:
        return None
    if (callable(getattr(geom, 'BasisCurve', None))
            and (callable(getattr(geom, 'Axis', None))
                 or callable(getattr(geom, 'Axe', None)))
            and not callable(getattr(geom, 'Offset', None))):
        return geom
    return None

def _geom_ax1(obj):
    """``((x, y, z), (dx, dy, dz))`` from ``Axis`` / ``Axe``, or ``None``."""
    for name in ('Axis', 'Axe'):
        getter = getattr(obj, name, None)
        if not callable(getter):
            continue
        try:
            axe = getter()
        except Exception:
            continue
        if axe is None:
            continue
        try:
            loc = axe.Location()
            direction = axe.Direction()
            return (
                (float(loc.X()), float(loc.Y()), float(loc.Z())),
                (float(direction.X()), float(direction.Y()),
                 float(direction.Z())),
            )
        except Exception:
            continue
    return None

def _peel_trimmed_curve(curve, *, _depth: int = 0):
    """``Geom_TrimmedCurve.BasisCurve`` until not a trim."""
    if curve is None or _depth > 6:
        return curve
    trimmed = _downcast_named(curve, 'Geom_TrimmedCurve', 'TrimmedCurve')
    if trimmed is None:
        return curve
    getter = getattr(trimmed, 'BasisCurve', None)
    if not callable(getter):
        return curve
    try:
        inner = getter()
    except Exception:
        return curve
    if not _handle_alive(inner):
        return curve
    return _peel_trimmed_curve(inner, _depth=_depth + 1)

def _revolution_curve_as_analytic(curve, ax_loc, ax_dir, bbox=None):
    """Sphere / torus / cylinder / cone / revolved_ellipse /
    revolved_hyperbola / revolved_parabola / revolved_bezier /
    revolved_bspline from a revolution basis curve, or ``None``.
    """
    from OCC.Core.GeomAbs import (
        GeomAbs_BezierCurve,
        GeomAbs_BSplineCurve,
        GeomAbs_Circle,
        GeomAbs_Ellipse,
        GeomAbs_Hyperbola,
        GeomAbs_Line,
        GeomAbs_Parabola,
    )
    from OCC.Core.GeomAdaptor import GeomAdaptor_Curve

    curve = _peel_trimmed_curve(curve)
    if not _handle_alive(curve):
        return None
    try:
        cadapt = GeomAdaptor_Curve(curve)
        kind = cadapt.GetType()
    except Exception:
        return None
    if kind == GeomAbs_Line:
        try:
            lin = cadapt.Line()
            loc = lin.Location()
            direction = lin.Direction()
        except Exception:
            return None
        found = line_revolution_analytic_attrs(
            (loc.X(), loc.Y(), loc.Z()),
            (direction.X(), direction.Y(), direction.Z()),
            ax_loc, ax_dir, bbox)
        if found is not None:
            return found
        return line_revolution_hyperboloid_attrs(
            (loc.X(), loc.Y(), loc.Z()),
            (direction.X(), direction.Y(), direction.Z()),
            ax_loc, ax_dir, bbox)
    if kind == GeomAbs_Circle:
        try:
            circ = cadapt.Circle()
            loc = circ.Location()
            circle_axis = circ.Axis().Direction()
            radius = circ.Radius()
        except Exception:
            return None
        found = circle_revolution_analytic_attrs(
            (loc.X(), loc.Y(), loc.Z()),
            (circle_axis.X(), circle_axis.Y(), circle_axis.Z()),
            ax_loc, ax_dir, radius, bbox)
        if found is not None:
            return found
        return other_circle_revolution_leftover_attrs(
            (loc.X(), loc.Y(), loc.Z()),
            (circle_axis.X(), circle_axis.Y(), circle_axis.Z()),
            ax_loc, ax_dir, radius, bbox)
    if kind == GeomAbs_Ellipse:
        try:
            elips = cadapt.Ellipse()
            loc = elips.Location()
            major = elips.XAxis().Direction()
            minor = elips.YAxis().Direction()
        except Exception:
            return None
        found = ellipse_revolution_ellipsoid_attrs(
            (loc.X(), loc.Y(), loc.Z()),
            (major.X(), major.Y(), major.Z()),
            (minor.X(), minor.Y(), minor.Z()),
            ax_loc, ax_dir,
            elips.MajorRadius(),
            elips.MinorRadius(),
            bbox,
        )
        if found is not None:
            return found
        return {
            'kind':       'revolved_ellipse',
            'center':     (loc.X(), loc.Y(), loc.Z()),
            'axis':       ax_dir,
            'axis_point': ax_loc,
            'major_dir':  (major.X(), major.Y(), major.Z()),
            'major':      elips.MajorRadius(),
            'minor':      elips.MinorRadius(),
            'bbox':       bbox,
        }
    if kind == GeomAbs_Hyperbola:
        try:
            hypr = cadapt.Hyperbola()
            loc = hypr.Location()
            major = hypr.XAxis().Direction()
        except Exception:
            return None
        return {
            'kind':       'revolved_hyperbola',
            'center':     (loc.X(), loc.Y(), loc.Z()),
            'axis':       ax_dir,
            'axis_point': ax_loc,
            'major_dir':  (major.X(), major.Y(), major.Z()),
            'major':      hypr.MajorRadius(),
            'minor':      hypr.MinorRadius(),
            'bbox':       bbox,
        }
    if kind == GeomAbs_Parabola:
        try:
            parab = cadapt.Parabola()
            loc = parab.Location()
            major = parab.XAxis().Direction()
        except Exception:
            return None
        parab_axis = _parab_symmetry_dir(parab)
        if parab_axis is not None:
            found = parabola_revolution_paraboloid_attrs(
                (loc.X(), loc.Y(), loc.Z()),
                parab_axis,
                ax_loc, ax_dir, parab.Focal(), bbox)
            if found is not None:
                return found
        return {
            'kind':       'revolved_parabola',
            'center':     (loc.X(), loc.Y(), loc.Z()),
            'axis':       ax_dir,
            'axis_point': ax_loc,
            'major_dir':  (major.X(), major.Y(), major.Z()),
            'focal':      parab.Focal(),
            'bbox':       bbox,
        }
    if kind in (GeomAbs_BezierCurve, GeomAbs_BSplineCurve):
        found = _revolved_bezier_from_curve(curve, ax_loc, ax_dir, bbox)
        if found is not None:
            return found
        return _revolved_bspline_from_curve(curve, ax_loc, ax_dir, bbox)
    return None

def _extrusion_curve_as_analytic(curve, direction, bbox=None):
    """Plane / cylinder / extruded_ellipse / extruded_hyperbola /
    extruded_parabola / extruded_bezier / extruded_bspline
    from an extrusion basis curve, or ``None``.
    """
    from OCC.Core.GeomAbs import (
        GeomAbs_BezierCurve,
        GeomAbs_BSplineCurve,
        GeomAbs_Circle,
        GeomAbs_Ellipse,
        GeomAbs_Hyperbola,
        GeomAbs_Line,
        GeomAbs_Parabola,
    )
    from OCC.Core.GeomAdaptor import GeomAdaptor_Curve

    curve = _peel_trimmed_curve(curve)
    if not _handle_alive(curve):
        return None
    try:
        cadapt = GeomAdaptor_Curve(curve)
        kind = cadapt.GetType()
    except Exception:
        return None
    if kind == GeomAbs_Line:
        try:
            lin = cadapt.Line()
            loc = lin.Location()
            line_dir = lin.Direction()
        except Exception:
            return None
        return line_extrusion_plane_attrs(
            (loc.X(), loc.Y(), loc.Z()),
            (line_dir.X(), line_dir.Y(), line_dir.Z()),
            direction,
            bbox)
    if kind == GeomAbs_Circle:
        try:
            circ = cadapt.Circle()
            loc = circ.Location()
            axis = circ.Axis().Direction()
            radius = circ.Radius()
        except Exception:
            return None
        found = circle_extrusion_cylinder_attrs(
            (loc.X(), loc.Y(), loc.Z()),
            (axis.X(), axis.Y(), axis.Z()),
            direction,
            radius,
            bbox)
        if found is not None:
            return found
        return other_circle_extrusion_leftover_attrs(
            (loc.X(), loc.Y(), loc.Z()),
            (axis.X(), axis.Y(), axis.Z()),
            direction,
            radius,
            bbox)
    if kind == GeomAbs_Ellipse:
        try:
            elips = cadapt.Ellipse()
            loc = elips.Location()
            major = elips.XAxis().Direction()
            pull = _dir3(direction)
        except Exception:
            return None
        if pull is None:
            return None
        return {
            'kind':      'extruded_ellipse',
            'center':    (loc.X(), loc.Y(), loc.Z()),
            'axis':      pull,
            'major_dir': (major.X(), major.Y(), major.Z()),
            'major':     elips.MajorRadius(),
            'minor':     elips.MinorRadius(),
            'bbox':      bbox,
        }
    if kind == GeomAbs_Hyperbola:
        try:
            hypr = cadapt.Hyperbola()
            loc = hypr.Location()
            major = hypr.XAxis().Direction()
            pull = _dir3(direction)
        except Exception:
            return None
        if pull is None:
            return None
        return {
            'kind':      'extruded_hyperbola',
            'center':    (loc.X(), loc.Y(), loc.Z()),
            'axis':      pull,
            'major_dir': (major.X(), major.Y(), major.Z()),
            'major':     hypr.MajorRadius(),
            'minor':     hypr.MinorRadius(),
            'bbox':      bbox,
        }
    if kind == GeomAbs_Parabola:
        try:
            parab = cadapt.Parabola()
            loc = parab.Location()
            major = parab.XAxis().Direction()
            pull = _dir3(direction)
        except Exception:
            return None
        if pull is None:
            return None
        return {
            'kind':      'extruded_parabola',
            'center':    (loc.X(), loc.Y(), loc.Z()),
            'axis':      pull,
            'major_dir': (major.X(), major.Y(), major.Z()),
            'focal':     parab.Focal(),
            'bbox':      bbox,
        }
    if kind in (GeomAbs_BezierCurve, GeomAbs_BSplineCurve):
        found = _extruded_bezier_from_curve(curve, direction, bbox)
        if found is not None:
            return found
        return _extruded_bspline_from_curve(curve, direction, bbox)
    return None

def _extruded_bezier_from_adaptor(surf, basis, bbox=None):
    """``extruded_bezier`` dict from an extrusion adaptor + bezier basis."""
    try:
        direction = surf.Direction()
    except Exception:
        return None
    return _extruded_bezier_from_curve(basis, direction, bbox)

def _bezier_curve_identity(curve):
    """``(poles, weights, degree)`` from a leftover bezier, or ``None``.

    Wave 157 laptop ``4fe45923``: STEP of a leftover bezier
    commonly stores a single-span BSpline of the **same**
    poles. That is this leftover, not a grown bezier. A
    multi-span BSpline is not this leftover and stays
    ``other``.
    """
    from OCC.Core.GeomAbs import GeomAbs_BezierCurve, GeomAbs_BSplineCurve
    from OCC.Core.GeomAdaptor import GeomAdaptor_Curve

    curve = _peel_trimmed_curve(curve)
    if curve is None:
        return None
    handle = None
    try:
        if callable(getattr(curve, 'NbPoles', None)) and (
                'Bezier' in type(curve).__name__
                or 'BSpline' in type(curve).__name__):
            handle = curve
    except Exception:
        handle = None
    if handle is None:
        for getter_name in ('Bezier', 'BSpline'):
            try:
                getter = getattr(curve, getter_name, None)
                if callable(getter):
                    candidate = getter()
                    if candidate is not None:
                        handle = candidate
                        break
            except Exception:
                continue
    if handle is None:
        try:
            cadapt = GeomAdaptor_Curve(curve)
            kind = cadapt.GetType()
        except Exception:
            return None
        if kind == GeomAbs_BezierCurve:
            getter = getattr(cadapt, 'Bezier', None)
        elif kind == GeomAbs_BSplineCurve:
            getter = getattr(cadapt, 'BSpline', None)
        else:
            return None
        if not callable(getter):
            return None
        try:
            handle = getter()
        except Exception:
            return None
    if handle is None:
        return None
    try:
        n = int(handle.NbPoles())
        degree = int(handle.Degree())
    except Exception:
        return None
    if n < 2 or degree < 1:
        return None
    # A leftover bezier that STEP stored as BSpline is
    # single-span: poles == degree + 1. Extra knots grow
    # the pole count — that is not this leftover.
    name = type(handle).__name__
    if 'BSpline' in name and n != degree + 1:
        return None
    poles = []
    weights = []
    for i in range(1, n + 1):
        try:
            pnt = handle.Pole(i)
            poles.append((float(pnt.X()), float(pnt.Y()), float(pnt.Z())))
        except Exception:
            return None
        try:
            weights.append(float(handle.Weight(i)))
        except Exception:
            weights.append(1.0)
    return tuple(poles), tuple(weights), degree

def _extruded_bezier_from_curve(curve, direction, bbox=None):
    """``extruded_bezier`` from an extrusion basis curve, or ``None``."""
    found = _bezier_curve_identity(curve)
    if found is None:
        return None
    poles, weights, degree = found
    pull = _dir3(direction)
    if pull is None:
        return None
    return _extruded_bezier_attrs(poles, weights, degree, pull, bbox)

def _extruded_bezier_attrs(poles, weights, degree, axis, bbox=None):
    """Identity dict for an extruded-bezier leftover, or ``None``.

    Pure once poles / weights / degree / axis are in hand so
    the sandbox can pin the gate without OCC. Do **not**
    invent grown poles. ``center`` is the first pole
    (station analog). ``major_dir`` is first→last in the
    profile plane. ``span`` is the max planar distance from
    the first pole — the collapse size for an inward offset.
    """
    parsed = _parse_bezier_poles(poles)
    wts = _parse_bezier_weights(weights, len(parsed) if parsed else 0)
    pull = _dir3(axis)
    try:
        deg = int(degree)
    except (TypeError, ValueError):
        return None
    if parsed is None or wts is None or pull is None or deg < 1:
        return None
    if len(parsed) < 2 or len(parsed) != len(wts):
        return None
    center = parsed[0]
    chord = tuple(parsed[-1][i] - center[i] for i in range(3))
    along = sum(chord[i] * pull[i] for i in range(3))
    planar = tuple(chord[i] - along * pull[i] for i in range(3))
    major_dir = _dir3(planar)
    if major_dir is None and len(parsed) > 2:
        nxt = tuple(parsed[1][i] - center[i] for i in range(3))
        along = sum(nxt[i] * pull[i] for i in range(3))
        planar = tuple(nxt[i] - along * pull[i] for i in range(3))
        major_dir = _dir3(planar)
    if major_dir is None:
        return None
    span = 0.0
    for pole in parsed:
        delta = tuple(pole[i] - center[i] for i in range(3))
        along = sum(delta[i] * pull[i] for i in range(3))
        perp2 = sum((delta[i] - along * pull[i]) ** 2 for i in range(3))
        if perp2 > span * span:
            span = math.sqrt(perp2)
    if span <= 0.0:
        return None
    out = {
        'kind':      'extruded_bezier',
        'center':    center,
        'axis':      pull,
        'major_dir': major_dir,
        'poles':     parsed,
        'weights':   wts,
        'degree':    deg,
        'span':      span,
    }
    if bbox is not None:
        out['bbox'] = bbox
    return out

def _revolved_bezier_from_adaptor(surf, basis, bbox=None):
    """``revolved_bezier`` dict from a revolution adaptor + bezier basis."""
    axe = None
    for name in ('Axe', 'Axis'):
        getter = getattr(surf, name, None)
        if not callable(getter):
            continue
        try:
            axe = getter()
        except Exception:
            continue
        if axe is not None:
            break
    if axe is None:
        return None
    try:
        ax_loc = axe.Location()
        ax_dir = axe.Direction()
    except Exception:
        return None
    return _revolved_bezier_from_curve(
        basis,
        (ax_loc.X(), ax_loc.Y(), ax_loc.Z()),
        (ax_dir.X(), ax_dir.Y(), ax_dir.Z()),
        bbox,
    )

def _revolved_bezier_from_curve(curve, ax_loc, ax_dir, bbox=None):
    """``revolved_bezier`` from a revolution basis curve, or ``None``."""
    found = _bezier_curve_identity(curve)
    if found is None:
        return None
    poles, weights, degree = found
    return _revolved_bezier_attrs(
        poles, weights, degree, ax_dir, ax_loc, bbox)

def _revolved_bezier_attrs(poles, weights, degree, axis, axis_point,
                           bbox=None):
    """Identity dict for a revolved-bezier leftover, or ``None``.

    Pure once poles / weights / degree / axis are in hand so
    the sandbox can pin the gate without OCC. Do **not**
    invent grown poles. ``center`` is the first pole
    (station analog). ``major_dir`` is first→last in the
    meridian (perp to the pull). ``span`` is the max
    planar distance from the first pole — the collapse
    size for an inward offset. STEP may store the leftover
    bezier as a single-span BSpline of the same poles
    (Wave 157 laptop ``4fe45923``); that is this leftover.
    """
    parsed = _parse_bezier_poles(poles)
    wts = _parse_bezier_weights(weights, len(parsed) if parsed else 0)
    pull = _dir3(axis)
    try:
        origin = tuple(float(c) for c in axis_point)
    except (TypeError, ValueError):
        origin = None
    try:
        deg = int(degree)
    except (TypeError, ValueError):
        return None
    if parsed is None or wts is None or pull is None or origin is None:
        return None
    if deg < 1 or len(origin) != 3:
        return None
    if len(parsed) < 2 or len(parsed) != len(wts):
        return None
    center = parsed[0]
    chord = tuple(parsed[-1][i] - center[i] for i in range(3))
    along = sum(chord[i] * pull[i] for i in range(3))
    planar = tuple(chord[i] - along * pull[i] for i in range(3))
    major_dir = _dir3(planar)
    if major_dir is None and len(parsed) > 2:
        nxt = tuple(parsed[1][i] - center[i] for i in range(3))
        along = sum(nxt[i] * pull[i] for i in range(3))
        planar = tuple(nxt[i] - along * pull[i] for i in range(3))
        major_dir = _dir3(planar)
    if major_dir is None:
        radial = tuple(center[i] - origin[i] for i in range(3))
        along = sum(radial[i] * pull[i] for i in range(3))
        planar = tuple(radial[i] - along * pull[i] for i in range(3))
        major_dir = _dir3(planar)
    if major_dir is None:
        return None
    span = 0.0
    for pole in parsed:
        delta = tuple(pole[i] - center[i] for i in range(3))
        along = sum(delta[i] * pull[i] for i in range(3))
        perp2 = sum((delta[i] - along * pull[i]) ** 2 for i in range(3))
        if perp2 > span * span:
            span = math.sqrt(perp2)
    if span <= 0.0:
        return None
    out = {
        'kind':       'revolved_bezier',
        'center':     center,
        'axis':       pull,
        'axis_point': origin,
        'major_dir':  major_dir,
        'poles':      parsed,
        'weights':    wts,
        'degree':     deg,
        'span':       span,
    }
    if bbox is not None:
        out['bbox'] = bbox
    return out

def _parse_bezier_poles(poles):
    """Tuple of XYZ poles, or ``None``."""
    if poles is None:
        return None
    try:
        out = []
        for pole in poles:
            pt = tuple(float(c) for c in pole)
            if len(pt) != 3:
                return None
            out.append(pt)
    except (TypeError, ValueError):
        return None
    if len(out) < 2:
        return None
    return tuple(out)

def _parse_bezier_weights(weights, n):
    """Tuple of ``n`` weights (default 1), or ``None``."""
    if n < 2:
        return None
    if weights is None:
        return tuple(1.0 for _ in range(n))
    try:
        out = tuple(float(w) for w in weights)
    except (TypeError, ValueError):
        return None
    if len(out) != n:
        return None
    if any(w <= 0.0 for w in out):
        return None
    return out

def _parse_bspline_knots(knots):
    """Tuple of strictly non-decreasing knots, or ``None``."""
    if knots is None:
        return None
    try:
        out = tuple(float(k) for k in knots)
    except (TypeError, ValueError):
        return None
    if len(out) < 2:
        return None
    if any(out[i] < out[i - 1] for i in range(1, len(out))):
        return None
    return out

def _parse_bspline_mults(mults, n_knots):
    """Tuple of ``n_knots`` positive multiplicities, or ``None``."""
    if n_knots < 2:
        return None
    if mults is None:
        return None
    try:
        out = tuple(int(m) for m in mults)
    except (TypeError, ValueError):
        return None
    if len(out) != n_knots:
        return None
    if any(m < 1 for m in out):
        return None
    return out

def _bspline_curve_identity(curve):
    """``(poles, weights, degree, knots, mults)`` from a leftover bspline.

    Wave 159: a multi-span BSpline leftover. A leftover
    bezier that STEP stored as a single-span BSpline of
    the same poles (``n == degree + 1``) is the Wave
    157 / 158 leftover — leave it on that path. Extra
    knots grow the pole count — that is this leftover.
    Do not invent grown poles / knots.
    """
    from OCC.Core.GeomAbs import GeomAbs_BSplineCurve
    from OCC.Core.GeomAdaptor import GeomAdaptor_Curve

    curve = _peel_trimmed_curve(curve)
    if curve is None:
        return None
    handle = None
    try:
        if (callable(getattr(curve, 'NbPoles', None))
                and 'BSpline' in type(curve).__name__):
            handle = curve
    except Exception:
        handle = None
    if handle is None:
        try:
            getter = getattr(curve, 'BSpline', None)
            if callable(getter):
                candidate = getter()
                if candidate is not None and 'BSpline' in type(
                        candidate).__name__:
                    handle = candidate
        except Exception:
            handle = None
    if handle is None:
        try:
            cadapt = GeomAdaptor_Curve(curve)
            kind = cadapt.GetType()
        except Exception:
            return None
        if kind != GeomAbs_BSplineCurve:
            return None
        getter = getattr(cadapt, 'BSpline', None)
        if not callable(getter):
            return None
        try:
            handle = getter()
        except Exception:
            return None
    if handle is None or 'BSpline' not in type(handle).__name__:
        return None
    try:
        n = int(handle.NbPoles())
        degree = int(handle.Degree())
        nk = int(handle.NbKnots())
    except Exception:
        return None
    if n < 3 or degree < 1 or nk < 2:
        return None
    # Single-span: poles == degree + 1. That is the
    # Wave 157 / 158 bezier leftover, not this slice.
    if n == degree + 1:
        return None
    poles = []
    weights = []
    for i in range(1, n + 1):
        try:
            pnt = handle.Pole(i)
            poles.append((float(pnt.X()), float(pnt.Y()), float(pnt.Z())))
        except Exception:
            return None
        try:
            weights.append(float(handle.Weight(i)))
        except Exception:
            weights.append(1.0)
    knots = []
    mults = []
    for i in range(1, nk + 1):
        try:
            knots.append(float(handle.Knot(i)))
            mults.append(int(handle.Multiplicity(i)))
        except Exception:
            return None
    parsed_knots = _parse_bspline_knots(knots)
    parsed_mults = _parse_bspline_mults(mults, len(knots))
    if parsed_knots is None or parsed_mults is None:
        return None
    return (tuple(poles), tuple(weights), degree,
            parsed_knots, parsed_mults)

def _extruded_bspline_from_adaptor(surf, basis, bbox=None):
    """``extruded_bspline`` dict from an extrusion adaptor + bspline basis."""
    try:
        direction = surf.Direction()
    except Exception:
        return None
    return _extruded_bspline_from_curve(basis, direction, bbox)

def _extruded_bspline_from_curve(curve, direction, bbox=None):
    """``extruded_bspline`` from an extrusion basis curve, or ``None``."""
    found = _bspline_curve_identity(curve)
    if found is None:
        return None
    poles, weights, degree, knots, mults = found
    pull = _dir3(direction)
    if pull is None:
        return None
    return _extruded_bspline_attrs(
        poles, weights, degree, knots, mults, pull, bbox)

def _extruded_bspline_attrs(poles, weights, degree, knots, mults,
                            axis, bbox=None):
    """Identity dict for an extruded-bspline leftover, or ``None``.

    Pure once poles / weights / degree / knots / axis are
    in hand so the sandbox can pin the gate without OCC.
    Do **not** invent grown poles / knots. A single-span
    BSpline (``n == degree + 1``) is the Wave 157 bezier
    leftover — refuse it here. ``center`` is the first
    pole. ``major_dir`` is first→last in the profile
    plane. ``span`` is the max planar distance from the
    first pole — the collapse size for an inward offset.
    """
    parsed = _parse_bezier_poles(poles)
    wts = _parse_bezier_weights(weights, len(parsed) if parsed else 0)
    pull = _dir3(axis)
    knot_vals = _parse_bspline_knots(knots)
    try:
        deg = int(degree)
    except (TypeError, ValueError):
        return None
    if parsed is None or wts is None or pull is None or deg < 1:
        return None
    if knot_vals is None:
        return None
    mvals = _parse_bspline_mults(mults, len(knot_vals))
    if mvals is None:
        return None
    if len(parsed) < 3 or len(parsed) != len(wts):
        return None
    if len(parsed) == deg + 1:
        return None
    if sum(mvals) != len(parsed) + deg + 1:
        return None
    center = parsed[0]
    chord = tuple(parsed[-1][i] - center[i] for i in range(3))
    along = sum(chord[i] * pull[i] for i in range(3))
    planar = tuple(chord[i] - along * pull[i] for i in range(3))
    major_dir = _dir3(planar)
    if major_dir is None and len(parsed) > 2:
        nxt = tuple(parsed[1][i] - center[i] for i in range(3))
        along = sum(nxt[i] * pull[i] for i in range(3))
        planar = tuple(nxt[i] - along * pull[i] for i in range(3))
        major_dir = _dir3(planar)
    if major_dir is None:
        return None
    span = 0.0
    for pole in parsed:
        delta = tuple(pole[i] - center[i] for i in range(3))
        along = sum(delta[i] * pull[i] for i in range(3))
        perp2 = sum((delta[i] - along * pull[i]) ** 2 for i in range(3))
        if perp2 > span * span:
            span = math.sqrt(perp2)
    if span <= 0.0:
        return None
    out = {
        'kind':           'extruded_bspline',
        'center':         center,
        'axis':           pull,
        'major_dir':      major_dir,
        'poles':          parsed,
        'weights':        wts,
        'degree':         deg,
        'knots':          knot_vals,
        'multiplicities': mvals,
        'span':           span,
    }
    if bbox is not None:
        out['bbox'] = bbox
    return out

def _revolved_bspline_from_adaptor(surf, basis, bbox=None):
    """``revolved_bspline`` dict from a revolution adaptor + bspline basis."""
    axe = None
    for name in ('Axe', 'Axis'):
        getter = getattr(surf, name, None)
        if not callable(getter):
            continue
        try:
            axe = getter()
        except Exception:
            continue
        if axe is not None:
            break
    if axe is None:
        return None
    try:
        ax_loc = axe.Location()
        ax_dir = axe.Direction()
    except Exception:
        return None
    return _revolved_bspline_from_curve(
        basis,
        (ax_loc.X(), ax_loc.Y(), ax_loc.Z()),
        (ax_dir.X(), ax_dir.Y(), ax_dir.Z()),
        bbox,
    )

def _revolved_bspline_from_curve(curve, ax_loc, ax_dir, bbox=None):
    """``revolved_bspline`` from a revolution basis curve, or ``None``."""
    found = _bspline_curve_identity(curve)
    if found is None:
        return None
    poles, weights, degree, knots, mults = found
    return _revolved_bspline_attrs(
        poles, weights, degree, knots, mults, ax_dir, ax_loc, bbox)

def _revolved_bspline_attrs(poles, weights, degree, knots, mults,
                            axis, axis_point, bbox=None):
    """Identity dict for a revolved-bspline leftover, or ``None``.

    Pure once poles / weights / degree / knots / axis are
    in hand so the sandbox can pin the gate without OCC.
    Do **not** invent grown poles / knots. A single-span
    BSpline (``n == degree + 1``) is the Wave 157 / 158
    bezier leftover — refuse it here. ``center`` is the
    first pole. ``major_dir`` is first→last in the
    meridian (perp to the pull). ``span`` is the max
    planar distance from the first pole — the collapse
    size for an inward offset.
    """
    parsed = _parse_bezier_poles(poles)
    wts = _parse_bezier_weights(weights, len(parsed) if parsed else 0)
    pull = _dir3(axis)
    knot_vals = _parse_bspline_knots(knots)
    try:
        origin = tuple(float(c) for c in axis_point)
    except (TypeError, ValueError):
        origin = None
    try:
        deg = int(degree)
    except (TypeError, ValueError):
        return None
    if parsed is None or wts is None or pull is None or origin is None:
        return None
    if deg < 1 or len(origin) != 3:
        return None
    if knot_vals is None:
        return None
    mvals = _parse_bspline_mults(mults, len(knot_vals))
    if mvals is None:
        return None
    if len(parsed) < 3 or len(parsed) != len(wts):
        return None
    if len(parsed) == deg + 1:
        return None
    if sum(mvals) != len(parsed) + deg + 1:
        return None
    center = parsed[0]
    chord = tuple(parsed[-1][i] - center[i] for i in range(3))
    along = sum(chord[i] * pull[i] for i in range(3))
    planar = tuple(chord[i] - along * pull[i] for i in range(3))
    major_dir = _dir3(planar)
    if major_dir is None and len(parsed) > 2:
        nxt = tuple(parsed[1][i] - center[i] for i in range(3))
        along = sum(nxt[i] * pull[i] for i in range(3))
        planar = tuple(nxt[i] - along * pull[i] for i in range(3))
        major_dir = _dir3(planar)
    if major_dir is None:
        radial = tuple(center[i] - origin[i] for i in range(3))
        along = sum(radial[i] * pull[i] for i in range(3))
        planar = tuple(radial[i] - along * pull[i] for i in range(3))
        major_dir = _dir3(planar)
    if major_dir is None:
        return None
    span = 0.0
    for pole in parsed:
        delta = tuple(pole[i] - center[i] for i in range(3))
        along = sum(delta[i] * pull[i] for i in range(3))
        perp2 = sum((delta[i] - along * pull[i]) ** 2 for i in range(3))
        if perp2 > span * span:
            span = math.sqrt(perp2)
    if span <= 0.0:
        return None
    out = {
        'kind':           'revolved_bspline',
        'center':         center,
        'axis':           pull,
        'axis_point':     origin,
        'major_dir':      major_dir,
        'poles':          parsed,
        'weights':        wts,
        'degree':         deg,
        'knots':          knot_vals,
        'multiplicities': mvals,
        'span':           span,
    }
    if bbox is not None:
        out['bbox'] = bbox
    return out

def _geom_extrusion_handle_as_analytic(geom, bbox=None):
    """Analytic attrs from a stored / peeled extrusion leftover.

    Wave 144: unwrap ``RectangularTrimmedSurface`` and read the
    ``Geom_SurfaceOfLinearExtrusion`` handle (``Direction`` +
    ``BasisCurve``) before trusting a face-adaptor
    classification. An ``OffsetSurface`` of that leftover is
    classified by :func:`_geom_surface_analytic_attrs` (basis
    first, then the offset). An ``OffsetCurve`` of an
    ellipse leftover (Wave 151 fillet-safe ``MakePrism``)
    reports ``extruded_ellipse`` plus the leftover offset.
    Missing wraps return ``None``.
    Not a redo of the adaptor extrusion path (#902) or the
    revolution handle (#906).
    """
    if geom is None:
        return None
    peeled = _peel_trimmed_surface(geom)
    ext = _downcast_extrusion_surface(peeled)
    if ext is None:
        return None
    direction = _geom_direction(ext)
    if direction is None:
        return None
    getter = getattr(ext, 'BasisCurve', None)
    if not callable(getter):
        return None
    try:
        curve = getter()
    except Exception:
        return None
    if not _handle_alive(curve):
        return None
    found = _extrusion_curve_as_analytic(curve, direction, bbox)
    if found is not None:
        return found
    # Wave 151: Extrusion of OffsetCurve of an ellipse
    # (fillet-safe MakePrism leftover). Line / circle
    # OffsetCurve leftovers stay on the #915 / #947 path.
    found = _offset_curve_ellipse_extrusion_attrs(curve, direction, bbox)
    if found is not None:
        return found
    # Wave 153: Extrusion of OffsetCurve of a hyperbola
    # (fillet-safe MakePrism leftover). Ellipse OffsetCurve
    # leftovers stay on the #962 path.
    found = _offset_curve_hyperbola_extrusion_attrs(curve, direction, bbox)
    if found is not None:
        return found
    # Wave 155: Extrusion of OffsetCurve of a parabola
    # (fillet-safe MakePrism leftover). Hyperbola OffsetCurve
    # leftovers stay on the #974 path.
    found = _offset_curve_parabola_extrusion_attrs(curve, direction, bbox)
    if found is not None:
        return found
    # Wave 157: Extrusion of OffsetCurve of a bezier
    # (fillet-safe MakePrism leftover). Parabola OffsetCurve
    # leftovers stay on the #987 path.
    found = _offset_curve_bezier_extrusion_attrs(curve, direction, bbox)
    if found is not None:
        return found
    # Wave 159: Extrusion of OffsetCurve of a multi-span
    # bspline (fillet-safe MakePrism leftover). A
    # single-span BSpline of the same poles is the
    # Wave 157 bezier leftover — leave it on that path.
    return _offset_curve_bspline_extrusion_attrs(curve, direction, bbox)

def _geom_revolution_handle_as_analytic(geom, bbox=None):
    """Analytic attrs from a stored / peeled revolution leftover.

    Wave 140: unwrap ``RectangularTrimmedSurface`` and read the
    ``Geom_SurfaceOfRevolution`` handle (``Axis`` +
    ``BasisCurve``) before trusting a face-adaptor
    classification.     An ``OffsetCurve`` of an ellipse leftover
    (Wave 152 fillet-safe ``MakeRevol``) reports
    ``revolved_ellipse`` plus the leftover offset.
    An ``OffsetCurve`` of a hyperbola leftover
    (Wave 154 fillet-safe ``MakeRevol``) reports
    ``revolved_hyperbola`` plus the leftover offset.
    An ``OffsetCurve`` of a parabola leftover
    (Wave 156 fillet-safe ``MakeRevol``) reports
    ``revolved_parabola`` plus the leftover offset.
    An ``OffsetCurve`` of a bezier leftover
    (Wave 158 fillet-safe ``MakeRevol``) reports
    ``revolved_bezier`` plus the leftover offset.
    An ``OffsetCurve`` of a multi-span bspline leftover
    (Wave 160 fillet-safe ``MakeRevol``) reports
    ``revolved_bspline`` plus the leftover offset.
    Missing wraps return ``None``.
    """
    if geom is None:
        return None
    peeled = _peel_trimmed_surface(geom)
    rev = _downcast_revolution_surface(peeled)
    if rev is None:
        return None
    axe = _geom_ax1(rev)
    if axe is None:
        return None
    ax_loc, ax_dir = axe
    getter = getattr(rev, 'BasisCurve', None)
    if not callable(getter):
        return None
    try:
        curve = getter()
    except Exception:
        return None
    if not _handle_alive(curve):
        return None
    found = _revolution_curve_as_analytic(curve, ax_loc, ax_dir, bbox)
    if found is not None:
        return found
    # Wave 152: Revolution of OffsetCurve of an ellipse
    # (fillet-safe MakeRevol leftover). Circle / line
    # OffsetCurve leftovers stay on the #922 / #931 /
    # #938 / #944 path.
    found = _offset_curve_ellipse_revolution_attrs(curve, ax_loc, ax_dir, bbox)
    if found is not None:
        return found
    # Wave 154: Revolution of OffsetCurve of a hyperbola
    # (fillet-safe MakeRevol leftover). Ellipse OffsetCurve
    # leftovers stay on the #967 path.
    found = _offset_curve_hyperbola_revolution_attrs(curve, ax_loc, ax_dir, bbox)
    if found is not None:
        return found
    # Wave 156: Revolution of OffsetCurve of a parabola
    # (fillet-safe MakeRevol leftover). Hyperbola OffsetCurve
    # leftovers stay on the #978 path.
    found = _offset_curve_parabola_revolution_attrs(curve, ax_loc, ax_dir, bbox)
    if found is not None:
        return found
    # Wave 158: Revolution of OffsetCurve of a bezier
    # (fillet-safe MakeRevol leftover). Parabola OffsetCurve
    # leftovers stay on the #993 path.
    found = _offset_curve_bezier_revolution_attrs(curve, ax_loc, ax_dir, bbox)
    if found is not None:
        return found
    # Wave 160: Revolution of OffsetCurve of a multi-span
    # bspline (fillet-safe MakeRevol leftover). A
    # single-span BSpline of the same poles is the
    # Wave 157 / 158 bezier leftover — leave it on
    # that path.
    return _offset_curve_bspline_revolution_attrs(curve, ax_loc, ax_dir, bbox)

def _offset_revolution_handle_as_analytic(geom, bbox=None):
    """Analytic attrs from Offset of a SurfaceOfRevolution leftover.

    Wave 145: unwrap ``RectangularTrimmedSurface`` and read the
    ``Geom_OffsetSurface`` handle. Classify the revolution
    basis (circle → sphere / torus, line → cylinder / cone)
    before trusting a face-adaptor type — MakeFace of
    Offset(Revolution) may report Revolution / Offset /
    OtherSurface with an empty Axe. Then apply the offset.
    A revolved-ellipse basis stays ``other`` here —
    Wave 152 (:func:`_offset_revolved_ellipse_handle_as_analytic`)
    keeps the leftover offset without inventing grown
    major / minor. Missing wraps, or a basis that is already a canonic
    OffsetSurface leftover (#896 / #913), return ``None``
    so those paths stay first-class. Offset of a torus
    leftover that this returns as ``torus`` is Wave 146
    (:func:`_offset_torus_handle_as_analytic`). A leftover
    that this returns as ``sphere`` is Wave 147
    (:func:`_offset_sphere_handle_as_analytic`). A leftover
    that this returns as ``cone`` is Wave 148
    (:func:`_offset_cone_handle_as_analytic`). Not a redo
    of Offset of extrusion (#915), OffsetCone (#913),
    trimmed revolution (#906), extruded-line (#902), or
    the five canonic analytics (#896).
    """
    if geom is None:
        return None
    peeled = _peel_trimmed_surface(geom)
    offset_h = _downcast_offset_surface(peeled)
    if offset_h is None:
        return None
    basis = _offset_basis_surface(offset_h)
    if basis is None:
        return None
    # Require a revolution leftover. A canonic plane /
    # cylinder / cone / sphere / torus basis is Wave 140 /
    # 143 and must not take this path.
    basis_attrs = _geom_revolution_handle_as_analytic(basis)
    if basis_attrs is None:
        return None
    kind = basis_attrs.get('kind')
    if kind in ('revolved_ellipse', 'revolved_hyperbola',
                'revolved_parabola', 'revolved_bezier',
                'revolved_bspline', 'hyperboloid', 'paraboloid',
                'ellipsoid'):
        return None
    if kind not in _OFFSET_ANALYTIC_KINDS:
        return None
    delta = _offset_distance(offset_h)
    if delta is None:
        return None
    return offset_analytic_attrs(basis_attrs, delta, bbox)

def _offset_torus_handle_as_analytic(geom, bbox=None):
    """Analytic attrs from Offset of a torus leftover, or ``None``.

    Wave 146: unwrap ``RectangularTrimmedSurface`` and read the
    ``Geom_OffsetSurface``. A generating circle offset from the
    axis (``SurfaceOfRevolution`` leftover) is already a torus
    via :func:`_offset_revolution_handle_as_analytic`. A canonic
    torus basis whose ``Surface()`` is a BSpline (vendor STEP)
    classifies the basis and grows the minor radius. Major
    stays — the tube centreline does not move. A sphere /
    cylinder / cone / plane leftover returns ``None`` so those
    paths stay first-class. A revolved-ellipse stays ``other``.
    An Offset of a canonic torus whose ``Surface()`` is already
    the grown torus still returns those attrs — identity binds,
    but the leftover wrap is not fillet-safe (Wave 146 laptop
    ``9a813254``: ``MakeFillet.Add`` segfaulted on the
    Offset(BSpline) rims). Canonicalize swaps that leftover
    for a fresh ``MakeTorus``. A sphere leftover still
    returns ``None`` so Wave 147
    (:func:`_offset_sphere_handle_as_analytic`) stays
    first-class. A cylinder / cone / plane leftover still
    returns ``None``. Not a redo of OffsetRevolution
    (#922), OffsetExtrusion (#915), OffsetCone (#913),
    trimmed revolution (#906), or the five canonic
    analytics (#896).
    """
    if geom is None:
        return None
    found = _offset_revolution_handle_as_analytic(geom, bbox)
    if found is not None and found.get('kind') == 'torus':
        return found
    peeled = _peel_trimmed_surface(geom)
    offset_h = _downcast_offset_surface(peeled)
    if offset_h is None:
        return None
    equivalent = _offset_equivalent_surface(offset_h)
    if equivalent is not None:
        equiv_attrs = _geom_surface_analytic_attrs(equivalent)
        if equiv_attrs is not None and equiv_attrs.get('kind') == 'torus':
            # Still an Offset wrap. Surface() being the grown
            # torus is enough to bind Housing.offset_N, not
            # enough to hand the rims to MakeFillet.
            out = dict(equiv_attrs)
            if bbox is not None:
                out['bbox'] = bbox
            return out
    basis = _offset_basis_surface(offset_h)
    if basis is None:
        return None
    if _downcast_offset_surface(_peel_trimmed_surface(basis)) is not None:
        # Nested wraps belong to the peel loop. Do not
        # apex-slide or grow them one delta at a time.
        return None
    basis_attrs = _geom_surface_analytic_attrs(basis)
    if basis_attrs is None or basis_attrs.get('kind') != 'torus':
        return None
    delta = _offset_distance(offset_h)
    if delta is None:
        return None
    return offset_analytic_attrs(basis_attrs, delta, bbox)

def _offset_sphere_handle_as_analytic(geom, bbox=None):
    """Analytic attrs from Offset of a sphere leftover, or ``None``.

    Wave 147: unwrap ``RectangularTrimmedSurface`` and read the
    ``Geom_OffsetSurface``. A meridian circle on the axis
    (``SurfaceOfRevolution`` leftover) is already a sphere
    via :func:`_offset_revolution_handle_as_analytic`. A canonic
    sphere basis whose ``Surface()`` is a BSpline (vendor STEP)
    classifies the basis and grows the radius. Centre stays.
    A torus / cylinder / cone / plane leftover returns
    ``None`` so those paths stay first-class. A revolved-ellipse
    stays ``other``. An Offset of a canonic sphere whose
    ``Surface()`` is already the grown sphere still returns
    those attrs — identity binds, but the leftover wrap is
    not fillet-safe (same class as Wave 146 laptop
    ``9a813254``: ``MakeFillet.Add`` on Offset(BSpline) rims).
    Canonicalize swaps that leftover for a fresh
    ``MakeSphere`` of the same centre / radius. A torus /
    cylinder / cone / plane leftover still returns ``None``.
    Not a redo of OffsetTorus (#931), OffsetRevolution
    (#922), OffsetExtrusion (#915), OffsetCone (#913),
    trimmed revolution (#906), extruded-line plane (#902),
    or the five canonic analytics (#896).
    """
    if geom is None:
        return None
    found = _offset_revolution_handle_as_analytic(geom, bbox)
    if found is not None and found.get('kind') == 'sphere':
        return found
    peeled = _peel_trimmed_surface(geom)
    offset_h = _downcast_offset_surface(peeled)
    if offset_h is None:
        return None
    equivalent = _offset_equivalent_surface(offset_h)
    if equivalent is not None:
        equiv_attrs = _geom_surface_analytic_attrs(equivalent)
        if equiv_attrs is not None and equiv_attrs.get('kind') == 'sphere':
            # Still an Offset wrap. Surface() being the grown
            # sphere is enough to bind Housing.offset_N, not
            # enough to hand the rims to MakeFillet.
            out = dict(equiv_attrs)
            if bbox is not None:
                out['bbox'] = bbox
            return out
    basis = _offset_basis_surface(offset_h)
    if basis is None:
        return None
    if _downcast_offset_surface(_peel_trimmed_surface(basis)) is not None:
        # Nested wraps belong to the peel loop. Do not
        # apex-slide or grow them one delta at a time.
        return None
    basis_attrs = _geom_surface_analytic_attrs(basis)
    if basis_attrs is None or basis_attrs.get('kind') != 'sphere':
        return None
    delta = _offset_distance(offset_h)
    if delta is None:
        return None
    return offset_analytic_attrs(basis_attrs, delta, bbox)

def _offset_cone_handle_as_analytic(geom, bbox=None):
    """Analytic attrs from Offset of a cone leftover, or ``None``.

    Wave 148: unwrap ``RectangularTrimmedSurface`` and read the
    ``Geom_OffsetSurface``. A line revolved about a
    non-parallel intersecting axis (``SurfaceOfRevolution``
    leftover) is already a cone via
    :func:`_offset_revolution_handle_as_analytic`. A canonic
    cone basis whose ``Surface()`` is a BSpline (vendor STEP)
    classifies the basis and slides the apex. Half-angle
    stays. A torus / sphere / cylinder / plane leftover
    returns ``None`` so those paths stay first-class. A
    revolved-ellipse stays ``other``. An Offset of a canonic
    cone whose ``Surface()`` is already the slid cone still
    returns those attrs — identity binds, but the leftover
    wrap is not fillet-safe (same class as Wave 146 laptop
    ``9a813254``: ``MakeFillet.Add`` on Offset(BSpline) rims).
    Canonicalize swaps that leftover for a fresh
    ``MakeCone`` of the same axis / half-angle / cap span.
    #913 classified OffsetSurface of a cone (apex slides);
    this slice is the leftover fillet-safe swap, not a redo
    of that classification. |α| ≈ 0 or |α| ≈ π/2 stays
    ``other`` so plane-phantom 0 stays 0. Not a redo of
    OffsetSphere (#938), OffsetTorus (#931),
    OffsetRevolution (#922), OffsetExtrusion (#915), or
    OffsetCone (#913). A plane leftover still
    returns ``None`` so Wave 149
    (:func:`_offset_plane_handle_as_analytic`) stays
    first-class.
    """
    if geom is None:
        return None
    found = _offset_revolution_handle_as_analytic(geom, bbox)
    if found is not None and found.get('kind') == 'cone':
        return found
    peeled = _peel_trimmed_surface(geom)
    offset_h = _downcast_offset_surface(peeled)
    if offset_h is None:
        return None
    equivalent = _offset_equivalent_surface(offset_h)
    if equivalent is not None:
        equiv_attrs = _geom_surface_analytic_attrs(equivalent)
        if equiv_attrs is not None and equiv_attrs.get('kind') == 'cone':
            # Still an Offset wrap. Surface() being the slid
            # cone is enough to bind Housing.offset_N, not
            # enough to hand the rims to MakeFillet.
            out = dict(equiv_attrs)
            if bbox is not None:
                out['bbox'] = bbox
            return out
    basis = _offset_basis_surface(offset_h)
    if basis is None:
        return None
    if _downcast_offset_surface(_peel_trimmed_surface(basis)) is not None:
        # Nested wraps belong to the peel loop. Do not
        # apex-slide or grow them one delta at a time.
        return None
    basis_attrs = _geom_surface_analytic_attrs(basis)
    if basis_attrs is None or basis_attrs.get('kind') != 'cone':
        return None
    delta = _offset_distance(offset_h)
    if delta is None:
        return None
    return offset_analytic_attrs(basis_attrs, delta, bbox)

def _offset_plane_handle_as_analytic(geom, bbox=None):
    """Analytic attrs from Offset of a plane leftover, or ``None``.

    Wave 149: unwrap ``RectangularTrimmedSurface`` and read the
    ``Geom_OffsetSurface``. A line extruded along a
    non-parallel pull (``SurfaceOfLinearExtrusion`` leftover)
    is already a plane via the extrusion-then-offset path
    (#915). A canonic plane basis whose ``Surface()`` is a
    BSpline (vendor STEP) classifies the basis and slides
    the point along the normal. A torus / sphere / cone /
    cylinder leftover returns ``None`` so those paths stay
    first-class. A revolved-ellipse stays ``other``. An
    Offset of a canonic plane whose ``Surface()`` is already
    the slid plane still returns those attrs — identity
    binds, but the leftover wrap is not fillet-safe (same
    class as Wave 146 laptop ``9a813254``: ``MakeFillet.Add``
    on Offset(BSpline) rims). Canonicalize swaps that
    leftover for a fresh ``MakeBox`` of the leftover span.
    #896 classified OffsetSurface of a plane (point slides);
    this slice is the leftover fillet-safe swap, not a redo
    of that classification. #915 classified Offset of an
    extrusion leftover plane; this slice is the leftover
    swap, not a redo of that classification. A near-plane
    cone (|α| ≈ π/2) stays ``other`` so plane-phantom 0
    stays 0 — do not invent a plane. Opposite slab planes
    never take this path (they are not offsets of each
    other). Not a redo of OffsetConeLeftover (#944),
    OffsetSphere (#938), OffsetTorus (#931),
    OffsetRevolution (#922), OffsetExtrusion (#915), or
    OffsetCone (#913).
    """
    if geom is None:
        return None
    peeled = _peel_trimmed_surface(geom)
    offset_h = _downcast_offset_surface(peeled)
    if offset_h is not None:
        basis = _offset_basis_surface(offset_h)
        if basis is not None:
            # Offset of a line-extrusion leftover (Wave 144
            # classified the extrusion; Wave 149 is the
            # leftover fillet-safe swap).
            extrusion = _geom_extrusion_handle_as_analytic(basis)
            if extrusion is not None and extrusion.get('kind') == 'plane':
                delta = _offset_distance(offset_h)
                if delta is not None:
                    return offset_analytic_attrs(extrusion, delta, bbox)
            # A circle-extrusion leftover is a cylinder —
            # leave it on the Wave 150 / #915 / #922 path.
            if extrusion is not None and extrusion.get('kind') != 'plane':
                return None
    equivalent = _offset_equivalent_surface(offset_h) if offset_h is not None else None
    if equivalent is not None:
        equiv_attrs = _geom_surface_analytic_attrs(equivalent)
        if equiv_attrs is not None and equiv_attrs.get('kind') == 'plane':
            # Still an Offset wrap. Surface() being the slid
            # plane is enough to bind Housing.offset_N, not
            # enough to hand the rims to MakeFillet.
            out = dict(equiv_attrs)
            if bbox is not None:
                out['bbox'] = bbox
            return out
        if equiv_attrs is not None and equiv_attrs.get('kind') in (
                'cylinder', 'cone', 'sphere', 'torus'):
            return None
    if offset_h is None:
        return None
    basis = _offset_basis_surface(offset_h)
    if basis is None:
        return None
    if _downcast_offset_surface(_peel_trimmed_surface(basis)) is not None:
        # Nested wraps belong to the peel loop. Do not
        # apex-slide or grow them one delta at a time.
        return None
    basis_attrs = _geom_surface_analytic_attrs(basis)
    if basis_attrs is None or basis_attrs.get('kind') != 'plane':
        return None
    delta = _offset_distance(offset_h)
    if delta is None:
        return None
    return offset_analytic_attrs(basis_attrs, delta, bbox)

def _offset_cylinder_handle_as_analytic(geom, bbox=None):
    """Analytic attrs from Offset of a cylinder leftover, or ``None``.

    Wave 150: unwrap ``RectangularTrimmedSurface`` and read the
    ``Geom_OffsetSurface``. A line revolved about a parallel
    axis (``SurfaceOfRevolution`` leftover) is already a
    cylinder via :func:`_offset_revolution_handle_as_analytic`.
    A circle extruded along its own axis
    (``SurfaceOfLinearExtrusion`` leftover) is already a
    cylinder via the extrusion-then-offset path (#915). A
    canonic cylinder basis whose ``Surface()`` is a BSpline
    (vendor STEP) classifies the basis and grows the
    radius. Axis / point stay. A torus / sphere / cone /
    plane leftover returns ``None`` so those paths stay
    first-class. A revolved-ellipse stays ``other``. An
    Offset of a canonic cylinder whose ``Surface()`` is
    already the grown cylinder still returns those attrs
    — identity binds, but the leftover wrap is not
    fillet-safe (same class as Wave 146 laptop
    ``9a813254``: ``MakeFillet.Add`` on Offset(BSpline)
    rims). Canonicalize swaps that leftover for a fresh
    ``MakeCylinder`` of the same axis / radius / cap
    span. #896 classified OffsetSurface of a cylinder
    (radius grows); this slice is the leftover
    fillet-safe swap, not a redo of that classification.
    #915 classified Offset of a circle-extrusion leftover
    and filleted the *circle-extrusion* cylinder leftover;
    this slice is the leftover swap, not a redo. #922
    swapped Offset of a revolution leftover for
    ``MakeCylinder``; this slice is the canonic /
    extrusion leftover, not a redo of that revolution
    path. A collapsed radius stays ``other``. Opposite
    slab planes never take this path. Not a redo of
    OffsetPlaneLeftover (#947), OffsetConeLeftover
    (#944), OffsetSphere (#938), OffsetTorus (#931),
    OffsetRevolution (#922), OffsetExtrusion (#915), or
    OffsetCone (#913).
    """
    if geom is None:
        return None
    found = _offset_revolution_handle_as_analytic(geom, bbox)
    if found is not None and found.get('kind') == 'cylinder':
        return found
    peeled = _peel_trimmed_surface(geom)
    offset_h = _downcast_offset_surface(peeled)
    if offset_h is not None:
        basis = _offset_basis_surface(offset_h)
        if basis is not None:
            # Offset of a circle-extrusion leftover (Wave
            # 144 classified the extrusion; Wave 150 is
            # the leftover fillet-safe swap).
            extrusion = _geom_extrusion_handle_as_analytic(basis)
            if extrusion is not None and extrusion.get('kind') == 'cylinder':
                delta = _offset_distance(offset_h)
                if delta is not None:
                    return offset_analytic_attrs(extrusion, delta, bbox)
            # A line-extrusion leftover is a plane —
            # leave it on the #947 / #915 path.
            if extrusion is not None and extrusion.get('kind') != 'cylinder':
                return None
    equivalent = _offset_equivalent_surface(offset_h) if offset_h is not None else None
    if equivalent is not None:
        equiv_attrs = _geom_surface_analytic_attrs(equivalent)
        if equiv_attrs is not None and equiv_attrs.get('kind') == 'cylinder':
            # Still an Offset wrap. Surface() being the
            # grown cylinder is enough to bind
            # Housing.offset_N, not enough to hand the
            # rims to MakeFillet.
            out = dict(equiv_attrs)
            if bbox is not None:
                out['bbox'] = bbox
            return out
        if equiv_attrs is not None and equiv_attrs.get('kind') in (
                'plane', 'cone', 'sphere', 'torus'):
            return None
    if offset_h is None:
        return None
    basis = _offset_basis_surface(offset_h)
    if basis is None:
        return None
    if _downcast_offset_surface(_peel_trimmed_surface(basis)) is not None:
        # Nested wraps belong to the peel loop. Do not
        # apex-slide or grow them one delta at a time.
        return None
    basis_attrs = _geom_surface_analytic_attrs(basis)
    if basis_attrs is None or basis_attrs.get('kind') != 'cylinder':
        return None
    delta = _offset_distance(offset_h)
    if delta is None:
        return None
    return offset_analytic_attrs(basis_attrs, delta, bbox)

def _offset_extruded_ellipse_handle_as_analytic(geom, bbox=None):
    """Attrs from Offset of an extruded-ellipse leftover, or ``None``.

    Wave 151: unwrap ``RectangularTrimmedSurface`` and read the
    ``Geom_OffsetSurface``. Classify the extrusion basis as
    ``extruded_ellipse``, then keep the leftover offset as an identity
    field. Do **not** invent grown major / minor —
    the offset of an ellipse is not an ellipse (plane-phantom
    0 / Decision 9 style: do not invent an analytic). A
    circle-extrusion leftover is a cylinder — leave it on
    the #956 / #915 path. A line-extrusion leftover is a
    plane — leave it on the #947 / #915 path. A
    revolved-ellipse stays ``other``. Canonicalize swaps
    the leftover wrap for a fresh ``MakePrism`` of the
    leftover ``OffsetCurve`` (same class as #956
    ``MakeCylinder`` / #947 ``MakeBox``). Opposite slab
    planes never take this path. Not a redo of
    OffsetCylinderLeftover (#956), OffsetPlaneLeftover
    (#947), OffsetConeLeftover (#944), OffsetSphere
    (#938), OffsetTorus (#931), OffsetRevolution (#922),
    OffsetExtrusion (#915), or OffsetCone (#913).
    """
    if geom is None:
        return None
    peeled = _peel_trimmed_surface(geom)
    offset_h = _downcast_offset_surface(peeled)
    if offset_h is not None:
        basis = _offset_basis_surface(offset_h)
        if basis is not None:
            extrusion = _geom_extrusion_handle_as_analytic(basis, bbox)
            if extrusion is not None and extrusion.get('kind') == 'extruded_ellipse':
                delta = _offset_distance(offset_h)
                if delta is None:
                    return None
                existing = 0.0
                try:
                    existing = float(extrusion.get('offset') or 0.0)
                except (TypeError, ValueError):
                    existing = 0.0
                return offset_extruded_ellipse_attrs(
                    extrusion, delta + existing, bbox)
            # Circle / line extrusion leftovers stay first-class.
            if extrusion is not None:
                return None
        return None
    # After canonicalize: Extrusion of OffsetCurve of an
    # ellipse. Still this leftover identity, now fillet-safe.
    extrusion = _geom_extrusion_handle_as_analytic(peeled, bbox)
    if extrusion is None or extrusion.get('kind') != 'extruded_ellipse':
        return None
    try:
        delta = float(extrusion.get('offset') or 0.0)
    except (TypeError, ValueError):
        return None
    if abs(delta) <= _OFFSET_RADIUS_EPS_MM:
        return None
    if bbox is not None:
        out = dict(extrusion)
        out['bbox'] = bbox
        return out
    return extrusion

def _peel_offset_curve(curve, *, _depth: int = 0):
    """``Geom_OffsetCurve.BasisCurve`` until not an offset.

    Returns ``(curve, total_offset)``. Nested offset + trim
    peels accumulate. Missing wraps return the input and
    ``0.0``. Pure enough that a non-offset curve is a no-op.
    """
    if curve is None or _depth > 6:
        return curve, 0.0
    handle = _downcast_named(curve, 'Geom_OffsetCurve', 'OffsetCurve')
    if handle is None:
        if (callable(getattr(curve, 'Offset', None))
                and callable(getattr(curve, 'BasisCurve', None))
                and not callable(getattr(curve, 'BasisSurface', None))):
            handle = curve
        else:
            return curve, 0.0
    try:
        delta = float(handle.Offset())
    except Exception:
        delta = 0.0
    getter = getattr(handle, 'BasisCurve', None)
    if not callable(getter):
        return curve, delta
    try:
        inner = getter()
    except Exception:
        return curve, delta
    if not _handle_alive(inner):
        return curve, delta
    inner = _peel_trimmed_curve(inner)
    deeper, rest = _peel_offset_curve(inner, _depth=_depth + 1)
    return deeper, rest + delta

def _offset_curve_ellipse_extrusion_attrs(curve, direction, bbox=None):
    """Extrusion of ``OffsetCurve`` of an ellipse, or ``None``.

    Wave 151 fillet-safe leftover: ``MakePrism`` of the
    leftover offset curve. Line / circle OffsetCurve
    leftovers return ``None`` so #915 / #947 stay first-class.
    """
    if curve is None:
        return None
    inner, delta = _peel_offset_curve(_peel_trimmed_curve(curve))
    if inner is None or inner is curve:
        return None
    try:
        if abs(float(delta)) <= _OFFSET_RADIUS_EPS_MM:
            return None
    except (TypeError, ValueError):
        return None
    attrs = _extrusion_curve_as_analytic(inner, direction, bbox)
    if attrs is None or attrs.get('kind') != 'extruded_ellipse':
        return None
    return offset_extruded_ellipse_attrs(attrs, delta, bbox)

def _offset_revolved_ellipse_handle_as_analytic(geom, bbox=None):
    """Attrs from Offset of a revolved-ellipse leftover, or ``None``.

    Wave 152: unwrap ``RectangularTrimmedSurface`` and read the
    ``Geom_OffsetSurface``. Classify the revolution basis as
    ``revolved_ellipse``, then keep the leftover offset as an identity
    field. Do **not** invent grown major / minor —
    the offset of a revolved ellipse is not a revolved
    ellipse (plane-phantom 0 / Decision 9 style: do not
    invent an analytic). A circle-revolution leftover is
    a sphere or torus — leave it on the #922 / #931 /
    #938 path. A line-revolution leftover is a cylinder
    or cone — leave it on the #922 / #944 path. An
    extruded-ellipse leftover stays on the #962 path.
    Canonicalize swaps the leftover wrap for a fresh
    ``MakeRevol`` of the leftover ``OffsetCurve`` (same
    class as #962 ``MakePrism`` / #956 ``MakeCylinder``).
    Opposite slab / meridian planes never take this path.
    Not a redo of OffsetExtrudedEllipseLeftover (#962),
    OffsetCylinderLeftover (#956), OffsetPlaneLeftover
    (#947), OffsetConeLeftover (#944), OffsetSphere
    (#938), OffsetTorus (#931), OffsetRevolution (#922),
    OffsetExtrusion (#915), or OffsetCone (#913).
    """
    if geom is None:
        return None
    peeled = _peel_trimmed_surface(geom)
    offset_h = _downcast_offset_surface(peeled)
    if offset_h is not None:
        basis = _offset_basis_surface(offset_h)
        if basis is not None:
            revolution = _geom_revolution_handle_as_analytic(basis, bbox)
            if (revolution is not None
                    and revolution.get('kind') == 'revolved_ellipse'):
                delta = _offset_distance(offset_h)
                if delta is None:
                    return None
                existing = 0.0
                try:
                    existing = float(revolution.get('offset') or 0.0)
                except (TypeError, ValueError):
                    existing = 0.0
                return offset_revolved_ellipse_attrs(
                    revolution, delta + existing, bbox)
            # Circle / line revolution leftovers stay first-class.
            if revolution is not None:
                return None
        return None
    # After canonicalize: Revolution of OffsetCurve of an
    # ellipse. Still this leftover identity, now fillet-safe.
    revolution = _geom_revolution_handle_as_analytic(peeled, bbox)
    if revolution is None or revolution.get('kind') != 'revolved_ellipse':
        return None
    try:
        delta = float(revolution.get('offset') or 0.0)
    except (TypeError, ValueError):
        return None
    if abs(delta) <= _OFFSET_RADIUS_EPS_MM:
        return None
    if bbox is not None:
        out = dict(revolution)
        out['bbox'] = bbox
        return out
    return revolution

def _offset_curve_ellipse_revolution_attrs(curve, ax_loc, ax_dir, bbox=None):
    """Revolution of ``OffsetCurve`` of an ellipse, or ``None``.

    Wave 152 fillet-safe leftover: ``MakeRevol`` of the
    leftover offset curve. Line / circle OffsetCurve
    leftovers return ``None`` so #922 / #931 / #938 /
    #944 stay first-class.
    """
    if curve is None:
        return None
    inner, delta = _peel_offset_curve(_peel_trimmed_curve(curve))
    if inner is None or inner is curve:
        return None
    try:
        if abs(float(delta)) <= _OFFSET_RADIUS_EPS_MM:
            return None
    except (TypeError, ValueError):
        return None
    attrs = _revolution_curve_as_analytic(inner, ax_loc, ax_dir, bbox)
    if attrs is None or attrs.get('kind') != 'revolved_ellipse':
        return None
    return offset_revolved_ellipse_attrs(attrs, delta, bbox)

def _offset_extruded_hyperbola_handle_as_analytic(geom, bbox=None):
    """Attrs from Offset of an extruded-hyperbola leftover, or ``None``.

    Wave 153: unwrap ``RectangularTrimmedSurface`` and read the
    ``Geom_OffsetSurface``. Classify the extrusion basis as
    ``extruded_hyperbola``, then keep the leftover offset as an identity
    field. Do **not** invent grown major / minor —
    the offset of a hyperbola is not a hyperbola (plane-phantom
    0 / Decision 9 style: do not invent an analytic). A
    circle-extrusion leftover is a cylinder — leave it on
    the #956 / #915 path. A line-extrusion leftover is a
    plane — leave it on the #947 / #915 path. An
    extruded-ellipse leftover stays on the #962 path. A
    revolved-ellipse leftover stays on the #967 path.
    Canonicalize swaps the leftover wrap for a fresh
    ``MakePrism`` of the leftover ``OffsetCurve`` plus a
    closing chord (hyperbola is open; the chord is a
    first-class plane). Opposite slab planes never take
    this path. Not a redo of OffsetRevolvedEllipseLeftover
    (#967), OffsetExtrudedEllipseLeftover (#962),
    OffsetCylinderLeftover (#956), OffsetPlaneLeftover
    (#947), OffsetConeLeftover (#944), OffsetSphere
    (#938), OffsetTorus (#931), OffsetRevolution (#922),
    OffsetExtrusion (#915), or OffsetCone (#913).
    """
    if geom is None:
        return None
    peeled = _peel_trimmed_surface(geom)
    offset_h = _downcast_offset_surface(peeled)
    if offset_h is not None:
        basis = _offset_basis_surface(offset_h)
        if basis is not None:
            extrusion = _geom_extrusion_handle_as_analytic(basis, bbox)
            if (extrusion is not None
                    and extrusion.get('kind') == 'extruded_hyperbola'):
                delta = _offset_distance(offset_h)
                if delta is None:
                    return None
                existing = 0.0
                try:
                    existing = float(extrusion.get('offset') or 0.0)
                except (TypeError, ValueError):
                    existing = 0.0
                return offset_extruded_hyperbola_attrs(
                    extrusion, delta + existing, bbox)
            # Ellipse / circle / line extrusion leftovers stay first-class.
            if extrusion is not None:
                return None
        return None
    # After canonicalize: Extrusion of OffsetCurve of a
    # hyperbola. Still this leftover identity, now fillet-safe.
    extrusion = _geom_extrusion_handle_as_analytic(peeled, bbox)
    if extrusion is None or extrusion.get('kind') != 'extruded_hyperbola':
        return None
    try:
        delta = float(extrusion.get('offset') or 0.0)
    except (TypeError, ValueError):
        return None
    if abs(delta) <= _OFFSET_RADIUS_EPS_MM:
        return None
    if bbox is not None:
        out = dict(extrusion)
        out['bbox'] = bbox
        return out
    return extrusion

def _offset_curve_hyperbola_extrusion_attrs(curve, direction, bbox=None):
    """Extrusion of ``OffsetCurve`` of a hyperbola, or ``None``.

    Wave 153 fillet-safe leftover: ``MakePrism`` of the
    leftover offset curve plus a closing chord. Line /
    circle / ellipse OffsetCurve leftovers return ``None``
    so #915 / #947 / #962 stay first-class.
    """
    if curve is None:
        return None
    inner, delta = _peel_offset_curve(_peel_trimmed_curve(curve))
    if inner is None or inner is curve:
        return None
    try:
        if abs(float(delta)) <= _OFFSET_RADIUS_EPS_MM:
            return None
    except (TypeError, ValueError):
        return None
    attrs = _extrusion_curve_as_analytic(inner, direction, bbox)
    if attrs is None or attrs.get('kind') != 'extruded_hyperbola':
        return None
    return offset_extruded_hyperbola_attrs(attrs, delta, bbox)

def _offset_extruded_parabola_handle_as_analytic(geom, bbox=None):
    """Attrs from Offset of an extruded-parabola leftover, or ``None``.

    Wave 155: unwrap ``RectangularTrimmedSurface`` and read the
    ``Geom_OffsetSurface``. Classify the extrusion basis as
    ``extruded_parabola``, then keep the leftover offset as an identity
    field. Do **not** invent a grown focal —
    the offset of a parabola is not a parabola (plane-phantom
    0 / Decision 9 style: do not invent an analytic). A
    circle-extrusion leftover is a cylinder — leave it on
    the #956 / #915 path. A line-extrusion leftover is a
    plane — leave it on the #947 / #915 path. An
    extruded-ellipse leftover stays on the #962 path. A
    revolved-ellipse leftover stays on the #967 path. An
    extruded-hyperbola leftover stays on the #974 path. A
    revolved-hyperbola leftover stays on the #978 path.
    Canonicalize swaps the leftover wrap for a fresh
    ``MakePrism`` of the leftover ``OffsetCurve`` plus a
    closing chord (parabola is open; the chord is a
    first-class plane). Opposite slab planes never take
    this path. Not a redo of OffsetRevolvedHyperbolaLeftover
    (#978), OffsetExtrudedHyperbolaLeftover (#974),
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
    offset_h = _downcast_offset_surface(peeled)
    if offset_h is not None:
        basis = _offset_basis_surface(offset_h)
        if basis is not None:
            extrusion = _geom_extrusion_handle_as_analytic(basis, bbox)
            if (extrusion is not None
                    and extrusion.get('kind') == 'extruded_parabola'):
                delta = _offset_distance(offset_h)
                if delta is None:
                    return None
                existing = 0.0
                try:
                    existing = float(extrusion.get('offset') or 0.0)
                except (TypeError, ValueError):
                    existing = 0.0
                return offset_extruded_parabola_attrs(
                    extrusion, delta + existing, bbox)
            # Ellipse / hyperbola / circle / line leftovers stay first-class.
            if extrusion is not None:
                return None
        return None
    # After canonicalize: Extrusion of OffsetCurve of a
    # parabola. Still this leftover identity, now fillet-safe.
    extrusion = _geom_extrusion_handle_as_analytic(peeled, bbox)
    if extrusion is None or extrusion.get('kind') != 'extruded_parabola':
        return None
    try:
        delta = float(extrusion.get('offset') or 0.0)
    except (TypeError, ValueError):
        return None
    if abs(delta) <= _OFFSET_RADIUS_EPS_MM:
        return None
    if bbox is not None:
        out = dict(extrusion)
        out['bbox'] = bbox
        return out
    return extrusion

def _offset_curve_parabola_extrusion_attrs(curve, direction, bbox=None):
    """Extrusion of ``OffsetCurve`` of a parabola, or ``None``.

    Wave 155 fillet-safe leftover: ``MakePrism`` of the
    leftover offset curve plus a closing chord. Line /
    circle / ellipse / hyperbola OffsetCurve leftovers
    return ``None`` so #915 / #947 / #962 / #974 stay
    first-class.
    """
    if curve is None:
        return None
    inner, delta = _peel_offset_curve(_peel_trimmed_curve(curve))
    if inner is None or inner is curve:
        return None
    try:
        if abs(float(delta)) <= _OFFSET_RADIUS_EPS_MM:
            return None
    except (TypeError, ValueError):
        return None
    attrs = _extrusion_curve_as_analytic(inner, direction, bbox)
    if attrs is None or attrs.get('kind') != 'extruded_parabola':
        return None
    return offset_extruded_parabola_attrs(attrs, delta, bbox)

def _offset_extruded_bezier_handle_as_analytic(geom, bbox=None):
    """Attrs from Offset of an extruded-bezier leftover, or ``None``.

    Wave 157: unwrap ``RectangularTrimmedSurface`` and read the
    ``Geom_OffsetSurface``. Classify the extrusion basis as
    ``extruded_bezier``, then keep the leftover offset as an identity
    field. Do **not** invent grown poles —
    the offset of a bezier is not a bezier (plane-phantom
    0 / Decision 9 style: do not invent an analytic). A
    circle-extrusion leftover is a cylinder — leave it on
    the #956 / #915 path. A line-extrusion leftover is a
    plane — leave it on the #947 / #915 path. An
    extruded-ellipse leftover stays on the #962 path. A
    revolved-ellipse leftover stays on the #967 path. An
    extruded-hyperbola leftover stays on the #974 path. A
    revolved-hyperbola leftover stays on the #978 path. An
    extruded-parabola leftover stays on the #987 path. A
    revolved-parabola leftover stays on the #993 path.
    Canonicalize swaps the leftover wrap for a fresh
    ``MakePrism`` of the leftover ``OffsetCurve`` plus a
    closing chord (bezier is open; the chord is a
    first-class plane). Opposite slab planes never take
    this path. Not a redo of OffsetRevolvedParabolaLeftover
    (#993), OffsetExtrudedParabolaLeftover (#987),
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
    offset_h = _downcast_offset_surface(peeled)
    if offset_h is not None:
        basis = _offset_basis_surface(offset_h)
        if basis is not None:
            extrusion = _geom_extrusion_handle_as_analytic(basis, bbox)
            if (extrusion is not None
                    and extrusion.get('kind') == 'extruded_bezier'):
                delta = _offset_distance(offset_h)
                if delta is None:
                    return None
                existing = 0.0
                try:
                    existing = float(extrusion.get('offset') or 0.0)
                except (TypeError, ValueError):
                    existing = 0.0
                return offset_extruded_bezier_attrs(
                    extrusion, delta + existing, bbox)
            # Ellipse / hyperbola / parabola / circle / line leftovers
            # stay first-class.
            if extrusion is not None:
                return None
        return None
    # After canonicalize: Extrusion of OffsetCurve of a
    # bezier. Still this leftover identity, now fillet-safe.
    extrusion = _geom_extrusion_handle_as_analytic(peeled, bbox)
    if extrusion is None or extrusion.get('kind') != 'extruded_bezier':
        return None
    try:
        delta = float(extrusion.get('offset') or 0.0)
    except (TypeError, ValueError):
        return None
    if abs(delta) <= _OFFSET_RADIUS_EPS_MM:
        return None
    if bbox is not None:
        out = dict(extrusion)
        out['bbox'] = bbox
        return out
    return extrusion

def _offset_curve_bezier_extrusion_attrs(curve, direction, bbox=None):
    """Extrusion of ``OffsetCurve`` of a bezier, or ``None``.

    Wave 157 fillet-safe leftover: ``MakePrism`` of the
    leftover offset curve plus a closing chord. Line /
    circle / ellipse / hyperbola / parabola OffsetCurve
    leftovers return ``None`` so #915 / #947 / #962 /
    #974 / #987 stay first-class.
    """
    if curve is None:
        return None
    inner, delta = _peel_offset_curve(_peel_trimmed_curve(curve))
    if inner is None or inner is curve:
        return None
    try:
        if abs(float(delta)) <= _OFFSET_RADIUS_EPS_MM:
            return None
    except (TypeError, ValueError):
        return None
    attrs = _extrusion_curve_as_analytic(inner, direction, bbox)
    if attrs is None or attrs.get('kind') != 'extruded_bezier':
        return None
    return offset_extruded_bezier_attrs(attrs, delta, bbox)

def _offset_extruded_bspline_handle_as_analytic(geom, bbox=None):
    """Attrs from Offset of an extruded-bspline leftover, or ``None``.

    Wave 159: unwrap ``RectangularTrimmedSurface`` and read the
    ``Geom_OffsetSurface``. Classify the extrusion basis as
    ``extruded_bspline``, then keep the leftover offset as an identity
    field. Do **not** invent grown poles / knots —
    the offset of a bspline is not a bspline (plane-phantom
    0 / Decision 9 style: do not invent an analytic). A
    single-span BSpline of the same poles is the Wave
    157 / 158 bezier leftover — leave it on that path.
    A circle-extrusion leftover is a cylinder — leave it
    on the #956 / #915 path. A line-extrusion leftover
    is a plane — leave it on the #947 / #915 path. An
    extruded-ellipse leftover stays on the #962 path. A
    revolved-ellipse leftover stays on the #967 path. An
    extruded-hyperbola leftover stays on the #974 path. A
    revolved-hyperbola leftover stays on the #978 path. An
    extruded-parabola leftover stays on the #987 path. A
    revolved-parabola leftover stays on the #993 path. An
    extruded-bezier leftover stays on the #999 path. A
    revolved-bezier leftover stays on the #1005 path.
    Canonicalize swaps only a true Offset leftover for a
    fresh ``MakePrism`` of the leftover ``OffsetCurve``
    plus a closing chord (bspline is open; the chord is a
    first-class plane). Do **not** rebuild an offset-0
    leftover — Wave 158 laptop ``b0a1ff41`` lost
    ``Housing.plane_0`` when that swap replaced authored
    meridians. Opposite slab planes never take this path.
    Not a redo of OffsetRevolvedBezierLeftover (#1005),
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
    offset_h = _downcast_offset_surface(peeled)
    if offset_h is not None:
        basis = _offset_basis_surface(offset_h)
        if basis is not None:
            extrusion = _geom_extrusion_handle_as_analytic(basis, bbox)
            if (extrusion is not None
                    and extrusion.get('kind') == 'extruded_bspline'):
                delta = _offset_distance(offset_h)
                if delta is None:
                    return None
                existing = 0.0
                try:
                    existing = float(extrusion.get('offset') or 0.0)
                except (TypeError, ValueError):
                    existing = 0.0
                return offset_extruded_bspline_attrs(
                    extrusion, delta + existing, bbox)
            # Bezier / ellipse / hyperbola / parabola / circle /
            # line leftovers stay first-class.
            if extrusion is not None:
                return None
        return None
    # After canonicalize: Extrusion of OffsetCurve of a
    # multi-span bspline. Still this leftover identity,
    # now fillet-safe.
    extrusion = _geom_extrusion_handle_as_analytic(peeled, bbox)
    if extrusion is None or extrusion.get('kind') != 'extruded_bspline':
        return None
    try:
        delta = float(extrusion.get('offset') or 0.0)
    except (TypeError, ValueError):
        return None
    if abs(delta) <= _OFFSET_RADIUS_EPS_MM:
        return None
    if bbox is not None:
        out = dict(extrusion)
        out['bbox'] = bbox
        return out
    return extrusion

def _offset_curve_bspline_extrusion_attrs(curve, direction, bbox=None):
    """Extrusion of ``OffsetCurve`` of a multi-span bspline, or ``None``.

    Wave 159 fillet-safe leftover: ``MakePrism`` of the
    leftover offset curve plus a closing chord. Line /
    circle / ellipse / hyperbola / parabola / bezier
    OffsetCurve leftovers return ``None`` so #915 / #947 /
    #962 / #974 / #987 / #999 stay first-class. A
    single-span BSpline of the same poles is the Wave
    157 bezier leftover.
    """
    if curve is None:
        return None
    inner, delta = _peel_offset_curve(_peel_trimmed_curve(curve))
    if inner is None or inner is curve:
        return None
    try:
        if abs(float(delta)) <= _OFFSET_RADIUS_EPS_MM:
            return None
    except (TypeError, ValueError):
        return None
    attrs = _extrusion_curve_as_analytic(inner, direction, bbox)
    if attrs is None or attrs.get('kind') != 'extruded_bspline':
        return None
    return offset_extruded_bspline_attrs(attrs, delta, bbox)

def _offset_revolved_hyperbola_handle_as_analytic(geom, bbox=None):
    """Attrs from Offset of a revolved-hyperbola leftover, or ``None``.

    Wave 154: unwrap ``RectangularTrimmedSurface`` and read the
    ``Geom_OffsetSurface``. Classify the revolution basis as
    ``revolved_hyperbola``, then keep the leftover offset as an identity
    field. Do **not** invent grown major / minor —
    the offset of a revolved hyperbola is not a revolved
    hyperbola (plane-phantom 0 / Decision 9 style: do not
    invent an analytic). A circle-revolution leftover is
    a sphere or torus — leave it on the #922 / #931 /
    #938 path. A line-revolution leftover is a cylinder
    or cone — leave it on the #922 / #944 path. An
    extruded-hyperbola leftover stays on the #974 path.
    A revolved-ellipse leftover stays on the #967 path.
    Canonicalize swaps the leftover wrap for a fresh
    ``MakeRevol`` of the leftover ``OffsetCurve`` plus a
    closing chord (hyperbola is open; the chord is a
    first-class plane). Opposite meridian / slab planes
    never take this path. Not a redo of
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
    offset_h = _downcast_offset_surface(peeled)
    if offset_h is not None:
        basis = _offset_basis_surface(offset_h)
        if basis is not None:
            revolution = _geom_revolution_handle_as_analytic(basis, bbox)
            if (revolution is not None
                    and revolution.get('kind') == 'revolved_hyperbola'):
                delta = _offset_distance(offset_h)
                if delta is None:
                    return None
                existing = 0.0
                try:
                    existing = float(revolution.get('offset') or 0.0)
                except (TypeError, ValueError):
                    existing = 0.0
                return offset_revolved_hyperbola_attrs(
                    revolution, delta + existing, bbox)
            # Ellipse / circle / line revolution leftovers stay first-class.
            if revolution is not None:
                return None
        return None
    # After canonicalize: Revolution of OffsetCurve of a
    # hyperbola. Still this leftover identity, now fillet-safe.
    revolution = _geom_revolution_handle_as_analytic(peeled, bbox)
    if revolution is None or revolution.get('kind') != 'revolved_hyperbola':
        return None
    try:
        delta = float(revolution.get('offset') or 0.0)
    except (TypeError, ValueError):
        return None
    if abs(delta) <= _OFFSET_RADIUS_EPS_MM:
        return None
    if bbox is not None:
        out = dict(revolution)
        out['bbox'] = bbox
        return out
    return revolution

def _offset_curve_hyperbola_revolution_attrs(curve, ax_loc, ax_dir, bbox=None):
    """Revolution of ``OffsetCurve`` of a hyperbola, or ``None``.

    Wave 154 fillet-safe leftover: ``MakeRevol`` of the
    leftover offset curve plus a closing chord. Line /
    circle / ellipse OffsetCurve leftovers return ``None``
    so #922 / #931 / #938 / #944 / #967 stay first-class.
    """
    if curve is None:
        return None
    inner, delta = _peel_offset_curve(_peel_trimmed_curve(curve))
    if inner is None or inner is curve:
        return None
    try:
        if abs(float(delta)) <= _OFFSET_RADIUS_EPS_MM:
            return None
    except (TypeError, ValueError):
        return None
    attrs = _revolution_curve_as_analytic(inner, ax_loc, ax_dir, bbox)
    if attrs is None or attrs.get('kind') != 'revolved_hyperbola':
        return None
    return offset_revolved_hyperbola_attrs(attrs, delta, bbox)

def _offset_revolved_parabola_handle_as_analytic(geom, bbox=None):
    """Attrs from Offset of a revolved-parabola leftover, or ``None``.

    Wave 156: unwrap ``RectangularTrimmedSurface`` and read the
    ``Geom_OffsetSurface``. Classify the revolution basis as
    ``revolved_parabola``, then keep the leftover offset as an identity
    field. Do **not** invent a grown focal —
    the offset of a revolved parabola is not a revolved
    parabola (plane-phantom 0 / Decision 9 style: do not
    invent an analytic). A circle-revolution leftover is
    a sphere or torus — leave it on the #922 / #931 /
    #938 path. A line-revolution leftover is a cylinder
    or cone — leave it on the #922 / #944 path. An
    extruded-parabola leftover stays on the #987 path.
    A revolved-hyperbola leftover stays on the #978 path.
    A revolved-ellipse leftover stays on the #967 path.
    Canonicalize swaps the leftover wrap for a fresh
    ``MakeRevol`` of the leftover ``OffsetCurve`` plus a
    closing chord (parabola is open; the chord is a
    first-class plane). Opposite meridian / slab planes
    never take this path. Not a redo of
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
    offset_h = _downcast_offset_surface(peeled)
    if offset_h is not None:
        basis = _offset_basis_surface(offset_h)
        if basis is not None:
            revolution = _geom_revolution_handle_as_analytic(basis, bbox)
            if (revolution is not None
                    and revolution.get('kind') == 'revolved_parabola'):
                delta = _offset_distance(offset_h)
                if delta is None:
                    return None
                existing = 0.0
                try:
                    existing = float(revolution.get('offset') or 0.0)
                except (TypeError, ValueError):
                    existing = 0.0
                return offset_revolved_parabola_attrs(
                    revolution, delta + existing, bbox)
            # Ellipse / hyperbola / circle / line leftovers stay first-class.
            if revolution is not None:
                return None
        return None
    # After canonicalize: Revolution of OffsetCurve of a
    # parabola. Still this leftover identity, now fillet-safe.
    revolution = _geom_revolution_handle_as_analytic(peeled, bbox)
    if revolution is None or revolution.get('kind') != 'revolved_parabola':
        return None
    try:
        delta = float(revolution.get('offset') or 0.0)
    except (TypeError, ValueError):
        return None
    if abs(delta) <= _OFFSET_RADIUS_EPS_MM:
        return None
    if bbox is not None:
        out = dict(revolution)
        out['bbox'] = bbox
        return out
    return revolution

def _offset_curve_parabola_revolution_attrs(curve, ax_loc, ax_dir, bbox=None):
    """Revolution of ``OffsetCurve`` of a parabola, or ``None``.

    Wave 156 fillet-safe leftover: ``MakeRevol`` of the
    leftover offset curve plus a closing chord. Line /
    circle / ellipse / hyperbola OffsetCurve leftovers
    return ``None`` so #922 / #931 / #938 / #944 / #967 /
    #978 stay first-class.
    """
    if curve is None:
        return None
    inner, delta = _peel_offset_curve(_peel_trimmed_curve(curve))
    if inner is None or inner is curve:
        return None
    try:
        if abs(float(delta)) <= _OFFSET_RADIUS_EPS_MM:
            return None
    except (TypeError, ValueError):
        return None
    attrs = _revolution_curve_as_analytic(inner, ax_loc, ax_dir, bbox)
    if attrs is None or attrs.get('kind') != 'revolved_parabola':
        return None
    return offset_revolved_parabola_attrs(attrs, delta, bbox)

def _offset_revolved_bezier_handle_as_analytic(geom, bbox=None):
    """Attrs from Offset of a revolved-bezier leftover, or ``None``.

    Wave 158: unwrap ``RectangularTrimmedSurface`` and read the
    ``Geom_OffsetSurface``. Classify the revolution basis as
    ``revolved_bezier``, then keep the leftover offset as an identity
    field. Do **not** invent grown poles —
    the offset of a revolved bezier is not a revolved
    bezier (plane-phantom 0 / Decision 9 style: do not
    invent an analytic). A leftover bezier that STEP
    stored as a single-span BSpline of the same poles is
    this leftover (Wave 157 laptop ``4fe45923``). A
    circle-revolution leftover is a sphere or torus —
    leave it on the #922 / #931 / #938 path. A
    line-revolution leftover is a cylinder or cone —
    leave it on the #922 / #944 path. An extruded-bezier
    leftover stays on the #999 path. A revolved-parabola
    leftover stays on the #993 path. Canonicalize swaps
    the leftover wrap for a fresh ``MakeRevol`` of the
    leftover ``OffsetCurve`` plus a closing chord (bezier
    is open; the chord is a first-class plane). Opposite
    meridian / slab planes never take this path. Not a
    redo of OffsetExtrudedBezierLeftover (#999),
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
    offset_h = _downcast_offset_surface(peeled)
    if offset_h is not None:
        basis = _offset_basis_surface(offset_h)
        if basis is not None:
            revolution = _geom_revolution_handle_as_analytic(basis, bbox)
            if (revolution is not None
                    and revolution.get('kind') == 'revolved_bezier'):
                delta = _offset_distance(offset_h)
                if delta is None:
                    return None
                existing = 0.0
                try:
                    existing = float(revolution.get('offset') or 0.0)
                except (TypeError, ValueError):
                    existing = 0.0
                return offset_revolved_bezier_attrs(
                    revolution, delta + existing, bbox)
            # Ellipse / hyperbola / parabola / circle / line leftovers
            # stay first-class.
            if revolution is not None:
                return None
        return None
    # After canonicalize: Revolution of OffsetCurve of a
    # bezier. Still this leftover identity, now fillet-safe.
    revolution = _geom_revolution_handle_as_analytic(peeled, bbox)
    if revolution is None or revolution.get('kind') != 'revolved_bezier':
        return None
    try:
        delta = float(revolution.get('offset') or 0.0)
    except (TypeError, ValueError):
        return None
    if abs(delta) <= _OFFSET_RADIUS_EPS_MM:
        return None
    if bbox is not None:
        out = dict(revolution)
        out['bbox'] = bbox
        return out
    return revolution

def _offset_curve_bezier_revolution_attrs(curve, ax_loc, ax_dir, bbox=None):
    """Revolution of ``OffsetCurve`` of a bezier, or ``None``.

    Wave 158 fillet-safe leftover: ``MakeRevol`` of the
    leftover offset curve plus a closing chord. Line /
    circle / ellipse / hyperbola / parabola OffsetCurve
    leftovers return ``None`` so #922 / #931 / #938 /
    #944 / #967 / #978 / #993 stay first-class.
    """
    if curve is None:
        return None
    inner, delta = _peel_offset_curve(_peel_trimmed_curve(curve))
    if inner is None or inner is curve:
        return None
    try:
        if abs(float(delta)) <= _OFFSET_RADIUS_EPS_MM:
            return None
    except (TypeError, ValueError):
        return None
    attrs = _revolution_curve_as_analytic(inner, ax_loc, ax_dir, bbox)
    if attrs is None or attrs.get('kind') != 'revolved_bezier':
        return None
    return offset_revolved_bezier_attrs(attrs, delta, bbox)

def _offset_revolved_bspline_handle_as_analytic(geom, bbox=None):
    """Attrs from Offset of a revolved-bspline leftover, or ``None``.

    Wave 160: unwrap ``RectangularTrimmedSurface`` and read the
    ``Geom_OffsetSurface``. Classify the revolution basis as
    ``revolved_bspline``, then keep the leftover offset as an identity
    field. Do **not** invent grown poles / knots —
    the offset of a revolved bspline is not a revolved
    bspline (plane-phantom 0 / Decision 9 style: do not
    invent an analytic). A leftover bezier that STEP
    stored as a single-span BSpline of the same poles is
    the Wave 157 / 158 leftover — leave it on that path.
    A circle-revolution leftover is a sphere or torus —
    leave it on the #922 / #931 / #938 path. A
    line-revolution leftover is a cylinder or cone —
    leave it on the #922 / #944 path. An extruded-bspline
    leftover stays on the #1011 path. A revolved-bezier
    leftover stays on the #1005 path. Canonicalize swaps
    only a true Offset leftover for a fresh ``MakeRevol``
    of the leftover ``OffsetCurve`` plus a closing chord
    (bspline is open; the chord is a first-class plane).
    Do **not** rebuild an offset-0 leftover — Wave 158
    laptop ``b0a1ff41`` lost ``Housing.plane_0`` when that
    swap replaced authored meridians. Opposite meridian /
    slab planes never take this path. Not a redo of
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
    offset_h = _downcast_offset_surface(peeled)
    if offset_h is not None:
        basis = _offset_basis_surface(offset_h)
        if basis is not None:
            revolution = _geom_revolution_handle_as_analytic(basis, bbox)
            if (revolution is not None
                    and revolution.get('kind') == 'revolved_bspline'):
                delta = _offset_distance(offset_h)
                if delta is None:
                    return None
                existing = 0.0
                try:
                    existing = float(revolution.get('offset') or 0.0)
                except (TypeError, ValueError):
                    existing = 0.0
                return offset_revolved_bspline_attrs(
                    revolution, delta + existing, bbox)
            # Ellipse / hyperbola / parabola / bezier / circle /
            # line leftovers stay first-class.
            if revolution is not None:
                return None
        return None
    # After canonicalize: Revolution of OffsetCurve of a
    # multi-span bspline. Still this leftover identity,
    # now fillet-safe.
    revolution = _geom_revolution_handle_as_analytic(peeled, bbox)
    if revolution is None or revolution.get('kind') != 'revolved_bspline':
        return None
    try:
        delta = float(revolution.get('offset') or 0.0)
    except (TypeError, ValueError):
        return None
    if abs(delta) <= _OFFSET_RADIUS_EPS_MM:
        return None
    if bbox is not None:
        out = dict(revolution)
        out['bbox'] = bbox
        return out
    return revolution

def _offset_curve_bspline_revolution_attrs(curve, ax_loc, ax_dir, bbox=None):
    """Revolution of ``OffsetCurve`` of a multi-span bspline, or ``None``.

    Wave 160 fillet-safe leftover: ``MakeRevol`` of the
    leftover offset curve plus a closing chord. Line /
    circle / ellipse / hyperbola / parabola / bezier
    OffsetCurve leftovers return ``None`` so #922 / #931 /
    #938 / #944 / #967 / #978 / #993 / #1005 stay
    first-class. A single-span BSpline of the same poles
    is the Wave 157 / 158 bezier leftover.
    """
    if curve is None:
        return None
    inner, delta = _peel_offset_curve(_peel_trimmed_curve(curve))
    if inner is None or inner is curve:
        return None
    try:
        if abs(float(delta)) <= _OFFSET_RADIUS_EPS_MM:
            return None
    except (TypeError, ValueError):
        return None
    attrs = _revolution_curve_as_analytic(inner, ax_loc, ax_dir, bbox)
    if attrs is None or attrs.get('kind') != 'revolved_bspline':
        return None
    return offset_revolved_bspline_attrs(attrs, delta, bbox)

#: Circle-axis vs revolution-axis must be this close to count as
#: parallel (torus parallel) or perpendicular (meridian / torus).
_CIRCLE_REVOLUTION_AXIS_TOL: float = 1e-6

#: Centre-to-axis distance below this is "on the axis" (mm).
_CIRCLE_REVOLUTION_LENGTH_TOL: float = 1e-6

def circle_revolution_analytic_attrs(center, circle_axis, revolute_point,
                                     revolute_dir, radius, bbox=None):
    """Sphere / torus attrs when a circle is revolved about a line.

    A meridian (centre on the axis, circle plane contains the
    axis) is a sphere. A generating circle offset from the axis
    is a torus — meridional (plane contains the pull) or
    parallel (plane ⟂ the pull). A circle already a parallel
    (centre on the axis, plane ⟂ the pull) is degenerate and
    returns ``None``. A tilted circle (axis neither // nor ⟂)
    is not this surface and returns ``None`` so the caller can
    fall through to ``other``. Opposite slab planes never take
    this path. Pure so the sandbox can pin the gate without OCC.
    """
    normal = _dir3(circle_axis)
    axis = _dir3(revolute_dir)
    if (normal is None or axis is None or center is None
            or revolute_point is None or radius is None):
        return None
    try:
        rad = float(radius)
        loc = tuple(float(c) for c in center)
        origin = tuple(float(c) for c in revolute_point)
    except (TypeError, ValueError):
        return None
    if rad <= 0.0 or len(loc) != 3 or len(origin) != 3:
        return None
    align = abs(sum(normal[i] * axis[i] for i in range(3)))
    parallel = abs(align - 1.0) <= _CIRCLE_REVOLUTION_AXIS_TOL
    perpendicular = align <= _CIRCLE_REVOLUTION_AXIS_TOL
    if not parallel and not perpendicular:
        return None
    delta = tuple(loc[i] - origin[i] for i in range(3))
    along = sum(delta[i] * axis[i] for i in range(3))
    torus_center = tuple(origin[i] + along * axis[i] for i in range(3))
    offset = tuple(loc[i] - torus_center[i] for i in range(3))
    dist = math.sqrt(sum(c * c for c in offset))
    on_axis = dist <= _CIRCLE_REVOLUTION_LENGTH_TOL
    if on_axis and perpendicular:
        return {
            'kind':   'sphere',
            'center': loc,
            'radius': rad,
            'bbox':   bbox,
        }
    if on_axis:
        return None
    return {
        'kind':         'torus',
        'center':       torus_center,
        'axis':         axis,
        'major_radius': dist,
        'minor_radius': rad,
        'bbox':         bbox,
    }

def other_circle_revolution_leftover_attrs(center, circle_axis, revolute_point,
                                           revolute_dir, radius, bbox=None):
    """``other`` leftover identity for a tilted-circle revolution.

    Named sphere / torus already refused (circle axis
    neither // nor ⟂ the pull). Do **not** invent a kind.
    Leftover fields are identity so two trims of one
    Offset wall still match. Offset-0 is the authored
    leftover. Opposite slab planes never take this path.
    Pure so the sandbox can pin the gate without OCC.
    """
    normal = _dir3(circle_axis)
    axis = _dir3(revolute_dir)
    if (normal is None or axis is None or center is None
            or revolute_point is None or radius is None):
        return None
    try:
        rad = float(radius)
        loc = tuple(float(c) for c in center)
        origin = tuple(float(c) for c in revolute_point)
    except (TypeError, ValueError):
        return None
    if rad <= 0.0 or len(loc) != 3 or len(origin) != 3:
        return None
    align = abs(sum(normal[i] * axis[i] for i in range(3)))
    if (abs(align - 1.0) <= _CIRCLE_REVOLUTION_AXIS_TOL
            or align <= _CIRCLE_REVOLUTION_AXIS_TOL):
        return None
    out = {
        'kind':        'other',
        'leftover':    'revolution',
        'center':      loc,
        'axis':        axis,
        'axis_point':  origin,
        'circle_axis': normal,
        'radius':      rad,
    }
    if bbox is not None:
        out['bbox'] = bbox
    return out

def _revolved_circle_as_analytic(surf, basis, bbox):
    """``sphere`` / ``torus`` dict from a SurfaceOfRevolution of a circle.

    Missing Circle / Axe / Axis wraps return ``None`` so the
    caller can fall through to ``other``.
    """
    try:
        circ = basis.Circle()
        loc = circ.Location()
        circle_axis = circ.Axis().Direction()
    except Exception:
        return None
    axe = None
    for name in ('Axe', 'Axis'):
        getter = getattr(surf, name, None)
        if not callable(getter):
            continue
        try:
            axe = getter()
        except Exception:
            continue
        if axe is not None:
            break
    if axe is None:
        return None
    try:
        ax_loc = axe.Location()
        ax_dir = axe.Direction()
        found = circle_revolution_analytic_attrs(
            (loc.X(), loc.Y(), loc.Z()),
            (circle_axis.X(), circle_axis.Y(), circle_axis.Z()),
            (ax_loc.X(), ax_loc.Y(), ax_loc.Z()),
            (ax_dir.X(), ax_dir.Y(), ax_dir.Z()),
            circ.Radius(),
            bbox,
        )
        if found is not None:
            return found
        return other_circle_revolution_leftover_attrs(
            (loc.X(), loc.Y(), loc.Z()),
            (circle_axis.X(), circle_axis.Y(), circle_axis.Z()),
            (ax_loc.X(), ax_loc.Y(), ax_loc.Z()),
            (ax_dir.X(), ax_dir.Y(), ax_dir.Z()),
            circ.Radius(),
            bbox,
        )
    except Exception:
        return None

#: Line vs revolution-axis must be this close to count as parallel
#: (cylinder) or this far from π/2 to count as a real cone.
_LINE_REVOLUTION_AXIS_TOL: float = 1e-6

#: Line-to-axis distance below this is "intersects / coincident" (mm).
_LINE_REVOLUTION_LENGTH_TOL: float = 1e-6

def _cross3(a, b):
    """3-vector cross product."""
    return (
        a[1] * b[2] - a[2] * b[1],
        a[2] * b[0] - a[0] * b[2],
        a[0] * b[1] - a[1] * b[0],
    )

def line_revolution_analytic_attrs(line_point, line_dir, revolute_point,
                                   revolute_dir, bbox=None):
    """Cylinder / cone attrs when a line is revolved about a line.

    A parallel offset generatrix is a cylinder (radius = the
    line-to-axis distance). An intersecting generatrix that is
    not parallel is a cone (apex at the intersection, half-angle
    the angle between the lines). A coincident line is
    degenerate and returns ``None``. A skew line is a
    hyperboloid and returns ``None``. A line through the apex
    perpendicular to the axis is a plane — do not invent one;
    returns ``None`` so the caller can fall through to
    ``other``. Opposite slab planes never take this path.
    Pure so the sandbox can pin the gate without OCC.
    """
    generatrix = _dir3(line_dir)
    axis = _dir3(revolute_dir)
    if (generatrix is None or axis is None or line_point is None
            or revolute_point is None):
        return None
    try:
        origin = tuple(float(c) for c in revolute_point)
        point = tuple(float(c) for c in line_point)
    except (TypeError, ValueError):
        return None
    if len(origin) != 3 or len(point) != 3:
        return None
    align = abs(sum(generatrix[i] * axis[i] for i in range(3)))
    parallel = abs(align - 1.0) <= _LINE_REVOLUTION_AXIS_TOL
    delta = tuple(point[i] - origin[i] for i in range(3))
    if parallel:
        cr = _cross3(delta, axis)
        dist = math.sqrt(sum(c * c for c in cr))
        if dist <= _LINE_REVOLUTION_LENGTH_TOL:
            return None
        return {
            'kind':   'cylinder',
            'point':  origin,
            'axis':   axis,
            'radius': dist,
            'bbox':   bbox,
        }
    cr = _cross3(generatrix, axis)
    cr_len = math.sqrt(sum(c * c for c in cr))
    if cr_len == 0.0:
        return None
    dist = abs(sum(delta[i] * cr[i] for i in range(3))) / cr_len
    if dist > _LINE_REVOLUTION_LENGTH_TOL:
        return None
    # Closest point on the axis is the apex (distance ≈ 0).
    # Line 1 (generatrix) P+s D1, line 2 (axis) Q+t D2; r = P-Q.
    # t = (D2·r - (D1·D2)(D1·r)) / (1 - (D1·D2)²) for unit dirs.
    b = sum(generatrix[i] * axis[i] for i in range(3))
    d = sum(generatrix[i] * delta[i] for i in range(3))
    e = sum(axis[i] * delta[i] for i in range(3))
    denom = 1.0 - b * b
    if abs(denom) <= _LINE_REVOLUTION_AXIS_TOL:
        return None
    t_axis = (e - b * d) / denom
    apex = tuple(origin[i] + t_axis * axis[i] for i in range(3))
    half_angle = math.acos(min(1.0, max(0.0, align)))
    if (half_angle <= _LINE_REVOLUTION_AXIS_TOL
            or abs(half_angle - 0.5 * math.pi) <= _LINE_REVOLUTION_AXIS_TOL):
        return None
    return {
        'kind':       'cone',
        'apex':       apex,
        'axis':       axis,
        'half_angle': half_angle,
        'bbox':       bbox,
    }

def _revolved_line_as_analytic(surf, basis, bbox):
    """``cylinder`` / ``cone`` / ``hyperboloid`` from a line revolution.

    A parallel offset is a cylinder. An intersecting
    generatrix is a cone. A tilted skew line is a
    hyperboloid leftover (Wave 167). Missing Line /
    Axe / Axis wraps return ``None`` so the caller
    can fall through to ``other``.
    """
    try:
        lin = basis.Line()
        loc = lin.Location()
        direction = lin.Direction()
    except Exception:
        return None
    axe = None
    for name in ('Axe', 'Axis'):
        getter = getattr(surf, name, None)
        if not callable(getter):
            continue
        try:
            axe = getter()
        except Exception:
            continue
        if axe is not None:
            break
    if axe is None:
        return None
    try:
        ax_loc = axe.Location()
        ax_dir = axe.Direction()
        found = line_revolution_analytic_attrs(
            (loc.X(), loc.Y(), loc.Z()),
            (direction.X(), direction.Y(), direction.Z()),
            (ax_loc.X(), ax_loc.Y(), ax_loc.Z()),
            (ax_dir.X(), ax_dir.Y(), ax_dir.Z()),
            bbox,
        )
        if found is not None:
            return found
        return line_revolution_hyperboloid_attrs(
            (loc.X(), loc.Y(), loc.Z()),
            (direction.X(), direction.Y(), direction.Z()),
            (ax_loc.X(), ax_loc.Y(), ax_loc.Z()),
            (ax_dir.X(), ax_dir.Y(), ax_dir.Z()),
            bbox,
        )
    except Exception:
        return None

def line_revolution_hyperboloid_attrs(line_point, line_dir, revolute_point,
                                      revolute_dir, bbox=None):
    """Hyperboloid attrs when a tilted skew line is revolved.

    A parallel offset is a cylinder — leave it on
    :func:`line_revolution_analytic_attrs`. An intersecting
    generatrix is a cone. A coincident line is degenerate.
    A perpendicular generatrix (the whole line sits in a
    plane ⟂ the axis) is a plane — do not invent one
    (plane-phantom 0). A tilted skew line is a
    hyperboloid of one sheet. Pure so the sandbox can
    pin the gate without OCC.
    """
    generatrix = _dir3(line_dir)
    axis = _dir3(revolute_dir)
    if (generatrix is None or axis is None or line_point is None
            or revolute_point is None):
        return None
    try:
        origin = tuple(float(c) for c in revolute_point)
        point = tuple(float(c) for c in line_point)
    except (TypeError, ValueError):
        return None
    if len(origin) != 3 or len(point) != 3:
        return None
    align = sum(generatrix[i] * axis[i] for i in range(3))
    if abs(abs(align) - 1.0) <= _LINE_REVOLUTION_AXIS_TOL:
        return None
    if abs(align) <= _LINE_REVOLUTION_AXIS_TOL:
        return None
    delta = tuple(point[i] - origin[i] for i in range(3))
    cr = _cross3(generatrix, axis)
    cr_len = math.sqrt(sum(c * c for c in cr))
    if cr_len == 0.0:
        return None
    dist = abs(sum(delta[i] * cr[i] for i in range(3))) / cr_len
    if dist <= _LINE_REVOLUTION_LENGTH_TOL:
        return None
    b = align
    d = sum(generatrix[i] * delta[i] for i in range(3))
    e = sum(axis[i] * delta[i] for i in range(3))
    denom = 1.0 - b * b
    if abs(denom) <= _LINE_REVOLUTION_AXIS_TOL:
        return None
    t_axis = (e - b * d) / denom
    throat = tuple(origin[i] + t_axis * axis[i] for i in range(3))
    out = {
        'kind':   'hyperboloid',
        'point':  throat,
        'axis':   axis,
        'radius': dist,
        'slant':  abs(align),
    }
    if bbox is not None:
        out['bbox'] = bbox
    return out

def offset_hyperboloid_attrs(basis, offset_mm, bbox=None):
    """Identity for Offset of a hyperboloid leftover.

    Wave 167: the offset of a hyperboloid is not another
    hyperboloid with a grown throat. Do **not** invent a
    grown radius. Identity is the basis hyperboloid +
    leftover offset. A collapsed branch
    (``radius + offset ≤ 0``) stays ``other``. A
    cylinder / cone / revolved-hyperbola basis returns
    ``None`` so those paths stay first-class. Opposite
    slab planes never take this path. Pure so the
    sandbox can pin the gate without OCC.
    """
    if not isinstance(basis, dict):
        return None
    if basis.get('kind') != 'hyperboloid':
        return None
    try:
        delta = float(offset_mm)
    except (TypeError, ValueError):
        return None
    # Offset-0 is the authored leftover, not a rebuild.
    # Wave 158 laptop ``b0a1ff41`` lost Housing.plane_0
    # when that swap replaced authored meridians.
    if abs(delta) <= _OFFSET_RADIUS_EPS_MM:
        return None
    axis = _dir3(basis.get('axis'))
    if axis is None or basis.get('point') is None:
        return None
    try:
        loc = tuple(float(c) for c in basis['point'])
        radius = float(basis['radius'])
        slant = float(basis['slant'])
    except (TypeError, ValueError, KeyError):
        return None
    if len(loc) != 3 or radius <= _OFFSET_RADIUS_EPS_MM:
        return None
    if radius + delta <= _OFFSET_RADIUS_EPS_MM:
        return None
    if (abs(slant) <= _LINE_REVOLUTION_AXIS_TOL
            or abs(abs(slant) - 1.0) <= _LINE_REVOLUTION_AXIS_TOL):
        return None
    out = {
        'kind':   'hyperboloid',
        'point':  loc,
        'axis':   axis,
        'radius': radius,
        'slant':  abs(slant),
        'offset': delta,
    }
    if bbox is not None:
        out['bbox'] = bbox
    elif basis.get('bbox') is not None:
        out['bbox'] = basis['bbox']
    return out

def _hyperboloid_handle_as_analytic(geom, bbox=None):
    """Attrs from a hyperboloid leftover, or ``None``.

    Wave 167: unwrap ``RectangularTrimmedSurface`` and
    classify a SurfaceOfRevolution of a tilted skew
    line. A parallel offset stays on the cylinder
    leftover. An intersecting generatrix stays on
    the cone leftover. A revolved-hyperbola curve
    stays on the #978 path. Not a redo of
    OffsetRevolvedHyperbolaLeftover (#978) or
    OffsetExtrudedHyperbolaLeftover (#974).
    """
    if geom is None:
        return None
    found = _geom_revolution_handle_as_analytic(geom, bbox)
    if found is None or found.get('kind') != 'hyperboloid':
        return None
    return found

def _offset_hyperboloid_handle_as_analytic(geom, bbox=None):
    """Attrs from Offset of a hyperboloid leftover, or ``None``.

    Wave 167: unwrap ``RectangularTrimmedSurface`` and read
    the ``Geom_OffsetSurface``. Classify the revolution
    basis as ``hyperboloid``, then keep the leftover
    offset as an identity field. Do **not** invent a
    grown throat — the offset of a hyperboloid is not
    a grown hyperboloid (plane-phantom 0 / Decision 9
    style: do not invent an analytic). A line-revolution
    leftover that is a cylinder or cone stays on the
    #922 / #944 / #956 path. A revolved-hyperbola
    leftover stays on the #978 path. An extruded-hyperbola
    leftover stays on the #974 path. A nested Offset
    wrap stays on the Wave 166 path. A collapsed branch
    stays ``other``. Opposite slab planes never take
    this path. Not a redo of OffsetNestedOffsetLeftover
    (#1053), OffsetLoftLeftover (#1047),
    OffsetPipeLeftover (#1040),
    OffsetCanalLeftover (#1035),
    OffsetBSplineSurfaceLeftover (#1028),
    OffsetBezierSurfaceLeftover (#1022),
    OffsetRevolvedHyperbolaLeftover (#978), or
    OffsetExtrudedHyperbolaLeftover (#974).
    """
    if geom is None:
        return None
    peeled = _peel_trimmed_surface(geom)
    offset_h = _downcast_offset_surface(peeled)
    if offset_h is not None:
        basis = _offset_basis_surface(offset_h)
        if basis is not None:
            hyper = _hyperboloid_handle_as_analytic(basis, bbox)
            if hyper is not None and hyper.get('kind') == 'hyperboloid':
                delta = _offset_distance(offset_h)
                if delta is None:
                    return None
                existing = 0.0
                try:
                    existing = float(hyper.get('offset') or 0.0)
                except (TypeError, ValueError):
                    existing = 0.0
                combined = delta + existing
                if abs(combined) <= _OFFSET_RADIUS_EPS_MM:
                    return None
                return offset_hyperboloid_attrs(hyper, combined, bbox)
            # Cylinder / cone / revolved-hyperbola leftovers stay first-class.
            if hyper is not None:
                return None
        return None
    # Sewn leftover write: revolution of a tilted skew line,
    # no Offset wrap. Fillet-survival identity.
    return _hyperboloid_handle_as_analytic(peeled, bbox)

def _line_revolution_leftover_kind(geom, bbox=None):
    """Kind of a line-revolution leftover, or ``None``.

    Peel RectangularTrimmed and Offset. A SurfaceOfRevolution
    of a line is a cylinder / cone / hyperboloid — not a
    canal or pipe. Parallel → cylinder. Intersecting →
    cone. A tilted skew line → hyperboloid (Wave 167).
    A revolved-hyperbola curve is #978 and is not this
    leftover. Canal / pipe Offset-iso sampling must not
    steal this leftover (laptop ``3dd75479``).
    """
    if geom is None:
        return None
    peeled = _peel_trimmed_surface(geom)
    target = peeled
    offset_h = _downcast_offset_surface(peeled)
    if offset_h is not None:
        basis = _offset_basis_surface(offset_h)
        if basis is not None:
            target = basis
    found = _geom_revolution_handle_as_analytic(target, bbox)
    if found is None:
        return None
    kind = found.get('kind')
    if kind in ('cylinder', 'cone', 'hyperboloid'):
        return kind
    return None

def _parab_symmetry_dir(parab):
    """Axis-of-symmetry direction of a ``gp_Parab``, or ``None``."""
    if parab is None:
        return None
    getter = getattr(parab, 'Axis', None)
    if callable(getter):
        try:
            ax = getter()
            d = ax.Direction()
            return (float(d.X()), float(d.Y()), float(d.Z()))
        except Exception:
            pass
    pos = getattr(parab, 'Position', None)
    if callable(pos):
        try:
            ax2 = pos()
            d = ax2.Direction()
            return (float(d.X()), float(d.Y()), float(d.Z()))
        except Exception:
            pass
    return None

def parabola_revolution_paraboloid_attrs(vertex, parab_axis, revolute_point,
                                         revolute_dir, focal, bbox=None):
    """Paraboloid attrs when an on-axis parabola is revolved.

    Vertex on the pull and symmetry // the pull is a
    circular paraboloid of revolution. An off-axis
    parabola is ``revolved_parabola`` — leave it on
    :func:`_revolved_parabola_attrs` / #993. A symmetry
    axis that is not parallel to the pull stays on
    that path. A collapsed / missing focal returns
    ``None``. Opposite slab planes never take this
    path. Pure so the sandbox can pin the gate
    without OCC.
    """
    axis = _dir3(revolute_dir)
    symmetry = _dir3(parab_axis)
    if (axis is None or symmetry is None or vertex is None
            or revolute_point is None or focal is None):
        return None
    try:
        foc = float(focal)
        loc = tuple(float(c) for c in vertex)
        origin = tuple(float(c) for c in revolute_point)
    except (TypeError, ValueError):
        return None
    if foc <= _OFFSET_RADIUS_EPS_MM or len(loc) != 3 or len(origin) != 3:
        return None
    align = abs(sum(symmetry[i] * axis[i] for i in range(3)))
    if abs(align - 1.0) > _LINE_REVOLUTION_AXIS_TOL:
        return None
    delta = tuple(loc[i] - origin[i] for i in range(3))
    cr = _cross3(delta, axis)
    dist = math.sqrt(sum(c * c for c in cr))
    if dist > _LINE_REVOLUTION_LENGTH_TOL:
        return None
    along = sum(delta[i] * axis[i] for i in range(3))
    point = tuple(origin[i] + along * axis[i] for i in range(3))
    out = {
        'kind':  'paraboloid',
        'point': point,
        'axis':  axis,
        'focal': foc,
    }
    if bbox is not None:
        out['bbox'] = bbox
    return out

def offset_paraboloid_attrs(basis, offset_mm, bbox=None):
    """Identity for Offset of a paraboloid leftover.

    Wave 168: the offset of a paraboloid is not another
    paraboloid with a grown focal. Do **not** invent a
    grown focal. Identity is the basis paraboloid +
    leftover offset. A collapsed branch
    (``focal + offset ≤ 0``) stays ``other``. An
    off-axis revolved-parabola basis returns ``None``
    so #993 stays first-class. A hyperboloid /
    cylinder / cone basis returns ``None`` so those
    paths stay first-class. Opposite slab planes
    never take this path. Pure so the sandbox can
    pin the gate without OCC.
    """
    if not isinstance(basis, dict):
        return None
    if basis.get('kind') != 'paraboloid':
        return None
    try:
        delta = float(offset_mm)
    except (TypeError, ValueError):
        return None
    # Offset-0 is the authored leftover, not a rebuild.
    # Wave 158 laptop ``b0a1ff41`` lost Housing.plane_0
    # when that swap replaced authored meridians.
    if abs(delta) <= _OFFSET_RADIUS_EPS_MM:
        return None
    axis = _dir3(basis.get('axis'))
    if axis is None or basis.get('point') is None:
        return None
    try:
        loc = tuple(float(c) for c in basis['point'])
        foc = float(basis['focal'])
    except (TypeError, ValueError, KeyError):
        return None
    if len(loc) != 3 or foc <= _OFFSET_RADIUS_EPS_MM:
        return None
    if foc + delta <= _OFFSET_RADIUS_EPS_MM:
        return None
    out = {
        'kind':   'paraboloid',
        'point':  loc,
        'axis':   axis,
        'focal':  foc,
        'offset': delta,
    }
    if bbox is not None:
        out['bbox'] = bbox
    elif basis.get('bbox') is not None:
        out['bbox'] = basis['bbox']
    return out

def _paraboloid_handle_as_analytic(geom, bbox=None):
    """Attrs from a paraboloid leftover, or ``None``.

    Wave 168: unwrap ``RectangularTrimmedSurface`` and
    classify a SurfaceOfRevolution of an on-axis
    parabola. An off-axis parabola stays on the
    #993 leftover. A line-revolution leftover stays
    on the cylinder / cone / hyperboloid path. Not
    a redo of OffsetRevolvedParabolaLeftover (#993)
    or OffsetExtrudedParabolaLeftover (#987).
    """
    if geom is None:
        return None
    found = _geom_revolution_handle_as_analytic(geom, bbox)
    if found is None or found.get('kind') != 'paraboloid':
        return None
    return found

def _offset_paraboloid_handle_as_analytic(geom, bbox=None):
    """Attrs from Offset of a paraboloid leftover, or ``None``.

    Wave 168: unwrap ``RectangularTrimmedSurface`` and read
    the ``Geom_OffsetSurface``. Classify the revolution
    basis as ``paraboloid``, then keep the leftover
    offset as an identity field. Do **not** invent a
    grown focal — the offset of a paraboloid is not
    a grown paraboloid (plane-phantom 0 / Decision 9
    style: do not invent an analytic). An off-axis
    parabola leftover stays on the #993 path. A
    line-revolution leftover that is a cylinder,
    cone, or hyperboloid stays on the #922 / #944 /
    #956 / #1059 path. A revolved-hyperbola leftover
    stays on the #978 path. An extruded-parabola
    leftover stays on the #987 path. A nested Offset
    wrap stays on the Wave 166 path. A collapsed
    branch stays ``other``. Opposite slab planes
    never take this path. Not a redo of
    OffsetHyperboloidLeftover (#1059),
    OffsetNestedOffsetLeftover (#1053),
    OffsetLoftLeftover (#1047),
    OffsetPipeLeftover (#1040),
    OffsetCanalLeftover (#1035),
    OffsetBSplineSurfaceLeftover (#1028),
    OffsetBezierSurfaceLeftover (#1022),
    OffsetRevolvedParabolaLeftover (#993), or
    OffsetExtrudedParabolaLeftover (#987).
    """
    if geom is None:
        return None
    peeled = _peel_trimmed_surface(geom)
    offset_h = _downcast_offset_surface(peeled)
    if offset_h is not None:
        basis = _offset_basis_surface(offset_h)
        if basis is not None:
            para = _paraboloid_handle_as_analytic(basis, bbox)
            if para is not None and para.get('kind') == 'paraboloid':
                delta = _offset_distance(offset_h)
                if delta is None:
                    return None
                existing = 0.0
                try:
                    existing = float(para.get('offset') or 0.0)
                except (TypeError, ValueError):
                    existing = 0.0
                combined = delta + existing
                if abs(combined) <= _OFFSET_RADIUS_EPS_MM:
                    return None
                return offset_paraboloid_attrs(para, combined, bbox)
            # Off-axis / line-revolution leftovers stay first-class.
            if para is not None:
                return None
        return None
    # Sewn leftover write: revolution of an on-axis
    # parabola, no Offset wrap. Fillet-survival identity.
    return _paraboloid_handle_as_analytic(peeled, bbox)

def _parabola_revolution_leftover_kind(geom, bbox=None):
    """Kind of a parabola-revolution leftover, or ``None``.

    Peel RectangularTrimmed and Offset. A SurfaceOfRevolution
    of a parabola is a paraboloid (on-axis, Wave 168) or
    revolved_parabola (off-axis, #993) — not a canal or
    pipe. Canal / pipe Offset-iso sampling must not steal
    this leftover (laptop ``3dd75479``).
    """
    if geom is None:
        return None
    peeled = _peel_trimmed_surface(geom)
    target = peeled
    offset_h = _downcast_offset_surface(peeled)
    if offset_h is not None:
        basis = _offset_basis_surface(offset_h)
        if basis is not None:
            target = basis
    found = _geom_revolution_handle_as_analytic(target, bbox)
    if found is None:
        return None
    kind = found.get('kind')
    if kind in ('paraboloid', 'revolved_parabola'):
        return kind
    return None

def ellipse_revolution_ellipsoid_attrs(center, major_dir, minor_dir,
                                       revolute_point, revolute_dir,
                                       major, minor, bbox=None):
    """Ellipsoid attrs when an on-axis ellipse is revolved.

    Centre on the pull and major or minor // the pull is
    an ellipsoid of revolution. An off-axis ellipse is
    ``revolved_ellipse`` — leave it on
    :func:`_revolved_ellipse_attrs` / #967. A tilted
    ellipse (neither axis // the pull) stays on that
    path. A collapsed / missing semi-axis returns
    ``None``. Opposite slab planes never take this
    path. Pure so the sandbox can pin the gate
    without OCC.
    """
    axis = _dir3(revolute_dir)
    major_u = _dir3(major_dir)
    minor_u = _dir3(minor_dir)
    if (axis is None or major_u is None or center is None
            or revolute_point is None or major is None or minor is None):
        return None
    try:
        r_maj = float(major)
        r_min = float(minor)
        loc = tuple(float(c) for c in center)
        origin = tuple(float(c) for c in revolute_point)
    except (TypeError, ValueError):
        return None
    if (r_maj <= _OFFSET_RADIUS_EPS_MM or r_min <= _OFFSET_RADIUS_EPS_MM
            or len(loc) != 3 or len(origin) != 3):
        return None
    major_align = abs(sum(major_u[i] * axis[i] for i in range(3)))
    minor_align = 0.0
    if minor_u is not None:
        minor_align = abs(sum(minor_u[i] * axis[i] for i in range(3)))
    axial = (abs(major_align - 1.0) <= _LINE_REVOLUTION_AXIS_TOL
             or abs(minor_align - 1.0) <= _LINE_REVOLUTION_AXIS_TOL)
    if not axial:
        return None
    delta = tuple(loc[i] - origin[i] for i in range(3))
    cr = _cross3(delta, axis)
    dist = math.sqrt(sum(c * c for c in cr))
    if dist > _LINE_REVOLUTION_LENGTH_TOL:
        return None
    along = sum(delta[i] * axis[i] for i in range(3))
    point = tuple(origin[i] + along * axis[i] for i in range(3))
    out = {
        'kind':      'ellipsoid',
        'center':    point,
        'axis':      axis,
        'major_dir': major_u,
        'major':     r_maj,
        'minor':     r_min,
    }
    if bbox is not None:
        out['bbox'] = bbox
    return out

def offset_ellipsoid_attrs(basis, offset_mm, bbox=None):
    """Identity for Offset of an ellipsoid leftover.

    Wave 169: the offset of an ellipsoid is not another
    ellipsoid with grown major / minor. Do **not** invent
    grown semi-axes. Identity is the basis ellipsoid +
    leftover offset. A collapsed branch
    (``min(major, minor) + offset ≤ 0``) stays ``other``.
    An off-axis revolved-ellipse basis returns ``None``
    so #967 stays first-class. A paraboloid /
    hyperboloid / cylinder / cone basis returns ``None``
    so those paths stay first-class. Opposite slab
    planes never take this path. Pure so the sandbox
    can pin the gate without OCC.
    """
    if not isinstance(basis, dict):
        return None
    if basis.get('kind') != 'ellipsoid':
        return None
    try:
        delta = float(offset_mm)
    except (TypeError, ValueError):
        return None
    # Offset-0 is the authored leftover, not a rebuild.
    # Wave 158 laptop ``b0a1ff41`` lost Housing.plane_0
    # when that swap replaced authored meridians.
    if abs(delta) <= _OFFSET_RADIUS_EPS_MM:
        return None
    axis = _dir3(basis.get('axis'))
    major_dir = _dir3(basis.get('major_dir'))
    if axis is None or basis.get('center') is None:
        return None
    if major_dir is None:
        return None
    try:
        loc = tuple(float(c) for c in basis['center'])
        r_maj = float(basis['major'])
        r_min = float(basis['minor'])
    except (TypeError, ValueError, KeyError):
        return None
    if (len(loc) != 3 or r_maj <= _OFFSET_RADIUS_EPS_MM
            or r_min <= _OFFSET_RADIUS_EPS_MM):
        return None
    if min(r_maj, r_min) + delta <= _OFFSET_RADIUS_EPS_MM:
        return None
    out = {
        'kind':      'ellipsoid',
        'center':    loc,
        'axis':      axis,
        'major_dir': major_dir,
        'major':     r_maj,
        'minor':     r_min,
        'offset':    delta,
    }
    if bbox is not None:
        out['bbox'] = bbox
    elif basis.get('bbox') is not None:
        out['bbox'] = basis['bbox']
    return out

def _ellipsoid_handle_as_analytic(geom, bbox=None):
    """Attrs from an ellipsoid leftover, or ``None``.

    Wave 169: unwrap ``RectangularTrimmedSurface`` and
    classify a SurfaceOfRevolution of an on-axis
    ellipse. An off-axis ellipse stays on the
    #967 leftover. A line-revolution leftover stays
    on the cylinder / cone / hyperboloid path. A
    paraboloid leftover stays on Wave 168. Not
    a redo of OffsetRevolvedEllipseLeftover (#967)
    or OffsetExtrudedEllipseLeftover (#962).
    """
    if geom is None:
        return None
    found = _geom_revolution_handle_as_analytic(geom, bbox)
    if found is None or found.get('kind') != 'ellipsoid':
        return None
    return found

def _offset_ellipsoid_handle_as_analytic(geom, bbox=None):
    """Attrs from Offset of an ellipsoid leftover, or ``None``.

    Wave 169: unwrap ``RectangularTrimmedSurface`` and read
    the ``Geom_OffsetSurface``. Classify the revolution
    basis as ``ellipsoid``, then keep the leftover
    offset as an identity field. Do **not** invent
    grown major / minor — the offset of an ellipsoid
    is not a grown ellipsoid (plane-phantom 0 /
    Decision 9 style: do not invent an analytic). An
    off-axis ellipse leftover stays on the #967 path.
    A line-revolution leftover that is a cylinder,
    cone, or hyperboloid stays on the #922 / #944 /
    #956 / #1059 path. A paraboloid leftover stays
    on the #1065 path. A revolved-hyperbola leftover
    stays on the #978 path. A nested Offset wrap
    stays on the Wave 166 path. A collapsed branch
    stays ``other``. Opposite slab planes never take
    this path. Not a redo of
    OffsetParaboloidLeftover (#1065),
    OffsetHyperboloidLeftover (#1059),
    OffsetNestedOffsetLeftover (#1053),
    OffsetLoftLeftover (#1047),
    OffsetPipeLeftover (#1040),
    OffsetCanalLeftover (#1035),
    OffsetBSplineSurfaceLeftover (#1028),
    OffsetBezierSurfaceLeftover (#1022),
    OffsetRevolvedEllipseLeftover (#967), or
    OffsetExtrudedEllipseLeftover (#962).
    """
    if geom is None:
        return None
    peeled = _peel_trimmed_surface(geom)
    offset_h = _downcast_offset_surface(peeled)
    if offset_h is not None:
        basis = _offset_basis_surface(offset_h)
        if basis is not None:
            ell = _ellipsoid_handle_as_analytic(basis, bbox)
            if ell is not None and ell.get('kind') == 'ellipsoid':
                delta = _offset_distance(offset_h)
                if delta is None:
                    return None
                existing = 0.0
                try:
                    existing = float(ell.get('offset') or 0.0)
                except (TypeError, ValueError):
                    existing = 0.0
                combined = delta + existing
                if abs(combined) <= _OFFSET_RADIUS_EPS_MM:
                    return None
                return offset_ellipsoid_attrs(ell, combined, bbox)
            # Off-axis / line-revolution leftovers stay first-class.
            if ell is not None:
                return None
        return None
    # Sewn leftover write: revolution of an on-axis
    # ellipse, no Offset wrap. Fillet-survival identity.
    return _ellipsoid_handle_as_analytic(peeled, bbox)

def _ellipse_revolution_leftover_kind(geom, bbox=None):
    """Kind of an ellipse-revolution leftover, or ``None``.

    Peel RectangularTrimmed and Offset. A SurfaceOfRevolution
    of an ellipse is an ellipsoid (on-axis, Wave 169) or
    revolved_ellipse (off-axis, #967) — not a canal or
    pipe. Canal / pipe Offset-iso sampling must not steal
    this leftover (laptop ``3dd75479``).
    """
    if geom is None:
        return None
    peeled = _peel_trimmed_surface(geom)
    target = peeled
    offset_h = _downcast_offset_surface(peeled)
    if offset_h is not None:
        basis = _offset_basis_surface(offset_h)
        if basis is not None:
            target = basis
    found = _geom_revolution_handle_as_analytic(target, bbox)
    if found is None:
        return None
    kind = found.get('kind')
    if kind in ('ellipsoid', 'revolved_ellipse'):
        return kind
    return None

def hyperbolic_paraboloid_attrs(poles, bbox=None):
    """Identity dict for a hyperbolic-paraboloid leftover, or ``None``.

    Wave 170: a bilinear saddle (degree 1×1, 2×2 poles)
    that is not a plane and not a ruled extrusion. Do
    **not** invent grown poles. A planar patch returns
    ``None`` so #947 / #896 stay first-class. A ruled
    extrusion returns ``None`` so #999 stays first-class.
    A degree-2 dish returns ``None`` so #1022 stays
    first-class. ``center`` is the bilinear midpoint.
    ``major_dir`` is first-row first→last. ``span`` is
    the max pole distance from the centre — the collapse
    size for an inward offset. Pure so the sandbox can
    pin the gate without OCC.
    """
    parsed = _parse_bezier_surface_poles(poles)
    if parsed is None:
        return None
    n_v = len(parsed)
    n_u = len(parsed[0])
    if n_u != 2 or n_v != 2:
        return None
    if _bezier_surface_poles_are_planar(parsed):
        return None
    if _bezier_surface_poles_are_extrusion(parsed):
        return None
    center = tuple(
        0.25 * sum(parsed[j][i][k] for j in range(2) for i in range(2))
        for k in range(3))
    chord = tuple(parsed[0][1][i] - parsed[0][0][i] for i in range(3))
    major_dir = _dir3(chord)
    if major_dir is None:
        nxt = tuple(parsed[1][0][i] - parsed[0][0][i] for i in range(3))
        major_dir = _dir3(nxt)
    if major_dir is None:
        return None
    span = 0.0
    for row in parsed:
        for pole in row:
            dist = math.sqrt(sum((pole[i] - center[i]) ** 2 for i in range(3)))
            if dist > span:
                span = dist
    if span <= _OFFSET_RADIUS_EPS_MM:
        return None
    out = {
        'kind':      'hyperbolic_paraboloid',
        'center':    center,
        'major_dir': major_dir,
        'poles':     parsed,
        'span':      span,
    }
    if bbox is not None:
        out['bbox'] = bbox
    return out

def offset_hyperbolic_paraboloid_attrs(basis, offset_mm, bbox=None):
    """Identity for Offset of a hyperbolic-paraboloid leftover.

    Wave 170: the offset of a hyperbolic paraboloid is
    not another hyperbolic paraboloid with grown poles.
    Do **not** invent grown poles. Identity is the basis
    leftover + leftover offset. A collapsed branch
    (``span + offset ≤ 0``) stays ``other``. Offset-0
    is the authored leftover, not a rebuild — Wave 158
    laptop ``b0a1ff41`` lost ``Housing.plane_0``. A
    degree-2 dish / plane / extrusion / hyperboloid /
    paraboloid / ellipsoid basis returns ``None`` so
    those paths stay first-class. Opposite slab planes
    never take this path. Pure so the sandbox can pin
    the gate without OCC.
    """
    if not isinstance(basis, dict):
        return None
    if basis.get('kind') != 'hyperbolic_paraboloid':
        return None
    try:
        delta = float(offset_mm)
    except (TypeError, ValueError):
        return None
    if abs(delta) <= _OFFSET_RADIUS_EPS_MM:
        return None
    built = hyperbolic_paraboloid_attrs(basis.get('poles'), bbox)
    if built is None:
        return None
    try:
        span = float(built.get('span') or 0.0)
    except (TypeError, ValueError):
        return None
    if span + delta <= _OFFSET_RADIUS_EPS_MM:
        return None
    out = dict(built)
    out['offset'] = delta
    if bbox is not None:
        out['bbox'] = bbox
    elif basis.get('bbox') is not None:
        out['bbox'] = basis['bbox']
    return out

def _hyperbolic_paraboloid_handle_as_analytic(geom, bbox=None):
    """Attrs from a hyperbolic-paraboloid leftover, or ``None``.

    Wave 170: unwrap ``RectangularTrimmedSurface`` and
    classify a bilinear saddle (BezierSurface or a
    single-span BSplineSurface of the same poles). A
    planar patch stays on the #947 / #896 path. A
    ruled extrusion stays on the #999 path. A degree-2
    dish stays on the #1022 path. Not a redo of
    OffsetBezierSurfaceLeftover (#1022) or
    OffsetExtrudedBezierLeftover (#999).
    """
    if geom is None:
        return None
    found = _bezier_surface_identity(geom)
    if found is None:
        return None
    poles, _weights, du, dv = found
    if du != 1 or dv != 1:
        return None
    return hyperbolic_paraboloid_attrs(poles, bbox)

def _offset_hyperbolic_paraboloid_handle_as_analytic(geom, bbox=None):
    """Attrs from Offset of a hyperbolic-paraboloid leftover, or ``None``.

    Wave 170: unwrap ``RectangularTrimmedSurface`` and read
    the ``Geom_OffsetSurface``. Classify the basis as
    ``hyperbolic_paraboloid``, then keep the leftover
    offset as an identity field. Do **not** invent
    grown poles — the offset of a hyperbolic paraboloid
    is not a grown hyperbolic paraboloid (plane-phantom
    0 / Decision 9 style: do not invent an analytic).
    A planar patch stays on the #947 / #896 path. A
    ruled extrusion stays on the #999 path. A degree-2
    dish stays on the #1022 path. A nested Offset wrap
    stays on the Wave 166 path. A collapsed branch
    stays ``other``. Opposite slab planes never take
    this path. Not a redo of
    OffsetEllipsoidLeftover (#1071),
    OffsetParaboloidLeftover (#1065),
    OffsetHyperboloidLeftover (#1059),
    OffsetNestedOffsetLeftover (#1053),
    OffsetLoftLeftover (#1047),
    OffsetPipeLeftover (#1040),
    OffsetCanalLeftover (#1035),
    OffsetBSplineSurfaceLeftover (#1028),
    OffsetBezierSurfaceLeftover (#1022),
    OffsetRevolvedHyperbolaLeftover (#978), or
    OffsetExtrudedHyperbolaLeftover (#974).
    """
    if geom is None:
        return None
    peeled = _peel_trimmed_surface(geom)
    offset_h = _downcast_offset_surface(peeled)
    if offset_h is not None:
        basis = _offset_basis_surface(offset_h)
        if basis is not None:
            leftover = _hyperbolic_paraboloid_handle_as_analytic(basis, bbox)
            if (leftover is not None
                    and leftover.get('kind') == 'hyperbolic_paraboloid'):
                delta = _offset_distance(offset_h)
                if delta is None:
                    return None
                existing = 0.0
                try:
                    existing = float(leftover.get('offset') or 0.0)
                except (TypeError, ValueError):
                    existing = 0.0
                combined = delta + existing
                if abs(combined) <= _OFFSET_RADIUS_EPS_MM:
                    return None
                return offset_hyperbolic_paraboloid_attrs(
                    leftover, combined, bbox)
            if leftover is not None:
                return None
        return None
    # Sewn leftover write: bilinear saddle, no Offset wrap.
    return _hyperbolic_paraboloid_handle_as_analytic(peeled, bbox)

def _hyperbolic_paraboloid_leftover_kind(geom, bbox=None):
    """Kind of a hyperbolic-paraboloid leftover, or ``None``.

    Peel RectangularTrimmed and Offset. A bilinear saddle
    is ``hyperbolic_paraboloid`` — not a canal, pipe, or
    generic bezier dish. Canal / pipe Offset-iso
    sampling must not steal this leftover (laptop
    ``3dd75479``).
    """
    if geom is None:
        return None
    found = _hyperbolic_paraboloid_handle_as_analytic(geom, bbox)
    if found is None:
        found = _offset_hyperbolic_paraboloid_handle_as_analytic(geom, bbox)
    if found is None:
        return None
    kind = found.get('kind')
    if kind == 'hyperbolic_paraboloid':
        return kind
    return None

def _bezier_constant_second_diff(poles, along_u=True, eps=1e-9):
    """Constant second-difference vector along one parameter, or ``None``.

    Wave 171: an elliptic paraboloid leftover is a
    degree 2×2 patch whose second differences do not
    change along the other parameter. A generic dish
    (#1022) has a second difference that varies.
    """
    n_v = len(poles)
    n_u = len(poles[0])
    if along_u:
        if n_u != 3:
            return None
        first = None
        for j in range(n_v):
            d2 = tuple(
                poles[j][0][k] - 2.0 * poles[j][1][k] + poles[j][2][k]
                for k in range(3))
            if first is None:
                first = d2
                continue
            delta = tuple(d2[k] - first[k] for k in range(3))
            if sum(c * c for c in delta) > eps * eps:
                return None
        return first
    if n_v != 3:
        return None
    first = None
    for i in range(n_u):
        d2 = tuple(
            poles[0][i][k] - 2.0 * poles[1][i][k] + poles[2][i][k]
            for k in range(3))
        if first is None:
            first = d2
            continue
        delta = tuple(d2[k] - first[k] for k in range(3))
        if sum(c * c for c in delta) > eps * eps:
            return None
    return first

def _bezier22_eval(poles, u, v):
    """Point on a degree 2×2 Bezier patch at ``(u, v)``."""
    ou, ov = 1.0 - u, 1.0 - v
    bu = (ou * ou, 2.0 * u * ou, u * u)
    bv = (ov * ov, 2.0 * v * ov, v * v)
    pt = [0.0, 0.0, 0.0]
    for j in range(3):
        for i in range(3):
            w = bu[i] * bv[j]
            for k in range(3):
                pt[k] += w * poles[j][i][k]
    return tuple(pt)

def _poles_are_elliptic_paraboloid(poles, eps=1e-9):
    """True when 3×3 poles are an elliptic-paraboloid leftover.

    Constant second differences, parallel, same sign.
    Opposite-sign second differences are a hyperbolic
    paraboloid (stay on #1077 / #1022). A vanishing
    second difference is a cylinder leftover. A
    varying second difference is the Wave 161 dish.
    A planar patch / ruled extrusion is not this
    leftover. Pure so the sandbox can pin the gate.
    """
    if len(poles) != 3 or len(poles[0]) != 3:
        return False
    if _bezier_surface_poles_are_planar(poles, eps):
        return False
    # Do not call ``_bezier_surface_poles_are_extrusion``:
    # an elliptic paraboloid is a translational surface
    # (parabola along a parabola). A true ruled extrusion
    # has a vanishing second difference and is refused
    # below. #999 stays first-class that way.
    d2u = _bezier_constant_second_diff(poles, along_u=True, eps=eps)
    d2v = _bezier_constant_second_diff(poles, along_u=False, eps=eps)
    if d2u is None or d2v is None:
        return False
    nu = math.sqrt(sum(c * c for c in d2u))
    nv = math.sqrt(sum(c * c for c in d2v))
    if nu <= eps or nv <= eps:
        return False
    cross = (
        d2u[1] * d2v[2] - d2u[2] * d2v[1],
        d2u[2] * d2v[0] - d2u[0] * d2v[2],
        d2u[0] * d2v[1] - d2u[1] * d2v[0],
    )
    if math.sqrt(sum(c * c for c in cross)) > eps * max(1.0, nu * nv):
        return False
    # Same sign → elliptic. Opposite sign is a saddle.
    if sum(d2u[k] * d2v[k] for k in range(3)) <= eps * nu * nv:
        return False
    return True

def elliptic_paraboloid_attrs(poles, bbox=None):
    """Identity dict for an elliptic-paraboloid leftover, or ``None``.

    Wave 171: a degree 2×2 dish (3×3 poles) whose
    second differences are constant, parallel, and
    same-sign. Do **not** invent grown poles. A
    bilinear saddle returns ``None`` so #1077 stays
    first-class. A revolution paraboloid is not this
    path. A planar patch returns ``None`` so #947 /
    #896 stay first-class. A ruled extrusion returns
    ``None`` so #999 stays first-class. A generic
    degree-2 dish returns ``None`` so #1022 stays
    first-class. ``center`` is the Bezier midpoint.
    ``axis`` is the second-difference direction.
    ``major_dir`` is first-row first→last. ``span``
    is the max pole distance from the centre — the
    collapse size for an inward offset. Pure so the
    sandbox can pin the gate without OCC.
    """
    parsed = _parse_bezier_surface_poles(poles)
    if parsed is None:
        return None
    if len(parsed) != 3 or len(parsed[0]) != 3:
        return None
    if not _poles_are_elliptic_paraboloid(parsed):
        return None
    d2u = _bezier_constant_second_diff(parsed, along_u=True)
    axis = _dir3(d2u)
    if axis is None:
        return None
    center = _bezier22_eval(parsed, 0.5, 0.5)
    chord = tuple(parsed[0][-1][i] - parsed[0][0][i] for i in range(3))
    major_dir = _dir3(chord)
    if major_dir is None:
        nxt = tuple(parsed[-1][0][i] - parsed[0][0][i] for i in range(3))
        major_dir = _dir3(nxt)
    if major_dir is None:
        return None
    span = 0.0
    for row in parsed:
        for pole in row:
            dist = math.sqrt(sum((pole[i] - center[i]) ** 2 for i in range(3)))
            if dist > span:
                span = dist
    if span <= _OFFSET_RADIUS_EPS_MM:
        return None
    out = {
        'kind':      'elliptic_paraboloid',
        'center':    center,
        'axis':      axis,
        'major_dir': major_dir,
        'poles':     parsed,
        'span':      span,
    }
    if bbox is not None:
        out['bbox'] = bbox
    return out

def offset_elliptic_paraboloid_attrs(basis, offset_mm, bbox=None):
    """Identity for Offset of an elliptic-paraboloid leftover.

    Wave 171: the offset of an elliptic paraboloid is
    not another elliptic paraboloid with grown poles.
    Do **not** invent grown poles. Identity is the basis
    leftover + leftover offset. A collapsed branch
    (``span + offset ≤ 0``) stays ``other``. Offset-0
    is the authored leftover, not a rebuild — Wave 158
    laptop ``b0a1ff41`` lost ``Housing.plane_0``. A
    bilinear saddle / revolution paraboloid / generic
    dish / plane / extrusion / hyperboloid / ellipsoid
    basis returns ``None`` so those paths stay
    first-class. Opposite slab planes never take this
    path. Pure so the sandbox can pin the gate without
    OCC.
    """
    if not isinstance(basis, dict):
        return None
    if basis.get('kind') != 'elliptic_paraboloid':
        return None
    try:
        delta = float(offset_mm)
    except (TypeError, ValueError):
        return None
    if abs(delta) <= _OFFSET_RADIUS_EPS_MM:
        return None
    built = elliptic_paraboloid_attrs(basis.get('poles'), bbox)
    if built is None:
        return None
    try:
        span = float(built.get('span') or 0.0)
    except (TypeError, ValueError):
        return None
    if span + delta <= _OFFSET_RADIUS_EPS_MM:
        return None
    out = dict(built)
    out['offset'] = delta
    if bbox is not None:
        out['bbox'] = bbox
    elif basis.get('bbox') is not None:
        out['bbox'] = basis['bbox']
    return out

def _elliptic_paraboloid_handle_as_analytic(geom, bbox=None):
    """Attrs from an elliptic-paraboloid leftover, or ``None``.

    Wave 171: unwrap ``RectangularTrimmedSurface`` and
    classify a degree 2×2 elliptic paraboloid
    (BezierSurface or a single-span BSplineSurface of
    the same poles). A bilinear saddle stays on the
    #1077 path. A revolution paraboloid stays on the
    #1065 path. A planar patch stays on the #947 /
    #896 path. A ruled extrusion stays on the #999
    path. A generic degree-2 dish stays on the #1022
    path. Not a redo of OffsetBezierSurfaceLeftover
    (#1022), OffsetParaboloidLeftover (#1065), or
    OffsetHyperbolicParaboloidLeftover (#1077).
    """
    if geom is None:
        return None
    found = _bezier_surface_identity(geom)
    if found is None:
        return None
    poles, _weights, du, dv = found
    if du != 2 or dv != 2:
        return None
    return elliptic_paraboloid_attrs(poles, bbox)

def _offset_elliptic_paraboloid_handle_as_analytic(geom, bbox=None):
    """Attrs from Offset of an elliptic-paraboloid leftover, or ``None``.

    Wave 171: unwrap ``RectangularTrimmedSurface`` and read
    the ``Geom_OffsetSurface``. Classify the basis as
    ``elliptic_paraboloid``, then keep the leftover
    offset as an identity field. Do **not** invent
    grown poles — the offset of an elliptic paraboloid
    is not a grown elliptic paraboloid (plane-phantom
    0 / Decision 9 style: do not invent an analytic).
    A bilinear saddle stays on the #1077 path. A
    revolution paraboloid stays on the #1065 path. A
    planar patch stays on the #947 / #896 path. A
    ruled extrusion stays on the #999 path. A generic
    degree-2 dish stays on the #1022 path. A nested
    Offset wrap stays on the Wave 166 path. A
    collapsed branch stays ``other``. Opposite slab
    planes never take this path. Not a redo of
    OffsetHyperbolicParaboloidLeftover (#1077),
    OffsetEllipsoidLeftover (#1071),
    OffsetParaboloidLeftover (#1065),
    OffsetHyperboloidLeftover (#1059),
    OffsetNestedOffsetLeftover (#1053),
    OffsetLoftLeftover (#1047),
    OffsetPipeLeftover (#1040),
    OffsetCanalLeftover (#1035),
    OffsetBSplineSurfaceLeftover (#1028),
    OffsetBezierSurfaceLeftover (#1022),
    OffsetRevolvedParabolaLeftover (#993), or
    OffsetExtrudedParabolaLeftover (#987).
    """
    if geom is None:
        return None
    peeled = _peel_trimmed_surface(geom)
    offset_h = _downcast_offset_surface(peeled)
    if offset_h is not None:
        basis = _offset_basis_surface(offset_h)
        if basis is not None:
            leftover = _elliptic_paraboloid_handle_as_analytic(basis, bbox)
            if (leftover is not None
                    and leftover.get('kind') == 'elliptic_paraboloid'):
                delta = _offset_distance(offset_h)
                if delta is None:
                    return None
                existing = 0.0
                try:
                    existing = float(leftover.get('offset') or 0.0)
                except (TypeError, ValueError):
                    existing = 0.0
                combined = delta + existing
                if abs(combined) <= _OFFSET_RADIUS_EPS_MM:
                    return None
                return offset_elliptic_paraboloid_attrs(
                    leftover, combined, bbox)
            if leftover is not None:
                return None
        return None
    # Sewn leftover write: degree-2 elliptic paraboloid,
    # no Offset wrap.
    return _elliptic_paraboloid_handle_as_analytic(peeled, bbox)

def _elliptic_paraboloid_leftover_kind(geom, bbox=None):
    """Kind of an elliptic-paraboloid leftover, or ``None``.

    Peel RectangularTrimmed and Offset. A degree 2×2
    elliptic paraboloid is ``elliptic_paraboloid`` —
    not a canal, pipe, bilinear saddle, or generic
    bezier dish. Canal / pipe Offset-iso sampling
    must not steal this leftover (laptop
    ``3dd75479``).
    """
    if geom is None:
        return None
    found = _elliptic_paraboloid_handle_as_analytic(geom, bbox)
    if found is None:
        found = _offset_elliptic_paraboloid_handle_as_analytic(geom, bbox)
    if found is None:
        return None
    kind = found.get('kind')
    if kind == 'elliptic_paraboloid':
        return kind
    return None

def _normalize_elliptic_cone_sections(poles):
    """Return two 3-pole sections (rulings along V), or ``None``."""
    if poles is None or len(poles) < 2 or len(poles[0]) < 2:
        return None
    n_v = len(poles)
    n_u = len(poles[0])
    if n_u == 3 and n_v == 2:
        return poles[0], poles[1]
    if n_u == 2 and n_v == 3:
        return (
            (poles[0][0], poles[1][0], poles[2][0]),
            (poles[0][1], poles[1][1], poles[2][1]),
        )
    return None

def _row_is_point(row, eps=1e-9):
    origin = row[0]
    return all(
        math.sqrt(sum((pt[i] - origin[i]) ** 2 for i in range(3))) <= eps
        for pt in row[1:])

def _lines_meet(p0, p1, q0, q1, eps=1e-9):
    """Closest point of two 3D lines, or ``None`` if they miss / are parallel."""
    d0 = (p1[0] - p0[0], p1[1] - p0[1], p1[2] - p0[2])
    d1 = (q1[0] - q0[0], q1[1] - q0[1], q1[2] - q0[2])
    n0 = math.sqrt(sum(c * c for c in d0))
    n1 = math.sqrt(sum(c * c for c in d1))
    if n0 <= eps and n1 <= eps:
        if math.sqrt(sum((p0[i] - q0[i]) ** 2 for i in range(3))) <= eps:
            return p0
        return None
    if n0 <= eps:
        return p0
    if n1 <= eps:
        return q0
    u0 = tuple(c / n0 for c in d0)
    u1 = tuple(c / n1 for c in d1)
    cross = (
        u0[1] * u1[2] - u0[2] * u1[1],
        u0[2] * u1[0] - u0[0] * u1[2],
        u0[0] * u1[1] - u0[1] * u1[0],
    )
    clen = math.sqrt(sum(c * c for c in cross))
    if clen <= eps:
        return None
    w = (q0[0] - p0[0], q0[1] - p0[1], q0[2] - p0[2])
    wxu1 = (
        w[1] * u1[2] - w[2] * u1[1],
        w[2] * u1[0] - w[0] * u1[2],
        w[0] * u1[1] - w[1] * u1[0],
    )
    s = sum(wxu1[i] * cross[i] for i in range(3)) / (clen * clen)
    pt = (p0[0] + s * u0[0], p0[1] + s * u0[1], p0[2] + s * u0[2])
    v = (pt[0] - q0[0], pt[1] - q0[1], pt[2] - q0[2])
    along = sum(v[i] * u1[i] for i in range(3))
    closest = (
        q0[0] + along * u1[0],
        q0[1] + along * u1[1],
        q0[2] + along * u1[2],
    )
    if math.sqrt(sum((pt[i] - closest[i]) ** 2 for i in range(3))) > (
            eps * max(1.0, n0, n1)):
        return None
    return tuple(0.5 * (pt[i] + closest[i]) for i in range(3))

def _point_on_line(pt, a, b, eps=1e-9):
    d = (b[0] - a[0], b[1] - a[1], b[2] - a[2])
    length = math.sqrt(sum(c * c for c in d))
    if length <= eps:
        return math.sqrt(sum((pt[i] - a[i]) ** 2 for i in range(3))) <= eps
    u = tuple(c / length for c in d)
    w = (pt[0] - a[0], pt[1] - a[1], pt[2] - a[2])
    along = sum(w[i] * u[i] for i in range(3))
    closest = (a[0] + along * u[0], a[1] + along * u[1], a[2] + along * u[2])
    return math.sqrt(sum((pt[i] - closest[i]) ** 2 for i in range(3))) <= (
        eps * max(1.0, length))

def _section_radii(row, apex, axis):
    radii = []
    for pt in row:
        delta = tuple(pt[i] - apex[i] for i in range(3))
        along = sum(delta[i] * axis[i] for i in range(3))
        radial = tuple(delta[i] - along * axis[i] for i in range(3))
        radii.append(math.sqrt(sum(c * c for c in radial)))
    return tuple(radii)

def _poles_are_elliptic_cone(poles, eps=1e-9):
    """True when 3×2 / 2×3 poles are an elliptic-cone leftover.

    Concurrent rulings meet at one apex. The larger
    section is not circular — a circular cone stays
    on #944 / #913. Flattened (r_mid < r_end) is
    elliptic. Mid-pole outside the circular case is
    the Wave 176 hyperbolic-cone leftover. A planar
    patch / ruled extrusion is not this leftover.
    Pure so the sandbox can pin the gate without OCC.
    """
    sections = _normalize_elliptic_cone_sections(poles)
    if sections is None:
        return False
    if _bezier_surface_poles_are_planar(poles, eps):
        return False
    if _bezier_surface_poles_are_extrusion(poles, eps):
        return False
    row0, row1 = sections
    if _row_is_point(row0, eps) and _row_is_point(row1, eps):
        return False
    if _row_is_point(row1, eps):
        apex = row1[0]
    elif _row_is_point(row0, eps):
        apex = row0[0]
        row0, row1 = row1, row0
    else:
        apex = _lines_meet(row0[0], row1[0], row0[1], row1[1], eps)
        if apex is None:
            return False
        if not _point_on_line(apex, row0[2], row1[2], eps):
            return False
    larger = row0
    mid0 = tuple(0.5 * (row0[0][k] + row0[-1][k]) for k in range(3))
    mid1 = tuple(0.5 * (row1[0][k] + row1[-1][k]) for k in range(3))
    if math.sqrt(sum((mid1[i] - apex[i]) ** 2 for i in range(3))) > (
            math.sqrt(sum((mid0[i] - apex[i]) ** 2 for i in range(3)))):
        larger = row1
        mid0 = mid1
    axis = _dir3(tuple(mid0[i] - apex[i] for i in range(3)))
    if axis is None:
        return False
    radii = _section_radii(larger, apex, axis)
    if min(radii) <= eps:
        return False
    if max(radii) - min(radii) <= eps * max(1.0, max(radii)):
        return False
    # Flattened (r_mid < r_end) is elliptic. Mid-pole
    # outside the circular case is the Wave 176
    # hyperbolic-cone leftover.
    r_mid = radii[1]
    r_end = max(radii[0], radii[-1])
    if r_mid + eps * max(1.0, r_end) >= r_end:
        return False
    return True

def elliptic_cone_attrs(poles, bbox=None):
    """Identity dict for an elliptic-cone leftover, or ``None``.

    Wave 172: a degree 2×1 (3×2 poles) or 1×2 (2×3)
    ruled leftover whose rulings meet at one apex and
    whose section is not circular. Do **not** invent
    grown poles / semi-axes. A circular cone returns
    ``None`` so #944 / #913 stay first-class. A planar
    patch returns ``None`` so #947 / #896 stay
    first-class. A ruled extrusion returns ``None`` so
    #999 stays first-class. A bilinear saddle returns
    ``None`` so #1077 stays first-class. A degree-2
    elliptic paraboloid returns ``None`` so #1083
    stays first-class. A generic dish returns ``None``
    so #1022 stays first-class. ``center`` is the pole
    centroid. ``span`` is the max pole distance from
    the centre — the collapse size for an inward
    offset. Pure so the sandbox can pin the gate
    without OCC.
    """
    parsed = _parse_bezier_surface_poles(poles)
    if parsed is None:
        return None
    if not _poles_are_elliptic_cone(parsed):
        return None
    sections = _normalize_elliptic_cone_sections(parsed)
    if sections is None:
        return None
    row0, row1 = sections
    if _row_is_point(row1):
        apex = row1[0]
    elif _row_is_point(row0):
        apex = row0[0]
        row0, row1 = row1, row0
    else:
        apex = _lines_meet(row0[0], row1[0], row0[1], row1[1])
        if apex is None:
            return None
    mid0 = tuple(0.5 * (row0[0][k] + row0[-1][k]) for k in range(3))
    mid1 = tuple(0.5 * (row1[0][k] + row1[-1][k]) for k in range(3))
    larger = row0
    if math.sqrt(sum((mid1[i] - apex[i]) ** 2 for i in range(3))) > (
            math.sqrt(sum((mid0[i] - apex[i]) ** 2 for i in range(3)))):
        larger = row1
        mid0 = mid1
    axis = _dir3(tuple(mid0[i] - apex[i] for i in range(3)))
    if axis is None:
        return None
    radii = _section_radii(larger, apex, axis)
    r_maj = max(radii)
    r_min = min(radii)
    chord = tuple(larger[-1][i] - larger[0][i] for i in range(3))
    major_dir = _dir3(chord)
    if major_dir is None:
        nxt = tuple(larger[1][i] - larger[0][i] for i in range(3))
        major_dir = _dir3(nxt)
    if major_dir is None:
        return None
    n_poles = sum(len(row) for row in parsed)
    center = tuple(
        sum(pt[k] for row in parsed for pt in row) / float(n_poles)
        for k in range(3))
    span = 0.0
    for row in parsed:
        for pole in row:
            dist = math.sqrt(sum((pole[i] - center[i]) ** 2 for i in range(3)))
            if dist > span:
                span = dist
    if span <= _OFFSET_RADIUS_EPS_MM:
        return None
    out = {
        'kind':      'elliptic_cone',
        'apex':      apex,
        'center':    center,
        'axis':      axis,
        'major_dir': major_dir,
        'major':     r_maj,
        'minor':     r_min,
        'poles':     parsed,
        'span':      span,
    }
    if bbox is not None:
        out['bbox'] = bbox
    return out

def offset_elliptic_cone_attrs(basis, offset_mm, bbox=None):
    """Identity for Offset of an elliptic-cone leftover.

    Wave 172: the offset of an elliptic cone is not
    another elliptic cone with grown poles / semi-axes.
    Do **not** invent grown poles. Identity is the basis
    leftover + leftover offset. A collapsed branch
    (``span + offset ≤ 0``) stays ``other``. Offset-0
    is the authored leftover, not a rebuild — Wave 158
    laptop ``b0a1ff41`` lost ``Housing.plane_0``. A
    circular cone / elliptic paraboloid / bilinear
    saddle / generic dish / plane / extrusion basis
    returns ``None`` so those paths stay first-class.
    Opposite slab planes never take this path. Pure so
    the sandbox can pin the gate without OCC.
    """
    if not isinstance(basis, dict):
        return None
    if basis.get('kind') != 'elliptic_cone':
        return None
    try:
        delta = float(offset_mm)
    except (TypeError, ValueError):
        return None
    if abs(delta) <= _OFFSET_RADIUS_EPS_MM:
        return None
    built = elliptic_cone_attrs(basis.get('poles'), bbox)
    if built is None:
        return None
    try:
        span = float(built.get('span') or 0.0)
    except (TypeError, ValueError):
        return None
    if span + delta <= _OFFSET_RADIUS_EPS_MM:
        return None
    out = dict(built)
    out['offset'] = delta
    if bbox is not None:
        out['bbox'] = bbox
    elif basis.get('bbox') is not None:
        out['bbox'] = basis['bbox']
    return out

def _elliptic_cone_handle_as_analytic(geom, bbox=None):
    """Attrs from an elliptic-cone leftover, or ``None``.

    Wave 172: unwrap ``RectangularTrimmedSurface`` and
    classify a degree 2×1 elliptic cone (BezierSurface
    or a single-span BSplineSurface of the same poles).
    A circular cone stays on the #944 / #913 path. A
    degree-2 elliptic paraboloid stays on the #1083
    path. A bilinear saddle stays on the #1077 path.
    A planar patch stays on the #947 / #896 path. A
    ruled extrusion stays on the #999 path. A generic
    dish stays on the #1022 path. Not a redo of
    OffsetConeLeftover (#944), OffsetCone (#913),
    OffsetEllipticParaboloidLeftover (#1083), or
    OffsetBezierSurfaceLeftover (#1022).
    """
    if geom is None:
        return None
    found = _bezier_surface_identity(geom)
    if found is None:
        return None
    poles, _weights, du, dv = found
    if not ((du == 2 and dv == 1) or (du == 1 and dv == 2)):
        return None
    return elliptic_cone_attrs(poles, bbox)

def _offset_elliptic_cone_handle_as_analytic(geom, bbox=None):
    """Attrs from Offset of an elliptic-cone leftover, or ``None``.

    Wave 172: unwrap ``RectangularTrimmedSurface`` and read
    the ``Geom_OffsetSurface``. Classify the basis as
    ``elliptic_cone``, then keep the leftover offset as
    an identity field. Do **not** invent grown poles /
    semi-axes — the offset of an elliptic cone is not
    a grown elliptic cone (plane-phantom 0 / Decision 9
    style: do not invent an analytic). A circular cone
    stays on the #944 / #913 path. An elliptic
    paraboloid stays on the #1083 path. A nested
    Offset wrap stays on the Wave 166 path. A
    collapsed branch stays ``other``. Opposite slab
    planes never take this path. Not a redo of
    OffsetEllipticParaboloidLeftover (#1083),
    OffsetHyperbolicParaboloidLeftover (#1077),
    OffsetConeLeftover (#944), OffsetCone (#913), or
    OffsetBezierSurfaceLeftover (#1022).
    """
    if geom is None:
        return None
    peeled = _peel_trimmed_surface(geom)
    offset_h = _downcast_offset_surface(peeled)
    if offset_h is not None:
        basis = _offset_basis_surface(offset_h)
        if basis is not None:
            leftover = _elliptic_cone_handle_as_analytic(basis, bbox)
            if (leftover is not None
                    and leftover.get('kind') == 'elliptic_cone'):
                delta = _offset_distance(offset_h)
                if delta is None:
                    return None
                existing = 0.0
                try:
                    existing = float(leftover.get('offset') or 0.0)
                except (TypeError, ValueError):
                    existing = 0.0
                combined = delta + existing
                if abs(combined) <= _OFFSET_RADIUS_EPS_MM:
                    return None
                return offset_elliptic_cone_attrs(
                    leftover, combined, bbox)
            if leftover is not None:
                return None
        return None
    # Sewn leftover write: degree 2×1 elliptic cone,
    # no Offset wrap.
    return _elliptic_cone_handle_as_analytic(peeled, bbox)

def _elliptic_cone_leftover_kind(geom, bbox=None):
    """Kind of an elliptic-cone leftover, or ``None``.

    Peel RectangularTrimmed and Offset. A degree 2×1
    elliptic cone is ``elliptic_cone`` — not a canal,
    pipe, circular cone, or generic bezier dish.
    Canal / pipe Offset-iso sampling must not steal
    this leftover (laptop ``3dd75479``).
    """
    if geom is None:
        return None
    found = _elliptic_cone_handle_as_analytic(geom, bbox)
    if found is None:
        found = _offset_elliptic_cone_handle_as_analytic(geom, bbox)
    if found is None:
        return None
    kind = found.get('kind')
    if kind == 'elliptic_cone':
        return kind
    return None

def _normalize_elliptic_cylinder_sections(poles):
    """Return two 3-pole sections (rulings along V), or ``None``."""
    if poles is None or len(poles) < 2 or len(poles[0]) < 2:
        return None
    n_v = len(poles)
    n_u = len(poles[0])
    if n_u == 3 and n_v == 2:
        return poles[0], poles[1]
    if n_u == 2 and n_v == 3:
        return (
            (poles[0][0], poles[1][0], poles[2][0]),
            (poles[0][1], poles[1][1], poles[2][1]),
        )
    return None

def _elliptic_cylinder_row_is_point(row, eps=1e-9):
    origin = row[0]
    return all(
        math.sqrt(sum((pt[i] - origin[i]) ** 2 for i in range(3))) <= eps
        for pt in row[1:])

def _elliptic_cylinder_section_radii(row, origin, axis):
    radii = []
    for pt in row:
        delta = tuple(pt[i] - origin[i] for i in range(3))
        along = sum(delta[i] * axis[i] for i in range(3))
        radial = tuple(delta[i] - along * axis[i] for i in range(3))
        radii.append(math.sqrt(sum(c * c for c in radial)))
    return tuple(radii)

def _poles_are_elliptic_cylinder(poles, eps=1e-9):
    """True when 3×2 / 2×3 poles are an elliptic-cylinder leftover.

    Parallel rulings (a ruled extrusion). The section
    is not circular — a circular cylinder stays on
    #956. Concurrent rulings (elliptic cone) stay on
    #1089. A planar patch is not this leftover. Pure
    so the sandbox can pin the gate without OCC.
    """
    sections = _normalize_elliptic_cylinder_sections(poles)
    if sections is None:
        return False
    if _bezier_surface_poles_are_planar(poles, eps):
        return False
    # Parallel rulings. Concurrent rulings are the
    # Wave 172 elliptic-cone leftover (#1089).
    if not _bezier_surface_poles_are_extrusion(poles, eps):
        return False
    row0, row1 = sections
    if _elliptic_cylinder_row_is_point(row0, eps):
        return False
    if _elliptic_cylinder_row_is_point(row1, eps):
        return False
    axis = _dir3(tuple(row1[0][i] - row0[0][i] for i in range(3)))
    if axis is None:
        axis = _dir3(tuple(row1[1][i] - row0[1][i] for i in range(3)))
    if axis is None:
        return False
    # Chord midpoint of the section endpoints — a
    # 3-pole centroid falsely classifies a circular
    # cylinder as elliptic (Wave 172 laptop note).
    mid = tuple(0.5 * (row0[0][k] + row0[-1][k]) for k in range(3))
    radii = _elliptic_cylinder_section_radii(row0, mid, axis)
    if min(radii) <= eps:
        return False
    if max(radii) - min(radii) <= eps * max(1.0, max(radii)):
        return False
    # Flattened (r_mid < r_end) is elliptic. Mid-pole
    # outside the circular case is the Wave 174
    # hyperbolic-cylinder leftover.
    r_mid = radii[1]
    r_end = max(radii[0], radii[-1])
    if r_mid + eps * max(1.0, r_end) >= r_end:
        return False
    return True

def elliptic_cylinder_attrs(poles, bbox=None):
    """Identity dict for an elliptic-cylinder leftover, or ``None``.

    Wave 173: a degree 2×1 (3×2 poles) or 1×2 (2×3)
    ruled leftover whose rulings are parallel and
    whose section is not circular. Do **not** invent
    grown poles / semi-axes. A circular cylinder
    returns ``None`` so #956 stays first-class. A
    concurrent-ruling elliptic cone returns ``None``
    so #1089 stays first-class. A planar patch
    returns ``None`` so #947 / #896 stay first-class.
    A degree-2 elliptic paraboloid returns ``None``
    so #1083 stays first-class. A bilinear saddle
    returns ``None`` so #1077 stays first-class. A
    generic dish returns ``None`` so #1022 stays
    first-class. ``center`` is the pole centroid.
    ``span`` is the max pole distance from the
    centre — the collapse size for an inward
    offset. Pure so the sandbox can pin the gate
    without OCC.
    """
    parsed = _parse_bezier_surface_poles(poles)
    if parsed is None:
        return None
    if not _poles_are_elliptic_cylinder(parsed):
        return None
    sections = _normalize_elliptic_cylinder_sections(parsed)
    if sections is None:
        return None
    row0, row1 = sections
    axis = _dir3(tuple(row1[0][i] - row0[0][i] for i in range(3)))
    if axis is None:
        axis = _dir3(tuple(row1[1][i] - row0[1][i] for i in range(3)))
    if axis is None:
        return None
    mid = tuple(0.5 * (row0[0][k] + row0[-1][k]) for k in range(3))
    radii = _elliptic_cylinder_section_radii(row0, mid, axis)
    r_maj = max(radii)
    r_min = min(radii)
    chord = tuple(row0[-1][i] - row0[0][i] for i in range(3))
    major_dir = _dir3(chord)
    if major_dir is None:
        nxt = tuple(row0[1][i] - row0[0][i] for i in range(3))
        major_dir = _dir3(nxt)
    if major_dir is None:
        return None
    n_poles = sum(len(row) for row in parsed)
    center = tuple(
        sum(pt[k] for row in parsed for pt in row) / float(n_poles)
        for k in range(3))
    span = 0.0
    for row in parsed:
        for pole in row:
            dist = math.sqrt(sum((pole[i] - center[i]) ** 2 for i in range(3)))
            if dist > span:
                span = dist
    if span <= _OFFSET_RADIUS_EPS_MM:
        return None
    out = {
        'kind':      'elliptic_cylinder',
        'center':    center,
        'axis':      axis,
        'major_dir': major_dir,
        'major':     r_maj,
        'minor':     r_min,
        'poles':     parsed,
        'span':      span,
    }
    if bbox is not None:
        out['bbox'] = bbox
    return out

def offset_elliptic_cylinder_attrs(basis, offset_mm, bbox=None):
    """Identity for Offset of an elliptic-cylinder leftover.

    Wave 173: the offset of an elliptic cylinder is
    not another elliptic cylinder with grown poles /
    semi-axes. Do **not** invent grown poles.
    Identity is the basis leftover + leftover offset.
    A collapsed branch (``span + offset ≤ 0``) stays
    ``other``. Offset-0 is the authored leftover, not
    a rebuild — Wave 158 laptop ``b0a1ff41`` lost
    ``Housing.plane_0``. A circular cylinder /
    elliptic cone / elliptic paraboloid / bilinear
    saddle / generic dish / plane / extrusion basis
    returns ``None`` so those paths stay first-class.
    Opposite slab planes never take this path. Pure
    so the sandbox can pin the gate without OCC.
    """
    if not isinstance(basis, dict):
        return None
    if basis.get('kind') != 'elliptic_cylinder':
        return None
    try:
        delta = float(offset_mm)
    except (TypeError, ValueError):
        return None
    if abs(delta) <= _OFFSET_RADIUS_EPS_MM:
        return None
    built = elliptic_cylinder_attrs(basis.get('poles'), bbox)
    if built is None:
        return None
    try:
        span = float(built.get('span') or 0.0)
    except (TypeError, ValueError):
        return None
    if span + delta <= _OFFSET_RADIUS_EPS_MM:
        return None
    out = dict(built)
    out['offset'] = delta
    if bbox is not None:
        out['bbox'] = bbox
    elif basis.get('bbox') is not None:
        out['bbox'] = basis['bbox']
    return out

def _elliptic_cylinder_handle_as_analytic(geom, bbox=None):
    """Attrs from an elliptic-cylinder leftover, or ``None``.

    Wave 173: unwrap ``RectangularTrimmedSurface`` and
    classify a degree 2×1 elliptic cylinder
    (BezierSurface or a single-span BSplineSurface of
    the same poles). A circular cylinder stays on the
    #956 path. A concurrent-ruling elliptic cone stays
    on the #1089 path. A degree-2 elliptic paraboloid
    stays on the #1083 path. A bilinear saddle stays
    on the #1077 path. A planar patch stays on the
    #947 / #896 path. A SurfaceOfLinearExtrusion
    bezier stays on the #999 path. A generic dish
    stays on the #1022 path. Not a redo of
    OffsetCylinderLeftover (#956),
    OffsetEllipticConeLeftover (#1089),
    OffsetEllipticParaboloidLeftover (#1083), or
    OffsetBezierSurfaceLeftover (#1022).
    """
    if geom is None:
        return None
    found = _bezier_surface_identity(geom)
    if found is None:
        return None
    poles, _weights, du, dv = found
    if not ((du == 2 and dv == 1) or (du == 1 and dv == 2)):
        return None
    return elliptic_cylinder_attrs(poles, bbox)

def _offset_elliptic_cylinder_handle_as_analytic(geom, bbox=None):
    """Attrs from Offset of an elliptic-cylinder leftover, or ``None``.

    Wave 173: unwrap ``RectangularTrimmedSurface`` and read
    the ``Geom_OffsetSurface``. Classify the basis as
    ``elliptic_cylinder``, then keep the leftover
    offset as an identity field. Do **not** invent
    grown poles / semi-axes — the offset of an
    elliptic cylinder is not a grown elliptic
    cylinder (plane-phantom 0 / Decision 9 style:
    do not invent an analytic). A circular cylinder
    stays on the #956 path. An elliptic cone stays
    on the #1089 path. An elliptic paraboloid stays
    on the #1083 path. A nested Offset wrap stays on
    the Wave 166 path. A collapsed branch stays
    ``other``. Opposite slab planes never take this
    path. Not a redo of
    OffsetEllipticConeLeftover (#1089),
    OffsetEllipticParaboloidLeftover (#1083),
    OffsetHyperbolicParaboloidLeftover (#1077),
    OffsetCylinderLeftover (#956), or
    OffsetBezierSurfaceLeftover (#1022).
    """
    if geom is None:
        return None
    peeled = _peel_trimmed_surface(geom)
    offset_h = _downcast_offset_surface(peeled)
    if offset_h is not None:
        basis = _offset_basis_surface(offset_h)
        if basis is not None:
            leftover = _elliptic_cylinder_handle_as_analytic(basis, bbox)
            if (leftover is not None
                    and leftover.get('kind') == 'elliptic_cylinder'):
                delta = _offset_distance(offset_h)
                if delta is None:
                    return None
                existing = 0.0
                try:
                    existing = float(leftover.get('offset') or 0.0)
                except (TypeError, ValueError):
                    existing = 0.0
                combined = delta + existing
                if abs(combined) <= _OFFSET_RADIUS_EPS_MM:
                    return None
                return offset_elliptic_cylinder_attrs(
                    leftover, combined, bbox)
            if leftover is not None:
                return None
        return None
    # Sewn leftover write: degree 2×1 elliptic
    # cylinder, no Offset wrap.
    return _elliptic_cylinder_handle_as_analytic(peeled, bbox)

def _elliptic_cylinder_leftover_kind(geom, bbox=None):
    """Kind of an elliptic-cylinder leftover, or ``None``.

    Peel RectangularTrimmed and Offset. A degree 2×1
    elliptic cylinder is ``elliptic_cylinder`` — not
    a canal, pipe, circular cylinder, or generic
    bezier dish. Canal / pipe Offset-iso sampling
    must not steal this leftover (laptop
    ``3dd75479``).
    """
    if geom is None:
        return None
    found = _elliptic_cylinder_handle_as_analytic(geom, bbox)
    if found is None:
        found = _offset_elliptic_cylinder_handle_as_analytic(geom, bbox)
    if found is None:
        return None
    kind = found.get('kind')
    if kind == 'elliptic_cylinder':
        return kind
    return None

def _normalize_hyperbolic_cylinder_sections(poles):
    """Return two 3-pole sections (rulings along V), or ``None``."""
    if poles is None or len(poles) < 2 or len(poles[0]) < 2:
        return None
    n_v = len(poles)
    n_u = len(poles[0])
    if n_u == 3 and n_v == 2:
        return poles[0], poles[1]
    if n_u == 2 and n_v == 3:
        return (
            (poles[0][0], poles[1][0], poles[2][0]),
            (poles[0][1], poles[1][1], poles[2][1]),
        )
    return None

def _hyperbolic_cylinder_row_is_point(row, eps=1e-9):
    origin = row[0]
    return all(
        math.sqrt(sum((pt[i] - origin[i]) ** 2 for i in range(3))) <= eps
        for pt in row[1:])

def _hyperbolic_cylinder_section_radii(row, origin, axis):
    radii = []
    for pt in row:
        delta = tuple(pt[i] - origin[i] for i in range(3))
        along = sum(delta[i] * axis[i] for i in range(3))
        radial = tuple(delta[i] - along * axis[i] for i in range(3))
        radii.append(math.sqrt(sum(c * c for c in radial)))
    return tuple(radii)

def _poles_are_hyperbolic_cylinder(poles, eps=1e-9):
    """True when 3×2 / 2×3 poles are a hyperbolic-cylinder leftover.

    Parallel rulings (a ruled extrusion). The section
    is not circular — a circular cylinder stays on
    #956. The mid-pole sits *outside* the circular
    case (farther from the chord midpoint than the
    endpoints). The flattened complementary branch
    (r_mid < r_end) is the Wave 173 elliptic-cylinder
    leftover (#1094). Concurrent rulings (elliptic
    cone) stay on #1089. A planar patch is not this
    leftover. Pure so the sandbox can pin the gate
    without OCC.
    """
    sections = _normalize_hyperbolic_cylinder_sections(poles)
    if sections is None:
        return False
    if _bezier_surface_poles_are_planar(poles, eps):
        return False
    # Parallel rulings. Concurrent rulings are the
    # Wave 172 elliptic-cone leftover (#1089).
    if not _bezier_surface_poles_are_extrusion(poles, eps):
        return False
    row0, row1 = sections
    if _hyperbolic_cylinder_row_is_point(row0, eps):
        return False
    if _hyperbolic_cylinder_row_is_point(row1, eps):
        return False
    axis = _dir3(tuple(row1[0][i] - row0[0][i] for i in range(3)))
    if axis is None:
        axis = _dir3(tuple(row1[1][i] - row0[1][i] for i in range(3)))
    if axis is None:
        return False
    # Chord midpoint of the section endpoints — a
    # 3-pole centroid falsely classifies a circular
    # cylinder as hyperbolic (Wave 172 laptop note).
    mid = tuple(0.5 * (row0[0][k] + row0[-1][k]) for k in range(3))
    radii = _hyperbolic_cylinder_section_radii(row0, mid, axis)
    if min(radii) <= eps:
        return False
    if max(radii) - min(radii) <= eps * max(1.0, max(radii)):
        return False
    # Mid-pole farther than the endpoints: hyperbolic.
    # Flattened (r_mid < r_end) stays on #1094.
    r_mid = radii[1]
    r_end = max(radii[0], radii[-1])
    if r_mid <= r_end + eps * max(1.0, r_mid):
        return False
    return True

def hyperbolic_cylinder_attrs(poles, bbox=None):
    """Identity dict for a hyperbolic-cylinder leftover, or ``None``.

    Wave 174: a degree 2×1 (3×2 poles) or 1×2 (2×3)
    ruled leftover whose rulings are parallel and
    whose section opens wider than a circle. Do
    **not** invent grown poles / semi-axes. A
    circular cylinder returns ``None`` so #956 stays
    first-class. A flattened elliptic cylinder
    returns ``None`` so #1094 stays first-class. A
    concurrent-ruling elliptic cone returns ``None``
    so #1089 stays first-class. A planar patch
    returns ``None`` so #947 / #896 stay first-class.
    A degree-2 elliptic paraboloid returns ``None``
    so #1083 stays first-class. A bilinear saddle
    returns ``None`` so #1077 stays first-class. A
    generic dish returns ``None`` so #1022 stays
    first-class. ``center`` is the pole centroid.
    ``span`` is the max pole distance from the
    centre — the collapse size for an inward
    offset. Pure so the sandbox can pin the gate
    without OCC.
    """
    parsed = _parse_bezier_surface_poles(poles)
    if parsed is None:
        return None
    if not _poles_are_hyperbolic_cylinder(parsed):
        return None
    sections = _normalize_hyperbolic_cylinder_sections(parsed)
    if sections is None:
        return None
    row0, row1 = sections
    axis = _dir3(tuple(row1[0][i] - row0[0][i] for i in range(3)))
    if axis is None:
        axis = _dir3(tuple(row1[1][i] - row0[1][i] for i in range(3)))
    if axis is None:
        return None
    mid = tuple(0.5 * (row0[0][k] + row0[-1][k]) for k in range(3))
    radii = _hyperbolic_cylinder_section_radii(row0, mid, axis)
    r_maj = max(radii)
    r_min = min(radii)
    chord = tuple(row0[-1][i] - row0[0][i] for i in range(3))
    major_dir = _dir3(chord)
    if major_dir is None:
        nxt = tuple(row0[1][i] - row0[0][i] for i in range(3))
        major_dir = _dir3(nxt)
    if major_dir is None:
        return None
    n_poles = sum(len(row) for row in parsed)
    center = tuple(
        sum(pt[k] for row in parsed for pt in row) / float(n_poles)
        for k in range(3))
    span = 0.0
    for row in parsed:
        for pole in row:
            dist = math.sqrt(sum((pole[i] - center[i]) ** 2 for i in range(3)))
            if dist > span:
                span = dist
    if span <= _OFFSET_RADIUS_EPS_MM:
        return None
    out = {
        'kind':      'hyperbolic_cylinder',
        'center':    center,
        'axis':      axis,
        'major_dir': major_dir,
        'major':     r_maj,
        'minor':     r_min,
        'poles':     parsed,
        'span':      span,
    }
    if bbox is not None:
        out['bbox'] = bbox
    return out

def offset_hyperbolic_cylinder_attrs(basis, offset_mm, bbox=None):
    """Identity for Offset of a hyperbolic-cylinder leftover.

    Wave 174: the offset of a hyperbolic cylinder is
    not another hyperbolic cylinder with grown poles /
    semi-axes. Do **not** invent grown poles.
    Identity is the basis leftover + leftover offset.
    A collapsed branch (``span + offset ≤ 0``) stays
    ``other``. Offset-0 is the authored leftover, not
    a rebuild — Wave 158 laptop ``b0a1ff41`` lost
    ``Housing.plane_0``. A circular cylinder /
    elliptic cylinder / elliptic cone / elliptic
    paraboloid / bilinear saddle / generic dish /
    plane / extrusion basis returns ``None`` so those
    paths stay first-class. Opposite slab planes
    never take this path. Pure so the sandbox can
    pin the gate without OCC.
    """
    if not isinstance(basis, dict):
        return None
    if basis.get('kind') != 'hyperbolic_cylinder':
        return None
    try:
        delta = float(offset_mm)
    except (TypeError, ValueError):
        return None
    if abs(delta) <= _OFFSET_RADIUS_EPS_MM:
        return None
    built = hyperbolic_cylinder_attrs(basis.get('poles'), bbox)
    if built is None:
        return None
    try:
        span = float(built.get('span') or 0.0)
    except (TypeError, ValueError):
        return None
    if span + delta <= _OFFSET_RADIUS_EPS_MM:
        return None
    out = dict(built)
    out['offset'] = delta
    if bbox is not None:
        out['bbox'] = bbox
    elif basis.get('bbox') is not None:
        out['bbox'] = basis['bbox']
    return out

def _hyperbolic_cylinder_handle_as_analytic(geom, bbox=None):
    """Attrs from a hyperbolic-cylinder leftover, or ``None``.

    Wave 174: unwrap ``RectangularTrimmedSurface`` and
    classify a degree 2×1 hyperbolic cylinder
    (BezierSurface or a single-span BSplineSurface of
    the same poles). A circular cylinder stays on the
    #956 path. A flattened elliptic cylinder stays on
    the #1094 path. A concurrent-ruling elliptic cone
    stays on the #1089 path. A degree-2 elliptic
    paraboloid stays on the #1083 path. A bilinear
    saddle stays on the #1077 path. A planar patch
    stays on the #947 / #896 path. A
    SurfaceOfLinearExtrusion bezier stays on the
    #999 path. An extruded-hyperbola leftover stays
    on the #974 path. A generic dish stays on the
    #1022 path. Not a redo of
    OffsetCylinderLeftover (#956),
    OffsetEllipticCylinderLeftover (#1094),
    OffsetEllipticConeLeftover (#1089),
    OffsetEllipticParaboloidLeftover (#1083),
    OffsetExtrudedHyperbolaLeftover (#974), or
    OffsetBezierSurfaceLeftover (#1022).
    """
    if geom is None:
        return None
    found = _bezier_surface_identity(geom)
    if found is None:
        return None
    poles, _weights, du, dv = found
    if not ((du == 2 and dv == 1) or (du == 1 and dv == 2)):
        return None
    return hyperbolic_cylinder_attrs(poles, bbox)

def _offset_hyperbolic_cylinder_handle_as_analytic(geom, bbox=None):
    """Attrs from Offset of a hyperbolic-cylinder leftover, or ``None``.

    Wave 174: unwrap ``RectangularTrimmedSurface`` and read
    the ``Geom_OffsetSurface``. Classify the basis as
    ``hyperbolic_cylinder``, then keep the leftover
    offset as an identity field. Do **not** invent
    grown poles / semi-axes — the offset of a
    hyperbolic cylinder is not a grown hyperbolic
    cylinder (plane-phantom 0 / Decision 9 style:
    do not invent an analytic). A circular cylinder
    stays on the #956 path. An elliptic cylinder
    stays on the #1094 path. An elliptic cone stays
    on the #1089 path. An elliptic paraboloid stays
    on the #1083 path. A nested Offset wrap stays on
    the Wave 166 path. A collapsed branch stays
    ``other``. Opposite slab planes never take this
    path. Not a redo of
    OffsetEllipticCylinderLeftover (#1094),
    OffsetEllipticConeLeftover (#1089),
    OffsetEllipticParaboloidLeftover (#1083),
    OffsetHyperbolicParaboloidLeftover (#1077),
    OffsetCylinderLeftover (#956),
    OffsetExtrudedHyperbolaLeftover (#974), or
    OffsetBezierSurfaceLeftover (#1022).
    """
    if geom is None:
        return None
    peeled = _peel_trimmed_surface(geom)
    offset_h = _downcast_offset_surface(peeled)
    if offset_h is not None:
        basis = _offset_basis_surface(offset_h)
        if basis is not None:
            leftover = _hyperbolic_cylinder_handle_as_analytic(basis, bbox)
            if (leftover is not None
                    and leftover.get('kind') == 'hyperbolic_cylinder'):
                delta = _offset_distance(offset_h)
                if delta is None:
                    return None
                existing = 0.0
                try:
                    existing = float(leftover.get('offset') or 0.0)
                except (TypeError, ValueError):
                    existing = 0.0
                combined = delta + existing
                if abs(combined) <= _OFFSET_RADIUS_EPS_MM:
                    return None
                return offset_hyperbolic_cylinder_attrs(
                    leftover, combined, bbox)
            if leftover is not None:
                return None
        return None
    # Sewn leftover write: degree 2×1 hyperbolic
    # cylinder, no Offset wrap.
    return _hyperbolic_cylinder_handle_as_analytic(peeled, bbox)

def _hyperbolic_cylinder_leftover_kind(geom, bbox=None):
    """Kind of a hyperbolic-cylinder leftover, or ``None``.

    Peel RectangularTrimmed and Offset. A degree 2×1
    hyperbolic cylinder is ``hyperbolic_cylinder`` —
    not a canal, pipe, circular cylinder, elliptic
    cylinder, or generic bezier dish. Canal / pipe
    Offset-iso sampling must not steal this leftover
    (laptop ``3dd75479``).
    """
    if geom is None:
        return None
    found = _hyperbolic_cylinder_handle_as_analytic(geom, bbox)
    if found is None:
        found = _offset_hyperbolic_cylinder_handle_as_analytic(geom, bbox)
    if found is None:
        return None
    kind = found.get('kind')
    if kind == 'hyperbolic_cylinder':
        return kind
    return None

def _normalize_parabolic_cylinder_sections(poles):
    """Return two 3-pole sections (rulings along V), or ``None``."""
    if poles is None or len(poles) < 2 or len(poles[0]) < 2:
        return None
    n_v = len(poles)
    n_u = len(poles[0])
    if n_u == 3 and n_v == 2:
        return poles[0], poles[1]
    if n_u == 2 and n_v == 3:
        return (
            (poles[0][0], poles[1][0], poles[2][0]),
            (poles[0][1], poles[1][1], poles[2][1]),
        )
    return None

def _parabolic_cylinder_row_is_point(row, eps=1e-9):
    origin = row[0]
    return all(
        math.sqrt(sum((pt[i] - origin[i]) ** 2 for i in range(3))) <= eps
        for pt in row[1:])

def _parabolic_cylinder_section_radii(row, origin, axis):
    radii = []
    for pt in row:
        delta = tuple(pt[i] - origin[i] for i in range(3))
        along = sum(delta[i] * axis[i] for i in range(3))
        radial = tuple(delta[i] - along * axis[i] for i in range(3))
        radii.append(math.sqrt(sum(c * c for c in radial)))
    return tuple(radii)

def _poles_are_parabolic_cylinder(poles, eps=1e-9):
    """True when 3×2 / 2×3 poles are a parabolic-cylinder leftover.

    Parallel rulings (a ruled extrusion). The section
    has equal radii from the chord midpoint — the
    unused leftover after the flattened Wave 173
    elliptic-cylinder (#1094) and the opened Wave
    174 hyperbolic-cylinder (#1100). The mid-pole
    sits *off* the chord bisector so the isosceles
    circular case stays on #956. Concurrent rulings
    (elliptic cone) stay on #1089. A planar patch
    is not this leftover. Pure so the sandbox can
    pin the gate without OCC.
    """
    sections = _normalize_parabolic_cylinder_sections(poles)
    if sections is None:
        return False
    if _bezier_surface_poles_are_planar(poles, eps):
        return False
    # Parallel rulings. Concurrent rulings are the
    # Wave 172 elliptic-cone leftover (#1089).
    if not _bezier_surface_poles_are_extrusion(poles, eps):
        return False
    row0, row1 = sections
    if _parabolic_cylinder_row_is_point(row0, eps):
        return False
    if _parabolic_cylinder_row_is_point(row1, eps):
        return False
    axis = _dir3(tuple(row1[0][i] - row0[0][i] for i in range(3)))
    if axis is None:
        axis = _dir3(tuple(row1[1][i] - row0[1][i] for i in range(3)))
    if axis is None:
        return False
    # Chord midpoint of the section endpoints — a
    # 3-pole centroid falsely classifies a circular
    # cylinder as parabolic (Wave 172 laptop note).
    mid = tuple(0.5 * (row0[0][k] + row0[-1][k]) for k in range(3))
    radii = _parabolic_cylinder_section_radii(row0, mid, axis)
    if min(radii) <= eps:
        return False
    # Equal radii: unused after #1094 / #1100.
    # Flattened (r_mid < r_end) stays on #1094.
    # Opened (r_mid > r_end) stays on #1100.
    if max(radii) - min(radii) > eps * max(1.0, max(radii)):
        return False
    # Mid-pole on the chord bisector is the
    # circular #956 case. Off-bisector is this
    # leftover (right-angle non-isosceles).
    chord = tuple(row0[-1][i] - row0[0][i] for i in range(3))
    to_mid = tuple(row0[1][i] - mid[i] for i in range(3))
    along = sum(to_mid[i] * chord[i] for i in range(3))
    chord2 = sum(c * c for c in chord)
    if abs(along) <= eps * max(1.0, chord2):
        return False
    return True

def parabolic_cylinder_attrs(poles, bbox=None):
    """Identity dict for a parabolic-cylinder leftover, or ``None``.

    Wave 175: a degree 2×1 (3×2 poles) or 1×2 (2×3)
    ruled leftover whose rulings are parallel and
    whose section is the unused equal-radii case
    after #1094 / #1100, mid-pole off the chord
    bisector. Do **not** invent grown poles /
    semi-axes. A circular cylinder returns ``None``
    so #956 stays first-class. A flattened elliptic
    cylinder returns ``None`` so #1094 stays
    first-class. An opened hyperbolic cylinder
    returns ``None`` so #1100 stays first-class. A
    concurrent-ruling elliptic cone returns
    ``None`` so #1089 stays first-class. A planar
    patch returns ``None`` so #947 / #896 stay
    first-class. A degree-2 elliptic paraboloid
    returns ``None`` so #1083 stays first-class. A
    bilinear saddle returns ``None`` so #1077 stays
    first-class. A generic dish returns ``None`` so
    #1022 stays first-class. ``center`` is the pole
    centroid. ``span`` is the max pole distance
    from the centre — the collapse size for an
    inward offset. Pure so the sandbox can pin the
    gate without OCC.
    """
    parsed = _parse_bezier_surface_poles(poles)
    if parsed is None:
        return None
    if not _poles_are_parabolic_cylinder(parsed):
        return None
    sections = _normalize_parabolic_cylinder_sections(parsed)
    if sections is None:
        return None
    row0, row1 = sections
    axis = _dir3(tuple(row1[0][i] - row0[0][i] for i in range(3)))
    if axis is None:
        axis = _dir3(tuple(row1[1][i] - row0[1][i] for i in range(3)))
    if axis is None:
        return None
    mid = tuple(0.5 * (row0[0][k] + row0[-1][k]) for k in range(3))
    radii = _parabolic_cylinder_section_radii(row0, mid, axis)
    r_maj = max(radii)
    r_min = min(radii)
    chord = tuple(row0[-1][i] - row0[0][i] for i in range(3))
    major_dir = _dir3(chord)
    if major_dir is None:
        nxt = tuple(row0[1][i] - row0[0][i] for i in range(3))
        major_dir = _dir3(nxt)
    if major_dir is None:
        return None
    n_poles = sum(len(row) for row in parsed)
    center = tuple(
        sum(pt[k] for row in parsed for pt in row) / float(n_poles)
        for k in range(3))
    span = 0.0
    for row in parsed:
        for pole in row:
            dist = math.sqrt(sum((pole[i] - center[i]) ** 2 for i in range(3)))
            if dist > span:
                span = dist
    if span <= _OFFSET_RADIUS_EPS_MM:
        return None
    out = {
        'kind':      'parabolic_cylinder',
        'center':    center,
        'axis':      axis,
        'major_dir': major_dir,
        'major':     r_maj,
        'minor':     r_min,
        'poles':     parsed,
        'span':      span,
    }
    if bbox is not None:
        out['bbox'] = bbox
    return out

def offset_parabolic_cylinder_attrs(basis, offset_mm, bbox=None):
    """Identity for Offset of a parabolic-cylinder leftover.

    Wave 175: the offset of a parabolic cylinder is
    not another parabolic cylinder with grown poles /
    semi-axes. Do **not** invent grown poles.
    Identity is the basis leftover + leftover offset.
    A collapsed branch (``span + offset ≤ 0``) stays
    ``other``. Offset-0 is the authored leftover, not
    a rebuild — Wave 158 laptop ``b0a1ff41`` lost
    ``Housing.plane_0``. A circular cylinder /
    elliptic cylinder / hyperbolic cylinder /
    elliptic cone / elliptic paraboloid / bilinear
    saddle / generic dish / plane / extrusion basis
    returns ``None`` so those paths stay first-class.
    Opposite slab planes never take this path. Pure
    so the sandbox can pin the gate without OCC.
    """
    if not isinstance(basis, dict):
        return None
    if basis.get('kind') != 'parabolic_cylinder':
        return None
    try:
        delta = float(offset_mm)
    except (TypeError, ValueError):
        return None
    if abs(delta) <= _OFFSET_RADIUS_EPS_MM:
        return None
    built = parabolic_cylinder_attrs(basis.get('poles'), bbox)
    if built is None:
        return None
    try:
        span = float(built.get('span') or 0.0)
    except (TypeError, ValueError):
        return None
    if span + delta <= _OFFSET_RADIUS_EPS_MM:
        return None
    out = dict(built)
    out['offset'] = delta
    if bbox is not None:
        out['bbox'] = bbox
    elif basis.get('bbox') is not None:
        out['bbox'] = basis['bbox']
    return out

def _parabolic_cylinder_handle_as_analytic(geom, bbox=None):
    """Attrs from a parabolic-cylinder leftover, or ``None``.

    Wave 175: unwrap ``RectangularTrimmedSurface`` and
    classify a degree 2×1 parabolic cylinder
    (BezierSurface or a single-span BSplineSurface of
    the same poles). A circular cylinder stays on the
    #956 path. A flattened elliptic cylinder stays on
    the #1094 path. An opened hyperbolic cylinder
    stays on the #1100 path. A concurrent-ruling
    elliptic cone stays on the #1089 path. A
    degree-2 elliptic paraboloid stays on the #1083
    path. A bilinear saddle stays on the #1077 path.
    A planar patch stays on the #947 / #896 path. A
    SurfaceOfLinearExtrusion bezier stays on the
    #999 path. An extruded-parabola leftover stays
    on the #987 path. A generic dish stays on the
    #1022 path. Not a redo of
    OffsetCylinderLeftover (#956),
    OffsetHyperbolicCylinderLeftover (#1100),
    OffsetEllipticCylinderLeftover (#1094),
    OffsetEllipticConeLeftover (#1089),
    OffsetEllipticParaboloidLeftover (#1083),
    OffsetExtrudedParabolaLeftover (#987), or
    OffsetBezierSurfaceLeftover (#1022).
    """
    if geom is None:
        return None
    found = _bezier_surface_identity(geom)
    if found is None:
        return None
    poles, _weights, du, dv = found
    if not ((du == 2 and dv == 1) or (du == 1 and dv == 2)):
        return None
    return parabolic_cylinder_attrs(poles, bbox)

def _offset_parabolic_cylinder_handle_as_analytic(geom, bbox=None):
    """Attrs from Offset of a parabolic-cylinder leftover, or ``None``.

    Wave 175: unwrap ``RectangularTrimmedSurface`` and read
    the ``Geom_OffsetSurface``. Classify the basis as
    ``parabolic_cylinder``, then keep the leftover
    offset as an identity field. Do **not** invent
    grown poles / semi-axes — the offset of a
    parabolic cylinder is not a grown parabolic
    cylinder (plane-phantom 0 / Decision 9 style:
    do not invent an analytic). A circular cylinder
    stays on the #956 path. A hyperbolic cylinder
    stays on the #1100 path. An elliptic cylinder
    stays on the #1094 path. An elliptic cone stays
    on the #1089 path. An elliptic paraboloid stays
    on the #1083 path. A nested Offset wrap stays on
    the Wave 166 path. A collapsed branch stays
    ``other``. Opposite slab planes never take this
    path. Not a redo of
    OffsetHyperbolicCylinderLeftover (#1100),
    OffsetEllipticCylinderLeftover (#1094),
    OffsetEllipticConeLeftover (#1089),
    OffsetEllipticParaboloidLeftover (#1083),
    OffsetHyperbolicParaboloidLeftover (#1077),
    OffsetCylinderLeftover (#956),
    OffsetExtrudedParabolaLeftover (#987), or
    OffsetBezierSurfaceLeftover (#1022).
    """
    if geom is None:
        return None
    peeled = _peel_trimmed_surface(geom)
    offset_h = _downcast_offset_surface(peeled)
    if offset_h is not None:
        basis = _offset_basis_surface(offset_h)
        if basis is not None:
            leftover = _parabolic_cylinder_handle_as_analytic(basis, bbox)
            if (leftover is not None
                    and leftover.get('kind') == 'parabolic_cylinder'):
                delta = _offset_distance(offset_h)
                if delta is None:
                    return None
                existing = 0.0
                try:
                    existing = float(leftover.get('offset') or 0.0)
                except (TypeError, ValueError):
                    existing = 0.0
                combined = delta + existing
                if abs(combined) <= _OFFSET_RADIUS_EPS_MM:
                    return None
                return offset_parabolic_cylinder_attrs(
                    leftover, combined, bbox)
            if leftover is not None:
                return None
        return None
    # Sewn leftover write: degree 2×1 parabolic
    # cylinder, no Offset wrap.
    return _parabolic_cylinder_handle_as_analytic(peeled, bbox)

def _parabolic_cylinder_leftover_kind(geom, bbox=None):
    """Kind of a parabolic-cylinder leftover, or ``None``.

    Peel RectangularTrimmed and Offset. A degree 2×1
    parabolic cylinder is ``parabolic_cylinder`` —
    not a canal, pipe, circular cylinder, elliptic
    cylinder, hyperbolic cylinder, or generic bezier
    dish. Canal / pipe Offset-iso sampling must not
    steal this leftover (laptop ``3dd75479``).
    """
    if geom is None:
        return None
    found = _parabolic_cylinder_handle_as_analytic(geom, bbox)
    if found is None:
        found = _offset_parabolic_cylinder_handle_as_analytic(geom, bbox)
    if found is None:
        return None
    kind = found.get('kind')
    if kind == 'parabolic_cylinder':
        return kind
    return None

def _normalize_hyperbolic_cone_sections(poles):
    """Return two 3-pole sections (rulings along V), or ``None``."""
    if poles is None or len(poles) < 2 or len(poles[0]) < 2:
        return None
    n_v = len(poles)
    n_u = len(poles[0])
    if n_u == 3 and n_v == 2:
        return poles[0], poles[1]
    if n_u == 2 and n_v == 3:
        return (
            (poles[0][0], poles[1][0], poles[2][0]),
            (poles[0][1], poles[1][1], poles[2][1]),
        )
    return None

def _hyperbolic_cone_row_is_point(row, eps=1e-9):
    origin = row[0]
    return all(
        math.sqrt(sum((pt[i] - origin[i]) ** 2 for i in range(3))) <= eps
        for pt in row[1:])

def _poles_are_hyperbolic_cone(poles, eps=1e-9):
    """True when 3×2 / 2×3 poles are a hyperbolic-cone leftover.

    Concurrent rulings meet at one apex. The larger
    section is not circular — a circular cone stays
    on #944 / #913. The mid-pole sits *outside* the
    circular case (farther from the axis than the
    endpoints). The flattened complementary branch
    (r_mid < r_end) is the Wave 172 elliptic-cone
    leftover (#1089). Parallel rulings stay on the
    cylinder leftovers. A planar patch is not this
    leftover. Pure so the sandbox can pin the gate
    without OCC.
    """
    sections = _normalize_hyperbolic_cone_sections(poles)
    if sections is None:
        return False
    if _bezier_surface_poles_are_planar(poles, eps):
        return False
    # Concurrent rulings. Parallel rulings are the
    # cylinder leftovers (#1094 / #1100 / #1107).
    if _bezier_surface_poles_are_extrusion(poles, eps):
        return False
    row0, row1 = sections
    if _hyperbolic_cone_row_is_point(row0, eps) and (
            _hyperbolic_cone_row_is_point(row1, eps)):
        return False
    if _hyperbolic_cone_row_is_point(row1, eps):
        apex = row1[0]
    elif _hyperbolic_cone_row_is_point(row0, eps):
        apex = row0[0]
        row0, row1 = row1, row0
    else:
        apex = _lines_meet(row0[0], row1[0], row0[1], row1[1], eps)
        if apex is None:
            return False
        if not _point_on_line(apex, row0[2], row1[2], eps):
            return False
    larger = row0
    mid0 = tuple(0.5 * (row0[0][k] + row0[-1][k]) for k in range(3))
    mid1 = tuple(0.5 * (row1[0][k] + row1[-1][k]) for k in range(3))
    if math.sqrt(sum((mid1[i] - apex[i]) ** 2 for i in range(3))) > (
            math.sqrt(sum((mid0[i] - apex[i]) ** 2 for i in range(3)))):
        larger = row1
        mid0 = mid1
    axis = _dir3(tuple(mid0[i] - apex[i] for i in range(3)))
    if axis is None:
        return False
    radii = _section_radii(larger, apex, axis)
    if min(radii) <= eps:
        return False
    if max(radii) - min(radii) <= eps * max(1.0, max(radii)):
        return False
    # Mid-pole farther than the endpoints: hyperbolic.
    # Flattened (r_mid < r_end) stays on #1089.
    r_mid = radii[1]
    r_end = max(radii[0], radii[-1])
    if r_mid <= r_end + eps * max(1.0, r_mid):
        return False
    return True

def hyperbolic_cone_attrs(poles, bbox=None):
    """Identity dict for a hyperbolic-cone leftover, or ``None``.

    Wave 176: a degree 2×1 (3×2 poles) or 1×2 (2×3)
    ruled leftover whose rulings meet at one apex and
    whose section opens wider than a circle. Do
    **not** invent grown poles / semi-axes. A
    circular cone returns ``None`` so #944 / #913 stay
    first-class. A flattened elliptic cone returns
    ``None`` so #1089 stays first-class. A planar
    patch returns ``None`` so #947 / #896 stay
    first-class. A ruled extrusion returns ``None`` so
    #999 stays first-class. A bilinear saddle returns
    ``None`` so #1077 stays first-class. A degree-2
    elliptic paraboloid returns ``None`` so #1083
    stays first-class. A generic dish returns ``None``
    so #1022 stays first-class. ``center`` is the pole
    centroid. ``span`` is the max pole distance from
    the centre — the collapse size for an inward
    offset. Pure so the sandbox can pin the gate
    without OCC.
    """
    parsed = _parse_bezier_surface_poles(poles)
    if parsed is None:
        return None
    if not _poles_are_hyperbolic_cone(parsed):
        return None
    sections = _normalize_hyperbolic_cone_sections(parsed)
    if sections is None:
        return None
    row0, row1 = sections
    if _hyperbolic_cone_row_is_point(row1):
        apex = row1[0]
    elif _hyperbolic_cone_row_is_point(row0):
        apex = row0[0]
        row0, row1 = row1, row0
    else:
        apex = _lines_meet(row0[0], row1[0], row0[1], row1[1])
        if apex is None:
            return None
    mid0 = tuple(0.5 * (row0[0][k] + row0[-1][k]) for k in range(3))
    mid1 = tuple(0.5 * (row1[0][k] + row1[-1][k]) for k in range(3))
    larger = row0
    if math.sqrt(sum((mid1[i] - apex[i]) ** 2 for i in range(3))) > (
            math.sqrt(sum((mid0[i] - apex[i]) ** 2 for i in range(3)))):
        larger = row1
        mid0 = mid1
    axis = _dir3(tuple(mid0[i] - apex[i] for i in range(3)))
    if axis is None:
        return None
    radii = _section_radii(larger, apex, axis)
    r_maj = max(radii)
    r_min = min(radii)
    chord = tuple(larger[-1][i] - larger[0][i] for i in range(3))
    major_dir = _dir3(chord)
    if major_dir is None:
        nxt = tuple(larger[1][i] - larger[0][i] for i in range(3))
        major_dir = _dir3(nxt)
    if major_dir is None:
        return None
    n_poles = sum(len(row) for row in parsed)
    center = tuple(
        sum(pt[k] for row in parsed for pt in row) / float(n_poles)
        for k in range(3))
    span = 0.0
    for row in parsed:
        for pole in row:
            dist = math.sqrt(sum((pole[i] - center[i]) ** 2 for i in range(3)))
            if dist > span:
                span = dist
    if span <= _OFFSET_RADIUS_EPS_MM:
        return None
    out = {
        'kind':      'hyperbolic_cone',
        'apex':      apex,
        'center':    center,
        'axis':      axis,
        'major_dir': major_dir,
        'major':     r_maj,
        'minor':     r_min,
        'poles':     parsed,
        'span':      span,
    }
    if bbox is not None:
        out['bbox'] = bbox
    return out

def offset_hyperbolic_cone_attrs(basis, offset_mm, bbox=None):
    """Identity for Offset of a hyperbolic-cone leftover.

    Wave 176: the offset of a hyperbolic cone is not
    another hyperbolic cone with grown poles / semi-axes.
    Do **not** invent grown poles. Identity is the basis
    leftover + leftover offset. A collapsed branch
    (``span + offset ≤ 0``) stays ``other``. Offset-0
    is the authored leftover, not a rebuild — Wave 158
    laptop ``b0a1ff41`` lost ``Housing.plane_0``. A
    circular cone / elliptic cone / elliptic paraboloid
    / bilinear saddle / generic dish / plane / extrusion
    basis returns ``None`` so those paths stay
    first-class. Opposite slab planes never take this
    path. Pure so the sandbox can pin the gate without
    OCC.
    """
    if not isinstance(basis, dict):
        return None
    if basis.get('kind') != 'hyperbolic_cone':
        return None
    try:
        delta = float(offset_mm)
    except (TypeError, ValueError):
        return None
    if abs(delta) <= _OFFSET_RADIUS_EPS_MM:
        return None
    built = hyperbolic_cone_attrs(basis.get('poles'), bbox)
    if built is None:
        return None
    try:
        span = float(built.get('span') or 0.0)
    except (TypeError, ValueError):
        return None
    if span + delta <= _OFFSET_RADIUS_EPS_MM:
        return None
    out = dict(built)
    out['offset'] = delta
    if bbox is not None:
        out['bbox'] = bbox
    elif basis.get('bbox') is not None:
        out['bbox'] = basis['bbox']
    return out

def _hyperbolic_cone_handle_as_analytic(geom, bbox=None):
    """Attrs from a hyperbolic-cone leftover, or ``None``.

    Wave 176: unwrap ``RectangularTrimmedSurface`` and
    classify a degree 2×1 hyperbolic cone (BezierSurface
    or a single-span BSplineSurface of the same poles).
    A circular cone stays on the #944 / #913 path. A
    flattened elliptic cone stays on the #1089 path. A
    degree-2 elliptic paraboloid stays on the #1083
    path. A bilinear saddle stays on the #1077 path. A
    planar patch stays on the #947 / #896 path. A
    ruled extrusion stays on the #999 path. A generic
    dish stays on the #1022 path. Not a redo of
    OffsetConeLeftover (#944), OffsetCone (#913),
    OffsetEllipticConeLeftover (#1089),
    OffsetEllipticParaboloidLeftover (#1083), or
    OffsetBezierSurfaceLeftover (#1022).
    """
    if geom is None:
        return None
    found = _bezier_surface_identity(geom)
    if found is None:
        return None
    poles, _weights, du, dv = found
    if not ((du == 2 and dv == 1) or (du == 1 and dv == 2)):
        return None
    return hyperbolic_cone_attrs(poles, bbox)

def _offset_hyperbolic_cone_handle_as_analytic(geom, bbox=None):
    """Attrs from Offset of a hyperbolic-cone leftover, or ``None``.

    Wave 176: unwrap ``RectangularTrimmedSurface`` and read
    the ``Geom_OffsetSurface``. Classify the basis as
    ``hyperbolic_cone``, then keep the leftover offset as
    an identity field. Do **not** invent grown poles /
    semi-axes — the offset of a hyperbolic cone is not
    a grown hyperbolic cone (plane-phantom 0 / Decision 9
    style: do not invent an analytic). A circular cone
    stays on the #944 / #913 path. An elliptic cone
    stays on the #1089 path. An elliptic paraboloid
    stays on the #1083 path. A nested Offset wrap stays
    on the Wave 166 path. A collapsed branch stays
    ``other``. Opposite slab planes never take this
    path. Not a redo of
    OffsetParabolicCylinderLeftover (#1107),
    OffsetHyperbolicCylinderLeftover (#1100),
    OffsetEllipticCylinderLeftover (#1094),
    OffsetEllipticConeLeftover (#1089),
    OffsetEllipticParaboloidLeftover (#1083),
    OffsetHyperbolicParaboloidLeftover (#1077),
    OffsetConeLeftover (#944), OffsetCone (#913), or
    OffsetBezierSurfaceLeftover (#1022).
    """
    if geom is None:
        return None
    peeled = _peel_trimmed_surface(geom)
    offset_h = _downcast_offset_surface(peeled)
    if offset_h is not None:
        basis = _offset_basis_surface(offset_h)
        if basis is not None:
            leftover = _hyperbolic_cone_handle_as_analytic(basis, bbox)
            if (leftover is not None
                    and leftover.get('kind') == 'hyperbolic_cone'):
                delta = _offset_distance(offset_h)
                if delta is None:
                    return None
                existing = 0.0
                try:
                    existing = float(leftover.get('offset') or 0.0)
                except (TypeError, ValueError):
                    existing = 0.0
                combined = delta + existing
                if abs(combined) <= _OFFSET_RADIUS_EPS_MM:
                    return None
                return offset_hyperbolic_cone_attrs(
                    leftover, combined, bbox)
            if leftover is not None:
                return None
        return None
    # Sewn leftover write: degree 2×1 hyperbolic cone,
    # no Offset wrap.
    return _hyperbolic_cone_handle_as_analytic(peeled, bbox)

def _hyperbolic_cone_leftover_kind(geom, bbox=None):
    """Kind of a hyperbolic-cone leftover, or ``None``.

    Peel RectangularTrimmed and Offset. A degree 2×1
    hyperbolic cone is ``hyperbolic_cone`` — not a
    canal, pipe, circular cone, elliptic cone, or
    generic bezier dish. Canal / pipe Offset-iso
    sampling must not steal this leftover (laptop
    ``3dd75479``).
    """
    if geom is None:
        return None
    found = _hyperbolic_cone_handle_as_analytic(geom, bbox)
    if found is None:
        found = _offset_hyperbolic_cone_handle_as_analytic(geom, bbox)
    if found is None:
        return None
    kind = found.get('kind')
    if kind == 'hyperbolic_cone':
        return kind
    return None

def _normalize_parabolic_cone_sections(poles):
    """Return two 3-pole sections (rulings along V), or ``None``."""
    if poles is None or len(poles) < 2 or len(poles[0]) < 2:
        return None
    n_v = len(poles)
    n_u = len(poles[0])
    if n_u == 3 and n_v == 2:
        return poles[0], poles[1]
    if n_u == 2 and n_v == 3:
        return (
            (poles[0][0], poles[1][0], poles[2][0]),
            (poles[0][1], poles[1][1], poles[2][1]),
        )
    return None

def _parabolic_cone_row_is_point(row, eps=1e-9):
    origin = row[0]
    return all(
        math.sqrt(sum((pt[i] - origin[i]) ** 2 for i in range(3))) <= eps
        for pt in row[1:])

def _poles_are_parabolic_cone(poles, eps=1e-9):
    """True when 3×2 / 2×3 poles are a parabolic-cone leftover.

    Concurrent rulings meet at one apex. The larger
    section has equal radii from the axis — the
    unused leftover after the flattened Wave 172
    elliptic-cone (#1089) and the opened Wave 176
    hyperbolic-cone (#1113). The mid-pole sits *off*
    the chord bisector so the isosceles circular
    case stays on #944 / #913. Parallel rulings stay
    on the cylinder leftovers. A planar patch is not
    this leftover. Pure so the sandbox can pin the
    gate without OCC.
    """
    sections = _normalize_parabolic_cone_sections(poles)
    if sections is None:
        return False
    if _bezier_surface_poles_are_planar(poles, eps):
        return False
    # Concurrent rulings. Parallel rulings are the
    # cylinder leftovers (#1094 / #1100 / #1107).
    if _bezier_surface_poles_are_extrusion(poles, eps):
        return False
    row0, row1 = sections
    if _parabolic_cone_row_is_point(row0, eps) and (
            _parabolic_cone_row_is_point(row1, eps)):
        return False
    if _parabolic_cone_row_is_point(row1, eps):
        apex = row1[0]
    elif _parabolic_cone_row_is_point(row0, eps):
        apex = row0[0]
        row0, row1 = row1, row0
    else:
        apex = _lines_meet(row0[0], row1[0], row0[1], row1[1], eps)
        if apex is None:
            return False
        if not _point_on_line(apex, row0[2], row1[2], eps):
            return False
    larger = row0
    mid0 = tuple(0.5 * (row0[0][k] + row0[-1][k]) for k in range(3))
    mid1 = tuple(0.5 * (row1[0][k] + row1[-1][k]) for k in range(3))
    if math.sqrt(sum((mid1[i] - apex[i]) ** 2 for i in range(3))) > (
            math.sqrt(sum((mid0[i] - apex[i]) ** 2 for i in range(3)))):
        larger = row1
        mid0 = mid1
    axis = _dir3(tuple(mid0[i] - apex[i] for i in range(3)))
    if axis is None:
        return False
    radii = _section_radii(larger, apex, axis)
    if min(radii) <= eps:
        return False
    # Equal radii: unused after #1089 / #1113.
    # Flattened (r_mid < r_end) stays on #1089.
    # Opened (r_mid > r_end) stays on #1113.
    if max(radii) - min(radii) > eps * max(1.0, max(radii)):
        return False
    # Mid-pole on the chord bisector is the
    # circular #944 / #913 case. Off-bisector
    # is this leftover (non-isosceles).
    chord = tuple(larger[-1][i] - larger[0][i] for i in range(3))
    to_mid = tuple(larger[1][i] - mid0[i] for i in range(3))
    along = sum(to_mid[i] * chord[i] for i in range(3))
    chord2 = sum(c * c for c in chord)
    if abs(along) <= eps * max(1.0, chord2):
        return False
    return True

def parabolic_cone_attrs(poles, bbox=None):
    """Identity dict for a parabolic-cone leftover, or ``None``.

    Wave 177: a degree 2×1 (3×2 poles) or 1×2 (2×3)
    ruled leftover whose rulings meet at one apex and
    whose section is the unused equal-radii case
    after #1089 / #1113, mid-pole off the chord
    bisector. Do **not** invent grown poles /
    semi-axes. A circular cone returns ``None`` so
    #944 / #913 stay first-class. A flattened
    elliptic cone returns ``None`` so #1089 stays
    first-class. An opened hyperbolic cone returns
    ``None`` so #1113 stays first-class. A planar
    patch returns ``None`` so #947 / #896 stay
    first-class. A ruled extrusion returns ``None``
    so #999 stays first-class. A bilinear saddle
    returns ``None`` so #1077 stays first-class. A
    degree-2 elliptic paraboloid returns ``None`` so
    #1083 stays first-class. A generic dish returns
    ``None`` so #1022 stays first-class. ``center``
    is the pole centroid. ``span`` is the max pole
    distance from the centre — the collapse size
    for an inward offset. Pure so the sandbox can
    pin the gate without OCC.
    """
    parsed = _parse_bezier_surface_poles(poles)
    if parsed is None:
        return None
    if not _poles_are_parabolic_cone(parsed):
        return None
    sections = _normalize_parabolic_cone_sections(parsed)
    if sections is None:
        return None
    row0, row1 = sections
    if _parabolic_cone_row_is_point(row1):
        apex = row1[0]
    elif _parabolic_cone_row_is_point(row0):
        apex = row0[0]
        row0, row1 = row1, row0
    else:
        apex = _lines_meet(row0[0], row1[0], row0[1], row1[1])
        if apex is None:
            return None
    mid0 = tuple(0.5 * (row0[0][k] + row0[-1][k]) for k in range(3))
    mid1 = tuple(0.5 * (row1[0][k] + row1[-1][k]) for k in range(3))
    larger = row0
    if math.sqrt(sum((mid1[i] - apex[i]) ** 2 for i in range(3))) > (
            math.sqrt(sum((mid0[i] - apex[i]) ** 2 for i in range(3)))):
        larger = row1
        mid0 = mid1
    axis = _dir3(tuple(mid0[i] - apex[i] for i in range(3)))
    if axis is None:
        return None
    radii = _section_radii(larger, apex, axis)
    r_maj = max(radii)
    r_min = min(radii)
    chord = tuple(larger[-1][i] - larger[0][i] for i in range(3))
    major_dir = _dir3(chord)
    if major_dir is None:
        nxt = tuple(larger[1][i] - larger[0][i] for i in range(3))
        major_dir = _dir3(nxt)
    if major_dir is None:
        return None
    n_poles = sum(len(row) for row in parsed)
    center = tuple(
        sum(pt[k] for row in parsed for pt in row) / float(n_poles)
        for k in range(3))
    span = 0.0
    for row in parsed:
        for pole in row:
            dist = math.sqrt(sum((pole[i] - center[i]) ** 2 for i in range(3)))
            if dist > span:
                span = dist
    if span <= _OFFSET_RADIUS_EPS_MM:
        return None
    out = {
        'kind':      'parabolic_cone',
        'apex':      apex,
        'center':    center,
        'axis':      axis,
        'major_dir': major_dir,
        'major':     r_maj,
        'minor':     r_min,
        'poles':     parsed,
        'span':      span,
    }
    if bbox is not None:
        out['bbox'] = bbox
    return out

def offset_parabolic_cone_attrs(basis, offset_mm, bbox=None):
    """Identity for Offset of a parabolic-cone leftover.

    Wave 177: the offset of a parabolic cone is not
    another parabolic cone with grown poles / semi-axes.
    Do **not** invent grown poles. Identity is the basis
    leftover + leftover offset. A collapsed branch
    (``span + offset ≤ 0``) stays ``other``. Offset-0
    is the authored leftover, not a rebuild — Wave 158
    laptop ``b0a1ff41`` lost ``Housing.plane_0``. A
    circular cone / elliptic cone / hyperbolic cone /
    elliptic paraboloid / bilinear saddle / generic
    dish / plane / extrusion basis returns ``None`` so
    those paths stay first-class. Opposite slab planes
    never take this path. Pure so the sandbox can pin
    the gate without OCC.
    """
    if not isinstance(basis, dict):
        return None
    if basis.get('kind') != 'parabolic_cone':
        return None
    try:
        delta = float(offset_mm)
    except (TypeError, ValueError):
        return None
    if abs(delta) <= _OFFSET_RADIUS_EPS_MM:
        return None
    built = parabolic_cone_attrs(basis.get('poles'), bbox)
    if built is None:
        return None
    try:
        span = float(built.get('span') or 0.0)
    except (TypeError, ValueError):
        return None
    if span + delta <= _OFFSET_RADIUS_EPS_MM:
        return None
    out = dict(built)
    out['offset'] = delta
    if bbox is not None:
        out['bbox'] = bbox
    elif basis.get('bbox') is not None:
        out['bbox'] = basis['bbox']
    return out

def _parabolic_cone_handle_as_analytic(geom, bbox=None):
    """Attrs from a parabolic-cone leftover, or ``None``.

    Wave 177: unwrap ``RectangularTrimmedSurface`` and
    classify a degree 2×1 parabolic cone (BezierSurface
    or a single-span BSplineSurface of the same poles).
    A circular cone stays on the #944 / #913 path. A
    flattened elliptic cone stays on the #1089 path. An
    opened hyperbolic cone stays on the #1113 path. A
    degree-2 elliptic paraboloid stays on the #1083
    path. A bilinear saddle stays on the #1077 path. A
    planar patch stays on the #947 / #896 path. A
    ruled extrusion stays on the #999 path. A generic
    dish stays on the #1022 path. Not a redo of
    OffsetConeLeftover (#944), OffsetCone (#913),
    OffsetHyperbolicConeLeftover (#1113),
    OffsetEllipticConeLeftover (#1089),
    OffsetParabolicCylinderLeftover (#1107),
    OffsetEllipticParaboloidLeftover (#1083), or
    OffsetBezierSurfaceLeftover (#1022).
    """
    if geom is None:
        return None
    found = _bezier_surface_identity(geom)
    if found is None:
        return None
    poles, _weights, du, dv = found
    if not ((du == 2 and dv == 1) or (du == 1 and dv == 2)):
        return None
    return parabolic_cone_attrs(poles, bbox)

def _offset_parabolic_cone_handle_as_analytic(geom, bbox=None):
    """Attrs from Offset of a parabolic-cone leftover, or ``None``.

    Wave 177: unwrap ``RectangularTrimmedSurface`` and read
    the ``Geom_OffsetSurface``. Classify the basis as
    ``parabolic_cone``, then keep the leftover offset as
    an identity field. Do **not** invent grown poles /
    semi-axes — the offset of a parabolic cone is not
    a grown parabolic cone (plane-phantom 0 / Decision 9
    style: do not invent an analytic). A circular cone
    stays on the #944 / #913 path. An elliptic cone
    stays on the #1089 path. A hyperbolic cone stays
    on the #1113 path. An elliptic paraboloid stays
    on the #1083 path. A nested Offset wrap stays
    on the Wave 166 path. A collapsed branch stays
    ``other``. Opposite slab planes never take this
    path. Not a redo of
    OffsetHyperbolicConeLeftover (#1113),
    OffsetParabolicCylinderLeftover (#1107),
    OffsetHyperbolicCylinderLeftover (#1100),
    OffsetEllipticCylinderLeftover (#1094),
    OffsetEllipticConeLeftover (#1089),
    OffsetEllipticParaboloidLeftover (#1083),
    OffsetHyperbolicParaboloidLeftover (#1077),
    OffsetConeLeftover (#944), OffsetCone (#913), or
    OffsetBezierSurfaceLeftover (#1022).
    """
    if geom is None:
        return None
    peeled = _peel_trimmed_surface(geom)
    offset_h = _downcast_offset_surface(peeled)
    if offset_h is not None:
        basis = _offset_basis_surface(offset_h)
        if basis is not None:
            leftover = _parabolic_cone_handle_as_analytic(basis, bbox)
            if (leftover is not None
                    and leftover.get('kind') == 'parabolic_cone'):
                delta = _offset_distance(offset_h)
                if delta is None:
                    return None
                existing = 0.0
                try:
                    existing = float(leftover.get('offset') or 0.0)
                except (TypeError, ValueError):
                    existing = 0.0
                combined = delta + existing
                if abs(combined) <= _OFFSET_RADIUS_EPS_MM:
                    return None
                return offset_parabolic_cone_attrs(
                    leftover, combined, bbox)
            if leftover is not None:
                return None
        return None
    # Sewn leftover write: degree 2×1 parabolic cone,
    # no Offset wrap.
    return _parabolic_cone_handle_as_analytic(peeled, bbox)

def _parabolic_cone_leftover_kind(geom, bbox=None):
    """Kind of a parabolic-cone leftover, or ``None``.

    Peel RectangularTrimmed and Offset. A degree 2×1
    parabolic cone is ``parabolic_cone`` — not a
    canal, pipe, circular cone, elliptic cone,
    hyperbolic cone, or generic bezier dish. Canal /
    pipe Offset-iso sampling must not steal this
    leftover (laptop ``3dd75479``).
    """
    if geom is None:
        return None
    found = _parabolic_cone_handle_as_analytic(geom, bbox)
    if found is None:
        found = _offset_parabolic_cone_handle_as_analytic(geom, bbox)
    if found is None:
        return None
    kind = found.get('kind')
    if kind == 'parabolic_cone':
        return kind
    return None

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

def offset_other_attrs(basis, offset_mm, bbox=None):
    """Identity for Offset of an ``other`` leftover.

    Wave 178: the offset of an unclassified leftover
    (oblique circle extrusion, tilted-circle
    revolution) is not a grown analytic. Do **not**
    invent a kind. Identity is ``other`` + leftover
    offset + leftover fields (pull / circle). Face
    bbox is not identity — two RectangularTrimmed
    peels of one Offset wall disagree. Offset-0 is
    the authored leftover, not a rebuild — Wave 158
    laptop ``b0a1ff41`` lost ``Housing.plane_0``. A
    named leftover basis (plane / cylinder / cone /
    sphere / torus / curve leftovers / dishes /
    canal / pipe / loft / quadrics) returns ``None``
    so those paths stay first-class. Opposite slab
    planes never take this path. Pure so the sandbox
    can pin the gate without OCC.
    """
    if not isinstance(basis, dict):
        return None
    if basis.get('kind') != 'other':
        return None
    try:
        delta = float(offset_mm)
    except (TypeError, ValueError):
        return None
    if abs(delta) <= _OFFSET_RADIUS_EPS_MM:
        return None
    out = {'kind': 'other', 'offset': delta}
    for key in _OTHER_LEFTOVER_IDENTITY_KEYS:
        if basis.get(key) is not None:
            out[key] = basis[key]
    if bbox is not None:
        out['bbox'] = bbox
    elif basis.get('bbox') is not None:
        out['bbox'] = basis['bbox']
    return out

def _offset_other_handle_as_analytic(geom, bbox=None):
    """Attrs from Offset of an ``other`` leftover, or ``None``.

    Wave 178: unwrap ``RectangularTrimmedSurface`` and
    read the ``Geom_OffsetSurface``. The basis is a
    ``SurfaceOfLinearExtrusion`` or
    ``SurfaceOfRevolution`` that named leftover
    handles already refused (oblique circle
    extrusion, tilted-circle revolution). Keep the
    leftover offset as an identity field. Do **not**
    invent an analytic kind — bbox-only. A named
    extrusion / revolution leftover stays first-class.
    A nested Offset wrap of a five-analytic stays
    on the Wave 166 path. A nested Offset wrap of
    an other leftover stays on Wave 179. A
    triple-nested Offset wrap of an other leftover
    stays on Wave 180. A quadruple-nested Offset
    wrap of an other leftover stays on Wave 181. A
    quintuple-nested Offset wrap of an other leftover
    stays on Wave 182. A sextuple-nested Offset wrap
    of an other leftover stays on Wave 183. A
    septuple-nested Offset wrap of an other leftover
    stays on Wave 184. An octuple-nested Offset wrap
    of an other leftover stays on Wave 185. A
    nonuple-nested Offset wrap of an other leftover
    stays on Wave 186. A decuple-nested Offset wrap
    of an other leftover stays on Wave 187. An
    undecuple-nested Offset wrap of an other leftover
    stays on Wave 188. A duodecuple-nested Offset
    wrap of an other leftover stays on Wave 189. A
    tredecuple-nested Offset wrap of an other leftover
    stays on Wave 190. A quattuordecuple-nested Offset
    wrap of an other leftover stays on Wave 191. A
    quindecuple-nested Offset wrap of an other leftover
    stays on Wave 192. A sexdecuple-nested Offset wrap
    of an other leftover stays on Wave 193. A
    septdecuple-nested Offset wrap of an other leftover
    stays on Wave 194. An
    octodecuple-nested Offset wrap of an other leftover
    stays on Wave 195. A
    novemdecuple-nested Offset wrap of an other leftover
    stays on Wave 196. A
    vicenary-nested Offset wrap of an other leftover
    stays on Wave 197. An
    unviguple-nested Offset wrap of an other leftover
    stays on Wave 198. A
    duoviguple-nested Offset wrap of an other leftover
    stays on Wave 199. A
    treviguple-nested Offset wrap of an other leftover
    stays on Wave 200. A
    quattuorviguple-nested Offset wrap of an other leftover
    stays on Wave 201. A
    quinviguple-nested Offset wrap of an other leftover
    stays on Wave 202. A
    sexviguple-nested Offset wrap of an other leftover
    stays on Wave 203. A
    septviguple-nested Offset wrap of an other leftover
    stays on Wave 204. An
    octoviguple-nested Offset wrap of an other leftover
    stays on Wave 205. A
    novemviguple-nested Offset wrap of an other leftover
    stays on Wave 206. A
    trigintuple-nested Offset wrap of an other leftover
    stays on Wave 207. An
    untrigintuple-nested Offset wrap of an other leftover
    stays on Wave 208. A
    duotrigintuple-nested Offset wrap of an other leftover
    stays on Wave 210. A
    tretrigintuple-nested Offset wrap of an other leftover
    stays on Wave 211. A
    quattuortrigintuple-nested Offset wrap of an other leftover
    stays on Wave 212. A
    quintrigintuple-nested Offset wrap of an other leftover
    stays on Wave 213. A
    sextrigintuple-nested Offset wrap of an other leftover
    stays on Wave 214. A
    Bezier / BSpline / canal / pipe / loft / dish
    septtrigintuple-nested Offset wrap of an other leftover
    stays on Wave 215. An
    octotrigintuple-nested Offset wrap of an other leftover
    stays on Wave 216. A
    basis stays on those paths. Offset-0 stays
    authored (``Housing.plane_0``). Opposite slab
    planes never take this path. Not a redo of
    OffsetParabolicConeLeftover (#1119),
    OffsetHyperbolicConeLeftover (#1113),
    OffsetBezierSurfaceLeftover (#1022), or any
    named analytic leftover.
    """
    if geom is None:
        return None
    peeled = _peel_trimmed_surface(geom)
    offset_h = _downcast_offset_surface(peeled)
    if offset_h is None:
        return None
    basis = _offset_basis_surface(offset_h)
    if basis is None:
        return None
    basis_peeled = _peel_trimmed_surface(basis)
    if _downcast_offset_surface(basis_peeled) is not None:
        return None
    if (_downcast_extrusion_surface(basis_peeled) is None
            and _downcast_revolution_surface(basis_peeled) is None):
        return None
    named = _geom_extrusion_handle_as_analytic(basis_peeled)
    if named is None:
        named = _geom_revolution_handle_as_analytic(basis_peeled)
    if named is not None and named.get('kind') not in (None, 'other'):
        return None
    delta = _offset_distance(offset_h)
    if delta is None:
        return None
    existing = 0.0
    try:
        existing = float(named.get('offset') or 0.0) if named else 0.0
    except (TypeError, ValueError, AttributeError):
        existing = 0.0
    combined = delta + existing
    if abs(combined) <= _OFFSET_RADIUS_EPS_MM:
        return None
    leftover_basis = {'kind': 'other'}
    if bbox is not None:
        leftover_basis['bbox'] = bbox
    if named is not None and named.get('kind') == 'other':
        leftover_basis.update(
            {key: named[key] for key in _OTHER_LEFTOVER_IDENTITY_KEYS
             if named.get(key) is not None})
        leftover_basis['kind'] = 'other'
    return offset_other_attrs(leftover_basis, combined, bbox)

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

def _other_leftover_attrs_from_geom(geom, bbox=None):
    """Unclassified leftover-other attrs, or ``None``.

    Wave 209: peel RectangularTrimmed. Refuse an Offset
    wrap — that leftover stays on Wave 178–357. A named
    extrusion / revolution leftover stays first-class.
    DualBrep / CADFS parked.
    """
    if geom is None:
        return None
    peeled = _peel_trimmed_surface(geom)
    if _downcast_offset_surface(peeled) is not None:
        return None
    if (_downcast_extrusion_surface(peeled) is None
            and _downcast_revolution_surface(peeled) is None):
        return None
    named = _geom_extrusion_handle_as_analytic(peeled, bbox)
    if named is None:
        named = _geom_revolution_handle_as_analytic(peeled, bbox)
    if named is None or named.get('kind') != 'other':
        return None
    leftover = named.get('leftover')
    if leftover not in ('extrusion', 'revolution'):
        return None
    try:
        existing = float(named.get('offset') or 0.0)
    except (TypeError, ValueError):
        existing = 0.0
    if abs(existing) > _OFFSET_RADIUS_EPS_MM:
        return None
    return named

def _boolean_leftover_handle_as_analytic(geom, bbox=None, *, operation=None):
    """Attrs from a leftover wall after a boolean, or ``None``.

    Wave 209: unwrap ``RectangularTrimmedSurface``. The
    basis is a ``SurfaceOfLinearExtrusion`` or
    ``SurfaceOfRevolution`` that named leftover handles
    already refused (oblique circle extrusion,
    tilted-circle revolution). Keep leftover fields +
    ``operation``. Do **not** invent an analytic kind.
    An Offset wrap stays on Wave 178–357. A named
    leftover stays first-class. ``smooth_union`` is not
    this leftover. Offset-0 stays authored
    (``Housing.plane_0``). Opposite slab planes never
    take this path. Not a redo of #1363.
    """
    leftover_basis = _other_leftover_attrs_from_geom(geom, bbox)
    if leftover_basis is None:
        return None
    return boolean_leftover_attrs(leftover_basis, operation, bbox)

def _boolean_union_handle_as_analytic(geom, bbox=None):
    """Attrs from a leftover wall after Union, or ``None``."""
    return _boolean_leftover_handle_as_analytic(
        geom, bbox, operation='union')

def _boolean_difference_handle_as_analytic(geom, bbox=None):
    """Attrs from a leftover wall after Difference, or ``None``."""
    return _boolean_leftover_handle_as_analytic(
        geom, bbox, operation='difference')

def _boolean_intersection_handle_as_analytic(geom, bbox=None):
    """Attrs from a leftover wall after Intersection, or ``None``.

    A plane-only Common has no leftover wall to stamp
    (``Housing.plane_*`` — Wave 158 trap). The remnant
    must still be leftover extrusion / revolution after
    Intersection. Do not invent an analytic kind.
    """
    return _boolean_leftover_handle_as_analytic(
        geom, bbox, operation='intersection')

def offset_extruded_ellipse_attrs(basis, offset_mm, bbox=None):
    """Identity for Offset of an extruded-ellipse leftover.

    Wave 151: the offset of an elliptical cylinder is the
    extrusion of the offset curve, not another ellipse.
    Do **not** invent grown major / minor. Identity is the
    basis oval + pull + leftover offset. A collapsed oval
    (``min(major, minor) + offset ≤ 0``) stays ``other``.
    A non-ellipse basis returns ``None`` so the five
    analytics stay on :func:`offset_analytic_attrs`. Opposite
    slab planes never take this path. Pure so the sandbox
    can pin the gate without OCC.
    """
    if not isinstance(basis, dict):
        return None
    if basis.get('kind') != 'extruded_ellipse':
        return None
    try:
        delta = float(offset_mm)
    except (TypeError, ValueError):
        return None
    axis = _dir3(basis.get('axis'))
    major_dir = _dir3(basis.get('major_dir'))
    center = basis.get('center')
    major = basis.get('major')
    minor = basis.get('minor')
    if axis is None or major_dir is None or center is None:
        return None
    if major is None or minor is None:
        return None
    try:
        loc = tuple(float(c) for c in center)
        r_maj = float(major)
        r_min = float(minor)
    except (TypeError, ValueError):
        return None
    if len(loc) != 3 or r_maj <= 0.0 or r_min <= 0.0:
        return None
    if min(r_maj, r_min) + delta <= _OFFSET_RADIUS_EPS_MM:
        return None
    out = {
        'kind':      'extruded_ellipse',
        'center':    loc,
        'axis':      axis,
        'major_dir': major_dir,
        'major':     r_maj,
        'minor':     r_min,
        'offset':    delta,
    }
    if bbox is not None:
        out['bbox'] = bbox
    elif basis.get('bbox') is not None:
        out['bbox'] = basis['bbox']
    return out

def offset_revolved_ellipse_attrs(basis, offset_mm, bbox=None):
    """Identity for Offset of a revolved-ellipse leftover.

    Wave 152: the offset of a revolved ellipse is the
    revolution of the offset curve, not another revolved
    ellipse. Do **not** invent grown major / minor.
    Identity is the basis oval + axis + leftover offset.
    A collapsed oval (``min(major, minor) + offset ≤ 0``)
    stays ``other``. A non-ellipse basis returns ``None``
    so the five analytics stay on :func:`offset_analytic_attrs`
    and an extruded-ellipse leftover stays on
    :func:`offset_extruded_ellipse_attrs`. Opposite
    meridian / slab planes never take this path. Pure so
    the sandbox can pin the gate without OCC.
    """
    if not isinstance(basis, dict):
        return None
    if basis.get('kind') != 'revolved_ellipse':
        return None
    try:
        delta = float(offset_mm)
    except (TypeError, ValueError):
        return None
    axis = _dir3(basis.get('axis'))
    major_dir = _dir3(basis.get('major_dir'))
    center = basis.get('center')
    axis_point = basis.get('axis_point')
    major = basis.get('major')
    minor = basis.get('minor')
    if axis is None or major_dir is None or center is None:
        return None
    if major is None or minor is None:
        return None
    try:
        loc = tuple(float(c) for c in center)
        r_maj = float(major)
        r_min = float(minor)
    except (TypeError, ValueError):
        return None
    if len(loc) != 3 or r_maj <= 0.0 or r_min <= 0.0:
        return None
    if min(r_maj, r_min) + delta <= _OFFSET_RADIUS_EPS_MM:
        return None
    if axis_point is None:
        origin = loc
    else:
        try:
            origin = tuple(float(c) for c in axis_point)
        except (TypeError, ValueError):
            return None
        if len(origin) != 3:
            return None
    out = {
        'kind':       'revolved_ellipse',
        'center':     loc,
        'axis':       axis,
        'axis_point': origin,
        'major_dir':  major_dir,
        'major':      r_maj,
        'minor':      r_min,
        'offset':     delta,
    }
    if bbox is not None:
        out['bbox'] = bbox
    elif basis.get('bbox') is not None:
        out['bbox'] = basis['bbox']
    return out

def offset_extruded_hyperbola_attrs(basis, offset_mm, bbox=None):
    """Identity for Offset of an extruded-hyperbola leftover.

    Wave 153: the offset of a hyperbolic cylinder is the
    extrusion of the offset curve, not another hyperbola.
    Do **not** invent grown major / minor. Identity is the
    basis hyperbola + pull + leftover offset. A collapsed
    branch (``min(major, minor) + offset ≤ 0``) stays
    ``other``. A non-hyperbola basis returns ``None`` so
    the five analytics stay on :func:`offset_analytic_attrs`
    and an ellipse leftover stays on
    :func:`offset_extruded_ellipse_attrs` /
    :func:`offset_revolved_ellipse_attrs`. Opposite slab
    planes never take this path. Pure so the sandbox can
    pin the gate without OCC.
    """
    if not isinstance(basis, dict):
        return None
    if basis.get('kind') != 'extruded_hyperbola':
        return None
    try:
        delta = float(offset_mm)
    except (TypeError, ValueError):
        return None
    axis = _dir3(basis.get('axis'))
    major_dir = _dir3(basis.get('major_dir'))
    center = basis.get('center')
    major = basis.get('major')
    minor = basis.get('minor')
    if axis is None or major_dir is None or center is None:
        return None
    if major is None or minor is None:
        return None
    try:
        loc = tuple(float(c) for c in center)
        r_maj = float(major)
        r_min = float(minor)
    except (TypeError, ValueError):
        return None
    if len(loc) != 3 or r_maj <= 0.0 or r_min <= 0.0:
        return None
    if min(r_maj, r_min) + delta <= _OFFSET_RADIUS_EPS_MM:
        return None
    out = {
        'kind':      'extruded_hyperbola',
        'center':    loc,
        'axis':      axis,
        'major_dir': major_dir,
        'major':     r_maj,
        'minor':     r_min,
        'offset':    delta,
    }
    if bbox is not None:
        out['bbox'] = bbox
    elif basis.get('bbox') is not None:
        out['bbox'] = basis['bbox']
    return out

def offset_revolved_hyperbola_attrs(basis, offset_mm, bbox=None):
    """Identity for Offset of a revolved-hyperbola leftover.

    Wave 154: the offset of a revolved hyperbola is the
    revolution of the offset curve, not another revolved
    hyperbola. Do **not** invent grown major / minor.
    Identity is the basis hyperbola + axis + leftover offset.
    A collapsed branch (``min(major, minor) + offset ≤ 0``)
    stays ``other``. A non-hyperbola basis returns ``None``
    so the five analytics stay on :func:`offset_analytic_attrs`
    and an ellipse leftover stays on
    :func:`offset_extruded_ellipse_attrs` /
    :func:`offset_revolved_ellipse_attrs`. An extruded-
    hyperbola leftover stays on
    :func:`offset_extruded_hyperbola_attrs`. Opposite
    meridian / slab planes never take this path. Pure so
    the sandbox can pin the gate without OCC.
    """
    if not isinstance(basis, dict):
        return None
    if basis.get('kind') != 'revolved_hyperbola':
        return None
    try:
        delta = float(offset_mm)
    except (TypeError, ValueError):
        return None
    axis = _dir3(basis.get('axis'))
    major_dir = _dir3(basis.get('major_dir'))
    center = basis.get('center')
    axis_point = basis.get('axis_point')
    major = basis.get('major')
    minor = basis.get('minor')
    if axis is None or major_dir is None or center is None:
        return None
    if major is None or minor is None:
        return None
    try:
        loc = tuple(float(c) for c in center)
        r_maj = float(major)
        r_min = float(minor)
    except (TypeError, ValueError):
        return None
    if len(loc) != 3 or r_maj <= 0.0 or r_min <= 0.0:
        return None
    if min(r_maj, r_min) + delta <= _OFFSET_RADIUS_EPS_MM:
        return None
    if axis_point is None:
        origin = loc
    else:
        try:
            origin = tuple(float(c) for c in axis_point)
        except (TypeError, ValueError):
            return None
        if len(origin) != 3:
            return None
    out = {
        'kind':       'revolved_hyperbola',
        'center':     loc,
        'axis':       axis,
        'axis_point': origin,
        'major_dir':  major_dir,
        'major':      r_maj,
        'minor':      r_min,
        'offset':     delta,
    }
    if bbox is not None:
        out['bbox'] = bbox
    elif basis.get('bbox') is not None:
        out['bbox'] = basis['bbox']
    return out

def offset_extruded_parabola_attrs(basis, offset_mm, bbox=None):
    """Identity for Offset of an extruded-parabola leftover.

    Wave 155: the offset of a parabolic cylinder is the
    extrusion of the offset curve, not another parabola.
    Do **not** invent a grown focal. Identity is the
    basis parabola + pull + leftover offset. A collapsed
    branch (``focal + offset ≤ 0``) stays ``other``. A
    non-parabola basis returns ``None`` so the five
    analytics stay on :func:`offset_analytic_attrs` and
    an ellipse leftover stays on
    :func:`offset_extruded_ellipse_attrs` /
    :func:`offset_revolved_ellipse_attrs`. A hyperbola
    leftover stays on
    :func:`offset_extruded_hyperbola_attrs` /
    :func:`offset_revolved_hyperbola_attrs`. Opposite
    slab planes never take this path. Pure so the
    sandbox can pin the gate without OCC.
    """
    if not isinstance(basis, dict):
        return None
    if basis.get('kind') != 'extruded_parabola':
        return None
    try:
        delta = float(offset_mm)
    except (TypeError, ValueError):
        return None
    axis = _dir3(basis.get('axis'))
    major_dir = _dir3(basis.get('major_dir'))
    center = basis.get('center')
    focal = basis.get('focal')
    if axis is None or major_dir is None or center is None:
        return None
    if focal is None:
        return None
    try:
        loc = tuple(float(c) for c in center)
        foc = float(focal)
    except (TypeError, ValueError):
        return None
    if len(loc) != 3 or foc <= 0.0:
        return None
    if foc + delta <= _OFFSET_RADIUS_EPS_MM:
        return None
    out = {
        'kind':      'extruded_parabola',
        'center':    loc,
        'axis':      axis,
        'major_dir': major_dir,
        'focal':     foc,
        'offset':    delta,
    }
    if bbox is not None:
        out['bbox'] = bbox
    elif basis.get('bbox') is not None:
        out['bbox'] = basis['bbox']
    return out

def offset_revolved_parabola_attrs(basis, offset_mm, bbox=None):
    """Identity for Offset of a revolved-parabola leftover.

    Wave 156: the offset of a revolved parabola is the
    revolution of the offset curve, not another revolved
    parabola. Do **not** invent a grown focal. Identity
    is the basis parabola + axis + leftover offset. A
    collapsed branch (``focal + offset ≤ 0``) stays
    ``other``. A non-parabola basis returns ``None`` so
    the five analytics stay on :func:`offset_analytic_attrs`
    and an ellipse leftover stays on
    :func:`offset_extruded_ellipse_attrs` /
    :func:`offset_revolved_ellipse_attrs`. A hyperbola
    leftover stays on
    :func:`offset_extruded_hyperbola_attrs` /
    :func:`offset_revolved_hyperbola_attrs`. An extruded-
    parabola leftover stays on
    :func:`offset_extruded_parabola_attrs`. Opposite
    meridian / slab planes never take this path. Pure so
    the sandbox can pin the gate without OCC.
    """
    if not isinstance(basis, dict):
        return None
    if basis.get('kind') != 'revolved_parabola':
        return None
    try:
        delta = float(offset_mm)
    except (TypeError, ValueError):
        return None
    axis = _dir3(basis.get('axis'))
    major_dir = _dir3(basis.get('major_dir'))
    center = basis.get('center')
    axis_point = basis.get('axis_point')
    focal = basis.get('focal')
    if axis is None or major_dir is None or center is None:
        return None
    if focal is None:
        return None
    try:
        loc = tuple(float(c) for c in center)
        foc = float(focal)
    except (TypeError, ValueError):
        return None
    if len(loc) != 3 or foc <= 0.0:
        return None
    if foc + delta <= _OFFSET_RADIUS_EPS_MM:
        return None
    if axis_point is None:
        origin = loc
    else:
        try:
            origin = tuple(float(c) for c in axis_point)
        except (TypeError, ValueError):
            return None
        if len(origin) != 3:
            return None
    out = {
        'kind':       'revolved_parabola',
        'center':     loc,
        'axis':       axis,
        'axis_point': origin,
        'major_dir':  major_dir,
        'focal':      foc,
        'offset':     delta,
    }
    if bbox is not None:
        out['bbox'] = bbox
    elif basis.get('bbox') is not None:
        out['bbox'] = basis['bbox']
    return out

def offset_extruded_bezier_attrs(basis, offset_mm, bbox=None):
    """Identity for Offset of an extruded-bezier leftover.

    Wave 157: the offset of a bezier cylinder is the
    extrusion of the offset curve, not another bezier.
    Do **not** invent grown poles. Identity is the
    basis bezier + pull + leftover offset. A collapsed
    branch (``span + offset ≤ 0``) stays ``other``. A
    non-bezier basis returns ``None`` so the five
    analytics stay on :func:`offset_analytic_attrs` and
    an ellipse leftover stays on
    :func:`offset_extruded_ellipse_attrs` /
    :func:`offset_revolved_ellipse_attrs`. A hyperbola
    leftover stays on
    :func:`offset_extruded_hyperbola_attrs` /
    :func:`offset_revolved_hyperbola_attrs`. A parabola
    leftover stays on
    :func:`offset_extruded_parabola_attrs` /
    :func:`offset_revolved_parabola_attrs`. A
    revolved-bezier leftover stays on
    :func:`offset_revolved_bezier_attrs`. Opposite
    slab planes never take this path. Pure so the
    sandbox can pin the gate without OCC.
    """
    if not isinstance(basis, dict):
        return None
    if basis.get('kind') != 'extruded_bezier':
        return None
    try:
        delta = float(offset_mm)
    except (TypeError, ValueError):
        return None
    axis = _dir3(basis.get('axis'))
    poles = _parse_bezier_poles(basis.get('poles'))
    if axis is None or poles is None:
        return None
    weights = _parse_bezier_weights(basis.get('weights'), len(poles))
    try:
        degree = int(basis.get('degree'))
    except (TypeError, ValueError):
        return None
    if weights is None or degree < 1:
        return None
    built = _extruded_bezier_attrs(poles, weights, degree, axis, bbox)
    if built is None:
        return None
    try:
        span = float(built.get('span') or 0.0)
    except (TypeError, ValueError):
        return None
    if span + delta <= _OFFSET_RADIUS_EPS_MM:
        return None
    out = dict(built)
    out['offset'] = delta
    if bbox is not None:
        out['bbox'] = bbox
    elif basis.get('bbox') is not None:
        out['bbox'] = basis['bbox']
    return out

def offset_revolved_bezier_attrs(basis, offset_mm, bbox=None):
    """Identity for Offset of a revolved-bezier leftover.

    Wave 158: the offset of a revolved bezier is the
    revolution of the offset curve, not another revolved
    bezier. Do **not** invent grown poles. Identity is
    the basis bezier + axis + leftover offset. A
    collapsed branch (``span + offset ≤ 0``) stays
    ``other``. A leftover bezier that STEP stored as a
    single-span BSpline of the same poles is this
    leftover (Wave 157 laptop ``4fe45923``). A
    non-bezier basis returns ``None`` so the five
    analytics stay on :func:`offset_analytic_attrs` and
    an ellipse leftover stays on
    :func:`offset_extruded_ellipse_attrs` /
    :func:`offset_revolved_ellipse_attrs`. A hyperbola
    leftover stays on
    :func:`offset_extruded_hyperbola_attrs` /
    :func:`offset_revolved_hyperbola_attrs`. A parabola
    leftover stays on
    :func:`offset_extruded_parabola_attrs` /
    :func:`offset_revolved_parabola_attrs`. An
    extruded-bezier leftover stays on
    :func:`offset_extruded_bezier_attrs`. Opposite
    meridian / slab planes never take this path. Pure
    so the sandbox can pin the gate without OCC.
    """
    if not isinstance(basis, dict):
        return None
    if basis.get('kind') != 'revolved_bezier':
        return None
    try:
        delta = float(offset_mm)
    except (TypeError, ValueError):
        return None
    axis = _dir3(basis.get('axis'))
    poles = _parse_bezier_poles(basis.get('poles'))
    if axis is None or poles is None:
        return None
    weights = _parse_bezier_weights(basis.get('weights'), len(poles))
    try:
        degree = int(basis.get('degree'))
    except (TypeError, ValueError):
        return None
    axis_point = basis.get('axis_point')
    if axis_point is None:
        axis_point = basis.get('center')
    if weights is None or degree < 1:
        return None
    built = _revolved_bezier_attrs(
        poles, weights, degree, axis, axis_point, bbox)
    if built is None:
        return None
    try:
        span = float(built.get('span') or 0.0)
    except (TypeError, ValueError):
        return None
    if span + delta <= _OFFSET_RADIUS_EPS_MM:
        return None
    out = dict(built)
    out['offset'] = delta
    if bbox is not None:
        out['bbox'] = bbox
    elif basis.get('bbox') is not None:
        out['bbox'] = basis['bbox']
    return out

def offset_extruded_bspline_attrs(basis, offset_mm, bbox=None):
    """Identity for Offset of an extruded-bspline leftover.

    Wave 159: the offset of a bspline cylinder is the
    extrusion of the offset curve, not another bspline.
    Do **not** invent grown poles / knots. Identity is
    the basis bspline + pull + leftover offset. A
    collapsed branch (``span + offset ≤ 0``) stays
    ``other``. A single-span BSpline (``n == degree + 1``)
    is the Wave 157 bezier leftover — refuse it here.
    A non-bspline basis returns ``None`` so the five
    analytics stay on :func:`offset_analytic_attrs` and
    an ellipse leftover stays on
    :func:`offset_extruded_ellipse_attrs` /
    :func:`offset_revolved_ellipse_attrs`. A hyperbola
    leftover stays on
    :func:`offset_extruded_hyperbola_attrs` /
    :func:`offset_revolved_hyperbola_attrs`. A parabola
    leftover stays on
    :func:`offset_extruded_parabola_attrs` /
    :func:`offset_revolved_parabola_attrs`. A
    bezier     leftover stays on
    :func:`offset_extruded_bezier_attrs` /
    :func:`offset_revolved_bezier_attrs`. A
    revolved-bspline leftover stays on
    :func:`offset_revolved_bspline_attrs`. Opposite
    slab planes never take this path. Pure so the
    sandbox can pin the gate without OCC.
    """
    if not isinstance(basis, dict):
        return None
    if basis.get('kind') != 'extruded_bspline':
        return None
    try:
        delta = float(offset_mm)
    except (TypeError, ValueError):
        return None
    axis = _dir3(basis.get('axis'))
    poles = _parse_bezier_poles(basis.get('poles'))
    if axis is None or poles is None:
        return None
    weights = _parse_bezier_weights(basis.get('weights'), len(poles))
    knots = _parse_bspline_knots(basis.get('knots'))
    try:
        degree = int(basis.get('degree'))
    except (TypeError, ValueError):
        return None
    if weights is None or knots is None or degree < 1:
        return None
    mults = _parse_bspline_mults(basis.get('multiplicities'), len(knots))
    if mults is None:
        return None
    built = _extruded_bspline_attrs(
        poles, weights, degree, knots, mults, axis, bbox)
    if built is None:
        return None
    try:
        span = float(built.get('span') or 0.0)
    except (TypeError, ValueError):
        return None
    if span + delta <= _OFFSET_RADIUS_EPS_MM:
        return None
    out = dict(built)
    out['offset'] = delta
    if bbox is not None:
        out['bbox'] = bbox
    elif basis.get('bbox') is not None:
        out['bbox'] = basis['bbox']
    return out

def offset_revolved_bspline_attrs(basis, offset_mm, bbox=None):
    """Identity for Offset of a revolved-bspline leftover.

    Wave 160: the offset of a revolved bspline is the
    revolution of the offset curve, not another revolved
    bspline. Do **not** invent grown poles / knots.
    Identity is the basis bspline + axis + leftover
    offset. A collapsed branch (``span + offset ≤ 0``)
    stays ``other``. A single-span BSpline
    (``n == degree + 1``) is the Wave 157 / 158 bezier
    leftover — refuse it here. A leftover bezier that
    STEP stored as a single-span BSpline of the same
    poles is that leftover (Wave 157 laptop
    ``4fe45923``). A non-bspline basis returns ``None``
    so the five analytics stay on
    :func:`offset_analytic_attrs` and an ellipse leftover
    stays on :func:`offset_extruded_ellipse_attrs` /
    :func:`offset_revolved_ellipse_attrs`. A hyperbola
    leftover stays on
    :func:`offset_extruded_hyperbola_attrs` /
    :func:`offset_revolved_hyperbola_attrs`. A parabola
    leftover stays on
    :func:`offset_extruded_parabola_attrs` /
    :func:`offset_revolved_parabola_attrs`. A
    bezier leftover stays on
    :func:`offset_extruded_bezier_attrs` /
    :func:`offset_revolved_bezier_attrs`. An
    extruded-bspline leftover stays on
    :func:`offset_extruded_bspline_attrs`. Opposite
    meridian / slab planes never take this path. Pure
    so the sandbox can pin the gate without OCC.
    """
    if not isinstance(basis, dict):
        return None
    if basis.get('kind') != 'revolved_bspline':
        return None
    try:
        delta = float(offset_mm)
    except (TypeError, ValueError):
        return None
    axis = _dir3(basis.get('axis'))
    poles = _parse_bezier_poles(basis.get('poles'))
    if axis is None or poles is None:
        return None
    weights = _parse_bezier_weights(basis.get('weights'), len(poles))
    knots = _parse_bspline_knots(basis.get('knots'))
    try:
        degree = int(basis.get('degree'))
    except (TypeError, ValueError):
        return None
    axis_point = basis.get('axis_point')
    if axis_point is None:
        axis_point = basis.get('center')
    if weights is None or knots is None or degree < 1:
        return None
    mults = _parse_bspline_mults(basis.get('multiplicities'), len(knots))
    if mults is None:
        return None
    built = _revolved_bspline_attrs(
        poles, weights, degree, knots, mults, axis, axis_point, bbox)
    if built is None:
        return None
    try:
        span = float(built.get('span') or 0.0)
    except (TypeError, ValueError):
        return None
    if span + delta <= _OFFSET_RADIUS_EPS_MM:
        return None
    out = dict(built)
    out['offset'] = delta
    if bbox is not None:
        out['bbox'] = bbox
    elif basis.get('bbox') is not None:
        out['bbox'] = basis['bbox']
    return out

def _parse_bezier_surface_poles(poles):
    """Tuple of rows of XYZ poles, or ``None``.

    A leftover BezierSurface is a genuine 2-D patch:
    at least 2×2 poles. Do not flatten to a curve.
    """
    if poles is None:
        return None
    try:
        rows = []
        width = None
        for row in poles:
            parsed = []
            for pole in row:
                pt = tuple(float(c) for c in pole)
                if len(pt) != 3:
                    return None
                parsed.append(pt)
            if len(parsed) < 2:
                return None
            if width is None:
                width = len(parsed)
            elif len(parsed) != width:
                return None
            rows.append(tuple(parsed))
    except (TypeError, ValueError):
        return None
    if len(rows) < 2:
        return None
    return tuple(rows)

def _parse_bezier_surface_weights(weights, n_u, n_v):
    """Tuple of ``n_v`` rows of ``n_u`` weights (default 1), or ``None``."""
    if n_u < 2 or n_v < 2:
        return None
    if weights is None:
        return tuple(tuple(1.0 for _ in range(n_u)) for _ in range(n_v))
    try:
        rows = []
        for row in weights:
            parsed = tuple(float(w) for w in row)
            if len(parsed) != n_u or any(w <= 0.0 for w in parsed):
                return None
            rows.append(parsed)
    except (TypeError, ValueError):
        return None
    if len(rows) != n_v:
        return None
    return tuple(rows)

def _bezier_surface_poles_are_planar(poles, eps=1e-9):
    """True when every pole lies on one plane (Wave 149 leftover)."""
    flat = [pt for row in poles for pt in row]
    if len(flat) < 3:
        return True
    origin = flat[0]
    basis_u = None
    normal = None
    for pt in flat[1:]:
        vec = tuple(pt[i] - origin[i] for i in range(3))
        length = math.sqrt(sum(c * c for c in vec))
        if length <= eps:
            continue
        if basis_u is None:
            basis_u = tuple(c / length for c in vec)
            continue
        cross = (
            basis_u[1] * vec[2] - basis_u[2] * vec[1],
            basis_u[2] * vec[0] - basis_u[0] * vec[2],
            basis_u[0] * vec[1] - basis_u[1] * vec[0],
        )
        clen = math.sqrt(sum(c * c for c in cross))
        if clen <= eps:
            continue
        if normal is None:
            normal = tuple(c / clen for c in cross)
            continue
        if abs(sum(normal[i] * vec[i] for i in range(3))) > eps * max(1.0, length):
            return False
    if normal is None:
        return True
    for pt in flat:
        delta = tuple(pt[i] - origin[i] for i in range(3))
        if abs(sum(normal[i] * delta[i] for i in range(3))) > eps:
            return False
    return True

def _bezier_surface_poles_are_extrusion(poles, eps=1e-9):
    """True when the patch is a ruled extrusion (#999 leftover)."""
    n_v = len(poles)
    n_u = len(poles[0])
    first = poles[0]
    direction = None
    ruled_v = True
    for j in range(1, n_v):
        step = tuple(poles[j][0][i] - first[0][i] for i in range(3))
        if direction is None:
            direction = step
        for i in range(n_u):
            expected = tuple(first[i][k] + step[k] for k in range(3))
            delta = tuple(poles[j][i][k] - expected[k] for k in range(3))
            if sum(c * c for c in delta) > eps * eps:
                ruled_v = False
                break
        if not ruled_v:
            break
    if ruled_v and direction is not None:
        if math.sqrt(sum(c * c for c in direction)) > eps:
            return True
    first_col = tuple(row[0] for row in poles)
    direction = None
    for i in range(1, n_u):
        step = tuple(poles[0][i][k] - first_col[0][k] for k in range(3))
        if direction is None:
            direction = step
        for j in range(n_v):
            expected = tuple(first_col[j][k] + step[k] for k in range(3))
            delta = tuple(poles[j][i][k] - expected[k] for k in range(3))
            if sum(c * c for c in delta) > eps * eps:
                return False
    return direction is not None and math.sqrt(
        sum(c * c for c in direction)) > eps

def _bezier_surface_attrs(poles, weights, u_degree, v_degree, bbox=None):
    """Identity dict for a BezierSurface leftover, or ``None``.

    Pure once poles / weights / degrees are in hand so the
    sandbox can pin the gate without OCC. Do **not** invent
    grown poles. A planar patch returns ``None`` so #947 /
    #896 stay first-class. A ruled extrusion returns
    ``None`` so #999 stays first-class. ``center`` is the
    first pole. ``major_dir`` is first-row first→last.
    ``span`` is the max pole distance from the first pole
    — the collapse size for an inward offset.
    """
    parsed = _parse_bezier_surface_poles(poles)
    try:
        du = int(u_degree)
        dv = int(v_degree)
    except (TypeError, ValueError):
        return None
    if parsed is None or du < 1 or dv < 1:
        return None
    n_v = len(parsed)
    n_u = len(parsed[0])
    if n_u != du + 1 or n_v != dv + 1:
        # Multi-span BSplineSurface leftover is not this
        # slice — Wave 157 / #999 honesty: n == degree + 1.
        return None
    wts = _parse_bezier_surface_weights(weights, n_u, n_v)
    if wts is None:
        return None
    if _bezier_surface_poles_are_planar(parsed):
        return None
    if _bezier_surface_poles_are_extrusion(parsed):
        return None
    # Wave 170: a bilinear saddle is the hyperbolic-
    # paraboloid leftover, not a generic dish.
    if du == 1 and dv == 1 and n_u == 2 and n_v == 2:
        return None
    # Wave 171: a degree-2 elliptic paraboloid is that
    # leftover, not a generic dish.
    if (du == 2 and dv == 2 and n_u == 3 and n_v == 3
            and _poles_are_elliptic_paraboloid(parsed)):
        return None
    # Wave 172: a degree 2×1 elliptic cone is that
    # leftover, not a generic dish.
    if (((du == 2 and dv == 1 and n_u == 3 and n_v == 2)
            or (du == 1 and dv == 2 and n_u == 2 and n_v == 3))
            and _poles_are_elliptic_cone(parsed)):
        return None
    # Wave 173: a degree 2×1 / 1×2 elliptic cylinder
    # is that leftover, not a generic dish. Extrusion
    # already returned above; keep the named gate so
    # a future relaxation cannot steal it. A circular
    # cylinder stays on #956. A concurrent-ruling
    # elliptic cone stays on #1089.
    if (((du == 2 and dv == 1) or (du == 1 and dv == 2))
            and _poles_are_elliptic_cylinder(parsed)):
        return None
    # Wave 174: a degree 2×1 / 1×2 hyperbolic cylinder
    # is that leftover, not a generic dish. Extrusion
    # already returned above; keep the named gate so
    # a future relaxation cannot steal it. A circular
    # cylinder stays on #956. A flattened elliptic
    # cylinder stays on #1094. A concurrent-ruling
    # elliptic cone stays on #1089.
    if (((du == 2 and dv == 1) or (du == 1 and dv == 2))
            and _poles_are_hyperbolic_cylinder(parsed)):
        return None
    # Wave 175: a degree 2×1 / 1×2 parabolic cylinder
    # is that leftover, not a generic dish. Extrusion
    # already returned above; keep the named gate so
    # a future relaxation cannot steal it. A circular
    # cylinder stays on #956. A flattened elliptic
    # cylinder stays on #1094. An opened hyperbolic
    # cylinder stays on #1100.
    if (((du == 2 and dv == 1) or (du == 1 and dv == 2))
            and _poles_are_parabolic_cylinder(parsed)):
        return None
    # Wave 176: a degree 2×1 / 1×2 hyperbolic cone
    # is that leftover, not a generic dish. A
    # circular cone stays on #944 / #913. A
    # flattened elliptic cone stays on #1089.
    if (((du == 2 and dv == 1 and n_u == 3 and n_v == 2)
            or (du == 1 and dv == 2 and n_u == 2 and n_v == 3))
            and _poles_are_hyperbolic_cone(parsed)):
        return None
    # Wave 177: a degree 2×1 / 1×2 parabolic cone
    # is that leftover, not a generic dish. A
    # circular cone stays on #944 / #913. A
    # flattened elliptic cone stays on #1089.
    # An opened hyperbolic cone stays on #1113.
    if (((du == 2 and dv == 1 and n_u == 3 and n_v == 2)
            or (du == 1 and dv == 2 and n_u == 2 and n_v == 3))
            and _poles_are_parabolic_cone(parsed)):
        return None
    center = parsed[0][0]
    chord = tuple(parsed[0][-1][i] - center[i] for i in range(3))
    major_dir = _dir3(chord)
    if major_dir is None:
        nxt = tuple(parsed[0][1][i] - center[i] for i in range(3))
        major_dir = _dir3(nxt)
    if major_dir is None:
        return None
    span = 0.0
    for row in parsed:
        for pole in row:
            dist = math.sqrt(sum((pole[i] - center[i]) ** 2 for i in range(3)))
            if dist > span:
                span = dist
    if span <= _OFFSET_RADIUS_EPS_MM:
        return None
    out = {
        'kind': 'bezier_surface',
        'center': center,
        'major_dir': major_dir,
        'poles': parsed,
        'weights': wts,
        'u_degree': du,
        'v_degree': dv,
        'span': span,
    }
    if bbox is not None:
        out['bbox'] = bbox
    return out

def _bezier_surface_identity(geom):
    """``(poles, weights, u_degree, v_degree)`` from a leftover patch.

    Wave 161: a genuine ``Geom_BezierSurface``, or a leftover
    bezier that STEP stored as a single-span
    ``Geom_BSplineSurface`` of the **same** poles
    (``n_u == u_degree + 1`` and ``n_v == v_degree + 1``).
    Extra knots grow the pole count — that is not this
    leftover and stays ``other``. Peel RectangularTrimmed
    first. Do not invent grown poles.
    """
    peeled = _peel_trimmed_surface(geom)
    if peeled is None:
        return None
    handle = _downcast_named(peeled, 'Geom_BezierSurface', 'BezierSurface')
    if handle is None:
        handle = _downcast_named(peeled, 'Geom_BSplineSurface', 'BSplineSurface')
        if handle is None:
            return None
        try:
            n_u = int(handle.NbUPoles())
            n_v = int(handle.NbVPoles())
            du = int(handle.UDegree())
            dv = int(handle.VDegree())
        except Exception:
            return None
        # A leftover bezier that STEP stored as BSpline is
        # single-span: n_u == u_degree + 1 and n_v == v_degree + 1.
        if n_u != du + 1 or n_v != dv + 1:
            return None
    else:
        try:
            n_u = int(handle.NbUPoles())
            n_v = int(handle.NbVPoles())
            du = int(handle.UDegree())
            dv = int(handle.VDegree())
        except Exception:
            return None
    if n_u < 2 or n_v < 2 or du < 1 or dv < 1:
        return None
    poles = []
    weights = []
    for j in range(1, n_v + 1):
        row = []
        wrow = []
        for i in range(1, n_u + 1):
            try:
                pnt = handle.Pole(i, j)
                row.append((float(pnt.X()), float(pnt.Y()), float(pnt.Z())))
            except Exception:
                return None
            try:
                wrow.append(float(handle.Weight(i, j)))
            except Exception:
                wrow.append(1.0)
        poles.append(tuple(row))
        weights.append(tuple(wrow))
    return tuple(poles), tuple(weights), du, dv

def _bezier_surface_handle_as_analytic(geom, bbox=None):
    """Attrs from a BezierSurface leftover, or ``None``.

    Wave 161: unwrap ``RectangularTrimmedSurface`` and read
    the ``Geom_BezierSurface`` (or a single-span
    BSplineSurface of the same poles). A planar patch
    stays on the #947 / #896 path. A ruled extrusion
    stays on the #999 path. A multi-span BSplineSurface
    stays ``other``. Not a redo of OffsetExtrudedBezier
    (#999) or OffsetRevolvedBezier (#1005).
    """
    if geom is None:
        return None
    found = _bezier_surface_identity(geom)
    if found is None:
        return None
    poles, weights, du, dv = found
    return _bezier_surface_attrs(poles, weights, du, dv, bbox)

def _offset_bezier_surface_handle_as_analytic(geom, bbox=None):
    """Attrs from Offset of a BezierSurface leftover, or ``None``.

    Wave 161: unwrap ``RectangularTrimmedSurface`` and read the
    ``Geom_OffsetSurface``. Classify the basis as
    ``bezier_surface``, then keep the leftover offset as an
    identity field. Do **not** invent grown poles — the
    offset of a bezier patch is not a bezier patch
    (plane-phantom 0 / Decision 9 style: do not invent
    an analytic). A planar patch stays on the #947 /
    #896 path. A ruled extrusion stays on the #999
    path. Curve-based Offset leftovers stay first-class.
    A collapsed branch stays ``other``. Opposite slab
    planes never take this path. Not a redo of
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
    offset_h = _downcast_offset_surface(peeled)
    if offset_h is not None:
        basis = _offset_basis_surface(offset_h)
        if basis is not None:
            patch = _bezier_surface_handle_as_analytic(basis, bbox)
            if patch is not None and patch.get('kind') == 'bezier_surface':
                delta = _offset_distance(offset_h)
                if delta is None:
                    return None
                existing = 0.0
                try:
                    existing = float(patch.get('offset') or 0.0)
                except (TypeError, ValueError):
                    existing = 0.0
                return offset_bezier_surface_attrs(
                    patch, delta + existing, bbox)
            # Plane / extrusion / curve leftovers stay first-class.
            if patch is not None:
                return None
        return None
    # After a fillet-safe leftover write: the dish itself
    # (no Offset wrap). Offset identity stays in-memory;
    # this path only claims a leftover that already
    # carries a non-zero offset field.
    patch = _bezier_surface_handle_as_analytic(peeled, bbox)
    if patch is None or patch.get('kind') != 'bezier_surface':
        return None
    try:
        delta = float(patch.get('offset') or 0.0)
    except (TypeError, ValueError):
        return None
    if abs(delta) <= _OFFSET_RADIUS_EPS_MM:
        return None
    if bbox is not None:
        out = dict(patch)
        out['bbox'] = bbox
        return out
    return patch

def offset_bezier_surface_attrs(basis, offset_mm, bbox=None):
    """Identity for Offset of a BezierSurface leftover.

    Wave 161: the offset of a bezier patch is not another
    bezier patch. Do **not** invent grown poles. Identity
    is the basis poles / weights / degrees + leftover
    offset. A collapsed branch (``span + offset ≤ 0``)
    stays ``other``. A single-span BSplineSurface of the
    same poles is this leftover (Wave 157 laptop
    ``4fe45923``). A non-patch basis returns ``None`` so
    the five analytics stay on :func:`offset_analytic_attrs`
    and curve-based leftovers stay on their Wave 151–160
    paths. Opposite slab planes never take this path.
    Pure so the sandbox can pin the gate without OCC.
    """
    if not isinstance(basis, dict):
        return None
    if basis.get('kind') != 'bezier_surface':
        return None
    try:
        delta = float(offset_mm)
    except (TypeError, ValueError):
        return None
    poles = _parse_bezier_surface_poles(basis.get('poles'))
    if poles is None:
        return None
    n_v = len(poles)
    n_u = len(poles[0])
    weights = _parse_bezier_surface_weights(basis.get('weights'), n_u, n_v)
    try:
        du = int(basis.get('u_degree'))
        dv = int(basis.get('v_degree'))
    except (TypeError, ValueError):
        return None
    if weights is None or du < 1 or dv < 1:
        return None
    built = _bezier_surface_attrs(poles, weights, du, dv, bbox)
    if built is None:
        return None
    try:
        span = float(built.get('span') or 0.0)
    except (TypeError, ValueError):
        return None
    if span + delta <= _OFFSET_RADIUS_EPS_MM:
        return None
    out = dict(built)
    out['offset'] = delta
    if bbox is not None:
        out['bbox'] = bbox
    elif basis.get('bbox') is not None:
        out['bbox'] = basis['bbox']
    return out

def _bspline_surface_attrs(poles, weights, u_degree, v_degree,
                           u_knots, v_knots, u_mults, v_mults, bbox=None):
    """Identity dict for a multi-span BSplineSurface leftover, or ``None``.

    Pure once poles / weights / degrees / knots are in hand so
    the sandbox can pin the gate without OCC. Do **not** invent
    grown poles / knots. A single-span BSplineSurface
    (``n_u == u_degree + 1`` and ``n_v == v_degree + 1``) is
    the Wave 161 bezier leftover — refuse it here. A planar
    patch returns ``None`` so #947 / #896 stay first-class.
    A ruled extrusion returns ``None`` so #999 / #1011 stay
    first-class. ``center`` is the first pole. ``major_dir``
    is first-row first→last. ``span`` is the max pole
    distance from the first pole — the collapse size for
    an inward offset.
    """
    parsed = _parse_bezier_surface_poles(poles)
    try:
        du = int(u_degree)
        dv = int(v_degree)
    except (TypeError, ValueError):
        return None
    if parsed is None or du < 1 or dv < 1:
        return None
    n_v = len(parsed)
    n_u = len(parsed[0])
    if n_u == du + 1 and n_v == dv + 1:
        # Single-span BSplineSurface of the same poles is
        # the Wave 161 leftover — #999 honesty.
        return None
    wts = _parse_bezier_surface_weights(weights, n_u, n_v)
    uk = _parse_bspline_knots(u_knots)
    vk = _parse_bspline_knots(v_knots)
    if wts is None or uk is None or vk is None:
        return None
    um = _parse_bspline_mults(u_mults, len(uk))
    vm = _parse_bspline_mults(v_mults, len(vk))
    if um is None or vm is None:
        return None
    if sum(um) != n_u + du + 1 or sum(vm) != n_v + dv + 1:
        return None
    if _bezier_surface_poles_are_planar(parsed):
        return None
    if _bezier_surface_poles_are_extrusion(parsed):
        return None
    # Wave 163: a canal leftover (circular sections along
    # an arc, linearly varying radius) is not a general
    # BSpline patch — #999 honesty. Leave it on the
    # canal path.
    if _poles_as_canal(parsed) is not None:
        return None
    # Wave 164: a pipe leftover (circular sections along
    # a non-circular spine) is not a general BSpline
    # patch — #999 honesty. Leave it on the pipe path.
    if _poles_as_pipe(parsed) is not None:
        return None
    # Wave 165: a loft leftover (ThruSections of
    # elliptical sections) is not a general BSpline
    # patch — #999 honesty. Leave it on the loft path.
    if _poles_as_loft(parsed) is not None:
        return None
    center = parsed[0][0]
    chord = tuple(parsed[0][-1][i] - center[i] for i in range(3))
    major_dir = _dir3(chord)
    if major_dir is None:
        nxt = tuple(parsed[0][1][i] - center[i] for i in range(3))
        major_dir = _dir3(nxt)
    if major_dir is None:
        return None
    span = 0.0
    for row in parsed:
        for pole in row:
            dist = math.sqrt(sum((pole[i] - center[i]) ** 2 for i in range(3)))
            if dist > span:
                span = dist
    if span <= _OFFSET_RADIUS_EPS_MM:
        return None
    out = {
        'kind': 'bspline_surface',
        'center': center,
        'major_dir': major_dir,
        'poles': parsed,
        'weights': wts,
        'u_degree': du,
        'v_degree': dv,
        'u_knots': uk,
        'v_knots': vk,
        'u_multiplicities': um,
        'v_multiplicities': vm,
        'span': span,
    }
    if bbox is not None:
        out['bbox'] = bbox
    return out

def _bspline_surface_identity(geom):
    """``(poles, weights, degrees, knots, mults)`` from a leftover patch.

    Wave 162: a genuine multi-span ``Geom_BSplineSurface``.
    A leftover bezier that STEP stored as a single-span
    ``Geom_BSplineSurface`` of the **same** poles
    (``n_u == u_degree + 1`` and ``n_v == v_degree + 1``)
    is the Wave 161 leftover — leave it on that path.
    Extra knots grow the pole count — that is this leftover.
    Peel RectangularTrimmed first. Do not invent grown
    poles / knots. A ``Geom_BezierSurface`` is Wave 161.
    """
    peeled = _peel_trimmed_surface(geom)
    if peeled is None:
        return None
    if _downcast_named(peeled, 'Geom_BezierSurface', 'BezierSurface') is not None:
        return None
    handle = _downcast_named(peeled, 'Geom_BSplineSurface', 'BSplineSurface')
    if handle is None:
        return None
    try:
        n_u = int(handle.NbUPoles())
        n_v = int(handle.NbVPoles())
        du = int(handle.UDegree())
        dv = int(handle.VDegree())
        nku = int(handle.NbUKnots())
        nkv = int(handle.NbVKnots())
    except Exception:
        return None
    if n_u < 2 or n_v < 2 or du < 1 or dv < 1 or nku < 2 or nkv < 2:
        return None
    # Single-span: n == degree + 1 in both U and V. That is
    # the Wave 161 bezier leftover, not this slice.
    if n_u == du + 1 and n_v == dv + 1:
        return None
    poles = []
    weights = []
    for j in range(1, n_v + 1):
        row = []
        wrow = []
        for i in range(1, n_u + 1):
            try:
                pnt = handle.Pole(i, j)
                row.append((float(pnt.X()), float(pnt.Y()), float(pnt.Z())))
            except Exception:
                return None
            try:
                wrow.append(float(handle.Weight(i, j)))
            except Exception:
                wrow.append(1.0)
        poles.append(tuple(row))
        weights.append(tuple(wrow))
    u_knots = []
    u_mults = []
    for i in range(1, nku + 1):
        try:
            u_knots.append(float(handle.UKnot(i)))
            u_mults.append(int(handle.UMultiplicity(i)))
        except Exception:
            return None
    v_knots = []
    v_mults = []
    for i in range(1, nkv + 1):
        try:
            v_knots.append(float(handle.VKnot(i)))
            v_mults.append(int(handle.VMultiplicity(i)))
        except Exception:
            return None
    parsed_uk = _parse_bspline_knots(u_knots)
    parsed_um = _parse_bspline_mults(u_mults, len(u_knots))
    parsed_vk = _parse_bspline_knots(v_knots)
    parsed_vm = _parse_bspline_mults(v_mults, len(v_knots))
    if None in (parsed_uk, parsed_um, parsed_vk, parsed_vm):
        return None
    return (tuple(poles), tuple(weights), du, dv,
            parsed_uk, parsed_vk, parsed_um, parsed_vm)

def _bspline_surface_handle_as_analytic(geom, bbox=None):
    """Attrs from a multi-span BSplineSurface leftover, or ``None``.

    Wave 162: unwrap ``RectangularTrimmedSurface`` and read
    the multi-span ``Geom_BSplineSurface``. A planar patch
    stays on the #947 / #896 path. A ruled extrusion
    stays on the #999 / #1011 path. A single-span
    BSplineSurface of the same poles stays on the Wave
    161 bezier path. A ``Geom_BezierSurface`` stays on
    Wave 161. Not a redo of OffsetBezierSurfaceLeftover
    (#1022), OffsetRevolvedBsplineLeftover (#1016),
    OffsetExtrudedBsplineLeftover (#1011),
    OffsetRevolvedBezierLeftover (#1005), or
    OffsetExtrudedBezierLeftover (#999).
    """
    if geom is None:
        return None
    found = _bspline_surface_identity(geom)
    if found is None:
        return None
    poles, weights, du, dv, uk, vk, um, vm = found
    return _bspline_surface_attrs(
        poles, weights, du, dv, uk, vk, um, vm, bbox)

def _offset_bspline_surface_handle_as_analytic(geom, bbox=None):
    """Attrs from Offset of a multi-span BSplineSurface leftover, or ``None``.

    Wave 162: unwrap ``RectangularTrimmedSurface`` and read the
    ``Geom_OffsetSurface``. Classify the basis as
    ``bspline_surface``, then keep the leftover offset as an
    identity field. Do **not** invent grown poles / knots —
    the offset of a bspline patch is not a bspline patch
    (plane-phantom 0 / Decision 9 style: do not invent
    an analytic). A planar patch stays on the #947 /
    #896 path. A ruled extrusion stays on the #999 /
    #1011 path. A single-span BSplineSurface of the
    same poles stays on the Wave 161 path. Curve-based
    Offset leftovers stay first-class. A collapsed
    branch stays ``other``. Opposite slab planes never
    take this path. Not a redo of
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
    offset_h = _downcast_offset_surface(peeled)
    if offset_h is not None:
        basis = _offset_basis_surface(offset_h)
        if basis is not None:
            patch = _bspline_surface_handle_as_analytic(basis, bbox)
            if patch is not None and patch.get('kind') == 'bspline_surface':
                delta = _offset_distance(offset_h)
                if delta is None:
                    return None
                existing = 0.0
                try:
                    existing = float(patch.get('offset') or 0.0)
                except (TypeError, ValueError):
                    existing = 0.0
                return offset_bspline_surface_attrs(
                    patch, delta + existing, bbox)
            # Plane / extrusion / bezier / curve leftovers stay first-class.
            if patch is not None:
                return None
        return None
    # After a fillet-safe leftover write: the dish itself
    # (no Offset wrap). Offset identity stays in-memory;
    # this path only claims a leftover that already
    # carries a non-zero offset field.
    patch = _bspline_surface_handle_as_analytic(peeled, bbox)
    if patch is None or patch.get('kind') != 'bspline_surface':
        return None
    try:
        delta = float(patch.get('offset') or 0.0)
    except (TypeError, ValueError):
        return None
    if abs(delta) <= _OFFSET_RADIUS_EPS_MM:
        return None
    if bbox is not None:
        out = dict(patch)
        out['bbox'] = bbox
        return out
    return patch

def offset_bspline_surface_attrs(basis, offset_mm, bbox=None):
    """Identity for Offset of a multi-span BSplineSurface leftover.

    Wave 162: the offset of a bspline patch is not another
    bspline patch. Do **not** invent grown poles / knots.
    Identity is the basis poles / weights / degrees / knots
    + leftover offset. A collapsed branch
    (``span + offset ≤ 0``) stays ``other``. A single-span
    BSplineSurface of the same poles is the Wave 161
    leftover (Wave 157 laptop ``4fe45923``). A non-patch
    basis returns ``None`` so the five analytics stay on
    :func:`offset_analytic_attrs` and curve-based leftovers
    stay on their Wave 151–161 paths. Opposite slab planes
    never take this path. Pure so the sandbox can pin the
    gate without OCC.
    """
    if not isinstance(basis, dict):
        return None
    if basis.get('kind') != 'bspline_surface':
        return None
    try:
        delta = float(offset_mm)
    except (TypeError, ValueError):
        return None
    poles = _parse_bezier_surface_poles(basis.get('poles'))
    if poles is None:
        return None
    n_v = len(poles)
    n_u = len(poles[0])
    weights = _parse_bezier_surface_weights(basis.get('weights'), n_u, n_v)
    try:
        du = int(basis.get('u_degree'))
        dv = int(basis.get('v_degree'))
    except (TypeError, ValueError):
        return None
    uk = _parse_bspline_knots(basis.get('u_knots'))
    vk = _parse_bspline_knots(basis.get('v_knots'))
    if weights is None or uk is None or vk is None or du < 1 or dv < 1:
        return None
    um = _parse_bspline_mults(basis.get('u_multiplicities'), len(uk))
    vm = _parse_bspline_mults(basis.get('v_multiplicities'), len(vk))
    if um is None or vm is None:
        return None
    built = _bspline_surface_attrs(
        poles, weights, du, dv, uk, vk, um, vm, bbox)
    if built is None:
        return None
    try:
        span = float(built.get('span') or 0.0)
    except (TypeError, ValueError):
        return None
    if span + delta <= _OFFSET_RADIUS_EPS_MM:
        return None
    out = dict(built)
    out['offset'] = delta
    if bbox is not None:
        out['bbox'] = bbox
    elif basis.get('bbox') is not None:
        out['bbox'] = basis['bbox']
    return out

#: |axis · tangent| this close to 1 means a section axis
#: follows the canal spine. Wider than a nanometre so a
#: MakePipeShell BSpline leftover still classifies.
_CANAL_AXIS_DOT: float = 1e-3

#: Relative radius residual for a linear-radius canal.
#: MakePipeShell approximates; do not invent a canal from
#: a dish leftover.
_CANAL_RADIUS_REL: float = 0.05

def _fit_circle_3d(points, eps=1e-6):
    """Best-fit circle through 3-D points, or ``None``.

    Plane + algebraic 2-D fit. Residuals wider than
    ``eps`` of the radius refuse — a dish leftover is
    not a canal. Pure so the sandbox can pin the gate.
    """
    if points is None or len(points) < 3:
        return None
    try:
        pts = [tuple(float(c) for c in p) for p in points]
    except (TypeError, ValueError):
        return None
    if any(len(p) != 3 for p in pts):
        return None
    origin = pts[0]
    basis_u = None
    normal = None
    for pt in pts[1:]:
        vec = tuple(pt[i] - origin[i] for i in range(3))
        length = math.sqrt(sum(c * c for c in vec))
        if length <= eps:
            continue
        if basis_u is None:
            basis_u = tuple(c / length for c in vec)
            continue
        cross = _cross3(basis_u, vec)
        clen = math.sqrt(sum(c * c for c in cross))
        if clen <= eps:
            continue
        if normal is None:
            normal = tuple(c / clen for c in cross)
            continue
        if abs(sum(normal[i] * vec[i] for i in range(3))) > eps * max(1.0, length):
            return None
    if basis_u is None or normal is None:
        return None
    basis_v = _dir3(_cross3(normal, basis_u))
    if basis_v is None:
        return None
    xy = []
    for pt in pts:
        delta = tuple(pt[i] - origin[i] for i in range(3))
        xy.append((
            sum(delta[i] * basis_u[i] for i in range(3)),
            sum(delta[i] * basis_v[i] for i in range(3)),
        ))
    # Algebraic circle: x^2 + y^2 + d x + e y + f = 0
    n = len(xy)
    sxx = sum(x * x for x, _y in xy)
    syy = sum(y * y for _x, y in xy)
    sxy = sum(x * y for x, y in xy)
    sx = sum(x for x, _y in xy)
    sy = sum(y for _x, y in xy)
    sxxx = sum((x * x + y * y) * x for x, y in xy)
    syyy = sum((x * x + y * y) * y for x, y in xy)
    # Solve 2x2 for (d, e) from the normal equations of
    # (x^2+y^2 + d x + e y + f) after eliminating f.
    # Use the Kåsa linear system on centered moments.
    try:
        # [sxx sxy sx] [d]   [-sxxx]
        # [sxy syy sy] [e] = [-syyy]
        # [sx  sy  n ] [f]   [-(sxx+syy)]
        a11, a12, a13 = sxx, sxy, sx
        a21, a22, a23 = sxy, syy, sy
        a31, a32, a33 = sx, sy, float(n)
        b1, b2, b3 = -sxxx, -syyy, -(sxx + syy)
        det = (
            a11 * (a22 * a33 - a23 * a32)
            - a12 * (a21 * a33 - a23 * a31)
            + a13 * (a21 * a32 - a22 * a31)
        )
        if abs(det) <= eps:
            return None
        d = (
            b1 * (a22 * a33 - a23 * a32)
            - a12 * (b2 * a33 - a23 * b3)
            + a13 * (b2 * a32 - a22 * b3)
        ) / det
        e = (
            a11 * (b2 * a33 - a23 * b3)
            - b1 * (a21 * a33 - a23 * a31)
            + a13 * (a21 * b3 - b2 * a31)
        ) / det
        f = (
            a11 * (a22 * b3 - b2 * a32)
            - a12 * (a21 * b3 - b2 * a31)
            + b1 * (a21 * a32 - a22 * a31)
        ) / det
    except (ZeroDivisionError, TypeError, ValueError):
        return None
    cx = -0.5 * d
    cy = -0.5 * e
    r2 = cx * cx + cy * cy - f
    if r2 <= eps * eps:
        return None
    radius = math.sqrt(r2)
    for x, y in xy:
        residual = abs(math.hypot(x - cx, y - cy) - radius)
        if residual > max(eps, _CANAL_RADIUS_REL * radius):
            return None
    center = tuple(
        origin[i] + cx * basis_u[i] + cy * basis_v[i]
        for i in range(3)
    )
    axis = _dir3(normal)
    if axis is None:
        return None
    return {'center': center, 'axis': axis, 'radius': radius}

def _circles_as_canal(circles, bbox=None):
    """Canal identity from circular sections, or ``None``.

    Wave 163: circular sections whose centres lie on one
    major circle, whose axes follow the spine tangent, and
    whose radii vary linearly with angle. Equal radii are
    the torus leftover — refuse. Collinear centres with a
    linear radius are the cone leftover — refuse. Pure so
    the sandbox can pin the gate without OCC.
    """
    if circles is None or len(circles) < 3:
        return None
    try:
        radii = [float(c['radius']) for c in circles]
        centers = [tuple(float(v) for v in c['center']) for c in circles]
        axes = [_dir3(c['axis']) for c in circles]
    except (KeyError, TypeError, ValueError):
        return None
    if any(ax is None or len(ctr) != 3 for ax, ctr in zip(axes, centers)):
        return None
    if min(radii) <= _OFFSET_RADIUS_EPS_MM:
        return None
    # Equal radii → torus leftover (#931 / #922).
    if max(radii) - min(radii) <= _OFFSET_RADIUS_EPS_MM:
        return None
    major = _fit_circle_3d(centers)
    if major is None:
        return None
    major_center = major['center']
    major_axis = _dir3(major['axis'])
    major_r = float(major['radius'])
    if major_axis is None or major_r <= _OFFSET_RADIUS_EPS_MM:
        return None
    r0 = _dir3(tuple(centers[0][i] - major_center[i] for i in range(3)))
    if r0 is None:
        return None
    angles = []
    for center, axis in zip(centers, axes):
        radial = _dir3(tuple(center[i] - major_center[i] for i in range(3)))
        if radial is None:
            return None
        tangent = _dir3(_cross3(major_axis, radial))
        if tangent is None:
            return None
        if abs(abs(sum(tangent[i] * axis[i] for i in range(3))) - 1.0) > _CANAL_AXIS_DOT:
            return None
        cr = _cross3(r0, radial)
        sin_a = sum(cr[i] * major_axis[i] for i in range(3))
        cos_a = sum(r0[i] * radial[i] for i in range(3))
        angles.append(math.atan2(sin_a, cos_a))
    sweep = angles[-1] - angles[0]
    if abs(sweep) < 1e-12:
        return None
    r_start, r_end = radii[0], radii[-1]
    for ang, rad in zip(angles, radii):
        t = (ang - angles[0]) / sweep
        expected = r_start + (r_end - r_start) * t
        if abs(rad - expected) > max(1e-6, _CANAL_RADIUS_REL * max(r_start, r_end)):
            return None
    start = centers[0]
    end = centers[-1]
    return _canal_attrs(
        major_center, major_axis, major_r, r_start, r_end,
        start, end, sweep, bbox)

def _canal_attrs(center, axis, major_radius, minor_start, minor_end,
                 start, end, sweep_angle, bbox=None):
    """Identity dict for a canal leftover, or ``None``.

    Wave 163: a tapered-arc pipe. Do **not** invent grown
    minor radii. Equal radii are the torus leftover.
    A collapsed branch (``min(minor) ≤ 0``) stays
    ``other``. ``center`` / ``axis`` / ``major_radius``
    locate the spine. ``start`` / ``end`` are the section
    centres. Pure so the sandbox can pin the gate.
    """
    ax = _dir3(axis)
    if ax is None or center is None or start is None or end is None:
        return None
    try:
        loc = tuple(float(c) for c in center)
        p0 = tuple(float(c) for c in start)
        p1 = tuple(float(c) for c in end)
        major = float(major_radius)
        r0 = float(minor_start)
        r1 = float(minor_end)
        sweep = float(sweep_angle)
    except (TypeError, ValueError):
        return None
    if len(loc) != 3 or len(p0) != 3 or len(p1) != 3:
        return None
    if major <= _OFFSET_RADIUS_EPS_MM:
        return None
    if min(r0, r1) <= _OFFSET_RADIUS_EPS_MM:
        return None
    if abs(r0 - r1) <= _OFFSET_RADIUS_EPS_MM:
        return None
    if abs(sweep) < 1e-12:
        return None
    if any(not math.isfinite(v) for v in (
            loc + ax + p0 + p1 + (major, r0, r1, sweep))):
        return None
    out = {
        'kind':         'canal',
        'center':       loc,
        'axis':         ax,
        'major_radius': major,
        'minor_start':  r0,
        'minor_end':    r1,
        'start':        p0,
        'end':          p1,
        'sweep_angle':  sweep,
    }
    if bbox is not None:
        out['bbox'] = bbox
    return out

def _poles_as_canal(poles):
    """Canal identity from a pole grid, or ``None``.

    Try each family of pole rows / columns as circular
    sections. A dish leftover refuses. #999 honesty: a
    canal BSpline is not a general patch.
    """
    parsed = _parse_bezier_surface_poles(poles)
    if parsed is None:
        return None
    families = (parsed, tuple(zip(*parsed)))
    for family in families:
        circles = []
        ok = True
        for row in family:
            circ = _fit_circle_3d(row)
            if circ is None:
                ok = False
                break
            circles.append(circ)
        if not ok:
            continue
        found = _circles_as_canal(circles)
        if found is not None:
            return found
    return None

def offset_canal_attrs(basis, offset_mm, bbox=None):
    """Identity for Offset of a canal leftover.

    Wave 163: the offset of a canal is not another canal
    with grown minor radii. Do **not** invent grown
    ``minor_start`` / ``minor_end``. Identity is the
    basis canal + leftover offset. A collapsed branch
    (``min(minor) + offset ≤ 0``) stays ``other``. Equal
    radii are the torus leftover. A non-canal basis
    returns ``None`` so the five analytics stay on
    :func:`offset_analytic_attrs` and Wave 151–162
    leftovers stay on their paths. Opposite slab planes
    never take this path. Pure so the sandbox can pin
    the gate without OCC.
    """
    if not isinstance(basis, dict):
        return None
    if basis.get('kind') != 'canal':
        return None
    try:
        delta = float(offset_mm)
    except (TypeError, ValueError):
        return None
    # Offset-0 is the authored leftover, not a rebuild.
    # Wave 158 laptop ``b0a1ff41`` lost Housing.plane_0
    # when that swap replaced authored meridians.
    if abs(delta) <= _OFFSET_RADIUS_EPS_MM:
        return None
    built = _canal_attrs(
        basis.get('center'), basis.get('axis'),
        basis.get('major_radius'), basis.get('minor_start'),
        basis.get('minor_end'), basis.get('start'),
        basis.get('end'), basis.get('sweep_angle'), bbox)
    if built is None:
        return None
    try:
        r0 = float(built['minor_start'])
        r1 = float(built['minor_end'])
    except (TypeError, ValueError, KeyError):
        return None
    if min(r0, r1) + delta <= _OFFSET_RADIUS_EPS_MM:
        return None
    out = dict(built)
    out['offset'] = delta
    if bbox is not None:
        out['bbox'] = bbox
    elif basis.get('bbox') is not None:
        out['bbox'] = basis['bbox']
    return out

def _canal_from_geom_surface(geom):
    """Canal identity by sampling isocurves, or ``None``.

    Wave 163: MakePipeShell leaves a BSpline. Sample each
    parameter family; circular sections whose centres lie
    on a major circle with linearly varying radii are this
    leftover. Peel RectangularTrimmed first. A dish
    leftover refuses. An equal-radius family is the torus
    leftover. A line-revolution leftover (cylinder /
    cone / hyperboloid) refuses — Offset-iso sampling
    of a skew-line revolution is not a canal. A
    parabola-revolution leftover (paraboloid /
    revolved_parabola) refuses — Offset-iso sampling
    of an on-axis parabola is not a canal. An
    ellipse-revolution leftover (ellipsoid /
    revolved_ellipse) refuses — Offset-iso sampling
    of an on-axis ellipse is not a canal.
    """
    if geom is None:
        return None
    if _line_revolution_leftover_kind(geom) is not None:
        return None
    if _parabola_revolution_leftover_kind(geom) is not None:
        return None
    if _ellipse_revolution_leftover_kind(geom) is not None:
        return None
    if _other_leftover_kind(geom) is not None:
        return None
    if _boolean_leftover_kind(geom) is not None:
        return None
    peeled = _peel_trimmed_surface(geom)
    from OCC.Core.GeomAdaptor import GeomAdaptor_Surface

    try:
        adapt = GeomAdaptor_Surface(peeled)
        u1, u2 = float(adapt.FirstUParameter()), float(adapt.LastUParameter())
        v1, v2 = float(adapt.FirstVParameter()), float(adapt.LastVParameter())
    except Exception:
        return None
    if not math.isfinite(u1 + u2 + v1 + v2):
        return None
    if abs(u2 - u1) <= 1e-12 or abs(v2 - v1) <= 1e-12:
        return None

    def _sample_iso(fixed_is_u, t):
        pts = []
        for k in range(8):
            s = k / 7.0
            try:
                if fixed_is_u:
                    pnt = adapt.Value(t, v1 + s * (v2 - v1))
                else:
                    pnt = adapt.Value(u1 + s * (u2 - u1), t)
            except Exception:
                return None
            pts.append((float(pnt.X()), float(pnt.Y()), float(pnt.Z())))
        return _fit_circle_3d(pts)

    for fixed_is_u, lo, hi in ((True, u1, u2), (False, v1, v2)):
        circles = []
        ok = True
        for k in range(5):
            t = lo + (k / 4.0) * (hi - lo)
            circ = _sample_iso(fixed_is_u, t)
            if circ is None:
                ok = False
                break
            circles.append(circ)
        if not ok:
            continue
        found = _circles_as_canal(circles)
        if found is not None:
            return found
    return None

def _canal_handle_as_analytic(geom, bbox=None):
    """Attrs from a canal leftover, or ``None``.

    Wave 163: unwrap ``RectangularTrimmedSurface`` and
    classify a tapered-arc pipe. A torus leftover stays
    on the #931 / #922 path. A dish BSplineSurface stays
    on the Wave 162 path. A ruled extrusion stays on
    the #999 / #1011 path. Not a redo of
    OffsetBSplineSurfaceLeftover (#1028) or
    OffsetBezierSurfaceLeftover (#1022).
    """
    if geom is None:
        return None
    # Wave 167: a line-revolution leftover is not a canal.
    # Offset of a skew-line SurfaceOfRevolution stays on
    # the hyperboloid path (laptop ``3dd75479``).
    if _line_revolution_leftover_kind(geom) is not None:
        return None
    # Wave 168: a parabola-revolution leftover is not a
    # canal. Offset of an on-axis parabola stays on the
    # paraboloid path (same laptop class).
    if _parabola_revolution_leftover_kind(geom) is not None:
        return None
    # Wave 169: an ellipse-revolution leftover is not a
    # canal. Offset of an on-axis ellipse stays on the
    # ellipsoid path (same laptop class).
    if _ellipse_revolution_leftover_kind(geom) is not None:
        return None
    # Wave 170: a hyperbolic-paraboloid leftover is not a
    # canal. Offset of a bilinear saddle stays on the
    # hypar path (same laptop class).
    if _hyperbolic_paraboloid_leftover_kind(geom) is not None:
        return None
    # Wave 171: an elliptic-paraboloid leftover is not a
    # canal. Offset of a degree-2 elliptic paraboloid
    # stays on that path (same laptop class).
    if _elliptic_paraboloid_leftover_kind(geom) is not None:
        return None
    # Wave 172: an elliptic-cone leftover is not a
    # canal. Offset of a degree 2×1 elliptic cone
    # stays on that path (same laptop class).
    if _elliptic_cone_leftover_kind(geom) is not None:
        return None
    # Wave 173: an elliptic-cylinder leftover is not a
    # canal. Offset of a 3×2 parallel-ruling leftover
    # stays on that path (same laptop class).
    if _elliptic_cylinder_leftover_kind(geom) is not None:
        return None
    # Wave 174: a hyperbolic-cylinder leftover is not a
    # canal. Offset of a degree 2×1 hyperbolic cylinder
    # stays on that path (same laptop class).
    if _hyperbolic_cylinder_leftover_kind(geom) is not None:
        return None
    # Wave 175: a parabolic-cylinder leftover is not a
    # canal. Offset of a degree 2×1 parabolic cylinder
    # stays on that path (same laptop class).
    if _parabolic_cylinder_leftover_kind(geom) is not None:
        return None
    # Wave 176: a hyperbolic-cone leftover is not a
    # canal. Offset of a degree 2×1 hyperbolic cone
    # stays on that path (same laptop class).
    if _hyperbolic_cone_leftover_kind(geom) is not None:
        return None
    # Wave 177: a parabolic-cone leftover is not a
    # canal. Offset of a degree 2×1 parabolic cone
    # stays on that path (same laptop class).
    if _parabolic_cone_leftover_kind(geom) is not None:
        return None
    # Wave 178: an other leftover Offset is not a
    # canal. Offset of an unclassified extrusion /
    # revolution stays on that path (same laptop
    # class). Do not invent an analytic kind.
    if _other_leftover_kind(geom) is not None:
        return None
    if _boolean_leftover_kind(geom) is not None:
        return None
    peeled = _peel_trimmed_surface(geom)
    # Wave 186: a five-analytic leftover (MakeRevol cone /
    # cylinder whose stored wrap is not Geom_SurfaceOfRevolution)
    # stays first-class. Offset-iso sampling of that leftover
    # looks like a canal and must refuse (laptop ``3dd75479``).
    try:
        from OCC.Core.GeomAbs import (
            GeomAbs_Cone,
            GeomAbs_Cylinder,
            GeomAbs_Plane,
            GeomAbs_Sphere,
            GeomAbs_Torus,
        )
        from OCC.Core.GeomAdaptor import GeomAdaptor_Surface
        adapt_kind = GeomAdaptor_Surface(peeled).GetType()
    except Exception:
        adapt_kind = None
    if adapt_kind in (GeomAbs_Plane, GeomAbs_Cylinder, GeomAbs_Cone,
                      GeomAbs_Sphere, GeomAbs_Torus):
        return None
    # Poles first (sandbox-pure when the leftover is a
    # BSpline / Bezier we can read). Sampling is the
    # MakePipeShell path.
    identity = _bspline_surface_identity(peeled)
    if identity is not None:
        poles = identity[0]
        found = _poles_as_canal(poles)
        if found is not None:
            if bbox is not None:
                found = dict(found)
                found['bbox'] = bbox
            return found
    bezier = _bezier_surface_identity(peeled)
    if bezier is not None:
        found = _poles_as_canal(bezier[0])
        if found is not None:
            if bbox is not None:
                found = dict(found)
                found['bbox'] = bbox
            return found
    try:
        found = _canal_from_geom_surface(peeled)
    except Exception:
        found = None
    if found is None:
        return None
    if bbox is not None:
        found = dict(found)
        found['bbox'] = bbox
    return found

def _offset_canal_handle_as_analytic(geom, bbox=None):
    """Attrs from Offset of a canal leftover, or ``None``.

    Wave 163: unwrap ``RectangularTrimmedSurface`` and read
    the ``Geom_OffsetSurface``. Classify the basis as
    ``canal``, then keep the leftover offset as an
    identity field. Do **not** invent grown minor radii —
    the offset of a canal is not a grown canal
    (plane-phantom 0 / Decision 9 style: do not invent
    an analytic). An equal-radius arc is the torus
    leftover. A dish BSplineSurface stays on the Wave
    162 path. Curve-based Offset leftovers stay
    first-class. A collapsed branch stays ``other``.
    Opposite slab planes never take this path. Not a
    redo of OffsetBSplineSurfaceLeftover (#1028),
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
    # Wave 178 / 179: Offset of an other leftover (or
    # Offset∘Offset of one) is not a canal.
    # leftover_kind refuses the Offset wrap, the
    # nested Offset wrap, and the unclassified
    # extrusion / revolution basis (laptop
    # ``3dd75479``). Do not invent an analytic.
    if _other_leftover_kind(geom) is not None:
        return None
    if _boolean_leftover_kind(geom) is not None:
        return None
    peeled = _peel_trimmed_surface(geom)
    offset_h = _downcast_offset_surface(peeled)
    if offset_h is not None:
        basis = _offset_basis_surface(offset_h)
        if basis is not None:
            pipe = _canal_handle_as_analytic(basis, bbox)
            if pipe is not None and pipe.get('kind') == 'canal':
                delta = _offset_distance(offset_h)
                if delta is None:
                    return None
                existing = 0.0
                try:
                    existing = float(pipe.get('offset') or 0.0)
                except (TypeError, ValueError):
                    existing = 0.0
                combined = delta + existing
                if abs(combined) <= _OFFSET_RADIUS_EPS_MM:
                    return None
                return offset_canal_attrs(pipe, combined, bbox)
            # Plane / extrusion / patch / curve leftovers stay first-class.
            if pipe is not None:
                return None
        return None
    # After a fillet-safe leftover write: the pipe itself
    # (no Offset wrap). Offset identity stays in-memory;
    # this path only claims a leftover that already
    # carries a non-zero offset field.
    pipe = _canal_handle_as_analytic(peeled, bbox)
    if pipe is None or pipe.get('kind') != 'canal':
        return None
    try:
        delta = float(pipe.get('offset') or 0.0)
    except (TypeError, ValueError):
        return None
    if abs(delta) <= _OFFSET_RADIUS_EPS_MM:
        return None
    if bbox is not None:
        out = dict(pipe)
        out['bbox'] = bbox
        return out
    return pipe

def _points_are_collinear(points, eps=1e-6):
    """True when the points lie on one line, else ``False``.

    Pure so the sandbox can pin the cylinder / cone refuse
    without OCC. Fewer than two distinct stations is not
    a usable spine.
    """
    if points is None or len(points) < 2:
        return False
    try:
        pts = [tuple(float(c) for c in p) for p in points]
    except (TypeError, ValueError):
        return False
    if any(len(p) != 3 for p in pts):
        return False
    origin = pts[0]
    direction = None
    for pt in pts[1:]:
        vec = tuple(pt[i] - origin[i] for i in range(3))
        length = math.sqrt(sum(c * c for c in vec))
        if length <= eps:
            continue
        if direction is None:
            direction = tuple(c / length for c in vec)
            continue
        cr = _cross3(direction, vec)
        if math.sqrt(sum(c * c for c in cr)) > eps * max(1.0, length):
            return False
    return direction is not None

def _circles_as_pipe(circles, bbox=None):
    """Pipe identity from circular sections, or ``None``.

    Wave 164: circular sections whose centres do **not**
    lie on one major circle (canal / torus leftover) and
    are **not** collinear (cylinder / cone leftover),
    whose axes follow the spine tangent, and whose radii
    vary linearly with path length (a constant radius is
    that linear law with slope 0). Equal radii on an arc
    stay on the torus leftover. Pure so the sandbox can
    pin the gate without OCC.
    """
    if circles is None or len(circles) < 3:
        return None
    try:
        radii = [float(c['radius']) for c in circles]
        centers = [tuple(float(v) for v in c['center']) for c in circles]
        axes = [_dir3(c['axis']) for c in circles]
    except (KeyError, TypeError, ValueError):
        return None
    if any(ax is None or len(ctr) != 3 for ax, ctr in zip(axes, centers)):
        return None
    if min(radii) <= _OFFSET_RADIUS_EPS_MM:
        return None
    # Circular spine → canal / torus leftover (#1035 / #931).
    if _fit_circle_3d(centers) is not None:
        return None
    # Linear spine → cylinder / cone leftover (#956 / #944).
    if _points_are_collinear(centers):
        return None
    cum = [0.0]
    for i in range(1, len(centers)):
        cum.append(cum[-1] + math.dist(centers[i - 1], centers[i]))
    span = cum[-1]
    if span <= _OFFSET_RADIUS_EPS_MM:
        return None
    for i, axis in enumerate(axes):
        if i == 0:
            tan = _dir3(tuple(
                centers[1][k] - centers[0][k] for k in range(3)))
        elif i == len(centers) - 1:
            tan = _dir3(tuple(
                centers[-1][k] - centers[-2][k] for k in range(3)))
        else:
            tan = _dir3(tuple(
                centers[i + 1][k] - centers[i - 1][k] for k in range(3)))
        if tan is None:
            return None
        if abs(abs(sum(tan[k] * axis[k] for k in range(3))) - 1.0) > (
                _CANAL_AXIS_DOT):
            return None
    r_start, r_end = radii[0], radii[-1]
    for s, rad in zip(cum, radii):
        t = s / span
        expected = r_start + (r_end - r_start) * t
        if abs(rad - expected) > max(
                1e-6, _CANAL_RADIUS_REL * max(r_start, r_end)):
            return None
    return _pipe_attrs(
        centers[0], centers[-1], axes[0], axes[-1],
        r_start, r_end, span, centers, bbox)

def _pipe_attrs(start, end, start_axis, end_axis, minor_start, minor_end,
                length, stations, bbox=None):
    """Identity dict for a pipe leftover, or ``None``.

    Wave 164: circular sections along a non-circular
    spine. Do **not** invent grown minor radii. A
    circular spine is the canal / torus leftover. A
    linear spine is the cylinder / cone leftover. A
    collapsed branch (``min(minor) ≤ 0``) stays
    ``other``. Equal radii are allowed — that is a
    constant-section pipe, not a torus. ``stations``
    are the section centres. Pure so the sandbox can
    pin the gate.
    """
    ax0 = _dir3(start_axis)
    ax1 = _dir3(end_axis)
    if ax0 is None or ax1 is None or start is None or end is None:
        return None
    if stations is None:
        return None
    try:
        p0 = tuple(float(c) for c in start)
        p1 = tuple(float(c) for c in end)
        r0 = float(minor_start)
        r1 = float(minor_end)
        span = float(length)
        stops = tuple(tuple(float(c) for c in s) for s in stations)
    except (TypeError, ValueError):
        return None
    if len(p0) != 3 or len(p1) != 3:
        return None
    if len(stops) < 3 or any(len(s) != 3 for s in stops):
        return None
    if min(r0, r1) <= _OFFSET_RADIUS_EPS_MM:
        return None
    if span <= _OFFSET_RADIUS_EPS_MM:
        return None
    out = {
        'kind':        'pipe',
        'start':       p0,
        'end':         p1,
        'start_axis':  ax0,
        'end_axis':    ax1,
        'minor_start': r0,
        'minor_end':   r1,
        'length':      span,
        'stations':    stops,
    }
    if bbox is not None:
        out['bbox'] = bbox
    return out

def _poles_as_pipe(poles):
    """Pipe identity from a pole grid, or ``None``.

    Try each family of pole rows / columns as circular
    sections. A dish leftover refuses. A canal leftover
    refuses (#999 honesty: a canal BSpline is Wave 163).
    #999 honesty: a pipe BSpline is not a general patch.
    """
    parsed = _parse_bezier_surface_poles(poles)
    if parsed is None:
        return None
    if _poles_as_canal(parsed) is not None:
        return None
    families = (parsed, tuple(zip(*parsed)))
    for family in families:
        circles = []
        ok = True
        for row in family:
            circ = _fit_circle_3d(row)
            if circ is None:
                ok = False
                break
            circles.append(circ)
        if not ok:
            continue
        found = _circles_as_pipe(circles)
        if found is not None:
            return found
    return None

def offset_pipe_attrs(basis, offset_mm, bbox=None):
    """Identity for Offset of a pipe leftover.

    Wave 164: the offset of a pipe is not another pipe
    with grown minor radii. Do **not** invent grown
    ``minor_start`` / ``minor_end``. Identity is the
    basis pipe + leftover offset. A collapsed branch
    (``min(minor) + offset ≤ 0``) stays ``other``. A
    circular spine is the canal leftover. A linear
    spine is the cylinder / cone leftover. A non-pipe
    basis returns ``None`` so the five analytics stay
    on :func:`offset_analytic_attrs` and Wave 151–163
    leftovers stay on their paths. Opposite slab planes
    never take this path. Pure so the sandbox can pin
    the gate without OCC.
    """
    if not isinstance(basis, dict):
        return None
    if basis.get('kind') != 'pipe':
        return None
    try:
        delta = float(offset_mm)
    except (TypeError, ValueError):
        return None
    # Offset-0 is the authored leftover, not a rebuild.
    # Wave 158 laptop ``b0a1ff41`` lost Housing.plane_0
    # when that swap replaced authored meridians.
    if abs(delta) <= _OFFSET_RADIUS_EPS_MM:
        return None
    built = _pipe_attrs(
        basis.get('start'), basis.get('end'),
        basis.get('start_axis'), basis.get('end_axis'),
        basis.get('minor_start'), basis.get('minor_end'),
        basis.get('length'), basis.get('stations'), bbox)
    if built is None:
        return None
    try:
        r0 = float(built['minor_start'])
        r1 = float(built['minor_end'])
    except (TypeError, ValueError, KeyError):
        return None
    if min(r0, r1) + delta <= _OFFSET_RADIUS_EPS_MM:
        return None
    out = dict(built)
    out['offset'] = delta
    if bbox is not None:
        out['bbox'] = bbox
    elif basis.get('bbox') is not None:
        out['bbox'] = basis['bbox']
    return out

def _pipe_from_geom_surface(geom):
    """Pipe identity by sampling isocurves, or ``None``.

    Wave 164: MakePipeShell leaves a BSpline. Sample each
    parameter family; circular sections whose centres do
    not lie on a circle or a line, with linearly varying
    radii, are this leftover. Peel RectangularTrimmed
    first. A dish leftover refuses. A canal leftover
    refuses. An equal-radius family on an arc is the
    torus leftover. A line-revolution leftover
    (cylinder / cone / hyperboloid) refuses. A
    parabola-revolution leftover (paraboloid /
    revolved_parabola) refuses. An ellipse-
    revolution leftover (ellipsoid /
    revolved_ellipse) refuses.
    """
    if geom is None:
        return None
    if _line_revolution_leftover_kind(geom) is not None:
        return None
    if _parabola_revolution_leftover_kind(geom) is not None:
        return None
    if _ellipse_revolution_leftover_kind(geom) is not None:
        return None
    if _other_leftover_kind(geom) is not None:
        return None
    if _boolean_leftover_kind(geom) is not None:
        return None
    peeled = _peel_trimmed_surface(geom)
    from OCC.Core.GeomAdaptor import GeomAdaptor_Surface

    try:
        adapt = GeomAdaptor_Surface(peeled)
        u1, u2 = float(adapt.FirstUParameter()), float(adapt.LastUParameter())
        v1, v2 = float(adapt.FirstVParameter()), float(adapt.LastVParameter())
    except Exception:
        return None
    if not math.isfinite(u1 + u2 + v1 + v2):
        return None
    if abs(u2 - u1) <= 1e-12 or abs(v2 - v1) <= 1e-12:
        return None

    def _sample_iso(fixed_is_u, t):
        pts = []
        for k in range(8):
            s = k / 7.0
            try:
                if fixed_is_u:
                    pnt = adapt.Value(t, v1 + s * (v2 - v1))
                else:
                    pnt = adapt.Value(u1 + s * (u2 - u1), t)
            except Exception:
                return None
            pts.append((float(pnt.X()), float(pnt.Y()), float(pnt.Z())))
        return _fit_circle_3d(pts)

    for fixed_is_u, lo, hi in ((True, u1, u2), (False, v1, v2)):
        circles = []
        ok = True
        for k in range(5):
            t = lo + (k / 4.0) * (hi - lo)
            circ = _sample_iso(fixed_is_u, t)
            if circ is None:
                ok = False
                break
            circles.append(circ)
        if not ok:
            continue
        found = _circles_as_pipe(circles)
        if found is not None:
            return found
    return None

def _pipe_handle_as_analytic(geom, bbox=None):
    """Attrs from a pipe leftover, or ``None``.

    Wave 164: unwrap ``RectangularTrimmedSurface`` and
    classify a circular-section pipe whose spine is not
    a circle and not a line. A canal leftover stays on
    the Wave 163 path. A torus leftover stays on the
    #931 / #922 path. A dish BSplineSurface stays
    on the Wave 162 path. A ruled extrusion stays on
    the #999 / #1011 path. Not a redo of
    OffsetCanalLeftover (#1035),
    OffsetBSplineSurfaceLeftover (#1028) or
    OffsetBezierSurfaceLeftover (#1022).
    """
    if geom is None:
        return None
    # Wave 167: a line-revolution leftover is not a pipe.
    if _line_revolution_leftover_kind(geom) is not None:
        return None
    # Wave 168: a parabola-revolution leftover is not a pipe.
    if _parabola_revolution_leftover_kind(geom) is not None:
        return None
    # Wave 169: an ellipse-revolution leftover is not a pipe.
    if _ellipse_revolution_leftover_kind(geom) is not None:
        return None
    # Wave 170: a hyperbolic-paraboloid leftover is not a pipe.
    if _hyperbolic_paraboloid_leftover_kind(geom) is not None:
        return None
    # Wave 171: an elliptic-paraboloid leftover is not a pipe.
    if _elliptic_paraboloid_leftover_kind(geom) is not None:
        return None
    # Wave 172: an elliptic-cone leftover is not a pipe.
    if _elliptic_cone_leftover_kind(geom) is not None:
        return None
    # Wave 173: an elliptic-cylinder leftover is not a pipe.
    if _elliptic_cylinder_leftover_kind(geom) is not None:
        return None
    # Wave 174: a hyperbolic-cylinder leftover is not a pipe.
    if _hyperbolic_cylinder_leftover_kind(geom) is not None:
        return None
    # Wave 175: a parabolic-cylinder leftover is not a pipe.
    if _parabolic_cylinder_leftover_kind(geom) is not None:
        return None
    # Wave 176: a hyperbolic-cone leftover is not a pipe.
    if _hyperbolic_cone_leftover_kind(geom) is not None:
        return None
    # Wave 177: a parabolic-cone leftover is not a pipe.
    if _parabolic_cone_leftover_kind(geom) is not None:
        return None
    # Wave 178: an other leftover Offset is not a pipe.
    if _other_leftover_kind(geom) is not None:
        return None
    if _boolean_leftover_kind(geom) is not None:
        return None
    peeled = _peel_trimmed_surface(geom)
    # Wave 186: a five-analytic leftover stays first-class.
    # Offset-iso sampling of a cone / cylinder leftover
    # must not steal the pipe path (laptop ``3dd75479``).
    try:
        from OCC.Core.GeomAbs import (
            GeomAbs_Cone,
            GeomAbs_Cylinder,
            GeomAbs_Plane,
            GeomAbs_Sphere,
            GeomAbs_Torus,
        )
        from OCC.Core.GeomAdaptor import GeomAdaptor_Surface
        adapt_kind = GeomAdaptor_Surface(peeled).GetType()
    except Exception:
        adapt_kind = None
    if adapt_kind in (GeomAbs_Plane, GeomAbs_Cylinder, GeomAbs_Cone,
                      GeomAbs_Sphere, GeomAbs_Torus):
        return None
    identity = _bspline_surface_identity(peeled)
    if identity is not None:
        poles = identity[0]
        found = _poles_as_pipe(poles)
        if found is not None:
            if bbox is not None:
                found = dict(found)
                found['bbox'] = bbox
            return found
    bezier = _bezier_surface_identity(peeled)
    if bezier is not None:
        found = _poles_as_pipe(bezier[0])
        if found is not None:
            if bbox is not None:
                found = dict(found)
                found['bbox'] = bbox
            return found
    try:
        found = _pipe_from_geom_surface(peeled)
    except Exception:
        found = None
    if found is None:
        return None
    if bbox is not None:
        found = dict(found)
        found['bbox'] = bbox
    return found

def _offset_pipe_handle_as_analytic(geom, bbox=None):
    """Attrs from Offset of a pipe leftover, or ``None``.

    Wave 164: unwrap ``RectangularTrimmedSurface`` and read
    the ``Geom_OffsetSurface``. Classify the basis as
    ``pipe``, then keep the leftover offset as an
    identity field. Do **not** invent grown minor radii —
    the offset of a pipe is not a grown pipe
    (plane-phantom 0 / Decision 9 style: do not invent
    an analytic). A circular spine is the canal / torus
    leftover. A linear spine is the cylinder / cone
    leftover. A dish BSplineSurface stays on the Wave
    162 path. Curve-based Offset leftovers stay
    first-class. A collapsed branch stays ``other``.
    Opposite slab planes never take this path. Not a
    redo of OffsetCanalLeftover (#1035),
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
    # Wave 178 / 179: Offset of an other leftover (or
    # Offset∘Offset of one) is not a pipe.
    # leftover_kind refuses the Offset wrap, the
    # nested Offset wrap, and the unclassified
    # extrusion / revolution basis (laptop
    # ``3dd75479``). Do not invent an analytic.
    if _other_leftover_kind(geom) is not None:
        return None
    if _boolean_leftover_kind(geom) is not None:
        return None
    peeled = _peel_trimmed_surface(geom)
    offset_h = _downcast_offset_surface(peeled)
    if offset_h is not None:
        basis = _offset_basis_surface(offset_h)
        if basis is not None:
            tube = _pipe_handle_as_analytic(basis, bbox)
            if tube is not None and tube.get('kind') == 'pipe':
                delta = _offset_distance(offset_h)
                if delta is None:
                    return None
                existing = 0.0
                try:
                    existing = float(tube.get('offset') or 0.0)
                except (TypeError, ValueError):
                    existing = 0.0
                combined = delta + existing
                if abs(combined) <= _OFFSET_RADIUS_EPS_MM:
                    return None
                return offset_pipe_attrs(tube, combined, bbox)
            if tube is not None:
                return None
        return None
    # After a fillet-safe leftover write: the pipe itself
    # (no Offset wrap). Offset identity stays in-memory;
    # this path only claims a leftover that already
    # carries a non-zero offset field.
    tube = _pipe_handle_as_analytic(peeled, bbox)
    if tube is None or tube.get('kind') != 'pipe':
        return None
    try:
        delta = float(tube.get('offset') or 0.0)
    except (TypeError, ValueError):
        return None
    if abs(delta) <= _OFFSET_RADIUS_EPS_MM:
        return None
    if bbox is not None:
        out = dict(tube)
        out['bbox'] = bbox
        return out
    return tube

def _normalize_loft_section(section):
    """Pure ellipse-section dict, or ``None``."""
    if not isinstance(section, dict):
        return None
    try:
        center = tuple(float(c) for c in section['center'])
        major = float(section['major'])
        minor = float(section['minor'])
    except (KeyError, TypeError, ValueError):
        return None
    axis = _dir3(section.get('axis'))
    major_dir = _dir3(section.get('major_dir'))
    if axis is None or major_dir is None or len(center) != 3:
        return None
    if major <= _OFFSET_RADIUS_EPS_MM or minor <= _OFFSET_RADIUS_EPS_MM:
        return None
    if abs(major - minor) <= _OFFSET_RADIUS_EPS_MM:
        return None
    if abs(sum(major_dir[i] * axis[i] for i in range(3))) > _CANAL_AXIS_DOT:
        return None
    return {
        'center':    center,
        'axis':      axis,
        'major_dir': major_dir,
        'major':     major,
        'minor':     minor,
    }

def _fit_ellipse_3d(points, eps=1e-6):
    """Planar ellipse through points, or ``None``.

    A circle is the pipe / canal / cylinder leftover —
    refuse it here. Pure so the sandbox can pin the
    gate. Quarter-ellipse pole rows recover the
    section from the endpoint radii (perpendicular
    tips from a corner centre).
    """
    if points is None or len(points) < 3:
        return None
    # Do not gate on ``_fit_circle_3d``: that fitter keeps
    # canal slack (5 % of radius) and will claim a
    # quarter-ellipse as a circle. Circles stay refused
    # below when the endpoint radii are equal — pipe /
    # canal / cylinder leftovers.
    try:
        pts = [tuple(float(c) for c in p) for p in points]
    except (TypeError, ValueError):
        return None
    if any(len(p) != 3 for p in pts):
        return None
    p0, pn = pts[0], pts[-1]
    candidates = (
        (pn[0], pn[1], p0[2]),
        (p0[0], pn[1], p0[2]),
        (pn[0], p0[1], p0[2]),
        (p0[0], p0[1], pn[2]),
        (pn[0], pn[1], pn[2]),
        (p0[0], pn[1], pn[2]),
        (pn[0], p0[1], pn[2]),
    )
    seen = set()
    for center in candidates:
        if center in seen:
            continue
        seen.add(center)
        found = _ellipse_from_center_and_tips(center, p0, pn, pts, eps)
        if found is not None:
            return found
    return None

def _ellipse_from_center_and_tips(center, p0, pn, pts, eps):
    """Ellipse with perpendicular endpoint radii, or ``None``."""
    major_vec = tuple(p0[i] - center[i] for i in range(3))
    minor_vec = tuple(pn[i] - center[i] for i in range(3))
    a = math.sqrt(sum(c * c for c in major_vec))
    b = math.sqrt(sum(c * c for c in minor_vec))
    if a <= eps or b <= eps:
        return None
    if abs(a - b) <= eps:
        return None
    if abs(sum(major_vec[i] * minor_vec[i] for i in range(3))) > eps * a * b:
        return None
    u = _dir3(major_vec)
    v = _dir3(minor_vec)
    axis = _dir3(_cross3(u, v)) if u is not None and v is not None else None
    if u is None or v is None or axis is None:
        return None
    rel = max(1e-3, 20.0 * eps)
    for pt in pts:
        delta = tuple(pt[i] - center[i] for i in range(3))
        x = sum(delta[i] * u[i] for i in range(3))
        y = sum(delta[i] * v[i] for i in range(3))
        if abs((x / a) ** 2 + (y / b) ** 2 - 1.0) > rel:
            return None
    return {
        'center':    center,
        'axis':      axis,
        'major_dir': u,
        'major':     a,
        'minor':     b,
    }

def _ellipses_as_loft(ellipses, bbox=None):
    """Loft identity from elliptical sections, or ``None``.

    Wave 165: planar elliptical sections (ThruSections).
    Circular sections stay on the pipe / canal / torus /
    cylinder / cone leftover. Identical translated
    sections are the extrusion leftover. Coplanar
    sections are the plane leftover. Do **not** invent
    grown loft sections. Pure so the sandbox can pin
    the gate without OCC.
    """
    if ellipses is None or len(ellipses) < 3:
        return None
    parsed = []
    for item in ellipses:
        one = _normalize_loft_section(item)
        if one is None:
            return None
        parsed.append(one)
    centers = [s['center'] for s in parsed]
    axes = [s['axis'] for s in parsed]
    if _sections_are_coplanar_loft(parsed):
        return None
    if _sections_are_extruded_loft(parsed):
        return None
    for i, axis in enumerate(axes):
        if i == 0:
            tan = _dir3(tuple(
                centers[1][k] - centers[0][k] for k in range(3)))
        elif i == len(centers) - 1:
            tan = _dir3(tuple(
                centers[-1][k] - centers[-2][k] for k in range(3)))
        else:
            tan = _dir3(tuple(
                centers[i + 1][k] - centers[i - 1][k] for k in range(3)))
        if tan is None:
            return None
        if abs(abs(sum(tan[k] * axis[k] for k in range(3))) - 1.0) > (
                _CANAL_AXIS_DOT):
            return None
    return _loft_attrs(parsed, bbox)

def _sections_are_coplanar_loft(sections):
    """True when every section sits on one plane."""
    if not sections:
        return False
    axis = sections[0]['axis']
    origin = sections[0]['center']
    for sec in sections[1:]:
        if abs(abs(sum(axis[i] * sec['axis'][i] for i in range(3))) - 1.0) > (
                _CANAL_AXIS_DOT):
            return False
        delta = tuple(sec['center'][i] - origin[i] for i in range(3))
        if abs(sum(delta[i] * axis[i] for i in range(3))) > 1e-6:
            return False
    return True

def _sections_are_extruded_loft(sections):
    """True when sections are one ellipse translated along its axis."""
    if not sections:
        return False
    a0 = sections[0]['major']
    b0 = sections[0]['minor']
    d0 = sections[0]['major_dir']
    for sec in sections[1:]:
        if abs(sec['major'] - a0) > _OFFSET_RADIUS_EPS_MM:
            return False
        if abs(sec['minor'] - b0) > _OFFSET_RADIUS_EPS_MM:
            return False
        if abs(abs(sum(d0[i] * sec['major_dir'][i] for i in range(3))) - 1.0) > (
                _CANAL_AXIS_DOT):
            return False
    centers = [s['center'] for s in sections]
    return _points_are_collinear(centers)

def _loft_attrs(sections, bbox=None):
    """Identity dict for a loft leftover, or ``None``.

    Wave 165: ThruSections of elliptical sections. Do
    **not** invent grown loft sections. Circular
    sections are the pipe / canal leftover. A
    collapsed branch (``min(major, minor) ≤ 0``)
    stays ``other``. ``sections`` are the authored
    stations. Pure so the sandbox can pin the gate.
    """
    if sections is None or len(sections) < 3:
        return None
    parsed = []
    for item in sections:
        one = _normalize_loft_section(item)
        if one is None:
            return None
        parsed.append(one)
    if _sections_are_coplanar_loft(parsed):
        return None
    if _sections_are_extruded_loft(parsed):
        return None
    centers = [s['center'] for s in parsed]
    span = 0.0
    for i in range(1, len(centers)):
        span += math.dist(centers[i - 1], centers[i])
    if span <= _OFFSET_RADIUS_EPS_MM:
        return None
    out = {
        'kind':       'loft',
        'start':      parsed[0]['center'],
        'end':        parsed[-1]['center'],
        'start_axis': parsed[0]['axis'],
        'end_axis':   parsed[-1]['axis'],
        'sections':   tuple(
            (s['center'], s['axis'], s['major_dir'], s['major'], s['minor'])
            for s in parsed),
        'span':       span,
    }
    if bbox is not None:
        out['bbox'] = bbox
    return out

def _loft_sections_from_attrs(attrs):
    """Rebuild section dicts from a loft identity, or ``None``."""
    if not isinstance(attrs, dict):
        return None
    raw = attrs.get('sections')
    if raw:
        parsed = []
        for item in raw:
            if isinstance(item, dict):
                one = _normalize_loft_section(item)
            else:
                try:
                    center, axis, major_dir, major, minor = item
                except (TypeError, ValueError):
                    return None
                one = _normalize_loft_section({
                    'center': center, 'axis': axis,
                    'major_dir': major_dir, 'major': major, 'minor': minor,
                })
            if one is None:
                return None
            parsed.append(one)
        if len(parsed) >= 3:
            return parsed
    return None

def _poles_as_loft(poles):
    """Loft identity from a pole grid, or ``None``.

    Try each family of pole rows / columns as elliptical
    sections. A dish leftover refuses. Circular rows
    stay on the pipe / canal path (#999 honesty).
    """
    parsed = _parse_bezier_surface_poles(poles)
    if parsed is None:
        return None
    if _poles_as_canal(parsed) is not None:
        return None
    if _poles_as_pipe(parsed) is not None:
        return None
    families = (parsed, tuple(zip(*parsed)))
    for family in families:
        ellipses = []
        ok = True
        for row in family:
            elips = _fit_ellipse_3d(row)
            if elips is None:
                ok = False
                break
            ellipses.append(elips)
        if not ok:
            continue
        found = _ellipses_as_loft(ellipses)
        if found is not None:
            return found
    return None

def offset_loft_attrs(basis, offset_mm, bbox=None):
    """Identity for Offset of a loft leftover.

    Wave 165: the offset of a loft is not another loft
    with grown sections. Do **not** invent grown
    ``major`` / ``minor``. Identity is the basis loft
    + leftover offset. A collapsed branch
    (``min(major, minor) + offset ≤ 0``) stays
    ``other``. Circular sections stay on the pipe /
    canal path. A non-loft basis returns ``None`` so
    the five analytics stay on :func:`offset_analytic_attrs`
    and Wave 151–164 leftovers stay on their paths.
    Opposite slab planes never take this path. Pure
    so the sandbox can pin the gate without OCC.
    """
    if not isinstance(basis, dict):
        return None
    if basis.get('kind') != 'loft':
        return None
    try:
        delta = float(offset_mm)
    except (TypeError, ValueError):
        return None
    # Offset-0 is the authored leftover, not a rebuild.
    # Wave 158 laptop ``b0a1ff41`` lost Housing.plane_0
    # when that swap replaced authored meridians.
    if abs(delta) <= _OFFSET_RADIUS_EPS_MM:
        return None
    sections = _loft_sections_from_attrs(basis)
    if sections is None:
        return None
    built = _loft_attrs(sections, bbox)
    if built is None:
        return None
    try:
        sizes = [min(float(s['major']), float(s['minor'])) for s in sections]
    except (TypeError, ValueError, KeyError):
        return None
    if min(sizes) + delta <= _OFFSET_RADIUS_EPS_MM:
        return None
    out = dict(built)
    out['offset'] = delta
    if bbox is not None:
        out['bbox'] = bbox
    elif basis.get('bbox') is not None:
        out['bbox'] = basis['bbox']
    return out

def _loft_from_geom_surface(geom):
    """Loft identity by sampling isocurves, or ``None``.

    Wave 165: ThruSections leaves a BSpline. Sample each
    parameter family; elliptical sections that are not
    circles are this leftover. Peel RectangularTrimmed
    first. A dish leftover refuses. A pipe / canal
    leftover refuses.
    """
    if geom is None:
        return None
    peeled = _peel_trimmed_surface(geom)
    from OCC.Core.GeomAdaptor import GeomAdaptor_Surface

    try:
        adapt = GeomAdaptor_Surface(peeled)
        u1, u2 = float(adapt.FirstUParameter()), float(adapt.LastUParameter())
        v1, v2 = float(adapt.FirstVParameter()), float(adapt.LastVParameter())
    except Exception:
        return None
    if not math.isfinite(u1 + u2 + v1 + v2):
        return None
    if abs(u2 - u1) <= 1e-12 or abs(v2 - v1) <= 1e-12:
        return None
    # A plane / cylinder / cone / sphere / torus is not a loft.
    # Sampling its isocurves cannot change that — the fit
    # refuses — and the sample is what the shipped-face walk
    # was spending its time on. Same refusal the canal and
    # pipe samplers already make.
    try:
        from OCC.Core.GeomAbs import (
            GeomAbs_Cone,
            GeomAbs_Cylinder,
            GeomAbs_Plane,
            GeomAbs_Sphere,
            GeomAbs_Torus,
        )
        if adapt.GetType() in (
                GeomAbs_Plane, GeomAbs_Cylinder, GeomAbs_Cone,
                GeomAbs_Sphere, GeomAbs_Torus):
            return None
    except Exception:
        pass

    def _sample_iso(fixed_is_u, t):
        # Eight stations. More does not move the ellipse fit on
        # the shipped set, and an unbounded count is how an iso
        # walk stops being a classifier and becomes a hang.
        pts = []
        for k in range(8):
            s = k / 7.0
            try:
                if fixed_is_u:
                    pnt = adapt.Value(t, v1 + s * (v2 - v1))
                else:
                    pnt = adapt.Value(u1 + s * (u2 - u1), t)
            except Exception:
                return None
            pts.append((float(pnt.X()), float(pnt.Y()), float(pnt.Z())))
        return _fit_ellipse_3d(pts)

    for fixed_is_u, lo, hi in ((True, u1, u2), (False, v1, v2)):
        ellipses = []
        ok = True
        for k in range(5):
            t = lo + (k / 4.0) * (hi - lo)
            elips = _sample_iso(fixed_is_u, t)
            if elips is None:
                ok = False
                break
            ellipses.append(elips)
        if not ok:
            continue
        found = _ellipses_as_loft(ellipses)
        if found is not None:
            return found
    return None

def _loft_handle_as_analytic(geom, bbox=None):
    """Attrs from a loft leftover, or ``None``.

    Wave 165: unwrap ``RectangularTrimmedSurface`` and
    classify a ThruSections leftover of elliptical
    sections. A pipe leftover stays on the Wave 164
    path. A canal leftover stays on the Wave 163
    path. A dish BSplineSurface stays on the Wave
    162 path. A ruled extrusion stays on the
    #999 / #1011 path. Not a redo of
    OffsetPipeLeftover (#1040),
    OffsetCanalLeftover (#1035),
    OffsetBSplineSurfaceLeftover (#1028) or
    OffsetBezierSurfaceLeftover (#1022).
    """
    if geom is None:
        return None
    peeled = _peel_trimmed_surface(geom)
    identity = _bspline_surface_identity(peeled)
    if identity is not None:
        poles = identity[0]
        found = _poles_as_loft(poles)
        if found is not None:
            if bbox is not None:
                found = dict(found)
                found['bbox'] = bbox
            return found
    bezier = _bezier_surface_identity(peeled)
    if bezier is not None:
        found = _poles_as_loft(bezier[0])
        if found is not None:
            if bbox is not None:
                found = dict(found)
                found['bbox'] = bbox
            return found
    try:
        found = _loft_from_geom_surface(peeled)
    except Exception:
        found = None
    if found is None:
        return None
    if bbox is not None:
        found = dict(found)
        found['bbox'] = bbox
    return found

def _offset_loft_handle_as_analytic(geom, bbox=None):
    """Attrs from Offset of a loft leftover, or ``None``.

    Wave 165: unwrap ``RectangularTrimmedSurface`` and read
    the ``Geom_OffsetSurface``. Classify the basis as
    ``loft``, then keep the leftover offset as an
    identity field. Do **not** invent grown loft
    sections — the offset of a loft is not a grown
    loft (plane-phantom 0 / Decision 9 style: do not
    invent an analytic). Circular sections stay on
    the pipe / canal / torus / cylinder / cone path.
    A dish BSplineSurface stays on the Wave 162 path.
    Curve-based Offset leftovers stay first-class.
    A collapsed branch stays ``other``. Opposite slab
    planes never take this path. Not a redo of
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
    offset_h = _downcast_offset_surface(peeled)
    if offset_h is not None:
        basis = _offset_basis_surface(offset_h)
        if basis is not None:
            loft = _loft_handle_as_analytic(basis, bbox)
            if loft is not None and loft.get('kind') == 'loft':
                delta = _offset_distance(offset_h)
                if delta is None:
                    return None
                existing = 0.0
                try:
                    existing = float(loft.get('offset') or 0.0)
                except (TypeError, ValueError):
                    existing = 0.0
                combined = delta + existing
                if abs(combined) <= _OFFSET_RADIUS_EPS_MM:
                    return None
                return offset_loft_attrs(loft, combined, bbox)
            if loft is not None:
                return None
        return None
    # After a fillet-safe leftover write: the loft itself
    # (no Offset wrap). Offset identity stays in-memory;
    # this path only claims a leftover that already
    # carries a non-zero offset field.
    loft = _loft_handle_as_analytic(peeled, bbox)
    if loft is None or loft.get('kind') != 'loft':
        return None
    try:
        delta = float(loft.get('offset') or 0.0)
    except (TypeError, ValueError):
        return None
    if abs(delta) <= _OFFSET_RADIUS_EPS_MM:
        return None
    if bbox is not None:
        out = dict(loft)
        out['bbox'] = bbox
        return out
    return loft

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

def _apply_plane_face_orientation(occ_face, predicted):
    """Flip an offset-plane normal when the face is REVERSED."""
    if predicted is None or predicted.get('kind') != 'plane':
        return predicted
    from OCC.Core.TopAbs import TopAbs_REVERSED
    try:
        reversed_face = occ_face.Orientation() == TopAbs_REVERSED
    except Exception:
        reversed_face = False
    if not reversed_face:
        return predicted
    normal = predicted.get('normal')
    if normal is None:
        return predicted
    out = dict(predicted)
    out['normal'] = tuple(-float(c) for c in normal)
    return out

def _face_geom_surface(occ_face):
    """``BRep_Tool.Surface`` of a face, location applied once, or ``None``.

    #2668: ``_face_geom_surface`` once applied the location twice
    (θ read as 2θ); it now applies it once.

    One-argument ``BRep_Tool.Surface(face)`` already returns a copy
    with the face location applied (see ``_OCC_FACE_ATTRS_CACHE``
    and ``_surface_and_location``).
    A pattern copy carries that placement as a location and nothing
    else. Transforming the copy by ``face.Location()`` again reads
    the instance at twice its angle.
    """
    from OCC.Core.BRep import BRep_Tool

    try:
        geom = BRep_Tool.Surface(occ_face)
    except Exception:
        return None
    if not _handle_alive(geom):
        return None
    return geom

def _adaptor_stored_surface(surf):
    """Underlying ``Geom_Surface`` from a ``BRepAdaptor_Surface``."""
    getter = getattr(surf, 'Surface', None)
    if not callable(getter):
        return None
    try:
        geom = getter()
    except Exception:
        return None
    return geom if _handle_alive(geom) else None

def _adaptor_offset_distance(surf):
    """Signed offset (mm) from a ``BRepAdaptor_Surface``, or ``None``."""
    for name in ('OffsetValue', 'Offset'):
        getter = getattr(surf, name, None)
        if not callable(getter):
            continue
        try:
            value = getter()
        except Exception:
            continue
        try:
            return float(value)
        except (TypeError, ValueError):
            continue
    return None

def _adaptor_offset_basis(surf):
    """Basis surface from a ``BRepAdaptor_Surface``, or ``None``.

    Only ``BasisSurface`` — ``Surface`` on the adaptor is the
    stored leftover (often a rectangular trim of the offset)
    and is handled separately.
    """
    getter = getattr(surf, 'BasisSurface', None)
    if not callable(getter):
        return None
    try:
        return getter()
    except Exception:
        return None

def _geom_from_maybe_adaptor(obj):
    """``Geom_Surface`` from an adaptor wrap, or ``obj`` itself."""
    if obj is None:
        return None
    getter = getattr(obj, 'Surface', None)
    if callable(getter):
        try:
            geom = getter()
        except Exception:
            geom = None
        if _handle_alive(geom):
            return geom
    return obj

def _peel_trimmed_surface(geom, *, _depth: int = 0):
    """``RectangularTrimmedSurface.BasisSurface`` until not a trim.

    ``Geom_OffsetSurface`` also has ``BasisSurface`` — do not
    peel that here. Depth-capped. Missing wraps return ``geom``.
    """
    if geom is None or _depth > 6:
        return geom
    trimmed = _downcast_rectangular_trimmed(geom)
    if trimmed is None:
        return geom
    getter = getattr(trimmed, 'BasisSurface', None)
    if not callable(getter):
        return geom
    try:
        inner = getter()
    except Exception:
        return geom
    if not _handle_alive(inner):
        return geom
    return _peel_trimmed_surface(inner, _depth=_depth + 1)

def _geom_dynamic_name(geom) -> str:
    """``Standard_Type.Name`` of a geom handle, or ``''``."""
    if geom is None:
        return ''
    try:
        dyn = geom.DynamicType()
    except Exception:
        return ''
    if dyn is None:
        return ''
    try:
        name = dyn.Name()
    except Exception:
        return ''
    return str(name) if name is not None else ''

def _handle_alive(obj) -> bool:
    """False for ``None`` / a null OCC handle."""
    if obj is None:
        return False
    try:
        if obj.IsNull():
            return False
    except Exception:
        pass
    return True

def _downcast_named(geom, class_name: str, type_token: str):
    """DownCast ``geom`` to ``OCC.Core.Geom.<class_name>``, or ``None``.

    Check ``DynamicType`` before DownCast — pythonocc can crash
    on a mismatched handle (issue #1366). ``hasattr`` is the
    fallback when DynamicType is missing.
    """
    if not _handle_alive(geom):
        return None
    name = _geom_dynamic_name(geom)
    looks_like = bool(name) and type_token in name
    if name and not looks_like:
        return None
    try:
        from OCC.Core import Geom as _Geom
        cls = getattr(_Geom, class_name, None)
        down = getattr(cls, 'DownCast', None) if cls is not None else None
        if callable(down):
            handle = down(geom)
            if _handle_alive(handle):
                return handle
    except Exception:
        pass
    if looks_like:
        return geom
    return None

def _downcast_offset_surface(geom):
    """``Geom_OffsetSurface`` handle, or ``None``."""
    handle = _downcast_named(geom, 'Geom_OffsetSurface', 'OffsetSurface')
    if handle is not None:
        return handle
    # DynamicType missing: Offset + BasisSurface is the leftover.
    if (callable(getattr(geom, 'Offset', None))
            and callable(getattr(geom, 'BasisSurface', None))
            and not callable(getattr(geom, 'UTrim', None))):
        return geom
    return None

def _downcast_rectangular_trimmed(geom):
    """``Geom_RectangularTrimmedSurface`` handle, or ``None``.

    Wave 140: ``MakeFace`` leftovers expose ``BasisSurface`` +
    ``Bounds``. Prefer a DownCast when DynamicType names the
    trim; when the name is an opaque handle, still peel — a
    ``Geom_OffsetSurface`` is excluded by ``Offset``.
    """
    handle = _downcast_named(
        geom, 'Geom_RectangularTrimmedSurface', 'RectangularTrimmed')
    if handle is not None:
        return handle
    if (callable(getattr(geom, 'BasisSurface', None))
            and callable(getattr(geom, 'Bounds', None))
            and not callable(getattr(geom, 'Offset', None))):
        name = _geom_dynamic_name(geom)
        if name and 'Offset' in name:
            return None
        if name and (
                'BSpline' in name or 'Bezier' in name
                or 'Revolution' in name or 'Extrusion' in name):
            return None
        return geom
    return None

def _offset_equivalent_surface(offset_h):
    """Canonic equivalent of an OffsetSurface, or ``None``.

    ``Geom_OffsetSurface.Surface()`` returns the plane / cylinder
    / cone / sphere / torus with the offset already applied when the
    basis is canonic. Do not apply the offset again.
    """
    getter = getattr(offset_h, 'Surface', None)
    if not callable(getter):
        return None
    try:
        equiv = getter()
    except Exception:
        return None
    if not _handle_alive(equiv):
        return None
    # Refuse a self-return that would recurse.
    try:
        if equiv.IsEqual(offset_h):
            return None
    except Exception:
        pass
    name = _geom_dynamic_name(equiv)
    if name and 'OffsetSurface' in name:
        return None
    return equiv

def _offset_distance(geom):
    """Signed offset from a ``Geom_OffsetSurface``, or ``None``."""
    getter = getattr(geom, 'Offset', None)
    if not callable(getter):
        return None
    try:
        return float(getter())
    except Exception:
        return None

def _offset_basis_surface(geom):
    """Basis surface of a ``Geom_OffsetSurface``, or ``None``."""
    getter = getattr(geom, 'BasisSurface', None)
    if not callable(getter):
        return None
    try:
        basis = getter()
    except Exception:
        return None
    return basis if _handle_alive(basis) else None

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

def seam_split_groups(occ_faces: list) -> list:
    """Group the faces that a boolean split along a periodic seam.

    A cylinder is one OCC face with a seam edge at u = 0 ≡ 2π. Cut a
    keyway into it and the seam is no longer interior: OCC hands back
    **two** faces on the same infinite cylinder, and the registry's one
    name for the bore (``FlangeBody.lateral_inner``) then has two
    candidates whose attributes are identical to the last digit. The
    matcher rejects both — not because it cannot see them, but because
    its gap test correctly reports that it cannot choose. There is
    nothing to choose: the name means the whole bore.

    Two faces belong to one group when

      1. their attrs describe the **same underlying surface** — same
         kind, same axis, same radius or apex and half-angle; and
      2. they **share a topologically identical edge** (``IsSame``,
         not a coincident copy); and
      3. that shared edge is a **straight line parallel to the axis** —
         a generatrix, which is what a circumferential split leaves
         behind.

    All three are needed, and the third is what makes the rule safe.
    Condition 1 alone would swallow spur_gear's 24 tooth-gap arcs,
    which sit on one cylinder at one axial band and differ only in u.
    Condition 2 rules those out — tooth material separates them, so no
    two of them touch. Condition 3 rules out an *axial* split, where
    two coaxial bands of equal radius meet along a circle: oring_piston
    has three such bands with grooves between them, and they are three
    features with three names, not one surface in three pieces.

    Restricted on purpose to faces that have an identity key from
    ``_surface_identity_key`` (see its docstring for the kinds) **and**
    an axis. Condition 3 needs the axis: a face with a key but no axis
    (a ruled loft's hyperbolic-paraboloid side, #4217) has no
    generatrix, so it is never grouped. Planes and general
    B-spline/Bezier surfaces, lofts and pipes get no key at all. Two
    coplanar faces that a boolean left sharing an edge are a different
    phenomenon, and are left alone rather than folded in on the
    strength of an analogy.

    Parameters
    ----------
    occ_faces
        The ``TopoDS_Face`` objects, in the order the caller will pass
        them to ``assign_matches``.

    Returns
    -------
    list
        Groups of **indices into** ``occ_faces``, each of length ≥ 2,
        in ascending order. Faces in no group are simply absent — a
        caller can treat any index it does not find as its own group of
        one.
    """
    from OCC.Core.BRepAdaptor import BRepAdaptor_Curve
    from OCC.Core.GeomAbs import GeomAbs_Line
    from OCC.Core.TopAbs import TopAbs_EDGE
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopoDS import topods

    from kenforma.drawing.autodim._catalog import AXIS_PARALLEL_DOT

    attrs = [occ_face_attrs(f) for f in occ_faces]

    # Bucket by underlying surface first, so the pairwise topology walk
    # below only ever runs inside a handful of candidates.
    buckets: dict = {}
    for i, a in enumerate(attrs):
        key = _surface_identity_key(a)
        # A ruled loft's twisted sides come back as hyperbolic
        # paraboloids: an identity key, but no axis. A vane cut by a
        # hub leaves pieces with one key, and the generatrix test
        # below then raised KeyError: 'axis' for every later fillet
        # (#4217). No axis means no generatrix, so leave them out.
        if key is not None and a.get('axis'):
            buckets.setdefault(key, []).append(i)

    def face_edges(index: int) -> list:
        out = []
        explorer = TopExp_Explorer(occ_faces[index], TopAbs_EDGE)
        while explorer.More():
            out.append(topods.Edge(explorer.Current()))
            explorer.Next()
        return out

    def is_generatrix(edge, axis: tuple) -> bool:
        curve = BRepAdaptor_Curve(edge)
        if curve.GetType() != GeomAbs_Line:
            return False
        d = curve.Line().Direction()
        dot = abs(d.X() * axis[0] + d.Y() * axis[1] + d.Z() * axis[2])
        return dot >= AXIS_PARALLEL_DOT

    parent = list(range(len(occ_faces)))

    def find(x: int) -> int:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(x: int, y: int) -> None:
        rx, ry = find(x), find(y)
        if rx != ry:
            parent[max(rx, ry)] = min(rx, ry)

    for members in buckets.values():
        if len(members) < 2:
            continue
        edges = {i: face_edges(i) for i in members}
        for a_pos in range(len(members)):
            for b_pos in range(a_pos + 1, len(members)):
                i, j = members[a_pos], members[b_pos]
                axis = attrs[i]['axis']
                if any(ea.IsSame(eb) and is_generatrix(ea, axis)
                       for ea in edges[i] for eb in edges[j]):
                    union(i, j)

    grouped: dict = {}
    for i in range(len(occ_faces)):
        if _surface_identity_key(attrs[i]) is None:
            continue
        grouped.setdefault(find(i), []).append(i)
    return [tuple(sorted(m)) for m in grouped.values() if len(m) > 1]

def _surface_identity_key(attrs: dict):
    """A hashable identity for the *infinite* surface ``attrs`` lies on.

    Keyed kinds: cylinder, cone, extruded_ellipse, revolved_ellipse,
    extruded_hyperbola, revolved_hyperbola, extruded_parabola,
    revolved_parabola, paraboloid, ellipsoid, hyperbolic_paraboloid,
    elliptic_paraboloid, elliptic_cone, elliptic_cylinder,
    hyperbolic_cylinder, parabolic_cylinder, hyperbolic_cone,
    parabolic_cone, extruded_bezier, revolved_bezier, extruded_bspline,
    revolved_bspline.

    ``None`` for every other kind: planes, tori, spheres, general
    B-spline/Bezier surfaces (bspline_surface, bezier_surface), lofts,
    pipes, hyperboloids, canal surfaces and unknown. A key alone does
    not make a face seam-groupable: ``seam_split_groups`` also needs an
    axis. hyperbolic_paraboloid never carries one. Optional-axis kinds:
    elliptic_paraboloid, elliptic_cone, elliptic_cylinder,
    hyperbolic_cylinder, parabolic_cylinder, hyperbolic_cone,
    parabolic_cone. These are keyed with or without an axis, and one
    without an axis is never grouped. The axis, where present,
    is taken by magnitude because OCC is free to hand back either sense
    for the same surface.
    """
    digits = max(0, -int(math.floor(math.log10(SURFACE_IDENTITY_TOL_MM))))
    if attrs.get('kind') == 'cylinder':
        return ('cylinder',
                round(attrs['radius'], digits),
                tuple(round(abs(c), digits) for c in attrs['axis']),
                tuple(round(c, 4) for c in attrs['point']))
    if attrs.get('kind') == 'cone':
        return ('cone',
                tuple(round(c, 4) for c in attrs.get('apex', ())),
                tuple(round(abs(c), digits) for c in attrs['axis']),
                round(abs(attrs.get('half_angle', 0.0)), digits))
    if attrs.get('kind') == 'extruded_ellipse':
        # An ellipse swept along a line closes on itself exactly as a
        # circle does, so it has a seam and a boolean can expose it.
        # The major direction is taken by magnitude for the same reason
        # the axis is: OCC may hand back either sense of it.
        return ('extruded_ellipse',
                tuple(round(c, 4) for c in attrs['center']),
                round(attrs['major'], digits),
                round(attrs['minor'], digits),
                tuple(round(abs(c), _DIRECTION_DIGITS)
                      for c in attrs['major_dir']),
                tuple(round(abs(c), digits) for c in attrs['axis']),
                round(float(attrs.get('offset') or 0.0), digits))
    if attrs.get('kind') == 'revolved_ellipse':
        # Revolution of an ellipse is periodic about the
        # pull the same way an extrusion of an ellipse is
        # periodic about the seam. Offset leftover identity
        # is the basis oval + leftover offset (Wave 152).
        return ('revolved_ellipse',
                tuple(round(c, 4) for c in attrs['center']),
                round(attrs['major'], digits),
                round(attrs['minor'], digits),
                tuple(round(abs(c), _DIRECTION_DIGITS)
                      for c in attrs.get('major_dir', ())),
                tuple(round(abs(c), digits) for c in attrs['axis']),
                round(float(attrs.get('offset') or 0.0), digits))
    if attrs.get('kind') == 'extruded_hyperbola':
        # A hyperbola swept along a line is not closed, but
        # a boolean can still split the leftover wall.
        # Offset leftover identity is the basis hyperbola +
        # leftover offset (Wave 153). Do not invent grown
        # major / minor.
        return ('extruded_hyperbola',
                tuple(round(c, 4) for c in attrs['center']),
                round(attrs['major'], digits),
                round(attrs['minor'], digits),
                tuple(round(abs(c), _DIRECTION_DIGITS)
                      for c in attrs['major_dir']),
                tuple(round(abs(c), digits) for c in attrs['axis']),
                round(float(attrs.get('offset') or 0.0), digits))
    if attrs.get('kind') == 'revolved_hyperbola':
        # Revolution of a hyperbola is periodic about the
        # pull the same way a revolved ellipse is periodic
        # about the seam. Offset leftover identity is the
        # basis hyperbola + leftover offset (Wave 154).
        # Do not invent grown major / minor.
        return ('revolved_hyperbola',
                tuple(round(c, 4) for c in attrs['center']),
                round(attrs['major'], digits),
                round(attrs['minor'], digits),
                tuple(round(abs(c), _DIRECTION_DIGITS)
                      for c in attrs.get('major_dir', ())),
                tuple(round(abs(c), digits) for c in attrs['axis']),
                round(float(attrs.get('offset') or 0.0), digits))
    if attrs.get('kind') == 'extruded_parabola':
        # A parabola swept along a line is not closed, but
        # a boolean can still split the leftover wall.
        # Offset leftover identity is the basis parabola +
        # leftover offset (Wave 155). Do not invent a
        # grown focal.
        return ('extruded_parabola',
                tuple(round(c, 4) for c in attrs['center']),
                round(attrs['focal'], digits),
                tuple(round(abs(c), _DIRECTION_DIGITS)
                      for c in attrs['major_dir']),
                tuple(round(abs(c), digits) for c in attrs['axis']),
                round(float(attrs.get('offset') or 0.0), digits))
    if attrs.get('kind') == 'revolved_parabola':
        # Revolution of a parabola is periodic about the
        # pull the same way a revolved hyperbola is
        # periodic about the seam. Offset leftover
        # identity is the basis parabola + leftover
        # offset (Wave 156). Do not invent a grown focal.
        return ('revolved_parabola',
                tuple(round(c, 4) for c in attrs['center']),
                round(attrs['focal'], digits),
                tuple(round(abs(c), _DIRECTION_DIGITS)
                      for c in attrs.get('major_dir', ())),
                tuple(round(abs(c), digits) for c in attrs['axis']),
                round(float(attrs.get('offset') or 0.0), digits))
    if attrs.get('kind') == 'paraboloid':
        # On-axis parabola revolution is periodic about
        # the pull. Offset leftover identity is the
        # basis paraboloid + leftover offset (Wave 168).
        # Do not invent a grown focal. An off-axis
        # parabola stays on the revolved_parabola key.
        return ('paraboloid',
                tuple(round(c, 4) for c in attrs['point']),
                round(attrs['focal'], digits),
                tuple(round(abs(c), digits) for c in attrs['axis']),
                round(float(attrs.get('offset') or 0.0), digits))
    if attrs.get('kind') == 'ellipsoid':
        # On-axis ellipse revolution is periodic about
        # the pull. Offset leftover identity is the
        # basis ellipsoid + leftover offset (Wave 169).
        # Do not invent grown major / minor. An off-axis
        # ellipse stays on the revolved_ellipse key.
        return ('ellipsoid',
                tuple(round(c, 4) for c in attrs['center']),
                round(attrs['major'], digits),
                round(attrs['minor'], digits),
                tuple(round(abs(c), _DIRECTION_DIGITS)
                      for c in attrs.get('major_dir', ())),
                tuple(round(abs(c), digits) for c in attrs['axis']),
                round(float(attrs.get('offset') or 0.0), digits))
    if attrs.get('kind') == 'hyperbolic_paraboloid':
        # Bilinear saddle leftover. Offset leftover
        # identity is the basis poles + leftover offset
        # (Wave 170). Do not invent grown poles. A
        # degree-2 dish stays on the bezier_surface key.
        poles = attrs.get('poles') or ()
        flat = tuple(
            tuple(round(c, 4) for c in pt)
            for row in poles for pt in row)
        return ('hyperbolic_paraboloid',
                flat,
                tuple(round(abs(c), _DIRECTION_DIGITS)
                      for c in attrs.get('major_dir', ())),
                round(float(attrs.get('offset') or 0.0), digits))
    if attrs.get('kind') == 'elliptic_paraboloid':
        # Degree-2 elliptic-paraboloid leftover. Offset
        # leftover identity is the basis poles + leftover
        # offset (Wave 171). Do not invent grown poles.
        # A bilinear saddle stays on the hyperbolic_
        # paraboloid key. A revolution paraboloid stays
        # on the paraboloid key. A generic dish stays
        # on the bezier_surface key.
        poles = attrs.get('poles') or ()
        flat = tuple(
            tuple(round(c, 4) for c in pt)
            for row in poles for pt in row)
        return ('elliptic_paraboloid',
                flat,
                tuple(round(abs(c), _DIRECTION_DIGITS)
                      for c in attrs.get('axis', ())),
                tuple(round(abs(c), _DIRECTION_DIGITS)
                      for c in attrs.get('major_dir', ())),
                round(float(attrs.get('offset') or 0.0), digits))
    if attrs.get('kind') == 'elliptic_cone':
        # Degree 2×1 elliptic-cone leftover. Offset
        # leftover identity is the basis poles + leftover
        # offset (Wave 172). Do not invent grown poles /
        # semi-axes. A circular cone stays on the cone
        # key. A generic dish stays on the bezier_surface
        # key.
        poles = attrs.get('poles') or ()
        flat = tuple(
            tuple(round(c, 4) for c in pt)
            for row in poles for pt in row)
        return ('elliptic_cone',
                flat,
                tuple(round(c, 4) for c in attrs.get('apex', ())),
                tuple(round(abs(c), _DIRECTION_DIGITS)
                      for c in attrs.get('axis', ())),
                round(float(attrs.get('offset') or 0.0), digits))
    if attrs.get('kind') == 'elliptic_cylinder':
        # Degree 2×1 elliptic-cylinder leftover. Offset
        # leftover identity is the basis poles + leftover
        # offset (Wave 173). Do not invent grown poles /
        # semi-axes. A circular cylinder stays on the
        # cylinder key. A concurrent-ruling elliptic
        # cone stays on the elliptic_cone key. A generic
        # dish stays on the bezier_surface key.
        poles = attrs.get('poles') or ()
        flat = tuple(
            tuple(round(c, 4) for c in pt)
            for row in poles for pt in row)
        return ('elliptic_cylinder',
                flat,
                tuple(round(abs(c), _DIRECTION_DIGITS)
                      for c in attrs.get('axis', ())),
                tuple(round(abs(c), _DIRECTION_DIGITS)
                      for c in attrs.get('major_dir', ())),
                round(float(attrs.get('offset') or 0.0), digits))
    if attrs.get('kind') == 'hyperbolic_cylinder':
        # Degree 2×1 hyperbolic-cylinder leftover. Offset
        # leftover identity is the basis poles + leftover
        # offset (Wave 174). Do not invent grown poles /
        # semi-axes. A circular cylinder stays on the
        # cylinder key. A flattened elliptic cylinder
        # stays on that leftover. A generic dish stays
        # on the bezier_surface key.
        poles = attrs.get('poles') or ()
        flat = tuple(
            tuple(round(c, 4) for c in pt)
            for row in poles for pt in row)
        return ('hyperbolic_cylinder',
                flat,
                tuple(round(abs(c), _DIRECTION_DIGITS)
                      for c in attrs.get('axis', ())),
                tuple(round(abs(c), _DIRECTION_DIGITS)
                      for c in attrs.get('major_dir', ())),
                round(float(attrs.get('offset') or 0.0), digits))
    if attrs.get('kind') == 'parabolic_cylinder':
        # Degree 2×1 parabolic-cylinder leftover. Offset
        # leftover identity is the basis poles + leftover
        # offset (Wave 175). Do not invent grown poles /
        # semi-axes. A circular cylinder stays on the
        # cylinder key. A flattened elliptic cylinder
        # stays on that leftover. An opened hyperbolic
        # cylinder stays on that leftover. A generic
        # dish stays on the bezier_surface key.
        poles = attrs.get('poles') or ()
        flat = tuple(
            tuple(round(c, 4) for c in pt)
            for row in poles for pt in row)
        return ('parabolic_cylinder',
                flat,
                tuple(round(abs(c), _DIRECTION_DIGITS)
                      for c in attrs.get('axis', ())),
                tuple(round(abs(c), _DIRECTION_DIGITS)
                      for c in attrs.get('major_dir', ())),
                round(float(attrs.get('offset') or 0.0), digits))
    if attrs.get('kind') == 'hyperbolic_cone':
        # Degree 2×1 hyperbolic-cone leftover. Offset
        # leftover identity is the basis poles + leftover
        # offset (Wave 176). Do not invent grown poles /
        # semi-axes. A circular cone stays on the cone
        # key. A flattened elliptic cone stays on the
        # elliptic_cone key. A generic dish stays on
        # the bezier_surface key.
        poles = attrs.get('poles') or ()
        flat = tuple(
            tuple(round(c, 4) for c in pt)
            for row in poles for pt in row)
        return ('hyperbolic_cone',
                flat,
                tuple(round(c, 4) for c in attrs.get('apex', ())),
                tuple(round(abs(c), _DIRECTION_DIGITS)
                      for c in attrs.get('axis', ())),
                round(float(attrs.get('offset') or 0.0), digits))
    if attrs.get('kind') == 'parabolic_cone':
        # Degree 2×1 parabolic-cone leftover. Offset
        # leftover identity is the basis poles + leftover
        # offset (Wave 177). Do not invent grown poles /
        # semi-axes. A circular cone stays on the cone
        # key. A flattened elliptic cone stays on the
        # elliptic_cone key. An opened hyperbolic cone
        # stays on the hyperbolic_cone key. A generic
        # dish stays on the bezier_surface key.
        poles = attrs.get('poles') or ()
        flat = tuple(
            tuple(round(c, 4) for c in pt)
            for row in poles for pt in row)
        return ('parabolic_cone',
                flat,
                tuple(round(c, 4) for c in attrs.get('apex', ())),
                tuple(round(abs(c), _DIRECTION_DIGITS)
                      for c in attrs.get('axis', ())),
                round(float(attrs.get('offset') or 0.0), digits))
    if attrs.get('kind') == 'extruded_bezier':
        # A bezier swept along a line is not closed, but
        # a boolean can still split the leftover wall.
        # Offset leftover identity is the basis bezier +
        # leftover offset (Wave 157). Do not invent
        # grown poles.
        poles = attrs.get('poles') or ()
        weights = attrs.get('weights') or ()
        return ('extruded_bezier',
                tuple(tuple(round(c, 4) for c in p) for p in poles),
                tuple(round(float(w), digits) for w in weights),
                int(attrs.get('degree', 0)),
                tuple(round(abs(c), _DIRECTION_DIGITS)
                      for c in attrs['major_dir']),
                tuple(round(abs(c), digits) for c in attrs['axis']),
                round(float(attrs.get('offset') or 0.0), digits))
    if attrs.get('kind') == 'revolved_bezier':
        # Revolution of a bezier is periodic about the
        # pull the same way a revolved parabola is
        # periodic about the seam. Offset leftover
        # identity is the basis bezier + leftover
        # offset (Wave 158). Do not invent grown poles.
        # A leftover bezier that STEP stored as a
        # single-span BSpline of the same poles is this
        # leftover (Wave 157 laptop ``4fe45923``).
        poles = attrs.get('poles') or ()
        weights = attrs.get('weights') or ()
        return ('revolved_bezier',
                tuple(tuple(round(c, 4) for c in p) for p in poles),
                tuple(round(float(w), digits) for w in weights),
                int(attrs.get('degree', 0)),
                tuple(round(abs(c), _DIRECTION_DIGITS)
                      for c in attrs.get('major_dir', ())),
                tuple(round(abs(c), digits) for c in attrs['axis']),
                round(float(attrs.get('offset') or 0.0), digits))
    if attrs.get('kind') == 'extruded_bspline':
        # A multi-span bspline swept along a line is not
        # closed, but a boolean can still split the
        # leftover wall. Offset leftover identity is the
        # basis bspline + leftover offset (Wave 159).
        # Do not invent grown poles / knots. A
        # single-span BSpline of the same poles is the
        # Wave 157 / 158 bezier leftover.
        poles = attrs.get('poles') or ()
        weights = attrs.get('weights') or ()
        knots = attrs.get('knots') or ()
        mults = attrs.get('multiplicities') or ()
        return ('extruded_bspline',
                tuple(tuple(round(c, 4) for c in p) for p in poles),
                tuple(round(float(w), digits) for w in weights),
                int(attrs.get('degree', 0)),
                tuple(round(float(k), digits) for k in knots),
                tuple(int(m) for m in mults),
                tuple(round(abs(c), _DIRECTION_DIGITS)
                      for c in attrs['major_dir']),
                tuple(round(abs(c), digits) for c in attrs['axis']),
                round(float(attrs.get('offset') or 0.0), digits))
    if attrs.get('kind') == 'revolved_bspline':
        # Revolution of a multi-span bspline is periodic
        # about the pull the same way a revolved bezier
        # is periodic about the seam. Offset leftover
        # identity is the basis bspline + leftover
        # offset (Wave 160). Do not invent grown poles /
        # knots. A single-span BSpline of the same poles
        # is the Wave 157 / 158 bezier leftover.
        poles = attrs.get('poles') or ()
        weights = attrs.get('weights') or ()
        knots = attrs.get('knots') or ()
        mults = attrs.get('multiplicities') or ()
        return ('revolved_bspline',
                tuple(tuple(round(c, 4) for c in p) for p in poles),
                tuple(round(float(w), digits) for w in weights),
                int(attrs.get('degree', 0)),
                tuple(round(float(k), digits) for k in knots),
                tuple(int(m) for m in mults),
                tuple(round(abs(c), _DIRECTION_DIGITS)
                      for c in attrs.get('major_dir', ())),
                tuple(round(abs(c), digits) for c in attrs['axis']),
                round(float(attrs.get('offset') or 0.0), digits))
    return None
