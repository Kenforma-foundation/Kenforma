"""
tests/test_boundary.py
======================
``Part.boundary([c1, c2], dir2=[c3, c4])`` — SolidWorks Boundary Boss.

Authoring refusals (too few dir-1 curves, open or mismatched
profiles, dir-2 curves that miss the profiles) are pure Python.
The OCC solid is a valid B-rep with a sane volume. Save/load
round-trips the feature params. Two or more direction-2 guides
are honoured through ``FeatureEvaluator`` (not a helper bypass).
``Part.boundary`` has no cut/surface ``mode``; those stay #3650.
"""

from __future__ import annotations

import math
import pickle

import pytest

from kenforma.geometry.boundary import (
    DIR2_NOT_TOUCHING,
    GUIDES_CROSS,
    GUIDES_MISS,
    GUIDES_NOT_HONORED,
    GUIDES_OFF_SPAN,
    NO_OCC,
    OPEN_OR_MISMATCHED,
    TOO_FEW_DIR1,
    _GUIDE_ON_SKIN_MM,
    _PROFILE_ON_SKIN_SAMPLES,
    BoundaryBuildError,
    require_occ,
)
from kenforma.part import Material, Part, _PUBLIC_PART_METHODS
from kenforma.units import UnitSystem, degree, mm


def _part(name='boundary'):
    return Part(
        name=name,
        units=UnitSystem(length=mm, angle=degree),
        material=Material.aluminum(),
    )


def _square(part, plane, name, *, x0=0.0, y0=0.0, size=20.0):
    @part.sketch(plane, name=name)
    def profile(sk):
        sk.polyline([
            (x0 * mm, y0 * mm),
            ((x0 + size) * mm, y0 * mm),
            ((x0 + size) * mm, (y0 + size) * mm),
            (x0 * mm, (y0 + size) * mm),
        ], name=f'{name}_outline')
        return sk
    return profile


def _open_chain(part, plane, name):
    @part.sketch(plane, name=name)
    def path(sk):
        sk.polyline([
            (0 * mm, 0 * mm),
            (20 * mm, 0 * mm),
            (20 * mm, 20 * mm),
        ], closed=False, name=f'{name}_open')
        return sk
    return path


def _triangle(part, plane, name):
    @part.sketch(plane, name=name)
    def profile(sk):
        sk.polyline([
            (0 * mm, 0 * mm),
            (20 * mm, 0 * mm),
            (10 * mm, 20 * mm),
        ], name=f'{name}_tri')
        return sk
    return profile


def _circle(part, plane, name, *, cx=10.0, cy=10.0, radius=10.0):
    @part.sketch(plane, name=name)
    def profile(sk):
        c = sk.point(cx * mm, cy * mm, name=f'{name}_c')
        sk.circle(c, radius=radius * mm, name=f'{name}_r')
        return sk
    return profile


def _ellipse(part, plane, name, *, cx=0.0, cy=0.0,
             semi_major=10.0, semi_minor=5.0):
    @part.sketch(plane, name=name)
    def profile(sk):
        c = sk.point(cx * mm, cy * mm, name=f'{name}_c')
        sk.ellipse(
            c, semi_major * mm, semi_minor * mm, name=f'{name}_e')
        return sk
    return profile


def _rail(part, name, *, x=0.0, z0=0.0, z1=10.0, y=0.0):
    plane = part.XZ_plane if y == 0.0 else part.offset_plane(
        part.XZ_plane, offset=y * mm)

    @part.sketch(plane, name=name)
    def guide(sk):
        a = sk.point(x * mm, z0 * mm, name=f'{name}_a')
        b = sk.point(x * mm, z1 * mm, name=f'{name}_b')
        sk.line(a, b, name=f'{name}_g')
        return sk
    return guide


def _xz_line(part, name, x0, z0, x1, z1):
    @part.sketch(part.XZ_plane, name=name)
    def guide(sk):
        a = sk.point(x0 * mm, z0 * mm, name=f'{name}_a')
        b = sk.point(x1 * mm, z1 * mm, name=f'{name}_b')
        sk.line(a, b, name=f'{name}_g')
        return sk
    return guide


def _yz_rail(part, name, *, y, z0=0.0, z1=10.0):
    @part.sketch(part.YZ_plane, name=name)
    def guide(sk):
        a = sk.point(y * mm, z0 * mm, name=f'{name}_a')
        b = sk.point(y * mm, z1 * mm, name=f'{name}_b')
        sk.line(a, b, name=f'{name}_g')
        return sk
    return guide


def _tangent_start_rail(part, name='tan', *, x=20.0, inward=True):
    """Semicircle in XZ, horizontal tangent at z=0, from (x,0) to (x,10)."""
    start = 90.0 if inward else -90.0

    @part.sketch(part.XZ_plane, name=name)
    def guide(sk):
        centre = sk.point(x * mm, 5.0 * mm, name=f'{name}_o')
        sk.arc(
            centre, 5.0 * mm,
            start * degree, 180.0 * degree,
            name=f'{name}_g',
        )
        return sk
    return guide


def _xz_polyline(part, name, pts):
    @part.sketch(part.XZ_plane, name=name)
    def guide(sk):
        sk.polyline(
            [(x * mm, z * mm) for x, z in pts],
            closed=False,
            name=f'{name}_g',
        )
        return sk
    return guide


def _bowed_rail(part, name='bow', *, x=0.0, inward=False, y=0.0):
    """Shallow circular arc in XZ from (x, 0) to (x, 10).

    Default bows +X. ``inward=True`` places the centre on the other
    side so a rail at x=20 bows into the square. Sweep is the minor
    arc with positive parametrisation (a negative sweep would become
    the major arc in the B-rep).
    """
    import math

    cx = x + 12.0 if inward else x - 12.0
    cz, radius = 5.0, 13.0
    start = math.degrees(math.atan2(0.0 - cz, x - cx))
    end = math.degrees(math.atan2(10.0 - cz, x - cx))
    sweep = end - start
    while sweep <= -180.0:
        sweep += 360.0
    while sweep > 180.0:
        sweep -= 360.0
    if sweep < 0.0:
        start = start + sweep
        sweep = -sweep
    plane = part.XZ_plane if y == 0.0 else part.offset_plane(
        part.XZ_plane, offset=y * mm)

    @part.sketch(plane, name=name)
    def guide(sk):
        centre = sk.point(cx * mm, cz * mm, name=f'{name}_o')
        sk.arc(
            centre, radius * mm,
            start * degree, sweep * degree,
            name=f'{name}_g',
        )
        return sk
    return guide


def _interior_major_arc_rail(part, name='interior', *, x=20.0):
    """Major circular arc in XZ from (x, 0) to (x, 10) through the square.

    The minor arc of the same circle stays outside the prism. The
    major arc threads the interior and Stretch then self-intersects.
    """
    import math

    cx = x - 12.0
    cz, radius = 5.0, 13.0
    start = math.degrees(math.atan2(0.0 - cz, x - cx))
    end = math.degrees(math.atan2(10.0 - cz, x - cx))
    minor = end - start
    sweep = -(360.0 - minor)

    @part.sketch(part.XZ_plane, name=name)
    def guide(sk):
        centre = sk.point(cx * mm, cz * mm, name=f'{name}_o')
        sk.arc(
            centre, radius * mm,
            start * degree, sweep * degree,
            name=f'{name}_g',
        )
        return sk
    return guide


def prism_part(*, name='Boss', guided=False, miss=False):
    """20 mm square prism, 10 mm tall. Optional corner rails."""
    part = _part('prism')
    c1 = _square(part, part.XY_plane, 'c1')
    top = part.offset_plane(part.XY_plane, offset=10 * mm)
    c2 = _square(part, top, 'c2')
    dir2 = None
    if guided or miss:
        g1 = _rail(part, 'c3', x=0.0 if not miss else 50.0)
        g2 = _rail(part, 'c4', x=20.0 if not miss else 60.0)
        g1()
        g2()
        dir2 = [g1, g2]
    part.boundary([c1, c2], dir2=dir2, name=name)
    return part


