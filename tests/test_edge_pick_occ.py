"""
tests/test_edge_pick_occ.py
===========================
OCC-solid edge pick, pinned on the cases Route 2 got wrong.

``docs/gpu-edge-pick-route2-2026-09-09.md`` measured a CPU
``expected_edges`` predictor against the shipped solids:

* overlapping / boolean-trimmed extrude sides — 26 of 214 faces
  right; the rest confidently named an edge the solid does not have
  (``coffee_mug`` handle welded into the barrel, ``gusset_weldment``
  plates at a tee)
* revolved circular seams — 404 of 1 234 circular starts missed,
  all on revolved surfaces, whose origin follows the revolve profile
  rather than ``gp_Ax2``'s default X

This file does not re-tune that predictor. It asks the solid, via
``EdgeResolver``, and asserts:

1. A point on a real OCC edge returns that edge's ``<face>.edge_<N>``.
2. A point on a Route-2-predicted segment that the solid does not
   carry returns no identifier (silence, not a phantom name).
3. A point on a revolved circle whose start is *not* where
   ``gp_Ax2`` would put it still names the solid's edge.

Requires pythonocc-core. Run with ``pytest -m occ``.
"""

from __future__ import annotations

import collections
import math
from pathlib import Path

import pytest

from kenforma.drawing.binding._frame import (
    extrude_axis,
    lift_point,
    sketch_frame,
)
from kenforma.drawing.binding.expected import (
    _decompose_identifier,
    _profile_points_mm,
)
from kenforma.gpu.edge_pick import (
    DEFAULT_TOLERANCE_M,
    EdgeResolver,
    pick_edge_at,
)
from kenforma.gpu.face_pick import MM_PER_M
from kenforma.runner import KenformaRunner


pytestmark = pytest.mark.occ

pytest.importorskip('OCC.Core', reason='needs the built solids')


EXAMPLES = Path(__file__).parent.parent / 'examples'

_R = 3


def _point_key(curve, u):
    p = curve.Value(u)
    return (round(p.X(), _R), round(p.Y(), _R), round(p.Z(), _R))


def _endpoint_key(occ_edge):
    """Route 2's own curve key, copied from ``test_gpu_edge_numbering_occ``.

    A local copy so this file collects without importing that module
    (pytest 9 no longer puts ``tests/`` on ``sys.path`` for a sibling
    import). The arithmetic must stay the same or the contrast is a
    different predictor.
    """
    from OCC.Core.BRepAdaptor import BRepAdaptor_Curve
    from OCC.Core.GeomAbs import GeomAbs_Circle, GeomAbs_Line
    curve = BRepAdaptor_Curve(occ_edge)
    kind = curve.GetType()
    if kind == GeomAbs_Line:
        a = _point_key(curve, curve.FirstParameter())
        b = _point_key(curve, curve.LastParameter())
        return ('segment',) + tuple(sorted((a, b)))
    if kind == GeomAbs_Circle:
        circle = curve.Circle()
        loc = circle.Location()
        return ('circle',
                (round(loc.X(), _R), round(loc.Y(), _R), round(loc.Z(), _R)),
                round(circle.Radius(), _R))
    return ('other', int(kind))


def _predicted_side_edges(part, face):
    """Route 2's four-segment extrude-side derivation, same as #433."""
    _, src_feature, suffix = _decompose_identifier(face.identifier)
    if src_feature is None or not suffix.startswith('side_'):
        return None
    node = part._feature_index.get(src_feature)
    if node is None or node.kind != 'extrude':
        return None
    depth_si = node.params.get('depth_si')
    if depth_si is None:
        return None
    frame = sketch_frame(node.params.get('sketch'), part)
    if frame is None:
        return None
    polygon = _profile_points_mm(node.params.get('sketch'), part)
    n = len(polygon)
    if n < 3:
        return None
    try:
        index = int(suffix[len('side_'):])
    except ValueError:
        return None
    if not (0 <= index < n):
        return None

    axis = extrude_axis(frame, node.params.get('direction', '+Z'))
    depth_mm = float(depth_si) * 1000.0

    def lift(x, y, along):
        base = lift_point(frame, x, y, 0.0)
        return tuple(b + d * along for b, d in zip(base, axis))

    (x0, y0), (x1, y1) = polygon[index], polygon[(index + 1) % n]
    a0, b0 = lift(x0, y0, 0.0), lift(x1, y1, 0.0)
    a1, b1 = lift(x0, y0, depth_mm), lift(x1, y1, depth_mm)

    def key(p, q):
        pa = tuple(round(c, _R) for c in p)
        qa = tuple(round(c, _R) for c in q)
        return ('segment',) + tuple(sorted((pa, qa)))

    return collections.Counter(
        [key(a0, b0), key(a1, b1), key(a0, a1), key(b0, b1)])


