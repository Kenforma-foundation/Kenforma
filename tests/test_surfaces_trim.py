"""Part.surface_trim: split a surface body with a planar tool.

Authoring: the feature registers with ``surface``, ``trim_tool``,
``keep_si`` and ``body_kind`` (and ``n_faces`` when OCC measured
the kept face count), takes the ``SurfaceTrim<n>`` auto-name, refuses
a non-point keep, a solid operand and a self-trim before it spends
an auto-name, survives pickle and ``.kenforma`` load, names
``side_<i>`` when ``n_faces`` is stored (else one ``face``), consumes
the target, keeps the tool, and is left undrawn in the viewport with
its own sentence. ``trim_tool`` is a geometry-hash reference key.
B-rep (OCC): a 20 x 10 mm wall cut at x=10 keeps 100 mm^2 at centre
x 5 or 15; a 10 x 10 x 20 mm tube cut at x=2 keeps 480 or 320 mm^2;
``side_<i>`` follows face-centre x, then y, then z; a trim of a trim
is 50 mm^2 at x 12.5; a miss, a touch, a circle tool, a coplanar
overlap, an L tool, a keep off the surface, a keep on the cut, and a
stale ``n_faces`` are refused. Every pin fails on main (no
``Part.surface_trim``).
"""

from __future__ import annotations

import pickle
import textwrap

import pytest

from kenforma.part import Material, Part
from kenforma.units import UnitSystem, degree, execute_kenforma_source, mm


def _need():
    """Fail (not error) on a tree that lacks ``Part.surface_trim``."""
    assert hasattr(Part, 'surface_trim'), (
        'Part.surface_trim is missing on this tree')


def _part() -> Part:
    _need()
    return Part(
        name='sheet',
        units=UnitSystem(length=mm, angle=degree),
        material=Material.aluminum(),
    )


def _surfaces():
    import kenforma.part.surfaces as surfaces
    return surfaces


def _disable_occ(monkeypatch):
    monkeypatch.setattr(
        'kenforma.export._step.surfaces._preflight_evaluator',
        lambda part: None,
    )


def _wall(part, *, name='Wall', length=20, sketch='edge'):
    """Open line along +X swept 10 mm along +Z: the y = 0 plane."""

    @part.sketch(part.XY_plane, name=sketch)
    def edge(sk):
        sk.polyline(
            [(0 * mm, 0 * mm), (length * mm, 0 * mm)],
            closed=False, name='span')
        return sk
    return part.surface_extrude(edge, depth=10 * mm, name=name)


def _tube(part, *, name='Wall', sketch='tube'):
    """10 x 10 mm square tube, 20 mm along +Z, centred on the origin."""

    @part.sketch(part.XY_plane, name=sketch)
    def outline(sk):
        sk.polyline([
            (-5 * mm, -5 * mm), (5 * mm, -5 * mm),
            (5 * mm, 5 * mm), (-5 * mm, 5 * mm),
        ])
        return sk
    return part.surface_extrude(outline, depth=20 * mm, name=name)


def _cutter(part, *, x=10, name='Cutter', sketch='cut', size=40):
    """Planar surface in the plane x = ``x`` mm, large enough to cut."""
    plane = part.offset_plane(part.YZ_plane, x * mm)

    @part.sketch(plane, name=sketch)
    def outline(sk):
        h = size * mm
        sk.polyline([(-h, -h), (h, -h), (h, h), (-h, h)])
        return sk
    return part.planar_surface(outline, name=name)


def _cutter_extrude(part, *, name='Cutter', sketch='cut_edge'):
    """Surface-extruded line, so the tool names ``side_0``."""

    @part.sketch(part.YZ_plane, name=sketch)
    def edge(sk):
        sk.polyline(
            [(-20 * mm, -20 * mm), (20 * mm, -20 * mm)],
            closed=False, name='span')
        return sk
    return part.surface_extrude(edge, depth=40 * mm, name=name)


def _boss(part, *, name='Boss', sketch='outline'):
    @part.sketch(part.XY_plane, name=sketch)
    def outline(sk):
        sk.polyline([
            (0 * mm, 0 * mm), (10 * mm, 0 * mm),
            (10 * mm, 10 * mm), (0 * mm, 10 * mm),
        ])
        return sk
    return part.extrude(outline, depth=10 * mm, name=name)


def _keep(x, y=0, z=5):
    return (x * mm, y * mm, z * mm)


