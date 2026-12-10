"""CAM v6: 2-Axis CNC Lathe / Turning Toolpath & ISO G-Code Generator.

Pure Python + NumPy — ZERO OCC, PyQt6, or OpenGL imports.
Provides:
1. :class:`LatheTool` & :class:`LatheCuttingParams` with strict Pint validation.
2. :class:`LatheMove`, :class:`LatheOperationResult`, &
   :func:`generate_od_turning_toolpath` — multi-pass stepped OD roughing +
   finish profile pass in X-diameter / Z-axis lathe coordinates with material
   removal volume, cycle time, and deterministic Fanuc/Haas turning ISO G-code.
3. :class:`LatheThreadResult` & :func:`generate_lathe_threading_gcode` —
   ISO metric external thread geometry and two-line Fanuc ``G76`` cycle G-code.
"""

from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Any, Sequence

import numpy as np

from kenforma.units import mm

__all__ = [
    'LatheCuttingParams',
    'LatheMove',
    'LatheOperationResult',
    'LatheThreadResult',
    'LatheTool',
    'VALID_LATHE_TOOL_KINDS',
    'generate_lathe_threading_gcode',
    'generate_od_turning_toolpath',
]

VALID_LATHE_TOOL_KINDS = ('od_rough', 'od_finish', 'grooving', 'threading')


def _req_len_mm(val: Any, name: str, *, allow_zero: bool = False, allow_negative: bool = False) -> float:
    if isinstance(val, (int, float, bool)) or not hasattr(val, 'to'):
        raise TypeError(
            f'{name} requires a length Quantity (e.g. 2.0 * mm), got {type(val).__name__}.'
        )
    try:
        out = float(val.to('mm').magnitude)
    except Exception as exc:
        raise TypeError(f'{name} must be a length Quantity: {exc}') from exc
    if not math.isfinite(out):
        raise ValueError(f'{name} must be finite, got {val!r}.')
    if not allow_negative and out < 0.0:
        raise ValueError(f'{name} must be >= 0, got {val!r}.')
    if not allow_negative and not allow_zero and out <= 0.0:
        raise ValueError(f'{name} must be > 0, got {val!r}.')
    return out


@dataclass(frozen=True)
class LatheTool:
    """2-axis CNC lathe turning insert / tool specification."""

    kind: str
    nose_radius: Any
    tool_number: int = 1

    def __post_init__(self) -> None:
        if self.kind not in VALID_LATHE_TOOL_KINDS:
            raise ValueError(
                f'LatheTool.kind must be one of {VALID_LATHE_TOOL_KINDS}, got {self.kind!r}.'
            )
        _req_len_mm(self.nose_radius, 'LatheTool.nose_radius', allow_zero=True)
        if isinstance(self.tool_number, bool) or not isinstance(self.tool_number, int) or self.tool_number < 1:
            raise ValueError(f'LatheTool.tool_number must be an integer >= 1, got {self.tool_number!r}.')

    @property
    def nose_radius_mm(self) -> float:
        return float(self.nose_radius.to('mm').magnitude)


@dataclass(frozen=True)
class LatheCuttingParams:
    """Spindle speed, feed/rev, radial depth of cut, finish allowance & clearances."""

    spindle_rpm: float
    feed_mm_per_rev: float
    depth_of_cut: Any
    finish_allowance: Any
    clearance_x: Any
    clearance_z: Any

    def __post_init__(self) -> None:
        if not math.isfinite(self.spindle_rpm) or self.spindle_rpm <= 0.0:
            raise ValueError(f'spindle_rpm must be finite and > 0, got {self.spindle_rpm!r}.')
        if not math.isfinite(self.feed_mm_per_rev) or self.feed_mm_per_rev <= 0.0:
            raise ValueError(f'feed_mm_per_rev must be finite and > 0, got {self.feed_mm_per_rev!r}.')
        _req_len_mm(self.depth_of_cut, 'depth_of_cut')
        _req_len_mm(self.finish_allowance, 'finish_allowance', allow_zero=True)
        _req_len_mm(self.clearance_x, 'clearance_x')
        _req_len_mm(self.clearance_z, 'clearance_z')

    @property
    def depth_of_cut_mm(self) -> float:
        return float(self.depth_of_cut.to('mm').magnitude)

    @property
    def finish_allowance_mm(self) -> float:
        return float(self.finish_allowance.to('mm').magnitude)

    @property
    def clearance_x_mm(self) -> float:
        return float(self.clearance_x.to('mm').magnitude)

    @property
    def clearance_z_mm(self) -> float:
        return float(self.clearance_z.to('mm').magnitude)


@dataclass(frozen=True)
class LatheMove:
    """Single 2-axis lathe move in X-diameter (mm) and Z-axial (mm) coordinates."""

    kind: str  # 'G00' or 'G01'
    x_dia_mm: float
    z_mm: float
    feed_mm_per_rev: float | None = None


