"""Failed direct Part configuration activation is transactional.

A late registry rebuild fault, or a fault after the owner assembly
has already recorded the component choice, must restore the pre-call
Part image and owner bookkeeping. Table-installer rollback is p_3.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from kenforma.assembly import Assembly
from kenforma.assembly.configuration import instance_config_key
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, degree, mm


_PART_TWO_CONFIGS = """\
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm

part = Part(
    name='block',
    units=UnitSystem('mm', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)
side = 10.0 * mm
zero = 0.0 * mm

@part.sketch(part.XY_plane, name='pad_profile')
def pad_profile(sk):
    sk.polyline(
        [(zero, zero), (side, zero), (side, side), (zero, side)],
        name='outline',
    )
    return sk

part.extrude(pad_profile, depth=10.0 * mm, name='Pad')

@part.sketch(part.XY_plane, name='hole_profile')
def hole_profile(sk):
    o = sk.point(5.0 * mm, 5.0 * mm, name='O')
    sk.circle(o, radius=2.0 * mm, name='C')
    return sk

part.cut_extrude(hole_profile, depth=10.0 * mm, name='Hole')
part.add_configuration('Thin')
part.configure(
    'Thin',
    overrides={'Pad': {'depth': 4.0 * mm}},
    suppress=['Hole'],
)
"""


def _units():
    return UnitSystem(length=mm, angle=degree)


def _part(name='block'):
    return Part(
        units=_units(),
        name=name,
        material=Material.aluminum(),
    )


def _two_config_part():
    part = _part()
    zero = 0.0 * mm
    side = 10.0 * mm

    @part.sketch(part.XY_plane, name='pad_profile')
    def profile(sk, zero=zero, side=side):
        sk.polyline(
            [(zero, zero), (side, zero), (side, side), (zero, side)],
            name='outline',
        )
        return sk

    part.extrude(profile, depth=10.0 * mm, name='Pad')
    r = 2.0 * mm

    @part.sketch(part.XY_plane, name='hole_profile')
    def hole_profile(sk, r=r):
        o = sk.point(5.0 * mm, 5.0 * mm, name='O')
        sk.circle(o, radius=r, name='C')
        return sk

    part.cut_extrude(hole_profile, depth=10.0 * mm, name='Hole')
    part.add_configuration('Thin')
    part.configure(
        'Thin',
        overrides={'Pad': {'depth': 4.0 * mm}},
        suppress=['Hole'],
    )
    return part


def _clear_part_history(part):
    part._undo_stack.clear()
    part._undo_labels.clear()
    part._redo_stack.clear()
    part._redo_labels.clear()


def _clear_asm_history(asm):
    asm._undo_stack.clear()
    asm._undo_labels.clear()
    asm._redo_stack.clear()
    asm._redo_labels.clear()


def _part_live_picture(part):
    pad = part.get_feature('Pad')
    hole = part.get_feature('Hole')
    return {
        'active': part.active_configuration,
        'depth': float(pad.params['depth_si']),
        'suppressed': bool(hole.suppressed),
        'status': pad.status,
        'bbox': part.bbox_si(),
        'overrides': part.configuration_overrides(part.active_configuration),
        'thin_overrides': part.configuration_overrides('Thin'),
        'undo_labels': list(part._undo_labels),
        'redo_labels': list(part._redo_labels),
        'applying': bool(part._applying_configuration),
    }


def _assert_part_picture(part, expected):
    got = _part_live_picture(part)
    assert got['active'] == expected['active']
    assert got['depth'] == pytest.approx(expected['depth'])
    assert got['suppressed'] is expected['suppressed']
    assert got['status'] == expected['status']
    assert got['bbox'] == expected['bbox']
    assert got['overrides'] == expected['overrides']
    assert got['thin_overrides'] == expected['thin_overrides']
    assert got['undo_labels'] == expected['undo_labels']
    assert got['redo_labels'] == expected['redo_labels']
    assert got['applying'] is expected['applying']
    assert part.can_undo is bool(expected['undo_labels'])
    assert part.can_redo is bool(expected['redo_labels'])


def _one_shot_rebuild_fault(part, boom, *, target_depth=0.004):
    """Fail once after the target live params are actually on the tree."""
    orig = part._rebuild_face_registry
    state = {'fired': False, 'saw_target': False}

    def wrapped():
        pad = part.get_feature('Pad')
        if abs(float(pad.params['depth_si']) - target_depth) < 1e-12:
            state['saw_target'] = True
            if not state['fired']:
                state['fired'] = True
                raise boom
        return orig()

    part._rebuild_face_registry = wrapped
    return orig, state


def _shared_part_assembly(tmp_path: Path):
    path = tmp_path / 'block.kenforma'
    path.write_text(_PART_TWO_CONFIGS, encoding='utf-8')
    asm = Assembly(name='row', units=_units(), base_path=tmp_path)
    seed = asm.insert('block.kenforma', name='seed')
    seed.fixed()
    pattern = asm.pattern_linear(
        seed, direction='+X', spacing=20.0 * mm, count=2, name='Row')
    clone = pattern.instance(1)
    assert clone.part is seed.part
    return asm, seed, clone


def _owner_picture(asm, seed, clone):
    return {
        'active': asm.active_configuration,
        'components': dict(
            asm.configuration_overrides(asm.active_configuration)['components']
        ),
        'seed': asm.resolved_component_configuration(seed),
        'clone': asm.resolved_component_configuration(clone),
        'undo_labels': list(asm._undo_labels),
        'redo_labels': list(asm._redo_labels),
        'applying': bool(asm._applying_configuration),
        'keys': (
            instance_config_key(asm, seed),
            instance_config_key(asm, clone),
        ),
    }


def _assert_owner_picture(asm, seed, clone, expected):
    got = _owner_picture(asm, seed, clone)
    assert got['active'] == expected['active']
    assert got['components'] == expected['components']
    assert got['seed'] == expected['seed']
    assert got['clone'] == expected['clone']
    assert got['undo_labels'] == expected['undo_labels']
    assert got['redo_labels'] == expected['redo_labels']
    assert got['applying'] is expected['applying']
    assert asm.can_undo is bool(expected['undo_labels'])
    assert asm.can_redo is bool(expected['redo_labels'])


class TestStandaloneActivationFailure:
    def test_activate_configuration_restores_after_late_registry_fault(self):
        part = _two_config_part()
        _clear_part_history(part)
        before = _part_live_picture(part)
        boom = RuntimeError('injected registry failure')
        orig, state = _one_shot_rebuild_fault(part, boom)
        try:
            with pytest.raises(RuntimeError) as caught:
                part.activate_configuration('Thin')
        finally:
            part._rebuild_face_registry = orig
        assert caught.value is boom
        assert str(caught.value) == 'injected registry failure'
        assert caught.value.__traceback__ is not None
        assert state['saw_target'] is True
        assert state['fired'] is True
        _assert_part_picture(part, before)

    def test_unknown_name_keeps_existing_refusal(self):
        part = _two_config_part()
        with pytest.raises(ValueError) as caught:
            part.activate_configuration('Nope')
        assert str(caught.value) == "No configuration is named 'Nope'."
        with pytest.raises(ValueError) as caught:
            part.set_active_configuration('Nope')
        assert str(caught.value) == "No configuration is named 'Nope'."

    def test_set_active_restores_redo_then_success_undo_redo(self):
        part = _two_config_part()
        _clear_part_history(part)
        part.activate_configuration('Thin')
        assert part.active_configuration == 'Thin'
        assert part.undo() is True
        assert part.active_configuration == 'Default'
        assert part.can_redo is True
        before = _part_live_picture(part)
        assert before['redo_labels'] == [None]
        assert before['undo_labels'] == []

        boom = RuntimeError('injected registry failure')
        orig, state = _one_shot_rebuild_fault(part, boom)
        try:
            with pytest.raises(RuntimeError) as caught:
                part.set_active_configuration('Thin')
            assert caught.value is boom
            assert state['saw_target'] is True
            _assert_part_picture(part, before)
            assert part.undo_history == ()
            assert part.redo_history == (None,)
        finally:
            part._rebuild_face_registry = orig

        part.set_active_configuration('Default')
        assert part.active_configuration == 'Default'
        assert part.undo_history == ()
        assert part.redo_history == (None,)

        part.set_active_configuration('Thin')
        assert part.active_configuration == 'Thin'
        assert part.get_feature('Pad').params['depth_si'] == pytest.approx(0.004)
        assert part.get_feature('Hole').suppressed is True
        assert part.undo() is True
        assert part.active_configuration == 'Default'
        assert part.get_feature('Pad').params['depth_si'] == pytest.approx(0.010)
        assert part.get_feature('Hole').suppressed is False
        assert part.redo() is True
        assert part.active_configuration == 'Thin'
        assert part.get_feature('Pad').params['depth_si'] == pytest.approx(0.004)
        part.set_active_configuration('Thin')
        assert part.active_configuration == 'Thin'
        assert len(part._undo_stack) == 1


class TestOwnerAssemblyActivationFailure:
    def test_shared_part_restores_owner_and_part_after_late_fault(
            self, tmp_path):
        asm, seed, clone = _shared_part_assembly(tmp_path)
        part = seed.part
        _clear_asm_history(asm)
        _clear_part_history(part)
        owner_before = _owner_picture(asm, seed, clone)
        part_before = _part_live_picture(part)
        recorded = {}
        orig_record = asm._record_active_part_configuration

        def wrapping_record(component, name):
            orig_record(component, name)
            recorded['components'] = dict(
                asm.configuration_overrides(
                    asm.active_configuration)['components']
            )
            recorded['undo_labels'] = list(asm._undo_labels)
            recorded['seed'] = asm.resolved_component_configuration(seed)
            recorded['clone'] = asm.resolved_component_configuration(clone)

        asm._record_active_part_configuration = wrapping_record
        boom = RuntimeError('injected registry failure')
        orig_rebuild, state = _one_shot_rebuild_fault(part, boom)
        try:
            with pytest.raises(RuntimeError) as caught:
                part.activate_configuration('Thin')
        finally:
            part._rebuild_face_registry = orig_rebuild
            asm._record_active_part_configuration = orig_record
        assert caught.value is boom
        assert state['saw_target'] is True
        seed_key, clone_key = owner_before['keys']
        assert recorded['components'][seed_key] == 'Thin'
        assert recorded['components'][clone_key] == 'Thin'
        assert recorded['seed'] == 'Thin'
        assert recorded['clone'] == 'Thin'
        assert recorded['undo_labels'] == [None]
        _assert_owner_picture(asm, seed, clone, owner_before)
        _assert_part_picture(part, part_before)

    def test_failure_before_geometry_leaves_no_ghost_owner_selection(
            self, tmp_path):
        asm, seed, clone = _shared_part_assembly(tmp_path)
        part = seed.part
        _clear_asm_history(asm)
        _clear_part_history(part)
        owner_before = _owner_picture(asm, seed, clone)
        part_before = _part_live_picture(part)
        boom = RuntimeError('injected after owner record')
        orig_record = asm._record_active_part_configuration
        recorded = {}

        def wrapping_record(component, name):
            orig_record(component, name)
            recorded['components'] = dict(
                asm.configuration_overrides(
                    asm.active_configuration)['components']
            )
            recorded['seed'] = asm.resolved_component_configuration(seed)
            raise boom

        asm._record_active_part_configuration = wrapping_record
        try:
            with pytest.raises(RuntimeError) as caught:
                part.activate_configuration('Thin')
        finally:
            asm._record_active_part_configuration = orig_record
        assert caught.value is boom
        seed_key, clone_key = owner_before['keys']
        assert recorded['components'][seed_key] == 'Thin'
        assert recorded['components'][clone_key] == 'Thin'
        assert recorded['seed'] == 'Thin'
        assert part_before['depth'] == pytest.approx(0.010)
        _assert_owner_picture(asm, seed, clone, owner_before)
        _assert_part_picture(part, part_before)

    def test_successful_owner_record_and_applying_guard(self, tmp_path):
        asm, seed, clone = _shared_part_assembly(tmp_path)
        part = seed.part
        _clear_asm_history(asm)
        _clear_part_history(part)
        seed_key = instance_config_key(asm, seed)
        clone_key = instance_config_key(asm, clone)

        asm._applying_configuration = True
        part.activate_configuration('Thin')
        assert part.active_configuration == 'Thin'
        assert part.get_feature('Pad').params['depth_si'] == pytest.approx(0.004)
        assert asm.resolved_component_configuration(seed) == 'Default'
        assert asm.resolved_component_configuration(clone) == 'Default'
        comps = asm.configuration_overrides('Default')['components']
        assert seed_key not in comps
        assert clone_key not in comps
        assert asm._undo_labels == []
        assert part._applying_configuration is False
        asm._applying_configuration = False

        part.activate_configuration('Default')
        assert part.active_configuration == 'Default'
        _clear_asm_history(asm)
        _clear_part_history(part)
        part.activate_configuration('Thin')
        assert part.active_configuration == 'Thin'
        assert asm.resolved_component_configuration(seed) == 'Thin'
        assert asm.resolved_component_configuration(clone) == 'Thin'
        comps = asm.configuration_overrides('Default')['components']
        assert comps[seed_key] == 'Thin'
        assert comps[clone_key] == 'Thin'
        assert asm.undo() is True
        assert asm.resolved_component_configuration(seed) == 'Default'
        assert part.active_configuration == 'Default'
        assert part.get_feature('Pad').params['depth_si'] == pytest.approx(0.010)
