"""
tests/test_drawing_datum_faces_occ.py
======================================
The bracket's datum reference frame, pinned for D5.3.

``docs/phase-d5-gdt-design.md`` §10 reads the bracket's datums as
A = ``Boss1.bottom``, B = ``Boss1.side_3``, C = ``Boss1.side_0``, and
D5.3 anchors feature control frames on a ``ViewFace`` with a NamedEdge
fallback. Everything that anchoring rests on is checked here so a change
to face binding, edge naming or the HLR projector fails against the
datums directly rather than somewhere downstream in a GD&T renderer.

Two layers, and they answer differently on purpose:

  * **Binding** — all three faces bind to their OCC face, and every
    bounding edge resolves with real geometry. This is what the
    fallback reads.
  * **View** — ``view.endpoint(face)`` resolves only where the face has
    projected polylines of its own. A face that is edge-on, or hidden
    behind a coincident one, has none. That is not a defect: it is the
    reason D5.3 specifies the fallback, and the boundary is pinned here
    so it is a decision rather than a surprise.

Requires pythonocc-core.
"""

from __future__ import annotations

import itertools
from pathlib import Path

import pytest


pytestmark = pytest.mark.occ

pytest.importorskip('OCC.Core', reason='pythonocc-core required for datums')


from kenforma.drawing.binding import assign_matches, expected_attrs
from kenforma.drawing.binding.occ_attrs import occ_face_attrs
from kenforma.drawing.view import OrthographicView
from kenforma.drawing.view._hidden_line import _project_point, _run_hlr
from kenforma.export.step import FeatureEvaluator
from kenforma.units import execute_kenforma_source


REPO_ROOT = Path(__file__).parent.parent

#: docs/phase-d5-gdt-design.md §10 question 1.
DATUM_A = 'Boss1.bottom'
DATUM_B = 'Boss1.side_3'
DATUM_C = 'Boss1.side_0'
DATUMS = (('A', DATUM_A), ('B', DATUM_B), ('C', DATUM_C))


def _bracket():
    source = (REPO_ROOT / 'examples' / 'bracket.kenforma').read_text(encoding='utf-8')
    return execute_kenforma_source(source)['part']


def _edges(part, identifier: str) -> list:
    """A named face's bounding edges, however ``edges`` is exposed."""
    edges = part.named_face(identifier).edges
    return list(edges() if callable(edges) else edges)


def _bound_attrs(part) -> dict:
    from OCC.Core.TopAbs import TopAbs_FACE
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopoDS import topods

    compound, _ = FeatureEvaluator(part).evaluate()
    occ_faces = []
    explorer = TopExp_Explorer(compound, TopAbs_FACE)
    while explorer.More():
        occ_faces.append(topods.Face(explorer.Current()))
        explorer.Next()
    with_attrs = [(f, occ_face_attrs(f)) for f in occ_faces]
    named = list(part._face_registry.active_faces())
    assignments = assign_matches(
        [(nf, expected_attrs(nf, part)) for nf in named], with_attrs)
    by_id = {id(f): a for f, a in with_attrs}
    return {nf.identifier: by_id[id(f)] for nf, f in assignments.items()}


# ── The faces themselves ─────────────────────────────────────────────────────

class TestDatumFacesBind:
    @pytest.mark.parametrize('letter,identifier', DATUMS)
    def test_the_datum_is_in_the_registry(self, letter, identifier):
        assert identifier in {f.identifier
                              for f in _bracket()._face_registry.active_faces()}

    @pytest.mark.parametrize('letter,identifier', DATUMS)
    def test_the_datum_binds_to_an_occ_face(self, letter, identifier):
        assert identifier in _bound_attrs(_bracket())

    @pytest.mark.parametrize('letter,identifier', DATUMS)
    def test_the_datum_is_planar(self, letter, identifier):
        # A datum feature of size is a different thing; all three of the
        # bracket's are planes, which is what a reference frame wants.
        assert _bound_attrs(_bracket())[identifier]['kind'] == 'plane'

    def test_the_three_datums_are_mutually_perpendicular(self):
        # A, B and C have to establish a reference frame, so no two of
        # them may be parallel — six degrees of freedom need three
        # perpendicular planes.
        bound = _bound_attrs(_bracket())
        normals = {ident: bound[ident]['normal'] for _, ident in DATUMS}
        for first, second in itertools.combinations(normals.values(), 2):
            dot = sum(a * b for a, b in zip(first, second))
            assert abs(dot) < 1e-9, (first, second)

    def test_each_datum_faces_the_axis_it_should(self):
        bound = _bound_attrs(_bracket())
        # A is the mounting plane, normal along z; B the x-low face; C
        # the y-low face. Pinned by axis so a renamed side_N is caught.
        assert abs(bound[DATUM_A]['normal'][2]) == pytest.approx(1.0)
        assert abs(bound[DATUM_B]['normal'][0]) == pytest.approx(1.0)
        assert abs(bound[DATUM_C]['normal'][1]) == pytest.approx(1.0)


# ── Their edges, which the fallback reads ────────────────────────────────────

