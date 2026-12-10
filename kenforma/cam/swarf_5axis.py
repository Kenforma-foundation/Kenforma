"""CAM v8: 5-Axis Swarf / Flank Milling, Tool-Axis Smoothing & RTCP G-Code.

Pure Python + NumPy (zero OCC, PyQt6, or OpenGL imports at module load time):
- Ruled-surface flank toolpath generation between 3D lower and upper guide
  curves, offsetting the tool tip by tool radius ``R`` along the outward flank
  normal (``side='left'|'right'``).
- Singularity-safe geodesic SLERP orientation smoothing on ``S^2`` preserving
  endpoint axes and unit norm while reducing angular jerk.
- Ruled-surface twist gouge/undercut check and flute-length engagement audit.
- Continuous rotary inverse kinematics for ``trunnion_AC`` (``A/C``) and
  ``head_BC`` (``B/C``) with ``C``-axis unwrapping and rotary angular-velocity
  limit checks.
- ISO ``G43.4`` RTCP (Rotated Tool Center Point) 5-axis G-code emitter.
"""

from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Any, Sequence

import numpy as np

from kenforma.units import mm

_VALID_KINEMATICS = ('trunnion_AC', 'head_BC')
_VALID_SIDES = ('left', 'right')


def _require_length_mm(value: Any, name: str) -> float:
    if isinstance(value, (bool, int, float)) or not hasattr(value, 'to'):
        raise TypeError(
            f'{name} must be a Pint length Quantity (e.g. 10.0 * mm), '
            f'got {type(value).__name__}.'
        )
    try:
        val_mm = float(value.to(mm).magnitude)
    except Exception as exc:
        raise TypeError(f'{name} must have length dimensionality, got {value!r}.') from exc
    if not math.isfinite(val_mm) or val_mm <= 0.0:
        raise ValueError(f'{name} must be positive and finite, got {val_mm!r} mm.')
    return val_mm


