"""
kenforma.ui.clearance_panel
===========================
Clearance mode of the Interference dock. Click a pair →
``pair_selected(a, b)``. Read-only: no undo, no transform writes.
"""

from __future__ import annotations

from typing import Optional

from kenforma.ui.clearance import (
    MODE_CLEARANCE,
    MODE_INTERFERENCE,
    STALE_CAPTION,
    STALE_SUFFIX,
    TITLE,
    TITLE_STALE,
    TOOLTIP_NO_VOLUME,
    VERIFYING_CAPTION,
    VERIFYING_TITLE,
    ClearanceReport,
    panel_title,
    pair_rows,
)

try:
    from PyQt6.QtWidgets import (
        QWidget, QVBoxLayout, QLabel, QTreeWidget, QTreeWidgetItem,
        QHeaderView, QComboBox, QStackedWidget, QSizePolicy,
    )
    from PyQt6.QtCore import QEvent, QSize, Qt, pyqtSignal
    from PyQt6.QtGui import QColor, QBrush, QPalette
    _QT = True
except ImportError:                                # pragma: no cover
    _QT = False


# ── Catppuccin Mocha palette (matches interference_panel.py) ──────────────────
_BG      = '#11111b'
_SURFACE = '#1e1e2e'
_MANTLE  = '#181825'
_OVERLAY = '#313244'
_TEXT    = '#cdd6f4'
_SUBTEXT = '#6c7086'
_PEACH   = '#fab387'
_TEAL    = '#94e2d5'
_YELLOW  = '#f9e2af'

# The title's leading segment, dropped whole before any elide (#4583 UXC).
_LEAD = TITLE + '  \u00b7  '

if _QT:
    class _HeaderLabel(QLabel):
        """Dock title: never drives the panel width; elides; tooltip is full.

        A stale + selection caption is wider than the 256 px dock under
        Noto. QLabel's default hint is the text, so mark_stale grew the
        dock or clipped ``· stale``. Ignored + a zero hint keep the dock
        still. When the title does not fit, the whole leading
        ``Clearance  ·  `` segment is dropped first (the dock title already
        says Clearance), so the line never starts with a word fragment; the
        rest is then elided from the left, so the pair count,
        ``(selection)`` and ``· stale`` stay readable (#4581 UI MED,
        #4583 UXC NIT).
        """

        def __init__(self, text='', parent=None):
            super().__init__(parent)
            self._full = ''
            self.setTextFormat(Qt.TextFormat.PlainText)
            self.setMinimumWidth(0)
            self.setSizePolicy(QSizePolicy.Policy.Ignored,
                               QSizePolicy.Policy.Preferred)
            self.setText(text)

        def setText(self, text):  # noqa: N802
            self._full = text or ''
            self.setToolTip(self._full)
            self._elide()

        def full_text(self) -> str:
            return self._full

        def sizeHint(self):  # noqa: N802
            return QSize(0, super().sizeHint().height())

        def minimumSizeHint(self):  # noqa: N802
            return QSize(0, super().minimumSizeHint().height())

        def resizeEvent(self, event):  # noqa: N802
            super().resizeEvent(event)
            self._elide()

        def changeEvent(self, event):  # noqa: N802
            super().changeEvent(event)
            if event.type() in (QEvent.Type.FontChange, QEvent.Type.StyleChange):
                self._elide()

        def _elide(self):
            width = self.contentsRect().width()
            full = self._full
            if width <= 0:
                shown = full
            else:
                fm = self.fontMetrics()
                shown = fm.elidedText(full, Qt.TextElideMode.ElideLeft, width)
                if shown != full and full.startswith(_LEAD):
                    shown = fm.elidedText(
                        full[len(_LEAD):], Qt.TextElideMode.ElideLeft, width)
            if self.text() != shown:
                super().setText(shown)

else:                                                  # pragma: no cover
    class _HeaderLabel:                                # type: ignore[no-redef]
        pass


