"""
kenforma.ui.thr_emit
====================
Turn a :class:`~kenforma.ui.thr_place.ThruPlacement`
into a diff in the ``.kenforma`` file.

No Qt. The viewport is an editor for the file, never a second
model, so a thru note the user kept on a face
ends as
``part.named_face('Box.top').dimension(..., thru=True)``
in the source. Nothing is held in memory for the file to catch
up with.

Where the text goes
-------------------
Onto the last top-level ``.dimension`` that names that face —
the examples' form, and the one the kernel can apply without
consulting a second table. The selector is the named face the
pick named; the kernel resolves it late, so this write does
not need OpenCASCADE. A second ``thru`` on the
same call is refused. A kind that is not a diametral size is
refused (Y14.5 hole-callout letters ``THRU`` on a diameter). A
call that already carries ``spherical`` is refused (``S⌀``
/ ``SR`` and ``THRU`` are different letters). A call that
already carries ``square`` is refused (``□`` and ``THRU``
are different letters). A call that already carries
``depth`` is refused (``↧`` and ``THRU`` are different
letters). A call that already carries ``controlled_radius``
is refused (``CR`` and ``THRU`` are different letters). A
call that already carries ``counterbore`` is refused
(``⌴`` and ``THRU`` are different letters). A call that
already carries ``countersink`` is refused (``⌵`` and
``THRU`` are different letters). A call that already
carries ``spotface`` is refused (``SF`` and ``THRU``
are different letters). A call that already
carries ``taper`` is refused (``⌲`` and ``THRU``
are different letters). A call that already
carries ``slope`` is refused (``⌓`` and ``THRU``
are different letters). A call that already
carries ``chamfer`` is refused (``× 45°`` and ``THRU``
are different letters). Other furniture on that
call stays put: the suffix is a thru note, not a
competing tolerance form.

What it refuses
---------------
Text surgery on a file we do not understand is how an editor eats
someone's work, so this module refuses rather than guesses:

- source that does not parse;
- no ``Part`` in the file;
- no face handle on the placement;
- no ``.dimension`` on that face yet;
- a call that already carries ``thru``;
- a call that already carries ``spherical``;
- a call that already carries ``square``;
- a call that already carries ``depth``;
- a call that already carries ``controlled_radius``;
- a call that already carries ``counterbore``;
- a call that already carries ``countersink``;
- a call that already carries ``spotface``;
- a call that already carries ``taper``;
- a call that already carries ``slope``;
- a call that already carries ``chamfer``;
- a call whose kind is not ``DIAMETER`` or ``DIAMETRAL``.

Every refusal names the fix, and nothing is written when one
fires. This chrome only writes the thru flag.
"""

from __future__ import annotations

import ast

from kenforma.ui.picking import Refusal
from kenforma.ui.sketch_emit import SourceEdit, _parse, _part_name
from kenforma.ui.thr_place import ThruPlacement


#: Y14.5 hole-callout THRU — ``THRU`` on a diametral size.
_THRU_KINDS = frozenset({
    'DIAMETER',
    'DIAMETRAL',
})


