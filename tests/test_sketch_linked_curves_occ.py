"""OCC-backed linked sketch curves: box, cylinder, sphere, fillet."""

from __future__ import annotations

import pytest

pytestmark = pytest.mark.occ

pytest.importorskip('OCC.Core', reason='pythonocc-core required for linked curves')

from kenforma.geometry.sketch_frame import sketch_plane_frame
from kenforma.part import Material, Part
from kenforma.sketch import LinkedError, SketchLine, SketchCircle, SketchArc
from kenforma.sketch._entities_curve import SketchEllipse
from kenforma.geometry.hashing import part_geometry_hash
from kenforma.sketch._linked import (
    CONSTRAINED_RELINK,
    FACE_CURVES,
    HLR_EMPTY,
    INTERSECTION,
    LINKED_ORDER,
    LINKED_SOURCE_MISSING,
    NO_INTERSECTION,
    SECTION_FAILED,
    SILHOUETTE,
    WALK_FAILED,
    linked_entities,
    rebuild_linked_curves,
    sketch_from_dict,
)
from kenforma.units import UnitSystem, degree, mm


def _units():
    return UnitSystem(length=mm, angle=degree)


def _part(name='linked'):
    return Part(name=name, units=_units(), material=Material.aluminum())


def _box_part(depth_mm=5.0):
    part = _part('box')

    @part.sketch(part.XY_plane, name='pad')
    def pad(sk):
        sk.polyline([
            (0.0 * mm, 0.0 * mm),
            (20.0 * mm, 0.0 * mm),
            (20.0 * mm, 10.0 * mm),
            (0.0 * mm, 10.0 * mm),
        ])
        return sk

    part.extrude(pad, depth=depth_mm * mm, name='Pad')
    return part


def _cylinder_part(radius_mm=10.0, height_mm=20.0):
    part = _part('cylinder')

    @part.sketch(part.XY_plane, name='disc')
    def disc(sk):
        origin = sk.point(0.0 * mm, 0.0 * mm, name='O')
        sk.circle(origin, radius=radius_mm * mm, name='rim')
        return sk

    part.extrude(disc, depth=height_mm * mm, name='Body')
    return part


def _sphere_part(radius_mm=10.0):
    part = _part('sphere')
    r = radius_mm * mm

    @part.sketch(part.XZ_plane, name='meridian')
    def meridian(sk):
        center = sk.point(0.0 * mm, 0.0 * mm, name='C')
        sk.arc(center, r, -90 * degree, 180 * degree, name='hemi')
        top = sk.point(0.0 * mm, r, name='N')
        bot = sk.point(0.0 * mm, -r, name='S')
        sk.line(top, bot, name='axis')
        return sk

    part.revolve(meridian, axis='z', angle=360 * degree, name='Ball')
    return part


def _filleted_part(radius_mm=2.0):
    part = _box_part(5.0)
    part.fillet(part.named_face('Pad.top'), radius=radius_mm * mm, name='Round')
    return part


def _linked(sketch):
    found = linked_entities(sketch)
    found.sort(key=lambda item: int(getattr(item, 'link_index', 0) or 0))
    return found


def _points(entity):
    from kenforma.sketch._linked import _points_si
    return _points_si(entity)


def _sketch_picture(sketch):
    return {
        'ids': [entity.id for entity in sketch.entities],
        'names': [entity.name for entity in sketch.entities],
        'counters': dict(sketch._counters),
        'constraints': list(sketch._constraints),
        'registry': dict(sketch._registry._registry),
        'reg_counters': dict(sketch._registry._counters),
        'links': [
            (entity.link_id, entity.link_kind, entity.link_source, _points(entity))
            for entity in _linked(sketch)
        ],
    }


def _body_bboxes(part, stop_after=None):
    from OCC.Core.Bnd import Bnd_Box
    from OCC.Core.BRepBndLib import brepbndlib
    from kenforma.export.step import FeatureEvaluator

    _compound, solids = FeatureEvaluator(part, posed=False).evaluate(
        stop_after=stop_after)
    boxes = []
    for solid in solids:
        box = Bnd_Box()
        brepbndlib.Add(solid, box)
        boxes.append(tuple(round(float(value), 9) for value in box.Get()))
    return boxes


def _body_volume_mm3(part, stop_after=None):
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps
    from kenforma.export.step import FeatureEvaluator

    _compound, solids = FeatureEvaluator(part, posed=False).evaluate(
        stop_after=stop_after)
    assert solids, 'expected a solid'
    props = GProp_GProps()
    brepgprop.VolumeProperties(solids[0], props)
    return props.Mass()


def _geometry_hash_frozen(part):
    """``part_geometry_hash`` without re-entering a dirty linked refresh."""
    ensure = getattr(part, '_ensure_face_registry', None)
    part._ensure_face_registry = lambda: None
    try:
        return part_geometry_hash(part)
    finally:
        if ensure is not None:
            part._ensure_face_registry = ensure


def _reorder_before(part, sketch_name, *feature_names):
    rest = [node for node in part._features if node.name not in feature_names]
    nodes = {node.name: node for node in part._features}
    index = next(i for i, node in enumerate(rest) if node.name == sketch_name)
    rest[index:index] = [nodes[name] for name in feature_names]
    part._features[:] = rest


def _widen_profile(sketch, old_mm, new_mm):
    old_m = float(old_mm) / 1000.0
    new_m = float(new_mm) / 1000.0
    for entity in list(getattr(sketch, '_entities', ()) or ()):
        for attr in ('_start', '_end', '_center'):
            point = getattr(entity, attr, None)
            if point is not None and abs(float(point.x) - old_m) < 1e-12:
                point._x_si = new_m
        for attr in ('_points', '_points_si'):
            pts = getattr(entity, attr, None)
            if pts is None:
                continue
            updated = []
            for row in pts:
                x, y = float(row[0]), float(row[1])
                if abs(x - old_m) < 1e-12:
                    x = new_m
                updated.append((x, y))
            setattr(entity, attr, updated)
    for expr in getattr(sketch, '_constraints', ()) or ():
        if expr.kind == 'length' and getattr(expr.lhs, 'name', None) == 'L1':
            expr.value = new_mm * mm
            expr.rhs = new_mm * mm


def _constrain_first_line(sketch):
    line = next(entity for entity in _linked(sketch)
                if type(entity).__name__ == 'SketchLine')
    sketch.constrain(sketch.length(line) == line.length * 1000.0 * mm)
    return line


def _brep_ok(part, stop_after=None):
    from OCC.Core.BRepCheck import BRepCheck_Analyzer
    from kenforma.export.step import FeatureEvaluator

    compound, solids = FeatureEvaluator(part, posed=False).evaluate(
        stop_after=stop_after)
    assert solids, 'expected a solid'
    for solid in solids:
        assert BRepCheck_Analyzer(solid).IsValid()
    return compound, solids


def _face_zmax_mm(face):
    from OCC.Core.Bnd import Bnd_Box
    from OCC.Core.BRepBndLib import brepbndlib

    box = Bnd_Box()
    for occ in face.occ_faces() or ():
        brepbndlib.Add(occ, box)
    return box.Get()[5]


def _l_body_part():
    part = _part('ell')

    @part.sketch(part.XY_plane, name='ell')
    def ell(sk):
        sk.polyline([
            (0.0 * mm, 0.0 * mm),
            (20.0 * mm, 0.0 * mm),
            (20.0 * mm, 5.0 * mm),
            (5.0 * mm, 5.0 * mm),
            (5.0 * mm, 20.0 * mm),
            (0.0 * mm, 20.0 * mm),
        ])
        return sk

    part.extrude(ell, depth=5.0 * mm, name='L')
    return part


def _stepped_part():
    part = _part('step')

    @part.sketch(part.XZ_plane, name='step')
    def step(sk):
        sk.polyline([
            (0.0 * mm, 0.0 * mm),
            (40.0 * mm, 0.0 * mm),
            (40.0 * mm, 5.0 * mm),
            (20.0 * mm, 5.0 * mm),
            (20.0 * mm, 10.0 * mm),
            (0.0 * mm, 10.0 * mm),
        ])
        return sk

    part.extrude(step, depth=20.0 * mm, name='Step')
    return part


def _off_origin_stepped_part():
    part = _part('step_off')
    plane = part.offset_plane(part.XZ_plane, 10.0 * mm)

    @part.sketch(plane, name='step')
    def step(sk):
        sk.polyline([
            (30.0 * mm, 0.0 * mm),
            (70.0 * mm, 0.0 * mm),
            (70.0 * mm, 5.0 * mm),
            (50.0 * mm, 5.0 * mm),
            (50.0 * mm, 10.0 * mm),
            (30.0 * mm, 10.0 * mm),
        ])
        return sk

    part.extrude(step, depth=20.0 * mm, name='Step')
    return part


def _off_origin_l_part():
    part = _part('ell_off')

    @part.sketch(part.XY_plane, name='ell')
    def ell(sk):
        sk.polyline([
            (30.0 * mm, 10.0 * mm),
            (50.0 * mm, 10.0 * mm),
            (50.0 * mm, 15.0 * mm),
            (35.0 * mm, 15.0 * mm),
            (35.0 * mm, 30.0 * mm),
            (30.0 * mm, 30.0 * mm),
        ])
        return sk

    part.extrude(ell, depth=5.0 * mm, name='L')
    return part


def _cone_part(radius_mm=10.0, height_mm=20.0):
    part = _part('cone')

    @part.sketch(part.XZ_plane, name='tri')
    def tri(sk):
        sk.polyline([
            (0.0 * mm, 0.0 * mm),
            (radius_mm * mm, 0.0 * mm),
            (0.0 * mm, height_mm * mm),
        ])
        return sk

    part.revolve(tri, axis='z', angle=360 * degree, name='Cone')
    return part


