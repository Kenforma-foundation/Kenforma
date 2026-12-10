"""
kenforma.ui.color_emit
======================
Turn a :class:`~kenforma.ui.color_place.ColorPlacement` into a
diff in the ``.kenforma`` file.

No Qt. The viewport is an editor for the file, never a second
model, so a colour the user painted on a face ends as
``part.named_face('Box.top').set_color('#3366cc')`` in the source.
Nothing is held in memory for the file to catch up with.

Where the text goes
-------------------
Beside the last existing ``part.*`` feature call, or just after
``part = Part(...)`` when the file has none yet — the same seat
:mod:`kenforma.ui.hole_emit` already uses. The selector is the
named face the pick named; the kernel resolves it late, so this
write does not need OpenCASCADE. Hex is the spelling the kernel
already accepts; a second paint on the same face is refused.

What it refuses
---------------
Text surgery on a file we do not understand is how an editor eats
someone's work, so this module refuses rather than guesses:

- source that does not parse;
- no ``Part`` in the file;
- no face handle on the placement;
- a face that already carries ``set_color``.

Every refusal names the fix, and nothing is written when one
fires.
"""

from __future__ import annotations

import ast

from kenforma.ui.color_place import ColorPlacement
from kenforma.ui.hole_emit import _last_part_line
from kenforma.ui.picking import Refusal
from kenforma.ui.sketch_emit import SourceEdit, _parse, _part_name


def apply_placement(source: str, placement: ColorPlacement
                    ) -> 'SourceEdit | Refusal':
    """Write ``placement`` into ``source``, or say why it cannot be written."""
    if placement is None or not getattr(placement, 'face', ''):
        return Refusal(
            'No face to paint.',
            'Right-click a named face and choose Paint this face.')

    tree = _parse(source)
    if isinstance(tree, Refusal):
        return tree

    part = _part_name(tree)
    if part is None:
        return Refusal(
            'This file has no Part to paint a face on.',
            'Colours belong in the part file — the one with '
            'part = Part(...) — not in an assembly.')

    existing = painted_faces(tree, part)
    if placement.face in existing:
        return Refusal(
            f'{placement.face} is already painted {existing[placement.face]}.',
            'A face holds one colour. Clear that set_color first.')

    after = _last_part_line(tree, part)
    if after <= 0:
        return Refusal(
            f'{part} = Part(...) was not found as a top-level assignment.',
            'Give the Part its own variable, then paint the face.')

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
        summary=f'Painted {placement.face} {placement.hex}',
    )


def call_text(part: str, placement: ColorPlacement) -> str:
    """The ``part.named_face(...).set_color`` call the kernel accepts."""
    return (
        f'{part}.named_face({placement.face!r})'
        f'.set_color({placement.hex!r})'
    )


def painted_faces(tree, part: str) -> dict[str, str]:
    """``{face: hex-or-repr}`` from top-level ``.set_color`` calls."""
    found: dict[str, str] = {}
    for node in getattr(tree, 'body', ()):
        call = _expr_call(node)
        parsed = _set_color_pair(call, part)
        if parsed is None:
            continue
        face, colour = parsed
        found[face] = colour
    return found


def _expr_call(node):
    if isinstance(node, ast.Expr) and isinstance(node.value, ast.Call):
        return node.value
    if isinstance(node, ast.Assign) and isinstance(node.value, ast.Call):
        return node.value
    return None


def _set_color_pair(call, part: str):
    """``('Box.top', '#3366cc')`` from ``part.named_face(...).set_color``."""
    if not isinstance(call, ast.Call):
        return None
    func = call.func
    if not (isinstance(func, ast.Attribute) and func.attr == 'set_color'):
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
    colour = _colour_repr(call.args[0])
    if not face or not colour:
        return None
    return face, colour


def _const_str(node) -> str:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    return ''


def _colour_repr(node) -> str:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return str(node.value)
    if isinstance(node, (ast.Tuple, ast.List)) and len(node.elts) == 3:
        parts = []
        for elt in node.elts:
            if isinstance(elt, ast.Constant) and isinstance(elt.value, (int, float)):
                parts.append(f'{float(elt.value):g}')
            else:
                return ''
        return f'({", ".join(parts)})'
    return ''
