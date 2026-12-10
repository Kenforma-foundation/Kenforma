"""
kenforma.ui.apm_emit
====================
Turn a :class:`~kenforma.ui.apm_place.AsymPlusMinusPlacement`
into a diff in the ``.kenforma`` file.

No Qt. The viewport is an editor for the file, never a second
model, so an asymmetric plus/minus band the user marked on a
face ends as
``part.named_face('Box.top').dimension(..., plus=0.1 * mm, minus=0.05 * mm)``
in the source. Nothing is held in memory for the file to catch
up with.

Where the text goes
-------------------
Onto the last top-level ``.dimension`` that names that face —
the leftover #745 named, and the stamp Wave 117 drawings
already consume as ``DeclaredDimension.plus_minus``. The
selector is the named face the pick named; the kernel
resolves it late, so this write does not need OpenCASCADE.
A second ``plus_minus`` / ``plus`` / ``minus`` on the same
call is refused — the overlay already letters one band, and
the kernel refuses ``plus_minus=`` together with
``plus=`` / ``minus=``. ``basic=`` / ``reference=`` /
``maximum=`` / ``minimum=`` on that call are refused (the
kernel will not stack those forms with a plus-minus band).
Other furniture on that call stays put: the leftover is the
band, not a competing characteristic. ``limit=`` /
``statistical=`` compose — those forms *need* the band.
Bilateral ``plus_minus=`` stays off: the chrome writes the
asymmetric ``plus=`` / ``minus=`` the examples lead with
when the bounds differ.

What it refuses
---------------
Text surgery on a file we do not understand is how an editor eats
someone's work, so this module refuses rather than guesses:

- source that does not parse;
- no ``Part`` in the file;
- no face handle on the placement;
- no ``.dimension`` on that face yet;
- a call that already carries a plus-minus band
  (``plus_minus=`` / ``plus=`` / ``minus=``);
- a call that already carries ``basic`` / ``reference`` /
  ``maximum`` / ``minimum``.

Every refusal names the fix, and nothing is written when one
fires. This chrome only writes the asymmetric PlusMinus stamp
Planner locked for Wave 194. Not a redo of #1225 plus-minus,
#1217 hand toggle, or #1203 FCF basic. DualBrep / CADFS
parked; Decision 9 held. A missing face is refused on the
placement before this module runs.
"""

from __future__ import annotations

import ast
from dataclasses import dataclass

from kenforma.ui.apm_place import (
    DEFAULT_MINUS, DEFAULT_PLUS, AsymPlusMinusPlacement,
)
from kenforma.ui.picking import Refusal
from kenforma.ui.sketch_emit import SourceEdit, _parse, _part_name


#: Forms the kernel will not stack with a plus-minus band.
_BLOCKING_FLAGS = ('basic', 'reference', 'maximum', 'minimum')

#: A plus-minus band is a value, not a True flag.
_BAND_KEYWORDS = ('plus_minus', 'plus', 'minus')


@dataclass(frozen=True)
class DimensionHint:
    """What the last ``.dimension`` on a face already says."""

    kind: str = ''
    has_plus_minus: bool = False

    @property
    def suitable(self) -> bool:
        """True when Mark as asymmetric plus/minus can honestly write."""
        return bool(self.kind) and not self.has_plus_minus


def apply_placement(source: str, placement: AsymPlusMinusPlacement
                    ) -> 'SourceEdit | Refusal':
    """Write ``placement`` into ``source``, or say why it cannot be written."""
    if placement is None or not getattr(placement, 'face', ''):
        return Refusal(
            'No face to mark as asymmetric plus/minus.',
            'Right-click a named face and choose Mark as '
            'asymmetric plus/minus.')

    tree = _parse(source)
    if isinstance(tree, Refusal):
        return tree

    part = _part_name(tree)
    if part is None:
        return Refusal(
            'This file has no Part to mark a dimension on.',
            'Asymmetric plus/minus belongs in the part file — the '
            'one with part = Part(...) — not in an assembly.')

    sites = dimension_sites(tree, part, placement.face)
    if not sites:
        return Refusal(
            f'{placement.face} has no dimension to mark as '
            'asymmetric plus/minus.',
            'Declare a dimension first, then Mark as '
            'asymmetric plus/minus.')

    target = sites[-1]
    if _has_band(target.call):
        return Refusal(
            f'{placement.face} already has a plus-minus band.',
            'A dimension holds one PlusMinus band. Clear that '
            'plus_minus= / plus= / minus= first.')
    blocked = _blocking_flag(target.call)
    if blocked:
        return Refusal(
            f'{placement.face} already has a {blocked} dimension.',
            'Y14.5 will not stack a plus-minus band with that form. '
            f'Clear that {blocked} first.')

    text = _insert_keyword(
        source, target.call, flag_text(placement.plus, placement.minus))
    if text == source:
        return Refusal(
            f'{placement.face} has no dimension call the editor can mark.',
            'Give that dimension its own top-level call, then '
            'Mark as asymmetric plus/minus.')
    return SourceEdit(
        text=text,
        call_line=getattr(target.call, 'lineno', 0) or 0,
        summary=f'Marked {placement.face} {placement.label}',
    )


def flag_text(plus: float = DEFAULT_PLUS, minus: float = DEFAULT_MINUS) -> str:
    """The asymmetric stamp Wave 117 drawings consume."""
    return f'plus={float(plus):g} * mm, minus={float(minus):g} * mm'


def last_dimension_hint(source: str, face: str) -> DimensionHint:
    """Kind / band facts from the last ``.dimension`` on ``face``."""
    tree = _parse(source)
    if isinstance(tree, Refusal):
        return DimensionHint()
    part = _part_name(tree)
    if part is None:
        return DimensionHint()
    sites = dimension_sites(tree, part, face)
    if not sites:
        return DimensionHint()
    call = sites[-1].call
    return DimensionHint(
        kind=_kind_name(call),
        has_plus_minus=_has_band(call),
    )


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
    #961 used for TYP.
    """
    for keyword in getattr(call, 'keywords', ()):
        if keyword.arg == 'kind':
            return keyword.value
    args = getattr(call, 'args', ())
    if args:
        return args[0]
    return None


def _has_band(call) -> bool:
    """True when the call already names a plus-minus band."""
    for name in _BAND_KEYWORDS:
        if _is_present_value(call, name):
            return True
    return False


def _blocking_flag(call) -> str:
    """A stacked form the kernel refuses with a band, or ``''``."""
    for name in _BLOCKING_FLAGS:
        if _is_true_flag(call, name):
            return name
    return ''


def _is_present_value(call, name: str) -> bool:
    """A keyword whose value is not the literal ``None`` / ``False``."""
    for keyword in getattr(call, 'keywords', ()):
        if keyword.arg != name:
            continue
        value = keyword.value
        if isinstance(value, ast.Constant) and value.value in (None, False):
            return False
        return True
    return False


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
