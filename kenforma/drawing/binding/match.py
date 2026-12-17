"""
kenforma.drawing.binding.match
==============================
Score (NamedFace, OCC face) pairs and assign each NamedFace to its
best-matching OCC face.

The scorer combines:
  - **Kind compatibility** (hard reject if planes vs cylinders, etc.)
  - **Normal alignment** for planes (1 - |dot product|; anti-parallel
    is fine because OCC's plane orientation conventions can flip)
  - **Position closeness**: perpendicular distance for cylinders
    (their anchor point can be anywhere along the axis) and for planes
    (any point on a plane is on it, wherever OCC put its anchor)
  - **On-face test**: distance from the predicted point to the
    candidate face's bounding box, which is what tells coplanar faces
    apart and what rejects a predicted face that isn't in the material
  - **Radius difference** for cylinders, banded by the feature
    catalog's ``RADIUS_TOLERANCE_MM`` so OCC's boolean noise doesn't
    erode the runner-up gap
  - **Apex, axis and half-angle** for cones
  - **Centre, axis, major and minor radius** for tori — a hole-rim
    fillet and a constant-radius arc sweep both emit these; without
    them two equal-radius rims score 0.0 and the gap gate refuses
  - **Semi-axes, major direction and centre** for extruded ellipses
  - **Axial extent** for cylinders whose prediction carries one, as a
    capped tiebreaker that separates two coaxial cylinders of the same
    radius without being able to veto an otherwise-good match

The match function returns ``dict[NamedFace, occ_face]`` for every
NamedFace that found a confident winner. The criteria:

  - kind compatible (score finite)
  - absolute winning score ≤ ABS_THRESHOLD (~10.0 — not "best-of-bad")
  - gap to runner-up ≥ GAP_THRESHOLD (~0.5 — discriminates from
    alternatives)

A face is awarded to at most one NamedFace: where several clear the
bar on the same face, the closest keeps it. The exception is a
standards-helper **role** (``alongside: True`` on the prediction):
that name sits on the same surface as its geometric counterpart on
purpose, so the two share the face rather than competing for it.
``.lateral`` vs ``.lateral_N`` is still exclusive — neither is a role.

One *surface* can arrive as several OCC faces — a keyway cuts a bore
and OCC hands back the cylinder in two pieces, whose attributes are
identical to the last digit. Passing ``groups`` (from
``occ_attrs.seam_split_groups``) scores such a set once, as the one
surface it is, instead of offering the name two alternatives it has no
way to choose between. ``assign_matches_multi`` then returns every
face of the winning surface; ``assign_matches`` returns the largest,
so callers that want a single face are unaffected.

A circular extrude cap can split the same way without a shared
generatrix: a host that cuts through the disc (the starfighter hinge
boss through the wing panel) leaves two coplanar remnants whose
bboxes miss the predicted centre, so they score identically and the
gap gate refuses both. That is still one cap. ``_with_plane_cap_remnants``
unions those pieces for that prediction — only when the name carries
``outer_radius``, each piece fits inside the predicted circle, the
anchor sits in the gap, and the union bbox owns the anchor. Polygon
caps and same-side fused undersides (volute ``InletEye`` /
``ScrollBody``) do not qualify here. InletEye's start cap is
REMOVED when a later circular cut swallows it; ScrollBody shares
FrontRing's fused underside via ``same_side_partner``.

A line-chain sweep is the other 1-name-N-faces case that is
*not* one surface: ``.lateral`` is several cylinders (constant
section) or cones (taper, radius interpolated by path length)
on different axes. ``_with_chain_laterals`` unions those for a
prediction that carries ``chain_segments``. It does not fire for
a plane and never emits one — the plane-phantom gate
(``e_kind == 'plane' and a_kind != 'plane'``) is unchanged.

A taper along a single arc is one canal (linear-radius pipe,
not a torus). OCC often leaves that BSpline as ``other``.
Wave 162 may report the same leftover as ``bspline_surface``;
Wave 163 leftover identity reports ``canal``.
``_with_canal_laterals`` unions the ``other`` / ``canal`` /
``bspline_surface``
pieces whose bbox sits on that pipe so a seam split does not
gap-0 the name. It does not fire for a plane and never emits
one.

A circular-section pipe along a non-circular spine is one
pipe (linear-radius, not a canal and not a torus). OCC
often leaves that BSpline as ``other``. Wave 162 may
report the same leftover as ``bspline_surface``; Wave 164
leftover identity reports ``pipe``. ``_with_pipe_laterals``
unions the ``other`` / ``pipe`` / ``bspline_surface``
pieces whose bbox sits on that pipe so a seam split does
not gap-0 the name. It does not fire for a plane and never
emits one.

A ThruSections loft of elliptical sections is one loft
(not a pipe, not a canal, not a dish). OCC often leaves
that BSpline as ``other``. Wave 162 may report the same
leftover as ``bspline_surface``; Wave 165 leftover
identity reports ``loft``. ``_with_loft_laterals`` unions
the ``other`` / ``loft`` / ``bspline_surface`` pieces
whose bbox sits on that loft so a seam split does not
gap-0 the name. It does not fire for a plane and never
emits one.

A shell ``.inner`` is the other 1-name-N-faces case that is
*not* one surface: the cavity is several offset host faces
(open_box's five inner planes; a closed hollow's wall plus
caps). ``_with_shell_inners`` unions those for a prediction
that carries ``shell_inner_segments``. Planes are allowed —
they are the cavity. A pipe (one inner cylinder) needs no
list and does not take this path.

A boolean can also leave one predicted face as several OCC
faces on the *same* infinite surface, without a shared
generatrix: two coaxial bands of a pin after a host swallows
the middle, or a pad top split at a boss footprint. Each
piece scores the same (extent capped, or the predicted point
lands in every AABB) and the gap gate refuses both.
``_with_extent_split_pieces`` unions those pieces — only when
each piece sits on the predicted surface *and* lies inside
the predicted extent (cylinder) or ``region_polygon`` (plane,
same outward normal, not inside a tighter ACTIVE peer).
Without a polygon the plane path fails closed. Circular caps
stay on ``_with_plane_cap_remnants``. A disjoint coplanar
face, or a coaxial cylinder of a different radius or outside
the predicted extent, cannot join. That containment is #2819
item 1. Overlapping claims are one contest: any shared face,
ACTIVE over INTERIOR/REMOVED.

When an ACTIVE name and an INTERIOR or REMOVED name claim the
same surface, the ACTIVE name keeps it. A retired name that
scores the face it was welded into is a leak, not a share.

NamedFaces that fail these criteria are simply omitted from the
result. The caller (``_build_face_index``) then skips them; the SVG
backend's graceful-degradation surfaces them at render time.
"""

from __future__ import annotations

import contextvars
import math
from typing import TYPE_CHECKING

from kenforma.drawing.autodim._catalog import (
    AXIS_PARALLEL_DOT,
    RADIUS_TOLERANCE_MM,
)

if TYPE_CHECKING:
    from kenforma.export._step.history import FaceLineageMap
    from kenforma.geometry.face import NamedFace


# Score thresholds. Calibrated from the V1 spike on shipped parts:
#   - bracket's 4 hole walls and 2 caps score 0-10 with gaps >10
#   - through-cut bottoms score 20+ ("best-of-bad")
#   - ambiguous cases (.lateral wanting any plane) score 0.0 with gap 0.0
#
# ABS_THRESHOLD rejects "best-of-bad" matches. GAP_THRESHOLD rejects
# ambiguous matches that could go either way.
ABS_THRESHOLD = 10.0
GAP_THRESHOLD = 0.5

#: Grouping is stricter than the catalog's feature-identity angle.
#: ``AXIS_PARALLEL_DOT`` (0.99999) is ~0.26°, which would still treat
#: a 0.25° tilt as the same axis. Grouping requires ~0.08° so a
#: band that is only *almost* coaxial cannot join.
GROUPING_AXIS_DOT = 0.999999

#: Ceiling on the cylinder axial-extent term, in mm of score.
#:
#: A predicted extent is the length of the *tool* — the prism, or the
#: cut's depth — and the face that survives the booleans is often
#: shorter (trimmed by the host) or longer (an over-piercing cut). So
#: extent is a tiebreaker, never a veto: capping it above
#: ``GAP_THRESHOLD`` leaves it able to separate two coaxial cylinders
#: of equal radius, while keeping it far below ``ABS_THRESHOLD`` so a
#: match that is right on every other axis can't be rejected for it.
#: Uncapped, this term cost turbine_vane all 18 correctly-matched
#: cooling-hole walls, whose cut depth overshoots the disk.
EXTENT_TIEBREAK_CAP = 1.0

#: Slack added to an OCC face's bounding box before asking whether a
#: predicted point lies on that face. OCC's ``Bnd_Box`` is a loose fit
#: by construction, and legitimate anchor points sit exactly on a
#: face's rim, so the box is inflated before the distance is measured.
BBOX_PAD_MM = 0.5

#: Ceiling on the segment-placement terms, in mm of score.
#:
#: ``outer_radius`` and ``axial_center`` say which segment of a revolved
#: profile a prediction describes — the discriminator for a profile that
#: revisits a radius or a station, where every other term scores an
#: identical 0.0 and the ambiguity gate rightly refuses to guess.
#:
#: Capped for the same reason ``extent`` is, and at the same value: a
#: boolean can trim a segment, leaving the face narrower or shorter than
#: the profile said, and a correct match must not be vetoed for it. The
#: cap sits above ``GAP_THRESHOLD``, so a wrong candidate that saturates
#: still loses by a clear margin, and far below ``ABS_THRESHOLD``, so it
#: can never reject a match that is right on every other axis. Unlike
#: ``extent`` these are not tool lengths — see ``_frustum_lateral`` —
#: but they are trimmed by the same booleans, so they get the same
#: treatment.
SEGMENT_PLACEMENT_CAP = 1.0

#: Millimetres of score per radian of half-angle disagreement between two
#: cones. A cone is pinned mostly by its apex and axis; the half-angle is
#: a corroborating term, and this weight keeps a hundredth of a radian
#: (about half a degree, well past any numerical noise) worth a full
#: millimetre — enough to break a tie, not enough to swamp position.
CONE_ANGLE_WEIGHT = 100.0

# Per-``assign_matches_multi`` caches. Grouping asks the same questions
# once per name (tighter peers, shared OCC edges, projected polygons).
# On castle_dice_tower that is ~900 names against ~1300 faces; without
# a match-local memo the same ``expected_attrs`` walk and TopExp
# exploration run again for every name that forms a group. A
# ``ContextVar`` keeps concurrent binds (drawing worker vs GUI
# ``NamedFace._matched_occ_faces``) from sharing memos. Nested calls
# ``set`` a fresh dict and ``reset`` the token so the outer match
# still sees only its own faces.
_match_caches: contextvars.ContextVar[dict | None] = contextvars.ContextVar(
    'kenforma_match_caches', default=None)


def _push_match_caches():
    return _match_caches.set({
        'edges': {},
        'peers': {},
        'expected': {},
        'poly2': {},
    })


def _pop_match_caches(token) -> None:
    _match_caches.reset(token)


def _match_cache() -> dict | None:
    return _match_caches.get()


#: Candidate prune for ``assign_matches_multi``. Default on: skip
#: kind-incompatible faces and any face whose cheap lower bound
#: already exceeds ``abs + gap`` before ``score_match``. Off is
#: only for the before/after pin — the scores that survive must
#: match the unpruned assignment (#3264).
_prune_candidates: contextvars.ContextVar[bool] = contextvars.ContextVar(
    'kenforma_match_prune', default=True)


def match_candidate_prune(enabled: bool):
    """Context manager: temporarily set candidate pruning.

    Tests use ``False`` to pin that winners, groups, and edge
    keys match the unpruned walk. Product code leaves the
    default on.
    """

    class _Prune:
        def __enter__(self):
            self._token = _prune_candidates.set(bool(enabled))
            return self

        def __exit__(self, *exc):
            _prune_candidates.reset(self._token)

    return _Prune()


#: ``score_match`` kind gate, inverted for the candidate index.
#: A missing expected kind (``other``, a future leftover) is
#: scored against every actual kind — the same as the scorer,
#: which only hard-rejects the pairs listed here.
_REVOLUTION_SURFACE_KINDS = frozenset({
    'cylinder', 'cone', 'sphere', 'torus', 'revolved_ellipse',
    'revolved_hyperbola', 'revolved_parabola', 'revolved_bezier',
    'revolved_bspline', 'other',
})
_COMPATIBLE_KINDS = {
    'plane': frozenset({'plane'}),
    'cylinder': frozenset({'cylinder'}),
    'cone': frozenset({'cone'}),
    'sphere': frozenset({'sphere'}),
    'torus': frozenset({'torus'}),
    'extruded_ellipse': frozenset({'extruded_ellipse'}),
    'revolved_ellipse': frozenset({'revolved_ellipse'}),
    'extruded_hyperbola': frozenset({'extruded_hyperbola'}),
    'revolved_hyperbola': frozenset({'revolved_hyperbola'}),
    'extruded_parabola': frozenset({'extruded_parabola'}),
    'revolved_parabola': frozenset({'revolved_parabola'}),
    'extruded_bezier': frozenset({'extruded_bezier'}),
    'revolved_bezier': frozenset({'revolved_bezier'}),
    'extruded_bspline': frozenset({'extruded_bspline'}),
    'revolved_bspline': frozenset({'revolved_bspline'}),
    'bezier_surface': frozenset({'bezier_surface'}),
    'bspline_surface': frozenset({'bspline_surface'}),
    'revolution_surface': _REVOLUTION_SURFACE_KINDS,
    'canal': frozenset({'canal', 'other', 'bspline_surface'}),
    'pipe': frozenset({'pipe', 'other', 'bspline_surface'}),
    'loft': frozenset({'loft', 'other', 'bspline_surface'}),
    'hyperboloid': frozenset({'hyperboloid', 'other'}),
    'paraboloid': frozenset({'paraboloid', 'other'}),
    'ellipsoid': frozenset({'ellipsoid', 'other'}),
    'hyperbolic_paraboloid': frozenset({'hyperbolic_paraboloid', 'other'}),
    'elliptic_paraboloid': frozenset({'elliptic_paraboloid', 'other'}),
    'elliptic_cone': frozenset({'elliptic_cone', 'other'}),
    'elliptic_cylinder': frozenset({'elliptic_cylinder', 'other'}),
    'hyperbolic_cylinder': frozenset({'hyperbolic_cylinder', 'other'}),
    'parabolic_cylinder': frozenset({'parabolic_cylinder', 'other'}),
    'hyperbolic_cone': frozenset({'hyperbolic_cone', 'other'}),
    'parabolic_cone': frozenset({'parabolic_cone', 'other'}),
}


def _actual_kind_is_compatible(e_kind, a_kind) -> bool:
    """True when ``score_match`` would not kind-reject this pair."""
    if e_kind in (None, 'unknown', 'nonexistent'):
        return False
    accepted = _COMPATIBLE_KINDS.get(e_kind)
    if accepted is None:
        return True
    return a_kind in accepted


def _build_candidate_index(candidates: list) -> dict | None:
    """Pre-index ``candidates`` by kind + NumPy plane AABB table for O(1) lookup."""
    if len(candidates) <= 8:
        return None
    import numpy as np

    by_kind: dict = {}
    plane_accepted = _COMPATIBLE_KINDS.get('plane') or frozenset(('plane',))
    plane_with_bb: list = []
    plane_no_bb: list = []
    plane_bbs: list = []
    for item in candidates:
        attrs = item[1]
        k = attrs.get('kind')
        bucket = by_kind.get(k)
        if bucket is None:
            by_kind[k] = [item]
        else:
            bucket.append(item)
        if k in plane_accepted:
            bb = attrs.get('bbox')
            if bb is not None and len(bb) == 6:
                plane_with_bb.append(item)
                plane_bbs.append(bb)
            else:
                plane_no_bb.append(item)
    bb_arr = np.asarray(plane_bbs, dtype=np.float64) if plane_bbs else None
    return {
        'base_len': len(candidates),
        'by_kind': by_kind,
        'plane_with_bb': plane_with_bb,
        'plane_no_bb': plane_no_bb,
        'plane_bb_arr': bb_arr,
    }


def _finite_scores(expected: dict, candidates: list, *,
                   span_term: bool | None, limit: float,
                   _index: dict | None = None) -> list:
    """``(score, faces, attrs)`` for candidates that can still bind.

    Kind-indexes and a cheap bbox / radius lower bound run
    *before* ``score_match``. A fuller same-kind lower bound on
    every face was slower than the scorer on castle (956k
    calls, #3264 profile). The cheap checks are the same terms
    the scorer uses, just not the rest of the function.
    """
    prune = _prune_candidates.get()
    e_kind = expected.get('kind')
    accepted = _COMPATIBLE_KINDS.get(e_kind) if prune else None
    e_point = expected.get('point') if e_kind == 'plane' else None
    e_radius = expected.get('radius') if e_kind == 'cylinder' else None

    if prune and _index is not None:
        base_len = _index['base_len']
        extras = candidates[base_len:] if len(candidates) > base_len else ()
        if e_point is not None:
            import numpy as np

            out = []
            px, py, pz = e_point[0], e_point[1], e_point[2]
            pad = BBOX_PAD_MM
            lim_pad = limit + pad
            lim_sq = limit * limit
            bb_arr = _index['plane_bb_arr']
            if bb_arr is not None:
                mask = (
                    (px >= bb_arr[:, 0] - lim_pad) & (px <= bb_arr[:, 3] + lim_pad)
                    & (py >= bb_arr[:, 1] - lim_pad) & (py <= bb_arr[:, 4] + lim_pad)
                    & (pz >= bb_arr[:, 2] - lim_pad) & (pz <= bb_arr[:, 5] + lim_pad)
                )
                plane_with_bb = _index['plane_with_bb']
                for idx in np.flatnonzero(mask):
                    faces, attrs = plane_with_bb[idx]
                    bb = attrs['bbox']
                    lo_x, hi_x = bb[0] - pad, bb[3] + pad
                    dx = (lo_x - px) if px < lo_x else ((px - hi_x) if px > hi_x else 0.0)
                    lo_y, hi_y = bb[1] - pad, bb[4] + pad
                    dy = (lo_y - py) if py < lo_y else ((py - hi_y) if py > hi_y else 0.0)
                    lo_z, hi_z = bb[2] - pad, bb[5] + pad
                    dz = (lo_z - pz) if pz < lo_z else ((pz - hi_z) if pz > hi_z else 0.0)
                    if dx * dx + dy * dy + dz * dz > lim_sq:
                        continue
                    s = score_match(expected, attrs, span_term=span_term)
                    if s != float('inf'):
                        out.append((s, faces, attrs))
            for faces, attrs in _index['plane_no_bb']:
                s = score_match(expected, attrs, span_term=span_term)
                if s != float('inf'):
                    out.append((s, faces, attrs))
            for faces, attrs in extras:
                if accepted is not None and attrs.get('kind') not in accepted:
                    continue
                if _distance_outside_bbox(e_point, attrs.get('bbox')) > limit:
                    continue
                s = score_match(expected, attrs, span_term=span_term)
                if s != float('inf'):
                    out.append((s, faces, attrs))
            return out
        if accepted is not None:
            by_kind = _index['by_kind']
            pool = []
            for k in accepted:
                bucket = by_kind.get(k)
                if bucket:
                    pool.extend(bucket)
            for item in extras:
                if item[1].get('kind') in accepted:
                    pool.append(item)
            candidates = pool
    elif prune and accepted is not None and len(candidates) > 8:
        pool = []
        for item in candidates:
            if item[1].get('kind') in accepted:
                pool.append(item)
        candidates = pool
    out = []
    if prune and e_point is not None:
        px, py, pz = e_point[0], e_point[1], e_point[2]
        pad = BBOX_PAD_MM
        lim_pad = limit + pad
        lim_sq = limit * limit
        for faces, attrs in candidates:
            bb = attrs.get('bbox')
            if bb is not None and len(bb) == 6:
                if (
                    px < bb[0] - lim_pad or px > bb[3] + lim_pad
                    or py < bb[1] - lim_pad or py > bb[4] + lim_pad
                    or pz < bb[2] - lim_pad or pz > bb[5] + lim_pad
                ):
                    continue
                lo_x, hi_x = bb[0] - pad, bb[3] + pad
                dx = (lo_x - px) if px < lo_x else ((px - hi_x) if px > hi_x else 0.0)
                lo_y, hi_y = bb[1] - pad, bb[4] + pad
                dy = (lo_y - py) if py < lo_y else ((py - hi_y) if py > hi_y else 0.0)
                lo_z, hi_z = bb[2] - pad, bb[5] + pad
                dz = (lo_z - pz) if pz < lo_z else ((pz - hi_z) if pz > hi_z else 0.0)
                if dx * dx + dy * dy + dz * dz > lim_sq:
                    continue
            s = score_match(expected, attrs, span_term=span_term)
            if s != float('inf'):
                out.append((s, faces, attrs))
        return out
    for faces, attrs in candidates:
        if prune and e_radius is not None:
            ar = attrs.get('radius')
            if ar is not None:
                dr = abs(float(e_radius) - float(ar))
                if dr > RADIUS_TOLERANCE_MM and dr * 10.0 > limit:
                    continue
        s = score_match(expected, attrs, span_term=span_term)
        if s != float('inf'):
            out.append((s, faces, attrs))
    return out


