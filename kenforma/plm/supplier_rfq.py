"""PLM v6 supplier RFQ / AVL quote comparison, landed-cost rollup & should-cost sensitivity.

Pure-Python module with zero OCC, PyQt6, or OpenGL imports:
- Multi-vendor BOM RFQ evaluation across price-break tiers (prototype/pilot/production).
- NRE tooling amortization, freight, lead-time penalty, and landed cost rollup.
- Weighted vendor scorecard (price, lead time, quality PPM, AVL status).
- Should-cost variance and ``+/-`` raw-material & labor rate sensitivity matrix.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Sequence

VALID_AVL_STATUSES = ('preferred', 'approved', 'conditional', 'unapproved')
AVL_STATUS_SCORE: dict[str, float] = {
    'preferred': 100.0,
    'approved': 85.0,
    'conditional': 60.0,
    'unapproved': 20.0,
}


def _finite_nonneg(val: Any, name: str, *, strictly_pos: bool = False) -> float:
    fval = float(val)
    if not math.isfinite(fval):
        raise ValueError(f'{name} must be finite, got {val!r}.')
    if strictly_pos:
        if fval <= 0.0:
            raise ValueError(f'{name} must be > 0, got {val!r}.')
    elif fval < 0.0:
        raise ValueError(f'{name} must be >= 0, got {val!r}.')
    return fval


@dataclass(frozen=True)
class PriceBreakTier:
    """Quantity price-break tier for a supplier quote."""

    min_qty: int
    unit_price_usd: float

    def __post_init__(self) -> None:
        if int(self.min_qty) < 1:
            raise ValueError(f'min_qty must be >= 1, got {self.min_qty!r}.')
        _finite_nonneg(self.unit_price_usd, 'unit_price_usd', strictly_pos=True)
        object.__setattr__(self, 'min_qty', int(self.min_qty))
        object.__setattr__(self, 'unit_price_usd', float(self.unit_price_usd))


def _tier_sort_key(tier: PriceBreakTier) -> int:
    return tier.min_qty


@dataclass(frozen=True)
class SupplierQuote:
    """One vendor's RFQ submission with price-break tiers, NRE, lead time, and AVL status."""

    vendor_id: str
    vendor_name: str
    part_number: str
    tiers: tuple[PriceBreakTier, ...]
    nre_tooling_usd: float = 0.0
    lead_time_days: float = 14.0
    freight_pct: float = 3.0
    quality_ppm: float = 150.0
    avl_status: str = 'approved'

    def __post_init__(self) -> None:
        if not str(self.vendor_id).strip():
            raise ValueError('vendor_id must be a non-empty string.')
        if not str(self.vendor_name).strip():
            raise ValueError('vendor_name must be a non-empty string.')
        if not str(self.part_number).strip():
            raise ValueError('part_number must be a non-empty string.')
        if not self.tiers:
            raise ValueError('tiers must be a non-empty sequence of PriceBreakTier.')
        ordered = tuple(sorted(self.tiers, key=_tier_sort_key))
        object.__setattr__(self, 'tiers', ordered)
        _finite_nonneg(self.nre_tooling_usd, 'nre_tooling_usd')
        _finite_nonneg(self.lead_time_days, 'lead_time_days', strictly_pos=True)
        _finite_nonneg(self.freight_pct, 'freight_pct')
        _finite_nonneg(self.quality_ppm, 'quality_ppm')
        avl = str(self.avl_status).strip().lower()
        if avl not in VALID_AVL_STATUSES:
            raise ValueError(f'avl_status must be one of {VALID_AVL_STATUSES}, got {self.avl_status!r}.')
        object.__setattr__(self, 'avl_status', avl)

    def unit_price_for_qty(self, qty: int) -> float:
        q = int(qty)
        if q < self.tiers[0].min_qty:
            raise ValueError(
                f'Order qty {q} is below MOQ {self.tiers[0].min_qty} for vendor {self.vendor_id!r}.'
            )
        chosen = self.tiers[0].unit_price_usd
        for tier in self.tiers:
            if q >= tier.min_qty:
                chosen = tier.unit_price_usd
        return chosen


