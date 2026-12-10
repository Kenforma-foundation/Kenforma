"""
tests/test_drawing_view_orthographic.py
========================================
Pure-Python tests for ``kenforma.drawing.view`` (Phase D2 Commit 3).

Covers the data structures, ABC integration, and ViewPoint resolution
against synthetic ``HiddenLineData``. Does NOT exercise OCC — the
HLR pipeline itself is tested in ``test_drawing_view_occ.py``, which
runs only where pythonocc-core is installed.

Strategy: most tests inject a pre-built ``HiddenLineData`` into a
view's ``_hidden_line_data`` cache, bypassing the OCC pipeline. This
exercises every code path downstream of HLR (ViewPoint construction,
resolution, centroid + corner lookup, error handling) without needing
OCC at test time.
"""

from __future__ import annotations

from dataclasses import dataclass

import pytest

from kenforma.drawing import Drawing, Sheet, View
from kenforma.drawing.view import (
    OrthographicView,
    ViewPoint,
    HiddenLineData,
    PROJECTION_DIRECTIONS,
    UnboundFaceError,
    UnknownEndpointError,
)


# ── Synthetic fixtures ───────────────────────────────────────────────────────

class _MockPart:
    """Minimal Part stand-in. Real OrthographicView only touches
    ``part.name`` until HLR runs, and we bypass HLR here."""
    def __init__(self, name='mock'):
        self.name = name


@dataclass(frozen=True)
class _MockFace:
    """Stands in for a NamedFace. Frozen so it's dict-key-safe."""
    identifier: str


def _synthetic_hld(face_polylines: dict = None) -> HiddenLineData:
    """Build a HiddenLineData from a {face: [polyline, ...]} mapping.

    Each polyline is also appended to ``visible_sharp`` so ``bbox`` and
    ``all_visible`` are populated. The bbox is recomputed.
    """
    d = HiddenLineData()
    if face_polylines:
        for face, polylines in face_polylines.items():
            d.face_to_polylines[face] = list(polylines)
            d.visible_sharp.extend(polylines)
    d.recompute_bbox()
    return d


# ── HiddenLineData ───────────────────────────────────────────────────────────

class TestHiddenLineData:
    def test_empty_construction(self):
        d = HiddenLineData()
        assert d.visible_sharp == []
        assert d.visible_smooth == []
        assert d.visible_outline == []
        assert d.hidden_sharp == []
        assert d.hidden_smooth == []
        assert d.face_to_polylines == {}
        assert d.edge_endpoints == {}
        assert d.bbox is None
        assert d.n_polylines() == 0

    def test_all_visible_concatenates(self):
        d = HiddenLineData(
            visible_sharp=[[(0, 0), (1, 0)]],
            visible_smooth=[[(0, 0), (0, 1)]],
            visible_outline=[[(1, 0), (1, 1)]],
            hidden_sharp=[[(5, 5), (6, 6)]],
        )
        visible = d.all_visible()
        assert len(visible) == 3
        # Hidden is excluded from visible
        assert [(5, 5), (6, 6)] not in visible

    def test_all_hidden_concatenates(self):
        d = HiddenLineData(
            hidden_sharp=[[(0, 0), (1, 0)]],
            hidden_smooth=[[(0, 0), (0, 1)]],
            visible_sharp=[[(5, 5), (6, 6)]],
        )
        hidden = d.all_hidden()
        assert len(hidden) == 2
        assert [(5, 5), (6, 6)] not in hidden

    def test_n_polylines_counts_all_categories(self):
        d = HiddenLineData(
            visible_sharp=[[(0, 0)], [(1, 1)]],
            visible_smooth=[[(2, 2)]],
            visible_outline=[[(3, 3)]],
            hidden_sharp=[[(4, 4)], [(5, 5)]],
            hidden_smooth=[[(6, 6)]],
        )
        assert d.n_polylines() == 7

    def test_recompute_bbox_over_visible_only(self):
        # Visible spans [0, 10]; hidden extends to 100 but doesn't
        # affect the bbox.
        d = HiddenLineData(
            visible_sharp=[[(0, 0), (10, 10)]],
            hidden_sharp=[[(100, 100), (200, 200)]],
        )
        d.recompute_bbox()
        assert d.bbox == (0, 0, 10, 10)

    def test_recompute_bbox_no_visible_returns_none(self):
        d = HiddenLineData(hidden_sharp=[[(0, 0), (1, 1)]])
        d.recompute_bbox()
        assert d.bbox is None

    def test_polylines_for_face(self):
        f1 = _MockFace('extrude_0.top')
        f2 = _MockFace('extrude_0.side_0')
        d = _synthetic_hld({
            f1: [[(0, 0), (10, 0), (10, 10), (0, 10), (0, 0)]],
            f2: [[(0, 0), (10, 0)]],
        })
        assert len(d.polylines_for_face(f1)) == 1
        assert len(d.polylines_for_face(f2)) == 1
        # Unknown face → empty list, not KeyError
        assert d.polylines_for_face(_MockFace('nope')) == []


