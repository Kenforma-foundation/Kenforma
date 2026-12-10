"""
kenforma.ui.sketch_dimension_resolve
=====================================
In-memory re-solve and the one source edit for Smart Dimension.

The sketch object is snapshotted and restored. Enter is the only path
that changes the file, and that edit is a string replace the session
records as one undo step.
"""

from __future__ import annotations

import ast
import copy
import difflib
import io
import math
import time
from dataclasses import dataclass
from typing import Optional

from kenforma.ui.dimension_drag import format_magnitude
from kenforma.ui.picking import Refusal
from kenforma.ui.sketch_constraint import (
    OverlayCircle, OverlayLine, OverlayPoint, _sitting_function,
    is_overlay_origin,
)
from kenforma.ui.sketch_dimension_infer import (
    DimensionIntent, kernel_degrees, _signed_degrees,
)
from kenforma.ui.sketch_dimension_value import (
    MSG_NUMBER, ParsedValue, units_to_import,
)
from kenforma.ui.sketch_dof import DOF_AUTO_DIAGNOSIS_MAX_ENTITIES, drawn_entity_count
from kenforma.ui.sketch_emit import (
    SourceEdit, _imported_names, _last_import_line, _parse, _part_name,
)

_DIM_KINDS = ('length', 'distance', 'angle', 'radius', 'arc_length')

def _candidate(sketch, intent: DimensionIntent, parsed: ParsedValue):
    if not intent.factory or intent.refusal:
        return None
    try:
        if intent.angle:
            from kenforma.units import degree
            shown = float(parsed.quantity.to('degree').magnitude)
            kernel = kernel_degrees(shown, intent)
            quantity = kernel * degree
        else:
            quantity = parsed.quantity
        if intent.factory == 'length':
            line = _live_line(sketch, intent.picks[0])
            return None if line is None else sketch.length(line) == quantity
        if intent.factory == 'radius':
            entity = _live_round(sketch, intent.picks[0])
            return None if entity is None else sketch.radius(entity) == quantity
        if intent.factory == 'arc_length':
            entity = _live_round(sketch, intent.picks[0])
            if entity is None:
                return None
            return sketch.arc_length(entity, reference=True) == quantity
        if intent.factory == 'distance':
            left = _live_point_arg(sketch, intent.picks[0], intent.args[0])
            right = _live_point_arg(sketch, intent.picks[1], intent.args[1])
            if left is None or right is None:
                return None
            return sketch.distance(left, right) == quantity
        if intent.factory == 'angle':
            line = _live_line(sketch, intent.picks[0])
            if line is None:
                return None
            if len(intent.args) == 1:
                return sketch.angle(line) == quantity
            other = _live_line(sketch, intent.picks[1])
            if other is None:
                return None
            return sketch.angle(line, other) == quantity
    except (AttributeError, KeyError, TypeError, ValueError):
        return None
    return None


def _candidate_edit(sketch, entry, parsed: ParsedValue, intent: DimensionIntent):
    """A replacement for the dimension being edited. ``old`` is the object."""
    dims = [
        expr for expr in sketch._constraints
        if getattr(expr, 'kind', '') in _DIM_KINDS
        and getattr(expr, 'value', None) is not None
    ]
    if entry.index < 0 or entry.index >= len(dims):
        return None, None
    old = dims[entry.index]
    quantity = _kernel_quantity(parsed, intent)
    if quantity is None:
        return None, None
    try:
        if old.kind == 'length':
            return sketch.length(old.lhs) == quantity, old
        if old.kind == 'radius':
            return sketch.radius(old.lhs) == quantity, old
        if old.kind == 'arc_length':
            return None, None
        if old.kind == 'distance':
            return sketch.distance(old.lhs, old.rhs) == quantity, old
        if old.kind == 'angle':
            if _is_line_entity(old.rhs):
                return sketch.angle(old.lhs, old.rhs) == quantity, old
            return sketch.angle(old.lhs) == quantity, old
    except (AttributeError, TypeError, ValueError):
        return None, None
    return None, None


