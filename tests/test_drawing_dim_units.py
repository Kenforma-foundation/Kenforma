"""
tests/test_drawing_dim_units.py
===============================
``Drawing(units=DimUnits(...))`` converts model-mm lengths and prints
a bracketed secondary. An INCH sheet with no ``Drawing.units`` converts
too, so the ``DIMENSIONS ARE IN INCH`` note matches the numbers.

Goldens are the SVG ``<text>`` strings. No ``display`` marker, no
widget grabs. Hardware is UNVERIFIED.
"""

from __future__ import annotations

import base64
import re
import zlib
from dataclasses import dataclass
from datetime import date

import pytest

from kenforma.drawing import (
    BilateralTol,
    ChainDimension,
    DimUnits,
    Drawing,
    DrawingMetadata,
    LinearDimension,
    Sheet,
)
from kenforma.drawing.annotation import (
    DiametralDimension,
    HoleCallout,
    OrdinateDimension,
    RadialDimension,
    format_hole_callout,
)
from kenforma.drawing.annotation.units import format_length, format_limit_band
from kenforma.drawing.layout.lead_rulings import METRIC_GENERAL_TOLERANCE
from kenforma.drawing.layout.sheet_format import SheetFormat
from kenforma.drawing.view import HiddenLineData, OrthographicView
from kenforma.geometry.dimension import PlusMinus


BORE_MM = 15.85
BORE_TOL_MM = 0.013
DUAL = DimUnits(primary='inch', secondary='mm', secondary_style='brackets')
MM_DUAL = DimUnits(primary='mm', secondary='inch', secondary_style='brackets')
INCH_ONLY = DimUnits(primary='inch')

DIAMETRAL_GOLDEN = '⌀.6240 ±.0005 [⌀15.850 ±0.013]'
LINEAR_GOLDEN = '.6240 ±.0005 [15.850 ±0.013]'
RADIAL_GOLDEN = 'R.6240 ±.0005 [R15.850 ±0.013]'
ORDINATE_GOLDEN = LINEAR_GOLDEN
CHAIN_GOLDEN = LINEAR_GOLDEN
HOLE_GOLDEN = '⌀.6240 THRU [⌀15.85 THRU]'
INCH_ONLY_GOLDEN = '.6240 ±.0005'
BELOW_GOLDEN = '.6240 ±.0005\n[15.850 ±0.013]'
MM_DEFAULT_GOLDEN = '15.850 ±0.013'


class _MockPart:
    name = 'mock'


@dataclass(frozen=True)
class _MockFace:
    identifier: str


class _StubViewCircle:
    def __init__(self, view, centre=(0.0, 0.0), radius=7.925):
        self.view = view
        self.geom_ref = object()
        self._centre = centre
        self._radius = radius

    def resolve(self):
        return (self._centre, self._radius)


def _view_with_span(span_mm, pos=(100.0, 100.0)):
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


def _circle_view(radius_mm, pos=(100.0, 100.0)):
    view = OrthographicView(part=_MockPart(), projection='front', pos=pos)
    data = HiddenLineData()
    data.bbox = (-radius_mm, -radius_mm, radius_mm, radius_mm)
    view._hidden_line_data = data
    return view


def _svg_texts(svg: str) -> list[str]:
    return re.findall(r'<text[^>]*>(.*?)</text>', svg, flags=re.DOTALL)


def _export_svg(drawing, tmp_path, name='sheet.svg') -> str:
    path = drawing.export(tmp_path / name, backend='svg')
    return path.read_text(encoding='utf-8')


def _decode_pdf_ops(pdf_path) -> str:
    """Decode the page content stream (ASCII85 + Flate) to operator text."""
    content = pdf_path.read_bytes()
    match = re.search(rb'/Contents\s+(\d+)\s+\d+\s+R', content)
    assert match, f'PDF {pdf_path} has no /Contents reference'
    obj_num = match.group(1).decode()
    obj_start = content.find(f'{obj_num} 0 obj'.encode())
    obj_end = content.find(b'endobj', obj_start)
    obj_body = content[obj_start:obj_end]
    stream_m = re.search(rb'stream\r?\n([\s\S]+?)endstream', obj_body)
    assert stream_m, 'Contents object has no stream'
    payload = stream_m.group(1).rstrip()
    if payload.endswith(b'~>'):
        payload = payload[:-2]
    return zlib.decompress(base64.a85decode(payload)).decode('latin1')


