"""
kenforma.ui.interference_panel
==============================
InterferencePanel — dockable list of ``Assembly.clashes()`` pairs.

The left-hand assembly tree names instances. This panel names the
pairs that occupy overlapping volume. The pairs themselves come from
``kenforma.ui.interference.report_clashes``, which is the only place
this widget asks the kernel. It does not invent a second test.

Layout
------
┌──────────────────────────────────────────┐
│ Interference  ·  2 pairs                 │
├──────────────────────────────────────────┤
│ bracket_1 ∩ plate_1                      │
│ housing ∩ shaft          nested · 12 mm  │
└──────────────────────────────────────────┘

A part run, or an assembly with nothing to classify, is an empty
list and a short header. Missing pythonocc-core is a sentence in
the caption, not a silent "clear".

Interactions
------------
- Click a pair → ``pair_selected(a, b)``. The window highlights
  those two instances. The panel does not write transforms.

Signals
-------
pair_selected(str, str)  A clash pair was clicked.
"""

from __future__ import annotations

from typing import Optional

from kenforma.ui.interference import (
    STALE_CAPTION, VERIFYING_CAPTION, VERIFYING_TITLE, unchecked_sentence,
    ClashReport, clash_rows, panel_title,
)

try:
    from PyQt6.QtWidgets import (
        QWidget, QVBoxLayout, QLabel, QTreeWidget, QTreeWidgetItem,
        QHeaderView,
    )
    from PyQt6.QtCore import Qt, pyqtSignal
    from PyQt6.QtGui import QColor, QBrush, QFont, QFontDatabase, QPalette
    _QT = True
except ImportError:                                # pragma: no cover
    _QT = False


# ── Catppuccin Mocha palette (matches feature_tree.py) ────────────────────────
_BG      = '#11111b'
_SURFACE = '#1e1e2e'
_MANTLE  = '#181825'
_OVERLAY = '#313244'
_TEXT    = '#cdd6f4'
_SUBTEXT = '#6c7086'
_PEACH   = '#fab387'
_YELLOW  = '#f9e2af'


