"""
kenforma.ui.sl_dialog
=====================
The small Mark-as-MAX/MIN form — the face the menu just
picked (chrome; it stays put) and MAX vs MIN. Not a
SolidWorks annotation Property Manager clone.

Qt. The decision of *what* to write lives on
:class:`~kenforma.ui.sl_place.SingleLimitPlacement`; this
widget only confirms the face and the suffix. Tests that
do not need a dialog stub
``KenformaMainWindow._ask_sl_place``.
"""

from __future__ import annotations

from typing import Optional

from PyQt6.QtWidgets import (
    QDialog, QDialogButtonBox, QFormLayout, QHBoxLayout, QLabel,
    QRadioButton, QVBoxLayout, QWidget,
)

from kenforma.ui.sl_place import SingleLimitPlacement


class SingleLimitDialog(QDialog):
    """Face plus the Y14.5 §5.5 MAX / MIN note."""

    def __init__(self, parent: Optional[QWidget] = None, *,
                 face: str = '', kind: str = 'maximum',
                 title: str = 'Mark as MAX / MIN'):
        super().__init__(parent)
        self.setWindowTitle(title)
        self._face = face

        self._face_note = QLabel(face or '—')
        self._face_note.setWordWrap(True)
        self._face_note.setObjectName('slFaceNote')

        self._max = QRadioButton('MAX')
        self._max.setObjectName('slMax')
        self._min = QRadioButton('MIN')
        self._min.setObjectName('slMin')
        if (kind or '').strip().lower() == 'minimum':
            self._min.setChecked(True)
        else:
            self._max.setChecked(True)

        kind_row = QHBoxLayout()
        kind_row.addWidget(self._max)
        kind_row.addWidget(self._min)
        kind_row.addStretch(1)

        self._note = QLabel(
            'Adds maximum=True or minimum=True to the last '
            'dimension on this face. The 3D overlay letters '
            'MAX or MIN after the printed value (Y14.5 §5.5).')
        self._note.setWordWrap(True)
        self._note.setObjectName('slNote')

        form = QFormLayout()
        form.addRow('Face', self._face_note)
        form.addRow('Limit', kind_row)
        form.addRow('', self._note)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok
            | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(buttons)

    def _selected_kind(self) -> str:
        if self._min.isChecked():
            return 'minimum'
        return 'maximum'

    def placement(self) -> Optional[SingleLimitPlacement]:
        try:
            return SingleLimitPlacement(
                face=self._face or 'x', kind=self._selected_kind())
        except ValueError:
            return None

    def accept(self) -> None:
        if self.placement() is None:
            self._note.setText(
                'Mark as MAX / MIN needs a named face.')
            return
        super().accept()


def ask_sl_place(parent: Optional[QWidget], face: str, *,
                 kind: str = 'maximum'):
    """Modal Mark-as-MAX/MIN form. None if the user cancels.

    The face stays put. The returned record is a
    :class:`~kenforma.ui.sl_place.SingleLimitPlacement`.
    """
    dialog = SingleLimitDialog(
        parent, face=face, kind=kind, title='Mark as MAX / MIN')
    if dialog.exec() != QDialog.DialogCode.Accepted:
        return None
    got = dialog.placement()
    if got is None:
        return None
    return SingleLimitPlacement(face=face, kind=got.kind)
