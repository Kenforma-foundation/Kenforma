"""Hydraulic Manifold Orifice Flow, Cavitation, Water-Hammer & Burst Engine.

Pure-Python hydraulic manifold sizing engine covering:
- Sharp-edged orifice flow rate & velocity, Thoma cavitation index ``sigma``
  vs critical incipient cavitation limit.
- Joukowsky water-hammer surge pressure ``dP = rho * a * dv`` with pipe/block
  elastic wave speed ``a``.
- Cross-drilled gallery wall-ligament burst safety factor (thick-wall Lamé).
- Polytropic gas-charged bladder accumulator sizing for surge attenuation.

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


@dataclass(frozen=True)
class HydraulicManifoldSpec:
    """Hydraulic manifold block, orifice, cross-drill & surge specification."""

    inlet_pressure_mpa: float
    outlet_pressure_mpa: float
    orifice_diameter_mm: float
    gallery_diameter_mm: float
    min_cross_drill_wall_mm: float
    block_yield_mpa: float = 276.0
    block_uts_mpa: float = 310.0
    block_modulus_mpa: float = 69_000.0
    oil_density_kg_m3: float = 870.0
    oil_bulk_modulus_mpa: float = 1500.0
    oil_vapor_pressure_mpa: float = 0.005
    discharge_coeff_cd: float = 0.62
    cavitation_sigma_crit: float = 0.60
    accumulator_burst_volume_l: float = 0.25
    accumulator_polytropic_n: float = 1.4


@dataclass(frozen=True)
class HydraulicManifoldResult:
    """Manifold orifice flow, cavitation, Joukowsky surge, burst & accumulator result."""

    orifice_dp_mpa: float
    orifice_flow_lpm: float
    orifice_jet_velocity_m_s: float
    gallery_velocity_m_s: float
    cavitation_sigma: float
    cavitation_ok: bool
    wave_speed_m_s: float
    joukowsky_spike_mpa: float
    peak_surge_pressure_mpa: float
    cross_drill_hoop_stress_mpa: float
    wall_yield_sf: float
    wall_burst_sf: float
    wall_burst_ok: bool
    accumulator_gas_volume_l: float
    passes_design: bool
    warnings: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            'orifice_dp_mpa': round(self.orifice_dp_mpa, 4),
            'orifice_flow_lpm': round(self.orifice_flow_lpm, 3),
            'orifice_jet_velocity_m_s': round(self.orifice_jet_velocity_m_s, 3),
            'gallery_velocity_m_s': round(self.gallery_velocity_m_s, 3),
            'cavitation_sigma': round(self.cavitation_sigma, 4),
            'cavitation_ok': self.cavitation_ok,
            'wave_speed_m_s': round(self.wave_speed_m_s, 2),
            'joukowsky_spike_mpa': round(self.joukowsky_spike_mpa, 3),
            'peak_surge_pressure_mpa': round(self.peak_surge_pressure_mpa, 3),
            'cross_drill_hoop_stress_mpa': round(self.cross_drill_hoop_stress_mpa, 2),
            'wall_yield_sf': round(self.wall_yield_sf, 3),
            'wall_burst_sf': round(self.wall_burst_sf, 3),
            'wall_burst_ok': self.wall_burst_ok,
            'accumulator_gas_volume_l': round(self.accumulator_gas_volume_l, 4),
            'passes_design': self.passes_design, 'warnings': list(self.warnings),
        }


def analyze_hydraulic_manifold(spec: HydraulicManifoldSpec) -> HydraulicManifoldResult:
    """Evaluate manifold orifice flow, cavitation, Joukowsky spike & cross-drill burst."""
    p1 = _pos(spec.inlet_pressure_mpa, 'inlet_pressure_mpa')
    p2 = _pos(spec.outlet_pressure_mpa, 'outlet_pressure_mpa', allow_zero=True)
    if p1 <= p2:
        raise ValueError(f'inlet_pressure_mpa ({p1}) must exceed outlet_pressure_mpa ({p2}).')
    d_orif = _pos(spec.orifice_diameter_mm, 'orifice_diameter_mm')
    d_gal = _pos(spec.gallery_diameter_mm, 'gallery_diameter_mm')
    wall = _pos(spec.min_cross_drill_wall_mm, 'min_cross_drill_wall_mm')
    sy = _pos(spec.block_yield_mpa, 'block_yield_mpa')
    su = _pos(spec.block_uts_mpa, 'block_uts_mpa')
    e_blk = _pos(spec.block_modulus_mpa, 'block_modulus_mpa')
    rho = _pos(spec.oil_density_kg_m3, 'oil_density_kg_m3')
    k_oil = _pos(spec.oil_bulk_modulus_mpa, 'oil_bulk_modulus_mpa')
    pv = _pos(spec.oil_vapor_pressure_mpa, 'oil_vapor_pressure_mpa', allow_zero=True)
    cd = _pos(spec.discharge_coeff_cd, 'discharge_coeff_cd')
    sig_crit = _pos(spec.cavitation_sigma_crit, 'cavitation_sigma_crit')
    v_burst = _pos(spec.accumulator_burst_volume_l, 'accumulator_burst_volume_l')
    n_poly = _pos(spec.accumulator_polytropic_n, 'accumulator_polytropic_n')

    # Orifice flow & cavitation index sigma = (P2 - Pv) / (P1 - P2)
    dp_mpa = p1 - p2
    dp_pa = dp_mpa * 1e6
    a_orif_m2 = 0.25 * math.pi * ((d_orif * 1e-3) ** 2)
    q_m3_s = cd * a_orif_m2 * math.sqrt(2.0 * dp_pa / rho)
    q_lpm = q_m3_s * 60_000.0
    v_jet = q_m3_s / a_orif_m2
    a_gal_m2 = 0.25 * math.pi * ((d_gal * 1e-3) ** 2)
    v_gal = q_m3_s / a_gal_m2

    sigma = (p2 - pv) / dp_mpa
    cav_ok = sigma >= sig_crit

    # Effective wave speed & Joukowsky water-hammer pressure spike
    k_eff_pa = (k_oil * 1e6) / (1.0 + (k_oil / e_blk) * (d_gal / wall))
    a_wave = math.sqrt(k_eff_pa / rho)
    dp_jouk_mpa = (rho * a_wave * v_gal) * 1e-6
    p_peak_mpa = p1 + dp_jouk_mpa

    # Cross-drill wall-ligament thick-wall Lamé hoop stress at peak surge pressure
    ri = 0.5 * d_gal
    ro = ri + wall
    k_lame = (ro ** 2 + ri ** 2) / (ro ** 2 - ri ** 2)
    hoop_mpa = p_peak_mpa * k_lame
    sf_yield = sy / hoop_mpa
    sf_burst = su / hoop_mpa
    wall_ok = sf_yield >= 1.5 and sf_burst >= 2.5

    # Polytropic bladder accumulator gas volume V0 for surge absorption
    p_pre = 0.90 * p1
    p_max_acc = 1.10 * p1
    denom = (p_pre / p1) ** (1.0 / n_poly) - (p_pre / p_max_acc) ** (1.0 / n_poly)
    v0_l = v_burst / max(denom, 1e-6)

    warnings: list[str] = []
    if not cav_ok:
        warnings.append(f'Cavitation risk: sigma ({sigma:.2f}) < critical ({sig_crit:.2f}); raise backpressure.')
    if not wall_ok:
        warnings.append(f'Cross-drill wall margin low (yield SF={sf_yield:.2f}, burst SF={sf_burst:.2f}).')

    return HydraulicManifoldResult(
        orifice_dp_mpa=dp_mpa, orifice_flow_lpm=q_lpm, orifice_jet_velocity_m_s=v_jet,
        gallery_velocity_m_s=v_gal, cavitation_sigma=sigma, cavitation_ok=cav_ok,
        wave_speed_m_s=a_wave, joukowsky_spike_mpa=dp_jouk_mpa,
        peak_surge_pressure_mpa=p_peak_mpa, cross_drill_hoop_stress_mpa=hoop_mpa,
        wall_yield_sf=sf_yield, wall_burst_sf=sf_burst, wall_burst_ok=wall_ok,
        accumulator_gas_volume_l=v0_l, passes_design=(cav_ok and wall_ok),
        warnings=tuple(warnings),
    )


__all__ = [
    'HydraulicManifoldResult', 'HydraulicManifoldSpec', 'analyze_hydraulic_manifold',
]