def _kernel_quantity(parsed: ParsedValue, intent: DimensionIntent):
    if parsed.quantity is None:
        return None
    if not intent.angle:
        return parsed.quantity
    from kenforma.units import degree
    shown = float(parsed.quantity.to('degree').magnitude)
    return kernel_degrees(shown, intent) * degree


def _is_line_entity(entity) -> bool:
    from kenforma.sketch import SketchArc
    return hasattr(entity, 'start') and hasattr(entity, 'end') \
        and not isinstance(entity, (int, float, SketchArc))


def _request_met(intent, parsed, candidate, points, result) -> bool:
    """The solved positions actually have the value the box asked for.

    ``SolveResult.converged`` stays false when the residual is a micron
    past the kernel tolerance even though the point moved. A value the
    other constraints cannot meet leaves the span where it was.
    """
    if result is None or candidate is None:
        return False
    status = str(getattr(getattr(result, 'status', None), 'name', '')
                 or getattr(result, 'status', '')).upper()
    if 'OVER' in status or 'FAIL' in status or 'ERROR' in status:
        return False
    if intent.kind == 'radius' or getattr(candidate, 'kind', '') == 'radius':
        if getattr(result, 'converged', False):
            return True
        residual = getattr(result, 'residual', None)
        return residual is not None and residual < 1e-3
    if not points:
        return False
    if intent.kind in ('length', 'distance') or candidate.kind in (
            'length', 'distance'):
        target = _si_of(parsed.quantity, 'length')
        got = _measured_span(candidate, points)
        if target is None or got is None or target <= 0.0:
            return False
        return abs(got - target) <= max(5e-5, 1e-3 * target)
    if intent.angle or candidate.kind == 'angle':
        try:
            shown = float(parsed.quantity.to('degree').magnitude)
        except (AttributeError, TypeError, ValueError):
            return False
        target = kernel_degrees(shown, intent)
        got = _measured_angle(candidate, points)
        if got is None:
            return False
        return _near_angle(got, target)
    return bool(getattr(result, 'converged', False))


def _measured_span(candidate, points) -> Optional[float]:
    if candidate.kind == 'length' and _is_line_entity(candidate.lhs):
        return _span(points, candidate.lhs.start.name, candidate.lhs.end.name)
    if candidate.kind == 'distance':
        left = getattr(candidate.lhs, 'name', None)
        right = getattr(candidate.rhs, 'name', None)
        return _span(points, left, right)
    return None


def _span(points, left, right) -> Optional[float]:
    if not left or not right or left not in points or right not in points:
        return None
    ax, ay = points[left]
    bx, by = points[right]
    return math.hypot(bx - ax, by - ay)


def _measured_angle(candidate, points) -> Optional[float]:
    if not _is_line_entity(candidate.lhs):
        return None
    first = _vec(points, candidate.lhs.start.name, candidate.lhs.end.name)
    if first is None:
        return None
    if _is_line_entity(candidate.rhs):
        second = _vec(points, candidate.rhs.start.name, candidate.rhs.end.name)
        if second is None:
            return None
        return _signed_degrees(first, second)
    return _signed_degrees((1.0, 0.0), first)


def _vec(points, start, end):
    if start not in points or end not in points:
        return None
    ax, ay = points[start]
    bx, by = points[end]
    return (bx - ax, by - ay)


def _near_angle(got: float, want: float, tol: float = 0.75) -> bool:
    for shift in (0.0, 180.0, -180.0):
        delta = (got - (want + shift) + 180.0) % 360.0 - 180.0
        if abs(delta) <= tol:
            return True
    return False


def _live_line(sketch, entity):
    if not isinstance(entity, OverlayLine):
        return None
    return (getattr(sketch, '_lines', {}) or {}).get(entity.write_name)


