"""
kenforma.ui.product_sweep_3d_sketch_dialog
==========================================
Ctrl+K Swept Boss Along 3D Sketch… form on :class:`ClearDialogBase`.

Two form rows: Name with the Path (a 3D sketch on the last run), and
the circle Diameter with an optional Wall (empty is a solid rod). The
path seeds from a 3D sketch picked in the real ``window.selection``,
else the newest one; other picks are listed as ignored in the note.
Plain checks run on every keystroke and the kernel check (solve the
path, record the same three calls on a copy of the part) runs once per
new spec. OK stays off with a plain reason until both pass. The note
sits in a scroll area so OK / Cancel stay on screen while the note
keeps heightForWidth. The 3D-view honesty line is a short pin above
OK / Cancel, outside the scroller. Field floors come from the sample
or placeholder only: typed text scrolls inside and does not grow the
dialog. On a 533 px screen, form rows keep their sizeHint and the form
scrolls; the buttons and honesty line stay pinned outside. OK is the
only write (one undo step); Cancel / Esc write nothing.
"""

from __future__ import annotations

import math

from PyQt6.QtCore import QEvent, QSize, Qt
from PyQt6.QtGui import QFontMetricsF
from PyQt6.QtWidgets import (
    QBoxLayout, QFormLayout, QHBoxLayout, QLabel, QLineEdit, QSizePolicy,
    QStyle,
)

from kenforma.ui.picking import Refusal
from kenforma.ui.product_clear_dialog_base import (
    ClearDialogBase, ElidedComboBox, dialog_parent, open_clear_dialog,
)
from kenforma.ui.product_extrude_conditions import current_source
from kenforma.ui.product_pipe_run import unit_label
from kenforma.ui.product_surface_extend_dialog import SurfaceExtendDialog
from kenforma.ui.product_sweep_3d_sketch import (
    AT_START,
    IGNORED,
    NEED_NAME,
    NOT_DRAWN,
    TITLE_SWEEP_3D_SKETCH,
    apply_sweep_3d_sketch_to_window,
    next_name,
    preflight_sweep_3d_sketch,
    readback,
    seed_path,
    sketch_3d_names,
    sweep_3d_sketch_disabled_reason,
    taken_names,
    validate_sweep_3d_sketch,
    window_unit,
)

OBJECT_NAME = 'Sweep3DSketchDialog'
OK_TOOLTIP = 'Add the sweep to the part (one undo step).'
#: Seeds in the file unit: a 6 mm (or 0.25 in) solid rod.
SEED_DIAMETER = {'mm': '6', 'inch': '0.25', 'in': '0.25', 'm': '0.006',
                 'um': '6000', 'cm': '0.6'}
#: Multi-digit probes the numeric cells must paint in full at 26 px.
DIAMETER_SAMPLE = '1250.75'
#: A typical name the Name field must show whole (QA2 #4673 A1).
NAME_SAMPLE = 'Sweep12'
WALL_SAMPLE = '12.50'
WALL_PLACEHOLDER = 'solid'
#: Fresh 13 px open width (as Static Study / Motion Study).
MIN_WIDTH_13PX = 380
_QWIDGETSIZE_MAX = 16777215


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


def _text_floor(widget, sample: str) -> int:
    """``ceil(QFontMetricsF.horizontalAdvance(max(sample, placeholder)))`` + chrome.

    Typed text is not in the floor: long values scroll inside the field
    and must not grow the dialog.
    """
    placeholder = str(getattr(widget, 'placeholderText', lambda: '')() or '')
    fm = QFontMetricsF(widget.font())
    advance = max((fm.horizontalAdvance(c) for c in (sample, placeholder) if c),
                  default=0)
    return math.ceil(advance) + _edit_chrome(widget) + 2


class _FlooredEdit(QLineEdit):
    """A field whose floor is the sample / placeholder, not the typed text."""

    def __init__(self, sample: str, parent=None):
        super().__init__(parent)
        self._sample = sample
        self.setMinimumWidth(self._floor())

    def _floor(self) -> int:
        return _text_floor(self, self._sample)

    def sizeHint(self):  # noqa: N802
        base = super().sizeHint()
        return QSize(max(self._floor(), int(base.width())), base.height())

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


