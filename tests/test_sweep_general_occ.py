"""
tests/test_sweep_general_occ.py
===============================
Phase-2 OCC solids for TJ-T6 general sweep.

These go through ``Part.sweep`` / ``Part.helix`` / ``Part.polyline_path``
and ``FeatureEvaluator``. The circle block's ``Add(wire, False, True)``
is not this file.
"""

from __future__ import annotations

import math

import pytest

pytestmark = pytest.mark.occ

pytest.importorskip('OCC.Core', reason='pythonocc-core required')

from kenforma.export.step import (  # noqa: E402
    FeatureBuildError,
    FeatureEvaluator,
    SweepProfileFarFromPath,
    SweepProfileHasHole,
    SweepProfileNotClosed,
    SweepSelfIntersection,
)
from kenforma.geometry.sweep_path import (  # noqa: E402
    HELIX_NORMAL_VOLUME_MM3,
    HELIX_NORMAL_VOLUME_TOL_MM3,
    ORIENTATION_MISMATCH,
    ORIENTATION_SAMPLE_CAP,
    POLYLINE_PATH_MM,
    POLYLINE_SQUARE_MM,
    TWIST_MULTI_EDGE,
    far_from_path_message,
    has_hole_message,
    helix_length,
    not_closed_message,
    orientation_postcheck_samples,
    polyline_fixture_volume_mm3,
    self_intersection_message,
    xz_helix_volume,
)
from kenforma.part import Material, Part  # noqa: E402
from kenforma.units import UnitSystem, degree, mm  # noqa: E402


def _part(name: str) -> Part:
    return Part(
        units=UnitSystem(length=mm, angle=degree),
        name=name,
        material=Material.aluminum(),
    )


def _unit(vector):
    length = math.sqrt(sum(component * component for component in vector))
    return tuple(component / length for component in vector)


def _cross(left, right):
    return (
        left[1] * right[2] - left[2] * right[1],
        left[2] * right[0] - left[0] * right[2],
        left[0] * right[1] - left[1] * right[0],
    )


def _normal_plane(part, origin_mm, tangent, name: str):
    tangent_hat = _unit(tangent)
    hint = (1.0, 0.0, 0.0) if abs(tangent_hat[0]) < 0.9 else (0.0, 1.0, 0.0)
    # In-plane projection of the hint — T × hint is perpendicular to
    # the hint, so it is not the cylinder radial on a +Z helix.
    proj = sum(hint[i] * tangent_hat[i] for i in range(3))
    radial = _unit(tuple(
        hint[i] - proj * tangent_hat[i] for i in range(3)))
    second = _cross(tangent_hat, radial)
    origin = tuple(float(component) * mm for component in origin_mm)
    along = tuple(
        (origin_mm[index] + radial[index]) * mm for index in range(3))
    up = tuple(
        (origin_mm[index] + second[index]) * mm for index in range(3))
    return part.plane_through_points(origin, along, up, name=name), radial, second


def _square_on(part, plane, name: str, half: float):
    @part.sketch(plane, name=name)
    def profile(sk):
        sk.polyline([
            ((-half) * mm, (-half) * mm),
            (half * mm, (-half) * mm),
            (half * mm, half * mm),
            ((-half) * mm, half * mm),
        ], name='outline')
        return sk
    return profile


def _rectangle_on(part, plane, name: str, half_u: float, half_v: float):
    @part.sketch(plane, name=name)
    def profile(sk):
        sk.polyline([
            ((-half_u) * mm, (-half_v) * mm),
            (half_u * mm, (-half_v) * mm),
            (half_u * mm, half_v * mm),
            ((-half_u) * mm, half_v * mm),
        ], name='outline')
        return sk
    return profile


def _evaluate(part):
    evaluator = FeatureEvaluator(part)
    compound, solids = evaluator.evaluate()
    shape = solids[0] if solids else compound
    return evaluator, shape


def _volume(shape) -> float:
    return FeatureEvaluator._solid_volume(shape)


