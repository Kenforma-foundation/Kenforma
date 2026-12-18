"""Closed-loop parametric Part trade-study runner with DFM, release-gate & Pareto SVG.

Evaluates real parametric ``kenforma.part.Part`` rebuilds across a parameter grid,
running ``Part.analyze_dfm(use_occ=...)``, ``Part.release_gate(use_occ=...)``,
and ``Part.analyze('cnc_cycle', use_occ=...)`` per candidate, filtering by
feasibility & release-gate criteria, ranking non-dominated Pareto fronts, and
rendering deterministic JSON & XML-valid SVG Pareto charts.

Zero LLM calls and zero eager OCC / PyQt6 / OpenGL imports at module load.
"""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from typing import Any, Callable, Mapping, Sequence
from xml.sax.saxutils import escape as _xml_escape


@dataclass(frozen=True)
class ParametricTradeConstraints:
    """Feasibility & objective weights for closed-loop Part trade studies."""

    min_safety_factor: float = 1.5
    max_mass_kg: float | None = None
    max_cost_usd: float | None = None
    require_dfm_pass: bool = True
    require_release_gate_pass: bool = True
    stage: str = "CDR"
    w_mass: float = 0.40
    w_cost: float = 0.35
    w_safety: float = 0.25


@dataclass(frozen=True)
class ParametricTradeResult:
    """Evaluated parametric ``Part`` candidate from a closed-loop trade study."""

    candidate_id: str
    params: dict[str, Any]
    part_name: str
    mass_kg: float
    unit_cost_usd: float
    safety_factor: float
    dfm_passed: bool
    release_gate_passed: bool
    release_gate_verdict: str
    failed_gates: tuple[str, ...]
    feasible: bool
    rejection_reasons: tuple[str, ...]
    pareto_rank: int
    weighted_score: float


@dataclass(frozen=True)
class ClosedLoopTradeStudyReport:
    """Deterministic closed-loop trade study report with JSON & SVG Pareto export."""

    study_name: str
    use_occ: bool
    constraints: ParametricTradeConstraints
    results: tuple[ParametricTradeResult, ...]
    pareto_front: tuple[ParametricTradeResult, ...]
    recommended: ParametricTradeResult | None

    def to_json(self) -> str:
        payload = {
            "study_name": self.study_name,
            "use_occ": self.use_occ,
            "constraints": asdict(self.constraints),
            "results": [asdict(r) for r in self.results],
            "pareto_front_ids": [r.candidate_id for r in self.pareto_front],
            "recommended_id": self.recommended.candidate_id if self.recommended else None,
        }
        return json.dumps(payload, indent=2, sort_keys=True)

    def to_pareto_svg(
        self,
        *,
        title: str | None = None,
        width_px: int = 640,
        height_px: int = 420,
    ) -> str:
        pts = [
            {
                "id": r.candidate_id,
                "mass_kg": r.mass_kg,
                "cost_usd": r.unit_cost_usd,
                "feasible": r.feasible,
                "pareto_rank": r.pareto_rank,
                "recommended": self.recommended is not None and r.candidate_id == self.recommended.candidate_id,
            }
            for r in self.results
        ]
        return render_pareto_svg(
            pts,
            title=title or f"Pareto Frontier: {self.study_name}",
            width_px=width_px,
            height_px=height_px,
        )


