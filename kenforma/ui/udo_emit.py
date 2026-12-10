"""
kenforma.ui.udo_emit
====================
Turn a :class:`~kenforma.ui.udo_place.UnequallyDisposedOffsetPlacement`
into a diff in the ``.kenforma`` file.

No Qt. The viewport is an editor for the file, never a second
model, so an unequally-disposed offset the user marked on a
face ends as
``part.named_face('Boss1.top').dimension(..., unequally_disposed_offset=0.1 * mm)``
in the source. Nothing is held in memory for the file to catch
up with.

Where the text goes
-------------------
Onto the last top-level ``.dimension`` that names that face —
the examples' form, and the one Wave 171 drawings consume.
The selector is the named face the pick named; the kernel
resolves it late, so this write does not need OpenCASCADE.
A second ``unequally_disposed_offset`` on the same call is
refused — the overlay already letters one amount after
``Ⓤ``. A kind that is not a size or angle is refused
(Y14.5 letters the amount on ``LINEAR`` / ``RADIAL`` /
``DIAMETER`` / ``DIAMETRAL`` / ``ANGULAR``; a location
stack or a hole callout is not this note). Other furniture
on that call stays put: the leftover is the amount after
``Ⓤ``, not a competing tolerance form. A glyph-only
``unequally_disposed=True`` (#1074) on the same call
composes — that is the leftover this chrome writes.

What it refuses
---------------
Text surgery on a file we do not understand is how an editor eats
someone's work, so this module refuses rather than guesses:

- source that does not parse;
- no ``Part`` in the file;
- no face handle on the placement;
- no ``.dimension`` on that face yet;
- a call that already carries ``unequally_disposed_offset``;
- a call whose kind is not ``LINEAR``, ``RADIAL``,
  ``DIAMETER``, ``DIAMETRAL``, or ``ANGULAR``.

Every refusal names the fix, and nothing is written when one
fires. This chrome only writes the offset amount D7 #1082
letters. Not a redo of #1074 bool-only. Not a redo of
#1148 Mark as limit. A missing face is refused on the
placement before this module runs.
"""

from __future__ import annotations

import ast
from dataclasses import dataclass

from kenforma.ui.picking import Refusal
from kenforma.ui.sketch_emit import SourceEdit, _parse, _part_name
from kenforma.ui.udo_place import (
    DEFAULT_OFFSET, UnequallyDisposedOffsetPlacement,
)


#: Y14.5 unequally disposed profile — amount after ``Ⓤ``
#: on a size or angle. A location stack or a hole
#: callout is not this note.
_UNEQUALLY_DISPOSED_KINDS = frozenset({
    'LINEAR',
    'RADIAL',
    'DIAMETER',
    'DIAMETRAL',
    'ANGULAR',
})


@dataclass(frozen=True)
class DimensionHint:
    """What the last ``.dimension`` on a face already says."""

    kind: str = ''
    has_unequally_disposed_offset: bool = False

    @property
    def is_size_or_angle(self) -> bool:
        """True when the kind is a size or an angle."""
        return self.kind in _UNEQUALLY_DISPOSED_KINDS

    @property
    def suitable(self) -> bool:
        """True when Mark as unequally disposed offset can write."""
        return self.is_size_or_angle and not self.has_unequally_disposed_offset


def apply_placement(source: str, placement: UnequallyDisposedOffsetPlacement
                    ) -> 'SourceEdit | Refusal':
    """Write ``placement`` into ``source``, or say why it cannot be written."""
    if placement is None or not getattr(placement, 'face', ''):
        return Refusal(
            'No face to mark as unequally disposed offset.',
            'Right-click a named face and choose Mark as '
            'unequally disposed offset.')

    tree = _parse(source)
    if isinstance(tree, Refusal):
        return tree

    part = _part_name(tree)
    if part is None:
        return Refusal(
            'This file has no Part to mark a dimension on.',
            'Unequally disposed offset belongs in the part file — '
            'the one with part = Part(...) — not in an assembly.')

    sites = dimension_sites(tree, part, placement.face)
    if not sites:
        return Refusal(
            f'{placement.face} has no dimension to mark as '
            'unequally disposed offset.',
            'Declare a size or angle first, then '
            'Mark as unequally disposed offset.')

    target = sites[-1]
    if _is_present_value(target.call, 'unequally_disposed_offset'):
        return Refusal(
            f'{placement.face} already has an unequally-disposed '
            'offset.',
            'A dimension holds one amount after Ⓤ. Clear that '
            'unequally_disposed_offset= first.')
    if not _is_unequally_disposed_kind(target.call):
        kind_name = _kind_name(target.call)
        if kind_name:
            return Refusal(
                f'{placement.face} has a {kind_name.lower()} dimension.',
                'Y14.5 letters the amount after Ⓤ on a size or '
                'angle — pick a linear, radial, diameter, '
                'diametral, or angular size, not a '
                f'{kind_name.lower()}.')
        return Refusal(
            f'{placement.face} has no size or angle to mark as '
            'unequally disposed offset.',
            'Y14.5 letters the amount after Ⓤ on a size or '
            'angle. Declare a linear, radial, diameter, '
            'diametral, or angular size first.')

    text = _insert_keyword(
        source, target.call, flag_text(placement.offset))
    if text == source:
        return Refusal(
            f'{placement.face} has no dimension call the editor can mark.',
            'Give that dimension its own top-level call, then '
            'Mark as unequally disposed offset.')
    return SourceEdit(
        text=text,
        call_line=getattr(target.call, 'lineno', 0) or 0,
        summary=f'Marked {placement.face} {placement.label}',
    )


def flag_text(offset: float = DEFAULT_OFFSET) -> str:
    """The keyword Wave 171 drawings consume."""
    return f'unequally_disposed_offset={float(offset):g} * mm'


def last_dimension_hint(source: str, face: str) -> DimensionHint:
    """Kind / offset facts from the last ``.dimension`` on ``face``."""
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
        has_unequally_disposed_offset=_is_present_value(
            call, 'unequally_disposed_offset'),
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


def _is_unequally_disposed_kind(call) -> bool:
    """True when the call's kind is a size or an angle."""
    return _kind_name(call) in _UNEQUALLY_DISPOSED_KINDS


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
