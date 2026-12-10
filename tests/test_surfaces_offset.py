"""Part.surface_offset: a planar named face offset into a new surface body.

Ported from the reviewed offset logic of #3660 (8d7ad4d2), re-cut on
main. Authoring: the feature registers, refuses a zero distance, a bare
float and a multi-face selection before it spends an auto-name, survives
pickle and ``.kenforma`` load, names one ``face`` while the host keeps
its names, and is left undrawn in the viewport with its own sentence.
B-rep (OCC): a box top offset by +5 mm / -5 mm is the same 10 x 10 mm
plane at z = 15 / 5 mm, the host solid is not consumed, an extruded
surface wall moves along its own normal, and a cylindrical face is
refused at the call before any state changes. Every pin fails on main
(no ``Part.surface_offset``).
"""

from __future__ import annotations

import pickle
import textwrap

import pytest

from kenforma.part import Material, Part
from kenforma.units import UnitSystem, degree, execute_kenforma_source, mm


def _need():
    """Fail (not error) on a tree that lacks ``Part.surface_offset``."""
    assert hasattr(Part, 'surface_offset'), (
        'Part.surface_offset is missing on this tree')


def _part() -> Part:
    _need()
    return Part(
        name='block',
        units=UnitSystem(length=mm, angle=degree),
        material=Material.aluminum(),
    )


def _boss(part, *, name='Boss'):
    @part.sketch(part.XY_plane, name='outline')
    def outline(sk):
        sk.polyline([
            (0 * mm, 0 * mm), (10 * mm, 0 * mm),
            (10 * mm, 10 * mm), (0 * mm, 10 * mm),
        ])
        return sk
    return part.extrude(outline, depth=10 * mm, name=name)


def _wall(part, *, name='Wall'):
    """Open line (0,0)-(10,0) on XY swept 10 mm along +Z: the y = 0 plane."""
    @part.sketch(part.XY_plane, name='edge')
    def edge(sk):
        sk.polyline([(0 * mm, 0 * mm), (10 * mm, 0 * mm)],
                    closed=False, name='span')
        return sk
    return part.surface_extrude(edge, depth=10 * mm, name=name)


def _surfaces():
    import kenforma.part.surfaces as surfaces
    return surfaces


def _assert_refused_before_naming(part, call, message):
    next_name = part._next_auto_name('SurfaceOffset')
    before = [node.name for node in part.features]
    with pytest.raises(ValueError) as exc:
        call()
    assert str(exc.value) == message
    assert part._next_auto_name('SurfaceOffset') == next_name
    assert [node.name for node in part.features] == before


