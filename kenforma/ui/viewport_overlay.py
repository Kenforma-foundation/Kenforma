"""
kenforma.ui.viewport_overlay
============================
A small Qt layer over the 3D view. Tools live here, not in ``ui/gl``.

The ViewCube is the first tool. The axis triad is not a tool on this
layer. It is a sibling, parented above the 3D stack, and it stays out
of the mask: a rectangle in the mask receives the press here, and an
ignored press goes to this overlay's parent rather than to the view
underneath. Pixels that are not a tool are not part of the layer, so
orbit, pick, and the right-button menu keep the rest of the view.

This layer does not route keys. Numpad views and Hold-M go through
:class:`kenforma.ui.viewport_keys.ViewportKeyFilter`.
"""

from __future__ import annotations

try:
    from PyQt6.QtCore import QPoint, QRect, Qt
    from PyQt6.QtGui import QRegion
    from PyQt6.QtWidgets import QWidget
except ImportError:
    raise ImportError("PyQt6 required — pip install PyQt6")


class _Placed:
    def __init__(self, widget, anchor, width, height, margin, x, y):
        self.widget = widget
        self.anchor = anchor
        self.width = int(width)
        self.height = int(height)
        self.margin = int(margin)
        self.x = x
        self.y = y


class ViewportOverlay(QWidget):
    """Transparent tool layer over the 3D stack.

    Geometry matches the stack. The mask is the union of the tool
    rectangles, so a click outside a tool is not this widget's event.
    """

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName('viewportOverlay')
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_AlwaysStackOnTop, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAutoFillBackground(False)
        self._tools: list[_Placed] = []

    def add_tool(self, widget, *, anchor='top-right',
                 width=128, height=128, margin=12):
        """Parent ``widget`` and keep it in ``anchor``.

        ``anchor`` is ``top-right``, ``top-left``, ``bottom-right``,
        ``bottom-left``, or ``free``. A free tool stays where
        :meth:`place_tool` put it.
        """
        widget.setParent(self)
        widget.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        placed = self._find(widget)
        if placed is None:
            placed = _Placed(widget, anchor, width, height, margin, None, None)
            self._tools.append(placed)
        else:
            placed.anchor = anchor
            placed.width = int(width)
            placed.height = int(height)
            placed.margin = int(margin)
        self._layout_tools()
        return widget

    def place_tool(self, widget, x, y, width, height):
        """Move ``widget`` to overlay-local pixels.

        The mask includes the new rectangle and nothing else new.
        The axis triad does not call this. A paint-only corner inside
        the mask would take presses away from the view underneath.
        """
        widget.setParent(self)
        widget.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        placed = self._find(widget)
        if placed is None:
            placed = _Placed(widget, 'free', width, height, 0, int(x), int(y))
            self._tools.append(placed)
        else:
            placed.anchor = 'free'
            placed.x = int(x)
            placed.y = int(y)
            placed.width = int(width)
            placed.height = int(height)
        self._layout_tools()
        return widget

    def tool(self, object_name: str):
        """The tool whose ``objectName`` is ``object_name``, or None."""
        for placed in self._tools:
            if placed.widget.objectName() == object_name:
                return placed.widget
        return None

    def claims(self, x: float, y: float) -> bool:
        """True when overlay-local ``(x, y)`` lands on a tool."""
        point = QPoint(int(x), int(y))
        for placed in self._tools:
            if placed.widget.geometry().contains(point):
                return True
        return False

    def place_over(self, host) -> None:
        """Cover ``host`` in this overlay's parent coordinates."""
        parent = self.parentWidget()
        if host is None or parent is None:
            return
        try:
            origin = host.mapTo(parent, QPoint(0, 0))
            width = int(host.width())
            height = int(host.height())
        except (AttributeError, RuntimeError, TypeError, ValueError):
            return
        if width < 8 or height < 8:
            self.hide()
            return
        self.setGeometry(int(origin.x()), int(origin.y()), width, height)
        self._layout_tools()

    def mousePressEvent(self, event):
        """A press that missed every tool is not ours.

        Masked-out pixels should not arrive. Ignore them if they do,
        so the view underneath keeps the click. No key handling.
        """
        try:
            x = float(event.position().x())
            y = float(event.position().y())
        except (AttributeError, RuntimeError, TypeError, ValueError):
            event.ignore()
            return
        if not self.claims(x, y):
            event.ignore()
            return
        super().mousePressEvent(event)

    def _find(self, widget):
        for placed in self._tools:
            if placed.widget is widget:
                return placed
        return None

    def _layout_tools(self) -> None:
        width = int(self.width())
        height = int(self.height())
        if width < 8 or height < 8:
            self.hide()
            return
        region = QRegion()
        for placed in self._tools:
            rect = self._rect_for(placed, width, height)
            placed.widget.setGeometry(rect)
            placed.widget.show()
            region = region.united(QRegion(rect))
        if region.isEmpty():
            self.clearMask()
            self.hide()
            return
        self.setMask(region)
        self.show()
        self.raise_()

    def _rect_for(self, placed, width, height) -> QRect:
        side_w = min(placed.width, max(0, width - placed.margin))
        side_h = min(placed.height, max(0, height - placed.margin))
        if placed.anchor == 'free' and placed.x is not None:
            return QRect(int(placed.x), int(placed.y), side_w, side_h)
        margin = placed.margin
        if placed.anchor == 'top-left':
            x, y = margin, margin
        elif placed.anchor == 'bottom-left':
            x, y = margin, max(0, height - side_h - margin)
        elif placed.anchor == 'bottom-right':
            x = max(0, width - side_w - margin)
            y = max(0, height - side_h - margin)
        else:
            x = max(0, width - side_w - margin)
            y = min(margin, max(0, height - side_h))
        return QRect(int(x), int(y), int(side_w), int(side_h))
