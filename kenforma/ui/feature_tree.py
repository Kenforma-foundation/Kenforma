"""
kenforma.ui.feature_tree
========================
FeatureTreePanel — left-side panel showing the part/assembly feature tree
with per-feature suppression, visibility toggle, and a rollback bar.

Layout
------
┌──────────────────────────────────────────┐
│ Part: 'bracket'  ·  Aluminum 6061-T6     │ ← header
├──────────────────────────────────────────┤
│ ◉  XY Plane                     [eye]    │ ← reference planes
│ ◉  XZ Plane                     [eye]    │
│ ◉  YZ Plane                     [eye]    │
│ ─────────────────────────────────────── │
│ ✓  flange_profile  [sketch]     [eye] ⏸ │ ← features + rollback marker
│ ✓  Boss1           [extrude]          ⏸ │
│ ✓  hole_profile    [sketch]     [eye] ⏸ │
│ ✓  Cut1            [cut]              ⏸ │
│ ✓  HolePattern     [pattern]          ⏸ │
│ ════════════════════ rollback bar ═════  │ ← parked after last active
├──────────────────────────────────────────┤
│ ⏸ 4/4 · click a marker           [◀][▶] │ ← chrome strip (always on)
├──────────────────────────────────────────┤
│ [▶][↺]  [SK] [EX] [SK] [CUT]  [|]       │ ← FreeCAD-style timeline
└──────────────────────────────────────────┘

Interactions
------------
- Click feature name   → select (highlights in editor, updates 3D)
- Click ✓/✗ icon      → toggle suppression (rebuilds part)
- Click [eye] icon     → toggle sketch/plane visibility in 3D overlay
- Click a DeCAD mark   → jump to that feature (tree + viewport)
- Enter / activate a marked row → the same jump
- Click a ⏸ marker     → rollback / rebuild from that feature (chrome)
- Click ◀ / ▶          → walk the bar one feature (chrome)
- Click Rebuild all    → clear the bar and rebuild the whole tree
- Double-click / Edit  → open the feature-edit dialog (hole / extrude / fillet / revolve / chamfer / loft / draft / shell)
- Rename / F2          → inline name edit; a duplicate or a blank name stays in the editor
- Move up / Move down  → swap the feature with its neighbour in the .kenforma
- Drag rollback bar    → park after the feature under the cursor
- Click a timeline pill → park the playhead after that feature
- Drag timeline pills  → live-park; rebuild once on release (not #719)
- Click timeline end   → idle rest position (every feature built)
- Click timeline ▶     → history-player step (idle starts at the first)
- Click timeline ↺     → restart at the first feature

The ⏸ marker is the product chrome path: place the bar, rebuild the
current document from that feature, select it so an edit can start
there. ◀ / ▶ and dragging the yellow bar are the same #642 / #719
path — one feature at a time, or snap to the row under the cursor.
The horizontal strip under the bar is the FreeCAD-style timeline:
click a pill to scrub, drag across pills to preview without a
rebuild until release (not #719's per-snap rebuild), ▶ plays from
the first feature (not ``rollback_step(-1)``, which parks idle on
the last). The end pad is idle. DeCAD marks (● ◆ ✕) stay the
debug jump and do not move the bar. The bar is not written into
the ``.kenforma``.

Signals
-------
feature_suppression_changed(part, feature, suppressed) → triggers rerun
feature_visibility_changed(feature, visible)           → updates 3D overlay
rollback_changed(part, index)                          → triggers rerun
feature_selected(feature)                              → editor jump (future)
feature_edit_requested(feature)                        → edit dialog (hole / extrude / fillet / revolve / chamfer / loft / draft / shell)
dxf_import_requested(feature)                          → Import DXF… into that sketch
feature_reorder_requested(feature, delta)              → move one slot earlier / later
"""

from __future__ import annotations

import html
import logging
from typing import Dict, Mapping, Optional, TYPE_CHECKING

from kenforma.ui.feature_edit import edit_action_label, is_editable_feature
from kenforma.ui.feature_timeline import (
    FeatureTimeline,
    empty_timeline,
    feature_timeline,
    timeline_play_step,
    timeline_restart,
)
from kenforma.ui.scratchpad import eye_tooltip
from kenforma.ui.undo_scope import ChromeUndoStack

_LOG = logging.getLogger('kenforma.feature_tree')

try:
    from PyQt6.QtWidgets import (
        QWidget, QVBoxLayout, QLabel, QTreeWidget, QTreeWidgetItem,
        QHBoxLayout, QSizePolicy, QToolButton, QFrame, QLineEdit,
    )
    from PyQt6.QtCore import Qt, pyqtSignal, QSize, QEvent
    from PyQt6.QtGui import QColor, QBrush, QFont, QIcon, QPainter, QPixmap
    _QT = True
except ImportError:
    _QT = False

if TYPE_CHECKING:
    from kenforma.part import Part, FeatureNode, ReferencePlane


# ── Catppuccin Mocha palette ──────────────────────────────────────────────────
_BG      = '#11111b'
_SURFACE = '#1e1e2e'
_MANTLE  = '#181825'
_OVERLAY = '#313244'
_TEXT    = '#cdd6f4'
_SUBTEXT = '#6c7086'
_GREEN   = '#a6e3a1'
_YELLOW  = '#f9e2af'
_RED     = '#f38ba8'
_BLUE    = '#89b4fa'
_MAUVE   = '#cba6f7'
_TEAL    = '#94e2d5'
_PEACH   = '#fab387'

# Sentinel: drag is not in progress. None means idle (bar at the end).
_NO_DRAG = object()
# Same idea for a history-player scrub. None is idle (end pad).
_NO_SCRUB = object()

# Feature kind → color
_KIND_COLOR = {
    'sketch':         _TEAL,
    'idle_sketch':    _TEAL,
    'extrude':        _BLUE,
    'cut_extrude':    _PEACH,
    'revolve':        _MAUVE,
    'pattern_linear': _YELLOW,
    'pattern_circular': _YELLOW,
    'loft':           _MAUVE,
    'sweep':          _MAUVE,
    'shell':          _BLUE,
    'thicken':        _BLUE,
    'offset_face':    _MAUVE,
    'delete_face':    _PEACH,
    'move_face':      _MAUVE,
    'rotate_face':    _MAUVE,
    'rib':            _BLUE,
    'fillet':         _GREEN,
    'chamfer':        _GREEN,
    'plane':          '#6c7086',
    'reference_axis': '#6c7086',
    'reference_point': '#6c7086',
    'coordinate_system': '#6c7086',
}

# DeCAD prefix-report marks. Peach = first divergence ("start here");
# mauve = silent interior (hash moved, prefix AABB did not); red = the
# rebuild named this row (often a downstream symptom). Same palette
# as the rest of this panel; the glyphs are the chart.
_MARK_FIRST = 'first_divergence'
_MARK_SILENT = 'silent_interior'
_MARK_BOTH = 'both'
_MARK_FAILED = 'failed'
_MARK_GLYPH = {
    _MARK_FIRST:  ('●', _PEACH,  'First divergence — start looking here'),
    _MARK_SILENT: ('◆', _MAUVE,  'Silent interior — hash moved, prefix bbox unchanged'),
    _MARK_FAILED: ('✕', _RED,    'Failed feature — the rebuild stopped here'),
}


# Feature kind → short label
_KIND_LABEL = {
    'sketch':           'SK',
    'idle_sketch':      'SK',
    'extrude':          'EX',
    'cut_extrude':      'CUT',
    'revolve':          'REV',
    'pattern_linear':   'PAT',
    'pattern_circular': 'PAT',
    'plane':            'PLN',
    'rib':              'RIB',
    'move_face':        'MOV',
    'rotate_face':      'ROT',
    'reference_axis':   'AX',
    'reference_point':  'PT',
    'coordinate_system': 'CS',
}


def _kind_badge(kind: str) -> str:
    return _KIND_LABEL.get(kind, kind[:3].upper())


def _color_dot(hex_color: str, size: int = 10) -> 'QPixmap':
    """Create a small colored circle pixmap for kind indicators."""
    px = QPixmap(size, size)
    px.fill(QColor(0, 0, 0, 0))
    p = QPainter(px)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setBrush(QColor(hex_color))
    p.setPen(Qt.PenStyle.NoPen)
    p.drawEllipse(1, 1, size - 2, size - 2)
    p.end()
    return px


