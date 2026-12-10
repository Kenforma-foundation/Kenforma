"""
kenforma.ui.product_sheet_metal_dialog
======================================
Ctrl+K Sheet Metal Flat Pattern\u2026 form on :class:`ClearDialogBase`.

Five short form rows, fields paired per row: Thickness / Bend radius;
Width / Length; the four flange edges (2 x 2); Flange length / Angle;
K-factor / Bend up-down. When that pairing is wider than the screen the
rows stack to one field each and the frame uses the available width.
The name is the next free ``SheetMetalN``. Width x Length come from the picked planar face in
the real ``window.selection`` (latest pick wins). A flat-pattern view
under the form redraws on every keystroke from the API's own
``unfold()``; plain refusals keep OK off. The note sits in a scroll
area so OK / Cancel stay on screen while the note keeps heightForWidth.
OK builds the 3D solid once and then writes (one undo step); Cancel /
Esc write nothing.
"""

from __future__ import annotations

import math

from PyQt6.QtCore import QEvent, QLineF, QPointF, QRect, QRectF, QSize, Qt
from PyQt6.QtGui import QBrush, QColor, QFont, QFontMetricsF, QPainter, QPen, QPolygonF
from PyQt6.QtWidgets import (
    QBoxLayout, QCheckBox, QComboBox, QFormLayout, QGridLayout, QHBoxLayout,
    QLabel, QLineEdit, QSizePolicy, QStyle, QWidget,
)

from kenforma.ui.picking import Refusal
from kenforma.ui.product_clear_dialog_base import (
    ClearDialogBase, dialog_parent, open_clear_dialog,
)
from kenforma.ui.product_pipe_run import si_per_unit, unit_label
from kenforma.ui.product_sheet_metal import (
    EDGES, TITLE_SHEET_METAL, UNCHANGED, SheetMetalTexts, _to_mm,
    apply_sheet_metal_to_window, current_source, default_texts,
    flat_pattern, flat_summary, next_name, preflight_solid, seed_face,
    sheet_metal_disabled_reason, validate_sheet_metal, window_unit,
)
from kenforma.ui.product_surface_extend_dialog import SurfaceExtendDialog

OBJECT_NAME = 'SheetMetalDialog'
OK_TOOLTIP = 'Add the sheet-metal part to the file (one undo step).'
READY_NOTE = 'Flat pattern {w} x {h} {unit}, {n}.'
BEND_NOTE = 'Each bend: allowance {ba} {unit}, deduction {bd} {unit}.'
SEEDED = 'Size from {face}.'
CORNER = ('Where two flanges meet, the corner is closed. A bend relief '
          'there is not available yet.')
NOT_DRAWN = 'The 3D view does not draw sheet metal yet.'
STANDALONE = 'The sheet-metal part is standalone, not a feature in the tree.'
EDGE_LABELS = {'left': 'L', 'right': 'R', 'front': 'F', 'back': 'B'}
BEND_WIDTH = 2.0
PREVIEW_LINES = 8
EDGE_TEXT = {'left': 'Le&ft', 'right': 'Ri&ght', 'front': 'Fr&ont',
             'back': '&Back'}
DIRECTIONS = (('Bend up', 'up'), ('Bend down', 'down'))
_CORNERS = ({'left', 'front'}, {'front', 'right'}, {'right', 'back'},
            {'back', 'left'})
MIN_WIDTH_13PX = 480
EDIT_SAMPLE = '-000.00'


def _shown(value: float) -> str:
    return f'{float(value):.4f}'.rstrip('0').rstrip('.')


def _bends(n: int) -> str:
    return 'no bends' if n == 0 else ('1 bend' if n == 1 else f'{n} bends')


def ready_note(spec, summary, seeded_face: str = '') -> str:
    unit = unit_label(spec.unit)
    lines = [READY_NOTE.format(w=_shown(summary['width']),
                               h=_shown(summary['height']), unit=unit,
                               n=_bends(len(summary['bends'])))]
    if summary['bends']:
        _edge, ba, bd = summary['bends'][0]
        lines.append(BEND_NOTE.format(ba=_shown(ba), bd=_shown(bd), unit=unit))
    if any(pair <= set(spec.edges) for pair in _CORNERS):
        lines.append(CORNER)
    if seeded_face:
        lines.append(SEEDED.format(face=seeded_face))
    lines.append(STANDALONE)
    lines.append(NOT_DRAWN)
    return '\n'.join(lines)