@dataclass(frozen=True)
class RFQScoreWeights:
    """Relative scorecard weights for vendor ranking."""

    price: float = 0.45
    lead_time: float = 0.20
    quality: float = 0.20
    avl: float = 0.15

    def __post_init__(self) -> None:
        total = (
            _finite_nonneg(self.price, 'price')
            + _finite_nonneg(self.lead_time, 'lead_time')
            + _finite_nonneg(self.quality, 'quality')
            + _finite_nonneg(self.avl, 'avl')
        )
        if total <= 0.0:
            raise ValueError('Sum of RFQScoreWeights must be > 0.')


@dataclass(frozen=True)
class EvaluatedQuote:
    """Evaluated landed cost and weighted scorecard entry for one vendor."""

    vendor_id: str
    vendor_name: str
    part_number: str
    order_qty: int
    tier_unit_price_usd: float
    amortized_nre_usd: float
    freight_usd_per_unit: float
    lead_time_penalty_usd_per_unit: float
    landed_unit_cost_usd: float
    total_order_cost_usd: float
    lead_time_days: float
    quality_ppm: float
    avl_status: str
    weighted_score: float
    should_cost_variance_pct: float | None

    def to_dict(self) -> dict[str, Any]:
        return {
            'vendor_id': self.vendor_id,
            'vendor_name': self.vendor_name,
            'part_number': self.part_number,
            'order_qty': self.order_qty,
            'tier_unit_price_usd': round(self.tier_unit_price_usd, 4),
            'amortized_nre_usd': round(self.amortized_nre_usd, 4),
            'freight_usd_per_unit': round(self.freight_usd_per_unit, 4),
            'lead_time_penalty_usd_per_unit': round(self.lead_time_penalty_usd_per_unit, 4),
            'landed_unit_cost_usd': round(self.landed_unit_cost_usd, 4),
            'total_order_cost_usd': round(self.total_order_cost_usd, 4),
            'lead_time_days': round(self.lead_time_days, 2),
            'quality_ppm': round(self.quality_ppm, 2),
            'avl_status': self.avl_status,
            'weighted_score': round(self.weighted_score, 4),
            'should_cost_variance_pct': (
                None if self.should_cost_variance_pct is None else round(self.should_cost_variance_pct, 4)
            ),
        }


@dataclass(frozen=True)
class RFQComparisonReport:
    """Ranked multi-vendor RFQ comparison report."""

    part_number: str
    order_qty: int
    target_lead_time_days: float
    should_cost_usd: float | None
    ranked_quotes: tuple[EvaluatedQuote, ...]
    winner_vendor_id: str

    def to_dict(self) -> dict[str, Any]:
        return {
            'part_number': self.part_number,
            'order_qty': self.order_qty,
            'target_lead_time_days': round(self.target_lead_time_days, 2),
            'should_cost_usd': None if self.should_cost_usd is None else round(self.should_cost_usd, 4),
            'winner_vendor_id': self.winner_vendor_id,
            'ranked_quotes': [q.to_dict() for q in self.ranked_quotes],
        }

    def to_markdown(self) -> str:
        lines = [
            f'# Supplier RFQ Comparison — {self.part_number} (Qty {self.order_qty})',
            '',
            f'- **Recommended Winner:** `{self.winner_vendor_id}`',
            f'- **Target Lead Time:** {self.target_lead_time_days:.1f} days',
        ]
        if self.should_cost_usd is not None:
            lines.append(f'- **Should-Cost Benchmark:** ${self.should_cost_usd:.2f}/unit')
        lines.extend([
            '',
            '| Rank | Vendor | AVL | Tier $/u | NRE $/u | Landed $/u | Lead (d) | PPM | Score |',
            '|---:|---|---|---:|---:|---:|---:|---:|---:|',
        ])
        for rank, q in enumerate(self.ranked_quotes, 1):
            lines.append(
                f'| {rank} | {q.vendor_name} ({q.vendor_id}) | {q.avl_status} | '
                f'${q.tier_unit_price_usd:.2f} | ${q.amortized_nre_usd:.2f} | '
                f'${q.landed_unit_cost_usd:.2f} | {q.lead_time_days:.1f} | '
                f'{q.quality_ppm:.0f} | {q.weighted_score:.1f} |'
            )
        return '\n'.join(lines)


