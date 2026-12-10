"""Centrifugal Pump Curve, System Curve Operating Point & NPSH Cavitation Engine.

Pure-Python (zero OCC/Qt imports) fluid-machinery operating-point solver:

- :class:`CentrifugalPumpCurve`: quadratic head curve ``H_pump(Q) = H0 - k_p * Q^2``,
  BEP-peaked efficiency curve, and flow-dependent ``NPSHr(Q)``.
- :class:`SystemCurveSpec`: static head + quadratic friction head
  ``H_sys(Q) = H_static + k_s * Q^2`` with suction-side pressure, static head,
  suction friction loss, and fluid vapor pressure for ``NPSHa``.
- :func:`solve_pump_operating_point`: exact analytical intersection
  ``H_pump(Q) == H_sys(Q)``, hydraulic & shaft power (W), and ``NPSHa`` vs
  ``NPSHr`` cavitation safety margin.
- :func:`scale_pump_affinity_laws`: exact centrifugal affinity-law scaling
  (``Q ~ N*D``, ``H ~ N^2*D^2``, ``P ~ N^3*D^3``).
"""

from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Any

__all__ = [
    'GRAVITY_M_S2',
    'CentrifugalPumpCurve',
    'SystemCurveSpec',
    'PumpOperatingPointResult',
    'scale_pump_affinity_laws',
    'solve_pump_operating_point',
]

GRAVITY_M_S2 = 9.80665


def _req_float(val: Any, name: str, *, allow_zero: bool = False, allow_negative: bool = False) -> float:
    if isinstance(val, bool) or not isinstance(val, (int, float)):
        raise TypeError(f'{name} must be a number, got {type(val).__name__}.')
    out = float(val)
    if not math.isfinite(out):
        raise ValueError(f'{name} must be finite, got {val!r}.')
    if not allow_negative:
        if allow_zero:
            if out < 0.0:
                raise ValueError(f'{name} must be >= 0, got {out!r}.')
        else:
            if out <= 0.0:
                raise ValueError(f'{name} must be > 0, got {out!r}.')
    return out


@dataclass(frozen=True)
class CentrifugalPumpCurve:
    """Quadratic centrifugal pump H-Q curve, BEP efficiency, and NPSHr curve."""

    shutoff_head_m: float
    head_coeff_k: float
    bep_flow_lpm: float
    bep_efficiency: float = 0.78
    npshr_at_bep_m: float = 3.0

    def __post_init__(self) -> None:
        _req_float(self.shutoff_head_m, 'shutoff_head_m')
        _req_float(self.head_coeff_k, 'head_coeff_k')
        _req_float(self.bep_flow_lpm, 'bep_flow_lpm')
        eta = _req_float(self.bep_efficiency, 'bep_efficiency')
        if eta > 1.0:
            raise ValueError(f'bep_efficiency must lie in (0, 1], got {eta!r}.')
        _req_float(self.npshr_at_bep_m, 'npshr_at_bep_m', allow_zero=True)

    def head_at_m(self, flow_lpm: float) -> float:
        q = _req_float(flow_lpm, 'flow_lpm', allow_zero=True)
        return self.shutoff_head_m - self.head_coeff_k * (q * q)

    def efficiency_at(self, flow_lpm: float) -> float:
        q = _req_float(flow_lpm, 'flow_lpm', allow_zero=True)
        rel = (q - self.bep_flow_lpm) / self.bep_flow_lpm
        eta = self.bep_efficiency * (1.0 - rel * rel)
        return max(0.05 * self.bep_efficiency, min(self.bep_efficiency, eta))

    def npshr_at_m(self, flow_lpm: float) -> float:
        q = _req_float(flow_lpm, 'flow_lpm', allow_zero=True)
        ratio = q / self.bep_flow_lpm
        return self.npshr_at_bep_m * (0.25 + 0.75 * ratio * ratio)


@dataclass(frozen=True)
class SystemCurveSpec:
    """Piping system resistance curve and suction-side NPSHa boundary conditions."""

    static_head_m: float
    friction_coeff_k: float
    suction_pressure_kpa: float = 101.325
    suction_static_head_m: float = 2.0
    suction_loss_m: float = 0.5
    vapor_pressure_kpa: float = 2.34
    fluid_density_kg_m3: float = 998.2

    def __post_init__(self) -> None:
        _req_float(self.static_head_m, 'static_head_m', allow_negative=True)
        _req_float(self.friction_coeff_k, 'friction_coeff_k', allow_zero=True)
        _req_float(self.suction_pressure_kpa, 'suction_pressure_kpa', allow_zero=True)
        _req_float(self.suction_static_head_m, 'suction_static_head_m', allow_negative=True)
        _req_float(self.suction_loss_m, 'suction_loss_m', allow_zero=True)
        _req_float(self.vapor_pressure_kpa, 'vapor_pressure_kpa', allow_zero=True)
        _req_float(self.fluid_density_kg_m3, 'fluid_density_kg_m3')

    def head_at_m(self, flow_lpm: float) -> float:
        q = _req_float(flow_lpm, 'flow_lpm', allow_zero=True)
        return self.static_head_m + self.friction_coeff_k * (q * q)