def _assert_valid(shape):
    from OCC.Core.BRepAdaptor import BRepAdaptor_Surface
    from OCC.Core.BRepCheck import BRepCheck_Analyzer
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.BRepLProp import BRepLProp_SLProps
    from OCC.Core.GProp import GProp_GProps
    from OCC.Core.TopAbs import TopAbs_FACE, TopAbs_REVERSED
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopoDS import topods

    assert BRepCheck_Analyzer(shape).IsValid()
    props = GProp_GProps()
    brepgprop.VolumeProperties(shape, props)
    assert props.Mass() > 1e-6
    explorer = TopExp_Explorer(shape, TopAbs_FACE)
    saw = False
    while explorer.More():
        face = topods.Face(explorer.Current())
        surface = BRepAdaptor_Surface(face, True)
        mid_u = 0.5 * (surface.FirstUParameter() + surface.LastUParameter())
        mid_v = 0.5 * (surface.FirstVParameter() + surface.LastVParameter())
        sl = BRepLProp_SLProps(surface, mid_u, mid_v, 1, 1e-6)
        assert sl.IsNormalDefined()
        normal = sl.Normal()
        direction = (float(normal.X()), float(normal.Y()), float(normal.Z()))
        if face.Orientation() == TopAbs_REVERSED:
            direction = tuple(-component for component in direction)
        assert math.hypot(*direction) > 0.0
        saw = True
        explorer.Next()
    assert saw


def _centre_of_mass(shape):
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps

    props = GProp_GProps()
    brepgprop.VolumeProperties(shape, props)
    centre = props.CentreOfMass()
    return (float(centre.X()), float(centre.Y()), float(centre.Z()))


def _end_cap_long_axis(shape, target):
    from OCC.Core.BRepAdaptor import BRepAdaptor_Curve, BRepAdaptor_Surface
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GeomAbs import GeomAbs_Plane
    from OCC.Core.GProp import GProp_GProps
    from OCC.Core.TopAbs import TopAbs_EDGE, TopAbs_FACE, TopAbs_REVERSED
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopoDS import topods

    best = None
    explorer = TopExp_Explorer(shape, TopAbs_FACE)
    while explorer.More():
        face = topods.Face(explorer.Current())
        surface = BRepAdaptor_Surface(face)
        if surface.GetType() == GeomAbs_Plane:
            props = GProp_GProps()
            brepgprop.SurfaceProperties(face, props)
            centre = props.CentreOfMass()
            distance = math.dist(
                (centre.X(), centre.Y(), centre.Z()), target)
            if best is None or distance < best[0]:
                best = (distance, face)
        explorer.Next()
    assert best is not None
    face = best[1]
    surface = BRepAdaptor_Surface(face)
    direction = surface.Plane().Axis().Direction()
    normal = (direction.X(), direction.Y(), direction.Z())
    if face.Orientation() == TopAbs_REVERSED:
        normal = tuple(-component for component in normal)
    longest = 0.0
    long_axis = None
    edges = TopExp_Explorer(face, TopAbs_EDGE)
    while edges.More():
        edge = topods.Edge(edges.Current())
        curve = BRepAdaptor_Curve(edge)
        start = curve.Value(curve.FirstParameter())
        end = curve.Value(curve.LastParameter())
        delta = (
            end.X() - start.X(),
            end.Y() - start.Y(),
            end.Z() - start.Z(),
        )
        length = math.hypot(*delta)
        if length > longest:
            longest = length
            long_axis = delta
        edges.Next()
    assert long_axis is not None
    return normal, long_axis


def _angle_deg(left, right) -> float:
    cosine = abs(sum(left[i] * right[i] for i in range(3))) / (
        math.hypot(*left) * math.hypot(*right))
    cosine = min(1.0, max(0.0, cosine))
    return math.degrees(math.acos(cosine))


def _helix_part(hand: str = 'right', *, end_radius=None, name='Coil'):
    part = _part(f'helix_{hand}')
    kwargs = dict(
        radius=20 * mm, pitch=15 * mm, turns=2.0, hand=hand, name=name)
    if end_radius is not None:
        kwargs['end_radius'] = end_radius
    path = part.helix(**kwargs)
    return part, path


