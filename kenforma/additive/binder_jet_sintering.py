"""Additive v11: Metal/Ceramic Binder-Jetting Sintering Shrinkage & Distortion.

Pure-Python + NumPy binder-jetting sintering engine covering:
- Powder presets (``ss_316l``, ``ss_17_4ph``, ``inconel_625``, ``alumina_99``).
- Exact green-to-sintered density conservation solving anisotropic X/Y/Z linear
  sintering shrinkage and inverse CAD pre-scaling factors ``s_pre = 1/(1 - eps)``.
- Cantilever viscous gravity-sag creep distortion index & ceramic setter trigger.
- Print + debind + sinter furnace batch economics & per-part cost rollup.

Zero OCC, PyQt6, or OpenGL imports at module load.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Sequence

import numpy as np


def _pos(val: Any, name: str, *, allow_zero: bool = False) -> float:
    fval = float(val)
    if not math.isfinite(fval) or (fval < 0.0 if allow_zero else fval <= 0.0):
        bound = '>= 0' if allow_zero else '> 0'
        raise ValueError(f'{name} must be finite and {bound}, got {val!r}.')
    return fval


def _pos_int(val: Any, name: str, *, minimum: int = 1) -> int:
    if isinstance(val, bool) or not isinstance(val, int):
        raise TypeError(f'{name} must be an int, got {type(val).__name__}.')
    if val < minimum:
        raise ValueError(f'{name} must be >= {minimum}, got {val}.')
    return val


@dataclass(frozen=True)
class BinderJetPowderPreset:
    """Metal or ceramic binder-jetting powder & furnace sintering parameters."""

    name: str
    theoretical_density_g_cm3: float
    default_green_rel_density: float
    default_sintered_rel_density: float
    z_anisotropy_ratio: float
    sinter_temp_c: float
    effective_viscosity_pa_s: float
    soak_time_min: float
    powder_cost_usd_per_kg: float
    furnace_cycle_hr: float


BINDER_JET_POWDERS: dict[str, BinderJetPowderPreset] = {
    'ss_316l': BinderJetPowderPreset('ss_316l', 7.99, 0.54, 0.985, 1.12, 1380.0, 1.2e9, 120.0, 45.0, 24.0),
    'ss_17_4ph': BinderJetPowderPreset('ss_17_4ph', 7.80, 0.55, 0.990, 1.10, 1360.0, 1.4e9, 120.0, 55.0, 24.0),
    'inconel_625': BinderJetPowderPreset('inconel_625', 8.44, 0.53, 0.980, 1.13, 1290.0, 1.8e9, 150.0, 105.0, 28.0),
    'alumina_99': BinderJetPowderPreset('alumina_99', 3.95, 0.52, 0.990, 1.08, 1600.0, 2.5e9, 180.0, 75.0, 32.0),
}


def get_binder_jet_powder(name: str) -> BinderJetPowderPreset:
    """Return a named binder-jetting powder preset."""
    if name not in BINDER_JET_POWDERS:
        raise KeyError(f'Unknown powder {name!r}; expected one of {sorted(BINDER_JET_POWDERS)}.')
    return BINDER_JET_POWDERS[name]


@dataclass(frozen=True)
class BinderJetSinterSpec:
    """Binder-jetting part geometry, shrinkage, overhang & batch cost spec."""

    powder: str
    target_bbox_mm: tuple[float, float, float]
    target_volume_cm3: float
    green_rel_density: float | None = None
    sintered_rel_density: float | None = None
    z_anisotropy_ratio: float | None = None
    overhang_length_mm: float = 12.0
    overhang_thickness_mm: float = 3.0
    max_allowable_sag_mm: float = 0.25
    n_parts_per_batch: int = 20
    printer_rate_cm3_hr: float = 1500.0
    printer_rate_usd_hr: float = 120.0
    furnace_batch_cost_usd: float = 450.0
    powder_waste_fraction: float = 0.10


@dataclass(frozen=True)
class BinderJetSinterResult:
    """Anisotropic shrinkage, inverse CAD pre-scale, creep sag & batch cost rollup."""

    powder_name: str
    green_rel_density: float
    sintered_rel_density: float
    volumetric_shrinkage_frac: float
    shrinkage_x: float
    shrinkage_y: float
    shrinkage_z: float
    prescale_x: float
    prescale_y: float
    prescale_z: float
    target_bbox_mm: tuple[float, float, float]
    green_bbox_mm: tuple[float, float, float]
    target_volume_cm3: float
    green_volume_cm3: float
    part_mass_g: float
    cantilever_sag_mm: float
    sag_distortion_index: float
    needs_sinter_setter: bool
    sinter_temp_c: float
    furnace_cycle_hr: float
    print_cost_per_part_usd: float
    powder_cost_per_part_usd: float
    furnace_cost_per_part_usd: float
    total_cost_per_part_usd: float
    warnings: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            'powder_name': self.powder_name,
            'green_rel_density': round(self.green_rel_density, 4),
            'sintered_rel_density': round(self.sintered_rel_density, 4),
            'volumetric_shrinkage_frac': round(self.volumetric_shrinkage_frac, 5),
            'shrinkage_x': round(self.shrinkage_x, 5), 'shrinkage_y': round(self.shrinkage_y, 5),
            'shrinkage_z': round(self.shrinkage_z, 5),
            'prescale_x': round(self.prescale_x, 5), 'prescale_y': round(self.prescale_y, 5),
            'prescale_z': round(self.prescale_z, 5),
            'target_bbox_mm': tuple(round(v, 3) for v in self.target_bbox_mm),
            'green_bbox_mm': tuple(round(v, 3) for v in self.green_bbox_mm),
            'target_volume_cm3': round(self.target_volume_cm3, 3),
            'green_volume_cm3': round(self.green_volume_cm3, 3),
            'part_mass_g': round(self.part_mass_g, 3),
            'cantilever_sag_mm': round(self.cantilever_sag_mm, 4),
            'sag_distortion_index': round(self.sag_distortion_index, 4),
            'needs_sinter_setter': self.needs_sinter_setter,
            'sinter_temp_c': self.sinter_temp_c, 'furnace_cycle_hr': self.furnace_cycle_hr,
            'print_cost_per_part_usd': round(self.print_cost_per_part_usd, 3),
            'powder_cost_per_part_usd': round(self.powder_cost_per_part_usd, 3),
            'furnace_cost_per_part_usd': round(self.furnace_cost_per_part_usd, 3),
            'total_cost_per_part_usd': round(self.total_cost_per_part_usd, 3),
            'warnings': list(self.warnings),
        }


def _solve_anisotropic_shrinkage(density_ratio: float, z_aniso: float) -> tuple[float, float, float]:
    """Solve (1 - eps_xy)^2 * (1 - z_aniso * eps_xy) == density_ratio on (0, 1/z_aniso)."""
    hi = min(0.99 / z_aniso, 0.99)
    lo = 0.0
    for _ in range(70):
        mid = 0.5 * (lo + hi)
        val = ((1.0 - mid) ** 2) * (1.0 - z_aniso * mid)
        if val > density_ratio:
            lo = mid
        else:
            hi = mid
    eps_xy = 0.5 * (lo + hi)
    return eps_xy, eps_xy, z_aniso * eps_xy


def analyze_binder_jet_sintering(spec: BinderJetSinterSpec) -> BinderJetSinterResult:
    """Compute anisotropic shrinkage, inverse CAD pre-scale, creep sag & batch cost."""
    preset = get_binder_jet_powder(spec.powder)
    if len(spec.target_bbox_mm) != 3:
        raise ValueError('target_bbox_mm must be a 3-tuple (Lx, Ly, Lz) in mm.')
    lx, ly, lz = (_pos(spec.target_bbox_mm[i], f'target_bbox_mm[{i}]') for i in range(3))
    vol_s = _pos(spec.target_volume_cm3, 'target_volume_cm3')

    rho_g = preset.default_green_rel_density if spec.green_rel_density is None else _pos(spec.green_rel_density, 'green_rel_density')
    rho_s = preset.default_sintered_rel_density if spec.sintered_rel_density is None else _pos(spec.sintered_rel_density, 'sintered_rel_density')
    if not (0.2 <= rho_g < rho_s <= 1.0):
        raise ValueError(f'Require 0.2 <= green_rel_density ({rho_g}) < sintered_rel_density ({rho_s}) <= 1.0.')
    kz = preset.z_anisotropy_ratio if spec.z_anisotropy_ratio is None else _pos(spec.z_anisotropy_ratio, 'z_anisotropy_ratio')
    if not (0.8 <= kz <= 1.5):
        raise ValueError(f'z_anisotropy_ratio must be in [0.8, 1.5], got {kz}.')

    l_ov = _pos(spec.overhang_length_mm, 'overhang_length_mm', allow_zero=True)
    h_ov = _pos(spec.overhang_thickness_mm, 'overhang_thickness_mm')
    max_sag = _pos(spec.max_allowable_sag_mm, 'max_allowable_sag_mm')
    n_batch = _pos_int(spec.n_parts_per_batch, 'n_parts_per_batch', minimum=1)
    p_rate_cm3 = _pos(spec.printer_rate_cm3_hr, 'printer_rate_cm3_hr')
    p_rate_usd = _pos(spec.printer_rate_usd_hr, 'printer_rate_usd_hr', allow_zero=True)
    f_batch_usd = _pos(spec.furnace_batch_cost_usd, 'furnace_batch_cost_usd', allow_zero=True)
    waste = _pos(spec.powder_waste_fraction, 'powder_waste_fraction', allow_zero=True)

    density_ratio = rho_g / rho_s
    vol_shrink = 1.0 - density_ratio
    ex, ey, ez = _solve_anisotropic_shrinkage(density_ratio, kz)
    sx, sy, sz = 1.0 / (1.0 - ex), 1.0 / (1.0 - ey), 1.0 / (1.0 - ez)

    green_bbox = (lx * sx, ly * sy, lz * sz)
    green_vol = vol_s * sx * sy * sz
    part_mass_g = vol_s * (rho_s * preset.theoretical_density_g_cm3)

    # Viscous Euler-Bernoulli cantilever gravity-sag creep during sinter soak
    rho_kg_m3 = rho_s * preset.theoretical_density_g_cm3 * 1000.0
    l_m = (l_ov * sx) * 1e-3
    h_m = (h_ov * sz) * 1e-3
    t_soak_s = preset.soak_time_min * 60.0
    sag_m = (rho_kg_m3 * 9.80665 * (l_m ** 4) * t_soak_s) / (2.0 * preset.effective_viscosity_pa_s * (h_m ** 2))
    sag_mm = sag_m * 1e3
    sag_idx = sag_mm / max_sag
    needs_setter = sag_idx > 1.0

    # Batch economics
    green_bbox_vol_cm3 = (green_bbox[0] * green_bbox[1] * green_bbox[2]) * 1e-3
    print_hr_part = green_bbox_vol_cm3 / p_rate_cm3
    print_cost = print_hr_part * p_rate_usd
    powder_cost = (part_mass_g * 1e-3) * (1.0 + waste) * preset.powder_cost_usd_per_kg
    furnace_cost = f_batch_usd / n_batch
    total_cost = print_cost + powder_cost + furnace_cost

    warnings: list[str] = []
    if needs_setter:
        warnings.append(f'Cantilever gravity sag ({sag_mm:.3f} mm) > limit ({max_sag:.3f} mm); add ceramic sinter setter.')
    if ez > 0.22:
        warnings.append(f'High Z linear shrinkage ({ez * 100:.1f}%); verify tight Z-axis tolerances.')

    return BinderJetSinterResult(
        powder_name=preset.name, green_rel_density=rho_g, sintered_rel_density=rho_s,
        volumetric_shrinkage_frac=vol_shrink, shrinkage_x=ex, shrinkage_y=ey, shrinkage_z=ez,
        prescale_x=sx, prescale_y=sy, prescale_z=sz, target_bbox_mm=(lx, ly, lz),
        green_bbox_mm=green_bbox, target_volume_cm3=vol_s, green_volume_cm3=green_vol,
        part_mass_g=part_mass_g, cantilever_sag_mm=sag_mm, sag_distortion_index=sag_idx,
        needs_sinter_setter=needs_setter, sinter_temp_c=preset.sinter_temp_c,
        furnace_cycle_hr=preset.furnace_cycle_hr, print_cost_per_part_usd=print_cost,
        powder_cost_per_part_usd=powder_cost, furnace_cost_per_part_usd=furnace_cost,
        total_cost_per_part_usd=total_cost, warnings=tuple(warnings),
    )


def prescale_cad_points(
    points_mm: Sequence[Sequence[float]] | np.ndarray,
    result: BinderJetSinterResult,
) -> np.ndarray:
    """Apply inverse anisotropic sintering pre-scale factors to (N, 3) CAD points."""
    arr = np.asarray(points_mm, dtype=float)
    if arr.ndim != 2 or arr.shape[1] != 3:
        raise ValueError(f'points_mm must have shape (N, 3), got {arr.shape}.')
    if not np.all(np.isfinite(arr)):
        raise ValueError('points_mm contains non-finite coordinates.')
    scale = np.array([result.prescale_x, result.prescale_y, result.prescale_z], dtype=float)
    return arr * scale


__all__ = [
    'BINDER_JET_POWDERS', 'BinderJetPowderPreset', 'BinderJetSinterResult',
    'BinderJetSinterSpec', 'analyze_binder_jet_sintering',
    'get_binder_jet_powder', 'prescale_cad_points',
]