def _quote_rank_key(item: EvaluatedQuote) -> tuple[float, float]:
    return (-item.weighted_score, item.landed_unit_cost_usd)


def evaluate_rfq_quotes(
    quotes: Sequence[SupplierQuote],
    order_qty: int,
    *,
    target_lead_time_days: float = 14.0,
    late_penalty_usd_per_day_per_unit: float = 0.0,
    should_cost_usd: float | None = None,
    weights: RFQScoreWeights | None = None,
    require_avl_approved: bool = False,
) -> RFQComparisonReport:
    """Evaluate, score, and rank supplier RFQ quotes at ``order_qty``."""
    qty = int(order_qty)
    if qty < 1:
        raise ValueError(f'order_qty must be >= 1, got {order_qty!r}.')
    target_lt = _finite_nonneg(target_lead_time_days, 'target_lead_time_days', strictly_pos=True)
    late_pen = _finite_nonneg(late_penalty_usd_per_day_per_unit, 'late_penalty_usd_per_day_per_unit')
    sc = None if should_cost_usd is None else _finite_nonneg(should_cost_usd, 'should_cost_usd', strictly_pos=True)
    w = RFQScoreWeights() if weights is None else weights

    eligible = [
        q for q in quotes if (not require_avl_approved or q.avl_status in ('preferred', 'approved'))
    ]
    if not eligible:
        raise ValueError('No eligible supplier quotes to evaluate.')

    part_numbers = {q.part_number for q in eligible}
    if len(part_numbers) > 1:
        raise ValueError(f'All quotes in an RFQ comparison must match one part_number, got {sorted(part_numbers)}.')
    part_number = eligible[0].part_number

    raw_rows: list[tuple[SupplierQuote, float, float, float, float, float]] = []
    for q in eligible:
        tier_p = q.unit_price_for_qty(qty)
        nre_u = float(q.nre_tooling_usd) / qty
        freight_u = tier_p * (float(q.freight_pct) / 100.0)
        pen_u = max(0.0, float(q.lead_time_days) - target_lt) * late_pen
        landed_u = tier_p + nre_u + freight_u + pen_u
        raw_rows.append((q, tier_p, nre_u, freight_u, pen_u, landed_u))

    best_landed = min(r[5] for r in raw_rows)
    best_lt = min(float(r[0].lead_time_days) for r in raw_rows)
    w_sum = w.price + w.lead_time + w.quality + w.avl

    evaluated: list[EvaluatedQuote] = []
    for q, tier_p, nre_u, freight_u, pen_u, landed_u in raw_rows:
        s_price = 100.0 * (best_landed / landed_u)
        s_lt = 100.0 * (best_lt / float(q.lead_time_days))
        s_qual = 100.0 / (1.0 + float(q.quality_ppm) / 500.0)
        s_avl = AVL_STATUS_SCORE[q.avl_status]
        score = (w.price * s_price + w.lead_time * s_lt + w.quality * s_qual + w.avl * s_avl) / w_sum
        var_pct = None if sc is None else ((landed_u - sc) / sc) * 100.0
        evaluated.append(
            EvaluatedQuote(
                vendor_id=q.vendor_id,
                vendor_name=q.vendor_name,
                part_number=q.part_number,
                order_qty=qty,
                tier_unit_price_usd=tier_p,
                amortized_nre_usd=nre_u,
                freight_usd_per_unit=freight_u,
                lead_time_penalty_usd_per_unit=pen_u,
                landed_unit_cost_usd=landed_u,
                total_order_cost_usd=landed_u * qty,
                lead_time_days=float(q.lead_time_days),
                quality_ppm=float(q.quality_ppm),
                avl_status=q.avl_status,
                weighted_score=score,
                should_cost_variance_pct=var_pct,
            )
        )

    ranked = tuple(sorted(evaluated, key=_quote_rank_key))
    return RFQComparisonReport(
        part_number=part_number,
        order_qty=qty,
        target_lead_time_days=target_lt,
        should_cost_usd=sc,
        ranked_quotes=ranked,
        winner_vendor_id=ranked[0].vendor_id,
    )


