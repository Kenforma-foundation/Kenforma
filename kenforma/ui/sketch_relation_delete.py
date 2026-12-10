"""
kenforma.ui.sketch_relation_delete
==================================
Remove one sketch relation from the file as one undo step.

No Qt. The window applies the returned spans with
``_write_sketch_source_edit`` / ``replace_spans``. A one-argument
``sk.constrain(...)`` drops the whole statement. A multi-argument
call drops only that argument and its comma. A loop-generated or
ambiguous match writes nothing.
"""

from __future__ import annotations

import ast
from dataclasses import dataclass

from kenforma.ui.picking import Refusal
from kenforma.ui.sketch_constraint import _sitting_function, _sk_call
from kenforma.ui.sketch_delete import _covers, _stmt_span
from kenforma.ui.sketch_dimension_resolve import _offset_at
from kenforma.ui.sketch_draw import can_author
from kenforma.ui.sketch_emit import SourceEdit, _parse, _part_name
from kenforma.ui.sketch_relations import (
    ERROR_NO_SKETCH, relation_title, spec_relation_kind,
)


MSG_NOT_FOUND = 'That relation is not in the file.'
MSG_NO_SKETCH = 'This plane has no sketch to delete from.'
MSG_NO_SKETCH_FIX = 'Draw on the overlay first.'
MSG_LOOP = 'That relation was generated in a loop; nothing was deleted.'
MSG_AMBIGUOUS = 'That relation is ambiguous in the file; nothing was deleted.'
MSG_CHANGED = 'The constrain() line no longer matches; nothing was deleted.'
MSG_PARSE = 'The edited file would not parse; nothing was deleted.'
MSG_NO_ORIGIN = 'That relation is not in the file.'


@dataclass
class RelationSite:
    """A live ``sk.constrain`` argument Delete / Suppress / Replace can edit."""

    source: str
    target: object
    stmt: object
    call: object
    index: int
    kind: str
    names: tuple


def sitting_sketch_function(source: str, placed):
    """The sitting ``@part.sketch`` function, or ``None`` / a Refusal."""
    if not can_author(placed):
        name = getattr(placed, 'identifier', 'that face') if placed else 'nothing'
        return Refusal(
            f'{name} is not a planar face or reference plane a sketch '
            f'can sit on.',
            'Sit the sketch on XY, XZ, YZ, an offset of those, or a '
            'named planar face, then delete the relation.')
    tree = _parse(source)
    if isinstance(tree, Refusal):
        return tree
    part = _part_name(tree)
    if part is None:
        return Refusal(
            'This file has no Part to delete a relation from.',
            'Open the part file — the one with part = Part(...) — '
            'and delete the relation there.')
    target = _sitting_function(tree, part, placed)
    if target is None:
        return Refusal(
            MSG_NO_SKETCH, MSG_NO_SKETCH_FIX, error_code=ERROR_NO_SKETCH)
    return target


def relation_site(source: str, placed, relation) -> 'RelationSite | Refusal':
    """Locate one live constrain argument, or why the line cannot be edited."""
    target = sitting_sketch_function(source, placed)
    if isinstance(target, Refusal) or target is None:
        return target if isinstance(target, Refusal) else Refusal(
            MSG_NO_SKETCH, MSG_NO_SKETCH_FIX, error_code=ERROR_NO_SKETCH)
    if relation is None:
        return Refusal(MSG_NOT_FOUND, 'Click a relation chip first.')
    kind = spec_relation_kind(getattr(relation, 'kind', '') or '') or (
        getattr(relation, 'kind', '') or '')
    names = tuple(getattr(relation, 'entity_names', ()) or ())
    lineno = int(getattr(relation, 'lineno', 0) or 0)
    if not lineno:
        return Refusal(MSG_NO_ORIGIN, 'Run again (F5), then delete it.')
    index = _arg_index_of(relation)
    if index is None:
        return Refusal(MSG_NOT_FOUND, 'Run again (F5), then delete it.')
    if _loop_on_line(target, lineno):
        return Refusal(MSG_LOOP, 'Delete that constrain() call by hand.')
    found = _constrain_stmt(
        target, lineno,
        column=_origin_field(relation, 'column'),
        call_index=_origin_field(relation, 'call_index'),
    )
    if found is None:
        return Refusal(MSG_CHANGED, 'Run again (F5), then delete it.')
    stmt, call = found
    args = list(getattr(call, 'args', ()) or ())
    if index < 0 or index >= len(args):
        return Refusal(MSG_NOT_FOUND, 'Run again (F5), then delete it.')
    arg_kind, _arg_names = _arg_kind_and_names(args[index])
    mapped = spec_relation_kind(arg_kind)
    if mapped != kind and arg_kind != kind:
        return Refusal(MSG_CHANGED, 'Run again (F5), then delete it.')
    return RelationSite(
        source=source, target=target, stmt=stmt, call=call,
        index=index, kind=kind, names=names,
    )


def is_relation_target(item) -> bool:
    """True for a placed / collected relation glyph."""
    if item is None:
        return False
    if getattr(item, 'relation_id', None) is None:
        return False
    return bool(getattr(item, 'entity_names', None) is not None
                or getattr(item, 'kind', ''))


