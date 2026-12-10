"""
kenforma.ui.msz_emit
====================
Turn a :class:`~kenforma.ui.msz_place.MmcSizePlacement`
into a diff in the ``.kenforma`` file.

No Qt. The viewport is an editor for the file, never a second
model, so an MMC / LMC size mark the user kept on a face ends
as ``part.named_face('Box.top').dimension(..., mmc=True)``
(or ``lmc=True``) in the source. Nothing is held in memory
for the file to catch up with.

Where the text goes
-------------------
Onto the last top-level ``.dimension`` that names that face —
the leftover #1122 named for the FCF zone, and the stamp Wave
178 drawings already consume as ``DeclaredDimension.mmc`` /
``DeclaredDimension.lmc``. The selector is the named face
the pick named; the kernel resolves it late, so this write
does not need OpenCASCADE. A second ``mmc`` or ``lmc`` on
the same call is refused. ``mmc=False`` / ``lmc=False`` is
replaced — the default this chrome is naming. A kind that
is not a size or angle is refused (Y14.5 letters Ⓜ / Ⓛ
on ``LINEAR`` / ``RADIAL`` / ``DIAMETER`` / ``DIAMETRAL`` /
``ANGULAR``; a location stack or a hole callout is not this
note). Other furniture on that call stays put: the mark is
a material-condition note, not a competing size-form
prefix. It composes with ``places=N``, ``plus_minus=``,
``diametral=True``, and the rest of the furniture the size
already letters. A zone ``modifier=Modifier.MMC`` on
``.tolerance`` is a different call — #1122 already authors
that. The Drawings Ⓜ / Ⓛ furniture stays on Drawings;
this chrome does not claim that glyph.

What it refuses
---------------
Text surgery on a file we do not understand is how an editor eats
someone's work, so this module refuses rather than guesses:

- source that does not parse;
- no ``Part`` in the file;
- no face handle on the placement;
- no ``.dimension`` on that face yet;
- a call that already carries ``mmc`` or ``lmc`` true;
- a call whose kind is not ``LINEAR``, ``RADIAL``,
  ``DIAMETER``, ``DIAMETRAL``, or ``ANGULAR``.

Every refusal names the fix, and nothing is written when one
fires. This chrome only writes the MMC / LMC size flag
Planner locked for Wave 196. Not a redo of #1122 Mark as
MMC / LMC on FCF zone, #1252 diametral size, #1239
asymmetric plus/minus, or #1225 plus-minus. DualBrep /
CADFS parked; Decision 9 held. A missing face is refused
on the placement before this module runs.
"""

from __future__ import annotations

import ast
from dataclasses import dataclass

from kenforma.ui.msz_place import (
    KIND_ALIASES, KIND_LABELS, KINDS, MmcSizePlacement,
)
from kenforma.ui.picking import Refusal
from kenforma.ui.sketch_emit import SourceEdit, _parse, _part_name


#: Y14.5 MMC / LMC size — ``Ⓜ`` / ``Ⓛ`` on a size or angle.
#: A location stack or a hole callout is not this note.
_MMC_LMC_SIZE_KINDS = frozenset({
    'LINEAR',
    'RADIAL',
    'DIAMETER',
    'DIAMETRAL',
    'ANGULAR',
})


@dataclass(frozen=True)
class DimensionHint:
    """What the last ``.dimension`` on a face already says."""

    kind: str = ''
    has_mmc: bool = False
    has_lmc: bool = False

    @property
    def is_size_or_angle(self) -> bool:
        """True when the kind is a size or an angle."""
        return self.kind in _MMC_LMC_SIZE_KINDS

    @property
    def has_material(self) -> bool:
        """True when the last call already carries MMC or LMC."""
        return self.has_mmc or self.has_lmc

    @property
    def suitable(self) -> bool:
        """True when Mark as MMC / LMC size can honestly write."""
        return self.is_size_or_angle and not self.has_material


def apply_placement(source: str, placement: MmcSizePlacement
                    ) -> 'SourceEdit | Refusal':
    """Write ``placement`` into ``source``, or say why it cannot be written."""
    if placement is None or not getattr(placement, 'face', ''):
        return Refusal(
            'No face to mark as MMC / LMC size.',
            'Right-click a named face and choose Mark as MMC / LMC size.')

    tree = _parse(source)
    if isinstance(tree, Refusal):
        return tree

    part = _part_name(tree)
    if part is None:
        return Refusal(
            'This file has no Part to mark a dimension on.',
            'MMC / LMC size belongs in the part file — the one with '
            'part = Part(...) — not in an assembly.')

    sites = dimension_sites(tree, part, placement.face)
    if not sites:
        return Refusal(
            f'{placement.face} has no dimension to mark as MMC / LMC size.',
            'Declare a dimension first, then Mark as MMC / LMC size.')

    target = sites[-1]
    already = _existing_material(target.call)
    if already:
        already_label = KIND_LABELS[already]
        return Refusal(
            f'{placement.face} already has a {already_label}.',
            'A dimension holds one material-condition mark. Clear that '
            f'{already_label} first.')
    if not _is_mmc_lmc_size_kind(target.call):
        kind_name = _kind_name(target.call)
        if kind_name:
            return Refusal(
                f'{placement.face} has a {kind_name.lower()} dimension.',
                'Y14.5 letters Ⓜ / Ⓛ on a size or angle — pick a '
                'linear, radial, diameter, diametral, or angular '
                f'size, not a {kind_name.lower()}.')
        return Refusal(
            f'{placement.face} has no size or angle to mark as '
            'MMC / LMC size.',
            'Y14.5 letters Ⓜ / Ⓛ on a size or angle. Declare a '
            'linear, radial, diameter, diametral, or angular size first.')

    existing = _flag_node(target.call, placement.kind)
    if existing is not None and not _is_true_flag(target.call, placement.kind):
        text = _replace_span(source, existing, 'True')
    else:
        text = _insert_keyword(source, target.call, flag_text(placement.kind))
    if text == source:
        return Refusal(
            f'{placement.face} has no dimension call the editor can mark.',
            'Give that dimension its own top-level call, then '
            'Mark as MMC / LMC size.')
    return SourceEdit(
        text=text,
        call_line=getattr(target.call, 'lineno', 0) or 0,
        summary=f'Marked {placement.face} {placement.label}',
    )


def flag_text(kind: str = 'mmc') -> str:
    """The keyword Wave 196 chrome authors on ``.dimension``."""
    name = KIND_ALIASES.get((kind or 'mmc').strip().lower(), 'mmc')
    return f'{name}=True'


def last_dimension_hint(source: str, face: str) -> DimensionHint:
    """Kind / MMC / LMC facts from the last ``.dimension`` on ``face``."""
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
        has_mmc=_is_true_flag(call, 'mmc'),
        has_lmc=_is_true_flag(call, 'lmc'),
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


def _is_mmc_lmc_size_kind(call) -> bool:
    """True when the call's kind is a size or an angle."""
    return _kind_name(call) in _MMC_LMC_SIZE_KINDS


def _existing_material(call) -> str:
    """``mmc`` or ``lmc`` when that flag is already true, else empty."""
    for name in KINDS:
        if _is_true_flag(call, name):
            return name
    return ''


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


def _flag_node(call, name: str):
    for keyword in getattr(call, 'keywords', ()):
        if keyword.arg == name:
            return keyword.value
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
    """Insert ``keyword`` before the closing paren of ``call``.

    A Declare-dimension call is often multi-line with the closer
    on its own line — the form #839 writes. Dropping
    ``, mmc=`` on that empty line is a SyntaxError; the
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