def _bboxes_overlap(a, b) -> bool:
    """True when two 6-tuples share a point on every axis."""
    return (
        a[0] <= b[3] and b[0] <= a[3]
        and a[1] <= b[4] and b[1] <= a[4]
        and a[2] <= b[5] and b[2] <= a[5]
    )


#: Sentinel: ``_memo_get`` uses this so a cached ``None`` (no
#: region) is distinct from a miss.
_MEMO_MISS = object()


def _memo_get(table: dict, obj):
    """Value for ``obj``, or ``_MEMO_MISS`` if the id slot is stale.

    Slots store ``(obj, value)``. A hit requires ``stored is obj`` so
    a freed address that CPython reused cannot return another
    object's memo.
    """
    entry = table.get(id(obj))
    if entry is None:
        return _MEMO_MISS
    stored, value = entry
    if stored is obj:
        return value
    return _MEMO_MISS


def _memo_put(table: dict, obj, value) -> None:
    table[id(obj)] = (obj, value)


def _occ_shape_hash(shape):
    """Stable bucket key for a TopoDS shape, or ``None``.

    Used only to bucket edges before ``IsSame``. pythonocc 8 dropped
    ``HashCode``; ``hash(shape)`` is the same TShape+Location key
    (two ``IsSame`` wrappers hash equal). A miss falls back to the
    pairwise loop; a collision is still confirmed with ``IsSame``.
    """
    hasher = getattr(shape, 'HashCode', None)
    if callable(hasher):
        try:
            return int(hasher(2147483647))
        except Exception:
            pass
    try:
        return hash(shape)
    except Exception:
        return None


def score_match(expected: dict, actual: dict, *,
                span_term: bool | None = None) -> float:
    """Score how well ``actual`` (an OCC face's attrs) matches
    ``expected`` (derived from a NamedFace).

    Lower is better. ``inf`` means hard reject (kind mismatch).
    A clean match scores near 0; a far match scores in tens of mm.

    ``span_term`` defaults off for ``alongside`` same-side partners
    so ``NamedFace.occ_faces`` can still see two scores of 0 and
    group the pair. When the matcher is offered both names it
    passes ``True`` so a flush island and the pad rim separate.
    """
    e_kind = expected.get('kind')
    if e_kind in (None, 'unknown', 'nonexistent'):
        return float('inf')
    a_kind = actual.get('kind')

    # Kind compatibility
    if e_kind == 'plane' and a_kind != 'plane':
        return float('inf')
    if e_kind == 'cylinder' and a_kind != 'cylinder':
        return float('inf')
    if e_kind == 'cone' and a_kind != 'cone':
        return float('inf')
    if e_kind == 'sphere' and a_kind != 'sphere':
        return float('inf')
    if e_kind == 'torus' and a_kind != 'torus':
        return float('inf')
    if e_kind == 'extruded_ellipse' and a_kind != 'extruded_ellipse':
        return float('inf')
    if e_kind == 'revolved_ellipse' and a_kind != 'revolved_ellipse':
        return float('inf')
    if e_kind == 'extruded_hyperbola' and a_kind != 'extruded_hyperbola':
        return float('inf')
    if e_kind == 'revolved_hyperbola' and a_kind != 'revolved_hyperbola':
        return float('inf')
    if e_kind == 'extruded_parabola' and a_kind != 'extruded_parabola':
        return float('inf')
    if e_kind == 'revolved_parabola' and a_kind != 'revolved_parabola':
        return float('inf')
    if e_kind == 'extruded_bezier' and a_kind != 'extruded_bezier':
        return float('inf')
    if e_kind == 'revolved_bezier' and a_kind != 'revolved_bezier':
        return float('inf')
    if e_kind == 'extruded_bspline' and a_kind != 'extruded_bspline':
        return float('inf')
    if e_kind == 'revolved_bspline' and a_kind != 'revolved_bspline':
        return float('inf')
    if e_kind == 'bezier_surface' and a_kind != 'bezier_surface':
        return float('inf')
    if e_kind == 'bspline_surface' and a_kind != 'bspline_surface':
        return float('inf')
    if e_kind == 'revolution_surface' and a_kind not in (
        'cylinder', 'cone', 'sphere', 'torus', 'revolved_ellipse',
        'revolved_hyperbola', 'revolved_parabola', 'revolved_bezier',
        'revolved_bspline',
        'other',
    ):
        return float('inf')
    # A canal is not a torus. Equal-radius arcs already predict
    # torus; this kind is the unequal-radius case, and matching
    # a torus here would invent the surface the predictor refused.
    # Wave 162 leftover may report the pipe as bspline_surface;
    # Wave 163 leftover identity reports canal. Both still bind.
    if e_kind == 'canal' and a_kind not in (
            'canal', 'other', 'bspline_surface'):
        return float('inf')
    # A pipe is not a canal and not a torus. Circular spines
    # already predict canal / torus; this kind is the
    # non-circular-spine case. Wave 162 leftover may report
    # the pipe as bspline_surface; Wave 164 leftover
    # identity reports pipe. Both still bind.
    if e_kind == 'pipe' and a_kind not in (
            'pipe', 'other', 'bspline_surface'):
        return float('inf')
    # A loft is not a pipe and not a canal. Circular
    # sections already predict those leftovers; this
    # kind is the elliptical ThruSections case. Wave
    # 162 leftover may report the loft as
    # bspline_surface; Wave 165 leftover identity
    # reports loft. Both still bind.
    if e_kind == 'loft' and a_kind not in (
            'loft', 'other', 'bspline_surface'):
        return float('inf')
    # A hyperboloid is not a cylinder, cone, or
    # revolved-hyperbola. Parallel / intersecting
    # line-revolutions already predict those;
    # this kind is the tilted-skew leftover.
    # STEP may leave the wall as ``other``.
    if e_kind == 'hyperboloid' and a_kind not in (
            'hyperboloid', 'other'):
        return float('inf')
    # A paraboloid is not a revolved-parabola, cylinder,
    # or hyperboloid. An off-axis parabola already
    # predicts revolved_parabola; this kind is the
    # on-axis leftover. STEP may leave the wall as
    # ``other``.
    if e_kind == 'paraboloid' and a_kind not in (
            'paraboloid', 'other'):
        return float('inf')
    # An ellipsoid is not a revolved-ellipse, sphere,
    # or paraboloid. An off-axis ellipse already
    # predicts revolved_ellipse; this kind is the
    # on-axis leftover. STEP may leave the wall as
    # ``other``.
    if e_kind == 'ellipsoid' and a_kind not in (
            'ellipsoid', 'other'):
        return float('inf')
    # A hyperbolic paraboloid is not a bezier dish, a
    # plane, or a revolution leftover. A degree-2 dish
    # already predicts bezier_surface; this kind is the
    # bilinear saddle leftover. STEP may leave the wall
    # as ``other``.
    if e_kind == 'hyperbolic_paraboloid' and a_kind not in (
            'hyperbolic_paraboloid', 'other'):
        return float('inf')
    # An elliptic paraboloid is not a bezier dish, a
    # revolution paraboloid, or a bilinear saddle. A
    # generic degree-2 dish already predicts
    # bezier_surface; this kind is the Wave 171
    # leftover. STEP may leave the wall as ``other``.
    if e_kind == 'elliptic_paraboloid' and a_kind not in (
            'elliptic_paraboloid', 'other'):
        return float('inf')
    # An elliptic cone is not a circular cone, a
    # bezier dish, or an elliptic paraboloid. A
    # circular cone already predicts cone; this kind
    # is the Wave 172 leftover. STEP may leave the
    # wall as ``other``.
    if e_kind == 'elliptic_cone' and a_kind not in (
            'elliptic_cone', 'other'):
        return float('inf')
    # An elliptic cylinder is not a circular cylinder,
    # an extruded ellipse, or a concurrent-ruling
    # elliptic cone. A 3×2 parallel-ruling leftover
    # is the Wave 173 leftover. STEP may leave the
    # wall as ``other``.
    if e_kind == 'elliptic_cylinder' and a_kind not in (
            'elliptic_cylinder', 'other'):
        return float('inf')
    # A hyperbolic cylinder is not a circular cylinder,
    # an extruded hyperbola, or a flattened elliptic
    # cylinder. A 3×2 parallel-ruling leftover whose
    # mid-pole sits outside the circular case is the
    # Wave 174 leftover. STEP may leave the wall as
    # ``other``.
    if e_kind == 'hyperbolic_cylinder' and a_kind not in (
            'hyperbolic_cylinder', 'other'):
        return float('inf')
    # A parabolic cylinder is not a circular cylinder,
    # an extruded parabola, a flattened elliptic
    # cylinder, or an opened hyperbolic cylinder. A
    # 3×2 parallel-ruling leftover whose equal-radii
    # mid-pole sits off the chord bisector is the
    # Wave 175 leftover. STEP may leave the wall as
    # ``other``.
    if e_kind == 'parabolic_cylinder' and a_kind not in (
            'parabolic_cylinder', 'other'):
        return float('inf')
    # A hyperbolic cone is not a circular cone, a
    # flattened elliptic cone, or a bezier dish. A
    # circular cone already predicts cone; this kind
    # is the Wave 176 leftover. STEP may leave the
    # wall as ``other``.
    if e_kind == 'hyperbolic_cone' and a_kind not in (
            'hyperbolic_cone', 'other'):
        return float('inf')
    # A parabolic cone is not a circular cone, a
    # flattened elliptic cone, an opened hyperbolic
    # cone, or a bezier dish. A circular cone
    # already predicts cone; this kind is the Wave
    # 177 leftover. STEP may leave the wall as
    # ``other``.
    if e_kind == 'parabolic_cone' and a_kind not in (
            'parabolic_cone', 'other'):
        return float('inf')

    score = 0.0

    # Plane normal direction agreement (anti-parallel OK due to OCC
    # orientation conventions: a face's outward normal might flip
    # depending on its role in a boolean op).
    if e_kind == 'plane' and 'normal' in expected and 'normal' in actual:
        dot = sum(e * a for e, a in zip(expected['normal'], actual['normal']))
        score += 1.0 - abs(dot)

    # Plane position closeness — PERPENDICULAR distance to the plane,
    # not Euclidean distance to OCC's anchor point. Two coplanar points
    # are on the same plane regardless of where each anchor is. OCC's
    # plane.Location() returns whatever anchor OCC chose during the
    # boolean op (typically the bbox center), which can be far from
    # any expected anchor — Euclidean would falsely penalize correct
    # matches. Perpendicular distance is the geometrically meaningful
    # measure for "is this point on this plane".
    if e_kind == 'plane' and 'point' in expected and 'point' in actual:
        ep = expected['point']
        ap = actual['point']
        # Use the ACTUAL normal (OCC's reported direction) for
        # projection — if normals are anti-parallel that's accepted
        # above; |normal| is 1 either way.
        n = actual.get('normal', expected.get('normal', (0, 0, 1)))
        # Vector from actual anchor to expected point
        d = tuple(e - a for e, a in zip(ep, ap))
        # Distance along the normal (perpendicular component)
        perp_dist = abs(sum(c * ni for c, ni in zip(d, n)))
        score += perp_dist

    # Is the predicted point actually ON this face? Perpendicular
    # distance alone says "same infinite plane", which is not the same
    # question: a part's whole underside and the little disc at the
    # bottom of each blind hole are all one plane, and a face predicted
    # somewhere that isn't in the material at all is still coplanar
    # with the face it would displace. Distance to the face's bounding
    # box answers the real question, and it is what separates coplanar
    # candidates from each other.
    # Planes only. A cylinder's predicted anchor is deliberately just
    # "somewhere on the axis" — that is why its position is scored by
    # perpendicular distance — so it is not expected to land inside the
    # face's box and must not be charged for missing it.
    if e_kind == 'plane' and 'point' in expected:
        score += _distance_outside_bbox(expected['point'], actual.get('bbox'))

    # Which annulus, when several are coplanar. A revolved profile that
    # steps in and out crosses the same station repeatedly, and the
    # resulting faces agree on normal, on perpendicular distance, and on
    # the bbox test — the predicted point is on all of their boxes,
    # because they are concentric. How far the ring reaches from the
    # axis is what tells them apart, and only a prediction that knows
    # its own segment carries it.
    if e_kind == 'plane' and expected.get('outer_radius') is not None:
        actual_outer = _bbox_outer_radius(actual.get('bbox'),
                                          expected.get('normal'))
        if actual_outer is not None:
            score += min(abs(expected['outer_radius'] - actual_outer),
                         SEGMENT_PLACEMENT_CAP)

    # Polygonal caps: a flush island and the pad rim share a plane
    # and the pad's predicted point sits in both AABBs. The span
    # of the predicted polygon vs the piece's bbox is what tells
    # Pad.top from Island.top, the same way ``outer_radius``
    # tells concentric rings apart. Off for a same-side partner
    # unless the caller asked: two scores of 0 is how
    # ``occ_faces`` groups the fused pair.
    if span_term is None:
        span_term = not expected.get('alongside')
    if (span_term and e_kind == 'plane'
            and expected.get('region_polygon') is not None):
        pred_span = _predicted_span_mm(expected)
        bbox = actual.get('bbox')
        if pred_span is not None and bbox and len(bbox) == 6:
            actual_span = math.dist(bbox[:3], bbox[3:])
            score += min(abs(pred_span - actual_span), SEGMENT_PLACEMENT_CAP)

    # Cylinder-specific scoring
    if e_kind == 'cylinder':
        # Radius. Within the feature catalog's grouping tolerance the
        # two radii ARE the same feature, so contribute nothing —
        # otherwise OCC's boolean noise would eat into the runner-up
        # gap on an otherwise exact match. Outside it, weight the
        # difference heavily: a hole of the wrong size is never the
        # right face.
        if 'radius' in expected and 'radius' in actual:
            dr = abs(expected['radius'] - actual['radius'])
            if dr > RADIUS_TOLERANCE_MM:
                score += dr * 10
        # Axis direction, sense-agnostic: OCC picks whichever end of the
        # axis it likes, so an anti-parallel axis is the same axis.
        # Parallel within the catalog's angular tolerance costs nothing.
        score += _axis_disagreement(expected.get('axis'), actual.get('axis'))
        # Cylinder anchor can be anywhere along the axis (OCC's choice).
        # Measure perpendicular distance, not absolute.
        if 'point' in expected and 'point' in actual and 'axis' in expected:
            ep = expected['point']
            ap = actual['point']
            ax = expected['axis']
            d = tuple(a - e for e, a in zip(ep, ap))
            dot_along = sum(c * a for c, a in zip(d, ax))
            perp = tuple(c - dot_along * a for c, a in zip(d, ax))
            score += math.sqrt(sum(c * c for c in perp))
        # Axial extent, when the prediction carries one. This is what
        # separates two coaxial cylinders of equal radius — a flange's
        # hub and its bore stub, say. The actual extent comes from the
        # face's axis-aligned bbox, so it is only exact for an
        # axis-aligned cylinder; skip it otherwise rather than score
        # against an over-estimate.
        expected_extent = expected.get('extent')
        if expected_extent is not None:
            actual_extent = _bbox_extent_along_axis(
                actual.get('bbox'), expected.get('axis'))
            if actual_extent is not None:
                score += min(abs(expected_extent - actual_extent),
                             EXTENT_TIEBREAK_CAP)
        # *Where* along the axis, when the prediction knows. The anchor
        # above is scored perpendicularly on purpose — OCC puts a
        # cylinder's anchor wherever it likes along the axis, so its
        # axial component means nothing. A revolved segment's own
        # midpoint does mean something, and it is the only thing that
        # separates a stack of equal-radius bands: turbopump_impeller's
        # hub is nine of them, identical in radius, axis and extent.
        expected_center = expected.get('axial_center')
        if expected_center is not None:
            offset = _axial_offset(expected_center, actual.get('bbox'),
                                   expected.get('axis'))
            if offset is not None:
                score += min(offset, SEGMENT_PLACEMENT_CAP)

    # Cone-specific scoring. Until sweeps and revolves predicted real
    # geometry nothing ever asked for a cone, so a cone-vs-cone pair
    # scored a flat zero and any two cones on a part were an unbreakable
    # tie — pipe_reducer's taper and its bore, for instance.
    if e_kind == 'cone':
        score += _axis_disagreement(expected.get('axis'), actual.get('axis'))
        # Half-angle, compared by magnitude: gp_Cone signs it by whether
        # the radius grows or shrinks along the axis, and the apex
        # already carries that orientation.
        if 'half_angle' in expected and 'half_angle' in actual:
            score += abs(abs(expected['half_angle'])
                         - abs(actual['half_angle'])) * CONE_ANGLE_WEIGHT
        # Apex position. Unlike a cylinder's anchor this is a definite
        # point, so plain distance is the right measure. It is also the
        # term that separates coaxial cones of different taper: a shallow
        # cone's apex sits far off, so two tapers that look alike near
        # the part are far apart here.
        #
        # A radius-at-a-stated-point measure was tried here instead, on
        # the theory that a shallow cone's distant apex made this term
        # brittle. It measured worse — nozzle 126 of 130 against 130 of
        # 130 — because the far apex is exactly what makes neighbouring
        # segments distinguishable. The brittleness was a wrong
        # half-angle, not this term.
        if 'apex' in expected and 'apex' in actual:
            score += math.dist(expected['apex'], actual['apex'])

    # Torus-specific scoring. Kind agreement used to be the whole
    # term — two tori scored a flat zero — so a plate with two
    # equal-radius hole-rim fillets (or two equal-radius sweep
    # elbows) cleared ABS and failed the gap gate. The centre is a
    # definite point, like a cone apex; radii take the same
    # tolerance band a cylinder does.
    if e_kind == 'torus':
        score += _torus_score(expected, actual)

    # An extruded ellipse: a vane, swept from an elliptical profile.
    if e_kind == 'extruded_ellipse':
        score += _extruded_ellipse_score(expected, actual)
    if e_kind == 'extruded_hyperbola':
        score += _extruded_hyperbola_score(expected, actual)
    if e_kind == 'revolved_hyperbola':
        score += _revolved_hyperbola_score(expected, actual)
    if e_kind == 'extruded_parabola':
        score += _extruded_parabola_score(expected, actual)
    if e_kind == 'revolved_parabola':
        score += _revolved_parabola_score(expected, actual)
    if e_kind == 'extruded_bezier':
        score += _extruded_bezier_score(expected, actual)
    if e_kind == 'revolved_bezier':
        score += _revolved_bezier_score(expected, actual)
    if e_kind == 'extruded_bspline':
        score += _extruded_bspline_score(expected, actual)
    if e_kind == 'revolved_bspline':
        score += _revolved_bspline_score(expected, actual)
    if e_kind == 'bezier_surface':
        score += _bezier_surface_score(expected, actual)
    if e_kind == 'bspline_surface':
        score += _bspline_surface_score(expected, actual)

    # A canal: circular pipe of linearly interpolated radius along
    # a circular spine. OCC reports the BSpline as ``other``; when
    # both sides carry canal fields, score those instead.
    if e_kind == 'canal':
        score += _canal_score(expected, actual)

    # A pipe: circular sections of linearly interpolated
    # radius along a non-circular spine. OCC reports the
    # BSpline as ``other``; when both sides carry pipe
    # fields, score those instead.
    if e_kind == 'pipe':
        score += _pipe_score(expected, actual)
    if e_kind == 'loft':
        score += _loft_score(expected, actual)
    if e_kind == 'hyperboloid':
        score += _hyperboloid_score(expected, actual)
    if e_kind == 'paraboloid':
        score += _paraboloid_score(expected, actual)
    if e_kind == 'ellipsoid':
        score += _ellipsoid_score(expected, actual)
    if e_kind == 'hyperbolic_paraboloid':
        score += _hyperbolic_paraboloid_score(expected, actual)
    if e_kind == 'elliptic_paraboloid':
        score += _elliptic_paraboloid_score(expected, actual)
    if e_kind == 'elliptic_cone':
        score += _elliptic_cone_score(expected, actual)
    if e_kind == 'elliptic_cylinder':
        score += _elliptic_cylinder_score(expected, actual)
    if e_kind == 'hyperbolic_cylinder':
        score += _hyperbolic_cylinder_score(expected, actual)
    if e_kind == 'parabolic_cylinder':
        score += _parabolic_cylinder_score(expected, actual)
    if e_kind == 'hyperbolic_cone':
        score += _hyperbolic_cone_score(expected, actual)
    if e_kind == 'parabolic_cone':
        score += _parabolic_cone_score(expected, actual)
    if e_kind == 'other':
        score += _boolean_leftover_score(expected, actual)
        score += _other_leftover_score(expected, actual)

    # Wave 166: leftover offset is an identity field on a
    # nested Offset leftover (Offset∘Offset of a
    # five-analytic). A different offset is another
    # surface. Missing offset is the basis analytic (0).
    # Do not invent grown radii. Wave 140–150 leftovers
    # that grow the radius have no offset field.
    # Wave 179: leftover offset is also identity on
    # Offset∘Offset of an other leftover (kind stays
    # other — scored by _other_leftover_score).
    # Wave 180: leftover offset is also identity on
    # a triple-nested (exactly 3 wrap) Offset-of-other
    # leftover (kind stays other).
    # Wave 181: leftover offset is also identity on
    # a quadruple-nested (exactly 4 wrap) Offset-of-other
    # leftover (kind stays other).
    # Wave 182: leftover offset is also identity on
    # a quintuple-nested (exactly 5 wrap) Offset-of-other
    # leftover (kind stays other).
    # Wave 183: leftover offset is also identity on
    # a sextuple-nested (exactly 6 wrap) Offset-of-other
    # leftover (kind stays other).
    # Wave 184: leftover offset is also identity on
    # a septuple-nested (exactly 7 wrap) Offset-of-other
    # leftover (kind stays other).
    # Wave 185: leftover offset is also identity on
    # an octuple-nested (exactly 8 wrap) Offset-of-other
    # leftover (kind stays other).
    # Wave 186: leftover offset is also identity on
    # a nonuple-nested (≥9 wrap) Offset-of-other
    # leftover (kind stays other).
    if e_kind in ('plane', 'cylinder', 'cone', 'sphere', 'torus'):
        score += _leftover_offset_score(expected, actual)

    return score


