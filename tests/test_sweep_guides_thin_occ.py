"""B4 OCC solids: guided sweep scale and thin-wall volume."""

from __future__ import annotations

import math

import pytest

pytest.importorskip('OCC.Core', reason='pythonocc-core required')

from kenforma.export.step import (  # noqa: E402
    FeatureBuildError,
    FeatureEvaluator,
    SweepProfileFarFromPath,
    SweepProfileNotClosed,
)
from kenforma.geometry.sweep_path import (  # noqa: E402
    THIN_FACE,
    THIN_SHARP_CORNER,
    far_from_path_message,
    not_closed_message,
)
from kenforma.part import Material, Part  # noqa: E402
from kenforma.units import UnitSystem, mm  # noqa: E402

pytestmark = pytest.mark.occ


def _part(name='guides_thin_occ'):
    return Part(
        name=name,
        units=UnitSystem('mm', 'degree'),
        material=Material.aluminum(),
    )


def _evaluate(part):
    evaluator = FeatureEvaluator(part)
    compound, solids = evaluator.evaluate()
    shape = solids[0] if solids else compound
    return evaluator, shape


def _volume(shape) -> float:
    return FeatureEvaluator._solid_volume(shape)


def _assert_valid(shape):
    from OCC.Core.BRepCheck import BRepCheck_Analyzer

    assert BRepCheck_Analyzer(shape).IsValid()


def _section_area_at_z(shape, z_mm) -> float:
    from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Section
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeFace
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps
    from OCC.Core.gp import gp_Ax3, gp_Dir, gp_Pln, gp_Pnt

    plane = gp_Pln(gp_Ax3(gp_Pnt(0.0, 0.0, float(z_mm)), gp_Dir(0.0, 0.0, 1.0)))
    face = BRepBuilderAPI_MakeFace(plane, -200.0, 200.0, -200.0, 200.0).Face()
    section = BRepAlgoAPI_Section(shape, face)
    if hasattr(section, 'Build'):
        section.Build()
    props = GProp_GProps()
    brepgprop.SurfaceProperties(section.Shape(), props)
    area = abs(float(props.Mass()))
    if area > 1e-6:
        return area
    # Cap-face fallback: the end face of a +Z sweep.
    from OCC.Core.BRepAdaptor import BRepAdaptor_Surface
    from OCC.Core.TopAbs import TopAbs_FACE
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopoDS import topods

    best = 0.0
    explorer = TopExp_Explorer(shape, TopAbs_FACE)
    while explorer.More():
        occ_face = topods.Face(explorer.Current())
        surf = BRepAdaptor_Surface(occ_face, True)
        mid_u = 0.5 * (surf.FirstUParameter() + surf.LastUParameter())
        mid_v = 0.5 * (surf.FirstVParameter() + surf.LastVParameter())
        point = surf.Value(mid_u, mid_v)
        if abs(point.Z() - float(z_mm)) <= 0.25:
            face_props = GProp_GProps()
            brepgprop.SurfaceProperties(occ_face, face_props)
            best = max(best, abs(float(face_props.Mass())))
        explorer.Next()
    return best


def test_sweep_guide_scales_profile():
    part = _part('guide_scale')
    radius = 10.0
    length = 50.0
    end_radius = 20.0

    @part.sketch(part.XY_plane, name='profile')
    def profile(sk):
        origin = sk.point(0 * mm, 0 * mm, name='O')
        sk.circle(origin, radius=radius * mm, name='outer')
        return sk

    @part.sketch(part.XZ_plane, name='path')
    def path(sk):
        a = sk.point(0 * mm, 0 * mm, name='a')
        b = sk.point(0 * mm, length * mm, name='b')
        sk.line(a, b, name='spine')
        return sk

    @part.sketch(part.XZ_plane, name='G1')
    def guide(sk):
        a = sk.point(radius * mm, 0 * mm, name='g0')
        b = sk.point(end_radius * mm, length * mm, name='g1')
        sk.line(a, b, name='rail')
        return sk

    guide()
    part.sweep(profile, spine=path, guides='G1', name='Sweep1')
    _ev, shape = _evaluate(part)
    area = _section_area_at_z(shape, length)
    expect = math.pi * end_radius * end_radius
    assert area == pytest.approx(expect, rel=0.01)