@dataclass(frozen=True)
class PumpOperatingPointResult:
    """Solved pump-system operating point, power demand, and NPSH cavitation audit."""

    operating_flow_lpm: float
    operating_head_m: float
    hydraulic_power_w: float
    shaft_power_w: float
    efficiency: float
    npsha_m: float
    npshr_m: float
    npsh_margin_m: float
    cavitation_safe: bool

    def to_dict(self) -> dict[str, Any]:
        return {
            'operating_flow_lpm': round(self.operating_flow_lpm, 4),
            'operating_head_m': round(self.operating_head_m, 4),
            'hydraulic_power_w': round(self.hydraulic_power_w, 4),
            'shaft_power_w': round(self.shaft_power_w, 4),
            'efficiency': round(self.efficiency, 6),
            'npsha_m': round(self.npsha_m, 4),
            'npshr_m': round(self.npshr_m, 4),
            'npsh_margin_m': round(self.npsh_margin_m, 4),
            'cavitation_safe': self.cavitation_safe,
        }


def scale_pump_affinity_laws(
    pump: CentrifugalPumpCurve,
    rpm_ratio: float,
    impeller_dia_ratio: float = 1.0,
) -> CentrifugalPumpCurve:
    """Scale a centrifugal pump curve via exact affinity laws (Q ~ N*D, H ~ N^2*D^2)."""
    if not isinstance(pump, CentrifugalPumpCurve):
        raise TypeError(f'pump must be a CentrifugalPumpCurve, got {type(pump).__name__}.')
    r_n = _req_float(rpm_ratio, 'rpm_ratio')
    r_d = _req_float(impeller_dia_ratio, 'impeller_dia_ratio')
    r = r_n * r_d
    return CentrifugalPumpCurve(
        shutoff_head_m=pump.shutoff_head_m * (r * r),
        head_coeff_k=pump.head_coeff_k,
        bep_flow_lpm=pump.bep_flow_lpm * r,
        bep_efficiency=pump.bep_efficiency,
        npshr_at_bep_m=pump.npshr_at_bep_m * (r * r),
    )


def solve_pump_operating_point(
    pump: CentrifugalPumpCurve,
    system: SystemCurveSpec,
) -> PumpOperatingPointResult:
    """Solve exact ``H_pump(Q) == H_sys(Q)`` intersection and NPSH cavitation margin."""
    if not isinstance(pump, CentrifugalPumpCurve):
        raise TypeError(f'pump must be a CentrifugalPumpCurve, got {type(pump).__name__}.')
    if not isinstance(system, SystemCurveSpec):
        raise TypeError(f'system must be a SystemCurveSpec, got {type(system).__name__}.')

    if system.static_head_m >= pump.shutoff_head_m:
        raise ValueError(
            f'System static_head_m ({system.static_head_m:.3f} m) >= pump shutoff_head_m '
            f'({pump.shutoff_head_m:.3f} m); pump cannot deliver positive flow.'
        )

    denom = pump.head_coeff_k + system.friction_coeff_k
    q_lpm = math.sqrt((pump.shutoff_head_m - system.static_head_m) / denom)
    h_op = pump.head_at_m(q_lpm)

    q_m3_s = q_lpm / 60000.0
    p_hyd_w = system.fluid_density_kg_m3 * GRAVITY_M_S2 * q_m3_s * h_op
    eta = pump.efficiency_at(q_lpm)
    p_shaft_w = p_hyd_w / eta

    npsha = (
        ((system.suction_pressure_kpa - system.vapor_pressure_kpa) * 1000.0)
        / (system.fluid_density_kg_m3 * GRAVITY_M_S2)
        + system.suction_static_head_m
        - system.suction_loss_m
    )
    npshr = pump.npshr_at_m(q_lpm)
    margin = npsha - npshr

    return PumpOperatingPointResult(
        operating_flow_lpm=q_lpm,
        operating_head_m=h_op,
        hydraulic_power_w=p_hyd_w,
        shaft_power_w=p_shaft_w,
        efficiency=eta,
        npsha_m=npsha,
        npshr_m=npshr,
        npsh_margin_m=margin,
        cavitation_safe=margin > 0.0,
    )
