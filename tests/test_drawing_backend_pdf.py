"""
tests/test_drawing_backend_pdf.py
=================================
Tests for ``PDFBackend`` — Phase D3 Thread C, Commit C1.

C1 ships the lifecycle (begin_drawing → render_sheet → finalize) plus
the registration in the backend factory. ``render_view`` /
``render_annotation`` / ``render_title_block`` are stubs in C1; C2
fills them in with full styled output.

These tests focus on:

  1. Backend registry: ``get_backend('pdf')`` returns a PDFBackend.
  2. End-to-end lifecycle: a Drawing renders to a valid PDF file
     with the right metadata.
  3. Sheet outline: the rectangle is drawn at sheet-size mm.
  4. Internal helpers: ``_hex_to_rgb``, ``_hex_to_rgb_or_white``,
     the MM_TO_PT constant.
  5. C2 stubs are no-ops (don't crash and don't write content).

All pure-Python. reportlab is a hard dependency.
"""

from __future__ import annotations

import math
from pathlib import Path

import pytest

from kenforma.drawing.document import Drawing
from kenforma.drawing.sheet import Sheet
from kenforma.drawing.backend import get_backend, PDFBackend, SVGBackend
from kenforma.drawing.backend._styles import LINE_WIDTH_VISIBLE_SHARP
from kenforma.drawing.backend.pdf import (
    MM_TO_PT,
    SKIP_NOTICE_MAX_LINES,
    SKIP_NOTICE_REASON_CHARS,
    _hex_to_rgb,
    _hex_to_rgb_or_white,
    _skip_notice_line,
)
from kenforma.drawing.view import HiddenLineData, OrthographicView


# ── Registry ──────────────────────────────────────────────────────────────────

class TestBackendRegistry:

    def test_get_backend_pdf_returns_pdf_backend(self):
        backend = get_backend('pdf')
        assert isinstance(backend, PDFBackend)

    def test_get_backend_svg_still_works(self):
        # Existing SVG registration shouldn't regress.
        backend = get_backend('svg')
        assert isinstance(backend, SVGBackend)

    def test_get_backend_unknown_raises(self):
        with pytest.raises(ValueError, match='Unknown drawing backend'):
            get_backend('jpeg')

    def test_pdf_returns_fresh_instance(self):
        # Each call should yield a fresh backend (state shouldn't leak
        # across drawings).
        a = get_backend('pdf')
        b = get_backend('pdf')
        assert a is not b


# ── Helpers ───────────────────────────────────────────────────────────────────

class TestHelpers:

    def test_mm_to_pt_constant(self):
        # 1 inch = 25.4 mm = 72 pt → MM_TO_PT = 72/25.4 ≈ 2.83464567
        assert math.isclose(MM_TO_PT, 72.0 / 25.4)
        # 100 mm → ~283.46 pt
        assert math.isclose(100 * MM_TO_PT, 283.46456692913387)

    def test_hex_to_rgb_black(self):
        assert _hex_to_rgb('#000000') == (0.0, 0.0, 0.0)

    def test_hex_to_rgb_white(self):
        assert _hex_to_rgb('#FFFFFF') == (1.0, 1.0, 1.0)

    def test_hex_to_rgb_with_no_hash(self):
        # lstrip('#') means "000000" works too.
        assert _hex_to_rgb('000000') == (0.0, 0.0, 0.0)

    def test_hex_to_rgb_invalid_length(self):
        with pytest.raises(ValueError, match='Invalid hex color'):
            _hex_to_rgb('#FFF')   # 3-digit shorthand not supported

    def test_hex_to_rgb_or_white_white_string(self):
        # The sheet style uses fill='white' (a CSS-style name).
        assert _hex_to_rgb_or_white('white') == (1.0, 1.0, 1.0)

    def test_hex_to_rgb_or_white_none(self):
        assert _hex_to_rgb_or_white(None) == (1.0, 1.0, 1.0)

    def test_hex_to_rgb_or_white_hex_passthrough(self):
        assert _hex_to_rgb_or_white('#000000') == (0.0, 0.0, 0.0)

    def test_hex_to_rgb_or_white_transparent(self):
        # PDF doesn't support transparent without RGBA; we fall back
        # to white (visually identical on a white-page PDF).
        assert _hex_to_rgb_or_white('transparent') == (1.0, 1.0, 1.0)
        assert _hex_to_rgb_or_white('none') == (1.0, 1.0, 1.0)