class TestPartSurfaceOffset:

    def test_it_registers_the_feature(self):
        s = _surfaces()
        part = _part()
        _boss(part)
        node = part.surface_offset('Boss.top', 5 * mm, name='Raised')
        assert node.kind == 'surface_offset'
        assert node.params['face'] == 'Boss.top'
        assert node.params['distance_si'] == pytest.approx(0.005)
        assert node.params['body_kind'] == s.BODY_KIND_SURFACE
        assert part.get_feature('Raised') is node

    def test_auto_name_is_surfaceoffset1(self):
        part = _part()
        _boss(part)
        assert part.surface_offset('Boss.top', 5 * mm).name == 'SurfaceOffset1'

    def test_a_negative_distance_is_stored_signed(self):
        part = _part()
        _boss(part)
        node = part.surface_offset('Boss.top', -2 * mm, name='Down')
        assert node.params['distance_si'] == pytest.approx(-0.002)

    def test_a_bare_float_is_refused(self):
        part = _part()
        _boss(part)
        with pytest.raises(TypeError, match='Quantity'):
            part.surface_offset('Boss.top', 5.0)

    def test_zero_distance_is_refused_before_naming(self):
        s = _surfaces()
        part = _part()
        _boss(part)
        _assert_refused_before_naming(
            part, lambda: part.surface_offset('Boss.top', 0 * mm),
            s.OFFSET_ZERO)

    def test_two_faces_are_refused_before_naming(self):
        s = _surfaces()
        part = _part()
        _boss(part)
        _assert_refused_before_naming(
            part,
            lambda: part.surface_offset(['Boss.top', 'Boss.bottom'], 5 * mm),
            s.OFFSET_NO_FACE)

    def test_messages_are_published(self):
        _need()
        s = _surfaces()
        assert s.OFFSET_ZERO == (
            'Part.surface_offset(d=...) must be a non-zero length.')
        assert s.OFFSET_NO_FACE == 'Part.surface_offset needs a named face.'
        assert s.OFFSET_NOT_PLANAR == (
            "'{name}': surface_offset needs a planar face.")

    def test_pickle_keeps_params(self):
        part = _part()
        _boss(part)
        node = part.surface_offset('Boss.top', 5 * mm, name='Raised')
        again = pickle.loads(pickle.dumps(part))
        assert again.get_feature('Raised').params == node.params

    def test_format_save_load_round_trip(self):
        _need()
        source = textwrap.dedent('''
            from kenforma.part import Material, Part
            from kenforma.units import UnitSystem, degree, mm

            part = Part(name='block', units=UnitSystem(length=mm, angle=degree),
                        material=Material.aluminum())

            @part.sketch(part.XY_plane, name='outline')
            def outline(sk):
                sk.polyline([(0 * mm, 0 * mm), (10 * mm, 0 * mm),
                             (10 * mm, 10 * mm), (0 * mm, 10 * mm)])
                return sk

            part.extrude(outline, depth=10 * mm, name='Boss')
            part.surface_offset('Boss.top', 5 * mm, name='Raised')
        ''')
        loaded = execute_kenforma_source(source)['part']
        node = loaded.get_feature('Raised')
        assert node.kind == 'surface_offset'
        assert node.params['face'] == 'Boss.top'
        assert node.params['distance_si'] == pytest.approx(0.005)

    def test_it_is_a_shipped_kind_with_an_evaluator_branch(self):
        from kenforma.geometry._propagation import UNBUILT_FEATURE_KINDS
        from kenforma.features import get_feature
        from kenforma.geometry.format_spec import (
            SHIPPED_FEATURE_KINDS, step_export_source,
        )
        assert 'surface_offset' in SHIPPED_FEATURE_KINDS
        assert 'surface_offset' not in UNBUILT_FEATURE_KINDS
        source = step_export_source()
        assert 'plugin_spec.occ_eval' in source
        assert get_feature('surface_offset').occ_eval == 'kenforma.export._step.surfaces:build_surface_offset'
        assert 'def build_surface_offset(' in source

    def test_propagation_names_one_face_and_keeps_the_host(self):
        from kenforma.geometry._propagation import propagate_all
        part = _part()
        _boss(part)
        part.surface_offset('Boss.top', 5 * mm, name='Raised')
        registry = propagate_all(part)
        assert registry.find('Raised.face') is not None
        assert registry.find('Raised.side_0') is None
        top = registry.find('Boss.top')
        assert top is not None
        from kenforma.geometry.face import FaceStatus
        assert top.status is not FaceStatus.REMOVED

    def test_viewport_leaves_it_undrawn_with_its_own_sentence(self):
        from kenforma.ui.gl.compiler import GlslSdfCompiler
        s = _surfaces()
        part = _part()
        _boss(part)
        part.surface_offset('Boss.top', 5 * mm, name='Raised')
        compiler = GlslSdfCompiler()
        compiler.compile(part)
        assert 'Raised' in compiler._viewport_omissions
        reasons = {item[0]: item[2] for item in compiler.last_undrawn}
        assert reasons['Raised'] == s.SURFACE_OFFSET_VIEWPORT_UNAVAILABLE
        assert s.SURFACE_OFFSET_VIEWPORT_UNAVAILABLE == (
            'Surface offset built; viewport preview unavailable '
            'for this body')


def _occ_ready() -> bool:
    try:
        import OCC  # noqa: F401
    except ImportError:
        return False
    return True


def _bodies(part):
    from kenforma.export.step import FeatureEvaluator
    ev = FeatureEvaluator(part, posed=False)
    compound, shapes = ev.evaluate()
    return compound, shapes, dict(getattr(ev, '_surface_bodies', None) or {})


def _area_mm2(shape) -> float:
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps
    props = GProp_GProps()
    brepgprop.SurfaceProperties(shape, props)
    return props.Mass()


def _volume_mm3(shape) -> float:
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps
    props = GProp_GProps()
    brepgprop.VolumeProperties(shape, props)
    return props.Mass()


def _bbox(shape):
    from OCC.Core.Bnd import Bnd_Box
    from OCC.Core.BRepBndLib import brepbndlib
    box = Bnd_Box()
    box.SetGap(0.0)
    brepbndlib.Add(shape, box, False)
    return box.Get()


def _valid(shape) -> bool:
    from OCC.Core.BRepCheck import BRepCheck_Analyzer
    return BRepCheck_Analyzer(shape).IsValid()


