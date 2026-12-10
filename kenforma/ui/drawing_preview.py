"""
kenforma.ui.drawing_preview
===========================
DrawingPreviewPanel — the rendered sheet, on screen.

Until now, ``F5`` on a ``.kendraw`` ran the file but the sheet itself
was only visible by exporting it to disk and opening it in something
else. This shows it in the app.

Layout
------
┌──────────────────────────────────────────────────────────┐
│ Drawing preview · bracket.kendraw · 3 annotations skipped│ ← header
│ [Fit]  [1:1]                                    120%     │ ← controls
├──────────────────────────────────────────────────────────┤
│                                                          │
│                  the rendered sheet                      │ ← QGraphicsView
│              wheel to zoom, drag to pan                  │
│                                                          │
└──────────────────────────────────────────────────────────┘

The header always states the skip count, because a drawing whose
annotations did not all draw still renders — and a sheet that looks
finished but is missing three dimensions is the one thing this panel
must not let happen quietly. The reasons go to the error panel; the
count goes here, where the sheet is.

Qt SVG support
--------------
``PyQt6.QtSvgWidgets`` ships in the standard PyQt6 wheel, so no extra
dependency is needed. The import is still guarded: a distribution that
splits it out should produce a panel that explains itself rather than
an application that will not start.

All of the non-Qt work — where a render goes, splitting skips from
other warnings, counting them — lives in
``kenforma.ui.drawing_preview_controller``.

Moving a view (U1 item 6)
-------------------------
With **Move views** on, dragging a view writes its new position into the
``.kendraw`` — the panel does no moving of its own. It emits
``view_moved(index, x_mm, y_mm)`` and waits; what comes back is the
re-rendered sheet of the edited file. The ghost rectangle shown during
the drag is the only thing this panel draws that is not the render, and
it is gone before the signal goes out.

The mode is a toggle rather than a modifier because the same drag pans
the sheet, and a pan that silently rewrote somebody's source would be
the worst possible surprise.

Signals
-------
status_message(str)          Text for the status bar.
view_moved(int, float, float) A view was dragged: index, x mm, y mm.
"""

from __future__ import annotations

import logging

from pathlib import Path
from typing import Optional

try:
    from PyQt6.QtWidgets import (
        QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
        QGraphicsScene, QGraphicsView, QGraphicsRectItem,
        QGraphicsLineItem, QSizePolicy,
    )
    from PyQt6.QtCore import (
        Qt, QThread, pyqtSignal, QByteArray, QLineF, QRectF,
    )
    from PyQt6.QtGui import QColor, QPainter, QPen, QBrush
    _QT = True
except ImportError:                                # pragma: no cover
    _QT = False

try:
    from PyQt6.QtSvgWidgets import QGraphicsSvgItem
    from PyQt6.QtSvg import QSvgRenderer
    _SVG = True
except ImportError:                                # pragma: no cover
    _SVG = False

from kenforma.ui.drawing_preview_controller import (
    SHEET_ACTUAL_SIZE, SHEET_COPY_SNIPPET, SHEET_DRAG_DIMENSION, SHEET_FIT,
    SHEET_MOVE_VIEWS, SHEET_ZOOM_VIEW,
    DrawingRenderResult, render_drawing, sheet_menu_entries, skip_summary,
)
from kenforma.ui.dimension_drag import dimension_at, dimension_boxes
from kenforma.ui.view_drag import (
    MIN_DRAG_MM, item_from_sheet, item_rect, sheet_from_item, view_at,
    view_boxes,
)

_log = logging.getLogger(__name__)

#: The 1:1 button. 1 mm on the sheet is 1 mm on the glass, from the
#: screen's physical size (see :func:`screen_dots_per_inch`).
ONE_TO_ONE_TOOLTIP = (
    'Actual size: 1 mm on the sheet equals 1 mm on screen'
)


def screen_dots_per_inch(screen) -> float:
    """Dots per inch from pixel geometry and ``physicalSize``.

    ``logicalDotsPerInch`` is a scale factor. macOS and Windows report
    72 or 96 there while the panel is something else, so a 1:1 built
    from it is not 1 mm on the sheet to 1 mm on the screen. When the
    platform reports no physical size (a virtual offscreen screen),
    fall back to the logical DPI, then to 96.
    """
    if screen is None:
        return 96.0
    size = screen.physicalSize()
    geo = screen.geometry()
    samples = []
    width_mm = float(size.width()) if size is not None else 0.0
    height_mm = float(size.height()) if size is not None else 0.0
    px_w = float(geo.width()) if geo is not None else 0.0
    px_h = float(geo.height()) if geo is not None else 0.0
    if width_mm > 1.0 and px_w > 1.0:
        samples.append(px_w / (width_mm / 25.4))
    if height_mm > 1.0 and px_h > 1.0:
        samples.append(px_h / (height_mm / 25.4))
    if samples:
        return sum(samples) / len(samples)
    logical = float(screen.logicalDotsPerInch() or 0.0)
    if logical > 1.0:
        return logical
    return 96.0


# ── Catppuccin Mocha palette (matches the other panels) ───────────────────────
_BG      = '#11111b'
_SURFACE = '#1e1e2e'
_MANTLE  = '#181825'
_OVERLAY = '#313244'
_TEXT    = '#cdd6f4'
_SUBTEXT = '#6c7086'
_YELLOW  = '#f9e2af'
_RED     = '#f38ba8'

#: Wheel zoom step and the range the view clamps to.
_ZOOM_STEP = 1.15
_MIN_SCALE = 0.05
_MAX_SCALE = 20.0

#: Shown when Qt's SVG module is missing.
_NO_SVG_MESSAGE = (
    'Drawing preview needs PyQt6.QtSvgWidgets, which is not available in '
    'this Python environment.\n\n'
    'It ships with the standard PyQt6 wheel:\n'
    '    pip install --upgrade PyQt6\n\n'
    'Export → SVG… still works without it.'
)


