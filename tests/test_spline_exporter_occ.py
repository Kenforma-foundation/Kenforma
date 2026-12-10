"""OCC pins for the TJ-T3 B-spline exporter.

Extrude volume, revolve face count, loft correspondence, BRepCheck
refusals, CorrespondenceError mapping, loft-contributed-solid, the
circle/ellipse loft volume pins, and a mixed line+spline plate whose
named faces are on the solid.
"""

from __future__ import annotations

import math

import numpy as np
import pytest

pytestmark = pytest.mark.occ

pytest.importorskip(
    'OCC.Core', reason='pythonocc-core required for the spline exporter')

from kenforma.export.step import FeatureBuildError, FeatureEvaluator
from kenforma.part import Material, Part
from kenforma.sketch.profile_correspondence import CorrespondenceError
from kenforma.units import UnitSystem, degree, inch, mm


def _part(name='spline_occ'):
    return Part(
        name=name,
        units=UnitSystem(length=mm, angle=degree),
        material=Material.aluminum(),
    )


def _evaluate(part):
    evaluator = FeatureEvaluator(part)
    _compound, shapes = evaluator.evaluate()
    assert shapes, f'{part.name} built no solid: {evaluator.warnings}'
    return evaluator, shapes[0]


def _nurbs_volume(solid):
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_NurbsConvert
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps

    converter = BRepBuilderAPI_NurbsConvert(solid)
    if hasattr(converter, 'Build'):
        converter.Build()
    converted = converter.Shape()
    props = GProp_GProps()
    try:
        brepgprop.VolumeProperties(converted, props, 1e-9)
    except TypeError:
        brepgprop.VolumeProperties(converted, props)
    return float(props.Mass())


def _face_count(shape):
    from OCC.Core.TopAbs import TopAbs_FACE
    from OCC.Core.TopExp import TopExp_Explorer

    n = 0
    explorer = TopExp_Explorer(shape, TopAbs_FACE)
    while explorer.More():
        n += 1
        explorer.Next()
    return n


def _closed_spline_part(nodes_mm, depth_mm, name='Boss', plane='XY'):
    part = _part(name.lower())
    pts = np.array(nodes_mm, dtype=float)

    @part.sketch(getattr(part, f'{plane}_plane'), name='section')
    def section(sk):
        sk.curve_points(pts * mm, closed=True, name='c')
        return sk

    part.extrude(section, depth=depth_mm * mm, name=name)
    return part


def _square_nodes():
    return [(0.0, 0.0), (10.0, 0.0), (10.0, 10.0), (0.0, 10.0)]


class TestSplineExtrudeVolume:
    def test_nurbs_volume_or_cap_area_times_depth(self):
        from OCC.Core.BRepGProp import brepgprop
        from OCC.Core.GProp import GProp_GProps
        from OCC.Core.TopAbs import TopAbs_FACE
        from OCC.Core.TopExp import TopExp_Explorer
        from OCC.Core.TopoDS import topods
        from OCC.Core.BRepAdaptor import BRepAdaptor_Surface
        from OCC.Core.GeomAbs import GeomAbs_Plane, GeomAbs_SurfaceOfExtrusion

        part = _closed_spline_part(_square_nodes(), 8.0)
        _ev, solid = _evaluate(part)
        volume = _nurbs_volume(solid)
        assert _face_count(solid) == 3

        from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_NurbsConvert

        caps = []
        laterals = []
        explorer = TopExp_Explorer(solid, TopAbs_FACE)
        while explorer.More():
            face = topods.Face(explorer.Current())
            surf = BRepAdaptor_Surface(face)
            kind = surf.GetType()
            if kind == GeomAbs_Plane:
                converted = BRepBuilderAPI_NurbsConvert(face).Shape()
                props = GProp_GProps()
                try:
                    brepgprop.SurfaceProperties(converted, props, 1e-9)
                except TypeError:
                    brepgprop.SurfaceProperties(converted, props)
                caps.append(abs(float(props.Mass())))
            elif kind == GeomAbs_SurfaceOfExtrusion:
                laterals.append(face)
                basis = surf.BasisCurve()
                assert basis is not None
                from OCC.Core.GeomAbs import GeomAbs_BSplineCurve
                assert basis.GetType() == GeomAbs_BSplineCurve
            explorer.Next()
        assert len(laterals) == 1
        assert len(caps) == 2
        cap_volume = caps[0] * 8.0
        assert volume == pytest.approx(cap_volume, abs=1e-6)
        assert volume > 0.0
        assert part.has_named_face('Boss.lateral')
        assert part.has_named_face('Boss.top')
        assert part.has_named_face('Boss.bottom')


