"""
kenforma.ui.insert_part_dialog
==============================
Insert part… modal dialog. Esc and Cancel write nothing.

The decision of *what* to write lives in
:mod:`kenforma.ui.insert_part`. This widget only collects a path,
a count, and the Mate-after-insert flag.
"""

from __future__ import annotations

from pathlib import Path
from typing import Iterable, Optional

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import (
    QCheckBox, QDialog, QDialogButtonBox, QFileDialog, QFormLayout,
    QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem,
    QPushButton, QSpinBox, QVBoxLayout, QWidget,
)

from kenforma.ui.insert_part import (
    BAD_PATH, COUNT_MAX, COUNT_MIN, DIALOG_NOTE, INSERT_TITLE,
    InsertPlan, NEW_PART_TITLE, NewPartPlan, PICK_PROMPT, SELF_INSERT,
    _PART_FILTER, dest_exists_refusal,
)


class InsertPartDialog(QDialog):
    """File, recents, count, Mate after insert."""

    def __init__(
        self,
        parent: Optional[QWidget] = None,
        *,
        assembly_path: Optional[str] = None,
        recent: Optional[Iterable[str]] = None,
        start_dir: str = '',
        title: str = INSERT_TITLE,
    ):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setModal(True)
        self._assembly_path = str(assembly_path) if assembly_path else ''
        self._start_dir = start_dir or (
            str(Path(self._assembly_path).parent)
            if self._assembly_path else '')
        self._plan: Optional[InsertPlan] = None

        self._path = QLineEdit()
        self._path.setObjectName('insertPartPath')
        self._path.setPlaceholderText('bracket.kenforma')
        browse = QPushButton('Browse…')
        browse.setObjectName('insertPartBrowse')
        browse.clicked.connect(self._browse)
        path_row = QHBoxLayout()
        path_row.addWidget(self._path, 1)
        path_row.addWidget(browse)

        self._recents = QListWidget()
        self._recents.setObjectName('insertPartRecents')
        self._recents.setMinimumHeight(80)
        self._fill_recents(recent or ())
        self._recents.itemClicked.connect(self._choose_recent)

        self._count = QSpinBox()
        self._count.setObjectName('insertPartCount')
        self._count.setRange(COUNT_MIN, COUNT_MAX)
        self._count.setValue(1)

        self._mate_after = QCheckBox('Mate after insert')
        self._mate_after.setObjectName('insertPartMateAfter')
        self._mate_after.setChecked(False)

        self._note = QLabel(DIALOG_NOTE)
        self._note.setWordWrap(True)
        self._note.setObjectName('insertPartNote')

        form = QFormLayout()
        form.addRow('File', path_row)
        form.addRow('Recent parts', self._recents)
        form.addRow('Instances', self._count)
        form.addRow('', self._mate_after)
        form.addRow('', self._note)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok
            | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        self._buttons = buttons
        self._path.textChanged.connect(self._sync_ok)
        self._sync_ok()

        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(buttons)
        self.resize(480, 320)

    def file_filter(self) -> str:
        return _PART_FILTER

    def plan(self) -> Optional[InsertPlan]:
        return self._plan

    def _fill_recents(self, recent: Iterable[str]) -> None:
        self._recents.clear()
        for raw in recent:
            path = Path(raw)
            item = QListWidgetItem(f'{path.name}  —  {path.parent.name}')
            item.setData(Qt.ItemDataRole.UserRole, str(path))
            self._recents.addItem(item)

    def _choose_recent(self, item: QListWidgetItem) -> None:
        path = item.data(Qt.ItemDataRole.UserRole)
        if path:
            self._path.setText(str(path))

    def _browse(self) -> None:
        chosen, _ = QFileDialog.getOpenFileName(
            self, INSERT_TITLE, self._start_dir, self.file_filter())
        if chosen:
            self._path.setText(chosen)
            self._start_dir = str(Path(chosen).parent)

    def _resolved_path(self) -> Optional[Path]:
        text = self._path.text().strip()
        if not text:
            return None
        path = Path(text)
        if not path.is_file():
            if self._assembly_path:
                candidate = Path(self._assembly_path).parent / text
                if candidate.is_file():
                    path = candidate
        try:
            path = path.resolve()
        except (OSError, ValueError):
            return None
        if not path.is_file() or path.suffix.lower() != '.kenforma':
            return None
        return path

    def _is_self_insert(self, path: Path) -> bool:
        if not self._assembly_path:
            return False
        try:
            return path == Path(self._assembly_path).resolve()
        except (OSError, ValueError):
            return False

    def _sync_ok(self) -> None:
        path = self._resolved_path()
        self_insert = path is not None and self._is_self_insert(path)
        ok = self._buttons.button(QDialogButtonBox.StandardButton.Ok)
        if ok is not None:
            ok.setEnabled(path is not None and not self_insert)
        if self_insert:
            self._note.setText(SELF_INSERT)
        else:
            self._note.setText(DIALOG_NOTE)

    def accept(self) -> None:
        path = self._resolved_path()
        if path is None:
            self._note.setText(BAD_PATH)
            return
        if self._is_self_insert(path):
            self._note.setText(SELF_INSERT)
            return
        self._plan = InsertPlan(
            path=str(path),
            count=int(self._count.value()),
            mate_after=bool(self._mate_after.isChecked()),
        )
        super().accept()

    def reject(self) -> None:
        self._plan = None
        super().reject()


