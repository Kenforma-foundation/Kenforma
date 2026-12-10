"""#3167: pattern axis reading — BVH pick == linear pick.

``expected.py`` used to treat circular ``ReferenceAxis('X')`` as Z and
an unsigned linear ``'Y'`` as +X. The G26 FeatureBvh follows the
evaluator. Identity between the two resolvers is mandatory.

Placements below are literals. They do not call ``_rotate_box``,
``_translate_box``, or ``_apply_pattern_transform``.
"""

from __future__ import annotations

import inspect
import math
from types import SimpleNamespace

import pytest

from kenforma.color import ColorRegistry
from kenforma.drawing.binding.expected import (
    _apply_pattern_transform, expected_attrs, pattern_axis_unit,
)
from kenforma.geometry._propagation import (
    circular_pattern_angles, pattern_axis_unit as propagation_axis_unit,
    principal_axis,
)
from kenforma.gpu.face_pick import FaceResolver
from kenforma.gpu.feature_bvh import FeatureBvh, _principal_axis
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, degree, mm

from tests.dense_part_pick_fixture import (
    assert_bvh_matches_linear, placeable_entries, sample_point_m,
)


# Hole at world (0, 20, 0) mm, circular about X, 4 × 360°.
# Rotation about +X: (x, y, z) → (x, y c − z s, y s + z c).
_X_CIRC_WALL_MM = {
    0: (0.0, 20.0, 0.0),
    1: (0.0, 0.0, 20.0),
    2: (0.0, -20.0, 0.0),
    3: (0.0, 0.0, -20.0),
}
_X_CIRC_PLACEMENTS = {
    1: ((1.0, 0.0, 0.0), math.pi / 2.0),
    2: ((1.0, 0.0, 0.0), math.pi),
    3: ((1.0, 0.0, 0.0), 3.0 * math.pi / 2.0),
}

# Hole at (10, 5, 0) mm, linear unsigned 'Y', 12 mm × 3.
_Y_LIN_WALL_MM = {
    0: (10.0, 5.0, 0.0),
    1: (10.0, 17.0, 0.0),
    2: (10.0, 29.0, 0.0),
}
_Y_LIN_TRANSLATIONS_M = {
    1: (0.0, 0.012, 0.0),
    2: (0.0, 0.024, 0.0),
}

# Hole at (20, 0, 0) mm, circular about Z, 180° over 4 → 60° steps.
_SQRT3 = 1.7320508075688772
_PARTIAL_WALL_MM = {
    0: (20.0, 0.0, 0.0),
    1: (10.0, 10.0 * _SQRT3, 0.0),
    2: (-10.0, 10.0 * _SQRT3, 0.0),
    3: (-20.0, 0.0, 0.0),
}
_PARTIAL_PLACEMENTS = {
    1: ((0.0, 0.0, 1.0), math.pi / 3.0),
    2: ((0.0, 0.0, 1.0), 2.0 * math.pi / 3.0),
    3: ((0.0, 0.0, 1.0), math.pi),
}


def _blank(name):
    return Part(name=name, units=UnitSystem(length=mm, angle=degree),
                material=Material.aluminum(), registry=ColorRegistry())


def make_x_axis_circular_part():
    part = _blank('x_circ')
    z = 0.0 * mm

    @part.sketch(part.YZ_plane, name='pl')
    def pl(sk):
        sk.polyline([(-40 * mm, -40 * mm), (40 * mm, -40 * mm),
                     (40 * mm, 40 * mm), (-40 * mm, 40 * mm)])
        return sk

    part.extrude(pl, depth=8 * mm, name='Plate')

    @part.sketch(part.YZ_plane, name='h')
    def h(sk):
        sk.circle(sk.point(20 * mm, z, name='c'), 2 * mm, name='h')
        return sk

    hole = part.cut_extrude(h, depth=8 * mm, name='Hole')
    part.pattern_circular(hole, axis=part.axis.X, count=4, name='Ring')
    assert part.get_feature('Ring').params['axis'] == "ReferenceAxis('X')"
    return part


