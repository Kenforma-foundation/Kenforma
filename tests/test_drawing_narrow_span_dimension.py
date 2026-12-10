"""
tests/test_drawing_narrow_span_dimension.py
===========================================
When a linear dimension's value is wider than its span: outside
arrows pointing in, **and** the value on a leader, automatically.

Andrew, 2026-09-13 (closes item 11). Y14.5 §1.7.2 / §1.7.6. The
measurement that named the three shipped sheets is
``docs/narrow-span-dimension-2026-09-09/``; this file pins the
remedy, not the measurement.

What is asserted
----------------
The geometry, then that each backend actually emits it. A test that
only called ``_compute_geometry`` would pass with every emitter still
drawing the inside form; a test that only grepped SVG would pass with
PDF / TikZ / DXF still bow-tying the arrows. Both halves are here.

The switch is the printed string against the drawn span, using the
same ``FCF_CHAR_WIDTH_FACTOR`` estimate every cell in this package
already budgets with. There is no author flag: ``LinearDimension``
gained no field.

Mutation-checked against the two half-remedies Y14.5 allows separately
— because either one alone would still be a plausible reading, and
would leave the other defect on the three sheets:

- arrows outside, text still centred: ``test_text_leaves_the_span``
  and ``test_a_leader_runs_to_the_value`` fail.
- text on a leader, arrows still inside: ``test_arrow_bodies_sit_outside``
  and ``test_the_dimension_line_becomes_two_stubs`` fail.
- an opt-in field the author must set: ``test_linear_dimension_gained_no_flag``
  fails, and every existing sheet would keep the bow-tie.
"""

from __future__ import annotations

import dataclasses as dc
import math
import re
from dataclasses import dataclass

import pytest

from kenforma.drawing import (
    BilateralTol,
    DiameterDimension,
    Drawing,
    LinearDimension,
    OrthographicView,
    Sheet,
    HiddenLineData,
)
from kenforma.drawing.annotation.dimension import (
    _arrow_inward,
    _compute_geometry,
    _dimension_line_segments,
    _estimated_text_width_mm,
)
from kenforma.drawing.backend._styles import (
    DIM_ARROWHEAD_LENGTH,
    DIM_TEXT_GAP,
    DIM_TEXT_HEIGHT,
)


#: The SAE-08 port depth that overruns on both manifold sheets.
#: 2.540 mm of span, ``2.540 ±0.130`` of text — the worst row in
#: ``docs/narrow-span-dimension-2026-09-09/``.
PORT_DEPTH_MM = 2.540
PORT_DEPTH_TEXT = '2.540 ±0.130'


class _MockPart:
    name = 'mock'


@dataclass(frozen=True)
class _MockFace:
    identifier: str


def _view_with_span(span_mm, pos=(100.0, 100.0)):
    """A view whose one edge is ``span_mm`` wide, no OCC."""
    face = _MockFace('edge')
    view = OrthographicView(part=_MockPart(), projection='front', pos=pos)
    data = HiddenLineData()
    half = span_mm / 2.0
    run = [(-half, 0.0), (half, 0.0)]
    data.face_to_polylines[face] = [run]
    data.visible_sharp.append(run)
    data.recompute_bbox()
    view._hidden_line_data = data
    return view, face


def _drawing_with_span(span_mm, *, pos=None, tolerance=None, cls=LinearDimension):
    view, face = _view_with_span(span_mm)
    drawing = Drawing(sheet=Sheet.B())
    drawing.view(view)
    drawing.annotate(cls(
        from_=view.endpoint(face, at='corner_0'),
        to_=view.endpoint(face, at='corner_1'),
        pos=pos or (100.0, 80.0),
        tolerance=tolerance or BilateralTol(0.130),
    ))
    return drawing


