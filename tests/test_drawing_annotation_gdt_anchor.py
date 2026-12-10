"""
tests/test_drawing_annotation_gdt_anchor.py
===========================================
Phase D5.3 — ``ViewFace``, frame anchoring, and SVG frame rendering.

Three concern areas, all pure Python (the OCC half lives in
``test_drawing_annotation_gdt_occ.py``):

  1. ``ViewFace`` / ``FaceRegion`` — resolution through the view's
     HLR polylines, the ``NamedEdge`` fallback for a face that has
     none, and the error when neither works.
  2. Anchoring — the Y14.5 attachment forms of design doc D5-2, the
     placement a frame inherits from the dimension it qualifies, and
     the render-time datum-letter check.
  3. Geometry and SVG — ``compute_frame_geometry``'s arithmetic and
     what the backend emits for it.

Why the fallback is tested this hard
------------------------------------
A face parallel to the view's look direction projects to a line and
gets no entry in ``face_to_polylines``; a back-facing one gets none in
any view. This seat has now lost annotations to that three times — four
bracket auto-dim intents (PR #16), the ``NamedFace.edges`` back-
reference (PR #23), and the coffee mug's only dimension (PR #29). The
design doc calls it "certain" for ``ViewFace`` and says to treat any
new anchor type as guilty until tested against an edge-on face. So the
fallback is exercised here on a stub view, and again on real geometry
in the OCC file.

The stub views bypass OCC by injecting ``HiddenLineData`` directly, the
same pattern ``test_drawing_annotation_dimension.py`` has used since D2.
``_EdgeProjectingView`` goes one step further and overrides the edge
projection, because that step is the one that genuinely needs OCC —
the *choice* to fall back, and what the fallback builds, do not.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import pytest

from kenforma.drawing import (
    Drawing,
    HiddenLineData,
    OrthographicView,
    Sheet,
)
from kenforma.drawing.annotation.gdt import (
    CHARACTERISTIC_GLYPHS,
    Characteristic,
    CompositeFrame,
    DatumReference,
    FeatureControlFrame,
    Modifier,
    ToleranceZone,
    FCF_BELOW_DIMENSION_GAP_MM,
    FCF_CELL_PADDING_MM,
    FCF_LEADER_DEFAULT_OFFSET_MM,
    FCF_MIN_CELL_WIDTH_MM,
    FCF_ROW_HEIGHT_MM,
    FCF_TEXT_HEIGHT_MM,
    _anchor_frame,
    _cell_width,
    _declared_datum_letters,
    _leader_tail,
    compute_frame_geometry,
)
from kenforma.drawing.backend import get_backend
from kenforma.drawing.backend._backend_base import AnchorUnresolved
from kenforma.drawing.view.orthographic import (
    FACE_REGION_FROM_EDGES,
    FACE_REGION_FROM_POLYLINES,
    FaceRegion,
    UnboundFaceError,
    ViewFace,
)
from kenforma.geometry.edge import NamedEdge


# ── Fixtures: stub parts, faces and views ────────────────────────────────────

class _MockPart:
    name = 'mock'


class _DatumPart:
    """A part that can answer "which letters are declared".

    Stands in for D5.1's ``Part.datums``, which has not landed. The
    render-time check is written against that interface and tested
    against this, so the check is live the day the real table arrives
    rather than being written blind then.
    """

    name = 'datum-mock'

    def __init__(self, letters):
        self.datums = {letter: object() for letter in letters}


@dataclass(frozen=True)
class _MockFace:
    identifier: str
    #: Stands in for ``NamedFace.edges``, which returns [] rather than
    #: raising when it cannot bind — so an empty tuple here is the
    #: honest stand-in for "no fallback available".
    edges: tuple = ()


@dataclass
class _MockAnchorAnnotation:
    """Something a frame can hang beneath — a dimension, in practice."""

    pos: tuple = None


def _view(face_polylines, pos=(50.0, 50.0), scale=None, part=None,
          cls=OrthographicView):
    """An OrthographicView carrying synthetic HLR data, no OCC."""
    v = cls(part=part or _MockPart(), projection='top', pos=pos, scale=scale)
    data = HiddenLineData()
    for face, polylines in face_polylines.items():
        data.face_to_polylines[face] = list(polylines)
        data.visible_sharp.extend(polylines)
    if not data.visible_sharp:
        # A view whose only face is edge-on still has a bbox, because
        # the rest of the part projects. Give it one so `to_sheet` has
        # something to position against.
        data.visible_sharp.append([(0.0, 0.0), (20.0, 20.0)])
    data.recompute_bbox()
    v._hidden_line_data = data
    return v


class _EdgeProjectingView(OrthographicView):
    """An OrthographicView whose NamedEdge projection is a lookup.

    ``_resolve_edge_point`` is the one step in the fallback that needs
    OCC — it builds an ``HLRAlgo_Projector`` and pushes a 3D point
    through it. Overriding it keeps the *decision* to fall back, the
    edge traversal and the region construction testable in pure Python;
    the real projection is covered on the bracket in the OCC file.
    """

    #: {(edge identifier, at): (x, y)} in view-local mm.
    edge_points: dict = None

    def _resolve_edge_point(self, named_edge, at: str) -> tuple:
        return self.edge_points[(named_edge.identifier, at)]


def _named_edge(face, index: int) -> NamedEdge:
    return NamedEdge(identifier=f'{face.identifier}.edge_{index}',
                     parent_face=face, index=index)


def _position_frame(**kwargs) -> FeatureControlFrame:
    """The design doc's worked example: |⌖|⌀0.100 Ⓜ|A|BⓂ|C|."""
    defaults = dict(
        characteristic=Characteristic.POSITION,
        zone=ToleranceZone(0.1, diametral=True, modifier=Modifier.MMC),
        datums=(DatumReference('A'),
                DatumReference('B', Modifier.MMC),
                DatumReference('C')),
    )
    defaults.update(kwargs)
    return FeatureControlFrame(**defaults)


