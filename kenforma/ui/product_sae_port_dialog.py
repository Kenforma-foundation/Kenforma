"""
kenforma.ui.product_sae_port_dialog
===================================
Ctrl+K SAE Port… property form.

Qt. Apply is one existing source-undo write plus one rebuild.
Official typography: FontChange then ``QTimer.singleShot(0, _fit_to_font)``;
a leftover pre-show note minimum is reset while the dialog is visible.
The face combo seeds from the live named-face selection. A refusal
note cannot push OK/Cancel off the screen.
"""

from __future__ import annotations

from typing import Callable, Optional

from kenforma.ui.picking import Refusal
from kenforma.ui.product_extrude_conditions import (
    current_source,
    document_length_unit,
)
from kenforma.ui.product_sae_port import (
    CENTER_TIP,
    DEFAULT_SPEC,
    DIRECTION_TIP,
    DIR_INTO_LABEL,
    DIR_UP_LABEL,
    PLANE_OFFSET,
    PLANE_TIP,
    PLANE_XY,
    TITLE_SAE_PORT,
    UNCHANGED,
    SaePortSpec,
    apply_sae_port,
    apply_sae_port_to_window,
    center_origin_name,
    default_offset,
    echo_number_text,
    field_length_unit,
    length_unit_label,
    list_named_faces,
    list_sae_spec_rows,
    parse_length_text,
    plain_error_text,
    port_fit_refusal,
    sae_port_disabled_reason,
    seed_center_xy,
    seed_face_identifier,
    spec_readout_text,
    validate_sae_port_input,
    BAD_CENTER,
    NEED_BOTH_CENTER,
)

try:
    from PyQt6.QtCore import Qt, QTimer, QEvent
    from PyQt6.QtGui import QColor, QKeyEvent, QPalette
    from PyQt6.QtWidgets import (
        QComboBox, QDialog, QDialogButtonBox, QFormLayout,
        QLabel, QLayout, QLineEdit, QScrollArea, QSizePolicy, QStyle,
        QStyleOptionComboBox, QVBoxLayout, QWidget,
    )
    _QT = True
except ImportError:                                # pragma: no cover
    Qt = QTimer = QColor = QKeyEvent = QPalette = QEvent = None  # type: ignore
    QComboBox = QDialog = QDialogButtonBox = QFormLayout = None  # type: ignore
    QLabel = QLayout = QLineEdit = QScrollArea = QSizePolicy = None  # type: ignore
    QStyle = QStyleOptionComboBox = QVBoxLayout = QWidget = None  # type: ignore
    _QT = False


GEO_DEBOUNCE_MS = 50
_DIALOG_MIN_WIDTH = 420
_NOTE_EMPTY_HEIGHT = 36
_QWIDGETSIZE_MAX = 16777215


