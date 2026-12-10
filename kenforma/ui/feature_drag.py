"""
kenforma.ui.feature_drag
========================
U1 item 5: drag a feature's length in the 3D view, and the constant
behind it changes.

No Qt import, no OpenCASCADE — the same split as
:mod:`kenforma.ui.view_drag` and :mod:`kenforma.ui.dimension_drag`.

**The viewport is an editor for the file, never a second model.** The
face does not move while the drag is happening; what the user ends up
looking at is the re-run of the edited file.

Item 3's rule, reached by name
------------------------------
The outline says item 5 "emits the same single-named-constant edit as
item 3, so it inherits that rule and its refusals exactly", and it does
— :func:`kenforma.ui.dimension_drag.rewrite_length` is the shared half.
What differs is how the literal is *found*, and this way is the stronger
of the two:

* a dragged **dimension** has only a number to go on, so it searches the
  whole part for a length that equals it, and refuses when two do;
* a dragged **feature** names its own parameter. ``Boss1``'s depth is
  whatever ``part.extrude(..., depth=THICK, name='Boss1')`` was handed,
  so there is nothing to search and nothing to disambiguate — a second
  constant that happens to be equal is simply not this one.

So the ambiguity refusal that item 3 needs does not exist here, and the
"no length in this part is that" refusal does not either. What is left
is the shape of the parameter itself::

    depth = THICK          → THICK's assignment is rewritten
    depth = 0.25 * inch    → promoted into a constant, then rewritten
    depth = THICK / 2      → refused, naming the expression
    (no depth= at all)     → refused, with the keyword to add

Which features can be dragged
-----------------------------
:data:`LENGTH_PARAMETER` — the one keyword of each feature kind that is
a length. A kind that is not in it has nothing a drag could mean:
``revolve`` takes an angle, ``mirror`` takes a plane, and a ``sketch``
takes neither. Adding a kind is one line, and the test that lists them
is the reminder to think about whether the gesture makes sense for it.
"""

from __future__ import annotations

import ast
from typing import Optional

from kenforma.ui.dimension_drag import (
    ParameterEdit, _lengths, _parse, format_magnitude, rewrite_length,
)
from kenforma.ui.picking import Refusal

#: The length keyword of each draggable feature kind.
#:
#: ``extrude`` and ``cut_extrude`` are the two the outline names.
#: ``fillet``, ``chamfer`` and ``pattern_linear`` are here because their
#: single length is exactly as unambiguous and the code is the same;
#: ``revolve`` (an angle), ``sweep`` and ``loft`` (a path), the booleans
#: and ``sketch`` are deliberately absent.
LENGTH_PARAMETER = {
    'extrude':        'depth',
    'cut_extrude':    'depth',
    'fillet':         'radius',
    'chamfer':        'distance',
    'pattern_linear': 'spacing',
}

#: Model millimetres a feature may not go below. Zero depth is not a
#: feature and a negative one is a different feature; either way the
#: message here is better than the one the kernel would give.
MIN_LENGTH_MM = 1.0e-3


def draggable_parameter(feature) -> Optional[str]:
    """The length keyword of ``feature``, or None if it has none."""
    return LENGTH_PARAMETER.get(str(getattr(feature, 'kind', '')))


def feature_length_mm(feature) -> Optional[float]:
    """``feature``'s current length in model mm, or None.

    Read off the built feature rather than off the source: the source
    says ``THICK`` and the run says 6.35 mm, and it is the run the user
    is looking at. A parameter that is not a length quantity — a plain
    float from an older file — comes back None, and the caller refuses
    rather than guessing what unit it was in.
    """
    parameter = draggable_parameter(feature)
    if parameter is None:
        return None
    value = (getattr(feature, 'params', None) or {}).get(parameter)
    try:
        return float(value.to('mm').magnitude)
    except (AttributeError, TypeError, ValueError):
        return None