def _curve_samples_si(entity, n=32):
    poles = getattr(entity, '_poles_si', None)
    if poles:
        from kenforma.sketch._entities_curve import _eval_bspline_si
        return list(_eval_bspline_si(
            poles,
            getattr(entity, '_knots', ()),
            getattr(entity, '_multiplicities', ()),
            int(getattr(entity, '_degree', 1) or 1),
            bool(getattr(entity, '_periodic', False)),
            n,
        ))
    return list(_points(entity))


def _angular_span(entity, center=(0.0, 0.0)):
    import math
    samples = _curve_samples_si(entity)
    if len(samples) < 2:
        return 0.0
    cx, cy = center
    prev = math.atan2(samples[0][1] - cy, samples[0][0] - cx)
    total = 0.0
    for x, y in samples[1:]:
        ang = math.atan2(y - cy, x - cx)
        delta = (ang - prev + math.pi) % (2.0 * math.pi) - math.pi
        total += delta
        prev = ang
    return total


def _xy_mm(entity):
    return [(p[0] * 1000.0, p[1] * 1000.0) for p in _points(entity)]


def _snap_mm(point, tol=0.05):
    return (round(point[0] / tol), round(point[1] / tol))


def _closed_cycle(entities, tol=0.05):
    from collections import Counter

    counts = Counter()
    for entity in entities:
        pts = _xy_mm(entity)
        counts[_snap_mm(pts[0], tol)] += 1
        counts[_snap_mm(pts[-1], tol)] += 1
    return bool(entities) and all(count == 2 for count in counts.values())


def _has_segment(entities, start, end, tol=0.05):
    want = tuple(sorted((_snap_mm(start, tol), _snap_mm(end, tol))))
    for entity in entities:
        pts = _xy_mm(entity)
        got = tuple(sorted((_snap_mm(pts[0], tol), _snap_mm(pts[-1], tol))))
        if got == want:
            return True
    return False


def _midpoint_strictly_inside(point, verts, eps=1e-6):
    x, y = point
    for i, (x0, y0) in enumerate(verts):
        x1, y1 = verts[(i + 1) % len(verts)]
        dx, dy = x1 - x0, y1 - y0
        span = (dx * dx + dy * dy) ** 0.5
        if span <= eps:
            continue
        t = ((x - x0) * dx + (y - y0) * dy) / (span * span)
        if 0.0 <= t <= 1.0:
            dist = abs((x - x0) * dy - (y - y0) * dx) / span
            if dist <= eps:
                return False
    inside = False
    j = len(verts) - 1
    for i, (xi, yi) in enumerate(verts):
        xj, yj = verts[j]
        if ((yi > y) != (yj > y)
                and x < (xj - xi) * (y - yi) / (yj - yi + 0.0) + xi):
            inside = not inside
        j = i
    return inside


def _two_body_part():
    part = _part('two')

    @part.sketch(part.XY_plane, name='a')
    def a(sk):
        sk.polyline([
            (0.0 * mm, 0.0 * mm),
            (20.0 * mm, 0.0 * mm),
            (20.0 * mm, 10.0 * mm),
            (0.0 * mm, 10.0 * mm),
        ])
        return sk

    part.extrude(a, depth=5.0 * mm, name='Pad1')

    @part.sketch(part.XY_plane, name='b')
    def b(sk):
        sk.polyline([
            (40.0 * mm, 0.0 * mm),
            (60.0 * mm, 0.0 * mm),
            (60.0 * mm, 10.0 * mm),
            (40.0 * mm, 10.0 * mm),
        ])
        return sk

    part.extrude(b, depth=8.0 * mm, name='Pad2')
    return part


class TestBoxOcc:
    def test_intersection_of_a_box_top_is_a_line(self):
        part = _box_part(5.0)

        @part.sketch(part.XZ_plane, name='cut')
        def cut(sk):
            sk.intersection_curve(part.named_face('Pad.top'), name='front')
            return sk

        sketch = cut()
        entity = _linked(sketch)[0]
        assert isinstance(entity, SketchLine)
        assert entity.link_kind == INTERSECTION
        assert entity.name == 'front'
        assert entity.length == pytest.approx(0.02, abs=1e-7)
        ys = [p[1] for p in _points(entity)]
        assert ys[0] == pytest.approx(0.005, abs=1e-7)
        assert ys[1] == pytest.approx(0.005, abs=1e-7)
        _brep_ok(part)

    def test_silhouette_of_a_box_is_the_projected_outline(self):
        part = _box_part(5.0)

        @part.sketch(part.XZ_plane, name='outline')
        def outline(sk):
            sk.silhouette('Pad')
            return sk

        sketch = outline()
        found = _linked(sketch)
        assert len(found) == 4
        assert all(isinstance(entity, SketchLine) for entity in found)
        xs, ys = [], []
        for entity in found:
            for x, y in _points(entity):
                xs.append(x)
                ys.append(y)
        assert min(xs) == pytest.approx(0.0, abs=1e-6)
        assert max(xs) == pytest.approx(0.02, abs=1e-6)
        assert min(ys) == pytest.approx(0.0, abs=1e-6)
        assert max(ys) == pytest.approx(0.005, abs=1e-6)
        _brep_ok(part)

    def test_face_curves_on_a_box_top_are_lines(self):
        part = _box_part(5.0)

        @part.sketch(part.XY_plane, name='grid')
        def grid(sk):
            sk.face_curves(part.named_face('Pad.top'), u=1, v=1)
            return sk

        sketch = grid()
        found = _linked(sketch)
        assert len(found) == 2
        assert all(isinstance(entity, SketchLine) for entity in found)
        assert {e.link_kind for e in found} == {FACE_CURVES}
        lengths = sorted(entity.length for entity in found)
        assert lengths[0] == pytest.approx(0.01, abs=1e-7)
        assert lengths[1] == pytest.approx(0.02, abs=1e-7)

    def test_face_curves_on_a_raised_plane(self):
        part = _box_part(5.0)

        @part.sketch(part.plane_from_face('Pad.top'), name='on_top')
        def on_top(sk):
            sk.face_curves(part.named_face('Pad.top'), u=1, v=1)
            return sk

        sketch = on_top()
        found = _linked(sketch)
        assert len(found) == 2
        assert all(isinstance(entity, SketchLine) for entity in found)
        lengths = sorted(entity.length for entity in found)
        assert lengths[0] == pytest.approx(0.01, abs=1e-7)
        assert lengths[1] == pytest.approx(0.02, abs=1e-7)

    def test_off_plane_intersection_is_empty(self):
        part = _box_part(5.0)
        plane = part.offset_plane(part.XY_plane, 20.0 * mm)
        from kenforma.sketch import Sketch, SketchPlane
        sk = Sketch(plane=SketchPlane.XY, units=_units(), name='miss')
        sk._part = part
        sk._plane_obj = plane
        with pytest.raises(LinkedError) as caught:
            sk.intersection_curve('Pad')
        assert caught.value.code == 'empty'
        assert str(caught.value) == NO_INTERSECTION.format(ident='Pad')


class TestCylinderOcc:
    def test_silhouette_is_a_circle_of_the_exact_radius(self):
        part = _cylinder_part(10.0, 20.0)

        @part.sketch(part.XY_plane, name='outline')
        def outline(sk):
            sk.silhouette('Body')
            return sk

        sketch = outline()
        circles = [e for e in _linked(sketch) if isinstance(e, SketchCircle)]
        assert circles, [type(e).__name__ for e in _linked(sketch)]
        assert circles[0].radius == pytest.approx(0.010, abs=1e-7)
        assert circles[0].link_kind == SILHOUETTE
        _brep_ok(part)

    def test_face_curves_on_the_wall_include_a_circle(self):
        part = _cylinder_part(10.0, 20.0)
        wall = next(
            face for face in part.named_faces()
            if 'lateral' in face.identifier
        )

        @part.sketch(part.XY_plane, name='grid')
        def grid(sk):
            sk.face_curves(wall, u=1, v=0)
            return sk

        sketch = grid()
        found = _linked(sketch)
        circles = [e for e in found if isinstance(e, SketchCircle)]
        assert circles
        assert circles[0].radius == pytest.approx(0.010, abs=1e-6)


class TestSphereOcc:
    def test_equator_intersection_is_a_circle(self):
        part = _sphere_part(10.0)

        @part.sketch(part.XY_plane, name='cut')
        def cut(sk):
            sk.intersection_curve('Ball')
            return sk

        sketch = cut()
        circles = [e for e in _linked(sketch) if isinstance(e, SketchCircle)]
        assert circles, [type(e).__name__ for e in _linked(sketch)]
        assert circles[0].radius == pytest.approx(0.010, abs=1e-6)
        _brep_ok(part)

    def test_silhouette_is_a_circle_of_the_sphere_radius(self):
        part = _sphere_part(10.0)

        @part.sketch(part.XY_plane, name='outline')
        def outline(sk):
            sk.silhouette('Ball')
            return sk

        sketch = outline()
        circles = [e for e in _linked(sketch) if isinstance(e, SketchCircle)]
        assert circles
        assert circles[0].radius == pytest.approx(0.010, abs=1e-6)
        _brep_ok(part)