def _flatness_frame(**kwargs) -> FeatureControlFrame:
    """A form tolerance — no datums, so a two-cell frame."""
    defaults = dict(characteristic=Characteristic.FLATNESS,
                    zone=ToleranceZone(0.05))
    defaults.update(kwargs)
    return FeatureControlFrame(**defaults)


# ── FaceRegion ────────────────────────────────────────────────────────────────

class TestFaceRegion:

    def test_bbox_and_centroid(self):
        r = FaceRegion(points=((0, 0), (10, 0), (10, 4), (0, 4)),
                       source=FACE_REGION_FROM_POLYLINES)
        assert r.bbox == (0, 0, 10, 4)
        assert r.centroid == (5.0, 2.0)

    def test_centroid_matches_the_viewpoint_definition(self):
        # A frame's leader and a dimension anchored on the same face
        # must agree about where that face is. Both are the bbox
        # centre; an L-shaped region is where a point-average would
        # disagree, so use one.
        from kenforma.drawing.view.orthographic import _centroid_of_polylines

        polylines = [[(0, 0), (12, 0), (12, 2), (4, 2), (4, 8), (0, 8), (0, 0)]]
        r = FaceRegion(points=tuple(polylines[0]),
                       source=FACE_REGION_FROM_POLYLINES)
        assert r.centroid == _centroid_of_polylines(polylines)

    def test_points_are_normalised_to_tuples(self):
        r = FaceRegion(points=[[1.0, 2.0]], source=FACE_REGION_FROM_EDGES)
        assert r.points == ((1.0, 2.0),)

    def test_empty_region_is_refused(self):
        # A region with no points has no centroid, so a leader anchored
        # on it would land at an arbitrary place rather than failing.
        with pytest.raises(ValueError, match='at least one'):
            FaceRegion(points=(), source=FACE_REGION_FROM_POLYLINES)

    def test_unknown_source_is_refused(self):
        with pytest.raises(ValueError, match='source'):
            FaceRegion(points=((0, 0),), source='guesswork')


# ── ViewFace resolution ───────────────────────────────────────────────────────

class TestViewFaceResolution:

    def test_view_face_is_lazy(self):
        # Constructing an anchor must not trigger HLR — the .kendraw
        # author builds these at import time.
        face = _MockFace('Boss1.top')
        v = OrthographicView(part=_MockPart(), projection='top', pos=(0, 0))
        vf = v.face(face)
        assert isinstance(vf, ViewFace)
        assert vf.geom_ref is face
        assert v._hidden_line_data is None

    def test_resolves_through_the_polyline_map(self):
        face = _MockFace('Boss1.top')
        v = _view({face: [[(0, 0), (10, 0), (10, 4), (0, 4), (0, 0)]]})
        region = v.face(face).resolve()
        assert region.source == FACE_REGION_FROM_POLYLINES
        assert region.bbox == (0, 0, 10, 4)

    def test_polyline_points_are_deduplicated(self):
        # A closed polyline repeats its first vertex; the region should
        # carry four corners, not five.
        face = _MockFace('Boss1.top')
        v = _view({face: [[(0, 0), (10, 0), (10, 4), (0, 4), (0, 0)]]})
        assert len(v.face(face).resolve().points) == 4

    def test_attach_point_is_the_region_centroid(self):
        face = _MockFace('Boss1.top')
        v = _view({face: [[(0, 0), (10, 0), (10, 4), (0, 4), (0, 0)]]})
        assert v.face(face).attach_point() == (5.0, 2.0)

    def test_falls_back_to_named_edges_when_the_face_is_edge_on(self):
        # The failure this class exists for: a face parallel to the
        # look direction projects to a line and has no polyline entry.
        # Its edges are still real geometry, so the region comes from
        # them — no HLR visibility lookup at all.
        face = _MockFace('Boss1.side_3')
        edges = (_named_edge(face, 0), _named_edge(face, 1))
        face = _MockFace('Boss1.side_3', edges=edges)
        edges = (_named_edge(face, 0), _named_edge(face, 1))
        face = _MockFace('Boss1.side_3', edges=edges)

        v = _view({}, cls=_EdgeProjectingView)
        v.edge_points = {
            ('Boss1.side_3.edge_0', 'start'): (0.0, 0.0),
            ('Boss1.side_3.edge_0', 'end'):   (6.0, 0.0),
            ('Boss1.side_3.edge_1', 'start'): (6.0, 0.0),
            ('Boss1.side_3.edge_1', 'end'):   (6.0, 3.0),
        }
        region = v.face(face).resolve()
        assert region.source == FACE_REGION_FROM_EDGES
        # (6, 0) appears twice across the two edges and is one point.
        assert region.points == ((0.0, 0.0), (6.0, 0.0), (6.0, 3.0))
        assert region.centroid == (3.0, 1.5)

    def test_polylines_win_over_edges_when_both_exist(self):
        # The fallback is a fallback. A visible face resolves through
        # HLR, which knows about occlusion; the edges do not.
        face = _MockFace('Boss1.top', edges=())
        edges = (_named_edge(face, 0),)
        face = _MockFace('Boss1.top', edges=edges)
        v = _view({face: [[(0, 0), (2, 0), (2, 2), (0, 2), (0, 0)]]},
                  cls=_EdgeProjectingView)
        v.edge_points = {('Boss1.top.edge_0', 'start'): (99.0, 99.0),
                         ('Boss1.top.edge_0', 'end'):   (99.0, 99.0)}
        assert v.face(face).resolve().source == FACE_REGION_FROM_POLYLINES

    def test_neither_path_resolves_raises_unbound_face(self):
        # No polylines and no edges: the face is not in the B-rep at
        # all — the coffee-mug handle-cap case (PR #29). The error names
        # both attempts so the reader is not left thinking the anchor
        # merely needed a different view.
        face = _MockFace('Handle.bottom')
        v = _view({})
        with pytest.raises(UnboundFaceError) as exc:
            v.face(face).resolve()
        message = str(exc.value)
        assert 'Handle.bottom' in message
        assert 'NamedEdges' in message
        assert 'consumed by a boolean' in message

    def test_an_unresolvable_anchor_is_skippable(self):
        # UnboundFaceError is already in the backend's skippable set,
        # so a frame on a consumed face costs itself and not the sheet.
        from kenforma.drawing.backend._backend_base import _skippable_exceptions
        assert UnboundFaceError in _skippable_exceptions()
        assert AnchorUnresolved in _skippable_exceptions()


