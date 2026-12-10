"""sk.face_curves trims each isoline to the face (boundary and holes)."""

from __future__ import annotations

import math

import pytest

pytestmark = pytest.mark.occ

pytest.importorskip('OCC.Core', reason='pythonocc-core required for face curves')

from kenforma.part import Material, Part
from kenforma.sketch import SketchCircle, SketchLine
from kenforma.sketch._linked import (
    NO_FACE_CURVES,
    POINT_MATCH_M,
    SKETCH_LINKED_FORMAT,
    LinkedError,
    _common_edge_pieces,
    _edge_length_m,
    _iso_edges,
    _iso_to_edge,
    _points_si,
    _trim_to_face,
    _try_occ_faces,
    linked_entities,
    rebuild_linked_curves,
    sketch_from_dict,
)
from kenforma.units import UnitSystem, degree, mm


def _part(name):
    return Part(name=name, units=UnitSystem(length=mm, angle=degree),
                material=Material.aluminum())


def _pad(name, draw):
    part = _part(name)

    @part.sketch(part.XY_plane, name='pad')
    def pad(sk):
        draw(sk)
        return sk

    part.extrude(pad, depth=5.0 * mm, name='Pad')
    return part


def _rect(sk):
    sk.polyline([(0.0 * mm, 0.0 * mm), (20.0 * mm, 0.0 * mm),
                 (20.0 * mm, 10.0 * mm), (0.0 * mm, 10.0 * mm)])


def _holed(sk):
    _rect(sk)
    centre = sk.point(10.0 * mm, 5.0 * mm, name='O')
    sk.circle(centre, radius=3.0 * mm, name='hole')


def _triangle(sk):
    sk.polyline([(0.0 * mm, 0.0 * mm), (20.0 * mm, 0.0 * mm),
                 (0.0 * mm, 10.0 * mm)])


def _three_holes(sk):
    sk.polyline([(0.0 * mm, 0.0 * mm), (40.0 * mm, 0.0 * mm),
                 (40.0 * mm, 10.0 * mm), (0.0 * mm, 10.0 * mm)])
    for index, x in enumerate((7.0, 19.0, 31.0)):
        centre = sk.point(x * mm, 5.0 * mm, name='O%d' % index)
        sk.circle(centre, radius=3.0 * mm, name='hole%d' % index)


def _l_shape(sk):
    sk.polyline([
        (0.0 * mm, 0.0 * mm), (20.0 * mm, 0.0 * mm),
        (20.0 * mm, 5.0 * mm), (10.0 * mm, 5.0 * mm),
        (10.0 * mm, 10.0 * mm), (0.0 * mm, 10.0 * mm),
    ])


def _hole_tangent_to_v(sk):
    _rect(sk)
    centre = sk.point(10.0 * mm, 3.0 * mm, name='T')
    sk.circle(centre, radius=2.0 * mm, name='hole')


def _hole_tangent_to_u(sk):
    _rect(sk)
    centre = sk.point(13.0 * mm, 5.0 * mm, name='T')
    sk.circle(centre, radius=3.0 * mm, name='hole')


def _cylinder_y_cross():
    part = _part('cyl_cross')

    @part.sketch(part.XY_plane, name='disc')
    def disc(sk):
        origin = sk.point(0.0 * mm, 0.0 * mm, name='O')
        sk.circle(origin, radius=10.0 * mm, name='rim')
        return sk

    part.extrude(disc, depth=20.0 * mm, name='Body')

    @part.sketch(part.XZ_plane, name='cross')
    def cross(sk):
        centre = sk.point(0.0 * mm, 10.0 * mm, name='C')
        sk.circle(centre, radius=3.0 * mm, name='pin')
        return sk

    part.cut_extrude(cross, depth=40.0 * mm, symmetric=True, name='Cross')
    return part


def _sphere_part(radius_mm=10.0):
    part = _part('sphere')
    radius = radius_mm * mm

    @part.sketch(part.XZ_plane, name='meridian')
    def meridian(sk):
        center = sk.point(0.0 * mm, 0.0 * mm, name='C')
        sk.arc(center, radius, -90 * degree, 180 * degree, name='hemi')
        top = sk.point(0.0 * mm, radius, name='N')
        bot = sk.point(0.0 * mm, -radius, name='S')
        sk.line(top, bot, name='axis')
        return sk

    part.revolve(meridian, axis='z', angle=360 * degree, name='Ball')
    return part


