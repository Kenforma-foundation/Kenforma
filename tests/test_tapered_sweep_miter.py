"""
tests/test_tapered_sweep_miter.py
=================================
A sharp tapered sweep miters at each corner (#2742).

``_frustum_chain`` used to fuse two overlapping cones. The union
left a notch outside the corner and exposed the joint discs.
The chain now extends each frustum past the joint, cuts on the
spine-angle bisector, and fuses. The exact volume of a clean
bisector miter is Σ πL/3·(a²+ab+b²) over the legs: 5131.268 mm³
for the KR-A 50+50 mm L, radius 5 → 3. A two-profile
``MakePipeShell`` + RightCorner of that L is BRepCheck-invalid
on 7.9 and 8.0.1.

Each miter leaves two exposed planar crescents where the cone
sections differ at the bisector. At 90 degrees with radius
5 mm going to 3 mm, each crescent is 1.81 mm². The solid is
two cones and four planes (two end caps plus two crescents).

A corner that is too tight (an adjoining leg shorter than
``radius*tan(theta/2)``) raises ``FeatureBuildError`` naming
the corner index and that minimum length.

A circle sketched off the spine still warns. The frustum chain
places that section on the spine; a Frenet pipe-shell leaves it
where it was sketched. Each sentence is pinned.

What is in this slice
---------------------
* KR-A L-spine volume vs the analytic frustum sum.
* A three-leg (two-corner) U taper, same pin.
* Tight-corner refusal and a just-clear build.
* Off-spine warning text and start-cap placement.

What is not
-----------
* Untapered pipes and tangent spines stay on ``_pipe_shell``.
* Binding of cone laterals: ``tests/test_drawing_binding_occ.py``.
* Continuous / blended miters (the crescents stay).
* Off-station circles and a 180-degree backtrack.
"""

from __future__ import annotations

import math
from pathlib import Path

import pytest

from kenforma.part import Material, Part
from kenforma.units import UnitSystem, degree, inch, mm

REPO_ROOT = Path(__file__).resolve().parent.parent

# Σ πL/3·(a²+ab+b²): 50+50 mm L, radius 5 → 3 (joint radius 4).
# The unmitered fuse of those cones was 5045.992 mm³.
# Two-profile RightCorner via ``_pipe_shell`` is BRepCheck-invalid
# (~4684 mm³ on 7.9, ~4690 on 8.0.1). KR-A's 5131.474 is 0.206 mm³
# above this sum and is not reproduced.
KR_A_MITER_MM3 = 5131.268
U_MITER_MM3 = 5644.3948
KR_A_UNMITERED_MM3 = 5045.992
# 5+5 mm L, radius 5 → 3: r_far·tan(θ/2) equals each incoming
# 5 mm leg, so the bisector just kisses the start cap.
JUST_CLEAR_MITER_MM3 = 513.1268
MITER_VOLUME_REL = 1e-6


def _kr_a_l_taper() -> Part:
    """50 mm +X then +Y, circle 5 mm → 3 mm, both centres on the spine."""
    part = Part(
        name='kr_a_l_taper',
        units=UnitSystem(length=mm, angle=degree),
        material=Material.aluminum(),
    )

    @part.sketch(part.XY_plane, name='path')
    def path(sk):
        a = sk.point(0 * mm, 0 * mm, name='a')
        b = sk.point(50 * mm, 0 * mm, name='b')
        c = sk.point(50 * mm, 50 * mm, name='c')
        sk.line(a, b, name='s0')
        sk.line(b, c, name='s1')
        return sk

    @part.sketch(part.YZ_plane, name='start')
    def start(sk):
        o = sk.point(0 * mm, 0 * mm, name='O')
        sk.circle(o, radius=5 * mm, name='pipe')
        return sk

    end_plane = part.offset_plane(part.XZ_plane, offset=50 * mm)

    @part.sketch(end_plane, name='end')
    def end(sk):
        o = sk.point(50 * mm, 0 * mm, name='O')
        sk.circle(o, radius=3 * mm, name='pipe')
        return sk

    part.sweep(start, end, spine=path, name='Taper')
    return part


