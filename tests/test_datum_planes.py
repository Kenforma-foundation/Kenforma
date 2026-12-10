"""Angled datum planes. Plain tier: no OpenCASCADE."""

from __future__ import annotations

import ast
import math
from pathlib import Path

import pytest

from kenforma.geometry.datum_plane import PlaneConstructionError
from kenforma.geometry.edge import EdgeFrame
from kenforma.geometry.hashing import GEOMETRY_HASH_VERSION, _value
from kenforma.geometry.rounding_reach import _xy_cap_host, feature_extent
from kenforma.geometry._propagation import _extrude_axial_span
from kenforma.part import Part
from kenforma.units import UnitSystem, degree, mm, meter


def _part():
    return Part(units=UnitSystem(length=mm, angle=degree))


def _close(a, b, tol=1e-9):
    assert len(a) == len(b)
    for left, right in zip(a, b):
        assert left == pytest.approx(right, abs=tol)


def test_zero_about_z_and_thirty_degrees():
    part = _part()
    zero = part.plane_through_axis(part.axis.Z, 0 * degree, name='Z0')
    assert zero.placement == 'through_axis'
    _close(zero.frame.origin, (0, 0, 0))
    _close(zero.frame.ax_x, (1, 0, 0))
    _close(zero.frame.ax_y, (0, 0, 1))
    _close(zero.frame.normal, (0, -1, 0))
    assert abs(sum(zero.frame.ax_x[i] * zero.frame.ax_y[i]
                   for i in range(3))) < 1e-12
    # right-handed
    from kenforma.geometry.datum_plane import _cross
    _close(_cross(zero.frame.ax_x, zero.frame.ax_y), zero.frame.normal)

    tilted = part.plane_through_axis(part.axis.Z, 30 * degree, name='Z30')
    _close(tilted.frame.normal, (0.5, -math.sqrt(3) / 2, 0), tol=1e-12)
    _close(tilted.frame.ax_y, (0, 0, 1))


def test_zero_about_x():
    part = _part()
    plane = part.plane_through_axis(part.axis.X, 0 * degree, name='X0')
    _close(plane.frame.ax_x, (0, 1, 0))
    _close(plane.frame.ax_y, (1, 0, 0))
    _close(plane.frame.normal, (0, 0, -1))


def test_near_x_pair_shares_normal_and_band_keeps_plus_x():
    part = _part()

    class _Axis:
        def __init__(self, direction):
            self.direction = direction
            self.kind = 'line'
            self.point = (0.0, 0.0, 0.0)

    # ReferenceAxis path is the public one; a direction tuple on a
    # stand-in is not. Build through the axis object the constructor
    # accepts by using plane_through_axis's named-edge form only when
    # the direction is a unit vector on an EdgeFrame.
    plus = part.plane_through_axis(
        EdgeFrame(kind='line', point=(0, 0, 0), direction=(1, 1e-13, 0)),
        0 * degree, name='NearPlus')
    minus = part.plane_through_axis(
        EdgeFrame(kind='line', point=(0, 0, 0), direction=(1, -1e-13, 0)),
        0 * degree, name='NearMinus')
    _close(plus.frame.normal, (0, 0, -1))
    _close(minus.frame.normal, (0, 0, -1))
    _close(plus.frame.normal, minus.frame.normal)

    lateral = math.sqrt(1.0 - 0.89 ** 2)
    kept = part.plane_through_axis(
        EdgeFrame(kind='line', point=(0, 0, 0),
                  direction=(0.89, lateral, 0)),
        0 * degree, name='Band')
    # +X projected perpendicular to the axis, not +Y.
    assert kept.frame.ax_x[0] == pytest.approx(lateral, abs=1e-12)
    assert kept.frame.ax_x[1] == pytest.approx(-0.89, abs=1e-12)


def test_named_errors_and_bare_angle():
    part = _part()
    with pytest.raises(TypeError):
        part.plane_through_axis(part.axis.Z, 30, name='Bare')
    with pytest.raises(PlaneConstructionError) as caught:
        part.plane_through_axis(
            EdgeFrame(kind='line', point=(0, 0, 0), direction=(0, 0, 0)),
            0 * degree, name='Zero')
    assert caught.value.code == 'zero_axis'
    with pytest.raises(PlaneConstructionError) as caught:
        part.plane_through_axis(
            EdgeFrame(kind='circle', point=(0, 0, 0), direction=None),
            0 * degree, name='Circ')
    assert caught.value.code == 'not_a_line'
    with pytest.raises(PlaneConstructionError) as caught:
        part.plane_through_axis(
            part.axis.Z, 0 * degree, name='Off',
            origin=(0 * mm, 2e-6 * mm, 0 * mm))
    # 2e-6 mm = 2e-9 m, past 1e-9 m.
    assert caught.value.code == 'point_off_axis'
    with pytest.raises(PlaneConstructionError) as caught:
        part.plane_through_axis(part.axis.Z, 0 * degree, name='XY_plane')
    assert caught.value.code == 'duplicate_name'


