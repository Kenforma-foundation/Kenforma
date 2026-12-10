"""
tests/test_drawing_view_detail.py
=================================
Tests for ``kenforma.drawing.view.detail.DetailView`` and
``kenforma.drawing.annotation.detail_callout.DetailCallout`` — Phase D3
Thread B, Commit B3.

Two layers:

1. **Pure-Python attribute model** — DetailView construction,
   validation, View ABC inheritance (move_to), letter source /
   ``DETAIL A`` caption, DetailCallout construction,
   ``uses_default_tolerance`` semantics.

2. **SVG render path** — stub views with pre-populated HLR data:
   the callout emits ``<g class="detail-callout">`` with circle,
   leader, and "DETAIL X" text; the view itself emits
   ``<g class="detail-label">`` with the view title.

OCC-heavy tests (the full clip + project roundtrip) live in
``test_drawing_view_detail_occ.py`` and skip when pythonocc isn't
available.
"""

from __future__ import annotations

import math

import pytest

from kenforma.drawing.view.detail import (
    DetailView,
    next_detail_letter,
    detail_caption,
    DETAIL_LABEL_FONT_MM,
    DETAIL_LABEL_GAP_MM,
)
from kenforma.drawing.view.orthographic import OrthographicView
from kenforma.drawing.view._hidden_line import HiddenLineData
from kenforma.drawing.annotation.detail_callout import DetailCallout


# ── Fake-part for ctor tests (no OCC) ─────────────────────────────────────────

class _FakePart:
    def __init__(self, name='fake'):
        self.name = name

    def named_faces(self):
        return []


# ── DetailView attribute model ────────────────────────────────────────────────

class TestDetailViewConstruction:

    def test_minimal_construction(self):
        dv = DetailView(part=_FakePart(), projection='front',
                        center_3d=(10, 20, 5), radius_3d=3.0)
        assert dv.projection == 'front'
        assert dv.center_3d == (10, 20, 5)
        assert dv.radius_3d == 3.0

    def test_inherits_orthographic_view(self):
        dv = DetailView(part=_FakePart(), projection='front',
                        center_3d=(0, 0, 0), radius_3d=1.0)
        assert isinstance(dv, OrthographicView)

    def test_part_required(self):
        # OrthographicView's __post_init__ enforces non-None part.
        with pytest.raises(ValueError, match='requires a part'):
            DetailView(projection='front', center_3d=(0, 0, 0), radius_3d=1.0)

    def test_scale_defaults_to_none(self):
        # Inherited from OrthographicView. Users typically set scale=2.0
        # or higher for detail views but None is the valid default.
        dv = DetailView(part=_FakePart(), projection='front',
                        center_3d=(0, 0, 0), radius_3d=1.0)
        assert dv.scale is None

    def test_explicit_scale(self):
        dv = DetailView(part=_FakePart(), projection='front',
                        center_3d=(0, 0, 0), radius_3d=1.0, scale=4.0)
        assert dv.scale == 4.0

    def test_unset_label_captions_as_a(self):
        dv = DetailView(part=_FakePart(), projection='front',
                        center_3d=(0, 0, 0), radius_3d=1.0)
        assert dv.label is None
        assert dv.resolved_letter() == 'A'
        assert dv.caption() == 'DETAIL A'


class TestDetailViewValidation:

    def test_zero_radius_rejected(self):
        with pytest.raises(ValueError, match='radius_3d > 0'):
            DetailView(part=_FakePart(), projection='front',
                       center_3d=(0, 0, 0), radius_3d=0.0)

    def test_negative_radius_rejected(self):
        with pytest.raises(ValueError, match='radius_3d > 0'):
            DetailView(part=_FakePart(), projection='front',
                       center_3d=(0, 0, 0), radius_3d=-1.0)

    def test_invalid_projection_still_rejected(self):
        with pytest.raises(ValueError, match='projection must be one of'):
            DetailView(part=_FakePart(), projection='nope',
                       center_3d=(0, 0, 0), radius_3d=1.0)

    def test_empty_label_rejected(self):
        with pytest.raises(ValueError, match='must be letters'):
            DetailView(part=_FakePart(), projection='front',
                       center_3d=(0, 0, 0), radius_3d=1.0, label='')

    def test_non_letter_label_rejected(self):
        with pytest.raises(ValueError, match='must be letters'):
            DetailView(part=_FakePart(), projection='front',
                       center_3d=(0, 0, 0), radius_3d=1.0, label='1')


