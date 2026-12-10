"""
kenforma.ui.extrude_dialog
=========================
The small Edit-extrude form — depth only. Not a SolidWorks Property
Manager clone.

Qt. The decision of *what* to write lives on
:class:`~kenforma.ui.feature_edit.ExtrudeEdit`; this widget only
collects the new depth. Tests that do not need a dialog stub
``KenformaMainWindow._ask_extrude_edit``.
"""

from __future__ import annotations

from typing import Optional

from PyQt6.QtCore import QEvent, Qt, QTimer
from PyQt6.QtWidgets import (
    QDialog, QDialogButtonBox, QFormLayout, QLabel, QLineEdit,
    QVBoxLayout, QWidget,
)

from kenforma.ui._numeric_text import decimal_comma_hint, normalize_numeric_text
from kenforma.ui.elided_name import fit_name_label
from kenforma.ui.extrude_emit import ALREADY_USED_NOTE
from kenforma.ui.fillet_dialog import (
    _apply_wrapping_note_policy, _fit_wrapping_note,
)
from kenforma.ui.form_gap import follow_chrome_gap

#: SolidWorks-style Boss-Extrude default, in the file's length unit.
DEFAULT_DEPTH_BY_UNIT = {
    'mm': 10.0,
    'cm': 1.0,
    'm': 0.01,
    'inch': 0.25,
    'in': 0.25,
}


def default_extrude_depth(unit: str = 'mm') -> float:
    """A sensible Boss-Extrude depth for ``unit`` (10 mm / 0.25 inch)."""
    key = (unit or 'mm').strip().lower()
    if key in DEFAULT_DEPTH_BY_UNIT:
        return DEFAULT_DEPTH_BY_UNIT[key]
    return 10.0


class ExtrudeDialog(QDialog):
    """One depth field, pre-filled from the feature already in the file."""

    def __init__(self, parent: Optional[QWidget] = None, *,
                 unit: str = 'mm', depth: Optional[float] = None,
                 title: str = 'Edit extrude', sketch_name: str = '',
                 already_used: bool = False):
        super().__init__(parent)
        self.setWindowTitle(title)
        self._unit = unit

        self._depth = QLineEdit()
        self._depth.setPlaceholderText(f'Depth ({unit})')
        if depth is not None:
            self._depth.setText(f'{depth:g}')

        # Parented to the dialog: without a sketch name the label is not
        # laid out, and a parentless QLabel is a hidden top-level that
        # outlives close() until garbage collection (UI #4001 F-1 class).
        self._sketch = QLabel('', self)
        self._sketch.setWordWrap(True)
        self._sketch.setObjectName('extrudeSketchName')
        # A sketch name is typed text (Sk<b>&1); plain text keeps <b>
        # from being read as a tag.
        self._sketch.setTextFormat(Qt.TextFormat.PlainText)
        if sketch_name:
            self._sketch.setText(sketch_name)
            fit_name_label(self._sketch, sketch_name)

        self._note = QLabel('')
        self._note.setWordWrap(True)
        self._note.setObjectName('extrudeDepthNote')
        _apply_wrapping_note_policy(self._note)
        self._fitting_note = False
        if already_used:
            self._note.setText(ALREADY_USED_NOTE)

        form = QFormLayout()
        follow_chrome_gap(form, self)
        if sketch_name:
            form.addRow('Sketch', self._sketch)
        else:
            self._sketch.hide()
        form.addRow(f'Depth ({unit})', self._depth)
        form.addRow('', self._note)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok
            | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(buttons)

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self._ensure_note_height()

    def changeEvent(self, event) -> None:
        super().changeEvent(event)
        if event.type() == QEvent.Type.FontChange:
            # Once every row has the new chrome font (Qt sends the change
            # to the dialog and its rows in no fixed order), as Fillet.
            QTimer.singleShot(0, self._fit_to_font)

    def _fit_to_font(self) -> None:
        # A shown dialog takes the size a fresh open at this font gets.
        if self.isVisible():
            self.adjustSize()
            self._ensure_note_height()
            self._keep_frame_on_screen()

    def _keep_frame_on_screen(self) -> None:
        # Qt keeps the old top-left when the font grows the dialog; move
        # it left / up (never past the available left / top) so the frame
        # and OK / Cancel stay on the screen, as Chamfer (#4147).
        screen = self.screen()
        if screen is None:
            return
        available = screen.availableGeometry()
        frame = self.frameGeometry()
        dx = min(0, available.right() - frame.right())
        dy = min(0, available.bottom() - frame.bottom())
        dx = max(dx, available.left() - frame.left())
        dy = max(dy, available.top() - frame.top())
        if dx or dy:
            self.move(self.x() + dx, self.y() + dy)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._ensure_note_height()

    def _set_note(self, text: str) -> None:
        self._note.setText(text)
        self._ensure_note_height()

    def _ensure_note_height(self) -> None:
        _fit_wrapping_note(self, self._note)

    def depth_magnitude(self) -> Optional[float]:
        text = normalize_numeric_text(self._depth.text())
        if not text:
            return None
        try:
            value = float(text)
        except ValueError:
            return None
        if value <= 0.0:
            return None
        return value

    def accept(self) -> None:
        hint = decimal_comma_hint(self._depth.text())
        if hint is not None:
            self._set_note(hint)
            return
        if self.depth_magnitude() is None:
            self._set_note(f'Extrude needs a depth in {self._unit}.')
            return
        super().accept()


def ask_extrude_edit(parent: Optional[QWidget], edit, *, unit: str = 'mm'):
    """Modal form, pre-filled. None if the user cancels.

    ``edit`` is a :class:`~kenforma.ui.feature_edit.ExtrudeEdit`. The
    returned record keeps the feature's name and call kind; the form
    only collects depth.
    """
    from kenforma.ui.feature_edit import ExtrudeEdit

    dialog = ExtrudeDialog(
        parent,
        unit=unit,
        depth=getattr(edit, 'depth', None),
        title=f"Edit {getattr(edit, 'name', 'extrude')}",
    )
    if dialog.exec() != QDialog.DialogCode.Accepted:
        return None
    return ExtrudeEdit(
        name=edit.name,
        depth=dialog.depth_magnitude(),
        call_kind=getattr(edit, 'call_kind', 'extrude'),
        length_keyword=getattr(edit, 'length_keyword', 'depth'),
    )


def ask_extrude_place(parent: Optional[QWidget], *, sketch_name: str,
                      unit: str = 'mm', already_used: bool = False):
    """Modal Extruded Boss/Base form. None if the user cancels.

    ``sketch_name`` is the kernel-resolved name shown on the form.
    The depth field is pre-filled with :func:`default_extrude_depth`.
    The returned value is the depth magnitude in ``unit``.
    """
    dialog = ExtrudeDialog(
        parent,
        unit=unit,
        depth=default_extrude_depth(unit),
        title='Extruded Boss/Base',
        sketch_name=sketch_name,
        already_used=already_used,
    )
    if dialog.exec() != QDialog.DialogCode.Accepted:
        return None
    return dialog.depth_magnitude()