class TestFilletOcc:
    def test_section_through_a_fillet_is_an_arc(self):
        part = _filleted_part(2.0)
        plane = part.offset_plane(part.XZ_plane, 5.0 * mm)

        @part.sketch(plane, name='cut')
        def cut(sk):
            sk.intersection_curve('Pad')
            return sk

        sketch = cut()
        found = _linked(sketch)
        rounds = [
            e for e in found
            if isinstance(e, (SketchArc, SketchCircle))
        ]
        assert rounds, [type(e).__name__ for e in found]
        assert any(
            abs(entity.radius - 0.002) < 1e-6 for entity in rounds
        )
        _brep_ok(part)

    def test_silhouette_is_the_outer_outline_only(self):
        part = _filleted_part(2.0)

        @part.sketch(part.XZ_plane, name='outline')
        def outline(sk):
            sk.silhouette('Pad')
            return sk

        sketch = outline()
        found = _linked(sketch)
        kinds = [type(entity).__name__ for entity in found]
        assert len(found) == 6, kinds
        assert _closed_cycle(found)
        lines = [e for e in found if isinstance(e, SketchLine)]
        rounds = [e for e in found if isinstance(e, SketchArc)]
        assert len(lines) == 4
        assert len(rounds) == 2, kinds
        assert all(abs(entity.radius - 0.002) < 1e-5 for entity in rounds)
        assert not any(isinstance(entity, SketchCircle) for entity in found)
        xs, ys = [], []
        for entity in found:
            for x, y in _points(entity):
                xs.append(x)
                ys.append(y)
        assert min(xs) == pytest.approx(0.0, abs=1e-5)
        assert max(xs) == pytest.approx(0.02, abs=1e-5)
        assert min(ys) == pytest.approx(0.0, abs=1e-5)
        assert max(ys) == pytest.approx(0.005, abs=1e-5)
        _brep_ok(part)


class TestTwoBodiesOcc:
    def test_silhouette_uses_the_named_body(self):
        part = _two_body_part()

        @part.sketch(part.XY_plane, name='outline')
        def outline(sk):
            sk.silhouette('Pad2')
            return sk

        sketch = outline()
        found = _linked(sketch)
        assert found
        xs, ys = [], []
        for entity in found:
            for x, y in _points(entity):
                xs.append(x)
                ys.append(y)
        assert min(xs) == pytest.approx(0.040, abs=1e-5)
        assert max(xs) == pytest.approx(0.060, abs=1e-5)
        assert min(ys) == pytest.approx(0.0, abs=1e-5)
        assert max(ys) == pytest.approx(0.010, abs=1e-5)
        assert max(xs) - min(xs) == pytest.approx(0.020, abs=1e-5)
        _brep_ok(part)

    def test_pocket_from_the_same_sketch_is_not_picked_up(self):
        part = _part('pocket')

        @part.sketch(part.XY_plane, name='pad')
        def pad(sk):
            sk.polyline([
                (0.0 * mm, 0.0 * mm),
                (40.0 * mm, 0.0 * mm),
                (40.0 * mm, 20.0 * mm),
                (0.0 * mm, 20.0 * mm),
            ])
            return sk

        part.extrude(pad, depth=5.0 * mm, name='Pad')

        @part.sketch(part.XY_plane, name='outline')
        def outline(sk):
            sk.silhouette('Pad')
            return sk

        sketch = outline()
        assert len(_linked(sketch)) == 4

        @part.sketch(part.XY_plane, name='cut')
        def cut(sk):
            sk.polyline([
                (0.0 * mm, 0.0 * mm),
                (10.0 * mm, 0.0 * mm),
                (10.0 * mm, 10.0 * mm),
                (0.0 * mm, 10.0 * mm),
            ], name='notch')
            return sk

        part.cut_extrude(cut, depth=5.0 * mm, direction='+Z', name='Pocket')
        assert len(_linked(sketch)) == 4
        assert all(isinstance(entity, SketchLine) for entity in _linked(sketch))

        @part.sketch(part.XY_plane, name='after')
        def after(sk):
            sk.silhouette('Pad')
            return sk

        later_found = _linked(after())
        assert len(later_found) > 4
        assert _has_segment(later_found, (10.0, 0.0), (10.0, 10.0))
        assert _has_segment(later_found, (10.0, 10.0), (0.0, 10.0))
        _brep_ok(part)

    def test_sketch_3d_stop_is_pad_and_later_pocket_is_not_applied(self):
        from kenforma.sketch._linked import _stop_before_sketch

        part = _part('path3d_stop')

        @part.sketch(part.XY_plane, name='pad')
        def pad(sk):
            sk.polyline([
                (0.0 * mm, 0.0 * mm),
                (40.0 * mm, 0.0 * mm),
                (40.0 * mm, 20.0 * mm),
                (0.0 * mm, 20.0 * mm),
            ])
            return sk

        part.extrude(pad, depth=5.0 * mm, name='Pad')
        part.sketch_3d(name='Path3D')

        @part.sketch(part.XY_plane, name='outline')
        def outline(sk):
            sk.silhouette('Pad')
            return sk

        sketch = outline()
        before = _sketch_picture(sketch)
        assert len(_linked(sketch)) == 4
        assert all(isinstance(entity, SketchLine) for entity in _linked(sketch))

        @part.sketch(part.XY_plane, name='cut')
        def cut(sk):
            sk.polyline([
                (0.0 * mm, 0.0 * mm),
                (10.0 * mm, 0.0 * mm),
                (10.0 * mm, 10.0 * mm),
                (0.0 * mm, 10.0 * mm),
            ], name='notch')
            return sk

        part.cut_extrude(cut, depth=5.0 * mm, direction='+Z', name='Pocket')
        stop = _stop_before_sketch(part, sketch)
        assert stop == 'Pad'
        pad_boxes = _body_bboxes(part, stop_after=stop)
        assert pad_boxes == _body_bboxes(part, stop_after='Pad')
        pad_volume = _body_volume_mm3(part, stop_after=stop)
        full_volume = _body_volume_mm3(part)
        assert pad_volume == pytest.approx(4000.0, abs=1.0)
        assert full_volume == pytest.approx(3500.0, abs=1.0)
        assert full_volume < pad_volume
        part._rebuild_face_registry()
        assert _sketch_picture(sketch)['links'] == before['links']
        assert len(_linked(sketch)) == 4
        assert all(isinstance(entity, SketchLine) for entity in _linked(sketch))
        assert not _has_segment(_linked(sketch), (10.0, 0.0), (10.0, 10.0))

        @part.sketch(part.XY_plane, name='after')
        def after(sk):
            sk.silhouette('Pad')
            return sk

        later_found = _linked(after())
        assert len(later_found) > 4
        assert _has_segment(later_found, (10.0, 0.0), (10.0, 10.0))
        assert _has_segment(later_found, (10.0, 10.0), (0.0, 10.0))
        _brep_ok(part)


class TestDownstreamOcc:
    def test_linked_extrude_faces_move_after_source_edit(self):
        part = _box_part(5.0)

        @part.sketch(part.XZ_plane, name='section')
        def section(sk):
            sk.silhouette('Pad')
            return sk

        section()
        part.extrude(section, depth=3.0 * mm, name='Boss')
        _brep_ok(part)
        cap = part.named_face('Boss.bottom')
        before = _face_zmax_mm(cap)
        assert before == pytest.approx(5.0, abs=1e-3)
        part.set_override('Default', 'Pad', 'depth', 12.0 * mm)
        cap = part.named_face('Boss.bottom')
        after = _face_zmax_mm(cap)
        assert after == pytest.approx(12.0, abs=1e-3)
        sketch = part.get_feature('section').params['sketch']
        ys = [p[1] for e in _linked(sketch) for p in _points(e)]
        assert max(ys) == pytest.approx(0.012, abs=1e-6)
        _brep_ok(part)


