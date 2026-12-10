"""Part.surface_revolve: a sketch wire revolved into an open surface body.

Authoring (no OCC): the feature registers, refuses a bad angle or axis
before it spends an auto-name, survives pickle and ``.kenforma`` load,
names one ``side_<i>`` per face actually built (on-axis segments mint
no name), refuses a profile on the axis / crossing it / with the axis
normal to the sketch plane, and is left undrawn in the viewport with
its own sentence. B-rep (OCC): an open line revolves to a face of
revolution with the exact area, a closed profile revolves to a closed
shell that is still not a solid, and ``knit(solid=True)`` of that
shell is the exact ring volume. Every pin fails on main (no
``Part.surface_revolve``).
"""

from __future__ import annotations

import math
import pickle
import textwrap

import pytest

from kenforma.part import Material, Part, dump_min_reader
from kenforma.units import (
    UnitSystem, degree, execute_kenforma_source, mm, radian,
)

_R_MM = 10.0
_H_MM = 20.0


def _part() -> Part:
    return Part(
        name='sheet',
        units=UnitSystem(length=mm, angle=degree),
        material=Material.aluminum(),
    )


def _xz_line(part, *, name='edge'):
    """Open line at r = 10 mm from z = 0 to z = 20 mm on XZ."""
    @part.sketch(part.XZ_plane, name=name)
    def edge(sk):
        sk.polyline([(_R_MM * mm, 0 * mm), (_R_MM * mm, _H_MM * mm)],
                    closed=False, name='span')
        return sk
    return edge


def _xz_ring_profile(part, *, name='ring'):
    """Closed 10..15 mm x 0..20 mm rectangle on XZ (a tube section)."""
    @part.sketch(part.XZ_plane, name=name)
    def ring(sk):
        sk.polyline([
            (10 * mm, 0 * mm), (15 * mm, 0 * mm),
            (15 * mm, 20 * mm), (10 * mm, 20 * mm),
        ])
        return sk
    return ring


def _xz_on_axis_rectangle(part, *, name='cup'):
    """Closed 0..10 mm x 0..20 mm rectangle on XZ; one edge on Z."""
    @part.sketch(part.XZ_plane, name=name)
    def cup(sk):
        sk.polyline([
            (0 * mm, 0 * mm), (10 * mm, 0 * mm),
            (10 * mm, 20 * mm), (0 * mm, 20 * mm),
        ])
        return sk
    return cup


def _xz_on_axis_line(part, *, name='spine'):
    """Open line lying on the Z axis, z = 0 to 20 mm."""
    @part.sketch(part.XZ_plane, name=name)
    def spine(sk):
        sk.polyline(
            [(0 * mm, 0 * mm), (0 * mm, 20 * mm)],
            closed=False, name='span')
        return sk
    return spine


def _xz_crossing_line(part, *, name='cross'):
    """Open line on XZ that crosses the Z axis."""
    @part.sketch(part.XZ_plane, name=name)
    def cross(sk):
        sk.polyline(
            [(-5 * mm, 0 * mm), (5 * mm, 20 * mm)],
            closed=False, name='span')
        return sk
    return cross


def _xy_vertical_at_x(part, *, x_mm=5.0, name='rod'):
    """Open line on XY at x = x_mm from y = 0 to y = 20 mm."""
    @part.sketch(part.XY_plane, name=name)
    def rod(sk):
        sk.polyline(
            [(x_mm * mm, 0 * mm), (x_mm * mm, _H_MM * mm)],
            closed=False, name='span')
        return sk
    return rod


def _xz_on_axis_first_rectangle(part, *, name='cup0'):
    """Closed 0..10 × 0..20 on XZ with the on-axis edge first."""
    @part.sketch(part.XZ_plane, name=name)
    def cup(sk):
        sk.polyline([
            (0 * mm, 0 * mm), (0 * mm, 20 * mm),
            (10 * mm, 20 * mm), (10 * mm, 0 * mm),
        ])
        return sk
    return cup


def _xz_line_chain_ring(part, *, name='chain'):
    """Closed 10..15 × 0..20 rectangle on XZ as four sk.line calls."""
    @part.sketch(part.XZ_plane, name=name)
    def ring(sk):
        a = sk.point(10 * mm, 0 * mm)
        b = sk.point(15 * mm, 0 * mm)
        c = sk.point(15 * mm, 20 * mm)
        d = sk.point(10 * mm, 20 * mm)
        sk.line(a, b)
        sk.line(b, c)
        sk.line(c, d)
        sk.line(d, a)
        return sk
    return ring


