"""
kenforma.ui.sketch_power_trim
=============================
Power trim, the circle-split wait, and the one undo write.

A release within ``CLICK_PX`` (7) of the press is a click. A longer
move while Trim is armed trims every span the stroke crosses, in one
source edit. The buffer write calls ``KenformaEditor.replace_spans``
and does not call ``setText``.
"""

from __future__ import annotations

import math

from kenforma.ui.picking import Refusal
from kenforma.ui.sketch_constraint import (
    HIT_M, OverlayCircle, OverlayLine, overlay_entities,
)
from kenforma.ui.sketch_draw import CLICK_PX_SQ
from kenforma.ui.sketch_emit import SourceEdit
from kenforma.ui.sketch_trim import (
    KIND_TRIM, POINT_MATCH_M,
    _dist_to_line, _ends, _intersect_params, _is_arc, _point_on, _uv,
    hit_trim_target, resolve_trim_or_delete,
)


WAITING_CIRCLE = "Click a second point on the circle to split it."


def release_is_click(dx_px: float, dy_px: float) -> bool:
    """True when the release is at most 7 px from the press."""
    return dx_px * dx_px + dy_px * dy_px <= CLICK_PX_SQ


def note_circle_split(session, circle, uv):
    """First click waits. The second click on the same circle is ready.

    ``session`` is ``(name, uv)`` or None. The first click returns a
    new session, the waiting sentence, and no point pair. The file
    is not part of this call, so a cleared session leaves the buffer
    byte-identical.
    """
    key = getattr(circle, 'name', '') or getattr(circle, 'key', '')
    if session is not None and session[0] == key:
        return None, None, (session[1], uv)
    return (key, uv), WAITING_CIRCLE, None


STROKE_MISS = "That stroke doesn't cross anything to trim."


def commit_sketch_edit(editor, before: str, after: str, *, label: str,
                       source_undo=None):
    """Write ``after`` when it differs. ``None`` means the buffer stays.

    A string is the error from ``replace_spans``. ``True`` means one
    undo step was pushed. Callers must not mark the file dirty when
    this returns ``None``.
    """
    if after == before:
        return None
    wrote = commit_source(
        editor, before, after, label=label, source_undo=source_undo)
    if isinstance(wrote, str):
        return wrote
    return True


def commit_source(editor, before: str, after: str, *, label: str,
                  source_undo=None):
    """One ``replace_spans`` call. This never calls ``setText``."""
    if after == before:
        return None
    start = 0
    limit = min(len(before), len(after))
    while start < limit and before[start] == after[start]:
        start += 1
    end_before = len(before)
    end_after = len(after)
    while (end_before > start and end_after > start
           and before[end_before - 1] == after[end_after - 1]):
        end_before -= 1
        end_after -= 1
    from kenforma.ui.source_undo import apply_replace_spans
    return apply_replace_spans(
        editor.replace_spans,
        [(start, end_before, before[start:end_before], after[start:end_after])],
        label=label,
        source_undo=source_undo,
    )


def gesture_edit(source: str, placed, press_uv, samples, dx_px: float,
                 dy_px: float, target=None):
    """A trim press-release. Two pixels is the click. A longer move is the stroke."""
    if release_is_click(dx_px, dy_px):
        return resolve_trim_or_delete(source, placed, press_uv, target)
    return apply_power_trim(source, placed, samples)


def apply_power_trim(source: str, placed, samples):
    """Trim or delete every span the stroke crosses. One refusal leaves the file unchanged.

    A zero-crossing line, arc, or circle is a whole-entity delete in
    the same ``replace_spans`` edit as the stroke's other trims. Any
    other refusal is still all-or-nothing.
    """
    hits = _stroke_hits(source, placed, samples)
    if isinstance(hits, Refusal):
        return hits
    if not hits:
        return Refusal(STROKE_MISS, error_code='no_intersection')
    text = source
    call_line = 0
    trimmed = []
    for entity, uv in hits:
        fresh = _refind(text, placed, entity, uv)
        if fresh is None:
            name = getattr(entity, 'name', '') or 'that curve'
            return Refusal(
                f"{name}: That click isn't on the curve.",
                error_code='not_on_curve')
        edit = resolve_trim_or_delete(text, placed, uv, fresh)
        if isinstance(edit, Refusal):
            name = _curve_noun(fresh)
            return Refusal(
                f'{name}: {edit.message}',
                error_code=edit.error_code or 'no_intersection')
        text = edit.text
        call_line = edit.call_line
        label = getattr(fresh, 'name', '') or _curve_noun(fresh)
        if label not in trimmed:
            trimmed.append(label)
    if text == source:
        return Refusal(STROKE_MISS, error_code='no_intersection')
    return SourceEdit(
        text=text, call_line=call_line,
        summary=_power_summary(trimmed, placed))


def stroke_hits(samples, entities):
    """``(curve, uv)`` pairs a stroke crosses, in order.

    Shared by the power-trim commit and the hover stroke preview.
    """
    points = [_uv(item) for item in samples or ()]
    points = [item for item in points if item is not None]
    if len(points) < 2:
        return []
    curves = [
        item for item in entities
        if isinstance(item, OverlayLine) or isinstance(item, OverlayCircle)
    ]
    hits = []
    for start, end in zip(points, points[1:]):
        for curve in curves:
            uv = _crosses(start, end, curve)
            if uv is None:
                continue
            if _shared_corner(curve, uv, curves):
                continue
            if any(
                _same_curve(prev, curve)
                and math.hypot(prev_uv[0] - uv[0], prev_uv[1] - uv[1])
                <= POINT_MATCH_M
                for prev, prev_uv in hits
            ):
                continue
            hits.append((curve, uv))
    return hits


