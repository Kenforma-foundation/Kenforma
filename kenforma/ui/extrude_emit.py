"""
kenforma.ui.extrude_emit
========================
Write ``part.extrude(<sketch>, depth=...)`` for Extruded Boss/Base.

No Qt. The selected sketch is the FeatureNode the window already
resolved. This module binds that node to its ``@part.sketch``
function by the node's stored function identity and the #3378
lineno pin — never by tree/source order or a bare feature name
(#3235). The written token is the function's source identifier.
"""

from __future__ import annotations

import ast
from dataclasses import dataclass

from kenforma.ui._source_rewrite import (
    finish_candidate,
    quantity_text,
    safe_rewrite,
)
from kenforma.ui.hole_emit import _last_part_line
from kenforma.ui.picking import Refusal
from kenforma.ui.sketch_emit import (
    SourceEdit,
    _assignment_lineno,
    _ensure_length_unit,
    _parse,
    _part_name,
)

from kenforma.ui.extrude_place import is_user_sketch


CANNOT_BIND = (
    'This file\'s sketches do not line up with the last run. '
    'Run the file, select one sketch, then Extrude.'
)
NO_SKETCH_DEF = (
    'No @part.sketch in this file matches the selected sketch.'
)
AMBIGUOUS_LINE = (
    'Two @part.sketch functions sit on the same line. '
    'Select one sketch after Run, then Extrude.'
)
OPEN_PROFILE = (
    'That sketch is an open profile. Close it, then Extrude.'
)
OPEN_PROFILE_FIX = (
    'Extrude needs a closed loop — a rectangle, a circle, '
    'or lines that meet.'
)
ALREADY_USED_NOTE = (
    'This sketch is already used by a feature. '
    'Extruding it again adds another solid.'
)


@dataclass(frozen=True)
class SketchBinding:
    """The source function that authored one live sketch node."""

    lineno: int
    token: str


@dataclass(frozen=True)
class ExtrudePlacement:
    """What Extruded Boss/Base will write.

    ``sketch_lineno`` is the ``@part.sketch`` function's AST lineno.
    ``sketch_name`` is chrome — the kernel-resolved name the dialog
    showed — and is not written into the call.
    """

    sketch_lineno: int
    sketch_name: str
    depth: float
    name: str = ''


def sketch_defs(tree, part: str) -> list:
    """Module-scope ``@part.sketch`` functions, in source order."""
    found = []
    for node in getattr(tree, 'body', ()) or ():
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        if _is_sketch_decorator(node, part):
            found.append(node)
    return found


def _is_sketch_decorator(node, part: str) -> bool:
    for dec in getattr(node, 'decorator_list', ()) or ():
        call = dec if isinstance(dec, ast.Call) else None
        if call is None:
            continue
        func = call.func
        if not (isinstance(func, ast.Attribute) and func.attr == 'sketch'):
            continue
        owner = func.value
        if isinstance(owner, ast.Name) and owner.id == part:
            return True
    return False


def bind_unique_sketch_def(source: str) -> 'SketchBinding | Refusal':
    """The only ``@part.sketch`` in ``source``, or a refusal.

    Used when a sketch is sitting but has not been registered on the
    part yet (the wrapper was never called). One def is identity
    enough. Two defs would be a guess.
    """
    tree = _parse(source)
    if isinstance(tree, Refusal):
        return tree
    part = _part_name(tree)
    if part is None:
        return Refusal(
            'This file has no Part to add an extrude to.',
            'Extrudes belong in the part file — the one with '
            'part = Part(...) — not in an assembly.')
    defs = sketch_defs(tree, part)
    if not defs:
        return Refusal(NO_SKETCH_DEF, CANNOT_BIND)
    if len(defs) > 1:
        return Refusal(
            AMBIGUOUS_LINE if _same_lineno(defs) else
            'More than one sketch is in this file. Select one sketch, '
            'then Extrude.')
    node = defs[0]
    lineno = int(getattr(node, 'lineno', 0) or 0)
    token = str(getattr(node, 'name', '') or '')
    if lineno < 1 or not token:
        return Refusal(NO_SKETCH_DEF, CANNOT_BIND)
    return SketchBinding(lineno=lineno, token=token)


