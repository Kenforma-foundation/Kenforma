"""
kenforma.ui.selection_toolbar
=============================
Non-blocking selection context toolbar (SolidWorks pattern).

Shown after a face selection that has a relevant action. It never
takes focus, never calls ``QMenu.exec``, and never grabs the mouse.
Mate is the only action in this chunk: a two-face assembly pair, the
same pair Ctrl+M prefills.

Dismiss: mouse-away (cursor farther than :data:`DISMISS_DISTANCE_PX`
from the bar), leave after hover, Esc (via the window), or a selection
that no longer needs Mate. Placement is 16 px down-right of the
cursor — a first cut for UX, not a fade.
"""

from __future__ import annotations

from typing import Sequence

ACTION_MATE = 'mate'
MATE_LABEL = 'Mate'
TWO_FACE_MATE_HINT = '2 faces selected. Ctrl+M opens the mate palette.'
THREE_PLUS_FACE_HINT = '{n} faces selected. Pick two for a mate.'
CURSOR_OFFSET_PX = 16
DISMISS_DISTANCE_PX = 80
AWAY_POLL_MS = 200


def faces_selected_status(n: int, *, in_assembly: bool) -> str:
    """Status for N selected faces. Two in an assembly name Ctrl+M."""
    if n == 2 and in_assembly:
        return TWO_FACE_MATE_HINT
    if n >= 3 and in_assembly:
        return THREE_PLUS_FACE_HINT.format(n=n)
    what = 'face' if n == 1 else 'faces'
    return f'{n} {what} selected.'


def toolbar_actions(*, n_faces: int, in_assembly: bool,
                    mate_active: bool) -> tuple[str, ...]:
    """Keys the bar should offer. Empty means hide."""
    if mate_active or not in_assembly or n_faces != 2:
        return ()
    return (ACTION_MATE,)


def cursor_is_away(left: int, top: int, right: int, bottom: int,
                   cx: int, cy: int, *,
                   distance_px: int = DISMISS_DISTANCE_PX) -> bool:
    """True when the cursor is outside the bar and farther than *distance_px*."""
    if left <= cx <= right and top <= cy <= bottom:
        return False
    if left <= cx <= right:
        dx = 0
    else:
        dx = min(abs(cx - left), abs(cx - right))
    if top <= cy <= bottom:
        dy = 0
    else:
        dy = min(abs(cy - top), abs(cy - bottom))
    return (dx * dx + dy * dy) > distance_px * distance_px


def prefill_mate_session(session, pair) -> bool:
    """Feed a two-face selection into an existing :class:`MateSession`.

    Uses :meth:`MateSession.pick` — no new public API. Skips when the
    session already holds picks (mate-mode clicks own that pair).
    """
    if session is None or pair is None:
        return False
    if getattr(session, 'state', 'empty') != 'empty':
        return len(getattr(session, 'picks', ()) or ()) >= 2
    from kenforma.ui.picking import FacePick

    for instance_name, identifier in pair:
        refusal = session.pick(FacePick(instance_name, identifier))
        if refusal is not None:
            return False
    return getattr(session, 'state', '') == 'ready'


def attach_selection_toolbar(parent, *, on_mate):
    """Build the bar on ``parent``. Qt is imported here, not at module load."""
    from PyQt6.QtCore import Qt, QTimer
    from PyQt6.QtGui import QCursor
    from PyQt6.QtWidgets import QHBoxLayout, QPushButton, QWidget

    from kenforma.ui.icon_ink import ENABLED_ICON_INK, SURFACE
    from kenforma.ui.qt_alive import apply_no_focus

    class SelectionToolbar(QWidget):
        """ToolTip chrome. Enter/leave are real methods, not assigned."""

        def __init__(self, host):
            super().__init__(host)
            self._host = host
            self._offered = False
            self._mate = None
            self._away = None

        def enterEvent(self, event) -> None:  # noqa: N802 — Qt spelling
            timer = self._away
            if timer is not None:
                timer.stop()
            super().enterEvent(event)

        def leaveEvent(self, event) -> None:  # noqa: N802 — Qt spelling
            if self._offered:
                self.dismiss()
            super().leaveEvent(event)

        @property
        def is_offered(self) -> bool:
            return self._offered

        def offer(self, actions: Sequence[str], at=None) -> None:
            show_mate = ACTION_MATE in tuple(actions)
            if self._mate is not None:
                self._mate.setVisible(show_mate)
            if not show_mate:
                self.dismiss()
                return
            self.adjustSize()
            self._place(at)
            self._offered = True
            self.show()
            self.raise_()
            timer = self._away
            if timer is not None:
                timer.start()

        def dismiss(self) -> None:
            self._offered = False
            timer = self._away
            if timer is not None:
                timer.stop()
            self.hide()

        def _place(self, at) -> None:
            # ToolTip is a top-level window: move() is in global (screen)
            # coordinates. Mapping through the host would offset the bar
            # by the window origin and the away-poll would dismiss it.
            if at is None:
                at = QCursor.pos()
            try:
                gx = int(at.x())
                gy = int(at.y())
            except (AttributeError, TypeError):
                gx, gy = 0, 0
            self.move(gx + CURSOR_OFFSET_PX, gy + CURSOR_OFFSET_PX)

        def _poll_away(self) -> None:
            if not self._offered:
                return
            pos = QCursor.pos()
            top_left = self.mapToGlobal(self.rect().topLeft())
            if cursor_is_away(
                    top_left.x(), top_left.y(),
                    top_left.x() + self.width(),
                    top_left.y() + self.height(),
                    pos.x(), pos.y()):
                self.dismiss()

    bar = SelectionToolbar(parent)
    bar.setObjectName('selectionContextToolbar')
    bar.setWindowFlags(Qt.WindowType.ToolTip)
    bar.setFocusPolicy(Qt.FocusPolicy.NoFocus)
    bar.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
    bar.setStyleSheet(
        f'#selectionContextToolbar {{'
        f'  background: {SURFACE};'
        f'  color: {ENABLED_ICON_INK};'
        f'  border: 1px solid {ENABLED_ICON_INK};'
        f'}}'
        f'#selectionToolbarMate {{ color: {ENABLED_ICON_INK}; }}'
    )
    mate = QPushButton(MATE_LABEL, bar)
    mate.setObjectName('selectionToolbarMate')
    mate.setAutoDefault(False)
    mate.setDefault(False)
    apply_no_focus(mate)
    mate.clicked.connect(on_mate)
    row = QHBoxLayout(bar)
    row.setContentsMargins(6, 4, 6, 4)
    row.addWidget(mate)
    timer = QTimer(bar)
    timer.setInterval(AWAY_POLL_MS)
    timer.timeout.connect(bar._poll_away)
    bar._mate = mate
    bar._away = timer
    bar.hide()
    return bar


__all__ = (
    'ACTION_MATE',
    'AWAY_POLL_MS',
    'CURSOR_OFFSET_PX',
    'DISMISS_DISTANCE_PX',
    'MATE_LABEL',
    'THREE_PLUS_FACE_HINT',
    'TWO_FACE_MATE_HINT',
    'attach_selection_toolbar',
    'cursor_is_away',
    'faces_selected_status',
    'prefill_mate_session',
    'toolbar_actions',
)
