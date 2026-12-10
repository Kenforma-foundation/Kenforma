"""
kenforma.ui.mmc_emit
====================
Turn a :class:`~kenforma.ui.mmc_place.MmcPlacement`
into a diff in the ``.kenforma`` file.

No Qt. The viewport is an editor for the file, never a second
model, so an MMC / LMC mark the user kept on a face ends as
``part.named_face('Cut1.wall').tolerance(...,
ToleranceZone(..., modifier=Modifier.MMC))`` (or
``Modifier.LMC``) in the source. Nothing is held in
memory for the file to catch up with.

Where the text goes
-------------------
Onto the last FCF zone — the ``ToleranceZone(...)``
that is the zone of the last top-level ``.tolerance``
that names that face. #1116 wrote ``average=True`` on
the last size or location ``.dimension``; this leftover
is the material modifier the kernel already records on
``ToleranceZone``. The selector is the named face the
pick named; the kernel resolves it late, so this write
does not need OpenCASCADE. A second ``modifier=`` MMC
or LMC on that zone is refused. ``modifier=Modifier.RFS``
is replaced — RFS is the default this chrome is naming.
Other furniture on that call stays put: the mark is a
zone modifier, not a competing characteristic. It
composes with ``datums=``, ``composite=``,
``translation=True``, and a second characteristic on
another call. A size-or-location ``average=True`` on
``.dimension`` is a different call — #1116 already
authors that. The Drawings Ⓜ / Ⓛ furniture stays on
Drawings; this chrome does not claim that glyph.

What it refuses
---------------
Text surgery on a file we do not understand is how an editor eats
someone's work, so this module refuses rather than guesses:

- source that does not parse;
- no ``Part`` in the file;
- no face handle on the placement;
- no ``.tolerance`` on that face yet;
- a last tolerance whose zone is not a ``ToleranceZone(...)``
  call the editor can mark;
- a zone that already carries ``modifier=`` MMC or LMC;
- a zone whose ``modifier=`` is not MMC, LMC, or RFS.

Every refusal names the fix, and nothing is written when one
fires. This chrome only writes the MMC / LMC modifier Planner
locked for Wave 178. Not a redo of #1116 average or #1110
unit-basis. A missing face is refused on the placement
before this module runs.
"""

from __future__ import annotations

import ast
from dataclasses import dataclass

from kenforma.ui.mmc_place import KIND_ALIASES, KINDS, MmcPlacement
from kenforma.ui.picking import Refusal
from kenforma.ui.sketch_emit import SourceEdit, _parse, _part_name


@dataclass(frozen=True)
class ZoneHint:
    """What the last FCF zone on a face already says."""

    characteristic: str = ''
    modifier: str = ''

    @property
    def suitable(self) -> bool:
        """True when Mark as MMC / LMC can honestly write the modifier."""
        return bool(self.characteristic) and self.modifier not in KINDS


def apply_placement(source: str, placement: MmcPlacement
                    ) -> 'SourceEdit | Refusal':
    """Write ``placement`` into ``source``, or say why it cannot be written."""
    if placement is None or not getattr(placement, 'face', ''):
        return Refusal(
            'No face to mark as MMC / LMC.',
            'Right-click a named face and choose Mark as MMC / LMC.')

    tree = _parse(source)
    if isinstance(tree, Refusal):
        return tree

    part = _part_name(tree)
    if part is None:
        return Refusal(
            'This file has no Part to mark a tolerance on.',
            'MMC / LMC belongs in the part file — the one with '
            'part = Part(...) — not in an assembly.')

    sites = tolerance_sites(tree, part, placement.face)
    if not sites:
        return Refusal(
            f'{placement.face} has no tolerance to mark as MMC / LMC.',
            'Declare a tolerance first, then Mark as MMC / LMC.')

    target = sites[-1]
    if target.zone is None:
        return Refusal(
            f'{placement.face} has no FCF zone the editor can mark.',
            'Give that tolerance a ToleranceZone(...) call, then '
            'Mark as MMC / LMC.')

    blocked = _blocking_modifier(target.zone)
    if blocked in KINDS:
        return Refusal(
            f'{placement.face} already has an {blocked} zone.',
            'A zone holds one material modifier. Clear that '
            f'{blocked} first.')
    if blocked:
        return Refusal(
            f'{placement.face} already has a {blocked} zone modifier.',
            'Y14.5 will not stack MMC / LMC with that form. '
            f'Clear that {blocked} first.')

    from kenforma.ui.suggest_insert import _ensure_imports

    source, tree, _line, _summary = _ensure_imports(source, tree, ['Modifier'])
    if not hasattr(tree, 'body'):
        return Refusal(
            'Adding the Modifier import left the file unreadable.',
            'Fix the import block, then Mark as MMC / LMC.')

    sites = tolerance_sites(tree, part, placement.face)
    if not sites or sites[-1].zone is None:
        return Refusal(
            f'{placement.face} has no FCF zone the editor can mark.',
            'Give that tolerance a ToleranceZone(...) call, then '
            'Mark as MMC / LMC.')
    target = sites[-1]
    keyword = flag_text(placement.kind)
    existing = _modifier_node(target.zone)
    if existing is not None and _modifier_name(target.zone) == 'RFS':
        text = _replace_span(source, existing, f'Modifier.{placement.kind}')
    else:
        text = _insert_keyword(source, target.zone, keyword)
    if text == source:
        return Refusal(
            f'{placement.face} has no FCF zone call the editor can mark.',
            'Give that zone its own ToleranceZone(...) call, then '
            'Mark as MMC / LMC.')
    return SourceEdit(
        text=text,
        call_line=getattr(target.zone, 'lineno', 0) or 0,
        summary=f'Marked {placement.face} {placement.label}',
    )


