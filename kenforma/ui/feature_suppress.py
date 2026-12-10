"""
kenforma.ui.feature_suppress
============================
Write or delete a module-scope ``<receiver>.suppress("Name")`` line.

No Qt. The feature tree and the main window ask this module for a
:class:`~kenforma.ui.sketch_emit.SourceEdit` or a
:class:`~kenforma.ui.picking.Refusal`. The window applies
``edits`` with one ``KenformaEditor.replace_spans`` call.
"""

from __future__ import annotations

import ast

from kenforma.ui.feature_edit import _Span, _apply
from kenforma.ui.feature_rename import (
    _later_auto_pins,
    _live_is_typed,
    _name_insert_spans,
    _newline,
    _rename_targets,
    _unmapped_name,
)
from kenforma.ui.picking import Refusal
from kenforma.ui.sketch_emit import SourceEdit, _parse


_NESTED = (
    ast.FunctionDef, ast.AsyncFunctionDef,
    ast.For, ast.AsyncFor, ast.While, ast.If,
    ast.With, ast.AsyncWith, ast.Try, ast.Match,
)
if hasattr(ast, 'TryStar'):
    _NESTED = _NESTED + (ast.TryStar,)


def menu_label(name: str, *, file_suppressed: bool) -> str:
    """Context-menu row. The quotes are part of the sentence."""
    verb = 'Unsuppress' if file_suppressed else 'Suppress'
    return f'{verb} "{name}"'


def apply_suppress(source: str, name: str, *,
                   occurrence: int = 0,
                   taken_names=()) -> 'SourceEdit | Refusal':
    """Insert ``receiver.suppress(name)`` after the defining statement.

    A bare call is pinned with ``name=`` in the same edit, including
    later bare siblings whose auto-name would change.
    """
    name = '' if name is None else str(name)
    tree = _parse(source)
    if isinstance(tree, Refusal):
        return tree
    if _module_suppress_stmts(tree, name):
        return Refusal(
            f'{name} is already suppressed in the file.',
            'Use Unsuppress.')
    target = _target(tree, source, name, occurrence, taken_names)
    if isinstance(target, Refusal):
        return target
    call = target.call
    if call is None:
        return _cant_tell(name)
    receiver = _receiver_name(call)
    if receiver is None:
        return Refusal(
            f"Kenforma can't tell which part variable makes {name}.",
            'The call that makes it is not on a plain name.')
    spans = []
    if target.name_node is None and _keyword_value_missing(call):
        spans.extend(_name_insert_spans(source, call, name))
    pins = _later_auto_pins(tree, call, taken_names, name, name)
    if isinstance(pins, Refusal):
        return _cant_tell(name)
    for sibling, auto in pins:
        spans.extend(_name_insert_spans(source, sibling, auto))
    stmt = _statement_of(tree, call)
    if stmt is None:
        return _cant_tell(name)
    line = _suppress_line(source, receiver, name)
    # End of the physical line, after a trailing comment, so the
    # comment stays on the defining line.
    spans.append(_Span.at(
        stmt.end_lineno, _physical_line_end(source, stmt.end_lineno), line))
    text = _apply(source, spans)
    edits = tuple(_span_edits(source, spans))
    try:
        ast.parse(text)
    except SyntaxError:
        return Refusal(
            f"Kenforma can't tell which call makes {name}.",
            'It is made in a loop, an if, or a helper. '
            'Suppress it in the source.')
    return SourceEdit(
        text=text,
        call_line=stmt.end_lineno,
        summary=f'Suppress {name}',
        edits=edits,
    )


def apply_unsuppress(source: str, name: str) -> 'SourceEdit | Refusal':
    """Delete every module-scope suppress of ``name``.

    A copy inside a function, a loop, an ``if``, a ``try``, a
    ``with``, or a ``match`` refuses, and the buffer is unchanged.
    """
    name = '' if name is None else str(name)
    tree = _parse(source)
    if isinstance(tree, Refusal):
        return tree
    if _nested_suppress(tree, name):
        return Refusal(
            f"Kenforma can't remove the suppress of {name}.",
            'One of those lines is inside a block (a function, loop, '
            'if, try, with, or match). Move it out, then unsuppress.')
    stmts = _module_suppress_stmts(tree, name)
    if not stmts:
        return Refusal(
            f"Kenforma can't remove the suppress of {name}.",
            'The file has no module-scope suppress of that name.')
    for stmt in stmts:
        if _receiver_name(stmt.value) is None:
            return Refusal(
                f"Kenforma can't tell which part variable makes {name}.",
                'The suppress call is not on a plain name.')
    spans = [_line_span(source, stmt) for stmt in stmts]
    text = _apply(source, spans)
    edits = tuple(_span_edits(source, spans))
    return SourceEdit(
        text=text,
        call_line=stmts[0].lineno,
        summary=f'Unsuppress {name}',
        edits=edits,
    )


