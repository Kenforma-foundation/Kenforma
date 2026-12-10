"""File → Import DXF… modal. File, target, layers, units, and position."""
from __future__ import annotations

from pathlib import Path

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QComboBox, QDialog, QDialogButtonBox, QFileDialog, QFormLayout,
    QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem,
    QPushButton, QVBoxLayout, QWidget,
)

from kenforma.ui.dxf_import_source import (
    KNOWN_INSUNITS, NEW_SKETCH_TARGETS, POS_ORIGIN, POS_PICK,
    POSITION_CHOICES, dxf_file_info, dxf_populated_layers,
    format_skip_summary, format_unit_summary, malformed_file_sentence,
    missing_file_sentence, pick_in_metres,
)
IMPORT_TITLE = 'Import DXF…'
LABEL_TARGET = 'Target'
LABEL_POSITION = 'Position'
LABEL_PICK = 'Pick point'
BTN_ALL = 'All'
BTN_NONE = 'None'
_FILE_FILTER = 'DXF Files (*.dxf);;All Files (*)'
_INSUNITS_LABEL = {
    1: 'inches', 2: 'feet', 4: 'millimetres', 5: 'centimetres', 6: 'metres'}
_INSUNITS_UNIT = {1: 'inch', 2: 'foot', 4: 'mm', 5: 'cm', 6: 'm'}
_ERROR_STYLE = 'color: #f38ba8; padding: 0 8px;'
_LABEL_STYLE = 'color: #a6adc8; padding: 0 8px;'


