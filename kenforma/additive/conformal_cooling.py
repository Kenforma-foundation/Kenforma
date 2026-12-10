"""Additive v8: Conformal-Cooling Mold-Insert Thermal & Curved-Channel Pressure Drop.

Pure-Python engineering module (zero OCC, PyQt6, or OpenGL imports) providing:
1. :func:`analyze_curved_cooling_channel` — Dean-number curved-channel Nusselt
   enhancement, Ito curved-pipe Darcy friction pressure drop, and pumping power.
2. :func:`compare_conformal_vs_straight_cooling` — 1D Fourier slab cooling time
   with Carslaw-Jaeger pitch/depth conduction shape factor, effective mold wall
   temperature, surface temperature uniformity delta, and cycle-time reduction %.
"""

from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Any

from pint import Quantity

__all__ = [
    'POLYMER_THERMAL_PRESETS',
    'MOLD_STEEL_PRESETS',
    'CoolingChannelSpec',
    'CurvedChannelResult',
    'MoldCoolingSpec',
    'MoldCoolingComparisonResult',
    'analyze_curved_cooling_channel',
    'compare_conformal_vs_straight_cooling',
]

# polymer -> (alpha_mm2_s, melt_temp_c, eject_temp_c, density_kg_m3, cp_j_kg_k)
POLYMER_THERMAL_PRESETS: dict[str, tuple[float, float, float, float, float]] = {
    'ABS': (0.11, 230.0, 85.0, 1050.0, 1900.0),
    'PP': (0.095, 220.0, 80.0, 905.0, 2100.0),
    'PC': (0.125, 295.0, 115.0, 1200.0, 1750.0),
    'PA66': (0.115, 285.0, 110.0, 1140.0, 2200.0),
    'POM': (0.135, 205.0, 100.0, 1410.0, 2000.0),
    'PEEK': (0.15, 385.0, 180.0, 1310.0, 1800.0),
}

# mold steel -> thermal conductivity k [W/(m*K)]
MOLD_STEEL_PRESETS: dict[str, float] = {
    'maraging_18ni300': 21.0,
    'H13': 24.5,
    'P20': 29.0,
    'BeCu': 115.0,
}


def _req_len_mm(val: Any, name: str) -> float:
    if not isinstance(val, Quantity):
        raise TypeError(f'{name} must be a length Quantity (e.g. 6.0 * mm), got {type(val).__name__}.')
    if not val.check('[length]'):
        raise TypeError(f'{name} must have [length] dimensionality, got {val.dimensionality}.')
    out = float(val.to('mm').magnitude)
    if not math.isfinite(out) or out <= 0.0:
        raise ValueError(f'{name} must be finite and > 0, got {out!r}.')
    return out


def _req_num(val: Any, name: str, *, allow_zero: bool = False) -> float:
    if isinstance(val, bool) or not isinstance(val, (int, float)):
        raise TypeError(f'{name} must be a real number, got {type(val).__name__}.')
    out = float(val)
    if not math.isfinite(out) or (out < 0.0 if allow_zero else out <= 0.0):
        bound = '>= 0' if allow_zero else '> 0'
        raise ValueError(f'{name} must be finite and {bound}, got {val!r}.')
    return out


def _to_rounded_dict(obj: Any, digits: int = 6) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for k, v in obj.__dict__.items():
        if isinstance(v, float):
            out[k] = round(v, digits)
        elif hasattr(v, 'to_dict'):
            out[k] = v.to_dict()
        else:
            out[k] = v
    return out


