"""OCC linked curves on a stepped body: a join (boss) extrude source.

A boss extrude fuses into the pad under it, so its body is the fused
solid. Its outline seen side-on has a T-junction where the boss wall
lands on the pad's top edge; HLR returns that top edge whole.
"""

from __future__ import annotations

import pytest

pytestmark = pytest.mark.occ

pytest.importorskip('OCC.Core', reason='pythonocc-core required for linked curves')

from kenforma.part import Material, Part
from kenforma.sketch import SketchLine
from kenforma.sketch import _linked as linked
from kenforma.sketch._linked import linked_entities
from kenforma.units import UnitSystem, degree, mm


def _stepped_part():
    part = Part(name='stepped', units=UnitSystem(length=mm, angle=degree),
                material=Material.aluminum())
    z = 0.0 * mm

    @part.sketch(part.XY_plane, name='pad_profile')
    def pad_profile(sk):
        sk.polyline([(z, z), (40.0 * mm, z), (40.0 * mm, 40.0 * mm),
                     (z, 40.0 * mm)], name='pad')
        return sk

    part.extrude(pad_profile, depth=8.0 * mm, name='Pad')

    @part.sketch(part.plane_from_face('Pad.top'), name='boss_profile')
    def boss_profile(sk):
        sk.polyline([(z, z), (20.0 * mm, z), (20.0 * mm, 20.0 * mm),
                     (z, 20.0 * mm)], name='boss')
        return sk

    part.extrude(boss_profile, depth=10.0 * mm, name='Boss')
    return part


def _found(part, kind, ident):
    @part.sketch(part.XZ_plane, name='outline')
    def outline(sk):
        getattr(sk, kind)(ident)
        return sk

    found = linked_entities(outline())
    found.sort(key=lambda item: int(getattr(item, 'link_index', 0) or 0))
    return found


def _corners(found):
    keys = set()
    for entity in found:
        for x, y in linked._points_si(entity):
            keys.add((round(x * 1000.0, 6) + 0.0, round(y * 1000.0, 6) + 0.0))
    return keys


def _length_mm(found):
    return sum(entity.length for entity in found) * 1000.0


#: Side-on (XZ) outline of the stepped body, in mm: pad 40 x 8 plus
#: the boss wall rising 10 from the pad top at x=20.
STEPPED_CORNERS = {(0.0, 0.0), (40.0, 0.0), (40.0, 18.0), (20.0, 18.0),
                   (20.0, 8.0), (0.0, 8.0)}
SECTION_CORNERS = {(0.0, 0.0), (40.0, 0.0), (40.0, 8.0), (0.0, 8.0)}


def _box(x0, y0, z0, x1, y1, z1):
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox
    from OCC.Core.gp import gp_Pnt
    return BRepPrimAPI_MakeBox(gp_Pnt(x0, y0, z0), gp_Pnt(x1, y1, z1)).Shape()


def _cut(base, tool):
    from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Cut
    return BRepAlgoAPI_Cut(base, tool).Shape()


class TestJoinedBossSourceOcc:
    @pytest.mark.parametrize('ident', ['Pad', 'Boss'])
    def test_silhouette_of_the_stepped_body_closes(self, ident):
        found = _found(_stepped_part(), 'silhouette', ident)
        assert len(found) == 6
        assert all(isinstance(entity, SketchLine) for entity in found)
        assert _corners(found) == STEPPED_CORNERS
        assert _length_mm(found) == pytest.approx(116.0, abs=1e-6)

    def test_boss_intersection_resolves_to_the_fused_body(self):
        found = _found(_stepped_part(), 'intersection_curve', 'Boss')
        assert len(found) == 4
        assert _corners(found) == SECTION_CORNERS
        assert _length_mm(found) == pytest.approx(96.0, abs=1e-6)


class TestSeedIsOtherBodyOcc:
    # mm boxes; the guard only compares shapes, so units do not matter.
    def test_joined_seed_whose_material_is_all_in_the_solid_is_its_body(self):
        seed = _box(20, 20, 8, 40, 40, 18)
        fused = _box(0, 0, 0, 40, 40, 18)
        assert linked._seed_is_other_body(seed, fused, [fused]) is False

    def test_cut_away_seed_inside_a_neighbour_box_is_another_body(self):
        seed = _box(0, 0, 0, 20, 10, 5)
        left = _cut(_box(0, 0, 0, 40, 10, 10), seed)
        assert linked._seed_is_other_body(seed, left, [left]) is True

    def test_seed_held_by_two_solids_is_another_body(self):
        # merge=False union keeps an overlap: the seed's own solid and
        # the bigger neighbour both hold all of its material.
        seed = _box(0, 0, 0, 20, 10, 5)
        own = _box(0, 0, 0, 20, 10, 5)
        bigger = _box(0, 0, 0, 40, 10, 5)
        assert linked._seed_is_other_body(seed, bigger, [own, bigger]) is True


def _segment(a, b):
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeEdge
    from OCC.Core.gp import gp_Pnt
    return BRepBuilderAPI_MakeEdge(gp_Pnt(*a, 0.0), gp_Pnt(*b, 0.0)).Edge()


def _spans(edges):
    from OCC.Core.BRepAdaptor import BRepAdaptor_Curve
    out = []
    for edge in edges:
        adapt = BRepAdaptor_Curve(edge)
        p0 = adapt.Value(adapt.FirstParameter())
        p1 = adapt.Value(adapt.LastParameter())
        out.append(tuple(sorted(((round(p0.X(), 6), round(p0.Y(), 6)),
                                 (round(p1.X(), 6), round(p1.Y(), 6))))))
    return sorted(out)


class TestSplitAtTJunctions:
    def test_line_is_split_where_a_wall_lands_on_it(self):
        top = _segment((0.0, 8.0), (40.0, 8.0))
        wall = _segment((20.0, 8.0), (20.0, 18.0))
        assert _spans(linked._split_at_t_junctions([top, wall])) == [
            ((0.0, 8.0), (20.0, 8.0)),
            ((20.0, 8.0), (20.0, 18.0)),
            ((20.0, 8.0), (40.0, 8.0)),
        ]

    def test_an_end_off_the_line_does_not_split_it(self):
        # (20, 18) projects inside the bottom edge but is 18 mm off it.
        bottom = _segment((0.0, 0.0), (40.0, 0.0))
        free = _segment((20.0, 18.0), (30.0, 18.0))
        assert _spans(linked._split_at_t_junctions([bottom, free])) == [
            ((0.0, 0.0), (40.0, 0.0)),
            ((20.0, 18.0), (30.0, 18.0)),
        ]
