"""
kenforma.ui.cfc_emit
====================
Turn a :class:`~kenforma.ui.cfc_place.CompositeFcfPlacement`
into a diff in the ``.kenforma`` file.

No Qt. The viewport is an editor for the file, never a second
model, so a composite lower segment the user marked on a face
ends as
``part.named_face('Cut1.wall').tolerance(...,
composite=ToleranceZone(0.1, diametral=True),
composite_datums=('A',))``
in the source. Nothing is held in memory for the file to
catch up with.

Where the text goes
-------------------
Onto the last top-level ``.tolerance`` that names that face —
the examples' form, and the one #1029 consumes. The selector
is the named face the pick named; the kernel resolves it
late, so this write does not need OpenCASCADE. A second
``composite=`` on the same call is refused — the overlay
already paints one stacked frame. Other furniture on that
call stays put: the keywords add the lower segment, not a
competing characteristic. They compose with ``datums=``,
``.present_at``, ``as_datum`` / ``datum_target`` on the
same face, and a second characteristic on another call.

What it refuses
---------------
Text surgery on a file we do not understand is how an editor eats
someone's work, so this module refuses rather than guesses:

- source that does not parse;
- no ``Part`` in the file;
- no face handle on the placement;
- no ``.tolerance`` on that face yet;
- a call that already carries ``composite=`` or
  ``composite_datums=``;
- a lower zone looser than the upper (Y14.5 composite;
  the same rule #1029's ``CompositeFrame`` already
  enforces);
- an upper zone the editor cannot read as a number
  (cannot honestly check tighter);
- a diametral lower zone on a characteristic that
  does not take ⌀.

Every refusal names the fix, and nothing is written when one
fires. This chrome only writes the ``composite=`` /
``composite_datums=`` keywords #1029 consumes. Invalid
zones and datum letters are refused on the placement
before this module runs.
"""

from __future__ import annotations

import ast
from dataclasses import dataclass
from typing import Optional

from kenforma.ui.cfc_place import CompositeFcfPlacement
from kenforma.ui.dimension_drag import format_magnitude
from kenforma.ui.picking import Refusal
from kenforma.ui.sketch_emit import SourceEdit, _parse, _part_name
from kenforma.ui.tolerance_place import DIAMETRAL_CHARACTERISTICS


@dataclass(frozen=True)
class ToleranceHint:
    """What the last ``.tolerance`` on a face already says."""

    zone: Optional[float] = None
    diametral: bool = False
    datums: tuple[str, ...] = ()
    characteristic: str = ''
    has_composite: bool = False


def apply_placement(source: str, placement: CompositeFcfPlacement
                    ) -> 'SourceEdit | Refusal':
    """Write ``placement`` into ``source``, or say why it cannot be written."""
    if placement is None or not getattr(placement, 'face', ''):
        return Refusal(
            'No face to mark as a composite FCF.',
            'Right-click a named face and choose Mark as composite FCF.')

    tree = _parse(source)
    if isinstance(tree, Refusal):
        return tree

    part = _part_name(tree)
    if part is None:
        return Refusal(
            'This file has no Part to mark a tolerance on.',
            'Composite FCF belongs in the part file — the one with '
            'part = Part(...) — not in an assembly.')

    sites = tolerance_sites(tree, part, placement.face)
    if not sites:
        return Refusal(
            f'{placement.face} has no tolerance to mark as composite FCF.',
            'Declare a tolerance first, then Mark as composite FCF.')

    target = sites[-1]
    if _has_composite_keyword(target.call):
        return Refusal(
            f'{placement.face} already has a composite FCF.',
            'A tolerance holds one stacked frame. Clear '
            'composite= / composite_datums= first.')

    upper = _zone_value(_zone_node(target.call))
    if upper is None:
        return Refusal(
            f'{placement.face} has a tolerance whose upper zone '
            'the editor cannot read.',
            'Write the upper ToleranceZone as a number of '
            'millimetres, then Mark as composite FCF.')
    if placement.zone > upper:
        return Refusal(
            f'{placement.face} would get a looser lower segment '
            f'({placement.zone:g} > {upper:g}).',
            'A composite frame\'s lower segment is the tighter '
            'control — Y14.5, the same rule #1029 already '
            'enforces. Pick a zone at most the upper.')

    characteristic = _characteristic_name(target.call)
    if placement.diametral and characteristic and (
            characteristic not in DIAMETRAL_CHARACTERISTICS):
        return Refusal(
            f'A diametral zone is not meaningful for {characteristic}.',
            'Clear the ⌀ box, or pick a position / concentricity '
            '/ straightness tolerance.')

    from kenforma.ui.suggest_insert import _ensure_imports

    source, tree, _line, _summary = _ensure_imports(
        source, tree, ['ToleranceZone'])
    if not hasattr(tree, 'body'):
        return Refusal(
            'Adding the annotation import left the file unreadable.',
            'Fix the import block, then Mark as composite FCF.')

    sites = tolerance_sites(tree, part, placement.face)
    if not sites:
        return Refusal(
            f'{placement.face} has no tolerance call the editor can mark.',
            'Give that tolerance its own top-level call, then '
            'Mark as composite FCF.')
    target = sites[-1]

    text = _insert_keyword(source, target.call, flag_text(placement))
    if text == source:
        return Refusal(
            f'{placement.face} has no tolerance call the editor can mark.',
            'Give that tolerance its own top-level call, then '
            'Mark as composite FCF.')
    return SourceEdit(
        text=text,
        call_line=getattr(target.call, 'lineno', 0) or 0,
        summary=f'Marked {placement.face} {placement.label}',
    )


