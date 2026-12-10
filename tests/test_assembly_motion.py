"""
tests/test_assembly_motion.py
=============================
Runtime motion studies: keyframed driving mate values, explode
fractions, sampled poses, and per-frame pose export.

Slice 1 is script-only. Studies are not written to Assembly.to_dict.
"""

from __future__ import annotations

import json
import math
import struct
from pathlib import Path

import numpy as np
import pytest

from kenforma.assembly import Assembly, MotionKey, MotionStudy, PartInstance
from kenforma.assembly.explode import compute_explode_offsets, instance_solved_transform
from kenforma.assembly.motion import (
    BAD_FPS,
    DUPLICATE_T,
    EMPTY_TRACK,
    EXPLODE_FRACTION_RANGE,
    KEY_BOTH_OR_NEITHER,
    KEYS_NOT_SORTED,
    SOLVE_DID_NOT_CONVERGE,
    T_OUTSIDE_DURATION,
    UNBOUND_STUDY,
    _interpolate_hold,
    non_driving_mate_sentence,
    unknown_explode_sentence,
    unknown_mate_sentence,
)
from kenforma.units import UnitSystem, degree, mm, second


def _units():
    return UnitSystem('mm', 'degree')


def _instance(name: str, units=None) -> PartInstance:
    units = units or _units()
    return PartInstance(
        name=name,
        source_path=Path(f'{name}.kenforma'),
        part=None,
        units=units,
    )


def _hinge(name: str = 'hinge'):
    """Two plates with a named angle mate (the lid is free to swing)."""
    units = _units()
    assembly = Assembly(name, units, base_path=Path('/tmp'))
    base = _instance('base', units)
    lid = _instance('lid', units)
    base._assembly = assembly
    lid._assembly = assembly
    assembly._instances.append(base)
    assembly._instances.append(lid)
    assembly.mate_fixed(base, name='ground')
    mate = assembly.mate_angle(
        base.face('+Z'), lid.face('+Z'),
        angle=0.0 * degree, name='hinge',
    )
    result = assembly.solve()
    assert result.converged, result.message
    return assembly, base, lid, mate


def _open_keys():
    return (
        MotionKey(t=0.0, mate='hinge', value=0.0 * degree),
        MotionKey(t=2.0, mate='hinge', value=110.0 * degree),
    )


def _mate_blob(assembly) -> bytes:
    return b''.join(
        struct.pack('<dd', float(mate.offset_si), float(mate.angle_rad))
        for mate in assembly.mates
    )


def _unsigned_angle_deg(transform) -> float:
    normal = np.asarray(transform, dtype=float)[:3, :3] @ np.array(
        [0.0, 0.0, 1.0])
    cos_a = float(np.clip(np.dot(normal, [0.0, 0.0, 1.0]), -1.0, 1.0))
    return math.degrees(math.acos(cos_a))


class _Cube:
    def __init__(self, name='cube', side=0.010):
        self.name = name
        self._side = float(side)

    def bbox_si(self):
        s = self._side
        return (0.0, 0.0, 0.0), (s, s, s)

    def named_face(self, name):
        return type('Face', (), {'identifier': name, 'edges': ()})()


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


class TestHingeSample:

    def test_midpoint_is_fifty_five_degrees_and_matches_a_direct_edit(self):
        assembly, _base, lid, mate = _hinge()
        study = assembly.motion_study(
            'open', 2.0 * second, _open_keys(),
        )
        mid_si = _interpolate_hold(study._mate_tracks['hinge'], 1.0)
        fifty_five = float((55.0 * degree).to('radian').magnitude)
        assert mid_si == pytest.approx(fifty_five, abs=1e-9)

        poses = study.sample(1.0)
        assert mate.angle_rad == pytest.approx(0.0, abs=0.0)

        mate.angle_rad = fifty_five
        result = assembly.solve()
        assert result.converged, result.message
        np.testing.assert_allclose(
            poses['lid'], lid.transform, atol=1e-9, rtol=0.0,
        )
        assert _unsigned_angle_deg(poses['lid']) == pytest.approx(
            55.0, abs=1e-4)

    def test_mate_values_are_byte_identical_after_sampling(self):
        assembly, _base, _lid, _mate = _hinge()
        before = _mate_blob(assembly)
        study = assembly.motion_study('open', 2.0, _open_keys())
        study.sample(1.0)
        assert _mate_blob(assembly) == before