class TestDetailLetterSource:
    """The letter names the magnified region.

    Author writes ``label=``. ``Drawing.view()`` fills in the next
    unused letter when they don't. A view with no drawing still
    captions as A, so a lone detail is never unlabelled. The pool is
    independent of ``SectionView`` letters.
    """

    def test_author_letter_is_normalised(self):
        dv = DetailView(part=_FakePart(), projection='front',
                        center_3d=(0, 0, 0), radius_3d=1.0, label='b')
        assert dv.label == 'B'
        assert dv.caption() == 'DETAIL B'

    def test_caption_is_detail_plus_letter(self):
        assert detail_caption('A') == 'DETAIL A'
        assert detail_caption('AA') == 'DETAIL AA'

    def test_scaled_detail_has_a_scale_line(self):
        from kenforma.drawing.document import Drawing
        from kenforma.drawing.sheet import Sheet

        drawing = Drawing(sheet=Sheet.C(scale='1:1'))
        view = drawing.view(DetailView(
            part=_FakePart(), projection='front',
            center_3d=(0, 0, 0), radius_3d=1.0, scale=4.0, label='A'))
        assert view.caption() == 'DETAIL A'
        assert view.scale_caption() == 'SCALE 4:1'

    def test_a_detail_at_the_sheet_scale_has_no_scale_line(self):
        from kenforma.drawing.document import Drawing
        from kenforma.drawing.sheet import Sheet

        drawing = Drawing(sheet=Sheet.C(scale='1:1'))
        view = drawing.view(DetailView(
            part=_FakePart(), projection='front',
            center_3d=(0, 0, 0), radius_3d=1.0, scale=1.0, label='A'))
        assert view.caption() == 'DETAIL A'
        assert view.scale_caption() is None

    def test_next_letter_skips_used(self):
        assert next_detail_letter([]) == 'A'
        assert next_detail_letter({'A'}) == 'B'
        assert next_detail_letter({'A', 'B', 'C'}) == 'D'

    def test_next_letter_wraps_to_double(self):
        used = {chr(ord('A') + i) for i in range(26)}
        assert next_detail_letter(used) == 'AA'

    def test_drawing_assigns_a_then_b(self):
        from kenforma.drawing.document import Drawing
        from kenforma.drawing.sheet import Sheet

        d = Drawing(sheet=Sheet.B())
        first = d.view(DetailView(
            part=_FakePart(), projection='front',
            center_3d=(0, 0, 0), radius_3d=1.0))
        second = d.view(DetailView(
            part=_FakePart(), projection='front',
            center_3d=(0, 0, 0), radius_3d=1.0))
        assert first.label == 'A'
        assert second.label == 'B'
        assert first.caption() == 'DETAIL A'
        assert second.caption() == 'DETAIL B'

    def test_drawing_does_not_overwrite_an_author_letter(self):
        from kenforma.drawing.document import Drawing
        from kenforma.drawing.sheet import Sheet

        d = Drawing(sheet=Sheet.B())
        named = d.view(DetailView(
            part=_FakePart(), projection='front',
            center_3d=(0, 0, 0), radius_3d=1.0, label='C'))
        auto = d.view(DetailView(
            part=_FakePart(), projection='front',
            center_3d=(0, 0, 0), radius_3d=1.0))
        assert named.label == 'C'
        # C is taken, so the unset view becomes A, not D — unused
        # first, not "one past the author's letter".
        assert auto.label == 'A'

    def test_same_author_letter_on_two_views_is_allowed(self):
        """Same region, two sheets (or two views) share a letter."""
        from kenforma.drawing.document import Drawing
        from kenforma.drawing.sheet import Sheet

        d = Drawing(sheet=Sheet.B())
        one = d.view(DetailView(
            part=_FakePart(), projection='front',
            center_3d=(0, 0, 0), radius_3d=1.0, label='A'))
        two = d.view(DetailView(
            part=_FakePart(), projection='front',
            center_3d=(0, 0, 0), radius_3d=1.0, label='A'))
        assert one.caption() == two.caption() == 'DETAIL A'

    def test_section_and_detail_letters_are_independent(self):
        """SECTION A-A and DETAIL A are different identifiers."""
        from kenforma.drawing.document import Drawing
        from kenforma.drawing.sheet import Sheet
        from kenforma.drawing.view.section import SectionView

        d = Drawing(sheet=Sheet.B())
        section = d.view(SectionView(part=_FakePart(), projection='front'))
        detail = d.view(DetailView(
            part=_FakePart(), projection='front',
            center_3d=(0, 0, 0), radius_3d=1.0))
        assert section.caption() == 'SECTION A-A'
        assert detail.caption() == 'DETAIL A'


