"""
kenforma.ui.feature_timeline_strip
==================================
FeatureTimelineStrip — horizontal FreeCAD / Fusion-style history player.

The #642 / #719 rollback bar stays on the feature tree (census, ◀/▶
step, drag-to-park). This strip is the timeline those comments said
was not shipped: one pill per feature, click to scrub, ▶ to play
from the first feature, ↺ to restart.

Scrub (Wave 115)
----------------
A press on a pill (or the end pad) starts a scrub; moving across
pills previews the playhead **in place** (same QToolButton objects);
release commits. The panel owns rebuild: it must not emit
``rebuild_requested`` until ``scrub_finished``. That is the
measurable difference from #719's live-snap, which rebuilds on
every preview.

The end pad is the idle rest position (every feature built). Drag
or click it to park there. Not a redo of the yellow bar handle.

Layout
------
┌──────────────────────────────────────────┐
│ [▶][↺]  [SK] [EX] [SK] [CUT]  [|]        │
└──────────────────────────────────────────┘

Pills use the kind badge; the playhead badge is prefixed ▸.
Tooltips name the feature. Playhead pills are yellow; future
pills are dim. Idle paints every pill as built and marks the
end pad as the rest position.

Signals
-------
node_activated(str)   Programmatic pill ``click()`` — park after name
rest_activated()      Programmatic end-pad ``click()`` — park idle
play_requested()      ▶ — one history-player step
restart_requested()   ↺ — jump to the first feature
scrub_started()       Mouse-press scrub session began
scrub_previewed(obj)  Live target: feature name, or None for idle
scrub_finished()      Mouse-release — panel commits one rebuild
"""

from __future__ import annotations

from typing import Optional

from kenforma.ui.feature_timeline import (
    FeatureTimeline,
    STATE_FUTURE,
    STATE_PLAYHEAD,
    empty_timeline,
    timeline_park,
)

try:
    from PyQt6.QtWidgets import (
        QWidget, QHBoxLayout, QToolButton, QFrame, QScrollArea, QSizePolicy,
    )
    from PyQt6.QtCore import Qt, pyqtSignal, QEvent, QRect
    _QT = True
except ImportError:                                # pragma: no cover
    _QT = False


# ── Catppuccin Mocha palette (matches feature_tree.py) ────────────────────────
_SURFACE = '#1e1e2e'
_MANTLE  = '#181825'
_OVERLAY = '#313244'
_TEXT    = '#cdd6f4'
_SUBTEXT = '#6c7086'
_YELLOW  = '#f9e2af'
_TEAL    = '#94e2d5'
_BLUE    = '#89b4fa'
_PEACH   = '#fab387'
_MAUVE   = '#cba6f7'
_GREEN   = '#a6e3a1'

_KIND_COLOR = {
    'sketch':           _TEAL,
    'extrude':          _BLUE,
    'cut_extrude':      _PEACH,
    'revolve':          _MAUVE,
    'cut_revolve':      _PEACH,
    'pattern_linear':   _YELLOW,
    'pattern_circular': _YELLOW,
    'loft':             _MAUVE,
    'sweep':            _MAUVE,
    'shell':            _BLUE,
    'thicken':          _BLUE,
    'offset_face':      _MAUVE,
    'delete_face':      _PEACH,
    'fillet':           _GREEN,
    'chamfer':          _GREEN,
    'hole':             _PEACH,
    'draft':            _MAUVE,
    'plane':            _SUBTEXT,
    'reference_axis':   _SUBTEXT,
    'reference_point':  _SUBTEXT,
    'coordinate_system': _SUBTEXT,
}

