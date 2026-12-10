"""
tests/test_dxf_import.py
========================
DXF modelspace geometry becomes a sketch.

Fixtures are written with ezdxf in the test and never committed.
The drawing DXF backend is not involved: this reads a file, it does
not export a drawing.
"""

from __future__ import annotations

import math
import time
import warnings

import ezdxf
import pytest

from kenforma.sketch.dxf_import import (
    DxfFlattenedZWarning,
    DxfImportError,
    DxfUnitsRequired,
    sketch_from_dxf,
)
from kenforma.sketch import (
    SketchArc, SketchCircle, SketchLine, SketchPlane,
)
from kenforma.sketch._entities_curve import SketchEllipse


_MM = 1e-3  # one millimetre, in the metres a sketch stores


def _new(insunits=4):
    doc = ezdxf.new('R2010')
    if insunits is None:
        # Saved R12 omits $INSUNITS. Build that by writing R12.
        return ezdxf.new('R12')
    doc.header['$INSUNITS'] = insunits
    return doc


def _save(doc, tmp_path, name='in.dxf'):
    path = tmp_path / name
    doc.saveas(path)
    return path


def _rect_hole(msp, *, layer_outline='0', layer_hole='0'):
    """40×20 rectangle as four lines, circle r=5 at the centre."""
    msp.add_line((0, 0), (40, 0), dxfattribs={'layer': layer_outline})
    msp.add_line((40, 0), (40, 20), dxfattribs={'layer': layer_outline})
    msp.add_line((40, 20), (0, 20), dxfattribs={'layer': layer_outline})
    msp.add_line((0, 20), (0, 0), dxfattribs={'layer': layer_outline})
    msp.add_circle((20, 10), 5, dxfattribs={'layer': layer_hole})


def _lines(sketch):
    return [e for e in sketch.entities if isinstance(e, SketchLine)]


def _circles(sketch):
    return [e for e in sketch.entities if isinstance(e, SketchCircle)]


def _ellipses(sketch):
    return [e for e in sketch.entities if isinstance(e, SketchEllipse)]


def _arcs(sketch):
    return [e for e in sketch.entities if isinstance(e, SketchArc)]


def _mm(metres):
    return metres / _MM


def _undirected_segments(sketch):
    """Line segments as sorted endpoint pairs, in millimetres."""
    found = []
    for line in _lines(sketch):
        a = (round(_mm(line.start.x), 6), round(_mm(line.start.y), 6))
        b = (round(_mm(line.end.x), 6), round(_mm(line.end.y), 6))
        found.append(tuple(sorted((a, b))))
    return sorted(found)


def _closed_corners(sketch):
    """Unique endpoints of a single degree-2 line loop, in millimetres."""
    lines = _lines(sketch)
    counts = {}
    where = {}
    for line in lines:
        for point in (line.start, line.end):
            counts[id(point)] = counts.get(id(point), 0) + 1
            where[id(point)] = (_mm(point.x), _mm(point.y))
    return counts, where


class TestRectangleWithHole:
    def test_four_lines_and_a_circle_are_one_outer_loop_and_one_inner(self, tmp_path):
        doc = _new(4)
        _rect_hole(doc.modelspace())
        sketch, report = sketch_from_dxf(_save(doc, tmp_path))

        assert report.imported == {'LINE': 4, 'CIRCLE': 1}
        assert report.skipped == {}
        assert report.unit_scale == 1.0
        assert report.insunits == 4
        assert report.units == 'mm'
        assert sketch.plane is SketchPlane.XY

        counts, where = _closed_corners(sketch)
        # Four shared corners, each used by two lines: one closed loop.
        assert len(_lines(sketch)) == 4
        assert len(counts) == 4
        assert set(counts.values()) == {2}
        xs = [xy[0] for xy in where.values()]
        ys = [xy[1] for xy in where.values()]
        assert min(xs) == pytest.approx(0.0, abs=1e-6)
        assert max(xs) == pytest.approx(40.0, abs=1e-6)
        assert min(ys) == pytest.approx(0.0, abs=1e-6)
        assert max(ys) == pytest.approx(20.0, abs=1e-6)

        circles = _circles(sketch)
        assert len(circles) == 1
        hole = circles[0]
        assert _mm(hole.center.x) == pytest.approx(20.0, abs=1e-6)
        assert _mm(hole.center.y) == pytest.approx(10.0, abs=1e-6)
        assert _mm(hole.radius) == pytest.approx(5.0, abs=1e-6)
        # The hole centre sits inside the outer loop, not on it.
        assert min(xs) < _mm(hole.center.x) < max(xs)
        assert min(ys) < _mm(hole.center.y) < max(ys)

    def test_a_closed_lwpolyline_matches_the_four_lines(self, tmp_path):
        lines = _new(4)
        _rect_hole(lines.modelspace())
        poly = _new(4)
        msp = poly.modelspace()
        msp.add_lwpolyline(
            [(0, 0), (40, 0), (40, 20), (0, 20)],
            format='xy',
            close=True,
        )
        msp.add_circle((20, 10), 5)

        from_lines, _ = sketch_from_dxf(_save(lines, tmp_path, 'lines.dxf'))
        from_poly, report = sketch_from_dxf(_save(poly, tmp_path, 'poly.dxf'))

        assert report.imported == {'LWPOLYLINE': 1, 'CIRCLE': 1}
        assert _undirected_segments(from_lines) == _undirected_segments(from_poly)
        assert len(_circles(from_poly)) == 1
        hole = _circles(from_poly)[0]
        assert _mm(hole.center.x) == pytest.approx(20.0, abs=1e-6)
        assert _mm(hole.center.y) == pytest.approx(10.0, abs=1e-6)
        assert _mm(hole.radius) == pytest.approx(5.0, abs=1e-6)
        # Same closure: four corners, each shared by two segments.
        counts, _where = _closed_corners(from_poly)
        assert len(counts) == 4
        assert set(counts.values()) == {2}