def _require_positive_float(value: Any, name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise TypeError(f'{name} must be a positive number, got {type(value).__name__}.')
    val = float(value)
    if not math.isfinite(val) or val <= 0.0:
        raise ValueError(f'{name} must be positive and finite, got {val!r}.')
    return val


def _as_curve_array(points: Sequence[Sequence[float]], name: str) -> np.ndarray:
    arr = np.asarray(points, dtype=float)
    if arr.ndim != 2 or arr.shape[1] != 3 or arr.shape[0] < 2:
        raise ValueError(f'{name} must be an (N, 3) array with N >= 2 points.')
    if not np.all(np.isfinite(arr)):
        raise ValueError(f'{name} contains non-finite coordinates.')
    return arr


def _slerp(u: np.ndarray, v: np.ndarray, t: float) -> np.ndarray:
    """Singularity-safe spherical linear interpolation on S^2."""
    dot = float(np.clip(np.dot(u, v), -1.0, 1.0))
    if dot > 0.999999:
        out = (1.0 - t) * u + t * v
        return out / float(np.linalg.norm(out))
    if dot < -0.999999:
        # Antipodal fallback: pick an orthogonal pivot
        ref = np.array([1.0, 0.0, 0.0]) if abs(u[0]) < 0.9 else np.array([0.0, 1.0, 0.0])
        ortho = np.cross(u, ref)
        ortho = ortho / float(np.linalg.norm(ortho))
        return math.cos(math.pi * t) * u + math.sin(math.pi * t) * ortho
    theta = math.acos(dot)
    sin_t = math.sin(theta)
    w1 = math.sin((1.0 - t) * theta) / sin_t
    w2 = math.sin(t * theta) / sin_t
    out = w1 * u + w2 * v
    return out / float(np.linalg.norm(out))


def smooth_tool_axes_slerp(
    axes: np.ndarray,
    passes: int = 2,
    weight: float = 0.5,
) -> np.ndarray:
    """Smooth interior unit tool-axis vectors via geodesic SLERP passes.

    Endpoints ``axes[0]`` and ``axes[-1]`` are held fixed. Every returned
    vector is guaranteed to have unit Euclidean norm.
    """
    if passes < 0:
        raise ValueError(f'passes must be >= 0, got {passes}.')
    if not math.isfinite(weight) or not (0.0 <= weight <= 1.0):
        raise ValueError(f'weight must be in [0, 1], got {weight}.')
    cur = axes.copy()
    n = len(cur)
    if n < 3 or passes == 0 or weight == 0.0:
        return cur
    for _ in range(passes):
        nxt = cur.copy()
        for i in range(1, n - 1):
            mid = _slerp(cur[i - 1], cur[i + 1], 0.5)
            nxt[i] = _slerp(cur[i], mid, weight)
        cur = nxt
    return cur


def _axis_to_rotary_deg(
    axis: np.ndarray,
    kinematics: str,
    prev_c_deg: float | None,
) -> tuple[float, float]:
    """Map unit tool-axis vector to continuous rotary angles (primary, C)."""
    ax, ay, az = float(axis[0]), float(axis[1]), float(axis[2])
    az_clamped = max(-1.0, min(1.0, az))
    tilt_deg = math.degrees(math.acos(az_clamped))
    if math.hypot(ax, ay) < 1e-9:
        c_raw = 0.0 if prev_c_deg is None else prev_c_deg
    else:
        if kinematics == 'trunnion_AC':
            # A tilts about X, C rotates about Z: u = (sinA*sinC, -sinA*cosC, cosA)
            c_raw = math.degrees(math.atan2(ax, -ay))
        else:
            # head_BC: B tilts about Y, C rotates about Z: u = (sinB*cosC, sinB*sinC, cosB)
            c_raw = math.degrees(math.atan2(ay, ax))

    if prev_c_deg is None:
        c_deg = c_raw
    else:
        delta = (c_raw - prev_c_deg + 180.0) % 360.0 - 180.0
        c_deg = prev_c_deg + delta
    return tilt_deg, c_deg


@dataclass(frozen=True)
class SwarfToolpathPoint:
    """One 5-axis swarf/flank milling station."""

    tip_mm: tuple[float, float, float]
    axis: tuple[float, float, float]
    primary_deg: float
    c_deg: float
    ruling_length_mm: float
    twist_gouge_mm: float


@dataclass(frozen=True)
class Swarf5AxisResult:
    """Complete 5-axis swarf/flank milling plan, diagnostics, and RTCP G-code."""

    kinematics: str
    side: str
    tool_diameter_mm: float
    flute_length_mm: float
    points: tuple[SwarfToolpathPoint, ...]
    raw_max_angular_step_deg: float
    smoothed_max_angular_step_deg: float
    max_ruling_length_mm: float
    max_twist_gouge_mm: float
    gouge_free: bool
    flute_coverage_ok: bool
    max_rotary_rate_deg_per_sec: float
    rotary_limit_ok: bool
    total_path_length_mm: float
    estimated_cycle_time_sec: float
    warnings: tuple[str, ...]
    gcode: str

    def to_dict(self) -> dict[str, Any]:
        return {
            'kinematics': self.kinematics,
            'side': self.side,
            'tool_diameter_mm': self.tool_diameter_mm,
            'flute_length_mm': self.flute_length_mm,
            'n_points': len(self.points),
            'raw_max_angular_step_deg': self.raw_max_angular_step_deg,
            'smoothed_max_angular_step_deg': self.smoothed_max_angular_step_deg,
            'max_ruling_length_mm': self.max_ruling_length_mm,
            'max_twist_gouge_mm': self.max_twist_gouge_mm,
            'gouge_free': self.gouge_free,
            'flute_coverage_ok': self.flute_coverage_ok,
            'max_rotary_rate_deg_per_sec': self.max_rotary_rate_deg_per_sec,
            'rotary_limit_ok': self.rotary_limit_ok,
            'total_path_length_mm': self.total_path_length_mm,
            'estimated_cycle_time_sec': self.estimated_cycle_time_sec,
            'warnings': list(self.warnings),
            'gcode': self.gcode,
        }


def _max_angular_step_deg(axes: np.ndarray) -> float:
    if len(axes) < 2:
        return 0.0
    dots = np.clip(np.sum(axes[:-1] * axes[1:], axis=1), -1.0, 1.0)
    return float(np.max(np.degrees(np.arccos(dots))))


def _emit_rtcp_gcode(
    points: Sequence[SwarfToolpathPoint],
    kinematics: str,
    spindle_rpm: float,
    feed_mm_min: float,
    safe_z_mm: float,
) -> str:
    rot_axis = 'A' if kinematics == 'trunnion_AC' else 'B'
    first = points[0]
    lines = [
        '%',
        'O5001 (5-AXIS SWARF FLANK MILLING - RTCP)',
        'G90 G21 G17 G40 G49 G80',
        f'S{int(round(spindle_rpm))} M03',
        f'G00 X{first.tip_mm[0]:.4f} Y{first.tip_mm[1]:.4f} '
        f'{rot_axis}{first.primary_deg:.3f} C{first.c_deg:.3f}',
        f'G43.4 H01 Z{safe_z_mm:.4f}',
        f'G01 Z{first.tip_mm[2]:.4f} F{feed_mm_min * 0.5:.1f}',
    ]
    for pt in points[1:]:
        lines.append(
            f'G01 X{pt.tip_mm[0]:.4f} Y{pt.tip_mm[1]:.4f} Z{pt.tip_mm[2]:.4f} '
            f'{rot_axis}{pt.primary_deg:.3f} C{pt.c_deg:.3f} F{feed_mm_min:.1f}'
        )
    last = points[-1]
    lines.extend([
        f'G00 Z{max(safe_z_mm, last.tip_mm[2] + 10.0):.4f}',
        'G49',
        'M05',
        'M30',
        '%',
    ])
    return '\n'.join(lines) + '\n'


def generate_5axis_swarf_toolpath(
    lower_curve_mm: Sequence[Sequence[float]],
    upper_curve_mm: Sequence[Sequence[float]],
    tool_diameter: Any,
    flute_length: Any,
    *,
    side: str = 'left',
    kinematics: str = 'trunnion_AC',
    smoothing_passes: int = 2,
    smoothing_weight: float = 0.5,
    feed_mm_min: float = 800.0,
    spindle_rpm: float = 10000.0,
    max_rotary_deg_per_sec: float = 180.0,
    gouge_tolerance_mm: float = 0.05,
) -> Swarf5AxisResult:
    """Generate a 5-axis swarf/flank milling toolpath for a ruled surface."""
    d_mm = _require_length_mm(tool_diameter, 'tool_diameter')
    flute_mm = _require_length_mm(flute_length, 'flute_length')
    radius_mm = 0.5 * d_mm

    side_s = str(side).strip().lower()
    if side_s not in _VALID_SIDES:
        raise ValueError(f'side must be one of {_VALID_SIDES}, got {side!r}.')
    kin = str(kinematics).strip()
    if kin not in _VALID_KINEMATICS:
        raise ValueError(f'kinematics must be one of {_VALID_KINEMATICS}, got {kinematics!r}.')

    feed = _require_positive_float(feed_mm_min, 'feed_mm_min')
    rpm = _require_positive_float(spindle_rpm, 'spindle_rpm')
    max_rot_vel = _require_positive_float(max_rotary_deg_per_sec, 'max_rotary_deg_per_sec')
    gouge_tol = _require_positive_float(gouge_tolerance_mm, 'gouge_tolerance_mm')

    lower = _as_curve_array(lower_curve_mm, 'lower_curve_mm')
    upper = _as_curve_array(upper_curve_mm, 'upper_curve_mm')
    if lower.shape != upper.shape:
        raise ValueError(
            f'lower_curve_mm {lower.shape} and upper_curve_mm {upper.shape} must have the same shape.'
        )

    n = len(lower)
    ruling_vecs = upper - lower
    ruling_lengths = np.linalg.norm(ruling_vecs, axis=1)
    if float(np.min(ruling_lengths)) < 1e-6:
        raise ValueError('Degenerate ruled surface: lower and upper guide points coincide.')
    raw_axes = ruling_vecs / ruling_lengths[:, None]

    raw_max_step = _max_angular_step_deg(raw_axes)
    smooth_axes = smooth_tool_axes_slerp(
        raw_axes, passes=smoothing_passes, weight=smoothing_weight
    )
    smooth_max_step = _max_angular_step_deg(smooth_axes)

    # Tangent along lower guide curve -> outward flank normal = normalize(axis x tangent)
    tangents = np.zeros_like(lower)
    tangents[0] = lower[1] - lower[0]
    tangents[-1] = lower[-1] - lower[-2]
    if n > 2:
        tangents[1:-1] = lower[2:] - lower[:-2]

    side_sign = 1.0 if side_s == 'left' else -1.0
    tip_points = np.zeros_like(lower)
    for i in range(n):
        t_norm = float(np.linalg.norm(tangents[i]))
        if t_norm < 1e-9:
            raise ValueError(f'Degenerate guide curve tangent at station {i}.')
        t_unit = tangents[i] / t_norm
        n_vec = side_sign * np.cross(smooth_axes[i], t_unit)
        n_norm = float(np.linalg.norm(n_vec))
        if n_norm < 1e-6:
            raise ValueError(f'Tool axis is collinear with guide tangent at station {i}.')
        n_unit = n_vec / n_norm
        tip_points[i] = lower[i] + radius_mm * n_unit

    # Ruled-surface twist gouge estimate: angular misalignment between raw ruling
    # and smoothed tool axis times half-ruling height + twist sagitta
    twist_gouges = np.zeros(n, dtype=float)
    for i in range(n):
        dot_align = float(np.clip(np.dot(raw_axes[i], smooth_axes[i]), -1.0, 1.0))
        misalign_rad = math.acos(dot_align)
        # Normal twist between lower and upper guide tangents
        if i < n - 1:
            t_low = lower[i + 1] - lower[i]
            t_up = upper[i + 1] - upper[i]
        else:
            t_low = lower[i] - lower[i - 1]
            t_up = upper[i] - upper[i - 1]
        n_low = np.cross(raw_axes[i], t_low)
        n_up = np.cross(raw_axes[i], t_up)
        nl = float(np.linalg.norm(n_low))
        nu = float(np.linalg.norm(n_up))
        twist_rad = 0.0
        if nl > 1e-9 and nu > 1e-9:
            twist_rad = math.acos(float(np.clip(np.dot(n_low / nl, n_up / nu), -1.0, 1.0)))
        # Approximate cylindrical flank gouge from ruled twist + smoothing deviation
        twist_gouges[i] = 0.5 * ruling_lengths[i] * misalign_rad + 0.25 * radius_mm * (1.0 - math.cos(twist_rad))

    # Inverse kinematics & rotary velocity audit
    stations: list[SwarfToolpathPoint] = []
    prev_c: float | None = None
    total_len_mm = 0.0
    max_rot_rate = 0.0
    feed_mm_s = feed / 60.0

    for i in range(n):
        p_deg, c_deg = _axis_to_rotary_deg(smooth_axes[i], kin, prev_c)
        if i > 0:
            seg_mm = float(np.linalg.norm(tip_points[i] - tip_points[i - 1]))
            total_len_mm += seg_mm
            dt_s = max(seg_mm / feed_mm_s, 1e-6)
            dp = abs(p_deg - stations[-1].primary_deg)
            dc = abs(c_deg - stations[-1].c_deg)
            max_rot_rate = max(max_rot_rate, dp / dt_s, dc / dt_s)
        prev_c = c_deg
        stations.append(SwarfToolpathPoint(
            tip_mm=(float(tip_points[i, 0]), float(tip_points[i, 1]), float(tip_points[i, 2])),
            axis=(float(smooth_axes[i, 0]), float(smooth_axes[i, 1]), float(smooth_axes[i, 2])),
            primary_deg=p_deg,
            c_deg=c_deg,
            ruling_length_mm=float(ruling_lengths[i]),
            twist_gouge_mm=float(twist_gouges[i]),
        ))

    max_ruling = float(np.max(ruling_lengths))
    max_gouge = float(np.max(twist_gouges))
    gouge_free = max_gouge <= gouge_tol
    flute_ok = flute_mm >= max_ruling
    rotary_ok = max_rot_rate <= max_rot_vel
    cycle_sec = total_len_mm / feed_mm_s

    warnings_list: list[str] = []
    if not gouge_free:
        warnings_list.append(
            f'Max flank twist/smoothing gouge {max_gouge:.4f} mm exceeds tolerance {gouge_tol:.4f} mm.'
        )
    if not flute_ok:
        warnings_list.append(
            f'Flute length {flute_mm:.2f} mm is shorter than max ruling height {max_ruling:.2f} mm.'
        )
    if not rotary_ok:
        warnings_list.append(
            f'Peak rotary velocity {max_rot_rate:.1f} deg/s exceeds machine limit {max_rot_vel:.1f} deg/s.'
        )

    safe_z = float(np.max(upper[:, 2])) + 20.0
    gcode = _emit_rtcp_gcode(stations, kin, rpm, feed, safe_z)

    return Swarf5AxisResult(
        kinematics=kin,
        side=side_s,
        tool_diameter_mm=d_mm,
        flute_length_mm=flute_mm,
        points=tuple(stations),
        raw_max_angular_step_deg=raw_max_step,
        smoothed_max_angular_step_deg=smooth_max_step,
        max_ruling_length_mm=max_ruling,
        max_twist_gouge_mm=max_gouge,
        gouge_free=gouge_free,
        flute_coverage_ok=flute_ok,
        max_rotary_rate_deg_per_sec=max_rot_rate,
        rotary_limit_ok=rotary_ok,
        total_path_length_mm=total_len_mm,
        estimated_cycle_time_sec=cycle_sec,
        warnings=tuple(warnings_list),
        gcode=gcode,
    )
