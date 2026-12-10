"""
kenforma.ui.product_width_mate_dialog
====================================
Ctrl+K Width Mate… form: six ElidedComboBox rows on
:class:`ClearDialogBase`. Official typography: FontChange then
``QTimer.singleShot(0, _fit_to_font)``; a leftover pre-show note
minimum is reset while the dialog is visible.
"""

from __future__ import annotations

from PyQt6.QtCore import QEvent, QTimer
from PyQt6.QtWidgets import QFormLayout, QLabel, QSizePolicy

from kenforma.ui.product_clear_dialog_base import ClearDialogBase, ElidedComboBox
from kenforma.ui.product_width_mate import (
    CANONICAL_FACES,
    OBJECT_NAME,
    OK_TOOLTIP,
    TITLE,
    apply_width_mate_to_window,
    current_assembly,
    face_rows,
    instance_rows,
    seed_width_mate_from_selection,
    strip_zwsp,
    validate_width_mate,
    wrap_note_breaks,
)


_NOTE_EMPTY_HEIGHT = 36
_NOTE_BUTTON_GAP = 10
_DIALOG_MIN_WIDTH = 420
# Remedy first: at 26 px / DPI 144 on a 533 px screen the note scroller
# shows only its first lines, so the action must lead (#4236 UXC F4).
_UNKNOWN_FACE = (
    "Choose a planar face for {row}. '{ident}' is not one of the six "
    "planar faces (+X, -X, +Y, -Y, +Z, -Z)."
)