@pytest.mark.occ
@pytest.mark.skipif(not _occ_ready(), reason='pythonocc-core is not installed')
class TestSurfaceOffsetMovesThePlane:

    def test_box_top_offset_by_five_mm(self):
        part = _part()
        _boss(part)
        part.surface_offset('Boss.top', 5 * mm, name='Raised')
        _compound, _shapes, bodies = _bodies(part)
        raised = bodies['Raised']
        assert raised is not None and _valid(raised)
        assert _area_mm2(raised) == pytest.approx(100.0, abs=1e-6)
        xmin, ymin, zmin, xmax, ymax, zmax = _bbox(raised)
        assert (zmin, zmax) == pytest.approx((15.0, 15.0), abs=1e-6)
        assert (xmin, xmax) == pytest.approx((0.0, 10.0), abs=1e-6)
        assert (ymin, ymax) == pytest.approx((0.0, 10.0), abs=1e-6)

    def test_a_negative_offset_follows_minus_normal(self):
        part = _part()
        _boss(part)
        part.surface_offset('Boss.top', -5 * mm, name='Lowered')
        _compound, _shapes, bodies = _bodies(part)
        _xmin, _ymin, zmin, _xmax, _ymax, zmax = _bbox(bodies['Lowered'])
        assert (zmin, zmax) == pytest.approx((5.0, 5.0), abs=1e-6)

    def test_the_bottom_face_moves_down_its_own_normal(self):
        part = _part()
        _boss(part)
        part.surface_offset('Boss.bottom', 3 * mm, name='Under')
        _compound, _shapes, bodies = _bodies(part)
        _xmin, _ymin, zmin, _xmax, _ymax, zmax = _bbox(bodies['Under'])
        assert (zmin, zmax) == pytest.approx((-3.0, -3.0), abs=1e-6)

    def test_the_host_solid_is_not_consumed(self):
        part = _part()
        _boss(part)
        part.surface_offset('Boss.top', 5 * mm, name='Raised')
        from OCC.Core.TopAbs import TopAbs_SOLID
        from OCC.Core.TopExp import TopExp_Explorer
        compound, _shapes, _bodies_ = _bodies(part)
        solids = []
        exp = TopExp_Explorer(compound, TopAbs_SOLID)
        while exp.More():
            solids.append(exp.Current())
            exp.Next()
        assert len(solids) == 1
        assert _volume_mm3(solids[0]) == pytest.approx(1000.0, rel=1e-9)

    def test_a_surface_wall_moves_along_its_own_normal(self):
        part = _part()
        _wall(part)
        part.surface_offset('Wall.side_0', 5 * mm, name='Shifted')
        _compound, _shapes, bodies = _bodies(part)
        shifted = bodies['Shifted']
        assert _valid(shifted)
        assert _area_mm2(shifted) == pytest.approx(100.0, abs=1e-6)
        xmin, ymin, zmin, xmax, ymax, zmax = _bbox(shifted)
        assert abs(ymin) == pytest.approx(5.0, abs=1e-6)
        assert ymax == pytest.approx(ymin, abs=1e-6)
        assert (xmin, xmax) == pytest.approx((0.0, 10.0), abs=1e-6)
        assert (zmin, zmax) == pytest.approx((0.0, 10.0), abs=1e-6)

    def test_a_cylindrical_face_is_refused_before_any_state_change(self):
        s = _surfaces()
        part = _part()

        @part.sketch(part.XY_plane, name='circ')
        def circ(sk):
            sk.circle(sk.point(0 * mm, 0 * mm), 5 * mm)
            return sk

        part.extrude(circ, depth=10 * mm, name='Boss')
        _assert_refused_before_naming(
            part,
            lambda: part.surface_offset('Boss.lateral', 2 * mm, name='Flare'),
            s.OFFSET_NOT_PLANAR.format(name='Flare'))

    def test_save_load_rebuilds_the_offset_surface(self):
        _need()
        source = textwrap.dedent('''
            from kenforma.part import Material, Part
            from kenforma.units import UnitSystem, degree, mm

            part = Part(name='block', units=UnitSystem(length=mm, angle=degree),
                        material=Material.aluminum())

            @part.sketch(part.XY_plane, name='outline')
            def outline(sk):
                sk.polyline([(0 * mm, 0 * mm), (10 * mm, 0 * mm),
                             (10 * mm, 10 * mm), (0 * mm, 10 * mm)])
                return sk

            part.extrude(outline, depth=10 * mm, name='Boss')
            part.surface_offset('Boss.top', 5 * mm, name='Raised')
        ''')
        loaded = execute_kenforma_source(source)['part']
        _compound, _shapes, bodies = _bodies(loaded)
        raised = bodies['Raised']
        assert _valid(raised)
        assert _area_mm2(raised) == pytest.approx(100.0, abs=1e-6)
        _xmin, _ymin, zmin, _xmax, _ymax, zmax = _bbox(raised)
        assert (zmin, zmax) == pytest.approx((15.0, 15.0), abs=1e-6)