def render_pareto_svg(
    points: Sequence[Mapping[str, Any]],
    *,
    title: str = "Engineering Trade-Study Pareto Frontier",
    width_px: int = 640,
    height_px: int = 420,
) -> str:
    """Render a deterministic XML-valid SVG Mass vs. Cost Pareto frontier chart."""
    w, h = max(int(width_px), 320), max(int(height_px), 240)
    pad_l, pad_r, pad_t, pad_b = 68.0, 28.0, 44.0, 52.0
    plot_w = w - pad_l - pad_r
    plot_h = h - pad_t - pad_b

    masses = [float(p["mass_kg"]) for p in points] or [0.0, 1.0]
    costs = [float(p["cost_usd"]) for p in points] or [0.0, 100.0]
    m_lo, m_hi = min(masses), max(masses)
    c_lo, c_hi = min(costs), max(costs)
    m_span = max(m_hi - m_lo, 1e-6)
    c_span = max(c_hi - c_lo, 1e-6)
    m_lo -= 0.08 * m_span
    m_hi += 0.08 * m_span
    c_lo -= 0.08 * c_span
    c_hi += 0.08 * c_span

    def _sx(m: float) -> float:
        return pad_l + ((m - m_lo) / max(m_hi - m_lo, 1e-9)) * plot_w

    def _sy(c: float) -> float:
        return pad_t + (1.0 - (c - c_lo) / max(c_hi - c_lo, 1e-9)) * plot_h

    lines: list[str] = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" '
        f'viewBox="0 0 {w} {h}" font-family="DejaVu Sans, Arial, sans-serif">',
        f'  <rect x="0" y="0" width="{w}" height="{h}" fill="#ffffff" stroke="#d0d7de" stroke-width="1"/>',
        f'  <text x="{w * 0.5:.1f}" y="24.0" font-size="14" font-weight="bold" '
        f'text-anchor="middle" fill="#111111">{_xml_escape(title)}</text>',
        f'  <rect x="{pad_l:.1f}" y="{pad_t:.1f}" width="{plot_w:.1f}" height="{plot_h:.1f}" '
        'fill="#f8fafc" stroke="#64748b" stroke-width="1"/>',
        f'  <text x="{pad_l + 0.5 * plot_w:.1f}" y="{h - 10.0:.1f}" font-size="11" '
        'text-anchor="middle" fill="#334155">Mass (kg) — lower is better</text>',
        f'  <text x="16.0" y="{pad_t + 0.5 * plot_h:.1f}" font-size="11" text-anchor="middle" '
        f'fill="#334155" transform="rotate(-90 16.0 {pad_t + 0.5 * plot_h:.1f})">Unit Cost ($) — lower is better</text>',
    ]

    # Numeric tick marks & labels (min / mid / max) on X (Mass kg) and Y (Unit Cost $) axes
    for frac in (0.0, 0.5, 1.0):
        m_val = m_lo + frac * (m_hi - m_lo)
        tx = _sx(m_val)
        lines.append(f'  <line x1="{tx:.2f}" y1="{pad_t + plot_h:.1f}" x2="{tx:.2f}" y2="{pad_t + plot_h + 4.0:.1f}" stroke="#64748b" stroke-width="1"/>')
        lines.append(f'  <text x="{tx:.2f}" y="{pad_t + plot_h + 15.0:.1f}" font-size="9" text-anchor="middle" fill="#475569">{m_val:.2f}</text>')
        c_val = c_lo + frac * (c_hi - c_lo)
        ty = _sy(c_val)
        lines.append(f'  <line x1="{pad_l - 4.0:.1f}" y1="{ty:.2f}" x2="{pad_l:.1f}" y2="{ty:.2f}" stroke="#64748b" stroke-width="1"/>')
        lines.append(f'  <text x="{pad_l - 7.0:.1f}" y="{ty + 3.0:.2f}" font-size="9" text-anchor="end" fill="#475569">${c_val:.0f}</text>')

    # Pareto rank-1 polyline sorted by ascending mass
    front = sorted(
        (p for p in points if bool(p.get("feasible", True)) and int(p.get("pareto_rank", 99)) == 1),
        key=lambda p: (float(p["mass_kg"]), float(p["cost_usd"]), str(p["id"])),
    )
    if len(front) >= 2:
        poly_pts = " ".join(f'{_sx(float(p["mass_kg"])):.2f},{_sy(float(p["cost_usd"])):.2f}' for p in front)
        lines.append(
            f'  <polyline points="{poly_pts}" fill="none" stroke="#16a34a" stroke-width="2.0" stroke-dasharray="5,3"/>'
        )

    for p in points:
        px, py = _sx(float(p["mass_kg"])), _sy(float(p["cost_usd"]))
        feas = bool(p.get("feasible", True))
        rec = bool(p.get("recommended", False))
        cid = _xml_escape(str(p["id"]))
        if rec:
            lines.append(f'  <circle cx="{px:.2f}" cy="{py:.2f}" r="7.5" fill="none" stroke="#2563eb" stroke-width="2.2"/>')
        fill = "#16a34a" if (feas and int(p.get("pareto_rank", 99)) == 1) else ("#0ea5e9" if feas else "#dc2626")
        lines.append(f'  <circle cx="{px:.2f}" cy="{py:.2f}" r="4.5" fill="{fill}" stroke="#111111" stroke-width="0.7"/>')
        lines.append(f'  <text x="{px + 7.0:.2f}" y="{py - 5.0:.2f}" font-size="9" fill="#1e293b">{cid}</text>')

    lines.append("</svg>")
    return "\n".join(lines) + "\n"


def _yield_strength_mpa(material: Any) -> float:
    raw = str(getattr(material, "name", material) or "").lower()
    if "inconel" in raw or "718" in raw:
        return 1035.0
    if "titanium" in raw or "ti-6" in raw or "ti6" in raw:
        return 880.0
    if "steel" in raw or "4140" in raw:
        return 655.0
    if "carbon" in raw or "cfrp" in raw:
        return 620.0
    if "7075" in raw:
        return 503.0
    return 276.0


