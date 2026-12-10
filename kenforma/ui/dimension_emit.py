"""
kenforma.ui.dimension_emit
==========================
Turn a :class:`~kenforma.ui.dimension_place.DimensionPlacement` into
a diff in the ``.kenforma`` file.

No Qt. The viewport is an editor for the file, never a second
model, so a dimension the user declared on a face ends as
``part.named_face('Box.top').dimension(...)`` in the source.
Nothing is held in memory for the file to catch up with.

Where the text goes
-------------------
Beside the last existing ``part.*`` feature call, or just after
``part = Part(...)`` when the file has none yet — the same seat
:mod:`kenforma.ui.hole_emit` already uses. ``DimensionKind`` is
imported from ``kenforma.geometry.dimension``; the length (or
angle) unit is the one the file already uses. The selector is the
named face the pick named; the kernel resolves it late, so this
write does not need OpenCASCADE.

What it refuses
---------------
Text surgery on a file we do not understand is how an editor eats
someone's work, so this module refuses rather than guesses:

- source that does not parse;
- no ``Part`` in the file;
- no face handle on the placement;
- the same kind already declared on that face set.

Every refusal names the fix, and nothing is written when one
fires. Asymmetric ``plus=`` / ``minus=`` stay off: the chrome
writes the bilateral ``plus_minus=`` the examples lead with.
"""

from __future__ import annotations

import ast

from kenforma.ui.dimension_drag import format_magnitude
from kenforma.ui.dimension_place import DimensionPlacement
from kenforma.ui.hole_emit import _last_part_line
from kenforma.ui.picking import Refusal
from kenforma.ui.sketch_emit import (
    SourceEdit,
    _ensure_angle_unit,
    _ensure_length_unit,
    _imported_names,
    _last_import_line,
    _parse,
    _part_name,
)


def apply_placement(source: str, placement: DimensionPlacement
                    ) -> 'SourceEdit | Refusal':
    """Write ``placement`` into ``source``, or say why it cannot be written."""
    if placement is None or not getattr(placement, 'face', ''):
        return Refusal(
            'No face to declare a dimension on.',
            'Right-click a named face and choose Declare dimension.')

    tree = _parse(source)
    if isinstance(tree, Refusal):
        return tree

    part = _part_name(tree)
    if part is None:
        return Refusal(
            'This file has no Part to add a dimension to.',
            'Dimensions belong in the part file — the one with '
            'part = Part(...) — not in an assembly.')

    existing = declared_dimensions(tree, part)
    key = (placement.kind, placement.face_key)
    if key in existing:
        faces = '–'.join(sorted(placement.face_key))
        return Refusal(
            f'{placement.kind} is already declared on {faces}.',
            'Two of one kind on the same faces are two requirements. '
            'Clear that dimension first.')

    source, tree = _ensure_dimension_kind_import(source, tree)
    if not hasattr(tree, 'body'):
        return Refusal(
            'Adding the DimensionKind import left the file unreadable.',
            'Fix the import block, then declare the dimension.')

    if placement.is_angular:
        unit, source, tree = _ensure_angle_unit(source, tree)
    else:
        unit, source, tree = _ensure_length_unit(source, tree)
    if not hasattr(tree, 'body'):
        return Refusal(
            'Adding the unit import left the file unreadable.',
            'Fix the import block, then declare the dimension.')

    after = _last_part_line(tree, part)
    if after <= 0:
        return Refusal(
            f'{part} = Part(...) was not found as a top-level assignment.',
            'Give the Part its own variable, then declare the dimension.')

    block = call_text(part, placement, unit)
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
            f'Placed {placement.kind} on '
            f'{"–".join(placement.face_ids)}'),
    )


def call_text(part: str, placement: DimensionPlacement, unit: str) -> str:
    """The ``part.named_face(...).dimension`` call the examples use."""
    value = f'{format_magnitude(placement.nominal)} * {unit}'
    args = [f'DimensionKind.{placement.kind}', value]
    if placement.to:
        args.append(f'to={placement.to!r}')
    if placement.plus_minus is not None:
        band = f'{format_magnitude(placement.plus_minus)} * {unit}'
        args.append(f'plus_minus={band}')
    if placement.basic:
        args.append('basic=True')
    inner = ', '.join(args)
    return f'{part}.named_face({placement.face!r}).dimension({inner})'


def declared_dimensions(tree, part: str) -> set[tuple[str, frozenset]]:
    """``{(KIND, frozenset(faces))}`` from top-level ``.dimension`` calls."""
    found: set[tuple[str, frozenset]] = set()
    for node in getattr(tree, 'body', ()):
        call = _expr_call(node)
        parsed = _dimension_key(call, part)
        if parsed is None:
            continue
        found.add(parsed)
    return found


def _ensure_dimension_kind_import(source: str, tree) -> tuple:
    """Add ``DimensionKind`` when the file has not imported it."""
    if 'DimensionKind' in _imported_names(tree):
        return source, tree
    after = _last_import_line(tree)
    lines = source.split('\n')
    block = ['from kenforma.geometry.dimension import DimensionKind']
    if after > 0 and after <= len(lines) and lines[after - 1].strip():
        block = [''] + block
    out = lines[:after] + block + lines[after:]
    text = '\n'.join(out)
    if source.endswith('\n') and not text.endswith('\n'):
        text += '\n'
    parsed = _parse(text)
    if isinstance(parsed, Refusal):
        return text, parsed
    return text, parsed


def _expr_call(node):
    if isinstance(node, ast.Expr) and isinstance(node.value, ast.Call):
        return node.value
    if isinstance(node, ast.Assign) and isinstance(node.value, ast.Call):
        return node.value
    return None


def _dimension_key(call, part: str):
    """``('LINEAR', frozenset({'Box.top', 'Box.bottom'}))``."""
    if not isinstance(call, ast.Call):
        return None
    func = call.func
    if not (isinstance(func, ast.Attribute) and func.attr == 'dimension'):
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
    kind = _kind_name(call.args[0])
    if not face or not kind:
        return None
    other = ''
    for keyword in call.keywords:
        if keyword.arg == 'to':
            other = _const_str(keyword.value)
    faces = [face]
    if other:
        faces.append(other)
    return kind, frozenset(faces)


def _kind_name(node) -> str:
    if (isinstance(node, ast.Attribute)
            and isinstance(node.value, ast.Name)
            and node.value.id == 'DimensionKind'):
        return str(node.attr).upper()
    return ''


def _const_str(node) -> str:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    return ''
