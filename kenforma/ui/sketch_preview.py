"""
kenforma.ui.sketch_preview
==========================
SketchPreviewWidget — 2D sketch preview using QPainter.

Renders the solved sketch entities from a Part's feature tree:
    points    → small filled circles
    lines     → solid strokes
    arcs      → arc strokes
    circles   → full circle strokes
    curves    → polyline strokes (parametric / explicit / implicit)
    construction → dashed, dimmer

Colours come from the live theme table (``kenforma.ui.theme``) so a
palette switch restyles the preview with the rest of the UI.

Interaction:
    Mouse wheel     zoom in/out
    Left drag       pan
    Right click     reset view (fit to sketch)

Round 2: this widget will be replaced by the full SDF raymarcher
viewport. Until then it provides immediate visual feedback.
"""

from __future__ import annotations

import math
from typing import Optional, TYPE_CHECKING

import numpy as np

try:
    from PyQt6.QtWidgets import QWidget, QSizePolicy
    from PyQt6.QtCore import Qt, QPointF, QRectF, pyqtSignal
    from PyQt6.QtGui import (
        QPainter, QPen, QBrush, QColor, QFont, QPainterPath,
        QWheelEvent, QMouseEvent, QPaintEvent,
    )
except ImportError:
    raise ImportError("PyQt6 required — pip install PyQt6")

if TYPE_CHECKING:
    from kenforma.sketch import Sketch
    from kenforma.part import Part


# ── Live theme roles (#3366) ──────────────────────────────────────────────────

def preview_colors(theme=None) -> dict:
    """QColor map for one paint. Reads the live (or given) palette."""
    from kenforma.ui.theme import current_theme

    t = theme or current_theme()
    return {
        'surface': QColor(t.panels),
        'grid': QColor(t.grid_minor),
        'axis': QColor(t.panel_text_secondary),
        'text': QColor(t.panel_text),
        'line': QColor(t.sketch_under_defined),
        'point': QColor(t.sketch_fully_defined),
        'circle': QColor(t.accent),
        'curve': QColor(t.selection),
        'construction': QColor(t.construction),
        'error': QColor(t.error),
        'selected': QColor(t.selection),
    }


def _stroke_px() -> float:
    from kenforma.ui.theme import EDGE_STROKE_PX
    return float(EDGE_STROKE_PX)

#: Sketch coordinates are SI metres and dimensions are millimetres; this
#: is the one conversion, so a paint that mixes the two has one thing to
#: get wrong rather than three.
_MM = 1000.0

#: How close the pointer must look to a dimension to grab it, in pixels.
#: Pixels rather than millimetres because a dimension is aimed at with a
#: pointer: what matters is how close it looks, not how close it is on a
#: part that may be zoomed to any size.
_GRAB_PAD_PX = 8.0

#: Sketch millimetres a drag must cover before it counts as a resize
#: rather than a click that wobbled. The same threshold, and the same
#: reason, as a dragged view and a dragged sheet dimension.
_MIN_DRAG_MM = 1.0