# ---------------------------------------------------------------------------
# 1. Curved-Channel Dean-Number Heat Transfer & Ito Pressure Drop
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class CoolingChannelSpec:
    """Straight or curved conformal cooling channel hydraulic & thermal parameters."""

    channel_diameter: Any
    channel_length: Any
    flow_rate_lpm: float
    bend_radius: Any = None
    coolant_temp_c: float = 25.0
    coolant_density_kg_m3: float = 997.0
    coolant_viscosity_pa_s: float = 0.00089
    coolant_k_w_mk: float = 0.607
    coolant_cp_j_kg_k: float = 4182.0

    def __post_init__(self) -> None:
        d = _req_len_mm(self.channel_diameter, 'channel_diameter')
        _req_len_mm(self.channel_length, 'channel_length')
        _req_num(self.flow_rate_lpm, 'flow_rate_lpm')
        if self.bend_radius is not None:
            r_b = _req_len_mm(self.bend_radius, 'bend_radius')
            if r_b <= 0.5 * d:
                raise ValueError(f'bend_radius ({r_b} mm) must exceed channel radius ({0.5 * d} mm).')
        _req_num(self.coolant_temp_c, 'coolant_temp_c', allow_zero=True)
        _req_num(self.coolant_density_kg_m3, 'coolant_density_kg_m3')
        _req_num(self.coolant_viscosity_pa_s, 'coolant_viscosity_pa_s')
        _req_num(self.coolant_k_w_mk, 'coolant_k_w_mk')
        _req_num(self.coolant_cp_j_kg_k, 'coolant_cp_j_kg_k')


@dataclass(frozen=True)
class CurvedChannelResult:
    """Hydraulics, Dean number, Nusselt enhancement, and Ito pressure drop report."""

    velocity_m_s: float
    reynolds_number: float
    prandtl_number: float
    flow_regime: str
    curvature_ratio: float
    dean_number: float
    nusselt_straight: float
    nusselt_curved: float
    nusselt_enhancement_ratio: float
    htc_w_m2k: float
    friction_factor_straight: float
    friction_factor_curved: float
    pressure_drop_kpa: float
    pressure_drop_penalty_ratio: float
    pumping_power_w: float

    def to_dict(self) -> dict[str, Any]:
        return _to_rounded_dict(self)


def analyze_curved_cooling_channel(spec: CoolingChannelSpec) -> CurvedChannelResult:
    """Compute Dean-number Nusselt enhancement & Ito curved-pipe pressure drop."""
    if not isinstance(spec, CoolingChannelSpec):
        raise TypeError(f'spec must be CoolingChannelSpec, got {type(spec).__name__}.')

    d_m = _req_len_mm(spec.channel_diameter, 'channel_diameter') * 1e-3
    l_m = _req_len_mm(spec.channel_length, 'channel_length') * 1e-3
    q_m3_s = float(spec.flow_rate_lpm) / 60000.0
    rho = float(spec.coolant_density_kg_m3)
    mu = float(spec.coolant_viscosity_pa_s)
    k_c = float(spec.coolant_k_w_mk)
    cp_c = float(spec.coolant_cp_j_kg_k)

    area = 0.25 * math.pi * d_m * d_m
    vel = q_m3_s / area
    re = (rho * vel * d_m) / mu
    pr = (cp_c * mu) / k_c

    delta = 0.0 if spec.bend_radius is None else (d_m / (2.0 * _req_len_mm(spec.bend_radius, 'bend_radius') * 1e-3))
    dean = re * math.sqrt(delta)

    if re < 2300.0:
        regime = 'laminar'
        nu_s = 3.66
        f_s = 64.0 / max(re, 1e-9)
        if delta > 0.0 and dean > 11.6:
            nu_c = max(nu_s, 0.70 * (dean ** 0.5) * (pr ** (1.0 / 3.0)))
            f_c = f_s * (1.0 + 0.033 * (math.log10(dean) ** 4))
        else:
            nu_c = nu_s
            f_c = f_s
    else:
        regime = 'turbulent'
        nu_s = 0.023 * (re ** 0.8) * (pr ** 0.4)
        f_s = 0.3164 / (re ** 0.25)
        if delta > 0.0:
            # Seban-McLaughlin Nusselt enhancement & Ito curved-pipe turbulent friction
            nu_c = nu_s * (1.0 + 3.54 * delta)
            f_c = max(f_s, 0.304 * (re ** -0.25) + 0.029 * math.sqrt(delta))
        else:
            nu_c = nu_s
            f_c = f_s

    htc = (nu_c * k_c) / d_m
    dp_pa = f_c * (l_m / d_m) * 0.5 * rho * vel * vel
    return CurvedChannelResult(
        velocity_m_s=vel, reynolds_number=re, prandtl_number=pr, flow_regime=regime,
        curvature_ratio=delta, dean_number=dean,
        nusselt_straight=nu_s, nusselt_curved=nu_c,
        nusselt_enhancement_ratio=nu_c / nu_s, htc_w_m2k=htc,
        friction_factor_straight=f_s, friction_factor_curved=f_c,
        pressure_drop_kpa=dp_pa / 1000.0, pressure_drop_penalty_ratio=f_c / f_s,
        pumping_power_w=dp_pa * q_m3_s,
    )


