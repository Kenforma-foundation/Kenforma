"""
kenforma.ui.dtt_emit
====================
Turn a :class:`~kenforma.ui.dtt_place.DatumTargetPlacement`
into a diff in the ``.kenforma`` file.

No Qt. The viewport is an editor for the file, never a second
model, so a datum target the user marked on a face ends as
``part.named_face('Box.top').datum_target(1)`` in the source,
or ``datum_target(2, area=6.0)`` for a circular area. Nothing
is held in memory for the file to catch up with.

Where the text goes
-------------------
Beside the last existing ``part.*`` feature call, or just after
``part = Part(...)`` when the file has none yet — the same seat
:mod:`kenforma.ui.datum_emit` already uses. The selector is the
named face the pick named; the kernel resolves it late, so this
write does not need OpenCASCADE. A second ``datum_target`` on
the same face with the same index is refused — the overlay
already paints one divided circle at that index. The face must
already carry ``as_datum`` (#833 / #756); this chrome does not
write the letter. Other furniture on that face stays put: the
target is a new call, not a competing tolerance form. It
composes with ``as_datum``, ``.tolerance``, ``.dimension``,
and the size / angle furniture #1023 already sits beside
(``between=True``, ``between_from`` / ``between_to``,
``continuous_feature=True``, ``all_around=True``,
``all_over=True``, and the rest).

What it refuses
---------------
Text surgery on a file we do not understand is how an editor eats
someone's work, so this module refuses rather than guesses:

- source that does not parse;
- no ``Part`` in the file;
- no face handle on the placement;
- a face that does not yet carry ``as_datum``;
- a face that already carries that index.

Every refusal names the fix, and nothing is written when one
fires. This chrome only writes the ``datum_target`` call
#1023 consumes. Invalid indexes and areas are refused on the
placement (one-based index; area omitted or positive
millimetres) before this module runs.
"""

from __future__ import annotations

import ast

from kenforma.ui.dtt_place import DatumTargetPlacement
from kenforma.ui.hole_emit import _last_part_line
from kenforma.ui.picking import Refusal
from kenforma.ui.sketch_emit import SourceEdit, _parse, _part_name


def apply_placement(source: str, placement: DatumTargetPlacement
                    ) -> 'SourceEdit | Refusal':
    """Write ``placement`` into ``source``, or say why it cannot be written."""
    if placement is None or not getattr(placement, 'face', ''):
        return Refusal(
            'No face to mark as a datum target.',
            'Right-click a named face and choose Mark as datum target.')

    tree = _parse(source)
    if isinstance(tree, Refusal):
        return tree

    part = _part_name(tree)
    if part is None:
        return Refusal(
            'This file has no Part to mark a datum target on.',
            'Datum targets belong in the part file — the one with '
            'part = Part(...) — not in an assembly.')

    letter = datum_letter_on_face(tree, part, placement.face)
    if not letter:
        return Refusal(
            f'{placement.face} is not a datum yet.',
            'Mark as datum first — Y14.5 §4.24 names a spot on a '
            'declared datum feature, not a free-floating circle.')

    existing = declared_target_indexes(tree, part, placement.face)
    if placement.index in existing:
        return Refusal(
            f'{placement.face} already has datum target '
            f'{letter}{placement.index}.',
            'A face holds one divided circle per index. Clear '
            'that datum_target first, or use another index.')

    after = _last_part_line(tree, part)
    if after <= 0:
        return Refusal(
            f'{part} = Part(...) was not found as a top-level assignment.',
            'Give the Part its own variable, then mark the datum target.')

    block = call_text(part, placement)
    lines = source.split('\n')
    new = block.split('\n')
    if after > 0 and after <= len(lines) and lines[after - 1].strip():
        new = [''] + new
    out = lines[:after] + new + lines[after:]
    call_line = after + 1 + (1 if new and new[0] == '' else 0)
    text = '\n'.join(out)
    if source.endswith('\n') and not text.endswith('\n'):
        text += '\n'
    tag = _summary_tag(letter, placement)
    return SourceEdit(
        text=text,
        call_line=call_line,
        summary=f'Marked {placement.face} {tag}',
    )