# ── view.to_sheet ─────────────────────────────────────────────────────────────

class TestToSheet:

    def test_matches_the_viewpoint_transform(self):
        # to_sheet was extracted from dimension._view_point_to_sheet in
        # D5.3. The two must still agree, or a frame and the dimension
        # it hangs under would land in different places.
        from kenforma.drawing.annotation.dimension import _view_point_to_sheet

        face = _MockFace('a')
        v = _view({face: [[(0, 0), (10, 0), (10, 4), (0, 4), (0, 0)]]},
                  pos=(120.0, 80.0), scale=2.0)
        vp = v.endpoint(face)
        assert v.to_sheet(vp.resolve()) == _view_point_to_sheet(vp)

    def test_applies_position_scale_and_bbox_centring(self):
        face = _MockFace('a')
        v = _view({face: [[(0, 0), (10, 0), (10, 10), (0, 10), (0, 0)]]},
                  pos=(100.0, 200.0), scale=3.0)
        # The bbox centre (5, 5) lands exactly on the view's pos.
        assert v.to_sheet((5.0, 5.0)) == (100.0, 200.0)
        # One mm right of centre in view-local is three on the sheet.
        assert v.to_sheet((6.0, 5.0)) == (103.0, 200.0)

    def test_a_view_with_no_geometry_cannot_place_anything(self):
        v = OrthographicView(part=_MockPart(), projection='top', pos=(0, 0))
        v._hidden_line_data = HiddenLineData()
        with pytest.raises(UnboundFaceError, match='no visible geometry'):
            v.to_sheet((0.0, 0.0))


# ── Cell and frame geometry ───────────────────────────────────────────────────

class TestCellWidth:

    def test_grows_with_the_text(self):
        assert _cell_width('AAAA') > _cell_width('AA')

    def test_never_narrower_than_the_minimum(self):
        # A single-letter datum compartment stays square-ish rather
        # than collapsing to a slot: 'A' measures 5.1 mm by the text
        # metric and the frame is 6.5 mm deep.
        assert _cell_width('A') == FCF_MIN_CELL_WIDTH_MM
        assert FCF_MIN_CELL_WIDTH_MM == FCF_ROW_HEIGHT_MM

    def test_a_two_character_cell_clears_the_minimum_on_its_own(self):
        assert _cell_width('AB') > FCF_MIN_CELL_WIDTH_MM

    def test_the_floor_is_a_property_of_the_character_count(self):
        """Any one-character cell reaches it, not just a datum letter.

        Correcting a claim the D5.5 handoff note and this file's own
        comment both carried: that the datum compartment "is the only
        cell that reaches the floor". It is the only cell that reaches
        it in *this* file's fixtures, which is not the same statement.
        The rule ``_cell_width`` implements is about text length, so the
        characteristic compartment reaches the floor too whenever the
        head glyph is a single character — which, on the Unicode side,
        it is for all fourteen characteristics.

        This matters for D5.6: the TikZ head compartment holds a
        *constructed* symbol, not a character, so its width cannot come
        from a text metric at all. Whoever sizes it needs to know that
        the number it is replacing was the floor rather than a
        measurement.
        """
        for head_glyph in CHARACTERISTIC_GLYPHS.values():
            assert len(head_glyph) == 1
            assert _cell_width(head_glyph) == FCF_MIN_CELL_WIDTH_MM

        # The ASCII forms are three characters and clear it on their own,
        # which is why an ASCII frame is wider than its Unicode twin.
        for characteristic in Characteristic:
            assert _cell_width(characteristic.value) > FCF_MIN_CELL_WIDTH_MM

    def test_which_cells_of_the_worked_example_frame_are_floored(self):
        """The design doc's worked frame, pinned cell by cell.

        ``|⌖|⌀0.100 Ⓜ|A|BⓂ|C|`` — the frame ``bracket_gdt.kendraw``
        hangs under the hole callout. Three of its five compartments sit
        on the floor and two do not, and a golden-file backend test is
        much easier to read against a list than against arithmetic.
        No part, no view, no OCC: ``compute_frame_geometry`` is
        arithmetic, which is the point of it.
        """
        frame = FeatureControlFrame(
            characteristic=Characteristic.POSITION,
            zone=ToleranceZone(0.1, diametral=True, modifier=Modifier.MMC),
            datums=(DatumReference('A'),
                    DatumReference('B', Modifier.MMC),
                    DatumReference('C')),
            pos=(100.0, 100.0),
        )
        geom = compute_frame_geometry(frame, origin=(0.0, 0.0))
        floored = [c.text for c in geom.cells()
                   if c.width == FCF_MIN_CELL_WIDTH_MM]

        # ⌖ and the two bare datum letters. 'B' is not among them: it
        # carries its MMC modifier, so its compartment holds two
        # characters and measures wider than the floor.
        assert floored == ['⌖', 'A', 'C']

    def test_includes_padding_on_both_sides(self):
        from kenforma.drawing.backend._styles import lettering_em_size

        long = 'X' * 20
        ink = len(long) * lettering_em_size(FCF_TEXT_HEIGHT_MM) * 0.6
        assert _cell_width(long) == pytest.approx(ink + 2 * FCF_CELL_PADDING_MM)


