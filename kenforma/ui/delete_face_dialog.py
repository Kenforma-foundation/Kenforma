"""
kenforma.ui.delete_face_dialog
==============================
Confirm a delete-face on the named face the menu just picked.
"""

from __future__ import annotations

from typing import Optional

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QDialog, QDialogButtonBox, QFormLayout, QLabel, QVBoxLayout,
    QWidget,
)

from kenforma.ui.form_gap import follow_chrome_gap


class DeleteFaceDialog(QDialog):
    """Confirm the face that will be deleted and healed."""

    def __init__(self, parent: Optional[QWidget] = None, *,
                 face: str = '', title: str = 'Delete face',
                 taken_names=None):
        super().__init__(parent)
        self.setWindowTitle(title)

        self._face = QLabel(face or '(no face)')
        self._face.setWordWrap(True)
        self._face.setObjectName('deleteFaceNote')
        self._face.setTextFormat(Qt.TextFormat.PlainText)

        self._note = QLabel(
            'Adjacent faces extend to close the hole. '
            'A result that is not a solid is refused.')
        self._note.setWordWrap(True)
        self._note.setObjectName('deleteFaceHealNote')

        form = QFormLayout()
        follow_chrome_gap(form, self)
        form.addRow('Face', self._face)
        form.addRow('', self._note)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok
            | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(buttons)

        self._name_field = None
        if taken_names is not None:
            from kenforma.ui.feature_name_field import FeatureNameField
            self._name_field = FeatureNameField(
                self, form, buttons, taken_names, allow_blank=True)

    def _chosen_name(self) -> str:
        if self._name_field is None:
            return ''
        return self._name_field.text()

    def accept(self) -> None:
        if self._name_field is not None and self._name_field.refuse():
            return
        super().accept()


def ask_delete_face_place(parent: Optional[QWidget], face: str, *,
                          taken_names=None):
    """Modal Place-delete-face form. None if the user cancels."""
    from kenforma.ui.delete_face_place import DeleteFacePlacement

    dialog = DeleteFaceDialog(
        parent,
        face=face,
        title='Delete face',
        taken_names=taken_names,
    )
    if dialog.exec() != QDialog.DialogCode.Accepted:
        return None
    return DeleteFacePlacement(face=face, name=dialog._chosen_name())


def ask_delete_face_edit(parent: Optional[QWidget], edit):
    """Modal confirm. None if the user cancels. Faces stay put."""
    from kenforma.ui.feature_edit import DeleteFaceEdit

    dialog = DeleteFaceDialog(
        parent,
        face=', '.join(getattr(edit, 'faces', ()) or ()),
        title=f"Edit {getattr(edit, 'name', 'delete face')}",
    )
    if dialog.exec() != QDialog.DialogCode.Accepted:
        return None
    return DeleteFaceEdit(
        name=edit.name,
        faces=getattr(edit, 'faces', ()) or (),
    )
