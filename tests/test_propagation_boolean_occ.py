"""
tests/test_propagation_boolean_occ.py
=====================================
18c. After Union, Difference, or Intersection, every ACTIVE name
binds an OCC face, and no REMOVED or INTERIOR name binds.

A shared same-side coplanar face may carry several names; those
names are not required to bind distinct OCC faces.

The parts are the three simple cases the step names: box/box
overlap, box/cylinder, and coplanar face contact. Intersection of
two bodies that only share a face is empty and is not a solid;
that pairing is omitted.

``union_box_cylinder`` (``Pin.lateral``) and
``difference_coplanar`` (``Pad.top``) bind through
``_with_extent_split_pieces``: same-surface remnants inside the
predicted extent / region. ``union_coplanar`` (``Boss.bottom``)
is INTERIOR and must not leak the z=8 face ACTIVE ``Pad.top``
owns.

Requires pythonocc-core; skipped where OCC isn't installed.

Run with:
    pytest tests/test_propagation_boolean_occ.py -m occ -v
"""

from __future__ import annotations

import pytest

pytestmark = pytest.mark.occ

pytest.importorskip('OCC.Core', reason='pythonocc-core required')

from kenforma.color import ColorRegistry
from kenforma.drawing.binding import assign_matches_multi, expected_attrs
from kenforma.drawing.binding.occ_attrs import occ_face_attrs, seam_split_groups
from kenforma.export.step import FeatureEvaluator
from kenforma.geometry.face import FaceStatus
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, degree, mm


def _part(name: str) -> Part:
    return Part(name=name, units=UnitSystem(length=mm, angle=degree),
                material=Material.aluminum(), registry=ColorRegistry())


def _rect(part, name, corners, depth, plane=None):
    plane = part.XY_plane if plane is None else plane

    @part.sketch(plane, name=f'{name}_sk')
    def draw(s):
        s.polyline([(x * mm, y * mm) for x, y in corners])
        return s

    return part.extrude(draw, depth=depth * mm, name=name)


def _disc(part, name, centre, radius, depth, plane=None):
    plane = part.XY_plane if plane is None else plane
    cx, cy = centre

    @part.sketch(plane, name=f'{name}_sk')
    def draw(s):
        s.circle(s.point(cx * mm, cy * mm), radius * mm)
        return s

    return part.extrude(draw, depth=depth * mm, name=name)


def _apply(part, kind, a, b):
    if kind == 'union':
        part.union(a, b, name='Op')
    elif kind == 'difference':
        part.difference(a, b, name='Op')
    elif kind == 'intersection':
        part.intersection(a, b, name='Op')
    else:
        raise AssertionError(kind)
    return part


def boxes_overlap(kind):
    """Two 10 mm cubes that share a 5 mm cube, shifted on every axis."""
    part = _part(f'boxes_{kind}')
    a = _rect(part, 'A',
              ((0.0, 0.0), (10.0, 0.0), (10.0, 10.0), (0.0, 10.0)), 10.0)
    low = part.offset_plane(part.XY_plane, offset=5 * mm, name='b_plane')
    b = _rect(part, 'B',
              ((5.0, 5.0), (15.0, 5.0), (15.0, 15.0), (5.0, 15.0)),
              10.0, plane=low)
    return _apply(part, kind, a, b)


def box_cylinder(kind):
    """A 40 mm block and a r = 5 mm pin that overhangs both caps."""
    part = _part(f'cyl_{kind}')
    block = _rect(
        part, 'Block',
        ((-20.0, -20.0), (20.0, -20.0), (20.0, 20.0), (-20.0, 20.0)),
        20.0,
    )
    low = part.offset_plane(part.XY_plane, offset=-5 * mm, name='pin_plane')
    pin = _disc(part, 'Pin', (0.0, 0.0), 5.0, 30.0, plane=low)
    return _apply(part, kind, block, pin)


