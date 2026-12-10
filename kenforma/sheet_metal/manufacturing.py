"""Pure-Python + NumPy sheet-metal manufacturing calculator (zero OCC/Qt imports).

Provides:
- :class:`SheetMetalMaterial` and :data:`MATERIAL_PRESETS` (mild steel, 304 SS,
  5052-H32 & 6061-T6 aluminum, C110 copper).
- :class:`BendAllowanceResult` and :func:`compute_bend_allowance` — exact K-factor
  Bend Allowance (BA), Outside Setback (OSSB), Bend Deduction (BD), Y-factor,
  DIN 6935 compensation, and minimum bend-radius crack warning.
- :class:`FlatBlankResult` and :func:`compute_flat_blank` — multi-bend flat blank
  length, ``8*t`` air-bending V-die opening, and press-brake tonnage (kN & metric tons).
"""

from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Any, Sequence

import numpy as np


def _req_len_mm(val: Any, name: str) -> float:
    if not hasattr(val, 'to'):
        raise TypeError(f'{name} requires a length Quantity (e.g. 2.0 * mm), got {type(val).__name__}.')
    try:
        mag = float(val.to('mm').magnitude)
    except Exception as exc:
        raise TypeError(f'{name} must be a length Quantity: {exc}') from exc
    if not math.isfinite(mag):
        raise ValueError(f'{name} must be finite, got {val!r}')
    return mag


def _coerce_angle_deg(val: Any, name: str = 'bend_angle_deg') -> float:
    if hasattr(val, 'to'):
        try:
            deg = float(val.to('degree').magnitude)
        except Exception as exc:
            raise TypeError(f'{name} must be degrees (float or angle Quantity): {exc}') from exc
    else:
        deg = float(val)
    if not math.isfinite(deg) or deg <= 0.0 or deg >= 180.0:
        raise ValueError(f'{name} must be in (0, 180) degrees, got {val!r}')
    return deg


@dataclass(frozen=True)
class SheetMetalMaterial:
    """Sheet metal mechanical & bending preset."""

    name: str
    uts_mpa: float
    default_k_factor: float
    min_bend_radius_ratio: float

    def __post_init__(self) -> None:
        if self.uts_mpa <= 0.0 or not math.isfinite(self.uts_mpa):
            raise ValueError(f'uts_mpa must be > 0, got {self.uts_mpa!r}')
        if not (0.0 < self.default_k_factor < 1.0):
            raise ValueError(f'default_k_factor must be in (0, 1), got {self.default_k_factor!r}')
        if self.min_bend_radius_ratio < 0.0 or not math.isfinite(self.min_bend_radius_ratio):
            raise ValueError(f'min_bend_radius_ratio must be >= 0, got {self.min_bend_radius_ratio!r}')

    def to_dict(self) -> dict[str, Any]:
        return {
            'name': self.name,
            'uts_mpa': round(self.uts_mpa, 6),
            'default_k_factor': round(self.default_k_factor, 6),
            'min_bend_radius_ratio': round(self.min_bend_radius_ratio, 6),
        }


MATERIAL_PRESETS: dict[str, SheetMetalMaterial] = {
    'steel_mild_1018': SheetMetalMaterial('steel_mild_1018', uts_mpa=440.0, default_k_factor=0.40, min_bend_radius_ratio=0.8),
    'stainless_304': SheetMetalMaterial('stainless_304', uts_mpa=580.0, default_k_factor=0.45, min_bend_radius_ratio=1.0),
    'aluminum_5052_h32': SheetMetalMaterial('aluminum_5052_h32', uts_mpa=228.0, default_k_factor=0.38, min_bend_radius_ratio=1.0),
    'aluminum_6061_t6': SheetMetalMaterial('aluminum_6061_t6', uts_mpa=310.0, default_k_factor=0.42, min_bend_radius_ratio=2.5),
    'copper_c110': SheetMetalMaterial('copper_c110', uts_mpa=220.0, default_k_factor=0.35, min_bend_radius_ratio=0.5),
}


def _resolve_material(material: str | SheetMetalMaterial) -> SheetMetalMaterial:
    if isinstance(material, SheetMetalMaterial):
        return material
    key = str(material).strip().lower()
    if key not in MATERIAL_PRESETS:
        supported = ', '.join(sorted(MATERIAL_PRESETS))
        raise ValueError(f'Unknown sheet-metal material {material!r}. Supported: {supported}.')
    return MATERIAL_PRESETS[key]


