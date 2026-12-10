"""Part.pipe_run and kenforma.routing.weldment (pipe-routing M1, l39_535).

Pure-Python tests pin the fillet geometry and the ASME B16.9 elbow
radii. The ``occ`` tests build real solids: the pipe volume must equal
wall area x centerline length (Pappus), the wire must be G1 at every
leg/bend joint, and a plain ``polyline_path`` sweep must still mitre.
"""

import math

import pytest

from kenforma.part import Material, Part
from kenforma.pipe import pipe_size
from kenforma.routing import RouteError, elbow_radius, fillet_route
from kenforma.units import UnitSystem, degree, inch, mm

L_PATH = [(0.0, 0.0, 0.0), (0.0, 0.0, 0.3), (0.3, 0.0, 0.3),
          (0.3, 0.4, 0.3)]


def _part():
    return Part(name='pr', material=Material.steel(),
                units=UnitSystem(length=mm, angle=degree))


def _q(points_si):
    return [tuple(c * 1000.0 * mm for c in p) for p in points_si]


def _close(a, b, tol=1e-12):
    return all(abs(x - y) <= tol for x, y in zip(a, b))


class TestElbowRadius:
    @pytest.mark.parametrize('nps, a_in', [
        (0.5, 1.50), (1.0, 1.50), (1.25, 1.88), (2.0, 3.00),
        (4.0, 6.00), (6.0, 9.00), (12.0, 18.00), (24.0, 36.00)])
    def test_lr_reads_b16_9_center_to_end(self, nps, a_in):
        assert elbow_radius(nps, 'LR') == a_in

    @pytest.mark.parametrize('nps', [1.0, 1.5, 2.0, 8.0, 24.0])
    def test_sr_is_one_times_nps(self, nps):
        assert elbow_radius(nps, 'sr') == nps

    def test_sr_refuses_below_nps_1(self):
        with pytest.raises(RouteError) as err:
            elbow_radius(0.5, 'SR')
        assert err.value.code == 'elbow_size'

    def test_unknown_size_and_kind_refused(self):
        with pytest.raises(RouteError) as err:
            elbow_radius(30, 'LR')
        assert err.value.code == 'elbow_size'
        with pytest.raises(RouteError) as err:
            elbow_radius(2, '3D')
        assert err.value.code == 'elbow_kind'


class TestFilletRoute:
    def test_l_bend_setbacks_and_tangent_arc(self):
        r = 0.05
        segs = fillet_route(L_PATH[:3], r)
        assert [s.kind for s in segs] == ['line', 'arc', 'line']
        line1, arc, line2 = segs
        assert _close(line1.end, (0.0, 0.0, 0.3 - r))
        assert _close(arc.start, line1.end)
        assert _close(arc.end, (r, 0.0, 0.3))
        assert _close(line2.start, arc.end)
        assert _close(arc.center, (r, 0.0, 0.3 - r))
        assert math.isclose(arc.angle_rad, math.pi / 2, abs_tol=1e-12)
        for p in (arc.start, arc.mid, arc.end):
            assert math.isclose(math.dist(p, arc.center), r, abs_tol=1e-12)
        assert math.isclose(arc.length_si, r * math.pi / 2, abs_tol=1e-12)

    def test_oblique_bend_setback_is_r_tan_half_angle(self):
        r = 0.02
        segs = fillet_route([(0, 0, 0), (0.1, 0, 0), (0.2, 0.1, 0.05)], r)
        arc = segs[1]
        theta = arc.angle_rad
        assert math.isclose(math.dist((0.1, 0, 0), arc.start),
                            r * math.tan(theta / 2), abs_tol=1e-12)
        assert math.isclose(math.dist((0.1, 0, 0), arc.end),
                            r * math.tan(theta / 2), abs_tol=1e-12)

    def test_total_length_matches_closed_form(self):
        r = 0.0762
        segs = fillet_route(L_PATH, r)
        expect = 1.0 - 4 * r + 2 * r * math.pi / 2
        assert math.isclose(sum(s.length_si for s in segs), expect,
                            abs_tol=1e-12)

    def test_collinear_waypoint_gets_no_bend(self):
        segs = fillet_route([(0, 0, 0), (0, 0, 0.1), (0, 0, 0.3)], 0.05)
        assert [s.kind for s in segs] == ['line']
        assert _close(segs[0].end, (0, 0, 0.3))

    def test_bends_that_exactly_fill_a_leg_leave_no_zero_line(self):
        r = 0.05
        segs = fillet_route([(0, 0, 0), (0, 0, 0.1), (0.1, 0, 0.1),
                             (0.1, 0, 0.2)], r)
        assert [s.kind for s in segs] == ['line', 'arc', 'arc', 'line']

    @pytest.mark.parametrize('points, radius, code', [
        ([(0, 0, 0)], 0.01, 'too_few'),
        ([(0, 0, 0), (0, 0, 0.1)], 0.0, 'radius'),
        ([(0, 0, 0), (0, 0, 0.1)], float('nan'), 'radius'),
        ([(0, 0, 0), (0, 0, 0), (0, 0, 0.1)], 0.01, 'zero_leg'),
        ([(0, 0, 0), (0, 0, 0.1), (0, 0, 0)], 0.01, 'reversal'),
        ([(0, 0, 0), (0, 0, 0.1), (0.05, 0, 0.1), (0.05, 0, 0.2)],
         0.03, 'leg_short'),
    ])
    def test_refusals_name_the_reason(self, points, radius, code):
        with pytest.raises(RouteError) as err:
            fillet_route(points, radius)
        assert err.value.code == code


