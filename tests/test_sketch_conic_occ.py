"""OCC build path for sk.conic and sk.parabola.

Point-on-curve evaluation, rho=0.5 as a parabola, and a closed
profile that extrudes to a BRepCheck-valid solid.

Requires pythonocc-core 8.0.1.2.
"""

from __future__ import annotations

import pytest

pytestmark = pytest.mark.occ

pytest.importorskip('OCC.Core', reason='pythonocc-core required')

from kenforma.export.step import FeatureEvaluator  # noqa: E402
from kenforma.part import Material, Part  # noqa: E402
from kenforma.sketch._conic import conic_weight, point_on_parabola  # noqa: E402
from kenforma.solver import ConstraintSolver  # noqa: E402
from kenforma.units import UnitSystem, degree, mm  # noqa: E402


def _part(name):
    return Part(
        units=UnitSystem(length=mm, angle=degree),
        name=name,
        material=Material.aluminum(),
    )


def _valid(shape):
    from OCC.Core.BRepCheck import BRepCheck_Analyzer

    assert BRepCheck_Analyzer(shape).IsValid()


def _volume(shape) -> float:
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps

    props = GProp_GProps()
    brepgprop.VolumeProperties(shape, props)
    return float(props.Mass())


def _extrude(part):
    compound, _solids = FeatureEvaluator(part).evaluate()
    return compound


class TestOccPointOnCurve:
    def test_conic_bspline_samples_match_entity(self):
        from OCC.Core.BRepAdaptor import BRepAdaptor_Curve
        from OCC.Core.TopAbs import TopAbs_EDGE
        from OCC.Core.TopExp import TopExp_Explorer
        from OCC.Core.TopoDS import topods

        part = _part('conic_eval')

        @part.sketch(part.XY_plane)
        def profile(sk):
            s = sk.point(0 * mm, 0 * mm, name='S')
            e = sk.point(40 * mm, 0 * mm, name='E')
            a = sk.point(20 * mm, 16 * mm, name='A')
            d = sk.point(0 * mm, 24 * mm, name='D')
            c = sk.point(40 * mm, 24 * mm, name='C')
            sk.conic(s, e, a, rho=0.4, name='Bow')
            sk.line(e, c, name='L1')
            sk.line(c, d, name='L2')
            sk.line(d, s, name='L3')
            return sk

        part.extrude(profile, depth=5 * mm, name='Pad')
        solid = _extrude(part)
        _valid(solid)

        evaluator = FeatureEvaluator(part)
        evaluator.evaluate()
        sk, plane = evaluator._sketches_by_name['profile']
        conic = sk.get_entity('Bow')
        from kenforma.export.sketch_loops import closed_profile_loops

        loop = closed_profile_loops(sk, feature='Pad')[0]
        conic_seg = next(seg for seg in loop.segments if seg[0] == 'conic')
        geom = evaluator._conic_geom(conic_seg, plane)
        assert geom.IsRational()
        assert geom.Degree() == 2
        assert geom.Weight(2) == pytest.approx(conic_weight(0.4))
        for t in (0.0, 0.25, 0.5, 0.75, 1.0):
            occ = geom.Value(t)
            x, y = conic.point_at(t)
            assert occ.X() == pytest.approx(x * 1000.0, abs=1e-6)
            assert occ.Y() == pytest.approx(y * 1000.0, abs=1e-6)

        explorer = TopExp_Explorer(solid, TopAbs_EDGE)
        assert explorer.More()
        BRepAdaptor_Curve(topods.Edge(explorer.Current()))

    def test_rho_half_occ_curve_is_a_parabola(self):
        part = _part('rho_half')

        @part.sketch(part.XY_plane)
        def profile(sk):
            s = sk.point(-20 * mm, 0 * mm, name='S')
            e = sk.point(20 * mm, 0 * mm, name='E')
            a = sk.point(0 * mm, 20 * mm, name='A')
            d = sk.point(-20 * mm, 20 * mm, name='D')
            c = sk.point(20 * mm, 20 * mm, name='C')
            sk.conic(s, e, a, rho=0.5, name='Bow')
            sk.line(e, c, name='L1')
            sk.line(c, d, name='L2')
            sk.line(d, s, name='L3')
            return sk

        part.extrude(profile, depth=4 * mm, name='Pad')
        evaluator = FeatureEvaluator(part)
        evaluator.evaluate()
        sk, plane = evaluator._sketches_by_name['profile']
        from kenforma.export.sketch_loops import closed_profile_loops

        loop = closed_profile_loops(sk, feature='Pad')[0]
        conic_seg = next(seg for seg in loop.segments if seg[0] == 'conic')
        geom = evaluator._conic_geom(conic_seg, plane)
        assert geom.Weight(2) == pytest.approx(1.0)
        # w = 1 is an integral quadratic — a parabola. OCC still
        # stores it as a B-spline; the samples match Geom_Parabola.
        focus = (0.0, 0.0)
        vertex = (0.0, 0.010)
        from kenforma.sketch._conic import parabola_eval, parabola_parameter

        for t in (0.0, 0.25, 0.5, 0.75, 1.0):
            occ = geom.Value(t)
            point = (occ.X() / 1000.0, occ.Y() / 1000.0)
            u = parabola_parameter(focus, vertex, point)
            px, py = parabola_eval(focus, vertex, u)
            assert point[0] == pytest.approx(px, abs=1e-9)
            assert point[1] == pytest.approx(py, abs=1e-9)

    def test_parabola_trimmed_geom(self):
        part = _part('parab_eval')

        @part.sketch(part.XY_plane)
        def profile(sk):
            focus = sk.point(0 * mm, 10 * mm, name='F')
            vertex = sk.point(0 * mm, 0 * mm, name='V')
            start = sk.point(20 * mm, 10 * mm, name='S')
            end = sk.point(-20 * mm, 10 * mm, name='E')
            left = sk.point(-20 * mm, 30 * mm, name='L')
            right = sk.point(20 * mm, 30 * mm, name='R')
            sk.parabola(focus, vertex, start, end, name='Bowl')
            sk.line(end, left, name='L1')
            sk.line(left, right, name='L2')
            sk.line(right, start, name='L3')
            return sk

        part.extrude(profile, depth=3 * mm, name='Pad')
        evaluator = FeatureEvaluator(part)
        evaluator.evaluate()
        sk, plane = evaluator._sketches_by_name['profile']
        from kenforma.export.sketch_loops import closed_profile_loops

        loop = closed_profile_loops(sk, feature='Pad')[0]
        seg = next(item for item in loop.segments if item[0] == 'parabola')
        curve, u0, u1 = evaluator._parabola_edge_args(seg, plane)
        from OCC.Core.GeomAbs import GeomAbs_Parabola
        from OCC.Core.GeomAdaptor import GeomAdaptor_Curve

        assert GeomAdaptor_Curve(curve).GetType() == GeomAbs_Parabola
        bowl = sk.get_entity('Bowl')
        for frac in (0.0, 0.5, 1.0):
            u = u0 + (u1 - u0) * frac
            occ = curve.Value(u)
            px, py = bowl.point_at(u / 1000.0)
            assert occ.X() == pytest.approx(px * 1000.0, abs=1e-6)
            assert occ.Y() == pytest.approx(py * 1000.0, abs=1e-6)


