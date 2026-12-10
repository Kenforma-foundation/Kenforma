"""
kenforma.ui.mate_drag
=====================
First slice of the mate triad / manipulator: drag a ``mate_distance``
gap, and the constant behind it changes.

No Qt import. The same split as :mod:`kenforma.ui.feature_drag` — this
module finds the literal **by the mate's name**; 
:func:`kenforma.ui.dimension_drag.rewrite_length` is the shared write.

**The viewport is an editor for the file, never a second model.** The
parts do not slide while the drag is happening; what the user ends up
looking at is the re-run of the edited assembly file.

Why this is the first slice
---------------------------
SolidWorks / NX / Fusion all have a 3-axis triad. Kenforma does not,
and this is not that. One scoped handle: the signed gap on a
``mate_distance`` (kernel kind OFFSET). Coincident, concentric, angle,
fixed, parallel, perpendicular and tangent have no single length a
drag could mean. A full triad, a mate timeline, and a richer palette
are later.

Item 5's rule, on a mate
------------------------
A dragged *dimension* has only a number to go on and has to search
the file, refusing when two match. A dragged *mate names its own
parameter*: ``rod_lever_arm``'s distance is whatever
``assembly.mate_distance(..., distance=GAP, name='rod_lever_arm')``
was handed, so there is nothing to search and nothing to
disambiguate.

    distance = GAP            → GAP's assignment is rewritten
    distance = 0.25 * inch    → promoted into a constant, then rewritten
    distance = GAP / 2        → refused, naming the expression
    (no distance= at all)     → refused, with the keyword to add

Signed gaps are first-class: a positive distance separates along
``face_a``'s normal, and a negative one puts the second part on the
other side. Dragging through zero is allowed. Feature depth is not
signed; this is.

Current-document only
---------------------
The mate lives in the assembly file in the editor. This never writes
an inserted part file. Cross-file write-back is Andrew's gate
(dimension-drag on a ``.kendraw``), and inventing a second one is
out of scope.

Deprecated ``mate_offset`` is recognised so an old spelling still
drags; the keyword it takes is ``offset=``.
"""

from __future__ import annotations

import ast
from typing import Optional

from kenforma.ui.dimension_drag import (
    ParameterEdit, _lengths, format_magnitude, rewrite_length,
)
from kenforma.ui.picking import Refusal

#: The length keyword of each draggable mate call.
#:
#: ``mate_distance`` is the first-slice handle. ``mate_offset`` is the
#: deprecated spelling of the same call. Angle, coincident, concentric
#: and the rest are deliberately absent — they have no single length.
DISTANCE_PARAMETER = {
    'mate_distance': 'distance',
    'mate_offset':   'offset',
}

#: Kernel ``MateType`` names that carry ``offset_si`` as a gap.
OFFSET_KIND_NAMES = frozenset({'OFFSET', 'DISTANCE'})

#: SI metres → model millimetres. ``MateConstraint.offset_si`` is
#: metres; every other drag in this seat speaks millimetres.
_M_TO_MM = 1000.0


def _kind_name(mate) -> str:
    """``OFFSET`` from a ``MateType``, a string, or ''."""
    kind = getattr(mate, 'kind', None)
    name = getattr(kind, 'name', kind)
    return str(name or '').upper()


def draggable_parameter(mate) -> Optional[str]:
    """``'distance'`` when ``mate`` is a distance/offset mate, else None."""
    if _kind_name(mate) in OFFSET_KIND_NAMES:
        return 'distance'
    return None


def mate_distance_mm(mate) -> Optional[float]:
    """``mate``'s current gap in model mm, or None.

    Read off the built constraint rather than off the source: the
    source says ``GAP`` and the run says 6.35 mm, and it is the run
    the user is looking at. A missing ``offset_si`` is None — guessing
    zero would write a flush mate the author never asked for.
    """
    if draggable_parameter(mate) is None:
        return None
    value = getattr(mate, 'offset_si', None)
    if value is None:
        return None
    try:
        return float(value) * _M_TO_MM
    except (TypeError, ValueError):
        return None


def distance_mates(assembly) -> list:
    """The built distance/offset mates on ``assembly``, in list order.

    Nameless mates are kept: the default-target helper needs the count,
    and a drag without a ``name=`` is refused later with the keyword
    to add.
    """
    mates = list(getattr(assembly, 'mates', ()) or ())
    return [m for m in mates if draggable_parameter(m) is not None]


def default_draggable_mate(assembly, selected_name: str = '') -> str:
    """The mate a drag would rewrite, or ''.

    A selected distance mate wins. Otherwise the only distance mate
    in the assembly is the target — one handle, one gap, nothing to
    pick. Two or more without a selection is '' rather than a guess.
    """
    found = distance_mates(assembly)
    if selected_name:
        for mate in found:
            if getattr(mate, 'name', '') == selected_name:
                return selected_name
    named = [m for m in found if getattr(m, 'name', '')]
    if len(named) == 1:
        return named[0].name
    return ''