class WidthMateDialog(ClearDialogBase):
    """Slot and tab components, each with two faces."""

    def __init__(self, parent=None, *, window):
        super().__init__(parent)
        self._window = window
        self._fitting = False
        self._fitting_note = False
        self._keeping_frame = False
        self._error = ''
        self.setObjectName(OBJECT_NAME)
        self.setWindowTitle(TITLE)
        self.setMinimumWidth(_DIALOG_MIN_WIDTH)
        root, form = self._root_layout(), QFormLayout()
        form.setFieldGrowthPolicy(
            QFormLayout.FieldGrowthPolicy.ExpandingFieldsGrow)
        self._slot = self._combo('Slot component')
        self._slot_face_1 = self._combo('Slot face 1')
        self._slot_face_2 = self._combo('Slot face 2')
        self._tab = self._combo('Tab component')
        self._tab_face_1 = self._combo('Tab face 1')
        self._tab_face_2 = self._combo('Tab face 2')
        self._combos = (
            self._slot, self._slot_face_1, self._slot_face_2,
            self._tab, self._tab_face_1, self._tab_face_2,
        )
        form.addRow(self._buddy('Slot component', self._slot), self._slot)
        form.addRow(self._buddy('Slot face 1', self._slot_face_1), self._slot_face_1)
        form.addRow(self._buddy('Slot face 2', self._slot_face_2), self._slot_face_2)
        form.addRow(self._buddy('Tab component', self._tab), self._tab)
        form.addRow(self._buddy('Tab face 1', self._tab_face_1), self._tab_face_1)
        form.addRow(self._buddy('Tab face 2', self._tab_face_2), self._tab_face_2)
        root.addLayout(form)
        self._install_note(
            root, name=OBJECT_NAME + 'Note', accessible=TITLE + ' status',
            scroll=True, selectable=True)
        root.addSpacing(_NOTE_BUTTON_GAP)
        self._install_buttons(root, ok_tooltip=OK_TOOLTIP)
        self._fill_rows()
        for combo in self._combos:
            combo.currentIndexChanged.connect(
                lambda _i, c=combo: self._drop_unknown_face(c))
            combo.activated.connect(
                lambda _i, c=combo: self._drop_unknown_face(c, refresh=True))
            combo.currentIndexChanged.connect(self._refresh_validity)
        self._remember_empty_min_height()
        self._apply_chrome()
        self._refresh_validity()

    def _combo(self, accessible: str) -> ElidedComboBox:
        combo = ElidedComboBox()
        combo.setAccessibleName(accessible)
        combo.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        return combo

    def _buddy(self, label: str, widget) -> QLabel:
        named = QLabel('&' + label)
        named.setBuddy(widget)
        return named

    def _fill_rows(self) -> None:
        self._unknown_faces = {}
        instances = instance_rows(self._window)
        for combo in (self._slot, self._tab):
            combo.blockSignals(True)
            combo.clear()
            for label, value in instances:
                combo.addItem(label, value)
            combo.blockSignals(False)
        if self._slot.count() > 0:
            self._slot.setCurrentIndex(0)
        if self._tab.count() > 1:
            self._tab.setCurrentIndex(1)
        elif self._tab.count() > 0:
            self._tab.setCurrentIndex(0)
        minus_x = CANONICAL_FACES.index('-X')
        plus_x = CANONICAL_FACES.index('+X')
        for first, second in (
                (self._slot_face_1, self._slot_face_2),
                (self._tab_face_1, self._tab_face_2)):
            for combo in (first, second):
                combo.blockSignals(True)
                combo.clear()
                for label, value in face_rows():
                    combo.addItem(label, value)
                combo.blockSignals(False)
            if first.count() > minus_x:
                first.setCurrentIndex(minus_x)
            if second.count() > plus_x:
                second.setCurrentIndex(plus_x)
        seed = seed_width_mate_from_selection(
            getattr(self._window, 'selection', None))
        if not seed:
            inst = str(getattr(self._window, '_selected_instance_name', '')
                       or '').strip()
            face = str(getattr(self._window, '_selected_face_identifier', '')
                       or '').strip()
            if inst:
                seed = (inst, face, '', '', '', '')
        if not seed:
            return
        inst_a, face_a1, face_a2, inst_b, face_b1, face_b2 = seed

        def _apply(combo, value) -> bool:
            if not value:
                return False
            index = combo.findData(value)
            if index >= 0:
                combo.setCurrentIndex(index)
                return True
            return False

        def _apply_face(combo, value) -> None:
            # A pick that is not one of the six canonical faces (an edge,
            # a sketch outline) refuses its slot instead of silently
            # keeping the default (#4228 UXC F2).
            if value and not _apply(combo, value):
                self._unknown_faces[combo] = value

        # Faces seed only onto the component they were picked on: a pick
        # (or stale last-pick stub) whose component is not listed leaves
        # that pair's faces at their defaults (#4228 UXC F1).
        if _apply(self._slot, inst_a):
            _apply_face(self._slot_face_1, face_a1)
            _apply_face(self._slot_face_2, face_a2)
        if _apply(self._tab, inst_b):
            _apply_face(self._tab_face_1, face_b1)
            _apply_face(self._tab_face_2, face_b2)
        if not inst_b and self._tab.currentData() == self._slot.currentData():
            for index in range(self._tab.count()):
                if self._tab.itemData(index) != self._slot.currentData():
                    self._tab.setCurrentIndex(index)
                    break

    def changeEvent(self, event):  # noqa: N802
        super().changeEvent(event)
        if event is not None and event.type() == QEvent.Type.FontChange:
            QTimer.singleShot(0, self._fit_to_font)

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        self._fit_to_font()

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        if self.isVisible():
            self._ensure_note_height()

    def _keep_frame_on_screen(self) -> None:
        """Park OK / Cancel inside availableGeometry after a live grow.

        A six-row Width Mate form plus a wrapped refusal can be taller
        than the offscreen 533×533 cell at official 26 px. Cap the
        frame to the available height by shrinking the scroll viewport,
        leaving the note label at heightForWidth so the sentence stays
        reachable, and then translate the frame back in.
        """
        if getattr(self, '_keeping_frame', False):
            return
        screen = self.screen()
        if screen is None:
            return
        self._keeping_frame = True
        try:
            available = screen.availableGeometry()
            self.setMinimumHeight(0)
            for _ in range(4):
                frame = self.frameGeometry()
                overflow = int(frame.height()) - int(available.height())
                if overflow <= 0:
                    break
                note = getattr(self, '_note', None)
                scroll = getattr(self, '_note_scroll', None)
                if scroll is not None:
                    shrunken = max(1, int(scroll.height()) - overflow)
                    scroll.setMinimumHeight(shrunken)
                    scroll.setMaximumHeight(shrunken)
                    if note is not None:
                        needed = note.heightForWidth(max(note.width(), 1))
                        if needed > 0:
                            note.setMinimumHeight(needed)
                            note.setMaximumHeight(16777215)
                elif note is not None:
                    shrunken = max(0, int(note.minimumHeight()) - overflow)
                    note.setMinimumHeight(shrunken)
                    note.setMaximumHeight(
                        max(shrunken, 1) if overflow else 16777215)
                self.resize(
                    int(self.width()), max(1, int(self.height()) - overflow))
            frame = self.frameGeometry()
            chrome_h = max(0, int(frame.height()) - int(self.height()))
            self.setMaximumHeight(max(1, int(available.height()) - chrome_h))
            frame = self.frameGeometry()
            dx = min(0, available.right() - frame.right())
            dy = min(0, available.bottom() - frame.bottom())
            dx = max(dx, available.left() - frame.left())
            dy = max(dy, available.top() - frame.top())
            if dx or dy:
                self.move(self.x() + dx, self.y() + dy)
        finally:
            self._keeping_frame = False

    def _fit_to_font(self) -> None:
        if not self.isVisible() or self._fitting:
            return
        self._fitting = True
        try:
            self.setMaximumHeight(16777215)
            note = getattr(self, '_note', None)
            scroll = getattr(self, '_note_scroll', None)
            if note is not None:
                note.setMinimumHeight(_NOTE_EMPTY_HEIGHT)
                note.setMaximumHeight(16777215)
            if scroll is not None:
                scroll.setMinimumHeight(_NOTE_EMPTY_HEIGHT)
                scroll.setMaximumHeight(16777215)
            self.adjustSize()
            # adjustSize() takes the preferred width; a user width (a
            # resize() or a drag) holds across a font or screen refit,
            # as on Path Mate and the 12 Clear dialogs (#4424 UXC MED).
            # The layout minimum still floors it and the screen cap
            # still caps it.
            user = int(getattr(self, '_user_width', 0) or 0)
            if user > 0:
                self.resize(min(user, int(self._max_available_width())),
                            int(self.height()))
            self._ensure_note_height()
            self._keep_frame_on_screen()
        finally:
            self._fitting = False

    def _ensure_note_height(self) -> None:
        if not self.isVisible() or self._fitting_note or getattr(
                self, '_keeping_frame', False):
            return
        self._fitting_note = True
        try:
            note = getattr(self, '_note', None)
            scroll = getattr(self, '_note_scroll', None)
            if note is None:
                return
            if not note.text():
                note.setMinimumHeight(_NOTE_EMPTY_HEIGHT)
                note.setMaximumHeight(_NOTE_EMPTY_HEIGHT)
                if scroll is not None:
                    scroll.setMinimumHeight(_NOTE_EMPTY_HEIGHT)
                    scroll.setMaximumHeight(_NOTE_EMPTY_HEIGHT)
                self._keep_frame_on_screen()
                return
            layout = self.layout()
            if layout is not None:
                layout.activate()
            width = max(note.width(), 1)
            needed = note.heightForWidth(width)
            if needed > 0:
                note.setMinimumHeight(needed)
                note.setMaximumHeight(16777215)
                if scroll is not None:
                    scroll.setMinimumHeight(needed)
                    scroll.setMaximumHeight(16777215)
            if layout is not None:
                layout.activate()
            hint = self.minimumSizeHint()
            target_h = max(self.height(), hint.height())
            if note.height() < max(note.minimumHeight(), needed):
                target_h = max(
                    target_h,
                    self.height() + (
                        max(note.minimumHeight(), needed) - note.height()))
            if self.height() < target_h:
                self.resize(max(self.width(), hint.width()), target_h)
            self._keep_frame_on_screen()
        finally:
            self._fitting_note = False

    def _drop_unknown_face(self, combo, *, refresh: bool = False) -> None:
        unknown = getattr(self, '_unknown_faces', None)
        if unknown and unknown.pop(combo, None) is not None and refresh:
            self._refresh_validity()

    def _unknown_face_note(self) -> str:
        for combo in self._combos:
            ident = (getattr(self, '_unknown_faces', None) or {}).get(combo)
            if ident:
                return _UNKNOWN_FACE.format(
                    ident=ident, row=combo.accessibleName())
        return ''

    def _refresh_validity(self) -> None:
        inst_a, face_a1, face_a2, inst_b, face_b1, face_b2 = self._selection()
        note = self._unknown_face_note() or validate_width_mate(
            inst_a=inst_a, inst_b=inst_b,
            face_a1=face_a1, face_a2=face_a2,
            face_b1=face_b1, face_b2=face_b2,
            assembly=current_assembly(self._window))
        self.set_status(note)
        ready = (
            all(combo.count() > 0 for combo in self._combos)
            and bool(inst_a) and bool(inst_b)
            and not note
        )
        if getattr(self, '_ok', None) is not None:
            self._ok.setEnabled(ready)

    def _selection(self):
        return (
            self._slot.currentData(),
            self._slot_face_1.currentData(),
            self._slot_face_2.currentData(),
            self._tab.currentData(),
            self._tab_face_1.currentData(),
            self._tab_face_2.currentData(),
        )

    def set_status(self, text: str, *, informational: bool = False) -> None:
        """Wrap the note for layout; tooltip / ``_error`` stay copyable."""
        clean = strip_zwsp(text or '')
        super().set_status(
            wrap_note_breaks(clean), informational=informational)
        self._error = '' if informational else clean
        note = getattr(self, '_note', None)
        if note is not None:
            note.setToolTip(clean)
        if self.isVisible():
            self._keep_frame_on_screen()

    def _apply(self, selection):
        return apply_width_mate_to_window(self._window, selection)
