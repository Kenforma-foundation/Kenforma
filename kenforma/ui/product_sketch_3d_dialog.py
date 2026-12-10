"""
kenforma.ui.product_sketch_3d_dialog
====================================
Ctrl+K 3D Sketch… form on :class:`ClearDialogBase`.

Four form rows however many points there are: the picked reference
points (read-only, from the real ``window.selection``), Name and Type
paired on one row, the point grid (its label above it, full width) (X / Y / Z in the document unit and,
on a line chain, a Lock per line) inside a height-capped QScrollArea,
and Add / Remove sharing one row. On a short screen the button box is
always fully visible, then the grid keeps three complete point rows
when that height still fits (otherwise as many complete rows as fit,
with the grid scrolling), then the status-note scroller shrinks first.
Stale minimum heights are cleared before every re-measure.
``minimumSizeHint`` stays on a 533 px screen at any point count; it
never shows a horizontal bar. Add scrolls to the new row after the
layout settles. Remove drops the last-focused row (Add / Remove
themselves take no focus). Plain
checks and the kernel check (build, solve and path on a copy of the
last-run part; milliseconds, no OpenCASCADE) both run on every
keystroke, and OK stays off with a plain reason until they pass. The
note sits in a scroll area so OK / Cancel stay on screen while the note
keeps heightForWidth. OK is the only write (one undo step); Cancel /
Esc write nothing.
"""

from __future__ import annotations

from PyQt6.QtCore import QEvent, QRect, QSize, Qt, QTimer
from PyQt6.QtGui import QFontMetrics
from PyQt6.QtWidgets import (
    QComboBox, QFormLayout, QGridLayout, QHBoxLayout, QLabel,
    QLineEdit, QPushButton, QScrollArea, QSizePolicy, QWidget,
)

from kenforma.ui.picking import Refusal
from kenforma.ui.product_clear_dialog_base import (
    ClearDialogBase, dialog_parent, open_clear_dialog,
)
from kenforma.ui.product_pipe_run import unit_label
from kenforma.ui.product_surface_extend_dialog import SurfaceExtendDialog
from kenforma.ui.product_sketch_3d import (
    AXES, IGNORED, KINDS, LINES, LOCKS, NEED_NAME, SPLINE, TITLE_SKETCH_3D,
    apply_sketch_3d_to_window, current_source, next_name,
    picked_reference_points, preflight_sketch_3d, seed_rows,
    sketch_3d_disabled_reason, taken_names, validate_sketch_3d, window_unit,
)

OBJECT_NAME = 'Sketch3DDialog'
OK_TOOLTIP = 'Add the 3D sketch to the part (one undo step).'
READY_LINES = ('Adds 3D sketch {name}: {n} points joined by {lines} '
               'line{s}, {locked} locked along an axis.')
READY_SPLINE = 'Adds 3D sketch {name}: one spline through {n} points.'
NOT_DRAWN = ('The 3D view does not draw 3D sketches yet, and the Sweep form '
             'does not offer them as a path yet. The sketch is in the '
             'feature tree and in the file.')
COPIED = ('Picked reference points are copied as coordinates: moving them '
          'later does not move this sketch.')
NONE_PICKED = 'None picked'
NO_LOCK = '\u2014'
MIN_WIDTH_13PX = 420
NUMBER_SAMPLE = '-000.00'
GRID_VISIBLE_ROWS = 3


class _NumberField(QLineEdit):
    """A coordinate cell sized for about seven characters in the live font,
    so three cells and a Lock fit the 533 px screen at 26 px / DPI 144
    without a sideways scroll."""

    def sizeHint(self) -> QSize:
        hint = super().sizeHint()
        need = self.fontMetrics().horizontalAdvance(NUMBER_SAMPLE) + 12
        return QSize(min(int(hint.width()), int(need)), int(hint.height()))

    def minimumSizeHint(self) -> QSize:
        # Preferred width is ~7 characters; allow a few pixels of shrink so
        # a vertical scrollbar on a 533 px / 26 px screen does not force a
        # horizontal bar.
        hint = self.sizeHint()
        return QSize(max(16, int(hint.width()) - 12), int(hint.height()))