class TestBulge:
    def test_bulge_of_one_is_a_semicircle(self, tmp_path):
        doc = _new(4)
        doc.modelspace().add_lwpolyline([(0, 0, 1), (10, 0, 0)], format='xyb')
        sketch, report = sketch_from_dxf(_save(doc, tmp_path))

        assert report.imported == {'LWPOLYLINE': 1}
        arcs = _arcs(sketch)
        assert len(arcs) == 1
        assert _lines(sketch) == []
        arc = arcs[0]
        # Chord 10 mm, bulge 1 → radius 5 mm, sweep +180° through (5, -5).
        assert _mm(arc.radius) == pytest.approx(5.0, abs=1e-6)
        assert _mm(arc.center.x) == pytest.approx(5.0, abs=1e-6)
        assert _mm(arc.center.y) == pytest.approx(0.0, abs=1e-6)
        assert arc.start_angle == pytest.approx(math.pi, abs=1e-9)
        assert arc.sweep_angle == pytest.approx(math.pi, abs=1e-9)
        mid = arc.point_at(0.5)
        assert _mm(mid.x) == pytest.approx(5.0, abs=1e-6)
        assert _mm(mid.y) == pytest.approx(-5.0, abs=1e-6)
        # The arc starts on the first vertex and ends on the second.
        assert _mm(arc.start_point.x) == pytest.approx(0.0, abs=1e-6)
        assert _mm(arc.start_point.y) == pytest.approx(0.0, abs=1e-6)
        assert _mm(arc.end_point.x) == pytest.approx(10.0, abs=1e-6)
        assert _mm(arc.end_point.y) == pytest.approx(0.0, abs=1e-6)

    def test_negative_bulge_sweeps_the_other_way_from_the_same_start(self, tmp_path):
        doc = _new(4)
        doc.modelspace().add_lwpolyline([(0, 0, -1), (10, 0, 0)], format='xyb')
        sketch, _report = sketch_from_dxf(_save(doc, tmp_path))
        arc = _arcs(sketch)[0]
        assert _mm(arc.radius) == pytest.approx(5.0, abs=1e-6)
        assert _mm(arc.center.x) == pytest.approx(5.0, abs=1e-6)
        assert _mm(arc.center.y) == pytest.approx(0.0, abs=1e-6)
        assert arc.start_angle == pytest.approx(math.pi, abs=1e-9)
        assert arc.sweep_angle == pytest.approx(-math.pi, abs=1e-9)
        mid = arc.point_at(0.5)
        assert _mm(mid.x) == pytest.approx(5.0, abs=1e-6)
        assert _mm(mid.y) == pytest.approx(5.0, abs=1e-6)

    def test_old_style_polyline_bulge_matches_the_lightweight_one(self, tmp_path):
        light = _new(4)
        light.modelspace().add_lwpolyline([(0, 0, 1), (10, 0, 0)], format='xyb')
        old = _new(4)
        pline = old.modelspace().add_polyline2d([(0, 0), (10, 0)])
        pline[0].dxf.bulge = 1

        from_light, _ = sketch_from_dxf(_save(light, tmp_path, 'lw.dxf'))
        from_old, report = sketch_from_dxf(_save(old, tmp_path, 'old.dxf'))
        assert report.imported == {'POLYLINE': 1}
        a = _arcs(from_light)[0]
        b = _arcs(from_old)[0]
        assert _mm(b.radius) == pytest.approx(_mm(a.radius), abs=1e-6)
        assert _mm(b.center.x) == pytest.approx(_mm(a.center.x), abs=1e-6)
        assert _mm(b.center.y) == pytest.approx(_mm(a.center.y), abs=1e-6)
        assert b.start_angle == pytest.approx(a.start_angle, abs=1e-9)
        assert b.sweep_angle == pytest.approx(a.sweep_angle, abs=1e-9)

    def test_a_dxf_arc_is_the_same_semicircle(self, tmp_path):
        doc = _new(4)
        # CCW from 180° to 360°: centre (5, 0), radius 5, through (5, -5).
        doc.modelspace().add_arc((5, 0), 5, 180, 360)
        sketch, report = sketch_from_dxf(_save(doc, tmp_path))
        assert report.imported == {'ARC': 1}
        arc = _arcs(sketch)[0]
        assert _mm(arc.radius) == pytest.approx(5.0, abs=1e-6)
        assert _mm(arc.center.x) == pytest.approx(5.0, abs=1e-6)
        assert _mm(arc.center.y) == pytest.approx(0.0, abs=1e-6)
        assert arc.sweep_angle == pytest.approx(math.pi, abs=1e-9)
        mid = arc.point_at(0.5)
        assert _mm(mid.y) == pytest.approx(-5.0, abs=1e-6)


