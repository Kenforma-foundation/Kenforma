"""Static AST dimensional-consistency auditor for ``.kenforma`` source files.

Catches bare numeric literals (``0``, ``12.5``, ``-4.0``) passed to dimensional
Part and Sketch arguments BEFORE execution, while permitting explicit Pint
Quantity expressions (``12.5 * mm``, ``Q_(5, 'inch')``) and dimensionless
keyword arguments (``count=4``, ``sides=6``, ``color_hue=210.0``).
"""

from __future__ import annotations

import ast
from dataclasses import dataclass
from typing import Mapping

# Dimensional keyword arguments on Part / Sketch APIs
DIMENSIONAL_KWARGS: frozenset[str] = frozenset(
    {
        "depth",
        "radius",
        "distance",
        "thickness",
        "offset",
        "diameter",
        "width",
        "height",
        "length",
        "angle",
        "pitch",
        "draft_angle",
        "blend_radius",
        "spacing",
        "tx",
        "ty",
        "tz",
        "rx",
        "ry",
        "rz",
    }
)

# Positional argument indices that require dimensional Quantities on Sketch/Part methods
DIMENSIONAL_POS_ARGS: Mapping[str, tuple[int, ...]] = {
    "point": (0, 1),
    "circle": (1,),
    "rect": (0, 1, 2, 3),
    "offset_plane": (1,),
}

KNOWN_UNIT_NAMES: frozenset[str] = frozenset(
    {
        "mm",
        "cm",
        "meter",
        "m",
        "inch",
        "ft",
        "yard",
        "degree",
        "deg",
        "radian",
        "rad",
        "um",
        "mil",
    }
)


@dataclass(frozen=True)
class DimensionalFinding:
    """One static AST violation where a bare numeric literal was passed to a dim arg."""

    line: int
    col: int
    call_name: str
    arg_name: str
    literal_value: float | int
    message: str


@dataclass(frozen=True)
class DimensionalAuditReport:
    """Result of statically auditing a ``.kenforma`` source string."""

    is_clean: bool
    n_calls_checked: int
    findings: tuple[DimensionalFinding, ...]
    syntax_error: str | None = None


def _extract_bare_number(node: ast.AST) -> int | float | None:
    """Return numeric value if AST node is a bare int/float literal (or unary +/-)."""
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)) and not isinstance(node.value, bool):
        return node.value
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.USub, ast.UAdd)):
        inner = _extract_bare_number(node.operand)
        if inner is not None:
            return -inner if isinstance(node.op, ast.USub) else inner
    return None


def _expr_has_unit_factor(node: ast.AST) -> bool:
    """Heuristic: check if expression multiplies by a known unit or calls Q_(...)."""
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "Q_":
        return True
    if isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Mult, ast.Div)):
        for sub in ast.walk(node):
            if isinstance(sub, ast.Name) and sub.id in KNOWN_UNIT_NAMES:
                return True
    return False


def _collect_unit_variables(tree: ast.AST) -> set[str]:
    """Collect module/function-level variable names initialized to unit expressions."""
    unit_vars: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign) and _expr_has_unit_factor(node.value):
            for target in node.targets:
                if isinstance(target, ast.Name):
                    unit_vars.add(target.id)
    return unit_vars


def audit_kenforma_source_units(source: str) -> DimensionalAuditReport:
    """Statically audit a ``.kenforma`` source string for bare numeric dimensions."""
    try:
        tree = ast.parse(source)
    except SyntaxError as exc:
        return DimensionalAuditReport(
            is_clean=False,
            n_calls_checked=0,
            findings=(),
            syntax_error=f"SyntaxError at line {exc.lineno}: {exc.msg}",
        )

    findings: list[DimensionalFinding] = []
    n_calls = 0
    _collect_unit_variables(tree)

    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        if not isinstance(node.func, ast.Attribute):
            continue
        method_name = node.func.attr
        n_calls += 1

        # 1. Check dimensional keyword arguments
        for kw in node.keywords:
            if kw.arg is None or kw.arg not in DIMENSIONAL_KWARGS:
                continue
            bare = _extract_bare_number(kw.value)
            if bare is not None:
                findings.append(
                    DimensionalFinding(
                        line=kw.value.lineno,
                        col=kw.value.col_offset,
                        call_name=method_name,
                        arg_name=kw.arg,
                        literal_value=bare,
                        message=(
                            f"{method_name}({kw.arg}={bare!r}) passes bare {type(bare).__name__}; "
                            f"multiply by a unit (e.g. {bare} * mm)."
                        ),
                    )
                )

        # 2. Check dimensional positional arguments
        pos_indices = DIMENSIONAL_POS_ARGS.get(method_name, ())
        for idx in pos_indices:
            if idx < len(node.args):
                arg_node = node.args[idx]
                bare = _extract_bare_number(arg_node)
                if bare is not None:
                    findings.append(
                        DimensionalFinding(
                            line=arg_node.lineno,
                            col=arg_node.col_offset,
                            call_name=method_name,
                            arg_name=f"arg[{idx}]",
                            literal_value=bare,
                            message=(
                                f"{method_name} positional arg[{idx}]={bare!r} is a bare "
                                f"{type(bare).__name__}; multiply by a unit (e.g. {bare} * mm)."
                            ),
                        )
                    )

        # 3. Check sk.polyline([(0, 0), ...]) bare tuple coordinates without trailing * unit
        if method_name == "polyline" and node.args:
            first_arg = node.args[0]
            if isinstance(first_arg, ast.List):
                for elt in first_arg.elts:
                    if isinstance(elt, (ast.Tuple, ast.List)) and len(elt.elts) >= 2:
                        for c_idx, coord in enumerate(elt.elts[:2]):
                            bare = _extract_bare_number(coord)
                            if bare is not None:
                                findings.append(
                                    DimensionalFinding(
                                        line=coord.lineno,
                                        col=coord.col_offset,
                                        call_name="polyline",
                                        arg_name=f"point[{c_idx}]",
                                        literal_value=bare,
                                        message=(
                                            f"polyline coordinate {bare!r} is bare {type(bare).__name__}; "
                                            f"use ({bare} * mm) or multiply the list by a unit."
                                        ),
                                    )
                                )
                                break

    findings.sort(key=lambda f: (f.line, f.col, f.arg_name))
    return DimensionalAuditReport(
        is_clean=(len(findings) == 0),
        n_calls_checked=n_calls,
        findings=tuple(findings),
    )


__all__ = [
    "DIMENSIONAL_KWARGS",
    "DIMENSIONAL_POS_ARGS",
    "DimensionalAuditReport",
    "DimensionalFinding",
    "audit_kenforma_source_units",
]