def _xz_line_chain_crossing(part, *, name='cross_chain'):
    """Closed rectangle on XZ that straddles the Z axis, as sk.line."""
    @part.sketch(part.XZ_plane, name=name)
    def cross(sk):
        a = sk.point(-5 * mm, 0 * mm)
        b = sk.point(5 * mm, 0 * mm)
        c = sk.point(5 * mm, 20 * mm)
        d = sk.point(-5 * mm, 20 * mm)
        sk.line(a, b)
        sk.line(b, c)
        sk.line(c, d)
        sk.line(d, a)
        return sk
    return cross


def _offset_xz_line_at_x0(part, offset_mm=5.0, *, name='edge'):
    """Open line at sketch x = 0 on XZ offset along +Y."""
    plane = part.offset_plane(part.XZ_plane, offset_mm * mm)
    @part.sketch(plane, name=name)
    def edge(sk):
        sk.polyline(
            [(0 * mm, 0 * mm), (0 * mm, _H_MM * mm)],
            closed=False, name='span')
        return sk
    return edge


def _offset_xy_rod_on_y0(part, offset_mm=5.0, *, name='rod'):
    """Open line at sketch y = 0 on XY offset along +Z, about X."""
    plane = part.offset_plane(part.XY_plane, offset_mm * mm)
    @part.sketch(plane, name=name)
    def rod(sk):
        sk.polyline(
            [(0 * mm, 0 * mm), (20 * mm, 0 * mm)],
            closed=False, name='span')
        return sk
    return rod


def _offset_xz_closed_rectangle(part, offset_mm=5.0, *, name='cup'):
    """Closed 0..10 × 0..20 on XZ offset 5 mm along +Y."""
    plane = part.offset_plane(part.XZ_plane, offset_mm * mm)
    @part.sketch(plane, name=name)
    def cup(sk):
        sk.polyline([
            (0 * mm, 0 * mm), (10 * mm, 0 * mm),
            (10 * mm, 20 * mm), (0 * mm, 20 * mm),
        ])
        return sk
    return cup


def _xz_near_axis_rectangle(part, x_mm, *, name='near'):
    """Closed rectangle whose inner edge sits at sketch x = x_mm."""
    @part.sketch(part.XZ_plane, name=name)
    def near(sk):
        x = x_mm * mm
        sk.polyline([
            (x, 0 * mm), (10 * mm, 0 * mm),
            (10 * mm, 20 * mm), (x, 20 * mm),
        ])
        return sk
    return near


def _side_names(registry, stem):
    names = []
    i = 0
    while registry.find(f'{stem}.side_{i}') is not None:
        names.append(f'{stem}.side_{i}')
        i += 1
    return names


def _surfaces():
    import kenforma.part.surfaces as surfaces
    return surfaces


