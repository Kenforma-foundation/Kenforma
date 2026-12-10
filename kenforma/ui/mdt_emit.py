"""
kenforma.ui.mdt_emit
====================
Turn a :class:`~kenforma.ui.mdt_place.MovableDatumTargetPlacement`
into a diff in the ``.kenforma`` file.

No Qt. The viewport is an editor for the file, never a second
model, so a movable datum target the user marked on a face
ends as
``part.named_face('Box.top').datum_target(1, movable=True)``
in the source, or
``datum_target(2, area=6.0, movable=True)`` for a circular
area. Nothing is held in memory for the file to catch up
with.

Where the text goes
-------------------
Beside the last existing ``part.*`` feature call, or just after
``part = Part(...)`` when the file has none yet — the same seat
:mod:`kenforma.ui.dtt_emit` already uses. The selector is the
named face the pick named; the kernel resolves it late, so this
write does not need OpenCASCADE. A second ``datum_target`` on
the same face with the same index is refused — whether that
call is the #1023 fixed circle or an existing #1034 triangle.
The face must already carry ``as_datum`` (#833 / #756); this
chrome does not write the letter. Other furniture on that face
stays put: the movable target is a new call, not a competing
tolerance form, and not a rewrite of Mark as datum target's
fixed circle. It composes with ``as_datum``, a fixed
``datum_target`` at another index, ``.tolerance``,
``.dimension``, and the size / angle furniture #1034 already
sits beside.

What it refuses
---------------
Text surgery on a file we do not understand is how an editor eats
someone's work, so this module refuses rather than guesses:

- source that does not parse;
- no ``Part`` in the file;
- no face handle on the placement;
- a face that does not yet carry ``as_datum``;
- a face that already carries that index as a *fixed* target;
- a face that already carries that index as a *movable* target.

Every refusal names the fix, and nothing is written when one
fires. This chrome only writes the ``movable=True`` call
#1034 consumes. Invalid indexes and areas are refused on the
placement (one-based index; area omitted or positive
millimetres) before this module runs. A fixed target stays
``datum_target(index)`` — Mark as datum target authored that
circle; this row does not flip it.
"""

from __future__ import annotations

from kenforma.ui.dtt_emit import (
    datum_letter_on_face, declared_target_states, _area_literal,
)
from kenforma.ui.hole_emit import _last_part_line
from kenforma.ui.mdt_place import MovableDatumTargetPlacement
from kenforma.ui.picking import Refusal
from kenforma.ui.sketch_emit import SourceEdit, _parse, _part_name


def apply_placement(source: str, placement: MovableDatumTargetPlacement
                    ) -> 'SourceEdit | Refusal':
    """Write ``placement`` into ``source``, or say why it cannot be written."""
    if placement is None or not getattr(placement, 'face', ''):
        return Refusal(
            'No face to mark as a movable datum target.',
            'Right-click a named face and choose Mark as movable '
            'datum target.')

    tree = _parse(source)
    if isinstance(tree, Refusal):
        return tree

    part = _part_name(tree)
    if part is None:
        return Refusal(
            'This file has no Part to mark a movable datum target on.',
            'Movable datum targets belong in the part file — the one '
            'with part = Part(...) — not in an assembly.')

    letter = datum_letter_on_face(tree, part, placement.face)
    if not letter:
        return Refusal(
            f'{placement.face} is not a datum yet.',
            'Mark as datum first — Y14.5 §4.24 names a spot on a '
            'declared datum feature, not a free-floating triangle.')

    existing = dict(declared_target_states(tree, part, placement.face))
    if placement.index in existing:
        tag = f'{letter}{placement.index}'
        if existing[placement.index]:
            return Refusal(
                f'{placement.face} already has movable datum target '
                f'{tag}.',
                'A face holds one filled triangle per index. Clear '
                'that datum_target first, or use another index.')
        return Refusal(
            f'{placement.face} already has a fixed datum target '
            f'{tag}.',
            'Mark as datum target wrote the #1023 divided circle. '
            'This row authors the #1034 triangle, not a rewrite of '
            'that circle. Clear that datum_target first, or use '
            'another index.')

    after = _last_part_line(tree, part)
    if after <= 0:
        return Refusal(
            f'{part} = Part(...) was not found as a top-level assignment.',
            'Give the Part its own variable, then mark the movable '
            'datum target.')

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


def call_text(part: str, placement: MovableDatumTargetPlacement) -> str:
    """The ``part.named_face(...).datum_target(..., movable=True)`` call."""
    if placement.area is None:
        return (
            f'{part}.named_face({placement.face!r})'
            f'.datum_target({placement.index}, movable=True)'
        )
    return (
        f'{part}.named_face({placement.face!r})'
        f'.datum_target({placement.index}, '
        f'area={_area_literal(placement.area)}, movable=True)'
    )


def _summary_tag(letter: str, placement: MovableDatumTargetPlacement) -> str:
    prefix = letter if letter and letter != '?' else ''
    tag = f'{prefix}{placement.index}'
    if placement.area is None:
        return f'{tag} movable'
    return f'{tag} \u2300{placement.area:.3f} movable'