class SketchPreviewWidget(QWidget):
    """
    2D sketch preview widget.

    Receives a Sketch object and renders all its entities
    using QPainter. Supports pan and zoom.
    """

    sketch_changed = pyqtSignal(object)   # Sketch or None
    #: One line for the status bar while a drag is going on.
    status_message = pyqtSignal(str)
    #: U1 item 3, the sketch half: a dimension was dragged. Carries what
    #: it measures now and what the drag asks for, both in model
    #: millimetres, and what to call it in a message.
    #:
    #: Two values rather than an index because the edit is traced *by
    #: value* — ``dimension_drag.apply_resize`` searches the part for the
    #: one length that equals this one — so an index nothing downstream
    #: uses would only be bookkeeping that can go stale between a render
    #: and a drop.
    dimension_resized = pyqtSignal(float, float, str)
    #: Dragging the caption moves the label (K5 ``at=``). Arrow / line
    #: drags still emit :attr:`dimension_resized`.
    dimension_label_moved = pyqtSignal(object, float, float)
    dimension_edit_requested = pyqtSignal(int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._sketch:  Optional['Sketch'] = None
        self._sketch_name: str = ''

        # View transform: world (SI metres) → widget pixels
        self._scale:   float   = 1000.0    # pixels per metre (default ≈ 1px/mm)
        self._offset_x: float  = 0.0       # pixels
        self._offset_y: float  = 0.0

        # Pan state
        self._pan_start: Optional[QPointF] = None

        # U1 item 3. Dimensions are drawn always; dragging one needs the
        # mode, because a left-drag already pans and a gesture that
        # rewrites a file must not be something the hand finds by
        # accident. Same arrangement as the drawing preview's.
        self._dimension_mode = False
        self._dimensions: list = []
        self._hide_dimensions = False
        self._dof_session = None
        self._dof_report_generation = None
        self._grabbed: Optional[object] = None
        self._grab_world: Optional[tuple] = None
        self._grab_label: bool = False
        self._transform_preview: tuple = ()

        self.setMinimumSize(200, 200)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setMouseTracking(True)
        self.setAutoFillBackground(False)

    def apply_theme(self, theme=None) -> None:
        """Repaint from the live palette. Colours are read at paint time."""
        del theme
        self.update()

    # ── Public API ────────────────────────────────────────────────────────────

    def load_sketch(self, sketch: Optional['Sketch'],
                    name: str = '', findings=None) -> None:
        """Set the sketch to display and fit it to the viewport."""
        from kenforma.ui.sketch_dimension import dimension_boxes

        self._sketch      = sketch
        self._sketch_name = name
        self._dimensions  = (
            dimension_boxes(sketch, findings=findings)
            if sketch is not None else [])
        self._grabbed = None
        self._grab_label = False
        session = getattr(self, '_dof_session', None)
        self._dof_report_generation = (
            getattr(session, 'generation', None) if session is not None else None)
        if sketch is not None:
            self._fit_to_sketch(sketch)
        self.update()
        self.sketch_changed.emit(sketch)

    def _sync_dimension_findings(self) -> None:
        """Rebuild boxes when the DOF report generation changes. Not per paint."""
        session = getattr(self, '_dof_session', None)
        if session is None or self._sketch is None:
            return
        generation = session.generation
        if generation == getattr(self, '_dof_report_generation', None):
            return
        from kenforma.ui.sketch_dimension import dimension_boxes

        report = session.current_report()
        findings = report.findings if report is not None else None
        grabbed_index = getattr(self._grabbed, 'index', None)
        self._dimensions = dimension_boxes(self._sketch, findings=findings)
        self._dof_report_generation = generation
        if grabbed_index is None:
            return
        for box in self._dimensions:
            if box.index == grabbed_index:
                self._grabbed = box
                return

    # ── U1 item 3: dragging a dimension ───────────────────────────────────────

    @property
    def dimension_mode(self) -> bool:
        """Whether a left-drag resizes rather than pans."""
        return self._dimension_mode

    def set_dimension_mode(self, on: bool) -> None:
        self._dimension_mode = bool(on)
        self._pan_start = None
        self._grabbed = None
        self._grab_label = False
        self.setCursor(
            Qt.CursorShape.SizeAllCursor if on
            else Qt.CursorShape.ArrowCursor)
        self.update()

    @property
    def draggable_dimensions(self) -> int:
        """How many dimensions a drag could pick up. 0 disables it."""
        from kenforma.ui.sketch_dimension import draggable_dimension_boxes

        return len(draggable_dimension_boxes(self._dimensions))

    def load_part(self, part: 'Part') -> None:
        """
        Load the most recent sketch from a Part's feature tree.
        Picks the last sketch feature — typically the last profile drawn.
        """
        sketches = [
            (f.name, f.params['sketch'])
            for f in part.features
            if f.kind == 'sketch' and 'sketch' in f.params
        ]
        if sketches:
            name, sk = sketches[-1]
            self.load_sketch(sk, name)
        else:
            self.load_sketch(None)

    def clear(self) -> None:
        self._sketch = None
        self._dimensions = []
        self._grabbed = None
        self._transform_preview = ()
        self.update()

    def set_transform_preview(self, chains) -> None:
        """Dashed UV polylines of a live Move / Copy / Rotate / Scale / Stretch."""
        self._transform_preview = tuple(
            tuple((float(pt[0]), float(pt[1])) for pt in chain)
            for chain in (chains or ())
            if chain
        )
        self.update()

    # ── Fit / zoom ────────────────────────────────────────────────────────────

    def _fit_to_sketch(self, sketch: 'Sketch') -> None:
        """Scale and centre the view so the sketch fills ~80% of the widget."""
        bbox = self._sketch_bbox(sketch)
        if bbox is None:
            return

        x0, y0, x1, y1 = bbox
        w_world = max(x1 - x0, 1e-6)
        h_world = max(y1 - y0, 1e-6)

        # Pixel dimensions with 10% margin
        pw = self.width()  or 400
        ph = self.height() or 400
        margin = 0.10

        scale_x = pw * (1 - 2*margin) / w_world
        scale_y = ph * (1 - 2*margin) / h_world
        self._scale = min(scale_x, scale_y)

        # Centre
        cx_world = (x0 + x1) / 2
        cy_world = (y0 + y1) / 2
        self._offset_x = pw / 2 - cx_world * self._scale
        self._offset_y = ph / 2 + cy_world * self._scale   # y-flip

    def _sketch_bbox(self, sketch: 'Sketch'):
        """Return (x0, y0, x1, y1) bounding box of all entities in SI."""
        xs, ys = [], []

        for pt in sketch._points.values():
            xs.append(pt.x); ys.append(pt.y)

        for ln in sketch._lines.values():
            xs += [ln.start.x, ln.end.x]
            ys += [ln.start.y, ln.end.y]

        for c in sketch._circles.values():
            xs += [c.center.x - c.radius, c.center.x + c.radius]
            ys += [c.center.y - c.radius, c.center.y + c.radius]

        for a in sketch._arcs.values():
            pts = a.to_polyline(32)
            xs += list(pts[:, 0]); ys += list(pts[:, 1])

        for cv in sketch._curves.values():
            try:
                pts = cv.evaluate()
                xs += list(pts[:, 0]); ys += list(pts[:, 1])
            except (ValueError, TypeError, AttributeError):
                # Curve evaluation may fail on degenerate parameterizations
                # or unsupported user expressions. Skip the curve in the
                # bbox calculation rather than crashing the whole preview.
                pass

        if not xs:
            return None

        pad = max((max(xs) - min(xs)) * 0.15, 0.001)
        return min(xs)-pad, min(ys)-pad, max(xs)+pad, max(ys)+pad

    # ── Coordinate transforms ─────────────────────────────────────────────────

    def _w2s(self, x: float, y: float) -> QPointF:
        """World (SI metres) → screen pixels. Y is flipped (screen Y down)."""
        sx = x * self._scale + self._offset_x
        sy = -y * self._scale + self._offset_y
        return QPointF(sx, sy)

    def _s2w(self, sx: float, sy: float) -> tuple[float, float]:
        """Screen pixels → world (SI metres)."""
        x = (sx - self._offset_x) / self._scale
        y = -(sy - self._offset_y) / self._scale
        return x, y

    # ── Paint ─────────────────────────────────────────────────────────────────

    def paintEvent(self, event: QPaintEvent) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)

        # Background
        colors = preview_colors()
        p.fillRect(self.rect(), colors['surface'])

        self._draw_grid(p, colors)
        self._draw_origin(p, colors)

        if self._sketch is not None:
            self._draw_sketch(p, self._sketch, colors)
            self._draw_transform_preview(p, colors)
            self._draw_dimensions(p, colors)
            self._draw_sketch_name(p, colors)
        else:
            self._draw_empty_state(p, colors)

        p.end()

    def _draw_grid(self, p: QPainter, colors=None) -> None:
        """Light grid lines at sensible intervals in world units."""
        w, h = self.width(), self.height()

        # Pick a grid spacing that gives ~40–100px per cell
        raw_spacing = 80 / self._scale   # metres
        # Round to nearest nice value
        mag = 10 ** math.floor(math.log10(raw_spacing))
        for step in (1, 2, 5, 10):
            spacing = step * mag
            if spacing * self._scale >= 40:
                break

        x0, y0 = self._s2w(0, h)
        x1, y1 = self._s2w(w, 0)

        colors = colors or preview_colors()
        pen = QPen(colors['grid'], 0.5)
        pen.setStyle(Qt.PenStyle.SolidLine)
        p.setPen(pen)

        # Vertical lines
        gx = math.floor(x0 / spacing) * spacing
        while gx <= x1:
            pt0 = self._w2s(gx, y0)
            pt1 = self._w2s(gx, y1)
            p.drawLine(pt0, pt1)
            gx += spacing

        # Horizontal lines
        gy = math.floor(y0 / spacing) * spacing
        while gy <= y1:
            pt0 = self._w2s(x0, gy)
            pt1 = self._w2s(x1, gy)
            p.drawLine(pt0, pt1)
            gy += spacing

    def _draw_transform_preview(self, p: QPainter, colors=None) -> None:
        """Dashed live transform. Not the file yet."""
        chains = getattr(self, '_transform_preview', ()) or ()
        if not chains:
            return
        colors = colors or preview_colors()
        pen = QPen(colors['selected'], _stroke_px(), Qt.PenStyle.DashLine)
        p.setPen(pen)
        p.setBrush(Qt.BrushStyle.NoBrush)
        for chain in chains:
            pts = [self._w2s(float(pt[0]), float(pt[1])) for pt in chain]
            for index in range(len(pts) - 1):
                p.drawLine(pts[index], pts[index + 1])

    def _draw_origin(self, p: QPainter, colors=None) -> None:
        """Draw X/Y axis lines through the world origin."""
        w, h = self.width(), self.height()
        x0, y0 = self._s2w(0, h)
        x1, y1 = self._s2w(w, 0)

        colors = colors or preview_colors()
        pen = QPen(colors['axis'], 1.0)
        p.setPen(pen)

        # X axis
        p.drawLine(self._w2s(x0, 0), self._w2s(x1, 0))
        # Y axis
        p.drawLine(self._w2s(0, y0), self._w2s(0, y1))

    def _draw_sketch(self, p: QPainter, sketch: 'Sketch', colors=None) -> None:
        colors = colors or preview_colors()
        stroke = _stroke_px()
        # Construction first (behind everything)
        for cl in sketch._constructions.values():
            self._draw_entity(p, cl.underlying, construction=True, colors=colors)

        # Lines
        pen = QPen(colors['line'], stroke)
        p.setPen(pen)
        for ln in sketch._lines.values():
            p.drawLine(self._w2s(ln.start.x, ln.start.y),
                       self._w2s(ln.end.x,   ln.end.y))

        # Arcs
        pen = QPen(colors['circle'], stroke)
        p.setPen(pen)
        for arc in sketch._arcs.values():
            self._draw_arc(p, arc)

        # Circles
        pen = QPen(colors['circle'], stroke)
        p.setPen(pen)
        p.setBrush(Qt.BrushStyle.NoBrush)
        for c in sketch._circles.values():
            centre = self._w2s(c.center.x, c.center.y)
            r_px   = c.radius * self._scale
            p.drawEllipse(centre, r_px, r_px)

        # Curves
        pen = QPen(colors['curve'], stroke)
        p.setPen(pen)
        for cv in sketch._curves.values():
            self._draw_curve(p, cv)

        # Points (on top of everything)
        r = max(3.0, min(5.0, self._scale * 0.002))
        for pt in sketch._points.values():
            sp = self._w2s(pt.x, pt.y)
            if pt.name == 'origin':
                pen = QPen(colors['axis'], 1.0)
                p.setPen(pen)
                p.setBrush(QBrush(colors['axis']))
            else:
                pen = QPen(colors['point'], 1.0)
                p.setPen(pen)
                p.setBrush(QBrush(colors['point']))
            p.drawEllipse(sp, r, r)

    def _draw_entity(self, p: QPainter, entity, construction: bool,
                     colors=None) -> None:
        """Draw a single entity with construction styling."""
        from kenforma.sketch import SketchLine, SketchCircle, SketchArc
        colors = colors or preview_colors()
        pen_color = colors['construction']
        pen = QPen(pen_color, _stroke_px(), Qt.PenStyle.DashLine)
        p.setPen(pen)
        p.setBrush(Qt.BrushStyle.NoBrush)

        if isinstance(entity, SketchLine):
            p.drawLine(self._w2s(entity.start.x, entity.start.y),
                       self._w2s(entity.end.x,   entity.end.y))
        elif isinstance(entity, SketchCircle):
            centre = self._w2s(entity.center.x, entity.center.y)
            r_px   = entity.radius * self._scale
            p.drawEllipse(centre, r_px, r_px)
        elif isinstance(entity, SketchArc):
            self._draw_arc(p, entity)

    def _draw_arc(self, p: QPainter, arc) -> None:
        """Draw an arc using QPainter.drawArc (expects 1/16ths of a degree)."""
        centre = self._w2s(arc.center.x, arc.center.y)
        r_px   = arc.radius * self._scale
        rect   = QRectF(centre.x() - r_px, centre.y() - r_px,
                        r_px * 2, r_px * 2)
        # Qt angles: 0 = 3 o'clock, CCW positive, in 1/16ths degree
        start_qt  = int(-math.degrees(arc.start_angle)  * 16)
        span_qt   = int(-math.degrees(arc.sweep_angle)  * 16)
        p.drawArc(rect, start_qt, span_qt)

    def _draw_curve(self, p: QPainter, curve) -> None:
        """Draw a SketchCurve as a polyline."""
        try:
            pts = curve.evaluate()
        except (ValueError, TypeError, AttributeError):
            # Same fallback as in _bbox: skip un-drawable curves.
            return
        if len(pts) < 2:
            return
        path = QPainterPath()
        sp = self._w2s(pts[0, 0], pts[0, 1])
        path.moveTo(sp)
        for i in range(1, len(pts)):
            sp = self._w2s(pts[i, 0], pts[i, 1])
            path.lineTo(sp)
        p.drawPath(path)

    def _draw_dimensions(self, p: QPainter, colors=None) -> None:
        """The sketch's own dimensional constraints, drawn beside it.

        Sketch millimetres come off :mod:`kenforma.ui.sketch_dimension`;
        ``_w2s`` wants metres, so the division is here and nowhere else.
        Drawn whether or not the mode is on — a dimension the author
        cannot see is one they cannot aim at — and highlighted while it
        is held, which is the whole of the drag feedback: nothing moves
        on screen until the file is re-run.

        Hidden for other sketches while one is sitting (#2920 / #3360).
        The sitting sketch's own dims stay, and the keep-after-exit
        toggle restores them after Exit.
        """
        if getattr(self, '_hide_dimensions', False):
            return
        if not self._dimensions:
            return
        colors = colors or preview_colors()
        from kenforma.ui.sketch_dimension import (
            ARROW_ASPECT, ARROW_LENGTH_PX, SELECTED_RGBA, drawn_dimension,
            preview_text_px,
        )

        font = QFont(p.font())
        font.setPixelSize(preview_text_px(self._scale))
        p.setFont(font)
        self._dimension_text_px = font.pixelSize()
        self._sync_dimension_findings()
        grabbed = self._grabbed
        for box in self._dimensions:
            held = grabbed is not None and (
                box is grabbed
                or getattr(box, 'index', None) == getattr(grabbed, 'index', None))
            drawn = grabbed if held else box
            caption, rgba = drawn_dimension(drawn)
            ink = QColor(*rgba)
            if held and not getattr(drawn, 'reference', False):
                ink = QColor(*SELECTED_RGBA)
            pen = QPen(ink)
            pen.setWidthF(2.0 if held else 1.0)
            p.setPen(pen)
            if getattr(drawn, 'kind', '') == 'angle' and drawn.arc_centre:
                self._draw_angle_arc(p, drawn)
            else:
                (a, b) = drawn.dim_line()
                pa = self._w2s(a[0] / _MM, a[1] / _MM)
                pb = self._w2s(b[0] / _MM, b[1] / _MM)
                p.drawLine(pa, pb)
                self._draw_arrowhead(p, pa, pb)
                self._draw_arrowhead(p, pb, pa)
                witness = QPen(ink)
                witness.setWidthF(pen.widthF())
                witness.setStyle(Qt.PenStyle.DotLine)
                p.setPen(witness)
                for end, line in ((drawn.a, pa), (drawn.b, pb)):
                    p.drawLine(self._w2s(end[0] / _MM, end[1] / _MM), line)
            if getattr(drawn, 'reference', False):
                p.setPen(QPen(ink))
            else:
                p.setPen(QPen(QColor(*SELECTED_RGBA) if held else colors['text']))
            text = self._w2s(drawn.text_pos[0] / _MM, drawn.text_pos[1] / _MM)
            p.drawText(text, caption)
            # Arrow length is a screen size, so a zoom cannot stretch it.
            self._dimension_arrow_px = ARROW_LENGTH_PX
            self._dimension_arrow_aspect = ARROW_ASPECT

    def _draw_angle_arc(self, p: QPainter, box) -> None:
        """An angular dimension: an arc at a constant pixel radius feel.

        The arc's model radius still follows the label offset. The text
        size does not, which is what ``preview_text_px`` pins.
        """
        centre = self._w2s(box.arc_centre[0] / _MM, box.arc_centre[1] / _MM)
        start = self._w2s(box.a[0] / _MM, box.a[1] / _MM)
        end = self._w2s(box.b[0] / _MM, box.b[1] / _MM)
        radius = math.hypot(start.x() - centre.x(), start.y() - centre.y())
        if radius < 1.0:
            return
        rect = QRectF(centre.x() - radius, centre.y() - radius,
                      radius * 2.0, radius * 2.0)
        a0 = math.degrees(math.atan2(-(start.y() - centre.y()),
                                     start.x() - centre.x()))
        a1 = math.degrees(math.atan2(-(end.y() - centre.y()),
                                     end.x() - centre.x()))
        span = (a1 - a0 + 180.0) % 360.0 - 180.0
        p.drawArc(rect, int(a0 * 16), int(span * 16))

    def _draw_arrowhead(self, p: QPainter, tip, tail) -> None:
        """A filled arrowhead at ``tip``, pointing away from ``tail``.

        Nine pixels long, three to one. Screen pixels, so zoom does
        not grow the head.
        """
        from kenforma.ui.sketch_dimension import ARROW_ASPECT, ARROW_LENGTH_PX

        dx, dy = tip.x() - tail.x(), tip.y() - tail.y()
        span = math.hypot(dx, dy)
        if span < 1.0:
            return
        ux, uy = dx / span, dy / span
        length = ARROW_LENGTH_PX
        width = length / ARROW_ASPECT
        px, py = -uy, ux
        base_x = tip.x() - ux * length
        base_y = tip.y() - uy * length
        path = QPainterPath()
        path.moveTo(tip)
        path.lineTo(base_x + px * width / 2.0, base_y + py * width / 2.0)
        path.lineTo(base_x - px * width / 2.0, base_y - py * width / 2.0)
        path.closeSubpath()
        p.save()
        p.setBrush(p.pen().color())
        p.drawPath(path)
        p.restore()

    def _dimension_at(self, pos) -> Optional[object]:
        """The dimension a press at widget ``pos`` grabs, or None.

        The pad is converted from pixels rather than fixed in
        millimetres: a dimension is aimed at with a pointer, so what
        matters is how close the pointer looks, not how close it is on a
        part that may be zoomed to any size.
        """
        from kenforma.ui.dimension_drag import dimension_at
        from kenforma.ui.sketch_dimension import draggable_dimension_boxes

        if not self._dimensions or self._scale <= 0:
            return None
        x, y = self._s2w(pos.x(), pos.y())
        pad = _GRAB_PAD_PX / self._scale * _MM
        linear = [
            box for box in draggable_dimension_boxes(self._dimensions)
            if getattr(box, 'kind', 'linear') != 'angle'
        ]
        return dimension_at(linear, x * _MM, y * _MM, pad)

    def _any_dimension_at(self, pos) -> Optional[object]:
        """A dimension under the pointer, including an angle arc."""
        from kenforma.ui.dimension_drag import dimension_at

        if not self._dimensions or self._scale <= 0:
            return None
        x, y = self._s2w(pos.x(), pos.y())
        pad = _GRAB_PAD_PX / self._scale * _MM
        return dimension_at(self._dimensions, x * _MM, y * _MM, pad)

    def _label_hit(self, pos, box) -> bool:
        """True when the press is on the caption, not an arrow."""
        from kenforma.ui.sketch_dimension import (
            dimension_caption, preview_text_px,
        )

        text = self._w2s(box.text_pos[0] / _MM, box.text_pos[1] / _MM)
        px = float(getattr(self, '_dimension_text_px', 0)
                   or preview_text_px(self._scale) or 12.0)
        caption = dimension_caption(box)
        width = max(px * max(len(caption), 1) * 0.6, px * 2.0)
        height = px * 1.4
        return (abs(float(pos.x()) - text.x()) <= width / 2.0
                and abs(float(pos.y()) - text.y()) <= height)

    def _draw_sketch_name(self, p: QPainter, colors=None) -> None:
        name = self._sketch_name or (self._sketch.name if self._sketch else '')
        if not name:
            return
        colors = colors or preview_colors()
        pen = QPen(colors['axis'], 1)
        p.setPen(pen)
        p.drawText(10, self.height() - 10, name)

    def _draw_empty_state(self, p: QPainter, colors=None) -> None:
        colors = colors or preview_colors()
        pen = QPen(colors['axis'], 1)
        p.setPen(pen)
        p.drawText(
            self.rect(),
            Qt.AlignmentFlag.AlignCenter,
            'No sketch\n\nRun a .kenforma file to preview the sketch here.'
        )

    # ── Interaction ───────────────────────────────────────────────────────────

    def wheelEvent(self, event: QWheelEvent) -> None:
        delta  = event.angleDelta().y()
        factor = 1.15 if delta > 0 else 1 / 1.15

        # Zoom around cursor position
        cx = event.position().x()
        cy = event.position().y()
        self._offset_x = cx - (cx - self._offset_x) * factor
        self._offset_y = cy - (cy - self._offset_y) * factor
        self._scale   *= factor
        self.update()

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton \
                and self._dimension_mode:
            from kenforma.ui.sketch_dimension import dimension_has_handles

            box = self._any_dimension_at(event.position())
            if box is None:
                self.status_message.emit(
                    'No dimension there — press on one to change it.')
                return
            label_hit = self._label_hit(event.position(), box)
            if not label_hit and not dimension_has_handles(box):
                self.status_message.emit(
                    'That reference dimension has no drag handles.')
                return
            self._grabbed = box
            self._grab_label = label_hit
            x, y = self._s2w(event.position().x(), event.position().y())
            self._grab_world = (x * _MM, y * _MM)
            self.update()
            return
        if event.button() == Qt.MouseButton.LeftButton:
            self._pan_start = event.position()
        elif event.button() == Qt.MouseButton.RightButton:
            # Right click → reset/fit
            if self._sketch:
                self._fit_to_sketch(self._sketch)
                self.update()

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self._grabbed is not None:
            return              # nothing moves until the file is re-run
        if self._pan_start is not None:
            dx = event.position().x() - self._pan_start.x()
            dy = event.position().y() - self._pan_start.y()
            self._offset_x += dx
            self._offset_y += dy
            self._pan_start = event.position()
            self.update()

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:
        """Open the dimension's source text. Label placement is not this."""
        if event.button() != Qt.MouseButton.LeftButton:
            return
        box = self._any_dimension_at(event.position())
        self._grabbed = None
        self._grab_world = None
        self._grab_label = False
        self._pan_start = None
        self._suppress_release = True
        if box is None:
            return
        self._dimension_click = (
            float(event.position().x()), float(event.position().y()))
        self.dimension_edit_requested.emit(int(box.index))

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if event.button() != Qt.MouseButton.LeftButton:
            return
        if getattr(self, '_suppress_release', False):
            self._suppress_release = False
            self._grabbed = None
            self._grab_world = None
            self._pan_start = None
            return
        box, start = self._grabbed, self._grab_world
        label_drag = bool(getattr(self, '_grab_label', False))
        if box is not None:
            self._grabbed = None
            self._grab_world = None
            self._grab_label = False
            self.update()
            x, y = self._s2w(event.position().x(), event.position().y())
            drop_x, drop_y = x * _MM, y * _MM
            dx, dy = drop_x - start[0], drop_y - start[1]
            if math.hypot(dx, dy) < _MIN_DRAG_MM:
                # A click that wobbled. Rewriting somebody's parameter by
                # a fifth of a millimetre is worse than a drag that did
                # not take, so this one does not take.
                self.status_message.emit(f'{box.label} is unchanged.')
                return
            if label_drag:
                self.dimension_label_moved.emit(box, drop_x, drop_y)
                return
            self.dimension_resized.emit(box.length_mm,
                                        box.resized_to(dx, dy), box.label)
            return
        self._pan_start = None

    def resizeEvent(self, event) -> None:
        if self._sketch:
            self._fit_to_sketch(self._sketch)
        super().resizeEvent(event)