class TestFrameGeometry:

    def test_single_frame_has_one_row(self):
        geom = compute_frame_geometry(_position_frame(), origin=(0.0, 0.0))
        assert len(geom.rows) == 1
        assert geom.height == FCF_ROW_HEIGHT_MM
        assert geom.row_dividers == ()

    def test_cells_are_head_then_zone_then_datums(self):
        geom = compute_frame_geometry(_position_frame(), origin=(0.0, 0.0))
        texts = [c.text for c in geom.cells()]
        assert texts == ['⌖', '⌀0.100 Ⓜ', 'A', 'BⒹ'.replace('Ⓓ', 'Ⓜ'), 'C']

    def test_ascii_form_uses_the_mnemonic(self):
        geom = compute_frame_geometry(_position_frame(), origin=(0.0, 0.0),
                                      ascii_only=True)
        assert [c.text for c in geom.cells()] == [
            'POS', 'D0.100(M)', 'A', 'B(M)', 'C']

    def test_cells_tile_the_box_without_gaps_or_overlap(self):
        geom = compute_frame_geometry(_position_frame(), origin=(0.0, 0.0))
        x = geom.head.width
        for cell in geom.rows[0]:
            assert cell.x == pytest.approx(x)
            x += cell.width
        assert x == pytest.approx(geom.width)

    def test_head_spans_the_full_height(self):
        geom = compute_frame_geometry(_position_frame(), origin=(0.0, 0.0))
        assert geom.head.height == geom.height

    def test_origin_is_the_lower_left_corner(self):
        geom = compute_frame_geometry(_flatness_frame(), origin=(30.0, 40.0))
        assert geom.origin == (30.0, 40.0)
        # Cell coordinates stay relative to it, so the emitter adds
        # origin once and the arithmetic has one convention.
        assert geom.head.x == 0.0
        assert geom.head.y == 0.0

    def test_a_form_tolerance_is_a_two_cell_frame(self):
        geom = compute_frame_geometry(_flatness_frame(), origin=(0.0, 0.0))
        assert [c.text for c in geom.cells()] == ['⏥', '0.050']


class TestCompositeFrameGeometry:

    def _composite(self) -> CompositeFrame:
        return CompositeFrame(
            upper=_position_frame(zone=ToleranceZone(0.5, diametral=True),
                                  datums=(DatumReference('A'),
                                          DatumReference('B'),
                                          DatumReference('C'))),
            lower=_position_frame(zone=ToleranceZone(0.1, diametral=True),
                                  datums=(DatumReference('A'),)),
        )

    def test_two_rows_lowest_first(self):
        geom = compute_frame_geometry(self._composite(), origin=(0.0, 0.0))
        assert len(geom.rows) == 2
        assert geom.rows[0][0].y == 0.0
        assert geom.rows[1][0].y == FCF_ROW_HEIGHT_MM
        assert geom.height == 2 * FCF_ROW_HEIGHT_MM

    def test_lower_segment_is_the_bottom_row(self):
        # Y14.5 stacks the pattern-locating segment above the tighter
        # feature-relating one, so the lower segment draws at y=0.
        geom = compute_frame_geometry(self._composite(), origin=(0.0, 0.0))
        assert geom.rows[0][0].text == '⌀0.100'
        assert geom.rows[1][0].text == '⌀0.500'

    def test_one_shared_characteristic_compartment(self):
        geom = compute_frame_geometry(self._composite(), origin=(0.0, 0.0))
        assert geom.head.text == '⌖'
        assert geom.head.height == 2 * FCF_ROW_HEIGHT_MM
        # Exactly one horizontal divider, and it starts past the head.
        assert geom.row_dividers == (FCF_ROW_HEIGHT_MM,)

    def test_rows_are_padded_to_a_common_width(self):
        # The outer box has to be rectangular and the segments carry
        # different numbers of datums; the slack goes into the last
        # compartment of the shorter row.
        geom = compute_frame_geometry(self._composite(), origin=(0.0, 0.0))
        widths = [sum(c.width for c in row) for row in geom.rows]
        assert widths[0] == pytest.approx(widths[1])
        assert geom.width == pytest.approx(geom.head.width + widths[0])

    def test_the_padding_lands_in_the_last_cell(self):
        geom = compute_frame_geometry(self._composite(), origin=(0.0, 0.0))
        lower = geom.rows[0]           # zone + one datum
        assert lower[-1].width > _cell_width(lower[-1].text)


# ── Leader tail selection ─────────────────────────────────────────────────────

class TestLeaderTail:
    ORIGIN = (10.0, 20.0)
    W, H = 40.0, 6.5
    CX, CY = 30.0, 23.25

    def test_leaves_by_the_right_edge_for_a_target_to_the_right(self):
        assert _leader_tail(self.ORIGIN, self.W, self.H, (200.0, 23.0)) == \
            (50.0, self.CY)

    def test_leaves_by_the_left_edge_for_a_target_to_the_left(self):
        assert _leader_tail(self.ORIGIN, self.W, self.H, (-50.0, 23.0)) == \
            (10.0, self.CY)

    def test_leaves_by_the_top_edge_for_a_target_above(self):
        assert _leader_tail(self.ORIGIN, self.W, self.H, (30.0, 200.0)) == \
            (self.CX, 26.5)

    def test_leaves_by_the_bottom_edge_for_a_target_below(self):
        assert _leader_tail(self.ORIGIN, self.W, self.H, (30.0, -50.0)) == \
            (self.CX, 20.0)

    def test_a_diagonal_tie_resolves_horizontally_and_deterministically(self):
        # |dx| == |dy|. The rule has to pick one; picking the same one
        # every time is what matters, so that a frame does not move
        # between renders of the same drawing.
        tip = (self.CX + 10.0, self.CY + 10.0)
        first = _leader_tail(self.ORIGIN, self.W, self.H, tip)
        assert first == (50.0, self.CY)
        assert _leader_tail(self.ORIGIN, self.W, self.H, tip) == first


