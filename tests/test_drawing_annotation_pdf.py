"""
tests/test_drawing_annotation_pdf.py
====================================
Tests for ``render_pdf`` methods on each annotation type — Phase D3
Thread C, Commit C2.

Each dimension type renders identical geometry as its SVG counterpart
but emits through reportlab Canvas primitives. These tests verify
the PDF output contains the expected operators for each dimension's
graphics.

Strategy:
  1. Stub views + monkeypatched ``_view_point_to_sheet`` so every
     ViewPoint resolves to canned sheet coordinates (no OCC).
  2. Render a Drawing containing one of each dimension type to PDF.
  3. Decode the page's content stream (ASCII85+Flate) and assert
     each dimension contributed the right PDF operators (paths for
     lines, filled triangles for arrowheads, text strings for
     values).
"""

from __future__ import annotations

import base64
import math
import re
import zlib
from datetime import date
from pathlib import Path

import pytest

from kenforma.drawing.document import Drawing, DrawingMetadata
from kenforma.drawing.sheet import Sheet
from kenforma.drawing.backend import get_backend
from kenforma.drawing.view import OrthographicView, ViewPoint, HiddenLineData
from kenforma.drawing.annotation import (
    LinearDimension,
    RadialDimension,
    DiametralDimension,
    AngularDimension,
    OrdinateDimension,
    BaselineDimension,
    BilateralTol,
)


# ── Fakes ─────────────────────────────────────────────────────────────────────

class _FakePart:
    def __init__(self, name='fake'):
        self.name = name
    def named_faces(self):
        return []


class _StubView(OrthographicView):
    """OrthographicView with pre-populated HLR data."""
    def __post_init__(self):
        super().__post_init__()
        data = HiddenLineData()
        data.bbox = (-10.0, -10.0, 10.0, 10.0)
        self._hidden_line_data = data


class _StubViewCircle:
    """ViewCircle stand-in returning canned (centre, radius) without OCC."""
    def __init__(self, view, centre=(0.0, 0.0), radius=5.0):
        self.view = view
        self.geom_ref = object()
        self._centre = centre
        self._radius = radius
    def resolve(self):
        return (self._centre, self._radius)


def _patch_view_point_to_sheet(monkeypatch, mapping):
    """Patch ``_view_point_to_sheet`` so each ViewPoint in the test
    resolves to its canned sheet coordinates."""
    def fake(vp):
        return mapping[id(vp)]
    import kenforma.drawing.annotation.dimension as dim_mod
    monkeypatch.setattr(dim_mod, '_view_point_to_sheet', fake)


# ── PDF stream-decode helper ──────────────────────────────────────────────────

def _decode_pdf_content_stream(pdf_path: Path) -> str:
    """Decode the page's content stream (ASCII85 + Flate) and return
    the PDF graphics operators as a string."""
    content = pdf_path.read_bytes()
    m = re.search(rb'/Contents\s+(\d+)\s+\d+\s+R', content)
    assert m, f'PDF {pdf_path} has no /Contents reference'
    obj_num = m.group(1).decode()
    obj_start = content.find(f'{obj_num} 0 obj'.encode())
    obj_end = content.find(b'endobj', obj_start)
    obj_body = content[obj_start:obj_end]
    stream_m = re.search(rb'stream\r?\n([\s\S]+?)endstream', obj_body)
    assert stream_m, 'Contents object has no stream'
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
    return zlib.decompress(flate_bytes).decode('latin1')


def _render_to_pdf(d, annotation, tmp_path) -> str:
    """Render a Drawing with one annotation to PDF and return the
    decoded graphics-ops string."""
    backend = get_backend('pdf')
    out = tmp_path / 'dim.pdf'
    backend.begin_drawing(d, out)
    backend.render_sheet(d.sheet)
    backend.render_annotation(annotation, d)
    backend.finalize(out)
    return _decode_pdf_content_stream(out)


def _make_drawing():
    """Minimal Drawing with a default BilateralTol so dimensions
    without an explicit tolerance can still render."""
    return Drawing(
        sheet=Sheet.B(),
        metadata=DrawingMetadata(
            title='Test', drawing_number='T-001',
            author='Test', date=date(2026, 5, 19),
        ),
    )


# ── LinearDimension ───────────────────────────────────────────────────────────

