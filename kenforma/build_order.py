"""
Build-order analyzer.

Walks a Part's feature list and reports a cut followed by an additive
feature that back-fills it: the later solid does nothing but occupy the
cavity (it lies strictly inside the cut, or it blankets the cut's
profile). That is the silent failure this checker exists for — a plug
extruded into a hole that was supposed to stay open.

A later solid that only *meets* the cut, or that crosses out of it, is
not that failure. A baffle or a shelf built into a bore has to follow
the bore or the bore erases it, and the bore's axis-aligned box is the
square around the circle, so a shelf that ends on the cylinder wall
sits inside the square while still being the wall's own insert. The
overlap test is against the cut's real profile (a circle, when the cut
is one), not against that square. Two concentric circles are a ring.
The ring covers the hole when its outer circle lies strictly inside
the cut, the same refill as a solid disc, or blankets the cut the
way a solid disc would and its inner circle is too small to leave
that hole clear. A tube that only touches the wall is not strictly
inside. A collar whose bore contains the cut does not warn.

A fillet or chamfer belongs after every feature that meets the seam
it rounds. A later feature that misses the seam does not change that
edge, so it is not a warning; a later feature that reaches the seam,
or whose extent cannot be bounded, is. The reach test is the
viewport's, in ``kenforma.geometry.rounding_reach``.

A cut whose depth is ``up_to`` another face stores no ``depth_si``.
The sweep is zero-thick, and this checker does not test it. Bounding
an ``up_to`` cut is still open; the omission predates the profile test.

Strictly inside a circular cut means clear of the wall by
``_OVERLAP_EPS_SI`` (one micrometre). A boss that only touches the
wall is not a plug and does not warn.

A warning is emitted as a string per offending pair; the runner appends
these to RunResult.warnings.
"""

from __future__ import annotations

import math
from typing import Optional, TYPE_CHECKING

if TYPE_CHECKING:
    from kenforma.part import Part, FeatureNode


# ── Feature classification ────────────────────────────────────────────────────
#
# Kinds that ADD material to the part:
_ADDITIVE_KINDS = frozenset({
    'extrude',
    'union',
    'smooth_union',
    # sweep and revolve are additive UNLESS params['hollow'] is True
    # (the cut_sweep / cut_revolve forms). Handled below.
})

# Kinds that REMOVE material:
_SUBTRACTIVE_KINDS = frozenset({
    'cut_extrude',
    'difference',
})

# Kinds whose semantics depend on the source feature (pattern, mirror) —
# they copy whatever they reference. Treated as ambiguous for now.
_STRUCTURAL_KINDS = frozenset({
    'pattern_linear', 'pattern_circular', 'mirror',
    'intersection',
})

# Kinds that reshape edges of an existing solid rather than adding or
# removing bulk material. These belong after every feature that meets
# the seam they round — see ``_check_rounding_is_last``.
_ROUNDING_KINDS = frozenset({
    'fillet', 'fillet_variable', 'chamfer',
})


def _is_additive(feature: 'FeatureNode') -> bool:
    """True iff this feature adds material to the current solid."""
    kind = feature.kind
    if kind in _ADDITIVE_KINDS:
        return True
    if kind in ('sweep', 'revolve'):
        # cut_sweep / cut_revolve mark themselves with hollow=True
        return not bool((feature.params or {}).get('hollow', False))
    return False


def _is_subtractive(feature: 'FeatureNode') -> bool:
    """True iff this feature removes material from the current solid."""
    kind = feature.kind
    if kind in _SUBTRACTIVE_KINDS:
        return True
    if kind in ('sweep', 'revolve'):
        return bool((feature.params or {}).get('hollow', False))
    return False


# ── Bbox overlap ──────────────────────────────────────────────────────────────

# Tolerance in metres for treating two bboxes as "overlapping". Two AABBs
# that share an edge or face are not considered overlapping — only when
# their interiors interpenetrate by at least this much.
#
# Set to 1 micron — small enough to catch real cut-fill bugs (a 1 mm wide
# cut filled by a 1 mm wide additive overlaps by 1 mm = 1000 microns of
# interior) and large enough to ignore numerical jitter at feature
# boundaries where features legitimately abut.
_OVERLAP_EPS_SI = 1e-6   # 1 micron

# Same concentric test as ``_resolve_annular_profile``: a pair of
# circles this close is one annulus, not two discs judged in
# authoring order.
_CONCENTRIC_TOL_SI = 1e-9

