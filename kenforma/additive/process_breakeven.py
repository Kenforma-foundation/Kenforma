"""Additive v7: Injection-Molding vs CNC vs 3DP Breakeven & Process Selector.

Pure-Python manufacturing economics module (zero OCC, PyQt6, or OpenGL imports)
comparing total & unit cost curves across production volumes ``N = 1 .. 100,000``
for ``SLS``, ``MJF``, ``SLA``, ``LPBF_metal``, ``CNC_3axis``,
``Injection_Molding``, and ``Die_Casting``, computing exact pairwise breakeven
crossover quantities, feasibility filtering, and JSON / Markdown comparison tables.
"""

from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Any, Mapping, Sequence

from pint import Quantity

__all__ = [
    'PROCESS_PROFILES',
    'ProcessEconomicProfile',
    'PartManufacturingSpec',
    'ProcessEvaluation',
    'PairwiseBreakeven',
    'ProcessSelectionReport',
    'evaluate_manufacturing_processes',
]

VALID_MATERIAL_FAMILIES = ('polymer', 'metal')
DEFAULT_VOLUME_GRID: tuple[int, ...] = (1, 10, 50, 100, 500, 1000, 5000, 10000, 50000, 100000)


def _req_len_mm(val: Any, name: str) -> float:
    if not isinstance(val, Quantity):
        raise TypeError(f'{name} must be a length Quantity (e.g. 2.0 * mm), got {type(val).__name__}.')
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


def _req_int(val: Any, name: str, minimum: int) -> int:
    if isinstance(val, bool) or not isinstance(val, int):
        raise TypeError(f'{name} must be an integer, got {type(val).__name__}.')
    if val < minimum:
        raise ValueError(f'{name} must be >= {minimum}, got {val}.')
    return val


@dataclass(frozen=True)
class ProcessEconomicProfile:
    """Cost structure and manufacturability limits for one fabrication process."""

    name: str
    material_family: str
    nre_tooling_usd: float
    setup_cost_usd: float
    machine_rate_usd_hr: float
    cycle_time_base_min: float
    cycle_time_per_cm3_min: float
    material_cost_usd_per_cm3: float
    post_process_usd_per_part: float
    lead_time_days: float
    min_wall_mm: float
    max_part_dim_mm: float
    scrap_rate: float = 0.02


PROCESS_PROFILES: dict[str, ProcessEconomicProfile] = {
    'SLS': ProcessEconomicProfile(
        'SLS', 'polymer', 0.0, 45.0, 55.0, 3.0, 0.35, 0.14, 4.5, 4.0, 0.8, 350.0, 0.03,
    ),
    'MJF': ProcessEconomicProfile(
        'MJF', 'polymer', 0.0, 60.0, 65.0, 2.0, 0.22, 0.11, 3.5, 4.0, 0.7, 380.0, 0.02,
    ),
    'SLA': ProcessEconomicProfile(
        'SLA', 'polymer', 0.0, 35.0, 45.0, 4.0, 0.45, 0.22, 6.0, 3.0, 0.5, 300.0, 0.04,
    ),
    'LPBF_metal': ProcessEconomicProfile(
        'LPBF_metal', 'metal', 0.0, 250.0, 120.0, 8.0, 1.40, 0.95, 28.0, 7.0, 0.6, 280.0, 0.05,
    ),
    'CNC_3axis': ProcessEconomicProfile(
        'CNC_3axis', 'both', 0.0, 320.0, 95.0, 4.0, 0.28, 0.18, 5.0, 6.0, 0.8, 800.0, 0.03,
    ),
    'Injection_Molding': ProcessEconomicProfile(
        'Injection_Molding', 'polymer', 18000.0, 450.0, 75.0, 0.50, 0.008, 0.015, 0.25, 28.0, 0.8, 600.0, 0.015,
    ),
    'Die_Casting': ProcessEconomicProfile(
        'Die_Casting', 'metal', 35000.0, 700.0, 110.0, 0.75, 0.012, 0.045, 1.80, 35.0, 1.5, 700.0, 0.025,
    ),
}


