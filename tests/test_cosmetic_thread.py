"""Acceptance tests for Part.cosmetic_thread (API brief B9).

Tag only: stamps thread_* metadata on the face's owning feature.
No new FeatureNode kind, no solid change. Decision 5 pins use ``==``
on the quoted literal, not an imported constant.
"""

from __future__ import annotations

import warnings

import pytest

from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.part._threads import ThreadingMixin
from kenforma.runner import KenformaRunner
from kenforma.units import UnitSystem, inch, mm


_BOSS_SOURCE = """\
# Classification: UNCONTROLLED
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm

part = Part(
    name='pad',
    units=UnitSystem('mm', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)
r = 3.0 * mm

@part.sketch(part.XY_plane)
def pad_profile(sk):
    o = sk.point(0.0 * mm, 0.0 * mm)
    c = sk.circle(o, r, name='outline')
    sk.constrain(sk.fixed_point(o), sk.radius(c) == r)
    return sk

part.extrude(pad_profile, depth=8.0 * mm, name='Boss1')
part.cosmetic_thread('Boss1.side', spec='M6x1')
"""


def _make_part(units='mm'):
    return Part(
        name='t',
        units=UnitSystem(units, 'degree'),
        material=Material.aluminum(),
        registry=ColorRegistry(),
    )


def _boss(diameter_mm=6.0, depth_mm=10.0):
    """Circular extrude named Boss1. Side is Boss1.lateral (Ø = diameter_mm)."""
    part = _make_part()
    radius = (diameter_mm / 2.0) * mm

    @part.sketch(part.XY_plane)
    def boss_sk(sk):
        o = sk.point(0.0 * mm, 0.0 * mm)
        c = sk.circle(o, radius, name='outline')
        sk.constrain(sk.fixed_point(o), sk.radius(c) == radius)
        return sk

    part.extrude(boss_sk, depth=depth_mm * mm, name='Boss1')
    return part


def _plate_with_bore(diameter_mm=5.0):
    """20 mm plate with a circular through-cut named Bore (tap-drill sized)."""
    part = _make_part()

    @part.sketch(part.XY_plane)
    def plate_sk(sk):
        sk.polyline(
            [(0 * mm, 0 * mm), (20 * mm, 0 * mm),
             (20 * mm, 20 * mm), (0 * mm, 20 * mm)],
            name='plate',
        )
        return sk

    part.extrude(plate_sk, depth=8.0 * mm, name='Plate')
    radius = (diameter_mm / 2.0) * mm

    @part.sketch(part.offset_plane(part.XY_plane, offset=8.0 * mm))
    def bore_sk(sk):
        o = sk.point(10.0 * mm, 10.0 * mm)
        c = sk.circle(o, radius, name='bore')
        sk.constrain(sk.fixed_point(o), sk.radius(c) == radius)
        return sk

    part.cut_extrude(bore_sk, depth=10.0 * mm, name='Bore')
    return part


def _tube(inner_mm=6.0, outer_mm=20.0):
    """Annular extrude named Tube (inner bore + outer wall)."""
    part = _make_part()
    inner_r = (inner_mm / 2.0) * mm
    outer_r = (outer_mm / 2.0) * mm

    @part.sketch(part.XY_plane)
    def tube_sk(sk):
        o = sk.point(0.0 * mm, 0.0 * mm)
        outer = sk.circle(o, outer_r, name='outer')
        inner = sk.circle(o, inner_r, name='inner')
        sk.constrain(
            sk.fixed_point(o),
            sk.radius(outer) == outer_r,
            sk.radius(inner) == inner_r,
        )
        return sk

    part.extrude(tube_sk, depth=10.0 * mm, name='Tube')
    return part


