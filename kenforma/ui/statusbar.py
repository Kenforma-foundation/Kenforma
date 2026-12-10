"""
kenforma.ui.statusbar
=====================
KenformaStatusBar — status bar with live solve diagnostics.

Sections (left to right)
-------------------------
[message]  [DOF: 4]  [Solve: 2.1ms]  [UNCONTROLLED ▪]

The classification badge changes color:
- UNCONTROLLED  → green  (#a6e3a1)
- ITAR           → orange (#fab387)
- CLASSIFIED     → red    (#f38ba8)
"""

from __future__ import annotations

import time
from typing import Optional, TYPE_CHECKING

try:
    from PyQt6.QtWidgets import QStatusBar, QLabel
    from PyQt6.QtCore import QEvent, QSize, Qt, QTimer, pyqtSignal
    from PyQt6.QtGui import QPainter
except ImportError:
    raise ImportError("PyQt6 required — pip install PyQt6")

if TYPE_CHECKING:
    from kenforma.runner import RunResult


_BADGE_STYLES = {
    'UNCONTROLLED': 'color: #a6e3a1; font-weight: bold; padding: 0 8px;',
    'ITAR':         'color: #fab387; font-weight: bold; padding: 0 8px;',
    'CLASSIFIED':   'color: #f38ba8; font-weight: bold; padding: 0 8px;',
}

_LABEL_STYLE = 'color: #a6adc8; padding: 0 8px;'
_ERROR_STYLE = 'color: #f38ba8; padding: 0 8px;'


#: Tooltip on a message that names a feature (DeCAD notice).
LINK_TIP = 'Click to jump to the feature'


class _StatusMessageLabel(QLabel):
    """The status message: elided on the right, never wider than the bar.

    A no-wrap QLabel's minimum size hint is its full text width, so a
    long message (a refusal sentence plus its hint at 26 px) grew the
    status bar past the window and pushed DOF / time / badge off the
    right edge (#4383 UXC, #4374 26 px clipping). The label now asks
    for no more than an ellipsis as its minimum, draws the text elided
    on the right, and puts the full message in the tooltip when it is
    cut. ``text()`` stays the full message for every reader.
    """

    def __init__(self, text: str = '', parent=None):
        super().__init__(text, parent)
        self._link_tip = ''
        self._auto_tip = ''

    # -- what is drawn ---------------------------------------------------
    def _effective_indent(self) -> int:
        """QLabel's automatic indent: ``indent()``, else half an 'x'.

        ``indent() == -1`` (the default) plus ``frameWidth() > 0`` (the
        8 px QSS padding) makes QLabel inset the text by
        ``fontMetrics().horizontalAdvance('x') // 2``. A custom
        ``paintEvent`` that draws in ``contentsRect()`` skips that, so
        an elided line sat 4–11 px left of a whole line. ``0`` when
        there is no frame.
        """
        indent = int(self.indent())
        if indent >= 0:
            return indent
        if self.frameWidth() == 0:
            return 0
        return self.fontMetrics().horizontalAdvance('x') // 2

    def text_draw_rect(self):
        """The rect QLabel would give the text, including the indent."""
        rect = self.contentsRect()
        extra = self._effective_indent()
        if extra > 0:
            align = self.alignment()
            if align & Qt.AlignmentFlag.AlignLeft:
                rect.setLeft(rect.left() + extra)
            if align & Qt.AlignmentFlag.AlignRight:
                rect.setRight(rect.right() - extra)
            if align & Qt.AlignmentFlag.AlignTop:
                rect.setTop(rect.top() + extra)
            if align & Qt.AlignmentFlag.AlignBottom:
                rect.setBottom(rect.bottom() - extra)
        return rect

    def displayed_text(self) -> str:
        """The text as drawn: the full message, or its right-elided head."""
        full = str(self.text() or '')
        width = max(0, self.text_draw_rect().width())
        return self.fontMetrics().elidedText(
            full, Qt.TextElideMode.ElideRight, width)

    def is_elided(self) -> bool:
        return self.displayed_text() != str(self.text() or '')

    def minimumSizeHint(self) -> QSize:
        hint = super().minimumSizeHint()
        margins = self.contentsMargins()
        floor = (self.fontMetrics().horizontalAdvance('\u2026')
                 + margins.left() + margins.right())
        return QSize(min(hint.width(), floor), hint.height())

    def paintEvent(self, event) -> None:
        shown = self.displayed_text()
        if shown == str(self.text() or ''):
            super().paintEvent(event)
            return
        painter = QPainter(self)
        try:
            self.style().drawItemText(
                painter, self.text_draw_rect(), int(self.alignment().value),
                self.palette(), self.isEnabled(), shown,
                self.foregroundRole())
        finally:
            painter.end()

    # -- tooltip -----------------------------------------------------------
    def set_link_tip(self, tip: str) -> None:
        """Click-to-jump tip; any other owner's tip is replaced, as before."""
        self._link_tip = str(tip or '')
        self._auto_tip = ''
        self.setToolTip('')
        self._refresh_tip()

    def _refresh_tip(self) -> None:
        current = str(self.toolTip() or '')
        if current not in ('', self._auto_tip):
            # Another owner (the library rebuild notice) set this tip.
            return
        parts = [self._link_tip]
        if self.is_elided():
            parts.append(str(self.text() or ''))
        tip = '\n'.join(part for part in parts if part)
        self._auto_tip = tip
        if tip != current:
            self.setToolTip(tip)

    def setText(self, text) -> None:  # noqa: N802 - Qt API
        super().setText(text)
        self._refresh_tip()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._refresh_tip()

    def changeEvent(self, event) -> None:
        super().changeEvent(event)
        if event.type() in (QEvent.Type.FontChange,
                            QEvent.Type.StyleChange):
            self._refresh_tip()