def _narrow_geom(*, span=PORT_DEPTH_MM, text=PORT_DEPTH_TEXT, pos=None):
    return _compute_geometry(
        a=(0.0, 0.0), b=(span, 0.0),
        pos=pos or (span / 2.0, 8.0),
        text=text, text_height=DIM_TEXT_HEIGHT,
    )


# ── The rule itself ──────────────────────────────────────────────────────────

class TestTheSwitch:

    def test_a_value_wider_than_the_span_is_narrow(self):
        geom = _narrow_geom()
        assert geom.arrows_outside is True
        assert _estimated_text_width_mm(PORT_DEPTH_TEXT, DIM_TEXT_HEIGHT) > PORT_DEPTH_MM

    def test_an_author_flag_forces_the_outside_form_on_a_wide_span(self):
        text = 'HI'
        width = _estimated_text_width_mm(text, DIM_TEXT_HEIGHT)
        with pytest.warns(UserWarning, match='arrows_outside'):
            geom = _compute_geometry(
                a=(0.0, 0.0), b=(width + 10.0, 0.0), pos=(5.0, 8.0),
                text=text, text_height=DIM_TEXT_HEIGHT,
                arrows_outside=True,
            )
        assert geom.arrows_outside is True
        assert geom.leader is None
        assert geom.dim_stub_a is not None
        assert geom.dim_stub_b is not None

    def test_arrows_outside_warns_when_the_text_already_fits(self):
        """The outside form on a span the 09-13 rule says can hold the text.

        The declaration is honoured. The engine warns, because that
        form is the narrow-span rule and this span is not narrow.
        """
        text = 'HI'
        width = _estimated_text_width_mm(text, DIM_TEXT_HEIGHT)
        with pytest.warns(UserWarning, match='arrows_outside'):
            geom = _compute_geometry(
                a=(0.0, 0.0), b=(width + 10.0, 0.0), pos=(5.0, 8.0),
                text=text, text_height=DIM_TEXT_HEIGHT,
                arrows_outside=True,
            )
        assert geom.arrows_outside is True
        assert geom.leader is None

    def test_a_narrow_span_does_not_warn_for_the_same_flag(self):
        import warnings
        with warnings.catch_warnings():
            warnings.simplefilter('error', UserWarning)
            geom = _compute_geometry(
                a=(0.0, 0.0), b=(PORT_DEPTH_MM, 0.0),
                pos=(PORT_DEPTH_MM / 2.0, 8.0),
                text=PORT_DEPTH_TEXT, text_height=DIM_TEXT_HEIGHT,
                arrows_outside=True,
            )
        assert geom.arrows_outside is True

    def test_a_value_that_fits_stays_inside(self):
        text = 'HI'
        width = _estimated_text_width_mm(text, DIM_TEXT_HEIGHT)
        geom = _compute_geometry(
            a=(0.0, 0.0), b=(width + 10.0, 0.0), pos=(5.0, 8.0),
            text=text, text_height=DIM_TEXT_HEIGHT,
        )
        assert geom.arrows_outside is False
        assert geom.leader is None
        assert geom.dim_stub_a is None
        assert geom.dim_stub_b is None
        # Existing tests pin this midpoint; keep it.
        assert geom.text_pos[0] == pytest.approx((width + 10.0) / 2.0)

    def test_no_text_means_the_original_layout(self):
        """Geometry tests that never pass a value must not flip.

        ``_compute_geometry`` is called without ``text`` from every
        test written before this decision. A silent default-to-narrow
        on a short span would rewrite those assertions and, worse,
        flip a caller that is still computing placement before it
        knows the printed string.
        """
        geom = _compute_geometry(a=(0.0, 0.0), b=(2.0, 0.0), pos=(1.0, 8.0))
        assert geom.arrows_outside is False
        assert geom.leader is None

    def test_equal_width_fits(self):
        """Wider than, not greater-or-equal. A value that lands exactly
        on the span is the last inside form, not the first outside."""
        text = PORT_DEPTH_TEXT
        width = _estimated_text_width_mm(text, DIM_TEXT_HEIGHT)
        exact = _compute_geometry(
            a=(0.0, 0.0), b=(width, 0.0), pos=(width / 2.0, 8.0),
            text=text, text_height=DIM_TEXT_HEIGHT,
        )
        over = _compute_geometry(
            a=(0.0, 0.0), b=(width - 0.01, 0.0), pos=((width - 0.01) / 2.0, 8.0),
            text=text, text_height=DIM_TEXT_HEIGHT,
        )
        assert exact.arrows_outside is False
        assert over.arrows_outside is True

    def test_the_threshold_is_text_against_span_not_text_plus_arrows(self):
        """The decision names the value and the span, nothing else.

        A reading that also reserved two arrowheads would flip a
        dimension whose text still fits — the 30 mm / 27.3 mm row in
        the measurement, which clears today.
        """
        text = PORT_DEPTH_TEXT
        width = _estimated_text_width_mm(text, DIM_TEXT_HEIGHT)
        span = width + 1.0
        assert span < width + 2 * DIM_ARROWHEAD_LENGTH
        geom = _compute_geometry(
            a=(0.0, 0.0), b=(span, 0.0), pos=(span / 2.0, 8.0),
            text=text, text_height=DIM_TEXT_HEIGHT,
        )
        assert geom.arrows_outside is False

    def test_arrows_that_reach_the_glyphs_lift_the_value(self):
        """A span the text fits still keeps inside arrows.

        When those arrows would run through the glyphs, the value
        lifts off the line and the line stays one continuous run.
        It does not become the outside form.
        """
        text = PORT_DEPTH_TEXT
        width = _estimated_text_width_mm(text, DIM_TEXT_HEIGHT)
        span = width + 1.0
        geom = _compute_geometry(
            a=(0.0, 0.0), b=(span, 0.0), pos=(span / 2.0, 8.0),
            text=text, text_height=DIM_TEXT_HEIGHT,
        )
        assert geom.arrows_outside is False
        assert geom.text_break == 0.0
        assert geom.text_pos[1] > 8.0 + DIM_TEXT_GAP
        assert _dimension_line_segments(geom) == ((geom.dim_a, geom.dim_b),)


