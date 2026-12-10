"""
kenforma.routing.hydraulics
===========================
Piping and fluid routing hydraulic engine using exact Hagen-Poiseuille
laminar flow, Haaland turbulent friction factor, Darcy-Weisbach major
losses, Crane TP-410 fitting K-factors, and static elevation head.

Pure Python + NumPy — zero OCC, PyQt6, or OpenGL imports.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Sequence

import pint

from kenforma.units import meter, mm

_PA_TO_KPA = 1e-3
_PA_TO_BAR = 1e-5
_PA_TO_PSI = 1.0 / 6894.757293168

CRANE_K_FACTORS: dict[str, float] = {
    'elbow_90': 0.90,
    'elbow_45': 0.42,
    'tee_thru': 0.60,
    'tee_branch': 1.80,
    'gate_valve': 0.20,
    'ball_valve': 0.05,
    'check_valve': 2.00,
    'sudden_expansion': 1.00,
    'sudden_contraction': 0.50,
}


def _require_length_m(
    val,
    name: str,
    *,
    allow_zero: bool = True,
    allow_negative: bool = False,
) -> float:
    if not isinstance(val, pint.Quantity):
        raise TypeError(
            f'{name} requires a Pint length Quantity (e.g. 25.0 * mm), '
            f'got {type(val).__name__}.'
        )
    try:
        mag = float(val.to(meter).magnitude)
    except pint.DimensionalityError as exc:
        raise TypeError(f'{name} requires a length Quantity, got {val.dimensionality}.') from exc
    if not math.isfinite(mag):
        raise ValueError(f'{name} must be finite, got {val!r}.')
    if not allow_negative and mag < 0.0:
        raise ValueError(f'{name} must be >= 0, got {val!r}.')
    if not allow_zero and mag <= 0.0:
        raise ValueError(f'{name} must be > 0, got {val!r}.')
    return mag


@dataclass(frozen=True)
class FluidSpec:
    """Incompressible fluid physical properties."""

    name: str
    density_kg_m3: float
    dynamic_viscosity_pa_s: float
    erosion_velocity_limit_m_s: float = 3.0

    def __post_init__(self) -> None:
        if not isinstance(self.name, str) or not self.name.strip():
            raise ValueError('FluidSpec.name must be non-empty.')
        if not math.isfinite(float(self.density_kg_m3)) or float(self.density_kg_m3) <= 0.0:
            raise ValueError(f'FluidSpec.density_kg_m3 must be > 0, got {self.density_kg_m3!r}.')
        if not math.isfinite(float(self.dynamic_viscosity_pa_s)) or float(self.dynamic_viscosity_pa_s) <= 0.0:
            raise ValueError(
                f'FluidSpec.dynamic_viscosity_pa_s must be > 0, got {self.dynamic_viscosity_pa_s!r}.'
            )
        if not math.isfinite(float(self.erosion_velocity_limit_m_s)) or float(self.erosion_velocity_limit_m_s) <= 0.0:
            raise ValueError('FluidSpec.erosion_velocity_limit_m_s must be > 0.')

    @classmethod
    def preset(cls, key: str) -> 'FluidSpec':
        k = str(key).lower().strip()
        if k not in FLUID_PRESETS:
            raise KeyError(
                f'Unknown fluid preset {key!r}; expected one of {sorted(FLUID_PRESETS)}.'
            )
        return FLUID_PRESETS[k]


FLUID_PRESETS: dict[str, FluidSpec] = {
    'water_20c': FluidSpec('water_20c', 998.2, 1.002e-3, 3.0),
    'air_20c': FluidSpec('air_20c', 1.204, 1.81e-5, 25.0),
    'hydraulic_oil_iso46': FluidSpec('hydraulic_oil_iso46', 870.0, 4.0e-2, 6.0),
    'glycol_50pct': FluidSpec('glycol_50pct', 1072.0, 4.1e-3, 3.0),
}


@dataclass(frozen=True)
class PipeSegment:
    """Single straight/fitted pipe segment with strict Pint length validation."""

    name: str
    length: pint.Quantity
    inner_diameter: pint.Quantity
    roughness: pint.Quantity = 0.045 * mm
    elevation_change: pint.Quantity = 0.0 * mm
    fittings: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if not isinstance(self.name, str) or not self.name.strip():
            raise ValueError('PipeSegment.name must be non-empty.')
        _require_length_m(self.length, 'PipeSegment.length', allow_zero=False)
        _require_length_m(self.inner_diameter, 'PipeSegment.inner_diameter', allow_zero=False)
        _require_length_m(self.roughness, 'PipeSegment.roughness', allow_zero=True)
        _require_length_m(self.elevation_change, 'PipeSegment.elevation_change', allow_negative=True)
        for fit in self.fittings:
            if fit not in CRANE_K_FACTORS:
                raise ValueError(
                    f'Unknown fitting {fit!r}; expected one of {sorted(CRANE_K_FACTORS)}.'
                )

    @property
    def length_m(self) -> float:
        return float(self.length.to(meter).magnitude)

    @property
    def inner_diameter_m(self) -> float:
        return float(self.inner_diameter.to(meter).magnitude)

    @property
    def roughness_m(self) -> float:
        return float(self.roughness.to(meter).magnitude)

    @property
    def elevation_change_m(self) -> float:
        return float(self.elevation_change.to(meter).magnitude)

    @property
    def total_k_factor(self) -> float:
        return sum(CRANE_K_FACTORS[f] for f in self.fittings)


def _haaland_friction_factor(re: float, rel_roughness: float) -> float:
    """Explicit Haaland approximation to the Colebrook-White equation."""
    term = (rel_roughness / 3.7) ** 1.11 + (6.9 / re)
    inv_sqrt_f = -1.8 * math.log10(term)
    return 1.0 / (inv_sqrt_f * inv_sqrt_f)


def compute_friction_factor(reynolds: float, rel_roughness: float) -> tuple[float, str]:
    """Compute Darcy friction factor ``f`` and flow regime."""
    if reynolds <= 0.0 or not math.isfinite(reynolds):
        raise ValueError(f'Reynolds number must be finite and > 0, got {reynolds!r}.')
    if rel_roughness < 0.0 or not math.isfinite(rel_roughness):
        raise ValueError(f'Relative roughness must be >= 0, got {rel_roughness!r}.')

    if reynolds < 2300.0:
        return (64.0 / reynolds, 'laminar')
    if reynolds > 4000.0:
        return (_haaland_friction_factor(reynolds, rel_roughness), 'turbulent')
    # Smooth linear blend across the 2300..4000 transitional band
    f_lam = 64.0 / 2300.0
    f_turb = _haaland_friction_factor(4000.0, rel_roughness)
    alpha = (reynolds - 2300.0) / (4000.0 - 2300.0)
    return ((1.0 - alpha) * f_lam + alpha * f_turb, 'transitional')


@dataclass(frozen=True)
class SegmentHydraulicResult:
    """Per-segment hydraulic evaluation summary."""

    name: str
    velocity_m_s: float
    reynolds: float
    regime: str
    friction_factor: float
    major_loss_kpa: float
    minor_loss_kpa: float
    static_head_kpa: float
    total_drop_kpa: float
    erosion_warning: bool

    def to_dict(self) -> dict:
        return {
            'name': self.name,
            'velocity_m_s': self.velocity_m_s,
            'reynolds': self.reynolds,
            'regime': self.regime,
            'friction_factor': self.friction_factor,
            'major_loss_kpa': self.major_loss_kpa,
            'minor_loss_kpa': self.minor_loss_kpa,
            'static_head_kpa': self.static_head_kpa,
            'total_drop_kpa': self.total_drop_kpa,
            'erosion_warning': self.erosion_warning,
        }


@dataclass(frozen=True)
class HydraulicResult:
    """End-to-end hydraulic analysis summary for a pipe run."""

    fluid_name: str
    flow_rate_lpm: float
    flow_rate_m3_s: float
    max_velocity_m_s: float
    max_reynolds: float
    major_loss_kpa: float
    minor_loss_kpa: float
    static_head_kpa: float
    total_pressure_drop_kpa: float
    total_pressure_drop_bar: float
    total_pressure_drop_psi: float
    hydraulic_power_w: float
    erosion_warnings: tuple[str, ...]
    segments: tuple[SegmentHydraulicResult, ...]

    def to_dict(self) -> dict:
        return {
            'fluid_name': self.fluid_name,
            'flow_rate_lpm': self.flow_rate_lpm,
            'flow_rate_m3_s': self.flow_rate_m3_s,
            'max_velocity_m_s': self.max_velocity_m_s,
            'max_reynolds': self.max_reynolds,
            'major_loss_kpa': self.major_loss_kpa,
            'minor_loss_kpa': self.minor_loss_kpa,
            'static_head_kpa': self.static_head_kpa,
            'total_pressure_drop_kpa': self.total_pressure_drop_kpa,
            'total_pressure_drop_bar': self.total_pressure_drop_bar,
            'total_pressure_drop_psi': self.total_pressure_drop_psi,
            'hydraulic_power_w': self.hydraulic_power_w,
            'erosion_warnings': list(self.erosion_warnings),
            'segments': [s.to_dict() for s in self.segments],
        }


def analyze_pipe_run(
    segments: Sequence[PipeSegment],
    flow_rate_lpm: float,
    fluid: FluidSpec | str,
    *,
    pump_efficiency: float = 1.0,
    gravity_m_s2: float = 9.80665,
) -> HydraulicResult:
    """Analyze velocity, Reynolds number, Darcy-Weisbach losses, and pump power."""
    seg_list = list(segments)
    if not seg_list:
        raise ValueError('analyze_pipe_run requires at least one PipeSegment.')
    q_lpm = float(flow_rate_lpm)
    if not math.isfinite(q_lpm) or q_lpm <= 0.0:
        raise ValueError(f'flow_rate_lpm must be finite and > 0, got {flow_rate_lpm!r}.')
    eta = float(pump_efficiency)
    if not math.isfinite(eta) or eta <= 0.0 or eta > 1.0:
        raise ValueError(f'pump_efficiency must be in (0, 1], got {pump_efficiency!r}.')
    fl = FluidSpec.preset(fluid) if isinstance(fluid, str) else fluid
    if not isinstance(fl, FluidSpec):
        raise TypeError(f'fluid must be a FluidSpec or preset string, got {type(fluid).__name__}.')

    q_m3_s = q_lpm / 60000.0
    rho = fl.density_kg_m3
    mu = fl.dynamic_viscosity_pa_s

    seg_results: list[SegmentHydraulicResult] = []
    warnings: list[str] = []
    tot_major_pa = 0.0
    tot_minor_pa = 0.0
    tot_static_pa = 0.0
    max_v = 0.0
    max_re = 0.0

    for seg in seg_list:
        d = seg.inner_diameter_m
        area = 0.25 * math.pi * d * d
        v = q_m3_s / area
        re = (rho * v * d) / mu
        rel_rough = seg.roughness_m / d
        f, regime = compute_friction_factor(re, rel_rough)

        dyn_p = 0.5 * rho * v * v
        dp_major = f * (seg.length_m / d) * dyn_p
        dp_minor = seg.total_k_factor * dyn_p
        dp_static = rho * gravity_m_s2 * seg.elevation_change_m
        dp_total = dp_major + dp_minor + dp_static

        eroding = v > fl.erosion_velocity_limit_m_s
        if eroding:
            warnings.append(
                f"Segment '{seg.name}' velocity {v:.2f} m/s exceeds "
                f"erosion limit {fl.erosion_velocity_limit_m_s:.2f} m/s."
            )

        tot_major_pa += dp_major
        tot_minor_pa += dp_minor
        tot_static_pa += dp_static
        max_v = max(max_v, v)
        max_re = max(max_re, re)

        seg_results.append(
            SegmentHydraulicResult(
                name=seg.name,
                velocity_m_s=v,
                reynolds=re,
                regime=regime,
                friction_factor=f,
                major_loss_kpa=dp_major * _PA_TO_KPA,
                minor_loss_kpa=dp_minor * _PA_TO_KPA,
                static_head_kpa=dp_static * _PA_TO_KPA,
                total_drop_kpa=dp_total * _PA_TO_KPA,
                erosion_warning=eroding,
            )
        )

    tot_pa = tot_major_pa + tot_minor_pa + tot_static_pa
    power_w = max(0.0, tot_pa * q_m3_s) / eta

    return HydraulicResult(
        fluid_name=fl.name,
        flow_rate_lpm=q_lpm,
        flow_rate_m3_s=q_m3_s,
        max_velocity_m_s=max_v,
        max_reynolds=max_re,
        major_loss_kpa=tot_major_pa * _PA_TO_KPA,
        minor_loss_kpa=tot_minor_pa * _PA_TO_KPA,
        static_head_kpa=tot_static_pa * _PA_TO_KPA,
        total_pressure_drop_kpa=tot_pa * _PA_TO_KPA,
        total_pressure_drop_bar=tot_pa * _PA_TO_BAR,
        total_pressure_drop_psi=tot_pa * _PA_TO_PSI,
        hydraulic_power_w=power_w,
        erosion_warnings=tuple(warnings),
        segments=tuple(seg_results),
    )