class TestUnits:
    def test_an_inch_file_scales_by_25_4(self, tmp_path):
        doc = _new(1)
        doc.modelspace().add_line((0, 0), (1, 0))
        sketch, report = sketch_from_dxf(_save(doc, tmp_path))
        assert report.insunits == 1
        assert report.units == 'inch'
        assert report.unit_scale == pytest.approx(25.4)
        line = _lines(sketch)[0]
        assert _mm(line.length) == pytest.approx(25.4, abs=1e-6)

    def test_feet_centimetres_and_metres_use_the_exact_factors(self, tmp_path):
        expect = {2: 304.8, 5: 10.0, 6: 1000.0}
        for code, factor in expect.items():
            doc = _new(code)
            doc.modelspace().add_line((0, 0), (1, 0))
            sketch, report = sketch_from_dxf(
                _save(doc, tmp_path, f'u{code}.dxf'))
            assert report.unit_scale == pytest.approx(factor)
            assert _mm(_lines(sketch)[0].length) == pytest.approx(factor, abs=1e-6)

    def test_units_override_wins_over_the_header(self, tmp_path):
        # A metre header (code 6) holding a 10-unit line. With no
        # override that line is 10 000 mm. units='mm' keeps it 10 mm
        # and still reports the file code.
        doc = _new(6)
        doc.modelspace().add_line((0, 0), (10, 0))
        path = _save(doc, tmp_path)
        raw, raw_report = sketch_from_dxf(path)
        forced, forced_report = sketch_from_dxf(path, units='mm')
        assert raw_report.unit_scale == pytest.approx(1000.0)
        assert _mm(_lines(raw)[0].length) == pytest.approx(10000.0, abs=1e-6)
        assert forced_report.insunits == 6
        assert forced_report.units == 'mm'
        assert forced_report.unit_scale == pytest.approx(1.0)
        assert _mm(_lines(forced)[0].length) == pytest.approx(10.0, abs=1e-6)

    def test_an_inch_header_can_be_read_as_millimetres(self, tmp_path):
        doc = _new(1)
        doc.modelspace().add_line((0, 0), (1, 0))
        sketch, report = sketch_from_dxf(_save(doc, tmp_path), units='millimetres')
        assert report.insunits == 1
        assert report.units == 'mm'
        assert report.unit_scale == pytest.approx(1.0)
        assert _mm(_lines(sketch)[0].length) == pytest.approx(1.0, abs=1e-6)

    def test_unitless_and_missing_headers_require_units(self, tmp_path):
        unitless = _new(0)
        unitless.modelspace().add_line((0, 0), (1, 0))
        with pytest.raises(DxfUnitsRequired) as raised:
            sketch_from_dxf(_save(unitless, tmp_path, 'zero.dxf'))
        assert isinstance(raised.value, DxfImportError)
        assert raised.value.code == 'units_required'

        missing = _new(None)
        missing.modelspace().add_line((0, 0), (1, 0))
        with pytest.raises(DxfUnitsRequired) as raised:
            sketch_from_dxf(_save(missing, tmp_path, 'r12.dxf'))
        assert raised.value.code == 'units_required'

        # The same R12 file imports once the caller names the unit.
        sketch, report = sketch_from_dxf(
            _save(missing, tmp_path, 'r12.dxf'), units='inch')
        assert report.insunits is None
        assert report.units == 'inch'
        assert report.unit_scale == pytest.approx(25.4)
        assert _mm(_lines(sketch)[0].length) == pytest.approx(25.4, abs=1e-6)

    def test_an_unknown_code_and_an_unknown_override_use_the_same_code(self, tmp_path):
        doc = _new(3)  # miles
        doc.modelspace().add_line((0, 0), (1, 0))
        path = _save(doc, tmp_path)
        with pytest.raises(DxfUnitsRequired) as raised:
            sketch_from_dxf(path)
        assert raised.value.code == 'units_required'
        with pytest.raises(DxfUnitsRequired) as raised:
            sketch_from_dxf(path, units='furlong')
        assert raised.value.code == 'units_required'


class TestLayer:
    def test_layer_filter_is_case_insensitive(self, tmp_path):
        doc = _new(4)
        doc.layers.add('OUTLINE')
        doc.layers.add('HOLES')
        _rect_hole(
            doc.modelspace(),
            layer_outline='OUTLINE',
            layer_hole='HOLES',
        )
        path = _save(doc, tmp_path)

        outline, outline_report = sketch_from_dxf(path, layer='outline')
        assert outline_report.imported == {'LINE': 4}
        assert _circles(outline) == []
        assert len(_lines(outline)) == 4

        holes, holes_report = sketch_from_dxf(path, layer='HOLES')
        assert holes_report.imported == {'CIRCLE': 1}
        assert _lines(holes) == []
        assert len(_circles(holes)) == 1

    def test_a_wrong_layer_and_an_empty_file_raise_empty(self, tmp_path):
        doc = _new(4)
        doc.layers.add('OUTLINE')
        doc.modelspace().add_line(
            (0, 0), (1, 0), dxfattribs={'layer': 'OUTLINE'})
        path = _save(doc, tmp_path)
        with pytest.raises(DxfImportError) as raised:
            sketch_from_dxf(path, layer='missing')
        assert raised.value.code == 'empty'

        blank = _new(4)
        with pytest.raises(DxfImportError) as raised:
            sketch_from_dxf(_save(blank, tmp_path, 'blank.dxf'))
        assert raised.value.code == 'empty'