def _live_round(sketch, entity):
    name = getattr(entity, 'write_name', '')
    for store in (getattr(sketch, '_circles', {}) or {},
                  getattr(sketch, '_arcs', {}) or {}):
        if name in store:
            return store[name]
    return None


def _live_point_arg(sketch, entity, arg: str):
    if arg.endswith('.center'):
        round_entity = _live_round(sketch, entity)
        return None if round_entity is None else round_entity.center
    if isinstance(entity, OverlayPoint):
        if is_overlay_origin(entity):
            return getattr(sketch, 'origin', None)
        if str(entity.write_name or '') in ('origin', 'sk.origin'):
            return None
        return (getattr(sketch, '_points', {}) or {}).get(entity.write_name)
    if isinstance(entity, OverlayCircle):
        found = _live_round(sketch, entity)
        return None if found is None else found.center
    return None


def _solve_in_memory(sketch, candidate, replace=None):
    """Solve a clone of the constraint list. The sketch is restored.

    Checked against ``Sketch.constrain`` and ``ConstraintSolver.solve``.
    ``constrain`` only appends to ``_constraints``. ``solve`` writes
    ``_system_status`` and returns positions; it does not write them
    back. The warm-start cache is the module-level ``_SKETCH_CACHE``,
    keyed by a per-sketch uuid (not ``id(sketch)``). Also checked,
    and not mutated by either call: point ``_x_si`` / ``_y_si``,
    circle and arc ``_radius_si``, arc ``start_angle`` / ``sweep_angle``,
    ellipse semi-axes and angle, curve ``_polyline_cache``,
    ``_entities``, the entity dicts, ``_counters``, and
    ``degrees_of_freedom`` (computed, not stored). Points and radii
    are restored anyway.
    """
    from kenforma.solver import ConstraintSolver

    snap = _entity_snap(sketch)
    before = list(sketch._constraints)
    status = getattr(sketch, '_system_status', None)
    had_status = hasattr(sketch, '_system_status')
    if replace is None:
        sketch.constrain(candidate)
    else:
        swapped = False
        for index, expr in enumerate(sketch._constraints):
            if expr is replace:
                sketch._constraints[index] = candidate
                swapped = True
                break
        if not swapped:
            sketch.constrain(candidate)
    started = time.perf_counter()
    result = None
    try:
        result = ConstraintSolver().solve(sketch)
    except (ArithmeticError, TypeError, ValueError, RuntimeError):
        result = None
    finally:
        sketch._constraints[:] = before
        _restore_entities(sketch, snap)
        if had_status:
            sketch._system_status = status
        elif hasattr(sketch, '_system_status'):
            try:
                del sketch._system_status
            except AttributeError:
                pass
    elapsed = (time.perf_counter() - started) * 1000.0
    return result, elapsed


def _entity_snap(sketch):
    if sketch is None:
        return None
    points = {
        name: (point._x_si, point._y_si)
        for name, point in (getattr(sketch, '_points', {}) or {}).items()
    }
    radii = {}
    for store_name in ('_circles', '_arcs'):
        for name, entity in (getattr(sketch, store_name, {}) or {}).items():
            radii[(store_name, name)] = entity._radius_si
    return points, radii


def _restore_entities(sketch, snap) -> None:
    if sketch is None or snap is None:
        return
    points, radii = snap
    live = dict((getattr(sketch, '_points', {}) or {}).items())
    for name, (x_si, y_si) in points.items():
        point = live.get(name)
        if point is not None:
            point._x_si = x_si
            point._y_si = y_si
    for (store_name, name), radius in radii.items():
        entity = (getattr(sketch, store_name, {}) or {}).get(name)
        if entity is not None:
            entity._radius_si = radius