def test_asymmetric_helix_stays_radial():
    """10×4 rectangle. Default binormal keeps the long axis radial."""
    tangent = (0.0, 20.0, 15.0 / (2.0 * math.pi))
    radial = (1.0, 0.0, 0.0)
    end = (20.0, 0.0, 30.0)
    for hand in ('right', 'left'):
        part, path = _helix_part(hand)
        plane, _, _ = _normal_plane(
            part, (20.0, 0.0, 0.0), tangent, f'Normal{hand}')
        profile = _rectangle_on(part, plane, f'Rect{hand}', 5.0, 2.0)
        part.sweep(profile, path_feature=path, name='Coil')
        _evaluator, shape = _evaluate(part)
        _assert_valid(shape)
        normal, long_axis = _end_cap_long_axis(shape, end)
        assert _angle_deg(long_axis, radial) == pytest.approx(0.0, abs=0.5)
        assert _angle_deg(normal, tangent) == pytest.approx(0.0, abs=0.5)


def test_3d_polyline_path():
    part = _part('poly3d')
    points = tuple(
        tuple(coord * mm for coord in point) for point in POLYLINE_PATH_MM)
    path = part.polyline_path(points, name='Path')
    start = POLYLINE_PATH_MM[0]
    tangent = (
        POLYLINE_PATH_MM[1][0] - start[0],
        POLYLINE_PATH_MM[1][1] - start[1],
        POLYLINE_PATH_MM[1][2] - start[2],
    )
    plane, _, _ = _normal_plane(part, start, tangent, 'Normal')
    profile = _square_on(part, plane, 'Square', POLYLINE_SQUARE_MM / 2.0)
    part.sweep(profile, path_feature=path, name='Rail')
    _evaluator, shape = _evaluate(part)
    _assert_valid(shape)
    assert _volume(shape) == pytest.approx(
        polyline_fixture_volume_mm3(), abs=0.05)


def test_airfoil_twist_60():
    part = _part('airfoil')

    @part.sketch(part.XY_plane, name='airfoil')
    def airfoil(sk):
        sk.polyline([
            (8 * mm, 0 * mm),
            (-4 * mm, 2 * mm),
            (-4 * mm, -2 * mm),
        ], name='section')
        return sk

    part.sweep(
        airfoil, length=100 * mm, twist_rad=math.radians(60.0), name='Blade')
    _evaluator, shape = _evaluate(part)
    _assert_valid(shape)
    end_angle = _landmark_angle_at_z(shape, 100.0)
    mid_angle = _landmark_angle_at_z(shape, 50.0)
    assert end_angle == pytest.approx(60.0, abs=0.05)
    assert mid_angle == pytest.approx(30.0, abs=0.05)

    left = _part('airfoil_left')

    @left.sketch(left.XY_plane, name='airfoil')
    def left_airfoil(sk):
        sk.polyline([
            (8 * mm, 0 * mm),
            (-4 * mm, 2 * mm),
            (-4 * mm, -2 * mm),
        ], name='section')
        return sk

    left.sweep(
        left_airfoil, length=100 * mm, twist_rad=math.radians(-60.0),
        name='Blade')
    _, left_shape = _evaluate(left)
    assert _landmark_angle_at_z(left_shape, 100.0) == pytest.approx(
        -60.0, abs=0.05)


def _landmark_angle_at_z(shape, z_mm: float) -> float:
    from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Section
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeFace
    from OCC.Core.BRep import BRep_Tool
    from OCC.Core.TopAbs import TopAbs_VERTEX
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopoDS import topods
    from OCC.Core.gp import gp_Dir, gp_Pln, gp_Pnt

    plane = BRepBuilderAPI_MakeFace(gp_Pln(gp_Pnt(0, 0, z_mm), gp_Dir(0, 0, 1))).Face()
    section = BRepAlgoAPI_Section(shape, plane)
    section.Build()
    best = None
    explorer = TopExp_Explorer(section.Shape(), TopAbs_VERTEX)
    while explorer.More():
        point = BRep_Tool.Pnt(topods.Vertex(explorer.Current()))
        radius = math.hypot(point.X(), point.Y())
        if best is None or radius > best[0]:
            best = (radius, math.degrees(math.atan2(point.Y(), point.X())))
        explorer.Next()
    assert best is not None
    return best[1]