def call_text(part: str, placement: DatumTargetPlacement) -> str:
    """The ``part.named_face(...).datum_target`` call the examples use."""
    if placement.area is None:
        return (
            f'{part}.named_face({placement.face!r})'
            f'.datum_target({placement.index})'
        )
    return (
        f'{part}.named_face({placement.face!r})'
        f'.datum_target({placement.index}, '
        f'area={_area_literal(placement.area)})'
    )


def datum_letter_on_face(tree, part: str, face: str) -> str:
    """The ``as_datum`` letter on ``face``, or empty when none is declared."""
    face = (face or '').strip()
    if not face:
        return ''
    for node in getattr(tree, 'body', ()):
        call = _expr_call(node)
        ident, chain = _named_face_chain(call, part)
        if ident != face:
            continue
        for attr, item in chain:
            if attr != 'as_datum':
                continue
            letter = _const_str(item.args[0]) if item.args else ''
            if letter:
                return letter.upper()
            return '?'
    return ''


def declared_target_indexes(tree, part: str, face: str) -> tuple[int, ...]:
    """One-based indexes already written on ``face``."""
    return tuple(index for index, _movable in declared_target_states(
        tree, part, face))


def declared_target_states(tree, part: str, face: str
                           ) -> tuple[tuple[int, bool], ...]:
    """``((index, movable), ...)`` already written on ``face``.

    ``movable`` follows the ``movable=`` keyword #1034 consumes.
    A call with no keyword, or ``movable=False``, is the #1023
    fixed circle. Mark as movable datum target uses this to
    refuse a second triangle, and to keep a fixed target as
    the divided circle rather than silently flipping it.
    """
    face = (face or '').strip()
    found: list[tuple[int, bool]] = []
    for node in getattr(tree, 'body', ()):
        call = _expr_call(node)
        ident, chain = _named_face_chain(call, part)
        if ident != face:
            continue
        for attr, item in chain:
            if attr != 'datum_target':
                continue
            index = _target_index(item)
            if index is not None:
                found.append((index, _target_movable(item)))
    return tuple(found)


def used_indexes(source: str, face: str) -> tuple[int, ...]:
    """Indexes already declared on ``face``, or empty when it will not parse."""
    tree = _parse(source)
    if isinstance(tree, Refusal):
        return ()
    part = _part_name(tree)
    if part is None:
        return ()
    return declared_target_indexes(tree, part, face)


def _summary_tag(letter: str, placement: DatumTargetPlacement) -> str:
    prefix = letter if letter and letter != '?' else ''
    tag = f'{prefix}{placement.index}'
    if placement.area is None:
        return tag
    return f'{tag} \u2300{placement.area:.3f}'


def _area_literal(area: float) -> str:
    """``6.0`` — the form #1023's examples write."""
    text = f'{float(area):.3f}'.rstrip('0').rstrip('.')
    if '.' not in text:
        return f'{text}.0'
    return text


def _expr_call(node):
    if isinstance(node, ast.Expr) and isinstance(node.value, ast.Call):
        return node.value
    if isinstance(node, ast.Assign) and isinstance(node.value, ast.Call):
        return node.value
    return None


def _named_face_chain(call, part: str):
    """``('Box.top', [(attr, Call), ...])`` from a named-face chain."""
    if not isinstance(call, ast.Call):
        return '', ()
    chain = []
    node = call
    while isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
        chain.append((node.func.attr, node))
        if node.func.attr == 'named_face':
            owner = node.func.value
            if isinstance(owner, ast.Name) and owner.id == part:
                face = _const_str(node.args[0]) if node.args else ''
                return face, tuple(chain)
            return '', ()
        node = node.func.value
    return '', ()


def _target_index(call) -> 'int | None':
    """One-based index from a ``datum_target`` call, else None."""
    for keyword in getattr(call, 'keywords', ()):
        if keyword.arg == 'index':
            return _const_int(keyword.value)
    args = getattr(call, 'args', ())
    if args:
        return _const_int(args[0])
    return 1


def _target_movable(call) -> bool:
    """True when the call writes ``movable=True`` (#1034 triangle)."""
    for keyword in getattr(call, 'keywords', ()):
        if keyword.arg != 'movable':
            continue
        value = keyword.value
        if isinstance(value, ast.Constant) and value.value is False:
            return False
        return True
    return False


def _const_int(node) -> 'int | None':
    if (isinstance(node, ast.Constant)
            and isinstance(node.value, int)
            and not isinstance(node.value, bool)):
        return node.value
    return None


def _const_str(node) -> str:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    return ''
