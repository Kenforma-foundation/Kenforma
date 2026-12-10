"""
kenforma.ui.cf_dialog
=====================
The small Mark-as-CF form — the face the menu just
picked (chrome; it stays put). Not a SolidWorks annotation
Property Manager clone.

Qt. The decision of *what* to write lives on
:class:`~kenforma.ui.cf_place.ContinuousFeaturePlacement`; this
widget only confirms the face. Tests that do not need a
dialog stub ``KenformaMainWindow._ask_cf_place``.
"""

from __future__ import annotations

from typing import Optional

from PyQt6.QtWidgets import (
    QDialog, QDialogButtonBox, QFormLayout, QLabel, QVBoxLayout, QWidget,
)

from kenforma.ui.cf_place import ContinuousFeaturePlacement


class ContinuousFeatureDialog(QDialog):
    """Face plus the Y14.5 §2.7.5 CF note."""

    def __init__(self, parent: Optional[QWidget] = None, *,
                 face: str = '', title: str = 'Mark as CF'):
        super().__init__(parent)
        self.setWindowTitle(title)
        self._face = face

        self._face_note = QLabel(face or '—')
        self._face_note.setWordWrap(True)
        self._face_note.setObjectName('cfFaceNote')

        self._note = QLabel(
            'Adds continuous_feature=True to the last dimension on '
            'this face. The 3D overlay paints CF '
            'inside the Y14.5 §2.7.5 hexagon. An ordinate, baseline, chain, '
            'origin, or hole dimension is refused — those '
            'are not a continuous-feature note. Other furniture '
            'stays put: CF composes with nX, TYP, THRU, '
            'EQ SP, × 45°, and the rest of the size / angle letters. '
            'Mark as CF hexagon authors that enclosure.')
        self._note.setWordWrap(True)
        self._note.setObjectName('cfNote')

        form = QFormLayout()
        form.addRow('Face', self._face_note)
        form.addRow('', self._note)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok
            | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(buttons)

    def placement(self) -> Optional[ContinuousFeaturePlacement]:
        try:
            return ContinuousFeaturePlacement(face=self._face or 'x')
        except ValueError:
            return None

    def accept(self) -> None:
        if self.placement() is None:
            self._note.setText(
                'Mark as CF needs a named face.')
            return
        super().accept()


def ask_cf_place(parent: Optional[QWidget], face: str):
    """Modal Mark-as-CF form. None if the user cancels.

    The face stays put. The returned record is a
    :class:`~kenforma.ui.cf_place.ContinuousFeaturePlacement`.
    """
    dialog = ContinuousFeatureDialog(parent, face=face, title='Mark as CF')
    if dialog.exec() != QDialog.DialogCode.Accepted:
        return None
    got = dialog.placement()
    if got is None:
        return None
    return ContinuousFeaturePlacement(face=face)