def _shrinkable_combo(combo) -> None:
    combo.setSizeAdjustPolicy(
        QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
    combo.setMinimumContentsLength(8)
    combo.setSizePolicy(
        QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)


def _combo_edit_field_width(combo) -> int:
    if combo is None or not _QT:
        return 0
    opt = QStyleOptionComboBox()
    combo.initStyleOption(opt)
    return max(0, int(combo.style().subControlRect(
        QStyle.ComplexControl.CC_ComboBox, opt,
        QStyle.SubControl.SC_ComboBoxEditField, combo).width()))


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


class SaePortDialog(QDialog if _QT else object):
    """Entry plane, SAE spec, optional center, direction, and name."""

    def __init__(
        self,
        parent=None,
        *,
        source: str = '',
        part=None,
        window=None,
        apply_edit: Optional[Callable] = None,
        source_get: Optional[Callable[[], str]] = None,
        unit: str = '',
    ):
        if not _QT:                                # pragma: no cover
            raise ImportError('PyQt6 required')
        super().__init__(parent)
        self._restyling = False
        self._fitting = False
        self._fitting_note = False
        self._keeping_frame = False
        self._window = window
        self._part = part if part is not None else getattr(
            window, '_last_part', None)
        self._base = source if source else (
            current_source(window) if window is not None else '')
        self._apply_edit = apply_edit
        self._source_get = source_get
        self._unit = unit or document_length_unit(self._base, self._part)
        self._error = ''
        self._committed = False
        self._last_edit = None
        self._note_live = False
        self._echoing = False
        self._note_scroll = None
        self._body_scroll = None
        self._body = None
        self._cx_label = None
        self._cy_label = None
        self._readout = None
        self._home_13 = None
        self.setObjectName('saePortDialog')
        self.setModal(True)
        self.setWindowTitle(TITLE_SAE_PORT)
        self._build()
        self._seed()
        self._refresh_validity()

    @property
    def last_error(self) -> str:
        return self._error

    @property
    def committed(self) -> bool:
        return self._committed

    @property
    def last_edit(self):
        return self._last_edit

    def selected_face(self) -> str:
        data = self._plane.currentData()
        if data in (PLANE_XY, PLANE_OFFSET, None):
            return ''
        return str(data or '').strip()

    def selected_plane(self) -> str:
        data = self._plane.currentData()
        if data is None:
            return PLANE_OFFSET
        return str(data)

    def set_face(self, face: str) -> None:
        index = self._plane.findData(face)
        if index >= 0:
            self._plane.setCurrentIndex(index)

    def _apply_chrome(self) -> None:
        if self._restyling:
            return
        self._restyling = True
        try:
            c = _theme_colors()
            pal = self.palette()
            pal.setColor(QPalette.ColorRole.Window, QColor(c['bg']))
            pal.setColor(QPalette.ColorRole.WindowText, QColor(c['text']))
            pal.setColor(QPalette.ColorRole.Base, QColor(c['surface']))
            pal.setColor(QPalette.ColorRole.Text, QColor(c['text']))
            self.setPalette(pal)
            self.setAutoFillBackground(True)
            error = c['error']
            sheet = (
                f'QDialog#{self.objectName()} {{ background-color: {c["bg"]}; '
                f'color: {c["text"]}; }}QLabel {{ color: {c["text"]}; }}'
                f'QLabel#saePortNote {{ color: {error}; font-weight: 600; }}'
            )
            self.setStyleSheet(sheet)
        finally:
            self._restyling = False

    def changeEvent(self, event):  # noqa: N802
        super().changeEvent(event)
        if not _QT or event is None:
            return
        if event.type() == QEvent.Type.StyleChange:
            self._apply_chrome()
        elif event.type() == QEvent.Type.FontChange:
            QTimer.singleShot(0, self._fit_to_font)

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        self._fit_to_font()
        self._refresh_validity()

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        if self.isVisible() and not getattr(self, '_fitting', False):
            self._ensure_readout_height()
            self._ensure_note_height()

    def _fit_to_font(self) -> None:
        if not self.isVisible() or self._fitting:
            return
        self._fitting = True
        try:
            self._unscroll_body()
            self._clear_size_floors()
            form = getattr(self, '_form', None)
            if form is not None:
                form.setRowWrapPolicy(
                    QFormLayout.RowWrapPolicy.DontWrapRows)
                form.invalidate()
            root = self.layout()
            if root is not None:
                root.setSizeConstraint(
                    QLayout.SizeConstraint.SetDefaultConstraint)
                root.invalidate()
            self._reset_wrapped_label(self._note, _NOTE_EMPTY_HEIGHT)
            self._reset_wrapped_label(self._readout, 0)
            self._reset_wrapped_label(self._cx_label, 0)
            self._reset_wrapped_label(self._cy_label, 0)
            # Floor (and wrap if the combo cannot fit the cap) before
            # adjustSize so a 26 px / DPI 144 pass never lays out at
            # minWidth 564 on a 533 px screen.
            self._floor_spec_combo()
            cap_w, cap_h = self._available_client_size()
            start_w = min(_DIALOG_MIN_WIDTH, cap_w)
            self.resize(start_w, min(320, cap_h))
            if root is not None:
                root.activate()
            self.adjustSize()
            self._ensure_readout_height()
            self._ensure_note_height()
            # Shrink leftover 26 px height now that mins are this font.
            self.adjustSize()
            self._keep_frame_on_screen()
            self._refresh_scrolled_body_min()
            self._restore_collapsed_height()
            self._restore_home_13()
        finally:
            self._fitting = False
        form = getattr(self, '_form', None)
        if (form is not None and form.rowWrapPolicy()
                == QFormLayout.RowWrapPolicy.WrapAllRows):
            QTimer.singleShot(0, self._settle_wrapped_rows)

    def _settle_wrapped_rows(self) -> None:
        """After a wrapped fit, grow (or scroll) to the rows' real height.

        _restore_collapsed_height sizes from the unwrapped row stack while
        the re-parented rows are still hidden, so wrapped rows squeezed and
        the readout lay over Center X (26 px / DPI 120 box, 26 px / DPI
        144 DejaVu).
        """
        if (not self.isVisible() or self._fitting
                or getattr(self, '_body_scroll', None) is not None):
            return
        layout = self.layout()
        if layout is None:
            return
        layout.activate()
        _cap_w, cap_h = self._available_client_size()
        needed = max(int(self.minimumSizeHint().height()),
                     self._form_rows_height(int(self.width())))
        if needed > cap_h:
            self._scroll_body()
            self.resize(int(self.width()), cap_h)
            self._refresh_scrolled_body_min()
        elif needed > int(self.height()):
            self.resize(int(self.width()), needed)

    def _chrome_pixel_size(self) -> int:
        from PyQt6.QtWidgets import QApplication
        app = QApplication.instance()
        if app is None:
            return 0
        return int(app.font().pixelSize() or 0)

    def _restore_home_13(self) -> None:
        """13→26→13 must match the first 13 px open (Clear-dialog home)."""
        if self._chrome_pixel_size() != 13:
            return
        note = getattr(self, '_note', None)
        if note is not None and (note.text() or '').strip():
            return
        size = (int(self.width()), int(self.height()))
        home = getattr(self, '_home_13', None)
        if home is None:
            self._home_13 = size
            return
        if size != home:
            self.resize(home[0], home[1])

    def _clear_size_floors(self) -> None:
        self.setMinimumWidth(0)
        self.setMinimumHeight(0)
        self.setMaximumWidth(_QWIDGETSIZE_MAX)
        self.setMaximumHeight(_QWIDGETSIZE_MAX)
        for widget in self.findChildren(QWidget):
            if widget is self:
                continue
            widget.setMinimumWidth(0)
            widget.setMinimumHeight(0)
            widget.setMaximumWidth(_QWIDGETSIZE_MAX)
            widget.setMaximumHeight(_QWIDGETSIZE_MAX)
            widget.updateGeometry()

    def _reset_wrapped_label(self, label, empty_floor: int) -> None:
        if label is None:
            return
        label.setMaximumHeight(_QWIDGETSIZE_MAX)
        label.setMinimumHeight(0)
        if hasattr(label, 'setWordWrap'):
            label.setWordWrap(False)
            label.setWordWrap(True)
        if not (label.text() or '').strip():
            label.setMinimumHeight(empty_floor)
        label.updateGeometry()

    def _available_client_size(self) -> tuple[int, int]:
        screen = self.screen()
        if screen is None:
            return (_QWIDGETSIZE_MAX, _QWIDGETSIZE_MAX)
        available = screen.availableGeometry()
        chrome_h = 0
        chrome_w = 0
        if self.isVisible():
            frame = self.frameGeometry()
            chrome_h = max(0, frame.height() - self.height())
            chrome_w = max(0, frame.width() - self.width())
        return (
            max(1, available.width() - chrome_w),
            max(1, available.height() - chrome_h),
        )

    def _wrap_form_to_cap(self, cap_w: int) -> None:
        form = getattr(self, '_form', None)
        if form is None:
            return
        form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapAllRows)
        form.invalidate()
        combo = getattr(self, '_spec', None)
        if combo is not None:
            combo.setSizePolicy(
                QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            combo.setMinimumWidth(0)
        self.setMinimumWidth(min(int(self.minimumWidth() or 0) or cap_w,
                                 cap_w))
        layout = self.layout()
        if layout is not None:
            layout.invalidate()
            layout.activate()

    def _floor_spec_combo(self) -> None:
        combo = getattr(self, '_spec', None)
        if combo is None or combo.count() == 0:
            return
        fm = combo.fontMetrics()
        need = max(
            (int(fm.horizontalAdvance(combo.itemText(i)))
             for i in range(combo.count())),
            default=0)
        opt = QStyleOptionComboBox()
        combo.initStyleOption(opt)
        style = combo.style()
        arrow = int(style.subControlRect(
            QStyle.ComplexControl.CC_ComboBox, opt,
            QStyle.SubControl.SC_ComboBoxArrow, combo).width())
        frame = int(style.pixelMetric(
            QStyle.PixelMetric.PM_ComboBoxFrameWidth, opt, combo))
        combo_h = max(int(fm.height()) + 8, int(combo.sizeHint().height()))
        floor = need + max(arrow, combo_h) + 2 * max(frame, 1) + 12
        combo.setSizeAdjustPolicy(
            QComboBox.SizeAdjustPolicy.AdjustToContents)
        combo.setMinimumContentsLength(0)
        combo.setSizePolicy(
            QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Fixed)
        dialog_floor = max(_DIALOG_MIN_WIDTH, floor + 180,
                           self._unwrapped_row_width(floor))
        cap_w, _cap_h = self._available_client_size()
        if dialog_floor > cap_w:
            # 26 px / DPI 144: floor is ~564 on a 533 px cap. Wrap the
            # form so Spec sits above the combo, then clamp minWidth.
            combo.setMinimumWidth(min(floor, cap_w))
            combo.updateGeometry()
            self._wrap_form_to_cap(cap_w)
            return
        combo.setMinimumWidth(floor)
        combo.updateGeometry()
        self.setMinimumWidth(dialog_floor)

    def _unwrapped_row_width(self, field_floor: int) -> int:
        """Dialog width an unwrapped form needs for the Spec row.

        QFormLayout lays the label column out at the widest label's
        sizeHint, not its minimum, so a floor of ``floor + 180`` let the
        26 px / DPI 96 combo run past the right edge (#4198 UXC MED).
        """
        form = getattr(self, '_form', None)
        if form is None:
            return 0
        label_w = 0
        for row in range(form.rowCount()):
            item = form.itemAt(row, QFormLayout.ItemRole.LabelRole)
            widget = None if item is None else item.widget()
            if widget is not None:
                label_w = max(label_w, int(widget.sizeHint().width()))
        spacing = max(int(form.horizontalSpacing()), 0)
        margins = 0
        for layout in (self.layout(), form):
            if layout is not None:
                left, _top, right, _bottom = layout.getContentsMargins()
                margins += int(left) + int(right)
        return label_w + spacing + int(field_floor) + margins

    def _row_stack_height(self) -> int:
        """Lower bound so a second FontChange cannot collapse to ~63 px.

        Counts every form row's field (or spanning widget) plus the note,
        read from the form itself, so a new row cannot be left out of the
        bound (#4239 UI LOW: the hard-coded widget list).
        """
        widgets = self._stack_widgets()
        total = 0
        for widget in widgets:
            hint = max(int(widget.sizeHint().height()),
                       int(widget.minimumHeight()),
                       int(widget.fontMetrics().height()) + 6)
            total += hint
        buttons = self._button_box()
        if buttons is not None:
            total += max(int(buttons.sizeHint().height()), 32)
        root = self.layout()
        if root is not None:
            margins = root.contentsMargins()
            total += int(margins.top()) + int(margins.bottom())
            total += int(root.spacing()) * len(widgets)
        else:
            total += 20 + 64
        return total

    def _stack_widgets(self) -> list:
        """Each form row's field or spanning widget, then the note."""
        widgets = []
        form = getattr(self, '_form', None)
        if form is not None:
            for row in range(form.rowCount()):
                for role in (QFormLayout.ItemRole.FieldRole,
                             QFormLayout.ItemRole.SpanningRole):
                    item = form.itemAt(row, role)
                    widget = None if item is None else item.widget()
                    if widget is not None and widget not in widgets:
                        widgets.append(widget)
        note = getattr(self, '_note', None)
        if note is not None:
            widgets.append(note)
        return widgets

    def _restore_collapsed_height(self) -> None:
        """A second FontChange must not leave the form at ~63 px."""
        if int(self.height()) >= 160:
            return
        cap_w, cap_h = self._available_client_size()
        layout = self.layout()
        needed = int(self.minimumSizeHint().height())
        if layout is not None:
            needed = max(needed, int(layout.totalMinimumSize().height()))
        needed = max(needed, self._row_stack_height(), 160)
        target = min(needed, cap_h)
        if int(self.height()) < target:
            if layout is not None:
                layout.setSizeConstraint(
                    QLayout.SizeConstraint.SetNoConstraint)
            self.resize(min(int(self.width()), cap_w), target)
            if needed > cap_h:
                self._scroll_body()
                self._refresh_scrolled_body_min()

    def _content_width(self) -> int:
        margins = 20
        form = getattr(self, '_form', None)
        if form is not None:
            left, _top, right, _bottom = form.getContentsMargins()
            margins = max(margins, left + right + 20)
        return max(int(self.width()) - margins, 1)

    def _ensure_readout_height(self) -> None:
        readout = getattr(self, '_readout', None)
        if readout is None:
            return
        readout.setMaximumHeight(_QWIDGETSIZE_MAX)
        if not (readout.text() or '').strip():
            readout.setMinimumHeight(0)
            return
        readout.setWordWrap(True)
        layout = self.layout()
        if layout is not None:
            layout.activate()
        # Never lock heightForWidth against a leftover squeezed column
        # (97 px at 26 px / DPI 144 made hfw ~455 and survived 13 px).
        width = max(readout.width(), self._content_width(), 1)
        if width < 80:
            return
        readout.resize(width, max(int(readout.height()), 1))
        needed = readout.heightForWidth(width)
        if needed > 0:
            readout.setMinimumHeight(needed)
            readout.resize(width, needed)
            readout.updateGeometry()
            if layout is not None:
                layout.activate()

    def _keep_frame_on_screen(self) -> None:
        """Cap to availableGeometry. Overflowing body (form + note +
        readout) sits in a scroll area so labels are never clamped.
        """
        if getattr(self, '_keeping_frame', False):
            return
        screen = self.screen()
        if screen is None:
            return
        self._keeping_frame = True
        try:
            available = screen.availableGeometry()
            chrome_h = 0
            chrome_w = 0
            if self.isVisible():
                frame = self.frameGeometry()
                chrome_h = max(0, frame.height() - self.height())
                chrome_w = max(0, frame.width() - self.width())
            cap_h = max(1, available.height() - chrome_h)
            cap_w = max(1, available.width() - chrome_w)
            layout = self.layout()
            new_w, new_h = int(self.width()), int(self.height())
            if new_w > cap_w:
                new_w = cap_w
            min_w = int(self.minimumWidth() or 0)
            # Wrap first so minimumSizeHint is the wrapped form, not a
            # collapsed 63 px layout of an unsatisfiable 564 px minWidth.
            if min_w > cap_w:
                self._wrap_form_to_cap(cap_w)
            needed = int(self.minimumSizeHint().height())
            if layout is not None:
                needed = max(needed, int(layout.totalMinimumSize().height()))
                needed = max(needed, self._form_rows_height(new_w))
            overflow = self.height() > cap_h or needed > cap_h
            if overflow:
                self._scroll_body()
                new_h = min(max(int(self.height()), needed), cap_h)
            else:
                new_h = max(int(self.height()), needed)
            if new_h > cap_h:
                new_h = cap_h
            if (new_w, new_h) != (int(self.width()), int(self.height())):
                if layout is not None:
                    layout.setSizeConstraint(
                        QLayout.SizeConstraint.SetNoConstraint)
                self.setMinimumWidth(min(self.minimumWidth(), cap_w) or 0)
                self.setMaximumWidth(cap_w)
                self.resize(new_w, new_h)
            self._refresh_scrolled_body_min()
            frame = self.frameGeometry()
            dx = min(0, available.right() - frame.right())
            dy = min(0, available.bottom() - frame.bottom())
            dx = max(dx, available.left() - frame.left())
            dy = max(dy, available.top() - frame.top())
            if dx or dy:
                self.move(self.x() + dx, self.y() + dy)
        finally:
            self._keeping_frame = False

    def _form_rows_height(self, width: int) -> int:
        """Root height at which no form row is squeezed below its hint.

        Wrapped labels report a tiny minimumHeight, so a frame sized from
        minimumSizeHint let QFormLayout squeeze rows and lay the readout
        over the Center X row (#4198 UXC MED, 14 pt / DPI 144).
        """
        layout = self.layout()
        if layout is None or getattr(self, '_body_scroll', None) is not None:
            return 0
        if not layout.hasHeightForWidth():
            return int(layout.sizeHint().height())
        return int(layout.totalHeightForWidth(max(int(width), 1)))

    def _button_box(self):
        box = getattr(self, '_ok', None)
        if box is not None:
            parent = box.parentWidget()
            if parent is not None:
                return parent
        found = self.findChildren(QDialogButtonBox)
        return found[0] if found else None

    def _scroll_body(self) -> None:
        if getattr(self, '_body_scroll', None) is not None or not _QT:
            return
        buttons = self._button_box()
        root = self.layout()
        if buttons is None or root is None:
            return
        body = QWidget(self)
        body.setObjectName('saePortDialogBody')
        body_layout = QVBoxLayout(body)
        body_layout.setContentsMargins(0, 0, 0, 0)
        body_layout.setSpacing(root.spacing())
        packed = []
        while root.count():
            packed.append(root.takeAt(0))
        for item in packed:
            widget = item.widget()
            if widget is buttons:
                continue
            if widget is not None:
                body_layout.addWidget(widget)
            else:
                child = item.layout()
                if child is not None:
                    body_layout.addLayout(child)
        scroll = QScrollArea(self)
        scroll.setObjectName('saePortBodyScroll')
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
        body_layout.activate()
        need = body_layout.totalMinimumSize()
        body.setMinimumSize(need)
        scroll.setWidget(body)
        root.addWidget(scroll, 1)
        root.addWidget(buttons)
        self._body_scroll = scroll
        self._body = body
        self._note_scroll = scroll
        self._refresh_scrolled_body_min()

    def _refresh_scrolled_body_min(self) -> None:
        body = getattr(self, '_body', None)
        if body is None:
            return
        body_layout = body.layout()
        if body_layout is None:
            return
        body_layout.activate()
        need = body_layout.totalMinimumSize()
        body.setMinimumSize(need)

    def _unscroll_body(self) -> None:
        scroll = getattr(self, '_body_scroll', None)
        if scroll is None:
            return
        root = self.layout()
        body = getattr(self, '_body', None)
        buttons = self._button_box()
        if root is None or body is None:
            return
        body_layout = body.layout()
        while root.count():
            root.takeAt(0)
        packed = []
        if body_layout is not None:
            while body_layout.count():
                packed.append(body_layout.takeAt(0))
        for item in packed:
            widget = item.widget()
            if widget is not None:
                widget.setParent(self)
                widget.setMinimumWidth(0)
                widget.setMinimumHeight(0)
                widget.setMaximumWidth(_QWIDGETSIZE_MAX)
                widget.setMaximumHeight(_QWIDGETSIZE_MAX)
                widget.updateGeometry()
                root.addWidget(widget)
            else:
                child = item.layout()
                if child is not None:
                    root.addLayout(child)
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
        self._note_scroll = None
        self.setMaximumHeight(_QWIDGETSIZE_MAX)
        self.setMaximumWidth(_QWIDGETSIZE_MAX)
        root.setSizeConstraint(QLayout.SizeConstraint.SetDefaultConstraint)

    def _ensure_note_height(self) -> None:
        if not self.isVisible() or self._fitting_note:
            return
        if getattr(self, '_keeping_frame', False):
            return
        self._fitting_note = True
        try:
            note = getattr(self, '_note', None)
            if note is None:
                return
            note.setMaximumHeight(_QWIDGETSIZE_MAX)
            if not note.text():
                note.setMinimumHeight(_NOTE_EMPTY_HEIGHT)
                return
            layout = self.layout()
            if layout is not None:
                layout.activate()
            width = max(note.width(), 1)
            needed = note.heightForWidth(width)
            if needed > 0:
                note.setMinimumHeight(needed)
            if layout is not None:
                layout.activate()
            if getattr(self, '_fitting', False):
                return
            hint = self.minimumSizeHint()
            target_h = max(self.height(), hint.height())
            if note.height() < max(note.minimumHeight(), needed):
                target_h = max(
                    target_h,
                    self.height() + (
                        max(note.minimumHeight(), needed) - note.height()))
            if self.height() < target_h:
                self.resize(max(self.width(), hint.width()), target_h)
        finally:
            self._fitting_note = False
        if not getattr(self, '_fitting', False):
            self._keep_frame_on_screen()

    def _build(self) -> None:
        self._apply_chrome()
        root = QVBoxLayout(self)
        root.setContentsMargins(10, 10, 10, 10)
        root.setSpacing(8)
        form = QFormLayout()
        form.setFieldGrowthPolicy(
            QFormLayout.FieldGrowthPolicy.ExpandingFieldsGrow)

        self._form = form
        self._plane = QComboBox()
        self._plane.setObjectName('saePortPlane')
        self._plane.setAccessibleName('Entry plane')
        self._plane.setToolTip(PLANE_TIP)
        _shrinkable_combo(self._plane)
        unit = self._unit
        field_unit = field_length_unit(unit)
        offset = default_offset(unit)
        for ident in list_named_faces(self._part):
            self._plane.addItem(ident, ident)
        self._plane.addItem('XY plane', PLANE_XY)
        self._plane.addItem(
            f'Offset XY ({offset:g} {field_unit})', PLANE_OFFSET)
        plane_label = QLabel('&Entry plane')
        plane_label.setBuddy(self._plane)
        plane_label.setToolTip(PLANE_TIP)
        plane_label.setWordWrap(True)
        form.addRow(plane_label, self._plane)

        self._spec = QComboBox()
        self._spec.setObjectName('saePortSpec')
        self._spec.setAccessibleName('Spec')
        for ident, label in list_sae_spec_rows():
            self._spec.addItem(label, ident)
        self._floor_spec_combo()
        spec_label = QLabel('&Spec')
        spec_label.setBuddy(self._spec)
        spec_label.setWordWrap(True)
        form.addRow(spec_label, self._spec)

        self._readout = QLabel('')
        self._readout.setObjectName('saePortReadout')
        self._readout.setWordWrap(True)
        self._readout.setMaximumHeight(_QWIDGETSIZE_MAX)
        self._readout.setSizePolicy(
            QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Minimum)
        self._readout.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
            | Qt.TextInteractionFlag.TextSelectableByKeyboard)
        form.addRow(self._readout)

        self._center_x = QLineEdit()
        self._center_x.setObjectName('saePortCenterX')
        self._center_y = QLineEdit()
        self._center_y.setObjectName('saePortCenterY')
        self._center_x.setToolTip(CENTER_TIP)
        self._center_y.setToolTip(CENTER_TIP)
        self._cx_label = QLabel(f'Center &X ({field_unit})')
        self._cx_label.setBuddy(self._center_x)
        self._cy_label = QLabel(f'Center &Y ({field_unit})')
        self._cy_label.setBuddy(self._center_y)
        self._cx_label.setToolTip(CENTER_TIP)
        self._cy_label.setToolTip(CENTER_TIP)
        self._cx_label.setWordWrap(True)
        self._cy_label.setWordWrap(True)
        form.addRow(self._cx_label, self._center_x)
        form.addRow(self._cy_label, self._center_y)

        self._direction = QComboBox()
        self._direction.setObjectName('saePortDirection')
        self._direction.setAccessibleName('Direction')
        self._direction.setToolTip(DIRECTION_TIP)
        _shrinkable_combo(self._direction)
        self._direction.addItem(DIR_INTO_LABEL, '')
        self._direction.addItem(DIR_UP_LABEL, '+Z')
        dir_label = QLabel('&Direction')
        dir_label.setBuddy(self._direction)
        dir_label.setToolTip(DIRECTION_TIP)
        dir_label.setWordWrap(True)
        form.addRow(dir_label, self._direction)

        self._name = QLineEdit()
        self._name.setObjectName('saePortName')
        self._name.setAccessibleName('Name')
        self._name.setPlaceholderText('Optional')
        name_label = QLabel('&Name')
        name_label.setBuddy(self._name)
        name_label.setWordWrap(True)
        form.addRow(name_label, self._name)
        root.addLayout(form)

        self._note = QLabel('')
        self._note.setObjectName('saePortNote')
        self._note.setWordWrap(True)
        self._note.setMinimumHeight(_NOTE_EMPTY_HEIGHT)
        self._note.setMaximumHeight(_QWIDGETSIZE_MAX)
        self._note.setSizePolicy(
            QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Minimum)
        self._note.setAccessibleName('SAE Port status')
        self._note.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
            | Qt.TextInteractionFlag.TextSelectableByKeyboard)
        root.addWidget(self._note)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok
            | QDialogButtonBox.StandardButton.Cancel)
        self._ok = buttons.button(QDialogButtonBox.StandardButton.Ok)
        self._cancel = buttons.button(QDialogButtonBox.StandardButton.Cancel)
        self._ok.setObjectName('saePortOk')
        self._cancel.setObjectName('saePortCancel')
        self._ok.setDefault(True)
        self._ok.setToolTip('Write one part.sae_port call and rebuild.')
        self._cancel.setToolTip('Close without writing source or rebuilding.')
        self._ok.clicked.connect(self.accept)
        self._cancel.clicked.connect(self.reject)
        root.addWidget(buttons)

        self._plane.currentIndexChanged.connect(self._on_plane_changed)
        self._spec.currentIndexChanged.connect(self._on_spec_changed)
        self._center_x.textChanged.connect(self._on_center_changed)
        self._center_y.textChanged.connect(self._on_center_changed)
        self._direction.currentIndexChanged.connect(self._on_changed)
        self._name.textChanged.connect(self._on_changed)
        self.resize(_DIALOG_MIN_WIDTH, 320)

    def _seed(self) -> None:
        spec_idx = self._spec.findData(DEFAULT_SPEC)
        if spec_idx >= 0:
            self._spec.setCurrentIndex(spec_idx)
        face = seed_face_identifier(self._part, self._window)
        if face:
            idx = self._plane.findData(face)
            if idx >= 0:
                self._plane.setCurrentIndex(idx)
        else:
            idx = self._plane.findData(PLANE_OFFSET)
            if idx >= 0:
                self._plane.setCurrentIndex(idx)
        self._update_center_labels()
        self._apply_center_seed()
        self._refresh_readout()

    def _on_changed(self, *_args) -> None:
        if self._echoing:
            return
        self._refresh_validity()

    def _on_plane_changed(self, *_args) -> None:
        if self._echoing:
            return
        self._update_center_labels()
        self._apply_center_seed()
        self._refresh_validity()

    def _on_spec_changed(self, *_args) -> None:
        if self._echoing:
            return
        self._refresh_readout()
        self._ensure_readout_height()
        self._refresh_validity()

    def _update_center_labels(self) -> None:
        origin = center_origin_name(self.selected_plane())
        unit = field_length_unit(self._unit)
        if self._cx_label is not None:
            self._cx_label.setText(f'Center &X ({unit}, {origin})')
        if self._cy_label is not None:
            self._cy_label.setText(f'Center &Y ({unit}, {origin})')
        name = f'Center X ({unit}, {origin})'
        self._center_x.setAccessibleName(name)
        self._center_y.setAccessibleName(
            f'Center Y ({unit}, {origin})')

    def _apply_center_seed(self) -> None:
        x, y = seed_center_xy(
            self._part, self.selected_plane(),
            window=self._window, length_unit=self._unit)
        self._echoing = True
        try:
            self._center_x.setText(f'{x:g}')
            self._center_y.setText(f'{y:g}')
        finally:
            self._echoing = False

    def _refresh_readout(self) -> None:
        if self._readout is None:
            return
        spec_name = self._spec.currentData() or DEFAULT_SPEC
        self._readout.setText(spec_readout_text(str(spec_name), self._unit))
        if self.isVisible():
            self._ensure_readout_height()

    def _on_center_changed(self, *_args) -> None:
        if self._echoing:
            return
        self._echo_center()
        self._refresh_validity()

    def _echo_center(self) -> None:
        for field in (self._center_x, self._center_y):
            raw = field.text()
            stripped = echo_number_text(raw)
            if raw == stripped:
                continue
            self._echoing = True
            try:
                field.setText(stripped)
            finally:
                self._echoing = False

    def _collect(self):
        plane = self.selected_plane()
        spec_name = self._spec.currentData() or DEFAULT_SPEC
        unit = self._unit
        cx_text = self._center_x.text()
        cy_text = self._center_y.text()
        unit_label = length_unit_label(unit)
        cx, cx_err = parse_length_text(
            cx_text,
            bad_message=BAD_CENTER.format(axis='X', length_unit=unit_label))
        cy, cy_err = parse_length_text(
            cy_text,
            bad_message=BAD_CENTER.format(axis='Y', length_unit=unit_label))
        if cx_err:
            return None, cx_err, 'center_x'
        if cy_err:
            return None, cy_err, 'center_y'
        if (cx is None) != (cy is None):
            return None, NEED_BOTH_CENTER, 'center'
        direction = self._direction.currentData()
        if direction is None:
            direction = ''
        spec = SaePortSpec(
            plane=plane,
            offset=default_offset(unit),
            center_x=cx,
            center_y=cy,
            spec=str(spec_name),
            direction=str(direction or ''),
            name=self._name.text().strip(),
            length_unit=unit,
        )
        refused = validate_sae_port_input(
            spec, part=self._part, source=self._base)
        if refused is not None:
            return None, str(refused), 'spec'
        fit = port_fit_refusal(spec, part=self._part)
        if fit:
            return None, fit, 'fit'
        return spec, '', ''

    def _refresh_validity(self) -> None:
        spec, error, _field = self._collect()
        ok = not error and spec is not None
        if getattr(self, '_ok', None) is not None:
            self._ok.setEnabled(ok)
        if error:
            self.set_status(error)
        elif self._note_live or self._error:
            self.set_status('')
            self._note_live = False

    def set_status(self, text: str) -> None:
        self._error = plain_error_text(text) if text else ''
        if text and not self._error:
            self._error = str(text).strip()
        self._note_live = bool(self._error)
        if getattr(self, '_note', None) is not None:
            self._note.setText(self._error)
            self._note.setToolTip(self._error)
            self._note.setAccessibleDescription(self._error)
            if self.isVisible():
                self._ensure_note_height()

    def commit(self) -> bool:
        spec, error, _field = self._collect()
        if error or spec is None:
            self.set_status(error or UNCHANGED)
            if getattr(self, '_ok', None) is not None:
                self._ok.setEnabled(False)
            return False
        if self._window is not None and self._apply_edit is None:
            edit = apply_sae_port_to_window(
                self._window, spec, geometry=False)
        else:
            live = self._base
            if callable(self._source_get):
                live = str(self._source_get() or live)
            edit = apply_sae_port(
                live, spec, part=self._part, geometry=False)
            if not isinstance(edit, Refusal) and callable(self._apply_edit):
                ok = self._apply_edit(edit)
                if ok is False:
                    self.set_status(UNCHANGED)
                    return False
        if isinstance(edit, Refusal):
            self.set_status(str(edit))
            if getattr(self, '_ok', None) is not None:
                self._ok.setEnabled(False)
            return False
        self._last_edit = edit
        self._committed = True
        self.set_status('')
        return True

    def accept(self) -> None:
        if not self.commit():
            return
        super().accept()

    def reject(self) -> None:
        self._committed = False
        self._last_edit = None
        super().reject()

    def keyPressEvent(self, event: QKeyEvent):  # noqa: N802
        if event.key() == Qt.Key.Key_Escape:
            self.reject()
            event.accept()
            return
        super().keyPressEvent(event)


def open_sae_port_dialog(window, *, exec_dialog: bool = True):
    reason = sae_port_disabled_reason(window)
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
    dialog = SaePortDialog(
        parent=parent,
        window=window,
        source=current_source(window),
        part=getattr(window, '_last_part', None),
    )
    if window is not None:
        window._sae_port_dialog = dialog
    if exec_dialog and _QT:
        dialog.exec()
    return dialog
