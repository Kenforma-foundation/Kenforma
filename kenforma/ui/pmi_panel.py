"""
kenforma.ui.pmi_panel
=====================
PmiPanel — dockable inspector listing D7 geometric tolerances
and the dimensions-only dataset.

Why it exists
-------------
``Part.tolerances`` is what STEP 4e writes and what
``Drawing.declared_tolerances`` already reads (#580). ``Part.dimensions``
is the size/location table the sheet consume now joins. View ▸ PMI
lists both — an inspector, not the 3D overlay, and not a
claim that D7 is done.

Layout
------
The dock is a filterable table: Face, Characteristic, Zone, Datums,
and On (part / sheet / both). A typical pair of rows::

    Boss1.top   FLATNESS   0.050      (empty)   both
    Cut1.wall   POSITION   D0.100(M)  A B(M) C  part

Interactions
------------
- Double-click a row → copy the ``FeatureControlFrame.of`` snippet
  (or the sheet frame's ASCII text when the requirement is
  sheet-only).
- Right-click → Copy snippet / Insert at cursor.
- Filter box narrows by case-insensitive substring.
- Clicking a header sorts; click again to reverse.

All list logic lives in ``kenforma.ui.pmi`` so it is testable
without Qt.

Signals
-------
snippet_copied(str)     A snippet was put on the clipboard.
insert_requested(str)   A snippet is wanted at the editor's cursor.
selection_changed(str)  A row became current; '' when cleared.
                        Carries the face id, so the 3D view can
                        follow it the way Named faces already does.
status_message(str)     Informational text for the status bar.
"""

from __future__ import annotations

from typing import Optional

try:
    from PyQt6.QtWidgets import (
        QWidget, QVBoxLayout, QLabel, QLineEdit, QTreeWidget,
        QTreeWidgetItem, QAbstractItemView, QMenu, QApplication,
    )
    from PyQt6.QtCore import Qt, pyqtSignal
    from PyQt6.QtGui import QColor, QBrush, QPalette
    _QT = True
except ImportError:                                # pragma: no cover
    _QT = False

from kenforma.ui.tooltip_text import plain_tooltip
from kenforma.ui.pmi import (
    COLUMNS, COLUMN_TITLES, COVERAGE_BOTH, COVERAGE_PART, COVERAGE_SHEET,
    PmiModel,
)


# ── Catppuccin Mocha palette (matches feature_tree.py) ────────────────────────
_BG      = '#11111b'
_SURFACE = '#1e1e2e'
_MANTLE  = '#181825'
_OVERLAY = '#313244'
_TEXT    = '#cdd6f4'
_SUBTEXT = '#6c7086'
_GREEN   = '#a6e3a1'
_YELLOW  = '#f9e2af'
_PEACH   = '#fab387'

_COVERAGE_COLOR = {
    COVERAGE_BOTH:  _GREEN,
    COVERAGE_PART:  _YELLOW,
    COVERAGE_SHEET: _PEACH,
}


#: Feature names may hold ``<`` / ``&`` (``Pad<A>``); the shared helper
#: escapes them so a bare string is not read as rich text.
tooltip_html = plain_tooltip


def suspended_tolerance_notes(part) -> dict:
    """``(face_id, characteristic) -> sentence`` for suspended tolerances.

    Reads the public ``Part.suspended_tolerances`` and keeps each
    :class:`Suspension`'s own ``message()`` — the sentence the
    suppress warning and the release refusal already use. No part,
    no attribute, or a part that raises gives ``{}``.
    """
    if part is None:
        return {}
    try:
        rows = tuple(getattr(part, 'suspended_tolerances', ()) or ())
    except Exception:
        return {}
    notes = {}
    for row in rows:
        message = getattr(row, 'message', None)
        if not callable(message):
            continue
        notes[(str(getattr(row, 'face_id', '')),
               str(getattr(row, 'label', '')))] = message()
    return notes


