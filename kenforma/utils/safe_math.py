"""Safe AST-whitelisted mathematical expression evaluator.

Evaluates scalar arithmetic & standard ``math`` functions without Python's
``eval()`` or ``exec()``. Zero eager OpenCASCADE or UI imports.
"""

from __future__ import annotations

import ast
import math
import operator
from typing import Callable, Mapping, Optional

_MAX_EXPONENT = 1000.0
_MAX_EXPR_LEN = 1024

_BIN_OPS: dict[type[ast.operator], Callable[[float, float], float]] = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod,
}

_UNARY_OPS: dict[type[ast.unaryop], Callable[[float], float]] = {
    ast.UAdd: operator.pos,
    ast.USub: operator.neg,
}

_SAFE_CONSTANTS: dict[str, float] = {
    'pi': math.pi,
    'e': math.e,
    'tau': math.tau,
    'inf': math.inf,
    'nan': math.nan,
}

_SAFE_FUNCS: dict[str, Callable[..., float]] = {
    'abs': abs,
    'acos': math.acos,
    'asin': math.asin,
    'atan': math.atan,
    'atan2': math.atan2,
    'ceil': math.ceil,
    'cos': math.cos,
    'cosh': math.cosh,
    'degrees': math.degrees,
    'exp': math.exp,
    'fabs': math.fabs,
    'floor': math.floor,
    'hypot': math.hypot,
    'log': math.log,
    'log10': math.log10,
    'log2': math.log2,
    'max': max,
    'min': min,
    'pow': math.pow,
    'radians': math.radians,
    'round': round,
    'sin': math.sin,
    'sinh': math.sinh,
    'sqrt': math.sqrt,
    'tan': math.tan,
    'tanh': math.tanh,
}


def _eval_node(node: ast.AST, env: Mapping[str, float]) -> float:
    if isinstance(node, ast.Expression):
        return _eval_node(node.body, env)
    if isinstance(node, ast.Constant):
        if isinstance(node.value, bool) or not isinstance(node.value, (int, float)):
            raise ValueError(f'Unsupported literal in math expression: {node.value!r}')
        return float(node.value)
    if isinstance(node, ast.UnaryOp):
        op_fn = _UNARY_OPS.get(type(node.op))
        if op_fn is None:
            raise ValueError(f'Unsupported unary operator: {type(node.op).__name__}')
        return float(op_fn(_eval_node(node.operand, env)))
    if isinstance(node, ast.BinOp):
        left = _eval_node(node.left, env)
        right = _eval_node(node.right, env)
        if isinstance(node.op, ast.Pow):
            if abs(right) > _MAX_EXPONENT:
                raise ValueError(f'Exponent magnitude {right!r} exceeds limit {_MAX_EXPONENT}')
            return float(operator.pow(left, right))
        op_fn = _BIN_OPS.get(type(node.op))
        if op_fn is None:
            raise ValueError(f'Unsupported binary operator: {type(node.op).__name__}')
        return float(op_fn(left, right))
    if isinstance(node, ast.Name):
        if node.id in env:
            return float(env[node.id])
        if node.id in _SAFE_CONSTANTS:
            return float(_SAFE_CONSTANTS[node.id])
        raise ValueError(f'Unknown identifier in math expression: {node.id!r}')
    if isinstance(node, ast.Call):
        if not isinstance(node.func, ast.Name) or node.keywords:
            raise ValueError('Only direct positional calls to whitelisted math functions are allowed')
        fn = _SAFE_FUNCS.get(node.func.id)
        if fn is None:
            raise ValueError(f'Disallowed function in math expression: {node.func.id!r}')
        args = [_eval_node(arg, env) for arg in node.args]
        if node.func.id == 'pow' and len(args) >= 2 and abs(args[1]) > _MAX_EXPONENT:
            raise ValueError(f'Exponent magnitude {args[1]!r} exceeds limit {_MAX_EXPONENT}')
        return float(fn(*args))
    raise ValueError(f'Disallowed AST node in math expression: {type(node).__name__}')


def safe_eval_math(
    expr: str,
    variables: Optional[Mapping[str, float]] = None,
) -> float:
    """Safely evaluate a scalar mathematical expression string to ``float``."""
    if not isinstance(expr, str):
        raise ValueError(f'Expected expression string, got {type(expr).__name__}')
    text = expr.strip()
    if not text or len(text) > _MAX_EXPR_LEN:
        raise ValueError('Math expression is empty or exceeds maximum length')
    try:
        tree = ast.parse(text, mode='eval')
    except SyntaxError as exc:
        raise ValueError(f'Invalid math expression {expr!r}: {exc}') from exc
    env = {str(k): float(v) for k, v in (variables or {}).items()}
    return _eval_node(tree, env)
