"""FEM v10: Random Vibration PSD, Miles' Equation & Steinberg 3-Band Fatigue.

Pure-Python + NumPy (zero OCC/Qt/OpenGL imports). Provides:

1. :data:`PSD_PRESETS` & :func:`integrate_psd_grms` — exact log-log piecewise-linear
   ASD/PSD integration (NASA GEVS, MIL-STD-810, NAVMAT P-9492, custom profiles).
2. :func:`analyze_miles_sdof` & :func:`integrate_sdof_response_grms` — Miles'
   equation SDOF ``G_rms``, ``3-sigma`` acceleration, and dynamic displacement.
3. :func:`analyze_steinberg_3band_fatigue` — Steinberg 3-band (68.3% / 27.1% /
   4.33%) Miner's-rule random-vibration fatigue life.
4. :func:`compute_steinberg_pcb_allowable_deflection` — Steinberg allowable PCB
   ``3-sigma`` relative deflection ``Z_allow`` with strict Pint length validation.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
import math
from typing import Any, Sequence

import numpy as np

__all__ = [
    'PSD_PRESETS',
    'STEINBERG_COMPONENT_C',
    'MilesResponseResult',
    'PSDProfileResult',
    'SteinbergFatigueResult',
    'SteinbergPCBDeflectionResult',
    'analyze_miles_sdof',
    'analyze_steinberg_3band_fatigue',
    'compute_steinberg_pcb_allowable_deflection',
    'integrate_psd_grms',
    'integrate_sdof_response_grms',
    'interpolate_psd',
]

_G0_M_S2 = 9.80665

PSD_PRESETS: dict[str, tuple[tuple[float, float], ...]] = {
    'nasa_gevs_14_1grms': ((20.0, 0.026), (50.0, 0.16), (800.0, 0.16), (2000.0, 0.026)),
    'nasa_gevs_acceptance': ((20.0, 0.013), (50.0, 0.08), (800.0, 0.08), (2000.0, 0.013)),
    'mil_std_810_jet': ((15.0, 0.01), (100.0, 0.04), (1000.0, 0.04), (2000.0, 0.01)),
    'navmat_p9492': ((20.0, 0.01), (80.0, 0.04), (350.0, 0.04), (2000.0, 0.007)),
}

STEINBERG_COMPONENT_C: dict[str, float] = {
    'dip': 1.00,
    'axial': 0.75,
    'qfp': 1.26,
    'bga': 1.75,
    'lccc': 2.25,
}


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


def _req_len_mm(val: Any, name: str) -> float:
    if isinstance(val, (int, float, bool)) or not hasattr(val, 'to'):
        raise TypeError(f'{name} requires a length Quantity (e.g. 150.0 * mm), got {type(val).__name__}.')
    try:
        mag = float(val.to('mm').magnitude)
    except Exception as exc:
        raise TypeError(f'{name} must be a length Quantity: {exc}') from exc
    if not math.isfinite(mag) or mag <= 0.0:
        raise ValueError(f'{name} must be finite and > 0 mm, got {val!r}.')
    return mag


def _resolve_breakpoints(
    psd: str | Sequence[tuple[float, float]],
) -> tuple[tuple[float, float], ...]:
    if isinstance(psd, str):
        key = psd.strip().lower()
        if key not in PSD_PRESETS:
            raise ValueError(f'Unknown PSD preset {psd!r}; valid presets: {sorted(PSD_PRESETS)}.')
        return PSD_PRESETS[key]
    if not isinstance(psd, Sequence) or isinstance(psd, (bytes, bytearray)) or len(psd) < 2:
        raise ValueError('PSD breakpoints must be a sequence of at least 2 (freq_hz, g2_per_hz) pairs.')
    pts: list[tuple[float, float]] = []
    prev_f = 0.0
    for idx, pair in enumerate(psd):
        if not isinstance(pair, Sequence) or len(pair) != 2:
            raise ValueError(f'PSD breakpoint[{idx}] must be a (freq_hz, g2_per_hz) pair.')
        f_hz = _req_float(pair[0], f'psd[{idx}].freq_hz', min_val=0.0, strict_min=True)
        w_val = _req_float(pair[1], f'psd[{idx}].g2_per_hz', min_val=0.0, strict_min=True)
        if f_hz <= prev_f:
            raise ValueError(f'PSD frequencies must be strictly increasing (got {f_hz} after {prev_f}).')
        pts.append((f_hz, w_val))
        prev_f = f_hz
    return tuple(pts)


@dataclass(frozen=True)
class PSDProfileResult:
    """Integrated log-log piecewise-linear random-vibration PSD profile."""

    breakpoints: tuple[tuple[float, float], ...]
    f_min_hz: float
    f_max_hz: float
    mean_square_g2: float
    g_rms: float
    segment_slopes_db_oct: tuple[float, ...]

    def to_dict(self) -> dict[str, Any]:
        payload = asdict(self)
        payload['breakpoints'] = [list(p) for p in self.breakpoints]
        payload['segment_slopes_db_oct'] = [round(s, 4) for s in self.segment_slopes_db_oct]
        return payload


def integrate_psd_grms(psd: str | Sequence[tuple[float, float]]) -> PSDProfileResult:
    """Compute exact analytical log-log integral ``G_rms`` across PSD breakpoints."""
    pts = _resolve_breakpoints(psd)
    area_g2 = 0.0
    slopes_db: list[float] = []
    for (f1, w1), (f2, w2) in zip(pts[:-1], pts[1:]):
        m = math.log(w2 / w1) / math.log(f2 / f1)
        slopes_db.append(m * 10.0 * math.log10(2.0))
        if abs(m + 1.0) <= 1e-9:
            area_g2 += w1 * f1 * math.log(f2 / f1)
        else:
            area_g2 += (w2 * f2 - w1 * f1) / (m + 1.0)
    return PSDProfileResult(
        breakpoints=pts, f_min_hz=pts[0][0], f_max_hz=pts[-1][0],
        mean_square_g2=area_g2, g_rms=math.sqrt(max(area_g2, 0.0)),
        segment_slopes_db_oct=tuple(slopes_db),
    )


def interpolate_psd(psd: str | Sequence[tuple[float, float]], freq_hz: float) -> float:
    """Log-log interpolate PSD amplitude ``W(f)`` in ``g^2/Hz`` at ``freq_hz``."""
    pts = _resolve_breakpoints(psd)
    f = _req_float(freq_hz, 'freq_hz', min_val=0.0, strict_min=True)
    if f < pts[0][0] or f > pts[-1][0]:
        raise ValueError(f'freq_hz ({f}) outside PSD range [{pts[0][0]}, {pts[-1][0]}] Hz.')
    for (f1, w1), (f2, w2) in zip(pts[:-1], pts[1:]):
        if f1 <= f <= f2:
            if f == f1:
                return w1
            if f == f2:
                return w2
            m = math.log(w2 / w1) / math.log(f2 / f1)
            return w1 * ((f / f1) ** m)
    return pts[-1][1]


@dataclass(frozen=True)
class MilesResponseResult:
    """Miles' equation SDOF random-vibration acceleration & displacement response."""

    fn_hz: float
    q_factor: float
    damping_ratio: float
    input_psd_g2_hz: float
    g_rms_response: float
    g_3sigma_response: float
    z_rms_mm: float
    z_3sigma_mm: float

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def analyze_miles_sdof(
    fn_hz: float,
    q_factor: float,
    psd_or_w0: float | str | Sequence[tuple[float, float]],
) -> MilesResponseResult:
    """Evaluate Miles' equation SDOF ``G_rms``, ``3-sigma`` acceleration & deflection."""
    fn = _req_float(fn_hz, 'fn_hz', min_val=0.0, strict_min=True)
    q = _req_float(q_factor, 'q_factor', min_val=0.5)
    if isinstance(psd_or_w0, (int, float, np.floating, np.integer)) and not isinstance(psd_or_w0, bool):
        w0 = _req_float(psd_or_w0, 'w0_g2_hz', min_val=0.0, strict_min=True)
    else:
        w0 = interpolate_psd(psd_or_w0, fn)

    zeta = 1.0 / (2.0 * q)
    g_rms = math.sqrt(0.5 * math.pi * fn * q * w0)
    z_rms_mm = (g_rms * _G0_M_S2) / ((2.0 * math.pi * fn) ** 2) * 1000.0
    return MilesResponseResult(
        fn_hz=fn, q_factor=q, damping_ratio=zeta, input_psd_g2_hz=w0,
        g_rms_response=g_rms, g_3sigma_response=3.0 * g_rms,
        z_rms_mm=z_rms_mm, z_3sigma_mm=3.0 * z_rms_mm,
    )