def _leftover_offset_score(expected: dict, actual: dict) -> float:
    """Penalty when leftover offset fields disagree.

    Identity field — a different leftover offset is another
    surface (Wave 166). Do not invent grown radii.
    """
    try:
        off0 = float(expected.get('offset') or 0.0)
        off1 = float(actual.get('offset') or 0.0)
    except (TypeError, ValueError):
        return 0.0
    delta = abs(off0 - off1)
    if delta > RADIUS_TOLERANCE_MM:
        return delta * 10
    return 0.0


def _torus_score(expected: dict, actual: dict) -> float:
    """Score two tori against each other.

    Axis is sense-agnostic (OCC picks either end). Centre is a
    definite point — the torus origin — so Euclidean distance is
    the right measure, the same way a cone's apex is. Major and
    minor radii use the catalog tolerance so boolean noise does
    not eat the runner-up gap on an otherwise exact match.
    """
    score = 0.0
    score += _axis_disagreement(expected.get('axis'), actual.get('axis'))
    if 'center' in expected and 'center' in actual:
        score += math.dist(expected['center'], actual['center'])
    for key in ('major_radius', 'minor_radius'):
        if key in expected and key in actual:
            delta = abs(float(expected[key]) - float(actual[key]))
            if delta > RADIUS_TOLERANCE_MM:
                score += delta * 10
    return score


def _extruded_ellipse_score(expected: dict, actual: dict) -> float:
    """Score two extruded-ellipse laterals against each other.

    The two semi-axes pin the profile's size, the major direction its
    orientation, and the centre where it sits. Direction terms are
    sense-agnostic on both counts: OCC picks either end of the extrusion,
    and an ellipse's major axis has no preferred end either.

    Position is measured perpendicular to the extrusion, like a
    cylinder's — the centre OCC reports sits on the basis curve's plane,
    which need not be where the prediction anchors it.
    """
    score = 0.0
    for key in ('major', 'minor'):
        if key in expected and key in actual:
            delta = abs(expected[key] - actual[key])
            if delta > RADIUS_TOLERANCE_MM:
                score += delta * 10
    score += _axis_disagreement(expected.get('axis'), actual.get('axis'))
    score += _axis_disagreement(expected.get('major_dir'),
                                actual.get('major_dir'))
    if 'center' in expected and 'center' in actual and 'axis' in expected:
        axis = expected['axis']
        offset = tuple(a - e for e, a in zip(expected['center'],
                                             actual['center']))
        along = sum(c * a for c, a in zip(offset, axis))
        perp = tuple(c - along * a for c, a in zip(offset, axis))
        score += math.sqrt(sum(c * c for c in perp))
    return score


def _extruded_hyperbola_score(expected: dict, actual: dict) -> float:
    """Score two extruded-hyperbola laterals against each other.

    Same geometry terms as an extruded ellipse: the two
    semi-axes pin the profile, the major direction its
    orientation, and the centre where it sits. Direction
    terms are sense-agnostic. Position is measured
    perpendicular to the extrusion. Leftover offset is
    an identity field — a different offset is another
    surface (Wave 153).
    """
    score = 0.0
    for key in ('major', 'minor'):
        if key in expected and key in actual:
            delta = abs(expected[key] - actual[key])
            if delta > RADIUS_TOLERANCE_MM:
                score += delta * 10
    score += _axis_disagreement(expected.get('axis'), actual.get('axis'))
    score += _axis_disagreement(expected.get('major_dir'),
                                actual.get('major_dir'))
    if 'center' in expected and 'center' in actual and 'axis' in expected:
        axis = expected['axis']
        offset = tuple(a - e for e, a in zip(expected['center'],
                                             actual['center']))
        along = sum(c * a for c, a in zip(offset, axis))
        perp = tuple(c - along * a for c, a in zip(offset, axis))
        score += math.sqrt(sum(c * c for c in perp))
    try:
        off0 = float(expected.get('offset') or 0.0)
        off1 = float(actual.get('offset') or 0.0)
    except (TypeError, ValueError):
        return score
    if abs(off0 - off1) > RADIUS_TOLERANCE_MM:
        score += abs(off0 - off1) * 10
    return score


def _revolved_hyperbola_score(expected: dict, actual: dict) -> float:
    """Score two revolved-hyperbola laterals against each other.

    Same geometry terms as a revolved ellipse: the two
    semi-axes pin the profile, the major-direction tilt
    vs the axis, and the generating station. Direction
    terms are sense-agnostic. Leftover offset is an
    identity field — a different offset is another
    surface (Wave 154).
    """
    score = 0.0
    for key in ('major', 'minor'):
        if key in expected and key in actual:
            delta = abs(expected[key] - actual[key])
            if delta > RADIUS_TOLERANCE_MM:
                score += delta * 10
    score += _axis_disagreement(expected.get('axis'), actual.get('axis'))
    score += _axis_disagreement(expected.get('major_dir'),
                                actual.get('major_dir'))
    if 'center' in expected and 'center' in actual:
        score += math.dist(expected['center'], actual['center'])
    try:
        off0 = float(expected.get('offset') or 0.0)
        off1 = float(actual.get('offset') or 0.0)
    except (TypeError, ValueError):
        return score
    if abs(off0 - off1) > RADIUS_TOLERANCE_MM:
        score += abs(off0 - off1) * 10
    return score


def _extruded_parabola_score(expected: dict, actual: dict) -> float:
    """Score two extruded-parabola laterals against each other.

    Same geometry terms as an extruded hyperbola: the
    focal length pins the profile, the major direction
    its orientation, and the centre where it sits.
    Direction terms are sense-agnostic. Position is
    measured perpendicular to the extrusion. Leftover
    offset is an identity field — a different offset
    is another surface (Wave 155).
    """
    score = 0.0
    if 'focal' in expected and 'focal' in actual:
        delta = abs(expected['focal'] - actual['focal'])
        if delta > RADIUS_TOLERANCE_MM:
            score += delta * 10
    score += _axis_disagreement(expected.get('axis'), actual.get('axis'))
    score += _axis_disagreement(expected.get('major_dir'),
                                actual.get('major_dir'))
    if 'center' in expected and 'center' in actual and 'axis' in expected:
        axis = expected['axis']
        offset = tuple(a - e for e, a in zip(expected['center'],
                                             actual['center']))
        along = sum(c * a for c, a in zip(offset, axis))
        perp = tuple(c - along * a for c, a in zip(offset, axis))
        score += math.sqrt(sum(c * c for c in perp))
    try:
        off0 = float(expected.get('offset') or 0.0)
        off1 = float(actual.get('offset') or 0.0)
    except (TypeError, ValueError):
        return score
    if abs(off0 - off1) > RADIUS_TOLERANCE_MM:
        score += abs(off0 - off1) * 10
    return score


def _revolved_parabola_score(expected: dict, actual: dict) -> float:
    """Score two revolved-parabola laterals against each other.

    Same geometry terms as a revolved hyperbola: the
    focal length pins the profile, the major-direction
    tilt vs the axis, and the generating station.
    Direction terms are sense-agnostic. Leftover offset
    is an identity field — a different offset is another
    surface (Wave 156).
    """
    score = 0.0
    if 'focal' in expected and 'focal' in actual:
        delta = abs(expected['focal'] - actual['focal'])
        if delta > RADIUS_TOLERANCE_MM:
            score += delta * 10
    score += _axis_disagreement(expected.get('axis'), actual.get('axis'))
    score += _axis_disagreement(expected.get('major_dir'),
                                actual.get('major_dir'))
    if 'center' in expected and 'center' in actual:
        score += math.dist(expected['center'], actual['center'])
    try:
        off0 = float(expected.get('offset') or 0.0)
        off1 = float(actual.get('offset') or 0.0)
    except (TypeError, ValueError):
        return score
    if abs(off0 - off1) > RADIUS_TOLERANCE_MM:
        score += abs(off0 - off1) * 10
    return score


def _extruded_bezier_score(expected: dict, actual: dict) -> float:
    """Score two extruded-bezier laterals against each other.

    Poles pin the profile, the major direction its
    orientation, and the first pole where it sits.
    Direction terms are sense-agnostic. Position is
    measured perpendicular to the extrusion. Leftover
    offset is an identity field — a different offset
    is another surface (Wave 157). Do not invent
    grown poles.
    """
    score = 0.0
    score += _axis_disagreement(expected.get('axis'), actual.get('axis'))
    score += _axis_disagreement(expected.get('major_dir'),
                                actual.get('major_dir'))
    try:
        deg0 = int(expected.get('degree'))
        deg1 = int(actual.get('degree'))
    except (TypeError, ValueError):
        deg0 = deg1 = None
    if deg0 is not None and deg1 is not None and deg0 != deg1:
        score += abs(deg0 - deg1) * 10
    poles0 = expected.get('poles')
    poles1 = actual.get('poles')
    if poles0 is not None and poles1 is not None:
        try:
            p0 = [tuple(float(c) for c in p) for p in poles0]
            p1 = [tuple(float(c) for c in p) for p in poles1]
        except (TypeError, ValueError):
            p0 = p1 = None
        if p0 is None or p1 is None or len(p0) != len(p1):
            score += 10.0
        elif p0:
            axis = expected.get('axis') or (0.0, 0.0, 1.0)
            trans = tuple(p0[0][i] - p1[0][i] for i in range(3))
            along = sum(trans[i] * axis[i] for i in range(3))
            for a, b in zip(p0, p1):
                delta = tuple(a[i] - (b[i] + along * axis[i]) for i in range(3))
                score += math.sqrt(sum(c * c for c in delta))
    w0, w1 = expected.get('weights'), actual.get('weights')
    if w0 is not None and w1 is not None:
        try:
            left = [float(w) for w in w0]
            right = [float(w) for w in w1]
        except (TypeError, ValueError):
            left = right = None
        if left is None or right is None or len(left) != len(right):
            score += 10.0
        else:
            score += sum(abs(a - b) for a, b in zip(left, right))
    if 'center' in expected and 'center' in actual and 'axis' in expected:
        axis = expected['axis']
        offset = tuple(a - e for e, a in zip(expected['center'],
                                             actual['center']))
        along = sum(c * a for c, a in zip(offset, axis))
        perp = tuple(c - along * a for c, a in zip(offset, axis))
        score += math.sqrt(sum(c * c for c in perp))
    try:
        off0 = float(expected.get('offset') or 0.0)
        off1 = float(actual.get('offset') or 0.0)
    except (TypeError, ValueError):
        return score
    if abs(off0 - off1) > RADIUS_TOLERANCE_MM:
        score += abs(off0 - off1) * 10
    return score


def _revolved_bezier_score(expected: dict, actual: dict) -> float:
    """Score two revolved-bezier laterals against each other.

    Poles pin the profile, the major direction its
    orientation, and the first pole where it sits.
    Direction terms are sense-agnostic. The generating
    station may rotate around the pull. Leftover offset
    is an identity field — a different offset is another
    surface (Wave 158). Do not invent grown poles.
    """
    score = 0.0
    score += _axis_disagreement(expected.get('axis'), actual.get('axis'))
    score += _axis_disagreement(expected.get('major_dir'),
                                actual.get('major_dir'))
    try:
        deg0 = int(expected.get('degree'))
        deg1 = int(actual.get('degree'))
    except (TypeError, ValueError):
        deg0 = deg1 = None
    if deg0 is not None and deg1 is not None and deg0 != deg1:
        score += abs(deg0 - deg1) * 10
    poles0 = expected.get('poles')
    poles1 = actual.get('poles')
    if poles0 is not None and poles1 is not None:
        try:
            p0 = [tuple(float(c) for c in p) for p in poles0]
            p1 = [tuple(float(c) for c in p) for p in poles1]
        except (TypeError, ValueError):
            p0 = p1 = None
        if p0 is None or p1 is None or len(p0) != len(p1):
            score += 10.0
        elif p0:
            axis = expected.get('axis') or (0.0, 0.0, 1.0)
            origin = expected.get('axis_point') or expected.get('center')
            if origin is None:
                origin = (0.0, 0.0, 0.0)
            for a, b in zip(p0, p1):
                off0 = tuple(a[i] - origin[i] for i in range(3))
                off1 = tuple(b[i] - origin[i] for i in range(3))
                along0 = sum(off0[i] * axis[i] for i in range(3))
                along1 = sum(off1[i] * axis[i] for i in range(3))
                score += abs(along0 - along1)
                rad0 = math.sqrt(sum(
                    (off0[i] - along0 * axis[i]) ** 2 for i in range(3)))
                rad1 = math.sqrt(sum(
                    (off1[i] - along1 * axis[i]) ** 2 for i in range(3)))
                score += abs(rad0 - rad1)
    w0, w1 = expected.get('weights'), actual.get('weights')
    if w0 is not None and w1 is not None:
        try:
            left = [float(w) for w in w0]
            right = [float(w) for w in w1]
        except (TypeError, ValueError):
            left = right = None
        if left is None or right is None or len(left) != len(right):
            score += 10.0
        else:
            score += sum(abs(a - b) for a, b in zip(left, right))
    if 'center' in expected and 'center' in actual:
        score += math.dist(expected['center'], actual['center'])
    try:
        off0 = float(expected.get('offset') or 0.0)
        off1 = float(actual.get('offset') or 0.0)
    except (TypeError, ValueError):
        return score
    if abs(off0 - off1) > RADIUS_TOLERANCE_MM:
        score += abs(off0 - off1) * 10
    return score


def _extruded_bspline_score(expected: dict, actual: dict) -> float:
    """Score two extruded-bspline laterals against each other.

    Poles and knots pin the profile, the major direction
    its orientation, and the first pole where it sits.
    Direction terms are sense-agnostic. Position is
    measured perpendicular to the extrusion. Leftover
    offset is an identity field — a different offset
    is another surface (Wave 159). Do not invent
    grown poles / knots. A single-span BSpline is
    the Wave 157 bezier leftover.
    """
    score = 0.0
    score += _axis_disagreement(expected.get('axis'), actual.get('axis'))
    score += _axis_disagreement(expected.get('major_dir'),
                                actual.get('major_dir'))
    try:
        deg0 = int(expected.get('degree'))
        deg1 = int(actual.get('degree'))
    except (TypeError, ValueError):
        deg0 = deg1 = None
    if deg0 is not None and deg1 is not None and deg0 != deg1:
        score += abs(deg0 - deg1) * 10
    poles0 = expected.get('poles')
    poles1 = actual.get('poles')
    if poles0 is not None and poles1 is not None:
        try:
            p0 = [tuple(float(c) for c in p) for p in poles0]
            p1 = [tuple(float(c) for c in p) for p in poles1]
        except (TypeError, ValueError):
            p0 = p1 = None
        if p0 is None or p1 is None or len(p0) != len(p1):
            score += 10.0
        elif p0:
            axis = expected.get('axis') or (0.0, 0.0, 1.0)
            trans = tuple(p0[0][i] - p1[0][i] for i in range(3))
            along = sum(trans[i] * axis[i] for i in range(3))
            for a, b in zip(p0, p1):
                delta = tuple(a[i] - (b[i] + along * axis[i]) for i in range(3))
                score += math.sqrt(sum(c * c for c in delta))
    w0, w1 = expected.get('weights'), actual.get('weights')
    if w0 is not None and w1 is not None:
        try:
            left = [float(w) for w in w0]
            right = [float(w) for w in w1]
        except (TypeError, ValueError):
            left = right = None
        if left is None or right is None or len(left) != len(right):
            score += 10.0
        else:
            score += sum(abs(a - b) for a, b in zip(left, right))
    k0, k1 = expected.get('knots'), actual.get('knots')
    if k0 is not None and k1 is not None:
        try:
            left = [float(k) for k in k0]
            right = [float(k) for k in k1]
        except (TypeError, ValueError):
            left = right = None
        if left is None or right is None or len(left) != len(right):
            score += 10.0
        else:
            score += sum(abs(a - b) for a, b in zip(left, right))
    m0, m1 = expected.get('multiplicities'), actual.get('multiplicities')
    if m0 is not None and m1 is not None:
        try:
            left = [int(m) for m in m0]
            right = [int(m) for m in m1]
        except (TypeError, ValueError):
            left = right = None
        if left is None or right is None or len(left) != len(right):
            score += 10.0
        else:
            score += sum(abs(a - b) for a, b in zip(left, right))
    if 'center' in expected and 'center' in actual and 'axis' in expected:
        axis = expected['axis']
        offset = tuple(a - e for e, a in zip(expected['center'],
                                             actual['center']))
        along = sum(c * a for c, a in zip(offset, axis))
        perp = tuple(c - along * a for c, a in zip(offset, axis))
        score += math.sqrt(sum(c * c for c in perp))
    try:
        off0 = float(expected.get('offset') or 0.0)
        off1 = float(actual.get('offset') or 0.0)
    except (TypeError, ValueError):
        return score
    if abs(off0 - off1) > RADIUS_TOLERANCE_MM:
        score += abs(off0 - off1) * 10
    return score


def _revolved_bspline_score(expected: dict, actual: dict) -> float:
    """Score two revolved-bspline laterals against each other.

    Poles and knots pin the profile, the major direction
    its orientation, and the first pole where it sits.
    Direction terms are sense-agnostic. The generating
    station may rotate around the pull. Leftover offset
    is an identity field — a different offset is another
    surface (Wave 160). Do not invent grown poles /
    knots. A single-span BSpline is the Wave 157 / 158
    bezier leftover.
    """
    score = 0.0
    score += _axis_disagreement(expected.get('axis'), actual.get('axis'))
    score += _axis_disagreement(expected.get('major_dir'),
                                actual.get('major_dir'))
    try:
        deg0 = int(expected.get('degree'))
        deg1 = int(actual.get('degree'))
    except (TypeError, ValueError):
        deg0 = deg1 = None
    if deg0 is not None and deg1 is not None and deg0 != deg1:
        score += abs(deg0 - deg1) * 10
    poles0 = expected.get('poles')
    poles1 = actual.get('poles')
    if poles0 is not None and poles1 is not None:
        try:
            p0 = [tuple(float(c) for c in p) for p in poles0]
            p1 = [tuple(float(c) for c in p) for p in poles1]
        except (TypeError, ValueError):
            p0 = p1 = None
        if p0 is None or p1 is None or len(p0) != len(p1):
            score += 10.0
        elif p0:
            axis = expected.get('axis') or (0.0, 0.0, 1.0)
            origin = expected.get('axis_point') or expected.get('center')
            if origin is None:
                origin = (0.0, 0.0, 0.0)
            for a, b in zip(p0, p1):
                off0 = tuple(a[i] - origin[i] for i in range(3))
                off1 = tuple(b[i] - origin[i] for i in range(3))
                along0 = sum(off0[i] * axis[i] for i in range(3))
                along1 = sum(off1[i] * axis[i] for i in range(3))
                score += abs(along0 - along1)
                rad0 = math.sqrt(sum(
                    (off0[i] - along0 * axis[i]) ** 2 for i in range(3)))
                rad1 = math.sqrt(sum(
                    (off1[i] - along1 * axis[i]) ** 2 for i in range(3)))
                score += abs(rad0 - rad1)
    w0, w1 = expected.get('weights'), actual.get('weights')
    if w0 is not None and w1 is not None:
        try:
            left = [float(w) for w in w0]
            right = [float(w) for w in w1]
        except (TypeError, ValueError):
            left = right = None
        if left is None or right is None or len(left) != len(right):
            score += 10.0
        else:
            score += sum(abs(a - b) for a, b in zip(left, right))
    k0, k1 = expected.get('knots'), actual.get('knots')
    if k0 is not None and k1 is not None:
        try:
            left = [float(k) for k in k0]
            right = [float(k) for k in k1]
        except (TypeError, ValueError):
            left = right = None
        if left is None or right is None or len(left) != len(right):
            score += 10.0
        else:
            score += sum(abs(a - b) for a, b in zip(left, right))
    m0, m1 = expected.get('multiplicities'), actual.get('multiplicities')
    if m0 is not None and m1 is not None:
        try:
            left = [int(m) for m in m0]
            right = [int(m) for m in m1]
        except (TypeError, ValueError):
            left = right = None
        if left is None or right is None or len(left) != len(right):
            score += 10.0
        else:
            score += sum(abs(a - b) for a, b in zip(left, right))
    if 'center' in expected and 'center' in actual:
        score += math.dist(expected['center'], actual['center'])
    try:
        off0 = float(expected.get('offset') or 0.0)
        off1 = float(actual.get('offset') or 0.0)
    except (TypeError, ValueError):
        return score
    if abs(off0 - off1) > RADIUS_TOLERANCE_MM:
        score += abs(off0 - off1) * 10
    return score