class TestSplineRevolveFace:
    def test_one_surface_of_revolution(self):
        from OCC.Core.BRepAdaptor import BRepAdaptor_Surface
        from OCC.Core.GeomAbs import GeomAbs_SurfaceOfRevolution
        from OCC.Core.TopAbs import TopAbs_FACE
        from OCC.Core.TopExp import TopExp_Explorer
        from OCC.Core.TopoDS import topods

        part = _part('revolve')
        nodes = np.array([[10.0, 0.0], [20.0, 0.0], [20.0, 10.0], [10.0, 10.0]])

        @part.sketch(part.XZ_plane, name='section')
        def section(sk):
            sk.curve_points(nodes * mm, closed=True, name='c')
            return sk

        part.revolve(section, axis='z', angle=360 * degree, name='Hull')
        _ev, solid = _evaluate(part)
        assert _face_count(solid) == 1
        explorer = TopExp_Explorer(solid, TopAbs_FACE)
        face = topods.Face(explorer.Current())
        kind = BRepAdaptor_Surface(face).GetType()
        assert kind == GeomAbs_SurfaceOfRevolution
        assert part.has_named_face('Hull.lateral')


class TestLoftCorrespondence:
    def test_cycled_square_volume(self):
        square = [(0.0, 0.0), (10.0, 0.0), (10.0, 10.0), (0.0, 10.0)]
        cycled = square[1:] + square[:1]
        part = _part('cycled')

        @part.sketch(part.XY_plane, name='start')
        def start(sk):
            sk.polyline([(x * mm, y * mm) for x, y in square], name='s')
            return sk

        top = part.offset_plane(part.XY_plane, offset=9.76 * mm)

        @part.sketch(top, name='end')
        def end(sk):
            sk.polyline([(x * mm, y * mm) for x, y in cycled], name='e')
            return sk

        part.loft(start, end, name='Prism')
        _ev, solid = _evaluate(part)
        assert _nurbs_volume(solid) == pytest.approx(976.0, rel=1e-6)

    def test_spline_seam_180deg_volume(self):
        # 4-node diamond, 180° seam (nodes cycled by 2). Scale so the
        # corresponded loft is the pinned 2038.0557 mm³ at 10 mm height.
        radius = 8.0 * (2038.0557 / 1749.3333333333335) ** 0.5
        diamond = [(radius, 0.0), (0.0, radius), (-radius, 0.0), (0.0, -radius)]
        seam = diamond[2:] + diamond[:2]
        part = _part('seam')

        @part.sketch(part.XY_plane, name='hub')
        def hub(sk):
            sk.curve_points(np.array(diamond) * mm, closed=True, name='c')
            return sk

        top = part.offset_plane(part.XY_plane, offset=10.0 * mm)

        @part.sketch(top, name='tip')
        def tip(sk):
            sk.curve_points(np.array(seam) * mm, closed=True, name='c')
            return sk

        part.loft(hub, tip, name='Blade')
        _ev, solid = _evaluate(part)
        assert _nurbs_volume(solid) == pytest.approx(2038.0557, rel=1e-6)


class TestBRepCheckRefusals:
    def test_figure_8_bow_tie_collinear_two_node(self):
        part = _part('deg')
        ev = FeatureEvaluator(part)
        cases = {
            'figure-8': [(0.0, 0.0), (0.01, 0.01), (0.0, 0.01), (0.01, 0.0)],
            'bow-tie': [(0.0, 0.0), (0.01, 0.01), (0.01, 0.0), (0.0, 0.01)],
            'collinear': [(0.0, 0.0), (0.01, 0.0), (0.02, 0.0)],
            'closed two-node': [(0.0, 0.0), (0.01, 0.0)],
        }
        for label, nodes in cases.items():
            with pytest.raises(FeatureBuildError, match='BRepCheck_Analyzer'):
                ev._points_curve_face(
                    nodes, True, None,
                    feature='Boss', sketch_name='section', label=label,
                )

    def test_three_collinear_nodes_refuse_at_export(self):
        """Kernel simplicity can refuse first; the exporter still BRepChecks."""
        ev = FeatureEvaluator(_part('collinear'))
        with pytest.raises(FeatureBuildError, match='BRepCheck_Analyzer'):
            ev._points_curve_face(
                [(0.0, 0.0), (0.01, 0.0), (0.02, 0.0)],
                True, None,
                feature='Boss', sketch_name='flat', label='c',
            )


