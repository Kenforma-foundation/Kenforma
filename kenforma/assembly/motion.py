"""
kenforma.assembly.motion
========================
Runtime motion studies: keyframed driving mate values and explode
fractions.

A study is authored in the ``.kenforma`` script the same way an
explode view is — it is not written to :meth:`Assembly.to_dict`.
``sample(t)`` edits distance / angle mates through the live-value
path, solves, optionally tweens an explode view, then restores the
authored mate values and explode state. ``export_frames`` writes one
pose JSON per frame; PNGs only if an offscreen GL writer already
exists (this module does not add GL code).
"""

from __future__ import annotations

import json
import math
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

import numpy as np
import pint


KEY_BOTH_OR_NEITHER = (
    'A motion key must set exactly one of mate or explode.'
)
KEYS_NOT_SORTED = 'Motion study keys are not sorted by t.'
T_OUTSIDE_DURATION = 'Motion study t is outside [0, duration].'
UNBOUND_STUDY = 'Motion study is not bound to an assembly.'
BAD_FPS = 'Motion study fps must be a positive finite number.'
_FRAME_COUNT_OVERFLOW = (
    'Motion study duration * fps overflowed the frame count.'
)
EMPTY_TRACK = 'Motion study track has no keys.'
SOLVE_DID_NOT_CONVERGE = 'Motion study solve did not converge.'
DUPLICATE_T = 'Motion study keys must not share t on the same track.'
EXPLODE_FRACTION_RANGE = 'Motion study explode fraction must be in [0, 1].'


def unknown_mate_sentence(name: str) -> str:
    return f'Motion study names unknown mate {name!r}.'


def unknown_explode_sentence(name: str) -> str:
    return f'Motion study names unknown explode view {name!r}.'


def non_driving_mate_sentence(name: str) -> str:
    return (
        f'Motion study mate {name!r} is not a driving distance or '
        f'angle mate.'
    )


def _as_seconds(value, *, arg: str = 't') -> float:
    """Duration or key time as seconds.

    A time Quantity is converted. A finite bare number is seconds, so
    ``sample(1.0)`` matches a ``duration`` of ``2 * second`` or ``2.0``.
    """
    if isinstance(value, pint.Quantity):
        from kenforma.units import second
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
    if not math.isfinite(seconds):
        raise ValueError(T_OUTSIDE_DURATION)
    return seconds


def _interpolate_hold(knots: Sequence[tuple[float, float]], t: float) -> float:
    """Linear interpolation; hold the end values outside the key range."""
    if not knots:
        raise ValueError(EMPTY_TRACK)
    if t <= knots[0][0]:
        return float(knots[0][1])
    if t >= knots[-1][0]:
        return float(knots[-1][1])
    for (t0, v0), (t1, v1) in zip(knots, knots[1:]):
        if t0 <= t <= t1:
            if t1 == t0:
                return float(v1)
            u = (t - t0) / (t1 - t0)
            return float(v0) + u * (float(v1) - float(v0))
    return float(knots[-1][1])


def _is_driving_mate(mate) -> bool:
    from kenforma.assembly import MateType
    kind = getattr(mate, 'kind', None)
    return kind in (MateType.OFFSET, MateType.ANGLE)


def _mate_by_name(assembly, name: str):
    for mate in getattr(assembly, 'mates', ()) or ():
        if getattr(mate, 'name', None) == name:
            return mate
    raise ValueError(unknown_mate_sentence(name))


def _explode_view_by_name(assembly, name: str):
    views = getattr(assembly, '_explode_views', None) or {}
    view = views.get(name)
    if view is None:
        raise ValueError(unknown_explode_sentence(name))
    return view


def _si_mate_value(assembly, mate, value):
    from kenforma.assembly import MateType
    if mate.kind == MateType.ANGLE:
        return assembly._to_si_angle(
            value, _method='MotionKey', _arg_name='value')
    return assembly._to_si_length(
        value, _method='MotionKey', _arg_name='value')