@dataclass(frozen=True)
class PartManufacturingSpec:
    """Part volume, envelope, wall thickness, material family, and lead-time constraints."""

    part_volume_cm3: float
    bounding_box_max_dim: Any
    min_wall_thickness: Any
    material_family: str = 'polymer'
    max_lead_time_days: float | None = None
    complexity_factor: float = 1.0

    def __post_init__(self) -> None:
        _req_num(self.part_volume_cm3, 'part_volume_cm3')
        _req_len_mm(self.bounding_box_max_dim, 'bounding_box_max_dim')
        _req_len_mm(self.min_wall_thickness, 'min_wall_thickness')
        if self.material_family not in VALID_MATERIAL_FAMILIES:
            raise ValueError(
                f'material_family must be one of {VALID_MATERIAL_FAMILIES}, got {self.material_family!r}.'
            )
        if self.max_lead_time_days is not None:
            _req_num(self.max_lead_time_days, 'max_lead_time_days')
        _req_num(self.complexity_factor, 'complexity_factor')

    @property
    def max_dim_mm(self) -> float:
        return _req_len_mm(self.bounding_box_max_dim, 'bounding_box_max_dim')

    @property
    def min_wall_mm(self) -> float:
        return _req_len_mm(self.min_wall_thickness, 'min_wall_thickness')


@dataclass(frozen=True)
class ProcessEvaluation:
    """Cost breakdown and unit-cost curve for one feasible manufacturing process."""

    process_name: str
    fixed_cost_usd: float
    variable_unit_cost_usd: float
    target_qty: int
    unit_cost_at_target_usd: float
    total_cost_at_target_usd: float
    lead_time_days: float
    cost_curve_unit_usd: dict[int, float]

    def unit_cost(self, qty: float) -> float:
        return (self.fixed_cost_usd / qty) + self.variable_unit_cost_usd

    def to_dict(self) -> dict[str, Any]:
        return {
            'process_name': self.process_name,
            'fixed_cost_usd': round(self.fixed_cost_usd, 2),
            'variable_unit_cost_usd': round(self.variable_unit_cost_usd, 4),
            'target_qty': self.target_qty,
            'unit_cost_at_target_usd': round(self.unit_cost_at_target_usd, 4),
            'total_cost_at_target_usd': round(self.total_cost_at_target_usd, 2),
            'lead_time_days': round(self.lead_time_days, 2),
            'cost_curve_unit_usd': {str(k): round(v, 4) for k, v in self.cost_curve_unit_usd.items()},
        }


@dataclass(frozen=True)
class PairwiseBreakeven:
    """Exact crossover quantity where two processes have identical total/unit cost."""

    low_volume_process: str
    high_volume_process: str
    breakeven_qty: float
    unit_cost_at_breakeven_usd: float

    def to_dict(self) -> dict[str, Any]:
        return {
            'low_volume_process': self.low_volume_process,
            'high_volume_process': self.high_volume_process,
            'breakeven_qty': round(self.breakeven_qty, 2),
            'unit_cost_at_breakeven_usd': round(self.unit_cost_at_breakeven_usd, 4),
        }


@dataclass(frozen=True)
class ProcessSelectionReport:
    """Ranked manufacturing process comparison, breakevens, and volume-winner map."""

    target_qty: int
    material_family: str
    recommended_process: str | None
    evaluations: tuple[ProcessEvaluation, ...]
    infeasible_reasons: dict[str, tuple[str, ...]]
    breakevens: tuple[PairwiseBreakeven, ...]
    volume_winners: dict[int, str]

    def to_dict(self) -> dict[str, Any]:
        return {
            'target_qty': self.target_qty,
            'material_family': self.material_family,
            'recommended_process': self.recommended_process,
            'evaluations': [e.to_dict() for e in self.evaluations],
            'infeasible_reasons': {k: list(v) for k, v in self.infeasible_reasons.items()},
            'breakevens': [b.to_dict() for b in self.breakevens],
            'volume_winners': {str(k): v for k, v in self.volume_winners.items()},
        }

    def to_markdown(self) -> str:
        lines = [
            f'### Manufacturing Process Comparison (N = {self.target_qty}, {self.material_family})',
            '',
            '| Process | Fixed NRE+Setup ($) | Var Unit ($) | Unit @ Target ($) | Total ($) | Lead (d) |',
            '| --- | ---: | ---: | ---: | ---: | ---: |',
        ]
        for e in self.evaluations:
            lines.append(
                f'| {e.process_name} | {e.fixed_cost_usd:,.2f} | {e.variable_unit_cost_usd:,.2f} '
                f'| {e.unit_cost_at_target_usd:,.2f} | {e.total_cost_at_target_usd:,.2f} | {e.lead_time_days:.1f} |'
            )
        if self.recommended_process:
            lines.append(f'\n**Recommended:** `{self.recommended_process}`')
        return '\n'.join(lines)