def integrate_sdof_response_grms(
    fn_hz: float,
    q_factor: float,
    psd: str | Sequence[tuple[float, float]],
    n_grid: int = 2000,
) -> float:
    """Numerically integrate full SDOF transmissibility ``|H(f)|^2 * W(f)`` over PSD."""
    fn = _req_float(fn_hz, 'fn_hz', min_val=0.0, strict_min=True)
    q = _req_float(q_factor, 'q_factor', min_val=0.5)
    if isinstance(n_grid, bool) or not isinstance(n_grid, int) or n_grid < 50:
        raise ValueError(f'n_grid must be an integer >= 50, got {n_grid!r}.')
    pts = _resolve_breakpoints(psd)
    freqs = np.geomspace(pts[0][0], pts[-1][0], n_grid)
    w_vals = np.array([interpolate_psd(pts, float(f)) for f in freqs], dtype=float)
    r = freqs / fn
    two_z_r = (r / q)
    h_sq = (1.0 + two_z_r * two_z_r) / ((1.0 - r * r) ** 2 + two_z_r * two_z_r)
    area = float(np.trapezoid(h_sq * w_vals, freqs)) if hasattr(np, 'trapezoid') else float(np.trapz(h_sq * w_vals, freqs))
    return math.sqrt(max(area, 0.0))