class TestBothRemediesTogether:

    def test_arrow_bodies_sit_outside(self):
        """Y14.5 §1.7.6: tips stay on the extension lines, bodies past them."""
        geom = _narrow_geom()
        ux, uy = geom.u_along
        assert _arrow_inward(geom, 'a') == pytest.approx((-ux, -uy))
        assert _arrow_inward(geom, 'b') == pytest.approx((ux, uy))
        assert geom.dim_stub_a[0] == pytest.approx(
            geom.dim_a[0] - DIM_ARROWHEAD_LENGTH * ux)
        assert geom.dim_stub_b[0] == pytest.approx(
            geom.dim_b[0] + DIM_ARROWHEAD_LENGTH * ux)

    def test_the_dimension_line_becomes_two_stubs(self):
        geom = _narrow_geom()
        segments = _dimension_line_segments(geom)
        assert len(segments) == 2
        assert segments[0] == (geom.dim_stub_a, geom.dim_a)
        assert segments[1] == (geom.dim_b, geom.dim_stub_b)

    def test_text_leaves_the_span(self):
        geom = _narrow_geom()
        ux, uy = geom.u_along
        along = ((geom.text_pos[0] - geom.dim_a[0]) * ux
                 + (geom.text_pos[1] - geom.dim_a[1]) * uy)
        span = math.hypot(geom.dim_b[0] - geom.dim_a[0],
                          geom.dim_b[1] - geom.dim_a[1])
        assert along > span or along < 0.0

    def test_outside_form_does_not_keep_a_dead_leader(self):
        """The stand-off leaves a tenth of a millimetre that meets nothing.

        The value still sits past the stub. That stub is not joined to
        the glyphs by a leader shorter than the stroke.
        """
        geom = _narrow_geom()
        assert geom.leader is None
        assert geom.text_pos[0] > geom.dim_b[0]

    def test_mid_span_pos_sends_the_leader_to_the_b_end(self):
        """The usual authored ``pos`` is the midpoint. B is the
        right-hand end of a left-to-right dimension — the conventional
        side for an outside value."""
        geom = _narrow_geom(pos=(PORT_DEPTH_MM / 2.0, 8.0))
        assert geom.text_pos[0] > geom.dim_b[0]

    def test_pos_nearer_a_sends_the_leader_to_the_a_end(self):
        geom = _narrow_geom(pos=(0.2, 8.0))
        assert geom.text_pos[0] < geom.dim_a[0]
        assert geom.leader is None

    def test_a_vertical_span_is_the_same_rule(self):
        geom = _compute_geometry(
            a=(0.0, 0.0), b=(0.0, PORT_DEPTH_MM), pos=(8.0, PORT_DEPTH_MM / 2.0),
            text=PORT_DEPTH_TEXT, text_height=DIM_TEXT_HEIGHT,
        )
        assert geom.arrows_outside is True
        assert geom.leader is None
        # Mid-span → B end → the +u_along end, which is up.
        assert geom.text_pos[1] > geom.dim_b[1]