def make_unsigned_y_linear_part():
    part = _blank('y_lin')
    z = 0.0 * mm

    @part.sketch(part.XY_plane, name='pl')
    def pl(sk):
        sk.polyline([(z, z), (40 * mm, z), (40 * mm, 40 * mm), (z, 40 * mm)])
        return sk

    part.extrude(pl, depth=8 * mm, name='Plate')

    @part.sketch(part.XY_plane, name='h')
    def h(sk):
        sk.circle(sk.point(10 * mm, 5 * mm, name='c'), 2 * mm, name='h')
        return sk

    hole = part.cut_extrude(h, depth=8 * mm, name='Hole')
    part.pattern_linear(hole, direction='Y', spacing=12 * mm, count=3, name='Row')
    assert part.get_feature('Row').params['direction'] == 'Y'
    return part


def make_partial_sweep_part():
    part = _blank('partial')
    z = 0.0 * mm

    @part.sketch(part.XY_plane, name='pl')
    def pl(sk):
        sk.polyline([(-40 * mm, -40 * mm), (40 * mm, -40 * mm),
                     (40 * mm, 40 * mm), (-40 * mm, 40 * mm)])
        return sk

    part.extrude(pl, depth=8 * mm, name='Plate')

    @part.sketch(part.XY_plane, name='h')
    def h(sk):
        sk.circle(sk.point(20 * mm, z, name='c'), 2 * mm, name='h')
        return sk

    hole = part.cut_extrude(h, depth=8 * mm, name='Hole')
    part.pattern_circular(
        hole, axis=part.axis.Z, count=4, angle=180 * degree, name='Arc')
    return part


def _wall_point_mm(part, identifier):
    face = part.named_face(identifier)
    attrs = expected_attrs(face, part)
    assert attrs['kind'] == 'cylinder'
    return tuple(float(c) for c in attrs['point'])


def _assert_point(got, expected, *, abs=1e-9):
    assert len(got) == 3
    for a, b in zip(got, expected):
        assert a == pytest.approx(b, abs=abs), (got, expected)


def _assert_boxed_instance_samples_inside(part, tree):
    placeable = dict(placeable_entries(part))
    for leaf in tree.leaves:
        if not leaf.trusted or leaf.box is None:
            continue
        if '.instance_' not in leaf.name:
            continue
        for ident in leaf.face_ids:
            attrs = placeable.get(ident)
            if attrs is None:
                continue
            pt = sample_point_m(attrs)
            if pt is None:
                continue
            point = (float(pt[0]), float(pt[1]), float(pt[2]))
            assert leaf.box.distance_squared_to(point) == 0.0, (
                ident, point, leaf.box.min, leaf.box.max)


def _shift_box(raw, dx, dy, dz):
    lo, hi = raw
    return ((lo[0] + dx, lo[1] + dy, lo[2] + dz),
            (hi[0] + dx, hi[1] + dy, hi[2] + dz))


def _box_about_x(raw, theta):
    """AABB of ``raw`` after a right-handed rotation about +X. Local."""
    lo, hi = raw
    c, s = math.cos(theta), math.sin(theta)
    xs, ys, zs = [], [], []
    for x in (lo[0], hi[0]):
        for y in (lo[1], hi[1]):
            for z in (lo[2], hi[2]):
                xs.append(x)
                ys.append(y * c - z * s)
                zs.append(y * s + z * c)
    return ((min(xs), min(ys), min(zs)), (max(xs), max(ys), max(zs)))


def test_pattern_axis_unit_matches_principal_axis():
    cases = (
        ("ReferenceAxis('X')", (1.0, 0.0, 0.0)),
        ('Y', (0.0, 1.0, 0.0)),
        ('+Z', (0.0, 0.0, 1.0)),
        ('-X', (-1.0, 0.0, 0.0)),
        ('diag', None),
        (None, None),
    )
    for raw, want in cases:
        assert pattern_axis_unit(raw) == want
        assert propagation_axis_unit(raw) == want
        assert _principal_axis(raw) == want
        assert principal_axis(raw) == want
    assert pattern_axis_unit((0.0, 2.0, 0.0)) == (0.0, 1.0, 0.0)
    assert principal_axis((0.0, 2.0, 0.0)) is None
    assert _principal_axis((0.0, 2.0, 0.0)) is None


def test_circular_pattern_angles_partial_and_full():
    partial = {'count': 4, 'angle_rad': math.pi}
    assert circular_pattern_angles(partial) == (
        (1, math.pi / 3.0),
        (2, 2.0 * math.pi / 3.0),
        (3, math.pi),
    )
    full = {'count': 4, 'angle_rad': 2.0 * math.pi}
    assert circular_pattern_angles(full) == (
        (1, math.pi / 2.0),
        (2, math.pi),
        (3, 3.0 * math.pi / 2.0),
    )
    skipped = {'count': 4, 'angle_rad': math.pi, 'skip': [1]}
    assert circular_pattern_angles(skipped) == (
        (2, 2.0 * math.pi / 3.0),
        (3, math.pi),
    )