def _geometry(sketch) -> dict:
    if sketch is None:
        return {'points': {}, 'radii': {}}
    points = {
        name: (point.x, point.y)
        for name, point in (getattr(sketch, '_points', {}) or {}).items()
    }
    radii = {}
    for store in (getattr(sketch, '_circles', {}) or {},
                  getattr(sketch, '_arcs', {}) or {}):
        for name, entity in store.items():
            radii[name] = entity.radius
    return {'points': dict(points), 'radii': dict(radii)}


def _copy_geo(geometry: dict) -> dict:
    return {
        'points': {key: tuple(value) for key, value in geometry.get('points', {}).items()},
        'radii': dict(geometry.get('radii') or {}),
    }


def _si_of(quantity, kind: str) -> Optional[float]:
    try:
        unit = 'm' if kind == 'length' else 'radian'
        return float(quantity.to(unit).magnitude)
    except (AttributeError, TypeError, ValueError):
        return None


@dataclass(frozen=True)
class _Entry:
    index: int
    kind: str
    value_src: str
    node: ast.AST
    stmt: ast.stmt
    factory: ast.Call


def dimension_entries(source: str, placed) -> list:
    """Dimensional ``sk.constrain`` calls in the sitting sketch, in order."""
    tree = _parse(source)
    if isinstance(tree, Refusal):
        return []
    part = _part_name(tree)
    if part is None:
        return []
    target = _sitting_function(tree, part, placed)
    if target is None:
        return []
    found = []
    for stmt in target.body:
        entry = _entry_from(stmt, source, len(found))
        if entry is not None:
            found.append(entry)
    return found


def _entry_from(stmt, source: str, index: int) -> Optional[_Entry]:
    if not isinstance(stmt, ast.Expr) or not isinstance(stmt.value, ast.Call):
        return None
    call = stmt.value
    func = call.func
    if not (isinstance(func, ast.Attribute) and func.attr == 'constrain'
            and isinstance(func.value, ast.Name) and func.value.id == 'sk'):
        return None
    if not call.args or not isinstance(call.args[0], ast.Compare):
        return None
    compare = call.args[0]
    factory = compare.left
    if not isinstance(factory, ast.Call) or not isinstance(factory.func, ast.Attribute):
        return None
    kind = factory.func.attr
    if kind not in _DIM_KINDS:
        return None
    if not compare.comparators:
        return None
    value = compare.comparators[0]
    text = ast.get_source_segment(source, value) or ''
    return _Entry(index=index, kind=kind, value_src=text.strip(),
                  node=value, stmt=stmt, factory=factory)


def live_dimensions(sketch) -> list:
    """Dimensional constraints on ``sketch``, in constraint order."""
    if sketch is None:
        return []
    found = []
    for expr in getattr(sketch, 'constraints', ()) or ():
        kind = getattr(expr, 'kind', '')
        if kind in _DIM_KINDS and getattr(expr, 'value', None) is not None:
            found.append(expr)
    return found


def _replace_value(source: str, placed, entry: _Entry, expr: str):
    span = _node_span(source, entry.node, expr)
    if span is None:
        return Refusal('That dimension\'s value is not in the file.',
                       'Re-run the sketch and edit it again.')
    edits = import_spans_for_expr(source, expr) + (span,)
    text = _apply_edits(source, edits)
    if text is None:
        return Refusal('That dimension\'s value moved.',
                       'Re-run the sketch and edit it again.')
    try:
        ast.parse(text)
    except SyntaxError:
        return Refusal('That value would leave the file unparseable.',
                       'Check the expression and try again.')
    return SourceEdit(text=text, call_line=entry.stmt.lineno,
                      summary='Edited the dimension.', edits=edits,
                      base=source)


