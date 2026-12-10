"""Part.planar_surface: a closed planar sketch filled as a surface body.

Authoring: the feature registers with the sketch name and surface body
kind, takes the ``PlanarSurface<n>`` auto-name, refuses a missing
sketch before it spends an auto-name, survives pickle and
``.kenforma`` load, names one ``face`` while an earlier solid keeps its
names, and is left undrawn in the viewport with its own sentence.
B-rep (OCC): a 10 x 20 mm rectangle fills a 200 mm^2 face at z = 0;
a hole loop is subtracted; the solid is not consumed; two disjoint
outer loops, an open chain (two or three points) and a self-intersecting
bowtie are refused at build; a closed
surface-extruded tube capped top and bottom by two planar surfaces
knits into a 10 x 10 x 10 mm solid. Every pin fails on main (no
``Part.planar_surface``).
"""

from __future__ import annotations

import pickle
import textwrap

import pytest

from kenforma.part import Material, Part
from kenforma.units import UnitSystem, degree, execute_kenforma_source, mm


def _need():
    """Fail (not error) on a tree that lacks ``Part.planar_surface``."""
    assert hasattr(Part, 'planar_surface'), (
        'Part.planar_surface is missing on this tree')


def _part() -> Part:
    _need()
    return Part(
        name='plate',
        units=UnitSystem(length=mm, angle=degree),
        material=Material.aluminum(),
    )


def _rect(part, *, plane=None, name='outline', w=10, h=20, hole=False,
          second=False):
    @part.sketch(plane if plane is not None else part.XY_plane, name=name)
    def outline(sk):
        sk.polyline([
            (0 * mm, 0 * mm), (w * mm, 0 * mm),
            (w * mm, h * mm), (0 * mm, h * mm),
        ])
        if hole:
            centre = sk.point(5 * mm, 10 * mm, name='C')
            sk.circle(centre, 2 * mm)
        if second:
            sk.polyline([
                (30 * mm, 0 * mm), (40 * mm, 0 * mm),
                (40 * mm, 10 * mm), (30 * mm, 10 * mm),
            ])
        return sk
    return outline


def _open_chain(part, three=False):
    points = [(0 * mm, 0 * mm), (10 * mm, 0 * mm)]
    if three:
        points.append((10 * mm, 10 * mm))

    @part.sketch(part.XY_plane, name='edge')
    def edge(sk):
        sk.polyline(points, closed=False, name='span')
        return sk
    return edge


def _bowtie(part):
    @part.sketch(part.XY_plane, name='bow')
    def bow(sk):
        sk.polyline([(0 * mm, 0 * mm), (10 * mm, 10 * mm),
                     (10 * mm, 0 * mm), (0 * mm, 10 * mm)])
        return sk
    return bow


def _surfaces():
    import kenforma.part.surfaces as surfaces
    return surfaces


