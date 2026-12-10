"""
tests/test_motion_existing_tween_restore.py
==========================================
MotionStudy.sample must restore a pre-existing explode tween, not
only the authored active-view name.

A display tween is a private (name, fraction) pair written by
``_apply_explode_fraction``. Sampling used to snapshot
``_active_explode`` and then ``_clear_explode_tween`` in ``finally``,
so an in-progress fraction became None even when the active name
did not change.
"""

from __future__ import annotations

import struct
from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest

from kenforma.assembly import Assembly, MotionKey, PartInstance
from kenforma.assembly.explode import (
    ExplodeError,
    _apply_explode_fraction,
    compute_explode_offsets,
    explode_state,
    instance_display_bbox,
    instance_display_transform,
    instance_solved_transform,
)
from kenforma.units import UnitSystem, degree, mm


SOLVE_DID_NOT_CONVERGE_PIN = 'Motion study solve did not converge.'
ZERO_DIRECTION_PIN = 'Explode step has a zero-length direction.'
TWEEN_FRACTION = 0.25
SAMPLE_FRACTION = 0.75
SERVICE_DISTANCE = 20.0 * mm
INSPECT_DISTANCE = 10.0 * mm


class _Cube:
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


def _mate_blob(assembly) -> bytes:
    return b''.join(
        struct.pack('<dd', float(mate.offset_si), float(mate.angle_rad))
        for mate in assembly.mates
    )


def _copy_matrix(matrix) -> np.ndarray:
    return np.array(matrix, dtype=np.float64, copy=True)


def _solved_map(assembly) -> dict[str, np.ndarray]:
    return {
        inst.name: instance_solved_transform(inst)
        for inst in assembly.instances
    }


def _display_map(assembly) -> dict[str, np.ndarray]:
    return {
        inst.name: instance_display_transform(inst)
        for inst in assembly.instances
    }


def _bbox_map(assembly) -> dict[str, tuple]:
    return {
        inst.name: instance_display_bbox(inst)
        for inst in assembly.instances
    }


def _offsets_for(assembly, name: str) -> dict[str, np.ndarray]:
    view = assembly._explode_views[name]
    return {
        inst_name: np.array(vec, dtype=np.float64, copy=True)
        for inst_name, vec in compute_explode_offsets(assembly, view).items()
    }


def _overlay_transform(solved, offset, fraction=1.0) -> np.ndarray:
    shown = _copy_matrix(solved)
    if offset is None or fraction == 0.0:
        return shown
    shown[:3, 3] = shown[:3, 3] + float(fraction) * np.asarray(
        offset, dtype=np.float64)
    return shown


def expected_display_map(assembly, *, active, tween) -> dict[str, np.ndarray]:
    """Paint path: a live tween overrides the committed overlay."""
    solved = _solved_map(assembly)
    shown = {}
    if tween is not None:
        view_name, fraction = tween
        offsets = _offsets_for(assembly, view_name)
        for name, pose in solved.items():
            shown[name] = _overlay_transform(
                pose, offsets.get(name), fraction)
        return shown
    offsets = _offsets_for(assembly, active) if active else {}
    for name, pose in solved.items():
        shown[name] = _overlay_transform(pose, offsets.get(name), 1.0)
    return shown


def expected_bbox_map(assembly, *, active) -> dict[str, tuple]:
    """Bounds path: committed overlay only; a tween does not move AABBs."""
    solved = _solved_map(assembly)
    offsets = _offsets_for(assembly, active) if active else {}
    boxes = {}
    for inst in assembly.instances:
        pose = _overlay_transform(
            solved[inst.name], offsets.get(inst.name), 1.0)
        part = getattr(inst, 'part', None)
        bbox = getattr(part, 'bbox_si', None) if part is not None else None
        if bbox is None:
            origin = tuple(float(v) for v in pose[:3, 3])
            boxes[inst.name] = (origin, origin)
            continue
        lo, hi = bbox()
        lo = np.asarray(lo, dtype=np.float64).reshape(3)
        hi = np.asarray(hi, dtype=np.float64).reshape(3)
        R = pose[:3, :3]
        t = pose[:3, 3]
        corners = [
            R @ np.array([x, y, z], dtype=np.float64) + t
            for x in (lo[0], hi[0])
            for y in (lo[1], hi[1])
            for z in (lo[2], hi[2])
        ]
        stacked = np.stack(corners, axis=0)
        boxes[inst.name] = (
            tuple(float(v) for v in stacked.min(axis=0)),
            tuple(float(v) for v in stacked.max(axis=0)),
        )
    return boxes


