"""Apply the trim / extend / split fate table to source constraint calls.

The overlay's scratch sketch has no constraints, so the kernel fates
never see the file. This module is the source-text half of spec item 6:
name-keeping calls stay, dropped calls are removed, and split writes
the ``parallel``, ``equal``, and ``distance`` calls the table adds.
A kind the table does not cover refuses the whole edit.
"""

from __future__ import annotations

import ast

from kenforma.sketch._fates import UNREPORTED, known_kind
from kenforma.sketch._split import NAME_COLLISION
from kenforma.ui.picking import Refusal
from kenforma.ui.sketch_constraint import _sitting_function
from kenforma.ui.sketch_emit import _join, _parse, _part_name

_GEOMETRY = frozenset({
    'point', 'line', 'arc', 'circle', 'ellipse', 'curve', 'curve_points',
    'polyline', 'construction', 'origin', 'constrain',
})

_POINT_KINDS = frozenset({
    'coincident', 'fixed_point', 'above', 'left_of',
    'horizontally_symmetric', 'vertically_symmetric',
})

_LINE_DROPPED = frozenset({
    'length', 'path_length', 'equal', 'length_ratio', 'length_difference',
    'midpoint', 'taller', 'centered',
})

_SHORTEN_DROPPED = _LINE_DROPPED | frozenset({
    'equal_angle', 'equal_point_line_distance', 'arc_length',
})


def piece_name(prefix: str, used: set) -> 'str | Refusal':
    """The next reserved ``prefixN``, or ``name_collision`` if that name is taken."""
    from kenforma.ui.sketch_emit import _next_names

    name = _next_names(set(used), prefix, 1)[0]
    if name in used:
        return Refusal(NAME_COLLISION, error_code='name_collision')
    used.add(name)
    return name


def unknown_constraint(source: str, placed, curve) -> 'Refusal | None':
    """Refuse before a write when a naming call has no fate."""
    found = _naming(source, placed, curve)
    if isinstance(found, Refusal):
        return found
    _calls, _aliases, _func = found
    for call in _calls:
        if call.names_curve and not known_kind(call.kind):
            return Refusal(
                UNREPORTED,
                fix=call.kind,
                error_code='unreported_constraint',
            )
    return None


def rewrite_constraints(
    source: str,
    placed,
    curve,
    *,
    mode: str,
    piece_names: tuple,
    ends: tuple = (),
    tie: tuple = (),
    plan=None,
) -> 'str | Refusal':
    """Rewrite constraint calls that name ``curve``. Geometry is already written.

    ``plan`` is the kernel ``plan_split`` for the last successful run
    of this file. Added and dropped calls follow its fates. Split
    does not call this with ``None``: a missing plan is a refusal
    before any write.
    """
    found = _naming(source, placed, curve)
    if isinstance(found, Refusal):
        return found
    calls, aliases, func = found
    kind = _curve_kind(curve)
    length_rhs = ''
    edits = []
    seen = set()
    for call in calls:
        if not call.names_curve:
            continue
        if not known_kind(call.kind):
            return Refusal(
                UNREPORTED,
                fix=call.kind,
                error_code='unreported_constraint',
            )
        if id(call.stmt) in seen:
            continue
        seen.add(id(call.stmt))
        group = [item for item in calls if item.stmt is call.stmt]
        edit, rhs = _edit_statement(
            call.stmt, source, group, aliases, mode, kind, plan)
        if rhs and not length_rhs:
            length_rhs = rhs
        if edit is not None:
            edits.append(edit)
    lines = source.splitlines()
    for edit in sorted(edits, key=lambda item: item[0], reverse=True):
        start, end, text = edit
        if text is None:
            del lines[start - 1:end]
        else:
            indent = lines[start - 1][:len(lines[start - 1]) - len(lines[start - 1].lstrip())]
            lines[start - 1:end] = [indent + text]
    additions = _additions(
        mode, kind, piece_names, ends, length_rhs, tie, plan)
    if additions:
        _insert_before_return(lines, additions, func, edits)
    return _join(source, lines)


def _curve_kind(curve) -> str:
    if type(curve).__name__ == 'OverlayLine':
        return 'line'
    if getattr(curve, 'kind', '') == 'arc':
        return 'arc'
    return 'circle'


def _naming(source, placed, curve):
    tree = _parse(source)
    if isinstance(tree, Refusal):
        return tree
    part = _part_name(tree)
    if part is None:
        return [], set(), None
    func = _sitting_function(tree, part, placed)
    if func is None:
        return [], set(), None
    aliases = _aliases(func, curve)
    calls = []
    for stmt in func.body:
        if isinstance(stmt, ast.Return):
            continue
        segment_calls = _calls_in(stmt, source, aliases)
        calls.extend(segment_calls)
    return calls, aliases, func


