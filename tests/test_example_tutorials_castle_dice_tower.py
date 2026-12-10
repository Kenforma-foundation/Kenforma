"""
tests/test_example_tutorials_castle_dice_tower.py
=================================================
Examples-seat dense rebuild host: ``castle_dice_tower``.

The examples sweep already asserts the file builds. This sibling
pins the specification the file claims — one connected solid,
independent masonry joints, ramps that cross the bore, the named
faces — so a rewrite that patterns the joints, shells the tube,
or drops a baffle cannot stay green. Aluminum on the part is a
stand-in; the file says so.

OpenCASCADE counts (one solid, face/edge totals) are checked when
pythonocc is importable. The feature-tree pins do not need it.
"""

from __future__ import annotations

import math
from pathlib import Path

import pytest

from kenforma.geometry.face import FaceStatus
from kenforma.runner import KenformaRunner


EXAMPLES = Path(__file__).parent.parent / 'examples'

#: Geometry-changing nodes. Sketches are not in this count.
#: 11 extrude + 158 cut_extrude + 6 hollow revolve + fillet + chamfer.
AUTHORED_FEATURE_COUNT = 177

#: Aliases are the contract. Generated identifiers stay valid.
#: The arch is five tunnel walls. ``Exit.wall_2`` is a haunch.
NAMED_FACES = {
    'tray_floor':         'Tray.top',
    'tower_outer':        'Tower.lateral',
    'chute_inner':        'Bore.wall',
    'chute_floor':        'ChuteFloor.side_2',
    'exit_sill':          'Exit.wall_0',
    'exit_jamb_right':    'Exit.wall_1',
    'exit_haunch_right':  'Exit.wall_2',
    'exit_haunch_left':   'Exit.wall_3',
    'exit_jamb_left':     'Exit.wall_4',
    'baffle_0':           'Baffle_0.side_1',
    'baffle_1':           'Baffle_1.side_1',
    'baffle_2':           'Baffle_2.side_1',
    'baffle_3':           'Baffle_3.side_1',
    'shelf_0':            'Shelf_0.side_1',
    'shelf_1':            'Shelf_1.side_1',
    'shelf_2':            'Shelf_2.side_1',
    'shelf_3':            'Shelf_3.side_1',
}


def _run():
    result = KenformaRunner().run(str(EXAMPLES / 'castle_dice_tower.kenforma'))
    assert result.errors == [], result.errors
    assert result.part is not None
    return result


def _geom(part):
    return [n for n in part._features if n.kind != 'sketch']


