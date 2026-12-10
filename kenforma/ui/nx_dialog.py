"""
kenforma.ui.nx_dialog
=====================
The small Mark-as-nX form — the face the menu just
picked (chrome; it stays put) and the places count.
Not a SolidWorks annotation Property Manager clone.

Qt. The decision of *what* to write lives on
:class:`~kenforma.ui.nx_place.NxPlacement`; this
widget only confirms the face and the count. Tests
that do not need a dialog stub
``KenformaMainWindow._ask_nx_place``.
"""

from __future__ import annotations

from typing import Optional

from PyQt6.QtWidgets import (
    QDialog, QDialogButtonBox, QFormLayout, QLabel, QLineEdit,
    QVBoxLayout, QWidget,
)

from kenforma.ui.nx_place import MIN_PLACES, NxPlacement


class NxDialog(QDialog):
    """Face plus the Y14.5 §1.8.13 nX count."""

    def __init__(self, parent: Optional[QWidget] = None, *,
                 face: str = '', places: int = MIN_PLACES,
                 title: str = 'Mark as nX'):
        super().__init__(parent)
        self.setWindowTitle(title)
        self._face = face

        self._face_note = QLabel(face or '—')
        self._face_note.setWordWrap(True)
        self._face_note.setObjectName('nxFaceNote')

        self._places = QLineEdit()
        self._places.setPlaceholderText('Places (integer ≥ 2)')
        self._places.setText(str(int(places) if places else MIN_PLACES))
        self._places.setObjectName('nxPlaces')

        self._note = QLabel(
            'Adds places=N to the last dimension on this '
            'face. The 3D overlay letters nX before the '
            'printed value (Y14.5 §1.8.13). Two or more '
            'places; 1X is not repetitive.')
        self._note.setWordWrap(True)
        self._note.setObjectName('nxNote')

        form = QFormLayout()
        form.addRow('Face', self._face_note)
        form.addRow('Places', self._places)
        form.addRow('', self._note)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok
            | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(buttons)

    def _parsed_places(self):
        text = self._places.text().strip()
        if not text or not text.lstrip('-').isdigit():
            return None
        try:
            return int(text)
        except ValueError:
            return None

    def placement(self) -> Optional[NxPlacement]:
        places = self._parsed_places()
        if places is None:
            return None
        try:
            return NxPlacement(face=self._face or 'x', places=places)
        except ValueError:
            return None

    def accept(self) -> None:
        if self.placement() is None:
            self._note.setText(
                'Mark as nX needs a named face and an integer '
                'count of two or more.')
            return
        super().accept()


def ask_nx_place(parent: Optional[QWidget], face: str, *,
                 places: int = MIN_PLACES):
    """Modal Mark-as-nX form. None if the user cancels.

    The face stays put. The returned record is a
    :class:`~kenforma.ui.nx_place.NxPlacement`.
    """
    dialog = NxDialog(
        parent, face=face, places=places, title='Mark as nX')
    if dialog.exec() != QDialog.DialogCode.Accepted:
        return None
    got = dialog.placement()
    if got is None:
        return None
    return NxPlacement(face=face, places=got.places)
