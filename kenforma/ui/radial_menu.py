"""
kenforma.ui.radial_menu
=======================
The wheel menu: right-click, flick a direction, let go.

Andrew's brief, after seeing the mate palette's ``QMenu``: *"it should be
a right click to open a wheel menu like a video game."* That is a
direction for the whole UI rather than one menu, so this is a widget
every context menu in the app can use, not a piece of the mate feature.

Why a ring beats a list here
----------------------------
A list makes every entry a different distance and a different aim. A
ring makes each entry a *direction*, at the cursor, always the same one
— so the hand learns it and stops needing the eyes. That only holds if
the directions are stable, which is why
:mod:`kenforma.ui.radial_menu_model` fixes the layout by item count
alone and a disabled item keeps its segment instead of vanishing.

All of the geometry lives in that module and none of it is here. This
file paints and takes input; every question of the form *which item is
that* is answered there, on the cloud tier.

Driving it without a mouse
--------------------------
The gesture is separated from the event loop on purpose, so the
offscreen tests can perform a whole interaction and so can a caller that
wants to place the ring itself:

    menu = RadialMenu(items, parent)
    menu.open_at(global_pos)
    menu.point_at(dx, dy)         # where the pointer is, from the centre
    item = menu.commit()          # what letting go there takes, or None

``exec_at`` is the same thing with a local event loop around it, which
is what a real right-click uses; it returns the chosen
:class:`~kenforma.ui.radial_menu_model.RadialItem` or None.

Falling back
------------
``KENFORMA_RADIAL_MENU=0`` in the environment turns every consumer back
to its ``QMenu``. Andrew is judging the ring on his laptop and a menu
nobody can get past is not a thing to ship a release on; the flag comes
out one release from now, once he has said yes. :func:`radial_enabled`
is the one place that reads it.
"""

from __future__ import annotations

import os
from typing import Optional, Sequence

try:
    from PyQt6.QtWidgets import QWidget
    from PyQt6.QtCore import Qt, QPoint, QRectF, QEventLoop, pyqtSignal
    from PyQt6.QtGui import (
        QColor, QPainter, QPen, QBrush, QFont, QPainterPath,
    )
    _QT = True
except ImportError:                                # pragma: no cover
    _QT = False

from kenforma.ui.icon_ink import (
    DEAD_FILL, DEAD_FILL_ALPHA, DISABLED_FILL, DISABLED_FILL_ALPHA,
    DISABLED_ICON_INK, ENABLED_ICON_INK, SURFACE,
)
from kenforma.ui.radial_menu_model import (
    DEAD_ZONE_PX,
    INNER_RADIUS_PX,
    OUTER_RADIUS_PX,
    REFUSE,
    TAKE,
    RadialGap,
    RadialItem,
    chosen,
    distance,
    fits_a_ring,
    hit_test,
    items_from,
    label_anchor,
    layout,
    layout_slots,
    ring_commit,
)

# ── Catppuccin Mocha, as everywhere else in this package ─────────────────────
_SURFACE  = SURFACE
_OVERLAY  = '#313244'
_TEXT     = '#cdd6f4'
_SUBTEXT  = '#6c7086'
_BLUE     = '#89b4fa'
_GREEN    = '#a6e3a1'
_RED      = '#f38ba8'

#: Padding around the ring, so the hovered segment's outline is not
#: clipped by the widget's own edge.
_MARGIN_PX = 12

#: A strip under the ring for the hovered item's reason. Outside the
#: ring rather than in it: the middle hole is 68 px across and a
#: sentence does not fit there, and text laid over the segments is text
#: on top of the thing it is explaining.
_CAPTION_PX = 24

#: Environment switch back to the QMenu path. See the module docstring.
_FLAG = 'KENFORMA_RADIAL_MENU'


def radial_enabled() -> bool:
    """False when the environment asks for the old ``QMenu`` path.

    Read at call time rather than import time: a test that sets the
    variable should not have to care whether this module was imported
    before it ran.
    """
    return os.environ.get(_FLAG, '1').strip().lower() not in (
        '0', 'false', 'no', 'off')


def suits_a_ring(entries: Sequence) -> bool:
    """Whether this menu should be a ring at all, flag included."""
    return radial_enabled() and fits_a_ring(len(entries))