# ── PROJECTION_DIRECTIONS ────────────────────────────────────────────────────

class TestProjectionDirections:
    def test_all_seven_views_present(self):
        expected = {'front', 'back', 'top', 'bottom', 'right', 'left', 'iso'}
        assert set(PROJECTION_DIRECTIONS) == expected

    def test_orthographic_dirs_are_axis_aligned(self):
        # The six non-iso views are unit vectors along ±X, ±Y, ±Z.
        for name in ('front', 'back', 'top', 'bottom', 'right', 'left'):
            v = PROJECTION_DIRECTIONS[name]
            mag2 = sum(c * c for c in v)
            assert abs(mag2 - 1.0) < 1e-6, f'{name} not unit: {v}'
            n_zero = sum(1 for c in v if c == 0.0)
            assert n_zero == 2, f'{name} should be axis-aligned: {v}'

    def test_iso_is_unit_vector(self):
        v = PROJECTION_DIRECTIONS['iso']
        mag2 = sum(c * c for c in v)
        # Iso is (-1,+1,-1)/√3 rounded to 4 d.p. — magnitude very close to 1.0
        assert abs(mag2 - 1.0) < 1e-3

    def test_opposite_views_are_negatives(self):
        for a, b in [('front', 'back'), ('top', 'bottom'), ('right', 'left')]:
            va = PROJECTION_DIRECTIONS[a]
            vb = PROJECTION_DIRECTIONS[b]
            for ca, cb in zip(va, vb):
                assert ca == -cb, f'{a} vs {b}: {va} vs {vb}'


# ── OrthographicView construction ────────────────────────────────────────────

class TestOrthographicViewConstruction:
    def test_minimal(self):
        part = _MockPart()
        v = OrthographicView(part=part, projection='top', pos=(50, 100))
        assert v.part is part
        assert v.projection == 'top'
        assert v.pos == (50, 100)
        assert v.scale is None
        assert v.look_dir is None

    def test_is_a_view(self):
        v = OrthographicView(part=_MockPart(), projection='front', pos=(0, 0))
        assert isinstance(v, View)

    def test_requires_part(self):
        with pytest.raises(ValueError, match='requires a part'):
            OrthographicView(projection='front', pos=(0, 0))

    def test_rejects_unknown_projection(self):
        with pytest.raises(ValueError, match='must be one of'):
            OrthographicView(part=_MockPart(), projection='isometric')

    def test_custom_look_dir_bypasses_projection_validation(self):
        # An unrecognized projection name is OK if look_dir is given —
        # the look_dir wins.
        v = OrthographicView(
            part=_MockPart(),
            projection='nonstandard',
            pos=(0, 0),
            look_dir=(1, 1, 1),
        )
        assert v.effective_look_dir == (1, 1, 1)

    def test_pos_normalized_to_tuple(self):
        v = OrthographicView(part=_MockPart(), projection='top', pos=[10, 20])
        assert v.pos == (10, 20)
        assert isinstance(v.pos, tuple)

    def test_effective_look_dir_from_projection(self):
        v = OrthographicView(part=_MockPart(), projection='top', pos=(0, 0))
        assert v.effective_look_dir == PROJECTION_DIRECTIONS['top']

    def test_effective_look_dir_override(self):
        v = OrthographicView(
            part=_MockPart(),
            projection='top',
            pos=(0, 0),
            look_dir=(0.5, 0.5, 0.5),
        )
        # Explicit look_dir wins over projection name
        assert v.effective_look_dir == (0.5, 0.5, 0.5)


# ── Drawing integration ──────────────────────────────────────────────────────

class TestDrawingIntegration:
    def test_orthographic_view_registers_on_drawing(self):
        d = Drawing(sheet=Sheet.B())
        v = OrthographicView(part=_MockPart(), projection='top', pos=(50, 100))
        result = d.view(v)
        assert result is v
        assert d.views == [v]

    def test_multiple_views_on_one_drawing(self):
        d = Drawing(sheet=Sheet.B())
        part = _MockPart()
        top   = d.view(OrthographicView(part=part, projection='top',   pos=(50, 200)))
        front = d.view(OrthographicView(part=part, projection='front', pos=(50, 100)))
        right = d.view(OrthographicView(part=part, projection='right', pos=(200, 100)))
        assert len(d.views) == 3
        assert d.views == [top, front, right]