def _edge_ends(edge):
    from OCC.Core.BRep import BRep_Tool
    from OCC.Core.TopExp import topexp

    first = BRep_Tool.Pnt(topexp.FirstVertex(edge, True))
    last = BRep_Tool.Pnt(topexp.LastVertex(edge, True))
    return ((first.X(), first.Y(), first.Z()),
            (last.X(), last.Y(), last.Z()))


def _write_solved(sk, result):
    for name, (x, y) in result.positions.items():
        if name == 'origin':
            continue
        point = sk._points.get(name)
        if point is not None:
            point._x_si = x
            point._y_si = y


def _parabola_edge_and_wants(evaluator, sk, plane, name='Bowl'):
    from kenforma.export.sketch_loops import closed_profile_loops

    loop = closed_profile_loops(sk, feature='Pad')[0]
    seg = next(item for item in loop.segments if item[0] == 'parabola')
    edge = evaluator._make_parabola_edge(seg, plane, loop.label)
    want0 = evaluator._project_to_3d(plane, float(seg[1]), float(seg[2]))
    want1 = evaluator._project_to_3d(plane, float(seg[3]), float(seg[4]))
    return edge, want0, want1


class TestOccEndsMatchSketch:
    def test_xy_parabola_edge_ends_match_sketch_points(self):
        part = _part('parab_ends')

        @part.sketch(part.XY_plane)
        def profile(sk):
            focus = sk.point(0 * mm, 10 * mm, name='F')
            vertex = sk.point(0 * mm, 0 * mm, name='V')
            start = sk.point(20 * mm, 10 * mm, name='S')
            end = sk.point(-20 * mm, 10 * mm, name='E')
            left = sk.point(-20 * mm, 30 * mm, name='L')
            right = sk.point(20 * mm, 30 * mm, name='R')
            sk.parabola(focus, vertex, start, end, name='Bowl')
            sk.line(end, left, name='L1')
            sk.line(left, right, name='L2')
            sk.line(right, start, name='L3')
            return sk

        part.extrude(profile, depth=3 * mm, name='Pad')
        evaluator = FeatureEvaluator(part)
        evaluator.evaluate()
        sk, plane = evaluator._sketches_by_name['profile']
        edge, want0, want1 = _parabola_edge_and_wants(evaluator, sk, plane)
        got0, got1 = _edge_ends(edge)
        assert got0 == pytest.approx(want0, abs=1e-3)
        assert got1 == pytest.approx(want1, abs=1e-3)

    def test_solve_moved_vertex_keeps_ends_and_occ_edge_ends(self):
        part = _part('parab_moved')

        @part.sketch(part.XY_plane)
        def profile(sk):
            focus = sk.point(0 * mm, 10 * mm, name='F')
            vertex = sk.point(0 * mm, 0 * mm, name='V')
            start = sk.point(20 * mm, 10 * mm, name='S')
            end = sk.point(-20 * mm, 10 * mm, name='E')
            left = sk.point(-20 * mm, 30 * mm, name='L')
            right = sk.point(20 * mm, 30 * mm, name='R')
            sk.parabola(focus, vertex, start, end, name='Bowl')
            sk.line(end, left, name='L1')
            sk.line(left, right, name='L2')
            sk.line(right, start, name='L3')
            sk.constrain(sk.fixed_point(focus), sk.fixed_point(left),
                         sk.fixed_point(right))
            vertex._y_si = 0.002
            sk.constrain(sk.fixed_point(vertex))
            result = ConstraintSolver().solve(sk)
            assert result.converged
            _write_solved(sk, result)
            return sk

        part.extrude(profile, depth=3 * mm, name='Pad')
        evaluator = FeatureEvaluator(part)
        evaluator.evaluate()
        sk, plane = evaluator._sketches_by_name['profile']
        start, end = sk.get_entity('S'), sk.get_entity('E')
        focus, vertex = sk.get_entity('F'), sk.get_entity('V')
        assert point_on_parabola(
            (focus.x, focus.y), (vertex.x, vertex.y), (start.x, start.y))
        assert point_on_parabola(
            (focus.x, focus.y), (vertex.x, vertex.y), (end.x, end.y))
        edge, want0, want1 = _parabola_edge_and_wants(evaluator, sk, plane)
        got0, got1 = _edge_ends(edge)
        assert got0 == pytest.approx(want0, abs=1e-3)
        assert got1 == pytest.approx(want1, abs=1e-3)

    def test_xz_asymmetric_parabola_edge_ends_match_sketch_points(self):
        part = _part('parab_xz')

        @part.sketch(part.XZ_plane)
        def profile(sk):
            focus = sk.point(0 * mm, 10 * mm, name='F')
            vertex = sk.point(0 * mm, 0 * mm, name='V')
            start = sk.point(20 * mm, 10 * mm, name='S')
            end = sk.point(-10 * mm, 2.5 * mm, name='E')
            left = sk.point(-10 * mm, 24 * mm, name='L')
            right = sk.point(20 * mm, 24 * mm, name='R')
            sk.parabola(focus, vertex, start, end, name='Bowl')
            sk.line(end, left, name='L1')
            sk.line(left, right, name='L2')
            sk.line(right, start, name='L3')
            return sk

        part.extrude(profile, depth=4 * mm, name='Pad')
        solid = _extrude(part)
        _valid(solid)
        evaluator = FeatureEvaluator(part)
        evaluator.evaluate()
        sk, plane = evaluator._sketches_by_name['profile']
        start, end = sk.get_entity('S'), sk.get_entity('E')
        want_s = evaluator._project_to_3d(plane, start.x, start.y)
        want_e = evaluator._project_to_3d(plane, end.x, end.y)
        assert want_s != pytest.approx(want_e, abs=1e-3)
        edge, want0, want1 = _parabola_edge_and_wants(evaluator, sk, plane)
        got0, got1 = _edge_ends(edge)
        assert got0 == pytest.approx(want0, abs=1e-3)
        assert got1 == pytest.approx(want1, abs=1e-3)
        assert got0 == pytest.approx(want_s, abs=1e-3)
        assert got1 == pytest.approx(want_e, abs=1e-3)

    def test_swapped_ends_parabola_builds_and_ends_match(self):
        """Drawn end-to-start (u0 > u1): reverse + cumOri, ends match."""
        part = _part('parab_swapped')

        @part.sketch(part.XY_plane)
        def profile(sk):
            focus = sk.point(0 * mm, 10 * mm, name='F')
            vertex = sk.point(0 * mm, 0 * mm, name='V')
            start = sk.point(-20 * mm, 10 * mm, name='S')
            end = sk.point(20 * mm, 10 * mm, name='E')
            left = sk.point(-20 * mm, 30 * mm, name='L')
            right = sk.point(20 * mm, 30 * mm, name='R')
            sk.parabola(focus, vertex, start, end, name='Bowl')
            sk.line(end, right, name='L1')
            sk.line(right, left, name='L2')
            sk.line(left, start, name='L3')
            return sk

        part.extrude(profile, depth=3 * mm, name='Pad')
        solid = _extrude(part)
        _valid(solid)
        evaluator = FeatureEvaluator(part)
        evaluator.evaluate()
        sk, plane = evaluator._sketches_by_name['profile']
        from kenforma.export.sketch_loops import closed_profile_loops

        loop = closed_profile_loops(sk, feature='Pad')[0]
        seg = next(item for item in loop.segments if item[0] == 'parabola')
        _curve, u0, u1 = evaluator._parabola_edge_args(seg, plane)
        assert u0 > u1
        edge, want0, want1 = _parabola_edge_and_wants(evaluator, sk, plane)
        got0, got1 = _edge_ends(edge)
        assert got0 == pytest.approx(want0, abs=1e-3)
        assert got1 == pytest.approx(want1, abs=1e-3)
        start, end = sk.get_entity('S'), sk.get_entity('E')
        want_s = evaluator._project_to_3d(plane, start.x, start.y)
        want_e = evaluator._project_to_3d(plane, end.x, end.y)
        assert got0 == pytest.approx(want_s, abs=1e-3)
        assert got1 == pytest.approx(want_e, abs=1e-3)

    def test_just_converged_solve_builds(self):
        """A leftover above 1e-8 RMS and below 1e-6 OCC still builds."""
        part = _part('parab_just_converged')

        @part.sketch(part.XY_plane)
        def profile(sk):
            focus = sk.point(0 * mm, 10 * mm, name='F')
            vertex = sk.point(0 * mm, 0 * mm, name='V')
            start = sk.point(20 * mm, 10 * mm, name='S')
            end = sk.point(-20 * mm, 10 * mm, name='E')
            left = sk.point(-20 * mm, 30 * mm, name='L')
            right = sk.point(20 * mm, 30 * mm, name='R')
            sk.parabola(focus, vertex, start, end, name='Bowl')
            sk.line(end, left, name='L1')
            sk.line(left, right, name='L2')
            sk.line(right, start, name='L3')
            sk.constrain(sk.fixed_point(focus), sk.fixed_point(left),
                         sk.fixed_point(right))
            vertex._y_si = 0.002
            sk.constrain(sk.fixed_point(vertex))
            result = ConstraintSolver().solve(sk)
            assert result.converged
            _write_solved(sk, result)
            start._y_si += 1e-7
            return sk

        part.extrude(profile, depth=3 * mm, name='Pad')
        evaluator = FeatureEvaluator(part)
        evaluator.evaluate()
        sk, plane = evaluator._sketches_by_name['profile']
        start, end = sk.get_entity('S'), sk.get_entity('E')
        focus, vertex = sk.get_entity('F'), sk.get_entity('V')
        xy = ((focus.x, focus.y), (vertex.x, vertex.y), (start.x, start.y))
        assert point_on_parabola(*xy)
        assert not point_on_parabola(*xy, tol=1e-9)
        assert point_on_parabola(
            (focus.x, focus.y), (vertex.x, vertex.y), (end.x, end.y))
        edge, want0, want1 = _parabola_edge_and_wants(evaluator, sk, plane)
        got0, got1 = _edge_ends(edge)
        assert got0 == pytest.approx(want0, abs=1e-3)
        assert got1 == pytest.approx(want1, abs=1e-3)

    def test_yz_asymmetric_parabola_edge_ends_match_sketch_points(self):
        part = _part('parab_yz')

        @part.sketch(part.YZ_plane)
        def profile(sk):
            focus = sk.point(0 * mm, 10 * mm, name='F')
            vertex = sk.point(0 * mm, 0 * mm, name='V')
            start = sk.point(20 * mm, 10 * mm, name='S')
            end = sk.point(-10 * mm, 2.5 * mm, name='E')
            left = sk.point(-10 * mm, 24 * mm, name='L')
            right = sk.point(20 * mm, 24 * mm, name='R')
            sk.parabola(focus, vertex, start, end, name='Bowl')
            sk.line(end, left, name='L1')
            sk.line(left, right, name='L2')
            sk.line(right, start, name='L3')
            return sk

        part.extrude(profile, depth=4 * mm, name='Pad')
        solid = _extrude(part)
        _valid(solid)
        evaluator = FeatureEvaluator(part)
        evaluator.evaluate()
        sk, plane = evaluator._sketches_by_name['profile']
        start, end = sk.get_entity('S'), sk.get_entity('E')
        want_s = evaluator._project_to_3d(plane, start.x, start.y)
        want_e = evaluator._project_to_3d(plane, end.x, end.y)
        assert want_s != pytest.approx(want_e, abs=1e-3)
        edge, want0, want1 = _parabola_edge_and_wants(evaluator, sk, plane)
        got0, got1 = _edge_ends(edge)
        assert got0 == pytest.approx(want0, abs=1e-3)
        assert got1 == pytest.approx(want1, abs=1e-3)
        assert got0 == pytest.approx(want_s, abs=1e-3)
        assert got1 == pytest.approx(want_e, abs=1e-3)


