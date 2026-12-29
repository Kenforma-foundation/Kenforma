"""
kenforma.solver.reduction
=========================
Symbolic reduction pass using Sympy.

Attempts to solve linear constraints analytically before the numeric
solver runs. This reduces the size of the numeric problem and catches
over/underconstrained situations early.

Strategy
--------
1. Collect all residual expressions
2. Classify as linear vs nonlinear (using polynomial degree)
3. Solve linear subset with sp.solve()
4. Substitute solved variables back into nonlinear residuals
5. Report remaining system to numeric solver

Only linear constraints are eliminated. Nonlinear constraints (e.g.
squared-length residuals) always pass through to the numeric solver.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING

import sympy as sp

from kenforma.solver.config import SolverConfig

if TYPE_CHECKING:
    from kenforma.solver.variables import VariableRegistry


@dataclass
class ReductionResult:
    """Result of the symbolic reduction pass."""
    residuals:           list[sp.Expr]  # Remaining symbolic residuals
    substitutions:       dict           # Variables eliminated analytically
    n_eliminated:        int            # Constraints eliminated symbolically
    is_overconstrained:  bool
    is_underconstrained: bool
    remaining_dof:       int
    warnings:            list[str] = field(default_factory=list)


class SympyReducer:
    """
    Symbolic reduction pass using Sympy.

    Eliminates linear constraints analytically, reducing the size of
    the numeric problem. Nonlinear constraints pass through unchanged.

    Parameters
    ----------
    config : SolverConfig
        Solver configuration. If config.sympy_simplify is False,
        no symbolic reduction is performed.
    """

    def __init__(self, config: SolverConfig):
        self._config = config

    def reduce(
        self,
        residuals: list[sp.Expr],
        var_reg:   'VariableRegistry',
    ) -> ReductionResult:
        """
        Attempt symbolic reduction of the constraint system.

        Parameters
        ----------
        residuals : list of Sympy expressions
            Each should equal zero when constraint is satisfied.
            Fixed variables must already be substituted out.
        var_reg : VariableRegistry
            Variable registry with all symbols.

        Returns
        -------
        ReductionResult
        """
        if not residuals:
            return ReductionResult(
                residuals=[], substitutions={}, n_eliminated=0,
                is_overconstrained=False, is_underconstrained=True,
                remaining_dof=len(var_reg),
            )

        free_syms     = [v.sym for v in var_reg.free_vars]
        substitutions = {}
        remaining     = list(residuals)
        eliminated    = 0
        warnings      = []

        if self._config.sympy_simplify and free_syms:
            # Classify residuals by linearity
            linear, nonlinear = self._classify(remaining, free_syms)

            if linear:
                try:
                    sol = sp.solve(linear, free_syms, dict=True)
                    if sol and isinstance(sol, list) and len(sol) > 0:
                        sol_dict = sol[0]
                        substitutions.update(sol_dict)
                        # Substitute into nonlinear residuals
                        from kenforma.solver.hierarchical import _fast_subs
                        nonlinear = [
                            _fast_subs(r, sol_dict) for r in nonlinear
                        ]
                        eliminated += len(linear)
                        # Remove trivially satisfied residuals
                        remaining = [
                            r for r in nonlinear
                            if r != sp.Integer(0) and r != sp.Float(0.0)
                        ]
                    else:
                        remaining = linear + nonlinear
                except (sp.SympifyError, ValueError, TypeError):
                    # SympifyError: linear_eq_to_matrix couldn't process the
                    # symbolic expressions. ValueError/TypeError: shape or
                    # symbol mismatch. Fall back to keeping all residuals.
                    remaining = linear + nonlinear
            else:
                remaining = nonlinear

        # Estimate remaining DOF
        n_free      = len(var_reg.free_vars) - len(substitutions)
        n_remaining = len(remaining)
        remaining_dof = max(0, n_free - n_remaining)

        is_overconstrained  = n_remaining > n_free > 0
        is_underconstrained = remaining_dof > 0

        if is_overconstrained:
            warnings.append(
                f"System may be overconstrained: "
                f"{n_remaining} residuals for {n_free} variables"
            )

        return ReductionResult(
            residuals=remaining,
            substitutions=substitutions,
            n_eliminated=eliminated,
            is_overconstrained=is_overconstrained,
            is_underconstrained=is_underconstrained,
            remaining_dof=remaining_dof,
            warnings=warnings,
        )

    def _classify(
        self,
        residuals: list[sp.Expr],
        free_syms: list[sp.Symbol],
    ) -> tuple[list[sp.Expr], list[sp.Expr]]:
        """
        Classify residuals as linear or nonlinear in the free symbols.

        Uses polynomial degree — degree ≤ 1 is linear.
        """
        linear    = []
        nonlinear = []
        for r in residuals:
            if self._is_linear(r, free_syms):
                linear.append(r)
            else:
                nonlinear.append(r)
        return linear, nonlinear

    @staticmethod
    def _is_linear(expr: sp.Expr, syms: list[sp.Symbol]) -> bool:
        """True if expr is linear (degree ≤ 1) in all given symbols."""
        try:
            p = expr.as_poly(*syms)
            if p is None:
                return False
            return p.total_degree() <= 1
        except (sp.SympifyError, ValueError, AttributeError):
            # Expr isn't polynomial in these symbols, or contains a node
            # as_poly can't handle (e.g. transcendentals). Treat as nonlinear.
            return False
