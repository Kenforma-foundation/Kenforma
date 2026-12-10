"""AST-sandboxed parametric equation solver, unit-aware globals & design-table evaluator."""

from __future__ import annotations

import ast
from dataclasses import dataclass
import math
from typing import Any, Mapping, Sequence

_LENGTH_TO_MM: dict[str, float] = {
    "mm": 1.0,
    "cm": 10.0,
    "m": 1000.0,
    "in": 25.4,
    "inch": 25.4,
}

_ANGLE_TO_DEG: dict[str, float] = {
    "deg": 1.0,
    "degree": 1.0,
    "rad": 180.0 / math.pi,
}

_SAFE_FUNCS: dict[str, Any] = {
    "abs": abs,
    "min": min,
    "max": max,
    "round": round,
    "sqrt": math.sqrt,
    "sin": math.sin,
    "cos": math.cos,
    "tan": math.tan,
    "asin": math.asin,
    "acos": math.acos,
    "atan": math.atan,
    "atan2": math.atan2,
    "radians": math.radians,
    "degrees": math.degrees,
    "floor": math.floor,
    "ceil": math.ceil,
}

_SAFE_CONSTS: dict[str, float] = {
    "pi": math.pi,
    "tau": math.tau,
    "e": math.e,
}


class EquationSecurityError(ValueError):
    """Raised when an equation contains disallowed AST constructs."""


class EquationCycleError(ValueError):
    """Raised when parametric equations contain a cyclic dependency."""


@dataclass(frozen=True)
class ParamEquation:
    """Single named parametric equation or constant with optional unit."""

    name: str
    expression: str
    unit: str = "mm"

    def to_dict(self) -> dict[str, Any]:
        return {"name": self.name, "expression": self.expression, "unit": self.unit}


@dataclass(frozen=True)
class DesignTableRowResult:
    """Evaluated parameter map for a single design-table configuration row."""

    config_name: str
    values: dict[str, float]
    units: dict[str, str]
    evaluation_order: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            "config_name": self.config_name,
            "values": {k: float(v) for k, v in sorted(self.values.items())},
            "units": dict(sorted(self.units.items())),
            "evaluation_order": list(self.evaluation_order),
        }


def convert_unit_value(value: float, from_unit: str, to_unit: str) -> float:
    """Convert scalar value between compatible length or angle units."""
    if from_unit == to_unit or from_unit == "" or to_unit == "":
        return float(value)
    if from_unit in _LENGTH_TO_MM and to_unit in _LENGTH_TO_MM:
        return float(value) * _LENGTH_TO_MM[from_unit] / _LENGTH_TO_MM[to_unit]
    if from_unit in _ANGLE_TO_DEG and to_unit in _ANGLE_TO_DEG:
        return float(value) * _ANGLE_TO_DEG[from_unit] / _ANGLE_TO_DEG[to_unit]
    raise ValueError(f"Incompatible units: {from_unit!r} -> {to_unit!r}")


def _validate_and_extract_deps(expr: str) -> tuple[ast.Expression, set[str]]:
    """Parse expr into AST, enforce strict sandbox, and return referenced variable names."""
    try:
        tree = ast.parse(expr, mode="eval")
    except SyntaxError as exc:
        raise EquationSecurityError(f"Invalid equation syntax {expr!r}: {exc}") from exc

    deps: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Expression, ast.BinOp, ast.UnaryOp, ast.Load)):
            continue
        if isinstance(
            node,
            (
                ast.Add,
                ast.Sub,
                ast.Mult,
                ast.Div,
                ast.FloorDiv,
                ast.Mod,
                ast.Pow,
                ast.UAdd,
                ast.USub,
            ),
        ):
            continue
        if isinstance(node, ast.Constant):
            if not isinstance(node.value, (int, float)) or isinstance(node.value, bool):
                raise EquationSecurityError(f"Non-numeric constant not allowed: {node.value!r}")
            continue
        if isinstance(node, ast.Name):
            if node.id.startswith("_"):
                raise EquationSecurityError(f"Dunder/private name not allowed: {node.id!r}")
            if node.id not in _SAFE_FUNCS and node.id not in _SAFE_CONSTS:
                deps.add(node.id)
            continue
        if isinstance(node, ast.Call):
            if not isinstance(node.func, ast.Name) or node.func.id not in _SAFE_FUNCS:
                raise EquationSecurityError(f"Disallowed function call in {expr!r}")
            if node.keywords:
                raise EquationSecurityError("Keyword arguments not allowed in parametric equations")
            continue
        raise EquationSecurityError(f"Disallowed AST node {type(node).__name__} in {expr!r}")
    return tree, deps


