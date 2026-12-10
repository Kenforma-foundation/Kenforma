"""
kenforma.ui.lim_emit
====================
Turn a :class:`~kenforma.ui.lim_place.LimitPlacement` into a
diff in the ``.kenforma`` file.

No Qt. The viewport is an editor for the file, never a second
model, so a limit mark the user kept on a face ends as
``part.named_face('Box.top').dimension(..., limit=True)``
in the source. Nothing is held in memory for the file to catch
up with.

Where the text goes
-------------------
Onto the last top-level ``.dimension`` that names that face —
the examples' form, and the one the kernel can apply without
consulting a second table. The selector is the named face the
pick named; the kernel resolves it late, so this write does
not need OpenCASCADE. A second ``limit`` on the same
call is refused. A plus-minus band is required (Y14.5
§1.7.5 stacks *inspected* high and low limits). ``basic=`` /
``reference=`` / ``not_to_scale=`` / ``maximum=`` /
``minimum=`` on that call are refused (the kernel will not
stack those forms with the high-low dash). ``places=`` /
``statistical=`` / ``arrows_outside=`` stay put: the stack
composes with those.

What it refuses
---------------
Text surgery on a file we do not understand is how an editor eats
someone's work, so this module refuses rather than guesses:

- source that does not parse;
- no ``Part`` in the file;
- no face handle on the placement;
- no ``.dimension`` on that face yet;
- a call that already carries ``limit``;
- a call that has no plus-minus band
  (``plus_minus=`` / ``plus=`` / ``minus=``);
- a call that already carries ``basic`` / ``reference`` /
  ``not_to_scale`` / ``maximum`` / ``minimum``.

Every refusal names the fix, and nothing is written when one
fires. This chrome only writes the limit flag. Not MAX/MIN
#875. Not arrows-outside #1142.
"""

from __future__ import annotations

import ast

from kenforma.ui.lim_place import LimitPlacement
from kenforma.ui.picking import Refusal
from kenforma.ui.sketch_emit import SourceEdit, _parse, _part_name


#: Forms the kernel will not stack with ``limit=True``.
_BLOCKING_FLAGS = (
    'basic', 'reference', 'not_to_scale', 'maximum', 'minimum',
)

#: A plus-minus band is a value, not a True flag.
_BAND_KEYWORDS = ('plus_minus', 'plus', 'minus')


def apply_placement(source: str, placement: LimitPlacement
                    ) -> 'SourceEdit | Refusal':
    """Write ``placement`` into ``source``, or say why it cannot be written."""
    if placement is None or not getattr(placement, 'face', ''):
        return Refusal(
            'No face to mark as limit.',
            'Right-click a named face and choose Mark as limit.')

    tree = _parse(source)
    if isinstance(tree, Refusal):
        return tree

    part = _part_name(tree)
    if part is None:
        return Refusal(
            'This file has no Part to mark a dimension on.',
            'Limit belongs in the part file — the one with '
            'part = Part(...) — not in an assembly.')

    sites = dimension_sites(tree, part, placement.face)
    if not sites:
        return Refusal(
            f'{placement.face} has no dimension to mark as limit.',
            'Declare a dimension first, then Mark as limit.')

    target = sites[-1]
    blocked = _blocking_flag(target.call)
    if blocked == 'limit':
        return Refusal(
            f'{placement.face} already has a limit dimension.',
            'A dimension holds one limit mark. Clear that '
            'limit first.')
    if blocked == 'band':
        return Refusal(
            f'{placement.face} has no plus-minus band to mark as limit.',
            'Y14.5 §1.7.5 stacks inspected high and low limits. '
            'Declare a plus-minus band first.')
    if blocked:
        return Refusal(
            f'{placement.face} already has a {blocked} dimension.',
            'Y14.5 will not stack limit with that form. '
            f'Clear that {blocked} first.')

    text = _insert_keyword(source, target.call, flag_text())
    if text == source:
        return Refusal(
            f'{placement.face} has no dimension call the editor can mark.',
            'Give that dimension its own top-level call, then '
            'Mark as limit.')
    return SourceEdit(
        text=text,
        call_line=getattr(target.call, 'lineno', 0) or 0,
        summary=f'Marked {placement.face} {placement.label}',
    )