def _parse(source: str):
    try:
        return ast.parse(source)
    except SyntaxError as exc:
        return Refusal(
            f'{exc.msg} on line {exc.lineno} of this file.',
            'A mate cannot be rewritten in source that does not parse. '
            'Fix the error and run again (F5).')


def _mate_calls(tree) -> list:
    """``(name, method, call)`` for every module-scope distance mate.

    Named by ``name=`` when present. A call without one is recorded
    with ``None`` so the "no such mate" refusal can still see it was
    a distance call, just not an addressable one.
    """
    found = []
    for node in tree.body:
        value = None
        if isinstance(node, ast.Assign) and len(node.targets) == 1 \
                and isinstance(node.targets[0], ast.Name):
            value = node.value
        elif isinstance(node, ast.Expr):
            value = node.value
        if not isinstance(value, ast.Call):
            continue
        func = value.func
        if not (isinstance(func, ast.Attribute)
                and func.attr in DISTANCE_PARAMETER):
            continue
        named = next((k.value.value for k in value.keywords
                      if k.arg == 'name' and isinstance(k.value, ast.Constant)
                      and isinstance(k.value.value, str)), None)
        found.append((named, func.attr, value))
    return found


def apply_drag(source: str, mate_name: str, new_distance_mm: float,
               *, label: str = '') -> 'ParameterEdit | Refusal':
    """Set ``mate_name``'s gap to ``new_distance_mm`` in ``source``.

    ``label`` is what to call the mate in a message; it defaults to
    its name, which is what an author reads in the assembly mate list.

    The edit lands in *this* file. An inserted part is a different
    file and is never opened here.
    """
    label = label or mate_name or 'that mate'
    tree = _parse(source)
    if isinstance(tree, Refusal):
        return tree

    if not mate_name:
        return Refusal(
            'No distance mate is selected.',
            'Click a distance mate in the assembly list first, or write '
            'exactly one mate_distance in this file.')

    matches = [(method, call) for (n, method, call) in _mate_calls(tree)
               if n == mate_name]
    if not matches:
        return Refusal(
            f'No call in this file makes {label}.',
            f'A drag rewrites the mate_distance that named it, and this '
            f'file has none named {mate_name!r} at module scope — it '
            f'was made in a loop, or in a function. Give it its own '
            f'call first.')
    if len(matches) > 1:
        return Refusal(
            f'This file makes {label} more than once.',
            'Two mates with the same name is a file the solver will '
            'disagree with. Rename one and drag again.')

    method, call = matches[0]
    parameter = DISTANCE_PARAMETER[method]
    keyword = next((k for k in call.keywords if k.arg == parameter), None)
    if keyword is None:
        return Refusal(
            f'{label} has no {parameter}= to rewrite.',
            f'Adding a keyword to somebody\'s call is more surgery than '
            f'a drag should do. Add '
            f'{parameter}={format_magnitude(new_distance_mm)} * mm to '
            f'the call, or a constant holding it, and drag again.')

    lengths = {id(q.node): q for q in _lengths(tree)}

    if isinstance(keyword.value, ast.Name):
        name = keyword.value.id
        assignments = [n for n in tree.body
                       if isinstance(n, ast.Assign)
                       and any(isinstance(t, ast.Name) and t.id == name
                               for t in n.targets)]
        if not assignments:
            return Refusal(
                f"{label}'s {parameter} is {name}, which is not assigned "
                f'at module scope in this file.',
                f'Rewriting it would change something this file does not '
                f'own. Assign {name} here, or pass a length directly, '
                f'and drag again.')
        if len(assignments) > 1:
            lines = ', '.join(str(a.lineno) for a in assignments)
            return Refusal(
                f"{label}'s {parameter} is {name}, and this file assigns "
                f'{name} on more than one line ({lines}).',
                'Rewriting it would have to choose one of them. Leave a '
                'single assignment and drag again.')
        found = lengths.get(id(assignments[0].value))
        if found is None:
            return Refusal(
                f'{name} is not a plain length: '
                f'{ast.get_source_segment(source, assignments[0].value)}.',
                f'A dragged mate writes one number, so {name} has to '
                f'be a number and a unit — {name} = 0.25 * inch — and '
                f'nothing else. Give {label} its own constant instead of '
                f'editing this one.')
        return rewrite_length(source, tree, found, float(new_distance_mm),
                              label=label)

    found = lengths.get(id(keyword.value))
    if found is not None:
        return rewrite_length(source, tree, found, float(new_distance_mm),
                              label=label)

    return Refusal(
        f"{label}'s {parameter} is computed, not a length: "
        f'{ast.get_source_segment(source, keyword.value)}.',
        'Dragging it would have to guess which part of that expression '
        'you meant. Replace it with a length, or with one name holding '
        'one, and drag again.')


__all__ = [
    'DISTANCE_PARAMETER', 'OFFSET_KIND_NAMES',
    'apply_drag', 'default_draggable_mate', 'distance_mates',
    'draggable_parameter', 'mate_distance_mm',
]