def _dominates_3obj(a: dict[str, float], b: dict[str, float]) -> bool:
    be = a["mass_kg"] <= b["mass_kg"] and a["cost_usd"] <= b["cost_usd"] and a["sf"] >= b["sf"]
    sb = a["mass_kg"] < b["mass_kg"] or a["cost_usd"] < b["cost_usd"] or a["sf"] > b["sf"]
    return be and sb


def _pareto_ranks_feasible_first(rows: list[dict[str, float]], feasible_flags: list[bool]) -> list[int]:
    n = len(rows)
    ranks = [0] * n
    cur_rank = 1
    for group_flag in (True, False):
        rem = {i for i in range(n) if feasible_flags[i] is group_flag}
        while rem:
            front = [i for i in rem if not any(_dominates_3obj(rows[j], rows[i]) for j in rem if j != i)]
            for i in front:
                ranks[i] = cur_rank
                rem.remove(i)
            cur_rank += 1
    return ranks


def _part_structural_section(part: Any, *, use_occ: bool) -> tuple[float, float, float, float]:
    """Return ``(thick_mm, width_mm, length_mm, fill_fraction)`` without inflating cuts into bbox."""
    from kenforma.part._part_convenience_api import _part_envelope_mm

    if use_occ:
        try:
            from OCC.Core.Bnd import Bnd_Box
            from OCC.Core.BRepBndLib import brepbndlib
            from OCC.Core.BRepGProp import brepgprop
            from OCC.Core.GProp import GProp_GProps
            from kenforma.export._step.evaluator import FeatureEvaluator

            comp, shapes = FeatureEvaluator(part).evaluate()
            target = comp if comp is not None else (shapes[0] if shapes else None)
            if target is not None:
                box = Bnd_Box()
                brepbndlib.AddOptimal(target, box, True, False)
                xmin, ymin, zmin, xmax, ymax, zmax = box.Get()
                dx = max(float(xmax - xmin), 1.0)
                dy = max(float(ymax - ymin), 1.0)
                dz = max(float(zmax - zmin), 1.0)
                vp = GProp_GProps()
                brepgprop.VolumeProperties(target, vp)
                vol_solid = max(float(vp.Mass()), 1e-6)
                fill = max(0.05, min(1.0, vol_solid / max(dx * dy * dz, 1e-6)))
                dims = sorted((dx, dy, dz))
                return dims[0], dims[1], dims[2], fill
        except Exception:
            pass

    lx, ly, lz = _part_envelope_mm(part)
    dims = sorted((max(float(lx), 1.0), max(float(ly), 1.0), max(float(lz), 1.0)))
    vol_bbox = dims[0] * dims[1] * dims[2]
    vol_cut = 0.0
    for feat in getattr(part, "features", ()) or ():
        fkind = str(getattr(feat, "kind", "") or "")
        if fkind.startswith("cut_") or fkind in ("hole", "thread_hole"):
            try:
                bb = part.feature_bbox_si(feat)
            except Exception:
                bb = None
            if bb is not None and len(bb) == 2:
                lo, hi = bb
                vol_cut += max(0.0, (float(hi[0]) - float(lo[0])) * 1000.0) * max(
                    0.0, (float(hi[1]) - float(lo[1])) * 1000.0
                ) * max(0.0, (float(hi[2]) - float(lo[2])) * 1000.0)
    fill = max(0.05, min(1.0, (vol_bbox - vol_cut) / max(vol_bbox, 1e-6)))
    return dims[0], dims[1], dims[2], fill


