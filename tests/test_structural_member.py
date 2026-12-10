"""Part.structural_member and kenforma.part.weldments (weldments slice 1).

Pure-Python tests pin the profile table, the leg frames, the mitre /
butt member lengths and every refusal. The ``occ`` tests build real
solids: a mitred or butted tube frame's volume must equal section area
x centreline length (mitre) or x the summed member lengths (butt), and
the solid's bounding box must match the cut list's tip-to-tip lengths.
"""

import math

import pytest

from kenforma.part import Material, Part
from kenforma.units import UnitSystem, degree, mm
from kenforma.part.weldments import (
    MEMBER_KEY, CutListRow, StructuralProfile, butt_members, cut_list,
    leg_frames, member_lengths, structural_profile, structural_profiles,
)

# Three legs, two 90 degree corners, not in one plane.
L3 = [(0.0, 0.0, 0.0), (0.0, 0.0, 0.3), (0.4, 0.0, 0.3), (0.4, 0.5, 0.3)]
L2 = L3[:3]
# First leg along +X, then +Z (not the +Z-then-+X of L2/L3).
X_THEN_Z = [(0.0, 0.0, 0.0), (0.3, 0.0, 0.0), (0.3, 0.0, 0.3)]
# Planar 120 deg included corner: two 300 mm legs, 60 deg turn.
_CORNER_120 = [
    (0.0, 0.0, 0.0), (0.3, 0.0, 0.0),
    (0.45, 0.3 * math.sin(math.radians(60)), 0.0),
]
# Four-leg rectangle in XY plus a rise.
_LEGS4 = [
    (0.0, 0.0, 0.0), (0.4, 0.0, 0.0), (0.4, 0.3, 0.0),
    (0.0, 0.3, 0.0), (0.0, 0.3, 0.2),
]


def _tilted_off_x(deg, leg=0.3):
    """Two 90 deg legs; the first is ``deg`` off world +X in XY."""
    t = math.radians(deg)
    p1 = (leg * math.cos(t), leg * math.sin(t), 0.0)
    return [(0.0, 0.0, 0.0), p1, (p1[0], p1[1], p1[2] + leg)]


def _part():
    return Part(name='w', material=Material.steel(),
                units=UnitSystem(length=mm, angle=degree))


def _q(points_si):
    return [tuple(c * 1000.0 * mm for c in p) for p in points_si]


def _names(part):
    return [f.name for f in part.features]


def _close(a, b, tol=1e-12):
    return len(a) == len(b) and all(
        abs(x - y) <= tol for x, y in zip(a, b))


class TestProfileTable:
    def test_kinds_and_sizes(self):
        assert structural_profiles() == {
            'square_tube': ['40x40x3', '50x50x4', '60x60x4'],
            'rect_tube': ['60x40x3', '80x40x4', '100x50x4'],
            'angle': ['40x40x4', '50x50x5', '60x60x6'],
        }

    def test_lookup_is_si(self):
        p = structural_profile('rect_tube', '80x40x4')
        assert p == StructuralProfile('rect_tube', '80x40x4', 0.08, 0.04,
                                      0.004)
        assert p.hollow and p.designation == 'rect_tube 80x40x4'
        assert not structural_profile('angle', '40x40x4').hollow

    def test_unknown_kind_and_size_refused(self):
        with pytest.raises(ValueError, match="unknown kind 'channel'"):
            structural_profile('channel', '100x50x5')
        with pytest.raises(ValueError, match="no angle '45x45x4'; known: "
                           "40x40x4, 50x50x5, 60x60x6"):
            structural_profile('angle', '45x45x4')

    def test_areas(self):
        assert math.isclose(structural_profile('square_tube', '40x40x3')
                            .area, 444e-6, rel_tol=1e-12)
        assert math.isclose(structural_profile('rect_tube', '80x40x4')
                            .area, 896e-6, rel_tol=1e-12)
        assert math.isclose(structural_profile('angle', '50x50x5').area,
                            475e-6, rel_tol=1e-12)

    def test_tube_centred_angle_heel_on_path(self):
        assert _close([c for p in structural_profile(
            'rect_tube', '60x40x3').outline() for c in p],
            [-0.03, -0.02, 0.03, -0.02, 0.03, 0.02, -0.03, 0.02])
        assert structural_profile('angle', '40x40x4').outline() == [
            (0.0, 0.0), (0.04, 0.0), (0.04, 0.004), (0.004, 0.004),
            (0.004, 0.04), (0.0, 0.04)]