class TestExplodeTrack:

    def test_half_explode_is_half_the_offsets_then_state_is_restored(self):
        assembly = Assembly(name='explode_motion', units=_units())
        _attach(assembly, 'base', part=_Cube('base'))
        cover = _attach(assembly, 'cover', tz=0.012, part=_Cube('cover'))
        view = assembly.explode_view('service').step(
            instances=['cover'], direction='+Z', distance=20.0 * mm,
        )
        full = compute_explode_offsets(assembly, view)
        solved_before = {
            inst.name: instance_solved_transform(inst)
            for inst in assembly.instances
        }
        tween_before = getattr(assembly, '_explode_tween', None)
        active_before = assembly.active_explode
        study = assembly.motion_study(
            'spread',
            1.0,
            (
                MotionKey(t=0.0, explode='service', value=0.0),
                MotionKey(t=1.0, explode='service', value=1.0),
            ),
        )
        poses = study.sample(0.5)
        half = 0.5 * np.asarray(full['cover'], dtype=np.float64)
        np.testing.assert_allclose(
            poses['cover'][:3, 3],
            solved_before['cover'][:3, 3] + half,
            atol=1e-15,
        )
        np.testing.assert_allclose(
            poses['base'], solved_before['base'], atol=1e-15,
        )
        assert getattr(assembly, '_explode_tween', None) is tween_before
        assert assembly.active_explode is active_before
        np.testing.assert_array_equal(
            instance_solved_transform(cover), solved_before['cover'],
        )
        np.testing.assert_allclose(
            cover.display_transform, solved_before['cover'], atol=1e-15,
        )


