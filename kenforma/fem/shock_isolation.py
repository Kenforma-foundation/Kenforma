"""FEM v15: Shock Response Spectrum (SRS) & Half-Sine/Pyroshock Isolation Mounts.

Pure-Python + NumPy (zero OCC/Qt/OpenGL imports). Provides:

1. :func:`compute_classical_shock_srs` — damped & undamped Shock Response
   Spectrum (amplification factor ``A_max / A_0`` & dynamic sway deflection)
   for ``half_sine``, ``sawtooth`` (terminal-peak), and ``versed_sine`` pulses.
2. :func:`size_shock_isolator_mount` — elastomer / wire-rope shock isolator
   mount sizing (``f_n``, static sag, transmitted peak G, dynamic sway space &
   clearance audit with strict Pint length validation).
3. :func:`evaluate_srs_isolation_curve` — MIL-STD-810 pyroshock / SRS damped
   SDOF transmissibility attenuation curve.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
import math
from typing import Any, Sequence

import numpy as np

__all__ = [
    'ClassicalShockSRSResult',
    'SRSIsolationResult',
    'ShockIsolatorResult',
    'ShockIsolatorSpec',
    'compute_classical_shock_srs',
    'evaluate_srs_isolation_curve',
    'size_shock_isolator_mount',
]

_G0_M_S2 = 9.80665
_VALID_PULSES = ('half_sine', 'sawtooth', 'versed_sine')


def _req_len_mm(val: Any, name: str) -> float:
    if isinstance(val, (int, float, bool)) or not hasattr(val, 'to'):
        raise TypeError(f'{name} requires a length Quantity (e.g. 15.0 * mm), got {type(val).__name__}.')
    try:
        mag = float(val.to('mm').magnitude)
    except Exception as exc:
        raise TypeError(f'{name} must be a length Quantity: {exc}') from exc
    if not math.isfinite(mag) or mag <= 0.0:
        raise ValueError(f'{name} must be finite and > 0 mm, got {val!r}.')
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


def _pulse_accel(pulse_shape: str, t: float, tau: float) -> float:
    """Normalized base acceleration u_b''(t) / A0 for t in [0, tau]."""
    if t < 0.0 or t > tau:
        return 0.0
    u = t / tau
    if pulse_shape == 'half_sine':
        return math.sin(math.pi * u)
    if pulse_shape == 'sawtooth':
        return u
    return 0.5 * (1.0 - math.cos(2.0 * math.pi * u))


def _solve_sdof_pulse_vec(
    pulse_shape: str,
    peak_g: float,
    tau_s: float,
    freqs_hz: np.ndarray,
    zeta: float,
    n_pulse_steps: int = 160,
) -> tuple[np.ndarray, np.ndarray]:
    """Vectorized RK4 primary + exact damped free-vibration residual SDOF shock response.

    Returns ``(max_abs_accel_g, max_rel_disp_mm)`` arrays matching ``freqs_hz``.
    """
    wn = 2.0 * math.pi * freqs_hz
    wn2 = wn * wn
    c_wn = 2.0 * zeta * wn
    a0_m_s2 = peak_g * _G0_M_S2

    z = np.zeros_like(wn)
    v = np.zeros_like(wn)
    max_a = np.zeros_like(wn)
    max_z = np.zeros_like(wn)

    # Choose enough substeps so even highest frequency has >= 24 steps per period during pulse
    max_cycles = float(np.max(freqs_hz)) * tau_s
    steps = max(n_pulse_steps, int(math.ceil(max_cycles * 28.0)))
    steps = min(steps, 4000)
    dt = tau_s / steps

    for i in range(steps):
        t0 = i * dt
        u0 = a0_m_s2 * _pulse_accel(pulse_shape, t0, tau_s)
        um = a0_m_s2 * _pulse_accel(pulse_shape, t0 + 0.5 * dt, tau_s)
        u1 = a0_m_s2 * _pulse_accel(pulse_shape, t0 + dt, tau_s)

        k1_z = v
        k1_v = -c_wn * v - wn2 * z - u0
        k2_z = v + 0.5 * dt * k1_v
        k2_v = -c_wn * (v + 0.5 * dt * k1_v) - wn2 * (z + 0.5 * dt * k1_z) - um
        k3_z = v + 0.5 * dt * k2_v
        k3_v = -c_wn * (v + 0.5 * dt * k2_v) - wn2 * (z + 0.5 * dt * k2_z) - um
        k4_z = v + dt * k3_v
        k4_v = -c_wn * (v + dt * k3_v) - wn2 * (z + dt * k3_z) - u1

        z = z + (dt / 6.0) * (k1_z + 2.0 * k2_z + 2.0 * k3_z + k4_z)
        v = v + (dt / 6.0) * (k1_v + 2.0 * k2_v + 2.0 * k3_v + k4_v)

        abs_a = np.abs(-(c_wn * v + wn2 * z))
        max_a = np.maximum(max_a, abs_a)
        max_z = np.maximum(max_z, np.abs(z))

    # Exact closed-form damped free-vibration residual over one full damped period
    wd = wn * math.sqrt(max(1.0 - zeta * zeta, 1e-12))
    c1 = z
    c2 = (v + zeta * wn * z) / wd
    phase_grid = np.linspace(0.0, 2.0 * math.pi, 65)[:, None]
    t_res = phase_grid / wd[None, :]
    decay = np.exp(-zeta * wn[None, :] * t_res)
    cos_p = np.cos(phase_grid)
    sin_p = np.sin(phase_grid)
    z_res = decay * (c1[None, :] * cos_p + c2[None, :] * sin_p)
    v_res = decay * (
        (-zeta * wn[None, :] * c1[None, :] + wd[None, :] * c2[None, :]) * cos_p
        + (-zeta * wn[None, :] * c2[None, :] - wd[None, :] * c1[None, :]) * sin_p
    )
    a_res = np.abs(-(c_wn[None, :] * v_res + wn2[None, :] * z_res))
    max_a = np.maximum(max_a, np.max(a_res, axis=0))
    max_z = np.maximum(max_z, np.max(np.abs(z_res), axis=0))
    return max_a / _G0_M_S2, max_z * 1000.0


@dataclass(frozen=True)
class ClassicalShockSRSResult:
    """Shock Response Spectrum for a classical half-sine, sawtooth, or versed-sine pulse."""

    pulse_shape: str
    peak_accel_g: float
    duration_ms: float
    damping_ratio: float
    freqs_hz: tuple[float, ...]
    freq_duration_products: tuple[float, ...]
    amplification_factors: tuple[float, ...]
    srs_accel_g: tuple[float, ...]
    srs_rel_disp_mm: tuple[float, ...]
    max_amplification: float
    peak_srs_g: float

    def to_dict(self) -> dict[str, Any]:
        payload = asdict(self)
        payload['freqs_hz'] = [round(v, 3) for v in self.freqs_hz]
        payload['freq_duration_products'] = [round(v, 4) for v in self.freq_duration_products]
        payload['amplification_factors'] = [round(v, 4) for v in self.amplification_factors]
        payload['srs_accel_g'] = [round(v, 4) for v in self.srs_accel_g]
        payload['srs_rel_disp_mm'] = [round(v, 4) for v in self.srs_rel_disp_mm]
        return payload


def compute_classical_shock_srs(
    pulse_shape: str,
    peak_accel_g: float,
    duration_ms: float,
    freqs_hz: Sequence[float] | None = None,
    *,
    damping_ratio: float = 0.05,
) -> ClassicalShockSRSResult:
    """Compute classical shock SRS amplification ``A_max/A_0`` and sway deflection."""
    shape = str(pulse_shape).strip().lower()
    if shape not in _VALID_PULSES:
        raise ValueError(f'pulse_shape must be one of {_VALID_PULSES}, got {pulse_shape!r}.')
    a0 = _req_float(peak_accel_g, 'peak_accel_g', min_val=0.0, strict_min=True)
    dur_ms = _req_float(duration_ms, 'duration_ms', min_val=0.0, strict_min=True)
    zeta = _req_float(damping_ratio, 'damping_ratio', min_val=0.0)
    if zeta >= 1.0:
        raise ValueError(f'damping_ratio must be in [0, 1), got {zeta}.')

    tau_s = dur_ms * 1e-3
    if freqs_hz is None:
        f_arr = np.geomspace(0.05 / tau_s, 10.0 / tau_s, 41)
    else:
        if len(freqs_hz) == 0:
            raise ValueError('freqs_hz must be non-empty.')
        f_arr = np.array([_req_float(f, 'freqs_hz[]', min_val=0.0, strict_min=True) for f in freqs_hz], dtype=float)

    srs_g, disp_mm = _solve_sdof_pulse_vec(shape, a0, tau_s, f_arr, zeta)
    amps = srs_g / a0
    return ClassicalShockSRSResult(
        pulse_shape=shape, peak_accel_g=a0, duration_ms=dur_ms, damping_ratio=zeta,
        freqs_hz=tuple(float(v) for v in f_arr),
        freq_duration_products=tuple(float(v * tau_s) for v in f_arr),
        amplification_factors=tuple(float(v) for v in amps),
        srs_accel_g=tuple(float(v) for v in srs_g),
        srs_rel_disp_mm=tuple(float(v) for v in disp_mm),
        max_amplification=float(np.max(amps)),
        peak_srs_g=float(np.max(srs_g)),
    )


@dataclass(frozen=True)
class ShockIsolatorSpec:
    """Elastomer / wire-rope shock-isolator mount specification (Pint sway space)."""

    payload_mass_kg: float
    n_isolators: int
    isolator_stiffness_n_mm: float
    damping_ratio: float
    shock_peak_g: float
    shock_duration_ms: float
    max_allowable_g: float
    available_sway_space: Any
    pulse_shape: str = 'half_sine'


@dataclass(frozen=True)
class ShockIsolatorResult:
    """Shock-isolator natural frequency, transmitted G, sway deflection & pass audit."""

    natural_freq_hz: float
    static_sag_mm: float
    freq_duration_product: float
    shock_amplification: float
    transmitted_peak_g: float
    dynamic_deflection_mm: float
    total_deflection_mm: float
    available_sway_space_mm: float
    sway_clearance_margin_mm: float
    accel_ok: bool
    sway_ok: bool
    passes_design: bool

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def size_shock_isolator_mount(spec: ShockIsolatorSpec) -> ShockIsolatorResult:
    """Size shock isolator mounts for transmitted G attenuation and sway-space clearance."""
    mass = _req_float(spec.payload_mass_kg, 'payload_mass_kg', min_val=0.0, strict_min=True)
    if isinstance(spec.n_isolators, bool) or not isinstance(spec.n_isolators, int) or spec.n_isolators < 1:
        raise ValueError(f'n_isolators must be an integer >= 1, got {spec.n_isolators!r}.')
    k_iso_n_mm = _req_float(spec.isolator_stiffness_n_mm, 'isolator_stiffness_n_mm', min_val=0.0, strict_min=True)
    zeta = _req_float(spec.damping_ratio, 'damping_ratio', min_val=0.0)
    if zeta >= 1.0:
        raise ValueError(f'damping_ratio must be in [0, 1), got {zeta}.')
    a0 = _req_float(spec.shock_peak_g, 'shock_peak_g', min_val=0.0, strict_min=True)
    dur_ms = _req_float(spec.shock_duration_ms, 'shock_duration_ms', min_val=0.0, strict_min=True)
    max_g = _req_float(spec.max_allowable_g, 'max_allowable_g', min_val=0.0, strict_min=True)
    sway_mm = _req_len_mm(spec.available_sway_space, 'available_sway_space')

    k_tot_n_m = spec.n_isolators * k_iso_n_mm * 1000.0
    fn_hz = math.sqrt(k_tot_n_m / mass) / (2.0 * math.pi)
    static_sag_mm = (mass * _G0_M_S2 / k_tot_n_m) * 1000.0

    srs = compute_classical_shock_srs(spec.pulse_shape, a0, dur_ms, freqs_hz=[fn_hz], damping_ratio=zeta)
    trans_g = srs.srs_accel_g[0]
    dyn_mm = srs.srs_rel_disp_mm[0]
    tot_mm = static_sag_mm + dyn_mm
    margin_mm = sway_mm - tot_mm
    accel_ok = trans_g <= max_g
    sway_ok = tot_mm <= sway_mm

    return ShockIsolatorResult(
        natural_freq_hz=fn_hz, static_sag_mm=static_sag_mm,
        freq_duration_product=fn_hz * dur_ms * 1e-3,
        shock_amplification=trans_g / a0, transmitted_peak_g=trans_g,
        dynamic_deflection_mm=dyn_mm, total_deflection_mm=tot_mm,
        available_sway_space_mm=sway_mm, sway_clearance_margin_mm=margin_mm,
        accel_ok=accel_ok, sway_ok=sway_ok, passes_design=(accel_ok and sway_ok),
    )


@dataclass(frozen=True)
class SRSIsolationResult:
    """Damped MIL-STD-810 SRS transmissibility attenuation summary."""

    isolator_fn_hz: float
    damping_ratio: float
    freqs_hz: tuple[float, ...]
    input_srs_g: tuple[float, ...]
    transmissibility: tuple[float, ...]
    output_srs_g: tuple[float, ...]
    peak_input_g: float
    peak_output_g: float
    high_freq_attenuation_db: float

    def to_dict(self) -> dict[str, Any]:
        payload = asdict(self)
        payload['freqs_hz'] = [round(v, 3) for v in self.freqs_hz]
        payload['input_srs_g'] = [round(v, 3) for v in self.input_srs_g]
        payload['transmissibility'] = [round(v, 4) for v in self.transmissibility]
        payload['output_srs_g'] = [round(v, 3) for v in self.output_srs_g]
        return payload


def evaluate_srs_isolation_curve(
    isolator_fn_hz: float,
    damping_ratio: float,
    input_srs_points: Sequence[tuple[float, float]],
) -> SRSIsolationResult:
    """Apply damped SDOF transmissibility ``T(f)`` across a MIL-STD-810 / pyroshock SRS."""
    fn = _req_float(isolator_fn_hz, 'isolator_fn_hz', min_val=0.0, strict_min=True)
    zeta = _req_float(damping_ratio, 'damping_ratio', min_val=0.0)
    if zeta >= 1.0:
        raise ValueError(f'damping_ratio must be in [0, 1), got {zeta}.')
    if len(input_srs_points) < 2:
        raise ValueError('input_srs_points must contain at least 2 (freq_hz, srs_g) pairs.')

    freqs = np.array([_req_float(p[0], 'freq_hz', min_val=0.0, strict_min=True) for p in input_srs_points], dtype=float)
    in_g = np.array([_req_float(p[1], 'srs_g', min_val=0.0, strict_min=True) for p in input_srs_points], dtype=float)
    r = freqs / fn
    two_z_r = 2.0 * zeta * r
    trans = np.sqrt((1.0 + two_z_r * two_z_r) / ((1.0 - r * r) ** 2 + two_z_r * two_z_r))
    out_g = in_g * trans
    hf_atten_db = -20.0 * math.log10(max(float(trans[-1]), 1e-12))

    return SRSIsolationResult(
        isolator_fn_hz=fn, damping_ratio=zeta,
        freqs_hz=tuple(float(v) for v in freqs),
        input_srs_g=tuple(float(v) for v in in_g),
        transmissibility=tuple(float(v) for v in trans),
        output_srs_g=tuple(float(v) for v in out_g),
        peak_input_g=float(np.max(in_g)),
        peak_output_g=float(np.max(out_g)),
        high_freq_attenuation_db=hf_atten_db,
    )