class TestSkipped:
    def _file(self, tmp_path):
        doc = _new(4)
        msp = doc.modelspace()
        msp.add_line((0, 0), (5, 0))
        msp.add_spline([(0, 0), (1, 2), (3, 0)])
        msp.add_ellipse((0, 0), major_axis=(4, 0), ratio=0.5)
        msp.add_text('hi', height=2)
        doc.blocks.new('BLK').add_line((0, 0), (1, 0))
        msp.add_blockref('BLK', (5, 5))
        msp.add_polyline3d([(0, 0, 0), (1, 0, 1), (1, 1, 2)])
        return _save(doc, tmp_path)

    def test_spline_text_insert_and_a_3d_polyline_are_counted_skipped(self, tmp_path):
        sketch, report = sketch_from_dxf(self._file(tmp_path))
        # The full ellipse in this file is imported, not skipped.
        assert report.imported == {'LINE': 1, 'ELLIPSE': 1}
        assert report.skipped[('SPLINE', '')] == 1
        assert report.skipped[('TEXT', '')] == 1
        assert report.skipped[('INSERT', '')] == 1
        # A 3D polyline reports dxftype POLYLINE. The skip key is the
        # spec pair, and it is not flattened into lines.
        assert report.skipped[('POLYLINE', '3d')] == 1
        assert ('POLYLINE', '') not in report.skipped
        assert 'POLYLINE' not in report.skipped
        assert len(_lines(sketch)) == 1
        assert _mm(_lines(sketch)[0].length) == pytest.approx(5.0, abs=1e-6)
        assert len(_ellipses(sketch)) == 1

    def test_strict_refuses_the_spline(self, tmp_path):
        with pytest.raises(DxfImportError) as raised:
            sketch_from_dxf(self._file(tmp_path), strict=True)
        assert raised.value.code == 'unsupported_entity'
        assert 'SPLINE' in str(raised.value)


class TestMerge:
    def test_a_gap_inside_1e_6_mm_shares_the_corner(self, tmp_path):
        doc = _new(4)
        msp = doc.modelspace()
        msp.add_line((0, 0), (10, 0))
        msp.add_line((10, 0), (10, 10))
        msp.add_line((10, 10), (0, 10))
        # 5e-7 mm off the origin. That is inside the merge tolerance,
        # so the loop's last end is the same point as its first start.
        msp.add_line((0, 10), (0, 5e-7))
        sketch, _report = sketch_from_dxf(_save(doc, tmp_path))
        counts, _where = _closed_corners(sketch)
        assert len(counts) == 4
        assert set(counts.values()) == {2}
        # The origin itself is that shared corner.
        origin_uses = 0
        for line in _lines(sketch):
            if line.start is sketch.origin:
                origin_uses += 1
            if line.end is sketch.origin:
                origin_uses += 1
        assert origin_uses == 2

    def test_a_gap_outside_1e_6_mm_stays_two_points(self, tmp_path):
        doc = _new(4)
        msp = doc.modelspace()
        msp.add_line((0, 0), (10, 0))
        msp.add_line((10, 0), (10, 10))
        msp.add_line((10, 10), (0, 10))
        msp.add_line((0, 10), (0, 2e-6))
        sketch, _report = sketch_from_dxf(_save(doc, tmp_path))
        counts, _where = _closed_corners(sketch)
        # Five distinct endpoints: the loop does not close.
        assert len(counts) == 5
        assert 1 in counts.values()


class TestOcs:
    def test_a_circle_on_negative_z_extrusion_is_mirrored_in_x(self, tmp_path):
        doc = _new(4)
        circle = doc.modelspace().add_circle((10, 0), 3)
        circle.dxf.extrusion = (0, 0, -1)
        sketch, _report = sketch_from_dxf(_save(doc, tmp_path))
        hole = _circles(sketch)[0]
        assert _mm(hole.center.x) == pytest.approx(-10.0, abs=1e-6)
        assert _mm(hole.center.y) == pytest.approx(0.0, abs=1e-6)
        assert _mm(hole.radius) == pytest.approx(3.0, abs=1e-6)

    def test_a_bulge_on_negative_z_extrusion_follows_the_mirrored_arc(self, tmp_path):
        doc = _new(4)
        pline = doc.modelspace().add_lwpolyline(
            [(0, 0, 1), (10, 0, 0)], format='xyb')
        pline.dxf.extrusion = (0, 0, -1)
        sketch, _report = sketch_from_dxf(_save(doc, tmp_path))
        arc = _arcs(sketch)[0]
        # (x, y) → (-x, y), and the bulge sign flips with that mirror.
        # The OCS arc through (5, -5) lands on (-5, -5).
        assert _mm(arc.center.x) == pytest.approx(-5.0, abs=1e-6)
        assert _mm(arc.center.y) == pytest.approx(0.0, abs=1e-6)
        assert _mm(arc.radius) == pytest.approx(5.0, abs=1e-6)
        assert arc.sweep_angle == pytest.approx(-math.pi, abs=1e-9)
        mid = arc.point_at(0.5)
        assert _mm(mid.x) == pytest.approx(-5.0, abs=1e-6)
        assert _mm(mid.y) == pytest.approx(-5.0, abs=1e-6)


class TestPlane:
    def test_plane_is_stored_on_the_sketch(self, tmp_path):
        doc = _new(4)
        doc.modelspace().add_line((0, 0), (1, 0))
        sketch, _report = sketch_from_dxf(
            _save(doc, tmp_path), plane=SketchPlane.XZ, name='plate')
        assert sketch.plane is SketchPlane.XZ
        assert sketch.name == 'plate'


