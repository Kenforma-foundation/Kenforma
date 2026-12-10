"""
kenforma.ui.product_sketch_picture_dialog
=========================================
Ctrl+K Sketch Picture… form on :class:`ClearDialogBase`.

Five form rows: Image (path + browse), Width, Angle, Origin (X, Y) and
Transparency. The first picked sketch point fills the origin; more picks
are named as not used. Plain checks run on every keystroke and the
kernel's own image reader checks the file (once per new spec), so OK
stays off with a plain reason until the picture would load. A dashed
ghost rides the sketch overlay's preview layer and is cleared on close.
The note sits in a scroll area so OK / Cancel stay on screen while the
note keeps heightForWidth. The reference-only honesty line is a short
pin above OK / Cancel, outside the scroller. Field floors are the sample
/ placeholder advance only: typed text scrolls inside the field. OK is
the only write (one undo step); Cancel / Esc write nothing.
"""

from __future__ import annotations

import math
from pathlib import Path

from PyQt6.QtCore import QEvent, QRect, QSize, Qt
from PyQt6.QtGui import QFontMetrics, QFontMetricsF
from PyQt6.QtWidgets import (
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSizePolicy,
    QStyle,
)

from kenforma.ui.picking import Refusal
from kenforma.ui.product_clear_dialog_base import (
    ClearDialogBase,
    dialog_parent,
    open_clear_dialog,
)
from kenforma.ui.product_conic import format_length, unit_label
from kenforma.ui.product_sketch_picture import (
    BROWSE_TOOLTIP,
    IMAGE_FILTER,
    IMAGE_SAMPLE,
    NOT_CHANGED,
    NUMBER_SAMPLE,
    OBJECT_NAME,
    OK_TOOLTIP,
    REFERENCE_ONLY,
    TITLE_SKETCH_PICTURE,
    apply_sketch_picture_to_window,
    check_picture,
    default_width,
    design_root,
    file_identity,
    inspect_image,
    place_picture,
    ready_note,
    resolve_image_path,
    seed_origin,
    sketch_picture_disabled_reason,
    validate_sketch_picture,
    window_unit,
)
from kenforma.ui.product_surface_extend_dialog import SurfaceExtendDialog

MIN_WIDTH_13PX = 380


