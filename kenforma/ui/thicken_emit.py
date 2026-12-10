"""
kenforma.ui.thicken_emit
========================
Turn a :class:`~kenforma.ui.thicken_place.ThickenPlacement` into a
diff in the ``.kenforma`` file.
"""

from __future__ import annotations

import math

from kenforma.ui.dimension_drag import format_magnitude
from kenforma.ui.hole_emit import _last_part_line
from kenforma.ui.picking import Refusal
from kenforma.ui.sketch_emit import (
    SourceEdit,
    _ensure_length_unit,
    _parse,
    _part_name,
)
from kenforma.ui.thicken_place import ThickenPlacement
from kenforma.ui._source_rewrite import (
    convert_magnitude,
    display_length_unit,
    finish_candidate,
    quantity_text,
    refuse_nonfinite_lengths,
    safe_rewrite,
)


def apply_placement(source: str, placement: ThickenPlacement
                    ) -> 'SourceEdit | Refusal':
    """Write ``placement`` into ``source``, or say why it cannot be written."""
    return safe_rewrite(_apply_placement, source, placement)


def _apply_placement(source: str, placement: ThickenPlacement
                     ) -> 'SourceEdit | Refusal':
    original = source
    if placement is None or not getattr(placement, 'face', ''):
        return Refusal(
            'No face to thicken.',
            'Select a named face and choose Thicken…')

    try:
        thickness = float(placement.thickness)
    except (TypeError, ValueError):
        return Refusal(
            'Thicken needs a positive thickness.',
            'Type a finite positive thickness.')
    if not math.isfinite(thickness) or thickness <= 0.0:
        return Refusal(
            'Thicken needs a positive thickness.',
            'Type a finite positive thickness.')
    t2 = getattr(placement, 'thickness2', None)
    if t2 is not None:
        try:
            t2 = float(t2)
        except (TypeError, ValueError):
            return Refusal(
                'Thicken T2 needs a positive thickness.',
                'Type a finite positive thickness.')
        if not math.isfinite(t2) or t2 <= 0.0:
            return Refusal(
                'Thicken T2 needs a positive thickness.',
                'Type a finite positive thickness.')

    tree = _parse(source)
    if isinstance(tree, Refusal):
        return tree

    part = _part_name(tree)
    if part is None:
        return Refusal(
            'This file has no Part to add a thicken to.',
            'Thicken belongs in the part file — the one with '
            'part = Part(...) — not in an assembly.')

    entered_unit = display_length_unit(original)
    unit, source, tree = _ensure_length_unit(source, tree)
    converted = convert_magnitude(
        placement.thickness, entered_unit, unit, source=source)
    if isinstance(converted, Refusal):
        return converted
    t2 = getattr(placement, 'thickness2', None)
    converted_t2 = t2
    if t2 is not None:
        converted_t2 = convert_magnitude(
            t2, entered_unit, unit, source=source)
        if isinstance(converted_t2, Refusal):
            return converted_t2
    from dataclasses import replace
    placement = replace(
        placement, thickness=converted, thickness2=converted_t2)
    t2 = converted_t2
    overflow = refuse_nonfinite_lengths(
        (placement.thickness, unit),
        (t2, unit) if t2 is not None else (None, unit),
        include_sum=True,
        source=source,
    )
    if overflow is not None:
        return overflow
    after = _last_part_line(tree, part)
    if after <= 0:
        return Refusal(
            f'{part} = Part(...) was not found as a top-level assignment.',
            'Give the Part its own variable, then place the thicken.')

    block = call_text(part, placement, unit, source=source)
    if isinstance(block, Refusal):
        return block
    lines = source.split('\n')
    new = block.split('\n')
    if after > 0 and after <= len(lines) and lines[after - 1].strip():
        new = [''] + new
    out = lines[:after] + new + lines[after:]
    call_line = after + 1 + (1 if new and new[0] == '' else 0)
    text = '\n'.join(out)
    if source.endswith('\n') and not text.endswith('\n'):
        text += '\n'
    finished = finish_candidate(
        original, text, call_line=call_line,
        summary=(
            f"Placed thicken {format_magnitude(placement.thickness)} {unit} "
            f"on {placement.face}"
        ),
    )
    if isinstance(finished, Refusal):
        return finished
    return SourceEdit(
        text=finished.text,
        call_line=call_line,
        summary=finished.summary,
        base=original,
    )


def call_text(part: str, placement: ThickenPlacement, unit: str,
              *, source: str | None = None):
    """The ``part.thicken`` call the examples use."""
    thickness = quantity_text(placement.thickness, unit, source=source)
    if isinstance(thickness, Refusal):
        return thickness
    args = [
        f'{placement.face!r}',
        thickness,
    ]
    if placement.side != 'one':
        args.append(f'side={placement.side!r}')
    if placement.flip:
        args.append('flip=True')
    t2 = getattr(placement, 'thickness2', None)
    if (placement.side == 'both' and t2 is not None
            and float(t2) != float(placement.thickness)):
        t2_text = quantity_text(t2, unit, source=source)
        if isinstance(t2_text, Refusal):
            return t2_text
        args.append(f'thickness2={t2_text}')
    if getattr(placement, 'name', ''):
        args.append(f'name={placement.name!r}')
    return f'{part}.thicken({", ".join(args)})'