class ClearancePanel(QWidget if _QT else object):
    """Dockable list of clearance / contact / interference pairs."""

    if _QT:
        pair_selected = pyqtSignal(str, str)

    def __init__(self, parent=None):
        if not _QT:                                # pragma: no cover
            raise ImportError('PyQt6 required')
        super().__init__(parent)
        self._report: Optional[ClearanceReport] = None
        self._has_assembly = False
        self._checking = False
        self._stale = False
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

        self._header = _HeaderLabel(TITLE)
        self._header.setStyleSheet(
            f'QLabel {{ background: {_MANTLE}; color: {_SUBTEXT};'
            f" font-family: 'JetBrains Mono', monospace; font-size: 10px;"
            f' padding: 4px 8px; border-bottom: 1px solid {_OVERLAY}; }}')
        root.addWidget(self._header)

        self._caption = QLabel('')
        self._caption.setWordWrap(True)
        self._caption.setStyleSheet(
            f'QLabel {{ background: {_SURFACE}; color: {_YELLOW};'
            f" font-family: 'JetBrains Mono', monospace; font-size: 10px;"
            f' padding: 4px 8px; border-bottom: 1px solid {_OVERLAY}; }}')
        self._caption.hide()
        root.addWidget(self._caption)

        self._tree = QTreeWidget()
        self._tree.setHeaderLabels(['Pair', 'Clearance', 'Volume'])
        self._tree.setColumnCount(3)
        self._tree.setRootIsDecorated(True)
        self._tree.setIndentation(12)
        self._tree.setAnimated(False)
        self._tree.setExpandsOnDoubleClick(False)
        header = self._tree.header()
        header.setStretchLastSection(True)
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        self._tree.setStyleSheet(
            f'QTreeWidget {{ background: {_SURFACE}; color: {_TEXT};'
            f" font-family: 'JetBrains Mono', monospace; font-size: 11px;"
            f' border: none; outline: none; }}'
            f'QTreeWidget::item:selected {{ background: {_OVERLAY}; }}'
            f'QHeaderView::section {{ background: {_MANTLE}; color: {_SUBTEXT};'
            f" font-family: 'JetBrains Mono', monospace; font-size: 10px;"
            f' border: none; padding: 3px 6px; }}')
        self._tree.itemClicked.connect(self._on_item_clicked)
        root.addWidget(self._tree, 1)

    # ── Public API ────────────────────────────────────────────────────────────

    @property
    def report(self) -> Optional[ClearanceReport]:
        return self._report

    @property
    def is_checking(self) -> bool:
        return self._checking

    @property
    def is_stale(self) -> bool:
        return self._stale

    @property
    def revision(self) -> Optional[int]:
        return self._revision

    def show_verifying(self, revision: Optional[int] = None) -> None:
        """A check is running. The rows on screen are not a finished pass."""
        self._checking = True
        self._stale = True
        if revision is not None:
            self._revision = int(revision)
        self._has_assembly = True
        self._header.setText(VERIFYING_TITLE)
        self._caption.setText(VERIFYING_CAPTION)
        self._caption.show()

    def mark_stale(self, revision: Optional[int] = None) -> None:
        """An edit landed. Keep the rows, and say they are stale."""
        was_checking = self._checking
        self._stale = True
        self._checking = False
        if revision is not None:
            self._revision = int(revision)
        if was_checking:
            self._header.setText(TITLE_STALE)
        else:
            text = self._header.full_text() or TITLE
            if STALE_SUFFIX.strip() not in text:
                text = f'{text}{STALE_SUFFIX}'
            self._header.setText(text)
        self._caption.setText(STALE_CAPTION)
        self._caption.show()

    def load_report(self, report: Optional[ClearanceReport], *,
                    has_assembly: bool = True) -> None:
        """Show one finished report. ``has_assembly=False`` is a part run."""
        self._checking = False
        self._stale = False
        self._report = report
        self._has_assembly = bool(has_assembly)
        if report is not None and getattr(report, 'revision', None) is not None:
            self._revision = int(report.revision)
        self._rebuild()

    def clear(self) -> None:
        """A part run, or no run: nothing to list."""
        self._checking = False
        self._stale = False
        self._revision = None
        self._report = None
        self._has_assembly = False
        self._tree.clear()
        self._header.setText(TITLE)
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
            self._caption.hide()
            self._caption.clear()

        if report is None or not self._has_assembly:
            return

        for row in pair_rows(report):
            item = QTreeWidgetItem(self._tree)
            item.setText(0, f'{row.a} · {row.b}')
            item.setText(1, row.distance_text)
            item.setText(2, row.volume_text)
            item.setToolTip(0, f'{row.kind}: {row.a} · {row.b}')
            item.setToolTip(1, row.distance_text)
            item.setToolTip(2, row.volume_text or TOOLTIP_NO_VOLUME)
            item.setData(0, Qt.ItemDataRole.UserRole, (row.a, row.b))
            item.setForeground(0, QBrush(QColor(_PEACH)))
            item.setForeground(1, QBrush(QColor(_TEAL)))
            item.setForeground(2, QBrush(QColor(_SUBTEXT)))
            for face in row.contact_faces:
                child = QTreeWidgetItem(item)
                body = getattr(face, 'body', '') or '?'
                ident = getattr(face, 'face', '') or '?'
                child.setText(0, ident)
                child.setText(1, 'contact')
                child.setToolTip(0, f'{body} · {ident}')
                child.setData(0, Qt.ItemDataRole.UserRole, (row.a, row.b))
                child.setForeground(0, QBrush(QColor(_SUBTEXT)))
                child.setForeground(1, QBrush(QColor(_SUBTEXT)))
            if row.contact_faces:
                item.setExpanded(True)

    def _on_item_clicked(self, item: 'QTreeWidgetItem', _col: int) -> None:
        self._tree.setCurrentItem(item)
        pair = item.data(0, Qt.ItemDataRole.UserRole)
        if pair:
            self.pair_selected.emit(pair[0], pair[1])


def build_analysis_host(interference_panel, clearance_panel, parent=None):
    """Stack Interference and Clearance behind one mode combo."""
    if not _QT:                                    # pragma: no cover
        raise ImportError('PyQt6 required')
    host = QWidget(parent)
    host.setObjectName('analysisHost')
    pal = host.palette()
    pal.setColor(QPalette.ColorRole.Window, QColor(_BG))
    host.setAutoFillBackground(True)
    host.setPalette(pal)

    root = QVBoxLayout(host)
    root.setContentsMargins(0, 0, 0, 0)
    root.setSpacing(0)

    mode = QComboBox(host)
    mode.setObjectName('analysisMode')
    mode.addItem('Interference', MODE_INTERFERENCE)
    mode.addItem('Clearance', MODE_CLEARANCE)
    mode.setStyleSheet(
        f'QComboBox {{ background: {_MANTLE}; color: {_TEXT};'
        f" font-family: 'JetBrains Mono', monospace; font-size: 10px;"
        f' padding: 3px 8px; border: none; }}')
    root.addWidget(mode)

    stack = QStackedWidget(host)
    stack.setObjectName('analysisStack')
    stack.addWidget(interference_panel)
    stack.addWidget(clearance_panel)
    root.addWidget(stack, 1)

    def _on_mode(index: int) -> None:
        stack.setCurrentIndex(int(index))

    mode.currentIndexChanged.connect(_on_mode)
    return host, mode, stack