def _rewrite_constant(source: str, name: str, expr: str):
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return Refusal(MSG_NUMBER)
    target = None
    for node in tree.body:
        if (isinstance(node, ast.Assign) and len(node.targets) == 1
                and isinstance(node.targets[0], ast.Name)
                and node.targets[0].id == name):
            target = node
    if target is None:
        return Refusal(
            f'{name} is not a module constant.',
            'Alt+Enter edits a name at the top of the file.')
    span = _node_span(source, target.value, expr)
    if span is None:
        return Refusal(f'{name} has no value this can replace.')
    edits = import_spans_for_expr(source, expr) + (span,)
    text = _apply_edits(source, edits)
    if text is None:
        return Refusal(f'{name} moved. Nothing was written.')
    try:
        ast.parse(text)
    except SyntaxError:
        return Refusal('That value would leave the file unparseable.')
    return SourceEdit(text=text, call_line=target.lineno,
                      summary=f'Changed {name} everywhere.', edits=edits,
                      base=source)


def _file_lines(source: str) -> list[str]:
    """Lines as the file stores them.

    ``str.splitlines`` also breaks on ``\\f`` and U+2028. The parser
    counts ``\\n``, ``\\r\\n``, and ``\\r`` only. An offset taken from
    ``splitlines`` then lands on the wrong text. The expected slice is
    taken from that same offset, so the edit is accepted and the rest
    of the file is no longer the user's.
    """
    return io.StringIO(source, newline='').readlines()


def _delete_entry(source: str, placed, index: int):
    entries = dimension_entries(source, placed)
    if index < 0 or index >= len(entries):
        return Refusal('That dimension is not in the file.')
    stmt = entries[index].stmt
    lines = _file_lines(source)
    start_line = stmt.lineno - 1
    end_line = (stmt.end_lineno or stmt.lineno) - 1
    if start_line < 0 or end_line >= len(lines):
        return Refusal('That dimension is not in the file.')
    start = sum(len(line) for line in lines[:start_line])
    end = sum(len(line) for line in lines[:end_line + 1])
    expected = source[start:end]
    edits = ((start, end, expected, ''),)
    text = _apply_edits(source, edits)
    if text is None:
        return Refusal('Removing that dimension would leave the file unparseable.')
    try:
        ast.parse(text)
    except SyntaxError:
        return Refusal('Removing that dimension would leave the file unparseable.')
    return SourceEdit(text=text, call_line=stmt.lineno,
                      summary='Removed the dimension.', edits=edits,
                      base=source)


def edits_between(before: str, after: str) -> tuple:
    """Spans that turn ``before`` into ``after``. Equal text is empty."""
    if before == after:
        return ()
    b_lines = before.splitlines(keepends=True)
    a_lines = after.splitlines(keepends=True)
    matcher = difflib.SequenceMatcher(a=b_lines, b=a_lines, autojunk=False)
    offsets = [0]
    for line in b_lines:
        offsets.append(offsets[-1] + len(line))
    spans = []
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == 'equal':
            continue
        start = offsets[i1]
        end = offsets[i2]
        expected = before[start:end]
        replacement = ''.join(a_lines[j1:j2])
        if expected == replacement:
            continue
        spans.append((start, end, expected, replacement))
    if not spans and before != after:
        spans.append((0, len(before), before, after))
    return tuple(spans)


def ensure_expr_units(source: str, expr: str) -> str:
    """Import any unit name ``expr`` writes that the file does not have."""
    spans = import_spans_for_expr(source, expr)
    if not spans:
        return source
    text = _apply_edits(source, spans)
    return source if text is None else text


def import_spans_for_expr(source: str, expr: str) -> tuple:
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return ()
    names = units_to_import(expr, _imported_names(tree))
    if not names:
        return ()
    return _import_spans(source, tree, names)


