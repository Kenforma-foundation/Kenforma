"""
kenforma.drawing.binding.solid_probe
====================================
Questions about a cut that only the built solid can answer.

``expected.py`` predicts from the feature tree and never imports OCC,
which is right: a prediction is what the part *says* a face should be,
and deriving it from the geometry it is about to be matched against
would make the match vacuous. But one question in that module is
genuinely not answerable from the tree — **does a cut break through its
material?** A cut whose floor breaks out merges into the host's far
surface and is not a separate OCC face, so predicting a floor there
offers the matcher a face that does not exist.

``_cut_extrude_attrs`` answers it with three sufficient conditions: the
cut's depth equals some prior extrude's depth, a prior revolve's
profile at the cut's own radius is fully covered by the cut, or a
symmetric cut covers every extrude host under its footprint. When
any of those fires the cut does go through, and the prediction is
``nonexistent``. What the tree still cannot see is a mixed-host
case it refuses rather than guesses at.

This module is the complete test, for callers that have the solid:
probe just past the predicted floor and ask OCC whether there is
material there. ``refine_cut_floors`` applies it, and only ever turns a
predicted floor into ``nonexistent`` — never the reverse. So the two
tests are not two definitions of one thing that can drift apart; the
cheap one is a sufficient condition and this one is the whole answer,
and ``TestRefinementOnlyEverRemoves`` in
``tests/test_drawing_binding_through_cut_occ.py`` holds that relation
down, per part.

**Why probing beyond the floor is the right question.** A blind cut
leaves material under its floor, so a point just past the floor is
inside the solid. A through cut leaves nothing: the point is outside,
whether the cut stopped exactly at the far surface, over-pierced it, or
ran out into a void the part already had. The three cases the depth
heuristic gets wrong all give the same answer here, and the probe never
has to know which one it is looking at.

**Why several points and not one.** A floor is not always a disc around
its own anchor. ``sae_manifold``'s counterbore floor is an annular
shoulder with a through-hole down its middle, so the anchor — the
profile's centre — has nothing behind it while the floor it names is
right there and binds. Probing the anchor alone got that part wrong,
and the fix is to sample across the footprint the prediction carries
and take *any* material as proof the floor exists. That is also the
right reading of the question: a slot that runs off the edge of its
material still has a floor over the part of its footprint that did not
break through.

A global reach test — comparing the cut's depth against the part's
overall extent along the same axis — was tried in an earlier round and
rejected: a bolt hole at r = 95 mm passes through a 23.9 mm disc while
the part as a whole is 39.7 mm deep along that axis, so a part-level
comparison calls a blind cut a through cut. The thickness that matters
is the one *under the cut's own footprint*, which is what probing at the
floor's own point measures.
"""

from __future__ import annotations

import math


#: How far past the predicted floor to look for material, in mm.
#:
#: One micron: far enough past OCC's own tolerances that a point inside
#: the material classifies as inside rather than as on the boundary,
#: and small enough that the only geometry it can misread is a floor
#: with under a micron of material beneath it — which is a degenerate
#: cut, not a part anyone machines. It does not need to be tuned to the
#: overshoot it detects: the flanges over-pierce by 2.54 mm, four
#: thousand times this.
PROBE_DISTANCE_MM = 1e-3

#: Tolerance handed to ``BRepClass3d_SolidClassifier``. OCC's default
#: modelling precision; the probe distance is what provides the margin,
#: so this stays at the value the rest of the pipeline builds with.
CLASSIFIER_TOLERANCE_MM = 1e-7

#: Where to sample across the floor's footprint, as fractions of the
#: radius the prediction carries. The anchor itself, then two rings.
#:
#: The rings are what find an annular floor whose centre is over a
#: hole. They stop well short of 1.0 because the footprint is the
#: distance to the profile's nearest point, and a sample landing on the
#: cut's own wall would be answering a question about the wall.
FOOTPRINT_SAMPLE_FRACTIONS = (0.0, 0.5, 0.85)

#: How many directions to sample each non-zero ring in. Four is enough
#: to catch an annulus from any orientation and cheap enough that the
#: whole probe is nine classifier queries per predicted floor.
FOOTPRINT_SAMPLE_DIRECTIONS = 4