def test_helix_twist():
    part, path = _helix_part()
    plane, _, _ = _normal_plane(
        part, (20.0, 0.0, 0.0),
        (0.0, 20.0, 15.0 / (2.0 * math.pi)), 'Normal')
    profile = _square_on(part, plane, 'Square', 5.0)
    part.sweep(
        profile, path_feature=path, twist_rad=math.radians(90.0), name='Coil')
    _evaluator, shape = _evaluate(part)
    _assert_valid(shape)
    expected = 100.0 * helix_length(20.0, 15.0, 2.0)
    assert _volume(shape) == pytest.approx(expected, rel=1e-6)
    assert _volume(shape) == pytest.approx(
        HELIX_NORMAL_VOLUME_MM3, abs=HELIX_NORMAL_VOLUME_TOL_MM3)

    part_r, path_r = _helix_part()
    plane_r, radial, _ = _normal_plane(
        part_r, (20.0, 0.0, 0.0),
        (0.0, 20.0, 15.0 / (2.0 * math.pi)), 'RectNormal')
    profile_r = _rectangle_on(part_r, plane_r, 'Rect', 5.0, 2.0)
    part_r.sweep(
        profile_r, path_feature=path_r, twist_rad=math.radians(90.0),
        name='CoilR')
    _, shape_r = _evaluate(part_r)
    _assert_valid(shape_r)
    _normal, long_axis = _end_cap_long_axis(shape_r, (20.0, 0.0, 30.0))
    assert _angle_deg(long_axis, radial) == pytest.approx(90.0, abs=2.0)


def test_twist_and_scale():
    part = _part('twist_scale')

    @part.sketch(part.XY_plane, name='square')
    def square(sk):
        sk.polyline([
            (-5 * mm, -5 * mm),
            (5 * mm, -5 * mm),
            (5 * mm, 5 * mm),
            (-5 * mm, 5 * mm),
        ], name='outline')
        return sk

    part.sweep(
        square, length=120 * mm, twist_rad=math.radians(90.0),
        scale=(1.0, 2.0), name='Taper')
    _evaluator, shape = _evaluate(part)
    _assert_valid(shape)
    expected = 100.0 * 120.0 * (7.0 / 3.0)
    assert _volume(shape) == pytest.approx(expected, rel=1e-6)


def test_twist_law_samples():
    part = _part('twist_law')

    @part.sketch(part.XY_plane, name='airfoil')
    def airfoil(sk):
        sk.polyline([
            (8 * mm, 0 * mm),
            (-4 * mm, 2 * mm),
            (-4 * mm, -2 * mm),
        ], name='section')
        return sk

    part.sweep(
        airfoil, length=100 * mm,
        twist_law=lambda u: math.radians(60.0) * u * u,
        name='Blade')
    _evaluator, shape = _evaluate(part)
    _assert_valid(shape)
    assert _landmark_angle_at_z(shape, 100.0) == pytest.approx(60.0, abs=0.05)
    assert _landmark_angle_at_z(shape, 50.0) == pytest.approx(15.0, abs=0.32)


def test_polyline_twist_is_refused():
    """Review B1: twist on a multi-edge polyline is refused, not dropped."""
    part = _part('poly_twist')
    points = tuple(
        tuple(coord * mm for coord in point) for point in POLYLINE_PATH_MM)
    path = part.polyline_path(points, name='Path')
    start = POLYLINE_PATH_MM[0]
    tangent = (
        POLYLINE_PATH_MM[1][0] - start[0],
        POLYLINE_PATH_MM[1][1] - start[1],
        POLYLINE_PATH_MM[1][2] - start[2],
    )
    plane, _, _ = _normal_plane(part, start, tangent, 'Normal')
    profile = _square_on(part, plane, 'Square', POLYLINE_SQUARE_MM / 2.0)
    with pytest.raises(ValueError) as refused:
        part.sweep(
            profile, path_feature=path, twist_rad=math.radians(45.0),
            name='Rail')
    assert str(refused.value) == TWIST_MULTI_EDGE


