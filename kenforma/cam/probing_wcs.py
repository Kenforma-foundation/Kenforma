"""CAM v9: CNC In-Process Probing Cycles & 3-Point/6-Point WCS Datum Alignment.

Pure Python + NumPy module (zero OCC, PyQt6, or OpenGL imports) providing:
1. Renishaw Inspection Plus macro emitters:
   - Protected positioning (:func:`emit_protected_move`, ``G65 P9810``)
   - Single-surface probing (:func:`emit_single_surface_probe`, ``G65 P9811``)
   - Web / pocket probing (:func:`emit_web_pocket_probe`, ``G65 P9812``)
   - Bore / boss probing (:func:`emit_bore_boss_probe`, ``G65 P9814``)
2. Rigid-body SE(3) WCS alignment solver (:func:`solve_wcs_alignment`) using
   SVD Kabsch registration from 3+ measured touch points to nominal CAD datums,
   emitting ``G10 L2`` / ``G54``..``G59`` work offsets and ``G68`` rotation.
"""

from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Any

import numpy as np
from pint import Quantity

from kenforma.units import mm

__all__ = [
    'ProbeConfig',
    'ProbingCycleResult',
    'WCSAlignmentResult',
    'emit_protected_move',
    'emit_single_surface_probe',
    'emit_web_pocket_probe',
    'emit_bore_boss_probe',
    'solve_wcs_alignment',
]

_WCS_CODES = {1: 'G54', 2: 'G55', 3: 'G56', 4: 'G57', 5: 'G58', 6: 'G59'}
_WCS_TO_P = {v: k for k, v in _WCS_CODES.items()}


def _req_len_mm(val: Any, name: str, *, allow_nonpositive: bool = False) -> float:
    if not isinstance(val, Quantity):
        raise TypeError(f'{name} must be a length Quantity (e.g. 6.0 * mm), got {type(val).__name__}.')
    if not val.check('[length]'):
        raise TypeError(f'{name} must have [length] dimensionality, got {val.dimensionality}.')
    out = float(val.to('mm').magnitude)
    if not math.isfinite(out) or (not allow_nonpositive and out <= 0.0):
        raise ValueError(f'{name} must be finite' + ('' if allow_nonpositive else ' and > 0') + f', got {out!r}.')
    return out


def _req_num(val: Any, name: str, *, positive: bool = False) -> float:
    if isinstance(val, bool) or not isinstance(val, (int, float)):
        raise TypeError(f'{name} must be a real number, got {type(val).__name__}.')
    out = float(val)
    if not math.isfinite(out) or (positive and out <= 0.0):
        raise ValueError(f'{name} must be finite' + (' and > 0' if positive else '') + f', got {val!r}.')
    return out


def _req_int(val: Any, name: str, lo: int, hi: int) -> int:
    if isinstance(val, bool) or not isinstance(val, int):
        raise TypeError(f'{name} must be an integer, got {type(val).__name__}.')
    if not (lo <= val <= hi):
        raise ValueError(f'{name} must be in [{lo}, {hi}], got {val}.')
    return val


@dataclass(frozen=True)
class ProbeConfig:
    """Touch-probe stylus, protected feed, overtravel, and WCS configuration."""

    stylus_ball_diameter: Any = 6.0 * mm
    feed_protected_mm_min: float = 3000.0
    overtravel: Any = 5.0 * mm
    work_offset_num: int = 1
    tolerance_alarm: Any = None

    def __post_init__(self) -> None:
        _req_len_mm(self.stylus_ball_diameter, 'stylus_ball_diameter')
        _req_num(self.feed_protected_mm_min, 'feed_protected_mm_min', positive=True)
        _req_len_mm(self.overtravel, 'overtravel')
        _req_int(self.work_offset_num, 'work_offset_num', 1, 6)
        if self.tolerance_alarm is not None:
            _req_len_mm(self.tolerance_alarm, 'tolerance_alarm')

    @property
    def stylus_radius_mm(self) -> float:
        return 0.5 * _req_len_mm(self.stylus_ball_diameter, 'stylus_ball_diameter')

    @property
    def overtravel_mm(self) -> float:
        return _req_len_mm(self.overtravel, 'overtravel')

    @property
    def tolerance_alarm_mm(self) -> float | None:
        if self.tolerance_alarm is None:
            return None
        return _req_len_mm(self.tolerance_alarm, 'tolerance_alarm')

    @property
    def wcs_code(self) -> str:
        return _WCS_CODES[self.work_offset_num]


