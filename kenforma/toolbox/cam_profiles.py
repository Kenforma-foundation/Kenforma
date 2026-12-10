"""Cam-Follower Profile Synthesis & S-V-A-J Kinematics Engine.

Pure-Python + NumPy (zero OCC/Qt imports) analytical cam synthesis for radial
translating roller followers:

- :class:`CamSegment`: ``dwell``, ``harmonic``, ``cycloidal``, and ``poly345``
  motion laws with strict 360-degree closure and boundary-lift continuity checks.
- :class:`CamProfileResult`: S-V-A-J kinematic arrays (lift, velocity,
  acceleration, jerk), 2D pitch curve ``(x, y)`` coordinates, maximum pressure
  angle, minimum pitch-curve radius of curvature, undercut check, and
  JSON-safe ``.to_dict()``.
- :func:`synthesize_cam_profile`: exact analytical synthesis with strict Pint
  length validation (``mm``, ``inch``).
"""

from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Any, Sequence

import numpy as np
from pint import Quantity

__all__ = [
    'VALID_MOTION_TYPES',
    'CamSegment',
    'CamProfileResult',
    'synthesize_cam_profile',
]

VALID_MOTION_TYPES = ('dwell', 'harmonic', 'cycloidal', 'poly345')


def _require_len_mm(val: Any, name: str, *, allow_zero: bool = False) -> float:
    if not isinstance(val, Quantity):
        raise TypeError(
            f'{name} must be a length Quantity (e.g. 40.0 * mm), got {type(val).__name__}.'
        )
    if not val.check('[length]'):
        raise TypeError(
            f'{name} must have [length] dimensionality, got {val.dimensionality}.'
        )
    mag = float(val.to('mm').magnitude)
    if not math.isfinite(mag):
        raise ValueError(f'{name} must be finite, got {mag!r}.')
    if allow_zero:
        if mag < 0.0:
            raise ValueError(f'{name} must be >= 0 mm, got {mag!r}.')
    else:
        if mag <= 0.0:
            raise ValueError(f'{name} must be > 0 mm, got {mag!r}.')
    return mag


def _require_finite(val: Any, name: str) -> float:
    if isinstance(val, bool) or not isinstance(val, (int, float)):
        raise TypeError(f'{name} must be a number, got {type(val).__name__}.')
    out = float(val)
    if not math.isfinite(out):
        raise ValueError(f'{name} must be finite, got {val!r}.')
    return out


@dataclass(frozen=True)
class CamSegment:
    """One angular segment of a 360-degree cam follower motion program."""

    motion_type: str
    angle_span_deg: float
    start_lift_mm: float
    end_lift_mm: float

    def __post_init__(self) -> None:
        if self.motion_type not in VALID_MOTION_TYPES:
            raise ValueError(
                f'motion_type must be one of {VALID_MOTION_TYPES}, got {self.motion_type!r}.'
            )
        span = _require_finite(self.angle_span_deg, 'angle_span_deg')
        if span <= 0.0:
            raise ValueError(f'angle_span_deg must be > 0, got {span!r}.')
        s0 = _require_finite(self.start_lift_mm, 'start_lift_mm')
        s1 = _require_finite(self.end_lift_mm, 'end_lift_mm')
        if s0 < 0.0 or s1 < 0.0:
            raise ValueError('start_lift_mm and end_lift_mm must be >= 0.')
        if self.motion_type == 'dwell' and abs(s1 - s0) > 1e-9:
            raise ValueError(
                f'dwell segment requires start_lift_mm == end_lift_mm, got {s0} vs {s1}.'
            )

    def to_dict(self) -> dict[str, Any]:
        return {
            'motion_type': self.motion_type,
            'angle_span_deg': round(self.angle_span_deg, 6),
            'start_lift_mm': round(self.start_lift_mm, 6),
            'end_lift_mm': round(self.end_lift_mm, 6),
        }