class _Call:
    def __init__(self, kind, arg_names, node, stmt, names_curve, rhs):
        self.kind = kind
        self.arg_names = arg_names
        self.node = node
        self.stmt = stmt
        self.names_curve = names_curve
        self.rhs = rhs


def _calls_in(stmt, source, aliases):
    found = []
    for node in ast.walk(stmt):
        if not _is_sk_call(node):
            continue
        kind = node.func.attr
        if kind in _GEOMETRY:
            continue
        arg_names = _arg_names(node)
        names_curve = any(name in aliases for name in arg_names)
        found.append(_Call(
            kind, arg_names, node, stmt, names_curve,
            _rhs(stmt, node, source) if names_curve else ''))
    return found


def _aliases(func, curve) -> set:
    names = set()
    for attr in ('name', 'construction_name'):
        value = getattr(curve, attr, '') or ''
        if value:
            names.add(value)
    write = getattr(curve, 'write_name', '') or ''
    if write:
        names.add(write)
    extra = set()
    for stmt in func.body:
        target = ''
        value = None
        if isinstance(stmt, ast.Assign) and len(stmt.targets) == 1:
            if isinstance(stmt.targets[0], ast.Name):
                target = stmt.targets[0].id
            value = stmt.value
        elif isinstance(stmt, ast.AnnAssign):
            value = stmt.value
        elif isinstance(stmt, ast.Expr):
            value = stmt.value
        if not _is_sk_call(value) or value.func.attr != 'construction':
            continue
        if not value.args or not isinstance(value.args[0], ast.Name):
            continue
        if value.args[0].id in names and target:
            extra.add(target)
    return names | extra


def _is_sk_call(node) -> bool:
    return (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and isinstance(node.func.value, ast.Name)
        and node.func.value.id == 'sk'
    )


def _arg_names(call) -> tuple:
    names = []
    for arg in list(call.args) + [kw.value for kw in call.keywords]:
        if isinstance(arg, ast.Name):
            names.append(arg.id)
    return tuple(names)


def _rhs(stmt, call, source) -> str:
    compares = []
    if isinstance(stmt, ast.Expr) and isinstance(stmt.value, ast.Compare):
        compares.append(stmt.value)
    elif isinstance(stmt, ast.Expr) and isinstance(stmt.value, ast.Call):
        compares.extend(
            arg for arg in stmt.value.args if isinstance(arg, ast.Compare))
    for compare in compares:
        if not _contains(compare.left, call) or not compare.comparators:
            continue
        return ast.get_source_segment(source, compare.comparators[0]) or ''
    return ''


def _contains(node, target) -> bool:
    if node is target:
        return True
    for child in ast.walk(node):
        if child is target:
            return True
    return False


def _action(kind: str, mode: str, curve_kind: str, plan=None,
            names_curve: bool = False) -> str:
    """``dropped`` removes the call. Anything else leaves its text."""
    if plan is not None:
        decided = _plan_action(plan, kind, names_curve)
        if decided is not None:
            return decided
    if mode == 'gap':
        if kind in _POINT_KINDS or kind == 'on_curve':
            return 'kept'
        if kind == 'distance':
            return 'distance'
        return 'dropped'
    if mode == 'split' and curve_kind == 'line':
        if kind in _POINT_KINDS or kind == 'on_curve':
            return 'kept'
        if kind == 'distance':
            return 'distance'
        if kind in _LINE_DROPPED:
            return 'dropped'
        return 'reanchored'
    if mode == 'split':
        if kind in _POINT_KINDS or kind == 'on_curve':
            return 'kept'
        if kind == 'distance':
            return 'dropped'
        if kind in {
                'length', 'path_length', 'arc_length',
                'length_ratio', 'length_difference'}:
            return 'dropped'
        return 'reanchored'
    if mode == 'shorten':
        if kind in _POINT_KINDS or kind == 'on_curve':
            return 'kept'
        if kind == 'distance':
            return 'distance'
        if kind in _SHORTEN_DROPPED:
            return 'dropped'
        return 'reanchored'
    if kind in _POINT_KINDS or kind == 'on_curve':
        return 'kept'
    if kind == 'distance':
        return 'distance'
    if kind in {
            'length', 'path_length', 'arc_length',
            'length_ratio', 'length_difference'}:
        return 'dropped'
    if curve_kind == 'line' and kind in {
            'equal', 'midpoint', 'taller', 'centered'}:
        return 'dropped'
    return 'reanchored'


