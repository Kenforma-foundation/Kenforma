"""
kenforma.ui.rib_emit
====================
Write ``part.rib(<sketch>, thickness=...)`` for Features ▸ Rib.

No Qt. Sketch binding is the same identity rule Extruded Boss/Base
uses (:mod:`kenforma.ui.extrude_emit`). A closed profile is refused
here so the file is not written with a call the kernel will reject.
"""

from __future__ import annotations

import math

from kenforma.part.rib import (
    CLOSED_PROFILE,
    VIEWPORT_PREVIEW_UNAVAILABLE,
    rib_viewport_preview_blocked,
    sketch_is_closed_rib_profile,
)
from kenforma.ui._source_rewrite import (
    convert_magnitude,
    display_length_unit,
    finish_candidate,
    quantity_text,
    refuse_nonfinite_lengths,
    safe_rewrite,
)
from kenforma.ui.extrude_emit import (
    _token_at_lineno,
    bind_sketch,
    bind_unique_sketch_def,
)
from kenforma.ui.hole_emit import _last_part_line
from kenforma.ui.picking import Refusal
from kenforma.ui.rib_place import RibPlacement
from kenforma.ui.sketch_emit import SourceEdit, _ensure_length_unit, _parse, _part_name


CLOSED_PROFILE_FIX = (
    'Rib needs an open profile — a line or an open chain. '
    'Close it only for Extrude.'
)
NO_THICKNESS = (
    'Rib needs a thickness.',
    'Enter a positive thickness, then accept.',
)
UNCHANGED = (
    'The rib was not added. The feature tree is unchanged.',
)
NO_OCC = (
    'pythonocc-core is required to validate a rib before writing '
    'the file.',
    UNCHANGED[0],
)
NO_OCC_WARNING = (
    'Rib was written without reach/clip validation — '
    'pythonocc-core is required to validate.'
)


def refuse_closed_profile(sketch):
    """``Refusal`` when ``sketch`` is a closed section."""
    if sketch is None or isinstance(sketch, str):
        return None
    if sketch_is_closed_rib_profile(sketch):
        return Refusal(CLOSED_PROFILE, CLOSED_PROFILE_FIX)
    return None


def apply_placement(source: str, placement: RibPlacement
                    ) -> 'SourceEdit | Refusal':
    """Write ``part.rib(<token>, thickness=...)`` after the last part call."""
    return safe_rewrite(_apply_placement, source, placement)


def _apply_placement(source: str, placement: RibPlacement
                     ) -> 'SourceEdit | Refusal':
    original = source
    if placement is None or int(getattr(placement, 'sketch_lineno', 0) or 0) < 1:
        return Refusal(
            'No sketch to rib.',
            'Select an open sketch in the feature tree first.')
    try:
        thickness = float(placement.thickness)
    except (TypeError, ValueError, OverflowError):
        return Refusal(*NO_THICKNESS)
    if not math.isfinite(thickness) or thickness <= 0.0:
        return Refusal(*NO_THICKNESS)

    tree = _parse(source)
    if isinstance(tree, Refusal):
        return tree

    part = _part_name(tree)
    if part is None:
        return Refusal(
            'This file has no Part to add a rib to.',
            'Ribs belong in the part file — the one with '
            'part = Part(...) — not in an assembly.')

    token = _token_at_lineno(tree, part, placement.sketch_lineno)
    if isinstance(token, Refusal):
        return token

    entered_unit = display_length_unit(original)
    unit, source, tree = _ensure_length_unit(source, tree)
    converted = convert_magnitude(
        thickness, entered_unit, unit, source=source)
    if isinstance(converted, Refusal):
        return converted
    thickness = converted
    overflow = refuse_nonfinite_lengths(
        (thickness, unit), source=source)
    if overflow is not None:
        return Refusal(*NO_THICKNESS)
    after = _last_part_line(tree, part)
    if after <= 0:
        return Refusal(
            f'{part} = Part(...) was not found as a top-level assignment.',
            'Give the Part its own variable, then Rib.')

    block = format_rib_call(
        part, token, thickness, unit=unit,
        thickness_side=placement.thickness_side,
        direction=placement.direction,
        flip=placement.flip,
        name=getattr(placement, 'name', '') or '',
        source=source)
    if isinstance(block, Refusal):
        return block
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
        original, text, call_line=call_line, summary=f'Rib {shown}')
    if isinstance(finished, Refusal):
        return finished
    return SourceEdit(
        text=finished.text,
        call_line=call_line,
        summary=finished.summary,
        base=original,
    )