class TestPartSurfaceRevolve:

    def test_it_registers_the_feature(self):
        s = _surfaces()
        part = _part()
        edge = _xz_line(part)
        node = part.surface_revolve(edge, name='Wall')
        assert node.kind == 'surface_revolve'
        assert node.params['sketch'] == 'edge'
        assert node.params['angle_rad'] == pytest.approx(2.0 * math.pi)
        assert node.params['axis'] == 'Z'
        assert node.params['axis_dir'] == [0.0, 0.0, 1.0]
        assert node.params['axis_point'] == [0.0, 0.0, 0.0]
        assert node.params['body_kind'] == s.BODY_KIND_SURFACE
        assert part.get_feature('Wall') is node

    def test_angle_and_axis_are_stored(self):
        part = _part()
        edge = _xz_line(part)
        node = part.surface_revolve(edge, angle=90 * degree, axis='x')
        assert node.params['angle_rad'] == pytest.approx(math.pi / 2.0)
        assert node.params['axis'] == 'X'
        assert node.params['axis_dir'] == [1.0, 0.0, 0.0]

    def test_auto_name_is_surfacerevolve1(self):
        part = _part()
        edge = _xz_line(part)
        assert part.surface_revolve(edge).name == 'SurfaceRevolve1'

    @pytest.mark.parametrize('bad', [0, -10, 361])
    def test_an_angle_out_of_range_is_refused_before_naming(self, bad):
        s = _surfaces()
        part = _part()
        edge = _xz_line(part)
        with pytest.raises(ValueError) as exc:
            part.surface_revolve(edge, angle=bad * degree)
        assert str(exc.value) == s.SURFACE_REVOLVE_BAD_ANGLE
        assert part.surface_revolve(edge).name == 'SurfaceRevolve1'

    def test_a_bare_float_angle_is_refused(self):
        part = _part()
        edge = _xz_line(part)
        with pytest.raises(TypeError, match='Quantity'):
            part.surface_revolve(edge, angle=90.0)

    @pytest.mark.parametrize('bad', ['W', 'XY', None, (0, 0, 1)])
    def test_an_axis_that_is_not_x_y_or_z_is_refused(self, bad):
        s = _surfaces()
        part = _part()
        edge = _xz_line(part)
        with pytest.raises(ValueError) as exc:
            part.surface_revolve(edge, axis=bad)
        assert str(exc.value) == s.SURFACE_REVOLVE_BAD_AXIS
        assert part.surface_revolve(edge).name == 'SurfaceRevolve1'

    def test_pickle_keeps_params(self):
        part = _part()
        edge = _xz_line(part)
        part.surface_revolve(edge, angle=90 * degree, name='Wall')
        restored = pickle.loads(pickle.dumps(part))
        assert restored.get_feature('Wall').params == (
            part.get_feature('Wall').params)

    def test_format_save_load_round_trip(self):
        source = textwrap.dedent('''\
            from kenforma.part import Material, Part
            from kenforma.units import UnitSystem, degree, mm

            part = Part(
                name='sheet',
                units=UnitSystem('mm', 'degree'),
                material=Material.aluminum(),
            )

            @part.sketch(part.XZ_plane)
            def edge(sk):
                sk.polyline(
                    [(10 * mm, 0 * mm), (10 * mm, 20 * mm)],
                    closed=False,
                    name='span',
                )
                return sk

            part.surface_revolve(edge, angle=90 * degree, name='Wall')
        ''')
        loaded = execute_kenforma_source(source)['part']
        node = loaded.get_feature('Wall')
        assert node.kind == 'surface_revolve'
        again = execute_kenforma_source(source)['part']
        assert again.get_feature('Wall').params == node.params

    def test_it_is_a_shipped_kind_with_an_evaluator_branch(self):
        from kenforma.geometry._propagation import UNBUILT_FEATURE_KINDS
        from kenforma.features import get_feature
        from kenforma.geometry.format_spec import (
            SHIPPED_FEATURE_KINDS, step_export_source,
        )
        assert 'surface_revolve' in SHIPPED_FEATURE_KINDS
        assert 'surface_revolve' not in UNBUILT_FEATURE_KINDS
        source = step_export_source()
        assert 'plugin_spec.occ_eval' in source
        assert get_feature('surface_revolve').occ_eval == 'kenforma.export._step.surfaces:build_surface_revolve'
        assert 'def build_surface_revolve(' in source

    def test_propagation_names_one_side_per_segment(self):
        from kenforma.geometry._propagation import propagate_all
        part = _part()
        edge = _xz_line(part)
        ring = _xz_ring_profile(part)
        part.surface_revolve(edge, name='Wall')
        part.surface_revolve(ring, name='Tube')
        registry = propagate_all(part)
        assert registry.find('Wall.side_0') is not None
        assert registry.find('Wall.side_1') is None
        for i in range(4):
            assert registry.find(f'Tube.side_{i}') is not None
        assert registry.find('Tube.side_4') is None

    def test_on_axis_edge_mints_no_dangling_name(self):
        from kenforma.geometry._propagation import propagate_all
        part = _part()
        cup = _xz_on_axis_rectangle(part)
        part.surface_revolve(cup, name='Cup')
        registry = propagate_all(part)
        assert _side_names(registry, 'Cup') == [
            'Cup.side_0', 'Cup.side_1', 'Cup.side_2']

    def test_on_axis_first_edge_compacts_remaining_names(self):
        from kenforma.geometry._propagation import propagate_all
        part = _part()
        cup = _xz_on_axis_first_rectangle(part)
        part.surface_revolve(cup, name='Cup')
        registry = propagate_all(part)
        assert registry.find('Cup.side_0') is not None
        assert _side_names(registry, 'Cup') == [
            'Cup.side_0', 'Cup.side_1', 'Cup.side_2']

    def test_closed_line_chain_names_like_a_polyline(self):
        from kenforma.geometry._propagation import propagate_all
        part = _part()
        ring = _xz_line_chain_ring(part)
        part.surface_revolve(ring, name='Tube')
        registry = propagate_all(part)
        assert _side_names(registry, 'Tube') == [
            'Tube.side_0', 'Tube.side_1', 'Tube.side_2', 'Tube.side_3']

    def test_closed_line_chain_crossing_the_axis_is_refused(self):
        s = _surfaces()
        part = _part()
        cross = _xz_line_chain_crossing(part)
        with pytest.raises(s.SurfaceRevolveError) as exc:
            part.surface_revolve(cross)
        assert exc.value.code == s.SURFACE_REVOLVE_CROSSES_AXIS_CODE
        assert part.surface_revolve(_xz_line(part)).name == 'SurfaceRevolve1'

    def test_offset_xz_line_at_x0_is_not_on_axis(self):
        from kenforma.geometry._propagation import propagate_all
        part = _part()
        edge = _offset_xz_line_at_x0(part)
        node = part.surface_revolve(edge, name='Wall')
        assert node.kind == 'surface_revolve'
        registry = propagate_all(part)
        assert _side_names(registry, 'Wall') == ['Wall.side_0']

    def test_offset_xy_rod_about_x_is_not_on_axis(self):
        from kenforma.geometry._propagation import propagate_all
        part = _part()
        rod = _offset_xy_rod_on_y0(part)
        part.surface_revolve(rod, axis='X', name='Rod')
        registry = propagate_all(part)
        assert _side_names(registry, 'Rod') == ['Rod.side_0']

    def test_offset_xz_closed_rectangle_names_all_four_faces(self):
        from kenforma.geometry._propagation import propagate_all
        part = _part()
        cup = _offset_xz_closed_rectangle(part)
        part.surface_revolve(cup, name='Cup')
        registry = propagate_all(part)
        assert _side_names(registry, 'Cup') == [
            'Cup.side_0', 'Cup.side_1', 'Cup.side_2', 'Cup.side_3']

    def test_face_plane_sketch_is_not_refused_as_on_axis(self):
        from kenforma.geometry._propagation import propagate_all
        part = _part()

        @part.sketch(part.XY_plane, name='pad')
        def pad(sk):
            sk.polyline([
                (0 * mm, 0 * mm), (40 * mm, 0 * mm),
                (40 * mm, 40 * mm), (0 * mm, 40 * mm),
            ])
            return sk

        part.extrude(pad, depth=8 * mm, name='Pad')

        @part.sketch(part.plane_from_face('Pad.top'), name='rod')
        def rod(sk):
            sk.polyline(
                [(0 * mm, 0 * mm), (20 * mm, 0 * mm)],
                closed=False, name='span')
            return sk

        part.surface_revolve(rod, axis='X', name='Rod')
        registry = propagate_all(part)
        assert _side_names(registry, 'Rod') == ['Rod.side_0']

    def test_open_polyline_endpoint_on_the_axis_is_allowed(self):
        from kenforma.geometry._propagation import propagate_all
        part = _part()

        @part.sketch(part.XZ_plane, name='arm')
        def arm(sk):
            sk.polyline(
                [(0 * mm, 0 * mm), (10 * mm, 10 * mm), (10 * mm, 20 * mm)],
                closed=False, name='span')
            return sk

        part.surface_revolve(arm, name='Arm')
        registry = propagate_all(part)
        assert _side_names(registry, 'Arm') == ['Arm.side_0', 'Arm.side_1']

    def test_closed_triangle_touching_the_axis_at_a_vertex_is_allowed(self):
        from kenforma.geometry._propagation import propagate_all
        part = _part()

        @part.sketch(part.XZ_plane, name='wedge')
        def wedge(sk):
            sk.polyline([
                (0 * mm, 0 * mm), (10 * mm, 0 * mm), (10 * mm, 20 * mm),
            ])
            return sk

        part.surface_revolve(wedge, name='Wedge')
        registry = propagate_all(part)
        assert _side_names(registry, 'Wedge') == [
            'Wedge.side_0', 'Wedge.side_1', 'Wedge.side_2']

    def test_on_axis_tolerance_matches_occ_confusion(self):
        from kenforma.geometry._propagation import propagate_all
        s = _surfaces()
        assert s._AXIS_TOL_SI == pytest.approx(1e-10)
        part = _part()
        above = _xz_near_axis_rectangle(part, 2e-7, name='above')
        part.surface_revolve(above, name='Above')
        below = _xz_near_axis_rectangle(part, 5e-8, name='below')
        part.surface_revolve(below, name='Below')
        registry = propagate_all(part)
        assert _side_names(registry, 'Above') == [
            'Above.side_0', 'Above.side_1', 'Above.side_2', 'Above.side_3']
        assert _side_names(registry, 'Below') == [
            'Below.side_0', 'Below.side_1', 'Below.side_2']

    def test_profile_touching_the_axis_at_a_point_is_allowed(self):
        from kenforma.geometry._propagation import propagate_all
        part = _part()

        @part.sketch(part.XZ_plane, name='cone')
        def cone(sk):
            sk.polyline(
                [(0 * mm, 0 * mm), (10 * mm, 20 * mm)],
                closed=False, name='span')
            return sk

        part.surface_revolve(cone, name='Cone')
        registry = propagate_all(part)
        assert registry.find('Cone.side_0') is not None
        assert registry.find('Cone.side_1') is None

    def test_open_profile_on_the_axis_is_refused_before_naming(self):
        s = _surfaces()
        part = _part()
        spine = _xz_on_axis_line(part)
        with pytest.raises(s.SurfaceRevolveError) as exc:
            part.surface_revolve(spine)
        assert exc.value.code == s.SURFACE_REVOLVE_ON_AXIS_CODE
        assert str(exc.value) == s.SURFACE_REVOLVE_ON_AXIS
        assert part.surface_revolve(_xz_line(part)).name == 'SurfaceRevolve1'

    def test_profile_crossing_the_axis_is_refused_before_naming(self):
        s = _surfaces()
        part = _part()
        cross = _xz_crossing_line(part)
        with pytest.raises(s.SurfaceRevolveError) as exc:
            part.surface_revolve(cross)
        assert exc.value.code == s.SURFACE_REVOLVE_CROSSES_AXIS_CODE
        assert str(exc.value) == s.SURFACE_REVOLVE_CROSSES_AXIS
        assert part.surface_revolve(_xz_line(part)).name == 'SurfaceRevolve1'

    def test_axis_perpendicular_to_sketch_plane_is_refused_before_naming(self):
        s = _surfaces()
        part = _part()
        ring = _xz_ring_profile(part)
        with pytest.raises(s.SurfaceRevolveError) as exc:
            part.surface_revolve(ring, axis='Y')
        assert exc.value.code == s.SURFACE_REVOLVE_AXIS_NORMAL_CODE
        assert str(exc.value) == s.SURFACE_REVOLVE_AXIS_NORMAL
        assert part.surface_revolve(ring).name == 'SurfaceRevolve1'

    def test_axis_y_is_stored(self):
        part = _part()
        rod = _xy_vertical_at_x(part)
        node = part.surface_revolve(rod, axis='Y', name='Rod')
        assert node.params['axis'] == 'Y'
        assert node.params['axis_dir'] == [0.0, 1.0, 0.0]

    def test_full_turn_clamp_pins_angle_at_two_pi(self):
        part = _part()
        edge = _xz_line(part)
        node = part.surface_revolve(
            edge, angle=(2.0 * math.pi + 5e-13) * radian)
        assert node.params['angle_rad'] <= 2.0 * math.pi
        assert node.params['angle_rad'] == pytest.approx(2.0 * math.pi)

    def test_dump_min_reader_stays_none_for_surface_revolve(self):
        part = _part()
        part.surface_revolve(_xz_line(part), name='Wall')
        assert dump_min_reader(part) is None

    def test_old_reader_style_load_fails_loudly(self, monkeypatch):
        """No min_reader bump: an old reader has no surface_revolve.

        ``exec`` of the ``.kenforma`` raises AttributeError before any
        feature is stored. dump_min_reader stays None so dumps without
        gated sketch/datum kinds stay byte-identical.
        """
        from kenforma.part import Part

        monkeypatch.delattr(Part, 'surface_revolve')
        source = textwrap.dedent('''\
            from kenforma.part import Material, Part
            from kenforma.units import UnitSystem, degree, mm

            part = Part(
                name='sheet',
                units=UnitSystem('mm', 'degree'),
                material=Material.aluminum(),
            )

            @part.sketch(part.XZ_plane)
            def edge(sk):
                sk.polyline(
                    [(10 * mm, 0 * mm), (10 * mm, 20 * mm)],
                    closed=False,
                    name='span',
                )
                return sk

            part.surface_revolve(edge, name='Wall')
        ''')
        with pytest.raises(AttributeError, match='surface_revolve'):
            execute_kenforma_source(source)

    def test_viewport_leaves_it_undrawn_with_its_own_sentence(self):
        from kenforma.ui.gl.compiler import GlslSdfCompiler
        s = _surfaces()
        part = _part()
        edge = _xz_line(part)
        part.surface_revolve(edge, name='Wall')
        compiler = GlslSdfCompiler()
        compiler.compile(part)
        assert 'Wall' in compiler._viewport_omissions
        reasons = {item[0]: item[2] for item in compiler.last_undrawn}
        assert reasons['Wall'] == s.SURFACE_REVOLVE_VIEWPORT_UNAVAILABLE
        assert s.SURFACE_REVOLVE_VIEWPORT_UNAVAILABLE == (
            'Surface revolve built; viewport preview unavailable '
            'for this body')