def _pin_by_cut(pin_mm=6.0, pocket_mm=20.0):
    """Plate with an annular cut that leaves a standing pin (Trench)."""
    part = _make_part()

    @part.sketch(part.XY_plane)
    def plate_sk(sk):
        sk.polyline(
            [(0 * mm, 0 * mm), (40 * mm, 0 * mm),
             (40 * mm, 40 * mm), (0 * mm, 40 * mm)],
            name='plate',
        )
        return sk

    part.extrude(plate_sk, depth=8.0 * mm, name='Plate')
    pin_r = (pin_mm / 2.0) * mm
    pocket_r = (pocket_mm / 2.0) * mm

    @part.sketch(part.offset_plane(part.XY_plane, offset=8.0 * mm))
    def trench_sk(sk):
        o = sk.point(20.0 * mm, 20.0 * mm)
        outer = sk.circle(o, pocket_r, name='pocket')
        inner = sk.circle(o, pin_r, name='pin')
        sk.constrain(
            sk.fixed_point(o),
            sk.radius(outer) == pocket_r,
            sk.radius(inner) == pin_r,
        )
        return sk

    part.cut_extrude(trench_sk, depth=10.0 * mm, name='Trench')
    return part


def _plate_with_sketch_hole(diameter_mm=6.0):
    """Rectangular extrude whose sketch has one inner circle (a hole)."""
    part = _make_part()
    radius = (diameter_mm / 2.0) * mm

    @part.sketch(part.XY_plane)
    def plate_sk(sk):
        sk.polyline(
            [(0 * mm, 0 * mm), (40 * mm, 0 * mm),
             (40 * mm, 20 * mm), (0 * mm, 20 * mm)],
            name='outline',
        )
        o = sk.point(10.0 * mm, 10.0 * mm)
        c = sk.circle(o, radius, name='hole')
        sk.constrain(sk.fixed_point(o), sk.radius(c) == radius)
        return sk

    part.extrude(plate_sk, depth=8.0 * mm, name='Plate')
    return part


def _plate_with_two_holes():
    """Rectangular extrude with two non-coaxial inner circles."""
    part = _make_part()
    small = 2.5 * mm
    large = 5.0 * mm

    @part.sketch(part.XY_plane)
    def plate_sk(sk):
        sk.polyline(
            [(0 * mm, 0 * mm), (40 * mm, 0 * mm),
             (40 * mm, 20 * mm), (0 * mm, 20 * mm)],
            name='outline',
        )
        o1 = sk.point(10.0 * mm, 10.0 * mm)
        c1 = sk.circle(o1, small, name='small')
        o2 = sk.point(30.0 * mm, 10.0 * mm)
        c2 = sk.circle(o2, large, name='large')
        sk.constrain(
            sk.fixed_point(o1), sk.radius(c1) == small,
            sk.fixed_point(o2), sk.radius(c2) == large,
        )
        return sk

    part.extrude(plate_sk, depth=8.0 * mm, name='Plate')
    return part


def _box():
    """Rectangular extrude named Box — sides are Box.side_N, not .lateral."""
    part = _make_part()

    @part.sketch(part.XY_plane)
    def box_sk(sk):
        sk.polyline(
            [(0 * mm, 0 * mm), (20 * mm, 0 * mm),
             (20 * mm, 10 * mm), (0 * mm, 10 * mm)],
            name='outline',
        )
        return sk

    part.extrude(box_sk, depth=8.0 * mm, name='Box')
    return part


def _block_with_thread_hole():
    part = _make_part()

    @part.sketch(part.XY_plane)
    def block_sk(sk):
        sk.polyline(
            [(0 * mm, 0 * mm), (40 * mm, 0 * mm),
             (40 * mm, 40 * mm), (0 * mm, 40 * mm)],
            name='outline',
        )
        return sk

    part.extrude(block_sk, depth=20.0 * mm, name='Block')
    bore = part.thread_hole(
        plane=part.XY_plane,
        center=(20.0 * mm, 20.0 * mm),
        spec='M8x1.25',
        depth=15.0 * mm,
        chamfer=False,
    )
    return part, bore


def test_cosmetic_thread_on_boss_stamps_external_params():
    part = _boss()
    node = part.cosmetic_thread('Boss1.side', spec='M6x1')
    assert node is part.get_feature('Boss1')
    assert node.params['thread_spec'] == 'M6'
    assert node.params['thread_spec_authored'] == 'M6x1'
    assert node.params['thread_hand'] == 'right'
    assert node.params['thread_standard'] == 'ISO'
    assert node.params['thread_major_si'] == pytest.approx(0.006)
    assert node.params['thread_minor_si'] == pytest.approx(
        0.19360111201848237 * 0.0254)
    assert node.params['thread_pitch_si'] == pytest.approx(0.001)
    assert node.params['thread_depth_si'] == pytest.approx(0.0)
    assert node.params['thread_through'] is True
    assert node.params['thread_blind'] is False
    assert node.params['thread_internal'] is False
    assert node.params['thread_face'] == 'Boss1.lateral'
    assert node.params['thread_cosmetic'] is True