class TestLayout:
    def test_first_frame_is_pipe_run_axes(self):
        from kenforma.part._pipe_run import _section_axes
        d, u, v = leg_frames(L3)[0]
        assert d == (0.0, 0.0, 1.0)
        assert (u, v) == _section_axes(d)

    def test_frames_turn_with_the_legs(self):
        frames = leg_frames(L3)
        for d, u, v in frames:
            for a, b in ((d, u), (d, v), (u, v)):
                assert abs(sum(x * y for x, y in zip(a, b))) < 1e-12
        # leg 1 +Z: u = +Y, v = -X; Z->X about +Y turns v to +Z;
        # X->Y about +Z turns u to -X.
        assert _close(frames[0][1] + frames[0][2], (0, 1, 0, -1, 0, 0))
        assert _close(frames[1][1] + frames[1][2], (0, 1, 0, 0, 0, 1))
        assert _close(frames[2][1] + frames[2][2], (-1, 0, 0, 0, 0, 1))

    @pytest.mark.parametrize('kind, size, corner, want_mm', [
        ('square_tube', '40x40x3', 'miter', [320, 440, 520]),
        ('square_tube', '40x40x3', 'butt', [320, 400, 480]),
        ('rect_tube', '80x40x4', 'miter', [320, 460, 540]),
        ('rect_tube', '80x40x4', 'butt', [320, 420, 460]),
        ('angle', '50x50x5', 'miter', [350, 450, 500]),
        ('angle', '50x50x5', 'butt', [350, 400, 450]),
    ])
    def test_member_lengths(self, kind, size, corner, want_mm):
        got = member_lengths(L3, structural_profile(kind, size), corner)
        assert _close(got, [w / 1000.0 for w in want_mm], tol=1e-12)

    def test_butt_runs_earlier_member_through(self):
        members, _ = butt_members(L2, structural_profile(
            'square_tube', '40x40x3'))
        assert _close(members[0][0] + members[0][1],
                      (0, 0, 0, 0, 0, 0.32))
        assert _close(members[1][0] + members[1][1],
                      (0.02, 0, 0.3, 0.4, 0, 0.3))

    def test_butt_refuses_non_square_corner(self):
        with pytest.raises(ValueError, match=r"corner 1 turns 45\.000 deg; "
                           r"butt joints need 90 deg corners\. Use "
                           r"corner='miter'\."):
            butt_members([(0, 0, 0), (0.1, 0, 0), (0.2, 0.1, 0)],
                         structural_profile('square_tube', '40x40x3'))

    def test_butt_refuses_member_eaten_by_its_neighbours(self):
        path = [(0, 0, 0), (0.1, 0, 0), (0.1, 0.015, 0)]
        with pytest.raises(ValueError, match='member 2 is shorter'):
            butt_members(path, structural_profile('square_tube',
                                                  '40x40x3'))