# Tilted circles are sampled. Eight points leave a bulge of about
# 7.6% of the radius past the octagon (the chord at 22.5°); sixteen
# brings that under 2%.
_CIRCLE_SAMPLES = 16


def _bboxes_overlap(
    bb1: tuple[tuple[float, float, float], tuple[float, float, float]],
    bb2: tuple[tuple[float, float, float], tuple[float, float, float]],
    eps: float = _OVERLAP_EPS_SI,
) -> bool:
    """True iff the two AABBs' interiors interpenetrate by at least eps."""
    (lo1, hi1) = bb1
    (lo2, hi2) = bb2
    for i in range(3):
        # No overlap if one is entirely to one side of the other,
        # within eps tolerance.
        if hi1[i] <= lo2[i] + eps:
            return False
        if hi2[i] <= lo1[i] + eps:
            return False
    return True


# ── Public API ────────────────────────────────────────────────────────────────

def check_build_order(part: 'Part') -> list[str]:
    """
    Walk the part's active feature list and return a warning string for
    each cut that a later additive feature back-fills.

    Also returns a warning for each fillet or chamfer followed by a
    feature that reaches the rounded seam. See
    :func:`_check_rounding_is_last`.

    Returns
    -------
    list[str]
        Empty if the build order is fine. One warning per cut that a
        later additive plug or blanket refills, plus one per rounding
        a later feature reaches.

    Notes
    -----
    Only the part's *active* features are considered (suppressed and
    rolled-back features are skipped). The cut/add check ignores
    patterns, mirrors, and explicit boolean operations (union/
    difference/intersection) since their semantics depend on the
    source feature.
    """
    from kenforma.part._part_bbox_helpers import feature_bbox_memo_scope
    from kenforma.part.feature_names import duplicate_feature_name_messages

    # Repeated names are legal. They are still a finding: each name,
    # every feature that carries it, and its position in the list.
    # A part whose names are all unique adds nothing, so the list
    # this function returns for those parts is unchanged.
    warnings: list[str] = list(duplicate_feature_name_messages(part))

    with feature_bbox_memo_scope(part):
        # Pre-compute bboxes once per feature so we don't recompute O(n) times.
        feats = list(part.active_features)
        bboxes: list[Optional[tuple]] = []
        for f in feats:
            try:
                bb = part.feature_bbox_si(f, include_subtractive=True)
            except (AttributeError, ValueError, TypeError):
                # If bbox computation fails for any reason, conservatively
                # treat the feature as having no bbox — no warnings can be
                # made about it, but the check continues for other features.
                bb = None
            bboxes.append(bb)

        # One sketch index and one profile read per feature. Doing that
        # inside the pair loop re-scans the tree for every cut/add pair.
        sketch_index = _sketch_index(part)
        shapes = [_analyze_feature(f, sketch_index) for f in feats]

        for i, fi in enumerate(feats):
            if not _is_subtractive(fi):
                continue
            bi = bboxes[i]
            if bi is None:
                continue

            # Scan later features in list order
            for j in range(i + 1, len(feats)):
                fj = feats[j]
                if not _is_additive(fj):
                    continue
                bj = bboxes[j]
                if bj is None:
                    continue
                if _refills_cut(shapes[i], shapes[j], bi, bj):
                    warnings.append(
                        f"Build order: '{fi.name}' (cut) is followed by "
                        f"'{fj.name}' (additive) whose volume intersects the "
                        f"cut. The additive feature will fill the cavity. "
                        f"Move '{fj.name}' before '{fi.name}' if the cut "
                        f"should remain open."
                    )

        warnings.extend(_check_rounding_is_last(part, feats))
    return warnings


def _rounding_reach_si(feature) -> float:
    """Metres the seam check uses.

    A fillet with ``sets`` and no single ``radius_si`` reaches as far
    as its largest set. A chamfer's reach down the extrude is the
    lateral setback: ``distance2``, or ``distance·tan(angle)``, or
    ``distance`` when ``flip`` puts that setback on the side.
    """
    params = feature.params or {}
    if feature.kind in ('fillet', 'fillet_variable'):
        radii = []
        if params.get('radius_si'):
            radii.append(float(params['radius_si']))
        end = params.get('radius_end_si')
        if end is not None:
            radii.append(float(end))
        for group in params.get('sets') or ():
            if group.get('radius_si'):
                radii.append(float(group['radius_si']))
        for station in params.get('radii') or ():
            if isinstance(station, (list, tuple)) and len(station) >= 2:
                radii.append(float(station[1]))
        return max(radii) if radii else 0.0
    d1 = float(params.get('distance_si') or 0.0)
    if params.get('distance2_si') is not None:
        d2 = float(params['distance2_si'])
    elif params.get('angle_rad') is not None:
        d2 = d1 * math.tan(float(params['angle_rad']))
    else:
        d2 = d1
    if params.get('flip'):
        return d1
    return d2