def test_cosmetic_thread_in_bore_is_internal():
    part = _plate_with_bore()
    node = part.cosmetic_thread('Bore.wall', spec='M6x1')
    assert node is part.get_feature('Bore')
    assert node.params['thread_internal'] is True
    assert node.params['thread_spec'] == 'M6'
    assert node.params['thread_spec_authored'] == 'M6x1'
    assert node.params['thread_through'] is True
    assert node.params['thread_face'] == 'Bore.wall'


def test_cosmetic_thread_tube_inner_is_internal():
    part = _tube()
    node = part.cosmetic_thread('Tube.lateral_inner', spec='M6x1')
    assert node is part.get_feature('Tube')
    assert node.params['thread_internal'] is True
    assert node.params['thread_face'] == 'Tube.lateral_inner'


def test_cosmetic_thread_tube_outer_is_external():
    part = _tube()
    node = part.cosmetic_thread('Tube.lateral_outer', spec='M20')
    assert node is part.get_feature('Tube')
    assert node.params['thread_internal'] is False
    assert node.params['thread_face'] == 'Tube.lateral_outer'


def test_cosmetic_thread_cut_pin_is_external():
    part = _pin_by_cut()
    node = part.cosmetic_thread('Trench.wall_inner', spec='M6x1')
    assert node is part.get_feature('Trench')
    assert node.params['thread_internal'] is False
    assert node.params['thread_face'] == 'Trench.wall_inner'


def test_cosmetic_thread_cut_pocket_is_internal():
    part = _pin_by_cut()
    node = part.cosmetic_thread('Trench.wall_outer', spec='M20')
    assert node is part.get_feature('Trench')
    assert node.params['thread_internal'] is True
    assert node.params['thread_face'] == 'Trench.wall_outer'


def test_cosmetic_thread_sketch_hole_is_internal():
    part = _plate_with_sketch_hole()
    node = part.cosmetic_thread('Plate.inner_lateral_0', spec='M6x1')
    assert node is part.get_feature('Plate')
    assert node.params['thread_internal'] is True
    assert node.params['thread_face'] == 'Plate.inner_lateral_0'


def test_cosmetic_thread_two_holes_both_internal():
    small = _plate_with_two_holes()
    small_node = small.cosmetic_thread('Plate.inner_lateral_0', spec='M5')
    assert small_node.params['thread_internal'] is True
    large = _plate_with_two_holes()
    large_node = large.cosmetic_thread('Plate.inner_lateral_1', spec='M10')
    assert large_node.params['thread_internal'] is True


def test_cosmetic_thread_planar_face_refuses():
    part = _boss()
    with pytest.raises(ValueError) as caught:
        part.cosmetic_thread('Boss1.top', spec='M6x1')
    assert str(caught.value) == (
        "cosmetic_thread needs a cylindrical face; Boss1.top is planar."
    )


def test_cosmetic_thread_twice_refuses():
    part = _boss()
    part.cosmetic_thread('Boss1.side', spec='M6x1')
    with pytest.raises(ValueError) as caught:
        part.cosmetic_thread('Boss1.side', spec='M6x1')
    assert str(caught.value) == (
        "Boss1.side already has thread M6x1; remove it first."
    )


def test_cosmetic_thread_twice_quotes_existing_spec():
    part = _boss()
    part.cosmetic_thread('Boss1.side', spec='M6x1')
    with pytest.raises(ValueError) as caught:
        part.cosmetic_thread('Boss1.side', spec='M8')
    assert str(caught.value) == (
        "Boss1.side already has thread M6x1; remove it first."
    )


def test_cosmetic_thread_misfit_warns():
    part = _boss(diameter_mm=6.0)
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter('always')
        part.cosmetic_thread('Boss1.side', spec='M20')
    misfit = [w for w in caught if issubclass(w.category, UserWarning)
              and 'does not fit' in str(w.message)]
    assert misfit, 'expected a UserWarning for a misfit spec'
    assert str(misfit[0].message) == "M20 does not fit Boss1.side (Ø6)."


