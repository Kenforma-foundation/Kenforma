"""
kenforma.ui.ftl_dialog
======================
The small Mark-as-FCF-translation form — the face the
menu just picked (chrome; it stays put). Not a SolidWorks
annotation Property Manager clone.

Qt. The decision of *what* to write lives on
:class:`~kenforma.ui.ftl_place.FcfTranslationPlacement`;
this widget only confirms the face. Tests that do not
need a dialog stub ``KenformaMainWindow._ask_ftl_place``.
"""

from __future__ import annotations

from typing import Optional

from PyQt6.QtWidgets import (
    QDialog, QDialogButtonBox, QFormLayout, QLabel, QVBoxLayout, QWidget,
)

from kenforma.ui.ftl_place import FcfTranslationPlacement


class FcfTranslationDialog(QDialog):
    """Face plus the FCF/tolerance translation flag."""

    def __init__(self, parent: Optional[QWidget] = None, *,
                 face: str = '', title: str = 'Mark as FCF translation'):
        super().__init__(parent)
        self.setWindowTitle(title)
        self._face = face

        self._face_note = QLabel(face or '—')
        self._face_note.setWordWrap(True)
        self._face_note.setObjectName('ftlFaceNote')

        self._note = QLabel(
            'Adds translation=True to the last tolerance on '
            'this face so FCF/tolerance translation can be '
            'authored. The face must already carry a '
            'tolerance — Declare tolerance authors the frame; '
            'this row authors the flag. Mark as translation '
            'still writes the size-or-angle form (#1081). '
            'The FCF-cell triangle itself stays on Drawings '
            'Wave 172; this chrome does not claim that glyph. '
            'Other furniture stays put: the flag composes with '
            'datums=, composite=, tangent_plane=, '
            'unequally_disposed=, and present_at.')
        self._note.setWordWrap(True)
        self._note.setObjectName('ftlNote')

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

    def placement(self) -> Optional[FcfTranslationPlacement]:
        try:
            return FcfTranslationPlacement(face=self._face or 'x')
        except ValueError:
            return None

    def accept(self) -> None:
        if self.placement() is None:
            self._note.setText(
                'Mark as FCF translation needs a named face.')
            return
        super().accept()


def ask_ftl_place(parent: Optional[QWidget], face: str):
    """Modal Mark-as-FCF-translation form. None if the user cancels.

    The face stays put. The returned record is a
    :class:`~kenforma.ui.ftl_place.FcfTranslationPlacement`.
    """
    dialog = FcfTranslationDialog(
        parent, face=face, title='Mark as FCF translation')
    if dialog.exec() != QDialog.DialogCode.Accepted:
        return None
    got = dialog.placement()
    if got is None:
        return None
    return FcfTranslationPlacement(face=face)