def _field(widget, accessible: str):
    widget.setAccessibleName(accessible)
    widget.setSizePolicy(
        QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
    return widget


def _caption(text: str, buddy) -> QLabel:
    """One-line form caption: wrap off, min width from the float advance."""
    lab = QLabel(text)
    lab.setBuddy(buddy)
    lab.setWordWrap(False)
    lab.setSizePolicy(QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Fixed)
    lab.ensurePolished()
    if buddy is not None:
        buddy.ensurePolished()
    shown = text.replace('&', '')
    lab.setMinimumWidth(math.ceil(
        QFontMetricsF(lab.font()).horizontalAdvance(shown)) + 4)
    return lab


def ready_note(spec, part=None, ignored=()) -> str:
    lines = [readback(spec, part)]
    lines.extend(IGNORED.format(pick=p) for p in ignored)
    lines.append(AT_START.format(path=spec.path))
    return '\n'.join(lines)


class Sweep3DSketchDialog(ClearDialogBase):
    """One plane + circle sketch + sweep block. Create only."""

    # The extend form's screen-fit helpers call no ``super()``, so they
    # are shared as-is rather than copied (same ClearDialogBase hooks).
    _keep_bottom_edge = SurfaceExtendDialog._keep_bottom_edge
    _clamp_frame_to_available = SurfaceExtendDialog._clamp_frame_to_available
    _cap_note_to_screen_shared = SurfaceExtendDialog._cap_note_scroll_to_screen

    def _note_two_line_floor(self) -> int:
        """Viewport floor so a two-line refusal stays readable."""
        note = getattr(self, '_note', None)
        scroll = getattr(self, '_note_scroll', None)
        if note is None or scroll is None:
            return 0
        try:
            lines = 2 * int(note.fontMetrics().lineSpacing())
            return lines + 2 * int(scroll.frameWidth())
        except RuntimeError:
            return 0

    def _floor_note_viewport(self) -> None:
        """Keep the note scroller at least two lines; the body shrinks first."""
        scroll = getattr(self, '_note_scroll', None)
        if scroll is None:
            return
        try:
            floor = self._note_two_line_floor()
            if floor <= 0:
                return
            if int(scroll.maximumHeight()) < floor:
                scroll.setMaximumHeight(floor)
            if int(scroll.minimumHeight()) < floor:
                scroll.setMinimumHeight(floor)
            body = getattr(self, '_body_scroll', None)
            if body is None:
                return
            leftover = int(body.maximumHeight())
            if leftover > 0 and int(body.minimumHeight()) > leftover:
                body.setMinimumHeight(leftover)
        except RuntimeError:
            return

    def _cap_note_scroll_to_screen(self) -> None:
        """Shared cap, but keep a two-line status; the body scroller shrinks.

        The shared helper counts the body scroller as fixed form height, so
        on a short screen the note scroller is left 1 px tall and the
        refusal behind a grey OK is hidden. Floor the note viewport at two
        lines and let the form body give up height first.
        """
        if getattr(self, '_capping_sweep_note', False):
            return
        self._capping_sweep_note = True
        try:
            self._pin_honesty()
            self._cap_note_to_screen_shared()
            self._floor_note_viewport()
            self._size_from_reserved_footer()
            self._cap_note_above_honesty()
            self._clamp_frame_to_available()
        finally:
            self._capping_sweep_note = False

    def __init__(self, parent=None, *, window):
        super().__init__(parent)
        self._window = window
        self._part = getattr(window, '_last_part', None)
        self._unit = window_unit(window)
        self._base = current_source(window)
        self._taken = taken_names(self._part, self._base)
        self._paths = sketch_3d_names(self._part)
        self._kernel: dict = {}
        self._loading = False
        path, ignored = seed_path(window)
        self._ignored = tuple(ignored)
        label = unit_label(self._unit)
        self.setObjectName(OBJECT_NAME)
        self.setWindowTitle(TITLE_SWEEP_3D_SKETCH.rstrip('\u2026'))
        root, form = self._root_layout(), QFormLayout()
        form.setFieldGrowthPolicy(
            QFormLayout.FieldGrowthPolicy.ExpandingFieldsGrow)
        form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.DontWrapRows)
        self._form = form
        self._pair_rows = []

        self._name = _field(_FlooredEdit(NAME_SAMPLE), 'Sweep name')
        self._path = _field(ElidedComboBox(), '3D sketch path')
        for name in self._paths:
            self._path.addItem(name, name)
        path_label = _caption('&Path', self._path)
        path_group = QHBoxLayout()
        path_group.setContentsMargins(0, 0, 0, 0)
        path_group.addWidget(path_label)
        path_group.addWidget(self._path, 1)
        head = QHBoxLayout()
        head.setContentsMargins(0, 0, 0, 0)
        head.addWidget(self._name, 1)
        head.addLayout(path_group, 1)
        name_label = _caption('&Name', self._name)
        name_label.setObjectName(OBJECT_NAME + 'NameLabel')
        path_label.setObjectName(OBJECT_NAME + 'PathLabel')
        form.addRow(name_label, head)

        self._diameter = _field(_FlooredEdit(DIAMETER_SAMPLE), 'Diameter')
        self._wall = _field(_FlooredEdit(WALL_SAMPLE), 'Wall thickness')
        self._wall.setPlaceholderText(WALL_PLACEHOLDER)
        self._diameter_unit = QLabel(label)
        self._wall_unit = QLabel(label)
        for unit_lab, key in ((self._diameter_unit, 'DiameterUnit'),
                              (self._wall_unit, 'WallUnit')):
            unit_lab.setObjectName(OBJECT_NAME + key)
            unit_lab.setAccessibleName('Length unit')
            unit_lab.setSizePolicy(
                QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
            unit_lab.setWordWrap(False)
        dia_group = QHBoxLayout()
        dia_group.setContentsMargins(0, 0, 0, 0)
        dia_group.setSpacing(6)
        dia_group.addWidget(self._diameter, 1)
        dia_group.addWidget(self._diameter_unit, 0, Qt.AlignmentFlag.AlignVCenter)
        wall_label = _caption('&Wall', self._wall)
        wall_group = QHBoxLayout()
        wall_group.setContentsMargins(0, 0, 0, 0)
        wall_group.setSpacing(6)
        wall_group.addWidget(wall_label)
        wall_group.addWidget(self._wall, 1)
        wall_group.addWidget(self._wall_unit, 0, Qt.AlignmentFlag.AlignVCenter)
        size_row = QHBoxLayout()
        size_row.setContentsMargins(0, 0, 0, 0)
        size_row.setSpacing(6)
        size_row.addLayout(dia_group, 1)
        size_row.addLayout(wall_group, 1)
        diameter_label = _caption('&Diameter', self._diameter)
        diameter_label.setObjectName(OBJECT_NAME + 'DiameterLabel')
        wall_label.setObjectName(OBJECT_NAME + 'WallLabel')
        form.addRow(diameter_label, size_row)
        self._pair_rows = (head, size_row)
        self._captions = (name_label, path_label, diameter_label, wall_label)
        self._unit_labels = (self._diameter_unit, self._wall_unit)
        for widget, key in (
                (self._name, 'Name'), (self._path, 'Path'),
                (self._diameter, 'Diameter'), (self._wall, 'Wall')):
            widget.setObjectName(OBJECT_NAME + key)
        root.addLayout(form)

        self._install_note(
            root, name=OBJECT_NAME + 'Note',
            accessible=TITLE_SWEEP_3D_SKETCH.rstrip('\u2026') + ' status',
            scroll=True, selectable=True)
        self._note.setTextFormat(Qt.TextFormat.PlainText)
        self._install_buttons(root, ok_tooltip=OK_TOOLTIP)
        self._install_honesty(root)

        self._loading = True
        try:
            self._name.setText(next_name(self._part, self._base))
            index = self._path.findData(path)
            self._path.setCurrentIndex(index if index >= 0 else 0)
            self._diameter.setText(SEED_DIAMETER.get(self._unit, '6'))
        finally:
            self._loading = False
        for edit in (self._name, self._diameter, self._wall):
            edit.textChanged.connect(self._refresh_validity)
        self._path.currentIndexChanged.connect(self._refresh_validity)
        self._remember_empty_min_height()
        self._apply_chrome()
        self._floor_fields()
        self._unbreak_row_labels()
        self._lock_row_heights()
        self._refresh_validity()
        width = MIN_WIDTH_13PX
        if self._font_is_above_13px():
            width = max(width, self._sample_row_width())
        self._pin_honesty()
        self.resize(width, max(1, int(self.minimumSizeHint().height())))
        self._sync_form_wrap()
        self._reflow_pairs()
        self._pin_honesty()

    # -- fields --------------------------------------------------------------

    def path(self) -> str:
        return str(self._path.currentData() or '')

    def _body_fields(self) -> tuple:
        extra = ((self._honesty,)
                 if getattr(self, '_honesty', None) is not None else ())
        return (self._name, self._path, self._diameter, self._wall) + extra

    def _install_honesty(self, root) -> None:
        """Short 3D-view line above OK / Cancel, outside the scroller."""
        line = QLabel(NOT_DRAWN)
        line.setObjectName(OBJECT_NAME + 'Honesty')
        line.setAccessibleName('3D view note')
        line.setWordWrap(True)
        line.setTextFormat(Qt.TextFormat.PlainText)
        self._honesty = line
        index = root.indexOf(self._buttons) if self._buttons is not None else -1
        if index >= 0:
            root.insertWidget(index, line)
        else:
            root.addWidget(line)

    def _honesty_span(self) -> int:
        line = getattr(self, '_honesty', None)
        if line is not None:
            try:
                w = int(line.width())
            except RuntimeError:
                w = 0
            if w > 1:
                return w
        root = self.layout()
        pad = 20
        if root is not None:
            margins = root.contentsMargins()
            pad = int(margins.left()) + int(margins.right())
        return max(1, int(self.width()) - pad)

    def _honesty_height(self) -> int:
        line = getattr(self, '_honesty', None)
        if line is None:
            return 0
        line.setWordWrap(True)
        line.setSizePolicy(
            QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Maximum)
        hfw = int(line.heightForWidth(self._honesty_span()) or 0)
        return max(hfw, int(line.fontMetrics().lineSpacing()))

    def _apply_honesty_hfw(self) -> None:
        """``minimumHeight = heightForWidth(width())`` after resize / font."""
        line = getattr(self, '_honesty', None)
        if line is None or getattr(self, '_applying_honesty_hfw', False):
            return
        self._applying_honesty_hfw = True
        try:
            line.setWordWrap(True)
            line.ensurePolished()
            span = max(1, int(line.width()) or self._honesty_span())
            hfw = int(line.heightForWidth(span) or 0)
            hfw = max(hfw, int(line.fontMetrics().lineSpacing()))
            line.setMinimumHeight(hfw)
            line.setMaximumHeight(hfw + 2)
        except RuntimeError:
            return
        finally:
            self._applying_honesty_hfw = False

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._apply_honesty_hfw()

    def _pin_honesty(self) -> None:
        """Keep the honesty line in the root, immediately above the buttons."""
        line = getattr(self, '_honesty', None)
        buttons = getattr(self, '_buttons', None)
        root = self.layout()
        if line is None or buttons is None or root is None:
            return
        body = getattr(self, '_body', None)
        note_scroll = getattr(self, '_note_scroll', None)
        if body is not None and (
                body is line.parent() or body.isAncestorOf(line)):
            line.setParent(self)
            line.show()
        if (note_scroll is not None and body is not None
                and body.isAncestorOf(note_scroll)):
            layout = body.layout()
            if layout is not None:
                layout.removeWidget(note_scroll)
            note_scroll.setParent(self)
            note_scroll.show()
        self._apply_honesty_hfw()
        scroll = getattr(self, '_body_scroll', None)
        if scroll is not None:
            while root.count():
                root.takeAt(0)
            root.addWidget(scroll, 1)
            if note_scroll is not None:
                note_scroll.setParent(self)
                note_scroll.show()
                root.addWidget(note_scroll, 0)
            line.setParent(self)
            line.show()
            root.addWidget(line, 0)
            if buttons.parent() is not self:
                buttons.setParent(self)
            buttons.show()
            root.addWidget(buttons, 0)
            self._floor_note_viewport()
            self._apply_honesty_hfw()
            self._cap_note_above_honesty()
            return
        current = root.indexOf(line)
        index = root.indexOf(buttons)
        if current >= 0 and index >= 0 and current == index - 1:
            line.show()
            self._floor_note_viewport()
            self._apply_honesty_hfw()
            self._cap_note_above_honesty()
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
        self._floor_note_viewport()
        self._apply_honesty_hfw()
        self._cap_note_above_honesty()

    def _cap_note_above_honesty(self) -> None:
        """The note scroller must stop above the honesty pin."""
        if getattr(self, '_capping_above_honesty', False):
            return
        note = getattr(self, '_note_scroll', None) or getattr(self, '_note', None)
        line = getattr(self, '_honesty', None)
        if note is None or line is None:
            return
        self._capping_above_honesty = True
        try:
            if not line.isVisible() or not note.isVisible():
                return
            root = self.layout()
            gap = int(root.spacing()) if root is not None else 4
            gap = max(4, gap)
            limit = line.mapTo(self, line.rect().topLeft()).y() - gap
            top = note.mapTo(self, note.rect().topLeft()).y()
            bottom = note.mapTo(self, note.rect().bottomLeft()).y()
            if bottom <= limit:
                return
            floor = self._note_two_line_floor() or 24
            room = int(limit - top)
            if room < floor:
                body = getattr(self, '_body_scroll', None)
                if body is not None:
                    extra = floor - room
                    new_body = max(40, int(body.height()) - extra)
                    if int(body.maximumHeight()) > new_body:
                        body.setMaximumHeight(new_body)
                    if int(body.minimumHeight()) > new_body:
                        body.setMinimumHeight(new_body)
                    if int(body.height()) > new_body:
                        body.resize(int(body.width()), new_body)
                    if root is not None:
                        root.activate()
                    limit = line.mapTo(self, line.rect().topLeft()).y() - gap
                    top = note.mapTo(self, note.rect().topLeft()).y()
                    room = int(limit - top)
            if room >= floor:
                note.setMaximumHeight(room)
            elif int(note.maximumHeight()) < floor:
                note.setMaximumHeight(floor)
            if int(note.minimumHeight()) < floor:
                note.setMinimumHeight(floor)
            if int(note.minimumHeight()) > int(note.maximumHeight()):
                note.setMinimumHeight(int(note.maximumHeight()))
            if int(note.height()) > int(note.maximumHeight()):
                note.resize(int(note.width()), int(note.maximumHeight()))
        except RuntimeError:
            return
        finally:
            self._capping_above_honesty = False

    def _size_from_reserved_footer(self) -> None:
        """Grow the frame so honesty + OK/Cancel sit below a readable note."""
        if getattr(self, '_sizing_footer', False):
            return
        if getattr(self, '_relayouting', False):
            return
        if getattr(self, '_body_scroll', None) is not None:
            return
        honesty = getattr(self, '_honesty', None)
        buttons = getattr(self, '_buttons', None)
        note = getattr(self, '_note_scroll', None)
        root = self.layout()
        if (honesty is None or buttons is None or note is None
                or root is None or not self.isVisible()):
            return
        self._sizing_footer = True
        try:
            self._apply_honesty_hfw()
            need = self._honesty_height()
            spacing = max(4, int(root.spacing()))
            margins = root.contentsMargins()
            _max_w, max_h = self._available_client_size()
            note_bottom = note.mapTo(self, note.rect().bottomLeft()).y()
            want = (note_bottom + spacing + need + 2 + spacing
                    + int(buttons.sizeHint().height())
                    + int(margins.bottom()))
            if want > int(self.height()) and int(self.height()) < max_h:
                held = bool(getattr(self, '_relayouting', False))
                self._relayouting = True
                try:
                    self.resize(int(self.width()), min(int(want), int(max_h)))
                    root.activate()
                finally:
                    self._relayouting = held
        except RuntimeError:
            return
        finally:
            self._sizing_footer = False

    def _reserve_footer(self) -> None:
        """Body / note scrollers must not paint over honesty or OK / Cancel."""
        try:
            buttons = getattr(self, '_buttons', None)
            honesty = getattr(self, '_honesty', None)
            root = self.layout()
            if buttons is None or root is None:
                return
            if honesty is not None:
                self._apply_honesty_hfw()
            need = self._honesty_height() if honesty is not None else 0
            scroll = getattr(self, '_body_scroll', None)
            if scroll is None:
                self._size_from_reserved_footer()
                self._cap_note_above_honesty()
                return
            spacing = int(root.spacing())
            _max_w, max_client_h = self._available_client_size()
            margins = root.contentsMargins()
            pad_h = (int(margins.top()) + int(margins.bottom())
                     + int(root.spacing()) * 2)
            btn_h = int(buttons.sizeHint().height())
            note_h = 0
            note_scroll = getattr(self, '_note_scroll', None)
            if (note_scroll is not None
                    and note_scroll.parent() is self):
                note_h = max(self._note_two_line_floor(),
                             int(note_scroll.minimumHeight()))
                note_h += spacing
            leftover = max(40, int(max_client_h) - btn_h - pad_h - need
                           - spacing - note_h)
            if int(scroll.minimumHeight()) > leftover:
                scroll.setMinimumHeight(leftover)
            scroll.setMaximumHeight(leftover)
            if int(scroll.height()) > leftover:
                scroll.resize(int(scroll.width()), leftover)
            self._floor_note_viewport()
            root.activate()
            self._apply_honesty_hfw()
            self._cap_note_above_honesty()
        except RuntimeError:
            return

    def _scrolled_frame_min_height(self) -> int:
        floor = super()._scrolled_frame_min_height()
        line = getattr(self, '_honesty', None)
        if line is None or getattr(self, '_body_scroll', None) is None:
            return floor
        extra = max(int(line.minimumHeight()), int(line.sizeHint().height()),
                    self._honesty_height())
        extra += self._note_two_line_floor()
        root = self.layout()
        extra += int(root.spacing()) if root is not None else 8
        return floor + extra

    def _floor_fields(self) -> None:
        for edit in (getattr(self, '_name', None),
                     getattr(self, '_diameter', None),
                     getattr(self, '_wall', None)):
            if edit is None or not isinstance(edit, _FlooredEdit):
                continue
            try:
                edit.ensurePolished()
                edit.setMaximumWidth(_QWIDGETSIZE_MAX)
                edit.setMinimumWidth(edit._floor())
            except RuntimeError:
                continue

    def _unbreak_row_labels(self) -> None:
        """One-line captions: wrap off, min width from the float advance."""
        labels = list(getattr(self, '_captions', ()))
        labels.extend(getattr(self, '_unit_labels', ()))
        for lab in labels:
            try:
                shown = lab.text().replace('&', '')
                if not shown:
                    continue
                lab.ensurePolished()
                lab.setWordWrap(False)
                lab.setSizePolicy(
                    QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Fixed)
                advance = QFontMetricsF(lab.font()).horizontalAdvance(shown)
                lab.setMinimumWidth(math.ceil(advance) + 4)
                lab.setMinimumHeight(0)
                lab.updateGeometry()
            except RuntimeError:
                continue
        captions = getattr(self, '_captions', ())
        # Name and Diameter are the QFormLayout label column; Path and
        # Wall sit in the field. Size the column to the wider caption
        # so Diameter cannot paint over its field.
        if len(captions) >= 3:
            try:
                col = max(int(captions[0].minimumWidth()),
                          int(captions[2].minimumWidth()))
                captions[0].setMinimumWidth(col)
                captions[2].setMinimumWidth(col)
            except RuntimeError:
                pass

    def _sample_row_width(self) -> int:
        """Dialog width that fits sample floors + captions, capped by the screen."""
        pad = 40
        root = self.layout()
        if root is not None:
            margins = root.contentsMargins()
            pad = int(margins.left()) + int(margins.right()) + 16
        spacing = 8
        form = getattr(self, '_form', None)
        if form is not None:
            hs = int(form.horizontalSpacing())
            if hs >= 0:
                spacing = hs
        captions = getattr(self, '_captions', ())

        def _lab(index: int) -> int:
            if index >= len(captions):
                return 0
            try:
                return int(captions[index].minimumWidth())
            except RuntimeError:
                return 0

        def _field(widget) -> int:
            if widget is None:
                return 0
            try:
                return max(int(widget.minimumWidth()),
                           int(widget.sizeHint().width()), 80)
            except RuntimeError:
                return 80

        unit_w = 0
        for unit in getattr(self, '_unit_labels', ()):
            try:
                unit_w += int(unit.minimumWidth()) + 6
            except RuntimeError:
                continue
        name_row = (
            _lab(0) + spacing + _field(getattr(self, '_name', None))
            + spacing + _lab(1) + spacing + _field(getattr(self, '_path', None)))
        dia_row = (
            _lab(2) + spacing + _field(getattr(self, '_diameter', None))
            + spacing + _lab(3) + spacing + _field(getattr(self, '_wall', None))
            + unit_w)
        need = max(MIN_WIDTH_13PX, name_row + pad, dia_row + pad)
        screen = self.screen()
        avail = (int(screen.availableGeometry().width())
                 if screen is not None else 0)
        if avail > 0:
            need = min(need, max(MIN_WIDTH_13PX, avail - 8))
        return need

    def _apply_sample_width(self) -> None:
        try:
            if not self._font_is_above_13px():
                return
            need = self._sample_row_width()
            screen = self.screen()
            avail = (int(screen.availableGeometry().width())
                     if screen is not None else 0)
            frame = self.frameGeometry()
            chrome = max(0, int(frame.width()) - int(self.width()))
            if avail > 0:
                need = min(need, max(MIN_WIDTH_13PX, avail - chrome - 2))
            # Sample floors size a fresh open / font change. Keystroke
            # validity refresh (a 36-char name) must not grow a dialog
            # that has already taken its sample width.
            allow_grow = (
                not self.isVisible()
                or bool(getattr(self, '_relayouting', False))
                or bool(getattr(self, '_allow_sample_grow', False))
                or not bool(getattr(self, '_sample_width_done', False)))
            if not allow_grow:
                need = min(need, max(MIN_WIDTH_13PX, int(self.width())))
            if int(self.maximumWidth()) < need:
                self.setMaximumWidth(max(need, int(self.maximumWidth())))
            if int(self.width()) < need:
                held = bool(getattr(self, '_relayouting', False))
                self._relayouting = True
                try:
                    self.resize(need, max(1, int(self.height())))
                finally:
                    self._relayouting = held
            if allow_grow and int(self.minimumWidth()) < need:
                self.setMinimumWidth(need)
            if self.isVisible():
                self._sample_width_done = True
            root = self.layout()
            if root is not None:
                root.activate()
        except RuntimeError:
            return

    def _lock_row_heights(self) -> None:
        """When the form is in a scroll area, rows never shrink below sizeHint."""
        scrolled = getattr(self, '_body_scroll', None) is not None
        widgets = [
            getattr(self, '_name', None), getattr(self, '_path', None),
            getattr(self, '_diameter', None), getattr(self, '_wall', None),
        ]
        widgets.extend(getattr(self, '_captions', ()))
        widgets.extend(getattr(self, '_unit_labels', ()))
        for widget in widgets:
            if widget is None:
                continue
            try:
                widget.ensurePolished()
                widget.setMinimumHeight(0)
                hint = max(int(widget.sizeHint().height()),
                           int(widget.minimumSizeHint().height()), 1)
                if scrolled:
                    widget.setMinimumHeight(hint)
            except RuntimeError:
                continue
        body = getattr(self, '_body', None)
        if body is None:
            return
        try:
            if scrolled:
                body.setMinimumHeight(max(int(body.sizeHint().height()), 1))
            else:
                body.setMinimumHeight(0)
        except RuntimeError:
            return

    # -- state ---------------------------------------------------------------

    def _spec(self):
        return validate_sweep_3d_sketch(
            self._name.text(), self.path(), self._diameter.text(),
            self._wall.text(), self._unit, self._taken, self._paths)

    def _parsed(self):
        """``(spec, note, ok)``. The kernel runs once per new spec."""
        spec, error = self._spec()
        if spec is None:
            note = error or NEED_NAME
            return None, '\n'.join(
                [note] + [IGNORED.format(pick=p) for p in self._ignored]), False
        if spec not in self._kernel:
            self._kernel[spec] = preflight_sweep_3d_sketch(self._part, spec)
        refusal = self._kernel[spec]
        if refusal:
            return None, refusal, False
        return spec, ready_note(spec, self._part, self._ignored), True

    def _refresh_validity(self, *_args) -> None:
        if getattr(self, '_loading', False) or getattr(
                self, '_note', None) is None:
            return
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
            self._cap_note_above_honesty()
        finally:
            self._anchored_bottom = None

    # -- fit -----------------------------------------------------------------

    def _snap_to_13px_home(self) -> None:
        if self._font_is_above_13px() or getattr(self, '_relayouting', False):
            return
        home = getattr(self, '_home_geom', None)
        if home is None or home[1] <= 1 or not self.isVisible():
            return
        if int(self.width()) == int(home[0]) and int(self.height()) == int(home[1]):
            return
        self._relayouting = True
        try:
            self.resize(int(home[0]), int(home[1]))
        finally:
            self._relayouting = False

    def _fit_note(self) -> None:
        self._keep_form_unwrapped()
        super()._fit_note()
        if getattr(self, '_keeping_sweep_frame', False):
            return
        self._keeping_sweep_frame = True
        try:
            if self.isVisible():
                self._fill_width_to_cell()
                self._reflow_pairs()
                self._cap_note_scroll_to_screen()
                self._keep_frame_on_screen()
                self._cap_note_scroll_to_screen()
                self._cap_note_above_honesty()
                self._snap_to_13px_home()
        finally:
            self._keeping_sweep_frame = False

    def _scroll_body(self) -> None:
        super()._scroll_body()
        self._lock_row_heights()
        self._pin_honesty()
        self._reserve_footer()

    def _unscroll_body(self) -> None:
        line = getattr(self, '_honesty', None)
        note_scroll = getattr(self, '_note_scroll', None)
        body = getattr(self, '_body', None)
        if body is not None:
            layout = body.layout()
            if layout is not None:
                if (note_scroll is not None
                        and not body.isAncestorOf(note_scroll)):
                    layout.addWidget(note_scroll)
                if line is not None and not body.isAncestorOf(line):
                    layout.addWidget(line)
        super()._unscroll_body()
        if line is not None:
            line.setMaximumHeight(_QWIDGETSIZE_MAX)
        self._pin_honesty()

    def _layout_side_width(self, layout) -> int:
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

    def _keep_form_unwrapped(self) -> None:
        keep = QFormLayout.RowWrapPolicy.DontWrapRows
        for form in self.findChildren(QFormLayout):
            form.setRowWrapPolicy(keep)

    def _pairs_stacked(self) -> bool:
        return any(
            row.direction() == QBoxLayout.Direction.TopToBottom
            for row in getattr(self, '_pair_rows', ()))

    def _reflow_pairs(self) -> None:
        """Stack Name/Path and Diameter/Wall when they cannot sit side by side."""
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
            stack = self._font_is_above_13px() and max_w > 1 and need > max_w
            direction = (QBoxLayout.Direction.TopToBottom if stack
                         else QBoxLayout.Direction.LeftToRight)
            changed = False
            for row in rows:
                if row.direction() != direction:
                    row.setDirection(direction)
                    changed = True
            self._keep_form_unwrapped()
            if stack and self.isVisible() and int(self.width()) < max_w:
                self.setMaximumWidth(max_w)
                self.resize(max_w, max(int(self.height()), 1))
                changed = True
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

    def _fill_width_to_cell(self) -> None:
        if not self.isVisible() or not self._font_is_above_13px():
            return
        max_w, _max_h = self._available_client_size()
        if max_w > 540 or max_w <= 1:
            return
        if int(self.width()) < int(max_w):
            self.resize(int(max_w), max(1, int(self.height())))

    def _sync_form_wrap(self) -> None:
        super()._sync_form_wrap()
        self._keep_form_unwrapped()
        self._reflow_pairs()

    def _prefer_unwrapped_width(self) -> None:
        super()._prefer_unwrapped_width()
        self._keep_form_unwrapped()
        self._fill_width_to_cell()
        self._reflow_pairs()

    def _apply_wrapped_width(self) -> None:
        if self._pairs_stacked():
            max_w = self._max_available_width()
            self.setMinimumWidth(0)
            self.setMaximumWidth(max_w)
            if int(self.width()) != max_w:
                self.resize(max_w, max(int(self.height()), 1))
            return
        super()._apply_wrapped_width()

    def _keep_frame_on_screen(self) -> None:
        super()._keep_frame_on_screen()
        self._pin_honesty()
        self._reserve_footer()
        self._keep_form_unwrapped()
        self._reflow_pairs()
        if not getattr(self, '_relayouting', False):
            self._apply_sample_width()
        self._cap_note_above_honesty()
        self._clamp_frame_to_available()
        self._snap_to_13px_home()

    def _fill_scrolled_frame_body(self, max_w: int, max_h: int) -> None:
        super()._fill_scrolled_frame_body(max_w, max_h)
        self._lock_row_heights()
        self._pin_honesty()
        self._reserve_footer()
        self._floor_note_viewport()
        body = getattr(self, '_body_scroll', None)
        if body is not None and int(body.minimumHeight()) > int(
                body.maximumHeight()):
            body.setMinimumHeight(max(0, int(body.maximumHeight())))
        inner = getattr(self, '_body', None)
        if inner is not None:
            try:
                inner.setMinimumHeight(max(int(inner.sizeHint().height()), 1))
            except RuntimeError:
                pass
        self._cap_note_above_honesty()

    def _relayout_for_font(self, *, from_resize: bool = False) -> None:
        px = 0
        try:
            font = getattr(self, '_chrome_font', None) or self.font()
            px = int(font.pixelSize() or self.fontInfo().pixelSize() or 0)
        except RuntimeError:
            px = 0
        if px != getattr(self, '_sample_width_px', None):
            self._sample_width_done = False
            self._sample_width_px = px
        self._allow_sample_grow = True
        try:
            self._floor_fields()
            self._unbreak_row_labels()
            super()._relayout_for_font(from_resize=from_resize)
            self._floor_fields()
            self._unbreak_row_labels()
            self._sync_form_wrap()
            self._reflow_pairs()
            if self._font_is_above_13px():
                self._apply_sample_width()
                self._lock_row_heights()
            else:
                # Drop a stale 26 px wrap cache, then re-pin at 13 px.
                line = getattr(self, '_honesty', None)
                if line is not None:
                    line.setMinimumHeight(0)
                    line.setMaximumHeight(_QWIDGETSIZE_MAX)
            self._pin_honesty()
            self._reserve_footer()
            self._apply_honesty_hfw()
            self._floor_note_viewport()
            self._cap_note_above_honesty()
            if not self._font_is_above_13px():
                home = getattr(self, '_home_geom', None)
                if home is not None and home[1] > 1 and self.isVisible():
                    held = bool(getattr(self, '_relayouting', False))
                    self._relayouting = True
                    try:
                        self.setMinimumHeight(0)
                        self.resize(int(home[0]) or int(self.width()),
                                    int(home[1]))
                    finally:
                        self._relayouting = held
                    self._apply_honesty_hfw()
        finally:
            self._allow_sample_grow = False

    # -- commit --------------------------------------------------------------

    def _selection(self):
        spec, _note, ok = self._parsed()
        return spec if ok else None

    def _apply(self, selection):
        if selection is None:
            _spec, note, _ok = self._parsed()
            return Refusal(note or NEED_NAME)
        # The kernel check already passed for exactly this spec.
        return apply_sweep_3d_sketch_to_window(
            self._window, selection, check=False)


def open_sweep_3d_sketch_dialog(window):
    """Disabled reason on the status bar, else the modal form."""
    reason = sweep_3d_sketch_disabled_reason(window)
    if reason:
        return open_clear_dialog(window, None, disabled_reason=reason)
    dialog = Sweep3DSketchDialog(dialog_parent(window), window=window)
    return open_clear_dialog(window, dialog, disabled_reason='')