# ── ViewPoint construction ───────────────────────────────────────────────────

class TestViewPointConstruction:
    def test_endpoint_returns_viewpoint(self):
        v = OrthographicView(part=_MockPart(), projection='top', pos=(0, 0))
        face = _MockFace('extrude_0.top')
        vp = v.endpoint(face)
        assert isinstance(vp, ViewPoint)
        assert vp.view is v
        assert vp.geom_ref is face
        assert vp.at == 'centroid'

    def test_endpoint_does_not_trigger_hlr(self):
        # Crucial: constructing a ViewPoint must NOT call into OCC.
        # The view has no _hidden_line_data injected; if endpoint()
        # triggered HLR, it would fail (no OCC in sandbox).
        v = OrthographicView(part=_MockPart(), projection='top', pos=(0, 0))
        face = _MockFace('extrude_0.top')
        # Should succeed without HLR
        v.endpoint(face)
        assert v._hidden_line_data is None    # cache untouched

    def test_endpoint_at_parameter(self):
        v = OrthographicView(part=_MockPart(), projection='top', pos=(0, 0))
        face = _MockFace('extrude_0.top')
        vp = v.endpoint(face, at='corner_2')
        assert vp.at == 'corner_2'

    def test_viewpoint_is_frozen(self):
        v = OrthographicView(part=_MockPart(), projection='top', pos=(0, 0))
        vp = v.endpoint(_MockFace('x'))
        with pytest.raises(Exception):    # FrozenInstanceError
            vp.at = 'centroid'

    def test_viewpoints_equal_by_value(self):
        v = OrthographicView(part=_MockPart(), projection='top', pos=(0, 0))
        face = _MockFace('x')
        vp1 = v.endpoint(face, at='centroid')
        vp2 = v.endpoint(face, at='centroid')
        # Same view + same face + same at → equal ViewPoints
        assert vp1 == vp2


# ── ViewPoint resolution (against synthetic HLR data) ────────────────────────

class TestViewPointResolution:
    """Inject a synthetic HiddenLineData into the view's cache and
    verify resolution finds the right points without invoking OCC."""

    def _view_with_data(self, face_polylines):
        v = OrthographicView(part=_MockPart(), projection='top', pos=(50, 100))
        v._hidden_line_data = _synthetic_hld(face_polylines)
        return v

    def test_centroid_of_single_face(self):
        face = _MockFace('top_face')
        # Square from (0,0) to (10,10) — bbox center is dead center
        v = self._view_with_data({
            face: [[(0, 0), (10, 0), (10, 10), (0, 10), (0, 0)]],
        })
        vp = v.endpoint(face, at='centroid')
        x, y = vp.resolve()
        # bbox spans [0, 10] in both dimensions → center (5, 5)
        assert (x, y) == (5.0, 5.0)

    def test_corner_zero(self):
        face = _MockFace('top_face')
        v = self._view_with_data({
            face: [[(0, 0), (10, 0), (10, 10), (0, 10)]],
        })
        vp = v.endpoint(face, at='corner_0')
        x, y = vp.resolve()
        # Corner 0 is the first endpoint encountered
        assert (x, y) == (0, 0)

    def test_corner_indexing(self):
        face = _MockFace('top_face')
        v = self._view_with_data({
            face: [[(0, 0), (10, 0)], [(10, 0), (10, 10)]],
        })
        # Edge 1 endpoints: (0,0), (10,0). Edge 2 endpoints: (10,0), (10,10).
        # Dedup: (0,0), (10,0), (10,10) — three corners.
        for i in range(3):
            vp = v.endpoint(face, at=f'corner_{i}')
            x, y = vp.resolve()    # should not raise

    def test_corner_dedup(self):
        """Polyline endpoints shared across edges (a real face corner)
        appear in the corner list only once."""
        face = _MockFace('top_face')
        v = self._view_with_data({
            face: [
                [(0, 0), (10, 0)],     # edge 1: endpoints (0,0), (10,0)
                [(10, 0), (10, 10)],   # edge 2: endpoints (10,0), (10,10)
                [(10, 10), (0, 10)],   # edge 3
                [(0, 10), (0, 0)],     # edge 4: closes back to (0,0)
            ],
        })
        # Four distinct corners despite eight endpoints
        from kenforma.drawing.view.orthographic import _corners_of_polylines
        data = v._hidden_line_data
        corners = _corners_of_polylines(data.face_to_polylines[face])
        assert len(corners) == 4

    def test_unbound_face_raises_clearly(self):
        face_in_view = _MockFace('top_face')
        face_not_in_view = _MockFace('missing_face')
        v = self._view_with_data({face_in_view: [[(0, 0), (1, 0)]]})
        vp = v.endpoint(face_not_in_view)
        with pytest.raises(UnboundFaceError):
            vp.resolve()

    def test_unbound_face_error_is_keyerror_subclass(self):
        # Old code paths that catch KeyError still work.
        face = _MockFace('missing')
        v = self._view_with_data({})
        vp = v.endpoint(face)
        with pytest.raises(KeyError):
            vp.resolve()

    def test_unknown_at_raises(self):
        face = _MockFace('x')
        v = self._view_with_data({face: [[(0, 0), (1, 0)]]})
        vp = v.endpoint(face, at='middle_of_the_road')
        with pytest.raises(UnknownEndpointError):
            vp.resolve()

    def test_corner_out_of_range_raises(self):
        face = _MockFace('x')
        # Only two corner candidates (the two endpoints of one edge)
        v = self._view_with_data({face: [[(0, 0), (10, 0)]]})
        vp = v.endpoint(face, at='corner_99')
        with pytest.raises(UnknownEndpointError):
            vp.resolve()

    def test_resolve_caches_hlr(self):
        # First resolve uses the injected cache; subsequent resolves
        # don't recompute. We verify this by checking that the data
        # object survives.
        face = _MockFace('x')
        v = self._view_with_data({face: [[(0, 0), (10, 0)]]})
        orig_data = v._hidden_line_data
        vp = v.endpoint(face)
        vp.resolve()
        assert v._hidden_line_data is orig_data    # untouched, not replaced