# ── End-to-end rendering ──────────────────────────────────────────────────────

class TestEndToEnd:
    """Render a Drawing to PDF and verify the file is well-formed."""

    def test_render_produces_pdf_file(self, tmp_path):
        d = Drawing(sheet=Sheet.B())
        backend = get_backend('pdf')
        out = tmp_path / 'test.pdf'
        result = backend.render(d, out)
        assert result == out.resolve()
        assert out.is_file()
        assert out.stat().st_size > 0

    def test_pdf_header_is_valid(self, tmp_path):
        d = Drawing(sheet=Sheet.B())
        backend = get_backend('pdf')
        out = tmp_path / 'test.pdf'
        backend.render(d, out)
        # PDF spec: file starts with "%PDF-<version>"
        head = out.read_bytes()[:8]
        assert head.startswith(b'%PDF-'), f'expected PDF header, got {head!r}'

    def test_pdf_has_eof_marker(self, tmp_path):
        # PDF files end with "%%EOF". reportlab writes this on save.
        d = Drawing(sheet=Sheet.B())
        backend = get_backend('pdf')
        out = tmp_path / 'test.pdf'
        backend.render(d, out)
        content = out.read_bytes()
        # The %%EOF marker should appear within the last 32 bytes.
        assert b'%%EOF' in content[-32:]

    def test_render_at_a4_size(self, tmp_path):
        d = Drawing(sheet=Sheet.A4())   # 297 × 210 mm
        backend = get_backend('pdf')
        out = tmp_path / 'a4.pdf'
        backend.render(d, out)
        assert out.is_file()
        # The PDF will report its mediabox in points. For A4 landscape:
        # 297 × MM_TO_PT ≈ 841.89 pt wide, 210 × MM_TO_PT ≈ 595.28 pt tall.
        content = out.read_bytes().decode('latin1', errors='replace')
        # Look for the MediaBox declaration anywhere in the file.
        assert '/MediaBox' in content

    def test_sheet_rect_is_inset_so_stroke_is_visible(self, tmp_path):
        """The sheet outline rect is inset by half the stroke width so
        the full stroke sits inside the mediabox. Without this inset,
        PDF viewers clip the stroke (which is centred on the rect's
        path) at the page edge, and the white-fill-on-white-page
        interior is invisible — net result: a blank-looking PDF.

        This test decodes the page's content stream and asserts the
        rect coordinates are NOT (0, 0) — i.e. the rect is inset.
        """
        import re
        import base64
        import zlib

        d = Drawing(sheet=Sheet.B())
        backend = get_backend('pdf')
        out = tmp_path / 'inset.pdf'
        backend.render(d, out)

        content = out.read_bytes()

        # Find the page's Contents stream object.
        m = re.search(rb'/Contents\s+(\d+)\s+\d+\s+R', content)
        assert m, 'PDF has no /Contents reference — page is empty'
        obj_num = m.group(1).decode()
        obj_start = content.find(f'{obj_num} 0 obj'.encode())
        obj_end = content.find(b'endobj', obj_start)
        obj_body = content[obj_start:obj_end]
        stream_m = re.search(rb'stream\r?\n([\s\S]+?)endstream', obj_body)
        assert stream_m, 'Contents object has no stream'

        # reportlab writes ASCII85 + Flate-compressed content streams
        # by default in PDF 1.3 output. The ASCII85 ~> terminator sits
        # directly against the 'endstream' keyword (no newline between).
        payload = stream_m.group(1).rstrip()
        # Remove the ASCII85 terminator exactly once. It used to be
        # `.rstrip(b'~>')`, which strips *any* trailing run of `~` and `>` —
        # and `>` is a legal ASCII85 character, so a payload legitimately
        # ending in one lost it and zlib got a truncated stream. Latent
        # since D3: it only bites when the encoded bytes happen to end that
        # way, so an unrelated change to what is drawn can trigger it.
        if payload.endswith(b'~>'):
            payload = payload[:-2]
        ascii85_data = payload
        flate_bytes = base64.a85decode(ascii85_data)
        graphics = zlib.decompress(flate_bytes).decode('latin1')

        # The PDF rectangle operator is "x y w h re". For a B-size
        # sheet (431.8 × 279.4 mm) with 0.5 mm stroke, the inset
        # rect should be at (.25, .25) with size (431.3, 278.9).
        # Looser assertion: the rect's x and y are > 0 (inset, not
        # edge-on).
        rect_match = re.search(
            r'(\S+)\s+(\S+)\s+(\S+)\s+(\S+)\s+re\b', graphics,
        )
        assert rect_match, f'no rect operator in graphics stream: {graphics!r}'
        rx, ry, rw, rh = (float(rect_match.group(i)) for i in (1, 2, 3, 4))
        assert rx > 0, (
            f'sheet rect should be inset (rx > 0), got rx={rx}. '
            f'Edge-on rects have their stroke clipped by PDF viewers.'
        )
        assert ry > 0, (
            f'sheet rect should be inset (ry > 0), got ry={ry}.'
        )

    def test_render_at_a3_size(self, tmp_path):
        d = Drawing(sheet=Sheet.A3())   # 420 × 297 mm
        backend = get_backend('pdf')
        out = tmp_path / 'a3.pdf'
        backend.render(d, out)
        assert out.is_file()
        assert out.stat().st_size > 0

    def test_metadata_populated_in_pdf(self, tmp_path):
        from kenforma.drawing.document import DrawingMetadata
        d = Drawing(
            sheet=Sheet.B(),
            metadata=DrawingMetadata(
                title='Test Drawing',
                author='Andrew Duggleby',
            ),
        )
        backend = get_backend('pdf')
        out = tmp_path / 'metadata.pdf'
        backend.render(d, out)
        # PDF metadata is embedded as escaped strings in the trailer.
        # We don't reverse-engineer the encoding here — just confirm
        # the title appears somewhere in the file.
        content = out.read_bytes()
        # reportlab encodes the title in the Info dict; the literal
        # string should be present (possibly with parens or angle
        # brackets per PDF spec).
        assert b'Test Drawing' in content

    def test_finalize_before_begin_raises(self):
        # Defensive: calling finalize() without begin_drawing is a
        # programmer error.
        backend = PDFBackend()
        with pytest.raises(RuntimeError, match='before begin_drawing'):
            backend.finalize(Path('/tmp/never'))