def _export_pdf_ops(drawing, tmp_path, name='sheet.pdf') -> str:
    path = drawing.export(tmp_path / name, backend='pdf')
    return _decode_pdf_ops(path)


def _export_dxf_text(drawing, tmp_path, name='sheet.dxf') -> str:
    path = drawing.export(tmp_path / name, backend='dxf')
    return path.read_text(encoding='utf-8', errors='replace')


def _assert_in_svg_pdf_dxf(drawing, tmp_path, stem, *needles):
    svg = _export_svg(drawing, tmp_path, f'{stem}.svg')
    pdf = _export_pdf_ops(drawing, tmp_path, f'{stem}.pdf')
    dxf = _export_dxf_text(drawing, tmp_path, f'{stem}.dxf')
    for needle in needles:
        assert needle in svg, f'{needle!r} missing from SVG'
        assert needle in pdf, f'{needle!r} missing from PDF'
        assert needle in dxf, f'{needle!r} missing from DXF'
    return svg, pdf, dxf


def _inch_sheet():
    return Sheet.B(sheet_format=SheetFormat(linear_unit='INCH'))


def _linear_on(drawing, span_mm, *, pos=(100.0, 80.0), **kw):
    view, face = _view_with_span(span_mm)
    drawing.view(view)
    drawing.annotate(LinearDimension(
        from_=view.endpoint(face, at='corner_0'),
        to_=view.endpoint(face, at='corner_1'),
        pos=pos,
        **kw,
    ))
    return drawing


def _diametral_on(drawing, **kw):
    view = _circle_view(BORE_MM / 2.0)
    drawing.view(view)
    drawing.annotate(DiametralDimension(
        circle=_StubViewCircle(view, radius=BORE_MM / 2.0),
        pos=(140.0, 140.0),
        **kw,
    ))
    return drawing


def _radial_on(drawing, **kw):
    view = _circle_view(BORE_MM)
    drawing.view(view)
    drawing.annotate(RadialDimension(
        circle=_StubViewCircle(view, radius=BORE_MM),
        pos=(140.0, 140.0),
        **kw,
    ))
    return drawing


def _hole_on(drawing, **kw):
    view = _circle_view(BORE_MM / 2.0)
    drawing.view(view)
    drawing.annotate(HoleCallout(
        circle=_StubViewCircle(view, radius=BORE_MM / 2.0),
        feature={
            'hole_kind': 'simple',
            'hole_diameter_si': BORE_MM / 1000.0,
            'hole_through': True,
        },
        pos=(140.0, 140.0),
        **kw,
    ))
    return drawing


def _dual_drawing():
    return Drawing(
        sheet=Sheet.B(),
        units=DUAL,
        metadata=DrawingMetadata(title='DimUnits', date=date(2026, 11, 27)),
    )


class TestFormatLength:

    def test_diametral_golden_string(self):
        assert format_length(
            BORE_MM, BilateralTol(BORE_TOL_MM), DUAL, prefix='⌀',
        ) == DIAMETRAL_GOLDEN

    def test_linear_golden_string(self):
        assert format_length(
            BORE_MM, BilateralTol(BORE_TOL_MM), DUAL,
        ) == LINEAR_GOLDEN

    def test_radial_prefix(self):
        assert format_length(
            BORE_MM, BilateralTol(BORE_TOL_MM), DUAL, prefix='R',
        ) == RADIAL_GOLDEN

    def test_below_style_is_two_lines(self):
        units = DimUnits(
            primary='inch', secondary='mm', secondary_style='below')
        assert format_length(
            BORE_MM, BilateralTol(BORE_TOL_MM), units,
        ) == BELOW_GOLDEN
        assert BELOW_GOLDEN.split('\n') == [
            INCH_ONLY_GOLDEN, '[15.850 ±0.013]']

    def test_inch_only_omits_the_millimetre_secondary(self):
        assert format_length(
            BORE_MM, BilateralTol(BORE_TOL_MM), DimUnits(primary='inch'),
        ) == INCH_ONLY_GOLDEN

    def test_default_mm_matches_main(self):
        assert format_length(
            BORE_MM, BilateralTol(BORE_TOL_MM), DimUnits(),
        ) == MM_DEFAULT_GOLDEN