class TestCorrespondenceMapsToFeatureBuildError:
    def test_ambiguous_index_is_feature_build_error(self):
        from kenforma.export.step import FeatureEvaluator as Ev

        reference = [(1.0, 0.0), (0.0, 1.0), (-1.0, 0.0), (0.0, -1.0)]
        angles = (80.0, 5.0, -5.0, 180.0)
        import math
        dirs = [
            (math.cos(math.radians(a)), math.sin(math.radians(a)))
            for a in angles
        ]
        sin5 = math.sin(math.radians(5.0))
        sin80 = math.sin(math.radians(80.0))
        cos5 = math.cos(math.radians(5.0))
        cos80 = math.cos(math.radians(80.0))
        radii = (
            sin5,
            sin5,
            sin80 + sin5,
            sin5 * cos80 + (sin80 + 2.0 * sin5) * cos5,
        )
        tie = [(radii[i] * dirs[i][0], radii[i] * dirs[i][1])
               for i in range(4)]

        part = _part('tie')

        @part.sketch(part.XY_plane, name='ref')
        def ref(sk):
            sk.polyline([(x * mm, y * mm) for x, y in reference], name='r')
            return sk

        top = part.offset_plane(part.XY_plane, offset=10 * mm)

        @part.sketch(top, name='sec')
        def sec(sk):
            sk.polyline([(x * mm, y * mm) for x, y in tie], name='s')
            return sk

        part.loft(ref, sec, name='Tie')
        ev = Ev(part)
        with pytest.raises(FeatureBuildError, match='ambiguous index'):
            ev.evaluate()
        with pytest.raises(CorrespondenceError, match='ambiguous index'):
            from kenforma.sketch.profile_correspondence import centroid_shift
            centroid_shift(tie, reference)


class TestLoftContributedSolid:
    def test_each_loft_contributes_a_solid(self):
        part = _part('solid_loft')
        square = _square_nodes()

        @part.sketch(part.XY_plane, name='a')
        def a(sk):
            sk.polyline([(x * mm, y * mm) for x, y in square], name='s')
            return sk

        top = part.offset_plane(part.XY_plane, offset=10 * mm)

        @part.sketch(top, name='b')
        def b(sk):
            sk.polyline([(x * mm, y * mm) for x, y in square], name='s')
            return sk

        part.loft(a, b, name='Block')
        ev, solid = _evaluate(part)
        ev._require_loft_result_valid(part.features[-1], solid)

        from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeFace
        from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakePolygon
        from OCC.Core.gp import gp_Pnt

        poly = BRepBuilderAPI_MakePolygon()
        for x, y in square:
            poly.Add(gp_Pnt(x, y, 0.0))
        poly.Close()
        face = BRepBuilderAPI_MakeFace(poly.Wire()).Face()
        with pytest.raises(FeatureBuildError, match='contributed no solid'):
            ev._require_loft_result_valid(part.features[-1], face)