def test_cosmetic_thread_no_geometry_change():
    part = _boss()
    before = part.geometry_hash
    n_features = len(part._features)
    faces = {face.identifier for face in part.named_faces()}
    part.cosmetic_thread('Boss1.side', spec='M6x1')
    assert part.geometry_hash == before
    assert len(part._features) == n_features
    assert {face.identifier for face in part.named_faces()} == faces


def test_thread_hole_digest_includes_thread_keys():
    part, bore = _block_with_thread_hole()
    assert not bore.params.get('thread_cosmetic')
    hashed = part.geometry_hash
    bore.params['thread_hand'] = 'left'
    assert part.geometry_hash != hashed


def test_thread_bolt_digest_includes_thread_keys():
    part = _make_part()
    node = part.thread_bolt(
        spec='M8x1.25', length=30.0 * mm, thread_length=20.0 * mm, head='hex')
    assert not node.params.get('thread_cosmetic')
    hashed = part.geometry_hash
    node.params['thread_hand'] = 'left'
    assert part.geometry_hash != hashed


def test_old_build_message_cosmetic_thread(tmp_path, monkeypatch):
    monkeypatch.delattr(ThreadingMixin, 'cosmetic_thread')
    path = tmp_path / 'old_cosmetic.kenforma'
    path.write_text(_BOSS_SOURCE, encoding="utf-8")
    result = KenformaRunner().run(str(path))
    assert result.errors == [
        "Execution error: 'Part' object has no attribute 'cosmetic_thread'"
    ]


def test_cosmetic_thread_runner_replay(tmp_path):
    path = tmp_path / 'boss.kenforma'
    path.write_text(_BOSS_SOURCE, encoding="utf-8")
    result = KenformaRunner().run(str(path))
    assert result.success
    node = result.part.get_feature('Boss1')
    assert node.params['thread_spec'] == 'M6'
    assert node.params['thread_spec_authored'] == 'M6x1'
    assert node.params['thread_cosmetic'] is True
    assert node.params['thread_internal'] is False
    assert node.params['thread_face'] == 'Boss1.lateral'


def test_cosmetic_thread_undo_restores_owner():
    part = _boss()
    node = part.cosmetic_thread('Boss1.side', spec='M6x1')
    assert node.params['thread_spec'] == 'M6'
    assert part.undo() is True
    restored = part.get_feature('Boss1')
    assert 'thread_spec' not in restored.params
    assert 'thread_cosmetic' not in restored.params


def test_cosmetic_thread_save_load_round_trip(tmp_path):
    path = tmp_path / 'boss.kenforma'
    path.write_text(_BOSS_SOURCE, encoding='utf-8')
    first = KenformaRunner().run(str(path))
    second = KenformaRunner().run(str(path))
    assert first.success and second.success
    a = first.part.get_feature('Boss1').params
    b = second.part.get_feature('Boss1').params
    assert a['thread_spec'] == b['thread_spec'] == 'M6'
    assert a['thread_spec_authored'] == b['thread_spec_authored'] == 'M6x1'
    assert a['thread_internal'] is b['thread_internal'] is False
    assert first.part.geometry_hash == second.part.geometry_hash


def test_cosmetic_thread_survives_rollback():
    part = _boss()
    part.cosmetic_thread('Boss1.side', spec='M6x1')

    @part.sketch(part.XY_plane)
    def later_sk(sk):
        sk.polyline(
            [(20 * mm, 0 * mm), (30 * mm, 0 * mm),
             (30 * mm, 10 * mm), (20 * mm, 10 * mm)],
            name='later',
        )
        return sk

    part.extrude(later_sk, depth=4.0 * mm, name='Later')
    part.rollback_to('Boss1')
    held = part.get_feature('Boss1')
    assert held.params['thread_spec'] == 'M6'
    assert held.params['thread_cosmetic'] is True
    part.rollback_to(None)
    assert part.get_feature('Boss1').params['thread_spec'] == 'M6'