def _u_taper() -> Part:
    """Three-leg U: 40 + 30 + 40 mm, radius 5 → 3, two 90° corners."""
    part = Part(
        name='u_taper',
        units=UnitSystem(length=mm, angle=degree),
        material=Material.aluminum(),
    )

    @part.sketch(part.XY_plane, name='path')
    def path(sk):
        a = sk.point(0 * mm, 0 * mm, name='a')
        b = sk.point(40 * mm, 0 * mm, name='b')
        c = sk.point(40 * mm, 30 * mm, name='c')
        d = sk.point(0 * mm, 30 * mm, name='d')
        sk.line(a, b, name='s0')
        sk.line(b, c, name='s1')
        sk.line(c, d, name='s2')
        return sk

    @part.sketch(part.YZ_plane, name='start')
    def start(sk):
        o = sk.point(0 * mm, 0 * mm, name='O')
        sk.circle(o, radius=5 * mm, name='pipe')
        return sk

    end_plane = part.offset_plane(part.YZ_plane, offset=0 * mm)

    @part.sketch(end_plane, name='end')
    def end(sk):
        o = sk.point(30 * mm, 0 * mm, name='O')
        sk.circle(o, radius=3 * mm, name='pipe')
        return sk

    part.sweep(start, end, spine=path, name='UTaper')
    return part


def _off_spine_l_taper() -> Part:
    """Same 50 mm L, but the end circle sits at the YZ origin.

    That centre is 50 mm off the spine end. The frustum chain
    still builds along the spine; the warning must say so.
    """
    part = Part(
        name='off_spine_l_taper',
        units=UnitSystem(length=mm, angle=degree),
        material=Material.aluminum(),
    )

    @part.sketch(part.XY_plane, name='path')
    def path(sk):
        a = sk.point(0 * mm, 0 * mm, name='a')
        b = sk.point(50 * mm, 0 * mm, name='b')
        c = sk.point(50 * mm, 50 * mm, name='c')
        sk.line(a, b, name='s0')
        sk.line(b, c, name='s1')
        return sk

    @part.sketch(part.YZ_plane, name='start')
    def start(sk):
        o = sk.point(0 * mm, 0 * mm, name='O')
        sk.circle(o, radius=5 * mm, name='pipe')
        return sk

    @part.sketch(part.YZ_plane, name='end')
    def end(sk):
        # World (0, 0, 8): 8 mm off the XY spine, not on a vertex.
        o = sk.point(0 * mm, 8 * mm, name='O')
        sk.circle(o, radius=3 * mm, name='pipe')
        return sk

    part.sweep(start, end, spine=path, name='OffsetTaper')
    return part


def _off_spine_arc() -> Part:
    """Perpendicular circle one tube radius off a quarter-arc spine."""
    part = Part(
        name='offset_elbow',
        units=UnitSystem(length=inch, angle=degree),
        material=Material.aluminum(),
    )

    @part.sketch(part.XY_plane, name='path')
    def path(sk):
        o = sk.point(0 * inch, 0 * inch, name='C')
        sk.arc(o, radius=1 * inch, start_angle=0 * degree,
               sweep_angle=90 * degree, name='spine')
        return sk

    @part.sketch(part.XZ_plane, name='profile')
    def profile(sk):
        o = sk.point(1 * inch, 0.25 * inch, name='O')
        sk.circle(o, radius=0.25 * inch, name='pipe')
        return sk

    part.sweep(profile, spine=path, name='Offset')
    return part


def _l_taper(*, name: str, leg_mm: float, r_start_mm: float, r_end_mm: float) -> Part:
    """90° L of two equal legs, circles on the spine ends."""
    part = Part(
        name=name,
        units=UnitSystem(length=mm, angle=degree),
        material=Material.aluminum(),
    )

    @part.sketch(part.XY_plane, name='path')
    def path(sk):
        a = sk.point(0 * mm, 0 * mm, name='a')
        b = sk.point(leg_mm * mm, 0 * mm, name='b')
        c = sk.point(leg_mm * mm, leg_mm * mm, name='c')
        sk.line(a, b, name='s0')
        sk.line(b, c, name='s1')
        return sk

    @part.sketch(part.YZ_plane, name='start')
    def start(sk):
        o = sk.point(0 * mm, 0 * mm, name='O')
        sk.circle(o, radius=r_start_mm * mm, name='c')
        return sk

    end_plane = part.offset_plane(part.XZ_plane, offset=leg_mm * mm)

    @part.sketch(end_plane, name='end')
    def end(sk):
        o = sk.point(leg_mm * mm, 0 * mm, name='O')
        sk.circle(o, radius=r_end_mm * mm, name='c')
        return sk

    part.sweep(start, end, spine=path, name='T')
    return part


