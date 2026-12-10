"""
kenforma.ui.product_face_moves_dialog
=====================================
Keyboard-accessible Move Face… / Rotate Face… form.

Qt. One dialog, two modes. The caption is a labelled history-based
schematic — not a GL overlay and not a live B-rep edit. Apply writes
one ``part.move_face`` / ``part.rotate_face`` through the existing
source-undo seam. Cancel / Esc leave source and geometry unchanged.
"""

from __future__ import annotations

from typing import Callable, Optional

from kenforma.ui.drawing_context import plain_tooltip
from kenforma.ui.form_gap import follow_chrome_gap
from kenforma.ui.picking import Refusal
from kenforma.ui.product_extrude_conditions import (
    _canonical_angle_name,
    current_source,
)
from kenforma.ui.product_face_moves import (
    AXIS_EDGE,
    AXIS_WORLD,
    HISTORY_CAPTION,
    MODE_MOVE,
    MODE_ROTATE,
    MOVE_VS_OFFSET,
    TITLE_MOVE_FACE,
    TITLE_ROTATE_FACE,
    WORLD_DIRECTIONS,
    FaceMoveSpec,
    apply_face_move,
    apply_face_move_to_window,
    caption_text,
    default_rotate_axis,
    face_moves_disabled_reason,
    list_planar_named_faces,
    preflight_face_move,
    units_for_window,
    validate_face_move,
)

try:
    from PyQt6.QtCore import QEvent, QRectF, QTimer, Qt
    from PyQt6.QtGui import QColor, QKeyEvent, QPainter, QPalette, QPen
    from PyQt6.QtWidgets import (
        QBoxLayout, QButtonGroup, QDialog, QDialogButtonBox, QFormLayout,
        QHBoxLayout,
        QLabel, QLayout, QLineEdit, QListWidget, QListWidgetItem,
        QRadioButton, QScrollArea, QSizePolicy, QVBoxLayout, QWidget,
    )
    _QT = True
except ImportError:                                # pragma: no cover
    _QT = False

_QWIDGETSIZE_MAX = 16777215


_MOVE_TIP = (
    'Named planar faces only. Move is along the outward normal; '
    'a positive distance adds material. Oblique or in-plane moves '
    'are refused. This adds a history feature after the current tree; '
    'earlier features are not edited. Offset Face… still offsets each '
    'face by a distance, including opposite faces.'
)
_ROTATE_TIP = (
    'Named planar faces only. Rotate is about a straight named edge or '
    'a world axis through a point, inside ±90°. The axis must lie in '
    'the face plane. This adds a history feature after the current tree; '
    'earlier features are not edited.'
)
_DISTANCE_TIP = (
    'Signed distance in the document length unit. Positive is along '
    'the face outward normal and adds material.'
)
_EDGE_TIP = (
    'A straight named edge such as Boss.top.edge_0. '
    'part.named_edge must resolve it.'
)
_WORLD_TIP = (
    'World X, Y, or Z through an origin in the document length unit. '
    'The origin is seeded on a straight edge of the first checked face. '
    'The axis must lie on an edge of the face; an axis that crosses '
    'the face is not allowed.'
)


def _theme_colors() -> dict[str, str]:
    from kenforma.ui.theme import chrome_tokens, current_theme

    theme = current_theme()
    tokens = chrome_tokens(theme)
    return {
        'bg': tokens['window'],
        'surface': tokens['surface'],
        'text': tokens['text'],
        'subtext': tokens['secondary'],
        'accent': tokens['accent'],
        'error': theme.hex('error'),
        'line': tokens['line'],
    }


def _angle_tip(unit: str) -> str:
    if _canonical_angle_name(unit) == 'radian':
        return (
            f'Non-zero angle in {unit}, strictly inside ±π/2 {unit}.'
        )
    return (
        f'Non-zero angle in {unit}, strictly inside ±90°.'
    )


class FaceMovePreview(QWidget if _QT else object):
    """Isolated before/after face schematic. Not B-rep."""

    def __init__(self, parent=None):
        if not _QT:                                # pragma: no cover
            raise ImportError('PyQt6 required')
        super().__init__(parent)
        self.setObjectName('faceMovePreview')
        self.setMinimumHeight(120)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self._mode = MODE_MOVE
        self.setToolTip(HISTORY_CAPTION)
        self.setAccessibleName(HISTORY_CAPTION)

    def set_mode(self, mode: str) -> None:
        self._mode = mode or MODE_MOVE
        self.update()

    def paintEvent(self, event):  # noqa: N802
        colors = _theme_colors()
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.fillRect(self.rect(), QColor(colors['surface']))
        painter.setPen(QPen(QColor(colors['line']), 1))
        painter.drawRect(self.rect().adjusted(0, 0, -1, -1))
        box = QRectF(28, 48, 70, 36)
        painter.setPen(QPen(QColor(colors['text']), 2))
        painter.setBrush(QColor(colors['accent']))
        painter.drawRect(box)
        painter.setPen(QPen(QColor(colors['accent']), 2))
        if self._mode == MODE_ROTATE:
            painter.drawLine(int(box.left()), int(box.top()),
                             int(box.right() + 18), int(box.top() - 16))
            painter.drawLine(int(box.left()) - 8, int(box.top()),
                             int(box.right()) + 8, int(box.top()))
        else:
            cx = int(box.center().x())
            top = int(box.top())
            painter.drawLine(cx, top, cx, top - 22)
            painter.drawLine(cx, top - 22, cx - 5, top - 14)
            painter.drawLine(cx, top - 22, cx + 5, top - 14)
        painter.end()


