"""
kenforma.ui.sketch_construction
===============================
Toggle sketch entities between normal and construction geometry.

No Qt. The window applies the returned ``SourceEdit`` with
``_write_sketch_source_edit`` / ``replace_spans`` — one batch, one
undo. The kernel already has ``sk.construction(entity, name=...)``
and already drops those wrappers from extrude profiles; this
module only writes or removes that call.

A checkable Construction row wraps every selected line, arc,
circle, or point that is not already construction. When every
target is already wrapped, the same row unwraps them. Constraints
that named the wrapper are rewritten to the underlying name so
the residual still binds after the wrap is gone.

Targets resolve by ``lineno`` / the AST statement. Unwrap of a
named-for-wrap bare ``sk.line`` restores the buffer byte-for-byte.
"""

from __future__ import annotations

import ast

from kenforma.ui.picking import Refusal
from kenforma.ui.sketch_constraint import (
    _bind_entity_name,
    _bound_call,
    _kw_name,
    _sitting_function,
    _sk_call,
)
from kenforma.ui.sketch_draw import can_author
from kenforma.ui.sketch_emit import (
    SourceEdit,
    _append_to_sketch,
    _auto_names_in,
    _body_indent,
    _fresh_ident,
    _join,
    _parse,
    _part_name,
    _variable_for_auto_name,
    reserved_sketch_names,
)
from kenforma.ui.sketch_entity_feedback import (
    construction_toggle_targets,
    is_construction_alias,
)


def toggle_construction(source: str, placed, entities, want=None
                        ) -> 'SourceEdit | Refusal':
    """Wrap or unwrap the selected overlay entities as construction.

    ``want`` is True to force construction, False to force normal,
    None to toggle (wrap unless every target is already wrapped).
    """
    items = construction_toggle_targets(entities)
    if not items:
        return Refusal(
            'Click a sketch line, arc, circle, or point first.',
            'Select the entity, then Construction.')
    if not can_author(placed):
        name = getattr(placed, 'identifier', 'that face') if placed else 'nothing'
        return Refusal(
            f'{name} is not a planar face or reference plane a sketch '
            f'can sit on.',
            'Sit the sketch on XY, XZ, YZ, an offset of those, or a '
            'named planar face, then toggle construction.')

    tree = _parse(source)
    if isinstance(tree, Refusal):
        return tree
    part = _part_name(tree)
    if part is None:
        return Refusal(
            'This file has no Part to toggle construction in.',
            'Open the part file — the one with part = Part(...) — '
            'and toggle construction there.')
    target = _sitting_function(tree, part, placed)
    if target is None:
        if getattr(placed, 'sketch_lineno', 0) or getattr(
                placed, 'sketch_function', ''):
            from kenforma.ui.sketch_dof import SITTING_GONE, SITTING_GONE_FIX
            return Refusal(SITTING_GONE, SITTING_GONE_FIX)
        return Refusal(
            'This plane has no sketch to toggle construction in.',
            'Draw on the overlay first.')

    wraps = _wraps_by_lineno(target)
    make = bool(want) if want is not None else not _all_wrapped(items, wraps)
    text = source
    used = reserved_sketch_names(source, target)
    labels = []
    named = []
    for entity in items:
        name, text, target, used = _ensure_geom_name(
            text, target, entity, used)
        if isinstance(name, Refusal):
            return name
        named.append((entity, name))
    wraps = _wraps_by_lineno(target)
    def by_line(pair):
        return _entity_lineno(pair[0])
    if make:
        planned = []
        for entity, name in sorted(named, key=by_line):
            lineno = _entity_lineno(entity)
            if lineno and lineno in wraps:
                continue
            planned.append((entity, name, _fresh_ident(used, 'cl')))
        for entity, name, wrapper in reversed(planned):
            text, target = _insert_wrap(
                text, part, placed, target, entity, wrapper, name)
            if isinstance(text, Refusal):
                return text
            labels.append(wrapper)
    else:
        for entity, name in sorted(named, key=by_line, reverse=True):
            lineno = _entity_lineno(entity)
            if lineno not in wraps and not is_construction_alias(entity):
                continue
            text, target = _unwrap_one(text, part, placed, target, entity)
            if isinstance(text, Refusal):
                return text
            labels.append(name)
            wraps = _wraps_by_lineno(target)

    if text == source:
        if want is not None:
            return SourceEdit(
                text=text, call_line=1, summary='', base=source)
        return Refusal(
            'Those entities are already in that construction state.',
            'Select a different entity, then Construction.')
    if make:
        summary = (
            f'Marked {labels[0]} as construction.' if len(labels) == 1
            else f'Marked {len(labels)} entities as construction.')
    else:
        summary = (
            f'Returned {labels[0]} to normal geometry.' if len(labels) == 1
            else f'Returned {len(labels)} entities to normal geometry.')
    return SourceEdit(
        text=text,
        call_line=1,
        summary=summary,
        base=source,
    )


