"""
tests/test_motion_export_validation_side_effects.py
===================================================
Invalid motion-study frame-export inputs must refuse before any
filesystem side effect. A nested destination is not created for a
bad fps, a PermissionError from mkdir does not hide BAD_FPS, and
duration * fps overflow is refused before mkdir.

Valid 2 s / 4 fps export, zero-duration export, numeric coercions,
and a sampler failure after valid input stay on the existing
contracts. No public API or save-format change.
"""

from __future__ import annotations

import inspect
import json
import math
from pathlib import Path

import numpy as np
import pytest

from kenforma.assembly import Assembly, MotionKey, MotionStudy, PartInstance
from kenforma.units import UnitSystem, degree, mm, second


BAD_FPS_PIN = 'Motion study fps must be a positive finite number.'
FRAME_COUNT_OVERFLOW_PIN = (
    'Motion study duration * fps overflowed the frame count.'
)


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
    """Two plates with a named angle mate (the public hinge fixture)."""
    units = _units()
    assembly = Assembly(name, units, base_path=Path('/tmp'))
    base = _instance('base', units)
    lid = _instance('lid', units)
    base._assembly = assembly
    lid._assembly = assembly
    assembly._instances.append(base)
    assembly._instances.append(lid)
    assembly.mate_fixed(base, name='ground')
    assembly.mate_angle(
        base.face('+Z'), lid.face('+Z'),
        angle=0.0 * degree, name='hinge',
    )
    result = assembly.solve()
    assert result.converged, result.message
    return assembly, base, lid, assembly.mates[-1]


def _open_keys():
    return (
        MotionKey(t=0.0, mate='hinge', value=0.0 * degree),
        MotionKey(t=2.0, mate='hinge', value=110.0 * degree),
    )


def _open_study(name: str = 'open'):
    assembly, _base, _lid, _mate = _hinge(name)
    study = assembly.motion_study('open', 2.0 * second, _open_keys())
    return assembly, study


def _nested_dest(tmp_path: Path) -> Path:
    return tmp_path / 'nested' / 'frames'


def _assert_dest_untouched(dest: Path) -> None:
    assert not dest.exists()
    assert not dest.parent.exists()


@pytest.fixture
def side_effect_spies(monkeypatch):
    """Record mkdir / sample / PNG-writer / write_text calls."""
    mkdir_calls: list = []
    sample_calls: list = []
    writer_calls: list = []
    write_calls: list = []
    original_mkdir = Path.mkdir
    original_sample = MotionStudy.sample
    original_write = Path.write_text

    def counting_mkdir(self, *args, **kwargs):
        mkdir_calls.append((Path(self), args, kwargs))
        return original_mkdir(self, *args, **kwargs)

    def counting_sample(self, t):
        sample_calls.append(t)
        return original_sample(self, t)

    def counting_writer():
        writer_calls.append(True)
        return None

    def counting_write_text(self, *args, **kwargs):
        write_calls.append(Path(self))
        return original_write(self, *args, **kwargs)

    monkeypatch.setattr(Path, 'mkdir', counting_mkdir)
    monkeypatch.setattr(MotionStudy, 'sample', counting_sample)
    monkeypatch.setattr(
        'kenforma.assembly.motion._offscreen_png_writer', counting_writer,
    )
    monkeypatch.setattr(Path, 'write_text', counting_write_text)
    return {
        'mkdir': mkdir_calls,
        'sample': sample_calls,
        'writer': writer_calls,
        'writes': write_calls,
    }


class TestInvalidFpsDoesNotTouchTheFilesystem:

    @pytest.mark.parametrize('fps', [
        0,
        0.0,
        -1,
        -4.0,
        float('nan'),
        float('inf'),
        float('-inf'),
    ])
    def test_nested_destination_is_not_created(
            self, tmp_path, side_effect_spies, fps):
        _assembly, study = _open_study('bad_fps_nested')
        dest = _nested_dest(tmp_path)
        with pytest.raises(ValueError) as caught:
            study.export_frames(dest, fps=fps)
        assert str(caught.value) == BAD_FPS_PIN
        assert str(caught.value) == (
            'Motion study fps must be a positive finite number.'
        )
        _assert_dest_untouched(dest)
        assert side_effect_spies['mkdir'] == []
        assert side_effect_spies['sample'] == []
        assert side_effect_spies['writer'] == []
        assert side_effect_spies['writes'] == []
        assert list(tmp_path.glob('**/*')) == []