# ── Lifecycle hooks (still-stubs in C2: render_annotation, render_title_block) ──

class TestC2StubsAreNoOps:
    """Degenerate inputs must not cost the sheet.

    A view with no HLR data, or an annotation this backend has no
    renderer for, produces a valid PDF without the missing layer —
    but an undrawable annotation is now *recorded* rather than
    dropped in silence. ``render_view`` got its implementation in C2;
    tested separately."""

    def test_render_view_handles_view_with_no_hlr_data(self, tmp_path):
        # If a view's hidden_line_data returns a non-None object with
        # a None bbox, render_view should bail without crashing.
        d = Drawing(sheet=Sheet.B())
        backend = get_backend('pdf')

        from kenforma.drawing.view._hidden_line import HiddenLineData

        class _EmptyView:
            pos = (100, 100)
            scale = 1.0
            def hidden_line_data(self):
                data = HiddenLineData()
                data.bbox = None
                return data

        backend.begin_drawing(d, tmp_path / 'test.pdf')
        backend.render_view(_EmptyView())   # no crash
        backend.render_sheet(d.sheet)
        backend.finalize(tmp_path / 'test.pdf')
        assert (tmp_path / 'test.pdf').is_file()

    def test_render_annotation_rejects_a_type_it_cannot_draw(self, tmp_path):
        # Was: render_annotation returned quietly for an annotation with
        # no render_pdf, so a PDF could come back missing a dimension
        # with nothing in the log, the file or the result to say so.
        # It now raises, and Backend.render turns that into a recorded
        # skip (see test_render_records_the_skip_and_still_writes).
        from kenforma.drawing.backend._backend_base import AnnotationUnsupported

        d = Drawing(sheet=Sheet.B())
        backend = get_backend('pdf')

        class _FakeAnnotation:
            pass

        backend.begin_drawing(d, tmp_path / 'test.pdf')
        with pytest.raises(AnnotationUnsupported, match='render_pdf'):
            backend.render_annotation(_FakeAnnotation(), d)

    def test_render_records_the_skip_and_still_writes(self, tmp_path):
        # One undrawable annotation costs that annotation, not the
        # sheet: the PDF is still written, and the skip is recorded.
        d = Drawing(sheet=Sheet.B())
        backend = get_backend('pdf')

        class _FakeAnnotation:
            pass

        d.annotations.append(_FakeAnnotation())
        out = tmp_path / 'test.pdf'
        backend.render(d, out)

        assert out.is_file()
        assert len(backend.skipped) == 1
        skip = backend.skipped[0]
        assert skip.annotation_type == '_FakeAnnotation'
        assert 'render_pdf' in skip.reason

    def test_strict_render_raises_instead_of_skipping(self, tmp_path):
        d = Drawing(sheet=Sheet.B())
        backend = get_backend('pdf')

        class _FakeAnnotation:
            pass

        d.annotations.append(_FakeAnnotation())
        from kenforma.drawing.backend._backend_base import AnnotationUnsupported
        with pytest.raises(AnnotationUnsupported):
            backend.render(d, tmp_path / 'test.pdf', strict=True)

    def test_render_title_block_is_noop(self, tmp_path):
        d = Drawing(sheet=Sheet.B())
        backend = get_backend('pdf')

        backend.begin_drawing(d, tmp_path / 'test.pdf')
        backend.render_title_block(d)   # no crash
        backend.finalize(tmp_path / 'test.pdf')
        assert (tmp_path / 'test.pdf').is_file()


