"""
tests/test_motion_numeric_conversion_edges.py
=============================================
Review-requested analytic cases on motion numeric conversion.

A valid study with fps=10**1000 must raise the inherited
OverflowError during float conversion, before Path construction,
mkdir, writer discovery, sampling, or a file write. MotionStudy
construction refuses nonfinite duration with the existing t-range
sentence. Direct _validated_export_frame_count coverage of a
nonfinite duration is defensive: it is not a supported way to
mutate a public study's duration or to construct an invalid
public study.

No production change. No new public API or save-format change.
Existing l_3 side-effect tests remain read-only; n_1 / #3785
tween restoration is out of scope.
"""

from __future__ import annotations

import inspect
import json
import math
from pathlib import Path

import pint
import pytest

import kenforma.assembly.motion as motion_mod
from kenforma.assembly import Assembly, MotionKey, MotionStudy, PartInstance
from kenforma.units import UnitSystem, degree, ms, second


HUGE_INT = 10 ** 1000
T_OUTSIDE_DURATION_PIN = 'Motion study t is outside [0, duration].'
FRAME_COUNT_OVERFLOW_PIN = (
    'Motion study duration * fps overflowed the frame count.'
)
BAD_FPS_PIN = 'Motion study fps must be a positive finite number.'
NONFINITE_SECONDS = (
    float('nan'),
    float('inf'),
    float('-inf'),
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


def _as_seconds_without_finite_check(value, *, arg: str = 't') -> float:
    """Production conversion with the constructor finite check removed."""
    if isinstance(value, pint.Quantity):
        try:
            seconds = float(value.to(second).magnitude)
        except pint.DimensionalityError as exc:
            raise TypeError(
                f"MotionStudy({arg}=...) requires a time Quantity "
                f"(e.g. 2 * second); got a Quantity with non-time "
                f"dimensionality."
            ) from exc
    elif isinstance(value, (int, float)) and not isinstance(value, bool):
        seconds = float(value)
    else:
        raise TypeError(
            f"MotionStudy({arg}=...) requires a time Quantity "
            f"(e.g. 2 * second) or a finite number of seconds, got "
            f"{type(value).__name__}."
        )
    return seconds


@pytest.fixture
def conversion_bombs(monkeypatch):
    """Path / mkdir / sample / writer / write_text must not run."""
    path_calls: list = []
    mkdir_calls: list = []
    sample_calls: list = []
    writer_calls: list = []
    write_calls: list = []
    real_path = motion_mod.Path
    real_mkdir = Path.mkdir
    real_write = Path.write_text
    real_sample = MotionStudy.sample

    def path_bomb(*args, **kwargs):
        path_calls.append((args, kwargs))
        raise AssertionError(
            'Path must not be constructed before fps conversion'
        )

    def mkdir_bomb(self, *args, **kwargs):
        mkdir_calls.append(Path(self))
        raise AssertionError('mkdir must not run before fps conversion')

    def sample_bomb(self, t):
        sample_calls.append(t)
        raise AssertionError('sample must not run before fps conversion')

    def writer_bomb():
        writer_calls.append(True)
        raise AssertionError('writer must not run before fps conversion')

    def write_bomb(self, *args, **kwargs):
        write_calls.append(Path(self))
        raise AssertionError('write_text must not run before fps conversion')

    monkeypatch.setattr(motion_mod, 'Path', path_bomb)
    monkeypatch.setattr(Path, 'mkdir', mkdir_bomb)
    monkeypatch.setattr(Path, 'write_text', write_bomb)
    monkeypatch.setattr(MotionStudy, 'sample', sample_bomb)
    monkeypatch.setattr(
        'kenforma.assembly.motion._offscreen_png_writer', writer_bomb,
    )
    return {
        'path': path_calls,
        'mkdir': mkdir_calls,
        'sample': sample_calls,
        'writer': writer_calls,
        'writes': write_calls,
        'real_path': real_path,
        'real_mkdir': real_mkdir,
        'real_write': real_write,
        'real_sample': real_sample,
    }


class TestHugeIntegerFpsOverflowErrorBeforePath:
    """fps=10**1000 is inherited float conversion, not BAD_FPS."""

    def test_direct_float_conversion_raises_overflowerror(self):
        with pytest.raises(OverflowError) as caught:
            float(HUGE_INT)
        assert type(caught.value) is OverflowError
        assert not isinstance(caught.value, ValueError)

    def test_export_frames_raises_overflowerror_before_any_path(
            self, tmp_path, conversion_bombs):
        _assembly, study = _open_study('huge_fps')
        dest = _nested_dest(tmp_path)
        assert not dest.exists()
        assert not dest.parent.exists()
        with pytest.raises(OverflowError) as caught:
            study.export_frames(dest, fps=HUGE_INT)
        assert type(caught.value) is OverflowError
        assert not isinstance(caught.value, ValueError)
        assert str(caught.value) != BAD_FPS_PIN
        assert str(caught.value) != FRAME_COUNT_OVERFLOW_PIN
        assert conversion_bombs['path'] == []
        assert conversion_bombs['mkdir'] == []
        assert conversion_bombs['sample'] == []
        assert conversion_bombs['writer'] == []
        assert conversion_bombs['writes'] == []
        _assert_dest_untouched(dest)
        assert list(tmp_path.glob('**/*')) == []

    def test_overflowerror_is_not_rewritten_as_bad_fps(
            self, tmp_path, conversion_bombs):
        _assembly, study = _open_study('huge_fps_not_bad_fps')
        dest = _nested_dest(tmp_path)
        with pytest.raises(OverflowError):
            study.export_frames(dest, fps=HUGE_INT)
        with pytest.raises(ValueError) as bad_fps:
            study.export_frames(dest, fps=0)
        assert str(bad_fps.value) == (
            'Motion study fps must be a positive finite number.'
        )
        assert str(bad_fps.value) == BAD_FPS_PIN
        _assert_dest_untouched(dest)
        assert conversion_bombs['path'] == []
        assert conversion_bombs['mkdir'] == []

    def test_does_not_allocate_or_iterate_the_huge_frame_count(
            self, tmp_path, conversion_bombs, monkeypatch):
        _assembly, study = _open_study('huge_fps_no_range')
        dest = _nested_dest(tmp_path)
        range_calls: list = []
        real_range = range

        class RangeBomb:
            def __init__(self, *args):
                range_calls.append(args)
                raise AssertionError(
                    'range must not iterate a huge frame count'
                )

            def __iter__(self):
                raise AssertionError(
                    'range must not iterate a huge frame count'
                )

        monkeypatch.setattr('builtins.range', RangeBomb)
        with pytest.raises(OverflowError) as caught:
            study.export_frames(dest, fps=HUGE_INT)
        assert type(caught.value) is OverflowError
        assert range_calls == []
        monkeypatch.setattr('builtins.range', real_range)
        _assert_dest_untouched(dest)
        assert conversion_bombs['path'] == []
        assert conversion_bombs['sample'] == []
        assert conversion_bombs['writer'] == []
        assert conversion_bombs['writes'] == []


class TestConstructorRejectsNonfiniteDuration:
    """nan / +inf / -inf duration uses the existing t-range sentence."""

    @pytest.mark.parametrize('duration', NONFINITE_SECONDS)
    def test_bare_seconds_raise_the_t_range_sentence(
            self, duration, monkeypatch):
        bind_calls: list = []
        solve_calls: list = []
        real_bind = MotionStudy._bind

        def bind_bomb(self, assembly):
            bind_calls.append(assembly)
            return real_bind(self, assembly)

        monkeypatch.setattr(MotionStudy, '_bind', bind_bomb)
        assembly, _base, _lid, _mate = _hinge('bare_nonfinite')
        real_solve = assembly.solve

        def solve_bomb():
            solve_calls.append(True)
            return real_solve()

        assembly.solve = solve_bomb
        with pytest.raises(ValueError) as caught:
            assembly.motion_study('open', duration, _open_keys())
        assert str(caught.value) == T_OUTSIDE_DURATION_PIN
        assert str(caught.value) == (
            'Motion study t is outside [0, duration].'
        )
        assert str(caught.value) != FRAME_COUNT_OVERFLOW_PIN
        assert str(caught.value) != BAD_FPS_PIN
        assert bind_calls == []
        assert solve_calls == []
        assert 'open' not in getattr(assembly, '_motion_studies', {})

    @pytest.mark.parametrize('duration', NONFINITE_SECONDS)
    def test_unbound_bare_seconds_raise_before_keys_are_read(
            self, duration, monkeypatch):
        validate_calls: list = []
        real_validate = MotionStudy._validate_keys

        def validate_bomb(self):
            validate_calls.append(True)
            return real_validate(self)

        monkeypatch.setattr(MotionStudy, '_validate_keys', validate_bomb)
        with pytest.raises(ValueError) as caught:
            MotionStudy('open', duration, _open_keys())
        assert str(caught.value) == (
            'Motion study t is outside [0, duration].'
        )
        assert validate_calls == []

    @pytest.mark.parametrize('duration', NONFINITE_SECONDS)
    def test_second_quantity_raises_the_t_range_sentence(self, duration):
        qty = duration * second
        with pytest.raises(ValueError) as caught:
            MotionStudy('open', qty, ())
        assert str(caught.value) == (
            'Motion study t is outside [0, duration].'
        )
        assert str(caught.value) == T_OUTSIDE_DURATION_PIN

    @pytest.mark.parametrize('duration', NONFINITE_SECONDS)
    def test_millisecond_quantity_converts_then_refuses(self, duration):
        qty = duration * ms
        with pytest.raises(ValueError) as caught:
            MotionStudy('open', qty, ())
        assert str(caught.value) == (
            'Motion study t is outside [0, duration].'
        )

    @pytest.mark.parametrize('duration', NONFINITE_SECONDS)
    def test_bound_quantity_study_does_not_bind(self, duration, monkeypatch):
        bind_calls: list = []
        monkeypatch.setattr(
            MotionStudy, '_bind',
            lambda self, assembly: bind_calls.append(assembly),
        )
        assembly, _base, _lid, _mate = _hinge('qty_nonfinite')
        with pytest.raises(ValueError) as caught:
            assembly.motion_study(
                'open', duration * second, _open_keys(),
            )
        assert str(caught.value) == (
            'Motion study t is outside [0, duration].'
        )
        assert bind_calls == []


class TestHugeIntegerDurationInheritedConversion:
    """Huge integer duration fails float() before bind / solve."""

    def test_bare_huge_integer_raises_overflowerror_before_bind(
            self, monkeypatch):
        bind_calls: list = []
        validate_calls: list = []
        monkeypatch.setattr(
            MotionStudy, '_bind',
            lambda self, assembly: bind_calls.append(assembly),
        )
        real_validate = MotionStudy._validate_keys

        def validate_bomb(self):
            validate_calls.append(True)
            return real_validate(self)

        monkeypatch.setattr(MotionStudy, '_validate_keys', validate_bomb)
        assembly, _base, _lid, _mate = _hinge('huge_duration')
        solve_calls: list = []
        real_solve = assembly.solve

        def solve_bomb():
            solve_calls.append(True)
            return real_solve()

        assembly.solve = solve_bomb
        with pytest.raises(OverflowError) as caught:
            assembly.motion_study('open', HUGE_INT, _open_keys())
        assert type(caught.value) is OverflowError
        assert str(caught.value) != T_OUTSIDE_DURATION_PIN
        assert str(caught.value) != (
            'Motion study t is outside [0, duration].'
        )
        assert str(caught.value) != FRAME_COUNT_OVERFLOW_PIN
        assert bind_calls == []
        assert validate_calls == []
        assert solve_calls == []

    def test_unbound_bare_huge_integer_is_inherited_overflowerror(self):
        with pytest.raises(OverflowError) as caught:
            MotionStudy('open', HUGE_INT, ())
        assert type(caught.value) is OverflowError
        assert not isinstance(caught.value, ValueError)

    def test_second_quantity_huge_integer_is_inherited_overflowerror(self):
        with pytest.raises(OverflowError) as caught:
            MotionStudy('open', HUGE_INT * second, _open_keys())
        assert type(caught.value) is OverflowError
        assert str(caught.value) != (
            'Motion study t is outside [0, duration].'
        )


class TestPrivateFrameCountOverflowIsDefensive:
    """Direct helper coverage; not a public duration-mutation API."""

    @pytest.mark.parametrize('duration_s', NONFINITE_SECONDS)
    def test_nonfinite_duration_with_positive_finite_rate(
            self, duration_s):
        # Defensive coverage of _validated_export_frame_count. This is
        # not a supported way to mutate MotionStudy duration or to
        # construct an invalid public study: the constructor already
        # refuses nonfinite seconds.
        rate = 4.0
        assert math.isfinite(rate) and rate > 0.0
        assert not math.isfinite(duration_s)
        with pytest.raises(ValueError) as caught:
            motion_mod._validated_export_frame_count(duration_s, rate)
        assert str(caught.value) == FRAME_COUNT_OVERFLOW_PIN
        assert str(caught.value) == (
            'Motion study duration * fps overflowed the frame count.'
        )
        assert str(caught.value) != (
            'Motion study t is outside [0, duration].'
        )
        assert str(caught.value) != BAD_FPS_PIN

    def test_public_constructor_guard_is_a_different_sentence(self):
        with pytest.raises(ValueError) as ctor:
            MotionStudy('open', float('nan'), ())
        with pytest.raises(ValueError) as helper:
            motion_mod._validated_export_frame_count(float('nan'), 4.0)
        assert str(ctor.value) == (
            'Motion study t is outside [0, duration].'
        )
        assert str(helper.value) == (
            'Motion study duration * fps overflowed the frame count.'
        )
        assert str(ctor.value) != str(helper.value)

    def test_helper_is_not_a_public_assembly_export(self):
        import kenforma.assembly as pkg
        assert not hasattr(pkg, '_validated_export_frame_count')
        assert not hasattr(pkg, '_FRAME_COUNT_OVERFLOW')
        assert not hasattr(pkg, '_as_seconds')


class TestValidConstructionAndExportControl:
    """Small valid construction / export still works on clean main."""

    def test_two_seconds_at_four_fps_writes_nine_pose_jsons(self, tmp_path):
        assembly, study = _open_study('valid_control')
        written = study.export_frames(tmp_path, fps=4)
        records = sorted(tmp_path.glob('frame_*.json'))
        assert len(written) == 9
        assert [path.name for path in records] == [
            f'frame_{index:04d}.json' for index in range(9)
        ]
        times = [
            json.loads(path.read_text(encoding='utf-8'))['t']
            for path in records
        ]
        assert times[0] == pytest.approx(0.0, abs=0.0)
        assert times[-1] == pytest.approx(2.0, abs=1e-12)
        first = json.loads(records[0].read_text(encoding='utf-8'))
        assert set(first) == {'t', 'poses'}
        assert set(first['poses']) == {'base', 'lid'}
        assert list(tmp_path.glob('*.png')) == []

    def test_to_dict_still_omits_the_runtime_study(self):
        assembly, _base, _lid, _mate = _hinge('to_dict_control')
        before = assembly.to_dict()
        assembly.motion_study('open', 2.0 * second, _open_keys())
        after = assembly.to_dict()
        assert after == before
        assert 'motion' not in after
        assert 'motion_studies' not in after
        assert 'studies' not in after

    def test_export_frames_signature_is_unchanged(self):
        signature = inspect.signature(MotionStudy.export_frames)
        assert list(signature.parameters) == ['self', 'dir', 'fps']
        import kenforma.assembly as pkg
        assert pkg.MotionKey is MotionKey
        assert pkg.MotionStudy is MotionStudy


class TestMutationSensitivityPathBeforeFpsValidation:
    """Moving Path(dir) ahead of fps validation is detected."""

    def test_path_ahead_of_fps_validation_trips_the_path_bomb(
            self, tmp_path, conversion_bombs, monkeypatch):
        _assembly, study = _open_study('path_ahead')
        dest = _nested_dest(tmp_path)
        original = MotionStudy.export_frames

        def mutated(self, dir, fps):
            motion_mod.Path(dir)
            return original(self, dir, fps)

        monkeypatch.setattr(MotionStudy, 'export_frames', mutated)
        with pytest.raises(AssertionError) as caught:
            study.export_frames(dest, fps=HUGE_INT)
        assert str(caught.value) == (
            'Path must not be constructed before fps conversion'
        )
        assert type(caught.value) is AssertionError
        assert conversion_bombs['path'] == [((dest,), {})]
        assert conversion_bombs['mkdir'] == []
        assert conversion_bombs['sample'] == []
        assert conversion_bombs['writer'] == []
        assert conversion_bombs['writes'] == []
        _assert_dest_untouched(dest)

        monkeypatch.undo()
        dest_after = _nested_dest(tmp_path)
        with pytest.raises(OverflowError) as restored:
            study.export_frames(dest_after, fps=HUGE_INT)
        assert type(restored.value) is OverflowError
        _assert_dest_untouched(dest_after)

    def test_clean_export_still_overflows_without_path_construction(
            self, tmp_path, conversion_bombs):
        _assembly, study = _open_study('path_ahead_clean')
        dest = _nested_dest(tmp_path)
        with pytest.raises(OverflowError):
            study.export_frames(dest, fps=HUGE_INT)
        assert conversion_bombs['path'] == []
        _assert_dest_untouched(dest)


class TestMutationSensitivityConstructorFiniteCheck:
    """Removing the constructor finite check is detected; then restored."""

    def test_nan_and_posinf_construct_when_the_finite_check_is_gone(
            self, monkeypatch):
        monkeypatch.setattr(
            motion_mod, '_as_seconds', _as_seconds_without_finite_check,
        )
        nan_study = MotionStudy('open', float('nan'), ())
        inf_study = MotionStudy('open', float('inf'), ())
        assert math.isnan(nan_study._duration_s)
        assert math.isinf(inf_study._duration_s) and inf_study._duration_s > 0
        qty_nan = MotionStudy('open', float('nan') * second, ())
        assert math.isnan(qty_nan._duration_s)

        monkeypatch.undo()
        with pytest.raises(ValueError) as nan_caught:
            MotionStudy('open', float('nan'), ())
        with pytest.raises(ValueError) as inf_caught:
            MotionStudy('open', float('inf'), ())
        with pytest.raises(ValueError) as qty_caught:
            MotionStudy('open', float('nan') * second, ())
        assert str(nan_caught.value) == (
            'Motion study t is outside [0, duration].'
        )
        assert str(inf_caught.value) == (
            'Motion study t is outside [0, duration].'
        )
        assert str(qty_caught.value) == (
            'Motion study t is outside [0, duration].'
        )

    def test_clean_constructor_still_refuses_nonfinite_duration(self):
        for duration in NONFINITE_SECONDS:
            with pytest.raises(ValueError) as caught:
                MotionStudy('open', duration, ())
            assert str(caught.value) == (
                'Motion study t is outside [0, duration].'
            )
            with pytest.raises(ValueError) as qty:
                MotionStudy('open', duration * second, ())
            assert str(qty.value) == (
                'Motion study t is outside [0, duration].'
            )
        with pytest.raises(OverflowError):
            MotionStudy('open', HUGE_INT, ())
        with pytest.raises(OverflowError):
            MotionStudy('open', HUGE_INT * second, ())
