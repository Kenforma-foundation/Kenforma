"""
kenforma.ui.draft_emit
======================
Turn a :class:`~kenforma.ui.draft_place.DraftPlacement` into a
diff in the ``.kenforma`` file.

No Qt. The viewport is an editor for the file, never a second
model, so a draft the user placed on a face ends as
``part.draft(...)`` in the source. Nothing is held in memory for
the file to catch up with.

Where the text goes
-------------------
Beside the last existing ``part.*`` feature call, or just after
``part = Part(...)`` when the file has none yet — the same seat
:mod:`kenforma.ui.hole_emit` already uses. The selector is the
named face the pick named; the kernel resolves it late, so this
write does not need OpenCASCADE.

What it refuses
---------------
Text surgery on a file we do not understand is how an editor eats
someone's work, so this module refuses rather than guesses:

- source that does not parse;
- no ``Part`` in the file;
- no face handle on the placement.

Every refusal names the fix, and nothing is written when one
fires. ``name=`` is left off: the kernel auto-names ``Draft1``,
and Edit Feature pins the name when it rewrites. ``direction=``
is left off when it is the kernel default ``+Z``.
"""

from __future__ import annotations

import ast
import math
from dataclasses import replace

from kenforma.ui.draft_place import DraftPlacement
from kenforma.ui.hole_emit import _last_part_line
from kenforma.ui.picking import Refusal
from kenforma.ui.sketch_emit import (
    SourceEdit,
    _ensure_angle_unit,
    _parse,
    _part_name,
)
from kenforma.ui._source_rewrite import (
    convert_magnitude,
    display_angle_unit,
    finish_candidate,
    parse_quantity_node,
    quantity_text,
    resolve_unit_kind,
    safe_rewrite,
)

DRAFT_ANGLE_RANGE = 'Draft angle is out of range.'
DRAFT_ANGLE_RANGE_FIX = 'Draft angle must be inside ±90 degrees.'


def apply_placement(source: str, placement: DraftPlacement
                    ) -> 'SourceEdit | Refusal':
    """Write ``placement`` into ``source``, or say why it cannot be written."""
    return safe_rewrite(_apply_placement, source, placement)


def _apply_placement(source: str, placement: DraftPlacement
                     ) -> 'SourceEdit | Refusal':
    original = source
    if placement is None or not getattr(placement, 'face', ''):
        return Refusal(
            'No face to draft.',
            'Right-click a named face and choose Draft this face.')

    tree = _parse(source)
    if isinstance(tree, Refusal):
        return tree

    part = _part_name(tree)
    if part is None:
        return Refusal(
            'This file has no Part to add a draft to.',
            'Draft belongs in the part file — the one with '
            'part = Part(...) — not in an assembly.')

    entered_unit = (
        getattr(placement, 'angle_unit', '') or display_angle_unit(original)
    )
    unit, source, tree = _ensure_angle_unit(source, tree)
    converted = convert_magnitude(
        placement.angle, entered_unit, unit, source=source)
    if isinstance(converted, Refusal):
        return converted
    placement = replace(placement, angle=converted)
    after = _last_part_line(tree, part)
    if after <= 0:
        return Refusal(
            f'{part} = Part(...) was not found as a top-level assignment.',
            'Give the Part its own variable, then place the draft.')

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
            f"Placed draft {placement.angle} {unit} "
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


def call_text(part: str, placement: DraftPlacement, unit: str,
              *, source: str | None = None):
    """The ``part.draft`` call the examples use."""
    fragment = quantity_text(placement.angle, unit, source=source)
    if isinstance(fragment, Refusal):
        return fragment
    emitted = _emitted_angle_magnitude(fragment, unit)
    if (emitted is None or emitted == 0.0
            or _angle_out_of_range(emitted, unit, source=source)):
        return Refusal(DRAFT_ANGLE_RANGE, DRAFT_ANGLE_RANGE_FIX)
    args = [
        f'{placement.face!r}',
        fragment,
    ]
    if placement.writes_direction:
        args.append(f'direction={placement.direction!r}')
    if getattr(placement, 'name', ''):
        args.append(f'name={placement.name!r}')
    return f'{part}.draft({", ".join(args)})'


def _emitted_angle_magnitude(fragment: str, unit: str):
    try:
        tree = ast.parse(fragment, mode='eval')
    except SyntaxError:
        return None
    parsed = parse_quantity_node(tree.body)
    if parsed is None or isinstance(parsed, Refusal):
        return None
    return float(parsed['magnitude'])


def _angle_out_of_range(angle: float, unit: str, *,
                        source: str | None = None) -> bool:
    deg = convert_magnitude(angle, unit, 'degree', source=source)
    if not isinstance(deg, Refusal):
        return abs(float(deg)) >= 90.0
    kind = resolve_unit_kind(unit, source) or unit
    if kind in ('radian', 'rad'):
        return abs(float(angle)) >= math.pi / 2.0
    return abs(float(angle)) >= 90.0
