"""Hover preview for Power Trim and Extend. Planning does not write."""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Optional, Sequence

from kenforma.ui.picking import Refusal
from kenforma.ui.sketch_constraint import HIT_M, OverlayCircle, OverlayLine
from kenforma.ui.sketch_power_trim import stroke_hits
from kenforma.ui.sketch_trim import (
    KIND_EXTEND, KIND_TRIM,
    ArcEdit, GapEdit, LineEdit,
    hit_trim_target, resolve_extend, resolve_trim, whole_delete_is_safe,
    _ends, _uv,
)
from kenforma.ui.theme import current_theme as _current_theme

#: Power Trim drop stroke — theme ``error`` role.
REMOVE_STROKE_RGBA = _current_theme().rgba8('error')
REMOVE_STROKE_WIDTH = 3.5
# Parked on #3211: grow green #64D282. No green theme role.
GROW_STROKE_RGBA = (100, 210, 130, 255)
GROW_STROKE_WIDTH = 2.5


@dataclass(frozen=True)
class PreviewSpan:
    """One painted span in sketch UV metres."""
    kind: str
    start: Optional[tuple] = None
    end: Optional[tuple] = None
    center: Optional[tuple] = None
    radius: Optional[float] = None
    start_angle: Optional[float] = None
    sweep_angle: Optional[float] = None


@dataclass(frozen=True)
class TrimPreview:
    """What the overlay paints while Trim or Extend is armed."""
    tool: str
    action: str
    spans: tuple
    target_name: str = ''


@dataclass
class PreviewMemo:
    """One hover slot: same tool, target, and span skips ``resolve_*``."""

    kind: str = ''
    target_key: str = ''
    span_id: str = ''
    spans: tuple = ()
    preview: Optional[TrimPreview] = None

    def clear(self) -> None:
        self.kind = self.target_key = self.span_id = ''
        self.spans = ()
        self.preview = None

    def reuse(self, kind: str, target, uv) -> Optional[TrimPreview]:
        if self.preview is None or self.kind != kind:
            return None
        if self.target_key != _target_key(target):
            return None
        point = _uv(uv)
        if point is None:
            return None
        if self.preview.action == 'remove':
            return self.preview if any(
                _uv_on_span(point, span) for span in self.spans) else None
        if self.span_id and self.span_id == _end_token(target, point):
            return self.preview
        return None

    def store(self, kind: str, target, preview: TrimPreview, span_id: str) -> None:
        self.kind = kind
        self.target_key = _target_key(target)
        self.span_id = span_id
        self.spans = preview.spans
        self.preview = preview


def _miss(memo):
    if memo is not None:
        memo.clear()
    return None


def preview_at(kind: str, uv, entities: Sequence, memo=None, *,
               source=None, placed=None) -> Optional[TrimPreview]:
    """The hover preview at sketch-UV ``uv``, or None.

    ``memo`` is a one-slot :class:`PreviewMemo` reused across hovers.
    Whole-entity remove uses :func:`whole_delete_is_safe` — the same
    deny-by-default predicate as the click — so a hover never paints
    ``remove`` on a click that would refuse. ``source`` and ``placed``
    are required for that gate; without them the preview misses.
    """
    if kind not in (KIND_TRIM, KIND_EXTEND):
        return _miss(memo)
    parsed = _uv(uv)
    if parsed is None:
        return _miss(memo)
    target = hit_trim_target(parsed, entities)
    if target is None:
        return _miss(memo)
    if memo is not None:
        cached = memo.reuse(kind, target, parsed)
        if cached is not None:
            return cached
    others = [
        item for item in entities
        if item is not target
        and (isinstance(item, OverlayLine) or isinstance(item, OverlayCircle))
    ]
    planned = _planned(kind, target, others, parsed)
    if isinstance(planned, Refusal) or planned is None:
        if (kind == KIND_TRIM
                and isinstance(planned, Refusal)
                and getattr(planned, 'error_code', '') == 'no_intersection'
                and whole_delete_is_safe(source, placed, target)):
            spans = _whole_entity_spans(target)
            if spans:
                name = str(getattr(target, 'name', '')
                           or getattr(target, 'write_name', '') or '')
                preview = TrimPreview(
                    tool=kind, action='remove', spans=tuple(spans),
                    target_name=name)
                if memo is not None:
                    memo.store(kind, target, preview, 'delete')
                return preview
        return _miss(memo)
    spans = _spans_from_edit(planned)
    if not spans:
        return _miss(memo)
    name = str(getattr(target, 'name', '') or getattr(target, 'write_name', '')
               or '')
    action = 'grow' if kind == KIND_EXTEND else 'remove'
    preview = TrimPreview(
        tool=kind, action=action, spans=tuple(spans), target_name=name)
    if memo is not None:
        memo.store(kind, target, preview, _span_id(planned))
    return preview


