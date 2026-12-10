"""
kenforma.ui.fud_emit
====================
Turn a :class:`~kenforma.ui.fud_place.FcfUnequallyDisposedPlacement`
into a diff in the ``.kenforma`` file.

No Qt. The viewport is an editor for the file, never a second
model, so an FCF/tolerance unequally-disposed note the user
marked on a face ends as
``part.named_face('Cut1.wall').tolerance(..., unequally_disposed=True)``
in the source. Nothing is held in memory for the file to catch
up with.

Where the text goes
-------------------
Onto the last top-level ``.tolerance`` that names that face —
the leftover #1074 named. The selector is the named face the
pick named; the kernel resolves it late, so this write does
not need OpenCASCADE. A second ``unequally_disposed`` on the
same call is refused. Other furniture on that call stays put:
the suffix is an FCF/tolerance unequally-disposed flag, not a
competing characteristic. It composes with ``datums=``,
``composite=``, ``tangent_plane=True``, ``translation=True``,
``.present_at``, and a second characteristic on another call.
A size-or-angle ``unequally_disposed=True`` on ``.dimension``
is a different call — #1074 already authors that. The FCF-cell
Ⓤ itself stays on Drawings #1156; this chrome does not
claim that glyph. Not a redo of #1154
``unequally_disposed_offset=`` or #1085 FCF translation.

What it refuses
---------------
Text surgery on a file we do not understand is how an editor eats
someone's work, so this module refuses rather than guesses:

- source that does not parse;
- no ``Part`` in the file;
- no face handle on the placement;
- no ``.tolerance`` on that face yet;
- a call that already carries ``unequally_disposed``.

Every refusal names the fix, and nothing is written when one
fires. This chrome only writes the FCF/tolerance unequally
disposed flag Planner locked for Wave 184. A missing face is
refused on the placement before this module runs.
DualBrep / CADFS parked; Decision 9 held.
"""

from __future__ import annotations

import ast
from dataclasses import dataclass

from kenforma.ui.fud_place import FcfUnequallyDisposedPlacement
from kenforma.ui.picking import Refusal
from kenforma.ui.sketch_emit import SourceEdit, _parse, _part_name


@dataclass(frozen=True)
class ToleranceHint:
    """What the last ``.tolerance`` on a face already says."""

    characteristic: str = ''
    has_unequally_disposed: bool = False

    @property
    def suitable(self) -> bool:
        """True when Mark as FCF unequally disposed can honestly write."""
        return bool(self.characteristic) and not self.has_unequally_disposed


def apply_placement(source: str, placement: FcfUnequallyDisposedPlacement
                    ) -> 'SourceEdit | Refusal':
    """Write ``placement`` into ``source``, or say why it cannot be written."""
    if placement is None or not getattr(placement, 'face', ''):
        return Refusal(
            'No face to mark as FCF unequally disposed.',
            'Right-click a named face and choose Mark as FCF '
            'unequally disposed.')

    tree = _parse(source)
    if isinstance(tree, Refusal):
        return tree

    part = _part_name(tree)
    if part is None:
        return Refusal(
            'This file has no Part to mark a tolerance on.',
            'FCF unequally disposed belongs in the part file — the '
            'one with part = Part(...) — not in an assembly.')

    sites = tolerance_sites(tree, part, placement.face)
    if not sites:
        return Refusal(
            f'{placement.face} has no tolerance to mark as FCF '
            'unequally disposed.',
            'Declare a tolerance first, then Mark as FCF '
            'unequally disposed.')

    target = sites[-1]
    if _is_true_flag(target.call, 'unequally_disposed'):
        return Refusal(
            f'{placement.face} already has an FCF unequally '
            'disposed tolerance.',
            'A tolerance holds one unequally_disposed flag. Clear '
            'that unequally_disposed flag first.')

    text = _insert_keyword(source, target.call, flag_text())
    if text == source:
        return Refusal(
            f'{placement.face} has no tolerance call the editor can mark.',
            'Give that tolerance its own top-level call, then '
            'Mark as FCF unequally disposed.')
    return SourceEdit(
        text=text,
        call_line=getattr(target.call, 'lineno', 0) or 0,
        summary=f'Marked {placement.face} {placement.label}',
    )


