"""
kenforma.ui.named_face_panel
============================
NamedFacePanel — dockable inspector listing the named faces of the
current Part.

Why it exists
-------------
Named-face identifiers (``Boss1.top``, ``Cut1.wall``,
``HolePattern.instance_3.Cut1.wall``, ``Boss1.side_2``) are what a
``.kendraw`` author types to anchor a view or a dimension. Until this
panel the only way to learn them was to read
``kenforma/geometry/_propagation.py``. ``docs/drawings-architecture.md``
lists the inspector as the D2 ergonomic gap.

Layout
------
┌────────────────────────────────────────────────────────────┐
│ Named faces · 12 faces                                     │ ← header
│ [ filter id or alias…                                    ] │ ← filter box
├──────────────┬────────┬───────────┬─────────┬──────────────┤
│ Face id      │ Alias  │ Kind      │ Feature │ Status       │ ← click to sort
├──────────────┼────────┼───────────┼─────────┼──────────────┤
│ Boss1.top    │ seat   │ planar    │ Boss1   │ active       │
│ Cut1.wall    │        │ cylindrical│ Cut1   │ active       │
│ Boss1.bottom │        │ planar    │ Boss1   │ split        │
└──────────────┴────────┴───────────┴─────────┴──────────────┘

Interactions
------------
- Double-click a row (any column but Alias) → copy the face id to the
  clipboard. That id is the thing that gets pasted into a ``.kendraw``.
- Double-click the Alias cell, or F2, or right-click → Rename alias →
  edit the alias in place. The edit calls ``Part.rename_face``;
  registry validation errors go to the status bar, never a dialog.
  Clearing the cell calls ``Part.clear_alias``.
- Right-click → Copy face id / Insert at cursor / Rename alias / Clear
  alias / Insert Library Feature… (active planar face; Ctrl+Shift+K).
- Filter box narrows by case-insensitive substring on id and alias.
- Clicking a face in the 3D viewport selects its row here (U1 item 2),
  clearing the filter if that is what was hiding it.

Aliases set here live on the in-memory Part only: the next run builds a
fresh Part from the source file. To keep an alias, write
``part.rename_face('Boss1.top', 'seat')`` into the ``.kenforma`` file.
The panel says so in the status bar after each rename.

All list logic (rows, filter, sort) lives in
``kenforma.ui.named_face_model`` so it is testable without Qt.

Signals
-------
face_id_copied(str)    A face id was put on the clipboard.
insert_requested(str)  A face id is wanted at the editor's cursor.
selection_changed(str) A row became current; '' when cleared.
status_message(str)    Informational text for the status bar.
error_message(str)     Registry validation failure, for the status bar.
alias_changed(str, str) identifier, new alias ('' when cleared).
"""

from __future__ import annotations

from typing import Optional

try:
    from PyQt6.QtWidgets import (
        QWidget, QVBoxLayout, QLabel, QLineEdit, QTreeWidget,
        QTreeWidgetItem, QAbstractItemView, QMenu, QApplication,
    )
    from PyQt6.QtCore import Qt, pyqtSignal
    from PyQt6.QtGui import QAction, QColor, QBrush, QKeySequence
    _QT = True
except ImportError:                                # pragma: no cover
    _QT = False

from kenforma.ui.named_face_model import COLUMNS, COLUMN_TITLES, NamedFaceModel
from kenforma.ui.product_library import (
    CLEAR_ALIAS_LABEL,
    COPY_FACE_LABEL,
    INSERT_CURSOR_LABEL,
    INSERT_LIBRARY_LABEL,
    INSERT_LIBRARY_SHORTCUT,
    INSERT_LIBRARY_TIP,
    MISSING_HOST_SHOWN,
    RENAME_ALIAS_LABEL,
    face_insert_reason,
    host_supports_library_write,
)
from kenforma.ui.scratchpad import with_session_note