def _assert_maps_close(actual, expected, *, atol=1e-15):
    assert set(actual) == set(expected)
    for name in expected:
        np.testing.assert_allclose(
            actual[name], expected[name], atol=atol, rtol=0.0,
        )


def record_pre_call(assembly) -> dict:
    tween = getattr(assembly, '_explode_tween', None)
    if tween is not None:
        tween = (tween[0], float(tween[1]))
    return {
        'active': assembly.active_explode,
        'tween': tween,
        'applying': bool(getattr(assembly, '_applying_configuration', False)),
        'mates': _mate_blob(assembly),
        'solved': _solved_map(assembly),
        'displayed': _display_map(assembly),
        'bboxes': _bbox_map(assembly),
        'authored': explode_state(assembly),
        'vis_gen': int(assembly._visibility_clock.generation),
        'explode_gen': int(assembly._explode_generation),
    }


def assert_restored(assembly, recorded) -> None:
    tween = recorded['tween']
    active = recorded['active']
    assert assembly.active_explode is active or assembly.active_explode == active
    if tween is None:
        assert getattr(assembly, '_explode_tween', None) is None
    else:
        live = getattr(assembly, '_explode_tween', None)
        assert live is not None
        assert live[0] == tween[0]
        assert float(live[1]) == pytest.approx(tween[1], abs=0.0)
    assert bool(assembly._applying_configuration) is recorded['applying']
    assert _mate_blob(assembly) == recorded['mates']
    assert explode_state(assembly) == recorded['authored']
    _assert_maps_close(_solved_map(assembly), recorded['solved'])
    expected_shown = expected_display_map(
        assembly, active=active, tween=tween)
    _assert_maps_close(recorded['displayed'], expected_shown)
    _assert_maps_close(_display_map(assembly), expected_shown)
    expected_boxes = expected_bbox_map(assembly, active=active)
    assert recorded['bboxes'] == expected_boxes
    assert _bbox_map(assembly) == expected_boxes
    assert int(assembly._visibility_clock.generation) > recorded['vis_gen']
    assert int(assembly._explode_generation) > recorded['explode_gen']


def _spread_assembly(name: str = 'spread'):
    assembly = Assembly(name=name, units=_units())
    _attach(assembly, 'base', part=_Cube('base'))
    cover = _attach(assembly, 'cover', tz=0.012, part=_Cube('cover'))
    panel = _attach(assembly, 'panel', tx=0.020, part=_Cube('panel'))
    assembly.explode_view('service').step(
        instances=['cover'], direction='+Z', distance=SERVICE_DISTANCE,
    )
    assembly.explode_view('inspect').step(
        instances=['panel'], direction='+X', distance=INSPECT_DISTANCE,
    )
    return assembly, cover, panel


def assert_stale_tween_cleared(assembly, recorded) -> None:
    """A gone or invalid tween view is dropped; clocks still advance.

    Authored views are the test's mutation (delete / rename / zero the
    step), so they are not compared to the pre-stale snapshot.
    """
    assert getattr(assembly, '_explode_tween', None) is None
    assert assembly.active_explode is recorded['active'] or (
        assembly.active_explode == recorded['active'])
    assert bool(assembly._applying_configuration) is recorded['applying']
    assert _mate_blob(assembly) == recorded['mates']
    _assert_maps_close(_solved_map(assembly), recorded['solved'])
    assert int(assembly._visibility_clock.generation) > recorded['vis_gen']
    assert int(assembly._explode_generation) > recorded['explode_gen']


def _stale_service_view(assembly, kind: str) -> None:
    """Delete, rename, or zero-direction the tween's view after it is live."""
    views = assembly._explode_views
    if kind == 'deleted':
        del views['service']
        assert 'service' not in views
        return
    if kind == 'renamed':
        views['service_renamed'] = views.pop('service')
        assert 'service' not in views
        assert 'service_renamed' in views
        return
    if kind == 'invalid':
        view = views['service']
        view.steps[0] = replace(view.steps[0], direction=(0.0, 0.0, 0.0))
        assert 'service' in views
        return
    raise AssertionError(kind)