class KenformaStatusBar(QStatusBar):
    """
    Status bar displaying solve diagnostics and classification.
    """

    #: The DeCAD notice is a sentence with a feature name. A click
    #: jumps to that row; other messages do not raise this.
    message_clicked = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setSizeGripEnabled(False)
        self._message_clickable = False
        self._hold_error = False
        self._held = False
        self._hold_over_warnings = False
        self._hold_over_dof_until = None
        self._hold_generation = 0
        self._last_result = None
        self._setup_labels()

    def _setup_labels(self):
        self._msg_label   = _StatusMessageLabel('')
        self._dof_label   = QLabel('')
        self._time_label  = QLabel('')
        self._badge_label = QLabel('')

        for label in (self._msg_label, self._dof_label,
                      self._time_label, self._badge_label):
            label.setStyleSheet(_LABEL_STYLE)

        # A message can carry a typed name (Pad<A>&B); AutoText would
        # read <A> as a tag and drop it. Plain text draws it as typed.
        self._msg_label.setTextFormat(Qt.TextFormat.PlainText)
        self._msg_label.mouseReleaseEvent = self._on_message_clicked

        # Left: message
        self.addWidget(self._msg_label, stretch=1)

        # Right: fixed-width diagnostics
        self.addPermanentWidget(self._dof_label)
        self.addPermanentWidget(self._time_label)
        self.addPermanentWidget(self._badge_label)

    def _on_message_clicked(self, event) -> None:
        if (self._message_clickable
                and event.button() == Qt.MouseButton.LeftButton):
            self.message_clicked.emit()

    def set_message_clickable(self, clickable: bool) -> None:
        """Hand-cursor + click jumps when the message names a feature."""
        self._message_clickable = bool(clickable)
        if clickable:
            self._msg_label.setCursor(Qt.CursorShape.PointingHandCursor)
            self._msg_label.set_link_tip(LINK_TIP)
        else:
            self._msg_label.setCursor(Qt.CursorShape.ArrowCursor)
            self._msg_label.set_link_tip('')

    def hold_message(self, *, over_warnings: bool = False,
                     over_dof_s: float | None = None, now=None) -> None:
        """Keep the current message across one clean Run.

        ``update_from_result`` still applies errors and assembly
        lines. Warnings overwrite unless ``over_warnings`` is True
        (panel Delete: the Deleted sentence stays over the DOF
        line). The plain ``OK`` branch is skipped once, then the
        hold clears. DOF, time, and the badge still update.

        ``over_dof_s`` also arms a clock hold so viewport DOF chrome
        cannot replace the sentence until that many seconds elapse.
        ``now`` is an injectable clock (tests); default is
        ``time.monotonic``.
        """
        self._held = True
        self._hold_over_warnings = bool(over_warnings)
        self._hold_generation += 1
        if over_dof_s is None:
            self._hold_over_dof_until = None
            self._stop_over_dof_timer()
        else:
            clock = time.monotonic() if now is None else float(now)
            self._hold_over_dof_until = clock + float(over_dof_s)
            if now is None:
                self._arm_over_dof_timer(over_dof_s)
            else:
                self._stop_over_dof_timer()

    def _stop_over_dof_timer(self) -> None:
        timer = getattr(self, '_over_dof_timer', None)
        if timer is None:
            return
        try:
            timer.stop()
        except RuntimeError:
            pass

    def _arm_over_dof_timer(self, seconds: float) -> None:
        timer = getattr(self, '_over_dof_timer', None)
        if timer is None:
            timer = QTimer(self)
            timer.setSingleShot(True)
            timer.timeout.connect(self._release_over_dof_hold)
            self._over_dof_timer = timer
        try:
            timer.start(max(0, int(round(float(seconds) * 1000))))
        except RuntimeError:
            pass

    def _release_over_dof_hold(self) -> None:
        """Clock elapsed: drop the hold and restore the current sketch status.

        ``_publish_dof_chrome`` is a no-op when ``_dof.status_line`` is
        empty (the post-delete case). Recompute the DOF line for the
        edited sketch, or fall back to the last run. Never leave a
        stale Deleted sentence.
        """
        self._hold_over_dof_until = None
        self._stop_over_dof_timer()
        try:
            window = self.window()
        except (AttributeError, RuntimeError):
            return
        viewport = getattr(window, '_viewport', None)
        if viewport is not None:
            try:
                viewport._dof_chrome_key = None
            except (AttributeError, RuntimeError):
                pass
            line = ''
            dof = getattr(viewport, '_dof', None)
            if dof is not None:
                line = str(getattr(dof, 'status_line', '') or '')
            if line:
                publish = getattr(viewport, '_publish_dof_chrome', None)
                if callable(publish):
                    try:
                        publish()
                    except (AttributeError, RuntimeError, TypeError):
                        pass
        self._restore_sketch_status_after_hold(window)

    def _restore_sketch_status_after_hold(self, window) -> None:
        """Replace a leftover Deleted / OK line with the current sketch status."""
        from kenforma.ui.sketch_relations import (
            holds_status_over_dof, sketch_status_after_relation_edit,
        )

        try:
            current = str(self._msg_label.text() or '')
        except (AttributeError, RuntimeError, TypeError):
            return
        if current.startswith('✗ '):
            return
        if not (
            holds_status_over_dof(current)
            or current == 'OK'
            or current == ''
        ):
            return
        status = sketch_status_after_relation_edit(window)
        if status:
            self.show_message(status)

    def holds_over_dof(self, now=None) -> bool:
        """True while a panel-delete clock hold still owns the DOF line."""
        until = self._hold_over_dof_until
        if until is None:
            return False
        clock = time.monotonic() if now is None else float(now)
        return clock < until

    def release_hold(self) -> None:
        """Drop a one-shot tool-message hold without changing the text.

        A skipped or superseded Run, and leaving the sketch, call this
        so the next clean Run can show ``OK``. Does not clear
        ``_hold_error`` — ``show_error`` still keeps that sentence
        across one ``update_from_result``. Does not clear a
        panel-delete clock hold; that expires on its own.
        """
        self._held = False
        self._hold_over_warnings = False

    def update_from_result(self, result: 'RunResult') -> None:
        """Update all sections from a RunResult."""
        self._last_result = result
        self.set_message_clickable(False)
        held = self._held
        keep_warnings = held and self._hold_over_warnings
        self._held = False
        self._hold_over_warnings = False
        # Message — prefer assembly solve status, then errors, then warnings
        asr = getattr(result, 'assembly_solve_result', None)
        if result.errors:
            error_text = str(result.errors[0] or '')
            keep_overconstrained = (
                keep_warnings and 'overconstrained' in error_text.lower())
            if keep_overconstrained:
                pass
            else:
                self._hold_error = False
                self._msg_label.setStyleSheet(_ERROR_STYLE)
                text = error_text
                if 'overconstrained' in text.lower() and not text.startswith(
                        ('⚠', '✗')):
                    text = f'⚠ {text}'
                self._msg_label.setText(text)
        elif asr is not None and not asr.converged:
            self._hold_error = False
            self._msg_label.setStyleSheet(_ERROR_STYLE)
            self._msg_label.setText(
                f'⚠ Assembly solve did not converge  RMS={asr.residual:.2e}'
            )
        elif self._hold_error:
            # B1 / acceptance hold: show_error survives one clean Run,
            # including an underconstrained warning (Create-dim X1).
            # Run errors and assembly non-convergence still outrank.
            self._hold_error = False
        elif result.warnings and not keep_warnings:
            self._msg_label.setStyleSheet(_LABEL_STYLE)
            self._msg_label.setText(f'⚠ {result.warnings[0]}')
        elif asr is not None and asr.converged:
            self._msg_label.setStyleSheet(_LABEL_STYLE)
            self._msg_label.setText(
                f'Assembly solved  ✓  RMS={asr.residual:.2e}  '
                f'{asr.n_iter} iter  {asr.solve_time_ms:.0f}ms'
            )
        elif not held:
            self._msg_label.setStyleSheet(_LABEL_STYLE)
            self._msg_label.setText('OK')

        # DOF (sketch solver). A leftover of 0 with UNKNOWN entities
        # is not a bare "DOF: 0" — match the canvas chip's
        # "{N} DOF left · {M} unknown" marker.
        if hasattr(result, 'sketch_results') and result.sketch_results:
            total_dof = sum(
                sr.dof for sr in result.sketch_results if hasattr(sr, 'dof')
            )
            unknown = sum(
                getattr(sr, 'unknown_entities', 0) or 0
                for sr in result.sketch_results
            )
            if unknown:
                self._dof_label.setText(f'DOF: {total_dof} · {unknown} unknown')
            else:
                self._dof_label.setText(f'DOF: {total_dof}')
        else:
            self._dof_label.setText('')

        # Run time
        if result.run_time:
            self._time_label.setText(f'Run: {result.run_time*1000:.1f}ms')
        else:
            self._time_label.setText('')

        # Classification badge
        if hasattr(result, 'classification') and result.classification is not None:
            cls_name = result.classification.value
            display  = cls_name.replace('_', ' ').upper()
            style    = _BADGE_STYLES.get(cls_name, _LABEL_STYLE)
            self._badge_label.setStyleSheet(style)
            self._badge_label.setText(f'▪ {display}')
        else:
            self._badge_label.setText('')

    def show_error(self, message: str) -> None:
        """Display an error message in the status bar."""
        self.set_message_clickable(False)
        self._held = False
        self._hold_over_dof_until = None
        self._hold_error = True
        self._msg_label.setStyleSheet(_ERROR_STYLE)
        self._msg_label.setText(f'✗ {message}')
        self._dof_label.setText('')
        self._time_label.setText('')

    def show_message(self, message: str, *, error: bool = False) -> None:
        """Display a status-bar message.

        ``error=True`` uses the error colour and prefixes ``✗ ``,
        the same mark ``show_error`` uses.
        """
        self.set_message_clickable(False)
        self._hold_error = False
        self._msg_label.setStyleSheet(_ERROR_STYLE if error else _LABEL_STYLE)
        self._msg_label.setText(f'✗ {message}' if error else message)
