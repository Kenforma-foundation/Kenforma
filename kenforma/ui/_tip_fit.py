"""
kenforma.ui._tip_fit
====================
Shared fitting for long, user-named hover tips (#4304 / #4305 FUs).

The Suggest dimensions header tip and the Conic / Parabola Unlink tip
both pack one sentence into rows no wider than a screen budget. This
module holds the one copy of that budget, the U+200B break points and
the greedy packer, plus a show-time clamp that moves the shown tip
window back inside the screen's available area.

Why the clamp: Qt places a tip by its client width, but the tip window
can carry platform frame margins (2 px a side under the offscreen
platform, probed), so a tip placed flush with the right edge paints
1-4 px past it (#4304 FU-2: right edge 801/802 on 800; #4305 UXC FU-1:
Parabola dx_right -2). The clamp measures the shown window's frame, so
it holds whatever the platform's margins are.
"""

from __future__ import annotations

try:
    from PyQt6.QtCore import QEvent, QObject, QRect
    from PyQt6.QtWidgets import QApplication, QStyle, QToolTip
    _QT = True
except ImportError:  # pragma: no cover - headless install without Qt
    QObject = object  # type: ignore[assignment,misc]
    _QT = False

__all__: list = []


def _tooltip_h_margins(widget) -> int:
    """Left+right QTipLabel margins (1 px + frame, both sides)."""
    if not _QT:
        return 0
    style = widget.style() if widget is not None else QApplication.style()
    frame = int(style.pixelMetric(
        QStyle.PixelMetric.PM_ToolTipLabelFrameWidth, None, widget))
    return 2 * (1 + max(frame, 0))


def _tip_budget(widget) -> int:
    """Pixel budget for a packed tip, or 0 to skip packing.

    ``int(0.9 * availableGeometry().width())`` of ``widget``'s screen
    (the primary screen when it has none), minus tooltip margins. No
    screen or a non-positive width returns 0.
    """
    if not _QT:
        return 0
    screen = None if widget is None else widget.screen()
    if screen is None:
        app = QApplication.instance()
        screen = None if app is None else app.primaryScreen()
    if screen is None:
        return 0
    avail = int(screen.availableGeometry().width())
    if avail <= 0:
        return 0
    budget = int(0.9 * avail) - _tooltip_h_margins(widget)
    return budget if budget > 0 else 0


def _break_wide_token(tok: str, metrics, width: int) -> str:
    """U+200B break points for one space-free run wider than ``width``.

    The break before the final '.ext' comes first, so '.kendraw' stays
    whole: when the stem alone fits, that is the only break. Otherwise
    the stem may also break between any two characters (fallback); the
    '.ext' itself never splits. A run with no '.ext' breaks anywhere.
    """
    stem, dot, ext = tok.rpartition('.')
    if not (dot and stem and ext):
        return '\u200b'.join(tok)
    if metrics.horizontalAdvance(stem) > width:
        stem = '\u200b'.join(stem)
    return f'{stem}\u200b.{ext}'


def _wrap_wide_tokens(line: str, metrics, width: int) -> str:
    """U+200B break points in any space-free run wider than ``width``.

    Qt rich text breaks only at spaces, so a long spaceless name made
    the tip wider than the screen. ``_break_wide_token`` adds the break
    points; every character still shows. ``width`` <= 0 is a no-op.
    """
    if not line or width <= 0:
        return line
    return ' '.join(
        _break_wide_token(tok, metrics, width)
        if metrics.horizontalAdvance(tok) > width else tok
        for tok in line.split(' '))


def _pack_tip_line(line: str, metrics, width: int) -> list:
    """Greedy-fill ``line`` into rows no wider than ``width``.

    Rows break only at a plain space (dropped) or a U+200B (dropped);
    U+00A0 binds. A single unbreakable piece wider than ``width`` gets
    a row of its own.
    """
    rows, cur = [], ''
    for tok in line.split(' '):
        for j, piece in enumerate(tok.split('\u200b')):
            cand = cur + (' ' if cur and j == 0 else '') + piece
            if cur and metrics.horizontalAdvance(cand) > width:
                rows.append(cur)
                cur = piece
            else:
                cur = cand
    rows.append(cur)
    return rows


def _shown_tip_window():
    """The visible QToolTip window, or None."""
    if not _QT:
        return None
    for top in QApplication.topLevelWidgets():
        if top.metaObject().className() == 'QTipLabel' and top.isVisible():
            return top
    return None


def _clamp_shown_tip(widget) -> None:
    """Move the shown tip so its whole frame is inside the available area.

    Uses the tip window's ``frameGeometry`` (margins included) against
    the ``availableGeometry`` of the tip's screen (``widget``'s screen
    when the tip has none). A tip wider or taller than the area keeps
    its left / top edge on screen. No visible tip is a no-op.
    """
    tip = _shown_tip_window()
    if tip is None:
        return
    screen = tip.screen() or (widget.screen() if widget is not None
                              else None)
    if screen is None:
        return
    avail = screen.availableGeometry()
    frame = tip.frameGeometry()
    x, y = frame.x(), frame.y()
    if frame.right() > avail.right():
        x -= frame.right() - avail.right()
    if frame.bottom() > avail.bottom():
        y -= frame.bottom() - avail.bottom()
    x = max(x, avail.left())
    y = max(y, avail.top())
    if (x, y) != (frame.x(), frame.y()):
        tip.move(x, y)


class _OnScreenTip(QObject):
    """Shows ``obj``'s tooltip as Qt does, then clamps it on screen."""

    def eventFilter(self, obj, event):  # noqa: N802 - Qt override
        if event.type() != QEvent.Type.ToolTip:
            return False
        text = obj.toolTip()
        if not text:
            return False
        QToolTip.showText(event.globalPos(), text, obj, QRect(),
                          obj.toolTipDuration())
        _clamp_shown_tip(obj)
        return True


def _keep_tip_on_screen(widget) -> None:
    """Install the show-x clamp on ``widget`` (owned by it; idempotent)."""
    if not _QT or widget is None:
        return
    if getattr(widget, '_kf_on_screen_tip', None) is not None:
        return
    filt = _OnScreenTip(widget)
    widget.installEventFilter(filt)
    widget._kf_on_screen_tip = filt
