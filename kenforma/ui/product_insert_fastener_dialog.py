"""
kenforma.ui.product_insert_fastener_dialog
==========================================
Ctrl+K Insert Fastener… form on :class:`ClearDialogBase`.

Component (components with their own script variable and at least one
hole), Hole (that component's holes), Standard, Size and Length (from
the fastener catalogue; Length is off for a washer) and an optional
Name. The first viewport pick on a hole seeds Component and Hole, and
Size and Length start from the hole. The real ``insert_fastener`` and
``solve_assembly`` run on a copy of the assembly on every edit, so OK is
enabled exactly when the line it writes seats; a washer or head wider
than the counterbore keeps OK off. The note sits in a scroll area so
OK / Cancel stay on screen while it keeps heightForWidth. OK is the only
write (one undo step); Cancel / Esc write nothing.
"""

from __future__ import annotations

from PyQt6.QtCore import QSize, Qt
from PyQt6.QtGui import QFontMetrics
from PyQt6.QtWidgets import QFormLayout, QHBoxLayout, QLabel, QLayout, QLineEdit, QSizePolicy

from kenforma.ui.picking import Refusal
from kenforma.ui.product_clear_dialog_base import (
    ClearDialogBase, ElidedComboBox, dialog_parent, open_clear_dialog,
)
from kenforma.ui.product_insert_fastener import (
    NEED_HOLE,
    OK_TOOLTIP,
    TITLE_INSERT_FASTENER,
    apply_insert_fastener_to_window,
    component_rows,
    default_length,
    default_size,
    insert_fastener_disabled_reason,
    is_washer,
    lengths_for,
    preflight_insert_fastener,
    ready_note,
    seed_from_selection,
    sizes_for,
    standard_text,
    standards,
    validate_insert_fastener,
)
from kenforma.ui.product_symmetric_mate import current_assembly

OBJECT_NAME = 'InsertFastenerDialog'
LENGTH_OFF = 'none (washer)'
# Opening width at 13 px (the base re-derives it at other sizes).
MIN_WIDTH_13PX = 380


def _mm(value) -> str:
    text = f'{float(value):.3f}'.rstrip('0').rstrip('.')
    return text or '0'


class _SqueezeCombo(ElidedComboBox):
    """Expanding combo whose 26 px minimum is not the longest catalogue item."""

    def minimumSizeHint(self):  # noqa: N802
        base = super().minimumSizeHint()
        floor = max(32, int(self.minimumWidth() or 32))
        return QSize(floor, int(base.height()))