def _bezier_surface_score(expected: dict, actual: dict) -> float:
    """Score two BezierSurface leftovers against each other.

    Poles pin the patch, the major direction its
    orientation, and the first pole where it sits.
    Direction terms are sense-agnostic. Leftover offset
    is an identity field — a different offset is another
    surface (Wave 161). Do not invent grown poles. A
    single-span BSplineSurface of the same poles is this
    leftover. A planar patch is the Wave 149 leftover.
    """
    score = 0.0
    score += _axis_disagreement(expected.get('major_dir'),
                                actual.get('major_dir'))
    try:
        du0 = int(expected.get('u_degree'))
        du1 = int(actual.get('u_degree'))
        dv0 = int(expected.get('v_degree'))
        dv1 = int(actual.get('v_degree'))
    except (TypeError, ValueError):
        du0 = du1 = dv0 = dv1 = None
    if None not in (du0, du1, dv0, dv1):
        if du0 != du1:
            score += abs(du0 - du1) * 10
        if dv0 != dv1:
            score += abs(dv0 - dv1) * 10
    poles0 = expected.get('poles')
    poles1 = actual.get('poles')
    if poles0 is not None and poles1 is not None:
        try:
            p0 = [tuple(float(c) for c in pt) for row in poles0 for pt in row]
            p1 = [tuple(float(c) for c in pt) for row in poles1 for pt in row]
        except (TypeError, ValueError):
            p0 = p1 = None
        if p0 is None or p1 is None or len(p0) != len(p1):
            score += 10.0
        else:
            for a, b in zip(p0, p1):
                score += math.dist(a, b)
    w0, w1 = expected.get('weights'), actual.get('weights')
    if w0 is not None and w1 is not None:
        try:
            left = [float(w) for row in w0 for w in row]
            right = [float(w) for row in w1 for w in row]
        except (TypeError, ValueError):
            left = right = None
        if left is None or right is None or len(left) != len(right):
            score += 10.0
        else:
            score += sum(abs(a - b) for a, b in zip(left, right))
    if 'center' in expected and 'center' in actual:
        score += math.dist(expected['center'], actual['center'])
    try:
        off0 = float(expected.get('offset') or 0.0)
        off1 = float(actual.get('offset') or 0.0)
    except (TypeError, ValueError):
        return score
    if abs(off0 - off1) > RADIUS_TOLERANCE_MM:
        score += abs(off0 - off1) * 10
    return score


def _bspline_surface_score(expected: dict, actual: dict) -> float:
    """Score two multi-span BSplineSurface leftovers against each other.

    Poles pin the patch, the major direction its
    orientation, and the first pole where it sits.
    Knots / multiplicities pin the leftover spans.
    Direction terms are sense-agnostic. Leftover offset
    is an identity field — a different offset is another
    surface (Wave 162). Do not invent grown poles /
    knots. A single-span BSplineSurface of the same
    poles is the Wave 161 leftover. A planar patch is
    the Wave 149 leftover.
    """
    score = 0.0
    score += _axis_disagreement(expected.get('major_dir'),
                                actual.get('major_dir'))
    try:
        du0 = int(expected.get('u_degree'))
        du1 = int(actual.get('u_degree'))
        dv0 = int(expected.get('v_degree'))
        dv1 = int(actual.get('v_degree'))
    except (TypeError, ValueError):
        du0 = du1 = dv0 = dv1 = None
    if None not in (du0, du1, dv0, dv1):
        if du0 != du1:
            score += abs(du0 - du1) * 10
        if dv0 != dv1:
            score += abs(dv0 - dv1) * 10
    poles0 = expected.get('poles')
    poles1 = actual.get('poles')
    if poles0 is not None and poles1 is not None:
        try:
            p0 = [tuple(float(c) for c in pt) for row in poles0 for pt in row]
            p1 = [tuple(float(c) for c in pt) for row in poles1 for pt in row]
        except (TypeError, ValueError):
            p0 = p1 = None
        if p0 is None or p1 is None or len(p0) != len(p1):
            score += 10.0
        else:
            for a, b in zip(p0, p1):
                score += math.dist(a, b)
    w0, w1 = expected.get('weights'), actual.get('weights')
    if w0 is not None and w1 is not None:
        try:
            left = [float(w) for row in w0 for w in row]
            right = [float(w) for row in w1 for w in row]
        except (TypeError, ValueError):
            left = right = None
        if left is None or right is None or len(left) != len(right):
            score += 10.0
        else:
            score += sum(abs(a - b) for a, b in zip(left, right))
    for kname, mname in (
        ('u_knots', 'u_multiplicities'),
        ('v_knots', 'v_multiplicities'),
    ):
        k0, k1 = expected.get(kname), actual.get(kname)
        if k0 is not None and k1 is not None:
            try:
                left = [float(k) for k in k0]
                right = [float(k) for k in k1]
            except (TypeError, ValueError):
                left = right = None
            if left is None or right is None or len(left) != len(right):
                score += 10.0
            else:
                score += sum(abs(a - b) for a, b in zip(left, right))
        m0, m1 = expected.get(mname), actual.get(mname)
        if m0 is not None and m1 is not None:
            try:
                left = [int(m) for m in m0]
                right = [int(m) for m in m1]
            except (TypeError, ValueError):
                left = right = None
            if left is None or right is None or len(left) != len(right):
                score += 10.0
            else:
                score += sum(abs(a - b) for a, b in zip(left, right))
    if 'center' in expected and 'center' in actual:
        score += math.dist(expected['center'], actual['center'])
    try:
        off0 = float(expected.get('offset') or 0.0)
        off1 = float(actual.get('offset') or 0.0)
    except (TypeError, ValueError):
        return score
    if abs(off0 - off1) > RADIUS_TOLERANCE_MM:
        score += abs(off0 - off1) * 10
    return score


def _canal_score(expected: dict, actual: dict) -> float:
    """Score a canal prediction against a canal or leftover face.

    Field-to-field when both sides name a canal. Leftover
    offset is an identity field — a different offset is
    another surface (Wave 163). Do not invent grown minor
    radii. Otherwise the OCC BSpline is ``other`` or the
    Wave 162 ``bspline_surface`` leftover: compare the
    predicted pipe AABB to the face bbox. A torus never
    reaches here.
    """
    score = 0.0
    if actual.get('kind') == 'canal':
        score += _axis_disagreement(expected.get('axis'),
                                    actual.get('axis'))
        if 'center' in expected and 'center' in actual:
            score += math.dist(expected['center'], actual['center'])
        for key in ('major_radius', 'minor_start', 'minor_end'):
            if key in expected and key in actual:
                delta = abs(float(expected[key]) - float(actual[key]))
                if delta > RADIUS_TOLERANCE_MM:
                    score += delta * 10
        try:
            off0 = float(expected.get('offset') or 0.0)
            off1 = float(actual.get('offset') or 0.0)
        except (TypeError, ValueError):
            return score
        if abs(off0 - off1) > RADIUS_TOLERANCE_MM:
            score += abs(off0 - off1) * 10
        return score
    pred = _canal_aabb(expected)
    bbox = actual.get('bbox')
    if pred is None or bbox is None or len(bbox) != 6:
        return float('inf')
    return _bbox_l1(pred, bbox) / 6.0


def _unit3(vec):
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


def _cross3(a, b):
    return (
        a[1] * b[2] - a[2] * b[1],
        a[2] * b[0] - a[0] * b[2],
        a[0] * b[1] - a[1] * b[0],
    )


def _rotate_around_axis(vec, axis, angle):
    """Rodrigues rotation of ``vec`` about unit ``axis`` by ``angle``."""
    cos_t = math.cos(angle)
    sin_t = math.sin(angle)
    dot = sum(v * a for v, a in zip(vec, axis))
    cr = _cross3(axis, vec)
    return tuple(
        v * cos_t + c * sin_t + a * dot * (1.0 - cos_t)
        for v, c, a in zip(vec, cr, axis)
    )


def _canal_aabb(expected: dict, n: int = 24, pad: float = BBOX_PAD_MM):
    """World AABB of the linear-radius canal, or ``None``.

    Sample the major circle, take each station's section disc, and
    union those AABBs. ``pad`` is the same slack the on-face bbox
    test already uses. Never a plane.
    """
    center = expected.get('center')
    axis = _unit3(expected.get('axis'))
    start = expected.get('start')
    try:
        major = float(expected['major_radius'])
        r0 = float(expected['minor_start'])
        r1 = float(expected['minor_end'])
        sweep = float(expected['sweep_angle'])
    except (KeyError, TypeError, ValueError):
        return None
    if (center is None or axis is None or start is None
            or major < 0.0 or r0 < 0.0 or r1 < 0.0):
        return None
    delta = tuple(float(s) - float(c) for s, c in zip(start, center))
    along = sum(d * a for d, a in zip(delta, axis))
    radial = tuple(d - along * a for d, a in zip(delta, axis))
    radial_u = _unit3(radial)
    if radial_u is None:
        return None
    offset0 = tuple(c * major for c in radial_u)
    lo = [float('inf'), float('inf'), float('inf')]
    hi = [float('-inf'), float('-inf'), float('-inf')]
    sign = 1.0 if sweep >= 0.0 else -1.0
    for i in range(n + 1):
        t = i / n
        ang = t * sweep
        offset = _rotate_around_axis(offset0, axis, ang)
        station = tuple(float(c) + o for c, o in zip(center, offset))
        tan = _unit3(_cross3(axis, offset))
        if tan is None:
            continue
        tan = tuple(c * sign for c in tan)
        r = r0 + (r1 - r0) * t
        box = _predicted_circle_aabb(station, tan, r, pad=0.0)
        for k in range(3):
            lo[k] = min(lo[k], box[k])
            hi[k] = max(hi[k], box[k + 3])
    if any(v == float('inf') or v == float('-inf') for v in lo + hi):
        return None
    return (
        lo[0] - pad, lo[1] - pad, lo[2] - pad,
        hi[0] + pad, hi[1] + pad, hi[2] + pad,
    )


def _pipe_score(expected: dict, actual: dict) -> float:
    """Score a pipe prediction against a pipe or leftover face.

    Field-to-field when both sides name a pipe. Leftover
    offset is an identity field — a different offset is
    another surface (Wave 164). Do not invent grown minor
    radii. Otherwise the OCC BSpline is ``other`` or the
    Wave 162 ``bspline_surface`` leftover: compare the
    predicted pipe AABB to the face bbox. A canal / torus
    never reaches here.
    """
    score = 0.0
    if actual.get('kind') == 'pipe':
        if 'start' in expected and 'start' in actual:
            score += math.dist(expected['start'], actual['start'])
        if 'end' in expected and 'end' in actual:
            score += math.dist(expected['end'], actual['end'])
        score += _axis_disagreement(expected.get('start_axis'),
                                    actual.get('start_axis'))
        score += _axis_disagreement(expected.get('end_axis'),
                                    actual.get('end_axis'))
        for key in ('minor_start', 'minor_end', 'length'):
            if key in expected and key in actual:
                delta = abs(float(expected[key]) - float(actual[key]))
                if delta > RADIUS_TOLERANCE_MM:
                    score += delta * 10
        try:
            off0 = float(expected.get('offset') or 0.0)
            off1 = float(actual.get('offset') or 0.0)
        except (TypeError, ValueError):
            return score
        if abs(off0 - off1) > RADIUS_TOLERANCE_MM:
            score += abs(off0 - off1) * 10
        return score
    pred = _pipe_aabb(expected)
    bbox = actual.get('bbox')
    if pred is None or bbox is None or len(bbox) != 6:
        return float('inf')
    return _bbox_l1(pred, bbox) / 6.0


def _pipe_aabb(expected: dict, n: int = 24, pad: float = BBOX_PAD_MM):
    """World AABB of the linear-radius pipe, or ``None``.

    Sample the spine stations (or interpolate them), take
    each station's section disc, and union those AABBs.
    ``pad`` is the same slack the on-face bbox test already
    uses. Never a plane.
    """
    stations = expected.get('stations')
    start = expected.get('start')
    end = expected.get('end')
    try:
        r0 = float(expected['minor_start'])
        r1 = float(expected['minor_end'])
        span = float(expected.get('length') or 0.0)
    except (KeyError, TypeError, ValueError):
        return None
    if r0 < 0.0 or r1 < 0.0:
        return None
    stops = []
    if stations:
        try:
            stops = [tuple(float(c) for c in s) for s in stations]
        except (TypeError, ValueError):
            stops = []
    if len(stops) < 2 and start is not None and end is not None:
        try:
            p0 = tuple(float(c) for c in start)
            p1 = tuple(float(c) for c in end)
        except (TypeError, ValueError):
            return None
        stops = [p0, p1]
    if len(stops) < 2:
        return None
    if span <= 0.0:
        span = 0.0
        for i in range(1, len(stops)):
            span += math.dist(stops[i - 1], stops[i])
    if span <= 0.0:
        return None
    lo = [float('inf'), float('inf'), float('inf')]
    hi = [float('-inf'), float('-inf'), float('-inf')]
    # Dense sample along the polyline of stations.
    cum = [0.0]
    for i in range(1, len(stops)):
        cum.append(cum[-1] + math.dist(stops[i - 1], stops[i]))
    for i in range(n + 1):
        target = (i / n) * cum[-1]
        station = stops[-1]
        tan = _unit3(tuple(stops[-1][k] - stops[-2][k] for k in range(3)))
        for j in range(1, len(stops)):
            if cum[j] + 1e-12 >= target:
                seg = cum[j] - cum[j - 1]
                t = 0.0 if seg <= 1e-12 else (target - cum[j - 1]) / seg
                station = tuple(
                    stops[j - 1][k] + t * (stops[j][k] - stops[j - 1][k])
                    for k in range(3))
                tan = _unit3(tuple(
                    stops[j][k] - stops[j - 1][k] for k in range(3)))
                break
        if tan is None:
            continue
        r = r0 + (r1 - r0) * (target / cum[-1])
        box = _predicted_circle_aabb(station, tan, r, pad=0.0)
        for k in range(3):
            lo[k] = min(lo[k], box[k])
            hi[k] = max(hi[k], box[k + 3])
    if any(v == float('inf') or v == float('-inf') for v in lo + hi):
        return None
    return (
        lo[0] - pad, lo[1] - pad, lo[2] - pad,
        hi[0] + pad, hi[1] + pad, hi[2] + pad,
    )


def _hyperboloid_score(expected: dict, actual: dict) -> float:
    """Score a hyperboloid leftover against a leftover face.

    Field-to-field when both sides name a hyperboloid.
    Leftover offset is an identity field — a different
    offset is another surface (Wave 167). Do not invent
    a grown throat. Otherwise the OCC remnant is
    ``other``: compare predicted AABB to the face bbox
    when both carry one. A cylinder / cone /
    revolved-hyperbola never reaches here.
    """
    score = 0.0
    if actual.get('kind') == 'hyperboloid':
        score += _axis_disagreement(expected.get('axis'), actual.get('axis'))
        if 'point' in expected and 'point' in actual:
            score += math.dist(expected['point'], actual['point'])
        if 'radius' in expected and 'radius' in actual:
            delta = abs(float(expected['radius']) - float(actual['radius']))
            if delta > RADIUS_TOLERANCE_MM:
                score += delta * 10
        if 'slant' in expected and 'slant' in actual:
            delta = abs(abs(float(expected['slant'])) - abs(float(actual['slant'])))
            if delta > 1e-6:
                score += delta * 10
        score += _leftover_offset_score(expected, actual)
        return score
    pred = _hyperboloid_aabb(expected)
    bbox = actual.get('bbox')
    if pred is None or bbox is None or len(bbox) != 6:
        return float('inf')
    return _bbox_l1(pred, bbox) / 6.0


def _paraboloid_score(expected: dict, actual: dict) -> float:
    """Score a paraboloid leftover against a leftover face.

    Field-to-field when both sides name a paraboloid.
    Leftover offset is an identity field — a different
    offset is another surface (Wave 168). Do not invent
    a grown focal. Otherwise the OCC remnant is
    ``other``: compare predicted AABB to the face bbox
    when both carry one. A revolved-parabola /
    hyperboloid / cylinder never reaches here.
    """
    score = 0.0
    if actual.get('kind') == 'paraboloid':
        score += _axis_disagreement(expected.get('axis'), actual.get('axis'))
        if 'point' in expected and 'point' in actual:
            score += math.dist(expected['point'], actual['point'])
        if 'focal' in expected and 'focal' in actual:
            delta = abs(float(expected['focal']) - float(actual['focal']))
            if delta > RADIUS_TOLERANCE_MM:
                score += delta * 10
        score += _leftover_offset_score(expected, actual)
        return score
    pred = _paraboloid_aabb(expected)
    bbox = actual.get('bbox')
    if pred is None or bbox is None or len(bbox) != 6:
        return float('inf')
    return _bbox_l1(pred, bbox) / 6.0


def _ellipsoid_score(expected: dict, actual: dict) -> float:
    """Score an ellipsoid leftover against a leftover face.

    Field-to-field when both sides name an ellipsoid.
    Leftover offset is an identity field — a different
    offset is another surface (Wave 169). Do not invent
    grown major / minor. Otherwise the OCC remnant is
    ``other``: compare predicted AABB to the face bbox
    when both carry one. A revolved-ellipse /
    paraboloid / sphere never reaches here.
    """
    score = 0.0
    if actual.get('kind') == 'ellipsoid':
        score += _axis_disagreement(expected.get('axis'), actual.get('axis'))
        if 'center' in expected and 'center' in actual:
            score += math.dist(expected['center'], actual['center'])
        if 'major' in expected and 'major' in actual:
            delta = abs(float(expected['major']) - float(actual['major']))
            if delta > RADIUS_TOLERANCE_MM:
                score += delta * 10
        if 'minor' in expected and 'minor' in actual:
            delta = abs(float(expected['minor']) - float(actual['minor']))
            if delta > RADIUS_TOLERANCE_MM:
                score += delta * 10
        score += _leftover_offset_score(expected, actual)
        return score
    pred = _ellipsoid_aabb(expected)
    bbox = actual.get('bbox')
    if pred is None or bbox is None or len(bbox) != 6:
        return float('inf')
    return _bbox_l1(pred, bbox) / 6.0


def _hyperbolic_paraboloid_score(expected: dict, actual: dict) -> float:
    """Score a hyperbolic-paraboloid leftover against a leftover face.

    Field-to-field when both sides name a hyperbolic
    paraboloid. Leftover offset is an identity field —
    a different offset is another surface (Wave 170).
    Do not invent grown poles. Otherwise the OCC remnant
    is ``other``: compare predicted AABB to the face bbox
    when both carry one. A bezier dish / plane /
    hyperboloid never reaches here.
    """
    score = 0.0
    if actual.get('kind') == 'hyperbolic_paraboloid':
        score += _axis_disagreement(expected.get('major_dir'),
                                    actual.get('major_dir'))
        if 'center' in expected and 'center' in actual:
            score += math.dist(expected['center'], actual['center'])
        poles0 = expected.get('poles')
        poles1 = actual.get('poles')
        if poles0 is not None and poles1 is not None:
            try:
                p0 = [tuple(float(c) for c in pt)
                      for row in poles0 for pt in row]
                p1 = [tuple(float(c) for c in pt)
                      for row in poles1 for pt in row]
            except (TypeError, ValueError):
                p0 = p1 = None
            if p0 is None or p1 is None or len(p0) != len(p1):
                score += 10.0
            else:
                for a, b in zip(p0, p1):
                    score += math.dist(a, b)
        score += _leftover_offset_score(expected, actual)
        return score
    pred = _hyperbolic_paraboloid_aabb(expected)
    bbox = actual.get('bbox')
    if pred is None or bbox is None or len(bbox) != 6:
        return float('inf')
    return _bbox_l1(pred, bbox) / 6.0


def _hyperbolic_paraboloid_aabb(expected: dict, pad: float = BBOX_PAD_MM):
    """World AABB of a hyperbolic-paraboloid leftover poles, or ``None``."""
    poles = expected.get('poles')
    if poles is None:
        try:
            ctr = tuple(float(c) for c in expected['center'])
            span = float(expected.get('span') or 0.0)
        except (KeyError, TypeError, ValueError):
            return None
        if len(ctr) != 3 or span <= 0.0:
            return None
        return (
            ctr[0] - span - pad, ctr[1] - span - pad, ctr[2] - span - pad,
            ctr[0] + span + pad, ctr[1] + span + pad, ctr[2] + span + pad,
        )
    try:
        pts = [tuple(float(c) for c in pt) for row in poles for pt in row]
    except (TypeError, ValueError):
        return None
    if len(pts) < 4 or any(len(pt) != 3 for pt in pts):
        return None
    xs = [pt[0] for pt in pts]
    ys = [pt[1] for pt in pts]
    zs = [pt[2] for pt in pts]
    return (
        min(xs) - pad, min(ys) - pad, min(zs) - pad,
        max(xs) + pad, max(ys) + pad, max(zs) + pad,
    )


def _elliptic_paraboloid_score(expected: dict, actual: dict) -> float:
    """Score an elliptic-paraboloid leftover against a leftover face.

    Field-to-field when both sides name an elliptic
    paraboloid. Leftover offset is an identity field —
    a different offset is another surface (Wave 171).
    Do not invent grown poles. Otherwise the OCC remnant
    is ``other``: compare predicted AABB to the face bbox
    when both carry one. A bezier dish / saddle /
    revolution paraboloid never reaches here.
    """
    score = 0.0
    if actual.get('kind') == 'elliptic_paraboloid':
        score += _axis_disagreement(expected.get('axis'),
                                    actual.get('axis'))
        score += _axis_disagreement(expected.get('major_dir'),
                                    actual.get('major_dir'))
        if 'center' in expected and 'center' in actual:
            score += math.dist(expected['center'], actual['center'])
        poles0 = expected.get('poles')
        poles1 = actual.get('poles')
        if poles0 is not None and poles1 is not None:
            try:
                p0 = [tuple(float(c) for c in pt)
                      for row in poles0 for pt in row]
                p1 = [tuple(float(c) for c in pt)
                      for row in poles1 for pt in row]
            except (TypeError, ValueError):
                p0 = p1 = None
            if p0 is None or p1 is None or len(p0) != len(p1):
                score += 10.0
            else:
                for a, b in zip(p0, p1):
                    score += math.dist(a, b)
        score += _leftover_offset_score(expected, actual)
        return score
    pred = _elliptic_paraboloid_aabb(expected)
    bbox = actual.get('bbox')
    if pred is None or bbox is None or len(bbox) != 6:
        return float('inf')
    return _bbox_l1(pred, bbox) / 6.0