class TestValueErrorTexts:

    def test_primary_must_be_mm_or_inch(self):
        with pytest.raises(
            ValueError,
            match=r"^DimUnits.primary must be 'mm' or 'inch', got 'cm'\.$",
        ):
            DimUnits(primary='cm')

    def test_secondary_must_be_mm_or_inch(self):
        with pytest.raises(
            ValueError,
            match=r"^DimUnits.secondary must be 'mm' or 'inch', got 'cm'\.$",
        ):
            DimUnits(secondary='cm')

    def test_secondary_style_must_be_brackets_or_below(self):
        with pytest.raises(
            ValueError,
            match=(
                r"^DimUnits.secondary_style must be 'brackets' or "
                r"'below', got 'beside'\.$"
            ),
        ):
            DimUnits(secondary_style='beside')


class TestDrawingEffectiveUnits:

    def test_none_on_mm_sheet_is_millimetres(self):
        drawing = Drawing(sheet=Sheet.B())
        assert drawing.units is None
        assert drawing.effective_units() == DimUnits()
        assert drawing.effective_units(drawing.sheet).primary == 'mm'

    def test_inch_sheet_without_drawing_units_converts(self):
        sheet = Sheet.B(sheet_format=SheetFormat(linear_unit='INCH'))
        drawing = Drawing(sheet=sheet)
        assert drawing.units is None
        assert drawing.effective_units().primary == 'inch'
        assert drawing.effective_units().secondary is None

    def test_in_and_inches_aliases(self):
        for raw in ('IN', 'INCH', 'INCHES'):
            sheet = Sheet.B(sheet_format=SheetFormat(linear_unit=raw))
            drawing = Drawing(sheet=sheet)
            assert drawing.effective_units().primary == 'inch', raw

    def test_drawing_units_win_over_inch_sheet(self):
        sheet = Sheet.B(sheet_format=SheetFormat(linear_unit='INCH'))
        drawing = Drawing(sheet=sheet, units=DimUnits())
        assert drawing.effective_units().primary == 'mm'

    def test_continuation_reads_the_owner(self):
        drawing = Drawing(sheet=Sheet.B(), units=DUAL)
        face = drawing.add_sheet()
        assert face.units is DUAL
        assert face.effective_units() == DUAL

    def test_exported_from_kenforma_drawing(self):
        import kenforma.drawing as drawing
        assert drawing.DimUnits is DimUnits
        assert 'DimUnits' in drawing.__all__