# ── Anchoring: the D5-2 attachment forms ──────────────────────────────────────

class TestAnchorBeneathADimension:
    """Form 1 — the frame qualifies a feature of size and hangs under
    the dimension that gives its size."""

    def test_inherits_the_dimensions_position(self):
        dim = _MockAnchorAnnotation(pos=(200.0, 150.0))
        frame = _position_frame(applies_to=dim)
        geom = _anchor_frame(frame, Drawing(sheet=Sheet.B()), ascii_only=False)
        # Centred horizontally on the dimension, one gap below it.
        assert geom.origin[0] == pytest.approx(200.0 - geom.width / 2.0)
        assert geom.origin[1] == pytest.approx(
            150.0 - FCF_BELOW_DIMENSION_GAP_MM - geom.height)

    def test_moves_when_the_dimension_moves(self):
        # The whole point of inheriting rather than copying: a frame
        # under a dimension is not independently placed.
        dim = _MockAnchorAnnotation(pos=(200.0, 150.0))
        frame = _position_frame(applies_to=dim)
        drawing = Drawing(sheet=Sheet.B())
        before = _anchor_frame(frame, drawing, ascii_only=False).origin
        dim.pos = (260.0, 150.0)
        after = _anchor_frame(frame, drawing, ascii_only=False).origin
        assert after[0] - before[0] == pytest.approx(60.0)

    def test_carries_no_leader(self):
        # The frame's position under the dimension *is* the attachment;
        # a leader would say it points somewhere else.
        dim = _MockAnchorAnnotation(pos=(200.0, 150.0))
        geom = _anchor_frame(_position_frame(applies_to=dim),
                             Drawing(sheet=Sheet.B()), ascii_only=False)
        assert geom.leader is None

    def test_an_explicit_pos_overrides_the_inheritance(self):
        # Form 3 — the frame sits on the feature's extension line
        # rather than under the value. Same anchor, author-placed.
        dim = _MockAnchorAnnotation(pos=(200.0, 150.0))
        frame = _position_frame(applies_to=dim, pos=(90.0, 60.0))
        geom = _anchor_frame(frame, Drawing(sheet=Sheet.B()), ascii_only=False)
        assert geom.origin[0] == pytest.approx(90.0 - geom.width / 2.0)
        assert geom.origin[1] == pytest.approx(60.0 - geom.height / 2.0)

    def test_a_dimension_with_no_pos_leaves_nothing_to_inherit(self):
        frame = _position_frame(applies_to=_MockAnchorAnnotation(pos=None))
        with pytest.raises(AnchorUnresolved, match='nothing to inherit'):
            _anchor_frame(frame, Drawing(sheet=Sheet.B()), ascii_only=False)


class TestAnchorByLeaderToASurface:
    """Form 2 — the tolerance applies to a surface, so the frame points
    at one with a leader."""

    def _face_and_view(self):
        face = _MockFace('Boss1.top')
        view = _view({face: [[(0, 0), (10, 0), (10, 4), (0, 4), (0, 0)]]},
                     pos=(100.0, 100.0))
        return face, view

    def test_leader_tip_lands_on_the_face(self):
        face, view = self._face_and_view()
        frame = _flatness_frame(applies_to=view.face(face), pos=(160.0, 140.0))
        geom = _anchor_frame(frame, Drawing(sheet=Sheet.B()), ascii_only=False)
        assert geom.leader is not None
        _, tip = geom.leader
        # The face's attachment *for a frame sitting there* — the
        # no-argument default is the centroid, which item 21 retired.
        assert tip == view.face(face).attach_on_sheet((160.0, 140.0))
        # And it is on the outline rather than inside it: the projected
        # face is 10 x 4 about the view position, and the frame is up
        # and to the right, so the leader lands on the top edge.
        assert tip[1] == pytest.approx(view.pos[1] + 2.0)

    def test_leader_tail_sits_on_the_frame_box(self):
        face, view = self._face_and_view()
        frame = _flatness_frame(applies_to=view.face(face), pos=(160.0, 140.0))
        geom = _anchor_frame(frame, Drawing(sheet=Sheet.B()), ascii_only=False)
        tail, _ = geom.leader
        ox, oy = geom.origin
        on_vertical = tail[0] in (pytest.approx(ox),
                                  pytest.approx(ox + geom.width))
        on_horizontal = tail[1] in (pytest.approx(oy),
                                    pytest.approx(oy + geom.height))
        assert on_vertical or on_horizontal

    def test_without_a_pos_the_frame_offsets_from_the_face(self):
        # A surface callout with no placement is still drawable — put
        # it where a drafter would, off the feature, and let the author
        # move it. Raising here would make the common case ceremonial.
        face, view = self._face_and_view()
        frame = _flatness_frame(applies_to=view.face(face))
        geom = _anchor_frame(frame, Drawing(sheet=Sheet.B()), ascii_only=False)
        _, tip = geom.leader
        centre = (geom.origin[0] + geom.width / 2.0,
                  geom.origin[1] + geom.height / 2.0)
        assert centre[0] - tip[0] == pytest.approx(FCF_LEADER_DEFAULT_OFFSET_MM[0])
        assert centre[1] - tip[1] == pytest.approx(FCF_LEADER_DEFAULT_OFFSET_MM[1])

    def test_an_unresolvable_face_propagates_unbound_face_error(self):
        # Not swallowed into a generic "cannot place": the caller needs
        # to know it was the *anchor geometry* that failed, and
        # UnboundFaceError already carries that story.
        face = _MockFace('Handle.bottom')
        view = _view({})
        frame = _flatness_frame(applies_to=view.face(face), pos=(50.0, 50.0))
        with pytest.raises(UnboundFaceError):
            _anchor_frame(frame, Drawing(sheet=Sheet.B()), ascii_only=False)


