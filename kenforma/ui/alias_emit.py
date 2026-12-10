"""
kenforma.ui.alias_emit
======================
Turn a :class:`~kenforma.ui.alias_place.AliasPlacement` into a
diff in the ``.kenforma`` file.

No Qt. The viewport is an editor for the file, never a second
model, so a name the user kept on a face ends as
``part.rename_face('Box.top', 'BoxTop')`` in the source.
Nothing is held in memory for the file to catch up with.

Where the text goes
-------------------
Beside the last existing ``part.*`` feature call, or just after
``part = Part(...)`` when the file has none yet — the same seat
:mod:`kenforma.ui.hole_emit` already uses. The selector is the
named face the pick named; the kernel resolves it late, so this
write does not need OpenCASCADE. A second ``rename_face`` on the
same face is refused. An alias already written on another face
is refused.

What it refuses
---------------
Text surgery on a file we do not understand is how an editor eats
someone's work, so this module refuses rather than guesses:

- source that does not parse;
- no ``Part`` in the file;
- no face handle on the placement;
- a face that already carries ``rename_face`` / ``.rename``;
- an alias already written on a different face.

Every refusal names the fix, and nothing is written when one
fires. The scratchpad Rename face… path is unchanged.
"""

from __future__ import annotations

import ast

from kenforma.ui.alias_place import AliasPlacement, duplicate_alias_message
from kenforma.ui.hole_emit import _last_part_line
from kenforma.ui.picking import Refusal
from kenforma.ui.sketch_emit import SourceEdit, _parse, _part_name


def apply_placement(source: str, placement: AliasPlacement
                    ) -> 'SourceEdit | Refusal':
    """Write ``placement`` into ``source``, or say why it cannot be written."""
    if placement is None or not getattr(placement, 'face', ''):
        return Refusal(
            'No face to name.',
            'Right-click a named face and choose Name this face.')

    tree = _parse(source)
    if isinstance(tree, Refusal):
        return tree

    part = _part_name(tree)
    if part is None:
        return Refusal(
            'This file has no Part to name a face on.',
            'Aliases belong in the part file — the one with '
            'part = Part(...) — not in an assembly.')

    existing = named_faces(tree, part)
    if placement.face in existing:
        return Refusal(
            f'{placement.face} already has a rename_face '
            f'({existing[placement.face]!r}).',
            'A face holds one written alias. Clear that rename_face first.')

    owner = next(
        (face for face, alias in existing.items()
         if alias == placement.alias),
        '',
    )
    if owner:
        return Refusal(duplicate_alias_message(placement.alias, owner))

    after = _last_part_line(tree, part)
    if after <= 0:
        return Refusal(
            f'{part} = Part(...) was not found as a top-level assignment.',
            'Give the Part its own variable, then name the face.')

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
        summary=f'Named {placement.face} {placement.alias}',
    )


def call_text(part: str, placement: AliasPlacement) -> str:
    """The ``part.rename_face`` call the examples write."""
    return (
        f'{part}.rename_face({placement.face!r}, {placement.alias!r})'
    )


def named_faces(tree, part: str) -> dict[str, str]:
    """``{face: alias}`` from top-level ``rename_face`` / ``.rename``."""
    found: dict[str, str] = {}
    for node in getattr(tree, 'body', ()):
        call = _expr_call(node)
        parsed = _rename_pair(call, part)
        if parsed is None:
            continue
        face, alias = parsed
        found[face] = alias
    return found


def _expr_call(node):
    if isinstance(node, ast.Expr) and isinstance(node.value, ast.Call):
        return node.value
    if isinstance(node, ast.Assign) and isinstance(node.value, ast.Call):
        return node.value
    return None


def _rename_pair(call, part: str):
    """``('Box.top', 'BoxTop')`` from either spelling the kernel accepts."""
    if not isinstance(call, ast.Call):
        return None
    func = call.func
    if isinstance(func, ast.Attribute) and func.attr == 'rename_face':
        if not (isinstance(func.value, ast.Name) and func.value.id == part):
            return None
        if len(call.args) < 2:
            return None
        face = _const_str(call.args[0])
        alias = _const_str(call.args[1])
        if not face or not alias:
            return None
        return face, alias
    if isinstance(func, ast.Attribute) and func.attr == 'rename':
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
        alias = _const_str(call.args[0])
        if not face or not alias:
            return None
        return face, alias
    return None


def _const_str(node) -> str:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return str(node.value)
    return ''