def _elliptic_paraboloid_aabb(expected: dict, pad: float = BBOX_PAD_MM):
    """World AABB of an elliptic-paraboloid leftover poles, or ``None``."""
    poles = expected.get('poles')
    if poles is None:
        try:
            ctr = tuple(float(c) for c in expected['center'])
            span = float(expected.get('span') or 0.0)
        except (KeyError, TypeError, ValueError):
            return None
        if len(ctr) != 3 or span <= 0.0:
            return None
        return (
            ctr[0] - span - pad, ctr[1] - span - pad, ctr[2] - span - pad,
            ctr[0] + span + pad, ctr[1] + span + pad, ctr[2] + span + pad,
        )
    try:
        pts = [tuple(float(c) for c in pt) for row in poles for pt in row]
    except (TypeError, ValueError):
        return None
    if len(pts) < 4 or any(len(pt) != 3 for pt in pts):
        return None
    xs = [pt[0] for pt in pts]
    ys = [pt[1] for pt in pts]
    zs = [pt[2] for pt in pts]
    return (
        min(xs) - pad, min(ys) - pad, min(zs) - pad,
        max(xs) + pad, max(ys) + pad, max(zs) + pad,
    )


def _elliptic_cone_score(expected: dict, actual: dict) -> float:
    """Score an elliptic-cone leftover against a leftover face.

    Field-to-field when both sides name an elliptic cone.
    Leftover offset is an identity field — a different
    offset is another surface (Wave 172). Do not invent
    grown poles / semi-axes. Otherwise the OCC remnant
    is ``other``: compare predicted AABB to the face bbox
    when both carry one. A circular cone / bezier dish /
    elliptic paraboloid never reaches here.
    """
    score = 0.0
    if actual.get('kind') == 'elliptic_cone':
        score += _axis_disagreement(expected.get('axis'),
                                    actual.get('axis'))
        if 'apex' in expected and 'apex' in actual:
            score += math.dist(expected['apex'], actual['apex'])
        if 'center' in expected and 'center' in actual:
            score += math.dist(expected['center'], actual['center'])
        poles0 = expected.get('poles')
        poles1 = actual.get('poles')
        if poles0 is not None and poles1 is not None:
            try:
                p0 = [tuple(float(c) for c in pt)
                      for row in poles0 for pt in row]
                p1 = [tuple(float(c) for c in pt)
                      for row in poles1 for pt in row]
            except (TypeError, ValueError):
                p0 = p1 = None
            if p0 is None or p1 is None or len(p0) != len(p1):
                score += 10.0
            else:
                for a, b in zip(p0, p1):
                    score += math.dist(a, b)
        score += _leftover_offset_score(expected, actual)
        return score
    pred = _elliptic_cone_aabb(expected)
    bbox = actual.get('bbox')
    if pred is None or bbox is None or len(bbox) != 6:
        return float('inf')
    return _bbox_l1(pred, bbox) / 6.0


def _elliptic_cone_aabb(expected: dict, pad: float = BBOX_PAD_MM):
    """World AABB of an elliptic-cone leftover poles, or ``None``."""
    poles = expected.get('poles')
    if poles is None:
        try:
            ctr = tuple(float(c) for c in expected['center'])
            span = float(expected.get('span') or 0.0)
        except (KeyError, TypeError, ValueError):
            return None
        if len(ctr) != 3 or span <= 0.0:
            return None
        return (
            ctr[0] - span - pad, ctr[1] - span - pad, ctr[2] - span - pad,
            ctr[0] + span + pad, ctr[1] + span + pad, ctr[2] + span + pad,
        )
    try:
        pts = [tuple(float(c) for c in pt) for row in poles for pt in row]
    except (TypeError, ValueError):
        return None
    if len(pts) < 4 or any(len(pt) != 3 for pt in pts):
        return None
    xs = [pt[0] for pt in pts]
    ys = [pt[1] for pt in pts]
    zs = [pt[2] for pt in pts]
    return (
        min(xs) - pad, min(ys) - pad, min(zs) - pad,
        max(xs) + pad, max(ys) + pad, max(zs) + pad,
    )


def _elliptic_cylinder_score(expected: dict, actual: dict) -> float:
    """Score an elliptic-cylinder leftover against a leftover face.

    Field-to-field when both sides name an elliptic
    cylinder. Leftover offset is an identity field —
    a different offset is another surface (Wave 173).
    Do not invent grown poles / semi-axes. Otherwise
    the OCC remnant is ``other``: compare predicted
    AABB to the face bbox when both carry one. A
    circular cylinder / extruded ellipse / elliptic
    cone never reaches here.
    """
    score = 0.0
    if actual.get('kind') == 'elliptic_cylinder':
        score += _axis_disagreement(expected.get('axis'),
                                    actual.get('axis'))
        score += _axis_disagreement(expected.get('major_dir'),
                                    actual.get('major_dir'))
        if 'center' in expected and 'center' in actual:
            score += math.dist(expected['center'], actual['center'])
        poles0 = expected.get('poles')
        poles1 = actual.get('poles')
        if poles0 is not None and poles1 is not None:
            try:
                p0 = [tuple(float(c) for c in pt)
                      for row in poles0 for pt in row]
                p1 = [tuple(float(c) for c in pt)
                      for row in poles1 for pt in row]
            except (TypeError, ValueError):
                p0 = p1 = None
            if p0 is None or p1 is None or len(p0) != len(p1):
                score += 10.0
            else:
                for a, b in zip(p0, p1):
                    score += math.dist(a, b)
        score += _leftover_offset_score(expected, actual)
        return score
    pred = _elliptic_cylinder_aabb(expected)
    bbox = actual.get('bbox')
    if pred is None or bbox is None or len(bbox) != 6:
        return float('inf')
    return _bbox_l1(pred, bbox) / 6.0


def _elliptic_cylinder_aabb(expected: dict, pad: float = BBOX_PAD_MM):
    """World AABB of an elliptic-cylinder leftover poles, or ``None``."""
    poles = expected.get('poles')
    if poles is None:
        try:
            ctr = tuple(float(c) for c in expected['center'])
            span = float(expected.get('span') or 0.0)
        except (KeyError, TypeError, ValueError):
            return None
        if len(ctr) != 3 or span <= 0.0:
            return None
        return (
            ctr[0] - span - pad, ctr[1] - span - pad, ctr[2] - span - pad,
            ctr[0] + span + pad, ctr[1] + span + pad, ctr[2] + span + pad,
        )
    try:
        pts = [tuple(float(c) for c in pt) for row in poles for pt in row]
    except (TypeError, ValueError):
        return None
    if len(pts) < 4 or any(len(pt) != 3 for pt in pts):
        return None
    xs = [pt[0] for pt in pts]
    ys = [pt[1] for pt in pts]
    zs = [pt[2] for pt in pts]
    return (
        min(xs) - pad, min(ys) - pad, min(zs) - pad,
        max(xs) + pad, max(ys) + pad, max(zs) + pad,
    )


def _hyperbolic_cylinder_score(expected: dict, actual: dict) -> float:
    """Score a hyperbolic-cylinder leftover against a leftover face.

    Field-to-field when both sides name a hyperbolic
    cylinder. Leftover offset is an identity field —
    a different offset is another surface (Wave 174).
    Do not invent grown poles / semi-axes. Otherwise
    the OCC remnant is ``other``: compare predicted
    AABB to the face bbox when both carry one. A
    circular cylinder / extruded hyperbola / elliptic
    cylinder / elliptic cone never reaches here.
    """
    score = 0.0
    if actual.get('kind') == 'hyperbolic_cylinder':
        score += _axis_disagreement(expected.get('axis'),
                                    actual.get('axis'))
        score += _axis_disagreement(expected.get('major_dir'),
                                    actual.get('major_dir'))
        if 'center' in expected and 'center' in actual:
            score += math.dist(expected['center'], actual['center'])
        poles0 = expected.get('poles')
        poles1 = actual.get('poles')
        if poles0 is not None and poles1 is not None:
            try:
                p0 = [tuple(float(c) for c in pt)
                      for row in poles0 for pt in row]
                p1 = [tuple(float(c) for c in pt)
                      for row in poles1 for pt in row]
            except (TypeError, ValueError):
                p0 = p1 = None
            if p0 is None or p1 is None or len(p0) != len(p1):
                score += 10.0
            else:
                for a, b in zip(p0, p1):
                    score += math.dist(a, b)
        score += _leftover_offset_score(expected, actual)
        return score
    pred = _hyperbolic_cylinder_aabb(expected)
    bbox = actual.get('bbox')
    if pred is None or bbox is None or len(bbox) != 6:
        return float('inf')
    return _bbox_l1(pred, bbox) / 6.0


def _hyperbolic_cylinder_aabb(expected: dict, pad: float = BBOX_PAD_MM):
    """World AABB of a hyperbolic-cylinder leftover poles, or ``None``."""
    poles = expected.get('poles')
    if poles is None:
        try:
            ctr = tuple(float(c) for c in expected['center'])
            span = float(expected.get('span') or 0.0)
        except (KeyError, TypeError, ValueError):
            return None
        if len(ctr) != 3 or span <= 0.0:
            return None
        return (
            ctr[0] - span - pad, ctr[1] - span - pad, ctr[2] - span - pad,
            ctr[0] + span + pad, ctr[1] + span + pad, ctr[2] + span + pad,
        )
    try:
        pts = [tuple(float(c) for c in pt) for row in poles for pt in row]
    except (TypeError, ValueError):
        return None
    if len(pts) < 4 or any(len(pt) != 3 for pt in pts):
        return None
    xs = [pt[0] for pt in pts]
    ys = [pt[1] for pt in pts]
    zs = [pt[2] for pt in pts]
    return (
        min(xs) - pad, min(ys) - pad, min(zs) - pad,
        max(xs) + pad, max(ys) + pad, max(zs) + pad,
    )


def _parabolic_cylinder_score(expected: dict, actual: dict) -> float:
    """Score a parabolic-cylinder leftover against a leftover face.

    Field-to-field when both sides name a parabolic
    cylinder. Leftover offset is an identity field —
    a different offset is another surface (Wave 175).
    Do not invent grown poles / semi-axes. Otherwise
    the OCC remnant is ``other``: compare predicted
    AABB to the face bbox when both carry one. A
    circular cylinder / extruded parabola / elliptic
    cylinder / hyperbolic cylinder / elliptic cone
    never reaches here.
    """
    score = 0.0
    if actual.get('kind') == 'parabolic_cylinder':
        score += _axis_disagreement(expected.get('axis'),
                                    actual.get('axis'))
        score += _axis_disagreement(expected.get('major_dir'),
                                    actual.get('major_dir'))
        if 'center' in expected and 'center' in actual:
            score += math.dist(expected['center'], actual['center'])
        poles0 = expected.get('poles')
        poles1 = actual.get('poles')
        if poles0 is not None and poles1 is not None:
            try:
                p0 = [tuple(float(c) for c in pt)
                      for row in poles0 for pt in row]
                p1 = [tuple(float(c) for c in pt)
                      for row in poles1 for pt in row]
            except (TypeError, ValueError):
                p0 = p1 = None
            if p0 is None or p1 is None or len(p0) != len(p1):
                score += 10.0
            else:
                for a, b in zip(p0, p1):
                    score += math.dist(a, b)
        score += _leftover_offset_score(expected, actual)
        return score
    pred = _parabolic_cylinder_aabb(expected)
    bbox = actual.get('bbox')
    if pred is None or bbox is None or len(bbox) != 6:
        return float('inf')
    return _bbox_l1(pred, bbox) / 6.0


def _hyperbolic_cone_score(expected: dict, actual: dict) -> float:
    """Score a hyperbolic-cone leftover against a leftover face.

    Field-to-field when both sides name a hyperbolic cone.
    Leftover offset is an identity field — a different
    offset is another surface (Wave 176). Do not invent
    grown poles / semi-axes. Otherwise the OCC remnant
    is ``other``: compare predicted AABB to the face bbox
    when both carry one. A circular cone / bezier dish /
    elliptic cone never reaches here.
    """
    score = 0.0
    if actual.get('kind') == 'hyperbolic_cone':
        score += _axis_disagreement(expected.get('axis'),
                                    actual.get('axis'))
        if 'apex' in expected and 'apex' in actual:
            score += math.dist(expected['apex'], actual['apex'])
        if 'center' in expected and 'center' in actual:
            score += math.dist(expected['center'], actual['center'])
        poles0 = expected.get('poles')
        poles1 = actual.get('poles')
        if poles0 is not None and poles1 is not None:
            try:
                p0 = [tuple(float(c) for c in pt)
                      for row in poles0 for pt in row]
                p1 = [tuple(float(c) for c in pt)
                      for row in poles1 for pt in row]
            except (TypeError, ValueError):
                p0 = p1 = None
            if p0 is None or p1 is None or len(p0) != len(p1):
                score += 10.0
            else:
                for a, b in zip(p0, p1):
                    score += math.dist(a, b)
        score += _leftover_offset_score(expected, actual)
        return score
    pred = _hyperbolic_cone_aabb(expected)
    bbox = actual.get('bbox')
    if pred is None or bbox is None or len(bbox) != 6:
        return float('inf')
    return _bbox_l1(pred, bbox) / 6.0


def _hyperbolic_cone_aabb(expected: dict, pad: float = BBOX_PAD_MM):
    """World AABB of a hyperbolic-cone leftover poles, or ``None``."""
    poles = expected.get('poles')
    if poles is None:
        try:
            ctr = tuple(float(c) for c in expected['center'])
            span = float(expected.get('span') or 0.0)
        except (KeyError, TypeError, ValueError):
            return None
        if len(ctr) != 3 or span <= 0.0:
            return None
        return (
            ctr[0] - span - pad, ctr[1] - span - pad, ctr[2] - span - pad,
            ctr[0] + span + pad, ctr[1] + span + pad, ctr[2] + span + pad,
        )
    try:
        pts = [tuple(float(c) for c in pt) for row in poles for pt in row]
    except (TypeError, ValueError):
        return None
    if len(pts) < 4 or any(len(pt) != 3 for pt in pts):
        return None
    xs = [pt[0] for pt in pts]
    ys = [pt[1] for pt in pts]
    zs = [pt[2] for pt in pts]
    return (
        min(xs) - pad, min(ys) - pad, min(zs) - pad,
        max(xs) + pad, max(ys) + pad, max(zs) + pad,
    )


def _parabolic_cone_score(expected: dict, actual: dict) -> float:
    """Score a parabolic-cone leftover against a leftover face.

    Field-to-field when both sides name a parabolic cone.
    Leftover offset is an identity field — a different
    offset is another surface (Wave 177). Do not invent
    grown poles / semi-axes. Otherwise the OCC remnant
    is ``other``: compare predicted AABB to the face bbox
    when both carry one. A circular cone / bezier dish /
    elliptic cone / hyperbolic cone never reaches here.
    """
    score = 0.0
    if actual.get('kind') == 'parabolic_cone':
        score += _axis_disagreement(expected.get('axis'),
                                    actual.get('axis'))
        if 'apex' in expected and 'apex' in actual:
            score += math.dist(expected['apex'], actual['apex'])
        if 'center' in expected and 'center' in actual:
            score += math.dist(expected['center'], actual['center'])
        poles0 = expected.get('poles')
        poles1 = actual.get('poles')
        if poles0 is not None and poles1 is not None:
            try:
                p0 = [tuple(float(c) for c in pt)
                      for row in poles0 for pt in row]
                p1 = [tuple(float(c) for c in pt)
                      for row in poles1 for pt in row]
            except (TypeError, ValueError):
                p0 = p1 = None
            if p0 is None or p1 is None or len(p0) != len(p1):
                score += 10.0
            else:
                for a, b in zip(p0, p1):
                    score += math.dist(a, b)
        score += _leftover_offset_score(expected, actual)
        return score
    pred = _parabolic_cone_aabb(expected)
    bbox = actual.get('bbox')
    if pred is None or bbox is None or len(bbox) != 6:
        return float('inf')
    return _bbox_l1(pred, bbox) / 6.0


def _boolean_leftover_score(expected: dict, actual: dict) -> float:
    """Penalty when boolean leftover operations disagree.

    Wave 209: leftover remnant identity after Union /
    Difference / Intersection. Kind stays ``other``. A
    different stamped operation is another leftover. A
    missing operation still matches leftover-other
    remnant identity. Do not invent an analytic.
    Offset-of-other stays on Wave 178–379. DualBrep /
    CADFS parked.
    """
    op0 = str(expected.get('operation') or '').strip().lower()
    op1 = str(actual.get('operation') or '').strip().lower()
    if not op0 or not op1 or op0 == op1:
        return 0.0
    return 10.0


def _other_leftover_score(expected: dict, actual: dict) -> float:
    """Score an other leftover Offset against a leftover face.

    Bbox-only. Do not invent an analytic kind. Leftover
    offset is an identity field — a different offset is
    another surface (Wave 178 / Wave 179 nested
    Offset-of-other / Wave 180 triple-nested
    Offset-of-other / Wave 181 quadruple-nested
    Offset-of-other / Wave 182 quintuple-nested
    Offset-of-other / Wave 183 sextuple-nested
    Offset-of-other / Wave 184 septuple-nested
    Offset-of-other / Wave 185 octuple-nested
    Offset-of-other / Wave 186 nonuple-nested
    Offset-of-other). Named leftovers never reach here.
    """
    score = _leftover_offset_score(expected, actual)
    if actual.get('kind') != 'other':
        return score
    eb = expected.get('bbox')
    ab = actual.get('bbox')
    if eb is None or ab is None or len(eb) != 6 or len(ab) != 6:
        return score
    return score + _bbox_l1(eb, ab) / 6.0


def _parabolic_cone_aabb(expected: dict, pad: float = BBOX_PAD_MM):
    """World AABB of a parabolic-cone leftover poles, or ``None``."""
    poles = expected.get('poles')
    if poles is None:
        try:
            ctr = tuple(float(c) for c in expected['center'])
            span = float(expected.get('span') or 0.0)
        except (KeyError, TypeError, ValueError):
            return None
        if len(ctr) != 3 or span <= 0.0:
            return None
        return (
            ctr[0] - span - pad, ctr[1] - span - pad, ctr[2] - span - pad,
            ctr[0] + span + pad, ctr[1] + span + pad, ctr[2] + span + pad,
        )
    try:
        pts = [tuple(float(c) for c in pt) for row in poles for pt in row]
    except (TypeError, ValueError):
        return None
    if len(pts) < 4 or any(len(pt) != 3 for pt in pts):
        return None
    xs = [pt[0] for pt in pts]
    ys = [pt[1] for pt in pts]
    zs = [pt[2] for pt in pts]
    return (
        min(xs) - pad, min(ys) - pad, min(zs) - pad,
        max(xs) + pad, max(ys) + pad, max(zs) + pad,
    )


def _parabolic_cylinder_aabb(expected: dict, pad: float = BBOX_PAD_MM):
    """World AABB of a parabolic-cylinder leftover poles, or ``None``."""
    poles = expected.get('poles')
    if poles is None:
        try:
            ctr = tuple(float(c) for c in expected['center'])
            span = float(expected.get('span') or 0.0)
        except (KeyError, TypeError, ValueError):
            return None
        if len(ctr) != 3 or span <= 0.0:
            return None
        return (
            ctr[0] - span - pad, ctr[1] - span - pad, ctr[2] - span - pad,
            ctr[0] + span + pad, ctr[1] + span + pad, ctr[2] + span + pad,
        )
    try:
        pts = [tuple(float(c) for c in pt) for row in poles for pt in row]
    except (TypeError, ValueError):
        return None
    if len(pts) < 4 or any(len(pt) != 3 for pt in pts):
        return None
    xs = [pt[0] for pt in pts]
    ys = [pt[1] for pt in pts]
    zs = [pt[2] for pt in pts]
    return (
        min(xs) - pad, min(ys) - pad, min(zs) - pad,
        max(xs) + pad, max(ys) + pad, max(zs) + pad,
    )


def _ellipsoid_aabb(expected: dict, pad: float = BBOX_PAD_MM):
    """World AABB of an ellipsoid leftover centre neighbourhood, or ``None``."""
    try:
        ctr = tuple(float(c) for c in expected['center'])
        r_maj = float(expected['major'])
        r_min = float(expected['minor'])
    except (KeyError, TypeError, ValueError):
        return None
    if len(ctr) != 3 or r_maj <= 0.0 or r_min <= 0.0:
        return None
    span = max(r_maj, r_min)
    return (
        ctr[0] - span - pad, ctr[1] - span - pad, ctr[2] - span - pad,
        ctr[0] + span + pad, ctr[1] + span + pad, ctr[2] + span + pad,
    )