def coplanar_contact(kind):
    """A 10 mm pad and a smaller boss sitting on Pad.top."""
    part = _part(f'stack_{kind}')
    pad = _rect(part, 'Pad',
                ((0.0, 0.0), (10.0, 0.0), (10.0, 10.0), (0.0, 10.0)), 8.0)
    top = part.offset_plane(part.XY_plane, offset=8 * mm, name='boss_plane')
    boss = _rect(
        part, 'Boss',
        ((2.0, 2.0), (8.0, 2.0), (8.0, 8.0), (2.0, 8.0)),
        16.0, plane=top,
    )
    return _apply(part, kind, pad, boss)


def _bind_faces(part, named):
    """``{identifier: (occ_face, ...)}`` for the given named faces."""
    from OCC.Core.TopAbs import TopAbs_FACE
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopoDS import topods

    shape, _ = FeatureEvaluator(part).evaluate()
    faces, walk = [], TopExp_Explorer(shape, TopAbs_FACE)
    while walk.More():
        faces.append(topods.Face(walk.Current()))
        walk.Next()
    occ_pairs = [(f, occ_face_attrs(f)) for f in faces]
    groups = seam_split_groups(faces)
    predicted = [(nf, expected_attrs(nf, part)) for nf in named]
    assignments = assign_matches_multi(predicted, occ_pairs, groups=groups)
    return {n.identifier: occ for n, occ in assignments.items()}, occ_pairs


def _bind_active(part):
    """``{identifier: (occ_face, ...)}`` for ACTIVE names only."""
    mapping, _ = _bind_faces(part, part.named_faces())
    return mapping


def _bind_all(part):
    """Bind every named face, including REMOVED and INTERIOR.

    ``_bind_active`` cannot catch a false retire: ``named_faces()``
    is ACTIVE only, so a leaked INTERIOR/REMOVED name is never
    offered to the matcher.
    """
    mapping, _ = _bind_faces(part, part.all_named_faces())
    return mapping


def _status_names(part, status) -> set[str]:
    return {
        face.identifier for face in part.all_named_faces()
        if face.status is status
    }


CASES = [
    pytest.param('union', 'boxes_overlap', boxes_overlap,
                 id='union_boxes_overlap'),
    pytest.param('union', 'box_cylinder', box_cylinder,
                 id='union_box_cylinder'),
    pytest.param('union', 'coplanar', coplanar_contact,
                 id='union_coplanar'),
    pytest.param('difference', 'boxes_overlap', boxes_overlap,
                 id='difference_boxes_overlap'),
    pytest.param('difference', 'box_cylinder', box_cylinder,
                 id='difference_box_cylinder'),
    pytest.param('difference', 'coplanar', coplanar_contact,
                 id='difference_coplanar'),
    pytest.param('intersection', 'boxes_overlap', boxes_overlap,
                 id='intersection_boxes_overlap'),
    pytest.param('intersection', 'box_cylinder', box_cylinder,
                 id='intersection_box_cylinder'),
]


