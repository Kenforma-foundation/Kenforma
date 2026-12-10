"""
kenforma.ui.design_table_dialog
===============================
Design Table… — typed grid of Part configuration rows and cells.

Opened from the Configuration dock, not a global command. The grid
is ``Part.design_table`` / ``apply_design_table``: variant names,
``Feature.param`` values with units, and ``$STATE@Feature``
suppression. Apply writes one ``part.design_table([...], active=)``
into the bound editor buffer (one undo). Assemblies keep Add… /
Activate and get an explanation instead of a table.
"""

from __future__ import annotations

from typing import Callable, Optional

from kenforma.part.design_table import parse_design_table
from kenforma.ui.configuration_emit import (
    STALE_SOURCE,
    TABLE_UNSUPPORTED,
    TABLE_UNSUPPORTED_FIX,
    SourceLiteral,
    apply_design_table_source,
    colliding_name,
    design_table_diff,
    display_from_origin,
    extract_design_table_cell_sources,
    format_display_cell,
    header_tooltip,
    suggested_copy_name,
    validate_design_table,
)
from kenforma.ui.picking import Refusal

try:
    from PyQt6.QtWidgets import (
        QAbstractItemView, QComboBox, QDialog, QDialogButtonBox,
        QHBoxLayout, QHeaderView, QLabel, QLineEdit, QMessageBox,
        QPushButton, QTableWidget, QTableWidgetItem, QVBoxLayout,
    )
    from PyQt6.QtCore import QEvent, Qt
    from PyQt6.QtGui import QColor, QFont, QFontDatabase, QPalette
    _QT = True
except ImportError:                                # pragma: no cover
    _QT = False


DESIGN_TABLE_TITLE = 'Design Table'
APPLY_LABEL = 'Apply'
DISCARD_LABEL = 'Discard'
ADD_VARIANT_LABEL = 'Add variant'
ADD_COLUMN_LABEL = 'Add column'
UNSUPPORTED_TITLE = 'Design Table — not on this host'
ACTIVE_LABEL = 'Active configuration'
PREVIEW_EMPTY = 'No changes.'
WRITE_REFUSED = 'Could not write the design table into the file.'
STALE_DOCK = (
    'Last good run — Design Table… is unavailable until the file builds.'
)
DISCARD_TITLE = 'Discard design table changes?'
DISCARD_TEXT = (
    'The design table has unapplied changes. Apply them, discard them, '
    'or keep editing.'
)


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


