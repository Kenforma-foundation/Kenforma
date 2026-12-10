"""Per-iteration LM/PCG sketch solver convergence telemetry & stall recovery.

Records trust-region Levenberg-Marquardt and preconditioned conjugate gradient
(PCG) iteration diagnostics, detects convergence stalls (oscillation, plateau,
damping explosion), and recommends deterministic recovery actions.
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass
from typing import Any, Sequence


@dataclass(frozen=True)
class SolverIterationRecord:
    """Telemetry captured at one Levenberg-Marquardt / PCG iteration."""

    iteration: int
    residual_norm: float
    step_norm: float
    lambda_damping: float
    rho_gain: float
    pcg_iters: int
    accepted: bool
    elapsed_ms: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        return {
            "iteration": self.iteration,
            "residual_norm": self.residual_norm,
            "step_norm": self.step_norm,
            "lambda_damping": self.lambda_damping,
            "rho_gain": self.rho_gain,
            "pcg_iters": self.pcg_iters,
            "accepted": self.accepted,
            "elapsed_ms": self.elapsed_ms,
        }


@dataclass(frozen=True)
class StallDiagnostic:
    """Diagnosis of whether the solver has stalled and why."""

    stalled: bool
    kind: str  # "NONE" | "PLATEAU" | "OSCILLATION" | "DAMPING_EXPLOSION" | "REJECTION_STREAK"
    detail: str


@dataclass(frozen=True)
class RecoveryAction:
    """Deterministic stall-recovery strategy recommended to the solver loop."""

    strategy: str  # "CONTINUE" | "CONVERGED" | "INCREASE_DAMPING" | "RESET_TRUST_REGION" | "PERTURB_ESCAPE" | "SWITCH_SVD_FALLBACK"
    next_lambda: float
    perturbation_scale: float
    reason: str


@dataclass(frozen=True)
class ConvergenceSummary:
    """Aggregate summary of a sketch solve trace."""

    n_iterations: int
    n_accepted: int
    n_rejected: int
    initial_residual: float
    final_residual: float
    reduction_ratio: float
    total_pcg_iters: int
    converged: bool
    stall: StallDiagnostic
    recommended_action: RecoveryAction


def classify_trust_region_gain(rho_gain: float) -> str:
    """Classify the trust-region gain ratio rho = actual_red / predicted_red."""
    if not math.isfinite(rho_gain) or rho_gain <= 0.0:
        return "REJECT"
    if rho_gain < 0.25:
        return "POOR"
    if rho_gain < 0.75:
        return "GOOD"
    return "EXCELLENT"


def detect_stall_condition(
    records: Sequence[SolverIterationRecord],
    *,
    residual_tol: float = 1e-9,
    plateau_window: int = 4,
    plateau_rel_tol: float = 1e-3,
    max_lambda: float = 1e8,
    max_rejections: int = 4,
) -> StallDiagnostic:
    """Inspect recent iterations for plateau, oscillation, or damping blowup."""
    if not records:
        return StallDiagnostic(stalled=False, kind="NONE", detail="no iterations yet")

    last = records[-1]
    if last.residual_norm <= residual_tol:
        return StallDiagnostic(stalled=False, kind="NONE", detail="converged")

    if last.lambda_damping >= max_lambda:
        return StallDiagnostic(
            stalled=True,
            kind="DAMPING_EXPLOSION",
            detail=f"lambda={last.lambda_damping:.2e} exceeded {max_lambda:.2e}",
        )

    # Check consecutive rejected steps at the tail
    rej_streak = 0
    for rec in reversed(records):
        if not rec.accepted:
            rej_streak += 1
        else:
            break
    if rej_streak >= max_rejections:
        return StallDiagnostic(
            stalled=True,
            kind="REJECTION_STREAK",
            detail=f"{rej_streak} consecutive rejected trust-region steps",
        )

    if len(records) >= plateau_window:
        window = records[-plateau_window:]
        res_vals = [r.residual_norm for r in window]
        # Oscillation: alternating sign of delta_residual
        deltas = [res_vals[i + 1] - res_vals[i] for i in range(len(res_vals) - 1)]
        if len(deltas) >= 3 and all(
            deltas[i] * deltas[i + 1] < 0.0 for i in range(len(deltas) - 1)
        ):
            return StallDiagnostic(
                stalled=True,
                kind="OSCILLATION",
                detail=f"residual oscillated across last {plateau_window} iterations",
            )

        r_start = max(res_vals[0], 1e-15)
        rel_drop = (res_vals[0] - res_vals[-1]) / r_start
        if rel_drop < plateau_rel_tol:
            return StallDiagnostic(
                stalled=True,
                kind="PLATEAU",
                detail=f"relative residual drop {rel_drop:.2e} < {plateau_rel_tol:.2e} over {plateau_window} iters",
            )

    return StallDiagnostic(stalled=False, kind="NONE", detail="progressing")


def recommend_stall_recovery(
    records: Sequence[SolverIterationRecord],
    *,
    residual_tol: float = 1e-9,
) -> RecoveryAction:
    """Return a deterministic next-step recovery action for the solver."""
    if not records:
        return RecoveryAction("CONTINUE", 1e-3, 0.0, "initial iteration")

    last = records[-1]
    if last.residual_norm <= residual_tol:
        return RecoveryAction(
            strategy="CONVERGED",
            next_lambda=last.lambda_damping,
            perturbation_scale=0.0,
            reason=f"residual {last.residual_norm:.2e} <= {residual_tol:.2e}",
        )

    diag = detect_stall_condition(records, residual_tol=residual_tol)
    if diag.kind == "DAMPING_EXPLOSION":
        return RecoveryAction(
            strategy="SWITCH_SVD_FALLBACK",
            next_lambda=1e-2,
            perturbation_scale=0.0,
            reason=diag.detail,
        )
    if diag.kind == "OSCILLATION":
        return RecoveryAction(
            strategy="INCREASE_DAMPING",
            next_lambda=min(last.lambda_damping * 10.0, 1e6),
            perturbation_scale=0.0,
            reason=diag.detail,
        )
    if diag.kind == "REJECTION_STREAK":
        return RecoveryAction(
            strategy="RESET_TRUST_REGION",
            next_lambda=max(1e-2, last.lambda_damping * 0.1),
            perturbation_scale=0.0,
            reason=diag.detail,
        )
    if diag.kind == "PLATEAU":
        return RecoveryAction(
            strategy="PERTURB_ESCAPE",
            next_lambda=max(1e-3, last.lambda_damping * 0.5),
            perturbation_scale=max(1e-5, min(1e-2, last.residual_norm * 0.05)),
            reason=diag.detail,
        )

    gain_class = classify_trust_region_gain(last.rho_gain)
    if gain_class == "EXCELLENT":
        next_lam = max(1e-9, last.lambda_damping * 0.3)
    elif gain_class == "GOOD":
        next_lam = last.lambda_damping
    else:
        next_lam = min(1e8, last.lambda_damping * 4.0)
    return RecoveryAction(
        strategy="CONTINUE",
        next_lambda=next_lam,
        perturbation_scale=0.0,
        reason=f"trust-region gain {gain_class}",
    )


class SolverConvergenceTrace:
    """Mutable telemetry recorder for one sketch solve session."""

    def __init__(self, sketch_name: str, *, residual_tol: float = 1e-9) -> None:
        self.sketch_name = sketch_name
        self.residual_tol = float(residual_tol)
        self._records: list[SolverIterationRecord] = []

    def record(
        self,
        *,
        residual_norm: float,
        step_norm: float,
        lambda_damping: float,
        rho_gain: float,
        pcg_iters: int,
        accepted: bool,
        elapsed_ms: float = 0.0,
    ) -> SolverIterationRecord:
        rec = SolverIterationRecord(
            iteration=len(self._records),
            residual_norm=float(residual_norm),
            step_norm=float(step_norm),
            lambda_damping=float(lambda_damping),
            rho_gain=float(rho_gain),
            pcg_iters=int(pcg_iters),
            accepted=bool(accepted),
            elapsed_ms=float(elapsed_ms),
        )
        self._records.append(rec)
        return rec

    @property
    def records(self) -> tuple[SolverIterationRecord, ...]:
        return tuple(self._records)

    def summary(self) -> ConvergenceSummary:
        if not self._records:
            empty_diag = StallDiagnostic(False, "NONE", "empty trace")
            empty_act = RecoveryAction("CONTINUE", 1e-3, 0.0, "empty trace")
            return ConvergenceSummary(
                n_iterations=0,
                n_accepted=0,
                n_rejected=0,
                initial_residual=0.0,
                final_residual=0.0,
                reduction_ratio=1.0,
                total_pcg_iters=0,
                converged=False,
                stall=empty_diag,
                recommended_action=empty_act,
            )

        r0 = self._records[0].residual_norm
        rf = self._records[-1].residual_norm
        ratio = rf / max(r0, 1e-15)
        diag = detect_stall_condition(self._records, residual_tol=self.residual_tol)
        action = recommend_stall_recovery(self._records, residual_tol=self.residual_tol)
        return ConvergenceSummary(
            n_iterations=len(self._records),
            n_accepted=sum(1 for r in self._records if r.accepted),
            n_rejected=sum(1 for r in self._records if not r.accepted),
            initial_residual=r0,
            final_residual=rf,
            reduction_ratio=ratio,
            total_pcg_iters=sum(r.pcg_iters for r in self._records),
            converged=rf <= self.residual_tol,
            stall=diag,
            recommended_action=action,
        )

    def to_json(self) -> str:
        s = self.summary()
        payload = {
            "sketch_name": self.sketch_name,
            "residual_tol": self.residual_tol,
            "converged": s.converged,
            "stall_kind": s.stall.kind,
            "recommended_strategy": s.recommended_action.strategy,
            "records": [r.to_dict() for r in self._records],
        }
        return json.dumps(payload, sort_keys=True, indent=2)


__all__ = [
    "ConvergenceSummary",
    "RecoveryAction",
    "SolverConvergenceTrace",
    "SolverIterationRecord",
    "StallDiagnostic",
    "classify_trust_region_gain",
    "detect_stall_condition",
    "recommend_stall_recovery",
]