def _same_lineno(defs) -> bool:
    lines = {int(getattr(node, 'lineno', 0) or 0) for node in defs}
    return len(lines) == 1


def bind_sketch(source: str, feature, live=()) -> 'SketchBinding | Refusal':
    """Pair ``feature`` with its ``@part.sketch`` by stored identity.

    #3378 stamps the assignment lineno on ``feature.lineno``
    (``co_firstlineno`` / first decorator). Bind by that pin and
    the stored ``params['function']``, never by zip order and
    never by a bare function or feature name (#3235). A missing
    lineno is a refusal — the no-lineno name fallback bound
    across parts. ``live`` is unused; callers still pass the last
    run's features.
    """
    if not is_user_sketch(feature):
        name = getattr(feature, 'name', '') or 'that feature'
        return Refusal(
            f'{name} is not a sketch.',
            'Select a sketch, then Extrude.')
    tree = _parse(source)
    if isinstance(tree, Refusal):
        return tree
    part = _part_name(tree)
    if part is None:
        return Refusal(
            'This file has no Part to add an extrude to.',
            'Extrudes belong in the part file — the one with '
            'part = Part(...) — not in an assembly.')
    defs = sketch_defs(tree, part)
    function = str(
        (getattr(feature, 'params', None) or {}).get('function') or '')
    lineno_pin = int(getattr(feature, 'lineno', 0) or 0)
    if lineno_pin < 1:
        return Refusal(NO_SKETCH_DEF, CANNOT_BIND)
    # #3378 stamps ``co_firstlineno`` (first decorator). AST
    # ``FunctionDef.lineno`` is the ``def``. Match either; write
    # the AST lineno so ``_token_at_lineno`` can find the def.
    by_line = [
        node for node in defs
        if lineno_pin == _assignment_lineno(node)
        or lineno_pin == int(getattr(node, 'lineno', 0) or 0)
    ]
    if len(by_line) > 1:
        return Refusal(AMBIGUOUS_LINE)
    if len(by_line) != 1:
        return Refusal(NO_SKETCH_DEF, CANNOT_BIND)
    token = str(getattr(by_line[0], 'name', '') or '')
    ast_lineno = int(getattr(by_line[0], 'lineno', 0) or 0)
    if not token or ast_lineno < 1:
        return Refusal(NO_SKETCH_DEF, CANNOT_BIND)
    if function and token != function:
        return Refusal(NO_SKETCH_DEF, CANNOT_BIND)
    sketch_obj = (getattr(feature, 'params', None) or {}).get('sketch')
    opened = refuse_open_profile(sketch_obj)
    if opened is not None:
        return opened
    return SketchBinding(lineno=ast_lineno, token=token)


def sketch_has_closed_profile(sketch) -> bool:
    """True when ``sketch`` has a loop Extrude can build from.

    A polyline, circle, or ellipse is a profile. A closed cycle of
    lines, or of lines and arcs, is a profile. A single open line
    or an open chain is not.
    """
    if sketch is None or isinstance(sketch, str):
        return False
    from kenforma.sketch._spline_loop import (
        has_closed_loop_besides_points_curves,
    )
    if has_closed_loop_besides_points_curves(sketch):
        return True
    from kenforma.sketch._corner import closed_profile
    if closed_profile(sketch) is not None:
        return True
    for curve in (getattr(sketch, '_curves', None) or {}).values():
        if getattr(curve, '_closed', False):
            return True
    from kenforma.part._cut_extrude import _sketch_has_multi_closed_loops
    return _sketch_has_multi_closed_loops(sketch)


