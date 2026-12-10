"""
kenforma.ui.bas_emit
====================
Turn a :class:`~kenforma.ui.bas_place.BasicPlacement`
into a diff in the ``.kenforma`` file.

No Qt. The viewport is an editor for the file, never a second
model, so a basic mark the user kept on a face ends as
``part.named_face('Box.top').dimension(..., basic=True)``
in the source. Nothing is held in memory for the file to catch
up with.

Where the text goes
-------------------
Onto the last top-level ``.dimension`` that names that face —
the leftover #1091 named, and the sibling pattern for a
Y14.5 §1.3.23 theoretically exact value. ``NamedFace.tolerance``
does not take ``basic=`` (a datum / tolerance is never
theoretically exact). The selector is the named face the pick
named; the kernel resolves it late, so this write does not
need OpenCASCADE. A second ``basic`` on the same call is
refused. ``reference=`` / ``limit=`` / ``not_to_scale=`` /
``maximum=`` / ``minimum=`` / ``statistical=`` on that
call are refused (the kernel will not stack those forms
with the theoretically exact box). A plus-minus band is
refused (Y14.5 §1.3.23 — the tolerance lives on the
feature control frame).

What it refuses
---------------
Text surgery on a file we do not understand is how an editor eats
someone's work, so this module refuses rather than guesses:

- source that does not parse;
- no ``Part`` in the file;
- no face handle on the placement;
- no ``.dimension`` on that face yet;
- a call that already carries ``basic``;
- a call that already carries ``reference`` / ``limit`` /
  ``not_to_scale`` / ``maximum`` / ``minimum`` /
  ``statistical``;
- a call that already carries a plus-minus band
  (``plus_minus=`` / ``plus=`` / ``minus=``).

Every refusal names the fix, and nothing is written when one
fires. This chrome only writes the basic flag Planner
locked for Wave 174. The Drawings TED box glyph stays on
Drawings Wave 174; this chrome does not claim that glyph.
A missing face is refused on the placement before this
module runs.
"""

from __future__ import annotations

import ast
from dataclasses import dataclass

from kenforma.ui.bas_place import BasicPlacement
from kenforma.ui.picking import Refusal
from kenforma.ui.sketch_emit import SourceEdit, _parse, _part_name


#: Forms the kernel will not stack with ``basic=True``.
_BLOCKING_FLAGS = (
    'reference', 'limit', 'not_to_scale', 'maximum', 'minimum', 'statistical',
)

#: A plus-minus band is a value, not a True flag.
_BAND_KEYWORDS = ('plus_minus', 'plus', 'minus')


@dataclass(frozen=True)
class DimensionHint:
    """What the last ``.dimension`` on a face already says."""

    kind: str = ''
    has_basic: bool = False

    @property
    def suitable(self) -> bool:
        """True when Mark as basic can honestly write the flag."""
        return bool(self.kind) and not self.has_basic


def apply_placement(source: str, placement: BasicPlacement
                    ) -> 'SourceEdit | Refusal':
    """Write ``placement`` into ``source``, or say why it cannot be written."""
    if placement is None or not getattr(placement, 'face', ''):
        return Refusal(
            'No face to mark as basic.',
            'Right-click a named face and choose Mark as basic.')

    tree = _parse(source)
    if isinstance(tree, Refusal):
        return tree

    part = _part_name(tree)
    if part is None:
        return Refusal(
            'This file has no Part to mark a dimension on.',
            'Basic belongs in the part file — the one with '
            'part = Part(...) — not in an assembly.')

    sites = dimension_sites(tree, part, placement.face)
    if not sites:
        return Refusal(
            f'{placement.face} has no dimension to mark as basic.',
            'Declare a dimension first, then Mark as basic.')

    target = sites[-1]
    blocked = _blocking_flag(target.call)
    if blocked == 'basic':
        return Refusal(
            f'{placement.face} already has a basic dimension.',
            'A dimension holds one theoretically exact mark. Clear that '
            'basic first.')
    if blocked == 'band':
        return Refusal(
            f'{placement.face} already has a plus-minus band.',
            'Y14.5 §1.3.23 will not stack a theoretically exact '
            'box with a band. Clear that plus-minus first.')
    if blocked:
        return Refusal(
            f'{placement.face} already has a {blocked} dimension.',
            'Y14.5 will not stack basic with that form. '
            f'Clear that {blocked} first.')

    text = _insert_keyword(source, target.call, flag_text())
    if text == source:
        return Refusal(
            f'{placement.face} has no dimension call the editor can mark.',
            'Give that dimension its own top-level call, then '
            'Mark as basic.')
    return SourceEdit(
        text=text,
        call_line=getattr(target.call, 'lineno', 0) or 0,
        summary=f'Marked {placement.face} {placement.label}',
    )


def flag_text() -> str:
    """The keyword Wave 174 chrome authors on ``.dimension``."""
    return 'basic=True'


def last_dimension_hint(source: str, face: str) -> DimensionHint:
    """Kind / basic facts from the last ``.dimension`` on ``face``."""
    tree = _parse(source)
    if isinstance(tree, Refusal):
        return DimensionHint()
    part = _part_name(tree)
    if part is None:
        return DimensionHint()
    sites = dimension_sites(tree, part, face)
    if not sites:
        return DimensionHint()
    call = sites[-1].call
    return DimensionHint(
        kind=_kind_name(call),
        has_basic=_is_true_flag(call, 'basic'),
    )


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


def _kind_name(call) -> str:
    """``LINEAR`` / ``RADIAL`` / … from a kind node, else empty."""
    kind = _kind_node(call)
    if isinstance(kind, ast.Attribute):
        return kind.attr
    if isinstance(kind, ast.Constant) and isinstance(kind.value, str):
        return kind.value.upper()
    return ''


def _kind_node(call):
    """A ``kind=`` keyword, else the first positional kind.

    The first positional argument is often the nominal, so
    ``kind=`` wins when both are present — the same rule
    #961 used for TYP.
    """
    for keyword in getattr(call, 'keywords', ()):
        if keyword.arg == 'kind':
            return keyword.value
    args = getattr(call, 'args', ())
    if args:
        return args[0]
    return None


def _blocking_flag(call) -> str:
    """``basic`` / ``band`` / a stacked form, or ``''``."""
    if _is_true_flag(call, 'basic'):
        return 'basic'
    for name in _BAND_KEYWORDS:
        if _has_keyword(call, name):
            return 'band'
    for name in _BLOCKING_FLAGS:
        if _is_true_flag(call, name):
            return name
    return ''


def _has_keyword(call, name: str) -> bool:
    return any(keyword.arg == name for keyword in getattr(call, 'keywords', ()))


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