def _check_rounding_is_last(part, feats: list) -> list[str]:
    """Warn when a later feature reaches a fillet or chamfer's seam.

    K1's outline, §7: *"Fillets are last. A fillet applied before a cut
    that crosses it produces a different (and usually wrong) solid, and
    the build-order checker should say so."* A cut that misses the
    rounded edge does not do that, and neither does a boss that never
    touches the part. The test is the viewport's seam test
    (``kenforma.geometry.rounding_reach``): within the rounding's own
    radius of the host's cap edge, in z and in xy. A feature whose
    extent cannot be bounded counts as reaching, same as the viewport.

    One warning per rounding, naming the first feature that reaches,
    because the remedy does not change with the count: move the
    rounding after it.
    """
    from kenforma.geometry.rounding_reach import seam_offenders, sketch_map_of
    from kenforma.geometry.rounding_select import rounding_face_id
    from kenforma.part.feature_names import lookup_face_source, split_selector

    warnings: list[str] = []
    sketch_map = sketch_map_of(part)
    for index, feature in enumerate(feats):
        if feature.kind not in _ROUNDING_KINDS:
            continue
        # The author has already said the features after this rounding
        # are meant to meet the seam. The castle inlet chamfer is that
        # case: the crenels cut the rim, and that is the order the
        # viewport can draw.
        if (feature.params or {}).get('later_features_ok'):
            continue
        later = [other for other in feats[index + 1:]
                 if other.kind != 'sketch']
        if not later:
            continue
        params = feature.params or {}
        face_id = rounding_face_id(params)
        selector = face_id or params.get('selector') or ''
        host_name, suffix = split_selector(str(selector))
        host = lookup_face_source(part, host_name)
        size = _rounding_reach_si(feature)
        if (host is None or host.kind != 'extrude'
                or suffix not in ('top', 'bottom')):
            # The seam cannot be placed. A later feature cannot be shown
            # clear of it, so it counts as reaching.
            offenders = [(later[0], 'cannot be shown to clear the seam')]
            extra = [item for item in later[1:]
                     if _is_additive(item) or _is_subtractive(item)]
            offenders.extend((item, '') for item in extra)
        else:
            offenders = seam_offenders(
                part, feature, host, later, suffix,
                float(size or 0.0), sketch_map)
            # An unbounded host is reported as the host itself, which
            # stands before this rounding. Name the later features: none
            # of them can be shown clear of a seam that has no box.
            if offenders and offenders[0][0] is host:
                offenders = [(item, offenders[0][1]) for item in later
                             if item.kind not in _ROUNDING_KINDS]
        if not offenders:
            continue
        first = offenders[0][0]
        tail = ('' if len(offenders) == 1
                else f" (and {len(offenders) - 1} more after it)")
        warnings.append(
            f"Build order: '{feature.name}' ({feature.kind}) is followed by "
            f"'{first.name}'{tail}, which changes the solid the "
            f"{feature.kind} was applied to. Rounding belongs last — move "
            f"'{feature.name}' after '{first.name}', or the {feature.kind} "
            f"will be cut away or reshaped by what comes after it."
        )
    return warnings


def _refills_cut(cut_shape, add_shape, bb_cut, bb_add) -> bool:
    """True when ``add`` back-fills ``cut`` rather than sitting in it.

    Boxes have to overlap first — features that miss each other are not
    a refill. A circular cut is then tested as a cylinder. The additive
    refills it when any one of its profiles lies strictly inside that
    cylinder, or blankets the cylinder's profile (a plug the same size
    or larger). A wedge that crosses the wall, or a shelf that only
    meets it, fails both tests: it is the insert the cavity was cut to
    hold.

    A cut this cannot describe (anything other than one circle, a
    tapered draft, a thin wall, an ``up_to`` cut with no ``depth_si``)
    keeps the old box test. So does an additive with a non-construction
    line, arc, ellipse, or curve. Missing a refill was the original
    bug; a box warning on a shape we cannot read is the conservative
    answer. An ``up_to`` cut is not checked: its depth is unset, so the
    sweep is zero-thick and the boxes do not overlap.
    """
    if not _bboxes_overlap(bb_cut, bb_add):
        return False
    if cut_shape is None or cut_shape.cylinder is None:
        return True
    if _bbox_contains(bb_add, bb_cut):
        return True
    if add_shape is None or add_shape.unreadable or not add_shape.profiles:
        return True
    cyl = cut_shape.cylinder
    return any(_profile_plugs(profile, cyl) for profile in add_shape.profiles)


