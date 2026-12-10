"""
kenforma.ui.aa_emit
===================
Turn a :class:`~kenforma.ui.aa_place.AllAroundPlacement`
into a diff in the ``.kenforma`` file.

No Qt. The viewport is an editor for the file, never a second
model, so an all-around note the user kept on a face
ends as
``part.named_face('Box.top').dimension(..., all_around=True)``
in the source. Nothing is held in memory for the file to catch
up with.

Where the text goes
-------------------
Onto the last top-level ``.dimension`` that names that face —
the examples' form, and the one the kernel can apply without
consulting a second table. The selector is the named face the
pick named; the kernel resolves it late, so this write does
not need OpenCASCADE. A second ``all_around`` on the
same call is refused. A kind that is not a size or
angle is refused (Y14.5 §3.3.17 glyph ``↻`` on
``LINEAR`` / ``RADIAL`` / ``DIAMETER`` / ``DIAMETRAL``
/ ``ANGULAR``). Other furniture on that call stays
put: the suffix is an all-around note, not a
competing tolerance form. It composes with ``places=N``,
``equally_spaced=True``, ``typical=True``,
``continuous_feature=True``, ``between=True``,
``thru=True``, ``chamfer=True``, and the rest of the
furniture #985 already paints.

What it refuses
---------------
Text surgery on a file we do not understand is how an editor eats
someone's work, so this module refuses rather than guesses:

- source that does not parse;
- no ``Part`` in the file;
- no face handle on the placement;
- no ``.dimension`` on that face yet;
- a call that already carries ``all_around``;
- a call whose kind is not ``LINEAR``, ``RADIAL``,
  ``DIAMETER``, ``DIAMETRAL``, or ``ANGULAR``.

Every refusal names the fix, and nothing is written when one
fires. This chrome only writes the all-around flag.
"""

from __future__ import annotations

import ast

from kenforma.ui.picking import Refusal
from kenforma.ui.sketch_emit import SourceEdit, _parse, _part_name
from kenforma.ui.aa_place import AllAroundPlacement


#: Y14.5 §3.3.17 all around — ``↻`` on a size or angle.
_ALL_AROUND_KINDS = frozenset({
    'LINEAR',
    'RADIAL',
    'DIAMETER',
    'DIAMETRAL',
    'ANGULAR',
})


def apply_placement(source: str, placement: AllAroundPlacement
                    ) -> 'SourceEdit | Refusal':
    """Write ``placement`` into ``source``, or say why it cannot be written."""
    if placement is None or not getattr(placement, 'face', ''):
        return Refusal(
            'No face to mark as all around.',
            'Right-click a named face and choose Mark as all around.')

    tree = _parse(source)
    if isinstance(tree, Refusal):
        return tree

    part = _part_name(tree)
    if part is None:
        return Refusal(
            'This file has no Part to mark a dimension on.',
            'All around belongs in the part file — the one with '
            'part = Part(...) — not in an assembly.')

    sites = dimension_sites(tree, part, placement.face)
    if not sites:
        return Refusal(
            f'{placement.face} has no dimension to mark as all around.',
            'Declare a dimension first, then Mark as all around.')

    target = sites[-1]
    if _is_true_flag(target.call, 'all_around'):
        return Refusal(
            f'{placement.face} already has an all-around dimension.',
            'A dimension holds one ↻ note. Clear that '
            'all-around first.')
    if not _is_all_around_kind(target.call):
        kind_name = _kind_name(target.call)
        if kind_name:
            return Refusal(
                f'{placement.face} has a {kind_name.lower()} dimension.',
                'Y14.5 §3.3.17 letters ↻ on a size or angle — pick a '
                'linear, radial, diameter, diametral, or angular size, '
                f'not a {kind_name.lower()}.')
        return Refusal(
            f'{placement.face} has no size or angle to mark as all around.',
            'Y14.5 §3.3.17 letters ↻ on a size or angle. Declare a '
            'linear, radial, diameter, diametral, or angular size first.')

    text = _insert_keyword(source, target.call, flag_text())
    if text == source:
        return Refusal(
            f'{placement.face} has no dimension call the editor can mark.',
            'Give that dimension its own top-level call, then '
            'Mark as all around.')
    return SourceEdit(
        text=text,
        call_line=getattr(target.call, 'lineno', 0) or 0,
        summary=f'Marked {placement.face} {placement.label}',
    )


