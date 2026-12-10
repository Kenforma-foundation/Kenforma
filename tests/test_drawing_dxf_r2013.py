"""
tests/test_drawing_dxf_r2013.py
==============================
U12 checks 1–8, 10–12: R2013 ASCII DXF.

``backend='dxf2013'`` writes ``$ACADVER`` ``AC1027``. ``ezdxf.readfile``
opens it and ``doc.audit()`` reports ``has_errors`` false.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import pytest

pytest.importorskip('ezdxf', reason='ezdxf required for the R2013 backend')

from kenforma.drawing import (  # noqa: E402
    Drawing,
    DrawingMetadata,
    LinearDimension,
    Sheet,
    OrthographicView,
    HiddenLineData,
)
from kenforma.drawing.annotation.angular import AngularDimension  # noqa: E402
from kenforma.drawing.annotation.balloon import Balloon  # noqa: E402
from kenforma.drawing.annotation.centerline import (  # noqa: E402
    Centerline,
    centre_mark_segments,
)
from kenforma.drawing.annotation.datum_symbol import DatumFeatureSymbol  # noqa: E402
from kenforma.drawing.annotation.gdt import (  # noqa: E402
    Characteristic,
    FeatureControlFrame,
    ToleranceZone,
)
from kenforma.drawing.annotation.hole_callout import HoleCallout  # noqa: E402
from kenforma.drawing.annotation.ordinate import (  # noqa: E402
    BaselineDimension,
    OrdinateDimension,
)
from kenforma.drawing.annotation.tolerance import BilateralTol  # noqa: E402
from kenforma.drawing.backend._styles import (  # noqa: E402
    DIM_ARROWHEAD_LENGTH,
    DIM_EXTENSION_GAP,
    DIM_EXTENSION_OVERSHOOT,
    dim_text_height_for,
    r2013_lineweight_thin,
    r2013_lineweight_visible,
)
from kenforma.drawing.layout.lead_rulings import CENTRELINE_RULES  # noqa: E402
from kenforma.drawing.layout.sheet_format import SheetFormat  # noqa: E402


DRAWINGS = Path(__file__).resolve().parent.parent / 'drawings'

_REQUIRED_LAYERS = (
    'VISIBLE', 'HIDDEN', 'CENTER', 'PHANTOM', 'CUTTING-PLANE',
    'DIMENSIONS', 'HATCH', 'TEXT', 'TITLEBLOCK',
)


@dataclass(frozen=True)
class _Face:
    identifier: str = 'edge'


class _Part:
    name = 'r2013'


def _view(length=10.0, *, scale='1:2', pos=(80.0, 80.0), hidden=True):
    view = OrthographicView(part=_Part(), projection='top', pos=pos, scale=scale)
    face = _Face()
    data = HiddenLineData()
    data.face_to_polylines[face] = [[(0.0, 0.0), (length, 0.0)]]
    data.visible_sharp.append([(0.0, 0.0), (length, 0.0)])
    if hidden:
        data.hidden_sharp.append([(0.0, 2.0), (length, 2.0)])
    data.recompute_bbox()
    view._hidden_line_data = data
    return view, face


def _l_view(length=10.0, *, scale='1:1', pos=(80.0, 80.0)):
    view = OrthographicView(part=_Part(), projection='top', pos=pos, scale=scale)
    face = _Face()
    data = HiddenLineData()
    data.face_to_polylines[face] = [
        [(0.0, 0.0), (length, 0.0), (length, length)],
    ]
    data.visible_sharp.append(
        [(0.0, 0.0), (length, 0.0), (length, length)])
    data.recompute_bbox()
    view._hidden_line_data = data
    return view, face


def _dxf_text(text: str) -> str:
    from kenforma.drawing.annotation._dxf_helpers import dxf2013_text_encode

    return dxf2013_text_encode(text)


def _encoded_override(dim) -> str:
    return str(dim.dxf.text)


def _drawing(view, *, sheet=None, annotations=()):
    drawing = Drawing(
        sheet=sheet or Sheet.B(scale='1:1'),
        metadata=DrawingMetadata(
            title='R2013', drawing_number='U12', author='tests'),
    )
    drawing.views.append(view)
    drawing.annotations.extend(annotations)
    return drawing


def _export(drawing, tmp_path, name='sheet.dxf'):
    out = tmp_path / name
    drawing.export(out, backend='dxf2013')
    return out


def _read(path):
    import ezdxf
    return ezdxf.readfile(str(path))


def _audit(doc):
    auditor = doc.audit()
    return auditor


def _dims(doc):
    return [e for e in doc.modelspace() if e.dxftype() == 'DIMENSION']


def _defpoint_distance(dim) -> float:
    a = dim.dxf.defpoint2
    b = dim.dxf.defpoint3
    return ((a.x - b.x) ** 2 + (a.y - b.y) ** 2) ** 0.5


def _override(dim):
    return dim.override()


def _dim_get(dim, name, default=None):
    value = _override(dim).get(name)
    return default if value is None else value


def _measurement(dim) -> float:
    raw = abs(float(dim.get_measurement()))
    lfac = float(_dim_get(dim, 'dimlfac', 1.0))
    return raw * lfac


def _linetype_elements(doc, name):
    tags = doc.linetypes.get(name).pattern_tags
    raw = []
    for tag in tags.tags:
        if tag.code == 49:
            raw.append(float(tag.value))
    if raw:
        return tuple(raw)
    pattern = tags.iso_pattern()
    return tuple(float(v) for v in pattern)


def _entity_text(entity) -> str:
    if entity.dxftype() == 'TEXT':
        return str(entity.dxf.text)
    if entity.dxftype() == 'MTEXT':
        return str(entity.text)
    if entity.dxftype() == 'DIMENSION':
        return str(entity.dxf.text)
    return ''


def _dimension_block_texts(doc):
    texts = []
    for block in doc.blocks:
        name = str(getattr(block, 'name', '') or '')
        if not name.startswith('*D'):
            continue
        for entity in block:
            if entity.dxftype() in ('TEXT', 'MTEXT'):
                texts.append(_entity_text(entity))
    return texts


def _text_strings(doc):
    texts = []
    for entity in doc.modelspace().query('TEXT MTEXT DIMENSION'):
        texts.append(_entity_text(entity))
    texts.extend(_dimension_block_texts(doc))
    return texts


def _assert_text_is_ascii(doc):
    for text in _text_strings(doc):
        assert text.isascii(), text
        assert '\\U+' not in text, text
        assert '\u00d7' not in text, text
        assert '\u2332' not in text, text


class TestR12Pins:
    def test_r12_sha256_source_carries_the_occ_pins(self):
        text = (Path(__file__).resolve().parent
                / 'test_drawing_dxf_r12_bytes.py').read_text(encoding='utf-8')
        compact = ''.join(ch for ch in text if ch.isalnum())
        assert (
            'fdb72417d0dad5c206baac7650191bed'
            '1620cacf3fe68d84bfa1a61f89cb6cbc'
        ) in compact
        assert (
            'b1a875987da79d7ec4c053975b00e13e'
            'eb59eea593265de38cc5e2d26cb4de16'
        ) in compact


class TestExportWritesR2013:
    def test_acadver_is_ac1027(self, tmp_path):
        view, face = _view()
        dim = LinearDimension(
            from_=view.endpoint(face, at='corner_0'),
            to_=view.endpoint(face, at='corner_1'),
            pos=(80.0, 90.0),
        )
        path = _export(_drawing(view, annotations=[dim]), tmp_path)
        doc = _read(path)
        assert doc.header['$ACADVER'] == 'AC1027'

    def test_readfile_then_audit_is_clean(self, tmp_path):
        view, face = _view()
        dim = LinearDimension(
            from_=view.endpoint(face, at='corner_0'),
            to_=view.endpoint(face, at='corner_1'),
            pos=(80.0, 90.0),
        )
        path = _export(_drawing(view, annotations=[dim]), tmp_path)
        doc = _read(path)
        auditor = _audit(doc)
        assert auditor.has_errors is False

    def test_two_sheets_write_sh1_and_sh2(self, tmp_path):
        first_view, _face = _view()
        drawing = _drawing(first_view)
        drawing.add_sheet(Sheet.B(scale='1:1'))
        drawing.export(tmp_path / 'name.dxf', backend='dxf2013')
        assert (tmp_path / 'name-sh1.dxf').is_file()
        assert (tmp_path / 'name-sh2.dxf').is_file()


class TestAngularAndOrdinateDimensions:
    def test_angular_dimension_entity(self, tmp_path):
        import ezdxf
        from kenforma.drawing.annotation._dxf2013_helpers import _svg_text
        from kenforma.drawing.backend import get_backend

        major, minor, *_rest = (int(part) for part in
                                ezdxf.__version__.split('.')[:2])
        assert major == 1 and minor >= 1

        view, face = _l_view()
        vertex = view.endpoint(face, at='corner_1')
        from_ = view.endpoint(face, at='corner_0')
        to_ = view.endpoint(face, at='corner_2')
        vx, vy = view.to_sheet(vertex.resolve())
        dim = AngularDimension(
            vertex=vertex, from_=from_, to_=to_,
            pos=(vx - 8.0, vy + 8.0), precision=1,
        )
        drawing = _drawing(view, annotations=[dim])
        expected = _svg_text(dim, get_backend('svg'), drawing)
        doc = _read(_export(drawing, tmp_path, 'angular.dxf'))
        entity = _dims(doc)[0]
        assert (int(entity.dxf.dimtype) & 7) == 5
        assert entity.dxf.hasattr('defpoint')
        assert entity.dxf.hasattr('defpoint2')
        assert entity.dxf.hasattr('defpoint3')
        assert _encoded_override(entity) in (expected, _dxf_text(expected))
        assert expected
        assert _audit(doc).has_errors is False

    def test_ordinate_dimension_entity(self, tmp_path):
        import ezdxf
        from kenforma.drawing.annotation._dxf2013_helpers import _svg_text
        from kenforma.drawing.backend import get_backend

        major, minor, *_rest = (int(part) for part in
                                ezdxf.__version__.split('.')[:2])
        assert major == 1 and minor >= 1

        view, face = _view(10.0, scale='1:1', hidden=False)
        dim = OrdinateDimension(
            origin=view.endpoint(face, at='corner_0'),
            feature=view.endpoint(face, at='corner_1'),
            axis='x',
        )
        drawing = _drawing(view, annotations=[dim])
        expected = _svg_text(dim, get_backend('svg'), drawing)
        doc = _read(_export(drawing, tmp_path, 'ordinate.dxf'))
        entity = _dims(doc)[0]
        assert (int(entity.dxf.dimtype) & 7) == 6
        assert int(entity.dxf.dimtype) & 64
        assert entity.dxf.hasattr('defpoint')
        assert entity.dxf.hasattr('defpoint2')
        assert entity.dxf.hasattr('defpoint3')
        assert _encoded_override(entity) in (expected, _dxf_text(expected))
        assert expected
        assert _audit(doc).has_errors is False


class TestBaselinePlacement:
    def test_baseline_uses_laid_out_dim_a(self, tmp_path, monkeypatch):
        from kenforma.drawing.annotation.dimension import _view_point_to_sheet
        from kenforma.drawing.annotation.ordinate import (
            compute_baseline_geometry,
        )
        from kenforma.drawing.backend import _styles

        monkeypatch.setattr(_styles, 'BASELINE_LEVEL_STEP_MM', 7.0)
        view, face = _view(10.0, scale='1:1', hidden=False)
        dim = BaselineDimension(
            origin=view.endpoint(face, at='corner_0'),
            feature=view.endpoint(face, at='corner_1'),
            axis='x',
            level=2,
            base_offset=15.0,
        )
        geom = compute_baseline_geometry(
            origin=_view_point_to_sheet(dim.origin),
            feature=_view_point_to_sheet(dim.feature),
            axis=dim.axis,
            level=dim.level,
            base_offset=dim.base_offset,
            measured=abs(dim._model_distance()),
        )
        assert geom.offset == pytest.approx(29.0, abs=1e-9)
        doc = _read(_export(_drawing(view, annotations=[dim]), tmp_path,
                            'baseline.dxf'))
        entity = _dims(doc)[0]
        line_y = float(entity.dxf.defpoint.y)
        assert line_y == pytest.approx(geom.dim_a[1], abs=1e-4)


class TestHatchPatternScale:
    def test_group_41_equals_sheet_mm_spacing(self, tmp_path):
        from kenforma.drawing.backend.dxf_r2013 import DXFR2013Backend
        from kenforma.drawing.view._hatching import DEFAULT_HATCH_SPACING_MM

        view, _face = _view()
        drawing = _drawing(view)
        out = tmp_path / 'hatch.dxf'
        backend = DXFR2013Backend()
        backend.begin_drawing(drawing, out)

        class _HatchView:
            hatch_spacing_mm = DEFAULT_HATCH_SPACING_MM
            hatch_angle_deg = 0.0

            def cut_face_regions_2d(self):
                return [([(0.0, 0.0), (10.0, 0.0), (10.0, 10.0), (0.0, 10.0)],
                         [[(3.0, 3.0), (7.0, 3.0), (7.0, 7.0), (3.0, 7.0)]])]

        backend._render_section_hatching(_HatchView(), 1.0, lambda p: p)
        backend.finalize(out)
        doc = _read(out)
        hatches = [e for e in doc.modelspace() if e.dxftype() == 'HATCH']
        assert hatches
        hatch = hatches[0]
        attr = hatch.dxf.dxfattribs.get('pattern_scale')
        assert attr is not None
        assert attr.code == 41
        assert hatch.dxf.pattern_scale == pytest.approx(
            DEFAULT_HATCH_SPACING_MM, abs=1e-9)
        assert hatch.dxf.pattern_angle == pytest.approx(0.0, abs=1e-9)
        assert hatch.dxf.pattern_type == 0


class TestRadiusGuard:
    def test_nonpositive_circle_and_arc_are_skipped(self, tmp_path):
        view, _face = _view(hidden=False)

        class _Curve:
            def __init__(self, kind, radius):
                self.kind = kind
                self.center = (1.0, 1.0)
                self.radius = radius
                self.start_angle = 0.0
                self.end_angle = 90.0

        class _Poly(list):
            def __init__(self, curve):
                super().__init__([(0.0, 0.0), (1.0, 0.0)])
                self.curve = curve

        view._hidden_line_data.visible_sharp.append(
            _Poly(_Curve('circle', 0.0)))
        view._hidden_line_data.visible_sharp.append(
            _Poly(_Curve('arc', -1.0)))
        doc = _read(_export(_drawing(view), tmp_path, 'radius.dxf'))
        circles = [e for e in doc.modelspace() if e.dxftype() == 'CIRCLE']
        arcs = [e for e in doc.modelspace() if e.dxftype() == 'ARC']
        assert all(float(e.dxf.radius) > 0 for e in circles)
        assert all(float(e.dxf.radius) > 0 for e in arcs)


class TestLayers:
    def test_layer_table_and_entity_linetypes(self, tmp_path):
        view, face = _view()
        dim = LinearDimension(
            from_=view.endpoint(face, at='corner_0'),
            to_=view.endpoint(face, at='corner_1'),
            pos=(80.0, 90.0),
        )
        path = _export(_drawing(view, annotations=[dim]), tmp_path)
        doc = _read(path)
        for name in _REQUIRED_LAYERS:
            assert name in doc.layers, name
        hidden = [
            e for e in doc.modelspace()
            if e.dxf.hasattr('layer') and e.dxf.layer == 'HIDDEN'
        ]
        assert hidden, 'a hidden projected edge is on HIDDEN'
        for entity in doc.modelspace():
            if not entity.dxf.hasattr('linetype'):
                continue
            linetype = entity.dxf.linetype
            if linetype in ('BYLAYER', 'BYBLOCK'):
                continue
            assert linetype in doc.linetypes, linetype

    def test_leader_and_frame_annotations_use_dimensions(self, tmp_path,
                                                        monkeypatch):
        from kenforma.drawing.annotation._dxf_helpers import dxf_draw_text
        from kenforma.drawing.backend.dxf_r2013 import layer_for_annotation

        view, face = _view(hidden=False)

        class _Anchor:
            pos = (90.0, 90.0)

            def uses_default_tolerance(self) -> bool:
                return False

        class _Circle:
            def __init__(self):
                self.view = view
                self.geom_ref = face

            def resolve(self):
                return ((0.0, 0.0), 5.0)

        class _Note:
            def uses_default_tolerance(self) -> bool:
                return False

            def render_dxf(self, backend, _drawing):
                dxf_draw_text(backend, 20.0, 20.0, 'NOTE', size=2.5)

        callout = HoleCallout(
            circle=_Circle(), feature={'hole_kind': 'simple'},
            pos=(110.0, 90.0))
        frame = FeatureControlFrame(
            characteristic=Characteristic.FLATNESS,
            zone=ToleranceZone(0.05),
            applies_to=_Anchor(),
            pos=(120.0, 90.0),
        )
        datum = DatumFeatureSymbol(
            datum='A', applies_to=_Anchor(), pos=(90.0, 110.0))
        balloon = Balloon(item=3, applies_to=_Anchor(), pos=(100.0, 120.0))
        mark = Centerline(
            view=view, origin_mm=(0.0, 0.0, 0.0),
            direction=(0.0, 0.0, 1.0), kind='mark', radius_mm=5.0)
        axis = Centerline(
            view=view, origin_mm=(0.0, 0.0, 0.0),
            direction=(1.0, 0.0, 0.0), kind='line')
        note = _Note()

        assert layer_for_annotation(callout) == 'DIMENSIONS'
        assert layer_for_annotation(frame) == 'DIMENSIONS'
        assert layer_for_annotation(datum) == 'DIMENSIONS'
        assert layer_for_annotation(balloon) == 'DIMENSIONS'
        assert layer_for_annotation(mark) == 'DIMENSIONS'
        assert layer_for_annotation(axis) == 'CENTER'
        assert layer_for_annotation(note) == 'TEXT'

        def _stamp(self, backend, _drawing):
            backend.modelspace.add_line(
                (1.0, 1.0), (2.0, 2.0),
                dxfattribs={'layer': backend.dxf_layer})

        def _segs(self, drawing=None, backend=None):
            return [((70.0, 80.0), (90.0, 80.0))]

        monkeypatch.setattr(HoleCallout, 'render_dxf', _stamp)
        monkeypatch.setattr(FeatureControlFrame, 'render_dxf', _stamp)
        monkeypatch.setattr(DatumFeatureSymbol, 'render_dxf', _stamp)
        monkeypatch.setattr(Balloon, 'render_dxf', _stamp)
        monkeypatch.setattr(Centerline, 'segments', _segs)

        drawing = _drawing(view, annotations=[
            callout, frame, datum, balloon, mark, axis, note])
        doc = _read(_export(drawing, tmp_path, 'layers-map.dxf'))
        layers = {
            e.dxf.layer for e in doc.modelspace() if e.dxf.hasattr('layer')}
        assert 'DIMENSIONS' in layers
        assert 'TEXT' in layers
        assert 'CENTER' in layers
        texts = [
            e for e in doc.modelspace()
            if e.dxftype() == 'TEXT' and e.dxf.layer == 'TEXT'
        ]
        assert any(e.dxf.text == 'NOTE' for e in texts)


class TestViewScale:
    def test_mm_half_scale_ten_mm_edge(self, tmp_path):
        view, face = _view(10.0, scale='1:2')
        dim = LinearDimension(
            from_=view.endpoint(face, at='corner_0'),
            to_=view.endpoint(face, at='corner_1'),
            pos=(80.0, 90.0),
        )
        doc = _read(_export(_drawing(view, annotations=[dim]), tmp_path))
        entity = _dims(doc)[0]
        assert _defpoint_distance(entity) == pytest.approx(5.0, abs=1e-4)
        assert float(_dim_get(entity, 'dimlfac')) == pytest.approx(2.0, abs=1e-9)
        assert _measurement(entity) == pytest.approx(10.0, abs=1e-4)

    def test_inch_full_scale_inch_edge(self, tmp_path):
        view, face = _view(25.4, scale='1:1', hidden=False)
        dim = LinearDimension(
            from_=view.endpoint(face, at='corner_0'),
            to_=view.endpoint(face, at='corner_1'),
            pos=(80.0, 90.0),
        )
        sheet = Sheet.B(scale='1:1', sheet_format=SheetFormat(linear_unit='IN'))
        doc = _read(_export(
            _drawing(view, sheet=sheet, annotations=[dim]), tmp_path))
        entity = _dims(doc)[0]
        assert float(_dim_get(entity, 'dimlfac')) == pytest.approx(
            1.0 / 25.4, abs=1e-9)
        assert _measurement(entity) == pytest.approx(1.0, abs=1e-4)

    def test_inch_half_scale_inch_edge(self, tmp_path):
        view, face = _view(25.4, scale='1:2', hidden=False)
        dim = LinearDimension(
            from_=view.endpoint(face, at='corner_0'),
            to_=view.endpoint(face, at='corner_1'),
            pos=(80.0, 90.0),
        )
        sheet = Sheet.B(scale='1:1', sheet_format=SheetFormat(linear_unit='IN'))
        doc = _read(_export(
            _drawing(view, sheet=sheet, annotations=[dim]), tmp_path))
        entity = _dims(doc)[0]
        assert _defpoint_distance(entity) == pytest.approx(12.7, abs=1e-4)
        assert float(_dim_get(entity, 'dimlfac')) == pytest.approx(
            1.0 / 12.7, abs=1e-9)
        assert _measurement(entity) == pytest.approx(1.0, abs=1e-4)

    def test_diameter_dimension_measures_9_525(self, tmp_path):
        from kenforma.drawing.annotation.radial import DiametralDimension

        view, face = _view(9.525, scale='1:1', hidden=False)

        class _Circle:
            def __init__(self):
                self.view = view
                self.geom_ref = face

            def resolve(self):
                return ((0.0, 0.0), 4.7625)

        dim = DiametralDimension(circle=_Circle(), pos=(90.0, 90.0))
        doc = _read(_export(_drawing(view, annotations=[dim]), tmp_path,
                            'dia-9_525.dxf'))
        dims = _dims(doc)
        assert dims, 'check 4 needs a DIMENSION entity, not a circle'
        assert any(
            e.dxftype() == 'DIMENSION' or (
                e.dxftype() == 'INSERT' and str(e.dxf.name).startswith('*'))
            for e in doc.modelspace()
        )
        assert any(abs(_measurement(entity) - 9.525) < 1e-4 for entity in dims)


class TestTextOverrideAndDimstyle:
    def test_override_matches_svg_for_four_kinds(self, tmp_path, monkeypatch):
        from kenforma.drawing.annotation._dxf2013_helpers import _svg_text
        from kenforma.drawing.annotation.radial import DiametralDimension
        from kenforma.drawing.annotation.tolerance import LimitTol
        from kenforma.geometry import dimension as geom_dim

        view, face = _view(10.0, scale='1:1', hidden=False)
        a = view.endpoint(face, at='corner_0')
        b = view.endpoint(face, at='corner_1')
        toleranced = LinearDimension(
            from_=a, to_=b, pos=(80.0, 95.0), tolerance=BilateralTol(0.1))
        limited = LinearDimension(
            from_=a, to_=b, pos=(80.0, 100.0), tolerance=LimitTol(0.2, 0.1))
        reference = LinearDimension(from_=a, to_=b, pos=(80.0, 105.0))
        basic = LinearDimension(from_=a, to_=b, pos=(80.0, 110.0))

        class _StubCircle:
            def __init__(self):
                self.view = view
                self.geom_ref = face

            def resolve(self):
                return ((80.0, 80.0), 5.0)

        counted = DiametralDimension(
            circle=_StubCircle(), pos=(110.0, 90.0), count=4)
        drawing = _drawing(view, annotations=[
            toleranced, limited, reference, basic, counted])

        monkeypatch.setattr(
            geom_dim, 'declared_reference_for',
            lambda annotation, _drawing: annotation is reference)
        monkeypatch.setattr(
            geom_dim, 'declared_basic_for',
            lambda annotation, _drawing: annotation is basic)

        from kenforma.drawing.backend import get_backend
        svg_backend = get_backend('svg')
        expected = [
            _svg_text(item, svg_backend, drawing)
            for item in (toleranced, limited, reference, basic, counted)
        ]
        doc = _read(_export(drawing, tmp_path, 'sheet.dxf'))
        overrides = [d.dxf.text for d in _dims(doc)]
        assert len(overrides) >= 4
        decoded = [
            text.replace('%%c', '⌀').replace('%%d', '°').replace('%%p', '±')
            .replace('X', '×')
            for text in overrides
        ]
        for text in expected:
            if not text:
                continue
            encoded = _dxf_text(text)
            assert text in decoded or encoded in overrides, (text, overrides)
            assert '\u00d7' not in encoded, encoded

    def test_render_stores_a_block_and_dimstyle_constants(self, tmp_path):
        view, face = _view(10.0, scale='1:1')
        dim = LinearDimension(
            from_=view.endpoint(face, at='corner_0'),
            to_=view.endpoint(face, at='corner_1'),
            pos=(80.0, 90.0),
        )
        drawing = _drawing(view, annotations=[dim])
        doc = _read(_export(drawing, tmp_path))
        entity = _dims(doc)[0]
        assert entity.dxf.hasattr('geometry')
        block_name = entity.dxf.geometry
        assert block_name
        block = doc.blocks.get(block_name)
        assert len(list(block)) > 0
        style = doc.dimstyles.get('KENFORMA')
        assert float(style.dxf.dimasz) == pytest.approx(
            DIM_ARROWHEAD_LENGTH, abs=1e-9)
        assert float(style.dxf.dimtxt) == pytest.approx(
            dim_text_height_for(drawing.sheet), abs=1e-9)
        assert float(style.dxf.dimexo) == pytest.approx(
            DIM_EXTENSION_GAP, abs=1e-9)
        assert float(style.dxf.dimexe) == pytest.approx(
            DIM_EXTENSION_OVERSHOOT, abs=1e-9)
        assert int(style.dxf.dimzin) == 8

    def test_inch_dimzin_is_4(self, tmp_path):
        view, face = _view(12.7, scale='1:1', hidden=False)
        dim = LinearDimension(
            from_=view.endpoint(face, at='corner_0'),
            to_=view.endpoint(face, at='corner_1'),
            pos=(80.0, 90.0), precision=3,
        )
        sheet = Sheet.B(sheet_format=SheetFormat(linear_unit='IN'))
        doc = _read(_export(
            _drawing(view, sheet=sheet, annotations=[dim]), tmp_path))
        entity = _dims(doc)[0]
        assert int(_dim_get(entity, 'dimzin')) == 4
        style = doc.dimstyles.get('KENFORMA')
        assert int(style.dxf.dimzin) == 4


class TestLineweightsAndHeader:
    def test_visible_and_hidden_follow_centreline_rules(self, tmp_path):
        view, _face = _view()
        doc = _read(_export(_drawing(view), tmp_path))
        visible = [
            e.dxf.lineweight for e in doc.modelspace()
            if e.dxf.hasattr('layer') and e.dxf.layer == 'VISIBLE'
            and e.dxf.hasattr('lineweight')
        ]
        hidden = [
            e.dxf.lineweight for e in doc.modelspace()
            if e.dxf.hasattr('layer') and e.dxf.layer == 'HIDDEN'
            and e.dxf.hasattr('lineweight')
        ]
        vis = int(round(CENTRELINE_RULES.visible_width_mm * 100))
        thin = int(round(CENTRELINE_RULES.thin_width_mm * 100))
        assert vis == r2013_lineweight_visible()
        assert thin == r2013_lineweight_thin()
        assert visible and hidden
        assert max(visible) > max(hidden)
        assert vis in visible
        assert thin in hidden
        assert int(doc.header['$LWDISPLAY']) == 1

    def test_patched_centreline_rules_change_the_dxf(self, tmp_path, monkeypatch):
        from kenforma.drawing.backend._styles import dxf2013_pattern_from_dash
        from kenforma.drawing.layout import lead_rulings
        from kenforma.drawing.layout.lead_rulings import CentrelineRules

        patched = CentrelineRules(
            overshoot_mm=3.0,
            mark_gap_mm=1.5,
            chain_dash='10 2 4 2',
            visible_width_mm=0.8,
            thin_width_mm=0.15,
        )
        monkeypatch.setattr(lead_rulings, 'CENTRELINE_RULES', patched)
        view, _face = _view()
        doc = _read(_export(_drawing(view), tmp_path, 'patched-rules.dxf'))
        visible = [
            e.dxf.lineweight for e in doc.modelspace()
            if e.dxf.hasattr('layer') and e.dxf.layer == 'VISIBLE'
            and e.dxf.hasattr('lineweight')
        ]
        hidden = [
            e.dxf.lineweight for e in doc.modelspace()
            if e.dxf.hasattr('layer') and e.dxf.layer == 'HIDDEN'
            and e.dxf.hasattr('lineweight')
        ]
        assert 80 in visible
        assert 15 in hidden
        assert _linetype_elements(doc, 'CENTER') == dxf2013_pattern_from_dash(
            '10 2 4 2')

    def test_insunits_measurement_and_sheet_corner(self, tmp_path):
        view, _face = _view()
        drawing = _drawing(view)
        doc = _read(_export(drawing, tmp_path))
        assert int(doc.header['$INSUNITS']) == 4
        assert int(doc.header['$MEASUREMENT']) == 1
        w, h = drawing.sheet.width_mm, drawing.sheet.height_mm
        corners = []
        for entity in doc.modelspace():
            kind = entity.dxftype()
            if kind == 'LWPOLYLINE':
                corners.extend((p[0], p[1]) for p in entity.get_points('xy'))
            elif kind == 'POLYLINE':
                corners.extend((v.dxf.location.x, v.dxf.location.y)
                               for v in entity.vertices)
        assert any(
            abs(x - w) < 1e-6 and abs(y - h) < 1e-6 for x, y in corners)


class TestCenterAndPhantomLayers:
    def test_centerline_and_mark_and_phantom(self, tmp_path, monkeypatch):
        view, face = _view()
        mark = centre_mark_segments((80.0, 80.0), 5.0, 1.5, 1.0)
        axis = [((70.0, 80.0), (90.0, 80.0))]

        def _segs(self, drawing=None, backend=None):
            if self.kind == 'mark':
                return list(mark)
            return list(axis)

        monkeypatch.setattr(Centerline, 'segments', _segs)
        center = Centerline(
            view=view, origin_mm=(0.0, 0.0, 0.0),
            direction=(1.0, 0.0, 0.0), kind='line')
        centre_mark = Centerline(
            view=view, origin_mm=(0.0, 0.0, 0.0),
            direction=(0.0, 0.0, 1.0), kind='mark', radius_mm=5.0)
        class _PhantomStroke:
            def uses_default_tolerance(self) -> bool:
                return False

            def render_dxf(self, backend, _drawing):
                backend.draw_phantom_stroke((10.0, 10.0), (20.0, 10.0))

        drawing = _drawing(
            view, annotations=[center, centre_mark, _PhantomStroke()])
        path = _export(drawing, tmp_path, 'layers.dxf')
        doc = _read(path)
        layers = {
            e.dxf.layer for e in doc.modelspace() if e.dxf.hasattr('layer')}
        assert 'CENTER' in layers
        assert 'HIDDEN' in layers
        assert 'PHANTOM' in layers


class TestStyleFont:
    def test_style_font_is_basename(self, tmp_path):
        from kenforma.drawing.annotation._dxf2013_helpers import (
            style_font_basename,
        )
        view, _face = _view()
        doc = _read(_export(_drawing(view), tmp_path))
        font = doc.styles.get('KENFORMA').dxf.font
        assert font == style_font_basename()
        assert '/' not in font
        assert font in ('DejaVuSans.ttf', 'Helvetica')


@pytest.mark.occ
class TestBracketAndCallout:
    def test_bracket_hole_measures_9_525(self, tmp_path):
        pytest.importorskip('OCC.Core', reason='pythonocc-core required')
        from kenforma.drawing._runner import draw_kendraw_file

        out = tmp_path / 'bracket.dxf'
        result = draw_kendraw_file(
            DRAWINGS / 'bracket.kendraw', out=out, backend='dxf2013')
        assert result.success, result.errors
        doc = _read(out)
        assert _audit(doc).has_errors is False
        dims = _dims(doc)
        assert dims, 'check 4 needs a DIMENSION entity, not a circle'
        diameters = []
        for dim in dims:
            try:
                value = _measurement(dim)
            except Exception:
                continue
            diameters.append(value)
        assert any(abs(v - 9.525) < 1e-4 for v in diameters)


@pytest.mark.occ
class TestExampleDimensionTextIsAscii:
    @pytest.mark.parametrize('name', ('bracket', 'bracket_gdt'))
    def test_dimension_and_star_d_text_is_ascii(self, name, tmp_path):
        pytest.importorskip('OCC.Core', reason='pythonocc-core required')
        from kenforma.drawing._runner import draw_kendraw_file

        out = tmp_path / f'{name}.dxf'
        result = draw_kendraw_file(
            DRAWINGS / f'{name}.kendraw', out=out, backend='dxf2013')
        assert result.success, result.errors
        doc = _read(out)
        dims = _dims(doc)
        assert dims, f'{name} needs DIMENSION entities'
        d_texts = _dimension_block_texts(doc)
        assert d_texts, f'{name} needs *D block text'
        _assert_text_is_ascii(doc)
        for dim in dims:
            text = str(dim.dxf.text)
            assert text.isascii(), text
            assert '\\U+' not in text, text
            assert '\u00d7' not in text, text
            assert '\u2332' not in text, text
        for text in d_texts:
            assert text.isascii(), text
            assert '\\U+' not in text, text
            assert '\u00d7' not in text, text
            assert '\u2332' not in text, text


@pytest.mark.occ
class TestRealHoleSectionHatch:
    def test_bracket_midplane_hatch_has_five_paths(self, tmp_path):
        pytest.importorskip('OCC.Core', reason='pythonocc-core required')
        from kenforma.drawing.document import Drawing
        from kenforma.drawing.sheet import Sheet
        from kenforma.drawing.view.section import SectionView

        example = (Path(__file__).resolve().parent.parent / 'examples'
                   / 'bracket.kenforma')
        drawing = Drawing(
            sheet=Sheet.B(scale='1:1'),
            metadata=DrawingMetadata(
                title='Bracket section', drawing_number='U12',
                author='tests'),
        )
        part = drawing.load_part(str(example), str(example))
        view = SectionView(
            part=part, projection='top',
            cutting_plane_point=(0.0, 0.0, 3.175),
            cutting_plane_normal=(0.0, 0.0, 1.0),
            pos=(216.0, 150.0),
        )
        drawing.view(view)
        doc = _read(_export(drawing, tmp_path, 'bracket-section.dxf'))
        assert _audit(doc).has_errors is False
        hatches = [e for e in doc.modelspace() if e.dxftype() == 'HATCH']
        assert len(hatches) == 1
        flags = [path.path_type_flags for path in hatches[0].paths]
        assert flags == [19, 2, 2, 2, 2]


@pytest.mark.occ
class TestCuttingPlaneAndHatch:
    def test_cutting_plane_layers_on_section_sheet(self, tmp_path):
        pytest.importorskip('OCC.Core', reason='pythonocc-core required')
        from kenforma.drawing._runner import draw_kendraw_file
        from kenforma.drawing.layout.lead_rulings import (
            cutting_plane_style_for,
        )

        out = tmp_path / 'section.dxf'
        result = draw_kendraw_file(
            DRAWINGS / 'sae_manifold_section.kendraw', out=out,
            backend='dxf2013')
        assert result.success, result.errors
        doc = _read(out)
        chain = [
            e for e in doc.modelspace()
            if e.dxf.hasattr('layer') and e.dxf.layer == 'CUTTING-PLANE'
            and e.dxf.hasattr('linetype')
            and e.dxf.linetype == 'CUTTING-PLANE'
        ]
        ends = [
            e for e in doc.modelspace()
            if e.dxf.hasattr('layer') and e.dxf.layer == 'CUTTING-PLANE'
            and e.dxftype() == 'LINE'
            and e.dxf.linetype in ('Continuous', 'BYLAYER')
        ]
        texts = [
            e.dxf.text for e in doc.modelspace().query('TEXT')
            if e.dxf.layer == 'TEXT'
        ]
        assert chain
        assert ends
        assert any('SECTION' in t for t in texts)
        style = cutting_plane_style_for(result.drawing.sheet)
        pattern = _linetype_elements(doc, 'CUTTING-PLANE')
        expected = tuple(
            float(v) if i % 2 == 0 else -float(v)
            for i, v in enumerate(style.dash.split())
        )
        assert pattern == expected


class TestHoleCalloutAscii:
    def test_counterbore_and_countersink_text_is_ascii(self, tmp_path):
        from kenforma.drawing.annotation._dxf_helpers import dxf2013_text_encode
        from kenforma.drawing.annotation._dxf2013_helpers import (
            style_font_basename,
        )

        view, face = _view(hidden=False)

        class _Circle:
            def __init__(self, radius):
                self.view = view
                self.geom_ref = face
                self._radius = radius

            def resolve(self):
                return ((0.0, 0.0), self._radius)

        cbore = HoleCallout(
            circle=_Circle(4.5),
            feature={
                'hole_kind': 'counterbore',
                'hole_diameter_si': 0.009,
                'hole_through': True,
                'hole_counterbore_dia_si': 0.014,
                'hole_counterbore_depth_si': 0.0086,
            },
            pos=(110.0, 90.0),
        )
        csink = HoleCallout(
            circle=_Circle(4.5),
            feature={
                'hole_kind': 'countersink',
                'hole_diameter_si': 0.009,
                'hole_through': True,
                'hole_countersink_dia_si': 0.016,
                'hole_countersink_angle_deg': 90.0,
            },
            pos=(110.0, 70.0),
        )
        taper = HoleCallout(
            circle=_Circle(4.5),
            feature={
                'hole_kind': 'taper',
                'hole_diameter_si': 0.009,
                'hole_through': True,
            },
            pos=(110.0, 50.0),
        )
        drawing = _drawing(view, annotations=[cbore, csink, taper])
        doc = _read(_export(drawing, tmp_path, 'holes.dxf'))
        assert _audit(doc).has_errors is False
        texts = _text_strings(doc)
        assert texts
        _assert_text_is_ascii(doc)
        joined = '\n'.join(texts)
        assert 'CBORE' in joined
        assert 'CSK' in joined
        assert 'TPR' in joined
        assert dxf2013_text_encode(cbore.callout_text('svg')) in texts
        assert dxf2013_text_encode(csink.callout_text('svg')) in texts
        assert dxf2013_text_encode(taper.callout_text('svg')) in texts
        font = doc.styles.get('KENFORMA').dxf.font
        assert font == style_font_basename()
        assert '/' not in font
        assert font in ('DejaVuSans.ttf', 'Helvetica')


class TestHatchIslands:
    def test_hatch_has_outer_and_hole(self, tmp_path):
        from kenforma.drawing.backend.dxf_r2013 import DXFR2013Backend
        from kenforma.drawing.view._hatching import DEFAULT_HATCH_SPACING_MM

        view, _face = _view()
        drawing = _drawing(view)
        out = tmp_path / 'hatch.dxf'
        backend = DXFR2013Backend()
        backend.begin_drawing(drawing, out)

        class _HatchView:
            hatch_spacing_mm = DEFAULT_HATCH_SPACING_MM
            hatch_angle_deg = 45.0

            def cut_face_regions_2d(self):
                return [([(0.0, 0.0), (20.0, 0.0), (20.0, 20.0), (0.0, 20.0)],
                         [[(6.0, 6.0), (14.0, 6.0), (14.0, 14.0), (6.0, 14.0)]])]

        backend._render_section_hatching(_HatchView(), 1.0, lambda p: p)
        backend.finalize(out)
        doc = _read(out)
        hatches = [e for e in doc.modelspace() if e.dxftype() == 'HATCH']
        assert hatches
        hatch = max(hatches, key=lambda h: len(h.paths))
        assert len(hatch.paths) == 2
        flags = [path.path_type_flags for path in hatch.paths]
        assert any((f & 1) and (f & 16) for f in flags)
        assert any((f & 1) == 0 and (f & 16) == 0 for f in flags)
        assert hatch.dxf.pattern_type == 0
        assert hatch.dxf.pattern_name != 'ANSI31'
        assert hatch.dxf.pattern_scale == pytest.approx(
            DEFAULT_HATCH_SPACING_MM, abs=1e-9)


class TestR2013HatchFollowsStrokePlan:
    """#4212 FU: pattern angle and SOLID fill match the stroke backends."""

    def test_thin_diagonal_bar_uses_body_angle_and_solid(self, tmp_path):
        import math

        from kenforma.drawing.backend.dxf_r2013 import DXFR2013Backend
        from kenforma.drawing.view._hatching import (
            DEFAULT_HATCH_SPACING_MM, hatch_fill_plan,
        )

        hx, hy = math.cos(math.radians(45)), math.sin(math.radians(45))
        px, py = -hy, hx
        half_w, half_l = 0.5, 12.0
        corners = []
        for s_along, s_perp in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
            corners.append((
                s_along * half_l * hx + s_perp * half_w * px,
                s_along * half_l * hy + s_perp * half_w * py,
            ))
        angle, quads = hatch_fill_plan(
            corners, (), 45.0, DEFAULT_HATCH_SPACING_MM)
        assert quads, '1 mm bar is not a thin-wall strip'
        delta = abs((angle - 45.0) % 180.0)
        assert min(delta, 180.0 - delta) > 1.0, (
            f'1 mm 45° bar kept stock 45° (got {angle})'
        )

        view, _face = _view()
        drawing = _drawing(view)
        out = tmp_path / 'bar.dxf'
        backend = DXFR2013Backend()
        backend.begin_drawing(drawing, out)

        class _HatchView:
            hatch_spacing_mm = DEFAULT_HATCH_SPACING_MM
            hatch_angle_deg = 45.0

            def cut_face_regions_2d(self):
                return [(corners, [])]

        backend._render_section_hatching(_HatchView(), 1.0, lambda p: p)
        backend.finalize(out)
        doc = _read(out)
        pattern, solid = [], []
        for hatch in doc.modelspace().query('HATCH'):
            if hatch.dxf.solid_fill:
                solid.append(hatch)
            else:
                pattern.append(hatch)
        assert pattern, 'R2013 wrote no pattern HATCH'
        assert solid, 'R2013 wrote no SOLID HATCH for the 1 mm bar'
        angles = {round(float(h.dxf.pattern_angle), 6) for h in pattern}
        assert angles == {round(angle, 6)}


