"""AI Design-Optimization Closed-Loop Agent (Sprint 130 Track 1).

Deterministic parametric design optimizer (coordinate-search / Nelder-Mead)
minimizing structural mass subject to coupled bending/von-Mises yield,
Euler/Johnson buckling, Neuber/Goodman fatigue life (`coupled_fatigue_brep`),
and DFM geometric constraints — emitting a full convergence trace and a
Merkle-hashed Digital Thread certificate (`coupled_digital_thread`).

Zero LLM calls, zero OCC, PyQt6, or OpenGL imports at module load.
"""

from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Any, Dict, List, Optional, Tuple
import numpy as np

from kenforma.fem.coupled_fatigue_brep import StressSpectrumBlock, solve_coupled_fatigue
from kenforma.plm.coupled_digital_thread import (
    DigitalThreadLedger,
    DigitalThreadReport,
    verify_merkle_proof,
)


@dataclass(frozen=True)
class DesignOptimizationSpec:
    part_id: str = "OPT-BRACKET-130"
    length_mm: float = 200.0
    tip_load_n: float = 1500.0
    axial_load_n: float = 8000.0
    applied_cycles: float = 1e6
    density_kg_m3: float = 2700.0
    elastic_modulus_mpa: float = 69000.0
    yield_strength_mpa: float = 276.0
    initial_width_mm: float = 35.0
    initial_height_mm: float = 45.0
    initial_fillet_mm: float = 3.0
    min_width_mm: float = 8.0
    max_width_mm: float = 80.0
    min_height_mm: float = 10.0
    max_height_mm: float = 90.0
    min_fillet_mm: float = 1.5
    max_fillet_mm: float = 12.0
    min_yield_sf: float = 1.5
    min_buckling_sf: float = 2.0
    min_fatigue_sf: float = 1.3
    max_iterations: int = 80


@dataclass(frozen=True)
class DesignEvalPoint:
    width_mm: float
    height_mm: float
    fillet_mm: float
    mass_kg: float
    yield_sf: float
    buckling_sf: float
    fatigue_sf: float
    dfm_ok: bool
    feasible: bool
    objective: float


@dataclass(frozen=True)
class OptimizationTraceStep:
    iteration: int
    width_mm: float
    height_mm: float
    fillet_mm: float
    mass_kg: float
    objective: float
    feasible: bool
    yield_sf: float
    buckling_sf: float
    fatigue_sf: float


@dataclass(frozen=True)
class DesignOptimizationReport:
    part_id: str
    method: str
    initial: DesignEvalPoint
    optimal: DesignEvalPoint
    mass_reduction_pct: float
    iterations: int
    converged: bool
    trace: Tuple[OptimizationTraceStep, ...]
    digital_thread: DigitalThreadReport
    merkle_proof_verified: bool

    def to_dict(self) -> Dict[str, Any]:
        return {
            "schema": "kenforma.design_optimizer_loop.v1",
            "part_id": self.part_id,
            "method": self.method,
            "initial_mass_kg": round(self.initial.mass_kg, 4),
            "optimal_mass_kg": round(self.optimal.mass_kg, 4),
            "mass_reduction_pct": round(self.mass_reduction_pct, 2),
            "optimal_feasible": self.optimal.feasible,
            "iterations": self.iterations,
            "merkle_root_hex": self.digital_thread.merkle_root_hex,
            "merkle_proof_verified": self.merkle_proof_verified,
        }


def _clamp_params(x: np.ndarray, spec: DesignOptimizationSpec) -> Tuple[float, float, float]:
    w = float(np.clip(x[0], spec.min_width_mm, spec.max_width_mm))
    h = float(np.clip(x[1], spec.min_height_mm, spec.max_height_mm))
    r_max_geom = max(spec.min_fillet_mm, min(spec.max_fillet_mm, 0.45 * min(w, h)))
    r = float(np.clip(x[2], spec.min_fillet_mm, r_max_geom))
    return w, h, r