class TestPartApi:
    def test_miter_is_one_sweep_with_tagged_path(self):
        part = _part()
        out = part.structural_member(
            _q(L3), structural_profile('square_tube', '40x40x3'),
            name='Frame')
        assert [n.name for n in out] == ['Frame']
        assert out[0].kind == 'sweep'
        assert _names(part) == ['Frame_path', 'Frame_section', 'Frame']
        path = part.get_feature('Frame_path')
        assert path.params[MEMBER_KEY] == 'square_tube 40x40x3 miter'
        assert _close([c for p in path.params['points_si'] for c in p],
                      [c for p in L3 for c in p])
        assert out[0].params['thin_si'] == 0.003
        assert out[0].params['thin_dir'] == 'inside'

    def test_butt_is_one_sweep_per_leg(self):
        part = _part()
        out = part.structural_member(
            _q(L3), structural_profile('angle', '50x50x5'),
            corner='butt', name='B')
        assert [n.name for n in out] == ['B_1', 'B_2', 'B_3']
        assert 'thin_si' not in out[0].params
        for n in out:
            tag = part.get_feature(n.name + '_path').params[MEMBER_KEY]
            assert tag == 'angle 50x50x5 butt'

    def test_default_name(self):
        part = _part()
        out = part.structural_member(
            _q(L2), structural_profile('square_tube', '40x40x3'))
        assert out[0].name == 'Member1'

    @pytest.mark.parametrize('kwargs, exc, msg', [
        (dict(profile='square_tube 40x40x3'), TypeError,
         'needs a StructuralProfile'),
        (dict(corner='cope'), ValueError, "must be 'miter' or 'butt'"),
        (dict(path=L3 + [L3[0]]), ValueError, 'closed'),
        (dict(corner='butt', path=[(0, 0, 0), (0.1, 0, 0),
                                   (0.2, 0.1, 0)]),
         ValueError, 'butt joints need 90 deg corners'),
    ])
    def test_refusals_leave_part_unchanged(self, kwargs, exc, msg):
        part = _part()
        args = dict(path=L3, profile=structural_profile(
            'square_tube', '40x40x3'), corner='miter')
        args.update(kwargs)
        with pytest.raises(exc, match=msg):
            part.structural_member(_q(args['path']), args['profile'],
                                   corner=args['corner'], name='X')
        assert _names(part) == []

    def test_path_from_polyline_node_name_and_sketch_3d(self):
        prof = structural_profile('square_tube', '40x40x3')
        part = _part()
        node = part.polyline_path(_q(L3), name='P')
        sk3 = part.sketch_3d(name='S3')
        pts = [sk3.point(tuple(c * 1000.0 * mm for c in p), name=f'p{i}')
               for i, p in enumerate(L3)]
        for i, (a, b) in enumerate(zip(pts, pts[1:])):
            sk3.line(start=a, end=b, name=f'L{i}')
        for path, name in ((node, 'A'), ('P', 'B'), (sk3, 'C'),
                           ('S3', 'D')):
            part.structural_member(path, prof, name=name)
            got = part.get_feature(name + '_path').params['points_si']
            assert _close([c for p in got for c in p],
                          [c for p in L3 for c in p], tol=1e-9), name

    def test_helix_path_refused(self):
        part = _part()
        part.helix(10 * mm, 5 * mm, 3, name='H')
        with pytest.raises(ValueError, match="needs a 3D sketch or a "
                           "polyline path, not a helix"):
            part.structural_member('H', structural_profile(
                'square_tube', '40x40x3'), name='X')

    def test_cut_list_rows(self):
        part = _part()
        part.structural_member(_q(L3), structural_profile(
            'square_tube', '40x40x3'), name='Frame')
        part.structural_member(
            _q([(1, 0, 0), (1, 0, 0.3), (1.4, 0, 0.3)]),
            structural_profile('angle', '40x40x4'), corner='butt',
            name='Rail')
        part.polyline_path(_q([(2, 0, 0), (2, 0, 0.1)]), name='Plain')
        rows = cut_list(part)
        assert [r[:4] for r in rows] == [
            ('Frame', 1, 'square_tube 40x40x3', 'miter'),
            ('Frame', 2, 'square_tube 40x40x3', 'miter'),
            ('Frame', 3, 'square_tube 40x40x3', 'miter'),
            ('Rail_1', 4, 'angle 40x40x4', 'butt'),
            ('Rail_2', 5, 'angle 40x40x4', 'butt'),
        ]
        assert all(isinstance(r, CutListRow) for r in rows)
        assert _close([r.length for r in rows],
                      [0.32, 0.44, 0.52, 0.34, 0.4], tol=1e-9)

    def test_butt_cut_list_is_run_through_not_miter_long_point(self):
        path = L2
        prof = structural_profile('square_tube', '40x40x3')
        part = _part()
        part.structural_member(_q(path), prof, corner='butt', name='B')
        got = [r.length for r in cut_list(part)]
        want = member_lengths(path, prof, 'butt')
        miter = member_lengths(path, prof, 'miter')
        assert _close(got, want, tol=1e-12)
        assert not _close(want, miter, tol=1e-9)

    def test_rect_tube_60x40x3_butt_on_L3_builds(self):
        part = _part()
        out = part.structural_member(
            _q(L3), structural_profile('rect_tube', '60x40x3'),
            corner='butt', name='S')
        assert [n.name for n in out] == ['S_1', 'S_2', 'S_3']
        assert len(part.features) == 9

    def test_mid_loop_refusal_rolls_back_features(self):
        part = _part()
        before = list(part.features)
        real = Part.sweep
        calls = {'n': 0}

        def boom(self, *args, **kwargs):
            calls['n'] += 1
            if calls['n'] >= 2:
                raise ValueError('forced refusal')
            return real(self, *args, **kwargs)

        part.sweep = boom.__get__(part, Part)
        with pytest.raises(ValueError, match='forced refusal'):
            part.structural_member(
                _q(L3), structural_profile('square_tube', '40x40x3'),
                corner='butt', name='S')
        assert list(part.features) == before
        assert _names(part) == []

    def test_third_piece_refusal_drops_start_planes(self):
        part = _part()
        planes_before = set(getattr(part, '_datum_planes', {}))
        real = Part.sweep
        calls = {'n': 0}

        def boom(self, *args, **kwargs):
            calls['n'] += 1
            if calls['n'] >= 3:
                raise ValueError('forced refusal')
            return real(self, *args, **kwargs)

        part.sweep = boom.__get__(part, Part)
        with pytest.raises(ValueError, match='forced refusal'):
            part.structural_member(
                _q(L3), structural_profile('square_tube', '40x40x3'),
                corner='butt', name='S')
        assert set(getattr(part, '_datum_planes', {})) == planes_before
        assert _names(part) == []
        del part.sweep
        out = part.structural_member(
            _q(L3), structural_profile('square_tube', '40x40x3'),
            corner='butt', name='S')
        assert [n.name for n in out] == ['S_1', 'S_2', 'S_3']

    def test_thin_too_thick_refuses_off_xy_polyline(self):
        part = _part()

        @part.sketch(part.XZ_plane, name='profile')
        def profile(sk):
            sk.polyline(
                [(-20 * mm, -20 * mm), (20 * mm, -20 * mm),
                 (20 * mm, 20 * mm), (-20 * mm, 20 * mm)],
                name='outline')
            return sk

        part.polyline_path(
            [(0 * mm, 0 * mm, 0 * mm), (100 * mm, 0 * mm, 0 * mm)],
            name='P')
        profile()
        before = _names(part)
        with pytest.raises(ValueError, match='thicker than the profile allows'):
            part.sweep(profile, path_feature='P', thin=25 * mm,
                       thin_dir='inside', name='S')
        assert _names(part) == before

    def test_thin_wall_allowed_on_off_xy_polyline(self):
        part = _part()

        @part.sketch(part.XZ_plane, name='profile')
        def profile(sk):
            sk.polyline(
                [(-20 * mm, -20 * mm), (20 * mm, -20 * mm),
                 (20 * mm, 20 * mm), (-20 * mm, 20 * mm)],
                name='outline')
            return sk

        part.polyline_path(
            [(0 * mm, 0 * mm, 0 * mm), (100 * mm, 0 * mm, 0 * mm)],
            name='P')
        node = part.sweep(profile, path_feature='P', thin=3 * mm,
                          thin_dir='inside', name='S')
        assert node.kind == 'sweep'
        assert node.params['thin_si'] == pytest.approx(0.003)

    def test_to_dict_carries_the_tag(self):
        part = _part()
        part.structural_member(_q(L2), structural_profile(
            'rect_tube', '60x40x3'), name='F')
        dumped = next(f for f in part.to_dict()['features']
                      if f['name'] == 'F_path')
        assert dumped['params'][MEMBER_KEY] == 'rect_tube 60x40x3 miter'


