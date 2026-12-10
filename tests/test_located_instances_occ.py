"""Located instances: six vanes at six angles, assembly STEP shares a proto.

``BRepBuilderAPI_Transform(..., copy=False)`` shares the seed TShape.
#2668: ``_face_geom_surface`` once applied the location twice (θ read
as 2θ); it now applies it once. This pin does not fix a new 2θ bug;
it kills a 2θ placement at the 60° station (six centres, six angles,
one TShape).

Marked ``occ``.
"""

from __future__ import annotations

import math
from pathlib import Path

import numpy as np
import pytest


pytestmark = pytest.mark.occ

pytest.importorskip('OCC.Core', reason='pythonocc-core required')


from kenforma.drawing.binding.occ_attrs import occ_face_attrs
from kenforma.export.step import FeatureEvaluator, export_step
from kenforma.export.step_assembly import _xcaf_document_with_assembly
from kenforma.geometry.located import locate_shape, shapes_share_tshape
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, degree, mm


_RADIUS_MM = 40.0
_COUNT = 6


def _seed_vane():
    """One elliptical vane on +X. No pattern — copies are located below."""
    part = Part(
        units=UnitSystem(length=mm, angle=degree),
        name='vane',
        material=Material.aluminum(),
    )

    @part.sketch(part.XY_plane, name='sk')
    def sk(sk):
        centre = sk.point(_RADIUS_MM * mm, 0 * mm, name='C')
        sk.ellipse(centre, 6 * mm, 2 * mm, name='E')
        return sk

    part.extrude(sk, depth=8 * mm, name='Vane')
    compound, _solids = FeatureEvaluator(part).evaluate()
    return part, compound


def _ellipse_laterals(shape):
    from OCC.Core.TopAbs import TopAbs_FACE
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopoDS import topods

    laterals = []
    faces = []
    explorer = TopExp_Explorer(shape, TopAbs_FACE)
    while explorer.More():
        face = topods.Face(explorer.Current())
        attrs = occ_face_attrs(face)
        if attrs.get('kind') == 'extruded_ellipse':
            laterals.append(attrs)
            faces.append(face)
        explorer.Next()
    return laterals, faces


def _located_vane_ring():
    from OCC.Core.BRep import BRep_Builder
    from OCC.Core.TopoDS import TopoDS_Compound
    from OCC.Core.gp import gp_Ax1, gp_Dir, gp_Pnt, gp_Trsf

    _part, seed = _seed_vane()
    builder = BRep_Builder()
    whole = TopoDS_Compound()
    builder.MakeCompound(whole)
    copies = []
    for i in range(_COUNT):
        trsf = gp_Trsf()
        trsf.SetRotation(
            gp_Ax1(gp_Pnt(0.0, 0.0, 0.0), gp_Dir(0.0, 0.0, 1.0)),
            i * (2.0 * math.pi / _COUNT),
        )
        placed = locate_shape(seed, trsf, copy=False)
        copies.append(placed)
        builder.Add(whole, placed)
    return seed, whole, copies


class TestSixLocatedVanesReportSixAngles:
    def test_each_located_vane_is_read_at_theta_not_twice_theta(self):
        _seed, whole, copies = _located_vane_ring()
        laterals, faces = _ellipse_laterals(whole)
        assert len(laterals) == _COUNT

        angles = []
        for i in range(_COUNT):
            theta = i * (2.0 * math.pi / _COUNT)
            expected_x = _RADIUS_MM * math.cos(theta)
            expected_y = _RADIUS_MM * math.sin(theta)
            hits = [
                attrs for attrs in laterals
                if math.hypot(
                    attrs['center'][0] - expected_x,
                    attrs['center'][1] - expected_y,
                ) < 1e-6
            ]
            assert len(hits) == 1, (
                expected_x, expected_y,
                [a['center'] for a in laterals],
            )
            attrs = hits[0]
            angles.append(math.atan2(attrs['center'][1], attrs['center'][0]))
            major = attrs['major_dir']
            assert attrs['center'][0] == pytest.approx(expected_x, abs=1e-9)
            assert attrs['center'][1] == pytest.approx(expected_y, abs=1e-9)
            assert major[0] == pytest.approx(math.cos(theta), abs=1e-9)
            assert major[1] == pytest.approx(math.sin(theta), abs=1e-9)

        unique = {round((a + 2.0 * math.pi) % (2.0 * math.pi), 6) for a in angles}
        assert len(unique) == _COUNT
        # #2668: a 2θ placement of a 60° ring is {0, 120°, 240°}.
        # θ % π is the wrong detector: opposite vanes at θ and θ+π
        # share that residue even when all six stations are present.
        two_theta = {
            0.0,
            round(2.0 * math.pi / 3.0, 6),
            round(4.0 * math.pi / 3.0, 6),
        }
        assert unique != two_theta, (
            'six vanes collapsed to three paired angles (2θ)'
        )

        assert shapes_share_tshape(copies[0], copies[1]) is True
        tshapes = {int(face.TShape().this) for face in faces}
        assert len(tshapes) == 1