def refine_cut_floors(named_faces_with_expected: list, solid) -> list:
    """``[(NamedFace, attrs)]`` with phantom cut floors reclassified.

    Every predicted cut floor is probed against ``solid``; the ones with
    no material behind them become ``nonexistent`` with a reason saying
    the probe found none. Everything else — every other suffix, every
    other feature kind, and every floor that really is one — comes back
    untouched and identical.

    ``solid`` is the compound the evaluator built for this part. Passing
    the *final* solid is correct even though the cut has already been
    subtracted from it: the question is about the material beyond the
    floor, which the cut did not remove.

    Degrades to the input unchanged if OCC is missing or the compound
    holds nothing classifiable, so a caller need not guard the call.
    """
    probe = _material_probe(solid)
    if probe is None:
        return list(named_faces_with_expected)

    refined = []
    for named_face, attrs in named_faces_with_expected:
        if attrs.get('cut_floor') and not _floor_has_material_behind(attrs, probe):
            attrs = {
                'kind': 'nonexistent',
                # Deliberately free of coordinates. The audit tallies
                # these reasons, and a string carrying the floor's own
                # position is unique per face, so every phantom floor
                # would be its own one-line category instead of the 23
                # they are. The identifier says which face; the part
                # says where to re-probe.
                'reason': ('the solid has no material behind the predicted '
                           'floor, anywhere across its footprint, so the '
                           'floor is not a face: the cut broke out of its '
                           'material'),
            }
        refined.append((named_face, attrs))
    return refined


def _floor_has_material_behind(attrs, probe) -> bool:
    """Is there solid a probe-step past any part of this floor?

    A floor's normal points back out of the cut — away from the material
    the cut did not remove — so stepping *against* the normal is
    stepping into whatever is behind the floor. That step is taken at
    each sample across the footprint, and one hit is enough: a floor
    exists if any of it does.
    """
    point = attrs.get('point')
    normal = attrs.get('normal')
    if point is None or normal is None:
        return True          # not a floor we can probe; leave it alone

    step = tuple(-n * PROBE_DISTANCE_MM for n in normal)
    return any(probe(tuple(s + d for s, d in zip(sample, step)))
               for sample in _footprint_samples(point, normal,
                                                attrs.get('footprint')))


def _footprint_samples(point, normal, footprint):
    """The floor's anchor, then rings of points around it in its plane.

    Yields the anchor alone when the prediction carries no footprint,
    which is what a prediction written before this existed looks like.
    """
    yield tuple(point)
    if not footprint:
        return

    u, v = _in_plane_basis(normal)
    for fraction in FOOTPRINT_SAMPLE_FRACTIONS:
        if fraction == 0.0:
            continue
        radius = fraction * footprint
        for k in range(FOOTPRINT_SAMPLE_DIRECTIONS):
            angle = 2.0 * math.pi * k / FOOTPRINT_SAMPLE_DIRECTIONS
            du, dv = radius * math.cos(angle), radius * math.sin(angle)
            yield tuple(p + du * a + dv * b
                        for p, a, b in zip(point, u, v))


def _in_plane_basis(normal):
    """Two perpendicular unit vectors spanning the plane of ``normal``.

    The seed is whichever axis the normal leans on least, so the cross
    product is never near-degenerate. Which way the basis points does
    not matter: the samples form a ring, and a ring has no orientation.
    """
    length = math.sqrt(sum(c * c for c in normal)) or 1.0
    n = tuple(c / length for c in normal)

    axis = min(range(3), key=lambda i: abs(n[i]))
    seed = tuple(1.0 if i == axis else 0.0 for i in range(3))

    u = _cross(n, seed)
    u_len = math.sqrt(sum(c * c for c in u)) or 1.0
    u = tuple(c / u_len for c in u)
    return u, _cross(n, u)


def _cross(a, b):
    return (a[1] * b[2] - a[2] * b[1],
            a[2] * b[0] - a[0] * b[2],
            a[0] * b[1] - a[1] * b[0])


def _material_probe(solid):
    """A ``point -> bool`` closure over ``solid``, or None if unusable.

    One ``BRepClass3d_SolidClassifier`` per solid in the compound, built
    once and reused: constructing one walks the whole shape, and a part
    with 167 faces is probed once per predicted floor.

    A compound of several solids is classified as their union — a point
    inside any of them is in material — which is what a part assembled
    by fusing bodies needs.
    """
    try:
        from OCC.Core.BRepClass3d import BRepClass3d_SolidClassifier
        from OCC.Core.TopAbs import TopAbs_IN, TopAbs_ON, TopAbs_SOLID
        from OCC.Core.TopExp import TopExp_Explorer
        from OCC.Core.gp import gp_Pnt
    except ImportError:                       # pragma: no cover — no OCC
        return None

    classifiers = []
    try:
        explorer = TopExp_Explorer(solid, TopAbs_SOLID)
        while explorer.More():
            classifiers.append(BRepClass3d_SolidClassifier(explorer.Current()))
            explorer.Next()
    except Exception:                         # noqa: BLE001
        # Anything that is not a shape OCC will walk — None, a part
        # that did not build, a compound of loose faces. The render
        # path calls this unguarded on whatever the evaluator returned,
        # and a binding pass that predicts a few phantom floors is a
        # far better outcome there than a traceback out of a drawing.
        return None
    if not classifiers:
        return None

    inside = (TopAbs_IN, TopAbs_ON)

    def probe(point) -> bool:
        pnt = gp_Pnt(*(float(c) for c in point))
        for classifier in classifiers:
            classifier.Perform(pnt, CLASSIFIER_TOLERANCE_MM)
            if classifier.State() in inside:
                return True
        return False

    return probe
