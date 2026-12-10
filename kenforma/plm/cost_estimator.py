"""Pure-Python PLM manufacturing should-cost & volume-curve estimator.

Zero OpenCASCADE, PyQt6, or OpenGL imports at import time.

Provides:
- :class:`RawMaterialCost`, :data:`RAW_MATERIAL_COSTS`, :func:`resolve_material`
- :class:`VolumePricePoint`, :class:`CostBreakdown`, :func:`estimate_manufacturing_cost`
- :class:`ProcessBreakeven`, :class:`ProcessComparisonResult`, :func:`compare_processes`
"""

from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Any, Sequence

DEFAULT_VOLUME_TIERS: tuple[int, ...] = (1, 10, 100, 1000, 10000)


def _req_pos_float(val: Any, name: str) -> float:
    if isinstance(val, bool) or not isinstance(val, (int, float)):
        raise TypeError(f'{name} must be a positive number, got {type(val).__name__}.')
    fval = float(val)
    if not math.isfinite(fval) or fval <= 0.0:
        raise ValueError(f'{name} must be finite and > 0, got {val!r}.')
    return fval


def _req_nonneg_float(val: Any, name: str) -> float:
    if isinstance(val, bool) or not isinstance(val, (int, float)):
        raise TypeError(f'{name} must be a non-negative number, got {type(val).__name__}.')
    fval = float(val)
    if not math.isfinite(fval) or fval < 0.0:
        raise ValueError(f'{name} must be finite and >= 0, got {val!r}.')
    return fval


def _req_pos_int(val: Any, name: str) -> int:
    if isinstance(val, bool) or not isinstance(val, int):
        raise TypeError(f'{name} must be a positive integer, got {type(val).__name__}.')
    if val < 1:
        raise ValueError(f'{name} must be >= 1, got {val!r}.')
    return val


@dataclass(frozen=True)
class RawMaterialCost:
    """Material density, raw stock price, machinability, and scrap recovery."""

    key: str
    name: str
    density_g_cm3: float
    cost_usd_per_kg: float
    machinability_factor: float = 1.0
    scrap_recovery_rate: float = 0.0

    def __post_init__(self) -> None:
        if self.density_g_cm3 <= 0.0:
            raise ValueError(f'{self.key}: density_g_cm3 must be > 0.')
        if self.cost_usd_per_kg <= 0.0:
            raise ValueError(f'{self.key}: cost_usd_per_kg must be > 0.')
        if self.machinability_factor <= 0.0:
            raise ValueError(f'{self.key}: machinability_factor must be > 0.')
        if not (0.0 <= self.scrap_recovery_rate <= 0.9):
            raise ValueError(f'{self.key}: scrap_recovery_rate must be in [0, 0.9].')

    def to_dict(self) -> dict[str, Any]:
        return {
            'key': self.key, 'name': self.name,
            'density_g_cm3': round(self.density_g_cm3, 4),
            'cost_usd_per_kg': round(self.cost_usd_per_kg, 4),
            'machinability_factor': round(self.machinability_factor, 4),
            'scrap_recovery_rate': round(self.scrap_recovery_rate, 4),
        }


RAW_MATERIAL_COSTS: dict[str, RawMaterialCost] = {
    'aluminum_6061': RawMaterialCost('aluminum_6061', 'Aluminum 6061-T6', 2.70, 6.50, 1.00, 0.15),
    'steel_1018': RawMaterialCost('steel_1018', 'Carbon Steel 1018', 7.87, 2.80, 1.45, 0.10),
    'stainless_304': RawMaterialCost('stainless_304', 'Stainless Steel 304', 8.00, 5.80, 1.85, 0.12),
    'titanium_ti64': RawMaterialCost('titanium_ti64', 'Titanium Ti-6Al-4V', 4.43, 68.00, 3.00, 0.15),
    'abs_resin': RawMaterialCost('abs_resin', 'ABS Thermoplastic Resin', 1.05, 3.40, 0.65, 0.0),
    'pa12_powder': RawMaterialCost('pa12_powder', 'PA12 Nylon Sintering Powder', 1.01, 62.00, 0.80, 0.0),
}