def _establish_tween(assembly, *, active=None, tween_view='service',
                     fraction=TWEEN_FRACTION):
    if active:
        assembly.apply_explode(active)
    else:
        assembly.clear_explode()
    _apply_explode_fraction(assembly, tween_view, float(fraction))
    live = getattr(assembly, '_explode_tween', None)
    assert live == (tween_view, float(fraction))
    assert assembly.active_explode == active


def _service_keys():
    return (
        MotionKey(t=0.0, explode='service', value=0.0),
        MotionKey(t=1.0, explode='service', value=1.0),
    )


def _inspect_keys():
    return (
        MotionKey(t=0.0, explode='inspect', value=0.0),
        MotionKey(t=1.0, explode='inspect', value=1.0),
    )


def _hinge_with_cover(name: str = 'hinge_cover'):
    units = _units()
    assembly = Assembly(name, units, base_path=Path('/tmp'))
    base = PartInstance('base', Path('base.kenforma'), None, units)
    lid = PartInstance('lid', Path('lid.kenforma'), None, units)
    base._assembly = assembly
    lid._assembly = assembly
    assembly._instances.append(base)
    assembly._instances.append(lid)
    assembly.mate_fixed(base, name='ground')
    mate = assembly.mate_angle(
        base.face('+Z'), lid.face('+Z'),
        angle=0.0 * degree, name='hinge',
    )
    cover = _attach(assembly, 'cover', tz=0.012, part=_Cube('cover'))
    assembly.explode_view('service').step(
        instances=['cover'], direction='+Z', distance=SERVICE_DISTANCE,
    )
    result = assembly.solve()
    assert result.converged, result.message
    return assembly, base, lid, mate, cover


def _unsolvable_with_cover(name: str = 'unsolvable_cover'):
    units = _units()
    assembly = Assembly(name, units, base_path=Path('/tmp'))
    base = PartInstance('base', Path('base.kenforma'), None, units)
    lid = PartInstance('lid', Path('lid.kenforma'), None, units)
    base._assembly = assembly
    lid._assembly = assembly
    assembly._instances.append(base)
    assembly._instances.append(lid)
    assembly.mate_fixed(base, name='ground')
    assembly.mate_distance(
        base.face('+Z'), lid.face('+Z'), 0.0 * mm, name='gap',
    )
    assembly.mate_distance(
        base.face('+Z'), lid.face('+Z'), 0.0 * mm, name='lock',
    )
    cover = _attach(assembly, 'cover', tz=0.012, part=_Cube('cover'))
    assembly.explode_view('service').step(
        instances=['cover'], direction='+Z', distance=SERVICE_DISTANCE,
    )
    result = assembly.solve()
    assert result.converged, result.message
    return assembly, lid, cover


def _hook_log(monkeypatch):
    import kenforma.assembly.explode as explode_mod

    log: list[tuple] = []

    def wrap(label, fn):
        def wrapped(*args, **kwargs):
            if label == 'apply_frac':
                log.append((label, args[1], float(args[2])))
            else:
                log.append((label,))
            return fn(*args, **kwargs)
        return wrapped

    monkeypatch.setattr(
        explode_mod, '_clear_explode_tween',
        wrap('clear_tween', explode_mod._clear_explode_tween),
    )
    monkeypatch.setattr(
        explode_mod, '_apply_explode_fraction',
        wrap('apply_frac', explode_mod._apply_explode_fraction),
    )
    monkeypatch.setattr(
        explode_mod, '_bump_explode_clock',
        wrap('bump_clock', explode_mod._bump_explode_clock),
    )
    monkeypatch.setattr(
        explode_mod, '_bump_explode_display',
        wrap('bump_display', explode_mod._bump_explode_display),
    )
    monkeypatch.setattr(
        explode_mod, 'apply_explode',
        wrap('apply', explode_mod.apply_explode),
    )
    monkeypatch.setattr(
        explode_mod, 'clear_explode',
        wrap('clear', explode_mod.clear_explode),
    )
    monkeypatch.setattr(
        explode_mod, '_invalidate_explode_offset_cache',
        wrap('invalidate', explode_mod._invalidate_explode_offset_cache),
    )
    return log