class TestSvgGoldens:

    def test_diametral_svg_text(self, tmp_path):
        drawing = _dual_drawing()
        view = _circle_view(BORE_MM / 2.0)
        drawing.view(view)
        drawing.annotate(DiametralDimension(
            circle=_StubViewCircle(view, radius=BORE_MM / 2.0),
            pos=(140.0, 140.0),
            tolerance=BilateralTol(BORE_TOL_MM),
        ))
        svg = _export_svg(drawing, tmp_path, 'diametral.svg')
        assert DIAMETRAL_GOLDEN in _svg_texts(svg)

    def test_linear_svg_text(self, tmp_path):
        view, face = _view_with_span(BORE_MM)
        drawing = _dual_drawing()
        drawing.view(view)
        drawing.annotate(LinearDimension(
            from_=view.endpoint(face, at='corner_0'),
            to_=view.endpoint(face, at='corner_1'),
            pos=(100.0, 80.0),
            tolerance=BilateralTol(BORE_TOL_MM),
        ))
        svg = _export_svg(drawing, tmp_path, 'linear.svg')
        assert LINEAR_GOLDEN in _svg_texts(svg)

    def test_radial_svg_text(self, tmp_path):
        drawing = _dual_drawing()
        view = _circle_view(BORE_MM)
        drawing.view(view)
        drawing.annotate(RadialDimension(
            circle=_StubViewCircle(view, radius=BORE_MM),
            pos=(140.0, 140.0),
            tolerance=BilateralTol(BORE_TOL_MM),
        ))
        svg = _export_svg(drawing, tmp_path, 'radial.svg')
        assert RADIAL_GOLDEN in _svg_texts(svg)

    def test_ordinate_svg_text(self, tmp_path):
        view, face = _view_with_span(BORE_MM)
        drawing = _dual_drawing()
        drawing.view(view)
        drawing.annotate(OrdinateDimension(
            origin=view.endpoint(face, at='corner_0'),
            feature=view.endpoint(face, at='corner_1'),
            axis='x',
            pos=(100.0, 120.0),
            tolerance=BilateralTol(BORE_TOL_MM),
        ))
        svg = _export_svg(drawing, tmp_path, 'ordinate.svg')
        assert ORDINATE_GOLDEN in _svg_texts(svg)

    def test_chain_svg_text(self, tmp_path):
        view, face = _view_with_span(BORE_MM)
        drawing = _dual_drawing()
        drawing.view(view)
        drawing.annotate(ChainDimension(
            from_=view.endpoint(face, at='corner_0'),
            to_=view.endpoint(face, at='corner_1'),
            pos=(100.0, 80.0),
            tolerance=BilateralTol(BORE_TOL_MM),
        ))
        svg = _export_svg(drawing, tmp_path, 'chain.svg')
        assert CHAIN_GOLDEN in _svg_texts(svg)

    def test_hole_callout_svg_text(self, tmp_path):
        drawing = _dual_drawing()
        view = _circle_view(BORE_MM / 2.0)
        drawing.view(view)
        drawing.annotate(HoleCallout(
            circle=_StubViewCircle(view, radius=BORE_MM / 2.0),
            feature={
                'hole_kind': 'simple',
                'hole_diameter_si': BORE_MM / 1000.0,
                'hole_through': True,
            },
            pos=(140.0, 140.0),
        ))
        svg = _export_svg(drawing, tmp_path, 'hole.svg')
        assert HOLE_GOLDEN in _svg_texts(svg)
        assert format_hole_callout(
            {
                'hole_kind': 'simple',
                'hole_diameter_si': BORE_MM / 1000.0,
                'hole_through': True,
            },
            dim_units=DUAL,
        ) == HOLE_GOLDEN

    def test_below_style_two_lines_in_svg(self, tmp_path):
        view, face = _view_with_span(BORE_MM)
        drawing = Drawing(
            sheet=Sheet.B(),
            units=DimUnits(
                primary='inch', secondary='mm', secondary_style='below'),
        )
        drawing.view(view)
        drawing.annotate(LinearDimension(
            from_=view.endpoint(face, at='corner_0'),
            to_=view.endpoint(face, at='corner_1'),
            pos=(100.0, 80.0),
            tolerance=BilateralTol(BORE_TOL_MM),
        ))
        svg = _export_svg(drawing, tmp_path, 'below.svg')
        texts = _svg_texts(svg)
        assert BELOW_GOLDEN in texts
        assert INCH_ONLY_GOLDEN in BELOW_GOLDEN
        assert '[15.850 ±0.013]' in BELOW_GOLDEN

    def test_inch_sheet_without_drawing_units(self, tmp_path):
        view, face = _view_with_span(BORE_MM)
        drawing = Drawing(
            sheet=Sheet.B(sheet_format=SheetFormat(linear_unit='INCH')),
        )
        drawing.view(view)
        drawing.annotate(LinearDimension(
            from_=view.endpoint(face, at='corner_0'),
            to_=view.endpoint(face, at='corner_1'),
            pos=(100.0, 80.0),
            tolerance=BilateralTol(BORE_TOL_MM),
        ))
        svg = _export_svg(drawing, tmp_path, 'inch.svg')
        texts = _svg_texts(svg)
        assert INCH_ONLY_GOLDEN in texts
        assert MM_DEFAULT_GOLDEN not in ''.join(texts)
        assert '15.850' not in ''.join(texts)

    def test_default_mm_sheet_matches_main_text(self, tmp_path):
        view, face = _view_with_span(BORE_MM)
        drawing = Drawing(sheet=Sheet.B())
        drawing.view(view)
        drawing.annotate(LinearDimension(
            from_=view.endpoint(face, at='corner_0'),
            to_=view.endpoint(face, at='corner_1'),
            pos=(100.0, 80.0),
            tolerance=BilateralTol(BORE_TOL_MM),
        ))
        svg = _export_svg(drawing, tmp_path, 'mm.svg')
        assert MM_DEFAULT_GOLDEN in _svg_texts(svg)
        assert '.6240' not in svg

    def test_default_mm_svg_is_byte_identical_to_explicit_dimunits_mm(
            self, tmp_path):
        """``DimUnits()`` is the millimetre default; the SVG must not drift."""
        def _sheet(units):
            view, face = _view_with_span(60.0, pos=(80.0, 80.0))
            drawing = Drawing(
                sheet=Sheet.B(),
                units=units,
                metadata=DrawingMetadata(
                    title='mm-default', date=date(2026, 1, 1),
                    author='test', customer='test'),
            )
            drawing.view(view)
            drawing.annotate(LinearDimension(
                from_=view.endpoint(face, at='corner_0'),
                to_=view.endpoint(face, at='corner_1'),
                pos=(80.0, 60.0),
                tolerance=BilateralTol(0.130),
            ))
            return drawing

        a = _export_svg(_sheet(None), tmp_path, 'a.svg')
        b = _export_svg(_sheet(DimUnits()), tmp_path, 'b.svg')
        assert a == b
        assert '60.000 ±0.130' in a


