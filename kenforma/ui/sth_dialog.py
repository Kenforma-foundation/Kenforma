"""
kenforma.ui.sth_dialog
======================
The small Mark-as-ST-hexagon form — the face the menu just
picked (chrome; it stays put). Not a SolidWorks annotation
Property Manager clone.

Qt. The decision of *what* to write lives on
:class:`~kenforma.ui.sth_place.StatisticalHexagonPlacement`; this
widget only confirms the face. Tests that do not need a
dialog stub ``KenformaMainWindow._ask_sth_place``.
"""

from __future__ import annotations

from typing import Optional

from PyQt6.QtWidgets import (
    QDialog, QDialogButtonBox, QFormLayout, QLabel, QVBoxLayout, QWidget,
)

from kenforma.ui.sth_place import StatisticalHexagonPlacement


class StatisticalHexagonDialog(QDialog):
    """Face plus the Y14.5 §2.17 hexagonal enclosure around ST."""

    def __init__(self, parent: Optional[QWidget] = None, *,
                 face: str = '', title: str = 'Mark as ST hexagon'):
        super().__init__(parent)
        self.setWindowTitle(title)
        self._face = face

        self._face_note = QLabel(face or '—')
        self._face_note.setWordWrap(True)
        self._face_note.setObjectName('sthFaceNote')

        self._note = QLabel(
            'Adds statistical=True to the last DeclaredDimension '
            'on this face so the 3D overlay paints the hexagonal '
            'enclosure around ST (Y14.5 §2.17; pointed ends, '
            '0.8 mm pad along the letters, 0.4 mm pad above and '
            'below — the same grammar as the CF hexagon). The '
            'flag is still statistical= — #883 added no new '
            'author switch. A plus-minus band is required. '
            'basic=, reference=, and maximum= / minimum= are '
            'refused. Other furniture stays put: the enclosure '
            'composes with nX, limit, and not-to-scale. The ST '
            'letters are the same flag. Mark as ST authors '
            'those letters. Not a redo of #887 Mark as ST, '
            '#1013 CF hexagon, #1274 MMC / LMC size, #1252 '
            'diametral size, #1122 FCF MMC / LMC, or #1128 '
            'FCF diametral.')
        self._note.setWordWrap(True)
        self._note.setObjectName('sthNote')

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

    def placement(self) -> Optional[StatisticalHexagonPlacement]:
        try:
            return StatisticalHexagonPlacement(face=self._face or 'x')
        except ValueError:
            return None

    def accept(self) -> None:
        if self.placement() is None:
            self._note.setText(
                'Mark as ST hexagon needs a named face.')
            return
        super().accept()


def ask_sth_place(parent: Optional[QWidget], face: str):
    """Modal Mark-as-ST-hexagon form. None if the user cancels.

    The face stays put. The returned record is a
    :class:`~kenforma.ui.sth_place.StatisticalHexagonPlacement`.
    """
    dialog = StatisticalHexagonDialog(
        parent, face=face, title='Mark as ST hexagon')
    if dialog.exec() != QDialog.DialogCode.Accepted:
        return None
    got = dialog.placement()
    if got is None:
        return None
    return StatisticalHexagonPlacement(face=face)