def preview_stroke(samples, entities: Sequence, *,
                   source=None, placed=None) -> Optional[TrimPreview]:
    """Preview every span a power-trim stroke would cut.

    All-or-nothing: if any hit would refuse on commit, paint nothing.
    """
    spans = []
    names = []
    for entity, uv in stroke_hits(samples, entities):
        got = preview_at(
            KIND_TRIM, uv, entities, source=source, placed=placed)
        if got is None:
            return None
        spans.extend(got.spans)
        if got.target_name and got.target_name not in names:
            names.append(got.target_name)
    if not spans:
        return None
    return TrimPreview(
        tool=KIND_TRIM, action='remove', spans=tuple(spans),
        target_name=', '.join(names))


def _planned(kind: str, target, others, uv):
    if kind == KIND_EXTEND:
        return resolve_extend(target, others, uv)
    if isinstance(target, OverlayCircle) and getattr(target, 'kind', '') == 'circle':
        from kenforma.ui.sketch_trim import _gap_from_plan
        return _gap_from_plan(target, others, uv, 'circle')
    return resolve_trim(target, others, uv)


def _spans_from_edit(planned):
    if isinstance(planned, LineEdit):
        return _line_spans(planned)
    if isinstance(planned, ArcEdit):
        return _arc_spans(planned)
    if isinstance(planned, GapEdit):
        return _gap_spans(planned)
    return ()


def _whole_entity_spans(target):
    """The full curve a zero-crossing Trim click or stroke will delete."""
    if isinstance(target, OverlayLine):
        ends = _ends(target)
        if ends is None:
            return ()
        return (_line_span(ends[0], ends[1]),)
    if not isinstance(target, OverlayCircle):
        return ()
    centre = _uv(target.center_uv)
    try:
        radius = float(target.radius or 0.0)
    except (TypeError, ValueError):
        return ()
    if centre is None or radius <= 0.0:
        return ()
    if getattr(target, 'kind', '') == 'arc':
        start = target.start_angle
        sweep = target.sweep_angle
        if start is None or sweep is None:
            return ()
        return (_arc_span(centre, radius, float(start), float(sweep)),)
    return (_arc_span(centre, radius, 0.0, 2.0 * math.pi),)


def _line_spans(planned: LineEdit):
    ends = _ends(planned.line)
    cut = _uv(planned.point_uv)
    if ends is None or cut is None:
        return ()
    start, end = ends
    if planned.kind == KIND_EXTEND:
        if planned.replace == 'start':
            return (_line_span(cut, start),)
        return (_line_span(end, cut),)
    if planned.replace == 'start':
        return (_line_span(start, cut),)
    return (_line_span(cut, end),)


def _arc_spans(planned: ArcEdit):
    arc = planned.arc
    centre = _uv(arc.center_uv)
    radius = float(arc.radius or 0.0)
    if centre is None or radius <= 0.0:
        return ()
    start = float(arc.start_angle)
    sweep = float(arc.sweep_angle)
    if planned.kind == KIND_EXTEND:
        if planned.replace == 'start':
            grown = start - planned.start_angle
            return (_arc_span(centre, radius, planned.start_angle, grown),)
        grown = (planned.start_angle + planned.sweep_angle) - (start + sweep)
        return (_arc_span(centre, radius, start + sweep, grown),)
    if planned.replace == 'start':
        return (_arc_span(centre, radius, start, planned.start_angle - start),)
    kept_end = planned.start_angle + planned.sweep_angle
    return (_arc_span(centre, radius, kept_end, (start + sweep) - kept_end),)