class TestMkdirPermissionErrorLosesToInvalidFps:

    def test_invalid_fps_raises_before_mkdir(self, monkeypatch, tmp_path):
        _assembly, study = _open_study('fps_before_permission')
        dest = _nested_dest(tmp_path)
        mkdir_calls: list = []

        def boom(self, *args, **kwargs):
            mkdir_calls.append(Path(self))
            raise PermissionError(13, 'Permission denied', str(self))

        monkeypatch.setattr(Path, 'mkdir', boom)
        sample_calls: list = []
        monkeypatch.setattr(
            MotionStudy, 'sample',
            lambda self, t: sample_calls.append(t) or (_ for _ in ()).throw(
                AssertionError('sample must not run')),
        )
        writer_calls: list = []
        monkeypatch.setattr(
            'kenforma.assembly.motion._offscreen_png_writer',
            lambda: writer_calls.append(True) or (_ for _ in ()).throw(
                AssertionError('writer must not run')),
        )

        with pytest.raises(ValueError) as caught:
            study.export_frames(dest, fps=0)
        assert str(caught.value) == (
            'Motion study fps must be a positive finite number.'
        )
        assert mkdir_calls == []
        assert sample_calls == []
        assert writer_calls == []
        _assert_dest_untouched(dest)

    def test_valid_fps_still_propagates_permissionerror(
            self, monkeypatch, tmp_path):
        _assembly, study = _open_study('permission_after_valid_fps')
        dest = _nested_dest(tmp_path)
        mkdir_calls: list = []

        def boom(self, *args, **kwargs):
            mkdir_calls.append(Path(self))
            raise PermissionError(13, 'Permission denied', str(self))

        monkeypatch.setattr(Path, 'mkdir', boom)
        with pytest.raises(PermissionError) as caught:
            study.export_frames(dest, fps=4)
        assert isinstance(caught.value, PermissionError)
        assert str(caught.value) != (
            'Motion study fps must be a positive finite number.'
        )
        assert mkdir_calls == [dest]
        _assert_dest_untouched(dest)


class TestNonNumericFpsConversion:

    def test_none_is_refused_before_mkdir(self, tmp_path, side_effect_spies):
        _assembly, study = _open_study('fps_none')
        dest = _nested_dest(tmp_path)
        with pytest.raises(TypeError) as caught:
            study.export_frames(dest, fps=None)
        assert 'float()' in str(caught.value)
        _assert_dest_untouched(dest)
        assert side_effect_spies['mkdir'] == []
        assert side_effect_spies['sample'] == []
        assert side_effect_spies['writer'] == []
        assert side_effect_spies['writes'] == []

    def test_non_numeric_string_is_refused_before_mkdir(
            self, tmp_path, side_effect_spies):
        _assembly, study = _open_study('fps_nope')
        dest = _nested_dest(tmp_path)
        with pytest.raises(ValueError) as caught:
            study.export_frames(dest, fps='nope')
        assert str(caught.value) == "could not convert string to float: 'nope'"
        assert str(caught.value) != (
            'Motion study fps must be a positive finite number.'
        )
        _assert_dest_untouched(dest)
        assert side_effect_spies['mkdir'] == []
        assert side_effect_spies['sample'] == []
        assert side_effect_spies['writer'] == []
        assert side_effect_spies['writes'] == []


class TestFrameCountOverflow:

    def test_finite_product_overflow_is_refused_before_mkdir(
            self, tmp_path, side_effect_spies):
        _assembly, study = _open_study('fps_overflow')
        dest = _nested_dest(tmp_path)
        fps = 1e308
        assert math.isfinite(fps)
        assert math.isfinite(study._duration_s)
        assert not math.isfinite(study._duration_s * fps)
        with pytest.raises(ValueError) as caught:
            study.export_frames(dest, fps=fps)
        assert str(caught.value) == FRAME_COUNT_OVERFLOW_PIN
        assert str(caught.value) == (
            'Motion study duration * fps overflowed the frame count.'
        )
        _assert_dest_untouched(dest)
        assert side_effect_spies['mkdir'] == []
        assert side_effect_spies['sample'] == []
        assert side_effect_spies['writer'] == []
        assert side_effect_spies['writes'] == []


