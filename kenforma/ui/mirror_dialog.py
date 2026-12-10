"""
kenforma.ui.mirror_dialog
=========================
The small Edit-mirror form. A mirror has no depth literal — seed
and plane stay put (chrome; the form names them); OK pins
``name=`` when the call omitted it.

Qt. The decision of *what* to write lives on
:class:`~kenforma.ui.feature_edit.MirrorEdit`; this widget only
confirms. Tests that do not need a dialog stub
``KenformaMainWindow._ask_mirror_edit``.
"""

from __future__ import annotations

from typing import Optional

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QDialog, QDialogButtonBox, QFormLayout, QLabel,
    QVBoxLayout, QWidget,
)
from kenforma.ui.form_gap import follow_chrome_gap


class MirrorDialog(QDialog):
    """Confirm the mirror. Seed and plane stay; there is no magnitude."""

    def __init__(self, parent: Optional[QWidget] = None, *,
                 feature: str = '', plane: str = '',
                 title: str = 'Edit mirror'):
        super().__init__(parent)
        self.setWindowTitle(title)

        from kenforma.ui.feature_edit import (
            format_mirror_plane, format_pattern_seed,
        )
        self._feature = QLabel(format_pattern_seed(feature))
        self._feature.setWordWrap(True)
        self._feature.setObjectName('mirrorFeatureNote')
        self._feature.setTextFormat(Qt.TextFormat.PlainText)

        self._plane = QLabel(format_mirror_plane(plane))
        self._plane.setWordWrap(True)
        self._plane.setObjectName('mirrorPlaneNote')
        self._plane.setTextFormat(Qt.TextFormat.PlainText)

        self._note = QLabel(
            'Mirror has no depth to rewrite. Feature and plane stay put.')
        self._note.setWordWrap(True)
        self._note.setObjectName('mirrorEditNote')

        form = QFormLayout()
        follow_chrome_gap(form, self)
        form.addRow('Feature', self._feature)
        form.addRow('Plane', self._plane)
        form.addRow('', self._note)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok
            | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(buttons)


def ask_mirror_edit(parent: Optional[QWidget], edit, *, unit: str = 'mm'):
    """Modal form. None if the user cancels.

    ``edit`` is a :class:`~kenforma.ui.feature_edit.MirrorEdit`. The
    returned record keeps the feature's name, seed, and plane; the
    form collects nothing — a mirror has no literal magnitude.
    """
    from kenforma.ui.feature_edit import MirrorEdit

    del unit
    dialog = MirrorDialog(
        parent,
        feature=getattr(edit, 'feature', '') or '',
        plane=getattr(edit, 'plane', '') or '',
        title=f"Edit {getattr(edit, 'name', 'mirror')}",
    )
    if dialog.exec() != QDialog.DialogCode.Accepted:
        return None
    return MirrorEdit(
        name=edit.name,
        feature=getattr(edit, 'feature', '') or '',
        plane=getattr(edit, 'plane', '') or '',
    )
