"""
kenforma.drawing.annotation.centerline
======================================
A centreline on a revolved axis, or a centre mark where that axis
is end-on.

The axis comes from the part's revolve feature (point and direction,
in millimetres). Which of the two marks to draw is decided by the
view: in-plane when the axis is nearly perpendicular to the look
direction, end-on when it is nearly parallel. Sheet coordinates use
the view's own ``to_sheet``, so the mark lands on the projected
geometry rather than on a second projector.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from kenforma.drawing._abc import Annotation
from kenforma.drawing.backend._styles import (
    DASH_CENTER,
    LINE_WIDTH_CENTER,
)
from kenforma.drawing.layout.lead_rulings import CENTRELINE_RULES


def extend_sheet_segment(a, b, overshoot_mm: float):
    """Move each end of a sheet-space segment out by ``overshoot_mm``.

    The distance is in sheet millimetres along the segment. It does
    not depend on the view scale: the caller passes endpoints that
    are already on the sheet.
    """
    x0, y0 = a
    x1, y1 = b
    dx, dy = x1 - x0, y1 - y0
    norm = math.hypot(dx, dy)
    if norm < 1e-9 or overshoot_mm == 0:
        return (a, b)
    ux, uy = dx / norm, dy / norm
    return (
        (x0 - ux * overshoot_mm, y0 - uy * overshoot_mm),
        (x1 + ux * overshoot_mm, y1 + uy * overshoot_mm),
    )


def centre_mark_segments(centre, radius_sheet: float,
                         overshoot_mm: float, gap_mm: float) -> list:
    """Four arms of an end-on centre mark, in sheet millimetres.

    Each arm runs from half of ``gap_mm`` out to the circle radius
    plus ``overshoot_mm``. The blank at the centre is ``gap_mm``.
    """
    cx, cy = centre
    outer = float(radius_sheet) + float(overshoot_mm)
    half_gap = float(gap_mm) / 2.0
    if outer <= half_gap:
        half_gap = 0.0
    return [
        ((cx - outer, cy), (cx - half_gap, cy)),
        ((cx + half_gap, cy), (cx + outer, cy)),
        ((cx, cy - outer), (cx, cy - half_gap)),
        ((cx, cy + half_gap), (cx, cy + outer)),
    ]


def _trim_arm(arm, blockers, separation_mm: float = 0.4) -> list:
    """The parts of ``arm`` that are not already a centreline witness.

    ``arm`` and each blocker are ``((x0, y0), (x1, y1))``. A blocker
    counts when it lies on the arm. A leftover shorter than half a
    millimetre is dropped, so the mark does not keep a sliver of the
    doubled dash.
    """
    (x0, y0), (x1, y1) = arm
    dx, dy = x1 - x0, y1 - y0
    length = math.hypot(dx, dy)
    if length < 1e-6:
        return []
    ux, uy = dx / length, dy / length
    spans = [(0.0, length)]
    for (ax, ay), (bx, by) in blockers:
        rx, ry = bx - ax, by - ay
        other = math.hypot(rx, ry)
        if other < 1e-6:
            continue
        if abs(dx * ry - dy * rx) / (length * other) > 0.15:
            continue
        sep = abs((ax - x0) * (-uy) + (ay - y0) * ux)
        if sep > separation_mm:
            continue
        t0 = (ax - x0) * ux + (ay - y0) * uy
        t1 = (bx - x0) * ux + (by - y0) * uy
        lo, hi = (t0, t1) if t0 <= t1 else (t1, t0)
        spans = _subtract_span(spans, lo - 0.05, hi + 0.05)
    kept = []
    for lo, hi in spans:
        if hi - lo < 0.5:
            continue
        kept.append((
            (x0 + ux * lo, y0 + uy * lo),
            (x0 + ux * hi, y0 + uy * hi),
        ))
    return kept


def _subtract_span(spans, lo, hi) -> list:
    kept = []
    for start, end in spans:
        if hi <= start or lo >= end:
            kept.append((start, end))
            continue
        if lo > start:
            kept.append((start, min(lo, end)))
        if hi < end:
            kept.append((max(hi, start), end))
    return [(start, end) for start, end in kept if end - start > 1e-6]


def _split_around_values(segment, drawing, backend, view) -> list:
    """Break an axis centreline where a value sits on it.

    The gap is the value's own box. A centreline through the glyphs
    is the same touch the sheet gate counts. Centre marks are not
    passed here.
    """
    if drawing is None or backend is None:
        return [segment]
    from kenforma.drawing.annotation.dimension import (
        LinearDimension,
        _clip_segment_to_box,
        _estimated_text_width_mm,
        _value_box,
    )
    from kenforma.drawing.backend._styles import dim_text_height

    (x0, y0), (x1, y1) = segment
    dx, dy = x1 - x0, y1 - y0
    length = math.hypot(dx, dy)
    if length < 1e-6:
        return [segment]
    ux, uy = dx / length, dy / length
    height = dim_text_height(backend)
    spans = [(0.0, length)]
    for ann in getattr(drawing, 'annotations', ()) or ():
        if not isinstance(ann, LinearDimension):
            continue
        if getattr(getattr(ann, 'from_', None), 'view', None) is not view:
            continue
        laid = ann._layout(backend, drawing)
        if not laid:
            continue
        geom, text = laid
        if not text:
            continue
        box = _value_box(
            geom.text_pos, geom.text_angle,
            _estimated_text_width_mm(text, height), height,
        )
        clipped = _clip_segment_to_box((x0, y0), (x1, y1), box)
        if clipped is None:
            continue
        t0 = ((clipped[0][0] - x0) * ux + (clipped[0][1] - y0) * uy)
        t1 = ((clipped[1][0] - x0) * ux + (clipped[1][1] - y0) * uy)
        lo, hi = (t0, t1) if t0 <= t1 else (t1, t0)
        spans = _subtract_span(spans, lo - 0.4, hi + 0.4)
    kept = []
    for lo, hi in spans:
        if hi - lo < 0.5:
            continue
        kept.append((
            (x0 + ux * lo, y0 + uy * lo),
            (x0 + ux * hi, y0 + uy * hi),
        ))
    return kept or [segment]


def _witness_centreline_segments(drawing, view, backend) -> list:
    """Centreline witnesses of linear dimensions on ``view``."""
    from kenforma.drawing.annotation.dimension import (
        LinearDimension,
        _extension_runs,
    )

    found = []
    for ann in getattr(drawing, 'annotations', ()) or ():
        if not isinstance(ann, LinearDimension):
            continue
        if not (getattr(ann, 'centreline_witness', '') or ''):
            continue
        if getattr(getattr(ann, 'from_', None), 'view', None) is not view:
            continue
        laid = ann._layout(backend, drawing)
        if not laid:
            continue
        geom, _text = laid
        for pieces, centreline in _extension_runs(geom):
            if centreline:
                found.extend(pieces)
    return found


def _clip_span(ox, oy, dx, dy, xmin, ymin, xmax, ymax):
    """Parameter span of the line through ``(ox, oy)`` inside the rect."""
    ts = []
    if abs(dx) > 1e-12:
        for x in (xmin, xmax):
            t = (x - ox) / dx
            y = oy + t * dy
            if ymin - 1e-6 <= y <= ymax + 1e-6:
                ts.append(t)
    if abs(dy) > 1e-12:
        for y in (ymin, ymax):
            t = (y - oy) / dy
            x = ox + t * dx
            if xmin - 1e-6 <= x <= xmax + 1e-6:
                ts.append(t)
    if len(ts) < 2:
        return None
    ts.sort()
    return ts[0], ts[-1]


@dataclass
class Centerline(Annotation):
    """Axis centreline (``kind='line'``) or end-on centre mark (``kind='mark'``).

    ``origin_mm`` is a point on the axis and ``direction`` is a unit
    vector, both in the drawing's millimetre frame (the revolve
    feature stores the point in metres; the caller converts).
    """

    view: object
    origin_mm: tuple
    direction: tuple
    kind: str = 'line'
    #: Model radius of the circle this mark belongs to. ``None`` keeps
    #: the revolved-axis mark, which uses the distance to the view bbox.
    radius_mm: float | None = None
    #: Sheet-mm past the outline. ``None`` uses the project overshoot.
    #: A shorter value keeps an arm off a neighbouring value.
    overshoot_mm: float | None = None

    def uses_default_tolerance(self) -> bool:
        return False

    def segments(self, drawing=None, backend=None) -> list:
        """Sheet-space ``((x0, y0), (x1, y1))`` pairs.

        Raises the view's HLR error when pythonocc is not installed,
        which the backend records as a skip. A centre-mark arm that
        lies on a dimension's centreline witness is not drawn again.
        """
        from OCC.Core.gp import gp_Pnt

        from kenforma.drawing.view._hidden_line import (
            _project_point,
            projector_for,
        )

        data = self.view.hidden_line_data()
        if data.bbox is None:
            return []
        look = self.view.effective_look_dir
        projector = projector_for(look)
        origin = gp_Pnt(*self.origin_mm)
        o2 = _project_point(projector, origin)
        scale = self.view.effective_scale or 1.0
        overshoot = (
            CENTRELINE_RULES.overshoot_mm
            if self.overshoot_mm is None else float(self.overshoot_mm)
        )

        xmin, ymin, xmax, ymax = data.bbox
        if self.kind == 'mark':
            centre = self.view.to_sheet(o2)
            if self.radius_mm is not None:
                radius_sheet = float(self.radius_mm) * scale
                return self._trimmed(centre_mark_segments(
                    centre, radius_sheet,
                    overshoot,
                    CENTRELINE_RULES.mark_gap_mm,
                ), drawing, backend)
            # Feature radius is the shortest positive distance from the
            # projected axis to the view bbox, not half the bbox. A
            # handle that stretches the bbox must not lengthen the mark.
            distances = [
                edge for edge in (
                    o2[0] - xmin, xmax - o2[0],
                    o2[1] - ymin, ymax - o2[1],
                )
                if edge > 1e-6
            ]
            radius_view = min(distances) if distances else 0.0
            radius_sheet = radius_view * scale
            return self._trimmed(centre_mark_segments(
                centre, radius_sheet,
                overshoot,
                CENTRELINE_RULES.mark_gap_mm,
            ), drawing, backend)

        step = gp_Pnt(*(
            self.origin_mm[i] + self.direction[i] * 100.0 for i in range(3)
        ))
        p2 = _project_point(projector, step)
        dx, dy = p2[0] - o2[0], p2[1] - o2[1]
        norm = math.hypot(dx, dy)
        if norm < 1e-9:
            return []
        dx, dy = dx / norm, dy / norm
        span = _clip_span(o2[0], o2[1], dx, dy, xmin, ymin, xmax, ymax)
        if span is None:
            return []
        t0, t1 = span
        a = self.view.to_sheet((o2[0] + t0 * dx, o2[1] + t0 * dy))
        b = self.view.to_sheet((o2[0] + t1 * dx, o2[1] + t1 * dy))
        return _split_around_values(
            extend_sheet_segment(a, b, overshoot),
            drawing, backend, self.view,
        )

    def _trimmed(self, arms, drawing, backend) -> list:
        if not arms or drawing is None or backend is None or self.kind != 'mark':
            return list(arms)
        blockers = _witness_centreline_segments(drawing, self.view, backend)
        if not blockers:
            return list(arms)
        trimmed = []
        for arm in arms:
            trimmed.extend(_trim_arm(arm, blockers))
        return trimmed

    def render(self, backend, drawing) -> None:
        from kenforma.drawing.backend._styles import fmt

        for (x0, y0), (x1, y1) in self.segments(drawing, backend):
            dash = f' stroke-dasharray="{DASH_CENTER}"'
            backend.emit_line(
                f'    <line class="centerline" x1="{fmt(x0)}" y1="{fmt(y0)}" '
                f'x2="{fmt(x1)}" y2="{fmt(y1)}" '
                f'stroke="#000000" stroke-width="{fmt(LINE_WIDTH_CENTER)}" '
                f'fill="none"{dash}/>'
            )

    def render_pdf(self, backend, drawing) -> None:
        canvas = backend._canvas
        canvas.saveState()
        canvas.setStrokeColorRGB(0, 0, 0)
        canvas.setLineWidth(LINE_WIDTH_CENTER)
        canvas.setDash([float(part) for part in DASH_CENTER.split()])
        for (x0, y0), (x1, y1) in self.segments(drawing, backend):
            canvas.line(x0, y0, x1, y1)
        canvas.restoreState()

    def render_latex(self, backend, drawing) -> None:
        from kenforma.drawing.annotation._latex_helpers import dash_pattern
        from kenforma.drawing.backend._styles import fmt

        dash = ''
        pattern = dash_pattern(DASH_CENTER)
        if pattern:
            dash = pattern + ', '
        for (x0, y0), (x1, y1) in self.segments(drawing, backend):
            backend.emit_line(
                f'  \\draw[{dash}line width={fmt(LINE_WIDTH_CENTER)}mm] '
                f'({fmt(x0)},{fmt(y0)}) -- ({fmt(x1)},{fmt(y1)});'
            )

    def render_dxf(self, backend, drawing) -> None:
        from kenforma.drawing.annotation._dxf_helpers import dxf_draw_polyline

        for (a, b) in self.segments(drawing, backend):
            dxf_draw_polyline(
                backend, [a, b], width_mm=LINE_WIDTH_CENTER,
                linetype='CENTER',
            )