_BOUNDARY_SOURCE = """\
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, degree, mm

part = Part(name='prism',
            units=UnitSystem(length=mm, angle=degree),
            material=Material.aluminum())

@part.sketch(part.XY_plane, name='c1')
def c1(sk):
    sk.polyline([(0 * mm, 0 * mm), (20 * mm, 0 * mm),
                 (20 * mm, 20 * mm), (0 * mm, 20 * mm)])
    return sk

top = part.offset_plane(part.XY_plane, offset=10 * mm)

@part.sketch(top, name='c2')
def c2(sk):
    sk.polyline([(0 * mm, 0 * mm), (20 * mm, 0 * mm),
                 (20 * mm, 20 * mm), (0 * mm, 20 * mm)])
    return sk

part.boundary([c1, c2], name='Boss')
"""


class TestPartBoundary:
    def test_it_is_a_public_part_method(self):
        assert 'boundary' in _PUBLIC_PART_METHODS

    def test_on_skin_samples_at_least_thirty_three_points(self):
        assert _PROFILE_ON_SKIN_SAMPLES >= 33

    def test_it_registers_the_feature(self):
        part = prism_part()
        node = part.get_feature('Boss')
        assert node.kind == 'boundary'
        assert node.params['dir1'] == ['c1', 'c2']
        assert 'dir2' not in node.params
        assert node.method == 'boundary'

    def test_star_args_match_the_list_form(self):
        part = _part()
        c1 = _square(part, part.XY_plane, 'c1')
        top = part.offset_plane(part.XY_plane, offset=10 * mm)
        c2 = _square(part, top, 'c2')
        node = part.boundary(c1, c2, name='Boss')
        assert node.params['dir1'] == ['c1', 'c2']

    def test_dir2_is_stored(self):
        part = prism_part(guided=True)
        node = part.get_feature('Boss')
        assert node.params['dir2'] == ['c3', 'c4']

    def test_auto_name(self):
        part = _part()
        c1 = _square(part, part.XY_plane, 'c1')
        top = part.offset_plane(part.XY_plane, offset=10 * mm)
        c2 = _square(part, top, 'c2')
        node = part.boundary([c1, c2])
        assert node.name == 'Boundary1'

    def test_refused_unnamed_call_leaves_auto_name_unused(self):
        part = _part()
        c1 = _open_chain(part, part.XY_plane, 'c1')
        top = part.offset_plane(part.XY_plane, offset=10 * mm)
        c2 = _square(part, top, 'c2')
        with pytest.raises(ValueError):
            part.boundary([c1, c2])
        good = _square(part, part.XY_plane, 'c3')
        node = part.boundary([good, c2])
        assert node.name == 'Boundary1'

    def test_named_faces(self):
        part = prism_part()
        ids = {f.identifier for f in part._face_registry.active_faces()}
        assert {'Boss.start', 'Boss.end',
                'Boss.side_0', 'Boss.side_1',
                'Boss.side_2', 'Boss.side_3'} <= ids


class TestBoundaryRefusals:
    def test_fewer_than_two_dir1_curves(self):
        part = _part()
        c1 = _square(part, part.XY_plane, 'c1')
        with pytest.raises(ValueError, match='at least two direction-1'):
            part.boundary([c1], name='Nope')
        with pytest.raises(ValueError) as caught:
            part.boundary([c1], name='Nope')
        assert str(caught.value) == TOO_FEW_DIR1

    def test_empty_dir1(self):
        part = _part()
        with pytest.raises(ValueError) as caught:
            part.boundary([], name='Nope')
        assert str(caught.value) == TOO_FEW_DIR1

    def test_open_profile(self):
        part = _part()
        c1 = _open_chain(part, part.XY_plane, 'c1')
        top = part.offset_plane(part.XY_plane, offset=10 * mm)
        c2 = _square(part, top, 'c2')
        with pytest.raises(ValueError) as caught:
            part.boundary([c1, c2], name='Nope')
        assert str(caught.value) == OPEN_OR_MISMATCHED.format(name='Nope')

    def test_mismatched_vertex_counts(self):
        part = _part()
        c1 = _square(part, part.XY_plane, 'c1')
        top = part.offset_plane(part.XY_plane, offset=10 * mm)
        c2 = _triangle(part, top, 'c2')
        with pytest.raises(ValueError) as caught:
            part.boundary([c1, c2], name='Nope')
        assert str(caught.value) == OPEN_OR_MISMATCHED.format(name='Nope')

    def test_mismatched_polygon_and_circle(self):
        part = _part()
        c1 = _square(part, part.XY_plane, 'c1')
        top = part.offset_plane(part.XY_plane, offset=10 * mm)
        c2 = _circle(part, top, 'c2')
        with pytest.raises(ValueError) as caught:
            part.boundary([c1, c2], name='Nope')
        assert str(caught.value) == OPEN_OR_MISMATCHED.format(name='Nope')

    def test_dir2_not_touching(self):
        part = _part()
        c1 = _square(part, part.XY_plane, 'c1')
        top = part.offset_plane(part.XY_plane, offset=10 * mm)
        c2 = _square(part, top, 'c2')
        miss = _rail(part, 'away', x=50.0)
        miss()
        with pytest.raises(ValueError) as caught:
            part.boundary([c1, c2], dir2=[miss], name='Nope')
        assert str(caught.value) == DIR2_NOT_TOUCHING.format(
            name='Nope', guide='away')

    def test_dir2_touches_a_circle_off_the_cardinals(self):
        import math

        part = _part()
        c1 = _circle(part, part.XY_plane, 'c1', cx=0.0, cy=0.0, radius=10.0)
        top = part.offset_plane(part.XY_plane, offset=10 * mm)
        c2 = _circle(part, top, 'c2', cx=0.0, cy=0.0, radius=10.0)
        x = 10.0 / math.sqrt(2.0)
        yz = part.offset_plane(part.YZ_plane, offset=x * mm)

        @part.sketch(yz, name='diag')
        def rail(sk):
            a = sk.point(x * mm, 0 * mm, name='a')
            b = sk.point(x * mm, 10 * mm, name='b')
            sk.line(a, b, name='g')
            return sk

        rail()
        node = part.boundary([c1, c2], dir2=[rail], name='Boss')
        assert node.params['dir2'] == ['diag']

    def test_dir2_through_a_circle_centre_is_not_touching(self):
        part = _part()
        c1 = _circle(part, part.XY_plane, 'c1', cx=0.0, cy=0.0, radius=10.0)
        top = part.offset_plane(part.XY_plane, offset=10 * mm)
        c2 = _circle(part, top, 'c2', cx=0.0, cy=0.0, radius=10.0)
        miss = _rail(part, 'through', x=0.0)
        miss()
        with pytest.raises(ValueError) as caught:
            part.boundary([c1, c2], dir2=[miss], name='Nope')
        assert str(caught.value) == DIR2_NOT_TOUCHING.format(
            name='Nope', guide='through')

    def test_dir2_touches_an_ellipse_off_the_cardinals(self):
        import math

        part = _part()
        c1 = _ellipse(part, part.XY_plane, 'c1')
        top = part.offset_plane(part.XY_plane, offset=10 * mm)
        c2 = _ellipse(part, top, 'c2')
        # Axis-aligned 10 × 5 ellipse: (a cos θ, b sin θ) at 45°.
        x = 10.0 * math.cos(math.radians(45.0))
        y = 5.0 * math.sin(math.radians(45.0))
        yz = part.offset_plane(part.YZ_plane, offset=x * mm)

        @part.sketch(yz, name='diag')
        def rail(sk):
            a = sk.point(y * mm, 0 * mm, name='a')
            b = sk.point(y * mm, 10 * mm, name='b')
            sk.line(a, b, name='g')
            return sk

        rail()
        node = part.boundary([c1, c2], dir2=[rail], name='Boss')
        assert node.params['dir2'] == ['diag']

    def test_no_occ_refusal(self, monkeypatch):
        import builtins
        real_import = builtins.__import__

        def fake_import(name, *args, **kwargs):
            if name == 'OCC.Core.BRepOffsetAPI' or name.startswith('OCC.'):
                raise ImportError('no occ in this test')
            return real_import(name, *args, **kwargs)

        monkeypatch.setattr(builtins, '__import__', fake_import)
        with pytest.raises(BoundaryBuildError) as caught:
            require_occ()
        assert str(caught.value) == NO_OCC