def _eval_ast_node(node: ast.AST, env: Mapping[str, float]) -> float:
    if isinstance(node, ast.Expression):
        return _eval_ast_node(node.body, env)
    if isinstance(node, ast.Constant):
        return float(node.value)
    if isinstance(node, ast.Name):
        if node.id in _SAFE_CONSTS:
            return _SAFE_CONSTS[node.id]
        if node.id in env:
            return float(env[node.id])
        raise KeyError(f"Undefined parameter {node.id!r}")
    if isinstance(node, ast.UnaryOp):
        val = _eval_ast_node(node.operand, env)
        return +val if isinstance(node.op, ast.UAdd) else -val
    if isinstance(node, ast.BinOp):
        lhs = _eval_ast_node(node.left, env)
        rhs = _eval_ast_node(node.right, env)
        if isinstance(node.op, ast.Add):
            return lhs + rhs
        if isinstance(node.op, ast.Sub):
            return lhs - rhs
        if isinstance(node.op, ast.Mult):
            return lhs * rhs
        if isinstance(node.op, ast.Div):
            return lhs / rhs
        if isinstance(node.op, ast.FloorDiv):
            return lhs // rhs
        if isinstance(node.op, ast.Mod):
            return lhs % rhs
        if isinstance(node.op, ast.Pow):
            return lhs ** rhs
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
        fn = _SAFE_FUNCS[node.func.id]
        args = [_eval_ast_node(a, env) for a in node.args]
        return float(fn(*args))
    raise EquationSecurityError(f"Cannot evaluate AST node {type(node).__name__}")


def solve_param_equations(
    equations: Sequence[ParamEquation],
    *,
    overrides: Mapping[str, float] | None = None,
    config_name: str = "Default",
) -> DesignTableRowResult:
    """Topologically sort and evaluate AST-sandboxed parametric equations."""
    eq_map: dict[str, ParamEquation] = {}
    trees: dict[str, ast.Expression] = {}
    deps_map: dict[str, set[str]] = {}
    units_map: dict[str, str] = {}

    for eq in equations:
        if eq.name in eq_map:
            raise ValueError(f"Duplicate parameter {eq.name!r}")
        eq_map[eq.name] = eq
        units_map[eq.name] = eq.unit

    ov = dict(overrides or {})
    for name, eq in eq_map.items():
        if name in ov:
            deps_map[name] = set()
        else:
            tree, deps = _validate_and_extract_deps(eq.expression)
            trees[name] = tree
            deps_map[name] = deps

    for name, deps in deps_map.items():
        missing = [d for d in sorted(deps) if d not in eq_map and d not in ov]
        if missing:
            raise KeyError(f"Parameter {name!r} references undefined symbol(s): {missing}")

    # Kahn's topological sort with deterministic alphabetical tie-breaking
    in_degree: dict[str, int] = {k: len(v & set(eq_map)) for k, v in deps_map.items()}
    dependents: dict[str, list[str]] = {k: [] for k in eq_map}
    for name, deps in deps_map.items():
        for d in deps:
            if d in dependents:
                dependents[d].append(name)

    ready = sorted(k for k, deg in in_degree.items() if deg == 0)
    order: list[str] = []
    while ready:
        cur = ready.pop(0)
        order.append(cur)
        for nxt in sorted(dependents[cur]):
            in_degree[nxt] -= 1
            if in_degree[nxt] == 0:
                ready.append(nxt)
                ready.sort()

    if len(order) != len(eq_map):
        cyclic = sorted(set(eq_map) - set(order))
        raise EquationCycleError(f"Cyclic dependency detected among parameters: {cyclic}")

    env: dict[str, float] = {k: float(v) for k, v in ov.items()}
    for name in order:
        if name in ov:
            env[name] = float(ov[name])
        else:
            val = _eval_ast_node(trees[name], env)
            if not math.isfinite(val):
                raise ValueError(f"Parameter {name!r} evaluated to non-finite value {val}")
            env[name] = float(val)

    return DesignTableRowResult(
        config_name=config_name,
        values={k: env[k] for k in order},
        units=units_map,
        evaluation_order=tuple(order),
    )


def evaluate_design_table(
    base_equations: Sequence[ParamEquation],
    configurations: Mapping[str, Mapping[str, float]],
) -> list[DesignTableRowResult]:
    """Evaluate a multi-configuration design table matrix deterministically."""
    return [
        solve_param_equations(base_equations, overrides=overrides, config_name=cfg_name)
        for cfg_name, overrides in sorted(configurations.items())
    ]