class PmiPanel(QWidget if _QT else object):
    """Dockable list of the current run's geometric tolerances."""

    if _QT:
        snippet_copied = pyqtSignal(str)
        insert_requested = pyqtSignal(str)
        selection_changed = pyqtSignal(str)
        status_message = pyqtSignal(str)

    def __init__(self, parent=None):
        if not _QT:                                # pragma: no cover
            raise ImportError('PyQt6 required')
        super().__init__(parent)
        self._model = PmiModel()
        self._suspended: dict = {}
        self._populating = False
        self._setup_ui()

    def _setup_ui(self):
        self.setAutoFillBackground(True)
        pal = self.palette()
        pal.setColor(QPalette.ColorRole.Window, QColor(_BG))
        self.setPalette(pal)
        self.setMinimumWidth(280)

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        self._header = QLabel('PMI')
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
        self._filter_box.setPlaceholderText('filter face or characteristic…')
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
        self._tree.setSortingEnabled(False)
        self._tree.header().setSectionsClickable(True)
        self._tree.header().sectionClicked.connect(self._on_header_clicked)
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
        self._tree.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self._tree.customContextMenuRequested.connect(self._on_context_menu)
        self._tree.currentItemChanged.connect(self._on_current_changed)
        self._tree.setToolTip(
            'Double-click a row to copy a FeatureControlFrame.of snippet.'
        )
        root.addWidget(self._tree, 1)
        self._repopulate()

    def load(self, part=None, drawing=None) -> None:
        """Show the PMI of this run. Filter and sort survive the reload."""
        self._model.load(part=part, drawing=drawing)
        self._suspended = suspended_tolerance_notes(part)
        self._repopulate()

    def clear(self) -> None:
        """Empty the list — a failed run or an assembly with no MBD."""
        self._model.clear()
        self._suspended = {}
        self._repopulate()

    @property
    def model(self) -> PmiModel:
        return self._model

    def selected_face_id(self) -> Optional[str]:
        item = self._tree.currentItem()
        return None if item is None else self._face_id_of(item)

    def selected_snippet(self) -> Optional[str]:
        item = self._tree.currentItem()
        return None if item is None else self._snippet_of(item)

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
        item.setText(COLUMNS.index('face'), row.face_id)
        item.setText(COLUMNS.index('characteristic'), row.characteristic)
        item.setText(COLUMNS.index('zone'), row.zone)
        item.setText(COLUMNS.index('datums'), row.datums)
        item.setText(COLUMNS.index('on'), row.coverage)
        item.setData(0, Qt.ItemDataRole.UserRole, row.face_id)
        item.setData(1, Qt.ItemDataRole.UserRole, row.snippet)
        colour = _COVERAGE_COLOR.get(row.coverage, _TEXT)
        item.setForeground(COLUMNS.index('on'), QBrush(QColor(colour)))
        tip = row.snippet or row.frame_text
        note = self._suspended.get((row.face_id, row.characteristic))
        if note:
            tip = f'{tip}\n{note}' if tip else note
        item.setToolTip(0, tooltip_html(tip))
        return item

    def _update_header(self):
        arrow = ' ▾' if self._model.descending else ' ▴'
        self._header.setText(
            f'PMI · {self._model.summary()} · '
            f'sorted by {COLUMN_TITLES[self._model.sort_column].lower()}{arrow}'
        )

    @staticmethod
    def _face_id_of(item) -> Optional[str]:
        return item.data(0, Qt.ItemDataRole.UserRole)

    @staticmethod
    def _snippet_of(item) -> Optional[str]:
        return item.data(1, Qt.ItemDataRole.UserRole)

    def _on_current_changed(self, current, previous):
        if self._populating:
            return
        self.selection_changed.emit(
            self._face_id_of(current) or '' if current is not None else '')

    def _on_filter_changed(self, text: str):
        self._model.filter_text = text
        self._repopulate()

    def _on_header_clicked(self, section: int):
        if 0 <= section < len(COLUMNS):
            self._model.toggle_sort(COLUMNS[section])
            self._repopulate()

    def _on_item_double_clicked(self, item, col: int):
        self.copy_snippet(self._snippet_of(item))

    def copy_snippet(self, snippet: Optional[str]) -> None:
        if not snippet:
            return
        clipboard = QApplication.clipboard()
        if clipboard is not None:
            clipboard.setText(snippet)
        self.snippet_copied.emit(snippet)
        self.status_message.emit(f'Copied PMI snippet: {snippet}')

    def insert_snippet(self, snippet: Optional[str]) -> None:
        if not snippet:
            return
        self.insert_requested.emit(snippet)

    def _on_context_menu(self, pos):
        item = self._tree.itemAt(pos)
        if item is None:
            return
        snippet = self._snippet_of(item)
        menu = QMenu(self)
        menu.setStyleSheet(f"""
            QMenu {{ background: {_SURFACE}; color: {_TEXT};
                     border: 1px solid {_OVERLAY}; font-size: 11px; }}
            QMenu::item:selected {{ background: {_OVERLAY}; }}
        """)
        copy_act = menu.addAction('Copy snippet')
        insert_act = menu.addAction('Insert at cursor')
        chosen = menu.exec(self._tree.viewport().mapToGlobal(pos))
        if chosen is None:
            return
        if chosen == copy_act:
            self.copy_snippet(snippet)
        elif chosen == insert_act:
            self.insert_snippet(snippet)