class _DrawingRenderWorker(QThread if _QT else object):
    """Renders one ``.kendraw`` to a scratch SVG off the GUI thread.

    The main window no longer starts this worker. ``schedule_preview_rebuild``
    calls ``render_drawing`` on the rebuild scheduler's thread. This class
    stays because ``tests/test_drawing_preview.py`` drives the shared
    render cache through it, and ``tests/test_ui_thread_bodies.py`` audits
    the ``run`` guard.

    Same one-shot pattern as the other workers in this package: the
    constructor takes everything it needs, ``run`` emits once. Rendering
    executes the author's drawing and, for an orthographic view, an HLR
    projection — seconds on a real part, which is far too long to hold
    the event loop.
    """

    if _QT:
        result_ready = pyqtSignal(object)      # DrawingRenderResult

    def __init__(self, kendraw_path: str, drawing=None, parent=None):
        super().__init__(parent)
        self._path = kendraw_path
        # The Drawing the run already built (RunResult.drawing). When
        # present the file is not executed a second time; see
        # render_drawing's `drawing` argument.
        self._drawing = drawing

    def run(self):                             # pragma: no cover - thread body
        """Render, and come back with a result whatever happens.

        The comment that used to sit here said an exception escaping a
        ``QThread``'s ``run()`` "kills the thread silently". **It does
        not — PyQt calls ``qFatal`` and the process aborts.** Measured
        while fixing the same hole in ``suggest_dimensions_panel`` (#309):
        exit code 134, SIGABRT. The guard was already here and was
        already right; only the reason for it was wrong, which is the
        sort of comment that gets a guard removed as redundant.

        ``BaseException`` rather than ``Exception``, for that reason: a
        ``SystemExit`` raised somewhere down in a drawing's own code is
        not a reason to take the window with it, and in a thread body
        the alternative to catching everything is aborting on
        everything. ``render_drawing`` already returns its own errors,
        so this catches bugs rather than the expected failures.
        """
        try:
            result = render_drawing(self._path, drawing=self._drawing)
        except BaseException as exc:               # noqa: BLE001
            result = DrawingRenderResult(
                ok=False, error=f'{type(exc).__name__}: {exc}')
        self.result_ready.emit(result)


