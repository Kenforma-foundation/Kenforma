"""
kenforma.ui.boundary_dialog
===========================
The Place-boundary form — Direction 1 profiles, Direction 2 guides,
and a name.

Qt. The decision of *what* to write lives on
:class:`~kenforma.ui.boundary_emit.BoundaryPlacement`; this widget
only collects those fields. Tests that do not need a dialog stub
``KenformaMainWindow._ask_boundary_place``.
"""

from __future__ import annotations

from typing import Optional, Sequence

from PyQt6.QtCore import QEvent, QTimer
from PyQt6.QtWidgets import (
    QAbstractItemView, QDialog, QDialogButtonBox, QFormLayout,
    QHBoxLayout, QLabel, QListWidget, QListWidgetItem, QPushButton,
    QVBoxLayout, QWidget,
)

from kenforma.ui.dialog_row_fit import clamp_frame_to_available, fit_to_font
from kenforma.ui.boundary_emit import (
    ASSEMBLY_REFUSAL,
    NEED_TWO_DIR1,
    BoundaryPlacement,
)
from kenforma.ui.form_gap import follow_chrome_gap


PALETTE_TITLE = 'Boundary Boss…'
PALETTE_STEM = 'Boundary'
PALETTE_DESCRIPTION = (
    'Boundary Boss — a solid through two or more Direction 1 '
    'profiles, optionally guided by Direction 2 curves.'
)
PALETTE_KEYWORDS = (
    'boundary', 'boss', 'loft', 'dir1', 'dir2', 'guide', 'profiles',
    'thru sections',
)

_ERROR_STYLE = 'color: #f38ba8;'