def resolve_material(material: str | RawMaterialCost) -> RawMaterialCost:
    """Resolve a material preset key or :class:`RawMaterialCost`."""
    if isinstance(material, RawMaterialCost):
        return material
    if not isinstance(material, str):
        raise TypeError(
            f'material must be a preset name (str) or RawMaterialCost, '
            f'got {type(material).__name__}.'
        )
    norm = material.strip().lower().replace('-', '_').replace(' ', '_')
    if norm not in RAW_MATERIAL_COSTS:
        known = ', '.join(sorted(RAW_MATERIAL_COSTS))
        raise KeyError(f'Unknown material {material!r}. Available: {known}.')
    return RAW_MATERIAL_COSTS[norm]


@dataclass(frozen=True)
class _ProcessModel:
    key: str
    hourly_rate_usd: float
    default_setup_usd: float
    default_tooling_usd: float


_PROCESS_MODELS: dict[str, _ProcessModel] = {
    'cnc_3axis': _ProcessModel('cnc_3axis', 85.0, 180.0, 120.0),
    'sheet_metal': _ProcessModel('sheet_metal', 70.0, 120.0, 80.0),
    'injection_molding': _ProcessModel('injection_molding', 65.0, 350.0, 8500.0),
    'am_fdm': _ProcessModel('am_fdm', 12.0, 15.0, 0.0),
    'am_dmls': _ProcessModel('am_dmls', 110.0, 140.0, 0.0),
}

VALID_PROCESSES: tuple[str, ...] = tuple(_PROCESS_MODELS)


def _resolve_process(process: str) -> _ProcessModel:
    if not isinstance(process, str):
        raise TypeError(f'process must be a str, got {type(process).__name__}.')
    norm = process.strip().lower().replace('-', '_').replace(' ', '_')
    if norm not in _PROCESS_MODELS:
        known = ', '.join(VALID_PROCESSES)
        raise ValueError(f'Unknown process {process!r}. Supported: {known}.')
    return _PROCESS_MODELS[norm]


@dataclass(frozen=True)
class VolumePricePoint:
    """Unit and total lot cost at a specific production quantity."""

    quantity: int
    unit_cost_usd: float
    total_cost_usd: float
    amortized_nre_per_unit_usd: float

    def to_dict(self) -> dict[str, Any]:
        return {
            'quantity': self.quantity,
            'unit_cost_usd': round(self.unit_cost_usd, 4),
            'total_cost_usd': round(self.total_cost_usd, 2),
            'amortized_nre_per_unit_usd': round(self.amortized_nre_per_unit_usd, 4),
        }


@dataclass(frozen=True)
class CostBreakdown:
    """Detailed manufacturing should-cost breakdown and volume curve."""

    process: str
    material_key: str
    quantity: int
    complexity_factor: float
    part_volume_cm3: float
    bounding_volume_cm3: float
    part_mass_kg: float
    stock_mass_kg: float
    buy_to_fly_ratio: float
    raw_material_cost_usd: float
    scrap_cost_usd: float
    net_material_cost_usd: float
    cycle_time_min: float
    machine_cost_usd: float
    setup_cost_usd: float
    tooling_cost_usd: float
    amortized_setup_per_unit_usd: float
    amortized_tooling_per_unit_usd: float
    unit_cost_usd: float
    total_cost_usd: float
    volume_curve: tuple[VolumePricePoint, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            'process': self.process, 'material_key': self.material_key,
            'quantity': self.quantity, 'complexity_factor': round(self.complexity_factor, 4),
            'part_volume_cm3': round(self.part_volume_cm3, 4), 'bounding_volume_cm3': round(self.bounding_volume_cm3, 4),
            'part_mass_kg': round(self.part_mass_kg, 6), 'stock_mass_kg': round(self.stock_mass_kg, 6),
            'buy_to_fly_ratio': round(self.buy_to_fly_ratio, 4),
            'raw_material_cost_usd': round(self.raw_material_cost_usd, 4), 'scrap_cost_usd': round(self.scrap_cost_usd, 4),
            'net_material_cost_usd': round(self.net_material_cost_usd, 4),
            'cycle_time_min': round(self.cycle_time_min, 4), 'machine_cost_usd': round(self.machine_cost_usd, 4),
            'setup_cost_usd': round(self.setup_cost_usd, 2), 'tooling_cost_usd': round(self.tooling_cost_usd, 2),
            'amortized_setup_per_unit_usd': round(self.amortized_setup_per_unit_usd, 4),
            'amortized_tooling_per_unit_usd': round(self.amortized_tooling_per_unit_usd, 4),
            'unit_cost_usd': round(self.unit_cost_usd, 4), 'total_cost_usd': round(self.total_cost_usd, 2),
            'volume_curve': [pt.to_dict() for pt in self.volume_curve],
        }