class TestCircleEllipseLoftPins:
    def test_circle_and_ellipse_lofts_keep_their_solid(self):
        from OCC.Core.BRepCheck import BRepCheck_Analyzer
        from OCC.Core.BRepGProp import brepgprop
        from OCC.Core.GProp import GProp_GProps
        from tests.test_loft_builds import (
            TestTheNamesMatchTheSolid,
            reducer,
        )

        helper = TestTheNamesMatchTheSolid()
        solid, warnings = helper._solid(reducer())
        volume, faces = helper._measure(solid)
        assert volume == pytest.approx(60061.727, rel=1e-6)
        assert faces == 3
        assert BRepCheck_Analyzer(solid).IsValid()
        assert not any('loft' in w.lower() for w in warnings)

        part = Part(units=UnitSystem(length=inch, angle=degree),
                    name='ellipse_loft', material=Material.aluminum())

        @part.sketch(part.XY_plane, name='large')
        def large(sk):
            o = sk.point(0 * inch, 0 * inch, name='O')
            sk.ellipse(o, 1 * inch, 0.5 * inch, 0 * degree, name='oval')
            return sk

        top = part.offset_plane(part.XY_plane, offset=2 * inch)

        @part.sketch(top, name='small')
        def small(sk):
            o = sk.point(0 * inch, 0 * inch, name='O')
            sk.ellipse(o, 0.5 * inch, 0.25 * inch, 0 * degree, name='oval')
            return sk

        part.loft(large, small, name='Oval')
        ellipse, ellipse_warnings = helper._solid(part)
        ellipse_volume, ellipse_faces = helper._measure(ellipse)
        assert ellipse_volume == pytest.approx(30030.863, rel=1e-6)
        assert ellipse_faces == 3
        assert BRepCheck_Analyzer(ellipse).IsValid()
        assert not any('loft' in w.lower() for w in ellipse_warnings)
        _ = brepgprop, GProp_GProps


class TestMixedLineSplinePlate:
    def test_named_faces_are_present(self):
        part = _part('mixed_plate')

        @part.sketch(part.XY_plane, name='mixed')
        def profile(sk):
            sk.curve_points(
                np.array([[0.0, 0.0], [20.0, 8.0], [40.0, 0.0]]) * mm,
                closed=False, name='suction')
            a = sk.point(40 * mm, 0 * mm, name='A')
            b = sk.point(0 * mm, 0 * mm, name='B')
            sk.line(a, b, name='te')
            return sk

        part.extrude(profile, depth=5 * mm, name='Plate')
        _ev, solid = _evaluate(part)
        assert _nurbs_volume(solid) > 0.0
        for ident in ('Plate.top', 'Plate.bottom', 'Plate.lateral'):
            assert part.has_named_face(ident), ident
        assert _face_count(solid) >= 3


def _square_pts(size):
    return [(0.0, 0.0), (size, 0.0), (size, size), (0.0, size)]


def _polyline_square(sk, size, name='s'):
    sk.polyline([(x * mm, y * mm) for x, y in _square_pts(size)], name=name)


def _loft_to_square(fill, *, height=10.0, top_size=10.0, name='Duct'):
    part = _part(name.lower())

    @part.sketch(part.XY_plane, name='start')
    def start(sk):
        fill(sk)
        return sk

    top = part.offset_plane(part.XY_plane, offset=height * mm)

    @part.sketch(top, name='end')
    def end(sk):
        _polyline_square(sk, top_size, name='e')
        return sk

    part.loft(start, end, name=name)
    return part


class TestSplineHoleAndExtraProfileExport:
    def test_four_arc_hole_is_refused_at_sketch_to_face(self):
        """B1 export: closed spline + 4-arc hole uses main's hole sentence."""
        part = _part('arc_hole')

        @part.sketch(part.XY_plane, name='holed')
        def profile(sk):
            sk.curve_points(
                np.array(_square_pts(20.0)) * mm, closed=True, name='c')
            o = sk.point(10 * mm, 10 * mm, name='H')
            for i, start in enumerate((0, 90, 180, 270)):
                sk.arc(o, 3 * mm, start_angle=start * degree,
                       sweep_angle=90 * degree, name=f'ha{i}')
            return sk

        profile()
        ev = FeatureEvaluator(part)
        ev.evaluate()
        sk, plane = ev._sketches_by_name['holed']
        with pytest.raises(FeatureBuildError, match='profile with a hole'):
            ev._sketch_to_face(sk, plane, part.features[0])


