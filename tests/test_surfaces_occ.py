"""
tests/test_surfaces_occ.py
==========================
B-rep for ``Part.surface_extrude``, ``Part.knit``, and
``Part.replace_face``.

Knit of six box faces is a valid solid with the box volume.
``replace_face`` changes volume as expected. Both pass BRepCheck.
Mass properties refuse a surface body exactly. Old-style solids
still measure.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

from kenforma.export.step import FeatureEvaluator
from kenforma.geometry.measure import MeasureError, mass_properties
from kenforma.part import Material, Part
from kenforma.geometry.hashing import part_geometry_hash
from kenforma.part.surfaces import (
    KNIT_MANY_SHELLS,
    KNIT_OPEN_SOLID,
    KNIT_STRAY_FACES,
    MASS_PROPERTIES_SURFACE_BODY,
    MASS_PROPERTIES_SURFACE_BODY_CODE,
    REPLACE_MANY_KEEPERS,
    REPLACE_NO_ADJACENT,
    REPLACE_NO_INTERSECT,
    REPLACE_NO_SEPARATE,
)
from kenforma.units import UnitSystem, degree, mm

sys.path.insert(0, str(Path(__file__).parent))


def _occ_ready() -> bool:
    try:
        import OCC  # noqa: F401
    except ImportError:
        return False
    return True


pytestmark = [
    pytest.mark.occ,
    pytest.mark.skipif(
        not _occ_ready(),
        reason='pythonocc-core is not installed',
    ),
]


def _part() -> Part:
    return Part(
        name='sheet',
        units=UnitSystem(length=mm, angle=degree),
        material=Material.aluminum(),
    )


def _line(part, plane, a, b, *, name):
    @part.sketch(plane, name=name + '_sk')
    def profile(sk, a=a, b=b, label=name):
        sk.polyline([a, b], closed=False, name=label + '_pl')
        return sk

    return profile


def _surface(part, plane, a, b, depth, direction, name):
    profile = _line(part, plane, a, b, name=name)
    return part.surface_extrude(
        profile, depth=depth, direction=direction, name=name)


def _box_surfaces(part, *, lx=10 * mm, ly=20 * mm, lz=30 * mm):
    """Six open-line surface extrudes of an lx × ly × lz box."""
    zero = 0 * mm
    xz = part.XZ_plane
    xy = part.XY_plane
    bottom = _surface(
        part, xz, (zero, zero), (lx, zero), ly, '+Y', 'Bottom')
    top = _surface(
        part, xz, (zero, lz), (lx, lz), ly, '+Y', 'Top')
    front = _surface(
        part, xy, (zero, zero), (lx, zero), lz, '+Z', 'Front')
    back = _surface(
        part, xy, (zero, ly), (lx, ly), lz, '+Z', 'Back')
    left = _surface(
        part, xy, (zero, zero), (zero, ly), lz, '+Z', 'Left')
    right = _surface(
        part, xy, (lx, zero), (lx, ly), lz, '+Z', 'Right')
    return [bottom, top, front, back, left, right]


def _shifted_box_surfaces(part, ox, oy, oz, *, prefix,
                          lx=10 * mm, ly=10 * mm, lz=10 * mm):
    """Six open-line surface extrudes of a box at ``(ox, oy, oz)``."""
    xz = part.offset_plane(part.XZ_plane, oy)
    xy = part.offset_plane(part.XY_plane, oz)
    x1 = ox + lx
    y1 = oy + ly
    z1 = oz + lz
    bottom = _surface(
        part, xz, (ox, oz), (x1, oz), ly, '+Y', prefix + 'Bottom')
    top = _surface(
        part, xz, (ox, z1), (x1, z1), ly, '+Y', prefix + 'Top')
    front = _surface(
        part, xy, (ox, oy), (x1, oy), lz, '+Z', prefix + 'Front')
    back = _surface(
        part, xy, (ox, y1), (x1, y1), lz, '+Z', prefix + 'Back')
    left = _surface(
        part, xy, (ox, oy), (ox, y1), lz, '+Z', prefix + 'Left')
    right = _surface(
        part, xy, (x1, oy), (x1, y1), lz, '+Z', prefix + 'Right')
    return [bottom, top, front, back, left, right]


def _eval(part):
    return FeatureEvaluator(part, posed=False).evaluate()


def _solid(part):
    compound, shapes = _eval(part)
    from kenforma.export._step.surfaces import shape_has_solid
    for item in list(shapes or []) + [compound]:
        if item is not None and shape_has_solid(item):
            return item
    return None


def _volume(part) -> float:
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps

    solid = _solid(part)
    props = GProp_GProps()
    brepgprop.VolumeProperties(solid, props)
    return float(props.Mass())


def _is_valid(shape) -> bool:
    from OCC.Core.BRepCheck import BRepCheck_Analyzer
    return bool(BRepCheck_Analyzer(shape).IsValid())


def _bbox(part):
    from OCC.Core.Bnd import Bnd_Box
    from OCC.Core.BRepBndLib import brepbndlib

    box = Bnd_Box()
    brepbndlib.Add(_solid(part), box)
    return box.Get()


def _list_solids(shape):
    from OCC.Core.TopAbs import TopAbs_SOLID
    from OCC.Core.TopExp import TopExp_Explorer

    found = []
    walk = TopExp_Explorer(shape, TopAbs_SOLID)
    while walk.More():
        found.append(walk.Current())
        walk.Next()
    return found


def _shape_volume(shape) -> float:
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps

    props = GProp_GProps()
    brepgprop.VolumeProperties(shape, props)
    return float(props.Mass())


def _shape_bbox(shape):
    from OCC.Core.Bnd import Bnd_Box
    from OCC.Core.BRepBndLib import brepbndlib

    box = Bnd_Box()
    brepbndlib.Add(shape, box)
    return box.Get()


def _shape_n_faces(shape) -> int:
    from OCC.Core.TopAbs import TopAbs_FACE
    from OCC.Core.TopExp import TopExp_Explorer

    n = 0
    walk = TopExp_Explorer(shape, TopAbs_FACE)
    while walk.More():
        n += 1
        walk.Next()
    return n


def _shape_at_xmin(solids, xmin):
    for solid in solids:
        if abs(_shape_bbox(solid)[0] - xmin) <= 1e-3:
            return solid
    return None


def _feature_names(part):
    return [node.name for node in part.features]


def _face_ids(part):
    return [face.identifier for face in part.named_faces()]


def _disjoint_boxes(part):
    """Disjoint 20×20×10 pads: BoxA at the origin, BoxB at x=50."""

    @part.sketch(part.XY_plane, name='box_a_sk')
    def box_a_sk(sk):
        sk.polyline([
            (0 * mm, 0 * mm), (20 * mm, 0 * mm),
            (20 * mm, 20 * mm), (0 * mm, 20 * mm),
        ])
        return sk

    box_a = part.extrude(box_a_sk, depth=10 * mm, name='BoxA')

    @part.sketch(part.XY_plane, name='box_b_sk')
    def box_b_sk(sk):
        sk.polyline([
            (50 * mm, 0 * mm), (70 * mm, 0 * mm),
            (70 * mm, 20 * mm), (50 * mm, 20 * mm),
        ])
        return sk

    box_b = part.extrude(box_b_sk, depth=10 * mm, name='BoxB')
    part.union(box_a, box_b, name='Both')
    return part


def _n_bridge(part):
    """n-shape: two 10×10×10 legs joined by a bar at z=8..10."""

    @part.sketch(part.XZ_plane, name='n_sk')
    def n_sk(sk):
        sk.polyline([
            (0 * mm, 0 * mm), (10 * mm, 0 * mm),
            (10 * mm, 8 * mm), (20 * mm, 8 * mm),
            (20 * mm, 0 * mm), (30 * mm, 0 * mm),
            (30 * mm, 10 * mm), (0 * mm, 10 * mm),
        ])
        return sk

    part.extrude(n_sk, depth=10 * mm, direction='+Y', name='Bridge')
    return part


def _stepped_block(part):
    """L-block: step 10×10×5 at x=10..20, tower 10×10×10 at x=0..10."""

    @part.sketch(part.XY_plane, name='step_sk')
    def step_sk(sk):
        sk.polyline([
            (10 * mm, 0 * mm), (20 * mm, 0 * mm),
            (20 * mm, 10 * mm), (10 * mm, 10 * mm),
        ])
        return sk

    step = part.extrude(step_sk, depth=5 * mm, name='Step')

    @part.sketch(part.XY_plane, name='tower_sk')
    def tower_sk(sk):
        sk.polyline([
            (0 * mm, 0 * mm), (10 * mm, 0 * mm),
            (10 * mm, 10 * mm), (0 * mm, 10 * mm),
        ])
        return sk

    tower = part.extrude(tower_sk, depth=10 * mm, name='Tower')
    part.union(step, tower, name='Block')
    return part


class TestSurfaceExtrudeBuildsASurface:

    def test_an_open_line_is_not_a_solid(self):
        part = _part()
        _surface(
            part, part.XY_plane,
            (0 * mm, 0 * mm), (10 * mm, 0 * mm),
            10 * mm, '+Z', 'Wall')
        assert _solid(part) is None
        compound, shapes = _eval(part)
        assert compound is not None
        with pytest.raises(MeasureError) as exc:
            mass_properties(part)
        assert exc.value.code == MASS_PROPERTIES_SURFACE_BODY_CODE
        assert str(exc.value) == MASS_PROPERTIES_SURFACE_BODY

    def test_a_closed_sketch_is_still_a_surface(self):
        part = _part()

        @part.sketch(part.XY_plane, name='square')
        def square(sk):
            sk.polyline([
                (0 * mm, 0 * mm), (10 * mm, 0 * mm),
                (10 * mm, 10 * mm), (0 * mm, 10 * mm),
            ])
            return sk

        part.surface_extrude(square, depth=10 * mm, name='Tube')
        assert _solid(part) is None
        with pytest.raises(MeasureError) as exc:
            mass_properties(part)
        assert exc.value.code == MASS_PROPERTIES_SURFACE_BODY_CODE
        assert str(exc.value) == MASS_PROPERTIES_SURFACE_BODY


class TestKnitOfSixSurfacesIsABox:

    def test_volume_brepcheck_and_mass(self):
        part = _part()
        faces = _box_surfaces(part)
        part.knit(faces, solid=True, name='Box')
        solid = _solid(part)
        assert solid is not None
        assert _is_valid(solid)
        assert _volume(part) == pytest.approx(10.0 * 20.0 * 30.0, abs=1e-3)
        props = mass_properties(part)
        assert props.volume == pytest.approx(6000.0, abs=1e-3)

    def test_solid_true_on_five_faces_is_open(self):
        part = _part()
        faces = _box_surfaces(part)
        with pytest.raises(Exception) as exc:
            part.knit(faces[:5], solid=True, name='Open')
            _eval(part)
        assert str(exc.value) == KNIT_OPEN_SOLID.format(name='Open')

    def test_two_closed_shells_are_refused(self):
        part = _part()
        near = _box_surfaces(part)
        far = _shifted_box_surfaces(
            part, 40 * mm, 0 * mm, 0 * mm, prefix='Far')
        with pytest.raises(Exception) as exc:
            part.knit(near + far, solid=True, name='Two')
            _eval(part)
        assert str(exc.value) == KNIT_MANY_SHELLS.format(name='Two', n=2)

    def test_closed_shell_plus_loose_face_is_refused(self):
        part = _part()
        box = _box_surfaces(part)
        loose = _surface(
            part, part.XY_plane,
            (40 * mm, 0 * mm), (50 * mm, 0 * mm),
            10 * mm, '+Z', 'Loose')
        with pytest.raises(Exception) as exc:
            part.knit(box + [loose], solid=True, name='Stray')
            _eval(part)
        assert str(exc.value) == KNIT_STRAY_FACES.format(name='Stray')

    def test_closed_shell_plus_open_sheet_is_refused(self):
        part = _part()
        box = _box_surfaces(part)

        @part.sketch(part.XY_plane, name='sheet_sk')
        def sheet_sk(sk):
            sk.polyline([
                (40 * mm, 0 * mm), (50 * mm, 0 * mm),
                (50 * mm, 10 * mm), (40 * mm, 10 * mm),
            ])
            return sk

        sheet = part.surface_extrude(
            sheet_sk, depth=10 * mm, name='Sheet')
        with pytest.raises(Exception) as exc:
            part.knit(box + [sheet], solid=True, name='Sheeted')
            _eval(part)
        assert str(exc.value) == KNIT_STRAY_FACES.format(name='Sheeted')

    def test_a_gap_larger_than_tol_is_refused(self):
        part = _part()
        a = _surface(
            part, part.XY_plane,
            (0 * mm, 0 * mm), (10 * mm, 0 * mm),
            10 * mm, '+Z', 'A')
        b = _surface(
            part, part.XY_plane,
            (0 * mm, 0.1 * mm), (10 * mm, 0.1 * mm),
            10 * mm, '+Z', 'B')
        with pytest.raises(Exception) as exc:
            part.knit([a, b], solid=False, name='Gap')
            _eval(part)
        message = str(exc.value)
        assert message.startswith("'Gap': knit gap ")
        assert 'exceeds tolerance 0.000100 mm' in message


class TestReplaceFaceChangesVolume:

    def test_a_cutting_plane_shortens_the_box(self):
        part = _part()

        @part.sketch(part.XY_plane, name='outline')
        def outline(sk):
            sk.polyline([
                (0 * mm, 0 * mm), (10 * mm, 0 * mm),
                (10 * mm, 10 * mm), (0 * mm, 10 * mm),
            ])
            return sk

        part.extrude(outline, depth=10 * mm, name='Boss')
        assert _volume(part) == pytest.approx(1000.0, abs=1e-3)

        cutter = _surface(
            part, part.XZ_plane,
            (0 * mm, 8 * mm), (10 * mm, 8 * mm),
            10 * mm, '+Y', 'Cutter')
        part.replace_face('Boss.top', cutter, name='Trim')
        solid = _solid(part)
        assert solid is not None
        assert _is_valid(solid)
        assert _volume(part) == pytest.approx(800.0, abs=1e-2)
        props = mass_properties(part)
        assert props.volume == pytest.approx(800.0, abs=1e-2)

    def test_a_miss_is_refused(self):
        part = _part()

        @part.sketch(part.XY_plane, name='outline')
        def outline(sk):
            sk.polyline([
                (0 * mm, 0 * mm), (10 * mm, 0 * mm),
                (10 * mm, 10 * mm), (0 * mm, 10 * mm),
            ])
            return sk

        part.extrude(outline, depth=10 * mm, name='Boss')
        cutter = _surface(
            part, part.XZ_plane,
            (0 * mm, 20 * mm), (10 * mm, 20 * mm),
            10 * mm, '+Y', 'Away')
        with pytest.raises(Exception) as exc:
            part.replace_face('Boss.top', cutter, name='Miss')
            _eval(part)
        assert str(exc.value) == REPLACE_NO_INTERSECT.format(
            name='Miss', old='Boss.top', new='Away')

    def test_a_partial_surface_is_refused(self):
        part = _part()

        @part.sketch(part.XY_plane, name='outline')
        def outline(sk):
            sk.polyline([
                (0 * mm, 0 * mm), (10 * mm, 0 * mm),
                (10 * mm, 10 * mm), (0 * mm, 10 * mm),
            ])
            return sk

        part.extrude(outline, depth=10 * mm, name='Boss')
        cutter = _surface(
            part, part.XZ_plane,
            (0 * mm, 8 * mm), (3 * mm, 8 * mm),
            3 * mm, '+Y', 'Patch')
        with pytest.raises(Exception) as exc:
            part.replace_face('Boss.top', cutter, name='Partial')
            _eval(part)
        assert str(exc.value) == REPLACE_NO_SEPARATE.format(
            name='Partial', old='Boss.top', new='Patch')

    def test_a_tangent_surface_is_refused(self):
        part = _part()

        @part.sketch(part.XY_plane, name='outline')
        def outline(sk):
            sk.polyline([
                (0 * mm, 0 * mm), (10 * mm, 0 * mm),
                (10 * mm, 10 * mm), (0 * mm, 10 * mm),
            ])
            return sk

        part.extrude(outline, depth=10 * mm, name='Boss')
        cutter = _surface(
            part, part.XZ_plane,
            (0 * mm, 10 * mm), (10 * mm, 10 * mm),
            10 * mm, '+Y', 'Kiss')
        with pytest.raises(Exception) as exc:
            part.replace_face('Boss.top', cutter, name='Touch')
            _eval(part)
        assert str(exc.value) == REPLACE_NO_SEPARATE.format(
            name='Touch', old='Boss.top', new='Kiss')

    def test_a_corner_cut_away_from_the_old_face_is_refused(self):
        part = _part()

        @part.sketch(part.XY_plane, name='outline')
        def outline(sk):
            sk.polyline([
                (0 * mm, 0 * mm), (10 * mm, 0 * mm),
                (10 * mm, 10 * mm), (0 * mm, 10 * mm),
            ])
            return sk

        part.extrude(outline, depth=10 * mm, name='Boss')
        cutter = _surface(
            part, part.XZ_plane,
            (0 * mm, 2 * mm), (3 * mm, 2 * mm),
            3 * mm, '+Y', 'Chip')
        with pytest.raises(Exception) as exc:
            part.replace_face('Boss.top', cutter, name='Corner')
            _eval(part)
        assert str(exc.value) == REPLACE_NO_SEPARATE.format(
            name='Corner', old='Boss.top', new='Chip')

    def test_stepped_block_keeps_the_step_when_the_tower_is_trimmed(self):
        part = _stepped_block(_part())
        assert _volume(part) == pytest.approx(1500.0, abs=1e-2)
        cutter = _surface(
            part, part.XZ_plane,
            (0 * mm, 8 * mm), (10 * mm, 8 * mm),
            10 * mm, '+Y', 'Lower')
        part.replace_face('Tower.top', cutter, name='TowerTrim')
        solid = _solid(part)
        assert solid is not None
        assert _is_valid(solid)
        assert _volume(part) == pytest.approx(1300.0, abs=1e-2)
        xmin, ymin, zmin, xmax, ymax, zmax = _bbox(part)
        assert xmin == pytest.approx(0.0, abs=1e-3)
        assert xmax == pytest.approx(20.0, abs=1e-3)
        assert ymin == pytest.approx(0.0, abs=1e-3)
        assert ymax == pytest.approx(10.0, abs=1e-3)
        assert zmin == pytest.approx(0.0, abs=1e-3)
        assert zmax == pytest.approx(8.0, abs=1e-3)

    def test_stepped_block_z8_plane_does_not_keep_the_tower_chip(self):
        part = _stepped_block(_part())
        cutter = _surface(
            part, part.XZ_plane,
            (0 * mm, 8 * mm), (20 * mm, 8 * mm),
            10 * mm, '+Y', 'High')
        with pytest.raises(Exception) as exc:
            part.replace_face('Step.top', cutter, name='ChipKeep')
            _eval(part)
        assert str(exc.value) == REPLACE_NO_ADJACENT.format(
            name='ChipKeep', old='Step.top', new='High')

    def test_disjoint_box_b_survives_when_box_a_top_is_replaced(self):
        part = _disjoint_boxes(_part())
        before = _solid(part)
        box_b_before = _shape_at_xmin(_list_solids(before), 50.0)
        assert box_b_before is not None
        box_b_volume = _shape_volume(box_b_before)
        box_b_bbox = _shape_bbox(box_b_before)
        box_b_faces = _shape_n_faces(box_b_before)
        assert box_b_volume == pytest.approx(4000.0, abs=1e-2)
        cutter = _surface(
            part, part.XZ_plane,
            (0 * mm, 7 * mm), (20 * mm, 7 * mm),
            20 * mm, '+Y', 'Cutter')
        part.replace_face('BoxA.top', cutter, name='TrimA')
        solid = _solid(part)
        assert solid is not None
        assert _is_valid(solid)
        solids = _list_solids(solid)
        assert len(solids) == 2
        box_a = _shape_at_xmin(solids, 0.0)
        box_b = _shape_at_xmin(solids, 50.0)
        assert box_a is not None
        assert box_b is not None
        assert _shape_volume(box_a) == pytest.approx(2800.0, abs=1e-2)
        assert _shape_volume(box_b) == pytest.approx(box_b_volume, abs=1e-3)
        assert _shape_bbox(box_b) == pytest.approx(box_b_bbox, abs=1e-3)
        assert _shape_n_faces(box_b) == box_b_faces
        assert _volume(part) == pytest.approx(6800.0, abs=1e-2)
        xmin, ymin, zmin, xmax, ymax, zmax = _bbox(part)
        assert xmin == pytest.approx(0.0, abs=1e-3)
        assert xmax == pytest.approx(70.0, abs=1e-3)
        assert ymin == pytest.approx(0.0, abs=1e-3)
        assert ymax == pytest.approx(20.0, abs=1e-3)
        assert zmin == pytest.approx(0.0, abs=1e-3)
        assert zmax == pytest.approx(10.0, abs=1e-3)

    def test_two_kept_pieces_are_refused_and_leave_hash_and_names(self):
        part = _n_bridge(_part())
        cutter = _surface(
            part, part.XZ_plane,
            (0 * mm, 8 * mm), (30 * mm, 8 * mm),
            10 * mm, '+Y', 'Cutter')
        next_name = part._next_auto_name('ReplaceFace')
        part.replace_face('Bridge.side_6', cutter, name='Split')
        before_hash = part_geometry_hash(part)
        before_features = _feature_names(part)
        before_faces = _face_ids(part)
        with pytest.raises(Exception) as exc:
            _eval(part)
        assert str(exc.value) == REPLACE_MANY_KEEPERS.format(
            name='Split', old='Bridge.side_6', new='Cutter')
        assert part_geometry_hash(part) == before_hash
        assert _feature_names(part) == before_features
        assert _face_ids(part) == before_faces
        assert part._next_auto_name('ReplaceFace') == next_name
        assert 'Split' in before_features
        assert part.get_feature('Cutter') is not None

    def test_a_crossing_slanted_plane_is_refused(self):
        part = _part()

        @part.sketch(part.XY_plane, name='outline')
        def outline(sk):
            sk.polyline([
                (0 * mm, 0 * mm), (10 * mm, 0 * mm),
                (10 * mm, 10 * mm), (0 * mm, 10 * mm),
            ])
            return sk

        part.extrude(outline, depth=10 * mm, name='Boss')
        cutter = _surface(
            part, part.XZ_plane,
            (0 * mm, 8 * mm), (10 * mm, 12 * mm),
            10 * mm, '+Y', 'Slant')
        with pytest.raises(Exception) as exc:
            part.replace_face('Boss.top', cutter, name='Wavy')
            _eval(part)
        assert str(exc.value) == REPLACE_NO_SEPARATE.format(
            name='Wavy', old='Boss.top', new='Slant')

    def test_save_load_keeps_the_knit_solid(self):
        from kenforma.units import execute_kenforma_source

        source = """
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm

part = Part(
    name='box',
    units=UnitSystem('mm', 'degree'),
    material=Material.aluminum(),
)
zero = 0 * mm
lx, ly, lz = 10 * mm, 20 * mm, 30 * mm

@part.sketch(part.XZ_plane, name='bottom_sk')
def bottom_sk(sk):
    sk.polyline([(zero, zero), (lx, zero)], closed=False)
    return sk
part.surface_extrude(bottom_sk, depth=ly, direction='+Y', name='Bottom')

@part.sketch(part.XZ_plane, name='top_sk')
def top_sk(sk):
    sk.polyline([(zero, lz), (lx, lz)], closed=False)
    return sk
part.surface_extrude(top_sk, depth=ly, direction='+Y', name='Top')

@part.sketch(part.XY_plane, name='front_sk')
def front_sk(sk):
    sk.polyline([(zero, zero), (lx, zero)], closed=False)
    return sk
part.surface_extrude(front_sk, depth=lz, direction='+Z', name='Front')

@part.sketch(part.XY_plane, name='back_sk')
def back_sk(sk):
    sk.polyline([(zero, ly), (lx, ly)], closed=False)
    return sk
part.surface_extrude(back_sk, depth=lz, direction='+Z', name='Back')

@part.sketch(part.XY_plane, name='left_sk')
def left_sk(sk):
    sk.polyline([(zero, zero), (zero, ly)], closed=False)
    return sk
part.surface_extrude(left_sk, depth=lz, direction='+Z', name='Left')

@part.sketch(part.XY_plane, name='right_sk')
def right_sk(sk):
    sk.polyline([(lx, zero), (lx, ly)], closed=False)
    return sk
part.surface_extrude(right_sk, depth=lz, direction='+Z', name='Right')

part.knit(
    ['Bottom', 'Top', 'Front', 'Back', 'Left', 'Right'],
    solid=True, name='Box')
"""
        loaded = execute_kenforma_source(source)['part']
        solid = _solid(loaded)
        assert solid is not None
        assert _is_valid(solid)
        assert _volume(loaded) == pytest.approx(6000.0, abs=1e-3)

    def test_a_plain_solid_still_has_mass_properties(self):
        part = _part()

        @part.sketch(part.XY_plane, name='outline')
        def outline(sk):
            sk.polyline([
                (0 * mm, 0 * mm), (10 * mm, 0 * mm),
                (10 * mm, 10 * mm), (0 * mm, 10 * mm),
            ])
            return sk

        part.extrude(outline, depth=10 * mm, name='Boss')
        props = mass_properties(part)
        assert props.volume == pytest.approx(1000.0, abs=1e-3)
        assert _is_valid(_solid(part))
