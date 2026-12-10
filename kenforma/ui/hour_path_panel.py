"""
kenforma.ui.hour_path_panel
===========================
Hour-path dock — the guided 0.1-gate tour in product chrome.

The list logic lives in :mod:`kenforma.ui.hour_path` so it is
testable without Qt. This widget paints the steps, gates the
action row to the current beat, and asks the window to open the
sample, sit a sketch on ``Pad.top``, edit+run Extrude / Union,
or open the teaching sheet.

Layout
------
┌──────────────────────────────────────────────┐
│ Hour path · Decision 4′ 0.1                  │
│ Sample → sketch → extrude → boolean → drawing│
├──────────────────────────────────────────────┤
│ ✓ 1. Sample                                  │
│ 2. Show sketch on a named face    (current)  │
│ 3. Extrude                                   │
│ 4. Honest boolean                            │
│ 5. Drawing on the same name                  │
├──────────────────────────────────────────────┤
│ Sketch on Pad.top — pick the named face…     │
│ [          Sketch Pad.top           ]        │
│ [Back]                                       │
└──────────────────────────────────────────────┘
"""

from __future__ import annotations

from kenforma.ui.hour_path import (
    ACTION_BUTTON_MIN_PX,
    FINISH_ACTION,
    HOUR_PATH_BANNER,
    HOUR_PATH_PARKED,
    HOUR_PATH_TITLE,
    OPEN_SAMPLE_ACTION,
    OUT_OF_ORDER,
    READ_MORE_LABEL,
    SKETCH_FACE,
    HourPathTour,
    TOUR_STEPS,
    action_for_step,
    format_step_label,
)

try:
    from PyQt6.QtWidgets import (
        QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
        QListWidget, QListWidgetItem, QSizePolicy, QTextEdit,
    )
    from PyQt6.QtCore import QEvent, Qt, pyqtSignal
    from PyQt6.QtGui import QColor, QPalette, QBrush
    _QT = True
except ImportError:                                # pragma: no cover
    _QT = False


# Catppuccin Mocha — same chrome as JARVIS / Named faces.
_BG      = '#11111b'
_SURFACE = '#1e1e2e'
_MANTLE  = '#181825'
_OVERLAY = '#313244'
_TEXT    = '#cdd6f4'
_SUBTEXT = '#6c7086'
_GREEN   = '#a6e3a1'
_YELLOW  = '#f9e2af'
_BLUE    = '#89b4fa'

_MONO = (
    "'JetBrains Mono', 'Cascadia Code', 'Consolas', "
    "'Courier New', monospace"
)