class FaceMovesDialog(QDialog if _QT else object):
    """Move / Rotate Face property form for one evaluated Part."""

    def __init__(
        self,
        parent=None,
        *,
        mode: str = MODE_MOVE,
        source: str = '',
        part=None,
        window=None,
        apply_edit: Optional[Callable] = None,
        length_unit: str = '',
        angle_unit: str = '',
    ):
        if not _QT:                                # pragma: no cover
            raise ImportError('PyQt6 required')
        super().__init__(parent)
        self._restyling = False
        self._window = window
        self._part = part if part is not None else getattr(
            window, '_last_part', None)
        self._base = source if source else (
            current_source(window) if window is not None else '')
        self._apply_edit = apply_edit
        length, angle = units_for_window(window, self._base, self._part)
        self._length_unit = length_unit or length or 'mm'
        self._angle_unit = angle_unit or angle or 'degree'
        self._error = ''
        self._note_live = False
        self._committed = False
        self._last_edit = None
        self._seeding_origin = False
        # Parented + stoppable; a bare QTimer.singleShot is not owned by
        # this dialog and can fire after close into the next test.
        self._tail_rows_timer = QTimer(self)
        self._tail_rows_timer.setSingleShot(True)
        self._tail_rows_timer.timeout.connect(self._ensure_tail_rows_in_view)
        self.setObjectName('faceMovesDialog')
        self.setModal(True)
        self.setWindowTitle(
            TITLE_ROTATE_FACE if mode == MODE_ROTATE else TITLE_MOVE_FACE)
        self._build()
        self._load_faces()
        self.set_mode(mode)
        self._seed_rotate_from_faces()
        self._refresh_caption()
        self._sync_validity()

    @property
    def last_error(self) -> str:
        return self._error

    @property
    def committed(self) -> bool:
        return self._committed

    @property
    def last_edit(self):
        return self._last_edit

    def current_mode(self) -> str:
        if self._mode_rotate.isChecked():
            return MODE_ROTATE
        return MODE_MOVE

    def set_mode(self, mode: str) -> None:
        rotate = mode == MODE_ROTATE
        self._mode_rotate.setChecked(rotate)
        self._mode_move.setChecked(not rotate)
        self._sync_mode()

    def checked_faces(self) -> tuple[str, ...]:
        names = []
        for row in range(self._faces.count()):
            item = self._faces.item(row)
            if item is not None and item.checkState() == Qt.CheckState.Checked:
                names.append(str(item.data(Qt.ItemDataRole.UserRole) or ''))
        return tuple(n for n in names if n)

    def set_checked_faces(self, names) -> None:
        wanted = set(names or ())
        self._faces.blockSignals(True)
        try:
            for row in range(self._faces.count()):
                item = self._faces.item(row)
                ident = str(item.data(Qt.ItemDataRole.UserRole) or '')
                item.setCheckState(
                    Qt.CheckState.Checked if ident in wanted
                    else Qt.CheckState.Unchecked)
        finally:
            self._faces.blockSignals(False)
        self._seed_rotate_from_faces()
        self._on_fields_changed()

    def set_distance(self, text: str) -> None:
        self._distance.setText(text)

    def set_angle(self, text: str) -> None:
        self._angle.setText(text)

    def set_origin(self, x, y, z) -> None:
        self._origin_x.setText(str(x))
        self._origin_y.setText(str(y))
        self._origin_z.setText(str(z))

    def set_direction(self, letter: str) -> None:
        key = (letter or 'X').strip().upper()
        for button in (self._dir_x, self._dir_y, self._dir_z):
            if str(button.property('axisLetter') or '') == key:
                button.setChecked(True)
                return
        self._dir_x.setChecked(True)

    def set_axis_kind(self, kind: str) -> None:
        if kind == AXIS_EDGE:
            self._axis_edge.setChecked(True)
        else:
            self._axis_world.setChecked(True)
        self._sync_axis()

    def set_edge(self, text: str) -> None:
        self._edge.setText(text)

    def set_name(self, text: str) -> None:
        self._name.setText(text)

    def schematic_text(self) -> str:
        return self._schematic.text()

    def current_spec(self) -> FaceMoveSpec:
        return FaceMoveSpec(
            mode=self.current_mode(),
            faces=self.checked_faces(),
            distance=self._distance.text(),
            angle=self._angle.text(),
            axis_kind=self._checked_axis_kind(),
            edge=self._edge.text(),
            direction=self._checked_direction(),
            origin_x=self._origin_x.text(),
            origin_y=self._origin_y.text(),
            origin_z=self._origin_z.text(),
            name=self._name.text().strip(),
            length_unit=self._length_unit,
            angle_unit=self._angle_unit,
        )

    def commit(self) -> bool:
        try:
            return self._commit()
        except Exception as exc:
            self._note_live = True
            self._set_error(str(exc) or UNCHANGED_FALLBACK)
            self._ok.setEnabled(False)
            return False

    def accept(self) -> None:
        if not self.commit():
            return
        super().accept()

    def reject(self) -> None:
        self._committed = False
        self._last_edit = None
        super().reject()

    def closeEvent(self, event):  # noqa: N802
        timer = getattr(self, '_tail_rows_timer', None)
        if timer is not None:
            timer.stop()
        super().closeEvent(event)

    def keyPressEvent(self, event: QKeyEvent):  # noqa: N802
        if event.key() == Qt.Key.Key_Escape:
            self.reject()
            event.accept()
            return
        super().keyPressEvent(event)

    def changeEvent(self, event):  # noqa: N802
        super().changeEvent(event)
        if not _QT or event is None:
            return
        from PyQt6.QtCore import QEvent
        if event.type() == QEvent.Type.StyleChange:
            self._apply_chrome()
            self._paint_refusal()
        elif event.type() == QEvent.Type.FontChange:
            # Once every row has the new chrome font (Qt sends the change
            # to the dialog and its rows in no fixed order), as Fillet.
            from PyQt6.QtCore import QTimer
            QTimer.singleShot(0, self._fit_to_font)

    def _chrome_font_key(self):
        from PyQt6.QtWidgets import QApplication
        app = QApplication.instance()
        if app is None:
            return None
        font = app.font()
        return (font.pixelSize(), font.pointSize(), app.styleSheet())

    def _fit_to_font(self) -> None:
        # A shown dialog takes the size a fresh open at this font gets,
        # then moves left / up so the frame stays in availableGeometry
        # when it grew past the bottom or right. The FontChange that
        # accompanies the first show is skipped so a 13 px open stays
        # pixel-identical to main (adjustSize would grow 673 -> 681).
        # When the grown size is taller than the screen, cap the frame
        # to availableGeometry and scroll the form body so OK / Cancel
        # stay fully on screen (H1).
        if not self.isVisible():
            return
        key = self._chrome_font_key()
        opened = getattr(self, '_opened_at_font', None)
        if opened is None:
            self._opened_at_font = key
            return
        if key == opened:
            return
        self._opened_at_font = key
        self._refitting = True
        try:
            had_scroll = getattr(self, '_body_scroll', None) is not None
            self._unscroll_body()
            self.setMaximumHeight(_QWIDGETSIZE_MAX)
            self.setMinimumHeight(0)
            # Same starting size _build uses, then the same grow path a
            # fresh open takes in showEvent (_fit_caption, 768 px cap).
            # Drop the 26 px layout minimum first so resize(520, 620) is
            # not ignored; _fit_caption only grows.
            root = self.layout()
            if root is not None:
                root.setSizeConstraint(
                    QLayout.SizeConstraint.SetNoConstraint)
                root.invalidate()
                root.activate()
            if hasattr(self, '_preview'):
                self._preview.setMinimumHeight(120)
                self._preview.setMaximumHeight(_QWIDGETSIZE_MAX)
            if hasattr(self, '_faces'):
                self._faces.setMaximumHeight(_QWIDGETSIZE_MAX)
                # Only after a real unwrap: a squeezed QListWidget
                # sizeHint would otherwise undershoot a fresh 13 px
                # open. A grow that never scrolled must keep min 0 so
                # a live 14 pt still equals a fresh 14 pt open.
                self._faces.setMinimumHeight(
                    self._faces_natural_min() if had_scroll else 0)
                self._faces.updateGeometry()
            for name, floor in (
                    ('_schematic', 72),
                    ('_move_vs_offset', 1),
                    ('_note', 28)):
                lab = getattr(self, name, None)
                if lab is None:
                    continue
                lab.setMaximumHeight(_QWIDGETSIZE_MAX)
                lab.setMinimumHeight(floor)
                # heightForWidth stays at the previous font after a
                # wrap/unwrap; boundingRect does not. Toggle wrap so
                # _fit_caption sees this font's height.
                lab.setWordWrap(False)
                lab.setWordWrap(True)
                lab.updateGeometry()
            self.resize(520, 620)
            if root is not None:
                root.setSizeConstraint(
                    QLayout.SizeConstraint.SetDefaultConstraint)
                root.invalidate()
                root.activate()
            self._fit_caption()
            if root is not None:
                root.activate()
            self._fit_caption()
            # Fresh 26 px overruns _fit_caption's 768 px cap via the
            # layout minimum (825). Match that, then cap to the screen.
            layout_min = int(self.minimumSizeHint().height())
            if layout_min > int(self.height()):
                self.resize(max(int(self.width()), 520), layout_min)
            self._keep_frame_on_screen()
            hint = self._height_hint()
            if (getattr(self, '_body_scroll', None) is None
                    and int(self.height()) > hint):
                self.resize(max(int(self.width()), 520), hint)
        finally:
            self._refitting = False

    def _faces_natural_min(self) -> int:
        # QListWidget's default sizeHint is ~192 px. A cap-then-wrap
        # squeeze can cache a much smaller hint (DejaVu-only at DPI
        # 120 / 144 then unwraps to 496 instead of a fresh 643). Keep
        # the first-show hint so a return-to-13 matches that open.
        saved = int(getattr(self, '_faces_natural_h', 0) or 0)
        if not hasattr(self, '_faces'):
            return saved
        current = int(self._faces.sizeHint().height())
        if current > saved:
            self._faces_natural_h = current
            return current
        if saved and current < saved:
            from PyQt6.QtCore import QEvent
            from PyQt6.QtWidgets import QApplication
            QApplication.sendEvent(
                self._faces, QEvent(QEvent.Type.StyleChange))
        return saved

    def _available_client_height(self) -> int:
        screen = self.screen()
        if screen is None:
            return _QWIDGETSIZE_MAX
        chrome = 0
        if self.isVisible():
            chrome = max(0, self.frameGeometry().height() - self.height())
        return max(1, screen.availableGeometry().height() - chrome)

    def _keep_frame_on_screen(self) -> None:
        # Move left / up so the frame is never past the available left /
        # top / right / bottom. If it is still taller than the screen,
        # cap the client height and scroll the form body (not the
        # buttons) so OK / Cancel stay inside availableGeometry.
        screen = self.screen()
        if screen is None:
            return
        available = screen.availableGeometry()
        frame = self.frameGeometry()
        avail_right = available.x() + available.width()
        avail_bottom = available.y() + available.height()
        dx = 0
        dy = 0
        if frame.x() + frame.width() > avail_right:
            dx = avail_right - (frame.x() + frame.width())
        if frame.x() + dx < available.x():
            dx = available.x() - frame.x()
        if frame.y() + frame.height() > avail_bottom:
            dy = avail_bottom - (frame.y() + frame.height())
        if frame.y() + dy < available.y():
            dy = available.y() - frame.y()
        if dx or dy:
            self.move(self.x() + dx, self.y() + dy)
            frame = self.frameGeometry()
        cap = self._available_client_height()
        needed = max(
            int(self.height()),
            int(self.minimumSizeHint().height()))
        key = self._chrome_font_key()
        # A fresh 13 px open is 520x673 and is not capped (pixel-identical
        # to main). At DPI 120 that frame is already taller than the
        # offscreen screen; capping it here would miss a fresh open.
        opened_13 = bool(key) and key[0] == 13 and key[1] <= 0
        if needed > cap and not opened_13:
            root = self.layout()
            if root is not None:
                root.setSizeConstraint(
                    QLayout.SizeConstraint.SetNoConstraint)
            self.setMinimumHeight(0)
            # Wrap at the natural height first so the form body is not
            # squeezed (a squeezed QListWidget sizeHint survives unwrap
            # and undershoots a fresh 13 px open). Then cap the frame.
            focused = self._focused_descendant()
            selection = self._selection_snapshot(focused)
            self._scroll_body()
            if int(self.height()) > cap:
                self.resize(self.width(), cap)
            self.setMaximumHeight(cap)
            if root is not None:
                root.activate()
            self._fit_body_width()
            self._restore_focus(focused, selection)
            frame = self.frameGeometry()
            overflow = (frame.y() + frame.height()) - avail_bottom
            if overflow > 0:
                self.move(self.x(), self.y() - overflow)
            # Cap / activate / overflow-move can leave the restored
            # widget out of view (Faces at y=-66; an already-focused
            # Move radio on a 13→14 pt grow). Re-ensure after that,
            # and once more after layout settles.
            self._scroll_focused_into_view(
                self._focused_descendant() or focused)
            QTimer.singleShot(0, self._scroll_current_focus_into_view)

    def _focused_descendant(self):
        from PyQt6.QtWidgets import QApplication
        app = QApplication.instance()
        widget = app.focusWidget() if app is not None else None
        if widget is None:
            # An empty faces list can report hasFocus with no focusWidget.
            faces = getattr(self, '_faces', None)
            if faces is not None and faces.hasFocus():
                return faces
            return None
        try:
            if not self.isAncestorOf(widget):
                return None
        except RuntimeError:
            return None
        return widget

    def _selection_snapshot(self, widget):
        """Cursor and selection to restore after wrap (#4161 NIT)."""
        if widget is None or not hasattr(widget, 'selectedText'):
            return None
        try:
            start = widget.selectionStart() if hasattr(widget, 'selectionStart') else -1
            text = widget.selectedText()
            pos = widget.cursorPosition() if hasattr(widget, 'cursorPosition') else None
        except RuntimeError:
            return None
        return (start, len(text or ''), pos)

    def _restore_focus(self, widget, selection=None) -> None:
        if widget is None:
            return
        try:
            widget.setFocus()
        except RuntimeError:
            return
        if selection is not None and hasattr(widget, 'setSelection'):
            start, length, pos = selection
            try:
                if length and start >= 0 and pos == start:
                    # Right-to-left: the caret stays at the left end.
                    widget.setSelection(start + length, -length)
                elif length and start >= 0:
                    widget.setSelection(start, length)
                elif pos is not None and hasattr(widget, 'setCursorPosition'):
                    widget.setCursorPosition(pos)
            except RuntimeError:
                pass
        self._scroll_focused_into_view(widget)

    def _body_field_for(self, widget):
        """Nearest body field for a FocusIn target (not an inner child)."""
        body = getattr(self, '_body', None)
        current = widget
        while current is not None and current is not body:
            if current is getattr(self, '_faces', None):
                return current
            if isinstance(current, (QLineEdit, QRadioButton, QListWidget)):
                return current
            current = current.parentWidget()
        return widget

    def _scroll_focused_into_view(self, widget) -> None:
        """Keep a focused body field inside the scroller viewport (#4161 F6)."""
        scroll = getattr(self, '_body_scroll', None)
        body = getattr(self, '_body', None)
        if scroll is None or body is None or widget is None:
            return
        try:
            if widget is body or not body.isAncestorOf(widget):
                return
            field = self._body_field_for(widget)
            if field is None:
                field = widget
            viewport = scroll.viewport()
            if viewport is None:
                return
            # ensureWidgetVisible can use a line-edit micro-focus
            # rect and leave the field chrome clipped by 1 px.
            # Scroll the full field rect, with a 2 px margin.
            # Top-align a field taller than the viewport.
            margin = 2
            scroll.ensureWidgetVisible(field, margin, margin)
            mapped = field.mapTo(viewport, field.rect().topLeft())
            top = mapped.y()
            bottom = top + field.height()
            bar = scroll.verticalScrollBar()
            visible_h = viewport.height()
            if field.height() > visible_h:
                bar.setValue(bar.value() + top)
                return
            if top < margin:
                bar.setValue(bar.value() - (margin - top))
            elif bottom > visible_h - margin:
                bar.setValue(bar.value() + (bottom - (visible_h - margin)))
        except RuntimeError:
            return

    def _fit_body_width(self) -> None:
        """Keep the scrolled body no wider than its viewport (#4167 UXC1).

        The horizontal bar is AlwaysOff, so a body wider than the
        viewport hides its right edge (Rotate at DPI 144 / 26 px: a
        663 px body in a 653 px viewport). Narrow the Rotate rows one
        step at a time until the body fits: stack the 'Straight edge' /
        'World axis through a point' radios, then put long Rotate form
        fields under their labels. Unwrapped (no scroller), both go back
        to the open layout, and so do they while Move is shown (the
        Move -> Rotate switch refits).
        """
        row = getattr(self, '_axis_row', None)
        form = getattr(self, '_rotate_form', None)
        if row is None or form is None:
            return
        side = QBoxLayout.Direction.LeftToRight
        stack = QBoxLayout.Direction.TopToBottom
        keep = QFormLayout.RowWrapPolicy.DontWrapRows
        if row.direction() != side:
            row.setDirection(side)
        if form.rowWrapPolicy() != keep:
            form.setRowWrapPolicy(keep)
        rotate_box = getattr(self, '_rotate_box', None)
        if rotate_box is None or rotate_box.isHidden():
            # Move shows no Rotate rows; _sync_mode refits on the switch.
            return
        scroll = getattr(self, '_body_scroll', None)
        body = getattr(self, '_body', None)
        if scroll is None or body is None or body.layout() is None:
            return
        viewport = scroll.viewport()
        bar = scroll.verticalScrollBar()
        steps = (
            lambda: row.setDirection(stack),
            lambda: form.setRowWrapPolicy(
                QFormLayout.RowWrapPolicy.WrapLongRows),
        )
        for step in (None,) + steps:
            if step is not None:
                step()
            body.layout().activate()
            room = int(viewport.width())
            if (not bar.isVisible()
                    and int(body.sizeHint().height()) > int(viewport.height())):
                room -= int(bar.sizeHint().width())
            if int(body.minimumSizeHint().width()) <= room:
                return

    def _scroll_current_focus_into_view(self) -> None:
        self._scroll_focused_into_view(self._focused_descendant())

    def _install_focus_scroll_filter(self) -> None:
        """FocusIn on a body descendant scrolls it into view (Tab, click)."""
        body = getattr(self, '_body', None)
        if body is None:
            return
        self._remove_focus_scroll_filter()
        body.installEventFilter(self)
        for child in body.findChildren(QWidget):
            child.installEventFilter(self)

    def _remove_focus_scroll_filter(self) -> None:
        """Drop the FocusIn filter from body descendants before unwrap."""
        body = getattr(self, '_body', None)
        if body is None:
            return
        try:
            body.removeEventFilter(self)
            for child in body.findChildren(QWidget):
                child.removeEventFilter(self)
        except RuntimeError:
            return

    def eventFilter(self, obj, event):  # noqa: N802
        if event.type() == QEvent.Type.FocusIn:
            self._scroll_focused_into_view(obj)
        return super().eventFilter(obj, event)

    def _scroll_body(self) -> None:
        if getattr(self, '_body_scroll', None) is not None:
            return
        if not hasattr(self, '_buttons'):
            return
        root = self.layout()
        if root is None:
            return
        focused = self._focused_descendant()
        selection = self._selection_snapshot(focused)
        buttons = self._buttons
        body = QWidget(self)
        body.setObjectName('faceMoveBody')
        body_layout = QVBoxLayout(body)
        body_layout.setContentsMargins(0, 0, 0, 0)
        body_layout.setSpacing(root.spacing())
        packed = []
        while root.count():
            stretch = root.stretch(0)
            packed.append((root.takeAt(0), stretch))
        for item, stretch in packed:
            widget = item.widget()
            if widget is buttons:
                continue
            if widget is not None:
                body_layout.addWidget(widget, stretch)
            else:
                child = item.layout()
                if child is not None:
                    body_layout.addLayout(child, stretch)
        scroll = QScrollArea(self)
        scroll.setObjectName('faceMoveBodyScroll')
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setVerticalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        scroll.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        scroll.setMinimumHeight(0)
        scroll.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        scroll.setWidget(body)
        root.addWidget(scroll, 1)
        root.addWidget(buttons)
        self._body_scroll = scroll
        self._body = body
        self._install_focus_scroll_filter()
        self._restore_focus(focused, selection)

    def _unscroll_body(self) -> None:
        scroll = getattr(self, '_body_scroll', None)
        if scroll is None:
            return
        root = self.layout()
        body = getattr(self, '_body', None)
        buttons = getattr(self, '_buttons', None)
        if root is None or body is None:
            return
        self._remove_focus_scroll_filter()
        focused = self._focused_descendant()
        selection = self._selection_snapshot(focused)
        body_layout = body.layout()
        while root.count():
            root.takeAt(0)
        packed = []
        if body_layout is not None:
            while body_layout.count():
                stretch = body_layout.stretch(0)
                packed.append((body_layout.takeAt(0), stretch))
        for item, stretch in packed:
            widget = item.widget()
            if widget is not None:
                widget.setParent(self)
                widget.setMaximumHeight(_QWIDGETSIZE_MAX)
                widget.updateGeometry()
                root.addWidget(widget, stretch)
            else:
                child = item.layout()
                if child is not None:
                    root.addLayout(child, stretch)
        if buttons is not None:
            buttons.setParent(self)
            root.addWidget(buttons)
        scroll.setWidget(None)
        scroll.hide()
        body.hide()
        body.setParent(None)
        scroll.setParent(None)
        scroll.deleteLater()
        body.deleteLater()
        self._body_scroll = None
        self._body = None
        self._fit_body_width()
        self.setMaximumHeight(_QWIDGETSIZE_MAX)
        root.setSizeConstraint(QLayout.SizeConstraint.SetDefaultConstraint)
        # Reparenting can reveal the hidden mode pane; match Move/Rotate.
        if hasattr(self, '_move_box') and hasattr(self, '_rotate_box'):
            rotate = self.current_mode() == MODE_ROTATE
            self._move_box.setVisible(not rotate)
            self._rotate_box.setVisible(rotate)
        self._restore_focus(focused, selection)

    def showEvent(self, event):  # noqa: N802
        super().showEvent(event)
        self._paint_refusal()
        self._fit_caption()
        if getattr(self, '_opened_at_font', None) is None:
            self._opened_at_font = self._chrome_font_key()
        if hasattr(self, '_faces') and getattr(self, '_faces_natural_h', None) is None:
            self._faces_natural_h = max(int(self._faces.sizeHint().height()), 0)

    def resizeEvent(self, event):  # noqa: N802
        super().resizeEvent(event)
        if getattr(self, '_refitting', False):
            return
        self._fit_caption()

    def _apply_chrome(self) -> None:
        if getattr(self, '_restyling', False):
            return
        self._restyling = True
        try:
            colors = _theme_colors()
            pal = self.palette()
            pal.setColor(QPalette.ColorRole.Window, QColor(colors['bg']))
            pal.setColor(QPalette.ColorRole.WindowText, QColor(colors['text']))
            pal.setColor(QPalette.ColorRole.Base, QColor(colors['surface']))
            pal.setColor(QPalette.ColorRole.Text, QColor(colors['text']))
            self.setPalette(pal)
            self.setAutoFillBackground(True)
            self.setStyleSheet(
                f'QDialog#faceMovesDialog {{'
                f' background-color: {colors["bg"]}; color: {colors["text"]}; }}'
                f'QLabel {{ color: {colors["text"]}; }}'
                f'QLabel#faceMoveSchematic {{ color: {colors["subtext"]}; }}'
                f'QListWidget#faceMoveFaces {{'
                f' background-color: {colors["surface"]}; color: {colors["text"]};'
                f' border: 1px solid {colors["line"]}; }}'
                f'QRadioButton {{ color: {colors["text"]}; }}'
            )
            self._paint_refusal()
        finally:
            self._restyling = False

    def _paint_refusal(self) -> None:
        if not hasattr(self, '_note'):
            return
        from kenforma.ui.offset_face_dialog import _refusal_color
        color = _refusal_color(self)
        self._note.setStyleSheet(
            f'color: {color.name()}; font-weight: 600;')

    def _build(self) -> None:
        self._apply_chrome()
        root = QVBoxLayout(self)
        root.setContentsMargins(10, 10, 10, 10)
        root.setSpacing(8)

        self._preview = FaceMovePreview(self)
        root.addWidget(self._preview)

        self._schematic = QLabel(HISTORY_CAPTION)
        self._schematic.setTextFormat(Qt.TextFormat.PlainText)
        self._schematic.setObjectName('faceMoveSchematic')
        self._schematic.setWordWrap(True)
        self._schematic.setToolTip(HISTORY_CAPTION)
        self._schematic.setAccessibleName(HISTORY_CAPTION)
        self._schematic.setAlignment(
            Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
        self._schematic.setMinimumHeight(72)
        self._schematic.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)
        root.addWidget(self._schematic)

        mode_row = QHBoxLayout()
        self._mode_move = QRadioButton('Move')
        self._mode_move.setObjectName('faceMoveModeMove')
        self._mode_move.setToolTip(_MOVE_TIP)
        self._mode_rotate = QRadioButton('Rotate')
        self._mode_rotate.setObjectName('faceMoveModeRotate')
        self._mode_rotate.setToolTip(_ROTATE_TIP)
        modes = QButtonGroup(self)
        modes.addButton(self._mode_move)
        modes.addButton(self._mode_rotate)
        self._mode_move.toggled.connect(self._on_mode_changed)
        mode_row.addWidget(self._mode_move)
        mode_row.addWidget(self._mode_rotate)
        mode_row.addStretch(1)
        root.addLayout(mode_row)

        faces_label = QLabel('&Planar faces')
        faces_label.setObjectName('faceMoveFacesLabel')
        self._faces = QListWidget()
        self._faces.setObjectName('faceMoveFaces')
        self._faces.setAccessibleName('Named planar faces')
        self._faces.setToolTip(
            'Check one or more named planar faces. Several faces must '
            'share one outward normal to move together.')
        self._faces.itemChanged.connect(self._on_faces_changed)
        faces_label.setBuddy(self._faces)
        root.addWidget(faces_label)
        root.addWidget(self._faces, 1)

        self._move_box = QWidget()
        self._move_box.setObjectName('faceMoveMoveFields')
        move_col = QVBoxLayout(self._move_box)
        move_col.setContentsMargins(0, 0, 0, 0)
        move_form = QFormLayout()
        follow_chrome_gap(move_form, self)
        move_form.setContentsMargins(0, 0, 0, 0)
        self._distance = QLineEdit()
        self._distance.setObjectName('faceMoveDistance')
        dist_label = f'Distance along normal ({self._length_unit})'
        self._distance.setPlaceholderText(dist_label)
        self._distance.setAccessibleName(dist_label)
        self._distance.setToolTip(_DISTANCE_TIP)
        self._distance.textChanged.connect(self._on_fields_changed)
        move_form.addRow(dist_label, self._distance)
        move_col.addLayout(move_form)
        self._move_vs_offset = QLabel(MOVE_VS_OFFSET)
        self._move_vs_offset.setObjectName('faceMoveVsOffset')
        self._move_vs_offset.setWordWrap(True)
        self._move_vs_offset.setToolTip(MOVE_VS_OFFSET)
        self._move_vs_offset.setAlignment(
            Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
        self._move_vs_offset.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)
        move_col.addWidget(self._move_vs_offset)
        root.addWidget(self._move_box)

        self._rotate_box = QWidget()
        self._rotate_box.setObjectName('faceMoveRotateFields')
        rotate_col = QVBoxLayout(self._rotate_box)
        rotate_col.setContentsMargins(0, 0, 0, 0)
        axis_row = QHBoxLayout()
        self._axis_edge = QRadioButton('Straight edge')
        self._axis_edge.setObjectName('faceMoveAxisEdge')
        self._axis_edge.setProperty('axisKind', AXIS_EDGE)
        self._axis_edge.setToolTip(_EDGE_TIP)
        self._axis_world = QRadioButton('World axis through a point')
        self._axis_world.setObjectName('faceMoveAxisWorld')
        self._axis_world.setProperty('axisKind', AXIS_WORLD)
        self._axis_world.setToolTip(_WORLD_TIP)
        self._axis_world.setChecked(True)
        axes = QButtonGroup(self)
        axes.addButton(self._axis_edge)
        axes.addButton(self._axis_world)
        self._axis_edge.toggled.connect(self._on_axis_kind_changed)
        axis_row.addWidget(self._axis_edge)
        axis_row.addWidget(self._axis_world)
        axis_row.addStretch(1)
        rotate_col.addLayout(axis_row)
        self._axis_row = axis_row

        rotate_form = QFormLayout()
        follow_chrome_gap(rotate_form, self)
        self._edge = QLineEdit()
        self._edge.setObjectName('faceMoveEdge')
        self._edge.setPlaceholderText('Boss.top.edge_0')
        self._edge.setAccessibleName('Straight named edge')
        self._edge.setToolTip(_EDGE_TIP)
        self._edge.textChanged.connect(self._on_fields_changed)
        rotate_form.addRow('Straight edge', self._edge)

        dir_row = QWidget()
        dir_layout = QHBoxLayout(dir_row)
        dir_layout.setContentsMargins(0, 0, 0, 0)
        self._dir_x = QRadioButton('X')
        self._dir_x.setObjectName('faceMoveDirX')
        self._dir_y = QRadioButton('Y')
        self._dir_y.setObjectName('faceMoveDirY')
        self._dir_z = QRadioButton('Z')
        self._dir_z.setObjectName('faceMoveDirZ')
        for button, letter in (
                (self._dir_x, 'X'), (self._dir_y, 'Y'), (self._dir_z, 'Z')):
            vec = WORLD_DIRECTIONS[letter]
            button.setProperty('axisLetter', letter)
            button.setProperty('worldDirectionX', int(vec[0]))
            button.setProperty('worldDirectionY', int(vec[1]))
            button.setProperty('worldDirectionZ', int(vec[2]))
        self._dir_x.setChecked(True)
        dirs = QButtonGroup(self)
        dirs.addButton(self._dir_x)
        dirs.addButton(self._dir_y)
        dirs.addButton(self._dir_z)
        for button in (self._dir_x, self._dir_y, self._dir_z):
            button.toggled.connect(self._on_fields_changed)
            dir_layout.addWidget(button)
        dir_layout.addStretch(1)
        rotate_form.addRow('Direction', dir_row)

        origin_row = QWidget()
        origin_layout = QHBoxLayout(origin_row)
        origin_layout.setContentsMargins(0, 0, 0, 0)
        self._origin_x = QLineEdit('0')
        self._origin_x.setObjectName('faceMoveOriginX')
        self._origin_y = QLineEdit('0')
        self._origin_y.setObjectName('faceMoveOriginY')
        self._origin_z = QLineEdit('0')
        self._origin_z.setObjectName('faceMoveOriginZ')
        origin_tip = f'Origin must be a number in {self._length_unit}.'
        for field in (self._origin_x, self._origin_y, self._origin_z):
            field.setToolTip(_WORLD_TIP)
            field.setAccessibleName(f'Origin ({self._length_unit})')
            field.textChanged.connect(self._on_fields_changed)
            origin_layout.addWidget(field)
        rotate_form.addRow(f'Origin ({self._length_unit})', origin_row)
        self._origin_tip = origin_tip

        self._angle = QLineEdit()
        self._angle.setObjectName('faceMoveAngle')
        angle_label = f'Angle ({self._angle_unit})'
        self._angle.setPlaceholderText(angle_label)
        self._angle.setAccessibleName(angle_label)
        self._angle.setToolTip(_angle_tip(self._angle_unit))
        self._angle.textChanged.connect(self._on_fields_changed)
        rotate_form.addRow(angle_label, self._angle)
        rotate_col.addLayout(rotate_form)
        self._rotate_form = rotate_form
        root.addWidget(self._rotate_box)

        name_form = QFormLayout()
        follow_chrome_gap(name_form, self)
        self._name = QLineEdit()
        self._name.setObjectName('faceMoveName')
        self._name.setPlaceholderText('Leave blank to auto-name')
        self._name.setAccessibleName('Optional feature name')
        self._name.textChanged.connect(self._on_fields_changed)
        name_form.addRow('Name', self._name)
        root.addLayout(name_form)

        self._note = QLabel('')
        self._note.setTextFormat(Qt.TextFormat.PlainText)
        self._note.setObjectName('faceMoveError')
        self._note.setWordWrap(True)
        self._note.setMinimumHeight(28)
        self._note.setAccessibleName('Move Face status')
        self._paint_refusal()
        root.addWidget(self._note)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok
            | QDialogButtonBox.StandardButton.Cancel)
        self._ok = buttons.button(QDialogButtonBox.StandardButton.Ok)
        self._ok.setObjectName('faceMoveOk')
        self._ok.setDefault(True)
        self._cancel = buttons.button(QDialogButtonBox.StandardButton.Cancel)
        self._cancel.setObjectName('faceMoveCancel')
        self._cancel.setAutoDefault(False)
        self._cancel.setToolTip('Close without writing source or rebuilding.')
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        root.addWidget(buttons)
        self._buttons = buttons
        self.resize(520, 620)
        self._apply_tab_order()

    def _load_faces(self) -> None:
        picked = ''
        if self._window is not None:
            picked = str(
                getattr(self._window, '_selected_face_identifier', '') or '')
        self._faces.blockSignals(True)
        try:
            self._faces.clear()
            for ident in list_planar_named_faces(self._part):
                item = QListWidgetItem(ident)
                item.setData(Qt.ItemDataRole.UserRole, ident)
                item.setFlags(
                    item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
                if ident == picked:
                    item.setCheckState(Qt.CheckState.Checked)
                else:
                    item.setCheckState(Qt.CheckState.Unchecked)
                item.setToolTip(plain_tooltip(
                    f'{ident} is a named planar face. Check it to move or tilt.'))
                self._faces.addItem(item)
        finally:
            self._faces.blockSignals(False)

    def _on_mode_changed(self, _checked: bool = False) -> None:
        self._sync_mode()
        self._on_fields_changed()

    def _on_axis_kind_changed(self, _checked: bool = False) -> None:
        self._sync_axis()
        self._on_fields_changed()

    def _on_faces_changed(self, *_args) -> None:
        self._seed_rotate_from_faces()
        self._on_fields_changed()

    def _on_fields_changed(self, *_args) -> None:
        if self._seeding_origin:
            return
        self._refresh_caption()
        self._sync_validity()

    def _sync_mode(self) -> None:
        rotate = self.current_mode() == MODE_ROTATE
        # Snapshot before hiding Move/Rotate fields: Distance can lose
        # focus on setVisible(False), and the tail-row pass still needs
        # to treat that as the hidden-field path (#4183 N1).
        self._tail_focus_before_mode = self._focused_descendant()
        self._move_box.setVisible(not rotate)
        self._rotate_box.setVisible(rotate)
        self._preview.set_mode(MODE_ROTATE if rotate else MODE_MOVE)
        self.setWindowTitle(
            TITLE_ROTATE_FACE if rotate else TITLE_MOVE_FACE)
        self._sync_axis()
        self._apply_tab_order()
        self._fit_body_width()
        self._ensure_tail_rows_in_view()
        # Rotate rows finish their layout after this returns; one
        # queued pass catches Name / the note once the body height is
        # final (#4183 N1). The timer is parented to this dialog,
        # single-shot, and stopped in closeEvent so it cannot fire
        # after close into the next test.
        self._queue_ensure_tail_rows_in_view()


    def _queue_ensure_tail_rows_in_view(self) -> None:
        """Restart the parented single-shot tail-row timer (delay 0)."""
        timer = getattr(self, '_tail_rows_timer', None)
        if timer is None:
            return
        timer.stop()
        timer.start(0)

    def _ensure_tail_rows_in_view(self) -> None:
        """Keep Name and the note inside the scrolled viewport (#4183 N1).

        After a live typography grow, Move -> Rotate adds rows and can
        leave Name a few pixels past the viewport bottom, with the note
        overlapping OK / Cancel. Scroll those tail rows into view.
        No-op when the body is not scrolled, so a first-show open stays
        pixel-identical and the Rotate-first overflow stays out of
        scope (l39_155 FU-1).

        Auto-scroll to Name / the note only when focus is on Name, the
        note, or a field the switch hid (Distance). A visible body
        field (Faces) stays in view via ``_scroll_focused_into_view``
        after both the immediate and queued passes (#4187 F1).
        """
        # Guard a queued pass if the C++ dialog is already gone, or
        # the widget has been closed/hidden (timer is also stopped in
        # closeEvent and parented to self).
        try:
            if not self.isVisible():
                return
        except RuntimeError:
            return
        scroll = getattr(self, '_body_scroll', None)
        if scroll is None:
            return
        body = getattr(self, '_body', None)
        if body is not None and body.layout() is not None:
            body.layout().activate()
        viewport = scroll.viewport()
        if viewport is None:
            return
        if self._scroll_visible_body_focus():
            return
        bar = scroll.verticalScrollBar()
        margin = 2
        overflow = 0
        for name in ('_name', '_note'):
            widget = getattr(self, name, None)
            if widget is None or not widget.isVisible():
                continue
            scroll.ensureWidgetVisible(widget, margin, margin)
            mapped = widget.mapTo(viewport, widget.rect().topLeft())
            bottom = mapped.y() + widget.height()
            overflow = max(overflow, bottom + margin - viewport.height())
            if mapped.y() < margin:
                bar.setValue(max(0, bar.value() + mapped.y() - margin))
                mapped = widget.mapTo(viewport, widget.rect().topLeft())
                bottom = mapped.y() + widget.height()
                overflow = max(overflow, bottom + margin - viewport.height())
        if overflow > 0:
            bar.setValue(min(bar.maximum(), bar.value() + overflow))

    def _scroll_visible_body_focus(self) -> bool:
        """Keep a visible focused body field in view; skip Name/note jump.

        Returns True when ``_scroll_focused_into_view`` handled the
        pass, so the caller must not scroll to Name / the note.
        Mode radios are the switch itself: they still take the Name /
        note path so a click of Rotate keeps the tail in view. A field
        the switch hid (Distance) also keeps that path, using the
        pre-``setVisible`` snapshot from ``_sync_mode``.
        """
        body = getattr(self, '_body', None)
        name = getattr(self, '_name', None)
        note = getattr(self, '_note', None)
        mode_move = getattr(self, '_mode_move', None)
        mode_rotate = getattr(self, '_mode_rotate', None)

        def _field_for(widget):
            if widget is None:
                return None
            return self._body_field_for(widget)

        try:
            pre_field = _field_for(
                getattr(self, '_tail_focus_before_mode', None))
            if (pre_field is not None
                    and pre_field is not mode_move
                    and pre_field is not mode_rotate
                    and not pre_field.isVisible()):
                return False
            field = _field_for(self._focused_descendant())
            if (field is None or body is None or field is body
                    or field is name or field is note
                    or field is mode_move or field is mode_rotate):
                return False
            if not field.isVisible() or not body.isAncestorOf(field):
                return False
        except RuntimeError:
            return False
        self._scroll_focused_into_view(field)
        return True

    def _sync_axis(self) -> None:
        edge = self._checked_axis_kind() == AXIS_EDGE
        self._edge.setEnabled(edge)
        world = not edge
        for widget in (
                self._dir_x, self._dir_y, self._dir_z,
                self._origin_x, self._origin_y, self._origin_z):
            widget.setEnabled(world)
        self._refresh_caption()
        self._apply_tab_order()

    def _seed_rotate_from_faces(self) -> None:
        origin, letter = default_rotate_axis(
            self._part, self.checked_faces(), self._length_unit)
        self._seeding_origin = True
        try:
            self._origin_x.setText(_seed_number(origin[0]))
            self._origin_y.setText(_seed_number(origin[1]))
            self._origin_z.setText(_seed_number(origin[2]))
            self.set_direction(letter)
        finally:
            self._seeding_origin = False

    def _checked_direction(self) -> str:
        for button in (self._dir_x, self._dir_y, self._dir_z):
            if button.isChecked():
                letter = str(button.property('axisLetter') or '')
                if letter:
                    return letter
                return button.text().strip().upper()[:1] or 'X'
        return 'X'

    def _checked_axis_kind(self) -> str:
        if self._axis_edge.isChecked():
            kind = self._axis_edge.property('axisKind')
            return str(kind) if kind else AXIS_EDGE
        kind = self._axis_world.property('axisKind')
        return str(kind) if kind else AXIS_WORLD

    def _refresh_caption(self) -> None:
        spec = self.current_spec()
        text = caption_text(spec, part=self._part)
        self._schematic.setText(text)
        self._schematic.setToolTip(plain_tooltip(text))
        self._preview.set_mode(spec.mode)
        self._fit_caption()

    def _height_hint(self) -> int:
        # Widget sizeHint can stay at the previous font after a live
        # shrink (the offscreen plugin does not propagateSizeHints;
        # #4167 QA2 att2 landed at the 768 px _fit_caption cap). The
        # layout's sizeHint tracks this font. Prefer it when the widget
        # hint is still above the cap.
        hint = int(self.sizeHint().height())
        root = self.layout()
        if root is not None and hint > 768:
            layout_hint = int(root.sizeHint().height())
            if 0 < layout_hint < hint:
                hint = layout_hint
        return hint

    def _fit_caption(self) -> None:
        if hasattr(self, '_schematic'):
            self._fit_wrapped_label(self._schematic, 72)
        if hasattr(self, '_move_vs_offset'):
            self._fit_wrapped_label(self._move_vs_offset, 1)
        if hasattr(self, '_note'):
            self._note.setMinimumHeight(max(28, self._note.minimumHeight()))
        if getattr(self, '_body_scroll', None) is not None:
            return
        hint = self._height_hint()
        if hint > int(self.height()):
            self.resize(max(int(self.width()), 520), min(hint, 768))

    def _fit_wrapped_label(self, label, min_h: int) -> None:
        label.setWordWrap(True)
        width = max(int(label.width()), int(self.width()) - 28, 160)
        fm = label.fontMetrics()
        flags = int(Qt.TextFlag.TextWordWrap)
        rect = fm.boundingRect(0, 0, width, 8000, flags, label.text())
        needed = max(int(rect.height()) + 8, min_h)
        # heightForWidth can stick at a previous font after the label
        # was wrapped in a scroller; take it only when it matches this
        # font's boundingRect (a fresh 13 px open uses both equally).
        hfw = int(label.heightForWidth(width) or 0)
        if 0 < hfw <= needed + max(int(fm.lineSpacing()), 0):
            needed = max(needed, hfw)
        label.setMinimumHeight(needed)

    def _set_error(self, text: str) -> None:
        self._error = text or ''
        self._note.setText(self._error)
        self._note.setToolTip(plain_tooltip(self._error))
        self._paint_refusal()

    def _sync_validity(self) -> None:
        if not hasattr(self, '_ok'):
            return
        spec = self.current_spec()
        issue = validate_face_move(spec, part=self._part)
        self._ok.setEnabled(issue is None)
        if issue is None:
            if self._note_live or self._error:
                self._set_error('')
                self._note_live = False
            return
        if self._note_live:
            self._set_error(issue.message)

    def _focus_field(self, field: str) -> None:
        widget = {
            'faces': self._faces,
            'distance': self._distance,
            'angle': self._angle,
            'edge': self._edge,
            'origin_x': self._origin_x,
            'origin_y': self._origin_y,
            'origin_z': self._origin_z,
            'name': self._name,
        }.get(field)
        if widget is None:
            return
        widget.setFocus()
        if hasattr(widget, 'selectAll'):
            widget.selectAll()
        scroll = getattr(self, '_body_scroll', None)
        if scroll is not None:
            scroll.ensureWidgetVisible(widget)

    def _commit(self) -> bool:
        spec = self.current_spec()
        issue = validate_face_move(spec, part=self._part)
        if issue is not None:
            self._note_live = True
            self._set_error(issue.message)
            self._ok.setEnabled(False)
            self._focus_field(issue.field)
            return False
        pre = preflight_face_move(self._part, spec)
        if pre:
            self._note_live = True
            self._set_error(pre)
            self._ok.setEnabled(False)
            return False
        if self._window is not None and self._apply_edit is None:
            edit = apply_face_move_to_window(self._window, spec)
        else:
            source = self._base
            if self._window is not None:
                source = current_source(self._window) or source
            edit = apply_face_move(source, spec, part=self._part)
            if not isinstance(edit, Refusal) and callable(self._apply_edit):
                ok = self._apply_edit(edit)
                if ok is False:
                    self._note_live = True
                    self._set_error(str(edit.summary or UNCHANGED_FALLBACK))
                    return False
        if isinstance(edit, Refusal):
            self._note_live = True
            self._set_error(str(edit))
            self._ok.setEnabled(False)
            return False
        self._last_edit = edit
        self._committed = True
        self._note_live = False
        self._set_error('')
        return True

    def _apply_tab_order(self) -> None:
        chain = [self._mode_move, self._mode_rotate, self._faces]
        if self.current_mode() == MODE_MOVE:
            chain.append(self._distance)
        else:
            chain.extend([self._axis_edge, self._axis_world])
            if self._checked_axis_kind() == AXIS_EDGE:
                chain.append(self._edge)
            else:
                chain.extend([
                    self._dir_x, self._dir_y, self._dir_z,
                    self._origin_x, self._origin_y, self._origin_z,
                ])
            chain.append(self._angle)
        chain.extend([self._name, self._ok, self._cancel])
        for first, second in zip(chain, chain[1:]):
            self.setTabOrder(first, second)


def _seed_number(value: float) -> str:
    if abs(value - round(value)) < 1e-9:
        return str(int(round(value)))
    return f'{value:.12g}'


UNCHANGED_FALLBACK = 'Nothing was written.'


def open_face_moves_dialog(window, *, mode: str = MODE_MOVE,
                           exec_dialog: bool = True):
    """Palette entry: open Move / Rotate Face bound to ``window``."""
    reason = face_moves_disabled_reason(window)
    if reason:
        bar = getattr(window, '_statusbar', None)
        show = getattr(bar, 'show_error', None)
        if callable(show):
            show(reason)
        return None
    parent = None
    if _QT:
        from PyQt6.QtWidgets import QWidget
        if isinstance(window, QWidget):
            parent = window
    dialog = FaceMovesDialog(
        parent=parent,
        window=window,
        source=current_source(window) if window is not None else '',
        part=getattr(window, '_last_part', None) if window is not None else None,
        mode=mode,
    )
    if window is not None:
        window._face_moves_dialog = dialog
    if exec_dialog and _QT:
        dialog.exec()
    return dialog


__all__ = (
    'FaceMovePreview',
    'FaceMovesDialog',
    'open_face_moves_dialog',
)