def _occ_ready() -> bool:
    try:
        import OCC  # noqa: F401
    except ImportError:
        return False
    return True


def _eval(part):
    from kenforma.export.step import FeatureEvaluator
    return FeatureEvaluator(part, posed=False).evaluate()


def _surface_body(part, name):
    from kenforma.export.step import FeatureEvaluator
    evaluator = FeatureEvaluator(part, posed=False)
    evaluator.evaluate()
    return evaluator._surface_bodies[name]


def _area_mm2(shape) -> float:
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps
    props = GProp_GProps()
    brepgprop.SurfaceProperties(shape, props)
    return props.Mass()


def _count(shape, kind_name) -> int:
    from OCC.Core import TopAbs
    from OCC.Core.TopExp import TopExp_Explorer
    exp = TopExp_Explorer(shape, getattr(TopAbs, kind_name))
    n = 0
    while exp.More():
        n += 1
        exp.Next()
    return n


def _valid(shape) -> bool:
    from OCC.Core.BRepCheck import BRepCheck_Analyzer
    return BRepCheck_Analyzer(shape).IsValid()


@pytest.mark.occ
@pytest.mark.skipif(not _occ_ready(), reason='pythonocc-core is not installed')
class TestSurfaceRevolveBuildsASurface:

    def test_an_open_line_is_a_cylinder_face_not_a_solid(self):
        from kenforma.geometry.measure import MeasureError, mass_properties
        s = _surfaces()
        part = _part()
        part.surface_revolve(_xz_line(part), name='Wall')
        compound, _ = _eval(part)
        assert compound is not None and _valid(compound)
        assert _count(compound, 'TopAbs_SOLID') == 0
        assert _count(compound, 'TopAbs_FACE') == 1
        assert _area_mm2(compound) == pytest.approx(
            2.0 * math.pi * _R_MM * _H_MM, rel=1e-6)
        with pytest.raises(MeasureError) as exc:
            mass_properties(part)
        assert exc.value.code == s.MASS_PROPERTIES_SURFACE_BODY_CODE

    def test_a_quarter_turn_is_a_quarter_of_the_area(self):
        part = _part()
        part.surface_revolve(_xz_line(part), angle=90 * degree, name='Q')
        compound, _ = _eval(part)
        assert _area_mm2(compound) == pytest.approx(
            0.5 * math.pi * _R_MM * _H_MM, rel=1e-6)

    def test_positive_angle_sweeps_toward_plus_y(self):
        """+90° about +Z takes +X to +Y (right-hand rule), not −Y."""
        part = _part()
        part.surface_revolve(_xz_line(part), angle=90 * degree, name='Q')
        compound, _ = _eval(part)
        from OCC.Core.Bnd import Bnd_Box
        from OCC.Core.BRepBndLib import brepbndlib
        box = Bnd_Box()
        brepbndlib.Add(compound, box)
        x0, y0, z0, x1, y1, z1 = box.Get()
        assert (x0, x1) == (pytest.approx(0.0, abs=1e-6),
                            pytest.approx(_R_MM, abs=1e-6))
        assert (y0, y1) == (pytest.approx(0.0, abs=1e-6),
                            pytest.approx(_R_MM, abs=1e-6))
        assert (z0, z1) == (pytest.approx(0.0, abs=1e-6),
                            pytest.approx(_H_MM, abs=1e-6))

    def test_axis_x_revolves_about_world_x(self):
        part = _part()

        @part.sketch(part.XY_plane, name='rod')
        def rod(sk):
            sk.polyline([(0 * mm, 5 * mm), (20 * mm, 5 * mm)],
                        closed=False, name='span')
            return sk

        part.surface_revolve(rod, axis='X', name='Rod')
        compound, _ = _eval(part)
        from OCC.Core.Bnd import Bnd_Box
        from OCC.Core.BRepBndLib import brepbndlib
        box = Bnd_Box()
        brepbndlib.Add(compound, box)
        x0, y0, z0, x1, y1, z1 = box.Get()
        assert (x0, x1) == (pytest.approx(0.0, abs=1e-6),
                            pytest.approx(20.0, abs=1e-6))
        assert (y1 - y0) == pytest.approx(10.0, abs=1e-3)
        assert (z1 - z0) == pytest.approx(10.0, abs=1e-3)
        assert _area_mm2(compound) == pytest.approx(
            2.0 * math.pi * 5.0 * 20.0, rel=1e-6)

    def test_axis_y_revolves_about_world_y(self):
        part = _part()
        part.surface_revolve(_xy_vertical_at_x(part), axis='Y', name='Rod')
        compound, _ = _eval(part)
        from OCC.Core.Bnd import Bnd_Box
        from OCC.Core.BRepBndLib import brepbndlib
        box = Bnd_Box()
        brepbndlib.Add(compound, box)
        x0, y0, z0, x1, y1, z1 = box.Get()
        assert (y0, y1) == (pytest.approx(0.0, abs=1e-6),
                            pytest.approx(_H_MM, abs=1e-6))
        assert (x1 - x0) == pytest.approx(10.0, abs=1e-3)
        assert (z1 - z0) == pytest.approx(10.0, abs=1e-3)
        assert _area_mm2(compound) == pytest.approx(
            2.0 * math.pi * 5.0 * 20.0, rel=1e-6)

    def test_a_closed_profile_is_a_closed_shell_but_still_a_surface(self):
        part = _part()
        part.surface_revolve(_xz_ring_profile(part), name='Tube')
        compound, _ = _eval(part)
        assert _count(compound, 'TopAbs_SOLID') == 0
        assert _count(compound, 'TopAbs_FACE') == 4
        expected = (2.0 * math.pi * 15.0 * 20.0
                    + 2.0 * math.pi * 10.0 * 20.0
                    + 2.0 * math.pi * (15.0 ** 2 - 10.0 ** 2))
        assert _area_mm2(compound) == pytest.approx(expected, rel=1e-6)

    def test_knit_solid_of_the_closed_shell_is_the_ring_volume(self):
        from kenforma.geometry.measure import mass_properties
        part = _part()
        part.surface_revolve(_xz_ring_profile(part), name='Tube')
        part.knit(['Tube'], solid=True, name='Ring')
        props = mass_properties(part)
        assert props.volume == pytest.approx(
            math.pi * (15.0 ** 2 - 10.0 ** 2) * 20.0, rel=1e-6)

    def test_on_axis_edge_builds_three_faces(self):
        from kenforma.geometry.measure import mass_properties
        part = _part()
        part.surface_revolve(_xz_on_axis_rectangle(part), name='Cup')
        compound, _ = _eval(part)
        assert _count(compound, 'TopAbs_SOLID') == 0
        assert _count(compound, 'TopAbs_FACE') == 3
        assert _valid(compound)
        part.knit(['Cup'], solid=True, name='Solid')
        props = mass_properties(part)
        assert props.volume == pytest.approx(
            math.pi * (10.0 ** 2) * 20.0, rel=1e-6)

    def test_partial_closed_profile_knit_solid_is_refused(self):
        from kenforma.export._step.errors import FeatureBuildError
        s = _surfaces()
        part = _part()
        part.surface_revolve(
            _xz_ring_profile(part), angle=90 * degree, name='Tube')
        part.knit(['Tube'], solid=True, name='Cap')
        with pytest.raises(FeatureBuildError) as exc:
            _eval(part)
        assert str(exc.value) == s.KNIT_OPEN_SOLID.format(name='Cap')

    def test_offset_xz_line_at_x0_is_a_cylinder(self):
        part = _part()
        part.surface_revolve(_offset_xz_line_at_x0(part), name='Wall')
        compound, _ = _eval(part)
        assert _count(compound, 'TopAbs_SOLID') == 0
        assert _count(compound, 'TopAbs_FACE') == 1
        assert _valid(compound)
        assert _area_mm2(compound) == pytest.approx(
            2.0 * math.pi * 5.0 * _H_MM, rel=1e-6)

    def test_offset_xy_rod_about_x_is_a_cylinder(self):
        part = _part()
        part.surface_revolve(_offset_xy_rod_on_y0(part), axis='X', name='Rod')
        compound, _ = _eval(part)
        assert _count(compound, 'TopAbs_FACE') == 1
        assert _valid(compound)
        assert _area_mm2(compound) == pytest.approx(
            2.0 * math.pi * 5.0 * 20.0, rel=1e-6)

    def test_offset_xz_closed_rectangle_builds_four_faces(self):
        from kenforma.geometry._propagation import propagate_all
        part = _part()
        part.surface_revolve(_offset_xz_closed_rectangle(part), name='Cup')
        compound, _ = _eval(part)
        assert _count(compound, 'TopAbs_FACE') == 4
        assert _valid(compound)
        registry = propagate_all(part)
        assert len(_side_names(registry, 'Cup')) == 4

    def test_face_plane_rod_is_a_cylinder(self):
        part = _part()

        @part.sketch(part.XY_plane, name='pad')
        def pad(sk):
            sk.polyline([
                (0 * mm, 0 * mm), (40 * mm, 0 * mm),
                (40 * mm, 40 * mm), (0 * mm, 40 * mm),
            ])
            return sk

        part.extrude(pad, depth=8 * mm, name='Pad')

        @part.sketch(part.plane_from_face('Pad.top'), name='rod')
        def rod(sk):
            sk.polyline(
                [(0 * mm, 0 * mm), (20 * mm, 0 * mm)],
                closed=False, name='span')
            return sk

        part.surface_revolve(rod, axis='X', name='Rod')
        shape = _surface_body(part, 'Rod')
        assert _count(shape, 'TopAbs_FACE') == 1
        assert _valid(shape)
        # Pad.top origin is the face centroid (20, 20, 8) mm, so a
        # sketch line on y = 0 about world X is a cylinder of radius
        # hypot(20, 8), not the 8 mm height. A bare XY enum would
        # have put the line on the X axis and refused it.
        assert _area_mm2(shape) == pytest.approx(
            2.0 * math.pi * math.hypot(20.0, 8.0) * 20.0, rel=1e-6)

    def test_closed_line_chain_builds_four_faces(self):
        part = _part()
        part.surface_revolve(_xz_line_chain_ring(part), name='Tube')
        compound, _ = _eval(part)
        assert _count(compound, 'TopAbs_FACE') == 4
        assert _valid(compound)

    def test_builder_refuses_an_empty_shell(self):
        from kenforma.export._step.errors import FeatureBuildError
        from kenforma.part import FeatureNode
        s = _surfaces()
        part = _part()
        spine = _xz_on_axis_line(part)
        spine()
        node = FeatureNode(
            name='Empty',
            kind='surface_revolve',
            params={
                'sketch': 'spine',
                'angle_rad': 2.0 * math.pi,
                'axis': 'Z',
                'axis_point': [0.0, 0.0, 0.0],
                'axis_dir': [0.0, 0.0, 1.0],
                'body_kind': s.BODY_KIND_SURFACE,
            },
        )
        part._register_feature(node)
        with pytest.raises(FeatureBuildError) as exc:
            _eval(part)
        assert exc.value.reason == 'empty_shell'

    def test_builder_refuses_an_invalid_shell(self, monkeypatch):
        from kenforma.export._step import surfaces as step_surf
        from kenforma.export._step.errors import FeatureBuildError
        monkeypatch.setattr(step_surf, '_shape_is_valid', lambda shape: False)
        part = _part()
        part.surface_revolve(_xz_line(part), name='Wall')
        with pytest.raises(FeatureBuildError) as exc:
            _eval(part)
        assert exc.value.reason == 'invalid_shell'

    def test_builder_refuses_an_angle_above_a_full_turn(self):
        from kenforma.export._step.errors import FeatureBuildError
        part = _part()
        node = part.surface_revolve(_xz_line(part), name='Wall')
        node.params['angle_rad'] = 3.0 * math.pi
        with pytest.raises(FeatureBuildError, match='full turn'):
            _eval(part)