class DesignTableDialog(QDialog if _QT else object):
    """Typed design-table grid, or an unsupported-host explanation."""

    def __init__(
        self,
        parent=None,
        *,
        target=None,
        source: str = '',
        apply_edit: Optional[Callable] = None,
        unsupported: Optional[str] = None,
        source_get: Optional[Callable[[], str]] = None,
    ):
        if not _QT:                                # pragma: no cover
            raise ImportError('PyQt6 required')
        super().__init__(parent)
        self._target = target
        self._base = source if isinstance(source, str) else ''
        self._apply_edit = apply_edit
        self._source_get = source_get
        self._unsupported = unsupported
        self._error = ''
        self._committed = False
        self._last_edit = None
        self._clean = None
        self._origin = {}
        self._loaded = {}
        self._ask_discard = None
        self._leaving = False
        self.setObjectName('designTableDialog')
        self.setModal(True)
        if unsupported:
            self.setWindowTitle(UNSUPPORTED_TITLE)
            self._setup_unsupported(unsupported)
        else:
            self.setWindowTitle(DESIGN_TABLE_TITLE)
            self._setup_table()

    @property
    def is_unsupported(self) -> bool:
        return bool(self._unsupported)

    @property
    def unsupported_message(self) -> str:
        return self._unsupported or ''

    @property
    def last_error(self) -> str:
        return self._error

    @property
    def committed(self) -> bool:
        return self._committed

    @property
    def last_edit(self):
        return self._last_edit

    def _setup_unsupported(self, message: str) -> None:
        c = _theme_colors()
        self._paint_dialog(c)
        root = QVBoxLayout(self)
        root.setContentsMargins(12, 12, 12, 12)
        root.setSpacing(8)
        note = QLabel(message)
        note.setObjectName('designTableUnsupported')
        note.setWordWrap(True)
        note.setFont(_mono_font(11))
        note.setStyleSheet(
            f"color: {c['text']}; font-family: 'JetBrains Mono', monospace;")
        hint = QLabel(TABLE_UNSUPPORTED_FIX)
        hint.setObjectName('designTableUnsupportedFix')
        hint.setWordWrap(True)
        hint.setFont(_mono_font(10))
        hint.setStyleSheet(
            f"color: {c['subtext']}; font-family: 'JetBrains Mono', monospace;")
        root.addWidget(note)
        root.addWidget(hint)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(self.reject)
        buttons.accepted.connect(self.reject)
        root.addWidget(buttons)
        self.resize(420, 180)

    def _setup_table(self) -> None:
        c = _theme_colors()
        self._paint_dialog(c)
        root = QVBoxLayout(self)
        root.setContentsMargins(8, 8, 8, 8)
        root.setSpacing(6)

        self._grid = QTableWidget(0, 1)
        self._grid.setObjectName('designTableGrid')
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

        active_row = QHBoxLayout()
        active_lab = QLabel(ACTIVE_LABEL)
        active_lab.setStyleSheet(
            f"color: {c['subtext']}; font-family: 'JetBrains Mono', monospace;"
            ' font-size: 10px;')
        self._active = QComboBox()
        self._active.setObjectName('designTableActive')
        self._active.setFont(_mono_font(11))
        self._active.currentTextChanged.connect(self._on_active_changed)
        active_row.addWidget(active_lab)
        active_row.addWidget(self._active, 1)
        root.addLayout(active_row)

        tools = QHBoxLayout()
        self._variant_edit = QLineEdit()
        self._variant_edit.setObjectName('designTableVariantName')
        self._variant_edit.setPlaceholderText('Variant name')
        self._style_line(self._variant_edit, c)
        add_var = QPushButton(ADD_VARIANT_LABEL)
        add_var.setObjectName('designTableAddVariant')
        self._style_button(add_var, c)
        add_var.clicked.connect(self._on_add_variant)
        self._column_edit = QLineEdit()
        self._column_edit.setObjectName('designTableColumnName')
        self._column_edit.setPlaceholderText(
            'Feature.param or $STATE@Feature')
        self._style_line(self._column_edit, c)
        add_col = QPushButton(ADD_COLUMN_LABEL)
        add_col.setObjectName('designTableAddColumn')
        self._style_button(add_col, c)
        add_col.clicked.connect(self._on_add_column)
        tools.addWidget(self._variant_edit, 1)
        tools.addWidget(add_var)
        tools.addWidget(self._column_edit, 1)
        tools.addWidget(add_col)
        root.addLayout(tools)

        self._preview = QLabel(PREVIEW_EMPTY)
        self._preview.setObjectName('designTablePreview')
        self._preview.setWordWrap(True)
        # Variant names and validation sentences are typed text
        # ("Configuration 'Pad<A>&B' already exists."); plain text keeps
        # <A> from being read as a tag.
        self._preview.setTextFormat(Qt.TextFormat.PlainText)
        self._preview.setFont(_mono_font(10))
        self._preview.setStyleSheet(
            f"color: {c['subtext']}; font-family: 'JetBrains Mono', "
            'monospace; font-size: 10px; padding: 4px;')
        self._preview.setMinimumHeight(72)
        root.addWidget(self._preview)

        self._error_label = QLabel('')
        self._error_label.setObjectName('designTableError')
        self._error_label.setWordWrap(True)
        # Same typed names as the preview ("Configuration 'Pad<A>&B'
        # already exists.", "duplicate column ..."): plain text.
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
        apply_btn.setObjectName('designTableApply')
        buttons.accepted.connect(self._on_apply)
        buttons.rejected.connect(self.reject)
        root.addWidget(buttons)

        self.resize(640, 480)
        self._load_from_target()

    def _paint_dialog(self, c: dict[str, str]) -> None:
        self.setAutoFillBackground(True)
        pal = self.palette()
        pal.setColor(QPalette.ColorRole.Window, QColor(c['bg']))
        pal.setColor(QPalette.ColorRole.WindowText, QColor(c['text']))
        self.setPalette(pal)

    def _style_line(self, edit: 'QLineEdit', c: dict[str, str]) -> None:
        edit.setFont(_mono_font(11))
        edit.setStyleSheet(f"""
            QLineEdit {{
                background: {c['mantle']};
                color: {c['text']};
                font-family: 'JetBrains Mono', monospace;
                font-size: 11px;
                border: 1px solid {c['overlay']};
                padding: 4px 8px;
            }}
        """)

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
        emitted = None
        getter = getattr(self._target, 'design_table', None)
        if callable(getter):
            try:
                emitted = getter()
            except Exception:
                emitted = None
        headers = ['$CONFIGURATION']
        rows = [['Default']]
        active = 'Default'
        if isinstance(emitted, dict):
            raw_headers = list(emitted.get('headers') or headers)
            if raw_headers:
                headers = [str(h) for h in raw_headers]
            raw_rows = []
            for raw in emitted.get('rows') or ():
                cells = [format_display_cell(cell) for cell in raw]
                if cells:
                    raw_rows.append(cells)
            if raw_rows:
                rows = raw_rows
            got_active = emitted.get('active')
            if isinstance(got_active, str) and got_active:
                active = got_active
        self._grid.blockSignals(True)
        self._grid.setColumnCount(len(headers))
        self._grid.setRowCount(len(rows))
        self._set_headers(headers)
        for r, row in enumerate(rows):
            for c, value in enumerate(row):
                self._set_item(r, c, value if c < len(row) else '')
            for c in range(len(row), len(headers)):
                self._set_item(r, c, '')
        self._grid.blockSignals(False)
        self._overlay_source_cells()
        self._rebuild_active(select=active)
        self._refresh_preview()
        self._mark_clean()

    def _set_headers(self, headers) -> None:
        self._grid.setHorizontalHeaderLabels(list(headers))
        for col, header in enumerate(headers):
            item = self._grid.horizontalHeaderItem(col)
            if item is None:
                item = QTableWidgetItem(str(header))
                self._grid.setHorizontalHeaderItem(col, item)
            item.setToolTip(header_tooltip(header))

    def _set_item(self, row: int, col: int, text: str) -> None:
        item = QTableWidgetItem(str(text) if text is not None else '')
        item.setFlags(
            Qt.ItemFlag.ItemIsEnabled
            | Qt.ItemFlag.ItemIsSelectable
            | Qt.ItemFlag.ItemIsEditable)
        self._grid.setItem(row, col, item)

    def headers(self) -> tuple[str, ...]:
        names = []
        for col in range(self._grid.columnCount()):
            item = self._grid.horizontalHeaderItem(col)
            names.append(item.text() if item is not None else '')
        return tuple(names)

    def variant_names(self) -> tuple[str, ...]:
        names = []
        for row in range(self._grid.rowCount()):
            item = self._grid.item(row, 0)
            text = item.text().strip() if item is not None else ''
            names.append(text)
        return tuple(names)

    def cell_text(self, row: int, col: int) -> str:
        item = self._grid.item(row, col)
        return item.text() if item is not None else ''

    def set_cell(self, row: int, col: int, text: str) -> None:
        if self._grid.item(row, col) is None:
            self._set_item(row, col, text)
        else:
            self._grid.item(row, col).setText(str(text))

    def set_cell_by_header(self, row: int, header: str, text: str) -> bool:
        try:
            col = list(self.headers()).index(header)
        except ValueError:
            return False
        self.set_cell(row, col, text)
        return True

    def active_name(self) -> str:
        return self._active.currentText()

    def set_active(self, name: str) -> bool:
        idx = self._active.findText(name)
        if idx < 0:
            return False
        self._active.setCurrentIndex(idx)
        return True

    def preview_text(self) -> str:
        return self._preview.text()

    def is_dirty(self) -> bool:
        if self._unsupported or self._committed:
            return False
        return (self.grid_as_table(), self.active_name()) != self._clean

    def _mark_clean(self) -> None:
        self._clean = (self.grid_as_table(), self.active_name())

    def grid_as_table(self) -> list[list[str]]:
        headers = list(self.headers())
        rows = []
        for r in range(self._grid.rowCount()):
            rows.append([self.cell_text(r, c) for c in range(len(headers))])
        return [headers, *rows]

    def grid_as_emit_table(self) -> list:
        """Grid for Apply: unedited cells keep their file fragments."""
        headers = list(self.headers())
        rows = []
        for r in range(self._grid.rowCount()):
            row = []
            for c in range(len(headers)):
                text = self.cell_text(r, c)
                origin = self._origin.get((r, c))
                if origin is not None and text == self._loaded.get((r, c)):
                    row.append(SourceLiteral(origin, text))
                else:
                    row.append(text)
            rows.append(row)
        return [headers, *rows]

    def add_variant(self, name: str) -> bool:
        name = (name or '').strip()
        if not name:
            self._show_error('Configuration name must be non-empty.')
            return False
        taken = colliding_name(name, self.variant_names())
        if taken is not None:
            from kenforma.part.configuration import CONFIGURATION_EXISTS
            self._show_error(CONFIGURATION_EXISTS.format(name=taken))
            return False
        row = self._grid.rowCount()
        self._grid.blockSignals(True)
        self._grid.insertRow(row)
        self._set_item(row, 0, name)
        for col in range(1, self._grid.columnCount()):
            self._set_item(row, col, '')
        self._grid.blockSignals(False)
        self._rebuild_active(select=self.active_name() or name)
        self._hide_error()
        self._refresh_preview()
        return True

    def add_column(self, header: str) -> bool:
        header = (header or '').strip()
        if not header:
            self._show_error(
                'Column needs Feature.param or $STATE@Feature.')
            return False
        existing = [h.casefold() for h in self.headers()]
        if header.casefold() in existing:
            self._show_error(f'Design table has duplicate column {header!r}.')
            return False
        col = self._grid.columnCount()
        current = [h for h in self.headers() if h]
        self._grid.blockSignals(True)
        self._grid.setColumnCount(col + 1)
        self._set_headers(current + [header])
        for row in range(self._grid.rowCount()):
            self._set_item(row, col, '')
        self._grid.blockSignals(False)
        self._hide_error()
        self._refresh_preview()
        return True

    def current_grid_cell(self) -> tuple[int, int]:
        return self._grid.currentRow(), self._grid.currentColumn()

    def focus_cell(self, row: int, col: int) -> None:
        self._grid.setCurrentCell(row, col)
        self._grid.setFocus()

    def commit(self) -> bool:
        """Validate, write one source edit (or in-memory apply), then accept."""
        if self._unsupported:
            return False
        if callable(self._source_get):
            current = self._source_get()
            if current != self._base:
                self._show_error(STALE_SOURCE)
                return False
        try:
            payload = validate_design_table(
                self._target, self.grid_as_table(), active=self.active_name())
        except (TypeError, ValueError) as exc:
            self._show_error(str(exc))
            return False
        active = payload.get('active') or self.active_name()
        table = self.grid_as_emit_table()
        if callable(self._apply_edit):
            edit = apply_design_table_source(
                self._base, table, active=active, base=self._base)
            if isinstance(edit, Refusal):
                self._show_error(str(edit))
                return False
            if not self._apply_edit(edit):
                self._show_error(WRITE_REFUSED)
                return False
            self._last_edit = edit
        else:
            apply = getattr(self._target, 'apply_design_table', None)
            if not callable(apply):
                self._show_error(TABLE_UNSUPPORTED)
                return False
            try:
                apply(self.grid_as_table(), active=active)
            except Exception as exc:
                self._show_error(str(exc))
                return False
        self._committed = True
        self._hide_error()
        self.accept()
        return True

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
                    self._active.setFocus(Qt.FocusReason.TabFocusReason)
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
            or self._unsupported
            or not self.is_dirty()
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
        box.setObjectName('designTableDiscard')
        box.setWindowTitle(DISCARD_TITLE)
        box.setText(DISCARD_TEXT)
        apply_btn = box.addButton(
            APPLY_LABEL, QMessageBox.ButtonRole.AcceptRole)
        discard_btn = box.addButton(
            DISCARD_LABEL, QMessageBox.ButtonRole.DestructiveRole)
        box.addButton(QMessageBox.StandardButton.Cancel)
        box.exec()
        clicked = box.clickedButton()
        if clicked is apply_btn:
            return 'apply'
        if clicked is discard_btn:
            return 'discard'
        return 'stay'

    def _move_cell(self, delta: int) -> bool:
        """Move one cell. False at an edge so Tab can leave the grid."""
        rows = max(1, self._grid.rowCount())
        cols = max(1, self._grid.columnCount())
        row = max(0, self._grid.currentRow())
        col = max(0, self._grid.currentColumn())
        idx = row * cols + col + delta
        if idx < 0 or idx >= rows * cols:
            return False
        self.focus_cell(idx // cols, idx % cols)
        return True

    def _overlay_source_cells(self) -> None:
        """Keep unedited overrides as they were written in the file."""
        self._origin = {}
        self._loaded = {}
        extracted = extract_design_table_cell_sources(self._base)
        if extracted is not None:
            src_headers, src_rows, _src_active = extracted
            src_hindex = {header: index for index, header in enumerate(src_headers)}
            src_by_name = {}
            for src_row in src_rows:
                if not src_row:
                    continue
                name = (display_from_origin(src_row[0]) or '').strip()
                if name:
                    src_by_name[name] = src_row
            self._grid.blockSignals(True)
            for r in range(self._grid.rowCount()):
                src_row = src_by_name.get(self.cell_text(r, 0).strip())
                if src_row is None:
                    continue
                for c, header in enumerate(self.headers()):
                    index = src_hindex.get(header)
                    if index is None or index >= len(src_row):
                        continue
                    origin = src_row[index]
                    if not origin:
                        continue
                    shown = display_from_origin(origin)
                    if shown is None and origin.strip() in ('None', "''", '""'):
                        shown = ''
                    if shown is not None:
                        self._set_item(r, c, shown)
                    self._origin[(r, c)] = origin
            self._grid.blockSignals(False)
        for r in range(self._grid.rowCount()):
            for c in range(self._grid.columnCount()):
                self._loaded[(r, c)] = self.cell_text(r, c)

    def _on_apply(self) -> None:
        self.commit()

    def _on_add_variant(self) -> None:
        name = self._variant_edit.text().strip()
        if not name:
            names = [n for n in self.variant_names() if n]
            active = self.active_name() or (names[0] if names else 'Default')
            name = suggested_copy_name(active, names)
        if self.add_variant(name):
            self._variant_edit.clear()

    def _on_add_column(self) -> None:
        header = self._column_edit.text().strip()
        if self.add_column(header):
            self._column_edit.clear()

    def _on_item_changed(self, _item) -> None:
        self._hide_error()
        self._rebuild_active(select=self.active_name())
        self._refresh_preview()

    def _on_active_changed(self, _text: str) -> None:
        self._hide_error()
        self._refresh_preview()

    def _rebuild_active(self, select: Optional[str] = None) -> None:
        names = [n for n in self.variant_names() if n]
        current = select or self._active.currentText()
        self._active.blockSignals(True)
        self._active.clear()
        for name in names:
            self._active.addItem(name)
        if current in names:
            self._active.setCurrentText(current)
        elif names:
            self._active.setCurrentIndex(0)
        self._active.blockSignals(False)

    def _before_payload(self):
        getter = getattr(self._target, 'design_table', None)
        if not callable(getter):
            return {'rows': [], 'active': None}
        try:
            emitted = getter() or {}
        except Exception:
            return {'rows': [], 'active': None}
        headers = list(emitted.get('headers') or ['$CONFIGURATION'])
        rows = [list(row) for row in (emitted.get('rows') or ())]
        try:
            return parse_design_table(
                [headers, *rows],
                active=emitted.get('active'),
                part=self._target,
            )
        except Exception:
            return {
                'rows': [],
                'active': emitted.get('active'),
            }

    def _refresh_preview(self) -> None:
        try:
            after = validate_design_table(
                self._target, self.grid_as_table(), active=self.active_name())
        except (TypeError, ValueError) as exc:
            self._preview.setText(f'Validation: {exc}')
            return
        text = design_table_diff(self._before_payload(), after)
        self._preview.setText(text or PREVIEW_EMPTY)

    def _show_error(self, text: str) -> None:
        self._error = text
        self._error_label.setText(text)
        self._error_label.show()

    def _hide_error(self) -> None:
        self._error = ''
        self._error_label.hide()
        self._error_label.clear()


# Imported by the dock so tests can pin the same sentence.
__all__ = [
    'APPLY_LABEL',
    'DESIGN_TABLE_TITLE',
    'DesignTableDialog',
    'STALE_DOCK',
    'TABLE_UNSUPPORTED',
]