def test_through_points_tolerances():
    part = _part()
    with pytest.raises(PlaneConstructionError) as caught:
        part.plane_through_points(
            (0 * meter, 0 * meter, 0 * meter),
            (5e-10 * meter, 0 * meter, 0 * meter),
            (0 * meter, 1 * meter, 0 * meter),
            name='Close')
    assert caught.value.code == 'coincident_points'
    ok = part.plane_through_points(
        (0 * meter, 0 * meter, 0 * meter),
        (1e-8 * meter, 0 * meter, 0 * meter),
        (0 * meter, 1 * meter, 0 * meter),
        name='Far')
    assert ok.placement == 'through_points'
    with pytest.raises(PlaneConstructionError) as caught:
        part.plane_through_points(
            (0 * meter, 0 * meter, 0 * meter),
            (1 * meter, 0 * meter, 0 * meter),
            (2 * meter, 1e-15 * meter, 0 * meter),
            name='Line')
    assert caught.value.code == 'collinear_points'
    square = part.plane_through_points(
        (0 * meter, 0 * meter, 0 * meter),
        (1 * meter, 0 * meter, 0 * meter),
        (1 * meter, 1 * meter, 0 * meter),
        name='Square')
    assert square.placement == 'through_points'


def test_normal_to_curve_frames():
    part = _part()

    @part.sketch(part.XY_plane)
    def along_x(sk):
        a = sk.point(0 * mm, 0 * mm)
        b = sk.point(10 * mm, 0 * mm)
        sk.line(a, b, name='L')
        return sk

    sketch = along_x()
    line = sketch._lines['L']
    mid = part.plane_normal_to_curve(line, 0.5, name='Mid')
    _close(mid.frame.normal, (1, 0, 0))
    _close(mid.frame.origin, (0.005, 0, 0))
    assert mid.placement == 'normal_to_curve'

    @part.sketch(part.XY_plane)
    def off_x(sk):
        a = sk.point(0 * mm, 0 * mm)
        b = sk.point(math.cos(math.radians(3)) * mm,
                     math.sin(math.radians(3)) * mm)
        sk.line(a, b, name='L')
        return sk

    tilted = off_x()._lines['L']
    plane = part.plane_normal_to_curve(tilted, 0.0, name='Tilt')
    angle = math.degrees(math.acos(max(-1.0, min(1.0, plane.frame.normal[0]))))
    assert angle == pytest.approx(3.0, abs=1e-6)
    assert abs(plane.frame.normal[0] - 1.0) > 1e-4

    @part.sketch(part.XY_plane)
    def plus_y(sk):
        a = sk.point(0 * mm, 0 * mm)
        b = sk.point(0 * mm, 10 * mm)
        sk.line(a, b, name='L')
        return sk

    plus = part.plane_normal_to_curve(plus_y()._lines['L'], 0.5, name='PlusY')
    _close(plus.frame.normal, (0, 1, 0))
    _close(plus.frame.ax_x, (-1, 0, 0))
    _close(plus.frame.ax_y, (0, 0, 1))

    @part.sketch(part.XY_plane)
    def minus_y(sk):
        a = sk.point(0 * mm, 0 * mm)
        b = sk.point(0 * mm, -10 * mm)
        sk.line(a, b, name='L')
        return sk

    minus = part.plane_normal_to_curve(minus_y()._lines['L'], 0.5, name='MinusY')
    _close(minus.frame.normal, (0, -1, 0))
    _close(minus.frame.ax_x, (1, 0, 0))
    _close(minus.frame.ax_y, (0, 0, 1))


def test_hash_snap_and_equal_frames():
    assert GEOMETRY_HASH_VERSION == 1
    part = _part()
    via_axis = part.plane_through_axis(part.axis.Z, 90 * degree, name='A')
    via_points = part.plane_through_points(
        (0 * meter, 0 * meter, 0 * meter),
        (0 * meter, 1 * meter, 0 * meter),
        (0 * meter, 0 * meter, 1 * meter),
        name='B')
    expected = 'plane:YZ@0|o=0,0,0|x=0,1,0|y=0,0,1|n=1,0,0'
    assert _value(via_axis, where='plane') == expected
    assert _value(via_points, where='plane') == expected

    edge = EdgeFrame(kind='line', point=(0.1, 0.1, 0.0), direction=(0, 0, 1))
    edged = part.plane_through_axis(edge, 45 * degree, name='E')
    pointed = part.plane_through_points(
        (0.1 * meter, 0.1 * meter, 0 * meter),
        (0.2 * meter, 0.2 * meter, 0 * meter),
        (0.1 * meter, 0.1 * meter, 1 * meter),
        name='P')
    pinned = ('plane:XY@0|o=0.1,0.1,0'
              '|x=0.707106781187,0.707106781187,0'
              '|y=0,0,1'
              '|n=0.707106781187,-0.707106781187,0')
    assert _value(edged, where='plane') == pinned
    assert _value(pointed, where='plane') == pinned
    # Untagged planes stay on the old text.
    assert _value(part.XY_plane, where='plane') == 'plane:XY@0'