def _feature_calls(tree) -> list:
    """``(name, kind, call)`` for every module-scope feature call.

    A feature is named by its ``name=`` keyword when it has one, and by
    the variable it was bound to otherwise — ``Boss1 = part.extrude(...)``
    without a ``name=`` is how several shipped examples read, and the
    kernel takes the same fallback.
    """
    found = []
    for node in tree.body:
        variable = None
        value = None
        if isinstance(node, ast.Assign) and len(node.targets) == 1 \
                and isinstance(node.targets[0], ast.Name):
            variable, value = node.targets[0].id, node.value
        elif isinstance(node, ast.Expr):
            value = node.value
        if not isinstance(value, ast.Call):
            continue
        func = value.func
        if not isinstance(func, ast.Attribute):
            continue
        kind = func.attr
        if kind not in LENGTH_PARAMETER:
            continue
        named = next((k.value.value for k in value.keywords
                      if k.arg == 'name' and isinstance(k.value, ast.Constant)
                      and isinstance(k.value.value, str)), None)
        found.append((named or variable, kind, value))
    return found


def apply_drag(source: str, feature_name: str, new_length_mm: float,
               *, kind: str = '',
               label: str = '') -> 'ParameterEdit | Refusal':
    """Set ``feature_name``'s length to ``new_length_mm`` in ``source``.

    ``kind`` is the feature's kind, used only to say which keyword was
    expected when the call does not have it. ``label`` is what to call
    the feature in a message; it defaults to its name, which is what an
    author reads in the feature tree.
    """
    label = label or feature_name or 'that feature'
    tree = _parse(source)
    if isinstance(tree, Refusal):
        return tree

    if float(new_length_mm) < MIN_LENGTH_MM:
        return Refusal(
            f'That would make {label} '
            f'{format_magnitude(new_length_mm)} mm.',
            'A feature has a positive length. Drag the other way, or '
            'delete the feature if it should go.')

    matches = [(k, call) for (n, k, call) in _feature_calls(tree)
               if n == feature_name]
    if not matches:
        return Refusal(
            f'No call in this file makes {label}.',
            f'A drag rewrites the call that made the feature, and this '
            f'file has none named {feature_name!r} at module scope — it '
            f'was made in a loop, or in a function. Give it its own '
            f'call first.')
    if len(matches) > 1:
        return Refusal(
            f'This file makes {label} more than once.',
            'Two calls with the same name is a file the run itself will '
            'disagree with. Rename one and drag again.')

    kind, call = matches[0]
    parameter = LENGTH_PARAMETER[kind]
    keyword = next((k for k in call.keywords if k.arg == parameter), None)
    if keyword is None:
        return Refusal(
            f'{label} has no {parameter}= to rewrite.',
            f'It takes the default, and adding a keyword to somebody\'s '
            f'call is more surgery than a drag should do. Add '
            f'{parameter}={format_magnitude(new_length_mm)} * mm to the '
            f'call, or a constant holding it, and drag again.')

    lengths = {id(q.node): q for q in _lengths(tree)}

    # A name: the constant it refers to is what gets rewritten, and it
    # has to be one assignment holding one length literal.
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
                f'A dragged feature writes one number, so {name} has to '
                f'be a number and a unit — {name} = 0.25 * inch — and '
                f'nothing else. Give {label} its own constant instead of '
                f'editing this one.')
        return rewrite_length(source, tree, found, float(new_length_mm),
                              label=label)

    # A literal at the call site: item 6's promotion, on this keyword.
    found = lengths.get(id(keyword.value))
    if found is not None:
        return rewrite_length(source, tree, found, float(new_length_mm),
                              label=label)

    return Refusal(
        f"{label}'s {parameter} is computed, not a length: "
        f'{ast.get_source_segment(source, keyword.value)}.',
        'Dragging it would have to guess which part of that expression '
        'you meant. Replace it with a length, or with one name holding '
        'one, and drag again.')


__all__ = [
    'LENGTH_PARAMETER', 'MIN_LENGTH_MM',
    'apply_drag', 'draggable_parameter', 'feature_length_mm',
]