# ── render_view with real polylines ───────────────────────────────────────────

def _page_content_stream(path) -> str:
    """The page's decoded content-stream operators, as text.

    reportlab ASCII85s then Flates the page content, so nothing drawn on
    the sheet is greppable in the raw bytes. Two callers now — the
    polyline tests below and the skip notice's — so it is a module
    function rather than a method on either.
    """
    import base64
    import re
    import zlib

    content = Path(path).read_bytes()
    m = re.search(rb'/Contents\s+(\d+)\s+\d+\s+R', content)
    obj_num = m.group(1).decode()
    obj_start = content.find(f'{obj_num} 0 obj'.encode())
    obj_end = content.find(b'endobj', obj_start)
    obj_body = content[obj_start:obj_end]
    stream_m = re.search(rb'stream\r?\n([\s\S]+?)endstream', obj_body)
    payload = stream_m.group(1).rstrip()
    # Remove the ASCII85 terminator exactly once. It used to be
    # `.rstrip(b'~>')`, which strips *any* trailing run of `~` and `>` —
    # and `>` is a legal ASCII85 character, so a payload legitimately
    # ending in one lost it and zlib got a truncated stream. Latent
    # since D3: it only bites when the encoded bytes happen to end that
    # way, so an unrelated change to what is drawn can trigger it — the
    # arrowhead correction in this branch did.
    if payload.endswith(b'~>'):
        payload = payload[:-2]
    ascii85_data = payload
    flate_bytes = base64.a85decode(ascii85_data)
    return zlib.decompress(flate_bytes).decode('latin1')