def _paraboloid_aabb(expected: dict, pad: float = BBOX_PAD_MM):
    """World AABB of a paraboloid leftover vertex neighbourhood, or ``None``."""
    try:
        ctr = tuple(float(c) for c in expected['point'])
        foc = float(expected['focal'])
    except (KeyError, TypeError, ValueError):
        return None
    if len(ctr) != 3 or foc <= 0.0:
        return None
    return (
        ctr[0] - foc - pad, ctr[1] - foc - pad, ctr[2] - foc - pad,
        ctr[0] + foc + pad, ctr[1] + foc + pad, ctr[2] + foc + pad,
    )


def _hyperboloid_aabb(expected: dict, pad: float = BBOX_PAD_MM):
    """World AABB of a hyperboloid leftover throat, or ``None``."""
    try:
        ctr = tuple(float(c) for c in expected['point'])
        radius = float(expected['radius'])
    except (KeyError, TypeError, ValueError):
        return None
    if len(ctr) != 3 or radius <= 0.0:
        return None
    return (
        ctr[0] - radius - pad, ctr[1] - radius - pad, ctr[2] - radius - pad,
        ctr[0] + radius + pad, ctr[1] + radius + pad, ctr[2] + radius + pad,
    )


def _loft_score(expected: dict, actual: dict) -> float:
    """Score a loft prediction against a loft or leftover face.

    Field-to-field when both sides name a loft. Leftover
    offset is an identity field — a different offset is
    another surface (Wave 165). Do not invent grown loft
    sections. Otherwise the OCC BSpline is ``other`` or
    the Wave 162 ``bspline_surface`` leftover: compare
    the predicted loft AABB to the face bbox. A pipe /
    canal / torus never reaches here.
    """
    score = 0.0
    if actual.get('kind') == 'loft':
        if 'start' in expected and 'start' in actual:
            score += math.dist(expected['start'], actual['start'])
        if 'end' in expected and 'end' in actual:
            score += math.dist(expected['end'], actual['end'])
        score += _axis_disagreement(expected.get('start_axis'),
                                    actual.get('start_axis'))
        score += _axis_disagreement(expected.get('end_axis'),
                                    actual.get('end_axis'))
        for key in ('span',):
            if key in expected and key in actual:
                delta = abs(float(expected[key]) - float(actual[key]))
                if delta > RADIUS_TOLERANCE_MM:
                    score += delta * 10
        try:
            off0 = float(expected.get('offset') or 0.0)
            off1 = float(actual.get('offset') or 0.0)
        except (TypeError, ValueError):
            return score
        if abs(off0 - off1) > RADIUS_TOLERANCE_MM:
            score += abs(off0 - off1) * 10
        return score
    pred = _loft_aabb(expected)
    bbox = actual.get('bbox')
    if pred is None or bbox is None or len(bbox) != 6:
        return float('inf')
    return _bbox_l1(pred, bbox) / 6.0


def _loft_aabb(expected: dict, n: int = 24, pad: float = BBOX_PAD_MM):
    """World AABB of the loft leftover, or ``None``.

    Sample each authored elliptical section as a disc of
    radius ``max(major, minor)`` and union those AABBs.
    ``pad`` is the same slack the on-face bbox test already
    uses. Never a plane. Do not invent grown sections.
    """
    raw = expected.get('sections') or ()
    stops = []
    radii = []
    axes = []
    for item in raw:
        try:
            if isinstance(item, dict):
                ctr = tuple(float(c) for c in item['center'])
                axis = _unit3(item.get('axis'))
                major = float(item['major'])
                minor = float(item['minor'])
            else:
                ctr, axis, _major_dir, major, minor = item
                ctr = tuple(float(c) for c in ctr)
                axis = _unit3(axis)
                major = float(major)
                minor = float(minor)
        except (KeyError, TypeError, ValueError):
            continue
        if axis is None or len(ctr) != 3:
            continue
        stops.append(ctr)
        axes.append(axis)
        radii.append(max(major, minor))
    if len(stops) < 2:
        start = expected.get('start')
        end = expected.get('end')
        if start is None or end is None:
            return None
        try:
            stops = [tuple(float(c) for c in start),
                     tuple(float(c) for c in end)]
        except (TypeError, ValueError):
            return None
        ax = _unit3(expected.get('start_axis') or expected.get('end_axis'))
        if ax is None:
            return None
        axes = [ax, ax]
        radii = [0.0, 0.0]
    lo = [float('inf'), float('inf'), float('inf')]
    hi = [float('-inf'), float('-inf'), float('-inf')]
    count = max(n, len(stops))
    for i in range(count + 1):
        t = i / count
        idx = min(int(t * (len(stops) - 1)), len(stops) - 2)
        seg = math.dist(stops[idx], stops[idx + 1])
        local = 0.0
        if seg > 1e-12:
            local = (
                (t * (len(stops) - 1) - idx)
            )
        station = tuple(
            stops[idx][k] + local * (stops[idx + 1][k] - stops[idx][k])
            for k in range(3))
        tan = axes[idx] if idx < len(axes) else axes[-1]
        r0 = radii[idx] if idx < len(radii) else radii[-1]
        r1 = radii[idx + 1] if idx + 1 < len(radii) else r0
        r = r0 + (r1 - r0) * local
        box = _predicted_circle_aabb(station, tan, r, pad=0.0)
        for k in range(3):
            lo[k] = min(lo[k], box[k])
            hi[k] = max(hi[k], box[k + 3])
    if any(v == float('inf') or v == float('-inf') for v in lo + hi):
        return None
    return (
        lo[0] - pad, lo[1] - pad, lo[2] - pad,
        hi[0] + pad, hi[1] + pad, hi[2] + pad,
    )


def _bbox_l1(a, b) -> float:
    """L1 distance between two 6-tuples."""
    return sum(abs(float(a[i]) - float(b[i])) for i in range(6))


def _axis_disagreement(expected_axis, actual_axis) -> float:
    """``1 - |dot|`` for two axis directions, or 0.0 when they agree
    within the catalog's angular tolerance or either is missing.

    Sense-agnostic: OCC picks whichever end of an axis it likes, so an
    anti-parallel axis is the same axis.
    """
    if expected_axis is None or actual_axis is None:
        return 0.0
    dot = abs(sum(e * a for e, a in zip(expected_axis, actual_axis)))
    return 0.0 if dot >= AXIS_PARALLEL_DOT else 1.0 - dot


def _distance_outside_bbox(point, bbox, pad: float = BBOX_PAD_MM) -> float:
    """How far ``point`` lies outside ``bbox``, in mm; 0.0 when inside.

    ``pad`` inflates the box before measuring, so a point on a face's
    own boundary — a cylinder's axis anchor, a plane's rim — isn't
    charged for floating-point drift or for the fact that OCC's bbox is
    itself a slightly loose fit.
    """
    if bbox is None or point is None or len(bbox) != 6:
        return 0.0
    gap_sq = 0.0
    for i in range(3):
        lo, hi = bbox[i] - pad, bbox[i + 3] + pad
        if point[i] < lo:
            gap_sq += (lo - point[i]) ** 2
        elif point[i] > hi:
            gap_sq += (point[i] - hi) ** 2
    return math.sqrt(gap_sq)


def _bbox_outer_radius(bbox, axis) -> float | None:
    """How far a face reaches from its axis, from its bounding box.

    Half the larger of the box's two spans perpendicular to ``axis``.
    For an annulus normal to the axis that is its outer radius: the box
    encloses the whole outer circle and says nothing about the hole in
    the middle, which is why this is the *outer* radius and not the
    band. That is enough — a stack of coplanar rings from one profile
    differs in outer radius already.

    ``None`` when there is no box, no axis, or the axis is not one of
    the box's own directions: the box is axis-aligned in world terms, so
    a tilted axis would make this an over-estimate rather than a
    measurement, and an over-estimate scored as though it were exact is
    how a correct match gets charged for the scorer's own imprecision.
    """
    if not bbox or not axis:
        return None
    lateral = [bbox[i + 3] - bbox[i] for i in range(3)
               if abs(axis[i]) <= AXIS_PARALLEL_DOT]
    if len(lateral) != 2:
        return None
    return 0.5 * max(lateral)


def _axial_offset(point, bbox, axis) -> float | None:
    """Distance from ``point`` to a face's bbox centre, along ``axis``.

    Both are projected onto the axis, so this ignores everything the
    cylinder terms already score and answers only "is this segment at
    the same station as that face". ``None`` on a missing box or axis.
    """
    if not bbox or not axis or point is None:
        return None
    centre = [0.5 * (bbox[i] + bbox[i + 3]) for i in range(3)]
    return abs(sum((p - c) * a for p, c, a in zip(point, centre, axis)))


def _bbox_extent_along_axis(bbox, axis) -> float | None:
    """Length of ``bbox`` along ``axis``, or ``None`` if not measurable.

    Only world-axis-aligned axes are measured. For any other direction an
    axis-aligned bounding box over-states the extent, and a wrong number
    is worse than no number.
    """
    if bbox is None or axis is None or len(bbox) != 6:
        return None
    for i in range(3):
        if abs(axis[i]) >= AXIS_PARALLEL_DOT:
            return abs(bbox[i + 3] - bbox[i])
    return None


def assign_matches(
    named_faces_with_expected: list,
    occ_faces_with_attrs: list,
    *,
    abs_threshold: float = ABS_THRESHOLD,
    gap_threshold: float = GAP_THRESHOLD,
    groups: list = None,
    lineage: 'FaceLineageMap | None' = None,
) -> dict:
    """Assign each NamedFace to its best-matching OCC face.

    Parameters
    ----------
    named_faces_with_expected
        List of ``(named_face, expected_attrs)`` pairs.
    occ_faces_with_attrs
        List of ``(occ_face, occ_attrs)`` pairs. The OCC face object
        itself (not its index) is returned in the result.
    abs_threshold, gap_threshold
        Confidence thresholds; defaults calibrated for shipped parts.
    groups
        Optional groups of indices into ``occ_faces_with_attrs`` that
        are one surface in several pieces — see
        ``occ_attrs.seam_split_groups``. Each group is scored once, as
        a single candidate, so a bore that a keyway split in two stops
        looking like two indistinguishable alternatives. ``None``
        (the default) scores every face on its own, which is what it
        did before this parameter existed.

    Returns
    -------
    dict
        ``{named_face: occ_face}`` for every NamedFace that found a
        confident winner. NamedFaces failing the confidence criteria
        are omitted from the dict. Where the winner is a group, the
        face returned is its **representative** — the largest piece —
        so a caller that wants one face still gets the one that best
        stands for the surface. ``assign_matches_multi`` returns the
        whole group.
    """
    return {named_face: faces[0]
            for named_face, faces in assign_matches_multi(
                named_faces_with_expected,
                occ_faces_with_attrs,
                abs_threshold=abs_threshold,
                gap_threshold=gap_threshold,
                groups=groups,
                lineage=lineage).items()}


def assign_matches_multi(
    named_faces_with_expected: list,
    occ_faces_with_attrs: list,
    *,
    abs_threshold: float = ABS_THRESHOLD,
    gap_threshold: float = GAP_THRESHOLD,
    groups: list = None,
    lineage: 'FaceLineageMap | None' = None,
) -> dict:
    """``assign_matches``, but every winner is the **whole** surface.

    Same scoring, same confidence gating, same one-surface-one-name
    rule (roles that sit alongside a geometric name share the surface;
    see the second pass). The difference is the value: a tuple of
    every OCC face the winning name owns, representative first. For a
    face nothing split that is a 1-tuple, so a caller can read
    ``[0]`` and get exactly what ``assign_matches`` returns.

    This is the form to use when the *whole* surface matters — binding
    projected polylines to a name, or enumerating a face's edges. A
    keyway splits a bore into two OCC faces, and both of them are the
    bore: taking only the representative loses half the geometry.
    """
    token = _push_match_caches()
    try:
        cache = _match_cache()
        if cache is not None:
            for named_face, expected in named_faces_with_expected:
                _memo_put(cache['expected'], named_face, expected)
        return _assign_matches_multi_impl(
            named_faces_with_expected, occ_faces_with_attrs,
            abs_threshold=abs_threshold, gap_threshold=gap_threshold,
            groups=groups, lineage=lineage)
    finally:
        _pop_match_caches(token)


def _assign_matches_multi_impl(
    named_faces_with_expected: list,
    occ_faces_with_attrs: list,
    *,
    abs_threshold: float = ABS_THRESHOLD,
    gap_threshold: float = GAP_THRESHOLD,
    groups: list = None,
    lineage: 'FaceLineageMap | None' = None,
) -> dict:
    candidates = _candidates(occ_faces_with_attrs, groups)

    occ_faces_only: list = []
    candidate_index = None
    if lineage is not None:
        from kenforma.export._step.history import build_candidate_index
        occ_faces_only = [f for f, _ in occ_faces_with_attrs]
        candidate_index = build_candidate_index(occ_faces_only)

    living_peers = [
        (nf, exp) for nf, exp in named_faces_with_expected
        if not _face_is_retired(nf)
        and exp.get('kind') not in (None, 'unknown', 'nonexistent')
    ]
    offered_ids = {_named_face_id(nf) for nf, _ in named_faces_with_expected}

    # First pass: each NamedFace's own best confident candidate.
    claims: dict = {}

    cand_index = _build_candidate_index(candidates)
    for named_face, expected in named_faces_with_expected:
        # Layer 1 (RFC-2 exact BRepTools_History lineage): bind in O(1)
        # with score 0.0, skipping geometric attribute scoring. Retired
        # names, standards-helper alongside roles, foreign S1 imports,
        # and history-less ops fall through to Layer 2 below.
        if (lineage is not None
                and not _face_is_retired(named_face)
                and not expected.get('alongside')):
            nf_id = _named_face_id(named_face)
            if lineage.is_retired(nf_id):
                continue
            exact = lineage.resolve_in_candidates(
                nf_id, occ_faces_only, candidate_index=candidate_index
            )
            if exact:
                claims[named_face] = (
                    frozenset(id(f) for f in exact),
                    exact, 0.0, False)
                continue

        if expected.get('kind') in (None, 'unknown', 'nonexistent'):
            continue

        these = _with_plane_cap_remnants(expected, candidates)
        these = _with_extent_split_pieces(
            expected, these, peers=living_peers, self_face=named_face)
        these = _with_chain_laterals(expected, these)
        these = _with_canal_laterals(expected, these)
        these = _with_pipe_laterals(expected, these)
        these = _with_loft_laterals(expected, these)
        these = _with_shell_inners(expected, these)
        partner = expected.get('same_side_partner')
        allow_span = not expected.get('alongside') or (
            isinstance(partner, str) and partner in offered_ids)
        # abs + gap: a dropped runner-up that would have
        # rejected (gap < threshold) always scores ≤ this.
        # Kernel #3264: the cost is O(names × faces) score
        # calls, not a per-candidate Cut.
        limit = abs_threshold + gap_threshold
        use_idx = (
            cand_index
            if cand_index is not None and (
                these is candidates
                or (len(these) >= len(candidates) and these[0] is candidates[0])
            )
            else None
        )
        base = _finite_scores(
            expected, these, span_term=False, limit=limit, _index=use_idx)
        if not base:
            continue
        base.sort(key=lambda t: t[0])
        use_span = False
        if (allow_span and expected.get('kind') == 'plane'
                and expected.get('region_polygon') is not None
                and not _face_is_retired(named_face)
                and len(base) >= 2
                and base[1][0] - base[0][0] < gap_threshold):
            if (_on_predicted_plane(expected, base[0][2])
                    and _on_predicted_plane(expected, base[1][2])):
                use_span = True
        if use_span:
            scores = [
                (score_match(expected, attrs, span_term=True), faces)
                for _s, faces, attrs in base
            ]
        else:
            scores = [(s, faces) for s, faces, _a in base]

        if not scores:
            continue
        scores.sort(key=lambda t: t[0])
        best = scores[0]
        runner = scores[1] if len(scores) > 1 else (float('inf'), None)

        # Confidence gating
        if best[0] > abs_threshold:
            continue   # best-of-bad — not a real match
        gap = runner[0] - best[0]
        if gap < gap_threshold and runner[0] != float('inf'):
            continue   # ambiguous — too close to call

        claims[named_face] = (
            frozenset(id(f) for f in best[1]),
            best[1], best[0], bool(expected.get('alongside')))

    # Second pass: one OCC face, one name — unless the extra names are
    # role aliases sitting alongside a geometric name. Two NamedFaces
    # claiming the same face usually means at least one of them is
    # wrong — most often a face the feature registry names but the
    # solid doesn't have, which is then coplanar with, and
    # indistinguishable from, the face that displaced it. Keeping
    # every claimant would anchor several dimensions to one piece of
    # geometry, which is worse than leaving them unbound: the closest
    # claimant keeps the face and the rest fall through to the
    # caller's graceful-degradation path.
    #
    # A role is the other case. ``Tap.bore`` and ``Tap.wall`` predict
    # the same cylinder on purpose (`docs/decisions.md` role-names:
    # added alongside, never in place of). Equal scores plus
    # ``alongside`` on at least one claimant means they share the
    # face. ``.lateral`` vs ``.lateral_N`` still loses one name —
    # neither prediction is a role.
    #
    # This is deliberately not a global optimum. A loser here is not
    # re-matched against its next-best candidate, because it already
    # preferred a face that wasn't its own; a full assignment
    # (Hungarian) would recover the cases where it was merely
    # outbid.
    assigned = _resolve_overlapping_claims(claims)

    # Third pass: a same-side fused underside that never cleared the
    # gap gate still means the face its partner won. Volute
    # ``ScrollBody.bottom`` is two coplanar names on one OCC face
    # with ``FrontRing.bottom``; remnant grouping refuses it (no
    # ``outer_radius``, centre owned). Sharing is the product
    # answer for a merge, not an INTERIOR — the underside stays
    # on the boundary.
    #
    # When both names bound and one claim is a subset of the
    # partner's, they still share the *whole* surface (stacked
    # A.top / B.top after a same-height union). A gap-separated
    # island is not a subset, so it keeps its own face.
    by_id = {_named_face_id(nf): nf for nf, _ in named_faces_with_expected}
    for named_face, expected in named_faces_with_expected:
        if _face_is_retired(named_face):
            continue
        partner_id = expected.get('same_side_partner')
        if not partner_id:
            continue
        partner = by_id.get(partner_id)
        if partner is None or partner not in assigned:
            continue
        theirs = assigned[partner]
        mine = assigned.get(named_face)
        if mine is None:
            assigned[named_face] = theirs
            continue
        mine_ids = {id(f) for f in mine}
        their_ids = {id(f) for f in theirs}
        if mine_ids <= their_ids:
            assigned[named_face] = theirs
        elif their_ids < mine_ids:
            assigned[partner] = mine
            assigned[named_face] = mine
        elif _faces_share_an_edge(mine, theirs):
            # Same-side merge left two adjacent coplanar faces
            # (volute ScrollBody / FrontRing). Share the union.
            seen = set()
            union = []
            for face in list(theirs) + list(mine):
                if id(face) in seen:
                    continue
                seen.add(id(face))
                union.append(face)
            shared = tuple(union)
            assigned[named_face] = shared
            assigned[partner] = shared
    return assigned


def _named_face_id(named_face) -> str:
    """Identifier of a NamedFace, or the stand-in itself.

    Unit tests feed plain strings (``'bore'``) in place of a
    ``NamedFace``. ``getattr`` keeps the third pass from assuming
    every key has ``.identifier``.
    """
    return getattr(named_face, 'identifier', named_face)


_RETIRED_STATUS = frozenset({
    'interior', 'removed', 'INTERIOR', 'REMOVED',
})


def _face_is_retired(named_face) -> bool:
    """True when ``named_face`` is INTERIOR or REMOVED.

    Stand-ins used in unit tests have no ``status`` and are treated
    as living — the same as ACTIVE. The matcher must not import
    ``FaceStatus``; this reads ``.value`` / ``.name`` / a string.
    """
    status = getattr(named_face, 'status', None)
    if status is None:
        return False
    for attr in ('value', 'name'):
        token = getattr(status, attr, None)
        if isinstance(token, str) and token in _RETIRED_STATUS:
            return True
    return isinstance(status, str) and status in _RETIRED_STATUS


def _resolve_overlapping_claims(claims: dict) -> dict:
    """One name per face, except alongside roles that share.

    The first pass keys claims by the exact face-id set. A grouped
    ``{A, B}`` and another name's ``{B}`` then both win. Any overlap
    is one contest: ACTIVE beats INTERIOR/REMOVED, then best score,
    then the tighter (fewer-face) claim. A name that loses some
    faces keeps the rest.
    """
    by_face: dict = {}
    for named_face, (ids, faces, score, alongside) in claims.items():
        nfaces = len(ids)
        retired = _face_is_retired(named_face)
        for face in faces:
            by_face.setdefault(id(face), []).append(
                (score, named_face, face, alongside, retired, nfaces))

    winners: dict = {}  # named_face -> list of faces, in claim order
    claimed_ids: dict = {}  # face id -> named_face (geometric owner)

    for fid, rows in by_face.items():
        living = [r for r in rows if not r[4]]
        pool = living if living else rows
        if any(r[3] for r in pool):
            geometrics = [r for r in pool if not r[3]]
            roles = [r for r in pool if r[3]]
            keep = []
            if geometrics:
                geometrics.sort(key=lambda r: (
                    r[0], r[5], _named_face_id(r[1])))
                keep.append(geometrics[0])
            keep.extend(roles)
        else:
            pool = sorted(pool, key=lambda r: (
                r[0], r[5], _named_face_id(r[1])))
            keep = [pool[0]]
        for _score, named_face, face, _al, _ret, _n in keep:
            winners.setdefault(named_face, []).append(face)
            if not _al:
                claimed_ids[fid] = named_face

    assigned: dict = {}
    for named_face, (_ids, faces, _score, _al) in claims.items():
        kept = winners.get(named_face)
        if not kept:
            continue
        # Preserve the first-pass representative-first order.
        order = {id(f): i for i, f in enumerate(faces)}
        kept.sort(key=lambda f: order.get(id(f), 10**9))
        assigned[named_face] = tuple(kept)
    return assigned