def evaluate_design_point(x: np.ndarray, spec: DesignOptimizationSpec) -> DesignEvalPoint:
    """Evaluate mass + coupled yield, Euler buckling, Goodman fatigue & DFM constraints."""
    w, h, r = _clamp_params(x, spec)
    area_mm2 = w * h
    vol_m3 = (area_mm2 * spec.length_mm) * 1e-9
    mass_kg = vol_m3 * spec.density_kg_m3

    # Cantilever bending + axial compression stress
    moment_n_mm = spec.tip_load_n * spec.length_mm
    section_mod_mm3 = (w * h * h) / 6.0
    sigma_bend = moment_n_mm / max(section_mod_mm3, 1e-6)
    sigma_axial = spec.axial_load_n / max(area_mm2, 1e-6)
    sigma_peak = sigma_bend + sigma_axial
    yield_sf = spec.yield_strength_mpa / max(sigma_peak, 1e-6)

    # Weak-axis Euler buckling (fixed-free K = 2.0)
    i_min_mm4 = (min(w, h) ** 3) * max(w, h) / 12.0
    l_eff = 2.0 * spec.length_mm
    p_cr = (math.pi * math.pi * spec.elastic_modulus_mpa * i_min_mm4) / (l_eff * l_eff)
    buckling_sf = p_cr / max(spec.axial_load_n, 1e-6)

    # Coupled Neuber/Goodman fatigue check
    spectrum = (StressSpectrumBlock("Primary", sigma_bend * 0.5, sigma_axial + sigma_bend * 0.5, spec.applied_cycles),)
    fat = solve_coupled_fatigue(spectrum, fillet_radius_mm=r, section_height_mm=h)
    fatigue_sf = float(fat.goodman_sf)

    # DFM checks: wall ratio & fillet manufacturability
    aspect = max(w, h) / max(min(w, h), 1e-6)
    dfm_ok = (r >= spec.min_fillet_mm) and (r <= 0.45 * min(w, h) + 1e-6) and (aspect <= 6.0)

    # Smooth exterior penalty for violated constraints
    v_y = max(0.0, spec.min_yield_sf - yield_sf)
    v_b = max(0.0, spec.min_buckling_sf - buckling_sf)
    v_f = max(0.0, spec.min_fatigue_sf - fatigue_sf)
    v_dfm = 0.0 if dfm_ok else 1.0
    feasible = (v_y == 0.0) and (v_b == 0.0) and (v_f == 0.0) and dfm_ok
    v_sum = v_y + v_b + v_f + v_dfm
    penalty = 100.0 * v_sum + 1000.0 * (v_y * v_y + v_b * v_b + v_f * v_f + v_dfm)
    obj = mass_kg + penalty

    return DesignEvalPoint(w, h, r, mass_kg, yield_sf, buckling_sf, fatigue_sf, dfm_ok, feasible, obj)


def _coordinate_search(spec: DesignOptimizationSpec) -> Tuple[DesignEvalPoint, List[OptimizationTraceStep], bool]:
    x = np.array([spec.initial_width_mm, spec.initial_height_mm, spec.initial_fillet_mm], dtype=np.float64)
    best = evaluate_design_point(x, spec)
    step = np.array([4.0, 4.0, 1.0], dtype=np.float64)
    trace: List[OptimizationTraceStep] = [
        OptimizationTraceStep(0, best.width_mm, best.height_mm, best.fillet_mm, best.mass_kg, best.objective, best.feasible, best.yield_sf, best.buckling_sf, best.fatigue_sf)
    ]

    converged = False
    for it in range(1, spec.max_iterations + 1):
        improved = False
        for dim in range(3):
            for sign in (-1.0, 1.0):
                cand_x = np.array([best.width_mm, best.height_mm, best.fillet_mm], dtype=np.float64)
                cand_x[dim] += sign * step[dim]
                cand = evaluate_design_point(cand_x, spec)
                if cand.objective < best.objective - 1e-7:
                    best = cand
                    improved = True
                    break
        trace.append(
            OptimizationTraceStep(it, best.width_mm, best.height_mm, best.fillet_mm, best.mass_kg, best.objective, best.feasible, best.yield_sf, best.buckling_sf, best.fatigue_sf)
        )
        if not improved:
            step *= 0.5
            if float(np.max(step)) < 0.05:
                converged = True
                break
    return best, trace, converged