def test_square_helix_volume():
    part, path = _helix_part()
    plane, _, _ = _normal_plane(
        part, (20.0, 0.0, 0.0),
        (0.0, 20.0, 15.0 / (2.0 * math.pi)), 'Normal')
    profile = _square_on(part, plane, 'Square', 5.0)
    part.sweep(profile, path_feature=path, name='Coil')
    _evaluator, shape = _evaluate(part)
    _assert_valid(shape)
    assert _volume(shape) == pytest.approx(
        HELIX_NORMAL_VOLUME_MM3, abs=HELIX_NORMAL_VOLUME_TOL_MM3)


def test_xz_profile_volume():
    part, path = _helix_part()

    @part.sketch(part.XZ_plane, name='square')
    def square(sk):
        sk.polyline([
            (15 * mm, -5 * mm),
            (25 * mm, -5 * mm),
            (25 * mm, 5 * mm),
            (15 * mm, 5 * mm),
        ], name='outline')
        return sk

    part.sweep(square, path_feature=path, name='Coil')
    _evaluator, shape = _evaluate(part)
    _assert_valid(shape)
    expected = xz_helix_volume(100.0, 20.0, 15.0, 2.0)
    assert _volume(shape) == pytest.approx(expected, rel=1e-5)
    assert _volume(shape) == pytest.approx(25132.75, abs=0.05)


def test_conical_helix_end():
    part, path = _helix_part(end_radius=10 * mm)
    plane, _, _ = _normal_plane(
        part, (20.0, 0.0, 0.0),
        ((10.0 - 20.0) / (2.0 * math.pi * 2.0), 20.0, 15.0 / (2.0 * math.pi)),
        'Normal')
    profile = _square_on(part, plane, 'Square', 5.0)
    part.sweep(profile, path_feature=path, name='Coil')
    evaluator, shape = _evaluate(part)
    _assert_valid(shape)
    wire = evaluator._helix_wire_from_params(path.params)
    from OCC.Core.TopExp import topexp
    from OCC.Core.BRep import BRep_Tool
    point = BRep_Tool.Pnt(topexp.LastVertex(wire))
    assert (point.X(), point.Y(), point.Z()) == pytest.approx(
        (10.0, 0.0, 30.0), abs=0.05)


def test_profile_not_closed():
    part = _part('open')

    @part.sketch(part.XY_plane, name='open')
    def open_profile(sk):
        a = sk.point(0 * mm, 0 * mm)
        b = sk.point(10 * mm, 0 * mm)
        sk.line(a, b)
        return sk

    path = part.helix(radius=20 * mm, pitch=15 * mm, turns=2.0, name='Coil')
    part.sweep(open_profile, path_feature=path, name='Open')
    with pytest.raises(SweepProfileNotClosed) as refused:
        _evaluate(part)
    assert str(refused.value) == not_closed_message('Open')


def test_profile_far_from_path():
    part = _part('far')

    @part.sketch(part.XY_plane, name='square')
    def square(sk):
        sk.polyline([
            (0 * mm, 0 * mm),
            (10 * mm, 0 * mm),
            (10 * mm, 10 * mm),
            (0 * mm, 10 * mm),
        ], name='outline')
        return sk

    path = part.helix(radius=20 * mm, pitch=15 * mm, turns=2.0, name='Coil')
    part.sweep(square, path_feature=path, name='Far')
    with pytest.raises(SweepProfileFarFromPath) as refused:
        _evaluate(part)
    assert str(refused.value) == far_from_path_message('Far')


def test_self_intersection():
    part = _part('self')
    path = part.helix(radius=8 * mm, pitch=6 * mm, turns=2.0, name='Tight')
    plane, _, _ = _normal_plane(
        part, (8.0, 0.0, 0.0),
        (0.0, 8.0, 6.0 / (2.0 * math.pi)), 'Normal')
    profile = _square_on(part, plane, 'Square', 15.0)
    part.sweep(profile, path_feature=path, name='Knot')
    with pytest.raises(SweepSelfIntersection) as refused:
        _evaluate(part)
    assert str(refused.value) == self_intersection_message('Knot')


