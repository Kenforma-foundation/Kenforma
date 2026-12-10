"""
kenforma.ui.present_emit
========================
Turn a :class:`~kenforma.ui.present_place.PresentPlacement` into a
diff in the ``.kenforma`` file.

No Qt. The viewport is an editor for the file, never a second
model, so a callout the user parked on a face ends as
``part.named_face('Box.top').dimension(...).present_at(...)``
(or the same chain on ``.tolerance``). Nothing is held in
memory for the file to catch up with.

Where the text goes
-------------------
Chained onto the last ``.dimension`` / ``.tolerance`` that names
that face — the examples' form, and the one the kernel can apply
without consulting ``_last_pmi``. The length unit is the one the
file already uses. The selector is the named face the pick named;
the kernel resolves it late, so this write does not need
OpenCASCADE. A second ``present_at`` on the same face is refused.

What it refuses
---------------
Text surgery on a file we do not understand is how an editor eats
someone's work, so this module refuses rather than guesses:

- source that does not parse;
- no ``Part`` in the file;
- no face handle on the placement;
- no ``.dimension`` / ``.tolerance`` on that face yet;
- a face that already carries ``present_at``.

Every refusal names the fix, and nothing is written when one
fires. Optional plane fields (``origin=`` / ``normal=``) stay
off: the chrome writes the text-point triple the examples lead
with.
"""

from __future__ import annotations

import ast

from kenforma.ui.dimension_drag import format_magnitude
from kenforma.ui.picking import Refusal
from kenforma.ui.present_place import PresentPlacement
from kenforma.ui.sketch_emit import SourceEdit, _ensure_length_unit, _parse, _part_name


def apply_placement(source: str, placement: PresentPlacement
                    ) -> 'SourceEdit | Refusal':
    """Write ``placement`` into ``source``, or say why it cannot be written."""
    if placement is None or not getattr(placement, 'face', ''):
        return Refusal(
            'No face to place PMI on.',
            'Right-click a named face and choose Place PMI here.')

    tree = _parse(source)
    if isinstance(tree, Refusal):
        return tree

    part = _part_name(tree)
    if part is None:
        return Refusal(
            'This file has no Part to place PMI on.',
            'Presentation belongs in the part file — the one with '
            'part = Part(...) — not in an assembly.')

    presented = presented_faces(tree, part)
    if placement.face in presented:
        return Refusal(
            f'{placement.face} already has a present_at.',
            'A face holds one author layout. Clear that present_at first.')

    sites = pmi_sites(tree, part, placement.face)
    if not sites:
        return Refusal(
            f'{placement.face} has no dimension or tolerance to present.',
            'Declare a dimension or tolerance first, then Place PMI here.')

    unit, source, tree = _ensure_length_unit(source, tree)
    if not hasattr(tree, 'body'):
        return Refusal(
            'Adding the unit import left the file unreadable.',
            'Fix the import block, then place the PMI.')

    sites = pmi_sites(tree, part, placement.face)
    if not sites:
        return Refusal(
            f'{placement.face} has no dimension or tolerance to present.',
            'Declare a dimension or tolerance first, then Place PMI here.')
    target = sites[-1]

    suffix = chain_text(placement, unit)
    text = _splice(source, target.end_lineno, target.end_col_offset, suffix)
    return SourceEdit(
        text=text,
        call_line=target.end_lineno,
        summary=f'Placed PMI on {placement.face}',
    )


def chain_text(placement: PresentPlacement, unit: str) -> str:
    """The ``.present_at((x * mm, y * mm, z * mm))`` the examples use."""
    point = ', '.join(
        f'{format_magnitude(value)} * {unit}'
        for value in placement.text_point)
    return f'.present_at(({point}))'


def presented_faces(tree, part: str) -> set[str]:
    """Faces that already carry a top-level ``.present_at``."""
    found: set[str] = set()
    for node in getattr(tree, 'body', ()):
        call = _expr_call(node)
        face, attrs = _named_face_chain(call, part)
        if face and 'present_at' in attrs:
            found.add(face)
    return found


def pmi_sites(tree, part: str, face: str) -> list:
    """Top-level ``.dimension`` / ``.tolerance`` calls on ``face``."""
    found = []
    for node in getattr(tree, 'body', ()):
        call = _expr_call(node)
        ident, attrs = _named_face_chain(call, part)
        if ident != face:
            continue
        if 'present_at' in attrs:
            continue
        if 'dimension' not in attrs and 'tolerance' not in attrs:
            continue
        end_line = getattr(call, 'end_lineno', None) or getattr(call, 'lineno', 0)
        end_col = getattr(call, 'end_col_offset', None)
        if end_col is None:
            continue
        found.append(_Site(end_lineno=end_line, end_col_offset=end_col))
    return found


class _Site:
    __slots__ = ('end_lineno', 'end_col_offset')

    def __init__(self, end_lineno: int, end_col_offset: int) -> None:
        self.end_lineno = end_lineno
        self.end_col_offset = end_col_offset


def _expr_call(node):
    if isinstance(node, ast.Expr) and isinstance(node.value, ast.Call):
        return node.value
    if isinstance(node, ast.Assign) and isinstance(node.value, ast.Call):
        return node.value
    return None


def _named_face_chain(call, part: str) -> tuple[str, tuple[str, ...]]:
    """``('Box.top', ('present_at', 'dimension', 'named_face'))``."""
    if not isinstance(call, ast.Call):
        return '', ()
    attrs = []
    node = call
    face = ''
    while isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
        attrs.append(node.func.attr)
        if node.func.attr == 'named_face':
            owner = node.func.value
            if isinstance(owner, ast.Name) and owner.id == part:
                face = _const_str(node.args[0]) if node.args else ''
            break
        node = node.func.value
    return face, tuple(attrs)


def _const_str(node) -> str:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    return ''


def _splice(source: str, lineno: int, col: int, text: str) -> str:
    """Insert ``text`` at ``lineno``/``col`` (1-based line, 0-based col)."""
    lines = source.split('\n')
    if lineno < 1 or lineno > len(lines):
        return source
    line = lines[lineno - 1]
    col = max(0, min(col, len(line)))
    lines[lineno - 1] = line[:col] + text + line[col:]
    out = '\n'.join(lines)
    if source.endswith('\n') and not out.endswith('\n'):
        out += '\n'
    return out