def _import_spans(source: str, tree, names) -> tuple:
    addition = ', '.join(names)
    for node in tree.body:
        if not (isinstance(node, ast.ImportFrom)
                and node.module == 'kenforma.units'
                and (node.level or 0) == 0):
            continue
        end = node.end_lineno or node.lineno
        if end != node.lineno:
            continue
        lines = _file_lines(source)
        line = lines[node.lineno - 1]
        newline = ''
        body = line
        if body.endswith('\n'):
            newline = '\n'
            body = body[:-1]
        if body.endswith('\r'):
            newline = '\r' + newline
            body = body[:-1]
        start = sum(len(item) for item in lines[:node.lineno - 1])
        end_at = start + len(body)
        replacement = body.rstrip() + ', ' + addition
        return ((start, end_at, body, replacement),)
    block = f'from kenforma.units import {addition}\n'
    after = _last_import_line(tree)
    lines = _file_lines(source)
    if after <= 0:
        return ((0, 0, '', block + ('\n' if source and not source.startswith('\n') else '')),)
    at = sum(len(item) for item in lines[:after])
    gap = '\n' if lines[after - 1].strip() else ''
    return ((at, at, '', gap + block),)


def _node_span(source: str, node, expr: str):
    """Replace ``node`` by UTF-8 ``col_offset`` / ``end_col_offset``."""
    if node is None or node.lineno is None or node.col_offset is None:
        return None
    end_line = node.end_lineno or node.lineno
    end_col = node.end_col_offset
    if end_col is None:
        return None
    try:
        start = _offset_at(source, node.lineno, node.col_offset)
        end = _offset_at(source, end_line, end_col)
    except (UnicodeDecodeError, IndexError, ValueError):
        return None
    if end < start or end > len(source):
        return None
    return (start, end, source[start:end], expr)


def _offset_at(source: str, lineno: int, byte_col: int) -> int:
    """Python index of a UTF-8 byte column on a 1-based line."""
    lines = _file_lines(source)
    if lineno < 1 or lineno > len(lines):
        raise IndexError(lineno)
    base = sum(len(line) for line in lines[:lineno - 1])
    raw = lines[lineno - 1].encode('utf-8')
    if byte_col < 0 or byte_col > len(raw):
        raise IndexError(byte_col)
    return base + len(raw[:byte_col].decode('utf-8'))


def _apply_edits(source: str, edits) -> Optional[str]:
    text = source
    ordered = sorted(edits, key=lambda item: item[0], reverse=True)
    for start, end, expected, replacement in ordered:
        if start < 0 or end < start or end > len(text):
            return None
        if text[start:end] != expected:
            return None
        text = text[:start] + replacement + text[end:]
    return text


def would_overdefine(sketch, candidate) -> Optional[bool]:
    """True: OVER. False: not OVER. None: not checked (over the cap, or failed).

    Rank check via :func:`kenforma.solver.diagnose_sketch` — no numeric
    solve, and never :func:`kenforma.solver.redundant_constraints`.
    The live sketch is not mutated: the probe is a shallow copy with
    its own ``_constraints`` list.
    """
    if sketch is None or candidate is None:
        return None
    if drawn_entity_count(sketch) > DOF_AUTO_DIAGNOSIS_MAX_ENTITIES:
        return None
    from kenforma.solver import diagnose_sketch
    from kenforma.solver.config import ConstraintSystemStatus

    try:
        probe = copy.copy(sketch)
        probe._constraints = list(getattr(sketch, '_constraints', ()) or ())
        probe.constrain(candidate)
        return diagnose_sketch(probe) is ConstraintSystemStatus.OVERCONSTRAINED
    except Exception:
        return None


def factory_keywords(*, reference: bool = False, label_at=None,
                     length_unit: str = 'mm') -> str:
    """``', reference=True, at=(4.0 * mm, 6.0 * mm)'`` or empty."""
    parts = []
    if reference:
        parts.append('reference=True')
    if label_at is not None:
        x_txt, y_txt = at_pair_text(label_at, length_unit)
        parts.append(f'at=({x_txt}, {y_txt})')
    if not parts:
        return ''
    return ', ' + ', '.join(parts)