class TestCastleDiceTowerIsOneDensePart:

    def test_the_authored_count_is_177_independent_features(self):
        part = _run().part
        nodes = _geom(part)
        kinds = [n.kind for n in nodes]
        assert len(nodes) == AUTHORED_FEATURE_COUNT
        assert kinds.count('extrude') == 11
        assert kinds.count('cut_extrude') == 158
        assert kinds.count('revolve') == 6
        assert kinds.count('fillet') == 1
        assert kinds.count('chamfer') == 1
        assert not any(k in ('shell', 'import_step', 'pattern_linear',
                             'pattern_circular', 'mirror') for k in kinds)
        # Joints are separate cuts, not one patterned feature.
        joints = [n for n in nodes if n.name.startswith('Joint_')]
        assert len(joints) == 7 * 16
        assert len({n.name for n in joints}) == 112
        assert all(n.kind == 'cut_extrude' for n in joints)

    def test_the_tube_is_an_outer_extrude_and_an_inner_cut(self):
        part = _run().part
        tower = part.get_feature('Tower')
        bore = part.get_feature('Bore')
        assert tower.kind == 'extrude'
        assert bore.kind == 'cut_extrude'
        assert tower.params['depth_si'] == pytest.approx(0.220)
        assert bore.params['depth_si'] == pytest.approx(0.215)
        tower_sk = part.get_feature('tower_profile').params['sketch']
        bore_sk = part.get_feature('bore_profile').params['sketch']
        assert next(iter(tower_sk._circles.values())).radius == pytest.approx(0.048)
        assert next(iter(bore_sk._circles.values())).radius == pytest.approx(0.041)

    def test_the_tray_is_156_by_138_by_5_toward_minus_y(self):
        part = _run().part
        tray = part.get_feature('Tray')
        assert tray.kind == 'extrude'
        assert tray.params['depth_si'] == pytest.approx(0.005)
        pts = next(iter(
            part.get_feature('tray_profile').params['sketch']._polylines.values()
        )).points_si
        xs = [p[0] for p in pts]
        ys = [p[1] for p in pts]
        assert max(xs) - min(xs) == pytest.approx(0.156)
        assert max(ys) - min(ys) == pytest.approx(0.138)
        # The slab hangs off the origin toward −Y.
        assert min(ys) < -0.05 < max(ys)

    def test_the_exit_is_a_pointed_38_by_43_opening(self):
        part = _run().part
        exit_cut = part.get_feature('Exit')
        assert exit_cut.kind == 'cut_extrude'
        pts = next(iter(
            part.get_feature('exit_profile').params['sketch']._polylines.values()
        )).points_si
        assert len(pts) == 5
        xs = [p[0] for p in pts]
        ys = [p[1] for p in pts]
        assert max(xs) - min(xs) == pytest.approx(0.038)
        assert max(ys) - min(ys) == pytest.approx(0.043)
        # The apex is a single top vertex, not a flat lintel.
        top = max(ys)
        assert sum(1 for y in ys if abs(y - top) < 1e-9) == 1

    def test_four_baffles_alternate_between_45_and_50_degrees(self):
        part = _run().part
        for index, expect in ((0, 47.0), (1, 45.0), (2, 50.0), (3, 46.0)):
            node = part.get_feature(f'Baffle_{index}')
            assert node.kind == 'extrude'
            pts = next(iter(
                part.get_feature(f'baffle_{index}_profile')
                .params['sketch']._polylines.values()
            )).points_si
            assert len(pts) == 3
            # side_1 is the ramp: the longest edge, not a leg.
            a, b = pts[1], pts[2]
            run = abs(b[0] - a[0])
            rise = abs(b[1] - a[1])
            # 52 mm across the bore, from the wall past the centre.
            assert run == pytest.approx(0.052, abs=1e-6)
            angle = math.degrees(math.atan2(rise, run))
            assert angle == pytest.approx(expect, abs=0.05)
            assert 45.0 - 1e-9 <= angle <= 50.0 + 1e-9
        # Alternating wall: +Y, −Y, +X, −X. The vertical leg sits
        # 1 mm outside the 41 mm bore.
        walls = []
        for index in range(4):
            pts = next(iter(
                part.get_feature(f'baffle_{index}_profile')
                .params['sketch']._polylines.values()
            )).points_si
            # The two points that share an axial coordinate are the leg.
            leg = [p for p in pts if sum(
                1 for q in pts if abs(q[0] - p[0]) < 1e-9
            ) == 2]
            assert leg
            walls.append(leg[0][0])
        assert walls[0] == pytest.approx(0.042)
        assert walls[1] == pytest.approx(-0.042)
        assert walls[2] == pytest.approx(0.042)
        assert walls[3] == pytest.approx(-0.042)
        # Each shelf is the same slope, cut off inboard. side_1 is
        # the ramp: point 1 to point 2, not the vertical slice.
        for index, expect in ((0, 47.0), (1, 45.0), (2, 50.0), (3, 46.0)):
            pts = next(iter(
                part.get_feature(f'shelf_{index}_profile')
                .params['sketch']._polylines.values()
            )).points_si
            shared = pts[1] if index % 2 == 0 else pts[2]
            assert abs(pts[0][0] - shared[0]) < 1e-9
            run = abs(pts[2][0] - pts[1][0])
            rise = abs(pts[2][1] - pts[1][1])
            assert run > 0.020
            angle = math.degrees(math.atan2(rise, run))
            assert angle == pytest.approx(expect, abs=0.05)

    def test_mortar_grooves_are_six_hollow_revolves(self):
        part = _run().part
        grooves = [part.get_feature(f'Groove_{i}') for i in range(6)]
        assert all(g.kind == 'revolve' and g.params.get('hollow') for g in grooves)
        assert len({g.name for g in grooves}) == 6
        source = (EXAMPLES / 'castle_dice_tower.kenforma').read_text(
            encoding='utf-8')
        # One call site, six features: the loop is range(N_COURSES - 1).
        assert 'part.cut_revolve(' in source

    def test_fillet_then_chamfer_then_the_features_past_those_seams(self):
        """The base fillet is the tray's own next feature.

        Once the tower sits on the same plane and inside the slab,
        the matcher cannot separate the two bottoms. The inlet
        chamfer stays immediately before the groups the viewport
        cannot show clear of that seam: XZ/YZ baffles, unbounded
        mortar revolves, and the crenels that cut the rim.
        """
        part = _run().part
        names = [n.name for n in _geom(part)]
        assert names[:3] == ['Tray', 'BaseFillet', 'Tower']
        chamfer_at = names.index('InletChamfer')
        assert names[chamfer_at + 1:] == [
            *[name
              for i in range(4)
              for name in (f'Baffle_{i}', f'Shelf_{i}')],
            'ChuteFloor',
            *[f'Groove_{i}' for i in range(6)],
            *[f'Crenel_{i}' for i in range(16)],
        ]
        fillet = part.get_feature('BaseFillet')
        chamfer = part.get_feature('InletChamfer')
        assert fillet.params.get('radius_si') == pytest.approx(0.0015)
        assert fillet.params.get('selector') == 'Tray.bottom'
        assert chamfer.params.get('distance_si') == pytest.approx(0.001)
        assert chamfer.params.get('selector') == 'Tower.top'
        assert chamfer.params.get('later_features_ok') is True
        assert fillet.params.get('later_features_ok') is not True

    def test_the_baffles_are_inserts_and_the_fillet_misses_them(self):
        """The wedges have to be added into an existing cavity, or the
        bore would erase them. They meet the bore wall; they are not a
        plug sitting inside it.

        The tray fillet is followed by the tower, which stays 3 mm
        inside the 1.5 mm arc, and by nothing else that meets the
        bottom seam. The inlet chamfer is followed by the crenels,
        which cut the rim; ``later_features_ok`` is set on that
        chamfer, so the checker does not warn.

        Baffle 0 sits above the arrow slits, so there is no box warning
        against Slit_2 and Splay_2. See
        test_the_ramps_do_not_plug_the_arrow_slits.
        """
        result = _run()
        warnings = [w for w in result.warnings if 'Build order:' in w]
        assert warnings == []

    def test_no_face_is_retired(self):
        """Propagation's removed-face table does not gain a row.

        The bore leaves an annular rim, and the joint cuts are
        polygons, so the circular-cut consumption rule does not
        fire. A later edit that does retire a face has to update
        ``test_propagation_consumed_faces`` as well as this pin.
        """
        part = _run().part
        removed = [f.identifier for f in part._face_registry.all_faces()
                   if f.status is FaceStatus.REMOVED]
        assert removed == []