def _compute_unit_economics(
    proc: _ProcessModel,
    mat: RawMaterialCost,
    part_vol_cm3: float,
    bbox_vol_cm3: float,
    complexity: float,
    setup_usd: float,
    tooling_usd: float,
) -> tuple[float, float, float, float, float, float]:
    """Return (part_kg, stock_kg, raw_mat_usd, scrap_usd, net_mat_usd, base_cycle_min)."""
    part_kg = (part_vol_cm3 * mat.density_g_cm3) / 1000.0
    if proc.key == 'cnc_3axis':
        stock_vol = bbox_vol_cm3 * 1.10
        removed_vol = max(0.0, stock_vol - part_vol_cm3)
        mrr_cm3_min = 12.0 / mat.machinability_factor
        finish_min = (1.8 + 0.14 * (part_vol_cm3 ** (2.0 / 3.0))) * mat.machinability_factor
        base_cycle_min = (removed_vol / mrr_cm3_min + finish_min) * complexity
    elif proc.key == 'sheet_metal':
        stock_vol = min(bbox_vol_cm3 * 1.05, part_vol_cm3 * 1.25)
        stock_vol = max(stock_vol, part_vol_cm3 * 1.12)
        base_cycle_min = (1.2 + 0.03 * part_vol_cm3) * complexity * (0.7 + 0.3 * mat.machinability_factor)
    elif proc.key == 'injection_molding':
        stock_vol = part_vol_cm3 * 1.08
        base_cycle_min = ((16.0 + 0.10 * part_vol_cm3) * complexity) / 60.0
    elif proc.key == 'am_fdm':
        stock_vol = part_vol_cm3 * 1.15
        base_cycle_min = (part_vol_cm3 / 0.30 + 6.0) * (0.85 + 0.15 * complexity)
    else:  # am_dmls
        stock_vol = part_vol_cm3 * 1.20
        base_cycle_min = (part_vol_cm3 / 0.36 + 10.0) * (0.85 + 0.15 * complexity)

    stock_kg = (stock_vol * mat.density_g_cm3) / 1000.0
    scrap_kg = max(0.0, stock_kg - part_kg)
    raw_mat_usd = part_kg * mat.cost_usd_per_kg
    scrap_usd = scrap_kg * mat.cost_usd_per_kg * (1.0 - mat.scrap_recovery_rate)
    net_mat_usd = raw_mat_usd + scrap_usd
    return part_kg, stock_kg, raw_mat_usd, scrap_usd, net_mat_usd, base_cycle_min


def _unit_cost_at_qty(
    net_mat_usd: float,
    base_cycle_min: float,
    hourly_rate_usd: float,
    setup_usd: float,
    tooling_usd: float,
    qty: int,
) -> tuple[float, float, float, float]:
    """Return (cycle_min, machine_usd, unit_cost_usd, nre_per_unit_usd)."""
    vol_efficiency = 1.0 / (1.0 + 0.04 * math.log10(qty))
    cycle_min = base_cycle_min * vol_efficiency
    machine_usd = (cycle_min / 60.0) * hourly_rate_usd
    nre_per_unit = (setup_usd + tooling_usd) / qty
    unit_cost = net_mat_usd + machine_usd + nre_per_unit
    return cycle_min, machine_usd, unit_cost, nre_per_unit


