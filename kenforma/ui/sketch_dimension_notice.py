"""
kenforma.ui.sketch_dimension_notice
===================================
Non-modal S2c over-define notice. Never a dialog; never takes focus.

The session owns the copy. This module is the viewport bar: one
sentence, one ``Make driving`` button, a 6 s fade that pauses while
hovered. It does not call ``redundant_constraints``.
"""

from __future__ import annotations

from kenforma.ui.icon_ink import ENABLED_ICON_INK, SURFACE
from kenforma.ui.sketch_dimension_infer import MSG_MAKE_DRIVING, MSG_OVERDEFINE
from kenforma.ui.sketch_dimension_paint import dof_chip_hit_rect

NOTICE_TEXT = MSG_OVERDEFINE
MAKE_DRIVING = MSG_MAKE_DRIVING
NOTICE_FADE_MS = 6000


def _notice_origin(parent) -> tuple[int, int]:
    """Below the DOF chip, inside the viewport notice area."""
    chip_x, chip_y, _chip_w, chip_h = dof_chip_hit_rect()
    left = 12
    top = chip_y + chip_h + 8
    if parent is not None:
        try:
            width = int(parent.width())
        except (AttributeError, TypeError):
            width = 0
        if width > 0:
            left = min(left, max(8, width - 8))
    return left, top


def attach_overdefine_notice(parent, *, on_make_driving, notice=None):
    """Build the bar on ``parent``. Qt is imported here, not at module load."""
    from PyQt6.QtCore import Qt, QTimer
    from PyQt6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QWidget

    class OverdefineNoticeBar(QWidget):
        """Viewport notice. Enter/leave are real methods, not assigned."""

        def __init__(self, host):
            super().__init__(host)
            self._host = host
            self._label = None
            self._button = None
            self._fade = None

        def enterEvent(self, event) -> None:  # noqa: N802 — Qt spelling
            if self._fade is not None:
                self._fade.stop()
            super().enterEvent(event)

        def leaveEvent(self, event) -> None:  # noqa: N802 — Qt spelling
            if self._fade is not None:
                self._fade.start()
            super().leaveEvent(event)

        def _place(self) -> None:
            left, top = _notice_origin(self._host)
            self.move(left, top)

        def show_notice(self, payload=None) -> None:
            text = NOTICE_TEXT
            action = MAKE_DRIVING
            secondary = ''
            if payload is not None:
                text = getattr(payload, 'text', None) or text
                action = getattr(payload, 'action', None)
                if action is None:
                    action = MAKE_DRIVING
                secondary = getattr(payload, 'secondary', '') or ''
            if secondary:
                self._label.setText(f'{text} · {secondary}')
            else:
                self._label.setText(text)
            self._button.setText(action or MAKE_DRIVING)
            self._button.setVisible(bool(action))
            self.adjustSize()
            self._place()
            self.show()
            self.raise_()
            self._fade.start()

    bar = OverdefineNoticeBar(parent)
    bar.setObjectName('smart-dimension-overdefine-notice')
    bar.setFocusPolicy(Qt.FocusPolicy.NoFocus)
    bar.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
    bar.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, False)
    bar.setStyleSheet(
        f'#smart-dimension-overdefine-notice {{'
        f'  background: {SURFACE};'
        f'  color: {ENABLED_ICON_INK};'
        f'  border: 1px solid {ENABLED_ICON_INK};'
        f'}}'
        f'#smart-dimension-overdefine-text {{ color: {ENABLED_ICON_INK}; }}'
        f'#smart-dimension-make-driving {{ color: {ENABLED_ICON_INK}; }}'
    )
    label = QLabel(NOTICE_TEXT, bar)
    label.setObjectName('smart-dimension-overdefine-text')
    label.setFocusPolicy(Qt.FocusPolicy.NoFocus)
    button = QPushButton(MAKE_DRIVING, bar)
    button.setObjectName('smart-dimension-make-driving')
    button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
    button.setAutoDefault(False)
    button.setDefault(False)
    row = QHBoxLayout(bar)
    row.setContentsMargins(8, 4, 8, 4)
    row.addWidget(label)
    row.addWidget(button)
    timer = QTimer(bar)
    timer.setSingleShot(True)
    timer.setInterval(NOTICE_FADE_MS)
    timer.timeout.connect(bar.hide)
    bar._label = label
    bar._button = button
    bar._fade = timer
    button.clicked.connect(on_make_driving)
    if notice is not None:
        bar.show_notice(notice)
    return bar