class TestCastleDiceTowerNamesTheBenchmarkFaces:

    def test_the_taught_faces_exist_under_both_spellings(self):
        part = _run().part
        for alias, identifier in NAMED_FACES.items():
            assert part.named_face(identifier), identifier
            assert part.named_face(alias).identifier == identifier

    def test_the_taught_names_are_distinct_faces(self):
        part = _run().part
        ids = {part.named_face(alias).identifier for alias in NAMED_FACES}
        assert ids == set(NAMED_FACES.values())
        assert len(ids) == len(NAMED_FACES)

    def test_exit_walls_match_the_arch_edges(self):
        """wall_0 is the sill, wall_1 and wall_4 the jambs, wall_2 and
        wall_3 the haunches. The old ``exit_arch`` alias sat on wall_2.
        """
        part = _run().part
        pts = next(iter(
            part.get_feature('exit_profile').params['sketch']._polylines.values()
        )).points_si
        edges = [(pts[i], pts[(i + 1) % len(pts)]) for i in range(len(pts))]

        def _dz(edge):
            return abs(edge[1][1] - edge[0][1])

        def _dx(edge):
            return abs(edge[1][0] - edge[0][0])

        # Sill: horizontal, at the tray top.
        assert _dz(edges[0]) < 1e-9
        assert edges[0][0][1] == pytest.approx(0.005)
        # Jambs: vertical.
        assert _dx(edges[1]) < 1e-9
        assert _dx(edges[4]) < 1e-9
        # Haunches: both rise, and they meet at one apex.
        assert _dz(edges[2]) > 0.010
        assert _dz(edges[3]) > 0.010
        assert abs(edges[2][1][0]) < 1e-9 or abs(edges[2][0][0]) < 1e-9
        assert 'exit_arch' not in NAMED_FACES