def _offscreen_png_writer():
    """Existing offscreen GL PNG writer, or None. Does not add GL code."""
    try:
        from kenforma.ui.gl.offscreen import write_frame_png
    except ImportError:
        return None
    if not callable(write_frame_png):
        return None
    return write_frame_png


def _validated_export_fps(fps) -> float:
    """Positive finite frame rate, or ``BAD_FPS``.

    ``float(fps)`` conversion errors propagate unchanged so a
    TypeError or Python's conversion ValueError is not rewritten as
    ``BAD_FPS``.
    """
    rate = float(fps)
    if not math.isfinite(rate) or rate <= 0.0:
        raise ValueError(BAD_FPS)
    return rate


def _validated_export_frame_count(duration_s: float, rate: float) -> int:
    """``duration * fps + 1``, refused when the product is not finite."""
    product = duration_s * rate
    if not math.isfinite(product):
        raise ValueError(_FRAME_COUNT_OVERFLOW)
    try:
        n_frames = int(product) + 1
    except (OverflowError, ValueError) as exc:
        raise ValueError(_FRAME_COUNT_OVERFLOW) from exc
    if n_frames < 1:
        n_frames = 1
    return n_frames


def _copy_explode_tween(tween):
    """Copy a display tween pair so later writes cannot alias it.

    A corrupt pair is snapshotted as ``None``, matching paint's
    ``_paint_tween`` drop. This must not raise: ``sample()`` may
    snapshot before the protected region, and a bad value must not
    refuse the call.
    """
    if tween is None:
        return None
    try:
        name, fraction = tween
    except (TypeError, ValueError):
        return None
    if not isinstance(name, str) or not name:
        return None
    try:
        fraction = float(fraction)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(fraction) or fraction < 0.0 or fraction > 1.0:
        return None
    return (name, fraction)


def _restore_explode_display(assembly, saved_active, saved_tween) -> None:
    """Put back the pre-call explode overlay, including a fractional tween.

    ``apply_explode`` / ``clear_explode`` restore a committed view.
    ``_clear_explode_tween`` drops a sample overlay when the active
    name did not change. ``_apply_explode_fraction`` rewrites a
    pre-existing ``(name, t)`` without committing. Clocks only move
    forward through those hooks.

    Re-applying the tween is best-effort: a missing or newly-invalid
    view (``ExplodeError`` / ``ValueError`` from
    ``_apply_explode_fraction``) is dropped quietly, the way paint
    skips a gone view. Other errors from the re-apply propagate.
    Restoring the committed active view is uncaught, as on the
    pre-PR path. The clock bump sits in ``finally`` so it always
    runs.

    Explode helpers are imported here so tests can monkeypatch
    ``kenforma.assembly.explode`` before restore runs. Hoisting these
    imports to module scope would make ``apply_then_fail`` bind the
    unpatched functions and go vacuous.
    """
    from kenforma.assembly.explode import (
        ExplodeError,
        _apply_explode_fraction,
        _bump_explode_clock,
        _clear_explode_tween,
        apply_explode,
        clear_explode,
    )

    try:
        current_active = getattr(assembly, '_active_explode', None)
        if current_active != saved_active:
            if saved_active:
                apply_explode(assembly, saved_active)
            else:
                clear_explode(assembly)
        else:
            _clear_explode_tween(assembly)
        if saved_tween is not None:
            try:
                name, fraction = saved_tween
                _apply_explode_fraction(assembly, name, float(fraction))
            except (ExplodeError, ValueError):
                _clear_explode_tween(assembly)
    finally:
        _bump_explode_clock(assembly)


@dataclass(frozen=True)
class MotionKey:
    """One keyframe on a single mate or explode-view track.

    Set exactly one of ``mate`` (a mate name) or ``explode`` (an
    explode view name). ``value`` is a Quantity for a mate, or a
    fraction 0..1 for an explode.
    """

    t: object
    mate: Optional[str] = None
    explode: Optional[str] = None
    value: object = None

    def __post_init__(self):
        has_mate = self.mate is not None
        has_explode = self.explode is not None
        if has_mate == has_explode:
            raise ValueError(KEY_BOTH_OR_NEITHER)