def refuse_open_profile(sketch):
    """``Refusal`` when ``sketch`` is present and not a closed profile."""
    if sketch is None or isinstance(sketch, str):
        return None
    if sketch_has_closed_profile(sketch):
        return None
    return Refusal(OPEN_PROFILE, OPEN_PROFILE_FIX)


def apply_placement(source: str, placement: ExtrudePlacement
                    ) -> 'SourceEdit | Refusal':
    """Write ``part.extrude(<token>, depth=...)`` after the last part call."""
    return safe_rewrite(_apply_placement, source, placement)


def _apply_placement(source: str, placement: ExtrudePlacement
                     ) -> 'SourceEdit | Refusal':
    original = source
    if placement is None or int(getattr(placement, 'sketch_lineno', 0) or 0) < 1:
        return Refusal(
            'No sketch to extrude.',
            'Select a sketch in the feature tree first.')
    if placement.depth is None or float(placement.depth) <= 0.0:
        return Refusal(
            'Extrude needs a depth.',
            'Enter a positive depth, then accept.')

    tree = _parse(source)
    if isinstance(tree, Refusal):
        return tree

    part = _part_name(tree)
    if part is None:
        return Refusal(
            'This file has no Part to add an extrude to.',
            'Extrudes belong in the part file — the one with '
            'part = Part(...) — not in an assembly.')

    token = _token_at_lineno(tree, part, placement.sketch_lineno)
    if isinstance(token, Refusal):
        return token

    unit, source, tree = _ensure_length_unit(source, tree)
    after = _last_part_line(tree, part)
    if after <= 0:
        return Refusal(
            f'{part} = Part(...) was not found as a top-level assignment.',
            'Give the Part its own variable, then Extrude.')

    block = format_extrude_call(
        part, token, placement.depth, unit=unit,
        name=getattr(placement, 'name', '') or '',
        source=source)
    if isinstance(block, Refusal):
        return block
    # After every module-scope statement, not only the last ``part.*``
    # / ``@part.sketch``. A trailing ``pad_profile()`` that registered
    # the sketch must stay *before* ``part.extrude(pad_profile, ...)``
    # so the wrapper is not called twice.
    text = source
    if text and not text.endswith('\n'):
        text += '\n'
    if text and not text.endswith('\n\n'):
        text += '\n'
    call_line = text.count('\n') + 1
    text += block
    if not text.endswith('\n'):
        text += '\n'
    shown = placement.sketch_name or token
    finished = finish_candidate(
        original, text, call_line=call_line, summary=f'Extruded {shown}')
    if isinstance(finished, Refusal):
        return finished
    return SourceEdit(
        text=finished.text,
        call_line=call_line,
        summary=finished.summary,
        base=original,
    )


def format_extrude_call(part: str, token: str, depth: float, *,
                        unit: str = 'mm', name: str = '',
                        source: str | None = None) -> str:
    """The ``part.extrude(...)`` text this command writes."""
    fragment = quantity_text(depth, unit, source=source)
    if isinstance(fragment, Refusal):
        return fragment
    args = [
        token,
        f'depth={fragment}',
    ]
    if name:
        args.append(f'name={name!r}')
    return f'{part}.extrude({", ".join(args)})'


def _token_at_lineno(tree, part: str, lineno: int) -> 'str | Refusal':
    """The function identifier at ``lineno``, or a refusal.

    Matches AST ``FunctionDef.lineno`` (the first decorator line).
    Two defs on the same line refuse rather than guess.
    """
    matches = [
        node for node in sketch_defs(tree, part)
        if int(getattr(node, 'lineno', 0) or 0) == int(lineno)
    ]
    if not matches:
        return Refusal(NO_SKETCH_DEF, CANNOT_BIND)
    if len(matches) > 1:
        return Refusal(AMBIGUOUS_LINE)
    token = str(getattr(matches[0], 'name', '') or '')
    if not token:
        return Refusal(NO_SKETCH_DEF, CANNOT_BIND)
    return token