def test_cosmetic_thread_survives_suppress():
    part = _boss()
    node = part.cosmetic_thread('Boss1.side', spec='M6x1')
    part.suppress(node)
    held = part.get_feature('Boss1')
    assert held.suppressed is True
    assert held.params['thread_spec'] == 'M6'
    assert held.params['thread_spec_authored'] == 'M6x1'
    assert held.params['thread_cosmetic'] is True


def test_cosmetic_thread_accepts_named_face():
    part = _boss()
    face = part.named_face('Boss1.lateral')
    node = part.cosmetic_thread(face, spec='M6x1')
    assert node is part.get_feature('Boss1')
    assert node.params['thread_face'] == 'Boss1.lateral'
    assert node.params['thread_spec'] == 'M6'
    assert node.params['thread_spec_authored'] == 'M6x1'


def test_cosmetic_thread_blind_depth():
    part = _boss()
    node = part.cosmetic_thread('Boss1.side', spec='M6x1', depth=5.0 * mm)
    assert node.params['thread_through'] is False
    assert node.params['thread_blind'] is True
    assert node.params['thread_depth_si'] == pytest.approx(0.005)


def test_cosmetic_thread_inch_spec():
    part = _make_part('inch')
    radius = 0.125 * inch

    @part.sketch(part.XY_plane)
    def boss_sk(sk):
        o = sk.point(0.0 * inch, 0.0 * inch)
        c = sk.circle(o, radius, name='outline')
        sk.constrain(sk.fixed_point(o), sk.radius(c) == radius)
        return sk

    part.extrude(boss_sk, depth=0.5 * inch, name='Boss1')
    node = part.cosmetic_thread('Boss1.side', spec='1/4-20')
    assert node.params['thread_spec'] == '1/4-20'
    assert node.params['thread_standard'] == 'UN'
    assert node.params['thread_internal'] is False
    assert node.params['thread_major_si'] == pytest.approx(0.25 * 0.0254)


def test_cosmetic_thread_side_miss_without_lateral():
    part = _box()
    with pytest.raises(KeyError):
        part.cosmetic_thread('Box.side', spec='M6x1')


def test_cosmetic_thread_missing_owner(monkeypatch):
    part = _boss()
    face = part.named_face('Boss1.lateral')
    monkeypatch.setattr(
        'kenforma.part.feature_names.lookup_face_source',
        lambda *_a, **_k: None,
    )
    monkeypatch.setattr(part, 'get_feature', lambda *_a, **_k: None)
    with pytest.raises(ValueError) as caught:
        part._cosmetic_thread_owner(face, 'Boss1.side')
    assert str(caught.value) == (
        "cosmetic_thread cannot find the owner of Boss1.side."
    )


def test_cosmetic_thread_ambiguous_owner(monkeypatch):
    part = _boss()
    face = part.named_face('Boss1.lateral')
    dummy = type('N', (), {'kind': 'extrude', 'params': {}, 'name': 'Other'})()
    monkeypatch.setattr(
        'kenforma.part.feature_names.lookup_face_source',
        lambda *_a, **_k: dummy,
    )
    with pytest.raises(ValueError) as caught:
        part._cosmetic_thread_owner(face, 'Boss1.side')
    assert str(caught.value) == (
        "cosmetic_thread cannot choose an owner for Boss1.side."
    )


def test_cosmetic_thread_refuses_nonpositive_depth():
    part = _boss()
    with pytest.raises(ValueError) as caught:
        part.cosmetic_thread('Boss1.side', spec='M6x1', depth=0.0 * mm)
    assert str(caught.value) == (
        "cosmetic_thread depth must be greater than 0."
    )


def test_cosmetic_thread_refuses_depth_longer_than_face():
    part = _boss(depth_mm=10.0)
    with pytest.raises(ValueError) as caught:
        part.cosmetic_thread('Boss1.side', spec='M6x1', depth=20.0 * mm)
    assert str(caught.value) == (
        "cosmetic_thread depth is longer than Boss1.side."
    )


def test_cosmetic_thread_refuses_name():
    part = _boss()
    with pytest.raises(ValueError) as caught:
        part.cosmetic_thread('Boss1.side', spec='M6x1', name='Tap')
    assert str(caught.value) == (
        "cosmetic_thread does not take name=; "
        "the existing feature keeps its name."
    )