class TestDetailViewMoveTo:
    """DetailView inherits move_to from the View ABC."""

    def test_move_to_works(self):
        dv = DetailView(part=_FakePart(), projection='front',
                        center_3d=(0, 0, 0), radius_3d=1.0)
        dv.move_to(150.5, 200.25)
        assert dv.pos == (150.5, 200.25)

    def test_move_to_returns_self(self):
        dv = DetailView(part=_FakePart(), projection='front',
                        center_3d=(0, 0, 0), radius_3d=1.0)
        assert dv.move_to(10, 20) is dv


# ── DetailCallout attribute model ─────────────────────────────────────────────

class TestDetailCalloutConstruction:

    def test_minimal_construction(self):
        dv = DetailView(part=_FakePart(), projection='front',
                        center_3d=(10, 20, 5), radius_3d=3.0)
        parent = OrthographicView(part=_FakePart(), projection='front')
        cb = DetailCallout(detail_view=dv, parent_view=parent)
        assert cb.detail_view is dv
        assert cb.parent_view is parent
        assert cb.label == 'A'                      # default
        assert cb.leader_direction == (1.0, 1.0)    # default

    def test_explicit_label_and_direction(self):
        dv = DetailView(part=_FakePart(), projection='front',
                        center_3d=(0, 0, 0), radius_3d=1.0)
        parent = OrthographicView(part=_FakePart(), projection='front')
        cb = DetailCallout(
            detail_view=dv, parent_view=parent,
            label='B', leader_direction=(-1.0, 0.5),
        )
        assert cb.label == 'B'
        assert cb.leader_direction == (-1.0, 0.5)

    def test_uses_default_tolerance_returns_false(self):
        # A callout has no tolerance concept; it should never trip the
        # "annotations that used the default tolerance" export warning.
        dv = DetailView(part=_FakePart(), projection='front',
                        center_3d=(0, 0, 0), radius_3d=1.0)
        parent = OrthographicView(part=_FakePart(), projection='front')
        cb = DetailCallout(detail_view=dv, parent_view=parent)
        assert cb.uses_default_tolerance() is False


# ── DetailCallout SVG render path ─────────────────────────────────────────────

class _StubParentView(OrthographicView):
    """An OrthographicView with HLR data pre-populated so the callout's
    render path can run without OCC. The callout's
    ``_project_centre_through_parent`` still needs OCC (it builds a
    projector) — that path is tested in the OCC-gated suite. Here we
    exercise the sheet-coord math and the SVG emission given a known
    2D centre."""

    def __post_init__(self):
        super().__post_init__()
        # Pre-populate HLR data with a non-degenerate bbox.
        data = HiddenLineData()
        data.bbox = (-10.0, -10.0, 10.0, 10.0)
        self._hidden_line_data = data


class _StubDetailCallout(DetailCallout):
    """A DetailCallout that overrides ``_project_centre_through_parent``
    to return a canned 2D point, bypassing the OCC projector. Lets us
    test the render path in pure-Python sandbox."""

    canned_centre: tuple = (0.0, 0.0)

    def _project_centre_through_parent(self) -> tuple:
        return self.canned_centre