@pytest.fixture(scope='module')
def coffee_mug():
    result = KenformaRunner().run(str(EXAMPLES / 'coffee_mug.kenforma'))
    assert result.errors == [], result.errors
    return result.part


@pytest.fixture(scope='module')
def gusset():
    result = KenformaRunner().run(str(EXAMPLES / 'gusset_weldment.kenforma'))
    assert result.errors == [], result.errors
    return result.part


@pytest.fixture(scope='module')
def bracket():
    result = KenformaRunner().run(str(EXAMPLES / 'bracket.kenforma'))
    assert result.errors == [], result.errors
    return result.part


def _mm_to_m(point_mm):
    return tuple(float(c) / MM_PER_M for c in point_mm)


def _midpoint_mm(occ_edge):
    from OCC.Core.BRepAdaptor import BRepAdaptor_Curve

    curve = BRepAdaptor_Curve(occ_edge)
    u = 0.5 * (curve.FirstParameter() + curve.LastParameter())
    p = curve.Value(u)
    return (p.X(), p.Y(), p.Z())


def _start_mm(occ_edge):
    from OCC.Core.BRepAdaptor import BRepAdaptor_Curve

    curve = BRepAdaptor_Curve(occ_edge)
    p = curve.Value(curve.FirstParameter())
    return (p.X(), p.Y(), p.Z())


def _min_dist_to_face_edges_mm(face, point_mm):
    """How far ``point_mm`` is from every OCC edge of ``face``."""
    from kenforma.gpu.edge_pick import _distance_to_occ_edge_mm

    distances = []
    for edge in face.edges:
        if edge._occ_edge is None:
            continue
        distance = _distance_to_occ_edge_mm(edge._occ_edge, point_mm)
        if distance is not None:
            distances.append(distance)
    return min(distances) if distances else float('inf')


def _route2_wrong_side_faces(part, *, feature_prefix=None):
    """``(face, predicted, actual)`` where Route 2 names a missing edge."""
    found = []
    for face in part.named_faces():
        if feature_prefix and not face.identifier.startswith(feature_prefix):
            continue
        predicted = _predicted_side_edges(part, face)
        if predicted is None:
            continue
        edges = face.edges
        if not edges:
            continue
        actual = collections.Counter(
            _endpoint_key(e._occ_edge) for e in edges
        )
        if predicted - actual:
            found.append((face, predicted, actual))
    return found


def _ax2_disagrees(occ_edge):
    """True when this circular edge does not start at ``gp_Ax2``'s X."""
    from OCC.Core.BRepAdaptor import BRepAdaptor_Curve
    from OCC.Core.GeomAbs import GeomAbs_Circle
    from OCC.Core.gp import gp_Ax2, gp_Dir, gp_Pnt

    curve = BRepAdaptor_Curve(occ_edge)
    if curve.GetType() != GeomAbs_Circle:
        return False
    circle = curve.Circle()
    loc = circle.Location()
    axis = circle.Axis().Direction()
    radius = circle.Radius()
    start = curve.Value(curve.FirstParameter())
    x_dir = gp_Ax2(
        gp_Pnt(loc.X(), loc.Y(), loc.Z()),
        gp_Dir(axis.X(), axis.Y(), axis.Z()),
    ).XDirection()
    predicted = (
        loc.X() + radius * x_dir.X(),
        loc.Y() + radius * x_dir.Y(),
        loc.Z() + radius * x_dir.Z(),
    )
    return math.dist((start.X(), start.Y(), start.Z()), predicted) >= 1e-6