def delete_relation(source: str, placed, relation) -> 'SourceEdit | Refusal':
    """One ``replace_spans`` edit that removes ``relation``, or why not."""
    site = relation_site(source, placed, relation)
    if isinstance(site, Refusal):
        return site
    stmt, call, index = site.stmt, site.call, site.index
    kind, names = site.kind, site.names
    args = list(getattr(call, 'args', ()) or ())
    if len(args) <= 1:
        span = _stmt_span(source, stmt)
        if span is None:
            return Refusal(MSG_CHANGED, 'Put the constrain() on its own line.')
        start, end = span
    else:
        span = _arg_span(source, call, index)
        if span is None:
            return Refusal(MSG_CHANGED, 'Put each argument on its own line.')
        start, end = span
    expected = source[start:end]
    text = source[:start] + source[end:]
    try:
        ast.parse(text)
    except SyntaxError:
        return Refusal(MSG_PARSE, 'Delete that constrain() call by hand.')
    title = getattr(relation, 'title', '') or relation_title(kind)
    shown = ', '.join(names)
    summary = f'Deleted {title} ({shown})' if shown else f'Deleted {title}'
    return SourceEdit(
        text=text,
        call_line=int(getattr(stmt, 'lineno', 1) or 1),
        summary=summary,
        edits=((start, end, expected, ''),),
        base=source,
    )


def _arg_index_of(relation):
    """Registration-order argument index, or ``None`` when unknown."""
    if not hasattr(relation, 'arg_index'):
        return None
    raw = getattr(relation, 'arg_index', None)
    if raw is None:
        return None
    try:
        return int(raw)
    except (TypeError, ValueError):
        return None


def _origin_field(relation, name: str) -> int:
    """``column`` / ``call_index`` on the glyph, or ``-1`` when unset."""
    raw = getattr(relation, name, None)
    if raw is None:
        return -1
    try:
        return int(raw)
    except (TypeError, ValueError):
        return -1


def _constrain_stmt(func, lineno: int, column: int = -1, call_index: int = -1):
    """The top-level ``sk.constrain`` covering ``lineno``, or ``None``.

    One statement on the line is enough. Two ``;``-joined calls share a
    lineno; match ``column`` to ``ast`` ``col_offset`` (both UTF-8 byte
    columns). ``call_index`` left-to-right is only for ``column < 0``.
    No match refuses.
    """
    found = []
    for stmt in getattr(func, 'body', ()) or ():
        if not isinstance(stmt, ast.Expr) or not _sk_call(stmt.value, 'constrain'):
            continue
        if _covers(stmt, lineno):
            found.append((stmt, stmt.value))
    if not found:
        return None
    if len(found) == 1:
        return found[0]
    if column >= 0:
        for stmt, call in found:
            if int(getattr(call, 'col_offset', -1)) == int(column):
                return stmt, call
        # A stale column must not pick a same-kind neighbour.
        return None
    if call_index >= 0:
        ordered = sorted(
            found,
            key=lambda item: int(getattr(item[1], 'col_offset', 0) or 0),
        )
        if call_index < len(ordered):
            return ordered[call_index]
    return None


def _loop_on_line(func, lineno: int) -> bool:
    """True when a constrain() on ``lineno`` sits under For / While."""
    if not lineno:
        return False

    class _Walk(ast.NodeVisitor):
        def __init__(self):
            self.looping = False
            self.hit = False

        def visit_FunctionDef(self, node):
            if node is func:
                self.generic_visit(node)

        def visit_AsyncFunctionDef(self, node):
            if node is func:
                self.generic_visit(node)

        def _loop(self, node):
            previous = self.looping
            self.looping = True
            self.generic_visit(node)
            self.looping = previous

        visit_For = _loop
        visit_AsyncFor = _loop
        visit_While = _loop

        def visit_Call(self, node):
            if (self.looping and _sk_call(node, 'constrain')
                    and int(getattr(node, 'lineno', 0) or 0) == lineno):
                self.hit = True
            self.generic_visit(node)

    walk = _Walk()
    walk.visit(func)
    return walk.hit


def _arg_kind_and_names(node) -> tuple:
    call = node
    if isinstance(node, ast.Compare):
        call = node.left
    if not isinstance(call, ast.Call):
        return '', ()
    func = call.func
    if not (isinstance(func, ast.Attribute)
            and isinstance(func.value, ast.Name)
            and func.value.id == 'sk'):
        return '', ()
    names = []
    for arg in call.args:
        if isinstance(arg, ast.Name):
            names.append(arg.id)
    for kw in call.keywords:
        if isinstance(kw.value, ast.Name):
            names.append(kw.value.id)
    return func.attr, tuple(names)


def _arg_span(source: str, call, index: int) -> tuple | None:
    """The argument and its separating comma, as a ``source`` slice."""
    args = list(getattr(call, 'args', ()) or ())
    if index < 0 or index >= len(args):
        return None
    try:
        if index == 0:
            start = _offset_at(source, args[0].lineno, args[0].col_offset)
            end = _offset_at(source, args[1].lineno, args[1].col_offset)
        else:
            prev = args[index - 1]
            cur = args[index]
            start = _offset_at(source, prev.end_lineno, prev.end_col_offset)
            end = _offset_at(source, cur.end_lineno, cur.end_col_offset)
    except (AttributeError, IndexError, TypeError, ValueError):
        return None
    if start < 0 or end < start or end > len(source):
        return None
    return start, end