class TestDetailCalloutRender:

    def _render_to_lines(self, callout) -> str:
        """Run the callout's render method and return the SVG fragment."""
        from kenforma.drawing.backend.svg import SVGBackend
        backend = SVGBackend()
        backend._sheet_height_mm = 297.0
        # `drawing` argument is unused by DetailCallout.render — pass None.
        callout.render(backend, None)
        return '\n'.join(backend._lines)

    def _make_callout(self, **overrides):
        """Build a stub callout with sensible defaults that can be overridden."""
        part = _FakePart()
        dv = DetailView(
            part=part, projection='front',
            center_3d=overrides.pop('center_3d', (0, 0, 0)),
            radius_3d=overrides.pop('radius_3d', 5.0),
            scale=overrides.pop('detail_scale', 2.0),
        )
        parent = _StubParentView(
            part=part, projection='front',
            pos=overrides.pop('parent_pos', (200, 150)),
            scale=overrides.pop('parent_scale', 1.0),
        )
        callout = _StubDetailCallout(
            detail_view=dv, parent_view=parent,
            label=overrides.pop('label', 'A'),
            leader_direction=overrides.pop('leader_direction', (1.0, 1.0)),
        )
        callout.canned_centre = overrides.pop('canned_centre', (0.0, 0.0))
        return callout

    def test_emits_detail_callout_group(self):
        callout = self._make_callout()
        out = self._render_to_lines(callout)
        assert 'class="detail-callout"' in out

    def test_emits_circle(self):
        callout = self._make_callout()
        out = self._render_to_lines(callout)
        assert '<circle ' in out

    def test_emits_leader_line(self):
        callout = self._make_callout()
        out = self._render_to_lines(callout)
        assert '<line ' in out

    def test_emits_label_text(self):
        callout = self._make_callout(label='B')
        out = self._render_to_lines(callout)
        assert 'DETAIL B' in out

    def test_circle_position_uses_parent_pos_and_scale(self):
        # Parent at (200, 150), scale 1.0, canned 2D centre (0, 0) on
        # the view's bbox (centred at 0,0). Sheet centre = parent.pos.
        callout = self._make_callout(
            parent_pos=(200, 150),
            parent_scale=1.0,
            canned_centre=(0.0, 0.0),
        )
        out = self._render_to_lines(callout)
        # The circle's cx/cy should be 200/150.
        assert 'cx="200"' in out
        assert 'cy="150"' in out

    def test_circle_radius_scales_with_parent(self):
        # detail radius 5, parent scale 2.0 → sheet radius 10.
        callout = self._make_callout(
            radius_3d=5.0,
            parent_scale=2.0,
            canned_centre=(0.0, 0.0),
        )
        out = self._render_to_lines(callout)
        assert 'r="10"' in out

    def test_circle_position_shifts_with_canned_centre(self):
        # Canned 2D centre off the bbox centre — the callout should
        # apply the scale*offset to the parent's pos.
        # Parent at (200,150), scale 2.0, bbox centred at (0,0).
        # Canned centre (3.0, 4.0) → sheet x = 200 + 2*(3-0) = 206
        #                            sheet y = 150 + 2*(4-0) = 158
        callout = self._make_callout(
            parent_pos=(200, 150),
            parent_scale=2.0,
            canned_centre=(3.0, 4.0),
        )
        out = self._render_to_lines(callout)
        assert 'cx="206"' in out
        assert 'cy="158"' in out

    def test_leader_direction_normalized(self):
        # Pass a non-unit leader direction and verify the leader endpoint
        # lands at the expected distance. With leader_direction=(2,0)
        # normalized is (1,0); leader length 8mm; circle radius 10
        # (= radius_3d=5 * parent_scale=2). Leader start x = cx + r = 210.
        # Leader end x = 210 + 8 = 218.
        callout = self._make_callout(
            radius_3d=5.0,
            parent_scale=2.0,
            parent_pos=(200, 150),
            canned_centre=(0.0, 0.0),
            leader_direction=(2.0, 0.0),
        )
        out = self._render_to_lines(callout)
        # Look for the leader-line element with the expected endpoints.
        # Circle is at (200,150) r=10 → leader from (210,150) to (218,150).
        assert 'x1="210"' in out
        assert 'x2="218"' in out
        assert 'y1="150"' in out
        assert 'y2="150"' in out

    def test_zero_leader_direction_falls_back(self):
        # Defensive: a zero-length leader direction shouldn't crash.
        callout = self._make_callout(
            leader_direction=(0.0, 0.0),
        )
        # Should render without raising.
        out = self._render_to_lines(callout)
        assert 'class="detail-callout"' in out