class TestRefusals:

    def test_unknown_mate_sentence_is_pinned(self):
        assembly, _base, _lid, _mate = _hinge('unknown_mate')
        with pytest.raises(ValueError) as caught:
            assembly.motion_study(
                'open', 2.0,
                (
                    MotionKey(t=0.0, mate='nope', value=0.0 * degree),
                    MotionKey(t=2.0, mate='nope', value=110.0 * degree),
                ),
            )
        assert str(caught.value) == unknown_mate_sentence('nope')
        assert str(caught.value) == "Motion study names unknown mate 'nope'."

    def test_unknown_explode_view_sentence_is_pinned(self):
        assembly, _base, _lid, _mate = _hinge('unknown_explode')
        with pytest.raises(ValueError) as caught:
            assembly.motion_study(
                'spread', 1.0,
                (
                    MotionKey(t=0.0, explode='nope', value=0.0),
                    MotionKey(t=1.0, explode='nope', value=1.0),
                ),
            )
        assert str(caught.value) == unknown_explode_sentence('nope')
        assert str(caught.value) == (
            "Motion study names unknown explode view 'nope'."
        )

    def test_non_driving_mate_sentence_is_pinned(self):
        assembly, _base, _lid, _mate = _hinge('non_driving')
        with pytest.raises(ValueError) as caught:
            assembly.motion_study(
                'open', 2.0,
                (
                    MotionKey(t=0.0, mate='ground', value=0.0 * mm),
                    MotionKey(t=2.0, mate='ground', value=1.0 * mm),
                ),
            )
        assert str(caught.value) == non_driving_mate_sentence('ground')
        assert str(caught.value) == (
            "Motion study mate 'ground' is not a driving distance or "
            "angle mate."
        )

    def test_unsorted_keys_sentence_is_pinned(self):
        assembly, _base, _lid, _mate = _hinge('unsorted')
        with pytest.raises(ValueError) as caught:
            assembly.motion_study(
                'open', 2.0,
                (
                    MotionKey(t=2.0, mate='hinge', value=110.0 * degree),
                    MotionKey(t=0.0, mate='hinge', value=0.0 * degree),
                ),
            )
        assert str(caught.value) == KEYS_NOT_SORTED
        assert str(caught.value) == (
            'Motion study keys are not sorted by t.'
        )

    def test_key_t_outside_duration_sentence_is_pinned(self):
        assembly, _base, _lid, _mate = _hinge('key_outside')
        with pytest.raises(ValueError) as caught:
            assembly.motion_study(
                'open', 2.0,
                (
                    MotionKey(t=0.0, mate='hinge', value=0.0 * degree),
                    MotionKey(t=3.0, mate='hinge', value=110.0 * degree),
                ),
            )
        assert str(caught.value) == T_OUTSIDE_DURATION
        assert str(caught.value) == (
            'Motion study t is outside [0, duration].'
        )

    def test_sample_t_outside_duration_sentence_is_pinned(self):
        assembly, _base, _lid, _mate = _hinge('sample_outside')
        study = assembly.motion_study('open', 2.0, _open_keys())
        with pytest.raises(ValueError) as caught:
            study.sample(-0.1)
        assert str(caught.value) == T_OUTSIDE_DURATION
        with pytest.raises(ValueError) as caught:
            study.sample(2.1)
        assert str(caught.value) == T_OUTSIDE_DURATION
        assert str(caught.value) == (
            'Motion study t is outside [0, duration].'
        )

    def test_both_mate_and_explode_sentence_is_pinned(self):
        with pytest.raises(ValueError) as caught:
            MotionKey(
                t=0.0, mate='hinge', explode='service', value=0.0,
            )
        assert str(caught.value) == KEY_BOTH_OR_NEITHER
        assert str(caught.value) == (
            'A motion key must set exactly one of mate or explode.'
        )

    def test_neither_mate_nor_explode_sentence_is_pinned(self):
        with pytest.raises(ValueError) as caught:
            MotionKey(t=0.0, value=0.0)
        assert str(caught.value) == KEY_BOTH_OR_NEITHER
        assert str(caught.value) == (
            'A motion key must set exactly one of mate or explode.'
        )

    def test_unbound_study_sentence_is_pinned(self):
        study = MotionStudy('open', 2.0, _open_keys())
        with pytest.raises(ValueError) as caught:
            study.sample(1.0)
        assert str(caught.value) == UNBOUND_STUDY
        assert str(caught.value) == (
            'Motion study is not bound to an assembly.'
        )

    def test_bad_fps_sentence_is_pinned(self, tmp_path):
        assembly, _base, _lid, _mate = _hinge('bad_fps')
        study = assembly.motion_study('open', 2.0, _open_keys())
        with pytest.raises(ValueError) as caught:
            study.export_frames(tmp_path, fps=0)
        assert str(caught.value) == BAD_FPS
        assert str(caught.value) == (
            'Motion study fps must be a positive finite number.'
        )
        with pytest.raises(ValueError) as caught:
            study.export_frames(tmp_path, fps=float('inf'))
        assert str(caught.value) == (
            'Motion study fps must be a positive finite number.'
        )

    def test_empty_track_sentence_is_pinned(self):
        with pytest.raises(ValueError) as caught:
            _interpolate_hold((), 0.5)
        assert str(caught.value) == EMPTY_TRACK
        assert str(caught.value) == 'Motion study track has no keys.'

    def test_keys_must_be_motion_key_typeerror_is_pinned(self):
        with pytest.raises(TypeError) as caught:
            MotionStudy('open', 2.0, [{'t': 0.0}])
        assert str(caught.value) == (
            'MotionStudy(keys=...) requires MotionKey items, got '
            'dict.'
        )

    def test_non_time_duration_typeerror_is_pinned(self):
        with pytest.raises(TypeError) as caught:
            MotionStudy('open', 2.0 * mm, _open_keys())
        assert str(caught.value) == (
            'MotionStudy(duration=...) requires a time Quantity '
            '(e.g. 2 * second); got a Quantity with non-time '
            'dimensionality.'
        )

    def test_non_numeric_duration_typeerror_is_pinned(self):
        with pytest.raises(TypeError) as caught:
            MotionStudy('open', '2s', _open_keys())
        assert str(caught.value) == (
            'MotionStudy(duration=...) requires a time Quantity '
            '(e.g. 2 * second) or a finite number of seconds, got '
            'str.'
        )

    def test_non_time_sample_t_typeerror_is_pinned(self):
        assembly, _base, _lid, _mate = _hinge('bad_sample_t')
        study = assembly.motion_study('open', 2.0, _open_keys())
        with pytest.raises(TypeError) as caught:
            study.sample(1.0 * mm)
        assert str(caught.value) == (
            'MotionStudy(t=...) requires a time Quantity '
            '(e.g. 2 * second); got a Quantity with non-time '
            'dimensionality.'
        )

    def test_bare_float_mate_value_typeerror_is_pinned(self):
        assembly, _base, _lid, _mate = _hinge('bare_angle')
        with pytest.raises(TypeError) as caught:
            assembly.motion_study(
                'open', 2.0,
                (
                    MotionKey(t=0.0, mate='hinge', value=0.0),
                    MotionKey(t=2.0, mate='hinge', value=1.0),
                ),
            )
        assert str(caught.value) == (
            'MotionKey(value=...) requires an angle Quantity '
            '(e.g. 360 * degree), got float.'
        )

    def test_duplicate_t_on_the_same_track_sentence_is_pinned(self):
        assembly, _base, _lid, _mate = _hinge('duplicate_t')
        with pytest.raises(ValueError) as caught:
            assembly.motion_study(
                'open', 2.0,
                (
                    MotionKey(t=0.0, mate='hinge', value=0.0 * degree),
                    MotionKey(t=0.0, mate='hinge', value=110.0 * degree),
                ),
            )
        assert str(caught.value) == DUPLICATE_T
        assert str(caught.value) == (
            'Motion study keys must not share t on the same track.'
        )

    def test_explode_fraction_above_one_sentence_is_pinned(self):
        assembly = Assembly(name='explode_hi', units=_units())
        _attach(assembly, 'cover', tz=0.012, part=_Cube('cover'))
        assembly.explode_view('service').step(
            instances=['cover'], direction='+Z', distance=20.0 * mm,
        )
        with pytest.raises(ValueError) as caught:
            assembly.motion_study(
                'spread', 1.0,
                (
                    MotionKey(t=0.0, explode='service', value=0.0),
                    MotionKey(t=1.0, explode='service', value=1.5),
                ),
            )
        assert str(caught.value) == EXPLODE_FRACTION_RANGE
        assert str(caught.value) == (
            'Motion study explode fraction must be in [0, 1].'
        )