class _CircleSweep:
    """One circular profile extruded along ``axis`` from t=0 at ``center``."""

    __slots__ = ('center', 'radius', 'axis', 't0', 't1')

    def __init__(self, center, radius, axis, t0, t1):
        self.center = center
        self.radius = radius
        self.axis = axis
        self.t0 = t0
        self.t1 = t1


class _ProfileSweep:
    """The prism frame shared by every profile of one extrude."""

    __slots__ = ('origin', 'ax_x', 'ax_y', 'axis', 't0', 't1')

    def __init__(self, origin, ax_x, ax_y, axis, t0, t1):
        self.origin = origin
        self.ax_x = ax_x
        self.ax_y = ax_y
        self.axis = axis
        self.t0 = t0
        self.t1 = t1


class _Profile:
    """One connected profile of an extrude: a disc, an annulus, or a polygon."""

    __slots__ = ('sweep', 'kind', 'circle', 'inner', 'poly')

    def __init__(self, sweep, kind, circle=None, inner=None, poly=None):
        self.sweep = sweep
        self.kind = kind          # 'circle', 'annulus', 'polygon'
        self.circle = circle      # (cx, cy, r) — outer radius for an annulus
        self.inner = inner        # inner radius of an annulus
        self.poly = poly          # [(x, y), ...]


class _FeatureShape:
    """What :func:`_refills_cut` can read off one feature.

    ``cylinder`` is set only for a single non-annular circle. ``unreadable``
    means a non-construction line, arc, ellipse, or curve is present, or
    the extrude is not a straight prism — the caller keeps the box test.
    """

    __slots__ = ('cylinder', 'profiles', 'unreadable')

    def __init__(self, cylinder, profiles, unreadable):
        self.cylinder = cylinder
        self.profiles = profiles
        self.unreadable = unreadable


def _bbox_contains(outer, inner, eps: float = _OVERLAP_EPS_SI) -> bool:
    """True when ``inner`` lies inside ``outer``, boundary included."""
    (olo, ohi) = outer
    (ilo, ihi) = inner
    for i in range(3):
        if ilo[i] < olo[i] - eps:
            return False
        if ihi[i] > ohi[i] + eps:
            return False
    return True


def _dot(a, b) -> float:
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _sketch_index(part):
    """Sketch name and object identity to ``(sketch, plane)``.

    Built once per :func:`check_build_order` call so profile reads do
    not rescan ``part._features`` for every cut/add pair.
    """
    by_name = {}
    by_obj = {}
    for node in part._features:
        if node.kind != 'sketch':
            continue
        sketch = node.params.get('sketch')
        plane = node.params.get('plane_obj')
        by_name[node.name] = (sketch, plane)
        if sketch is not None:
            by_obj[id(sketch)] = (sketch, plane)
    return by_name, by_obj


def _lookup_sketch(feature, index):
    """The sketch object and its plane, or ``(None, None)``."""
    by_name, by_obj = index
    ref = (feature.params or {}).get('sketch')
    if ref is None:
        return None, None
    if isinstance(ref, str):
        return by_name.get(ref, (None, None))
    found = by_obj.get(id(ref))
    if found is not None:
        return found
    return ref, None


