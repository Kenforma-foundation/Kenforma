"""PLM v11: Spare-Parts Provisioning (Poisson Stockout Risk) & 10-Year NPV TCO.

Pure-Python lifecycle & logistics engineering module (zero OCC / PyQt6 / OpenGL):
- Fleet Poisson failure demand during replenishment lead time, exact cumulative
  Poisson fill-rate P(D <= S), optimal spare stock S* for target fill-rate,
  stockout risk, and expected backorders.
- Multi-year discounted NPV Total Cost of Ownership (CapEx + initial spares +
  annual energy, preventive maintenance, spares holding, corrective replacement,
  and downtime penalty minus discounted salvage value), EAC & Markdown dossier.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
import math
from typing import Any, Sequence


def _positive(val: float, name: str) -> float:
    out = float(val)
    if not math.isfinite(out) or out <= 0.0:
        raise ValueError(f"{name} must be finite and > 0, got {val!r}")
    return out


def _non_negative(val: float, name: str) -> float:
    out = float(val)
    if not math.isfinite(out) or out < 0.0:
        raise ValueError(f"{name} must be finite and >= 0, got {val!r}")
    return out


def poisson_cdf(k: int, lam: float) -> float:
    """Exact cumulative Poisson probability P(D <= k) for mean demand lam >= 0."""
    if isinstance(k, bool) or not isinstance(k, int) or k < 0:
        raise ValueError(f"k must be an integer >= 0, got {k!r}")
    mu = _non_negative(lam, "lam")
    if mu == 0.0:
        return 1.0
    total = 0.0
    log_mu = math.log(mu)
    for i in range(k + 1):
        total += math.exp(-mu + i * log_mu - math.lgamma(i + 1))
    return min(1.0, max(0.0, total))


@dataclass(frozen=True)
class SparePartSpec:
    """Line-replaceable unit (LRU) reliability, lead-time, and cost specification."""

    part_number: str
    name: str
    qty_per_unit: int = 1
    mtbf_hours: float = 25_000.0
    lead_time_days: float = 30.0
    unit_cost_usd: float = 450.0
    repair_labor_usd: float = 120.0
    mttr_hours: float = 4.0
    holding_rate_pct: float = 18.0


@dataclass(frozen=True)
class SparePartProvisioningResult:
    """Optimal Poisson spare stock S*, fill-rate, backorders & cost summary."""

    part_number: str
    name: str
    qty_per_unit: int
    expected_annual_failures: float
    lead_time_demand_lambda: float
    target_fill_rate: float
    optimal_stock: int
    achieved_fill_rate: float
    stockout_probability: float
    expected_backorders: float
    spares_capex_usd: float
    annual_holding_cost_usd: float
    annual_corrective_cost_usd: float
    annual_downtime_hours: float

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def optimize_spare_stock(
    spec: SparePartSpec,
    *,
    fleet_size: int,
    annual_duty_hours: float,
    target_fill_rate: float = 0.95,
) -> SparePartProvisioningResult:
    """Compute minimal spare stock S* meeting P(D <= S*) >= target_fill_rate."""
    if not spec.part_number or not spec.part_number.strip():
        raise ValueError("part_number must be non-empty")
    if isinstance(spec.qty_per_unit, bool) or not isinstance(spec.qty_per_unit, int) or spec.qty_per_unit < 1:
        raise ValueError(f"qty_per_unit must be an int >= 1, got {spec.qty_per_unit!r}")
    if isinstance(fleet_size, bool) or not isinstance(fleet_size, int) or fleet_size < 1:
        raise ValueError(f"fleet_size must be an int >= 1, got {fleet_size!r}")
    duty = _positive(annual_duty_hours, "annual_duty_hours")
    mtbf = _positive(spec.mtbf_hours, "mtbf_hours")
    lt_days = _positive(spec.lead_time_days, "lead_time_days")
    u_cost = _non_negative(spec.unit_cost_usd, "unit_cost_usd")
    labor = _non_negative(spec.repair_labor_usd, "repair_labor_usd")
    mttr = _non_negative(spec.mttr_hours, "mttr_hours")
    hold_pct = _non_negative(spec.holding_rate_pct, "holding_rate_pct")
    target = float(target_fill_rate)
    if not math.isfinite(target) or not (0.0 < target < 1.0):
        raise ValueError(f"target_fill_rate must be strictly in (0, 1), got {target_fill_rate!r}")

    annual_failures = (fleet_size * spec.qty_per_unit * duty) / mtbf
    lam_lt = annual_failures * (lt_days / 365.0)

    s_opt = 0
    cdf_s = poisson_cdf(0, lam_lt)
    while cdf_s < target and s_opt < 10_000:
        s_opt += 1
        cdf_s = poisson_cdf(s_opt, lam_lt)

    stockout_prob = 1.0 - cdf_s
    cdf_prev = poisson_cdf(s_opt - 1, lam_lt) if s_opt > 0 else 0.0
    exp_backorders = max(0.0, lam_lt * (1.0 - cdf_prev) - s_opt * stockout_prob)

    spares_capex = s_opt * u_cost
    annual_holding = spares_capex * (hold_pct / 100.0)
    annual_corrective = annual_failures * (u_cost + labor)
    # Expected downtime = active repair + stockout replenishment wait
    annual_downtime_h = annual_failures * (mttr + stockout_prob * (0.5 * lt_days * 24.0))

    return SparePartProvisioningResult(
        part_number=spec.part_number,
        name=spec.name,
        qty_per_unit=spec.qty_per_unit,
        expected_annual_failures=annual_failures,
        lead_time_demand_lambda=lam_lt,
        target_fill_rate=target,
        optimal_stock=s_opt,
        achieved_fill_rate=cdf_s,
        stockout_probability=stockout_prob,
        expected_backorders=exp_backorders,
        spares_capex_usd=spares_capex,
        annual_holding_cost_usd=annual_holding,
        annual_corrective_cost_usd=annual_corrective,
        annual_downtime_hours=annual_downtime_h,
    )


@dataclass(frozen=True)
class TCOSpec:
    """Fleet multi-year NPV Total Cost of Ownership specification."""

    system_name: str
    fleet_size: int = 10
    annual_duty_hours: float = 4000.0
    horizon_years: int = 10
    discount_rate: float = 0.08
    target_fill_rate: float = 0.95
    unit_capex_usd: float = 25_000.0
    annual_energy_cost_per_unit_usd: float = 1800.0
    annual_pm_opex_per_unit_usd: float = 1200.0
    downtime_cost_usd_per_hr: float = 250.0
    salvage_value_per_unit_usd: float = 2000.0


@dataclass(frozen=True)
class TCOYearBreakdown:
    """Single-year nominal and discounted cash flow."""

    year: int
    nominal_cost_usd: float
    discount_factor: float
    discounted_cost_usd: float

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class TCOReport:
    """Aggregated Poisson spares provisioning and multi-year NPV TCO dossier."""

    system_name: str
    fleet_size: int
    horizon_years: int
    discount_rate: float
    target_fill_rate: float
    fleet_capex_usd: float
    initial_spares_capex_usd: float
    annual_energy_usd: float
    annual_pm_opex_usd: float
    annual_spares_holding_usd: float
    annual_corrective_usd: float
    annual_downtime_penalty_usd: float
    total_annual_opex_usd: float
    undiscounted_tco_usd: float
    npv_tco_usd: float
    equivalent_annual_cost_usd: float
    cost_per_operating_hour_usd: float
    spares: tuple[SparePartProvisioningResult, ...]
    cash_flows: tuple[TCOYearBreakdown, ...]

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["spares"] = [s.to_dict() for s in self.spares]
        data["cash_flows"] = [c.to_dict() for c in self.cash_flows]
        return data

    def to_markdown(self) -> str:
        lines = [
            f"### Fleet Spares & {self.horizon_years}-Year NPV TCO Dossier — {self.system_name}",
            "",
            f"- **Fleet / Horizon / Discount Rate:** {self.fleet_size} units | {self.horizon_years} yr | {self.discount_rate * 100.0:.1f}%",
            f"- **Initial CapEx (Fleet + Spares):** ${self.fleet_capex_usd:,.2f} + ${self.initial_spares_capex_usd:,.2f}",
            f"- **Annual OpEx:** ${self.total_annual_opex_usd:,.2f}/yr (Energy ${self.annual_energy_usd:,.0f}, PM ${self.annual_pm_opex_usd:,.0f}, Holding ${self.annual_spares_holding_usd:,.0f}, Corrective ${self.annual_corrective_usd:,.0f}, Downtime ${self.annual_downtime_penalty_usd:,.0f})",
            f"- **NPV TCO / Undiscounted TCO:** ${self.npv_tco_usd:,.2f} / ${self.undiscounted_tco_usd:,.2f}",
            f"- **Equivalent Annual Cost (EAC) / Per Operating Hour:** ${self.equivalent_annual_cost_usd:,.2f}/yr | ${self.cost_per_operating_hour_usd:.2f}/hr",
            "",
            "| Part # | LRU | Demand lambda | S* Stock | Fill Rate | Spares CapEx ($) |",
            "|---|---|---:|---:|---:|---:|",
        ]
        for s in self.spares:
            lines.append(
                f"| {s.part_number} | {s.name} | {s.lead_time_demand_lambda:.3f} | "
                f"{s.optimal_stock} | {s.achieved_fill_rate * 100.0:.2f}% | {s.spares_capex_usd:,.2f} |"
            )
        return "\n".join(lines)


def analyze_fleet_spares_and_tco(
    tco: TCOSpec,
    spares: Sequence[SparePartSpec],
) -> TCOReport:
    """Run Poisson spare-parts optimization and multi-year discounted NPV TCO."""
    if not tco.system_name or not tco.system_name.strip():
        raise ValueError("system_name must be non-empty")
    if not spares:
        raise ValueError("spares must be non-empty")
    if isinstance(tco.fleet_size, bool) or not isinstance(tco.fleet_size, int) or tco.fleet_size < 1:
        raise ValueError(f"fleet_size must be an int >= 1, got {tco.fleet_size!r}")
    if isinstance(tco.horizon_years, bool) or not isinstance(tco.horizon_years, int) or tco.horizon_years < 1:
        raise ValueError(f"horizon_years must be an int >= 1, got {tco.horizon_years!r}")

    duty = _positive(tco.annual_duty_hours, "annual_duty_hours")
    r_disc = _non_negative(tco.discount_rate, "discount_rate")
    u_capex = _non_negative(tco.unit_capex_usd, "unit_capex_usd")
    e_yr = _non_negative(tco.annual_energy_cost_per_unit_usd, "annual_energy_cost_per_unit_usd")
    pm_yr = _non_negative(tco.annual_pm_opex_per_unit_usd, "annual_pm_opex_per_unit_usd")
    dt_rate = _non_negative(tco.downtime_cost_usd_per_hr, "downtime_cost_usd_per_hr")
    salv_u = _non_negative(tco.salvage_value_per_unit_usd, "salvage_value_per_unit_usd")

    spare_results = tuple(
        optimize_spare_stock(
            sp,
            fleet_size=tco.fleet_size,
            annual_duty_hours=duty,
            target_fill_rate=tco.target_fill_rate,
        )
        for sp in spares
    )

    fleet_capex = tco.fleet_size * u_capex
    spares_capex = sum(s.spares_capex_usd for s in spare_results)
    ann_energy = tco.fleet_size * e_yr
    ann_pm = tco.fleet_size * pm_yr
    ann_hold = sum(s.annual_holding_cost_usd for s in spare_results)
    ann_corr = sum(s.annual_corrective_cost_usd for s in spare_results)
    ann_down = sum(s.annual_downtime_hours for s in spare_results) * dt_rate
    tot_ann_opex = ann_energy + ann_pm + ann_hold + ann_corr + ann_down
    salvage_tot = tco.fleet_size * salv_u

    flows: list[TCOYearBreakdown] = [
        TCOYearBreakdown(
            year=0,
            nominal_cost_usd=fleet_capex + spares_capex,
            discount_factor=1.0,
            discounted_cost_usd=fleet_capex + spares_capex,
        )
    ]
    for yr in range(1, tco.horizon_years + 1):
        nom = tot_ann_opex - (salvage_tot if yr == tco.horizon_years else 0.0)
        df = 1.0 / ((1.0 + r_disc) ** yr)
        flows.append(TCOYearBreakdown(year=yr, nominal_cost_usd=nom, discount_factor=df, discounted_cost_usd=nom * df))

    undisc = sum(f.nominal_cost_usd for f in flows)
    npv = sum(f.discounted_cost_usd for f in flows)
    if r_disc == 0.0:
        eac = npv / tco.horizon_years
    else:
        crf = (r_disc * ((1.0 + r_disc) ** tco.horizon_years)) / (((1.0 + r_disc) ** tco.horizon_years) - 1.0)
        eac = npv * crf
    total_fleet_hours = tco.fleet_size * duty * tco.horizon_years

    return TCOReport(
        system_name=tco.system_name,
        fleet_size=tco.fleet_size,
        horizon_years=tco.horizon_years,
        discount_rate=r_disc,
        target_fill_rate=tco.target_fill_rate,
        fleet_capex_usd=fleet_capex,
        initial_spares_capex_usd=spares_capex,
        annual_energy_usd=ann_energy,
        annual_pm_opex_usd=ann_pm,
        annual_spares_holding_usd=ann_hold,
        annual_corrective_usd=ann_corr,
        annual_downtime_penalty_usd=ann_down,
        total_annual_opex_usd=tot_ann_opex,
        undiscounted_tco_usd=undisc,
        npv_tco_usd=npv,
        equivalent_annual_cost_usd=eac,
        cost_per_operating_hour_usd=npv / total_fleet_hours,
        spares=spare_results,
        cash_flows=tuple(flows),
    )
