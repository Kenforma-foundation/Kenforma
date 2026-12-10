"""Tolerance v7: Differential Thermal-Expansion Stack-Up & Operating-Envelope Clearance.

Pure-Python module (zero OCC, PyQt6, or OpenGL imports) providing:
1. :func:`analyze_thermal_stackup` — multi-material dimensional chain evaluated
   across ``(T_min, T_ref, T_max)`` with worst-case and RSS gap/interference at
   cold soak, reference, and hot soak plus governing thermal corners.
2. :func:`analyze_cylindrical_thermal_fit` — shaft-in-housing diametral
   clearance/interference shift across the operating temperature envelope.
3. :func:`analyze_thermal_bolt_preload` — clamped steel-bolt / aluminum-flange
   differential thermal preload change, cold separation, and hot proof-load checks.
"""

from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Any, Sequence

from pint import Quantity

__all__ = [
    'MATERIAL_CTE_PRESETS',
    'ThermalContributor',
    'ThermalCornerResult',
    'ThermalStackupResult',
    'CylindricalThermalFitResult',
    'ThermalBoltPreloadResult',
    'analyze_thermal_stackup',
    'analyze_cylindrical_thermal_fit',
    'analyze_thermal_bolt_preload',
]

# Standard engineering material presets: name -> (cte_ppm_per_k, elastic_modulus_gpa)
MATERIAL_CTE_PRESETS: dict[str, tuple[float, float]] = {
    'steel_4140': (12.2, 205.0),
    'stainless_304': (17.3, 193.0),
    'aluminum_6061': (23.6, 68.9),
    'titanium_ti64': (8.6, 114.0),
    'copper_c110': (17.0, 117.0),
    'invar_36': (1.2, 141.0),
    'brass_c360': (20.5, 97.0),
    'peek': (47.0, 3.6),
    'cf_epoxy': (-0.5, 135.0),
}


def _req_len_mm(val: Any, name: str, *, allow_zero: bool = False) -> float:
    if not isinstance(val, Quantity):
        raise TypeError(f'{name} must be a length Quantity (e.g. 50.0 * mm), got {type(val).__name__}.')
    if not val.check('[length]'):
        raise TypeError(f'{name} must have [length] dimensionality, got {val.dimensionality}.')
    out = float(val.to('mm').magnitude)
    if not math.isfinite(out) or (out < 0.0 if allow_zero else out <= 0.0):
        bound = '>= 0' if allow_zero else '> 0'
        raise ValueError(f'{name} must be finite and {bound}, got {out!r}.')
    return out


def _req_num(val: Any, name: str, *, positive: bool = False) -> float:
    if isinstance(val, bool) or not isinstance(val, (int, float)):
        raise TypeError(f'{name} must be a real number, got {type(val).__name__}.')
    out = float(val)
    if not math.isfinite(out) or (positive and out <= 0.0):
        raise ValueError(f'{name} must be finite' + (' and > 0' if positive else '') + f', got {val!r}.')
    return out


def _validate_envelope(t_min_c: float, t_ref_c: float, t_max_c: float) -> tuple[float, float, float]:
    t_lo = _req_num(t_min_c, 't_min_c')
    t_ref = _req_num(t_ref_c, 't_ref_c')
    t_hi = _req_num(t_max_c, 't_max_c')
    if not (t_lo <= t_ref <= t_hi) or t_lo >= t_hi:
        raise ValueError(f'Temperature envelope must satisfy t_min_c <= t_ref_c <= t_max_c and t_min_c < t_max_c, got ({t_lo}, {t_ref}, {t_hi}).')
    return t_lo, t_ref, t_hi


def _rounded(obj: Any, digits: int = 6) -> dict[str, Any]:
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
# 1. Multi-Material Differential Thermal-Expansion Stack-Up
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class ThermalContributor:
    """One material-tagged dimensional contributor in a thermal stack-up chain."""

    name: str
    nominal: Any
    half_tol: Any
    cte_ppm_per_k: float
    sensitivity: float = 1.0

    def __post_init__(self) -> None:
        if not isinstance(self.name, str) or not self.name.strip():
            raise ValueError('name must be a non-empty string.')
        _req_len_mm(self.nominal, 'nominal', allow_zero=True)
        _req_len_mm(self.half_tol, 'half_tol', allow_zero=True)
        _req_num(self.cte_ppm_per_k, 'cte_ppm_per_k')
        s = _req_num(self.sensitivity, 'sensitivity')
        if s == 0.0:
            raise ValueError('sensitivity must be non-zero.')

    @property
    def nominal_mm(self) -> float:
        return _req_len_mm(self.nominal, 'nominal', allow_zero=True)

    @property
    def half_tol_mm(self) -> float:
        return _req_len_mm(self.half_tol, 'half_tol', allow_zero=True)


@dataclass(frozen=True)
class ThermalCornerResult:
    """Gap / clearance evaluation at a single operating temperature."""

    label: str
    temp_c: float
    delta_t_k: float
    nominal_gap_mm: float
    wc_min_gap_mm: float
    wc_max_gap_mm: float
    rss_min_gap_mm: float
    rss_max_gap_mm: float

    def to_dict(self) -> dict[str, Any]:
        return _rounded(self)


