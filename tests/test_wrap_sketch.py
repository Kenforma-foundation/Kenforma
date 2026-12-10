"""Wrapped sections and loft refusals. Plain tier: no OpenCASCADE edge."""

from __future__ import annotations

import ast
import math
from pathlib import Path

import pytest

from kenforma.geometry.face_frame import FaceFrame
from kenforma.geometry.hashing import _value
from kenforma.geometry.wrap_sketch import (
    WrapLoftError,
    WrapSketchError,
    chart_point,
    chart_segment_length,
    cone_radius,
    cylinder_chord_length,
    cylinder_sagitta,
    cylinder_segments_for_sag,
    world_newell,
)
from kenforma.part import Part
from kenforma.units import UnitSystem, degree, mm, meter


def _part():
    return Part(units=UnitSystem(length=mm, angle=degree))


HOUSE = [
    (-5 * mm, 0 * mm),
    (5 * mm, 0 * mm),
    (5 * mm, 15 * mm),
    (0 * mm, 20 * mm),
    (-5 * mm, 15 * mm),
]


def _house(part, plane, name):
    @part.sketch(plane, name=name)
    def profile(sk):
        sk.polyline(HOUSE, name='house')
        return sk
    return profile()


def test_module_builds_no_occ_edge():
    source = Path('kenforma/geometry/wrap_sketch.py').read_text(encoding='utf-8')
    tree = ast.parse(source)
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module:
            assert not node.module.startswith('OCC')
        if isinstance(node, ast.Import):
            for alias in node.names:
                assert not alias.name.startswith('OCC')
    assert 'Geom2dAPI_Interpolate' not in source
    assert 'BRepBuilderAPI' not in source


def test_cylinder_lengths_are_not_chords():
    radius = 0.050
    delta_s = 0.020
    length = chart_segment_length(
        surface='cylinder', radius=radius, half_angle=None,
        s0=0.0, z0=0.0, s1=delta_s, z1=0.0)
    assert length * 1000.0 == pytest.approx(20.0, abs=1e-9)
    assert cylinder_chord_length(radius, delta_s) * 1000.0 == pytest.approx(
        19.866933, abs=5e-7)
    assert cylinder_sagitta(radius, delta_s) * 1000.0 == pytest.approx(
        0.996671, abs=5e-7)
    axial = chart_segment_length(
        surface='cylinder', radius=radius, half_angle=None,
        s0=0.0, z0=0.0, s1=0.0, z1=0.015)
    assert axial * 1000.0 == pytest.approx(15.0, abs=1e-9)
    helix = chart_segment_length(
        surface='cylinder', radius=radius, half_angle=None,
        s0=0.0, z0=0.0, s1=0.020, z1=0.015)
    assert helix == pytest.approx(math.hypot(0.020, 0.015), abs=1e-12)
    point = chart_point(
        surface='cylinder', radius=radius, half_angle=None,
        axis=(0, 0, 1), origin=(0, 0, 0), s=0.010, z=0.0)
    assert math.hypot(point[0], point[1]) == pytest.approx(radius, abs=1e-12)
    n = cylinder_segments_for_sag(radius, delta_s, 1e-6)
    assert n >= 2
    assert cylinder_sagitta(radius, delta_s / n) <= 1e-6 + 1e-12


def test_cone_chart_pins():
    alpha = math.radians(10.0)
    radius = cone_radius(0.050, alpha, 0.010)
    assert radius * 1000.0 == pytest.approx(51.763270, abs=5e-7)
    arc = chart_segment_length(
        surface='cone', radius=0.050, half_angle=alpha,
        s0=0.0, z0=0.010, s1=0.020, z1=0.010)
    assert arc * 1000.0 == pytest.approx(20.000000, abs=5e-7)
    wrong = radius * (0.020 / 0.050)
    assert wrong * 1000.0 == pytest.approx(20.705308, abs=5e-7)
    chord = cylinder_chord_length(radius, 0.020)
    assert chord * 1000.0 == pytest.approx(19.875828, abs=5e-7)

    constant_s = chart_segment_length(
        surface='cone', radius=0.050, half_angle=alpha,
        s0=0.020, z0=0.0, s1=0.020, z1=0.030)
    assert constant_s * 1000.0 == pytest.approx(30.529180, abs=5e-7)
    generator = 0.030 / math.cos(alpha)
    assert generator * 1000.0 == pytest.approx(30.462798, abs=5e-7)
    assert abs(constant_s - generator) * 1000.0 == pytest.approx(0.0664, abs=5e-4)

    mixed = chart_segment_length(
        surface='cone', radius=0.050, half_angle=alpha,
        s0=0.005, z0=0.015, s1=0.0, z1=0.020)
    assert mixed * 1000.0 == pytest.approx(7.155114, abs=5e-7)


