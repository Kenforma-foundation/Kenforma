"""
kenforma.ui.mdt_dialog
======================
The small Mark-as-movable-datum-target form — the face the
menu just picked plus the one-based index and an optional
area diameter. Not a SolidWorks annotation Property
Manager clone.

Qt. The decision of *what* to write lives on
:class:`~kenforma.ui.mdt_place.MovableDatumTargetPlacement`; this
widget collects the index and the optional area. Tests
that do not need a dialog stub
``KenformaMainWindow._ask_mdt_place``.
"""

from __future__ import annotations

from typing import Optional

from PyQt6.QtWidgets import (
    QDialog, QDialogButtonBox, QFormLayout, QLabel, QLineEdit,
    QVBoxLayout, QWidget,
)

from kenforma.ui._numeric_text import normalize_numeric_text
from kenforma.ui.mdt_place import MovableDatumTargetPlacement


class MovableDatumTargetDialog(QDialog):
    """Face plus the Y14.5 §4.24 movable-target index and optional area."""

    def __init__(self, parent: Optional[QWidget] = None, *,
                 face: str = '', index: int = 1,
                 area: Optional[float] = None,
                 title: str = 'Mark as movable datum target'):
        super().__init__(parent)
        self.setWindowTitle(title)
        self._face = face

        self._face_note = QLabel(face or '—')
        self._face_note.setWordWrap(True)
        self._face_note.setObjectName('mdtFaceNote')

        self._index = QLineEdit()
        self._index.setPlaceholderText('Index (1, 2, …)')
        self._index.setText(str(int(index) if index else 1))
        self._index.setObjectName('mdtIndex')

        self._area = QLineEdit()
        self._area.setPlaceholderText('Area Ø mm (blank = point)')
        if area is not None:
            self._area.setText(_area_field(area))
        self._area.setObjectName('mdtArea')

        self._note = QLabel(
            'Adds part.named_face(...).datum_target(..., '
            'movable=True) on this face so the 3D overlay '
            'paints the Y14.5 §4.24 filled triangle on the '
            'leader (#1034). The face must already carry '
            'as_datum — Mark as datum authors the boxed '
            'letter (#756); Mark as datum target authors '
            'the fixed divided circle (#1023); this row '
            'authors the movable triangle. Index is '
            'one-based (A1, A2). Leave the area blank for '
            'a target point (the X); a positive millimetre '
            'diameter letters the diameter symbol in the '
            'upper half. A fixed target at that index '
            'stays the circle — this chrome does not flip '
            'it. A second target on the same face takes '
            'the next index. Other furniture stays put: '
            'the movable target is its own call, not a '
            'competing size note.')
        self._note.setWordWrap(True)
        self._note.setObjectName('mdtNote')

        form = QFormLayout()
        form.addRow('Face', self._face_note)
        form.addRow('Index', self._index)
        form.addRow('Area Ø mm', self._area)
        form.addRow('', self._note)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok
            | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(buttons)

    def placement(self) -> Optional[MovableDatumTargetPlacement]:
        index = _parsed_index(self._index.text())
        area = _parsed_area(self._area.text())
        if index is None or area is False:
            return None
        try:
            return MovableDatumTargetPlacement(
                face=self._face or 'x',
                index=index,
                area=area,
            )
        except ValueError:
            return None

    def accept(self) -> None:
        if self.placement() is None:
            self._note.setText(
                'Mark as movable datum target needs a named face, a '
                'one-based index, and either a blank area '
                '(point) or a positive millimetre diameter.')
            return
        super().accept()


def ask_mdt_place(parent: Optional[QWidget], face: str, *,
                  index: int = 1, area: Optional[float] = None):
    """Modal Mark-as-movable-datum-target form. None if the user cancels.

    The face stays put. The returned record is a
    :class:`~kenforma.ui.mdt_place.MovableDatumTargetPlacement`.
    """
    dialog = MovableDatumTargetDialog(
        parent, face=face, index=index, area=area,
        title='Mark as movable datum target')
    if dialog.exec() != QDialog.DialogCode.Accepted:
        return None
    got = dialog.placement()
    if got is None:
        return None
    return MovableDatumTargetPlacement(
        face=face,
        index=got.index,
        area=got.area,
    )


def _parsed_index(text: str):
    text = (text or '').strip()
    if not text or not text.lstrip('-').isdigit():
        return None
    try:
        return int(text)
    except ValueError:
        return None


def _parsed_area(text: str):
    """``None`` for a point, a float, or ``False`` when the field is junk."""
    text = normalize_numeric_text(text)
    if not text:
        return None
    try:
        return float(text)
    except ValueError:
        return False


def _area_field(area: float) -> str:
    text = f'{float(area):.3f}'.rstrip('0').rstrip('.')
    return text if text else '0'