class TestUnsolvableDrive:

    def test_non_converged_solve_refuses_and_does_not_update_warm_poses(self):
        units = _units()
        assembly = Assembly('unsolvable_drive', units, base_path=Path('/tmp'))
        base = _instance('base', units)
        lid = _instance('lid', units)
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
        result = assembly.solve()
        assert result.converged, result.message
        study = assembly.motion_study(
            'slide', 1.0,
            (
                MotionKey(t=0.0, mate='gap', value=0.0 * mm),
                MotionKey(t=1.0, mate='gap', value=10.0 * mm),
            ),
        )
        authored = lid.transform.copy()
        study.sample(0.0)
        warm_after_ok = {
            name: np.array(pose, copy=True)
            for name, pose in study._warm_poses.items()
        }
        before = _mate_blob(assembly)
        with pytest.raises(ValueError) as caught:
            study.sample(1.0)
        assert str(caught.value) == SOLVE_DID_NOT_CONVERGE
        assert str(caught.value) == 'Motion study solve did not converge.'
        assert _mate_blob(assembly) == before
        assert study._warm_poses.keys() == warm_after_ok.keys()
        for name, pose in warm_after_ok.items():
            np.testing.assert_array_equal(study._warm_poses[name], pose)
        np.testing.assert_array_equal(lid.transform, authored)

        first_fail = assembly.motion_study(
            'slide_direct', 1.0,
            (
                MotionKey(t=0.0, mate='gap', value=0.0 * mm),
                MotionKey(t=1.0, mate='gap', value=10.0 * mm),
            ),
        )
        assert first_fail._warm_poses is None
        with pytest.raises(ValueError) as caught:
            first_fail.sample(1.0)
        assert str(caught.value) == 'Motion study solve did not converge.'
        assert first_fail._warm_poses is None


