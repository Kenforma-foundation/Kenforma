"""PLM v12: Six-Sigma Rolled Throughput Yield (RTY), Cost of Quality (COQ) & Warranty Model.

Pure-Python quality & lifecycle engineering module (zero OCC / PyQt6 / OpenGL):
- Multi-step manufacturing line Rolled Throughput Yield (RTY = prod(Y_i)),
  DPMO, and standard 1.5-sigma-shifted Six-Sigma level conversion.
- PAF Cost of Quality (Prevention, Appraisal, Internal Failure scrap/rework,
  External Failure field warranty reserve via 2-parameter Weibull + escapes).
- Inspection-gate ROI analyzer and Markdown engineering dossier.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
import math
from statistics import NormalDist
from typing import Any, Sequence

_STD_NORMAL = NormalDist(0.0, 1.0)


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


def _unit_interval(val: float, name: str, *, allow_zero: bool = True) -> float:
    out = float(val)
    ok = (0.0 <= out <= 1.0) if allow_zero else (0.0 < out <= 1.0)
    if not math.isfinite(out) or not ok:
        bound = "[0, 1]" if allow_zero else "(0, 1]"
        raise ValueError(f"{name} must be in {bound}, got {val!r}")
    return out


def dpmo_to_sigma_level(dpmo: float, *, shift: float = 1.5) -> float:
    """Convert Defects Per Million Opportunities (DPMO) to Six-Sigma level."""
    d = _non_negative(dpmo, "dpmo")
    if d == 0.0:
        return 6.0
    if d >= 1_000_000.0:
        return 0.0
    p_good = 1.0 - d / 1_000_000.0
    return max(0.0, _STD_NORMAL.inv_cdf(p_good) + float(shift))


@dataclass(frozen=True)
class ProcessStepSpec:
    """Single manufacturing/test step yield, COQ, and defect-escape parameters."""

    name: str
    first_pass_yield: float
    opportunities_per_unit: int = 1
    rework_fraction: float = 0.5
    scrap_unit_cost_usd: float = 80.0
    rework_unit_cost_usd: float = 20.0
    appraisal_cost_per_unit_usd: float = 3.0
    prevention_cost_per_unit_usd: float = 1.5
    escape_rate: float = 0.05


@dataclass(frozen=True)
class ProcessStepResult:
    """Evaluated per-step yield, DPMO, sigma level, and internal failure cost."""

    name: str
    first_pass_yield: float
    defect_rate: float
    dpmo: float
    sigma_level: float
    caught_defect_rate: float
    escaped_defect_rate: float
    internal_failure_cost_per_unit_usd: float
    appraisal_cost_per_unit_usd: float
    prevention_cost_per_unit_usd: float

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class InspectionGateROI:
    """Return-on-investment evaluation for adding an end-of-line inspection gate."""

    gate_cost_per_unit_usd: float
    detection_efficiency: float
    escaped_defect_prob_before: float
    escaped_defect_prob_after: float
    avoided_warranty_cost_per_unit_usd: float
    net_savings_per_unit_usd: float
    annual_net_savings_usd: float
    roi_pct: float
    is_justified: bool

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class SixSigmaWarrantySpec:
    """Product-line Six-Sigma, COQ, and Weibull field-warranty specification."""

    product_name: str
    annual_volume: int = 10_000
    unit_selling_price_usd: float = 450.0
    warranty_hours: float = 8760.0
    weibull_beta: float = 1.4
    weibull_eta_hours: float = 120_000.0
    warranty_claim_cost_usd: float = 320.0
    gate_cost_per_unit_usd: float = 4.0
    gate_detection_efficiency: float = 0.85
    gate_internal_fix_cost_usd: float = 35.0


@dataclass(frozen=True)
class SixSigmaWarrantyReport:
    """Aggregated RTY, DPMO, sigma level, PAF COQ, warranty reserve & gate ROI."""

    product_name: str
    annual_volume: int
    rolled_throughput_yield: float
    total_opportunities_per_unit: int
    line_dpmo: float
    line_sigma_level: float
    line_escape_probability: float
    weibull_warranty_failure_prob: float
    combined_warranty_claim_prob: float
    prevention_cost_per_unit_usd: float
    appraisal_cost_per_unit_usd: float
    internal_failure_cost_per_unit_usd: float
    warranty_reserve_per_unit_usd: float
    total_coq_per_unit_usd: float
    annual_coq_usd: float
    coq_pct_of_revenue: float
    steps: tuple[ProcessStepResult, ...]
    inspection_gate_roi: InspectionGateROI

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["steps"] = [s.to_dict() for s in self.steps]
        data["inspection_gate_roi"] = self.inspection_gate_roi.to_dict()
        return data

    def to_markdown(self) -> str:
        roi = self.inspection_gate_roi
        lines = [
            f"### Six-Sigma RTY, COQ & Warranty Dossier — {self.product_name}",
            "",
            f"- **Rolled Throughput Yield (RTY):** {self.rolled_throughput_yield * 100.0:.2f}% | **DPMO:** {self.line_dpmo:.1f} | **Sigma:** {self.line_sigma_level:.2f}",
            f"- **Warranty Claim Rate:** {self.combined_warranty_claim_prob * 100.0:.3f}% (Weibull {self.weibull_warranty_failure_prob * 100.0:.3f}%, Mfg Escapes {self.line_escape_probability * 100.0:.3f}%)",
            f"- **COQ per Unit:** ${self.total_coq_per_unit_usd:.2f} ({self.coq_pct_of_revenue:.2f}% of revenue; Annual ${self.annual_coq_usd:,.0f})",
            f"  - Prevention ${self.prevention_cost_per_unit_usd:.2f} | Appraisal ${self.appraisal_cost_per_unit_usd:.2f} | Internal Failure ${self.internal_failure_cost_per_unit_usd:.2f} | Warranty Reserve ${self.warranty_reserve_per_unit_usd:.2f}",
            f"- **EOL Inspection Gate ROI:** {roi.roi_pct:.1f}% (Net ${roi.net_savings_per_unit_usd:.2f}/unit, Annual ${roi.annual_net_savings_usd:,.0f}, Justified={roi.is_justified})",
            "",
            "| Step | FPY | DPMO | Sigma | Escape Rate | Internal Fail ($/u) |",
            "|---|---:|---:|---:|---:|---:|",
        ]
        for st in self.steps:
            lines.append(
                f"| {st.name} | {st.first_pass_yield * 100.0:.2f}% | {st.dpmo:.1f} | "
                f"{st.sigma_level:.2f} | {st.escaped_defect_rate * 100.0:.3f}% | {st.internal_failure_cost_per_unit_usd:.2f} |"
            )
        return "\n".join(lines)


def evaluate_inspection_gate_roi(
    escaped_defect_prob: float,
    warranty_claim_cost_usd: float,
    internal_fix_cost_usd: float,
    gate_cost_per_unit_usd: float,
    detection_efficiency: float,
    annual_volume: int,
) -> InspectionGateROI:
    """Evaluate ROI of adding an end-of-line inspection gate to catch mfg escapes."""
    p_esc = _unit_interval(escaped_defect_prob, "escaped_defect_prob")
    c_claim = _non_negative(warranty_claim_cost_usd, "warranty_claim_cost_usd")
    c_fix = _non_negative(internal_fix_cost_usd, "internal_fix_cost_usd")
    c_gate = _positive(gate_cost_per_unit_usd, "gate_cost_per_unit_usd")
    det = _unit_interval(detection_efficiency, "detection_efficiency", allow_zero=False)
    if isinstance(annual_volume, bool) or not isinstance(annual_volume, int) or annual_volume < 1:
        raise ValueError(f"annual_volume must be an int >= 1, got {annual_volume!r}")

    caught_prob = p_esc * det
    p_after = p_esc * (1.0 - det)
    avoided = caught_prob * max(0.0, c_claim - c_fix)
    net_unit = avoided - c_gate
    ann_net = net_unit * annual_volume
    roi_pct = (net_unit / c_gate) * 100.0
    return InspectionGateROI(
        gate_cost_per_unit_usd=c_gate,
        detection_efficiency=det,
        escaped_defect_prob_before=p_esc,
        escaped_defect_prob_after=p_after,
        avoided_warranty_cost_per_unit_usd=avoided,
        net_savings_per_unit_usd=net_unit,
        annual_net_savings_usd=ann_net,
        roi_pct=roi_pct,
        is_justified=bool(net_unit > 0.0),
    )


def analyze_six_sigma_warranty(
    spec: SixSigmaWarrantySpec,
    steps: Sequence[ProcessStepSpec],
) -> SixSigmaWarrantyReport:
    """Evaluate multi-step RTY, Six-Sigma DPMO, PAF COQ, Weibull warranty & gate ROI."""
    if not spec.product_name or not spec.product_name.strip():
        raise ValueError("product_name must be non-empty")
    if not steps:
        raise ValueError("steps must be non-empty")
    if isinstance(spec.annual_volume, bool) or not isinstance(spec.annual_volume, int) or spec.annual_volume < 1:
        raise ValueError(f"annual_volume must be an int >= 1, got {spec.annual_volume!r}")

    price = _positive(spec.unit_selling_price_usd, "unit_selling_price_usd")
    w_hrs = _non_negative(spec.warranty_hours, "warranty_hours")
    beta = _positive(spec.weibull_beta, "weibull_beta")
    eta = _positive(spec.weibull_eta_hours, "weibull_eta_hours")
    claim_cost = _non_negative(spec.warranty_claim_cost_usd, "warranty_claim_cost_usd")

    step_results: list[ProcessStepResult] = []
    rty = 1.0
    no_escape_prob = 1.0
    tot_opps = 0

    for st in steps:
        if not st.name or not st.name.strip():
            raise ValueError("Step name must be non-empty")
        fpy = _unit_interval(st.first_pass_yield, "first_pass_yield", allow_zero=False)
        if isinstance(st.opportunities_per_unit, bool) or not isinstance(st.opportunities_per_unit, int) or st.opportunities_per_unit < 1:
            raise ValueError(f"Step {st.name!r}: opportunities_per_unit must be int >= 1")
        rw_frac = _unit_interval(st.rework_fraction, "rework_fraction")
        esc_rate = _unit_interval(st.escape_rate, "escape_rate")
        c_scrap = _non_negative(st.scrap_unit_cost_usd, "scrap_unit_cost_usd")
        c_rework = _non_negative(st.rework_unit_cost_usd, "rework_unit_cost_usd")
        c_app = _non_negative(st.appraisal_cost_per_unit_usd, "appraisal_cost_per_unit_usd")
        c_prev = _non_negative(st.prevention_cost_per_unit_usd, "prevention_cost_per_unit_usd")

        defect = 1.0 - fpy
        dpmo_i = (defect * 1_000_000.0) / st.opportunities_per_unit
        sigma_i = dpmo_to_sigma_level(dpmo_i)
        caught = defect * (1.0 - esc_rate)
        escaped = defect * esc_rate
        int_fail = caught * (rw_frac * c_rework + (1.0 - rw_frac) * c_scrap)

        rty *= fpy
        no_escape_prob *= 1.0 - escaped
        tot_opps += st.opportunities_per_unit
        step_results.append(
            ProcessStepResult(
                name=st.name,
                first_pass_yield=fpy,
                defect_rate=defect,
                dpmo=dpmo_i,
                sigma_level=sigma_i,
                caught_defect_rate=caught,
                escaped_defect_rate=escaped,
                internal_failure_cost_per_unit_usd=int_fail,
                appraisal_cost_per_unit_usd=c_app,
                prevention_cost_per_unit_usd=c_prev,
            )
        )

    line_dpmo = ((1.0 - rty) * 1_000_000.0) / tot_opps
    line_sigma = dpmo_to_sigma_level(line_dpmo)
    line_escape = 1.0 - no_escape_prob
    p_weibull = 1.0 - math.exp(-((w_hrs / eta) ** beta)) if w_hrs > 0.0 else 0.0
    p_claim = 1.0 - (1.0 - p_weibull) * (1.0 - line_escape)

    prev_u = sum(s.prevention_cost_per_unit_usd for s in step_results)
    app_u = sum(s.appraisal_cost_per_unit_usd for s in step_results)
    int_u = sum(s.internal_failure_cost_per_unit_usd for s in step_results)
    warr_u = p_claim * claim_cost
    tot_coq_u = prev_u + app_u + int_u + warr_u
    ann_coq = tot_coq_u * spec.annual_volume
    coq_pct = (tot_coq_u / price) * 100.0

    gate_roi = evaluate_inspection_gate_roi(
        escaped_defect_prob=line_escape,
        warranty_claim_cost_usd=claim_cost,
        internal_fix_cost_usd=spec.gate_internal_fix_cost_usd,
        gate_cost_per_unit_usd=spec.gate_cost_per_unit_usd,
        detection_efficiency=spec.gate_detection_efficiency,
        annual_volume=spec.annual_volume,
    )

    return SixSigmaWarrantyReport(
        product_name=spec.product_name,
        annual_volume=spec.annual_volume,
        rolled_throughput_yield=rty,
        total_opportunities_per_unit=tot_opps,
        line_dpmo=line_dpmo,
        line_sigma_level=line_sigma,
        line_escape_probability=line_escape,
        weibull_warranty_failure_prob=p_weibull,
        combined_warranty_claim_prob=p_claim,
        prevention_cost_per_unit_usd=prev_u,
        appraisal_cost_per_unit_usd=app_u,
        internal_failure_cost_per_unit_usd=int_u,
        warranty_reserve_per_unit_usd=warr_u,
        total_coq_per_unit_usd=tot_coq_u,
        annual_coq_usd=ann_coq,
        coq_pct_of_revenue=coq_pct,
        steps=tuple(step_results),
        inspection_gate_roi=gate_roi,
    )