def segments_for(entries: Sequence) -> list:
    """Even :func:`layout`, or compass slots when a gap is present.

    A dense list keeps the spacing ``layout`` has always used. A list
    that carries :data:`RADIAL_GAP` is an N-slot compass: the gap is
    not a segment.
    """
    if any(isinstance(entry, RadialGap) for entry in entries):
        return layout_slots(entries)
    return layout(items_from(entries))


class RadialMenu(QWidget if _QT else object):
    """A ring of choices, centred on where it was opened.

    Signals
    -------
    hovered(object)   The item under the pointer, or None. For a status
                      bar: a disabled item explains itself as you sweep
                      past it, which is the whole reason it kept its
                      direction.
    """

    if _QT:
        hovered = pyqtSignal(object)

    def __init__(self, entries: Sequence, parent=None):
        if not _QT:                                # pragma: no cover
            raise ImportError('PyQt6 required')
        super().__init__(parent, Qt.WindowType.Popup
                         | Qt.WindowType.FramelessWindowHint
                         | Qt.WindowType.NoDropShadowWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, False)
        self.setMouseTracking(True)

        self._segments = segments_for(entries)
        self._hovered: Optional[int] = None
        self._chosen: Optional[RadialItem] = None
        self._pointer = (0.0, 0.0)
        self._refusal = ''
        self._loop: Optional['QEventLoop'] = None

        side = int((OUTER_RADIUS_PX + _MARGIN_PX) * 2)
        self.resize(side, side + _CAPTION_PX)

    # ── The gesture, without an event loop ────────────────────────────────────

    @property
    def segments(self) -> list:
        return list(self._segments)

    @property
    def hovered_index(self) -> Optional[int]:
        return self._hovered

    @property
    def centre(self) -> 'QPoint':
        """The ring's centre in this widget's own coordinates.

        Not the widget's centre: the caption strip hangs below the ring,
        so the height is larger than the width and halving it would put
        every direction out by a dozen pixels.
        """
        return QPoint(self.width() // 2, int(OUTER_RADIUS_PX + _MARGIN_PX))

    def open_at(self, global_pos) -> None:
        """Show the ring centred on a point in screen coordinates.

        Centred *on the cursor*, not beside it, because the direction to
        every item is measured from where the hand already is. That is
        also why the dead zone exists: a ring under the cursor is a ring
        you can open by accident.
        """
        centre = QPoint(int(global_pos.x()), int(global_pos.y()))
        self.move(centre - self.centre)
        self._hovered = None
        self._chosen = None
        self.show()
        self.setFocus(Qt.FocusReason.PopupFocusReason)
        self.grabMouse()
        # The hold already completed. The direction is from that point,
        # read before the first paint so a flick in this frame counts.
        try:
            from PyQt6.QtGui import QCursor
            cursor = QCursor.pos()
            self.point_at(float(cursor.x() - centre.x()),
                          float(cursor.y() - centre.y()))
        except (AttributeError, RuntimeError):             # pragma: no cover
            pass

    @property
    def refusal(self) -> str:
        """Why the last release took nothing, or ''."""
        return self._refusal

    def point_at(self, dx: float, dy: float) -> Optional[int]:
        """Put the pointer at an offset from the centre. Returns the hover.

        A compass hole uses the inner radius, so the centre and the dead
        wedge do not hover. A disabled slot still hovers: it keeps its
        direction and says why.
        """
        self._pointer = (float(dx), float(dy))
        zone = self._commit_radius()
        index = hit_test(self._segments, dx, dy, dead_zone=zone)
        if index != self._hovered:
            self._hovered = index
            item = self._segments[index].item if index is not None else None
            try:
                self.hovered.emit(item)
            except RuntimeError:                   # pragma: no cover
                pass                               # emitted during teardown
            self.update()
        return index

    def _commit_radius(self) -> float:
        """A sketch compass commits past the inner radius.

        The six-item ring keeps the smaller dead zone it has always used.
        """
        if any(segment.dead for segment in self._segments):
            return INNER_RADIUS_PX
        return DEAD_ZONE_PX

    def commit(self, dx: Optional[float] = None,
               dy: Optional[float] = None) -> Optional[RadialItem]:
        """Take what the pointer is on, close, and return it.

        With no offset it takes the last :meth:`point_at`. A disabled
        slot returns None and remembers its reason. A dead wedge and a
        centre release return None with no reason. A compass commit
        has to pass the inner radius, and it does not fall through to
        a neighbour.
        """
        if dx is None or dy is None:
            dx, dy = self._pointer
        self._refusal = ''
        if any(segment.dead for segment in self._segments):
            action, item, reason = ring_commit(
                self._segments, dx, dy, inner=self._commit_radius())
            if action == REFUSE:
                self._refusal = reason
                self._chosen = None
            elif action == TAKE:
                self._chosen = item
            else:
                self._chosen = None
            self._close()
            return self._chosen
        if distance(dx, dy) <= DEAD_ZONE_PX:
            item = None
        else:
            item = chosen(self._segments, dx, dy)
        self._chosen = item
        self._close()
        return item

    def dismiss(self) -> None:
        """Close, taking nothing."""
        self._chosen = None
        self._close()

    @property
    def chosen_item(self) -> Optional[RadialItem]:
        """What the last interaction took, or None."""
        return self._chosen

    def _close(self) -> None:
        try:
            self.releaseMouse()
        except RuntimeError:                       # pragma: no cover
            pass
        self.hide()
        if self._loop is not None:
            self._loop.quit()

    # ── The gesture, with one ─────────────────────────────────────────────────

    def exec_at(self, global_pos) -> Optional[RadialItem]:
        """Open the ring and block until it is answered, like ``QMenu.exec``.

        The local event loop is what a real right-click uses. Tests drive
        :meth:`open_at` / :meth:`point_at` / :meth:`commit` instead,
        because a test that spins an event loop offscreen is a test that
        hangs when something is wrong rather than failing.
        """
        self.open_at(global_pos)
        self._loop = QEventLoop()
        try:
            self._loop.exec()
        finally:
            self._loop = None
        return self._chosen

    # ── Input ─────────────────────────────────────────────────────────────────

    def _offset(self, pos) -> tuple:
        centre = self.centre
        return (pos.x() - centre.x(), pos.y() - centre.y())

    def mouseMoveEvent(self, event):
        self.point_at(*self._offset(event.pos()))
        event.accept()

    def mouseReleaseEvent(self, event):
        self.point_at(*self._offset(event.pos()))
        self.commit()
        event.accept()

    def mousePressEvent(self, event):
        # A press *outside* the ring dismisses, the way a popup should.
        # Inside, a click is the other half of the gesture — press-move-
        # release and press-then-click both have to work, because which
        # one a user does depends on how fast they are.
        dx, dy = self._offset(event.pos())
        if distance(dx, dy) > OUTER_RADIUS_PX + _MARGIN_PX:
            self.dismiss()
        else:
            self.point_at(dx, dy)
        event.accept()

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key.Key_Escape,):
            self.dismiss()
            event.accept()
            return
        super().keyPressEvent(event)

    def _paint_slot(self, painter, segment, x, y, colour, ink) -> None:
        """Toolbar glyph, then the short label under it."""
        glyph = str(getattr(segment.item, 'glyph', '') or '')
        if glyph:
            from kenforma.ui.primary_icons import icon_for
            pixmap = icon_for(glyph, 16, ink).pixmap(16, 16)
            painter.drawPixmap(int(x - 8), int(y - 18), pixmap)
        text = str(segment.item.short or segment.item.label)
        if segment.item.checked:
            text = '✓ ' + text
        painter.setPen(QPen(colour))
        painter.setFont(QFont('', 8))
        box = QRectF(x - 46, y - 1, 92, 16)
        painter.drawText(
            box, int(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop),
            text)

    # ── Painting ──────────────────────────────────────────────────────────────

    def paintEvent(self, event):                   # pragma: no cover - pixels
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        centre = self.centre
        cx, cy = float(centre.x()), float(centre.y())

        outer = QRectF(cx - OUTER_RADIUS_PX, cy - OUTER_RADIUS_PX,
                       OUTER_RADIUS_PX * 2, OUTER_RADIUS_PX * 2)
        inner = QRectF(cx - INNER_RADIUS_PX, cy - INNER_RADIUS_PX,
                       INNER_RADIUS_PX * 2, INNER_RADIUS_PX * 2)

        for segment in self._segments:
            path = QPainterPath()
            # Qt angles are counter-clockwise from 3 o'clock in
            # sixteenths of a degree; ours are clockwise from 12. One
            # conversion, here, where the drawing happens.
            start_qt = (90.0 - segment.start_deg - segment.span_deg)
            path.arcMoveTo(outer, start_qt)
            path.arcTo(outer, start_qt, segment.span_deg)
            path.arcTo(inner, start_qt + segment.span_deg, -segment.span_deg)
            path.closeSubpath()

            if segment.dead:
                # A step darker than the ring base. No glyph, no hover,
                # and no overlay stroke: that stroke was the highlight.
                fill = QColor(DEAD_FILL)
                fill.setAlpha(DEAD_FILL_ALPHA)
                painter.setBrush(QBrush(fill))
                painter.setPen(QPen(fill, 1.0))
                painter.drawPath(path)
                continue

            hovered = segment.index == self._hovered
            if not segment.item.enabled:
                fill = QColor(DISABLED_FILL)
            elif hovered:
                fill = QColor(_BLUE).darker(160)
            else:
                fill = QColor(_SURFACE)
            fill.setAlpha(DISABLED_FILL_ALPHA if not segment.item.enabled
                          else 238)
            painter.setBrush(QBrush(fill))
            painter.setPen(QPen(QColor(_OVERLAY), 1.0))
            painter.drawPath(path)

            if segment.item.enabled:
                colour = QColor(_TEXT) if not hovered else QColor(_BLUE)
                ink = ENABLED_ICON_INK
            else:
                colour = QColor(DISABLED_ICON_INK)
                ink = DISABLED_ICON_INK
            if segment.item.checked:
                colour = QColor(_GREEN)
            dx, dy = label_anchor(segment)
            self._paint_slot(painter, segment, cx + dx, cy + dy, colour, ink)

        # The hole: the dead zone made visible, with the hovered item's
        # tooltip in it so a disabled segment says why on the way past.
        hole = QColor(_SURFACE)
        hole.setAlpha(238)
        painter.setBrush(QBrush(hole))
        painter.setPen(QPen(QColor(_OVERLAY), 1.0))
        painter.drawEllipse(QRectF(cx - DEAD_ZONE_PX, cy - DEAD_ZONE_PX,
                                   DEAD_ZONE_PX * 2, DEAD_ZONE_PX * 2))

        note = ''
        if self._hovered is not None:
            item = self._segments[self._hovered].item
            note = item.tooltip if not item.enabled else ''
        painter.setPen(QPen(QColor(_RED if note else _SUBTEXT)))
        painter.setFont(QFont('', 7))
        painter.drawText(
            QRectF(0.0, cy + OUTER_RADIUS_PX + _MARGIN_PX,
                   float(self.width()), float(_CAPTION_PX)),
            int(Qt.AlignmentFlag.AlignCenter), note)
        painter.end()