class TestPartPlanarSurface:

    def test_it_registers_the_feature(self):
        s = _surfaces()
        part = _part()
        sk = _rect(part)
        node = part.planar_surface(sk, name='Cap')
        assert node.kind == 'planar_surface'
        assert node.params['sketch'] == 'outline'
        assert node.params['body_kind'] == s.BODY_KIND_SURFACE
        assert part.get_feature('Cap') is node

    def test_auto_name_is_planarsurface1(self):
        part = _part()
        sk = _rect(part)
        assert part.planar_surface(sk).name == 'PlanarSurface1'

    def test_a_missing_sketch_is_refused_before_naming(self):
        s = _surfaces()
        part = _part()
        next_name = part._next_auto_name('PlanarSurface')
        with pytest.raises(TypeError) as exc:
            part.planar_surface(None)
        assert str(exc.value) == s.NO_PLANAR_SKETCH
        assert part._next_auto_name('PlanarSurface') == next_name
        assert list(part.features) == []

    def test_messages_are_published(self):
        _need()
        s = _surfaces()
        assert s.NO_PLANAR_SKETCH == 'Part.planar_surface needs a sketch.'
        assert s.PLANAR_SURFACE_MANY_FACES == (
            "'{name}': planar_surface needs one outer boundary. "
            "The sketch fills {n} separate faces.")
        assert s.PLANAR_SURFACE_OPEN == (
            "'{name}': planar_surface needs a closed profile. Sketch "
            "{sketch!r} has an open chain.")
        assert s.PLANAR_SURFACE_VIEWPORT_UNAVAILABLE == (
            'Planar surface built; viewport preview unavailable '
            'for this body')

    def test_pickle_keeps_params(self):
        part = _part()
        node = part.planar_surface(_rect(part), name='Cap')
        again = pickle.loads(pickle.dumps(part))
        assert again.get_feature('Cap').params == node.params

    def test_format_save_load_round_trip(self):
        _need()
        loaded = execute_kenforma_source(_SOURCE)['part']
        node = loaded.get_feature('Cap')
        assert node.kind == 'planar_surface'
        assert node.params['sketch'] == 'outline'

    def test_it_is_a_shipped_kind_with_an_evaluator_branch(self):
        from kenforma.geometry._propagation import UNBUILT_FEATURE_KINDS
        from kenforma.features import get_feature
        from kenforma.geometry.format_spec import (
            SHIPPED_FEATURE_KINDS, step_export_source,
        )
        assert 'planar_surface' in SHIPPED_FEATURE_KINDS
        assert 'planar_surface' not in UNBUILT_FEATURE_KINDS
        source = step_export_source()
        assert 'plugin_spec.occ_eval' in source
        assert get_feature('planar_surface').occ_eval == 'kenforma.export._step.surfaces:build_planar_surface'
        assert 'def build_planar_surface(' in source

    def test_it_is_ungated_like_the_other_surface_kinds(self):
        part = _part()
        part.planar_surface(_rect(part), name='Cap')
        assert 'min_reader' not in part.to_dict()

    def test_propagation_names_one_face_and_keeps_the_solid(self):
        from kenforma.geometry._propagation import propagate_all
        from kenforma.geometry.face import FaceStatus
        part = _part()
        part.extrude(_rect(part, name='base'), depth=5 * mm, name='Boss')
        part.planar_surface(_rect(part), name='Cap')
        registry = propagate_all(part)
        assert registry.find('Cap.face') is not None
        assert registry.find('Cap.side_0') is None
        top = registry.find('Boss.top')
        assert top is not None
        assert top.status is not FaceStatus.REMOVED

    def test_viewport_leaves_it_undrawn_with_its_own_sentence(self):
        from kenforma.ui.gl.compiler import GlslSdfCompiler
        s = _surfaces()
        part = _part()
        part.planar_surface(_rect(part), name='Cap')
        compiler = GlslSdfCompiler()
        compiler.compile(part)
        assert 'Cap' in compiler._viewport_omissions
        reasons = {item[0]: item[2] for item in compiler.last_undrawn}
        assert reasons['Cap'] == s.PLANAR_SURFACE_VIEWPORT_UNAVAILABLE


_SOURCE = textwrap.dedent('''
    from kenforma.part import Material, Part
    from kenforma.units import UnitSystem, degree, mm

    part = Part(name='plate', units=UnitSystem(length=mm, angle=degree),
                material=Material.aluminum())

    @part.sketch(part.XY_plane, name='outline')
    def outline(sk):
        sk.polyline([(0 * mm, 0 * mm), (10 * mm, 0 * mm),
                     (10 * mm, 20 * mm), (0 * mm, 20 * mm)])
        return sk

    part.planar_surface(outline, name='Cap')
''')


def _occ_ready() -> bool:
    try:
        import OCC  # noqa: F401
    except ImportError:
        return False
    return True


def _evaluate(part):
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


