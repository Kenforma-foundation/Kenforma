"""Pure-Python + NumPy 2D laser, waterjet, and wire-EDM kerf-compensated contouring.

Applies exact ``kerf_width / 2`` outward (``'outside'``) or inward (``'inside'``)
miter polygon offsetting, adds scrap-side lead-in/lead-out moves, pierce dwell
(``G04 P...``), and process-specific beam/jet/wire M-codes (``M03``/``M05`` or
``M60``/``M61``), emitting deterministic ISO G-code.

Zero OCC, PyQt6, or OpenGL imports at module load.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Sequence

import numpy as np

from pint import Quantity

from kenforma.units import mm

VALID_2D_PROCESSES = ('laser', 'waterjet', 'wire_edm')
VALID_CUT_SIDES = ('outside', 'inside')

_PROCESS_MCODES: dict[str, tuple[str, str]] = {
    'laser': ('M03', 'M05'),
    'waterjet': ('M03', 'M05'),
    'wire_edm': ('M60', 'M61'),
}


def _length_mm(val: Any, name: str, *, allow_zero: bool = False) -> float:
    if not isinstance(val, Quantity):
        raise TypeError(f'{name} must be a Pint length Quantity (e.g. 0.2 * mm), got {type(val).__name__}.')
    if not val.check('[length]'):
        raise TypeError(f'{name} must have length dimensions, got {val.dimensionality}.')
    mag = float(val.to(mm).magnitude)
    if not math.isfinite(mag):
        raise ValueError(f'{name} must be finite, got {mag!r}.')
    if allow_zero:
        if mag < 0.0:
            raise ValueError(f'{name} must be >= 0, got {mag}.')
    else:
        if mag <= 0.0:
            raise ValueError(f'{name} must be > 0, got {mag}.')
    return mag


@dataclass(frozen=True)
class ProfileCutParams:
    """Process and kerf parameters for 2D profile cutting."""

    process: str = 'laser'
    kerf_width: Any = 0.2 * mm
    feed_rate_mm_min: float = 1500.0
    lead_in_length: Any = 3.0 * mm
    pierce_dwell_s: float = 0.3

    def __post_init__(self) -> None:
        proc = str(self.process).strip().lower()
        if proc not in VALID_2D_PROCESSES:
            raise ValueError(f'process must be one of {VALID_2D_PROCESSES}, got {self.process!r}.')
        object.__setattr__(self, 'process', proc)
        _length_mm(self.kerf_width, 'kerf_width', allow_zero=True)
        _length_mm(self.lead_in_length, 'lead_in_length', allow_zero=True)
        feed = float(self.feed_rate_mm_min)
        if not math.isfinite(feed) or feed <= 0.0:
            raise ValueError(f'feed_rate_mm_min must be finite and > 0, got {self.feed_rate_mm_min!r}.')
        dwell = float(self.pierce_dwell_s)
        if not math.isfinite(dwell) or dwell < 0.0:
            raise ValueError(f'pierce_dwell_s must be finite and >= 0, got {self.pierce_dwell_s!r}.')


@dataclass(frozen=True)
class Profile2DCutResult:
    """Kerf-compensated 2D profile cut path, metrics, and ISO G-code."""

    process: str
    cut_side: str
    kerf_offset_mm: float
    compensated_polygon_xy_mm: tuple[tuple[float, float], ...]
    cut_length_mm: float
    cycle_time_s: float
    gcode: str

    def to_dict(self) -> dict[str, Any]:
        return {
            'process': self.process,
            'cut_side': self.cut_side,
            'kerf_offset_mm': round(self.kerf_offset_mm, 6),
            'compensated_polygon_xy_mm': [
                [round(pt[0], 6), round(pt[1], 6)] for pt in self.compensated_polygon_xy_mm
            ],
            'cut_length_mm': round(self.cut_length_mm, 6),
            'cycle_time_s': round(self.cycle_time_s, 6),
            'has_gcode': bool(self.gcode),
        }


def _signed_area(pts: np.ndarray) -> float:
    x = pts[:, 0]
    y = pts[:, 1]
    return 0.5 * float(np.sum(x * np.roll(y, -1) - np.roll(x, -1) * y))


def _normalize_polygon(polygon_xy_mm: Sequence[Sequence[float]] | np.ndarray) -> np.ndarray:
    arr = np.asarray(polygon_xy_mm, dtype=float)
    if arr.ndim != 2 or arr.shape[1] != 2:
        raise ValueError('polygon_xy_mm must be an (N, 2) array of XY points.')
    if not np.all(np.isfinite(arr)):
        raise ValueError('polygon_xy_mm must contain only finite coordinates.')
    if len(arr) >= 2 and float(np.linalg.norm(arr[-1] - arr[0])) <= 1e-12:
        arr = arr[:-1]
    if len(arr) < 3:
        raise ValueError('polygon_xy_mm must have at least 3 distinct vertices.')
    area = _signed_area(arr)
    if abs(area) <= 1e-9:
        raise ValueError('polygon_xy_mm must enclose a non-zero area.')
    if area < 0.0:
        arr = arr[::-1].copy()
    return arr


def _offset_ccw_polygon(pts: np.ndarray, offset_mm: float) -> np.ndarray:
    """Offset a CCW polygon by ``offset_mm`` (+ outward, - inward) using exact miter joins."""
    if abs(offset_mm) <= 1e-15:
        return pts.copy()
    n = len(pts)
    normals = np.empty((n, 2), dtype=float)
    for i in range(n):
        edge = pts[(i + 1) % n] - pts[i]
        elen = float(np.linalg.norm(edge))
        if elen <= 1e-12:
            raise ValueError('polygon_xy_mm contains a zero-length edge.')
        # Outward unit normal for a CCW polygon edge (dx, dy) is (dy, -dx) / len.
        normals[i] = np.array([edge[1] / elen, -edge[0] / elen], dtype=float)

    out = np.empty_like(pts)
    for i in range(n):
        n_prev = normals[(i - 1) % n]
        n_curr = normals[i]
        bisector = n_prev + n_curr
        blen = float(np.linalg.norm(bisector))
        if blen <= 1e-12:
            out[i] = pts[i] + offset_mm * n_curr
        else:
            b_unit = bisector / blen
            cos_half = float(np.dot(b_unit, n_curr))
            if abs(cos_half) <= 1e-6:
                raise ValueError('Polygon contains a nearly 180-degree spike that cannot be miter-offset.')
            out[i] = pts[i] + (offset_mm / cos_half) * b_unit
    return out


def generate_2d_profile_cut(
    polygon_xy_mm: Sequence[Sequence[float]] | np.ndarray,
    params: ProfileCutParams,
    cut_side: str = 'outside',
    program_number: int = 7001,
) -> Profile2DCutResult:
    """Generate a kerf-compensated 2D cutting toolpath and ISO G-code.

    Parameters
    ----------
    polygon_xy_mm:
        Closed 2D contour vertices ``[(x, y), ...]`` in mm.
    params:
        :class:`ProfileCutParams` specifying process, kerf, feed, lead-in, and dwell.
    cut_side:
        ``'outside'`` (expands outward by ``kerf/2``) or ``'inside'`` (shrinks inward by ``kerf/2``).
    program_number:
        ISO G-code program number ``O####`` (positive integer).
    """
    if not isinstance(params, ProfileCutParams):
        raise TypeError(f'params must be ProfileCutParams, got {type(params).__name__}.')
    side = str(cut_side).strip().lower()
    if side not in VALID_CUT_SIDES:
        raise ValueError(f'cut_side must be one of {VALID_CUT_SIDES}, got {cut_side!r}.')
    prog = int(program_number)
    if prog <= 0:
        raise ValueError(f'program_number must be > 0, got {program_number!r}.')

    kerf_mm = _length_mm(params.kerf_width, 'kerf_width', allow_zero=True)
    lead_mm = _length_mm(params.lead_in_length, 'lead_in_length', allow_zero=True)
    kerf_offset_mm = 0.5 * kerf_mm
    signed_offset = kerf_offset_mm if side == 'outside' else -kerf_offset_mm

    base_pts = _normalize_polygon(polygon_xy_mm)
    comp_pts = _offset_ccw_polygon(base_pts, signed_offset)
    n_pts = len(base_pts)
    edge_flipped = any(
        float(np.dot(comp_pts[(i + 1) % n_pts] - comp_pts[i], base_pts[(i + 1) % n_pts] - base_pts[i])) <= 1e-12
        for i in range(n_pts)
    )
    if _signed_area(comp_pts) <= 1e-9 or edge_flipped:
        raise ValueError('Kerf offset collapses or inverts the inside contour.')

    # Start at midpoint of edge 0; approach and exit from the scrap side at 45 degrees.
    v0, v1 = comp_pts[0], comp_pts[1]
    edge0 = v1 - v0
    e0_len = float(np.linalg.norm(edge0))
    t0 = edge0 / e0_len
    outward_n0 = np.array([t0[1], -t0[0]], dtype=float)
    scrap_n = outward_n0 if side == 'outside' else -outward_n0

    p_start = 0.5 * (v0 + v1)
    lead_in_dir = (-t0 + scrap_n) / math.sqrt(2.0)
    lead_out_dir = (t0 + scrap_n) / math.sqrt(2.0)
    p_pierce = p_start + lead_mm * lead_in_dir
    p_exit = p_start + lead_mm * lead_out_dir

    # Compute exact cut path: pierce -> p_start -> v1 -> ... -> v_{n-1} -> v0 -> p_start -> p_exit
    contour_seq = [comp_pts[i] for i in range(1, len(comp_pts))] + [comp_pts[0], p_start]
    perimeter_mm = 0.0
    prev = p_start
    for nxt in contour_seq:
        perimeter_mm += float(np.linalg.norm(nxt - prev))
        prev = nxt
    cut_length_mm = (2.0 * lead_mm) + perimeter_mm
    cycle_time_s = float(params.pierce_dwell_s) + (cut_length_mm / float(params.feed_rate_mm_min)) * 60.0

    on_code, off_code = _PROCESS_MCODES[params.process]
    lines = [
        '%',
        f'O{prog:04d}',
        f'(PROCESS: {params.process.upper()} SIDE: {side.upper()} KERF: {kerf_mm:.4f}MM)',
        'G21 G90 G17',
        f'G00 X{p_pierce[0]:.4f} Y{p_pierce[1]:.4f}',
        f'{on_code} ({params.process.upper()} ON)',
        f'G04 P{float(params.pierce_dwell_s):.3f}',
    ]
    if lead_mm > 0.0:
        lines.append(f'G01 X{p_start[0]:.4f} Y{p_start[1]:.4f} F{float(params.feed_rate_mm_min):.2f}')
        feed_emitted = True
    else:
        feed_emitted = False

    for pt in contour_seq:
        if not feed_emitted:
            lines.append(f'G01 X{pt[0]:.4f} Y{pt[1]:.4f} F{float(params.feed_rate_mm_min):.2f}')
            feed_emitted = True
        else:
            lines.append(f'G01 X{pt[0]:.4f} Y{pt[1]:.4f}')

    if lead_mm > 0.0:
        lines.append(f'G01 X{p_exit[0]:.4f} Y{p_exit[1]:.4f}')
    lines.extend([
        f'{off_code} ({params.process.upper()} OFF)',
        'M30',
        '%',
    ])

    return Profile2DCutResult(
        process=params.process,
        cut_side=side,
        kerf_offset_mm=kerf_offset_mm,
        compensated_polygon_xy_mm=tuple((float(p[0]), float(p[1])) for p in comp_pts),
        cut_length_mm=cut_length_mm,
        cycle_time_s=cycle_time_s,
        gcode='\n'.join(lines),
    )