def _keeper(msp):
    """One in-plane line so a skipped entity still returns a report."""
    msp.add_line((0, 0), (1, 0))


class TestNotInXY:
    """Geometry that is not a constant-z plane is not flattened.

    Each reproduction is the one the kernel review measured: a vertical
    circle, a vertical closed polyline, and a line whose ends differ in z.
    """

    def test_a_vertical_circle_is_skipped(self, tmp_path):
        doc = _new(4)
        msp = doc.modelspace()
        _keeper(msp)
        circle = msp.add_circle((10, 5), 3)
        circle.dxf.extrusion = (1, 0, 0)
        sketch, report = sketch_from_dxf(_save(doc, tmp_path))
        assert report.imported == {'LINE': 1}
        assert report.skipped == {('CIRCLE', 'not_in_plane'): 1}
        assert _circles(sketch) == []
        assert _mm(_lines(sketch)[0].length) == pytest.approx(1.0, abs=1e-6)

    def test_a_vertical_circle_is_refused_when_strict(self, tmp_path):
        doc = _new(4)
        circle = doc.modelspace().add_circle((10, 5), 3)
        circle.dxf.extrusion = (1, 0, 0)
        with pytest.raises(DxfImportError) as raised:
            sketch_from_dxf(_save(doc, tmp_path), strict=True)
        assert raised.value.code == 'not_planar'
        assert 'CIRCLE' in str(raised.value)

    def test_a_vertical_polyline_is_skipped(self, tmp_path):
        doc = _new(4)
        msp = doc.modelspace()
        _keeper(msp)
        pline = msp.add_lwpolyline(
            [(0, 0), (10, 0), (10, 10), (0, 10)],
            format='xy',
            close=True,
        )
        pline.dxf.extrusion = (0, 1, 0)
        sketch, report = sketch_from_dxf(_save(doc, tmp_path))
        assert report.imported == {'LINE': 1}
        assert report.skipped == {('LWPOLYLINE', 'not_in_plane'): 1}
        # The keeper only. The vertical square is not two overlapping lines.
        assert len(_lines(sketch)) == 1
        assert _mm(_lines(sketch)[0].length) == pytest.approx(1.0, abs=1e-6)

    def test_a_vertical_polyline_is_refused_when_strict(self, tmp_path):
        doc = _new(4)
        pline = doc.modelspace().add_lwpolyline(
            [(0, 0), (10, 0), (10, 10), (0, 10)],
            format='xy',
            close=True,
        )
        pline.dxf.extrusion = (0, 1, 0)
        with pytest.raises(DxfImportError) as raised:
            sketch_from_dxf(_save(doc, tmp_path), strict=True)
        assert raised.value.code == 'not_planar'
        assert 'LWPOLYLINE' in str(raised.value)

    def test_a_line_whose_ends_differ_in_z_is_skipped(self, tmp_path):
        doc = _new(4)
        msp = doc.modelspace()
        _keeper(msp)
        msp.add_line((0, 0, 5), (10, 0, -3))
        sketch, report = sketch_from_dxf(_save(doc, tmp_path))
        assert report.imported == {'LINE': 1}
        assert report.skipped == {('LINE', '3d'): 1}
        assert len(_lines(sketch)) == 1
        # The imported line is the keeper, 1 mm, not the 10 mm projection
        # and not the 12.8 mm true length.
        assert _mm(_lines(sketch)[0].length) == pytest.approx(1.0, abs=1e-6)

    def test_a_line_whose_ends_differ_in_z_is_refused_when_strict(self, tmp_path):
        doc = _new(4)
        doc.modelspace().add_line((0, 0, 5), (10, 0, -3))
        with pytest.raises(DxfImportError) as raised:
            sketch_from_dxf(_save(doc, tmp_path), strict=True)
        assert raised.value.code == 'not_planar'
        assert 'LINE' in str(raised.value)

    def test_a_line_at_constant_z_keeps_its_xy_length(self, tmp_path):
        doc = _new(4)
        doc.modelspace().add_line((0, 0, 5), (10, 0, 5))
        sketch, report = sketch_from_dxf(_save(doc, tmp_path))
        assert report.imported == {'LINE': 1}
        assert report.skipped == {}
        assert _mm(_lines(sketch)[0].length) == pytest.approx(10.0, abs=1e-6)

    def test_a_polyline_with_varying_z_is_skipped(self, tmp_path):
        doc = _new(4)
        msp = doc.modelspace()
        _keeper(msp)
        msp.add_polyline2d([(0, 0, 0), (10, 0, 5)])
        sketch, report = sketch_from_dxf(_save(doc, tmp_path))
        assert report.imported == {'LINE': 1}
        assert report.skipped == {('POLYLINE', '3d'): 1}
        assert len(_lines(sketch)) == 1