class TestAcceptedNumericCoercions:

    @pytest.mark.parametrize('fps', [4, 4.0, np.float64(4.0), '4'])
    def test_current_numeric_coercions_still_export_nine_frames(
            self, tmp_path, fps):
        _assembly, study = _open_study('fps_coercion')
        written = study.export_frames(tmp_path, fps=fps)
        records = sorted(tmp_path.glob('frame_*.json'))
        assert len(written) == 9
        assert len(records) == 9


class TestValidExportUnchanged:

    def test_two_seconds_at_four_fps_writes_nine_monotonic_pose_jsons(
            self, tmp_path):
        _assembly, study = _open_study('export_frames_pin')
        written = study.export_frames(tmp_path, fps=4)
        records = sorted(tmp_path.glob('*.json'))
        assert [path.name for path in records] == [
            f'frame_{index:04d}.json' for index in range(9)
        ]
        assert written == records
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
        assert set(first) == {'t', 'poses'}
        assert set(first['poses']) == {'base', 'lid'}
        lid = np.asarray(first['poses']['lid'], dtype=np.float64)
        assert lid.shape == (4, 4)
        assert list(tmp_path.glob('*.png')) == []

    def test_zero_duration_writes_one_frame_at_t_zero(self, tmp_path):
        assembly, _base, _lid, _mate = _hinge('zero_duration')
        study = assembly.motion_study('still', 0.0, ())
        written = study.export_frames(tmp_path, fps=4)
        records = sorted(tmp_path.glob('*.json'))
        assert len(written) == 1
        assert [path.name for path in records] == ['frame_0000.json']
        payload = json.loads(records[0].read_text(encoding='utf-8'))
        assert payload['t'] == pytest.approx(0.0, abs=0.0)
        assert set(payload) == {'t', 'poses'}
        assert set(payload['poses']) == {'base', 'lid'}
        assert list(tmp_path.glob('*.png')) == []


class TestFailingSamplerIsNotNumericValidation:

    def test_sample_error_after_valid_fps_is_not_bad_fps(
            self, monkeypatch, tmp_path):
        _assembly, study = _open_study('sampler_fails')
        dest = tmp_path / 'frames'

        def boom(self, t):
            raise RuntimeError('sampler failed after valid fps')

        monkeypatch.setattr(MotionStudy, 'sample', boom)
        with pytest.raises(RuntimeError) as caught:
            study.export_frames(dest, fps=4)
        assert str(caught.value) == 'sampler failed after valid fps'
        assert dest.is_dir()
        assert list(dest.glob('*')) == []


class TestExportFramesPublicContract:

    def test_signature_and_assembly_exports_are_unchanged(self):
        signature = inspect.signature(MotionStudy.export_frames)
        assert list(signature.parameters) == ['self', 'dir', 'fps']
        import kenforma.assembly as pkg
        assert pkg.MotionKey is MotionKey
        assert pkg.MotionStudy is MotionStudy
        assert not hasattr(pkg, '_FRAME_COUNT_OVERFLOW')
        assert not hasattr(pkg, '_validated_export_fps')
        assert not hasattr(pkg, '_validated_export_frame_count')

    def test_to_dict_still_omits_the_runtime_study(self):
        assembly, _base, _lid, _mate = _hinge('to_dict_pin')
        before = assembly.to_dict()
        assembly.motion_study('open', 2.0 * second, _open_keys())
        after = assembly.to_dict()
        assert after == before
        assert 'motion' not in after
        assert 'motion_studies' not in after
        assert 'studies' not in after

    def test_sample_midpoint_is_unchanged(self):
        assembly, _base, _lid, mate = _hinge('sample_pin')
        study = assembly.motion_study('open', 2.0, _open_keys())
        poses = study.sample(1.0)
        assert mate.angle_rad == pytest.approx(0.0, abs=0.0)
        assert set(poses) == {'base', 'lid'}
        assert poses['lid'].shape == (4, 4)