def test_sweep_thin_inside_volume():
    part = _part('thin_inside')
    radius = 10.0
    length = 40.0
    wall = 2.0

    @part.sketch(part.XY_plane, name='profile')
    def profile(sk):
        origin = sk.point(0 * mm, 0 * mm, name='O')
        sk.circle(origin, radius=radius * mm, name='outer')
        return sk

    part.sweep(
        profile, length=length * mm, thin=wall * mm,
        thin_dir='inside', name='Sweep1')
    _ev, shape = _evaluate(part)
    _assert_valid(shape)
    inner = radius - wall
    expect = length * math.pi * (radius * radius - inner * inner)
    assert _volume(shape) == pytest.approx(expect, rel=0.01)


def test_sweep_thin_open_profile():
    part = _part('thin_open')
    length = 30.0
    wall = 2.0
    span = 20.0

    @part.sketch(part.XY_plane, name='profile')
    def profile(sk):
        a = sk.point((-span / 2) * mm, 0 * mm, name='a')
        b = sk.point((span / 2) * mm, 0 * mm, name='b')
        sk.line(a, b, name='slot')
        return sk

    node = part.sweep(
        profile, length=length * mm, thin=wall * mm,
        thin_dir='both', name='Sweep1')
    assert node.params['thin_si'] == pytest.approx(wall / 1000.0)
    _ev, shape = _evaluate(part)
    _assert_valid(shape)
    expect = length * span * wall
    assert _volume(shape) == pytest.approx(expect, rel=0.05)
    assert _volume(shape) > 0.0


def test_sweep_thin_closed_profile_face_failure_raises(monkeypatch):
    """Closed thin profiles raise; genuine open profiles still thin-sweep."""

    def _fail(self, *args, **kwargs):
        raise FeatureBuildError('forced face failure')

    monkeypatch.setattr(FeatureEvaluator, '_sketch_to_face', _fail)

    closed = _part('thin_closed_fail')

    @closed.sketch(closed.XY_plane, name='profile')
    def closed_profile(sk):
        origin = sk.point(0 * mm, 0 * mm, name='O')
        sk.circle(origin, radius=10 * mm, name='outer')
        return sk

    closed.sweep(
        closed_profile, length=40 * mm, thin=2 * mm,
        thin_dir='inside', name='Sweep1')
    with pytest.raises(SweepProfileNotClosed) as refused:
        _evaluate(closed)
    assert str(refused.value) == not_closed_message('Sweep1')

    opened = _part('thin_open_still')
    span = 20.0
    length = 30.0
    wall = 2.0

    @opened.sketch(opened.XY_plane, name='profile')
    def open_profile(sk):
        a = sk.point((-span / 2) * mm, 0 * mm, name='a')
        b = sk.point((span / 2) * mm, 0 * mm, name='b')
        sk.line(a, b, name='slot')
        return sk

    opened.sweep(
        open_profile, length=length * mm, thin=wall * mm,
        thin_dir='both', name='Sweep1')
    _ev, shape = _evaluate(opened)
    _assert_valid(shape)
    expect = length * span * wall
    assert _volume(shape) == pytest.approx(expect, rel=0.05)
    assert _volume(shape) > 0.0


def _section_xy_segments(shape, z_mm):
    from OCC.Core.BRepAdaptor import BRepAdaptor_Curve
    from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Section
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeFace
    from OCC.Core.TopAbs import TopAbs_EDGE
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopoDS import topods
    from OCC.Core.gp import gp_Ax3, gp_Dir, gp_Pln, gp_Pnt

    plane = gp_Pln(gp_Ax3(gp_Pnt(0.0, 0.0, float(z_mm)), gp_Dir(0.0, 0.0, 1.0)))
    face = BRepBuilderAPI_MakeFace(plane, -200.0, 200.0, -200.0, 200.0).Face()
    section = BRepAlgoAPI_Section(shape, face)
    if hasattr(section, 'Build'):
        section.Build()
    segments = []
    explorer = TopExp_Explorer(section.Shape(), TopAbs_EDGE)
    while explorer.More():
        edge = topods.Edge(explorer.Current())
        curve = BRepAdaptor_Curve(edge)
        start = curve.Value(curve.FirstParameter())
        end = curve.Value(curve.LastParameter())
        segments.append((
            (start.X(), start.Y()),
            (end.X(), end.Y()),
        ))
        explorer.Next()
    return segments


