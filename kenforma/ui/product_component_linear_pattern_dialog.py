"""
kenforma.ui.product_component_linear_pattern_dialog
===================================================
Ctrl+K Component Linear Pattern… form: Seed and Direction
ElidedComboBox rows plus Spacing, Count, and an optional second
axis on :class:`ClearDialogBase`.
"""

from __future__ import annotations

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QFontMetrics
from PyQt6.QtWidgets import QFormLayout, QLabel, QLineEdit, QSizePolicy

from kenforma.ui._pattern_total import (
    OPTIONAL_CUE,
    TOTAL_LABEL,
    TOTAL_UNKNOWN,
    total_text,
)
from kenforma.ui.product_clear_dialog_base import ClearDialogBase, ElidedComboBox
from kenforma.ui.product_component_linear_pattern import (
    COUNT_2_LABEL,
    COUNT_LABEL,
    DEFAULT_COUNT,
    DEFAULT_COUNT_2,
    DIRECTIONS,
    GRID_TOO_MANY,
    OBJECT_NAME,
    OK_TOOLTIP,
    SECOND_DIRECTION_LABEL,
    SECOND_NONE,
    SPACING_2_HINT,
    SPACING_HINT,
    TITLE,
    apply_component_linear_pattern_to_window,
    current_source,
    direction_rows,
    display_length_unit,
    echo_count,
    echo_count_2,
    echo_spacing,
    echo_spacing_2,
    instance_rows,
    second_axis_on,
    second_direction_rows,
    strip_zwsp,
    validate_component_linear_pattern,
    wrap_note_breaks,
)


