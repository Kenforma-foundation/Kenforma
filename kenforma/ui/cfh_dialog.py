"""
kenforma.ui.cfh_dialog
======================
The small Mark-as-CF-hexagon form — the face the menu just
picked (chrome; it stays put). Not a SolidWorks annotation
Property Manager clone.

Qt. The decision of *what* to write lives on
:class:`~kenforma.ui.cfh_place.ContinuousFeatureHexagonPlacement`; this
widget only confirms the face. Tests that do not need a
dialog stub ``KenformaMainWindow._ask_cfh_place``.
"""

from __future__ import annotations

from typing import Optional

from PyQt6.QtWidgets import (
    QDialog, QDialogButtonBox, QFormLayout, QLabel, QVBoxLayout, QWidget,
)

from kenforma.ui.cfh_place import ContinuousFeatureHexagonPlacement


class ContinuousFeatureHexagonDialog(QDialog):
    """Face plus the Y14.5 §2.7.5 hexagonal enclosure around CF."""

    def __init__(self, parent: Optional[QWidget] = None, *,
                 face: str = '', title: str = 'Mark as CF hexagon'):
        super().__init__(parent)
        self.setWindowTitle(title)
        self._face = face

        self._face_note = QLabel(face or '—')
        self._face_note.setWordWrap(True)
        self._face_note.setObjectName('cfhFaceNote')

        self._note = QLabel(
            'Adds continuous_feature=True to the last dimension on '
            'this face so the 3D overlay paints the hexagonal '
            'enclosure around CF (Y14.5 §2.7.5; pointed ends, '
            '0.8 mm pad along the letters, 0.4 mm pad above and '
            'below — the same grammar as the ST hexagon). The '
            'flag is still continuous_feature= — #1009 added no new '
            'author switch. An ordinate, baseline, chain, '
            'origin, or hole dimension is refused — those '
            'are not a CF hexagon. Other furniture stays '
            'put: the enclosure composes with nX, TYP, THRU, '
            'EQ SP, ↔, ↻, ◎, ST, × 45°, and the rest of the '
            'size / angle letters. The CF letters are the same '
            'flag. Mark as CF authors those letters.')
        self._note.setWordWrap(True)
        self._note.setObjectName('cfhNote')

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

    def placement(self) -> Optional[ContinuousFeatureHexagonPlacement]:
        try:
            return ContinuousFeatureHexagonPlacement(face=self._face or 'x')
        except ValueError:
            return None

    def accept(self) -> None:
        if self.placement() is None:
            self._note.setText(
                'Mark as CF hexagon needs a named face.')
            return
        super().accept()


def ask_cfh_place(parent: Optional[QWidget], face: str):
    """Modal Mark-as-CF-hexagon form. None if the user cancels.

    The face stays put. The returned record is a
    :class:`~kenforma.ui.cfh_place.ContinuousFeatureHexagonPlacement`.
    """
    dialog = ContinuousFeatureHexagonDialog(
        parent, face=face, title='Mark as CF hexagon')
    if dialog.exec() != QDialog.DialogCode.Accepted:
        return None
    got = dialog.placement()
    if got is None:
        return None
    return ContinuousFeatureHexagonPlacement(face=face)