class InterferencePanel(QWidget if _QT else object):
    """Dockable list of interfering instance pairs."""

    if _QT:
        pair_selected = pyqtSignal(str, str)

    def __init__(self, parent=None):
        if not _QT:                                # pragma: no cover
            raise ImportError('PyQt6 required')
        super().__init__(parent)
        self._report: Optional[ClashReport] = None
        self._has_assembly = False
        self._checking = False
        self._stale = False
        self._partial = False
        self._revision: Optional[int] = None
        self._setup_ui()

    # ── UI setup ──────────────────────────────────────────────────────────────

    def _setup_ui(self):
        self.setAutoFillBackground(True)
        pal = self.palette()
        pal.setColor(QPalette.ColorRole.Window, QColor(_BG))
        self.setPalette(pal)
        self.setMinimumWidth(220)

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        self._header = QLabel('Interference')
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

        self._caption = QLabel('')
        self._caption.setWordWrap(True)
        self._caption.setStyleSheet(f"""
            QLabel {{
                background: {_SURFACE};
                color: {_YELLOW};
                font-family: 'JetBrains Mono', monospace;
                font-size: 10px;
                padding: 4px 8px;
                border-bottom: 1px solid {_OVERLAY};
            }}
        """)
        self._caption.hide()
        root.addWidget(self._caption)

        self._tree = QTreeWidget()
        self._tree.setHeaderLabels(['Pair', 'Note'])
        self._tree.setColumnCount(2)
        self._tree.setRootIsDecorated(False)
        self._tree.setIndentation(0)
        self._tree.setAnimated(False)
        self._tree.setExpandsOnDoubleClick(False)
        header = self._tree.header()
        header.setStretchLastSection(True)
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        _tf = QFont()
        _tf.setPointSize(11)
        for family in ('JetBrains Mono', 'Cascadia Code', 'Consolas',
                       'Courier New'):
            if family in QFontDatabase.families():
                _tf.setFamily(family)
                break
        self._tree.setFont(_tf)
        self._tree.setStyleSheet(f"""
            QTreeWidget {{
                background: {_SURFACE};
                color: {_TEXT};
                font-family: 'JetBrains Mono', monospace;
                font-size: 11px;
                border: none;
                outline: none;
            }}
            QTreeWidget::item {{
                padding: 2px 2px;
                border: none;
            }}
            QTreeWidget::item:selected {{
                background: {_OVERLAY};
            }}
            QTreeWidget::item:hover {{
                background: {_MANTLE};
            }}
            QHeaderView::section {{
                background: {_MANTLE};
                color: {_SUBTEXT};
                font-family: 'JetBrains Mono', monospace;
                font-size: 10px;
                border: none;
                border-bottom: 1px solid {_OVERLAY};
                padding: 3px 6px;
            }}
        """)
        self._tree.itemClicked.connect(self._on_item_clicked)
        root.addWidget(self._tree, 1)

    # ── Public API ────────────────────────────────────────────────────────────

    @property
    def report(self) -> Optional[ClashReport]:
        return self._report

    @property
    def is_checking(self) -> bool:
        """True while a pass for the current revision is still running."""
        return self._checking

    @property
    def is_stale(self) -> bool:
        """True until a full pass for the current revision has landed."""
        return self._stale

    @property
    def is_partial(self) -> bool:
        return self._partial

    @property
    def revision(self) -> Optional[int]:
        return self._revision

    def show_verifying(self, revision: Optional[int] = None) -> None:
        """A check is running. The rows on screen are not a finished pass.

        An empty report means the kernel ran and found no overlap.
        This state is the wait. The header stays ``Interference`` and
        the caption is the checking sentence. Rows already listed
        stay marked as not fresh.
        """
        self._checking = True
        self._stale = True
        self._partial = False
        if revision is not None:
            self._revision = int(revision)
        self._has_assembly = True
        self._header.setText(VERIFYING_TITLE)
        self._caption.setText(VERIFYING_CAPTION)
        self._caption.show()

    def show_pair_progress(self, done: int, total: int) -> None:
        """One progress line for this poll. Does not rebuild the rows.

        Before any hit, the header stays ``Interference`` and the
        caption is ``Checking interference… 40 of 435 pairs``.
        Once the list is partial the header stays, and this only
        moves the caption so the count keeps up between hits.
        """
        if total <= 0:
            return
        caption = (
            f'{VERIFYING_CAPTION} {int(done)} of {int(total)} pairs'
        )
        if self._partial:
            self._caption.setText(caption)
            self._caption.show()
            return
        self._checking = True
        self._stale = True
        self._header.setText(VERIFYING_TITLE)
        self._caption.setText(caption)
        self._caption.show()

    def mark_stale(self, revision: Optional[int] = None) -> None:
        """An edit landed. Keep the rows, and say they are stale.

        Read ``_checking`` before clearing it. An edit during a check
        replaces the header with ``Interference  ·  stale``. An edit
        after a finished check keeps today's header and appends
        ``  ·  stale``.
        """
        was_checking = self._checking
        self._stale = True
        self._checking = False
        self._partial = False
        if revision is not None:
            self._revision = int(revision)
        if was_checking:
            self._header.setText('Interference  ·  stale')
        else:
            text = self._header.text() or 'Interference'
            if 'stale' not in text:
                text = f'{text}  ·  stale'
            self._header.setText(text)
        self._caption.setText(STALE_CAPTION)
        self._caption.show()

    def show_partial(self, report: Optional[ClashReport],
                     revision: Optional[int] = None,
                     done: Optional[int] = None,
                     total: Optional[int] = None) -> None:
        """Streamed pairs for the revision that is still running."""
        self._report = report
        self._has_assembly = True
        self._checking = True
        self._stale = True
        self._partial = True
        if revision is None and report is not None:
            revision = getattr(report, 'revision', None)
        if revision is not None:
            self._revision = int(revision)
        self._rebuild()
        n = 0 if report is None else len(report.clashes)
        noun = 'pair' if n == 1 else 'pairs'
        self._header.setText(f'Interference  ·  {n} {noun} so far')
        if total:
            self._caption.setText(
                f'{VERIFYING_CAPTION} {int(done or 0)} of {int(total)} pairs'
            )
        else:
            self._caption.setText(VERIFYING_CAPTION)
        self._caption.show()

    def load_report(self, report: Optional[ClashReport], *,
                    has_assembly: bool = True) -> None:
        """Show one finished report. ``has_assembly=False`` is a part run."""
        self._checking = False
        self._stale = False
        self._partial = False
        self._report = report
        self._has_assembly = bool(has_assembly)
        if report is not None and getattr(report, 'revision', None) is not None:
            self._revision = int(report.revision)
        self._rebuild()

    def clear(self) -> None:
        """A part run, or no run: nothing to list."""
        self._checking = False
        self._stale = False
        self._partial = False
        self._revision = None
        self._report = None
        self._has_assembly = False
        self._tree.clear()
        self._header.setText('Interference')
        self._caption.hide()
        self._caption.clear()

    def selected_pair(self) -> Optional[tuple]:
        item = self._tree.currentItem()
        if item is None:
            return None
        pair = item.data(0, Qt.ItemDataRole.UserRole)
        return tuple(pair) if pair else None

    # ── Tree building ─────────────────────────────────────────────────────────

    def _rebuild(self) -> None:
        self._tree.clear()
        report = self._report
        self._header.setText(
            panel_title(report, has_assembly=self._has_assembly))

        if report is not None and report.unavailable:
            self._caption.setText(report.unavailable)
            self._caption.show()
        else:
            sentence = unchecked_sentence(report)
            if sentence:
                self._caption.setText(sentence)
                self._caption.show()
            else:
                self._caption.hide()
                self._caption.clear()

        if report is None or not self._has_assembly:
            return

        for a, b, note in clash_rows(report):
            item = QTreeWidgetItem(self._tree)
            item.setText(0, f'{a} ∩ {b}')
            item.setText(1, note or 'volume overlap')
            item.setToolTip(0, 'Volume overlap — not contact, not an AABB')
            item.setToolTip(1, note or 'Boundaries meet or cross')
            item.setData(0, Qt.ItemDataRole.UserRole, (a, b))
            item.setForeground(0, QBrush(QColor(_PEACH)))
            item.setForeground(1, QBrush(QColor(_SUBTEXT)))

        for failed in tuple(getattr(report, 'unchecked', ()) or ()):
            item = QTreeWidgetItem(self._tree)
            item.setText(0, f'{failed.a} ∩ {failed.b}')
            item.setText(1, 'could not be checked')
            reason = getattr(failed, 'reason', '') or 'could not be checked'
            item.setToolTip(0, reason)
            item.setToolTip(1, reason)
            item.setData(0, Qt.ItemDataRole.UserRole, (failed.a, failed.b))
            item.setForeground(0, QBrush(QColor(_SUBTEXT)))
            item.setForeground(1, QBrush(QColor(_SUBTEXT)))

    def _on_item_clicked(self, item: 'QTreeWidgetItem', _col: int) -> None:
        pair = item.data(0, Qt.ItemDataRole.UserRole)
        if pair:
            self.pair_selected.emit(pair[0], pair[1])