def _pdf_keywords(path) -> str:
    """The document's ``/Keywords`` value, unescaped.

    reportlab always writes the entry — ``/Keywords ()`` when nothing
    set it — so presence proves nothing and the tests read the value.
    PDF literal strings escape ``(``, ``)`` and ``\\``, and encode
    non-ASCII as octal, which a skip reason full of parentheses and em
    dashes hits immediately. Resolved here rather than worked around in
    each assertion.
    """
    import re

    raw = Path(path).read_bytes()
    m = re.search(rb'/Keywords\s*\((.*?)\)(?=\s*/)', raw, re.DOTALL)
    assert m is not None, f'{path} has no /Keywords entry at all'

    def _unescape(match):
        body = match.group(1)
        if body in (b'(', b')', b'\\'):
            return body
        return bytes([int(body, 8) & 0xFF])

    return re.sub(rb'\\([()\\]|[0-7]{1,3})', _unescape,
                  m.group(1)).decode('latin1')


class TestRenderViewPolylines:
    """Exercise render_view with a view whose HiddenLineData has
    real visible polylines. Verifies polylines hit the PDF as moveTo+
    lineTo path commands, and the per-category line widths get
    applied."""

    def _make_stub_view(self, *, visible_polylines=None,
                       hidden_polylines=None, bbox=(0, 0, 50, 50)):
        from kenforma.drawing.view._hidden_line import HiddenLineData

        class _StubView:
            # Hand-rolled rather than an OrthographicView subclass, so
            # it has to carry the View ABC's surface itself — including
            # effective_scale, which every backend now reads instead of
            # unpacking `scale` for itself.
            pos = (200, 150)
            scale = 1.0
            effective_scale = 1.0

            def __init__(self):
                data = HiddenLineData()
                data.bbox = bbox
                data.visible_sharp = visible_polylines or []
                data.hidden_sharp  = hidden_polylines or []
                self._data = data

            def hidden_line_data(self):
                return self._data

        return _StubView()

    def _render_to_stream(self, d, view, tmp_path):
        """Render a drawing with one view, then decode and return the
        page's content-stream graphics ops as a string."""
        backend = get_backend('pdf')
        out = tmp_path / 'view.pdf'

        backend.begin_drawing(d, out)
        backend.render_sheet(d.sheet)
        backend.render_view(view)
        backend.finalize(out)

        return _page_content_stream(out)

    def test_visible_sharp_polyline_renders(self, tmp_path):
        d = Drawing(sheet=Sheet.B())
        view = self._make_stub_view(
            visible_polylines=[
                [(0.0, 0.0), (50.0, 0.0), (50.0, 30.0), (0.0, 30.0), (0.0, 0.0)],
            ],
        )
        ops = self._render_to_stream(d, view, tmp_path)
        # PDF moveTo is 'm', lineTo is 'l'. The square polyline produces
        # one 'm' and four 'l' operators.
        assert ' m' in ops, f'no moveTo emitted: {ops[:300]}'
        assert ' l' in ops, f'no lineTo emitted: {ops[:300]}'

    def test_no_geometry_emits_no_path(self, tmp_path):
        d = Drawing(sheet=Sheet.B())
        # Stub view with no polylines but a valid bbox.
        view = self._make_stub_view(bbox=(0, 0, 10, 10))
        ops = self._render_to_stream(d, view, tmp_path)
        # Sheet rect uses 're' (rectangle); a polyline-less view should
        # emit zero 'm'/'l' beyond the sheet.
        # (Sheet rect uses 're' not 'm', so the absence of 'm' confirms
        # no view polyline.)
        assert ' m' not in ops or ops.count(' m') == 0

    def test_visible_and_hidden_polylines_get_different_widths(self, tmp_path):
        # visible_sharp is 0.6 mm; hidden_sharp is 0.3 mm.
        # Both should appear in the stream as line-width changes.
        d = Drawing(sheet=Sheet.B())
        view = self._make_stub_view(
            visible_polylines=[[(0.0, 0.0), (10.0, 0.0)]],
            hidden_polylines=[[(0.0, 5.0), (10.0, 5.0)]],
        )
        ops = self._render_to_stream(d, view, tmp_path)
        # The PDF 'w' operator sets line width. We should see both
        # 0.5 and 0.35 (or equivalent floating representations).
        assert '0.6 w' in ops or '.6 w' in ops
        assert '0.3 w' in ops or '.3 w' in ops

