"""Part.surface_extend: grow free straight edges of a planar surface.

Authoring: the feature registers with ``surface``, ``edges``,
``distance_si``, ``mode`` and ``body_kind`` (and ``n_faces`` when OCC
measured the grown face count), takes the ``SurfaceExtend<n>``
auto-name, refuses a solid, a non-positive distance, ``mode='linear'``,
a nested edge list and two edges on one face before it spends an
auto-name, survives pickle and ``.kenforma`` load, names ``side_<i>``
when ``n_faces`` is stored (else one ``face``), consumes the target,
and is left undrawn in the viewport with its own sentence.
B-rep (OCC): a 20 x 10 mm wall extended 5 mm is 250 mm^2 on the
x=0 / x=20 edges and 300 mm^2 on the bottom / top, with matching
bboxes; a D-plate grows 60 mm^2; an L-plate re-entrant edge grows
to 220 mm^2; a curved edge, curved neighbour, curved face, hole
edge, a shared tube edge and a stale ``n_faces`` are refused.
Every pin fails on main (no ``Part.surface_extend``).
"""

from __future__ import annotations

import pickle
import textwrap

import pytest

from kenforma.part import Material, Part
from kenforma.units import UnitSystem, degree, execute_kenforma_source, mm


def _need():
    """Fail (not error) on a tree that lacks ``Part.surface_extend``."""
    assert hasattr(Part, 'surface_extend'), (
        'Part.surface_extend is missing on this tree')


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
    """10 x 10 mm square tube, 20 mm along +Z."""

    @part.sketch(part.XY_plane, name=sketch)
    def outline(sk):
        sk.polyline([
            (0 * mm, 0 * mm), (10 * mm, 0 * mm),
            (10 * mm, 10 * mm), (0 * mm, 10 * mm),
        ])
        return sk
    return part.surface_extrude(outline, depth=20 * mm, name=name)


def _boss(part, *, name='Boss', sketch='outline'):
    @part.sketch(part.XY_plane, name=sketch)
    def outline(sk):
        sk.polyline([
            (0 * mm, 0 * mm), (10 * mm, 0 * mm),
            (10 * mm, 10 * mm), (0 * mm, 10 * mm),
        ])
        return sk
    return part.extrude(outline, depth=10 * mm, name=name)


def _d_plate(part, *, name='Plate', sketch='d'):
    """10 x 20 mm D: three lines and a +X semicircle. x=0 is 20 mm."""

    @part.sketch(part.XY_plane, name=sketch)
    def outline(sk):
        a = sk.point(0 * mm, 0 * mm)
        b = sk.point(10 * mm, 0 * mm)
        c = sk.point(10 * mm, 20 * mm)
        d = sk.point(0 * mm, 20 * mm)
        sk.line(a, b)
        sk.line(c, d)
        sk.line(d, a)
        sk.arc(
            sk.point(10 * mm, 10 * mm), 10 * mm,
            start_angle=270 * degree, sweep_angle=180 * degree,
        )
        return sk
    return part.planar_surface(outline, name=name)


def _l_plate(part, *, name='Plate', sketch='ell'):
    """L: (0,0)(20,0)(20,5)(5,5)(5,20)(0,20). Area 175 mm^2."""

    @part.sketch(part.XY_plane, name=sketch)
    def outline(sk):
        sk.polyline([
            (0 * mm, 0 * mm), (20 * mm, 0 * mm), (20 * mm, 5 * mm),
            (5 * mm, 5 * mm), (5 * mm, 20 * mm), (0 * mm, 20 * mm),
        ])
        return sk
    return part.planar_surface(outline, name=name)


def _holed_plate(part, *, name='Plate', sketch='holed'):
    """40 x 40 mm square with a 20 x 20 mm square hole."""

    @part.sketch(part.XY_plane, name=sketch)
    def outline(sk):
        sk.polyline([
            (0 * mm, 0 * mm), (40 * mm, 0 * mm),
            (40 * mm, 40 * mm), (0 * mm, 40 * mm),
        ])
        sk.polyline([
            (10 * mm, 10 * mm), (30 * mm, 10 * mm),
            (30 * mm, 30 * mm), (10 * mm, 30 * mm),
        ])
        return sk
    return part.planar_surface(outline, name=name)