def _stroke_hits(source, placed, samples):
    entities = overlay_entities(source, placed)
    if isinstance(entities, Refusal):
        return entities
    return stroke_hits(samples, entities)


def _same_curve(left, right) -> bool:
    if getattr(left, 'name', '') and left.name == getattr(right, 'name', ''):
        return type(left) is type(right)
    return left is right


def _crosses(start, end, curve):
    if isinstance(curve, OverlayLine):
        ends = _ends(curve)
        if ends is None:
            return None
        got = _intersect_params(start, end, ends[0], ends[1])
        if got is None:
            return None
        t, u = got
        if t < -1e-9 or t > 1.0 + 1e-9 or u < -1e-9 or u > 1.0 + 1e-9:
            return None
        return _point_on(start, end, min(1.0, max(0.0, t)))
    if isinstance(curve, OverlayCircle) and curve.center_uv and curve.radius:
        return _segment_circle(start, end, curve)
    return None


def _segment_circle(start, end, curve):
    from kenforma.ui.sketch_trim import _line_circle_ts

    centre = _uv(curve.center_uv)
    if centre is None:
        return None
    radius = float(curve.radius)
    for t in _line_circle_ts(start, end, centre, radius):
        if t < -1e-9 or t > 1.0 + 1e-9:
            continue
        uv = _point_on(start, end, min(1.0, max(0.0, t)))
        if _is_arc(curve):
            from kenforma.ui.sketch_trim import _arc_param
            ang = math.atan2(uv[1] - centre[1], uv[0] - centre[0])
            param = _arc_param(ang, curve.start_angle, curve.sweep_angle)
            if param is None or param < -1e-9 or param > 1.0 + 1e-9:
                continue
        return uv
    return None


def _shared_corner(curve, uv, curves) -> bool:
    """A graze within the pick tolerance of a shared endpoint is not a trim."""
    ends = _curve_ends(curve)
    for end in ends:
        if math.hypot(end[0] - uv[0], end[1] - uv[1]) > HIT_M:
            continue
        for other in curves:
            if _same_curve(other, curve):
                continue
            for other_end in _curve_ends(other):
                if math.hypot(other_end[0] - end[0], other_end[1] - end[1]) <= HIT_M:
                    return True
    return False


def _curve_ends(curve):
    if isinstance(curve, OverlayLine):
        pair = _ends(curve)
        return () if pair is None else pair
    if _is_arc(curve):
        from kenforma.ui.sketch_trim import _arc_ends
        pair = _arc_ends(curve)
        return () if pair is None else pair
    return ()


def _refind(source, placed, entity, uv):
    """The curve under ``uv`` after earlier hits in this stroke.

    A name lookup is only accepted when that named curve still contains
    the point. Otherwise the curve at the point wins, so a gap trim's
    second piece is not replaced by the first piece of the same name,
    and an unnamed arc or circle is not searched for at the origin.
    """
    entities = overlay_entities(source, placed)
    if isinstance(entities, Refusal):
        return None
    hit = hit_trim_target(uv, entities)
    name = getattr(entity, 'name', '') or ''
    if name and hit is not None and getattr(hit, 'name', '') == name:
        if _same_family(hit, entity):
            return hit
    if name:
        for item in entities:
            if getattr(item, 'name', '') != name or not _same_family(item, entity):
                continue
            if _contains_uv(item, uv):
                return item
    return hit


def _same_family(left, right) -> bool:
    if isinstance(left, OverlayLine) and isinstance(right, OverlayLine):
        return True
    if isinstance(left, OverlayCircle) and isinstance(right, OverlayCircle):
        return getattr(left, 'kind', '') == getattr(right, 'kind', '')
    return False


def _contains_uv(curve, uv) -> bool:
    point = _uv(uv)
    if point is None:
        return False
    if isinstance(curve, OverlayLine):
        ends = _ends(curve)
        if ends is None:
            return False
        if _dist_to_line(point, ends[0], ends[1]) > HIT_M:
            return False
        t = 0.0
        span = math.hypot(ends[1][0] - ends[0][0], ends[1][1] - ends[0][1])
        if span > 1e-12:
            t = ((point[0] - ends[0][0]) * (ends[1][0] - ends[0][0])
                 + (point[1] - ends[0][1]) * (ends[1][1] - ends[0][1])) / (span * span)
        return -0.05 <= t <= 1.05
    return hit_trim_target(point, (curve,)) is not None


def _curve_noun(curve) -> str:
    name = getattr(curve, 'name', '') or ''
    if name:
        return name
    if isinstance(curve, OverlayLine):
        return 'that line'
    if _is_arc(curve):
        return 'that arc'
    if isinstance(curve, OverlayCircle):
        return 'that circle'
    return 'that curve'


def _power_summary(names, placed) -> str:
    from kenforma.ui.sketch_trim import _where

    where = _where(placed)
    if not names:
        return f'Trimmed the stroke on {where}.'
    if len(names) == 1:
        return f'Trimmed {names[0]} on {where}.'
    if len(names) == 2:
        return f'Trimmed {names[0]} and {names[1]} on {where}.'
    head = ', '.join(names[:-1])
    return f'Trimmed {head}, and {names[-1]} on {where}.'


__all__ = [
    'STROKE_MISS', 'WAITING_CIRCLE',
    'apply_power_trim', 'commit_sketch_edit', 'commit_source', 'gesture_edit',
    'note_circle_split', 'release_is_click', 'stroke_hits',
]