class TestActiveNamesBind:
    """18c. The name table after a boolean matches the built solid.

    A shared same-side coplanar face may carry several ACTIVE names.
    Those names may bind the same OCC face; they are not folded and
    they are not marked MERGED.
    """

    @pytest.mark.parametrize('kind,geom,factory', CASES)
    def test_active_binds_and_retired_do_not(self, kind, geom, factory):
        part = factory(kind)
        active = _status_names(part, FaceStatus.ACTIVE)
        retired = (
            _status_names(part, FaceStatus.REMOVED)
            | _status_names(part, FaceStatus.INTERIOR)
        )
        bound, occ_pairs = _bind_faces(part, part.named_faces())
        bound_all, _ = _bind_faces(part, part.all_named_faces())

        missing = active - set(bound)
        assert not missing, (kind, geom, sorted(missing))
        leaked = retired & set(bound_all)
        assert not leaked, (kind, geom, sorted(leaked))

        for name in sorted(active):
            faces = bound[name]
            assert faces, (kind, geom, name)

        # S2. No OCC face may carry two names. Alongside roles are
        # not present on these solids.
        owners = {}
        for name, faces in bound.items():
            for face in faces:
                fid = id(face)
                assert fid not in owners, (kind, geom, owners[fid], name)
                owners[fid] = name
        for name, faces in bound_all.items():
            for face in faces:
                fid = id(face)
                other = owners.get(fid)
                if other is not None:
                    assert other == name, (kind, geom, other, name)

        if (kind, geom) == ('union', 'box_cylinder'):
            pin = bound['Pin.lateral']
            assert len(pin) == 2, (kind, geom, len(pin), pin)
            # This solid has no INTERIOR/REMOVED names. Offer a
            # synthetic INTERIOR so the leak check is not vacuous.
            from kenforma.drawing.binding.match import assign_matches_multi
            from OCC.Core.TopAbs import TopAbs_FACE
            from OCC.Core.TopExp import TopExp_Explorer
            from OCC.Core.TopoDS import topods

            class _Interior:
                identifier = 'Fake.interior'
                status = FaceStatus.INTERIOR

                def __hash__(self):
                    return hash(self.identifier)

            shape, _ = FeatureEvaluator(part).evaluate()
            faces, walk = [], TopExp_Explorer(shape, TopAbs_FACE)
            while walk.More():
                faces.append(topods.Face(walk.Current()))
                walk.Next()
            pairs = [(f, occ_face_attrs(f)) for f in faces]
            fake = _Interior()
            pin_nf = part.named_face('Pin.lateral')
            leak = assign_matches_multi(
                [(pin_nf, expected_attrs(pin_nf, part)),
                 (fake, expected_attrs(pin_nf, part))],
                pairs, groups=seam_split_groups(faces))
            assert fake not in leak, (kind, geom, 'INTERIOR leaked Pin.lateral')
            assert leak.get(pin_nf), (kind, geom, 'Pin.lateral lost to leak probe')
        if (kind, geom) == ('difference', 'coplanar'):
            from kenforma.drawing.binding.match import (
                _piece_joins_plane, _scaled_pad_mm,
            )
            exp = expected_attrs(part.named_face('Pad.top'), part)
            pad = _scaled_pad_mm(exp)
            pieces = [f for f, a in occ_pairs
                      if _piece_joins_plane(exp, a, pad)]
            assert pieces, (kind, geom, 'Pad.top cover check would be vacuous')
            got = bound['Pad.top']
            for piece in pieces:
                assert any(piece.IsSame(g) for g in got), (
                    kind, geom, 'Pad.top missed a piece')
        if (kind, geom) == ('union', 'coplanar'):
            assert retired, (kind, geom, 'retired must be non-empty')


def _assert_own_or_unbound(bound, name, own_tokens, foreign_tokens):
    """``name`` is unbound, or binds its own face and not the foreign one."""
    if name not in bound:
        return
    # Tokens are substrings of identifier used only in messages; the
    # actual check is on the bound OCC faces vs the foreign name.
    foreign = bound.get(foreign_tokens)
    if not foreign:
        return
    assert not (set(bound[name]) & set(foreign)), (
        name, foreign_tokens, 'shared OCC face')