#: The reason from the last :func:`popup`, or ''. Tests replace ``popup``
#: and leave this empty, which is a release that took nothing.
_LAST_REFUSAL = ''


def last_refusal() -> str:
    """Why the last :func:`popup` took nothing, or ''."""
    return _LAST_REFUSAL


def open_ring(entries: Sequence, global_pos, parent=None) -> tuple:
    """``(item or None, refusal)``. A disabled slot's refusal is its reason."""
    global _LAST_REFUSAL
    if not suits_a_ring(entries):
        _LAST_REFUSAL = ''
        return None, ''
    menu = RadialMenu(entries, parent)
    try:
        item = menu.exec_at(global_pos)
        _LAST_REFUSAL = menu.refusal
        return item, menu.refusal
    finally:
        menu.deleteLater()


def popup(entries: Sequence, global_pos, parent=None) -> Optional[RadialItem]:
    """Open a ring at ``global_pos`` and return what was taken, or None.

    The one-liner a consumer wants. Returns None without showing
    anything when the entry list is not ring-shaped — a caller that
    might have nine entries should ask :func:`suits_a_ring` first and
    keep its ``QMenu`` for that case, rather than discovering it here.
    """
    item, _reason = open_ring(entries, global_pos, parent)
    return item


__all__ = ['RadialMenu', 'RadialItem', 'open_ring', 'popup', 'radial_enabled',
           'segments_for', 'suits_a_ring']
