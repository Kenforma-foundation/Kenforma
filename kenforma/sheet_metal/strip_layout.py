"""Sheet-Metal v6: Progressive-Die Strip Layout, Scrap-Web Utilization & Press Tonnage.

Pure Python + NumPy (zero OCC, PyQt6, or OpenGL imports at module load time):
- :class:`StripLayoutResult` & :func:`optimize_progressive_strip_layout`:
  blank orientation sweep (0–90 deg) optimizing strip width, feed pitch,
  carrier/bridge scrap-web margins, material utilization %, and coil
  consumption per 1,000 parts.
- :class:`ProgressiveStationSpec`, :class:`ProgressiveDieTonnageResult`, &
  :func:`analyze_progressive_die_tonnage`:
  multi-station piercing/blanking/forming/stripping tonnage rollup, press
  capacity margin, and exact 2D Center-of-Pressure (``CoP``) coordinates and
  eccentricity relative to die centerline.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
import math
from typing import Any, Sequence

import numpy as np

from kenforma.units import mm

_KN_PER_METRIC_TON = 9.80665
_VALID_OPS = ('pierce', 'blank', 'form', 'coin', 'cut_off')


def _require_length_mm(value: Any, name: str) -> float:
    if isinstance(value, (bool, int, float)) or not hasattr(value, 'to'):
        raise TypeError(f'{name} must be a Pint length Quantity, got {type(value).__name__}.')
    try:
        val_mm = float(value.to(mm).magnitude)
    except Exception as exc:
        raise TypeError(f'{name} must have length dimensionality, got {value!r}.') from exc
    if not math.isfinite(val_mm) or val_mm <= 0.0:
        raise ValueError(f'{name} must be positive and finite, got {val_mm!r} mm.')
    return val_mm


def _require_positive_float(value: Any, name: str, *, allow_zero: bool = False) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise TypeError(f'{name} must be a number, got {type(value).__name__}.')
    val = float(value)
    if not math.isfinite(val):
        raise ValueError(f'{name} must be finite, got {val!r}.')
    if (val < 0.0) if allow_zero else (val <= 0.0):
        raise ValueError(f'{name} out of range: {val!r}.')
    return val


def _polygon_area_mm2(pts: np.ndarray) -> float:
    x = pts[:, 0]
    y = pts[:, 1]
    return 0.5 * abs(float(np.dot(x, np.roll(y, -1)) - np.dot(y, np.roll(x, -1))))


@dataclass(frozen=True)
class StripLayoutResult:
    """Optimized progressive-die strip layout and material utilization summary."""

    optimal_angle_deg: float
    blank_area_mm2: float
    rotated_bbox_x_mm: float
    rotated_bbox_y_mm: float
    bridge_width_mm: float
    carrier_web_width_mm: float
    feed_pitch_mm: float
    strip_width_mm: float
    strip_cell_area_mm2: float
    utilization_pct: float
    scrap_pct: float
    coil_length_per_1000_m: float
    coil_mass_per_1000_kg: float

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def optimize_progressive_strip_layout(
    blank_polygon_mm: Sequence[Sequence[float]],
    thickness: Any,
    *,
    bridge_width: Any = None,
    carrier_web_width: Any = None,
    angle_step_deg: float = 5.0,
    density_g_cm3: float = 7.85,
) -> StripLayoutResult:
    """Sweep blank rotation 0..90 deg to maximize progressive-die strip utilization."""
    pts = np.asarray(blank_polygon_mm, dtype=float)
    if pts.ndim != 2 or pts.shape[1] != 2 or pts.shape[0] < 3:
        raise ValueError('blank_polygon_mm must be an (N, 2) polygon with N >= 3 vertices.')
    if not np.all(np.isfinite(pts)):
        raise ValueError('blank_polygon_mm contains non-finite coordinates.')

    area_mm2 = _polygon_area_mm2(pts)
    if area_mm2 <= 1e-9:
        raise ValueError('blank_polygon_mm has zero area.')

    t_mm = _require_length_mm(thickness, 'thickness')
    bridge_mm = (
        _require_length_mm(bridge_width, 'bridge_width')
        if bridge_width is not None
        else max(1.25 * t_mm, 1.5)
    )
    carrier_mm = (
        _require_length_mm(carrier_web_width, 'carrier_web_width')
        if carrier_web_width is not None
        else max(1.5 * t_mm, 2.0)
    )
    step_deg = _require_positive_float(angle_step_deg, 'angle_step_deg')
    if step_deg > 90.0:
        raise ValueError(f'angle_step_deg must be <= 90, got {step_deg}.')
    rho_g_cm3 = _require_positive_float(density_g_cm3, 'density_g_cm3')

    # Center polygon around origin for clean rotation sweep
    centered = pts - np.mean(pts, axis=0)
    n_angles = int(math.floor(90.0 / step_deg)) + 1
    angles = [min(90.0, i * step_deg) for i in range(n_angles)]
    if angles[-1] < 90.0:
        angles.append(90.0)

    best: tuple[float, float, float, float, float, float, float] | None = None
    for ang_deg in angles:
        rad = math.radians(ang_deg)
        c_a, s_a = math.cos(rad), math.sin(rad)
        rot_x = centered[:, 0] * c_a - centered[:, 1] * s_a
        rot_y = centered[:, 0] * s_a + centered[:, 1] * c_a
        bx = float(np.max(rot_x) - np.min(rot_x))
        by = float(np.max(rot_y) - np.min(rot_y))
        pitch = bx + bridge_mm
        strip_w = by + 2.0 * carrier_mm
        cell_area = pitch * strip_w
        util = 100.0 * (area_mm2 / cell_area)
        if best is None or util > best[0]:
            best = (util, ang_deg, bx, by, pitch, strip_w, cell_area)

    assert best is not None
    util_pct, opt_ang, bx_mm, by_mm, pitch_mm, strip_w_mm, cell_area_mm2 = best
    coil_len_1k_m = pitch_mm  # 1000 * pitch_mm / 1000 = pitch_mm metres
    # Mass of 1000 strip cells in kg: area_mm2 * t_mm * 1000 [mm^3] -> / 1e3 [cm^3] * rho / 1e3 [kg]
    coil_mass_1k_kg = (cell_area_mm2 * t_mm * rho_g_cm3) / 1000.0

    return StripLayoutResult(
        optimal_angle_deg=opt_ang,
        blank_area_mm2=area_mm2,
        rotated_bbox_x_mm=bx_mm,
        rotated_bbox_y_mm=by_mm,
        bridge_width_mm=bridge_mm,
        carrier_web_width_mm=carrier_mm,
        feed_pitch_mm=pitch_mm,
        strip_width_mm=strip_w_mm,
        strip_cell_area_mm2=cell_area_mm2,
        utilization_pct=util_pct,
        scrap_pct=100.0 - util_pct,
        coil_length_per_1000_m=coil_len_1k_m,
        coil_mass_per_1000_kg=coil_mass_1k_kg,
    )


@dataclass(frozen=True)
class ProgressiveStationSpec:
    """One active station in a multi-station progressive stamping die."""

    station_index: int
    name: str
    operation: str
    x_mm: float
    y_mm: float
    force_kn: float | None = None
    cut_perimeter: Any = None
    stripper_factor: float = 0.10


@dataclass(frozen=True)
class ProgressiveDieTonnageResult:
    """Multi-station progressive-die press tonnage and 2D Center-of-Pressure."""

    n_stations: int
    cutting_and_forming_force_kn: float
    stripper_force_kn: float
    total_press_force_kn: float
    total_press_tonnes: float
    press_capacity_tonnes: float | None
    press_capacity_ok: bool | None
    press_utilization_pct: float | None
    cop_x_mm: float
    cop_y_mm: float
    die_center_x_mm: float
    die_center_y_mm: float
    cop_eccentricity_mm: float
    cop_balanced: bool
    warnings: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        out = asdict(self)
        out['warnings'] = list(self.warnings)
        return out


def analyze_progressive_die_tonnage(
    stations: Sequence[ProgressiveStationSpec],
    *,
    thickness: Any = None,
    shear_strength_mpa: float = 330.0,
    press_capacity_tonnes: float | None = None,
    die_center_mm: tuple[float, float] | None = None,
    max_cop_eccentricity_mm: float = 25.0,
) -> ProgressiveDieTonnageResult:
    """Compute progressive-die total tonnage, press margin, and 2D Center of Pressure."""
    if not stations:
        raise ValueError('stations must contain at least one ProgressiveStationSpec.')
    tau_s = _require_positive_float(shear_strength_mpa, 'shear_strength_mpa')
    max_ecc = _require_positive_float(max_cop_eccentricity_mm, 'max_cop_eccentricity_mm')
    t_mm = _require_length_mm(thickness, 'thickness') if thickness is not None else None

    f_work_total = 0.0
    f_strip_total = 0.0
    sum_fx = 0.0
    sum_fy = 0.0
    xs: list[float] = []
    ys: list[float] = []

    for st in stations:
        op = str(st.operation).strip().lower()
        if op not in _VALID_OPS:
            raise ValueError(f'Station {st.name!r} operation must be in {_VALID_OPS}, got {st.operation!r}.')
        sf = _require_positive_float(st.stripper_factor, 'stripper_factor', allow_zero=True)
        if st.force_kn is not None:
            f_st = _require_positive_float(st.force_kn, f'station {st.name} force_kn')
        elif st.cut_perimeter is not None:
            if t_mm is None:
                raise ValueError('thickness is required when deriving station force from cut_perimeter.')
            perim_mm = _require_length_mm(st.cut_perimeter, f'station {st.name} cut_perimeter')
            f_st = (perim_mm * t_mm * tau_s) / 1000.0
        else:
            raise ValueError(f'Station {st.name!r} requires either force_kn or cut_perimeter.')

        f_strip = f_st * sf
        f_station_total = f_st + f_strip
        f_work_total += f_st
        f_strip_total += f_strip
        sum_fx += f_station_total * float(st.x_mm)
        sum_fy += f_station_total * float(st.y_mm)
        xs.append(float(st.x_mm))
        ys.append(float(st.y_mm))

    f_total_kn = f_work_total + f_strip_total
    tonnes = f_total_kn / _KN_PER_METRIC_TON
    cop_x = sum_fx / f_total_kn
    cop_y = sum_fy / f_total_kn

    if die_center_mm is not None:
        dc_x, dc_y = float(die_center_mm[0]), float(die_center_mm[1])
    else:
        dc_x = 0.5 * (min(xs) + max(xs))
        dc_y = 0.5 * (min(ys) + max(ys))

    ecc = math.hypot(cop_x - dc_x, cop_y - dc_y)
    balanced = ecc <= max_ecc

    cap_t: float | None = None
    cap_ok: bool | None = None
    press_util: float | None = None
    warnings_list: list[str] = []

    if press_capacity_tonnes is not None:
        cap_t = _require_positive_float(press_capacity_tonnes, 'press_capacity_tonnes')
        press_util = 100.0 * (tonnes / cap_t)
        cap_ok = tonnes <= cap_t
        if not cap_ok:
            warnings_list.append(
                f'Required tonnage {tonnes:.1f} t exceeds press capacity {cap_t:.1f} t.'
            )
    if not balanced:
        warnings_list.append(
            f'Center-of-pressure eccentricity {ecc:.2f} mm exceeds limit {max_ecc:.2f} mm: '
            'rebalance stations or offset die shank.'
        )

    return ProgressiveDieTonnageResult(
        n_stations=len(stations),
        cutting_and_forming_force_kn=f_work_total,
        stripper_force_kn=f_strip_total,
        total_press_force_kn=f_total_kn,
        total_press_tonnes=tonnes,
        press_capacity_tonnes=cap_t,
        press_capacity_ok=cap_ok,
        press_utilization_pct=press_util,
        cop_x_mm=cop_x,
        cop_y_mm=cop_y,
        die_center_x_mm=dc_x,
        die_center_y_mm=dc_y,
        cop_eccentricity_mm=ecc,
        cop_balanced=balanced,
        warnings=tuple(warnings_list),
    )