class TestUpdateOcc:
    def test_depth_edit_moves_the_section(self):
        part = _box_part(5.0)

        @part.sketch(part.XZ_plane, name='cut')
        def cut(sk):
            sk.intersection_curve(part.named_face('Pad.top'), name='front')
            return sk

        sketch = cut()
        entity = _linked(sketch)[0]
        assert _points(entity)[0][1] == pytest.approx(0.005, abs=1e-7)

        part.set_override('Default', 'Pad', 'depth', 12.0 * mm)
        entity = _linked(sketch)[0]
        assert entity.name == 'front'
        assert _points(entity)[0][1] == pytest.approx(0.012, abs=1e-7)
        assert _points(entity)[1][1] == pytest.approx(0.012, abs=1e-7)
        assert entity.length == pytest.approx(0.02, abs=1e-7)
        _brep_ok(part)

    def test_round_trip_then_rebuild(self):
        part = _box_part(5.0)

        @part.sketch(part.XZ_plane, name='cut')
        def cut(sk):
            sk.intersection_curve(part.named_face('Pad.top'), name='front')
            return sk

        sketch = cut()
        payload = sketch.to_dict()
        loaded = sketch_from_dict(payload, units=_units(), part=part)
        entity = _linked(loaded)[0]
        assert entity.name == 'front'
        assert isinstance(entity, SketchLine)
        part.set_override('Default', 'Pad', 'depth', 12.0 * mm)
        rebuild_linked_curves(loaded, part)
        assert _points(entity)[0][1] == pytest.approx(0.012, abs=1e-7)

    def test_feature_reorder_is_an_order_violation(self):
        part = _box_part(5.0)

        @part.sketch(part.XZ_plane, name='cut')
        def cut(sk):
            sk.intersection_curve(part.named_face('Pad.top'))
            return sk

        cut()
        feats = list(part._features)
        i_cut = next(i for i, node in enumerate(feats) if node.name == 'cut')
        i_pad = next(i for i, node in enumerate(feats) if node.name == 'Pad')
        node = feats.pop(i_cut)
        if i_cut < i_pad:
            i_pad -= 1
        feats.insert(i_pad, node)
        part._features[:] = feats
        with pytest.raises(LinkedError) as caught:
            part._rebuild_face_registry()
        assert caught.value.code == 'order'
        assert str(caught.value) == LINKED_ORDER.format(
            op=INTERSECTION, ident='Pad.top')

    def test_delete_source_refuses_and_leaves_curves(self):
        part = _box_part(5.0)

        @part.sketch(part.XZ_plane, name='cut')
        def cut(sk):
            sk.intersection_curve(part.named_face('Pad.top'), name='front')
            return sk

        sketch = cut()
        pad = part.get_feature('Pad')
        before = _points(_linked(sketch)[0])
        before_features = list(part._features)
        before_names = [node.name for node in before_features]
        before_counters = dict(part._counters)
        before_hash = _geometry_hash_frozen(part)
        before_picture = _sketch_picture(sketch)
        with pytest.raises(LinkedError) as caught:
            part.delete_feature('Pad')
        assert caught.value.code == 'missing_source'
        assert str(caught.value) == LINKED_SOURCE_MISSING.format(
            op=INTERSECTION, ident='Pad.top')
        assert part.get_feature('Pad') is pad
        assert pad in part._features
        assert list(part._features) == before_features
        assert [node.name for node in part._features] == before_names
        assert dict(part._counters) == before_counters
        assert _geometry_hash_frozen(part) == before_hash
        assert _points(_linked(sketch)[0]) == before
        assert _sketch_picture(sketch) == before_picture

    def test_suppress_leaves_curves_unchanged(self):
        part = _box_part(5.0)

        @part.sketch(part.XZ_plane, name='cut')
        def cut(sk):
            sk.intersection_curve(part.named_face('Pad.top'), name='front')
            return sk

        sketch = cut()
        before = _points(_linked(sketch)[0])
        part.suppress('Pad')
        assert _points(_linked(sketch)[0]) == before
        part.unsuppress('Pad')
        assert _points(_linked(sketch)[0])[0][1] == pytest.approx(
            0.005, abs=1e-7)

    def test_suppress_fillet_changes_the_silhouette_count(self):
        part = _filleted_part(2.0)

        @part.sketch(part.XZ_plane, name='outline')
        def outline(sk):
            sk.silhouette('Pad')
            return sk

        sketch = outline()
        assert len(_linked(sketch)) == 6
        part.suppress('Round')
        found = _linked(sketch)
        assert len(found) == 4
        assert all(isinstance(entity, SketchLine) for entity in found)
        _brep_ok(part)

    def test_refused_suppress_round_leaves_hash_and_features(self):
        part = _filleted_part(2.0)

        @part.sketch(part.XZ_plane, name='outline')
        def outline(sk):
            sk.silhouette('Pad')
            return sk

        sketch = outline()
        found = _linked(sketch)
        assert len(found) == 6
        rounds = [
            entity for entity in found
            if isinstance(entity, (SketchArc, SketchCircle))
        ]
        assert rounds
        sketch.constrain(sketch.radius(rounds[0]) == 2.0 * mm)
        before_features = list(part._features)
        before_names = [node.name for node in before_features]
        before_counters = dict(part._counters)
        before_hash = _geometry_hash_frozen(part)
        before_picture = _sketch_picture(sketch)
        with pytest.raises(LinkedError) as caught:
            part.suppress('Round')
        assert caught.value.code == 'constrained_relink'
        assert str(caught.value) == CONSTRAINED_RELINK.format(
            op=SILHOUETTE, ident='Pad')
        assert list(part._features) == before_features
        assert [node.name for node in part._features] == before_names
        assert not part.get_feature('Round').suppressed
        assert dict(part._counters) == before_counters
        assert _geometry_hash_frozen(part) == before_hash
        assert _sketch_picture(sketch) == before_picture
        _brep_ok(part)


class TestEllipseOcc:
    def test_tilted_cylinder_section_is_an_ellipse(self):
        part = _cylinder_part(10.0, 20.0)
        plane = part.plane_through_points(
            (-20.0 * mm, 0.0 * mm, 5.0 * mm),
            (20.0 * mm, 0.0 * mm, 15.0 * mm),
            (0.0 * mm, 20.0 * mm, 10.0 * mm),
        )

        @part.sketch(plane, name='cut')
        def cut(sk):
            sk.intersection_curve('Body', name='sec')
            return sk

        sketch = cut()
        found = _linked(sketch)
        found = _linked(sketch)
        ellipses = [e for e in found if isinstance(e, SketchEllipse)]
        assert ellipses, [type(e).__name__ for e in found]
        assert ellipses[0].semi_major == pytest.approx(
            0.010 * (17.0 / 16.0) ** 0.5, abs=1e-6)
        assert ellipses[0].semi_minor == pytest.approx(0.010, abs=1e-6)
        assert not any(
            getattr(entity, '_form', None) == 'bspline' for entity in found
        )
        _brep_ok(part)


class TestConcaveSilhouetteOcc:
    def test_l_body_outline_is_closed_with_six_edges(self):
        part = _l_body_part()

        @part.sketch(part.XY_plane, name='outline')
        def outline(sk):
            sk.silhouette('L')
            return sk

        sketch = outline()
        found = _linked(sketch)
        kinds = [type(entity).__name__ for entity in found]
        assert len(found) == 6, kinds
        assert all(isinstance(entity, SketchLine) for entity in found)
        assert _closed_cycle(found)
        assert _has_segment(found, (20.0, 5.0), (5.0, 5.0))
        assert _has_segment(found, (5.0, 5.0), (5.0, 20.0))
        polygon = (
            (0.0, 0.0), (20.0, 0.0), (20.0, 5.0),
            (5.0, 5.0), (5.0, 20.0), (0.0, 20.0),
        )
        for entity in found:
            pts = _xy_mm(entity)
            mid = (
                0.5 * (pts[0][0] + pts[-1][0]),
                0.5 * (pts[0][1] + pts[-1][1]),
            )
            assert not _midpoint_strictly_inside(mid, polygon)
        _brep_ok(part)

    def test_stepped_body_outline_is_closed_with_six_edges(self):
        part = _stepped_part()

        @part.sketch(part.XZ_plane, name='outline')
        def outline(sk):
            sk.silhouette('Step')
            return sk

        sketch = outline()
        found = _linked(sketch)
        kinds = [type(entity).__name__ for entity in found]
        assert len(found) == 6, kinds
        assert all(isinstance(entity, SketchLine) for entity in found)
        assert _closed_cycle(found)
        assert _has_segment(found, (40.0, 5.0), (20.0, 5.0))
        assert _has_segment(found, (20.0, 5.0), (20.0, 10.0))
        polygon = (
            (0.0, 0.0), (40.0, 0.0), (40.0, 5.0),
            (20.0, 5.0), (20.0, 10.0), (0.0, 10.0),
        )
        for entity in found:
            pts = _xy_mm(entity)
            mid = (
                0.5 * (pts[0][0] + pts[-1][0]),
                0.5 * (pts[0][1] + pts[-1][1]),
            )
            assert not _midpoint_strictly_inside(mid, polygon)
        _brep_ok(part)

    def test_off_origin_l_body_outline_is_closed_with_six_edges(self):
        part = _off_origin_l_part()

        @part.sketch(part.XY_plane, name='outline')
        def outline(sk):
            sk.silhouette('L')
            return sk

        found = _linked(outline())
        kinds = [type(entity).__name__ for entity in found]
        assert len(found) == 6, kinds
        assert all(isinstance(entity, SketchLine) for entity in found)
        assert _closed_cycle(found)
        assert _has_segment(found, (50.0, 15.0), (35.0, 15.0))
        assert _has_segment(found, (35.0, 15.0), (35.0, 30.0))
        _brep_ok(part)

    def test_stepped_body_from_xy_drops_the_interior_riser(self):
        part = _stepped_part()

        @part.sketch(part.XY_plane, name='outline')
        def outline(sk):
            sk.silhouette('Step')
            return sk

        found = _linked(outline())
        kinds = [type(entity).__name__ for entity in found]
        assert len(found) == 4, kinds
        assert all(isinstance(entity, SketchLine) for entity in found)
        assert _closed_cycle(found)
        assert _has_segment(found, (0.0, 0.0), (40.0, 0.0))
        assert _has_segment(found, (40.0, 0.0), (40.0, 20.0))
        assert _has_segment(found, (40.0, 20.0), (0.0, 20.0))
        assert _has_segment(found, (0.0, 20.0), (0.0, 0.0))
        xs, ys = [], []
        for entity in found:
            for x, y in _points(entity):
                xs.append(x * 1000.0)
                ys.append(y * 1000.0)
        assert min(xs) == pytest.approx(0.0, abs=1e-4)
        assert max(xs) == pytest.approx(40.0, abs=1e-4)
        assert min(ys) == pytest.approx(0.0, abs=1e-4)
        assert max(ys) == pytest.approx(20.0, abs=1e-4)
        assert not _has_segment(found, (20.0, 0.0), (20.0, 20.0))
        _brep_ok(part)

    def test_off_origin_stepped_body_from_xy_drops_the_interior_riser(self):
        part = _off_origin_stepped_part()

        @part.sketch(part.XY_plane, name='outline')
        def outline(sk):
            sk.silhouette('Step')
            return sk

        found = _linked(outline())
        kinds = [type(entity).__name__ for entity in found]
        assert len(found) == 4, kinds
        assert all(isinstance(entity, SketchLine) for entity in found)
        assert _closed_cycle(found)
        assert _has_segment(found, (30.0, 10.0), (70.0, 10.0))
        assert _has_segment(found, (70.0, 10.0), (70.0, 30.0))
        assert _has_segment(found, (70.0, 30.0), (30.0, 30.0))
        assert _has_segment(found, (30.0, 30.0), (30.0, 10.0))
        assert not _has_segment(found, (50.0, 10.0), (50.0, 30.0))
        _brep_ok(part)