class TestPerDimensionOverride:

    def test_explicit_mm_on_an_inch_drawing_prints_millimetres(self, tmp_path):
        view, face = _view_with_span(BORE_MM)
        drawing = Drawing(sheet=Sheet.B(), units=DUAL)
        drawing.view(view)
        drawing.annotate(LinearDimension(
            from_=view.endpoint(face, at='corner_0'),
            to_=view.endpoint(face, at='corner_1'),
            pos=(100.0, 80.0),
            tolerance=BilateralTol(BORE_TOL_MM),
            units='mm',
        ))
        svg = _export_svg(drawing, tmp_path, 'override.svg')
        texts = ''.join(_svg_texts(svg))
        assert MM_DEFAULT_GOLDEN in texts
        assert '.6240' not in texts

    def test_explicit_hole_callout_units_win_for_the_primary(self):
        drawing = Drawing(sheet=Sheet.B(), units=DUAL)
        text = HoleCallout(
            circle=_StubViewCircle(_circle_view(BORE_MM / 2.0)),
            feature={
                'hole_kind': 'simple',
                'hole_diameter_si': BORE_MM / 1000.0,
                'hole_through': True,
            },
            units='mm',
        ).callout_text(drawing=drawing)
        # Explicit mm keeps the hole-callout millimetre default (1
        # decimal, trailing zeros dropped): 15.85 → 15.8.
        assert text == '⌀15.8 THRU'
        assert '.6240' not in text


PLUSMINUS_INCH_GOLDEN = '.6240 +.0039 / -.0019'
PLUSMINUS_LIMIT_INCH_GOLDEN = '.6279-.6221'
INWARD_02_GOLDEN = '.6240 ±.0007'
INWARD_005_GOLDEN = '.6240 ±.0001'
INWARD_DUAL_GOLDEN = '.6240 ±.0007 [15.850 ±0.020]'
INWARD_COLLAPSE_GOLDEN = '.62402 ±.00003'
MM_ONLY_LINEAR = MM_DEFAULT_GOLDEN
INCH_ONLY_LINEAR = INCH_ONLY_GOLDEN
MM_ONLY_DIAMETRAL = '⌀15.850 ±0.013'
INCH_ONLY_DIAMETRAL = '⌀.6240 ±.0005'
MM_ONLY_RADIAL = 'R15.850 ±0.013'
INCH_ONLY_RADIAL = 'R.6240 ±.0005'
MM_ONLY_HOLE = '⌀15.8 THRU'
INCH_ONLY_HOLE = '⌀.6240 THRU'


