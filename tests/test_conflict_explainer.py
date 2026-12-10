"""Tests for SVD null-space & MUS constraint conflict/redundancy explainer."""

from __future__ import annotations

import json

import numpy as np
import pytest

from kenforma.solver.conflict_explainer import diagnose_constraint_conflicts


def test_detects_conflicting_vs_redundant_constraints_with_removal_advice() -> None:
    # 2 variables (x0, x1):
    # C1: x0 = 0, C2: x1 - x0 = 10, C3: x1 = 15 (CONFLICTS with C1+C2 -> residual inconsistency = 5!)
    j_mat = np.array(
        [
            [1.0, 0.0],
            [-1.0, 1.0],
            [0.0, 1.0],
        ],
        dtype=float,
    )
    # At (x0=0, x1=10): r1=0, r2=0, r3=10-15=-5
    r_conflict = np.array([0.0, 0.0, -5.0], dtype=float)
    rep = diagnose_constraint_conflicts(j_mat, r_conflict, ["C1_fix", "C2_len", "C3_bad"], priorities=[10, 5, 1])
    assert rep.health == "RED_CONFLICTING"
    assert rep.jacobian_rank == 2
    assert rep.degrees_of_freedom == 0
    assert rep.n_conflicting_clusters == 1
    assert rep.recommended_removals == ("C3_bad",)
    assert '"health": "RED_CONFLICTING"' in json.dumps(rep.to_dict())

    # Same Jacobian, consistent residuals (x1 = 10 -> r = [0, 0, 0]): REDUNDANT, not conflicting!
    r_redundant = np.array([0.0, 0.0, 0.0], dtype=float)
    rep_red = diagnose_constraint_conflicts(j_mat, r_redundant, ["C1_fix", "C2_len", "C3_dup"], priorities=[10, 5, 1])
    assert rep_red.health == "ORANGE_REDUNDANT"
    assert rep_red.n_conflicting_clusters == 0
    assert rep_red.n_redundant_clusters == 1
    assert rep_red.recommended_removals == ("C3_dup",)


def test_well_constrained_and_underconstrained_health() -> None:
    j_ok = np.eye(2)
    rep_ok = diagnose_constraint_conflicts(j_ok, np.zeros(2), ["C1", "C2"])
    assert rep_ok.health == "GREEN" and rep_ok.degrees_of_freedom == 0

    j_under = np.array([[1.0, 0.0, 0.0]])
    rep_u = diagnose_constraint_conflicts(j_under, np.zeros(1), ["C1"])
    assert rep_u.health == "YELLOW_UNDERCONSTRAINED" and rep_u.degrees_of_freedom == 2

    with pytest.raises(ValueError):
        diagnose_constraint_conflicts(j_ok, np.zeros(3), ["C1", "C2"])