class _PointGridScroll(QScrollArea):
    """Point table: vertical scroll only; height never asks past leftover screen."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._cap = 0
        self._floor = 0
        self._hint_h = 0

    def sizeHint(self) -> QSize:
        # Height is the allocated cap/floor/hint — never the widgetResizable
        # host, which stretches to leftover screen and feeds back into itself.
        inner = self.widget()
        w = int(inner.sizeHint().width()) if inner is not None else 80
        cap = int(self._cap or 0)
        floor = int(self._floor or 0)
        hint = int(getattr(self, '_hint_h', 0) or 0)
        h = cap or floor or hint or 40
        return QSize(max(w, 1), max(h, 1))

    def minimumSizeHint(self) -> QSize:
        floor = int(self._floor or 0)
        cap = int(self._cap or 0)
        hint = int(getattr(self, '_hint_h', 0) or 0)
        h = floor or cap or hint or 1
        if cap:
            h = min(max(h, 1), cap)
        inner = self.widget()
        w = int(inner.minimumSizeHint().width()) if inner is not None else 40
        return QSize(max(w, 1), max(h, 1))

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        inner = self.widget()
        if inner is None:
            return
        view_w = int(self.viewport().width())
        if view_w > 1:
            inner.setMinimumWidth(0)
            inner.setMaximumWidth(view_w)


def ready_note(spec, picked: bool = False) -> str:
    n = len(spec.points)
    if spec.kind == SPLINE:
        head = READY_SPLINE.format(name=spec.name, n=n)
    else:
        head = READY_LINES.format(
            name=spec.name, n=n, lines=n - 1, s='' if n == 2 else 's',
            locked=sum(1 for axis in spec.locks if axis))
    return '\n'.join([head, NOT_DRAWN] + ([COPIED] if picked else []))


class Sketch3DDialog(ClearDialogBase):
    """One ``part.sketch_3d(...)`` block. Create only."""

    _keep_bottom_edge = SurfaceExtendDialog._keep_bottom_edge
    _clamp_frame_to_available = SurfaceExtendDialog._clamp_frame_to_available
    _cap_note_scroll_to_screen = SurfaceExtendDialog._cap_note_scroll_to_screen

    def __init__(self, parent=None, *, window):
        super().__init__(parent)
        self._window = window
        self._part = getattr(window, '_last_part', None)
        self._unit = window_unit(window)
        source = current_source(window)
        self._taken = taken_names(self._part, source)
        self._kernel: dict = {}
        self._rows: list = []
        self._focus_row = 0
        self.setObjectName(OBJECT_NAME)
        self.setWindowTitle(TITLE_SKETCH_3D.rstrip('\u2026'))
        root, form = self._root_layout(), QFormLayout()
        self._form = form
        form.setFieldGrowthPolicy(
            QFormLayout.FieldGrowthPolicy.ExpandingFieldsGrow)

        picked, _ignored = picked_reference_points(window)
        rows, locks, ignored = seed_rows(window, self._unit)
        self._picked = tuple(name for name, _xyz in picked)
        self._picked_label = QLabel('\n'.join(
            [', '.join(self._picked) or NONE_PICKED]
            + [IGNORED.format(pick=p) for p in ignored]))
        self._picked_label.setObjectName(OBJECT_NAME + 'Picked')
        self._picked_label.setAccessibleName('Picked reference points')
        self._picked_label.setWordWrap(True)
        self._picked_label.setTextFormat(Qt.TextFormat.PlainText)
        self._picked_label.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse)
        form.addRow(QLabel('Picked'), self._picked_label)

        self._name = QLineEdit(next_name(self._part, source))
        self._name.setObjectName(OBJECT_NAME + 'Name')
        self._name.setAccessibleName('Name')
        self._kind = QComboBox()
        self._kind.setObjectName(OBJECT_NAME + 'Type')
        self._kind.setAccessibleName('Type')
        for text, data in KINDS:
            self._kind.addItem(text, data)
        name_label, kind_label = QLabel('&Name'), QLabel('T&ype')
        name_label.setBuddy(self._name)
        kind_label.setBuddy(self._kind)
        pair = QHBoxLayout()
        pair.addWidget(self._name, 1)
        pair.addWidget(kind_label)
        pair.addWidget(self._kind, 1)
        form.addRow(name_label, pair)

        self._grid_host = QWidget()
        self._grid_host.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)
        self._grid = QGridLayout(self._grid_host)
        self._grid.setContentsMargins(0, 0, 0, 0)
        for col in range(4):
            self._grid.setColumnStretch(col, 1)
        label = unit_label(self._unit)
        for col, axis in enumerate(AXES):
            self._grid.addWidget(QLabel(f'{axis} ({label})'), 0, col)
        self._lock_head = QLabel('Lock')
        self._grid.addWidget(self._lock_head, 0, 3)
        self._points_label = QLabel('&Points')
        self._grid_scroll = _PointGridScroll()
        self._grid_scroll.setObjectName(OBJECT_NAME + 'GridScroll')
        self._grid_scroll.setWidgetResizable(True)
        self._grid_scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        self._grid_scroll.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._grid_scroll.setVerticalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self._grid_scroll.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._grid_scroll.setAlignment(Qt.AlignmentFlag.AlignTop)
        self._grid_scroll.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        self._grid_scroll.setWidget(self._grid_host)
        # Label above, grid across the full width: no label column eats
        # into the three coordinate cells at 533 px.
        form.addRow(self._points_label)
        form.addRow(self._grid_scroll)

        self._add = QPushButton('&Add point')
        self._remove = QPushButton('&Remove point')
        self._add.setObjectName(OBJECT_NAME + 'Add')
        self._remove.setObjectName(OBJECT_NAME + 'Remove')
        self._add.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._remove.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        buttons = QHBoxLayout()
        buttons.addWidget(self._add)
        buttons.addWidget(self._remove)
        form.addRow(buttons)
        root.addLayout(form)

        self._install_note(
            root, name=OBJECT_NAME + 'Note',
            accessible=TITLE_SKETCH_3D.rstrip('\u2026') + ' status',
            scroll=True, selectable=True)
        self._note.setTextFormat(Qt.TextFormat.PlainText)
        self._install_buttons(root, ok_tooltip=OK_TOOLTIP)
        self._add.clicked.connect(self.add_point)
        self._remove.clicked.connect(self.remove_point)
        self._name.textChanged.connect(self._refresh_validity)
        self._kind.currentIndexChanged.connect(self._kind_changed)
        for i, row in enumerate(rows):
            self._append_row(row, locks[i - 1] if i else '')
        self._remember_empty_min_height()
        self._apply_chrome()
        self._refresh_validity()
        self.resize(MIN_WIDTH_13PX,
                    max(1, int(self.minimumSizeHint().height())))

    # -- points --------------------------------------------------------------

    def _append_row(self, texts, lock: str = '', at: int | None = None):
        fields = tuple(_NumberField(str(t)) for t in texts)
        for field in fields:
            field.setSizePolicy(
                QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            field.textChanged.connect(self._refresh_validity)
            field.installEventFilter(self)
        combo = QComboBox()
        for text, data in LOCKS:
            combo.addItem(text, data)
        combo.setCurrentIndex(max(0, combo.findData(lock or '')))
        combo.setToolTip('Keep this line parallel to the X, Y or Z axis.')
        combo.setSizePolicy(
            QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        combo.setMinimumWidth(0)
        combo.currentIndexChanged.connect(self._refresh_validity)
        combo.installEventFilter(self)
        at = len(self._rows) if at is None else at
        self._rows.insert(at, (fields, combo))
        self._relay_rows()

    def eventFilter(self, obj, event):  # noqa: N802
        if event is not None and event.type() == QEvent.Type.FocusIn:
            for i, (fields, combo) in enumerate(self._rows):
                if obj is combo or obj in fields:
                    self._focus_row = i
                    break
        return False

    def _relay_rows(self) -> None:
        unit = unit_label(self._unit)
        lines = self.kind() == LINES
        for i, (fields, combo) in enumerate(self._rows, start=1):
            for col, (axis, field) in enumerate(zip(AXES, fields)):
                self._grid.addWidget(field, i, col)
                field.setAccessibleName(f'{axis} ({unit}), point {i}')
            self._grid.addWidget(combo, i, 3)
            combo.setAccessibleName(f'Lock, line {i - 1}')
            combo.setVisible(lines and i > 1)
        self._lock_head.setVisible(lines)
        if self._rows:
            self._points_label.setBuddy(self._rows[0][0][0])
        self._remove.setEnabled(len(self._rows) > 1)
        self._grid.activate()
        # Content height from row hints only — never the stretched host.
        self._grid_host.setMinimumHeight(self._content_from_row_hints())
        self._grid_host.setMaximumHeight(16777215)
        self._grid_host.updateGeometry()
        self._grid_scroll.updateGeometry()

    def kind(self) -> str:
        return self._kind.currentData() or LINES

    def point_texts(self) -> tuple:
        return tuple(tuple(f.text() for f in fields)
                     for fields, _combo in self._rows)

    def lock_values(self) -> tuple:
        return tuple(combo.currentData() or ''
                     for _fields, combo in self._rows[1:])

    def add_point(self) -> None:
        """A new last point: the last step repeated, else 10 along X."""
        rows = self.point_texts()
        try:
            last = [float(t) for t in rows[-1]]
            prev = [float(t) for t in rows[-2]] if len(rows) > 1 else None
            step = ([a - b for a, b in zip(last, prev)] if prev
                    else [10.0, 0.0, 0.0])
            texts = tuple(f'{a + d:g}' for a, d in zip(last, step))
            lock = self.lock_values()[-1] if prev else ''
        except (ValueError, IndexError):
            texts, lock = ('', '', ''), ''
        self._append_row(texts, lock)
        self._focus_row = len(self._rows) - 1
        self._rows[-1][0][0].setFocus()
        self._pending_scroll_row = True
        self._regrow()

    def remove_point(self) -> None:
        """Drop the focused / last-focused point, else the last one."""
        if len(self._rows) <= 1:
            return
        at = next((i for i, (fields, combo) in enumerate(self._rows)
                   if combo.hasFocus() or any(f.hasFocus() for f in fields)),
                  None)
        if at is None:
            at = self._focus_row
        if at < 0 or at >= len(self._rows):
            at = len(self._rows) - 1
        fields, combo = self._rows.pop(at)
        for widget in fields + (combo,):
            self._grid.removeWidget(widget)
            widget.deleteLater()
        if self._focus_row >= len(self._rows):
            self._focus_row = max(0, len(self._rows) - 1)
        elif self._focus_row > at:
            self._focus_row -= 1
        self._relay_rows()
        self._regrow()
        if self._rows:
            stay = min(at, len(self._rows) - 1)
            self._focus_row = stay
            self._rows[stay][0][0].setFocus()

    def _kind_changed(self, *_args) -> None:
        self._relay_rows()
        self._regrow()

    def _regrow(self) -> None:
        """Re-fit after a row change; keep width, grow upward so OK stays put.

        Remove must not re-shrink to MIN_WIDTH or re-enter the body-scroll
        fallback: keep the current width and re-fit the height.
        """
        frame = self.frameGeometry()
        bottom = frame.y() + frame.height() if self.isVisible() else None
        keep_w = max(int(self.width()), MIN_WIDTH_13PX)
        self.setMinimumWidth(keep_w)
        self._reset_height_floors()
        self.setMinimumWidth(keep_w)
        # Do not unscroll: unscroll + keep_frame re-enters the fallback
        # and collapses width to MIN_WIDTH (HIGH B).
        self._cap_grid_scroll_to_screen()
        if self.layout() is not None:
            self.layout().activate()
        _max_w, max_h = self._available_client_size()
        need = int(self.minimumSizeHint().height())
        self.resize(keep_w, min(max(need, 1), int(max_h)))
        self.setMinimumWidth(keep_w)
        self._keep_buttons_clear()
        self._anchored_bottom = bottom
        try:
            self._keep_bottom_edge()
        finally:
            self._anchored_bottom = None
        self._refresh_validity()
        self.setMinimumWidth(keep_w)
        if int(self.width()) < keep_w:
            self.resize(keep_w, int(self.height()))
        # Apply_layout_height during set_status can grow past the
        # screen; pin the client height to leftover availableGeometry.
        if int(self.height()) > int(max_h):
            self.setMaximumHeight(int(max_h))
            if int(self.minimumHeight()) > int(max_h):
                self.setMinimumHeight(int(max_h))
            self.resize(keep_w, int(max_h))
            self._keep_buttons_clear()
            self._clamp_frame_to_available()
        if getattr(self, '_pending_scroll_row', False):
            self._pending_scroll_row = False
            self.layout().activate()
            bar = self._grid_scroll.verticalScrollBar()
            try:
                bar.rangeChanged.disconnect(self._on_grid_range_changed)
            except TypeError:
                pass
            bar.rangeChanged.connect(self._on_grid_range_changed)
            QTimer.singleShot(0, self._ensure_last_row_visible)

    def _on_grid_range_changed(self, *_args) -> None:
        bar = self._grid_scroll.verticalScrollBar()
        try:
            bar.rangeChanged.disconnect(self._on_grid_range_changed)
        except TypeError:
            pass
        self._ensure_last_row_visible()

    def _ensure_last_row_visible(self) -> None:
        """After Add, wait for the viewport to settle then show the new row."""
        try:
            if not self.isVisible() or not self._rows:
                return
        except RuntimeError:
            return
        fields, combo = self._rows[-1]
        last = fields[0]
        self._grid.activate()
        self._grid_scroll.ensureWidgetVisible(last, 8, 8)
        if combo.isVisible():
            self._grid_scroll.ensureWidgetVisible(combo, 8, 8)
        bar = self._grid_scroll.verticalScrollBar()
        vp = self._grid_scroll.viewport()
        bottom_y = int(last.mapTo(vp, last.rect().bottomRight()).y())
        if combo.isVisible():
            bottom_y = max(
                bottom_y,
                int(combo.mapTo(vp, combo.rect().bottomRight()).y()))
        if int(bar.maximum()) > 0 and (
                int(bottom_y) > int(vp.height()) or int(bar.value()) < int(bar.maximum())):
            bar.setValue(int(bar.maximum()))
            self._grid_scroll.ensureWidgetVisible(last, 8, 8)
            if combo.isVisible():
                self._grid_scroll.ensureWidgetVisible(combo, 8, 8)

    # -- state ---------------------------------------------------------------

    def _parsed(self):
        """``(spec, note, ok)``."""
        spec, error = validate_sketch_3d(
            self._name.text(), self.kind(), self.point_texts(),
            self.lock_values(), self._unit, self._taken)
        if spec is None:
            return None, error or NEED_NAME, False
        if spec not in self._kernel:
            self._kernel[spec] = preflight_sketch_3d(self._part, spec)
        refusal = self._kernel[spec]
        if refusal:
            return None, refusal, False
        return spec, ready_note(spec, bool(self._picked)), True

    def _refresh_validity(self, *_args) -> None:
        frame = self.frameGeometry()
        self._anchored_bottom = (
            frame.y() + frame.height() if self.isVisible() else None)
        try:
            _spec, note, ok = self._parsed()
            self.set_status(note or '', informational=bool(ok))
            if getattr(self, '_ok', None) is not None:
                self._ok.setEnabled(bool(ok))
            self._keep_bottom_edge()
            self._keep_frame_on_screen()
        finally:
            self._anchored_bottom = None

    # -- fit -----------------------------------------------------------------

    def _reset_height_floors(self) -> None:
        """Drop stale min/max heights so a 26→13 return can re-measure."""
        self.setMinimumHeight(0)
        self.setMaximumHeight(16777215)
        for widget in (getattr(self, '_grid_scroll', None),
                       getattr(self, '_note_scroll', None),
                       getattr(self, '_body_scroll', None),
                       getattr(self, '_note', None)):
            if widget is None:
                continue
            widget.setMinimumHeight(0)
            widget.setMaximumHeight(16777215)
        host = getattr(self, '_grid_host', None)
        if host is not None:
            host.setMinimumHeight(self._content_from_row_hints())
            host.setMaximumHeight(16777215)
        # Recap from the live font's row hints immediately so sizeHint
        # is never 40 and never the stretched host.
        if not getattr(self, '_capping_grid_scroll', False):
            self._cap_grid_scroll_to_screen()

    def _relayout_for_font(self, *, from_resize: bool = False) -> None:
        self._reset_height_floors()
        super()._relayout_for_font(from_resize=from_resize)

    def _fit_note(self) -> None:
        if getattr(self, '_keeping_extend_frame', False):
            super()._fit_note()
            return
        self._keeping_extend_frame = True
        try:
            # Cap from row hints *before* apply_layout_height so a live
            # 26→13 return does not shrink to sizeHint 40 then miss home.
            self._cap_grid_scroll_to_screen()
            super()._fit_note()
            self._cap_grid_scroll_to_screen()
            if self.isVisible():
                self._cap_note_scroll_to_screen()
                self._keep_frame_on_screen()
                self._cap_note_scroll_to_screen()
                self._keep_buttons_clear()
        finally:
            self._keeping_extend_frame = False

    def _keep_frame_on_screen(self) -> None:
        super()._keep_frame_on_screen()
        if not getattr(self, '_keeping_frame', False):
            self._clamp_frame_to_available()
        self._keep_buttons_clear()

    def _fill_scrolled_frame_body(self, max_w: int, max_h: int) -> None:
        keep_w = max(int(self.width()), MIN_WIDTH_13PX)
        super()._fill_scrolled_frame_body(max_w, max_h)
        cap_w = min(keep_w, int(max_w))
        self.setMinimumWidth(cap_w)
        if int(self.width()) < cap_w:
            self.resize(cap_w, int(self.height()))
        self._keep_buttons_clear()

    def _keep_buttons_clear(self) -> None:
        """The OK/Cancel box is never covered by the body, grid, or note."""
        box = self._button_box()
        if box is None or getattr(self, '_clearing_overlap', False):
            return
        self._clearing_overlap = True
        try:
            root = self.layout()
            _max_w, max_h = self._available_client_size()
            btn_h = max(int(box.sizeHint().height()), int(box.height()), 1)
            pad_h = 8
            if root is not None:
                margins = root.contentsMargins()
                pad_h = (int(margins.top()) + int(margins.bottom())
                         + int(root.spacing()))
            leftover = max(1, int(max_h) - btn_h - pad_h)
            body = getattr(self, '_body_scroll', None)
            if body is not None:
                box_y = int(box.mapTo(self, box.rect().topLeft()).y())
                body_y = int(body.mapTo(self, body.rect().topLeft()).y())
                if box_y > body_y:
                    leftover = min(leftover, max(1, box_y - body_y - 4))
                if int(body.minimumHeight()) > leftover:
                    body.setMinimumHeight(leftover)
                body.setMaximumHeight(leftover)
                if root is not None:
                    root.activate()
                return
            for _ in range(6):
                box_r = QRect(box.mapTo(self, box.rect().topLeft()), box.size())
                extra = 0
                note_scroll = getattr(self, '_note_scroll', None)
                victims = []
                if note_scroll is not None and int(note_scroll.height()) > 1:
                    victims.append(note_scroll)
                grid = getattr(self, '_grid_scroll', None)
                if grid is not None:
                    victims.append(grid)
                for widget in victims:
                    r = QRect(widget.mapTo(self, widget.rect().topLeft()),
                              widget.size())
                    inter = box_r.intersected(r)
                    if inter.isEmpty():
                        continue
                    extra = max(extra, int(inter.height()) + 4)
                    floor = (self._note_line_height() if widget is note_scroll
                             else self._grid_height_for_rows(1))
                    new_h = max(floor, int(widget.height()) - extra)
                    widget.setMaximumHeight(new_h)
                    if int(widget.minimumHeight()) > new_h:
                        widget.setMinimumHeight(new_h)
                    if widget is grid:
                        widget._cap = new_h
                        widget._floor = min(int(getattr(widget, '_floor', 0) or 0),
                                            new_h)
                if extra <= 0:
                    break
                if root is not None:
                    root.activate()
        finally:
            self._clearing_overlap = False

    def minimumSizeHint(self) -> QSize:
        self._cap_grid_scroll_to_screen()
        base = super().minimumSizeHint()
        _max_w, max_h = self._available_client_size()
        return QSize(int(base.width()), min(int(base.height()), int(max_h)))

    def _table_row_height(self) -> int:
        """One table row from sizeHint only — never host or viewport geometry."""
        if self._rows:
            fields, combo = self._rows[0]
            h = max(int(fields[0].sizeHint().height()),
                    int(combo.sizeHint().height()), 1)
            return h
        return max(int(QFontMetrics(self.font()).height()) + 8, 1)

    def _header_hint(self) -> int:
        h = 1
        grid = getattr(self, '_grid', None)
        if grid is not None:
            for col in range(grid.columnCount()):
                item = grid.itemAtPosition(0, col)
                widget = item.widget() if item is not None else None
                if widget is not None:
                    h = max(h, int(widget.sizeHint().height()))
        if h <= 1:
            head = getattr(self, '_lock_head', None)
            if head is not None:
                h = max(int(head.sizeHint().height()), 1)
            else:
                h = self._table_row_height()
        return h

    def _grid_vspacing(self) -> int:
        """Grid vertical spacing from the layout, not from host geometry."""
        grid = getattr(self, '_grid', None)
        if grid is None:
            return 0
        sp = int(grid.verticalSpacing())
        if sp < 0:
            sp = int(self.style().layoutSpacing(
                QSizePolicy.ControlType.LineEdit,
                QSizePolicy.ControlType.LineEdit,
                Qt.Orientation.Vertical))
        return max(sp, 0)

    def _grid_height_for_rows(self, n: int) -> int:
        """n × row hint + header + n × spacing + 2×frame.

        Never host or viewport geometry. Spacing is a layout property so
        three complete rows actually fit; the stretched host is not read.
        """
        n = max(1, min(int(n), max(1, len(self._rows) or 1)))
        frame = 2 * int(self._grid_scroll.frameWidth())
        return (self._header_hint()
                + n * self._table_row_height()
                + n * self._grid_vspacing()
                + frame)

    def _content_from_row_hints(self) -> int:
        """Inner host height from row hints + spacing; no frame, no viewport."""
        n = max(1, len(self._rows) or 1)
        return (self._header_hint()
                + n * self._table_row_height()
                + n * self._grid_vspacing())

    def _complete_rows_that_fit(self, budget: int) -> int:
        """Largest n ≤ 3 whose complete rows fit in budget (at least 1)."""
        want = min(GRID_VISIBLE_ROWS, max(1, len(self._rows)))
        for n in range(want, 0, -1):
            if self._grid_height_for_rows(n) <= max(1, int(budget)):
                return n
        return 1

    def _note_line_height(self) -> int:
        note = getattr(self, '_note', None)
        if note is None:
            return 16
        return max(int(QFontMetrics(note.font()).lineSpacing()) + 4, 16)

    def _form_chrome_height(self) -> int:
        """Form height except the point-grid scroller (which we allocate)."""
        form = self._form
        margins = form.contentsMargins()
        spacing = form.verticalSpacing()
        if spacing < 0:
            spacing = int(self.style().layoutSpacing(
                QSizePolicy.ControlType.LineEdit,
                QSizePolicy.ControlType.LineEdit,
                Qt.Orientation.Vertical))
        h = int(margins.top()) + int(margins.bottom())
        rows = form.rowCount()
        for row in range(rows):
            row_h = 0
            for role in (QFormLayout.ItemRole.LabelRole,
                         QFormLayout.ItemRole.FieldRole,
                         QFormLayout.ItemRole.SpanningRole):
                item = form.itemAt(row, role)
                if item is None:
                    continue
                widget = item.widget()
                if widget is self._grid_scroll:
                    continue
                if widget is not None:
                    row_h = max(row_h, int(widget.sizeHint().height()))
                elif item.layout() is not None:
                    row_h = max(row_h, int(item.layout().sizeHint().height()))
            h += row_h
        h += int(spacing) * max(0, rows - 1)
        return h

    def _cap_grid_scroll_to_screen(self) -> None:
        """Buttons first; 3 complete rows when they fit; note yields leftover."""
        if getattr(self, '_capping_grid_scroll', False):
            return
        scroll = getattr(self, '_grid_scroll', None)
        form = getattr(self, '_form', None)
        if scroll is None or form is None:
            return
        self._capping_grid_scroll = True
        try:
            _max_w, max_h = self._available_client_size()
            buttons = self._button_box()
            root = self.layout()
            pad_h = 0
            if root is not None:
                margins = root.contentsMargins()
                pad_h = (int(margins.top()) + int(margins.bottom())
                         + int(root.spacing()) * max(0, int(root.count()) - 1))
            btn_h = 0
            if buttons is not None:
                btn_h = max(int(buttons.sizeHint().height()),
                            int(buttons.height()) if int(buttons.height()) > 1 else 0,
                            1)
            other = self._form_chrome_height()
            body = getattr(self, '_body_scroll', None)
            body_h = 0
            if body is not None:
                body_h = int(body.maximumHeight())
                if body_h <= 0 or body_h > 100000:
                    body_h = int(body.height())
            if body_h > 1:
                # Buttons sit outside the body scroller.
                room = max(1, body_h - other)
            else:
                room = max(1, int(max_h) - other - btn_h - pad_h)
            note_min = self._note_line_height()
            note_needed = 0
            note = getattr(self, '_note', None)
            if note is not None and note.text():
                note_needed = int(self.note_needed_height() or 0)
            inner = scroll.widget()
            content = self._content_from_row_hints()
            three = self._grid_height_for_rows(
                min(GRID_VISIBLE_ROWS, max(1, len(self._rows))))
            # Buttons + one note line always keep a seat; never fill leftover
            # screen (HIGH A: that stretched the host and the floor fed back).
            hard = max(1, int(room) - int(note_min))
            if room - note_needed >= three:
                floor = three
                grid_alloc = max(floor, min(content, room - note_needed))
            else:
                budget = hard
                n_fit = self._complete_rows_that_fit(budget)
                floor = self._grid_height_for_rows(n_fit)
                grid_alloc = max(floor, min(content, budget))
            grid_alloc = min(int(grid_alloc), hard)
            floor = min(int(floor), int(grid_alloc))
            pin_floor = content > floor or room - note_needed < three
            scroll._hint_h = max(1, int(floor))
            scroll._floor = int(floor) if pin_floor else 0
            scroll._cap = max(1, int(grid_alloc))
            if scroll._floor:
                scroll.setMinimumHeight(min(int(scroll._floor), int(scroll._cap)))
            else:
                scroll.setMinimumHeight(0)
            scroll.setMaximumHeight(int(scroll._cap))
            if inner is not None:
                inner.setMinimumWidth(0)
                view_w = int(scroll.viewport().width())
                if view_w > 1:
                    inner.setMaximumWidth(view_w)
            scroll.updateGeometry()
        finally:
            self._capping_grid_scroll = False

    # -- commit --------------------------------------------------------------

    def _selection(self):
        spec, _note, ok = self._parsed()
        return spec if ok else None

    def _apply(self, selection):
        if selection is None:
            _spec, note, _ok = self._parsed()
            return Refusal(note or NEED_NAME)
        # The kernel check already passed for exactly this spec.
        return apply_sketch_3d_to_window(self._window, selection, check=False)


def open_sketch_3d_dialog(window):
    """Disabled reason on the status bar, else the modal form."""
    reason = sketch_3d_disabled_reason(window)
    if reason:
        return open_clear_dialog(window, None, disabled_reason=reason)
    dialog = Sketch3DDialog(dialog_parent(window), window=window)
    return open_clear_dialog(window, dialog, disabled_reason='')