class TestExistingTweenRestored:

    @pytest.mark.parametrize('active', [None, 'service'])
    @pytest.mark.parametrize('tween_view', ['service', 'inspect'])
    def test_sample_restores_fractional_tween_and_returns_requested_poses(
            self, monkeypatch, active, tween_view):
        assembly, _cover, _panel = _spread_assembly(
            f'spread_{active}_{tween_view}')
        _establish_tween(assembly, active=active, tween_view=tween_view)
        recorded = record_pre_call(assembly)
        log = _hook_log(monkeypatch)
        study = assembly.motion_study('spread', 1.0, _service_keys())
        poses = study.sample(SAMPLE_FRACTION)

        service_offsets = _offsets_for(assembly, 'service')
        sample_expected = {
            inst.name: _overlay_transform(
                recorded['solved'][inst.name],
                service_offsets.get(inst.name),
                SAMPLE_FRACTION,
            )
            for inst in assembly.instances
        }
        _assert_maps_close(poses, sample_expected)
        half_cover = recorded['solved']['cover'][:3, 3] + (
            SAMPLE_FRACTION * service_offsets['cover'])
        np.testing.assert_allclose(
            poses['cover'][:3, 3], half_cover, atol=1e-15, rtol=0.0)
        assert_restored(assembly, recorded)

        frac_calls = [entry for entry in log if entry[0] == 'apply_frac']
        assert ('apply_frac', 'service', SAMPLE_FRACTION) in frac_calls
        assert frac_calls[-1] == (
            'apply_frac', tween_view, TWEEN_FRACTION)
        assert ('bump_clock',) in log
        assert ('clear_tween',) in log or ('apply',) in log or (
            'clear',) in log
        assert ('bump_display',) in log

    def test_mate_only_study_restores_tween_without_an_explode_track(
            self, monkeypatch):
        assembly, _base, lid, mate, cover = _hinge_with_cover('mate_only')
        _establish_tween(assembly, tween_view='service')
        recorded = record_pre_call(assembly)
        log = _hook_log(monkeypatch)
        study = assembly.motion_study(
            'open',
            2.0,
            (
                MotionKey(t=0.0, mate='hinge', value=0.0 * degree),
                MotionKey(t=2.0, mate='hinge', value=110.0 * degree),
            ),
        )
        poses = study.sample(1.0)
        assert mate.angle_rad == pytest.approx(0.0, abs=0.0)
        assert 'lid' in poses
        assert not np.allclose(
            poses['lid'], recorded['solved']['lid'], atol=1e-9)
        service_offsets = _offsets_for(assembly, 'service')
        np.testing.assert_allclose(
            poses['cover'][:3, 3],
            recorded['solved']['cover'][:3, 3] + (
                TWEEN_FRACTION * service_offsets['cover']),
            atol=1e-15,
            rtol=0.0,
        )
        assert_restored(assembly, recorded)
        frac_calls = [entry for entry in log if entry[0] == 'apply_frac']
        assert frac_calls[-1] == (
            'apply_frac', 'service', TWEEN_FRACTION)

    def test_ordinary_no_tween_restoration_still_clears_the_sample_overlay(
            self):
        assembly, cover, _panel = _spread_assembly('no_tween')
        recorded = record_pre_call(assembly)
        assert recorded['tween'] is None
        assert recorded['active'] is None
        study = assembly.motion_study('spread', 1.0, _service_keys())
        poses = study.sample(SAMPLE_FRACTION)
        service_offsets = _offsets_for(assembly, 'service')
        np.testing.assert_allclose(
            poses['cover'][:3, 3],
            recorded['solved']['cover'][:3, 3] + (
                SAMPLE_FRACTION * service_offsets['cover']),
            atol=1e-15,
            rtol=0.0,
        )
        assert_restored(assembly, recorded)
        np.testing.assert_allclose(
            instance_display_transform(cover),
            recorded['solved']['cover'],
            atol=1e-15,
            rtol=0.0,
        )

    def test_repeated_sampling_keeps_the_original_tween_and_warm_poses(self):
        assembly, cover, _panel = _spread_assembly('repeat')
        _establish_tween(assembly, tween_view='service')
        recorded = record_pre_call(assembly)
        study = assembly.motion_study('spread', 1.0, _service_keys())
        first = study.sample(SAMPLE_FRACTION)
        assert_restored(assembly, recorded)
        warm = {
            name: np.array(pose, dtype=np.float64, copy=True)
            for name, pose in study._warm_poses.items()
        }
        second = study.sample(0.5)
        assert_restored(assembly, recorded)
        service_offsets = _offsets_for(assembly, 'service')
        np.testing.assert_allclose(
            first['cover'][:3, 3],
            recorded['solved']['cover'][:3, 3] + (
                SAMPLE_FRACTION * service_offsets['cover']),
            atol=1e-15,
            rtol=0.0,
        )
        np.testing.assert_allclose(
            second['cover'][:3, 3],
            recorded['solved']['cover'][:3, 3] + (
                0.5 * service_offsets['cover']),
            atol=1e-15,
            rtol=0.0,
        )
        assert not np.allclose(first['cover'], second['cover'], atol=1e-9)
        for name, pose in warm.items():
            np.testing.assert_array_equal(study._warm_poses[name], pose)
        np.testing.assert_allclose(
            instance_display_transform(cover)[:3, 3],
            recorded['solved']['cover'][:3, 3] + (
                TWEEN_FRACTION * service_offsets['cover']),
            atol=1e-15,
            rtol=0.0,
        )

    def test_applying_configuration_flag_is_restored(self):
        assembly, _cover, _panel = _spread_assembly('config_flag')
        assembly._applying_configuration = True
        _establish_tween(assembly, tween_view='service')
        recorded = record_pre_call(assembly)
        assert recorded['applying'] is True
        study = assembly.motion_study('spread', 1.0, _service_keys())
        study.sample(SAMPLE_FRACTION)
        assert_restored(assembly, recorded)
        assert assembly._applying_configuration is True

    def test_sample_restores_tween_at_fraction_zero(self, monkeypatch):
        assembly, cover, _panel = _spread_assembly('frac_zero')
        _establish_tween(assembly, tween_view='service', fraction=0.0)
        recorded = record_pre_call(assembly)
        assert recorded['tween'] == ('service', 0.0)
        log = _hook_log(monkeypatch)
        study = assembly.motion_study('spread', 1.0, _service_keys())
        poses = study.sample(SAMPLE_FRACTION)
        service_offsets = _offsets_for(assembly, 'service')
        np.testing.assert_allclose(
            poses['cover'][:3, 3],
            recorded['solved']['cover'][:3, 3] + (
                SAMPLE_FRACTION * service_offsets['cover']),
            atol=1e-15,
            rtol=0.0,
        )
        assert_restored(assembly, recorded)
        live = getattr(assembly, '_explode_tween', None)
        assert live == ('service', 0.0)
        np.testing.assert_allclose(
            instance_display_transform(cover),
            recorded['solved']['cover'],
            atol=1e-15,
            rtol=0.0,
        )
        frac_calls = [entry for entry in log if entry[0] == 'apply_frac']
        assert frac_calls[-1] == ('apply_frac', 'service', 0.0)
        assert ('bump_clock',) in log


