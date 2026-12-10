"""
kenforma.ui.oah_emit
====================
Turn a :class:`~kenforma.ui.oah_place.OriginArrowheadPlacement`
into a diff in the ``.kenforma`` file.

No Qt. The viewport is an editor for the file, never a second
model, so an origin arrowhead the user kept on a face ends as
``part.named_face('Box.top').dimension(DimensionKind.ORIGIN, …)``
in the source. Nothing is held in memory for the file to catch
up with. The kind is still ``ORIGIN`` — #846 added no new
author switch. This chrome authors the origin-arrowhead
location on an existing CHAIN, not
a second declaration.

Where the text goes
-------------------
Onto the last top-level ``.dimension`` that names that face —
the leftover Mark-as chrome Declare dimension never offered
for an existing CHAIN, and the kind Wave 129 drawings
already consume as ``DimensionKind.ORIGIN``. The selector is
the named face the pick named; the kernel resolves it late, so
this write does not need OpenCASCADE. A second ``ORIGIN``
on the same call is refused — the overlay already paints
one origin arrowhead. A two-face ``CHAIN`` with
``to=`` is required (Y14.5 §1.8.14 is the adjacent-feature
line; the sibling reverse is the origin arrowhead). A
circular size, an angle, a different location stack, a
through-line diameter, or a hole callout is
refused. Other furniture on that call stays put:
the origin arrowhead replaces the chain form, not a
competing tolerance form. The origin arrowhead stays
#846 — inventing a linear span, a baseline, or an
ordinate is those kinds' job, not this rewrite.
LINEAR → ORIGIN stays #1289. ORIGIN → LINEAR stays
#1353. CHAIN → LINEAR stays #1364. CHAIN → ORIGIN
is this row: the first unused sibling reverse after
#1402 closed the specialized → generic series.

What it refuses
---------------
Text surgery on a file we do not understand is how an editor eats
someone's work, so this module refuses rather than guesses:

- source that does not parse;
- no ``Part`` in the file;
- no face handle on the placement;
- no ``.dimension`` on that face yet;
- a call that is already ``ORIGIN``;
- a call whose kind is not ``CHAIN``;
- a call that has no ``to=`` other face.

Every refusal names the fix, and nothing is written when one
fires. This chrome only rewrites the kind that paints the
origin arrowhead from a chain. Not a redo of #1402
linear span, #1392 circular leader, #1384 rim leader,
#1379 arrowed span, #1372 dimension line, #1364 offset
span, #1353 linear form, #1348 diametral form, #1339
radial, #1331 angular arc, #1325 hole callout, #1319
through-line diameter, #1309 ordinate form, #1300
baseline form, #1295 chain form, #1289 origin circle,
#1252 diametral size, #1128 FCF diametral, #846 origin
overlay, or #834 chain overlay. DualBrep / CADFS parked;
Decision 9 held. A missing face is refused on the
placement before this module runs.
"""

from __future__ import annotations

import ast
from dataclasses import dataclass

from kenforma.ui.oah_place import OriginArrowheadPlacement
from kenforma.ui.picking import Refusal
from kenforma.ui.sketch_emit import SourceEdit, _parse, _part_name


#: Y14.5 §1.8.14 chain form — the two-face
#: adjacent-feature line whose sibling reverse
#: is the origin arrowhead.
_ORIGIN_ARROWHEAD_SOURCE_KIND = 'CHAIN'


@dataclass(frozen=True)
class DimensionHint:
    """What the last ``.dimension`` on a face already says."""

    kind: str = ''
    has_to: bool = False

    @property
    def is_chain_location(self) -> bool:
        """True when the kind is a two-face chain location."""
        return self.kind == _ORIGIN_ARROWHEAD_SOURCE_KIND

    @property
    def suitable(self) -> bool:
        """True when Mark as origin arrowhead can honestly write."""
        return self.is_chain_location and self.has_to