def _plan_action(plan, kind: str, names_curve: bool):
    """The fate for this call, or None when the plan does not say."""
    from kenforma.sketch._fates import mentions

    hits = []
    for fate in plan.fates:
        if fate.source is None or fate.kind != kind or fate.action == 'added':
            continue
        on_target = mentions(fate.source, plan.removed)
        if names_curve == on_target:
            hits.append(fate)
    if not hits:
        return None
    return hits[0].action


def _edit_statement(stmt, source, group, aliases, mode, curve_kind, plan=None):
    """``(edit or None, length rhs)``. ``edit`` is ``(start, end, text|None)``."""
    length_rhs = ''
    dropped_nodes = set()
    for call in group:
        if not call.names_curve:
            continue
        action = _action(
            call.kind, mode, curve_kind, plan, call.names_curve)
        if action == 'distance':
            action = 'dropped' if any(
                name in aliases for name in call.arg_names) else 'kept'
        if action == 'dropped':
            dropped_nodes.add(call.node)
            if call.kind == 'length' and call.rhs:
                length_rhs = call.rhs
    if not dropped_nodes:
        return None, length_rhs
    if (_is_sk_call(getattr(stmt, 'value', None))
            and stmt.value.func.attr == 'constrain'):
        kept = []
        for arg in stmt.value.args:
            if any(_contains(arg, node) for node in dropped_nodes):
                continue
            kept.append(ast.get_source_segment(source, arg) or '')
        if not kept:
            return (stmt.lineno, stmt.end_lineno or stmt.lineno, None), length_rhs
        text = f'sk.constrain({", ".join(part for part in kept if part)})'
        return (stmt.lineno, stmt.end_lineno or stmt.lineno, text), length_rhs
    return (stmt.lineno, stmt.end_lineno or stmt.lineno, None), length_rhs


def _additions(mode, curve_kind, piece_names, ends, length_rhs, tie,
               plan=None) -> list:
    names = tuple(name for name in piece_names if name)
    added = []
    if mode == 'split' and curve_kind == 'line' and len(names) >= 2:
        added.append(f'sk.constrain(sk.parallel({names[0]}, {names[1]}))')
        if length_rhs and len(ends) >= 2 and ends[0] and ends[1]:
            added.append(
                f'sk.constrain(sk.distance({ends[0]}, {ends[1]}) == {length_rhs})')
    elif mode == 'split' and curve_kind in {'arc', 'circle'} and len(names) >= 2:
        added.append(f'sk.constrain(sk.equal({names[0]}, {names[1]}))')
    if mode == 'extend' and len(tie) >= 2 and tie[0] and tie[1]:
        added.append(f'sk.constrain(sk.on_curve({tie[0]}, {tie[1]}))')
    if plan is None:
        return added
    allowed = {fate.kind for fate in plan.fates if fate.action == 'added'}
    return [call for call in added if _added_kind(call) in allowed]


def _added_kind(call: str) -> str:
    for kind in ('parallel', 'distance', 'equal', 'on_curve'):
        if f'sk.{kind}(' in call:
            return kind
    return ''


def _insert_before_return(lines: list, additions: list, func=None,
                          edits=()) -> None:
    """Insert ``additions`` in the sitting function, before its return.

    ``edits`` are the ``(start, end, text)`` rewrites already applied
    to ``lines``, in the original file's line numbers. The return's
    line moves by the net lines those rewrites added or removed
    before it. A file with no sitting function is not given the
    first ``return sk`` in some other function.
    """
    slot, indent = _addition_slot(lines, func, edits)
    lines[slot:slot] = [indent + call for call in additions]


def _addition_slot(lines, func, edits) -> tuple:
    indent = '    '
    if func is None:
        return len(lines), indent
    returns = [stmt for stmt in func.body if isinstance(stmt, ast.Return)]
    if returns:
        anchor = returns[-1].lineno
    elif func.body:
        last = func.body[-1]
        anchor = (last.end_lineno or last.lineno) + 1
    else:
        return len(lines), indent
    shift = 0
    for start, end, text in edits:
        if end < anchor:
            old = end - start + 1
            new = 0 if text is None else 1
            shift += new - old
    slot = anchor - 1 + shift
    if slot < 0:
        slot = 0
    if slot > len(lines):
        slot = len(lines)
    sample = None
    if slot < len(lines) and lines[slot].strip():
        sample = lines[slot]
    elif slot > 0 and lines[slot - 1].strip():
        sample = lines[slot - 1]
    if sample is not None:
        indent = sample[:len(sample) - len(sample.lstrip())] or indent
    return slot, indent