def _assert_refused_before_naming(part, call, exc_type, message=None):
    next_name = part._next_auto_name('SurfaceExtend')
    before = [node.name for node in part.features]
    with pytest.raises(exc_type) as caught:
        call()
    if message is not None:
        assert str(caught.value) == message
    assert part._next_auto_name('SurfaceExtend') == next_name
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
    part.surface_extend(wall, ['Wall.side_0.edge_0'], 5 * mm, name='Ext')
''')


class TestPartSurfaceExtend:

    def test_no_occ_params_are_exact(self, monkeypatch):
        s = _surfaces()
        _disable_occ(monkeypatch)
        part = _part()
        wall = _wall(part)
        node = part.surface_extend(
            wall, ['Wall.side_0.edge_0'], 5 * mm, name='Ext')
        assert node.kind == 'surface_extend'
        assert node.params == {
            'surface': 'Wall',
            'edges': ['Wall.side_0.edge_0'],
            'distance_si': 0.005,
            'mode': 'same',
            'body_kind': s.BODY_KIND_SURFACE,
        }
        assert part.get_feature('Ext') is node

    def test_auto_name_is_surfaceextend1(self, monkeypatch):
        _disable_occ(monkeypatch)
        part = _part()
        wall = _wall(part)
        assert part.surface_extend(
            wall, ['Wall.side_0.edge_0'], 5 * mm
        ).name == 'SurfaceExtend1'

    @pytest.mark.parametrize('mode', ['linear', 'tangent'])
    def test_mode_linear_is_not_v1_and_unknown_is_bad(self, mode):
        s = _surfaces()
        part = _part()
        wall = _wall(part)
        expected = (
            s.EXTEND_MODE_NOT_V1.format(mode=mode)
            if mode == 'linear' else s.EXTEND_BAD_MODE.format(mode=mode)
        )
        _assert_refused_before_naming(
            part,
            lambda: part.surface_extend(
                wall, ['Wall.side_0.edge_0'], 5 * mm, mode=mode, name='Ext'),
            ValueError,
            expected)

    def test_a_solid_is_refused(self, monkeypatch):
        s = _surfaces()
        _disable_occ(monkeypatch)
        part = _part()
        boss = _boss(part)
        message = s.EXTEND_SOLID_TARGET.format(name='Ext', surface='Boss')
        _assert_refused_before_naming(
            part,
            lambda: part.surface_extend(
                boss, ['Boss.top.edge_0'], 5 * mm, name='Ext'),
            TypeError,
            message)

    @pytest.mark.parametrize('distance', [
        0 * mm,
        -5 * mm,
        float('inf') * mm,
    ])
    def test_distance_must_be_positive(self, distance):
        s = _surfaces()
        part = _part()
        wall = _wall(part)
        _assert_refused_before_naming(
            part,
            lambda: part.surface_extend(
                wall, ['Wall.side_0.edge_0'], distance, name='Ext'),
            ValueError,
            s.EXTEND_NONPOSITIVE.format(distance=distance))

    def test_a_bare_number_is_refused(self):
        part = _part()
        wall = _wall(part)
        with pytest.raises(TypeError, match='Quantity'):
            part.surface_extend(wall, ['Wall.side_0.edge_0'], 5.0)

    def test_a_bare_edge_string_is_accepted(self, monkeypatch):
        _disable_occ(monkeypatch)
        part = _part()
        wall = _wall(part)
        node = part.surface_extend(
            wall, 'Wall.side_0.edge_0', 5 * mm, name='Ext')
        assert node.params['edges'] == ['Wall.side_0.edge_0']

    def test_no_edges_is_refused(self, monkeypatch):
        s = _surfaces()
        _disable_occ(monkeypatch)
        part = _part()
        wall = _wall(part)
        _assert_refused_before_naming(
            part,
            lambda: part.surface_extend(wall, [], 5 * mm, name='Ext'),
            ValueError,
            s.EXTEND_NO_EDGE)

    def test_a_face_id_is_not_an_edge(self, monkeypatch):
        s = _surfaces()
        _disable_occ(monkeypatch)
        part = _part()
        wall = _wall(part)
        _assert_refused_before_naming(
            part,
            lambda: part.surface_extend(
                wall, ['Wall.side_0'], 5 * mm, name='Ext'),
            ValueError,
            s.EXTEND_BAD_EDGE.format(edge='Wall.side_0'))

    def test_a_nested_list_is_refused(self, monkeypatch):
        s = _surfaces()
        _disable_occ(monkeypatch)
        part = _part()
        wall = _wall(part)
        _assert_refused_before_naming(
            part,
            lambda: part.surface_extend(
                wall, [['Wall.side_0.edge_0']], 5 * mm, name='Ext'),
            TypeError,
            s.EXTEND_NESTED)

    def test_an_edge_of_another_surface_is_refused(self, monkeypatch):
        s = _surfaces()
        _disable_occ(monkeypatch)
        part = _part()
        wall = _wall(part)
        other = _wall(part, name='Other', sketch='other')
        _assert_refused_before_naming(
            part,
            lambda: part.surface_extend(
                wall, ['Other.side_0.edge_0'], 5 * mm, name='Ext'),
            ValueError,
            s.EXTEND_NOT_ON_SURFACE.format(
                name='Ext', edge='Other.side_0.edge_0', surface='Wall'))
        assert other.name == 'Other'

    @pytest.mark.parametrize('with_occ', [False, True])
    def test_two_edges_on_one_face_are_refused(self, with_occ, monkeypatch):
        s = _surfaces()
        if not with_occ:
            _disable_occ(monkeypatch)
        elif not _occ_ready():
            pytest.skip('pythonocc-core is not installed')
        part = _part()
        wall = _wall(part)
        _assert_refused_before_naming(
            part,
            lambda: part.surface_extend(
                wall,
                ['Wall.side_0.edge_0', 'Wall.side_0.edge_1'],
                5 * mm, name='Ext'),
            ValueError,
            s.EXTEND_ONE_PER_FACE.format(
                name='Ext', face='Wall.side_0', count=2))

    def test_a_refusal_leaves_live_names_untouched(self, monkeypatch):
        from kenforma.geometry._propagation import propagate_all
        from kenforma.geometry.face import FaceStatus
        s = _surfaces()
        _disable_occ(monkeypatch)
        part = _part()
        wall = _wall(part)
        before = [node.name for node in part.features]
        _assert_refused_before_naming(
            part,
            lambda: part.surface_extend(wall, [], 5 * mm, name='Ext'),
            ValueError,
            s.EXTEND_NO_EDGE)
        assert [node.name for node in part.features] == before
        registry = propagate_all(part)
        face = registry.find('Wall.side_0')
        assert face is not None
        assert face.status is FaceStatus.ACTIVE

    def test_messages_are_published(self):
        _need()
        s = _surfaces()
        assert s.EXTEND_NONPOSITIVE == (
            'Part.surface_extend(distance=...) must be a positive length, '
            'got {distance}.')
        assert s.EXTEND_NO_EDGE == (
            'Part.surface_extend needs at least one named edge '
            '(<face>.edge_<N>).')
        assert s.EXTEND_BAD_EDGE == (
            'Part.surface_extend(edges=...) takes named edges '
            '(<face>.edge_<N>), got {edge!r}.')
        assert s.EXTEND_NESTED == (
            'Part.surface_extend(edges=...) takes edges or a list of '
            'edges, not a nested collection.')
        assert s.EXTEND_MODE_NOT_V1 == (
            "Part.surface_extend(mode={mode!r}) is not in v1. Use "
            "mode='same', which continues the face's own plane.")
        assert s.EXTEND_BAD_MODE == (
            "Part.surface_extend(mode=...) must be 'same', got {mode!r}.")
        assert s.EXTEND_NO_SURFACE == (
            "'{name}': surface_extend surface {surface!r} is not a "
            "surface body.")
        assert s.EXTEND_SOLID_TARGET == (
            "'{name}': surface_extend needs a surface body; {surface!r} "
            "is a solid feature.")
        assert s.EXTEND_NOT_ON_SURFACE == (
            "'{name}': surface_extend edge {edge!r} is not on "
            "surface {surface!r}.")
        assert s.EXTEND_ONE_PER_FACE == (
            "'{name}': surface_extend takes at most one edge per face; "
            "{face!r} has {count}.")
        assert s.EXTEND_SHARED_EDGE == (
            "'{name}': {edge!r} is shared with another face of "
            "{surface!r}. Extend a free (boundary) edge.")
        assert s.EXTEND_CURVED_FACE == (
            "'{name}': surface_extend needs a planar face {face!r}.")
        assert s.EXTEND_CURVED_EDGE == (
            "'{name}': surface_extend cannot extend a curved edge {edge!r}.")
        assert s.EXTEND_CURVED_NEIGHBOR == (
            "'{name}': surface_extend cannot rebuild a curved edge "
            "adjacent to {edge!r}.")
        assert not hasattr(s, 'EXTEND_UNBOUND')
        assert s.EXTEND_STALE == (
            "'{name}': surface_extend now builds {got} face(s) of "
            "{surface!r}, but its face names were made for {want}. "
            "Delete the extend and extend again.")
        assert s.EXTEND_NOT_BOUND == (
            "'{name}': surface_extend could not bind {face!r} to one "
            "face of {surface!r} (found {count}).")
        assert s.SURFACE_EXTEND_VIEWPORT_UNAVAILABLE == (
            'Surface extend built; viewport preview unavailable '
            'for this body')
        assert s.EXTEND_MODES == ('same',)

    def test_extend_or_refuse_requires_valid(self):
        import inspect
        from kenforma.export._step import surfaces as module
        source = inspect.getsource(module._extend_or_refuse)
        assert '_require_valid' in source
        assert 'BRepClass_FaceClassifier' in inspect.getsource(
            module._outward_in_plane)

    def test_rebuild_line_edge_message_is_prefixed(self):
        import inspect
        from kenforma.export._step import surfaces as module
        source = inspect.getsource(module._rebuild_line_edge)
        assert "'{node.name}': surface_extend could not rebuild" in source

    def test_match_orientation_keeps_the_host_normal(self):
        import inspect
        from kenforma.export._step import surfaces as module
        source = inspect.getsource(module._match_orientation)
        assert '_face_normal' in source
        assert 'Reversed' in source

    def test_no_occ_call_names_one_face(self, monkeypatch):
        from kenforma.geometry._propagation import propagate_all
        _disable_occ(monkeypatch)
        part = _part()
        wall = _wall(part)
        part.surface_extend(
            wall, ['Wall.side_0.edge_0'], 5 * mm, name='Ext')
        registry = propagate_all(part)
        assert registry.find('Ext.face') is not None
        assert registry.find('Ext.side_0') is None

    def test_pickle_keeps_params(self, monkeypatch):
        _disable_occ(monkeypatch)
        part = _part()
        wall = _wall(part)
        node = part.surface_extend(
            wall, ['Wall.side_0.edge_0'], 5 * mm, name='Ext')
        again = pickle.loads(pickle.dumps(part))
        assert again.get_feature('Ext').params == node.params

    def test_format_save_load_round_trip(self):
        _need()
        loaded = execute_kenforma_source(_SOURCE)['part']
        node = loaded.get_feature('Ext')
        assert node.kind == 'surface_extend'
        assert node.params['surface'] == 'Wall'
        assert node.params['edges'] == ['Wall.side_0.edge_0']
        assert node.params['distance_si'] == 0.005
        assert node.params['mode'] == 'same'
        assert node.params['body_kind'] == 'surface'

    def test_it_is_a_shipped_kind_with_an_evaluator_branch(self):
        from kenforma.features import get_feature
        from kenforma.geometry._propagation import UNBUILT_FEATURE_KINDS
        from kenforma.geometry.format_spec import (
            SHIPPED_FEATURE_KINDS, step_export_source,
        )
        assert 'surface_extend' in SHIPPED_FEATURE_KINDS
        assert 'surface_extend' not in UNBUILT_FEATURE_KINDS
        source = step_export_source()
        assert 'plugin_spec.occ_eval' in source
        assert get_feature('surface_extend').occ_eval == 'kenforma.export._step.surfaces:build_surface_extend'
        assert 'def build_surface_extend(' in source

    def test_it_is_ungated(self, monkeypatch):
        _disable_occ(monkeypatch)
        part = _part()
        wall = _wall(part)
        part.surface_extend(
            wall, ['Wall.side_0.edge_0'], 5 * mm, name='Ext')
        assert 'min_reader' not in part.to_dict()

    def test_propagation_names_side_i_and_consumes_the_target(
            self, monkeypatch):
        from kenforma.geometry._propagation import propagate_all
        from kenforma.geometry.face import FaceStatus
        monkeypatch.setattr(
            'kenforma.export._step.surfaces.preflight_surface_extend',
            lambda *a, **k: 1,
        )
        part = _part()
        _boss(part)
        wall = _wall(part)
        part.surface_extend(
            wall, ['Wall.side_0.edge_0'], 5 * mm, name='Ext')
        registry = propagate_all(part)
        assert registry.find('Ext.side_0') is not None
        assert registry.find('Ext.face') is None
        wall_face = registry.find('Wall.side_0')
        assert wall_face is not None
        assert wall_face.status is FaceStatus.REMOVED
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
        part.surface_extend(
            wall, ['Wall.side_0.edge_0'], 5 * mm, name='Ext')
        compiler = GlslSdfCompiler()
        compiler.compile(part)
        assert 'Ext' in compiler._viewport_omissions
        reasons = {item[0]: item[2] for item in compiler.last_undrawn}
        assert reasons['Ext'] == s.SURFACE_EXTEND_VIEWPORT_UNAVAILABLE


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


def _bbox_mm(shape):
    from OCC.Core.Bnd import Bnd_Box
    from OCC.Core.BRepBndLib import brepbndlib
    box = Bnd_Box()
    brepbndlib.Add(shape, box)
    return box.Get()


def _is_planar(shape) -> bool:
    from OCC.Core.BRepAdaptor import BRepAdaptor_Surface
    from OCC.Core.GeomAbs import GeomAbs_Plane
    for face in _face_list(shape):
        if BRepAdaptor_Surface(face, True).GetType() != GeomAbs_Plane:
            return False
    return True


def _quad(x0, y0, z0, x1, y1, z1, x2, y2, z2, x3, y3, z3):
    from OCC.Core.BRepBuilderAPI import (
        BRepBuilderAPI_MakeFace, BRepBuilderAPI_MakePolygon,
    )
    from OCC.Core.gp import gp_Pnt
    poly = BRepBuilderAPI_MakePolygon()
    for x, y, z in (
        (x0, y0, z0), (x1, y1, z1), (x2, y2, z2), (x3, y3, z3),
    ):
        poly.Add(gp_Pnt(x, y, z))
    poly.Close()
    maker = BRepBuilderAPI_MakeFace(poly.Wire())
    assert maker.IsDone()
    return maker.Face()


@pytest.mark.occ
@pytest.mark.skipif(not _occ_ready(), reason='pythonocc-core is not installed')
class TestSurfaceExtendGrowsTheSheet:

    def test_with_occ_stores_n_faces(self):
        part = _part()
        wall = _wall(part)
        node = part.surface_extend(
            wall, ['Wall.side_0.edge_0'], 5 * mm, name='Ext')
        assert node.params['n_faces'] == 1
        assert node.params['edges'] == ['Wall.side_0.edge_0']

    @pytest.mark.parametrize('index, area, bbox', [
        (0, 250.0, (-5.0, 0.0, 0.0, 20.0, 0.0, 10.0)),
        (1, 300.0, (0.0, 0.0, -5.0, 20.0, 0.0, 10.0)),
        (2, 300.0, (0.0, 0.0, 0.0, 20.0, 0.0, 15.0)),
        (3, 250.0, (0.0, 0.0, 0.0, 25.0, 0.0, 10.0)),
    ])
    def test_edges_grow_area_and_bbox(self, index, area, bbox):
        part = _part()
        wall = _wall(part)
        part.surface_extend(
            wall, [f'Wall.side_0.edge_{index}'], 5 * mm, name='Ext')
        _compound, _shapes, bodies = _bodies(part)
        assert 'Wall' not in bodies
        grown = bodies['Ext']
        assert grown is not None and _valid(grown)
        assert _area_mm2(grown) == pytest.approx(area, abs=1e-4)
        got = _bbox_mm(grown)
        for value, want in zip(got, bbox):
            assert value == pytest.approx(want, abs=1e-4)

    def test_result_is_valid_and_planar(self):
        part = _part()
        wall = _wall(part)
        part.surface_extend(
            wall, ['Wall.side_0.edge_0'], 5 * mm, name='Ext')
        _compound, _shapes, bodies = _bodies(part)
        grown = bodies['Ext']
        assert _valid(grown)
        assert _is_planar(grown)

    def test_d_plate_grows_by_sixty(self):
        part = _part()
        plate = _d_plate(part)
        before = _area_mm2(_bodies(part)[2]['Plate'])
        part.surface_extend(
            plate, ['Plate.face.edge_0'], 3 * mm, name='Ext')
        _compound, _shapes, bodies = _bodies(part)
        grown = bodies['Ext']
        assert _area_mm2(grown) == pytest.approx(before + 60.0, abs=1e-3)

    def test_a_curved_edge_is_refused(self):
        s = _surfaces()
        part = _part()
        plate = _d_plate(part)
        ident = 'Plate.face.edge_3'
        _assert_refused_before_naming(
            part,
            lambda: part.surface_extend(
                plate, [ident], 3 * mm, name='Ext'),
            ValueError,
            s.EXTEND_CURVED_EDGE.format(name='Ext', edge=ident))

    def test_a_curved_neighbour_is_refused(self):
        s = _surfaces()
        part = _part()
        plate = _d_plate(part)
        ident = 'Plate.face.edge_1'
        _assert_refused_before_naming(
            part,
            lambda: part.surface_extend(
                plate, [ident], 3 * mm, name='Ext'),
            ValueError,
            s.EXTEND_CURVED_NEIGHBOR.format(name='Ext', edge=ident))

    def test_a_curved_face_is_refused(self):
        s = _surfaces()
        part = _part()

        @part.sketch(part.XY_plane, name='curl')
        def curl(sk):
            sk.arc(
                sk.point(0 * mm, 0 * mm), 10 * mm,
                start_angle=0 * degree, sweep_angle=90 * degree)
            return sk

        wall = part.surface_extrude(curl, depth=10 * mm, name='Curl')
        ident = 'Curl.face.edge_0'
        _assert_refused_before_naming(
            part,
            lambda: part.surface_extend(
                wall, [ident], 5 * mm, name='Ext'),
            ValueError,
            s.EXTEND_CURVED_FACE.format(
                name='Ext', face='Curl.face'))

    @pytest.mark.parametrize('index, bbox', [
        (0, (0.0, 0.0, 0.0, 10.0, 0.0, 25.0)),
        (1, (10.0, 0.0, 0.0, 10.0, 10.0, 25.0)),
        (2, (0.0, 10.0, 0.0, 10.0, 10.0, 25.0)),
        (3, (0.0, 0.0, 0.0, 0.0, 10.0, 25.0)),
    ])
    def test_a_tube_face_grows_its_top_edge(self, index, bbox):
        part = _part()
        wall = _tube(part)
        node = part.surface_extend(
            wall, [f'Wall.side_{index}.edge_2'], 5 * mm, name='Ext')
        assert node.params['n_faces'] == 4
        _compound, _shapes, bodies = _bodies(part)
        grown = bodies['Ext']
        assert grown is not None and _valid(grown)
        assert _area_mm2(grown) == pytest.approx(850.0, abs=1e-4)
        areas = [_area_mm2(face) for face in _face_list(grown)]
        assert sorted(areas) == pytest.approx(
            [200.0, 200.0, 200.0, 250.0], abs=1e-4)
        stretched = [
            face for face in _face_list(grown)
            if abs(_area_mm2(face) - 250.0) < 1e-3
        ]
        assert len(stretched) == 1
        got = _bbox_mm(stretched[0])
        for value, want in zip(got, bbox):
            assert value == pytest.approx(want, abs=1e-4)

    def test_a_shared_tube_edge_is_refused(self):
        s = _surfaces()
        part = _part()
        wall = _tube(part)
        ident = 'Wall.side_0.edge_0'
        _assert_refused_before_naming(
            part,
            lambda: part.surface_extend(
                wall, [ident], 5 * mm, name='Ext'),
            ValueError,
            s.EXTEND_SHARED_EDGE.format(
                name='Ext', edge=ident, surface='Wall'))

    def test_two_bound_faces_are_refused_at_build(self, monkeypatch):
        from kenforma.export._step import surfaces as module
        from kenforma.export._step.errors import FeatureBuildError
        from kenforma.export.step import FeatureEvaluator
        part = _part()
        wall = _tube(part)
        two = _face_list(_bodies(part)[2]['Wall'])[:2]
        assert len(two) == 2
        part.surface_extend(
            wall, ['Wall.side_0.edge_2'], 5 * mm, name='Ext')
        monkeypatch.setattr(module, '_side_index', lambda *a, **k: None)
        monkeypatch.setattr(
            FeatureEvaluator, '_matched_faces_on',
            lambda self, *a, **k: list(two))
        with pytest.raises(FeatureBuildError) as caught:
            _bodies(part)
        assert str(caught.value) == (
            "'Ext': surface_extend could not bind 'Wall.side_0' "
            "to one face of 'Wall' (found 2)."
        )

    def test_index_past_the_face_edges_is_refused(self):
        part = _part()
        wall = _wall(part)
        with pytest.raises(ValueError) as caught:
            part.surface_extend(
                wall, ['Wall.side_0.edge_9'], 5 * mm, name='Ext')
        assert "is past the 4 edge(s) of 'Wall.side_0'" in str(caught.value)

    def test_n_faces_edited_to_two_is_stale_at_build(self):
        from kenforma.export._step.errors import FeatureBuildError
        s = _surfaces()
        part = _part()
        wall = _wall(part)
        node = part.surface_extend(
            wall, ['Wall.side_0.edge_0'], 5 * mm, name='Ext')
        assert node.params['n_faces'] == 1
        node.params['n_faces'] = 2
        with pytest.raises(FeatureBuildError) as caught:
            _bodies(part)
        assert str(caught.value) == s.EXTEND_STALE.format(
            name='Ext', got=1, surface='Wall', want=2)

    def test_downstream_surface_offset_is_three_hundred(self):
        part = _part()
        wall = _wall(part)
        part.surface_extend(
            wall, ['Wall.side_0.edge_1'], 5 * mm, name='Ext')
        part.surface_offset('Ext.side_0', 1 * mm, name='Off')
        _compound, _shapes, bodies = _bodies(part)
        assert _area_mm2(bodies['Off']) == pytest.approx(300.0, abs=1e-4)

    @pytest.mark.parametrize('index', [3, 4])
    def test_an_l_face_grows_outward_on_a_reentrant_edge(self, index):
        part = _part()
        plate = _l_plate(part)
        before = _area_mm2(_bodies(part)[2]['Plate'])
        assert before == pytest.approx(175.0, abs=1e-4)
        part.surface_extend(
            plate, [f'Plate.face.edge_{index}'], 3 * mm, name='Ext')
        _compound, _shapes, bodies = _bodies(part)
        grown = bodies['Ext']
        assert grown is not None and _valid(grown)
        assert _area_mm2(grown) == pytest.approx(220.0, abs=1e-4)

    def test_a_hole_edge_is_refused(self):
        from OCC.Core.BRepTools import breptools
        from OCC.Core.TopAbs import TopAbs_EDGE, TopAbs_FACE
        from kenforma.export._step.surfaces import (
            _iter_sub, _list_sub, _unique_edges,
        )
        from kenforma.geometry.face import edge_sort_key
        part = _part()
        plate = _holed_plate(part)
        host = _bodies(part)[2]['Plate']
        face = _list_sub(host, TopAbs_FACE)[0]
        outer = breptools.OuterWire(face)
        ordered = _unique_edges([face])
        ordered.sort(key=edge_sort_key)
        hole_index = None
        for index, edge in enumerate(ordered):
            on_outer = any(
                item.IsSame(edge) for item in _iter_sub(outer, TopAbs_EDGE))
            if not on_outer:
                hole_index = index
                break
        assert hole_index is not None
        ident = f'Plate.face.edge_{hole_index}'
        _assert_refused_before_naming(
            part,
            lambda: part.surface_extend(
                plate, [ident], 5 * mm, name='Ext'),
            ValueError,
            f"'Ext': surface_extend cannot extend a hole edge {ident!r}.")

    def test_orientation_matches_the_host(self):
        from kenforma.export._step.surfaces import _face_normal

        part = _part()
        wall = _wall(part)
        before = _face_normal(_face_list(_bodies(part)[2]['Wall'])[0])
        part.surface_extend(
            wall, ['Wall.side_0.edge_0'], 5 * mm, name='Ext')
        after = _face_normal(_face_list(_bodies(part)[2]['Ext'])[0])
        assert (
            before[0] * after[0]
            + before[1] * after[1]
            + before[2] * after[2]
        ) > 0.0

    def test_match_orientation_reverses_an_opposing_normal(self):
        from kenforma.export._step.surfaces import _match_orientation
        first = _quad(0, 0, 0, 10, 0, 0, 10, 10, 0, 0, 10, 0)
        flipped = first.Reversed()
        matched = _match_orientation(flipped, first)
        assert matched.Orientation() != flipped.Orientation()
        assert _match_orientation(first, first).IsSame(first)


@pytest.mark.occ
@pytest.mark.skipif(not _occ_ready(), reason='pythonocc-core is not installed')
class TestSewInOrder:

    def test_two_quads_sew_in_input_order(self):
        from kenforma.export._step.surfaces import _face_centre_mm, _sew_in_order
        node = type('N', (), {'name': 'Sew', 'kind': 'surface_extend'})()
        first = _quad(0, 0, 0, 10, 0, 0, 10, 10, 0, 0, 10, 0)
        second = _quad(10, 0, 0, 10, 0, 10, 10, 10, 10, 10, 10, 0)
        sewn = _sew_in_order([first, second], node)
        centres = [_face_centre_mm(face)[0] for face in _face_list(sewn)]
        assert centres == pytest.approx([5.0, 10.0], abs=1e-4)

    def test_sew_refuses_a_dropped_face(self, monkeypatch):
        from kenforma.export._step import surfaces as surf_mod
        from kenforma.export._step.errors import FeatureBuildError

        monkeypatch.setattr(surf_mod, '_count_faces', lambda shape: 1)
        node = type('N', (), {'name': 'Sew', 'kind': 'surface_extend'})()
        first = _quad(0, 0, 0, 10, 0, 0, 10, 10, 0, 0, 10, 0)
        second = _quad(10, 0, 0, 10, 0, 10, 10, 10, 10, 10, 10, 0)
        with pytest.raises(FeatureBuildError) as caught:
            surf_mod._sew_in_order([first, second], node)
        assert "sewed 1 face(s); 2 were passed in" in str(caught.value)

    def test_a_shared_edge_counts_in_two_faces(self):
        from kenforma.export._step.surfaces import (
            _faces_containing_edge, _list_sub, _sew_in_order, _unique_edges,
        )
        from OCC.Core.TopAbs import TopAbs_FACE
        first = _quad(0, 0, 0, 10, 0, 0, 10, 10, 0, 0, 10, 0)
        second = _quad(10, 0, 0, 10, 0, 10, 10, 10, 10, 10, 10, 0)
        node = type('N', (), {'name': 'Sew', 'kind': 'surface_extend'})()
        sewn = _sew_in_order([first, second], node)
        faces = _list_sub(sewn, TopAbs_FACE)
        shared = None
        for edge in _unique_edges(faces):
            if len(_faces_containing_edge(faces, edge)) == 2:
                shared = edge
                break
        assert shared is not None
        assert len(_faces_containing_edge(faces, shared)) == 2