def at_pair_text(label_at, length_unit: str) -> tuple[str, str]:
    """Two file-unit literals for ``at=(x, y)``."""
    return (
        _quantity_literal(label_at[0], length_unit),
        _quantity_literal(label_at[1], length_unit),
    )


def _quantity_literal(value, length_unit: str) -> str:
    if hasattr(value, 'to'):
        magnitude = float(value.to(length_unit).magnitude)
    else:
        magnitude = float(value)
    return f'{format_magnitude(magnitude)} * {length_unit}'


def _factory_spans_line(factory, call_line: int) -> bool:
    start = getattr(factory, 'lineno', None)
    if start is None:
        return False
    end = getattr(factory, 'end_lineno', None) or start
    return start <= call_line <= end


def _constrain_factory(node):
    """Compare.left of ``sk.constrain(sk.length(...) == ...)``, or None."""
    if not (isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr == 'constrain'):
        return None
    if not node.args or not isinstance(node.args[0], ast.Compare):
        return None
    factory = node.args[0].left
    if not (isinstance(factory, ast.Call)
            and isinstance(factory.func, ast.Attribute)
            and factory.func.attr in _DIM_KINDS):
        return None
    return factory


def dimension_factory(source: str, *, placed=None, call_line=None):
    """The dimensional factory for the committed call in the sitting sketch.

    Uses the ``sk.constrain(sk.length(...) == ...)`` form (the
    Compare.left call). A nested ``sk.length`` inside the arguments
    is not the target. Does not take the last hit of a file-wide
    ``ast.walk``.
    """
    if placed is not None:
        entries = dimension_entries(source, placed)
        if call_line is not None:
            for entry in entries:
                factory = entry.factory
                if factory.lineno == call_line or entry.stmt.lineno == call_line:
                    return factory
                if _factory_spans_line(factory, call_line):
                    return factory
            return None
        if entries:
            return entries[-1].factory
        return None
    if call_line is None:
        return None
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return None
    for node in ast.walk(tree):
        factory = _constrain_factory(node)
        if factory is None:
            continue
        if (factory.lineno == call_line
                or node.lineno == call_line
                or _factory_spans_line(factory, call_line)):
            return factory
    return None


def drop_reference_keyword(source: str, *, placed=None,
                           call_line=None) -> SourceEdit | Refusal:
    """One ``replace_spans`` edit that drops ``reference=True`` on that call."""
    try:
        ast.parse(source)
    except SyntaxError:
        return Refusal(
            'The file could not be parsed.',
            'Fix the syntax, then make the dimension driving.')
    factory = dimension_factory(source, placed=placed, call_line=call_line)
    keyword = None
    if factory is not None:
        for item in factory.keywords:
            if item.arg == 'reference':
                keyword = item
    if factory is None:
        return Refusal(
            'That dimension is not in the file.',
            'Re-run the sketch and try again.')
    if keyword is None:
        return Refusal('That dimension is already driving.')
    try:
        start = _offset_at(source, keyword.lineno, keyword.col_offset)
        end = _offset_at(
            source, keyword.end_lineno or keyword.lineno,
            keyword.end_col_offset)
    except (UnicodeDecodeError, IndexError, ValueError):
        return Refusal(
            'That dimension\'s keywords moved.',
            'Re-run the sketch and try again.')
    while start > 0 and source[start - 1] in ' \t':
        start -= 1
    if start > 0 and source[start - 1] == ',':
        start -= 1
    elif source[end:end + 2] == ', ':
        end += 2
    elif source[end:end + 1] == ',':
        end += 1
    expected = source[start:end]
    text = source[:start] + source[end:]
    try:
        ast.parse(text)
    except SyntaxError:
        return Refusal(
            'Making that dimension driving would leave the file unparseable.')
    edits = ((start, end, expected, ''),)
    return SourceEdit(
        text=text, call_line=factory.lineno,
        summary='Made the dimension driving.',
        edits=edits, base=source)