class TestLoftSectionDoesNotDropHoles:
    def test_polyline_with_circle_hole_keeps_mains_sentence(self):
        """B2: 20x20 polyline + r3 circle, lofted to a 10x10 square."""

        def fill(sk):
            _polyline_square(sk, 20.0, name='outer')
            o = sk.point(10 * mm, 10 * mm, name='H')
            sk.circle(o, 3 * mm, name='hole')

        part = _loft_to_square(fill, name='Holed')
        with pytest.raises(FeatureBuildError) as excinfo:
            FeatureEvaluator(part).evaluate()
        assert str(excinfo.value) == (
            "'Holed': sketch 'start' is a profile with a hole. "
            "A loft or sweep of the outer wire alone would drop the hole."
        )

    def test_circle_with_inner_polyline_keeps_mains_sentence(self):
        """B2: outer circle r12 + inner 6x6 polyline, lofted to a square."""

        def fill(sk):
            o = sk.point(0 * mm, 0 * mm, name='O')
            sk.circle(o, 12 * mm, name='outer')
            sk.polyline([
                (-3 * mm, -3 * mm), (3 * mm, -3 * mm),
                (3 * mm, 3 * mm), (-3 * mm, 3 * mm),
            ], name='inner')

        part = _loft_to_square(fill, name='Ring')
        with pytest.raises(FeatureBuildError) as excinfo:
            FeatureEvaluator(part).evaluate()
        assert str(excinfo.value) == (
            "'Ring': sketch 'start' is a profile with a hole. "
            "A loft or sweep of the outer wire alone would drop the hole."
        )

    def test_polyline_plus_disjoint_triangle_keeps_mains_sentence(self):
        """B2: polyline + a disjoint closed line triangle, lofted to a square."""

        def fill(sk):
            _polyline_square(sk, 20.0, name='outer')
            a = sk.point(30 * mm, 0 * mm, name='A')
            b = sk.point(36 * mm, 0 * mm, name='B')
            c = sk.point(33 * mm, 5 * mm, name='C')
            sk.line(a, b, name='t1')
            sk.line(b, c, name='t2')
            sk.line(c, a, name='t3')

        part = _loft_to_square(fill, name='Two')
        with pytest.raises(FeatureBuildError) as excinfo:
            FeatureEvaluator(part).evaluate()
        assert str(excinfo.value) == (
            "'Two': sketch 'start' has more than one outer profile. "
            "A loft section or sweep profile is one closed wire."
        )


class TestLoftWindingUsesPreviousSection:
    def _tilted_plane(self, part, name, angle_deg, origin_m):
        from kenforma.geometry.sketch_frame import SketchPlaneFrame
        from kenforma.part import ReferencePlane
        from kenforma.sketch._base import SketchPlane

        rad = math.radians(angle_deg)
        cos_a, sin_a = math.cos(rad), math.sin(rad)
        return ReferencePlane(
            name=name,
            plane=SketchPlane.XY,
            offset=0.0,
            frame=SketchPlaneFrame(
                origin=origin_m,
                ax_x=(1.0, 0.0, 0.0),
                ax_y=(0.0, cos_a, sin_a),
                normal=(0.0, -sin_a, cos_a),
            ),
        )

    def test_zero_fortyfive_ninety_bend_builds(self):
        """S2: 0/45/90 bend that main builds with plain ThruSections."""
        part = _part('bend')
        # 10×10 mm / R=12 mm scaled so |vol| is the pinned 1802.403 mm³.
        scale = (1802.403 / 358.868105) ** (1.0 / 3.0)
        side = 10.0 * scale
        radius_m = 0.012 * scale

        def _square_on(sk):
            half = side / 2.0
            sk.polyline([
                (-half * mm, -half * mm), (half * mm, -half * mm),
                (half * mm, half * mm), (-half * mm, half * mm),
            ], name='s')

        @part.sketch(part.XY_plane, name='a')
        def a(sk):
            _square_on(sk)
            return sk

        mid = self._tilted_plane(
            part, 'mid', 45.0,
            (0.0, radius_m * (1.0 - math.cos(math.radians(45.0))),
             radius_m * math.sin(math.radians(45.0))),
        )

        @part.sketch(mid, name='b')
        def b(sk):
            _square_on(sk)
            return sk

        end = self._tilted_plane(
            part, 'end', 90.0,
            (0.0, radius_m, 0.0),
        )

        @part.sketch(end, name='c')
        def c(sk):
            _square_on(sk)
            return sk

        part.loft(a, b, c, name='Bend')
        _ev, solid = _evaluate(part)
        from OCC.Core.BRepCheck import BRepCheck_Analyzer
        assert BRepCheck_Analyzer(solid).IsValid()
        assert FeatureEvaluator._solid_volume(solid) > 0.0
        assert FeatureEvaluator._solid_volume(solid) == pytest.approx(
            1802.403, rel=1e-3)
        assert abs(_nurbs_volume(solid)) == pytest.approx(1802.403, rel=1e-3)

    def test_sixty_degree_section_still_builds(self):
        """S2: a 60° section still builds 6000.000 mm³."""
        part = _part('sixty')

        @part.sketch(part.XY_plane, name='a')
        def a(sk):
            _polyline_square(sk, 20.0, name='s')
            return sk

        # 20×20 mm squares on planes 60° apart. Gap is SI metres so the
        # ruled volume is the pinned 6000.000 mm³.
        sixty = self._tilted_plane(part, 'sixty', 60.0, (0.0, 0.0, 0.008452994616666667))

        @part.sketch(sixty, name='b')
        def b(sk):
            _polyline_square(sk, 20.0, name='s')
            return sk

        part.loft(a, b, name='Twist')
        _ev, solid = _evaluate(part)
        assert _nurbs_volume(solid) == pytest.approx(6000.000, rel=1e-3)