def flag_text() -> str:
    """The keyword Wave 184 chrome authors on ``.tolerance``."""
    return 'unequally_disposed=True'


def last_tolerance_hint(source: str, face: str) -> ToleranceHint:
    """Characteristic / unequally-disposed facts from the last ``.tolerance``."""
    tree = _parse(source)
    if isinstance(tree, Refusal):
        return ToleranceHint()
    part = _part_name(tree)
    if part is None:
        return ToleranceHint()
    sites = tolerance_sites(tree, part, face)
    if not sites:
        return ToleranceHint()
    call = sites[-1].call
    return ToleranceHint(
        characteristic=_characteristic_name(call),
        has_unequally_disposed=_is_true_flag(call, 'unequally_disposed'),
    )


def tolerance_sites(tree, part: str, face: str) -> list:
    """Top-level ``.tolerance`` calls that name ``face``."""
    found = []
    for node in getattr(tree, 'body', ()):
        call = _expr_call(node)
        ident, tol = _tolerance_call(call, part)
        if ident != face or tol is None:
            continue
        found.append(_Site(call=tol))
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


def _tolerance_call(call, part: str):
    """``('Box.top', tolerance_Call)`` from a named-face chain."""
    if not isinstance(call, ast.Call):
        return '', None
    tol = None
    node = call
    face = ''
    while isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
        if node.func.attr == 'tolerance':
            tol = node
        if node.func.attr == 'named_face':
            owner = node.func.value
            if isinstance(owner, ast.Name) and owner.id == part:
                face = _const_str(node.args[0]) if node.args else ''
            break
        node = node.func.value
    return face, tol


def _characteristic_name(call) -> str:
    node = None
    for keyword in getattr(call, 'keywords', ()):
        if keyword.arg == 'characteristic':
            node = keyword.value
            break
    if node is None:
        args = getattr(call, 'args', ())
        node = args[0] if args else None
    if (isinstance(node, ast.Attribute)
            and isinstance(node.value, ast.Name)
            and node.value.id == 'Characteristic'):
        return str(node.attr).upper()
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return str(node.value).upper()
    return ''


def _is_true_flag(call, name: str) -> bool:
    for keyword in getattr(call, 'keywords', ()):
        if keyword.arg != name:
            continue
        value = keyword.value
        if isinstance(value, ast.Constant) and value.value is False:
            return False
        return True
    return False


def _const_str(node) -> str:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    return ''


def _insert_keyword(source: str, call, keyword: str) -> str:
    """Insert ``keyword`` before the closing paren of ``call``.

    A Declare-tolerance call is multi-line with the closer on its
    own line — the form #839 writes. Dropping ``, unequally_disposed=``
    on that empty line is a SyntaxError; the keyword becomes its
    own indented argument line, matching the #1029 examples.
    """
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
    if not prefix.rstrip():
        indent = '    '
        if line_idx > 0:
            prev = lines[line_idx - 1]
            indent = prev[:len(prev) - len(prev.lstrip())] or indent
            stripped = prev.rstrip()
            if stripped and not stripped.endswith(','):
                lines[line_idx - 1] = stripped + ',' + prev[len(stripped):]
        lines[line_idx] = f'{indent}{keyword}\n{suffix}'
    else:
        lines[line_idx] = prefix + _keyword_insert(prefix, keyword) + suffix
    out = '\n'.join(lines)
    if source.endswith('\n') and not out.endswith('\n'):
        out += '\n'
    return out


def _rfind_closer(lines, line_idx: int, col: int):
    """``(line_index, column)`` of the ``)`` that closed the call."""
    col = max(0, min(col, len(lines[line_idx])))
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
