"""
kenforma.ui.tolerance_emit
==========================
Turn a :class:`~kenforma.ui.tolerance_place.TolerancePlacement` into
a diff in the ``.kenforma`` file.

No Qt. The viewport is an editor for the file, never a second
model, so a tolerance the user declared on a face ends as
``part.named_face('Box.top').tolerance(...)`` in the source.
Nothing is held in memory for the file to catch up with.

Where the text goes
-------------------
Beside the last existing ``part.*`` feature call, or just after
``part = Part(...)`` when the file has none yet — the same seat
:mod:`kenforma.ui.hole_emit` already uses. Annotation imports
merge into the existing
``from kenforma.drawing.annotation import`` the way
:mod:`kenforma.ui.suggest_insert` already does. The selector is
the named face the pick named; the kernel resolves it late, so
this write does not need OpenCASCADE.

What it refuses
---------------
Text surgery on a file we do not understand is how an editor eats
someone's work, so this module refuses rather than guesses:

- source that does not parse;
- no ``Part`` in the file;
- no face handle on the placement;
- the same characteristic already declared on that face.

Every refusal names the fix, and nothing is written when one
fires. ``modifier=`` stays off: RFS is the kernel default.
"""

from __future__ import annotations

import ast

from kenforma.ui.dimension_drag import format_magnitude
from kenforma.ui.hole_emit import _last_part_line
from kenforma.ui.picking import Refusal
from kenforma.ui.sketch_emit import SourceEdit, _parse, _part_name
from kenforma.ui.tolerance_place import TolerancePlacement


def apply_placement(source: str, placement: TolerancePlacement
                    ) -> 'SourceEdit | Refusal':
    """Write ``placement`` into ``source``, or say why it cannot be written."""
    if placement is None or not getattr(placement, 'face', ''):
        return Refusal(
            'No face to declare a tolerance on.',
            'Right-click a named face and choose Declare tolerance.')

    tree = _parse(source)
    if isinstance(tree, Refusal):
        return tree

    part = _part_name(tree)
    if part is None:
        return Refusal(
            'This file has no Part to add a tolerance to.',
            'Tolerances belong in the part file — the one with '
            'part = Part(...) — not in an assembly.')

    existing = declared_tolerances(tree, part)
    pair = (placement.face, placement.characteristic)
    if pair in existing:
        return Refusal(
            f'{placement.face} already carries {placement.characteristic}.',
            'A face holds one of each characteristic. '
            'Clear that tolerance first.')

    from kenforma.ui.suggest_insert import _ensure_imports

    names = ['Characteristic', 'ToleranceZone']
    source, tree, _line, _summary = _ensure_imports(source, tree, names)
    if not hasattr(tree, 'body'):
        return Refusal(
            'Adding the annotation import left the file unreadable.',
            'Fix the import block, then declare the tolerance.')

    after = _last_part_line(tree, part)
    if after <= 0:
        return Refusal(
            f'{part} = Part(...) was not found as a top-level assignment.',
            'Give the Part its own variable, then declare the tolerance.')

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
        summary=(
            f'Placed {placement.characteristic} on {placement.face}'),
    )


def call_text(part: str, placement: TolerancePlacement) -> str:
    """The ``part.named_face(...).tolerance`` call the examples use."""
    zone = f'ToleranceZone({format_magnitude(placement.zone)}'
    if placement.diametral:
        zone += ', diametral=True'
    zone += ')'
    lines = [
        f'{part}.named_face({placement.face!r}).tolerance(',
        f'    Characteristic.{placement.characteristic},',
        f'    {zone},',
    ]
    if placement.datums:
        letters = ', '.join(repr(letter) for letter in placement.datums)
        lines.append(f'    datums=({letters}),')
    lines.append(')')
    return '\n'.join(lines)


def declared_tolerances(tree, part: str) -> set[tuple[str, str]]:
    """``{(face, CHARACTERISTIC)}`` from top-level ``.tolerance`` calls."""
    found: set[tuple[str, str]] = set()
    for node in getattr(tree, 'body', ()):
        call = _expr_call(node)
        parsed = _tolerance_pair(call, part)
        if parsed is None:
            continue
        found.add(parsed)
    return found


def _expr_call(node):
    if isinstance(node, ast.Expr) and isinstance(node.value, ast.Call):
        return node.value
    if isinstance(node, ast.Assign) and isinstance(node.value, ast.Call):
        return node.value
    return None


def _tolerance_pair(call, part: str):
    """``('Box.top', 'FLATNESS')`` from the examples' form."""
    if not isinstance(call, ast.Call):
        return None
    func = call.func
    if not (isinstance(func, ast.Attribute) and func.attr == 'tolerance'):
        return None
    inner = func.value
    if not isinstance(inner, ast.Call):
        return None
    named = inner.func
    if not (isinstance(named, ast.Attribute) and named.attr == 'named_face'):
        return None
    if not (isinstance(named.value, ast.Name) and named.value.id == part):
        return None
    if not inner.args or not call.args:
        return None
    face = _const_str(inner.args[0])
    characteristic = _characteristic_name(call.args[0])
    if not face or not characteristic:
        return None
    return face, characteristic


def _characteristic_name(node) -> str:
    if (isinstance(node, ast.Attribute)
            and isinstance(node.value, ast.Name)
            and node.value.id == 'Characteristic'):
        return str(node.attr).upper()
    return ''


def _const_str(node) -> str:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    return ''