class TestCastleDiceTowerChute:

    def _profiles(self, part):
        out = []
        for index in range(4):
            pts = next(iter(
                part.get_feature(f'baffle_{index}_profile')
                .params['sketch']._polylines.values()
            )).points_si
            node = part.get_feature(f'Baffle_{index}')
            sketch = part.get_feature(f'baffle_{index}_profile')
            out.append((pts, node, sketch))
        return out

    def _footprint(self, pts, node, sketch):
        """Plan rectangle of one prismatic ramp, in metres."""
        along = [p[0] for p in pts]
        start = sketch.params['plane_offset']
        depth = node.params['depth_si']
        cross0, cross1 = start, start + depth
        lo, hi = min(along), max(along)
        if node.params['direction'] == '+X':
            return (cross0, cross1, lo, hi)
        return (lo, hi, cross0, cross1)

    def _shelves(self, part):
        out = []
        for index in range(4):
            pts = next(iter(
                part.get_feature(f'shelf_{index}_profile')
                .params['sketch']._polylines.values()
            )).points_si
            node = part.get_feature(f'Shelf_{index}')
            sketch = part.get_feature(f'shelf_{index}_profile')
            out.append((pts, node, sketch))
        return out

    def test_consecutive_ramps_overlap_and_cover_the_centre(self):
        part = _run().part
        feet = [self._footprint(*row) for row in self._profiles(part)]
        for index in range(3):
            a, b = feet[index], feet[index + 1]
            x0, x1 = max(a[0], b[0]), min(a[1], b[1])
            y0, y1 = max(a[2], b[2]), min(a[3], b[3])
            assert x1 - x0 > 0.004
            assert y1 - y0 > 0.004
        # 52 mm run: the knife is 10 mm past the centre, so a
        # centred 16 mm cube (±8 mm) sits 2 mm inside every ramp
        # along the slope. It is not tangent to the knife.
        for pts, node, _sketch in self._profiles(part):
            along = [p[0] for p in pts]
            assert min(along) <= -0.010 + 1e-9
            assert max(along) >= 0.010 - 1e-9
            assert max(along) - min(along) == pytest.approx(0.052, abs=1e-6)
            assert node.params['depth_si'] > 0
        # Shelves contain that square. Baffle 1's +X edge and
        # baffle 2's +Y edge stay on the leg limits (+8 mm, +9 mm),
        # so those sides are flush with the square rather than
        # past it. Past them the next ramp's high side meets the shelf.
        for foot in (self._footprint(*row) for row in self._shelves(part)):
            assert foot[0] <= -0.008 + 1e-9
            assert foot[1] >= 0.008 - 1e-9
            assert foot[2] <= -0.008 + 1e-9
            assert foot[3] >= 0.008 - 1e-9

    def test_every_16_mm_square_inside_r_33_hits_a_shelf(self):
        """The open shaft was the plan area a die could fall through.

        A 1 mm grid of centres with r ≤ 33 mm, each the centre of a
        16 mm square, all meet a shelf. The old misses at (17, −23)
        and (21, 19) are in that grid. Shelves run out to the Ø82
        chord, so a centre about 12 mm inside the wall still hits.
        """
        part = _run().part
        feet = [self._footprint(*row) for row in self._shelves(part)]
        half = 0.008
        limit = 0.033 ** 2
        seen = 0
        for ix in range(-33, 34):
            for iy in range(-33, 34):
                cx = ix / 1000.0
                cy = iy / 1000.0
                if cx * cx + cy * cy > limit:
                    continue
                seen += 1
                square = (cx - half, cx + half, cy - half, cy + half)
                assert any(
                    square[0] <= foot[1] and square[1] >= foot[0]
                    and square[2] <= foot[3] and square[3] >= foot[2]
                    for foot in feet
                ), (ix, iy)
        assert seen == 3409

    def test_the_tightest_air_gap_between_ramps_is_24_mm(self):
        """Underside of ramp N stays at least 24 mm above the face of
        ramp N+1 wherever their footprints overlap. The minimum is the
        vertical air over that overlap. It does not claim a tumbling
        cube clears the gap.
        """
        part = _run().part
        by_index = {index: [] for index in range(4)}
        for index, row in enumerate(self._profiles(part)):
            by_index[index].append(row)
        for index, row in enumerate(self._shelves(part)):
            by_index[index].append(row)

        def _edge_z(p, q, coord):
            span = q[0] - p[0]
            t = (coord - p[0]) / span
            return p[1] + t * (q[1] - p[1])

        def _surface(pts, coord, *, underside):
            # The tip is the axial coordinate that appears once.
            counts = {}
            for point in pts:
                counts[point[0]] = counts.get(point[0], 0) + 1
            tip_x = next(x for x, n in counts.items() if n == 1)
            tip = next(p for p in pts if p[0] == tip_x)
            wall = [p for p in pts if p[0] != tip_x]
            end = min(wall, key=lambda p: p[1]) if underside else max(
                wall, key=lambda p: p[1])
            return _edge_z(end, tip, coord)

        worst = None
        for index in range(3):
            for up in by_index[index]:
                for lo in by_index[index + 1]:
                    upper = self._footprint(*up)
                    lower = self._footprint(*lo)
                    up_pts = up[0]
                    lo_pts = lo[0]
                    up_x = up[1].params['direction'] == '+Y'
                    lo_x = lo[1].params['direction'] == '+Y'
                    x0, x1 = max(upper[0], lower[0]), min(upper[1], lower[1])
                    y0, y1 = max(upper[2], lower[2]), min(upper[3], lower[3])
                    if x1 - x0 <= 0 or y1 - y0 <= 0:
                        continue
                    step = 0.002
                    x = x0
                    while x <= x1 + 1e-12:
                        y = y0
                        while y <= y1 + 1e-12:
                            uz = _surface(
                                up_pts, x if up_x else y, underside=True)
                            lz = _surface(
                                lo_pts, x if lo_x else y, underside=False)
                            gap = uz - lz
                            if worst is None or gap < worst:
                                worst = gap
                            y += step
                        x += step
        assert worst == pytest.approx(0.024, abs=0.0005)
        assert worst >= 0.024 - 1e-6

    def test_the_floor_slopes_from_the_lowest_ramp_to_the_sill(self):
        part = _run().part
        pts = next(iter(
            part.get_feature('chute_floor_profile')
            .params['sketch']._polylines.values()
        )).points_si
        assert len(pts) == 4
        # (y, z) on a YZ sketch. side_2 is the slope: lip to sill.
        sill = min(pts, key=lambda p: p[0])
        lip = min(
            (p for p in pts if p[1] > sill[1] + 0.010),
            key=lambda p: p[0],
        )
        assert sill[1] == pytest.approx(0.005)
        assert sill[0] == pytest.approx(-0.034)
        # 4 mm under baffle 3's knife (z = 22 mm). Sill unchanged.
        assert lip[1] == pytest.approx(0.018)
        assert lip[0] == pytest.approx(0.012)
        run = lip[0] - sill[0]
        rise = lip[1] - sill[1]
        angle = math.degrees(math.atan2(rise, run))
        # atan(13/46) ≈ 15.8°. The plateau beyond the lip stays at
        # the lip height, so it does not climb into the shelf.
        assert angle == pytest.approx(15.78, abs=0.05)
        assert max(p[1] for p in pts) == pytest.approx(0.018)
        assert part.named_face('chute_floor').identifier == 'ChuteFloor.side_2'

    def test_the_hood_follows_the_haunch_slope(self):
        part = _run().part
        pts = next(iter(
            part.get_feature('Reveal_hood_profile')
            .params['sketch']._polylines.values()
        )).points_si
        assert len(pts) == 6
        # Outer edge and inner edge, right-hand side, same slope as
        # the arch haunch (17 mm over 19 mm).
        haunch = 17.0 / 19.0
        outer = abs((pts[1][1] - pts[0][1]) / (pts[1][0] - pts[0][0]))
        inner = abs((pts[2][1] - pts[3][1]) / (pts[2][0] - pts[3][0]))
        assert outer == pytest.approx(haunch, abs=1e-6)
        assert inner == pytest.approx(haunch, abs=1e-6)
        # The inner apex sits above the arch apex (z = 48 mm).
        apex_z = max(p[1] for p in pts if abs(p[0]) < 1e-9)
        inner_apex = min(p[1] for p in pts if abs(p[0]) < 1e-9)
        assert inner_apex > 0.048
        assert apex_z > inner_apex

    def test_the_ramps_do_not_plug_the_arrow_slits(self):
        """Sample each slit, splay, and frame. None of those quads
        land inside a ramp or a shelf. Baffle 2 stays clear of the
        110° slit: its leg stops at y = +9 mm, and the shelf stays
        inside the 39.5 mm slit cylinder.
        """
        part = _run().part
        rows = list(self._profiles(part)) + list(self._shelves(part))

        def _inside(pts, span, direction, x, y, z):
            counts = {}
            for point in pts:
                counts[point[0]] = counts.get(point[0], 0) + 1
            tip_x = next(c for c, n in counts.items() if n == 1)
            tip = next(p for p in pts if p[0] == tip_x)
            wall = [p for p in pts if p[0] != tip_x]
            lo_w = min(wall, key=lambda p: p[1])
            hi_w = max(wall, key=lambda p: p[1])

            def _z_at(a, b, coord):
                t = (coord - a[0]) / (b[0] - a[0])
                if t < -1e-9 or t > 1 + 1e-9:
                    return None
                return a[1] + t * (b[1] - a[1])

            if direction == '+X':
                if not (span[0] - 1e-9 <= x <= span[1] + 1e-9):
                    return False
                coord = y
            else:
                if not (span[0] - 1e-9 <= y <= span[1] + 1e-9):
                    return False
                coord = x
            z_hi = _z_at(hi_w, tip, coord)
            z_lo = _z_at(lo_w, tip, coord)
            if z_hi is None or z_lo is None:
                return False
            return (z_lo - 1e-6) <= z <= (z_hi + 1e-6)

        windows = (20.0, 65.0, 110.0, 155.0, 200.0, 245.0, 290.0, 335.0)
        bands = (
            (105.5, 138.5, 3.0, 47.1, 48.8),
            (106.5, 137.5, 3.6, 40.0, 45.5),
            (108.0, 136.0, 2.1, 39.5, 49.0),
        )
        baffles = []
        for pts, node, sketch in rows:
            start = sketch.params['plane_offset'] * 1000.0
            depth = node.params['depth_si'] * 1000.0
            baffles.append((
                [(p[0] * 1000.0, p[1] * 1000.0) for p in pts],
                (start, start + depth),
                node.params['direction'],
            ))
        step = 1.2
        for theta in windows:
            th = math.radians(theta)
            ur = (math.cos(th), math.sin(th))
            ut = (-math.sin(th), math.cos(th))
            for z0, z1, half, r0, r1 in bands:
                r = r0
                while r <= r1 + 1e-9:
                    w = -half
                    while w <= half + 1e-9:
                        x = r * ur[0] + w * ut[0]
                        y = r * ur[1] + w * ut[1]
                        z = z0
                        while z <= z1 + 1e-9:
                            for pts, span, direction in baffles:
                                assert not _inside(
                                    pts, span, direction, x, y, z
                                ), (theta, x, y, z)
                            z += step
                        w += step
                    r += step

    def test_the_header_matches_the_tree_and_the_material_note(self):
        part = _run().part
        source = (EXAMPLES / 'castle_dice_tower.kenforma').read_text(
            encoding='utf-8')
        assert f'HONEST_FEATURE_COUNT: {len(part.features)}' in source
        assert f'Geometry-changing features: {AUTHORED_FEATURE_COUNT}' in source
        assert len(_geom(part)) == AUTHORED_FEATURE_COUNT
        assert 'stand-in' in source
        assert 'tumble off four wedge baffles' not in source
        assert 'clears a 16 mm cube' not in source
        assert 'Rebuild-host' in source


