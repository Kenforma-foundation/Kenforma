"""Clear Tolerance… form. Qt chrome; apply stays in the Qt-free product module."""

from __future__ import annotations

from kenforma.ui.form_gap import follow_chrome_gap
from kenforma.ui.picking import Refusal
from kenforma.ui.product_clear_dialog_base import (
    ClearDialogBase, ElidedComboBox, dialog_parent, open_clear_dialog,
)
from kenforma.ui.product_clear_tolerance import (
    EVERY_ON_FACE_LABEL, NEED_ROW, TITLE_CLEAR_TOLERANCE, ClearToleranceSpec,
    apply_clear_tolerance, apply_clear_tolerance_to_window,
    clear_tolerance_disabled_reason, current_source, list_tolerance_rows,
)

try:
    from PyQt6.QtCore import Qt
    from PyQt6.QtGui import QKeyEvent
    from PyQt6.QtWidgets import QCheckBox, QComboBox, QFormLayout, QLabel, QSizePolicy
    _QT = True
except ImportError:                                # pragma: no cover
    _QT = False


class ClearToleranceDialog(ClearDialogBase):
    """Pick one declared geometric tolerance and undeclare it."""

    def __init__(self, parent=None, *, source: str = '', part=None, window=None):
        if not _QT:                                # pragma: no cover
            raise ImportError('PyQt6 required')
        super().__init__(parent)
        self._window = window
        self._part = part if part is not None else getattr(window, '_last_part', None)
        self._base = source if source else (
            current_source(window) if window is not None else '')
        self.setObjectName('clearToleranceDialog')
        self.setWindowTitle(TITLE_CLEAR_TOLERANCE)
        self._build()
        self._seed()
        self._apply_chrome()
        self._refresh_validity()

    def selected_label(self) -> str:
        return self._combo.currentText()

    def selected_face(self) -> str:
        data = self._combo.currentData()
        return data[0] if data else ''

    def selected_characteristic(self):
        data = self._combo.currentData()
        return None if not data else data[1]

    def every_on_face(self) -> bool:
        return self._every.isChecked()

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        self._combo.setFocus(Qt.FocusReason.OtherFocusReason)

    def _build(self) -> None:
        root, form = self._root_layout(), QFormLayout()
        follow_chrome_gap(form, self)
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.ExpandingFieldsGrow)
        form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.DontWrapRows)
        self._combo = ElidedComboBox()
        self._combo.setObjectName('clearToleranceCombo')
        self._combo.setAccessibleName('Tolerance')
        self._combo.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self._combo.setMinimumContentsLength(8)
        self._combo.setSizeAdjustPolicy(
            QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self._form_label = QLabel('&Tolerance')
        self._form_label.setObjectName('clearToleranceFormLabel')
        self._form_label.setBuddy(self._combo)
        self._form_label.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Preferred)
        form.addRow(self._form_label, self._combo)
        root.addLayout(form)
        self._every = QCheckBox(EVERY_ON_FACE_LABEL)
        self._every.setObjectName('clearToleranceEvery')
        self._every.setAccessibleName(EVERY_ON_FACE_LABEL)
        self._every.setChecked(False)
        self._every.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self._every.setToolTip(
            'Unchecked clears only this characteristic. Checked clears '
            'every geometric tolerance on the same face.')
        root.addWidget(self._every)
        self._install_note(
            root, name='clearToleranceNote', accessible='Clear Tolerance status')
        self._install_buttons(
            root, ok_name='clearToleranceOk', cancel_name='clearToleranceCancel',
            ok_tooltip='Clear the selected tolerance and rebuild.',
            cancel_tooltip='Close without writing source or rebuilding.')
        self._combo.currentIndexChanged.connect(self._refresh_validity)
        self._every.toggled.connect(self._refresh_validity)
        self.setTabOrder(self._combo, self._every)
        self.setTabOrder(self._every, self._ok)
        self.setTabOrder(self._ok, self._cancel)
        self.resize(460, 220)
        # Constructor default size is not a user width request.
        self._requested_width = None
        self._fit_wrapped_labels()
        self._remember_empty_min_height()

    def _seed(self) -> None:
        self._combo.clear()
        for label, face, characteristic in list_tolerance_rows(self._part):
            self._combo.addItem(label, (face, characteristic))
        if self._combo.count() > 0:
            self._combo.setCurrentIndex(0)

    def _collect(self) -> tuple:
        face, characteristic = self.selected_face(), self.selected_characteristic()
        if not face or characteristic is None:
            return None, NEED_ROW
        return ClearToleranceSpec(
            face_id=face, characteristic=characteristic, every=self.every_on_face(),
        ), ''

    def _refresh_validity(self) -> None:
        spec, error = self._collect()
        if getattr(self, '_ok', None) is not None:
            self._ok.setEnabled(not error and spec is not None)
        if error:
            self.set_status(error)
        elif self._note_live or self._error:
            self.set_status('')
            self._note_live = False

    def _elide_combo_and_checkbox(self) -> None:
        from PyQt6.QtGui import QFontMetrics
        label = getattr(self, '_form_label', None)
        if label is not None:
            label.setMinimumWidth(QFontMetrics(label.font()).horizontalAdvance('Tolerance'))
        every = getattr(self, '_every', None)
        if every is None:
            return
        metrics = QFontMetrics(every.font())
        every.setToolTip(EVERY_ON_FACE_LABEL)
        every.setText(metrics.elidedText(
            EVERY_ON_FACE_LABEL, Qt.TextElideMode.ElideRight, max(1, every.width() - 28)))

    def _fit_note(self) -> None:
        self._elide_combo_and_checkbox()
        super()._fit_note()

    def _fit_wrapped_labels(self) -> None:
        self._fit_note()

    def _sync_dialog_height(self) -> None:
        super()._sync_dialog_height()

    def commit(self) -> bool:
        """Validate and write. False leaves the buffer alone."""
        spec, error = self._collect()
        if error or spec is None:
            self.set_status(error or NEED_ROW)
            self._refresh_validity()
            return False
        if self._window is not None:
            edit = apply_clear_tolerance_to_window(self._window, spec)
        else:
            edit = apply_clear_tolerance(self._base, spec)
        if isinstance(edit, Refusal):
            self.set_status(str(edit))
            return False
        self._committed = True
        self.set_status('')
        return True

    def keyPressEvent(self, event: QKeyEvent):  # noqa: N802
        if event.key() == Qt.Key.Key_Escape:
            self.reject()
            event.accept()
            return
        super().keyPressEvent(event)


def open_clear_tolerance_dialog(window, *, exec_dialog: bool = True):
    """Palette entry: open the form bound to ``window``."""
    reason = clear_tolerance_disabled_reason(window)
    if reason:
        return open_clear_dialog(window, None, disabled_reason=reason)
    dialog = ClearToleranceDialog(
        parent=dialog_parent(window), window=window,
        source=current_source(window), part=getattr(window, '_last_part', None))
    if window is not None:
        window._clear_tolerance_dialog = dialog
    return open_clear_dialog(
        window, dialog, disabled_reason='', exec_dialog=exec_dialog)


__all__ = ('ClearToleranceDialog', 'open_clear_tolerance_dialog')
