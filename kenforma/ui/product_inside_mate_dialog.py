"""
kenforma.ui.product_inside_mate_dialog
======================================
Ctrl+K Inside Mate… form: four ElidedComboBox rows and a Clearance
QLineEdit on :class:`ClearDialogBase`.
"""

from __future__ import annotations

from PyQt6.QtWidgets import QFormLayout, QLabel, QLineEdit, QSizePolicy

from kenforma.ui.product_clear_dialog_base import ClearDialogBase, ElidedComboBox
from kenforma.ui.product_inside_mate import (
    CANONICAL_FACES,
    OBJECT_NAME,
    OK_TOOLTIP,
    TITLE,
    apply_inside_mate_to_window,
    current_assembly,
    current_source,
    display_length_unit,
    echo_clearance,
    face_rows,
    instance_rows,
    strip_zwsp,
    validate_inside_mate,
    wrap_note_breaks,
)


class InsideMateDialog(ClearDialogBase):
    """Fixed / Moving component and face, plus optional Clearance."""

    def __init__(self, parent=None, *, window):
        super().__init__(parent)
        self._window = window
        self.setObjectName(OBJECT_NAME)
        self.setWindowTitle(TITLE)
        source = current_source(window)
        unit = display_length_unit(source)
        root, form = self._root_layout(), QFormLayout()
        form.setFieldGrowthPolicy(
            QFormLayout.FieldGrowthPolicy.ExpandingFieldsGrow)
        self._fixed = self._combo('Fixed component')
        self._fixed_face = self._combo('Fixed face')
        self._moving = self._combo('Moving component')
        self._moving_face = self._combo('Moving face')
        self._combos = (
            self._fixed, self._fixed_face, self._moving, self._moving_face,
        )
        form.addRow(self._buddy('Fixed component', self._fixed), self._fixed)
        form.addRow(self._buddy('Fixed face', self._fixed_face), self._fixed_face)
        form.addRow(
            self._buddy('Moving component', self._moving), self._moving)
        form.addRow(
            self._buddy('Moving face', self._moving_face), self._moving_face)
        self._clearance = QLineEdit()
        self._clearance.setObjectName('insideMateClearance')
        self._clearance.setAccessibleName(f'Clearance ({unit})')
        self._clearance.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        clearance_label = QLabel(f'&Clearance ({unit})')
        clearance_label.setBuddy(self._clearance)
        form.addRow(clearance_label, self._clearance)
        root.addLayout(form)
        self._install_note(
            root, name=OBJECT_NAME + 'Note', accessible=TITLE + ' status')
        self._install_buttons(root, ok_tooltip=OK_TOOLTIP)
        self._fill_rows()
        for combo in self._combos:
            combo.currentIndexChanged.connect(self._refresh_validity)
        self._clearance.textChanged.connect(self._on_clearance_edited)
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
        instances = instance_rows(self._window)
        for combo in (self._fixed, self._moving):
            combo.blockSignals(True)
            combo.clear()
            for label, value in instances:
                combo.addItem(label, value)
            combo.blockSignals(False)
        if self._fixed.count() > 0:
            self._fixed.setCurrentIndex(0)
        if self._moving.count() > 1:
            self._moving.setCurrentIndex(1)
        elif self._moving.count() > 0:
            self._moving.setCurrentIndex(0)
        for combo in (self._fixed_face, self._moving_face):
            combo.blockSignals(True)
            combo.clear()
            for label, value in face_rows():
                combo.addItem(label, value)
            combo.blockSignals(False)
        plus_z = CANONICAL_FACES.index('+Z')
        minus_z = CANONICAL_FACES.index('-Z')
        if self._fixed_face.count() > plus_z:
            self._fixed_face.setCurrentIndex(plus_z)
        if self._moving_face.count() > minus_z:
            self._moving_face.setCurrentIndex(minus_z)

    def _on_clearance_edited(self, _text='') -> None:
        typed = self._clearance.text()
        echoed = echo_clearance(typed)
        if echoed != typed:
            cursor = self._clearance.cursorPosition()
            self._clearance.blockSignals(True)
            self._clearance.setText(echoed)
            self._clearance.setCursorPosition(max(0, cursor - (len(typed) - len(echoed))))
            self._clearance.blockSignals(False)
        self._refresh_validity()

    def _refresh_validity(self) -> None:
        selection = self._selection()
        inst_a, face_a, inst_b, face_b, clearance_text = selection
        source = current_source(self._window)
        unit = display_length_unit(source)
        note = validate_inside_mate(
            inst_a=inst_a, inst_b=inst_b,
            face_a=face_a, face_b=face_b,
            assembly=current_assembly(self._window),
            clearance_text=clearance_text, unit=unit, source=source)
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
            self._fixed.currentData(),
            self._fixed_face.currentData(),
            self._moving.currentData(),
            self._moving_face.currentData(),
            self._clearance.text(),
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

    def _apply(self, selection):
        return apply_inside_mate_to_window(self._window, selection)
