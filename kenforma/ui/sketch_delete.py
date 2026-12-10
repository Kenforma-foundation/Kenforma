"""
kenforma.ui.sketch_delete
=========================
Remove one sketch entity from the file as one undo step.

No Qt. The window applies the returned spans with
``KenformaEditor.replace_spans`` — one batch, one undo — and does not
call ``setText``. The defining statement goes, and so does every
statement in the sitting sketch that names it: constraints and
dimensions, and, for a point, the lines, arcs, and circles built on
it, then the statements that name those. A name used in a way this
edit cannot attribute refuses the whole delete.
"""

from __future__ import annotations

import ast

from kenforma.ui.picking import Refusal
from kenforma.ui.sketch_constraint import (
    _bound_call, _kw_name, _sitting_function, _sk_call,
)
from kenforma.ui.sketch_draw import can_author
from kenforma.ui.sketch_emit import SourceEdit, _parse, _part_name


_UNITS = frozenset({
    'mm', 'm', 'cm', 'inch', 'in', 'degree', 'deg', 'radian', 'rad',
})
_GEOMETRY = frozenset({'line', 'arc', 'circle', 'point'})


def delete_entities(source: str, placed, entities) -> 'SourceEdit | Refusal':
    """Spans that remove every entity, as one undo step.

    Each span is measured against ``source``. Overlapping lines are
    kept once. A refusal from one entity stops the whole delete.
    One entity keeps that entity's own summary, including a cascade.
    The sketch origin is skipped; a selection of only the origin
    refuses rather than rewriting the file. A mixed selection
    deletes the other entities and the summary says it skipped
    the origin.
    """
    from kenforma.ui.sketch_constraint import is_overlay_origin

    raw = [entity for entity in entities if entity is not None]
    items = [entity for entity in raw if not is_overlay_origin(entity)]
    if not items:
        if any(is_overlay_origin(entity) for entity in raw):
            return Refusal(
                'The sketch origin cannot be deleted.',
                'Select a sketched point, line, arc, or circle.')
        return Refusal(
            'Click a sketch entity first.',
            'Right-click the line, arc, circle, point, or dimension.')
    edits = []
    seen = set()
    labels = []
    summaries = []
    for entity in items:
        one = delete_entity(source, placed, entity)
        if isinstance(one, Refusal):
            return one
        labels.append(_label(entity))
        summaries.append(one.summary)
        for start, end, expected, replacement in one.edits:
            if start in seen:
                continue
            seen.add(start)
            edits.append((start, end, expected, replacement))
    if not edits:
        return Refusal(
            'That sketch entity is not in the file.',
            'Run again (F5), then delete it.')
    text = source
    for start, end, _expected, replacement in sorted(
            edits, key=lambda item: item[0], reverse=True):
        text = text[:start] + replacement + text[end:]
    if len(labels) == 1:
        summary = summaries[0]
    else:
        summary = f'Deleted {len(labels)} sketch entities.'
    if any(is_overlay_origin(entity) for entity in raw):
        from kenforma.ui.sketch_constraint import SKIPPED_ORIGIN
        summary = f'{summary} {SKIPPED_ORIGIN}'
    return SourceEdit(
        text=text,
        call_line=1,
        summary=summary,
        edits=tuple(edits),
        base=source,
    )