def _seg_seg_distance(a0, a1, b0, b1):
    best = float('inf')
    for frac in (0.0, 0.25, 0.5, 0.75, 1.0):
        pa = (
            a0[0] + frac * (a1[0] - a0[0]),
            a0[1] + frac * (a1[1] - a0[1]),
        )
        pb = (
            b0[0] + frac * (b1[0] - b0[0]),
            b0[1] + frac * (b1[1] - b0[1]),
        )
        best = min(best, _point_to_segment(pa, b0, b1))
        best = min(best, _point_to_segment(pb, a0, a1))
    return best


def _point_to_segment(point, a, b):
    vx, vy = b[0] - a[0], b[1] - a[1]
    span = vx * vx + vy * vy
    if span <= 0.0:
        return math.hypot(point[0] - a[0], point[1] - a[1])
    t = ((point[0] - a[0]) * vx + (point[1] - a[1]) * vy) / span
    t = 0.0 if t < 0.0 else (1.0 if t > 1.0 else t)
    return math.hypot(point[0] - (a[0] + t * vx), point[1] - (a[1] + t * vy))


def _min_wall_width(segments):
    def _same(p, q):
        return math.hypot(p[0] - q[0], p[1] - q[1]) <= 1e-6

    best = float('inf')
    for i, (a0, a1) in enumerate(segments):
        for j, (b0, b1) in enumerate(segments):
            if i >= j:
                continue
            if (
                    _same(a0, b0) or _same(a0, b1)
                    or _same(a1, b0) or _same(a1, b1)):
                continue
            gap = _seg_seg_distance(a0, a1, b0, b1)
            if gap > 1e-6:
                best = min(best, gap)
    return best


def test_sweep_thin_open_l_profile_corner_thickness():
    part = _part('thin_open_l')
    length = 30.0
    wall = 2.0
    leg = 20.0

    @part.sketch(part.XY_plane, name='profile')
    def profile(sk):
        sk.polyline(
            [
                (0 * mm, 0 * mm),
                (leg * mm, 0 * mm),
                (leg * mm, leg * mm),
            ],
            closed=False,
            name='slot',
        )
        return sk

    part.sweep(
        profile, length=length * mm, thin=wall * mm,
        thin_dir='both', name='Sweep1')
    offset = FeatureEvaluator._offset_open_xy(
        [(0.0, 0.0), (leg, 0.0), (leg, leg)], wall * 0.5)
    assert offset is not None
    assert offset[1] == pytest.approx((leg - wall * 0.5, wall * 0.5), abs=1e-9)

    _ev, shape = _evaluate(part)
    _assert_valid(shape)
    segments = _section_xy_segments(shape, length * 0.5)
    assert segments
    width = _min_wall_width(segments)
    assert width == pytest.approx(wall, rel=0.05)
    assert width > 0.9 * wall


def test_sweep_thin_open_sharp_corner_refuses():
    part = _part('thin_sharp')

    @part.sketch(part.XY_plane, name='profile')
    def profile(sk):
        # ~172° turn: bbox still accepts thin=2 both; mitre factor > 10.
        sk.polyline(
            [
                (0 * mm, 0 * mm),
                (40 * mm, 0 * mm),
                (0.39 * mm, 5.56 * mm),
            ],
            closed=False,
            name='hairpin',
        )
        return sk

    part.sweep(
        profile, length=20 * mm, thin=2 * mm,
        thin_dir='both', name='Sweep1')
    with pytest.raises(FeatureBuildError) as refused:
        _evaluate(part)
    assert str(refused.value) == THIN_SHARP_CORNER.format(name='Sweep1')


