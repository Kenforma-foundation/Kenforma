"""
kenforma.ui.product_properties_dialog
=====================================
Part Properties… — length/angle table opened from the Configuration dock.

Columns are Name, Type (Length/Angle), Value, Units, and the evaluated
current value. Add and update only: no deletion, rename, equations, or
sketch-link authoring. Apply writes one ``part.set_prop`` SourceEdit
through the dock's bound callback. Preview is a before/after table and
source-impact summary; the user's program is not executed on each
keystroke.
"""

from __future__ import annotations

import html
from typing import Callable, Optional

from kenforma.ui.picking import Refusal
from kenforma.ui.product_properties import (
    ANGLE_KIND,
    ANGLE_LABEL,
    ANGLE_UNITS,
    APPLY_LIFECYCLE_TIP,
    LENGTH_KIND,
    LENGTH_LABEL,
    LENGTH_UNITS,
    LINK_TIP,
    PREVIEW_EMPTY,
    STALE_SOURCE,
    STALE_TARGET,
    UNBOUND,
    _lossless_magnitude,
    apply_part_properties_source,
    authored_set_prop_literals,
    document_unit_name,
    format_evaluated,
    host_supports_part_properties,
    linked_property_usage,
    preview_part_properties,
    quantity_kind,
    quantity_magnitude,
    quantity_unit_name,
    validate_property_rows,
)

try:
    from PyQt6.QtWidgets import (
        QAbstractItemView, QComboBox, QDialog, QDialogButtonBox,
        QHBoxLayout, QHeaderView, QLabel, QMessageBox, QPushButton,
        QTableWidget, QTableWidgetItem, QVBoxLayout,
    )
    from PyQt6.QtCore import QEvent, Qt
    from PyQt6.QtGui import QColor, QFont, QFontDatabase, QPalette
    _QT = True
except ImportError:                                # pragma: no cover
    _QT = False


PROPERTIES_TITLE = 'Part Properties'
APPLY_LABEL = 'Apply'
DISCARD_LABEL = 'Discard'
DISCARD_TITLE = 'Discard part property changes?'
DISCARD_TEXT = (
    'The part properties have unapplied changes. Apply them, discard them, '
    'or keep editing.'
)
ADD_PROPERTY_LABEL = 'Add property'
WRITE_REFUSED = 'Could not write the part properties into the file.'
HEADERS = ('Name', 'Type', 'Value', 'Units', 'Current')
COL_NAME, COL_TYPE, COL_VALUE, COL_UNITS, COL_CURRENT = range(5)


def _theme_colors() -> dict[str, str]:
    from kenforma.ui.theme import chrome_tokens, current_theme

    theme = current_theme()
    tokens = chrome_tokens(theme)
    return {
        'bg': tokens['window'],
        'surface': tokens['surface'],
        'mantle': tokens['checked_bg'],
        'overlay': tokens['line'],
        'text': tokens['text'],
        'subtext': tokens['secondary'],
        'accent': tokens['accent'],
        'error': theme.hex('error'),
        'button_hover_fg': tokens['button_hover_fg'],
        'button_hover_bg': tokens['button_hover_bg'],
    }


def _mono_font(point=11) -> 'QFont':
    font = QFont()
    font.setPointSize(point)
    for family in ('JetBrains Mono', 'Cascadia Code', 'Consolas',
                   'Courier New'):
        if family in QFontDatabase.families():
            font.setFamily(family)
            break
    return font