def test_instance_ids_grouped_once_without_prefix_collision():
    from kenforma.gpu.feature_bvh import _instance_ids_by_index
    stem = 'Row'
    ids = (
        'Row.instance_1.Hole.wall',
        'Row.instance_10.Hole.wall',
        'Row.instance_2.Hole.wall',
        'Row.instance_1.Hole.bottom',
        'Hole.wall',
        'Row.instance_x.Hole.wall',
    )
    grouped = _instance_ids_by_index(stem, ids)
    assert grouped[1] == ['Row.instance_1.Hole.wall',
                          'Row.instance_1.Hole.bottom']
    assert grouped[10] == ['Row.instance_10.Hole.wall']
    assert grouped[2] == ['Row.instance_2.Hole.wall']
    assert set(grouped) == {1, 2, 10}


def test_circular_placements_drop_dead_symmetric_read():
    src = inspect.getsource(
        __import__('kenforma.gpu.feature_bvh', fromlist=['_circular_instance_placements'])
        ._circular_instance_placements)
    assert '_ = bool' not in src
    assert "params.get('symmetric')" not in src


def test_x_axis_circular_bvh_pick_equals_linear():
    part = make_x_axis_circular_part()
    _assert_point(_wall_point_mm(part, 'Hole.wall'), _X_CIRC_WALL_MM[0])
    for idx, want in _X_CIRC_WALL_MM.items():
        ident = ('Hole.wall' if idx == 0
                 else f'Ring.instance_{idx}.Hole.wall')
        _assert_point(_wall_point_mm(part, ident), want)

    tree = FeatureBvh(part)
    seed = tree.leaf('Hole')
    assert seed is not None and seed.trusted and seed.raw_box is not None
    for idx, (axis, theta) in _X_CIRC_PLACEMENTS.items():
        leaf = tree.leaf(f'Ring.instance_{idx}')
        assert leaf is not None and leaf.trusted, idx
        assert axis == (1.0, 0.0, 0.0)
        assert theta == pytest.approx(idx * math.pi / 2.0, abs=1e-12)
        want_box = _box_about_x(seed.raw_box, theta)
        assert leaf.raw_box[0] == pytest.approx(want_box[0], abs=1e-12)
        assert leaf.raw_box[1] == pytest.approx(want_box[1], abs=1e-12)
        assert f'Ring.instance_{idx}.Hole.wall' in leaf.face_ids
        assert f'Ring.instance_{idx}.Hole.wall' not in tree.bucket_face_ids

    assert_bvh_matches_linear(part, min_checked=4, require_label=True)
    linear = FaceResolver(part, use_bvh=False)
    bvh = FaceResolver(part, use_bvh=True)
    for idx, point_mm in _X_CIRC_WALL_MM.items():
        ident = ('Hole.wall' if idx == 0
                 else f'Ring.instance_{idx}.Hole.wall')
        pt = sample_point_m(expected_attrs(part.named_face(ident), part))
        got_l, why_l = linear.resolve(pt)
        got_t, why_t = bvh.resolve(pt)
        assert got_l == got_t == ident, (idx, got_l, why_l, got_t, why_t)
    _assert_boxed_instance_samples_inside(part, tree)