@dataclass(frozen=True)
class CamProfileResult:
    """Synthesized cam S-V-A-J kinematics, pitch curve, and manufacturability audit."""

    theta_deg: tuple[float, ...]
    lift_mm: tuple[float, ...]
    velocity_mm_per_rad: tuple[float, ...]
    accel_mm_per_rad2: tuple[float, ...]
    jerk_mm_per_rad3: tuple[float, ...]
    pitch_curve_xy_mm: tuple[tuple[float, float], ...]
    max_pressure_angle_deg: float
    min_radius_of_curvature_mm: float
    pressure_angle_ok: bool
    undercut_free: bool

    def to_dict(self) -> dict[str, Any]:
        return {
            'n_samples': len(self.theta_deg),
            'max_lift_mm': round(max(self.lift_mm), 6) if self.lift_mm else 0.0,
            'max_pressure_angle_deg': round(self.max_pressure_angle_deg, 4),
            'min_radius_of_curvature_mm': round(self.min_radius_of_curvature_mm, 4),
            'pressure_angle_ok': self.pressure_angle_ok,
            'undercut_free': self.undercut_free,
            'theta_deg': [round(v, 4) for v in self.theta_deg],
            'lift_mm': [round(v, 6) for v in self.lift_mm],
            'velocity_mm_per_rad': [round(v, 6) for v in self.velocity_mm_per_rad],
            'accel_mm_per_rad2': [round(v, 6) for v in self.accel_mm_per_rad2],
            'jerk_mm_per_rad3': [round(v, 6) for v in self.jerk_mm_per_rad3],
            'pitch_curve_xy_mm': [
                [round(x, 4), round(y, 4)] for x, y in self.pitch_curve_xy_mm
            ],
        }


def _eval_segment_svaj(
    seg: CamSegment,
    u: float,
) -> tuple[float, float, float, float]:
    """Exact analytical (s, v, a, j) for normalized phase ``u in [0, 1]``."""
    s0 = seg.start_lift_mm
    h = seg.end_lift_mm - s0
    beta = math.radians(seg.angle_span_deg)
    mt = seg.motion_type

    if mt == 'dwell' or abs(h) <= 1e-15:
        return (s0, 0.0, 0.0, 0.0)

    if mt == 'harmonic':
        pu = math.pi * u
        s = s0 + 0.5 * h * (1.0 - math.cos(pu))
        v = (math.pi * h / (2.0 * beta)) * math.sin(pu)
        a = ((math.pi ** 2) * h / (2.0 * (beta ** 2))) * math.cos(pu)
        j = -((math.pi ** 3) * h / (2.0 * (beta ** 3))) * math.sin(pu)
        return (s, v, a, j)

    if mt == 'cycloidal':
        tpu = 2.0 * math.pi * u
        s = s0 + h * (u - math.sin(tpu) / (2.0 * math.pi))
        v = (h / beta) * (1.0 - math.cos(tpu))
        a = (2.0 * math.pi * h / (beta ** 2)) * math.sin(tpu)
        j = (4.0 * (math.pi ** 2) * h / (beta ** 3)) * math.cos(tpu)
        return (s, v, a, j)

    # poly345: s(u) = h * (10u^3 - 15u^4 + 6u^5)
    u2 = u * u
    u3 = u2 * u
    u4 = u3 * u
    u5 = u4 * u
    s = s0 + h * (10.0 * u3 - 15.0 * u4 + 6.0 * u5)
    v = (h / beta) * (30.0 * u2 - 60.0 * u3 + 30.0 * u4)
    a = (h / (beta ** 2)) * (60.0 * u - 180.0 * u2 + 120.0 * u3)
    j = (h / (beta ** 3)) * (60.0 - 360.0 * u + 360.0 * u2)
    return (s, v, a, j)