def _assert_refused_before_naming(part, call, exc_type, message=None):
    next_name = part._next_auto_name('SurfaceTrim')
    before = [node.name for node in part.features]
    with pytest.raises(exc_type) as caught:
        call()
    if message is not None:
        assert str(caught.value) == message
    assert part._next_auto_name('SurfaceTrim') == next_name
    assert [node.name for node in part.features] == before


def _occ_ready() -> bool:
    try:
        import OCC  # noqa: F401
    except ImportError:
        return False
    return True


_SOURCE = textwrap.dedent('''
    from kenforma.part import Material, Part
    from kenforma.units import UnitSystem, degree, mm

    part = Part(name='sheet', units=UnitSystem(length=mm, angle=degree),
                material=Material.aluminum())

    @part.sketch(part.XY_plane, name='edge')
    def edge(sk):
        sk.polyline([(0 * mm, 0 * mm), (20 * mm, 0 * mm)],
                    closed=False, name='span')
        return sk

    wall = part.surface_extrude(edge, depth=10 * mm, name='Wall')
    plane = part.offset_plane(part.YZ_plane, 10 * mm)

    @part.sketch(plane, name='cut')
    def cut(sk):
        h = 40 * mm
        sk.polyline([(-h, -h), (h, -h), (h, h), (-h, h)])
        return sk

    cutter = part.planar_surface(cut, name='Cutter')
    part.surface_trim(wall, cutter, keep=(15 * mm, 0 * mm, 5 * mm),
                      name='Trim')
''')


