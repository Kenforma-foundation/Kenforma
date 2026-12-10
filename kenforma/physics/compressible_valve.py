"""Compressible gas flow (Isentropic/Fanno/Normal-Shock) & IEC 60534 valve Cv sizing.

Pure-Python + NumPy (zero OCC/Qt/OpenGL imports). Provides:

1. :func:`area_mach_ratio` & :func:`solve_mach_from_area_ratio` — isentropic ``A/A*``.
2. :func:`analyze_isentropic_nozzle` — converging / C-D nozzle choking & mass flow.
3. :func:`analyze_normal_shock` — Rankine-Hugoniot normal shock jump & total-pressure loss.
4. :func:`analyze_fanno_flow` — Fanno adiabatic frictional duct ``4fL*/D`` choking length.
5. :func:`size_liquid_control_valve` & :func:`size_gas_control_valve` — IEC 60534
   ``Cv``/``Kv``, choked ``dP``, flashing/cavitation indices, and gas expansion factor ``Y``.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
import math
from typing import Any

import numpy as np

__all__ = [
    'GAS_PRESETS',
    'FannoFlowResult',
    'GasSpec',
    'GasValveSizingResult',
    'IsentropicNozzleResult',
    'LiquidValveSizingResult',
    'NormalShockResult',
    'analyze_fanno_flow',
    'analyze_isentropic_nozzle',
    'analyze_normal_shock',
    'area_mach_ratio',
    'size_gas_control_valve',
    'size_liquid_control_valve',
    'solve_mach_from_area_ratio',
]

_CV_PER_KV = 1.156099


@dataclass(frozen=True)
class GasSpec:
    """Ideal-gas thermodynamic properties."""

    key: str
    gamma: float
    r_specific_j_kg_k: float
    molar_mass_g_mol: float


GAS_PRESETS: dict[str, GasSpec] = {
    'air': GasSpec('air', 1.40, 287.05, 28.97),
    'nitrogen': GasSpec('nitrogen', 1.40, 296.80, 28.01),
    'methane': GasSpec('methane', 1.31, 518.28, 16.04),
    'co2': GasSpec('co2', 1.29, 188.92, 44.01),
    'helium': GasSpec('helium', 1.66, 2077.1, 4.003),
    'steam': GasSpec('steam', 1.33, 461.52, 18.02),
}


def _resolve_gas(gas: str | GasSpec) -> GasSpec:
    if isinstance(gas, GasSpec):
        if gas.gamma <= 1.0 or gas.r_specific_j_kg_k <= 0.0:
            raise ValueError(f'Invalid GasSpec: {gas!r}.')
        return gas
    key = str(gas).strip().lower()
    if key not in GAS_PRESETS:
        raise ValueError(f'Unknown gas preset {gas!r}; valid presets: {sorted(GAS_PRESETS)}.')
    return GAS_PRESETS[key]


def _req_len_m(val: Any, name: str) -> float:
    if isinstance(val, (int, float, bool)) or not hasattr(val, 'to'):
        raise TypeError(f'{name} requires a length Quantity (e.g. 25.0 * mm), got {type(val).__name__}.')
    try:
        mag = float(val.to('m').magnitude)
    except Exception as exc:
        raise TypeError(f'{name} must be a length Quantity: {exc}') from exc
    if not math.isfinite(mag) or mag <= 0.0:
        raise ValueError(f'{name} must be finite and > 0 m, got {val!r}.')
    return mag


def _req_float(val: Any, name: str, *, min_val: float | None = None, strict_min: bool = False) -> float:
    if isinstance(val, bool) or not isinstance(val, (int, float, np.floating, np.integer)):
        raise TypeError(f'{name} must be a real number, got {type(val).__name__}.')
    f = float(val)
    if not math.isfinite(f):
        raise ValueError(f'{name} must be finite, got {val!r}.')
    if min_val is not None:
        if strict_min and f <= min_val:
            raise ValueError(f'{name} must be > {min_val}, got {f}.')
        if not strict_min and f < min_val:
            raise ValueError(f'{name} must be >= {min_val}, got {f}.')
    return f


def area_mach_ratio(mach: float, gamma: float = 1.4) -> float:
    """Isentropic area-Mach relation ``A / A*`` for ``mach > 0`` and ``gamma > 1``."""
    m = _req_float(mach, 'mach', min_val=0.0, strict_min=True)
    g = _req_float(gamma, 'gamma', min_val=1.0, strict_min=True)
    term = (2.0 / (g + 1.0)) * (1.0 + 0.5 * (g - 1.0) * m * m)
    return (1.0 / m) * (term ** ((g + 1.0) / (2.0 * (g - 1.0))))


def solve_mach_from_area_ratio(area_ratio: float, gamma: float = 1.4, *, supersonic: bool = False) -> float:
    """Invert isentropic ``A/A* >= 1`` for subsonic or supersonic Mach number."""
    ar = _req_float(area_ratio, 'area_ratio', min_val=1.0)
    g = _req_float(gamma, 'gamma', min_val=1.0, strict_min=True)
    if abs(ar - 1.0) <= 1e-12:
        return 1.0
    if supersonic:
        lo, hi = 1.0, 2.0
        while area_mach_ratio(hi, g) < ar:
            hi *= 2.0
        for _ in range(80):
            mid = 0.5 * (lo + hi)
            if area_mach_ratio(mid, g) < ar:
                lo = mid
            else:
                hi = mid
        return 0.5 * (lo + hi)
    lo, hi = 1e-6, 1.0
    for _ in range(80):
        mid = 0.5 * (lo + hi)
        if area_mach_ratio(mid, g) > ar:
            lo = mid
        else:
            hi = mid
    return 0.5 * (lo + hi)


@dataclass(frozen=True)
class IsentropicNozzleResult:
    """Isentropic converging or converging-diverging nozzle performance."""

    gas: str
    throat_diameter_mm: float
    throat_area_mm2: float
    p0_kpa: float
    t0_k: float
    p_back_kpa: float
    critical_pressure_ratio: float
    is_choked: bool
    throat_mach: float
    mass_flow_kg_s: float
    exit_area_ratio: float
    design_supersonic_exit_mach: float | None
    design_supersonic_exit_pressure_kpa: float | None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def analyze_isentropic_nozzle(
    throat_diameter: Any,
    p0_kpa: float,
    t0_k: float,
    p_back_kpa: float,
    exit_diameter: Any = None,
    gas: str | GasSpec = 'air',
    discharge_coeff: float = 1.0,
) -> IsentropicNozzleResult:
    """Evaluate isentropic nozzle choking, mass flow, and optional C-D exit Mach."""
    gs = _resolve_gas(gas)
    d_t = _req_len_m(throat_diameter, 'throat_diameter')
    p0 = _req_float(p0_kpa, 'p0_kpa', min_val=0.0, strict_min=True)
    t0 = _req_float(t0_k, 't0_k', min_val=0.0, strict_min=True)
    pb = _req_float(p_back_kpa, 'p_back_kpa', min_val=0.0, strict_min=True)
    cd = _req_float(discharge_coeff, 'discharge_coeff', min_val=0.0, strict_min=True)
    if pb >= p0:
        raise ValueError(f'p_back_kpa ({pb}) must be strictly less than p0_kpa ({p0}).')
    if cd > 1.0:
        raise ValueError(f'discharge_coeff must be in (0, 1], got {cd}.')

    g, r_sp = gs.gamma, gs.r_specific_j_kg_k
    a_t = 0.25 * math.pi * d_t * d_t
    p_crit_ratio = (2.0 / (g + 1.0)) ** (g / (g - 1.0))
    choked = (pb / p0) <= p_crit_ratio

    if choked:
        m_t = 1.0
        mdot = cd * (p0 * 1e3 * a_t / math.sqrt(t0)) * math.sqrt(g / r_sp) * (
            (2.0 / (g + 1.0)) ** ((g + 1.0) / (2.0 * (g - 1.0)))
        )
    else:
        m_t = math.sqrt((2.0 / (g - 1.0)) * ((p0 / pb) ** ((g - 1.0) / g) - 1.0))
        t_t = t0 / (1.0 + 0.5 * (g - 1.0) * m_t * m_t)
        rho_t = (pb * 1e3) / (r_sp * t_t)
        v_t = m_t * math.sqrt(g * r_sp * t_t)
        mdot = cd * rho_t * a_t * v_t

    ar_exit = 1.0
    m_sup: float | None = None
    p_sup: float | None = None
    if exit_diameter is not None:
        d_e = _req_len_m(exit_diameter, 'exit_diameter')
        if d_e < d_t - 1e-12:
            raise ValueError(f'exit_diameter ({d_e} m) must be >= throat_diameter ({d_t} m).')
        ar_exit = (d_e / d_t) ** 2
        if ar_exit > 1.0 + 1e-9:
            m_sup = solve_mach_from_area_ratio(ar_exit, g, supersonic=True)
            p_sup = p0 / ((1.0 + 0.5 * (g - 1.0) * m_sup * m_sup) ** (g / (g - 1.0)))

    return IsentropicNozzleResult(
        gas=gs.key, throat_diameter_mm=d_t * 1e3, throat_area_mm2=a_t * 1e6,
        p0_kpa=p0, t0_k=t0, p_back_kpa=pb, critical_pressure_ratio=p_crit_ratio,
        is_choked=choked, throat_mach=m_t, mass_flow_kg_s=mdot,
        exit_area_ratio=ar_exit, design_supersonic_exit_mach=m_sup,
        design_supersonic_exit_pressure_kpa=p_sup,
    )


@dataclass(frozen=True)
class NormalShockResult:
    """Rankine-Hugoniot normal shock jump relations."""

    m1: float
    m2: float
    gamma: float
    p2_over_p1: float
    t2_over_t1: float
    rho2_over_rho1: float
    p02_over_p01: float
    entropy_rise_over_r: float

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def analyze_normal_shock(m1: float, gamma: float = 1.4) -> NormalShockResult:
    """Compute exact normal-shock Mach, static jump ratios, and total-pressure loss."""
    mach1 = _req_float(m1, 'm1', min_val=1.0)
    g = _req_float(gamma, 'gamma', min_val=1.0, strict_min=True)
    m1_sq = mach1 * mach1
    m2 = math.sqrt((1.0 + 0.5 * (g - 1.0) * m1_sq) / (g * m1_sq - 0.5 * (g - 1.0)))
    p2_p1 = 1.0 + (2.0 * g / (g + 1.0)) * (m1_sq - 1.0)
    rho2_rho1 = ((g + 1.0) * m1_sq) / (2.0 + (g - 1.0) * m1_sq)
    t2_t1 = p2_p1 / rho2_rho1
    p02_p01 = (rho2_rho1 ** (g / (g - 1.0))) * ((1.0 / p2_p1) ** (1.0 / (g - 1.0)))
    ds_r = -math.log(max(p02_p01, 1e-300))
    return NormalShockResult(mach1, m2, g, p2_p1, t2_t1, rho2_rho1, p02_p01, ds_r)


@dataclass(frozen=True)
class FannoFlowResult:
    """Fanno adiabatic frictional duct flow parameters and choking length."""

    mach: float
    gamma: float
    diameter_mm: float
    friction_factor: float
    fanno_4fL_star_over_D: float
    choking_length_m: float
    p_over_p_star: float
    t_over_t_star: float
    p0_over_p0_star: float

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def analyze_fanno_flow(
    mach: float,
    diameter: Any,
    friction_factor: float,
    gamma: float = 1.4,
) -> FannoFlowResult:
    """Compute Fanno ``4fL*/D``, choking length ``L*``, and sonic property ratios."""
    m = _req_float(mach, 'mach', min_val=0.0, strict_min=True)
    d_m = _req_len_m(diameter, 'diameter')
    f = _req_float(friction_factor, 'friction_factor', min_val=0.0, strict_min=True)
    g = _req_float(gamma, 'gamma', min_val=1.0, strict_min=True)

    m_sq = m * m
    denom = 2.0 + (g - 1.0) * m_sq
    fanno_param = (1.0 - m_sq) / (g * m_sq) + ((g + 1.0) / (2.0 * g)) * math.log(((g + 1.0) * m_sq) / denom)
    l_star = fanno_param * d_m / (4.0 * f)
    t_tstar = (g + 1.0) / denom
    p_pstar = (1.0 / m) * math.sqrt(t_tstar)
    p0_p0star = (1.0 / m) * ((denom / (g + 1.0)) ** ((g + 1.0) / (2.0 * (g - 1.0))))
    return FannoFlowResult(m, g, d_m * 1e3, f, fanno_param, l_star, p_pstar, t_tstar, p0_p0star)


@dataclass(frozen=True)
class LiquidValveSizingResult:
    """IEC 60534 liquid control-valve Cv/Kv and cavitation/flashing audit."""

    flow_rate_m3_hr: float
    p1_kpa: float
    p2_kpa: float
    dp_kpa: float
    dp_choked_kpa: float
    dp_effective_kpa: float
    ff_factor: float
    cavitation_index_sigma: float
    is_choked: bool
    is_flashing: bool
    regime: str
    kv_m3_hr: float
    cv_gpm: float

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def size_liquid_control_valve(
    flow_rate_m3_hr: float,
    p1_kpa: float,
    p2_kpa: float,
    pv_kpa: float,
    pc_kpa: float = 22064.0,
    specific_gravity: float = 1.0,
    fl: float = 0.85,
) -> LiquidValveSizingResult:
    """Size a liquid control valve per IEC 60534-2-1 with flashing & cavitation checks."""
    q = _req_float(flow_rate_m3_hr, 'flow_rate_m3_hr', min_val=0.0, strict_min=True)
    p1 = _req_float(p1_kpa, 'p1_kpa', min_val=0.0, strict_min=True)
    p2 = _req_float(p2_kpa, 'p2_kpa', min_val=0.0, strict_min=True)
    pv = _req_float(pv_kpa, 'pv_kpa', min_val=0.0)
    pc = _req_float(pc_kpa, 'pc_kpa', min_val=0.0, strict_min=True)
    gf = _req_float(specific_gravity, 'specific_gravity', min_val=0.0, strict_min=True)
    fl_v = _req_float(fl, 'fl', min_val=0.0, strict_min=True)
    if p2 >= p1:
        raise ValueError(f'p2_kpa ({p2}) must be strictly less than p1_kpa ({p1}).')
    if pv >= pc:
        raise ValueError(f'pv_kpa ({pv}) must be < pc_kpa ({pc}).')
    if fl_v > 1.0:
        raise ValueError(f'fl must be in (0, 1], got {fl_v}.')

    ff = 0.96 - 0.28 * math.sqrt(pv / pc)
    if p1 <= ff * pv:
        raise ValueError(f'Inlet pressure p1 ({p1} kPa) must exceed F_F * pv ({ff * pv:.3f} kPa).')
    dp = p1 - p2
    dp_choked = (fl_v * fl_v) * (p1 - ff * pv)
    is_choked = dp >= dp_choked
    is_flashing = p2 <= pv
    dp_eff = min(dp, dp_choked)
    sigma = (p1 - pv) / dp

    if is_flashing:
        regime = 'flashing'
    elif is_choked:
        regime = 'cavitating_choked'
    elif sigma < (1.0 / (fl_v * fl_v)):
        regime = 'incipient_cavitation'
    else:
        regime = 'non_cavitating'

    kv = q * math.sqrt(gf / (dp_eff / 100.0))
    return LiquidValveSizingResult(
        q, p1, p2, dp, dp_choked, dp_eff, ff, sigma, is_choked, is_flashing, regime, kv, kv * _CV_PER_KV
    )


@dataclass(frozen=True)
class GasValveSizingResult:
    """IEC 60534 compressible gas control-valve Cv/Kv and expansion factor Y."""

    gas: str
    mass_flow_kg_hr: float
    p1_kpa: float
    p2_kpa: float
    t1_k: float
    pressure_drop_ratio_x: float
    choked_ratio_x_choked: float
    expansion_factor_y: float
    is_choked: bool
    inlet_density_kg_m3: float
    kv_m3_hr: float
    cv_gpm: float

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def size_gas_control_valve(
    mass_flow_kg_hr: float,
    p1_kpa: float,
    p2_kpa: float,
    t1_k: float,
    gas: str | GasSpec = 'air',
    xt: float = 0.72,
    z_factor: float = 1.0,
) -> GasValveSizingResult:
    """Size a compressible gas control valve per IEC 60534-2-1."""
    gs = _resolve_gas(gas)
    w_hr = _req_float(mass_flow_kg_hr, 'mass_flow_kg_hr', min_val=0.0, strict_min=True)
    p1 = _req_float(p1_kpa, 'p1_kpa', min_val=0.0, strict_min=True)
    p2 = _req_float(p2_kpa, 'p2_kpa', min_val=0.0, strict_min=True)
    t1 = _req_float(t1_k, 't1_k', min_val=0.0, strict_min=True)
    xt_v = _req_float(xt, 'xt', min_val=0.0, strict_min=True)
    z = _req_float(z_factor, 'z_factor', min_val=0.0, strict_min=True)
    if p2 >= p1:
        raise ValueError(f'p2_kpa ({p2}) must be strictly less than p1_kpa ({p1}).')
    if xt_v > 1.0:
        raise ValueError(f'xt must be in (0, 1], got {xt_v}.')

    f_gamma = gs.gamma / 1.4
    x = (p1 - p2) / p1
    x_choked = f_gamma * xt_v
    is_choked = x >= x_choked
    x_eff = min(x, x_choked)
    y_exp = 1.0 - x_eff / (3.0 * x_choked)
    rho1 = (p1 * 1e3) / (z * gs.r_specific_j_kg_k * t1)
    p1_bar = p1 / 100.0
    cv = w_hr / (27.3 * y_exp * math.sqrt(x_eff * p1_bar * rho1))
    kv = cv / _CV_PER_KV
    return GasValveSizingResult(
        gs.key, w_hr, p1, p2, t1, x, x_choked, y_exp, is_choked, rho1, kv, cv
    )