def _extrusion(feature, plane_obj):
    """``(frame, axis, t0, t1)`` for a straight extrude, or None.

    ``axis`` is a unit vector. The sweep occupies ``t`` in ``[t0, t1]``
    measured from the sketch plane along ``axis``. Matches
    ``Part.feature_bbox_si``: a negative direction flips the plane
    normal, and ``symmetric`` centres the depth on the plane.
    """
    from kenforma.geometry.sketch_frame import sketch_plane_frame

    params = feature.params or {}
    if params.get('thin') or params.get('draft_si'):
        return None
    frame = sketch_plane_frame(plane_obj) if plane_obj is not None else None
    if frame is None:
        return None
    depth = float(params.get('depth_si') or 0.0)
    if depth <= 0.0:
        return None
    axis = frame.normal
    direction = params.get('direction')
    if direction in ('-Z', '-X', '-Y'):
        axis = (-axis[0], -axis[1], -axis[2])
    if params.get('symmetric'):
        return frame, axis, -depth / 2.0, depth / 2.0
    from kenforma.geometry._propagation import two_sided_depths_si
    pair = two_sided_depths_si(params)
    if pair is not None:
        # ``axis`` is already the signed sketch normal. Two-sided
        # occupies [−d2, +d1] along that axis, not [0, d1+d2].
        d1, d2 = pair
        return frame, axis, -d2, d1
    return frame, axis, 0.0, depth


def _construction_ids(sketch) -> set:
    """Object ids of entities wrapped by ``sk.construction``.

    ``Sketch.circle`` registers the circle before ``construction`` wraps
    it, so the circle stays in ``_circles``. The wrap, not the dict it
    still sits in, is what makes it construction.
    """
    wrapped = set()
    for item in getattr(sketch, '_constructions', {}).values():
        underlying = getattr(item, 'underlying', None)
        if underlying is not None:
            wrapped.add(id(underlying))
    return wrapped


def _real_entities(sketch, attr):
    """Non-construction members of a sketch entity dict."""
    wrapped = _construction_ids(sketch)
    entities = getattr(sketch, attr, None) or {}
    return [entity for entity in entities.values() if id(entity) not in wrapped]


def _readable_profiles(sketch):
    """``(circles, polys)`` or None when the sketch is not a prism profile.

    Construction geometry is skipped. A non-construction line, arc,
    ellipse, or curve is the same disqualification as
    ``_resolve_annular_profile``: the profile is not one this checker
    can read, and the caller keeps the box test. Polylines stay
    readable polygons.
    """
    if (_real_entities(sketch, '_lines')
            or _real_entities(sketch, '_arcs')
            or _real_entities(sketch, '_ellipses')
            or _real_entities(sketch, '_curves')):
        return None
    circles = []
    for circ in _real_entities(sketch, '_circles'):
        circles.append((
            float(circ.center.x), float(circ.center.y), float(circ.radius),
        ))
    polys = []
    for poly in _real_entities(sketch, '_polylines'):
        pts = [(float(x), float(y)) for x, y in poly.points_si]
        if len(pts) >= 3:
            polys.append(pts)
    return circles, polys


def _analyze_feature(feature, index) -> Optional[_FeatureShape]:
    """Profiles of one straight extrude, or an unreadable shape."""
    sketch, plane = _lookup_sketch(feature, index)
    if sketch is None:
        return _FeatureShape(None, [], True)
    extruded = _extrusion(feature, plane)
    if extruded is None:
        return _FeatureShape(None, [], True)
    frame, axis, t0, t1 = extruded
    read = _readable_profiles(sketch)
    if read is None:
        return _FeatureShape(None, [], True)
    circles, polys = read
    sweep = _ProfileSweep(frame.origin, frame.ax_x, frame.ax_y, axis, t0, t1)
    profiles = _connected_profiles(sweep, circles, polys)
    if not profiles:
        return _FeatureShape(None, [], True)
    cylinder = None
    if (len(profiles) == 1 and profiles[0].kind == 'circle'
            and profiles[0].circle[2] > 0.0):
        cx, cy, radius = profiles[0].circle
        center = _sketch_point(sweep, cx, cy, 0.0)
        cylinder = _CircleSweep(center, radius, axis, t0, t1)
    return _FeatureShape(cylinder, profiles, False)


def _connected_profiles(sweep, circles, polys) -> list:
    """One entry per disc, annulus, or polygon.

    Concentric circle pairs are a single annulus. Anything left over
    is its own profile, so a plugging circle that was authored second
    is still tested.
    """
    profiles = []
    pending = list(circles)
    while pending:
        first = pending.pop(0)
        partner = None
        for index, other in enumerate(pending):
            if (abs(first[0] - other[0]) <= _CONCENTRIC_TOL_SI
                    and abs(first[1] - other[1]) <= _CONCENTRIC_TOL_SI):
                partner = pending.pop(index)
                break
        if partner is None:
            profiles.append(_Profile(sweep, 'circle', circle=first))
            continue
        outer, inner = (first, partner) if first[2] >= partner[2] else (partner, first)
        profiles.append(_Profile(
            sweep, 'annulus', circle=outer, inner=inner[2],
        ))
    for poly in polys:
        profiles.append(_Profile(sweep, 'polygon', poly=poly))
    return profiles