class FeatureTreePanel(QWidget if _QT else object):
    """
    Feature tree panel — shows planes and features with suppress/visibility controls.

    Signals
    -------
    rebuild_requested()              Suppression or rollback changed — caller should rerun
    visibility_changed(feature, bool) Eye toggled on a sketch feature
    feature_selected(str)            Feature name selected — for editor jump
    feature_edit_requested(str)      Edit dialog for one existing feature
    feature_rename_requested(str, str, int)  Rename one feature (old, new, occurrence)
    feature_reorder_requested(str, int)  Move one slot earlier (-1) / later (+1)
    edit_mark_activated(str)         A DeCAD mark was clicked or activated
    set_edit_marks(mapping)          Paint first-divergence / silent-interior / failed

    Chrome API
    ----------
    rollback_to_feature(name)        Place the bar after ``name`` and rebuild
    clear_rollback_bar()             Rebuild the whole current tree
    rollback_feature_name            Parked feature, or None
    rollback_census()                ``(active, total)`` — idle is ``(n, n)``
    rollback_step(delta)             Walk the bar one feature
    begin_rollback_drag()            Start a bar drag (one undo on finish)
    preview_rollback_at(name)        Live-snap during a drag
    finish_rollback_drag()           Push one ``tree_rollback`` if moved
    feature_timeline_view()          Current FreeCAD-style strip
    timeline_scrub(name)             Park playhead after ``name``
    begin_timeline_scrub()           Start a strip drag (rebuild on finish)
    preview_timeline_scrub(name)     Live-park; name=None is idle; no rebuild
    finish_timeline_scrub()          One rebuild + one tree_rollback if moved
    timeline_play_step()             History player: idle starts at first
    timeline_restart()               Jump playhead to the first feature
    can_reorder_feature(feature, d)  Neighbour exists in that direction
    """

    if _QT:
        rebuild_requested  = pyqtSignal()
        visibility_changed = pyqtSignal(object, bool)
        feature_selected   = pyqtSignal(str)
        feature_hovered    = pyqtSignal(str)
        #: Selected feature names after ``itemSelectionChanged``.
        #: Empty when the selection is cleared. Not ``feature_selected``,
        #: which is one name and never emits empty.
        tree_selection_changed = pyqtSignal(object)
        #: An origin-plane row. ``xy`` / ``xz`` / ``yz``.
        plane_selected     = pyqtSignal(str)
        feature_edit_requested = pyqtSignal(str)
        feature_rename_requested = pyqtSignal(str, str, int)
        feature_reorder_requested = pyqtSignal(str, int)
        feature_suppress_requested = pyqtSignal(str)
        dxf_import_requested = pyqtSignal(str)
        subassembly_flexible_requested = pyqtSignal(str)
        move_requested = pyqtSignal()
        status_requested = pyqtSignal(str)
        edit_mark_activated = pyqtSignal(str)
        rollback_gesture_started = pyqtSignal()
        rollback_gesture_finished = pyqtSignal()

    def __init__(self, parent=None):
        if not _QT:
            raise ImportError("PyQt6 required")
        super().__init__(parent)
        self._part: Optional['Part'] = None
        self._subassemblies: tuple = ()
        self._idle_sketches: tuple = ()
        self._sketch_active: bool = False
        self._in_assembly: bool = False
        self._drawing_doc: bool = False
        # Persist suppression + rollback state across reruns by feature name
        self._suppressed_names: set  = set()
        self._rollback_name: Optional[str] = None
        # DeCAD marks persist across a rebuild of the same tree (suppress
        # / rollback) until the window hands us a new report.
        self._edit_marks: Dict[str, str] = {}
        # Hide / ✓/✗ live here, not on Part._undo_stack. Viewport
        # Ctrl+Z stays on the last program edit; chrome-focus Ctrl+Z
        # rewinds this stack. See kenforma.ui.undo_scope.
        self._chrome = ChromeUndoStack()
        # Origin name of an in-progress bar drag (None = was idle).
        self._bar_drag_origin = _NO_DRAG
        # Origin of an in-progress timeline-strip scrub (None = was idle).
        self._timeline_scrub_origin = _NO_SCRUB
        # Inline rename. None while the row is showing its label.
        self._rename_edit = None
        self._rename_item = None
        self._rename_feature = None
        self._rename_occurrence = 0
        # One Return must not commit twice (the key, then the focus
        # change it causes). Focus-out also commits or cancels.
        self._rename_busy = False
        self._setup_ui()

    @property
    def chrome_undo(self) -> ChromeUndoStack:
        """The view-filter stack. Never ``Part.suppress``."""
        return self._chrome

    # ── UI setup ──────────────────────────────────────────────────────────────

    def _setup_ui(self):
        self.setAutoFillBackground(True)
        from PyQt6.QtGui import QPalette
        pal = self.palette()
        pal.setColor(QPalette.ColorRole.Window, QColor(_BG))
        self.setPalette(pal)
        self.setFixedWidth(268)

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # Header
        self._header = QLabel('Feature Tree')
        self._header.setStyleSheet(f"""
            QLabel {{
                background: {_MANTLE};
                color: {_SUBTEXT};
                font-family: 'JetBrains Mono', monospace;
                font-size: 10px;
                padding: 4px 8px;
                border-bottom: 1px solid {_OVERLAY};
            }}
        """)
        root.addWidget(self._header)

        # Tree
        self._tree = QTreeWidget()
        self._tree.setMouseTracking(True)
        self._tree.setHeaderHidden(True)
        self._tree.setColumnCount(4)   # suppress | name | eye | rollback
        self._tree.setColumnWidth(0, 28)   # suppress (✓/✗)
        self._tree.setColumnWidth(1, 155)  # name + badge
        self._tree.setColumnWidth(2, 28)   # eye icon
        self._tree.setColumnWidth(3, 24)   # rollback marker
        self._tree.header().setStretchLastSection(False)
        self._tree.setRootIsDecorated(False)   # no expand arrows — items have no children
        self._tree.setIndentation(0)           # no indentation offset stealing col 0 space
        # Explicit font — prevents Qt child widgets inheriting -1 point size
        from PyQt6.QtGui import QFont, QFontDatabase
        _tf = QFont()
        _tf.setPointSize(11)
        for _fc in ('JetBrains Mono','Cascadia Code','Consolas','Courier New'):
            if _fc in QFontDatabase.families():
                _tf.setFamily(_fc)
                break
        self._tree.setFont(_tf)
        self._tree.setStyleSheet(f"""
            QTreeWidget {{
                background: {_SURFACE};
                color: {_TEXT};
                font-family: 'JetBrains Mono', monospace;
                font-size: 11px;
                border: none;
                outline: none;
            }}
            QTreeWidget::item {{
                padding: 2px 2px;
                border: none;
            }}
            QTreeWidget::item:selected {{
                background: {_OVERLAY};
            }}
            QTreeWidget::item:hover {{
                background: {_MANTLE};
            }}
        """)
        # SingleSelection is the QTreeWidget default. Do not call
        # setSelectionMode — #2958 does not add ExtendedSelection.
        self._tree.itemClicked.connect(self._on_item_clicked)
        self._tree.itemActivated.connect(self._on_item_activated)
        self._tree.itemSelectionChanged.connect(self._announce_tree_selection)
        self._tree.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self._tree.customContextMenuRequested.connect(self._on_context_menu)
        self._tree.itemEntered.connect(self._on_item_hovered)
        root.addWidget(self._tree, 1)

        self._rename_note = QLabel('')
        self._rename_note.setObjectName('featureRenameNote')
        self._rename_note.setWordWrap(True)
        self._rename_note.setStyleSheet(f"""
            QLabel {{
                background: {_MANTLE};
                color: {_RED};
                font-family: 'JetBrains Mono', monospace;
                font-size: 10px;
                padding: 3px 8px;
                border-top: 1px solid {_OVERLAY};
            }}
        """)
        self._rename_note.hide()
        root.addWidget(self._rename_note)

        # Product chrome strip: always on when a part is loaded.
        # Idle census vs parked name + step + Rebuild all.
        # Not a FreeCAD timeline — same #642 bar, richer chrome.
        self._rollback_chrome = QFrame()
        self._rollback_chrome.setStyleSheet(f"""
            QFrame {{
                background: {_MANTLE};
                border-top: 1px solid {_OVERLAY};
            }}
        """)
        chrome_row = QHBoxLayout(self._rollback_chrome)
        chrome_row.setContentsMargins(6, 2, 4, 2)
        chrome_row.setSpacing(4)
        self._rollback_label = QLabel()
        self._rollback_label.setStyleSheet(f"""
            QLabel {{
                background: transparent;
                color: {_YELLOW};
                font-family: 'JetBrains Mono', monospace;
                font-size: 10px;
            }}
        """)
        self._rollback_label.setWordWrap(False)
        chrome_row.addWidget(self._rollback_label, 1)
        self._step_back_btn = self._make_chrome_button(
            '◀', 'Park the rollback bar one feature earlier')
        self._step_back_btn.setObjectName('rollback_step_back')
        self._step_back_btn.clicked.connect(
            lambda _checked=False: self.rollback_step(-1))
        chrome_row.addWidget(self._step_back_btn, 0)
        self._step_fwd_btn = self._make_chrome_button(
            '▶', 'Include the next feature, or rebuild all from the last')
        self._step_fwd_btn.setObjectName('rollback_step_forward')
        self._step_fwd_btn.clicked.connect(
            lambda _checked=False: self.rollback_step(1))
        chrome_row.addWidget(self._step_fwd_btn, 0)
        self._rebuild_all_btn = self._make_chrome_button(
            '▶ all', 'Clear the rollback bar and rebuild every feature')
        self._rebuild_all_btn.clicked.connect(
            lambda _checked=False: self.clear_rollback_bar())
        self._rebuild_all_btn.hide()
        chrome_row.addWidget(self._rebuild_all_btn, 0)
        self._step_back_btn.hide()
        self._step_fwd_btn.hide()
        self._rollback_chrome.hide()
        root.addWidget(self._rollback_chrome)
        from kenforma.ui.feature_timeline_strip import FeatureTimelineStrip
        self._timeline_strip = FeatureTimelineStrip()
        self._timeline_strip.node_activated.connect(self.timeline_scrub)
        self._timeline_strip.rest_activated.connect(self.clear_rollback_bar)
        self._timeline_strip.play_requested.connect(self.timeline_play_step)
        self._timeline_strip.restart_requested.connect(self.timeline_restart)
        self._timeline_strip.scrub_started.connect(self.begin_timeline_scrub)
        self._timeline_strip.scrub_previewed.connect(self.preview_timeline_scrub)
        self._timeline_strip.scrub_finished.connect(self.finish_timeline_scrub)
        self._timeline_strip.hide()
        root.addWidget(self._timeline_strip)
        self._tree.viewport().installEventFilter(self)
        self._tree.installEventFilter(self)

    # ── Public API ────────────────────────────────────────────────────────────

    def load_part(self, part: 'Part') -> None:
        """Load a part, restoring persisted suppression + rollback state.

        The scratchpad is per document. A rerun of the same document
        (F5 builds a new ``Part``) keeps it, which is why the names
        are written back here. Opening a *different* file must call
        :meth:`reset_document_state` first — a shared feature name is
        not proof it is the same document, and this method would
        otherwise paint the previous file's hides onto the new tree.
        """
        # Restore suppression by name (survives rerun / new Part object).
        # Write the flag. Do not call Part.suppress — that pushes the
        # program undo stack and a rerun would steal Ctrl+Z.
        for f in part.features:
            if f.name in self._suppressed_names:
                f.suppressed = True

        # Restore rollback position by name. record=False so the
        # rebuild this bar already asked for does not push Part undo.
        # A name that is not on this tree (a rerun that removed the
        # feature) is dropped. A different file with the same name is
        # the caller's job: reset_document_state before load_part.
        if self._rollback_name is not None:
            found = False
            for f in part.features:
                if f.name == self._rollback_name:
                    part.rollback_to(f, record=False)
                    found = True
                    break
            if not found:
                self._rollback_name = None

        self._part = part
        self._timeline_scrub_origin = _NO_SCRUB
        self._rebuild_tree()
        mat = part.material.name if hasattr(part, 'material') else ''
        self._header.setText(f"{part.name}  ·  {mat}")
        self._update_rollback_label()

    def set_idle_sketches(self, items) -> None:
        """List uncalled sketches, including hidden ones (#3416).

        Same name+identity set updates eyes in place so a hide does
        not rebuild the tree. A new catalog rebuilds.
        """
        rows = tuple(items or ())
        keys = tuple(
            (str(getattr(row, 'name', '')), getattr(row, 'ident', None))
            for row in rows)
        live = tuple(
            (str(getattr(row, 'name', '')), getattr(row, 'ident', None))
            for row in getattr(self, '_idle_sketches', ()) or ())
        if keys == live and self._part is not None and self._tree.topLevelItemCount():
            by_ident = {getattr(row, 'ident', None): row for row in rows}
            for item, target in self._idle_rows():
                fresh = by_ident.get(getattr(target, 'ident', None))
                if fresh is None:
                    continue
                target.visible = bool(getattr(fresh, 'visible', True))
                btn = self._tree.itemWidget(item, 2)
                if btn is not None:
                    self._update_eye_btn(btn, target.visible, session=False)
                    if hasattr(btn, 'setChecked'):
                        btn.setChecked(target.visible)
            return
        self._idle_sketches = rows
        if self._part is not None:
            self._rebuild_tree()

    def sync_sketch_eyes(self) -> None:
        """Refresh every sketch / idle-sketch eye from its live flag."""
        for item, target in list(self._feature_rows()) + list(self._idle_rows()):
            if getattr(target, 'kind', '') not in (
                    'sketch', 'wrapped_section', 'idle_sketch'):
                continue
            btn = self._tree.itemWidget(item, 2)
            if btn is None:
                continue
            visible = self._visibility_of(target)
            self._update_eye_btn(btn, visible, session=False)
            if hasattr(btn, 'setChecked'):
                btn.setChecked(visible)

    def reset_document_state(self) -> None:
        """Drop chrome keyed by feature name.

        Suppression (``_suppressed_names``), the rollback bar, DeCAD
        marks, the chrome undo stack, the current row, and expansion
        are per document. ``load_part`` writes suppression and the bar
        back by name so an F5 rerun of the *same* document keeps them.

        File → New and Close reach this through :meth:`clear`. Opening
        a different file reaches it from
        ``KenformaMainWindow._load_file``. There is no revert command
        and no file-watch. Reloading the path already open (``_load_file``
        of that same path) does **not** call this: that is the same
        rerun F5 is, and the scratchpad stays. Expansion is not stored
        in a name→bool map; it lives on the rows, and both this method
        and ``_rebuild_tree`` collapse it. Selection is the current
        row plus the window's ``_selected_feature_name``.
        """
        self.cancel_rename()
        self._idle_sketches = ()
        self._suppressed_names.clear()
        self._rollback_name = None
        self._edit_marks = {}
        self._chrome.clear()
        self._cancel_rollback_bar_drag()
        self._timeline_scrub_origin = _NO_SCRUB
        self._tree.clearSelection()
        self._tree.collapseAll()
        self._tree.setCurrentItem(None)

    def clear(self) -> None:
        self._part = None
        self._subassemblies = ()
        # Name-keyed chrome. The same helper Open uses, so New and
        # Open cannot drift. A rerun of the same document does not
        # come through here (see reset_document_state).
        self.reset_document_state()
        self._tree.clear()
        self._header.setText('Feature Tree')
        self._rollback_chrome.hide()
        self._rebuild_all_btn.hide()
        self._step_back_btn.hide()
        self._step_fwd_btn.hide()
        self._timeline_strip.clear()
        self._timeline_strip.hide()

    @property
    def rollback_feature_name(self) -> Optional[str]:
        """Feature the chrome bar is parked after, or None."""
        return self._rollback_name

    @property
    def is_rollback_dragging(self) -> bool:
        """True from press on the yellow bar until release."""
        return self._bar_drag_origin is not _NO_DRAG

    def rollback_to_feature(self, name: str, *, record: bool = True) -> bool:
        """Place the rollback bar after ``name`` and ask for a rebuild.

        Product chrome, not DeCAD. Does not write the ``.kenforma``.
        Uses ``Part.rollback_to(..., record=False)`` so exploring the
        bar does not steal viewport Ctrl+Z. Chrome-focus Ctrl+Z
        rewinds :class:`ChromeUndoStack`.
        """
        if self._part is None or not name:
            return False
        feature = self._feature_named(name)
        if feature is None:
            return False
        before = self._rollback_name
        self._part.rollback_to(feature, record=False)
        self._rollback_name = name
        self._rebuild_tree()
        self._update_rollback_label()
        self.select_feature(name)
        self.rebuild_requested.emit()
        if record and before != name:
            self._chrome.push(
                'tree_rollback',
                undo=lambda n=before: self._restore_rollback(n),
                redo=lambda n=name: self._restore_rollback(n),
            )
        return True

    def clear_rollback_bar(self, *, record: bool = True) -> bool:
        """Clear the rollback bar and rebuild the whole current tree."""
        if self._part is None:
            return False
        if self._rollback_name is None and self._part.rollback_index is None:
            return False
        before = self._rollback_name
        self._part.clear_rollback(record=False)
        self._rollback_name = None
        self._rebuild_tree()
        self._update_rollback_label()
        self.rebuild_requested.emit()
        if record and before is not None:
            self._chrome.push(
                'tree_rollback',
                undo=lambda n=before: self._restore_rollback(n),
                redo=lambda n=None: self._restore_rollback(n),
            )
        return True

    def _restore_rollback(self, name: Optional[str]) -> None:
        if name is None:
            self.clear_rollback_bar(record=False)
        else:
            self.rollback_to_feature(name, record=False)

    def rollback_census(self) -> tuple:
        """``(active, total)`` features. Idle is ``(total, total)``."""
        if self._part is None:
            return (0, 0)
        total = len(self._part.features)
        if total == 0:
            return (0, 0)
        rb = self._part.rollback_index
        if rb is None:
            return (total, total)
        return (rb + 1, total)

    def can_rollback_step(self, delta: int) -> bool:
        """Whether :meth:`rollback_step` would move the bar."""
        if self._part is None or not self._part.features or delta == 0:
            return False
        active, total = self.rollback_census()
        if delta < 0:
            if self._rollback_name is None:
                return total > 0
            return active > 1
        return self._rollback_name is not None

    def rollback_step(self, delta: int, *, record: bool = True) -> bool:
        """Walk the bar by ``delta`` features.

        ``-1`` parks one earlier (idle → last feature). ``+1`` includes
        the next feature (last parked → rebuild all). False at either
        end, or when there is no part. Same chrome path as a ⏸ click —
        not a FreeCAD timeline.
        """
        if not self.can_rollback_step(delta):
            return False
        names = [f.name for f in self._part.features]
        if self._rollback_name is None:
            index = len(names)
        else:
            try:
                index = names.index(self._rollback_name)
            except ValueError:
                return False
        target = index + int(delta)
        if target < 0:
            return False
        if target >= len(names):
            return self.clear_rollback_bar(record=record)
        return self.rollback_to_feature(names[target], record=record)

    def begin_rollback_drag(self) -> bool:
        """Start a bar drag. One chrome undo is pushed on finish."""
        if self._part is None or not self._part.features:
            return False
        self._bar_drag_origin = self._rollback_name
        # Preview rebuilds the QLabel that received the press. Grab the
        # viewport so move/release still arrive after that handle dies.
        self._grab_rollback_bar_mouse()
        self.rollback_gesture_started.emit()
        return True

    def preview_rollback_at(self, name: Optional[str]) -> bool:
        """Live-snap the bar during a drag. ``name=None`` rebuilds all."""
        if self._bar_drag_origin is _NO_DRAG:
            return False
        if name is None:
            if self._rollback_name is None:
                return False
            return self.clear_rollback_bar(record=False)
        return self.rollback_to_feature(name, record=False)

    def finish_rollback_drag(self) -> bool:
        """Push one ``tree_rollback`` from the drag origin to now."""
        if self._bar_drag_origin is _NO_DRAG:
            return False
        origin = self._bar_drag_origin
        self._cancel_rollback_bar_drag()
        current = self._rollback_name
        moved = origin != current
        if moved:
            self._chrome.push(
                'tree_rollback',
                undo=lambda n=origin: self._restore_rollback(n),
                redo=lambda n=current: self._restore_rollback(n),
            )
        self.rollback_gesture_finished.emit()
        return moved

    def _grab_rollback_bar_mouse(self) -> None:
        viewport = self._tree.viewport()
        if viewport is not None:
            viewport.grabMouse()

    def _release_rollback_bar_mouse(self) -> None:
        viewport = self._tree.viewport()
        if viewport is None:
            return
        if QWidget.mouseGrabber() is viewport:
            try:
                viewport.releaseMouse()
            except RuntimeError:                   # pragma: no cover
                pass                               # torn down mid-drag

    def _cancel_rollback_bar_drag(self) -> None:
        """Drop an in-progress bar drag without pushing chrome undo."""
        self._bar_drag_origin = _NO_DRAG
        self._release_rollback_bar_mouse()

    def feature_timeline_view(self) -> FeatureTimeline:
        """Current FreeCAD-style strip. Empty when no part is loaded."""
        if self._part is None:
            return empty_timeline()
        return feature_timeline(self._part)

    def timeline_scrub(self, name: str, *, record: bool = True) -> bool:
        """Park the playhead after ``name`` via the timeline strip.

        Same chrome path as a ⏸ click — not a redo of #719 step/drag.
        A live strip scrub uses :meth:`preview_timeline_scrub` instead
        so a drag does not rebuild on every pill.
        """
        if self._timeline_scrub_origin is not _NO_SCRUB:
            return self.preview_timeline_scrub(name)
        return self.rollback_to_feature(name, record=record)

    @property
    def is_timeline_scrubbing(self) -> bool:
        """True while a history-player strip scrub is open."""
        return self._timeline_scrub_origin is not _NO_SCRUB

    def begin_timeline_scrub(self) -> bool:
        """Start a strip scrub. Rebuild is deferred until finish."""
        if self._part is None or not self._part.features:
            return False
        if self._timeline_scrub_origin is not _NO_SCRUB:
            return True
        self._timeline_scrub_origin = self._rollback_name
        self.rollback_gesture_started.emit()
        return True

    def preview_timeline_scrub(self, name: Optional[str]) -> bool:
        """Live-park during a strip scrub. Does **not** emit rebuild.

        ``name=None`` (the end pad) parks idle — every feature built.
        False when no scrub is open, the name is unknown, or the
        playhead is already there. Part undo is not touched.
        """
        if self._timeline_scrub_origin is _NO_SCRUB:
            return False
        if self._part is None:
            return False
        if name == '':
            name = None
        if name is None:
            if self._rollback_name is None:
                return False
            self._part.clear_rollback(record=False)
            self._rollback_name = None
            self._paint_scrub_chrome()
            return True
        feature = self._feature_named(name)
        if feature is None:
            return False
        if name == self._rollback_name:
            return False
        self._part.rollback_to(feature, record=False)
        self._rollback_name = name
        self._paint_scrub_chrome()
        return True

    def finish_timeline_scrub(self) -> bool:
        """Commit a strip scrub: one rebuild, one ``tree_rollback``.

        False when nothing moved (including drag-away-and-back). The
        #719 bar drag still rebuilds on every preview; this path does
        not.
        """
        if self._timeline_scrub_origin is _NO_SCRUB:
            return False
        origin = self._timeline_scrub_origin
        self._timeline_scrub_origin = _NO_SCRUB
        current = self._rollback_name
        if origin == current:
            self.rollback_gesture_finished.emit()
            return False
        self._rebuild_tree()
        self._update_rollback_label()
        if current:
            self.select_feature(current)
        self.rebuild_requested.emit()
        self._chrome.push(
            'tree_rollback',
            undo=lambda n=origin: self._restore_rollback(n),
            redo=lambda n=current: self._restore_rollback(n),
        )
        self.rollback_gesture_finished.emit()
        return True

    def _paint_scrub_chrome(self) -> None:
        """Update census + strip playhead during a scrub. No tree rebuild."""
        active, total = self.rollback_census()
        if self._rollback_name is not None:
            self._rollback_label.setText(
                f'⏸ {active}/{total} · {self._rollback_name}')
            self._rebuild_all_btn.show()
        else:
            self._rollback_label.setText(
                f'⏸ {active}/{total} · click a marker')
            self._rebuild_all_btn.hide()
        self._step_back_btn.setEnabled(self.can_rollback_step(-1))
        self._step_fwd_btn.setEnabled(self.can_rollback_step(1))
        self._timeline_strip.preview_playhead(self._rollback_name)

    def timeline_play_step(self, *, record: bool = True) -> bool:
        """Advance the history player one feature.

        Idle starts at the *first* feature. That is the measurable
        difference from :meth:`rollback_step` ``-1``, which parks idle
        on the last feature. The last play step clears the bar.
        """
        view = self.feature_timeline_view()
        nxt = timeline_play_step(view)
        if nxt == view:
            return False
        if nxt.playhead is None:
            return self.clear_rollback_bar(record=record)
        return self.rollback_to_feature(nxt.playhead_name(), record=record)

    def timeline_restart(self, *, record: bool = True) -> bool:
        """Park the playhead on the first feature."""
        nxt = timeline_restart(self.feature_timeline_view())
        name = nxt.playhead_name()
        if not name:
            return False
        if name == self._rollback_name:
            return False
        return self.rollback_to_feature(name, record=record)

    def _on_item_hovered(self, item, _column) -> None:
        data = item.data(0, Qt.ItemDataRole.UserRole) if item is not None else None
        if data and data[0] in ('feature', 'idle_sketch'):
            self.feature_hovered.emit(data[1].name)

    def set_edit_marks(self, marks: Mapping[str, str]) -> None:
        """Paint first-divergence / silent-interior / failed onto rows.

        Names that are not on the after tree (a removal) are ignored.
        An empty mapping clears every mark. Survives ``load_part`` so a
        suppress toggle does not wipe the last report.
        """
        self._edit_marks = dict(marks)
        self._paint_edit_marks()

    def clear_edit_marks(self) -> None:
        self.set_edit_marks({})

    def edit_mark(self, name: str) -> Optional[str]:
        """The mark kind on ``name``, or None when the row is unmarked."""
        mark = self._edit_marks.get(name)
        return mark or None

    def selected_feature_name(self) -> Optional[str]:
        item = self._tree.currentItem()
        if item is None:
            return None
        data = item.data(0, Qt.ItemDataRole.UserRole)
        if data and data[0] in ('feature', 'idle_sketch'):
            return data[1].name
        return None

    def selected_feature_node(self):
        """The FeatureNode on the current row, or None.

        Object identity, not a name lookup. Extruded Boss/Base uses
        this so two sketches cannot be confused (#3235).
        """
        item = self._tree.currentItem()
        if item is None:
            return None
        data = item.data(0, Qt.ItemDataRole.UserRole)
        if data and data[0] == 'feature':
            return data[1]
        return None

    def selected_feature_names(self) -> tuple:
        """Every selected feature row, in tree order. Empty if none."""
        names = [
            feature.name
            for item, feature in self._feature_rows()
            if item.isSelected()
        ]
        names.extend(
            row.name
            for item, row in self._idle_rows()
            if item.isSelected()
        )
        return tuple(names)

    def _announce_tree_selection(self) -> None:
        """``itemSelectionChanged`` only — a clear emits empty (R2)."""
        self.tree_selection_changed.emit(self.selected_feature_names())

    def _clear_selection_if_empty(self, pos) -> None:
        """Clear when ``itemAt(pos)`` is None. ``SingleSelection`` does not.

        A press that starts or continues a rollback-bar drag must not
        clear the current feature selection (UI 5371093158). This runs
        before the ``_bar_drag_origin is _NO_DRAG`` eventFilter check.
        """
        if self._bar_drag_origin is not _NO_DRAG:
            return
        item = self._tree.itemAt(pos)
        if item is not None:
            return
        viewport = self._tree.viewport()
        child = viewport.childAt(pos) if viewport is not None else None
        if child is not None and child.objectName() == 'rollback_bar_handle':
            return
        self._tree.clearSelection()
        self._tree.setCurrentItem(None)

    # ── Rename ────────────────────────────────────────────────────────────────

    def rename_message(self) -> str:
        """The inline refusal under the tree, or '' when there is none."""
        note = getattr(self, '_rename_note', None)
        if note is None:
            return ''
        return note.text()

    def rename_editor_open(self) -> bool:
        return self._rename_edit is not None

    def begin_rename(self, name: str, feature=None) -> bool:
        """Open the inline name editor on ``name``.

        False when that row is not on the tree. The editor opens on
        the current text, selected. Enter commits; Esc cancels. A
        duplicate or a blank name stays open and does not emit.
        Renaming a feature to the name it already has closes the
        editor and emits nothing.
        """
        if not name or self._part is None:
            return False
        item, found = self._row_for_rename(name, feature)
        if item is None or found is None:
            return False
        self.cancel_rename()
        # cancel_rename cleared the pointers; the row is still there.
        item, found = self._row_for_rename(name, feature)
        if item is None or found is None:
            return False
        self._tree.setCurrentItem(item)
        edit = QLineEdit(self._tree)
        edit.setObjectName('featureRenameEdit')
        edit.setText(found.name)
        edit.setStyleSheet(
            f'background: {_MANTLE}; color: {_TEXT};'
            f' border: 1px solid {_BLUE}; padding: 0 2px;'
            f" font-family: 'JetBrains Mono', monospace; font-size: 11px;")
        edit.installEventFilter(self)
        self._rename_edit = edit
        self._rename_item = item
        self._rename_feature = found
        self._rename_occurrence = self._occurrence_of(found)
        self._tree.setItemWidget(item, 1, edit)
        edit.setFocus()
        edit.selectAll()
        self._rename_note.hide()
        self._rename_note.setText('')
        return True

    def commit_rename(self) -> bool:
        """Apply the editor text, or keep it open when the name is refused.

        A refusal does not emit, so the window does not rewrite the
        file and does not touch the Part or either undo stack.
        Re-entering while a commit is already applying — Return and
        the focus-out that follows it — does not emit a second time.
        """
        if self._rename_busy:
            return False
        edit = self._rename_edit
        feature = self._rename_feature
        if edit is None or feature is None:
            return False
        from kenforma.ui.feature_name import feature_name_message, names_in_use

        proposed = edit.text()
        current = feature.name
        message = feature_name_message(
            names_in_use(self._part), proposed, current=current)
        if message:
            # setFocus while refusing must not count as leaving the field.
            self._rename_busy = True
            try:
                self._rename_note.setText(message)
                self._rename_note.show()
                edit.setFocus()
                edit.selectAll()
            finally:
                self._rename_busy = False
            return False
        self._rename_busy = True
        try:
            if proposed == current:
                self.cancel_rename()
                return True
            old = current
            occurrence = self._rename_occurrence
            self.cancel_rename()
            self.feature_rename_requested.emit(old, proposed, occurrence)
            return True
        finally:
            self._rename_busy = False

    def _finish_rename_on_focus_out(self) -> None:
        """Commit a good name, or cancel. The editor does not stay open.

        Enter still keeps a duplicate on screen so the sentence can
        be read. Leaving the field does not.
        """
        if self._rename_busy or self._rename_edit is None:
            return
        edit = self._rename_edit
        feature = self._rename_feature
        if feature is None:
            self.cancel_rename()
            return
        from kenforma.ui.feature_name import feature_name_message, names_in_use

        proposed = edit.text()
        message = feature_name_message(
            names_in_use(self._part), proposed, current=feature.name)
        if message or proposed == feature.name:
            self.cancel_rename()
            return
        self.commit_rename()

    def cancel_rename(self) -> None:
        """Close the editor and put the row's label back. No emit."""
        item = self._rename_item
        feature = self._rename_feature
        self._abandon_rename()
        if item is not None and feature is not None:
            try:
                self._set_feature_label(item, feature)
            except RuntimeError:
                pass

    def _abandon_rename(self) -> None:
        """Drop rename state without touching rows (a rebuild is coming)."""
        self._rename_edit = None
        self._rename_item = None
        self._rename_feature = None
        self._rename_occurrence = 0
        note = getattr(self, '_rename_note', None)
        if note is not None:
            note.hide()
            note.setText('')

    def _row_for_rename(self, name: str, feature=None):
        matches = [
            (item, found) for item, found in self._feature_rows()
            if found.name == name
        ]
        if feature is not None:
            for item, found in matches:
                if found is feature:
                    return item, found
        current = self._tree.currentItem()
        for item, found in matches:
            if item is current:
                return item, found
        if matches:
            return matches[0]
        return None, None

    def _occurrence_of(self, feature) -> int:
        """How many earlier features share ``feature``'s name.

        Identity, not the string: two rows named ``Rib1`` are the
        first and the second occurrence. The kernel's feature index
        cannot tell them apart; the list can.
        """
        count = 0
        for other in getattr(self._part, 'features', ()) or ():
            if other is feature:
                return count
            if getattr(other, 'name', None) == getattr(feature, 'name', None):
                count += 1
        return 0

    def _set_feature_label(self, item, feature) -> None:
        dim = self._feature_is_dim(feature)
        label = QLabel(self._feature_label_html(feature, dim=dim))
        label.setStyleSheet('background: transparent; padding: 0 2px;')
        self._decorate_mark_label(label, feature.name)
        self._tree.setItemWidget(item, 1, label)

    def _feature_is_dim(self, feature) -> bool:
        if self._part is None or feature is None:
            return False
        if self._file_suppresses(feature):
            return True
        if id(feature) in getattr(self, '_skip_tips', {}):
            return True
        rb = getattr(self._part, 'rollback_index', None)
        if rb is None:
            return False
        for index, other in enumerate(getattr(self._part, 'features', ()) or ()):
            if other is feature:
                return index > rb
        return False

    def select_feature(self, name: str) -> bool:
        """Select the row for ``name``, scroll to it, and announce it.

        False when there is no such feature row — a removal, a rename,
        or a tree that has not been loaded. The jump a status-bar click
        uses. A second select of the same row is quiet so a mark click
        that already announced does not fire ``feature_selected`` twice.
        """
        if not name:
            return False
        for item, feature in self._feature_rows():
            if feature.name == name:
                already = self._tree.currentItem() is item
                self._tree.setCurrentItem(item)
                self._tree.scrollToItem(item)
                if not already:
                    self.feature_selected.emit(name)
                return True
        for item, row in self._idle_rows():
            if getattr(row, 'name', '') == name:
                already = self._tree.currentItem() is item
                self._tree.setCurrentItem(item)
                self._tree.scrollToItem(item)
                if not already:
                    self.feature_selected.emit(name)
                return True
        return False

    def select_solid(self, name: str = '') -> bool:
        """Select the part-container (body) row.

        ``name`` is the part name a 3D pick emits; empty accepts the
        loaded part. False when there is no solid row. The part-run
        analogue of ``AssemblyView.select_instance``.
        """
        want = name or getattr(self._part, 'name', None) or ''
        for i in range(self._tree.topLevelItemCount()):
            item = self._tree.topLevelItem(i)
            kind = (item.data(0, Qt.ItemDataRole.UserRole) or (None,))[0]
            if kind == 'solid' and (not want or item.text(1) == want):
                self._tree.setCurrentItem(item)
                self._tree.scrollToItem(item)
                return True
        return False

    # ── Tree building ─────────────────────────────────────────────────────────

    def set_subassemblies(self, items) -> None:
        """Show nested ``insert_assembly`` rows on this tree."""
        self._subassemblies = tuple(items or ())
        self._rebuild_tree()

    def subassembly_named(self, name: str):
        """The live SubassemblyInstance for ``name``, or None."""
        for sub in self._subassemblies:
            if getattr(sub, 'name', None) == name:
                return sub
        return None

    def _rebuild_tree(self):
        self._abandon_rename()
        self._tree.clear()
        if self._part is None:
            for sub in self._subassemblies:
                self._add_subassembly_item(sub)
            return

        # Reference planes section
        for plane_name, plane_obj in [
            ('XY Plane', self._part.XY_plane),
            ('XZ Plane', self._part.XZ_plane),
            ('YZ Plane', self._part.YZ_plane),
        ]:
            self._add_plane_item(plane_name, plane_obj)
        for plane in getattr(self._part, 'datum_planes', ()):
            self._add_plane_item(plane.name, plane)

        # Separator
        sep = QTreeWidgetItem(self._tree)
        sep.setFlags(Qt.ItemFlag.NoItemFlags)
        sep.setBackground(1, QBrush(QColor(_OVERLAY)))
        sep.setSizeHint(1, QSize(0, 1))

        # The part-container row (Move) is only useful when it has
        # something to contain: a body, a feature, or an imported
        # insert. A blank File → New part is XY / XZ / YZ only.
        if self._part_has_container_content():
            self._add_solid_item()

        # Feature items. The yellow bar sits *after* the parked
        # feature — later rows stay listed, dimmed, so you can click
        # a marker further down and rebuild more of the tree.
        self._skip_tips = {}
        self._omit_tips = {}
        try:
            from kenforma.part.active import skipped_dependents
            for node, why in skipped_dependents(self._part):
                self._skip_tips[id(node)] = (
                    f"Feature '{node.name}' skipped: {why}")
        except Exception:
            self._skip_tips = {}
        try:
            from kenforma.part.rib import (
                VIEWPORT_PREVIEW_UNAVAILABLE,
                rib_viewport_preview_blocked,
            )
            for node in self._part.features:
                if (getattr(node, 'kind', '') == 'rib'
                        and rib_viewport_preview_blocked(self._part, node)):
                    self._omit_tips[id(node)] = VIEWPORT_PREVIEW_UNAVAILABLE
        except Exception:
            _LOG.debug(
                'rib viewport omit tips skipped', exc_info=True)
            self._omit_tips = {}
        rb = self._part.rollback_index
        for i, f in enumerate(self._part.features):
            dim = self._feature_is_dim(f)
            self._add_feature_item(f, dim=dim)
            if rb is not None and i == rb:
                self._add_rollback_bar_item(rb)
        if rb is None and self._part.features:
            self._add_rollback_bar_item(None)
        for row in getattr(self, '_idle_sketches', ()) or ():
            self._add_idle_sketch_item(row)
        for sub in self._subassemblies:
            self._add_subassembly_item(sub)

    def _part_has_container_content(self) -> bool:
        """True when the part-container row has a feature, body, or insert.

        A blank File → New part has none of those — only XY / XZ / YZ.
        """
        from kenforma.ui.new_document import part_paints_a_solid
        return part_paints_a_solid(self._part)

    def _add_subassembly_item(self, sub) -> 'QTreeWidgetItem':
        """A nested insert — the row that offers Flexible."""
        item = QTreeWidgetItem(self._tree)
        item.setData(0, Qt.ItemDataRole.UserRole, ('subassembly', sub))
        name = getattr(sub, 'name', None) or 'subassembly'
        suffix = '  ·  flexible' if getattr(sub, 'flexible', False) else ''
        item.setText(1, f'{name}{suffix}')
        item.setForeground(1, QBrush(QColor(_TEXT)))
        return item

    def _add_solid_item(self) -> 'QTreeWidgetItem':
        """The finished solid — the part-tree row that offers Move."""
        item = QTreeWidgetItem(self._tree)
        item.setData(0, Qt.ItemDataRole.UserRole, ('solid', self._part))
        name = getattr(self._part, 'name', None) or 'Solid'
        item.setText(1, str(name))
        item.setForeground(1, QBrush(QColor(_TEXT)))
        return item

    def set_chrome_context(
            self, *, in_assembly: bool = False, drawing_doc: bool = False,
            sketch_active: bool = False) -> None:
        """Assembly / drawing / sitting-sketch flags for the solid Move row."""
        self._in_assembly = bool(in_assembly)
        self._drawing_doc = bool(drawing_doc)
        self._sketch_active = bool(sketch_active)

    def solid_move_available(self) -> bool:
        """True when the part-tree solid row should offer Move."""
        if self._part is None or self._in_assembly or self._drawing_doc:
            return False
        if self._sketch_active:
            return False
        if getattr(self._part, 'rollback_index', None) is not None:
            return False
        return True

    def _add_plane_item(self, name: str, plane) -> 'QTreeWidgetItem':
        item = QTreeWidgetItem(self._tree)
        item.setData(0, Qt.ItemDataRole.UserRole, ('plane', plane))

        # Col 0: visibility dot (planes are always "visible" in concept)
        vis_label = QLabel('◉')
        vis_label.setStyleSheet(f'color: {_SUBTEXT}; padding: 0 4px;')
        vis_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._tree.setItemWidget(item, 0, vis_label)

        # Col 1: name
        item.setText(1, name)
        item.setForeground(1, QBrush(QColor(_SUBTEXT)))

        # Col 2: eye button, reflecting the overlay's stored state
        from kenforma.ui.sketch_overlay import plane_is_visible
        eye = self._make_eye_button(plane, plane_is_visible(plane))
        self._tree.setItemWidget(item, 2, eye)

        return item

    def _add_feature_item(self, f: 'FeatureNode', *,
                         dim: bool = False) -> 'QTreeWidgetItem':
        item = QTreeWidgetItem(self._tree)
        item.setData(0, Qt.ItemDataRole.UserRole, ('feature', f))

        # Col 0: suppress toggle — text directly in item (most reliable on Windows)
        self._refresh_suppress_text(item, f)
        if dim:
            item.setForeground(0, QBrush(QColor(_SUBTEXT)))
            item.setForeground(1, QBrush(QColor(_SUBTEXT)))

        # Col 1: kind badge + name as HTML label, plus a DeCAD mark
        # when the last prefix report named this row.
        label = QLabel(self._feature_label_html(f, dim=dim))
        label.setStyleSheet('background: transparent; padding: 0 2px;')
        tip = self._row_tooltip(f)
        if tip:
            label.setToolTip(tip)
        self._decorate_mark_label(label, f.name)
        self._tree.setItemWidget(item, 1, label)

        # Col 2: eye button for sketches and wrapped sections.
        # Datum planes use the plane row above; both default off.
        if f.kind in ('sketch', 'wrapped_section'):
            eye = self._make_eye_button(f, f.visible, session=False)
            self._tree.setItemWidget(item, 2, eye)

        # Col 3: product chrome rollback marker. Distinct from DeCAD.
        marker = self._make_rollback_marker(f)
        self._tree.setItemWidget(item, 3, marker)

        return item

    def _add_idle_sketch_item(self, row) -> 'QTreeWidgetItem':
        """Uncalled ``@part.sketch`` — name + eye, no suppress or rollback."""
        item = QTreeWidgetItem(self._tree)
        item.setData(0, Qt.ItemDataRole.UserRole, ('idle_sketch', row))
        item.setText(0, '')
        label = QLabel(self._feature_label_html(row, dim=False))
        label.setStyleSheet('background: transparent; padding: 0 2px;')
        label.setToolTip(f'{row.name} — unconsumed sketch')
        self._tree.setItemWidget(item, 1, label)
        eye = self._make_eye_button(row, bool(getattr(row, 'visible', True)),
                                    session=False)
        self._tree.setItemWidget(item, 2, eye)
        return item

    def _refresh_suppress_text(self, item: 'QTreeWidgetItem', f: 'FeatureNode'):
        """Set col 0 text + color directly — no widget, maximum compatibility.

        The glyph is the scratchpad. A file suppress does not flip it.
        """
        if f.name in self._suppressed_names:
            item.setText(0, '✗')
            item.setForeground(0, QBrush(QColor(_RED)))
        else:
            item.setText(0, '✓')
            item.setForeground(0, QBrush(QColor(_GREEN)))
        item.setTextAlignment(0, Qt.AlignmentFlag.AlignCenter)

    def _file_suppresses(self, feature) -> bool:
        part = self._part
        if part is None or feature is None:
            return False
        ids = getattr(part, '_file_suppressed_ids', None) or set()
        return id(feature) in ids

    def _row_tooltip(self, feature) -> str:
        if self._file_suppresses(feature):
            return f'{feature.name} is suppressed.'
        omit = getattr(self, '_omit_tips', {}).get(id(feature), '')
        if omit:
            return omit
        return getattr(self, '_skip_tips', {}).get(id(feature), '')

    def _file_suppress_click_text(self, feature) -> str:
        """Column 0 on a file-suppressed row. The glyph does not flip."""
        return f'{feature.name} is suppressed in the file. Use Unsuppress.'

    def _add_rollback_bar_item(self, rb_index):
        """Insert a visual rollback bar after the parked feature."""
        bar = QTreeWidgetItem(self._tree)
        bar.setFlags(Qt.ItemFlag.NoItemFlags)
        bar.setData(0, Qt.ItemDataRole.UserRole, ('rollback_bar', rb_index))
        parked = (
            self._part.features[rb_index].name
            if rb_index is not None and self._part is not None
            else None
        )
        text = (
            f'━━━━ rollback after {parked} ━━━━'
            if parked else
            '━━━━━━━━━ rollback bar ━━━━━━━━━'
        )
        label = QLabel(text)
        label.setStyleSheet(f"""
            color: {_YELLOW};
            background: {_MANTLE};
            font-family: 'JetBrains Mono', monospace;
            font-size: 9px;
            padding: 1px 4px;
        """)
        label.setCursor(Qt.CursorShape.SizeVerCursor)
        label.setToolTip(
            'Drag to park the rollback bar after a feature — not a timeline')
        label.setObjectName('rollback_bar_handle')

        def on_press(_event):
            self.begin_rollback_drag()

        label.mousePressEvent = on_press
        self._tree.setItemWidget(bar, 1, label)

    def _feature_rows(self):
        rows = []
        for i in range(self._tree.topLevelItemCount()):
            item = self._tree.topLevelItem(i)
            data = item.data(0, Qt.ItemDataRole.UserRole)
            if data and data[0] == 'feature':
                rows.append((item, data[1]))
        return rows

    def _idle_rows(self):
        rows = []
        for i in range(self._tree.topLevelItemCount()):
            item = self._tree.topLevelItem(i)
            data = item.data(0, Qt.ItemDataRole.UserRole)
            if data and data[0] == 'idle_sketch':
                rows.append((item, data[1]))
        return rows

    def idle_row_named(self, name: str):
        """The idle-sketch row object for ``name``, or None."""
        for _item, row in self._idle_rows():
            if getattr(row, 'name', '') == name:
                return row
        return None

    def _feature_label_html(self, f: 'FeatureNode', *, dim: bool = False) -> str:
        kind_color = _SUBTEXT if dim else _KIND_COLOR.get(f.kind, _TEXT)
        name_color = _SUBTEXT if dim else _TEXT
        badge = _kind_badge(f.kind)
        mark_html = self._mark_html(self._edit_marks.get(f.name))
        return (
            f'<span style="color:{kind_color};font-size:9px">[{badge}]</span>'
            f' <span style="color:{name_color}">{html.escape(f.name, quote=False)}</span>'
            f'{mark_html}'
        )

    def _mark_kinds(self, mark: Optional[str]):
        if not mark:
            return ()
        found = []
        for part in mark.split('+'):
            if part == _MARK_BOTH:
                found.extend((_MARK_FIRST, _MARK_SILENT))
            elif part in _MARK_GLYPH:
                found.append(part)
        order = (_MARK_FAILED, _MARK_FIRST, _MARK_SILENT)
        return tuple(kind for kind in order if kind in found)

    def _mark_html(self, mark: Optional[str]) -> str:
        parts = []
        for kind in self._mark_kinds(mark):
            glyph, color, _tip = _MARK_GLYPH[kind]
            parts.append(
                f'<span style="color:{color};font-size:12px"> {glyph}</span>')
        return ''.join(parts)

    def _mark_tooltip(self, mark: Optional[str]) -> str:
        tips = [_MARK_GLYPH[kind][2] for kind in self._mark_kinds(mark)]
        return ' · '.join(tips)

    def _decorate_mark_label(self, label, name: str) -> None:
        """Tooltip + hand cursor + click on a DeCAD-marked name."""
        mark = self._edit_marks.get(name)
        tip = self._mark_tooltip(mark)
        label.setToolTip(tip)
        if mark:
            label.setCursor(Qt.CursorShape.PointingHandCursor)
        else:
            label.setCursor(Qt.CursorShape.ArrowCursor)

        def on_click(event, feature_name=name):
            if self._edit_marks.get(feature_name):
                self.edit_mark_activated.emit(feature_name)
            self.select_feature(feature_name)

        label.mousePressEvent = on_click

    def _paint_edit_marks(self) -> None:
        """Refresh name labels after ``_edit_marks`` changed, no rebuild."""
        parked = self._rollback_name
        after = False
        for item, feature in self._feature_rows():
            dim = after
            if parked is not None and feature.name == parked:
                after = True
            label = self._tree.itemWidget(item, 1)
            if label is None:
                continue
            label.setText(self._feature_label_html(feature, dim=dim))
            self._decorate_mark_label(label, feature.name)

    def _feature_name_at(self, viewport_pos) -> Optional[str]:
        """Feature under a tree-viewport point, or None."""
        item = self._tree.itemAt(viewport_pos)
        if item is None:
            return None
        data = item.data(0, Qt.ItemDataRole.UserRole)
        if data and data[0] == 'feature':
            return data[1].name
        return None

    def eventFilter(self, obj, event):
        """Live-snap the bar while a drag is in progress.

        The bar label is rebuilt on every preview, so move/release
        live on the tree viewport (which ``begin_rollback_drag``
        grabs), not on the handle that started it. F2 on the tree
        and Enter / Esc in the rename editor are handled first.
        """
        if obj is self._rename_edit and event.type() == QEvent.Type.FocusOut:
            # A context menu takes focus with this reason. That is not
            # the author leaving the field, so the editor stays open.
            if event.reason() == Qt.FocusReason.PopupFocusReason:
                return False
            self._finish_rename_on_focus_out()
            return False
        if (obj is self._rename_edit
                and event.type() == QEvent.Type.KeyPress):
            # One Return is one rename. Backspace (and every other
            # key) must still repeat, or holding it deletes one
            # character and then nothing.
            if (event.isAutoRepeat()
                    and event.key() in (Qt.Key.Key_Return,
                                        Qt.Key.Key_Enter)):
                return True
            if event.key() == Qt.Key.Key_Escape:
                self.cancel_rename()
                return True
            if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
                self.commit_rename()
                return True
            return False
        if (obj is self._tree and event.type() == QEvent.Type.KeyPress
                and event.key() == Qt.Key.Key_F2):
            name = self.selected_feature_name()
            if name and self.begin_rename(name):
                return True
            return False
        if (obj is self._tree.viewport()
                and event.type() == QEvent.Type.MouseButtonPress
                and event.button() == Qt.MouseButton.LeftButton):
            # Before the rollback-bar drag check. A bar-drag press
            # keeps the selection (_clear_selection_if_empty guards).
            self._clear_selection_if_empty(event.position().toPoint())
        if self._bar_drag_origin is _NO_DRAG:
            return False
        if obj is not self._tree.viewport():
            return False
        etype = event.type()
        if etype == QEvent.Type.MouseMove:
            pos = event.position().toPoint()
            name = self._feature_name_at(pos)
            if name is not None:
                self.preview_rollback_at(name)
            return False
        if etype == QEvent.Type.MouseButtonRelease:
            pos = event.position().toPoint()
            name = self._feature_name_at(pos)
            if name is not None:
                self.preview_rollback_at(name)
            elif self._drop_is_past_last_feature(pos):
                self.preview_rollback_at(None)
            self.finish_rollback_drag()
            return False
        return False

    def _drop_is_past_last_feature(self, viewport_pos) -> bool:
        """True when the point sits below the last feature row."""
        last = None
        for item, _feature in self._feature_rows():
            last = item
        if last is None:
            return False
        rect = self._tree.visualItemRect(last)
        return viewport_pos.y() > rect.bottom()

    # ── Button factories ──────────────────────────────────────────────────────

    def _make_chrome_button(self, text: str, tooltip: str) -> 'QToolButton':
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

    def _make_suppress_button(self, feature: 'FeatureNode') -> 'QLabel':
        """
        Suppress toggle — clickable QLabel with explicit font.
        Uses QFont with explicit point size set before family to avoid -1 size bug.
        """
        from PyQt6.QtGui import QFont, QFontDatabase
        lbl = QLabel()
        lbl.setFixedSize(32, 24)
        lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)

        # Explicit font — never inherit the broken -1 size from parent
        f = QFont()
        f.setPointSize(14)
        families = QFontDatabase.families()
        for candidate in ('Segoe UI', 'Arial', 'Helvetica'):
            if candidate in families:
                f.setFamily(candidate)
                break
        lbl.setFont(f)

        self._update_suppress_btn(lbl, feature.suppressed)
        def on_click(event, feat=feature, label=lbl):
            self._toggle_suppress(feat, label)
        lbl.mousePressEvent = on_click
        lbl.setCursor(Qt.CursorShape.PointingHandCursor)
        return lbl

    def _update_suppress_btn(self, lbl: 'QLabel', suppressed: bool):
        if suppressed:
            lbl.setText('✗')
            lbl.setStyleSheet(f'QLabel {{ color: {_RED}; background: transparent; }}')
            lbl.setToolTip('Suppressed — click to restore')
        else:
            lbl.setText('✓')
            lbl.setStyleSheet(f'QLabel {{ color: {_GREEN}; background: transparent; }}')
            lbl.setToolTip('Active — click to suppress')

    def _make_rollback_marker(self, feature: 'FeatureNode') -> 'QLabel':
        """Clickable ⏸ on a feature row — the product chrome path."""
        from PyQt6.QtGui import QFont
        lbl = QLabel('⏸')
        lbl.setFixedSize(22, 22)
        lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lbl.setCursor(Qt.CursorShape.PointingHandCursor)
        parked = self._rollback_name == feature.name
        color = _YELLOW if parked else _SUBTEXT
        lbl.setStyleSheet(
            f'QLabel {{ color: {color}; background: transparent; }}')
        lbl.setToolTip(
            f'Rebuild from "{feature.name}" — later features stay out'
            if not parked else
            f'Rebuilding from "{feature.name}" — click Rebuild all to restore'
        )
        font = QFont()
        font.setPointSize(11)
        lbl.setFont(font)

        def on_click(event, name=feature.name):
            self.rollback_to_feature(name)

        lbl.mousePressEvent = on_click
        return lbl

    def _make_eye_button(self, target, visible: bool, *,
                         session: bool | None = None) -> 'QToolButton':
        if session is None:
            session = self._eye_is_session(target)
        btn = QToolButton()
        btn.setFixedSize(22, 22)
        btn.setCheckable(True)
        btn.setChecked(visible)
        # Explicit font — prevents -1 point size inheritance from parent widget
        from PyQt6.QtGui import QFont
        _ef = QFont()
        _ef.setPointSize(12)
        btn.setFont(_ef)
        self._update_eye_btn(btn, visible, session=session)
        btn.setStyleSheet('QToolButton { border: none; background: transparent; }')
        btn.clicked.connect(lambda checked, t=target, b=btn:
                            self._toggle_visibility(t, b))
        return btn

    @staticmethod
    def _eye_is_session(target) -> bool:
        kind = str(getattr(target, 'kind', '') or '')
        return kind not in ('sketch', 'wrapped_section', 'idle_sketch')

    def _update_eye_btn(self, btn: 'QToolButton', visible: bool, *,
                        session: bool | None = None):
        if session is None:
            session = getattr(btn, '_eye_session', True)
        else:
            btn._eye_session = bool(session)
        if visible:
            btn.setText('👁')
            btn.setStyleSheet(f'QToolButton {{ border: none; background: transparent; color: {_BLUE}; font-size: 12px; }}')
            btn.setToolTip(eye_tooltip(True, session=bool(session)))
        else:
            btn.setText('◌')
            btn.setStyleSheet(f'QToolButton {{ border: none; background: transparent; color: {_SUBTEXT}; font-size: 12px; }}')
            btn.setToolTip(eye_tooltip(False, session=bool(session)))

    # ── Interactions ──────────────────────────────────────────────────────────

    def _toggle_suppress(self, feature: 'FeatureNode', item: 'QTreeWidgetItem',
                         *, kind: str = 'tree_suppress'):
        # Scratchpad / chrome. Flip the flag; do not call Part.suppress
        # or Part.unsuppress — those push Part._undo_stack, and viewport
        # Ctrl+Z would rewind the hide instead of the last program edit.
        # Chrome-focus Ctrl+Z rewinds ChromeUndoStack.
        self._apply_suppress(
            feature, not feature.suppressed, item=item,
            record=True, kind=kind)

    def _apply_suppress(self, feature: 'FeatureNode', suppressed: bool,
                        item=None, *, record: bool = False,
                        kind: str = 'tree_suppress') -> None:
        """Write the scratchpad flag. Never ``Part.suppress``."""
        name = feature.name
        before = bool(feature.suppressed)
        after = bool(suppressed)
        feature.suppressed = after
        if after:
            self._suppressed_names.add(name)
        else:
            self._suppressed_names.discard(name)
        live = self._feature_named(name) or feature
        live.suppressed = after
        row = item if self._is_tree_item(item) else self._item_for_name(name)
        if row is not None:
            self._refresh_suppress_text(row, live)
        self.rebuild_requested.emit()
        if record and before != after:
            self._chrome.push(
                kind,
                undo=lambda n=name, v=before: self._restore_suppress_by_name(n, v),
                redo=lambda n=name, v=after: self._restore_suppress_by_name(n, v),
            )

    def _restore_suppress_by_name(self, name: str, suppressed: bool) -> None:
        feature = self._feature_named(name)
        if feature is None:
            if suppressed:
                self._suppressed_names.add(name)
            else:
                self._suppressed_names.discard(name)
            return
        self._apply_suppress(feature, suppressed, record=False)

    def _feature_named(self, name: str):
        for _, feature in self._feature_rows():
            if feature.name == name:
                return feature
        if self._part is not None:
            for feature in self._part.features:
                if feature.name == name:
                    return feature
        return None

    def _item_for_name(self, name: str):
        for item, feature in self._feature_rows():
            if feature.name == name:
                return item
        for item, row in self._idle_rows():
            if getattr(row, 'name', '') == name:
                return item
        return None

    @staticmethod
    def _is_tree_item(item) -> bool:
        return item is not None and hasattr(item, 'setText') and hasattr(
            item, 'setForeground')

    def _toggle_visibility(self, target, btn: 'QToolButton'):
        # Visibility stays outside undo (tree eye, Show All).
        visible = self._visibility_of(target)
        self._apply_visibility(
            target, not visible, btn=btn, record=False)

    def _visibility_of(self, target) -> bool:
        if hasattr(target, 'visible'):
            return bool(target.visible)
        from kenforma.ui.sketch_overlay import plane_is_visible
        return plane_is_visible(target)

    def _apply_visibility(self, target, visible: bool, btn=None,
                          *, record: bool = False,
                          kind: str = 'visibility') -> None:
        before = self._visibility_of(target)
        after = bool(visible)
        if hasattr(target, 'visible'):
            target.visible = after
        else:
            # A ReferencePlane is a frozen dataclass, so its visibility
            # cannot live on the object — writing to it raised
            # FrozenInstanceError out of this slot. The overlay owns the
            # state instead; see kenforma.ui.sketch_overlay.
            from kenforma.ui.sketch_overlay import set_plane_visible
            set_plane_visible(target, after)
        if btn is not None:
            self._update_eye_btn(btn, after)
            if hasattr(btn, 'setChecked'):
                btn.setChecked(after)
        live = self._eye_button_for(target)
        if live is not None and live is not btn:
            self._update_eye_btn(live, after)
            if hasattr(live, 'setChecked'):
                live.setChecked(after)
        self.visibility_changed.emit(target, after)
        if record and before != after:
            self._chrome.push(
                kind,
                undo=lambda t=target, v=before, b=btn: self._apply_visibility(
                    t, v, btn=b, record=False),
                redo=lambda t=target, v=after, b=btn: self._apply_visibility(
                    t, v, btn=b, record=False),
            )

    def _eye_button_for(self, target):
        """The live eye on ``target``'s row, or None."""
        tname = getattr(target, 'name', None)
        for i in range(self._tree.topLevelItemCount()):
            item = self._tree.topLevelItem(i)
            data = item.data(0, Qt.ItemDataRole.UserRole)
            if not data:
                continue
            obj = data[1]
            if obj is target or (tname and getattr(obj, 'name', None) == tname):
                return self._tree.itemWidget(item, 2)
        return None

    def _on_item_clicked(self, item: 'QTreeWidgetItem', col: int):
        data = item.data(0, Qt.ItemDataRole.UserRole)
        if not data:
            return
        if data[0] == 'plane':
            from kenforma.ui.sketch_plane_command import pick_key_for_plane
            key = pick_key_for_plane(data[1])
            if key:
                self.plane_selected.emit(key)
            return
        if data[0] == 'idle_sketch':
            self.feature_selected.emit(data[1].name)
            return
        if data[0] == 'feature':
            f = data[1]
            if col == 0:
                # Col 0 is the scratchpad. A file suppress stays.
                if self._file_suppresses(f):
                    self.status_requested.emit(
                        self._file_suppress_click_text(f))
                    return
                self._toggle_suppress(f, item, kind='tree_toggle')
            elif col == 3:
                self.rollback_to_feature(f.name)
            elif self._edit_marks.get(f.name):
                self.edit_mark_activated.emit(f.name)
                self.select_feature(f.name)
            else:
                self.feature_selected.emit(f.name)

    def _on_item_activated(self, item: 'QTreeWidgetItem', col: int):
        """Enter / double-click: DeCAD jump, or the edit dialog."""
        data = item.data(0, Qt.ItemDataRole.UserRole)
        if not data or data[0] != 'feature':
            return
        feature = data[1]
        name = feature.name
        if self._edit_marks.get(name):
            self.edit_mark_activated.emit(name)
            self.select_feature(name)
            return
        if is_editable_feature(feature) or str(
                getattr(feature, 'kind', '') or '') in (
                'sketch', 'wrapped_section'):
            self.feature_edit_requested.emit(name)
            self.select_feature(name)

    def can_reorder_feature(self, feature, delta: int) -> bool:
        """Whether ``feature`` has a neighbour in the ``delta`` direction.

        Tree-position only. The window still refuses a climb that
        would use a name before it is defined — that needs the file.
        """
        if self._part is None or feature is None or delta not in (-1, 1):
            return False
        names = [f.name for f in getattr(self._part, 'features', ()) or ()]
        try:
            index = names.index(getattr(feature, 'name', None))
        except ValueError:
            return False
        dest = index + delta
        return 0 <= dest < len(names)

    def _context_actions(self, feature) -> list:
        """``(key, label)`` rows for the feature context menu.

        Edit is the product path for a hole, extrude, fillet,
        revolve, chamfer, loft, draft, or shell this slice can rewrite.
        Move up / down rewrite build order in the ``.kenforma``.
        Rollback stays below a separator — it is the #642 chrome,
        not an edit-feature dialog and not a reorder.
        """
        rows = []
        kind = str(getattr(feature, 'kind', '') or '')
        if kind in ('sketch', 'wrapped_section'):
            rows.append(('edit', f'Edit Sketch "{feature.name}"'))
        else:
            label = edit_action_label(feature)
            if label:
                rows.append(('edit', label))
        if kind in ('sketch', 'wrapped_section'):
            rows.append(('hide', 'Hide'))
        if kind == 'sketch':
            rows.append(('import_dxf', 'Import DXF…'))
        from kenforma.ui.feature_suppress import menu_label
        rows.append((
            'suppress',
            menu_label(feature.name, file_suppressed=self._file_suppresses(feature)),
        ))
        rows.append(('rename', f'Rename "{feature.name}"…'))
        rows.append(('move_up', f'Move "{feature.name}" up'))
        rows.append(('move_down', f'Move "{feature.name}" down'))
        rows.append(('rollback', f'⏸ Rebuild from "{feature.name}"'))
        if self._rollback_name:
            rows.append(('clear', '▶ Rebuild all'))
        from kenforma.ui.feature_tree_menu import order_tree_actions
        return order_tree_actions(rows)

    def _context_menu_sections(self, feature) -> list:
        """Grouped rows for the feature menu. Empty groups are omitted."""
        from kenforma.ui.grouped_menu import (
            group_menu_items, group_of_tree_action,
        )
        return group_menu_items(
            self._context_actions(feature), group_of_tree_action)

    def _solid_context_sections(self) -> list:
        from kenforma.ui.grouped_menu import (
            group_menu_items, group_of_tree_action,
        )
        return group_menu_items(
            self._solid_context_actions(), group_of_tree_action)

    def _solid_context_actions(self) -> list:
        """``(key, label)`` rows for the part-tree solid."""
        if not self.solid_move_available():
            return []
        return [('move_triad', 'Move')]

    def _menu_style(self) -> str:
        return """
            QMenu { background: #1e1e2e; color: #cdd6f4;
                     border: 1px solid #313244; font-size: 11px; }
            QMenu::item:selected { background: #313244; }
        """

    def _fill_tree_menu(self, menu, sections, feature=None) -> list:
        """Fill ``menu`` from grouped sections. No widget-pointer cache."""
        from PyQt6.QtCore import Qt

        from kenforma.ui.feature_tree_menu import move_disabled_reason
        from kenforma.ui.grouped_menu import fill_grouped_menu

        menu.setToolTipsVisible(True)
        menu.setAttribute(Qt.WidgetAttribute.WA_AlwaysShowToolTips, True)
        actions = []
        names = [
            f.name for f in getattr(self._part, 'features', ()) or ()]

        def add_item(menu, row):
            key, label = row
            action = menu.addAction(label)
            if key == 'hide':
                action.setCheckable(True)
                shown = True
                if feature is not None:
                    shown = self._visibility_of(feature)
                action.setChecked(not bool(shown))
            if key == 'flexible':
                action.setCheckable(True)
                action.setChecked(bool(getattr(feature, 'flexible', False)))
            if feature is not None and key in ('move_up', 'move_down'):
                delta = -1 if key == 'move_up' else 1
                action.setEnabled(self.can_reorder_feature(feature, delta))
                if not action.isEnabled():
                    try:
                        index = names.index(getattr(feature, 'name', None))
                    except ValueError:
                        index = -1
                    action.setToolTip(move_disabled_reason(
                        index=index, count=len(names), delta=delta))
            actions.append((key, action))

        fill_grouped_menu(menu, sections, add_item, headers=False)
        return actions

    def _solid_context_menu(self, pos):
        from PyQt6.QtWidgets import QMenu
        sections = self._solid_context_sections()
        if not sections:
            return
        menu = QMenu(self)
        menu.setStyleSheet(self._menu_style())
        actions = self._fill_tree_menu(menu, sections)
        picked = menu.exec(self._tree.viewport().mapToGlobal(pos))
        for key, act in actions:
            if picked is act and key == 'move_triad':
                self.move_requested.emit()
                return

    def _idle_sketch_context_menu(self, pos, row) -> None:
        """Hide / Show only — an uncalled sketch is not a feature yet."""
        from PyQt6.QtWidgets import QMenu

        menu = QMenu(self)
        menu.setStyleSheet(self._menu_style())
        visible = self._visibility_of(row)
        hide = menu.addAction('Hide')
        hide.setCheckable(True)
        hide.setChecked(not bool(visible))
        picked = menu.exec(self._tree.viewport().mapToGlobal(pos))
        if picked is hide:
            self._toggle_visibility(row, self._eye_button_for(row))

    def _on_context_menu(self, pos):
        """Right-click → Edit / Hide / Suppress / Move / Rollback."""
        from PyQt6.QtWidgets import QMenu
        item = self._tree.itemAt(pos)
        if item is None:
            return
        data = item.data(0, Qt.ItemDataRole.UserRole)
        if data and data[0] == 'subassembly':
            self._subassembly_context_menu(pos, data[1])
            return
        if self._part is None:
            return
        if data and data[0] == 'solid':
            self._solid_context_menu(pos)
            return
        if data and data[0] == 'idle_sketch':
            self._idle_sketch_context_menu(pos, data[1])
            return
        if not data or data[0] != 'feature':
            return
        feature = data[1]

        menu = QMenu(self)
        menu.setStyleSheet(self._menu_style())
        actions = self._fill_tree_menu(
            menu, self._context_menu_sections(feature), feature)

        picked = menu.exec(self._tree.viewport().mapToGlobal(pos))
        chosen_key = None
        for key, act in actions:
            if picked == act:
                chosen_key = key
                break
        if chosen_key == 'edit':
            self.feature_edit_requested.emit(feature.name)
        elif chosen_key == 'rename':
            self.begin_rename(feature.name, feature=feature)
        elif chosen_key == 'hide':
            self._toggle_visibility(feature, self._eye_button_for(feature))
        elif chosen_key == 'move_up':
            self.feature_reorder_requested.emit(feature.name, -1)
        elif chosen_key == 'move_down':
            self.feature_reorder_requested.emit(feature.name, 1)
        elif chosen_key == 'suppress':
            self.feature_suppress_requested.emit(feature.name)
        elif chosen_key == 'import_dxf':
            self.dxf_import_requested.emit(feature.name)
        elif chosen_key == 'rollback':
            self.rollback_to_feature(feature.name)
        elif chosen_key == 'clear':
            self.clear_rollback_bar()

    def _subassembly_context_sections(self, sub) -> list:
        from kenforma.ui.feature_tree_menu import order_tree_actions
        from kenforma.ui.grouped_menu import (
            group_menu_items, group_of_tree_action,
        )
        return group_menu_items(
            order_tree_actions([('flexible', 'Flexible')]),
            group_of_tree_action)

    def _subassembly_context_menu(self, pos, sub) -> None:
        from PyQt6.QtWidgets import QMenu

        menu = QMenu(self)
        menu.setStyleSheet(self._menu_style())
        actions = self._fill_tree_menu(
            menu, self._subassembly_context_sections(sub), sub)
        picked = menu.exec(self._tree.viewport().mapToGlobal(pos))
        for key, act in actions:
            if picked is act and key == 'flexible':
                self.subassembly_flexible_requested.emit(
                    str(getattr(sub, 'name', '') or ''))
                return

    def trigger_subassembly_flexible(self, name: str) -> bool:
        """Dispatch Flexible for tests. True when the row exists."""
        sub = self.subassembly_named(name)
        if sub is None:
            return False
        self.subassembly_flexible_requested.emit(str(sub.name))
        return True

    def _update_rollback_label(self):
        if self._part is None:
            self._rollback_chrome.hide()
            self._rebuild_all_btn.hide()
            self._step_back_btn.hide()
            self._step_fwd_btn.hide()
            self._timeline_strip.clear()
            self._timeline_strip.hide()
            return
        self._rollback_chrome.show()
        self._refresh_timeline_strip()
        self._step_back_btn.show()
        self._step_fwd_btn.show()
        active, total = self.rollback_census()
        rb = self._part.rollback_index
        if rb is not None:
            rb_name = self._part.features[rb].name
            self._rollback_name = rb_name
            self._rollback_label.setText(f'⏸ {active}/{total} · {rb_name}')
            self._rebuild_all_btn.show()
        else:
            self._rollback_label.setText(
                f'⏸ {active}/{total} · click a marker')
            self._rebuild_all_btn.hide()
        self._step_back_btn.setEnabled(self.can_rollback_step(-1))
        self._step_fwd_btn.setEnabled(self.can_rollback_step(1))

    def _refresh_timeline_strip(self) -> None:
        """Repaint the FreeCAD-style strip from the current part."""
        if self._part is None or not self._part.features:
            self._timeline_strip.clear()
            self._timeline_strip.hide()
            return
        self._timeline_strip.load_timeline(feature_timeline(self._part))
        self._timeline_strip.show()

    def refresh(self):
        """Rebuild the tree from current part state."""
        if self._part:
            self._rebuild_tree()
            self._update_rollback_label()