class TestEdgeOnOcc:
    def test_cylinder_side_on_ends_are_lines(self):
        part = _cylinder_part(10.0, 20.0)

        @part.sketch(part.XZ_plane, name='outline')
        def outline(sk):
            sk.silhouette('Body')
            return sk

        sketch = outline()
        found = _linked(sketch)
        assert found
        assert all(isinstance(entity, SketchLine) for entity in found), [
            type(entity).__name__ for entity in found
        ]
        xs = []
        for entity in found:
            for x, _y in _points(entity):
                xs.append(x)
        assert min(xs) == pytest.approx(-0.010, abs=1e-6)
        assert max(xs) == pytest.approx(0.010, abs=1e-6)
        _brep_ok(part)


class TestXzFrameOcc:
    def test_xz_frame_is_left_handed_and_maps_the_box_top(self):
        part = _box_part(5.0)
        frame = sketch_plane_frame(part.XZ_plane)
        assert frame.normal == pytest.approx((0.0, 1.0, 0.0), abs=1e-12)
        cross = (
            frame.ax_x[1] * frame.ax_y[2] - frame.ax_x[2] * frame.ax_y[1],
            frame.ax_x[2] * frame.ax_y[0] - frame.ax_x[0] * frame.ax_y[2],
            frame.ax_x[0] * frame.ax_y[1] - frame.ax_x[1] * frame.ax_y[0],
        )
        assert cross[1] == pytest.approx(-1.0, abs=1e-12)

        @part.sketch(part.XZ_plane, name='cut')
        def cut(sk):
            sk.intersection_curve(part.named_face('Pad.top'), name='front')
            return sk

        entity = _linked(cut())[0]
        assert isinstance(entity, SketchLine)
        pts = _xy_mm(entity)
        ends = sorted((round(p[0], 6), round(p[1], 6)) for p in (pts[0], pts[-1]))
        assert ends[0][0] == pytest.approx(0.0, abs=1e-4)
        assert ends[0][1] == pytest.approx(5.0, abs=1e-4)
        assert ends[1][0] == pytest.approx(20.0, abs=1e-4)
        assert ends[1][1] == pytest.approx(5.0, abs=1e-4)
        _brep_ok(part)


class TestEmptyHlrOcc:
    def test_empty_hlr_raises(self):
        from OCC.Core.BRep import BRep_Builder
        from OCC.Core.TopoDS import TopoDS_Compound
        from kenforma.sketch._linked import _hlr_outline_edges, _sketch_frame

        part = _box_part(5.0)
        frame = _sketch_frame(part.get_feature('pad').params['sketch'])
        builder = BRep_Builder()
        compound = TopoDS_Compound()
        builder.MakeCompound(compound)
        with pytest.raises(LinkedError) as caught:
            _hlr_outline_edges(compound, frame, 'Pad')
        assert caught.value.code == 'hlr_empty'
        assert str(caught.value) == HLR_EMPTY.format(ident='Pad')


class TestNoSeedOcc:
    def test_several_solids_without_a_seed_refuse(self, monkeypatch):
        from kenforma.export.step import FeatureEvaluator

        part = _two_body_part()
        monkeypatch.setattr(
            FeatureEvaluator, '_lookup_seed', lambda self, *a, **k: None)

        @part.sketch(part.XY_plane, name='outline')
        def outline(sk):
            sk.silhouette('Pad2')
            return sk

        with pytest.raises(LinkedError) as caught:
            outline()
        assert caught.value.code == 'missing_source'
        assert str(caught.value) == LINKED_SOURCE_MISSING.format(
            op='linked_curve', ident='Pad2')

    def test_one_solid_without_a_seed_refuse(self, monkeypatch):
        from kenforma.export.step import FeatureEvaluator

        part = _box_part(5.0)
        monkeypatch.setattr(
            FeatureEvaluator, '_lookup_seed', lambda self, *a, **k: None)

        @part.sketch(part.XZ_plane, name='outline')
        def outline(sk):
            sk.silhouette('Pad')
            return sk

        with pytest.raises(LinkedError) as caught:
            outline()
        assert caught.value.code == 'missing_source'
        assert str(caught.value) == LINKED_SOURCE_MISSING.format(
            op='linked_curve', ident='Pad')


class TestPolesOcc:
    def test_bspline_with_poles_on_a_circle_stays_bspline(self):
        from OCC.Core.BRepAdaptor import BRepAdaptor_Curve
        from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeEdge
        from OCC.Core.Geom import Geom_BSplineCurve
        from OCC.Core.TColgp import TColgp_Array1OfPnt
        from OCC.Core.TColStd import TColStd_Array1OfInteger, TColStd_Array1OfReal
        from OCC.Core.gp import gp_Pnt
        from kenforma.sketch._linked import _bspline_to_curve

        poles = TColgp_Array1OfPnt(1, 4)
        poles.SetValue(1, gp_Pnt(10.0, 0.0, 0.0))
        poles.SetValue(2, gp_Pnt(0.0, 10.0, 0.0))
        poles.SetValue(3, gp_Pnt(-10.0, 0.0, 0.0))
        poles.SetValue(4, gp_Pnt(0.0, -10.0, 0.0))
        knots = TColStd_Array1OfReal(1, 2)
        knots.SetValue(1, 0.0)
        knots.SetValue(2, 1.0)
        mults = TColStd_Array1OfInteger(1, 2)
        mults.SetValue(1, 4)
        mults.SetValue(2, 4)
        curve = Geom_BSplineCurve(poles, knots, mults, 3)
        edge = BRepBuilderAPI_MakeEdge(curve).Edge()
        adapt = BRepAdaptor_Curve(edge)
        frame = sketch_plane_frame(_box_part().XY_plane)
        linked = _bspline_to_curve(adapt, frame, projected=False)
        assert linked is not None
        assert linked.kind == 'bspline'
        assert len(linked.poles) == 4


class TestPartialEllipseOcc:
    def test_steep_cylinder_section_is_a_closed_profile_of_arcs(self):
        import math
        part = _cylinder_part(10.0, 20.0)
        plane = part.plane_through_points(
            (0.0 * mm, 0.0 * mm, 10.0 * mm),
            (5.0 * mm, 0.0 * mm, 20.0 * mm),
            (0.0 * mm, 20.0 * mm, 10.0 * mm),
        )

        @part.sketch(plane, name='cut')
        def cut(sk):
            sk.intersection_curve('Body')
            return sk

        found = _linked(cut())
        kinds = [type(entity).__name__ for entity in found]
        assert not any(isinstance(entity, SketchEllipse) for entity in found), kinds
        lines = [e for e in found if isinstance(e, SketchLine)]
        arcs = [
            e for e in found
            if getattr(e, '_form', None) == 'bspline'
            or isinstance(e, SketchArc)
        ]
        assert len(lines) == 2, kinds
        assert len(arcs) == 2, kinds
        assert _closed_cycle(found)
        expected = math.pi - 2.0 * math.atan((3.0 / 5.0) ** 0.5)
        spans = sorted(abs(_angular_span(entity)) for entity in arcs)
        assert spans[0] == pytest.approx(expected, rel=0.08, abs=0.08)
        assert spans[1] == pytest.approx(expected, rel=0.08, abs=0.08)
        _brep_ok(part)


class TestConicSectionOcc:
    def test_cone_parallel_cut_keeps_the_parabola(self):
        part = _cone_part(10.0, 20.0)
        plane = part.plane_through_points(
            (0.0 * mm, 0.0 * mm, 10.0 * mm),
            (5.0 * mm, 0.0 * mm, 0.0 * mm),
            (0.0 * mm, 20.0 * mm, 10.0 * mm),
        )

        @part.sketch(plane, name='cut')
        def cut(sk):
            sk.intersection_curve('Cone')
            return sk

        found = _linked(cut())
        kinds = [type(entity).__name__ for entity in found]
        assert any(
            getattr(entity, '_form', None) == 'bspline' for entity in found
        ), kinds
        assert any(isinstance(entity, SketchLine) for entity in found)
        _brep_ok(part)

    def test_cone_vertical_cut_keeps_the_hyperbola(self):
        part = _cone_part(10.0, 20.0)
        plane = part.plane_through_points(
            (3.0 * mm, 0.0 * mm, 0.0 * mm),
            (3.0 * mm, 10.0 * mm, 0.0 * mm),
            (3.0 * mm, 0.0 * mm, 10.0 * mm),
        )

        @part.sketch(plane, name='cut')
        def cut(sk):
            sk.intersection_curve('Cone')
            return sk

        found = _linked(cut())
        kinds = [type(entity).__name__ for entity in found]
        assert any(
            getattr(entity, '_form', None) == 'bspline' for entity in found
        ), kinds
        _brep_ok(part)


class TestNotchSilhouetteOcc:
    def test_edge_notch_is_a_trimmed_arc(self):
        part = _box_part(5.0)

        @part.sketch(part.XY_plane, name='notch')
        def notch(sk):
            center = sk.point(10.0 * mm, 10.0 * mm)
            sk.circle(center, 4.0 * mm)
            return sk

        part.cut_extrude(notch, depth=5.0 * mm, direction='+Z', name='Notch')

        @part.sketch(part.XY_plane, name='outline')
        def outline(sk):
            sk.silhouette('Pad')
            return sk

        found = _linked(outline())
        kinds = [type(entity).__name__ for entity in found]
        assert not any(isinstance(entity, SketchCircle) for entity in found), kinds
        arcs = [e for e in found if isinstance(e, SketchArc)]
        assert arcs, kinds
        assert arcs[0].radius == pytest.approx(0.004, abs=1e-6)
        assert abs(abs(arcs[0].sweep_angle) - 3.141592653589793) < 0.15
        _brep_ok(part)