def _sketch_point(sweep: _ProfileSweep, x, y, t) -> tuple:
    o, ax, ay, axis = sweep.origin, sweep.ax_x, sweep.ax_y, sweep.axis
    return (
        o[0] + x * ax[0] + y * ay[0] + t * axis[0],
        o[1] + x * ax[1] + y * ay[1] + t * axis[1],
        o[2] + x * ax[2] + y * ay[2] + t * axis[2],
    )


def _cylinder_coords(point, cyl: _CircleSweep):
    """``(along, radial)`` of ``point`` about the cylinder axis."""
    v = (
        point[0] - cyl.center[0],
        point[1] - cyl.center[1],
        point[2] - cyl.center[2],
    )
    along = _dot(v, cyl.axis)
    perp = (
        v[0] - along * cyl.axis[0],
        v[1] - along * cyl.axis[1],
        v[2] - along * cyl.axis[2],
    )
    radial = math.sqrt(perp[0] ** 2 + perp[1] ** 2 + perp[2] ** 2)
    return along, radial


def _in_cylinder(point, cyl: _CircleSweep, *, strict: bool,
                 eps: float = _OVERLAP_EPS_SI) -> bool:
    """Whether ``point`` lies in the finite cylinder.

    ``strict=True`` is the plug test: ``radial < R - eps``, with
    ``eps`` one micrometre. A point on the wall (``radial == R``) is
    not strictly inside, so an off-axis boss that merely touches the
    wall does not warn. A boss two micrometres clear of the wall does.
    """
    along, radial = _cylinder_coords(point, cyl)
    if along < cyl.t0 - eps or along > cyl.t1 + eps:
        return False
    if strict:
        return radial < cyl.radius - eps
    return radial <= cyl.radius + eps


def _axes_parallel(a, b) -> bool:
    return abs(abs(_dot(a, b)) - 1.0) <= 1e-6


def _profile_plugs(profile: _Profile, cyl: _CircleSweep) -> bool:
    """True when this one profile back-fills ``cyl``."""
    if profile.kind == 'annulus':
        return _annulus_plugs(profile, cyl)
    if profile.kind == 'circle':
        return _circle_plugs(profile.sweep, profile.circle, cyl)
    if profile.kind == 'polygon':
        return _polygon_plugs(profile.sweep, profile.poly, cyl)
    return False


def _annulus_plugs(profile: _Profile, cyl: _CircleSweep) -> bool:
    """A concentric pair is a ring, not whichever circle was drawn first.

    The outer circle uses the solid-disc tests. A tube whose outer
    circle lies strictly inside the cut is a plug, the same as a solid
    disc there; touching the wall is not strictly inside. The inner
    bore leaves the cut open when the blanket test says the inner
    circle contains the cut: the hole stays clear, and a collar does
    not warn. The ring warns when the outer covers the cut and the
    inner circle is too small to contain it. A gap-free inner (within
    one micrometre of zero) is the solid disc. A ring whose axis is
    not the cut's cannot be shown clear, so it keeps the box answer.
    """
    outer = profile.circle
    inner_r = profile.inner
    if outer is None or inner_r is None:
        return False
    sweep = profile.sweep
    if inner_r <= _OVERLAP_EPS_SI:
        return _circle_plugs(sweep, outer, cyl)
    if not _axes_parallel(sweep.axis, cyl.axis):
        return True
    if _parallel_circle_inside(sweep, outer, cyl):
        return True
    if not _parallel_circle_blankets(sweep, outer, cyl):
        return False
    inner = (outer[0], outer[1], inner_r)
    return not _parallel_circle_blankets(sweep, inner, cyl)


def _circle_plugs(sweep, circle, cyl: _CircleSweep) -> bool:
    cx, cy, radius = circle
    if radius <= 0.0:
        return False
    if _axes_parallel(sweep.axis, cyl.axis):
        if _parallel_circle_blankets(sweep, circle, cyl):
            return True
        return _parallel_circle_inside(sweep, circle, cyl)
    return _sampled_circle_inside(sweep, circle, cyl)


