"""
kenforma.ui.sketch_close_to_model
=================================
Write ``sk.close_to_model([...])`` into the sitting sketch (SW 28.15.23).

No Qt. Selection is the same face / edge / loop identifiers Convert
Entities uses. The kernel projects those edges on the next Run.
"""

from __future__ import annotations

from kenforma.ui.picking import Refusal
from kenforma.ui.sketch_constraint import _sitting_function
from kenforma.ui.sketch_convert import (
    convert_selectors, window_convert_selectors,
)
from kenforma.ui.sketch_draw import (
    can_author, face_handle, plane_name, plane_offset_si,
)
from kenforma.ui.sketch_emit import (
    SourceEdit, _append_to_sketch, _assignment_lineno, _fresh_function_name,
    _insert_new_sketch, _parse, _part_name, _plane_expression,
)
from kenforma.geometry.sketch_frame import SUPPORTED_SKETCH_PLANES


ACTION_TEXT = 'Close Sketch to &Model'
WINDOW_TITLE = 'Close Sketch to Model'
MSG_EMPTY_SELECTION = (
    'Select a model edge, a face (its outer loop), or a loop first.')
HINT_EMPTY_SELECTION = (
    'Click the edges or a face, then Close Sketch to Model.')
MSG_NO_SKETCH_PLANE = (
    'Close Sketch to Model needs an open sketch on a planar face or '
    'reference plane.')
HINT_NO_SKETCH_PLANE = (
    'Sit the sketch on XY, XZ, YZ, an offset of those, or a '
    'named planar face, then close to model.')
MSG_NEEDS_PART = 'Close Sketch to Model needs the built part.'
HINT_NEEDS_PART = (
    'Run again (F5) so the solid is in memory, then close to model.')
MSG_NO_PART = 'This file has no Part to close a sketch in.'
HINT_NO_PART = (
    'Open the part file — the one with part = Part(...) — '
    'and close to model there.')
STATUS_CLOSE = (
    'Close Sketch to Model: select model edges or a face, then '
    'Enter. Esc leaves the tool.')
STATUS_CLOSED = 'Closed sketch to model.'


def commit_close_to_model(source: str, placed, selectors=(), *, part=None):
    """Write ``sk.close_to_model([...])`` into the sitting sketch."""
    if not can_author(placed):
        return Refusal(MSG_NO_SKETCH_PLANE, HINT_NO_SKETCH_PLANE)
    idents = convert_selectors(selectors)
    if not idents:
        return Refusal(MSG_EMPTY_SELECTION, HINT_EMPTY_SELECTION)
    if part is None:
        return Refusal(MSG_NEEDS_PART, HINT_NEEDS_PART)

    tree = _parse(source)
    if isinstance(tree, Refusal):
        return tree
    part_name = _part_name(tree)
    if part_name is None:
        return Refusal(MSG_NO_PART, HINT_NO_PART)

    handle = face_handle(placed)
    plane = plane_name(placed)
    offset = plane_offset_si(placed) if plane in SUPPORTED_SKETCH_PLANES else 0.0
    if handle is not None:
        plane_expr = f'{part_name}.plane_from_face({handle!r})'
        where = handle
    elif plane in SUPPORTED_SKETCH_PLANES:
        plane_expr = _plane_expression(part_name, plane, offset, 'mm')
        where = plane if abs(offset) < 1e-12 else f'offset {plane}'
    else:
        return Refusal(MSG_NO_SKETCH_PLANE, HINT_NO_SKETCH_PLANE)

    target = _sitting_function(tree, part_name, placed)
    if target is None and int(getattr(placed, 'sketch_lineno', 0) or 0):
        from kenforma.ui.sketch_dof import SITTING_GONE, SITTING_GONE_FIX
        return Refusal(SITTING_GONE, SITTING_GONE_FIX)

    body = [_close_call(idents)]
    if target is None:
        fn = _fresh_function_name(tree)
        text, call_line = _insert_new_sketch(
            source, tree, part_name, plane_expr, fn, body)
        lineno = 0
        fn_name = fn
    else:
        text, call_line = _append_to_sketch(source, target, body)
        lineno = _assignment_lineno(target)
        fn_name = str(getattr(target, 'name', '') or '')
    n = len(idents)
    label = idents[0] if n == 1 else f'{n} edges'
    return SourceEdit(
        text=text,
        call_line=call_line,
        summary=f'Close sketch to {label} on {where}.',
        base=source,
        created=(),
        sketch_lineno=lineno,
        sketch_function=fn_name,
    )


def _close_call(idents) -> str:
    inner = ', '.join(repr(ident) for ident in idents)
    return f'sk.close_to_model([{inner}])'


def window_close_selectors(window) -> tuple:
    """Selected edge identifiers, same bucket Convert Entities uses."""
    return window_convert_selectors(window)