def flag_text() -> str:
    """The keyword the examples write."""
    return 'all_around=True'


def dimension_sites(tree, part: str, face: str) -> list:
    """Top-level ``.dimension`` calls that name ``face``."""
    found = []
    for node in getattr(tree, 'body', ()):
        call = _expr_call(node)
        ident, dim = _dimension_call(call, part)
        if ident != face or dim is None:
            continue
        found.append(_Site(call=dim))
    return found


class _Site:
    __slots__ = ('call',)

    def __init__(self, call) -> None:
        self.call = call


def _expr_call(node):
    if isinstance(node, ast.Expr) and isinstance(node.value, ast.Call):
        return node.value
    if isinstance(node, ast.Assign) and isinstance(node.value, ast.Call):
        return node.value
    return None


def _dimension_call(call, part: str):
    """``('Box.top', dimension_Call)`` from a named-face chain."""
    if not isinstance(call, ast.Call):
        return '', None
    dim = None
    node = call
    face = ''
    while isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
        if node.func.attr == 'dimension':
            dim = node
        if node.func.attr == 'named_face':
            owner = node.func.value
            if isinstance(owner, ast.Name) and owner.id == part:
                face = _const_str(node.args[0]) if node.args else ''
            break
        node = node.func.value
    return face, dim


def _is_all_around_kind(call) -> bool:
    """True when the call's kind is an all-around note."""
    return _kind_name(call) in _ALL_AROUND_KINDS


def _kind_name(call) -> str:
    """``LINEAR`` / ``RADIAL`` / … from a kind node, else empty."""
    kind = _kind_node(call)
    if isinstance(kind, ast.Attribute):
        return kind.attr
    if isinstance(kind, ast.Constant) and isinstance(kind.value, str):
        return kind.value.upper()
    return ''


def _kind_node(call):
    """A ``kind=`` keyword, else the first positional kind.

    The first positional argument is often the nominal, so
    ``kind=`` wins when both are present — the same rule
    #983 used for between.
    """
    for keyword in getattr(call, 'keywords', ()):
        if keyword.arg == 'kind':
            return keyword.value
    args = getattr(call, 'args', ())
    if args:
        return args[0]
    return None


def _is_true_flag(call, name: str) -> bool:
    for keyword in getattr(call, 'keywords', ()):
        if keyword.arg != name:
            continue
        value = keyword.value
        if isinstance(value, ast.Constant) and value.value is False:
            return False
        return True
    return False


def _const_str(node) -> str:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    return ''


def _insert_keyword(source: str, call, keyword: str) -> str:
    """Insert ``keyword`` before the closing paren of ``call``."""
    lineno = getattr(call, 'end_lineno', None)
    col = getattr(call, 'end_col_offset', None)
    if lineno is None or col is None:
        return source
    lines = source.split('\n')
    if lineno < 1 or lineno > len(lines):
        return source
    line_idx, col = _rfind_closer(lines, lineno - 1, col)
    if line_idx is None:
        return source
    line = lines[line_idx]
    prefix = line[:col]
    suffix = line[col:]
    insert = _keyword_insert(prefix, keyword)
    lines[line_idx] = prefix + insert + suffix
    out = '\n'.join(lines)
    if source.endswith('\n') and not out.endswith('\n'):
        out += '\n'
    return out


def _rfind_closer(lines, line_idx: int, col: int):
    """``(line_index, column)`` of the ``)`` that closed the call."""
    col = max(0, min(col, len(lines[line_idx])))
    # end_col_offset points *after* the last character, usually ``)``.
    if col > 0 and lines[line_idx][col - 1] == ')':
        return line_idx, col - 1
    while line_idx >= 0:
        text = lines[line_idx][:col] if col is not None else lines[line_idx]
        pos = text.rfind(')')
        if pos >= 0:
            return line_idx, pos
        line_idx -= 1
        col = None
    return None, 0


def _keyword_insert(prefix: str, keyword: str) -> str:
    """Comma when the argument list is not already trailing-comma."""
    stripped = prefix.rstrip()
    if stripped.endswith(','):
        return f' {keyword}'
    return f', {keyword}'
