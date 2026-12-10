"""
kenforma.ui.dmmc_emit
=====================
Turn a :class:`~kenforma.ui.dmmc_place.DatumMmcPlacement`
into a diff in the ``.kenforma`` file.

No Qt. The viewport is an editor for the file, never a second
model, so a datum MMC / LMC mark the user kept on a face
ends as ``part.named_face('Cut1.wall').tolerance(...,
datums=('A', 'B', DatumReference('C', Modifier.MMC)))``
(or ``Modifier.LMC``) in the source. Nothing is held in
memory for the file to catch up with.

Where the text goes
-------------------
Onto the last FCF datum — the last element of ``datums=``
on the last top-level ``.tolerance`` that names that face.
#1122 wrote ``modifier=Modifier.MMC`` / ``Modifier.LMC``
on the last FCF *zone*; this leftover is the material
modifier the kernel already records on
``DatumReference``. The two are independent: a frame can
read ``|⌖|⌀0.1 Ⓜ|A|B|C Ⓜ|``. The selector is the named
face the pick named; the kernel resolves it late, so this
write does not need OpenCASCADE. A second MMC or LMC on
that last datum is refused. ``Modifier.RFS`` on an
existing ``DatumReference`` is replaced — RFS is the
default this chrome is naming. A bare letter becomes a
``DatumReference``. Other furniture on that call stays
put: the mark is a datum modifier, not a competing
characteristic. It composes with ``zone=`` (including a
zone ``modifier=``), ``composite=``, ``translation=True``,
and a second characteristic on another call. The Drawings
Ⓜ / Ⓛ furniture stays on Drawings; this chrome does not
claim that glyph.

What it refuses
---------------
Text surgery on a file we do not understand is how an editor eats
someone's work, so this module refuses rather than guesses:

- source that does not parse;
- no ``Part`` in the file;
- no face handle on the placement;
- no ``.tolerance`` on that face yet;
- a last tolerance with no ``datums=`` the editor can mark;
- a last datum that already carries MMC or LMC;
- a last datum whose ``modifier=`` is not MMC, LMC, or RFS;
- a last datum whose letter the editor cannot read.

Every refusal names the fix, and nothing is written when one
fires. This chrome only writes the datum MMC / LMC modifier
Planner locked for Wave 180. Not a redo of #1122 zone
MMC / LMC or #1128 diametral. A missing face is refused
on the placement before this module runs.
"""

from __future__ import annotations

import ast
from dataclasses import dataclass

from kenforma.ui.dmmc_place import KIND_ALIASES, KINDS, DatumMmcPlacement
from kenforma.ui.picking import Refusal
from kenforma.ui.sketch_emit import SourceEdit, _parse, _part_name


@dataclass(frozen=True)
class DatumHint:
    """What the last FCF datum on a face already says."""

    letter: str = ''
    modifier: str = ''

    @property
    def suitable(self) -> bool:
        """True when Mark as datum MMC / LMC can honestly write."""
        return bool(self.letter) and self.modifier not in KINDS


def apply_placement(source: str, placement: DatumMmcPlacement
                    ) -> 'SourceEdit | Refusal':
    """Write ``placement`` into ``source``, or say why it cannot be written."""
    if placement is None or not getattr(placement, 'face', ''):
        return Refusal(
            'No face to mark as datum MMC / LMC.',
            'Right-click a named face and choose Mark as datum MMC / LMC.')

    tree = _parse(source)
    if isinstance(tree, Refusal):
        return tree

    part = _part_name(tree)
    if part is None:
        return Refusal(
            'This file has no Part to mark a tolerance on.',
            'Datum MMC / LMC belongs in the part file — the one with '
            'part = Part(...) — not in an assembly.')

    sites = tolerance_sites(tree, part, placement.face)
    if not sites:
        return Refusal(
            f'{placement.face} has no tolerance to mark as datum MMC / LMC.',
            'Declare a tolerance first, then Mark as datum MMC / LMC.')

    target = sites[-1]
    last = target.last_datum
    if last is None:
        return Refusal(
            f'{placement.face} has no FCF datum the editor can mark.',
            'Give that tolerance a datums= tuple the editor can '
            'read, then Mark as datum MMC / LMC.')

    letter = _datum_letter(last)
    if not letter:
        return Refusal(
            f'{placement.face} has no FCF datum letter the editor can mark.',
            'Write the last datums= entry as a letter or a '
            'DatumReference(...), then Mark as datum MMC / LMC.')

    blocked = _blocking_modifier(last)
    if blocked in KINDS:
        return Refusal(
            f'{placement.face} already has an {blocked} datum.',
            'A datum holds one material modifier. Clear that '
            f'{blocked} first.')
    if blocked:
        return Refusal(
            f'{placement.face} already has a {blocked} datum modifier.',
            'Y14.5 will not stack datum MMC / LMC with that form. '
            f'Clear that {blocked} first.')

    from kenforma.ui.suggest_insert import _ensure_imports

    source, tree, _line, _summary = _ensure_imports(
        source, tree, ['DatumReference', 'Modifier'])
    if not hasattr(tree, 'body'):
        return Refusal(
            'Adding the DatumReference import left the file unreadable.',
            'Fix the import block, then Mark as datum MMC / LMC.')

    sites = tolerance_sites(tree, part, placement.face)
    if not sites or sites[-1].last_datum is None:
        return Refusal(
            f'{placement.face} has no FCF datum the editor can mark.',
            'Give that tolerance a datums= tuple the editor can '
            'read, then Mark as datum MMC / LMC.')
    target = sites[-1]
    last = target.last_datum
    letter = _datum_letter(last) or letter
    text = _replace_span(source, last, flag_text(placement.kind, letter))
    if text == source:
        return Refusal(
            f'{placement.face} has no FCF datum call the editor can mark.',
            'Give that tolerance its own datums= tuple, then '
            'Mark as datum MMC / LMC.')
    return SourceEdit(
        text=text,
        call_line=getattr(last, 'lineno', 0) or 0,
        summary=f'Marked {placement.face} {placement.label}',
    )