class TestBoundarySaveLoad:
    def test_pickle_round_trip_keeps_params(self):
        part = prism_part(guided=True)
        loaded = pickle.loads(pickle.dumps(part))
        node = loaded.get_feature('Boss')
        assert node.kind == 'boundary'
        assert node.params['dir1'] == ['c1', 'c2']
        assert node.params['dir2'] == ['c3', 'c4']
        assert node.method == 'boundary'

    def test_save_and_reload_round_trips(self, tmp_path):
        from kenforma.units import execute_kenforma_source

        path = tmp_path / 'prism.kenforma'
        path.write_text(_BOUNDARY_SOURCE, encoding='utf-8')
        first = execute_kenforma_source(path.read_text(encoding='utf-8'))
        part = first['part']
        node = part.get_feature('Boss')
        assert node.kind == 'boundary'
        assert node.params['dir1'] == ['c1', 'c2']
        again = execute_kenforma_source(path.read_text(encoding='utf-8'))
        reloaded = again['part']
        node2 = reloaded.get_feature('Boss')
        assert node2.kind == node.kind
        assert dict(node2.params) == dict(node.params)

    def test_to_dict_round_trips_kind(self):
        part = prism_part()
        dumped = part.to_dict()
        kinds = [f['kind'] for f in dumped['features']]
        assert 'boundary' in kinds

    def test_two_guide_saved_params_stay_dir1_dir2(self):
        part = prism_part(guided=True)
        node = part.get_feature('Boss')
        assert set(node.params) <= {'dir1', 'dir2'}
        assert node.params['dir1'] == ['c1', 'c2']
        assert node.params['dir2'] == ['c3', 'c4']


class TestExistingHashesUnchanged:
    def test_filleted_block_pin_still_holds(self):
        from pathlib import Path

        from kenforma.geometry.hashing import part_geometry_hash
        from kenforma.runner import KenformaRunner

        path = Path(__file__).resolve().parent.parent / 'examples' / 'filleted_block.kenforma'
        result = KenformaRunner().run(str(path))
        assert result.errors == []
        assert result.part is not None
        assert part_geometry_hash(result.part) == (
            'sha256:13add38db0dd1e9705be4ea89378816b1cda5730c748d081d87b0eb3472945a1'
        )


