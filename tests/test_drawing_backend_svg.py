"""
tests/test_drawing_backend_svg.py
==================================
Tests for ``kenforma.drawing.backend.svg`` — the SVG renderer
(Phase D2 Commit 4).

Strategy: synthetic ``HiddenLineData`` injected into views, then
render to a string and assert on its content. We don't pixel-diff
SVG (font hinting + subpixel rendering make that brittle); we
compare canonicalized source text — the rendered string after
whitespace normalization and float rounding.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

import pytest

from kenforma.drawing import (
    Drawing,
    DrawingMetadata,
    Sheet,
)
from kenforma.drawing.backend import (
    Backend,
    SVGBackend,
    get_backend,
)
from kenforma.drawing.backend._styles import (
    CATEGORY_STYLES,
    DASH_CENTER,
    DASH_HIDDEN,
    DRAW_ORDER,
    LINE_WIDTH_VISIBLE_SHARP,
    category_style,
    fmt,
    view_group_style,
)
from kenforma.drawing.backend.svg import (
    _polyline_to_path_d,
    _xml_escape,
)
from kenforma.drawing.view import HiddenLineData, OrthographicView


# ── Mock part for views ──────────────────────────────────────────────────────

class _MockPart:
    """Stand-in for a real Part. The SVG backend never reaches inside
    a Part — it only consumes pre-computed ``HiddenLineData``."""
    def __init__(self):
        self.name = 'mock'


def _make_view(part=None, projection='top', pos=(50, 100),
                visible_polylines=None, hidden_polylines=None):
    """OrthographicView with synthetic HiddenLineData injected so HLR
    never runs. ``visible_polylines`` and ``hidden_polylines`` are
    optional lists; default is one centered unit square."""
    if part is None:
        part = _MockPart()
    v = OrthographicView(part=part, projection=projection, pos=pos)
    data = HiddenLineData()
    if visible_polylines is None:
        # Unit square centered on origin so view-local coords are simple
        visible_polylines = [
            [(-1, -1), (1, -1), (1, 1), (-1, 1), (-1, -1)],
        ]
    data.visible_sharp = visible_polylines
    if hidden_polylines:
        data.hidden_sharp = hidden_polylines
    data.recompute_bbox()
    v._hidden_line_data = data
    return v


# ── Factory ──────────────────────────────────────────────────────────────────

class TestGetBackend:
    def test_svg_factory(self):
        b = get_backend('svg')
        assert isinstance(b, SVGBackend)
        assert isinstance(b, Backend)

    def test_unknown_backend_raises(self):
        with pytest.raises(ValueError, match='Unknown drawing backend'):
            get_backend('postscript')

    def test_error_message_lists_available(self):
        with pytest.raises(ValueError, match='svg'):
            get_backend('xyz')

    def test_returns_fresh_instance(self):
        # Each call returns a new instance — backends are stateful
        # buffers; sharing one across drawings would corrupt output.
        a = get_backend('svg')
        b = get_backend('svg')
        assert a is not b


# ── Minimal Drawing → SVG ────────────────────────────────────────────────────

class TestMinimalDrawing:
    def test_empty_drawing(self, tmp_path):
        d = Drawing(sheet=Sheet.B())
        out = d.export(tmp_path / 'out.svg')
        svg = out.read_text(encoding='utf-8')
        # Structure
        assert svg.startswith('<?xml version="1.0"')
        assert '<svg ' in svg
        assert '</svg>' in svg
        # Sheet outline
        assert 'fill="white"' in svg
        # Sheet dimensions in mm
        assert 'width="431.8mm"' in svg
        assert 'height="279.4mm"' in svg
        assert 'viewBox="0 0 431.8 279.4"' in svg

    def test_y_flip_transform(self, tmp_path):
        # Engineering-convention Y-up via outer transform.
        d = Drawing(sheet=Sheet.B())
        out = d.export(tmp_path / 'out.svg')
        svg = out.read_text(encoding='utf-8')
        assert 'translate(0,279.4) scale(1,-1)' in svg

    def test_title_in_svg_title_element(self, tmp_path):
        d = Drawing(
            sheet=Sheet.B(),
            metadata=DrawingMetadata(title='My Bracket'),
        )
        out = d.export(tmp_path / 'out.svg')
        svg = out.read_text(encoding='utf-8')
        assert '<title>My Bracket</title>' in svg

    def test_unset_title_uses_placeholder(self, tmp_path):
        d = Drawing(sheet=Sheet.B())
        out = d.export(tmp_path / 'out.svg')
        svg = out.read_text(encoding='utf-8')
        assert '<title>(untitled drawing)</title>' in svg


# ── Title block rendering ────────────────────────────────────────────────────

class TestTitleBlock:
    def test_title_block_present(self, tmp_path):
        d = Drawing(
            sheet=Sheet.B(),
            metadata=DrawingMetadata(title='X', drawing_number='Y'),
        )
        out = d.export(tmp_path / 'out.svg')
        svg = out.read_text(encoding='utf-8')
        # Wrapper + the template's own class
        assert 'class="title-block-wrapper"' in svg
        assert 'class="title-block"' in svg

    def test_title_block_filled_with_metadata(self, tmp_path):
        d = Drawing(
            sheet=Sheet.B(),
            metadata=DrawingMetadata(
                title='Mounting Plate',
                drawing_number='VAS-0001-01',
                author='Andrew Duggleby',
            ),
        )
        out = d.export(tmp_path / 'out.svg')
        svg = out.read_text(encoding='utf-8')
        assert 'Mounting Plate' in svg
        assert 'VAS-0001-01' in svg
        assert 'Andrew Duggleby' in svg
        # Default customer, from kenforma.toml. The backend
        # XML-escapes what it writes, which is what stops a customer
        # name with an ampersand in it from producing a malformed
        # sheet.
        from xml.sax.saxutils import escape
        from kenforma.config import organisation_name
        assert escape(organisation_name()) in svg

    def test_unfilled_slots_disappear(self, tmp_path):
        # The mustache-style stripping behavior — None slots render
        # as empty, so unfilled fields don't print '{{slot_name}}'.
        d = Drawing(sheet=Sheet.B())
        out = d.export(tmp_path / 'out.svg')
        svg = out.read_text(encoding='utf-8')
        # No literal mustache placeholders remain
        assert '{{' not in svg
        assert '}}' not in svg

    def test_xml_escape_in_slots(self, tmp_path):
        # Title with '&' must escape so the SVG is well-formed
        d = Drawing(
            sheet=Sheet.B(),
            metadata=DrawingMetadata(title='A & B'),
        )
        out = d.export(tmp_path / 'out.svg')
        svg = out.read_text(encoding='utf-8')
        assert '&amp; B' in svg
        # Raw '&' followed by ' B' would be invalid XML — make sure
        # no unescaped '&' exists (except inside '&amp;')
        # Approximation: count '& ' occurrences (with space) — should be 0
        assert ' & ' not in svg.replace('&amp;', '')

    def test_xml_escape_in_title_element(self, tmp_path):
        d = Drawing(
            sheet=Sheet.B(),
            metadata=DrawingMetadata(title='<weird>'),
        )
        out = d.export(tmp_path / 'out.svg')
        svg = out.read_text(encoding='utf-8')
        assert '&lt;weird&gt;' in svg
        # Make sure no raw < or > leaks into text content
        assert '<weird>' not in svg

    def test_title_block_position_lower_right(self, tmp_path):
        """B-size is 431.8 × 279.4 mm. The block is 190 mm wide and
        sits on the inside of the format border.
        """
        from kenforma.drawing.backend._styles import fmt
        from kenforma.drawing.layout.sheet_format import title_block_origin
        from kenforma.drawing.layout.title_block import TITLE_BLOCK_WIDTH_MM

        d = Drawing(sheet=Sheet.B())
        assert d.sheet.width_mm == pytest.approx(431.8)
        assert TITLE_BLOCK_WIDTH_MM == 190.0
        out = d.export(tmp_path / 'out.svg')
        svg = out.read_text(encoding='utf-8')
        tx, ty = title_block_origin(d.sheet)
        assert f'translate({fmt(tx)},{fmt(ty)})' in svg


# ── View rendering ────────────────────────────────────────────────────────────

class TestViewRendering:
    def test_view_with_visible_geometry(self, tmp_path):
        d = Drawing(sheet=Sheet.B())
        v = _make_view(pos=(100, 100))
        d.view(v)
        out = d.export(tmp_path / 'out.svg')
        svg = out.read_text(encoding='utf-8')
        # The view group should be present
        assert 'class="view"' in svg
        # Visible-sharp category should appear with its styling
        assert 'class="visible_sharp"' in svg
        # And a path inside that group
        assert '<path d="M ' in svg

    def test_view_pos_translation(self, tmp_path):
        # view.pos = (100, 50); view-local bbox center = (0, 0) since
        # the unit square is symmetric. So the outer translate is the
        # pos.
        d = Drawing(sheet=Sheet.B())
        v = _make_view(pos=(100, 50))
        d.view(v)
        out = d.export(tmp_path / 'out.svg')
        svg = out.read_text(encoding='utf-8')
        assert 'translate(100,50)' in svg

    def test_view_scale_default(self, tmp_path):
        d = Drawing(sheet=Sheet.B())
        v = _make_view()
        d.view(v)
        out = d.export(tmp_path / 'out.svg')
        svg = out.read_text(encoding='utf-8')
        assert 'scale(1)' in svg

    def test_view_scale_override(self, tmp_path):
        d = Drawing(sheet=Sheet.B())
        v = _make_view()
        v.scale = 0.5
        d.view(v)
        out = d.export(tmp_path / 'out.svg')
        svg = out.read_text(encoding='utf-8')
        assert 'scale(0.5)' in svg

    def test_visible_stroke_is_sheet_mm_at_two_to_one(self, tmp_path):
        """S1: view-local width so ``scale(s)`` leaves a sheet millimetre."""
        d = Drawing(sheet=Sheet.A(scale='1:1'))
        one = _make_view(pos=(80, 120))
        two = _make_view(pos=(160, 120))
        two.scale = 2.0
        d.view(one)
        d.view(two)
        svg = d.export(tmp_path / 'out.svg').read_text(encoding='utf-8')
        groups = re.findall(r'<g class="visible_sharp"[^>]*>', svg)
        assert len(groups) == 2
        assert f'stroke-width="{fmt(LINE_WIDTH_VISIBLE_SHARP)}"' in groups[0]
        assert f'stroke-width="{fmt(LINE_WIDTH_VISIBLE_SHARP / 2.0)}"' in groups[1]
        assert all('vector-effect' not in group for group in groups)

    def test_dash_period_at_two_to_one_matches_pdf(self, tmp_path):
        """S1: hidden and centre dash period is equal in SVG and PDF."""
        from kenforma.drawing.backend import PDFBackend

        hidden = [[(-2, 0), (2, 0)]]
        one = _make_view(pos=(80, 120), hidden_polylines=hidden)
        two = _make_view(pos=(160, 120), hidden_polylines=hidden)
        two.scale = 2.0
        drawing = Drawing(sheet=Sheet.A(scale='1:1'))
        drawing.view(one)
        drawing.view(two)
        svg = drawing.export(tmp_path / 'out.svg').read_text(encoding='utf-8')
        svg_dashes = re.findall(
            r'<g class="hidden_sharp"[^>]*stroke-dasharray="([^"]+)"', svg,
        )
        assert len(svg_dashes) == 2

        pdf_dashes = []
        orig = PDFBackend.render_view

        def wrapped(self, view):
            canvas = self._canvas
            real = canvas.setDash

            def spy(pattern=None, *args, **kwargs):
                if pattern:
                    pdf_dashes.append(
                        (view.effective_scale, [float(x) for x in pattern])
                    )
                return real(pattern, *args, **kwargs)

            canvas.setDash = spy
            try:
                return orig(self, view)
            finally:
                canvas.setDash = real

        PDFBackend.render_view = wrapped
        try:
            drawing.export(tmp_path / 'out.pdf', backend='pdf')
        finally:
            PDFBackend.render_view = orig

        svg_two = [float(part) for part in svg_dashes[1].split()]
        pdf_two = next(dash for scale, dash in pdf_dashes if scale == 2.0)
        assert svg_two == pytest.approx(pdf_two)
        hidden_period = sum(float(part) for part in DASH_HIDDEN.split())
        assert sum(svg_two) == pytest.approx(hidden_period / 2.0)
        centre = {'stroke_width': 0.3, 'dasharray': DASH_CENTER}
        centre_two = view_group_style(centre, 2.0)['dasharray']
        centre_period = sum(float(part) for part in DASH_CENTER.split())
        assert sum(float(part) for part in centre_two.split()) == (
            pytest.approx(centre_period / 2.0)
        )
        hidden_style = view_group_style(category_style('hidden_sharp'), 2.0)
        assert hidden_style['dasharray'] == svg_dashes[1]

    def test_hidden_lines_dashed(self, tmp_path):
        d = Drawing(sheet=Sheet.B())
        v = _make_view(hidden_polylines=[[(2, 2), (3, 3)]])
        d.view(v)
        out = d.export(tmp_path / 'out.svg')
        svg = out.read_text(encoding='utf-8')
        # Hidden category present
        assert 'class="hidden_sharp"' in svg
        # Hidden-line dash pattern from _styles
        assert 'stroke-dasharray="2.1 1.05"' in svg

    def test_visible_lines_solid(self, tmp_path):
        d = Drawing(sheet=Sheet.B())
        v = _make_view()
        d.view(v)
        out = d.export(tmp_path / 'out.svg')
        svg = out.read_text(encoding='utf-8')
        # Find the visible-sharp <g>. It should NOT have a dasharray.
        m = re.search(r'<g class="visible_sharp"[^>]+>', svg)
        assert m is not None
        assert 'stroke-dasharray' not in m.group(0)

    def test_draw_order_hidden_before_visible(self, tmp_path):
        # Hidden draws first (behind), visible last (on top).
        d = Drawing(sheet=Sheet.B())
        v = _make_view(hidden_polylines=[[(2, 2), (3, 3)]])
        d.view(v)
        out = d.export(tmp_path / 'out.svg')
        svg = out.read_text(encoding='utf-8')
        hidden_pos = svg.index('class="hidden_sharp"')
        visible_pos = svg.index('class="visible_sharp"')
        assert hidden_pos < visible_pos

    def test_no_view_geometry_skips_view_group(self, tmp_path):
        # A view whose bbox is None (empty visible geometry) should
        # not emit a view group.
        d = Drawing(sheet=Sheet.B())
        v = OrthographicView(part=_MockPart(), projection='top', pos=(0, 0))
        v._hidden_line_data = HiddenLineData()    # All categories empty
        d.view(v)
        out = d.export(tmp_path / 'out.svg')
        svg = out.read_text(encoding='utf-8')
        assert 'class="view"' not in svg

    def test_multiple_views(self, tmp_path):
        d = Drawing(sheet=Sheet.B())
        d.view(_make_view(pos=(100, 200)))
        d.view(_make_view(pos=(100, 100)))
        d.view(_make_view(pos=(300, 100)))
        out = d.export(tmp_path / 'out.svg')
        svg = out.read_text(encoding='utf-8')
        assert svg.count('class="view"') == 3


# ── Annotations (Commit 5 territory; D2 stub behavior) ───────────────────────

class _NopeAnnotation:
    """An annotation that doesn't implement render(). The SVG backend
    must skip these silently, not crash."""
    def uses_default_tolerance(self) -> bool:
        return False


class _ContributingAnnotation:
    """An annotation that emits a recognizable line via emit_line."""
    def uses_default_tolerance(self) -> bool:
        return False

    def render(self, backend, drawing):
        backend.emit_line('    <!-- contributed annotation -->')


class TestAnnotationDispatch:
    def test_annotation_without_render_method_skipped_silently(self, tmp_path):
        from kenforma.drawing.document import Annotation
        # Inherit from the ABC so Drawing.annotate() accepts it.
        class A(Annotation):
            def uses_default_tolerance(self): return False
        d = Drawing(sheet=Sheet.B())
        d.annotate(A())
        # Should NOT raise
        out = d.export(tmp_path / 'out.svg')
        assert out.exists()

    def test_annotation_with_render_method_emits(self, tmp_path):
        from kenforma.drawing.document import Annotation
        class A(Annotation):
            def uses_default_tolerance(self): return False
            def render(self, backend, drawing):
                backend.emit_line('    <!-- contributed annotation -->')
        d = Drawing(sheet=Sheet.B())
        d.annotate(A())
        out = d.export(tmp_path / 'out.svg')
        svg = out.read_text(encoding='utf-8')
        assert 'contributed annotation' in svg

    def test_unbound_face_error_does_not_crash_export(self, tmp_path, caplog):
        """A LinearDimension referencing a NamedFace that didn't bind
        should be skipped with a warning, not crash the whole export.
        This is the graceful-degradation behavior added when
        bracket.kendraw exposed the positional-pairing drift."""
        from kenforma.drawing.document import Annotation
        from kenforma.drawing.view.orthographic import UnboundFaceError
        import logging

        class FailingAnnotation(Annotation):
            def uses_default_tolerance(self): return False
            def render(self, backend, drawing):
                raise UnboundFaceError(
                    "No projected polylines for face 'Cut1.wall' in this view"
                )

        d = Drawing(sheet=Sheet.B())
        d.annotate(FailingAnnotation())
        with caplog.at_level(logging.WARNING):
            out = d.export(tmp_path / 'out.svg')   # must not raise
        assert out.exists()
        # Warning logged with the annotation type name and the error
        assert any('FailingAnnotation' in r.message for r in caplog.records)
        # And a discoverable SVG comment in the output
        svg = out.read_text(encoding='utf-8')
        assert 'skipped FailingAnnotation' in svg

    def test_unbound_face_error_does_not_skip_other_annotations(self, tmp_path):
        """An UnboundFaceError on one annotation must not skip the
        annotations that follow."""
        from kenforma.drawing.document import Annotation
        from kenforma.drawing.view.orthographic import UnboundFaceError

        class FailingAnnotation(Annotation):
            def uses_default_tolerance(self): return False
            def render(self, backend, drawing):
                raise UnboundFaceError("never mind")

        class GoodAnnotation(Annotation):
            def uses_default_tolerance(self): return False
            def render(self, backend, drawing):
                backend.emit_line('    <!-- good annotation rendered -->')

        d = Drawing(sheet=Sheet.B())
        d.annotate(FailingAnnotation())
        d.annotate(GoodAnnotation())
        out = d.export(tmp_path / 'out.svg')
        svg = out.read_text(encoding='utf-8')
        assert 'good annotation rendered' in svg
        assert 'skipped FailingAnnotation' in svg


# ── Helpers ───────────────────────────────────────────────────────────────────

class TestPolylineToPathD:
    def test_two_points(self):
        d = _polyline_to_path_d([(0, 0), (10, 5)])
        assert d == 'M 0 0 L 10 5'

    def test_three_points(self):
        d = _polyline_to_path_d([(0, 0), (10, 0), (10, 10)])
        assert d == 'M 0 0 L 10 0 L 10 10'

    def test_empty(self):
        assert _polyline_to_path_d([]) == ''

    def test_one_point(self):
        # Degenerate; path needs at least two points to draw
        assert _polyline_to_path_d([(0, 0)]) == ''

    def test_decimal_trimming(self):
        # The fmt() helper trims trailing zeros
        d = _polyline_to_path_d([(0.5, 0.5), (1.500, 2.0)])
        assert d == 'M 0.5 0.5 L 1.5 2'


class TestXmlEscape:
    def test_basic(self):
        assert _xml_escape('A & B') == 'A &amp; B'
        assert _xml_escape('<x>') == '&lt;x&gt;'
        assert _xml_escape('"quoted"') == '&quot;quoted&quot;'

    def test_none(self):
        assert _xml_escape(None) == ''

    def test_non_string(self):
        assert _xml_escape(42) == '42'


class TestFmt:
    def test_trims_trailing_zeros(self):
        assert fmt(1.500) == '1.5'
        assert fmt(2.0) == '2'

    def test_keeps_significant_decimals(self):
        assert fmt(0.005) == '0.005'

    def test_default_precision(self):
        # Default is 3 decimals; 0.0001 would round to 0
        assert fmt(0.0001) == '0'

    def test_explicit_precision(self):
        assert fmt(0.00001, precision=5) == '0.00001'

    def test_negative_zero_normalized(self):
        # Float floor of '-0.0001' at 3 decimals would print '-0.000'
        # which trims to '-0'. We normalize to '0'.
        assert fmt(-0.0001) == '0'


# ── Backend ABC integrity ─────────────────────────────────────────────────────

class TestBackendABC:
    def test_cannot_instantiate_abc_directly(self):
        with pytest.raises(TypeError):
            Backend()

    def test_svg_backend_has_all_hooks(self):
        b = SVGBackend()
        # The five required hooks plus render+finalize
        for name in ('begin_drawing', 'render_sheet', 'render_view',
                     'render_annotation', 'render_title_block', 'finalize'):
            assert callable(getattr(b, name))


# ── Drawing.export integration ────────────────────────────────────────────────

class TestDrawingExportIntegration:
    def test_export_rejects_unknown_backend(self, tmp_path):
        d = Drawing(sheet=Sheet.B())
        # 'pdf' shipped in D3 Thread C — use a still-unknown name as
        # the sentinel. 'jpeg' (not a vector format) is a clear "this
        # backend doesn't exist" choice that won't accidentally
        # become real later.
        with pytest.raises(ValueError, match='Unknown drawing backend'):
            d.export(tmp_path / 'out.jpeg', backend='jpeg')

    def test_export_returns_resolved_path(self, tmp_path):
        d = Drawing(sheet=Sheet.B())
        out = d.export(tmp_path / 'out.svg')
        assert out.is_absolute()

    def test_export_default_tolerance_warning(self, tmp_path, caplog):
        # An annotation that flags as using the default tolerance
        # should surface a warning at export time.
        from kenforma.drawing.document import Annotation
        class DefaultedAnnot(Annotation):
            def uses_default_tolerance(self): return True
            def render(self, backend, drawing): pass
        import logging
        d = Drawing(sheet=Sheet.B())
        d.annotate(DefaultedAnnot())
        with caplog.at_level(logging.WARNING):
            d.export(tmp_path / 'out.svg')
        assert any('default_tolerance' in r.message for r in caplog.records)