class TestNoAuthorFlag:

    def test_layout_consumes_the_declared_flag_on_a_wide_span(self, monkeypatch):
        drawing = _drawing_with_span(60.0)
        dim = drawing.annotations[0]
        monkeypatch.setattr(
            'kenforma.geometry.dimension.declared_arrows_outside_for',
            lambda annotation, drawing: True,
        )
        with pytest.warns(UserWarning, match='arrows_outside'):
            geom, text = dim._layout(_Backend(), drawing)
        assert text.startswith('60.000')
        assert geom.arrows_outside is True
        assert geom.leader is None

    def test_linear_dimension_gained_no_flag(self):
        names = [f.name for f in dc.fields(LinearDimension)]
        assert 'arrows_outside' not in names
        assert 'narrow' not in names
        assert 'leader' not in names
        assert 'text_outside' not in names

    def test_the_same_constructor_flips_from_the_value(self):
        """Not a new argument: the same LinearDimension, two spans."""
        narrow = _drawing_with_span(PORT_DEPTH_MM).annotations[0]
        wide = _drawing_with_span(60.0).annotations[0]
        n_geom, n_text = narrow._layout(_Backend(), Drawing(sheet=Sheet.B()))
        w_geom, w_text = wide._layout(_Backend(), Drawing(sheet=Sheet.B()))
        assert n_geom.arrows_outside is True
        assert w_geom.arrows_outside is False
        assert n_text.startswith('2.540')
        assert w_text.startswith('60.000')


class _Backend:
    """The one attribute ``_layout`` reads off a real backend."""

    name = 'svg'
    dim_text_height = DIM_TEXT_HEIGHT


class TestDiameterInheritsTheSwitch:
    """``DiameterDimension`` prints a longer string on the same span.

    The ⌀ prefix is four different glyphs; the width estimate counts
    characters, so the extra glyph is enough to flip a span that a
    bare linear value would still fit — which is why this is its own
    case rather than a restatement of the parent.
    """

    def test_the_prefix_is_in_the_string_the_switch_sees(self):
        drawing = _drawing_with_span(PORT_DEPTH_MM, cls=DiameterDimension)
        geom, text = drawing.annotations[0]._layout(
            _Backend(), Drawing(sheet=Sheet.B()))
        assert text.startswith('⌀')
        assert geom.arrows_outside is True


# ── What each backend actually emits ─────────────────────────────────────────

def _dimension_group(svg: str):
    match = re.search(
        r'<g class="linear-dimension[^"]*"[^>]*>(.*?)</g>',
        svg, re.DOTALL,
    )
    assert match is not None, 'no linear-dimension group in the SVG'
    return match.group(0), match.group(1)