class TestAnchorMissing:

    def test_neither_applies_to_nor_pos(self):
        with pytest.raises(AnchorUnresolved, match='neither an applies_to'):
            _anchor_frame(_position_frame(), Drawing(sheet=Sheet.B()),
                          ascii_only=False)

    def test_a_bare_pos_is_enough(self):
        # A floating frame the author placed is legitimate; the check
        # is for frames with nowhere to go, not for frames without an
        # applies_to.
        geom = _anchor_frame(_flatness_frame(pos=(80.0, 60.0)),
                             Drawing(sheet=Sheet.B()), ascii_only=False)
        assert geom.leader is None
        assert geom.origin[0] == pytest.approx(80.0 - geom.width / 2.0)


# ── The render-time datum check ───────────────────────────────────────────────

class TestDatumLettersAreCheckedAtRender:
    """Design doc §4: whether a letter exists is a render-time question,
    because a drawing is often written before the part is finished."""

    def _drawing(self, part=None):
        d = Drawing(sheet=Sheet.B())
        if part is not None:
            d.views.append(_view({}, part=part))
        return d

    def test_stands_down_when_no_part_knows_about_datums(self):
        # D5.1's Part.datums has not landed. Rejecting every frame
        # until it does would be wrong; so would silently passing
        # forever. The check reports "unanswered" and does nothing.
        assert _declared_datum_letters(self._drawing(_MockPart())) is None
        geom = _anchor_frame(_position_frame(pos=(50.0, 50.0)),
                             self._drawing(_MockPart()), ascii_only=False)
        assert geom is not None

    def test_reads_the_letters_a_part_declares(self):
        drawing = self._drawing(_DatumPart('ABC'))
        assert _declared_datum_letters(drawing) == frozenset('ABC')

    def test_unions_across_views(self):
        d = Drawing(sheet=Sheet.B())
        d.views.append(_view({}, part=_DatumPart('AB')))
        d.views.append(_view({}, part=_DatumPart('BC')))
        assert _declared_datum_letters(d) == frozenset('ABC')

    def test_a_declared_reference_frame_passes(self):
        frame = _position_frame(pos=(50.0, 50.0))
        _anchor_frame(frame, self._drawing(_DatumPart('ABC')),
                      ascii_only=False)

    def test_an_undeclared_letter_is_refused(self):
        frame = _position_frame(pos=(50.0, 50.0))
        with pytest.raises(AnchorUnresolved) as exc:
            _anchor_frame(frame, self._drawing(_DatumPart('AB')),
                          ascii_only=False)
        message = str(exc.value)
        assert 'datum C' in message
        # The message says what *is* declared, so the author can see
        # whether they mistyped or genuinely have not declared it yet.
        assert 'A, B' in message

    def test_a_composite_frames_lower_segment_is_checked_too(self):
        composite = CompositeFrame(
            upper=_position_frame(datums=(DatumReference('A'),),
                                  pos=(50.0, 50.0)),
            lower=_position_frame(zone=ToleranceZone(0.05, diametral=True),
                                  datums=(DatumReference('D'),)),
        )
        with pytest.raises(AnchorUnresolved, match='datum D'):
            _anchor_frame(composite, self._drawing(_DatumPart('A')),
                          ascii_only=False)

    def test_an_undeclared_letter_costs_the_frame_and_not_the_sheet(self,
                                                                    tmp_path):
        d = Drawing(sheet=Sheet.B())
        d.views.append(_view({}, part=_DatumPart('AB')))
        d.annotations.append(_position_frame(pos=(120.0, 120.0)))
        backend = get_backend('svg')
        out = tmp_path / 'x.svg'
        backend.render(d, out)
        assert out.is_file()
        assert len(backend.skipped) == 1
        assert 'datum C' in backend.skipped[0].reason


# ── SVG rendering (D5-7) ──────────────────────────────────────────────────────

def _frame_blocks(svg: str) -> list:
    """The inner lines of each feature-control-frame group.

    Naive slicing on the group's opening tag runs to the end of the
    file and sweeps up the title block's own rects and lines, which is
    how the first draft of these tests counted nine dividers on a
    four-divider frame.
    """
    blocks, current = [], None
    for line in svg.splitlines():
        if 'class="feature-control-frame' in line:
            current = []
            continue
        if current is None:
            continue
        if line == '    </g>':
            blocks.append('\n'.join(current))
            current = None
            continue
        current.append(line)
    return blocks


def _render_svg(annotations, tmp_path: Path, views=(), backend_name='svg',
                **backend_attrs) -> str:
    tmp_path.mkdir(parents=True, exist_ok=True)
    d = Drawing(sheet=Sheet.B())
    d.views.extend(views)
    d.annotations.extend(annotations)
    backend = get_backend(backend_name)
    for key, value in backend_attrs.items():
        setattr(backend, key, value)
    out = tmp_path / 'frame.svg'
    backend.render(d, out, strict=True)
    return out.read_text(encoding='utf-8')