def estimate_manufacturing_cost(
    process: str = 'cnc_3axis',
    part_volume_cm3: float = 50.0,
    bounding_volume_cm3: float = 120.0,
    material: str | RawMaterialCost = 'aluminum_6061',
    quantity: int = 100,
    complexity_factor: float = 1.0,
    setup_cost_usd: float | None = None,
    tooling_cost_usd: float | None = None,
) -> CostBreakdown:
    """Estimate per-unit and lot manufacturing cost plus deterministic volume curve."""
    proc = _resolve_process(process)
    mat = resolve_material(material)
    p_vol = _req_pos_float(part_volume_cm3, 'part_volume_cm3')
    b_vol = _req_pos_float(bounding_volume_cm3, 'bounding_volume_cm3')
    if b_vol < p_vol:
        raise ValueError(
            f'bounding_volume_cm3 ({b_vol}) must be >= part_volume_cm3 ({p_vol}).'
        )
    qty = _req_pos_int(quantity, 'quantity')
    comp = _req_pos_float(complexity_factor, 'complexity_factor')

    setup_usd = (
        proc.default_setup_usd if setup_cost_usd is None
        else _req_nonneg_float(setup_cost_usd, 'setup_cost_usd')
    )
    tooling_usd = (
        proc.default_tooling_usd * (comp if proc.key == 'injection_molding' else 1.0)
        if tooling_cost_usd is None
        else _req_nonneg_float(tooling_cost_usd, 'tooling_cost_usd')
    )

    part_kg, stock_kg, raw_mat, scrap_usd, net_mat, base_cycle = _compute_unit_economics(
        proc, mat, p_vol, b_vol, comp, setup_usd, tooling_usd,
    )
    cycle_min, mach_usd, unit_usd, _ = _unit_cost_at_qty(
        net_mat, base_cycle, proc.hourly_rate_usd, setup_usd, tooling_usd, qty,
    )

    curve: list[VolumePricePoint] = []
    for tier_q in DEFAULT_VOLUME_TIERS:
        _, _, tier_u, tier_nre = _unit_cost_at_qty(
            net_mat, base_cycle, proc.hourly_rate_usd, setup_usd, tooling_usd, tier_q,
        )
        curve.append(VolumePricePoint(
            quantity=tier_q,
            unit_cost_usd=tier_u,
            total_cost_usd=tier_u * tier_q,
            amortized_nre_per_unit_usd=tier_nre,
        ))

    return CostBreakdown(
        process=proc.key, material_key=mat.key, quantity=qty, complexity_factor=comp,
        part_volume_cm3=p_vol, bounding_volume_cm3=b_vol,
        part_mass_kg=part_kg, stock_mass_kg=stock_kg, buy_to_fly_ratio=stock_kg / part_kg,
        raw_material_cost_usd=raw_mat, scrap_cost_usd=scrap_usd, net_material_cost_usd=net_mat,
        cycle_time_min=cycle_min, machine_cost_usd=mach_usd,
        setup_cost_usd=setup_usd, tooling_cost_usd=tooling_usd,
        amortized_setup_per_unit_usd=setup_usd / qty,
        amortized_tooling_per_unit_usd=tooling_usd / qty,
        unit_cost_usd=unit_usd, total_cost_usd=unit_usd * qty,
        volume_curve=tuple(curve),
    )


@dataclass(frozen=True)
class ProcessBreakeven:
    """Quantity crossover where a lower-variable-cost process overtakes another."""

    process_low_vol: str
    process_high_vol: str
    crossover_quantity: int
    unit_cost_at_crossover_usd: float

    def to_dict(self) -> dict[str, Any]:
        return {
            'process_low_vol': self.process_low_vol,
            'process_high_vol': self.process_high_vol,
            'crossover_quantity': self.crossover_quantity,
            'unit_cost_at_crossover_usd': round(self.unit_cost_at_crossover_usd, 4),
        }