def _second_read_uncached_count(key_fn):
    """Uncached calls on a second read of two placements of one TShape."""
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeFace
    from OCC.Core.Geom import Geom_CylindricalSurface
    from OCC.Core.gp import gp_Ax3, gp_Dir, gp_Pnt, gp_Trsf, gp_Vec
    from OCC.Core.TopLoc import TopLoc_Location

    from kenforma.drawing.binding import occ_attrs
    from kenforma.drawing.binding.occ_attrs import occ_face_attrs

    origin = gp_Ax3(gp_Pnt(0.0, 0.0, 0.0), gp_Dir(0.0, 0.0, 1.0))
    home = BRepBuilderAPI_MakeFace(
        Geom_CylindricalSurface(origin, 5.0),
        0.0, 2.0 * math.pi, 0.0, 10.0, 1.0e-7,
    ).Face()
    shift = gp_Trsf()
    shift.SetTranslation(gp_Vec(10.0, 0.0, 0.0))
    moved = home.Moved(TopLoc_Location(shift))

    occ_attrs._OCC_FACE_ATTRS_CACHE.clear()
    real_key = occ_attrs._occ_face_attrs_cache_key
    occ_attrs._occ_face_attrs_cache_key = key_fn
    try:
        occ_face_attrs(home)
        occ_face_attrs(moved)
        calls = {'n': 0}
        real = occ_attrs._occ_face_attrs_uncached

        def _count(face):
            calls['n'] += 1
            return real(face)

        occ_attrs._occ_face_attrs_uncached = _count
        try:
            occ_face_attrs(home)
            occ_face_attrs(moved)
        finally:
            occ_attrs._occ_face_attrs_uncached = real
        return calls['n']
    finally:
        occ_attrs._occ_face_attrs_cache_key = real_key
        occ_attrs._OCC_FACE_ATTRS_CACHE.clear()


class TestLocationInCacheKey:
    def test_dropping_location_from_the_cache_key_misses_the_second_placement(self):
        """S1: a key without the location fingerprint fails the two-placement hit.

        Two locations of one TShape then share an entry. The later
        write overwrites the first; a second read of the first
        placement misses (IsSame) and recomputes. The production
        fingerprint keeps each placement.
        """
        from kenforma.drawing.binding import occ_attrs

        def _without_location(occ_face, surf, loc):
            try:
                return (
                    int(occ_face.TShape().this),
                    int(occ_face.Orientation()),
                    int(surf.this),
                )
            except Exception:
                return None

        assert _second_read_uncached_count(
            occ_attrs._occ_face_attrs_cache_key) == 0
        assert _second_read_uncached_count(_without_location) != 0


def _box_part(name='box'):
    part = Part(
        units=UnitSystem(length=mm, angle=degree),
        name=name,
        material=Material.aluminum(),
    )
    zero = 0.0 * mm
    side = 10.0 * mm

    @part.sketch(part.XY_plane, name='sk')
    def sk(sk):
        sk.polyline(
            [(zero, zero), (side, zero), (side, side), (zero, side)],
            name='outline',
        )
        return sk

    part.extrude(sk, depth=side, name='Box')
    return part


def _two_instance_assembly():
    from kenforma.assembly import Assembly, PartInstance

    part = _box_part()
    assembly = Assembly(
        name='pair', units=UnitSystem(length=mm, angle=degree))
    first = PartInstance('a', Path('a.kenforma'), part, assembly._units)
    second = PartInstance('b', Path('b.kenforma'), part, assembly._units)
    second.transform = np.array(second.transform, copy=True)
    second.transform[0, 3] = 0.030
    assembly._instances.extend((first, second))
    return assembly


class TestAssemblyStepUsesLocatedPrototypes:
    def test_two_instances_share_one_prototype(self):
        assembly = _two_instance_assembly()
        _doc, meta = _xcaf_document_with_assembly(assembly)
        assert meta['n_protos'] == 1
        assert meta['n_instances'] == 2
        assert meta['n_shapes'] == 2

    def test_export_step_writes_an_assembly(self, tmp_path):
        assembly = _two_instance_assembly()
        path = tmp_path / 'pair.step'
        written = export_step(assembly, path)
        assert written.success, written.errors
        assert written.n_shapes == 2
        text = path.read_text(encoding='utf-8', errors='replace')
        assert 'NEXT_ASSEMBLY_USAGE_OCCURRENCE' in text
        assert text.count('NEXT_ASSEMBLY_USAGE_OCCURRENCE') == 2
        assert text.count('MANIFOLD_SOLID_BREP') == 1