class TestPlusMinusConversion:
    """HIGH-1: part-declared PlusMinus bands convert on inch sheets."""

    def test_plusminus_suffix_converts_to_inch(self):
        band = PlusMinus(0.1, 0.05)
        assert format_length(
            BORE_MM, band, INCH_ONLY,
        ) == PLUSMINUS_INCH_GOLDEN
        assert '+.1000' not in format_length(BORE_MM, band, INCH_ONLY)

    def test_plusminus_limit_form_converts_to_inch(self):
        band = PlusMinus(0.1, 0.05)
        assert format_limit_band(
            BORE_MM, band, INCH_ONLY,
        ) == PLUSMINUS_LIMIT_INCH_GOLDEN

    def test_unknown_tolerance_on_inch_raises(self):
        class _Weird:
            def render_suffix(self, value, precision=3):
                return '±0.100'

        with pytest.raises(
            TypeError,
            match=r'Cannot convert _Weird tolerance to inch',
        ):
            format_length(BORE_MM, _Weird(), INCH_ONLY)

    def test_plusminus_svg_pdf_dxf(self, tmp_path):
        drawing = _linear_on(
            Drawing(sheet=_inch_sheet()),
            BORE_MM,
            tolerance=PlusMinus(0.1, 0.05),
        )
        svg, pdf, dxf = _assert_in_svg_pdf_dxf(
            drawing, tmp_path, 'plusminus',
            PLUSMINUS_INCH_GOLDEN,
        )
        assert '+.1000' not in svg
        assert '+.1000' not in pdf
        assert '+.1000' not in dxf

    def test_plusminus_limit_form_svg_pdf_dxf(self, tmp_path, monkeypatch):
        monkeypatch.setattr(
            'kenforma.geometry.dimension.declared_limit_for',
            lambda annotation, drawing: True,
        )
        drawing = _linear_on(
            Drawing(sheet=_inch_sheet()),
            BORE_MM,
            tolerance=PlusMinus(0.1, 0.05),
        )
        svg, pdf, dxf = _assert_in_svg_pdf_dxf(
            drawing, tmp_path, 'plusminus-limit',
            PLUSMINUS_LIMIT_INCH_GOLDEN,
        )
        assert '+.1000' not in svg + pdf + dxf
        assert PLUSMINUS_INCH_GOLDEN not in svg


class TestTitleBlockUnits:
    """UX HIGH: DIMENSIONS ARE IN … follows effective_units()."""

    def test_dual_inch_primary_on_mm_sheet_svg_pdf_dxf(self, tmp_path):
        drawing = Drawing(sheet=Sheet.B(), units=DUAL)
        svg, pdf, dxf = _assert_in_svg_pdf_dxf(
            drawing, tmp_path, 'title-dual',
            'DIMENSIONS ARE IN INCH',
            'UNLESS OTHERWISE SPECIFIED',
        )
        blob = svg + pdf + dxf
        assert 'DIMENSIONS ARE IN MM' not in blob
        assert METRIC_GENERAL_TOLERANCE not in blob

    def test_inch_primary_on_mm_sheet_svg_pdf_dxf(self, tmp_path):
        drawing = Drawing(sheet=Sheet.B(), units=INCH_ONLY)
        svg, pdf, dxf = _assert_in_svg_pdf_dxf(
            drawing, tmp_path, 'title-inch',
            'DIMENSIONS ARE IN INCH',
            'UNLESS OTHERWISE SPECIFIED',
        )
        blob = svg + pdf + dxf
        assert 'DIMENSIONS ARE IN MM' not in blob
        assert METRIC_GENERAL_TOLERANCE not in blob

    def test_mm_dimunits_on_inch_sheet_svg_pdf_dxf(self, tmp_path):
        drawing = Drawing(sheet=_inch_sheet(), units=DimUnits())
        svg, pdf, dxf = _assert_in_svg_pdf_dxf(
            drawing, tmp_path, 'title-mm-on-inch',
            'DIMENSIONS ARE IN MM',
            METRIC_GENERAL_TOLERANCE,
        )
        blob = svg + pdf + dxf
        assert 'DIMENSIONS ARE IN INCH' not in blob
        assert 'UNLESS OTHERWISE SPECIFIED' not in blob