class BoundaryDialog(QDialog):
    """Two ordered lists and a name. Filled from the selected sketches."""

    def __init__(self, parent: Optional[QWidget] = None, *,
                 dir1=(), dir2=(), title: str = PALETTE_TITLE,
                 taken_names=()):
        super().__init__(parent)
        self.setWindowTitle(title)

        self._dir1 = QListWidget()
        self._dir1.setObjectName('boundaryDir1List')
        self._dir1.setSelectionMode(
            QAbstractItemView.SelectionMode.SingleSelection)
        for name in dir1 or ():
            if name:
                self._dir1.addItem(QListWidgetItem(str(name)))

        self._dir2 = QListWidget()
        self._dir2.setObjectName('boundaryDir2List')
        self._dir2.setSelectionMode(
            QAbstractItemView.SelectionMode.SingleSelection)
        for name in dir2 or ():
            if name:
                self._dir2.addItem(QListWidgetItem(str(name)))

        self._dir1_up = QPushButton('Up')
        self._dir1_up.setObjectName('boundaryDir1Up')
        self._dir1_up.clicked.connect(lambda: self._move_current(self._dir1, -1))
        self._dir1_down = QPushButton('Down')
        self._dir1_down.setObjectName('boundaryDir1Down')
        self._dir1_down.clicked.connect(lambda: self._move_current(self._dir1, 1))
        self._to_dir2 = QPushButton('Move to Direction 2')
        self._to_dir2.setObjectName('boundaryToDir2')
        self._to_dir2.clicked.connect(
            lambda: self._move_between(self._dir1, self._dir2))

        self._dir2_up = QPushButton('Up')
        self._dir2_up.setObjectName('boundaryDir2Up')
        self._dir2_up.clicked.connect(lambda: self._move_current(self._dir2, -1))
        self._dir2_down = QPushButton('Down')
        self._dir2_down.setObjectName('boundaryDir2Down')
        self._dir2_down.clicked.connect(lambda: self._move_current(self._dir2, 1))
        self._to_dir1 = QPushButton('Move to Direction 1')
        self._to_dir1.setObjectName('boundaryToDir1')
        self._to_dir1.clicked.connect(
            lambda: self._move_between(self._dir2, self._dir1))

        dir1_buttons = QHBoxLayout()
        dir1_buttons.addWidget(self._dir1_up)
        dir1_buttons.addWidget(self._dir1_down)
        dir1_buttons.addWidget(self._to_dir2)
        dir1_box = QWidget()
        dir1_box.setLayout(dir1_buttons)

        dir2_buttons = QHBoxLayout()
        dir2_buttons.addWidget(self._dir2_up)
        dir2_buttons.addWidget(self._dir2_down)
        dir2_buttons.addWidget(self._to_dir1)
        dir2_box = QWidget()
        dir2_box.setLayout(dir2_buttons)

        self._error = QLabel('')
        self._error.setWordWrap(True)
        self._error.setObjectName('boundaryPlaceError')
        self._error.setStyleSheet(_ERROR_STYLE)
        self._error.hide()

        form = QFormLayout()
        follow_chrome_gap(form, self)
        form.addRow('Direction 1 profiles', self._dir1)
        form.addRow('', dir1_box)
        form.addRow('Direction 2 guides', self._dir2)
        form.addRow('', dir2_box)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok
            | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)

        self._name_field = None
        if taken_names is not None:
            from kenforma.ui.feature_name_field import FeatureNameField
            self._name_field = FeatureNameField(
                self, form, buttons, taken_names, allow_blank=True)

        form.addRow('', self._error)

        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(buttons)

    def dir1_names(self) -> tuple:
        """Direction 1 profile tokens, in list order."""
        return _list_names(self._dir1)

    def dir2_names(self) -> tuple:
        """Direction 2 guide tokens, in list order."""
        return _list_names(self._dir2)

    def chosen_name(self) -> str:
        if self._name_field is None:
            return ''
        return self._name_field.text().strip()

    def placement(self) -> BoundaryPlacement:
        return BoundaryPlacement(
            dir1=self.dir1_names(),
            dir2=self.dir2_names(),
            name=self.chosen_name(),
        )

    def _move_current(self, widget: QListWidget, delta: int) -> None:
        row = widget.currentRow()
        dest = row + int(delta)
        if row < 0 or dest < 0 or dest >= widget.count():
            return
        item = widget.takeItem(row)
        widget.insertItem(dest, item)
        widget.setCurrentRow(dest)

    def _move_between(self, src: QListWidget, dest: QListWidget) -> None:
        row = src.currentRow()
        if row < 0:
            return
        item = src.takeItem(row)
        dest.addItem(item)
        dest.setCurrentItem(item)

    def accept(self) -> None:
        if self._name_field is not None and self._name_field.refuse():
            return
        if len(self.dir1_names()) < 2:
            self._error.setText(NEED_TWO_DIR1)
            self._error.show()
            return
        self._error.clear()
        self._error.hide()
        super().accept()

    def changeEvent(self, event) -> None:
        super().changeEvent(event)
        if event.type() == QEvent.Type.FontChange:
            # Once every row has the new chrome font (Qt sends the change
            # to the dialog and its rows in no fixed order), as Fillet.
            QTimer.singleShot(0, self._fit_to_font)

    def _fit_to_font(self) -> None:
        # A shown dialog takes the size a fresh open at this font gets,
        # moved / clamped onto the screen (height only).
        fit_to_font(self)

    def _clamp_frame_to_available(self) -> None:
        clamp_frame_to_available(self)


def _list_names(widget: QListWidget) -> tuple:
    names = []
    for index in range(widget.count()):
        item = widget.item(index)
        text = (item.text() if item is not None else '') or ''
        if text:
            names.append(text)
    return tuple(names)


def ask_boundary_place(parent: Optional[QWidget], *,
                       dir1: Sequence[str] = (),
                       dir2: Sequence[str] = (),
                       taken_names: Sequence[str] = ()):
    """Modal form. None if the user cancels.

    ``dir1`` is the selected sketches, in pick order. The form can
    reorder within a list and move items to Direction 2. Fewer than
    two Direction 1 profiles keeps the dialog open with
    :data:`NEED_TWO_DIR1`.
    """
    dialog = BoundaryDialog(
        parent,
        dir1=dir1,
        dir2=dir2,
        title=PALETTE_TITLE,
        taken_names=taken_names,
    )
    if dialog.exec() != QDialog.DialogCode.Accepted:
        return None
    return dialog.placement()


__all__ = (
    'ASSEMBLY_REFUSAL',
    'BoundaryDialog',
    'NEED_TWO_DIR1',
    'PALETTE_DESCRIPTION',
    'PALETTE_KEYWORDS',
    'PALETTE_STEM',
    'PALETTE_TITLE',
    'ask_boundary_place',
)