class TestFailureRestoresTween:

    def test_solve_failure_keeps_the_tween_and_previous_warm_poses(self):
        assembly, lid, cover = _unsolvable_with_cover()
        _establish_tween(assembly, tween_view='service')
        recorded = record_pre_call(assembly)
        study = assembly.motion_study(
            'slide',
            1.0,
            (
                MotionKey(t=0.0, mate='gap', value=0.0 * mm),
                MotionKey(t=1.0, mate='gap', value=10.0 * mm),
            ),
        )
        study.sample(0.0)
        assert_restored(assembly, recorded)
        warm_after_ok = {
            name: np.array(pose, dtype=np.float64, copy=True)
            for name, pose in study._warm_poses.items()
        }
        with pytest.raises(ValueError) as caught:
            study.sample(1.0)
        assert str(caught.value) == SOLVE_DID_NOT_CONVERGE_PIN
        assert str(caught.value) == 'Motion study solve did not converge.'
        assert_restored(assembly, recorded)
        assert study._warm_poses.keys() == warm_after_ok.keys()
        for name, pose in warm_after_ok.items():
            np.testing.assert_array_equal(study._warm_poses[name], pose)
        np.testing.assert_array_equal(
            instance_solved_transform(lid), recorded['solved']['lid'])
        np.testing.assert_allclose(
            instance_display_transform(cover)[:3, 3],
            recorded['displayed']['cover'][:3, 3],
            atol=1e-15,
            rtol=0.0,
        )

    def test_explode_compute_failure_after_transient_changes_restores_tween(
            self, monkeypatch):
        assembly, cover, _panel = _spread_assembly('explode_fail')
        _establish_tween(assembly, tween_view='service')
        recorded = record_pre_call(assembly)
        study = assembly.motion_study('spread', 1.0, _service_keys())
        study.sample(0.0)
        assert_restored(assembly, recorded)
        warm_after_ok = {
            name: np.array(pose, dtype=np.float64, copy=True)
            for name, pose in study._warm_poses.items()
        }

        import kenforma.assembly.explode as explode_mod
        real_apply = explode_mod._apply_explode_fraction
        calls = {'n': 0}

        def apply_then_fail(asm, name, t):
            real_apply(asm, name, t)
            calls['n'] += 1
            if calls['n'] == 1:
                raise ExplodeError(
                    ExplodeError.ZERO_DIRECTION,
                    ZERO_DIRECTION_PIN,
                )

        # Restore imports explode helpers inside the function so this
        # module-level monkeypatch is visible. Do not hoist those
        # imports in motion.py or this test goes vacuous.
        monkeypatch.setattr(
            explode_mod, '_apply_explode_fraction', apply_then_fail)
        with pytest.raises(ExplodeError) as caught:
            study.sample(SAMPLE_FRACTION)
        assert str(caught.value) == ZERO_DIRECTION_PIN
        assert str(caught.value) == (
            'Explode step has a zero-length direction.'
        )
        assert caught.value.code == ExplodeError.ZERO_DIRECTION
        assert_restored(assembly, recorded)
        assert study._warm_poses.keys() == warm_after_ok.keys()
        for name, pose in warm_after_ok.items():
            np.testing.assert_array_equal(study._warm_poses[name], pose)
        np.testing.assert_allclose(
            instance_display_transform(cover)[:3, 3],
            recorded['displayed']['cover'][:3, 3],
            atol=1e-15,
            rtol=0.0,
        )
        assert calls['n'] >= 2