def flag_text(placement: CompositeFcfPlacement) -> str:
    """The keywords #1029 consumes — ``composite=``, plus datums."""
    zone = f'ToleranceZone({format_magnitude(placement.zone)}'
    if placement.diametral:
        zone += ', diametral=True'
    zone += ')'
    text = f'composite={zone}'
    if not placement.datums:
        return text
    letters = ', '.join(repr(letter) for letter in placement.datums)
    if len(placement.datums) == 1:
        letters += ','
    return f'{text}, composite_datums=({letters})'


def last_tolerance_hint(source: str, face: str) -> ToleranceHint:
    """Upper-segment facts from the last ``.tolerance`` on ``face``."""
    tree = _parse(source)
    if isinstance(tree, Refusal):
        return ToleranceHint()
    part = _part_name(tree)
    if part is None:
        return ToleranceHint()
    sites = tolerance_sites(tree, part, face)
    if not sites:
        return ToleranceHint()
    call = sites[-1].call
    zone_node = _zone_node(call)
    return ToleranceHint(
        zone=_zone_value(zone_node),
        diametral=_is_diametral(zone_node),
        datums=_letters_from_keyword(call, 'datums'),
        characteristic=_characteristic_name(call),
        has_composite=_has_composite_keyword(call),
    )


def default_lower_zone(upper: Optional[float]) -> float:
    """A valid lower zone: the #1029 0.1 when that stays tighter."""
    if upper is None:
        return 0.1
    if upper > 0.1:
        return 0.1
    return float(upper)


def tolerance_sites(tree, part: str, face: str) -> list:
    """Top-level ``.tolerance`` calls that name ``face``."""
    found = []
    for node in getattr(tree, 'body', ()):
        call = _expr_call(node)
        ident, tol = _tolerance_call(call, part)
        if ident != face or tol is None:
            continue
        found.append(_Site(call=tol))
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


def _tolerance_call(call, part: str):
    """``('Box.top', tolerance_Call)`` from a named-face chain."""
    if not isinstance(call, ast.Call):
        return '', None
    tol = None
    node = call
    face = ''
    while isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
        if node.func.attr == 'tolerance':
            tol = node
        if node.func.attr == 'named_face':
            owner = node.func.value
            if isinstance(owner, ast.Name) and owner.id == part:
                face = _const_str(node.args[0]) if node.args else ''
            break
        node = node.func.value
    return face, tol


def _has_composite_keyword(call) -> bool:
    """True when the call already names ``composite`` or ``composite_datums``."""
    for keyword in getattr(call, 'keywords', ()):
        if keyword.arg in ('composite', 'composite_datums'):
            return True
    return False


def _characteristic_name(call) -> str:
    node = None
    for keyword in getattr(call, 'keywords', ()):
        if keyword.arg == 'characteristic':
            node = keyword.value
            break
    if node is None:
        args = getattr(call, 'args', ())
        node = args[0] if args else None
    if (isinstance(node, ast.Attribute)
            and isinstance(node.value, ast.Name)
            and node.value.id == 'Characteristic'):
        return str(node.attr).upper()
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return str(node.value).upper()
    return ''


def _zone_node(call):
    for keyword in getattr(call, 'keywords', ()):
        if keyword.arg == 'zone':
            return keyword.value
    args = getattr(call, 'args', ())
    if len(args) >= 2:
        return args[1]
    return None


def _zone_value(node) -> Optional[float]:
    """A millimetre number from ``ToleranceZone(0.5)`` or a bare literal."""
    if node is None:
        return None
    if (isinstance(node, ast.Constant)
            and isinstance(node.value, (int, float))
            and not isinstance(node.value, bool)):
        return float(node.value)
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
        inner = _zone_value(node.operand)
        return None if inner is None else -inner
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Mult):
        return _zone_value(node.left)
    if isinstance(node, ast.Call):
        if node.args:
            return _zone_value(node.args[0])
        for keyword in getattr(node, 'keywords', ()):
            if keyword.arg in ('value', 'zone'):
                return _zone_value(keyword.value)
    return None


def _is_diametral(node) -> bool:
    if not isinstance(node, ast.Call):
        return False
    for keyword in getattr(node, 'keywords', ()):
        if keyword.arg != 'diametral':
            continue
        value = keyword.value
        if isinstance(value, ast.Constant) and value.value is False:
            return False
        return True
    return False


def _letters_from_keyword(call, name: str) -> tuple[str, ...]:
    for keyword in getattr(call, 'keywords', ()):
        if keyword.arg != name:
            continue
        return _letters_from(keyword.value)
    return ()


def _letters_from(node) -> tuple[str, ...]:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return (node.value,) if node.value.strip() else ()
    if not isinstance(node, (ast.Tuple, ast.List)):
        return ()
    letters = []
    for item in node.elts:
        text = _const_str(item)
        if text:
            letters.append(text)
    return tuple(letters)


def _const_str(node) -> str:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    return ''


def _insert_keyword(source: str, call, keyword: str) -> str:
    """Insert ``keyword`` before the closing paren of ``call``.

    A Declare-tolerance call is multi-line with the closer on its
    own line — the form #839 writes. Dropping ``, composite=`` on
    that empty line is a SyntaxError; the keywords become their
    own indented argument line, matching the #1029 examples.
    """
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
    if not prefix.rstrip():
        indent = '    '
        if line_idx > 0:
            prev = lines[line_idx - 1]
            indent = prev[:len(prev) - len(prev.lstrip())] or indent
            stripped = prev.rstrip()
            if stripped and not stripped.endswith(','):
                lines[line_idx - 1] = stripped + ',' + prev[len(stripped):]
        lines[line_idx] = f'{indent}{keyword}\n{suffix}'
    else:
        lines[line_idx] = prefix + _keyword_insert(prefix, keyword) + suffix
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