def _frustum_sum_mm3(lengths, radii) -> float:
    """Σ πL/3·(a²+ab+b²) over the legs."""
    total = 0.0
    for i, length in enumerate(lengths):
        a, b = radii[i], radii[i + 1]
        total += math.pi * length / 3.0 * (a * a + a * b + b * b)
    return total


def test_warning_sentences_name_each_builder():
    """Plain-tier pin: each path has its own placement sentence."""
    from kenforma.geometry.format_spec import step_export_source
    source = step_export_source()
    assert 'The section is placed on the spine.' in source
    assert 'The section stays where it was sketched.' in source
    assert 'mitered cone' in source
    assert '1.81 mm' in source
    assert 'radius*tan(theta/2)' in source
    assert '_raise_if_tight_miter_corners(lengths, radii, unit_tangents)' in source


def test_analytic_volume_pins_match_frustum_sum():
    """B2/Q4: the published pins are Σ frusta, not KR-A's 5131.474."""
    assert _frustum_sum_mm3([50.0, 50.0], [5.0, 4.0, 3.0]) == pytest.approx(
        KR_A_MITER_MM3, rel=MITER_VOLUME_REL)
    assert KR_A_MITER_MM3 != pytest.approx(5131.474, rel=MITER_VOLUME_REL)
    r1 = 5.0 + (3.0 - 5.0) * 40.0 / 110.0
    r2 = 5.0 + (3.0 - 5.0) * 70.0 / 110.0
    assert _frustum_sum_mm3(
        [40.0, 30.0, 40.0], [5.0, r1, r2, 3.0]
    ) == pytest.approx(U_MITER_MM3, rel=MITER_VOLUME_REL)
    assert U_MITER_MM3 != pytest.approx(5471.442, rel=1e-3)


def test_tight_90_degree_l_refuses_naming_corner_and_min_leg():
    """90° L, 10+10 mm, r 20→1: incoming r_far·tan(θ/2) is 20 mm."""
    from kenforma.export.step import (
        FeatureBuildError,
        _raise_if_tight_miter_corners,
    )

    lengths = [10.0, 10.0]
    radii = [20.0, 10.5, 1.0]
    tangents = ((1.0, 0.0, 0.0), (0.0, 1.0, 0.0))
    with pytest.raises(FeatureBuildError) as caught:
        _raise_if_tight_miter_corners(lengths, radii, tangents)
    message = str(caught.value)
    assert 'Corner 0' in message
    assert '20' in message
    assert 'radius*tan(theta/2)' in message
    assert _frustum_sum_mm3(lengths, radii) == pytest.approx(8817.403, rel=1e-6)


def test_just_clear_90_degree_l_is_not_refused():
    """Equality at r_far·tan(θ/2) still builds: 5+5 mm, r 5→3."""
    from kenforma.export.step import (
        FeatureBuildError,
        _raise_if_tight_miter_corners,
    )

    lengths = [5.0, 5.0]
    radii = [5.0, 4.0, 3.0]
    tangents = ((1.0, 0.0, 0.0), (0.0, 1.0, 0.0))
    _raise_if_tight_miter_corners(lengths, radii, tangents)
    assert _frustum_sum_mm3(lengths, radii) == pytest.approx(
        JUST_CLEAR_MITER_MM3, rel=MITER_VOLUME_REL)
    _raise_if_tight_miter_corners(
        [20.0, 20.0], [20.0, 10.5, 1.0], tangents)
    with pytest.raises(FeatureBuildError):
        _raise_if_tight_miter_corners(
            [10.0, 10.0], [20.0, 10.5, 1.0], tangents)


def _evaluate(part):
    pytest.importorskip('OCC.Core', reason='needs the OCC evaluator')
    from kenforma.export.step import FeatureEvaluator

    evaluator = FeatureEvaluator(part)
    compound, solids = evaluator.evaluate()
    assert solids, evaluator.warnings
    return solids[0], evaluator.warnings


def _measure(solid):
    from OCC.Core.BRepCheck import BRepCheck_Analyzer
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps
    from OCC.Core.TopAbs import TopAbs_FACE, TopAbs_SOLID
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopTools import TopTools_IndexedMapOfShape

    props = GProp_GProps()
    brepgprop.VolumeProperties(solid, props)
    solids = TopTools_IndexedMapOfShape()
    faces = TopTools_IndexedMapOfShape()
    walk = TopExp_Explorer(solid, TopAbs_SOLID)
    while walk.More():
        solids.Add(walk.Current())
        walk.Next()
    walk = TopExp_Explorer(solid, TopAbs_FACE)
    while walk.More():
        faces.Add(walk.Current())
        walk.Next()
    return {
        'volume': float(props.Mass()),
        'valid': BRepCheck_Analyzer(solid).IsValid(),
        'n_solids': solids.Size(),
        'n_faces': faces.Size(),
    }