class TestStaleTweenViewRestore:
    """B1/B2: a deleted, renamed, or invalid tween view must not raise
    from finally, must not mask a solve error, and must still bump."""

    @pytest.mark.parametrize('kind', ['deleted', 'renamed', 'invalid'])
    def test_stale_tween_view_does_not_fail_sample(self, monkeypatch, kind):
        assembly, _cover, _panel = _spread_assembly(f'stale_ok_{kind}')
        _establish_tween(assembly, tween_view='service')
        recorded = record_pre_call(assembly)
        _stale_service_view(assembly, kind)
        log = _hook_log(monkeypatch)
        study = assembly.motion_study('spread', 1.0, _inspect_keys())
        poses = study.sample(SAMPLE_FRACTION)
        inspect_offsets = _offsets_for(assembly, 'inspect')
        np.testing.assert_allclose(
            poses['panel'][:3, 3],
            recorded['solved']['panel'][:3, 3] + (
                SAMPLE_FRACTION * inspect_offsets['panel']),
            atol=1e-15,
            rtol=0.0,
        )
        assert_stale_tween_cleared(assembly, recorded)
        assert ('bump_clock',) in log

    @pytest.mark.parametrize('kind', ['deleted', 'renamed', 'invalid'])
    def test_stale_tween_view_does_not_mask_solve_error(
            self, monkeypatch, kind):
        assembly, lid, _cover = _unsolvable_with_cover(f'stale_fail_{kind}')
        _establish_tween(assembly, tween_view='service')
        recorded = record_pre_call(assembly)
        _stale_service_view(assembly, kind)
        log = _hook_log(monkeypatch)
        study = assembly.motion_study(
            'slide',
            1.0,
            (
                MotionKey(t=0.0, mate='gap', value=0.0 * mm),
                MotionKey(t=1.0, mate='gap', value=10.0 * mm),
            ),
        )
        with pytest.raises(ValueError) as caught:
            study.sample(1.0)
        assert str(caught.value) == SOLVE_DID_NOT_CONVERGE_PIN
        assert str(caught.value) == 'Motion study solve did not converge.'
        assert type(caught.value) is ValueError
        assert_stale_tween_cleared(assembly, recorded)
        assert ('bump_clock',) in log
        np.testing.assert_array_equal(
            instance_solved_transform(lid), recorded['solved']['lid'])


