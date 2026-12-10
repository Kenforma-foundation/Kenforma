"""
kenforma.ui.error_panel
=======================
ErrorPanel — collapsible error/warning display below the editor.

States:
    hidden      everything OK, panel is 0px tall (``_state`` is ``ok``)
    stale       last Run is not this buffer; dim header, not ``ok``
    warning     yellow stripe, shows warnings only, auto-collapses
    error       red stripe, shows full traceback + line number

The panel parses the traceback to extract the line number
and emits line_selected(int) so the editor can jump to it.

Layout when open:
    ┌─────────────────────────────────────────────────────┐
    │ ▼  Error on line 4  ·  NameError  [×]              │  ← header bar
    ├─────────────────────────────────────────────────────┤
    │  File "bracket.kenforma", line 4                    │
    │    x = undefined_variable + 1.0                     │
    │        ^^^^^^^^^^^^^^^^^^                           │
    │  NameError: name 'undefined_variable' is not defined│
    └─────────────────────────────────────────────────────┘

Clicking the header collapses/expands the body.
Clicking a traceback line with a line number emits line_selected.
"""

from __future__ import annotations

import re
from typing import Optional

from kenforma.ui.tooltip_text import plain_tooltip

try:
    from PyQt6.QtWidgets import (
        QApplication, QWidget, QVBoxLayout, QHBoxLayout, QLabel,
        QTextEdit, QPushButton, QSizePolicy, QFrame, QStyleOption,
    )
    from PyQt6.QtCore import QEvent, Qt, QTimer, pyqtSignal
    from PyQt6.QtGui import QColor, QFontInfo, QPainter, QTextCursor, QFont
except ImportError:
    raise ImportError("PyQt6 required — pip install PyQt6")


# ── Colors ────────────────────────────────────────────────────────────────────

_ERROR_BG      = '#2a1b1e'   # dark red tint
_ERROR_BORDER  = '#f38ba8'   # Catppuccin red
_ERROR_TEXT    = '#f38ba8'
_WARN_BG       = '#252019'   # dark yellow tint
_WARN_BORDER   = '#f9e2af'   # Catppuccin yellow
_WARN_TEXT     = '#f9e2af'
_OK_BG         = '#181825'
_STALE_BG      = '#1e1e2e'
_STALE_BORDER  = '#45475a'
_STALE_TEXT    = '#6c7086'
_TRACEBACK_BG  = '#11111b'
_TRACEBACK_FG  = '#cdd6f4'
_LINE_LINK     = '#89b4fa'   # blue — clickable line refs
_SURFACE       = '#1e1e2e'


#: Header sizes at the shipped 13 px chrome; they scale with the chrome.
_CHROME_PX = 13
_TITLE_PX = 11
_ARROW_PX = 10
_HEADER_H = 26
_ARROW_W = 14
_BODY_H = 160
_BODY_PX = 11
_CLOSE_PX = 18
_CLOSE_GLYPH_PX = 14
_CLOSE_INSET = 8
_QUOTED_NAME = re.compile(r"(Sketch|Feature) '[^']*'")
# A trailing source locator is kept whole when the title elides: a cut
# 'line 42' reads '…2' (#4352 UXC r821_).
_TAIL_LOCATOR = re.compile(r'\bline \d+\.?$')
# Above the shipped 13 px chrome the error title also carries a short
# reason after the type (Andrew, 2026-11-25): there the selected frame
# can push the sentence below the fold. Whole words when at least one
# fits; else the first word cut, if _REASON_MIN_CHARS of it show.
_REASON_SEP = '  ·  '
_REASON_MIN_CHARS = 12


