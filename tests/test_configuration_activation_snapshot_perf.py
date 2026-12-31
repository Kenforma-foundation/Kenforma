"""Successful direct configuration activation avoids a deep tree snapshot.

#3793 S1: every successful switch used to force ``_snapshot_state_deep``.
The rollback picture is now a shallow snapshot parked where FeatureNode
copy-on-write can detach into it. Owner bookkeeping is still snapshotted
per switch. This file pins that cheaper path without a wall-clock CI
bound.
"""

from __future__ import annotations

import inspect
import warnings
from contextlib import contextmanager
from pathlib import Path

import pytest

from kenforma.assembly import Assembly
from kenforma.assembly.configuration import instance_config_key
from kenforma.part import FeatureNode, Material, Part
from kenforma.part import _configurations as part_configurations
from kenforma.part.configuration import feature_config_key
from kenforma.units import UnitSystem, degree, mm


_CHECKPOINT_RELEASE_NOTE = (
    'direct-activation checkpoint release failed: '
    'direct-activation checkpoint token was not found'
)
_CHECKPOINT_RELEASE_WARNING = (
    'direct-activation checkpoint release failed while an exception '
    'was in flight: direct-activation checkpoint token was not found'
)


def _drop_checkpoint_then_raise(boom):
    def dropping(part, _cfg, _factory):
        part._undo_group_savepoints.clear()
        raise boom
    return dropping


def _direct_activation_checkpoint_tokens(part):
    return [
        item.get('_direct_activation_token')
        for item in (part._undo_group_savepoints or [])
        if isinstance(item, dict) and '_direct_activation_token' in item
    ]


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


def _constrained_flange(part):
    width = 6.0 * mm
    height = 4.0 * mm

    @part.sketch(part.XY_plane, name='flange_profile')
    def flange_profile(sk):
        a = sk.point(0.0 * mm, 0.0 * mm, name='A')
        b = sk.point(width, 0.0 * mm, name='B')
        c = sk.point(width, height, name='C')
        d = sk.point(0.0 * mm, height, name='D')
        l1 = sk.line(a, b, name='L1')
        l2 = sk.line(b, c, name='L2')
        l3 = sk.line(c, d, name='L3')
        l4 = sk.line(d, a, name='L4')
        sk.constrain(
            sk.coincident(a, sk.origin),
            sk.horizontal(l1), sk.horizontal(l3),
            sk.vertical(l2), sk.vertical(l4),
            sk.length(l1) == width,
            sk.length(l2) == height,
        )
        return sk

    return part.extrude(flange_profile, depth=2.0 * mm, name='Boss1')


def _dimension_config_part():
    """Two configurations that differ by a sketch length, not a Pad depth.

    Sketch nodes normally store overridable ``plane`` / ``function``
    params, and restoring those copy-on-writes the node *before*
    ``apply_dimension``. Clearing the factory param bag leaves the
    in-place length write as the first mutation of this node, which
    is the case ``_seal_direct_activation_checkpoint`` exists for.
    """
    part = _part(name='flange')
    _constrained_flange(part)
    part.add_configuration('Wide')
    part.set_override('Wide', 'flange_profile', 'L1', 8.0 * mm)
    node = part.get_feature('flange_profile')
    rec = (part._config_factory or {}).get(feature_config_key(part, node))
    assert rec is not None
    rec['params'] = {}
    return part


def _l1_mm(part):
    sketch = part.get_feature('flange_profile').params['sketch']
    expr = next(
        e for e in sketch.constraints
        if e.kind == 'length' and getattr(e.lhs, 'name', None) == 'L1'
    )
    return float(expr.value.to(mm).magnitude)