class TestArrowheadsPointTheSameWay:
    """The two backends must draw the same triangle, not just place it.

    ``pdf_draw_arrowhead`` and ``_arrowhead_svg`` take the same
    arguments and every call site passes them the same vectors — but
    PDF computed its base at ``tip - length * u_inward`` while SVG used
    ``tip + length * u_inward``. Every arrowhead in every PDF kenforma
    produced since D3 was therefore mirrored through its own tip, with
    the body outside the extension line instead of inward along the
    dimension line.

    Nothing caught it. The source agreed with itself at all ten call
    sites, because the disagreement was inside the two helpers; and the
    cross-backend parity tests compare where an annotation is *placed*,
    which was never wrong. So this compares the geometry the two
    helpers actually produce — the only level at which the bug is
    visible.
    """

    ARGS = dict(tip=(10.0, 0.0), u_inward=(1.0, 0.0), u_perp=(0.0, 1.0),
                length=3.0, half_width=0.8)

    def _svg_triangle(self):
        import re

        from kenforma.drawing.annotation.dimension import _arrowhead_svg
        markup = _arrowhead_svg(fill='#000000', **self.ARGS)
        points = re.search(r'points="([^"]+)"', markup).group(1)
        return [tuple(round(float(v), 6) for v in p.split(','))
                for p in points.split()]

    def _pdf_triangle(self):
        """The triangle reportlab was asked to fill, via a spy canvas.

        A stub rather than decoding the page: the question is what the
        helper computed, and a content stream would answer it after a
        transform and a round-trip through PDF's number formatting.
        """
        from kenforma.drawing.annotation._pdf_helpers import pdf_draw_arrowhead

        class _SpyPath:
            def __init__(self):
                self.points = []

            def moveTo(self, x, y):
                self.points.append((round(x, 6), round(y, 6)))

            def lineTo(self, x, y):
                self.points.append((round(x, 6), round(y, 6)))

            def close(self):
                pass

        class _SpyCanvas:
            def __init__(self):
                self.path = _SpyPath()

            def beginPath(self):
                return self.path

            def drawPath(self, path, stroke=1, fill=0):
                self.drawn = (path, stroke, fill)

        canvas = _SpyCanvas()
        pdf_draw_arrowhead(canvas, **self.ARGS)
        return canvas.path.points

    def test_the_two_backends_draw_the_same_triangle(self):
        assert self._pdf_triangle() == self._svg_triangle()

    def test_the_base_is_inward_of_the_tip(self):
        """Y14.2: the apex sits on the extension line, body inward.

        Stated as an absolute rather than only as a comparison, so that
        making the two backends agree on the *wrong* side would still
        fail. With ``tip=(10,0)`` and ``u_inward=(1,0)``, the base
        corners belong at x=13, not x=7.
        """
        triangle = self._pdf_triangle()
        assert triangle[0] == (10.0, 0.0)          # apex at the tip
        assert {p[0] for p in triangle[1:]} == {13.0}

    def test_the_arrowhead_is_filled_and_not_stroked(self):
        # Unchanged behaviour, pinned while this file is open: a
        # stroked arrowhead prints heavier than its SVG twin.
        from kenforma.drawing.annotation._pdf_helpers import pdf_draw_arrowhead

        class _Spy:
            def beginPath(self):
                class _P:
                    def moveTo(self, *a): pass
                    def lineTo(self, *a): pass
                    def close(self): pass
                self._p = _P()
                return self._p

            def drawPath(self, path, stroke=1, fill=0):
                self.call = (stroke, fill)

        spy = _Spy()
        pdf_draw_arrowhead(spy, **self.ARGS)
        assert spy.call == (0, 1)