@dataclass(frozen=True)
class BendAllowanceResult:
    """Single-bend K-factor, DIN 6935, and crack-risk report (mm)."""

    material: str
    thickness_mm: float
    inner_radius_mm: float
    bend_angle_deg: float
    k_factor: float
    y_factor: float
    bend_allowance_mm: float
    outside_setback_mm: float
    bend_deduction_mm: float
    din6935_k_factor: float
    din6935_ba_mm: float
    din6935_compensation_v_mm: float
    min_recommended_radius_mm: float
    crack_warning: bool

    def to_dict(self) -> dict[str, Any]:
        return {
            'material': self.material,
            'thickness_mm': round(self.thickness_mm, 6),
            'inner_radius_mm': round(self.inner_radius_mm, 6),
            'bend_angle_deg': round(self.bend_angle_deg, 6),
            'k_factor': round(self.k_factor, 6),
            'y_factor': round(self.y_factor, 6),
            'bend_allowance_mm': round(self.bend_allowance_mm, 6),
            'outside_setback_mm': round(self.outside_setback_mm, 6),
            'bend_deduction_mm': round(self.bend_deduction_mm, 6),
            'din6935_k_factor': round(self.din6935_k_factor, 6),
            'din6935_ba_mm': round(self.din6935_ba_mm, 6),
            'din6935_compensation_v_mm': round(self.din6935_compensation_v_mm, 6),
            'min_recommended_radius_mm': round(self.min_recommended_radius_mm, 6),
            'crack_warning': self.crack_warning,
        }


def compute_bend_allowance(
    thickness: Any,
    inner_radius: Any,
    bend_angle_deg: Any,
    k_factor: float | None = None,
    material: str | SheetMetalMaterial = 'steel_mild_1018',
) -> BendAllowanceResult:
    """Compute exact BA, OSSB, BD, Y-factor, DIN 6935 compensation, and crack warning."""
    t_mm = _req_len_mm(thickness, 'thickness')
    if t_mm <= 0.0:
        raise ValueError(f'thickness must be > 0 mm, got {t_mm}')
    r_mm = _req_len_mm(inner_radius, 'inner_radius')
    if r_mm < 0.0:
        raise ValueError(f'inner_radius must be >= 0 mm, got {r_mm}')
    angle_deg = _coerce_angle_deg(bend_angle_deg, 'bend_angle_deg')

    mat = _resolve_material(material)
    k = mat.default_k_factor if k_factor is None else float(k_factor)
    if not math.isfinite(k) or not (0.0 < k < 1.0):
        raise ValueError(f'k_factor must be in (0, 1), got {k_factor!r}')

    alpha = math.radians(angle_deg)
    y_factor = k * (math.pi / 2.0)
    ba_mm = alpha * (r_mm + k * t_mm)
    ossb_mm = math.tan(0.5 * alpha) * (r_mm + t_mm)
    bd_mm = 2.0 * ossb_mm - ba_mm

    # DIN 6935: k_DIN = 0.65 + 0.5*log10(R/t) for R/t < 5 (1.0 for R/t >= 5), neutral shift = 0.5*k_DIN*t
    ratio = r_mm / t_mm
    if ratio >= 5.0:
        k_din = 1.0
    elif ratio <= 0.0:
        k_din = 0.30
    else:
        k_din = float(np.clip(0.65 + 0.5 * math.log10(ratio), 0.30, 1.0))
    din_ba = alpha * (r_mm + 0.5 * k_din * t_mm)
    din_v = din_ba - 2.0 * ossb_mm

    min_rec_r = mat.min_bend_radius_ratio * t_mm
    crack_warning = r_mm < min_rec_r - 1e-9

    return BendAllowanceResult(
        material=mat.name,
        thickness_mm=t_mm,
        inner_radius_mm=r_mm,
        bend_angle_deg=angle_deg,
        k_factor=k,
        y_factor=y_factor,
        bend_allowance_mm=ba_mm,
        outside_setback_mm=ossb_mm,
        bend_deduction_mm=bd_mm,
        din6935_k_factor=k_din,
        din6935_ba_mm=din_ba,
        din6935_compensation_v_mm=din_v,
        min_recommended_radius_mm=min_rec_r,
        crack_warning=crack_warning,
    )