class TestInwardToleranceRounding:
    """Q3: converted tolerance limits round inward (ASTM SI 10)."""

    def test_point_zero_two_mm_prints_seven_thou(self):
        assert format_length(
            BORE_MM, BilateralTol(0.02), INCH_ONLY,
        ) == INWARD_02_GOLDEN

    def test_default_point_zero_zero_five_mm_prints_one_thou(self):
        assert format_length(
            BORE_MM, BilateralTol(0.005), INCH_ONLY,
        ) == INWARD_005_GOLDEN

    def test_dual_bracket_inward_primary(self):
        assert format_length(
            BORE_MM, BilateralTol(0.02), DUAL,
        ) == INWARD_DUAL_GOLDEN

    def test_collapse_to_zero_gains_a_place(self):
        text = format_length(
            BORE_MM, BilateralTol(0.001), INCH_ONLY,
        )
        assert text == INWARD_COLLAPSE_GOLDEN
        assert text.endswith('±.00003')
        assert not text.endswith('±.0000')
        assert '±0' not in text

    def test_bore_golden_stays_under_inward_rounding(self):
        # 0.013 mm = 0.000512 in → .0005 at 4 places, inward or nearest.
        assert format_length(
            BORE_MM, BilateralTol(BORE_TOL_MM), DUAL, prefix='⌀',
        ) == DIAMETRAL_GOLDEN


class TestExplicitUnitsMeansThatUnitAlone:
    """Q2: per-dimension units= prints that unit only, no secondary."""

    @pytest.mark.parametrize(
        'drawing_units, override, linear, diametral, radial, hole',
        [
            (DUAL, 'mm', MM_ONLY_LINEAR, MM_ONLY_DIAMETRAL,
             MM_ONLY_RADIAL, MM_ONLY_HOLE),
            (MM_DUAL, 'mm', MM_ONLY_LINEAR, MM_ONLY_DIAMETRAL,
             MM_ONLY_RADIAL, MM_ONLY_HOLE),
            (DUAL, 'inch', INCH_ONLY_LINEAR, INCH_ONLY_DIAMETRAL,
             INCH_ONLY_RADIAL, INCH_ONLY_HOLE),
        ],
        ids=(
            'inch[mm]+units=mm',
            'mm[inch]+units=mm',
            'inch[mm]+units=inch',
        ),
    )
    def test_three_combinations_all_kinds(
            self, drawing_units, override, linear, diametral, radial, hole,
            tmp_path):
        drawing = Drawing(sheet=Sheet.B(), units=drawing_units)
        assert format_length(
            BORE_MM, BilateralTol(BORE_TOL_MM),
            _units_for(drawing, override),
        ) == linear
        assert format_length(
            BORE_MM, BilateralTol(BORE_TOL_MM),
            _units_for(drawing, override), prefix='⌀',
        ) == diametral
        assert format_length(
            BORE_MM, BilateralTol(BORE_TOL_MM),
            _units_for(drawing, override), prefix='R',
        ) == radial
        hole_text = HoleCallout(
            circle=_StubViewCircle(_circle_view(BORE_MM / 2.0)),
            feature={
                'hole_kind': 'simple',
                'hole_diameter_si': BORE_MM / 1000.0,
                'hole_through': True,
            },
            units=override,
        ).callout_text(drawing=drawing)
        assert hole_text == hole
        assert '[' not in linear
        assert '[' not in diametral
        assert '[' not in radial
        assert '[' not in hole_text

        linear_sheet = _linear_on(
            Drawing(sheet=Sheet.B(), units=drawing_units),
            BORE_MM,
            tolerance=BilateralTol(BORE_TOL_MM),
            units=override,
        )
        diametral_sheet = _diametral_on(
            Drawing(sheet=Sheet.B(), units=drawing_units),
            tolerance=BilateralTol(BORE_TOL_MM),
            units=override,
        )
        radial_sheet = _radial_on(
            Drawing(sheet=Sheet.B(), units=drawing_units),
            tolerance=BilateralTol(BORE_TOL_MM),
            units=override,
        )
        hole_sheet = _hole_on(
            Drawing(sheet=Sheet.B(), units=drawing_units),
            units=override,
        )
        for kind, sheet, golden in (
            ('linear', linear_sheet, linear),
            ('diametral', diametral_sheet, diametral),
            ('radial', radial_sheet, radial),
            ('hole', hole_sheet, hole),
        ):
            svg = _export_svg(sheet, tmp_path, f'q2-{kind}.svg')
            texts = ''.join(_svg_texts(svg))
            assert golden in texts, kind
            if override == 'mm':
                assert '.6240' not in texts, kind
            else:
                assert '15.850' not in texts, kind
                assert '15.8 THRU' not in texts, kind