class TestFlushNeighborStaysOwn:
    """B1 negatives on real solids. A flush neighbour must not be
    absorbed; it binds its own name or stays unbound.
    """

    def test_pad_pocket_island(self):
        part = _part('island')
        pad = _rect(part, 'Pad',
                    ((0.0, 0.0), (40.0, 0.0), (40.0, 40.0), (0.0, 40.0)),
                    8.0)
        pocket = _rect(part, 'Pocket',
                       ((10.0, 10.0), (30.0, 10.0),
                        (30.0, 30.0), (10.0, 30.0)),
                       8.0)
        island = _rect(part, 'Island',
                       ((15.0, 15.0), (25.0, 15.0),
                        (25.0, 25.0), (15.0, 25.0)),
                       8.0)
        cut = part.difference(pad, pocket, name='Cut')
        part.union(cut, island, name='Op')
        bound = _bind_active(part)
        assert 'Island.top' in bound
        pad_faces = set(bound.get('Pad.top', ()))
        isle_faces = set(bound['Island.top'])
        assert not (pad_faces & isle_faces)
        owners = {}
        for name, faces in bound.items():
            for face in faces:
                fid = id(face)
                assert fid not in owners, (owners[fid], name)
                owners[fid] = name

    def test_l_pad_notch_block(self):
        part = _part('l_notch')
        pad = _rect(part, 'Pad',
                    ((0.0, 0.0), (20.0, 0.0), (20.0, 8.0),
                     (8.0, 8.0), (8.0, 20.0), (0.0, 20.0)),
                    8.0)
        block = _rect(part, 'Block',
                      ((10.0, 10.0), (18.0, 10.0),
                       (18.0, 18.0), (10.0, 18.0)),
                      8.0)
        part.union(pad, block, name='Op')
        bound = _bind_active(part)
        assert 'Block.top' in bound
        assert not (set(bound.get('Pad.top', ())) & set(bound['Block.top']))

    def test_u_pad_free_stud(self):
        part = _part('u_stud')
        pad = _rect(part, 'Pad',
                    ((0.0, 0.0), (20.0, 0.0), (20.0, 20.0),
                     (14.0, 20.0), (14.0, 6.0), (6.0, 6.0),
                     (6.0, 20.0), (0.0, 20.0)),
                    8.0)
        stud = _rect(part, 'Stud',
                     ((8.0, 10.0), (12.0, 10.0),
                      (12.0, 16.0), (8.0, 16.0)),
                     8.0)
        part.union(pad, stud, name='Op')
        bound = _bind_active(part)
        assert 'Stud.top' in bound
        assert not (set(bound.get('Pad.top', ())) & set(bound['Stud.top']))

    def test_ring_flush_inlay(self):
        part = _part('ring')
        ring = _disc(part, 'Ring', (0.0, 0.0), 20.0, 8.0)
        hole = _disc(part, 'Hole', (0.0, 0.0), 10.0, 8.0)
        inlay = _disc(part, 'Inlay', (0.0, 0.0), 10.0, 8.0)
        cut = part.difference(ring, hole, name='Cut')
        part.union(cut, inlay, name='Op')
        bound = _bind_active(part)
        inlay_faces = bound.get('Inlay.top')
        if inlay_faces:
            assert 'Inlay.top' in bound
            ring_top = bound.get('Ring.top', ())
            assert not (set(ring_top) & set(inlay_faces))

    def test_rotated_l_pad_notch_block(self):
        import math
        t = math.radians(30.0)
        c, s = math.cos(t), math.sin(t)

        def rz(x, y):
            return (x * c - y * s, x * s + y * c)

        part = _part('l_rot')
        l_pts = [rz(*p) for p in (
            (0.0, 0.0), (20.0, 0.0), (20.0, 8.0),
            (8.0, 8.0), (8.0, 20.0), (0.0, 20.0),
        )]
        b_pts = [rz(*p) for p in (
            (10.0, 10.0), (18.0, 10.0), (18.0, 18.0), (10.0, 18.0),
        )]
        pad = _rect(part, 'Pad', tuple(l_pts), 8.0)
        block = _rect(part, 'Block', tuple(b_pts), 8.0)
        part.union(pad, block, name='Op')
        bound = _bind_active(part)
        assert 'Block.top' in bound
        assert not (set(bound.get('Pad.top', ())) & set(bound['Block.top']))

    def test_rounded_rect_island_does_not_join_pad(self):
        """Line+arc island: Island.top has no region, so Pad must not group."""
        part = _part('rounded_island')
        pad = _rect(part, 'Pad',
                    ((0.0, 0.0), (40.0, 0.0), (40.0, 40.0), (0.0, 40.0)),
                    8.0)
        pocket = _rect(part, 'Pocket',
                       ((10.0, 10.0), (30.0, 10.0),
                        (30.0, 30.0), (10.0, 30.0)),
                       8.0)

        @part.sketch(part.XY_plane, name='island_sk')
        def island_sk(s):
            r = 2 * mm
            s.line(s.point(17 * mm, 15 * mm), s.point(23 * mm, 15 * mm))
            s.arc(s.point(23 * mm, 17 * mm), r, -90 * degree, 90 * degree)
            s.line(s.point(25 * mm, 17 * mm), s.point(25 * mm, 23 * mm))
            s.arc(s.point(23 * mm, 23 * mm), r, 0 * degree, 90 * degree)
            s.line(s.point(23 * mm, 25 * mm), s.point(17 * mm, 25 * mm))
            s.arc(s.point(17 * mm, 23 * mm), r, 90 * degree, 90 * degree)
            s.line(s.point(15 * mm, 23 * mm), s.point(15 * mm, 17 * mm))
            s.arc(s.point(17 * mm, 17 * mm), r, 180 * degree, 90 * degree)
            return s

        island = part.extrude(island_sk, depth=8 * mm, name='Island')
        cut = part.difference(pad, pocket, name='Cut')
        part.union(cut, island, name='Op')
        isle_nf = part.named_face('Island.top')
        exp = expected_attrs(isle_nf, part)
        assert exp.get('kind') == 'plane'
        assert exp.get('region_polygon') is None
        assert exp.get('outer_radius') is None
        bound = _bind_active(part)
        pad_faces = set(bound.get('Pad.top', ()))
        isle_faces = bound.get('Island.top')
        if isle_faces:
            assert not (pad_faces & set(isle_faces))
        for face in pad_faces:
            for other in (isle_faces or ()):
                assert not face.IsSame(other), 'Pad.top absorbed the arc island'

    def test_revolve_cap_in_pocket_does_not_join_pad(self):
        """Revolve disc in a pocket stays off Pad.top."""
        part = _part('revolve_cap')
        pad = _rect(part, 'Pad',
                    ((-20.0, -20.0), (20.0, -20.0),
                     (20.0, 20.0), (-20.0, 20.0)),
                    8.0)
        pocket = _rect(part, 'Pocket',
                       ((-10.0, -10.0), (10.0, -10.0),
                        (10.0, 10.0), (-10.0, 10.0)),
                       8.0)

        @part.sketch(part.XZ_plane, name='boss_sk')
        def boss_sk(s):
            s.polyline([
                (1 * mm, 0 * mm), (5 * mm, 0 * mm),
                (5 * mm, 8 * mm), (1 * mm, 8 * mm),
            ])
            return s

        boss = part.revolve(boss_sk, angle=360 * degree, name='Boss')
        cut = part.difference(pad, pocket, name='Cut')
        part.union(cut, boss, name='Op')
        bound = _bind_active(part)
        pad_faces = set(bound.get('Pad.top', ()))
        from kenforma.drawing.binding.occ_attrs import occ_face_attrs
        for name, faces in bound.items():
            if not name.startswith('Boss.'):
                continue
            for face in faces:
                attrs = occ_face_attrs(face)
                if attrs.get('kind') != 'plane':
                    continue
                pt = attrs.get('point') or (0.0, 0.0, 0.0)
                if abs(pt[2] - 8.0) > 0.2:
                    continue
                for pad_f in pad_faces:
                    assert not pad_f.IsSame(face), (
                        'Pad.top absorbed the revolve cap', name)


