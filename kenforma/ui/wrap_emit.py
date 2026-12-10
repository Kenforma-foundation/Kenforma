"""
kenforma.ui.wrap_emit
=====================
Write ``part.wrap(<sketch>, '<face>', ...)`` for Insert ▸ Wrap….

No Qt. Sketch binding is the same identity rule Extruded Boss/Base
uses (:mod:`kenforma.ui.extrude_emit`). A non-cylindrical face is
refused here so the file is not written with a call export will
reject. Open-sketch and non-positive-depth refusals come from the
kernel unchanged.
"""

from __future__ import annotations

import ast
import math

from kenforma.part.wrap import WRAP_VIEWPORT_UNAVAILABLE
from kenforma.ui._source_rewrite import (
    UNEXPORTED_UNIT, UNEXPORTED_UNIT_FIX,
    canonical_unit_kind, inspect_unit_bindings, unit_dimension,
)
from kenforma.ui.dimension_drag import _mm_per_unit, format_magnitude
from kenforma.ui.extrude_emit import _token_at_lineno
from kenforma.ui.hole_emit import _last_part_line
from kenforma.ui.picking import Refusal
from kenforma.ui.sketch_emit import SourceEdit, _ensure_length_unit, _parse, _part_name
from kenforma.ui.wrap_place import (
    NOT_CYLINDRICAL_FACE,
    WrapPlacement,
    face_is_cylindrical,
    parse_wrap_depth,
)


UNCHANGED = (
    'The wrap was not added. The feature tree is unchanged.',
)
NO_OCC_WARNING = (
    'Wrap was written without B-rep validation — '
    'pythonocc-core is required to validate.'
)
ASSEMBLY_REFUSAL = (
    'Wraps belong on a part. Open the part, then place one.'
)
NEED_SKETCH_AND_FACE = (
    'Select a closed sketch and a named cylindrical face, then Wrap.'
)
NEED_FINITE_DEPTH = (
    'Wrap needs a finite depth.',
    'Enter a finite depth, then accept.',
)


def _finite_placement_depth(placement) -> float | None:
    """Parsed depth when it is a finite number; else ``None``.

    Zero and negative stay finite so the kernel can refuse them.
    """
    raw = getattr(placement, 'depth', None)
    if isinstance(raw, str):
        return parse_wrap_depth(raw)
    try:
        depth = float(raw)
    except (TypeError, ValueError, OverflowError):
        return None
    if not math.isfinite(depth):
        return None
    return depth


def _exported_length_unit(unit: str, source: str = '') -> str | None:
    """``kenforma.units`` length export for a written unit, or None."""
    token = (unit or '').strip()
    if not token:
        return None
    if source:
        state = inspect_unit_bindings(source)
        if not isinstance(state, Refusal):
            bound = getattr(state, 'locals_to_kind', {}).get(token)
            if bound:
                if unit_dimension(bound) == 'length':
                    return bound
                return None
    kind = canonical_unit_kind(token)
    if kind is None or unit_dimension(kind) != 'length':
        return None
    return kind


def _mm_magnitude(depth: float, unit: str, source: str = '') -> float | None:
    """Written units → millimetres. ``None`` when the unit is unresolved."""
    kind = _exported_length_unit(unit, source)
    if kind is None:
        return None
    per = _mm_per_unit(kind)
    if per is None:
        return None
    try:
        return float(depth) * float(per)
    except (TypeError, ValueError, OverflowError):
        return None