class TestStadiumOcc:
    def test_box_joined_to_a_cylinder_does_not_crash(self):
        part = _box_part(5.0)

        @part.sketch(part.XY_plane, name='disc')
        def disc(sk):
            origin = sk.point(20.0 * mm, 5.0 * mm)
            sk.circle(origin, 5.0 * mm)
            return sk

        cap = part.extrude(disc, depth=5.0 * mm, name='Cap')
        part.union(part.get_feature('Pad'), cap, name='Join')

        @part.sketch(part.XY_plane, name='outline')
        def outline(sk):
            sk.silhouette('Join')
            return sk

        found = _linked(outline())
        assert found
        _brep_ok(part)


class TestWarmCheckpointOcc:
    def test_stop_after_returns_pad_when_a_checkpoint_is_warm(
            self, tmp_path, monkeypatch):
        from OCC.Core.BRepGProp import brepgprop
        from OCC.Core.GProp import GProp_GProps
        from kenforma.export.step import FeatureEvaluator
        from kenforma.geometry.disk_cache import (
            CACHE_DIR_ENV, checkpoint_hits, checkpoint_stores, reset_stats,
        )

        monkeypatch.setenv(CACHE_DIR_ENV, str(tmp_path / 'brep'))
        reset_stats()
        part = _part('warm')

        @part.sketch(part.XY_plane, name='pad')
        def pad(sk):
            sk.polyline([
                (0.0 * mm, 0.0 * mm),
                (40.0 * mm, 0.0 * mm),
                (40.0 * mm, 20.0 * mm),
                (0.0 * mm, 20.0 * mm),
            ])
            return sk

        part.extrude(pad, depth=5.0 * mm, name='Pad')

        @part.sketch(part.XY_plane, name='cut')
        def cut(sk):
            sk.polyline([
                (0.0 * mm, 0.0 * mm),
                (10.0 * mm, 0.0 * mm),
                (10.0 * mm, 10.0 * mm),
                (0.0 * mm, 10.0 * mm),
            ])
            return sk

        part.cut_extrude(cut, depth=5.0 * mm, direction='+Z', name='Pocket')
        FeatureEvaluator(part, posed=False).evaluate()
        assert checkpoint_stores() >= 1
        reset_stats()
        _compound, solids = FeatureEvaluator(part, posed=False).evaluate(
            stop_after='Pad')
        assert solids
        assert checkpoint_hits() >= 1
        props = GProp_GProps()
        brepgprop.VolumeProperties(solids[0], props)
        assert props.Mass() == pytest.approx(4000.0, abs=1.0)

    def test_stop_after_an_earlier_node_does_not_resume_a_later_prefix(
            self, tmp_path, monkeypatch):
        from OCC.Core.BRepGProp import brepgprop
        from OCC.Core.GProp import GProp_GProps
        from kenforma.export.step import FeatureEvaluator
        from kenforma.geometry.disk_cache import (
            CACHE_DIR_ENV, checkpoint_hits, checkpoint_stores, reset_stats,
        )

        monkeypatch.setenv(CACHE_DIR_ENV, str(tmp_path / 'brep'))
        reset_stats()
        part = _part('earlier')

        @part.sketch(part.XY_plane, name='pad')
        def pad(sk):
            sk.polyline([
                (0.0 * mm, 0.0 * mm),
                (40.0 * mm, 0.0 * mm),
                (40.0 * mm, 20.0 * mm),
                (0.0 * mm, 20.0 * mm),
            ])
            return sk

        part.extrude(pad, depth=5.0 * mm, name='Pad')

        @part.sketch(part.XY_plane, name='boss')
        def boss(sk):
            sk.polyline([
                (50.0 * mm, 0.0 * mm),
                (60.0 * mm, 0.0 * mm),
                (60.0 * mm, 10.0 * mm),
                (50.0 * mm, 10.0 * mm),
            ])
            return sk

        part.extrude(boss, depth=5.0 * mm, name='Boss')

        @part.sketch(part.XY_plane, name='cut')
        def cut(sk):
            sk.polyline([
                (0.0 * mm, 0.0 * mm),
                (10.0 * mm, 0.0 * mm),
                (10.0 * mm, 10.0 * mm),
                (0.0 * mm, 10.0 * mm),
            ])
            return sk

        part.cut_extrude(cut, depth=5.0 * mm, direction='+Z', name='Pocket')
        FeatureEvaluator(part, posed=False).evaluate()
        assert checkpoint_stores() >= 1
        reset_stats()
        _compound, solids = FeatureEvaluator(part, posed=False).evaluate(
            stop_after='Pad')
        assert solids
        assert checkpoint_hits() >= 1
        props = GProp_GProps()
        brepgprop.VolumeProperties(solids[0], props)
        assert props.Mass() == pytest.approx(4000.0, abs=1.0)

    def test_unknown_stop_after_does_not_restore_a_full_model_checkpoint(
            self, tmp_path, monkeypatch):
        from kenforma.export.step import FeatureBuildError, FeatureEvaluator
        from kenforma.geometry.disk_cache import (
            CACHE_DIR_ENV, checkpoint_hits, reset_stats,
        )

        monkeypatch.setenv(CACHE_DIR_ENV, str(tmp_path / 'brep'))
        reset_stats()
        part = _box_part(5.0)
        FeatureEvaluator(part, posed=False).evaluate()
        reset_stats()
        with pytest.raises(FeatureBuildError) as caught:
            FeatureEvaluator(part, posed=False).evaluate(
                stop_after='NoSuchFeature')
        assert "stop_after 'NoSuchFeature' does not name a feature." in str(
            caught.value)
        assert checkpoint_hits() == 0


class TestModifiedBeforeSketchOcc:
    def test_silhouette_sees_a_cut_applied_before_the_sketch(self):
        part = _two_body_part()

        @part.sketch(part.XY_plane, name='clip')
        def clip(sk):
            sk.polyline([
                (40.0 * mm, 0.0 * mm),
                (45.0 * mm, 0.0 * mm),
                (45.0 * mm, 5.0 * mm),
                (40.0 * mm, 5.0 * mm),
            ])
            return sk

        part.cut_extrude(clip, depth=8.0 * mm, direction='+Z', name='Clip')

        @part.sketch(part.XY_plane, name='outline')
        def outline(sk):
            sk.silhouette('Pad2')
            return sk

        found = _linked(outline())
        kinds = [type(entity).__name__ for entity in found]
        assert len(found) == 6, kinds
        assert _has_segment(found, (45.0, 0.0), (45.0, 5.0))
        xs = [p[0] for e in found for p in _points(e)]
        assert min(xs) == pytest.approx(0.040, abs=1e-4)
        assert max(xs) == pytest.approx(0.060, abs=1e-4)
        _brep_ok(part)


class TestTangentCoplanarOcc:
    def test_tangent_cylinder_section_is_a_line(self):
        part = _cylinder_part(10.0, 20.0)
        plane = part.offset_plane(part.YZ_plane, 10.0 * mm)

        @part.sketch(plane, name='cut')
        def cut(sk):
            sk.intersection_curve('Body')
            return sk

        found = _linked(cut())
        lines = [e for e in found if isinstance(e, SketchLine)]
        assert len(lines) == 1, [type(e).__name__ for e in found]
        pts = _points(lines[0])
        assert all(abs(p[0]) < 1e-6 for p in pts)
        ys = sorted(p[1] for p in pts)
        assert ys[0] == pytest.approx(0.0, abs=1e-6)
        assert ys[-1] == pytest.approx(0.020, abs=1e-6)
        _brep_ok(part)

    def test_coplanar_face_section_is_the_face_boundary(self):
        part = _box_part(5.0)

        @part.sketch(part.plane_from_face('Pad.top'), name='cut')
        def cut(sk):
            sk.intersection_curve(part.named_face('Pad.top'))
            return sk

        found = _linked(cut())
        kinds = [type(entity).__name__ for entity in found]
        assert len(found) == 4, kinds
        assert all(isinstance(entity, SketchLine) for entity in found)
        assert _closed_cycle(found)
        lengths = sorted(entity.length for entity in found)
        assert lengths[0] == pytest.approx(0.010, abs=1e-6)
        assert lengths[1] == pytest.approx(0.010, abs=1e-6)
        assert lengths[2] == pytest.approx(0.020, abs=1e-6)
        assert lengths[3] == pytest.approx(0.020, abs=1e-6)
        _brep_ok(part)