@dataclass(frozen=True)
class ThermalStackupResult:
    """Envelope thermal stack-up report across cold soak, reference, and hot soak."""

    cold_soak: ThermalCornerResult
    reference: ThermalCornerResult
    hot_soak: ThermalCornerResult
    min_clearance_corner: str
    max_clearance_corner: str
    overall_wc_min_gap_mm: float
    overall_wc_max_gap_mm: float
    overall_rss_min_gap_mm: float
    overall_rss_max_gap_mm: float
    thermal_drift_cold_mm: float
    thermal_drift_hot_mm: float
    wc_interference_risk: bool
    rss_interference_risk: bool

    def to_dict(self) -> dict[str, Any]:
        return _rounded(self)


def _eval_corner(
    items: list[ThermalContributor], label: str, temp_c: float, t_ref_c: float
) -> ThermalCornerResult:
    dt = temp_c - t_ref_c
    nom = 0.0
    wc = 0.0
    rss_sq = 0.0
    for c in items:
        scale = 1.0 + (float(c.cte_ppm_per_k) * 1e-6 * dt)
        s = float(c.sensitivity)
        nom += s * c.nominal_mm * scale
        tol_t = abs(s) * c.half_tol_mm * scale
        wc += tol_t
        rss_sq += tol_t * tol_t
    rss = math.sqrt(rss_sq)
    return ThermalCornerResult(
        label=label, temp_c=temp_c, delta_t_k=dt, nominal_gap_mm=nom,
        wc_min_gap_mm=nom - wc, wc_max_gap_mm=nom + wc,
        rss_min_gap_mm=nom - rss, rss_max_gap_mm=nom + rss,
    )


def analyze_thermal_stackup(
    contributors: Sequence[ThermalContributor],
    *,
    t_min_c: float = -40.0,
    t_ref_c: float = 20.0,
    t_max_c: float = 120.0,
) -> ThermalStackupResult:
    """Evaluate a multi-material dimensional chain across ``(t_min_c, t_ref_c, t_max_c)``."""
    items = list(contributors)
    if not items or not all(isinstance(c, ThermalContributor) for c in items):
        raise ValueError('contributors must be a non-empty sequence of ThermalContributor.')
    t_lo, t_ref, t_hi = _validate_envelope(t_min_c, t_ref_c, t_max_c)

    cold = _eval_corner(items, 'cold_soak', t_lo, t_ref)
    ref = _eval_corner(items, 'reference', t_ref, t_ref)
    hot = _eval_corner(items, 'hot_soak', t_hi, t_ref)
    corners = (cold, ref, hot)

    min_c = min(corners, key=lambda r: r.wc_min_gap_mm)
    max_c = max(corners, key=lambda r: r.wc_max_gap_mm)
    overall_wc_min = min_c.wc_min_gap_mm
    overall_wc_max = max_c.wc_max_gap_mm
    overall_rss_min = min(r.rss_min_gap_mm for r in corners)
    overall_rss_max = max(r.rss_max_gap_mm for r in corners)
    return ThermalStackupResult(
        cold_soak=cold, reference=ref, hot_soak=hot,
        min_clearance_corner=min_c.label, max_clearance_corner=max_c.label,
        overall_wc_min_gap_mm=overall_wc_min, overall_wc_max_gap_mm=overall_wc_max,
        overall_rss_min_gap_mm=overall_rss_min, overall_rss_max_gap_mm=overall_rss_max,
        thermal_drift_cold_mm=cold.nominal_gap_mm - ref.nominal_gap_mm,
        thermal_drift_hot_mm=hot.nominal_gap_mm - ref.nominal_gap_mm,
        wc_interference_risk=bool(overall_wc_min < 0.0),
        rss_interference_risk=bool(overall_rss_min < 0.0),
    )


# ---------------------------------------------------------------------------
# 2. Cylindrical Shaft-in-Housing Diametral Thermal Fit Shift
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class CylindricalThermalFitResult:
    """Diametral clearance/interference shift for a shaft-in-housing fit."""

    nominal_clearance_ref_mm: float
    nominal_clearance_cold_mm: float
    nominal_clearance_hot_mm: float
    diametral_shift_cold_mm: float
    diametral_shift_hot_mm: float
    wc_min_clearance_cold_mm: float
    wc_max_clearance_cold_mm: float
    wc_min_clearance_hot_mm: float
    wc_max_clearance_hot_mm: float
    interference_at_cold: bool
    interference_at_hot: bool

    def to_dict(self) -> dict[str, Any]:
        return _rounded(self)