class TestCuttingPlaneBothSheets:
    @pytest.mark.parametrize('unit', ('MM', 'IN'))
    def test_cutting_plane_covers_metric_and_inch(self, tmp_path, unit,
                                                 monkeypatch):
        from kenforma.drawing.backend.dxf_r2013 import DXFR2013Backend
        from kenforma.drawing.layout.lead_rulings import (
            cutting_plane_style_for,
        )
        from kenforma.drawing.view import section as section_mod

        sheet = Sheet.B(sheet_format=SheetFormat(linear_unit=unit))
        style = cutting_plane_style_for(sheet)
        geom = {
            'style': style,
            'segments': (
                ((40.0, 80.0), (160.0, 80.0)),
                ((40.0, 80.0), (40.0, 90.0)),
                ((160.0, 80.0), (160.0, 90.0)),
            ),
            'texts': ((40.0, 95.0, 'A'), (160.0, 95.0, 'A')),
            'letter': 'A',
        }

        class _Section:
            def label_draw_args(self):
                return (100.0, 40.0, 'SECTION A-A', 3.5)

        monkeypatch.setattr(
            section_mod, 'cutting_plane_geometry', lambda _view: geom)
        drawing = _drawing(_view()[0], sheet=sheet)
        out = tmp_path / f'cut-{unit}.dxf'
        backend = DXFR2013Backend()
        backend.begin_drawing(drawing, out)
        backend._render_section_label(_Section())
        backend.finalize(out)
        doc = _read(out)
        chain = [
            e for e in doc.modelspace()
            if e.dxf.hasattr('layer') and e.dxf.layer == 'CUTTING-PLANE'
            and e.dxf.hasattr('linetype')
            and e.dxf.linetype == 'CUTTING-PLANE'
        ]
        ends = [
            e for e in doc.modelspace()
            if e.dxf.hasattr('layer') and e.dxf.layer == 'CUTTING-PLANE'
            and e.dxftype() == 'LINE'
            and e.dxf.linetype in ('Continuous', 'BYLAYER')
        ]
        texts = [
            e.dxf.text for e in doc.modelspace().query('TEXT')
            if e.dxf.layer == 'TEXT'
        ]
        assert chain
        assert ends
        assert any(e is not c for e in ends for c in chain)
        assert any(t == 'A' for t in texts)
        assert any('SECTION A-A' in t for t in texts)
        expected = tuple(
            float(v) if i % 2 == 0 else -float(v)
            for i, v in enumerate(style.dash.split())
        )
        assert _linetype_elements(doc, 'CUTTING-PLANE') == expected


class TestMenuGate:
    def test_export_action_follows_svg_pdf_gate(self):
        from kenforma.ui.primary_chrome import PALETTE_COMMANDS

        titles = {cmd.title for cmd in PALETTE_COMMANDS}
        keys = {cmd.key for cmd in PALETTE_COMMANDS}
        assert 'Export DXF (R2013)…' in titles
        assert 'export_dxf_r2013' in keys
        assert 'Export DWG…' in titles