class TestAmbiguousBodyOcc:
    def test_cut_away_named_body_with_another_remaining_is_missing_source(self):
        part = _two_body_part()

        @part.sketch(part.XY_plane, name='wipe')
        def wipe(sk):
            sk.polyline([
                (-1.0 * mm, -1.0 * mm),
                (21.0 * mm, -1.0 * mm),
                (21.0 * mm, 11.0 * mm),
                (-1.0 * mm, 11.0 * mm),
            ])
            return sk

        part.cut_extrude(wipe, depth=5.0 * mm, direction='+Z', name='Wipe')

        @part.sketch(part.XY_plane, name='outline')
        def outline(sk):
            sk.silhouette('Pad1')
            return sk

        with pytest.raises(LinkedError) as caught:
            outline()
        assert caught.value.code == 'missing_source'
        assert str(caught.value) == LINKED_SOURCE_MISSING.format(
            op='linked_curve', ident='Pad1')

    def test_cut_away_body_with_an_overlapping_neighbour_is_missing_source(self):
        part = _part('abut')

        @part.sketch(part.XY_plane, name='a')
        def a(sk):
            sk.polyline([
                (0.0 * mm, 0.0 * mm),
                (20.0 * mm, 0.0 * mm),
                (20.0 * mm, 10.0 * mm),
                (0.0 * mm, 10.0 * mm),
            ])
            return sk

        part.extrude(a, depth=5.0 * mm, name='Pad1')

        @part.sketch(part.XY_plane, name='b')
        def b(sk):
            sk.polyline([
                (20.0 * mm, 0.0 * mm),
                (40.0 * mm, 0.0 * mm),
                (40.0 * mm, 10.0 * mm),
                (20.0 * mm, 10.0 * mm),
            ])
            return sk

        part.extrude(b, depth=5.0 * mm, name='Pad2')

        @part.sketch(part.XY_plane, name='wipe')
        def wipe(sk):
            # Exact Pad1 footprint. Pad2 starts at x=20, so the
            # remaining solid shares the seed's x=20 face. r6 bbox
            # overlap would take Pad2; lineage refuses.
            sk.polyline([
                (0.0 * mm, 0.0 * mm),
                (20.0 * mm, 0.0 * mm),
                (20.0 * mm, 10.0 * mm),
                (0.0 * mm, 10.0 * mm),
            ])
            return sk

        part.cut_extrude(wipe, depth=5.0 * mm, direction='+Z', name='Wipe')

        @part.sketch(part.XY_plane, name='outline')
        def outline(sk):
            sk.silhouette('Pad1')
            return sk

        with pytest.raises(LinkedError) as caught:
            outline()
        assert caught.value.code == 'missing_source'
        assert str(caught.value) == LINKED_SOURCE_MISSING.format(
            op='linked_curve', ident='Pad1')

    def test_ambiguous_match_does_not_take_the_closest_or_only_solid(self):
        part = _part('ambig')

        @part.sketch(part.XY_plane, name='a')
        def a(sk):
            sk.polyline([
                (0.0 * mm, 0.0 * mm),
                (20.0 * mm, 0.0 * mm),
                (20.0 * mm, 10.0 * mm),
                (0.0 * mm, 10.0 * mm),
            ])
            return sk

        part.extrude(a, depth=5.0 * mm, name='Pad1')

        # z=5 shares Pad1's top face (seed z 0–5). r6 overlap
        # would take this neighbour; it is also the closest solid.
        plane = part.offset_plane(part.XY_plane, 5.0 * mm)

        @part.sketch(plane, name='b')
        def b(sk):
            sk.polyline([
                (8.0 * mm, 2.0 * mm),
                (14.0 * mm, 2.0 * mm),
                (14.0 * mm, 8.0 * mm),
                (8.0 * mm, 8.0 * mm),
            ])
            return sk

        part.extrude(b, depth=5.0 * mm, name='Pad2')

        @part.sketch(part.XY_plane, name='c')
        def c(sk):
            sk.polyline([
                (40.0 * mm, 0.0 * mm),
                (50.0 * mm, 0.0 * mm),
                (50.0 * mm, 10.0 * mm),
                (40.0 * mm, 10.0 * mm),
            ])
            return sk

        part.extrude(c, depth=5.0 * mm, name='Pad3')

        @part.sketch(part.XY_plane, name='wipe')
        def wipe(sk):
            sk.polyline([
                (0.0 * mm, 0.0 * mm),
                (20.0 * mm, 0.0 * mm),
                (20.0 * mm, 10.0 * mm),
                (0.0 * mm, 10.0 * mm),
            ])
            return sk

        part.cut_extrude(wipe, depth=5.0 * mm, direction='+Z', name='Wipe')

        @part.sketch(part.XY_plane, name='outline')
        def outline(sk):
            sk.silhouette('Pad1')
            return sk

        with pytest.raises(LinkedError) as caught:
            outline()
        assert caught.value.code == 'missing_source'
        # Pad1 is gone. Pad2 sits on the seed's top face at z=5;
        # Pad3 is farther away. Closest-solid, bbox overlap, or
        # exploded[0] would return Pad2. We refuse.
        assert str(caught.value) == LINKED_SOURCE_MISSING.format(
            op='linked_curve', ident='Pad1')


class TestSectionFailedOcc:
    def test_a_failed_edge_conversion_is_section_failed(self, monkeypatch):
        from kenforma.sketch import _linked as linked

        part = _box_part(5.0)
        monkeypatch.setattr(linked, '_edge_to_curve', lambda *a, **k: None)

        @part.sketch(part.XZ_plane, name='cut')
        def cut(sk):
            sk.intersection_curve(part.named_face('Pad.top'))
            return sk

        with pytest.raises(LinkedError) as caught:
            cut()
        assert caught.value.code == 'section_failed'
        assert str(caught.value) == SECTION_FAILED.format(ident='Pad.top')

    def test_one_failed_edge_among_good_ones_is_section_failed(self, monkeypatch):
        from kenforma.sketch import _linked as linked

        part = _box_part(5.0)
        original = linked._edge_to_curve
        state = {'n': 0}

        def flaky(edge, frame, *, projected=False):
            state['n'] += 1
            if state['n'] == 1:
                return None
            return original(edge, frame, projected=projected)

        monkeypatch.setattr(linked, '_edge_to_curve', flaky)

        @part.sketch(part.XZ_plane, name='cut')
        def cut(sk):
            return sk

        sketch = cut()
        before = _sketch_picture(sketch)
        with pytest.raises(LinkedError) as caught:
            sketch.intersection_curve('Pad')
        assert caught.value.code == 'section_failed'
        assert str(caught.value) == SECTION_FAILED.format(ident='Pad')
        assert state['n'] >= 2
        assert _sketch_picture(sketch) == before
        assert linked_entities(sketch) == []


class TestRebuildMissingSourceOcc:
    def test_upstream_edit_that_removes_the_body_keeps_the_snapshot(self):
        part = _two_body_part()

        @part.sketch(part.XY_plane, name='outline')
        def outline(sk):
            sk.silhouette('Pad1')
            return sk

        sketch = outline()
        found = _linked(sketch)
        assert found
        _constrain_first_line(sketch)
        before = _sketch_picture(sketch)
        assert before['constraints']

        @part.sketch(part.XY_plane, name='wipe')
        def wipe(sk):
            sk.polyline([
                (0.0 * mm, 0.0 * mm),
                (20.0 * mm, 0.0 * mm),
                (20.0 * mm, 10.0 * mm),
                (0.0 * mm, 10.0 * mm),
            ])
            return sk

        part.cut_extrude(wipe, depth=5.0 * mm, direction='+Z', name='Wipe')
        assert _sketch_picture(sketch) == before

        rest = [node for node in part._features if node.name not in ('wipe', 'Wipe')]
        nodes = {node.name: node for node in part._features}
        index = next(i for i, node in enumerate(rest) if node.name == 'outline')
        rest[index:index] = [nodes['wipe'], nodes['Wipe']]
        part._features[:] = rest

        before_hash = _geometry_hash_frozen(part)
        before_bodies = _body_bboxes(part)
        with pytest.raises(LinkedError) as caught:
            part._rebuild_face_registry()
        assert caught.value.code == 'missing_source'
        assert str(caught.value) == LINKED_SOURCE_MISSING.format(
            op='linked_curve', ident='Pad1')
        assert _sketch_picture(sketch) == before
        assert _geometry_hash_frozen(part) == before_hash
        assert _body_bboxes(part) == before_bodies

    def test_parameter_edit_that_removes_the_body_keeps_the_snapshot(self):
        part = _two_body_part()

        @part.sketch(part.XY_plane, name='wipe')
        def wipe(sk):
            sk.polyline([
                (0.0 * mm, 0.0 * mm),
                (20.0 * mm, 0.0 * mm),
                (20.0 * mm, 10.0 * mm),
                (0.0 * mm, 10.0 * mm),
            ])
            return sk

        part.cut_extrude(wipe, depth=0.001 * mm, direction='+Z', name='Wipe')

        @part.sketch(part.XY_plane, name='outline')
        def outline(sk):
            sk.silhouette('Pad1')
            return sk

        sketch = outline()
        assert _linked(sketch)
        _constrain_first_line(sketch)
        before = _sketch_picture(sketch)
        assert before['constraints']
        wipe = part.get_feature('Wipe')
        from kenforma.part.configuration import feature_config_key
        wipe_key = feature_config_key(part, wipe)
        before_depth = wipe.params['depth_si']
        before_hash = _geometry_hash_frozen(part)
        before_bodies = _body_bboxes(part)
        with pytest.raises(LinkedError) as caught:
            part.set_override('Default', 'Wipe', 'depth', 5.0 * mm)
        assert caught.value.code == 'missing_source'
        assert str(caught.value) == LINKED_SOURCE_MISSING.format(
            op='linked_curve', ident='Pad1')
        assert wipe.params['depth_si'] == before_depth
        cfg = next(
            item for item in part._configurations
            if item.name == 'Default')
        assert 'depth_si' not in (cfg.param_overrides.get(wipe_key) or {})
        assert _sketch_picture(sketch) == before
        assert _geometry_hash_frozen(part) == before_hash
        assert _body_bboxes(part) == before_bodies