def _cant_tell(name: str) -> Refusal:
    return Refusal(
        f"Kenforma can't tell which call makes {name}.",
        'It is made in a loop, an if, or a helper. '
        'Suppress it in the source.')


def _keyword_value_missing(call) -> bool:
    for keyword in call.keywords:
        if keyword.arg == 'name':
            return False
    return True


def _receiver_name(call):
    func = getattr(call, 'func', None)
    if isinstance(func, ast.Attribute) and isinstance(func.value, ast.Name):
        return func.value.id
    return None


def _target(tree, source, name, occurrence, taken_names):
    del source
    targets = _rename_targets(tree, taken_names)
    if isinstance(targets, Refusal):
        if _live_is_typed(taken_names) and _unmapped_name(
                tree, taken_names, name):
            return _cant_tell(name)
        return _cant_tell(name)
    matches = [item for item in targets if item.name == name]
    if not matches:
        return _cant_tell(name)
    if occurrence < 0 or occurrence >= len(matches):
        return _cant_tell(name)
    return matches[occurrence]


def _statement_of(tree, call):
    for stmt in tree.body:
        for node in ast.walk(stmt):
            if node is call:
                return stmt
    return None


def _suppress_line(source: str, receiver: str, name: str) -> str:
    return f'{_newline(source)}{receiver}.suppress({name!r})'


def _is_suppress_call(call, name: str) -> bool:
    if not isinstance(call, ast.Call):
        return False
    func = call.func
    if not isinstance(func, ast.Attribute) or func.attr != 'suppress':
        return False
    if len(call.args) != 1 or call.keywords:
        return False
    arg = call.args[0]
    if not isinstance(arg, ast.Constant) or not isinstance(arg.value, str):
        return False
    return arg.value == name


def _module_suppress_stmts(tree, name: str) -> list:
    found = []
    for stmt in tree.body:
        if isinstance(stmt, ast.Expr) and _is_suppress_call(stmt.value, name):
            found.append(stmt)
    return found


def _nested_suppress(tree, name: str) -> bool:
    """True when ``name`` is suppressed inside a nested block.

    A module-scope expression is not nested. A function, loop, if,
    try, with, or match is, including one buried in another statement.
    """
    for stmt in tree.body:
        for node in ast.walk(stmt):
            if not isinstance(node, _NESTED):
                continue
            for inner in ast.walk(node):
                if isinstance(inner, ast.Call) and _is_suppress_call(inner, name):
                    return True
    return False


def _physical_line_end(source: str, lineno: int) -> int:
    """Column after the last character of line ``lineno``.

    ``splitlines`` drops the line ending, so this is the column of
    that ending. A trailing comment is still on the line.
    """
    lines = source.splitlines()
    if lineno < 1 or lineno > len(lines):
        return 0
    return len(lines[lineno - 1])


def _line_span(source: str, stmt) -> _Span:
    """The whole lines of ``stmt``, including the trailing newline."""
    lines = source.splitlines(keepends=True)
    start_line = stmt.lineno
    end_line = stmt.end_lineno or stmt.lineno
    end_col = len(lines[end_line - 1]) if end_line <= len(lines) else 0
    return _Span(start_line, 0, end_line, end_col, '')


def _offset(source: str, line: int, col: int) -> int:
    lines = source.splitlines(keepends=True)
    return sum(len(lines[i]) for i in range(max(line - 1, 0))) + col


def _span_edits(source: str, spans) -> list:
    edits = []
    for span in spans:
        start = _offset(source, span.line, span.col)
        end = _offset(source, span.end_line, span.end_col)
        edits.append((start, end, source[start:end], span.text))
    return edits
