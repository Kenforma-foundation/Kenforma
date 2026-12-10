"""Clear Datum… form. Qt chrome; apply stays in the Qt-free product module."""

from __future__ import annotations

from kenforma.ui.form_gap import follow_chrome_gap
from kenforma.ui.picking import Refusal
from kenforma.ui.product_clear_dialog_base import (
    ClearDialogBase, ElidedComboBox, dialog_parent, open_clear_dialog,
)
from kenforma.ui.product_clear_datum import (
    TITLE, UNCHANGED, apply_clear_datum_to_window, clear_datum_disabled_reason,
    current_source, datum_combo_label, datum_rows, letter_key, targets_note,
    used_by_tolerance_message,
)

try:
    from PyQt6.QtWidgets import QComboBox, QFormLayout, QLabel, QSizePolicy
    _QT = True
except ImportError:                                # pragma: no cover
    _QT = False

_MIN_WIDTH = 460


class ClearDatumDialog(ClearDialogBase):
    """Pick a declared datum letter and undeclare it."""

    def __init__(self, parent=None, *, source: str = '', part=None, window=None):
        if not _QT:                                # pragma: no cover
            raise ImportError('PyQt6 required')
        super().__init__(parent)
        self._window = window
        self._part = part if part is not None else getattr(window, '_last_part', None)
        self._base = source if source else (
            current_source(window) if window is not None else '')
        self.setObjectName('clearDatumDialog')
        self.setWindowTitle(TITLE)
        self.setMinimumWidth(_MIN_WIDTH)
        self._build()
        self._seed()
        self._refresh_validity()

    def selected_letter(self) -> str:
        data = self._letter.currentData()
        if data:
            return letter_key(data)
        return letter_key(self._letter.currentText().split('—', 1)[0])

    def current_datum_label(self) -> str:
        return str(self._letter.currentText() or '')

    def targets_text(self) -> str:
        return str(self._targets.text() or '')

    def targets_visible(self) -> bool:
        return bool(self._targets.isVisible())

    def set_letter(self, letter: str) -> None:
        index = self._letter.findData(letter_key(letter))
        if index >= 0:
            self._letter.setCurrentIndex(index)

    def _build(self) -> None:
        self._apply_chrome()
        root, form = self._root_layout(), QFormLayout()
        follow_chrome_gap(form, self)
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.ExpandingFieldsGrow)
        form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
        self._letter = ElidedComboBox()
        self._letter.setObjectName('clearDatumLetter')
        self._letter.setAccessibleName('Datum')
        self._letter.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self._letter.setMinimumContentsLength(8)
        self._letter.setSizeAdjustPolicy(
            QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        letter_label = QLabel('&Datum')
        letter_label.setBuddy(self._letter)
        form.addRow(letter_label, self._letter)
        self._letter.currentIndexChanged.connect(self._on_letter_changed)
        root.addLayout(form)
        self._targets = QLabel('')
        self._targets.setObjectName('clearDatumTargets')
        self._targets.setWordWrap(True)
        self._targets.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Minimum)
        self._targets.hide()
        root.addWidget(self._targets)
        self._install_note(
            root, name='clearDatumNote', accessible='Clear Datum status',
            selectable=True)
        self._install_buttons(root, ok_name='clearDatumOk', cancel_name='clearDatumCancel')
        self.setTabOrder(self._letter, self._ok)
        self.setTabOrder(self._ok, self._cancel)
        self.resize(_MIN_WIDTH, 240)
        # Constructor default size is not a user width request.
        self._requested_width = None
        self._fit_note()
        self._remember_empty_min_height()

    def _seed(self) -> None:
        self._letter.blockSignals(True)
        self._letter.clear()
        for letter, face in datum_rows(self._part):
            self._letter.addItem(datum_combo_label(letter, face), letter)
        self._letter.blockSignals(False)
        if self._letter.count() > 0:
            self._letter.setCurrentIndex(0)
        self._refresh_targets()

    def _on_letter_changed(self, *_args) -> None:
        self._refresh_targets()
        self._refresh_validity()

    def _refresh_targets(self) -> None:
        note = targets_note(self._part, self.selected_letter())
        self._targets.setText(note)
        self._targets.setVisible(bool(note))
        self._fit_note()

    def _refresh_validity(self) -> None:
        letter = self.selected_letter()
        used = used_by_tolerance_message(
            letter, getattr(self._part, 'tolerances', ()) or ()) if letter else ''
        if getattr(self, '_ok', None) is not None:
            self._ok.setEnabled(bool(letter) and not used)
        self.set_status(used)

    def commit(self) -> bool:
        letter = self.selected_letter()
        if not letter or self._window is None:
            self.set_status(UNCHANGED)
            self._refresh_validity()
            return False
        edit = apply_clear_datum_to_window(self._window, letter)
        if isinstance(edit, Refusal):
            self.set_status(str(edit))
            return False
        self._last_edit, self._committed = edit, True
        self.set_status(edit.summary)
        return True


def open_clear_datum_dialog(window):
    reason = clear_datum_disabled_reason(window)
    if reason:
        return open_clear_dialog(window, None, disabled_reason=reason)
    dialog = ClearDatumDialog(
        parent=dialog_parent(window), window=window,
        source=current_source(window), part=getattr(window, '_last_part', None))
    if window is not None:
        window._clear_datum_dialog = dialog
    return open_clear_dialog(window, dialog, disabled_reason='')
