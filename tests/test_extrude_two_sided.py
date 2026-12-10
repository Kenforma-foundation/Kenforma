"""Part.extrude stores depth_1/depth_2 and refuses the combo forms.

Two-sided geometry itself is the OCC / GPU files. The combo messages
are the same strings #3299 uses, so the two PRs do not drift.
"""

from __future__ import annotations

import pytest

from kenforma.part import (
    EXTRUDE_DEPTH_WITH_DEPTH_1,
    EXTRUDE_DEPTH_WITH_DEPTH_2,
    EXTRUDE_NEGATIVE_DEPTH_1,
    EXTRUDE_NEGATIVE_DEPTH_2,
    EXTRUDE_NONPOSITIVE_TWO_SIDED,
    EXTRUDE_SYMMETRIC_WITH_DEPTH_1,
    EXTRUDE_SYMMETRIC_WITH_DEPTH_2,
    Material,
    Part,
)
from kenforma.units import UnitSystem, mm


def _pad():
    part = Part(
        name='two_sided',
        units=UnitSystem('mm', 'degree'),
        material=Material.aluminum(),
    )
    zero = 0.0 * mm
    side = 20.0 * mm

    @part.sketch(part.XY_plane, name='sk_pad')
    def profile(sk):
        sk.polyline(
            [(zero, zero), (side, zero), (side, side), (zero, side)],
            name='outline',
        )
        return sk

    return part, profile


def test_two_sided_stores_both_throws_and_the_sum():
    part, profile = _pad()
    node = part.extrude(
        profile, depth_1=10.0 * mm, depth_2=5.0 * mm, name='Pad')
    assert node.params['depth_1_si'] == pytest.approx(0.010)
    assert node.params['depth_2_si'] == pytest.approx(0.005)
    assert node.params['depth_si'] == pytest.approx(0.015)


def test_depth_1_alone_is_a_one_sided_throw():
    part, profile = _pad()
    node = part.extrude(profile, depth_1=10.0 * mm, name='Pad')
    assert node.params['depth_1_si'] == pytest.approx(0.010)
    assert 'depth_2_si' not in node.params
    assert node.params['depth_si'] == pytest.approx(0.010)


def test_depth_2_alone_stores_the_back_throw():
    part, profile = _pad()
    node = part.extrude(profile, depth_2=5.0 * mm, name='Pad')
    assert node.params['depth_2_si'] == pytest.approx(0.005)
    assert 'depth_1_si' not in node.params
    assert node.params['depth_si'] == pytest.approx(0.005)


def test_one_sided_depth_does_not_grow_two_sided_keys():
    part, profile = _pad()
    node = part.extrude(profile, depth=20.0 * mm, name='Pad')
    assert 'depth_1_si' not in node.params
    assert 'depth_2_si' not in node.params
    assert node.params['depth_si'] == pytest.approx(0.020)


def test_combo_refusal_does_not_consume_an_auto_name():
    part, profile = _pad()
    with pytest.raises(ValueError):
        part.extrude(profile, depth=20.0 * mm, depth_1=10.0 * mm)
    node = part.extrude(profile, depth=20.0 * mm)
    assert node.name == 'Boss1'


def test_extrude_refuses_depth_combined_with_depth_1():
    part, profile = _pad()
    with pytest.raises(ValueError) as exc:
        part.extrude(
            profile, depth=20.0 * mm, depth_1=10.0 * mm, name='Pad')
    assert str(exc.value) == EXTRUDE_DEPTH_WITH_DEPTH_1


def test_extrude_refuses_depth_combined_with_depth_2():
    part, profile = _pad()
    with pytest.raises(ValueError) as exc:
        part.extrude(
            profile, depth=20.0 * mm, depth_2=5.0 * mm, name='Pad')
    assert str(exc.value) == EXTRUDE_DEPTH_WITH_DEPTH_2


def test_extrude_refuses_symmetric_combined_with_depth_1():
    part, profile = _pad()
    with pytest.raises(ValueError) as exc:
        part.extrude(
            profile, depth_1=10.0 * mm, symmetric=True, name='Pad')
    assert str(exc.value) == EXTRUDE_SYMMETRIC_WITH_DEPTH_1