@dataclass(frozen=True)
class ProbingCycleResult:
    """Emitted Renishaw Inspection Plus probing cycle G-code and metadata."""

    cycle_name: str
    macro_code: str
    wcs_code: str
    compensated_target_mm: float
    gcode_lines: tuple[str, ...]
    warnings: tuple[str, ...] = ()

    @property
    def gcode(self) -> str:
        return '\n'.join(self.gcode_lines)

    def to_dict(self) -> dict[str, Any]:
        return {
            'cycle_name': self.cycle_name,
            'macro_code': self.macro_code,
            'wcs_code': self.wcs_code,
            'compensated_target_mm': round(self.compensated_target_mm, 6),
            'gcode_lines': list(self.gcode_lines),
            'warnings': list(self.warnings),
        }


def _resolve_tol_clause(config: ProbeConfig, tolerance: Any) -> str:
    tol_mm = config.tolerance_alarm_mm if tolerance is None else _req_len_mm(tolerance, 'tolerance')
    return '' if tol_mm is None else f' H{tol_mm:.3f}'


def emit_protected_move(
    x: Any,
    y: Any,
    z: Any,
    config: ProbeConfig | None = None,
) -> ProbingCycleResult:
    """Emit Renishaw ``G65 P9810`` protected positioning move."""
    cfg = ProbeConfig() if config is None else config
    if not isinstance(cfg, ProbeConfig):
        raise TypeError('config must be a ProbeConfig.')
    xm = _req_len_mm(x, 'x', allow_nonpositive=True)
    ym = _req_len_mm(y, 'y', allow_nonpositive=True)
    zm = _req_len_mm(z, 'z', allow_nonpositive=True)
    lines = (
        f'(PROTECTED MOVE TO X{xm:.3f} Y{ym:.3f} Z{zm:.3f})',
        f'G65 P9810 X{xm:.3f} Y{ym:.3f} Z{zm:.3f} F{cfg.feed_protected_mm_min:.1f}',
    )
    return ProbingCycleResult(
        cycle_name='protected_move', macro_code='P9810', wcs_code=cfg.wcs_code,
        compensated_target_mm=zm, gcode_lines=lines,
    )


def emit_single_surface_probe(
    axis: str,
    nominal_pos: Any,
    approach_sign: int,
    config: ProbeConfig | None = None,
    *,
    clearance: Any = 10.0 * mm,
    tolerance: Any = None,
) -> ProbingCycleResult:
    """Emit Renishaw ``G65 P9811`` single-surface probing cycle with stylus compensation."""
    cfg = ProbeConfig() if config is None else config
    if not isinstance(cfg, ProbeConfig):
        raise TypeError('config must be a ProbeConfig.')
    ax = str(axis).upper()
    if ax not in ('X', 'Y', 'Z'):
        raise ValueError(f"axis must be 'X', 'Y', or 'Z', got {axis!r}.")
    if approach_sign not in (-1, 1):
        raise ValueError(f'approach_sign must be +1 or -1, got {approach_sign!r}.')

    nom_mm = _req_len_mm(nominal_pos, 'nominal_pos', allow_nonpositive=True)
    clr_mm = _req_len_mm(clearance, 'clearance')
    # Stylus ball center at contact is offset by +approach_sign * r_ball from surface
    comp_mm = nom_mm + float(approach_sign) * cfg.stylus_radius_mm
    start_mm = comp_mm + float(approach_sign) * clr_mm
    tol_str = _resolve_tol_clause(cfg, tolerance)

    lines = (
        f'(SINGLE SURFACE PROBE {ax}={nom_mm:.3f} MM, STYLUS R={cfg.stylus_radius_mm:.3f})',
        f'G65 P9810 {ax}{start_mm:.3f} F{cfg.feed_protected_mm_min:.1f}',
        f'G65 P9811 {ax}{nom_mm:.3f} Q{cfg.overtravel_mm:.3f} S{cfg.work_offset_num}{tol_str}',
        f'G65 P9810 {ax}{start_mm:.3f} F{cfg.feed_protected_mm_min:.1f}',
    )
    return ProbingCycleResult(
        cycle_name='single_surface', macro_code='P9811', wcs_code=cfg.wcs_code,
        compensated_target_mm=comp_mm, gcode_lines=lines,
    )