def test_unsigned_y_linear_bvh_pick_equals_linear():
    part = make_unsigned_y_linear_part()
    for idx, want in _Y_LIN_WALL_MM.items():
        ident = ('Hole.wall' if idx == 0
                 else f'Row.instance_{idx}.Hole.wall')
        _assert_point(_wall_point_mm(part, ident), want)

    tree = FeatureBvh(part)
    seed = tree.leaf('Hole')
    assert seed is not None and seed.trusted and seed.raw_box is not None
    for idx, trans in _Y_LIN_TRANSLATIONS_M.items():
        leaf = tree.leaf(f'Row.instance_{idx}')
        assert leaf is not None and leaf.trusted, idx
        want_box = _shift_box(seed.raw_box, *trans)
        assert leaf.raw_box[0] == pytest.approx(want_box[0], abs=1e-12)
        assert leaf.raw_box[1] == pytest.approx(want_box[1], abs=1e-12)
        assert f'Row.instance_{idx}.Hole.wall' in leaf.face_ids

    assert_bvh_matches_linear(part, min_checked=3, require_label=True)
    linear = FaceResolver(part, use_bvh=False)
    bvh = FaceResolver(part, use_bvh=True)
    for idx, _point_mm in _Y_LIN_WALL_MM.items():
        ident = ('Hole.wall' if idx == 0
                 else f'Row.instance_{idx}.Hole.wall')
        pt = sample_point_m(expected_attrs(part.named_face(ident), part))
        got_l, why_l = linear.resolve(pt)
        got_t, why_t = bvh.resolve(pt)
        assert got_l == got_t == ident, (idx, got_l, why_l, got_t, why_t)
    _assert_boxed_instance_samples_inside(part, tree)


def test_partial_sweep_180_over_4_bvh_pick_equals_linear():
    part = make_partial_sweep_part()
    assert circular_pattern_angles(part.get_feature('Arc').params) == (
        (1, math.pi / 3.0),
        (2, 2.0 * math.pi / 3.0),
        (3, math.pi),
    )
    for idx, want in _PARTIAL_WALL_MM.items():
        ident = ('Hole.wall' if idx == 0
                 else f'Arc.instance_{idx}.Hole.wall')
        _assert_point(_wall_point_mm(part, ident), want)

    tree = FeatureBvh(part)
    for idx, (axis, theta) in _PARTIAL_PLACEMENTS.items():
        leaf = tree.leaf(f'Arc.instance_{idx}')
        assert leaf is not None and leaf.trusted, idx
        assert axis == (0.0, 0.0, 1.0)
        assert theta == pytest.approx(idx * math.pi / 3.0, abs=1e-12)
        assert f'Arc.instance_{idx}.Hole.wall' in leaf.face_ids

    assert_bvh_matches_linear(part, min_checked=4, require_label=True)
    _assert_boxed_instance_samples_inside(part, tree)


def test_binder_axis_drift_keeps_instances_in_bucket(monkeypatch):
    part = make_x_axis_circular_part()
    assert FeatureBvh(part).leaf('Ring.instance_1') is not None
    monkeypatch.setattr(
        'kenforma.geometry._propagation.pattern_axis_unit',
        lambda _value: (0.0, 0.0, 1.0))
    tree = FeatureBvh(part)
    assert tree.leaf('Ring.instance_1') is None
    assert any(ident.startswith('Ring.instance_')
               for ident in tree.bucket_face_ids)


def test_non_principal_axis_instance_does_not_resolve_to_seed():
    part = _blank('custom_axis')
    z = 0.0 * mm

    @part.sketch(part.XY_plane, name='pl')
    def pl(sk):
        sk.polyline([(z, z), (30 * mm, z), (30 * mm, 30 * mm), (z, 30 * mm)])
        return sk

    part.extrude(pl, depth=8 * mm, name='Plate')
    top = part.offset_plane(part.XY_plane, offset=8 * mm)

    @part.sketch(top, name='h')
    def h(sk):
        sk.circle(sk.point(10 * mm, 8 * mm, name='c'), 2 * mm, name='h')
        return sk

    hole = part.cut_extrude(h, depth=8 * mm, name='Hole')
    part.pattern_circular(hole, axis='diag', count=6, name='Custom')
    seed = expected_attrs(part.named_face('Hole.wall'), part)
    inst = expected_attrs(part.named_face('Custom.instance_1.Hole.wall'), part)
    assert seed['kind'] == 'cylinder'
    assert inst == {'kind': 'unknown'}
    assert inst != seed
    pt = sample_point_m(seed)
    got, _why = FaceResolver(part, use_bvh=False).resolve(pt)
    assert got == 'Hole.wall'
    assert got != 'Custom.instance_1.Hole.wall'
    placeable = dict(placeable_entries(part))
    assert 'Custom.instance_1.Hole.wall' not in placeable