def test_extrude_refuses_symmetric_combined_with_depth_2():
    part, profile = _pad()
    with pytest.raises(ValueError) as exc:
        part.extrude(
            profile, depth_2=5.0 * mm, symmetric=True, name='Pad')
    assert str(exc.value) == EXTRUDE_SYMMETRIC_WITH_DEPTH_2


def test_zero_depth_2_is_a_one_sided_plus_throw():
    part, profile = _pad()
    node = part.extrude(
        profile, depth_1=10.0 * mm, depth_2=0.0 * mm, name='Pad')
    assert node.params['depth_1_si'] == pytest.approx(0.010)
    assert node.params['depth_2_si'] == pytest.approx(0.0)
    assert node.params['depth_si'] == pytest.approx(0.010)
    (_x0, _y0, z0), (_x1, _y1, z1) = part.feature_bbox_si(node)
    assert z0 == pytest.approx(0.0, abs=1e-12)
    assert z1 == pytest.approx(0.010, abs=1e-12)


def test_zero_depth_1_is_the_back_throw():
    part, profile = _pad()
    node = part.extrude(
        profile, depth_1=0.0 * mm, depth_2=5.0 * mm, name='Pad')
    assert node.params['depth_1_si'] == pytest.approx(0.0)
    assert node.params['depth_2_si'] == pytest.approx(0.005)
    assert node.params['depth_si'] == pytest.approx(0.005)
    (_x0, _y0, z0), (_x1, _y1, z1) = part.feature_bbox_si(node)
    assert z0 == pytest.approx(-0.005, abs=1e-12)
    assert z1 == pytest.approx(0.0, abs=1e-12)


def test_extrude_refuses_a_negative_depth_1():
    part, profile = _pad()
    with pytest.raises(ValueError) as exc:
        part.extrude(profile, depth_1=-10.0 * mm, depth_2=5.0 * mm, name='Pad')
    assert str(exc.value) == EXTRUDE_NEGATIVE_DEPTH_1


def test_extrude_refuses_a_negative_depth_2():
    part, profile = _pad()
    with pytest.raises(ValueError) as exc:
        part.extrude(profile, depth_1=10.0 * mm, depth_2=-5.0 * mm, name='Pad')
    assert str(exc.value) == EXTRUDE_NEGATIVE_DEPTH_2


def test_extrude_refuses_both_throws_zero():
    part, profile = _pad()
    with pytest.raises(ValueError) as exc:
        part.extrude(profile, depth_1=0.0 * mm, depth_2=0.0 * mm, name='Pad')
    assert str(exc.value) == EXTRUDE_NONPOSITIVE_TWO_SIDED


def test_negative_refusal_does_not_consume_an_auto_name():
    part, profile = _pad()
    with pytest.raises(ValueError):
        part.extrude(profile, depth_1=-10.0 * mm, depth_2=5.0 * mm)
    node = part.extrude(profile, depth=20.0 * mm)
    assert node.name == 'Boss1'


def test_cut_extrude_has_no_two_sided_kwargs():
    part, profile = _pad()
    part.extrude(profile, depth=10.0 * mm, name='Pad')
    with pytest.raises(TypeError):
        part.cut_extrude(profile, depth_1=10.0 * mm, depth_2=5.0 * mm)


def test_two_sided_hash_is_not_a_one_sided_sum():
    from kenforma.geometry import part_geometry_hash

    two, profile = _pad()
    two.extrude(profile, depth_1=10.0 * mm, depth_2=5.0 * mm, name='Pad')
    one, profile_one = _pad()
    one.extrude(profile_one, depth=15.0 * mm, name='Pad')
    assert part_geometry_hash(two) != part_geometry_hash(one)


def test_extrude_face_shift_mm_is_minus_d2_then_the_sum():
    from kenforma.geometry._propagation import extrude_face_shift_mm

    shift, depth_mm = extrude_face_shift_mm(
        {'depth_1_si': 0.010, 'depth_2_si': 0.005},
        (0.0, 0.0, 1.0), 1.0, 15.0,
    )
    assert shift == pytest.approx((0.0, 0.0, -5.0))
    assert depth_mm == pytest.approx(15.0)