# ── SVG backend view-title dispatch ───────────────────────────────────────────

class _StubDetailView(DetailView):
    """A DetailView with HLR data pre-populated so render_view can
    emit the caption without OCC."""

    def __post_init__(self):
        super().__post_init__()
        data = HiddenLineData()
        data.bbox = (0.0, 0.0, 10.0, 10.0)
        self._hidden_line_data = data


class TestSVGBackendDetailCaption:

    def _render_view_to_lines(self, view) -> str:
        from kenforma.drawing.backend.svg import SVGBackend
        backend = SVGBackend()
        backend._sheet_height_mm = 297.0
        backend.render_view(view)
        return '\n'.join(backend._lines)

    def test_detail_view_emits_a_label(self):
        dv = _StubDetailView(
            part=_FakePart(), projection='front',
            center_3d=(0, 0, 0), radius_3d=1.0,
            pos=(100, 100), scale=1.0, label='A',
        )
        out = self._render_view_to_lines(dv)
        assert 'class="detail-label"' in out
        assert 'DETAIL A' in out

    def test_author_letter_reaches_the_caption(self):
        dv = _StubDetailView(
            part=_FakePart(), projection='front',
            center_3d=(0, 0, 0), radius_3d=1.0,
            pos=(100, 100), scale=1.0, label='C',
        )
        out = self._render_view_to_lines(dv)
        assert 'DETAIL C' in out
        assert 'DETAIL A' not in out

    def test_label_sits_under_the_view_in_sheet_mm(self):
        """pos is the bbox centre. A 10×10 view at (100, 100) scale 1
        has its bottom edge at y=95; the caption baseline is
        ``DETAIL_LABEL_GAP_MM`` below that."""
        dv = _StubDetailView(
            part=_FakePart(), projection='front',
            center_3d=(0, 0, 0), radius_3d=1.0,
            pos=(100, 100), scale=1.0, label='A',
        )
        x, y, text, size = dv.label_draw_args()
        assert text == 'DETAIL A'
        assert size == DETAIL_LABEL_FONT_MM
        assert x == pytest.approx(100.0)
        assert y == pytest.approx(95.0 - DETAIL_LABEL_GAP_MM)

    def test_label_is_outside_the_view_scale_group(self):
        """A 4:1 detail must not enlarge the caption. The group
        with ``scale(4)`` closes before ``detail-label`` opens."""
        dv = _StubDetailView(
            part=_FakePart(), projection='front',
            center_3d=(0, 0, 0), radius_3d=1.0,
            pos=(100, 100), scale=4.0, label='A',
        )
        out = self._render_view_to_lines(dv)
        label_at = out.index('class="detail-label"')
        last_view_close = out.rfind('</g>', 0, label_at)
        view_open = out.index('class="view"')
        assert view_open < last_view_close < label_at
        assert 'font-size="4"' in out
        assert 'DETAIL A' in out
        assert 'SCALE 4:1' in out
        assert out.count('<text') >= 2

    def test_orthographic_view_emits_no_detail_label(self):
        ov = OrthographicView(
            part=_FakePart(), projection='front',
            pos=(100, 100), scale=1.0,
        )
        data = HiddenLineData()
        data.bbox = (0.0, 0.0, 10.0, 10.0)
        ov._hidden_line_data = data
        out = self._render_view_to_lines(ov)
        assert 'class="detail-label"' not in out
        assert 'DETAIL' not in out


# ── Module exports ────────────────────────────────────────────────────────────

class TestExports:

    def test_detail_view_in_view_package(self):
        from kenforma.drawing.view import DetailView as DV
        assert DV is DetailView

    def test_detail_callout_in_annotation_package(self):
        from kenforma.drawing.annotation import DetailCallout as DC
        assert DC is DetailCallout