def test_enum_readers_on_the_thirty_degree_block():
    part = _part()
    plane = part.plane_through_axis(part.axis.Z, 30 * degree, name='Datum')

    @part.sketch(plane)
    def square(sk):
        sk.polyline([
            (0 * mm, 0 * mm),
            (10 * mm, 0 * mm),
            (10 * mm, 10 * mm),
            (0 * mm, 10 * mm),
        ])
        return sk

    sketch = square()
    node = part.extrude(sketch, depth=20 * mm, direction='-Y', name='Block')
    assert _extrude_axial_span(node, part) is None
    box = feature_extent(part, node, {sketch.name: sketch})
    assert box is not None
    mm_box = tuple(v * 1000.0 for v in box)
    # (xmin, ymin, xmax, ymax, zmin, zmax) versus
    # (0, -17.3205, 0)–(18.6603, 5, 10) mm.
    assert mm_box[0] == pytest.approx(0.0, abs=0.01)
    assert mm_box[1] == pytest.approx(-17.3205, abs=0.01)
    assert mm_box[2] == pytest.approx(18.6603, abs=0.01)
    assert mm_box[3] == pytest.approx(5.0, abs=0.01)
    assert mm_box[4] == pytest.approx(0.0, abs=0.01)
    assert mm_box[5] == pytest.approx(10.0, abs=0.01)
    assert _xy_cap_host(part, node, {sketch.name: sketch}) is False


def test_step_imports_wrap_loft_error_inside_functions():
    from kenforma.geometry.format_spec import (
        step_export_paths, step_export_source,
    )
    for path in step_export_paths():
        tree = ast.parse(path.read_text(encoding='utf-8'), filename=str(path))
        for node in tree.body:
            if isinstance(node, ast.ImportFrom) and node.module:
                assert 'wrap_sketch' not in node.module
            if isinstance(node, ast.Import):
                for alias in node.names:
                    assert 'wrap_sketch' not in alias.name
    source = step_export_source()
    assert 'BRepBuilderAPI_Sewing(1e-6)' in source
    assert 'BuildCurves3d(edge, 1e-7)' in source
    assert 'BRepOffsetAPI_ThruSections(False, ruled)' in source
    assert 'BRepOffsetAPI_ThruSections(True, ruled)' in source
    # Contact off, correction on: Add(wire, False, True).
    assert 'maker.Add(wire, False, True)' in source


def test_offset_plane_of_a_datum_carries_the_shifted_frame():
    from kenforma.export.step import FeatureEvaluator
    from kenforma.part import Material

    part = Part(
        name='pad',
        units=UnitSystem(length=mm, angle=degree),
        material=Material.aluminum(),
    )
    tilt = part.plane_through_axis(part.axis.Z, 30 * degree, name='Tilt')
    lifted = part.offset_plane(tilt, 10 * mm, name='Lifted')
    n = tilt.frame.normal
    _close(lifted.frame.origin, tuple(
        tilt.frame.origin[i] + 0.010 * n[i] for i in range(3)))
    assert lifted.frame.ax_x == tilt.frame.ax_x
    assert lifted.frame.ax_y == tilt.frame.ax_y
    assert lifted.frame.normal == tilt.frame.normal
    assert lifted.offset == pytest.approx(tilt.offset + 0.010)
    assert lifted.placement == tilt.placement
    assert any(plane.name == 'Lifted' for plane in part.datum_planes)
    flipped = part.offset_plane(tilt, 10 * mm, name='Flipped', flip=True)
    assert flipped.frame == lifted.frame
    origin_mm = FeatureEvaluator._project_to_3d(lifted, 0, 0)
    _close(origin_mm, tuple(c * 1000.0 for c in lifted.frame.origin))
    other = part.offset_plane(
        part.plane_through_axis(part.axis.Z, 45 * degree, name='Tilt45'),
        10 * mm, name='Lifted45')
    assert _value(lifted, where='plane') != _value(other, where='plane')

    @part.sketch(part.XY_plane, name='sq')
    def square(sk):
        sk.polyline([
            (0 * mm, 0 * mm), (20 * mm, 0 * mm),
            (20 * mm, 20 * mm), (0 * mm, 20 * mm),
        ])
        return sk

    part.extrude(square(), depth=8 * mm, name='Boss')
    face = part.plane_from_face('Boss.top')
    off_face = part.offset_plane(face, 3 * mm, name='Above')
    assert off_face.frame is None
    assert off_face.offset == pytest.approx(0.003)
    assert all(plane.name != 'Above' for plane in part.datum_planes)