def _edit_chrome(edit) -> int:
    """Frame + text margins so a QLineEdit can show its contents."""
    tm = edit.textMargins()
    cm = edit.contentsMargins()
    frame = int(edit.style().pixelMetric(QStyle.PixelMetric.PM_DefaultFrameWidth, None, edit))
    return (
        int(tm.left())
        + int(tm.right())
        + int(cm.left())
        + int(cm.right())
        + 2 * frame
        + max(8, edit.fontMetrics().height() // 3)
    )


def _text_floor(widget, sample: str) -> int:
    """``ceil(QFontMetricsF.horizontalAdvance(max(sample, placeholder)))`` + chrome.

    Typed text is not in the floor: long values scroll inside the field
    and must not grow the dialog.
    """
    placeholder = str(getattr(widget, "placeholderText", lambda: "")() or "")
    fm = QFontMetricsF(widget.font())
    advance = max((fm.horizontalAdvance(c) for c in (sample, placeholder) if c), default=0)
    return math.ceil(advance) + _edit_chrome(widget) + 2


class _FlooredEdit(QLineEdit):
    """A field whose floor is the sample / placeholder, not the typed text."""

    def __init__(self, sample: str, parent=None):
        super().__init__(parent)
        self._sample = sample
        self.setMinimumWidth(self._floor())

    def _floor(self) -> int:
        return _text_floor(self, self._sample)

    def _refloor(self) -> None:
        try:
            self.setMinimumWidth(self._floor())
        except RuntimeError:
            return

    def sizeHint(self):  # noqa: N802
        base = super().sizeHint()
        return QSize(self._floor(), base.height())

    def minimumSizeHint(self):  # noqa: N802
        base = super().minimumSizeHint()
        return QSize(self._floor(), base.height())

    def changeEvent(self, event) -> None:  # noqa: N802
        super().changeEvent(event)
        if event is None or event.type() != QEvent.Type.FontChange:
            return
        self._refloor()


def _field(widget, accessible: str):
    widget.setAccessibleName(accessible)
    widget.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
    return widget


def _caption(text: str, buddy=None) -> QLabel:
    """One-line form caption: wrap off, min width from the float advance."""
    lab = QLabel(text)
    if buddy is not None:
        lab.setBuddy(buddy)
    lab.setWordWrap(False)
    lab.setSizePolicy(QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Fixed)
    shown = text.replace("&", "")
    lab.setMinimumWidth(math.ceil(QFontMetricsF(lab.font()).horizontalAdvance(shown)) + 4)
    return lab


def _row(*widgets, stretch=()):
    row = QHBoxLayout()
    row.setContentsMargins(0, 0, 0, 0)
    for i, widget in enumerate(widgets):
        row.addWidget(widget, 1 if i in stretch else 0)
    return row


class SketchPictureDialog(ClearDialogBase):
    """One ``sk.picture(...)`` line. Create only."""

    _keep_bottom_edge = SurfaceExtendDialog._keep_bottom_edge
    _clamp_frame_to_available = SurfaceExtendDialog._clamp_frame_to_available

    def __init__(self, parent=None, *, window):
        super().__init__(parent)
        self._window = window
        self._unit = window_unit(window)
        self._root_dir = design_root(window)
        self._kernel: dict = {}
        self._loading = False
        seed, extra = seed_origin(window)
        self._seed = seed
        self._extra_picks = bool(extra)
        self.setObjectName(OBJECT_NAME)
        self.setWindowTitle(TITLE_SKETCH_PICTURE.rstrip("\u2026"))
        root, form = self._root_layout(), QFormLayout()
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.ExpandingFieldsGrow)
        form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.DontWrapRows)
        unit = unit_label(self._unit)

        self._image = _field(_FlooredEdit(IMAGE_SAMPLE), "Image")
        self._browse = QPushButton("\u2026")
        self._browse.setObjectName(OBJECT_NAME + "Browse")
        self._browse.setAccessibleName("Browse for a picture")
        self._browse.setToolTip(BROWSE_TOOLTIP)
        self._browse.setAutoDefault(False)
        self._browse.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self._size_browse()
        image_label = _caption("&Image", self._image)
        form.addRow(image_label, _row(self._image, self._browse, stretch=(0,)))

        self._width = _field(_FlooredEdit(NUMBER_SAMPLE), "Width")
        self._width_unit = _caption(unit)
        width_label = _caption("&Width", self._width)
        form.addRow(width_label, _row(self._width, self._width_unit, stretch=(0,)))

        self._angle = _field(_FlooredEdit(NUMBER_SAMPLE), "Angle")
        self._angle_unit = _caption("\u00b0")
        angle_label = _caption("&Angle", self._angle)
        form.addRow(angle_label, _row(self._angle, self._angle_unit, stretch=(0,)))

        self._origin_x = _field(_FlooredEdit(NUMBER_SAMPLE), "Origin X")
        self._origin_y = _field(_FlooredEdit(NUMBER_SAMPLE), "Origin Y")
        origin_label = _caption("Ori&gin", self._origin_x)
        self._origin_unit = _caption(unit)
        form.addRow(
            origin_label, _row(self._origin_x, self._origin_y, self._origin_unit, stretch=(0, 1))
        )

        self._alpha = _field(_FlooredEdit(NUMBER_SAMPLE), "Transparency")
        self._alpha_unit = _caption("%")
        alpha_label = _caption("&Transparency", self._alpha)
        form.addRow(alpha_label, _row(self._alpha, self._alpha_unit, stretch=(0,)))

        for widget, key in (
            (self._image, "Image"),
            (self._width, "Width"),
            (self._angle, "Angle"),
            (self._origin_x, "OriginX"),
            (self._origin_y, "OriginY"),
            (self._alpha, "Alpha"),
            (self._browse, "Browse"),
        ):
            widget.setObjectName(OBJECT_NAME + key)
        self._captions = (
            image_label,
            width_label,
            angle_label,
            origin_label,
            alpha_label,
            self._width_unit,
            self._angle_unit,
            self._origin_unit,
            self._alpha_unit,
        )
        self._form = form
        root.addLayout(form)

        self._install_note(
            root,
            name=OBJECT_NAME + "Note",
            accessible=TITLE_SKETCH_PICTURE.rstrip("\u2026") + " status",
            scroll=True,
            selectable=True,
        )
        self._note.setTextFormat(Qt.TextFormat.PlainText)
        self._install_buttons(root, ok_tooltip=OK_TOOLTIP)
        self._install_honesty(root)

        self._loading = True
        try:
            ox, oy = seed.uv if seed is not None else (0.0, 0.0)
            self._origin_x.setText(format_length(ox, self._unit))
            self._origin_y.setText(format_length(oy, self._unit))
            self._width.setText(self._exact_default_width())
            self._angle.setText("")
            self._alpha.setText("")
            self._image.setText("")
        finally:
            self._loading = False
        for edit in (
            self._image,
            self._width,
            self._angle,
            self._origin_x,
            self._origin_y,
            self._alpha,
        ):
            edit.textChanged.connect(self._refresh_validity)
        self._browse.clicked.connect(self._choose)
        self._remember_empty_min_height()
        self._apply_chrome()
        self._floor_fields()
        self._unbreak_row_labels()
        self._refresh_validity()
        self.resize(MIN_WIDTH_13PX, max(1, int(self.minimumSizeHint().height())))
        self._apply_sample_width()

    def _exact_default_width(self) -> str:
        value = default_width(self._unit)
        if float(value).is_integer():
            return str(int(value))
        return repr(float(value))

    def _body_fields(self) -> tuple:
        return (self._image, self._width, self._angle, self._origin_x, self._origin_y, self._alpha)

    def _full_row_fields(self) -> tuple:
        return (self._image,)

    def _choose(self) -> None:
        start = str(self._root_dir.resolve()) if self._root_dir else ""
        path, _filt = QFileDialog.getOpenFileName(self, "Choose a picture", start, IMAGE_FILTER)
        if path:
            stored, _disk, _out, _note = resolve_image_path(path, self._root_dir)
            self._image.setText(stored or path)

    def _fit_body_inner_width(self) -> None:
        """Re-clamp full-row fields to the live viewport."""
        if getattr(self, "_fitting_inner_width", False):
            return
        body = getattr(self, "_body_scroll", None)
        if body is None:
            return
        self._fitting_inner_width = True
        try:
            for widget in self._full_row_fields():
                self._clamp_edit_to_dialog(widget)
        except RuntimeError:
            return
        finally:
            self._fitting_inner_width = False

    def _clamp_edit_to_dialog(self, edit) -> None:
        """Keep a full-row field inside the visible body so arrows stay on screen.

        Packed From / Origin cells share a QHBoxLayout; capping one to
        the leftover dialog width paints it over ``to`` / its sibling.
        """
        try:
            if edit not in self._full_row_fields():
                return
            body = getattr(self, "_body_scroll", None)
            host = (body.viewport() or body) if body is not None else self
            if host is None or int(host.width()) <= 1:
                return
            avail = int(host.width())
            if body is not None:
                bar = body.verticalScrollBar()
                extent = 16
                if bar is not None:
                    extent = max(16, int(bar.sizeHint().width() or 16))
                if bar is None or not bar.isVisible():
                    avail -= extent
                avail -= 2
            left = edit.mapTo(host, edit.rect().topLeft()).x()
            if left < 0:
                left = 0
            room = max(40, avail - left - 2)
            if edit is getattr(self, "_image", None):
                browse = getattr(self, "_browse", None)
                if browse is not None:
                    room = max(40, room - int(browse.sizeHint().width()) - 8)
            overflowing = left + int(edit.width()) > avail
            if body is None and not overflowing:
                return
            edit.setMaximumWidth(room)
            if int(edit.minimumWidth()) > room:
                edit.setMinimumWidth(room)
            # ExpandingFieldsGrow will not shrink below sizeHint; Ignored
            # plus a capped Type combo sizeHint lets the field drop.
            edit.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
            edit.updateGeometry()
        except RuntimeError:
            return

    def _sample_row_width(self) -> int:
        """Dialog width that fits sample floors + the form label column."""
        pad = 40
        root = self.layout()
        spacing = 8
        if root is not None:
            margins = root.contentsMargins()
            pad = int(margins.left()) + int(margins.right()) + 16
            spacing = max(int(root.spacing()), 6)
        need = MIN_WIDTH_13PX
        captions = getattr(self, "_captions", ())
        label_col = 0
        for lab in captions:
            try:
                label_col = max(label_col, int(lab.minimumWidth()), int(lab.sizeHint().width()))
            except RuntimeError:
                continue
        form = getattr(self, "_form", None)
        if form is not None:
            try:
                gap = form.horizontalSpacing()
                if gap < 0:
                    gap = int(
                        form.style().pixelMetric(
                            QStyle.PixelMetric.PM_LayoutHorizontalSpacing, None, self
                        )
                    )
                spacing = max(spacing, int(gap), 6)
            except RuntimeError:
                pass

        def _floor_of(widget) -> int:
            if widget is None:
                return 0
            if isinstance(widget, _FlooredEdit):
                return int(widget._floor())
            return int(widget.minimumWidth())

        try:
            browse = int(self._browse.sizeHint().width())
            need = max(need, _floor_of(self._image) + browse + label_col + spacing + pad + 12)
        except RuntimeError:
            pass
        try:
            extra = int(self._width_unit.minimumWidth())
            need = max(need, label_col + spacing + _floor_of(self._width) + extra + pad + 8)
        except RuntimeError:
            pass
        try:
            extra = int(self._angle_unit.minimumWidth())
            need = max(need, label_col + spacing + _floor_of(self._angle) + extra + pad + 8)
        except RuntimeError:
            pass
        try:
            extra = int(self._origin_unit.minimumWidth())
            need = max(
                need,
                label_col
                + spacing
                + _floor_of(self._origin_x)
                + _floor_of(self._origin_y)
                + extra
                + pad
                + 12,
            )
        except RuntimeError:
            pass
        try:
            extra = int(self._alpha_unit.minimumWidth())
            need = max(need, label_col + spacing + _floor_of(self._alpha) + extra + pad + 8)
        except RuntimeError:
            pass
        screen = self.screen()
        avail = int(screen.availableGeometry().width()) if screen is not None else 0
        if avail > 0:
            need = min(need, max(MIN_WIDTH_13PX, avail - 8))
        return need

    def _apply_sample_width(self, *, grow: bool = True) -> None:
        try:
            if not grow:
                for widget in self._full_row_fields():
                    self._clamp_edit_to_dialog(widget)
                return
            need = self._sample_row_width()
            screen = self.screen()
            avail = int(screen.availableGeometry().width()) if screen is not None else 0
            frame = self.frameGeometry()
            chrome = max(0, int(frame.width()) - int(self.width()))
            if avail > 0:
                need = min(need, max(MIN_WIDTH_13PX, avail - chrome - 2))
            if int(self.maximumWidth()) < need:
                self.setMaximumWidth(max(need, int(self.maximumWidth())))
            if int(self.width()) < need:
                held = bool(getattr(self, "_relayouting", False))
                self._relayouting = True
                try:
                    self.resize(need, max(1, int(self.height())))
                finally:
                    self._relayouting = held
            if int(self.minimumWidth()) < need:
                self.setMinimumWidth(need)
            for widget in self._full_row_fields():
                self._clamp_edit_to_dialog(widget)
        except RuntimeError:
            return

    def _floor_fields(self) -> None:
        for edit in self._body_fields():
            if not isinstance(edit, _FlooredEdit):
                continue
            try:
                edit.setMaximumWidth(16777215)
                edit.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
                edit.setMinimumWidth(edit._floor())
            except RuntimeError:
                continue
        self._apply_sample_width()
        for widget in self._full_row_fields():
            self._clamp_edit_to_dialog(widget)
        self._lock_row_heights()

    def _lock_row_heights(self) -> None:
        """Rows never shrink below sizeHint; the form scrolls instead."""
        widgets = list(self._body_fields())
        widgets.extend(getattr(self, "_captions", ()))
        widgets.append(getattr(self, "_range_unit", None))
        widgets.append(getattr(self, "_origin_unit", None))
        for widget in widgets:
            if widget is None:
                continue
            try:
                if not widget.isVisible():
                    continue
                hint = max(
                    int(widget.sizeHint().height()), int(widget.minimumSizeHint().height()), 1
                )
                widget.setMinimumHeight(hint)
            except RuntimeError:
                continue
        body = getattr(self, "_body", None)
        if body is None:
            return
        try:
            body.setMinimumHeight(max(int(body.sizeHint().height()), 1))
        except RuntimeError:
            return

    def _size_browse(self) -> None:
        """Keep the ellipsis button a compact square so the path field fits."""
        btn = getattr(self, "_browse", None)
        if btn is None:
            return
        try:
            fm = QFontMetricsF(btn.font())
            pad = max(12, int(fm.height() * 0.55))
            width = math.ceil(fm.horizontalAdvance("\u2026") + pad)
            btn.setFixedWidth(max(24, width))
        except RuntimeError:
            return

    def _unbreak_row_labels(self) -> None:
        """One-line captions: wrap off, min width from the float advance."""
        self._size_browse()
        for lab in getattr(self, "_captions", ()):
            try:
                shown = lab.text().replace("&", "")
                lab.setWordWrap(False)
                lab.setSizePolicy(QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Fixed)
                advance = QFontMetricsF(lab.font()).horizontalAdvance(shown)
                lab.setMinimumWidth(math.ceil(advance) + 4 if shown else 0)
                lab.setMinimumHeight(0)
                lab.updateGeometry()
            except RuntimeError:
                continue

    def _install_honesty(self, root) -> None:
        """Short not-a-profile line above OK / Cancel, outside the scroller."""
        line = QLabel(REFERENCE_ONLY)
        line.setObjectName(OBJECT_NAME + "Honesty")
        line.setAccessibleName("Sketch picture profile status")
        line.setWordWrap(True)
        line.setTextFormat(Qt.TextFormat.PlainText)
        self._honesty = line
        if root is not None:
            root.addWidget(line)
        self._pin_honesty()

    def _honesty_span(self) -> int:
        """Width the honesty line actually wraps at, not a pre-layout guess.

        ``QLabel.heightForWidth`` at this width over-counts (5 lines at
        498 px when 3 paint). ``QFontMetrics.boundingRect`` matches paint.
        """
        line = getattr(self, "_honesty", None)
        if line is None:
            return 1
        laid = int(line.width())
        if laid > 8:
            return laid
        root = self.layout()
        pad = 20
        if root is not None:
            margins = root.contentsMargins()
            pad = int(margins.left()) + int(margins.right())
        return max(1, int(self.width()) - pad)

    def _honesty_height(self) -> int:
        line = getattr(self, "_honesty", None)
        if line is None:
            return 0
        line.setWordWrap(True)
        line.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Maximum)
        span = self._honesty_span()
        fm = QFontMetrics(line.font())
        br = fm.boundingRect(
            QRect(0, 0, span, 0),
            int(Qt.AlignmentFlag.AlignLeft | Qt.TextFlag.TextWordWrap),
            line.text(),
        )
        painted = max(int(br.height()), int(fm.lineSpacing()))
        hfw = int(line.heightForWidth(max(1, span)))
        # 13 px and 14 pt: honor heightForWidth (HIGH 1 / UXC addendum).
        # At 26 px hfw over-counts (5 lines at 498 px when 3 paint).
        px = int(line.font().pixelSize())
        if px <= 0:
            px = int(line.fontInfo().pixelSize())
        if px >= 26 and hfw > painted + int(fm.lineSpacing()) + 2:
            return painted
        return max(painted, hfw)

    def _note_visible_floor(self, needed: int | None = None) -> int:
        """``min(needed, 3 lines)`` — the note scroller never shrinks below this."""
        note = getattr(self, "_note", None)
        if note is None:
            return 0
        if needed is None:
            needed = int(self.note_needed_height() or 0) if note.text() else 0
        if not needed:
            return 0
        three = 3 * int(note.fontMetrics().lineSpacing())
        return max(1, min(int(needed), three))

    def _pin_honesty(self) -> None:
        """Keep the honesty line in the root, immediately above the buttons."""
        line = getattr(self, "_honesty", None)
        buttons = getattr(self, "_buttons", None)
        root = self.layout()
        if line is None or buttons is None or root is None:
            return
        body = getattr(self, "_body", None)
        if body is not None and (body is line.parent() or body.isAncestorOf(line)):
            line.setParent(self)
            line.show()
        need = self._honesty_height()
        line.setMinimumHeight(need)
        line.setMaximumHeight(need + 2)
        scroll = getattr(self, "_body_scroll", None)
        if scroll is not None:
            while root.count():
                root.takeAt(0)
            root.addWidget(scroll, 1)
            line.setParent(self)
            line.show()
            root.addWidget(line, 0)
            if buttons.parent() is not self:
                buttons.setParent(self)
            buttons.show()
            root.addWidget(buttons, 0)
            return
        current = root.indexOf(line)
        index = root.indexOf(buttons)
        if current >= 0 and index >= 0 and current == index - 1:
            line.show()
            return
        if current >= 0:
            root.takeAt(current)
            if index > current:
                index -= 1
        if index >= 0:
            root.insertWidget(index, line)
        else:
            root.addWidget(line)
        line.show()
        self._cap_note_above_honesty()

    def _cap_note_above_honesty(self) -> None:
        """The note scroller must stop above the honesty pin.

        Never shrink the note below ``min(needed, 3 lines)``; the body
        scroller absorbs the rest so a refusal stays readable.
        """
        note = getattr(self, "_note_scroll", None) or getattr(self, "_note", None)
        line = getattr(self, "_honesty", None)
        if note is None or line is None:
            return
        try:
            if not line.isVisible() or not note.isVisible():
                return
            body = getattr(self, "_body_scroll", None)
            if body is not None and body.isAncestorOf(note):
                # Note lives in the body scroller; honesty is outside.
                # Mapping an off-viewport note onto honesty crushed it
                # to 1 px. Pin the note scroller at 2–3 lines; the form
                # scrolls so the body does not grow over OK / Cancel.
                self._pin_note_floor_in_body()
                return
            floor = self._note_visible_floor()
            gap = 4
            limit = line.mapTo(self, line.rect().topLeft()).y() - gap
            top = note.mapTo(self, note.rect().topLeft()).y()
            bottom = note.mapTo(self, note.rect().bottomLeft()).y()
            if bottom <= limit:
                if floor and int(note.minimumHeight()) < floor:
                    note.setMinimumHeight(floor)
                return
            new_h = max(floor or 24, int(limit - top))
            if floor and new_h < floor:
                new_h = floor
            note.setMaximumHeight(new_h)
            if int(note.minimumHeight()) > new_h:
                note.setMinimumHeight(max(floor, new_h) if floor else new_h)
            if floor and int(note.minimumHeight()) < floor:
                note.setMinimumHeight(floor)
            if int(note.height()) > new_h:
                note.resize(int(note.width()), new_h)
        except RuntimeError:
            return

    def _pin_note_floor_in_body(
        self, *, needed: int | None = None, floor: int | None = None
    ) -> None:
        """Keep the in-body note scroller at ``min(needed, 3 lines)``.

        The form / body scroller absorbs extra height so a long refusal
        stays readable without growing the body over OK / Cancel.
        """
        scroll = getattr(self, "_note_scroll", None)
        note = getattr(self, "_note", None)
        body = getattr(self, "_body_scroll", None)
        if scroll is None or note is None:
            return
        if floor is None:
            floor = self._note_visible_floor(needed)
        if not floor:
            return
        try:
            if needed is None:
                needed = int(self.note_needed_height() or 0) if note.text() else 0
            if needed:
                note.setMaximumHeight(16777215)
                note.setMinimumHeight(needed)
            scroll.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            scroll.setMinimumHeight(floor)
            scroll.setMaximumHeight(floor)
            if int(scroll.height()) > floor:
                scroll.resize(int(scroll.width()), floor)
            if body is not None:
                body.ensureWidgetVisible(scroll, 8, 8)
        except RuntimeError:
            return

    def _reserve_footer(self) -> None:
        """Body / note scrollers must not paint over honesty or OK / Cancel."""
        try:
            buttons = getattr(self, "_buttons", None)
            honesty = getattr(self, "_honesty", None)
            root = self.layout()
            if buttons is None or root is None:
                return
            need = self._honesty_height() if honesty is not None else 0
            if honesty is not None:
                honesty.setMinimumHeight(need)
                honesty.setMaximumHeight(need + 2)
            scroll = getattr(self, "_body_scroll", None)
            if scroll is None:
                return
            spacing = int(root.spacing())
            _max_w, max_client_h = self._available_client_size()
            margins = root.contentsMargins()
            pad_h = int(margins.top()) + int(margins.bottom()) + int(root.spacing()) * 2
            btn_h = int(buttons.sizeHint().height())
            leftover = max(40, int(max_client_h) - btn_h - pad_h - need - spacing)
            if int(scroll.minimumHeight()) > leftover:
                scroll.setMinimumHeight(leftover)
            scroll.setMaximumHeight(leftover)
            if int(scroll.height()) > leftover:
                scroll.resize(int(scroll.width()), leftover)
            root.activate()
            self._cap_note_above_honesty()
            self._fit_body_inner_width()
        except RuntimeError:
            return

    def _scrolled_frame_min_height(self) -> int:
        floor = super()._scrolled_frame_min_height()
        line = getattr(self, "_honesty", None)
        if line is None or getattr(self, "_body_scroll", None) is None:
            return floor
        extra = max(int(line.minimumHeight()), self._honesty_height())
        root = self.layout()
        extra += int(root.spacing()) if root is not None else 8
        return floor + extra

    # -- state ---------------------------------------------------------------

    def _spec(self):
        name = ""
        if self._seed is not None and self._origin_is_seed():
            name = self._seed.name
        return validate_sketch_picture(
            self._image.text(),
            self._width.text(),
            self._angle.text(),
            self._origin_x.text(),
            self._origin_y.text(),
            self._alpha.text(),
            root=self._root_dir,
            unit=self._unit,
            origin_name=name,
        )

    def _origin_is_seed(self) -> bool:
        seed = self._seed
        if seed is None:
            return False
        return self._origin_x.text() == format_length(
            seed.uv[0], self._unit
        ) and self._origin_y.text() == format_length(seed.uv[1], self._unit)

    def _parsed(self):
        """``(spec, note, ok, corners)``. Image header once per path+mtime+size."""
        spec, error = self._spec()
        if spec is None:
            return None, error or NOT_CHANGED, False, ()
        key = file_identity(spec.disk)
        info = self._kernel.get(key)
        if info is None:
            info = inspect_image(spec.disk, shown=spec.path)
            self._kernel[key] = info
        if info.refusal:
            return None, info.refusal, False, ()
        check = place_picture(spec, info.pixel_size)
        extra = bool(self._extra_picks)
        return spec, ready_note(spec, check, extra), True, check.corners

    def _refresh_validity(self, *_args) -> None:
        if getattr(self, "_loading", False) or getattr(self, "_note", None) is None:
            return
        frame = self.frameGeometry()
        self._anchored_bottom = frame.y() + frame.height() if self.isVisible() else None
        try:
            _spec, note, ok, poly = self._parsed()
            self.set_status(note or "", informational=bool(ok))
            if getattr(self, "_ok", None) is not None:
                self._ok.setEnabled(bool(ok))
            self._show_preview(poly if ok else ())
            self._keep_bottom_edge()
            self._keep_frame_on_screen()
            self._cap_note_above_honesty()
            self._fit_body_inner_width()
        finally:
            self._anchored_bottom = None

    # -- ghost ---------------------------------------------------------------

    def _overlay(self):
        viewport = getattr(self._window, "_viewport", None)
        getter = getattr(viewport, "_sketch_overlay", None)
        return getter() if callable(getter) else None

    def _show_preview(self, corners) -> None:
        overlay = self._overlay()
        setter = getattr(overlay, "set_offset_preview", None)
        if not callable(setter):
            return
        if corners:
            setter((tuple(corners) + (corners[0],),))
        else:
            setter(())

    def done(self, result: int) -> None:
        self._show_preview(())
        super().done(result)

    # -- fit -----------------------------------------------------------------

    def _cap_note_scroll_to_screen(self) -> None:
        """Keep a readable note: ``min(needed, 3 lines)``, body absorbs extra.

        The shared SurfaceExtend leftover math counts the body scroller
        (which already holds the note) as a fixed sibling, leaving 1 px
        for the note on a 533×26 px open. Skip that count when scrolled.
        """
        if getattr(self, "_capping_note_scroll", False):
            return
        scroll = getattr(self, "_note_scroll", None)
        note = getattr(self, "_note", None)
        if scroll is None or note is None or not self.isVisible():
            return
        self._capping_note_scroll = True
        try:
            needed = int(self.note_needed_height() or 0) if note.text() else 0
            floor = self._note_visible_floor(needed)
            if not needed:
                scroll.setMinimumHeight(0)
                scroll.setMaximumHeight(0)
                return
            if getattr(self, "_body_scroll", None) is not None:
                self._pin_note_floor_in_body(needed=needed, floor=floor)
                return
            # Unscrolled: the 3-line floor is a floor, not a ceiling. Show
            # the whole note (readback + outside + extra-picks) when it fits.
            note.setMaximumHeight(16777215)
            note.setMinimumHeight(needed)
            scroll.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            leftover = self._note_leftover_on_screen()
            if needed <= leftover:
                scroll.setMinimumHeight(needed)
                scroll.setMaximumHeight(needed)
                return
            shown = max(floor, leftover)
            scroll.setMinimumHeight(shown)
            scroll.setMaximumHeight(shown)
            if leftover < floor:
                extra = floor - leftover
                _max_w, max_h = self._available_client_size()
                new_h = min(int(self.height()) + extra, int(max_h))
                if new_h > int(self.height()):
                    self.resize(int(self.width()), new_h)
        finally:
            self._capping_note_scroll = False

    def _note_leftover_on_screen(self) -> int:
        """Client height not taken by form / honesty / buttons (unscrolled)."""
        _max_w, max_h = self._available_client_size()
        buttons = self._button_box()
        root = self.layout()
        scroll = getattr(self, "_note_scroll", None)
        pad_h = 0
        if root is not None:
            margins = root.contentsMargins()
            pad_h = int(margins.top()) + int(margins.bottom()) + int(root.spacing())
        btn_h = 0
        if buttons is not None:
            btn_h = int(buttons.sizeHint().height())
            pad_h += int(root.spacing()) if root is not None else 8
        form_h = 0
        honesty = getattr(self, "_honesty", None)
        body = getattr(self, "_body_scroll", None)
        if root is not None:
            for i in range(root.count()):
                item = root.itemAt(i)
                widget = item.widget() if item is not None else None
                layout = item.layout() if item is not None else None
                if widget is scroll or widget is buttons or widget is body:
                    continue
                if widget is honesty:
                    form_h += self._honesty_height()
                    continue
                if widget is not None:
                    form_h += int(widget.sizeHint().height())
                elif layout is not None:
                    form_h += int(layout.sizeHint().height())
        return max(1, int(max_h) - form_h - btn_h - pad_h)

    def _fit_note(self) -> None:
        super()._fit_note()
        if getattr(self, "_keeping_curve_frame", False):
            return
        self._keeping_curve_frame = True
        try:
            if self.isVisible():
                self._cap_note_scroll_to_screen()
                self._keep_frame_on_screen()
                self._cap_note_above_honesty()
                self._cap_note_scroll_to_screen()
        finally:
            self._keeping_curve_frame = False

    def _scroll_body(self) -> None:
        super()._scroll_body()
        self._lock_row_heights()
        self._pin_honesty()
        self._reserve_footer()

    def _unscroll_body(self) -> None:
        line = getattr(self, "_honesty", None)
        body = getattr(self, "_body", None)
        if body is not None and line is not None:
            layout = body.layout()
            if layout is not None and not body.isAncestorOf(line):
                layout.addWidget(line)
        super()._unscroll_body()
        self._body_scroll_filter = False
        if line is not None:
            line.setMaximumHeight(16777215)
        self._pin_honesty()

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._fit_body_inner_width()

    def _keep_frame_on_screen(self) -> None:
        super()._keep_frame_on_screen()
        if not getattr(self, "_keeping_frame", False):
            self._clamp_frame_to_available()
        self._pin_honesty()
        self._reserve_footer()
        self._cap_note_above_honesty()
        self._fit_body_inner_width()

    def eventFilter(self, obj, event):  # noqa: N802
        result = super().eventFilter(obj, event)
        if event is not None and event.type() == QEvent.Type.Resize:
            body = getattr(self, "_body_scroll", None)
            if body is not None and (obj is body or obj is body.viewport()):
                self._fit_body_inner_width()
        return result

    def _fill_scrolled_frame_body(self, max_w: int, max_h: int) -> None:
        held_w = int(self.width())
        super()._fill_scrolled_frame_body(max_w, max_h)
        if held_w > 1 and int(self.width()) > held_w:
            self.resize(held_w, max(1, int(self.height())))
        body = getattr(self, "_body_scroll", None)
        if body is not None and not getattr(self, "_body_scroll_filter", False):
            body.installEventFilter(self)
            vp = body.viewport()
            if vp is not None:
                vp.installEventFilter(self)
            self._body_scroll_filter = True
        self._lock_row_heights()
        self._pin_honesty()
        self._reserve_footer()
        body = getattr(self, "_body_scroll", None)
        if body is not None and int(body.minimumHeight()) > int(body.maximumHeight()):
            body.setMinimumHeight(max(0, int(body.maximumHeight())))
        inner = getattr(self, "_body", None)
        if inner is not None:
            try:
                inner.setMinimumHeight(max(int(inner.sizeHint().height()), 1))
            except RuntimeError:
                pass
        if not getattr(self, "_applying_sample_width", False):
            self._applying_sample_width = True
            try:
                grow = self._font_is_above_13px() and int(self.width()) <= MIN_WIDTH_13PX
                self._apply_sample_width(grow=grow)
                self._pin_honesty()
                self._cap_note_above_honesty()
                self._fit_body_inner_width()
            finally:
                self._applying_sample_width = False

    def _relayout_for_font(self, *, from_resize: bool = False) -> None:
        above = self._font_is_above_13px()
        if above:
            self._floor_fields()
            self._unbreak_row_labels()
        super()._relayout_for_font(from_resize=from_resize)
        if above:
            self._floor_fields()
            self._unbreak_row_labels()
            self._apply_sample_width()
            self._pin_honesty()
            self._reserve_footer()
            return
        # Same as a fresh 13 px open: sample floors, then size to
        # minimumSizeHint (not heightForWidth). A 26 px honesty / note
        # wrap would otherwise keep the live dialog 36 px taller.
        self._relayouting = True
        try:
            line = getattr(self, "_honesty", None)
            if line is not None:
                line.setMinimumHeight(0)
                line.setMaximumHeight(16777215)
            self._floor_fields()
            self._unbreak_row_labels()
            self._pin_honesty()
            self.resize(MIN_WIDTH_13PX, max(1, int(self.minimumSizeHint().height())))
        finally:
            self._relayouting = False

    # -- commit --------------------------------------------------------------

    def _selection(self):
        spec, _note, ok, _poly = self._parsed()
        return spec if ok else None

    def _apply(self, selection):
        if selection is None:
            _spec, note, _ok, _poly = self._parsed()
            return Refusal(note or NOT_CHANGED)
        return apply_sketch_picture_to_window(self._window, selection)


def open_sketch_picture(window):
    """Disabled reason on the status bar, else the modal form."""
    reason = sketch_picture_disabled_reason(window)
    if reason:
        return open_clear_dialog(window, None, disabled_reason=reason)
    dialog = SketchPictureDialog(dialog_parent(window), window=window)
    return open_clear_dialog(window, dialog, disabled_reason="")