def _gap_spans(planned: GapEdit):
    pieces = tuple(planned.pieces or ())
    if not pieces:
        return ()
    first = pieces[0]
    if hasattr(first, 'start') and hasattr(first, 'end'):
        if len(pieces) < 2:
            return ()
        start = _uv(pieces[0].end)
        end = _uv(pieces[1].start)
        if start is None or end is None:
            return ()
        return (_line_span(start, end),)
    if not hasattr(first, 'start_angle'):
        return ()
    if len(pieces) >= 2:
        left, right = pieces[0], pieces[1]
        centre = _uv(left.center)
        radius = float(left.radius or 0.0)
        if centre is None or radius <= 0.0:
            return ()
        start = float(left.start_angle) + float(left.sweep_angle)
        sweep = float(right.start_angle) - start
        return (_arc_span(centre, radius, start, sweep),)
    centre = _uv(first.center)
    radius = float(first.radius or 0.0)
    if centre is None or radius <= 0.0:
        return ()
    start = float(first.start_angle) + float(first.sweep_angle)
    leftover = math.copysign(
        2.0 * math.pi - abs(float(first.sweep_angle)),
        float(first.sweep_angle) or 1.0)
    return (_arc_span(centre, radius, start, leftover),)


def _line_span(start, end) -> PreviewSpan:
    return PreviewSpan(kind='line', start=start, end=end)


def _arc_span(center, radius, start_angle, sweep_angle) -> PreviewSpan:
    return PreviewSpan(
        kind='arc', center=center, radius=float(radius),
        start_angle=float(start_angle), sweep_angle=float(sweep_angle))


def _target_key(target) -> str:
    return str(id(target))


def _span_id(planned) -> str:
    return str(getattr(planned, 'replace', '') or type(planned).__name__)


def _end_token(target, uv) -> str:
    ends = _ends(target) if isinstance(target, OverlayLine) else None
    if ends is None:
        return ''
    d0 = math.hypot(uv[0] - ends[0][0], uv[1] - ends[0][1])
    d1 = math.hypot(uv[0] - ends[1][0], uv[1] - ends[1][1])
    return 'start' if d0 <= d1 else 'end'


def _uv_on_span(uv, span) -> bool:
    if getattr(span, 'kind', '') == 'line' and span.start and span.end:
        return _dist_to_segment(uv, span.start, span.end) <= HIT_M
    if getattr(span, 'kind', '') != 'arc' or not span.center or not span.radius:
        return False
    dx = uv[0] - span.center[0]
    dy = uv[1] - span.center[1]
    if abs(math.hypot(dx, dy) - float(span.radius)) > HIT_M:
        return False
    start = float(span.start_angle or 0.0)
    sweep = float(span.sweep_angle or 0.0)
    if abs(sweep) < 1e-12:
        return True
    ang = math.atan2(dy, dx)
    from kenforma.ui.sketch_trim import _arc_param
    param = _arc_param(ang, start, sweep)
    return param is not None and -1e-9 <= param <= 1.0 + 1e-9


def _dist_to_segment(point, start, end) -> float:
    dx = end[0] - start[0]
    dy = end[1] - start[1]
    span = math.hypot(dx, dy)
    if span < 1e-12:
        return math.hypot(point[0] - start[0], point[1] - start[1])
    t = ((point[0] - start[0]) * dx + (point[1] - start[1]) * dy) / (span * span)
    t = min(1.0, max(0.0, t))
    return math.hypot(point[0] - (start[0] + t * dx),
                      point[1] - (start[1] + t * dy))


def preview_pen_style(preview: TrimPreview) -> tuple:
    """``(rgba, width, dashed)`` the overlay paints for ``preview``."""
    if preview.action == 'grow':
        return GROW_STROKE_RGBA, GROW_STROKE_WIDTH, True
    return REMOVE_STROKE_RGBA, REMOVE_STROKE_WIDTH, False