def _solid(part):
    from kenforma.export.step import FeatureEvaluator
    _, shapes = FeatureEvaluator(part).evaluate()
    assert len(shapes) == 1
    return shapes[0]


def _volume_mm3(shape):
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps
    props = GProp_GProps()
    brepgprop.VolumeProperties(shape, props)
    return props.Mass()


def _bbox_mm(shape):
    from OCC.Core.Bnd import Bnd_Box
    from OCC.Core.BRepBndLib import brepbndlib
    box = Bnd_Box()
    box.SetGap(0.0)
    brepbndlib.Add(shape, box, False)
    return box.Get()


@pytest.mark.occ
class TestStructuralMemberOcc:
    @pytest.mark.parametrize('kind, size', [
        ('square_tube', '40x40x3'), ('rect_tube', '80x40x4'),
        ('rect_tube', '60x40x3')])
    @pytest.mark.parametrize('corner', ['miter', 'butt'])
    def test_tube_volume_is_area_times_centreline(self, kind, size,
                                                  corner):
        prof = structural_profile(kind, size)
        part = _part()
        part.structural_member(_q(L3), prof, corner=corner, name='F')
        want = prof.area * 1e6 * 1200.0
        assert math.isclose(_volume_mm3(_solid(part)), want, rel_tol=1e-6)

    def test_butt_angle_volume_is_area_times_member_lengths(self):
        prof = structural_profile('angle', '50x50x5')
        part = _part()
        part.structural_member(_q(L3), prof, corner='butt', name='F')
        total = sum(r.length for r in cut_list(part)) * 1000.0
        assert math.isclose(total, 1200.0, rel_tol=1e-12)
        assert math.isclose(_volume_mm3(_solid(part)),
                            prof.area * 1e6 * total, rel_tol=1e-6)

    def test_mitred_bbox_matches_frames_and_long_points(self):
        part = _part()
        part.structural_member(_q(L3), structural_profile(
            'rect_tube', '80x40x4'), name='F')
        got = _bbox_mm(_solid(part))
        assert _close(got, (-20.0, -40.0, 0.0, 440.0, 500.0, 320.0),
                      tol=1e-4)

    @pytest.mark.parametrize('deg', [1, 3])
    @pytest.mark.parametrize('corner', ['miter', 'butt'])
    def test_tilted_off_x_tube_volume_is_area_times_centreline(
            self, deg, corner):
        prof = structural_profile('square_tube', '40x40x3')
        path = _tilted_off_x(deg)
        part = _part()
        part.structural_member(_q(path), prof, corner=corner, name='F')
        centreline_mm = sum(
            math.dist(a, b) for a, b in zip(path, path[1:])) * 1000.0
        want = prof.area * 1e6 * centreline_mm
        assert math.isclose(_volume_mm3(_solid(part)), want, rel_tol=1e-9)

    def test_first_leg_not_plus_z_tube_volume(self):
        prof = structural_profile('square_tube', '40x40x3')
        part = _part()
        part.structural_member(_q(X_THEN_Z), prof, name='F')
        d0 = tuple(b - a for a, b in zip(X_THEN_Z[0], X_THEN_Z[1]))
        assert d0 != (0.0, 0.0, 0.3)
        want = prof.area * 1e6 * 600.0
        assert math.isclose(_volume_mm3(_solid(part)), want, rel_tol=1e-9)

    def test_mitred_angle_volume_is_area_times_centreline(self):
        prof = structural_profile('angle', '50x50x5')
        part = _part()
        part.structural_member(_q(L3), prof, name='F')
        want = prof.area * 1e6 * 1200.0
        assert math.isclose(_volume_mm3(_solid(part)), want, rel_tol=1e-9)

    def test_mitred_angle_volume_on_120_deg_and_four_leg_paths(self):
        # Heel is on the path, so a mitre's volume is above area x
        # centreline (OCC: +2.4% at 120 deg, +5% on a 4-leg frame).
        # These pins are the measured solids; the geometry is unchanged.
        prof = structural_profile('angle', '50x50x5')
        cases = (
            (_CORNER_120, 292866.39741756103, 285000.0),
            (_LEGS4, 658375.0, 617500.0),
        )
        for path, vol_mm3, area_x_centreline in cases:
            part = _part()
            part.structural_member(_q(path), prof, name='F')
            got = _volume_mm3(_solid(part))
            assert got > area_x_centreline
            assert math.isclose(got, vol_mm3, rel_tol=1e-9)

    @pytest.mark.parametrize('corner', ['miter', 'butt'])
    def test_two_leg_bbox_is_cut_list_tip_to_tip(self, corner):
        part = _part()
        part.structural_member(_q(L2), structural_profile(
            'square_tube', '40x40x3'), corner=corner, name='F')
        x0, _, z0, x1, _, z1 = _bbox_mm(_solid(part))
        rows = cut_list(part)
        assert math.isclose(z1 - z0, rows[0].length * 1000.0,
                            abs_tol=1e-4)
        assert math.isclose(x1 - x0, 420.0, abs_tol=1e-4)
        if corner == 'miter':
            assert math.isclose(rows[1].length * 1000.0, 420.0,
                                abs_tol=1e-9)