def _edit_chrome(edit) -> int:
    """Frame + text margins so a QLineEdit can show its contents."""
    tm = edit.textMargins()
    cm = edit.contentsMargins()
    frame = int(edit.style().pixelMetric(
        QStyle.PixelMetric.PM_DefaultFrameWidth, None, edit))
    return (int(tm.left()) + int(tm.right())
            + int(cm.left()) + int(cm.right())
            + 2 * frame
            + max(8, edit.fontMetrics().height() // 3))


def _line_hits_rect(a: QPointF, b: QPointF, rect: QRectF) -> bool:
    """True when segment ``a``–``b`` crosses or lies in ``rect``."""
    if rect.contains(a) or rect.contains(b):
        return True
    line = QLineF(a, b)
    corners = (
        rect.topLeft(), rect.topRight(),
        rect.bottomRight(), rect.bottomLeft(),
    )
    for i in range(4):
        edge = QLineF(corners[i], corners[(i + 1) % 4])
        kind, _pt = line.intersects(edge)
        if kind == QLineF.IntersectionType.BoundedIntersection:
            return True
    return False


class _ShortEdit(QLineEdit):
    """A number field that keeps ``-000.00`` readable in the current font."""

    def _floor(self, text: str = EDIT_SAMPLE) -> int:
        return int(self.fontMetrics().horizontalAdvance(text)) + _edit_chrome(self)

    def sizeHint(self):  # noqa: N802
        base = super().sizeHint()
        fm = self.fontMetrics()
        hinted = fm.horizontalAdvance('0' * 8) + 2 * fm.height() // 3
        return QSize(max(self._floor(), hinted, int(base.width())),
                     base.height())

    def minimumSizeHint(self):  # noqa: N802
        base = super().minimumSizeHint()
        return QSize(max(self._floor(), int(base.width())), base.height())

    def changeEvent(self, event) -> None:  # noqa: N802
        super().changeEvent(event)
        if event is None or event.type() != QEvent.Type.FontChange:
            return
        try:
            self.setMinimumWidth(self._floor())
        except RuntimeError:
            return


class FlatPatternView(QWidget):
    """Outline, tinted flanges, and dashed bend lines of the flat pattern.

    The base rectangle stays in a fixed place (equal margin on all four
    sides) so a left flange and a right flange are not the same picture.
    L/R/F/B sit inward of the base edges. Height is at least eight font
    lines.
    """

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName(OBJECT_NAME + 'Flat')
        self.setAccessibleName('Flat pattern preview')
        self.setSizePolicy(QSizePolicy.Policy.Expanding,
                           QSizePolicy.Policy.Fixed)
        self._contour: tuple = ()
        self._bends: tuple = ()
        self._base: tuple = (0.0, 0.0, 100.0, 50.0)
        self._edges: tuple = ()
        self.setFixedHeight(self.sizeHint().height())

    def set_pattern(self, fp, spec=None) -> None:
        if spec is None or fp is None:
            self._contour, self._bends, self._edges = (), (), ()
            if spec is None:
                self._base = (0.0, 0.0, 100.0, 50.0)
            self.update()
            return
        self._contour = tuple((float(x), float(y))
                              for x, y in fp.outer_contour)
        self._bends = tuple((tuple(bl.start), tuple(bl.end), bl.edge)
                            for bl in fp.bend_lines)
        w = _to_mm(spec.width, spec.unit)
        ln = _to_mm(spec.length, spec.unit)
        self._base = (0.0, 0.0, w, ln)
        self._edges = tuple(spec.edges)
        self.update()

    def contour(self) -> tuple:
        return self._contour

    def bend_segments(self) -> tuple:
        return tuple((a, b) for a, b, _edge in self._bends)

    def sizeHint(self):  # noqa: N802
        line = max(1, self.fontMetrics().height())
        return QSize(PREVIEW_LINES * line, PREVIEW_LINES * line)

    def minimumSizeHint(self):  # noqa: N802
        return self.sizeHint()

    def changeEvent(self, event) -> None:  # noqa: N802
        super().changeEvent(event)
        self.setFixedHeight(self.sizeHint().height())

    def _extents(self) -> dict:
        bx0, by0, bx1, by1 = self._base
        if not self._contour:
            return {edge: 0.0 for edge in EDGES}
        xs = [p[0] for p in self._contour]
        ys = [p[1] for p in self._contour]
        return {
            'left': max(0.0, bx0 - min(xs)),
            'right': max(0.0, max(xs) - bx1),
            'front': max(0.0, by0 - min(ys)),
            'back': max(0.0, max(ys) - by1),
        }

    def _world(self):
        bx0, by0, bx1, by1 = self._base
        ext = self._extents()
        span = max(bx1 - bx0, by1 - by0, 1.0)
        margin = max(ext['left'], ext['right'], ext['front'], ext['back'],
                     0.18 * span)
        return (bx0 - margin, by0 - margin, bx1 + margin, by1 + margin)

    def _mapper(self):
        x0, y0, x1, y1 = self._world()
        pad = max(6.0, 0.7 * self.fontMetrics().height())
        w = max(1.0, self.width() - 2 * pad)
        h = max(1.0, self.height() - 2 * pad)
        s = min(w / max(x1 - x0, 1e-9), h / max(y1 - y0, 1e-9))
        ox = pad + (w - s * (x1 - x0)) / 2
        oy = pad + (h - s * (y1 - y0)) / 2
        return lambda p: QPointF(ox + s * (p[0] - x0),
                                 self.height() - (oy + s * (p[1] - y0)))

    def _flange_world_rect(self, edge: str) -> QRectF | None:
        ext = self._extents().get(edge, 0.0)
        if ext <= 1e-9:
            return None
        bx0, by0, bx1, by1 = self._base
        if edge == 'left':
            return QRectF(bx0 - ext, by0, ext, by1 - by0)
        if edge == 'right':
            return QRectF(bx1, by0, ext, by1 - by0)
        if edge == 'front':
            return QRectF(bx0, by0 - ext, bx1 - bx0, ext)
        return QRectF(bx0, by1, bx1 - bx0, ext)

    def _widget_rect(self, world: QRectF, to) -> QRect:
        a = to((world.left(), world.top()))
        b = to((world.right(), world.bottom()))
        return QRect(a.toPoint(), b.toPoint()).normalized()

    def base_rect(self) -> QRect:
        bx0, by0, bx1, by1 = self._base
        return self._widget_rect(QRectF(bx0, by0, bx1 - bx0, by1 - by0),
                                 self._mapper())

    def flange_rects(self) -> dict:
        """Widget-local rects of tinted flange regions, keyed by edge."""
        to = self._mapper()
        out = {}
        for edge in self._edges:
            world = self._flange_world_rect(edge)
            if world is not None:
                out[edge] = self._widget_rect(world, to)
        return out

    def label_anchors(self) -> dict:
        """Widget-local points for L/R/F/B, inset so the outline misses them."""
        to = self._mapper()
        bx0, by0, bx1, by1 = self._base
        mx, my = 0.5 * (bx0 + bx1), 0.5 * (by0 + by1)
        center = to((mx, my))
        raw = {
            'left': to((bx0, my)),
            'right': to((bx1, my)),
            'front': to((mx, by0)),
            'back': to((mx, by1)),
        }
        fm = self.fontMetrics()
        pad = BEND_WIDTH + 2.0
        points = {}
        for edge, pos in raw.items():
            letter = EDGE_LABELS[edge]
            tw, th = fm.horizontalAdvance(letter), fm.height()
            dx = center.x() - pos.x()
            dy = center.y() - pos.y()
            length = max((dx * dx + dy * dy) ** 0.5, 1.0)
            half = 0.5 * tw if abs(dx) >= abs(dy) else 0.5 * th
            travel = min(half + pad, 0.45 * length)
            points[edge] = QPointF(pos.x() + travel * dx / length,
                                   pos.y() + travel * dy / length)
        return {EDGE_LABELS[edge]: pos for edge, pos in points.items()}

    def stroke_segments(self) -> list[tuple[QPointF, QPointF, float]]:
        """Outline and bend segments in widget coords, with pen widths."""
        to_widget = self._mapper()
        segs: list[tuple[QPointF, QPointF, float]] = []
        if len(self._contour) >= 2:
            pts = [to_widget(p) for p in self._contour]
            closed = pts + [pts[0]]
            for a, b in zip(closed, closed[1:]):
                segs.append((a, b, 1.5))
        for a, b, _edge in self._bends:
            segs.append((to_widget(a), to_widget(b), BEND_WIDTH))
        return segs

    def box_hits_strokes(
            self, box: QRectF,
            strokes: list[tuple[QPointF, QPointF, float]] | None = None,
            ) -> bool:
        """True when ``box`` overlaps an outline or bend stroke."""
        if strokes is None:
            strokes = self.stroke_segments()
        for a, b, width in strokes:
            half = width / 2.0 + 1.0
            grown = box.adjusted(-half, -half, half, half)
            if _line_hits_rect(a, b, grown):
                return True
        return False

    def placed_letters(self) -> dict[str, tuple[QRectF, float]]:
        """L/R/F/B boxes that clear every outline and bend, or omitted."""
        strokes = self.stroke_segments()
        fm = self.fontMetrics()
        shown: dict[str, tuple[QRectF, float]] = {}
        to_widget = self._mapper()
        bx0, by0, bx1, by1 = self._base
        center = to_widget(((bx0 + bx1) / 2.0, (by0 + by1) / 2.0))
        for letter, pos in self.label_anchors().items():
            tw = float(fm.horizontalAdvance(letter))
            th = float(fm.height())
            dx = center.x() - pos.x()
            dy = center.y() - pos.y()
            length = math.hypot(dx, dy)
            ux = dx / length if length > 1e-6 else 0.0
            uy = dy / length if length > 1e-6 else 0.0
            placed = None
            for scale in (1.0, 0.85, 0.7, 0.55):
                gw, gh = tw * scale, th * scale
                for extra in (0.0, 0.15, 0.3, 0.45):
                    shift = extra * length
                    px = pos.x() + ux * shift
                    py = pos.y() + uy * shift
                    box = QRectF(px - gw / 2.0, py - gh / 2.0, gw, gh)
                    if not QRectF(self.rect()).intersects(box):
                        continue
                    if self.box_hits_strokes(box, strokes):
                        continue
                    if any(box.intersects(other)
                           for other, _s in shown.values()):
                        continue
                    placed = (box, scale)
                    break
                if placed is not None:
                    break
            if placed is not None:
                shown[letter] = placed
        return shown

    def letter_rects(self) -> dict:
        """Widget-local glyph boxes for L/R/F/B as ``paintEvent`` draws them."""
        return {letter: box
                for letter, (box, _scale) in self.placed_letters().items()}

    def paintEvent(self, _event) -> None:  # noqa: N802
        if len(self._contour) < 3:
            return
        to = self._mapper()
        painter = QPainter(self)
        try:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            ink = self.palette().windowText().color()
            tint = QColor(self.palette().highlight().color())
            tint.setAlpha(80)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QBrush(tint))
            for edge in self._edges:
                world = self._flange_world_rect(edge)
                if world is None:
                    continue
                poly = QPolygonF([
                    to((world.left(), world.top())),
                    to((world.right(), world.top())),
                    to((world.right(), world.bottom())),
                    to((world.left(), world.bottom())),
                ])
                painter.drawPolygon(poly)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(ink, 1.5))
            pts = [to(p) for p in self._contour]
            for a, b in zip(pts, pts[1:] + pts[:1]):
                painter.drawLine(a, b)
            dash = QPen(ink, BEND_WIDTH)
            dash.setStyle(Qt.PenStyle.DashLine)
            painter.setPen(dash)
            for a, b, _edge in self._bends:
                painter.drawLine(to(a), to(b))
            painter.setPen(ink)
            for letter, (box, scale) in self.placed_letters().items():
                painter.save()
                if scale != 1.0:
                    font = QFont(painter.font())
                    px = font.pixelSize()
                    if px > 0:
                        font.setPixelSize(max(1, round(px * scale)))
                    else:
                        font.setPointSizeF(max(1.0, font.pointSizeF() * scale))
                    painter.setFont(font)
                painter.drawText(box, Qt.AlignmentFlag.AlignCenter, letter)
                painter.restore()
        finally:
            painter.end()