def _with_extent_split_pieces(expected: dict, candidates: list,
                              *, peers: list = None,
                              self_face=None) -> list:
    """Union same-surface pieces of one predicted face inside its extent.

    A host that swallows the middle of a cylinder, or a boss that
    imprints a pad top, leaves two (or more) OCC faces on one
    infinite surface. Each piece's own attrs score the same — the
    extent term is capped, and a predicted point that sits in every
    AABB scores 0 on all of them — so the gap gate refuses both.

    Plane pieces join only when:

    1. the prediction carries ``region_polygon`` (fail closed
       without it — an AABB over-covers a rotated L or a notch);
    2. the piece has the **same outward normal** (anti-parallel
       is a different face);
    3. every bbox corner lies inside that polygon;
    4. the piece does not lie inside another ACTIVE name's
       tighter predicted polygon;
    5. no same-sense coplanar ACTIVE peer lacks a region
       (no polygon, no disc) while its predicted point sits
       inside this polygon — ownership cannot be decided, so
       grouping fails closed (a line+arc island, a revolve
       cap). The same for a coaxial same-radius cylinder
       peer that has no ``extent``.

    Cylinder pieces join when they are coaxial (full axis
    direction, not just the anchor), same radius, and inside
    the predicted finite extent. A 0.25° tilt does not join.
    """
    kind = expected.get('kind')
    if kind == 'plane':
        return _group_plane_polygon_pieces(
            expected, candidates, peers=peers, self_face=self_face)
    if kind == 'cylinder':
        return _group_cylinder_extent_pieces(
            expected, candidates, peers=peers, self_face=self_face)
    return candidates


def _scaled_pad_mm(expected: dict) -> float:
    """``BBOX_PAD_MM`` scaled down for small parts.

    0.5 mm is 5 % of a 10 mm pad and would swallow a notch. Cap
    at the catalog pad; floor at 0.1 µm. Span comes from the
    predicted polygon / extent, not from OCC.
    """
    span = _predicted_span_mm(expected)
    if span is None or span <= 0.0:
        return BBOX_PAD_MM
    return min(BBOX_PAD_MM, max(1e-4, 0.005 * span))


def _predicted_span_mm(expected: dict) -> float | None:
    poly = expected.get('region_polygon')
    if isinstance(poly, (tuple, list)) and len(poly) >= 2:
        xs = [p[0] for p in poly]
        ys = [p[1] for p in poly]
        zs = [p[2] for p in poly]
        return math.dist((min(xs), min(ys), min(zs)),
                         (max(xs), max(ys), max(zs)))
    box = expected.get('region_bbox')
    if box is not None and len(box) == 6:
        return math.dist(box[:3], box[3:])
    extent = expected.get('extent')
    radius = expected.get('radius')
    if extent is not None and radius is not None:
        return math.hypot(float(extent), 2.0 * float(radius))
    return None


def _group_plane_polygon_pieces(expected, candidates, *, peers, self_face):
    poly = expected.get('region_polygon')
    if not isinstance(poly, (tuple, list)) or len(poly) < 3:
        return candidates
    pad = _scaled_pad_mm(expected)
    own_area = _polygon_area_mm2(expected)
    pred_box = _predicted_region_aabb(expected, pad=pad)
    owned = []
    others = []
    for faces, attrs in candidates:
        if attrs.get('kind') != 'plane':
            others.append((faces, attrs))
            continue
        bbox = attrs.get('bbox')
        if (pred_box is not None and bbox and len(bbox) == 6
                and not _bboxes_overlap(bbox, pred_box)):
            others.append((faces, attrs))
            continue
        if not _piece_joins_plane(expected, attrs, pad):
            others.append((faces, attrs))
        else:
            owned.append((faces, attrs))
    if len(owned) < 2:
        return candidates
    # Discover other ACTIVE names only when a group is actually
    # forming. A one-name match must still see a tighter island.
    peers = _merge_grouping_peers(peers, self_face)
    if _no_region_peer_inside_polygon(expected, peers, self_face, pad):
        return candidates
    kept, tighter = [], []
    for item in owned:
        if _inside_tighter_peer(item[1], peers, self_face, own_area, pad):
            tighter.append(item)
        else:
            kept.append(item)
    owned = kept
    # A tighter ACTIVE peer is usually a foreign island. A
    # same-side fused imprint (stacked A.top / B.top) is the
    # exception: the pieces share an OCC edge. Pull only those
    # already-inside-the-polygon pieces back. No OCC handle →
    # fail closed (leave them in others).
    tighter, owned = _pull_adjacent_owned(owned, tighter)
    others = tighter + others
    if len(owned) < 2:
        return candidates
    # Adjacency (a shared OCC edge) is not applied. Edge-key
    # infrastructure is out of scope, and a bbox-touch test cannot
    # tell a hole remnant from a flush island. Polygon + same-sense
    # normal + tighter-peer is the join rule; fail closed otherwise.
    members = [(f, attrs) for faces, attrs in owned for f in faces]
    ordered = _representative_first(members)
    merged = _merged_attrs([a for _, a in ordered])
    return others + [(tuple(f for f, _ in ordered), merged)]


def _group_cylinder_extent_pieces(expected, candidates, *, peers=None,
                                  self_face=None):
    pred = _predicted_cylinder_aabb(expected, pad=_scaled_pad_mm(expected))
    if pred is None:
        return candidates
    pad = _scaled_pad_mm(expected)
    own_extent = expected.get('extent')
    owned = []
    others = []
    for faces, attrs in candidates:
        if attrs.get('kind') != 'cylinder':
            others.append((faces, attrs))
            continue
        bbox = attrs.get('bbox')
        if not (bbox and len(bbox) == 6):
            others.append((faces, attrs))
            continue
        if not _bboxes_overlap(bbox, pred):
            others.append((faces, attrs))
            continue
        if (_cylinders_coaxial_same_radius(expected, attrs)
                and _bbox_contained(bbox, pred)):
            owned.append((faces, attrs))
        else:
            others.append((faces, attrs))
    if len(owned) < 2:
        return candidates
    peers = _merge_grouping_peers(peers, self_face)
    if _extentless_cylinder_peer(expected, peers, self_face):
        return candidates
    kept, tighter = [], []
    for item in owned:
        if _inside_tighter_cylinder_peer(
                item[1], peers, self_face, own_extent, pad):
            tighter.append(item)
        else:
            kept.append(item)
    owned = kept
    # A tighter ACTIVE peer (a short ring on a long bore) is
    # that peer's face. Do not pull it back — the ring shares
    # an OCC edge with the bore, and adjacency here would undo
    # the tighter-region rule.
    others = tighter + others
    if len(owned) < 2:
        return candidates
    members = [(f, attrs) for faces, attrs in owned for f in faces]
    ordered = _representative_first(members)
    merged = _merged_attrs([a for _, a in ordered])
    return others + [(tuple(f for f, _ in ordered), merged)]


def _piece_joins_plane(expected: dict, actual: dict, pad: float) -> bool:
    """Same outward normal and bbox corners inside ``region_polygon``."""
    if actual.get('kind') != 'plane':
        return False
    e_n = expected.get('normal')
    a_n = actual.get('normal')
    if e_n is None or a_n is None:
        return False
    if sum(e * a for e, a in zip(e_n, a_n)) < AXIS_PARALLEL_DOT:
        return False
    if not _on_predicted_plane(expected, actual):
        return False
    bbox = actual.get('bbox')
    if not bbox or len(bbox) != 6:
        return False
    return _bbox_inside_region_polygon(bbox, expected, pad)


def _pull_adjacent_owned(owned: list, others: list) -> tuple:
    """Move ``others`` that share an OCC edge with ``owned`` into it."""
    if not owned or not others:
        return others, owned
    changed = True
    while changed and others:
        changed = False
        still = []
        for item in others:
            if _adjacent_to_owned(item[0], owned):
                owned.append(item)
                changed = True
            else:
                still.append(item)
        others = still
    return others, owned


def _adjacent_to_owned(faces, owned) -> bool:
    for ofaces, _attrs in owned:
        if _faces_share_an_edge(faces, ofaces):
            return True
    return False


def _faces_share_an_edge(faces_a, faces_b) -> bool:
    """True when two OCC face groups share an edge.

    Synthetic stand-ins have no B-rep; that is fail-closed (False).
    Edges are hashed into buckets, then confirmed with ``IsSame`` —
    the same predicate as the pairwise walk, just not O(n·m) on
    every adjacency test.
    """
    edges_a = _occ_edges(faces_a)
    edges_b = _occ_edges(faces_b)
    if not edges_a or not edges_b:
        return False
    index = {}
    indexed = True
    for ea in edges_a:
        key = _occ_shape_hash(ea)
        if key is None:
            indexed = False
            break
        index.setdefault(key, []).append(ea)
    if not indexed:
        for ea in edges_a:
            for eb in edges_b:
                if ea.IsSame(eb):
                    return True
        return False
    for eb in edges_b:
        key = _occ_shape_hash(eb)
        if key is None:
            for ea in edges_a:
                if ea.IsSame(eb):
                    return True
            continue
        for ea in index.get(key, ()):
            if ea.IsSame(eb):
                return True
    return False


def _occ_edges(faces) -> list:
    try:
        from OCC.Core.TopAbs import TopAbs_EDGE
        from OCC.Core.TopExp import TopExp_Explorer
        from OCC.Core.TopoDS import topods
    except ImportError:
        return []
    cache = _match_cache()
    stored = cache['edges'] if cache is not None else None
    out = []
    for face in faces:
        if not hasattr(face, 'IsSame'):
            return []
        edges = _MEMO_MISS
        if stored is not None:
            edges = _memo_get(stored, face)
        if edges is _MEMO_MISS:
            edges = []
            walk = TopExp_Explorer(face, TopAbs_EDGE)
            while walk.More():
                edges.append(topods.Edge(walk.Current()))
                walk.Next()
            if stored is not None:
                _memo_put(stored, face, edges)
        out.extend(edges)
    return out


def _no_region_peer_inside_polygon(expected, peers, self_face,
                                   pad) -> bool:
    """True when a same-sense coplanar ACTIVE peer has no region
    but its predicted point lies inside this polygon.

    A line+arc island (rounded rect, obround) and a revolve or
    loft cap emit ``kind: plane`` with a ``point`` and no
    ``region_polygon`` / ``outer_radius``. Their area is unknown,
    so they cannot lose a tighter-peer test. Grouping the host
    would absorb them; fail closed instead.
    """
    for nf, exp in peers or ():
        if nf is self_face:
            continue
        if _named_face_id(nf) == _named_face_id(self_face):
            continue
        if _face_is_retired(nf):
            continue
        if exp.get('kind') != 'plane':
            continue
        if _plane_region_area_mm2(exp) is not None:
            continue
        if not _piece_joins_plane_sense(expected, exp):
            continue
        point = exp.get('point')
        if point is None:
            continue
        if _point_inside_region_polygon(point, expected, pad):
            return True
    return False


def _extentless_cylinder_peer(expected, peers, self_face) -> bool:
    """True when a coaxial same-radius ACTIVE peer has no extent.

    A revolve lateral can share the axis and radius without a
    predicted finite length. Ownership cannot be decided, so
    the long name must not group.
    """
    for nf, exp in peers or ():
        if nf is self_face:
            continue
        if _named_face_id(nf) == _named_face_id(self_face):
            continue
        if _face_is_retired(nf):
            continue
        if exp.get('kind') != 'cylinder':
            continue
        if exp.get('extent') is not None:
            continue
        if _cylinders_coaxial_same_radius(expected, exp):
            return True
    return False


def _projected_region(expected: dict):
    """``(origin, u, v, poly2)`` for ``region_polygon``, else ``None``.

    Memoised for the current match: every plane name's grouping pass
    projects the same polygons against every candidate bbox.
    """
    cache = _match_cache()
    if cache is not None:
        hit = _memo_get(cache['poly2'], expected)
        if hit is not _MEMO_MISS:
            return hit
    poly = expected.get('region_polygon')
    origin = expected.get('point')
    normal = expected.get('normal')
    result = None
    if (isinstance(poly, (tuple, list)) and len(poly) >= 3
            and origin is not None and normal is not None):
        basis = _plane_basis(normal)
        if basis is not None:
            u, v = basis
            result = (origin, u, v, [_to_plane(p, origin, u, v) for p in poly])
    if cache is not None:
        _memo_put(cache['poly2'], expected, result)
    return result


def _point_inside_region_polygon(point, expected, pad) -> bool:
    """Inclusive PIP of one world point in ``region_polygon``."""
    frame = _projected_region(expected)
    if frame is None:
        return False
    origin, u, v, poly2 = frame
    x, y = _to_plane(point, origin, u, v)
    return _point_in_polygon_2d(x, y, poly2, pad)


def _inside_tighter_peer(attrs, peers, self_face, own_area, pad) -> bool:
    """True when another ACTIVE prediction owns this piece more tightly."""
    if not peers or own_area is None:
        return False
    for nf, exp in peers:
        if nf is self_face:
            continue
        if _named_face_id(nf) == _named_face_id(self_face):
            continue
        if exp.get('kind') != 'plane':
            continue
        peer_area = _plane_region_area_mm2(exp)
        if peer_area is None or peer_area >= own_area - 1e-9:
            continue
        if _piece_inside_plane_region(exp, attrs, pad):
            return True
    return False


def _inside_tighter_cylinder_peer(attrs, peers, self_face, own_extent,
                                  pad) -> bool:
    """True when a shorter coaxial ACTIVE name owns this band."""
    if not peers or own_extent is None:
        return False
    try:
        own = float(own_extent)
    except (TypeError, ValueError):
        return False
    for nf, exp in peers:
        if nf is self_face:
            continue
        if _named_face_id(nf) == _named_face_id(self_face):
            continue
        if exp.get('kind') != 'cylinder':
            continue
        peer_ext = exp.get('extent')
        if peer_ext is None:
            continue
        try:
            peer = float(peer_ext)
        except (TypeError, ValueError):
            continue
        if peer >= own - 1e-9:
            continue
        if not _cylinders_coaxial_same_radius(exp, attrs):
            continue
        pred = _predicted_cylinder_aabb(exp, pad=pad)
        bbox = attrs.get('bbox')
        if pred and bbox and len(bbox) == 6 and _bbox_contained(bbox, pred):
            return True
    return False


def _merge_grouping_peers(peers, self_face):
    """Union offered peers with ACTIVE names on the part.

    A one-name ``assign_matches_multi`` still hands a non-empty
    ``living_peers`` list (the name itself). Discovery must run
    anyway, or the tighter-region test never sees the rings on
    a long bore.
    """
    discovered = _discover_active_peers(self_face)
    if not discovered:
        return peers
    by_id = {_named_face_id(nf): (nf, exp) for nf, exp in discovered}
    for nf, exp in (peers or ()):
        by_id[_named_face_id(nf)] = (nf, exp)
    return list(by_id.values())


def _discover_active_peers(self_face):
    """ACTIVE names on the part, when the caller offered only ``self``.

    ``NamedFace._matched_occ_faces`` matches one name at a time, so
    the first-pass ``peers`` list is empty. Grouping still has to
    refuse a piece that sits in another ACTIVE name's tighter
    region (KR-B B1). Cached on the registry against the compound,
    and again for the current ``assign_matches_multi`` so a bind
    that never set ``_cached_compound`` (STEP export) does not
    re-derive every name once per grouping.
    """
    if self_face is None:
        return None
    registry = getattr(self_face, '_registry', None)
    part = getattr(registry, '_part', None) if registry is not None else None
    if part is None:
        return None
    match_cache = _match_cache()
    if match_cache is not None:
        hit = _memo_get(match_cache['peers'], part)
        if hit is not _MEMO_MISS:
            return hit
    compound = getattr(registry, '_cached_compound', None)
    cached = getattr(registry, '_cached_grouping_peers', None)
    if cached is not None and cached[0] is compound:
        if match_cache is not None:
            _memo_put(match_cache['peers'], part, cached[1])
        return cached[1]
    from kenforma.drawing.binding.expected import expected_attrs
    found = []
    named = part.named_faces() if hasattr(part, 'named_faces') else ()
    remembered = match_cache['expected'] if match_cache is not None else None
    for nf in named:
        exp = (_memo_get(remembered, nf) if remembered is not None
               else _MEMO_MISS)
        if exp is _MEMO_MISS:
            try:
                exp = expected_attrs(nf, part)
            except Exception:
                continue
            if remembered is not None:
                _memo_put(remembered, nf, exp)
        if exp.get('kind') in (None, 'unknown', 'nonexistent'):
            continue
        found.append((nf, exp))
    if match_cache is not None:
        _memo_put(match_cache['peers'], part, found)
    if compound is not None:
        registry._cached_grouping_peers = (compound, found)
    return found


def _plane_region_area_mm2(expected: dict) -> float | None:
    """Polygon area, or ``π r²`` for a circular cap."""
    area = _polygon_area_mm2(expected)
    if area is not None:
        return area
    radius = expected.get('outer_radius')
    if radius is None:
        return None
    try:
        r = float(radius)
    except (TypeError, ValueError):
        return None
    if r <= 0.0:
        return None
    return math.pi * r * r


def _piece_inside_plane_region(expected: dict, actual: dict,
                               pad: float) -> bool:
    """Same-sense plane piece inside the predicted polygon or disc."""
    if expected.get('region_polygon') is not None:
        return _piece_joins_plane(expected, actual, pad)
    radius = expected.get('outer_radius')
    if radius is None:
        return False
    if not _piece_joins_plane_sense(expected, actual):
        return False
    bbox = actual.get('bbox')
    if not bbox or len(bbox) != 6:
        return False
    point = expected.get('point')
    normal = expected.get('normal')
    if point is None or normal is None:
        return False
    try:
        r = float(radius)
    except (TypeError, ValueError):
        return False
    pred = _predicted_circle_aabb(point, normal, r, pad=pad)
    return _bbox_contained(bbox, pred)


def _piece_joins_plane_sense(expected: dict, actual: dict) -> bool:
    """Same outward normal and the same infinite plane."""
    if actual.get('kind') != 'plane':
        return False
    e_n = expected.get('normal')
    a_n = actual.get('normal')
    if e_n is None or a_n is None:
        return False
    if sum(e * a for e, a in zip(e_n, a_n)) < AXIS_PARALLEL_DOT:
        return False
    return _on_predicted_plane(expected, actual)


def _bbox_inside_region_polygon(bbox, expected, pad) -> bool:
    frame = _projected_region(expected)
    if frame is None:
        return False
    origin, u, v, poly2 = frame
    # An OCC AABB is axis-aligned. A rotated rectangle's box
    # corners sit outside the rectangle (worst at 45°). Inset by
    # that overshoot so a piece can still prove it lies in its
    # own polygon; a neighbour in a notch stays outside.
    for corner in _bbox_corners(_inset_bbox_for_rotation(bbox)):
        x, y = _to_plane(corner, origin, u, v)
        if not _point_in_polygon_2d(x, y, poly2, pad):
            return False
    return True


#: Half-extent fraction that pulls an AABB corner onto a 45°-rotated
#: rectangle of the same centre. ``1 - 1/√2``.
_AABB_ROTATION_INSET = 1.0 - 1.0 / math.sqrt(2.0)


def _inset_bbox_for_rotation(bbox):
    x0, y0, z0, x1, y1, z1 = bbox
    hx, hy, hz = 0.5 * (x1 - x0), 0.5 * (y1 - y0), 0.5 * (z1 - z0)
    frac = _AABB_ROTATION_INSET
    return (
        x0 + hx * frac, y0 + hy * frac, z0 + hz * frac,
        x1 - hx * frac, y1 - hy * frac, z1 - hz * frac,
    )


def _polygon_area_mm2(expected: dict) -> float | None:
    frame = _projected_region(expected)
    if frame is None:
        return None
    _origin, _u, _v, pts = frame
    acc = 0.0
    n = len(pts)
    for i in range(n):
        x1, y1 = pts[i]
        x2, y2 = pts[(i + 1) % n]
        acc += x1 * y2 - x2 * y1
    return abs(acc) * 0.5


def _plane_basis(normal):
    axis = _normalize3(normal)
    if axis is None:
        return None
    hint = (1.0, 0.0, 0.0) if abs(axis[0]) < 0.9 else (0.0, 1.0, 0.0)
    u = _normalize3(_cross3(axis, hint))
    if u is None:
        return None
    v = _cross3(axis, u)
    return u, v


def _to_plane(point, origin, u, v):
    d = (point[0] - origin[0], point[1] - origin[1], point[2] - origin[2])
    return (sum(a * b for a, b in zip(d, u)),
            sum(a * b for a, b in zip(d, v)))


def _bbox_corners(bbox):
    x0, y0, z0, x1, y1, z1 = bbox
    return (
        (x0, y0, z0), (x1, y0, z0), (x0, y1, z0), (x1, y1, z0),
        (x0, y0, z1), (x1, y0, z1), (x0, y1, z1), (x1, y1, z1),
    )