@dataclass(frozen=True)
class LatheOperationResult:
    """OD roughing + finish turning toolpath, MRR volume, cycle time & G-code."""

    moves: tuple[LatheMove, ...]
    rough_passes: int
    finish_passes: int
    material_removal_mm3: float
    cycle_time_s: float
    gcode: str

    def to_dict(self) -> dict[str, Any]:
        return {
            'move_count': len(self.moves),
            'rough_passes': self.rough_passes,
            'finish_passes': self.finish_passes,
            'material_removal_mm3': round(self.material_removal_mm3, 4),
            'cycle_time_s': round(self.cycle_time_s, 4),
            'has_gcode': bool(self.gcode),
        }


def _profile_z_stop_for_diameter(profile: np.ndarray, d_cut: float, allow_dia: float) -> float:
    """Return deepest Z along ``-Z`` reachable at diameter ``d_cut`` without gouging."""
    z_stop = float(profile[0, 1])
    for idx in range(len(profile) - 1):
        d0, z0 = float(profile[idx, 0]) + allow_dia, float(profile[idx, 1])
        d1, z1 = float(profile[idx + 1, 0]) + allow_dia, float(profile[idx + 1, 1])
        if d0 > d_cut + 1e-9:
            break
        if d1 <= d_cut + 1e-9:
            z_stop = z1
        else:
            # Interpolate along tapered segment to exact intersection with d_cut
            frac = (d_cut - d0) / max(d1 - d0, 1e-12)
            z_stop = z0 + frac * (z1 - z0)
            break
    return z_stop


def generate_od_turning_toolpath(
    profile_xz_mm: Sequence[tuple[float, float]] | np.ndarray,
    stock_diameter: Any,
    tool: LatheTool,
    params: LatheCuttingParams,
    program_number: int = 6001,
) -> LatheOperationResult:
    """Generate multi-pass stepped OD roughing + finish profile lathe G-code."""
    d_stock = _req_len_mm(stock_diameter, 'stock_diameter')
    prof = np.asarray(profile_xz_mm, dtype=float)
    if prof.ndim != 2 or prof.shape[1] != 2 or prof.shape[0] < 2:
        raise ValueError('profile_xz_mm must be a sequence of >= 2 (x_dia_mm, z_mm) pairs.')
    if not np.all(np.isfinite(prof)):
        raise ValueError('profile_xz_mm contains non-finite coordinates.')
    if np.any(prof[:, 0] <= 0.0) or np.any(prof[:, 0] > d_stock + 1e-9):
        raise ValueError(
            f'All profile X diameters must lie in (0, stock_diameter={d_stock:.3f} mm].'
        )
    if np.any(np.diff(prof[:, 1]) > 1e-9):
        raise ValueError('Profile Z coordinates must be non-increasing from front toward chuck (-Z).')

    z_front = float(prof[0, 1])
    z_back = float(prof[-1, 1])
    total_len = z_front - z_back
    if total_len <= 0.0:
        raise ValueError('Profile must span a positive axial length along -Z.')

    # Exact frustum material removal volume
    vol_part = 0.0
    for idx in range(len(prof) - 1):
        d0, z0 = float(prof[idx, 0]), float(prof[idx, 1])
        d1, z1 = float(prof[idx + 1, 0]), float(prof[idx + 1, 1])
        dz = abs(z0 - z1)
        vol_part += (math.pi / 12.0) * dz * (d0 * d0 + d0 * d1 + d1 * d1)
    vol_stock = 0.25 * math.pi * (d_stock ** 2) * total_len
    mrr_vol = max(0.0, vol_stock - vol_part)

    doc_dia = 2.0 * params.depth_of_cut_mm
    fin_dia = 2.0 * params.finish_allowance_mm
    clr_x_dia = 2.0 * params.clearance_x_mm
    z_clear = z_front + params.clearance_z_mm
    x_safe = d_stock + clr_x_dia

    moves: list[LatheMove] = [LatheMove('G00', x_safe, z_clear)]
    d_min_target = float(np.min(prof[:, 0])) + fin_dia
    rough_passes = 0

    d_curr = d_stock
    while d_curr > d_min_target + 1e-9:
        d_next = max(d_curr - doc_dia, d_min_target)
        z_stop = _profile_z_stop_for_diameter(prof, d_next, fin_dia)
        if z_front - z_stop > 1e-6:
            moves.append(LatheMove('G00', d_next, z_clear))
            moves.append(LatheMove('G01', d_next, z_stop, params.feed_mm_per_rev))
            moves.append(LatheMove('G00', min(d_next + clr_x_dia, x_safe), z_stop))
            moves.append(LatheMove('G00', min(d_next + clr_x_dia, x_safe), z_clear))
            rough_passes += 1
        d_curr = d_next

    # Finish profile pass
    moves.append(LatheMove('G00', float(prof[0, 0]), z_clear))
    for x_dia, z_val in prof:
        moves.append(LatheMove('G01', float(x_dia), float(z_val), params.feed_mm_per_rev))
    moves.append(LatheMove('G00', x_safe, z_clear))

    # Cycle time (convert X diameter delta to radial travel)
    feed_mm_min = params.feed_mm_per_rev * params.spindle_rpm
    rapid_mm_min = 5000.0
    cycle_s = 0.0
    for idx in range(len(moves) - 1):
        m0, m1 = moves[idx], moves[idx + 1]
        dr = 0.5 * (m1.x_dia_mm - m0.x_dia_mm)
        dz = m1.z_mm - m0.z_mm
        dist = math.hypot(dr, dz)
        rate = rapid_mm_min if m1.kind == 'G00' else feed_mm_min
        cycle_s += (dist / rate) * 60.0

    tcode = f'T{tool.tool_number:02d}{tool.tool_number:02d}'
    lines: list[str] = [
        '%',
        f'O{int(program_number):04d} (KENFORMA 2-AXIS OD TURNING)',
        'G18 G21 G40 G97 G99',
        tcode,
        f'S{int(round(params.spindle_rpm))} M03',
    ]
    for mv in moves:
        ln = f'{mv.kind} X{mv.x_dia_mm:.3f} Z{mv.z_mm:.3f}'
        if mv.feed_mm_per_rev is not None:
            ln += f' F{mv.feed_mm_per_rev:.3f}'
        lines.append(ln)
    lines.extend(['M05', 'M30', '%'])

    return LatheOperationResult(
        moves=tuple(moves),
        rough_passes=rough_passes,
        finish_passes=1,
        material_removal_mm3=mrr_vol,
        cycle_time_s=cycle_s,
        gcode='\n'.join(lines) + '\n',
    )