# ---------------------------------------------------------------------------
# 2. Conformal vs Straight-Drilled Mold-Insert Cooling Comparison
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class MoldCoolingSpec:
    """Parameters comparing conformal LPBF cooling vs straight-drilled cooling."""

    polymer: str
    part_wall_thickness: Any
    mold_steel: str
    channel_diameter: Any
    channel_length: Any
    conformal_pitch: Any
    conformal_depth: Any
    conformal_bend_radius: Any
    straight_pitch: Any
    straight_depth: Any
    flow_rate_lpm: float
    coolant_temp_c: float = 25.0

    def __post_init__(self) -> None:
        if self.polymer not in POLYMER_THERMAL_PRESETS:
            raise ValueError(f'Unknown polymer {self.polymer!r}; choose from {tuple(POLYMER_THERMAL_PRESETS.keys())}.')
        if self.mold_steel not in MOLD_STEEL_PRESETS:
            raise ValueError(f'Unknown mold_steel {self.mold_steel!r}; choose from {tuple(MOLD_STEEL_PRESETS.keys())}.')
        _req_len_mm(self.part_wall_thickness, 'part_wall_thickness')
        d = _req_len_mm(self.channel_diameter, 'channel_diameter')
        _req_len_mm(self.channel_length, 'channel_length')
        for nm, val in (
            ('conformal_pitch', self.conformal_pitch),
            ('conformal_depth', self.conformal_depth),
            ('straight_pitch', self.straight_pitch),
            ('straight_depth', self.straight_depth),
        ):
            v = _req_len_mm(val, nm)
            if v <= d:
                raise ValueError(f'{nm} ({v} mm) must exceed channel_diameter ({d} mm).')
        _req_len_mm(self.conformal_bend_radius, 'conformal_bend_radius')
        _req_num(self.flow_rate_lpm, 'flow_rate_lpm')
        _req_num(self.coolant_temp_c, 'coolant_temp_c', allow_zero=True)


@dataclass(frozen=True)
class MoldCoolingComparisonResult:
    """Cycle-time reduction, mold surface uniformity, and pressure-drop trade-off."""

    polymer: str
    mold_steel: str
    conformal_channel: CurvedChannelResult
    straight_channel: CurvedChannelResult
    straight_cooling_time_s: float
    conformal_cooling_time_s: float
    cooling_time_reduction_pct: float
    straight_mold_wall_temp_c: float
    conformal_mold_wall_temp_c: float
    straight_temp_nonuniformity_c: float
    conformal_temp_nonuniformity_c: float
    uniformity_improvement_pct: float

    def to_dict(self) -> dict[str, Any]:
        return _to_rounded_dict(self)