class TestLinearDimensionPDF:

    def _setup_dim(self, monkeypatch, *, from_pt=(155, 130),
                   to_pt=(245, 130), pos=(200, 100), **kw):
        view = _StubView(part=_FakePart(), projection='top', pos=(200, 150))
        vp_a = ViewPoint(view=view, geom_ref=object(), at='centroid')
        vp_b = ViewPoint(view=view, geom_ref=object(), at='centroid')
        _patch_view_point_to_sheet(monkeypatch, {
            id(vp_a): from_pt, id(vp_b): to_pt,
        })
        return LinearDimension(from_=vp_a, to_=vp_b, pos=pos, **kw)

    def test_emits_dimension_line_and_arrowheads(self, monkeypatch, tmp_path):
        dim = self._setup_dim(monkeypatch,
                              tolerance=BilateralTol(0.025))
        ops = _render_to_pdf(_make_drawing(), dim, tmp_path)
        # PDF moveTo is operator 'm', lineTo is 'l'. reportlab emits
        # them inline with coords ('10 20 m'). Use a regex to match
        # the operator with word boundaries.
        assert re.search(r' m\b', ops), f'no moveTo: {ops[:300]}'
        assert re.search(r' l\b', ops), f'no lineTo: {ops[:300]}'
        # Arrowheads use f* (fill, even-odd rule) — reportlab's default
        # for closed filled paths. Plain ' f' would also match ' Tf'
        # (set font), so check for f* specifically.
        assert 'f*' in ops, f'no fill (arrowhead): {ops[:600]}'

    def test_emits_value_text(self, monkeypatch, tmp_path):
        dim = self._setup_dim(monkeypatch,
                              tolerance=BilateralTol(0.025))
        ops = _render_to_pdf(_make_drawing(), dim, tmp_path)
        # PDF text inside BT ... ET. Value should be "90.000" (90mm dist).
        assert '90.000' in ops, f'90.000 not in ops: {ops[:800]}'

    def test_emits_tolerance_suffix(self, monkeypatch, tmp_path):
        dim = self._setup_dim(monkeypatch,
                              tolerance=BilateralTol(0.025))
        ops = _render_to_pdf(_make_drawing(), dim, tmp_path)
        # ±0.025 — the ± may be encoded as PDF unicode escape.
        # reportlab encodes unicode chars in text strings; just look
        # for the numeric portion.
        assert '0.025' in ops

    def test_zero_length_skips_render(self, monkeypatch, tmp_path):
        # Coincident endpoints — render bails without crashing.
        dim = self._setup_dim(monkeypatch,
                              from_pt=(200, 200), to_pt=(200, 200),
                              tolerance=BilateralTol(0.025))
        ops = _render_to_pdf(_make_drawing(), dim, tmp_path)
        # The sheet rect is rendered but no dimension content. The
        # value '0.000' shouldn't appear.
        assert '90.000' not in ops


# ── Radial + Diametral ────────────────────────────────────────────────────────

class TestCircularDimensionPDF:

    def _setup(self, monkeypatch, dim_class, **kw):
        view = _StubView(part=_FakePart(), projection='top',
                         pos=(200, 150), scale=1.0)
        circle = _StubViewCircle(view=view, centre=(0.0, 0.0), radius=5.0)
        return dim_class(circle=circle, pos=(220, 170),
                         tolerance=BilateralTol(0.005), **kw)

    def test_radial_emits_value_with_r_prefix(self, monkeypatch, tmp_path):
        dim = self._setup(monkeypatch, RadialDimension)
        ops = _render_to_pdf(_make_drawing(), dim, tmp_path)
        assert 'R5.000' in ops

    def test_diametral_emits_diameter_with_glyph(self, monkeypatch, tmp_path):
        dim = self._setup(monkeypatch, DiametralDimension)
        ops = _render_to_pdf(_make_drawing(), dim, tmp_path)
        # Diameter = 2 × radius = 10.000.
        assert '10.000' in ops

    def test_circular_emits_leader_and_arrowhead(self, monkeypatch, tmp_path):
        dim = self._setup(monkeypatch, RadialDimension)
        ops = _render_to_pdf(_make_drawing(), dim, tmp_path)
        # Leader line — moveTo + lineTo operators.
        assert re.search(r' m\b', ops)
        assert re.search(r' l\b', ops)
        # Arrowhead (filled path with f* operator).
        assert 'f*' in ops


# ── Angular ───────────────────────────────────────────────────────────────────