class TestTrackEdges:

    def test_zero_keys_samples_the_current_solved_poses(self):
        assembly, _base, lid, _mate = _hinge('zero_keys')
        current = {inst.name: inst.transform.copy() for inst in assembly.instances}
        study = assembly.motion_study('still', 2.0, ())
        poses = study.sample(1.0)
        assert set(poses) == {'base', 'lid'}
        assert poses['lid'].shape == (4, 4)
        np.testing.assert_array_equal(lid.transform, current['lid'])

    def test_one_key_holds_that_value_for_every_t(self):
        assembly, _base, lid, mate = _hinge('one_key')
        held = 40.0 * degree
        study = assembly.motion_study(
            'open', 2.0,
            (MotionKey(t=0.5, mate='hinge', value=held),),
        )
        held_si = float(held.to('radian').magnitude)
        assert _interpolate_hold(study._mate_tracks['hinge'], 0.0) == (
            pytest.approx(held_si, abs=1e-9)
        )
        assert _interpolate_hold(study._mate_tracks['hinge'], 2.0) == (
            pytest.approx(held_si, abs=1e-9)
        )
        poses = study.sample(0.0)
        mate.angle_rad = held_si
        result = assembly.solve()
        assert result.converged, result.message
        np.testing.assert_allclose(
            poses['lid'], lid.transform, atol=1e-9, rtol=0.0,
        )

    def test_duplicate_t_on_different_tracks_is_allowed(self):
        assembly, _base, lid, _mate = _hinge('dup_t_tracks')
        _attach(assembly, 'cover', tz=0.012, part=_Cube('cover'))
        assembly.explode_view('service').step(
            instances=['cover'], direction='+Z', distance=20.0 * mm,
        )
        study = assembly.motion_study(
            'both', 2.0,
            (
                MotionKey(t=0.0, mate='hinge', value=0.0 * degree),
                MotionKey(t=0.0, explode='service', value=0.0),
                MotionKey(t=2.0, mate='hinge', value=110.0 * degree),
                MotionKey(t=2.0, explode='service', value=1.0),
            ),
        )
        poses = study.sample(1.0)
        assert 'lid' in poses
        assert 'cover' in poses


class TestExportFrames:

    def test_four_fps_over_two_seconds_writes_nine_monotonic_pose_records(
            self, tmp_path):
        assembly, _base, _lid, _mate = _hinge('export_frames')
        study = assembly.motion_study('open', 2.0, _open_keys())
        written = study.export_frames(tmp_path, fps=4)
        records = sorted(tmp_path.glob('*.json'))
        assert len(records) == 9
        assert len(written) == 9
        times = [
            json.loads(path.read_text(encoding='utf-8'))['t']
            for path in records
        ]
        assert times == sorted(times)
        for earlier, later in zip(times, times[1:]):
            assert later > earlier
        assert times[0] == pytest.approx(0.0, abs=0.0)
        assert times[-1] == pytest.approx(2.0, abs=1e-12)
        first = json.loads(records[0].read_text(encoding='utf-8'))
        assert set(first['poses']) == {'base', 'lid'}
        assert np.asarray(first['poses']['lid']).shape == (4, 4)


class TestNoSaveFormatChange:

    def test_to_dict_is_identical_with_and_without_a_study(self):
        assembly, _base, _lid, _mate = _hinge('to_dict_pin')
        before = assembly.to_dict()
        assembly.motion_study('open', 2.0 * second, _open_keys())
        after = assembly.to_dict()
        assert after == before
        assert 'motion' not in after
        assert 'motion_studies' not in after
        assert 'studies' not in after


class TestPublicApi:

    def test_motion_types_are_exported_from_the_assembly_package(self):
        import kenforma.assembly as pkg
        assert pkg.MotionKey is MotionKey
        assert pkg.MotionStudy is MotionStudy
        assembly, _base, _lid, _mate = _hinge('api_export')
        study = assembly.motion_study('open', 2.0, _open_keys())
        assert isinstance(study, MotionStudy)
        assert study.name == 'open'