def _eval_mold_branch(
    polymer_props: tuple[float, float, float, float, float],
    k_mold: float,
    wall_mm: float,
    d_mm: float,
    pitch_mm: float,
    depth_mm: float,
    htc_w_m2k: float,
    t_cool: float,
) -> tuple[float, float, float]:
    """Return (cooling_time_s, effective_mold_wall_temp_c, surface_temp_ripple_c)."""
    alpha_mm2_s, t_melt, t_eject, rho_p, cp_p = polymer_props
    # Carslaw-Jaeger conduction shape factor per unit channel length for row of pipes
    arg = (2.0 * pitch_mm / (math.pi * d_mm)) * math.sinh(2.0 * math.pi * depth_mm / pitch_mm)
    s_shape = (2.0 * math.pi) / math.log(max(arg, 1.05))
    # Area-normalized mold thermal resistance R'' [m^2*K/W] over pitch width
    p_m = pitch_mm * 1e-3
    d_m = d_mm * 1e-3
    r_cond = p_m / (k_mold * s_shape)
    r_conv = p_m / (math.pi * d_m * htc_w_m2k)
    r_total = r_cond + r_conv

    # Iterate 3 times to couple polymer heat flux and effective mold surface temperature
    t_mold = t_cool + 10.0
    t_cool_s = 10.0
    q_flux = 0.0
    for _ in range(4):
        t_mold = min(t_mold, t_eject - 5.0)
        ratio = (4.0 / math.pi) * (t_melt - t_mold) / (t_eject - t_mold)
        t_cool_s = ((wall_mm * wall_mm) / (math.pi * math.pi * alpha_mm2_s)) * math.log(max(ratio, 1.05))
        # Half-wall heat extracted per unit surface area [J/m^2] divided by cooling time [s]
        q_flux = (rho_p * cp_p * (0.5 * wall_mm * 1e-3) * (t_melt - t_eject)) / max(t_cool_s, 0.1)
        t_mold = t_cool + q_flux * r_total

    # Surface temperature non-uniformity ripple scales with q_flux * pitch / (2*pi*k_mold) * (pitch/depth)
    ripple_c = (q_flux * p_m / (2.0 * math.pi * k_mold)) * (pitch_mm / depth_mm)
    return t_cool_s, t_mold, ripple_c


def compare_conformal_vs_straight_cooling(spec: MoldCoolingSpec) -> MoldCoolingComparisonResult:
    """Compare conformal LPBF cooling vs straight-drilled cooling for an injection mold."""
    if not isinstance(spec, MoldCoolingSpec):
        raise TypeError(f'spec must be MoldCoolingSpec, got {type(spec).__name__}.')

    poly = POLYMER_THERMAL_PRESETS[spec.polymer]
    k_mold = MOLD_STEEL_PRESETS[spec.mold_steel]
    wall_mm = _req_len_mm(spec.part_wall_thickness, 'part_wall_thickness')
    d_mm = _req_len_mm(spec.channel_diameter, 'channel_diameter')

    conf_ch = analyze_curved_cooling_channel(CoolingChannelSpec(
        spec.channel_diameter, spec.channel_length, spec.flow_rate_lpm,
        bend_radius=spec.conformal_bend_radius, coolant_temp_c=spec.coolant_temp_c,
    ))
    str_ch = analyze_curved_cooling_channel(CoolingChannelSpec(
        spec.channel_diameter, spec.channel_length, spec.flow_rate_lpm,
        bend_radius=None, coolant_temp_c=spec.coolant_temp_c,
    ))

    t_conf, tw_conf, rip_conf = _eval_mold_branch(
        poly, k_mold, wall_mm, d_mm,
        _req_len_mm(spec.conformal_pitch, 'conformal_pitch'),
        _req_len_mm(spec.conformal_depth, 'conformal_depth'),
        conf_ch.htc_w_m2k, float(spec.coolant_temp_c),
    )
    t_str, tw_str, rip_str = _eval_mold_branch(
        poly, k_mold, wall_mm, d_mm,
        _req_len_mm(spec.straight_pitch, 'straight_pitch'),
        _req_len_mm(spec.straight_depth, 'straight_depth'),
        str_ch.htc_w_m2k, float(spec.coolant_temp_c),
    )

    red_pct = 100.0 * (t_str - t_conf) / max(t_str, 1e-9)
    unif_pct = 100.0 * (rip_str - rip_conf) / max(rip_str, 1e-9)
    return MoldCoolingComparisonResult(
        polymer=spec.polymer, mold_steel=spec.mold_steel,
        conformal_channel=conf_ch, straight_channel=str_ch,
        straight_cooling_time_s=t_str, conformal_cooling_time_s=t_conf,
        cooling_time_reduction_pct=red_pct,
        straight_mold_wall_temp_c=tw_str, conformal_mold_wall_temp_c=tw_conf,
        straight_temp_nonuniformity_c=rip_str, conformal_temp_nonuniformity_c=rip_conf,
        uniformity_improvement_pct=unif_pct,
    )