def delete_entity(source: str, placed, entity) -> 'SourceEdit | Refusal':
    """Spans that remove ``entity`` and what names it, or why not."""
    from kenforma.ui.sketch_constraint import is_overlay_origin

    if is_overlay_origin(entity):
        return Refusal(
            'The sketch origin cannot be deleted.',
            'Select a sketched point, line, arc, or circle.')
    if not can_author(placed):
        name = getattr(placed, 'identifier', 'that face') if placed else 'nothing'
        return Refusal(
            f'{name} is not a planar face or reference plane a sketch '
            f'can sit on.',
            'Sit the sketch on XY, XZ, YZ, an offset of those, or a '
            'named planar face, then delete the entity.')

    tree = _parse(source)
    if isinstance(tree, Refusal):
        return tree
    part = _part_name(tree)
    if part is None:
        return Refusal(
            'This file has no Part to delete a sketch entity from.',
            'Open the part file — the one with part = Part(...) — '
            'and delete the entity there.')
    target = _sitting_function(tree, part, placed)
    if target is None:
        return Refusal(
            'This plane has no sketch to delete from.',
            'Draw on the overlay first.')

    stmts = _statements_for(target, entity, source)
    if not stmts:
        return Refusal(
            'That sketch entity is not in the file.',
            'Run again (F5), then delete it.')

    doomed = set()
    for stmt in stmts:
        doomed |= _defines(stmt)
    doomed |= _names(entity)
    chosen, geometry, constraints, unsafe = _cascade(target, stmts, doomed)
    if unsafe:
        label = _label(entity)
        count = _cascade_count(target, doomed, {id(s) for s in stmts})
        reason = (
            f'{label} is used in a way this edit can\'t follow. '
            f'Nothing was deleted.')
        if count:
            reason = (
                f'{label} is used in a way this edit can\'t follow. '
                f'{count} would go with it. Nothing was deleted.')
        return Refusal(
            reason,
            'Change that use by hand, then delete it again.')

    edits = []
    seen = set()
    for stmt in chosen:
        span = _stmt_span(source, stmt)
        if span is None:
            label = _label(entity)
            return Refusal(
                f'{label} shares a line this edit can\'t split. '
                f'Nothing was deleted.',
                'Put each statement on its own line, then delete it.')
        if span[0] in seen:
            continue
        seen.add(span[0])
        start, end = span
        edits.append((start, end, source[start:end], ''))
    if not edits:
        return Refusal(
            'That sketch entity is not in the file.',
            'Run again (F5), then delete it.')

    text = source
    for start, end, _expected, replacement in sorted(
            edits, key=lambda item: item[0], reverse=True):
        text = text[:start] + replacement + text[end:]
    from kenforma.ui.sketch_mirror import (
        is_mirror_stmt, mirror_copy_count, mirror_removed_summary,
    )
    if stmts and all(is_mirror_stmt(stmt) for stmt in stmts):
        summary = mirror_removed_summary(
            mirror_copy_count(source, target, entity))
    else:
        summary = _summary(_label(entity), geometry, constraints)
    return SourceEdit(
        text=text,
        call_line=int(getattr(chosen[0], 'lineno', 1) or 1),
        summary=summary,
        edits=tuple(edits),
        base=source,
    )


def _cascade(func, roots, doomed: set):
    """Statements to drop, geometry phrases, constraint count, unsafe name.

    ``roots`` are already selected. A later statement that names a
    doomed entity joins them. Geometry built on a point adds its own
    name, so constraints on that line go in the same batch.
    """
    chosen = list(roots)
    seen = {id(stmt) for stmt in roots}
    geometry = []
    constraints = 0
    pending = set(doomed)
    changed = True
    while changed:
        changed = False
        for stmt in func.body:
            if isinstance(stmt, ast.Return) or id(stmt) in seen:
                continue
            attributed, opaque = _name_uses(stmt)
            if opaque & pending:
                return chosen, geometry, constraints, next(iter(opaque & pending))
            defines = _defines(stmt)
            role = _role(stmt)
            if role == 'unsafe' and (attributed & pending or defines & pending):
                name = next(iter((attributed | defines) & pending))
                return chosen, geometry, constraints, name
            if defines & pending:
                seen.add(id(stmt))
                chosen.append(stmt)
                changed = True
                continue
            hit = attributed & pending
            if not hit:
                continue
            seen.add(id(stmt))
            chosen.append(stmt)
            changed = True
            if role == 'geometry':
                geometry.append(_geometry_phrase(stmt))
                pending |= defines
            elif role == 'constraint':
                constraints += 1
            elif role == 'construction':
                pending |= defines
    return chosen, geometry, constraints, ''


def _summary(root: str, geometry: list, constraints: int) -> str:
    """``Deleted L1.`` or ``Deleted L1 and 2 constraints on it.``"""
    heads = [root, *geometry]
    pronoun = 'them' if len(heads) >= 2 else 'it'
    if constraints == 0:
        if len(heads) == 1:
            return f'Deleted {heads[0]}.'
        if len(heads) == 2:
            return f'Deleted {heads[0]} and {heads[1]}.'
        return 'Deleted ' + ', '.join(heads[:-1]) + ', and ' + heads[-1] + '.'
    word = '1 constraint' if constraints == 1 else f'{constraints} constraints'
    if len(heads) == 1:
        return f'Deleted {heads[0]} and {word} on {pronoun}.'
    if len(heads) == 2:
        return f'Deleted {heads[0]} and {heads[1]}, and {word} on {pronoun}.'
    body = ', '.join(heads[:-1]) + ', and ' + heads[-1]
    return f'Deleted {body}, and {word} on {pronoun}.'