class MotionStudy:
    """Named, keyframed motion of driving mates and explode fractions."""

    def __init__(self, name, duration, keys, *, _assembly=None):
        self.name = name
        self.duration = duration
        self.keys = tuple(keys)
        self._assembly = _assembly
        self._duration_s = _as_seconds(duration, arg='duration')
        if self._duration_s < 0.0:
            raise ValueError(T_OUTSIDE_DURATION)
        self._warm_poses: Optional[dict] = None
        self._mate_tracks: dict[str, list[tuple[float, float]]] = {}
        self._explode_tracks: dict[str, list[tuple[float, float]]] = {}
        self._validate_keys()
        if _assembly is not None:
            self._bind(_assembly)

    def _validate_keys(self) -> None:
        times = []
        last_t: dict[tuple[str, str], float] = {}
        for key in self.keys:
            if not isinstance(key, MotionKey):
                raise TypeError(
                    'MotionStudy(keys=...) requires MotionKey items, got '
                    f'{type(key).__name__}.'
                )
            t_s = _as_seconds(key.t, arg='t')
            if t_s < 0.0 or t_s > self._duration_s:
                raise ValueError(T_OUTSIDE_DURATION)
            if times and t_s < times[-1]:
                raise ValueError(KEYS_NOT_SORTED)
            times.append(t_s)
            track = (
                ('mate', key.mate) if key.mate is not None
                else ('explode', key.explode)
            )
            prev = last_t.get(track)
            if prev is not None and prev == t_s:
                raise ValueError(DUPLICATE_T)
            last_t[track] = t_s

    def _bind(self, assembly) -> None:
        mate_tracks: dict[str, list[tuple[float, float]]] = {}
        explode_tracks: dict[str, list[tuple[float, float]]] = {}
        for key in self.keys:
            t_s = _as_seconds(key.t, arg='t')
            if key.mate is not None:
                mate = _mate_by_name(assembly, key.mate)
                if not _is_driving_mate(mate):
                    raise ValueError(non_driving_mate_sentence(key.mate))
                si = _si_mate_value(assembly, mate, key.value)
                mate_tracks.setdefault(key.mate, []).append((t_s, si))
            else:
                _explode_view_by_name(assembly, key.explode)
                frac = float(key.value)
                if not math.isfinite(frac) or frac < 0.0 or frac > 1.0:
                    raise ValueError(EXPLODE_FRACTION_RANGE)
                explode_tracks.setdefault(key.explode, []).append(
                    (t_s, frac))
        self._mate_tracks = mate_tracks
        self._explode_tracks = explode_tracks
        self._assembly = assembly

    def _solve_or_refuse(self, assembly) -> None:
        result = assembly.solve()
        if not result.converged:
            raise ValueError(SOLVE_DID_NOT_CONVERGE)

    def sample(self, t) -> dict[str, np.ndarray]:
        """Solve poses at time ``t`` and restore authored mate values.

        Driving distance and angle mates are written through the live
        ``offset_si`` / ``angle_rad`` path, then :meth:`Assembly.solve`
        runs warm-started from the previous sample. An explode track
        uses ``_apply_explode_fraction``. Mate values, instance
        transforms, and explode state are restored afterwards.
        """
        assembly = self._assembly
        if assembly is None:
            raise ValueError(UNBOUND_STUDY)
        t_s = _as_seconds(t, arg='t')
        if t_s < 0.0 or t_s > self._duration_s:
            raise ValueError(T_OUTSIDE_DURATION)

        from kenforma.assembly import MateType
        from kenforma.assembly.explode import (
            _apply_explode_fraction,
            compute_explode_offsets,
            instance_display_transform,
        )

        mate_snap = [
            (mate, mate.offset_si, mate.angle_rad)
            for mate in assembly.mates
        ]
        xform_snap = [
            (inst, np.array(inst.transform, dtype=np.float64, copy=True))
            for inst in assembly.instances
        ]
        saved_active = getattr(assembly, '_active_explode', None)
        saved_tween = None
        applying = bool(getattr(assembly, '_applying_configuration', False))

        try:
            # Snapshot inside the protected region so a corrupt tween
            # cannot refuse sample() before finally runs. The copier
            # itself also returns None on a bad pair.
            saved_tween = _copy_explode_tween(
                getattr(assembly, '_explode_tween', None))
            if self._warm_poses is not None:
                for inst in assembly.instances:
                    pose = self._warm_poses.get(inst.name)
                    if pose is not None:
                        inst.transform = np.array(
                            pose, dtype=np.float64, copy=True)

            assembly._applying_configuration = True
            for name, knots in self._mate_tracks.items():
                mate = _mate_by_name(assembly, name)
                if not _is_driving_mate(mate):
                    raise ValueError(non_driving_mate_sentence(name))
                si = _interpolate_hold(knots, t_s)
                if mate.kind == MateType.ANGLE:
                    mate.angle_rad = si
                else:
                    mate.offset_si = si
            assembly._applying_configuration = applying

            if self._mate_tracks or self._warm_poses is None:
                self._solve_or_refuse(assembly)

            for name, knots in self._explode_tracks.items():
                _explode_view_by_name(assembly, name)
                frac = _interpolate_hold(knots, t_s)
                if not math.isfinite(frac) or frac < 0.0 or frac > 1.0:
                    raise ValueError(EXPLODE_FRACTION_RANGE)
                # Refuse a bad step before writing, same as apply.
                view = (getattr(assembly, '_explode_views', None) or {})[name]
                compute_explode_offsets(assembly, view)
                _apply_explode_fraction(assembly, name, float(frac))

            poses = {
                inst.name: np.array(
                    instance_display_transform(inst),
                    dtype=np.float64, copy=True,
                )
                for inst in assembly.instances
            }
            self._warm_poses = {
                inst.name: np.array(
                    inst.transform, dtype=np.float64, copy=True)
                for inst in assembly.instances
            }
            return poses
        finally:
            assembly._applying_configuration = True
            for mate, offset_si, angle_rad in mate_snap:
                mate.offset_si = offset_si
                mate.angle_rad = angle_rad
            assembly._applying_configuration = applying
            for inst, transform in xform_snap:
                inst.transform = transform
            _restore_explode_display(assembly, saved_active, saved_tween)

    def export_frames(self, dir, fps):
        """Write one pose JSON per frame; PNG only if a GL path exists.

        Frame count is ``duration * fps + 1``.
        """
        rate = _validated_export_fps(fps)
        n_frames = _validated_export_frame_count(self._duration_s, rate)
        out_dir = Path(dir)
        out_dir.mkdir(parents=True, exist_ok=True)
        writer = _offscreen_png_writer()
        written = []
        for index in range(n_frames):
            t_s = index / rate
            poses = self.sample(t_s)
            payload = {
                't': t_s,
                'poses': {
                    name: np.asarray(matrix, dtype=np.float64).tolist()
                    for name, matrix in poses.items()
                },
            }
            path = out_dir / f'frame_{index:04d}.json'
            path.write_text(json.dumps(payload), encoding='utf-8')
            written.append(path)
            if writer is not None:
                writer(self._assembly, out_dir / f'frame_{index:04d}.png', poses)
        return written


def motion_study(assembly, name, duration, keys) -> MotionStudy:
    """Record a runtime-only study on ``assembly``."""
    study = MotionStudy(name, duration, keys, _assembly=assembly)
    studies = getattr(assembly, '_motion_studies', None)
    if studies is None:
        assembly._motion_studies = {}
        studies = assembly._motion_studies
    studies[name] = study
    return study