def test_skipped_circular_index_does_not_resolve_to_seed():
    part = make_partial_sweep_part()
    part.get_feature('Arc').params['skip'] = [1]
    seed = expected_attrs(part.named_face('Hole.wall'), part)
    assert seed['kind'] == 'cylinder'
    node = part.get_feature('Arc')
    skipped = _apply_pattern_transform(dict(seed), node, 1)
    assert skipped == {'kind': 'unknown'}
    assert skipped != seed
    # Names can still exist after a late skip mutation; the binder
    # must not predict the seed on that index.
    inst = expected_attrs(part.named_face('Arc.instance_1.Hole.wall'), part)
    assert inst == {'kind': 'unknown'}
    assert inst != seed
    placeable = dict(placeable_entries(part))
    assert 'Arc.instance_1.Hole.wall' not in placeable
    pt = sample_point_m(seed)
    got, _why = FaceResolver(part, use_bvh=False).resolve(pt)
    assert got == 'Hole.wall'
    assert got != 'Arc.instance_1.Hole.wall'
    kept = expected_attrs(part.named_face('Arc.instance_2.Hole.wall'), part)
    assert kept['kind'] == 'cylinder'
    _assert_point(tuple(float(c) for c in kept['point']), _PARTIAL_WALL_MM[2])
    missing = _apply_pattern_transform(dict(seed), node, 99)
    assert missing == {'kind': 'unknown'}
    assert missing != seed


def _circular_theta_none_node():
    return SimpleNamespace(
        kind='pattern_circular',
        params={'axis': 'Z', 'count': 4, 'angle_rad': math.pi},
    )


def _linear_vec2_none_node():
    return SimpleNamespace(
        kind='pattern_linear',
        params={
            'direction': '+X',
            'spacing_si': 0.012,
            'count': 3,
            'direction_2': 'diag',
            'spacing_2_si': 0.010,
            'count_2': 2,
        },
    )


@pytest.mark.parametrize(
    'make_node, instance_idx',
    [
        pytest.param(_circular_theta_none_node, 99, id='circular_theta_none'),
        pytest.param(_linear_vec2_none_node, 4, id='linear_vec_2_none'),
    ],
)
def test_unread_pattern_branch_does_not_return_seed(make_node, instance_idx):
    seed = {
        'kind': 'cylinder',
        'point': (10.0, 5.0, 0.0),
        'axis': (0.0, 0.0, 1.0),
        'radius': 2.0,
    }
    got = _apply_pattern_transform(dict(seed), make_node(), instance_idx)
    assert got == {'kind': 'unknown'}
    assert got != seed


def test_unread_second_axis_instance_does_not_resolve_to_seed():
    part = _blank('grid2')
    z = 0.0 * mm

    @part.sketch(part.XY_plane, name='pl')
    def pl(sk):
        sk.polyline([(z, z), (40 * mm, z), (40 * mm, 40 * mm), (z, 40 * mm)])
        return sk

    part.extrude(pl, depth=8 * mm, name='Plate')

    @part.sketch(part.XY_plane, name='h')
    def h(sk):
        sk.circle(sk.point(10 * mm, 5 * mm, name='c'), 2 * mm, name='h')
        return sk

    hole = part.cut_extrude(h, depth=8 * mm, name='Hole')
    part.pattern_linear(
        hole, direction='Y', spacing=12 * mm, count=3,
        direction_2='diag', spacing_2=10 * mm, count_2=2, name='Grid')
    seed = expected_attrs(part.named_face('Hole.wall'), part)
    inst = expected_attrs(part.named_face('Grid.instance_4.Hole.wall'), part)
    assert seed['kind'] == 'cylinder'
    assert inst == {'kind': 'unknown'}
    assert inst != seed
    placeable = dict(placeable_entries(part))
    assert 'Grid.instance_4.Hole.wall' not in placeable
    pt = sample_point_m(seed)
    got, _why = FaceResolver(part, use_bvh=False).resolve(pt)
    assert got == 'Hole.wall'
    assert got != 'Grid.instance_4.Hole.wall'


def test_vector_linear_direction_is_transformed_by_binder():
    part = make_unsigned_y_linear_part()
    part.get_feature('Row').params['direction'] = (0.0, 1.0, 0.0)
    _assert_point(_wall_point_mm(part, 'Row.instance_1.Hole.wall'),
                  _Y_LIN_WALL_MM[1])
    _assert_point(_wall_point_mm(part, 'Row.instance_2.Hole.wall'),
                  _Y_LIN_WALL_MM[2])
    tree = FeatureBvh(part)
    assert tree.leaf('Row.instance_1') is None
    assert any(ident.startswith('Row.instance_')
               for ident in tree.bucket_face_ids)