class DrawingView(QGraphicsView if _QT else object):
    """A pannable, zoomable canvas for one sheet.

    Drag pans (Qt's hand-drag mode); the wheel zooms about the cursor
    rather than the view centre, which is what makes reading a title
    block on a B-size sheet bearable.
    """

    if _QT:
        #: index, x mm, y mm — the view's new centre on the sheet.
        view_moved = pyqtSignal(int, float, float)
        #: index, model mm — the value a dragged dimension now asks for.
        #: Model millimetres, not sheet: what a dimension prints is a
        #: property of the part, and the view's scale is undone here so
        #: that nothing downstream has to know there was one.
        dimension_resized = pyqtSignal(int, float)
        #: One line for the status bar while a drag is in progress.
        drag_message = pyqtSignal(str)
        #: Right-click, in screen coordinates. The panel builds the ring.
        menu_requested = pyqtSignal(object)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setRenderHints(QPainter.RenderHint.Antialiasing
                            | QPainter.RenderHint.SmoothPixmapTransform)
        self.setDragMode(QGraphicsView.DragMode.ScrollHandDrag)
        self.setTransformationAnchor(
            QGraphicsView.ViewportAnchor.AnchorUnderMouse)
        self.setResizeAnchor(QGraphicsView.ViewportAnchor.AnchorViewCenter)
        self.setBackgroundBrush(QColor(_BG))
        self.setFrameShape(QGraphicsView.Shape.NoFrame)
        # Scrollbars steal a strip of the canvas after fitInView and
        # the sheet then hangs a few pixels past the edge. Panning is
        # the hand drag, which scrolls with the bars hidden.
        self.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff)

        self._move_mode = False
        # False while resize should fit the sheet. A wheel zoom, a pan,
        # 1:1, or zoom-to-view sets it so a later resize leaves that
        # frame alone. Fit clears it.
        self._user_framed = False
        self._fitting = False
        self._scroll_at_press = None
        self._boxes: list = []
        self._dimensions: list = []
        self._item_size = (0.0, 0.0)
        self._sheet_size_mm = (0.0, 0.0)
        self._grabbed = None            # the ViewBox under the press
        self._grabbed_dim = None        # the DimensionBox under the press
        self._ghost = None              # QGraphicsItem shown while dragging
        self._press_scene = None

    # ── Moving a view ─────────────────────────────────────────────────────────

    @property
    def move_mode(self) -> bool:
        return self._move_mode

    def set_move_mode(self, on: bool) -> None:
        """Turn the drag-a-view gesture on, and panning off with it."""
        self._move_mode = bool(on)
        self.setDragMode(QGraphicsView.DragMode.NoDrag if self._move_mode
                         else QGraphicsView.DragMode.ScrollHandDrag)
        self.setCursor(Qt.CursorShape.OpenHandCursor if self._move_mode
                       else Qt.CursorShape.ArrowCursor)
        self._end_drag()

    def set_sheet(self, boxes, item_size, sheet_size_mm,
                  dimensions=()) -> None:
        """What is on the sheet and how big it is, in both coordinates."""
        self._boxes = list(boxes or [])
        self._dimensions = list(dimensions or [])
        self._item_size = tuple(float(v) for v in item_size)
        self._sheet_size_mm = tuple(float(v) for v in sheet_size_mm)
        self._end_drag()

    @property
    def movable_views(self) -> int:
        """How many views a drag could pick up. 0 disables the gesture."""
        return len(self._boxes)

    @property
    def resizable_dimensions(self) -> int:
        """How many dimensions a drag could pick up."""
        return len(self._dimensions)

    def _sheet_mm(self, scene_point) -> tuple:
        """A scene point as sheet millimetres.

        The SVG item sits at the scene origin and is never moved, so
        scene coordinates are the item's own.
        """
        return sheet_from_item((scene_point.x(), scene_point.y()),
                               self._item_size, self._sheet_size_mm)

    def _end_drag(self) -> None:
        if self._ghost is not None and self.scene() is not None:
            self.scene().removeItem(self._ghost)
        self._ghost = None
        self._grabbed = None
        self._grabbed_dim = None
        self._press_scene = None

    def _ghost_pen(self):
        pen = QPen(QColor(_YELLOW))
        pen.setCosmetic(True)
        pen.setStyle(Qt.PenStyle.DashLine)
        return pen

    def contextMenuEvent(self, event):
        """Right-click opens the wheel menu, at the cursor.

        Andrew's answer of 2026-09-08 for the whole UI: a ring rather
        than a list. The panel builds it — it knows whether there is a
        sheet and whether Move views can do anything — so this only
        says where.
        """
        self._context_scene_pos = self.mapToScene(event.pos())
        self.menu_requested.emit(event.globalPos())
        event.accept()

    def mousePressEvent(self, event):
        self._scroll_at_press = (
            self.horizontalScrollBar().value(),
            self.verticalScrollBar().value(),
        )
        if not self._move_mode or event.button() != Qt.MouseButton.LeftButton \
                or not (self._boxes or self._dimensions):
            super().mousePressEvent(event)
            return

        scene_point = self.mapToScene(event.pos())
        sheet = self._sheet_mm(scene_point)

        # A dimension first, then a view. The two targets overlap wherever
        # a dimension is drawn across the geometry it measures, and the
        # dimension is the tighter of the two — a press within three
        # millimetres of a line the user can see was aimed at that line,
        # while a view's footprint is a whole region. Trying the view
        # first would make dimensions inside one unreachable.
        dim = dimension_at(self._dimensions, *sheet)
        if dim is not None:
            self._start_dimension_drag(dim, scene_point)
            event.accept()
            return

        box = view_at(self._boxes, *sheet)
        if box is None:
            self.drag_message.emit(
                'Nothing there — press on a view to move it, or on a '
                'dimension to change it.')
            super().mousePressEvent(event)
            return

        self._grabbed = box
        self._press_scene = scene_point
        x, y, w, h = item_rect(box, self._item_size, self._sheet_size_mm)
        ghost = QGraphicsRectItem(QRectF(x, y, w, h))
        ghost.setPen(self._ghost_pen())
        ghost.setBrush(QBrush(Qt.BrushStyle.NoBrush))
        ghost.setZValue(1000)
        self.scene().addItem(ghost)
        self._ghost = ghost
        self.setCursor(Qt.CursorShape.ClosedHandCursor)
        self.drag_message.emit(f'Moving the {box.label} view.')
        event.accept()

    def _start_dimension_drag(self, dim, scene_point) -> None:
        """Pick a dimension up, and show the line that will move.

        The ghost is the dimension's own line rather than a box: what
        the drag changes is a length, and a rectangle would say it
        changes a region.
        """
        self._grabbed_dim = dim
        self._press_scene = scene_point
        (a, b) = dim.dim_line()
        ax, ay = item_from_sheet(a, self._item_size, self._sheet_size_mm)
        bx, by = item_from_sheet(b, self._item_size, self._sheet_size_mm)
        ghost = QGraphicsLineItem(QLineF(ax, ay, bx, by))
        ghost.setPen(self._ghost_pen())
        ghost.setZValue(1000)
        self.scene().addItem(ghost)
        self._ghost = ghost
        self.setCursor(Qt.CursorShape.SizeHorCursor)
        self.drag_message.emit(
            f'Changing {dim.label} — drag along it to resize the part.')

    def mouseMoveEvent(self, event):
        if self._ghost is None:
            super().mouseMoveEvent(event)
            return
        delta = self.mapToScene(event.pos()) - self._press_scene
        if self._grabbed_dim is not None:
            # Only the component along the dimension, because only that
            # component is going to change anything: the ghost has to
            # show what the drop will do, not where the mouse went.
            ux, uy = self._grabbed_dim.direction
            along = delta.x() * ux - delta.y() * uy    # item Y is down
            self._ghost.setPos(along * ux, -along * uy)
        else:
            self._ghost.setPos(delta)
        event.accept()

    def mouseReleaseEvent(self, event):
        if self._ghost is None:
            super().mouseReleaseEvent(event)
            before = self._scroll_at_press
            if before is not None:
                now = (
                    self.horizontalScrollBar().value(),
                    self.verticalScrollBar().value(),
                )
                if now != before:
                    # A hand-drag that actually moved the sheet. Later
                    # resizes must not throw that pan away.
                    self._user_framed = True
            return

        box, dim, press = self._grabbed, self._grabbed_dim, self._press_scene
        scene_point = self.mapToScene(event.pos())
        self._end_drag()
        self.setCursor(Qt.CursorShape.OpenHandCursor)
        event.accept()

        x0, y0 = self._sheet_mm(press)
        x1, y1 = self._sheet_mm(scene_point)
        if abs(x1 - x0) < MIN_DRAG_MM and abs(y1 - y0) < MIN_DRAG_MM:
            # A click that wobbled. Rewriting somebody's source by a
            # fifth of a millimetre is worse than a drag that did not
            # take, so this one does not take.
            self.drag_message.emit(
                f'{dim.label} is unchanged.' if dim is not None
                else f'The {box.label} view stayed where it was.')
            return

        if dim is not None:
            self.dimension_resized.emit(dim.index,
                                        dim.resized_to(x1 - x0, y1 - y0))
            return

        cx, cy = box.centre
        self.view_moved.emit(box.index, cx + (x1 - x0), cy + (y1 - y0))

    def wheelEvent(self, event):
        """Zoom on the wheel, clamped so the sheet cannot be lost."""
        delta = event.angleDelta().y()
        if not delta:
            return
        factor = _ZOOM_STEP if delta > 0 else 1.0 / _ZOOM_STEP
        current = self.transform().m11()
        target = current * factor
        if target < _MIN_SCALE or target > _MAX_SCALE:
            return
        self._user_framed = True
        self.scale(factor, factor)
        # Fit, 1:1 and zoom-to-view refresh the panel's percent label;
        # the wheel is the same zoom and refreshes it too.
        refresh = getattr(self.parent(), '_refresh_zoom_label', None)
        if callable(refresh):
            refresh()

    def one_to_one_scale(self) -> float:
        """Scale at which 1 mm on the sheet is 1 mm on the screen.

        ``QSvgRenderer`` turns ``width="…mm"`` into pixels at 90 dpi.
        The screen's physical size (pixels across ``physicalSize``)
        undoes that, so the sheet measures true on the glass.
        ``screen_dots_per_inch`` falls back when the platform reports
        no physical size. A sheet whose size was never given (a
        unit-pixel SVG) stays at scale 1, one SVG pixel to one screen
        pixel.
        """
        sw = float(self._sheet_size_mm[0] or 0.0)
        iw = float(self._item_size[0] or 0.0)
        if sw <= 0.0 or iw <= 0.0:
            return 1.0
        screen = self.screen()
        if screen is None:
            from PyQt6.QtWidgets import QApplication
            app = QApplication.instance()
            screen = app.primaryScreen() if app is not None else None
        return (screen_dots_per_inch(screen) / 25.4) * sw / iw

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if self._user_framed or self._fitting:
            return
        panel = self.parent()
        fit = getattr(panel, '_fit_sheet', None)
        if callable(fit):
            fit()

    def showEvent(self, event):
        super().showEvent(event)
        if self._user_framed or self._fitting:
            return
        panel = self.parent()
        fit = getattr(panel, '_fit_sheet', None)
        if callable(fit):
            fit()

    @property
    def zoom_percent(self) -> int:
        base = self.one_to_one_scale() or 1.0
        return int(round(self.transform().m11() / base * 100))