def test_wrap_registration_and_hash_has_no_points():
    part = _part()
    sketch = _house(part, part.XY_plane, 'House')
    section = part.wrap_section(
        sketch, radius=50 * mm, name='Wrap')
    assert section.surface == 'cylinder'
    assert section.half_angle is None
    assert section.radius == pytest.approx(0.050)
    node = part._feature_index['Wrap']
    assert node.kind == 'wrapped_section'
    assert 'points' not in node.params
    assert node.params['sketch'] == 'House'
    text = _value(section, where='wrap')
    assert 'wrapped:cylinder' in text
    assert '-0.005' not in text
    with pytest.raises(WrapSketchError) as caught:
        part.wrap_section(sketch, radius=0 * mm, name='Nope')
    assert caught.value.code == 'non_positive_radius'
    with pytest.raises(WrapSketchError) as caught:
        part.wrap_section(sketch, radius=10 * mm, name='House')
    assert caught.value.code == 'duplicate_name'


def test_cone_carrier_apex_conversion_and_axis():
    alpha = math.radians(10.0)
    # r_ref = 50 mm at the world origin. Apex is r/tan(α) below it.
    apex_m = -0.050 / math.tan(alpha)
    attrs = {
        'kind': 'cone',
        'apex': (0.0, 0.0, apex_m * 1000.0),
        'axis': (0.0, 0.0, 1.0),
        'half_angle': alpha,
        'carrier': 'Cone.lateral',
    }
    part = _part()
    sketch = _house(part, part.XY_plane, 'House')
    section = part.wrap_section(sketch, carrier=attrs, name='ConeWrap')
    assert section.surface == 'cone'
    assert section.radius == pytest.approx(0.050, abs=1e-9)
    assert section.half_angle == pytest.approx(alpha)
    assert section.carrier == 'Cone.lateral'
    assert section.origin[2] == pytest.approx(0.0, abs=1e-12)

    frame = FaceFrame(
        kind='cylinder', point=(0.0, 0.0, 0.0),
        axis=(0.0, 0.0, 1.0), radius=0.040)
    cyl = part.wrap_section(
        sketch, radius=50 * mm, carrier=frame, name='CylWrap')
    assert cyl.surface == 'cylinder'
    assert cyl.radius == pytest.approx(0.050)

    with pytest.raises(WrapSketchError) as caught:
        part.wrap_section(
            sketch, radius=50 * mm, carrier=frame,
            axis=part.axis.X, name='Disagree')
    assert caught.value.code == 'axis_disagrees'

    with pytest.raises(WrapSketchError) as caught:
        part.wrap_section(
            sketch, carrier={'kind': 'plane', 'point': (0, 0, 0)},
            name='PlaneCarrier')
    assert caught.value.code == 'carrier_kind'


def test_refusals_quote_the_sentences():
    part = _part()
    sketch = _house(part, part.XY_plane, 'House')
    wrapped = part.wrap_section(sketch, radius=40 * mm, name='Inner')

    cases = (
        ('Boss', 'extrude',
         lambda: part.extrude(wrapped, depth=10 * mm, name='Boss')),
        ('Cut', 'cut_extrude',
         lambda: part.cut_extrude(wrapped, depth=10 * mm, name='Cut')),
        ('Rev', 'revolve', lambda: part.revolve(wrapped, name='Rev')),
        ('CRev', 'cut_revolve',
         lambda: part.cut_revolve(wrapped, name='CRev')),
        ('Sw', 'sweep',
         lambda: part.sweep(wrapped, spine=sketch, name='Sw')),
        ('CSw', 'cut_sweep',
         lambda: part.cut_sweep(wrapped, sketch, length=10 * mm, name='CSw')),
    )
    for feature, verb, call in cases:
        with pytest.raises(WrapLoftError) as caught:
            call()
        assert str(caught.value) == (
            f"'{feature}': sketch 'House' is a wrapped section; {verb} "
            f"needs a planar profile. Loft wrapped sections instead.")