class TestPartSurfaceTrim:

    def test_no_occ_params_are_exact(self, monkeypatch):
        s = _surfaces()
        _disable_occ(monkeypatch)
        part = _part()
        wall = _wall(part)
        cutter = _cutter(part)
        node = part.surface_trim(
            wall, cutter, keep=_keep(5), name='Trim')
        assert node.kind == 'surface_trim'
        assert node.params == {
            'surface': 'Wall',
            'trim_tool': 'Cutter',
            'keep_si': [0.005, 0.0, 0.005],
            'body_kind': s.BODY_KIND_SURFACE,
        }
        assert part.get_feature('Trim') is node

    def test_auto_name_is_surfacetrim1(self, monkeypatch):
        _disable_occ(monkeypatch)
        part = _part()
        wall = _wall(part)
        cutter = _cutter(part)
        assert part.surface_trim(
            wall, cutter, keep=_keep(5)).name == 'SurfaceTrim1'

    @pytest.mark.parametrize('keep, match', [
        ('positive', 'three length Quantities, got str'),
        ((1, 2, 3), 'requires a length Quantity'),
        (None, 'three length Quantities, got NoneType'),
    ])
    def test_keep_must_be_three_quantities(self, keep, match):
        part = _part()
        wall = _wall(part)
        cutter = _cutter(part)
        _assert_refused_before_naming(
            part,
            lambda: part.surface_trim(wall, cutter, keep=keep, name='Trim'),
            TypeError)
        with pytest.raises(TypeError, match=match):
            part.surface_trim(wall, cutter, keep=keep)

    @pytest.mark.parametrize('which', ['target', 'tool'])
    def test_a_solid_operand_is_refused(self, which, monkeypatch):
        s = _surfaces()
        _disable_occ(monkeypatch)
        part = _part()
        boss = _boss(part)
        wall = _wall(part)
        if which == 'target':
            message = s.TRIM_NO_SURFACE.format(
                name='Trim', surface='Boss')

            def call():
                return part.surface_trim(
                    boss, wall, keep=_keep(5), name='Trim')
        else:
            message = s.TRIM_NO_TOOL.format(name='Trim', tool='Boss')

            def call():
                return part.surface_trim(
                    wall, boss, keep=_keep(5), name='Trim')
        _assert_refused_before_naming(part, call, ValueError, message)

    def test_self_trim_is_refused(self, monkeypatch):
        s = _surfaces()
        _disable_occ(monkeypatch)
        part = _part()
        wall = _wall(part)
        _assert_refused_before_naming(
            part,
            lambda: part.surface_trim(
                wall, wall, keep=_keep(5), name='Trim'),
            ValueError,
            s.TRIM_SAME.format(name='Trim', surf='Wall'))

    def test_messages_are_published(self):
        _need()
        s = _surfaces()
        assert s.TRIM_NO_SURFACE == (
            "'{name}': surface_trim surface {surface!r} is not a "
            "surface body.")
        assert s.TRIM_NO_TOOL == (
            "'{name}': surface_trim tool {tool!r} is not a "
            "surface body.")
        assert s.TRIM_SAME == (
            "'{name}': surface_trim cannot use {surf!r} as its own tool.")
        assert s.TRIM_NO_INTERSECT == (
            "'{name}': surface_trim {surf!r} with {tool!r} does not "
            "intersect. The tool must cut the surface.")
        assert s.TRIM_NONPLANAR_TOOL == (
            "'{name}': surface_trim tool {tool!r} needs a planar face. "
            "Use a planar surface as the tool.")
        assert s.TRIM_UNDECIDED == (
            "'{name}': surface_trim {surf!r} with {tool!r} left a face "
            "on both sides of the tool, or a face in the tool plane. "
            "Move the tool so it cuts through and is not coplanar with "
            "a target face.")
        assert s.TRIM_KEEP_OFF == (
            "'{name}': surface_trim keep point {point} is not on "
            "{surf!r}. Pick a point on the piece to keep.")
        assert s.TRIM_KEEP_ON_CUT == (
            "'{name}': surface_trim keep point {point} lies on the cut. "
            "Pick a point on one side of the tool.")
        assert s.TRIM_STALE == (
            "'{name}': surface_trim kept {got} face(s); the file "
            "recorded {want}. Re-run the trim so n_faces matches "
            "the kept piece.")
        assert s.SURFACE_TRIM_VIEWPORT_UNAVAILABLE == (
            'Surface trim built; viewport preview unavailable '
            'for this body')
        assert s.TRIM_PICK_TOL_MM == 1e-3
        assert s.format_trim_point((0.005, 0.0, 0.005)) == '(5, 0, 5) mm'
        assert s.format_trim_point((0.015, 0.0, 0.005)) == '(15, 0, 5) mm'

    def test_no_occ_call_names_one_face(self, monkeypatch):
        from kenforma.geometry._propagation import propagate_all
        _disable_occ(monkeypatch)
        part = _part()
        wall = _wall(part)
        cutter = _cutter(part)
        part.surface_trim(wall, cutter, keep=_keep(5), name='Trim')
        registry = propagate_all(part)
        assert registry.find('Trim.face') is not None
        assert registry.find('Trim.side_0') is None

    def test_pickle_keeps_params(self, monkeypatch):
        _disable_occ(monkeypatch)
        part = _part()
        wall = _wall(part)
        cutter = _cutter(part)
        node = part.surface_trim(
            wall, cutter, keep=_keep(15), name='Trim')
        again = pickle.loads(pickle.dumps(part))
        assert again.get_feature('Trim').params == node.params

    def test_format_save_load_round_trip(self):
        _need()
        loaded = execute_kenforma_source(_SOURCE)['part']
        node = loaded.get_feature('Trim')
        assert node.kind == 'surface_trim'
        assert node.params['surface'] == 'Wall'
        assert node.params['trim_tool'] == 'Cutter'
        assert node.params['keep_si'] == [0.015, 0.0, 0.005]
        assert node.params['body_kind'] == 'surface'

    def test_it_is_a_shipped_kind_with_an_evaluator_branch(self):
        from kenforma.geometry._propagation import UNBUILT_FEATURE_KINDS
        from kenforma.features import get_feature
        from kenforma.geometry.format_spec import (
            SHIPPED_FEATURE_KINDS, step_export_source,
        )
        assert 'surface_trim' in SHIPPED_FEATURE_KINDS
        assert 'surface_trim' not in UNBUILT_FEATURE_KINDS
        source = step_export_source()
        assert 'plugin_spec.occ_eval' in source
        assert get_feature('surface_trim').occ_eval == 'kenforma.export._step.surfaces:build_surface_trim'
        assert 'def build_surface_trim(' in source

    def test_it_is_ungated(self, monkeypatch):
        _disable_occ(monkeypatch)
        part = _part()
        wall = _wall(part)
        cutter = _cutter(part)
        part.surface_trim(wall, cutter, keep=_keep(5), name='Trim')
        assert 'min_reader' not in part.to_dict()

    def test_trim_tool_is_a_reference_key(self, monkeypatch):
        from kenforma.geometry.hashing import (
            _REFERENCE_KEYS, referenced_feature_names,
        )
        _disable_occ(monkeypatch)
        part = _part()
        wall = _wall(part)
        cutter = _cutter(part)
        node = part.surface_trim(
            wall, cutter, keep=_keep(5), name='Trim')
        assert 'trim_tool' in _REFERENCE_KEYS
        assert set(referenced_feature_names(node)) == {'Wall', 'Cutter'}

    def test_moving_the_tool_moves_the_digest(self, monkeypatch):
        from kenforma.geometry.hashing import feature_geometry_hash
        _disable_occ(monkeypatch)

        def _built(x):
            part = _part()
            wall = _wall(part)
            cutter = _cutter(part, x=x)
            node = part.surface_trim(
                wall, cutter, keep=_keep(5), name='Trim')
            return feature_geometry_hash(node, part)

        assert _built(10) != _built(12)

    def test_propagation_names_side_i_and_consumes_the_target(
            self, monkeypatch):
        from kenforma.geometry._propagation import propagate_all
        from kenforma.geometry.face import FaceStatus
        monkeypatch.setattr(
            'kenforma.export._step.surfaces.preflight_surface_trim',
            lambda *a, **k: 3,
        )
        part = _part()
        _boss(part)
        wall = _wall(part)
        cutter = _cutter_extrude(part)
        part.surface_trim(wall, cutter, keep=_keep(5), name='Trim')
        registry = propagate_all(part)
        assert registry.find('Trim.side_0') is not None
        assert registry.find('Trim.side_1') is not None
        assert registry.find('Trim.side_2') is not None
        assert registry.find('Trim.side_3') is None
        assert registry.find('Trim.face') is None
        wall_face = registry.find('Wall.side_0')
        assert wall_face is not None
        assert wall_face.status is FaceStatus.REMOVED
        cutter_face = registry.find('Cutter.side_0')
        assert cutter_face is not None
        assert cutter_face.status is not FaceStatus.REMOVED
        top = registry.find('Boss.top')
        assert top is not None
        assert top.status is not FaceStatus.REMOVED

    def test_viewport_leaves_it_undrawn_with_its_own_sentence(
            self, monkeypatch):
        from kenforma.ui.gl.compiler import GlslSdfCompiler
        s = _surfaces()
        _disable_occ(monkeypatch)
        part = _part()
        wall = _wall(part)
        cutter = _cutter(part)
        part.surface_trim(wall, cutter, keep=_keep(5), name='Trim')
        compiler = GlslSdfCompiler()
        compiler.compile(part)
        assert 'Trim' in compiler._viewport_omissions
        reasons = {item[0]: item[2] for item in compiler.last_undrawn}
        assert reasons['Trim'] == s.SURFACE_TRIM_VIEWPORT_UNAVAILABLE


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