class DrawingPreviewPanel(QWidget if _QT else object):
    """The rendered sheet, with its skip count stated."""

    if _QT:
        status_message = pyqtSignal(str)
        #: A strip or sheet-menu verb the window should run, by command id
        #: or sheet-menu key.
        verb_requested = pyqtSignal(str)
        #: A view was dragged: its index, and its new sheet mm.
        view_moved = pyqtSignal(int, float, float)
        #: A dimension was dragged: its index, and the model mm it now
        #: asks for. U1 item 3.
        dimension_resized = pyqtSignal(int, float)

    def __init__(self, parent=None):
        if not _QT:                                # pragma: no cover
            raise ImportError("PyQt6 required")
        super().__init__(parent)
        self._result = None
        self._path: Optional[Path] = None
        self._item = None
        self._active_group = 'layout'
        self._verb_mru: tuple = ()
        self._menu_target = None
        self._menu_index = None
        self._group_buttons: dict = {}
        self._extra_buttons: dict = {}
        self._drawing_hit_value = None
        self._setup_ui()
        self.clear()

    @property
    def _drawing_hit(self):
        """A hit stored on the preview, ahead of the sheet click.

        Assigning it recomputes verb greying, the same way
        ``window._drawing_hit`` does. ``_drawing_hit_refresh`` is the
        window's ``_note_drawing_hit_changed``, installed when the
        drawing strip is hooked.
        """
        return self._drawing_hit_value

    @_drawing_hit.setter
    def _drawing_hit(self, value):
        self._drawing_hit_value = value
        refresh = getattr(self, '_drawing_hit_refresh', None)
        if not callable(refresh):
            owner = self.window()
            if owner is not self:
                refresh = getattr(owner, '_note_drawing_hit_changed', None)
        if callable(refresh):
            refresh()

    # ── UI setup ──────────────────────────────────────────────────────────────

    def _setup_ui(self):
        self.setAutoFillBackground(True)
        from PyQt6.QtGui import QPalette
        pal = self.palette()
        pal.setColor(QPalette.ColorRole.Window, QColor(_BG))
        self.setPalette(pal)

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        self._header = QLabel('Drawing preview')
        self._header.setStyleSheet(f"""
            QLabel {{
                background: {_MANTLE}; color: {_SUBTEXT};
                font-family: 'JetBrains Mono', monospace; font-size: 10px;
                padding: 4px 8px; border-bottom: 1px solid {_OVERLAY};
            }}
        """)
        root.addWidget(self._header)

        controls = QWidget()
        controls_layout = QVBoxLayout(controls)
        controls_layout.setContentsMargins(6, 4, 6, 4)
        controls_layout.setSpacing(4)

        self._group_row = QHBoxLayout()
        self._group_row.setContentsMargins(0, 0, 0, 0)
        self._group_row.setSpacing(4)
        controls_layout.addLayout(self._group_row)

        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(6)
        self._verb_row = row
        self._fit_btn = QPushButton('Fit sheet')
        self._fit_btn.setToolTip('Fit the whole sheet in the window')
        self._fit_btn.clicked.connect(self.fit_to_window)
        self._one_to_one_btn = QPushButton('1:1')
        self._one_to_one_btn.setToolTip(ONE_TO_ONE_TOOLTIP)
        self._one_to_one_btn.clicked.connect(self.reset_zoom)
        self._move_btn = QPushButton('Edit sheet')
        self._move_btn.setCheckable(True)
        self._move_btn.setToolTip(
            'Drag a view to rewrite its position in the .kendraw, or a '
            'dimension to rewrite the constant behind it. Panning is off '
            'while this is on.')
        self._move_btn.toggled.connect(self.set_move_mode)
        self._cancel_btn = QPushButton('Cancel')
        self._cancel_btn.setToolTip('Stop the view update and keep the sheet')
        self._cancel_btn.clicked.connect(self.cancel_rebuild)
        self._cancel_btn.hide()
        self._cancel_btn.setEnabled(False)
        for button in (self._fit_btn, self._one_to_one_btn, self._move_btn,
                       self._cancel_btn):
            button.setStyleSheet(self._button_style())
        self._rebuilding = False
        self._stale_view_ids = set()
        self._previous_result = None
        self._more_btn = QPushButton('More…')
        self._more_btn.setStyleSheet(self._button_style())
        self._more_btn.clicked.connect(self._open_more)
        self._zoom_label = QLabel('')
        self._zoom_label.setStyleSheet(
            f'color: {_SUBTEXT}; font-size: 10px; padding: 0 4px;')
        controls_layout.addLayout(row)
        root.addWidget(controls)
        self._reload_strip()

        self._scene = QGraphicsScene(self)
        self._view = DrawingView(self)
        self._view.setScene(self._scene)
        self._view.view_moved.connect(self.view_moved)
        self._view.dimension_resized.connect(self.dimension_resized)
        self._view.drag_message.connect(self.status_message)
        self._view.menu_requested.connect(self._on_menu_requested)
        self._view.setSizePolicy(QSizePolicy.Policy.Expanding,
                                 QSizePolicy.Policy.Expanding)
        root.addWidget(self._view, 1)

        self._message = QLabel('')
        self._message.setWordWrap(True)
        self._message.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._message.setStyleSheet(
            f'color: {_SUBTEXT}; font-size: 11px; padding: 24px;')
        root.addWidget(self._message, 1)

    @staticmethod
    def _button_style() -> str:
        return f"""
            QPushButton {{
                background: {_OVERLAY}; color: {_TEXT};
                border: none; border-radius: 3px;
                padding: 3px 10px; font-size: 11px;
            }}
            QPushButton:hover:enabled {{ background: #45475a; }}
            QPushButton:checked {{ background: #89b4fa; color: #1e1e2e; }}
            QPushButton:disabled {{ color: {_SUBTEXT}; background: {_MANTLE}; }}
        """

    def set_verb_mru(self, keys) -> None:
        """Most-recent command ids. Least-used strip verbs move to More…."""
        self._verb_mru = tuple(keys or ())
        self._reload_strip()

    def _reload_strip(self) -> None:
        """Group tabs plus the active group's verbs. Empty groups stay hidden.

        Labels are always on the buttons. A group shows at most eight
        verbs, and at most ``12 - toolbar`` once the app toolbar is counted.
        """
        from kenforma.ui.drawing_buckets import (
            GROUP_LABELS, drawing_toolbar_count, merged_strip_verbs,
            verb_caption,
            rendered_groups, verbs_in_group, split_group,
        )

        verbs = merged_strip_verbs()
        groups = rendered_groups(verbs)
        if self._active_group not in groups and groups:
            self._active_group = groups[0]

        while self._group_row.count():
            item = self._group_row.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()
        self._group_buttons = {}
        for bucket in groups:
            button = QPushButton(verb_caption(GROUP_LABELS[bucket]))
            button.setCheckable(True)
            button.setChecked(bucket == self._active_group)
            button.setStyleSheet(self._button_style())
            button.clicked.connect(
                lambda _checked=False, name=bucket: self._select_group(name))
            self._group_row.addWidget(button)
            self._group_buttons[bucket] = button
        self._group_row.addStretch(1)

        while self._verb_row.count():
            self._verb_row.takeAt(0)
        for button in self._extra_buttons.values():
            button.hide()
            button.setParent(self)

        shown, more = [], []
        if self._active_group in groups:
            shown, more = split_group(
                verbs_in_group(verbs, self._active_group),
                toolbar_count=drawing_toolbar_count(),
                mru_ids=self._verb_mru,
            )
        builtin = {
            'drawing_preview:move': self._move_btn,
            'drawing_preview:fit': self._fit_btn,
            'drawing_preview:1to1': self._one_to_one_btn,
        }
        visible_ids = {verb.id for verb in shown}
        for verb in shown:
            button = builtin.get(verb.id)
            if button is None:
                button = self._extra_buttons.get(verb.id)
                if button is None:
                    button = QPushButton(verb_caption(verb.label))
                    button.setStyleSheet(self._button_style())
                    button.clicked.connect(
                        lambda _checked=False, key=verb.id:
                        self.verb_requested.emit(key))
                    self._extra_buttons[verb.id] = button
                button.setText(verb_caption(verb.label))
            else:
                button.setText(verb_caption(verb.label))
            button.show()
            self._verb_row.addWidget(button)
        for verb_id, button in builtin.items():
            if verb_id not in visible_ids:
                button.hide()
        self._more_verbs = more
        if more:
            self._more_btn.show()
            self._verb_row.addWidget(self._more_btn)
        else:
            self._more_btn.hide()
        cancel = getattr(self, '_cancel_btn', None)
        if cancel is not None:
            self._verb_row.addWidget(cancel)
        self._verb_row.addStretch(1)
        self._verb_row.addWidget(self._zoom_label)
        self._paint_availability()

    def set_availability_source(self, source) -> None:
        """``source()`` is verb id to ``True`` or a Refusal."""
        self._availability_source = source

    def set_availability(self, decisions) -> None:
        """Grey the verbs ``available()`` refused. Labels stay put."""
        self._availability = dict(decisions or {})
        self._paint_availability()

    def refresh_availability(self) -> None:
        source = getattr(self, '_availability_source', None)
        if not callable(source):
            self._paint_availability()
            return
        try:
            self._availability = dict(source() or {})
        except Exception:
            _log.exception('drawing availability source failed')
            self._availability = {}
        self._paint_availability()

    def _paint_availability(self) -> None:
        decisions = getattr(self, '_availability', None) or {}
        from kenforma.ui.drawing_context import (
            plain_tooltip, refusal_tooltip_body, _verb_for_id,
        )

        buttons = dict(getattr(self, '_extra_buttons', {}))
        if not decisions:
            for button in buttons.values():
                button.setEnabled(True)
                button.setToolTip('')
                button.setStatusTip('')
            return
        for verb_id, decision in decisions.items():
            button = buttons.get(verb_id)
            if button is None:
                continue
            ok = decision is True
            body = '' if ok else refusal_tooltip_body(
                _verb_for_id(verb_id), decision)
            button.setEnabled(ok)
            button.setToolTip(plain_tooltip(body))
            button.setStatusTip(body)

    def _select_group(self, name: str) -> None:
        self._active_group = name
        self._reload_strip()

    def _more_menu(self):
        """Overflow menu. Captions come from the plain verb label."""
        from PyQt6.QtWidgets import QMenu

        from kenforma.ui.drawing_buckets import verb_caption

        menu = QMenu(self)
        menu.setToolTipsVisible(True)
        decisions = getattr(self, '_availability', None) or {}
        from kenforma.ui.drawing_context import (
            plain_tooltip, refusal_tooltip_body,
        )
        for verb in getattr(self, '_more_verbs', ()):
            action = menu.addAction(verb_caption(verb.label))
            decision = decisions.get(verb.id, True)
            if decision is not True:
                action.setEnabled(False)
                action.setToolTip(plain_tooltip(
                    refusal_tooltip_body(verb, decision)))
            action.triggered.connect(
                lambda _checked=False, key=verb.id: self.verb_requested.emit(key))
        return menu

    def _open_more(self) -> None:
        self._more_menu().exec(
            self._more_btn.mapToGlobal(self._more_btn.rect().bottomLeft()))

    def visible_group_names(self) -> list[str]:
        return list(self._group_buttons)

    def visible_verb_labels(self) -> list[str]:
        labels = []
        for index in range(self._verb_row.count()):
            widget = self._verb_row.itemAt(index).widget()
            if widget is None or widget is self._more_btn or widget is self._zoom_label:
                continue
            # isHidden(), not isVisible(): a panel that has not been
            # shown yet still has every ancestor hidden, and isVisible()
            # would report an empty strip.
            if not widget.isHidden():
                labels.append(widget.text())
        return labels

    # ── Public API ────────────────────────────────────────────────────────────

    @property
    def svg_available(self) -> bool:
        """False when Qt's SVG module is missing from this install."""
        return _SVG

    @property
    def result(self):
        """The last ``DrawingRenderResult``, or None."""
        return self._result

    def _hit_target(self):
        """``(target, index)`` for the last right-click, or the sheet."""
        from kenforma.ui.dimension_drag import dimension_at
        from kenforma.ui.drawing_preview_controller import (
            SHEET_TARGET_DIMENSION, SHEET_TARGET_SHEET, SHEET_TARGET_VIEW,
        )
        from kenforma.ui.view_drag import view_at

        pos = getattr(self._view, '_context_scene_pos', None)
        if pos is None or self._item is None:
            return SHEET_TARGET_SHEET, None
        try:
            sheet = self._view._sheet_mm(pos)
        except (AttributeError, TypeError):
            _log.exception('sheet hit-test failed')
            return SHEET_TARGET_SHEET, None
        dim = dimension_at(self._view._dimensions, *sheet)
        if dim is not None:
            return SHEET_TARGET_DIMENSION, getattr(dim, 'index', None)
        box = view_at(self._view._boxes, *sheet)
        if box is not None:
            return SHEET_TARGET_VIEW, getattr(box, 'index', None)
        return SHEET_TARGET_SHEET, None

    def menu_entries(self) -> list:
        """What a right-click on this sheet offers, right now."""
        from kenforma.ui.drawing_preview_controller import SHEET_TARGET_SHEET

        target, index = self._hit_target()
        self._menu_target = target
        self._menu_index = index
        return sheet_menu_entries(
            has_sheet=self._item is not None,
            move_mode=self._view.move_mode,
            movable_views=self._view.movable_views,
            resizable_dimensions=self._view.resizable_dimensions,
            target=target or SHEET_TARGET_SHEET,
        )

    def choose(self, key: str) -> None:
        """Act on one entry key. The ring and any other caller share it."""
        if key in (SHEET_MOVE_VIEWS, SHEET_DRAG_DIMENSION):
            self.set_move_mode(not self.move_mode)
        elif key == SHEET_FIT:
            self.fit_to_window()
        elif key == SHEET_ACTUAL_SIZE:
            self.reset_zoom()
        elif key == SHEET_ZOOM_VIEW:
            self.zoom_to_view(self._menu_index)
        elif key == SHEET_COPY_SNIPPET:
            self._copy_dimension_snippet(self._menu_index)
        else:
            self.verb_requested.emit(key)

    def zoom_to_view(self, index) -> None:
        """Frame one view's footprint. No-op when the index is unknown."""
        from kenforma.ui.view_drag import item_rect

        if index is None or self._item is None:
            return
        for box in self._view._boxes:
            if getattr(box, 'index', None) != index:
                continue
            x, y, w, h = item_rect(
                box, self._view._item_size, self._view._sheet_size_mm)
            self._view._user_framed = True
            self._view.fitInView(
                QRectF(x, y, w, h), Qt.AspectRatioMode.KeepAspectRatio)
            self._refresh_zoom_label()
            return

    def _copy_dimension_snippet(self, index) -> None:
        from PyQt6.QtWidgets import QApplication

        text = ''
        for dim in self._view._dimensions:
            if getattr(dim, 'index', None) == index:
                text = str(getattr(dim, 'label', '') or '')
                break
        if not text:
            return
        clipboard = QApplication.clipboard()
        if clipboard is not None:
            clipboard.setText(text)
        self.status_message.emit('Copied dimension snippet')

    def _on_menu_requested(self, global_pos) -> None:
        """Refresh greying for the click, then drop the click when the menu closes.

        ``menu_requested`` fires after ``_context_scene_pos`` is set, so
        ``available(drawing, target)`` sees that hit. The position is
        only the menu's target: once the menu is gone the persistent
        selection (a face or a hole) is the hit again.
        """
        notify = getattr(self._view, '_before_menu', None)
        if callable(notify):
            try:
                notify()
            except Exception:
                _log.exception(
                    'drawing availability refresh before the context menu failed')
        try:
            self._open_ring(global_pos)
        finally:
            self._view._context_scene_pos = None
            if callable(notify):
                try:
                    notify()
                except Exception:
                    _log.exception(
                        'drawing availability refresh after the context menu failed')

    def _open_ring(self, global_pos) -> None:
        from kenforma.ui.radial_menu import popup, suits_a_ring

        entries = self.menu_entries()
        if not suits_a_ring(entries):
            return                     # the flag is off; nothing to fall to
        item = popup(entries, global_pos, self)
        if item is not None:
            self.choose(item.key)

    @property
    def move_mode(self) -> bool:
        return self._view.move_mode

    def set_move_mode(self, on: bool) -> None:
        """Turn the drag-on-the-sheet gestures on or off."""
        self._view.set_move_mode(on)
        if self._move_btn.isChecked() != bool(on):
            self._move_btn.setChecked(bool(on))
        if on and not (self._view.movable_views
                       or self._view.resizable_dimensions):
            self.status_message.emit(
                'Nothing on this sheet can be picked up — run the drawing '
                'again (F5) so the preview knows where things are.')

    def clear(self) -> None:
        """Empty the preview — no drawing open, or a failed run."""
        self._result = None
        self._path = None
        self._item = None
        self._view._user_framed = False
        self._view.set_sheet([], (0, 0), (0, 0))
        self._scene.clear()
        self._show_message('Run a .kendraw drawing (F5) to preview its sheet.')
        self._header.setText('Drawing preview')
        self._zoom_label.setText('')
        self._set_controls_enabled(False)

    def show_result(self, result, *, kendraw_path=None) -> None:
        """Display one render.

        A result that is ``ok`` shows its sheet even when annotations
        were skipped — the sheet is real, and the header says what is
        missing from it.
        """
        self._result = result
        self._path = Path(kendraw_path) if kendraw_path else None

        if result is None or not getattr(result, 'ok', False):
            self._scene.clear()
            self._item = None
            self._set_controls_enabled(False)
            self._show_message(
                getattr(result, 'error', '') or 'The drawing did not render.')
            self._update_header()
            return

        if not _SVG:
            self._show_message(_NO_SVG_MESSAGE)
            self._set_controls_enabled(False)
            self._update_header()
            return

        if not self._load_svg(result):
            self._update_header()
            return

        self._update_header()
        self.fit_to_window()
        summary = result.summary()
        name = self._path.name if self._path else 'drawing'
        self.status_message.emit(f'{name}: {summary}.')

    def _load_svg(self, result) -> bool:
        """Put the sheet in the scene. False if it could not be read."""
        data = getattr(result, 'svg_text', '') or ''
        if not data and getattr(result, 'path', None):
            try:
                data = Path(result.path).read_text(encoding='utf-8',
                                                   errors='replace')
            except OSError as exc:
                self._show_message(f'Could not read the rendered sheet: {exc}')
                self._set_controls_enabled(False)
                return False

        renderer = QSvgRenderer(QByteArray(data.encode('utf-8')), self)
        if not renderer.isValid():
            self._scene.clear()
            self._item = None
            self._set_controls_enabled(False)
            self._show_message(
                'The rendered sheet is not valid SVG, so it cannot be shown. '
                'Export → SVG… still writes the file.')
            return False

        self._scene.clear()
        item = QGraphicsSvgItem()
        item.setSharedRenderer(renderer)
        self._scene.addItem(item)
        self._scene.setSceneRect(item.boundingRect())
        self._item = item
        self._locate_views(result, item.boundingRect())
        self._show_canvas()
        self._set_controls_enabled(True)
        return True

    def _locate_views(self, result, rect) -> None:
        """Tell the canvas where each view sits, in both coordinates.

        The item's units are not millimetres: the SVG's width/height are
        in ``mm`` and QSvgRenderer converts them to pixels, so the ratio
        has to be measured from the item. Both sizes go to the canvas
        together for that reason — one without the other is a factor of
        3.78 waiting to happen.
        """
        drawing = getattr(result, 'drawing', None)
        sheet = getattr(drawing, 'sheet', None)
        if drawing is None or sheet is None:
            self._view.set_sheet([], (0, 0), (0, 0))
            return
        self._view.set_sheet(
            view_boxes(drawing),
            (rect.width(), rect.height()),
            (getattr(sheet, 'width_mm', 0.0), getattr(sheet, 'height_mm', 0.0)),
            dimension_boxes(drawing),
        )

    # ── Zoom ──────────────────────────────────────────────────────────────────

    def fit_to_window(self) -> None:
        """Scale so the whole sheet is visible, and keep it fitted.

        A later resize refits until the user zooms or pans. Calling Fit
        again resumes that.
        """
        self._view._user_framed = False
        self._fit_sheet()

    def _fit_sheet(self) -> None:
        """Fit, unless the user has framed the sheet or the view has no size.

        ``show_result`` runs before the stacked layout gives the canvas
        its real size. ``fitInView`` on that pre-layout viewport (about
        98×28 offscreen) stamps a B sheet down to a few dozen pixels,
        and ``AnchorViewCenter`` then keeps the stamp in the middle
        when the canvas grows. Fitting from the view's own resize, once
        the viewport is real, is what puts the sheet on the canvas.
        """
        if self._item is None or self._view._user_framed or self._view._fitting:
            return
        viewport = self._view.viewport()
        if viewport is None or viewport.width() < 2 or viewport.height() < 2:
            return
        self._view._fitting = True
        anchor = self._view.transformationAnchor()
        try:
            # AnchorUnderMouse makes fitInView's centerOn land under
            # the cursor, so a fit after 1:1 (scrolled) sits low.
            # Start from identity and center on the view.
            self._view.setTransformationAnchor(
                QGraphicsView.ViewportAnchor.AnchorViewCenter)
            rect = self._scene.sceneRect()
            view_rect = viewport.rect()
            self._view.resetTransform()
            if rect.width() > 0 and rect.height() > 0:
                # One pixel inside, so rounding cannot paint past the edge.
                factor = min(
                    max(view_rect.width() - 1, 1) / rect.width(),
                    max(view_rect.height() - 1, 1) / rect.height(),
                )
                if factor > 0:
                    self._view.scale(factor, factor)
            self._view.centerOn(rect.center())
        finally:
            self._view.setTransformationAnchor(anchor)
            self._view._fitting = False
        self._refresh_zoom_label()

    def reset_zoom(self) -> None:
        """Actual size: 1 mm on the sheet equals 1 mm on screen.

        Uses the screen's physical size, with a logical-DPI fallback.
        A resize does not undo it; Fit does.
        """
        if self._item is None:
            return
        self._view._user_framed = True
        scale = self._view.one_to_one_scale()
        self._view.resetTransform()
        if scale != 1.0:
            self._view.scale(scale, scale)
        self._refresh_zoom_label()

    def _refresh_zoom_label(self) -> None:
        self._zoom_label.setText(
            f'{self._view.zoom_percent}%' if self._item is not None else '')

    # ── Rendering helpers ─────────────────────────────────────────────────────

    def _show_message(self, text: str) -> None:
        self._message.setText(text)
        self._message.setVisible(True)
        self._view.setVisible(False)

    def _show_canvas(self) -> None:
        self._message.setVisible(False)
        self._view.setVisible(True)

    def _set_controls_enabled(self, on: bool) -> None:
        self._fit_btn.setEnabled(on)
        self._one_to_one_btn.setEnabled(on)

        # Edit sheet is enabled only when there is something to pick up.
        # A sheet whose views the preview cannot place — a render with no
        # Drawing behind it — would otherwise offer a gesture that does
        # nothing and say nothing about why. Either target counts: a
        # sheet laid out by standard_layout() has no view to move and may
        # still have a dimension to change.
        movable = bool(on and (self._view.movable_views
                               or self._view.resizable_dimensions))
        self._move_btn.setEnabled(movable)
        if not movable and self._move_btn.isChecked():
            self._move_btn.setChecked(False)

    def _rebuild_session(self):
        session = getattr(self, '_session', None)
        if session is None:
            from kenforma.drawing.rebuild_report import RebuildSession
            session = RebuildSession()
            self._session = session
        return session

    def _report_panel(self):
        panel = getattr(self.window(), '_rebuild_report_panel', None)
        if panel is not None:
            return panel
        return getattr(self, '_rebuild_report_panel', None)

    def begin_rebuild(self, view_ids) -> None:
        """Set the header to ``Updating views``.

        The header is the stale mark. View geometry is not dimmed; that
        is the backlog item ``dim stale drawing views``. The view ids
        are recorded and not painted. The panel status is cleared so a
        previous ``Rebuild cancelled`` does not sit under the next report.
        """
        from kenforma.drawing.rebuild_report import UPDATING_HEADER

        session = self._rebuild_session()
        session.begin(view_ids, session.generation + 1, sheet=self._result)
        self._previous_result = self._result
        self._rebuilding = True
        self._stale_view_ids = set(session.stale_views)
        self._header.setText(UPDATING_HEADER)
        panel = self._report_panel()
        if panel is not None and hasattr(panel, 'set_status'):
            panel.set_status('')
        self._cancel_btn.show()
        self._cancel_btn.setEnabled(True)

    def cancel_rebuild(self) -> None:
        """Restore the previous sheet and report ``Rebuild cancelled``.

        The panel status and the status bar are set before this returns.
        The worker is asked to stop and is not joined. Pins are not touched.
        """
        from kenforma.drawing.rebuild_report import CANCELLED_STATUS

        session = self._rebuild_session()
        session.cancel()
        panel = self._report_panel()
        if panel is not None and hasattr(panel, 'set_status'):
            panel.set_status(CANCELLED_STATUS)
        self._rebuilding = False
        self._stale_view_ids = set()
        self._cancel_btn.setEnabled(False)
        self._cancel_btn.hide()
        previous = self._previous_result
        path = self._path
        if previous is not None:
            self.show_result(previous, kendraw_path=path)
        else:
            self._update_header()
        # After show_result, so a preview summary does not replace it.
        bar = getattr(self.window(), '_statusbar', None)
        if bar is not None and hasattr(bar, 'show_message'):
            bar.show_message(CANCELLED_STATUS)
        hook = getattr(self, '_cancel_rebuild_hook', None)
        if callable(hook):
            hook()

    def finish_rebuild(self) -> None:
        """Clear the updating header. The sheet already on screen stays
        until the caller shows a new result.
        """
        from kenforma.drawing.rebuild_report import CANCELLED_STATUS

        session = self._rebuild_session()
        if session.status != CANCELLED_STATUS:
            session.apply(session.generation, session.report, self._result)
        self._rebuilding = False
        self._stale_view_ids = set()
        if getattr(self, '_cancel_btn', None) is not None:
            self._cancel_btn.setEnabled(False)
            self._cancel_btn.hide()
        self._update_header()

    def _update_header(self) -> None:
        if getattr(self, '_rebuilding', False):
            from kenforma.drawing.rebuild_report import UPDATING_HEADER
            self._header.setText(UPDATING_HEADER)
            return
        name = self._path.name if self._path else None
        parts = ['Drawing preview']
        if name:
            parts.append(name)
        result = self._result
        if result is not None and getattr(result, 'ok', False):
            skipped = skip_summary(getattr(result, 'skips', ()))
            parts.append(skipped if skipped else 'complete')
        elif result is not None:
            parts.append('did not render')
        self._header.setText(' · '.join(parts))
        # An incomplete sheet is called out in the header's colour too:
        # the count alone is easy to read past.
        colour = _SUBTEXT
        if result is not None and getattr(result, 'ok', False) \
                and getattr(result, 'skips', ()):
            colour = _YELLOW
        elif result is not None and not getattr(result, 'ok', False):
            colour = _RED
        self._header.setStyleSheet(f"""
            QLabel {{
                background: {_MANTLE}; color: {colour};
                font-family: 'JetBrains Mono', monospace; font-size: 10px;
                padding: 4px 8px; border-bottom: 1px solid {_OVERLAY};
            }}
        """)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        # The view fits itself on its own resize. This only refreshes
        # the label when that resize did not (the user has framed).
        self._refresh_zoom_label()
