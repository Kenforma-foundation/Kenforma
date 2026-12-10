"""
kenforma.solver.variables
=========================
Variable registry — manages Sympy symbols and current values
for all sketch entities entering the constraint solver.

Each point contributes two variables (x, y).
Free parameters contribute one scalar variable each.
Fixed variables are substituted out before the numeric solve.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

import numpy as np
import sympy as sp


@dataclass
class SolverVariable:
    """
    A scalar variable in the constraint system.

    Parameters
    ----------
    name : str
        Variable name, e.g. 'A_x', 'A_y', 'R_free'.
    sym : sp.Symbol
        Sympy symbol for this variable.
    value : float
        Current numeric value in SI units.
    fixed : bool
        If True, the solver cannot vary this variable.
        Fixed variables are substituted as constants.
    lo : float, optional
        Lower bound in SI (for free parameters).
    hi : float, optional
        Upper bound in SI (for free parameters).
    """
    name:  str
    sym:   sp.Symbol
    value: float
    fixed: bool          = False
    lo:    Optional[float] = None
    hi:    Optional[float] = None

    @property
    def bounded(self) -> bool:
        return self.lo is not None or self.hi is not None


class VariableRegistry:
    """
    Manages all symbolic variables for the constraint system.

    Creates x/y Sympy symbols for each point, and scalar symbols
    for free parameters. Tracks which variables are fixed (cannot
    be changed by the solver) vs free (solver can vary them).

    Usage
    -----
        reg = VariableRegistry()
        x, y = reg.add_point('A', 1.0, 2.0, fixed=False)
        reg.add_point('origin', 0.0, 0.0, fixed=True)
        r = reg.add_scalar('R', 0.025, lo=0.001, hi=0.1)
    """

    def __init__(self):
        self._vars:    list[SolverVariable]       = []
        self._by_name: dict[str, SolverVariable]  = {}

    def add_point(
        self,
        point_name: str,
        x_val:      float,
        y_val:      float,
        fixed:      bool = False,
    ) -> tuple[sp.Symbol, sp.Symbol]:
        """
        Register a point's x and y as solver variables.

        Returns Sympy symbols for x and y.
        """
        x_name = f'{point_name}_x'
        y_name = f'{point_name}_y'
        x_sym  = sp.Symbol(x_name, real=True)
        y_sym  = sp.Symbol(y_name, real=True)

        vx = SolverVariable(x_name, x_sym, x_val, fixed=fixed)
        vy = SolverVariable(y_name, y_sym, y_val, fixed=fixed)

        self._vars.append(vx)
        self._vars.append(vy)
        self._by_name[x_name] = vx
        self._by_name[y_name] = vy

        return x_sym, y_sym

    def add_scalar(
        self,
        name:  str,
        value: float,
        fixed: bool          = False,
        lo:    Optional[float] = None,
        hi:    Optional[float] = None,
    ) -> sp.Symbol:
        """Register a scalar free parameter."""
        positive = lo is not None and lo >= 0
        sym = sp.Symbol(name, real=True, positive=positive)
        var = SolverVariable(name, sym, value, fixed=fixed, lo=lo, hi=hi)
        self._vars.append(var)
        self._by_name[name] = var
        return sym

    # ── Access ────────────────────────────────────────────────────────────────

    @property
    def free_vars(self) -> list[SolverVariable]:
        """Variables the solver is allowed to modify."""
        return [v for v in self._vars if not v.fixed]

    @property
    def all_vars(self) -> list[SolverVariable]:
        return list(self._vars)

    def get(self, name: str) -> Optional[SolverVariable]:
        return self._by_name.get(name)

    # ── Numeric interface ─────────────────────────────────────────────────────

    def initial_values(self) -> np.ndarray:
        """Initial value vector for free variables (SI)."""
        return np.array([v.value for v in self.free_vars])

    def bounds(self) -> list[tuple]:
        """Bounds list for scipy minimize, one entry per free variable."""
        return [(v.lo, v.hi) for v in self.free_vars]

    def update_from_vector(self, x: np.ndarray) -> None:
        """Update free variable values from solver output vector."""
        for i, var in enumerate(self.free_vars):
            var.value = float(x[i])

    # ── Sympy interface ───────────────────────────────────────────────────────

    def substitution_dict(self) -> dict:
        """
        Sympy substitution dict for FIXED variables only.

        Free variables must remain symbolic so the solver can vary them.
        Used to eliminate constants from residual expressions before
        passing them to the numeric solver.
        """
        return {v.sym: v.value for v in self._vars if v.fixed}

    def full_substitution_dict(self) -> dict:
        """
        Sympy substitution dict for ALL variables (fixed and free).

        Used for final residual evaluation after solve completes.
        """
        return {v.sym: v.value for v in self._vars}

    def symbol_dict(self) -> dict:
        """Map from variable name to Sympy symbol."""
        return {v.name: v.sym for v in self._vars}

    # ── Utilities ─────────────────────────────────────────────────────────────

    def __len__(self) -> int:
        return len(self.free_vars)

    def __repr__(self) -> str:
        return (f"VariableRegistry({len(self._vars)} total, "
                f"{len(self.free_vars)} free)")