def _retired_names(part) -> set[str]:
    return (
        _status_names(part, FaceStatus.REMOVED)
        | _status_names(part, FaceStatus.INTERIOR)
    )


def _assert_no_retired_binds(part, bound_all=None) -> None:
    retired = _retired_names(part)
    if bound_all is None:
        bound_all, _ = _bind_faces(part, part.all_named_faces())
    leaked = retired & set(bound_all)
    assert not leaked, sorted(leaked)


def _assert_pad_top_misses_island(bound, occ_pairs, xmin, xmax, ymin, ymax,
                                  z=8.0) -> None:
    """No ``Pad.top`` face lies in the island's XY footprint at ``z``.

    Membership is bbox containment, not the OCC plane ``point``. A
    pad-with-hole reports its hole/bbox centre, which sits inside a
    centred island and would make the check vacuous or inverted.

    The island box must contain at least one OCC face — otherwise the
    check would pass with no island in the solid.
    """
    island = []
    for face, attrs in occ_pairs:
        if attrs.get('kind') != 'plane':
            continue
        box = attrs.get('bbox')
        if box is None or len(box) != 6:
            continue
        x0, y0, z0, x1, y1, z1 = box
        if abs(0.5 * (z0 + z1) - z) > 0.2:
            continue
        if xmin <= x0 and x1 <= xmax and ymin <= y0 and y1 <= ymax:
            island.append(face)
    assert island, (xmin, xmax, ymin, ymax, 'island footprint is empty')
    pad_faces = bound.get('Pad.top', ())
    for pad_f in pad_faces:
        for isle in island:
            assert not pad_f.IsSame(isle), (
                'Pad.top absorbed a face in the island footprint')