class TestSVGFrameRendering:

    def test_draws_a_real_box(self, tmp_path):
        # D5-7: the SVG preview draws a segmented frame, not a text
        # blob. "Is this the frame I meant, in the right place" is only
        # answerable if the box is real.
        svg = _render_svg([_flatness_frame(pos=(100.0, 100.0))], tmp_path)
        assert '<g class="feature-control-frame"' in svg
        assert '<rect' in svg

    def test_box_matches_the_computed_geometry(self, tmp_path):
        import re

        frame = _flatness_frame(pos=(100.0, 100.0))
        geom = compute_frame_geometry(
            frame,
            origin=(100.0 - compute_frame_geometry(
                frame, origin=(0.0, 0.0)).width / 2.0,
                100.0 - FCF_ROW_HEIGHT_MM / 2.0),
        )
        svg = _render_svg([frame], tmp_path)
        rect = re.search(
            r'<rect x="([-\d.]+)" y="([-\d.]+)" '
            r'width="([-\d.]+)" height="([-\d.]+)"/>', svg)
        assert rect is not None
        assert float(rect.group(1)) == pytest.approx(geom.origin[0], abs=0.01)
        assert float(rect.group(3)) == pytest.approx(geom.width, abs=0.01)
        assert float(rect.group(4)) == pytest.approx(geom.height, abs=0.01)

    def test_emits_one_divider_per_internal_cell_boundary(self, tmp_path):
        # |⌖|⌀0.100 Ⓜ|A|BⓂ|C| — five compartments, four dividers.
        svg = _render_svg([_position_frame(pos=(150.0, 150.0))], tmp_path)
        block, = _frame_blocks(svg)
        assert block.count('<line ') == 4

    def test_cell_text_is_the_unicode_form(self, tmp_path):
        import re

        svg = _render_svg([_position_frame(pos=(150.0, 150.0))], tmp_path)
        for text in ('⌖', '⌀0.100 Ⓜ', 'A', 'C'):
            assert f'>{text}</text>' in svg
        assert '>B</text>' in svg
        assert '>Ⓜ</text>' in svg
        assert '>BⓂ</text>' not in svg
        assert '>(M)</text>' not in svg
        assert '>B(M)</text>' not in svg

        block, = _frame_blocks(svg)
        texts = re.findall(
            r'translate\(([-0-9.]+),([-0-9.]+)\)[^"]*"'
            r'[^>]*>\s*<text[^>]*>([^<]*)</text>',
            block,
        )
        contents = [content for _x, _y, content in texts]
        assert 'B' in contents
        assert 'Ⓜ' in contents
        index = contents.index('B')
        assert contents[index + 1] == 'Ⓜ'
        assert float(texts[index + 1][0]) > float(texts[index][0])

    def test_the_desc_carries_the_ascii_reading(self, tmp_path):
        # A machine reading the file — QA's sweep, a diff, a future
        # importer — gets the frame's Y14.5 reading without parsing the
        # box back out of paths, and it stays legible whatever the
        # glyph situation is.
        svg = _render_svg([_position_frame(pos=(150.0, 150.0))], tmp_path)
        assert '<desc>|POS|D0.100(M)|A|B(M)|C|</desc>' in svg

    def test_a_backend_that_wants_ascii_gets_ascii_cells(self, tmp_path):
        # D5-7's glyph fallback. Only the backend knows whether ⌖ will
        # render — D5.5's reportlab PDF has no such glyph in any of its
        # base-14 fonts — so the backend declares it and the frame asks.
        svg = _render_svg([_position_frame(pos=(150.0, 150.0))], tmp_path,
                          ascii_glyphs=True)
        assert '>POS</text>' in svg
        assert '>⌖</text>' not in svg

    def test_text_is_locally_unflipped(self, tmp_path):
        # The backend wraps the sheet in one Y-flip for engineering
        # convention; text has to flip back or it renders mirrored.
        svg = _render_svg([_flatness_frame(pos=(100.0, 100.0))], tmp_path)
        assert 'scale(1,-1)" stroke="none" fill="black">' in svg

    def test_a_leader_frame_draws_a_line_and_an_arrowhead(self, tmp_path):
        face = _MockFace('Boss1.top')
        view = _view({face: [[(0, 0), (10, 0), (10, 4), (0, 4), (0, 0)]]},
                     pos=(100.0, 100.0))
        frame = _flatness_frame(applies_to=view.face(face), pos=(160.0, 150.0))
        svg = _render_svg([frame], tmp_path, views=[view])
        block, = _frame_blocks(svg)
        assert '<polygon points=' in block          # the arrowhead
        assert block.count('<line ') == 2           # 1 divider + leader

    def test_a_frame_without_a_leader_draws_no_arrowhead(self, tmp_path):
        svg = _render_svg([_flatness_frame(pos=(100.0, 100.0))], tmp_path)
        block, = _frame_blocks(svg)
        assert '<polygon points=' not in block

    def test_composite_frame_draws_the_shared_head(self, tmp_path):
        composite = CompositeFrame(
            upper=_position_frame(zone=ToleranceZone(0.5, diametral=True),
                                  datums=(DatumReference('A'),
                                          DatumReference('B')),
                                  pos=(150.0, 150.0)),
            lower=_position_frame(zone=ToleranceZone(0.1, diametral=True),
                                  datums=(DatumReference('A'),)),
        )
        svg = _render_svg([composite], tmp_path)
        block, = _frame_blocks(svg)
        geom = compute_frame_geometry(composite, origin=(0.0, 0.0))
        # One rect, and the head divider plus the two rows' internal
        # dividers plus the one horizontal segment divider.
        assert block.count('<rect') == 1
        expected = 1 + sum(max(len(row) - 1, 0) for row in geom.rows) + 1
        assert block.count('<line ') == expected
        assert block.count('>⌖</text>') == 1

    def test_rendering_is_deterministic(self, tmp_path):
        # Two renders of the same drawing must be byte-identical, or a
        # git-native CAD tool produces a diff on every export.
        frame = _position_frame(pos=(150.0, 150.0))
        first = _render_svg([frame], tmp_path / 'a')
        second = _render_svg([frame], tmp_path / 'b')
        assert first == second


# ── Strict mode ───────────────────────────────────────────────────────────────

def test_strict_mode_raises_on_an_unanchorable_frame(tmp_path):
    # PR #29's contract, now covering the D5.3 anchor errors: --strict
    # is for a caller that would rather fail than ship an incomplete
    # drawing.
    d = Drawing(sheet=Sheet.B())
    d.annotations.append(_position_frame())
    backend = get_backend('svg')
    with pytest.raises(AnchorUnresolved):
        backend.render(d, tmp_path / 'x.svg', strict=True)
    # Recorded before the re-raise, so the caller can still say which
    # annotation lost.
    assert len(backend.skipped) == 1