def _cascade_count(func, doomed: set, skip: set) -> int:
    """Statements that name ``doomed``, not counting the defining ones."""
    count = 0
    for stmt in func.body:
        if isinstance(stmt, ast.Return) or id(stmt) in skip:
            continue
        attributed, _opaque = _name_uses(stmt)
        if attributed & doomed:
            count += 1
    return count


def _role(stmt) -> str:
    _bound, call = _bound_call(stmt)
    method = _sk_method(call)
    if method in _GEOMETRY:
        return 'geometry'
    if method == 'constrain':
        return 'constraint'
    if method == 'construction':
        return 'construction'
    return 'unsafe'


def _geometry_phrase(stmt) -> str:
    bound, call = _bound_call(stmt)
    method = _sk_method(call) or 'line'
    name = bound or (_kw_name(call, 'name') if isinstance(call, ast.Call) else '')
    if name:
        return f'{method} {name}'
    if method == 'arc':
        return 'an arc'
    return f'a {method}'


def _defines(stmt) -> set:
    found = set()
    bound, call = _bound_call(stmt)
    if bound:
        found.add(bound)
    if isinstance(call, ast.Call):
        named = _kw_name(call, 'name')
        if named:
            found.add(named)
    return found


def _sk_method(call) -> str:
    if not isinstance(call, ast.Call):
        return ''
    func = call.func
    if (isinstance(func, ast.Attribute)
            and isinstance(func.value, ast.Name)
            and func.value.id == 'sk'):
        return func.attr
    return ''


def _is_unit_expr(node) -> bool:
    if isinstance(node, ast.Constant):
        return True
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub)):
        return _is_unit_expr(node.operand)
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Mult):
        sides = (node.left, node.right)
        names = [side for side in sides if isinstance(side, ast.Name)]
        others = [side for side in sides if not isinstance(side, ast.Name)]
        if len(names) == 1 and names[0].id in _UNITS and len(others) == 1:
            return _is_unit_expr(others[0])
    return False


def _name_uses(stmt) -> tuple:
    """``(attributed, opaque)`` names this statement mentions.

    A bare name in an ``sk`` call is attributed. Anything else — an
    attribute, a subscript, a name that is not an argument — is opaque,
    and a delete that would have to guess refuses.
    """
    _bound, call = _bound_call(stmt)
    skip = set()
    if _bound:
        skip.add(_bound)
    attributed: set = set()
    opaque: set = set()

    def take(node, ok: bool) -> None:
        if not isinstance(node, ast.Name):
            return
        if node.id in skip or node.id == 'sk' or node.id in _UNITS:
            return
        if ok:
            attributed.add(node.id)
        else:
            opaque.add(node.id)

    def walk(node) -> None:
        if node is None or isinstance(node, ast.Constant):
            return
        method = _sk_method(node)
        if method:
            for arg in node.args:
                if isinstance(arg, ast.Name):
                    take(arg, True)
                elif _sk_method(arg) or isinstance(arg, ast.Compare):
                    walk(arg)
                elif _is_unit_expr(arg):
                    continue
                else:
                    walk(arg)
            for kw in node.keywords:
                if kw.arg == 'name':
                    continue
                if isinstance(kw.value, ast.Name):
                    take(kw.value, True)
                elif _is_unit_expr(kw.value):
                    continue
                else:
                    walk(kw.value)
            return
        if isinstance(node, ast.Compare):
            walk(node.left)
            for comp in node.comparators:
                if isinstance(comp, ast.Name):
                    take(comp, True)
                elif _is_unit_expr(comp):
                    continue
                else:
                    walk(comp)
            return
        if isinstance(node, ast.Attribute):
            if isinstance(node.value, ast.Name) and node.value.id == 'sk':
                return
            walk(node.value)
            return
        if isinstance(node, ast.Name):
            take(node, False)
            return
        for child in ast.iter_child_nodes(node):
            walk(child)

    if call is not None:
        walk(call)
    else:
        walk(stmt)
    opaque -= attributed
    return attributed, opaque