def _arg_name(node) -> str:
    if isinstance(node, ast.Name):
        return node.id
    return ''


def _entity_lineno(entity) -> int:
    return int(getattr(entity, 'lineno', 0) or 0)


def _stmt_at(func_node, lineno: int):
    """The body statement that owns ``lineno``, or None."""
    if func_node is None or lineno < 1:
        return None
    for stmt in getattr(func_node, 'body', ()) or ():
        start = int(getattr(stmt, 'lineno', 0) or 0)
        end = int(getattr(stmt, 'end_lineno', 0) or start)
        if start <= lineno <= end:
            return stmt
    return None


def _wraps_by_lineno(func_node) -> dict:
    """``{geom_lineno: {stmt, wrapper, name}}`` for ``sk.construction``.

    The wrapped statement is the last assignment of the construction
    argument before the wrap, so a shadowed name resolves to that
    statement rather than to every ``L1`` in the file.
    """
    assignments = {}
    found = {}
    if func_node is None:
        return found
    for stmt in getattr(func_node, 'body', ()) or ():
        bound, call = _bound_call(stmt)
        if bound:
            assignments.setdefault(bound, []).append(
                (int(getattr(stmt, 'lineno', 0) or 0), stmt))
        if not _sk_call(call, 'construction') or not call.args:
            continue
        underlying = _arg_name(call.args[0])
        if not underlying:
            continue
        geom_lineno = 0
        for lineno, _assigned in assignments.get(underlying, ()):
            if lineno and lineno < int(getattr(stmt, 'lineno', 0) or 0):
                geom_lineno = lineno
        if not geom_lineno:
            continue
        found[geom_lineno] = {
            'stmt': stmt,
            'wrapper': _kw_name(call, 'name') or bound,
            'name': underlying,
        }
    return found


def _all_wrapped(entities, wraps: dict) -> bool:
    for entity in entities:
        if is_construction_alias(entity):
            continue
        lineno = _entity_lineno(entity)
        if lineno and lineno in wraps:
            continue
        if str(getattr(entity, 'construction_name', '') or ''):
            continue
        return False
    return True


def _assignment_name(func_node, entity) -> str:
    """The file variable on ``entity``'s statement, or empty when bare."""
    stmt = _stmt_at(func_node, _entity_lineno(entity))
    if stmt is None:
        return ''
    if isinstance(stmt, ast.Assign) and len(stmt.targets) == 1:
        target = stmt.targets[0]
        if isinstance(target, ast.Name):
            return target.id
    return ''


def _ensure_geom_name(source, func_node, entity, used):
    if is_construction_alias(entity):
        wraps = _wraps_by_lineno(func_node)
        info = wraps.get(_entity_lineno(entity))
        if info:
            return info['name'], source, func_node, used
        # Stale overlay after another write: lineno drifted. The alias
        # still is this wrapper; find that wrap in this function only.
        wrapper = str(getattr(entity, 'name', '') or '')
        for info in wraps.values():
            if info['wrapper'] == wrapper:
                return info['name'], source, func_node, used
        return wrapper, source, func_node, used
    assigned = _assignment_name(func_node, entity)
    if assigned:
        return assigned, source, func_node, used
    return _bind_entity_name(source, func_node, entity, used)


def _insert_wrap(source, part, placed, func_node, entity, wrapper, geom_name):
    call = f'{wrapper} = sk.construction({geom_name})'
    stmt = _stmt_at(func_node, _entity_lineno(entity))
    if stmt is None:
        text, _call_line = _append_to_sketch(source, func_node, [call])
    else:
        text = _insert_after_stmt(source, func_node, stmt, call)
    tree = ast.parse(text)
    target = _sitting_function(tree, part, placed)
    if target is None:                                     # pragma: no cover
        return Refusal(
            'The sketch disappeared while construction was written.',
            'Run again (F5) and toggle construction once more.'), func_node
    return text, target


def _insert_after_stmt(source: str, func_node, stmt, line: str) -> str:
    indent = _body_indent(source, func_node)
    at = int(getattr(stmt, 'end_lineno', 0) or getattr(stmt, 'lineno', 0) or 0)
    if at < 1:
        return source
    lines = source.splitlines()
    return _join(source, lines[:at] + [indent + line] + lines[at:])