# ── Catppuccin Mocha palette (matches feature_tree.py) ────────────────────────
_BG      = '#11111b'
_SURFACE = '#1e1e2e'
_MANTLE  = '#181825'
_OVERLAY = '#313244'
_TEXT    = '#cdd6f4'
_SUBTEXT = '#6c7086'
_GREEN   = '#a6e3a1'
_RED     = '#f38ba8'

#: FaceStatus value → row colour. ACTIVE reads as normal text; every
#: other status is dimmed or warned so a stale id is obvious at a glance.
_STATUS_COLOR = {
    'active':   _GREEN,
    'removed':  _RED,
    'interior': _SUBTEXT,
}

#: Column index of the editable Alias cell.
_ALIAS_COL = COLUMNS.index('alias')

# One wording for all three scratchpad panels; see kenforma.ui.scratchpad.
_RENAME_HINT = 'write part.rename_face(...) into the file to keep it'
NO_FACE_FALLBACK = 'Select an active planar face, then Insert Library Feature…'


class NamedFacePanel(QWidget if _QT else object):
    """Dockable list of the current Part's named faces."""

    if _QT:
        face_id_copied  = pyqtSignal(str)
        #: The user asked for this face id at the editor's cursor.
        insert_requested = pyqtSignal(str)
        #: A row became current — U1 item 2's row→3D half. Carries the
        #: identifier, or '' when the selection was cleared.
        selection_changed = pyqtSignal(str)
        status_message  = pyqtSignal(str)
        error_message   = pyqtSignal(str)
        alias_changed   = pyqtSignal(str, str)

    def __init__(self, parent=None):
        if not _QT:                                # pragma: no cover
            raise ImportError("PyQt6 required")
        super().__init__(parent)
        self._model = NamedFaceModel()
        self._part = None
        # Guards _on_item_changed while the tree is being repopulated —
        # setText() during a rebuild would otherwise look like an edit.
        self._populating = False
        self._library_dialog = None
        self._setup_ui()
        self._setup_library_action()

    # ── UI setup ──────────────────────────────────────────────────────────────

    def _setup_ui(self):
        self.setAutoFillBackground(True)
        from PyQt6.QtGui import QPalette
        pal = self.palette()
        pal.setColor(QPalette.ColorRole.Window, QColor(_BG))
        self.setPalette(pal)
        self.setMinimumWidth(280)

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        self._header = QLabel('Named faces')
        self._header.setStyleSheet(f"""
            QLabel {{
                background: {_MANTLE};
                color: {_SUBTEXT};
                font-family: 'JetBrains Mono', monospace;
                font-size: 10px;
                padding: 4px 8px;
                border-bottom: 1px solid {_OVERLAY};
            }}
        """)
        root.addWidget(self._header)

        self._filter_box = QLineEdit()
        self._filter_box.setPlaceholderText('filter id or alias…')
        self._filter_box.setClearButtonEnabled(True)
        self._filter_box.setStyleSheet(f"""
            QLineEdit {{
                background: {_SURFACE};
                color: {_TEXT};
                font-family: 'JetBrains Mono', monospace;
                font-size: 11px;
                border: none;
                border-bottom: 1px solid {_OVERLAY};
                padding: 4px 8px;
            }}
        """)
        self._filter_box.textChanged.connect(self._on_filter_changed)
        root.addWidget(self._filter_box)

        self._tree = QTreeWidget()
        self._tree.setColumnCount(len(COLUMNS))
        self._tree.setHeaderLabels([COLUMN_TITLES[c] for c in COLUMNS])
        self._tree.setRootIsDecorated(False)
        self._tree.setIndentation(0)
        self._tree.setAlternatingRowColors(False)
        self._tree.setSelectionMode(
            QAbstractItemView.SelectionMode.SingleSelection)
        # We sort in the model, not in the view, so the ordering rules are
        # testable without Qt. Header clicks are routed to the model.
        self._tree.setSortingEnabled(False)
        self._tree.header().setSectionsClickable(True)
        self._tree.header().sectionClicked.connect(self._on_header_clicked)
        # Only the Alias cell is editable, and only on an explicit gesture.
        self._tree.setEditTriggers(
            QAbstractItemView.EditTrigger.DoubleClicked
            | QAbstractItemView.EditTrigger.EditKeyPressed
        )
        self._tree.setStyleSheet(f"""
            QTreeWidget {{
                background: {_SURFACE};
                color: {_TEXT};
                font-family: 'JetBrains Mono', monospace;
                font-size: 11px;
                border: none;
                outline: none;
            }}
            QTreeWidget::item {{ padding: 2px 2px; border: none; }}
            QTreeWidget::item:selected {{ background: {_OVERLAY}; }}
            QHeaderView::section {{
                background: {_MANTLE};
                color: {_SUBTEXT};
                font-size: 10px;
                border: none;
                border-bottom: 1px solid {_OVERLAY};
                padding: 3px 6px;
            }}
        """)
        self._tree.itemDoubleClicked.connect(self._on_item_double_clicked)
        self._tree.itemChanged.connect(self._on_item_changed)
        self._tree.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self._tree.customContextMenuRequested.connect(self._on_context_menu)
        self._tree.currentItemChanged.connect(self._on_current_changed)
        self._tree.setToolTip(
            'Double-click a row to copy its face id. Double-click the Alias '
            'cell (or press F2) to rename.'
        )
        root.addWidget(self._tree, 1)

        # Draw the (empty) initial state so the header reads correctly
        # before the first run.
        self._repopulate()

    def _setup_library_action(self) -> None:
        """Keyboard route for the current row — not the command palette."""
        self._insert_library_action = QAction(INSERT_LIBRARY_LABEL, self)
        self._insert_library_action.setObjectName('insertLibraryFeature')
        self._insert_library_action.setShortcut(
            QKeySequence(INSERT_LIBRARY_SHORTCUT))
        self._insert_library_action.setShortcutContext(
            Qt.ShortcutContext.WidgetWithChildrenShortcut)
        self._insert_library_action.triggered.connect(
            lambda _checked=False: self.begin_insert_library_feature(
                exec_dialog=True))
        self.addAction(self._insert_library_action)
        self._sync_library_action()

    def _host_window(self):
        host = self.window() if callable(getattr(self, 'window', None)) else None
        if host_supports_library_write(host):
            return host
        parent = self.parent() if callable(getattr(self, 'parent', None)) else None
        if host_supports_library_write(parent):
            return parent
        return host if host is not None and host is not self else parent

    def _sync_library_action(self) -> None:
        action = getattr(self, '_insert_library_action', None)
        if action is None:
            return
        reason = face_insert_reason(
            self._part, self.selected_identifier(), host=self._host_window())
        action.setEnabled(reason is None)
        action.setToolTip(reason or INSERT_LIBRARY_TIP)

    # ── Public API ────────────────────────────────────────────────────────────

    def load_part(self, part) -> None:
        """Show the named faces of ``part``. Called after every successful
        part run; the filter text and sort order survive the reload."""
        self._part = part
        self._model.load_part(part)
        self._repopulate()
        self._sync_library_action()

    def clear(self) -> None:
        """Empty the list — an assembly result or a failed run."""
        self._part = None
        self._model.clear()
        self._repopulate()
        self._sync_library_action()

    def refresh(self) -> None:
        """Re-read the current Part (after undo/redo or a suppress toggle)."""
        if self._part is not None:
            self._model.load_part(self._part)
        self._repopulate()

    @property
    def current_part(self):
        """The Part whose faces are listed, or None.

        Read by the window so a viewport click only reloads the panel
        when it lands on a different instance — reloading in place would
        throw away the sort order and the selection for nothing.
        """
        return self._part

    @property
    def model(self) -> NamedFaceModel:
        """The plain-Python model. Exposed for tests and for callers that
        want the row records without walking the widget."""
        return self._model

    def selected_identifier(self) -> Optional[str]:
        item = self._tree.currentItem()
        return None if item is None else self._identifier_of(item)

    def select_identifier(self, identifier: Optional[str]) -> bool:
        """Select the row for ``identifier``. False when there is none.

        U1 item 2's 3D→row direction: a click in the viewport lands
        here. The filter box is cleared when it is hiding the face,
        because the alternative is selecting a row nobody can see and
        reporting success — the panel would look like it had ignored the
        click. Clearing is visible and undoable; a silent no-op is
        neither.
        """
        if not identifier:
            return False
        if self._model.row_for_identifier(identifier) is None:
            return False

        for _ in range(2):
            for i in range(self._tree.topLevelItemCount()):
                item = self._tree.topLevelItem(i)
                if self._identifier_of(item) == identifier:
                    self._tree.setCurrentItem(item)
                    self._tree.scrollToItem(item)
                    return True
            # Present in the model but not on screen: the filter hides
            # it. Drop the filter and look once more, never again.
            if not self._model.filter_text:
                break
            self._filter_box.setText('')   # triggers _on_filter_changed
        return False

    # ── Rendering ─────────────────────────────────────────────────────────────

    def _repopulate(self):
        self._populating = True
        try:
            self._tree.clear()
            for row in self._model.visible_rows():
                self._add_row(row)
        finally:
            self._populating = False
        self._update_header()
        for i in range(len(COLUMNS)):
            self._tree.resizeColumnToContents(i)

    def _add_row(self, row) -> 'QTreeWidgetItem':
        item = QTreeWidgetItem(self._tree)
        item.setText(COLUMNS.index('id'), row.identifier)
        item.setText(_ALIAS_COL, row.alias)
        item.setText(COLUMNS.index('kind'), row.kind)
        item.setText(COLUMNS.index('feature'), row.feature)
        item.setText(COLUMNS.index('status'), row.status)
        item.setData(0, Qt.ItemDataRole.UserRole, row.identifier)

        item.setFlags(item.flags() | Qt.ItemFlag.ItemIsEditable)
        item.setToolTip(COLUMNS.index('id'),
                        f'{row.identifier}\ndouble-click to copy')
        if row.kind_reason:
            item.setToolTip(COLUMNS.index('kind'), row.kind_reason)

        colour = _STATUS_COLOR.get(row.status, _TEXT)
        item.setForeground(COLUMNS.index('status'), QBrush(QColor(colour)))
        if not row.is_active:
            # Dim the whole row so a stale id can't be mistaken for a live one.
            for col in range(len(COLUMNS) - 1):
                item.setForeground(col, QBrush(QColor(_SUBTEXT)))
        return item

    def _update_header(self):
        arrow = ' ▾' if self._model.descending else ' ▴'
        self._header.setText(
            f'Named faces · {self._model.summary()} · '
            f'sorted by {COLUMN_TITLES[self._model.sort_column].lower()}{arrow}'
        )

    @staticmethod
    def _identifier_of(item) -> Optional[str]:
        return item.data(0, Qt.ItemDataRole.UserRole)

    # ── Interactions ──────────────────────────────────────────────────────────

    def _on_current_changed(self, current, previous):
        """Announce the current row, so the 3D view can follow it.

        Silent while ``_repopulate`` is running: clearing the tree makes
        Qt emit this with ``None``, and a run that merely refreshed the
        list would otherwise read as the user deselecting.
        """
        if self._populating:
            return
        self.selection_changed.emit(self._identifier_of(current) or ''
                                    if current is not None else '')
        self._sync_library_action()

    def _on_filter_changed(self, text: str):
        self._model.filter_text = text
        self._repopulate()

    def _on_header_clicked(self, section: int):
        if 0 <= section < len(COLUMNS):
            self._model.toggle_sort(COLUMNS[section])
            self._repopulate()

    def _on_item_double_clicked(self, item, col: int):
        # The Alias column is handled by Qt's own edit trigger.
        if col != _ALIAS_COL:
            self.copy_identifier(self._identifier_of(item))

    def copy_identifier(self, identifier: Optional[str]) -> None:
        """Put a face id on the system clipboard and announce it."""
        if not identifier:
            return
        clipboard = QApplication.clipboard()
        if clipboard is not None:
            clipboard.setText(identifier)
        self.face_id_copied.emit(identifier)
        self.status_message.emit(f'Copied face id: {identifier}')

    def begin_rename(self, identifier: Optional[str]) -> bool:
        """Select a face's row and open its alias for editing.

        The panel has done this since the alias column existed, but only
        from its own right-click menu. U2 step 3 puts *Rename face…* in
        the viewport's menu, and a viewport that reached into
        ``_tree.editItem`` would be a second place that knows how this
        panel edits.

        False when the row is not here — an assembly whose panel is
        showing a different part, or a face the run does not have.
        """
        if not identifier or not self.select_identifier(identifier):
            return False
        item = self._tree.currentItem()
        if item is None:
            return False
        self._tree.editItem(item, _ALIAS_COL)
        return True

    def insert_identifier(self, identifier: Optional[str]) -> None:
        """Ask for a face id at the editor's cursor.

        The panel does not hold the editor, so this is a request rather
        than an edit — the window connects it. Separate from
        :meth:`copy_identifier` because inserting moves the author's
        text and copying does not, and a gesture that writes should not
        share a name with one that cannot.
        """
        if not identifier:
            return
        self.insert_requested.emit(identifier)

    def row_context_menu(self, item=None) -> 'QMenu':
        """Copy / Insert identifier / alias / Insert Library Feature….

        Tests trigger actions without ``exec``. Existing alias and
        identifier actions keep their labels and behaviour.
        """
        identifier = self._identifier_of(item) if item is not None else (
            self.selected_identifier())
        row = self._model.row_for_identifier(identifier) if identifier else None

        menu = QMenu(self)
        menu.setObjectName('namedFaceRowMenu')
        menu.setToolTipsVisible(True)
        menu.setStyleSheet(f"""
            QMenu {{ background: {_SURFACE}; color: {_TEXT};
                     border: 1px solid {_OVERLAY}; font-size: 11px; }}
            QMenu::item:selected {{ background: {_OVERLAY}; }}
        """)
        copy_act = menu.addAction(COPY_FACE_LABEL)
        insert_act = menu.addAction(INSERT_CURSOR_LABEL)
        insert_act.setToolTip('Put this id in the editor, where the cursor is')
        rename_act = menu.addAction(RENAME_ALIAS_LABEL)
        clear_act = None
        if row and row.alias:
            clear_act = menu.addAction(CLEAR_ALIAS_LABEL)
        menu.addSeparator()
        library_act = menu.addAction(INSERT_LIBRARY_LABEL)
        library_act.setObjectName('insertLibraryFeatureMenu')
        library_act.setShortcut(QKeySequence(INSERT_LIBRARY_SHORTCUT))
        reason = face_insert_reason(
            self._part, identifier, host=self._host_window())
        library_act.setEnabled(reason is None)
        if reason:
            library_act.setToolTip(reason)
            library_act.setStatusTip(reason)
        else:
            library_act.setToolTip(INSERT_LIBRARY_TIP)

        copy_act.triggered.connect(
            lambda _=False, i=identifier: self.copy_identifier(i))
        insert_act.triggered.connect(
            lambda _=False, i=identifier: self.insert_identifier(i))
        rename_act.triggered.connect(
            lambda _=False, it=item: self._tree.editItem(it, _ALIAS_COL)
            if it is not None else None)
        if clear_act is not None:
            clear_act.triggered.connect(
                lambda _=False, it=item: self._apply_alias(it, '')
                if it is not None else None)
        library_act.triggered.connect(
            lambda _=False, i=identifier: self.begin_insert_library_feature(
                identifier=i, exec_dialog=True))
        return menu

    def _on_context_menu(self, pos):
        item = self._tree.itemAt(pos)
        if item is None:
            return
        self._tree.setCurrentItem(item)
        menu = self.row_context_menu(item)
        menu.exec(self._tree.viewport().mapToGlobal(pos))

    def open_library_dialog(self, identifier: Optional[str] = None):
        """Build the dialog for tests. Does not ``exec``."""
        from kenforma.ui.product_library_dialog import ProductLibraryDialog

        ident = (identifier or self.selected_identifier() or '').strip()
        host = self._host_window()
        reason = face_insert_reason(self._part, ident, host=host)
        if reason == MISSING_HOST_SHOWN:
            self.error_message.emit(reason)
            return None
        if not ident:
            self.error_message.emit(reason or NO_FACE_FALLBACK)
            return None
        row = self._model.row_for_identifier(ident)
        dialog = ProductLibraryDialog(
            self, part=self._part, face=ident, host=host, row=row)
        self._library_dialog = dialog
        return dialog

    def begin_insert_library_feature(
        self, identifier: Optional[str] = None, *, exec_dialog: bool = False,
    ) -> bool:
        """Keyboard / menu route for the current (or given) row."""
        ident = (identifier or self.selected_identifier() or '').strip()
        if ident:
            self.select_identifier(ident)
        host = self._host_window()
        reason = face_insert_reason(self._part, ident, host=host)
        if reason:
            self.error_message.emit(reason)
            return False
        dialog = self.open_library_dialog(ident)
        if dialog is None:
            return False
        if exec_dialog:
            dialog.exec()
            return bool(dialog.committed)
        return True

    def _on_item_changed(self, item, col: int):
        if self._populating or col != _ALIAS_COL:
            return
        self._apply_alias(item, item.text(_ALIAS_COL))

    # ── Rename ────────────────────────────────────────────────────────────────

    def _apply_alias(self, item, text: str) -> None:
        """Push an edited alias through ``Part.rename_face`` / ``clear_alias``.

        Validation failures from the registry (invalid characters, a
        reserved identifier shape, an alias already in use) are emitted on
        ``error_message`` for the status bar and the cell reverts — no
        modal dialog interrupts the author.
        """
        identifier = self._identifier_of(item)
        row = self._model.row_for_identifier(identifier)
        if identifier is None or row is None:
            return
        new_alias = (text or '').strip()
        if new_alias == row.alias:
            return
        if self._part is None:
            self._revert_alias_cell(item, row.alias)
            self.error_message.emit('No part loaded — run the file first (F5).')
            return

        try:
            if new_alias:
                self._part.rename_face(identifier, new_alias)
                message = with_session_note(
                    f'Renamed {identifier} → {new_alias}', _RENAME_HINT)
            else:
                self._part.clear_alias(identifier)
                # Clearing is a scratchpad edit too: the next run brings
                # the alias back if it is written into the file.
                message = with_session_note(f'Cleared alias on {identifier}')
        except KeyError:
            self._revert_alias_cell(item, row.alias)
            self.error_message.emit(f'No such face: {identifier}')
            return
        except Exception as exc:
            # InvalidAliasError / ReservedAliasError / AliasInUseError all
            # carry a message written for the user; show it verbatim.
            self._revert_alias_cell(item, row.alias)
            self.error_message.emit(str(exc))
            return

        self.alias_changed.emit(identifier, new_alias)
        self.status_message.emit(message)
        # Re-list: an alias change can reorder the list when sorted by alias.
        self._model.load_part(self._part)
        self._repopulate()

    def _revert_alias_cell(self, item, alias: str) -> None:
        was = self._populating
        self._populating = True
        try:
            item.setText(_ALIAS_COL, alias)
        finally:
            self._populating = was