def _statements_for(func, entity, source='') -> list:
    """The defining statement, plus a construction wrapper of its name."""
    names = _names(entity)
    lineno = int(getattr(entity, 'lineno', 0) or 0)
    found = []
    for stmt in func.body:
        if isinstance(stmt, ast.Return):
            continue
        if lineno and _covers(stmt, lineno):
            if not names or (_defines(stmt) & names):
                found.append(stmt)
                continue
        if names and _construction_of(stmt, names):
            found.append(stmt)
    if not found:
        from kenforma.ui.sketch_mirror import mirror_delete_statements
        found = mirror_delete_statements(func, entity, source)
    return found


def _names(entity) -> set:
    found = set()
    for attr in ('name', 'write_name', 'construction_name'):
        value = str(getattr(entity, attr, '') or '')
        if value:
            found.add(value)
    return found


def _covers(stmt, lineno: int) -> bool:
    start = int(getattr(stmt, 'lineno', 0) or 0)
    end = int(getattr(stmt, 'end_lineno', 0) or start)
    return start <= lineno <= end


def _construction_of(stmt, names: set) -> bool:
    bound, call = _bound_call(stmt)
    if not _sk_call(call, 'construction') or not call.args:
        return False
    arg = call.args[0]
    if isinstance(arg, ast.Name) and arg.id in names:
        return True
    return bool(bound) and bound in names


def _stmt_span(source: str, stmt) -> tuple | None:
    """The statement's own columns, plus one adjoining ``;``.

    A neighbour on the same physical line stays. UTF-8 columns use the
    same byte-to-index walk as :func:`kenforma.ui.sketch_dimension_resolve._offset_at`.
    """
    from kenforma.ui.sketch_dimension_resolve import _offset_at

    start_line = int(getattr(stmt, 'lineno', 0) or 0)
    end_line = int(getattr(stmt, 'end_lineno', 0) or start_line)
    col = getattr(stmt, 'col_offset', None)
    end_col = getattr(stmt, 'end_col_offset', None)
    if start_line < 1 or col is None or end_col is None:
        return None
    try:
        start = _offset_at(source, start_line, int(col))
        end = _offset_at(source, end_line, int(end_col))
    except (IndexError, TypeError, ValueError):
        return None
    if start < 0 or end < start or end > len(source):
        return None
    start, end = _strip_semicolon(source, start, end)
    return _expand_blank_line(source, start, end)


def _strip_semicolon(source: str, start: int, end: int) -> tuple:
    """Take one adjoining ``;`` and the space next to it."""
    i = end
    while i < len(source) and source[i] in ' \t':
        i += 1
    if i < len(source) and source[i] == ';':
        i += 1
        if i < len(source) and source[i] == ' ':
            i += 1
        return start, i
    i = start
    while i > 0 and source[i - 1] in ' \t':
        i -= 1
    if i > 0 and source[i - 1] == ';':
        i -= 1
        while i > 0 and source[i - 1] in ' \t':
            i -= 1
        return i, end
    return start, end


def _expand_blank_line(source: str, start: int, end: int) -> tuple:
    """If the rest of the physical line is blank, take the whole line."""
    line_start = source.rfind('\n', 0, start) + 1
    line_end = source.find('\n', end)
    if line_end == -1:
        line_end = len(source)
    else:
        line_end += 1
    leftover = source[line_start:start] + source[end:line_end]
    if leftover.strip():
        return start, end
    return line_start, line_end


def _label(entity) -> str:
    label = str(getattr(entity, 'label', '') or '')
    if label and not label.startswith('dim@'):
        return label
    name = ''
    for attr in ('write_name', 'name'):
        value = str(getattr(entity, attr, '') or '')
        if value and not value.startswith('dim@'):
            name = value
            break
    kind = type(entity).__name__
    if 'Point' in kind and name:
        return name if name.lower().startswith('point ') else f'point {name}'
    if name:
        return name
    return 'dimension' if 'Dimension' in kind else 'sketch entity'