def test_feature_bbox_covers_both_throws():
    part, profile = _pad()
    node = part.extrude(
        profile, depth_1=10.0 * mm, depth_2=5.0 * mm, name='Pad')
    box = part.feature_bbox_si(node)
    assert box is not None
    (x0, y0, z0), (x1, y1, z1) = box
    assert z0 == pytest.approx(-0.005, abs=1e-12)
    assert z1 == pytest.approx(0.010, abs=1e-12)
    assert x0 == pytest.approx(0.0, abs=1e-12)
    assert x1 == pytest.approx(0.020, abs=1e-12)


def test_minus_z_feature_bbox_flips_the_throws():
    part, profile = _pad()
    node = part.extrude(
        profile, depth_1=10.0 * mm, depth_2=5.0 * mm,
        direction='-Z', name='Pad')
    (x0, _y0, z0), (x1, _y1, z1) = part.feature_bbox_si(node)
    assert z0 == pytest.approx(-0.010, abs=1e-12)
    assert z1 == pytest.approx(0.005, abs=1e-12)
    assert x0 == pytest.approx(0.0, abs=1e-12)
    assert x1 == pytest.approx(0.020, abs=1e-12)


def _pad_with_interior_cut():
    """(10, 5) pad on XY and a z=0 −Z cut of depth 15 through the back throw."""
    part, profile = _pad()
    part.extrude(
        profile, depth_1=10.0 * mm, depth_2=5.0 * mm, name='Pad')

    @part.sketch(part.XY_plane, name='sk_hole')
    def hole(sk):
        sk.circle(sk.point(10.0 * mm, 10.0 * mm), 3.0 * mm, name='bore')
        return sk

    part.cut_extrude(hole, depth=15.0 * mm, direction='-Z', name='Hole')
    return part


def test_two_sided_named_faces_use_the_signed_span():
    """KR-A: side mid-station is (d1−d2)/2, not half of depth_si."""
    from kenforma.drawing.binding.expected import (
        _extrude_aabb_mm, expected_attrs,
    )

    part, profile = _pad()
    part.extrude(
        profile, depth_1=10.0 * mm, depth_2=5.0 * mm, name='Pad')
    side = expected_attrs(part.named_face('Pad.side_0'), part)
    assert side['kind'] == 'plane'
    assert side['point'][2] == pytest.approx(2.5, abs=1e-6)
    box = _extrude_aabb_mm(part.get_feature('Pad'), part)
    assert box is not None
    z0, z1 = box[2]
    assert z0 == pytest.approx(-5.0, abs=1e-6)
    assert z1 == pytest.approx(10.0, abs=1e-6)


def test_cut_into_two_sided_host_predicts_a_blind_floor_at_the_sketch():
    """KR-A: depth == d1+d2 is not a through-cut of a two-sided pad.

    Tool [−15, 0] ∩ host [−5, 10] = [−5, 0]. OCC keeps Hole.bottom at
    z=0 (the interior end of that overlap). The depth-equality shortcut
    used to name it nonexistent.
    """
    from kenforma.drawing.binding.expected import expected_attrs

    part = _pad_with_interior_cut()
    bottom = expected_attrs(part.named_face('Hole.bottom'), part)
    assert bottom['kind'] == 'plane'
    assert bottom.get('cut_floor') is True
    assert bottom['point'][2] == pytest.approx(0.0, abs=1e-6)
    wall = expected_attrs(part.named_face('Hole.wall'), part)
    assert wall['kind'] == 'cylinder'
    assert wall['extent'] == pytest.approx(5.0, abs=1e-6)


def _xy_two_sided_pad(d1_mm, d2_mm, pad_dir='+Z'):
    part = Part(
        name='two_sided_cut',
        units=UnitSystem('mm', 'degree'),
        material=Material.aluminum(),
    )
    zero = 0.0 * mm
    side = 20.0 * mm

    @part.sketch(part.XY_plane, name='sk_pad')
    def profile(sk):
        sk.polyline(
            [(zero, zero), (side, zero), (side, side), (zero, side)],
            name='outline',
        )
        return sk

    kwargs = dict(depth_1=d1_mm * mm, depth_2=d2_mm * mm, name='Pad')
    if pad_dir != '+Z':
        kwargs['direction'] = pad_dir
    part.extrude(profile, **kwargs)
    return part