class TestNamedEdgeDispatch:
    """Verify _resolve_geom_point dispatches to _resolve_edge_point
    when a NamedEdge is passed.

    Full OCC-based resolution lives in the OCC-gated test suite. Here
    we verify:
      - NamedEdge geom_refs are recognized and routed to the edge path
      - The edge path uses the correct ``at`` selectors
      - Unknown ``at`` for a NamedEdge raises UnknownEndpointError
        with a clear message
    """

    def test_unknown_at_for_namededge_raises(self):
        """``at='bogus'`` on a NamedEdge raises UnknownEndpointError
        with a NamedEdge-specific message (not the NamedFace one)."""
        from kenforma.geometry.edge import NamedEdge
        from kenforma.geometry.face import NamedFace, FaceStatus

        nf = NamedFace(identifier='Boss1.top',
                        status=FaceStatus.ACTIVE, created_by='Boss1')
        ne = NamedEdge(identifier='Boss1.top.edge_0',
                        parent_face=nf, index=0)
        v = OrthographicView(part=_MockPart(), projection='top', pos=(0, 0))
        vp = v.endpoint(ne, at='bogus_selector')
        with pytest.raises(UnknownEndpointError) as exc_info:
            vp.resolve()
        # Message should mention 'NamedEdge' specifically — NOT the
        # NamedFace message about 'centroid' or 'corner_<i>'
        msg = str(exc_info.value)
        assert 'NamedEdge' in msg
        assert "'start'" in msg
        assert "'end'" in msg
        assert "'midpoint'" in msg

    def test_endpoint_constructs_viewpoint_for_namededge(self):
        """``view.endpoint(named_edge, at='start')`` should construct
        a ViewPoint successfully (resolution happens later)."""
        from kenforma.geometry.edge import NamedEdge
        from kenforma.geometry.face import NamedFace, FaceStatus

        nf = NamedFace(identifier='Boss1.top',
                        status=FaceStatus.ACTIVE, created_by='Boss1')
        ne = NamedEdge(identifier='Boss1.top.edge_0',
                        parent_face=nf, index=0)
        v = OrthographicView(part=_MockPart(), projection='top', pos=(0, 0))
        # Should not raise — ViewPoint construction is lazy
        vp_start = v.endpoint(ne, at='start')
        vp_end = v.endpoint(ne, at='end')
        vp_mid = v.endpoint(ne, at='midpoint')
        assert vp_start.geom_ref is ne
        assert vp_start.at == 'start'
        assert vp_end.at == 'end'
        assert vp_mid.at == 'midpoint'