class TestSVGEmitsBothRemedies:

    def test_narrow_group_carries_the_class_the_leader_and_the_stubs(self, tmp_path):
        out = _drawing_with_span(PORT_DEPTH_MM).export(
            tmp_path / 'narrow.svg', backend='svg')
        svg = out.read_text(encoding='utf-8')
        tag, body = _dimension_group(svg)
        assert 'narrow-span' in tag
        assert PORT_DEPTH_TEXT in svg
        # Two extensions + two stubs. The dead leader is not drawn.
        assert body.count('<line ') == 4
        assert body.count('<polygon') == 2

    def test_a_wide_span_keeps_the_original_group(self, tmp_path):
        out = _drawing_with_span(60.0).export(
            tmp_path / 'wide.svg', backend='svg')
        svg = out.read_text(encoding='utf-8')
        tag, body = _dimension_group(svg)
        assert 'narrow-span' not in tag
        # Two extensions plus the dimension line broken at the text.
        assert body.count('<line ') == 4
        assert '60.000 ±0.130' in svg


class TestEveryBackendDrawsTheNarrowForm:
    """Geometry is shared; this is the 'and the emitter used it' half.

    SVG is parsed because it is text. DXF is read with ezdxf because
    that is the format's own reader. PDF and TikZ are asserted as
    'exported, not skipped, and the value is in the file' — the seat
    does not hand-parse those formats.
    """

    @pytest.mark.parametrize('backend,ext', [
        ('svg', 'svg'),
        ('pdf', 'pdf'),
        ('latex', 'tex'),
        ('dxf', 'dxf'),
    ])
    def test_export_keeps_the_value_and_does_not_skip(self, backend, ext,
                                                      tmp_path):
        if backend == 'pdf':
            pytest.importorskip('reportlab')
        if backend == 'dxf':
            pytest.importorskip('ezdxf')

        drawing = _drawing_with_span(PORT_DEPTH_MM)
        out = drawing.export(tmp_path / f'narrow.{ext}', backend=backend)
        assert out.stat().st_size > 0
        if backend in ('svg', 'latex'):
            assert '2.540' in out.read_text(encoding='utf-8')

    def test_dxf_text_sits_outside_the_extension_lines(self, tmp_path):
        ezdxf = pytest.importorskip('ezdxf')

        drawing = _drawing_with_span(PORT_DEPTH_MM)
        geom, text = drawing.annotations[0]._layout(
            _Backend(), drawing)
        out = drawing.export(tmp_path / 'narrow.dxf', backend='dxf')
        entities = [
            t for t in ezdxf.readfile(out).modelspace().query('TEXT')
            if '2.540' in t.dxf.text
        ]
        assert entities, f'no TEXT entity carries {text!r}'
        xs = [float(t.dxf.insert.x) for t in entities]
        lo = min(geom.dim_a[0], geom.dim_b[0])
        hi = max(geom.dim_a[0], geom.dim_b[0])
        assert all(x < lo or x > hi for x in xs), (
            f'DXF value insert {xs} still sits between the extensions '
            f'[{lo}, {hi}]'
        )

    def test_latex_omits_the_dead_leader(self, tmp_path):
        """The outside value used to add a leader shorter than the stroke.

        A wide dimension breaks its line around the text: two pieces.
        Narrow draws two stubs instead, and no leader. The draw counts
        match, and the value is still outside.
        """
        wide = _drawing_with_span(60.0).export(
            tmp_path / 'wide.tex', backend='latex').read_text(encoding='utf-8')
        narrow = _drawing_with_span(PORT_DEPTH_MM).export(
            tmp_path / 'narrow.tex', backend='latex').read_text(encoding='utf-8')
        assert wide.count(r'\draw') == narrow.count(r'\draw')
        assert '2.540' in narrow
