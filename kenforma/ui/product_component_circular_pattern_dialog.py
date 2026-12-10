"""
kenforma.ui.product_component_circular_pattern_dialog
=====================================================
Ctrl+K Component Circular Pattern… form: Seed and Axis ElidedComboBox
rows plus Count, Angle, and Skip QLineEdit fields on
:class:`ClearDialogBase`.
"""

from __future__ import annotations

from PyQt6.QtWidgets import QFormLayout, QLabel, QLineEdit, QSizePolicy

from kenforma.ui.product_clear_dialog_base import ClearDialogBase, ElidedComboBox
from kenforma.ui.product_component_circular_pattern import (
    ANGLE_HINT,
    AXIS_TOOLTIP,
    AXES,
    COUNT_LABEL,
    DEFAULT_AXIS,
    DEFAULT_COUNT,
    OBJECT_NAME,
    OK_TOOLTIP,
    READY_HINT,
    SKIP_HINT,
    SKIP_LABEL,
    SKIP_TOOLTIP,
    TITLE,
    apply_component_circular_pattern_to_window,
    axis_rows,
    current_source,
    echo_angle,
    echo_count,
    echo_skip,
    instance_rows,
    strip_zwsp,
    validate_component_circular_pattern,
    wrap_note_breaks,
)


class ComponentCircularPatternDialog(ClearDialogBase):
    """Seed, axis, count, angle, and optional skip copy numbers."""

    def __init__(self, parent=None, *, window):
        super().__init__(parent)
        self._window = window
        self.setObjectName(OBJECT_NAME)
        self.setWindowTitle(TITLE)
        root, form = self._root_layout(), QFormLayout()
        form.setFieldGrowthPolicy(
            QFormLayout.FieldGrowthPolicy.ExpandingFieldsGrow)
        self._seed = self._combo('Seed')
        self._axis = self._combo('Axis')
        self._axis._sync_tooltip = lambda *_a: self._axis.setToolTip(
            AXIS_TOOLTIP)
        self._axis.setToolTip(AXIS_TOOLTIP)
        self._combos = (self._seed, self._axis)
        form.addRow(self._buddy('Seed', self._seed), self._seed)
        axis_label = self._buddy('Axis', self._axis)
        axis_label.setToolTip(AXIS_TOOLTIP)
        form.addRow(axis_label, self._axis)
        self._count = QLineEdit()
        self._count.setObjectName('componentCircularPatternCount')
        self._count.setAccessibleName(COUNT_LABEL)
        self._count.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self._count.setText(str(DEFAULT_COUNT))
        count_label = QLabel('&' + COUNT_LABEL)
        count_label.setBuddy(self._count)
        form.addRow(count_label, self._count)
        self._angle = QLineEdit()
        self._angle.setObjectName('componentCircularPatternAngle')
        self._angle.setAccessibleName('Angle (degree)')
        self._angle.setPlaceholderText(ANGLE_HINT)
        self._angle.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        angle_label = QLabel('&Angle (degree)')
        angle_label.setBuddy(self._angle)
        form.addRow(angle_label, self._angle)
        self._skip = QLineEdit()
        self._skip.setObjectName('componentCircularPatternSkip')
        self._skip.setAccessibleName(SKIP_LABEL)
        self._skip.setPlaceholderText(SKIP_HINT)
        self._skip.setToolTip(SKIP_TOOLTIP)
        self._skip.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        skip_label = QLabel('&' + SKIP_LABEL)
        skip_label.setBuddy(self._skip)
        skip_label.setToolTip(SKIP_TOOLTIP)
        form.addRow(skip_label, self._skip)
        self._skip_label = skip_label
        self._form = form
        root.addLayout(form)
        self._install_note(
            root, name=OBJECT_NAME + 'Note', accessible=TITLE + ' status')
        self._install_buttons(root, ok_tooltip=OK_TOOLTIP)
        self._fill_rows()
        for combo in self._combos:
            combo.currentIndexChanged.connect(self._refresh_validity)
        self._count.textChanged.connect(self._on_count_edited)
        self._angle.textChanged.connect(self._on_angle_edited)
        self._skip.textChanged.connect(self._on_skip_edited)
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
        self._seed.blockSignals(True)
        self._seed.clear()
        for label, value in instance_rows(self._window):
            self._seed.addItem(label, value)
        self._seed.blockSignals(False)
        if self._seed.count() > 0:
            self._seed.setCurrentIndex(0)
        self._axis.blockSignals(True)
        self._axis.clear()
        for label, value in axis_rows():
            self._axis.addItem(label, value)
        self._axis.blockSignals(False)
        z_index = AXES.index(DEFAULT_AXIS)
        if self._axis.count() > z_index:
            self._axis.setCurrentIndex(z_index)

    def _on_count_edited(self, _text='') -> None:
        self._echo_field(self._count, echo_count)
        self._refresh_validity()

    def _on_angle_edited(self, _text='') -> None:
        self._echo_field(self._angle, echo_angle)
        self._refresh_validity()

    def _on_skip_edited(self, _text='') -> None:
        self._echo_field(self._skip, echo_skip)
        self._refresh_validity()

    def _echo_field(self, widget, echo_fn) -> None:
        typed = widget.text()
        echoed = echo_fn(typed)
        if echoed != typed:
            cursor = widget.cursorPosition()
            widget.blockSignals(True)
            widget.setText(echoed)
            widget.setCursorPosition(
                max(0, cursor - (len(typed) - len(echoed))))
            widget.blockSignals(False)

    def _refresh_validity(self) -> None:
        selection = self._selection()
        seed, _axis, count_text, angle_text, skip_text = selection
        source = current_source(self._window)
        note = validate_component_circular_pattern(
            seed=seed, count_text=count_text, angle_text=angle_text,
            skip_text=skip_text, source=source)
        if note:
            self.set_status(note)
        else:
            self.set_status(READY_HINT, informational=True)
        ready = (
            self._seed.count() > 0
            and self._axis.count() > 0
            and bool(seed)
            and not note
        )
        if getattr(self, '_ok', None) is not None:
            self._ok.setEnabled(ready)

    def _selection(self):
        return (
            self._seed.currentData(),
            self._axis.currentData(),
            self._count.text(),
            self._angle.text(),
            self._skip.text(),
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
        return apply_component_circular_pattern_to_window(
            self._window, selection)