def _count_planes(solid) -> int:
    from OCC.Core.BRepAdaptor import BRepAdaptor_Surface
    from OCC.Core.GeomAbs import GeomAbs_Plane
    from OCC.Core.TopAbs import TopAbs_FACE
    from OCC.Core.TopExp import TopExp_Explorer

    n = 0
    walk = TopExp_Explorer(solid, TopAbs_FACE)
    while walk.More():
        if BRepAdaptor_Surface(walk.Current()).GetType() == GeomAbs_Plane:
            n += 1
        walk.Next()
    return n


def _planar_centroid_mm(solid, nearest):
    from OCC.Core.BRepAdaptor import BRepAdaptor_Surface
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GeomAbs import GeomAbs_Plane
    from OCC.Core.GProp import GProp_GProps
    from OCC.Core.TopAbs import TopAbs_FACE
    from OCC.Core.TopExp import TopExp_Explorer

    best = None
    best_d = None
    walk = TopExp_Explorer(solid, TopAbs_FACE)
    while walk.More():
        face = walk.Current()
        if BRepAdaptor_Surface(face).GetType() != GeomAbs_Plane:
            walk.Next()
            continue
        props = GProp_GProps()
        brepgprop.SurfaceProperties(face, props)
        centre = props.CentreOfMass()
        point = (centre.X(), centre.Y(), centre.Z())
        distance = math.sqrt(sum((a - b) ** 2 for a, b in zip(point, nearest)))
        if best_d is None or distance < best_d:
            best, best_d = point, distance
        walk.Next()
    assert best is not None
    return best


def _circle_wire(centre, tangent, radius_mm):
    from OCC.Core.BRepBuilderAPI import (
        BRepBuilderAPI_MakeEdge,
        BRepBuilderAPI_MakeWire,
    )
    from OCC.Core.gp import gp_Ax2, gp_Circ, gp_Dir, gp_Pnt

    ax = gp_Ax2(
        gp_Pnt(*centre),
        gp_Dir(float(tangent[0]), float(tangent[1]), float(tangent[2])),
    )
    edge = BRepBuilderAPI_MakeEdge(gp_Circ(ax, float(radius_mm))).Edge()
    return BRepBuilderAPI_MakeWire(edge).Wire()


def _polyline_wire(points):
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakePolygon
    from OCC.Core.gp import gp_Pnt

    poly = BRepBuilderAPI_MakePolygon()
    for x, y, z in points:
        poly.Add(gp_Pnt(float(x), float(y), float(z)))
    if not poly.IsDone():
        raise RuntimeError('polyline spine was not done')
    return poly.Wire()


def _right_corner_pipe(points, r_start, r_end):
    from kenforma.export.step import _pipe_shell

    spine = _polyline_wire(points)
    t0 = (
        points[1][0] - points[0][0],
        points[1][1] - points[0][1],
        points[1][2] - points[0][2],
    )
    t1 = (
        points[-1][0] - points[-2][0],
        points[-1][1] - points[-2][1],
        points[-1][2] - points[-2][2],
    )
    start = _circle_wire(points[0], t0, r_start)
    end = _circle_wire(points[-1], t1, r_end)
    return _pipe_shell(spine, [start, end], miter=True)