def apply_placement(source: str, placement: ThruPlacement
                    ) -> 'SourceEdit | Refusal':
    """Write ``placement`` into ``source``, or say why it cannot be written."""
    if placement is None or not getattr(placement, 'face', ''):
        return Refusal(
            'No face to mark as thru.',
            'Right-click a named face and choose Mark as thru.')

    tree = _parse(source)
    if isinstance(tree, Refusal):
        return tree

    part = _part_name(tree)
    if part is None:
        return Refusal(
            'This file has no Part to mark a dimension on.',
            'Thru belongs in the part file — the one with '
            'part = Part(...) — not in an assembly.')

    sites = dimension_sites(tree, part, placement.face)
    if not sites:
        return Refusal(
            f'{placement.face} has no dimension to mark as thru.',
            'Declare a dimension first, then Mark as thru.')

    target = sites[-1]
    if _is_true_flag(target.call, 'thru'):
        return Refusal(
            f'{placement.face} already has a thru dimension.',
            'A dimension holds one THRU note. Clear that '
            'thru first.')
    if _is_true_flag(target.call, 'spherical'):
        return Refusal(
            f'{placement.face} already has a spherical dimension.',
            'Y14.5 §1.8.1 / §1.8.2.5 letters S⌀ / SR; '
            'hole-callout letters THRU. Clear that spherical first.')
    if _is_true_flag(target.call, 'square'):
        return Refusal(
            f'{placement.face} already has a square dimension.',
            'Y14.5 §6.3.16 letters □; hole-callout letters THRU. '
            'Clear that square first.')
    if _is_true_flag(target.call, 'depth'):
        return Refusal(
            f'{placement.face} already has a deep dimension.',
            'Y14.5 §1.8.7 letters ↧; hole-callout letters THRU. '
            'Clear that depth first.')
    if _is_true_flag(target.call, 'controlled_radius'):
        return Refusal(
            f'{placement.face} already has a controlled-radius dimension.',
            'Y14.5 §1.8.2.1 letters CR; hole-callout letters THRU. '
            'Clear that controlled_radius first.')
    if _is_true_flag(target.call, 'counterbore'):
        return Refusal(
            f'{placement.face} already has a counterbore dimension.',
            'Y14.5 §6.3.12 letters ⌴; hole-callout letters THRU. '
            'Clear that counterbore first.')
    if _is_true_flag(target.call, 'countersink'):
        return Refusal(
            f'{placement.face} already has a countersink dimension.',
            'Y14.5 §6.3.13 letters ⌵; hole-callout letters THRU. '
            'Clear that countersink first.')
    if _is_true_flag(target.call, 'spotface'):
        return Refusal(
            f'{placement.face} already has a spotface dimension.',
            'Y14.5 hole-callout letters SF; hole-callout letters THRU. '
            'Clear that spotface first.')
    if _is_true_flag(target.call, 'taper'):
        return Refusal(
            f'{placement.face} already has a taper dimension.',
            'Y14.5 §2.13 letters ⌲; hole-callout letters THRU. '
            'Clear that taper first.')
    if _is_true_flag(target.call, 'slope'):
        return Refusal(
            f'{placement.face} already has a slope dimension.',
            'Y14.5 §2.14 letters ⌓; hole-callout letters THRU. '
            'Clear that slope first.')
    if _is_true_flag(target.call, 'chamfer'):
        return Refusal(
            f'{placement.face} already has a chamfer dimension.',
            'Y14.5 §4.5.16.1 letters × 45°; hole-callout letters THRU. '
            'Clear that chamfer first.')
    if not _is_thru_kind(target.call):
        kind_name = _kind_name(target.call)
        if kind_name:
            return Refusal(
                f'{placement.face} has a {kind_name.lower()} dimension.',
                'Y14.5 hole-callout letters THRU on a diameter — pick a '
                'diametral or diameter size, not a '
                f'{kind_name.lower()}.')
        return Refusal(
            f'{placement.face} has no diameter to mark as thru.',
            'Y14.5 hole-callout letters THRU on a diameter. Declare a '
            'diametral or diameter size first.')

    text = _insert_keyword(source, target.call, flag_text())
    if text == source:
        return Refusal(
            f'{placement.face} has no dimension call the editor can mark.',
            'Give that dimension its own top-level call, then '
            'Mark as thru.')
    return SourceEdit(
        text=text,
        call_line=getattr(target.call, 'lineno', 0) or 0,
        summary=f'Marked {placement.face} {placement.label}',
    )


def flag_text() -> str:
    """The keyword the examples write."""
    return 'thru=True'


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


def _is_thru_kind(call) -> bool:
    """True when the call's kind is a thru note."""
    return _kind_name(call) in _THRU_KINDS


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
    #952 used for chamfer.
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