def _rewrite_d_island_as_polyline_arc(part) -> None:
    """Present Island as a chord polyline plus the leftover arc.

    OCC already built the D from three lines and one arc. The binder
    on 6124a1eb reads ``_profile_points_mm`` (linear only), so a
    polyline+arc island is a chord polygon — the B4 leak.
    """
    from kenforma.drawing.binding.expected import lookup_sketch
    from kenforma.sketch._entities_curve import SketchPolyline

    sk_node = lookup_sketch(part, 'island_sk')
    sk = sk_node.params.get('sketch') if sk_node is not None else None
    assert sk is not None
    sk._lines.clear()
    chord = SketchPolyline(
        [(0.005, 0.015), (0.015, 0.015), (0.015, 0.025), (0.005, 0.025)],
        name='island_chord',
        registry=sk._registry,
        units=sk._units,
    )
    sk._polylines['island_chord'] = chord
    assert sk._arcs, 'D island must keep the bulge arc'


def _bind_faces_after_predict_rewrite(part, named, rewrite):
    """Evaluate the solid, then rewrite the sketch the predictor reads."""
    from OCC.Core.TopAbs import TopAbs_FACE
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopoDS import topods

    shape, _ = FeatureEvaluator(part).evaluate()
    faces, walk = [], TopExp_Explorer(shape, TopAbs_FACE)
    while walk.More():
        faces.append(topods.Face(walk.Current()))
        walk.Next()
    occ_pairs = [(f, occ_face_attrs(f)) for f in faces]
    groups = seam_split_groups(faces)
    rewrite()
    predicted = [(nf, expected_attrs(nf, part)) for nf in named]
    assignments = assign_matches_multi(predicted, occ_pairs, groups=groups)
    return {n.identifier: occ for n, occ in assignments.items()}, occ_pairs


