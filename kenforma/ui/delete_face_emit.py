"""
kenforma.ui.delete_face_emit
============================
Turn a :class:`~kenforma.ui.delete_face_place.DeleteFacePlacement`
into a ``part.delete_face`` insertion.
"""

from __future__ import annotations

from kenforma.ui.delete_face_place import DeleteFacePlacement
from kenforma.ui.hole_emit import _last_part_line
from kenforma.ui.picking import Refusal
from kenforma.ui.sketch_emit import (
    SourceEdit,
    _parse,
    _part_name,
)


def apply_placement(source: str, placement: DeleteFacePlacement
                    ) -> 'SourceEdit | Refusal':
    """Write ``placement`` into ``source``, or say why it cannot be written."""
    if placement is None or not getattr(placement, 'face', ''):
        return Refusal(
            'No face to delete.',
            'Select a named face and choose Delete Face…')

    tree = _parse(source)
    if isinstance(tree, Refusal):
        return tree

    part = _part_name(tree)
    if part is None:
        return Refusal(
            'This file has no Part to add a delete face to.',
            'Delete face belongs in the part file — the one with '
            'part = Part(...) — not in an assembly.')

    after = _last_part_line(tree, part)
    if after <= 0:
        return Refusal(
            f'{part} = Part(...) was not found as a top-level assignment.',
            'Give the Part its own variable, then place the delete.')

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
    return SourceEdit(
        text=text,
        call_line=call_line,
        summary=f"Placed delete face on {placement.face}",
    )


def call_text(part: str, placement: DeleteFacePlacement) -> str:
    """The ``part.delete_face`` call the examples use."""
    args = [f'{placement.face!r}']
    if getattr(placement, 'name', ''):
        args.append(f'name={placement.name!r}')
    return f'{part}.delete_face({", ".join(args)})'