def _parallel_circle_inside(sweep, circle, cyl) -> bool:
    """Exact radial test. Parallel circles are not sampled."""
    cx, cy, radius = circle
    center = _sketch_point(sweep, cx, cy, 0.0)
    _along, radial = _cylinder_coords(center, cyl)
    # Touching the wall (``radial + radius == R``) is not strictly
    # inside. The one-micrometre gap is the whole margin.
    if radial + radius >= cyl.radius - _OVERLAP_EPS_SI:
        return False
    for t in (sweep.t0, sweep.t1):
        point = _sketch_point(sweep, cx, cy, t)
        if not _in_cylinder(point, cyl, strict=False):
            return False
    return True


def _parallel_circle_blankets(sweep, circle, cyl) -> bool:
    """The additive circle contains the cut circle, and the slabs overlap."""
    cx, cy, radius = circle
    if not _axes_parallel(sweep.axis, cyl.axis):
        return False
    center = _sketch_point(sweep, cx, cy, 0.0)
    _along, radial = _cylinder_coords(center, cyl)
    if radial + cyl.radius > radius + _OVERLAP_EPS_SI:
        return False
    return _slab_overlaps(sweep, cx, cy, cyl)


def _sampled_circle_inside(sweep, circle, cyl) -> bool:
    """Strict containment of a circle whose axis is not the cut's.

    ``_CIRCLE_SAMPLES`` points, at both ends of the sweep. A rim that
    pokes out between an 8-point octagon is outside at 16. This path
    does not fall back to the box: a point outside the cylinder is an
    insert, not a plug.
    """
    cx, cy, radius = circle
    for k in range(_CIRCLE_SAMPLES):
        ang = 2.0 * math.pi * k / _CIRCLE_SAMPLES
        x = cx + radius * math.cos(ang)
        y = cy + radius * math.sin(ang)
        for t in (sweep.t0, sweep.t1):
            if not _in_cylinder(_sketch_point(sweep, x, y, t), cyl, strict=True):
                return False
    return True


def _polygon_plugs(sweep, poly, cyl) -> bool:
    if _polygon_strictly_inside(sweep, poly, cyl):
        return True
    if _axes_parallel(sweep.axis, cyl.axis):
        return _polygon_blankets(sweep, poly, cyl)
    # Not parallel, and not contained. The parallel blanket test does
    # not apply. If the prism's silhouette still covers the cut's disc,
    # fall back to the box answer (warn). A shelf or baffle whose
    # silhouette does not cover the disc is the insert, not that fallback.
    return _silhouette_covers_disc(sweep, poly, cyl)


def _polygon_strictly_inside(sweep, poly, cyl) -> bool:
    """Every prism corner strictly inside the cylinder."""
    for x, y in poly:
        for t in (sweep.t0, sweep.t1):
            if not _in_cylinder(_sketch_point(sweep, x, y, t), cyl, strict=True):
                return False
    return True


def _polygon_blankets(sweep, poly, cyl) -> bool:
    """Parallel polygon covers the cut circle.

    The circle centre is inside the polygon, every edge stays at least
    ``R - eps`` from that centre, and the slabs overlap along the axis.
    """
    if not _axes_parallel(sweep.axis, cyl.axis):
        return False
    cx, cy, _radius = _circle_in_sketch(sweep, cyl)
    if not _point_in_poly(cx, cy, poly):
        return False
    if _min_edge_dist(cx, cy, poly) < cyl.radius - _OVERLAP_EPS_SI:
        return False
    return _slab_overlaps(sweep, cx, cy, cyl)


def _circle_in_sketch(sweep, cyl):
    """Cut-circle centre in the additive's sketch coordinates, and R."""
    # Axes are parallel, so the centre's sketch (x, y) is the radial
    # position and does not depend on t.
    v = (
        cyl.center[0] - sweep.origin[0],
        cyl.center[1] - sweep.origin[1],
        cyl.center[2] - sweep.origin[2],
    )
    return _dot(v, sweep.ax_x), _dot(v, sweep.ax_y), cyl.radius


def _slab_overlaps(sweep, x, y, cyl) -> bool:
    """The two sweeps share more than ``eps`` along the cut axis."""
    ends = []
    for t in (sweep.t0, sweep.t1):
        along, _radial = _cylinder_coords(_sketch_point(sweep, x, y, t), cyl)
        ends.append(along)
    lo, hi = min(ends), max(ends)
    return hi > cyl.t0 + _OVERLAP_EPS_SI and lo < cyl.t1 - _OVERLAP_EPS_SI