class TestLineageBooleanOcc:
    def test_union_that_grows_the_bbox_relinks_through_lineage(self):
        part = _part('fuse')

        @part.sketch(part.XY_plane, name='a')
        def a(sk):
            sk.polyline([
                (0.0 * mm, 0.0 * mm),
                (20.0 * mm, 0.0 * mm),
                (20.0 * mm, 10.0 * mm),
                (0.0 * mm, 10.0 * mm),
            ])
            return sk

        pad1 = part.extrude(a, depth=5.0 * mm, name='Pad1')
        seed_box = _body_bboxes(part, stop_after='Pad1')[0]

        @part.sketch(part.XY_plane, name='outline')
        def outline(sk):
            sk.silhouette('Pad1')
            return sk

        sketch = outline()
        found = _linked(sketch)
        assert found
        xs = [p[0] for entity in found for p in _points(entity)]
        assert max(xs) == pytest.approx(0.020, abs=1e-5)

        plane = part.offset_plane(part.XY_plane, 5.0 * mm)

        @part.sketch(plane, name='b')
        def b(sk):
            sk.polyline([
                (5.0 * mm, 2.0 * mm),
                (15.0 * mm, 2.0 * mm),
                (15.0 * mm, 8.0 * mm),
                (5.0 * mm, 8.0 * mm),
            ])
            return sk

        pad2 = part.extrude(b, depth=5.0 * mm, name='Pad2')
        part.union(pad1, pad2, name='Fused')
        live_box = _body_bboxes(part, stop_after='Fused')[0]
        assert live_box != seed_box
        assert live_box[5] == pytest.approx(10.0, abs=1e-4)
        _reorder_before(part, 'outline', 'b', 'Pad2', 'Fused')
        part._rebuild_face_registry()
        after = _linked(sketch)
        assert after
        from kenforma.sketch._linked import _evaluate_named_body, _shape_bbox
        resolved = _shape_bbox(_evaluate_named_body(
            part, part.get_feature('Pad1'), sketch))
        assert resolved != seed_box
        assert resolved[5] == pytest.approx(10.0, abs=1e-4)
        xs = [p[0] for entity in after for p in _points(entity)]
        assert min(xs) == pytest.approx(0.0, abs=1e-5)
        assert max(xs) == pytest.approx(0.020, abs=1e-5)
        _brep_ok(part)

    def test_two_body_xy_edit_moves_only_the_named_body(self):
        part = _two_body_part()

        @part.sketch(part.XY_plane, name='one')
        def one(sk):
            sk.silhouette('Pad1')
            return sk

        @part.sketch(part.XY_plane, name='two')
        def two(sk):
            sk.silhouette('Pad2')
            return sk

        first = one()
        second = two()
        pad1_before = _linked(first)
        pad2_before = _linked(second)
        xs1 = [p[0] for entity in pad1_before for p in _points(entity)]
        xs2 = [p[0] for entity in pad2_before for p in _points(entity)]
        assert max(xs1) == pytest.approx(0.020, abs=1e-5)
        assert min(xs2) == pytest.approx(0.040, abs=1e-5)
        assert max(xs2) == pytest.approx(0.060, abs=1e-5)
        line = _constrain_first_line(first)
        exprs = list(first._constraints)
        _widen_profile(part.get_feature('a').params['sketch'], 20.0, 30.0)
        part._rebuild_face_registry()
        pad1_after = _linked(first)
        pad2_after = _linked(second)
        xs1 = [p[0] for entity in pad1_after for p in _points(entity)]
        xs2 = [p[0] for entity in pad2_after for p in _points(entity)]
        assert max(xs1) == pytest.approx(0.030, abs=1e-5)
        assert min(xs2) == pytest.approx(0.040, abs=1e-5)
        assert max(xs2) == pytest.approx(0.060, abs=1e-5)
        assert list(first._constraints) == exprs
        assert line in pad1_after
        _brep_ok(part)

    def test_difference_tool_is_missing_source(self):
        part = _part('diff_tool')

        @part.sketch(part.XY_plane, name='a')
        def a(sk):
            sk.polyline([
                (0.0 * mm, 0.0 * mm),
                (20.0 * mm, 0.0 * mm),
                (20.0 * mm, 10.0 * mm),
                (0.0 * mm, 10.0 * mm),
            ])
            return sk

        base = part.extrude(a, depth=5.0 * mm, name='Base')

        @part.sketch(part.XY_plane, name='t')
        def t(sk):
            sk.polyline([
                (5.0 * mm, 2.0 * mm),
                (15.0 * mm, 2.0 * mm),
                (15.0 * mm, 8.0 * mm),
                (5.0 * mm, 8.0 * mm),
            ])
            return sk

        tool = part.extrude(t, depth=5.0 * mm, name='Tool')
        part.difference(base, tool, name='Cut')

        @part.sketch(part.XY_plane, name='outline')
        def outline(sk):
            sk.silhouette('Tool')
            return sk

        with pytest.raises(LinkedError) as caught:
            outline()
        assert caught.value.code == 'missing_source'
        assert str(caught.value) == LINKED_SOURCE_MISSING.format(
            op='linked_curve', ident='Tool')

    def test_difference_base_stores_base_for_follow(self):
        from kenforma.sketch._linked import _may_follow_boolean

        part = _part('diff_base')

        @part.sketch(part.XY_plane, name='a')
        def a(sk):
            sk.polyline([
                (0.0 * mm, 0.0 * mm),
                (20.0 * mm, 0.0 * mm),
                (20.0 * mm, 10.0 * mm),
                (0.0 * mm, 10.0 * mm),
            ])
            return sk

        base = part.extrude(a, depth=5.0 * mm, name='Base')

        @part.sketch(part.XY_plane, name='t')
        def t(sk):
            sk.polyline([
                (5.0 * mm, 2.0 * mm),
                (15.0 * mm, 2.0 * mm),
                (15.0 * mm, 8.0 * mm),
                (5.0 * mm, 8.0 * mm),
            ])
            return sk

        tool = part.extrude(t, depth=5.0 * mm, name='Tool')
        cut = part.difference(base, tool, name='Cut')
        assert cut.params['base'] == 'Base'
        assert cut.children[0].name == 'Base'
        assert _may_follow_boolean(cut, 'Base')
        assert not _may_follow_boolean(cut, 'Tool')

        @part.sketch(part.XY_plane, name='outline')
        def outline(sk):
            sk.silhouette('Base')
            return sk

        sketch = outline()
        assert _linked(sketch)
        _brep_ok(part)

    def test_intersection_operand_is_missing_source(self):
        part = _part('common')

        @part.sketch(part.XY_plane, name='a')
        def a(sk):
            sk.polyline([
                (0.0 * mm, 0.0 * mm),
                (20.0 * mm, 0.0 * mm),
                (20.0 * mm, 10.0 * mm),
                (0.0 * mm, 10.0 * mm),
            ])
            return sk

        left = part.extrude(a, depth=5.0 * mm, name='Left')

        @part.sketch(part.XY_plane, name='b')
        def b(sk):
            sk.polyline([
                (10.0 * mm, 0.0 * mm),
                (30.0 * mm, 0.0 * mm),
                (30.0 * mm, 10.0 * mm),
                (10.0 * mm, 10.0 * mm),
            ])
            return sk

        right = part.extrude(b, depth=5.0 * mm, name='Right')
        part.intersection(left, right, name='Common')

        @part.sketch(part.XY_plane, name='outline')
        def outline(sk):
            sk.silhouette('Left')
            return sk

        with pytest.raises(LinkedError) as caught:
            outline()
        assert caught.value.code == 'missing_source'
        assert str(caught.value) == LINKED_SOURCE_MISSING.format(
            op='linked_curve', ident='Left')

    def test_shared_face_neighbour_is_not_accepted(self, monkeypatch):
        from kenforma.sketch import _linked as linked

        part = _part('share')

        @part.sketch(part.XY_plane, name='a')
        def a(sk):
            sk.polyline([
                (0.0 * mm, 0.0 * mm),
                (20.0 * mm, 0.0 * mm),
                (20.0 * mm, 10.0 * mm),
                (0.0 * mm, 10.0 * mm),
            ])
            return sk

        pad1 = part.extrude(a, depth=5.0 * mm, name='Pad1')

        @part.sketch(part.XY_plane, name='b')
        def b(sk):
            sk.polyline([
                (0.0 * mm, 0.0 * mm),
                (40.0 * mm, 0.0 * mm),
                (40.0 * mm, 10.0 * mm),
                (0.0 * mm, 10.0 * mm),
            ])
            return sk

        pad2 = part.extrude(b, depth=5.0 * mm, name='Pad2')
        part.union(pad1, pad2, merge=False, name='Both')
        monkeypatch.setattr(linked, '_shares_lineage_face', lambda *a, **k: True)
        monkeypatch.setattr(linked, '_match_solid', lambda *a, **k: None)

        def only_neighbour(solids, seed):
            others = [
                solid for solid in solids
                if linked._seed_is_other_body(seed, solid)]
            return others[0] if len(others) == 1 else None

        monkeypatch.setattr(linked, '_lineage_solid', only_neighbour)

        @part.sketch(part.XY_plane, name='outline')
        def outline(sk):
            sk.silhouette('Pad1')
            return sk

        with pytest.raises(LinkedError) as caught:
            outline()
        assert caught.value.code == 'missing_source'
        assert str(caught.value) == LINKED_SOURCE_MISSING.format(
            op='linked_curve', ident='Pad1')


class TestWalkFailedOcc:
    def test_walk_failure_is_not_empty(self, monkeypatch):
        from kenforma.sketch import _linked as linked

        part = _box_part(5.0)
        monkeypatch.setattr(linked, '_outer_walk', lambda edges: ())
        monkeypatch.setattr(linked, '_connect_edges_to_wires', lambda edges: ())

        @part.sketch(part.XZ_plane, name='outline')
        def outline(sk):
            sk.silhouette('Pad')
            return sk

        with pytest.raises(LinkedError) as caught:
            outline()
        assert caught.value.code == 'walk_failed'
        assert str(caught.value) == WALK_FAILED.format(ident='Pad')