class TestRestoreErrorPropagation:
    """Non-explode restore errors and committed-view restore failures
    must surface; they are not best-effort."""

    def test_non_explode_error_from_tween_reapply_propagates(
            self, monkeypatch):
        assembly, _base, _lid, _mate, _cover = _hinge_with_cover(
            'tween_typeerror')
        _establish_tween(assembly, tween_view='service')
        log = _hook_log(monkeypatch)
        import kenforma.assembly.explode as explode_mod

        def raise_typeerror(*args, **kwargs):
            raise TypeError('tween restore TypeError')

        monkeypatch.setattr(
            explode_mod, '_apply_explode_fraction', raise_typeerror)
        study = assembly.motion_study(
            'open',
            2.0,
            (
                MotionKey(t=0.0, mate='hinge', value=0.0 * degree),
                MotionKey(t=2.0, mate='hinge', value=110.0 * degree),
            ),
        )
        with pytest.raises(TypeError) as caught:
            study.sample(1.0)
        assert str(caught.value) == 'tween restore TypeError'
        assert type(caught.value) is TypeError
        assert ('bump_clock',) in log

    def test_failing_committed_view_restore_surfaces(self, monkeypatch):
        assembly, _cover, _panel = _spread_assembly('commit_restore_fail')
        assembly.apply_explode('inspect')
        assert assembly.active_explode == 'inspect'
        log = _hook_log(monkeypatch)
        study = assembly.motion_study('spread', 1.0, _service_keys())
        del assembly._explode_views['inspect']
        with pytest.raises(ExplodeError) as caught:
            study.sample(1.0)
        assert caught.value.code == ExplodeError.UNKNOWN_VIEW
        assert str(caught.value) == "Explode view 'inspect' was not found."
        # t == 1 committed 'service'. Swallowing the inspect restore
        # would return poses with _active_explode left on that sampled
        # view. The restore error must surface instead.
        assert ('bump_clock',) in log


class TestCorruptTweenSnapshot:
    """S2: a corrupt tween must not refuse sample() before try."""

    @pytest.mark.parametrize('corrupt', [
        ('service', float('nan')),
        ('service', 1.5),
        'not-a-pair',
        ('', 0.25),
        ('service', 'bad'),
    ])
    def test_corrupt_tween_does_not_refuse_sample(self, monkeypatch, corrupt):
        assembly, _cover, _panel = _spread_assembly('corrupt_tween')
        assembly._explode_tween = corrupt
        vis_gen = int(assembly._visibility_clock.generation)
        explode_gen = int(assembly._explode_generation)
        log = _hook_log(monkeypatch)
        study = assembly.motion_study('spread', 1.0, _service_keys())
        poses = study.sample(SAMPLE_FRACTION)
        assert 'cover' in poses
        assert getattr(assembly, '_explode_tween', None) is None
        assert int(assembly._visibility_clock.generation) > vis_gen
        assert int(assembly._explode_generation) > explode_gen
        assert ('bump_clock',) in log


class TestNoPublicApiOrFormatChange:

    def test_restore_helpers_are_not_exported(self):
        import kenforma.assembly as pkg
        from kenforma.assembly import motion as motion_mod

        assert not hasattr(pkg, '_restore_explode_display')
        assert not hasattr(pkg, '_copy_explode_tween')
        assert callable(motion_mod._restore_explode_display)
        assert callable(motion_mod._copy_explode_tween)

    def test_copy_explode_tween_drops_corrupt_pairs(self):
        from kenforma.assembly import motion as motion_mod

        assert motion_mod._copy_explode_tween(None) is None
        assert motion_mod._copy_explode_tween(('service', 0.25)) == (
            'service', 0.25)
        assert motion_mod._copy_explode_tween(('service', 0.0)) == (
            'service', 0.0)
        assert motion_mod._copy_explode_tween(
            ('service', float('nan'))) is None
        assert motion_mod._copy_explode_tween(('service', 1.5)) is None
        assert motion_mod._copy_explode_tween('not-a-pair') is None
        assert motion_mod._copy_explode_tween(('service', 'bad')) is None
        assert motion_mod._copy_explode_tween(('', 0.25)) is None

    def test_to_dict_omits_tween_and_studies(self):
        assembly, _cover, _panel = _spread_assembly('to_dict_pin')
        before = assembly.to_dict()
        _establish_tween(assembly, tween_view='service')
        assembly.motion_study('spread', 1.0, _service_keys())
        after = assembly.to_dict()
        assert after == before
        assert 'motion' not in after
        assert 'motion_studies' not in after
        assert '_explode_tween' not in after
        assert after.get('active_explode') is None