class InsertFastenerDialog(ClearDialogBase):
    """One ``asm.insert_fastener(...)`` line. Create only."""

    def __init__(self, parent=None, *, window):
        super().__init__(parent)
        self._window = window
        self._assembly = current_assembly(window)
        self._rows = component_rows(window)
        self._check_cache: dict = {}
        self._filling = False
        self.setObjectName(OBJECT_NAME)
        self.setWindowTitle(TITLE_INSERT_FASTENER.rstrip('\u2026'))
        root, form = self._root_layout(), QFormLayout()
        form.setFieldGrowthPolicy(
            QFormLayout.FieldGrowthPolicy.ExpandingFieldsGrow)
        form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.DontWrapRows)
        # Four rows at 26 px / DPI 144 leave ~3 px less than the ready
        # note's hfw; a tighter vertical gap keeps the note off a bar.
        form.setVerticalSpacing(4)

        self._inst_combo = self._combo('Component', squeeze=True)
        for name, _var, _holes in self._rows:
            self._inst_combo.addItem(name, name)
        self._hole_combo = self._combo('Hole', squeeze=True)
        # Paired rows (component + hole, size + length) keep the form at
        # four rows so it fits 533 px at 26 px / DPI 144 without a body
        # scroll.
        self._add_pair(form, '&Component', self._inst_combo, '&Hole',
                       self._hole_combo)
        self._std_combo = self._combo('Standard')
        for std in standards():
            self._std_combo.addItem(standard_text(std), std)
        self._add_row(form, '&Standard', self._std_combo)
        self._size_combo = self._combo('Size', squeeze=True)
        self._length_combo = self._combo('Length (mm)', squeeze=True)
        # Size combo stretch absorbs a 533 px squeeze; Length keeps its
        # sizeHint so '&Length (mm)' is not clipped at 26 px / DPI 144.
        self._add_pair(form, 'Si&ze', self._size_combo, '&Length (mm)',
                       self._length_combo)
        self._name = QLineEdit()
        self._name.setObjectName(OBJECT_NAME + 'Name')
        self._name.setAccessibleName('Name')
        self._name.setPlaceholderText('automatic')
        self._name.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self._add_row(form, '&Name', self._name)

        root.addLayout(form)
        self._install_note(
            root, name=OBJECT_NAME + 'Note',
            accessible=TITLE_INSERT_FASTENER.rstrip('\u2026') + ' status',
            scroll=True, selectable=True)
        self._note.setTextFormat(Qt.TextFormat.PlainText)
        self._install_buttons(root, ok_tooltip=OK_TOOLTIP)

        row, hole = seed_from_selection(
            getattr(window, 'selection', None), self._rows)
        self._filling = True
        try:
            self._inst_combo.setCurrentIndex(row)
            self._fill_holes(hole)
            self._std_combo.setCurrentIndex(0)
            self._fill_sizes()
        finally:
            self._filling = False
        self._inst_combo.currentIndexChanged.connect(self._component_changed)
        self._hole_combo.currentIndexChanged.connect(self._hole_changed)
        self._std_combo.currentIndexChanged.connect(self._standard_changed)
        self._size_combo.currentIndexChanged.connect(self._size_changed)
        self._length_combo.currentIndexChanged.connect(self._refresh_validity)
        self._name.textChanged.connect(self._refresh_validity)
        self._remember_empty_min_height()
        self._apply_chrome()
        self._refresh_validity()
        self.resize(MIN_WIDTH_13PX,
                    max(1, int(self.minimumSizeHint().height())))

    def _apply_chrome(self) -> None:
        super()._apply_chrome()
        self._lock_form_label_widths()

    # -- build ---------------------------------------------------------------

    def _combo(self, accessible: str, *, squeeze: bool = False) -> ElidedComboBox:
        combo = _SqueezeCombo() if squeeze else ElidedComboBox()
        combo.setObjectName(OBJECT_NAME + accessible.split(' ')[0])
        combo.setAccessibleName(accessible)
        combo.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        if squeeze:
            combo.setMinimumContentsLength(1)
            combo.setMinimumWidth(32)
        return combo

    @staticmethod
    def _form_label(text: str, buddy) -> QLabel:
        label = QLabel(text)
        label.setBuddy(buddy)
        label.setSizePolicy(
            QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Fixed)
        return label

    def _lock_form_label_widths(self) -> None:
        """Keep form labels at the current font's advance, not sizeHint.

        ``QLabel.sizeHint()`` can still report a 26 px width after a live
        26→13 change even when ``minimumWidth`` is already 0. Measure
        from ``QFontMetrics(label.font())`` so the lock follows the font.
        """
        note = getattr(self, '_note', None)
        for label in self.findChildren(QLabel):
            if label is note or not str(label.text() or '') or label.wordWrap():
                continue
            if label.buddy() is None:
                continue
            shown = str(label.text() or '').replace('&', '', 1)
            advance = int(QFontMetrics(label.font()).horizontalAdvance(shown))
            margins = label.contentsMargins()
            need = advance + int(margins.left()) + int(margins.right())
            label.setMinimumWidth(need)
            label.setSizePolicy(
                QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Fixed)

    @staticmethod
    def _add_pair(form, text: str, field, second_text: str, second) -> None:
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        second_label = InsertFastenerDialog._form_label(second_text, second)
        row.addWidget(field, 1)
        row.addWidget(second_label, 0)
        row.addWidget(second, 1)
        label = InsertFastenerDialog._form_label(text, field)
        form.addRow(label, row)

    @staticmethod
    def _add_row(form, text: str, field) -> None:
        form.addRow(InsertFastenerDialog._form_label(text, field), field)

    # -- state ---------------------------------------------------------------

    def chosen_instance(self) -> str:
        return str(self._inst_combo.currentData() or '')

    def chosen_hole(self) -> str:
        return str(self._hole_combo.currentData() or '')

    def chosen_standard(self) -> str:
        return str(self._std_combo.currentData() or '')

    def chosen_size(self) -> str:
        return str(self._size_combo.currentData() or '')

    def chosen_length(self):
        data = self._length_combo.currentData()
        return None if data is None else float(data)

    def _chosen_part(self):
        name = self.chosen_instance()
        if self._assembly is None or not name:
            return None
        try:
            return self._assembly.get_instance(name).part
        except Exception:
            return None

    def _fill_holes(self, index: int = 0) -> None:
        self._hole_combo.blockSignals(True)
        try:
            self._hole_combo.clear()
            row = self._inst_combo.currentIndex()
            holes = self._rows[row][2] if 0 <= row < len(self._rows) else ()
            for hole in holes:
                self._hole_combo.addItem(hole, hole)
            self._hole_combo.setCurrentIndex(
                index if 0 <= index < len(holes) else (0 if holes else -1))
        finally:
            self._hole_combo.blockSignals(False)

    def _fill_sizes(self) -> None:
        std = self.chosen_standard()
        size = default_size(std, self._chosen_part(), self.chosen_hole())
        self._size_combo.blockSignals(True)
        try:
            self._size_combo.clear()
            for value in sizes_for(std):
                self._size_combo.addItem(value, value)
            self._size_combo.setCurrentIndex(
                max(0, self._size_combo.findData(size)))
        finally:
            self._size_combo.blockSignals(False)
        self._fill_lengths()

    def _fill_lengths(self) -> None:
        std, size = self.chosen_standard(), self.chosen_size()
        self._length_combo.blockSignals(True)
        try:
            self._length_combo.clear()
            if is_washer(std):
                self._length_combo.addItem(LENGTH_OFF, None)
                self._length_combo.setEnabled(False)
            else:
                self._length_combo.setEnabled(True)
                for value in lengths_for(std, size):
                    self._length_combo.addItem(_mm(value), value)
                seed = default_length(
                    std, size, self._chosen_part(), self.chosen_hole())
                self._length_combo.setCurrentIndex(
                    max(0, self._length_combo.findData(seed)))
        finally:
            self._length_combo.blockSignals(False)

    def _component_changed(self, *_args) -> None:
        self._fill_holes(0)
        self._fill_sizes()
        self._refresh_validity()

    def _hole_changed(self, *_args) -> None:
        self._fill_sizes()
        self._refresh_validity()

    def _standard_changed(self, *_args) -> None:
        self._fill_sizes()
        self._refresh_validity()

    def _size_changed(self, *_args) -> None:
        self._fill_lengths()
        self._refresh_validity()

    def _parsed(self):
        """``(spec, note, ok)``. ``note`` is a refusal or the ready line."""
        spec, error = validate_insert_fastener(
            instance=self.chosen_instance(), hole=self.chosen_hole(),
            standard=self.chosen_standard(), size=self.chosen_size(),
            length=self.chosen_length(), name=self._name.text())
        if spec is None:
            return None, error or NEED_HOLE, False
        if spec not in self._check_cache:
            self._check_cache[spec] = preflight_insert_fastener(
                self._assembly, spec)
        refusal, name, below = self._check_cache[spec]
        if refusal:
            return None, refusal, False
        return spec, ready_note(spec, name, below), True

    def _refresh_validity(self, *_args) -> None:
        frame = self.frameGeometry()
        self._anchored_bottom = (
            frame.y() + frame.height() if self.isVisible() else None)
        try:
            if getattr(self, '_filling', False):
                return
            spec, note, ok = self._parsed()
            self.set_status(note or '', informational=bool(ok))
            if getattr(self, '_ok', None) is not None:
                self._ok.setEnabled(bool(ok))
            self._keep_bottom_edge()
            self._keep_frame_on_screen()
        finally:
            self._anchored_bottom = None

    def _keep_bottom_edge(self) -> None:
        """Grow upward while a typed value re-fits the note (OK stays put)."""
        bottom = getattr(self, '_anchored_bottom', None)
        if bottom is None or not self.isVisible():
            return
        frame = self.frameGeometry()
        dy = bottom - (frame.y() + frame.height())
        if dy:
            self.move(self.x(), self.y() + dy)
        self._keep_frame_on_screen()

    # -- fit -----------------------------------------------------------------

    def _keep_form_unwrapped(self) -> None:
        keep = QFormLayout.RowWrapPolicy.DontWrapRows
        for form in self.findChildren(QFormLayout):
            form.setRowWrapPolicy(keep)

    def _sync_form_wrap(self) -> None:
        super()._sync_form_wrap()
        self._keep_form_unwrapped()

    def _prefer_unwrapped_width(self) -> None:
        super()._prefer_unwrapped_width()
        self._keep_form_unwrapped()
        self._fill_width_to_cell()

    def _fill_width_to_cell(self) -> None:
        """On a 533 px cell, use the screen width so the ready note stays one wrap."""
        if not self.isVisible() or not self._font_is_above_13px():
            return
        max_w, _max_h = self._available_client_size()
        if max_w > 540 or max_w <= 1:
            return
        if int(self.width()) < int(max_w):
            self.resize(int(max_w), max(1, int(self.height())))

    def _fit_note(self) -> None:
        self._lock_form_label_widths()
        self._keep_form_unwrapped()
        super()._fit_note()
        if getattr(self, '_keeping_fastener_frame', False):
            return
        self._keeping_fastener_frame = True
        try:
            if self.isVisible():
                self._fill_width_to_cell()
                self._cap_note_scroll_to_screen()
                self._keep_frame_on_screen()
                self._cap_note_scroll_to_screen()
        finally:
            self._keeping_fastener_frame = False

    def _keep_frame_on_screen(self) -> None:
        """Cap height to availableGeometry, then park the frame inside it."""
        super()._keep_frame_on_screen()
        if not getattr(self, '_keeping_frame', False):
            self._clamp_frame_to_available()

    def _clamp_frame_to_available(self) -> None:
        """Move up/left and cap size so the frame stays in availableGeometry."""
        if getattr(self, '_clamping_fastener_frame', False):
            return
        screen = self.screen()
        if screen is None or not self.isVisible():
            return
        self._clamping_fastener_frame = True
        try:
            available = screen.availableGeometry()
            frame = self.frameGeometry()
            chrome_w = max(0, int(frame.width()) - int(self.width()))
            chrome_h = max(0, int(frame.height()) - int(self.height()))
            max_w = max(1, int(available.width()) - chrome_w)
            max_h = max(1, int(available.height()) - chrome_h)
            new_w = min(int(self.width()), max_w)
            new_h = min(int(self.height()), max_h)
            if new_h < int(self.minimumHeight() or 0):
                self.setMinimumHeight(new_h)
            if new_w < int(self.minimumWidth() or 0):
                self.setMinimumWidth(new_w)
            if (new_w, new_h) != (int(self.width()), int(self.height())):
                root = self.layout()
                if root is not None:
                    root.setSizeConstraint(
                        QLayout.SizeConstraint.SetNoConstraint)
                self.resize(new_w, new_h)
                self._cap_note_scroll_to_screen()
            body = getattr(self, '_body_scroll', None)
            if body is not None:
                mx = int(body.maximumHeight())
                if int(body.minimumHeight()) > mx:
                    body.setMinimumHeight(max(0, mx))
            frame = self.frameGeometry()
            dx = dy = 0
            avail_right = available.x() + available.width()
            avail_bottom = available.y() + available.height()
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
        finally:
            self._clamping_fastener_frame = False

    def _fill_scrolled_frame_body(self, max_w: int, max_h: int) -> None:
        super()._fill_scrolled_frame_body(max_w, max_h)
        body = getattr(self, '_body_scroll', None)
        if body is not None:
            mx = int(body.maximumHeight())
            if int(body.minimumHeight()) > mx:
                body.setMinimumHeight(max(0, mx))

    @staticmethod
    def _note_viewport_pad(scroll) -> int:
        """Pixels the scroller is taller than its viewport (frame / pad)."""
        view = scroll.viewport()
        sh = int(scroll.height())
        vh = int(view.height()) if view is not None else 0
        if sh > 1 and vh > 1 and sh >= vh:
            return sh - vh
        return max(0, 2 * int(scroll.frameWidth()))

    def _cap_note_scroll_to_screen(self) -> None:
        """Keep the ready note's hfw on screen; scroll only a long refusal."""
        if getattr(self, '_capping_note_scroll', False):
            return
        scroll = getattr(self, '_note_scroll', None)
        note = getattr(self, '_note', None)
        if scroll is None or note is None or not self.isVisible():
            return
        self._capping_note_scroll = True
        try:
            note.setMaximumHeight(16777215)
            needed = 0
            if note.text():
                needed = int(self.note_needed_height() or 0)
                if needed:
                    note.setMinimumHeight(max(int(note.minimumHeight()), needed))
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
            leftover = max(1, int(max_h) - form_h - btn_h - pad_h)
            view_pad = self._note_viewport_pad(scroll)
            shown = (needed + view_pad) if needed else 0
            if needed and shown > leftover:
                scroll.setMinimumHeight(leftover)
                scroll.setMaximumHeight(leftover)
            elif shown:
                scroll.setMinimumHeight(shown)
                scroll.setMaximumHeight(16777215)
            else:
                scroll.setMinimumHeight(0)
                scroll.setMaximumHeight(0)
        finally:
            self._capping_note_scroll = False


    # -- commit --------------------------------------------------------------

    def _selection(self):
        spec, _note, ok = self._parsed()
        return spec if ok else None

    def _apply(self, selection):
        if selection is None:
            _spec, note, _ok = self._parsed()
            return Refusal(note or NEED_HOLE)
        return apply_insert_fastener_to_window(self._window, selection)


def open_insert_fastener_dialog(window):
    """Disabled reason on the status bar, else the modal form."""
    reason = insert_fastener_disabled_reason(window)
    if reason:
        return open_clear_dialog(window, None, disabled_reason=reason)
    dialog = InsertFastenerDialog(dialog_parent(window), window=window)
    return open_clear_dialog(window, dialog, disabled_reason='')


__all__ = ('OBJECT_NAME', 'InsertFastenerDialog', 'open_insert_fastener_dialog')