# ---------------------------------------------------------------------------
# 2. ISO Metric External Threading (Fanuc G76 Two-Line Cycle)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class LatheThreadResult:
    """ISO metric external threading parameters and Fanuc G76 two-line G-code."""

    major_diameter_mm: float
    pitch_mm: float
    minor_diameter_mm: float
    thread_height_mm: float
    thread_length_mm: float
    passes: int
    gcode: str

    def to_dict(self) -> dict[str, Any]:
        return {
            'major_diameter_mm': round(self.major_diameter_mm, 4),
            'pitch_mm': round(self.pitch_mm, 4),
            'minor_diameter_mm': round(self.minor_diameter_mm, 4),
            'thread_height_mm': round(self.thread_height_mm, 4),
            'thread_length_mm': round(self.thread_length_mm, 4),
            'passes': self.passes,
            'has_gcode': bool(self.gcode),
        }


def generate_lathe_threading_gcode(
    major_diameter: Any,
    pitch: Any,
    thread_length: Any,
    z_start: Any = 0.0 * mm,
    passes: int = 6,
    spindle_rpm: float = 800.0,
    program_number: int = 6002,
    tool_number: int = 2,
) -> LatheThreadResult:
    """Compute ISO metric thread minor diameter and emit Fanuc G76 G-code."""
    d_maj = _req_len_mm(major_diameter, 'major_diameter')
    p_mm = _req_len_mm(pitch, 'pitch')
    l_mm = _req_len_mm(thread_length, 'thread_length')
    z0_mm = _req_len_mm(z_start, 'z_start', allow_zero=True, allow_negative=True)
    if isinstance(passes, bool) or not isinstance(passes, int) or passes < 1:
        raise ValueError(f'passes must be an integer >= 1, got {passes!r}.')
    if not math.isfinite(spindle_rpm) or spindle_rpm <= 0.0:
        raise ValueError(f'spindle_rpm must be finite and > 0, got {spindle_rpm!r}.')

    d_min = d_maj - 1.22687 * p_mm
    if d_min <= 0.0:
        raise ValueError(
            f'Pitch ({p_mm:.3f} mm) is too large for major_diameter ({d_maj:.3f} mm).'
        )
    h_mm = 0.5 * (d_maj - d_min)
    h_um = int(round(h_mm * 1000.0))
    q_first_um = max(50, int(round((h_mm / math.sqrt(passes)) * 1000.0)))
    q_min_um = 50
    z_lead_in = z0_mm + 2.0 * p_mm
    z_end = z0_mm - l_mm
    x_clear = d_maj + 4.0
    tcode = f'T{int(tool_number):02d}{int(tool_number):02d}'

    lines = [
        '%',
        f'O{int(program_number):04d} (KENFORMA ISO METRIC G76 THREADING)',
        'G18 G21 G40 G97 G99',
        tcode,
        f'S{int(round(spindle_rpm))} M03',
        f'G00 X{x_clear:.3f} Z{z_lead_in:.3f}',
        f'G76 P020060 Q{q_min_um} R0.050',
        f'G76 X{d_min:.3f} Z{z_end:.3f} P{h_um} Q{q_first_um} F{p_mm:.3f}',
        f'G00 X{x_clear:.3f} Z{z_lead_in + 10.0:.3f}',
        'M05',
        'M30',
        '%',
    ]

    return LatheThreadResult(
        major_diameter_mm=d_maj,
        pitch_mm=p_mm,
        minor_diameter_mm=d_min,
        thread_height_mm=h_mm,
        thread_length_mm=l_mm,
        passes=passes,
        gcode='\n'.join(lines) + '\n',
    )
