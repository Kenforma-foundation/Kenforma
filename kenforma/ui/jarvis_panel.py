"""
kenforma.ui.jarvis_panel
========================
JARVIS — dockable offline hook for named CAD tools and look-loop fixtures.

Why it exists
-------------
The tool loop and the look-loop eval live under ``kenforma/ai/``. Until
this panel the only way to run them was a test or a REPL. ROADMAP
pillar 7 (Stay Kenforma) still wants a chrome entry. This is that
entry, and only that: pick a shipped fixture or a registry tool, run
it against a sandbox ``Part``, read the JSON.

The editor AI panel and ``ToolLoop`` were removed before the public
release (2026-09-26). This dock does not write files. There is no
planner and no live LLM. ``docs/jarvis-tool-loop-2026-09-13.md`` §8.

Layout
------
┌──────────────────────────────────────────────┐
│ JARVIS · offline named tools                 │
│ Offline named tools. No live LLM. No exec.   │
├──────────────────────────────────────────────┤
│ Look-loop fixture                            │
│ [block_then_hole_repair          ▼] [Run]    │
├──────────────────────────────────────────────┤
│ Named tool                                   │
│ [list_features                   ▼]          │
│ [{ }                              ] [Run]    │
├──────────────────────────────────────────────┤
│ { pretty JSON result }                       │
└──────────────────────────────────────────────┘

The list logic (tools, fixtures, invoke, score) lives in
``kenforma.ui.jarvis_model`` so it is testable without Qt.

Signals
-------
status_message(str)  Informational text for the status bar.
ran_fixture(str)     A fixture id just finished (passed or not).
ran_tool(str)        A tool name just finished (ok or not).
"""

from __future__ import annotations

from kenforma.ui.jarvis_model import (
    DEFAULT_TOOL,
    OFFLINE_BANNER,
    format_result,
    invoke_named_tool,
    listed_look_loop_fixtures,
    listed_named_tools,
    run_look_loop_fixture,
)

try:
    from PyQt6.QtWidgets import (
        QWidget, QVBoxLayout, QHBoxLayout, QLabel, QComboBox,
        QPushButton, QLineEdit, QPlainTextEdit, QSizePolicy,
    )
    from PyQt6.QtCore import Qt, pyqtSignal
    from PyQt6.QtGui import QColor, QFont, QFontDatabase
    _QT = True
except ImportError:                                # pragma: no cover
    _QT = False


# ── Catppuccin Mocha palette (matches feature_dag_panel.py) ───────────────────
_BG      = '#11111b'
_SURFACE = '#1e1e2e'
_MANTLE  = '#181825'
_OVERLAY = '#313244'
_TEXT    = '#cdd6f4'
_SUBTEXT = '#6c7086'
_GREEN   = '#a6e3a1'
_YELLOW  = '#f9e2af'
_MAUVE   = '#cba6f7'

#: CSS stack used on every label / combo / button so a machine without
#: JetBrains Mono still gets a real monospace, not a proportional
#: substitute that eats spaces.
_MONO = (
    "'JetBrains Mono', 'Cascadia Code', 'Consolas', "
    "'Courier New', monospace"
)