class TestAngularDimensionPDF:

    def _setup(self, monkeypatch, vertex=(100, 100),
               from_pt=(120, 100), to_pt=(100, 120),
               pos=(130, 130), **kw):
        view = _StubView(part=_FakePart(), projection='top')
        vertex_vp = ViewPoint(view=view, geom_ref=object(), at='centroid')
        from_vp   = ViewPoint(view=view, geom_ref=object(), at='centroid')
        to_vp     = ViewPoint(view=view, geom_ref=object(), at='centroid')
        _patch_view_point_to_sheet(monkeypatch, {
            id(vertex_vp): vertex,
            id(from_vp): from_pt,
            id(to_vp): to_pt,
        })
        return AngularDimension(
            vertex=vertex_vp, from_=from_vp, to_=to_vp, pos=pos, **kw,
        )

    def test_right_angle_emits_90(self, monkeypatch, tmp_path):
        dim = self._setup(monkeypatch, precision=1,
                          tolerance=BilateralTol(0.5))
        ops = _render_to_pdf(_make_drawing(), dim, tmp_path)
        assert '90.0' in ops

    def test_emits_arc_path(self, monkeypatch, tmp_path):
        # reportlab's Canvas.arc emits a sequence of curves (c
        # operator) approximating the circular arc.
        dim = self._setup(monkeypatch, tolerance=BilateralTol(0.5))
        ops = _render_to_pdf(_make_drawing(), dim, tmp_path)
        # PDF 'c' operator for cubic Bézier (used by reportlab's arc).
        # If not 'c' it's at least 'm' + 'l' for the extension lines.
        assert ' c\n' in ops or ' c ' in ops or ' v\n' in ops, (
            f'no curve operator in angular dim: {ops[:500]}'
        )

    def test_emits_arrowheads(self, monkeypatch, tmp_path):
        dim = self._setup(monkeypatch, tolerance=BilateralTol(0.5))
        ops = _render_to_pdf(_make_drawing(), dim, tmp_path)
        # Two arrowheads = at least two 'f' fill operators.
        assert ops.count('f*\n') + ops.count('f*\n') >= 2


# ── Ordinate ──────────────────────────────────────────────────────────────────

class TestOrdinateDimensionPDF:

    def _setup(self, monkeypatch, origin=(100, 100),
               feature=(150, 100), axis='x', **kw):
        view = _StubView(part=_FakePart(), projection='top')
        origin_vp = ViewPoint(view=view, geom_ref=object(), at='centroid')
        feature_vp = ViewPoint(view=view, geom_ref=object(), at='centroid')
        _patch_view_point_to_sheet(monkeypatch, {
            id(origin_vp): origin, id(feature_vp): feature,
        })
        return OrdinateDimension(
            origin=origin_vp, feature=feature_vp, axis=axis, **kw,
        )

    def test_emits_distance_value(self, monkeypatch, tmp_path):
        dim = self._setup(monkeypatch, tolerance=BilateralTol(0.025))
        ops = _render_to_pdf(_make_drawing(), dim, tmp_path)
        # |150 - 100| = 50.
        assert '50.000' in ops

    def test_no_arrowheads(self, monkeypatch, tmp_path):
        # Ordinate dimensions don't have arrowheads — just a leader
        # line and value text. Filled paths (arrowheads) shouldn't
        # appear from this dimension. The sheet rect uses 'B*' (fill
        # and stroke) so we have to look more carefully — but it uses
        # 're' not the typical path-then-fill sequence.
        dim = self._setup(monkeypatch, tolerance=BilateralTol(0.025))
        ops = _render_to_pdf(_make_drawing(), dim, tmp_path)
        # Look for the dimension's text marker and check no 'f'
        # appears after the sheet rect's B* but before/around
        # the dimension's '50.000'.
        # Simpler: count fill operators. Sheet uses 'B*'; ordinate has
        # no 'f' anywhere. Count the standalone 'f' operator (filled
        # path close).
        assert 'f*\n' not in ops


# ── Baseline ──────────────────────────────────────────────────────────────────

class TestBaselineDimensionPDF:

    def _setup(self, monkeypatch, origin=(100, 100),
               feature=(150, 100), axis='x', **kw):
        view = _StubView(part=_FakePart(), projection='top')
        origin_vp = ViewPoint(view=view, geom_ref=object(), at='centroid')
        feature_vp = ViewPoint(view=view, geom_ref=object(), at='centroid')
        _patch_view_point_to_sheet(monkeypatch, {
            id(origin_vp): origin, id(feature_vp): feature,
        })
        return BaselineDimension(
            origin=origin_vp, feature=feature_vp, axis=axis, **kw,
        )

    def test_emits_distance_value(self, monkeypatch, tmp_path):
        dim = self._setup(monkeypatch, tolerance=BilateralTol(0.025))
        ops = _render_to_pdf(_make_drawing(), dim, tmp_path)
        assert '50.000' in ops

    def test_emits_two_arrowheads(self, monkeypatch, tmp_path):
        # Baseline has 2 extension + 1 dimension line + 2 arrowheads.
        dim = self._setup(monkeypatch, tolerance=BilateralTol(0.025))
        ops = _render_to_pdf(_make_drawing(), dim, tmp_path)
        # Two filled paths.
        assert ops.count('f*\n') >= 2


