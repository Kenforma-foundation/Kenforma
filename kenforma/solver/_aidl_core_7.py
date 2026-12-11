"""Extracted helper module `_aidl_core_7` (Wave 6A monolith burn-down)."""

from __future__ import annotations

import ast
from typing import Optional

from kenforma.solver import aidl as _aidl


def _emit_hole_diameter(sketch, dia_si, units) -> Optional[str]:
    """``Diameter`` from the matching hole stamp (AIDL unary; value is 2r).

    Bore / tapped use ``hole_diameter_si`` (clearance, or the
    tap-drill). Counterbore / countersink use
    ``hole_counterbore_dia_si`` / ``hole_countersink_dia_si``.
    A pocket circle does not take the bore Diameter. Thread
    major / minor and spotface are not invented.
    """
    if dia_si is None:
        return None
    circle = next(
        (e for e in sketch.entities if isinstance(e, _aidl.SketchCircle)),
        None,
    )
    if circle is None or not getattr(circle, 'name', None):
        return None
    span = _aidl._format_si_length(float(dia_si), units)
    return f'AddConstraint(Diameter({_aidl._ref(circle)}, {span}))'


def parse_aidl(text: str) -> dict:
    """Parse an ``emit_aidl`` program into a Structure-tree shape.

    ``ast`` only. No ``exec``, no solve, no live LLM. The shape is
    ``{kind, name, entities, constraints, children}`` so tests can
    pin emit → parse without string-equality on the whole program.
    """
    tree = ast.parse(text)
    root = _aidl._empty_node('Solid', '')
    _aidl._fill_block(root, list(tree.body))
    return root


def _empty_node(kind: str, name: str, ident: str = '') -> dict:
    return {
        'kind': kind,
        'name': name,
        'ident': ident or name,
        'entities': [],
        'constraints': [],
        'children': [],
    }


def _fill_block(node: dict, stmts: list) -> None:
    for stmt in stmts:
        if isinstance(stmt, ast.Expr):
            _aidl._absorb_expr(node, stmt.value)
        elif isinstance(stmt, ast.Assign):
            _aidl._absorb_assign(node, stmt)
        elif isinstance(stmt, ast.With):
            _aidl._absorb_with(node, stmt)
        else:
            raise ValueError(
                f'unexpected AIDL statement: {type(stmt).__name__}'
            )


def _absorb_expr(node: dict, value) -> None:
    if not isinstance(value, ast.Call) or not isinstance(value.func, ast.Name):
        raise ValueError('unexpected AIDL expression')
    ctor = value.func.id
    if ctor in {'Solid', 'Assembly', 'Drawing'}:
        node['kind'] = ctor
        node['name'] = _aidl._const_str(value.args[0]) if value.args else ''
        return
    if ctor == 'AddConstraint':
        node['constraints'].append(_aidl._constraint_shape(value))
        return
    if ctor in {'Point', 'Line', 'Circle', 'Arc'}:
        node['entities'].append(_aidl._entity_shape(ctor, value, name=''))
        return
    raise ValueError(f'unexpected AIDL call: {ctor}')


def _absorb_assign(node: dict, stmt: ast.Assign) -> None:
    if len(stmt.targets) != 1 or not isinstance(stmt.targets[0], ast.Name):
        raise ValueError('unexpected AIDL assignment target')
    name = stmt.targets[0].id
    value = stmt.value
    if not isinstance(value, ast.Call) or not isinstance(value.func, ast.Name):
        raise ValueError('unexpected AIDL assignment value')
    ctor = value.func.id
    if ctor in _aidl._NESTABLE:
        child_name = _aidl._const_str(value.args[0]) if value.args else name
        node['children'].append(_aidl._empty_node(ctor, child_name, ident=name))
        return
    if ctor in {'Point', 'Line', 'Circle', 'Arc'}:
        node['entities'].append(_aidl._entity_shape(ctor, value, name=name))
        return
    raise ValueError(f'unexpected AIDL assignment: {ctor}')


def _absorb_with(node: dict, stmt: ast.With) -> None:
    if len(stmt.items) != 1:
        raise ValueError('AIDL with must have one item')
    ctx = stmt.items[0].context_expr
    if not isinstance(ctx, ast.Name):
        raise ValueError('AIDL with target must be a name')
    child = next(
        (c for c in node['children']
         if c['name'] == ctx.id or c.get('ident') == ctx.id),
        None,
    )
    if child is None:
        raise ValueError(f'AIDL with {ctx.id} has no nested Structure')
    _aidl._fill_block(child, list(stmt.body))


def _entity_shape(kind: str, call: ast.Call, name: str) -> dict:
    fixed = False
    for kw in call.keywords:
        if kw.arg == 'fixed':
            fixed = bool(ast.literal_eval(kw.value))
    return {
        'kind': kind,
        'name': name,
        'fixed': fixed,
        'args': [ast.unparse(arg) for arg in call.args],
    }


def _constraint_shape(call: ast.Call) -> dict:
    if not call.args:
        raise ValueError('AddConstraint needs a constructor')
    inner = call.args[0]
    if not isinstance(inner, ast.Call) or not isinstance(inner.func, ast.Name):
        raise ValueError('AddConstraint argument must be a call')
    return {
        'ctor': inner.func.id,
        'args': [ast.unparse(arg) for arg in inner.args],
    }


def _const_str(node) -> str:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    raise ValueError('expected a string literal')


def _abutting_plus_placement_spec(ctor: str):
    """Placement faces for a closed Abutting+ constructor, or None.

    Membership is ``ctor in ABUTTING_PLUS_FAMILY``. Path A S1
    (``TestAidlAbuttingFamilyClosed``): the frozen set gates
    family consume. A leftover-slot / invented name is not in
    the set and returns None. Non-family placement (``LeftOf``,
    ``Above``, ``InFront``, …) also returns None and stays on
    ``_NON_FAMILY_PLACEMENT``.
    """
    if ctor not in _aidl.ABUTTING_PLUS_FAMILY:
        return None
    return _aidl._PLACEMENT_CONSUME[ctor]


def _placement_consume_spec(ctor: str):
    """Assembly placement spec, or None.

    Family names consume only through ``ABUTTING_PLUS_FAMILY``.
    Other placements consume only through ``_NON_FAMILY_PLACEMENT``.
    """
    spec = _aidl._abutting_plus_placement_spec(ctor)
    if spec is not None:
        return spec
    if ctor in _aidl._NON_FAMILY_PLACEMENT:
        return _aidl._PLACEMENT_CONSUME[ctor]
    return None


def _unknown_constructor_skip(ctor: str) -> str:
    """Unknown constructor skip — one stable Abutting+ family close."""
    return (
        f'solve_aidl skips unknown constructor {ctor} '
        f'(not a first-class leftover after CenteredWith; '
        f'{_aidl.ABUTTING_PLUS_FAMILY_CLOSED}; do not invent)'
    )
