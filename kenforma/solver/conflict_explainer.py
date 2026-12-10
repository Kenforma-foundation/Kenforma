"""SVD null-space & MUS diagnostic engine for conflicting vs redundant sketch constraints."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Sequence

import numpy as np


@dataclass(frozen=True)
class DependencyCluster:
    """Single linear dependency among constraints discovered in the left null-space of J."""

    cluster_id: int
    status: str  # "CONFLICTING" or "REDUNDANT"
    constraint_ids: tuple[str, ...]
    inconsistency_norm: float
    suggested_removal: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "cluster_id": int(self.cluster_id),
            "status": self.status,
            "constraint_ids": list(self.constraint_ids),
            "inconsistency_norm": float(self.inconsistency_norm),
            "suggested_removal": self.suggested_removal,
        }


@dataclass(frozen=True)
class ConflictDiagnosticReport:
    """Full SVD rank, DOF, redundant vs conflicting MUS clusters & removal suggestions."""

    n_variables: int
    n_constraints: int
    jacobian_rank: int
    degrees_of_freedom: int
    n_redundant_constraints: int
    n_conflicting_clusters: int
    n_redundant_clusters: int
    health: str  # "GREEN", "YELLOW_UNDERCONSTRAINED", "ORANGE_REDUNDANT", "RED_CONFLICTING"
    clusters: tuple[DependencyCluster, ...]
    recommended_removals: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            "n_variables": int(self.n_variables),
            "n_constraints": int(self.n_constraints),
            "jacobian_rank": int(self.jacobian_rank),
            "degrees_of_freedom": int(self.degrees_of_freedom),
            "n_redundant_constraints": int(self.n_redundant_constraints),
            "n_conflicting_clusters": int(self.n_conflicting_clusters),
            "n_redundant_clusters": int(self.n_redundant_clusters),
            "health": self.health,
            "clusters": [c.to_dict() for c in self.clusters],
            "recommended_removals": list(self.recommended_removals),
        }


def diagnose_constraint_conflicts(
    jacobian: np.ndarray,
    residuals: np.ndarray,
    constraint_ids: Sequence[str],
    *,
    priorities: Sequence[int] | None = None,
    sv_tol: float = 1e-8,
    conflict_tol: float = 1e-5,
    weight_tol: float = 1e-4,
) -> ConflictDiagnosticReport:
    """Diagnose conflicting vs redundant constraints using SVD left null-space analysis."""
    j_mat = np.asarray(jacobian, dtype=np.float64)
    r_vec = np.asarray(residuals, dtype=np.float64).ravel()
    if j_mat.ndim != 2:
        raise ValueError("jacobian must be a 2D array of shape (m, n)")
    m, n = j_mat.shape
    if r_vec.size != m or len(constraint_ids) != m:
        raise ValueError("residuals and constraint_ids must match jacobian row count")

    prio = list(priorities) if priorities is not None else [1] * m
    if len(prio) != m:
        raise ValueError("priorities must match constraint_ids length")

    if m == 0:
        return ConflictDiagnosticReport(
            n_variables=n,
            n_constraints=0,
            jacobian_rank=0,
            degrees_of_freedom=n,
            n_redundant_constraints=0,
            n_conflicting_clusters=0,
            n_redundant_clusters=0,
            health="GREEN" if n == 0 else "YELLOW_UNDERCONSTRAINED",
            clusters=(),
            recommended_removals=(),
        )

    u_mat, s_vals, _vt = np.linalg.svd(j_mat, full_matrices=True)
    max_sv = float(s_vals[0]) if s_vals.size > 0 else 0.0
    cutoff = max(sv_tol, sv_tol * max_sv)
    rank = int(np.sum(s_vals > cutoff))
    dof = max(0, n - rank)
    n_null = m - rank

    # Left null-space basis columns: u_mat[:, rank:m]
    clusters: list[DependencyCluster] = []
    removals: list[str] = []
    n_conf = 0
    n_red = 0

    for k in range(n_null):
        u_col = u_mat[:, rank + k]
        max_u = float(np.max(np.abs(u_col)))
        if max_u <= 1e-12:
            continue
        active_idx = [i for i in range(m) if abs(float(u_col[i])) >= weight_tol * max_u]
        if not active_idx:
            continue

        # Projection of residual onto left null-space vector detects inconsistency!
        inconsistency = abs(float(np.dot(u_col, r_vec)))
        is_conflict = inconsistency > conflict_tol
        status = "CONFLICTING" if is_conflict else "REDUNDANT"
        if is_conflict:
            n_conf += 1
        else:
            n_red += 1

        # Suggest removing lowest-priority constraint with strongest participation (tie-break: latest)
        best_idx = min(
            active_idx,
            key=lambda_less_removal_key(prio, u_col),
        )
        rem_id = str(constraint_ids[best_idx])
        if rem_id not in removals:
            removals.append(rem_id)

        clusters.append(
            DependencyCluster(
                cluster_id=k,
                status=status,
                constraint_ids=tuple(str(constraint_ids[i]) for i in active_idx),
                inconsistency_norm=float(inconsistency),
                suggested_removal=rem_id,
            )
        )

    if n_conf > 0:
        health = "RED_CONFLICTING"
    elif n_red > 0:
        health = "ORANGE_REDUNDANT"
    elif dof > 0:
        health = "YELLOW_UNDERCONSTRAINED"
    else:
        health = "GREEN"

    return ConflictDiagnosticReport(
        n_variables=n,
        n_constraints=m,
        jacobian_rank=rank,
        degrees_of_freedom=dof,
        n_redundant_constraints=n_null,
        n_conflicting_clusters=n_conf,
        n_redundant_clusters=n_red,
        health=health,
        clusters=tuple(clusters),
        recommended_removals=tuple(removals),
    )


def lambda_less_removal_key(priorities: Sequence[int], u_col: np.ndarray) -> Any:
    """Return a deterministic sort-key callable favoring lowest priority, highest weight, latest index."""

    def _key(idx: int) -> tuple[int, float, int]:
        return (int(priorities[idx]), -round(abs(float(u_col[idx])), 6), -idx)

    return _key