def _cut_on_z(part, offset_mm, depth_mm, cut_dir, name='Hole'):
    if abs(offset_mm) < 1e-12:
        plane = part.XY_plane
    else:
        plane = part.offset_plane(part.XY_plane, offset_mm * mm)

    @part.sketch(plane, name=f'sk_{name}')
    def hole(sk):
        sk.circle(sk.point(10.0 * mm, 10.0 * mm), 3.0 * mm, name='bore')
        return sk

    part.cut_extrude(hole, depth=depth_mm * mm, direction=cut_dir, name=name)
    return part


def _host_z_span_mm(d1, d2, pad_dir):
    if str(pad_dir).startswith('-'):
        return -d1, d2
    return -d2, d1


def _cut_z_span_mm(offset, cut_dir, depth):
    if str(cut_dir).startswith('-'):
        return offset - depth, offset
    return offset, offset + depth


def _oracle_floor_z_mm(h0, h1, c0, c1, cut_dir):
    """Interior overlap end, or ``'through'`` / ``None`` (no overlap)."""
    o0, o1 = max(h0, c0), min(h1, c1)
    if o1 - o0 <= 1e-9:
        return None
    if abs(o0 - h0) <= 1e-9 and abs(o1 - h1) <= 1e-9:
        return 'through'
    at_lo = abs(o0 - h0) <= 1e-9
    at_hi = abs(o1 - h1) <= 1e-9
    if at_lo and not at_hi:
        return o1
    if at_hi and not at_lo:
        return o0
    return o0 if str(cut_dir).startswith('-') else o1


@pytest.mark.parametrize(
    'offset_mm, depth_mm, cut_dir, floor_z',
    [
        (10.0, 8.0, '-Z', 2.0),
        (10.0, 3.0, '-Z', 7.0),
        (-5.0, 8.0, '+Z', 3.0),
        (2.5, 4.0, '-Z', -1.5),
    ],
)
def test_blind_cut_from_an_offset_plane_does_not_double_the_offset(
        offset_mm, depth_mm, cut_dir, floor_z):
    """KR-A: lift_point starts on the offset frame; the floor is relative.

    A cut on Pad.top (z=10) of depth 8 into a (10, 5) pad is OCC z=2,
    not origin 10 + absolute 2 = 12.
    """
    from kenforma.drawing.binding.expected import expected_attrs

    part = _xy_two_sided_pad(10.0, 5.0)
    _cut_on_z(part, offset_mm, depth_mm, cut_dir)
    bottom = expected_attrs(part.named_face('Hole.bottom'), part)
    assert bottom['kind'] == 'plane', bottom
    assert bottom.get('cut_floor') is True
    assert bottom['point'][2] == pytest.approx(floor_z, abs=1e-6)