class TestAutodimFollowsDrawing:
    """Q1: autodim omits units=; a callout on an inch drawing prints inch."""

    def test_regenerated_callout_on_inch_drawing_prints_inch(self, tmp_path):
        from types import SimpleNamespace

        from kenforma.drawing.autodim._hole_callout import hole_callout_plan

        drawing = Drawing(sheet=_inch_sheet(), units=INCH_ONLY)
        drawing.views = [SimpleNamespace(projection='top')]
        drawing.annotations = []
        dia_m = BORE_MM / 1000.0
        feature = SimpleNamespace(
            name='a',
            params={
                'hole_kind': 'simple',
                'hole_role': 'bore',
                'hole_through': True,
                'hole_diameter_si': dia_m,
            },
        )
        part = SimpleNamespace(_features=[feature], units=None)
        plan = hole_callout_plan(part, drawing, drawing_var='d')
        assert plan.intents
        assert 'units=' not in plan.intents[0].suggested_code
        text = HoleCallout(
            circle=_StubViewCircle(_circle_view(BORE_MM / 2.0)),
            feature=feature.params,
        ).callout_text(drawing=drawing)
        assert text == INCH_ONLY_HOLE
        sheet = _hole_on(Drawing(sheet=_inch_sheet(), units=INCH_ONLY))
        svg, pdf, dxf = _assert_in_svg_pdf_dxf(
            sheet, tmp_path, 'autodim-inch',
            '.6240',
        )
        blob = svg + pdf + dxf
        assert '15.85' not in blob
        assert '15.8 THRU' not in blob


class TestDefaultMmByteIdentical:
    """Default millimetre output must not drift from the mm path on main."""

    def test_default_mm_pdf_text_matches_explicit_dimunits(self, tmp_path):
        def _sheet(units):
            return _linear_on(
                Drawing(
                    sheet=Sheet.B(),
                    units=units,
                    metadata=DrawingMetadata(
                        title='mm-default', date=date(2026, 1, 1),
                        author='test', customer='test'),
                ),
                60.0,
                pos=(80.0, 60.0),
                tolerance=BilateralTol(0.130),
            )

        a = _export_pdf_ops(_sheet(None), tmp_path, 'a.pdf')
        b = _export_pdf_ops(_sheet(DimUnits()), tmp_path, 'b.pdf')
        assert a == b
        assert '60.000' in a
        assert '0.130' in a
        assert 'DIMENSIONS ARE IN MM' in a

    def test_default_mm_dxf_matches_explicit_dimunits_apart_from_clocks(
            self, tmp_path):
        def _sheet(units):
            return _linear_on(
                Drawing(
                    sheet=Sheet.B(),
                    units=units,
                    metadata=DrawingMetadata(
                        title='mm-default', date=date(2026, 1, 1),
                        author='test', customer='test'),
                ),
                60.0,
                pos=(80.0, 60.0),
                tolerance=BilateralTol(0.130),
            )

        a = _strip_dxf_clocks(_export_dxf_text(
            _sheet(None), tmp_path, 'a.dxf'))
        b = _strip_dxf_clocks(_export_dxf_text(
            _sheet(DimUnits()), tmp_path, 'b.dxf'))
        assert a == b
        assert '60.000' in a
        assert 'DIMENSIONS ARE IN MM' in a


def _units_for(drawing, override):
    from kenforma.drawing.annotation.units import dim_units_for

    return dim_units_for(drawing, SimpleUnits(override))


@dataclass
class SimpleUnits:
    units: str


def _strip_dxf_clocks(text: str) -> str:
    text = re.sub(
        r'\d{4}-\d{2}-\d{2}T[\d:.+-]+',
        '1970-01-01T00:00:00+00:00',
        text,
    )
    lines = text.splitlines(keepends=True)
    out = []
    expect_value = False
    saw_code = False
    for line in lines:
        token = line.strip()
        if token in ('$TDCREATE', '$TDUPDATE'):
            expect_value = True
            saw_code = False
            out.append(line)
            continue
        if expect_value and not saw_code and token == '40':
            saw_code = True
            out.append(line)
            continue
        if expect_value and saw_code:
            ending = line[len(line.rstrip('\r\n')):]
            out.append('0' + ending)
            expect_value = False
            saw_code = False
            continue
        out.append(line)
    return ''.join(out)