def _face_curves(part, face, u, v):
    @part.sketch(part.XY_plane, name='grid')
    def grid(sk):
        sk.face_curves(face, u=u, v=v)
        return sk

    found = linked_entities(grid())
    found.sort(key=lambda item: int(getattr(item, 'link_index', 0) or 0))
    return found


def _lengths_mm(found):
    return sorted(round(entity.length * 1000.0, 4) for entity in found)


def _start_mm(entity):
    x, y = _points_si(entity)[0]
    return (round(x * 1000.0, 4), round(y * 1000.0, 4))


def _is_horizontal(entity):
    (x0, y0), (x1, y1) = _points_si(entity)[:2]
    return abs(y0 - y1) < 1e-9


def _is_vertical(entity):
    (x0, y0), (x1, y1) = _points_si(entity)[:2]
    return abs(x0 - x1) < 1e-9


class TestFaceCurvesTrim:
    def test_rectangle_top_keeps_full_isolines(self):
        found = _face_curves(_pad('rect', _rect), 'Pad.top', u=2, v=3)
        assert all(isinstance(entity, SketchLine) for entity in found)
        assert _lengths_mm(found) == pytest.approx(
            [10.0, 10.0, 10.0, 20.0, 20.0], abs=1e-4)

    def test_isolines_stop_at_a_hole(self):
        found = _face_curves(_pad('holed', _holed), 'Pad.top', u=1, v=1)
        assert all(isinstance(entity, SketchLine) for entity in found)
        assert _lengths_mm(found) == pytest.approx([2.0, 2.0, 7.0, 7.0], abs=1e-4)
        assert [_start_mm(entity) for entity in found] == [
            (10.0, 0.0), (10.0, 8.0), (0.0, 5.0), (13.0, 5.0)]
        for entity in found:
            (x0, y0), (x1, y1) = _points_si(entity)[:2]
            mid = ((x0 + x1) / 2.0, (y0 + y1) / 2.0)
            assert math.hypot(mid[0] - 0.010, mid[1] - 0.005) > 0.003

    def test_piece_order_follows_isoline_parameter(self):
        found = _face_curves(_pad('holes3', _three_holes), 'Pad.top', u=1, v=1)
        horiz = [entity for entity in found if _is_horizontal(entity)]
        assert [_start_mm(entity)[0] for entity in horiz] == [
            0.0, 10.0, 22.0, 34.0]

    def test_tangent_hole_does_not_split_the_isoline(self):
        found = _face_curves(
            _pad('tan_v', _hole_tangent_to_v), 'Pad.top', u=1, v=1)
        horiz = [entity for entity in found if _is_horizontal(entity)]
        assert len(horiz) == 1
        assert horiz[0].length * 1000.0 == pytest.approx(20.0, abs=1e-4)
        found = _face_curves(
            _pad('tan_u', _hole_tangent_to_u), 'Pad.top', u=1, v=1)
        vert = [entity for entity in found if _is_vertical(entity)]
        assert len(vert) == 1
        assert vert[0].length * 1000.0 == pytest.approx(10.0, abs=1e-4)

    def test_l_shape_drops_on_boundary_segments(self):
        found = _face_curves(_pad('ell', _l_shape), 'Pad.top', u=1, v=1)
        assert all(isinstance(entity, SketchLine) for entity in found)
        assert len(found) == 2
        assert _lengths_mm(found) == pytest.approx([5.0, 10.0], abs=1e-4)
        assert [_start_mm(entity) for entity in found] == [
            (10.0, 0.0), (0.0, 5.0)]
        for entity in found:
            (x0, y0), (x1, y1) = _points_si(entity)[:2]
            mid = ((x0 + x1) / 2.0, (y0 + y1) / 2.0)
            on_notch_v = abs(mid[0] - 0.010) < 1e-9 and mid[1] > 0.005
            on_notch_h = abs(mid[1] - 0.005) < 1e-9 and mid[0] > 0.010
            assert not on_notch_v and not on_notch_h

    def test_sphere_pole_isos_drop_zero_length_pieces(self, monkeypatch):
        from OCC.Core.BRep import BRep_Tool
        from OCC.Core.BRepAdaptor import BRepAdaptor_Surface
        from kenforma.sketch import _linked as linked

        # Poles also classify ON; pin the length drop on its own.
        monkeypatch.setattr(linked, '_piece_midpoint_on_boundary',
                            lambda *args, **kwargs: False)
        part = _sphere_part()
        wall = next(
            face for face in part.named_faces()
            if 'lateral' in face.identifier)
        occ_face = _try_occ_faces(part, wall.identifier)[0]
        bounds = BRepAdaptor_Surface(occ_face, True)
        surf = BRep_Tool.Surface(occ_face)
        u0, u1 = bounds.FirstUParameter(), bounds.LastUParameter()
        v0, v1 = bounds.FirstVParameter(), bounds.LastVParameter()
        lengths = []
        for v_param in (v0, v1):
            edge = _iso_to_edge(surf.VIso(v_param), u0, u1)
            assert edge is not None
            assert _edge_length_m(edge) <= POINT_MATCH_M
            for piece in _trim_to_face(edge, occ_face, wall.identifier):
                lengths.append(_edge_length_m(piece))
        assert lengths == []

    # #4315 K4: both refusal arms, errors reported and not done.
    @pytest.mark.parametrize('done,errors', [(True, True), (False, False)],
                             ids=['has-errors', 'not-done'])
    def test_failed_common_raises_existing_empty_refusal(
            self, monkeypatch, done, errors):
        from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Common as _RealCommon

        calls = []

        def _factory(*args, **kwargs):
            if not calls:
                calls.append(True)

                class _Fail:
                    def IsDone(self):
                        return done

                    def HasErrors(self):
                        return errors

                    def Shape(self):
                        raise AssertionError('untrimmed Common Shape used')

                return _Fail()
            return _RealCommon(*args, **kwargs)

        monkeypatch.setattr(
            'OCC.Core.BRepAlgoAPI.BRepAlgoAPI_Common', _factory)
        part = _pad('fail', _rect)
        with pytest.raises(LinkedError) as caught:
            _face_curves(part, 'Pad.top', u=1, v=1)
        assert caught.value.code == 'empty'
        assert str(caught.value) == NO_FACE_CURVES.format(ident='Pad.top')

    def test_isolines_stop_at_a_slanted_boundary(self):
        found = _face_curves(_pad('tri', _triangle), 'Pad.top', u=1, v=1)
        assert all(isinstance(entity, SketchLine) for entity in found)
        assert _lengths_mm(found) == pytest.approx([5.0, 10.0], abs=1e-4)
        for entity in found:
            for x, y in _points_si(entity):
                assert x / 0.020 + y / 0.010 <= 1.0 + 1e-6

    def test_notch_step_at_the_tolerance_keeps_the_interior_isoline(self):
        # #4315 K5: a 1e-6 mm step hands back the unsplit y=5 isoline;
        # its midpoint (10, 5) is ON the step corner, but its quarter
        # point (5, 5) is IN, so the line stays.
        y = 5.0 + 1.0e-6

        def notch(sk):
            sk.polyline([(x * mm, yy * mm) for x, yy in (
                (0.0, 0.0), (20.0, 0.0), (20.0, y), (10.0, y),
                (10.0, 10.0), (0.0, 10.0))])

        across = _face_curves(_pad('notch_u', notch), 'Pad.top', u=1, v=0)
        assert _lengths_mm(across) == pytest.approx([20.0], abs=1e-4)
        both = _face_curves(_pad('notch_uv', notch), 'Pad.top', u=1, v=1)
        assert _lengths_mm(both) == pytest.approx([5.0, 20.0], abs=1e-4)

    def test_cylinder_side_still_gives_one_ring(self):
        part = _part('cyl')

        @part.sketch(part.XY_plane, name='disc')
        def disc(sk):
            origin = sk.point(0.0 * mm, 0.0 * mm, name='O')
            sk.circle(origin, radius=10.0 * mm, name='rim')
            return sk

        part.extrude(disc, depth=20.0 * mm, name='Body')
        found = _face_curves(part, 'Body.lateral', u=2, v=2)
        assert len(found) == 1
        assert isinstance(found[0], SketchCircle)

    def test_seam_crossing_pieces_keep_the_common_arcs(self):
        from OCC.Core.BRep import BRep_Tool
        from OCC.Core.BRepAdaptor import BRepAdaptor_Curve, BRepAdaptor_Surface
        from OCC.Core.BRepClass import BRepClass_FaceClassifier
        from OCC.Core.TopAbs import TopAbs_IN, TopAbs_ON

        part = _cylinder_y_cross()
        occ_face = _try_occ_faces(part, 'Body.lateral')[0]
        found = _iso_edges(occ_face, 1, 1, 'Body.lateral')
        bounds = BRepAdaptor_Surface(occ_face, True)
        surf = BRep_Tool.Surface(occ_face)
        u0, u1 = bounds.FirstUParameter(), bounds.LastUParameter()
        v0, v1 = bounds.FirstVParameter(), bounds.LastVParameter()
        common_mm = []
        for edge in (
            _iso_to_edge(surf.UIso(u0 + 0.5 * (u1 - u0)), v0, v1),
            _iso_to_edge(surf.VIso(v0 + 0.5 * (v1 - v0)), u0, u1),
        ):
            common_mm.extend(
                _edge_length_m(piece) * 1000.0
                for piece in _common_edge_pieces(
                    edge, occ_face, 'Body.lateral'))
        assert len(found) == 4
        assert sorted(_edge_length_m(edge) * 1000.0 for edge in found) == (
            pytest.approx(sorted(common_mm), abs=1e-6))
        for edge in found:
            adapt = BRepAdaptor_Curve(edge)
            first, last = adapt.FirstParameter(), adapt.LastParameter()
            for frac in (0.25, 0.5, 0.75):
                point = adapt.Value(first + frac * (last - first))
                classifier = BRepClass_FaceClassifier()
                classifier.Perform(occ_face, point, 1.0e-7)
                assert classifier.State() in (TopAbs_IN, TopAbs_ON)