def _point_in_polygon_2d(x, y, poly, eps) -> bool:
    """Inclusive point-in-polygon (ray cast + edge band)."""
    n = len(poly)
    for i in range(n):
        x1, y1 = poly[i]
        x2, y2 = poly[(i + 1) % n]
        if _point_on_segment_2d(x, y, x1, y1, x2, y2, eps):
            return True
    inside = False
    j = n - 1
    for i in range(n):
        xi, yi = poly[i]
        xj, yj = poly[j]
        if ((yi > y) != (yj > y)
                and x < (xj - xi) * (y - yi) / ((yj - yi) or 1e-30) + xi):
            inside = not inside
        j = i
    return inside


def _point_on_segment_2d(x, y, x1, y1, x2, y2, eps) -> bool:
    dx, dy = x2 - x1, y2 - y1
    length = math.hypot(dx, dy)
    if length < 1e-15:
        return math.hypot(x - x1, y - y1) <= eps
    t = ((x - x1) * dx + (y - y1) * dy) / (length * length)
    if t < -1e-12 or t > 1.0 + 1e-12:
        return False
    t = min(1.0, max(0.0, t))
    px, py = x1 + t * dx, y1 + t * dy
    return math.hypot(x - px, y - py) <= eps


def _normalize3(vec):
    if vec is None:
        return None
    mag = math.sqrt(sum(c * c for c in vec))
    if mag < 1e-15:
        return None
    return tuple(c / mag for c in vec)


def _cross3(a, b):
    return (a[1] * b[2] - a[2] * b[1],
            a[2] * b[0] - a[0] * b[2],
            a[0] * b[1] - a[1] * b[0])


def _predicted_region_aabb(expected: dict,
                           pad: float = BBOX_PAD_MM) -> tuple | None:
    """World AABB of the predicted face, or ``None`` when unknown."""
    kind = expected.get('kind')
    if kind == 'cylinder':
        return _predicted_cylinder_aabb(expected, pad=pad)
    if kind != 'plane':
        return None
    poly = expected.get('region_polygon')
    if isinstance(poly, (tuple, list)) and len(poly) >= 3:
        box = (
            min(p[0] for p in poly), min(p[1] for p in poly),
            min(p[2] for p in poly), max(p[0] for p in poly),
            max(p[1] for p in poly), max(p[2] for p in poly),
        )
    else:
        box = expected.get('region_bbox')
    if box is None or len(box) != 6:
        return None
    return (
        box[0] - pad, box[1] - pad, box[2] - pad,
        box[3] + pad, box[4] + pad, box[5] + pad,
    )


def _predicted_cylinder_aabb(expected: dict,
                             pad: float = BBOX_PAD_MM) -> tuple | None:
    """World AABB of a finite cylinder ``point`` → ``point + axis * extent``.

    ``point`` is the start of the prism (``base − axis·depth/2`` when
    the extrude is symmetric). The axis is normalised before the
    walk so a non-unit prediction cannot stretch the box.
    """
    point = expected.get('point')
    axis = _normalize3(expected.get('axis'))
    radius = expected.get('radius')
    extent = expected.get('extent')
    if point is None or axis is None or radius is None or extent is None:
        return None
    end = tuple(p + a * extent for p, a in zip(point, axis))
    half = [float(radius) * math.sqrt(max(0.0, 1.0 - n * n)) + pad
            for n in axis]
    return (
        min(point[0], end[0]) - half[0],
        min(point[1], end[1]) - half[1],
        min(point[2], end[2]) - half[2],
        max(point[0], end[0]) + half[0],
        max(point[1], end[1]) + half[1],
        max(point[2], end[2]) + half[2],
    )


def _cylinders_coaxial_same_radius(expected: dict, actual: dict) -> bool:
    """Same radius and the same *axis direction*, not just the anchor.

    The catalog parallel test is too loose for grouping (~0.26°).
    A 0.25° tilt must not join. The perp test is the distance
    between the two axis *lines*, using the normalised directions.
    """
    if actual.get('kind') != 'cylinder':
        return False
    er, ar = expected.get('radius'), actual.get('radius')
    if er is None or ar is None:
        return False
    if abs(float(er) - float(ar)) > RADIUS_TOLERANCE_MM:
        return False
    e_ax = _normalize3(expected.get('axis'))
    a_ax = _normalize3(actual.get('axis'))
    if e_ax is None or a_ax is None:
        return False
    if abs(sum(u * v for u, v in zip(e_ax, a_ax))) < GROUPING_AXIS_DOT:
        return False
    ep, ap = expected.get('point'), actual.get('point')
    if ep is None or ap is None:
        return False
    d = tuple(a - e for e, a in zip(ep, ap))
    along = sum(c * a for c, a in zip(d, e_ax))
    perp2 = sum((c - along * a) ** 2 for c, a in zip(d, e_ax))
    return perp2 <= 1e-6


def _piece_on_predicted_surface(expected: dict, actual: dict) -> bool:
    """True when ``actual`` is the same infinite surface as ``expected``."""
    kind = expected.get('kind')
    if kind == 'plane':
        return _piece_joins_plane(expected, actual, _scaled_pad_mm(expected))
    if kind == 'cylinder':
        return _cylinders_coaxial_same_radius(expected, actual)
    return False


def _with_plane_cap_remnants(expected: dict, candidates: list) -> list:
    """Union boolean-split remnants of one predicted circular cap.

    A host that cuts through a circular extrude cap leaves two (or more)
    coplanar pieces. Each piece's bbox misses the predicted centre —
    the centre sits in the host — so they score identically and the
    gap gate refuses both. The name means the whole cap (D1: one name
    may own several faces), so those remnants are one surface *for
    this prediction*.

    Fires only when all of:

    1. the prediction is a plane with ``point``, ``normal`` and
       ``outer_radius`` (a disc or annulus; polygon caps emit no
       radius, and that silence is load-bearing — volute
       ``ScrollBody.bottom`` is two coplanar undersides, not a split
       cap, and binds via ``same_side_partner`` instead);
    2. two or more candidates lie on that plane, fit inside the
       predicted circle's world AABB, and leave the predicted point
       outside their own bbox (the point is in the gap);
    3. no on-plane piece that fits the circle already contains the
       point (that piece *is* the cap; grouping a neighbour would
       be the same-side fused-underside share #592 refused);
    4. the union bbox contains the predicted point.

    Unrelated coplanar faces (a wing-tip rib, a larger fused
    underside) fail (2). Same-side merges where the centre still
    lands on a face fail (3).
    """
    if expected.get('kind') != 'plane':
        return candidates
    point = expected.get('point')
    normal = expected.get('normal')
    radius = expected.get('outer_radius')
    if point is None or normal is None or radius is None:
        return candidates

    pred_box = _predicted_circle_aabb(point, normal, radius)
    gap_pieces = []
    centre_owned = False
    others = []
    for faces, attrs in candidates:
        bbox = attrs.get('bbox')
        if not (bbox and _on_predicted_plane(expected, attrs)
                and _bbox_contained(bbox, pred_box)):
            others.append((faces, attrs))
            continue
        if _distance_outside_bbox(point, bbox) == 0.0:
            centre_owned = True
            others.append((faces, attrs))
            continue
        gap_pieces.append((faces, attrs))

    if centre_owned or len(gap_pieces) < 2:
        return candidates

    members = [(f, attrs) for faces, attrs in gap_pieces for f in faces]
    ordered = _representative_first(members)
    merged = _merged_attrs([a for _, a in ordered])
    if _distance_outside_bbox(point, merged.get('bbox')) > 0.0:
        return candidates
    return others + [(tuple(f for f, _ in ordered), merged)]


def _with_chain_laterals(expected: dict, candidates: list) -> list:
    """Union the several cylinders or cones of one line-chain ``.lateral``.

    A pipe along an open line chain is one name over several
    distinct laterals (D1: one name may own several faces) —
    cylinders when the section is constant, cones when it tapers.
    They are *not* seam-split pieces of one surface — the axes
    differ — so ``seam_split_groups`` leaves them as separate
    candidates. Scoring the first segment alone then leaves the
    others unbound, and scoring every segment as a min() makes
    the two faces a gap-0 tie.

    When the prediction carries ``chain_segments`` (two or more
    cylinders or cones), each segment claims its own best
    confident face and those faces become one candidate.
    Synthetic attrs are the first segment (the prediction's
    top-level kind) so the scorer still sees a cylinder or a
    cone, never a plane. Plane-phantom 0 is untouched: this
    path does not fire for a plane prediction and does not
    emit one.
    """
    segments = expected.get('chain_segments')
    if not segments or len(segments) < 2:
        return candidates
    if expected.get('kind') == 'plane':
        return candidates

    owned = []
    seen: set = set()
    for seg in segments:
        if seg.get('kind') == 'plane':
            continue
        scores = _finite_scores(
            seg, candidates, span_term=None,
            limit=ABS_THRESHOLD + GAP_THRESHOLD)
        if not scores:
            continue
        scores.sort(key=lambda t: t[0])
        best_s, best_faces, best_attrs = scores[0]
        if best_s > ABS_THRESHOLD:
            continue
        runner_s = scores[1][0] if len(scores) > 1 else float('inf')
        if runner_s - best_s < GAP_THRESHOLD and runner_s != float('inf'):
            continue
        for face in best_faces:
            if id(face) in seen:
                continue
            seen.add(id(face))
            owned.append((face, best_attrs))
    if len(owned) < 2:
        return candidates

    others = []
    for faces, attrs in candidates:
        if any(id(face) in seen for face in faces):
            continue
        others.append((faces, attrs))
    ordered = _representative_first(owned)
    synth = dict(segments[0])
    synth.pop('chain_segments', None)
    return others + [(tuple(face for face, _ in ordered), synth)]


def _with_shell_inners(expected: dict, candidates: list) -> list:
    """Union the several offset faces of one shell ``.inner``.

    A lone-extrude shell names one ``.inner`` over every cavity
    face (D1: one name may own several faces) — offset planes
    on a polygonal host, or a cylinder plus inner caps on a
    closed hollow. They are *not* seam-split pieces of one
    surface, so ``seam_split_groups`` leaves them as separate
    candidates. Scoring the first segment alone then leaves
    the others unbound, and scoring every segment as a min()
    makes two parallel inners a gap-0 tie.

    When the prediction carries ``shell_inner_segments`` (two
    or more planes and/or cylinders), each segment claims its
    own best confident face and those faces become one
    candidate. Synthetic attrs are the first segment so the
    scorer still sees a plane or a cylinder. A pipe (one
    inner cylinder) has no list and does not take this path.
    """
    segments = expected.get('shell_inner_segments')
    if not segments or len(segments) < 2:
        return candidates

    owned = []
    seen: set = set()
    for seg in segments:
        if seg.get('kind') not in ('plane', 'cylinder'):
            continue
        scores = _finite_scores(
            seg, candidates, span_term=None,
            limit=ABS_THRESHOLD + GAP_THRESHOLD)
        if not scores:
            continue
        scores.sort(key=lambda t: t[0])
        best_s, best_faces, best_attrs = scores[0]
        if best_s > ABS_THRESHOLD:
            continue
        runner_s = scores[1][0] if len(scores) > 1 else float('inf')
        if runner_s - best_s < GAP_THRESHOLD and runner_s != float('inf'):
            continue
        for face in best_faces:
            if id(face) in seen:
                continue
            seen.add(id(face))
            owned.append((face, best_attrs))
    if len(owned) < 2:
        return candidates

    others = []
    for faces, attrs in candidates:
        if any(id(face) in seen for face in faces):
            continue
        others.append((faces, attrs))
    ordered = _representative_first(owned)
    synth = dict(segments[0])
    synth.pop('shell_inner_segments', None)
    return others + [(tuple(face for face, _ in ordered), synth)]


def _with_canal_laterals(expected: dict, candidates: list) -> list:
    """Union the ``other`` / ``canal`` / ``bspline_surface`` pieces.

    MakePipeShell leaves a taper along an arc as a BSpline
    (``other``, or Wave 162 ``bspline_surface``, or Wave 163
    ``canal``), sometimes split at a seam. Scoring each piece
    against the predicted AABB can gap-0 them. The pieces whose
    bbox sits on the canal become one candidate, with the
    prediction's own canal attrs so the scorer sees a canal,
    never a plane or a torus. Plane-phantom 0 is untouched:
    this path does not fire for a plane and does not emit one.
    """
    if expected.get('kind') != 'canal':
        return candidates
    # OCC's Bnd_Box is a loose fit; give the predicted pipe the
    # same slack plus a millimetre so a seam-split piece still
    # sits inside. Scoring still uses the tighter AABB.
    pred = _canal_aabb(expected, pad=BBOX_PAD_MM + 1.0)
    if pred is None:
        return candidates

    owned = []
    others = []
    seen: set = set()
    for faces, attrs in candidates:
        if attrs.get('kind') not in ('canal', 'other', 'bspline_surface'):
            others.append((faces, attrs))
            continue
        s = score_match(expected, attrs)
        if s == float('inf') or s > ABS_THRESHOLD:
            others.append((faces, attrs))
            continue
        bbox = attrs.get('bbox')
        if bbox and len(bbox) == 6 and _bbox_contained(bbox, pred):
            for face in faces:
                if id(face) in seen:
                    continue
                seen.add(id(face))
                owned.append((face, attrs))
            continue
        others.append((faces, attrs))
    if not owned:
        return candidates

    ordered = _representative_first(owned)
    synth = dict(expected)
    synth.pop('chain_segments', None)
    return others + [(tuple(face for face, _ in ordered), synth)]


def _with_pipe_laterals(expected: dict, candidates: list) -> list:
    """Union the ``other`` / ``pipe`` / ``bspline_surface`` pieces.

    MakePipeShell leaves a circular-section pipe along a
    non-circular spine as a BSpline (``other``, or Wave
    162 ``bspline_surface``, or Wave 164 ``pipe``),
    sometimes split at a seam. Scoring each piece against
    the predicted AABB can gap-0 them. The pieces whose
    bbox sits on the pipe become one candidate, with the
    prediction's own pipe attrs so the scorer sees a pipe,
    never a plane, a canal, or a torus. Plane-phantom 0
    is untouched: this path does not fire for a plane and
    does not emit one.
    """
    if expected.get('kind') != 'pipe':
        return candidates
    pred = _pipe_aabb(expected, pad=BBOX_PAD_MM + 1.0)
    if pred is None:
        return candidates

    owned = []
    others = []
    seen: set = set()
    for faces, attrs in candidates:
        if attrs.get('kind') not in ('pipe', 'other', 'bspline_surface'):
            others.append((faces, attrs))
            continue
        s = score_match(expected, attrs)
        if s == float('inf') or s > ABS_THRESHOLD:
            others.append((faces, attrs))
            continue
        bbox = attrs.get('bbox')
        if bbox and len(bbox) == 6 and _bbox_contained(bbox, pred):
            for face in faces:
                if id(face) in seen:
                    continue
                seen.add(id(face))
                owned.append((face, attrs))
            continue
        others.append((faces, attrs))
    if not owned:
        return candidates

    ordered = _representative_first(owned)
    synth = dict(expected)
    synth.pop('chain_segments', None)
    return others + [(tuple(face for face, _ in ordered), synth)]


def _with_loft_laterals(expected: dict, candidates: list) -> list:
    """Union the ``other`` / ``loft`` / ``bspline_surface`` pieces.

    ThruSections leaves an elliptical-section loft as a
    BSpline (``other``, or Wave 162 ``bspline_surface``,
    or Wave 165 ``loft``), sometimes split at a seam.
    Scoring each piece against the predicted AABB can
    gap-0 them. The pieces whose bbox sits on the loft
    become one candidate, with the prediction's own loft
    attrs so the scorer sees a loft, never a plane, a
    pipe, or a canal. Plane-phantom 0 is untouched: this
    path does not fire for a plane and does not emit one.
    """
    if expected.get('kind') != 'loft':
        return candidates
    pred = _loft_aabb(expected, pad=BBOX_PAD_MM + 1.0)
    if pred is None:
        return candidates

    owned = []
    others = []
    seen: set = set()
    for faces, attrs in candidates:
        if attrs.get('kind') not in ('loft', 'other', 'bspline_surface'):
            others.append((faces, attrs))
            continue
        s = score_match(expected, attrs)
        if s == float('inf') or s > ABS_THRESHOLD:
            others.append((faces, attrs))
            continue
        bbox = attrs.get('bbox')
        if bbox and len(bbox) == 6 and _bbox_contained(bbox, pred):
            for face in faces:
                if id(face) in seen:
                    continue
                seen.add(id(face))
                owned.append((face, attrs))
            continue
        others.append((faces, attrs))
    if not owned:
        return candidates

    ordered = _representative_first(owned)
    synth = dict(expected)
    synth.pop('chain_segments', None)
    return others + [(tuple(face for face, _ in ordered), synth)]


def _on_predicted_plane(expected: dict, actual: dict,
                        pos_tol: float = 1e-3) -> bool:
    """True when ``actual`` is the same infinite plane as ``expected``."""
    if actual.get('kind') != 'plane':
        return False
    e_n = expected.get('normal')
    a_n = actual.get('normal')
    if e_n is None or a_n is None:
        return False
    if abs(sum(e * a for e, a in zip(e_n, a_n))) < AXIS_PARALLEL_DOT:
        return False
    ep = expected.get('point')
    ap = actual.get('point')
    if ep is None or ap is None:
        return False
    offset = tuple(e - a for e, a in zip(ep, ap))
    perp = abs(sum(c * n for c, n in zip(offset, a_n)))
    return perp <= pos_tol


def _predicted_circle_aabb(point, normal, radius,
                           pad: float = BBOX_PAD_MM) -> tuple:
    """World AABB of a circle of ``radius`` on the plane ``(point, normal)``.

    Half-extent along world axis *i* is ``radius * sqrt(1 - n_i²)``:
    a Z-normal disc spans ``±radius`` in X and Y and nothing in Z.
    ``pad`` is the same slack the on-face bbox test already uses.
    """
    half = [radius * math.sqrt(max(0.0, 1.0 - n * n)) + pad for n in normal]
    return (
        point[0] - half[0], point[1] - half[1], point[2] - half[2],
        point[0] + half[0], point[1] + half[1], point[2] + half[2],
    )


def _bbox_contained(inner, outer) -> bool:
    """True when ``inner`` sits inside ``outer`` on every axis."""
    return all(inner[i] >= outer[i] for i in range(3)) and all(
        inner[i + 3] <= outer[i + 3] for i in range(3))


def _candidates(occ_faces_with_attrs: list, groups: list) -> list:
    """``[(faces, attrs)]`` — one entry per *surface*, not per face.

    Ungrouped faces come through as 1-tuples with their own attrs.
    A group comes through once, with its faces ordered representative
    first and with merged attrs.
    """
    if not groups:
        return [((occ_face,), attrs) for occ_face, attrs in occ_faces_with_attrs]

    # Tuples, so a group can key the seen-set below whether the caller
    # handed us tuples or lists.
    in_group: dict = {}
    for group in (tuple(g) for g in groups):
        for index in group:
            in_group[index] = group

    out: list = []
    seen: set = set()
    for index, (occ_face, attrs) in enumerate(occ_faces_with_attrs):
        group = in_group.get(index)
        if group is None:
            out.append(((occ_face,), attrs))
            continue
        if group in seen:
            continue
        seen.add(group)
        members = [occ_faces_with_attrs[i] for i in group]
        order = _representative_first(members)
        out.append((tuple(f for f, _ in order),
                    _merged_attrs([a for _, a in order])))
    return out


def _representative_first(members: list) -> list:
    """``members``, largest piece first.

    "Largest" is the bounding-box diagonal, which for a split cylinder
    is the piece that spans the most of it. The representative is what
    a 1:1 caller sees, so it should be the piece that best stands for
    the surface — the quarter-arc left over beside a keyway is a poor
    answer to "where is the bore".

    Ties do **not** keep input order until the geometry keys are
    equal. The remaining keys are the rounded bbox, the rounded
    anchor, kind, the rounded axis or normal, then the face's
    input index. Reversing the input list must not change the
    representative when those geometry keys differ.
    """
    def _key(item):
        index, (_, attrs) = item
        bbox = attrs.get('bbox')
        if bbox and len(bbox) == 6:
            diag = math.dist(bbox[:3], bbox[3:])
            box = tuple(round(float(c), 6) for c in bbox)
        else:
            diag = 0.0
            box = ()
        point = attrs.get('point')
        pt = (tuple(round(float(c), 6) for c in point)
              if point is not None else ())
        kind = str(attrs.get('kind') or '')
        axis = attrs.get('axis') or attrs.get('normal')
        ax = (tuple(round(float(c), 6) for c in axis)
              if axis is not None else ())
        return (-diag, box, pt, kind, ax, index)

    return [entry for _, entry in sorted(enumerate(members), key=_key)]


def _merged_attrs(ordered_attrs: list) -> dict:
    """The representative's attrs, with the group's whole extent.

    Surface parameters — radius, axis, apex — are shared by definition:
    that is what put these faces in one group. What is *not* shared is
    how much of the surface each piece covers, so the bbox is unioned
    and any axial extent is dropped rather than left describing one
    piece. Dropped, not summed: the pieces of a circumferential split
    span the same axial range, so summing would double it, and the
    scorer treats a missing extent as "no opinion" already.
    """
    merged = dict(ordered_attrs[0])
    merged.pop('extent', None)

    boxes = [a['bbox'] for a in ordered_attrs if a.get('bbox')]
    if boxes:
        merged['bbox'] = tuple(
            [min(b[i] for b in boxes) for i in range(3)]
            + [max(b[i + 3] for b in boxes) for i in range(3)]
        )
    return merged