def test_profile_with_hole_raises():
    part = _part('hole')

    @part.sketch(part.XY_plane, name='ring')
    def ring(sk):
        o = sk.point(0 * mm, 0 * mm)
        sk.circle(o, radius=10 * mm, name='outer')
        sk.circle(o, radius=4 * mm, name='inner')
        return sk

    part.sweep(ring, length=40 * mm, orientation='frenet', name='Tube')
    with pytest.raises(SweepProfileHasHole) as refused:
        _evaluate(part)
    assert str(refused.value) == has_hole_message('Tube')


def test_orientation_sample_cap():
    part, path = _helix_part()
    plane, _, _ = _normal_plane(
        part, (20.0, 0.0, 0.0),
        (0.0, 20.0, 15.0 / (2.0 * math.pi)), 'Normal')
    profile = _square_on(part, plane, 'Square', 5.0)
    part.sweep(profile, path_feature=path, name='Coil')
    evaluator, shape = _evaluate(part)
    _assert_valid(shape)
    samples = evaluator._last_orientation_samples
    assert len(samples) <= ORIENTATION_SAMPLE_CAP
    expected = orientation_postcheck_samples(0.0)
    assert samples == expected
    assert -90.0 in samples and 90.0 in samples


def test_orientation_postcheck_refuses_a_mismatched_section():
    """Fails if ``_orientation_postcheck`` only stores samples."""
    part = _part('ori_mismatch')

    @part.sketch(part.XY_plane, name='square')
    def square(sk):
        sk.polyline([
            (-4 * mm, -4 * mm),
            (4 * mm, -4 * mm),
            (4 * mm, 4 * mm),
            (-4 * mm, 4 * mm),
        ], name='outline')
        return sk

    part.sweep(square, length=40 * mm, name='Pad')
    evaluator, _shape = _evaluate(part)
    node = part.get_feature('Pad')
    _psk, _plane, face, _wire = evaluator._general_sweep_profile(node, 'square')
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeEdge, BRepBuilderAPI_MakeWire
    from OCC.Core.gp import gp_Pnt

    spine = BRepBuilderAPI_MakeWire(
        BRepBuilderAPI_MakeEdge(gp_Pnt(0.0, 0.0, 0.0), gp_Pnt(40.0, 0.0, 0.0)).Edge()
    ).Wire()
    with pytest.raises(FeatureBuildError) as refused:
        evaluator._orientation_postcheck(node, {'tilt_axis_deg': 0.0}, face, spine)
    assert str(refused.value) == ORIENTATION_MISMATCH.format(name='Pad')


def test_orientation_postcheck_allows_a_tilted_section():
    """KR-B B1: |n · T| = 0.4 is not degenerate. The 60° cutoff is gone."""
    part = _part('ori_tilt')

    @part.sketch(part.XY_plane, name='square')
    def square(sk):
        sk.polyline([
            (-4 * mm, -4 * mm),
            (4 * mm, -4 * mm),
            (4 * mm, 4 * mm),
            (-4 * mm, 4 * mm),
        ], name='outline')
        return sk

    part.sweep(square, length=40 * mm, name='Pad')
    evaluator, _shape = _evaluate(part)
    node = part.get_feature('Pad')
    _psk, _plane, face, _wire = evaluator._general_sweep_profile(node, 'square')
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeEdge, BRepBuilderAPI_MakeWire
    from OCC.Core.gp import gp_Pnt

    # XY face normal +Z. Spine along (√(1−0.16), 0, 0.4) so |n·T| = 0.4.
    spine = BRepBuilderAPI_MakeWire(
        BRepBuilderAPI_MakeEdge(
            gp_Pnt(0.0, 0.0, 0.0),
            gp_Pnt(math.sqrt(0.84) * 40.0, 0.0, 16.0),
        ).Edge()
    ).Wire()
    samples = evaluator._orientation_postcheck(
        node, {'tilt_axis_deg': 0.0}, face, spine)
    assert samples == orientation_postcheck_samples(0.0)