def flag_text() -> str:
    """The keyword the examples write."""
    return 'limit=True'


def dimension_sites(tree, part: str, face: str) -> list:
    """Top-level ``.dimension`` calls that name ``face``."""
    found = []
    for node in getattr(tree, 'body', ()):
        call = _expr_call(node)
        ident, dim = _dimension_call(call, part)
        if ident != face or dim is None:
            continue
        found.append(_Site(call=dim))
    return found


class _Site:
    __slots__ = ('call',)

    def __init__(self, call) -> None:
        self.call = call


def _expr_call(node):
    if isinstance(node, ast.Expr) and isinstance(node.value, ast.Call):
        return node.value
    if isinstance(node, ast.Assign) and isinstance(node.value, ast.Call):
        return node.value
    return None


def _dimension_call(call, part: str):
    """``('Box.top', dimension_Call)`` from a named-face chain."""
    if not isinstance(call, ast.Call):
        return '', None
    dim = None
    node = call
    face = ''
    while isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
        if node.func.attr == 'dimension':
            dim = node
        if node.func.attr == 'named_face':
            owner = node.func.value
            if isinstance(owner, ast.Name) and owner.id == part:
                face = _const_str(node.args[0]) if node.args else ''
            break
        node = node.func.value
    return face, dim


def _blocking_flag(call) -> str:
    """``limit`` / ``band`` / a stacked form, or ``''``."""
    if _is_true_flag(call, 'limit'):
        return 'limit'
    if not _has_band(call):
        return 'band'
    for name in _BLOCKING_FLAGS:
        if _is_true_flag(call, name):
            return name
    return ''


def _has_band(call) -> bool:
    """True when the call already names a plus-minus band."""
    for name in _BAND_KEYWORDS:
        if _is_present_value(call, name):
            return True
    return False


def _is_true_flag(call, name: str) -> bool:
    for keyword in getattr(call, 'keywords', ()):
        if keyword.arg != name:
            continue
        value = keyword.value
        if isinstance(value, ast.Constant) and value.value is False:
            return False
        return True
    return False


def _is_present_value(call, name: str) -> bool:
    """A keyword whose value is not the literal ``None`` / ``False``."""
    for keyword in getattr(call, 'keywords', ()):
        if keyword.arg != name:
            continue
        value = keyword.value
        if isinstance(value, ast.Constant) and value.value in (None, False):
            return False
        return True
    return False


def _const_str(node) -> str:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    return ''


def _insert_keyword(source: str, call, keyword: str) -> str:
    """Insert ``keyword`` before the closing paren of ``call``."""
    lineno = getattr(call, 'end_lineno', None)
    col = getattr(call, 'end_col_offset', None)
    if lineno is None or col is None:
        return source
    lines = source.split('\n')
    if lineno < 1 or lineno > len(lines):
        return source
    line_idx, col = _rfind_closer(lines, lineno - 1, col)
    if line_idx is None:
        return source
    line = lines[line_idx]
    prefix = line[:col]
    suffix = line[col:]
    insert = _keyword_insert(prefix, keyword)
    lines[line_idx] = prefix + insert + suffix
    out = '\n'.join(lines)
    if source.endswith('\n') and not out.endswith('\n'):
        out += '\n'
    return out


def _rfind_closer(lines, line_idx: int, col: int):
    """``(line_index, column)`` of the ``)`` that closed the call."""
    col = max(0, min(col, len(lines[line_idx])))
    # end_col_offset points *after* the last character, usually ``)``.
    if col > 0 and lines[line_idx][col - 1] == ')':
        return line_idx, col - 1
    while line_idx >= 0:
        text = lines[line_idx][:col] if col is not None else lines[line_idx]
        pos = text.rfind(')')
        if pos >= 0:
            return line_idx, pos
        line_idx -= 1
        col = None
    return None, 0


def _keyword_insert(prefix: str, keyword: str) -> str:
    """Comma when the argument list is not already trailing-comma."""
    stripped = prefix.rstrip()
    if stripped.endswith(','):
        return f' {keyword}'
    return f', {keyword}'