# A sketch saved before the trim (main 9990fe3e): u=1 v=1 on the 20x10 mm
# Pad.top gives one untrimmed vertical and one untrimmed horizontal line.
_PRE_TRIM_LINES = (
    ((0.01, 0.0), (0.01, 0.01)),
    ((0.0, 0.005), (0.02, 0.005)),
)


def _pre_trim_payload():
    entities = []
    for index, (start, end) in enumerate(_PRE_TRIM_LINES):
        p0, p1 = 'P%d' % (2 * index), 'P%d' % (2 * index + 1)
        entities.append({'name': p0, 'type': 'point',
                         'x_si': start[0], 'y_si': start[1]})
        entities.append({'name': p1, 'type': 'point',
                         'x_si': end[0], 'y_si': end[1]})
        entities.append({
            'closed': False, 'end': p1, 'end_si': list(end),
            'link_id': 'face_curves:Pad.top:%d:u=1,v=1' % index,
            'link_index': index, 'link_kind': 'face_curves',
            'link_params': {'u': 1, 'v': 1}, 'link_source': 'Pad.top',
            'name': 'L%d' % index, 'points_si': [list(start), list(end)],
            'start': p0, 'start_si': list(start), 'type': 'line'})
    return {'entities': entities, 'linked_format': 1, 'n_constraints': 0,
            'name': 'grid', 'plane': 'XY'}