@dataclass(frozen=True)
class FlatBlankResult:
    """Multi-bend flat-pattern blank length and air-bending press-brake tonnage report."""

    material: str
    thickness_mm: float
    bend_width_mm: float
    flange_lengths_mm: tuple[float, ...]
    bends: tuple[BendAllowanceResult, ...]
    flat_blank_length_mm: float
    din6935_flat_blank_length_mm: float
    v_die_opening_mm: float
    press_brake_force_kn: float
    press_brake_tonnage_metric: float
    any_crack_warning: bool

    def to_dict(self) -> dict[str, Any]:
        return {
            'material': self.material,
            'thickness_mm': round(self.thickness_mm, 6),
            'bend_width_mm': round(self.bend_width_mm, 6),
            'flange_lengths_mm': [round(x, 6) for x in self.flange_lengths_mm],
            'bends': [b.to_dict() for b in self.bends],
            'flat_blank_length_mm': round(self.flat_blank_length_mm, 6),
            'din6935_flat_blank_length_mm': round(self.din6935_flat_blank_length_mm, 6),
            'v_die_opening_mm': round(self.v_die_opening_mm, 6),
            'press_brake_force_kn': round(self.press_brake_force_kn, 6),
            'press_brake_tonnage_metric': round(self.press_brake_tonnage_metric, 6),
            'any_crack_warning': self.any_crack_warning,
        }


def compute_flat_blank(
    flange_lengths: Sequence[Any],
    bends: Sequence[BendAllowanceResult | dict[str, Any]],
    bend_width: Any,
    thickness: Any,
    material: str | SheetMetalMaterial = 'steel_mild_1018',
    *,
    die_factor: float = 8.0,
) -> FlatBlankResult:
    """Compute multi-bend flat blank length, ``8*t`` V-die opening, and press-brake tonnage."""
    if not flange_lengths:
        raise ValueError('flange_lengths must be non-empty.')
    if len(flange_lengths) != len(bends) + 1:
        raise ValueError(
            f'Expected len(flange_lengths) == len(bends) + 1, got {len(flange_lengths)} flanges and {len(bends)} bends.'
        )

    mat = _resolve_material(material)
    t_mm = _req_len_mm(thickness, 'thickness')
    w_mm = _req_len_mm(bend_width, 'bend_width')
    if t_mm <= 0.0:
        raise ValueError(f'thickness must be > 0 mm, got {t_mm}')
    if w_mm <= 0.0:
        raise ValueError(f'bend_width must be > 0 mm, got {w_mm}')
    if not math.isfinite(die_factor) or die_factor <= 0.0:
        raise ValueError(f'die_factor must be > 0, got {die_factor!r}')

    flanges_mm = tuple(_req_len_mm(fl, f'flange_lengths[{i}]') for i, fl in enumerate(flange_lengths))
    if any(fl <= 0.0 for fl in flanges_mm):
        raise ValueError('All flange_lengths must be > 0 mm.')

    bend_results: list[BendAllowanceResult] = []
    for idx, b in enumerate(bends):
        if isinstance(b, BendAllowanceResult):
            bend_results.append(b)
        elif isinstance(b, dict):
            bend_results.append(
                compute_bend_allowance(
                    thickness=thickness,
                    inner_radius=b['inner_radius'],
                    bend_angle_deg=b['bend_angle_deg'],
                    k_factor=b.get('k_factor'),
                    material=mat,
                )
            )
        else:
            raise TypeError(f'bends[{idx}] must be BendAllowanceResult or dict, got {type(b).__name__}.')

    flange_sum = float(np.sum(np.asarray(flanges_mm, dtype=np.float64)))
    flat_len = flange_sum - sum(b.bend_deduction_mm for b in bend_results)
    din_flat_len = flange_sum + sum(b.din6935_compensation_v_mm for b in bend_results)

    # Air-bending V-die (8*t standard rule) & press-brake tonnage: F_N = 1.33 * UTS * b * t^2 / V
    v_die_mm = die_factor * t_mm
    force_kn = (1.33 * mat.uts_mpa * w_mm * (t_mm ** 2) / v_die_mm) / 1000.0
    tonnage_metric = force_kn / 9.80665

    return FlatBlankResult(
        material=mat.name,
        thickness_mm=t_mm,
        bend_width_mm=w_mm,
        flange_lengths_mm=flanges_mm,
        bends=tuple(bend_results),
        flat_blank_length_mm=flat_len,
        din6935_flat_blank_length_mm=din_flat_len,
        v_die_opening_mm=v_die_mm,
        press_brake_force_kn=force_kn,
        press_brake_tonnage_metric=tonnage_metric,
        any_crack_warning=any(b.crack_warning for b in bend_results),
    )