class ProductPropertiesDialog(QDialog if _QT else object):
    """Modal length/angle property table for one Part."""

    def __init__(
        self,
        parent=None,
        *,
        target=None,
        source: str = '',
        apply_edit: Optional[Callable] = None,
        source_get: Optional[Callable[[], str]] = None,
        target_get: Optional[Callable] = None,
    ):
        if not _QT:                                # pragma: no cover
            raise ImportError('PyQt6 required')
        super().__init__(parent)
        self._target = target
        self._target_id = id(target) if target is not None else None
        self._base = source if isinstance(source, str) else ''
        self._apply_edit = apply_edit
        self._source_get = source_get
        self._target_get = target_get
        self._error = ''
        self._cell_error: tuple[int, int] | None = None
        self._committed = False
        self._last_edit = None
        self._original_names: tuple[str, ...] = ()
        self._origins: dict[int, str] = {}
        self._ask_discard = None
        self._leaving = False
        self.setObjectName('productPropertiesDialog')
        self.setModal(True)
        self.setWindowTitle(PROPERTIES_TITLE)
        self._setup_table()

    @property
    def last_error(self) -> str:
        return self._error

    @property
    def committed(self) -> bool:
        return self._committed

    @property
    def last_edit(self):
        return self._last_edit

    @property
    def cell_error(self):
        return self._cell_error

    def _setup_table(self) -> None:
        c = _theme_colors()
        self._paint_dialog(c)
        root = QVBoxLayout(self)
        root.setContentsMargins(8, 8, 8, 8)
        root.setSpacing(6)

        note = QLabel(LINK_TIP)
        note.setObjectName('productPropertiesLinkTip')
        note.setWordWrap(True)
        note.setFont(_mono_font(10))
        note.setStyleSheet(
            f"color: {c['subtext']}; font-family: 'JetBrains Mono', "
            'monospace; font-size: 10px; padding: 2px 4px;')
        note.setToolTip(LINK_TIP)
        root.addWidget(note)

        self._grid = QTableWidget(0, len(HEADERS))
        self._grid.setObjectName('productPropertiesGrid')
        self._grid.setFont(_mono_font(11))
        self._grid.setTabKeyNavigation(False)
        self._grid.setSelectionBehavior(
            QAbstractItemView.SelectionBehavior.SelectItems)
        self._grid.setEditTriggers(
            QAbstractItemView.EditTrigger.DoubleClicked
            | QAbstractItemView.EditTrigger.EditKeyPressed
            | QAbstractItemView.EditTrigger.AnyKeyPressed
            | QAbstractItemView.EditTrigger.SelectedClicked
        )
        header = self._grid.horizontalHeader()
        header.setStretchLastSection(True)
        header.setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self._grid.verticalHeader().setVisible(False)
        self._grid.setHorizontalHeaderLabels(list(HEADERS))
        for col, title in enumerate(HEADERS):
            item = self._grid.horizontalHeaderItem(col)
            if item is not None and title == 'Current':
                item.setToolTip('Evaluated current value')
        self._grid.setStyleSheet(f"""
            QTableWidget {{
                background: {c['surface']};
                color: {c['text']};
                font-family: 'JetBrains Mono', monospace;
                font-size: 11px;
                gridline-color: {c['overlay']};
                outline: none;
            }}
            QHeaderView::section {{
                background: {c['mantle']};
                color: {c['subtext']};
                font-family: 'JetBrains Mono', monospace;
                font-size: 10px;
                border: none;
                border-bottom: 1px solid {c['overlay']};
                padding: 3px 6px;
            }}
        """)
        self._grid.itemChanged.connect(self._on_item_changed)
        self._grid.installEventFilter(self)
        root.addWidget(self._grid, 1)

        tools = QHBoxLayout()
        add_btn = QPushButton(ADD_PROPERTY_LABEL)
        add_btn.setObjectName('productPropertiesAdd')
        self._style_button(add_btn, c)
        add_btn.clicked.connect(self.add_property)
        tools.addWidget(add_btn)
        tools.addStretch(1)
        root.addLayout(tools)

        self._preview = QLabel(PREVIEW_EMPTY)
        self._preview.setObjectName('productPropertiesPreview')
        self._preview.setWordWrap(True)
        self._preview.setFont(_mono_font(10))
        self._preview.setStyleSheet(
            f"color: {c['subtext']}; font-family: 'JetBrains Mono', "
            'monospace; font-size: 10px; padding: 4px;')
        self._preview.setMinimumHeight(96)
        self._preview.setToolTip(APPLY_LIFECYCLE_TIP)
        root.addWidget(self._preview)

        self._error_label = QLabel('')
        self._error_label.setObjectName('productPropertiesError')
        self._error_label.setWordWrap(True)
        # Refusals quote the typed property name ("Renaming 'Width' to
        # 'Wid<b>th'"); plain text keeps <b> from being a tag.
        self._error_label.setTextFormat(Qt.TextFormat.PlainText)
        self._error_label.setFont(_mono_font(10))
        self._error_label.setStyleSheet(
            f"color: {c['error']}; font-family: 'JetBrains Mono', "
            'monospace; font-size: 10px; padding: 2px 4px;')
        self._error_label.hide()
        root.addWidget(self._error_label)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok
            | QDialogButtonBox.StandardButton.Cancel)
        apply_btn = buttons.button(QDialogButtonBox.StandardButton.Ok)
        apply_btn.setText(APPLY_LABEL)
        apply_btn.setObjectName('productPropertiesApply')
        apply_btn.setToolTip(APPLY_LIFECYCLE_TIP)
        self._apply_btn = apply_btn
        buttons.accepted.connect(self._on_apply)
        buttons.rejected.connect(self.reject)
        root.addWidget(buttons)

        self.resize(640, 420)
        self._load_from_target()

    def _paint_dialog(self, c: dict[str, str]) -> None:
        self.setAutoFillBackground(True)
        pal = self.palette()
        pal.setColor(QPalette.ColorRole.Window, QColor(c['bg']))
        pal.setColor(QPalette.ColorRole.WindowText, QColor(c['text']))
        self.setPalette(pal)

    def _style_button(self, btn: 'QPushButton', c: dict[str, str]) -> None:
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        btn.setFont(_mono_font(11))
        btn.setStyleSheet(f"""
            QPushButton {{
                background: {c['mantle']};
                color: {c['text']};
                font-family: 'JetBrains Mono', monospace;
                font-size: 11px;
                border: 1px solid {c['overlay']};
                padding: 4px 10px;
            }}
            QPushButton:hover {{
                background: {c['button_hover_bg']};
                color: {c['button_hover_fg']};
            }}
        """)

    def _load_from_target(self) -> None:
        table = {}
        if host_supports_part_properties(self._target):
            try:
                table = self._target.property_table() or {}
            except Exception:
                table = {}
        usage = linked_property_usage(self._target)
        self._original_names = tuple(table)
        authored = authored_set_prop_literals(self._base or '')
        if isinstance(authored, Refusal):
            self._show_error(str(authored), cell=None)
            authored = {}
        self._grid.blockSignals(True)
        self._grid.setRowCount(0)
        self._origins = {}
        for name, qty in table.items():
            kind = quantity_kind(qty) or LENGTH_KIND
            lit = authored.get(name)
            if lit is not None:
                unit = lit['unit_name']
                magnitude = lit['magnitude_text']
            else:
                unit = quantity_unit_name(qty, kind=kind)
                magnitude = _lossless_magnitude(quantity_magnitude(qty))
            row = self._append_row(
                name=name,
                kind=kind,
                value=magnitude,
                unit=unit,
                current=format_evaluated(qty, self._target),
                origin=name,
                locked_name=True,
            )
            tip = LINK_TIP
            labels = usage.get(name) or ()
            if labels:
                tip = LINK_TIP + ' Currently linked: ' + '; '.join(labels) + '.'
            name_item = self._grid.item(row, COL_NAME)
            if name_item is not None:
                name_item.setToolTip(tip)
        self._grid.blockSignals(False)
        self._refresh_preview()

    def _append_row(
        self,
        *,
        name: str = '',
        kind: str = LENGTH_KIND,
        value: str = '',
        unit: str | None = None,
        current: str = '',
        origin: str | None = None,
        locked_name: bool = False,
    ) -> int:
        row = self._grid.rowCount()
        self._grid.insertRow(row)
        name_item = QTableWidgetItem(name)
        flags = (
            Qt.ItemFlag.ItemIsEnabled
            | Qt.ItemFlag.ItemIsSelectable
        )
        if locked_name:
            name_item.setFlags(flags)
        else:
            name_item.setFlags(
                flags | Qt.ItemFlag.ItemIsEditable)
        self._grid.setItem(row, COL_NAME, name_item)

        type_box = QComboBox()
        type_box.setObjectName(f'productPropertiesType_{row}')
        type_box.addItems([LENGTH_LABEL, ANGLE_LABEL])
        type_box.setCurrentText(
            LENGTH_LABEL if kind == LENGTH_KIND else ANGLE_LABEL)
        type_box.currentTextChanged.connect(
            lambda _t, r=row: self._on_type_changed(r))
        self._style_combo(type_box)
        self._grid.setCellWidget(row, COL_TYPE, type_box)

        value_item = QTableWidgetItem(value)
        value_item.setFlags(
            Qt.ItemFlag.ItemIsEnabled
            | Qt.ItemFlag.ItemIsSelectable
            | Qt.ItemFlag.ItemIsEditable)
        self._grid.setItem(row, COL_VALUE, value_item)

        if unit is None:
            unit = document_unit_name(self._target, kind)
        units_box = QComboBox()
        units_box.setObjectName(f'productPropertiesUnits_{row}')
        self._fill_units(units_box, kind, unit)
        units_box.currentTextChanged.connect(
            lambda _t, r=row: self._on_units_changed(r))
        self._style_combo(units_box)
        self._grid.setCellWidget(row, COL_UNITS, units_box)

        current_item = QTableWidgetItem(current)
        current_item.setFlags(
            Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable)
        current_item.setToolTip('Evaluated current value')
        self._grid.setItem(row, COL_CURRENT, current_item)

        if origin:
            self._origins[row] = origin
        return row

    def _style_combo(self, box: 'QComboBox') -> None:
        c = _theme_colors()
        box.setFont(_mono_font(11))
        box.setStyleSheet(f"""
            QComboBox {{
                background: {c['mantle']};
                color: {c['text']};
                font-family: 'JetBrains Mono', monospace;
                font-size: 11px;
                border: 1px solid {c['overlay']};
                padding: 2px 6px;
            }}
        """)

    def _fill_units(self, box: 'QComboBox', kind: str, selected: str) -> None:
        names = LENGTH_UNITS if kind == LENGTH_KIND else ANGLE_UNITS
        box.blockSignals(True)
        box.clear()
        box.addItems(list(names))
        if selected and box.findText(selected) < 0:
            box.addItem(selected)
        if selected:
            box.setCurrentText(selected)
        elif box.count():
            box.setCurrentIndex(0)
        box.blockSignals(False)

    def add_property(self, name: str = '', *, kind: str = LENGTH_KIND,
                     value: str = '', unit: str | None = None) -> int:
        self._grid.blockSignals(True)
        row = self._append_row(
            name=name, kind=kind, value=value, unit=unit, current='')
        self._grid.blockSignals(False)
        self._hide_error()
        self._refresh_preview()
        self.focus_cell(row, COL_NAME)
        return row

    def headers(self) -> tuple[str, ...]:
        return HEADERS

    def row_count(self) -> int:
        return self._grid.rowCount()

    def cell_text(self, row: int, col: int) -> str:
        if col == COL_TYPE:
            box = self._grid.cellWidget(row, COL_TYPE)
            return box.currentText() if box is not None else ''
        if col == COL_UNITS:
            box = self._grid.cellWidget(row, COL_UNITS)
            return box.currentText() if box is not None else ''
        item = self._grid.item(row, col)
        return item.text() if item is not None else ''

    def set_cell(self, row: int, col: int, text: str) -> None:
        if col == COL_TYPE:
            box = self._grid.cellWidget(row, COL_TYPE)
            if box is not None:
                box.setCurrentText(str(text))
            return
        if col == COL_UNITS:
            box = self._grid.cellWidget(row, COL_UNITS)
            if box is not None:
                if box.findText(str(text)) < 0:
                    box.addItem(str(text))
                box.setCurrentText(str(text))
            return
        item = self._grid.item(row, col)
        if item is None:
            item = QTableWidgetItem(str(text))
            self._grid.setItem(row, col, item)
        else:
            item.setText(str(text))

    def set_row(self, row: int, *, name=None, type=None, value=None,
                unit=None) -> None:
        if name is not None:
            self.set_cell(row, COL_NAME, name)
        if type is not None:
            self.set_cell(row, COL_TYPE, type)
        if value is not None:
            self.set_cell(row, COL_VALUE, value)
        if unit is not None:
            self.set_cell(row, COL_UNITS, unit)

    def grid_as_rows(self) -> list[dict]:
        rows = []
        for r in range(self._grid.rowCount()):
            type_text = self.cell_text(r, COL_TYPE)
            kind = LENGTH_KIND if type_text == LENGTH_LABEL else ANGLE_KIND
            origin = self._origins.get(r)
            rows.append({
                'name': self.cell_text(r, COL_NAME),
                'kind': kind,
                'type': type_text,
                'value': self.cell_text(r, COL_VALUE),
                'unit': self.cell_text(r, COL_UNITS),
                'origin_name': origin,
            })
        return rows

    def preview_text(self) -> str:
        return self._preview.text()

    def apply_enabled(self) -> bool:
        return bool(self._apply_btn.isEnabled())

    def focus_cell(self, row: int, col: int) -> None:
        self._grid.setCurrentCell(row, col)
        self._grid.setFocus()

    def current_grid_cell(self) -> tuple[int, int]:
        return self._grid.currentRow(), self._grid.currentColumn()

    def commit(self) -> bool:
        """Validate, write one source edit, then accept."""
        if not callable(self._apply_edit):
            self._show_error(UNBOUND, cell=None)
            return False
        if callable(self._source_get):
            current = self._source_get()
            if current != self._base:
                self._show_error(STALE_SOURCE, cell=None)
                return False
        if callable(self._target_get):
            live = self._target_get()
            if live is not self._target or id(live) != self._target_id:
                self._show_error(STALE_TARGET, cell=None)
                return False
        rows = self.grid_as_rows()
        cell = self._first_invalid_cell(rows)
        cleaned = validate_property_rows(
            rows, part=self._target, original_names=self._original_names,
            source=self._base)
        if isinstance(cleaned, Refusal):
            self._show_error(str(cleaned), cell=cell)
            return False
        edit = apply_part_properties_source(
            self._base, rows, part=self._target,
            original_names=self._original_names, base=self._base)
        if isinstance(edit, Refusal):
            self._show_error(str(edit), cell=cell)
            return False
        if edit.text == self._base:
            self._last_edit = edit
            self._committed = True
            self._hide_error()
            self.accept()
            return True
        if not self._apply_edit(edit):
            self._show_error(WRITE_REFUSED, cell=None)
            return False
        self._last_edit = edit
        self._committed = True
        live = self._target_get() if callable(self._target_get) else self._target
        if live is not None:
            self._target = live
            self._target_id = id(live)
        self._refresh_current_column()
        self._hide_error()
        self.accept()
        return True

    def _refresh_current_column(self) -> None:
        if not host_supports_part_properties(self._target):
            return
        try:
            table = self._target.property_table() or {}
        except Exception:
            return
        self._grid.blockSignals(True)
        for r in range(self._grid.rowCount()):
            name = self.cell_text(r, COL_NAME).strip()
            qty = table.get(name)
            item = self._grid.item(r, COL_CURRENT)
            if item is None:
                continue
            item.setText(format_evaluated(qty, self._target) if qty else '')
        self._grid.blockSignals(False)

    def _first_invalid_cell(self, rows) -> tuple[int, int] | None:
        seen = {}
        for index, row in enumerate(rows):
            name = (row.get('name') or '').strip()
            if not name:
                return (index, COL_NAME)
            if name in seen:
                return (index, COL_NAME)
            seen[name] = index
            probe = validate_property_rows(
                [row], part=self._target,
                original_names=() if not row.get('origin_name') else (
                    row.get('origin_name'),),
                source=self._base)
            if isinstance(probe, Refusal):
                message = str(probe)
                if 'name' in message.lower() and 'empty' in message.lower():
                    return (index, COL_NAME)
                if 'twice' in message.lower() or 'duplicate' in message.lower():
                    return (index, COL_NAME)
                if 'Type must' in message:
                    return (index, COL_TYPE)
                if 'Unit ' in message or 'unit' in message.lower():
                    return (index, COL_UNITS)
                return (index, COL_VALUE)
        return None

    def eventFilter(self, obj, event):
        grid = getattr(self, '_grid', None)
        if obj is grid and event.type() == QEvent.Type.KeyPress:
            key = event.key()
            mods = event.modifiers()
            if key in (Qt.Key.Key_Tab, Qt.Key.Key_Backtab):
                backward = (
                    key == Qt.Key.Key_Backtab
                    or bool(mods & Qt.KeyboardModifier.ShiftModifier)
                )
                if self._move_cell(-1 if backward else 1):
                    return True
                if backward:
                    self.focusPreviousChild()
                else:
                    self._apply_btn.setFocus(Qt.FocusReason.TabFocusReason)
                return True
            if key == Qt.Key.Key_Escape:
                if grid.state() == QAbstractItemView.State.EditingState:
                    return False
                self.reject()
                return True
        return super().eventFilter(obj, event)

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Escape:
            self.reject()
            return
        super().keyPressEvent(event)

    def reject(self):
        if not self._confirm_leave():
            return
        super().reject()

    def closeEvent(self, event):
        if not self._confirm_leave():
            event.ignore()
            return
        event.accept()
        super().closeEvent(event)

    def _confirm_leave(self) -> bool:
        """True when Esc / Cancel / close may dismiss the dialog."""
        if getattr(self, '_leaving', False):
            return True
        decision = self._discard_decision()
        if decision == 'stay':
            row, col = self.current_grid_cell()
            self.focus_cell(max(0, row), max(0, col))
            return False
        if decision == 'apply':
            if not self.commit():
                return False
            self._leaving = True
            return True
        self._leaving = True
        return True

    def _discard_decision(self) -> str:
        """``apply`` / ``discard`` / ``stay`` for Esc, Cancel, and close."""
        if (
            getattr(self, '_leaving', False)
            or self._committed
            or not self._is_dirty()
        ):
            return 'discard'
        ask = getattr(self, '_ask_discard', None)
        if callable(ask):
            result = ask()
            if result in ('apply', 'discard', 'stay'):
                return result
            return 'discard' if result else 'stay'
        if not self.isVisible():
            return 'discard'
        box = QMessageBox(self)
        box.setObjectName('productPropertiesDiscard')
        box.setWindowTitle(DISCARD_TITLE)
        box.setText(DISCARD_TEXT)
        apply_btn = box.addButton(
            APPLY_LABEL, QMessageBox.ButtonRole.AcceptRole)
        discard_btn = box.addButton(
            DISCARD_LABEL, QMessageBox.ButtonRole.DestructiveRole)
        cancel_btn = box.addButton(QMessageBox.StandardButton.Cancel)
        box.setDefaultButton(cancel_btn)
        box.setEscapeButton(cancel_btn)
        box.exec()
        clicked = box.clickedButton()
        if clicked is apply_btn:
            return 'apply'
        if clicked is discard_btn:
            return 'discard'
        return 'stay'

    def _is_dirty(self) -> bool:
        if self._committed:
            return False
        current = [row['name'] for row in self.grid_as_rows() if row['name']]
        if tuple(current) != self._original_names:
            return True
        cleaned = validate_property_rows(
            self.grid_as_rows(), part=self._target,
            original_names=self._original_names, source=self._base)
        if isinstance(cleaned, Refusal):
            return True
        if not host_supports_part_properties(self._target):
            return bool(cleaned)
        table = self._target.property_table() or {}
        if len(cleaned) != len(table):
            return True
        for row in cleaned:
            qty = table.get(row['name'])
            if qty is None:
                return True
            if quantity_kind(qty) != row['kind']:
                return True
            if abs(quantity_magnitude(qty) - row['magnitude']) > 1e-12:
                return True
        return False

    def _move_cell(self, delta: int) -> bool:
        rows = max(1, self._grid.rowCount())
        cols = max(1, self._grid.columnCount())
        row = max(0, self._grid.currentRow())
        col = max(0, self._grid.currentColumn())
        idx = row * cols + col + delta
        if idx < 0 or idx >= rows * cols:
            return False
        self.focus_cell(idx // cols, idx % cols)
        return True

    def _on_apply(self) -> None:
        self.commit()

    def _on_item_changed(self, _item) -> None:
        self._hide_error()
        self._refresh_preview()

    def _on_type_changed(self, row: int) -> None:
        type_text = self.cell_text(row, COL_TYPE)
        kind = LENGTH_KIND if type_text == LENGTH_LABEL else ANGLE_KIND
        box = self._grid.cellWidget(row, COL_UNITS)
        if box is not None:
            selected = document_unit_name(self._target, kind)
            current = box.currentText()
            allowed = LENGTH_UNITS if kind == LENGTH_KIND else ANGLE_UNITS
            if current in allowed:
                selected = current
            self._fill_units(box, kind, selected)
        self._hide_error()
        self._refresh_preview()

    def _on_units_changed(self, _row: int) -> None:
        self._hide_error()
        self._refresh_preview()

    def _refresh_preview(self) -> None:
        rows = self.grid_as_rows()
        cell = self._first_invalid_cell(rows)
        try:
            preview = preview_part_properties(
                self._base, rows, part=self._target,
                original_names=self._original_names, base=self._base)
        except Exception as exc:
            preview = Refusal(
                f'Part Properties… could not preview this file ({type(exc).__name__}).',
                'Nothing was written.',
            )
        if isinstance(preview, Refusal):
            self._preview.setText('Fix the highlighted cell before Apply.')
            self._apply_btn.setEnabled(False)
            self._mark_cell_error(cell, str(preview))
            self._error = str(preview)
            self._error_label.setText(str(preview))
            self._error_label.show()
            return
        self._apply_btn.setEnabled(True)
        self._clear_cell_error()
        self._preview.setText(preview or PREVIEW_EMPTY)

    def _cell_error_tip(self, message: str) -> str:
        # The refusal quotes a typed name ("Wid<b>th&x"); wrap only when
        # Qt would read the tip as rich text, so a markup-free sentence
        # stays a literal toolTip().
        if message and Qt.mightBeRichText(message):
            return f'<qt>{html.escape(message, quote=False)}</qt>'
        return message

    def _mark_cell_error(self, cell, message: str) -> None:
        self._clear_cell_error()
        self._cell_error = cell
        if cell is None:
            return
        row, col = cell
        item = self._grid.item(row, col)
        ink = _theme_colors()
        tip = self._cell_error_tip(message)
        if item is not None:
            self._grid.blockSignals(True)
            item.setToolTip(tip)
            item.setForeground(QColor(ink['error']))
            self._grid.blockSignals(False)
        widget = self._grid.cellWidget(row, col)
        if widget is not None:
            widget.setToolTip(tip)

    def _clear_cell_error(self) -> None:
        if self._cell_error is None:
            return
        row, col = self._cell_error
        self._cell_error = None
        item = self._grid.item(row, col)
        ink = _theme_colors()
        if item is not None:
            self._grid.blockSignals(True)
            item.setForeground(QColor(ink['text']))
            self._grid.blockSignals(False)

    def _show_error(self, text: str, cell=None) -> None:
        self._error = text
        self._error_label.setText(text)
        self._error_label.show()
        self._apply_btn.setEnabled(False)
        if cell is not None:
            self._mark_cell_error(cell, text)

    def _hide_error(self) -> None:
        self._error = ''
        self._error_label.hide()
        self._error_label.clear()
        self._clear_cell_error()


__all__ = [
    'ADD_PROPERTY_LABEL',
    'APPLY_LABEL',
    'HEADERS',
    'PROPERTIES_TITLE',
    'ProductPropertiesDialog',
    'WRITE_REFUSED',
]