# ── overlapping / boolean-trimmed sides (Route 2 §2) ─────────────────────────

class TestOverlappingSidesPickTheSolid:
    """``coffee_mug`` / ``gusset_weldment`` — Route 2's overlapping misses.

    The handle slab's profile still says the near edge is at the
    sketch; the weld moved it onto the barrel. A pick must name the
    edge that is on the solid, and must stay silent on the profile
    segment that is not.
    """

    def test_coffee_mug_handle_still_is_a_route2_miss(self, coffee_mug):
        """The premise: Route 2 is still wrong on this part.

        If a future re-author makes the handle's sides match the
        tree, this file's contrast is gone and the test should be
        retargeted, not relaxed.
        """
        misses = _route2_wrong_side_faces(
            coffee_mug, feature_prefix='Handle.'
        )
        assert misses, (
            'coffee_mug Handle.side_* no longer disagrees with Route 2; '
            'retarget this file before deleting the contrast'
        )

    def test_a_point_on_the_welded_boundary_names_that_solid_edge(
            self, coffee_mug):
        misses = _route2_wrong_side_faces(
            coffee_mug, feature_prefix='Handle.'
        )
        assert misses
        face, predicted, _actual = misses[0]
        extra = [
            edge for edge in face.edges
            if _endpoint_key(edge._occ_edge) not in predicted
        ]
        assert extra, (
            f'{face.identifier} disagrees with Route 2 but every solid '
            f'edge was in the prediction — the miss is a missing '
            f'predicted edge, not an extra weld remnant'
        )
        target = extra[0]
        point_m = _mm_to_m(_midpoint_mm(target._occ_edge))
        got, why = pick_edge_at(coffee_mug, point_m, face=face.identifier)
        assert got == target.identifier, why
        named = coffee_mug.named_edge(got)
        assert named.identifier == target.identifier
        assert named.parent_face.identifier == face.identifier

    def test_a_route2_phantom_segment_is_not_named(self, coffee_mug):
        """Silence on a predicted edge that is not under the cursor.

        Route 2's failure mode was a confident name for geometry the
        solid does not have. A predicted segment can be *longer* than
        the remnant (the handle's extrusion sides are trimmed at the
        weld, not deleted), so the midpoint of the predicted key may
        still sit on the solid. Sample along each missing key and
        pick only points farther than the 0.1 mm window from every
        real edge of that face — those are the phantoms.
        """
        misses = _route2_wrong_side_faces(
            coffee_mug, feature_prefix='Handle.'
        )
        assert misses
        face, predicted, actual = misses[0]
        phantoms = [key for key in predicted if key not in actual]
        assert phantoms
        off_solid = []
        for key in phantoms:
            if key[0] != 'segment':
                continue
            a, b = key[1], key[2]
            for t in (0.0, 0.1, 0.25, 0.5, 0.75, 0.9, 1.0):
                point = tuple(a[i] + t * (b[i] - a[i]) for i in range(3))
                if _min_dist_to_face_edges_mm(face, point) > 0.1:
                    off_solid.append(point)
        assert off_solid, (
            f'{face.identifier} Route-2 extras all lie on the solid '
            f'remnant; retarget the phantom sample'
        )
        named_a_phantom = []
        resolver = EdgeResolver(coffee_mug)
        for point in off_solid:
            got, _why = resolver.resolve(_mm_to_m(point), face=face.identifier)
            if got is not None:
                named_a_phantom.append((point, got))
        assert named_a_phantom == [], (
            f'OCC pick named a Route-2 phantom on {face.identifier}: '
            f'{named_a_phantom!r}'
        )

    def test_gusset_weldment_picks_a_solid_edge_route2_does_not_have(
            self, gusset):
        misses = _route2_wrong_side_faces(gusset)
        assert misses, (
            'gusset_weldment no longer has a Route-2-wrong side face'
        )
        face, predicted, _actual = misses[0]
        extra = [
            edge for edge in face.edges
            if _endpoint_key(edge._occ_edge) not in predicted
        ]
        if not extra:
            pytest.skip(
                f'{face.identifier} is a Route-2 miss by omission, '
                f'not an extra solid edge'
            )
        target = extra[0]
        point_m = _mm_to_m(_midpoint_mm(target._occ_edge))
        got, why = pick_edge_at(gusset, point_m, face=face.identifier)
        assert got == target.identifier, why