def set_at_keyword(source: str, label_at, length_unit: str, *,
                   placed=None, call_line=None) -> SourceEdit | Refusal:
    """Write or replace ``at=`` on the targeted factory. One span."""
    try:
        ast.parse(source)
    except SyntaxError:
        return Refusal(
            'The file could not be parsed.',
            'Fix the syntax, then place the label.')
    factory = dimension_factory(source, placed=placed, call_line=call_line)
    if factory is None:
        return Refusal('That dimension is not in the file.')
    pair = at_pair_text(label_at, length_unit)
    replacement = f'({pair[0]}, {pair[1]})'
    existing = None
    for item in factory.keywords:
        if item.arg == 'at':
            existing = item
            break
    try:
        if existing is not None:
            start = _offset_at(
                source, existing.value.lineno, existing.value.col_offset)
            end = _offset_at(
                source,
                existing.value.end_lineno or existing.value.lineno,
                existing.value.end_col_offset)
            expected = source[start:end]
            edits = ((start, end, expected, replacement),)
        else:
            close = _offset_at(
                source, factory.end_lineno or factory.lineno,
                factory.end_col_offset) - 1
            if close < 0 or source[close] != ')':
                return Refusal('That dimension is not in the file.')
            insertion = f', at={replacement}'
            edits = ((close, close, '', insertion),)
    except (UnicodeDecodeError, IndexError, ValueError):
        return Refusal('That dimension is not in the file.')
    text = _apply_edits(source, edits)
    if text is None:
        return Refusal('That dimension is not in the file.')
    try:
        ast.parse(text)
    except SyntaxError:
        return Refusal('That dimension is not in the file.')
    return SourceEdit(
        text=text, call_line=factory.lineno,
        summary='Placed the dimension label.',
        edits=edits, base=source)


def redundant_line_from_report(report) -> str:
    """Secondary chip line from an existing ``entity_dof`` report.

    Filters ``findings`` in memory. Does not call
    ``redundant_constraints``.
    """
    findings = [
        item for item in getattr(report, 'findings', ()) or ()
        if getattr(item, 'code', '') == 'redundant'
    ]
    if not findings:
        return ''
    if len(findings) == 1:
        label = getattr(findings[0], 'label', '') or 'constraint'
        return f'Redundant: {label}'
    return f'{len(findings)} redundant'


def label_offset_from_midpoint(drop_uv, box, length_unit: str = 'mm'):
    """Drop point minus measured midpoint, in the file unit.

    ``drop_uv`` is sketch u/v in metres. ``box.a`` / ``box.b`` are
    sketch millimetres.
    """
    from kenforma.units import cm, ft, inch, meter, mm, um

    mid_m = (
        ((float(box.a[0]) + float(box.b[0])) / 2.0) / 1000.0,
        ((float(box.a[1]) + float(box.b[1])) / 2.0) / 1000.0,
    )
    dx = float(drop_uv[0]) - mid_m[0]
    dy = float(drop_uv[1]) - mid_m[1]
    unit = {
        'mm': mm, 'cm': cm, 'm': meter, 'meter': meter,
        'inch': inch, 'in': inch, 'ft': ft, 'um': um,
    }.get(length_unit, mm)
    return (dx * meter).to(unit), (dy * meter).to(unit)


def call_line_for_box(source: str, placed, sketch, box) -> Optional[int]:
    """Source line of the factory that owns ``box``."""
    if box is None or sketch is None:
        return None
    constraints = list(getattr(sketch, 'constraints', ()) or ())
    index = getattr(box, 'index', None)
    if index is None or index < 0 or index >= len(constraints):
        return None
    target = constraints[index]
    live = live_dimensions(sketch)
    try:
        ordinal = live.index(target)
    except ValueError:
        return None
    entries = dimension_entries(source, placed)
    if ordinal < 0 or ordinal >= len(entries):
        return None
    return entries[ordinal].factory.lineno