def _silhouette_covers_disc(sweep, poly, cyl) -> bool:
    """Box answer for a non-parallel polygon that may cover the disc.

    Project the prism corners onto the plane perpendicular to the cut
    axis. If their convex hull contains the disc and the slabs overlap,
    the polygon cannot be shown to leave the cylinder: warn, which is
    what the overlapping boxes already said. A hull that does not
    contain the disc is a shelf or a baffle, and this returns False.
    """
    world = []
    for x, y in poly:
        for t in (sweep.t0, sweep.t1):
            world.append(_sketch_point(sweep, x, y, t))
    u, v = _perp_basis(cyl.axis)
    flat = []
    alongs = []
    for point in world:
        delta = (
            point[0] - cyl.center[0],
            point[1] - cyl.center[1],
            point[2] - cyl.center[2],
        )
        flat.append((_dot(delta, u), _dot(delta, v)))
        alongs.append(_dot(delta, cyl.axis))
    lo, hi = min(alongs), max(alongs)
    if not (hi > cyl.t0 + _OVERLAP_EPS_SI and lo < cyl.t1 - _OVERLAP_EPS_SI):
        return False
    hull = _convex_hull(flat)
    if len(hull) < 3:
        return False
    if not _point_in_poly(0.0, 0.0, hull):
        return False
    return _min_edge_dist(0.0, 0.0, hull) >= cyl.radius - _OVERLAP_EPS_SI


def _perp_basis(axis):
    """Two unit vectors spanning the plane perpendicular to ``axis``."""
    ax, ay, az = axis
    tmp = (0.0, 0.0, 1.0) if abs(az) < 0.9 else (1.0, 0.0, 0.0)
    ux = ay * tmp[2] - az * tmp[1]
    uy = az * tmp[0] - ax * tmp[2]
    uz = ax * tmp[1] - ay * tmp[0]
    length = math.sqrt(ux * ux + uy * uy + uz * uz)
    u = (ux / length, uy / length, uz / length)
    vx = ay * u[2] - az * u[1]
    vy = az * u[0] - ax * u[2]
    vz = ax * u[1] - ay * u[0]
    return u, (vx, vy, vz)


def _convex_hull(points):
    """Monotone-chain hull, lowest point first, no repeated close."""
    uniq = sorted(set((float(p[0]), float(p[1])) for p in points))
    if len(uniq) <= 2:
        return uniq

    def cross(o, a, b):
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])

    lower = []
    for point in uniq:
        while len(lower) >= 2 and cross(lower[-2], lower[-1], point) <= 0.0:
            lower.pop()
        lower.append(point)
    upper = []
    for point in reversed(uniq):
        while len(upper) >= 2 and cross(upper[-2], upper[-1], point) <= 0.0:
            upper.pop()
        upper.append(point)
    return lower[:-1] + upper[:-1]


def _point_in_poly(x, y, poly, eps: float = _OVERLAP_EPS_SI) -> bool:
    """Even-odd test. A point within ``eps`` of an edge counts as inside."""
    n = len(poly)
    if n < 3:
        return False
    for i in range(n):
        x1, y1 = poly[i]
        x2, y2 = poly[(i + 1) % n]
        if _dist_to_seg(x, y, x1, y1, x2, y2) <= eps:
            return True
    inside = False
    for i in range(n):
        x1, y1 = poly[i]
        x2, y2 = poly[(i + 1) % n]
        if (y1 > y) != (y2 > y):
            denom = y2 - y1
            if denom == 0.0:
                continue
            xinter = x1 + (y - y1) * (x2 - x1) / denom
            if x < xinter:
                inside = not inside
    return inside


def _min_edge_dist(x, y, poly) -> float:
    best = float('inf')
    n = len(poly)
    for i in range(n):
        x1, y1 = poly[i]
        x2, y2 = poly[(i + 1) % n]
        best = min(best, _dist_to_seg(x, y, x1, y1, x2, y2))
    return best


def _dist_to_seg(px, py, x1, y1, x2, y2) -> float:
    dx = x2 - x1
    dy = y2 - y1
    length2 = dx * dx + dy * dy
    if length2 <= 0.0:
        return math.hypot(px - x1, py - y1)
    t = max(0.0, min(1.0, ((px - x1) * dx + (py - y1) * dy) / length2))
    return math.hypot(px - (x1 + t * dx), py - (y1 + t * dy))