class TestRound4ArcRegionAndRetiredSpan:
    """KR-B B4/B5/B6 at comment 5890468617. Head-vs-main wrong binds."""

    def test_b4_polyline_arc_d_island_is_not_pad_top(self):
        """Polyline+arc D: chord region must not pull the bulge into Pad.top."""
        part = _part('d_island')
        _rect(part, 'Pad',
              ((0.0, 0.0), (40.0, 0.0), (40.0, 40.0), (0.0, 40.0)),
              8.0)
        # Through-cut, not a named Pocket body: Pocket.top would be a
        # tighter ACTIVE peer and hide the Pad.top absorb KR-B named.
        top = part.offset_plane(part.XY_plane, offset=8 * mm, name='cut_plane')

        @part.sketch(top, name='hole_sk')
        def hole_sk(s):
            s.polyline([
                (3 * mm, 13 * mm), (22 * mm, 13 * mm),
                (22 * mm, 27 * mm), (3 * mm, 27 * mm),
            ])
            return s

        part.cut_extrude(hole_sk, depth=8 * mm, name='Hole')

        @part.sketch(part.XY_plane, name='island_sk')
        def island_sk(s):
            # Closed D: three lines + semicircle bulge to x=20.
            a = s.point(5 * mm, 15 * mm)
            b = s.point(15 * mm, 15 * mm)
            c = s.point(15 * mm, 25 * mm)
            d = s.point(5 * mm, 25 * mm)
            s.line(a, b)
            s.line(c, d)
            s.line(d, a)
            s.arc(s.point(15 * mm, 20 * mm), 5 * mm,
                  -90 * degree, 180 * degree)
            return s

        part.extrude(island_sk, depth=8 * mm, name='Island')
        bound, occ_pairs = _bind_faces_after_predict_rewrite(
            part, part.all_named_faces(),
            lambda: _rewrite_d_island_as_polyline_arc(part),
        )
        _assert_pad_top_misses_island(bound, occ_pairs, 4.0, 21.0, 14.0, 26.0)
        _assert_no_retired_binds(part, bound)

    def test_b5_all_arc_island_is_not_pad_top(self):
        """All-arc island: centre must not fall back to the sketch origin."""
        part = _part('arc_island')
        # Origin (0, 0) sits outside the pad so a (0, 0) anchor misses
        # the no-region-peer guard (KR-B B5 case i).
        _rect(part, 'Pad',
              ((20.0, 20.0), (60.0, 20.0),
               (60.0, 60.0), (20.0, 60.0)),
              8.0)
        top = part.offset_plane(part.XY_plane, offset=8 * mm, name='cut_plane')

        @part.sketch(top, name='hole_sk')
        def hole_sk(s):
            s.polyline([
                (33 * mm, 33 * mm), (47 * mm, 33 * mm),
                (47 * mm, 47 * mm), (33 * mm, 47 * mm),
            ])
            return s

        part.cut_extrude(hole_sk, depth=8 * mm, name='Hole')

        @part.sketch(part.XY_plane, name='island_sk')
        def island_sk(s):
            c = s.point(40 * mm, 40 * mm)
            s.arc(c, 5 * mm, 0 * degree, 180 * degree)
            s.arc(c, 5 * mm, 180 * degree, 180 * degree)
            return s

        part.extrude(island_sk, depth=8 * mm, name='Island')
        bound, occ_pairs = _bind_faces(part, part.named_faces())
        _assert_pad_top_misses_island(bound, occ_pairs, 34.0, 46.0, 34.0, 46.0)
        _assert_no_retired_binds(part)

    def test_b6_l_pad_retired_boss_does_not_bind(self):
        """L-pad + inner piece: span must not leak INTERIOR Boss.bottom."""
        part = _part('l_retired')
        pad = _rect(part, 'Pad',
                    ((0.0, 0.0), (20.0, 0.0), (20.0, 8.0),
                     (8.0, 8.0), (8.0, 20.0), (0.0, 20.0)),
                    8.0)
        island = _rect(part, 'Island',
                       ((10.0, 10.0), (18.0, 10.0),
                        (18.0, 18.0), (10.0, 18.0)),
                       8.0)
        part.union(pad, island, name='Op')
        pad_nf = part.named_face('Pad.top')
        isle_nf = part.named_face('Island.top')

        class _Retired:
            identifier = 'Boss.bottom'
            status = FaceStatus.INTERIOR

            def __hash__(self):
                return hash(self.identifier)

        retired = _Retired()
        from OCC.Core.TopAbs import TopAbs_FACE
        from OCC.Core.TopExp import TopExp_Explorer
        from OCC.Core.TopoDS import topods

        shape, _ = FeatureEvaluator(part).evaluate()
        faces, walk = [], TopExp_Explorer(shape, TopAbs_FACE)
        while walk.More():
            faces.append(topods.Face(walk.Current()))
            walk.Next()
        occ_pairs = [(f, occ_face_attrs(f)) for f in faces]
        leak = assign_matches_multi(
            [(pad_nf, expected_attrs(pad_nf, part)),
             (retired, expected_attrs(isle_nf, part))],
            occ_pairs, groups=seam_split_groups(faces),
        )
        bound = {n.identifier: occ for n, occ in leak.items()}
        assert retired not in leak, 'retired Boss.bottom bound an OCC face'
        _assert_pad_top_misses_island(bound, occ_pairs, 9.0, 19.0, 9.0, 19.0)