def _large_two_config_part(*, pads=12):
    """Controlled tree large enough to see a skipped whole-tree deepcopy."""
    part = _part(name='activation_perf')
    zero = 0.0 * mm
    side = 10.0 * mm
    for i in range(pads):
        @part.sketch(part.XY_plane, name=f'pad_{i:03d}_profile')
        def profile(sk, zero=zero, side=side, i=i):
            sk.polyline(
                [(zero, zero), (side, zero), (side, side), (zero, side)],
                name=f'outline_{i:03d}',
            )
            return sk

        part.extrude(profile, depth=(8.0 + (i % 5)) * mm, name=f'Pad_{i:03d}')
    part.add_configuration('Thin')
    suppress = [f'Pad_{i:03d}' for i in range(1, min(4, pads))]
    part.configure(
        'Thin',
        overrides={'Pad_000': {'depth': 3.0 * mm}},
        suppress=suppress,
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
        'features': list(part._features),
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


@contextmanager
def _counting_feature_deepcopy():
    """Count ``FeatureNode`` deep-clones (via ``__deepcopy__`` or ``_fast_deepcopy``).

    Patching ``copy.deepcopy`` misses ``copy.deepcopy(list(features))``
    because ``_deepcopy_list`` binds the original ``deepcopy``. The old
    forced-deep checkpoint takes that path, so this hook is the one
    that fails when that snapshot comes back.
    """
    from kenforma.part import _part_undo_core

    orig = FeatureNode.__deepcopy__
    orig_fast = _part_undo_core._fast_deepcopy
    counted = {'n': 0}

    def wrapped(self, memo=None):
        counted['n'] += 1
        return orig(self, memo)

    def wrapped_fast(obj):
        if isinstance(obj, FeatureNode):
            counted['n'] += 1
        elif isinstance(obj, list):
            counted['n'] += sum(1 for item in obj if isinstance(item, FeatureNode))
        return orig_fast(obj)

    FeatureNode.__deepcopy__ = wrapped
    _part_undo_core._fast_deepcopy = wrapped_fast
    try:
        yield counted
    finally:
        FeatureNode.__deepcopy__ = orig
        _part_undo_core._fast_deepcopy = orig_fast


def _count_feature_node_deepcopies(fn):
    with _counting_feature_deepcopy() as counted:
        fn()
    return counted['n']


def _pad_index(part, name='Pad'):
    pad = part.get_feature(name)
    return part._features.index(pad)


class TestCheckpointIsShallowAndCopyOnWrite:
    def test_checkpoint_does_not_deepcopy_feature_nodes(self):
        part = _large_two_config_part()
        n_features = len(part._features)
        copies = _count_feature_node_deepcopies(
            part._snapshot_direct_activation_state)
        assert copies == 0
        assert n_features >= 24

    def test_successful_switch_does_not_force_deep_snapshot_state(self):
        part = _two_config_part()
        _clear_part_history(part)
        flags = []
        orig = part._snapshot_state

        def wrapped():
            flags.append(bool(getattr(part, '_snapshot_state_deep', False)))
            return orig()

        part._snapshot_state = wrapped
        part.activate_configuration('Thin')
        assert flags
        assert True not in flags
        assert part.active_configuration == 'Thin'

    def test_successful_switch_copy_on_writes_each_live_node_once(self):
        part = _large_two_config_part()
        _clear_part_history(part)
        n_features = len(part._features)
        copies = _count_feature_node_deepcopies(
            lambda: part.activate_configuration('Thin'))
        # Forced-deep checkpoint plus seal/COW copies every live node
        # twice (``FeatureNode.__deepcopy__``). The parked checkpoint
        # shares the one COW freeze with the undo entry.
        assert copies == n_features
        assert part.active_configuration == 'Thin'

    def test_missing_checkpoint_token_release_raises(self):
        part = _two_config_part()
        with pytest.raises(RuntimeError) as caught:
            part._release_direct_activation_checkpoint(object())
        assert str(caught.value) == (
            'direct-activation checkpoint token was not found')
        with pytest.raises(RuntimeError) as caught:
            part._release_direct_activation_checkpoint(None)
        assert str(caught.value) == (
            'direct-activation checkpoint token is missing')

    def test_dropped_checkpoint_on_failure_keeps_original_exception(
            self, monkeypatch):
        """Outer finally must not replace boom with a missing-token error.

        Fails if the finally raises unconditionally: the caller then
        receives the checkpoint RuntimeError, with boom only as
        ``__context__``, so ``caught.value is boom`` is false.
        """
        part = _two_config_part()
        _clear_part_history(part)
        boom = RuntimeError('injected apply failure')
        monkeypatch.setattr(
            part_configurations,
            'apply_configuration',
            _drop_checkpoint_then_raise(boom),
        )
        with pytest.warns(RuntimeWarning) as caught_warnings:
            with pytest.raises(RuntimeError) as caught:
                part.activate_configuration('Thin')
        assert caught.value is boom
        assert getattr(caught.value, '__notes__', []) == [
            _CHECKPOINT_RELEASE_NOTE,
        ]
        assert [str(item.message) for item in caught_warnings] == [
            _CHECKPOINT_RELEASE_WARNING,
        ]

    @pytest.mark.filterwarnings('error::RuntimeWarning')
    def test_dropped_checkpoint_on_failure_keeps_original_when_runtimewarning_is_error(
            self, monkeypatch):
        """A1: a warning-as-error must not replace boom or skip add_note.

        Fails on 8dff06ad: unguarded ``warnings.warn`` in the outer
        finally raises ``RuntimeWarning``, so the caller does not
        receive ``boom`` and the note is never attached.
        """
        part = _two_config_part()
        _clear_part_history(part)
        boom = RuntimeError('injected apply failure')
        monkeypatch.setattr(
            part_configurations,
            'apply_configuration',
            _drop_checkpoint_then_raise(boom),
        )
        with pytest.raises(RuntimeError) as caught:
            part.activate_configuration('Thin')
        assert caught.value is boom
        assert getattr(caught.value, '__notes__', []) == [
            _CHECKPOINT_RELEASE_NOTE,
        ]

    def test_dropped_checkpoint_on_success_still_raises(self, monkeypatch):
        """Success path still raises when the parked token is gone.

        Fails if release errors are swallowed on success as well as
        on failure: activate would return and leave Thin active.
        """
        part = _two_config_part()
        _clear_part_history(part)
        orig = part_configurations.apply_configuration

        def dropping_after(_part, cfg, factory):
            orig(_part, cfg, factory)
            _part._undo_group_savepoints.clear()

        monkeypatch.setattr(
            part_configurations, 'apply_configuration', dropping_after)
        with pytest.raises(RuntimeError) as caught:
            part.activate_configuration('Thin')
        assert str(caught.value) == (
            'direct-activation checkpoint token was not found')

    @pytest.mark.parametrize('interrupt_cls', [KeyboardInterrupt, SystemExit])
    @pytest.mark.parametrize('warn_as_error', [
        False,
        pytest.param(
            True,
            marks=pytest.mark.filterwarnings('error::RuntimeWarning'),
        ),
    ])
    def test_dropped_checkpoint_on_interrupt_keeps_injected(
            self, monkeypatch, interrupt_cls, warn_as_error):
        """A dropped checkpoint must not replace KeyboardInterrupt/SystemExit.

        No rollback on that unwind. Release still runs: the caller
        receives the identical interrupt, with the exact note, and
        neither a missing-token RuntimeError nor a promoted
        RuntimeWarning replaces it.
        """
        part = _two_config_part()
        _clear_part_history(part)
        boom = interrupt_cls('injected interrupt')
        rollback_calls = []
        orig_rollback = part._rollback_failed_direct_activation

        def tracking_rollback(*args, **kwargs):
            rollback_calls.append(True)
            return orig_rollback(*args, **kwargs)

        monkeypatch.setattr(
            part, '_rollback_failed_direct_activation', tracking_rollback)
        monkeypatch.setattr(
            part_configurations,
            'apply_configuration',
            _drop_checkpoint_then_raise(boom),
        )

        def _activate():
            with pytest.raises(interrupt_cls) as caught:
                part.activate_configuration('Thin')
            return caught

        if warn_as_error:
            caught = _activate()
        else:
            with pytest.warns(RuntimeWarning) as caught_warnings:
                caught = _activate()
            assert [str(item.message) for item in caught_warnings] == [
                _CHECKPOINT_RELEASE_WARNING,
            ]
        assert caught.value is boom
        assert rollback_calls == []
        assert _direct_activation_checkpoint_tokens(part) == []
        assert getattr(caught.value, '__notes__', []) == [
            _CHECKPOINT_RELEASE_NOTE,
        ]

    def test_rollback_failure_gets_release_note_not_apply_error(
            self, monkeypatch):
        """Release diagnostics attach to the propagating rollback error.

        The original apply failure stays on ``__context__``. The note
        is not duplicated onto that original.
        """
        part = _two_config_part()
        _clear_part_history(part)
        boom = RuntimeError('injected apply failure')
        rollback_boom = RuntimeError('injected rollback failure')

        def failing_rollback(*_args, **_kwargs):
            raise rollback_boom

        monkeypatch.setattr(
            part, '_rollback_failed_direct_activation', failing_rollback)
        monkeypatch.setattr(
            part_configurations,
            'apply_configuration',
            _drop_checkpoint_then_raise(boom),
        )
        with pytest.warns(RuntimeWarning) as caught_warnings:
            with pytest.raises(RuntimeError) as caught:
                part.activate_configuration('Thin')
        assert caught.value is rollback_boom
        assert getattr(rollback_boom, '__notes__', []) == [
            _CHECKPOINT_RELEASE_NOTE,
        ]
        assert rollback_boom.__context__ is boom
        assert getattr(boom, '__notes__', []) == []
        assert [str(item.message) for item in caught_warnings] == [
            _CHECKPOINT_RELEASE_WARNING,
        ]

    def test_release_warning_points_at_direct_caller(self, monkeypatch):
        part = _two_config_part()
        _clear_part_history(part)
        boom = RuntimeError('injected apply failure')
        monkeypatch.setattr(
            part_configurations,
            'apply_configuration',
            _drop_checkpoint_then_raise(boom),
        )
        with pytest.warns(RuntimeWarning) as caught_warnings:
            with pytest.raises(RuntimeError) as caught:
                caller_line = inspect.currentframe().f_lineno + 1
                part.activate_configuration('Thin')
        assert caught.value is boom
        warning = caught_warnings[0]
        assert Path(warning.filename).resolve() == Path(__file__).resolve()
        assert warning.lineno == caller_line

    def test_release_warning_points_at_wrapper_caller(self, monkeypatch):
        part = _two_config_part()
        _clear_part_history(part)
        boom = RuntimeError('injected apply failure')
        monkeypatch.setattr(
            part_configurations,
            'apply_configuration',
            _drop_checkpoint_then_raise(boom),
        )
        with pytest.warns(RuntimeWarning) as caught_warnings:
            with pytest.raises(RuntimeError) as caught:
                caller_line = inspect.currentframe().f_lineno + 1
                part.set_active_configuration('Thin')
        assert caught.value is boom
        warning = caught_warnings[0]
        assert Path(warning.filename).resolve() == Path(__file__).resolve()
        assert warning.lineno == caller_line

    def test_broken_showwarning_is_not_swallowed(self, monkeypatch):
        """A non-Warning showwarning failure must not vanish.

        Policy: ``except Warning:`` covers an error filter only.
        A TypeError from a broken ``showwarning`` hook propagates
        from the diagnostic ``warnings.warn``. The original apply
        failure remains as ``__context__`` with the release note
        already attached. That chain is the documented outcome;
        identity tests on the ordinary failure path stay ``is boom``.
        """
        part = _two_config_part()
        _clear_part_history(part)
        boom = RuntimeError('injected apply failure')
        monkeypatch.setattr(
            part_configurations,
            'apply_configuration',
            _drop_checkpoint_then_raise(boom),
        )

        def broken_showwarning(*_args, **_kwargs):
            raise TypeError('injected showwarning failure')

        monkeypatch.setattr(warnings, 'showwarning', broken_showwarning)
        with pytest.raises(TypeError) as caught:
            part.activate_configuration('Thin')
        assert str(caught.value) == 'injected showwarning failure'
        assert caught.value.__context__ is boom
        assert getattr(boom, '__notes__', []) == [_CHECKPOINT_RELEASE_NOTE]

    def test_live_param_write_does_not_alias_parked_checkpoint(self):
        part = _two_config_part()
        pad = part.get_feature('Pad')
        index = _pad_index(part)
        old = float(pad.params['depth_si'])
        snap = part._snapshot_direct_activation_state()
        token = part._register_direct_activation_checkpoint(snap)
        try:
            pad.params['depth_si'] = 0.099
            frozen = snap['features'][index]
            assert frozen is not pad
            assert float(frozen.params['depth_si']) == pytest.approx(old)
            assert float(pad.params['depth_si']) == pytest.approx(0.099)
        finally:
            part._release_direct_activation_checkpoint(token)
        assert not any(
            isinstance(item, dict)
            and item.get('_direct_activation_token') is token
            for item in part._undo_group_savepoints
        )

    def test_seal_detaches_before_in_place_sketch_mutation(self):
        part = _two_config_part()
        sketch_node = part.get_feature('pad_profile')
        index = part._features.index(sketch_node)
        snap = part._snapshot_direct_activation_state()
        token = part._register_direct_activation_checkpoint(snap)
        try:
            part._seal_direct_activation_checkpoint()
            live_sketch = sketch_node.params['sketch']
            live_sketch._alias_probe = 'mutated'
            frozen = snap['features'][index]
            assert frozen is not sketch_node
            frozen_sketch = frozen.params['sketch']
            assert frozen_sketch is not live_sketch
            assert getattr(frozen_sketch, '_alias_probe', None) is None
        finally:
            part._release_direct_activation_checkpoint(token)
            part._undo_stack.clear()
            part._undo_labels.clear()


class TestNoEagerCheckpointOnNoOpPaths:
    def test_unknown_name_keeps_existing_refusal_without_checkpoint(self):
        part = _two_config_part()
        calls = []
        orig = part._snapshot_direct_activation_state

        def wrapped():
            calls.append('snap')
            return orig()

        part._snapshot_direct_activation_state = wrapped
        with pytest.raises(ValueError) as caught:
            part.activate_configuration('Nope')
        assert str(caught.value) == "No configuration is named 'Nope'."
        with pytest.raises(ValueError) as caught:
            part.set_active_configuration('Nope')
        assert str(caught.value) == "No configuration is named 'Nope'."
        assert calls == []

    def test_already_active_is_noop_without_checkpoint(self):
        part = _two_config_part()
        _clear_part_history(part)
        calls = []
        orig = part._snapshot_direct_activation_state

        def wrapped():
            calls.append('snap')
            return orig()

        part._snapshot_direct_activation_state = wrapped
        part.activate_configuration('Default')
        part.set_active_configuration('Default')
        assert calls == []
        assert part.active_configuration == 'Default'
        assert part._undo_stack == []


class TestSuccessfulSwitchThenFaultThenUndoRedo:
    def test_repeated_switches_late_fault_restore_then_undo_redo(self):
        part = _two_config_part()
        _clear_part_history(part)
        saves0 = list(part._undo_group_savepoints)
        part.activate_configuration('Thin')
        part.activate_configuration('Default')
        part.activate_configuration('Thin')
        assert part.active_configuration == 'Thin'
        assert part.get_feature('Pad').params['depth_si'] == pytest.approx(0.004)
        assert part.get_feature('Hole').suppressed is True
        assert list(part._undo_group_savepoints) == saves0

        part.activate_configuration('Default')
        _clear_part_history(part)
        before = _part_live_picture(part)
        features_before = part._features
        boom = RuntimeError('injected registry failure')
        orig, state = _one_shot_rebuild_fault(part, boom)
        try:
            with pytest.raises(RuntimeError) as caught:
                part.activate_configuration('Thin')
        finally:
            part._rebuild_face_registry = orig
        assert caught.value is boom
        assert state['saw_target'] is True
        _assert_part_picture(part, before)
        assert list(part._undo_group_savepoints) == saves0
        assert part._features is not features_before
        assert part.get_feature('Pad') is not before['features'][
            _pad_index(part)]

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
        assert list(part._undo_group_savepoints) == saves0

    def test_independent_images_after_later_edits(self):
        part = _two_config_part()
        _clear_part_history(part)
        part.activate_configuration('Thin')
        undo_pad = part._undo_stack[-1]['features'][_pad_index(part)]
        live = part.get_feature('Pad')
        assert undo_pad is not live
        live.params['depth_si'] = 0.007
        assert float(undo_pad.params['depth_si']) == pytest.approx(0.010)
        part.activate_configuration('Default')
        live = part.get_feature('Pad')
        undo_pad = part._undo_stack[-1]['features'][_pad_index(part)]
        assert undo_pad is not live
        assert float(undo_pad.params['depth_si']) == pytest.approx(0.007)
        live.params['depth_si'] = 0.008
        assert float(undo_pad.params['depth_si']) == pytest.approx(0.007)
        part.activate_configuration('Thin')
        live = part.get_feature('Pad')
        undo_pad = part._undo_stack[-1]['features'][_pad_index(part)]
        assert undo_pad is not live
        live.params['depth_si'] = 0.009
        assert float(undo_pad.params['depth_si']) == pytest.approx(0.008)

    def test_sketch_dimension_late_fault_restores_constraint_bbox_undo(self):
        """Seal is required: factory sketch lengths write in place first.

        Switching Wide→Default restores factory ``L1`` via
        ``apply_dimension`` before any FeatureNode field COW. Without
        ``_seal_direct_activation_checkpoint``, that write aliases the
        parked snapshot and rollback would keep 6 mm instead of 8 mm.
        """
        part = _dimension_config_part()
        part.activate_configuration('Wide')
        _clear_part_history(part)
        assert part.active_configuration == 'Wide'
        assert _l1_mm(part) == pytest.approx(8.0)
        before_bbox = part.bbox_si()
        before_undo = list(part._undo_labels)
        before_redo = list(part._redo_labels)
        boom = RuntimeError('injected registry failure')
        orig = part._rebuild_face_registry
        state = {'fired': False, 'saw_target': False}

        def wrapped():
            if abs(_l1_mm(part) - 6.0) < 1e-9:
                state['saw_target'] = True
                if not state['fired']:
                    state['fired'] = True
                    raise boom
            return orig()

        part._rebuild_face_registry = wrapped
        try:
            with pytest.raises(RuntimeError) as caught:
                part.activate_configuration('Default')
        finally:
            part._rebuild_face_registry = orig
        assert caught.value is boom
        assert state['saw_target'] is True
        assert state['fired'] is True
        assert part.active_configuration == 'Wide'
        assert _l1_mm(part) == pytest.approx(8.0)
        assert part.bbox_si() == before_bbox
        assert list(part._undo_labels) == before_undo
        assert list(part._redo_labels) == before_redo
        assert part.can_undo is bool(before_undo)
        assert part.can_redo is bool(before_redo)
        assert part._applying_configuration is False
        assert part._undo_group_savepoints == []

        part.activate_configuration('Default')
        assert part.active_configuration == 'Default'
        assert _l1_mm(part) == pytest.approx(6.0)
        assert part.undo() is True
        assert part.active_configuration == 'Wide'
        assert _l1_mm(part) == pytest.approx(8.0)
        assert part.bbox_si() == before_bbox
        assert part.redo() is True
        assert part.active_configuration == 'Default'
        assert _l1_mm(part) == pytest.approx(6.0)


class TestOwnerBookkeepingAndCleanup:
    def test_shared_owner_late_fault_then_success_undo(self, tmp_path):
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
        _assert_owner_picture(asm, seed, clone, owner_before)
        _assert_part_picture(part, part_before)
        assert part._undo_group_savepoints == []
        assert asm._undo_group_savepoints == []

        part.activate_configuration('Thin')
        comps = asm.configuration_overrides(asm.active_configuration)['components']
        assert comps[seed_key] == 'Thin'
        assert comps[clone_key] == 'Thin'
        assert asm.resolved_component_configuration(seed) == 'Thin'
        assert asm.resolved_component_configuration(clone) == 'Thin'
        assert part.undo() is True
        assert part.active_configuration == 'Default'
        assert asm.undo() is True
        assert asm.resolved_component_configuration(seed) == 'Default'
        assert asm.resolved_component_configuration(clone) == 'Default'
        assert asm.can_redo is True
        assert part.can_redo is True

    def test_checkpoint_does_not_survive_successive_calls(self):
        part = _two_config_part()
        _clear_part_history(part)
        empty = list(part._undo_group_savepoints)
        for name in ('Thin', 'Default', 'Thin', 'Default'):
            part.activate_configuration(name)
            assert list(part._undo_group_savepoints) == empty
        boom = RuntimeError('injected registry failure')
        orig, _state = _one_shot_rebuild_fault(part, boom)
        try:
            with pytest.raises(RuntimeError):
                part.activate_configuration('Thin')
        finally:
            part._rebuild_face_registry = orig
        assert list(part._undo_group_savepoints) == empty
        part.activate_configuration('Thin')
        assert list(part._undo_group_savepoints) == empty