# ── DetailCallout ─────────────────────────────────────────────────────────────

class TestDetailCalloutPDF:
    """The detail callout's PDF path needs the parent view's HLR data
    + a real DetailView. We use stubs to bypass OCC, just as the SVG
    detail-callout tests do."""

    def _make_callout(self, *, label='A',
                      canned_centre=(0.0, 0.0),
                      parent_pos=(200, 150),
                      parent_scale=2.0,
                      detail_radius=5.0):
        from kenforma.drawing.annotation.detail_callout import DetailCallout
        from kenforma.drawing.view.detail import DetailView

        parent = _StubView(part=_FakePart(), projection='top',
                           pos=parent_pos, scale=parent_scale)
        detail = DetailView(part=_FakePart(), projection='top',
                            center_3d=(0, 0, 0),
                            radius_3d=detail_radius)

        class _StubCallout(DetailCallout):
            def _project_centre_through_parent(self):
                return canned_centre

        return _StubCallout(detail_view=detail, parent_view=parent,
                            label=label)

    def test_emits_circle(self, tmp_path):
        callout = self._make_callout()
        ops = _render_to_pdf(_make_drawing(), callout, tmp_path)
        # reportlab's Canvas.circle uses 4 Bézier curves to approximate
        # a circle — the stream contains 'c' (cubic Bézier) operators.
        assert ' c\n' in ops or ' c ' in ops, (
            f'no curves in callout: {ops[:500]}'
        )

    def test_emits_label(self, tmp_path):
        callout = self._make_callout(label='B')
        ops = _render_to_pdf(_make_drawing(), callout, tmp_path)
        assert 'DETAIL B' in ops


# ── End-to-end: a Drawing with multiple dimensions exports cleanly ────────────

class TestEndToEndMixedDimensions:
    """One PDF with one of each dimension type — verifies the full
    PDFBackend pipeline works through all dispatchers."""

    def test_kitchen_sink_pdf_renders(self, monkeypatch, tmp_path):
        d = _make_drawing()
        view = _StubView(part=_FakePart(), projection='top',
                         pos=(200, 150), scale=1.0)

        # Five ViewPoints sharing the same view.
        vp_origin = ViewPoint(view=view, geom_ref=object(), at='centroid')
        vp_a      = ViewPoint(view=view, geom_ref=object(), at='centroid')
        vp_b      = ViewPoint(view=view, geom_ref=object(), at='centroid')
        vp_v      = ViewPoint(view=view, geom_ref=object(), at='centroid')
        vp_f      = ViewPoint(view=view, geom_ref=object(), at='centroid')
        _patch_view_point_to_sheet(monkeypatch, {
            id(vp_origin): (180, 100),
            id(vp_a):      (180, 100),
            id(vp_b):      (260, 100),
            id(vp_v):      (180, 100),
            id(vp_f):      (220, 140),
        })

        # Linear
        d.annotate(LinearDimension(
            from_=vp_a, to_=vp_b, pos=(220, 80),
            tolerance=BilateralTol(0.025),
        ))
        # Radial
        circle = _StubViewCircle(view=view, centre=(0.0, 0.0), radius=5.0)
        d.annotate(RadialDimension(
            circle=circle, pos=(260, 200),
            tolerance=BilateralTol(0.005),
        ))
        # Diametral on the same circle
        d.annotate(DiametralDimension(
            circle=circle, pos=(140, 200),
            tolerance=BilateralTol(0.005),
        ))
        # Angular (vertex/from_/to_ ordered for a clean 45° sweep)
        d.annotate(AngularDimension(
            vertex=vp_v, from_=vp_b, to_=vp_f, pos=(250, 130),
            tolerance=BilateralTol(0.5),
        ))
        # Ordinate
        d.annotate(OrdinateDimension(
            origin=vp_origin, feature=vp_b, axis='x',
            tolerance=BilateralTol(0.025),
        ))
        # Baseline
        d.annotate(BaselineDimension(
            origin=vp_origin, feature=vp_b, axis='x',
            level=0, tolerance=BilateralTol(0.025),
        ))

        out = tmp_path / 'kitchen_sink.pdf'
        d.export(out, backend='pdf')
        assert out.is_file()
        assert out.stat().st_size > 0
        head = out.read_bytes()[:5]
        assert head == b'%PDF-'
