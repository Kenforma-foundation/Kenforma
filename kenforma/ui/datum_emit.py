"""
kenforma.ui.datum_emit
======================
Turn a :class:`~kenforma.ui.datum_place.DatumPlacement` into a
diff in the ``.kenforma`` file.

No Qt. The viewport is an editor for the file, never a second
model, so a datum the user marked on a face ends as
``part.named_face('Box.top').as_datum('A')`` in the source.
Nothing is held in memory for the file to catch up with.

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
- no face handle on the placement;
- a letter already declared in this file;
- a face that already carries ``as_datum``.

Every refusal names the fix, and nothing is written when one
fires. ``kind=`` is left off: the kernel derives plane / axis /
point from the surface.
"""

from __future__ import annotations

import ast

from kenforma.ui.datum_place import DatumPlacement
from kenforma.ui.hole_emit import _last_part_line
from kenforma.ui.picking import Refusal
from kenforma.ui.sketch_emit import SourceEdit, _parse, _part_name


def apply_placement(source: str, placement: DatumPlacement
                    ) -> 'SourceEdit | Refusal':
    """Write ``placement`` into ``source``, or say why it cannot be written."""
    if placement is None or not getattr(placement, 'face', ''):
        return Refusal(
            'No face to mark as a datum.',
            'Right-click a named face and choose Mark as datum.')

    tree = _parse(source)
    if isinstance(tree, Refusal):
        return tree

    part = _part_name(tree)
    if part is None:
        return Refusal(
            'This file has no Part to add a datum to.',
            'Datums belong in the part file — the one with '
            'part = Part(...) — not in an assembly.')

    existing = declared_datums(tree, part)
    letter = placement.letter
    if letter in existing:
        other = existing[letter]
        return Refusal(
            f'Datum {letter} is already on {other}.',
            'Pick another letter, or clear that as_datum first.')
    if placement.face in existing.values():
        used = next(
            mark for mark, face in existing.items()
            if face == placement.face)
        return Refusal(
            f'{placement.face} is already datum {used}.',
            'A face holds one letter. Clear that as_datum first.')

    after = _last_part_line(tree, part)
    if after <= 0:
        return Refusal(
            f'{part} = Part(...) was not found as a top-level assignment.',
            'Give the Part its own variable, then mark the datum.')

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
        summary=f'Placed datum {letter} on {placement.face}',
    )


def call_text(part: str, placement: DatumPlacement) -> str:
    """The ``part.named_face(...).as_datum`` call the examples use."""
    return (
        f'{part}.named_face({placement.face!r})'
        f'.as_datum({placement.letter!r})'
    )


def declared_datums(tree, part: str) -> dict[str, str]:
    """``{letter: face}`` from top-level ``part.named_face(...).as_datum``."""
    found: dict[str, str] = {}
    for node in getattr(tree, 'body', ()):
        call = _expr_call(node)
        parsed = _as_datum_pair(call, part)
        if parsed is None:
            continue
        letter, face = parsed
        found[letter] = face
    return found


def used_letters(source: str) -> tuple[str, ...]:
    """Letters already declared in ``source``, or empty when it will not parse."""
    tree = _parse(source)
    if isinstance(tree, Refusal):
        return ()
    part = _part_name(tree)
    if part is None:
        return ()
    return tuple(declared_datums(tree, part))


def _expr_call(node):
    if isinstance(node, ast.Expr) and isinstance(node.value, ast.Call):
        return node.value
    if isinstance(node, ast.Assign) and isinstance(node.value, ast.Call):
        return node.value
    return None


def _as_datum_pair(call, part: str):
    """``('A', 'Box.top')`` from ``part.named_face('Box.top').as_datum('A')``."""
    if not isinstance(call, ast.Call):
        return None
    func = call.func
    if not (isinstance(func, ast.Attribute) and func.attr == 'as_datum'):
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
    letter = _const_str(call.args[0])
    if not face or not letter:
        return None
    return letter.upper(), face


def _const_str(node) -> str:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    return ''