def emit_web_pocket_probe(
    axis: str,
    nominal_width: Any,
    z_depth: Any,
    config: ProbeConfig | None = None,
    *,
    is_web: bool = False,
    tolerance: Any = None,
) -> ProbingCycleResult:
    """Emit Renishaw ``G65 P9812`` web (external) or pocket (internal) probing cycle."""
    cfg = ProbeConfig() if config is None else config
    if not isinstance(cfg, ProbeConfig):
        raise TypeError('config must be a ProbeConfig.')
    ax = str(axis).upper()
    if ax not in ('X', 'Y'):
        raise ValueError(f"web/pocket axis must be 'X' or 'Y', got {axis!r}.")

    w_mm = _req_len_mm(nominal_width, 'nominal_width')
    z_mm = _req_len_mm(z_depth, 'z_depth', allow_nonpositive=True)
    ball_d = 2.0 * cfg.stylus_radius_mm
    if not is_web and w_mm <= ball_d:
        raise ValueError(f'Pocket width ({w_mm:.3f} mm) must exceed stylus ball diameter ({ball_d:.3f} mm).')

    tol_str = _resolve_tol_clause(cfg, tolerance)
    kind = 'WEB' if is_web else 'POCKET'
    comp_mm = w_mm + ball_d if is_web else w_mm - ball_d
    z_clause = f' Z{z_mm:.3f}' if is_web else ''
    warnings: list[str] = []
    if not is_web and (w_mm - ball_d) < 2.0:
        warnings.append('Tight pocket clearance (< 2.0 mm) around stylus ball.')

    lines = (
        f'({kind} PROBE {ax}-WIDTH={w_mm:.3f} MM)',
        f'G65 P9810 Z{z_mm:.3f} F{cfg.feed_protected_mm_min:.1f}' if not is_web else f'(CLEAR ABOVE WEB Z{z_mm:.3f})',
        f'G65 P9812 {ax}{w_mm:.3f}{z_clause} Q{cfg.overtravel_mm:.3f} S{cfg.work_offset_num}{tol_str}',
    )
    return ProbingCycleResult(
        cycle_name='web' if is_web else 'pocket', macro_code='P9812', wcs_code=cfg.wcs_code,
        compensated_target_mm=comp_mm, gcode_lines=lines, warnings=tuple(warnings),
    )