def flag_text(kind: str = 'MMC') -> str:
    """The keyword Wave 178 chrome authors on ``ToleranceZone``."""
    name = KIND_ALIASES.get((kind or 'MMC').strip().lower(), 'MMC')
    return f'modifier=Modifier.{name}'


def last_zone_hint(source: str, face: str) -> ZoneHint:
    """Characteristic / modifier facts from the last FCF zone."""
    tree = _parse(source)
    if isinstance(tree, Refusal):
        return ZoneHint()
    part = _part_name(tree)
    if part is None:
        return ZoneHint()
    sites = tolerance_sites(tree, part, face)
    if not sites:
        return ZoneHint()
    target = sites[-1]
    return ZoneHint(
        characteristic=_characteristic_name(target.call),
        modifier=_modifier_name(target.zone) if target.zone is not None else '',
    )


def tolerance_sites(tree, part: str, face: str) -> list:
    """Top-level ``.tolerance`` calls that name ``face``."""
    found = []
    for node in getattr(tree, 'body', ()):
        call = _expr_call(node)
        ident, tol = _tolerance_call(call, part)
        if ident != face or tol is None:
            continue
        found.append(_Site(call=tol, zone=_zone_call(tol)))
    return found


class _Site:
    __slots__ = ('call', 'zone')

    def __init__(self, call, zone) -> None:
        self.call = call
        self.zone = zone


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


def _zone_call(call):
    """The last FCF ``ToleranceZone(...)`` on ``.tolerance``."""
    node = None
    for keyword in getattr(call, 'keywords', ()):
        if keyword.arg == 'zone':
            node = keyword.value
            break
    if node is None:
        args = getattr(call, 'args', ())
        node = args[1] if len(args) >= 2 else None
    if not _is_tolerance_zone(node):
        return None
    return node


def _is_tolerance_zone(node) -> bool:
    if not isinstance(node, ast.Call):
        return False
    func = node.func
    if isinstance(func, ast.Name) and func.id == 'ToleranceZone':
        return True
    return isinstance(func, ast.Attribute) and func.attr == 'ToleranceZone'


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


def _modifier_node(call):
    for keyword in getattr(call, 'keywords', ()):
        if keyword.arg == 'modifier':
            return keyword.value
    return None


def _modifier_name(call) -> str:
    node = _modifier_node(call)
    if node is None:
        return ''
    if isinstance(node, ast.Attribute):
        return str(node.attr).upper()
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return str(node.value).upper()
    if isinstance(node, ast.Name):
        return str(node.id).upper()
    return 'modifier'


def _blocking_modifier(call) -> str:
    """``MMC`` / ``LMC`` / a stacked form, or ``''``."""
    name = _modifier_name(call)
    if not name or name == 'RFS':
        return ''
    if name in KINDS:
        return name
    return name.lower()


def _const_str(node) -> str:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    return ''


def _insert_keyword(source: str, call, keyword: str) -> str:
    """Insert ``keyword`` before the closing paren of ``call``.

    A Declare-tolerance zone is often multi-line with the closer
    on its own line — the form #839 writes. Dropping
    ``, modifier=`` on that empty line is a SyntaxError; the
    keyword becomes its own indented argument line, matching
    the #1029 examples.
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


def _replace_span(source: str, node, new_text: str) -> str:
    """Replace ``node``'s source span with ``new_text``."""
    start_line = getattr(node, 'lineno', None)
    end_line = getattr(node, 'end_lineno', None)
    start_col = getattr(node, 'col_offset', None)
    end_col = getattr(node, 'end_col_offset', None)
    if None in (start_line, end_line, start_col, end_col):
        return source
    lines = source.split('\n')
    if start_line < 1 or end_line > len(lines):
        return source
    start_idx = start_line - 1
    end_idx = end_line - 1
    if start_idx == end_idx:
        line = lines[start_idx]
        lines[start_idx] = line[:start_col] + new_text + line[end_col:]
    else:
        first = lines[start_idx][:start_col] + new_text
        last = lines[end_idx][end_col:]
        lines[start_idx:end_idx + 1] = [first + last]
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