# ── The skipped-annotation notice ─────────────────────────────────────────────

class TestTheSkipNotice:
    """What ``note_skipped_annotation`` puts in the file.

    QA's ``test_drawing_export_skips.py`` asserts the *consequence* — a
    PDF that lost an annotation is not byte-identical to one that lost
    nothing — and left the choice of marker to this seat. These are the
    assertions about the choice: a boxed notice drawn on the sheet, and
    the full skip strings in the document's ``/Keywords``.

    Two channels for the same reason SVG has two: a PDF that gets
    printed needs the loss visible to the person holding the paper, and
    a PDF that gets diffed or swept needs it readable without
    rasterising the page.
    """

    class _Undrawable:
        """No ``render_pdf``, so the backend records it as a skip."""

    def _render(self, tmp_path, *annotations, name='out.pdf'):
        d = Drawing(sheet=Sheet.B())
        d.annotations.extend(annotations)
        out = tmp_path / name
        backend = get_backend('pdf')
        backend.render(d, out)
        return backend, out

    def test_the_notice_is_drawn_on_the_sheet(self, tmp_path):
        _, out = self._render(tmp_path, self._Undrawable())
        ops = _page_content_stream(out)
        assert 'INCOMPLETE' in ops
        assert '1 ANNOTATION NOT DRAWN' in ops

    def test_the_notice_names_the_annotation_that_went_missing(self, tmp_path):
        _, out = self._render(tmp_path, self._Undrawable())
        ops = _page_content_stream(out)
        # The type, so the reader can find it in the .kendraw, and the
        # reason, so they know whether it is their mistake or a bug.
        assert '_Undrawable' in ops
        assert 'render_pdf' in ops

    def test_the_heading_counts_and_pluralises(self, tmp_path):
        _, out = self._render(tmp_path, self._Undrawable(), self._Undrawable())
        assert '2 ANNOTATIONS NOT DRAWN' in _page_content_stream(out)

    def test_a_clean_render_draws_no_notice(self, tmp_path):
        _, out = self._render(tmp_path)
        assert 'INCOMPLETE' not in _page_content_stream(out)

    def test_a_long_list_is_summarised_rather_than_running_off_the_sheet(
            self, tmp_path):
        n = SKIP_NOTICE_MAX_LINES + 3
        _, out = self._render(tmp_path, *[self._Undrawable() for _ in range(n)])
        ops = _page_content_stream(out)
        assert f'{n} ANNOTATIONS NOT DRAWN' in ops
        assert f'and {n - SKIP_NOTICE_MAX_LINES} more' in ops

    def test_the_keywords_carry_every_skip_untruncated(self, tmp_path):
        _, out = self._render(tmp_path, self._Undrawable())
        keywords = _pdf_keywords(out)
        # The full SkippedAnnotation string, not the elided sheet form.
        assert '_Undrawable' in keywords
        assert 'has no render_pdf() method' in keywords

    def test_a_clean_render_sets_no_keywords(self, tmp_path):
        _, out = self._render(tmp_path)
        assert _pdf_keywords(out) == ''

    def test_a_reused_backend_does_not_carry_losses_forward(self, tmp_path):
        """``begin_drawing`` resets, the way ``Backend.render`` resets
        ``self.skipped``. Without this a second export from the same
        instance would stamp the first drawing's losses onto a complete
        sheet — a false alarm, which is worse than the silence it
        replaced."""
        backend = get_backend('pdf')
        lossy = Drawing(sheet=Sheet.B())
        lossy.annotations.append(self._Undrawable())
        backend.render(lossy, tmp_path / 'lossy.pdf')

        clean_out = tmp_path / 'clean.pdf'
        backend.render(Drawing(sheet=Sheet.B()), clean_out)
        assert 'INCOMPLETE' not in _page_content_stream(clean_out)
        assert _pdf_keywords(clean_out) == ''