def emit_bore_boss_probe(
    nominal_diameter: Any,
    z_depth: Any,
    config: ProbeConfig | None = None,
    *,
    is_boss: bool = False,
    tolerance: Any = None,
) -> ProbingCycleResult:
    """Emit Renishaw ``G65 P9814`` bore (internal) or boss (external) probing cycle."""
    cfg = ProbeConfig() if config is None else config
    if not isinstance(cfg, ProbeConfig):
        raise TypeError('config must be a ProbeConfig.')
    d_mm = _req_len_mm(nominal_diameter, 'nominal_diameter')
    z_mm = _req_len_mm(z_depth, 'z_depth', allow_nonpositive=True)
    ball_d = 2.0 * cfg.stylus_radius_mm
    if not is_boss and d_mm <= ball_d:
        raise ValueError(f'Bore diameter ({d_mm:.3f} mm) must exceed stylus ball diameter ({ball_d:.3f} mm).')

    tol_str = _resolve_tol_clause(cfg, tolerance)
    kind = 'BOSS' if is_boss else 'BORE'
    comp_mm = d_mm + ball_d if is_boss else d_mm - ball_d
    z_clause = f' Z{z_mm:.3f}' if is_boss else ''

    lines = (
        f'({kind} PROBE D={d_mm:.3f} MM)',
        f'G65 P9810 Z{z_mm:.3f} F{cfg.feed_protected_mm_min:.1f}' if not is_boss else f'(CLEAR ABOVE BOSS Z{z_mm:.3f})',
        f'G65 P9814 D{d_mm:.3f}{z_clause} Q{cfg.overtravel_mm:.3f} S{cfg.work_offset_num}{tol_str}',
    )
    return ProbingCycleResult(
        cycle_name='boss' if is_boss else 'bore', macro_code='P9814', wcs_code=cfg.wcs_code,
        compensated_target_mm=comp_mm, gcode_lines=lines,
    )


# ---------------------------------------------------------------------------
# 2. 3-Point / 6-Point Rigid-Body WCS Alignment Solver (SVD Kabsch SE(3))
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class WCSAlignmentResult:
    """Rigid-body SE(3) alignment from nominal CAD datums to measured part points."""

    work_offset: str
    point_count: int
    rotation_matrix: tuple[tuple[float, float, float], ...]
    translation_mm: tuple[float, float, float]
    euler_zyx_deg: tuple[float, float, float]
    g54_offset_mm: tuple[float, float, float]
    g68_angle_deg: float
    rms_residual_mm: float
    max_residual_mm: float
    residuals_mm: tuple[float, ...]
    gcode_lines: tuple[str, ...]
    within_tolerance: bool

    def to_dict(self) -> dict[str, Any]:
        return {
            'work_offset': self.work_offset,
            'point_count': self.point_count,
            'rotation_matrix': [[round(v, 8) for v in row] for row in self.rotation_matrix],
            'translation_mm': [round(v, 6) for v in self.translation_mm],
            'euler_zyx_deg': [round(v, 6) for v in self.euler_zyx_deg],
            'g54_offset_mm': [round(v, 6) for v in self.g54_offset_mm],
            'g68_angle_deg': round(self.g68_angle_deg, 6),
            'rms_residual_mm': round(self.rms_residual_mm, 6),
            'max_residual_mm': round(self.max_residual_mm, 6),
            'residuals_mm': [round(v, 6) for v in self.residuals_mm],
            'gcode_lines': list(self.gcode_lines),
            'within_tolerance': self.within_tolerance,
        }


def _rotation_to_zyx_deg(r_mat: np.ndarray) -> tuple[float, float, float]:
    """Extract intrinsic ZYX Euler angles (rz, ry, rx) in degrees from R in SO(3)."""
    sy = float(np.clip(-r_mat[2, 0], -1.0, 1.0))
    ry = math.asin(sy)
    if abs(math.cos(ry)) > 1e-8:
        rz = math.atan2(float(r_mat[1, 0]), float(r_mat[0, 0]))
        rx = math.atan2(float(r_mat[2, 1]), float(r_mat[2, 2]))
    else:
        rz = math.atan2(float(-r_mat[0, 1]), float(r_mat[1, 1]))
        rx = 0.0
    return math.degrees(rz), math.degrees(ry), math.degrees(rx)


