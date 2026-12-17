"""Deterministic AI Automated Engineering Trade-Study Matrix Runner.

Evaluates multi-material (Al 6061-T6, Ti-6Al-4V, Inconel 718, CFRP) and
multi-topology (solid billet, pocketed rib, isogrid shell, lattice truss)
candidates against structural, thermal, cost, and LCA embodied-carbon
requirements, computing non-dominated Pareto fronts and Markdown/JSON reports.
Zero LLM calls and zero OCC dependencies at import time.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import asdict, dataclass
import json


@dataclass(frozen=True)
class MaterialCandidate:
    """Engineering material properties for trade-study scoring."""

    name: str
    density_kg_m3: float
    yield_strength_mpa: float
    youngs_modulus_mpa: float
    raw_cost_usd_per_kg: float
    machining_factor: float
    embodied_co2e_kg_per_kg: float
    max_service_temp_c: float


@dataclass(frozen=True)
class TopologyCandidate:
    """Structural topology archetype with mass, stress, and manufacturing factors."""

    name: str
    mass_fraction: float
    section_efficiency: float
    stress_concentration_kt: float
    mfg_cost_multiplier: float


@dataclass(frozen=True)
class TradeStudyRequirements:
    """Design requirements and normalized objective weights for a trade study."""

    study_name: str
    applied_load_n: float
    span_mm: float
    width_mm: float
    thickness_mm: float
    min_safety_factor: float = 1.5
    operating_temp_c: float = 60.0
    max_mass_kg: float | None = None
    max_cost_usd: float | None = None
    w_mass: float = 0.35
    w_cost: float = 0.25
    w_safety: float = 0.20
    w_carbon: float = 0.20


@dataclass(frozen=True)
class TradeStudyOption:
    """Evaluated `(material, topology)` design candidate."""

    option_id: str
    material: str
    topology: str
    mass_kg: float
    unit_cost_usd: float
    bending_stress_mpa: float
    safety_factor: float
    carbon_kg_co2e: float
    feasible: bool
    rejection_reasons: tuple[str, ...]
    pareto_rank: int
    weighted_score: float


@dataclass(frozen=True)
class TradeStudyReport:
    """Complete trade-study matrix with Pareto front and recommended winner."""

    study_name: str
    requirements: TradeStudyRequirements
    options: tuple[TradeStudyOption, ...]
    pareto_front: tuple[TradeStudyOption, ...]
    recommended: TradeStudyOption | None

    def to_json(self) -> str:
        payload = {
            "study_name": self.study_name,
            "requirements": asdict(self.requirements),
            "options": [asdict(o) for o in self.options],
            "pareto_front_ids": [o.option_id for o in self.pareto_front],
            "recommended_id": self.recommended.option_id if self.recommended else None,
        }
        return json.dumps(payload, indent=2, sort_keys=True)

    def to_markdown(self) -> str:
        lines = [
            f"# Engineering Trade Study: {self.study_name}",
            "",
            "| Option | Material | Topology | Mass (kg) | Cost ($) | SF | CO2e (kg) | Feasible | Pareto | Score |",
            "|---|---|---|---:|---:|---:|---:|:---:|---:|---:|",
        ]
        for o in self.options:
            feas = "YES" if o.feasible else "NO"
            lines.append(
                f"| `{o.option_id}` | {o.material} | {o.topology} | {o.mass_kg:.3f} | "
                f"{o.unit_cost_usd:.2f} | {o.safety_factor:.2f} | {o.carbon_kg_co2e:.2f} | "
                f"{feas} | {o.pareto_rank} | {o.weighted_score:.1f} |"
            )
        if self.recommended is not None:
            lines.extend([
                "",
                f"**Recommended:** `{self.recommended.option_id}` "
                f"({self.recommended.material} / {self.recommended.topology}, "
                f"score {self.recommended.weighted_score:.1f}, Pareto rank {self.recommended.pareto_rank}).",
            ])
        return "\n".join(lines) + "\n"

    def to_pareto_svg(
        self,
        *,
        title: str | None = None,
        width_px: int = 640,
        height_px: int = 420,
    ) -> str:
        """Render a deterministic XML-valid SVG Mass vs. Cost Pareto frontier chart."""
        from kenforma.ai.closed_loop_trade_study import render_pareto_svg

        pts = [
            {
                "id": o.option_id,
                "mass_kg": o.mass_kg,
                "cost_usd": o.unit_cost_usd,
                "feasible": o.feasible,
                "pareto_rank": o.pareto_rank,
                "recommended": self.recommended is not None and o.option_id == self.recommended.option_id,
            }
            for o in self.options
        ]
        return render_pareto_svg(
            pts,
            title=title or f"Pareto Frontier: {self.study_name}",
            width_px=width_px,
            height_px=height_px,
        )


DEFAULT_MATERIALS: tuple[MaterialCandidate, ...] = (
    MaterialCandidate("Al-6061-T6", 2700.0, 276.0, 68_900.0, 6.5, 1.0, 11.5, 150.0),
    MaterialCandidate("Ti-6Al-4V", 4430.0, 880.0, 113_800.0, 48.0, 2.4, 36.0, 400.0),
    MaterialCandidate("Inconel-718", 8190.0, 1035.0, 200_000.0, 68.0, 3.2, 24.0, 650.0),
    MaterialCandidate("CFRP-IM7", 1580.0, 620.0, 145_000.0, 95.0, 2.8, 31.0, 180.0),
)

DEFAULT_TOPOLOGIES: tuple[TopologyCandidate, ...] = (
    TopologyCandidate("solid_billet", 1.00, 1.00, 1.05, 1.00),
    TopologyCandidate("pocketed_rib", 0.58, 0.88, 1.18, 1.35),
    TopologyCandidate("isogrid_shell", 0.44, 0.80, 1.25, 1.85),
    TopologyCandidate("lattice_truss", 0.36, 0.72, 1.32, 2.40),
)


def _dominates(a: dict[str, float], b: dict[str, float]) -> bool:
    """Return True iff candidate `a` Pareto-dominates `b` (min mass/cost/carbon, max SF)."""
    better_or_eq = (
        a["mass_kg"] <= b["mass_kg"]
        and a["unit_cost_usd"] <= b["unit_cost_usd"]
        and a["carbon_kg_co2e"] <= b["carbon_kg_co2e"]
        and a["safety_factor"] >= b["safety_factor"]
    )
    strictly_better = (
        a["mass_kg"] < b["mass_kg"]
        or a["unit_cost_usd"] < b["unit_cost_usd"]
        or a["carbon_kg_co2e"] < b["carbon_kg_co2e"]
        or a["safety_factor"] > b["safety_factor"]
    )
    return better_or_eq and strictly_better


def _compute_pareto_ranks(rows: list[dict[str, float]]) -> list[int]:
    n = len(rows)
    remaining = set(range(n))
    ranks = [0] * n
    current_rank = 1
    while remaining:
        front: list[int] = []
        for i in remaining:
            if not any(_dominates(rows[j], rows[i]) for j in remaining if j != i):
                front.append(i)
        for i in front:
            ranks[i] = current_rank
            remaining.remove(i)
        current_rank += 1
    return ranks


def _norm_lower_better(val: float, lo: float, hi: float) -> float:
    return 1.0 if hi - lo <= 1e-12 else (hi - val) / (hi - lo)


def _norm_higher_better(val: float, lo: float, hi: float) -> float:
    return 1.0 if hi - lo <= 1e-12 else (val - lo) / (hi - lo)


def run_trade_study(
    req: TradeStudyRequirements,
    *,
    materials: Sequence[MaterialCandidate] = DEFAULT_MATERIALS,
    topologies: Sequence[TopologyCandidate] = DEFAULT_TOPOLOGIES,
) -> TradeStudyReport:
    """Execute a deterministic multi-material / multi-topology trade-study matrix."""
    if req.applied_load_n <= 0.0 or req.span_mm <= 0.0 or req.width_mm <= 0.0 or req.thickness_mm <= 0.0:
        raise ValueError("Load and envelope dimensions must be strictly positive")
    if not materials or not topologies:
        raise ValueError("At least one material and one topology candidate are required")

    env_vol_m3 = (req.span_mm * req.width_mm * req.thickness_mm) * 1e-9
    # Cantilever bending stress: sigma = 6 * F * L / (b * t^2)
    base_bending_mpa = (6.0 * req.applied_load_n * req.span_mm) / (req.width_mm * req.thickness_mm * req.thickness_mm)

    raw_rows: list[dict[str, float]] = []
    meta_rows: list[tuple[str, str, str, bool, tuple[str, ...]]] = []

    for mat in materials:
        for topo in topologies:
            mass_kg = env_vol_m3 * mat.density_kg_m3 * topo.mass_fraction
            billet_mass_kg = env_vol_m3 * mat.density_kg_m3
            raw_mat_cost = billet_mass_kg * mat.raw_cost_usd_per_kg
            mfg_cost = 25.0 * mat.machining_factor * topo.mfg_cost_multiplier
            unit_cost_usd = raw_mat_cost + mfg_cost
            stress_mpa = (base_bending_mpa * topo.stress_concentration_kt) / topo.section_efficiency
            sf = mat.yield_strength_mpa / max(stress_mpa, 1e-9)
            carbon_kg = billet_mass_kg * mat.embodied_co2e_kg_per_kg

            reasons: list[str] = []
            if sf < req.min_safety_factor:
                reasons.append(f"SF {sf:.2f} < {req.min_safety_factor:.2f}")
            if req.operating_temp_c > mat.max_service_temp_c:
                reasons.append(f"Temp {req.operating_temp_c:.0f}C > {mat.max_service_temp_c:.0f}C")
            if req.max_mass_kg is not None and mass_kg > req.max_mass_kg:
                reasons.append(f"Mass {mass_kg:.3f}kg > {req.max_mass_kg:.3f}kg")
            if req.max_cost_usd is not None and unit_cost_usd > req.max_cost_usd:
                reasons.append(f"Cost ${unit_cost_usd:.2f} > ${req.max_cost_usd:.2f}")

            opt_id = f"{mat.name.lower().replace('-', '_')}__{topo.name}"
            raw_rows.append({
                "mass_kg": mass_kg,
                "unit_cost_usd": unit_cost_usd,
                "bending_stress_mpa": stress_mpa,
                "safety_factor": sf,
                "carbon_kg_co2e": carbon_kg,
            })
            meta_rows.append((opt_id, mat.name, topo.name, len(reasons) == 0, tuple(reasons)))

    ranks = _compute_pareto_ranks(raw_rows)
    masses = [r["mass_kg"] for r in raw_rows]
    costs = [r["unit_cost_usd"] for r in raw_rows]
    sfs = [min(r["safety_factor"], 10.0) for r in raw_rows]
    carbons = [r["carbon_kg_co2e"] for r in raw_rows]
    w_sum = max(req.w_mass + req.w_cost + req.w_safety + req.w_carbon, 1e-9)

    options: list[TradeStudyOption] = []
    for row, (opt_id, mat_name, topo_name, feasible, reasons), rank in zip(raw_rows, meta_rows, ranks):
        score_01 = (
            req.w_mass * _norm_lower_better(row["mass_kg"], min(masses), max(masses))
            + req.w_cost * _norm_lower_better(row["unit_cost_usd"], min(costs), max(costs))
            + req.w_safety * _norm_higher_better(min(row["safety_factor"], 10.0), min(sfs), max(sfs))
            + req.w_carbon * _norm_lower_better(row["carbon_kg_co2e"], min(carbons), max(carbons))
        ) / w_sum
        options.append(
            TradeStudyOption(
                option_id=opt_id,
                material=mat_name,
                topology=topo_name,
                mass_kg=row["mass_kg"],
                unit_cost_usd=row["unit_cost_usd"],
                bending_stress_mpa=row["bending_stress_mpa"],
                safety_factor=row["safety_factor"],
                carbon_kg_co2e=row["carbon_kg_co2e"],
                feasible=feasible,
                rejection_reasons=reasons,
                pareto_rank=rank,
                weighted_score=round(score_01 * 100.0, 3),
            )
        )

    options.sort(key=lambda o: (not o.feasible, o.pareto_rank, -o.weighted_score, o.option_id))
    opt_tuple = tuple(options)
    pareto_front = tuple(o for o in opt_tuple if o.pareto_rank == 1)
    feasible_opts = [o for o in opt_tuple if o.feasible]
    recommended = feasible_opts[0] if feasible_opts else None

    return TradeStudyReport(
        study_name=req.study_name,
        requirements=req,
        options=opt_tuple,
        pareto_front=pareto_front,
        recommended=recommended,
    )


from kenforma.ai.closed_loop_trade_study import (  # noqa: E402, F401
    ClosedLoopTradeStudyReport,
    ParametricTradeConstraints,
    ParametricTradeResult,
    render_pareto_svg,
    run_closed_loop_part_trade_study,
)
