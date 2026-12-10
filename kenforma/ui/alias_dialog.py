"""
kenforma.ui.alias_dialog
========================
The small Name-this-face form — alias plus the face the menu
just picked (chrome; it stays put). Not a scratchpad cell editor.

Qt. The decision of *what* to write lives on
:class:`~kenforma.ui.alias_place.AliasPlacement`; this widget
only collects the alias. Role chips come from
:mod:`kenforma.ui.alias_roles` and fill the field; they do not
write the file. Tests that do not need a dialog stub
``KenformaMainWindow._ask_alias_place``.
"""

from __future__ import annotations

from typing import Optional

from PyQt6.QtWidgets import (
    QDialog, QDialogButtonBox, QFormLayout, QHBoxLayout, QLabel,
    QLineEdit, QPushButton, QVBoxLayout, QWidget,
)

from kenforma.ui.alias_place import AliasPlacement, suggest_alias, taken_owners
from kenforma.ui.alias_roles import suggest_role_aliases


class AliasDialog(QDialog):
    """Alias plus the named face. Writes the .kenforma, not the session."""

    def __init__(self, parent: Optional[QWidget] = None, *,
                 face: str = '', alias: str = '',
                 suggestions=None, taken=(), kind: str = '',
                 title: str = 'Name this face'):
        super().__init__(parent)
        self.setWindowTitle(title)
        self._face = face
        self._owners = taken_owners(taken)
        self._taken = tuple(self._owners)
        self._kind = kind or ''

        self._face_note = QLabel(face or '—')
        self._face_note.setWordWrap(True)
        self._face_note.setObjectName('aliasFaceNote')

        if suggestions is None:
            roles = suggest_role_aliases(
                face, taken=self._taken, kind=self._kind)
        else:
            roles = tuple(
                str(name).strip()
                for name in suggestions
                if str(name).strip()
            )
        self._suggestions = roles

        start = (
            (alias or '').strip()
            or (roles[0] if roles else suggest_alias(face))
        )
        self._alias = QLineEdit()
        self._alias.setPlaceholderText('Alias (letters, digits, underscore)')
        self._alias.setText(start)
        self._alias.setObjectName('aliasName')

        self._note = QLabel(
            'Writes part.rename_face into the .kenforma. '
            'Rename face… in the Named faces panel stays session-only.')
        self._note.setWordWrap(True)
        self._note.setObjectName('aliasNote')

        form = QFormLayout()
        form.addRow('Face', self._face_note)
        form.addRow('Alias', self._alias)
        self._chips = []
        if roles:
            chip_row = QHBoxLayout()
            for name in roles:
                btn = QPushButton(name)
                btn.setObjectName('aliasRoleChip')
                btn.setAutoDefault(False)
                btn.setDefault(False)
                btn.clicked.connect(
                    lambda _checked=False, picked=name: self._alias.setText(
                        picked))
                chip_row.addWidget(btn)
                self._chips.append(btn)
            chip_row.addStretch(1)
            form.addRow('Roles', chip_row)
        form.addRow('', self._note)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok
            | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(buttons)

    def placement(self) -> Optional[AliasPlacement]:
        try:
            return AliasPlacement(
                face=self._face or 'x',
                alias=self._alias.text(),
                taken=self._owners,
            )
        except ValueError:
            return None

    def accept(self) -> None:
        try:
            AliasPlacement(
                face=self._face or 'x',
                alias=self._alias.text(),
                taken=self._owners,
            )
        except ValueError as exc:
            self._note.setText(str(exc))
            return
        super().accept()


def ask_alias_place(parent: Optional[QWidget], face: str, *,
                    alias: str = '', suggestions=None,
                    taken=(), kind: str = ''):
    """Modal Name-this-face form. None if the user cancels.

    The face stays put. The returned record is a
    :class:`~kenforma.ui.alias_place.AliasPlacement`. Esc / Cancel
    returns ``None`` and writes nothing.
    """
    dialog = AliasDialog(
        parent,
        face=face,
        alias=alias,
        suggestions=suggestions,
        taken=taken,
        kind=kind,
        title='Name this face',
    )
    if dialog.exec() != QDialog.DialogCode.Accepted:
        return None
    got = dialog.placement()
    if got is None:
        return None
    return AliasPlacement(face=face, alias=got.alias, taken=got.taken)