class TestZeroRadius:
    def test_zero_and_negative_radius_are_skipped_and_counted(self, tmp_path):
        doc = _new(4)
        msp = doc.modelspace()
        _keeper(msp)
        msp.add_circle((1, 1), 0)
        msp.add_circle((2, 2), -1)
        msp.add_arc((3, 3), 0, 0, 90)
        sketch, report = sketch_from_dxf(_save(doc, tmp_path))
        assert report.imported == {'LINE': 1}
        assert report.skipped[('CIRCLE', 'degenerate')] == 2
        assert report.skipped[('ARC', 'degenerate')] == 1
        assert _circles(sketch) == []
        assert _arcs(sketch) == []

    def test_strict_still_skips_a_zero_radius_circle(self, tmp_path):
        doc = _new(4)
        msp = doc.modelspace()
        _keeper(msp)
        msp.add_circle((1, 1), 0)
        sketch, report = sketch_from_dxf(_save(doc, tmp_path), strict=True)
        assert report.imported == {'LINE': 1}
        assert report.skipped == {('CIRCLE', 'degenerate'): 1}
        assert _circles(sketch) == []


class TestNonFinite:
    def test_nan_and_inf_coordinates_are_refused(self, tmp_path):
        nan = _new(4)
        line = nan.modelspace().add_line((0, 0), (1, 0))
        line.dxf.end = (float('nan'), 0, 0)
        with pytest.raises(DxfImportError) as raised:
            sketch_from_dxf(_save(nan, tmp_path, 'nan.dxf'))
        assert raised.value.code == 'non_finite'

        inf = _new(4)
        line = inf.modelspace().add_line((0, 0), (1, 0))
        line.dxf.end = (float('inf'), 0, 0)
        with pytest.raises(DxfImportError) as raised:
            sketch_from_dxf(_save(inf, tmp_path, 'inf.dxf'))
        assert raised.value.code == 'non_finite'


