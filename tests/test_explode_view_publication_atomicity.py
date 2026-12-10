"""Rejected explode-view authoring and load must not publish partial state.

Bulk ``explode_view(..., steps=)`` used to register the name before
later specs were validated, so a valid first step and a bad second
step left a partial view. ``load_explode_state`` used to clear the
old display and replace ``_explode_views`` before ``apply_explode``
validated the active steps, so a payload that parsed and then failed
late destroyed the previous views.

Both paths must raise the existing sentences and leave the registry,
active selection, tween, display, bounds, and solved transforms as
they were. Inactive stored views stay lazy: they are not refused at
load when they are not the selected active name.

The restore-on-apply-refusal branch is otherwise unreachable: the
pre-check catches every known apply refusal before the registry is
replaced. Injected apply failures after that check has passed must
still restore the previous publication and re-raise unchanged.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

from kenforma.assembly import (
    Assembly,
    ExplodeError,
    ExplodeStep,
    PartInstance,
    explode_state_hash,
    instance_display_bbox,
    instance_display_transform,
    instance_solved_transform,
)
from kenforma.assembly import explode as explode_mod
from kenforma.assembly.explode import (
    ExplodeView,
    _apply_explode_fraction,
    explode_state,
)
from kenforma.units import UnitSystem, mm


UNKNOWN_INSTANCE_PIN = "Explode step names unknown instance 'ghost'."
ZERO_DIRECTION_PIN = 'Explode step has a zero-length direction.'
DUPLICATE_VIEW_PIN = "Explode view 'new' already exists."
INJECTED_APPLY_PIN = 'Injected apply refusal after explode registry swap.'
UNKNOWN_INSTANCE_CODE = 'unknown_instance'
ZERO_DIRECTION_CODE = 'zero_direction'
DUPLICATE_VIEW_CODE = 'duplicate_view'
INJECTED_APPLY_CODE = ExplodeError.UNKNOWN_VIEW
INCOMING_VIEW = 'incoming'
TWEEN_FRACTION = 0.25
KEEP_DISTANCE = 20.0 * mm
NEW_DISTANCE = 12.0 * mm


class _Cube:
    """10 mm cube whose AABB is feature-tree cheap (no OCC)."""

    def __init__(self, name='cube', side=0.010):
        self.name = name
        self._side = float(side)

    def bbox_si(self):
        s = self._side
        return (0.0, 0.0, 0.0), (s, s, s)

    def named_face(self, name):
        return type('Face', (), {'identifier': name, 'edges': ()})()


def _units():
    return UnitSystem('mm', 'degree')


def _assembly():
    return Assembly(name='explode_publish', units=_units())


def _attach(assembly, name, tx=0.0, ty=0.0, tz=0.0, part=None):
    inst = PartInstance(name, Path(f'{name}.kenforma'), part, assembly._units)
    inst.transform[0, 3] = float(tx)
    inst.transform[1, 3] = float(ty)
    inst.transform[2, 3] = float(tz)
    inst._initial_transform = inst.transform.copy()
    inst._assembly = assembly
    assembly._bind_visibility_clock(inst)
    inst._slot_index = len(assembly._instances)
    assembly._instances.append(inst)
    return inst


def _seed_visible_keep(assembly, *, tween=False):
    base = _attach(assembly, 'base', part=_Cube('base'))
    cover = _attach(assembly, 'cover', tz=0.012, part=_Cube('cover'))
    assembly.explode_view('keep').step(
        instances=['cover'], direction='+Z', distance=KEEP_DISTANCE,
    )
    assembly.apply_explode('keep')
    if tween:
        _apply_explode_fraction(assembly, 'keep', TWEEN_FRACTION)
        assert assembly._explode_tween == ('keep', TWEEN_FRACTION)
    return base, cover


def _picture(assembly):
    views = tuple(
        (view.name, tuple(step.to_dict() for step in view.steps))
        for view in assembly.explode_views
    )
    solved = {
        inst.name: np.array(inst.transform, dtype=np.float64, copy=True)
        for inst in assembly.instances
    }
    display = {
        inst.name: instance_display_transform(inst)
        for inst in assembly.instances
    }
    bounds = {
        inst.name: instance_display_bbox(inst)
        for inst in assembly.instances
    }
    return {
        'views': views,
        'names': tuple(name for name, _steps in views),
        'active': assembly.active_explode,
        'tween': getattr(assembly, '_explode_tween', None),
        'hash': explode_state_hash(assembly),
        'state': explode_state(assembly),
        'solved': solved,
        'solved_blob': b''.join(
            np.asarray(inst.transform, dtype=np.float64).tobytes()
            for inst in assembly.instances
        ),
        'display': display,
        'bounds': bounds,
    }


def _assert_picture_intact(assembly, before):
    after = _picture(assembly)
    assert after['names'] == before['names']
    assert after['views'] == before['views']
    assert after['active'] == before['active']
    assert after['tween'] == before['tween']
    assert after['hash'] == before['hash']
    assert after['state'] == before['state']
    assert after['solved_blob'] == before['solved_blob']
    for name, snap in before['solved'].items():
        np.testing.assert_array_equal(after['solved'][name], snap)
        np.testing.assert_array_equal(
            instance_solved_transform(assembly.instances[
                [inst.name for inst in assembly.instances].index(name)
            ]),
            snap,
        )
    for name, snap in before['display'].items():
        np.testing.assert_array_equal(after['display'][name], snap)
    assert after['bounds'] == before['bounds']
    assert 'new' not in after['names']
    assert 'bad' not in after['names']
    assert INCOMING_VIEW not in after['names']


def _valid_cover_spec():
    return dict(instances=['cover'], direction='+Z', distance=NEW_DISTANCE)


def _valid_base_spec():
    return dict(instances=['base'], direction='+X', distance=10.0 * mm)


def _ghost_spec():
    return dict(instances=['ghost'], direction='+X', distance=10.0 * mm)


def _zero_direction_spec():
    return dict(
        instances=['cover'],
        direction=(0.0, 0.0, 0.0),
        distance=10.0 * mm,
    )


def _unknown_active_payload():
    return {
        'explode_views': [{
            'name': 'bad',
            'steps': [{
                'instances': ['ghost'],
                'distance_si': 0.010,
                'direction': [1.0, 0.0, 0.0],
            }],
        }],
        'active_explode': 'bad',
    }


def _zero_direction_active_payload():
    return {
        'explode_views': [{
            'name': 'bad',
            'steps': [{
                'instances': ['cover'],
                'distance_si': 0.010,
                'direction': [0.0, 0.0, 0.0],
            }],
        }],
        'active_explode': 'bad',
    }


def _valid_incoming_payload():
    return {
        'explode_views': [{
            'name': INCOMING_VIEW,
            'steps': [{
                'instances': ['cover'],
                'distance_si': 0.012,
                'direction': [0.0, 0.0, 1.0],
            }],
        }],
        'active_explode': INCOMING_VIEW,
    }


def _invalid_radial_active_payload():
    return {
        'explode_views': [{
            'name': 'bad',
            'steps': [{
                'instances': ['only'],
                'distance_si': 0.010,
                'direction': None,
                'radial': True,
                'axis': None,
                'center': [0.0, 0.0, 0.0],
            }],
        }],
        'active_explode': 'bad',
    }


def _assert_from_dict_accepts(assembly, payload):
    parsed = [
        ExplodeView.from_dict(assembly, item)
        for item in payload.get('explode_views') or ()
    ]
    assert parsed
    assert parsed[0].steps
    assert parsed[0].steps[0].distance_si > 0.0
    return parsed


class TestBulkAuthoringDoesNotPublishPartialViews:
    def test_later_unknown_instance_leaves_no_name(self):
        asm = _assembly()
        _seed_visible_keep(asm)
        before = _picture(asm)

        with pytest.raises(ExplodeError) as caught:
            asm.explode_view('new', steps=[
                _valid_base_spec(),
                _ghost_spec(),
            ])
        assert str(caught.value) == UNKNOWN_INSTANCE_PIN
        assert caught.value.code == UNKNOWN_INSTANCE_CODE
        _assert_picture_intact(asm, before)
        assert [step.instances for view in asm.explode_views for step in view.steps] == [
            ('cover',),
        ]

        created = asm.explode_view('new', steps=[_valid_cover_spec()])
        assert created.name == 'new'
        assert [view.name for view in asm.explode_views] == ['keep', 'new']
        assert created.steps[0].instances == ('cover',)

        with pytest.raises(ExplodeError) as dup:
            asm.explode_view('new', steps=[_valid_base_spec()])
        assert str(dup.value) == DUPLICATE_VIEW_PIN
        assert dup.value.code == DUPLICATE_VIEW_CODE
        assert [view.name for view in asm.explode_views] == ['keep', 'new']
        returned = asm.explode_view('new')
        assert returned is created

    def test_later_zero_direction_leaves_no_name(self):
        asm = _assembly()
        _seed_visible_keep(asm)
        before = _picture(asm)

        with pytest.raises(ExplodeError) as caught:
            asm.explode_view('new', steps=[
                _valid_cover_spec(),
                _zero_direction_spec(),
            ])
        assert str(caught.value) == ZERO_DIRECTION_PIN
        assert caught.value.code == ZERO_DIRECTION_CODE
        _assert_picture_intact(asm, before)

        created = asm.explode_view('new', steps=[_valid_cover_spec()])
        assert created.name == 'new'
        with pytest.raises(ExplodeError) as dup:
            asm.explode_view('new', steps=[_valid_cover_spec()])
        assert str(dup.value) == DUPLICATE_VIEW_PIN
        assert dup.value.code == DUPLICATE_VIEW_CODE

    def test_later_unknown_explode_step_object_leaves_no_name(self):
        asm = _assembly()
        _seed_visible_keep(asm)
        before = _picture(asm)
        ok = ExplodeStep(
            instances=('base',),
            distance_si=0.010,
            direction=(1.0, 0.0, 0.0),
        )
        ghost = ExplodeStep(
            instances=('ghost',),
            distance_si=0.010,
            direction=(1.0, 0.0, 0.0),
        )

        with pytest.raises(ExplodeError) as caught:
            asm.explode_view('new', steps=[ok, ghost])
        assert str(caught.value) == UNKNOWN_INSTANCE_PIN
        assert caught.value.code == UNKNOWN_INSTANCE_CODE
        _assert_picture_intact(asm, before)

        created = asm.explode_view('new', steps=[ok])
        assert created.steps == [ok]
        with pytest.raises(ExplodeError) as dup:
            asm.explode_view('new', steps=[ok])
        assert str(dup.value) == DUPLICATE_VIEW_PIN
        assert dup.value.code == DUPLICATE_VIEW_CODE


class TestLoadDoesNotReplaceViewsOnLateActiveFailure:
    def test_unknown_active_instance_keeps_old_views_and_tween(self):
        asm = _assembly()
        _seed_visible_keep(asm, tween=True)
        before = _picture(asm)
        payload = _unknown_active_payload()
        parsed = _assert_from_dict_accepts(asm, payload)
        assert parsed[0].steps[0].instances == ('ghost',)

        with pytest.raises(ExplodeError) as caught:
            asm.load_explode_state(payload)
        assert str(caught.value) == UNKNOWN_INSTANCE_PIN
        assert caught.value.code == UNKNOWN_INSTANCE_CODE
        _assert_picture_intact(asm, before)

    def test_zero_direction_active_keeps_old_views(self):
        asm = _assembly()
        _seed_visible_keep(asm, tween=True)
        before = _picture(asm)
        payload = _zero_direction_active_payload()
        parsed = _assert_from_dict_accepts(asm, payload)
        assert parsed[0].steps[0].direction == (0.0, 0.0, 0.0)
        assert parsed[0].steps[0].distance_si == 0.010

        with pytest.raises(ExplodeError) as caught:
            asm.load_explode_state(payload)
        assert str(caught.value) == ZERO_DIRECTION_PIN
        assert caught.value.code == ZERO_DIRECTION_CODE
        _assert_picture_intact(asm, before)

    def test_invalid_active_radial_keeps_old_views(self):
        asm = _assembly()
        # No part: the geometric centre is the frame origin, so a
        # radial step about (0,0,0) is the existing apply-time
        # zero-direction refusal.
        only = _attach(asm, 'only')
        asm.explode_view('keep').step(
            instances=['only'], direction='+X', distance=KEEP_DISTANCE,
        )
        asm.apply_explode('keep')
        _apply_explode_fraction(asm, 'keep', TWEEN_FRACTION)
        before = _picture(asm)
        payload = _invalid_radial_active_payload()
        parsed = _assert_from_dict_accepts(asm, payload)
        assert parsed[0].steps[0].radial is True
        assert parsed[0].steps[0].distance_si > 0.0

        with pytest.raises(ExplodeError) as caught:
            asm.load_explode_state(payload)
        assert str(caught.value) == ZERO_DIRECTION_PIN
        assert caught.value.code == ZERO_DIRECTION_CODE
        _assert_picture_intact(asm, before)
        np.testing.assert_array_equal(
            instance_solved_transform(only), before['solved']['only'],
        )


class TestSuccessfulLoadAndLazyInactiveViews:
    def test_successful_load_applies_active_and_clears_tween(self):
        src = _assembly()
        _seed_visible_keep(src)
        src.explode_view('inspect').step(
            instances=['base'], direction='+X', distance=8.0 * mm,
        )
        src.apply_explode('inspect')
        payload = src.to_dict()
        assert payload['active_explode'] == 'inspect'

        dst = _assembly()
        _seed_visible_keep(dst, tween=True)
        assert dst._explode_tween == ('keep', TWEEN_FRACTION)
        dst.load_explode_state(payload)
        assert dst.active_explode == 'inspect'
        assert getattr(dst, '_explode_tween', None) is None
        assert [view.name for view in dst.explode_views] == ['keep', 'inspect']
        cover = next(inst for inst in dst.instances if inst.name == 'cover')
        base = next(inst for inst in dst.instances if inst.name == 'base')
        np.testing.assert_array_equal(
            instance_display_transform(cover),
            instance_solved_transform(cover),
        )
        np.testing.assert_allclose(
            instance_display_transform(base)[:3, 3],
            instance_solved_transform(base)[:3, 3] + np.array([0.008, 0.0, 0.0]),
            atol=1e-15,
        )

    def test_load_with_no_active_view_keeps_lazy_unknown_instance(self):
        asm = _assembly()
        _seed_visible_keep(asm)
        payload = {
            'explode_views': [{
                'name': 'lazy',
                'steps': [{
                    'instances': ['ghost'],
                    'distance_si': 0.010,
                    'direction': [1.0, 0.0, 0.0],
                }],
            }],
            'active_explode': None,
        }
        parsed = _assert_from_dict_accepts(asm, payload)
        assert parsed[0].steps[0].instances == ('ghost',)
        asm.load_explode_state(payload)
        assert [view.name for view in asm.explode_views] == ['lazy']
        assert asm.active_explode is None
        assert getattr(asm, '_explode_tween', None) is None
        for inst in asm.instances:
            np.testing.assert_array_equal(
                instance_display_transform(inst),
                instance_solved_transform(inst),
            )

    def test_create_or_return_empty_view_still_registers(self):
        asm = _assembly()
        _attach(asm, 'base', part=_Cube('base'))
        first = asm.explode_view('service')
        again = asm.explode_view('service')
        assert first is again
        assert [view.name for view in asm.explode_views] == ['service']
        assert first.steps == []


class TestLoadRestoresPublicationWhenApplyRefusesAfterValidation:
    """Pre-check can pass and apply can still refuse after the swap."""

    def _seed_and_payload(self):
        asm = _assembly()
        _seed_visible_keep(asm, tween=True)
        keep_view = asm._explode_views['keep']
        previous = {
            'keep_view': keep_view,
            'cache': asm._explode_offset_cache,
            'tween': asm._explode_tween,
            'vis': int(asm._visibility_clock.generation),
            'gen': int(asm._explode_generation),
            'picture': _picture(asm),
        }
        payload = _valid_incoming_payload()
        parsed = _assert_from_dict_accepts(asm, payload)
        assert parsed[0].name == INCOMING_VIEW
        assert parsed[0].steps[0].instances == ('cover',)
        assert parsed[0].steps[0].distance_si == 0.012
        return asm, payload, previous

    def _assert_restored(self, asm, previous, caught, injected, order):
        assert caught.value is injected
        assert str(caught.value) == INJECTED_APPLY_PIN
        assert caught.value.code == INJECTED_APPLY_CODE
        assert order[0] == ('compute', INCOMING_VIEW)
        assert 'apply' in order
        _assert_picture_intact(asm, previous['picture'])
        assert [view.name for view in asm.explode_views] == ['keep']
        assert INCOMING_VIEW not in asm._explode_views
        assert asm._explode_views['keep'] is previous['keep_view']
        assert asm._explode_offset_cache is previous['cache']
        assert asm._explode_tween is previous['tween']
        assert asm.active_explode == 'keep'
        assert int(asm._visibility_clock.generation) > previous['vis']
        assert int(asm._explode_generation) > previous['gen']

    def test_injected_apply_refusal_restores_registry_overlay_and_active(
            self, monkeypatch):
        asm, payload, previous = self._seed_and_payload()
        order = []
        injected = ExplodeError(INJECTED_APPLY_CODE, INJECTED_APPLY_PIN)
        real_compute = explode_mod.compute_explode_offsets

        def counting_compute(assembly, view):
            order.append(('compute', view.name))
            return real_compute(assembly, view)

        def refusing_apply(assembly, name):
            order.append('apply')
            assert name == INCOMING_VIEW
            assert INCOMING_VIEW in assembly._explode_views
            assert 'keep' not in assembly._explode_views
            raise injected

        monkeypatch.setattr(
            explode_mod, 'compute_explode_offsets', counting_compute)
        monkeypatch.setattr(explode_mod, 'apply_explode', refusing_apply)

        with pytest.raises(ExplodeError) as caught:
            asm.load_explode_state(payload)
        assert order == [('compute', INCOMING_VIEW), 'apply']
        self._assert_restored(asm, previous, caught, injected, order)

    def test_injected_apply_after_real_apply_still_restores(self, monkeypatch):
        asm, payload, previous = self._seed_and_payload()
        order = []
        injected = ExplodeError(INJECTED_APPLY_CODE, INJECTED_APPLY_PIN)
        real_compute = explode_mod.compute_explode_offsets
        real_apply = explode_mod.apply_explode

        def counting_compute(assembly, view):
            order.append(('compute', view.name))
            return real_compute(assembly, view)

        def apply_then_refuse(assembly, name):
            order.append('apply')
            assert name == INCOMING_VIEW
            assert INCOMING_VIEW in assembly._explode_views
            assert 'keep' not in assembly._explode_views
            real_apply(assembly, name)
            assert assembly.active_explode == INCOMING_VIEW
            raise injected

        monkeypatch.setattr(
            explode_mod, 'compute_explode_offsets', counting_compute)
        monkeypatch.setattr(explode_mod, 'apply_explode', apply_then_refuse)

        with pytest.raises(ExplodeError) as caught:
            asm.load_explode_state(payload)
        assert order[0] == ('compute', INCOMING_VIEW)
        assert order.count('apply') == 1
        self._assert_restored(asm, previous, caught, injected, order)