class TestPolygonLoftKeepsAuthoredAirfoilSeam:
    def test_cambered_tip_does_not_roll_off_the_trailing_edge(self):
        """A polar restart that worsens pairing is not applied.

        The turbine tip station is ``centroid_shift=4`` of 27 against
        the mean. That roll pairs the trailing edge to a mid-chord
        vertex. A cycled square still rolls: see
        ``test_cycled_square_volume``.
        """
        from tests.bladerow_benchmark import (
            AXIAL_CHORD_MM,
            TURBINE_ANGLE_STATIONS,
            airfoil_points,
            turbine_section_radii,
            turbine_tc,
        )

        ev = FeatureEvaluator(_part('airfoil_corr'))
        extracted = []
        for radius in turbine_section_radii():
            pts = airfoil_points(
                radius, TURBINE_ANGLE_STATIONS, turbine_tc(radius),
                AXIAL_CHORD_MM)
            nodes_2d = [(u / 1000.0, v / 1000.0) for u, v in pts]
            nodes_3d = [(radius, u, v) for u, v in pts]
            extracted.append(('polygon', nodes_2d, nodes_3d))
        rewritten = ev._correspond_loft_sections(extracted)
        assert [item[0] for item in rewritten] == ['polygon'] * 3
        assert rewritten[2][1] == extracted[2][1]

    def test_cycled_square_still_rewrites_to_the_reference_seam(self):
        """Pairing-RMS still accepts a same-shape cyclic restart."""
        ev = FeatureEvaluator(_part('cycle_corr'))
        square = [(0.0, 0.0), (10.0, 0.0), (10.0, 10.0), (0.0, 10.0)]
        cycled = square[1:] + square[:1]
        extracted = [
            ('polygon', list(square),
             [(x, y, 0.0) for x, y in square]),
            ('polygon', list(cycled),
             [(x, y, 9.76) for x, y in cycled]),
        ]
        rewritten = ev._correspond_loft_sections(extracted)
        assert rewritten[1][1] == list(square)


class TestMixedSplinePolygonLoft:
    def test_spline_to_polygon_builds_a_valid_solid(self):
        """#2887: mixed spline/polygon unguided loft is a valid solid."""
        from OCC.Core.BRepCheck import BRepCheck_Analyzer

        part = _part('mixed_loft')

        @part.sketch(part.XY_plane, name='hub')
        def hub(sk):
            sk.curve_points(
                np.array(_square_pts(12.0)) * mm, closed=True, name='c')
            return sk

        top = part.offset_plane(part.XY_plane, offset=10.0 * mm)

        @part.sketch(top, name='tip')
        def tip(sk):
            _polyline_square(sk, 10.0, name='s')
            return sk

        part.loft(hub, tip, name='Blade')
        _ev, solid = _evaluate(part)
        assert BRepCheck_Analyzer(solid).IsValid() is True
        assert bool(solid.Closed()) is True
        volume = _nurbs_volume(solid)
        assert volume == pytest.approx(1456.0, rel=1e-4)
        assert volume > 1213.3
        assert _face_count(solid) == 6