@pytest.mark.occ
class TestBoundarySolid:
    def _solid(self, part):
        pytest.importorskip('OCC.Core', reason='needs the OCC evaluator')
        from kenforma.export.step import FeatureEvaluator

        evaluator = FeatureEvaluator(part)
        solids = evaluator.evaluate()[1]
        assert solids, evaluator.warnings
        return solids[0], evaluator.warnings

    def _measure(self, solid):
        from OCC.Core.BRepCheck import BRepCheck_Analyzer
        from OCC.Core.BRepGProp import brepgprop
        from OCC.Core.GProp import GProp_GProps
        from OCC.Core.TopAbs import TopAbs_FACE
        from OCC.Core.TopExp import TopExp_Explorer
        from OCC.Core.TopTools import TopTools_IndexedMapOfShape

        props = GProp_GProps()
        brepgprop.VolumeProperties(solid, props)
        seen, walk = TopTools_IndexedMapOfShape(), \
            TopExp_Explorer(solid, TopAbs_FACE)
        while walk.More():
            seen.Add(walk.Current())
            walk.Next()
        return props.Mass(), seen.Size(), BRepCheck_Analyzer(solid).IsValid()

    def _cap_areas(self, solid):
        from OCC.Core.BRepAdaptor import BRepAdaptor_Surface
        from OCC.Core.BRepGProp import brepgprop
        from OCC.Core.GProp import GProp_GProps
        from OCC.Core.GeomAbs import GeomAbs_Plane
        from OCC.Core.TopAbs import TopAbs_FACE
        from OCC.Core.TopExp import TopExp_Explorer
        from OCC.Core.TopoDS import topods

        areas = []
        walk = TopExp_Explorer(solid, TopAbs_FACE)
        while walk.More():
            face = topods.Face(walk.Current())
            adapt = BRepAdaptor_Surface(face)
            if adapt.GetType() == GeomAbs_Plane:
                normal = adapt.Plane().Axis().Direction()
                if abs(normal.Z()) > 0.9:
                    props = GProp_GProps()
                    brepgprop.SurfaceProperties(face, props)
                    areas.append(float(props.Mass()))
            walk.Next()
        return areas

    def _area_bbox(self, solid):
        from OCC.Core.Bnd import Bnd_Box
        from OCC.Core.BRepBndLib import brepbndlib
        from OCC.Core.BRepGProp import brepgprop
        from OCC.Core.GProp import GProp_GProps

        area = GProp_GProps()
        brepgprop.SurfaceProperties(solid, area)
        box = Bnd_Box()
        box.SetGap(0.0)
        brepbndlib.Add(solid, box, False)
        return float(area.Mass()), box.Get()

    def _centre_of_mass(self, solid):
        from OCC.Core.BRepGProp import brepgprop
        from OCC.Core.GProp import GProp_GProps

        props = GProp_GProps()
        brepgprop.VolumeProperties(solid, props)
        c = props.CentreOfMass()
        return (float(c.X()), float(c.Y()), float(c.Z()))

    def _guide_max_gap(self, evaluator, solid, sketch_name, node, n=33):
        sk, plane = evaluator._sketches_by_name[sketch_name]
        wire = evaluator._open_wire(
            sk, plane, node, role='boundary guide')
        skin = evaluator._loft_solid_skin(solid)
        return max(
            evaluator._point_to_shape_mm(point, skin)
            for point in evaluator._sample_wire_mm(wire, n)
        )

    def test_prism_is_a_valid_solid_with_sane_volume(self):
        solid, warnings = self._solid(prism_part())
        volume, faces, valid = self._measure(solid)
        assert valid
        assert volume == pytest.approx(4000.0, rel=1e-3)
        assert faces == 6
        area, bbox = self._area_bbox(solid)
        assert area == pytest.approx(1600.0, rel=1e-3)
        assert bbox == pytest.approx((0.0, 0.0, 0.0, 20.0, 20.0, 10.0), abs=1e-3)
        assert not any('boundary' in w.lower() and 'skip' in w.lower()
                       for w in warnings)

    def test_guided_prism_is_a_valid_solid(self):
        part = _part('one_guide')
        c1 = _square(part, part.XY_plane, 'c1')
        top = part.offset_plane(part.XY_plane, offset=10 * mm)
        c2 = _square(part, top, 'c2')
        g1 = _rail(part, 'c3', x=0.0)
        g1()
        part.boundary([c1, c2], dir2=[g1], name='Boss')
        solid, _warnings = self._solid(part)
        volume, _faces, valid = self._measure(solid)
        assert valid
        assert volume == pytest.approx(4000.0, rel=5e-2)
        assert volume > 0.0
        area, bbox = self._area_bbox(solid)
        assert area == pytest.approx(1600.0, rel=5e-2)
        assert bbox == pytest.approx((0.0, 0.0, 0.0, 20.0, 20.0, 10.0), abs=1.0)

    def test_curved_guide_changes_volume_from_unguided(self):
        solid_u, _ = self._solid(prism_part())
        volume_u, _faces_u, valid_u = self._measure(solid_u)
        assert valid_u

        part = _part('bowed')
        c1 = _square(part, part.XY_plane, 'c1')
        top = part.offset_plane(part.XY_plane, offset=10 * mm)
        c2 = _square(part, top, 'c2')
        bow = _bowed_rail(part)
        bow()
        part.boundary([c1, c2], dir2=[bow], name='Boss')
        solid_g, _ = self._solid(part)
        volume_g, _faces_g, valid_g = self._measure(solid_g)
        assert valid_g
        assert volume_g > 0.0
        assert volume_g != pytest.approx(volume_u, abs=1.0)

    def test_bowed_second_rail_is_refused_or_on_the_skin(self):
        """A bowed 2nd rail is never silently ignored (#3650)."""
        from kenforma.export.step import FeatureBuildError, FeatureEvaluator

        for order in ('straight_then_bow', 'bow_then_straight'):
            part = _part(order)
            c1 = _square(part, part.XY_plane, 'c1')
            top = part.offset_plane(part.XY_plane, offset=10 * mm)
            c2 = _square(part, top, 'c2')
            straight = _rail(part, 'straight', x=0.0)
            bow = _bowed_rail(part, 'bow', x=20.0)
            straight()
            bow()
            guides = ([straight, bow] if order == 'straight_then_bow'
                      else [bow, straight])
            part.boundary([c1, c2], dir2=guides, name='Boss')
            evaluator = FeatureEvaluator(part)
            try:
                solids = evaluator.evaluate()[1]
            except (FeatureBuildError, BoundaryBuildError) as exc:
                assert GUIDES_NOT_HONORED.format(name='Boss') in str(exc)
                continue
            assert solids, evaluator.warnings
            from kenforma.geometry.boundary import _guides_on_skin

            node = part.get_feature('Boss')
            sk, plane = evaluator._sketches_by_name['bow']
            bow_wire = evaluator._open_wire(
                sk, plane, node, role='boundary guide')
            assert _guides_on_skin(evaluator, solids[0], [bow_wire])

    def test_guides_that_cannot_be_honoured_are_refused(self, monkeypatch):
        import kenforma.geometry.boundary as boundary_mod
        from kenforma.export.step import FeatureBuildError, FeatureEvaluator

        monkeypatch.setattr(
            boundary_mod, '_thru_sections_guide_callable',
            lambda _maker: None)
        monkeypatch.setattr(
            boundary_mod, '_honor_dir2_guides',
            lambda *_args, **_kwargs: None)

        part = prism_part(guided=True)
        evaluator = FeatureEvaluator(part)
        with pytest.raises((FeatureBuildError, BoundaryBuildError)) as caught:
            evaluator.evaluate()
        assert GUIDES_NOT_HONORED.format(name='Boss') in str(caught.value)

    def _assert_guides_on_skin(self, part, sketch_names):
        from kenforma.export.step import FeatureEvaluator

        evaluator = FeatureEvaluator(part)
        solids = evaluator.evaluate()[1]
        assert solids
        solid = solids[0]
        volume, _faces, valid = self._measure(solid)
        assert valid
        assert volume > 0.0
        node = part.get_feature('Boss')
        skin = evaluator._loft_solid_skin(solid)
        for sketch_name in sketch_names:
            gap = self._guide_max_gap(
                evaluator, solid, sketch_name, node, n=33)
            assert gap < _GUIDE_ON_SKIN_MM, (sketch_name, gap)
        for sketch_name in node.params['dir1']:
            sk, plane = evaluator._sketches_by_name[sketch_name]
            wire = evaluator._loft_wire(sk, plane, node)
            gap = max(
                evaluator._point_to_shape_mm(point, skin)
                for point in evaluator._sample_wire_mm(wire, 33)
            )
            assert gap < _GUIDE_ON_SKIN_MM, (sketch_name, gap)
        return solid, volume

    def _refuse(self, part, name='Nope'):
        from kenforma.export.step import FeatureBuildError, FeatureEvaluator

        evaluator = FeatureEvaluator(part)
        with pytest.raises((FeatureBuildError, BoundaryBuildError, ValueError)) as caught:
            evaluator.evaluate()
        msg = str(caught.value)
        for leak in (
            'RuntimeError', 'IndexError', 'NearestPoints', 'NCollection',
            'wrapped curve segment',
        ):
            assert leak not in msg, msg
        return msg

    def test_two_straight_rails_lie_on_the_skin(self):
        """QA probe: two straight rails on a 20 mm square (#3650)."""
        part = _part('two_straight')
        c1 = _square(part, part.XY_plane, 'c1')
        top = part.offset_plane(part.XY_plane, offset=10 * mm)
        c2 = _square(part, top, 'c2')
        g1 = _rail(part, 'c3', x=0.0)
        g2 = _rail(part, 'c4', x=20.0)
        g1()
        g2()
        part.boundary([c1, c2], dir2=[g1, g2], name='Boss')
        solid, volume = self._assert_guides_on_skin(part, ['c3', 'c4'])
        assert volume == pytest.approx(4000.0, rel=1e-6)
        _n_volume, faces, valid = self._measure(solid)
        assert valid
        assert faces == 6
        caps = self._cap_areas(solid)
        assert len(caps) == 2
        for area in caps:
            assert area == pytest.approx(400.0, rel=1e-6)
        area, _bbox = self._area_bbox(solid)
        assert area == pytest.approx(1600.0, rel=1e-6)
        assert self._centre_of_mass(solid) == pytest.approx(
            (10.0, 10.0, 5.0), abs=1e-6)

    def test_straight_and_bowed_rails_lie_on_the_skin(self):
        """QA probe: straight + bowed rails on a 20 mm square (#3650)."""
        part = _part('straight_bow')
        c1 = _square(part, part.XY_plane, 'c1')
        top = part.offset_plane(part.XY_plane, offset=10 * mm)
        c2 = _square(part, top, 'c2')
        straight = _rail(part, 'straight', x=0.0)
        bow = _bowed_rail(part, 'bow', x=20.0)
        straight()
        bow()
        part.boundary([c1, c2], dir2=[straight, bow], name='Boss')
        solid, volume = self._assert_guides_on_skin(part, ['straight', 'bow'])
        assert volume == pytest.approx(4066.84542087788, rel=1e-6)
        area, _bbox = self._area_bbox(solid)
        assert area == pytest.approx(1608.6206056955684, rel=1e-6)
        assert self._centre_of_mass(solid) == pytest.approx(
            (10.16876313047218, 9.944922919086434, 5.0), abs=1e-6)

    def test_mid_edge_rails_keep_the_prism_volume_and_area(self):
        """QA2: mid-edge front/back rails (historically +7.3% volume)."""
        part = _part('mid_edge')
        c1 = _square(part, part.XY_plane, 'c1')
        top = part.offset_plane(part.XY_plane, offset=10 * mm)
        c2 = _square(part, top, 'c2')
        g1 = _rail(part, 'front', x=10.0, y=0.0)
        g2 = _rail(part, 'back', x=10.0, y=20.0)
        g1()
        g2()
        part.boundary([c1, c2], dir2=[g1, g2], name='Boss')
        solid, volume = self._assert_guides_on_skin(part, ['front', 'back'])
        assert volume == pytest.approx(4000.0, rel=1e-6)
        _n_volume, faces, valid = self._measure(solid)
        assert valid
        assert faces == 8
        area, _bbox = self._area_bbox(solid)
        assert area == pytest.approx(1600.0, rel=1e-6)
        assert self._centre_of_mass(solid) == pytest.approx(
            (10.0, 10.0, 5.0), abs=1e-6)

    def test_identical_guides_are_refused_without_an_occ_leak(self):
        """QA2 F-A: coincident rails must not leak NearestPoints IndexError."""
        part = _part('identical')
        c1 = _square(part, part.XY_plane, 'c1')
        top = part.offset_plane(part.XY_plane, offset=10 * mm)
        c2 = _square(part, top, 'c2')
        g1 = _rail(part, 'ga', x=0.0)
        g2 = _rail(part, 'gb', x=0.0)
        g1()
        g2()
        part.boundary([c1, c2], dir2=[g1, g2], name='Nope')
        msg = self._refuse(part)
        assert GUIDES_CROSS.format(name='Nope') in msg
        assert msg == GUIDES_CROSS.format(name='Nope')

    def test_three_guides_lie_on_the_skin(self):
        part = _part('three')
        c1 = _square(part, part.XY_plane, 'c1')
        top = part.offset_plane(part.XY_plane, offset=10 * mm)
        c2 = _square(part, top, 'c2')
        g1 = _rail(part, 'c3', x=0.0)
        g2 = _rail(part, 'c4', x=20.0)
        g1()
        g2()

        @part.sketch(part.YZ_plane, name='c5')
        def g3(sk):
            a = sk.point(20 * mm, 0 * mm, name='c5_a')
            b = sk.point(20 * mm, 10 * mm, name='c5_b')
            sk.line(a, b, name='c5_g')
            return sk

        g3()
        part.boundary([c1, c2], dir2=[g1, g2, g3], name='Boss')
        solid, volume = self._assert_guides_on_skin(part, ['c3', 'c4', 'c5'])
        assert volume == pytest.approx(4000.0, rel=1e-6)

    def test_crossing_guides_are_refused(self):
        from kenforma.export.step import FeatureBuildError, FeatureEvaluator

        part = _part('cross')
        c1 = _square(part, part.XY_plane, 'c1')
        top = part.offset_plane(part.XY_plane, offset=10 * mm)
        c2 = _square(part, top, 'c2')

        @part.sketch(part.XZ_plane, name='ga')
        def ga(sk):
            a = sk.point(0 * mm, 0 * mm, name='ga_a')
            b = sk.point(20 * mm, 10 * mm, name='ga_b')
            sk.line(a, b, name='ga_g')
            return sk

        @part.sketch(part.XZ_plane, name='gb')
        def gb(sk):
            a = sk.point(20 * mm, 0 * mm, name='gb_a')
            b = sk.point(0 * mm, 10 * mm, name='gb_b')
            sk.line(a, b, name='gb_g')
            return sk

        ga()
        gb()
        part.boundary([c1, c2], dir2=[ga, gb], name='Nope')
        evaluator = FeatureEvaluator(part)
        with pytest.raises((FeatureBuildError, BoundaryBuildError)) as caught:
            evaluator.evaluate()
        assert GUIDES_CROSS.format(name='Nope') in str(caught.value)

    def test_overshooting_guides_are_refused_as_off_span(self):
        from kenforma.export.step import FeatureBuildError, FeatureEvaluator

        part = _part('overshoot')
        c1 = _square(part, part.XY_plane, 'c1')
        top = part.offset_plane(part.XY_plane, offset=10 * mm)
        c2 = _square(part, top, 'c2')
        short = _rail(part, 'c4', x=20.0)
        short()

        @part.sketch(part.XZ_plane, name='long')
        def long_rail(sk):
            a = sk.point(0 * mm, -5 * mm, name='long_a')
            b = sk.point(0 * mm, 15 * mm, name='long_b')
            sk.line(a, b, name='long_g')
            return sk

        long_rail()
        part.boundary([c1, c2], dir2=[long_rail, short], name='Nope')
        evaluator = FeatureEvaluator(part)
        with pytest.raises((FeatureBuildError, BoundaryBuildError)) as caught:
            evaluator.evaluate()
        assert GUIDES_OFF_SPAN.format(
            name='Nope', guide='long') in str(caught.value)

    @pytest.mark.timing
    def test_crossing_guide_refusal_stays_cheap(self):
        import time

        from kenforma.export.step import FeatureBuildError, FeatureEvaluator

        started = time.perf_counter()
        self._solid(prism_part())
        unguided = time.perf_counter() - started

        part = _part('cross_cost')
        c1 = _square(part, part.XY_plane, 'c1')
        top = part.offset_plane(part.XY_plane, offset=10 * mm)
        c2 = _square(part, top, 'c2')

        @part.sketch(part.XZ_plane, name='ga')
        def ga(sk):
            a = sk.point(0 * mm, 0 * mm, name='ga_a')
            b = sk.point(20 * mm, 10 * mm, name='ga_b')
            sk.line(a, b, name='ga_g')
            return sk

        @part.sketch(part.XZ_plane, name='gb')
        def gb(sk):
            a = sk.point(20 * mm, 0 * mm, name='gb_a')
            b = sk.point(0 * mm, 10 * mm, name='gb_b')
            sk.line(a, b, name='gb_g')
            return sk

        ga()
        gb()
        part.boundary([c1, c2], dir2=[ga, gb], name='Nope')
        started = time.perf_counter()
        evaluator = FeatureEvaluator(part)
        with pytest.raises((FeatureBuildError, BoundaryBuildError)):
            evaluator.evaluate()
        refused = time.perf_counter() - started
        assert refused < max(2.0, 20.0 * unguided)

    def test_guides_meeting_on_the_bottom_section_are_refused(self):
        from kenforma.export.step import FeatureBuildError, FeatureEvaluator

        part = _part('meet_bottom')
        c1 = _square(part, part.XY_plane, 'c1')
        top = part.offset_plane(part.XY_plane, offset=10 * mm)
        c2 = _square(part, top, 'c2')

        @part.sketch(part.XZ_plane, name='ga')
        def ga(sk):
            a = sk.point(10 * mm, 0 * mm, name='ga_a')
            b = sk.point(0 * mm, 10 * mm, name='ga_b')
            sk.line(a, b, name='ga_g')
            return sk

        @part.sketch(part.XZ_plane, name='gb')
        def gb(sk):
            a = sk.point(10 * mm, 0 * mm, name='gb_a')
            b = sk.point(20 * mm, 10 * mm, name='gb_b')
            sk.line(a, b, name='gb_g')
            return sk

        ga()
        gb()
        part.boundary([c1, c2], dir2=[ga, gb], name='Nope')
        evaluator = FeatureEvaluator(part)
        with pytest.raises((FeatureBuildError, BoundaryBuildError)) as caught:
            evaluator.evaluate()
        assert 'guides meet on a direction-1 profile' in str(caught.value)

    def test_guides_meeting_on_the_top_section_are_refused(self):
        from kenforma.export.step import FeatureBuildError, FeatureEvaluator

        part = _part('meet_top')
        c1 = _square(part, part.XY_plane, 'c1')
        top = part.offset_plane(part.XY_plane, offset=10 * mm)
        c2 = _square(part, top, 'c2')

        @part.sketch(part.XZ_plane, name='ga')
        def ga(sk):
            a = sk.point(0 * mm, 0 * mm, name='ga_a')
            b = sk.point(10 * mm, 10 * mm, name='ga_b')
            sk.line(a, b, name='ga_g')
            return sk

        @part.sketch(part.XZ_plane, name='gb')
        def gb(sk):
            a = sk.point(20 * mm, 0 * mm, name='gb_a')
            b = sk.point(10 * mm, 10 * mm, name='gb_b')
            sk.line(a, b, name='gb_g')
            return sk

        ga()
        gb()
        part.boundary([c1, c2], dir2=[ga, gb], name='Nope')
        evaluator = FeatureEvaluator(part)
        with pytest.raises((FeatureBuildError, BoundaryBuildError)) as caught:
            evaluator.evaluate()
        assert 'guides meet on a direction-1 profile' in str(caught.value)

    def test_guides_crossing_at_a_non_lowest_extremum_are_refused(self):
        from kenforma.export.step import FeatureBuildError, FeatureEvaluator

        part = _part('cross_second')
        c1 = _square(part, part.XY_plane, 'c1')
        top = part.offset_plane(part.XY_plane, offset=10 * mm)
        c2 = _square(part, top, 'c2')

        @part.sketch(part.XZ_plane, name='ga')
        def ga(sk):
            a = sk.point(0 * mm, 0 * mm, name='ga_a')
            b = sk.point(20 * mm, 10 * mm, name='ga_b')
            sk.line(a, b, name='ga_g')
            return sk

        gb = _xz_polyline(part, 'gb', [(0.0, 0.0), (20.0, 3.0), (0.0, 10.0)])
        ga()
        gb()
        part.boundary([c1, c2], dir2=[ga, gb], name='Nope')
        evaluator = FeatureEvaluator(part)
        with pytest.raises((FeatureBuildError, BoundaryBuildError)) as caught:
            evaluator.evaluate()
        assert GUIDES_CROSS.format(name='Nope') in str(caught.value)

    def test_guides_that_meet_at_a_section_and_cross_elsewhere_are_refused(self):
        """QA2 F-C: closest extremum is the section meet; another still crosses."""
        from kenforma.export.step import FeatureBuildError, FeatureEvaluator

        part = _part('meet_and_cross')
        c1 = _square(part, part.XY_plane, 'c1')
        top = part.offset_plane(part.XY_plane, offset=10 * mm)
        c2 = _square(part, top, 'c2')
        ga = _xz_line(part, 'ga', 0.0, 0.0, 20.0, 10.0)
        gb = _xz_polyline(part, 'gb', [(0.0, 0.0), (15.0, 5.0), (0.0, 10.0)])
        ga()
        gb()
        part.boundary([c1, c2], dir2=[ga, gb], name='Nope')
        evaluator = FeatureEvaluator(part)
        with pytest.raises((FeatureBuildError, BoundaryBuildError)) as caught:
            evaluator.evaluate()
        msg = str(caught.value)
        for leak in ('IndexError', 'NearestPoints', 'RuntimeError'):
            assert leak not in msg
        assert GUIDES_CROSS.format(name='Nope') in msg

    def test_raised_input_tolerance_raises_the_sewing_tolerance(self):
        from OCC.Core.BRep import BRep_Builder
        from OCC.Core.BRepBuilderAPI import (
            BRepBuilderAPI_MakeEdge,
            BRepBuilderAPI_MakeWire,
        )
        from OCC.Core.BRepGProp import brepgprop
        from OCC.Core.GProp import GProp_GProps
        from OCC.Core.TopAbs import TopAbs_VERTEX
        from OCC.Core.TopExp import TopExp_Explorer
        from OCC.Core.TopoDS import topods
        from OCC.Core.gp import gp_Pnt

        from kenforma.geometry.boundary import (
            _honor_dir2_multi_guides,
            _model_tolerance_mm,
            _wire_edges,
        )

        def _square_wire(z):
            pts = ((0.0, 0.0, z), (20.0, 0.0, z),
                   (20.0, 20.0, z), (0.0, 20.0, z))
            maker = BRepBuilderAPI_MakeWire()
            for start, end in zip(pts, pts[1:] + pts[:1]):
                maker.Add(BRepBuilderAPI_MakeEdge(
                    gp_Pnt(*start), gp_Pnt(*end)).Edge())
            return maker.Wire()

        def _rail_wire(x):
            return BRepBuilderAPI_MakeWire(
                BRepBuilderAPI_MakeEdge(
                    gp_Pnt(x, 0.0, 0.0), gp_Pnt(x, 0.0, 10.0)
                ).Edge()
            ).Wire()

        wires = [_square_wire(0.0), _square_wire(10.0)]
        guides = [_rail_wire(0.0), _rail_wire(20.0)]
        builder = BRep_Builder()
        for shape in wires + guides:
            for edge in _wire_edges(shape):
                builder.UpdateEdge(edge, 1.0e-4)
            walk = TopExp_Explorer(shape, TopAbs_VERTEX)
            while walk.More():
                builder.UpdateVertex(topods.Vertex(walk.Current()), 1.0e-4)
                walk.Next()
        assert _model_tolerance_mm(*wires, *guides) >= 1.0e-4 - 1e-12
        solid = _honor_dir2_multi_guides(
            wires, guides, name='Boss', guide_names=['c3', 'c4'])
        props = GProp_GProps()
        brepgprop.VolumeProperties(solid, props)
        assert props.Mass() == pytest.approx(4000.0, rel=1e-6)

    def test_a_guide_that_misses_the_profiles_raises_guides_miss(self):
        """QA2 F-B: GUIDES_MISS is reachable when DIR2_NOT_TOUCHING is skipped."""
        from OCC.Core.BRepBuilderAPI import (
            BRepBuilderAPI_MakeEdge,
            BRepBuilderAPI_MakeWire,
        )
        from OCC.Core.gp import gp_Pnt

        from kenforma.geometry.boundary import _honor_dir2_multi_guides

        def _square_wire(z):
            pts = ((0.0, 0.0, z), (20.0, 0.0, z),
                   (20.0, 20.0, z), (0.0, 20.0, z))
            maker = BRepBuilderAPI_MakeWire()
            for start, end in zip(pts, pts[1:] + pts[:1]):
                maker.Add(BRepBuilderAPI_MakeEdge(
                    gp_Pnt(*start), gp_Pnt(*end)).Edge())
            return maker.Wire()

        def _rail_xyz(x, y, z0=0.0, z1=10.0):
            return BRepBuilderAPI_MakeWire(
                BRepBuilderAPI_MakeEdge(
                    gp_Pnt(x, y, z0), gp_Pnt(x, y, z1)
                ).Edge()
            ).Wire()

        with pytest.raises(BoundaryBuildError) as caught:
            _honor_dir2_multi_guides(
                [_square_wire(0.0), _square_wire(10.0)],
                [_rail_xyz(0.0, 0.0), _rail_xyz(10.0, 5.0)],
                name='Nope',
                guide_names=['ok', 'miss'],
            )
        msg = str(caught.value)
        for leak in ('IndexError', 'NearestPoints', 'RuntimeError'):
            assert leak not in msg
        assert msg == GUIDES_MISS.format(name='Nope', guide='miss')

    def test_evaluator_refuses_when_a_guide_does_not_meet_the_profiles(
            self, monkeypatch):
        """K4: GUIDES_MISS on the evaluator path (DIR2_NOT_TOUCHING skipped)."""
        import kenforma.geometry.boundary as boundary_mod
        from kenforma.export.step import FeatureBuildError, FeatureEvaluator

        monkeypatch.setattr(
            boundary_mod, 'check_dir2_touch', lambda *_a, **_k: None)
        part = _part('eval_miss')
        c1 = _square(part, part.XY_plane, 'c1')
        top = part.offset_plane(part.XY_plane, offset=10 * mm)
        c2 = _square(part, top, 'c2')
        g1 = _rail(part, 'ok', x=0.0)
        g2 = _rail(part, 'miss', x=10.0, y=5.0)
        g1()
        g2()
        part.boundary([c1, c2], dir2=[g1, g2], name='Nope')
        with pytest.raises((FeatureBuildError, BoundaryBuildError)) as caught:
            FeatureEvaluator(part).evaluate()
        msg = str(caught.value)
        for leak in ('IndexError', 'NearestPoints', 'RuntimeError'):
            assert leak not in msg
        assert GUIDES_MISS.format(name='Nope', guide='miss') in msg

    def test_two_plus_on_skin_gate_refuses_a_prism_that_ignores_guides(
            self, monkeypatch):
        """K4: removing the 2+-guide on-skin gate would accept an unguided prism."""
        import kenforma.geometry.boundary as boundary_mod
        from kenforma.export.step import FeatureBuildError, FeatureEvaluator

        unguided, _warnings = self._solid(prism_part())
        monkeypatch.setattr(
            boundary_mod, '_honor_dir2_multi_guides',
            lambda *_a, **_k: unguided)
        part = _part('gate')
        c1 = _square(part, part.XY_plane, 'c1')
        top = part.offset_plane(part.XY_plane, offset=10 * mm)
        c2 = _square(part, top, 'c2')
        g1 = _rail(part, 'straight', x=0.0)
        g2 = _bowed_rail(part, 'bow', x=20.0)
        g1()
        g2()
        part.boundary([c1, c2], dir2=[g1, g2], name='Nope')
        with pytest.raises((FeatureBuildError, BoundaryBuildError)) as caught:
            FeatureEvaluator(part).evaluate()
        msg = str(caught.value)
        for leak in ('IndexError', 'NearestPoints', 'RuntimeError'):
            assert leak not in msg
        assert GUIDES_NOT_HONORED.format(name='Nope') in msg

    def test_three_bowed_guides_lie_on_the_skin(self):
        """K4: the bow is off-corner; dropping it from the network restores 4000."""
        part = _part('three_bowed')
        c1 = _square(part, part.XY_plane, 'c1')
        top = part.offset_plane(part.XY_plane, offset=10 * mm)
        c2 = _square(part, top, 'c2')
        g1 = _rail(part, 'c3', x=0.0)
        g2 = _bowed_rail(part, 'bow', x=20.0)
        g3 = _yz_rail(part, 'c5', y=20.0)
        g1()
        g2()
        g3()
        part.boundary([c1, c2], dir2=[g1, g2, g3], name='Boss')
        solid, volume = self._assert_guides_on_skin(part, ['c3', 'bow', 'c5'])
        assert abs(volume - 4000.0) > 1.0
        assert volume == pytest.approx(4066.84542087788, rel=1e-6)

    def test_swapped_guide_order_matches_two_straight(self):
        part = _part('swapped')
        c1 = _square(part, part.XY_plane, 'c1')
        top = part.offset_plane(part.XY_plane, offset=10 * mm)
        c2 = _square(part, top, 'c2')
        g1 = _rail(part, 'c3', x=0.0)
        g2 = _rail(part, 'c4', x=20.0)
        g1()
        g2()
        part.boundary([c1, c2], dir2=[g2, g1], name='Boss')
        solid, volume = self._assert_guides_on_skin(part, ['c3', 'c4'])
        assert volume == pytest.approx(4000.0, rel=1e-6)

    def test_reversed_guide_is_reoriented_and_builds(self):
        part = _part('reversed')
        c1 = _square(part, part.XY_plane, 'c1')
        top = part.offset_plane(part.XY_plane, offset=10 * mm)
        c2 = _square(part, top, 'c2')
        g1 = _rail(part, 'c3', x=0.0)
        g2 = _rail(part, 'c4', x=20.0, z0=10.0, z1=0.0)
        g1()
        g2()
        part.boundary([c1, c2], dir2=[g1, g2], name='Boss')
        solid, volume = self._assert_guides_on_skin(part, ['c3', 'c4'])
        assert volume == pytest.approx(4000.0, rel=1e-6)

    def test_inward_bow_builds_with_guides_on_the_skin(self):
        part = _part('inward')
        c1 = _square(part, part.XY_plane, 'c1')
        top = part.offset_plane(part.XY_plane, offset=10 * mm)
        c2 = _square(part, top, 'c2')
        g1 = _rail(part, 'straight', x=0.0)
        g2 = _bowed_rail(part, 'bow', x=20.0, inward=True)
        g1()
        g2()
        part.boundary([c1, c2], dir2=[g1, g2], name='Boss')
        solid, volume = self._assert_guides_on_skin(part, ['straight', 'bow'])
        assert volume == pytest.approx(3933.154579122116, rel=1e-6)

    def test_reversed_and_inward_guides_lie_on_the_skin(self):
        """Kernel owner: last-section-first rail + inward bow."""
        part = _part('reversed_inward')
        c1 = _square(part, part.XY_plane, 'c1')
        top = part.offset_plane(part.XY_plane, offset=10 * mm)
        c2 = _square(part, top, 'c2')
        down = _rail(part, 'down', x=0.0, z0=10.0, z1=0.0)
        inbow = _bowed_rail(part, 'inbow', x=20.0, inward=True)
        down()
        inbow()
        part.boundary([c1, c2], dir2=[down, inbow], name='Boss')
        solid, volume = self._assert_guides_on_skin(part, ['down', 'inbow'])
        assert volume == pytest.approx(3933.154579122116, rel=1e-6)

    def test_tangent_start_builds_with_pinned_volume(self):
        part = _part('tangent_start')
        c1 = _square(part, part.XY_plane, 'c1')
        top = part.offset_plane(part.XY_plane, offset=10 * mm)
        c2 = _square(part, top, 'c2')
        g1 = _rail(part, 'c3', x=0.0)
        g2 = _tangent_start_rail(part, 'tan', x=20.0, inward=True)
        g1()
        g2()
        part.boundary([c1, c2], dir2=[g1, g2], name='Boss')
        solid, volume = self._assert_guides_on_skin(part, ['c3', 'tan'])
        # True volume (adaptive GProp 3632.59199, slice 3632.59688,
        # mesh 3632.6013); 3633.7303 was default GProp across C0 knots.
        assert volume == pytest.approx(3632.59199, rel=1e-6)

    def test_two_circles_with_meridians_lie_on_the_skin(self):
        part = _part('circles')
        c1 = _circle(part, part.XY_plane, 'c1')
        top = part.offset_plane(part.XY_plane, offset=10 * mm)
        c2 = _circle(part, top, 'c2')
        g1 = _rail(part, 'g1', x=0.0, y=10.0)
        g2 = _rail(part, 'g2', x=20.0, y=10.0)
        g1()
        g2()
        part.boundary([c1, c2], dir2=[g1, g2], name='Boss')
        _solid, volume = self._assert_guides_on_skin(part, ['g1', 'g2'])
        # Straight meridians on a r=10 mm, 10 mm tall cylinder.
        assert volume == pytest.approx(math.pi * 1000.0, rel=1e-6)

    def test_third_listed_guide_bowed_changes_the_solid(self):
        """Kernel r2: dropping the LAST listed guide must not pass."""
        part = _part('third_bowed')
        c1 = _square(part, part.XY_plane, 'c1')
        top = part.offset_plane(part.XY_plane, offset=10 * mm)
        c2 = _square(part, top, 'c2')
        g1 = _rail(part, 'c3', x=0.0)
        g2 = _rail(part, 'c4', x=20.0)
        g1()
        g2()
        half = math.degrees(math.atan2(5.0, 12.0))

        @part.sketch(part.YZ_plane, name='ybow')
        def ybow(sk):
            centre = sk.point(8 * mm, 5 * mm, name='ybow_o')
            sk.arc(centre, 13 * mm, -half * degree, 2 * half * degree,
                   name='ybow_g')
            return sk

        ybow()
        part.boundary([c1, c2], dir2=[g1, g2, ybow], name='Boss')
        _solid, volume = self._assert_guides_on_skin(
            part, ['c3', 'c4', 'ybow'])
        assert abs(volume - 4000.0) > 1.0

    def test_bowed_guide_on_circles_builds_or_refuses_in_plain_words(self):
        from kenforma.export.step import FeatureBuildError, FeatureEvaluator

        part = _part('bowed_circles')
        c1 = _circle(part, part.XY_plane, 'c1')
        top = part.offset_plane(part.XY_plane, offset=10 * mm)
        c2 = _circle(part, top, 'c2')
        g1 = _rail(part, 'g1', x=0.0, y=10.0)
        g2 = _bowed_rail(part, 'bow', x=20.0, y=10.0)
        g1()
        g2()
        part.boundary([c1, c2], dir2=[g1, g2], name='Boss')
        evaluator = FeatureEvaluator(part)
        try:
            solids = evaluator.evaluate()[1]
        except (FeatureBuildError, BoundaryBuildError) as exc:
            msg = str(exc)
            for leak in ('RuntimeError', 'IndexError', 'NearestPoints',
                         'wrapped curve segment'):
                assert leak not in msg, msg
            assert GUIDES_NOT_HONORED.format(name='Boss') in msg
            return
        assert solids
        self._assert_guides_on_skin(part, ['g1', 'bow'])

    def test_diag_and_rail_meeting_at_the_last_profile_are_refused(self):
        part = _part('diag_last')
        c1 = _square(part, part.XY_plane, 'c1')
        top = part.offset_plane(part.XY_plane, offset=10 * mm)
        c2 = _square(part, top, 'c2')
        g1 = _xz_line(part, 'diag', 0.0, 0.0, 20.0, 10.0)
        g2 = _rail(part, 'rail', x=20.0)
        g1()
        g2()
        part.boundary([c1, c2], dir2=[g1, g2], name='Nope')
        msg = self._refuse(part)
        assert 'guides meet on a direction-1 profile' in msg

    def test_diag_and_rail_meeting_at_the_first_profile_are_refused(self):
        part = _part('diag_first')
        c1 = _square(part, part.XY_plane, 'c1')
        top = part.offset_plane(part.XY_plane, offset=10 * mm)
        c2 = _square(part, top, 'c2')
        g1 = _xz_line(part, 'diag', 0.0, 0.0, 20.0, 10.0)
        g2 = _rail(part, 'rail', x=0.0)
        g1()
        g2()
        part.boundary([c1, c2], dir2=[g1, g2], name='Nope')
        msg = self._refuse(part)
        assert 'guides meet on a direction-1 profile' in msg

    def test_two_guides_starting_at_the_same_corner_are_refused(self):
        part = _part('same_corner')
        c1 = _square(part, part.XY_plane, 'c1')
        top = part.offset_plane(part.XY_plane, offset=10 * mm)
        c2 = _square(part, top, 'c2')
        g1 = _rail(part, 'ga', x=0.0)
        g2 = _yz_rail(part, 'gb', y=0.0)
        g1()
        g2()
        part.boundary([c1, c2], dir2=[g1, g2], name='Nope')
        msg = self._refuse(part)
        assert (
            'guides meet on a direction-1 profile' in msg
            or GUIDES_CROSS.format(name='Nope') in msg
            or GUIDES_NOT_HONORED.format(name='Nope') in msg
        )

    def test_overshoot_of_0_04_mm_builds(self):
        part = _part('over04')
        c1 = _square(part, part.XY_plane, 'c1')
        top = part.offset_plane(part.XY_plane, offset=10 * mm)
        c2 = _square(part, top, 'c2')
        g1 = _rail(part, 'long', x=0.0, z0=-0.04, z1=10.04)
        g2 = _rail(part, 'c4', x=20.0)
        g1()
        g2()
        part.boundary([c1, c2], dir2=[g1, g2], name='Boss')
        solid, volume = self._assert_guides_on_skin(part, ['long', 'c4'])
        assert volume == pytest.approx(4000.0, rel=1e-6)

    def test_overshoot_of_0_06_mm_is_refused(self):
        part = _part('over06')
        c1 = _square(part, part.XY_plane, 'c1')
        top = part.offset_plane(part.XY_plane, offset=10 * mm)
        c2 = _square(part, top, 'c2')
        g1 = _rail(part, 'long', x=0.0, z0=-0.06, z1=10.06)
        g2 = _rail(part, 'c4', x=20.0)
        g1()
        g2()
        part.boundary([c1, c2], dir2=[g1, g2], name='Nope')
        msg = self._refuse(part)
        assert GUIDES_OFF_SPAN.format(name='Nope', guide='long') in msg

    def test_gap_of_0_04_mm_is_refused(self):
        part = _part('gap04')
        c1 = _square(part, part.XY_plane, 'c1')
        top = part.offset_plane(part.XY_plane, offset=10 * mm)
        c2 = _square(part, top, 'c2')
        g1 = _rail(part, 'c3', x=0.0)
        g2 = _rail(part, 'miss', x=20.04)
        g1()
        g2()
        with pytest.raises((ValueError, BoundaryBuildError)) as caught:
            part.boundary([c1, c2], dir2=[g1, g2], name='Nope')
        msg = str(caught.value)
        for leak in ('RuntimeError', 'IndexError', 'NearestPoints'):
            assert leak not in msg
        assert 'miss' in msg

    def test_short_rail_is_refused(self):
        part = _part('short')
        c1 = _square(part, part.XY_plane, 'c1')
        top = part.offset_plane(part.XY_plane, offset=10 * mm)
        c2 = _square(part, top, 'c2')
        g1 = _rail(part, 'c3', x=0.0)
        g2 = _rail(part, 'short', x=20.0, z0=0.0, z1=5.0)
        g1()
        g2()
        with pytest.raises((ValueError, BoundaryBuildError)) as caught:
            part.boundary([c1, c2], dir2=[g1, g2], name='Nope')
        msg = str(caught.value)
        for leak in ('RuntimeError', 'IndexError', 'NearestPoints'):
            assert leak not in msg
        assert 'short' in msg

    def test_two_circles_are_a_valid_frustum(self):
        part = _part('frustum')
        c1 = _circle(part, part.XY_plane, 'c1', cx=0.0, cy=0.0, radius=10.0)
        top = part.offset_plane(part.XY_plane, offset=10 * mm)
        c2 = _circle(part, top, 'c2', cx=0.0, cy=0.0, radius=10.0)
        part.boundary([c1, c2], name='Boss')
        solid, _warnings = self._solid(part)
        volume, _faces, valid = self._measure(solid)
        assert valid
        import math

        assert volume == pytest.approx(math.pi * 10.0 ** 2 * 10.0, rel=1e-4)

    def test_an_interior_major_arc_is_refused_as_self_intersecting(self):
        """QA2: a guide arc through the solid's interior must not silently build."""
        part = _part('interior_arc')
        c1 = _square(part, part.XY_plane, 'c1')
        top = part.offset_plane(part.XY_plane, offset=10 * mm)
        c2 = _square(part, top, 'c2')
        g1 = _rail(part, 'straight', x=0.0)
        g2 = _interior_major_arc_rail(part, 'interior', x=20.0)
        g1()
        g2()
        part.boundary([c1, c2], dir2=[g1, g2], name='Nope')
        msg = self._refuse(part)
        assert GUIDES_NOT_HONORED.format(name='Nope') in msg
        assert 'self-intersects' in msg

    def test_orient_closed_solid_failure_is_surfaced(self, monkeypatch):
        from OCC.Core.BRepLib import breplib

        def _boom(_solid):
            raise RuntimeError('orient failed')

        monkeypatch.setattr(breplib, 'OrientClosedSolid', _boom)
        part = prism_part(guided=True)
        msg = self._refuse(part, name='Boss')
        assert GUIDES_NOT_HONORED.format(name='Boss') in msg
        assert 'could not be oriented' in msg
        assert 'RuntimeError' not in msg
        assert 'orient failed' not in msg