class TestTheNoticeLine:
    """``_skip_notice_line`` — the sheet form of one skip."""

    def _skip(self, reason, annotation_type='LinearDimension'):
        from kenforma.drawing.backend._backend_base import SkippedAnnotation
        return SkippedAnnotation(annotation=object(),
                                 annotation_type=annotation_type,
                                 reason=reason)

    def test_type_then_reason(self):
        assert _skip_notice_line(self._skip('nowhere to anchor')) == \
            'LinearDimension: nowhere to anchor'

    def test_newlines_are_collapsed(self):
        # reportlab's drawString does not wrap and treats a newline as a
        # glyph, so a multi-line exception message would come out as one
        # run of boxes across the sheet.
        line = _skip_notice_line(self._skip('first line\n  second line'))
        assert '\n' not in line
        assert line.endswith('first line second line')

    def test_a_long_reason_is_elided(self):
        long_reason = 'x' * 400
        line = _skip_notice_line(self._skip(long_reason))
        assert line.endswith('…')
        assert len(line) <= len('LinearDimension: ') + SKIP_NOTICE_REASON_CHARS

    def test_a_short_reason_is_left_alone(self):
        assert '…' not in _skip_notice_line(self._skip('short'))


class TestViewStrokeIsSheetMm:
    """QA1: a 2:1 view must not paint visible edges twice as thick."""

    def test_set_line_width_divides_by_the_view_scale(self, tmp_path):
        class _Part:
            name = 'bar'

        def _view(pos, scale=None):
            view = OrthographicView(part=_Part(), projection='front', pos=pos)
            data = HiddenLineData(visible_sharp=[
                [(-1, -1), (1, -1), (1, 1), (-1, 1), (-1, -1)],
            ])
            data.recompute_bbox()
            view._hidden_line_data = data
            if scale is not None:
                view.scale = scale
            return view

        widths = []
        orig = PDFBackend.render_view

        def wrapped(self, view):
            canvas = self._canvas
            real = canvas.setLineWidth

            def spy(width):
                widths.append((view.effective_scale, float(width)))
                return real(width)

            canvas.setLineWidth = spy
            try:
                return orig(self, view)
            finally:
                canvas.setLineWidth = real

        drawing = Drawing(sheet=Sheet.A(scale='1:1'))
        drawing.view(_view((80.0, 120.0)))
        drawing.view(_view((160.0, 120.0), scale=2.0))
        PDFBackend.render_view = wrapped
        try:
            drawing.export(tmp_path / 'out.pdf', backend='pdf')
        finally:
            PDFBackend.render_view = orig
        by_scale = {scale: width for scale, width in widths}
        assert by_scale[1.0] == pytest.approx(LINE_WIDTH_VISIBLE_SHARP)
        assert by_scale[2.0] == pytest.approx(LINE_WIDTH_VISIBLE_SHARP / 2.0)


class TestBackendName:

    def test_pdf_name_is_svg(self):
        # PDF reuses the SVG-side unicode glyphs (⌀, °, ±) since
        # reportlab supports unicode natively. The 'name' attribute
        # points at the registry's 'svg' entries on purpose.
        backend = PDFBackend()
        assert backend.name == 'svg'

    def test_svg_name_is_svg(self):
        # The SVG backend gained a name attribute in C1 too.
        backend = SVGBackend()
        assert backend.name == 'svg'


# ── Drawing.export entry-point ────────────────────────────────────────────────

class TestDrawingExport:
    """``Drawing.export(backend='pdf', ...)`` should dispatch to
    PDFBackend.render."""

    def test_export_with_backend_pdf(self, tmp_path):
        d = Drawing(sheet=Sheet.B())
        out = tmp_path / 'exported.pdf'
        d.export(out, backend='pdf')
        assert out.is_file()
        head = out.read_bytes()[:5]
        assert head == b'%PDF-'