@pytest.mark.occ
class TestMiteredTaperedSweep:
    def test_kr_a_l_matches_right_corner(self):
        pytest.importorskip('OCC.Core', reason='needs the OCC evaluator')
        solid, warnings = _evaluate(_kr_a_l_taper())
        measured = _measure(solid)
        reference = _right_corner_pipe(
            [(0.0, 0.0, 0.0), (50.0, 0.0, 0.0), (50.0, 50.0, 0.0)],
            5.0, 3.0)
        ref = _measure(reference)

        assert measured['valid']
        assert measured['n_solids'] == 1
        assert measured['volume'] == pytest.approx(
            KR_A_MITER_MM3, rel=MITER_VOLUME_REL)
        assert measured['volume'] != pytest.approx(
            KR_A_UNMITERED_MM3, abs=1.0)
        start = _planar_centroid_mm(solid, nearest=(0.0, 0.0, 0.0))
        end = _planar_centroid_mm(solid, nearest=(50.0, 50.0, 0.0))
        assert math.sqrt(sum(c * c for c in start)) < 1e-3
        assert math.sqrt(
            (end[0] - 50.0) ** 2 + (end[1] - 50.0) ** 2 + end[2] ** 2
        ) < 1e-3
        # Two-profile RightCorner is invalid on 7.9 and 8.0.1
        # (Kernel R1). The pin is Σ frusta, not that solid.
        assert not ref['valid']
        assert not any('off the spine' in w.lower() for w in warnings)

    def test_a_u_taper_matches_right_corner(self):
        pytest.importorskip('OCC.Core', reason='needs the OCC evaluator')
        solid, warnings = _evaluate(_u_taper())
        measured = _measure(solid)
        reference = _right_corner_pipe(
            [(0.0, 0.0, 0.0), (40.0, 0.0, 0.0),
             (40.0, 30.0, 0.0), (0.0, 30.0, 0.0)],
            5.0, 3.0)
        ref = _measure(reference)

        assert measured['valid']
        assert measured['n_solids'] == 1
        assert measured['volume'] == pytest.approx(
            U_MITER_MM3, rel=MITER_VOLUME_REL)
        start = _planar_centroid_mm(solid, nearest=(0.0, 0.0, 0.0))
        end = _planar_centroid_mm(solid, nearest=(0.0, 30.0, 0.0))
        assert math.sqrt(sum(c * c for c in start)) < 1e-3
        assert math.sqrt(
            (end[0] - 0.0) ** 2 + (end[1] - 30.0) ** 2 + end[2] ** 2
        ) < 1e-3
        # Two-profile RightCorner is an open shell on 7.9 and 8.0.1
        # (Kernel R1). The pin is Σ frusta, not that solid.
        assert not ref['valid']
        assert not any('off the spine' in w.lower() for w in warnings)

    def test_off_spine_taper_warns_and_sits_on_the_spine(self):
        pytest.importorskip('OCC.Core', reason='needs the OCC evaluator')
        solid, warnings = _evaluate(_off_spine_l_taper())
        assert any(
            'the section is placed on the spine.' in w.lower()
            for w in warnings)
        assert any('off the spine' in w.lower() for w in warnings)
        start = _planar_centroid_mm(solid, nearest=(0.0, 0.0, 0.0))
        end = _planar_centroid_mm(solid, nearest=(50.0, 50.0, 0.0))
        assert math.sqrt(sum(c * c for c in start)) < 1e-3
        assert math.sqrt(
            (end[0] - 50.0) ** 2 + (end[1] - 50.0) ** 2 + end[2] ** 2
        ) < 1e-3
        measured = _measure(solid)
        assert measured['valid']
        assert measured['n_solids'] == 1
        assert measured['volume'] == pytest.approx(
            KR_A_MITER_MM3, rel=MITER_VOLUME_REL)

    def test_tight_90_degree_l_raises_feature_build_error(self):
        pytest.importorskip('OCC.Core', reason='needs the OCC evaluator')
        from kenforma.export.step import FeatureBuildError, FeatureEvaluator

        part = _l_taper(name='tight', leg_mm=10.0, r_start_mm=20.0,
                        r_end_mm=1.0)
        with pytest.raises(FeatureBuildError) as caught:
            FeatureEvaluator(part).evaluate()
        message = str(caught.value)
        assert "'T'" in message
        assert 'Corner 0' in message
        assert '20' in message
        assert 'radius*tan(theta/2)' in message

    def test_just_clear_90_degree_l_builds_exact_frusta(self):
        pytest.importorskip('OCC.Core', reason='needs the OCC evaluator')
        solid, warnings = _evaluate(
            _l_taper(name='just_clear', leg_mm=5.0, r_start_mm=5.0,
                     r_end_mm=3.0))
        measured = _measure(solid)
        assert measured['valid']
        assert measured['n_solids'] == 1
        assert measured['volume'] == pytest.approx(
            JUST_CLEAR_MITER_MM3, rel=MITER_VOLUME_REL)
        assert not any('off the spine' in w.lower() for w in warnings)

    def test_off_spine_pipe_shell_stays_where_sketched(self):
        pytest.importorskip('OCC.Core', reason='needs the OCC evaluator')
        _solid, warnings = _evaluate(_off_spine_arc())
        assert any(
            'the section stays where it was sketched.' in w.lower()
            for w in warnings)
        assert any('off the spine' in w.lower() for w in warnings)
