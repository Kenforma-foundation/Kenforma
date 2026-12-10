"""Physics: PMSM Electric Motor Electro-Thermal Drive-Cycle Simulator.

Pure-Python + NumPy (zero OCC/Qt/OpenGL imports). Provides:

1. :data:`INSULATION_CLASS_LIMIT_C` — NEMA/IEC Class B (130 C), F (155 C),
   and H (180 C) winding temperature limits.
2. :func:`analyze_steady_state_point` — temperature-dependent copper
   (``3 * I^2 * R(T)``) + iron (hysteresis + eddy-current) losses and exact
   2-node steady-state winding/housing temperatures (with thermal-runaway check).
3. :func:`compute_continuous_derating_curve` — speed-dependent continuous
   torque & power derating curve respecting insulation class limits.
4. :func:`simulate_motor_drive_cycle` — RK4 transient integration of the
   coupled 2-node thermal network (winding <-> housing <-> ambient/coolant)
   over arbitrary multi-segment torque/RPM drive cycles.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
import math
from typing import Any, Sequence

import numpy as np

__all__ = [
    'INSULATION_CLASS_LIMIT_C',
    'ContinuousDeratingResult',
    'DriveCycleResult',
    'DriveCycleSegment',
    'MotorSteadyStateResult',
    'PMSMMotorSpec',
    'analyze_steady_state_point',
    'compute_continuous_derating_curve',
    'simulate_motor_drive_cycle',
]

_ALPHA_COPPER_PER_K = 0.00393

INSULATION_CLASS_LIMIT_C: dict[str, float] = {
    'B': 130.0,
    'F': 155.0,
    'H': 180.0,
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


@dataclass(frozen=True)
class PMSMMotorSpec:
    """3-phase PMSM electro-thermal 2-node lumped parameter specification."""

    torque_constant_kt_nm_per_a: float
    phase_resistance_20c_ohm: float
    pole_pairs: int
    kh_hysteresis_w_per_hz: float
    ke_eddy_w_per_hz2: float
    r_th_winding_to_housing_k_w: float
    r_th_housing_to_ambient_k_w: float
    c_th_winding_j_k: float
    c_th_housing_j_k: float
    ambient_temp_c: float = 40.0
    insulation_class: str = 'F'


def _validate_motor(spec: PMSMMotorSpec) -> tuple[float, float, int, float, float, float, float, float, float, float, float]:
    kt = _req_float(spec.torque_constant_kt_nm_per_a, 'torque_constant_kt_nm_per_a', min_val=0.0, strict_min=True)
    r20 = _req_float(spec.phase_resistance_20c_ohm, 'phase_resistance_20c_ohm', min_val=0.0, strict_min=True)
    if isinstance(spec.pole_pairs, bool) or not isinstance(spec.pole_pairs, int) or spec.pole_pairs < 1:
        raise ValueError(f'pole_pairs must be an integer >= 1, got {spec.pole_pairs!r}.')
    kh = _req_float(spec.kh_hysteresis_w_per_hz, 'kh_hysteresis_w_per_hz', min_val=0.0)
    ke = _req_float(spec.ke_eddy_w_per_hz2, 'ke_eddy_w_per_hz2', min_val=0.0)
    r_wh = _req_float(spec.r_th_winding_to_housing_k_w, 'r_th_winding_to_housing_k_w', min_val=0.0, strict_min=True)
    r_ha = _req_float(spec.r_th_housing_to_ambient_k_w, 'r_th_housing_to_ambient_k_w', min_val=0.0, strict_min=True)
    c_w = _req_float(spec.c_th_winding_j_k, 'c_th_winding_j_k', min_val=0.0, strict_min=True)
    c_h = _req_float(spec.c_th_housing_j_k, 'c_th_housing_j_k', min_val=0.0, strict_min=True)
    t_amb = _req_float(spec.ambient_temp_c, 'ambient_temp_c', min_val=-60.0)
    cls_key = str(spec.insulation_class).strip().upper()
    if cls_key not in INSULATION_CLASS_LIMIT_C:
        raise ValueError(f'Unknown insulation_class {spec.insulation_class!r}; valid: {sorted(INSULATION_CLASS_LIMIT_C)}.')
    t_lim = INSULATION_CLASS_LIMIT_C[cls_key]
    if t_amb >= t_lim:
        raise ValueError(f'ambient_temp_c ({t_amb} C) must be < insulation limit ({t_lim} C).')
    return kt, r20, spec.pole_pairs, kh, ke, r_wh, r_ha, c_w, c_h, t_amb, t_lim


def _losses_at_temp(
    torque_nm: float, rpm: float, tw_c: float, kt: float, r20: float, pole_pairs: int, kh: float, ke: float
) -> tuple[float, float, float]:
    i_rms = abs(torque_nm) / kt
    r_tw = r20 * max(0.1, 1.0 + _ALPHA_COPPER_PER_K * (tw_c - 20.0))
    p_cu = 3.0 * i_rms * i_rms * r_tw
    f_e = pole_pairs * abs(rpm) / 60.0
    p_iron = kh * f_e + ke * f_e * f_e
    p_mech = abs(torque_nm) * (2.0 * math.pi * abs(rpm) / 60.0)
    return p_cu, p_iron, p_mech


@dataclass(frozen=True)
class MotorSteadyStateResult:
    """Exact steady-state electro-thermal operating point for a PMSM motor."""

    torque_nm: float
    rpm: float
    phase_current_rms_a: float
    copper_loss_w: float
    iron_loss_w: float
    mech_power_w: float
    efficiency: float
    winding_temp_c: float
    housing_temp_c: float
    insulation_limit_c: float
    thermal_margin_c: float
    thermal_runaway: bool
    passes_thermal: bool

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def analyze_steady_state_point(spec: PMSMMotorSpec, torque_nm: float, rpm: float) -> MotorSteadyStateResult:
    """Solve exact closed-form 2-node steady-state winding & housing temperatures."""
    kt, r20, pp, kh, ke, r_wh, r_ha, _, _, t_amb, t_lim = _validate_motor(spec)
    tq = _req_float(torque_nm, 'torque_nm')
    spd = _req_float(rpm, 'rpm')

    i_rms = abs(tq) / kt
    p_cu_20 = 3.0 * i_rms * i_rms * r20
    f_e = pp * abs(spd) / 60.0
    p_iron = kh * f_e + ke * f_e * f_e
    p_mech = abs(tq) * (2.0 * math.pi * abs(spd) / 60.0)

    r_tot = r_wh + r_ha
    denom = 1.0 - r_tot * _ALPHA_COPPER_PER_K * p_cu_20
    if denom <= 1e-9:
        return MotorSteadyStateResult(
            tq, spd, i_rms, float('inf'), p_iron, p_mech, 0.0,
            float('inf'), float('inf'), t_lim, float('-inf'), True, False,
        )

    tw_c = (t_amb + r_ha * p_iron + r_tot * p_cu_20 * (1.0 - 20.0 * _ALPHA_COPPER_PER_K)) / denom
    p_cu = p_cu_20 * (1.0 + _ALPHA_COPPER_PER_K * (tw_c - 20.0))
    th_c = t_amb + r_ha * (p_cu + p_iron)
    eff = p_mech / (p_mech + p_cu + p_iron) if p_mech > 0.0 else 0.0
    margin = t_lim - tw_c
    return MotorSteadyStateResult(
        tq, spd, i_rms, p_cu, p_iron, p_mech, eff, tw_c, th_c, t_lim, margin, False, tw_c <= t_lim
    )


@dataclass(frozen=True)
class ContinuousDeratingResult:
    """Speed-dependent continuous rated torque & power derating curve."""

    rpms: tuple[float, ...]
    continuous_torque_nm: tuple[float, ...]
    continuous_power_kw: tuple[float, ...]
    iron_loss_w: tuple[float, ...]
    max_winding_temp_c: float

    def to_dict(self) -> dict[str, Any]:
        payload = asdict(self)
        payload['rpms'] = [round(v, 2) for v in self.rpms]
        payload['continuous_torque_nm'] = [round(v, 4) for v in self.continuous_torque_nm]
        payload['continuous_power_kw'] = [round(v, 4) for v in self.continuous_power_kw]
        payload['iron_loss_w'] = [round(v, 3) for v in self.iron_loss_w]
        return payload


def compute_continuous_derating_curve(
    spec: PMSMMotorSpec,
    rpms: Sequence[float],
    *,
    temp_margin_c: float = 0.0,
) -> ContinuousDeratingResult:
    """Compute exact continuous rated torque & power across an RPM sweep."""
    kt, r20, pp, kh, ke, r_wh, r_ha, _, _, t_amb, t_lim = _validate_motor(spec)
    margin = _req_float(temp_margin_c, 'temp_margin_c', min_val=0.0)
    t_max = t_lim - margin
    if t_max <= t_amb:
        raise ValueError(f'max winding temp ({t_max} C) must exceed ambient_temp_c ({t_amb} C).')
    if len(rpms) == 0:
        raise ValueError('rpms must be non-empty.')

    r_tmax = r20 * (1.0 + _ALPHA_COPPER_PER_K * (t_max - 20.0))
    r_tot = r_wh + r_ha
    rpm_out: list[float] = []
    tq_out: list[float] = []
    kw_out: list[float] = []
    iron_out: list[float] = []

    for r_raw in rpms:
        spd = _req_float(r_raw, 'rpms[]', min_val=0.0)
        f_e = pp * spd / 60.0
        p_iron = kh * f_e + ke * f_e * f_e
        p_cu_allow = max(0.0, ((t_max - t_amb) - r_ha * p_iron) / r_tot)
        t_cont = kt * math.sqrt(p_cu_allow / (3.0 * r_tmax))
        p_kw = t_cont * (2.0 * math.pi * spd / 60.0) * 1e-3
        rpm_out.append(spd)
        tq_out.append(t_cont)
        kw_out.append(p_kw)
        iron_out.append(p_iron)

    return ContinuousDeratingResult(
        rpms=tuple(rpm_out), continuous_torque_nm=tuple(tq_out),
        continuous_power_kw=tuple(kw_out), iron_loss_w=tuple(iron_out),
        max_winding_temp_c=t_max,
    )


@dataclass(frozen=True)
class DriveCycleSegment:
    """Single constant-torque/RPM segment of a motor drive cycle."""

    name: str
    torque_nm: float
    rpm: float
    duration_s: float


@dataclass(frozen=True)
class DriveCycleResult:
    """Transient RK4 electro-thermal response across a multi-segment drive cycle."""

    total_duration_s: float
    peak_winding_temp_c: float
    peak_housing_temp_c: float
    final_winding_temp_c: float
    final_housing_temp_c: float
    insulation_limit_c: float
    thermal_margin_c: float
    passes_thermal: bool
    mech_energy_wh: float
    loss_energy_wh: float
    cycle_efficiency: float
    segment_end_winding_c: tuple[float, ...]

    def to_dict(self) -> dict[str, Any]:
        payload = asdict(self)
        payload['segment_end_winding_c'] = [round(v, 3) for v in self.segment_end_winding_c]
        return payload


def simulate_motor_drive_cycle(
    spec: PMSMMotorSpec,
    segments: Sequence[DriveCycleSegment],
    *,
    initial_temp_c: float | None = None,
    dt_s: float = 0.5,
) -> DriveCycleResult:
    """Integrate the coupled 2-node PMSM thermal network via RK4 over ``segments``."""
    kt, r20, pp, kh, ke, r_wh, r_ha, c_w, c_h, t_amb, t_lim = _validate_motor(spec)
    if not segments:
        raise ValueError('segments must contain at least one DriveCycleSegment.')
    dt_req = _req_float(dt_s, 'dt_s', min_val=0.0, strict_min=True)
    t_init = t_amb if initial_temp_c is None else _req_float(initial_temp_c, 'initial_temp_c', min_val=-60.0)

    tw, th = t_init, t_init
    peak_tw, peak_th = tw, th
    tot_dur = 0.0
    e_mech_j = 0.0
    e_loss_j = 0.0
    seg_end_tw: list[float] = []

    tau_min = min(r_wh * c_w, r_ha * c_h)
    dt_cap = min(dt_req, max(0.01, 0.1 * tau_min))

    def _deriv(tw_v: float, th_v: float, tq: float, spd: float) -> tuple[float, float]:
        p_cu, p_iron, _ = _losses_at_temp(tq, spd, tw_v, kt, r20, pp, kh, ke)
        dtw = (p_cu - (tw_v - th_v) / r_wh) / c_w
        dth = (p_iron + (tw_v - th_v) / r_wh - (th_v - t_amb) / r_ha) / c_h
        return dtw, dth

    for seg in segments:
        tq = _req_float(seg.torque_nm, f'{seg.name}.torque_nm')
        spd = _req_float(seg.rpm, f'{seg.name}.rpm')
        dur = _req_float(seg.duration_s, f'{seg.name}.duration_s', min_val=0.0, strict_min=True)
        n_steps = max(1, int(math.ceil(dur / dt_cap)))
        h = dur / n_steps
        for _ in range(n_steps):
            k1_w, k1_h = _deriv(tw, th, tq, spd)
            k2_w, k2_h = _deriv(tw + 0.5 * h * k1_w, th + 0.5 * h * k1_h, tq, spd)
            k3_w, k3_h = _deriv(tw + 0.5 * h * k2_w, th + 0.5 * h * k2_h, tq, spd)
            k4_w, k4_h = _deriv(tw + h * k3_w, th + h * k3_h, tq, spd)
            tw_mid = tw + 0.5 * h * k1_w
            p_cu, p_iron, p_mech = _losses_at_temp(tq, spd, tw_mid, kt, r20, pp, kh, ke)
            e_mech_j += p_mech * h
            e_loss_j += (p_cu + p_iron) * h
            tw += (h / 6.0) * (k1_w + 2.0 * k2_w + 2.0 * k3_w + k4_w)
            th += (h / 6.0) * (k1_h + 2.0 * k2_h + 2.0 * k3_h + k4_h)
            peak_tw = max(peak_tw, tw)
            peak_th = max(peak_th, th)
        tot_dur += dur
        seg_end_tw.append(tw)

    eff = e_mech_j / (e_mech_j + e_loss_j) if e_mech_j > 0.0 else 0.0
    return DriveCycleResult(
        total_duration_s=tot_dur, peak_winding_temp_c=peak_tw, peak_housing_temp_c=peak_th,
        final_winding_temp_c=tw, final_housing_temp_c=th,
        insulation_limit_c=t_lim, thermal_margin_c=(t_lim - peak_tw),
        passes_thermal=(peak_tw <= t_lim),
        mech_energy_wh=e_mech_j / 3600.0, loss_energy_wh=e_loss_j / 3600.0,
        cycle_efficiency=eff, segment_end_winding_c=tuple(seg_end_tw),
    )