class TestPipeRunApi:
    def test_builds_path_plane_section_and_sweep(self):
        part = _part()
        node = part.pipe_run(_q(L_PATH), pipe_size(2, 40), name='Run')
        assert node.name == 'Run' and node.kind == 'sweep'
        path = part.get_feature('Run_path')
        assert path.kind == 'polyline_path'
        assert math.isclose(path.params['bend_radius_si'], 3.0 * 0.0254)
        assert node.params['path_feature'] == 'Run_path'

    def test_sr_and_explicit_radius(self):
        part = _part()
        part.pipe_run(_q(L_PATH), pipe_size(2, 40), elbow='SR', name='A')
        part.pipe_run(_q(L_PATH), pipe_size(2, 40), bend_radius=40 * mm,
                      name='B')
        assert math.isclose(
            part.get_feature('A_path').params['bend_radius_si'], 0.0508)
        assert math.isclose(
            part.get_feature('B_path').params['bend_radius_si'], 0.04)

    def test_plain_polyline_path_stores_no_bend_radius(self):
        part = _part()
        path = part.polyline_path(_q(L_PATH), name='P')
        assert 'bend_radius_si' not in path.params

    def test_refusals(self):
        part = _part()
        with pytest.raises(TypeError, match='PipeSize'):
            part.pipe_run(_q(L_PATH), 2.375, name='X')
        with pytest.raises(ValueError, match='half the pipe OD'):
            part.pipe_run(_q(L_PATH), pipe_size(2, 40),
                          bend_radius=20 * mm, name='Y')
        with pytest.raises(RouteError) as err:
            part.pipe_run(_q([(0, 0, 0), (0, 0, 0.05), (0.3, 0, 0.05)]),
                          pipe_size(2, 40), name='Z')
        assert err.value.code == 'leg_short'
        assert 'Z' not in [f.name for f in part.features]


def _solid_and_spine(part, name):
    from kenforma.export.step import FeatureEvaluator
    ev = FeatureEvaluator(part)
    _, shapes = ev.evaluate()
    wire = ev._polyline_wire_from_params(part.get_feature(name).params)
    return shapes[0], wire


def _volume(shape):
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps
    props = GProp_GProps()
    brepgprop.VolumeProperties(shape, props)
    return props.Mass()


@pytest.mark.occ
class TestPipeRunOcc:
    def test_volume_is_wall_area_times_centerline(self):
        pipe = pipe_size(2, 40)
        part = _part()
        part.pipe_run(_q(L_PATH), pipe, name='Run')
        shape, _ = _solid_and_spine(part, 'Run_path')
        r = 3.0 * 25.4
        length = 1000.0 - 4 * r + 2 * r * math.pi / 2
        area = math.pi / 4 * ((pipe.OD * 25.4) ** 2 - (pipe.ID * 25.4) ** 2)
        assert math.isclose(_volume(shape), area * length, rel_tol=1e-6)

    def test_spine_is_g1_with_arc_edges(self):
        from OCC.Core.BRepAdaptor import BRepAdaptor_Curve
        from OCC.Core.GeomAbs import GeomAbs_Circle, GeomAbs_Line
        from OCC.Core.TopAbs import TopAbs_EDGE
        from OCC.Core.TopExp import TopExp_Explorer
        from OCC.Core.TopoDS import topods
        from OCC.Core.gp import gp_Pnt, gp_Vec

        part = _part()
        part.pipe_run(_q(L_PATH), pipe_size(2, 40), name='Run')
        _, wire = _solid_and_spine(part, 'Run_path')
        curves = []
        exp = TopExp_Explorer(wire, TopAbs_EDGE)
        while exp.More():
            curves.append(BRepAdaptor_Curve(topods.Edge(exp.Current())))
            exp.Next()
        kinds = [c.GetType() for c in curves]
        assert kinds == [GeomAbs_Line, GeomAbs_Circle, GeomAbs_Line,
                         GeomAbs_Circle, GeomAbs_Line]
        for a, b in zip(curves, curves[1:]):
            pa, va = gp_Pnt(), gp_Vec()
            pb, vb = gp_Pnt(), gp_Vec()
            a.D1(a.LastParameter(), pa, va)
            b.D1(b.FirstParameter(), pb, vb)
            assert pa.Distance(pb) < 1e-6
            assert va.Normalized().Dot(vb.Normalized()) > 1 - 1e-9

    def test_plain_polyline_sweep_still_mitres(self):
        pipe = pipe_size(2, 40)
        part = _part()
        path = part.polyline_path(_q(L_PATH[:3]), name='P')

        @part.sketch(part.XY_plane, name='sec')
        def sec(sk):
            o = sk.point(0 * mm, 0 * mm, name='O')
            sk.circle(o, radius=pipe.OD / 2 * inch, name='outer')
            return sk

        part.sweep(sec, path_feature=path, thin=pipe.wall * inch,
                   thin_dir='inside', name='Pipe')
        shape, wire = _solid_and_spine(part, 'P')
        from OCC.Core.TopAbs import TopAbs_EDGE
        from OCC.Core.TopExp import TopExp_Explorer
        n = 0
        exp = TopExp_Explorer(wire, TopAbs_EDGE)
        while exp.More():
            n += 1
            exp.Next()
        assert n == 2
        area = math.pi / 4 * ((pipe.OD * 25.4) ** 2 - (pipe.ID * 25.4) ** 2)
        assert not math.isclose(_volume(shape), area * (600 - 2 * 76.2
                                + 76.2 * math.pi / 2), rel_tol=1e-3)