def _n_faces(shape) -> int:
    from OCC.Core.TopAbs import TopAbs_FACE
    from OCC.Core.TopExp import TopExp_Explorer
    exp = TopExp_Explorer(shape, TopAbs_FACE)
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
class TestPlanarSurfaceFillsTheProfile:

    def test_a_rectangle_fills_one_flat_face(self):
        part = _part()
        part.planar_surface(_rect(part), name='Cap')
        _compound, _shapes, bodies = _evaluate(part)
        cap = bodies['Cap']
        assert _valid(cap)
        assert _n_faces(cap) == 1
        assert _area_mm2(cap) == pytest.approx(200.0, abs=1e-6)
        xmin, ymin, zmin, xmax, ymax, zmax = _bbox(cap)
        assert (xmin, ymin, xmax, ymax) == pytest.approx(
            (0.0, 0.0, 10.0, 20.0), abs=1e-6)
        assert (zmin, zmax) == pytest.approx((0.0, 0.0), abs=1e-6)

    def test_an_inner_loop_is_a_hole(self):
        import math
        part = _part()
        part.planar_surface(_rect(part, hole=True), name='Cap')
        _compound, _shapes, bodies = _evaluate(part)
        cap = bodies['Cap']
        assert _valid(cap)
        assert _n_faces(cap) == 1
        assert _area_mm2(cap) == pytest.approx(
            200.0 - math.pi * 4.0, abs=1e-4)

    def test_the_solid_is_not_consumed(self):
        part = _part()
        part.extrude(_rect(part, name='base'), depth=5 * mm, name='Boss')
        part.planar_surface(_rect(part), name='Cap')
        from OCC.Core.TopAbs import TopAbs_SOLID
        from OCC.Core.TopExp import TopExp_Explorer
        compound, _shapes, bodies = _evaluate(part)
        assert 'Cap' in bodies
        solids = []
        exp = TopExp_Explorer(compound, TopAbs_SOLID)
        while exp.More():
            solids.append(exp.Current())
            exp.Next()
        assert len(solids) == 1
        assert _volume_mm3(solids[0]) == pytest.approx(1000.0, rel=1e-9)

    def test_two_outer_loops_are_refused_at_build(self):
        from kenforma.export.step import FeatureBuildError
        s = _surfaces()
        part = _part()
        part.planar_surface(_rect(part, second=True), name='Cap')
        with pytest.raises(FeatureBuildError) as exc:
            _evaluate(part)
        assert str(exc.value) == s.PLANAR_SURFACE_MANY_FACES.format(
            name='Cap', n=2)

    @pytest.mark.parametrize('three', [False, True])
    def test_an_open_chain_is_refused_at_build(self, three):
        # Three points would otherwise be closed silently into a
        # triangle by _sketch_to_face (Andrew 11-24: open is refused).
        from kenforma.export.step import FeatureBuildError
        s = _surfaces()
        part = _part()
        part.planar_surface(_open_chain(part, three=three), name='Cap')
        with pytest.raises(FeatureBuildError) as exc:
            _evaluate(part)
        assert str(exc.value) == s.PLANAR_SURFACE_OPEN.format(
            name='Cap', sketch='edge')

    def test_a_self_intersecting_profile_is_refused_at_build(self):
        from kenforma.export.step import FeatureBuildError
        part = _part()
        part.planar_surface(_bowtie(part), name='Cap')
        with pytest.raises(FeatureBuildError) as exc:
            _evaluate(part)
        assert str(exc.value).startswith("'Cap': ")

    def test_two_caps_knit_a_tube_into_a_solid(self):
        part = _part()
        tube = part.surface_extrude(
            _rect(part, name='ring', h=10), depth=10 * mm, name='Tube')
        bottom = part.planar_surface(
            _rect(part, name='bottom', h=10), name='Bottom')
        top_plane = part.offset_plane(part.XY_plane, 10 * mm, name='TopPlane')
        top = part.planar_surface(
            _rect(part, plane=top_plane, name='top', h=10), name='Top')
        part.knit([tube, bottom, top], solid=True, name='Box')
        from OCC.Core.TopAbs import TopAbs_SOLID
        from OCC.Core.TopExp import TopExp_Explorer
        compound, _shapes, _bodies = _evaluate(part)
        solids = []
        exp = TopExp_Explorer(compound, TopAbs_SOLID)
        while exp.More():
            solids.append(exp.Current())
            exp.Next()
        assert len(solids) == 1
        assert abs(_volume_mm3(solids[0])) == pytest.approx(1000.0, abs=1e-4)

    def test_save_load_rebuilds_the_planar_surface(self):
        _need()
        loaded = execute_kenforma_source(_SOURCE)['part']
        _compound, _shapes, bodies = _evaluate(loaded)
        assert _area_mm2(bodies['Cap']) == pytest.approx(200.0, abs=1e-6)