def analyze_cylindrical_thermal_fit(
    housing_bore_nom: Any,
    housing_bore_tol: Any,
    housing_cte_ppm_per_k: float,
    shaft_od_nom: Any,
    shaft_od_tol: Any,
    shaft_cte_ppm_per_k: float,
    *,
    t_min_c: float = -40.0,
    t_ref_c: float = 20.0,
    t_max_c: float = 120.0,
) -> CylindricalThermalFitResult:
    """Compute cylindrical shaft-in-housing diametral clearance shift over temperature."""
    chain = [
        ThermalContributor('housing_bore', housing_bore_nom, housing_bore_tol, housing_cte_ppm_per_k, sensitivity=1.0),
        ThermalContributor('shaft_od', shaft_od_nom, shaft_od_tol, shaft_cte_ppm_per_k, sensitivity=-1.0),
    ]
    res = analyze_thermal_stackup(chain, t_min_c=t_min_c, t_ref_c=t_ref_c, t_max_c=t_max_c)
    return CylindricalThermalFitResult(
        nominal_clearance_ref_mm=res.reference.nominal_gap_mm,
        nominal_clearance_cold_mm=res.cold_soak.nominal_gap_mm,
        nominal_clearance_hot_mm=res.hot_soak.nominal_gap_mm,
        diametral_shift_cold_mm=res.thermal_drift_cold_mm,
        diametral_shift_hot_mm=res.thermal_drift_hot_mm,
        wc_min_clearance_cold_mm=res.cold_soak.wc_min_gap_mm,
        wc_max_clearance_cold_mm=res.cold_soak.wc_max_gap_mm,
        wc_min_clearance_hot_mm=res.hot_soak.wc_min_gap_mm,
        wc_max_clearance_hot_mm=res.hot_soak.wc_max_gap_mm,
        interference_at_cold=bool(res.cold_soak.wc_min_gap_mm < 0.0),
        interference_at_hot=bool(res.hot_soak.wc_min_gap_mm < 0.0),
    )


# ---------------------------------------------------------------------------
# 3. Clamped Bolt / Flange Differential Thermal Preload Change
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class ThermalBoltPreloadResult:
    """Thermal preload change for a clamped bolt/flange joint across temperature."""

    bolt_stiffness_n_per_mm: float
    flange_stiffness_n_per_mm: float
    effective_stiffness_n_per_mm: float
    initial_preload_n: float
    preload_cold_n: float
    preload_hot_n: float
    delta_preload_cold_n: float
    delta_preload_hot_n: float
    max_bolt_stress_mpa: float
    separation_risk: bool
    proof_exceeded: bool

    def to_dict(self) -> dict[str, Any]:
        return _rounded(self)


def analyze_thermal_bolt_preload(
    grip_length: Any,
    bolt_diameter: Any,
    flange_effective_area_mm2: float,
    initial_preload_n: float,
    *,
    bolt_cte_ppm_per_k: float = 12.2,
    flange_cte_ppm_per_k: float = 23.6,
    bolt_modulus_gpa: float = 205.0,
    flange_modulus_gpa: float = 68.9,
    bolt_proof_strength_mpa: float = 650.0,
    t_min_c: float = -40.0,
    t_ref_c: float = 20.0,
    t_max_c: float = 120.0,
) -> ThermalBoltPreloadResult:
    """Compute differential thermal preload change in a bolted dissimilar-material joint."""
    l_grip = _req_len_mm(grip_length, 'grip_length')
    d_bolt = _req_len_mm(bolt_diameter, 'bolt_diameter')
    a_flange = _req_num(flange_effective_area_mm2, 'flange_effective_area_mm2', positive=True)
    f_0 = _req_num(initial_preload_n, 'initial_preload_n', positive=True)
    a_b_cte = _req_num(bolt_cte_ppm_per_k, 'bolt_cte_ppm_per_k')
    a_f_cte = _req_num(flange_cte_ppm_per_k, 'flange_cte_ppm_per_k')
    e_bolt = _req_num(bolt_modulus_gpa, 'bolt_modulus_gpa', positive=True) * 1000.0
    e_flange = _req_num(flange_modulus_gpa, 'flange_modulus_gpa', positive=True) * 1000.0
    s_proof = _req_num(bolt_proof_strength_mpa, 'bolt_proof_strength_mpa', positive=True)
    t_lo, t_ref, t_hi = _validate_envelope(t_min_c, t_ref_c, t_max_c)

    a_bolt = 0.25 * math.pi * d_bolt * d_bolt
    k_b = (e_bolt * a_bolt) / l_grip
    k_m = (e_flange * a_flange) / l_grip
    k_eff = (k_b * k_m) / (k_b + k_m)

    d_alpha = (a_f_cte - a_b_cte) * 1e-6
    df_cold = k_eff * l_grip * d_alpha * (t_lo - t_ref)
    df_hot = k_eff * l_grip * d_alpha * (t_hi - t_ref)
    f_cold = f_0 + df_cold
    f_hot = f_0 + df_hot
    max_stress = max(f_0, f_cold, f_hot) / a_bolt

    return ThermalBoltPreloadResult(
        bolt_stiffness_n_per_mm=k_b, flange_stiffness_n_per_mm=k_m,
        effective_stiffness_n_per_mm=k_eff, initial_preload_n=f_0,
        preload_cold_n=f_cold, preload_hot_n=f_hot,
        delta_preload_cold_n=df_cold, delta_preload_hot_n=df_hot,
        max_bolt_stress_mpa=max_stress,
        separation_risk=bool(min(f_cold, f_hot) <= 0.0),
        proof_exceeded=bool(max_stress >= s_proof),
    )