def test_pdf_backend_draws_a_frame(tmp_path):
    # Until D5.5 this asserted the frame was a recorded skip on the PDF
    # backend, because nothing could draw one there. D5.5 is that
    # commit, so the expectation moves: it draws, and nothing is
    # skipped. The contract those assertions protected — a frame the
    # backend cannot draw is recorded, never silently dropped — is
    # unchanged and still covered above.
    pytest.importorskip('reportlab')
    d = Drawing(sheet=Sheet.B())
    d.annotations.append(_flatness_frame(pos=(100.0, 100.0)))
    backend = get_backend('pdf')
    out = tmp_path / 'x.pdf'
    backend.render(d, out, strict=True)

    assert backend.skipped == []
    assert out.stat().st_size > 0


def test_pdf_uses_the_ascii_text_form(tmp_path):
    # The font the PDF backend has cannot draw nine of the fourteen
    # characteristic glyphs or either material modifier, so it asks for
    # the ASCII form of D5-6 rather than shipping a frame half full of
    # notdef boxes. The flag is what carries that decision.
    pytest.importorskip('reportlab')
    backend = get_backend('pdf')
    assert backend.ascii_glyphs is True


# ── Where a leader lands on a face ────────────────────────────────────────────

class TestTheRegionKnowsItsBoundary:
    """STATUS §4 item 21: a leader stops *on* the feature, not inside it.

    The released `bracket_gdt` sheet had datum A (`Boss1.bottom`,
    back-facing) and its flatness frame (`Boss1.top`, front-facing)
    resolving to the same point — the plate's centre — because both
    faces project to the same outline and the attachment was that
    outline's centroid. A's leader crossed the whole part to reach it.

    Datums B and C on the same sheet were right, and the reason is the
    rule below: they are edge-on, their regions are lines, and a line's
    centroid is already on the feature. So the fix must move a face with
    area and leave an edge-on one exactly where it was.
    """

    #: A 10 x 4 rectangle about the origin, in view-local mm.
    RECT = ((-5.0, -2.0), (5.0, -2.0), (5.0, 2.0), (-5.0, 2.0))

    def _region(self, points):
        from kenforma.drawing.view.orthographic import (
            FACE_REGION_FROM_POLYLINES, FaceRegion,
        )
        return FaceRegion(points=points, source=FACE_REGION_FROM_POLYLINES)

    def test_a_rectangle_has_a_four_point_hull(self):
        assert len(self._region(self.RECT).hull) == 4

    def test_interior_points_do_not_join_the_hull(self):
        region = self._region(self.RECT + ((0.0, 0.0), (1.0, 1.0)))

        assert len(region.hull) == 4
        assert (0.0, 0.0) not in region.hull

    def test_a_face_with_area_is_not_edge_on(self):
        assert self._region(self.RECT).is_edge_on is False

    def test_a_line_is_edge_on(self):
        assert self._region(((0.0, -3.0), (0.0, 3.0))).is_edge_on is True

    def test_collinear_points_are_edge_on(self):
        """Three points on one line still project to a line. A hull of
        three *points* is not a hull of three *corners*."""
        line = ((0.0, -3.0), (0.0, 0.0), (0.0, 3.0))

        assert self._region(line).is_edge_on is True

    def test_an_edge_on_region_keeps_its_centroid(self):
        """Datums B and C. Their centroid is already on the feature, so
        the rule must not move them."""
        region = self._region(((0.0, -3.0), (0.0, 3.0)))

        assert region.boundary_point_toward((50.0, 50.0)) == region.centroid

    def test_a_leader_from_above_lands_on_the_top_edge(self):
        region = self._region(self.RECT)

        x, y = region.boundary_point_toward((0.0, 40.0))

        assert y == pytest.approx(2.0)
        assert x == pytest.approx(0.0)

    def test_a_leader_from_the_right_lands_on_the_right_edge(self):
        region = self._region(self.RECT)

        x, y = region.boundary_point_toward((40.0, 0.0))

        assert x == pytest.approx(5.0)
        assert y == pytest.approx(0.0)

    def test_the_landing_point_is_between_the_centre_and_the_symbol(self):
        """Which is the property that stops a leader crossing the face:
        it lands on the near side, never the far one."""
        region = self._region(self.RECT)
        target = (40.0, 30.0)

        x, y = region.boundary_point_toward(target)

        assert 0.0 < x < target[0]
        assert 0.0 < y < target[1]

    def test_a_target_on_the_centroid_falls_back_to_it(self):
        """No direction to cast a ray along. The caller still gets a
        usable point rather than nothing."""
        region = self._region(self.RECT)

        assert region.boundary_point_toward(region.centroid) == region.centroid

    def test_two_opposite_symbols_land_on_opposite_sides(self):
        """The whole point: two faces that share an outline are no
        longer told to attach at the same place."""
        region = self._region(self.RECT)

        above = region.boundary_point_toward((0.0, 40.0))
        below = region.boundary_point_toward((0.0, -40.0))

        assert above != below
        assert above[1] > 0.0 > below[1]


class TestFromSheetIsTheInverseOfToSheet:
    """``to_sheet`` had no inverse, which is why an annotation could not
    say where it sat in the view's own frame."""

    def _view(self):
        face = _MockFace('Boss1.top')
        return _view({face: [[(0, 0), (10, 0), (10, 4), (0, 4), (0, 0)]]},
                     pos=(100.0, 100.0))

    def test_a_round_trip_returns_the_point(self):
        view = self._view()
        for point in ((0.0, 0.0), (3.0, -7.5), (-11.25, 2.5)):
            assert view.from_sheet(view.to_sheet(point)) == pytest.approx(point)

    def test_the_view_position_maps_to_the_bbox_centre(self):
        view = self._view()

        assert view.from_sheet(view.pos) == pytest.approx((5.0, 2.0))