def synthesize_cam_profile(
    base_radius: Any,
    roller_radius: Any,
    segments: Sequence[CamSegment],
    max_allowable_pressure_angle_deg: float = 30.0,
    n_samples: int = 360,
) -> CamProfileResult:
    """Synthesize a 360-degree radial roller-follower cam profile and audit kinematics."""
    r_base = _require_len_mm(base_radius, 'base_radius', allow_zero=False)
    r_roller = _require_len_mm(roller_radius, 'roller_radius', allow_zero=True)
    max_phi_allow = _require_finite(
        max_allowable_pressure_angle_deg, 'max_allowable_pressure_angle_deg'
    )
    if not (0.0 < max_phi_allow < 90.0):
        raise ValueError('max_allowable_pressure_angle_deg must lie in (0, 90).')
    if isinstance(n_samples, bool) or not isinstance(n_samples, int) or n_samples < 12:
        raise ValueError(f'n_samples must be an integer >= 12, got {n_samples!r}.')
    if not segments:
        raise ValueError('segments must contain at least one CamSegment.')

    seg_list = list(segments)
    for seg in seg_list:
        if not isinstance(seg, CamSegment):
            raise TypeError(f'segments entries must be CamSegment, got {type(seg).__name__}.')

    total_span = sum(seg.angle_span_deg for seg in seg_list)
    if abs(total_span - 360.0) > 1e-6:
        raise ValueError(f'CamSegment angle spans must sum to 360.0 deg, got {total_span:.6f}.')

    n_seg = len(seg_list)
    for idx in range(n_seg):
        nxt = seg_list[(idx + 1) % n_seg]
        if abs(seg_list[idx].end_lift_mm - nxt.start_lift_mm) > 1e-6:
            raise ValueError(
                f'Discontinuous lift between segment {idx} (end={seg_list[idx].end_lift_mm} mm) '
                f'and segment {(idx + 1) % n_seg} (start={nxt.start_lift_mm} mm).'
            )

    # Precompute cumulative segment start angles
    starts: list[float] = []
    acc_deg = 0.0
    for seg in seg_list:
        starts.append(acc_deg)
        acc_deg += seg.angle_span_deg

    r_prime = r_base + r_roller
    thetas_deg = np.linspace(0.0, 360.0, n_samples, endpoint=False, dtype=np.float64)

    lift_out: list[float] = []
    vel_out: list[float] = []
    acc_out: list[float] = []
    jerk_out: list[float] = []
    pitch_xy: list[tuple[float, float]] = []

    max_phi = 0.0
    min_rho = math.inf
    undercut_free = True

    for th_deg in thetas_deg:
        th_f = float(th_deg)
        # Locate owning segment
        seg_idx = n_seg - 1
        for k in range(n_seg):
            if th_f < starts[k] + seg_list[k].angle_span_deg - 1e-12:
                seg_idx = k
                break
        seg = seg_list[seg_idx]
        u = max(0.0, min(1.0, (th_f - starts[seg_idx]) / seg.angle_span_deg))
        s, v, a, j = _eval_segment_svaj(seg, u)

        r = r_prime + s
        th_rad = math.radians(th_f)
        pitch_xy.append((r * math.cos(th_rad), r * math.sin(th_rad)))

        phi_deg = math.degrees(math.atan2(abs(v), r))
        if phi_deg > max_phi:
            max_phi = phi_deg

        # Polar pitch-curve radius of curvature: rho = (r^2 + r'^2)^(3/2) / (r^2 + 2r'^2 - r*r'')
        num = (r * r + v * v) ** 1.5
        denom = r * r + 2.0 * v * v - r * a
        if denom <= 1e-12:
            undercut_free = False
            rho = -math.inf if denom < 0.0 else 0.0
        else:
            rho = num / denom
            if rho <= r_roller:
                undercut_free = False
        if rho < min_rho:
            min_rho = rho

        lift_out.append(s)
        vel_out.append(v)
        acc_out.append(a)
        jerk_out.append(j)

    if not math.isfinite(min_rho):
        min_rho = 0.0

    return CamProfileResult(
        theta_deg=tuple(float(v) for v in thetas_deg),
        lift_mm=tuple(lift_out),
        velocity_mm_per_rad=tuple(vel_out),
        accel_mm_per_rad2=tuple(acc_out),
        jerk_mm_per_rad3=tuple(jerk_out),
        pitch_curve_xy_mm=tuple(pitch_xy),
        max_pressure_angle_deg=max_phi,
        min_radius_of_curvature_mm=min_rho,
        pressure_angle_ok=max_phi <= max_phi_allow,
        undercut_free=undercut_free,
    )