# ── revolved circular seams (Route 2 §3) ─────────────────────────────────────

class TestRevolvedCirclesPickTheSolid:
    """A revolved circle's start is OCC's, not ``gp_Ax2``'s.

    Route 2 that placed the seam at the default X direction missed
    every revolved circular edge in the 2026-09-09 count. The solid
    pick does not place the seam; it reads the curve that is there.
    """

    def test_coffee_mug_still_has_a_revolved_circle_ax2_misses(
            self, coffee_mug):
        disagreed = []
        for face in coffee_mug.named_faces():
            if not face.identifier.startswith('MugBody.'):
                continue
            for edge in face.edges:
                if _ax2_disagrees(edge._occ_edge):
                    disagreed.append(edge)
        assert disagreed, (
            'coffee_mug MugBody circular edges now all start where '
            'gp_Ax2 would put them; retarget before dropping the '
            'revolve contrast'
        )

    def test_a_point_on_the_revolved_circle_names_the_solid_edge(
            self, coffee_mug):
        target = None
        for face in coffee_mug.named_faces():
            if not face.identifier.startswith('MugBody.'):
                continue
            for edge in face.edges:
                if _ax2_disagrees(edge._occ_edge):
                    target = edge
                    break
            if target is not None:
                break
        assert target is not None
        point_m = _mm_to_m(_midpoint_mm(target._occ_edge))
        got, why = pick_edge_at(
            coffee_mug, point_m, face=target.parent_face.identifier
        )
        assert got == target.identifier, why
        # The named edge's own start is the solid's, not gp_Ax2's.
        assert _ax2_disagrees(coffee_mug.named_edge(got)._occ_edge)

    def test_the_payload_carries_face_and_index(self, coffee_mug):
        target = None
        for face in coffee_mug.named_faces():
            if not face.identifier.startswith('MugBody.'):
                continue
            for edge in face.edges:
                if _ax2_disagrees(edge._occ_edge):
                    target = edge
                    break
            if target is not None:
                break
        assert target is not None
        pick = EdgeResolver(coffee_mug).resolve_pick(
            _mm_to_m(_midpoint_mm(target._occ_edge)),
            face=target.parent_face.identifier,
        )
        assert pick is not None
        assert pick.identifier == target.identifier
        assert pick.face_identifier == target.parent_face.identifier
        assert pick.index == target.index
        assert pick.identifier == (
            f'{pick.face_identifier}.edge_{pick.index}'
        )


# ── ordinary contract, on a part Route 2 also gets right ─────────────────────

class TestASimpleFaceStillResolves:
    """The overlapping cases are the point; a box cap must still work."""

    def test_bracket_top_edge_midpoint_names_that_edge(self, bracket):
        face = bracket.named_face('Boss1.top')
        edges = face.edges
        assert edges
        target = edges[0]
        got, why = pick_edge_at(
            bracket,
            _mm_to_m(_midpoint_mm(target._occ_edge)),
            face='Boss1.top',
        )
        assert got == target.identifier, why

    def test_a_point_far_from_every_edge_is_silent(self, bracket):
        ident, reason = pick_edge_at(
            bracket, (5.0, 5.0, 5.0), face='Boss1.top'
        )
        assert ident is None
        assert 'tolerance' in reason

    def test_the_window_is_the_face_picks(self):
        assert DEFAULT_TOLERANCE_M == pytest.approx(1.0e-4)

    def test_a_vertex_shared_by_several_edges_is_refused(self, bracket):
        """A corner is on more than one curve. Naming one is a coin toss."""
        face = bracket.named_face('Boss1.top')
        edges = [e for e in face.edges if e._occ_edge is not None]
        assert len(edges) >= 2
        corner_m = _mm_to_m(_start_mm(edges[0]._occ_edge))
        got, why = pick_edge_at(bracket, corner_m, face='Boss1.top')
        assert got is None
        assert why.startswith('ambiguous')