def flag_text(kind: str = 'MMC', letter: str = 'A') -> str:
    """The ``DatumReference`` Wave 180 chrome authors on the last datum."""
    name = KIND_ALIASES.get((kind or 'MMC').strip().lower(), 'MMC')
    letter = (letter or 'A').strip().upper() or 'A'
    return f'DatumReference({letter!r}, Modifier.{name})'


def last_datum_hint(source: str, face: str) -> DatumHint:
    """Letter / modifier facts from the last FCF datum."""
    tree = _parse(source)
    if isinstance(tree, Refusal):
        return DatumHint()
    part = _part_name(tree)
    if part is None:
        return DatumHint()
    sites = tolerance_sites(tree, part, face)
    if not sites:
        return DatumHint()
    last = sites[-1].last_datum
    if last is None:
        return DatumHint()
    return DatumHint(
        letter=_datum_letter(last),
        modifier=_datum_modifier(last),
    )


def tolerance_sites(tree, part: str, face: str) -> list:
    """Top-level ``.tolerance`` calls that name ``face``."""
    found = []
    for node in getattr(tree, 'body', ()):
        call = _expr_call(node)
        ident, tol = _tolerance_call(call, part)
        if ident != face or tol is None:
            continue
        found.append(_Site(call=tol, last_datum=_last_datum(tol)))
    return found


class _Site:
    __slots__ = ('call', 'last_datum')

    def __init__(self, call, last_datum) -> None:
        self.call = call
        self.last_datum = last_datum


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


def _datums_node(call):
    """The ``datums=`` value on ``.tolerance`` — not ``composite_datums=``."""
    for keyword in getattr(call, 'keywords', ()):
        if keyword.arg == 'datums':
            return keyword.value
    return None


def _last_datum(call):
    """The last FCF datum node, or ``None`` when the editor cannot mark."""
    node = _datums_node(call)
    if node is None:
        return None
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node if node.value.strip() else None
    if isinstance(node, (ast.Tuple, ast.List)):
        if not node.elts:
            return None
        return node.elts[-1]
    return None


def _is_datum_reference(node) -> bool:
    if not isinstance(node, ast.Call):
        return False
    func = node.func
    if isinstance(func, ast.Name) and func.id == 'DatumReference':
        return True
    return isinstance(func, ast.Attribute) and func.attr == 'DatumReference'


def _datum_letter(node) -> str:
    text = _const_str(node)
    if text:
        return text.strip().upper()
    if not _is_datum_reference(node):
        return ''
    if node.args:
        text = _const_str(node.args[0])
        if text:
            return text.strip().upper()
    for keyword in getattr(node, 'keywords', ()):
        if keyword.arg == 'letter':
            text = _const_str(keyword.value)
            if text:
                return text.strip().upper()
    return ''


def _datum_modifier(node) -> str:
    if not _is_datum_reference(node):
        return ''
    if len(getattr(node, 'args', ())) >= 2:
        return _modifier_name(node.args[1])
    for keyword in getattr(node, 'keywords', ()):
        if keyword.arg == 'modifier':
            return _modifier_name(keyword.value)
    return ''


def _modifier_name(node) -> str:
    if isinstance(node, ast.Attribute):
        return str(node.attr).upper()
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return str(node.value).upper()
    if isinstance(node, ast.Name):
        return str(node.id).upper()
    return 'modifier'


def _blocking_modifier(node) -> str:
    """``MMC`` / ``LMC`` / a stacked form, or ``''``."""
    name = _datum_modifier(node)
    if not name or name == 'RFS':
        return ''
    if name in KINDS:
        return name
    return name.lower()


def _const_str(node) -> str:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    return ''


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