class _HeaderTitle(QLabel):
    """One-line title: keep the full string, paint a mid-elide, tooltip the full text."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._full = ''
        self._reason = ''
        self.setTextFormat(Qt.TextFormat.PlainText)
        self.setSizePolicy(
            QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.setMinimumWidth(0)

    def set_full_text(self, text: str) -> None:
        text = text or ''
        lines = text.splitlines()
        if len(lines) > 1:
            # One-line title: a line break in a headline would paint two
            # cramped lines (#4347 UI r800_). The body keeps the original.
            text = ' '.join(part.strip() for part in lines if part.strip())
        self._full = text
        # A new title drops the old reason; the panel re-applies it, so
        # the tooltip below is rebuilt with it (not left title-only).
        self._reason = ''
        self.setText(self._full)
        self.setToolTip(plain_tooltip(self._full) if self._full else '')
        self.update()

    def full_text(self) -> str:
        return self._full

    def set_reason(self, reason: str) -> None:
        """A short reason painted after the title in the room left.

        The title string itself (``full_text``) never changes and never
        elides to make room: the reason only takes width that is left.
        """
        reason = ' '.join((reason or '').split())
        if reason == self._reason:
            return
        self._reason = reason
        tip = self._full + (_REASON_SEP + reason if reason and self._full else '')
        self.setToolTip(plain_tooltip(tip) if tip else '')
        self.update()

    def reason_text(self) -> str:
        return self._reason

    def _fitted_reason(self, text: str, width: int) -> str:
        """``_REASON_SEP`` plus the longest reason prefix that fits.

        Whole words, ending in '…' when cut; when not even the first
        word fits, that word cut to the room, if at least
        ``_REASON_MIN_CHARS`` of it show. Otherwise nothing.
        """
        words = self._reason.split(' ') if self._reason else []
        if not words:
            return ''
        fm = self.fontMetrics()
        for k in range(len(words), 0, -1):
            shown = ' '.join(words[:k])
            if k < len(words):
                shown = shown.rstrip(',;:') + '…'
            tail = _REASON_SEP + shown
            if fm.horizontalAdvance(text + tail) <= width:
                return tail
        first = words[0]
        for n in range(len(first) - 1, _REASON_MIN_CHARS - 1, -1):
            tail = _REASON_SEP + first[:n] + '…'
            if fm.horizontalAdvance(text + tail) <= width:
                return tail
        return ''

    def elided_text(self) -> str:
        """Keep a quoted sketch/feature name; mid-elide the message after it.

        The message is elided in its middle, not its end, so a trailing
        locator such as ``at line 42`` stays visible (#4347 UXC r809_).
        Mid-elide the whole string only when the name itself does not fit.
        """
        text = self._full
        width = self.contentsRect().width()
        if not text or width <= 0:
            return text
        fm = self.fontMetrics()
        if fm.horizontalAdvance(text) <= width:
            return text + self._fitted_reason(text, width)
        keep_end = 0
        match = _QUOTED_NAME.search(text)
        if match is not None:
            end = match.end()
            if text[end:end + 2] == ': ':
                end += 2
            elif text[end:end + 1] == ':':
                end += 1
            if fm.horizontalAdvance(text[:end]) <= width:
                keep_end = end
        locator = _TAIL_LOCATOR.search(text)
        if locator is not None:
            # Keep the name if it fits beside the whole locator, else
            # keep only the locator (#4352 UXC r821_).
            for start in dict.fromkeys((keep_end, 0)):
                if start >= locator.start():
                    continue
                shown = self._keep_locator(
                    text, start, locator.start(), width)
                if shown is not None:
                    return shown
        if keep_end:
            keep = text[:keep_end]
            rest_w = max(0, width - fm.horizontalAdvance(keep))
            return keep + fm.elidedText(
                text[keep_end:], Qt.TextElideMode.ElideMiddle, rest_w)
        return fm.elidedText(text, Qt.TextElideMode.ElideMiddle, width)

    def _keep_locator(self, text, keep_end, locator_start, width):
        """``text[:keep_end]``, the middle mid-elided, the locator whole."""
        fm = self.fontMetrics()
        keep = text[:keep_end]
        tail = ' ' + text[locator_start:]
        middle = text[keep_end:locator_start].rstrip()
        room = (width - fm.horizontalAdvance(keep)
                - fm.horizontalAdvance(tail))
        floor = fm.horizontalAdvance('…')
        # Advances do not add exactly across the joins, so re-measure.
        while middle and room >= floor:
            shown = keep + fm.elidedText(
                middle, Qt.TextElideMode.ElideMiddle, room) + tail
            if fm.horizontalAdvance(shown) <= width:
                return shown
            room -= max(1, fm.horizontalAdvance(shown) - width)
        return None

    def paintEvent(self, event) -> None:  # noqa: N802
        # When the string fits, use QLabel's own paint so the shipped
        # 13 px header stays pixel-identical to main. drawText, not
        # drawItemText: '&' in a typed name is not a mnemonic.
        shown = self.elided_text()
        if shown == self._full and '&' not in shown:
            super().paintEvent(event)
            return
        if not shown:
            return
        painter = QPainter(self)
        opt = QStyleOption()
        opt.initFrom(self)
        painter.setPen(opt.palette.color(self.foregroundRole()))
        painter.setFont(self.font())
        painter.drawText(
            self.contentsRect(),
            int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter),
            shown,
        )



def _chrome_from_app_stylesheet() -> int:
    """Pixel size of the application ``QWidget`` font-size, or 0."""
    app = QApplication.instance()
    if app is None:
        return 0
    sheet = app.styleSheet() or ''
    match = re.search(
        r'QWidget\s*\{[^}]*font-size:\s*(\d+)\s*(px|pt)',
        sheet,
        flags=re.DOTALL,
    )
    if not match:
        return 0
    amount, unit = int(match.group(1)), match.group(2)
    if unit == 'px':
        return amount
    font = QFont()
    font.setPointSize(amount)
    return QFontInfo(font).pixelSize() or 0


class ErrorPanel(QWidget):
    """
    Collapsible error/warning panel.

    Signals
    -------
    line_selected(int)
        Emitted when the user clicks a traceback line reference.
        The editor should scroll to that line.
    """

    line_selected = pyqtSignal(int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._expanded   = False
        self._error_line = None   # int or None
        self._state      = 'ok'   # 'ok' | 'stale' | 'warning' | 'error'
        self._warning_list: Optional[list[str]] = None
        # The list the last drawing render showed (#4338 UXC MED).
        self._drawing_warning: Optional[list[str]] = None

        self._setup_ui()
        self._set_ok()

    # ── UI setup ──────────────────────────────────────────────────────────────

    def _setup_ui(self):
        self.setMaximumHeight(0)   # collapsed by default

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        # ── Header bar ────────────────────────────────────────────────────────
        self._header = QFrame()
        self._header.setFixedHeight(_HEADER_H)
        self._header.setCursor(Qt.CursorShape.PointingHandCursor)
        self._header.mousePressEvent = self._toggle_expand

        header_layout = QHBoxLayout(self._header)
        header_layout.setContentsMargins(8, 0, 8, 0)
        header_layout.setSpacing(6)

        self._arrow = QLabel('▶')
        self._arrow.setFixedWidth(_ARROW_W)
        self._arrow.setStyleSheet(
            "color: #6c7086; font-size: 10px; background: transparent;"
        )

        self._title = _HeaderTitle()
        # The title quotes a warning or error, and those quote typed
        # sketch and feature names (Sketch 'S<b>1': ...): plain text.
        self._title.setStyleSheet(
            "font-family: 'JetBrains Mono', monospace; "
            "font-size: 11px; background: transparent;"
        )

        self._close_btn = QPushButton('×')
        self._close_btn.setFixedSize(_CLOSE_PX, _CLOSE_PX)
        self._close_btn.setStyleSheet("""
            QPushButton {
                background: transparent;
                border: none;
                color: #6c7086;
                font-size: 14px;
                padding: 0;
            }
            QPushButton:hover { color: #cdd6f4; }
        """)
        self._close_btn.clicked.connect(self._set_ok)

        header_layout.addWidget(self._arrow)
        header_layout.addWidget(self._title, 1)
        header_layout.addWidget(self._close_btn)

        outer.addWidget(self._header)

        # ── Body — traceback text ─────────────────────────────────────────────
        self._body = QTextEdit()
        self._body.setReadOnly(True)
        self._body.setFixedHeight(_BODY_H)
        self._body.setStyleSheet(f"""
            QTextEdit {{
                background-color: {_TRACEBACK_BG};
                color: {_TRACEBACK_FG};
                font-family: 'JetBrains Mono', monospace;
                font-size: 11px;
                border: none;
                padding: 6px 10px;
            }}
        """)
        self._body.setVisible(False)
        outer.addWidget(self._body)
        self._syncing_fonts = False
        self._fonts_dirty = False

    # ── Chrome font ───────────────────────────────────────────────────────────

    def _resolved_chrome_px(self) -> int:
        """The live chrome: app stylesheet first, then ``app.font()``.

        A live ``QApplication.setFont`` can deliver ``FontChange`` before
        this panel's ``fontInfo`` updates, then ``StyleChange`` while a
        re-entry guard is held, so ``fontInfo`` alone can lag. The real
        window, though, sets chrome by replacing ``font-size`` in the
        application stylesheet; that does not change ``app.font()``
        (KenformaApp also keeps a 12 pt ``QFont`` under the shipped
        13 px sheet). Prefer the QWidget sheet size when it is present.
        """
        self.ensurePolished()
        qss_px = _chrome_from_app_stylesheet()
        if qss_px > 0:
            return qss_px
        app = QApplication.instance()
        if app is not None:
            px = QFontInfo(app.font()).pixelSize()
            if px > 0:
                return px
        px = self.fontInfo().pixelSize()
        return px if px > 0 else _CHROME_PX

    def _chrome_px(self, base: int) -> int:
        """``base`` px at the shipped 13 px chrome, scaled with it."""
        return max(base, round(self._resolved_chrome_px() * base / _CHROME_PX))

    def _header_height(self) -> int:
        return self._chrome_px(_HEADER_H)

    def _rewrite_font_px(self, widget, base: int) -> None:
        px = self._chrome_px(base)
        sheet = re.sub(
            r'font-size: \d+px;',
            f'font-size: {px}px;',
            widget.styleSheet(),
        )
        if sheet != widget.styleSheet():
            widget.setStyleSheet(sheet)
        widget.ensurePolished()
        if widget.fontInfo().pixelSize() != px:
            # QTextEdit (and, under xdist, a QLabel mid-StyleChange)
            # can keep the previous fontInfo after a local QSS rewrite.
            # Set an explicit pixel size only when it lags, so the
            # shipped 13 px title stays stylesheet-only.
            font = QFont(widget.font())
            font.setPixelSize(px)
            widget.setFont(font)

    def _title_style(self, color: str) -> str:
        return (
            f"color: {color}; font-family: 'JetBrains Mono', monospace; "
            f"font-size: {self._chrome_px(_TITLE_PX)}px; background: transparent;"
        )

    def _arrow_style(self, color: str) -> str:
        return (
            f"color: {color}; font-size: {self._chrome_px(_ARROW_PX)}px; "
            f"background: transparent;"
        )

    def _sync_header_fonts(self) -> None:
        """Title, arrow, body and close follow the chrome font; the
        header, the arrow column, the close button and the panel's
        height follow the text.

        11 px title / 10 px arrow / 26 px header / 11 px body /
        18 px close at the shipped 13 px chrome.
        """
        if getattr(self, '_syncing_fonts', True):
            self._fonts_dirty = True
            return
        self._syncing_fonts = True
        try:
            for _ in range(4):
                self._fonts_dirty = False
                self.ensurePolished()
                self._rewrite_font_px(self._title, _TITLE_PX)
                self._sync_title_reason()
                self._rewrite_font_px(self._arrow, _ARROW_PX)
                self._rewrite_font_px(self._body, _BODY_PX)
                self._rewrite_font_px(self._close_btn, _CLOSE_GLYPH_PX)
                header = self._header_height()
                self._header.setFixedHeight(header)
                self._arrow.setFixedWidth(self._chrome_px(_ARROW_W))
                close = header - _CLOSE_INSET
                self._close_btn.setFixedSize(close, close)
                if self._state == 'ok':
                    height = 0
                elif self._expanded:
                    height = header + _BODY_H
                else:
                    height = header
                self.setMaximumHeight(height)
                self._title.update()
                if not self._fonts_dirty:
                    break
        finally:
            self._syncing_fonts = False
        if getattr(self, '_fonts_dirty', False):
            self._sync_header_fonts()
        elif self._state == 'error' and getattr(self, '_reason', None):
            # The body re-wraps at the new size: keep the sentence in
            # view, as a fresh open at this size would. Deferred: the
            # scroll range updates after the new font lays out.
            QTimer.singleShot(0, self._reveal_current_reason)

    def changeEvent(self, event) -> None:  # noqa: N802
        super().changeEvent(event)
        if event.type() in (QEvent.Type.FontChange, QEvent.Type.StyleChange):
            self._sync_header_fonts()

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._title.update()
        if self._state == 'error' and getattr(self, '_reason', None):
            # The body re-wraps at the new width: reveal as a fresh
            # open at this size would (#4395 UI MED). Deferred: the
            # body lays out after this event.
            QTimer.singleShot(0, self._reveal_current_reason)

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        # An error set while the window was hidden scrolled nothing:
        # the body had no size yet (#4386 UXC LOW).
        self._reveal_current_reason()

    # ── Public API ────────────────────────────────────────────────────────────

    def show_result(self, result) -> None:
        """
        Update the panel from a RunResult.
        Hides when clean, shows warnings or errors as appropriate.
        """
        if result.success and not result.warnings:
            self._set_ok()
            return

        if not result.success:
            tb   = result.exception or ''
            errs = result.errors or []
            if not tb:
                tb = '\n'.join(str(e) for e in errs if e)
            self._set_error(tb, errs)
        elif result.warnings:
            self._set_warning(result.warnings)

    def show_error(self, message: str, traceback: str = '') -> None:
        """Show a raw error message (used for runner exceptions)."""
        self._set_error(traceback or message, [message])

    def show_warning(self, messages: list[str]) -> None:
        self._set_warning(messages)

    def clear(self) -> None:
        self._set_ok()

    def clear_if_showing(self, messages) -> None:
        """A drawing rendered with ``messages``: drop its stale warning.

        Clears only while the panel still shows the warning list the
        previous drawing render recorded and ``messages`` no longer
        matches it. A script Run's error or warning, or another
        caller's, stays put (#4338 UXC MED). Then records ``messages``.
        """
        current = [str(m) for m in messages]
        held = self._drawing_warning
        if (held and held != current and self._state == 'warning'
                and self._warning_list == held):
            self._set_ok()
        self._drawing_warning = current or None

    def mark_stale(self) -> None:
        """The last Run is not this buffer. Do not stay ``ok``.

        Undo or redo can put bad source back after a clean Run.
        ``ok`` would then lie until the next Run. An error or
        warning is already not ``ok`` and keeps its sentence.
        """
        if self._state != 'ok':
            return
        self._state = 'stale'
        self._expanded = False
        self._error_line = None
        self._title.set_full_text('stale')
        self._title.setStyleSheet(self._title_style(_STALE_TEXT))
        self._header.setStyleSheet(
            f"background-color: {_STALE_BG}; "
            f"border-top: 1px solid {_STALE_BORDER};"
        )
        self._arrow.setStyleSheet(self._arrow_style(_STALE_TEXT))
        self._arrow.setText('▶')
        self._body.setPlainText('')
        self._body.setVisible(False)
        self._sync_header_fonts()

    # ── State setters ─────────────────────────────────────────────────────────

    def _set_ok(self, *_):
        self._state     = 'ok'
        self._warning_list = None
        self._expanded  = False
        self._error_line = None
        self._title.set_full_text('')
        self._body.setPlainText('')
        self._body.setVisible(False)
        self._sync_header_fonts()

    def _sync_title_reason(self) -> None:
        """The short reason shows only above the shipped 13 px chrome."""
        reason = getattr(self, '_title_reason', '')
        scaled = self._chrome_px(_TITLE_PX) > _TITLE_PX
        self._title.set_reason(
            reason if self._state == 'error' and scaled else '')

    @staticmethod
    def _short_reason(tb: str, exc_type: str) -> str:
        """The exception sentence after ``exc_type:``, up to its first full stop."""
        if not exc_type or not tb:
            return ''
        marker = exc_type + ':'
        at = tb.rfind('\n' + marker)
        if at >= 0:
            start = at + 1
        elif tb.startswith(marker):
            start = 0
        else:
            return ''
        sentence = ' '.join(tb[start + len(marker):].split())
        stop = re.search(r'[.!?](?=\s|$)', sentence)
        return sentence[:stop.start()] if stop else sentence

    def _set_error(self, traceback: str, errors: list[str]) -> None:
        self._state = 'error'
        self._reason = None
        self._title_reason = ''
        self._warning_list = None

        # Parse line number from traceback
        line = self._parse_line_number(traceback)
        self._error_line = line

        # Short title. The sentence lives in the body once: do not
        # also put it in the title when the body is that same prose.
        last_error = errors[-1] if errors else ''
        exc_type   = self._parse_exception_type(traceback)
        line_str   = f'  ·  line {line}' if line else ''
        if exc_type:
            headline = exc_type
        elif traceback.strip() and traceback.strip() == last_error.strip():
            headline = ''
        else:
            # Whole: the title elides to its real width (#4118), so a
            # fixed cut only hid words that fit (#4338, #4342 UXC LOW).
            headline = last_error
        if headline:
            # Stripped: a lone leading or trailing line break grew the
            # title or ate the dot spacing (#4352 UXC r821_).
            self._title.set_full_text(
                f'Error{line_str}  ·  {headline.strip()}')
        else:
            self._title.set_full_text(f'Error{line_str}' if line else 'Error')
        if exc_type and headline == exc_type:
            # The title names the type; above 13 px it also gets the
            # sentence's short form (the body keeps the whole sentence).
            self._title_reason = self._short_reason(traceback, exc_type)
        self._sync_title_reason()
        self._title.setStyleSheet(self._title_style(_ERROR_TEXT))

        # Header background
        self._header.setStyleSheet(
            f"background-color: {_ERROR_BG}; "
            f"border-top: 1px solid {_ERROR_BORDER};"
        )
        self._arrow.setStyleSheet(self._arrow_style(_ERROR_TEXT))

        # Body text — cleaned traceback (strip internal kenforma frames)
        cleaned = self._clean_traceback(traceback)
        self._body.setPlainText(cleaned)

        # Highlight the error line in body if present
        if line:
            self._highlight_line_in_body(line)

        # Expand automatically on error
        self._expand()
        self._reason = (cleaned, exc_type)
        self._reveal_current_reason()

    def _reveal_current_reason(self) -> None:
        if self._state == 'error' and getattr(self, '_reason', None):
            self._reveal_reason(*self._reason)

    def _reveal_reason(self, text: str, exc_type: str) -> None:
        """Scroll the body so the selected frame line starts in view,
        with the exception sentence too when both fit.

        The sentence is the last thing in a traceback, so a long stack
        or a large font left it below the fold (#4386 UXC LOW). The
        frame line stays selected; the title still names the line.
        When the selected frame line and the sentence's first line fit
        in the body together, the scroll stops at the frame line so
        both show (#4395 UXC LOW). When they do not both fit, the
        selected frame line wins and starts the view; the sentence
        follows below (Andrew, 2026-11-25).
        """
        marker = f'{exc_type}:' if exc_type else ''
        at = text.rfind('\n' + marker) if marker else -1
        if at < 0:
            return
        doc = self._body.document()
        layout = doc.documentLayout()
        block = doc.findBlock(at + 1)
        top = layout.blockBoundingRect(block).top()
        value = top
        cursor = self._body.textCursor()
        if cursor.hasSelection():
            frame = doc.findBlock(cursor.selectionStart())
            line = frame.layout().lineForTextPosition(
                cursor.selectionStart() - frame.position())
            if line.isValid():
                frame_top = layout.blockBoundingRect(frame).top() + line.y()
                if frame_top < top:
                    # Fits: both show. Does not fit: the frame wins.
                    value = frame_top
        bar = self._body.verticalScrollBar()
        bar.setValue(min(bar.maximum(), int(value)))

    def _set_warning(self, messages: list[str]) -> None:
        self._state = 'warning'
        self._warning_list = [str(m) for m in messages]
        self._error_line = None

        count = len(messages)
        self._title.set_full_text(
            f'{count} warning{"s" if count != 1 else ""}  ·  '
            f'{messages[0].strip()}'
        )
        self._title.setStyleSheet(self._title_style(_WARN_TEXT))
        self._header.setStyleSheet(
            f"background-color: {_WARN_BG}; "
            f"border-top: 1px solid {_WARN_BORDER};"
        )
        self._arrow.setStyleSheet(self._arrow_style(_WARN_TEXT))
        self._body.setPlainText('\n'.join(messages))

        # Warnings: show header but keep body collapsed
        self._body.setVisible(False)
        self._expanded = False
        self._arrow.setText('▶')
        self._sync_header_fonts()

    # ── Expand / collapse ─────────────────────────────────────────────────────

    def _expand(self):
        self._expanded = True
        self._arrow.setText('▼')
        self._body.setVisible(True)
        self._sync_header_fonts()

    def _collapse(self):
        self._expanded = False
        self._arrow.setText('▶')
        self._body.setVisible(False)
        self._sync_header_fonts()

    def _toggle_expand(self, event=None):
        if self._state in ('ok', 'stale'):
            return
        if self._expanded:
            self._collapse()
        else:
            self._expand()

    # ── Traceback parsing ─────────────────────────────────────────────────────

    def _parse_line_number(self, tb: str) -> Optional[int]:
        """
        Extract the user-file line number from a traceback.
        Looks for the last 'line N' that references a .kenforma file,
        ignoring internal kenforma library frames.
        Works on Windows (C:\\...\\Temp\\) and Unix (/tmp/).
        """
        # Match any file path ending in .kenforma (covers all platforms)
        pattern = re.compile(
            r'File "([^"]*\.kenforma)"'
            r',\s*line\s*(\d+)'
        )
        matches = pattern.findall(tb)
        if matches:
            return int(matches[-1][1])

        # Fallback: last "line N" in traceback
        lines = re.findall(r', line (\d+)', tb)
        if lines:
            return int(lines[-1])
        return None

    def _parse_exception_type(self, tb: str) -> str:
        """Extract the exception type name from the last line of traceback."""
        if not tb:
            return ''
        last = tb.strip().split('\n')[-1]
        m = re.match(r'^(\w+(?:\.\w+)*Error|\w+(?:\.\w+)*Exception|\w+Error):', last)
        if m:
            return m.group(1)
        # A custom exception whose name ends in neither: still a dotted
        # identifier followed by a colon. The identifier shape is what
        # makes this safe -- the old version split on the first colon
        # whatever the line said, so a caller passing a plain detail
        # ("pip install pythonocc-core") got that text as the headline
        # and its real message was never shown at all.
        m = re.match(r'^([A-Za-z_]\w*(?:\.\w+)*):', last)
        if m:
            return m.group(1)[:40]
        return ''

    def _clean_traceback(self, tb: str) -> str:
        """
        Strip internal kenforma library frames from the traceback,
        leaving only frames that reference user files.
        Keeps the exception type and message at the end.
        """
        if not tb:
            return ''

        lines = tb.strip().split('\n')
        output = []
        skip_next = False

        for i, line in enumerate(lines):
            # Always keep header and exception lines
            if line.startswith('Traceback'):
                output.append(line)
                continue
            if not line.startswith('  '):
                output.append(line)
                continue

            # Frame file line
            if line.strip().startswith('File "'):
                is_internal = (
                    'kenforma/runner.py' in line or
                    'kenforma/units/__init__' in line or
                    'site-packages' in line or
                    'importlib' in line
                )
                skip_next = is_internal
                if not is_internal:
                    output.append(line)
            else:
                if not skip_next:
                    output.append(line)
                skip_next = False

        return '\n'.join(output) if output else tb

    def _highlight_line_in_body(self, line: int) -> None:
        """
        Find the traceback body text that mentions the error line
        and bold/colour it.
        """
        # Simple approach: scroll to the relevant line reference
        cursor = self._body.document().find(f'line {line}')
        if not cursor.isNull():
            self._body.setTextCursor(cursor)
            self._body.ensureCursorVisible()