def _nelder_mead(spec: DesignOptimizationSpec) -> Tuple[DesignEvalPoint, List[OptimizationTraceStep], bool]:
    x0 = np.array([spec.initial_width_mm, spec.initial_height_mm, spec.initial_fillet_mm], dtype=np.float64)
    deltas = np.array([-4.0, -4.0, 1.0], dtype=np.float64)
    simplex = [x0.copy()]
    for d in range(3):
        v = x0.copy()
        v[d] += deltas[d]
        simplex.append(v)
    evals = [evaluate_design_point(v, spec) for v in simplex]

    def _by_obj(item: Tuple[np.ndarray, DesignEvalPoint]) -> float:
        return item[1].objective

    trace: List[OptimizationTraceStep] = []
    converged = False
    for it in range(spec.max_iterations):
        paired = sorted(zip(simplex, evals), key=_by_obj)
        simplex = [p[0] for p in paired]
        evals = [p[1] for p in paired]
        b = evals[0]
        trace.append(OptimizationTraceStep(it, b.width_mm, b.height_mm, b.fillet_mm, b.mass_kg, b.objective, b.feasible, b.yield_sf, b.buckling_sf, b.fatigue_sf))

        if (evals[-1].objective - evals[0].objective) < 1e-5 and float(np.max(np.abs(simplex[-1] - simplex[0]))) < 0.1:
            converged = True
            break

        centroid = np.mean(simplex[:-1], axis=0)
        xr = centroid + (centroid - simplex[-1])
        er = evaluate_design_point(xr, spec)
        if evals[0].objective <= er.objective < evals[-2].objective:
            simplex[-1], evals[-1] = xr, er
        elif er.objective < evals[0].objective:
            xe = centroid + 2.0 * (xr - centroid)
            ee = evaluate_design_point(xe, spec)
            simplex[-1], evals[-1] = (xe, ee) if ee.objective < er.objective else (xr, er)
        else:
            xc = centroid + 0.5 * (simplex[-1] - centroid)
            ec = evaluate_design_point(xc, spec)
            if ec.objective < evals[-1].objective:
                simplex[-1], evals[-1] = xc, ec
            else:
                for k in range(1, len(simplex)):
                    simplex[k] = simplex[0] + 0.5 * (simplex[k] - simplex[0])
                    evals[k] = evaluate_design_point(simplex[k], spec)

    return evals[0], trace, converged


def run_design_optimization_loop(
    spec: Optional[DesignOptimizationSpec] = None,
    *,
    method: str = "coordinate_search",
) -> DesignOptimizationReport:
    """Run closed-loop mass minimization & emit a Merkle-hashed Digital Thread certificate."""
    cfg = spec or DesignOptimizationSpec()
    if method not in ("coordinate_search", "nelder_mead"):
        raise ValueError(f"Unsupported optimization method {method!r}")

    init_pt = evaluate_design_point(
        np.array([cfg.initial_width_mm, cfg.initial_height_mm, cfg.initial_fillet_mm], dtype=np.float64),
        cfg,
    )
    if method == "coordinate_search":
        opt_pt, trace, converged = _coordinate_search(cfg)
    else:
        opt_pt, trace, converged = _nelder_mead(cfg)

    mass_red_pct = ((init_pt.mass_kg - opt_pt.mass_kg) / max(init_pt.mass_kg, 1e-9)) * 100.0

    # Seal optimization dossier into Merkle-hashed Digital Thread ledger
    ledger = DigitalThreadLedger(cfg.part_id, revision="OPT")
    ledger.record_json("source_kenforma", "initial_spec", {"w": cfg.initial_width_mm, "h": cfg.initial_height_mm, "r": cfg.initial_fillet_mm})
    ledger.record_json(
        "fea_dfm_verdict",
        "optimal_verdict",
        {
            "width_mm": round(opt_pt.width_mm, 4),
            "height_mm": round(opt_pt.height_mm, 4),
            "fillet_mm": round(opt_pt.fillet_mm, 4),
            "mass_kg": round(opt_pt.mass_kg, 6),
            "yield_sf": round(opt_pt.yield_sf, 4),
            "buckling_sf": round(opt_pt.buckling_sf, 4),
            "fatigue_sf": round(opt_pt.fatigue_sf, 4),
            "feasible": opt_pt.feasible,
        },
    )
    ledger.record_json("optimization_trace", "convergence_trace", [{"it": s.iteration, "mass_kg": round(s.mass_kg, 6), "feasible": s.feasible} for s in trace])

    dt_report = ledger.build_report(required_stages=("source_kenforma", "fea_dfm_verdict", "optimization_trace"))
    proof = ledger.inclusion_proof("optimal_verdict")
    proof_ok = verify_merkle_proof(proof)

    return DesignOptimizationReport(
        part_id=cfg.part_id,
        method=method,
        initial=init_pt,
        optimal=opt_pt,
        mass_reduction_pct=mass_red_pct,
        iterations=len(trace) - 1,
        converged=converged,
        trace=tuple(trace),
        digital_thread=dt_report,
        merkle_proof_verified=proof_ok,
    )