class DxfImportDialog(QDialog):
    def __init__(self, parent: QWidget | None = None, *, start_dir: str = '',
                 sketches=(), selected: str = '', used_warning: str = '',
                 used_for=None, length_unit: str = 'mm', lock_target: bool = False):
        super().__init__(parent)
        self.setWindowTitle(IMPORT_TITLE)
        self.setModal(True)
        self._start_dir = start_dir
        self._length_unit = length_unit or 'mm'
        self._used_for = used_for
        self._insunits = None
        self._known_units = False
        self._file_ok = False
        self._importer = None
        self._imported = False
        self._path = QLineEdit()
        self._browse_btn = QPushButton('Browse…')
        self._browse_btn.clicked.connect(self._browse)
        path_row = QHBoxLayout()
        path_row.addWidget(self._path, 1)
        path_row.addWidget(self._browse_btn)
        self._target = QComboBox()
        self._target.setEditable(False)
        self._target.setObjectName('dxfImportTarget')
        names = tuple(sketches)
        extra = () if lock_target else NEW_SKETCH_TARGETS
        for name in names + extra:
            if name:
                self._target.addItem(str(name))
        if selected:
            idx = self._target.findText(selected)
            if idx >= 0:
                self._target.setCurrentIndex(idx)
        elif self._target.count():
            self._target.setCurrentIndex(0)
        self._layers = QListWidget()
        self._layers.setMinimumHeight(100)
        self._all_btn = QPushButton(BTN_ALL)
        self._none_btn = QPushButton(BTN_NONE)
        self._all_btn.clicked.connect(lambda: self._set_layers(True))
        self._none_btn.clicked.connect(lambda: self._set_layers(False))
        layer_btns = QHBoxLayout()
        layer_btns.addWidget(self._all_btn)
        layer_btns.addWidget(self._none_btn)
        layer_btns.addStretch(1)
        self._units = QComboBox()
        self._units.setEditable(False)
        self._file_unit = QLabel('')
        self._file_unit.setWordWrap(True)
        # Names the typed file ("DXF file <v2>.dxf could not be found.");
        # plain text keeps <v2> from being a tag.
        self._file_unit.setTextFormat(Qt.TextFormat.PlainText)
        self._position = QComboBox()
        self._position.setEditable(False)
        self._position.setObjectName('dxfImportPosition')
        self._position.addItems(list(POSITION_CHOICES))
        self._position.setCurrentText(POS_ORIGIN)
        self._pick_x = QLineEdit()
        self._pick_y = QLineEdit()
        self._pick_x.setPlaceholderText(f'X ({self._length_unit})')
        self._pick_y.setPlaceholderText(f'Y ({self._length_unit})')
        pick_row = QHBoxLayout()
        pick_row.addWidget(self._pick_x)
        pick_row.addWidget(self._pick_y)
        self._pick_box = QWidget()
        self._pick_box.setLayout(pick_row)
        self._used = QLabel(used_warning or '')
        self._used.setWordWrap(True)
        # Names a typed sketch ("Sketch 'Pad<A>&B' is used by a feature.");
        # plain text keeps <A> from being a tag.
        self._used.setTextFormat(Qt.TextFormat.PlainText)
        self._used.setObjectName('dxfImportUsedWarning')
        self._summary = QLabel('')
        self._summary.setWordWrap(True)
        form = QFormLayout()
        form.addRow('File', path_row)
        form.addRow(LABEL_TARGET, self._target)
        form.addRow('Layers', self._layers)
        form.addRow('', layer_btns)
        form.addRow('Units', self._units)
        form.addRow('', self._file_unit)
        form.addRow(LABEL_POSITION, self._position)
        form.addRow(LABEL_PICK, self._pick_box)
        form.addRow('', self._used)
        form.addRow('', self._summary)
        self._form = form
        self._target.currentTextChanged.connect(self._refresh_used)
        self._refresh_used()
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok
            | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        self._buttons = buttons
        self._path.textChanged.connect(self._reload_file)
        self._units.currentIndexChanged.connect(self._sync_ok)
        self._position.currentIndexChanged.connect(self._sync_pick)
        self._pick_x.textChanged.connect(self._sync_ok)
        self._pick_y.textChanged.connect(self._sync_ok)
        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(buttons)
        self.resize(480, 420)
        self._reset_units(known=False)
        self._sync_pick()
        self._sync_ok()

    def selection(self):
        return self._path.text().strip(), self.selected_layers(), self.chosen_units()

    def chosen_target(self) -> str:
        return self._target.currentText().strip()

    def chosen_position(self) -> str:
        return self._position.currentText().strip() or POS_ORIGIN

    def chosen_pick(self):
        if self.chosen_position() != POS_PICK:
            return None
        try:
            return pick_in_metres(
                self._pick_x.text().strip(),
                self._pick_y.text().strip(),
                self._length_unit)
        except ValueError:
            return None

    def _refresh_used(self, _text: str = '') -> None:
        fn = self._used_for
        if callable(fn):
            self.set_used_warning(fn(self.chosen_target()))

    def selected_layers(self):
        checked = [
            self._layer_name(self._layers.item(i))
            for i in range(self._layers.count())
            if self._layers.item(i).checkState() == Qt.CheckState.Checked]
        return None if checked and len(checked) == self._layers.count() else checked

    def chosen_units(self):
        return {'Millimetres': 'mm', 'Inches': 'inch'}.get(self._units.currentText())

    def has_unit_choice(self) -> bool:
        return self._known_units or (
            self._units.currentIndex() >= 0 and bool(self._units.currentText()))

    def set_importer(self, fn) -> None:
        self._importer = fn
        self._imported = False

    def set_skip_summary(self, skipped) -> None:
        self._summary.setText(
            skipped if isinstance(skipped, str) else format_skip_summary(skipped))

    def set_used_warning(self, text: str) -> None:
        self._used.setText(text or '')

    def _browse(self) -> None:
        start = self._path.text().strip() or self._start_dir or ''
        chosen, _ = QFileDialog.getOpenFileName(
            self, IMPORT_TITLE, start, _FILE_FILTER)
        if chosen:
            self._path.setText(chosen)

    def _reload_file(self) -> None:
        path = self._path.text().strip()
        self._layers.clear()
        self._insunits = None
        self._known_units = False
        self._file_ok = False
        self._summary.setText('')
        self._file_unit.setStyleSheet(_LABEL_STYLE)
        if not path:
            self._reset_units(known=False)
            self._file_unit.setText('')
            self._sync_ok()
            return
        if not Path(path).is_file():
            self._reset_units(known=False)
            self._file_unit.setStyleSheet(_ERROR_STYLE)
            self._file_unit.setText(missing_file_sentence(path))
            self._sync_ok()
            return
        try:
            self._insunits, _layers = dxf_file_info(path)
            for name, count in dxf_populated_layers(path):
                item = QListWidgetItem(f'{name} ({count})')
                item.setData(Qt.ItemDataRole.UserRole, name)
                item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
                item.setCheckState(Qt.CheckState.Checked)
                self._layers.addItem(item)
        except Exception as exc:
            self._file_unit.setStyleSheet(_ERROR_STYLE)
            code = getattr(exc, 'code', '')
            if code == 'malformed' or 'malformed' in str(exc):
                self._file_unit.setText(malformed_file_sentence(path))
            elif not Path(path).is_file():
                self._file_unit.setText(missing_file_sentence(path))
            else:
                self._file_unit.setText(malformed_file_sentence(path))
            self._reset_units(known=False)
            self._sync_ok()
            return
        self._file_ok = True
        known = self._insunits in KNOWN_INSUNITS
        self._reset_units(known=known)
        if known:
            self._file_unit.setText(
                format_unit_summary(self._insunits, _INSUNITS_UNIT[self._insunits])
                + f' ({_INSUNITS_LABEL[self._insunits]})')
        else:
            shown = 'missing' if self._insunits is None else str(self._insunits)
            self._file_unit.setText(
                f'$INSUNITS {shown}. Choose millimetres or inches.')
        self._sync_ok()

    def _reset_units(self, *, known: bool) -> None:
        self._known_units = known
        self._units.blockSignals(True)
        self._units.clear()
        if known:
            self._units.addItem(
                f'File unit ({_INSUNITS_LABEL.get(self._insunits, "file")})')
            self._units.addItems(['Millimetres', 'Inches'])
            self._units.setCurrentIndex(0)
            self._units.setPlaceholderText('')
        else:
            self._units.addItems(['Millimetres', 'Inches'])
            self._units.setCurrentIndex(-1)
            self._units.setPlaceholderText('Choose millimetres or inches')
        self._units.blockSignals(False)

    def _set_layers(self, checked: bool) -> None:
        state = Qt.CheckState.Checked if checked else Qt.CheckState.Unchecked
        for i in range(self._layers.count()):
            self._layers.item(i).setCheckState(state)

    def _layer_name(self, item) -> str:
        name = item.data(Qt.ItemDataRole.UserRole)
        return name if isinstance(name, str) and name else item.text()

    def _sync_pick(self) -> None:
        self._pick_box.setVisible(self.chosen_position() == POS_PICK)
        self._sync_ok()

    def _sync_ok(self) -> None:
        pick_ok = self.chosen_position() != POS_PICK or self.chosen_pick() is not None
        self._buttons.button(QDialogButtonBox.StandardButton.Ok).setEnabled(
            self._file_ok
            and bool(self._path.text().strip())
            and self.has_unit_choice()
            and pick_ok)

    def accept(self) -> None:
        if not (self._file_ok and self.has_unit_choice()):
            return
        if self.chosen_position() == POS_PICK and self.chosen_pick() is None:
            return
        importer = self._importer
        if callable(importer) and not self._imported:
            if not importer(*self.selection()):
                return
            self._imported = True
            if self._summary.text():
                ok = self._buttons.button(QDialogButtonBox.StandardButton.Ok)
                ok.setText('Close')
                cancel = self._buttons.button(
                    QDialogButtonBox.StandardButton.Cancel)
                cancel.setEnabled(False)
                self._browse_btn.setEnabled(False)
                self._path.setReadOnly(True)
                self._layers.setEnabled(False)
                self._units.setEnabled(False)
                return
        super().accept()
