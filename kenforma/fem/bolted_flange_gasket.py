"""ASME PCC-1 / EN 1591 Bolted Flange & Gasket Joint Integrity Engine.

Pure-Python + NumPy pressure-boundary flange engine covering:
- Gasket presets (``spiral_wound_ss_graphite``, ``ptfe_filled``, ``kammprofile``,
  ``rtj_soft_iron``) with PCC-1/EN 1591 seating ``Sg_min_S``, operating
  ``Sg_min_O``, maximum crush ``Sg_max``, and creep relaxation fraction.
- Target assembly bolt stress, gasket seating & operating stresses after
  creep/thermal bolt relaxation & hydrostatic end-force unloading.
- Flange ring bending rotation (deg) vs ASME PCC-1 0.3 deg limit & nut-factor
  tightening torque (Nm) + multi-pass assembly torque schedule.

Zero OCC, PyQt6, or OpenGL imports at module load.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any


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
class GasketPreset:
    """ASME PCC-1 / EN 1591 gasket sealing & crush parameters."""

    name: str
    sg_min_seating_mpa: float
    sg_min_operating_mpa: float
    sg_max_crush_mpa: float
    gasket_factor_m: float
    relaxation_fraction: float


GASKET_PRESETS: dict[str, GasketPreset] = {
    'spiral_wound_ss_graphite': GasketPreset('spiral_wound_ss_graphite', 70.0, 35.0, 280.0, 3.0, 0.15),
    'ptfe_filled': GasketPreset('ptfe_filled', 35.0, 18.0, 140.0, 2.0, 0.25),
    'kammprofile': GasketPreset('kammprofile', 55.0, 28.0, 350.0, 2.5, 0.10),
    'rtj_soft_iron': GasketPreset('rtj_soft_iron', 180.0, 90.0, 450.0, 5.5, 0.08),
}


def get_gasket_preset(name: str) -> GasketPreset:
    if name not in GASKET_PRESETS:
        raise KeyError(f'Unknown gasket {name!r}; expected one of {sorted(GASKET_PRESETS)}.')
    return GASKET_PRESETS[name]


@dataclass(frozen=True)
class BoltedFlangeGasketSpec:
    """ASME PCC-1 / EN 1591 bolted flange & gasket joint specification."""

    gasket: str
    gasket_od_mm: float
    gasket_id_mm: float
    bolt_circle_dia_mm: float
    flange_od_mm: float
    flange_thickness_mm: float
    num_bolts: int
    bolt_nominal_dia_mm: float
    bolt_root_area_mm2: float
    bolt_yield_mpa: float = 725.0
    flange_modulus_mpa: float = 200_000.0
    design_pressure_mpa: float = 4.0
    target_bolt_stress_frac: float = 0.55
    nut_factor_k: float = 0.18
    flange_rotation_limit_deg: float = 0.30


@dataclass(frozen=True)
class BoltedFlangeGasketResult:
    """ASME PCC-1 / EN 1591 seating, operating, relaxation, rotation & torque result."""

    gasket_name: str
    gasket_area_mm2: float
    total_bolt_area_mm2: float
    assembly_bolt_stress_mpa: float
    assembly_bolt_load_kn: float
    seating_gasket_stress_mpa: float
    hydrostatic_end_load_kn: float
    relaxed_bolt_load_kn: float
    operating_gasket_load_kn: float
    operating_gasket_stress_mpa: float
    seating_ok: bool
    crush_ok: bool
    operating_seal_ok: bool
    bolt_yield_sf: float
    flange_rotation_deg: float
    rotation_ok: bool
    tightening_torque_nm: float
    torque_passes_nm: tuple[float, float, float]
    passes_pcc1: bool
    warnings: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            'gasket_name': self.gasket_name, 'gasket_area_mm2': round(self.gasket_area_mm2, 2),
            'total_bolt_area_mm2': round(self.total_bolt_area_mm2, 2),
            'assembly_bolt_stress_mpa': round(self.assembly_bolt_stress_mpa, 2),
            'assembly_bolt_load_kn': round(self.assembly_bolt_load_kn, 2),
            'seating_gasket_stress_mpa': round(self.seating_gasket_stress_mpa, 2),
            'hydrostatic_end_load_kn': round(self.hydrostatic_end_load_kn, 2),
            'relaxed_bolt_load_kn': round(self.relaxed_bolt_load_kn, 2),
            'operating_gasket_load_kn': round(self.operating_gasket_load_kn, 2),
            'operating_gasket_stress_mpa': round(self.operating_gasket_stress_mpa, 2),
            'seating_ok': self.seating_ok, 'crush_ok': self.crush_ok,
            'operating_seal_ok': self.operating_seal_ok,
            'bolt_yield_sf': round(self.bolt_yield_sf, 3),
            'flange_rotation_deg': round(self.flange_rotation_deg, 4),
            'rotation_ok': self.rotation_ok,
            'tightening_torque_nm': round(self.tightening_torque_nm, 2),
            'torque_passes_nm': tuple(round(t, 2) for t in self.torque_passes_nm),
            'passes_pcc1': self.passes_pcc1, 'warnings': list(self.warnings),
        }


def analyze_bolted_flange_gasket(spec: BoltedFlangeGasketSpec) -> BoltedFlangeGasketResult:
    """Evaluate ASME PCC-1 / EN 1591 seating, relaxation, rotation & torque."""
    gsk = get_gasket_preset(spec.gasket)
    g_od = _pos(spec.gasket_od_mm, 'gasket_od_mm')
    g_id = _pos(spec.gasket_id_mm, 'gasket_id_mm')
    if g_od <= g_id:
        raise ValueError('gasket_od_mm must exceed gasket_id_mm.')
    bcd = _pos(spec.bolt_circle_dia_mm, 'bolt_circle_dia_mm')
    f_od = _pos(spec.flange_od_mm, 'flange_od_mm')
    if f_od <= bcd or bcd <= g_od:
        raise ValueError('Require flange_od_mm > bolt_circle_dia_mm > gasket_od_mm.')
    tf = _pos(spec.flange_thickness_mm, 'flange_thickness_mm')
    nb = _pos_int(spec.num_bolts, 'num_bolts', minimum=4)
    db = _pos(spec.bolt_nominal_dia_mm, 'bolt_nominal_dia_mm')
    ab = _pos(spec.bolt_root_area_mm2, 'bolt_root_area_mm2')
    sy_b = _pos(spec.bolt_yield_mpa, 'bolt_yield_mpa')
    e_fl = _pos(spec.flange_modulus_mpa, 'flange_modulus_mpa')
    p_mpa = _pos(spec.design_pressure_mpa, 'design_pressure_mpa', allow_zero=True)
    sb_frac = _pos(spec.target_bolt_stress_frac, 'target_bolt_stress_frac')
    if sb_frac > 0.90:
        raise ValueError(f'target_bolt_stress_frac must be <= 0.90, got {sb_frac}.')
    k_nut = _pos(spec.nut_factor_k, 'nut_factor_k')
    rot_lim = _pos(spec.flange_rotation_limit_deg, 'flange_rotation_limit_deg')

    a_g = 0.25 * math.pi * (g_od ** 2 - g_id ** 2)
    a_b_tot = nb * ab
    sb_asm = sb_frac * sy_b
    f_asm_n = sb_asm * a_b_tot
    sg_seat = f_asm_n / a_g

    # Operating state after bolt/gasket relaxation and hydrostatic end-load
    g_mean = 0.5 * (g_od + g_id)
    f_hydro_n = p_mpa * 0.25 * math.pi * (g_mean ** 2)
    f_relax_n = f_asm_n * (1.0 - gsk.relaxation_fraction)
    # Flange-bolt elastic unloading fraction (~0.75 of hydrostatic end-load unloads gasket)
    f_g_op_n = max(f_relax_n - 0.75 * f_hydro_n, 0.0)
    sg_op = f_g_op_n / a_g
    sg_req_op = max(gsk.sg_min_operating_mpa, gsk.gasket_factor_m * p_mpa)

    seating_ok = sg_seat >= gsk.sg_min_seating_mpa
    crush_ok = sg_seat <= gsk.sg_max_crush_mpa
    op_ok = sg_op >= sg_req_op
    bolt_sf = sy_b / sb_asm

    # Ring-bending flange rotation theta = M_f / (E * I_ring / R_mean)
    lever_mm = 0.5 * (bcd - g_mean)
    m_ring_n_mm = f_asm_n * lever_mm
    ring_w = 0.5 * (f_od - g_id)
    i_ring = ring_w * (tf ** 3) / 12.0
    r_mean = 0.25 * (f_od + g_id)
    theta_rad = (m_ring_n_mm * r_mean) / (2.0 * math.pi * e_fl * i_ring)
    theta_deg = math.degrees(theta_rad)
    rot_ok = theta_deg <= rot_lim

    # Per-bolt tightening torque T = K * d_b * F_bolt & PCC-1 30/60/100% pass schedule
    f_bolt_n = f_asm_n / nb
    torque_nm = k_nut * (db * 1e-3) * f_bolt_n
    passes = (0.30 * torque_nm, 0.60 * torque_nm, torque_nm)

    warnings: list[str] = []
    if not seating_ok:
        warnings.append(f'Seating stress ({sg_seat:.1f} MPa) < Sg_min_S ({gsk.sg_min_seating_mpa:.1f} MPa).')
    if not crush_ok:
        warnings.append(f'Seating stress ({sg_seat:.1f} MPa) > Sg_max ({gsk.sg_max_crush_mpa:.1f} MPa) crush limit.')
    if not op_ok:
        warnings.append(f'Operating gasket stress ({sg_op:.1f} MPa) < required ({sg_req_op:.1f} MPa).')
    if not rot_ok:
        warnings.append(f'Flange rotation ({theta_deg:.3f} deg) > PCC-1 limit ({rot_lim:.2f} deg).')

    return BoltedFlangeGasketResult(
        gasket_name=gsk.name, gasket_area_mm2=a_g, total_bolt_area_mm2=a_b_tot,
        assembly_bolt_stress_mpa=sb_asm, assembly_bolt_load_kn=f_asm_n * 1e-3,
        seating_gasket_stress_mpa=sg_seat, hydrostatic_end_load_kn=f_hydro_n * 1e-3,
        relaxed_bolt_load_kn=f_relax_n * 1e-3, operating_gasket_load_kn=f_g_op_n * 1e-3,
        operating_gasket_stress_mpa=sg_op, seating_ok=seating_ok, crush_ok=crush_ok,
        operating_seal_ok=op_ok, bolt_yield_sf=bolt_sf, flange_rotation_deg=theta_deg,
        rotation_ok=rot_ok, tightening_torque_nm=torque_nm, torque_passes_nm=passes,
        passes_pcc1=(seating_ok and crush_ok and op_ok and rot_ok), warnings=tuple(warnings),
    )


__all__ = [
    'BoltedFlangeGasketResult', 'BoltedFlangeGasketSpec', 'GASKET_PRESETS',
    'GasketPreset', 'analyze_bolted_flange_gasket', 'get_gasket_preset',
]