class ComponentLinearPatternDialog(ClearDialogBase):
    """Seed component, first axis, and optional second-axis grid."""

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
        self._form = form
        self._seed = self._combo('Seed')
        self._direction = self._combo('Direction')
        self._direction_2 = self._combo(SECOND_DIRECTION_LABEL)
        self._combos = (self._seed, self._direction, self._direction_2)
        form.addRow(self._buddy('Seed', self._seed), self._seed)
        form.addRow(self._buddy('Direction', self._direction), self._direction)
        self._spacing = QLineEdit()
        self._spacing.setObjectName('componentLinearPatternSpacing')
        self._spacing.setAccessibleName(f'Spacing ({unit})')
        self._spacing.setPlaceholderText(SPACING_HINT)
        self._spacing.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        spacing_label = QLabel(f'&Spacing ({unit})')
        spacing_label.setBuddy(self._spacing)
        form.addRow(spacing_label, self._spacing)
        self._count = QLineEdit()
        self._count.setObjectName('componentLinearPatternCount')
        self._count.setAccessibleName(COUNT_LABEL)
        self._count.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self._count.setText(str(DEFAULT_COUNT))
        count_label = QLabel('&' + COUNT_LABEL)
        count_label.setBuddy(self._count)
        form.addRow(count_label, self._count)
        form.addRow(
            self._buddy(
                SECOND_DIRECTION_LABEL + OPTIONAL_CUE, self._direction_2),
            self._direction_2)
        self._spacing_2 = QLineEdit()
        self._spacing_2.setObjectName('componentLinearPatternSpacing2')
        self._spacing_2.setAccessibleName(f'Second spacing ({unit})')
        self._spacing_2.setPlaceholderText(SPACING_2_HINT)
        self._spacing_2.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        spacing_2_label = QLabel(f'&Second spacing ({unit})')
        spacing_2_label.setBuddy(self._spacing_2)
        form.addRow(spacing_2_label, self._spacing_2)
        self._count_2 = QLineEdit()
        self._count_2.setObjectName('componentLinearPatternCount2')
        self._count_2.setAccessibleName(COUNT_2_LABEL)
        self._count_2.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self._count_2.setText(str(DEFAULT_COUNT_2))
        count_2_label = QLabel('&' + COUNT_2_LABEL)
        count_2_label.setBuddy(self._count_2)
        form.addRow(count_2_label, self._count_2)
        self._total = QLabel()
        self._total.setObjectName('componentLinearPatternTotal')
        self._total.setAccessibleName(TOTAL_LABEL)
        self._total.setWordWrap(True)
        self._total.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse)
        total_policy = QSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)
        total_policy.setHeightForWidth(True)
        self._total.setSizePolicy(total_policy)
        self._total_label = QLabel(TOTAL_LABEL)
        form.addRow(self._total_label, self._total)
        self._spacing_label = spacing_label
        self._count_label = count_label
        self._direction_2_label = form.labelForField(self._direction_2)
        self._spacing_2_label = spacing_2_label
        self._count_2_label = count_2_label
        root.addLayout(form)
        self._install_note(
            root, name=OBJECT_NAME + 'Note', accessible=TITLE + ' status')
        self._install_buttons(root, ok_tooltip=OK_TOOLTIP)
        self._fill_rows()
        self._seed.currentIndexChanged.connect(self._refresh_validity)
        self._direction.currentIndexChanged.connect(self._refresh_validity)
        self._direction_2.currentIndexChanged.connect(self._on_direction_2)
        self._spacing.textChanged.connect(self._on_spacing_edited)
        self._count.textChanged.connect(self._on_count_edited)
        self._spacing_2.textChanged.connect(self._on_spacing_2_edited)
        self._count_2.textChanged.connect(self._on_count_2_edited)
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
        self._seed.blockSignals(True)
        self._seed.clear()
        for label, value in instances:
            self._seed.addItem(label, value)
        self._seed.blockSignals(False)
        if self._seed.count() > 0:
            self._seed.setCurrentIndex(0)
        self._direction.blockSignals(True)
        self._direction.clear()
        for label, value in direction_rows():
            self._direction.addItem(label, value)
        self._direction.blockSignals(False)
        plus_x = DIRECTIONS.index('+X')
        if self._direction.count() > plus_x:
            self._direction.setCurrentIndex(plus_x)
        self._direction_2.blockSignals(True)
        self._direction_2.clear()
        for label, value in second_direction_rows():
            self._direction_2.addItem(label, value)
        none_index = 0
        for index in range(self._direction_2.count()):
            if self._direction_2.itemData(index) == SECOND_NONE:
                none_index = index
                break
        self._direction_2.setCurrentIndex(none_index)
        self._direction_2.blockSignals(False)
        self._sync_second_axis()

    def _sync_second_axis(self) -> None:
        on = second_axis_on(self._direction_2.currentData())
        self._spacing_2.setEnabled(on)
        self._count_2.setEnabled(on)

    def _echo_line(self, edit, echo_fn) -> None:
        typed = edit.text()
        echoed = echo_fn(typed)
        if echoed != typed:
            cursor = edit.cursorPosition()
            edit.blockSignals(True)
            edit.setText(echoed)
            edit.setCursorPosition(max(0, cursor - (len(typed) - len(echoed))))
            edit.blockSignals(False)

    def _on_direction_2(self, _index=0) -> None:
        self._sync_second_axis()
        self._refresh_validity()

    def _on_spacing_edited(self, _text='') -> None:
        self._echo_line(self._spacing, echo_spacing)
        self._refresh_validity()

    def _on_count_edited(self, _text='') -> None:
        self._echo_line(self._count, echo_count)
        self._refresh_validity()

    def _on_spacing_2_edited(self, _text='') -> None:
        self._echo_line(self._spacing_2, echo_spacing_2)
        self._refresh_validity()

    def _on_count_2_edited(self, _text='') -> None:
        self._echo_line(self._count_2, echo_count_2)
        self._refresh_validity()

    def _refresh_validity(self) -> None:
        selection = self._selection()
        (seed, direction, spacing_text, count_text,
         direction_2, spacing_2_text, count_2_text) = selection
        source = current_source(self._window)
        unit = display_length_unit(source)
        note = validate_component_linear_pattern(
            seed=seed or '', spacing_text=spacing_text,
            count_text=count_text, unit=unit, source=source,
            direction=direction or '', direction_2=direction_2 or '',
            spacing_2_text=spacing_2_text, count_2_text=count_2_text)
        if getattr(self, '_total', None) is not None:
            if note and note != GRID_TOO_MANY:
                shown = TOTAL_UNKNOWN
            else:
                shown = total_text(
                    count_text, direction_2 or '', count_2_text)
            self._total.setText(strip_zwsp(shown))
        self.set_status(note)
        if getattr(self, '_total', None) is not None:
            self._fit_total()
        ready = (
            all(combo.count() > 0 for combo in self._combos)
            and bool(seed)
            and not note
        )
        if getattr(self, '_ok', None) is not None:
            self._ok.setEnabled(ready)

    def _fit_total(self) -> None:
        """Give Total enough height for wrap, like ``ClearDialogBase._fit_note``."""
        total = getattr(self, '_total', None)
        if total is None or getattr(self, '_fitting_total', False):
            return
        self._fitting_total = True
        try:
            for _ in range(4):
                if self.layout() is not None:
                    self.layout().activate()
                span = int(total.width())
                if span <= 1:
                    return
                flags = int(
                    Qt.TextFlag.TextWordWrap
                    | Qt.AlignmentFlag.AlignLeft
                    | Qt.AlignmentFlag.AlignTop)
                bounds = QFontMetrics(total.font()).boundingRect(
                    0, 0, span, 10000, flags, total.text())
                needed = max(
                    int(total.heightForWidth(span) or 0),
                    int(bounds.height()),
                    0,
                )
                if int(total.minimumHeight()) == needed:
                    break
                total.setMinimumHeight(needed)
                self._apply_layout_height()
        finally:
            self._fitting_total = False

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._fit_total()

    def _selection(self):
        return (
            self._seed.currentData(),
            self._direction.currentData(),
            self._spacing.text(),
            self._count.text(),
            self._direction_2.currentData(),
            self._spacing_2.text(),
            self._count_2.text(),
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
        return apply_component_linear_pattern_to_window(self._window, selection)