def _unwrap_one(source, part, placed, func_node, entity):
    wraps = _wraps_by_lineno(func_node)
    lineno = _entity_lineno(entity)
    info = wraps.get(lineno)
    if info is None:
        return source, func_node
    from kenforma.ui.sketch_delete import _stmt_span

    wrapper = info['wrapper']
    geom_name = info['name']
    text = source
    if wrapper and wrapper != geom_name:
        text = _rewrite_name_in_func(text, func_node, wrapper, geom_name)
        tree = ast.parse(text)
        func_node = _sitting_function(tree, part, placed)
        if func_node is None:                                  # pragma: no cover
            return Refusal(
                'The sketch disappeared while construction was removed.',
                'Run again (F5) and toggle construction once more.'), func_node
        wraps = _wraps_by_lineno(func_node)
        info = wraps.get(lineno)
        if info is None:
            return text, func_node
    span = _stmt_span(text, info['stmt'])
    if span is None:
        return Refusal(
            f'{geom_name} shares a line this edit can\'t split. '
            f'Nothing was changed.',
            'Put the construction call on its own line, then toggle '
            'it again.'), func_node
    start, end = span
    text = text[:start] + text[end:]
    tree = ast.parse(text)
    target = _sitting_function(tree, part, placed)
    if target is None:                                         # pragma: no cover
        return Refusal(
            'The sketch disappeared while construction was removed.',
            'Run again (F5) and toggle construction once more.'), func_node
    text = _unbind_if_invented(text, target, geom_name, lineno)
    tree = ast.parse(text)
    target = _sitting_function(tree, part, placed)
    if target is None:                                         # pragma: no cover
        return Refusal(
            'The sketch disappeared while construction was removed.',
            'Run again (F5) and toggle construction once more.'), func_node
    return text, target


def _name_is_loaded(func_node, name: str) -> bool:
    if func_node is None or not name:
        return False
    for node in ast.walk(func_node):
        if (isinstance(node, ast.Name)
                and isinstance(node.ctx, ast.Load)
                and node.id == name):
            return True
    return False


def _call_has_name_kw(stmt) -> bool:
    _bound, call = _bound_call(stmt)
    if not isinstance(call, ast.Call):
        return False
    return any(kw.arg == 'name' for kw in call.keywords)


def _unbind_if_invented(source: str, func_node, geom_name: str,
                        geom_lineno: int) -> str:
    """Drop ``L4 = `` when the wrap itself invented that binding.

    A pre-existing ``L3 = sk.line(A, B)`` (no ``name=``, not the
    kernel auto-name for that line) stays. A wrap of a bare
    ``sk.line`` binds the auto-name, and only that form is stripped.
    """
    if not geom_name or geom_lineno < 1:
        return source
    stmt = _stmt_at(func_node, geom_lineno)
    if stmt is None:
        return source
    bound, _call = _bound_call(stmt)
    if bound != geom_name:
        return source
    if _call_has_name_kw(stmt):
        return source
    if _name_is_loaded(func_node, geom_name):
        return source
    used = reserved_sketch_names(source, func_node)
    used.discard(geom_name)
    invented = _variable_for_auto_name(func_node, geom_lineno, used)
    auto = _auto_names_in(func_node).get(geom_lineno, '')
    if geom_name not in {invented, auto}:
        return source
    lines = source.splitlines()
    if geom_lineno > len(lines):
        return source
    original = lines[geom_lineno - 1]
    stripped = original.lstrip()
    prefix = f'{geom_name} = '
    if not stripped.startswith(prefix):
        return source
    indent = original[:len(original) - len(stripped)]
    lines[geom_lineno - 1] = indent + stripped[len(prefix):]
    return _join(source, lines)


def _rewrite_name_in_func(source: str, func_node, old: str, new: str) -> str:
    """Rewrite Load occurrences of ``old`` inside ``func_node`` only."""
    if not old or old == new or func_node is None:
        return source
    from kenforma.ui.sketch_dimension_resolve import _offset_at

    loads = [
        node for node in ast.walk(func_node)
        if (isinstance(node, ast.Name)
            and isinstance(node.ctx, ast.Load)
            and node.id == old)
    ]
    loads.sort(
        key=lambda node: (
            int(getattr(node, 'lineno', 0) or 0),
            int(getattr(node, 'col_offset', 0) or 0),
        ),
        reverse=True,
    )
    text = source
    for node in loads:
        try:
            start = _offset_at(
                text,
                int(getattr(node, 'lineno', 0) or 0),
                int(getattr(node, 'col_offset', 0) or 0),
            )
        except (IndexError, TypeError, ValueError):
            continue
        end = start + len(old)
        if text[start:end] != old:
            continue
        text = text[:start] + new + text[end:]
    return text