def run_closed_loop_part_trade_study(
    study_name: str,
    part_factory: Callable[..., Any],
    param_grid: Sequence[tuple[str, Mapping[str, Any]]],
    *,
    constraints: ParametricTradeConstraints | None = None,
    use_occ: bool = False,
    applied_load_n: float = 2500.0,
    span_mm: float | None = None,
) -> ClosedLoopTradeStudyReport:
    """Rebuild real parametric ``Part``s, run DFM + release-gate + CNC cost, and rank Pareto front."""
    if not param_grid:
        raise ValueError("param_grid must be non-empty")
    cfg = constraints or ParametricTradeConstraints()

    raw_metrics: list[dict[str, float]] = []
    staged: list[tuple[str, dict[str, Any], str, bool, bool, str, tuple[str, ...], bool, tuple[str, ...]]] = []

    for cid, pmap in param_grid:
        params = dict(pmap)
        part = part_factory(**params)
        part_name = str(getattr(part, "name", cid))
        thick_mm, width_mm, length_mm, fill_frac = _part_structural_section(part, use_occ=use_occ)
        eff_span = float(span_mm) if span_mm is not None else length_mm

        dfm = part.analyze_dfm(use_occ=use_occ)
        dfm_ok = bool(getattr(dfm, "passed", getattr(dfm, "overall_passed", True)))

        cnc = part.analyze("cnc_cycle", use_occ=use_occ)
        unit_cost = float(getattr(cnc, "total_unit_cost_usd", 125.0))

        gate = part.release_gate(stage=cfg.stage, unit_cost_usd=unit_cost, use_occ=use_occ)
        gate_verdict = str(getattr(gate, "verdict", "NO-GO"))
        gate_ok = gate_verdict in ("GO", "PASS")
        failed_gates = tuple(c.gate_id for c in getattr(gate, "checks", ()) if not c.passed)
        raw_mass_kg = float(getattr(gate, "mass_kg", 0.0))
        mass_kg = raw_mass_kg if use_occ else raw_mass_kg * fill_frac

        # Effective cantilever section modulus scaled by solid fill fraction so pockets reduce SF
        z_eff_mm3 = (width_mm * thick_mm * thick_mm / 6.0) * fill_frac
        sigma_mpa = (max(float(applied_load_n), 1e-6) * eff_span) / max(z_eff_mm3, 1e-9)
        sf = _yield_strength_mpa(getattr(part, "material", None)) / max(sigma_mpa, 1e-9)

        reasons: list[str] = []
        if sf < cfg.min_safety_factor:
            reasons.append(f"SF {sf:.2f} < {cfg.min_safety_factor:.2f}")
        if cfg.max_mass_kg is not None and mass_kg > cfg.max_mass_kg:
            reasons.append(f"Mass {mass_kg:.3f}kg > {cfg.max_mass_kg:.3f}kg")
        if cfg.max_cost_usd is not None and unit_cost > cfg.max_cost_usd:
            reasons.append(f"Cost ${unit_cost:.2f} > ${cfg.max_cost_usd:.2f}")
        if cfg.require_dfm_pass and not dfm_ok:
            reasons.append("DFM failed")
        if cfg.require_release_gate_pass and not gate_ok:
            reasons.append(f"Release gate {gate_verdict} ({', '.join(failed_gates) or 'blocked'})")

        feasible = len(reasons) == 0
        raw_metrics.append({"mass_kg": mass_kg, "cost_usd": unit_cost, "sf": sf})
        staged.append((cid, params, part_name, dfm_ok, gate_ok, gate_verdict, failed_gates, feasible, tuple(reasons)))

    feas_flags = [s[7] for s in staged]
    ranks = _pareto_ranks_feasible_first(raw_metrics, feas_flags)
    masses = [m["mass_kg"] for m in raw_metrics]
    costs = [m["cost_usd"] for m in raw_metrics]
    sfs = [min(m["sf"], 10.0) for m in raw_metrics]
    w_sum = max(cfg.w_mass + cfg.w_cost + cfg.w_safety, 1e-9)

    def _lo_better(v: float, lo: float, hi: float) -> float:
        return 1.0 if hi - lo <= 1e-12 else (hi - v) / (hi - lo)

    def _hi_better(v: float, lo: float, hi: float) -> float:
        return 1.0 if hi - lo <= 1e-12 else (v - lo) / (hi - lo)

    results: list[ParametricTradeResult] = []
    for m, st, rk in zip(raw_metrics, staged, ranks):
        cid, params, part_name, dfm_ok, gate_ok, gate_verdict, failed_gates, feasible, reasons = st
        score = (
            cfg.w_mass * _lo_better(m["mass_kg"], min(masses), max(masses))
            + cfg.w_cost * _lo_better(m["cost_usd"], min(costs), max(costs))
            + cfg.w_safety * _hi_better(min(m["sf"], 10.0), min(sfs), max(sfs))
        ) / w_sum
        results.append(
            ParametricTradeResult(
                candidate_id=cid,
                params=params,
                part_name=part_name,
                mass_kg=round(m["mass_kg"], 6),
                unit_cost_usd=round(m["cost_usd"], 4),
                safety_factor=round(m["sf"], 4),
                dfm_passed=dfm_ok,
                release_gate_passed=gate_ok,
                release_gate_verdict=gate_verdict,
                failed_gates=failed_gates,
                feasible=feasible,
                rejection_reasons=reasons,
                pareto_rank=rk,
                weighted_score=round(score * 100.0, 3),
            )
        )

    results.sort(key=lambda r: (not r.feasible, r.pareto_rank, -r.weighted_score, r.candidate_id))
    res_tuple = tuple(results)
    pareto_front = tuple(r for r in res_tuple if r.feasible and r.pareto_rank == 1)
    feasible_list = [r for r in res_tuple if r.feasible]
    recommended = feasible_list[0] if feasible_list else None
    return ClosedLoopTradeStudyReport(
        study_name=study_name,
        use_occ=bool(use_occ),
        constraints=cfg,
        results=res_tuple,
        pareto_front=pareto_front,
        recommended=recommended,
    )