def solve_wcs_alignment(
    nominal_points_mm: Any,
    measured_points_mm: Any,
    *,
    work_offset: str = 'G54',
    max_allowed_rms: Any = None,
) -> WCSAlignmentResult:
    """Solve SE(3) rigid alignment ``p_meas ~= R @ p_nom + t`` via SVD Kabsch."""
    wcs = str(work_offset).upper()
    if wcs not in _WCS_TO_P:
        raise ValueError(f'work_offset must be one of {tuple(_WCS_TO_P.keys())}, got {work_offset!r}.')
    rms_lim = None if max_allowed_rms is None else _req_len_mm(max_allowed_rms, 'max_allowed_rms')

    p_nom = np.asarray(nominal_points_mm, dtype=float)
    p_meas = np.asarray(measured_points_mm, dtype=float)
    if p_nom.ndim != 2 or p_nom.shape[1] != 3 or p_nom.shape[0] < 3:
        raise ValueError(f'nominal_points_mm must have shape (N, 3) with N >= 3, got {p_nom.shape}.')
    if p_meas.shape != p_nom.shape:
        raise ValueError(f'measured_points_mm shape {p_meas.shape} must match nominal shape {p_nom.shape}.')
    if not (np.all(np.isfinite(p_nom)) and np.all(np.isfinite(p_meas))):
        raise ValueError('nominal_points_mm and measured_points_mm must contain only finite values.')

    c_nom = np.mean(p_nom, axis=0)
    c_meas = np.mean(p_meas, axis=0)
    q_nom = p_nom - c_nom
    q_meas = p_meas - c_meas

    # Reject collinear/degenerate point sets (rank < 2)
    s_nom = np.linalg.svd(q_nom, compute_uv=False)
    if s_nom[1] < 1e-9:
        raise ValueError('Nominal datum points are collinear or degenerate; need >= 3 non-collinear points.')

    h_mat = q_nom.T @ q_meas
    u_mat, _, vt_mat = np.linalg.svd(h_mat)
    d_sign = 1.0 if np.linalg.det(vt_mat.T @ u_mat.T) >= 0.0 else -1.0
    r_mat = vt_mat.T @ np.diag([1.0, 1.0, d_sign]) @ u_mat.T
    t_vec = c_meas - (r_mat @ c_nom)

    pred = (p_nom @ r_mat.T) + t_vec
    res_vec = np.linalg.norm(pred - p_meas, axis=1)
    rms = float(math.sqrt(float(np.mean(res_vec ** 2))))
    max_res = float(np.max(res_vec))
    rz_deg, ry_deg, rx_deg = _rotation_to_zyx_deg(r_mat)

    p_num = _WCS_TO_P[wcs]
    lines = [
        f'(WCS ALIGNMENT {wcs} FROM {p_nom.shape[0]} TOUCH POINTS, RMS={rms:.4f} MM)',
        f'G10 L2 P{p_num} X{t_vec[0]:.4f} Y{t_vec[1]:.4f} Z{t_vec[2]:.4f}',
        wcs,
    ]
    if abs(rz_deg) > 1e-4:
        lines.append(f'G68 X0.000 Y0.000 R{rz_deg:.4f}')

    return WCSAlignmentResult(
        work_offset=wcs,
        point_count=int(p_nom.shape[0]),
        rotation_matrix=tuple(tuple(float(v) for v in row) for row in r_mat),
        translation_mm=(float(t_vec[0]), float(t_vec[1]), float(t_vec[2])),
        euler_zyx_deg=(rz_deg, ry_deg, rx_deg),
        g54_offset_mm=(float(t_vec[0]), float(t_vec[1]), float(t_vec[2])),
        g68_angle_deg=rz_deg,
        rms_residual_mm=rms,
        max_residual_mm=max_res,
        residuals_mm=tuple(float(v) for v in res_vec),
        gcode_lines=tuple(lines),
        within_tolerance=True if rms_lim is None else bool(rms <= rms_lim),
    )