@dataclass(frozen=True)
class ProcessComparisonResult:
    """Multi-process cost comparison across quantity tiers with breakeven points."""

    material_key: str
    part_volume_cm3: float
    bounding_volume_cm3: float
    complexity_factor: float
    quantities: tuple[int, ...]
    processes: tuple[str, ...]
    unit_costs_by_process: dict[str, dict[int, float]]
    winner_by_quantity: dict[int, str]
    lowest_unit_cost_by_quantity: dict[int, float]
    breakevens: tuple[ProcessBreakeven, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            'material_key': self.material_key,
            'part_volume_cm3': round(self.part_volume_cm3, 4),
            'bounding_volume_cm3': round(self.bounding_volume_cm3, 4),
            'complexity_factor': round(self.complexity_factor, 4),
            'quantities': list(self.quantities),
            'processes': list(self.processes),
            'unit_costs_by_process': {
                p: {str(q): round(c, 4) for q, c in qmap.items()}
                for p, qmap in self.unit_costs_by_process.items()
            },
            'winner_by_quantity': {str(q): w for q, w in self.winner_by_quantity.items()},
            'lowest_unit_cost_by_quantity': {
                str(q): round(c, 4) for q, c in self.lowest_unit_cost_by_quantity.items()
            },
            'breakevens': [b.to_dict() for b in self.breakevens],
        }


def compare_processes(
    part_volume_cm3: float,
    bounding_volume_cm3: float,
    material: str | RawMaterialCost,
    quantities: Sequence[int] = DEFAULT_VOLUME_TIERS,
    processes: Sequence[str] = ('am_fdm', 'cnc_3axis', 'injection_molding'),
    complexity_factor: float = 1.0,
) -> ProcessComparisonResult:
    """Compare manufacturing processes across quantity tiers and locate breakevens."""
    if not quantities:
        raise ValueError('quantities must be non-empty.')
    if not processes:
        raise ValueError('processes must be non-empty.')

    q_sorted = tuple(sorted({_req_pos_int(q, 'quantity') for q in quantities}))
    p_keys = tuple(dict.fromkeys(_resolve_process(p).key for p in processes))
    mat = resolve_material(material)

    costs: dict[str, dict[int, float]] = {p: {} for p in p_keys}
    for p in p_keys:
        for q in q_sorted:
            costs[p][q] = estimate_manufacturing_cost(
                p, part_volume_cm3, bounding_volume_cm3, mat, q, complexity_factor,
            ).unit_cost_usd

    winners = {q: min(p_keys, key=lambda p: costs[p][q]) for q in q_sorted}
    lowest = {q: costs[winners[q]][q] for q in q_sorted}

    breakevens: list[ProcessBreakeven] = []
    for i in range(len(q_sorted) - 1):
        q_lo, q_hi = q_sorted[i], q_sorted[i + 1]
        w_lo, w_hi = winners[q_lo], winners[q_hi]
        if w_lo == w_hi:
            continue
        lo, hi = q_lo, q_hi
        while lo < hi:
            mid = (lo + hi) // 2
            c_lo = estimate_manufacturing_cost(
                w_lo, part_volume_cm3, bounding_volume_cm3, mat, mid, complexity_factor,
            ).unit_cost_usd
            c_hi = estimate_manufacturing_cost(
                w_hi, part_volume_cm3, bounding_volume_cm3, mat, mid, complexity_factor,
            ).unit_cost_usd
            if c_hi <= c_lo:
                hi = mid
            else:
                lo = mid + 1
        cross_cost = estimate_manufacturing_cost(
            w_hi, part_volume_cm3, bounding_volume_cm3, mat, lo, complexity_factor,
        ).unit_cost_usd
        breakevens.append(ProcessBreakeven(w_lo, w_hi, lo, cross_cost))

    return ProcessComparisonResult(
        material_key=mat.key, part_volume_cm3=float(part_volume_cm3),
        bounding_volume_cm3=float(bounding_volume_cm3),
        complexity_factor=float(complexity_factor),
        quantities=q_sorted, processes=p_keys, unit_costs_by_process=costs,
        winner_by_quantity=winners, lowest_unit_cost_by_quantity=lowest,
        breakevens=tuple(breakevens),
    )


__all__ = [
    'DEFAULT_VOLUME_TIERS',
    'VALID_PROCESSES',
    'RawMaterialCost',
    'RAW_MATERIAL_COSTS',
    'resolve_material',
    'VolumePricePoint',
    'CostBreakdown',
    'estimate_manufacturing_cost',
    'ProcessBreakeven',
    'ProcessComparisonResult',
    'compare_processes',
]