class SheetMetalDialog(ClearDialogBase):
    """One ``SheetMetalPart`` block. Create only."""

    _keep_bottom_edge = SurfaceExtendDialog._keep_bottom_edge
    _clamp_frame_to_available = SurfaceExtendDialog._clamp_frame_to_available
    _cap_note_scroll_to_screen = SurfaceExtendDialog._cap_note_scroll_to_screen

    def __init__(self, parent=None, *, window):
        super().__init__(parent)
        self._window = window
        self._unit = window_unit(window)
        self._source = current_source(window) or ''
        self._solid: dict = {}
        self.setObjectName(OBJECT_NAME)
        self.setWindowTitle(TITLE_SHEET_METAL.rstrip('\u2026'))
        root, form = self._root_layout(), QFormLayout()
        self._form = form
        self._pair_rows = []
        self._row_captions: list[QLabel] = []
        form.setFieldGrowthPolicy(
            QFormLayout.FieldGrowthPolicy.ExpandingFieldsGrow)
        unit = unit_label(self._unit)
        seed = default_texts(self._unit, next_name(self._source))
        self._seed_face, size = seed_face(window)
        self._seeded = None
        if size is not None:
            per = si_per_unit(self._unit or 'mm')
            seed = SheetMetalTexts(
                seed.thickness, seed.radius, seed.k_factor,
                f'{size[0] / per:.6g}', f'{size[1] / per:.6g}',
                seed.flange_length, seed.angle, seed.direction, seed.edges,
                seed.name)
            self._seeded = (seed.width, seed.length)

        def field(text, accessible):
            edit = _ShortEdit(text)
            edit.setAccessibleName(accessible)
            edit.setSizePolicy(QSizePolicy.Policy.Expanding,
                               QSizePolicy.Policy.Fixed)
            edit.setMinimumWidth(edit._floor())
            edit.textChanged.connect(self._refresh_validity)
            return edit

        def pair_row(label_text, items):
            row = QHBoxLayout()
            first = None
            extras = []
            for i, (text, widget) in enumerate(items):
                if i and text:
                    lab = QLabel(text)
                    lab.setBuddy(widget)
                    lab.setWordWrap(False)
                    extras.append(lab)
                    row.addWidget(lab)
                row.addWidget(widget, 1)
                first = first or widget
            head = QLabel(items[0][0] if not label_text else label_text)
            head.setBuddy(first)
            head.setWordWrap(False)
            form.addRow(head, row)
            self._pair_rows.append(row)
            self._row_captions.extend([head] + extras)
            return head

        self._thickness = field(seed.thickness, f'Thickness ({unit})')
        self._radius = field(seed.radius, f'Bend radius ({unit})')
        pair_row(f'&Thickness ({unit})', [('', self._thickness),
                                          (f'Bend &radius ({unit})',
                                           self._radius)])
        self._width = field(seed.width, f'Width ({unit})')
        self._length = field(seed.length, f'Length ({unit})')
        pair_row(f'&Width ({unit})', [('', self._width),
                                      (f'&Length ({unit})', self._length)])

        self._edges: dict = {}
        edges_grid = QGridLayout()
        edges_grid.setContentsMargins(0, 0, 0, 0)
        self._edges_grid = edges_grid
        for i, edge in enumerate(EDGES):
            box = QCheckBox(EDGE_TEXT[edge])
            box.setObjectName(OBJECT_NAME + edge.title())
            box.setAccessibleName(f'Flange on the {edge} edge')
            box.toggled.connect(self._refresh_validity)
            edges_grid.addWidget(box, i // 2, i % 2)
            self._edges[edge] = box
        self._edges_label = QLabel('Flanges on')
        self._edges_label.setWordWrap(False)
        self._row_captions.append(self._edges_label)
        form.addRow(self._edges_label, edges_grid)

        self._flange = field(seed.flange_length, f'Flange length ({unit})')
        self._angle = field(seed.angle, 'Angle (degrees)')
        pair_row(f'Fla&nge ({unit})', [('', self._flange),
                                       ('&Angle', self._angle)])
        self._k = field(seed.k_factor, 'K-factor')
        self._direction = QComboBox()
        self._direction.setAccessibleName('Bend direction')
        for text, data in DIRECTIONS:
            self._direction.addItem(text, data)
        self._direction.currentIndexChanged.connect(self._refresh_validity)
        pair_row('&K-factor', [('', self._k), ('', self._direction)])
        self._name = seed.name
        # The flat view spans the form (not a root item) so the root keeps
        # the template's form / note / buttons stack for the note fit.
        self._flat = FlatPatternView()
        form.addRow(self._flat)
        root.addLayout(form)
        self._install_note(
            root, name=OBJECT_NAME + 'Note',
            accessible=TITLE_SHEET_METAL.rstrip('\u2026') + ' status',
            scroll=True, selectable=True)
        self._note.setTextFormat(Qt.TextFormat.PlainText)
        self._install_buttons(root, ok_tooltip=OK_TOOLTIP)
        self._remember_empty_min_height()
        self._apply_chrome()
        self._refresh_validity()
        self.resize(MIN_WIDTH_13PX,
                    max(1, int(self.minimumSizeHint().height())))
        self._reflow_pairs()
        self._unbreak_row_labels()

    # -- state ---------------------------------------------------------------

    def texts(self) -> SheetMetalTexts:
        return SheetMetalTexts(
            self._thickness.text(), self._radius.text(), self._k.text(),
            self._width.text(), self._length.text(), self._flange.text(),
            self._angle.text(), str(self._direction.currentData() or 'up'),
            tuple(e for e in EDGES if self._edges[e].isChecked()),
            self._name)

    def _parsed(self):
        """``(spec, note, ok, fp)``."""
        spec, error = validate_sheet_metal(self.texts(), self._unit,
                                           self._source)
        if spec is None:
            return None, error, False, None
        fp, refusal = flat_pattern(spec)
        if refusal:
            return None, refusal, False, None
        refusal = self._solid.get(spec, '')
        if refusal:
            return None, refusal, False, fp
        seeded = self._seed_face if self._seeded == (
            self._width.text(), self._length.text()) else ''
        return spec, ready_note(spec, flat_summary(spec, fp), seeded), True, fp

    def _refresh_validity(self, *_args) -> None:
        frame = self.frameGeometry()
        self._anchored_bottom = (
            frame.y() + frame.height() if self.isVisible() else None)
        try:
            _spec, note, ok, fp = self._parsed()
            if getattr(self, '_flat', None) is not None:
                self._flat.set_pattern(fp, _spec)
            self.set_status(note or '', informational=bool(ok))
            if getattr(self, '_ok', None) is not None:
                self._ok.setEnabled(bool(ok))
            self._keep_bottom_edge()
            self._keep_frame_on_screen()
        finally:
            self._anchored_bottom = None

    # -- fit -----------------------------------------------------------------

    def _fit_note(self) -> None:
        super()._fit_note()
        if getattr(self, '_keeping_extend_frame', False):
            return
        if not self._font_is_above_13px():
            return
        self._keeping_extend_frame = True
        try:
            if self.isVisible():
                self._cap_note_scroll_to_screen()
                self._keep_frame_on_screen()
                self._cap_note_scroll_to_screen()
        finally:
            self._keeping_extend_frame = False

    def _keep_frame_on_screen(self) -> None:
        if self._font_is_above_13px():
            self._reflow_pairs()
            self._unbreak_row_labels()
        super()._keep_frame_on_screen()
        if not getattr(self, '_keeping_frame', False):
            self._clamp_frame_to_available()
        self._cap_scroll_above_buttons()
        self._sync_body_hscroll()

    def _floor_number_fields(self) -> None:
        for edit in self.findChildren(_ShortEdit):
            try:
                edit.setMinimumWidth(edit._floor())
            except RuntimeError:
                continue

    def _layout_side_width(self, layout) -> int:
        """Width of ``layout`` as if its children sat on one row."""
        if layout is None:
            return 0
        if not isinstance(layout, QBoxLayout):
            return max(int(layout.minimumSize().width()),
                       int(layout.sizeHint().width()))
        spacing = int(layout.spacing())
        if spacing < 0:
            spacing = 6
        parts = []
        for i in range(layout.count()):
            item = layout.itemAt(i)
            if item is None:
                continue
            widget = item.widget()
            child = item.layout()
            if widget is not None:
                parts.append(max(int(widget.minimumWidth()),
                                 int(widget.minimumSizeHint().width()),
                                 int(widget.sizeHint().width())))
            elif child is not None:
                parts.append(self._layout_side_width(child))
        if not parts:
            return 0
        return sum(parts) + spacing * (len(parts) - 1)

    def _needed_unwrapped_width(self, form) -> int:
        base = super()._needed_unwrapped_width(form)
        spacing = form.horizontalSpacing()
        if spacing < 0:
            spacing = int(form.style().pixelMetric(
                QStyle.PixelMetric.PM_LayoutHorizontalSpacing, None, self))
        extra = 0
        for row in range(form.rowCount()):
            label_item = form.itemAt(row, QFormLayout.ItemRole.LabelRole)
            field_item = form.itemAt(row, QFormLayout.ItemRole.FieldRole)
            label_w = 0
            if label_item is not None and label_item.widget() is not None:
                label_w = int(label_item.widget().sizeHint().width())
            field_w = 0
            if field_item is not None:
                layout = field_item.layout()
                widget = field_item.widget()
                if layout is not None:
                    field_w = self._layout_side_width(layout)
                elif widget is not None:
                    field_w = max(int(widget.minimumWidth()),
                                  int(widget.minimumSizeHint().width()),
                                  int(widget.sizeHint().width()))
            extra = max(extra, label_w + spacing + field_w)
        margins = form.contentsMargins()
        extra += int(margins.left()) + int(margins.right())
        return max(base, extra)

    def _reflow_pairs(self) -> None:
        """One field per row when side-by-side pairs overflow the screen."""
        if getattr(self, '_reflowing_pairs', False):
            return
        rows = getattr(self, '_pair_rows', None)
        form = getattr(self, '_form', None)
        if not rows or form is None:
            return
        self._reflowing_pairs = True
        held = bool(getattr(self, '_relayouting', False))
        self._relayouting = True
        try:
            max_w, _max_h = self._available_client_size()
            need = self._needed_unwrapped_width(form) + self._dialog_pad()
            stack = self._font_is_above_13px() and need > max_w
            direction = (QBoxLayout.Direction.TopToBottom if stack
                         else QBoxLayout.Direction.LeftToRight)
            wrap = (QFormLayout.RowWrapPolicy.WrapAllRows if stack
                    else QFormLayout.RowWrapPolicy.DontWrapRows)
            changed = False
            for row in rows:
                if row.direction() != direction:
                    row.setDirection(direction)
                    changed = True
            if form.rowWrapPolicy() != wrap:
                form.setRowWrapPolicy(wrap)
                changed = True
            if stack and self.isVisible() and int(self.width()) < max_w:
                self.setMaximumWidth(max_w)
                self.resize(max_w, max(int(self.height()), 1))
                changed = True
            self._restore_edge_texts()
            self._unbreak_row_labels()
            if changed:
                form.invalidate()
                root = self.layout()
                if root is not None:
                    root.invalidate()
                    root.activate()
        finally:
            self._relayouting = held
            self._reflowing_pairs = False

    def _unbreak_row_labels(self) -> None:
        """One-line captions: wrap off, min width from the float advance.

        ``_fit_wrapped_rows`` turns wrap on and sizes the label to the
        integer advance. heightForWidth then reports one line while
        paint wraps and the row height crops it (K-factor → 'K-').
        """
        for lab in getattr(self, '_row_captions', ()):
            try:
                shown = lab.text().replace('&', '')
                if not shown:
                    continue
                lab.setWordWrap(False)
                advance = QFontMetricsF(lab.font()).horizontalAdvance(shown)
                lab.setMinimumWidth(math.ceil(advance) + 2)
                lab.setMinimumHeight(0)
                lab.updateGeometry()
            except RuntimeError:
                continue

    def _fit_wrapped_rows(self) -> None:
        super()._fit_wrapped_rows()
        self._unbreak_row_labels()

    def _restore_edge_texts(self) -> None:
        """Keep L/R/F/B mnemonics; the base wrap path would use the long name."""
        for edge, box in getattr(self, '_edges', {}).items():
            try:
                box.setText(EDGE_TEXT[edge])
                box.setMinimumHeight(0)
            except RuntimeError:
                continue

    def _apply_wrapped_width(self) -> None:
        stacked = any(
            row.direction() == QBoxLayout.Direction.TopToBottom
            for row in getattr(self, '_pair_rows', ()))
        if stacked:
            max_w = self._max_available_width()
            self.setMinimumWidth(0)
            self.setMaximumWidth(max_w)
            if int(self.width()) != max_w:
                self.resize(max_w, max(int(self.height()), 1))
            return
        super()._apply_wrapped_width()

    def _sync_body_hscroll(self) -> None:
        """Never leave AlwaysOff when the body is wider than the viewport."""
        scroll = getattr(self, '_body_scroll', None)
        body = getattr(self, '_body', None)
        if scroll is None or body is None:
            return
        vp = scroll.viewport()
        need = max(int(body.minimumSizeHint().width()), int(body.width()))
        room = int(vp.width()) if vp is not None else int(scroll.width())
        as_needed = need > room + 1
        policy = (Qt.ScrollBarPolicy.ScrollBarAsNeeded if as_needed
                  else Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setHorizontalScrollBarPolicy(policy)

    def _relayout_for_font(self, *, from_resize: bool = False) -> None:
        self._floor_number_fields()
        flat = getattr(self, '_flat', None)
        if flat is not None:
            flat.setFixedHeight(flat.sizeHint().height())
        if not self._font_is_above_13px():
            self._reflow_pairs()
        super()._relayout_for_font(from_resize=from_resize)
        self._floor_number_fields()
        if flat is not None:
            flat.setFixedHeight(flat.sizeHint().height())
        if not self._font_is_above_13px():
            self._reflow_pairs()
            self._unbreak_row_labels()
            return
        self._relayouting = True
        try:
            self._reflow_pairs()
            self._unbreak_row_labels()
            self._sync_body_hscroll()
        finally:
            self._relayouting = False
        if self.isVisible() and not from_resize:
            self._fit_note()

    def _fill_scrolled_frame_body(self, max_w: int, max_h: int) -> None:
        super()._fill_scrolled_frame_body(max_w, max_h)
        self._cap_scroll_above_buttons()
        self._sync_body_hscroll()

    def _cap_note_scroll_to_screen(self) -> None:
        """Keep at least two note lines, or grow so the frame body-scrolls."""
        if getattr(self, '_capping_note_scroll', False):
            return
        if getattr(self, '_body_scroll', None) is not None:
            return
        scroll = getattr(self, '_note_scroll', None)
        note = getattr(self, '_note', None)
        if scroll is None or note is None or not self.isVisible():
            return
        self._capping_note_scroll = True
        try:
            line = max(1, int(note.fontMetrics().height()))
            floor = 2 * line
            note.setMaximumHeight(16777215)
            needed = 0
            if note.text():
                needed = int(self.note_needed_height() or 0)
                if needed:
                    note.setMinimumHeight(max(int(note.minimumHeight()),
                                              needed))
            _max_w, max_h = self._available_client_size()
            buttons = self._button_box()
            root = self.layout()
            pad_h = 0
            if root is not None:
                margins = root.contentsMargins()
                pad_h = (int(margins.top()) + int(margins.bottom())
                         + int(root.spacing()))
            btn_h = 0
            if buttons is not None:
                btn_h = int(buttons.sizeHint().height())
                pad_h += int(root.spacing()) if root is not None else 8
            form_h = 0
            if root is not None:
                for i in range(root.count()):
                    item = root.itemAt(i)
                    widget = item.widget() if item is not None else None
                    layout = item.layout() if item is not None else None
                    if widget is scroll or widget is buttons:
                        continue
                    if widget is not None:
                        form_h += int(widget.sizeHint().height())
                    elif layout is not None:
                        form_h += int(layout.sizeHint().height())
            computed = int(max_h) - form_h - btn_h - pad_h
            if needed > computed:
                if computed >= floor:
                    scroll.setMinimumHeight(computed)
                    scroll.setMaximumHeight(computed)
                else:
                    # Too little leftover: keep a 2-line floor so the
                    # frame body-scrolls instead of collapsing the note.
                    scroll.setMinimumHeight(floor)
                    scroll.setMaximumHeight(16777215)
            elif needed:
                scroll.setMinimumHeight(max(needed, floor) if computed < floor
                                        else needed)
                scroll.setMaximumHeight(16777215)
            else:
                scroll.setMinimumHeight(0)
                scroll.setMaximumHeight(0)
        finally:
            self._capping_note_scroll = False

    def _cap_scroll_above_buttons(self) -> None:
        """Keep the body scroller from drawing over OK / Cancel."""
        if getattr(self, '_capping_above_buttons', False):
            return
        scroll = getattr(self, '_body_scroll', None)
        buttons = self._button_box()
        root = self.layout()
        if scroll is None or buttons is None or root is None or not self.isVisible():
            return
        self._capping_above_buttons = True
        try:
            btn_y = int(buttons.mapTo(self, buttons.rect().topLeft()).y())
            top = int(scroll.mapTo(self, scroll.rect().topLeft()).y())
            cap = max(1, btn_y - top - int(root.spacing()))
            scroll.setMaximumHeight(cap)
            if int(scroll.minimumHeight()) > cap:
                scroll.setMinimumHeight(cap)
            if int(scroll.height()) > cap:
                scroll.resize(int(scroll.width()), cap)
        finally:
            self._capping_above_buttons = False

    # -- commit --------------------------------------------------------------

    def flush_check(self) -> None:
        """Build the 3D solid once for the current spec (OK runs this)."""
        spec, _note, ok, _fp = self._parsed()
        if ok and spec not in self._solid:
            self._solid[spec] = preflight_solid(spec)
            self._refresh_validity()

    def _selection(self):
        self.flush_check()
        spec, _note, ok, _fp = self._parsed()
        return spec if ok else None

    def _apply(self, selection):
        if selection is None:
            _spec, note, _ok, _fp = self._parsed()
            return Refusal(note or UNCHANGED)
        return apply_sheet_metal_to_window(self._window, selection,
                                           check=False)


def open_sheet_metal_dialog(window):
    """Disabled reason on the status bar, else the modal form."""
    reason = sheet_metal_disabled_reason(window)
    if reason:
        return open_clear_dialog(window, None, disabled_reason=reason)
    dialog = SheetMetalDialog(dialog_parent(window), window=window)
    return open_clear_dialog(window, dialog, disabled_reason='')


__all__ = ('FlatPatternView', 'SheetMetalDialog', 'open_sheet_metal_dialog',
           'ready_note')
