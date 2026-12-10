"""
kenforma.ui.btwe_dialog
=======================
The small Mark-as-between-A/B form — the face the menu just
picked plus the two extremity letters. Not a SolidWorks
annotation Property Manager clone.

Qt. The decision of *what* to write lives on
:class:`~kenforma.ui.btwe_place.BetweenExtremitiesPlacement`; this
widget collects the letters. Tests that do not need a
dialog stub ``KenformaMainWindow._ask_btwe_place``.
"""

from __future__ import annotations

from typing import Optional

from PyQt6.QtWidgets import (
    QDialog, QDialogButtonBox, QFormLayout, QLabel, QLineEdit,
    QVBoxLayout, QWidget,
)

from kenforma.ui.btwe_place import BetweenExtremitiesPlacement


class BetweenExtremitiesDialog(QDialog):
    """Face plus the Y14.5 §3.3.19 named extremities after ↔."""

    def __init__(self, parent: Optional[QWidget] = None, *,
                 face: str = '', between_from: str = 'A',
                 between_to: str = 'B',
                 title: str = 'Mark as between A/B'):
        super().__init__(parent)
        self.setWindowTitle(title)
        self._face = face

        self._face_note = QLabel(face or '—')
        self._face_note.setWordWrap(True)
        self._face_note.setObjectName('btweFaceNote')

        self._from = QLineEdit()
        self._from.setPlaceholderText('From (A–Z, not I/O/Q)')
        self._from.setMaxLength(1)
        self._from.setText((between_from or 'A').strip().upper()[:1] or 'A')
        self._from.setObjectName('btweFrom')

        self._to = QLineEdit()
        self._to.setPlaceholderText('To (A–Z, not I/O/Q)')
        self._to.setMaxLength(1)
        self._to.setText((between_to or 'B').strip().upper()[:1] or 'B')
        self._to.setObjectName('btweTo')

        self._note = QLabel(
            'Adds between_from / between_to to the last dimension on '
            'this face so the 3D overlay paints ↔ A/B '
            '(Y14.5 §3.3.19). The pair implies between=True — '
            '#1017 added those keywords; a bare between=True '
            'stays the ↔ note. Both letters or neither; A–Z; '
            'I, O, Q reserved (they read as 1 and 0); the two '
            'letters must differ. An ordinate, baseline, chain, '
            'origin, or hole dimension is refused — those '
            'are not a between note. Other furniture stays '
            'put: the pair composes with nX, TYP, THRU, '
            'EQ SP, CF, ↻, ◎, ST, × 45°, and the rest of the '
            'size / angle letters. Mark as between authors '
            'the bare ↔ flag.')
        self._note.setWordWrap(True)
        self._note.setObjectName('btweNote')

        form = QFormLayout()
        form.addRow('Face', self._face_note)
        form.addRow('From', self._from)
        form.addRow('To', self._to)
        form.addRow('', self._note)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok
            | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(buttons)

    def placement(self) -> Optional[BetweenExtremitiesPlacement]:
        try:
            return BetweenExtremitiesPlacement(
                face=self._face or 'x',
                between_from=self._from.text(),
                between_to=self._to.text(),
            )
        except ValueError:
            return None

    def accept(self) -> None:
        if self.placement() is None:
            self._note.setText(
                'Mark as between A/B needs a named face and two '
                'distinct letters (A–Z, not I/O/Q).')
            return
        super().accept()


def ask_btwe_place(parent: Optional[QWidget], face: str, *,
                   between_from: str = 'A', between_to: str = 'B'):
    """Modal Mark-as-between-A/B form. None if the user cancels.

    The face stays put. The returned record is a
    :class:`~kenforma.ui.btwe_place.BetweenExtremitiesPlacement`.
    """
    dialog = BetweenExtremitiesDialog(
        parent, face=face, between_from=between_from,
        between_to=between_to, title='Mark as between A/B')
    if dialog.exec() != QDialog.DialogCode.Accepted:
        return None
    got = dialog.placement()
    if got is None:
        return None
    return BetweenExtremitiesPlacement(
        face=face,
        between_from=got.between_from,
        between_to=got.between_to,
    )