def _valid(shape) -> bool:
    from OCC.Core.BRepCheck import BRepCheck_Analyzer
    return BRepCheck_Analyzer(shape).IsValid()


def _face_list(shape):
    from OCC.Core.TopAbs import TopAbs_FACE
    from OCC.Core.TopExp import TopExp_Explorer
    faces = []
    walk = TopExp_Explorer(shape, TopAbs_FACE)
    while walk.More():
        faces.append(walk.Current())
        walk.Next()
    return faces


def _centre_mm(face):
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps
    props = GProp_GProps()
    brepgprop.SurfaceProperties(face, props)
    centre = props.CentreOfMass()
    return (float(centre.X()), float(centre.Y()), float(centre.Z()))


@pytest.mark.occ
@pytest.mark.skipif(not _occ_ready(), reason='pythonocc-core is not installed')
class TestSurfaceTrimSplitsTheSheet:

    def test_with_occ_stores_n_faces(self):
        part = _part()
        wall = _wall(part)
        cutter = _cutter(part)
        node = part.surface_trim(
            wall, cutter, keep=_keep(5), name='Trim')
        assert node.params['n_faces'] == 1
        assert node.params['keep_si'] == [0.005, 0.0, 0.005]

    @pytest.mark.parametrize('x, centre_x', [(5, 5.0), (15, 15.0)])
    def test_keep_point_picks_its_half(self, x, centre_x):
        part = _part()
        wall = _wall(part)
        cutter = _cutter(part)
        part.surface_trim(wall, cutter, keep=_keep(x), name='Trim')
        _compound, _shapes, bodies = _bodies(part)
        assert 'Wall' not in bodies
        assert 'Cutter' in bodies
        trimmed = bodies['Trim']
        assert trimmed is not None and _valid(trimmed)
        assert _area_mm2(trimmed) == pytest.approx(100.0, abs=1e-4)
        cx, _cy, _cz = _centre_mm(_face_list(trimmed)[0])
        assert cx == pytest.approx(centre_x, abs=1e-4)

    @pytest.mark.parametrize('keep_x, area', [(-5, 480.0), (5, 320.0)])
    def test_tube_keep_selects_the_piece(self, keep_x, area):
        part = _part()
        wall = _tube(part)
        cutter = _cutter(part, x=2)
        node = part.surface_trim(
            wall, cutter, keep=_keep(keep_x, 0, 10), name='Trim')
        assert node.params['n_faces'] == 3
        _compound, _shapes, bodies = _bodies(part)
        assert _area_mm2(bodies['Trim']) == pytest.approx(area, abs=1e-3)

    def test_side_i_face_centre_order(self):
        part = _part()
        wall = _tube(part)
        cutter = _cutter(part, x=2)
        part.surface_trim(
            wall, cutter, keep=_keep(-5, 0, 10), name='Trim')
        _compound, _shapes, bodies = _bodies(part)
        centres = [_centre_mm(face) for face in _face_list(bodies['Trim'])]
        expected = [(-5.0, 0.0, 10.0), (-1.5, -5.0, 10.0), (-1.5, 5.0, 10.0)]
        assert len(centres) == 3
        for got, want in zip(centres, expected):
            assert got == pytest.approx(want, abs=1e-4)

    def test_trim_of_a_trim(self):
        part = _part()
        wall = _wall(part)
        first_cut = _cutter(part, x=10, name='Cutter1', sketch='cut1')
        half = part.surface_trim(
            wall, first_cut, keep=_keep(15), name='Half')
        second_cut = _cutter(part, x=15, name='Cutter2', sketch='cut2')
        part.surface_trim(
            half, second_cut, keep=_keep(12.5), name='Quarter')
        _compound, _shapes, bodies = _bodies(part)
        quarter = bodies['Quarter']
        assert _area_mm2(quarter) == pytest.approx(50.0, abs=1e-4)
        cx, _cy, _cz = _centre_mm(_face_list(quarter)[0])
        assert cx == pytest.approx(12.5, abs=1e-4)

    @pytest.mark.parametrize('x', [50, 20])
    def test_miss_and_touch_are_no_intersect(self, x):
        s = _surfaces()
        part = _part()
        wall = _wall(part)
        cutter = _cutter(part, x=x)
        _assert_refused_before_naming(
            part,
            lambda: part.surface_trim(
                wall, cutter, keep=_keep(5), name='Trim'),
            ValueError,
            s.TRIM_NO_INTERSECT.format(
                name='Trim', surf='Wall', tool='Cutter'))

    def test_touch_along_an_edge_is_no_intersect(self):
        """A cutter that only kisses the wall's x=20 edge is a miss."""
        s = _surfaces()
        part = _part()
        wall = _wall(part)
        cutter = _cutter(part, x=20)
        _assert_refused_before_naming(
            part,
            lambda: part.surface_trim(
                wall, cutter, keep=_keep(5), name='Trim'),
            ValueError,
            s.TRIM_NO_INTERSECT.format(
                name='Trim', surf='Wall', tool='Cutter'))

    def test_undecided_split_reports_trim_undecided(self, monkeypatch):
        """An undecided leftover must not be reported as a miss."""
        s = _surfaces()
        monkeypatch.setattr(
            'kenforma.export._step.surfaces._split_sides',
            lambda *a, **k: (None, 'undecided'),
        )
        part = _part()
        wall = _wall(part)
        cutter = _cutter(part)
        _assert_refused_before_naming(
            part,
            lambda: part.surface_trim(
                wall, cutter, keep=_keep(5), name='Trim'),
            ValueError,
            s.TRIM_UNDECIDED.format(
                name='Trim', surf='Wall', tool='Cutter'))

    def test_a_circle_tool_is_nonplanar(self):
        s = _surfaces()
        part = _part()
        wall = _wall(part)

        @part.sketch(part.YZ_plane, name='circ')
        def circ(sk):
            sk.circle(sk.point(0 * mm, 5 * mm), 5 * mm)
            return sk

        cutter = part.surface_extrude(circ, depth=10 * mm, name='Cutter')
        _assert_refused_before_naming(
            part,
            lambda: part.surface_trim(
                wall, cutter, keep=_keep(5), name='Trim'),
            ValueError,
            s.TRIM_NONPLANAR_TOOL.format(name='Trim', tool='Cutter'))

    def test_coplanar_overlap_is_undecided(self):
        s = _surfaces()
        part = _part()
        wall = _wall(part)

        @part.sketch(part.XZ_plane, name='same')
        def same(sk):
            sk.polyline([
                (0 * mm, 0 * mm), (20 * mm, 0 * mm),
                (20 * mm, 10 * mm), (0 * mm, 10 * mm),
            ])
            return sk

        cutter = part.planar_surface(same, name='Cutter')
        _assert_refused_before_naming(
            part,
            lambda: part.surface_trim(
                wall, cutter, keep=_keep(5), name='Trim'),
            ValueError,
            s.TRIM_UNDECIDED.format(
                name='Trim', surf='Wall', tool='Cutter'))

    def test_an_l_tool_is_undecided(self):
        s = _surfaces()
        part = _part()
        wall = _wall(part)
        leg_x = _cutter(part, x=10, name='LegX', sketch='legx')
        plane = part.offset_plane(part.XY_plane, 5 * mm)

        @part.sketch(plane, name='legz')
        def outline(sk):
            h = 40 * mm
            sk.polyline([(-h, -h), (h, -h), (h, h), (-h, h)])
            return sk

        leg_z = part.planar_surface(outline, name='LegZ')
        cutter = part.knit([leg_x, leg_z], name='Cutter')
        _assert_refused_before_naming(
            part,
            lambda: part.surface_trim(
                wall, cutter, keep=_keep(5), name='Trim'),
            ValueError,
            s.TRIM_UNDECIDED.format(
                name='Trim', surf='Wall', tool='Cutter'))

    def test_keep_off_the_surface(self):
        s = _surfaces()
        part = _part()
        wall = _wall(part)
        cutter = _cutter(part)
        point = s.format_trim_point((0.005, 0.003, 0.005))
        _assert_refused_before_naming(
            part,
            lambda: part.surface_trim(
                wall, cutter, keep=_keep(5, 3, 5), name='Trim'),
            ValueError,
            s.TRIM_KEEP_OFF.format(
                name='Trim', point=point, surf='Wall'))

    def test_keep_on_the_cut(self):
        s = _surfaces()
        part = _part()
        wall = _wall(part)
        cutter = _cutter(part)
        point = s.format_trim_point((0.010, 0.0, 0.005))
        _assert_refused_before_naming(
            part,
            lambda: part.surface_trim(
                wall, cutter, keep=_keep(10), name='Trim'),
            ValueError,
            s.TRIM_KEEP_ON_CUT.format(name='Trim', point=point))

    def test_n_faces_edited_to_two_is_stale_at_build(self):
        from kenforma.export._step.errors import FeatureBuildError
        s = _surfaces()
        part = _part()
        wall = _wall(part)
        cutter = _cutter(part)
        node = part.surface_trim(
            wall, cutter, keep=_keep(5), name='Trim')
        assert node.params['n_faces'] == 1
        node.params['n_faces'] = 2
        with pytest.raises(FeatureBuildError) as caught:
            _bodies(part)
        assert str(caught.value) == s.TRIM_STALE.format(
            name='Trim', got=1, want=2)

    def test_missing_n_faces_is_stale_at_build(self):
        from kenforma.export._step.errors import FeatureBuildError
        s = _surfaces()
        part = _part()
        wall = _wall(part)
        cutter = _cutter(part)
        node = part.surface_trim(
            wall, cutter, keep=_keep(5), name='Trim')
        node.params.pop('n_faces')
        with pytest.raises(FeatureBuildError) as caught:
            _bodies(part)
        assert str(caught.value) == s.TRIM_STALE.format(
            name='Trim', got=1, want='none')
        assert 'the file recorded none' in str(caught.value)

    def test_save_load_rebuilds_the_trimmed_surface(self):
        loaded = execute_kenforma_source(_SOURCE)['part']
        _compound, _shapes, bodies = _bodies(loaded)
        trimmed = bodies['Trim']
        assert _valid(trimmed)
        assert _area_mm2(trimmed) == pytest.approx(100.0, abs=1e-4)
        cx, _cy, _cz = _centre_mm(_face_list(trimmed)[0])
        assert cx == pytest.approx(15.0, abs=1e-4)
