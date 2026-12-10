"""PLM v10: Design-for-Assembly (Boothroyd-Dewhurst) & Part-Count Consolidation Scorer.

Pure-Python DFA evaluation module (zero OCC / PyQt6 / OpenGL):
- Per-part Boothroyd-Dewhurst handling time (alpha/beta rotational symmetry,
  size/thickness/weight/tangling/fragility penalties) and insertion time
  (self-locating, restricted access, fastening method).
- Theoretical minimum part count N_min via the 3-criteria test (relative motion,
  distinct material, assembly/service access) + base part.
- DFA design efficiency E_ma = 3 * N_min / t_ma, assembly labor cost, ranked
  part-consolidation recommendations, and Markdown engineering dossier.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
import math
from typing import Any, Sequence

FASTENING_BASE_TIME_S: dict[str, float] = {
    "none": 1.5,
    "snap_fit": 2.5,
    "press_fit": 4.0,
    "adhesive": 5.5,
    "rivet": 6.5,
    "screw": 7.5,
    "weld": 11.0,
}

IDEAL_PART_TIME_S: float = 3.0


def _positive(val: float, name: str) -> float:
    out = float(val)
    if not math.isfinite(out) or out <= 0.0:
        raise ValueError(f"{name} must be finite and > 0, got {val!r}")
    return out


def _angle_0_360(val: float, name: str) -> float:
    out = float(val)
    if not math.isfinite(out) or not (0.0 <= out <= 360.0):
        raise ValueError(f"{name} must be in [0, 360], got {val!r}")
    return out


@dataclass(frozen=True)
class DFAPartSpec:
    """Boothroyd-Dewhurst part-level assembly specification."""

    part_id: str
    name: str
    qty: int = 1
    alpha_deg: float = 180.0
    beta_deg: float = 180.0
    max_dim_mm: float = 50.0
    thickness_mm: float = 5.0
    mass_g: float = 50.0
    tangles_or_nests: bool = False
    fragile_or_slippery: bool = False
    two_hands_required: bool = False
    self_locating: bool = True
    restricted_access: bool = False
    fastening_method: str = "screw"
    is_base_part: bool = False
    has_relative_motion: bool = False
    requires_distinct_material: bool = False
    required_for_assembly_or_service: bool = False


@dataclass(frozen=True)
class DFAPartResult:
    """Evaluated per-part handling/insertion time, essentiality & recommendation."""

    part_id: str
    name: str
    qty: int
    handling_time_s: float
    insertion_time_s: float
    unit_total_time_s: float
    total_time_s: float
    is_essential: bool
    min_part_count: int
    consolidation_savings_s: float
    recommendation: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class DFAConsolidationRecommendation:
    """Ranked part-consolidation or redesign opportunity."""

    part_id: str
    name: str
    qty: int
    potential_time_savings_s: float
    potential_cost_savings_usd: float
    action: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class DFAReport:
    """Assembly-level Boothroyd-Dewhurst DFA scorecard and consolidation plan."""

    assembly_name: str
    total_part_count: int
    theoretical_min_part_count: int
    eliminable_part_count: int
    total_handling_time_s: float
    total_insertion_time_s: float
    total_assembly_time_s: float
    dfa_efficiency: float
    dfa_efficiency_pct: float
    labor_rate_usd_hr: float
    assembly_labor_cost_usd: float
    parts: tuple[DFAPartResult, ...]
    recommendations: tuple[DFAConsolidationRecommendation, ...]

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["parts"] = [p.to_dict() for p in self.parts]
        data["recommendations"] = [r.to_dict() for r in self.recommendations]
        return data

    def to_markdown(self) -> str:
        lines = [
            f"### Boothroyd-Dewhurst DFA Dossier — {self.assembly_name}",
            "",
            f"- **Part Count:** {self.total_part_count} actual | {self.theoretical_min_part_count} theoretical min (`N_min`) | {self.eliminable_part_count} eliminable",
            f"- **Assembly Time (`t_ma`):** {self.total_assembly_time_s:.2f} s (Handling {self.total_handling_time_s:.2f} s, Insertion {self.total_insertion_time_s:.2f} s)",
            f"- **DFA Design Efficiency (`E_ma = 3*N_min/t_ma`):** {self.dfa_efficiency_pct:.1f}%",
            f"- **Assembly Labor Cost:** ${self.assembly_labor_cost_usd:.3f}/unit (@ ${self.labor_rate_usd_hr:.2f}/hr)",
            "",
            "| Part ID | Name | Qty | Handle (s) | Insert (s) | Total (s) | Essential | Action |",
            "|---|---|---:|---:|---:|---:|---|---|",
        ]
        for p in self.parts:
            ess = "Yes" if p.is_essential else "No"
            lines.append(
                f"| {p.part_id} | {p.name} | {p.qty} | {p.handling_time_s:.2f} | "
                f"{p.insertion_time_s:.2f} | {p.total_time_s:.2f} | {ess} | {p.recommendation} |"
            )
        return "\n".join(lines)


def _handling_time_s(spec: DFAPartSpec) -> float:
    alpha = _angle_0_360(spec.alpha_deg, "alpha_deg")
    beta = _angle_0_360(spec.beta_deg, "beta_deg")
    max_dim = _positive(spec.max_dim_mm, "max_dim_mm")
    thk = _positive(spec.thickness_mm, "thickness_mm")
    mass = _positive(spec.mass_g, "mass_g")

    sym_sum = alpha + beta
    if sym_sum < 360.0:
        t_h = 1.13
    elif sym_sum < 540.0:
        t_h = 1.50
    elif sym_sum < 720.0:
        t_h = 1.80
    else:
        t_h = 1.95

    if max_dim < 6.0 or thk < 0.5:
        t_h += 0.80
    if mass > 2000.0 or spec.two_hands_required:
        t_h += 1.50
    if spec.tangles_or_nests:
        t_h += 1.20
    if spec.fragile_or_slippery:
        t_h += 0.65
    return t_h


def _insertion_time_s(spec: DFAPartSpec) -> float:
    method = spec.fastening_method.strip().lower()
    if method not in FASTENING_BASE_TIME_S:
        raise ValueError(
            f"Unknown fastening_method {spec.fastening_method!r}; "
            f"choose from {sorted(FASTENING_BASE_TIME_S)}"
        )
    t_i = FASTENING_BASE_TIME_S[method]
    if not spec.self_locating:
        t_i += 1.50
    if spec.restricted_access:
        t_i += 2.00
    return t_i


def _rec_sort_key(rec: DFAConsolidationRecommendation) -> tuple[float, str]:
    return (-rec.potential_time_savings_s, rec.part_id)


def analyze_dfa_assembly(
    assembly_name: str,
    parts: Sequence[DFAPartSpec],
    *,
    labor_rate_usd_hr: float = 45.0,
) -> DFAReport:
    """Run Boothroyd-Dewhurst DFA scoring and rank part-consolidation opportunities."""
    if not assembly_name or not assembly_name.strip():
        raise ValueError("assembly_name must be non-empty")
    if not parts:
        raise ValueError("parts must be non-empty")
    rate = _positive(labor_rate_usd_hr, "labor_rate_usd_hr")

    results: list[DFAPartResult] = []
    recs: list[DFAConsolidationRecommendation] = []
    tot_parts = 0
    tot_nmin = 0
    tot_h = 0.0
    tot_i = 0.0

    for spec in parts:
        if not spec.part_id or not spec.part_id.strip():
            raise ValueError("part_id must be non-empty")
        if isinstance(spec.qty, bool) or not isinstance(spec.qty, int) or spec.qty < 1:
            raise ValueError(f"Part {spec.part_id!r}: qty must be an int >= 1, got {spec.qty!r}")

        t_h = _handling_time_s(spec)
        t_i = _insertion_time_s(spec)
        u_tot = t_h + t_i
        p_tot = u_tot * spec.qty

        essential = bool(
            spec.is_base_part
            or spec.has_relative_motion
            or spec.requires_distinct_material
            or spec.required_for_assembly_or_service
        )
        n_min = spec.qty if essential else 0
        method = spec.fastening_method.strip().lower()

        if not essential:
            savings_s = p_tot
            action = f"Eliminate or integrate {spec.name} (qty {spec.qty}) into mating part"
        elif method in ("screw", "rivet", "weld"):
            savings_s = (FASTENING_BASE_TIME_S[method] - FASTENING_BASE_TIME_S["snap_fit"]) * spec.qty
            action = f"Replace {method} fastening with integral snap-fit or self-locating feature"
        elif not spec.self_locating or spec.restricted_access:
            savings_s = (1.50 if not spec.self_locating else 0.0) * spec.qty + (
                2.00 if spec.restricted_access else 0.0
            ) * spec.qty
            action = "Add lead-in chamfers/locating pins and improve tool access"
        else:
            savings_s = 0.0
            action = "Retain (essential & assembly-friendly)"

        if savings_s > 0.0:
            recs.append(
                DFAConsolidationRecommendation(
                    part_id=spec.part_id,
                    name=spec.name,
                    qty=spec.qty,
                    potential_time_savings_s=savings_s,
                    potential_cost_savings_usd=(savings_s / 3600.0) * rate,
                    action=action,
                )
            )

        results.append(
            DFAPartResult(
                part_id=spec.part_id,
                name=spec.name,
                qty=spec.qty,
                handling_time_s=t_h,
                insertion_time_s=t_i,
                unit_total_time_s=u_tot,
                total_time_s=p_tot,
                is_essential=essential,
                min_part_count=n_min,
                consolidation_savings_s=savings_s,
                recommendation=action,
            )
        )
        tot_parts += spec.qty
        tot_nmin += n_min
        tot_h += t_h * spec.qty
        tot_i += t_i * spec.qty

    t_ma = tot_h + tot_i
    e_ma = (IDEAL_PART_TIME_S * tot_nmin) / t_ma if t_ma > 0.0 else 0.0
    labor_cost = (t_ma / 3600.0) * rate

    return DFAReport(
        assembly_name=assembly_name,
        total_part_count=tot_parts,
        theoretical_min_part_count=tot_nmin,
        eliminable_part_count=tot_parts - tot_nmin,
        total_handling_time_s=tot_h,
        total_insertion_time_s=tot_i,
        total_assembly_time_s=t_ma,
        dfa_efficiency=e_ma,
        dfa_efficiency_pct=100.0 * e_ma,
        labor_rate_usd_hr=rate,
        assembly_labor_cost_usd=labor_cost,
        parts=tuple(results),
        recommendations=tuple(sorted(recs, key=_rec_sort_key)),
    )