def _on_a_pre_trim_carrier(entity):
    (x0, y0), (x1, y1) = _points_si(entity)[:2]
    vertical = abs(x0 - 0.01) < 1e-9 and abs(x1 - 0.01) < 1e-9
    horizontal = abs(y0 - 0.005) < 1e-9 and abs(y1 - 0.005) < 1e-9
    return vertical or horizontal


class TestPreTrimFileRoundTrip:
    @pytest.mark.parametrize('draw, lengths', [
        (_triangle, [5.0, 10.0]),
        (_holed, [2.0, 2.0, 7.0, 7.0]),
    ], ids=['triangle', 'holed'])
    def test_pre_trim_file_rebuilds_with_the_same_call(self, draw, lengths):
        part = _pad('pre', draw)
        loaded = sketch_from_dict(
            _pre_trim_payload(), units=UnitSystem(length=mm, angle=degree),
            part=part)
        before = sorted(linked_entities(loaded), key=lambda e: e.link_index)
        assert _lengths_mm(before) == pytest.approx([10.0, 20.0], abs=1e-4)
        rebuild_linked_curves(loaded, part)
        after = linked_entities(loaded)
        assert _lengths_mm(after) == pytest.approx(lengths, abs=1e-4)
        assert all(_on_a_pre_trim_carrier(entity) for entity in after)
        saved = loaded.to_dict()
        assert saved['linked_format'] == SKETCH_LINKED_FORMAT == 1
        links = [rec for rec in saved['entities'] if rec.get('link_kind')]
        assert len(links) == len(lengths)
        for rec in links:
            assert rec['link_kind'] == 'face_curves'
            assert rec['link_source'] == 'Pad.top'
            assert rec['link_params'] == {'u': 1, 'v': 1}
            assert rec['link_id'].endswith(':u=1,v=1')