def apply_placement(source: str, placement: OriginArrowheadPlacement
                    ) -> 'SourceEdit | Refusal':
    """Write ``placement`` into ``source``, or say why it cannot be written."""
    if placement is None or not getattr(placement, 'face', ''):
        return Refusal(
            'No face to mark as origin arrowhead.',
            'Right-click a named face and choose Mark as origin '
            'arrowhead.')

    tree = _parse(source)
    if isinstance(tree, Refusal):
        return tree

    part = _part_name(tree)
    if part is None:
        return Refusal(
            'This file has no Part to mark a dimension on.',
            'Origin arrowhead belongs in the part file — the one '
            'with part = Part(...) — not in an assembly.')

    sites = dimension_sites(tree, part, placement.face)
    if not sites:
        return Refusal(
            f'{placement.face} has no dimension to mark as '
            'origin arrowhead.',
            'Declare a dimension first, then Mark as origin '
            'arrowhead.')

    target = sites[-1]
    kind_name = _kind_name(target.call)
    if kind_name == 'ORIGIN':
        return Refusal(
            f'{placement.face} already has an origin arrowhead.',
            'A dimension holds one origin arrowhead. Clear '
            'ORIGIN first.')
    if kind_name and kind_name != _ORIGIN_ARROWHEAD_SOURCE_KIND:
        return Refusal(
            f'{placement.face} has a {kind_name.lower()} dimension.',
            'Y14.5 §1.8.12 letters the origin arrowhead on a '
            'chain location — pick a CHAIN with to=, not a '
            f'{kind_name.lower()}.')
    if not kind_name:
        return Refusal(
            f'{placement.face} has no chain location to mark as '
            'origin arrowhead.',
            'Y14.5 §1.8.12 letters the origin arrowhead on a '
            'chain location. Declare a CHAIN with to= first.')
    if not _has_to(target.call):
        return Refusal(
            f'{placement.face} has no other face to mark as origin arrowhead.',
            'Y14.5 §1.8.14 names two adjacent features. Give that '
            'CHAIN a to= first.')

    text = _rewrite_kind(source, target.call)
    if text == source:
        return Refusal(
            f'{placement.face} has no dimension call the editor can mark.',
            'Give that dimension its own top-level call, then '
            'Mark as origin arrowhead.')
    return SourceEdit(
        text=text,
        call_line=getattr(target.call, 'lineno', 0) or 0,
        summary=f'Marked {placement.face} {placement.label}',
    )


def kind_text() -> str:
    """The kind #846 consumes — no new author switch."""
    return 'DimensionKind.ORIGIN'


def last_dimension_hint(source: str, face: str) -> DimensionHint:
    """Kind / to= facts from the last ``.dimension`` on ``face``."""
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
        has_to=_has_to(call),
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
    """``CHAIN`` / ``ORIGIN`` / … from a kind node, else empty."""
    kind = _kind_node(call)
    if isinstance(kind, ast.Attribute):
        return kind.attr
    if isinstance(kind, ast.Constant) and isinstance(kind.value, str):
        return kind.value.upper()
    return ''


def _kind_node(call):
    """A ``kind=`` keyword, else the first positional kind."""
    for keyword in getattr(call, 'keywords', ()):
        if keyword.arg == 'kind':
            return keyword.value
    args = getattr(call, 'args', ())
    if args:
        return args[0]
    return None


def _has_to(call) -> bool:
    """True when the call already names the other face."""
    return _is_present_value(call, 'to')


def _is_present_value(call, name: str) -> bool:
    """A keyword whose value is not the literal ``None`` / ``False`` / ``''``."""
    for keyword in getattr(call, 'keywords', ()):
        if keyword.arg != name:
            continue
        value = keyword.value
        if isinstance(value, ast.Constant) and value.value in (None, False, ''):
            return False
        return True
    return False


def _const_str(node) -> str:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    return ''


def _rewrite_kind(source: str, call) -> str:
    """Replace the kind node with ``ORIGIN``, keeping the author's spelling."""
    kind = _kind_node(call)
    if kind is None:
        return source
    replacement = _origin_kind_text(kind)
    if not replacement:
        return source
    return _replace_span(source, kind, replacement)


def _origin_kind_text(kind) -> str:
    """``DimensionKind.ORIGIN`` or a string form matching ``kind``."""
    if isinstance(kind, ast.Attribute):
        owner = kind.value
        if isinstance(owner, ast.Name) and owner.id:
            return f'{owner.id}.ORIGIN'
        return ''
    if isinstance(kind, ast.Constant) and isinstance(kind.value, str):
        raw = kind.value
        if raw.isupper():
            spelled = 'ORIGIN'
        elif raw[:1].isupper():
            spelled = 'Origin'
        else:
            spelled = 'origin'
        return f"'{spelled}'"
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