class TestExtrudeValid:
    def test_conic_profile_extrudes_valid(self):
        part = _part('conic_pad')

        @part.sketch(part.XY_plane)
        def profile(sk):
            s = sk.point(0 * mm, 0 * mm, name='S')
            e = sk.point(40 * mm, 0 * mm, name='E')
            a = sk.point(20 * mm, 16 * mm, name='A')
            d = sk.point(0 * mm, 24 * mm, name='D')
            c = sk.point(40 * mm, 24 * mm, name='C')
            sk.conic(s, e, a, rho=0.5, name='Bow')
            sk.line(e, c, name='L1')
            sk.line(c, d, name='L2')
            sk.line(d, s, name='L3')
            return sk

        part.extrude(profile, depth=8 * mm, name='Pad')
        solid = _extrude(part)
        _valid(solid)
        assert _volume(solid) > 0.0

    def test_parabola_profile_extrudes_valid(self):
        part = _part('parab_pad')

        @part.sketch(part.XY_plane)
        def profile(sk):
            focus = sk.point(0 * mm, 10 * mm, name='F')
            vertex = sk.point(0 * mm, 0 * mm, name='V')
            start = sk.point(20 * mm, 10 * mm, name='S')
            end = sk.point(-20 * mm, 10 * mm, name='E')
            left = sk.point(-20 * mm, 28 * mm, name='L')
            right = sk.point(20 * mm, 28 * mm, name='R')
            sk.parabola(focus, vertex, start, end, name='Bowl')
            sk.line(end, left, name='L1')
            sk.line(left, right, name='L2')
            sk.line(right, start, name='L3')
            return sk

        part.extrude(profile, depth=6 * mm, name='Pad')
        solid = _extrude(part)
        _valid(solid)
        assert _volume(solid) > 0.0

    def test_step_export_of_the_brep_succeeds(self, tmp_path):
        from kenforma.export import export_step

        part = _part('conic_step')

        @part.sketch(part.XY_plane)
        def profile(sk):
            s = sk.point(0 * mm, 0 * mm, name='S')
            e = sk.point(30 * mm, 0 * mm, name='E')
            a = sk.point(15 * mm, 12 * mm, name='A')
            d = sk.point(0 * mm, 18 * mm, name='D')
            c = sk.point(30 * mm, 18 * mm, name='C')
            sk.conic(s, e, a, name='Bow')
            sk.line(e, c, name='L1')
            sk.line(c, d, name='L2')
            sk.line(d, s, name='L3')
            return sk

        part.extrude(profile, depth=5 * mm, name='Pad')
        written = export_step(part, tmp_path / 'conic.step')
        assert written.success, written.errors
        assert (tmp_path / 'conic.step').stat().st_size > 0