class JarvisPanel(QWidget if _QT else object):
    """Dockable offline JARVIS hook. Sandbox only; no planner."""

    if _QT:
        status_message = pyqtSignal(str)
        ran_fixture = pyqtSignal(str)
        ran_tool = pyqtSignal(str)

    def __init__(self, parent=None):
        if not _QT:                                # pragma: no cover
            raise ImportError('PyQt6 required')
        super().__init__(parent)
        self._last_result = None
        self._setup_ui()
        self._fill_lists()

    # ── UI setup ──────────────────────────────────────────────────────────────

    def _setup_ui(self):
        self.setAutoFillBackground(True)
        from PyQt6.QtGui import QPalette
        pal = self.palette()
        pal.setColor(QPalette.ColorRole.Window, QColor(_BG))
        self.setPalette(pal)
        self.setMinimumWidth(260)

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        self._header = QLabel('JARVIS · offline named tools')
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

        self._banner = QLabel(OFFLINE_BANNER)
        self._banner.setWordWrap(True)
        self._banner.setObjectName('jarvisBanner')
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

        fixture_label = QLabel('Look-loop fixture')
        fixture_label.setStyleSheet(self._caption_style())
        body.addWidget(fixture_label)

        fixture_row = QHBoxLayout()
        fixture_row.setSpacing(6)
        self._fixture_combo = QComboBox()
        self._fixture_combo.setObjectName('jarvisFixtureCombo')
        self._fixture_combo.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self._style_combo(self._fixture_combo)
        self._run_fixture_btn = QPushButton('Run fixture')
        self._run_fixture_btn.setObjectName('jarvisRunFixture')
        self._run_fixture_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._style_button(self._run_fixture_btn)
        self._run_fixture_btn.clicked.connect(self.run_selected_fixture)
        fixture_row.addWidget(self._fixture_combo, 1)
        fixture_row.addWidget(self._run_fixture_btn)
        body.addLayout(fixture_row)

        tool_label = QLabel('Named tool')
        tool_label.setStyleSheet(self._caption_style())
        body.addWidget(tool_label)

        self._tool_combo = QComboBox()
        self._tool_combo.setObjectName('jarvisToolCombo')
        self._style_combo(self._tool_combo)
        body.addWidget(self._tool_combo)

        tool_row = QHBoxLayout()
        tool_row.setSpacing(6)
        self._args_edit = QLineEdit()
        self._args_edit.setObjectName('jarvisArgs')
        self._args_edit.setPlaceholderText('{ }')
        self._args_edit.setText('{}')
        self._args_edit.setClearButtonEnabled(True)
        self._style_line(self._args_edit)
        self._run_tool_btn = QPushButton('Run tool')
        self._run_tool_btn.setObjectName('jarvisRunTool')
        self._run_tool_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._style_button(self._run_tool_btn)
        self._run_tool_btn.clicked.connect(self.run_selected_tool)
        tool_row.addWidget(self._args_edit, 1)
        tool_row.addWidget(self._run_tool_btn)
        body.addLayout(tool_row)

        self._result = QPlainTextEdit()
        self._result.setObjectName('jarvisResult')
        self._result.setReadOnly(True)
        self._result.setPlaceholderText('Run a fixture or a named tool.')
        _tf = QFont()
        _tf.setPointSize(10)
        for family in ('JetBrains Mono', 'Cascadia Code', 'Consolas',
                       'Courier New'):
            if family in QFontDatabase.families():
                _tf.setFamily(family)
                break
        self._result.setFont(_tf)
        self._result.setStyleSheet(f"""
            QPlainTextEdit {{
                background: {_SURFACE};
                color: {_TEXT};
                border: 1px solid {_OVERLAY};
                padding: 6px;
            }}
        """)
        body.addWidget(self._result, 1)

    def _caption_style(self) -> str:
        return f"""
            QLabel {{
                color: {_SUBTEXT};
                font-family: {_MONO};
                font-size: 10px;
            }}
        """

    def _style_combo(self, box: QComboBox) -> None:
        box.setStyleSheet(f"""
            QComboBox {{
                background: {_MANTLE};
                color: {_TEXT};
                border: 1px solid {_OVERLAY};
                padding: 3px 6px;
                font-family: {_MONO};
                font-size: 11px;
            }}
            QComboBox QAbstractItemView {{
                background: {_SURFACE};
                color: {_TEXT};
                selection-background-color: {_OVERLAY};
            }}
        """)

    def _style_button(self, btn: QPushButton) -> None:
        btn.setStyleSheet(f"""
            QPushButton {{
                background: {_MANTLE};
                color: {_MAUVE};
                border: 1px solid {_OVERLAY};
                padding: 4px 10px;
                font-family: {_MONO};
                font-size: 11px;
            }}
            QPushButton:hover {{
                color: {_GREEN};
            }}
        """)

    def _style_line(self, edit: QLineEdit) -> None:
        edit.setStyleSheet(f"""
            QLineEdit {{
                background: {_MANTLE};
                color: {_TEXT};
                border: 1px solid {_OVERLAY};
                padding: 3px 6px;
                font-family: {_MONO};
                font-size: 11px;
            }}
        """)

    def _fill_lists(self) -> None:
        self._fixture_combo.clear()
        for info in listed_look_loop_fixtures():
            label = info.id
            self._fixture_combo.addItem(label, info.id)
            tip = info.task.strip() or info.id
            self._fixture_combo.setItemData(
                self._fixture_combo.count() - 1, tip, Qt.ItemDataRole.ToolTipRole)
        self._tool_combo.clear()
        default_index = 0
        for i, info in enumerate(listed_named_tools()):
            self._tool_combo.addItem(info.name, info.name)
            self._tool_combo.setItemData(
                i, info.description, Qt.ItemDataRole.ToolTipRole)
            if info.name == DEFAULT_TOOL:
                default_index = i
        if self._tool_combo.count():
            self._tool_combo.setCurrentIndex(default_index)

    # ── Public API the tests (and the window) drive ───────────────────────────

    def selected_fixture_id(self) -> str:
        return self._fixture_combo.currentData() or self._fixture_combo.currentText()

    def selected_tool_name(self) -> str:
        return self._tool_combo.currentData() or self._tool_combo.currentText()

    def arguments_text(self) -> str:
        return self._args_edit.text()

    def set_fixture(self, fixture_id: str) -> bool:
        index = self._fixture_combo.findData(fixture_id)
        if index < 0:
            index = self._fixture_combo.findText(fixture_id)
        if index < 0:
            return False
        self._fixture_combo.setCurrentIndex(index)
        return True

    def set_tool(self, name: str) -> bool:
        index = self._tool_combo.findData(name)
        if index < 0:
            index = self._tool_combo.findText(name)
        if index < 0:
            return False
        self._tool_combo.setCurrentIndex(index)
        return True

    def set_arguments_text(self, text: str) -> None:
        self._args_edit.setText(text)

    def result_text(self) -> str:
        return self._result.toPlainText()

    def last_result(self):
        return self._last_result

    def run_selected_fixture(self) -> None:
        ident = self.selected_fixture_id()
        result = run_look_loop_fixture(ident)
        self._show_result(result)
        mark = 'passed' if result.passed else 'failed'
        self.status_message.emit(f'JARVIS fixture {result.fixture_id} {mark}')
        self.ran_fixture.emit(result.fixture_id)

    def run_selected_tool(self) -> None:
        name = self.selected_tool_name()
        result = invoke_named_tool(name, self.arguments_text())
        self._show_result(result)
        mark = 'ok' if result.ok else 'failed'
        self.status_message.emit(f'JARVIS {result.tool} {mark}')
        self.ran_tool.emit(result.tool)

    def _show_result(self, result) -> None:
        self._last_result = result
        self._result.setPlainText(format_result(result))