def _part_from_namespace(namespace):
    """Any ``Part`` in the executed namespace, not only ``part``."""
    from kenforma.part import Part

    parts = [
        value for value in namespace.values()
        if isinstance(value, Part)
    ]
    if not parts:
        return None
    with_rib = [
        item for item in parts
        if any(getattr(node, 'kind', '') == 'rib'
               for node in (getattr(item, 'features', ()) or ()))
    ]
    return with_rib[-1] if with_rib else parts[-1]


def _rib_nodes(part):
    return [
        node for node in (getattr(part, 'features', ()) or ())
        if getattr(node, 'kind', '') == 'rib'
    ]


class RibValidateWarning:
    """Visible warning: the rib was written without OCC reach/clip."""

    def __init__(self, message: str):
        self.message = message

    def __str__(self) -> str:
        return self.message


def refusal_for_evaluate_error(exc, rib_names):
    """``Refusal`` for a rib-node error; ``None`` for an earlier feature.

    Matches :class:`RibBuildError` or ``FeatureBuildError.feature``,
    not a substring of the message. Missing OCC is a warning, not a
    refusal.
    """
    kind = type(exc).__name__
    if kind == 'ExportUnavailableError':
        return RibValidateWarning(str(exc) or NO_OCC_WARNING)
    from kenforma.export._step.errors import RibBuildError
    names = {str(name) for name in (rib_names or ()) if name}
    feature = getattr(exc, 'feature', None)
    if isinstance(exc, RibBuildError) or kind == 'RibBuildError':
        return Refusal(str(exc), UNCHANGED[0])
    if feature is not None and str(feature) in names:
        return Refusal(str(exc), UNCHANGED[0])
    return None


def validate_rib_source(source: str):
    """Reach / clip the proposed rib before the editor is rewritten.

    Finds any ``Part`` in the executed namespace (the variable does
    not have to be named ``part``). Without OpenCASCADE this is a
    :class:`RibValidateWarning` — the caller still writes the rib and
    shows the warning. Evaluate walks only through the new rib; an
    earlier feature's ``FeatureBuildError`` is not a rib refusal.
    """
    from kenforma.units import execute_kenforma_source

    try:
        namespace = execute_kenforma_source(source)
    except Exception as exc:
        return Refusal(str(exc), UNCHANGED[0])
    part = _part_from_namespace(namespace)
    if part is None:
        return Refusal(
            'This file has no Part to add a rib to.',
            UNCHANGED[0],
        )
    ribs = _rib_nodes(part)
    if not ribs:
        return None
    try:
        from kenforma.export.step import FeatureEvaluator
    except Exception as exc:
        return RibValidateWarning(
            f'{NO_OCC_WARNING} ({type(exc).__name__}: {exc})')
    try:
        FeatureEvaluator(part).evaluate(stop_after=ribs[-1].name)
    except Exception as exc:
        result = refusal_for_evaluate_error(
            exc, [node.name for node in ribs])
        if result is not None:
            return result
        return None
    return None


def last_rib_name(part) -> str:
    """The last rib feature name on ``part``, or empty."""
    names = [
        getattr(node, 'name', '')
        for node in (getattr(part, 'features', ()) or ())
        if getattr(node, 'kind', '') == 'rib' and getattr(node, 'name', '')
    ]
    return names[-1] if names else ''


def status_after_rib(summary, part, name='') -> str:
    """Place/edit status: summary, plus the preview-unavailable notice.

    The notice comes from :func:`rib_viewport_preview_blocked`, not
    from ``last_undrawn``.
    """
    text = (summary or '').strip()
    rib_name = (name or '').strip() or last_rib_name(part)
    if part is None or not rib_name:
        return text
    rib = None
    getter = getattr(part, 'get_feature', None)
    if callable(getter):
        rib = getter(rib_name)
    if rib is None:
        for node in (getattr(part, 'features', ()) or ()):
            if getattr(node, 'name', None) == rib_name:
                rib = node
                break
    if rib is not None and rib_viewport_preview_blocked(part, rib):
        notice = VIEWPORT_PREVIEW_UNAVAILABLE
        return f'{text} — {notice}' if text else notice
    return text


def format_rib_call(part: str, token: str, thickness: float, *,
                    unit: str = 'mm',
                    thickness_side: str = 'midplane',
                    direction: str = 'parallel',
                    flip: bool = False,
                    name: str = '',
                    source: str | None = None):
    """The ``part.rib(...)`` text this command writes."""
    fragment = quantity_text(thickness, unit, source=source)
    if isinstance(fragment, Refusal):
        return fragment
    args = [
        token,
        f'thickness={fragment}',
    ]
    if thickness_side and thickness_side != 'midplane':
        args.append(f'thickness_side={thickness_side!r}')
    if direction and direction != 'parallel':
        args.append(f'direction={direction!r}')
    if flip:
        args.append('flip=True')
    if name:
        args.append(f'name={name!r}')
    return f'{part}.rib({", ".join(args)})'
