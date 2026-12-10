"""
kenforma.ui.datum_dialog
========================
The small Mark-as-datum form — letter, plus the face the menu
just picked (chrome; it stays put). Not a SolidWorks Property
Manager clone.

Qt. The decision of *what* to write lives on
:class:`~kenforma.ui.datum_place.DatumPlacement`; this widget
only collects the letter. Tests that do not need a dialog stub
``KenformaMainWindow._ask_datum_place``.
"""

from __future__ import annotations

from typing import Optional

from PyQt6.QtWidgets import (
    QDialog, QDialogButtonBox, QFormLayout, QLabel, QLineEdit,
    QVBoxLayout, QWidget,
)


class DatumDialog(QDialog):
    """Letter plus the named face, pre-filled."""

    def __init__(self, parent: Optional[QWidget] = None, *,
                 face: str = '', letter: str = 'A',
                 title: str = 'Mark as datum'):
        super().__init__(parent)
        self.setWindowTitle(title)
        self._face = face

        self._face_note = QLabel(face or '—')
        self._face_note.setWordWrap(True)
        self._face_note.setObjectName('datumFaceNote')

        self._letter = QLineEdit()
        self._letter.setPlaceholderText('Letter (A–Z, not I/O/Q)')
        self._letter.setMaxLength(1)
        self._letter.setText((letter or 'A').strip().upper()[:1] or 'A')
        self._letter.setObjectName('datumLetter')

        self._note = QLabel(
            'Y14.5 excludes I, O and Q — they read as 1 and 0. '
            'Mark as datum target authors the §4.24 divided '
            'circle on a face that already carries this letter. '
            'Mark as movable datum target authors the triangle '
            'on that same letter.')
        self._note.setWordWrap(True)
        self._note.setObjectName('datumLetterNote')

        form = QFormLayout()
        form.addRow('Face', self._face_note)
        form.addRow('Letter', self._letter)
        form.addRow('', self._note)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok
            | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(buttons)

    def letter(self) -> Optional[str]:
        text = self._letter.text().strip()
        if not text:
            return None
        try:
            from kenforma.ui.datum_place import DatumPlacement
            return DatumPlacement(face=self._face or 'x', letter=text).letter
        except ValueError:
            return None

    def accept(self) -> None:
        if self.letter() is None:
            self._note.setText(
                'Datum letter must be a single letter. '
                'Y14.5 excludes I, O and Q.')
            return
        super().accept()


def ask_datum_place(parent: Optional[QWidget], face: str, *,
                    letter: str = 'A'):
    """Modal Mark-as-datum form. None if the user cancels.

    The face stays put. The returned record is a
    :class:`~kenforma.ui.datum_place.DatumPlacement`.
    """
    from kenforma.ui.datum_place import DatumPlacement

    dialog = DatumDialog(
        parent,
        face=face,
        letter=letter or 'A',
        title='Mark as datum',
    )
    if dialog.exec() != QDialog.DialogCode.Accepted:
        return None
    return DatumPlacement(face=face, letter=dialog.letter())