def _three_instance_assembly():
    from kenforma.assembly import Assembly, PartInstance

    part = _box_part()
    assembly = Assembly(
        name='row', units=UnitSystem(length=mm, angle=degree))
    for name, dx in (('a', 0.0), ('b', 0.020), ('c', 0.040)):
        inst = PartInstance(name, Path(f'{name}.kenforma'), part, assembly._units)
        inst.transform = np.array(inst.transform, copy=True)
        inst.transform[0, 3] = dx
        assembly._instances.append(inst)
    return assembly


def _polyline_length(points):
    total = 0.0
    for i in range(1, len(points)):
        total += math.hypot(
            float(points[i][0]) - float(points[i - 1][0]),
            float(points[i][1]) - float(points[i - 1][1]),
        )
    return total


def _hlr_edge_totals(data):
    visible = data.all_visible()
    hidden = data.all_hidden()
    return (
        len(visible),
        len(hidden),
        sum(_polyline_length(pl) for pl in visible),
        sum(_polyline_length(pl) for pl in hidden),
    )


def _bound_face_ids(data):
    return {
        face.identifier
        for face in data.face_to_polylines
        if face is not None
    }


class TestAssemblyHlrLocatedMatchesDeepCopy:
    def test_located_and_copied_instances_match_edges_and_bindings(
            self, monkeypatch):
        """C1: copy=False HLR matches a copy=True twin.

        Edge counts, summed lengths, and per-instance face bindings
        must agree. ``project_assembly`` imports ``locate`` at call
        time, so patching the module forces the deep-copy path.
        """
        from kenforma.drawing.view.assembly import project_assembly
        from kenforma.geometry import located as located_mod

        assembly = _three_instance_assembly()
        look = (0.0, 1.0, 0.0)
        located = project_assembly(assembly, look)

        real = located_mod.locate

        def _copied(shape, trsf, *, copy=False):
            return real(shape, trsf, copy=True)

        monkeypatch.setattr(located_mod, 'locate', _copied)
        copied = project_assembly(assembly, look)

        n_vis_l, n_hid_l, len_vis_l, len_hid_l = _hlr_edge_totals(located)
        n_vis_c, n_hid_c, len_vis_c, len_hid_c = _hlr_edge_totals(copied)
        assert (n_vis_l, n_hid_l) == (n_vis_c, n_hid_c)
        assert n_vis_l + n_hid_l > 0
        assert len_vis_l == pytest.approx(len_vis_c, abs=1e-6)
        assert len_hid_l == pytest.approx(len_hid_c, abs=1e-6)

        located_ids = _bound_face_ids(located)
        copied_ids = _bound_face_ids(copied)
        located_inst = {ident.split(':', 1)[0] for ident in located_ids}
        copied_inst = {ident.split(':', 1)[0] for ident in copied_ids}
        assert located_inst == copied_inst == {'a', 'b', 'c'}
        for inst in ('a', 'b', 'c'):
            loc_faces = {
                ident.split(':', 1)[1]
                for ident in located_ids if ident.startswith(f'{inst}:')
            }
            cop_faces = {
                ident.split(':', 1)[1]
                for ident in copied_ids if ident.startswith(f'{inst}:')
            }
            assert {'Box.top', 'Box.bottom'} <= loc_faces
            assert {'Box.top', 'Box.bottom'} <= cop_faces
            assert any(name.startswith('Box.side_') for name in loc_faces)
            assert any(name.startswith('Box.side_') for name in cop_faces)
            assert len(loc_faces) == len(cop_faces)


class TestMirrorInstanceMapsFaces:
    def test_a_negative_det_instance_maps_every_seed_face(self):
        """N1: a mirror (det < 0) still maps counterpart faces.

        Opposite isometries make ``BRepBuilderAPI_Transform`` deep-copy
        even at ``copy=False``. The seed TShape is not shared; every
        local face still has a moved counterpart.
        """
        from OCC.Core.TopAbs import TopAbs_FACE
        from OCC.Core.TopExp import TopExp_Explorer
        from OCC.Core.TopoDS import topods
        from OCC.Core.gp import gp_Trsf

        from kenforma.geometry.located import (
            counterpart_face, locate, shapes_share_tshape,
        )

        _part, seed = _seed_vane()
        trsf = gp_Trsf()
        trsf.SetValues(
            -1.0, 0.0, 0.0, 20.0,
            0.0, 1.0, 0.0, 0.0,
            0.0, 0.0, 1.0, 0.0,
        )
        assert trsf.VectorialPart().Determinant() < 0.0
        xform = locate(seed, trsf, copy=False)
        assert shapes_share_tshape(seed, xform.shape) is not True

        explorer = TopExp_Explorer(seed, TopAbs_FACE)
        mapped = 0
        while explorer.More():
            face = topods.Face(explorer.Current())
            assert counterpart_face(xform, face) is not None
            mapped += 1
            explorer.Next()
        assert mapped >= 3