class TestUnreadable:
    def test_a_missing_file_is_unreadable(self, tmp_path):
        with pytest.raises(DxfImportError) as raised:
            sketch_from_dxf(tmp_path / 'missing.dxf')
        assert raised.value.code == 'unreadable'

    def test_garbage_and_an_empty_file_are_unreadable(self, tmp_path):
        empty = tmp_path / 'empty.dxf'
        empty.write_bytes(b'')
        with pytest.raises(DxfImportError) as raised:
            sketch_from_dxf(empty)
        assert raised.value.code == 'unreadable'

        garbage = tmp_path / 'garbage.dxf'
        garbage.write_bytes(b'\x00\x01not a dxf')
        with pytest.raises(DxfImportError) as raised:
            sketch_from_dxf(garbage)
        assert raised.value.code == 'unreadable'

    def test_a_truncated_file_is_malformed(self, tmp_path):
        doc = _new(4)
        doc.modelspace().add_line((0, 0), (1, 0))
        path = _save(doc, tmp_path)
        data = path.read_bytes()
        path.write_bytes(data[: max(80, len(data) // 3)])
        with pytest.raises(DxfImportError) as raised:
            sketch_from_dxf(path)
        assert raised.value.code == 'malformed'


class TestWidth:
    def test_polyline_width_is_counted_and_the_centreline_remains(self, tmp_path):
        doc = _new(4)
        pline = doc.modelspace().add_lwpolyline(
            [(0, 0), (10, 0)], format='xy')
        pline.dxf.const_width = 0.4
        sketch, report = sketch_from_dxf(_save(doc, tmp_path))
        assert report.imported == {'LWPOLYLINE': 1}
        assert report.widths_dropped == 1
        assert len(_lines(sketch)) == 1
        assert _mm(_lines(sketch)[0].length) == pytest.approx(10.0, abs=1e-6)

    def test_a_zero_width_is_not_counted(self, tmp_path):
        doc = _new(4)
        doc.modelspace().add_lwpolyline([(0, 0), (10, 0)], format='xy')
        _sketch, report = sketch_from_dxf(_save(doc, tmp_path))
        assert report.widths_dropped == 0


class TestPointMergeScale:
    def test_three_thousand_segments_scale_linearly(self, tmp_path):
        """A few thousand segments stay near-linear in the point table.

        An absolute cap of 1 s failed on the loaded self-hosted runner
        (3.48 s for 3000 segments). Quadratic growth from 1000 to 3000
        segments is about nine times; this allows eight, which is still
        well clear of that, plus a 30 s ceiling so a hang fails too.
        """
        def _elapsed(n_segments, name):
            doc = _new(4)
            # Alternating y so neighbouring vertices do not merge.
            points = [(i * 0.01, (i % 2) * 0.01) for i in range(n_segments + 1)]
            doc.modelspace().add_lwpolyline(points, format='xy')
            path = _save(doc, tmp_path, name)
            started = time.perf_counter()
            sketch, report = sketch_from_dxf(path)
            elapsed = time.perf_counter() - started
            assert report.imported == {'LWPOLYLINE': 1}
            assert len(_lines(sketch)) == n_segments
            return elapsed

        # Warm the importer, then compare two cold-cache file reads.
        _elapsed(200, 'warm.dxf')
        small = _elapsed(1000, 'k1.dxf')
        large = _elapsed(3000, 'k3.dxf')
        assert large < 30.0
        assert large < small * 8.0


def _endpoint_near(lines, x_mm, y_mm, tol_mm=1e-6):
    """SketchPoints on ``lines`` that sit on ``(x_mm, y_mm)``."""
    found = []
    for line in lines:
        for point in (line.start, line.end):
            if (
                abs(_mm(point.x) - x_mm) <= tol_mm
                and abs(_mm(point.y) - y_mm) <= tol_mm
            ):
                found.append(point)
    return found


class TestBulgedSquare:
    """Spec #2632 check 16: a closed square with one bulge.

    ``(0, 0, bulge=1), (10, 0), (10, 10), (0, 10)`` is one arc and
    three lines. The arc runs outside the square, through ``(5, -5)``.
    """

    def test_one_arc_and_three_lines_meet_at_the_chord(self, tmp_path):
        from kenforma.export.sketch_loops import _TOL_M, classify_sketch_profile

        doc = _new(4)
        doc.modelspace().add_lwpolyline(
            [(0, 0, 1), (10, 0, 0), (10, 10, 0), (0, 10, 0)],
            format='xyb',
            close=True,
        )
        sketch, report = sketch_from_dxf(_save(doc, tmp_path))
        assert report.imported == {'LWPOLYLINE': 1}
        arcs = _arcs(sketch)
        lines = _lines(sketch)
        assert len(arcs) == 1
        assert len(lines) == 3
        arc = arcs[0]
        assert _mm(arc.center.x) == pytest.approx(5.0, abs=1e-6)
        assert _mm(arc.center.y) == pytest.approx(0.0, abs=1e-6)
        assert _mm(arc.radius) == pytest.approx(5.0, abs=1e-6)
        assert arc.start_angle == pytest.approx(math.pi, abs=1e-9)
        assert arc.sweep_angle == pytest.approx(math.pi, abs=1e-9)
        mid = arc.point_at(0.5)
        assert _mm(mid.x) == pytest.approx(5.0, abs=1e-6)
        assert _mm(mid.y) == pytest.approx(-5.0, abs=1e-6)

        # The chord is (0, 0) to (10, 0). Each end is one line's SketchPoint.
        at_start = _endpoint_near(lines, 0.0, 0.0)
        at_end = _endpoint_near(lines, 10.0, 0.0)
        assert len(at_start) == 1
        assert len(at_end) == 1
        assert _mm(arc.start_point.x) == pytest.approx(_mm(at_start[0].x), abs=1e-6)
        assert _mm(arc.start_point.y) == pytest.approx(_mm(at_start[0].y), abs=1e-6)
        assert _mm(arc.end_point.x) == pytest.approx(_mm(at_end[0].x), abs=1e-6)
        assert _mm(arc.end_point.y) == pytest.approx(_mm(at_end[0].y), abs=1e-6)
        # Sketch.arc does not take endpoint points, so the arc ends are
        # computed Point2D values, not those SketchPoints. The loop
        # finder joins by distance: _TOL_M is 1e-9 m, not point identity.
        assert _TOL_M == 1e-9
        assert arc.start_point is not at_start[0]
        assert arc.end_point is not at_end[0]
        faces = classify_sketch_profile(sketch, feature='square')
        assert len(faces) == 1
        assert faces[0].holes == ()
        kinds = [segment[0] for segment in faces[0].outer.segments]
        assert kinds.count('arc') == 1
        assert kinds.count('line') == 3


class TestSagitta:
    def test_a_bulge_flatter_than_the_merge_tolerance_is_a_line(self, tmp_path):
        """Sagitta ``|b|·chord/2`` at or under 1e-6 mm is a line.

        Chord 10 mm and bulge 1e-7: sagitta is 5e-7 mm. Bulge 1e-6 on
        the same chord leaves the chord by 5e-6 mm and stays an arc.
        """
        flat = _new(4)
        flat.modelspace().add_lwpolyline(
            [(0, 0, 1e-7), (10, 0, 0)], format='xyb')
        sketch, _report = sketch_from_dxf(_save(flat, tmp_path, 'flat.dxf'))
        assert _arcs(sketch) == []
        assert len(_lines(sketch)) == 1
        assert _mm(_lines(sketch)[0].length) == pytest.approx(10.0, abs=1e-6)

        bowed = _new(4)
        bowed.modelspace().add_lwpolyline(
            [(0, 0, 1e-6), (10, 0, 0)], format='xyb')
        sketch, _report = sketch_from_dxf(_save(bowed, tmp_path, 'bowed.dxf'))
        assert len(_arcs(sketch)) == 1
        assert _lines(sketch) == []


class TestFlattenedZ:
    def test_negative_z_extrusion_of_elevation_3_is_z_mm_minus_3(self, tmp_path):
        doc = _new(4)
        pline = doc.modelspace().add_lwpolyline(
            [(0, 0), (10, 0), (10, 10), (0, 10)],
            format='xy',
            close=True,
        )
        pline.dxf.elevation = 3
        pline.dxf.extrusion = (0, 0, -1)
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter('always')
            _sketch, report = sketch_from_dxf(_save(doc, tmp_path))
        assert report.flattened_z == (('LWPOLYLINE', 1, -3.0),)
        assert not any(
            issubclass(item.category, DxfFlattenedZWarning) for item in caught
        )

    def test_two_distinct_z_values_warn_and_are_both_reported(self, tmp_path):
        doc = _new(4)
        msp = doc.modelspace()
        msp.add_line((0, 0, 0), (10, 0, 0))
        msp.add_line((0, 5, 4), (10, 5, 4))
        with pytest.warns(DxfFlattenedZWarning, match='2 distinct Z'):
            _sketch, report = sketch_from_dxf(_save(doc, tmp_path))
        assert report.imported == {'LINE': 2}
        assert report.flattened_z == (('LINE', 1, 0.0), ('LINE', 1, 4.0))


class TestEllipse:
    def test_a_full_ellipse_rotated_30_degrees_stays_in_wcs(self, tmp_path):
        doc = _new(4)
        angle = math.radians(30.0)
        major = (4.0 * math.cos(angle), 4.0 * math.sin(angle), 0.0)
        ellipse = doc.modelspace().add_ellipse((10, 0), major_axis=major, ratio=0.5)
        ellipse.dxf.extrusion = (0, 0, -1)
        sketch, report = sketch_from_dxf(_save(doc, tmp_path))
        assert report.imported == {'ELLIPSE': 1}
        assert report.skipped == {}
        found = _ellipses(sketch)
        assert len(found) == 1
        # −Z must not mirror the WCS centre through OCS.
        assert _mm(found[0].center.x) == pytest.approx(10.0, abs=1e-6)
        assert _mm(found[0].center.y) == pytest.approx(0.0, abs=1e-6)
        assert _mm(found[0].semi_major) == pytest.approx(4.0, abs=1e-6)
        assert _mm(found[0].semi_minor) == pytest.approx(2.0, abs=1e-6)
        assert found[0].angle_rad == pytest.approx(angle, abs=1e-9)

    def test_a_partial_ellipse_is_unsupported(self, tmp_path):
        doc = _new(4)
        msp = doc.modelspace()
        _keeper(msp)
        ellipse = msp.add_ellipse((10, 0), major_axis=(4, 0, 0), ratio=0.5)
        ellipse.dxf.start_param = 0.0
        ellipse.dxf.end_param = math.pi
        sketch, report = sketch_from_dxf(_save(doc, tmp_path))
        assert report.imported == {'LINE': 1}
        assert report.skipped[('ELLIPSE', 'ellipse_unsupported')] == 1
        assert _ellipses(sketch) == []

    def test_an_ellipse_off_the_z_axis_is_not_in_plane(self, tmp_path):
        doc = _new(4)
        msp = doc.modelspace()
        _keeper(msp)
        ellipse = msp.add_ellipse((10, 0), major_axis=(4, 0, 0), ratio=0.5)
        ellipse.dxf.extrusion = (1, 0, 0)
        sketch, report = sketch_from_dxf(_save(doc, tmp_path))
        assert report.imported == {'LINE': 1}
        assert report.skipped[('ELLIPSE', 'not_in_plane')] == 1
        assert _ellipses(sketch) == []

    def test_a_partial_ellipse_is_refused_when_strict(self, tmp_path):
        doc = _new(4)
        ellipse = doc.modelspace().add_ellipse(
            (10, 0), major_axis=(4, 0, 0), ratio=0.5)
        ellipse.dxf.start_param = 0.0
        ellipse.dxf.end_param = math.pi
        with pytest.raises(DxfImportError) as raised:
            sketch_from_dxf(_save(doc, tmp_path), strict=True)
        assert raised.value.code == 'unsupported_entity'
        assert 'ELLIPSE' in str(raised.value)

    def test_an_ellipse_off_the_z_axis_is_refused_when_strict(self, tmp_path):
        doc = _new(4)
        ellipse = doc.modelspace().add_ellipse(
            (10, 0), major_axis=(4, 0, 0), ratio=0.5)
        ellipse.dxf.extrusion = (1, 0, 0)
        with pytest.raises(DxfImportError) as raised:
            sketch_from_dxf(_save(doc, tmp_path), strict=True)
        assert raised.value.code == 'not_planar'
        assert 'ELLIPSE' in str(raised.value)

    def test_strict_still_skips_a_degenerate_ellipse(self, tmp_path):
        """A degenerate ellipse is counted, including when strict is set.

        That is the same rule as a zero-radius circle or arc: the
        ``zero`` tag increments ``skipped`` and does not raise.
        """
        doc = _new(4)
        msp = doc.modelspace()
        _keeper(msp)
        msp.add_ellipse((1, 1), major_axis=(1e-9, 0, 0), ratio=0.5)
        sketch, report = sketch_from_dxf(_save(doc, tmp_path), strict=True)
        assert report.imported == {'LINE': 1}
        assert report.skipped == {('ELLIPSE', 'degenerate'): 1}
        assert _ellipses(sketch) == []


class TestSpatialPolyline:
    def test_a_polyface_uses_the_3d_skip_key(self, tmp_path):
        doc = _new(4)
        msp = doc.modelspace()
        _keeper(msp)
        msp.add_polyface()
        sketch, report = sketch_from_dxf(_save(doc, tmp_path))
        assert report.imported == {'LINE': 1}
        assert report.skipped[('POLYLINE', '3d')] == 1
        assert len(_lines(sketch)) == 1


class TestAxisTolerance:
    def test_a_normalised_extrusion_inside_1e_12_stays_in_plane(self, tmp_path):
        doc = _new(4)
        circle = doc.modelspace().add_circle((0, 0), 2)
        circle.dxf.extrusion = (1e-15, 0, 1)
        sketch, report = sketch_from_dxf(_save(doc, tmp_path, 'near.dxf'))
        assert report.imported == {'CIRCLE': 1}
        assert report.skipped == {}
        assert len(_circles(sketch)) == 1

        tilted = _new(4)
        msp = tilted.modelspace()
        _keeper(msp)
        circle = msp.add_circle((0, 0), 2)
        circle.dxf.extrusion = (1e-9, 0, 1)
        sketch, report = sketch_from_dxf(_save(tilted, tmp_path, 'tilt.dxf'))
        assert report.imported == {'LINE': 1}
        assert report.skipped == {('CIRCLE', 'not_in_plane'): 1}
        assert _circles(sketch) == []