class TestCastleDiceTowerIsOneConnectedSolid:

    def test_occ_builds_one_solid(self):
        pytest.importorskip('OCC.Core', reason='needs the OCC evaluator')
        from OCC.Core.BRepGProp import brepgprop
        from OCC.Core.GProp import GProp_GProps
        from OCC.Core.TopAbs import TopAbs_EDGE, TopAbs_FACE, TopAbs_SOLID
        from OCC.Core.TopExp import TopExp_Explorer
        from OCC.Core.TopTools import TopTools_IndexedMapOfShape

        from kenforma.export.step import FeatureEvaluator

        part = _run().part
        evaluator = FeatureEvaluator(part)
        _compound, shapes = evaluator.evaluate()
        assert evaluator.warnings == [], evaluator.warnings
        assert len(shapes) == 1

        solid = shapes[0]

        def _count(kind):
            seen = TopTools_IndexedMapOfShape()
            walk = TopExp_Explorer(solid, kind)
            while walk.More():
                seen.Add(walk.Current())
                walk.Next()
            return seen.Size()

        assert _count(TopAbs_SOLID) == 1
        assert _count(TopAbs_FACE) > 100
        assert _count(TopAbs_EDGE) > _count(TopAbs_FACE)
        props = GProp_GProps()
        brepgprop.VolumeProperties(solid, props)
        # Tray + tube minus the bore is a few hundred cm³. An
        # uncut billet or an empty result falls outside this.
        assert 2.0e5 < props.Mass() < 8.0e5