def test_spine_start_tangent_follows_reversed_edge():
    """KR-B S1: a REVERSED first edge starts at LastParameter, flipped."""
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeEdge, BRepBuilderAPI_MakeWire
    from OCC.Core.GC import GC_MakeArcOfCircle
    from OCC.Core.gp import gp_Pnt

    maker = GC_MakeArcOfCircle(
        gp_Pnt(20.0, 0.0, 0.0),
        gp_Pnt(20.0 * math.sqrt(0.5), 20.0 * math.sqrt(0.5), 0.0),
        gp_Pnt(0.0, 20.0, 0.0),
    )
    edge = BRepBuilderAPI_MakeEdge(maker.Value()).Edge().Reversed()
    wire = BRepBuilderAPI_MakeWire(edge).Wire()
    ev = FeatureEvaluator.__new__(FeatureEvaluator)
    tangent = ev._spine_start_tangent(wire)
    assert tangent is not None
    # Geometric last is (0, 20); reverse travel is +X.
    assert tangent[0] == pytest.approx(1.0, abs=0.05)
    assert tangent[1] == pytest.approx(0.0, abs=0.05)
    assert tangent[2] == pytest.approx(0.0, abs=0.05)


def test_line_arc_loop_sweeps():
    """Line to (40,0), then a tangent quarter-circle about (40, 20)."""
    part = _part('line_arc')

    @part.sketch(part.XY_plane, name='path')
    def path(sk):
        a = sk.point(0 * mm, 0 * mm)
        b = sk.point(40 * mm, 0 * mm)
        sk.line(a, b, name='leg')
        c = sk.point(40 * mm, 20 * mm)
        sk.arc(c, radius=20 * mm, start_angle=-90 * degree,
               sweep_angle=90 * degree, name='elbow')
        return sk

    @part.sketch(part.YZ_plane, name='square')
    def square(sk):
        sk.polyline([
            (-4 * mm, -4 * mm),
            (4 * mm, -4 * mm),
            (4 * mm, 4 * mm),
            (-4 * mm, 4 * mm),
        ], name='outline')
        return sk

    part.sweep(square, spine=path, name='Loop')
    _evaluator, shape = _evaluate(part)
    _assert_valid(shape)
    assert _volume(shape) == pytest.approx(
        64.0 * (40.0 + 10.0 * math.pi), abs=0.05)

    part_t = _part('line_arc_tri')

    @part_t.sketch(part_t.XY_plane, name='path')
    def path_t(sk):
        a = sk.point(0 * mm, 0 * mm)
        b = sk.point(40 * mm, 0 * mm)
        sk.line(a, b, name='leg')
        c = sk.point(40 * mm, 20 * mm)
        sk.arc(c, radius=20 * mm, start_angle=-90 * degree,
               sweep_angle=90 * degree, name='elbow')
        return sk

    @part_t.sketch(part_t.YZ_plane, name='wedge')
    def wedge(sk):
        sk.polyline([
            (0 * mm, 0 * mm),
            (8 * mm, 0 * mm),
            (0 * mm, 6 * mm),
        ], name='outline')
        return sk

    part_t.sweep(wedge, spine=path_t, name='Wedge')
    _, wedge_shape = _evaluate(part_t)
    _assert_valid(wedge_shape)
    assert _centre_of_mass(wedge_shape)[2] > 0.5


def test_line_ending_on_arc_centre_is_refused():
    """The old fixture (line ends on the arc centre) is a gap, not a spoke."""
    part = _part('line_arc_gap')

    @part.sketch(part.XY_plane, name='path')
    def path(sk):
        a = sk.point(0 * mm, 0 * mm)
        b = sk.point(40 * mm, 0 * mm)
        sk.line(a, b, name='leg')
        c = sk.point(40 * mm, 0 * mm)
        sk.arc(c, radius=20 * mm, start_angle=0 * degree,
               sweep_angle=90 * degree, name='elbow')
        return sk

    @part.sketch(part.YZ_plane, name='square')
    def square(sk):
        sk.polyline([
            (-4 * mm, -4 * mm),
            (4 * mm, -4 * mm),
            (4 * mm, 4 * mm),
            (-4 * mm, 4 * mm),
        ], name='outline')
        return sk

    part.sweep(square, spine=path, name='Loop')
    with pytest.raises(FeatureBuildError) as refused:
        _evaluate(part)
    assert "do not form a single open path" in str(refused.value)