class InsertNewPartPanel(QDialog):
    """Non-modal Insert new part… panel. Never ``exec()``."""

    pick_requested = pyqtSignal()
    plan_ready = pyqtSignal(object)

    def __init__(
        self,
        parent: Optional[QWidget] = None,
        *,
        assembly_path: Optional[str] = None,
        default_name: str = 'Part',
        default_path: str = '',
        start_slot=None,
    ):
        super().__init__(parent)
        self.setWindowTitle(NEW_PART_TITLE)
        self.setModal(False)
        self.setWindowModality(Qt.WindowModality.NonModal)
        self._assembly_path = str(assembly_path) if assembly_path else ''
        self._plan: Optional[NewPartPlan] = None
        self._slot = start_slot

        self._name = QLineEdit(default_name)
        self._name.setObjectName('insertNewPartName')
        self._path = QLineEdit(default_path)
        self._path.setObjectName('insertNewPartPath')
        browse = QPushButton('Browse…')
        browse.setObjectName('insertNewPartBrowse')
        browse.clicked.connect(self._browse)
        path_row = QHBoxLayout()
        path_row.addWidget(self._path, 1)
        path_row.addWidget(browse)

        self._slot_field = QLineEdit()
        self._slot_field.setObjectName('insertNewPartSlot')
        self._slot_field.setReadOnly(True)
        self._slot_field.setPlaceholderText('optional')
        pick = QPushButton('Pick…')
        pick.setObjectName('insertNewPartPick')
        pick.setToolTip(PICK_PROMPT)
        pick.clicked.connect(self.pick_requested.emit)
        clear = QPushButton('Clear')
        clear.setObjectName('insertNewPartClear')
        clear.clicked.connect(self.clear_slot)
        slot_row = QHBoxLayout()
        slot_row.addWidget(self._slot_field, 1)
        slot_row.addWidget(pick)
        slot_row.addWidget(clear)
        self._set_slot_text()

        self._note = QLabel(
            'Esc writes nothing. A picked face or datum becomes '
            'context= on insert. Empty slot is bottom-up.')
        self._note.setWordWrap(True)
        self._note.setObjectName('insertNewPartNote')

        form = QFormLayout()
        form.addRow('Part name', self._name)
        form.addRow('Save path', path_row)
        form.addRow('Start sketch on (optional)', slot_row)
        form.addRow('', self._note)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok
            | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        self._buttons = buttons
        self._name.textChanged.connect(self._sync_path)
        self._sync_ok()

        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(buttons)
        self.resize(520, 260)

    def plan(self) -> Optional[NewPartPlan]:
        return self._plan

    def slot(self):
        return self._slot

    def set_slot(self, slot) -> None:
        self._slot = slot
        self._set_slot_text()

    def clear_slot(self) -> None:
        self._slot = None
        self._set_slot_text()

    def _set_slot_text(self) -> None:
        if self._slot is None:
            self._slot_field.setText('')
            return
        display = getattr(self._slot, 'display', None)
        self._slot_field.setText(
            display() if callable(display) else str(self._slot))

    def _assembly_dir(self) -> Path:
        if self._assembly_path:
            return Path(self._assembly_path).parent
        return Path(self._path.text() or '.').parent

    def _sync_path(self) -> None:
        name = self._name.text().strip() or 'Part'
        dest = self._assembly_dir() / f'{name}.kenforma'
        self._path.setText(str(dest))
        self._sync_ok()

    def _browse(self) -> None:
        chosen, _ = QFileDialog.getSaveFileName(
            self, NEW_PART_TITLE, self._path.text() or str(self._assembly_dir()),
            'Parts (*.kenforma)')
        if chosen:
            path = Path(chosen)
            if path.suffix.lower() != '.kenforma':
                path = path.with_suffix('.kenforma')
            self._path.setText(str(path))
            if not self._name.text().strip():
                self._name.setText(path.stem)

    def _sync_ok(self) -> None:
        ok = self._buttons.button(QDialogButtonBox.StandardButton.Ok)
        if ok is not None:
            ok.setEnabled(bool(self._name.text().strip() and self._path.text().strip()))

    def accept(self) -> None:
        name = self._name.text().strip()
        path = Path(self._path.text().strip())
        if not name or not str(path):
            return
        if path.suffix.lower() != '.kenforma':
            path = path.with_suffix('.kenforma')
        clash = dest_exists_refusal(path)
        if clash is not None:
            self._note.setText(str(clash))
            return
        self._plan = NewPartPlan(
            name=name, path=str(path), slot=self._slot)
        self.plan_ready.emit(self._plan)
        super().accept()

    def reject(self) -> None:
        self._plan = None
        self.plan_ready.emit(None)
        super().reject()