def apply_placement(source: str, placement: WrapPlacement
                    ) -> 'SourceEdit | Refusal':
    """Write ``part.wrap(<token>, '<face>', ...)`` after the sketch's last use."""
    if placement is None or int(getattr(placement, 'sketch_lineno', 0) or 0) < 1:
        return Refusal(
            'No sketch to wrap.',
            'Select a closed sketch in the feature tree first.')
    face = (getattr(placement, 'face', '') or '').strip()
    if not face:
        return Refusal(
            NOT_CYLINDRICAL_FACE,
            'Select a named cylindrical face, then Wrap.')
    depth = _finite_placement_depth(placement)
    if depth is None:
        return Refusal(*NEED_FINITE_DEPTH)

    tree = _parse(source)
    if isinstance(tree, Refusal):
        return tree

    part = _part_name(tree)
    if part is None:
        return Refusal(
            'This file has no Part to add a wrap to.',
            'Wraps belong in the part file — the one with '
            'part = Part(...) — not in an assembly.')

    token = _token_at_lineno(tree, part, placement.sketch_lineno)
    if isinstance(token, Refusal):
        return token

    authored = source
    live = _part_from_source(source)
    if isinstance(live, Refusal):
        return live
    if live is not None and not face_is_cylindrical(live, face):
        return Refusal(NOT_CYLINDRICAL_FACE)

    unit, source, tree = _ensure_length_unit(source, tree)
    mm = _mm_magnitude(depth, unit, authored)
    if mm is None:
        return Refusal(
            UNEXPORTED_UNIT.format(name=unit), UNEXPORTED_UNIT_FIX)
    if not math.isfinite(mm):
        return Refusal(*NEED_FINITE_DEPTH)
    after = _insert_after_line(tree, part, token)
    if after <= 0:
        return Refusal(
            f'{part} = Part(...) was not found as a top-level assignment.',
            'Give the Part its own variable, then Wrap.')

    block = format_wrap_call(
        part, token, face,
        mode=getattr(placement, 'mode', 'emboss') or 'emboss',
        depth=depth, unit=unit,
        name=getattr(placement, 'name', '') or '')
    lines = source.split('\n')
    new = block.split('\n')
    if after > 0 and after <= len(lines) and lines[after - 1].strip():
        new = [''] + new
    out = lines[:after] + new + lines[after:]
    call_line = after + 1 + (1 if new and new[0] == '' else 0)
    text = '\n'.join(out)
    if source.endswith('\n') and not text.endswith('\n'):
        text += '\n'

    checked = _kernel_refusal(text)
    if checked is not None:
        return checked

    shown = placement.sketch_name or token
    return SourceEdit(
        text=text,
        call_line=call_line,
        summary=f'Wrap {shown}',
    )


def _insert_after_line(tree, part: str, token: str) -> int:
    """1-based line after the sketch's last use, not before later solids."""
    after = max(_last_part_line(tree, part), _last_token_line(tree, token))
    return after


def _last_token_line(tree, token: str) -> int:
    """1-based end line of the last top-level use of ``token``."""
    last = 0
    for node in tree.body:
        if isinstance(node, ast.FunctionDef) and node.name == token:
            last = max(last, node.end_lineno or node.lineno)
        last = max(last, _name_end_line(node, token))
    return last


def _name_end_line(node, token: str) -> int:
    last = 0
    for child in ast.walk(node):
        if isinstance(child, ast.Name) and child.id == token:
            last = max(last, getattr(child, 'end_lineno', None) or child.lineno)
    return last


def _part_from_source(source: str):
    """Any ``Part`` in the executed source, or a ``Refusal``."""
    from kenforma.units import execute_kenforma_source

    try:
        namespace = execute_kenforma_source(source)
    except Exception as exc:
        return Refusal(str(exc), UNCHANGED[0])
    return _part_from_namespace(namespace)


def _part_from_namespace(namespace):
    """Any ``Part`` in the executed namespace, not only ``part``."""
    from kenforma.part import Part

    parts = [
        value for value in namespace.values()
        if isinstance(value, Part)
    ]
    if not parts:
        return None
    with_wrap = [
        item for item in parts
        if any(getattr(node, 'kind', '') == 'wrap'
               for node in (getattr(item, 'features', ()) or ()))
    ]
    return with_wrap[-1] if with_wrap else parts[-1]


def _wrap_nodes(part):
    return [
        node for node in (getattr(part, 'features', ()) or ())
        if getattr(node, 'kind', '') == 'wrap'
    ]


class WrapValidateWarning:
    """Visible warning: the wrap was written without OCC B-rep."""

    def __init__(self, message: str):
        self.message = message

    def __str__(self) -> str:
        return self.message