def _arc_plate_and_block(radius: float):
    """40×20 lines+arc plate and a coplanar block 10 mm in −Y."""
    import math

    part = _part(f'plate_r{int(radius)}')
    half = 20.0
    cy = 20.0 - math.sqrt(radius * radius - half * half)
    cx = 20.0
    start_deg = math.degrees(math.atan2(20.0 - cy, 40.0 - cx))
    end_deg = math.degrees(math.atan2(20.0 - cy, 0.0 - cx))
    sweep_deg = end_deg - start_deg

    @part.sketch(part.XY_plane, name='plate_sk')
    def plate_sk(s):
        a = s.point(0 * mm, 0 * mm)
        b = s.point(40 * mm, 0 * mm)
        c = s.point(40 * mm, 20 * mm)
        d = s.point(0 * mm, 20 * mm)
        s.line(a, b)
        s.line(b, c)
        s.line(d, a)
        s.arc(s.point(cx * mm, cy * mm), radius * mm,
              start_deg * degree, sweep_deg * degree)
        return s

    part.extrude(plate_sk, depth=8 * mm, name='Plate')
    _rect(part, 'Block',
          ((0.0, -30.0), (40.0, -30.0), (40.0, -10.0), (0.0, -10.0)),
          8.0)
    return part


def _assert_plate_top_misses_block(bound, occ_pairs) -> None:
    """``Plate.top`` binds the plate face and never the block."""
    block = []
    plate = []
    for face, attrs in occ_pairs:
        if attrs.get('kind') != 'plane':
            continue
        box = attrs.get('bbox')
        if box is None or len(box) != 6:
            continue
        x0, y0, z0, x1, y1, z1 = box
        if abs(0.5 * (z0 + z1) - 8.0) > 0.2:
            continue
        if -1.0 <= x0 and x1 <= 41.0 and -31.0 <= y0 and y1 <= -9.0:
            block.append(face)
        if -1.0 <= x0 and x1 <= 41.0 and -1.0 <= y0 and y1 <= 22.0:
            plate.append(face)
    assert block, 'block footprint is empty'
    assert plate, 'plate footprint is empty'
    plate_faces = bound.get('Plate.top')
    assert plate_faces, 'Plate.top unbound'
    for pf in plate_faces:
        for bf in block:
            assert not pf.IsSame(bf), 'Plate.top bound the block'
        assert any(pf.IsSame(pl) for pl in plate), (
            'Plate.top bound a face outside the plate footprint')


class TestB7ShallowArcPlateAnchor:
    """KR-B B7 at comment 5891945397. Large-R arc must not drag the cap off."""

    @pytest.mark.parametrize('radius', [200.0, 300.0])
    def test_plate_top_binds_the_plate_not_the_block(self, radius):
        part = _arc_plate_and_block(radius)
        bound, occ_pairs = _bind_faces(part, part.named_faces())
        _assert_plate_top_misses_block(bound, occ_pairs)