@dataclass(frozen=True)
class SensitivityScenario:
    """One raw-material & labor rate swing scenario."""

    material_swing_pct: float
    labor_swing_pct: float
    unit_cost_usd: float
    delta_pct: float

    def to_dict(self) -> dict[str, Any]:
        return {
            'material_swing_pct': round(self.material_swing_pct, 2),
            'labor_swing_pct': round(self.labor_swing_pct, 2),
            'unit_cost_usd': round(self.unit_cost_usd, 4),
            'delta_pct': round(self.delta_pct, 4),
        }


@dataclass(frozen=True)
class ShouldCostSensitivityResult:
    """Should-cost sensitivity envelope over material and labor rate swings."""

    base_should_cost_usd: float
    material_share_pct: float
    labor_share_pct: float
    overhead_share_pct: float
    scenarios: tuple[SensitivityScenario, ...]
    min_unit_cost_usd: float
    max_unit_cost_usd: float

    def to_dict(self) -> dict[str, Any]:
        return {
            'base_should_cost_usd': round(self.base_should_cost_usd, 4),
            'material_share_pct': round(self.material_share_pct, 2),
            'labor_share_pct': round(self.labor_share_pct, 2),
            'overhead_share_pct': round(self.overhead_share_pct, 2),
            'min_unit_cost_usd': round(self.min_unit_cost_usd, 4),
            'max_unit_cost_usd': round(self.max_unit_cost_usd, 4),
            'scenarios': [s.to_dict() for s in self.scenarios],
        }


def analyze_should_cost_sensitivity(
    base_material_usd: float,
    base_labor_usd: float,
    base_overhead_usd: float,
    material_swings_pct: Sequence[float] = (-15.0, 0.0, 15.0, 30.0),
    labor_swings_pct: Sequence[float] = (-10.0, 0.0, 10.0, 20.0),
) -> ShouldCostSensitivityResult:
    """Evaluate should-cost unit-price sensitivity across material and labor rate swings."""
    mat = _finite_nonneg(base_material_usd, 'base_material_usd')
    lab = _finite_nonneg(base_labor_usd, 'base_labor_usd')
    ovh = _finite_nonneg(base_overhead_usd, 'base_overhead_usd')
    base = mat + lab + ovh
    if base <= 0.0:
        raise ValueError('Total base should-cost must be > 0.')
    if not material_swings_pct or not labor_swings_pct:
        raise ValueError('Swing sequences must be non-empty.')

    scenarios: list[SensitivityScenario] = []
    for ms in material_swings_pct:
        ms_f = float(ms)
        for ls in labor_swings_pct:
            ls_f = float(ls)
            cost = mat * (1.0 + ms_f / 100.0) + lab * (1.0 + ls_f / 100.0) + ovh
            delta = ((cost - base) / base) * 100.0
            scenarios.append(SensitivityScenario(ms_f, ls_f, cost, delta))

    costs = [s.unit_cost_usd for s in scenarios]
    return ShouldCostSensitivityResult(
        base_should_cost_usd=base,
        material_share_pct=100.0 * mat / base,
        labor_share_pct=100.0 * lab / base,
        overhead_share_pct=100.0 * ovh / base,
        scenarios=tuple(scenarios),
        min_unit_cost_usd=min(costs),
        max_unit_cost_usd=max(costs),
    )