_KIND_LABEL = {
    'sketch':           'SK',
    'extrude':          'EX',
    'cut_extrude':      'CUT',
    'revolve':          'REV',
    'cut_revolve':      'CRV',
    'pattern_linear':   'PAT',
    'pattern_circular': 'PAT',
    'plane':            'PLN',
    'hole':             'HOL',
    'fillet':           'FIL',
    'chamfer':          'CHA',
    'loft':             'LOF',
    'draft':            'DRF',
    'shell':            'SHL',
    'thicken':          'THK',
    'offset_face':      'OFF',
    'delete_face':      'DEL',
    'move_face':        'MOV',
    'rotate_face':      'ROT',
    'sweep':            'SWP',
    'rib':              'RIB',
    'reference_axis':   'AX',
    'reference_point':  'PT',
    'coordinate_system': 'CS',
}


def _kind_badge(kind: str) -> str:
    return _KIND_LABEL.get(kind, (kind or '??')[:3].upper())


class FeatureTimelineStrip(QWidget if _QT else object):
    """Horizontal history-player strip. Not the #719 rollback bar."""

    if _QT:
        node_activated = pyqtSignal(str)
        rest_activated = pyqtSignal()
        play_requested = pyqtSignal()
        restart_requested = pyqtSignal()
        scrub_started = pyqtSignal()
        scrub_previewed = pyqtSignal(object)
        scrub_finished = pyqtSignal()

    def __init__(self, parent=None):
        if not _QT:
            raise ImportError('PyQt6 required')
        super().__init__(parent)
        self._timeline: FeatureTimeline = empty_timeline()
        self._rest_pad = None
        self._widget_scrubbing = False
        self._setup_ui()

    def _setup_ui(self):
        self.setObjectName('feature_timeline_strip')
        self.setStyleSheet(f"""
            QWidget#feature_timeline_strip {{
                background: {_MANTLE};
                border-top: 1px solid {_OVERLAY};
            }}
        """)
        root = QHBoxLayout(self)
        root.setContentsMargins(4, 2, 4, 2)
        root.setSpacing(4)

        self._play_btn = self._chrome_button(
            '▶',
            'Play the next feature from the start — history player, '
            'not the rollback-bar step',
        )
        self._play_btn.setObjectName('timeline_play')
        self._play_btn.clicked.connect(
            lambda _checked=False: self.play_requested.emit())
        root.addWidget(self._play_btn, 0)

        self._restart_btn = self._chrome_button(
            '↺', 'Park the playhead on the first feature')
        self._restart_btn.setObjectName('timeline_restart')
        self._restart_btn.clicked.connect(
            lambda _checked=False: self.restart_requested.emit())
        root.addWidget(self._restart_btn, 0)

        self._scroll = QScrollArea()
        self._scroll.setObjectName('timeline_nodes')
        self._scroll.setWidgetResizable(True)
        self._scroll.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self._scroll.setVerticalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._scroll.setFrameShape(QFrame.Shape.NoFrame)
        self._scroll.setStyleSheet(f"""
            QScrollArea {{
                background: {_MANTLE};
                border: none;
            }}
        """)
        self._rail = QWidget()
        self._rail.setObjectName('timeline_rail')
        self._rail.setStyleSheet(f'background: {_MANTLE};')
        self._rail_layout = QHBoxLayout(self._rail)
        self._rail_layout.setContentsMargins(2, 0, 2, 0)
        self._rail_layout.setSpacing(3)
        self._rail_layout.addStretch(1)
        self._scroll.setWidget(self._rail)
        root.addWidget(self._scroll, 1)
        self.setSizePolicy(QSizePolicy.Policy.Expanding,
                           QSizePolicy.Policy.Fixed)
        self.setFixedHeight(28)
        self._sync_chrome()

    def load_timeline(self, timeline: FeatureTimeline) -> None:
        """Paint ``timeline``. Empty hides the pills, keeps the chrome."""
        self._timeline = timeline if timeline is not None else empty_timeline()
        self._rebuild_pills()
        self._sync_chrome()

    def clear(self) -> None:
        if self._widget_scrubbing:
            self._widget_scrubbing = False
            self.releaseMouse()
        self.load_timeline(empty_timeline())

    @property
    def timeline(self) -> FeatureTimeline:
        return self._timeline

    @property
    def is_scrubbing(self) -> bool:
        """True while a mouse-press scrub gesture is in progress."""
        return self._widget_scrubbing

    def pill_names(self) -> tuple[str, ...]:
        """Feature names currently painted, in strip order."""
        return tuple(
            btn.property('feature_name')
            for btn in self._pills()
        )

    def pill_for(self, name: str) -> Optional['QToolButton']:
        for btn in self._pills():
            if btn.property('feature_name') == name:
                return btn
        return None

    def rest_pad(self) -> Optional['QToolButton']:
        """End-of-timeline idle pad, or None when the strip is empty."""
        return self._rest_pad

    def preview_playhead(self, name: Optional[str]) -> None:
        """Restyle pills to park after ``name`` without rebuilding them.

        ``name=None`` is idle. Unknown names are ignored. Widget
        identity is stable so a mouse grab survives the preview.
        """
        try:
            self._timeline = timeline_park(self._timeline, name)
        except KeyError:
            return
        self._restyle_pills()
        self._sync_rest_pad()
        self._sync_chrome()

    def _pills(self) -> list:
        found = []
        for i in range(self._rail_layout.count()):
            item = self._rail_layout.itemAt(i)
            widget = item.widget() if item is not None else None
            if widget is not None and widget.property('feature_name'):
                found.append(widget)
        return found

    def _rebuild_pills(self) -> None:
        self._rest_pad = None
        while self._rail_layout.count():
            item = self._rail_layout.takeAt(0)
            widget = item.widget() if item is not None else None
            if widget is not None:
                widget.deleteLater()
        for node in self._timeline.nodes:
            self._rail_layout.addWidget(self._make_pill(node), 0)
        if self._timeline.nodes:
            self._rest_pad = self._make_rest_pad()
            self._rail_layout.addWidget(self._rest_pad, 0)
        self._rail_layout.addStretch(1)
        self._sync_rest_pad()

    def _make_pill(self, node) -> 'QToolButton':
        btn = QToolButton()
        btn.setObjectName(f'timeline_node_{node.name}')
        btn.setProperty('feature_name', node.name)
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._style_pill(btn, node)
        btn.installEventFilter(self)
        btn.clicked.connect(
            lambda _checked=False, n=node.name: self._on_pill_clicked(n))
        return btn

    def _make_rest_pad(self) -> 'QToolButton':
        btn = QToolButton()
        btn.setObjectName('timeline_rest')
        btn.setProperty('timeline_rest', True)
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        btn.setToolTip(
            'End of timeline — every feature built (idle rest position)')
        btn.installEventFilter(self)
        btn.clicked.connect(
            lambda _checked=False: self._on_rest_clicked())
        return btn

    def _style_pill(self, btn, node) -> None:
        badge = _kind_badge(node.kind)
        btn.setText(f'▸{badge}' if node.state == STATE_PLAYHEAD else badge)
        btn.setProperty('timeline_state', node.state)
        btn.setToolTip(self._pill_tooltip(node))
        color = _KIND_COLOR.get(node.kind, _TEXT)
        if node.state == STATE_FUTURE:
            color = _SUBTEXT
        border = _YELLOW if node.state == STATE_PLAYHEAD else _OVERLAY
        bg = _SURFACE if node.state != STATE_FUTURE else _MANTLE
        btn.setStyleSheet(f"""
            QToolButton {{
                background: {bg};
                color: {color};
                font-family: 'JetBrains Mono', monospace;
                font-size: 9px;
                padding: 2px 5px;
                border: 1px solid {border};
            }}
            QToolButton:hover {{
                border: 1px solid {_YELLOW};
            }}
        """)

    def _restyle_pills(self) -> None:
        nodes = {item.name: item for item in self._timeline.nodes}
        for btn in self._pills():
            node = nodes.get(btn.property('feature_name'))
            if node is not None:
                self._style_pill(btn, node)

    def _pill_tooltip(self, node) -> str:
        where = {
            STATE_PLAYHEAD: 'playhead — later features stay out',
            STATE_FUTURE:   'after the playhead — not in this rebuild',
        }.get(node.state, 'built')
        extra = ' · suppressed' if node.suppressed else ''
        return f'{node.name} [{node.kind}] · {where}{extra}'

    def _sync_rest_pad(self) -> None:
        btn = self._rest_pad
        if btn is None:
            return
        idle = self._timeline.playhead is None
        btn.setText('▸|' if idle else '|')
        btn.setProperty('timeline_state', 'playhead' if idle else 'built')
        border = _YELLOW if idle else _OVERLAY
        bg = _SURFACE if idle else _MANTLE
        color = _YELLOW if idle else _SUBTEXT
        btn.setStyleSheet(f"""
            QToolButton {{
                background: {bg};
                color: {color};
                font-family: 'JetBrains Mono', monospace;
                font-size: 9px;
                padding: 2px 5px;
                border: 1px solid {border};
            }}
            QToolButton:hover {{
                border: 1px solid {_YELLOW};
            }}
        """)

    def _sync_chrome(self) -> None:
        has = bool(self._timeline.nodes)
        self._play_btn.setEnabled(has and self._timeline.can_play())
        self._restart_btn.setEnabled(has and self._timeline.can_restart())

    def _on_pill_clicked(self, name: str) -> None:
        if self._widget_scrubbing:
            return
        self.node_activated.emit(name)

    def _on_rest_clicked(self) -> None:
        if self._widget_scrubbing:
            return
        self.rest_activated.emit()

    def _start_gesture(self, name: Optional[str]) -> None:
        self._widget_scrubbing = True
        self.grabMouse()
        self.scrub_started.emit()
        self.scrub_previewed.emit(name)

    def _name_of(self, obj) -> Optional[str]:
        if obj is None or obj.property('timeline_rest'):
            return None
        return obj.property('feature_name')

    def _target_at(self, strip_pos) -> tuple[bool, Optional[str]]:
        """Hit-test pills / end pad. ``(False, _)`` means miss (keep last)."""
        for btn in self._pills():
            origin = btn.mapTo(self, btn.rect().topLeft())
            if QRect(origin, btn.size()).contains(strip_pos):
                return True, btn.property('feature_name')
        pad = self._rest_pad
        if pad is not None and pad.isVisible():
            origin = pad.mapTo(self, pad.rect().topLeft())
            if QRect(origin, pad.size()).contains(strip_pos):
                return True, None
            if strip_pos.x() >= origin.x() + pad.width():
                return True, None
        return False, None

    def eventFilter(self, obj, event):
        if event.type() == QEvent.Type.MouseButtonPress:
            if event.button() != Qt.MouseButton.LeftButton:
                return False
            if obj.property('feature_name') or obj.property('timeline_rest'):
                self._start_gesture(self._name_of(obj))
                return True
        return False

    def mouseMoveEvent(self, event):
        if self._widget_scrubbing:
            found, name = self._target_at(event.position().toPoint())
            if found:
                self.scrub_previewed.emit(name)
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        if self._widget_scrubbing:
            found, name = self._target_at(event.position().toPoint())
            if found:
                self.scrub_previewed.emit(name)
            self._widget_scrubbing = False
            self.releaseMouse()
            self.scrub_finished.emit()
            return
        super().mouseReleaseEvent(event)

    def _chrome_button(self, text: str, tooltip: str) -> 'QToolButton':
        btn = QToolButton()
        btn.setText(text)
        btn.setToolTip(tooltip)
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        btn.setStyleSheet(f"""
            QToolButton {{
                background: {_OVERLAY};
                color: {_TEXT};
                font-family: 'JetBrains Mono', monospace;
                font-size: 10px;
                padding: 2px 6px;
                border: none;
            }}
            QToolButton:hover {{ background: {_SURFACE}; }}
            QToolButton:disabled {{ color: {_SUBTEXT}; }}
        """)
        return btn