def test_two_sided_cut_floor_matrix_has_zero_offset_mismatches():
    """Pad splits × ±Z × cut offsets × ±Z × depths. Floor z vs overlap oracle.

    KR-A's 560-case matrix failed on every nonzero cut offset (224
    mismatches), all double-counting the plane. This is that matrix
    against the overlap oracle, including +Z, slightly-outside starts,
    and equal/one-zero throws.
    """
    from kenforma.drawing.binding.expected import expected_attrs

    pads = ((10.0, 5.0), (5.0, 10.0), (7.0, 7.0), (10.0, 0.0), (0.0, 10.0))
    pad_dirs = ('+Z', '-Z')
    cut_dirs = ('+Z', '-Z')
    depths = (3.0, 5.0, 8.0, 12.0, 15.0)
    mismatches = []
    n_floor = 0
    n_offset_floor = 0
    for d1, d2 in pads:
        for pad_dir in pad_dirs:
            h0, h1 = _host_z_span_mm(d1, d2, pad_dir)
            mid = 0.5 * (h0 + h1)
            offsets = (0.0, h0, h1, mid, h1 + 2.0, h0 - 2.0)
            for offset in offsets:
                for cut_dir in cut_dirs:
                    for depth in depths:
                        c0, c1 = _cut_z_span_mm(offset, cut_dir, depth)
                        oracle = _oracle_floor_z_mm(h0, h1, c0, c1, cut_dir)
                        if oracle is None:
                            continue
                        part = _xy_two_sided_pad(d1, d2, pad_dir)
                        _cut_on_z(part, offset, depth, cut_dir)
                        try:
                            face = part.named_face('Hole.bottom')
                        except KeyError:
                            if oracle == 'through':
                                continue
                            mismatches.append(
                                (d1, d2, pad_dir, offset, cut_dir, depth,
                                 oracle, 'no Hole.bottom'))
                            continue
                        pred = expected_attrs(face, part)
                        if oracle == 'through':
                            ok = pred.get('kind') == 'nonexistent'
                            got = pred.get('kind')
                        else:
                            n_floor += 1
                            if abs(offset) > 1e-9:
                                n_offset_floor += 1
                            ok = (pred.get('kind') == 'plane'
                                  and abs(pred['point'][2] - oracle) <= 1e-6)
                            got = (pred.get('kind'), pred.get('point', (None, None, None))[2])
                        if not ok:
                            mismatches.append(
                                (d1, d2, pad_dir, offset, cut_dir, depth,
                                 oracle, got))
    assert n_offset_floor >= 200, (n_offset_floor, n_floor)
    assert mismatches == [], (
        f'{len(mismatches)} mismatches (showing 12): {mismatches[:12]}')


def test_cut_from_outside_and_symmetric_host_keep_the_one_sided_floor():
    """QA2 N3 cheap: a miss stays a miss; a symmetric host is not two-sided."""
    from kenforma.drawing.binding.expected import expected_attrs

    part = _xy_two_sided_pad(10.0, 5.0)
    _cut_on_z(part, 20.0, 8.0, '-Z')
    outside = expected_attrs(part.named_face('Hole.bottom'), part)
    # No overlap with [−5, 10]; the two-sided floor path is skipped.
    # Tool far end is z=12, not origin 20 + 12.
    assert outside['kind'] == 'plane'
    assert outside['point'][2] == pytest.approx(12.0, abs=1e-6)

    sym = Part(
        name='sym_host',
        units=UnitSystem('mm', 'degree'),
        material=Material.aluminum(),
    )
    zero = 0.0 * mm
    side = 20.0 * mm

    @sym.sketch(sym.XY_plane, name='sk_pad')
    def profile(sk):
        sk.polyline(
            [(zero, zero), (side, zero), (side, side), (zero, side)],
            name='outline',
        )
        return sk

    sym.extrude(profile, depth=15.0 * mm, symmetric=True, name='Pad')
    _cut_on_z(sym, 7.5, 3.0, '-Z')
    bottom = expected_attrs(sym.named_face('Hole.bottom'), sym)
    assert bottom['kind'] == 'plane'
    assert bottom['point'][2] == pytest.approx(4.5, abs=1e-6)


def test_two_sided_rounding_and_build_order_use_signed_ends():
    from kenforma.build_order import _extrusion
    from kenforma.geometry.rounding_reach import feature_extent, sketch_map_of
    from kenforma.geometry.rounding_select import _lateral_edge_keys

    part, profile = _pad()
    node = part.extrude(
        profile, depth_1=10.0 * mm, depth_2=5.0 * mm, name='Pad')
    keys = _lateral_edge_keys(part, 'Pad', 0)
    assert keys is not None
    by_role = {}
    for role, key in keys:
        by_role.setdefault(role, key)
    assert by_role['bottom'][0][2] == pytest.approx(-5.0)
    assert by_role['top'][0][2] == pytest.approx(10.0)
    box = feature_extent(part, node, sketch_map_of(part))
    assert box is not None
    assert box[4] == pytest.approx(-0.005, abs=1e-12)
    assert box[5] == pytest.approx(0.010, abs=1e-12)
    _frame, _axis, t0, t1 = _extrusion(node, part.XY_plane)
    assert t0 == pytest.approx(-0.005, abs=1e-12)
    assert t1 == pytest.approx(0.010, abs=1e-12)