def test_sweep_thin_open_profile_far_from_path():
    part = _part('thin_open_far')

    @part.sketch(part.XY_plane, name='profile')
    def profile(sk):
        a = sk.point(50 * mm, 0 * mm, name='a')
        b = sk.point(70 * mm, 0 * mm, name='b')
        sk.line(a, b, name='slot')
        return sk

    part.sweep(
        profile, length=20 * mm, thin=2 * mm,
        thin_dir='both', name='Sweep1')
    with pytest.raises(SweepProfileFarFromPath) as refused:
        _evaluate(part)
    assert str(refused.value) == far_from_path_message('Sweep1')


def test_sweep_thin_open_face_build_failure_raises(monkeypatch):
    """A failed thin-strip face build refuses; the part is unchanged."""

    class _FailMaker:
        def __init__(self, *args, **kwargs):
            pass

        def IsDone(self):
            return False

        def Face(self):
            return None

    import OCC.Core.BRepBuilderAPI as brep_builder

    monkeypatch.setattr(brep_builder, 'BRepBuilderAPI_MakeFace', _FailMaker)

    part = _part('thin_open_face_fail')

    @part.sketch(part.XY_plane, name='profile')
    def profile(sk):
        a = sk.point(-10 * mm, 0 * mm, name='a')
        b = sk.point(10 * mm, 0 * mm, name='b')
        sk.line(a, b, name='slot')
        return sk

    profile()
    part.sweep(
        profile, length=20 * mm, thin=2 * mm,
        thin_dir='both', name='Sweep1')
    before = [node.name for node in part.features]
    with pytest.raises(FeatureBuildError) as refused:
        _evaluate(part)
    assert str(refused.value) == THIN_FACE.format(name='Sweep1')
    assert [node.name for node in part.features] == before


def test_sweep_thin_closed_line_rectangle():
    """UI rectangle (4× sk.line loop) is a closed thin profile."""
    part = _part('thin_rect')
    width, height, length, wall = 20.0, 10.0, 30.0, 2.0

    @part.sketch(part.XY_plane, name='profile')
    def profile(sk):
        a = sk.point(0 * mm, 0 * mm, name='a')
        b = sk.point(width * mm, 0 * mm, name='b')
        c = sk.point(width * mm, height * mm, name='c')
        d = sk.point(0 * mm, height * mm, name='d')
        sk.line(a, b, name='bottom')
        sk.line(b, c, name='right')
        sk.line(c, d, name='top')
        sk.line(d, a, name='left')
        return sk

    sketch = profile()
    assert FeatureEvaluator._sketch_is_open_thin_profile(sketch) is False
    part.sweep(
        profile, length=length * mm, thin=wall * mm,
        thin_dir='inside', name='Sweep1')
    _ev, shape = _evaluate(part)
    _assert_valid(shape)
    inner_w, inner_h = width - 2 * wall, height - 2 * wall
    expect = length * (width * height - inner_w * inner_h)
    assert _volume(shape) == pytest.approx(expect, rel=0.01)


def test_sweep_thin_open_u_is_classified_open():
    """A 3-line U chains into an open path and thin-sweeps as a strip."""
    part = _part('thin_open_u')
    span, leg, length, wall = 20.0, 10.0, 25.0, 2.0

    @part.sketch(part.XY_plane, name='profile')
    def profile(sk):
        a = sk.point(0 * mm, leg * mm, name='a')
        b = sk.point(0 * mm, 0 * mm, name='b')
        c = sk.point(span * mm, 0 * mm, name='c')
        d = sk.point(span * mm, leg * mm, name='d')
        sk.line(a, b, name='left')
        sk.line(b, c, name='bottom')
        sk.line(c, d, name='right')
        return sk

    sketch = profile()
    assert FeatureEvaluator._sketch_is_open_thin_profile(sketch) is True
    part.sweep(
        profile, length=length * mm, thin=wall * mm,
        thin_dir='both', name='Sweep1')
    _ev, shape = _evaluate(part)
    _assert_valid(shape)
    expect = length * (span + 2 * leg) * wall
    assert _volume(shape) == pytest.approx(expect, rel=0.05)
    assert _volume(shape) > 0.0