def test_refused_wrapped_extrude_keeps_boss1():
    part = _part()
    sketch = _house(part, part.XY_plane, 'House')
    wrapped = part.wrap_section(sketch, radius=40 * mm, name='Inner')
    with pytest.raises(WrapLoftError) as caught:
        part.extrude(wrapped, depth=10 * mm)
    assert str(caught.value).startswith("'Boss1':")
    plain = _house(part, part.XY_plane, 'Plain')
    assert part.extrude(plain, depth=10 * mm).name == 'Boss1'

    @part.sketch(part.XY_plane, name='Circle')
    def circle(sk):
        sk.circle(sk.point(0 * mm, 0 * mm), radius=5 * mm)
        return sk

    circ = circle()
    circ_wrap = part.wrap_section(circ, radius=40 * mm, name='CircWrap')
    with pytest.raises(WrapLoftError) as caught:
        part.loft(circ_wrap, wrapped, name='Bad')
    assert caught.value.code == 'profile_kind'
    assert str(caught.value) == (
        "'Bad': sketch 'Circle' is a wrapped section whose profile "
        "is not a closed polyline or a closed line loop.")

    outer = part.wrap_section(
        _house(part, part.XY_plane, 'House2'), radius=80 * mm, name='Outer')
    with pytest.raises(WrapLoftError) as caught:
        part.loft(wrapped, outer, guides=sketch, name='Guided')
    assert caught.value.code is None
    assert str(caught.value) == (
        "'Guided': a wrapped section does not take guides= in this "
        "unit. Remove guides= from 'Guided'.")


def test_wrap_section_refuses_a_spline():
    """A curve_points spline is refused at wrap, not built as a polyline."""
    part = _part()

    @part.sketch(part.XY_plane, name='wrapped')
    def profile(sk):
        sk.curve_points(
            [(-5 * mm, 0 * mm), (5 * mm, 0 * mm), (0 * mm, 15 * mm)],
            closed=True, name='c')
        return sk

    sketch = profile()
    with pytest.raises(ValueError) as caught:
        part.wrap_section(sketch, radius=40 * mm, name='SplineWrap')
    assert str(caught.value) == (
        "wrap_section got sketch 'wrapped', which holds "
        "curve_points 'c'. A wrapped section does not take a "
        "curve_points spline until the spline-wrap follow-up."
    )
    assert 'SplineWrap' not in part._feature_index


def test_vertex_count_and_world_winding():
    part = _part()
    inner = part.wrap_section(
        _house(part, part.XY_plane, 'A'), radius=40 * mm, name='Awrap')
    short = [
        (-5 * mm, 0 * mm), (5 * mm, 0 * mm), (0 * mm, 10 * mm),
    ]

    @part.sketch(part.XY_plane, name='Tri')
    def tri(sk):
        sk.polyline(short)
        return sk

    tri_wrap = part.wrap_section(tri(), radius=60 * mm, name='TriWrap')
    with pytest.raises(WrapLoftError) as caught:
        part.loft(inner, tri_wrap, name='Count')
    assert caught.value.code == 'vertex_count'
    assert str(caught.value).startswith("'Count': loft sections have 5 and 3")

    # Same house, shifted in s so the section sits at θ = 90°.
    radius = 60 * mm
    shift = (60.0 * math.pi / 2.0) * mm
    moved = [(s + shift, z) for s, z in HOUSE]

    @part.sketch(part.XY_plane, name='Shifted')
    def shifted(sk):
        sk.polyline(moved)
        return sk

    side = part.wrap_section(shifted(), radius=radius, name='Side')
    xz = part.offset_plane(part.XZ_plane, offset=40 * mm, name='XZ40')
    planar = _house(part, xz, 'Flat')
    with pytest.raises(WrapLoftError) as caught:
        part.loft(planar, side, name='Wind')
    assert caught.value.code == 'winding'
    assert str(caught.value) == (
        "'Wind': loft sections 'Flat' and 'Shifted' wind opposite "
        "ways. Every section needs the same start vertex and the "
        "same winding.")

    # The r = 60 mm station's Newell · (+Y) is the figure the spec pins.
    from kenforma.geometry.wrap_sketch import profile_vertices, section_chart_point
    stored = part._feature_index['Shifted'].params['sketch']
    points = [
        section_chart_point(side, s, z)
        for s, z in profile_vertices(stored)]
    ny = world_newell(points)[1]
    assert ny * 1e6 == pytest.approx(174.798, abs=0.001)
