"""The command-palette insert for an angled datum plane.

No Qt. The row writes ``plane_through_axis`` into the part file.
It does not open a form. The part name, the angle unit, and the
insertion line are the same ones shell and draft already use.
"""

from __future__ import annotations

import ast
import re

from kenforma.ui.hole_emit import _last_part_line
from kenforma.ui.picking import Refusal
from kenforma.ui.sketch_emit import (
    SourceEdit,
    _ensure_angle_unit,
    _parse,
    _part_name,
)


#: The call a blank part file receives: 30 in the file's angle unit,
#: first free ``Datum_N``.
DATUM_ANGLE = 30

#: Status-bar sentence when the buffer is an assembly or has no Part.
#: GD&T already owns ``Datums belong on a part…``.
PART_REFUSAL = (
    'Datum planes belong on a part. Open the part, then place one.'
)

_DATUM_NAME = re.compile(r'^Datum_([1-9]\d*)$')

#: Spec item 11's call on a part that already says ``degree``.
DATUM_PLANE_LINE = (
    "part.plane_through_axis(part.axis.Z, 30 * degree, name='Datum_1')"
)


def datum_plane_source_line(
    part: str = 'part', unit: str = 'degree', name: str = 'Datum_1',
) -> str:
    """One ``plane_through_axis`` call."""
    return (
        f'{part}.plane_through_axis({part}.axis.Z, {DATUM_ANGLE} * {unit}, '
        f'name={name!r})'
    )


def insert_datum_plane_line(source: str) -> 'SourceEdit | Refusal':
    """Insert the next datum plane, or say why the file is untouched."""
    tree = _parse(source or '')
    if isinstance(tree, Refusal):
        return tree

    part = _part_name(tree)
    if part is None:
        return Refusal(PART_REFUSAL)

    unit, source, tree = _ensure_angle_unit(source, tree)
    after = _last_part_line(tree, part)
    if after <= 0:
        return Refusal(
            f'{part} = Part(...) was not found as a top-level assignment.',
            'Give the Part its own variable, then place the datum plane.')

    name = _next_datum_name(tree)
    block = datum_plane_source_line(part, unit, name)
    lines = source.split('\n')
    new = [block]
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
        summary=f'Placed datum plane {name}',
    )


def _next_datum_name(tree) -> str:
    """Smallest ``Datum_N`` the file does not already use. First is 1."""
    taken: set[int] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.keyword) and node.arg == 'name':
            _take(taken, _constant_str(node.value))
        elif isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store):
            _take(taken, node.id)
    number = 1
    while number in taken:
        number += 1
    return f'Datum_{number}'


def _constant_str(node) -> str:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    return ''


def _take(taken: set[int], text: str) -> None:
    match = _DATUM_NAME.match(text or '')
    if match:
        taken.add(int(match.group(1)))