class HourPathPanel(QWidget if _QT else object):
    """Dockable hour-path tour. Opens files; does not mutate the kernel."""

    if _QT:
        status_message = pyqtSignal(str)
        open_sample_requested = pyqtSignal()
        open_drawing_requested = pyqtSignal()
        sketch_named_face_requested = pyqtSignal(str)
        extrude_requested = pyqtSignal()
        boolean_requested = pyqtSignal()
        finish_requested = pyqtSignal()
        writeup_requested = pyqtSignal()
        step_changed = pyqtSignal(int)

    def __init__(self, parent=None):
        if not _QT:                                # pragma: no cover
            raise ImportError('PyQt6 required')
        super().__init__(parent)
        self._tour = HourPathTour()
        self._setup_ui()
        self._refresh()

    @property
    def tour(self) -> HourPathTour:
        return self._tour

    def go(self, index: int) -> None:
        if not self._tour.can_select(index):
            self._refuse_out_of_order()
            self._refresh_list()
            return
        self._tour.go(index)
        self._refresh()
        self.step_changed.emit(self._tour.index)

    def next_step(self) -> None:
        before = self._tour.index
        if before not in self._tour.completed:
            self._refuse_out_of_order()
            return
        self._tour.next()
        self._refresh()
        if self._tour.index != before:
            self.step_changed.emit(self._tour.index)

    def back_step(self) -> None:
        self._tour.back()
        self._refresh()
        self.step_changed.emit(self._tour.index)

    def reset(self) -> None:
        self._tour.reset()
        self._refresh()
        self.step_changed.emit(self._tour.index)

    def park(self) -> None:
        self._tour.park()
        self._refresh()

    def unpark(self) -> None:
        self._tour.unpark()
        self._refresh()

    def show_read_more(self, visible: bool = True) -> None:
        """Expand the in-dock writeup. No second modal."""
        from kenforma.ui.first_hour import FIRST_HOUR_HTML

        self._read_more.setHtml(FIRST_HOUR_HTML)
        self._read_more.setVisible(bool(visible))

    def toggle_read_more(self) -> None:
        self.show_read_more(not self._read_more.isVisible())

    def complete_current(self, key: str | None = None) -> None:
        """Verified completion: green check, then auto-advance or Finish."""
        before = self._tour.index
        self._tour.mark_complete(key)
        self._refresh()
        if self._tour.index != before:
            self.step_changed.emit(self._tour.index)

    def _refuse_out_of_order(self) -> None:
        self._status.setText(OUT_OF_ORDER)
        self.status_message.emit(OUT_OF_ORDER)

    # ── UI ────────────────────────────────────────────────────────────────────

    def _setup_ui(self):
        self.setAutoFillBackground(True)
        pal = self.palette()
        pal.setColor(QPalette.ColorRole.Window, QColor(_BG))
        self.setPalette(pal)
        self.setMinimumWidth(260)

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        self._header = QLabel(f'{HOUR_PATH_TITLE} · Decision 4′ 0.1')
        self._header.setObjectName('hourPathHeader')
        self._header.setStyleSheet(f"""
            QLabel {{
                background: {_MANTLE};
                color: {_SUBTEXT};
                font-family: {_MONO};
                font-size: 10px;
                padding: 4px 8px;
                border-bottom: 1px solid {_OVERLAY};
            }}
        """)
        root.addWidget(self._header)

        self._banner = QLabel(HOUR_PATH_BANNER)
        self._banner.setObjectName('hourPathBanner')
        self._banner.setWordWrap(True)
        self._banner.setStyleSheet(f"""
            QLabel {{
                background: {_SURFACE};
                color: {_YELLOW};
                font-family: {_MONO};
                font-size: 10px;
                padding: 4px 8px;
                border-bottom: 1px solid {_OVERLAY};
            }}
        """)
        root.addWidget(self._banner)

        body = QVBoxLayout()
        body.setContentsMargins(8, 8, 8, 8)
        body.setSpacing(6)
        root.addLayout(body)

        self._list = QListWidget()
        self._list.setObjectName('hourPathSteps')
        self._list.setSelectionMode(QListWidget.SelectionMode.SingleSelection)
        self._style_list(self._list)
        for step in TOUR_STEPS:
            item = QListWidgetItem(step.title)
            item.setData(Qt.ItemDataRole.UserRole, step.key)
            self._list.addItem(item)
        self._list.currentRowChanged.connect(self._on_row)
        self._list.installEventFilter(self)
        body.addWidget(self._list, 1)

        self._instruction = QLabel()
        self._instruction.setObjectName('hourPathInstruction')
        self._instruction.setWordWrap(True)
        self._instruction.setStyleSheet(f"""
            QLabel {{
                color: {_TEXT};
                font-family: {_MONO};
                font-size: 11px;
                padding: 4px 0;
            }}
        """)
        body.addWidget(self._instruction)

        self._status = QLabel('')
        self._status.setObjectName('hourPathStatus')
        self._status.setWordWrap(True)
        self._status.setStyleSheet(f"""
            QLabel {{
                color: {_YELLOW};
                font-family: {_MONO};
                font-size: 10px;
                padding: 0 0 2px 0;
            }}
        """)
        body.addWidget(self._status)

        self._primary_btn = QPushButton()
        self._primary_btn.setObjectName('hourPathPrimary')
        self._primary_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._primary_btn.setMinimumHeight(ACTION_BUTTON_MIN_PX)
        self._primary_btn.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self._style_button(self._primary_btn, primary=True)
        self._primary_btn.clicked.connect(self._on_primary)
        body.addWidget(self._primary_btn)

        nav = QHBoxLayout()
        nav.setSpacing(6)
        self._back_btn = QPushButton('Back')
        self._back_btn.setObjectName('hourPathBack')
        self._back_btn.clicked.connect(self.back_step)
        self._writeup_btn = QPushButton(READ_MORE_LABEL)
        self._writeup_btn.setObjectName('hourPathWriteup')
        self._writeup_btn.setToolTip('Hour path writeup')
        self._writeup_btn.clicked.connect(self.toggle_read_more)
        for btn in (self._back_btn, self._writeup_btn):
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setMinimumHeight(ACTION_BUTTON_MIN_PX)
            self._style_button(btn)
            nav.addWidget(btn)
        body.addLayout(nav)

        self._read_more = QTextEdit()
        self._read_more.setObjectName('hourPathReadMore')
        self._read_more.setReadOnly(True)
        self._read_more.setVisible(False)
        self._read_more.setMaximumHeight(220)
        self._read_more.setStyleSheet(f"""
            QTextEdit {{
                background: {_SURFACE};
                color: {_TEXT};
                border: 1px solid {_OVERLAY};
                font-family: {_MONO};
                font-size: 11px;
                padding: 6px;
            }}
        """)
        body.addWidget(self._read_more)

        # Kept as named handles so older tests / objectName probes
        # that looked for the three always-on verbs still resolve.
        # The step-gate shows one primary; these stay hidden.
        self._open_sample_btn = self._primary_btn
        self._sketch_btn = self._primary_btn
        self._drawing_btn = self._primary_btn
        self._next_btn = self._primary_btn

    def _on_row(self, row: int) -> None:
        if row < 0:
            return
        if row != self._tour.index:
            self.go(row)

    def eventFilter(self, obj, event):
        """Enter on the step list is the primary button, and stops here.

        A held Enter runs it once. The primary moves on to the next beat
        as soon as one completes, so each auto-repeat would otherwise run
        the next beat (open the sample, then sketch on Pad.top, ...).
        """
        if (obj is getattr(self, '_list', None)
                and event.type() == QEvent.Type.KeyPress
                and event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter)):
            if not event.isAutoRepeat():
                self._primary_btn.click()
            event.accept()
            return True
        return super().eventFilter(obj, event)

    def _on_primary(self) -> None:
        if self._tour.parked:
            self.open_sample_requested.emit()
            return
        if self._tour.finished or (
            self._tour.at_end and self._tour.is_completed(self._tour.index)
        ):
            self.finish_requested.emit()
            return
        action = self._tour.step.action
        if action == 'open_sample':
            self.open_sample_requested.emit()
        elif action == 'sketch_named_face':
            self.sketch_named_face_requested.emit(SKETCH_FACE)
        elif action == 'extrude':
            self.extrude_requested.emit()
        elif action == 'boolean':
            self.boolean_requested.emit()
        elif action == 'open_drawing':
            self.open_drawing_requested.emit()

    def _refresh(self) -> None:
        step = self._tour.step
        self._instruction.setText(step.instruction)
        self._status.setText('')
        self._refresh_list()
        self._refresh_primary()
        self._back_btn.setEnabled(not self._tour.at_start)
        if self._tour.parked:
            self._status.setText(HOUR_PATH_PARKED)
            self.status_message.emit(HOUR_PATH_PARKED)
            return
        self.status_message.emit(step.instruction)

    def _refresh_list(self) -> None:
        self._list.blockSignals(True)
        for i, step in enumerate(TOUR_STEPS):
            item = self._list.item(i)
            done = self._tour.is_completed(i)
            current = i == self._tour.index
            item.setText(format_step_label(step, current=current, done=done))
            if done:
                item.setForeground(QBrush(QColor(_SUBTEXT)))
            elif current:
                item.setForeground(QBrush(QColor(_YELLOW)))
            else:
                item.setForeground(QBrush(QColor(_TEXT)))
        self._list.setCurrentRow(self._tour.index)
        self._list.blockSignals(False)

    def _refresh_primary(self) -> None:
        if self._tour.parked:
            label = OPEN_SAMPLE_ACTION
        elif self._tour.finished or (
            self._tour.at_end and self._tour.is_completed(self._tour.index)
        ):
            label = FINISH_ACTION
        else:
            label = action_for_step(self._tour.step)
        self._primary_btn.setText(label)
        self._primary_btn.setVisible(True)
        self._primary_btn.setEnabled(True)

    def _style_list(self, widget: QListWidget) -> None:
        widget.setStyleSheet(f"""
            QListWidget {{
                background: {_SURFACE};
                color: {_TEXT};
                border: 1px solid {_OVERLAY};
                font-family: {_MONO};
                font-size: 11px;
            }}
            QListWidget::item {{
                padding: 4px 6px;
            }}
            QListWidget::item:selected {{
                background: {_OVERLAY};
                color: {_YELLOW};
            }}
        """)

    def _style_button(self, btn: QPushButton, *, primary: bool = False) -> None:
        color = _GREEN if primary else _BLUE
        btn.setStyleSheet(f"""
            QPushButton {{
                background: {_MANTLE};
                color: {color};
                border: 1px solid {_OVERLAY};
                padding: 6px 8px;
                font-family: {_MONO};
                font-size: 11px;
            }}
            QPushButton:hover {{
                color: {_GREEN};
            }}
            QPushButton:disabled {{
                color: {_SUBTEXT};
            }}
        """)
        btn.setSizePolicy(
            QSizePolicy.Policy.Expanding if primary
            else QSizePolicy.Policy.Minimum,
            QSizePolicy.Policy.Fixed,
        )
        btn.setMinimumHeight(ACTION_BUTTON_MIN_PX)