class TestDatumEdgesResolve:
    @pytest.mark.parametrize('letter,identifier', DATUMS)
    def test_the_datum_has_edges(self, letter, identifier):
        assert _edges(_bracket(), identifier)

    @pytest.mark.parametrize('letter,identifier', DATUMS)
    def test_every_edge_has_real_geometry(self, letter, identifier):
        for edge in _edges(_bracket(), identifier):
            assert edge.length > 0.0, edge.identifier
            assert len(edge.midpoint) == 3

    @pytest.mark.parametrize('letter,identifier', DATUMS)
    def test_edge_identifiers_are_dense_and_face_scoped(self, letter,
                                                        identifier):
        edges = _edges(_bracket(), identifier)
        assert [e.identifier for e in edges] == [
            f'{identifier}.edge_{i}' for i in range(len(edges))]

    @pytest.mark.parametrize('letter,identifier', DATUMS)
    def test_edges_are_the_same_across_two_builds(self, letter, identifier):
        # A GD&T frame written into a .kendraw names one of these; it has
        # to mean the same edge on the next run.
        def signature(part):
            return [(e.identifier, round(e.length, 9),
                     tuple(round(c, 9) for c in e.midpoint))
                    for e in _edges(part, identifier)]
        assert signature(_bracket()) == signature(_bracket())

    def test_the_side_faces_are_rectangles(self):
        # Four edges each: the bracket's sides are plain rectangles, so
        # an edge-on anchor has an unambiguous long edge to attach to.
        for identifier in (DATUM_B, DATUM_C):
            assert len(_edges(_bracket(), identifier)) == 4

    def test_adjacent_datums_share_a_corner_edge(self):
        # B and C meet along the part's x=0, y=0 corner. Edge identity is
        # face-scoped, so the shared edge appears under both names — the
        # fallback must not assume an edge belongs to one face only.
        part = _bracket()
        b = {tuple(round(c, 6) for c in e.midpoint)
             for e in _edges(part, DATUM_B)}
        c = {tuple(round(c, 6) for c in e.midpoint)
             for e in _edges(part, DATUM_C)}
        assert b & c


# ── Where face anchoring stops and the fallback starts ───────────────────────

class TestViewAnchoringBoundary:
    """``view.endpoint(face)`` needs the face to own projected polylines.
    Occluded and edge-on faces have none — which is what the NamedEdge
    fallback is for. Pinned so the boundary is a decision, not a
    surprise partway through D5.3."""

    @staticmethod
    def _resolves(view, part, identifier) -> bool:
        from kenforma.drawing.view import UnboundFaceError

        try:
            view.endpoint(part.named_face(identifier)).resolve()
            return True
        except UnboundFaceError:
            return False

    def test_the_mounting_plane_does_not_anchor_in_a_top_view(self):
        # A is face-on from above but sits directly under Boss1.top,
        # which owns every polyline of that outline. You cannot see the
        # underside from above, so this is geometry, not a binding bug.
        part = _bracket()
        view = OrthographicView(part=part, projection='top', pos=(0, 0))
        assert not self._resolves(view, part, DATUM_A)

    def test_the_mounting_plane_anchors_in_a_front_view(self):
        part = _bracket()
        view = OrthographicView(part=part, projection='front', pos=(0, 0))
        assert self._resolves(view, part, DATUM_A)

    def test_the_x_low_datum_is_edge_on_in_both_standard_views(self):
        # B is perpendicular to both the top and front view planes.
        part = _bracket()
        for projection in ('top', 'front'):
            view = OrthographicView(part=part, projection=projection,
                                    pos=(0, 0))
            assert not self._resolves(view, part, DATUM_B), projection

    def test_the_y_low_datum_anchors_in_a_front_view(self):
        part = _bracket()
        view = OrthographicView(part=part, projection='front', pos=(0, 0))
        assert self._resolves(view, part, DATUM_C)


class TestDatumEdgesProjectIntoEveryView:
    """The fallback's own requirement: whatever the face does, its edges
    must project to real 2D coordinates. An edge-on face's edges
    collapse to a line — which is exactly where its datum symbol goes,
    so a line is a usable answer and a point is not."""

    @pytest.mark.parametrize('projection,look_dir', [
        ('top',   (0.0, 0.0, -1.0)),
        ('front', (0.0, -1.0, 0.0)),
    ])
    @pytest.mark.parametrize('letter,identifier', DATUMS)
    def test_the_datums_edges_project_to_a_line_or_better(
            self, projection, look_dir, letter, identifier):
        from OCC.Core.gp import gp_Pnt

        part = _bracket()
        compound, _ = FeatureEvaluator(part).evaluate()
        _hlr, projector = _run_hlr(compound, look_dir=look_dir)

        points = [_project_point(projector, gp_Pnt(*e.midpoint))
                  for e in _edges(part, identifier)]
        assert len(points) >= 3
        span_x = max(p[0] for p in points) - min(p[0] for p in points)
        span_y = max(p[1] for p in points) - min(p[1] for p in points)
        # At least one axis has real extent: the face is a line or a
        # region in this view, never a single point.
        assert max(span_x, span_y) > 1.0, (identifier, projection,
                                           span_x, span_y)