def _kernel_refusal(source: str):
    """``Refusal`` when ``Part.wrap`` itself rejects the proposed file."""
    from kenforma.units import execute_kenforma_source

    try:
        execute_kenforma_source(source)
    except Exception as exc:
        return Refusal(str(exc), UNCHANGED[0])
    return None


def refusal_for_evaluate_error(exc, wrap_names):
    """``Refusal`` for a wrap-node error; ``None`` for an earlier feature.

    Missing OCC is a warning, not a refusal, so the file can still
    be written.
    """
    kind = type(exc).__name__
    if kind == 'ExportUnavailableError':
        return WrapValidateWarning(str(exc) or NO_OCC_WARNING)
    names = {str(name) for name in (wrap_names or ()) if name}
    feature = getattr(exc, 'feature', None)
    message = str(exc)
    if 'pythonocc-core' in message.lower():
        return WrapValidateWarning(message or NO_OCC_WARNING)
    if feature is not None and str(feature) in names:
        return Refusal(message, UNCHANGED[0])
    if kind in ('FeatureBuildError', 'WrapBuildError'):
        if any(str(name) in message for name in names) or not names:
            return Refusal(message, UNCHANGED[0])
    return None


def validate_wrap_source(source: str):
    """B-rep the proposed wrap before the editor is rewritten.

    Without OpenCASCADE this is a :class:`WrapValidateWarning` — the
    caller still writes the wrap and shows the warning. Evaluate walks
    only through the new wrap; an earlier feature's
    ``FeatureBuildError`` is not a wrap refusal.
    """
    from kenforma.units import execute_kenforma_source

    try:
        namespace = execute_kenforma_source(source)
    except Exception as exc:
        return Refusal(str(exc), UNCHANGED[0])
    part = _part_from_namespace(namespace)
    if part is None:
        return Refusal(
            'This file has no Part to add a wrap to.',
            UNCHANGED[0],
        )
    wraps = _wrap_nodes(part)
    if not wraps:
        return None
    try:
        from kenforma.export.step import FeatureEvaluator
    except Exception as exc:
        return WrapValidateWarning(
            f'{NO_OCC_WARNING} ({type(exc).__name__}: {exc})')
    try:
        FeatureEvaluator(part).evaluate(stop_after=wraps[-1].name)
    except Exception as exc:
        result = refusal_for_evaluate_error(
            exc, [node.name for node in wraps])
        if result is not None:
            return result
        return None
    return None


def last_wrap_name(part) -> str:
    """The last wrap feature name on ``part``, or empty."""
    names = [
        getattr(node, 'name', '')
        for node in (getattr(part, 'features', ()) or ())
        if getattr(node, 'kind', '') == 'wrap' and getattr(node, 'name', '')
    ]
    return names[-1] if names else ''


def status_after_wrap(summary, part, name='') -> str:
    """Place status: summary, plus the preview-unavailable notice."""
    text = (summary or '').strip()
    wrap_name = (name or '').strip() or last_wrap_name(part)
    if part is None or not wrap_name:
        return text
    wrap = None
    getter = getattr(part, 'get_feature', None)
    if callable(getter):
        wrap = getter(wrap_name)
    if wrap is None:
        for node in (getattr(part, 'features', ()) or ()):
            if getattr(node, 'name', None) == wrap_name:
                wrap = node
                break
    if wrap is not None:
        notice = WRAP_VIEWPORT_UNAVAILABLE
        return f'{text} — {notice}' if text else notice
    return text


def format_wrap_call(part: str, token: str, face: str, *,
                     mode: str = 'emboss',
                     depth: float = 1.0,
                     unit: str = 'mm',
                     name: str = '') -> str:
    """The ``part.wrap(...)`` text this command writes."""
    args = [
        token,
        repr(face),
    ]
    if mode and mode != 'emboss':
        args.append(f'mode={mode!r}')
    args.append(f'depth={format_magnitude(depth)} * {unit}')
    if name:
        args.append(f'name={name!r}')
    return f'{part}.wrap({", ".join(args)})'
