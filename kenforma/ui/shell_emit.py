"""
kenforma.ui.shell_emit
======================
Turn a :class:`~kenforma.ui.shell_place.ShellPlacement` into a
diff in the ``.kenforma`` file.

No Qt. The viewport is an editor for the file, never a second
model, so a shell the user placed on a face ends as
``part.shell(...)`` in the source. Nothing is held in memory for
the file to catch up with.

Where the text goes
-------------------
Beside the last existing ``part.*`` feature call, or just after
``part = Part(...)`` when the file has none yet — the same seat
:mod:`kenforma.ui.hole_emit` already uses. The opening is the
named face the pick named; the kernel resolves it late, so this
write does not need OpenCASCADE.

What it refuses
---------------
Text surgery on a file we do not understand is how an editor eats
someone's work, so this module refuses rather than guesses:

- source that does not parse;
- no ``Part`` in the file.

Every refusal names the fix, and nothing is written when one
fires. ``name=`` is left off: the kernel auto-names ``Skin1``,
and Edit Feature pins the name when it rewrites. Empty
``openings`` and empty ``face_thickness`` are omitted.
"""

from __future__ import annotations

from kenforma.ui.dimension_drag import format_magnitude
from kenforma.ui.hole_emit import _last_part_line, replacement_span
from kenforma.ui.picking import Refusal
from kenforma.ui.shell_place import ShellPlacement
from kenforma.ui.sketch_emit import (
    SourceEdit,
    _ensure_length_unit,
    _parse,
    _part_name,
)
from kenforma.ui._source_rewrite import (
    convert_magnitude,
    display_length_unit,
    finish_candidate,
    quantity_text,
    refuse_nonfinite_lengths,
    safe_rewrite,
)


def apply_placement(source: str, placement: ShellPlacement
                    ) -> 'SourceEdit | Refusal':
    """Write ``placement`` into ``source``, or say why it cannot be written."""
    return safe_rewrite(_apply_placement, source, placement)


def _apply_placement(source: str, placement: ShellPlacement
                     ) -> 'SourceEdit | Refusal':
    original = source
    if placement is None:
        return Refusal(
            'No shell to write.',
            'Choose Shell… and pick the faces to open, or cancel.')

    tree = _parse(source)
    if isinstance(tree, Refusal):
        return tree

    part = _part_name(tree)
    if part is None:
        return Refusal(
            'This file has no Part to add a shell to.',
            'A shell belongs in the part file — the one with '
            'part = Part(...) — not in an assembly.')

    entered_unit = display_length_unit(original)
    unit, source, tree = _ensure_length_unit(source, tree)
    converted = convert_magnitude(
        placement.thickness, entered_unit, unit, source=source)
    if isinstance(converted, Refusal):
        return converted
    from dataclasses import replace
    placement = replace(placement, thickness=converted)
    overflow = refuse_nonfinite_lengths(
        (placement.thickness, unit), source=source)
    if overflow is not None:
        return overflow
    after = _last_part_line(tree, part)
    if after <= 0:
        return Refusal(
            f'{part} = Part(...) was not found as a top-level assignment.',
            'Give the Part its own variable, then place the shell.')

    try:
        block = call_text(part, placement, unit, source=source)
    except ValueError as exc:
        return Refusal(
            str(exc),
            'Use mm, inch, or meter for a face override.')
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
    openings = tuple(getattr(placement, 'openings', ()) or ())
    if openings:
        opened = f" opening {', '.join(openings)}"
    else:
        opened = ' (closed)'
    finished = finish_candidate(
        original, text, call_line=call_line,
        summary=(
            f"Placed shell {format_magnitude(placement.thickness)} {unit}"
            f"{opened}"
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


def call_text(part: str, placement: ShellPlacement, unit: str,
              *, source: str | None = None):
    """The ``part.shell`` call the examples use."""
    from kenforma.ui.feature_edit import (
        _format_face_thickness, _format_openings,
    )

    thickness = quantity_text(placement.thickness, unit, source=source)
    if isinstance(thickness, Refusal):
        return thickness
    args = [thickness]
    openings = tuple(getattr(placement, 'openings', ()) or ())
    if openings:
        args.append(f'openings={_format_openings(openings)}')
    overrides = tuple(getattr(placement, 'face_thickness', ()) or ())
    if overrides:
        args.append(
            f'face_thickness={_format_face_thickness(overrides, unit)}')
    named = ''
    if getattr(placement, 'name', ''):
        named = f', name={placement.name!r}'
    return f'{part}.shell({", ".join(args)}{named})'


__all__ = ('apply_placement', 'call_text', 'replacement_span')