@dataclass(frozen=True)
class SteinbergFatigueResult:
    """Steinberg 3-band Miner's-rule random-vibration fatigue life assessment."""

    fn_hz: float
    sigma_1_mpa: float
    duration_hours: float
    total_cycles: float
    damage_1sigma: float
    damage_2sigma: float
    damage_3sigma: float
    cumulative_damage: float
    predicted_life_hours: float
    safety_factor_life: float
    passes_fatigue: bool

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def analyze_steinberg_3band_fatigue(
    fn_hz: float,
    sigma_1_mpa: float,
    duration_hours: float,
    s_ref_mpa: float,
    n_ref_cycles: float = 1e7,
    basquin_slope_b: float = 6.4,
    allowable_damage: float = 1.0,
) -> SteinbergFatigueResult:
    """Compute Steinberg 3-band (68.31% / 27.10% / 4.33%) Miner's-rule fatigue damage."""
    fn = _req_float(fn_hz, 'fn_hz', min_val=0.0, strict_min=True)
    s1 = _req_float(sigma_1_mpa, 'sigma_1_mpa', min_val=0.0, strict_min=True)
    dur_hr = _req_float(duration_hours, 'duration_hours', min_val=0.0, strict_min=True)
    s_ref = _req_float(s_ref_mpa, 's_ref_mpa', min_val=0.0, strict_min=True)
    n_ref = _req_float(n_ref_cycles, 'n_ref_cycles', min_val=0.0, strict_min=True)
    b = _req_float(basquin_slope_b, 'basquin_slope_b', min_val=1.0, strict_min=True)
    d_allow = _req_float(allowable_damage, 'allowable_damage', min_val=0.0, strict_min=True)

    n_tot = fn * dur_hr * 3600.0
    d1 = (0.6831 * n_tot) / (n_ref * ((s_ref / (1.0 * s1)) ** b))
    d2 = (0.2710 * n_tot) / (n_ref * ((s_ref / (2.0 * s1)) ** b))
    d3 = (0.0433 * n_tot) / (n_ref * ((s_ref / (3.0 * s1)) ** b))
    d_tot = d1 + d2 + d3
    life_hr = dur_hr / d_tot if d_tot > 0.0 else float('inf')
    return SteinbergFatigueResult(
        fn_hz=fn, sigma_1_mpa=s1, duration_hours=dur_hr, total_cycles=n_tot,
        damage_1sigma=d1, damage_2sigma=d2, damage_3sigma=d3,
        cumulative_damage=d_tot, predicted_life_hours=life_hr,
        safety_factor_life=d_allow / d_tot if d_tot > 0.0 else float('inf'),
        passes_fatigue=d_tot <= d_allow,
    )


@dataclass(frozen=True)
class SteinbergPCBDeflectionResult:
    """Steinberg PCB 3-sigma allowable relative dynamic deflection check."""

    pcb_length_mm: float
    pcb_thickness_mm: float
    component_length_mm: float
    component_c_factor: float
    position_r_factor: float
    z_allow_3sigma_mm: float
    z_actual_3sigma_mm: float | None
    deflection_margin: float | None
    passes_deflection: bool | None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def compute_steinberg_pcb_allowable_deflection(
    pcb_length: Any,
    pcb_thickness: Any,
    component_length: Any,
    component_type: str | float = 'qfp',
    position_r_factor: float = 1.0,
    actual_z_3sigma: Any = None,
) -> SteinbergPCBDeflectionResult:
    """Compute Steinberg allowable PCB 3-sigma deflection ``Z_allow`` (Pint lengths)."""
    b_mm = _req_len_mm(pcb_length, 'pcb_length')
    h_mm = _req_len_mm(pcb_thickness, 'pcb_thickness')
    l_mm = _req_len_mm(component_length, 'component_length')
    if isinstance(component_type, str):
        key = component_type.strip().lower()
        if key not in STEINBERG_COMPONENT_C:
            raise ValueError(f'Unknown component_type {component_type!r}; valid: {sorted(STEINBERG_COMPONENT_C)}.')
        c_val = STEINBERG_COMPONENT_C[key]
    else:
        c_val = _req_float(component_type, 'component_type', min_val=0.0, strict_min=True)
    r_val = _req_float(position_r_factor, 'position_r_factor', min_val=0.0, strict_min=True)
    if r_val > 1.0:
        raise ValueError(f'position_r_factor must be in (0, 1], got {r_val}.')

    b_in, h_in, l_in = b_mm / 25.4, h_mm / 25.4, l_mm / 25.4
    z_allow_mm = (0.00022 * b_in / (c_val * h_in * r_val * math.sqrt(l_in))) * 25.4

    z_act_mm: float | None = None
    margin: float | None = None
    passes: bool | None = None
    if actual_z_3sigma is not None:
        z_act_mm = _req_len_mm(actual_z_3sigma, 'actual_z_3sigma')
        margin = z_allow_mm / z_act_mm
        passes = z_act_mm <= z_allow_mm

    return SteinbergPCBDeflectionResult(
        pcb_length_mm=b_mm, pcb_thickness_mm=h_mm, component_length_mm=l_mm,
        component_c_factor=c_val, position_r_factor=r_val, z_allow_3sigma_mm=z_allow_mm,
        z_actual_3sigma_mm=z_act_mm, deflection_margin=margin, passes_deflection=passes,
    )