def test_build_refuses_twist_when_api_guard_bypassed():
    """KR-B S1 / KR-A S1: _sweep_general still raises TWIST_MULTI_EDGE."""
    part = _part('bypass_twist')

    @part.sketch(part.XY_plane, name='path')
    def path(sk):
        a = sk.point(0 * mm, 0 * mm)
        b = sk.point(40 * mm, 0 * mm)
        sk.line(a, b, name='leg')
        c = sk.point(40 * mm, 20 * mm)
        sk.arc(c, radius=20 * mm, start_angle=-90 * degree,
               sweep_angle=90 * degree, name='elbow')
        return sk

    @part.sketch(part.YZ_plane, name='square')
    def square(sk):
        sk.polyline([
            (-4 * mm, -4 * mm),
            (4 * mm, -4 * mm),
            (4 * mm, 4 * mm),
            (-4 * mm, 4 * mm),
        ], name='outline')
        return sk

    node = part.sweep(square, spine=path, name='Loop')
    node.params['twist_rad'] = math.radians(30.0)
    with pytest.raises(FeatureBuildError) as refused:
        _evaluate(part)
    assert str(refused.value) == TWIST_MULTI_EDGE


def test_one_arc_twist_builds():
    """KR-A S1: a single-arc spine plus twist is a solid."""
    part = _part('one_arc_twist')

    @part.sketch(part.XY_plane, name='path')
    def path(sk):
        c = sk.point(0 * mm, 0 * mm)
        sk.arc(c, radius=20 * mm, start_angle=0 * degree,
               sweep_angle=90 * degree, name='elbow')
        return sk

    plane, _, _ = _normal_plane(part, (20.0, 0.0, 0.0), (0.0, 1.0, 0.0),
                                'Normal')
    profile = _square_on(part, plane, 'Square', 4.0)
    part.sweep(
        profile, spine=path, twist_rad=math.radians(15.0), name='Along')
    _evaluator, shape = _evaluate(part)
    _assert_valid(shape)
    assert _volume(shape) == pytest.approx(
        64.0 * (20.0 * math.pi / 2.0), abs=0.05)


def test_ellipse_sweeps():
    part = _part('ellipse')

    @part.sketch(part.XY_plane, name='section')
    def section(sk):
        o = sk.point(0 * mm, 0 * mm)
        sk.ellipse(o, 8 * mm, 4 * mm, name='oval')
        return sk

    part.sweep(section, length=50 * mm, name='Oval')
    _evaluator, shape = _evaluate(part)
    _assert_valid(shape)
    assert _volume(shape) == pytest.approx(math.pi * 8.0 * 4.0 * 50.0, rel=1e-6)


def test_scale_law_is_homothety():
    part = _part('homothety')

    @part.sketch(part.YZ_plane, name='square')
    def square(sk):
        sk.polyline([
            (-5 * mm, -5 * mm),
            (5 * mm, -5 * mm),
            (5 * mm, 5 * mm),
            (-5 * mm, 5 * mm),
        ], name='outline')
        return sk

    @part.sketch(part.XY_plane, name='path')
    def path(sk):
        a = sk.point(0 * mm, 0 * mm)
        b = sk.point(80 * mm, 0 * mm)
        sk.line(a, b, name='spine')
        return sk

    part.sweep(square, spine=path, scale=(1.0, 2.0), name='Grow')
    _evaluator, shape = _evaluate(part)
    _assert_valid(shape)
    expected = 100.0 * 80.0 * (7.0 / 3.0)
    assert _volume(shape) == pytest.approx(expected, rel=1e-6)