def _check_feasibility(spec: PartManufacturingSpec, prof: ProcessEconomicProfile) -> list[str]:
    reasons: list[str] = []
    if prof.material_family not in ('both', spec.material_family):
        reasons.append(f'material_family {prof.material_family!r} incompatible with {spec.material_family!r}')
    if spec.min_wall_mm < prof.min_wall_mm:
        reasons.append(f'min_wall {spec.min_wall_mm:.2f} mm < process limit {prof.min_wall_mm:.2f} mm')
    if spec.max_dim_mm > prof.max_part_dim_mm:
        reasons.append(f'max_dim {spec.max_dim_mm:.1f} mm > process envelope {prof.max_part_dim_mm:.1f} mm')
    if spec.max_lead_time_days is not None and prof.lead_time_days > spec.max_lead_time_days:
        reasons.append(f'lead_time {prof.lead_time_days:.1f} d > max {spec.max_lead_time_days:.1f} d')
    return reasons


def evaluate_manufacturing_processes(
    spec: PartManufacturingSpec,
    target_qty: int,
    *,
    volume_grid: Sequence[int] = DEFAULT_VOLUME_GRID,
    profiles: Mapping[str, ProcessEconomicProfile] | None = None,
) -> ProcessSelectionReport:
    """Compare feasible processes, compute exact pairwise breakevens, and select optimal."""
    if not isinstance(spec, PartManufacturingSpec):
        raise TypeError(f'spec must be PartManufacturingSpec, got {type(spec).__name__}.')
    qty = _req_int(target_qty, 'target_qty', 1)
    grid = tuple(sorted({_req_int(v, 'volume_grid element', 1) for v in volume_grid}))
    if not grid:
        raise ValueError('volume_grid must be non-empty.')

    pool = PROCESS_PROFILES if profiles is None else profiles
    evals: list[ProcessEvaluation] = []
    infeasible: dict[str, tuple[str, ...]] = {}

    for name, prof in pool.items():
        reasons = _check_feasibility(spec, prof)
        if reasons:
            infeasible[name] = tuple(reasons)
            continue
        comp = float(spec.complexity_factor)
        fixed = prof.nre_tooling_usd * comp + prof.setup_cost_usd
        cycle_min = (prof.cycle_time_base_min + prof.cycle_time_per_cm3_min * spec.part_volume_cm3) * comp
        var_unit = (
            (cycle_min / 60.0) * prof.machine_rate_usd_hr
            + spec.part_volume_cm3 * prof.material_cost_usd_per_cm3 * (1.0 + prof.scrap_rate)
            + prof.post_process_usd_per_part
        )
        unit_t = (fixed / float(qty)) + var_unit
        curve = {n: (fixed / float(n)) + var_unit for n in grid}
        evals.append(ProcessEvaluation(
            process_name=name, fixed_cost_usd=fixed, variable_unit_cost_usd=var_unit,
            target_qty=qty, unit_cost_at_target_usd=unit_t,
            total_cost_at_target_usd=fixed + var_unit * float(qty),
            lead_time_days=prof.lead_time_days, cost_curve_unit_usd=curve,
        ))

    evals.sort(key=lambda e: e.unit_cost_at_target_usd)
    breakevens: list[PairwiseBreakeven] = []
    for i in range(len(evals)):
        for j in range(i + 1, len(evals)):
            a, b = evals[i], evals[j]
            dv = a.variable_unit_cost_usd - b.variable_unit_cost_usd
            df = b.fixed_cost_usd - a.fixed_cost_usd
            if abs(dv) > 1e-12:
                n_cross = df / dv
                if n_cross > 0.0 and math.isfinite(n_cross):
                    lo, hi = (a, b) if a.fixed_cost_usd < b.fixed_cost_usd else (b, a)
                    breakevens.append(PairwiseBreakeven(
                        low_volume_process=lo.process_name,
                        high_volume_process=hi.process_name,
                        breakeven_qty=n_cross,
                        unit_cost_at_breakeven_usd=lo.unit_cost(n_cross),
                    ))
    breakevens.sort(key=lambda b: b.breakeven_qty)

    winners: dict[int, str] = {}
    if evals:
        for n in grid:
            winners[n] = min(evals, key=lambda e: e.cost_curve_unit_usd[n]).process_name

    return ProcessSelectionReport(
        target_qty=qty,
        material_family=spec.material_family,
        recommended_process=evals[0].process_name if evals else None,
        evaluations=tuple(evals),
        infeasible_reasons=infeasible,
        breakevens=tuple(breakevens),
        volume_winners=winners,
    )
