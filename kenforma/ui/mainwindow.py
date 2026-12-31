"""
kenforma.ui.mainwindow
======================
KenformaMainWindow — primary application window.

Save model
----------
A new document does not write the designs folder. File → Save asks for a path,
starting in the projects directory (``~/kenforma-designs``) with a
suggested name. That is the only time a file appears there.

Crash recovery, once the editor holds text, writes that text to the
platform cache — not the designs folder — and removes the file when
the document is saved, replaced with File → New, or cleanly closed.
It never writes a zero-byte file, and it never writes the designs
folder for an untitled document, empty or not. Empty
``unsaved_*.kenforma`` placeholders used to land there on startup,
File → New, and File → Close, and nothing removed them.

Autosave flow:
    keystroke → 500ms debounce → recovery write when the document is
    untitled and has text, whether or not Auto is checked.
    Auto checked → that same pause also runs the model. A named file
    is saved first, the way Ctrl+S does; the run builds the editor
    either way. An untitled document is not saved and is not asked
    to Save As.

**Nothing here commits.** Andrew's decision of 2026-09-09: no automatic
git commits anywhere. Autosave used to make a silent one on every run,
and closing the window made another ("session end", removed in #274) —
so an author's history filled with commits they did not ask for, in
whatever repository the open file happened to sit in, with no way to
say no and nothing on screen to say it had happened. Committing is
something an author does on purpose.

Named commit:
    Ctrl+Shift+G → single-line prompt → git commit with real message

That is the only thing in this window that commits.

Layout
------
┌────────────────────────────────────────────────────────────────────┐
│  Menu bar                                                          │
│  Tool bar  icon+stem ≤12  [New][Sketch][Mate][Draw][Search]       │
├──────────────────────────┬──────────────────┬──────────────────────┤
│   KenformaEditor         │ KenformaViewport │  Named faces │ Suggest│
│   (QScintilla)           │ (feature tree +  │  dimensions — tabbed  │
│                          │  OpenGL R2)      │  docks, right edge    │
├──────────────────────────┴──────────────────┴──────────────────────┤
│  Status bar  [DOF: 4]  [Solve: 2.1ms]  [UNCONTROLLED]             │
└────────────────────────────────────────────────────────────────────┘
"""

from __future__ import annotations

import subprocess
import tempfile
import time
from datetime import datetime
from dataclasses import replace
from pathlib import Path
from typing import Optional

try:
    from PyQt6.QtWidgets import (
        QMainWindow, QSplitter, QWidget, QVBoxLayout,
        QToolBar, QFileDialog, QMessageBox, QLabel, QInputDialog,
        QMenu, QDialog, QTextEdit, QDialogButtonBox, QDockWidget,
        QApplication, QSizePolicy,
    )
    from PyQt6.QtCore import Qt, QTimer, pyqtSignal, QSettings, QEvent, QByteArray
    from PyQt6.QtGui import QAction, QActionGroup, QKeySequence, QCursor, QShortcut
except ImportError:
    raise ImportError("PyQt6 required — pip install PyQt6 PyQt6-QScintilla")


#: Sentinel so the first findings callback (including ``None``) refreshes.
_FINDINGS_UNSET = object()

#: "There is no index for this face", as distinct from ``None``, which
#: since #250 is an index in its own right — the one a part run passes to
#: ``set_highlight_face`` to mean "one body, no instance table".
_NO_INDEX = object()

#: Ctrl+? keyboard sheet. Rows live in
#: :mod:`kenforma.ui.shortcut_sheet`. Outside a drawing the dialog
#: paints this constant. A drawing omits chords that do not apply.
from kenforma.ui.shortcut_sheet import SHORTCUT_SHEET_HTML
from kenforma.ui.primary_chrome import (
    CHORD_CLOSE,
    CHORD_CODE_EDITOR,
    CHORD_COMMIT,
    CHORD_FEATURE_DAG,
    CHORD_FIT,
    CHORD_HELP,
    CHORD_HOLE,
    CHORD_HOME,
    CHORD_INSERT,
    CHORD_INTERFERENCE,
    CHORD_JARVIS,
    CHORD_MATE,
    CHORD_MATE_DISTANCE,
    CHORD_NAMED_FACES,
    CHORD_PALETTE,
    CHORD_PALETTE_VIEW,
    CHORD_PMI,
    CHORD_PRESENTATION,
    CHORD_QUIT,
    CHORD_REDO,
    CHORD_RUN,
    CHORD_RUN_SOLVE,
    CHORD_SAVE_AS,
    CHORD_SUGGEST,
    CHORD_SUPPRESS,
    CHORD_TOGGLE_VIEWPORT,
    CHORD_UNDO,
)


def _git_refusal(completed) -> str:
    """The line of a failed git command worth showing the user.

    Real errors go to stderr and are one line, so its first line wins
    when there is one. Otherwise the reason is on stdout, where it is
    the *last* line rather than the first::

        On branch master              <- boilerplate
        nothing to commit, working tree clean

    Taking the first line of stdout gives "On branch master", which
    tells the user nothing about why their commit did not happen.
    """
    for line in (completed.stderr or '').splitlines():
        text = line.strip()
        if text:
            return text
    lines = [line.strip() for line in (completed.stdout or '').splitlines()
             if line.strip()]
    if lines:
        return lines[-1]
    return 'git refused the commit'


#: Left pane of the horizontal splitter. A requested width below this
#: is a collapse, not a drag. Dragging stops here. Hiding the editor
#: is View → Show Code Editor, never an accidental drag. 240 is the
#: #2553 floor. #2715 raised a 480 px stand-in after the AI panel
#: left; that is what #3039 could not drag below.
_EDITOR_PANE_MIN_WIDTH = 240
#: Fresh-window opening width. Not the drag floor (240). A 1400 px
#: window on main opened here because the old 480 drag floor clamped
#: the 560 default. #3039 dropped that clamp; without this the editor
#: opened at 365 and the right dock ate the leftover (#3043 A1).
_EDITOR_PANE_OPEN_WIDTH = 480
#: Right-hand tab stack on a fresh window. Hour path's size hint is
#: 274; main leftover was ~284. After #3039 the dock grew to ~483
#: (QA1 A1).
_RIGHT_DOCK_DEFAULT_WIDTH = 274
#: Fresh window, and the fallback when a saved state would come back
#: stuck at zero.
_EDITOR_PANE_DEFAULT_WIDTH = 560
_EDITOR_PANE_DEFAULT_VIEWPORT = 840
#: Held Ctrl+Z auto-repeat must not start one Run per key. 150 ms
#: coalesces a burst; 0 ms only folded presses in one event-loop pass.
ERROR_PANEL_SYNC_MS = 150
#: No remembered width: at least this, or 40% of the splitter, and
#: never under the minimum above.
_EDITOR_PANE_RESTORE_FLOOR = 360
_MAIN_SPLITTER_STATE_KEY = 'mainSplitterState'
_CODE_EDITOR_SHOWN_KEY = 'codeEditorShown'
#: Absolute editor pixels. ``QSplitter.restoreState`` stores a ratio
#: and scales it when the window is not the same width as the save.
_MAIN_SPLITTER_EDITOR_WIDTH_KEY = 'mainSplitterEditorWidth'


def _bool_setting(value, default: bool) -> bool:
    """QSettings' ini backend hands booleans back as ``'true'`` / ``'false'``.

    ``'false'`` is a non-empty string, so ``bool('false')`` is true and
    a pane the user hid would come back. Same reading as the named-faces
    dock.
    """
    if value is None:
        return default
    if isinstance(value, str):
        return value.strip().lower() not in ('false', '0', '')
    return bool(value)


def _int_setting(value, default=None):
    """A stored pixel width, or ``default`` when the value is not one."""
    if value is None or isinstance(value, bool):
        return default
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        return int(value)
    if isinstance(value, str):
        text = value.strip()
        if not text:
            return default
        try:
            return int(text)
        except ValueError:
            return default
    return default


def _byte_array_setting(value):
    """A splitter ``saveState`` blob, or None when the value is not one.

    A string or a number is corrupt. Do not pass it to ``restoreState``:
    a bad blob must not be able to come back as a zero-width editor.
    """
    if value is None:
        return None
    if isinstance(value, QByteArray):
        return None if value.isEmpty() else value
    if isinstance(value, (bytes, bytearray)):
        if not value:
            return None
        return QByteArray(bytes(value))
    return None


def _splitter_sizes_are_unusable(sizes, editor_shown: bool) -> bool:
    """True when a restored layout is the stuck state, or both panes are 0.

    A hidden editor is a saved choice: the viewport holds the width.
    A visible editor under the minimum, or two zero panes, is not —
    that is the layout a drag-to-nothing used to save, and restoring
    it would strand the editor again.
    """
    if sizes is None or len(sizes) < 2:
        return True
    left, right = int(sizes[0]), int(sizes[1])
    if left <= 0 and right <= 0:
        return True
    if editor_shown and left < _EDITOR_PANE_MIN_WIDTH:
        return True
    return False


class KenformaMainWindow(QMainWindow):
    """
    Primary application window.

    Signals
    -------
    document_changed(path)    Emitted when the active file changes.
    run_result_ready(result)  Emitted after a successful runner execution.
    """

    document_changed = pyqtSignal(object)   # Optional[Path]
    run_result_ready = pyqtSignal(object)   # RunResult

    def __init__(self):
        super().__init__()

        # ── Document state ────────────────────────────────────────────────────
        self._file_path: Optional[Path] = None   # None = unsaved / using temp
        # Private warm-start token. Compared by value on each rebuilt
        # Assembly. Reminted when a different document loads.
        import uuid as _uuid
        self._warm_document_id = _uuid.uuid4().hex
        self._temp_path: Optional[Path] = None   # autosave temp file
        # The recovery file actually written. File → New clears
        # _temp_path before _new_temp_file, so this is what still
        # names the file that has to be deleted.
        self._recovery_file: Optional[Path] = None
        self._dirty:     bool           = False
        self._last_part                 = None   # for STEP export
        # Sketch-mode floor: how many source steps this sitting
        # sketch owns. Reset on enter / exit. Editor typing zeroes both.
        self._sketch_undo_depth         = 0
        self._sketch_redo_depth         = 0
        self._sketch_floor_seq          = 0
        self._sketch_session_source     = None
        self._sketch_history_guard      = False
        self._typed_seq                 = 0
        self._typed_redo_seq            = 0
        self._typed_seq_stack: list[int] = []
        self._typed_redo_stack: list[int] = []
        self._typed_group_open          = False
        from kenforma.ui.source_undo import SourceUndoStack
        self._source_undo = SourceUndoStack()
        self._source_undo.on_push = self._clear_chrome_and_typed_redo
        # Edit Sketch entry identity. Bumps on sit; undo floor must
        # still name this function, not the last sketch on the plane.
        self._sketch_entry_seq          = (0, '')
        # Last successful run of the editor buffer, for sketch split.
        # The click plans from this. It does not execute the file again.
        self._sketch_run                = None
        self._sketch_run_source         = None
        self._edit_debug_snapshot       = None   # DeCAD prefix report
        self._edit_debug_report         = None   # last successful diff
        self._edit_debug_jump           = None   # feature name a click lands on
        self._recent_menu: Optional['QMenu'] = None   # populated in _setup_menu

        # ── Run state (Tier 5: Esc cancellation) ───────────────────────────────
        # _run_in_progress is True while _run() is executing. It guards
        # against re-entry (clicking Run while a previous Run is still
        # running would otherwise re-enter _run via the Qt event pump that
        # _should_cancel polls below).
        # _run_cancel_requested is set by keyPressEvent when the user hits
        # Esc; cleared at the start of each _run(). The solver polls the
        # _should_cancel callback every iteration and returns
        # MateSolveResult(cancelled=True) when it sees the flag flip.
        self._run_in_progress     = False
        self._run_cancel_requested = False
        # Undo/redo during a live Run: finish this one, then sync.
        self._rerun_after_source_edit = False
        # closeEvent sets this before Discard/Save returns so a late
        # Run finally cannot re-arm a timer or write (#3212).
        self._closing = False
        # Set while KenformaEditor.event is delivering Ctrl+Z / redo.
        self._history_key_from_editor = False
        # A rollback drag does not start a clash check on every row.
        # The one owed check runs after the gesture, on the pool.
        self._interference_deferred = False
        self._interference_announce = False
        self._interference_restore = None
        self._interference_build_s = None
        self._interference_gesture_tree = None
        self._draft_analysis_picking = False

        # Mate mode before the central widget: that is where the GL
        # widget's faceSelected is connected, and the handler reads
        # self._mate.
        self._setup_mate_mode()
        self._setup_safe_camera_actions()
        self._setup_named_view_actions()
        self._setup_named_face_hud_action()

        self._setup_window()
        # Before the toolbar and the menus: both add these same objects.
        self._setup_shared_actions()
        self._setup_toolbar()
        self._setup_central_widget()
        self._wire_named_view_tab_gate()
        self._setup_command_palette()
        self._setup_statusbar()
        self._setup_named_face_dock()   # before _setup_menu — View owns its toggle
        self._setup_feature_dag_dock()  # ditto — Feature DAG next to Named faces
        self._setup_jarvis_dock()       # ditto — JARVIS tabbed with Named faces
        self._setup_interference_dock()  # ditto — Interference next to those
        self._setup_draft_analysis_dock()  # View ▸ Draft Analysis overlay
        self._setup_configuration_dock()  # ditto — Configurations next to those
        self._setup_explode_dock()      # ditto — Exploded Views next to those
        self._setup_pmi_dock()          # ditto — D7 PMI inspector next to those
        self._setup_hour_path_dock()    # ditto — Hour path tour next to those
        self._setup_presentation_action()  # View ▸ Presentation PMI overlay
        self._setup_mate_distance_action()  # View ▸ Mate distances overlay
        self._setup_axis_triad_action()  # View ▸ Show Axis Triad
        self._setup_sketch_relations_action()  # View ▸ Sketch Relations
        self._setup_sketch_dimensions_action()  # View ▸ Sketch Dimensions
        self._setup_sketches_visibility_actions()  # View ▸ Sketches toggle
        self._setup_drawing_dock()      # ditto — Drawing and View own its actions
        self._setup_drawing_check_dock()
        self._setup_relations_dock()    # Sketch ▸ Display/Delete Relations
        self._pin_right_dock_size_policies()
        self._setup_section_actions()   # ditto — the View menu holds them
        self._setup_sketch_on_plane()   # ditto — View ▸ Sketch on Plane
        self._setup_box_filter()        # ditto — View ▸ Box-select
        self._setup_menu()
        self._setup_timers()
        self._setup_viewport_key_filter()
        # Startup is File → New: origin, datum planes, default template.
        # Not an empty editor with the previous session's tree.
        # _begin_blank_document writes the temp file and the title.
        self._begin_blank_document()

    # ── Window ────────────────────────────────────────────────────────────────

    def _setup_window(self):
        self.setWindowTitle('Kenforma')
        self.resize(1400, 900)
        self.setMinimumSize(900, 600)

    def _setup_shared_actions(self):
        """The commands that appear in both the toolbar and a menu.

        **One QAction per command.** Two QActions carrying the same key
        sequence is ambiguous to Qt, and Qt's answer to an ambiguous
        shortcut is to fire *neither* — it prints ``QAction::event:
        Ambiguous shortcut overload: F5`` and does nothing. Six commands
        were bound twice, once here and once in ``_setup_menu``, so
        Ctrl+N, Ctrl+O, Ctrl+S, Ctrl+W, Ctrl+Shift+G and F5 were all
        dead from the keyboard; the toolbar button and the menu entry
        still worked, which is why it survived. F5 in particular meant
        the mate gesture could not be reached at all, since the whole
        flow starts with a run.

        Built here rather than in either consumer so that neither can
        quietly grow a second copy: the toolbar and the menus add these
        objects, they do not make their own. ``_setup_mate_mode`` and the
        two docks already worked this way — this is that pattern applied
        to the six that did not.

        The labels carry their menu mnemonics (``&New``). A toolbar
        button renders the mnemonic the same way a menu entry does, so
        one text serves both.
        """
        from kenforma.ui.shortcut_registry import (
            explicit_standard_chords, shortcut_sequences,
        )

        promised = explicit_standard_chords()
        specs = [
            ('_new_action',    '&New',      'New',
             QKeySequence.StandardKey.New, self.new_document),
            ('_open_action',   '&Open',     'Open',
             QKeySequence.StandardKey.Open, self.open_document),
            ('_close_action',  '&Close',    None, CHORD_CLOSE,
             self.close_document),
            ('_save_action',   '&Save',     'Save',
             QKeySequence.StandardKey.Save, self.save_document),
            ('_run_action',    'Run',       None, CHORD_RUN,
             self._run_now),
            ('_commit_action', '&Commit…',  None, CHORD_COMMIT,
             self._named_commit),
        ]
        for attr, label, standard_name, standard, slot in specs:
            act = QAction(label, self)
            if standard_name is None:
                act.setShortcut(standard)
            else:
                act.setShortcuts(shortcut_sequences(
                    promised[standard_name], standard,
                ))
            act.triggered.connect(slot)
            setattr(self, attr, act)

        from kenforma.ui.insert_part import (
            INSERT_TITLE, NEW_PART_NOT_BUILT, NEW_PART_TITLE,
        )
        from kenforma.ui.primary_icons import icon_for

        self._insert_part_action = QAction(INSERT_TITLE, self)
        self._insert_part_action.setIcon(icon_for('insert_part'))
        self._insert_part_action.setToolTip(
            'Insert an existing .kenforma part into this assembly')
        self._insert_part_action.triggered.connect(self._insert_part)
        self._insert_new_part_action = QAction(NEW_PART_TITLE, self)
        self._insert_new_part_action.setIcon(icon_for('insert_new_part'))
        self._insert_new_part_action.setEnabled(False)
        self._insert_new_part_action.setToolTip(NEW_PART_NOT_BUILT)
        self._insert_new_part_action.triggered.connect(self._insert_new_part)
        from kenforma.ui.subassembly_emit import INSERT_TITLE as INSERT_ASM_TITLE
        self._insert_assembly_action = QAction(INSERT_ASM_TITLE, self)
        self._insert_assembly_action.setToolTip(
            'Insert an existing .kenforma assembly into this assembly')
        self._insert_assembly_action.triggered.connect(self._insert_assembly)
        from kenforma.ui.dxf_import_dialog import IMPORT_TITLE as DXF_IMPORT_TITLE
        self._import_dxf_action = QAction(DXF_IMPORT_TITLE, self)
        self._import_dxf_action.setToolTip(
            'Import DXF geometry into the selected sketch')
        self._import_dxf_action.triggered.connect(self._import_dxf)
        self._import_dxf_sketch_action = QAction(DXF_IMPORT_TITLE, self)
        self._import_dxf_sketch_action.triggered.connect(self._import_dxf)
        self._insert_chain = []
        self._insert_chain_total = 0
        self._insert_mate_after = False
        self._last_run_source = None
        self._new_part_panel = None
        self._new_part_picking = False
        self._new_part_slot_frame = None

        from kenforma.ui.primary_chrome import PALETTE_HINT, STEM_SEARCH

        # Window QAction so the sheet pin's live-binding walk finds
        # Ctrl+Shift+B. A bare QShortcut is invisible to
        # ``_reachable_actions``.
        self._suppress_action = QAction('&Suppress', self)
        self._suppress_action.setShortcut(CHORD_SUPPRESS)
        self._suppress_action.setShortcutContext(
            Qt.ShortcutContext.WindowShortcut)
        self._suppress_action.setToolTip(
            'Suppress or unsuppress the selected feature')
        self._suppress_action.triggered.connect(
            self._suppress_selected_feature)
        self.addAction(self._suppress_action)

        self._hole_action = QAction('Hole &Wizard', self)
        self._hole_action.setShortcut(CHORD_HOLE)
        self._hole_action.setToolTip('Hole Wizard')
        self._hole_action.triggered.connect(self._place_hole_from_menu)

        self._fillet_action = QAction('&Fillet…', self)
        self._fillet_action.setToolTip('Place a fillet on the selected edge')
        self._fillet_action.triggered.connect(self._place_fillet_from_menu)
        self._shell_action = QAction('S&hell…', self)
        self._shell_action.setToolTip('Shell — pick faces to open')
        self._shell_action.triggered.connect(self._place_shell_from_menu)
        self._chamfer_action = QAction('C&hamfer…', self)
        self._chamfer_action.setToolTip('Place a chamfer on the selected edge')
        self._chamfer_action.triggered.connect(self._place_chamfer_from_menu)

        self._extrude_action = QAction('&Extrude', self)
        self._extrude_action.setToolTip(
            'Extruded Boss/Base — extrude the selected sketch')
        self._extrude_action.triggered.connect(self._place_extrude_from_menu)

        self._rib_action = QAction('Ri&b…', self)
        self._rib_action.setToolTip(
            'Rib — thicken an open sketch to the existing body')
        self._rib_action.triggered.connect(self._place_rib_from_menu)

        from kenforma.geometry.sweep_path import (
            PALETTE_DESCRIPTION, PALETTE_TITLE,
        )
        self._sweep_action = QAction(PALETTE_TITLE, self)
        self._sweep_action.setToolTip(PALETTE_DESCRIPTION)
        self._sweep_action.triggered.connect(self._place_sweep_from_menu)

        self._wrap_action = QAction('&Wrap…', self)
        self._wrap_action.setToolTip(
            'Wrap — emboss or deboss a closed sketch onto a cylindrical face')
        self._wrap_action.triggered.connect(self._place_wrap_from_menu)

        from kenforma.ui.ref_geometry_emit import (
            KIND_AXIS, KIND_CSYS, KIND_PLANE_CURVE, KIND_PLANE_POINTS,
            KIND_POINT, KIND_TITLES,
        )
        self._ref_axis_action = QAction(KIND_TITLES[KIND_AXIS], self)
        self._ref_axis_action.triggered.connect(self._insert_reference_axis)
        self._ref_point_action = QAction(KIND_TITLES[KIND_POINT], self)
        self._ref_point_action.triggered.connect(self._insert_reference_point)
        self._ref_csys_action = QAction(KIND_TITLES[KIND_CSYS], self)
        self._ref_csys_action.triggered.connect(self._insert_reference_csys)
        self._ref_plane_points_action = QAction(
            KIND_TITLES[KIND_PLANE_POINTS], self)
        self._ref_plane_points_action.triggered.connect(
            self._insert_reference_plane_points)
        self._ref_plane_curve_action = QAction(
            KIND_TITLES[KIND_PLANE_CURVE], self)
        self._ref_plane_curve_action.triggered.connect(
            self._insert_reference_plane_curve)

        from kenforma.ui.boundary_dialog import (
            PALETTE_DESCRIPTION as BOUNDARY_DESCRIPTION,
            PALETTE_TITLE as BOUNDARY_TITLE,
        )
        self._boundary_action = QAction(BOUNDARY_TITLE, self)
        self._boundary_action.setToolTip(BOUNDARY_DESCRIPTION)
        self._boundary_action.triggered.connect(self._place_boundary_from_menu)

        self._search_action = QAction('&Command palette', self)
        self._search_action.setShortcut(CHORD_PALETTE)
        self._search_action.setShortcutContext(
            Qt.ShortcutContext.WindowShortcut)
        self._search_action.setToolTip(PALETTE_HINT)
        self._search_action.setIconText(STEM_SEARCH)
        self._search_action.triggered.connect(self._toggle_command_palette)

    def _setup_toolbar(self):
        """Create the primary toolbar; verbs land in ``_populate_primary_toolbar``.

        Sketch / Draw actions are built later (U1 sketch-on-plane, the
        drawing dock). The bar is filled once those objects exist so
        each verb is still one QAction — toolbar and menu share it.
        """
        from PyQt6.QtCore import QSize
        from PyQt6.QtWidgets import QCheckBox

        tb = QToolBar('Main', self)
        tb.setObjectName('primaryToolbar')
        tb.setMovable(False)
        tb.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextUnderIcon)
        tb.setIconSize(QSize(20, 20))
        self.addToolBar(tb)
        self._toolbar = tb

        # Auto-run stays a window-owned toggle (palette + tests). It is
        # not a primary-toolbar verb — Close / Commit / Auto are the
        # long tail Ctrl+K exists for.
        self._auto_run_cb = QCheckBox('Auto', self)
        self._auto_run_cb.setObjectName('autoRunToggle')
        self._auto_run_cb.setToolTip(
            'Auto-run on every edit (debounced 500ms) — F5 to run manually')
        self._auto_run_cb.setChecked(False)
        self._auto_run_cb.setStyleSheet(
            'QCheckBox { color: #a6adc8; padding: 0 4px; font-size: 12px; }'
            'QCheckBox::indicator { width: 13px; height: 13px; }'
        )
        self._auto_run_cb.hide()

    def _populate_primary_toolbar(self) -> None:
        """Icon + one-word stem, ≤12. A drawing keeps five of these."""
        from kenforma.ui.drawing_context import populate_toolbar
        populate_toolbar(self)

    def _setup_command_palette(self) -> None:
        """Ctrl+K always; S only while the 3D view has focus."""
        from kenforma.ui.command_palette import CommandPalette

        self._command_palette = CommandPalette(self)
        self._command_palette.set_recent_provider(
            lambda: self._palette_recent_keys())
        self._command_palette.set_mode_provider(
            lambda: self._palette_mode())
        self._command_palette.set_ran_listener(
            lambda key: self._remember_palette_command(key))
        # Fusion-style S: WidgetWithChildren on the viewport so the
        # editor still types the letter. Not a window QAction — that
        # would steal S from QScintilla.
        self._palette_s_shortcut = QShortcut(
            QKeySequence(CHORD_PALETTE_VIEW), self._viewport)
        self._palette_s_shortcut.setContext(
            Qt.ShortcutContext.WidgetWithChildrenShortcut)
        self._palette_s_shortcut.activated.connect(self._open_command_palette)

        # Home / F only while the 3D view has focus — same shape as S.
        self._home_shortcut = QShortcut(QKeySequence(CHORD_HOME),
                                        self._viewport)
        self._home_shortcut.setContext(
            Qt.ShortcutContext.WidgetWithChildrenShortcut)
        self._home_shortcut.activated.connect(self._activate_home)
        self._fit_shortcut = QShortcut(QKeySequence(CHORD_FIT),
                                       self._viewport)
        self._fit_shortcut.setContext(
            Qt.ShortcutContext.WidgetWithChildrenShortcut)
        self._fit_shortcut.activated.connect(self._activate_fit)

        # I only while the 3D view has focus — same shape as S / F.
        # The editor still types the letter.
        self._insert_face_shortcut = QShortcut(
            QKeySequence(CHORD_INSERT), self._viewport)
        self._insert_face_shortcut.setContext(
            Qt.ShortcutContext.WidgetWithChildrenShortcut)
        self._insert_face_shortcut.activated.connect(self._insert_hud_face)

    def _toggle_command_palette(self) -> None:
        pal = getattr(self, '_command_palette', None)
        if pal is not None and pal.isVisible():
            pal.hide()
            return
        self._open_command_palette()

    def _open_command_palette(self) -> None:
        from kenforma.ui.command_palette import (
            bind_catalog, harvest_menu_commands,
        )

        pal = getattr(self, '_command_palette', None)
        if pal is None:
            return
        try:
            self._remember_undo_focus(QApplication.focusWidget())
        except (AttributeError, RuntimeError, TypeError):
            pass
        # Hide Undo / Redo from this remembered pane, not the Part
        # stack after the search field steals focus.
        try:
            self._refresh_undo_redo_actions()
        except RuntimeError:
            pass
        context = self._ui_context()
        pal.set_commands(bind_catalog(
            self, harvest_menu_commands(self, context=context),
            context=context,
        ))
        pal.open_palette()

    def _ui_context(self) -> str:
        """``drawing`` / ``assembly`` / ``part`` for menus, palette, and chords."""
        from kenforma.ui.drawing_context import ui_context
        return ui_context(self)

    def _activate_fit(self) -> None:
        """F fits the sheet while the Drawing tab is current."""
        from kenforma.ui.drawing_context import activate_fit
        activate_fit(self)

    def _activate_home(self) -> None:
        """Home fits the sheet while the Drawing tab is current."""
        from kenforma.ui.drawing_context import activate_home
        activate_home(self)

    def _palette_mode(self) -> str:
        """Sketch / mate / drawing / part for the blank palette field."""
        from kenforma.ui.primary_chrome import palette_authoring_mode

        path = getattr(self, '_file_path', None)
        drawing = path is not None and Path(path).suffix.lower() == '.kendraw'
        mate = bool(getattr(getattr(self, '_mate', None), 'active', False))
        sketch = bool(getattr(
            getattr(self, '_viewport', None), 'sketch_draw_mode', False))
        return palette_authoring_mode(
            drawing=drawing, mate=mate, sketch=sketch)

    def _palette_recent_keys(self) -> list[str]:
        from kenforma.ui.primary_chrome import (
            RECENT_COMMANDS_SETTING, normalize_recent_keys,
        )

        raw = self._settings().value(RECENT_COMMANDS_SETTING, [])
        return normalize_recent_keys(raw)

    def _remember_palette_command(self, key: str) -> None:
        from kenforma.ui.primary_chrome import (
            RECENT_COMMANDS_SETTING, remember_recent_command,
        )

        keys = remember_recent_command(self._palette_recent_keys(), key)
        settings = self._settings()
        settings.setValue(RECENT_COMMANDS_SETTING, keys)
        settings.sync()

    def _toggle_auto_run_from_palette(self) -> None:
        cb = getattr(self, '_auto_run_cb', None)
        if cb is None:
            return
        cb.setChecked(not cb.isChecked())
        state = 'on' if cb.isChecked() else 'off'
        self._statusbar.show_message(f'Auto-run {state}')

    def _setup_central_widget(self):
        from kenforma.ui.editor      import KenformaEditor
        from kenforma.ui.viewport    import KenformaViewport
        from kenforma.ui.error_panel import ErrorPanel

        self._editor      = KenformaEditor(self)
        self._editor.window_history_handler = self._history_from_editor_key
        self._viewport    = KenformaViewport(self)
        self._error_panel = ErrorPanel(self)

        # Left pane is the editor. The embedded AI dock was removed
        # before the public release (2026-09-26).
        self._left_pane = QSplitter(Qt.Orientation.Vertical)
        self._left_pane.addWidget(self._editor)

        # Horizontal splitter: code editor | viewport.
        # The editor does not drag to 0. Hiding it is View → Show Code
        # Editor. The viewport stays collapsible so Ctrl+\ still works.
        self._editor_collapse_refused = False
        self._editor_pane_last_width = _EDITOR_PANE_DEFAULT_WIDTH
        self._main_splitter = _MainSplitter(self)
        self._main_splitter.addWidget(self._left_pane)
        self._main_splitter.addWidget(self._viewport)
        self._reapply_main_splitter_policy()
        self._main_splitter.setSizes(
            [_EDITOR_PANE_DEFAULT_WIDTH, _EDITOR_PANE_DEFAULT_VIEWPORT])
        self._main_splitter.splitterMoved.connect(
            self._on_main_splitter_moved)
        self._left_pane.installEventFilter(self)
        self._fresh_splitter_default = False
        self._pending_splitter_state = None
        self._pending_editor_width = None
        self._restore_main_splitter_from_settings()

        # Vertical container: splitter on top, error panel below
        container = QWidget()
        container.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self._main_splitter.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        vbox = QVBoxLayout(container)
        vbox.setContentsMargins(0, 0, 0, 0)
        vbox.setSpacing(0)
        vbox.addWidget(self._main_splitter)
        vbox.addWidget(self._error_panel)

        self.setCentralWidget(container)
        self._editor.textChanged.connect(self._on_text_changed)
        self._bind_editor_history_signals()
        self._undo_focus_widget = None
        self._history_bound_part = None
        app = QApplication.instance()
        if app is not None:
            app.focusChanged.connect(self._on_focus_changed)

        # Jump to error line when user clicks the panel
        self._error_panel.line_selected.connect(self._editor.go_to_line)

        # Feature tree suppression/rollback → immediate rerun
        self._viewport.feature_tree_rebuild_requested.connect(
            self._run_now_after_edit)

        # Assembly view right-click: Open loads that instance's .kenforma
        # in the editor. Its status line is connected in _setup_statusbar,
        # which runs after this and is where the status bar is built.
        self._viewport.open_instance_requested.connect(self._open_instance)
        self._viewport.move_instance_requested.connect(self._begin_triad)
        self._viewport.triad_commit_requested.connect(self._commit_triad)
        self._viewport.triad_cancel_requested.connect(
            self._cancel_insert_chain)
        self._viewport.insert_part_requested.connect(self._insert_part)
        self._viewport.insert_new_part_requested.connect(
            self._insert_new_part)
        if hasattr(self._viewport, 'subassembly_flexible_requested'):
            self._viewport.subassembly_flexible_requested.connect(
                self._toggle_subassembly_flexible)

        # Right-click on the 3D view opens the wheel menu. The viewport
        # only says where; the entries — mate mode, the named-face dock,
        # the selected instance's own actions — all live here.
        # U2 step 1: a right *click* opens the context menu, a right
        # *hold* opens the radial. Two signals because they are two
        # gestures; before the split both were the same press, which is
        # why the menu and the pan fought.
        self._viewport.viewport_menu_requested.connect(
            self._open_viewport_menu)
        self._viewport.viewport_radial_requested.connect(
            self._open_viewport_ring)

        # U1 item 5: which feature the gizmo would drag, and the drag
        # itself. Both come up through the viewport rather than off the
        # feature tree directly, because the tree is built on the first
        # run and this connection is made before it.
        self._selected_feature_name = ''
        self._sitting_sketch_node = None
        self._selected_mate_name = ''
        self._selected_instance_name = ''
        # The face a section would cut along; kept in step by
        # _highlight_selected_row, which both routes to a selection pass
        # through.
        self._selected_face_identifier = ''
        self._selected_face_kind = ''
        # The named edge a Place-fillet / Place-chamfer would write;
        # kept in step by a pick that named ``<face>.edge_<N>``.
        self._selected_edge_identifier = ''
        self._selected_edge_identifiers = ()
        # A box that named two or more edges. Cleared by the next
        # click, row, or explicit Fillet, so the refusal does not stick.
        self._multi_edge_gesture = False
        self._viewport.feature_selected.connect(self._on_feature_selected)
        self._viewport.feature_hovered.connect(self._on_feature_hovered)
        self._viewport.feature_selected.connect(
            self._sync_feature_dag_selection)
        if hasattr(self._viewport, 'feature_edit_requested'):
            self._viewport.feature_edit_requested.connect(
                self._on_feature_edit_requested)
        if hasattr(self._viewport, 'feature_reorder_requested'):
            self._viewport.feature_reorder_requested.connect(
                self._on_feature_reorder_requested)
        if hasattr(self._viewport, 'feature_rename_requested'):
            self._viewport.feature_rename_requested.connect(
                self._on_feature_rename_requested)
        if hasattr(self._viewport, 'feature_suppress_requested'):
            self._viewport.feature_suppress_requested.connect(
                self._on_feature_suppress_requested)
        if hasattr(self._viewport, 'dxf_import_requested'):
            self._viewport.dxf_import_requested.connect(
                self._on_dxf_import_requested)
        tree = getattr(self._viewport, '_feature_tree_widget', None)
        if tree is not None and hasattr(tree, 'move_requested'):
            tree.move_requested.connect(lambda: self._begin_triad(None))
        if hasattr(self._viewport, 'status_requested'):
            self._viewport.status_requested.connect(
                lambda message: self._statusbar.show_error(message))
        if hasattr(self._viewport, 'edit_mark_activated'):
            self._viewport.edit_mark_activated.connect(
                self._on_edit_mark_activated)
        self._viewport.feature_drag_delta.connect(self._on_feature_dragged)
        if hasattr(self._viewport, 'mate_selected'):
            self._viewport.mate_selected.connect(self._on_mate_selected)
        if hasattr(self._viewport, 'instance_selected'):
            self._viewport.instance_selected.connect(
                self._on_assembly_instance_selected)

        # U1 item 3, the sketch half. Connected once here rather than
        # after each run: the previews are rebuilt on every F5 and the
        # viewport forwards for all of them.
        self._viewport.sketch_dimension_resized.connect(
            self._on_sketch_dimension_resized)
        self._viewport.sketch_dimension_label_moved.connect(
            self._on_sketch_dimension_label_moved)
        self._viewport.sketch_dimension_edit_requested.connect(
            self._on_sketch_dimension_edit)

        # Section view: the viewport owns the plane — it is view-only and
        # dies with the widget — and says when it moves so the status bar
        # can name where the cut is.
        self._viewport.section_changed.connect(self._on_section_changed)

        # Phase 1 part picking: GL widget emits partSelected when the user
        # clicks a part in the assembly viewport. Show the name in the status
        # bar so the user sees which part is selected.
        gl = getattr(self._viewport, '_gl_widget', None)
        if gl is not None and hasattr(gl, 'partSelected'):
            gl.partSelected.connect(self._on_part_selected)

        # U1 item 1: the same widget also reports which *face* was hit.
        # Mate mode takes those over; with the mode off, MateMode.pick
        # returns '' and the click stays plain part selection.
        if gl is not None and hasattr(gl, 'faceSelected'):
            gl.faceSelected.connect(self._on_face_selected)

        # Left-drag box-select. Forwarded from the GL widget on
        # KenformaViewport so a lazily created widget still reaches here.
        self._viewport.boxSelected.connect(self._on_box_selected)

        # U1 item 4, drawing half. A stroke on a reference plane lands
        # in the buffer as sk.line / sk.circle.
        self._viewport.sketchDrawn.connect(self._on_sketch_drawn)
        if hasattr(self._viewport, 'sketchExitRequested'):
            self._viewport.sketchExitRequested.connect(self._exit_sketch)
        if hasattr(self._viewport, 'sketchTextEditRequested'):
            self._viewport.sketchTextEditRequested.connect(
                self._on_sketch_text_edit)
        self._viewport._on_sketch_hint = (
            lambda text: text and self._statusbar.show_message(text))
        self._viewport._on_dynamic_mirror_pick = self._pick_dynamic_mirror_axis
        self._viewport._on_overlay_selection_changed = (
            self._on_overlay_or_relation_selection_changed)
        if hasattr(self._viewport, 'sketchSnapDragged'):
            self._viewport.sketchSnapDragged.connect(self._on_sketch_snap_dragged)
        self._viewport.sketchConstrained.connect(self._on_sketch_constrained)
        if hasattr(self._viewport, 'sketchCornerPicked'):
            self._viewport.sketchCornerPicked.connect(
                self._on_sketch_corner_picked)
        if hasattr(self._viewport, 'sketchCornerCancelled'):
            self._viewport.sketchCornerCancelled.connect(
                self._on_sketch_corner_cancelled)
        self._viewport.sketchTrimmed.connect(self._on_sketch_trimmed)
        self._viewport._dof_remove_callback = self._on_dof_remove

        if hasattr(self._viewport, 'mate_done_requested'):
            self._viewport.mate_done_requested.connect(self._confirm_corner)
        if hasattr(self._viewport, 'mate_hold_pressed'):
            self._viewport.mate_hold_pressed.connect(self._hold_mate_mode)
        if hasattr(self._viewport, 'mate_hold_released'):
            self._viewport.mate_hold_released.connect(self._release_mate_hold)
        if hasattr(self._viewport, 'mate_snap_delta'):
            self._viewport.mate_snap_delta.connect(self._on_mate_snap_delta)
        if hasattr(self._viewport, 'mate_snap_aim'):
            self._viewport.mate_snap_aim.connect(self._on_mate_snap_aim)
        if hasattr(self._viewport, 'mate_snap_commit'):
            self._viewport.mate_snap_commit.connect(self._commit_mate_snap)
        if hasattr(self._viewport, 'mate_snap_cancel'):
            self._viewport.mate_snap_cancel.connect(self._cancel_mate_pair)
        if hasattr(self._viewport, 'mate_commit_requested'):
            self._viewport.mate_commit_requested.connect(self._commit_mate_snap)
        if hasattr(self._viewport, 'home_requested'):
            self._viewport.home_requested.connect(self._go_home)
        if hasattr(self._viewport, 'fit_requested'):
            self._viewport.fit_requested.connect(self._fit_to_view)
        if hasattr(self._viewport, 'hover_face_changed'):
            self._viewport.hover_face_changed.connect(self._on_hover_face)
        if hasattr(self._viewport, 'sketch_datum_picked'):
            self._viewport.sketch_datum_picked.connect(
                self._on_sketch_datum_picked)
        if hasattr(self._viewport, 'sketch_plane_missed'):
            self._viewport.sketch_plane_missed.connect(
                self._on_sketch_plane_missed)
        if hasattr(self._viewport, 'sketch_face_picked'):
            self._viewport.sketch_face_picked.connect(self._on_face_selected)
        if hasattr(self._viewport, 'sketch_datum_hovered'):
            self._viewport.sketch_datum_hovered.connect(
                self._on_sketch_datum_hovered)
        if hasattr(self._viewport, 'plane_selected'):
            self._viewport.plane_selected.connect(
                self._on_origin_plane_selected)

        # U1 item 6: dragging a view on the drawing preview rewrites its
        # position in the .kendraw. The panel is built lazily by the
        # viewport on the first render, so the connection is made there
        # rather than here; _on_view_moved is what it reaches.

        # Tier 5: surface GLSL shader-compile errors in the error panel
        # instead of only the terminal. A typo in user code that produces
        # malformed SDF GLSL would previously fail silently in the UI;
        # now the same compile log shows up in the panel.
        #
        # We track whether the *most recent* error displayed came from the
        # shader pipeline so a successful re-compile only clears shader
        # errors (and doesn't wipe a separate runtime error the user is
        # currently reading).
        self._shader_error_active = False
        self._build_error_active = False
        try:
            self._viewport.shaderCompileFailed.connect(self._on_shader_compile_failed)
            self._viewport.shaderCompileSucceeded.connect(self._on_shader_compile_succeeded)
        except (AttributeError, RuntimeError):
            # AttributeError: viewport stripped of these signals (e.g. headless
            # test build). RuntimeError: Qt teardown race. Either way, the
            # shader-error display gracefully degrades to terminal-only.
            pass

    def _on_shader_compile_failed(self, log: str):
        """Display a GLSL compile/link error in the error panel.

        The log is the raw GLSL info-log text from the driver; format
        varies by vendor (Mesa, NVIDIA, Intel each have different
        styles). We show it verbatim — users will quickly learn to
        spot the line numbers their driver uses.
        """
        # Prefix so users can tell this is a *shader* error vs a runtime
        # error in their .kenforma file. Both show up in the same panel.
        self._error_panel.show_error(f"Shader compile error:\n\n{log}")
        self._shader_error_active = True

    def _on_shader_compile_succeeded(self):
        """Clear any stale shader error when compilation succeeds.

        Only clears if the last thing we showed in the panel was a
        shader error — we don't wipe runtime errors the user might
        currently be reading.
        """
        if self._shader_error_active:
            self._error_panel.clear()
            self._shader_error_active = False

    def _open_instance(self, path) -> None:
        """Open an assembly instance's source file in the editor.

        Reached from the assembly view's right-click → Open. Confirms an
        unsaved document first, exactly as File → Open does, so the
        gesture cannot quietly discard work.
        """
        p = Path(path)
        if not p.is_file():
            self._statusbar.show_error(f'{p} no longer exists.')
            return
        if not self._confirm_discard():
            return
        self._load_file(p)

    # ── Mate mode (U1 item 1) ─────────────────────────────────────────────────

    def _setup_mate_mode(self) -> None:
        """The mate-by-clicking mode and its menu entry.

        The action is built here rather than in ``_setup_menu`` because
        the View menu only adds it — the same shape the named-face dock
        toggle already uses.
        """
        from kenforma.ui.mate_mode import MateMode
        self._mate = MateMode(face_lookup=self._named_face_row)
        self._mate_result = None            # the run the preview compares to

        # The preview needs a runner. Held as a factory rather than
        # constructed inline so the whole flow can be driven offscreen
        # against a fake one — there is no OpenCASCADE on the cloud tier,
        # and a mate flow that can only be tested on the laptop is a mate
        # flow that is tested once.
        from kenforma.runner import KenformaRunner
        self._mate_runner_factory = KenformaRunner

        self._mate_action = QAction('&Mate Two Faces', self)
        self._mate_action.setCheckable(True)
        self._mate_action.setShortcut(CHORD_MATE)
        self._mate_action.setToolTip(
            'Latch mate mode: click a face on one part, then a face on '
            'another. Esc or Done leaves. Hold M over the 3D view for '
            'a pedal that releases with the key.')
        self._mate_action.triggered.connect(self._toggle_mate_mode)
        self._mate_hold_grabbed = False

    def _setup_safe_camera_actions(self) -> None:
        """Home / Fit — View menu + palette. Shortcuts are viewport-only.

        Home in the editor is start-of-line; F is a letter. Binding
        either window-wide would steal those, the same reason S is
        WidgetWithChildren on the 3D view. The actions themselves stay
        on the window so the menu and Ctrl+K share one object each.
        """
        from kenforma.ui.safe_camera import (
            FIT_HINT, HOME_HINT, STEM_FIT, STEM_HOME,
        )

        self._home_action = QAction('&Home', self)
        self._home_action.setIconText(STEM_HOME)
        self._home_action.setToolTip(HOME_HINT)
        self._home_action.triggered.connect(self._activate_home)

        self._fit_action = QAction('&Fit', self)
        self._fit_action.setIconText(STEM_FIT)
        self._fit_action.setToolTip(FIT_HINT)
        self._fit_action.triggered.connect(self._activate_fit)

        from kenforma.ui.primary_chrome import CHORD_NORMAL_TO

        # Ctrl+8 is Open Recent. Ctrl+Shift+8 is free.
        self._normal_to_action = QAction('&Normal To', self)
        self._normal_to_action.setIconText('Normal To')
        self._normal_to_action.setToolTip(
            'Look at the sitting sketch plane from its +normal side.')
        self._normal_to_action.setShortcut(CHORD_NORMAL_TO)
        self._normal_to_action.setEnabled(False)
        self._normal_to_action.triggered.connect(self._normal_to_sketch)

        from kenforma.ui.sketch_normal_to import (
            AUTO_NORMAL_TO_MENU_LABEL,
            AUTO_NORMAL_TO_SETTING,
            coerce_auto_normal_to,
        )

        self._auto_normal_to_action = QAction(AUTO_NORMAL_TO_MENU_LABEL, self)
        self._auto_normal_to_action.setCheckable(True)
        self._auto_normal_to_action.setToolTip(
            'On sketch entry, look straight at the sketch plane '
            '(+X right, +Y up). Normal To still works when this is off.')
        auto_on = coerce_auto_normal_to(
            self._settings().value(AUTO_NORMAL_TO_SETTING, True),
            default=True,
        )
        self._auto_normal_to_action.setChecked(bool(auto_on))
        self._auto_normal_to_action.toggled.connect(self._toggle_auto_normal_to)

    def _setup_named_view_actions(self) -> None:
        """Standard views — View menu + palette. Numpad stays the only binding.

        One QAction per snap. No window-wide shortcut: the keypad
        digits in :mod:`kenforma.ui.viewport_keys` remain the only
        keys. Numpad 1/3/7/0 appear as tooltip / palette display text.
        Labels come from :data:`kenforma.ui.viewcube.VIEW_LABEL`.
        """
        from kenforma.ui.viewcube import (
            NAMED_VIEW_SNAPS, VIEW_LABEL, named_view_action_attr,
            named_view_tooltip,
        )

        self._named_view_actions = {}
        for name in NAMED_VIEW_SNAPS:
            label = VIEW_LABEL[name]
            action = QAction(label, self)
            action.setIconText(label)
            action.setToolTip(named_view_tooltip(name))
            action.triggered.connect(
                lambda _checked=False, snap=name: self._snap_numpad_view(snap))
            setattr(self, named_view_action_attr(name), action)
            self._named_view_actions[name] = action

    def _named_views_allowed(self) -> bool:
        """False on the Drawing tab — the same gate as numpad snaps."""
        viewport = getattr(self, '_viewport', None)
        active = getattr(viewport, 'drawing_tab_active', None)
        if not callable(active):
            return True
        try:
            return not bool(active())
        except (AttributeError, RuntimeError, TypeError):
            return True

    def _sync_named_view_actions(self, *_args) -> None:
        allowed = self._named_views_allowed()
        for action in getattr(self, '_named_view_actions', {}).values():
            action.setEnabled(allowed)

    def _wire_named_view_tab_gate(self) -> None:
        """Follow viewport tab changes without editing viewport.py."""
        tabs = getattr(getattr(self, '_viewport', None), '_tabs', None)
        if tabs is not None:
            tabs.currentChanged.connect(self._sync_named_view_actions)
        self._sync_named_view_actions()

    def _setup_named_face_hud_action(self) -> None:
        """Insert face id — View menu + palette. Shortcut is viewport-only."""
        from kenforma.ui.named_face_hud import HUD_HINT, SHEET_INSERT_ROW

        self._insert_face_action = QAction('&Insert face id', self)
        self._insert_face_action.setIconText('Insert')
        self._insert_face_action.setToolTip(HUD_HINT)
        self._insert_face_action.setStatusTip(SHEET_INSERT_ROW)
        self._insert_face_action.triggered.connect(self._insert_hud_face)
        self._pending_guided_rename = False

    def _named_face_row(self, instance_name: str, identifier: str):
        """The ``FaceRow`` for one face of one instance, or None.

        Read from the last run rather than kept in step by hand: the
        instances only exist because a run built them, and a stale row
        here would refuse a face the model has or accept one it lost.
        """
        from kenforma.ui.named_face_model import face_row_for_instance
        assembly = getattr(self._mate_result, 'assembly', None)
        if assembly is None:
            return None
        for inst in getattr(assembly, 'instances', ()):
            if getattr(inst, 'name', None) != instance_name:
                continue
            return face_row_for_instance(inst, identifier)
        return None

    def _toggle_mate_mode(self) -> None:
        from kenforma.ui.mate_chrome import LATCH_HOLD

        if self._mate.active and self._mate.latch == LATCH_HOLD:
            message = self._mate.promote_to_latch()
            self._release_mate_keyboard()
            self._refresh_authoring_chrome()
            self._statusbar.show_message(message)
            return
        message = self._mate.toggle()
        if not self._mate.active:
            self._clear_highlight()
            self._clear_mate_snap()
            self._release_mate_keyboard()
        if self._mate.active and getattr(self._mate_result, 'assembly',
                                         None) is None:
            from kenforma.ui.mate_mode import NOT_AN_ASSEMBLY
            self._mate.stop()
            self._release_mate_keyboard()
            self._mate_action.setChecked(False)
            self._refresh_authoring_chrome()
            self._statusbar.show_error(NOT_AN_ASSEMBLY)
            return
        self._mate_action.setChecked(self._mate.active)
        self._refresh_authoring_chrome()
        if self._mate.active and self._prefill_mate_from_selection():
            message = self._mate.session.prompt()
            self._statusbar.show_message(message)
            if self._mate.ready:
                if self._mate.can_snap():
                    self._enter_mate_snap()
                else:
                    self._open_mate_palette()
        else:
            self._statusbar.show_message(message)
        self._refresh_selection_toolbar()

    def _refresh_authoring_chrome(self) -> None:
        """Mate / sketch / solid chip, cursor, and tint from live modes.

        Derived every time so exit cannot leave a stuck mauve frame.
        """
        self._mate_action.setChecked(bool(
            getattr(self, '_mate', None) and self._mate.active))
        self._sync_sketch_draw_mode()
        apply = getattr(self._viewport, 'set_authoring_chrome', None)
        if apply is None or getattr(self, '_mate', None) is None:
            return
        sketch = bool(getattr(self._viewport, 'sketch_draw_mode', False))
        apply(self._mate.chrome(sketch=sketch))

    def _confirm_corner(self) -> None:
        """Done in the viewport corner.

        A sitting sketch uses the same exit as Exit Sketch and ring
        west. Mate mode keeps its own exit.
        """
        if self._sketch_canvas_active():
            self._exit_sketch()
            return
        self._done_mate_mode()

    def _done_mate_mode(self) -> None:
        """Explicit Done on the mode chip — leave mate mode.

        Esc while the gap scrubber is up only clears the pair. Done
        is the named exit and always restores prior chrome.
        """
        if getattr(self, '_mate', None) is None or not self._mate.active:
            return
        from kenforma.ui.mate_mode import STOPPED
        self._mate.stop()
        self._release_mate_keyboard()
        self._clear_highlight()
        self._clear_mate_snap()
        self._refresh_authoring_chrome()
        self._statusbar.show_message(STOPPED)

    def _cancel_mate_mode(self) -> bool:
        """Esc / Done: while scrubbing, clear the pair and keep the latch.

        A second Esc (or Done, or Esc with no pair) leaves mate mode
        and restores prior chrome. True when the mode was on, so Esc
        does not also clear a selection the user never meant to drop.
        """
        if getattr(self, '_mate', None) is None or not self._mate.active:
            return False
        if self._mate.snapping:
            return self._cancel_mate_pair()
        from kenforma.ui.mate_mode import STOPPED
        self._mate.stop()
        self._release_mate_keyboard()
        self._clear_highlight()
        self._clear_mate_snap()
        self._refresh_authoring_chrome()
        self._statusbar.show_message(STOPPED)
        return True

    def _cancel_mate_pair(self) -> bool:
        """Right-click or Esc while scrubbing: drop the pair, keep latch."""
        if getattr(self, '_mate', None) is None or not self._mate.active:
            return False
        if not self._mate.snapping and self._mate.session.state == 'empty':
            return False
        message = self._mate.cancel_pair()
        self._clear_highlight()
        self._clear_mate_snap()
        self._refresh_authoring_chrome()
        if message:
            self._statusbar.show_message(message)
        return True

    def _hold_mate_mode(self) -> None:
        """Kinesthetic pedal: hold-M over the 3D view starts a hold latch."""
        if getattr(self, '_mate', None) is None or self._mate.active:
            return
        if getattr(self._mate_result, 'assembly', None) is None:
            from kenforma.ui.mate_mode import NOT_AN_ASSEMBLY
            self._statusbar.show_error(NOT_AN_ASSEMBLY)
            return
        message = self._mate.start_hold()
        self._grab_mate_keyboard()
        self._refresh_authoring_chrome()
        self._statusbar.show_message(message)

    def _release_mate_hold(self) -> None:
        """Key up: leave a hold, leave a latch alone."""
        if getattr(self, '_mate', None) is None:
            self._release_mate_keyboard()
            return
        said = self._mate.release_hold()
        self._release_mate_keyboard()
        if not said:
            return
        self._clear_highlight()
        self._clear_mate_snap()
        self._refresh_authoring_chrome()
        self._statusbar.show_message(said)

    def _grab_mate_keyboard(self) -> None:
        """Own M until it comes up, so a focus move cannot stick the hold."""
        if self._mate_hold_grabbed:
            return
        try:
            self.grabKeyboard()
            self._mate_hold_grabbed = True
        except (AttributeError, RuntimeError, TypeError):  # pragma: no cover
            self._mate_hold_grabbed = False

    def _release_mate_keyboard(self) -> None:
        if not getattr(self, '_mate_hold_grabbed', False):
            return
        try:
            self.releaseKeyboard()
        except (AttributeError, RuntimeError, TypeError):  # pragma: no cover
            pass
        self._mate_hold_grabbed = False

    def _mate_hold_is_aimed(self, surface=None) -> bool:
        """Pointer over the 3D view, or that view has focus.

        ``surface`` is the widget the key was delivered to. The GL
        widget is created before it is parented, so it is not visible
        and its rectangle is not the pane on screen. The viewport is.
        A key that arrived on either of those is already aimed: the
        user (or the view) sent it there.
        """
        vp = getattr(self, '_viewport', None)
        gl = self._gl()
        if surface is not None and (surface is vp or surface is gl):
            return True
        try:
            focus = QApplication.focusWidget()
        except (AttributeError, RuntimeError, TypeError):
            focus = None
        if gl is not None:
            try:
                if gl.hasFocus() or focus is gl:
                    return True
            except (AttributeError, RuntimeError, TypeError):
                pass
        if vp is not None and focus is not None:
            try:
                from kenforma.ui.viewport_keys import is_text_editing
                in_view = focus is vp or vp.isAncestorOf(focus)
                if in_view and not is_text_editing(focus):
                    return True
            except (AttributeError, RuntimeError, TypeError):
                pass
        return self._pointer_over_view(gl) or self._pointer_over_view(vp)

    def _pointer_over_view(self, widget) -> bool:
        if widget is None:
            return False
        try:
            if not widget.isVisible():
                return False
            pos = QCursor.pos()
            return widget.rect().contains(widget.mapFromGlobal(pos))
        except (AttributeError, RuntimeError, TypeError):
            return False

    def _mate_hold_needs_focus(self) -> None:
        """Hold-M arrived off the 3D view — flash the chip, do not latch."""
        from kenforma.ui.mate_chrome import FOCUS_HINT

        flash = getattr(self._viewport, 'flash_mode_chip', None)
        if callable(flash):
            flash()
        self._statusbar.show_message(FOCUS_HINT)

    def _snap_numpad_view(self, name: str) -> bool:
        """Numpad, View menu, and Ctrl+K: the same azimuth snap as the cube."""
        from kenforma.ui.viewport_keys import VIEW_LABEL

        if not self._named_views_allowed():
            return False
        snap = getattr(self._viewport, '_snap_viewcube', None)
        ok = bool(callable(snap) and snap(name))
        if ok:
            label = VIEW_LABEL.get(name, name)
            self._statusbar.show_message(f'{label} view')
        return ok

    def _mate_face_anchor(self, selection):
        """``(point_world, normal_world)`` for a pick, or None."""
        assembly = getattr(self._mate_result, 'assembly', None)
        if assembly is None or selection is None:
            return None
        for inst in getattr(assembly, 'instances', ()) or ():
            if getattr(inst, 'name', None) != selection.instance_name:
                continue
            face = getattr(inst, 'face', None)
            if not callable(face):
                return None
            try:
                ref = face(selection.identifier)
            except Exception:
                return None
            point = getattr(ref, 'point_world', None)
            normal = getattr(ref, 'normal_world', None)
            if point is None or normal is None:
                return None
            try:
                return (tuple(float(c) for c in point),
                        tuple(float(c) for c in normal))
            except (TypeError, ValueError):
                return None
        return None

    def _mate_face_bbox(self, selection):
        """World AABB of a picked face, or None.

        Feature-tree prediction via ``face_aabb_si``, then the
        instance transform. Missing extent is None — the scrubber
        then uses the two-face span, not a fake box at the origin.
        """
        assembly = getattr(self._mate_result, 'assembly', None)
        if assembly is None or selection is None:
            return None
        from kenforma.ui.box_select import face_aabb_si, world_aabb

        for inst in getattr(assembly, 'instances', ()) or ():
            if getattr(inst, 'name', None) != selection.instance_name:
                continue
            part = getattr(inst, 'part', None)
            if part is None:
                return None
            box = face_aabb_si(part, selection.identifier)
            if box is None:
                return None
            return world_aabb(box[0], box[1], getattr(inst, 'transform', None))
        return None

    def _mate_snap_anchors(self):
        anchors = []
        for pick in self._mate.session.picks:
            got = self._mate_face_anchor(pick)
            if got is not None:
                anchors.append(got)
        return tuple(anchors)

    def _mate_snap_bbox(self):
        """Extent of the first picked face, world metres, or None."""
        picks = self._mate.session.picks
        if not picks:
            return None
        return self._mate_face_bbox(picks[0])

    def _enter_mate_snap(self, kind: str = '') -> None:
        """After the second face, or after Distance / Coincident.

        No world anchors: do not start the scrubber. A planar pair
        without geometry falls back to the palette; a pinned kind
        refuses rather than writing an inferred coincident.
        """
        from kenforma.ui.mate_emit import file_length_unit
        from kenforma.ui.mate_snap import SNAP_NEEDS_WORLD

        anchors = self._mate_snap_anchors()
        if len(anchors) < 2:
            if kind:
                self._statusbar.show_error(SNAP_NEEDS_WORLD)
                return
            self._open_mate_palette()
            return

        message = self._mate.begin_snap(
            kind=kind,
            anchors=anchors,
            length_unit=file_length_unit(self._editor.text()),
            bbox=self._mate_snap_bbox())
        self._refresh_mate_snap()
        self._refresh_authoring_chrome()
        if message:
            preview = self._mate.snap_preview()
            extra = getattr(preview, 'banner', '') or ''
            self._statusbar.show_message(
                f'{message} {extra}'.strip() if extra else message)

    def _refresh_mate_snap(self) -> None:
        """Push corridors + snap mode onto the viewport."""
        setter = getattr(self._viewport, 'set_mate_snap_mode', None)
        if callable(setter):
            setter(bool(self._mate.snapping))
        corridors = self._mate.snap.corridors() if self._mate.snapping else ()
        paint = getattr(self._viewport, 'set_mate_corridors', None)
        if callable(paint):
            paint(corridors)

    def _clear_mate_snap(self) -> None:
        setter = getattr(self._viewport, 'set_mate_snap_mode', None)
        if callable(setter):
            setter(False)
        paint = getattr(self._viewport, 'set_mate_corridors', None)
        if callable(paint):
            paint(())

    def _on_mate_snap_delta(self, delta_mm: float) -> None:
        if getattr(self, '_mate', None) is None or not self._mate.snapping:
            return
        preview = self._mate.drag_snap(float(delta_mm))
        self._refresh_mate_snap()
        if preview.banner:
            self._statusbar.show_message(preview.banner)

    def _on_mate_snap_aim(self, payload) -> None:
        """World pointer ray → corridor axis / face plane."""
        if getattr(self, '_mate', None) is None or not self._mate.snapping:
            return
        try:
            origin, direction = payload
        except (TypeError, ValueError):
            return
        preview = self._mate.aim_snap(origin, direction)
        self._refresh_mate_snap()
        if preview.banner:
            self._statusbar.show_message(preview.banner)

    def _commit_mate_snap(self) -> None:
        """Write the inferred / pinned kind through the existing preview.

        Enter / Commit refuse unless both faces sit in world — a
        failed-anchor scrubber must not write inferred coincident.
        """
        from kenforma.ui.mate_controller import PaletteEntry
        from kenforma.ui.mate_snap import SNAP_NEEDS_WORLD

        if getattr(self, '_mate', None) is None or not self._mate.snapping:
            return
        if not self._mate.can_commit_snap():
            self._statusbar.show_error(SNAP_NEEDS_WORLD)
            return
        preview = self._mate.snap_preview()
        if not preview.snapped:
            self._statusbar.show_message(self._mate.session.prompt())
            return
        entry = PaletteEntry(
            key=preview.kind, label=preview.kind.capitalize(),
            enabled=True,
            parameter='distance' if preview.kind == 'distance' else '')
        self._apply_mate(entry, from_snap=True)

    def _on_face_selected(self, payload) -> None:
        """The viewport resolved a click to a named face.

        Mate mode takes the click when it is on. Sketch-on-plane (U1
        item 4) takes it next — a mode that eats clicks, same shape as
        mate. With both off the click is U1 item 2 — the identifier is
        named in the status bar and its row is selected in the Named
        faces panel, and nothing is written.

        An unnamed hit arrives as ``None`` from the GL widget (it will
        not emit an empty identifier). The viewport remembers that pick
        so this can refuse with guided rename instead of a silent miss.
        """
        payload = self._resolve_face_payload(payload)
        if getattr(self, '_new_part_picking', False):
            if self._on_new_part_host_pick(payload):
                return
        if self._mate.active:
            message = self._mate.pick(payload)
            refusal = getattr(self._mate, 'last_refusal', None)
            if self._maybe_refuse_unnamed(refusal):
                return
            if message:
                self._statusbar.show_message(message)
            self._highlight_latest_pick()
            if self._mate.ready:
                if self._mate.can_snap():
                    self._enter_mate_snap()
                else:
                    self._open_mate_palette()
            else:
                self._refresh_mate_snap()
            return
        if getattr(self, '_draft_analysis_picking', False):
            self._on_draft_analysis_pick(payload)
            return
        if getattr(self._viewport, 'sketch_draw_mode', False):
            # Drawing owns the click; the event filter should have
            # swallowed it. If a pick still arrives, do not replace
            # the sitting reference plane with a named face.
            # Convert is the exception: Enter commits the named pick,
            # so the identifier must be recorded. Do not retarget the
            # sitting plane.
            if getattr(self._viewport, 'sketch_tool', '') not in (
                    'convert_entities', 'close_to_model'):
                return
            self._report_face_identifier(payload)
            self._record_convert_pick(payload)
            return
        if self._sketch_plane_pick_active():
            self._click_sketch_plane(payload)
            return
        if getattr(self, '_sketch_on_plane', None) is not None \
                and self._sketch_on_plane.active:
            self._sketch_on_plane_pick(payload)
            return
        from kenforma.ui.pick_session import active, offer_pick
        session = active()
        if session is not None:
            hit = self._pick_session_hit(payload, session)
            offer_pick(hit)
            self._highlight_shell_pick(payload, session, hit)
            return
        self._report_face_identifier(payload)

    def _record_convert_pick(self, payload) -> None:
        """Keep the named edge Convert will commit on Enter.

        Part-mode inspect has no assembly row, so
        ``_report_face_identifier`` can refuse and leave the handle
        empty. The click still named the edge on the payload or the
        last GL pick.
        """
        edge = getattr(payload, 'edge', None) or ''
        if not edge:
            last = getattr(self._viewport, '_last_pick_result', None)
            if last is None:
                gl = self._gl()
                last = getattr(gl, '_last_pick_result', None)
            edge = getattr(last, 'edge', None) or ''
        if not edge:
            return
        self._selected_edge_identifier = str(edge)
        self._selected_edge_identifiers = (str(edge),)

    def _pick_session_hit(self, payload, session):
        """Edge or face identifier for a fillet/chamfer session.

        Hole Wizard still receives ``wizard_hit``. U3 dialogs take a
        named edge when the payload carries one, else the face.
        """
        owner = getattr(session, 'owner', None)
        if owner is not None:
            from kenforma.ui.chamfer_dialog import ChamferDialog
            from kenforma.ui.fillet_dialog import FilletDialog
            from kenforma.ui.shell_dialog import ShellDialog
            if isinstance(owner, ShellDialog):
                ident = (
                    getattr(payload, 'identifier', None)
                    or getattr(payload, 'face_identifier', None)
                    or getattr(payload, 'face', None)
                    or ''
                )
                return str(ident)
            if isinstance(owner, (FilletDialog, ChamferDialog)):
                edge = getattr(payload, 'edge', None) or ''
                if edge:
                    return str(edge)
                ident = (
                    getattr(payload, 'identifier', None)
                    or getattr(payload, 'face_identifier', None)
                    or getattr(payload, 'face', None)
                    or ''
                )
                return str(ident)
        return self._hole_wizard_hit(payload)

    def _highlight_shell_pick(self, payload, session, hit) -> None:
        """Selected-face highlight while a Shell pick session is live."""
        from kenforma.ui.shell_dialog import ShellDialog

        owner = getattr(session, 'owner', None)
        if not isinstance(owner, ShellDialog):
            return
        ident = hit if isinstance(hit, str) else getattr(hit, 'identifier', '')
        ident = str(ident or '').strip()
        if not ident:
            return
        instance = (
            getattr(payload, 'instance_name', None)
            or getattr(self, '_selected_instance_name', '')
            or ''
        )
        self._highlight_face(instance, ident)

    def _hole_wizard_hit(self, payload):
        """Face click plus the world point carried on the payload.

        ``.point`` is world metres and ``named_face_frame`` is the part
        frame. They agree while the part sits at identity. An assembly
        needs ``world_to_local(point, instance.transform)`` and a match
        on ``instance_name`` before the wizard is offered there.
        """
        from kenforma.ui.hole_place import wizard_hit
        from kenforma.ui.sketch_on_plane import frame_from_face

        face = getattr(payload, 'face_identifier', None) or getattr(
            payload, 'face', None)
        frame = None
        part = getattr(self, '_last_part', None)
        if part is not None and face:
            try:
                from kenforma.geometry.face_frame import named_face_frame
                from kenforma.geometry.registry import FaceNotActiveError
                frame = frame_from_face(named_face_frame(part, face))
            except (FaceNotActiveError, KeyError, TypeError, ValueError,
                    AttributeError):
                frame = None
        last = getattr(self._viewport, '_last_pick_result', None)
        return wizard_hit(payload, last_pick=last, frame=frame)

    def _resolve_face_payload(self, payload):
        """Named pick, unnamed FacePick, or None for a true miss."""
        if payload is not None:
            return payload
        resolver = getattr(self._viewport, 'unnamed_face_pick', None)
        if callable(resolver):
            return resolver()
        return None

    def _maybe_refuse_unnamed(self, refusal) -> bool:
        """Structured unnamed-face refuse + HUD for guided rename."""
        from kenforma.ui.named_face_hud import (
            FaceHud, is_unnamed_refuse,
        )

        if refusal is None or not is_unnamed_refuse(refusal):
            return False
        self._pending_guided_rename = True
        instance = ''
        pick = getattr(self._viewport, 'unnamed_face_pick', None)
        resolved = pick() if callable(pick) else None
        if resolved is not None:
            instance = resolved.instance_name
        hud = FaceHud(instance_name=instance or 'part', named=False)
        setter = getattr(self._viewport, 'set_face_hud', None)
        if callable(setter):
            setter(hud)
        self._statusbar.show_error(str(refusal))
        return True

    def _on_hover_face(self, hud) -> None:
        """Hover changed the badge. ``I`` reads the viewport HUD."""
        if self._sketch_plane_pick_active():
            self._hover_sketch_plane_face(hud)
            return
        if hud is not None and getattr(hud, 'named', False):
            self._pending_guided_rename = False

    # ── U2 step 2: what is selected ───────────────────────────────────────────

    @property
    def selection(self):
        """The faces the user has picked, oldest first.

        Built on first use so a window that is never clicked in never
        makes one, and so this needs no line in ``__init__`` — which is
        already long enough that adding to it is its own small risk.
        """
        current = getattr(self, '_selection', None)
        if current is None:
            from kenforma.ui.selection import FaceSelection
            current = self._selection = FaceSelection()
        return current

    @property
    def instance_selection(self):
        """The instances a box-select grabbed, oldest first.

        Empty on a part run, where there is no instance table. Built on
        first use for the same reason :attr:`selection` is.
        """
        current = getattr(self, '_instance_selection', None)
        if current is None:
            from kenforma.ui.selection import InstanceSelection
            current = self._instance_selection = InstanceSelection()
        return current

    @property
    def selection_bus(self):
        """Coalesces box-select notifies: one message per drag-up.

        Built on first use, same reason :attr:`selection` is. Tests
        read ``messages`` to prove a box of N hits flushed once.
        """
        current = getattr(self, '_selection_bus', None)
        if current is None:
            from kenforma.ui.selection import SelectionCoalesce
            current = self._selection_bus = SelectionCoalesce()
        return current

    def _clear_selection(self, *, esc: bool = False) -> bool:
        """Esc, and anything else that means "nothing is selected".

        Returns whether there was something to clear, so Esc can fall
        through to Qt when there was not — an Esc that silently ate
        itself would stop the editor ever seeing one.
        """
        faces = self.selection.clear()
        instances = self.instance_selection.clear()
        # Esc (not a missed click) also drops the face identifier and a
        # feature-tree pick, so nothing seeds a dialog after "Selection
        # cleared." (#4262 UXC FU-2/FU-3, Andrew 2026-11-21).
        held = esc and bool(getattr(self, '_selected_face_identifier', '')
                            or getattr(self, '_selected_feature_name', ''))
        if not (faces or instances or held):
            return False
        if esc:
            self._selected_face_identifier = ''
            self._selected_feature_name = ''
        self._show_selection_cleared()
        return True

    def _show_selection_cleared(self) -> None:
        """Chrome for an empty selection. Does not touch the lists."""
        self._clear_highlight()
        gl = self._gl()
        if gl is not None and hasattr(gl, 'set_selected_instance'):
            try:
                gl.set_selected_instance(-1)
            except (AttributeError, RuntimeError, TypeError):
                pass
        self._push_multi_tint()
        self._statusbar.show_message('Selection cleared.')
        self._multi_edge_gesture = False
        self._selected_edge_identifiers = ()
        if getattr(self, '_drawing_context_on', False):
            # The viewport click that means "never mind" drops the face
            # the drawing verbs were greyed against. Outside a drawing a
            # missed click keeps the identifier; Esc drops it.
            self._selected_face_identifier = ''
            self._selected_edge_identifier = ''
        self._note_drawing_hit_changed()
        self._refresh_selection_toolbar()

    def _click_adds_to_selection(self) -> bool:
        """Whether the click being handled was Ctrl+Left.

        The modifier is recorded by the viewport's event filter, which
        sees the release before the GL widget turns it into a pick. This
        asks the viewport rather than the keyboard because by the time a
        queued signal is handled the key may be up, and a selection that
        depended on how fast the user let go would be a mystery.
        """
        from PyQt6.QtCore import Qt

        mods = getattr(self._viewport, 'last_click_modifiers', None)
        if mods is None:
            return False
        try:
            return bool(mods & Qt.KeyboardModifier.ControlModifier)
        except TypeError:                          # pragma: no cover
            return False

    def _select_picked_face(self, instance_name, identifier) -> None:
        """Apply one click to the selection and light the result.

        Plain click replaces, Ctrl+Left toggles — U2's mouse-model
        table. The 3D view still marks the **latest** face with
        single-select chrome when the list is one. Two or more switch
        to the derived multi-tint so the other parents stay visible.
        """
        if self._click_adds_to_selection():
            self.selection.add(instance_name, identifier)
        else:
            self.instance_selection.clear()
            self.selection.replace(instance_name, identifier)
        latest = self.selection.latest
        if latest is None:
            self._clear_highlight()
            self._push_multi_tint()
            self._note_drawing_hit_changed()
            self._refresh_selection_toolbar()
            return
        self._highlight_face(latest[0], latest[1])
        self._push_multi_tint()
        self._note_drawing_hit_changed()
        self._refresh_selection_toolbar()

    def _on_box_selected(self, hit) -> None:
        """Apply a rubber-band to the selection.

        Mate mode stays a two-click gesture: a box that dumped ten
        faces into the session would write a mate the user did not
        aim. Ctrl+box unions; a plain box replaces. An empty box is
        a click on empty space — clear, unless Ctrl held it as add.

        A box of N hits is one gesture: one status message and one
        chrome undo step, not one per hit. FreeCAD's per-object
        ``AddSelection`` is the chatter this skips.
        """
        if getattr(self, '_mate', None) is not None and self._mate.active:
            return
        if getattr(self._viewport, 'sketch_draw_mode', False):
            return
        if getattr(self, '_sketch_on_plane', None) is not None \
                and self._sketch_on_plane.active:
            # Same reason as mate: a box that dumped ten faces onto a
            # one-face gesture would sit the overlay on a face the user
            # did not aim at.
            return
        add = self._click_adds_to_selection()
        faces = tuple(getattr(hit, 'faces', ()) or ())
        instances = tuple(getattr(hit, 'instances', ()) or ())
        edges = tuple(getattr(hit, 'edges', ()) or ())
        if edges and not faces and not instances:
            self._show_edge_gesture(edges)
            return
        from kenforma.ui.selection import apply_box
        bus = self.selection_bus
        with bus:
            result = apply_box(
                self.selection, self.instance_selection,
                faces=faces, instances=instances, add=add, bus=bus)
        if not result.changed:
            return
        self._record_selection_undo(result.before, result.after)
        if result.after.empty:
            self._show_selection_cleared()
            return
        if result.after.faces:
            self._show_face_box_chrome()
            return
        self._show_instance_box_chrome(instances)
        self._note_drawing_hit_changed()

    def _show_edge_gesture(self, edges) -> None:
        """Edges from a box or lasso. One edge becomes the fillet target.

        An edge gesture clears the face the window was holding, so
        Fillet does not write on a face the user did not just pick.
        Two or more edges leave the edge handle empty and refuse
        Fillet and Chamfer until a single edge is chosen.
        """
        self._selected_face_identifier = ''
        self._selected_edge_identifiers = tuple(
            ident for _inst, ident in edges if ident)
        if len(edges) == 1:
            self._selected_edge_identifier = edges[0][1]
            self._multi_edge_gesture = False
        else:
            self._selected_edge_identifier = ''
            self._multi_edge_gesture = True
        names = ', '.join(ident for _inst, ident in edges[:4])
        extra = '' if len(edges) <= 4 else f' (+{len(edges) - 4})'
        self._statusbar.show_message(
            f'Selected {len(edges)} edge{"s" if len(edges) != 1 else ""}: '
            f'{names}{extra}')

    def _record_selection_undo(self, before, after) -> None:
        """One chrome command for the whole box, not one per hit."""
        stack = self._chrome_undo_stack()
        if stack is None:
            return
        stack.push(
            'selection',
            undo=lambda: self._restore_selection_state(before),
            redo=lambda: self._restore_selection_state(after),
        )

    def _restore_selection_state(self, state) -> None:
        """Rewind or replay a box-select. Does not record again."""
        state.restore(self.selection, self.instance_selection)
        if state.empty:
            self._show_selection_cleared()
            return
        if state.faces:
            self._show_face_box_chrome()
            return
        self._show_instance_box_chrome(())

    def _show_face_box_chrome(self) -> None:
        latest = self.selection.latest
        if latest is None:
            self._clear_highlight()
            self._push_multi_tint()
            self._refresh_selection_toolbar()
            return
        self._selected_instance_name = latest[0] or ''
        if latest[0]:
            self._show_faces_of(latest[0])
        panel = getattr(self, '_named_face_panel', None)
        if panel is not None:
            panel.select_identifier(latest[1])
        self._highlight_face(latest[0], latest[1])
        self._push_multi_tint()
        self._statusbar.show_message(self._faces_selected_status())
        self._refresh_selection_toolbar()

    def _show_instance_box_chrome(self, instances) -> None:
        if not self.selection:
            self._clear_highlight()
        latest_name = self.instance_selection.latest
        idx = None
        name = latest_name
        if instances:
            idx = instances[-1][0]
            name = instances[-1][1]
        elif latest_name:
            from kenforma.ui.face_inspect import instance_index
            assembly = getattr(getattr(self, '_mate_result', None),
                               'assembly', None)
            idx = instance_index(assembly, latest_name)
        self._selected_instance_name = name or ''
        gl = self._gl()
        if idx is not None and gl is not None \
                and hasattr(gl, 'set_selected_instance'):
            try:
                gl.set_selected_instance(idx)
            except (AttributeError, RuntimeError, TypeError):
                pass
        n = len(self.instance_selection)
        # The filter-bar count is how many this box (or Ctrl union)
        # now holds, so the next rubber-band can tell "exactly one —
        # grab that part's faces" from "several — stay on instances".
        # A click never comes through here; it already wrote 1 via
        # set_selected_instance. Multi-tint is a separate write.
        if gl is not None and hasattr(gl, 'set_selected_instance_count'):
            try:
                gl.set_selected_instance_count(n)
            except (AttributeError, RuntimeError, TypeError):
                pass
        self._push_multi_tint()
        what = 'instance' if n == 1 else 'instances'
        self._statusbar.show_message(f'{n} {what} selected.')
        self._refresh_selection_toolbar()

    # ── Selection status + non-blocking context toolbar ───────────────────────

    def _faces_selected_status(self) -> str:
        """Status for a face selection. A pair in an assembly names Ctrl+M."""
        from kenforma.ui.selection_toolbar import faces_selected_status
        in_assembly = getattr(
            getattr(self, '_mate_result', None), 'assembly', None) is not None
        selection = getattr(self, 'selection', None)
        pair = getattr(selection, 'pair', None)
        if pair is not None:
            return faces_selected_status(2, in_assembly=in_assembly)
        n = 0
        if selection is not None and hasattr(selection, '__len__'):
            n = len(selection)
        return faces_selected_status(n, in_assembly=in_assembly)

    def _prefill_mate_from_selection(self) -> bool:
        """Load ``selection.pair`` into the existing mate session."""
        from kenforma.ui.selection_toolbar import prefill_mate_session
        pair = getattr(getattr(self, 'selection', None), 'pair', None)
        if pair is None:
            return False
        if getattr(getattr(self, '_mate_result', None), 'assembly',
                   None) is None:
            return False
        session = getattr(getattr(self, '_mate', None), 'session', None)
        return prefill_mate_session(session, pair)

    def _ensure_selection_toolbar(self):
        bar = getattr(self, '_selection_toolbar', None)
        if bar is not None:
            return bar
        from kenforma.ui.selection_toolbar import attach_selection_toolbar
        self._selection_toolbar = attach_selection_toolbar(
            self, on_mate=self._toggle_mate_mode)
        return self._selection_toolbar

    def _dismiss_selection_toolbar(self) -> None:
        bar = getattr(self, '_selection_toolbar', None)
        if bar is not None:
            bar.dismiss()

    def _refresh_selection_toolbar(self) -> None:
        """Offer Mate for a two-face assembly pair; hide otherwise."""
        from kenforma.ui.selection_toolbar import toolbar_actions
        pair = getattr(getattr(self, 'selection', None), 'pair', None)
        in_assembly = getattr(
            getattr(self, '_mate_result', None), 'assembly', None) is not None
        mate_active = bool(
            getattr(self, '_mate', None) and self._mate.active)
        actions = toolbar_actions(
            n_faces=2 if pair is not None else 0,
            in_assembly=in_assembly, mate_active=mate_active)
        bar = getattr(self, '_selection_toolbar', None)
        if not actions:
            if bar is not None:
                bar.dismiss()
            return
        from PyQt6.QtGui import QCursor
        self._ensure_selection_toolbar().offer(actions, at=QCursor.pos())

    def _selection_suffix(self) -> str:
        """" (2 selected)", or nothing at all for the ordinary one.

        Only past one, because "1 selected" after every single click is
        noise on the line that is already naming the face.
        """
        count = len(self.selection)
        return f' ({count} selected)' if count > 1 else ''

    def _report_face_identifier(self, payload) -> None:
        """U1 item 2 and U2 step 2: say what was clicked, select its row,
        and mark the face and its part in 3D.

        A click asks; it never answers into the file. Copy and Insert on
        the panel are how the identifier is taken, so a stray click in
        the viewport cannot clobber a clipboard or an edit position.
        """
        from kenforma.ui.face_inspect import inspect
        from kenforma.ui.picking import Refusal

        report = inspect(payload, face_lookup=self._named_face_row)
        if isinstance(report, Refusal):
            # A click that simply missed the model is not worth a red
            # message every time the user rotates the view.
            if 'missed the model' in report.message:
                # It is worth dropping the selection, though: clicking
                # empty space is how a user says "never mind", in every
                # CAD package they have used.
                self._clear_selection()
                return
            if self._maybe_refuse_unnamed(report):
                return
            self._statusbar.show_error(str(report))
            return

        # The click selected that instance in the viewport too — the GL
        # widget sets it on the same release — so the window's idea of
        # the selection agrees rather than depending on which signal
        # arrives first. The row highlight below needs it.
        self._selected_instance_name = report.instance_name
        self._show_faces_of(report.instance_name)
        panel = getattr(self, '_named_face_panel', None)
        if panel is not None:
            panel.select_identifier(report.identifier)
        self._select_picked_face(report.instance_name, report.identifier)
        # After the face row is selected: a Named-faces click is a
        # face, but this pick may also have named the edge under the
        # cursor. Features ▸ Fillet / Chamfer read that handle.
        edge = getattr(payload, 'edge', None) or ''
        self._selected_edge_identifier = str(edge) if edge else ''
        self._selected_edge_identifiers = (
            (self._selected_edge_identifier,)
            if self._selected_edge_identifier else ())
        self._multi_edge_gesture = False
        from kenforma.ui.named_face_hud import hud_from_report
        setter = getattr(self._viewport, 'set_face_hud', None)
        if callable(setter):
            setter(hud_from_report(report))
        self._pending_guided_rename = False
        pair = getattr(getattr(self, 'selection', None), 'pair', None)
        if (pair is not None
                and getattr(getattr(self, '_mate_result', None),
                            'assembly', None) is not None):
            self._statusbar.show_message(self._faces_selected_status())
        else:
            self._statusbar.show_message(
                report.message() + self._selection_suffix())

    def _show_faces_of(self, instance_name: str) -> None:
        """Point the Named faces panel at one instance's part.

        The panel is cleared on an assembly run, because an assembly has
        no single Part whose registry it could list — which left it empty
        exactly where face picking lives. A click names the instance, so
        from here on the panel lists the part that was clicked, and the
        dock is raised if the user had tabbed away from it.
        """
        panel = getattr(self, '_named_face_panel', None)
        if panel is None:
            return
        assembly = getattr(self._mate_result, 'assembly', None)
        if assembly is None:
            return                    # a part run: the panel already has it
        for inst in getattr(assembly, 'instances', ()):
            if getattr(inst, 'name', None) == instance_name:
                part = getattr(inst, 'part', None)
                if part is not None and part is not panel.current_part:
                    panel.load_part(part)
                dock = getattr(self, '_named_face_dock', None)
                if dock is not None and dock.isVisible():
                    dock.raise_()
                return

    def _insert_face_identifier(self, identifier: str) -> None:
        """Put a face id where the author's cursor is."""
        from kenforma.ui.named_face_hud import INSERT_DONE

        if not identifier:
            return
        self._insert_text_at_active(identifier)
        self._statusbar.show_message(INSERT_DONE.format(identifier=identifier))

    def _insert_text_at_active(self, text: str) -> None:
        """Insert into the focused field, or the editor."""
        if not text:
            return
        from PyQt6.QtWidgets import QApplication, QLineEdit

        focus = QApplication.focusWidget()
        if isinstance(focus, QLineEdit):
            focus.insert(text)
            return
        insert = getattr(focus, 'insert', None)
        if (focus is not None and focus is not self._editor
                and callable(insert)
                and focus is not self._viewport
                and focus is not getattr(self._viewport, '_gl_widget', None)):
            try:
                insert(text)
                return
            except (AttributeError, RuntimeError, TypeError):
                pass
        self._insert_editor_text(text)

    def _insert_editor_text(self, text: str) -> None:
        """Insert ``text`` at the caret, replacing a selection.

        ``QsciScintilla.insert`` is ``SCI_REPLACESEL``. On a real
        display that message does nothing unless the editor owns the
        caret. ``I`` is a viewport shortcut, so the editor usually does
        not. ``removeSelectedText`` then ``insertAt``
        (``SCI_INSERTTEXT``) keeps the replace-selection behaviour and
        writes without taking focus first. Focus moves after the write
        so the caret is visible where the id landed.
        """
        editor = self._editor
        try:
            if editor.hasSelectedText():
                editor.removeSelectedText()
            line, index = editor.getCursorPosition()
        except (AttributeError, RuntimeError, TypeError):
            # Caret APIs are missing, so ``insertAt`` cannot be asked.
            # ``insert`` is SCI_REPLACESEL and does nothing on a real
            # display unless the editor already owns the caret; this
            # fallback is only for a stand-in that has no caret API.
            editor.insert(text)
            try:
                editor.setFocus()
            except (AttributeError, RuntimeError, TypeError):
                pass
            return
        wrote = False
        insert_at = getattr(editor, 'insertAt', None)
        if callable(insert_at):
            try:
                insert_at(text, int(line), int(index))
                wrote = True
            except (AttributeError, RuntimeError, TypeError, ValueError):
                wrote = False
        if not wrote:
            # ``insertAt`` was absent or refused. Same SCI_REPLACESEL
            # fallback, and it still needs the caret on a real display.
            editor.insert(text)
        else:
            pieces = text.split('\n')
            try:
                if len(pieces) == 1:
                    editor.setCursorPosition(
                        int(line), int(index) + len(pieces[0]))
                else:
                    editor.setCursorPosition(
                        int(line) + len(pieces) - 1, len(pieces[-1]))
            except (AttributeError, RuntimeError, TypeError, ValueError):
                pass
        try:
            editor.setFocus()
        except (AttributeError, RuntimeError, TypeError):
            pass

    def _insert_hud_face(self) -> None:
        """One-key insert: hovered / reported id, or guided rename_face."""
        from kenforma.ui.named_face_hud import (
            GUIDED_RENAME_DONE, INSERT_EMPTY, guided_rename_snippet,
        )

        hud = getattr(self._viewport, 'face_hud', None)
        identifier = ''
        if hud is not None:
            identifier = getattr(hud, 'insertable', '') or ''
        if not identifier:
            identifier = getattr(self, '_selected_face_identifier', '') or ''
        if identifier:
            self._pending_guided_rename = False
            self._insert_face_identifier(identifier)
            return
        unnamed = (
            getattr(self, '_pending_guided_rename', False)
            or (hud is not None and getattr(hud, 'visible', False)
                and not getattr(hud, 'named', True))
        )
        if unnamed:
            self._insert_text_at_active(guided_rename_snippet())
            self._pending_guided_rename = False
            self._statusbar.show_message(GUIDED_RENAME_DONE)
            return
        self._statusbar.show_error(INSERT_EMPTY)

    # ── Showing which face, in 3D ─────────────────────────────────────────────

    def _gl(self):
        """The GL widget, or None on a build without one."""
        return getattr(self._viewport, '_gl_widget', None)

    def _push_multi_tint(self) -> None:
        """Tell the GL widget which instances share the multi-tint.

        Single-select chrome is the default (one face or one instance).
        Two or more switch the shader to the derived multi-tint so a
        box of many parts does not read as one primary selection.
        Does not write ``set_selected_instance_count``: that count is
        the filter bar's (#533 / #536) and stays on the existing path.
        """
        gl = self._gl()
        if gl is None:
            return
        faces = list(self.selection)
        inst_names = list(self.instance_selection)
        multi = len(faces) > 1 or len(inst_names) > 1
        indices = []
        seen = set()
        if faces:
            for name, _ident in faces:
                idx = self._highlight_index(name)
                if idx is _NO_INDEX or idx is None:
                    continue
                if idx in seen:
                    continue
                seen.add(idx)
                indices.append(idx)
        else:
            from kenforma.ui.face_inspect import instance_index
            assembly = getattr(getattr(self, '_mate_result', None),
                               'assembly', None)
            for name in inst_names:
                idx = instance_index(assembly, name)
                if idx is None or idx in seen:
                    continue
                seen.add(idx)
                indices.append(idx)
        setter = getattr(gl, 'set_selected_list', None)
        if callable(setter):
            try:
                setter(indices)
            except (AttributeError, RuntimeError, TypeError):
                pass
        flag = getattr(gl, 'set_multi_emphasis', None)
        if callable(flag):
            try:
                flag(multi)
            except (AttributeError, RuntimeError, TypeError):
                pass

    def _highlight_index(self, instance_name: str):
        """The index ``set_highlight_face`` wants, or ``_NO_INDEX``.

        Two runs, two answers, and the difference is the run on screen
        rather than anything about the face:

        * an **assembly** run — the widget holds an instance table, so
          the pick's instance *name* is converted to its position in it
          (:func:`face_inspect.instance_index`). A name the run does not
          have is ``_NO_INDEX``: there is nothing to place the face
          against and nothing to guess from.
        * a **part** run — one body, no instance table, so the answer is
          **None**, which is what #250 made the widget's word for
          exactly this case. Nothing is converted, because there is no
          name to convert: the panel is listing the one part that was
          run.

        ``_NO_INDEX`` rather than None for "no", because None is now an
        answer rather than the absence of one.
        """
        from kenforma.ui.face_inspect import instance_index

        result = self._mate_result
        assembly = getattr(result, 'assembly', None)
        if assembly is not None:
            index = instance_index(assembly, instance_name)
            return _NO_INDEX if index is None else index
        # The same condition the Named faces panel is filled on
        # (``_update_named_faces``): a part run has rows exactly when the
        # result carries a Part, so a row to light up implies one.
        return None if getattr(result, 'part', None) is not None \
            else _NO_INDEX

    def _highlight_face(self, instance_name: str, identifier: str) -> bool:
        """Light one named face up in the 3D view.

        False when it could not be drawn — no GL widget, no run to place
        the face against, an instance the run does not have, or geometry
        the widget cannot place. Never raises and never reports: a
        highlight is emphasis, and a click must not fail because
        emphasis could not be added.
        """
        gl = self._gl()
        if gl is None or not hasattr(gl, 'set_highlight_face'):
            return False
        index = self._highlight_index(instance_name)
        if index is _NO_INDEX:
            return False

        # Asking for the highlight that is already up costs a repaint
        # for nothing, and a refused click asks for exactly that: the
        # picks did not change, so the latest one is the same face.
        wanted = (index, identifier or None)
        if wanted == getattr(self, '_highlighted', None):
            return True
        try:
            drawn = bool(gl.set_highlight_face(*wanted))
        except Exception:                          # pragma: no cover
            return False
        self._highlighted = wanted if drawn else None
        return drawn

    def _clear_highlight(self) -> None:
        self._highlighted = None
        gl = self._gl()
        if gl is not None and hasattr(gl, 'clear_highlight_face'):
            try:
                gl.clear_highlight_face()
            except Exception:                      # pragma: no cover
                pass

    def _highlight_latest_pick(self) -> None:
        """Emphasise the face the last mate click resolved.

        **The latest, not both.** ``set_highlight_face`` selects the
        instance before it sets the face, and selecting an instance
        clears any highlight — so one face on one instance is all the
        widget can hold, and the second pick necessarily drops the
        first. That is the right one to keep: it is the one the user
        just aimed at, and the first is named in the status line either
        way. Two at once would need an API that takes a list, which is
        the GPU seat's to decide is worth it.
        """
        picks = self._mate.session.picks
        if not picks:
            self._clear_highlight()
            return
        latest = picks[-1]
        self._highlight_face(latest.instance_name, latest.identifier)

    def _highlight_selected_row(self, identifier: str) -> None:
        """Row→3D: the Named faces panel's selection, lit up.

        In a part run as well as in an assembly, since #250. The
        instance name is what an assembly needs and what a part run has
        none of; :meth:`_highlight_index` is where that difference
        lives, so this reads the same for both.
        """
        # Also what a section through a face cuts along: the panel's
        # selection is the one face the window knows the user means, and
        # a click in the viewport routes through here too (see
        # _report_face_identifier).
        self._selected_face_identifier = identifier or ''
        self._selected_edge_identifier = ''
        self._selected_edge_identifiers = ()
        self._multi_edge_gesture = False
        if identifier:
            self._selected_datum_key = ''
        if not identifier:
            self._selected_face_kind = ''
        self._refresh_section_actions()
        self._refresh_sketch_on_plane_actions()
        if not identifier:
            self._clear_highlight()
            self._note_drawing_hit_changed()
            return
        self._highlight_face(getattr(self, '_selected_instance_name', ''),
                             identifier)
        self._note_drawing_hit_changed()

    def _open_mate_palette(self) -> None:
        """Ctrl+M picker: only the kinds the session did not grey out.

        The ring stays the right-click menu. This list is the mate
        choice, so a kind that does not fit the pair is not a grey row.
        It sits under "Why not …?" with the session's own reason.
        """
        self._prefill_mate_from_selection()
        menu = self._build_mate_picker_menu()
        picked = menu.exec(QCursor.pos())
        chosen = getattr(menu, '_mate_choices', {}).get(picked)
        if chosen is None:
            self._statusbar.show_message(self._mate.session.prompt())
            return
        self._apply_mate(chosen)

    def _build_mate_picker_menu(self, entries=None):
        """The filtered mate list. Does not exec.

        Selectable actions are the enabled palette entries, in order.
        When none are enabled, one disabled row says so. Excluded kinds
        are a collapsed submenu: its children are disabled, so the
        disclosure explains the refusal and does not apply a mate.
        """
        from PyQt6.QtGui import QFont, QFontMetrics

        from kenforma.ui.mate_picker import (
            EMPTY_MATE_PICKER, WHY_NOT_FONT_PX, WHY_NOT_LABEL,
            WHY_NOT_MAX_PX, exclusion_line, picker_rows,
        )

        if entries is None:
            entries = list(self._mate.palette())
        selectable, excluded = picker_rows(entries)
        menu = QMenu(self)
        menu.setObjectName('matePicker')
        choices = {}
        if not selectable:
            empty = menu.addAction(EMPTY_MATE_PICKER)
            empty.setEnabled(False)
            empty.setObjectName('matePickerEmpty')
        for entry in selectable:
            action = menu.addAction(str(getattr(entry, 'label', '')))
            action.setEnabled(True)
            tip = str(getattr(entry, 'tooltip', '') or '')
            if tip:
                action.setToolTip(tip)
            choices[action] = entry
        if excluded:
            menu.addSeparator()
            sub = menu.addMenu(WHY_NOT_LABEL)
            sub.setObjectName('matePickerWhyNot')
            font = QFont(sub.font())
            font.setPixelSize(WHY_NOT_FONT_PX)
            sub.setFont(font)
            metrics = QFontMetrics(font)
            for entry in excluded:
                full = exclusion_line(entry)
                shown = metrics.elidedText(
                    full, Qt.TextElideMode.ElideRight, WHY_NOT_MAX_PX)
                item = sub.addAction(shown)
                item.setEnabled(False)
                item.setToolTip(full)
        menu._mate_choices = choices
        return menu

    def _choose_from_ring(self, entries, at=None):
        """One entry from a ring at the cursor, or None. Falls back.

        Returns the caller's own entry object, not the RadialItem built
        from it — the caller dispatches on its own type, and a menu that
        handed back something else would push conversion into every
        consumer.
        """
        from kenforma.ui.radial_menu import popup, suits_a_ring

        entries = list(entries)
        if not entries:
            return None
        from kenforma.ui.radial_menu_model import RadialGap

        by_key = {}
        for i, entry in enumerate(entries):
            if isinstance(entry, RadialGap):
                continue
            by_key[str(getattr(entry, 'key', i))] = entry
        where = at if at is not None else QCursor.pos()

        if suits_a_ring(entries):
            from kenforma.ui import radial_menu

            radial_menu._LAST_REFUSAL = ''
            item = popup(entries, where, self)
            refusal = radial_menu.last_refusal()
            if refusal:
                self._show_sketch_ring_reason(refusal, QCursor.pos())
            return by_key.get(item.key) if item is not None else None

        # Too many entries for a ring, or the flag is off: the list menu.
        # The compass gap is not a row.
        listed = [entry for entry in entries if not isinstance(entry, RadialGap)]
        return self._choose_from_menu(listed, where)

    def _choose_from_menu(self, entries, at=None, toolbar=()):
        """One entry from a list menu at the cursor, or None.

        The ring's fallback, and since U2 also a gesture of its own: a
        right *click* opens this, a right *hold* opens the ring. Same
        entries, same return contract — the caller's own entry object,
        because the caller dispatches on its own type.

        ``toolbar`` is U2 step 3's context toolbar: a short row of
        buttons **inside this menu**, above the list. SolidWorks and NX
        both put one there, and putting it in the same popup rather than
        beside it is what makes it work at all — ``exec`` below is
        modal and grabs the mouse, so a separate floating widget would
        take no clicks while the menu was up.

        A button returns the same entry object its row would, so the
        caller's dispatch does not know or care which was used.
        """
        entries = list(entries)
        if not entries:
            return None
        where = at if at is not None else QCursor.pos()
        menu = QMenu(self)
        actions = {}
        row_choice: list = []
        chosen = self._add_context_toolbar(menu, toolbar)
        self._fill_context_menu(menu, entries, actions, row_choice)
        picked = menu.exec(where)
        # A toolbar button closed the menu itself, so exec returns None
        # for it exactly as it does for Escape. The box is what tells
        # the two apart.
        if row_choice:
            return row_choice[0]
        if chosen:
            return chosen[0]
        return actions.get(picked)

    def _fill_context_menu(self, menu, entries, actions, row_choice) -> None:
        """Icon, label, and a right-aligned shortcut. A plain row otherwise.

        A sketch row carries a glyph. Binding the letter as a QAction
        shortcut would fight the viewport's own L / R / C / A / D / T / E, so
        the shortcut is painted and not registered.

        Grouping is ``grouped_menu.fill_grouped_menu``. Rows and
        submenus are created on this fill; widget pointers are not
        stored (#3101).
        """
        from kenforma.ui.grouped_menu import (
            fill_grouped_menu, sections_from_entries,
        )

        menu.setAttribute(Qt.WidgetAttribute.WA_AlwaysShowToolTips, True)

        def add_item(menu, entry):
            nested = getattr(entry, 'entries', None)
            if getattr(entry, 'title', None) is not None and nested is not None:
                sub = menu.addMenu(str(entry.title))
                # A disabled QMenu title cannot be opened, so a grey
                # member's tooltip would never be read (Assemble / Mate).
                sub.setEnabled(True)
                holder = sub.menuAction()
                if holder is not None:
                    holder.setEnabled(True)
                self._fill_context_menu(sub, nested, actions, row_choice)
                return
            if getattr(entry, 'glyph', '') or getattr(entry, 'shortcut', ''):
                self._add_icon_row(menu, entry, row_choice)
                return
            action = menu.addAction(str(getattr(entry, 'label', '')))
            action.setEnabled(bool(getattr(entry, 'enabled', True)))
            action.setToolTip(str(getattr(entry, 'tooltip', '') or ''))
            action.setCheckable(bool(getattr(entry, 'checkable', False)))
            action.setChecked(bool(getattr(entry, 'checked', False)))
            actions[action] = entry

        fill_grouped_menu(
            menu, sections_from_entries(entries), add_item, headers=False)

    def _add_icon_row(self, menu, entry, row_choice) -> None:
        """One menu row: icon, label, shortcut on the right."""
        from PyQt6.QtWidgets import (
            QHBoxLayout, QLabel, QWidget, QWidgetAction)

        from kenforma.ui.icon_ink import DISABLED_ICON_INK, ENABLED_ICON_INK
        from kenforma.ui.primary_icons import icon_for

        enabled = bool(getattr(entry, 'enabled', True))
        ink = ENABLED_ICON_INK if enabled else DISABLED_ICON_INK
        row = QWidget(menu)
        row.setToolTip(str(getattr(entry, 'tooltip', '') or ''))
        layout = QHBoxLayout(row)
        layout.setContentsMargins(8, 2, 12, 2)
        layout.setSpacing(8)
        glyph = str(getattr(entry, 'glyph', '') or '')
        if glyph:
            picture = QLabel(row)
            picture.setPixmap(icon_for(glyph, 16, ink).pixmap(16, 16))
            layout.addWidget(picture)
        title = QLabel(str(getattr(entry, 'label', '')), row)
        title.setStyleSheet(
            f'color: {ink}; background: transparent;')
        layout.addWidget(title)
        layout.addStretch(1)
        chord = str(getattr(entry, 'shortcut', '') or '')
        shortcut = QLabel(chord, row)
        shortcut.setStyleSheet(
            'color: #a6adc8; background: transparent;')
        shortcut.setMinimumWidth(16)
        shortcut.setAlignment(
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        layout.addWidget(shortcut)

        def take(_event=None, entry=entry):
            if not enabled:
                return
            row_choice.append(entry)
            menu.close()

        def mark(active, row=row):
            row.setStyleSheet(
                'background: #313244;' if active else 'background: transparent;')

        if enabled:
            row.mouseReleaseEvent = take
        row.enterEvent = lambda _event, row=row: mark(True)
        row.leaveEvent = lambda _event, row=row: mark(False)
        holder = QWidgetAction(menu)
        holder.setDefaultWidget(row)
        holder.setEnabled(enabled)
        holder.setCheckable(bool(getattr(entry, 'checkable', False)))
        holder.setChecked(bool(getattr(entry, 'checked', False)))
        tip = str(getattr(entry, 'tooltip', '') or '')
        if tip:
            holder.setToolTip(tip)
        holder.triggered.connect(lambda _checked=False, entry=entry: take())
        menu.hovered.connect(
            lambda action, holder=holder, row=row: mark(action is holder))
        menu.addAction(holder)

    def _add_context_toolbar(self, menu, entries) -> list:
        """Put a row of buttons at the top of ``menu``.

        Returns a one-slot list the caller reads after ``exec``: a
        button click closes the menu, which makes ``exec`` return None,
        so the choice has to be recorded somewhere the closing does not
        take with it.

        Labels are kept on the buttons rather than reduced to icons.
        The application has no icon set for these commands, and a row of
        unlabelled squares is a puzzle — the toolbar's value is reaching
        the common command in one click, not in less width.
        """
        from PyQt6.QtWidgets import (
            QHBoxLayout, QToolButton, QWidget, QWidgetAction)

        entries = list(entries)
        if not entries:
            return []

        chosen: list = []
        row = QWidget(menu)
        layout = QHBoxLayout(row)
        layout.setContentsMargins(6, 4, 6, 4)
        layout.setSpacing(4)
        for entry in entries:
            button = QToolButton(row)
            button.setText(str(getattr(entry, 'label', '')))
            button.setToolTip(str(getattr(entry, 'tooltip', '') or ''))
            button.setAutoRaise(True)

            def take(_checked=False, entry=entry):
                # Default argument, not a closure over the loop variable:
                # every button would otherwise report the last entry.
                chosen.append(entry)
                menu.close()

            button.clicked.connect(take)
            layout.addWidget(button)
        layout.addStretch(1)

        holder = QWidgetAction(menu)
        holder.setDefaultWidget(row)
        menu.addAction(holder)
        menu.addSeparator()
        return chosen

    def _mate_value(self, entry) -> Optional[str]:
        """Ask for a distance or an angle. None when the user cancels."""
        text, ok = QInputDialog.getText(
            self, f'{entry.label} mate',
            f'{entry.parameter.capitalize()} (with its unit):',
            text='0.25 * inch' if entry.parameter == 'distance'
                 else '90 * degree')
        return text if ok else None

    def _apply_mate(self, entry, *, from_snap: bool = False) -> None:
        """Palette choice → preview → the file, with the waiting made visible.

        Distance and Coincident enter the gap scrubber first (unless this
        call *is* the snap commit). Other kinds still preview immediately.
        """
        from kenforma.ui.mate_controller import KIND_COINCIDENT, KIND_DISTANCE
        from kenforma.ui.picking import Refusal

        if (not from_snap
                and entry.key in (KIND_COINCIDENT, KIND_DISTANCE)
                and self._mate.ready):
            self._enter_mate_snap(kind=entry.key)
            return

        value = ''
        # Tangent's radius comes from the picked cylinder, not a typed
        # number — the pick already names a face whose radius the
        # kernel knows. Distance from a snap uses the live gap.
        # Angle still asks.
        if from_snap and entry.key == KIND_DISTANCE:
            value = self._mate.snap_preview().value or '0.0 * inch'
        elif entry.parameter and entry.parameter != 'radius':
            value = self._mate_value(entry)
            if value is None:
                self._statusbar.show_message(self._mate.session.prompt())
                return

        source = self._editor.text()
        request = self._mate.build_request(entry.key, source, value=value)
        if isinstance(request, Refusal):
            self._statusbar.show_error(str(request))
            return

        # The saved file, not the recovery cache. _active_path() is the
        # cache while the document is untitled, and sibling parts would
        # then resolve from there instead of the designs folder.
        path = self._file_path
        if path is None:
            self._statusbar.show_error(
                'Save the assembly before mating — the preview runs the file '
                'from beside its parts.')
            return

        # Andrew's answer was the whole assembly, which is slow enough to
        # need saying so: the busy cursor and the message go up before the
        # solve and come down in the finally.
        self._statusbar.show_message(self._mate.busy_message(request))
        QApplication.setOverrideCursor(QCursor(Qt.CursorShape.WaitCursor))
        QApplication.processEvents()
        try:
            runner = self._mate_runner_factory()
            token = getattr(self, '_warm_document_id', None)
            if token is not None:
                runner._warm_document_id = token
            outcome = self._mate.run_preview(
                request, source, path, runner,
                before=getattr(self._mate_result, 'assembly_solve_result',
                               None))
        finally:
            QApplication.restoreOverrideCursor()

        written = self._mate.accept()
        if isinstance(written, Refusal):
            self._mate_action.setChecked(self._mate.active)
            self._refresh_authoring_chrome()
            self._statusbar.show_error(str(written))
            if outcome.detail:
                self._error_panel.show_error(
                    f'{outcome.message}\n\n{outcome.detail}')
            return

        self._editor.setText(written.source)
        self._clear_highlight()
        self._dirty = True
        self._update_title()
        if not self._mate.active:
            self._release_mate_keyboard()
        self._clear_mate_snap()
        self._refresh_authoring_chrome()
        self._statusbar.show_message(written.message)
        self._run_now_after_edit()

    # ── U1 item 6: drag a view on the sheet ───────────────────────────────────

    def _connect_view_dragging(self) -> None:
        """Connect the drawing panel's drag signal, once.

        The panel does not exist until the first ``.kendraw`` renders,
        and the viewport rebuilds its tab bar on every run — so this is
        called after each render and guards against connecting twice
        rather than assuming a moment when the panel is known to be new.
        """
        panel = getattr(self._viewport, 'drawing_preview', None)
        if panel is None or getattr(self, '_view_drag_panel', None) is panel:
            return
        panel.view_moved.connect(self._on_view_moved)
        panel.dimension_resized.connect(self._on_dimension_resized)
        self._view_drag_panel = panel

    def _on_view_moved(self, index: int, x_mm: float, y_mm: float) -> None:
        """A dragged view, as a diff in the .kendraw the editor holds.

        Nothing moved on screen while the drag was happening except a
        ghost outline: what the user ends up looking at is the re-render
        of the edited file. That is the U1 principle at its most literal,
        and it is also why a refusal here costs nothing — the sheet on
        screen was never changed to begin with.
        """
        from kenforma.ui.picking import Refusal
        from kenforma.ui.view_drag import apply_move

        panel = getattr(self, '_view_drag_panel', None)
        drawing = getattr(getattr(panel, 'result', None), 'drawing', None)
        views = getattr(drawing, 'views', None) or ()

        edit = apply_move(self._editor.text(), index, x_mm, y_mm,
                          view_count=len(views),
                          label=self._view_label(drawing, index))
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return

        self._editor.setText(edit.text)
        self._editor.go_to_line(edit.constant_line)
        self._dirty = True
        self._update_title()
        if edit.promoted:
            self._statusbar.show_message(
                f'{edit.summary} — the position moved out of the call into '
                f'a constant, so the next drag is one number.')
        else:
            self._statusbar.show_message(edit.summary)
        self._run_now_after_edit()

    @staticmethod
    def _view_label(drawing, index: int) -> str:
        """What to call this view in a message, if anything is known."""
        views = getattr(drawing, 'views', None) or ()
        if 0 <= index < len(views):
            return str(getattr(views[index], 'projection', '')
                       or f'view {index + 1}')
        return f'view {index + 1}'

    # ── U1 item 3: a dragged dimension ────────────────────────────────────────

    def _drawing_on_screen(self):
        """The ``Drawing`` the preview is showing, or None."""
        panel = getattr(self, '_view_drag_panel', None)
        return getattr(getattr(panel, 'result', None), 'drawing', None)

    def _part_source_for(self, drawing, index: int):
        """``(path, source, label)`` for the part a dimension measures.

        A dimension is written in the ``.kendraw`` and measures a part
        that lives somewhere else, so the file this edit belongs in is
        almost never the one in the editor. ``Drawing.part_refs`` is
        where the loader recorded which file each part came from, and
        matching on the Part object rather than on a name is what makes
        this exact for a sheet with two parts on it.

        Returns a :class:`Refusal` when there is nothing to trace
        through, so the caller has one thing to check.
        """
        from kenforma.ui.picking import Refusal

        annotations = getattr(drawing, 'annotations', ()) or ()
        if not 0 <= index < len(annotations):
            return Refusal('That dimension is not on this sheet any more.',
                           'Run the drawing again (F5) and drag it again.')
        annotation = annotations[index]
        label = self._dimension_label(annotation, index)
        part = getattr(getattr(annotation, 'from_', None), 'view', None)
        part = getattr(part, 'part', None)
        for ref in getattr(drawing, 'part_refs', ()) or ():
            if getattr(ref, 'part', None) is part:
                try:
                    return Path(ref.path), Path(ref.path).read_text(encoding='utf-8'), label
                except (OSError, UnicodeDecodeError) as exc:
                    return Refusal(
                        f'Could not read {Path(ref.path).name}: {exc}.',
                        'The dimension traces back to that file, so it is '
                        'the one this drag would edit.')
        return Refusal(
            f'This drawing does not say which file {label} measures.',
            'A dimension is traced back through the part the drawing '
            'loaded, and this sheet has none — load the part with '
            'd.load_part(__file__, ...) and run again (F5).')

    @staticmethod
    def _dimension_label(annotation, index: int) -> str:
        """What to call this dimension in a message."""
        for attr in ('name', 'label'):
            text = getattr(annotation, attr, '')
            if text:
                return str(text)
        return f'dimension {index + 1}'

    def _on_dimension_resized(self, index: int, new_length_mm: float) -> None:
        """A dragged dimension, as a diff in the part it measures.

        The edit is in the **part**, not in the ``.kendraw`` the editor
        is holding — the number a dimension prints is a property of the
        part, and the drawing only reports it. So this traces the value
        back to the one constant that produced it and then does one of
        two things:

        * the part *is* the file in the editor — the buffer is rewritten
          and re-run, exactly as a dragged view is. The author is looking
          at the text that changes, so nothing is asked;
        * the part is another file — the edit is **written, after the
          author confirms it**, naming the file and the line. Andrew's
          decision of 2026-09-09; #270 shipped this half as show-only
          because a drag on one document silently rewriting a second one
          is not something a seat decides on its own.

        The confirmation is the whole of the safeguard, so it says the
        three things needed to answer it: which file, which line, and
        what the line becomes.
        """
        from kenforma.ui.dimension_drag import apply_resize
        from kenforma.ui.picking import Refusal

        drawing = self._drawing_on_screen()
        found = self._part_source_for(drawing, index)
        if isinstance(found, Refusal):
            self._statusbar.show_error(str(found))
            return
        path, source, label = found

        boxes = {b.index: b for b in self._dimension_boxes(drawing)}
        box = boxes.get(index)
        if box is None:
            self._statusbar.show_error(
                'That dimension could not be measured on this sheet. '
                'Run the drawing again (F5).')
            return

        edit = apply_resize(source, box.length_mm, new_length_mm, label=label)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return

        if self._file_path is not None and Path(self._file_path) == path:
            self._editor.setText(edit.text)
            self._editor.go_to_line(edit.constant_line)
            self._dirty = True
            self._update_title()
            self._statusbar.show_message(
                f'{edit.summary} — the value moved out of the call into a '
                f'constant, so the next drag is one number.'
                if edit.promoted else edit.summary)
            self._run_now_after_edit()
            return

        self._write_part_edit(path, edit, label)

    def _write_part_edit(self, path: Path, edit, label: str) -> None:
        """Ask, then write ``edit`` into ``path`` and re-render.

        A file the author is not looking at, so the question is asked
        before anything is written and defaults to No — the drag is a
        gesture on a *drawing*, and a mis-grab that silently rewrote a
        part would be found later, by its consequences.

        The pin looks after itself. The ``.kendraw`` records the part's
        SHA-256, and writing the part invalidates it — but ``load_part``
        rewrites the pin on the next run and warns while it does, which
        is the mechanism the drawings seat built for exactly this, and
        the re-render below is that run.
        """
        answer = QMessageBox.question(
            self, 'Change the part?',
            f'{label} traces to {edit.constant_name} in {path.name}, '
            f'line {edit.constant_line}.\n\n'
            f'    {edit.summary}\n\n'
            f'{path.name} is not open in the editor. Write the change to '
            f'it?',
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            self._statusbar.show_message(f'{path.name} was not changed.')
            return

        try:
            path.write_text(edit.text, encoding='utf-8')
        except OSError as exc:
            self._statusbar.show_error(
                f'Could not write {path.name}: {exc}')
            return

        self._statusbar.show_message(
            f'{edit.summary} in {path.name} — the drawing is re-rendering, '
            f'and its hash pin for that part updates with it.')
        # One re-run does all of it: the .kendraw executes, load_part
        # reads the edited part and rewrites the stale pin, and the run's
        # own success path re-renders the sheet. Rendering here as well
        # would draw the old Drawing over the new one.
        self._run_now_after_edit()

    @staticmethod
    def _dimension_boxes(drawing) -> list:
        from kenforma.ui.dimension_drag import dimension_boxes
        return dimension_boxes(drawing) if drawing is not None else []

    def _on_part_selected(self, name):
        # Kept so the viewport's ring can offer that instance's own
        # actions. The GL widget knows an index; this is the only place
        # the name is already in hand. The assembly tree jumps the same
        # way the feature tree jumps on a DeCAD status-bar click:
        # select_instance expands, selects, and scrolls.
        self._selected_instance_name = name or ''
        view = self._assembly_view()
        if view is not None:
            if name:
                if hasattr(view, 'select_instance'):
                    view.select_instance(name)
            elif hasattr(view, 'clear_instance_selection'):
                view.clear_instance_selection()
        else:
            # A part run has no assembly tree. The 3D pick still has
            # to land on a row — the part-container (body) row, the
            # same jump select_instance is for an assembly (UXC A).
            tree = getattr(self._viewport, '_feature_tree_widget', None)
            if tree is not None:
                if name:
                    if hasattr(tree, 'select_solid'):
                        tree.select_solid(name)
                    elif hasattr(tree, 'select_feature'):
                        tree.select_feature(name)
                elif hasattr(tree, 'clear_feature_selection'):
                    tree.clear_feature_selection()
                else:
                    inner = getattr(tree, '_tree', None)
                    if inner is not None:
                        inner.setCurrentItem(None)
        if name:
            self._statusbar.show_message(f'Selected: {name}')
        else:
            self._statusbar.show_message('No selection')

    def _assembly_view(self):
        """The live AssemblyView, or None when this run is a part."""
        return getattr(self._viewport, '_previews', {}).get('__assembly__')

    def _on_assembly_instance_selected(self, inst) -> None:
        """A tree click. The row is already current; name the instance."""
        name = getattr(inst, 'name', '') or ''
        self._selected_instance_name = name
        from kenforma.ui.tree_pick_selection import share_tree_pick
        share_tree_pick(self, name, feature=False)
        if name:
            self._statusbar.show_message(f'Selected: {name}')

    def _selected_instance(self):
        """The PartInstance the last click selected, or None."""
        name = getattr(self, '_selected_instance_name', '')
        assembly = getattr(self._mate_result, 'assembly', None)
        if not name or assembly is None:
            return None
        for inst in getattr(assembly, 'instances', ()):
            if getattr(inst, 'name', None) == name:
                return inst
        for sub in getattr(assembly, 'subassemblies', ()) or ():
            if getattr(sub, 'name', None) == name:
                return sub
        return None

    def _viewport_ring_entries(self) -> list:
        """The six directions the ring offers — always the same six.

        U2 step 5. This used to build a list that grew and shrank: two
        entries with nothing picked, four with an instance selected, and
        a *different* four in a part run — so the third direction was
        Transparent in an assembly and Drag dimension in a part editor.
        The docstring here already said why that was wrong ("a ring
        teaches directions, and directions that move with the situation
        teach nothing"); only two of the six obeyed it.

        The order and the reasons live in
        :mod:`kenforma.ui.viewport_ring`, which needs no display and is
        tested without one. This supplies the two things a pure module
        cannot know: the window's state, and whether a part is selected.
        """
        from kenforma.ui.viewport_ring import ring_entries

        return ring_entries(self._menu_state(),
                            has_instance=self._selected_instance() is not None)

    def _open_viewport_ring(self, global_pos) -> None:
        """The radial, on a right *hold*. U2's gesture for it."""
        chosen = self._choose_from_ring(self._viewport_ring_entries(),
                                        at=global_pos)
        if chosen is None:
            return
        self._act_on_viewport_entry(chosen)

    def _show_sketch_ring_reason(self, reason: str, where=None) -> None:
        """A disabled slot's reason, for about 1.5 s. The tool stays.

        The status bar keeps a copy. The tooltip is at the release
        point, which is where the hand still is.
        """
        from PyQt6.QtCore import QRect, QTimer
        from PyQt6.QtWidgets import QToolTip

        from kenforma.ui.radial_menu_model import REASON_HOLD_MS

        self._statusbar.show_message(reason)
        if where is not None:
            QToolTip.showText(where, reason, self, QRect(), REASON_HOLD_MS)

        def clear(token=reason):
            label = getattr(self._statusbar, '_msg_label', None)
            if label is not None and label.text() == token:
                self._statusbar.show_message('')

        QTimer.singleShot(REASON_HOLD_MS, clear)

    def _menu_state(self):
        """What the entry builder needs to know that a pick cannot say."""
        from kenforma.ui.context_menu import MenuState
        from kenforma.ui.feature_drag import draggable_parameter

        assembly = getattr(self._mate_result, 'assembly', None)
        feature = self._selected_feature() if assembly is None else None
        parameter = draggable_parameter(feature) if feature is not None else None
        self._sync_tree_move_context()
        view = self._assembly_view()
        session = getattr(view, 'visibility_session', None)
        instance = self._selected_instance() if assembly is not None else None
        instance_hidden = False
        is_sub = False
        sub_flex = False
        if instance is not None:
            from kenforma.ui.assembly_actions import (
                is_flexible, is_hidden, is_subassembly,
            )
            instance_hidden = is_hidden(instance)
            is_sub = is_subassembly(instance)
            sub_flex = is_flexible(instance)
        return MenuState(
            in_assembly=assembly is not None,
            mate_active=bool(self._mate.active),
            named_faces_open=self._dock_is_open(
                getattr(self, '_named_face_dock', None)),
            has_part=getattr(self, '_last_part', None) is not None,
            draggable_parameter=parameter or '',
            draggable_mate=self._draggable_mate_name() if assembly is not None
                           else '',
            draggable_sketch_dimension=bool(
                self._viewport.draggable_sketch_dimensions),
            gizmo_on=bool(getattr(self._viewport, 'gizmo_mode', False)),
            sketch_dimension_on=bool(
                getattr(self._viewport, 'sketch_dimension_mode', False)),
            can_fit=hasattr(self._gl(), 'fit_scene'),
            can_home=bool(
                getattr(self._viewport, 'home_pose', None) is not None
                or hasattr(self._gl(), 'fit_scene')),
            sketch_on_plane_on=bool(
                getattr(self, '_sketch_on_plane', None)
                and self._sketch_on_plane.active),
            drawing_doc=self._ui_context() == 'drawing',
            sketch_active=self._sketch_canvas_active(),
            sketch_chaining=self._sketch_chaining(),
            sketch_single_dimension=self._sketch_single_dimension(),
            rollback_active=self._part_rollback_active(),
            sketch_entity=getattr(self._viewport, 'last_menu_overlay', None),
            sketch_selection=tuple(getattr(
                self._viewport, 'selected_overlay_lines', ()) or ()),
            sketch_hit_kind=str(getattr(
                self._viewport, 'last_menu_hit_kind', '') or ''),
            smart_dimension_active=bool(
                getattr(self._viewport, 'smart_dimension', False)),
            smart_dimension_picks=bool(
                getattr(getattr(self, '_smart_session', None), 'picks', None)),
            isolating=bool(session is not None and session.isolating),
            instance_hidden=instance_hidden,
            is_subassembly=is_sub,
            subassembly_flexible=sub_flex,
        )
        self._sync_tree_move_context()

    def _sketch_chaining(self) -> bool:
        """A tool is armed, or an entity is still in progress."""
        if not self._sketch_canvas_active():
            return False
        viewport = self._viewport
        if getattr(viewport, 'smart_dimension', False):
            return True
        if getattr(viewport, 'trim_kind', None):
            return True
        if getattr(viewport, 'constraint_kind', None):
            return True
        session = getattr(viewport, '_draw_session', None)
        if session is not None and getattr(session, 'pending', False):
            return True
        tool = getattr(viewport, 'sketch_tool', 'auto') or 'auto'
        return tool not in ('auto', 'select')

    def _sketch_canvas_active(self) -> bool:
        """True when empty canvas should offer the sketch tools.

        A sitting sketch plane in a part. An assembly and a drawing
        keep the menus they already had.
        """
        if getattr(self._mate_result, 'assembly', None) is not None:
            return False
        if self._ui_context() == 'drawing':
            return False
        viewport = getattr(self, '_viewport', None)
        return getattr(viewport, 'sketch_plane', None) is not None

    def _menu_target(self):
        """What the right-click was aimed at."""
        from kenforma.ui.context_menu import (
            EMPTY, SKETCH_DIMENSION, SKETCH_ENTITY, Target, classify,
        )
        from kenforma.ui.sketch_constraint import (
            OverlayCircle, OverlayLine, OverlayPoint,
        )

        if self._sketch_canvas_active():
            dimension = self._dimension_at_menu()
            self._viewport._last_menu_dimension = dimension
            if dimension is not None:
                self._clear_relation_for_sketch_menu()
                return Target(SKETCH_DIMENSION, identifier=dimension.key)
            entity = getattr(self._viewport, 'last_menu_overlay', None)
            if isinstance(entity, (OverlayLine, OverlayPoint, OverlayCircle)):
                self._clear_relation_for_sketch_menu()
                return Target(
                    SKETCH_ENTITY,
                    identifier=str(getattr(entity, 'key', '') or ''))
            # Host B-rep is the canvas while a sketch is sitting.
            # classify(last_menu_pick) would return FACE_IN_PART after
            # Sketch on Face and hide the sketch tools (#3038).
            return Target(EMPTY)

        idle = getattr(self._viewport, 'last_menu_idle_sketch', None)
        if idle:
            from kenforma.ui.context_menu import IDLE_SKETCH
            return Target(IDLE_SKETCH, identifier=str(idle))

        assembly = getattr(self._mate_result, 'assembly', None)
        return classify(getattr(self._viewport, 'last_menu_pick', None),
                        in_assembly=assembly is not None)

    def _dimension_at_menu(self):
        """The dimension under the last right-click, or None."""
        from kenforma.ui.sketch_click import dimension_under

        viewport = self._viewport
        return dimension_under(
            self._sitting_live_sketch(),
            self._editor.text(),
            getattr(viewport, 'sketch_plane', None),
            getattr(viewport, 'last_menu_uv', None),
        )

    def _sketch_single_dimension(self) -> bool:
        """True when Edit value has one dimension to edit."""
        from kenforma.ui.sketch_click import OverlayDimension

        selected = tuple(getattr(
            self._viewport, 'selected_overlay_lines', ()) or ())
        dims = [item for item in selected
                if isinstance(item, OverlayDimension)]
        return len(dims) <= 1

    def _adopt_sketch_click(self, target) -> None:
        """Right-click selects, then the command acts on that selection.

        The clicked entity is already selected: keep the selection.
        Otherwise the selection becomes that entity.
        """
        from kenforma.ui import context_menu as cm
        from kenforma.ui.sketch_click import clicked_selection

        if target is None or target.kind not in (
                cm.SKETCH_ENTITY, cm.SKETCH_DIMENSION):
            return
        if target.kind == cm.SKETCH_DIMENSION:
            clicked = getattr(self._viewport, 'last_menu_dimension', None)
        else:
            clicked = getattr(self._viewport, 'last_menu_overlay', None)
        if clicked is None:
            return
        self._clear_relation_for_sketch_menu()
        selected = clicked_selection(
            self._viewport.selected_overlay_lines, clicked)
        self._viewport.set_selected_overlay_lines(selected)

    def _clear_relation_for_sketch_menu(self) -> None:
        """Drop a chip selection when the right-click is a dimension or entity."""
        viewport = getattr(self, '_viewport', None)
        clearer = getattr(viewport, 'clear_relation_selection', None)
        if callable(clearer):
            clearer()

    def _open_viewport_menu_from_keyboard(self) -> None:
        """Menu key / Shift+F10: the right-click menu at the selection."""
        from kenforma.ui.keyboard_menu import (
            apply_keyboard_menu_plan,
            cursor_in_widget,
            face_pick_local,
            global_from_local,
            project_overlay_uv,
            resolve_keyboard_menu,
            selected_menu_pick,
            widget_size,
        )

        viewport = getattr(self, '_viewport', None)
        if viewport is None:
            return
        surface = self._gl() or viewport
        width, height = widget_size(surface)
        cursor = cursor_in_widget(surface)
        hover = getattr(viewport, 'entity_hover', None)
        plan = resolve_keyboard_menu(
            sketch_active=self._sketch_canvas_active(),
            selected=tuple(getattr(viewport, 'selected_overlay_lines', ()) or ()),
            hovered=hover,
            cursor=cursor,
            view_size=(width, height),
            project_uv=lambda uv: project_overlay_uv(viewport, uv),
            selected_face=getattr(self, '_selected_face_identifier', '') or '',
            selected_instance=getattr(self, '_selected_instance_name', '') or '',
            hover_pick=getattr(viewport, '_last_pick_result', None),
            selected_pick=selected_menu_pick(self),
            face_pick_point=face_pick_local(viewport, cursor),
        )
        apply_keyboard_menu_plan(viewport, plan)
        self._open_viewport_menu(
            global_from_local(surface, plan.local_x, plan.local_y))

    def _open_viewport_menu(self, global_pos) -> None:
        """The context menu, on a right *click* — U2 step 3.

        Its contents depend on what the cursor is over. Step 1 split the
        gesture so this opens at all; until now it showed the ring's
        entries wherever you clicked, which is the thing the design note
        says SolidWorks and NX do not do.

        The target comes from the viewport, which picked at the *press*
        position when it decided the gesture was a click. Empty space is
        a target like any other and gets the view-wide entries, so this
        never opens an empty menu.
        """
        from kenforma.ui.context_menu import toolbar_entries

        if (getattr(self, '_mate', None) is not None
                and self._mate.active and self._mate.ready):
            self._open_mate_palette()
            return

        target = self._menu_target()
        self._adopt_sketch_click(target)
        entries = self._entries_for_target(target)
        chosen = self._choose_from_menu(
            entries, at=global_pos,
            toolbar=toolbar_entries(target, self._menu_state_for(target)))
        if chosen is None:
            return
        self._act_on_viewport_entry(chosen, target)

    def _fit_to_view(self) -> None:
        """Re-frame the selection, or the whole loaded scene — the Fit row.

        ``fit_scene`` is the GPU seat's (#397) and answers whether it
        framed anything, so an empty viewport gets a sentence rather
        than a menu entry that silently did nothing. The row is already
        disabled when the widget has no such method at all; this handles
        the other case, where it has one and there is nothing to frame.
        A selected feature or instance is framed via ``fit_bounds`` when
        a bbox is already available; otherwise the whole model.
        """
        from kenforma.ui.safe_camera import (
            NO_VIEWPORT, fit_message, is_lost,
        )

        gl = self._gl()
        if gl is None or not (
                hasattr(gl, 'fit_scene') or hasattr(gl, 'fit_bounds')):
            self._statusbar.show_error(NO_VIEWPORT)
            return
        was_lost = is_lost(
            self._viewport.current_camera_pose(),
            getattr(self._viewport, 'home_pose', None))
        bounds = self._selection_bounds_for_fit()
        if bounds is None:
            bounds = self._fit_bounds_with_sketches()
        framed = bool(self._viewport.fit_view(bounds))
        self._statusbar.show_message(
            fit_message(framed=framed, was_lost=was_lost,
                        selection=bool(bounds) and framed))

    def _go_home(self) -> None:
        """Restore the load-time camera — the Home row.

        Known-good framing from the last successful load. With no
        snapshot, default isometric + ``fit_scene``. Recovery if the
        camera had wandered into empty or upside-down space.
        """
        from kenforma.ui.safe_camera import (
            NO_VIEWPORT, home_message, is_lost,
        )

        gl = self._gl()
        if gl is None:
            self._statusbar.show_error(NO_VIEWPORT)
            return
        was_lost = is_lost(
            self._viewport.current_camera_pose(),
            getattr(self._viewport, 'home_pose', None))
        restored = bool(self._viewport.go_home())
        self._statusbar.show_message(
            home_message(restored=restored, was_lost=was_lost))

    def _selection_bounds_for_fit(self):
        """AABB for the current selection, or None to fit the scene.

        Feature first (DeCAD already frames one via ``feature_frame_si``).
        A selected assembly instance uses ``part.bbox_si`` plus its
        transform — no trip through ``ui/gl/compiler``.
        """
        from kenforma.ui.edit_debug import feature_frame_si
        from kenforma.ui.safe_camera import world_aabb

        name = getattr(self, '_selected_feature_name', '') or ''
        box = feature_frame_si(getattr(self, '_last_part', None), name)
        if box is not None:
            return box
        inst = self._selected_instance()
        if inst is None:
            return None
        part = getattr(inst, 'part', None)
        if part is None or not hasattr(part, 'bbox_si'):
            return None
        try:
            lo, hi = part.bbox_si()
        except (AttributeError, RuntimeError, TypeError, ValueError):
            return None
        transform = getattr(inst, 'transform', None)
        return world_aabb(lo, hi, transform)

    def _fit_bounds_with_sketches(self):
        """Scene AABB unioned with visible unconsumed sketches (#3416)."""
        from kenforma.ui.sketch_normal_to import (
            union_aabb, visible_sketch_aabb,
        )

        scene = None
        gl = self._gl()
        getter = getattr(gl, 'scene_bounds', None)
        if callable(getter):
            try:
                scene = getter()
            except (AttributeError, RuntimeError, TypeError, ValueError):
                scene = None
        return union_aabb(scene, visible_sketch_aabb(self))

    def _property_rows(self, target) -> list:
        """The ``(label, value)`` pairs for one target.

        Built as data by ``kenforma.ui.properties`` and only rendered
        here. #361 is why: the Ctrl+? sheet spent four merges telling
        users the app made automatic git commits, and nothing caught it
        because the only test on that dialog asserted that it *built*.
        A dialog whose content is a pure function has its content
        asserted.
        """
        from kenforma.ui import context_menu as cm
        from kenforma.ui.properties import (
            edge_properties, face_properties, instance_properties,
            sketch_entity_properties,
        )

        if target is None:
            return []
        if target.kind == cm.SKETCH_ENTITY:
            entity = getattr(self._viewport, 'last_menu_overlay', None)
            if entity is None:
                wanted = str(target.identifier or '')
                for item in getattr(
                        self._viewport, 'overlay_entities', ()) or ():
                    if str(getattr(item, 'key', '') or '') == wanted:
                        entity = item
                        break
            selected = tuple(getattr(
                self._viewport, 'selected_overlay_lines', ()) or ())
            return sketch_entity_properties(entity, selected=selected)
        if target.is_edge:
            part = self._instance_named(target.instance_name)
            return edge_properties(
                target.identifier or '',
                instance_name=target.instance_name,
                part_name=str(getattr(getattr(part, 'part', None), 'name', '')
                              or ''))
        if target.is_face:
            row = self._named_face_row(target.instance_name or '',
                                       target.identifier or '')
            part = self._instance_named(target.instance_name)
            return face_properties(
                target.identifier or '', row,
                instance_name=target.instance_name,
                part_name=str(getattr(getattr(part, 'part', None), 'name', '')
                              or ''))
        if target.kind == cm.INSTANCE:
            instance = self._instance_named(target.instance_name)
            if instance is None:
                return []
            return instance_properties(instance, name=target.instance_name or '')
        return []

    def _show_properties(self, target) -> None:
        """The Properties row of the context menu.

        Sketch entities get a dialog with a For construction checkbox
        that writes on change. Faces, edges, and instances stay a
        message box: a handful of lines a user reads and dismisses.
        """
        from kenforma.ui import context_menu as cm

        if target is not None and getattr(target, 'kind', '') == cm.SKETCH_ENTITY:
            self._show_sketch_entity_properties(target)
            return
        rows = self._property_rows(target)
        if not rows:
            self._statusbar.show_error(
                'Nothing to show properties for — the run does not have '
                'that edge, face or instance.')
            return
        from kenforma.ui.properties import as_text

        box = QMessageBox(self)
        box.setWindowTitle('Properties')
        box.setText(as_text(rows))
        box.setIcon(QMessageBox.Icon.NoIcon)
        box.setStandardButtons(QMessageBox.StandardButton.Close)
        box.exec()

    def _show_sketch_entity_properties(self, target, *, exec_dialog=True):
        """Entity properties with a For construction checkbox."""
        from PyQt6.QtWidgets import (
            QCheckBox, QDialog, QDialogButtonBox, QFormLayout, QLabel,
        )

        from kenforma.ui.sketch_entity_feedback import construction_check_state

        rows = self._property_rows(target)
        if not rows:
            self._statusbar.show_error(
                'Nothing to show properties for — click a sketch entity.')
            return None
        entities = self._sketch_delete_targets()
        previous = getattr(self, '_sketch_properties_dialog', None)
        if previous is not None:
            try:
                previous.close()
            except RuntimeError:
                pass
        dialog = QDialog(self)
        dialog.setObjectName('sketchEntityProperties')
        dialog.setWindowTitle('Properties')
        # Modeless so a Line click-click chain can continue (and
        # Construction can be toggled) while Properties is open (#3419).
        dialog.setModal(False)
        dialog.setWindowModality(Qt.WindowModality.NonModal)
        dialog.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        self._sketch_properties_dialog = dialog
        self._sketch_properties_keys = self._sketch_properties_entity_keys(
            entities)
        form = QFormLayout(dialog)
        for label, value in rows:
            if label == 'For construction':
                continue
            form.addRow(label, QLabel(str(value), dialog))
        box = QCheckBox('For construction', dialog)
        box.setObjectName('forConstruction')
        origin = any(
            str(getattr(item, 'name', '') or '') == 'origin'
            for item in entities)
        box.setEnabled(bool(entities) and not origin)

        def _sync_box(state=None):
            if state is None:
                state = construction_check_state(entities)
            box.blockSignals(True)
            box.setTristate(state is None)
            if state is True:
                box.setCheckState(Qt.CheckState.Checked)
            elif state is None:
                box.setCheckState(Qt.CheckState.PartiallyChecked)
            else:
                box.setCheckState(Qt.CheckState.Unchecked)
            box.blockSignals(False)

        def _write(state):
            if not isinstance(state, Qt.CheckState):
                try:
                    state = Qt.CheckState(state)
                except (TypeError, ValueError):
                    return
            if state == Qt.CheckState.PartiallyChecked:
                return
            want = state == Qt.CheckState.Checked
            self._toggle_sketch_construction(want=want, entities=entities)
            _sync_box(want)

        _sync_box()
        changed = getattr(box, 'checkStateChanged', None)
        (changed or box.stateChanged).connect(_write)
        form.addRow(box)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(dialog.reject)
        buttons.accepted.connect(dialog.accept)
        form.addRow(buttons)
        if exec_dialog:
            dialog.show()
            dialog.raise_()
        return dialog

    def _sketch_properties_entity_keys(self, entities=None) -> tuple:
        """Stable keys for the sitting Properties dialog's selection."""
        if entities is None:
            entities = self._sketch_delete_targets()
        return tuple(
            str(getattr(item, 'key', '') or getattr(item, 'name', '') or '')
            for item in entities)

    def _refresh_sketch_entity_properties(self) -> None:
        """Rebuild Properties when the overlay selection changes (#3424 A1).

        An empty selection leaves the sitting dialog so For construction
        still writes the pick that opened it. A different entity rebuilds
        the form so the checkbox writes that entity.
        """
        dialog = getattr(self, '_sketch_properties_dialog', None)
        if dialog is None:
            return
        try:
            visible = dialog.isVisible()
        except RuntimeError:
            self._sketch_properties_dialog = None
            self._sketch_properties_keys = ()
            return
        if not visible:
            return
        entities = self._sketch_delete_targets()
        if not entities:
            return
        keys = self._sketch_properties_entity_keys(entities)
        if keys == getattr(self, '_sketch_properties_keys', None):
            return
        from kenforma.ui import context_menu as cm

        entity = entities[0]
        self._viewport._last_menu_overlay = entity
        self._show_sketch_entity_properties(
            cm.Target(
                cm.SKETCH_ENTITY,
                identifier=str(getattr(entity, 'key', '') or '')))

    def _menu_state_for(self, target):
        """``_menu_state`` with the target's own section answer folded in.

        Shared by the menu and its toolbar so the two cannot disagree
        about whether this face can be cut along — the toolbar takes the
        head of the same list, and a state built twice is the way that
        stops being true.
        """
        state = self._menu_state()
        if target.is_face:
            planar = self._face_is_sectionable(target.identifier)
            state = replace(state,
                            face_is_sectionable=planar,
                            face_is_sketchable=planar)
            state = replace(
                state,
                face_is_cylindrical=self._face_is_cylindrical(
                    target.identifier))
        # RMB names an instance without selecting it. Hide/Show must
        # describe the click, not the last tree/3D selection.
        name = getattr(target, 'instance_name', None)
        if name:
            inst = self._instance_named(name)
            if inst is not None:
                from kenforma.ui.assembly_actions import (
                    is_flexible, is_hidden, is_subassembly,
                )
                state = replace(
                    state,
                    instance_hidden=is_hidden(inst),
                    is_subassembly=is_subassembly(inst),
                    subassembly_flexible=is_flexible(inst),
                )
        from kenforma.ui.context_menu import IDLE_SKETCH
        if getattr(target, 'kind', '') == IDLE_SKETCH:
            state = replace(
                state,
                idle_sketch_hidden=self._idle_sketch_is_hidden(
                    getattr(target, 'identifier', None) or ''),
            )
        return state

    def _entries_for_target(self, target) -> list:
        """The menu for one target, with the section entry's own answer.

        Whether the face can be cut along is settled here rather than in
        the entry builder, because it needs the part and the registry —
        and an entry that says it will section and then refuses is the
        thing worth spending a frame check to avoid.
        """
        from kenforma.ui.context_menu import entries_for
        from kenforma.ui.radial_menu_model import RadialItem
        from kenforma.ui.sketch_relations import (
            DELETE_RELATION_LABEL, KEY_DELETE_RELATION,
            KEY_SHOW_IN_RELATIONS, SHOW_IN_RELATIONS_LABEL,
        )

        relation = getattr(self._viewport, 'last_menu_relation', None)
        if relation is not None:
            return [
                RadialItem(
                    key=KEY_SHOW_IN_RELATIONS,
                    label=SHOW_IN_RELATIONS_LABEL,
                    glyph='display_delete_relations',
                    short='Panel',
                ),
                RadialItem(
                    key=KEY_DELETE_RELATION,
                    label=DELETE_RELATION_LABEL,
                    glyph='sketch_delete',
                    short='Delete',
                ),
            ]
        return entries_for(target, self._menu_state_for(target))

    def _face_is_sectionable(self, identifier: str) -> bool:
        """Whether a section through this face would produce a plane.

        True when it cannot be decided: the section reports its own
        reason, and greying an entry out on a failed guess would hide a
        working command. A cylinder is the case this actually catches —
        an axis is not a plane, and the two planes you could build from
        one are different sections.
        """
        from kenforma.geometry.face_frame import named_face_frame
        from kenforma.geometry.registry import FaceNotActiveError
        from kenforma.ui.section_plane import plane_from_frame

        part = getattr(self, '_last_part', None)
        if not identifier or part is None:
            return True
        try:
            frame = named_face_frame(part, identifier)
        except (FaceNotActiveError, KeyError, ValueError):
            return True
        return plane_from_frame(frame, label=identifier) is not None

    def _face_is_cylindrical(self, identifier: str) -> bool:
        """True when the named face is a predicted cylinder."""
        from kenforma.ui.wrap_place import face_is_cylindrical

        part = getattr(self, '_last_part', None)
        return face_is_cylindrical(part, identifier)

    def _act_on_viewport_entry(self, entry, target=None) -> None:
        """Dispatch one viewport entry by key, never by label.

        ``target`` is the context menu's; the ring has none and passes
        None, which lands every face entry on the panel's selection —
        the behaviour those commands had before the menu existed.
        """
        from kenforma.ui.assembly_actions import (
            ACTION_EXIT_ISOLATE, ACTION_FLEXIBLE, ACTION_HIDE, ACTION_ISOLATE,
            ACTION_OPEN, ACTION_TOGGLE_TRANSPARENCY,
        )
        from kenforma.ui import context_menu as cm

        key = str(getattr(entry, 'key', ''))
        identifier = getattr(target, 'identifier', None) or ''

        if key == cm.KEY_SKETCH_VISIBILITY:
            self._toggle_named_sketch_visibility(
                identifier
                or getattr(self._viewport, 'last_menu_idle_sketch', None)
                or '')
            return
        if key == cm.KEY_COPY_ID:
            panel = getattr(self, '_named_face_panel', None)
            if panel is not None:
                panel.copy_identifier(identifier)
            return
        if key == cm.KEY_INSERT_ID:
            self._insert_face_identifier(identifier)
            return
        if key == cm.KEY_RENAME_FACE:
            panel = getattr(self, '_named_face_panel', None)
            if panel is None or not panel.begin_rename(identifier):
                self._statusbar.show_error(
                    f'{identifier} has no row in the Named faces panel to '
                    f'rename — open the part it belongs to first.')
            return
        if key == cm.KEY_SECTION_FACE:
            self._section_by_face(identifier)
            return
        if key == cm.KEY_SKETCH_ON_FACE:
            self._sketch_on_face(identifier)
            return
        if key == cm.KEY_PLACE_HOLE:
            self._place_hole_on_face(identifier)
            return
        if key == cm.KEY_FILLET:
            self._place_fillet_on_edge(identifier)
            return
        if key == cm.KEY_CHAMFER:
            self._place_chamfer_on_edge(identifier)
            return
        if key == cm.KEY_DRAFT:
            self._place_draft_on_face(identifier)
            return
        if key == cm.KEY_SHELL:
            self._place_shell_on_face(identifier)
            return
        if key == cm.KEY_THICKEN:
            self._place_thicken_on_face(identifier)
            return
        if key == cm.KEY_OFFSET_FACE:
            self._place_offset_face_on_face(identifier)
            return
        if key == cm.KEY_DELETE_FACE:
            self._place_delete_face_on_face(identifier)
            return
        if key == cm.KEY_DATUM:
            self._place_datum_on_face(identifier)
            return
        if key == cm.KEY_TOLERANCE:
            self._place_tolerance_on_face(identifier)
            return
        if key == cm.KEY_DIMENSION:
            self._place_dimension_on_face(identifier)
            return
        if key == cm.KEY_COLOR:
            self._place_color_on_face(identifier)
            return
        if key == cm.KEY_PRESENT:
            self._place_present_on_face(identifier)
            return
        if key == cm.KEY_NAME_FACE:
            self._place_alias_on_face(identifier)
            return
        if key == cm.KEY_NTS:
            self._place_nts_on_face(identifier)
            return
        if key == cm.KEY_SL:
            self._place_sl_on_face(identifier)
            return
        if key == cm.KEY_NX:
            self._place_nx_on_face(identifier)
            return
        if key == cm.KEY_ST:
            self._place_st_on_face(identifier)
            return
        if key == cm.KEY_AL:
            self._place_al_on_face(identifier)
            return
        if key == cm.KEY_SPH:
            self._place_sph_on_face(identifier)
            return
        if key == cm.KEY_CR:
            self._place_cr_on_face(identifier)
            return
        if key == cm.KEY_SQ:
            self._place_sq_on_face(identifier)
            return
        if key == cm.KEY_DP:
            self._place_dp_on_face(identifier)
            return
        if key == cm.KEY_CB:
            self._place_cb_on_face(identifier)
            return
        if key == cm.KEY_CS:
            self._place_cs_on_face(identifier)
            return
        if key == cm.KEY_SF:
            self._place_sf_on_face(identifier)
            return
        if key == cm.KEY_TP:
            self._place_tp_on_face(identifier)
            return
        if key == cm.KEY_SLO:
            self._place_slo_on_face(identifier)
            return
        if key == cm.KEY_CHF:
            self._place_chf_on_face(identifier)
            return
        if key == cm.KEY_THR:
            self._place_thr_on_face(identifier)
            return
        if key == cm.KEY_TYP:
            self._place_typ_on_face(identifier)
            return
        if key == cm.KEY_EQSP:
            self._place_eqsp_on_face(identifier)
            return
        if key == cm.KEY_CF:
            self._place_cf_on_face(identifier)
            return
        if key == cm.KEY_BTW:
            self._place_btw_on_face(identifier)
            return
        if key == cm.KEY_AA:
            self._place_aa_on_face(identifier)
            return
        if key == cm.KEY_AO:
            self._place_ao_on_face(identifier)
            return
        if key == cm.KEY_LE:
            self._place_le_on_face(identifier)
            return
        if key == cm.KEY_DC:
            self._place_dc_on_face(identifier)
            return
        if key == cm.KEY_CFH:
            self._place_cfh_on_face(identifier)
            return
        if key == cm.KEY_BTWE:
            self._place_btwe_on_face(identifier)
            return
        if key == cm.KEY_DTT:
            self._place_dtt_on_face(identifier)
            return
        if key == cm.KEY_CFC:
            self._place_cfc_on_face(identifier)
            return
        if key == cm.KEY_MDT:
            self._place_mdt_on_face(identifier)
            return
        if key == cm.KEY_ENV:
            self._place_env_on_face(identifier)
            return
        if key == cm.KEY_FS:
            self._place_fs_on_face(identifier)
            return
        if key == cm.KEY_PRJ:
            self._place_prj_on_face(identifier)
            return
        if key == cm.KEY_IND:
            self._place_ind_on_face(identifier)
            return
        if key == cm.KEY_TPL:
            self._place_tpl_on_face(identifier)
            return
        if key == cm.KEY_UDP:
            self._place_udp_on_face(identifier)
            return
        if key == cm.KEY_TRL:
            self._place_trl_on_face(identifier)
            return
        if key == cm.KEY_FTL:
            self._place_ftl_on_face(identifier)
            return
        if key == cm.KEY_FUD:
            self._place_fud_on_face(identifier)
            return
        if key == cm.KEY_FUDO:
            self._place_fudo_on_face(identifier)
            return
        if key == cm.KEY_FTP:
            self._place_ftp_on_face(identifier)
            return
        if key == cm.KEY_FDV:
            self._place_fdv_on_face(identifier)
            return
        if key == cm.KEY_FUB:
            self._place_fub_on_face(identifier)
            return
        if key == cm.KEY_FAV:
            self._place_fav_on_face(identifier)
            return
        if key == cm.KEY_FRF:
            self._place_frf_on_face(identifier)
            return
        if key == cm.KEY_FBA:
            self._place_fba_on_face(identifier)
            return
        if key == cm.KEY_REF:
            self._place_ref_on_face(identifier)
            return
        if key == cm.KEY_BAS:
            self._place_bas_on_face(identifier)
            return
        if key == cm.KEY_DRV:
            self._place_drv_on_face(identifier)
            return
        if key == cm.KEY_UB:
            self._place_ub_on_face(identifier)
            return
        if key == cm.KEY_AVG:
            self._place_avg_on_face(identifier)
            return
        if key == cm.KEY_MMC:
            self._place_mmc_on_face(identifier)
            return
        if key == cm.KEY_DIA:
            self._place_dia_on_face(identifier)
            return
        if key == cm.KEY_DMMC:
            self._place_dmmc_on_face(identifier)
            return
        if key == cm.KEY_ARO:
            self._place_aro_on_face(identifier)
            return
        if key == cm.KEY_LIM:
            self._place_lim_on_face(identifier)
            return
        if key == cm.KEY_UDO:
            self._place_udo_on_face(identifier)
            return
        if key == cm.KEY_PM:
            self._place_pm_on_face(identifier)
            return
        if key == cm.KEY_APM:
            self._place_apm_on_face(identifier)
            return
        if key == cm.KEY_DSZ:
            self._place_dsz_on_face(identifier)
            return
        if key == cm.KEY_MSZ:
            self._place_msz_on_face(identifier)
            return
        if key == cm.KEY_STH:
            self._place_sth_on_face(identifier)
            return
        if key == cm.KEY_ORI:
            self._place_ori_on_face(identifier)
            return
        if key == cm.KEY_CHN:
            self._place_chn_on_face(identifier)
            return
        if key == cm.KEY_BSL:
            self._place_bsl_on_face(identifier)
            return
        if key == cm.KEY_ODN:
            self._place_odn_on_face(identifier)
            return
        if key == cm.KEY_TLD:
            self._place_tld_on_face(identifier)
            return
        if key == cm.KEY_HCS:
            self._place_hcs_on_face(identifier)
            return
        if key == cm.KEY_AAR:
            self._place_aar_on_face(identifier)
            return
        if key == cm.KEY_RAD:
            self._place_rad_on_face(identifier)
            return
        if key == cm.KEY_DLF:
            self._place_dlf_on_face(identifier)
            return
        if key == cm.KEY_LNF:
            self._place_lnf_on_face(identifier)
            return
        if key == cm.KEY_OFS:
            self._place_ofs_on_face(identifier)
            return
        if key == cm.KEY_DLN:
            self._place_dln_on_face(identifier)
            return
        if key == cm.KEY_ARS:
            self._place_ars_on_face(identifier)
            return
        if key == cm.KEY_RML:
            self._place_rml_on_face(identifier)
            return
        if key == cm.KEY_CRL:
            self._place_crl_on_face(identifier)
            return
        if key == cm.KEY_LSP:
            self._place_lsp_on_face(identifier)
            return
        if key == cm.KEY_OAH:
            self._place_oah_on_face(identifier)
            return
        if key == cm.KEY_AFL:
            self._place_afl_on_face(identifier)
            return
        if key == cm.KEY_SOS:
            self._place_sos_on_face(identifier)
            return
        if key == cm.KEY_ORS:
            self._place_ors_on_face(identifier)
            return
        if key == cm.KEY_WRAP:
            self._place_wrap_on_face(identifier)
            return
        if key == cm.KEY_SKETCH_ON_PLANE:
            # Was _toggle_sketch_on_plane, which only flipped the overlay
            # flag and never opened a sketch. This command picks a plane
            # or a flat face and writes one.
            self._start_sketch_on_plane()
            return
        if key == cm.KEY_FIT:
            self._fit_to_view()
            return
        if key == cm.KEY_HOME:
            self._go_home()
            return
        if key == cm.KEY_PROPERTIES:
            self._show_properties(target)
            return
        if self._act_on_sketch_canvas(key):
            return

        if key == 'mate_mode':
            self._mate_action.setChecked(not self._mate.active)
            self._toggle_mate_mode()
        elif key == 'named_faces':
            dock = getattr(self, '_named_face_dock', None)
            if dock is not None:
                dock.setVisible(not self._dock_is_open(dock))
        elif key == 'drag_feature':
            self._toggle_feature_gizmo()
        elif key == 'drag_mate':
            self._toggle_mate_gizmo()
        elif key == 'drag_sketch_dimension':
            self._toggle_sketch_dimension_mode()
        elif key == cm.KEY_MOVE_TRIAD:
            self._begin_triad(self._move_instance(target))
        elif key in (ACTION_HIDE, ACTION_ISOLATE):
            # RMB names the instance; it does not select. Same as Move.
            self._apply_instance_action(key, self._move_instance(target))
        elif key in (ACTION_FLEXIBLE, cm.KEY_FLEXIBLE):
            self._apply_instance_action(key, self._move_instance(target))
        elif key in (
                ACTION_TOGGLE_TRANSPARENCY, ACTION_OPEN,
                ACTION_EXIT_ISOLATE):
            self._apply_instance_action(key, self._selected_instance())

    @staticmethod
    def _dock_is_open(dock) -> bool:
        """Whether the user has this dock open.

        ``isHidden`` rather than ``isVisible``: a child of a window that
        has not been shown reports ``isVisible() is False`` however it
        was configured, so a toggle built on it reads the wrong state
        before the first ``show()`` — and answers the *dock's* own
        question, which is whether it was closed.
        """
        return dock is not None and not dock.isHidden()

    def _sync_tree_move_context(self) -> None:
        """Keep the part-tree solid Move row in the same states as the menu."""
        tree = getattr(getattr(self, '_viewport', None),
                       '_feature_tree_widget', None)
        setter = getattr(tree, 'set_chrome_context', None)
        if not callable(setter):
            return
        setter(
            in_assembly=getattr(self._mate_result, 'assembly', None) is not None,
            drawing_doc=self._ui_context() == 'drawing',
            sketch_active=self._sketch_canvas_active(),
        )

    def _part_rollback_active(self) -> bool:
        part = getattr(self, '_last_part', None)
        return (
            part is not None
            and getattr(part, 'rollback_index', None) is not None
        )

    def _start_triad_from_palette(self) -> None:
        """Ctrl+K Move. A part solid or an instance gets a triad."""
        self._begin_triad_for_selection()

    def _move_instance(self, target):
        """The component a context-menu Move / Hide / Isolate acts on.

        The right-clicked target names it. With no instance on that
        target, the selection is used.
        """
        name = getattr(target, 'instance_name', None) if target is not None else None
        if name:
            return self._instance_named(name)
        assembly = getattr(self._viewport, '_assembly', None)
        if assembly is None:
            return None
        return self._selected_instance()

    def _begin_triad_for_selection(self) -> None:
        assembly = getattr(self._viewport, '_assembly', None)
        self._begin_triad(self._selected_instance() if assembly is not None
                          else None)

    def _begin_triad(self, instance) -> None:
        from kenforma.ui.triad_input import begin_move

        assembly = getattr(self._viewport, '_assembly', None)
        host = getattr(self._viewport, '_gl_widget', None) or self._viewport
        part = None
        sketch_active = False
        rollback_active = False
        if assembly is None:
            part = getattr(self, '_last_part', None)
            sketch_active = self._sketch_canvas_active()
            rollback_active = self._part_rollback_active()
        message = begin_move(
            host, assembly=assembly, instance=instance, part=part,
            sketch_active=sketch_active, rollback_active=rollback_active)
        if getattr(host, '_triad_session', None) is None:
            self._viewport._triad_host = None
        else:
            self._viewport._triad_host = host
            try:
                from PyQt6.QtCore import Qt
                host.setFocus(Qt.FocusReason.OtherFocusReason)
            except (AttributeError, RuntimeError, TypeError):
                pass
        try:
            host.update()
        except (AttributeError, RuntimeError):
            pass
        self._statusbar.show_message(message)

    def _commit_triad(self) -> None:
        from kenforma.ui.triad_input import commit_active

        host = getattr(self._viewport, '_triad_host', None)
        if host is None:
            host = getattr(self._viewport, '_gl_widget', None)
        auto = False
        checkbox = getattr(self, '_auto_run_cb', None)
        if checkbox is not None:
            try:
                auto = bool(checkbox.isChecked())
            except (AttributeError, RuntimeError):
                auto = False
        before_commit = self._editor.text()
        message = commit_active(
            host, self._editor.text(), self._editor,
            assembly=getattr(self._viewport, '_assembly', None),
            auto_run=auto,
            run_now=None if auto else self._run_now_after_edit,
            source_undo=getattr(self, '_source_undo', None))
        if message:
            self._statusbar.show_message(message)
        try:
            if host is not None:
                host.update()
        except (AttributeError, RuntimeError):
            pass
        if self._editor.text() != before_commit:
            self._advance_insert_chain()

    def _refresh_insert_actions(self) -> None:
        """Enable Insert part… / Insert new part… only on a saved assembly."""
        from kenforma.ui.drawing_context import ui_context
        from kenforma.ui.drawing_buckets import CONTEXT_ASSEMBLY, CONTEXT_DRAWING
        from kenforma.ui.insert_part import (
            insert_gate, is_assembly_source, new_part_gate,
        )

        context = ui_context(self)
        is_drawing = context == CONTEXT_DRAWING
        is_assembly = context == CONTEXT_ASSEMBLY
        if not is_assembly and not is_drawing:
            try:
                is_assembly = is_assembly_source(self._editor.text())
            except (AttributeError, RuntimeError, TypeError):
                is_assembly = False
        enabled, reason = insert_gate(
            is_assembly=is_assembly,
            file_path=getattr(self, '_file_path', None),
            is_drawing=is_drawing)
        action = getattr(self, '_insert_part_action', None)
        if action is not None:
            action.setEnabled(enabled)
            if reason:
                action.setToolTip(reason)
            elif enabled:
                action.setToolTip(
                    'Insert an existing .kenforma part into this assembly')
        from kenforma.ui.subassembly_emit import (
            insert_assembly_gate, INSERT_TITLE as INSERT_ASM_TITLE,
        )
        asm_enabled, asm_reason = insert_assembly_gate(
            is_assembly=is_assembly,
            file_path=getattr(self, '_file_path', None),
            is_drawing=is_drawing)
        asm_action = getattr(self, '_insert_assembly_action', None)
        if asm_action is not None:
            asm_action.setEnabled(asm_enabled)
            if asm_reason:
                asm_action.setToolTip(asm_reason)
            elif asm_enabled:
                asm_action.setToolTip(
                    'Insert an existing .kenforma assembly into this assembly')
            else:
                asm_action.setToolTip(INSERT_ASM_TITLE)
        try:
            view = self._assembly_view()
        except AttributeError:
            view = None
        setter = getattr(view, 'set_insert_gate', None) if view is not None else None
        if callable(setter):
            setter(enabled, reason)
        new_enabled, new_reason = new_part_gate(
            is_assembly=is_assembly,
            file_path=getattr(self, '_file_path', None),
            is_drawing=is_drawing,
            built=True)
        new_action = getattr(self, '_insert_new_part_action', None)
        if new_action is not None:
            new_action.setEnabled(new_enabled)
            if new_reason:
                new_action.setToolTip(new_reason)
            elif new_enabled:
                new_action.setToolTip(
                    'Create a new .kenforma part in this assembly')
        new_setter = getattr(view, 'set_new_part_gate', None) if view is not None else None
        if callable(new_setter):
            new_setter(new_enabled, new_reason)

    def _import_dxf(
            self, _checked=False, *, sketch_name=None,
            sitting_only=False) -> None:
        """File, feature tree, Sketch on Plane, and sitting-sketch Import DXF…"""
        from PyQt6.QtWidgets import QDialog
        from kenforma.ui.dxf_import_dialog import DxfImportDialog
        from kenforma.ui.dxf_import_source import (
            NEED_A_FACE, NEEDS_SKETCH, NEW_SKETCH_TARGETS, TARGET_NEW_FACE,
            TARGET_NEW_XY, TARGET_NEW_XZ, TARGET_NEW_YZ,
            dxf_import_edits, dxf_import_ready, sketch_func_names,
            sketch_used_by_feature, used_by_feature_sentence,
        )
        from kenforma.ui.picking import Refusal
        from kenforma.ui.sketch_emit import open_sketch
        part = getattr(self, '_last_part', None)
        preset = self._dxf_import_sketch_func(
            sketch_name, sitting_only=sitting_only)
        ready = dxf_import_ready(part, preset)
        if isinstance(ready, Refusal):
            self._statusbar.show_error(str(ready))
            return
        if sitting_only and not preset:
            self._statusbar.show_error(NEEDS_SKETCH)
            return
        current = getattr(self, '_file_path', None)
        names = sketch_func_names(self._editor.text())
        lock = bool(sitting_only and preset)
        dialog = DxfImportDialog(
            self,
            start_dir=str(Path(current).parent) if current else '',
            sketches=(preset,) if lock else names,
            selected=preset,
            used_for=lambda name: (
                used_by_feature_sentence(name)
                if name and name not in NEW_SKETCH_TARGETS
                and sketch_used_by_feature(part, name) else ''),
            length_unit=self._document_length_unit(),
            lock_target=lock,
        )
        applied = []

        def _apply(path, layers, units):
            if not path:
                return False
            target = dialog.chosen_target()
            if target in NEW_SKETCH_TARGETS:
                if target == TARGET_NEW_FACE:
                    identifier = getattr(
                        self, '_selected_face_identifier', '') or ''
                    if not identifier:
                        self._statusbar.show_error(NEED_A_FACE)
                        dialog.set_skip_summary(NEED_A_FACE)
                        return False
                    placed = self._sketch_on_plane.choose_face(
                        identifier, part)
                    if isinstance(placed, Refusal):
                        self._statusbar.show_error(str(placed))
                        dialog.set_skip_summary(str(placed))
                        return False
                else:
                    from kenforma.ui.sketch_on_plane import place_on_standard
                    key = {
                        TARGET_NEW_XY: 'xy',
                        TARGET_NEW_XZ: 'xz',
                        TARGET_NEW_YZ: 'yz',
                    }[target]
                    placed = place_on_standard(key)
                before_names = set(sketch_func_names(self._editor.text()))
                opened = open_sketch(self._editor.text(), placed)
                if isinstance(opened, Refusal):
                    self._statusbar.show_error(str(opened))
                    dialog.set_skip_summary(str(opened))
                    return False
                source = opened.text
                created = [
                    name for name in sketch_func_names(source)
                    if name not in before_names]
                func = created[0] if created else ''
            else:
                source = self._editor.text()
                func = target or preset
            if not func:
                self._statusbar.show_error(NEEDS_SKETCH)
                dialog.set_skip_summary(NEEDS_SKETCH)
                return False
            if (func not in NEW_SKETCH_TARGETS
                    and sketch_used_by_feature(part, func)):
                dialog.set_used_warning(used_by_feature_sentence(func))
            result = dxf_import_edits(
                source, func, path, units=units, layer=layers,
                position=dialog.chosen_position(),
                pick=dialog.chosen_pick())
            if isinstance(result, Refusal):
                self._statusbar.show_error(str(result))
                dialog.set_skip_summary(str(result))
                return False
            from kenforma.ui.hole_emit import replacement_span
            from kenforma.ui.source_undo import apply_replace_spans
            span = replacement_span(self._editor.text(), result.text)
            if span is not None:
                self._fit_after_rebuild = True
                message = apply_replace_spans(
                    self._editor.replace_spans, [span],
                    label=getattr(result, 'label', None) or 'Import DXF',
                    source_undo=self._feature_source_undo())
                if message:
                    self._fit_after_rebuild = False
                    self._statusbar.show_error(str(message))
                    dialog.set_skip_summary(str(message))
                    return False
            dialog.set_skip_summary(result.summary)
            self._statusbar.show_message(result.summary)
            self._dirty = True
            self._update_title()
            if not self._auto_is_on():
                self._run_now_after_edit()
            elif getattr(self, '_run_timer', None) is not None:
                self._run_timer.start(500)
            applied.append(result)
            return True

        binder = getattr(dialog, 'set_importer', None)
        if callable(binder):
            binder(_apply)
        code = dialog.exec()
        if applied:
            return
        if code != QDialog.DialogCode.Accepted:
            return
        path, layers, units = dialog.selection()
        _apply(path, layers, units)

    def _dxf_import_sketch_func(
            self, explicit=None, *, sitting_only=False) -> str:
        from kenforma.ui.dxf_import_source import sole_sketch_func
        from kenforma.ui.sketch_dof import sitting_feature, sitting_sketch
        part = getattr(self, '_last_part', None)
        if part is None:
            return ''
        wanted = explicit if isinstance(explicit, str) and explicit else ''
        placed = getattr(self._viewport, 'sketch_plane', None)
        sitting = getattr(self._viewport, '_sitting_feature', None)
        if sitting_only:
            if placed is None:
                return ''
            feat = sitting_feature(part, placed, feature=sitting)
            if feat is None:
                return ''
            return str(
                (getattr(feat, 'params', None) or {}).get('function')
                or getattr(feat, 'name', '') or '')
        if not wanted:
            live = sitting_sketch(part, placed, feature=sitting)
            wanted = getattr(live, 'name', '') or '' if live is not None else ''
            if not wanted:
                feature = self._selected_feature()
                if (feature is not None
                        and getattr(feature, 'kind', '') == 'sketch'):
                    wanted = feature.params.get('function') or feature.name
            wanted = wanted or sole_sketch_func(self._editor.text())
        for feature in getattr(part, 'features', ()) or ():
            if getattr(feature, 'kind', '') != 'sketch':
                continue
            func = ((getattr(feature, 'params', None) or {}).get('function')
                    or feature.name)
            if feature.name == wanted or func == wanted:
                return func
        return wanted

    def _on_dxf_import_requested(self, name: str) -> None:
        self._selected_feature_name = name or ''
        self._import_dxf(sketch_name=name)

    def _insert_part(self) -> None:
        """File / palette / empty-tree → Insert part…"""
        from kenforma.ui.drawing_context import ui_context
        from kenforma.ui.drawing_buckets import CONTEXT_ASSEMBLY, CONTEXT_DRAWING
        from kenforma.ui.insert_part import (
            insert_gate, is_assembly_source, recent_parts, write_insert,
        )

        self._refresh_insert_actions()
        context = ui_context(self)
        is_drawing = context == CONTEXT_DRAWING
        is_assembly = context == CONTEXT_ASSEMBLY
        if not is_assembly and not is_drawing:
            is_assembly = is_assembly_source(self._editor.text())
        enabled, reason = insert_gate(
            is_assembly=is_assembly,
            file_path=self._file_path,
            is_drawing=is_drawing)
        if not enabled:
            if reason:
                self._statusbar.show_error(reason)
            return
        recent = recent_parts(
            self._recent_files(), assembly_path=str(self._file_path))
        plan = self._ask_insert_part_plan(recent)
        if plan is None:
            return
        assembly = getattr(getattr(self, '_mate_result', None), 'assembly', None)
        taken = [
            getattr(inst, 'name', '')
            for inst in getattr(assembly, 'instances', ()) or ()
        ]
        before = self._editor.text()
        from kenforma.ui.picking import Refusal
        edit = write_insert(
            self._editor, plan,
            assembly_path=str(self._file_path),
            taken=taken,
            replace_spans=lambda edits, label: self._apply_replace_spans(
                edits, label=label,
                source_undo=self._feature_source_undo()))
        if edit is None:
            return
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        if self._editor.text() == before:
            return
        self._dirty = True
        self._update_title()
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._statusbar.show_message(edit.summary)
        # _run_now_after_edit is synchronous: _run sets _mate_result
        # before it returns, so the new instances are findable. If
        # they are not, _continue_insert_chain must not latch mate
        # mode.
        self._run_now_after_edit()
        self._start_insert_chain(
            list(edit.names), mate_after=bool(plan.mate_after))

    def _ask_insert_assembly_path(self):
        """The Insert Assembly… file dialog. Tests replace this seam."""
        from PyQt6.QtWidgets import QFileDialog
        from kenforma.ui.subassembly_emit import INSERT_TITLE
        path, _ = QFileDialog.getOpenFileName(
            self, INSERT_TITLE, self._start_dir(),
            'Assemblies (*.kenforma);;Kenforma Files (*.kenforma);;'
            'All Files (*)')
        return path or None

    def _source_span_writer(self):
        return lambda edits, label: self._apply_replace_spans(
            edits, label=label, source_undo=self._feature_source_undo())

    def _commit_source_edit(self, before, edit) -> bool:
        from kenforma.ui.picking import Refusal
        if isinstance(edit, Refusal):
            self._statusbar.show_error(edit.message)
            return False
        if self._editor.text() == before:
            return False
        self._dirty = True
        self._update_title()
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._statusbar.show_message(edit.summary)
        self._run_now_after_edit()
        return True

    def _insert_assembly(self) -> None:
        """Assembly ▸ Insert Assembly… — one insert_assembly, one undo."""
        from kenforma.ui.drawing_buckets import CONTEXT_ASSEMBLY, CONTEXT_DRAWING
        from kenforma.ui.drawing_context import ui_context
        from kenforma.ui.insert_part import is_assembly_source
        from kenforma.ui.picking import Refusal
        from kenforma.ui.subassembly_emit import (
            insert_assembly_gate, plan_insert_assembly, probe_insert_assembly,
            write_insert_assembly,
        )

        self._refresh_insert_actions()
        context = ui_context(self)
        is_drawing = context == CONTEXT_DRAWING
        is_assembly = context == CONTEXT_ASSEMBLY
        if not is_assembly and not is_drawing:
            is_assembly = is_assembly_source(self._editor.text())
        enabled, reason = insert_assembly_gate(
            is_assembly=is_assembly, file_path=self._file_path,
            is_drawing=is_drawing)
        if not enabled:
            if reason:
                self._statusbar.show_error(reason)
            return
        path = self._ask_insert_assembly_path()
        if not path:
            return
        assembly = getattr(getattr(self, '_mate_result', None), 'assembly', None)
        taken = [getattr(inst, 'name', '')
                 for inst in getattr(assembly, 'instances', ()) or ()]
        taken.extend(getattr(sub, 'name', '')
                     for sub in getattr(assembly, 'subassemblies', ()) or ())
        before = self._editor.text()
        planned = plan_insert_assembly(
            before, path, assembly_path=str(self._file_path), taken=taken)
        if isinstance(planned, Refusal):
            self._statusbar.show_error(planned.message)
            return
        refused = probe_insert_assembly(self._file_path, path, planned.name)
        if isinstance(refused, Refusal):
            self._statusbar.show_error(refused.message)
            return
        self._commit_source_edit(
            before,
            write_insert_assembly(
                self._editor, path, assembly_path=str(self._file_path),
                taken=taken, name=planned.name,
                replace_spans=self._source_span_writer()))

    def _toggle_subassembly_flexible(self, name: str = '') -> None:
        """Add or remove ``flexible=True`` and re-solve as one undo."""
        from kenforma.ui.subassembly_emit import (
            SELECT_SUBASSEMBLY, source_is_flexible, write_set_flexible,
        )

        name = str(name or '')
        if not name:
            self._statusbar.show_error(SELECT_SUBASSEMBLY)
            return
        before = self._editor.text()
        want = not source_is_flexible(before, name)
        self._commit_source_edit(
            before,
            write_set_flexible(
                self._editor, name, want,
                replace_spans=self._source_span_writer()))

    def _ask_insert_part_plan(self, recent):
        """The Insert part… form. Tests replace this seam."""
        from PyQt6.QtWidgets import QDialog

        from kenforma.ui.insert_part_dialog import InsertPartDialog

        dialog = InsertPartDialog(
            self,
            assembly_path=str(self._file_path) if self._file_path else '',
            recent=recent,
            start_dir=self._start_dir(),
        )
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return None
        return dialog.plan()

    def _insert_new_part(self) -> None:
        """File / palette / empty-tree → Insert new part…"""
        from kenforma.ui.drawing_context import ui_context
        from kenforma.ui.drawing_buckets import CONTEXT_ASSEMBLY, CONTEXT_DRAWING
        from kenforma.ui.insert_part import (
            is_assembly_source, new_part_gate,
        )

        self._refresh_insert_actions()
        context = ui_context(self)
        is_drawing = context == CONTEXT_DRAWING
        is_assembly = context == CONTEXT_ASSEMBLY
        if not is_assembly and not is_drawing:
            is_assembly = is_assembly_source(self._editor.text())
        enabled, reason = new_part_gate(
            is_assembly=is_assembly,
            file_path=self._file_path,
            is_drawing=is_drawing,
            built=True)
        if not enabled:
            if reason:
                self._statusbar.show_error(reason)
            return
        plan = self._ask_new_part_plan()
        if plan is None:
            return
        self._commit_new_part(plan)

    def _ask_new_part_plan(self):
        """Show the non-modal panel. Tests replace this seam."""
        from kenforma.ui.insert_part import mint_part_stem
        from kenforma.ui.insert_part_dialog import InsertNewPartPanel

        assembly_path = str(self._file_path) if self._file_path else ''
        assembly_dir = Path(assembly_path).parent if assembly_path else Path()
        name = mint_part_stem(assembly_dir)
        dest = assembly_dir / f'{name}.kenforma'
        instance = self._planned_new_part_instance(name)
        slot = self._preselected_new_part_slot(instance)
        existing = getattr(self, '_new_part_panel', None)
        if existing is not None:
            existing.close()
        start = None if hasattr(slot, 'message') else slot
        panel = InsertNewPartPanel(
            self,
            assembly_path=assembly_path,
            default_name=name,
            default_path=str(dest),
            start_slot=start,
        )
        if hasattr(slot, 'message'):
            self._statusbar.show_error(str(slot))
        panel.pick_requested.connect(self._begin_new_part_pick)
        panel.plan_ready.connect(self._on_new_part_plan)
        panel.rejected.connect(lambda: None)
        self._new_part_panel = panel
        panel.show()
        panel.raise_()
        return None

    def _on_new_part_plan(self, plan) -> None:
        self._new_part_picking = False
        panel = getattr(self, '_new_part_panel', None)
        self._new_part_panel = None
        if panel is not None:
            panel.hide()
        if plan is None:
            return
        self._commit_new_part(self._with_new_part_instance(plan))

    def _planned_new_part_instance(self, stem: str) -> str:
        from kenforma.ui.insert_part import planned_instance_name

        assembly = getattr(getattr(self, '_mate_result', None), 'assembly', None)
        taken = [
            getattr(inst, 'name', '')
            for inst in getattr(assembly, 'instances', ()) or ()
        ]
        return planned_instance_name(stem, self._editor.text(), taken)

    def _with_new_part_instance(self, plan):
        from kenforma.ui.insert_part import NewPartPlan

        if getattr(plan, 'instance', None):
            return plan
        stem = Path(plan.path).stem if getattr(plan, 'path', None) else plan.name
        return NewPartPlan(
            name=plan.name,
            path=plan.path,
            slot=plan.slot,
            instance=self._planned_new_part_instance(stem),
        )

    def _preselected_new_part_slot(self, child_name: str):
        from kenforma.ui.insert_part import bind_host_slot
        from kenforma.ui.picking import Refusal

        assembly = getattr(getattr(self, '_mate_result', None), 'assembly', None)
        dirty = self._assembly_buffer_dirty()
        instance = getattr(self, '_selected_instance_name', '') or ''
        face = getattr(self, '_selected_face_identifier', '') or ''
        datum = getattr(self, '_selected_datum_key', '') or ''
        if not instance:
            return None
        if face:
            bound = bind_host_slot(
                child_name=child_name,
                host_name=instance,
                stable_id=face,
                kind='face',
                assembly=assembly,
                dirty=dirty,
            )
            if isinstance(bound, Refusal):
                return bound
            return bound
        if datum:
            bound = bind_host_slot(
                child_name=child_name,
                host_name=instance,
                stable_id=datum,
                kind='plane',
                assembly=assembly,
                dirty=dirty,
            )
            if isinstance(bound, Refusal):
                return bound
            return bound
        return None

    def _assembly_buffer_dirty(self) -> bool:
        last = getattr(self, '_last_run_source', None)
        if last is None:
            return getattr(self, '_mate_result', None) is None
        return self._editor.text() != last

    def _begin_new_part_pick(self) -> None:
        from kenforma.ui.insert_part import PICK_PROMPT

        panel = getattr(self, '_new_part_panel', None)
        if panel is not None:
            panel.hide()
        self._new_part_picking = True
        self._statusbar.show_message(PICK_PROMPT)

    def _cancel_new_part_pick(self) -> bool:
        if not getattr(self, '_new_part_picking', False):
            return False
        self._new_part_picking = False
        panel = getattr(self, '_new_part_panel', None)
        if panel is not None:
            panel.show()
            panel.raise_()
        return True

    def _on_new_part_host_pick(self, payload) -> bool:
        from kenforma.ui.insert_part import (
            EDGE_REFUSAL, PICK_PROMPT, bind_host_slot, classify_bind_id,
            mint_part_stem, planned_instance_name,
        )
        from kenforma.ui.picking import Refusal, as_face_pick

        if not getattr(self, '_new_part_picking', False):
            return False
        edge = getattr(payload, 'edge', None) or getattr(
            payload, 'edge_identifier', None) or ''
        if edge:
            self._statusbar.show_error(EDGE_REFUSAL)
            return True
        pick = as_face_pick(payload) if payload is not None else None
        if isinstance(pick, Refusal):
            self._statusbar.show_error(str(pick))
            return True
        if pick is None:
            self._statusbar.show_error(PICK_PROMPT)
            return True
        assembly_path = str(self._file_path) if self._file_path else ''
        child = mint_part_stem(
            Path(assembly_path).parent if assembly_path else Path())
        panel = getattr(self, '_new_part_panel', None)
        if panel is not None and panel._name.text().strip():
            child = panel._name.text().strip()
        hinted = getattr(payload, 'kind', None) or getattr(
            pick, 'kind', None) or ''
        classified = classify_bind_id(
            getattr(pick, 'face_identifier', '') or '', hinted)
        if isinstance(classified, Refusal):
            self._statusbar.show_error(str(classified))
            return True
        stable_id, kind = classified
        assembly = getattr(getattr(self, '_mate_result', None), 'assembly', None)
        taken = [
            getattr(inst, 'name', '')
            for inst in getattr(assembly, 'instances', ()) or ()
        ]
        inst_name = planned_instance_name(child, self._editor.text(), taken)
        bound = bind_host_slot(
            child_name=inst_name,
            host_name=getattr(pick, 'instance_name', '') or '',
            stable_id=stable_id,
            kind=kind,
            assembly=assembly,
            dirty=self._assembly_buffer_dirty(),
        )
        if isinstance(bound, Refusal):
            self._statusbar.show_error(str(bound))
            return True
        self._new_part_picking = False
        if panel is not None:
            panel.set_slot(bound)
            panel.show()
            panel.raise_()
        return True

    def _commit_new_part(self, plan) -> None:
        from kenforma.ui.insert_part import (
            new_part_empty_status, write_new_part,
        )
        from kenforma.ui.picking import Refusal

        plan = self._with_new_part_instance(plan)
        assembly = getattr(getattr(self, '_mate_result', None), 'assembly', None)
        taken = [
            getattr(inst, 'name', '')
            for inst in getattr(assembly, 'instances', ()) or ()
        ]
        before = self._editor.text()
        slot_frame = None
        if getattr(plan, 'slot', None) is not None and assembly is not None:
            slot_frame = self._capture_new_part_frame(assembly, plan.slot)
        edit = write_new_part(
            self._editor, plan,
            assembly_path=str(self._file_path),
            assembly=assembly,
            dirty=self._assembly_buffer_dirty(),
            taken=taken,
            replace_spans=lambda edits, label: self._apply_replace_spans(
                edits, label=label,
                source_undo=self._feature_source_undo()))
        if edit is None:
            return
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        if self._editor.text() == before:
            return
        self._dirty = True
        self._update_title()
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._statusbar.show_message(edit.summary)
        self._run_now_after_edit()
        child = Path(plan.path)
        if not child.is_file():
            return
        if self._auto_is_on():
            # The insert is committed here: save, then open the child.
            # ``_load_file`` → ``setText`` wipes the assembly undo stack.
            save_error = self.save_document(modal=False)
            if save_error:
                self._statusbar.show_error(save_error)
                return
        else:
            # Same window: ``_load_file`` replaces the dirty assembly.
            # Never save silently. Cancel keeps the assembly open
            # and dirty with '*'. The child file is already a create.
            if not self._confirm_discard():
                return
        self._new_part_slot_frame = slot_frame
        self._load_file(child)
        self._place_new_part_sketch(edit.names[0] if edit.names else child.stem, plan.slot)

    def _capture_new_part_frame(self, assembly, slot):
        try:
            from kenforma.assembly import pose_frame
            from kenforma.geometry.face_frame import named_face_frame
            from kenforma.geometry.sketch_frame import (
                sketch_frame_from_face, sketch_plane_frame,
            )
            host = next(
                (inst for inst in getattr(assembly, 'instances', ()) or ()
                 if getattr(inst, 'name', None) == slot.instance),
                None,
            )
            part = getattr(host, 'part', None) if host is not None else None
            if slot.kind == 'plane':
                name = slot.stable_id[:-6] if slot.stable_id.endswith('_plane') \
                    else slot.stable_id
                return sketch_plane_frame(name)
            if part is None:
                return None
            face = named_face_frame(part, slot.stable_id)
            posed = pose_frame(part, face)
            return sketch_frame_from_face(posed)
        except (LookupError, TypeError, ValueError, AttributeError):
            return None

    def _place_new_part_sketch(self, inst_name: str, slot) -> None:
        from kenforma.ui.insert_part import new_part_empty_status
        from kenforma.ui.sketch_on_plane import (
            SketchOnPlane, place_on_standard,
        )

        placed = None
        frame = getattr(self, '_new_part_slot_frame', None)
        if slot is not None and slot.kind == 'face' and frame is not None:
            placed = SketchOnPlane(
                identifier=slot.stable_id,
                frame=frame,
                kind='face',
                context_slot='sketch_plane',
            )
        else:
            key = 'xy'
            if slot is not None and slot.kind == 'plane':
                raw = slot.stable_id[:-6] if slot.stable_id.endswith('_plane') \
                    else slot.stable_id
                key = raw.lower()
            placed = place_on_standard(key)
            if hasattr(placed, 'kind'):
                placed = SketchOnPlane(
                    identifier=placed.identifier,
                    frame=placed.frame,
                    kind='plane',
                    context_slot='sketch_plane',
                )
        if placed is None or hasattr(placed, 'message'):
            self._statusbar.show_message(new_part_empty_status(inst_name, slot))
            return
        mode = getattr(self, '_sketch_on_plane', None)
        if mode is not None:
            mode.accept(placed)
        self._apply_sketch_plane(placed)
        self._statusbar.show_message(new_part_empty_status(inst_name, slot))

    def _instance_named(self, name: str):
        """The ``PartInstance`` called ``name`` in the current run, or None."""
        assembly = getattr(getattr(self, '_mate_result', None), 'assembly', None)
        if assembly is None:
            assembly = getattr(self._viewport, '_assembly', None)
        if not name or assembly is None:
            return None
        for inst in getattr(assembly, 'instances', ()) or ():
            if getattr(inst, 'name', None) == name:
                return inst
        for sub in getattr(assembly, 'subassemblies', ()) or ():
            if getattr(sub, 'name', None) == name:
                return sub
        return None

    def _start_insert_chain(self, names, *, mate_after: bool) -> None:
        self._insert_chain = list(names)
        self._insert_chain_total = len(names)
        self._insert_mate_after = bool(mate_after)
        self._continue_insert_chain()

    def _continue_insert_chain(self) -> None:
        if not getattr(self, '_insert_chain', None):
            self._finish_insert_chain()
            return
        name = self._insert_chain[0]
        inst = self._instance_named(name)
        if inst is None:
            self._insert_chain = []
            self._insert_mate_after = False
            self._finish_insert_chain()
            return
        self._begin_triad(inst)

    def _advance_insert_chain(self) -> None:
        if not getattr(self, '_insert_chain', None):
            return
        self._insert_chain = list(self._insert_chain[1:])
        if self._insert_chain:
            self._continue_insert_chain()
        else:
            self._finish_insert_chain()

    def _cancel_insert_chain(self) -> None:
        remaining = list(getattr(self, '_insert_chain', None) or [])
        if not remaining:
            return
        from kenforma.ui.insert_part import placed_status

        total = int(getattr(self, '_insert_chain_total', 0) or len(remaining))
        placed = max(0, total - len(remaining))
        self._insert_chain = []
        self._insert_mate_after = False
        self._statusbar.show_message(
            placed_status(placed, remaining, total=total))

    def _finish_insert_chain(self) -> None:
        mate_after = bool(getattr(self, '_insert_mate_after', False))
        self._insert_chain = []
        self._insert_mate_after = False
        if not mate_after:
            return
        latch = getattr(self, '_toggle_mate_mode', None)
        if callable(latch) and (
                getattr(self, '_mate', None) is None
                or not getattr(self._mate, 'active', False)):
            latch()

    def _apply_instance_action(self, key: str, instance) -> None:
        from kenforma.ui.assembly_actions import (
            ACTION_EXIT_ISOLATE, ACTION_FLEXIBLE, ACTION_HIDE, ACTION_ISOLATE,
            ACTION_OPEN, ACTION_TOGGLE_TRANSPARENCY, instance_source_path,
            toggle_transparency, transparency_message,
        )
        from kenforma.ui.context_menu import KEY_FLEXIBLE

        if key == 'move_triad':
            if instance is not None:
                self._begin_triad(instance)
            return
        if key in (ACTION_HIDE, ACTION_ISOLATE, ACTION_EXIT_ISOLATE):
            view = self._assembly_view()
            if view is not None:
                view.trigger_action(key, instance)
            return
        if instance is None:
            return
        if key == ACTION_TOGGLE_TRANSPARENCY:
            alpha = toggle_transparency(instance)
            self._viewport._on_instance_transparency(instance, alpha)
            self._statusbar.show_message(transparency_message(instance))
        elif key in (ACTION_FLEXIBLE, KEY_FLEXIBLE):
            name = getattr(instance, 'name', '') or ''
            self._toggle_subassembly_flexible(name)
        elif key == ACTION_OPEN:
            path = instance_source_path(instance)
            if path is not None:
                self._open_instance(path)

    # ── U1 item 3, the sketch half ────────────────────────────────────────────

    def _toggle_sketch_dimension_mode(self) -> None:
        on = not getattr(self._viewport, 'sketch_dimension_mode', False)
        self._viewport.set_sketch_dimension_mode(on)
        self._statusbar.show_message(
            'Drag a dimension along itself to change the constant behind '
            'it. Panning is off while this is on.' if on
            else 'Panning again.')

    def _on_sketch_dimension_resized(self, length_mm: float,
                                     new_length_mm: float,
                                     label: str) -> None:
        """A dragged sketch dimension, as a diff in the open file.

        The sheet half of item 3 traces to a part in **another** file and
        stops there, because whether a drag may write a file the author
        is not looking at is Andrew's call. This half has no such
        question: the sketch on screen belongs to the part in the editor,
        so the same :func:`~kenforma.ui.dimension_drag.apply_resize`
        writes into the buffer and the file is re-run.
        """
        from kenforma.ui.dimension_drag import apply_resize
        from kenforma.ui.picking import Refusal

        edit = apply_resize(self._editor.text(), length_mm, new_length_mm,
                            label=label or 'that dimension')
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return

        if not self._write_sketch_source_edit(
                edit, label=getattr(edit, 'summary', '') or 'Resize'):
            return
        self._editor.go_to_line(edit.constant_line)
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(
            f'{edit.summary} — the value moved out of the call into a '
            f'constant, so the next drag is one number.'
            if edit.promoted else edit.summary)
        self._run_now_after_sketch_edit()

    def _on_sketch_dimension_label_moved(self, box, drop_x_mm: float,
                                         drop_y_mm: float) -> None:
        """Dragging the caption writes K5 ``at=``, not the value."""
        from kenforma.ui.sketch_dimension_resolve import (
            call_line_for_box, label_offset_from_midpoint,
        )
        from kenforma.ui.sketch_smart_dimension import _file_units

        drop_uv = (float(drop_x_mm) / 1000.0, float(drop_y_mm) / 1000.0)
        length_unit, _angle = _file_units(self._editor.text())
        offset = label_offset_from_midpoint(drop_uv, box, length_unit)
        placed = getattr(getattr(self, '_viewport', None), 'sketch_plane', None)
        call_line = call_line_for_box(
            self._editor.text(), placed, self._sitting_live_sketch(), box)
        self._persist_dimension_label(offset, call_line=call_line)

    # ── U1 item 5: a feature gizmo ────────────────────────────────────────────

    @property
    def _drawing_hit(self):
        """The hit a caller stored, ahead of the sheet click and the selection."""
        return self.__dict__.get('_drawing_hit_value', None)

    @_drawing_hit.setter
    def _drawing_hit(self, value):
        self._drawing_hit_value = value
        self._note_drawing_hit_changed()

    def _note_drawing_hit_changed(self) -> None:
        """Recompute verb greying from the current hit. Does not run the file."""
        if not getattr(self, '_drawing_context_on', False):
            return
        import logging
        from kenforma.ui.drawing_context import refresh_verb_availability
        try:
            refresh_verb_availability(self)
        except Exception:
            logging.getLogger('kenforma.mainwindow').exception(
                'drawing verb availability refresh failed')

    def _on_feature_selected(self, name: str) -> None:
        """A feature row was clicked. It is what the gizmo would drag."""
        from kenforma.ui.feature_drag import draggable_parameter

        self._selected_feature_name = name or ''
        from kenforma.ui.tree_pick_selection import share_tree_pick
        share_tree_pick(self, name, feature=True)
        sitting = getattr(self._viewport, 'sketch_plane', None)
        if sitting is not None and name and name != self._sitting_sketch_name():
            self._exit_sketch()
        self._note_viewport_omit(name)
        self._selected_datum_key = ''
        feature = self._selected_feature()
        parameter = draggable_parameter(feature) if feature is not None \
            else None
        if parameter is None and getattr(self._viewport, 'gizmo_mode', False):
            # The mode stays on — the user turned it on — but it now has
            # nothing to act on, and a silent no-op on the next drag is
            # worse than a line saying why.
            self._statusbar.show_message(
                f'{name} has no length to drag; select an extrude, a cut, '
                f'a fillet, a chamfer or a linear pattern.')
        self._note_drawing_hit_changed()

    def _selected_feature(self):
        """The FeatureNode the tree last reported, or None."""
        name = getattr(self, '_selected_feature_name', '')
        part = getattr(self, '_last_part', None)
        if not name or part is None:
            return None
        # An empty active list is a real answer (everything suppressed
        # or past the bar), not a missing attribute. ``or`` would
        # fall through to the whole tree and drag a feature the
        # rebuild does not contain.
        features = getattr(part, 'active_features', None)
        if features is None:
            features = getattr(part, 'features', ()) or ()
        for f in features:
            if getattr(f, 'name', None) == name:
                return f
        return None

    def _toggle_feature_gizmo(self) -> None:
        """Turn the drag-a-feature gesture on or off, and say so."""
        from kenforma.ui.feature_drag import draggable_parameter

        on = not getattr(self._viewport, 'gizmo_mode', False)
        self._viewport.set_gizmo_mode(on)
        if not on:
            self._statusbar.show_message('Orbiting again.')
            return
        feature = self._selected_feature()
        parameter = draggable_parameter(feature) if feature is not None \
            else None
        self._statusbar.show_message(
            f'Drag up and down to change '
            f'{self._selected_feature_name}\'s {parameter}. '
            f'Orbiting is off while this is on.'
            if parameter else
            'Select a feature with a length first — an extrude, a cut, a '
            'fillet, a chamfer or a linear pattern.')

    def _restore_mate_selection(self) -> None:
        """Keep the clicked mate marked after a re-run rebuilds the list.

        ``load_assembly`` builds a new AssemblyView. The name lives on
        the window — the list is chrome — so the highlight comes back
        without the user clicking again.
        """
        view = self._assembly_view()
        name = self._selected_mate_name
        if view is not None and name and hasattr(view, 'select_mate'):
            view.select_mate(name)

    def _restore_instance_selection(self) -> None:
        """Keep the clicked instance marked after a re-run rebuilds the tree.

        ``load_assembly`` builds a new AssemblyView. The name lives on
        the window — the tree is chrome — so the highlight comes back
        without the user clicking again. Quiet: the run's solve line
        stays on the status bar.
        """
        view = self._assembly_view()
        name = self._selected_instance_name
        if view is not None and name and hasattr(view, 'select_instance'):
            view.select_instance(name)

    def _on_mate_selected(self, name: str) -> None:
        """A mate row was clicked. It is what the triad would drag."""
        self._selected_mate_name = name or ''
        from kenforma.ui.mate_drag import draggable_parameter

        mate = self._selected_mate()
        self._refresh_mate_distance_overlay()
        parameter = draggable_parameter(mate) if mate is not None else None
        if parameter is None and getattr(self._viewport, 'gizmo_mode', False):
            self._statusbar.show_message(
                f'{name} has no distance to drag; select a distance mate.')
        elif parameter and getattr(self._viewport, 'gizmo_mode', False):
            self._statusbar.show_message(
                f'Drag up and down to change {name}\'s {parameter}.')
        elif parameter:
            self._statusbar.show_message(
                f'{name}: {self._mate_distance_status(mate)}')

    def _selected_mate(self):
        """The built mate the list has selected, or None."""
        assembly = getattr(self._mate_result, 'assembly', None)
        name = self._selected_mate_name
        if assembly is None or not name:
            return None
        for mate in getattr(assembly, 'mates', ()) or ():
            if getattr(mate, 'name', None) == name:
                return mate
        return None

    def _draggable_mate_name(self) -> str:
        """The mate a drag would rewrite, or ''."""
        from kenforma.ui.mate_drag import default_draggable_mate

        assembly = getattr(self._mate_result, 'assembly', None)
        return default_draggable_mate(assembly, self._selected_mate_name)

    def _toggle_mate_gizmo(self) -> None:
        """Turn the drag-a-distance-mate gesture on or off, and say so.

        Same physical mode as the feature gizmo — orbit off, up is
        more — on an assembly run. One scoped handle, not a 3-axis
        triad.
        """
        on = not getattr(self._viewport, 'gizmo_mode', False)
        self._viewport.set_gizmo_mode(on)
        if not on:
            self._statusbar.show_message('Orbiting again.')
            return
        name = self._draggable_mate_name()
        if name and not self._selected_mate_name:
            self._selected_mate_name = name
        self._statusbar.show_message(
            f'Drag up and down to change {name}\'s distance. '
            f'Orbiting is off while this is on.'
            if name else
            'Select a distance mate in the assembly list first.')

    def _on_feature_dragged(self, delta_mm: float) -> None:
        """A gizmo drag, as a diff in the file the editor holds.

        An assembly run rewrites a mate; a part run rewrites a feature.
        Both land in the current buffer — never an inserted part file.
        """
        if getattr(self._mate_result, 'assembly', None) is not None:
            self._on_mate_dragged(delta_mm)
            return
        self._apply_feature_drag(delta_mm)

    def _on_mate_dragged(self, delta_mm: float) -> None:
        """A distance-mate drag, as a diff in the assembly the editor holds.

        Editor undo, via ``setText`` — the same path pick-to-mate and
        the feature gizmo already use. Not ``Part.undo``, not chrome.
        Current document only: the mate lives in this file.
        """
        from kenforma.ui.mate_drag import (
            apply_drag, default_draggable_mate, mate_distance_mm,
        )
        from kenforma.ui.picking import Refusal

        assembly = getattr(self._mate_result, 'assembly', None)
        name = default_draggable_mate(assembly, self._selected_mate_name)
        if not name:
            self._statusbar.show_error(
                'Select a distance mate in the assembly list first.')
            return
        mate = None
        for candidate in getattr(assembly, 'mates', ()) or ():
            if getattr(candidate, 'name', None) == name:
                mate = candidate
                break
        current = mate_distance_mm(mate) if mate is not None else None
        if current is None:
            self._statusbar.show_error(
                f"{name}'s distance is not a length the run can measure, "
                f'so a drag has nothing to add to. Give it a quantity — '
                f'0.25 * inch — and run again (F5).')
            return

        edit = apply_drag(self._editor.text(), name,
                          current + float(delta_mm), label=name)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return

        self._editor.setText(edit.text)
        self._editor.go_to_line(edit.constant_line)
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(
            f'{edit.summary} — the value moved out of the call into a '
            f'constant, so the next drag is one number.'
            if edit.promoted else edit.summary)
        self._run_now_after_edit()

    def _apply_feature_drag(self, delta_mm: float) -> None:
        """A gizmo drag, as a diff in the part the editor holds.

        Item 3's rule, reached by name rather than by value: the feature
        names its own parameter, so there is nothing to search the file
        for and nothing to disambiguate. And unlike item 3, the file is
        **the one in the editor** — a part run is what puts a feature
        tree on screen — so the edit lands where a dragged view's does.
        """
        from kenforma.ui.feature_drag import (
            apply_drag, draggable_parameter, feature_length_mm,
        )
        from kenforma.ui.picking import Refusal

        feature = self._selected_feature()
        if feature is None or draggable_parameter(feature) is None:
            self._statusbar.show_error(
                'Select a feature with a length first — an extrude, a cut, '
                'a fillet, a chamfer or a linear pattern.')
            return
        current = feature_length_mm(feature)
        if current is None:
            self._statusbar.show_error(
                f"{self._selected_feature_name}'s "
                f'{draggable_parameter(feature)} is not a length with a '
                f'unit on it, so a drag has nothing to add to. Give it a '
                f'quantity — 0.25 * inch — and run again (F5).')
            return

        edit = apply_drag(self._editor.text(), self._selected_feature_name,
                          current + float(delta_mm),
                          kind=str(getattr(feature, 'kind', '')),
                          label=self._selected_feature_name)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return

        self._editor.setText(edit.text)
        self._editor.go_to_line(edit.constant_line)
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(
            f'{edit.summary} — the value moved out of the call into a '
            f'constant, so the next drag is one number.'
            if edit.promoted else edit.summary)
        self._run_now_after_edit()

    def _setup_statusbar(self):
        from kenforma.ui.statusbar import KenformaStatusBar
        self._statusbar = KenformaStatusBar(self)
        self.setStatusBar(self._statusbar)
        # Viewport-side status text (assembly right-click actions). Wired
        # here rather than in _setup_central_widget because that runs
        # first, before this attribute exists.
        self._viewport.status_message.connect(self._statusbar.show_message)
        self._statusbar.message_clicked.connect(self._jump_to_edit_debug_feature)
        from kenforma.ui._async_load_worker import attach_async_load_progress
        self._async_load_progress = attach_async_load_progress(self._statusbar)
        self._async_load_worker = None

    def run_file_async(self, path, *, prewarm_occ: bool = False) -> int:
        """Run ``path`` on a background QThread with status-bar progress updates."""
        from kenforma.ui._async_load_worker import BackgroundLoadWorker
        worker = self.__dict__.get('_async_load_worker')
        if worker is None:
            worker = BackgroundLoadWorker(self)
            worker.progress.connect(self._on_async_load_progress)
            worker.finished.connect(self._on_async_load_finished)
            worker.failed.connect(self._on_async_load_failed)
            self._async_load_worker = worker
        prog = self.__dict__.get('_async_load_progress')
        if prog is not None:
            prog.set_stage(f'Loading {Path(path).name}\u2026')
        return worker.start(path, prewarm_occ=prewarm_occ)

    def open_file_async(self, path, *, prewarm_occ: bool = False) -> int:
        """Open ``path`` and evaluate it off the GUI thread."""
        self._current_file = Path(path)
        return self.run_file_async(path, prewarm_occ=prewarm_occ)

    def _on_async_load_progress(self, stage: str) -> None:
        prog = self.__dict__.get('_async_load_progress')
        if prog is not None:
            prog.set_stage(stage)

    def _on_async_load_finished(self, _gen: int, result) -> None:
        prog = self.__dict__.get('_async_load_progress')
        if prog is not None:
            prog.clear()
        if getattr(self, '_closing', False) or result is None or not getattr(result, 'success', False):
            return
        vp = self.__dict__.get('_viewport')
        if vp is not None:
            if getattr(result, 'assembly', None) is not None:
                vp.load_assembly(result.assembly)
            elif getattr(result, 'part', None) is not None:
                vp.load_part(result.part)

    def _on_async_load_failed(self, _gen: int, message: str) -> None:
        prog = self.__dict__.get('_async_load_progress')
        if prog is not None:
            prog.clear()
        sb = self.__dict__.get('_statusbar')
        if sb is not None and hasattr(sb, 'show_message'):
            sb.show_message(f'Async load failed: {message}')

    # ── Section view ──────────────────────────────────────────────────────────
    #
    # Set a cutting plane and see the part with the material on one side
    # of it gone. The renderer's half is the GPU seat's (#332,
    # set_clip_plane); the plane maths is kenforma/ui/section_plane.py;
    # the viewport holds the plane and the drag. What is left here is
    # the menu, the one lookup a section through a named face needs, and
    # the status line.
    #
    # **Nothing below writes to the file.** Andrew's decision of
    # 2026-09-09: a section is a way of looking at a part rather than a
    # fact about it, so it emits nothing into the .kenforma — the same
    # argument that keeps the camera out of it.

    def _setup_section_actions(self) -> None:
        """The section entries, built once and hung in the View menu.

        Built here rather than in ``_setup_menu`` for the reason the
        mate action is: this owns their state, and the menu only adds
        them. The three orthogonal planes come from
        :data:`~kenforma.ui.section_plane.ORTHOGONAL_PLANES` so the menu
        cannot list a plane the module does not know how to build — a
        lambda per entry would be a fourth place to spell the key.
        """
        from kenforma.ui.section_plane import ORTHOGONAL_PLANES

        self._section_plane_actions = []
        for standard in ORTHOGONAL_PLANES:
            action = QAction(standard.label, self)
            action.setToolTip(
                'Cut through the middle of the part, along this plane')
            action.triggered.connect(
                lambda _checked=False, key=standard.key:
                self._section_by_key(key))
            self._section_plane_actions.append(action)

        self._section_face_action = QAction('Through Selected &Face', self)
        self._section_face_action.setToolTip(
            'Cut along the face selected in the Named faces panel')
        self._section_face_action.triggered.connect(self._section_by_face)

        self._section_drag_action = QAction('&Drag the Cut', self)
        self._section_drag_action.setCheckable(True)
        self._section_drag_action.setToolTip(
            'Drag up and down in the 3D view to move the cut along its '
            'normal. Orbiting is off while this is on.')
        self._section_drag_action.triggered.connect(self._toggle_section_drag)

        self._section_flip_action = QAction('F&lip the Cut', self)
        self._section_flip_action.setToolTip(
            'Keep the other half. The cut surface does not move.')
        self._section_flip_action.triggered.connect(self._flip_section)

        self._section_clear_action = QAction('&Clear the Cut', self)
        self._section_clear_action.triggered.connect(self._clear_section)

    def _section_menu(self, parent):
        """Build the View ▸ Section submenu and keep it in step.

        ``aboutToShow`` refreshes the entries that depend on state — the
        drag tick, and whether there is a cut or a selected face to act
        on — because a menu is the one place a stale checkmark is read
        as the truth.
        """
        from kenforma.ui.qt_alive import add_owned_menu

        menu = add_owned_menu(parent, '&Section', self)
        for action in self._section_plane_actions:
            menu.addAction(action)
        menu.addAction(self._section_face_action)
        menu.addSeparator()
        menu.addAction(self._section_drag_action)
        menu.addAction(self._section_flip_action)
        menu.addAction(self._section_clear_action)
        menu.aboutToShow.connect(self._refresh_section_actions)
        self._refresh_section_actions()
        return menu

    # ── U1 item 4: sketch on a picked plane ───────────────────────────────────

    def _setup_sketch_on_plane(self) -> None:
        """The sketch-on-plane mode and the View submenu that starts it.

        Built here rather than in ``_setup_menu`` for the reason the
        mate action is: this owns the state, and the menu only adds it.
        """
        from kenforma.ui.sketch_on_plane import (
            STANDARD_PLANES, SketchOnPlaneMode,
        )

        self._sketch_on_plane = SketchOnPlaneMode()

        self._sketch_on_plane_action = QAction('&Pick a Face', self)
        self._sketch_on_plane_action.setCheckable(True)
        self._sketch_on_plane_action.setToolTip(
            'Click a planar face; the sketch overlay sits on that frame')
        self._sketch_on_plane_action.triggered.connect(
            self._toggle_sketch_on_plane)

        self._sketch_plane_actions = []
        for standard in STANDARD_PLANES:
            action = QAction(standard.label, self)
            action.setToolTip(
                'Sit the sketch overlay on this reference plane')
            action.triggered.connect(
                lambda _checked=False, key=standard.key:
                self._sketch_on_standard(key))
            self._sketch_plane_actions.append(action)

        self._sketch_face_action = QAction('On Selected &Face', self)
        self._sketch_face_action.setToolTip(
            'Sit the sketch overlay on the face selected in the Named '
            'faces panel')
        self._sketch_face_action.triggered.connect(self._sketch_on_face)

        self._sketch_clear_action = QAction('&Exit Sketch', self)
        self._sketch_clear_action.triggered.connect(self._clear_sketch_on_plane)

        from kenforma.ui.primary_icons import icon_for
        from kenforma.ui.sketch_flyouts import TIP_INFINITE_LINE
        from kenforma.ui.sketch_dynamic_mirror import ACTION_TEXT, TOOL_TIP

        self._sketch_tool_actions = []
        for key, label, tip in (
            ('auto', 'Draw Line / &Circle',
             'Drag a line, or click then click again for a circle radius'),
            ('line', '&Line',
             'Line: click-click or drag a line'),
            ('point', 'Point',
             'Point: place a sketch point'),
            ('centerline', 'Centerline',
             'Centerline: draw a construction line (features ignore it)'),
            ('arc', 'Draw &Arc',
             'Click-drag from the centre to the start, then click the end'),
            ('rectangle', 'Draw &Rectangle',
             'Click-drag a corner to the opposite corner'),
            ('center_rectangle', 'Draw Center Rec&tangle',
             'Click the centre, then a corner'),
            ('polygon', 'Draw &Polygon',
             'Click vertices, then click the first again to close (3 or more sides)'),
            ('regular_polygon', 'Draw Regular Pol&ygon',
             'Click the centre, then a vertex (inscribed) or a side '
             '(circumscribed). Type 3–32 for sides; Tab toggles the circle'),
            ('slot', 'Draw &Slot',
             'Click-drag the two centres, then click the half-width'),
            ('center_slot', 'Draw Centre-point Slo&t',
             'Click the slot centre, then one end, then the half-width'),
            ('spline', 'Draw &Spline',
             'Click interpolation points; click the last again to finish, or the first to close'),
            ('ellipse', 'Draw &Ellipse',
             'Click-drag from the centre to the major-axis end, then click the half-width'),
            ('convert_entities', 'Convert &Entities',
             'Project selected model edges or a face outer loop into the sketch'),
            ('infinite_line', 'Infinite Line',
             TIP_INFINITE_LINE),
            ('close_to_model', 'Close Sketch to Model',
             'Close an open sketch using selected model edges'),
            ('dynamic_mirror', ACTION_TEXT, TOOL_TIP),
        ):
            action = QAction(label, self)
            action.setCheckable(True)
            action.setToolTip(tip)
            glyph = {
                'auto': 'sketch_line',
                'line': 'sketch_line',
                'point': 'sketch_point',
                'centerline': 'sketch_centerline',
                'arc': 'sketch_arc',
                'rectangle': 'sketch_rectangle',
                'center_rectangle': 'sketch_center_rectangle',
                'polygon': 'sketch_polygon',
                'regular_polygon': 'sketch_regular_polygon',
                'slot': 'sketch_slot',
                'center_slot': 'sketch_center_slot',
                'spline': 'sketch_spline',
                'ellipse': 'sketch_ellipse',
                'convert_entities': 'sketch_convert',
                'infinite_line': 'sketch_centerline',
                'close_to_model': 'sketch_convert',
                'dynamic_mirror': 'sketch_dynamic_mirror',
            }[key]
            action.setIcon(icon_for(glyph))
            action.triggered.connect(
                lambda _checked=False, tool=key: self._set_sketch_tool(tool))
            self._sketch_tool_actions.append((key, action))
        by_tool = dict(self._sketch_tool_actions)
        self._sketch_point_action = by_tool.get('point')
        self._sketch_centerline_action = by_tool.get('centerline')
        self._sketch_dynamic_mirror_action = by_tool.get('dynamic_mirror')
        from kenforma.ui.sketch_flyouts import build_sketch_toolbar
        build_sketch_toolbar(self)
        self._ensure_relations_on_sketch_toolbar()

        from kenforma.ui.sketch_snap import SKETCH_SNAP_SETTING

        snap_on = _bool_setting(
            self._settings().value(SKETCH_SNAP_SETTING, True), True)
        self._sketch_snap_action = QAction('&Snap (S)', self)
        self._sketch_snap_action.setCheckable(True)
        self._sketch_snap_action.setChecked(bool(snap_on))
        self._sketch_snap_action.setToolTip(
            'Snap to endpoints, points, centres, the origin, midpoints '
            'and horizontal/vertical (S). '
            'Ctrl-click skips the snap for one click.')
        self._sketch_snap_action.setIcon(icon_for('sketch_snap'))
        self._sketch_snap_action.toggled.connect(self._toggle_sketch_snap)
        setter = getattr(self._viewport, 'set_sketch_snap', None)
        if callable(setter):
            setter(bool(snap_on))
        from kenforma.ui.sketch_typed_dimension import (
            CREATE_DIMENSION_LABEL, CREATE_DIMENSION_TIP,
        )

        self._create_dimension = False
        self._typed_length_pending = None
        self._create_dimension_action = QAction(CREATE_DIMENSION_LABEL, self)
        self._create_dimension_action.setCheckable(True)
        self._create_dimension_action.setChecked(False)
        self._create_dimension_action.setToolTip(CREATE_DIMENSION_TIP)
        self._create_dimension_action.toggled.connect(
            self._toggle_create_dimension)
        from PyQt6.QtWidgets import QToolButton

        self._sketch_snap_button = QToolButton(self)
        self._sketch_snap_button.setObjectName('sketchSnapButton')
        self._sketch_snap_button.setDefaultAction(self._sketch_snap_action)
        self._sketch_snap_button.setAutoRaise(True)
        self._sketch_snap_button.setToolButtonStyle(
            Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self._sketch_snap_button.hide()
        status = getattr(self, '_statusbar', None)
        if status is not None:
            status.addPermanentWidget(self._sketch_snap_button)

        from kenforma.ui.sketch_constraint import CONSTRAINT_KINDS

        self._sketch_constraint_actions = []
        for key, label, tip in (
            ('horizontal', '&Horizontal',
             'Mark the selected overlay line horizontal'),
            ('vertical', '&Vertical',
             'Mark the selected overlay line vertical'),
            ('equal', '&Equal',
             'Mark two selected overlay lines equal-length'),
            ('parallel', 'P&arallel',
             'Mark two selected overlay lines parallel'),
            ('perpendicular', 'Perpendicula&r',
             'Mark two selected overlay lines perpendicular'),
            ('midpoint', '&Midpoint',
             'Mark a point as the midpoint of a line'),
            ('coincident', 'Co&incident',
             'Mark two selected overlay points coincident'),
            ('concentric', 'Con&centric',
             'Mark two selected overlay circles concentric'),
            ('tangent', '&Tangent',
             'Mark a selected overlay line tangent to a circle or arc'),
            ('symmetric', '&Symmetric',
             'Mark two points symmetric about a line'),
            ('distance', '&Distance',
             'Lock the distance between two overlay points'),
        ):
            if key not in CONSTRAINT_KINDS:
                continue
            action = QAction(label, self)
            action.setCheckable(True)
            action.setToolTip(tip)
            action.triggered.connect(
                lambda _checked=False, kind=key:
                self._set_sketch_constraint_kind(kind))
            self._sketch_constraint_actions.append((key, action))

        from kenforma.ui.sketch_trim import TRIM_EXTEND_KINDS

        self._sketch_trim_actions = []
        for key, label, tip in (
            ('trim', '&Trim Line (T)',
             'Trim (T): click or drag across a span to remove it, '
             'back to the nearest crossing'),
            ('extend', 'E&xtend Line (E)',
             'Extend (E): click a line or arc near the end that should '
             'grow to the nearest other line or arc'),
            ('split', '&Split Line',
             'Click between two crossings on a sketch line to break '
             'it into two lines that share the meeting point'),
        ):
            if key not in TRIM_EXTEND_KINDS:
                continue
            action = QAction(label, self)
            action.setCheckable(True)
            action.setToolTip(tip)
            if key == 'trim':
                action.setIcon(icon_for('sketch_trim'))
            action.triggered.connect(
                lambda _checked=False, kind=key:
                self._set_sketch_trim_kind(kind))
            self._sketch_trim_actions.append((key, action))

        self._sketch_dimension_action = QAction('&Dimension (D)', self)
        self._sketch_dimension_action.setCheckable(True)
        self._sketch_dimension_action.setIcon(icon_for('sketch_dimension'))
        self._sketch_dimension_action.setToolTip('Dimension (D)')
        self._sketch_dimension_action.triggered.connect(
            lambda _checked=False: self._start_smart_dimension())

        self._sketch_construction_action = QAction('&Construction', self)
        self._sketch_construction_action.setCheckable(True)
        self._sketch_construction_action.setIcon(icon_for('sketch_construction'))
        self._sketch_construction_action.setToolTip(
            'Toggle the selected entities between normal and '
            'construction geometry')
        self._sketch_construction_action.triggered.connect(
            lambda _checked=False: self._toggle_sketch_construction())

        from kenforma.ui.context_menu import (
            TIP_SKETCH_MIRROR, TIP_SKETCH_OFFSET,
        )
        from kenforma.ui.sketch_mirror import ACTION_TEXT as MIRROR_TEXT
        from kenforma.ui.sketch_offset import ACTION_TEXT

        self._sketch_mirror_action = QAction(MIRROR_TEXT, self)
        self._sketch_mirror_action.setIcon(icon_for('sketch_mirror'))
        self._sketch_mirror_action.setToolTip(TIP_SKETCH_MIRROR)
        self._sketch_mirror_action.triggered.connect(
            lambda _checked=False: self._start_sketch_mirror())

        self._sketch_offset_action = QAction(ACTION_TEXT, self)
        self._sketch_offset_action.setIcon(icon_for('sketch_offset'))
        self._sketch_offset_action.setToolTip(TIP_SKETCH_OFFSET)
        self._sketch_offset_action.triggered.connect(
            lambda _checked=False: self._start_sketch_offset())

    def _sketch_on_plane_menu(self, parent):
        """Build the View ▸ Sketch on Plane submenu."""
        from kenforma.ui.qt_alive import add_owned_menu

        menu = add_owned_menu(parent, 'Sketch on &Plane', self)
        menu.addAction(self._sketch_on_plane_action)
        menu.addSeparator()
        for action in self._sketch_plane_actions:
            menu.addAction(action)
        menu.addAction(self._sketch_face_action)
        menu.addSeparator()
        for _key, action in self._sketch_tool_actions:
            menu.addAction(action)
        menu.addAction(self._sketch_dimension_action)
        menu.addAction(self._sketch_construction_action)
        menu.addAction(self._sketch_mirror_action)
        menu.addAction(self._sketch_offset_action)
        menu.addAction(self._sketch_snap_action)
        menu.addAction(self._create_dimension_action)
        menu.addAction(self._import_dxf_sketch_action)
        menu.addSeparator()
        for _key, action in getattr(self, '_sketch_constraint_actions', ()):
            menu.addAction(action)
        menu.addSeparator()
        for _key, action in getattr(self, '_sketch_trim_actions', ()):
            menu.addAction(action)
        menu.addSeparator()
        relations = getattr(self, '_display_delete_relations_action', None)
        if relations is not None:
            menu.addAction(relations)
        add_auto = getattr(self, '_add_relations_automatically_action', None)
        if add_auto is not None:
            menu.addAction(add_auto)
        repair = getattr(self, '_repair_sketch_action', None)
        if repair is not None:
            menu.addAction(repair)
        menu.addAction(self._sketch_clear_action)
        menu.aboutToShow.connect(self._refresh_sketch_on_plane_actions)
        self._refresh_sketch_on_plane_actions()
        return menu

    def _refresh_sketch_on_plane_actions(self) -> None:
        if getattr(self, '_sketch_clear_action', None) is None:
            return
        has_part = getattr(self, '_last_part', None) is not None
        assembly = getattr(self._mate_result, 'assembly', None)
        part_run = has_part and assembly is None
        sitting = getattr(self._viewport, 'sketch_plane', None) is not None
        self._sketch_on_plane_action.setChecked(
            bool(self._sketch_on_plane.active))
        self._sketch_on_plane_action.setEnabled(part_run)
        for action in self._sketch_plane_actions:
            action.setEnabled(part_run)
        self._sketch_face_action.setEnabled(
            part_run and bool(getattr(self, '_selected_face_identifier', '')))
        self._sketch_clear_action.setEnabled(
            sitting or bool(self._sketch_on_plane.active))
        normal_to = getattr(self, '_normal_to_action', None)
        if normal_to is not None:
            normal_to.setEnabled(sitting)
        current = getattr(self._viewport, 'sketch_tool', 'auto')
        constraining = getattr(self._viewport, 'constraint_kind', None)
        cornering = getattr(self._viewport, 'corner_kind', None)
        trimming = getattr(self._viewport, 'trim_kind', None)
        dimensioning = bool(getattr(self._viewport, 'smart_dimension', False))
        for key, action in getattr(self, '_sketch_tool_actions', ()):
            needs_sit = key in (
                'point', 'centerline', 'line', 'convert_entities',
                'infinite_line', 'close_to_model',
                'dynamic_mirror')
            action.setEnabled(part_run and (sitting if needs_sit else True))
            mirror_on = False
            if key == 'dynamic_mirror':
                session = getattr(self._viewport, '_dynamic_mirror', None)
                mirror_on = bool(getattr(session, 'armed', False))
            action.setChecked(
                (key == current or mirror_on) and not constraining
                and not trimming and not dimensioning and not cornering)
        for key, action in getattr(self, '_sketch_constraint_actions', ()):
            action.setEnabled(part_run and sitting)
            action.setChecked(key == constraining)
        for key, action in getattr(self, '_sketch_trim_actions', ()):
            action.setEnabled(part_run and sitting)
            action.setChecked(key == trimming)
        dimension_action = getattr(self, '_sketch_dimension_action', None)
        if dimension_action is not None:
            dimension_action.setEnabled(part_run and sitting)
            dimension_action.setChecked(dimensioning)
        construction_action = getattr(self, '_sketch_construction_action', None)
        if construction_action is not None:
            from kenforma.ui.sketch_entity_feedback import construction_checked

            construction_action.setEnabled(part_run and sitting)
            selected = getattr(
                self._viewport, 'selected_overlay_lines', ()) or ()
            live = getattr(self._viewport, 'overlay_entities', ()) or ()
            linenos = {
                int(getattr(item, 'lineno', 0) or 0)
                for item in selected
                if int(getattr(item, 'lineno', 0) or 0)
            }
            matched = tuple(
                item for item in live
                if int(getattr(item, 'lineno', 0) or 0) in linenos
            ) if linenos else ()
            construction_action.blockSignals(True)
            construction_action.setChecked(
                bool(getattr(getattr(self._viewport, '_draw_session', None),
                             'construction', False))
                or construction_checked(matched or selected))
            construction_action.blockSignals(False)
            self._ensure_construction_on_sketch_toolbar()
            self._ensure_relations_on_sketch_toolbar()
        mirror_action = getattr(self, '_sketch_mirror_action', None)
        if mirror_action is not None:
            from kenforma.ui.context_menu import (
                TIP_SKETCH_MIRROR, TIP_SKETCH_MIRROR_EMPTY,
            )
            from kenforma.ui.sketch_click import mirror_ready

            selected = self._sketch_delete_targets() if sitting else ()
            can_mirror = bool(
                part_run and sitting and mirror_ready(selected, None))
            mirror_action.setEnabled(can_mirror)
            mirror_action.setToolTip(
                TIP_SKETCH_MIRROR if can_mirror else TIP_SKETCH_MIRROR_EMPTY)
        offset_action = getattr(self, '_sketch_offset_action', None)
        if offset_action is not None:
            from kenforma.ui.context_menu import (
                TIP_SKETCH_OFFSET, TIP_SKETCH_OFFSET_EMPTY,
            )
            from kenforma.ui.sketch_offset import offset_targets

            targets = offset_targets(
                self._sketch_delete_targets() if sitting else ())
            can_offset = bool(part_run and sitting and targets)
            offset_action.setEnabled(can_offset)
            offset_action.setToolTip(
                TIP_SKETCH_OFFSET if can_offset else TIP_SKETCH_OFFSET_EMPTY)
        relations_action = getattr(
            self, '_display_delete_relations_action', None)
        if relations_action is not None:
            relations_action.setEnabled(part_run and sitting)
        add_auto = getattr(self, '_add_relations_automatically_action', None)
        if add_auto is not None:
            add_auto.setEnabled(part_run and sitting)
        repair = getattr(self, '_repair_sketch_action', None)
        if repair is not None:
            repair.setEnabled(part_run and sitting)
        if not sitting:
            self._close_relations_panel()
        else:
            self._refresh_relations_panel(keep_scope=True)
        snap_action = getattr(self, '_sketch_snap_action', None)
        if snap_action is not None:
            snap_action.setEnabled(part_run and sitting)
            snap_on = bool(getattr(self._viewport, 'sketch_snap', True))
            snap_action.blockSignals(True)
            snap_action.setChecked(snap_on)
            snap_action.blockSignals(False)
        create_dim = getattr(self, '_create_dimension_action', None)
        if create_dim is not None:
            from kenforma.ui.sketch_draw import TYPED_LENGTH_TOOLS

            tool = getattr(self._viewport, 'sketch_tool', '')
            create_dim.setEnabled(
                part_run and sitting and tool in TYPED_LENGTH_TOOLS)
            on = bool(getattr(self, '_create_dimension', False))
            create_dim.blockSignals(True)
            create_dim.setChecked(on)
            create_dim.blockSignals(False)
        snap_button = getattr(self, '_sketch_snap_button', None)
        if snap_button is not None:
            snap_button.setVisible(bool(part_run and sitting))
        # S is the palette while no sketch is sitting. Disable that
        # QShortcut so the filter can toggle snap without opening it.
        self._palette_s_shortcut.setEnabled(not sitting)
        from kenforma.ui.sketch_flyouts import sync_sketch_toolbar
        sync_sketch_toolbar(self)
        from kenforma.ui.drawing_context import sync_part_enabled
        sync_part_enabled(self, (
            self._sketch_on_plane_action,
            self._sketch_face_action,
            self._sketch_clear_action,
            *self._sketch_plane_actions,
            *(action for _key, action in getattr(self, '_sketch_tool_actions', ())),
            *(action for _key, action in getattr(
                self, '_sketch_constraint_actions', ())),
            *(action for _key, action in getattr(self, '_sketch_trim_actions', ())),
            *( (self._sketch_dimension_action,)
               if getattr(self, '_sketch_dimension_action', None) is not None
               else () ),
            *( (self._sketch_construction_action,)
               if getattr(self, '_sketch_construction_action', None) is not None
               else () ),
            *( (self._sketch_mirror_action,)
               if getattr(self, '_sketch_mirror_action', None) is not None
               else () ),
            *( (self._sketch_offset_action,)
               if getattr(self, '_sketch_offset_action', None) is not None
               else () ),
            *( (self._sketch_snap_action,)
               if getattr(self, '_sketch_snap_action', None) is not None
               else () ),
            *( (self._create_dimension_action,)
               if getattr(self, '_create_dimension_action', None) is not None
               else () ),
            *( (self._display_delete_relations_action,)
               if getattr(self, '_display_delete_relations_action', None)
               is not None
               else () ),
            *( (self._add_relations_automatically_action,)
               if getattr(self, '_add_relations_automatically_action', None)
               is not None
               else () ),
            *( (self._repair_sketch_action,)
               if getattr(self, '_repair_sketch_action', None)
               is not None
               else () ),
        ))

    def _toggle_sketch_on_plane(self) -> None:
        """Turn the pick-a-face mode on or off."""
        from kenforma.ui.sketch_on_plane import NEED_A_PART, NOT_A_PART

        if getattr(self._mate_result, 'assembly', None) is not None:
            self._sketch_on_plane.stop()
            self._sketch_on_plane_action.setChecked(False)
            self._statusbar.show_error(NOT_A_PART)
            return
        if getattr(self, '_last_part', None) is None:
            self._sketch_on_plane.stop()
            self._sketch_on_plane_action.setChecked(False)
            self._statusbar.show_error(NEED_A_PART)
            return
        message = self._sketch_on_plane.toggle()
        if not self._sketch_on_plane.active:
            self._viewport.clear_sketch_plane()
            self._restore_sketch_entry_view()
        self._set_toolbar_plane_targets(self._sketch_on_plane.active)
        self._sketch_on_plane_action.setChecked(self._sketch_on_plane.active)
        self._refresh_sketch_on_plane_actions()
        self._statusbar.show_message(message)

    def _sketch_on_plane_pick(self, payload) -> None:
        """A face click while the pick-a-face mode is on."""
        from kenforma.ui.picking import Refusal
        from kenforma.ui.sketch_on_plane import describe

        placed = self._sketch_on_plane.pick(payload, self._last_part)
        if placed == '':
            return
        if isinstance(placed, Refusal):
            if 'missed the model' in placed.message:
                from kenforma.ui.sketch_plane_command import MISSED_PLANE
                self._statusbar.show_message(MISSED_PLANE)
                return
            if self._maybe_refuse_unnamed(placed):
                return
            self._statusbar.show_error(str(placed))
            return
        self._apply_sketch_plane(placed)
        self._statusbar.show_message(describe(placed))

    def _sketch_on_standard(self, key: str) -> None:
        """One of the three reference planes, from the View submenu."""
        from kenforma.ui.picking import Refusal
        from kenforma.ui.sketch_on_plane import (
            NEED_A_PART, NOT_A_PART, describe,
        )

        if getattr(self._mate_result, 'assembly', None) is not None:
            self._statusbar.show_error(NOT_A_PART)
            return
        if getattr(self, '_last_part', None) is None:
            self._statusbar.show_error(NEED_A_PART)
            return
        placed = self._sketch_on_plane.choose_plane(key)
        if isinstance(placed, Refusal):
            self._statusbar.show_error(str(placed))
            return
        self._apply_sketch_plane(placed)
        self._statusbar.show_message(describe(placed))

    def _sketch_on_face(self, identifier: str = '') -> None:
        """Sit the overlay on a named face — context menu or View menu."""
        from kenforma.ui.picking import Refusal
        from kenforma.ui.sketch_on_plane import (
            NEED_A_PART, NOT_A_PART, describe,
        )

        identifier = identifier or getattr(
            self, '_selected_face_identifier', '')
        if getattr(self._mate_result, 'assembly', None) is not None:
            self._statusbar.show_error(NOT_A_PART)
            return
        part = getattr(self, '_last_part', None)
        if not identifier or part is None:
            self._statusbar.show_error(
                'Select a face in the Named faces panel first — a sketch '
                'on one needs the face to say which way it points.')
            return
        placed = self._sketch_on_plane.choose_face(identifier, part)
        if isinstance(placed, Refusal):
            self._statusbar.show_error(str(placed))
            return
        self._apply_sketch_plane(placed)
        self._statusbar.show_message(describe(placed))

    def _place_extrude_from_menu(self) -> None:
        """Features ▸ Extrude — Extruded Boss/Base from one selected sketch."""
        from kenforma.ui.extrude_emit import apply_placement, bind_sketch
        from kenforma.ui.extrude_place import (
            ASSEMBLY_REFUSAL, resolve_extrude_sketch,
        )
        from kenforma.ui.picking import Refusal

        if getattr(self._mate_result, 'assembly', None) is not None:
            self._statusbar.show_error(ASSEMBLY_REFUSAL)
            return
        sitting, sitting_ambiguous = self._sitting_extrude_sketch()
        tree_node = self._tree_selected_feature_node()
        viewport = self._viewport_selected_sketch_nodes()
        if isinstance(viewport, Refusal):
            self._statusbar.show_error(str(viewport))
            return
        chosen = resolve_extrude_sketch(
            sitting=sitting,
            sitting_ambiguous=sitting_ambiguous,
            tree_node=tree_node,
            viewport_nodes=viewport,
        )
        from kenforma.ui.extrude_emit import bind_unique_sketch_def
        from kenforma.ui.extrude_place import NO_SKETCH
        part = getattr(self, '_last_part', None)
        live = tuple(getattr(part, 'features', ()) or ())
        if isinstance(chosen, Refusal):
            sitting_open = getattr(self._viewport, 'sketch_plane', None) is not None
            if chosen.message == NO_SKETCH and sitting_open:
                binding = bind_unique_sketch_def(self._editor.text())
                if isinstance(binding, Refusal):
                    self._statusbar.show_error(str(chosen))
                    return
                shown = binding.token
                chosen = None
            else:
                self._statusbar.show_error(str(chosen))
                return
        else:
            binding = bind_sketch(self._editor.text(), chosen, live)
            if isinstance(binding, Refusal):
                self._statusbar.show_error(str(binding))
                return
            shown = getattr(chosen, 'name', '') or binding.token
        if chosen is None:
            from kenforma.ui.extrude_emit import refuse_open_profile
            opened = refuse_open_profile(self._sitting_live_sketch())
            if opened is not None:
                self._statusbar.show_error(str(opened))
                return
        from kenforma.ui.sketch_normal_to import sketch_is_consumed
        depth = self._ask_extrude_place(
            shown, already_used=sketch_is_consumed(part, chosen))
        if depth is None:
            return
        from kenforma.ui.extrude_emit import ExtrudePlacement
        placement = ExtrudePlacement(
            sketch_lineno=binding.lineno,
            sketch_name=shown,
            depth=depth,
        )
        if self._blocks_new_feature_name(getattr(placement, 'name', '') or ''):
            return
        if sitting is chosen or (
                chosen is None
                and getattr(self._viewport, 'sketch_plane', None) is not None):
            self._exit_sketch()
        edit = apply_placement(self._editor.text(), placement)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        if not self._replace_extrude_source(edit.text, label='Extruded Boss/Base'):
            return
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(edit.summary)
        self._run_now_after_edit()

    def _place_rib_from_menu(self) -> None:
        """Features ▸ Rib — thicken an open sketch to the existing body."""
        from kenforma.ui.extrude_emit import bind_sketch, bind_unique_sketch_def
        from kenforma.ui.extrude_place import (
            ASSEMBLY_REFUSAL, NO_SKETCH, resolve_extrude_sketch,
        )
        from kenforma.ui.picking import Refusal
        from kenforma.ui.rib_emit import (
            apply_placement, refuse_closed_profile,
        )
        from kenforma.ui.rib_place import RibPlacement

        if getattr(self._mate_result, 'assembly', None) is not None:
            self._statusbar.show_error(ASSEMBLY_REFUSAL)
            return
        sitting, sitting_ambiguous = self._sitting_extrude_sketch()
        tree_node = self._tree_selected_feature_node()
        viewport = self._viewport_selected_sketch_nodes()
        if isinstance(viewport, Refusal):
            self._statusbar.show_error(str(viewport))
            return
        chosen = resolve_extrude_sketch(
            sitting=sitting,
            sitting_ambiguous=sitting_ambiguous,
            tree_node=tree_node,
            viewport_nodes=viewport,
        )
        part = getattr(self, '_last_part', None)
        live = tuple(getattr(part, 'features', ()) or ())
        if isinstance(chosen, Refusal):
            sitting_open = getattr(self._viewport, 'sketch_plane', None) is not None
            if chosen.message == NO_SKETCH and sitting_open:
                binding = bind_unique_sketch_def(self._editor.text())
                if isinstance(binding, Refusal):
                    self._statusbar.show_error(str(chosen))
                    return
                shown = binding.token
                chosen = None
            else:
                self._statusbar.show_error(str(chosen))
                return
        else:
            binding = bind_sketch(self._editor.text(), chosen, live)
            if isinstance(binding, Refusal):
                self._statusbar.show_error(str(binding))
                return
            shown = getattr(chosen, 'name', '') or binding.token
        sketch_obj = None
        if chosen is not None:
            sketch_obj = (getattr(chosen, 'params', None) or {}).get('sketch')
        else:
            sketch_obj = self._sitting_live_sketch()
        closed = refuse_closed_profile(sketch_obj)
        if closed is not None:
            self._statusbar.show_error(str(closed))
            return
        asked = self._ask_rib_place(shown)
        if asked is None:
            return
        thickness, side, direction = asked[0], asked[1], asked[2]
        flip = bool(asked[3]) if len(asked) >= 4 else False
        placement = RibPlacement(
            sketch_lineno=binding.lineno,
            sketch_name=shown,
            thickness=thickness,
            thickness_side=side,
            direction=direction,
            flip=flip,
        )
        if self._blocks_new_feature_name(getattr(placement, 'name', '') or ''):
            return
        if sitting is chosen or (
                chosen is None
                and getattr(self._viewport, 'sketch_plane', None) is not None):
            self._exit_sketch()
        edit = apply_placement(self._editor.text(), placement)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        checked = self._validate_rib_source(edit.text)
        if isinstance(checked, Refusal):
            self._statusbar.show_error(str(checked))
            return
        if not self._replace_extrude_source(edit.text, label='Rib'):
            return
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._dirty = True
        self._update_title()
        from kenforma.ui.rib_emit import RibValidateWarning
        if isinstance(checked, RibValidateWarning):
            summary = f'{edit.summary} — {checked}'
        else:
            summary = edit.summary
        self._run_now_after_edit()
        self._show_rib_status(summary, placement.name)

    def _validate_rib_source(self, source: str):
        """Reach/clip the proposed rib. Wait cursor; report the real error."""
        from kenforma.ui.picking import Refusal
        from kenforma.ui.rib_emit import UNCHANGED, validate_rib_source

        QApplication.setOverrideCursor(QCursor(Qt.CursorShape.WaitCursor))
        QApplication.processEvents()
        try:
            return validate_rib_source(source)
        except Exception as exc:
            return Refusal(str(exc), UNCHANGED[0])
        finally:
            QApplication.restoreOverrideCursor()

    def _ask_rib_place(self, sketch_name: str):
        """The Place-rib form. Tests replace this seam."""
        from kenforma.ui.rib_dialog import ask_rib_place
        return ask_rib_place(
            self, sketch_name=sketch_name, unit=self._document_length_unit())

    def _place_wrap_from_menu(self) -> None:
        """Features ▸ Wrap… — emboss / deboss a closed sketch on a cylinder."""
        self._place_wrap(
            getattr(self, '_selected_face_identifier', '') or '')

    def _place_wrap_on_face(self, identifier: str = '') -> None:
        """Right-click Wrap on ``identifier``."""
        self._place_wrap(identifier)

    def _place_wrap(self, identifier: str = '') -> None:
        """Write one ``part.wrap`` from the selected sketch and face."""
        from kenforma.ui.extrude_emit import bind_sketch, bind_unique_sketch_def
        from kenforma.ui.extrude_place import (
            NO_SKETCH, resolve_extrude_sketch,
        )
        from kenforma.ui.picking import Refusal
        from kenforma.ui.wrap_emit import (
            ASSEMBLY_REFUSAL, NEED_SKETCH_AND_FACE, apply_placement,
        )
        from kenforma.ui.wrap_place import (
            NOT_CYLINDRICAL_FACE, WrapPlacement, face_is_cylindrical,
        )

        if getattr(self._mate_result, 'assembly', None) is not None:
            self._statusbar.show_error(ASSEMBLY_REFUSAL)
            return
        identifier = identifier or getattr(
            self, '_selected_face_identifier', '') or ''
        sitting, sitting_ambiguous = self._sitting_extrude_sketch()
        tree_node = self._tree_selected_feature_node()
        viewport = self._viewport_selected_sketch_nodes()
        if isinstance(viewport, Refusal):
            self._statusbar.show_error(str(viewport))
            return
        chosen = resolve_extrude_sketch(
            sitting=sitting,
            sitting_ambiguous=sitting_ambiguous,
            tree_node=tree_node,
            viewport_nodes=viewport,
        )
        part = getattr(self, '_last_part', None)
        live = tuple(getattr(part, 'features', ()) or ())
        if isinstance(chosen, Refusal):
            sitting_open = getattr(self._viewport, 'sketch_plane', None) is not None
            if chosen.message == NO_SKETCH and sitting_open:
                binding = bind_unique_sketch_def(self._editor.text())
                if isinstance(binding, Refusal):
                    self._statusbar.show_error(NEED_SKETCH_AND_FACE)
                    return
                shown = binding.token
                chosen = None
            else:
                self._statusbar.show_error(NEED_SKETCH_AND_FACE)
                return
        else:
            binding = bind_sketch(self._editor.text(), chosen, live)
            if isinstance(binding, Refusal):
                self._statusbar.show_error(str(binding))
                return
            shown = getattr(chosen, 'name', '') or binding.token
        if not identifier:
            self._statusbar.show_error(NEED_SKETCH_AND_FACE)
            return
        if part is not None and not face_is_cylindrical(part, identifier):
            self._statusbar.show_error(NOT_CYLINDRICAL_FACE)
            return
        self._selected_face_identifier = identifier
        asked = self._ask_wrap_place(shown, identifier)
        if asked is None:
            return
        mode, depth, name = asked[0], asked[1], asked[2] if len(asked) >= 3 else ''
        placement = WrapPlacement(
            sketch_lineno=binding.lineno,
            sketch_name=shown,
            face=identifier,
            depth=depth,
            mode=mode,
            name=name or '',
        )
        if self._blocks_new_feature_name(getattr(placement, 'name', '') or ''):
            return
        if sitting is chosen or (
                chosen is None
                and getattr(self._viewport, 'sketch_plane', None) is not None):
            self._exit_sketch()
        edit = apply_placement(self._editor.text(), placement)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        checked = self._validate_wrap_source(edit.text)
        if isinstance(checked, Refusal):
            self._statusbar.show_error(str(checked))
            return
        if not self._replace_extrude_source(edit.text, label='Wrap'):
            return
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._dirty = True
        self._update_title()
        from kenforma.ui.wrap_emit import WrapValidateWarning
        if isinstance(checked, WrapValidateWarning):
            summary = f'{edit.summary} — {checked}'
        else:
            summary = edit.summary
        self._run_now_after_edit()
        self._show_wrap_status(summary, placement.name)

    def _validate_wrap_source(self, source: str):
        """B-rep the proposed wrap. Wait cursor; report the real error."""
        from kenforma.ui.picking import Refusal
        from kenforma.ui.wrap_emit import UNCHANGED, validate_wrap_source

        QApplication.setOverrideCursor(QCursor(Qt.CursorShape.WaitCursor))
        QApplication.processEvents()
        try:
            return validate_wrap_source(source)
        except Exception as exc:
            return Refusal(str(exc), UNCHANGED[0])
        finally:
            QApplication.restoreOverrideCursor()

    def _ask_wrap_place(self, sketch_name: str, face: str):
        """The Place-wrap form. Tests replace this seam."""
        from kenforma.ui.wrap_dialog import ask_wrap_place
        return ask_wrap_place(
            self, sketch_name=sketch_name, face=face,
            unit=self._document_length_unit())

    def _show_wrap_status(self, summary: str, name: str = '') -> None:
        """Status after Place wrap, including the preview notice."""
        from kenforma.ui.wrap_emit import last_wrap_name, status_after_wrap

        part = getattr(self, '_last_part', None)
        wrap_name = (name or '').strip() or last_wrap_name(part)
        self._statusbar.show_message(
            status_after_wrap(summary, part, wrap_name))

    def _ask_extrude_place(self, sketch_name: str, *, already_used=False):
        """The Extruded Boss/Base depth form. Tests replace this seam."""
        from kenforma.ui.extrude_dialog import ask_extrude_place
        return ask_extrude_place(
            self, sketch_name=sketch_name, unit=self._document_length_unit(),
            already_used=already_used)

    def _apply_replace_spans(self, edits, *, label, source_undo=None):
        """One ``replace_spans`` write. Forwards ``source_undo`` when accepted."""
        from kenforma.ui.source_undo import apply_replace_spans
        writer = getattr(getattr(self, '_editor', None), 'replace_spans', None)
        return apply_replace_spans(
            writer, edits, label=label, source_undo=source_undo)

    def _replace_feature_source(self, after: str, *, label: str) -> bool:
        """One ``replace_spans`` write on the shared feature-undo stack.

        Editor-applied feature writes (Extrude, Sweep, Hole, DXF, …)
        push :class:`~kenforma.ui.source_undo.SourceUndoStack`. Edit ▸
        Undo and viewport Ctrl+Z consume that stack and rebuild, so the
        file and the model revert together. Not ``setText``.
        """
        from kenforma.ui.hole_emit import replacement_span
        before = self._editor.text()
        span = replacement_span(before, after)
        if span is None:
            return True
        message = self._apply_replace_spans(
            [span],
            label=label,
            source_undo=self._feature_source_undo(),
        )
        if message:
            self._last_source_replace_error = message
            self._statusbar.show_error(message)
            return False
        self._last_source_replace_error = None
        self._refresh_undo_redo_actions()
        return True

    def _replace_extrude_source(self, after: str, *, label: str) -> bool:
        """One ``KenformaEditor.replace_spans`` undo step. Not ``setText``."""
        return self._replace_feature_source(after, label=label)

    def _tree_selected_feature_node(self):
        """The FeatureNode on the current tree row, or None."""
        tree = getattr(self._viewport, '_feature_tree_widget', None)
        getter = getattr(tree, 'selected_feature_node', None)
        if callable(getter):
            return getter()
        return None

    def _viewport_selected_sketch_nodes(self):
        """Sketch nodes the overlay has highlighted, or a Refusal."""
        from kenforma.ui.extrude_place import sketch_nodes_for_ids

        overlay = None
        viewport = getattr(self, '_viewport', None)
        getter = getattr(viewport, '_sketch_overlay', None)
        if callable(getter):
            overlay = getter()
        names = getattr(overlay, '_selected_sketches', None) or ()
        return sketch_nodes_for_ids(getattr(self, '_last_part', None), names)

    def _sitting_extrude_sketch(self):
        """``(node, ambiguous)`` for the open sketch, else ``(None, False)``."""
        from kenforma.ui.extrude_place import (
            is_user_sketch, sketches_on_placed_plane, user_sketches,
        )

        plane = getattr(self._viewport, 'sketch_plane', None)
        if plane is None and not (
                getattr(self, '_sketch_on_plane', None)
                and self._sketch_on_plane.active):
            return None, False
        live = user_sketches(getattr(self, '_last_part', None))
        stored = getattr(self, '_sitting_sketch_node', None)
        if stored is not None and any(item is stored for item in live):
            return stored, False
        on_plane = sketches_on_placed_plane(
            getattr(self, '_last_part', None), plane)
        if len(on_plane) > 1:
            # Sketch on Plane stamps last-on-plane onto
            # ``_sitting_feature``. That is not a pick (#3235).
            return None, True
        pinned = self._sitting_feature_pin()
        if (
                pinned is not None
                and is_user_sketch(pinned)
                and any(item is pinned for item in live)):
            return pinned, False
        return None, False

    def _place_sweep_from_menu(self) -> None:
        """Features ▸ Sweep… — palette and menu, same shape as Chamfer."""
        from kenforma.geometry.sweep_path import ASSEMBLY_REFUSAL
        from kenforma.ui.feature_edit import apply_edit
        from kenforma.ui.picking import Refusal
        from kenforma.ui.sweep_dialog import ask_sweep_place

        if getattr(self._mate_result, 'assembly', None) is not None:
            self._statusbar.show_error(ASSEMBLY_REFUSAL)
            return
        unit = self._document_length_unit()
        asked = ask_sweep_place(
            self, unit=unit, sketches=self._sweep_sketch_names())
        if asked is None:
            return
        if self._blocks_new_feature_name(getattr(asked, 'name', '') or ''):
            return
        edit = apply_edit(self._editor.text(), asked, unit=unit)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        if not self._replace_sweep_source(edit.text, label='Sweep…'):
            return
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(edit.summary)
        if not self._auto_is_on():
            self._run_now_after_edit()

    def _replace_sweep_source(self, after: str, *, label: str) -> bool:
        """One ``KenformaEditor.replace_spans`` undo step. Not ``setText``."""
        return self._replace_feature_source(after, label=label)

    def _sweep_sketch_names(self) -> tuple:
        part = getattr(self, '_last_part', None)
        names = []
        if part is not None:
            for feature in getattr(part, 'features', ()) or ():
                if getattr(feature, 'kind', None) == 'sketch':
                    names.append(feature.name)
        return tuple(names)

    def _place_boundary_from_menu(self) -> None:
        """Features ▸ Boundary Boss… — palette and menu, same shape as Sweep."""
        from kenforma.ui.boundary_emit import (
            ASSEMBLY_REFUSAL, apply_placement, validate_boundary_source,
        )
        from kenforma.ui.picking import Refusal

        if getattr(self._mate_result, 'assembly', None) is not None:
            self._statusbar.show_error(ASSEMBLY_REFUSAL)
            return
        sketches = self._selected_boundary_sketches()
        asked = self._ask_boundary_place(sketches)
        if asked is None:
            return
        if self._blocks_new_feature_name(getattr(asked, 'name', '') or ''):
            return
        edit = apply_placement(self._editor.text(), asked)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        checked = self._validate_boundary_source(edit.text)
        if isinstance(checked, Refusal):
            self._statusbar.show_error(str(checked))
            return
        if not self._replace_feature_source(edit.text, label='Boundary Boss'):
            return
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(edit.summary)
        self._run_now_after_edit()

    def _validate_boundary_source(self, source: str):
        """Author the proposed boundary. Wait cursor; report the kernel error."""
        from kenforma.geometry.boundary import BoundaryBuildError
        from kenforma.ui.boundary_emit import validate_boundary_source
        from kenforma.ui.picking import Refusal

        QApplication.setOverrideCursor(QCursor(Qt.CursorShape.WaitCursor))
        QApplication.processEvents()
        try:
            return validate_boundary_source(source)
        except (ValueError, TypeError, BoundaryBuildError) as exc:
            # Same kernel types validate_boundary_source maps to a
            # Refusal: authoring ValueError / TypeError, and
            # BoundaryBuildError on the OCC path.
            return Refusal(str(exc))
        finally:
            QApplication.restoreOverrideCursor()

    def _ask_boundary_place(self, sketches=()):
        """The Place-boundary form. Tests replace this seam."""
        from kenforma.ui.boundary_dialog import ask_boundary_place
        return ask_boundary_place(
            self, dir1=sketches,
            taken_names=self._feature_names_in_use())

    def _selected_boundary_sketches(self) -> tuple:
        """Function tokens for the selected sketches, in pick order."""
        from kenforma.ui.boundary_emit import bind_curve_token
        from kenforma.ui.extrude_place import is_user_sketch, sketch_nodes_for_ids
        from kenforma.ui.picking import Refusal

        part = getattr(self, '_last_part', None)
        live = tuple(getattr(part, 'features', ()) or ())
        nodes = []
        seen = set()
        tree = getattr(self._viewport, '_feature_tree_widget', None)
        names = ()
        if tree is not None:
            getter = getattr(tree, 'selected_feature_names', None)
            if callable(getter):
                names = getter() or ()
        tree_nodes = sketch_nodes_for_ids(part, names)
        if isinstance(tree_nodes, Refusal):
            tree_nodes = ()
        viewport = self._viewport_selected_sketch_nodes()
        if isinstance(viewport, Refusal):
            viewport = ()
        sitting, _ambiguous = self._sitting_extrude_sketch()
        for node in list(tree_nodes) + list(viewport or ()):
            if sitting is node:
                sitting = None
            if not is_user_sketch(node):
                continue
            key = id(node)
            if key in seen:
                continue
            seen.add(key)
            nodes.append(node)
        if sitting is not None and is_user_sketch(sitting) and id(sitting) not in seen:
            nodes.append(sitting)
        tokens = []
        source = self._editor.text()
        for node in nodes:
            bound = bind_curve_token(source, node, live)
            if isinstance(bound, Refusal):
                name = getattr(node, 'name', '') or ''
                if name:
                    tokens.append(str(name))
                continue
            tokens.append(bound)
        return tuple(tokens)

    def _place_hole_from_menu(self) -> None:
        """Features ▸ Hole — same path as the face context-menu row."""
        identifier = getattr(self, '_selected_face_identifier', '') or ''
        self._place_hole_on_face(identifier)

    def _place_hole_on_face(self, identifier: str = '') -> None:
        """Write ``part.hole`` on ``identifier``, or say why not."""
        from kenforma.ui.hole_emit import apply_placement
        from kenforma.ui.picking import Refusal

        identifier = identifier or getattr(
            self, '_selected_face_identifier', '')
        if getattr(self._mate_result, 'assembly', None) is not None:
            self._statusbar.show_error(
                'Holes belong on a part. Open the part, then place one.')
            return
        if not identifier:
            self._statusbar.show_error(
                'Select a planar face first — Place hole writes '
                'part.plane_from_face on that handle.')
            return
        if not self._face_is_sectionable(identifier):
            self._statusbar.show_error(
                f'{identifier} is not a plane a hole can enter through. '
                'Pick a planar face.')
            return
        placement = self._ask_hole_placement(identifier)
        if placement is None:
            return
        if self._blocks_new_feature_name(getattr(placement, 'name', '') or ''):
            return
        edit = apply_placement(self._editor.text(), placement)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        if not self._replace_hole_source(edit.text, label='Hole Wizard'):
            return
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(edit.summary)
        self._run_now_after_edit()

    def _replace_hole_source(self, after: str, *, label: str) -> bool:
        """One ``KenformaEditor.replace_spans`` undo step. Not ``setText``."""
        return self._replace_feature_source(after, label=label)

    def _replace_shell_source(self, after: str, *, label: str) -> bool:
        """One ``KenformaEditor.replace_spans`` undo step. Not ``setText``."""
        return self._replace_feature_source(after, label=label)

    def _replace_revolve_source(self, after: str, *, label: str) -> bool:
        """One ``KenformaEditor.replace_spans`` undo step. Not ``setText``."""
        return self._replace_feature_source(after, label=label)

    def _ask_hole_placement(self, identifier: str):
        """The Place-hole form. Tests replace this seam."""
        from kenforma.ui.hole_emit import document_length_unit

        unit = document_length_unit(self._editor.text()) or 'mm'
        from kenforma.ui.hole_dialog import HoleDialog
        from kenforma.ui.pick_session import start
        dialog = HoleDialog(
            self, face=identifier, unit=unit,
            taken_names=self._feature_names_in_use())

        def _commit():
            self._write_hole_placement(dialog.placement())

        start(dialog, pick_filter=dialog.filter_hit,
              on_preview=dialog.preview_hit, on_commit=_commit)
        dialog.show()
        return None

    def _write_hole_placement(self, placement) -> None:
        """Apply one Hole Wizard commit as one undo step."""
        from kenforma.ui.hole_emit import apply_placement
        from kenforma.ui.picking import Refusal
        if placement is None:
            return
        if self._blocks_new_feature_name(getattr(placement, 'name', '') or ''):
            return
        edit = apply_placement(self._editor.text(), placement)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        if not self._replace_hole_source(edit.text, label='Hole Wizard'):
            return
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(edit.summary)
        self._run_now_after_edit()

    def _place_fillet_from_menu(self) -> None:
        """Features ▸ Fillet — edge if one is selected, else the face."""
        self._place_fillet_on_edge(self._rounding_selector())

    def _place_chamfer_from_menu(self) -> None:
        """Features ▸ Chamfer — edge if one is selected, else the face."""
        self._place_chamfer_on_edge(self._rounding_selector())

    def _rounding_selector(self) -> str:
        """The handle Features ▸ Fillet / Chamfer should write.

        An edge click is more specific than the face that owns it, so
        a named edge wins. A Named-faces row, or a face-interior
        click, leaves only the face — that is the whole-face form.
        """
        edge = getattr(self, '_selected_edge_identifier', '') or ''
        if edge:
            return edge
        return getattr(self, '_selected_face_identifier', '') or ''

    def _place_fillet_on_edge(self, identifier: str = '') -> None:
        """Write ``part.fillet`` on ``identifier``, or say why not.

        ``identifier`` is a named face or ``<face>.edge_<N>``. The
        method keeps its #802 name because Features ▸ Fillet and
        the edge row already dispatch here; a face row uses the
        same path.
        """
        self._place_rounding_on_edge(identifier, kind='fillet')

    def _place_chamfer_on_edge(self, identifier: str = '') -> None:
        """Write ``part.chamfer`` on ``identifier``, or say why not."""
        self._place_rounding_on_edge(identifier, kind='chamfer')

    def _place_rounding_on_edge(self, identifier: str, *, kind: str) -> None:
        """Write ``part.fillet`` / ``part.chamfer`` on a face or edge."""
        from kenforma.geometry.rounding_select import is_edge_identifier

        given = identifier
        identifier = identifier or self._rounding_selector()
        if not given and getattr(self, '_multi_edge_gesture', False):
            self._statusbar.show_error(
                'Fillet and chamfer take one edge at a time. '
                'Click one edge, or box a single edge.')
            return
        if getattr(self._mate_result, 'assembly', None) is not None:
            self._statusbar.show_error(
                'Fillets and chamfers belong on a part. '
                'Open the part, then place one.')
            return
        if not identifier:
            self._statusbar.show_error(
                'Select a named face or named edge first — Fillet / '
                'Chamfer write part.fillet / part.chamfer on that '
                'handle.')
            return
        if is_edge_identifier(identifier):
            self._selected_edge_identifier = identifier
        else:
            self._selected_face_identifier = identifier
            self._selected_edge_identifier = ''
        self._multi_edge_gesture = False
        ask = (self._ask_fillet_place if kind == 'fillet'
               else self._ask_chamfer_place)
        placement = ask(identifier)
        if placement is None:
            return
        self._commit_rounding_placement(placement)

    def _commit_rounding_placement(self, placement) -> None:
        """Write one fillet or chamfer through ``replace_spans``.

        ``_run_now_after_edit`` runs only when Auto is off. Auto's
        own timer runs the document once.
        """
        from kenforma.ui.picking import Refusal
        from kenforma.ui.rounding_emit import apply_placement, replacement_span

        if placement is None:
            return
        if self._blocks_new_feature_name(getattr(placement, 'name', '') or ''):
            return
        before = self._editor.text()
        edit = apply_placement(before, placement)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        span = replacement_span(before, edit.text)
        if span is None:
            return
        message = self._apply_replace_spans(
            [span],
            label=edit.summary or f'Place {placement.kind}',
            source_undo=self._feature_source_undo(),
        )
        if message:
            self._statusbar.show_error(message)
            return
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(edit.summary)
        if not self._auto_is_on():
            self._run_now_after_edit()

    def _auto_is_on(self) -> bool:
        box = getattr(self, '_auto_run_cb', None)
        return bool(box is not None and box.isChecked())

    def _show_rib_status(self, summary: str, name: str = '') -> None:
        """Status after Place/Edit rib, including the preview notice."""
        from kenforma.ui.rib_emit import last_rib_name, status_after_rib

        part = getattr(self, '_last_part', None)
        rib_name = (name or '').strip() or last_rib_name(part)
        self._statusbar.show_message(
            status_after_rib(summary, part, rib_name))

    def _note_viewport_omit(self, name: str) -> None:
        """Status line for a feature on the GL undrawn notice."""
        from kenforma.ui.gl.viewport import _undrawn_notice_text

        if not name:
            return
        result = getattr(self, '_mate_result', None)
        if result is not None and not getattr(result, 'success', False):
            return
        gl = getattr(self._viewport, '_gl_widget', None)
        compiler = getattr(gl, '_compiler', None)
        items = [
            item for item in (getattr(compiler, 'last_undrawn', None) or [])
            if item[0] == name
        ]
        if not items:
            return
        self._statusbar.show_message(_undrawn_notice_text(items))

    def _on_feature_hovered(self, name: str) -> None:
        self._note_viewport_omit(name)

    def _ask_fillet_place(self, identifier: str):
        """Modeless Place-fillet. Tests replace this seam.

        The dialog uses ``show()`` and the pick session. OK commits
        through :meth:`_commit_rounding_placement`.
        """
        from kenforma.ui.fillet_dialog import open_fillet_place

        open_fillet_place(
            self, identifier, unit=self._file_length_unit(),
            taken_names=self._feature_names_in_use(),
            on_commit=self._commit_rounding_placement,
        )
        return None

    def _ask_chamfer_place(self, identifier: str):
        """Modeless Place-chamfer. Tests replace this seam."""
        from kenforma.ui.chamfer_dialog import open_chamfer_place

        open_chamfer_place(
            self, identifier, unit=self._file_length_unit(),
            taken_names=self._feature_names_in_use(),
            on_commit=self._commit_rounding_placement,
        )
        return None

    def _place_draft_from_menu(self) -> None:
        """Features ▸ Draft — the selected named face."""
        self._place_draft_on_face(
            getattr(self, '_selected_face_identifier', '') or '')

    def _insert_datum_plane(self) -> None:
        """Features ▸ Datum plane — insert ``plane_through_axis``.

        One editor undo restores the buffer. Assembly and a file
        with no Part refuse and write nothing.
        """
        from kenforma.ui.datum_plane_emit import (
            PART_REFUSAL, insert_datum_plane_line,
        )
        from kenforma.ui.picking import Refusal

        if getattr(self._mate_result, 'assembly', None) is not None:
            self._statusbar.show_error(PART_REFUSAL)
            return
        before = self._editor.text()
        edit = insert_datum_plane_line(before)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        if edit.text == before:
            return
        error = self._apply_replace_spans(
            [(0, len(before), before, edit.text)],
            label='Datum plane',
            source_undo=self._feature_source_undo(),
        )
        if error:
            self._statusbar.show_error(error)
            return
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(edit.summary)
        self._run_now_after_edit()

    def _insert_reference_axis(self) -> None:
        self._insert_reference_geometry('axis')

    def _insert_reference_point(self) -> None:
        self._insert_reference_geometry('point')

    def _insert_reference_csys(self) -> None:
        self._insert_reference_geometry('coordinate_system')

    def _insert_reference_plane_points(self) -> None:
        self._insert_reference_geometry('plane_through_points')

    def _insert_reference_plane_curve(self) -> None:
        self._insert_reference_geometry('plane_normal_to_curve')

    def _reference_geometry_actions(self) -> tuple:
        return (
            getattr(self, '_ref_axis_action', None),
            getattr(self, '_ref_point_action', None),
            getattr(self, '_ref_csys_action', None),
            getattr(self, '_ref_plane_points_action', None),
            getattr(self, '_ref_plane_curve_action', None),
        )

    def _reference_geometry_allowed(self) -> bool:
        """True when Insert ▸ Reference Geometry can write a part call."""
        from kenforma.ui.drawing_buckets import CONTEXT_PART
        from kenforma.ui.drawing_context import ui_context
        from kenforma.ui.sketch_emit import _parse, _part_name

        if getattr(getattr(self, '_mate_result', None), 'assembly', None) is not None:
            return False
        if ui_context(self) != CONTEXT_PART:
            return False
        editor = getattr(self, '_editor', None)
        text = editor.text() if editor is not None else ''
        tree = _parse(text)
        if hasattr(tree, 'message'):
            return False
        return _part_name(tree) is not None

    def _refresh_reference_geometry_actions(self) -> None:
        from kenforma.ui.ref_geometry_emit import PART_REFUSAL

        allowed = self._reference_geometry_allowed()
        tip = '' if allowed else PART_REFUSAL
        for action in self._reference_geometry_actions():
            if action is None:
                continue
            action.setEnabled(allowed)
            action.setToolTip(tip)
        for menu in (
            getattr(self, '_ref_geometry_menu', None),
            getattr(self, '_insert_menu', None),
        ):
            if menu is None:
                continue
            menu.setEnabled(allowed)
            menu.setToolTip(tip)
            holder = menu.menuAction() if hasattr(menu, 'menuAction') else None
            if holder is not None:
                holder.setEnabled(allowed)
                holder.setToolTip(tip)

    def _reference_geometry_selection(self) -> dict:
        faces = []
        ident = getattr(self, '_selected_face_identifier', '') or ''
        if ident:
            faces.append(ident)
        edges = [
            edge for edge in (
                getattr(self, '_selected_edge_identifiers', ()) or ())
            if edge
        ]
        if not edges:
            edge = getattr(self, '_selected_edge_identifier', '') or ''
            if edge:
                edges.append(edge)
        curves = []
        sketch = self._sitting_sketch_name()
        selected = getattr(
            getattr(self, '_viewport', None), 'selected_overlay_lines', None)
        lines = selected() if callable(selected) else selected or ()
        for line in lines:
            name = getattr(line, 'write_name', None) or getattr(
                line, 'name', '') or ''
            if not name:
                continue
            kind = getattr(line, 'kind', '') or ''
            collection = '_arcs' if kind in ('arc', 'circle') else '_lines'
            if sketch:
                curves.append({
                    'sketch': sketch, 'entity': name,
                    'collection': collection,
                })
            else:
                curves.append(name)
        return {
            'faces': tuple(faces),
            'edges': tuple(edges),
            'curves': tuple(curves),
        }

    def _ask_reference_geometry(self, kind: str):
        """The Insert ▸ Reference Geometry form. Tests replace this seam."""
        from kenforma.ui.ref_geometry_dialog import ask_reference_geometry
        from kenforma.ui.ref_geometry_emit import next_reference_name

        return ask_reference_geometry(
            self, kind=kind,
            picks=self._reference_geometry_selection(),
            name=next_reference_name(kind, self._editor.text()),
            taken_names=self._feature_names_in_use(),
        )

    def _insert_reference_geometry(self, kind: str) -> None:
        """Insert ▸ Reference Geometry — one kernel call, one undo."""
        from kenforma.ui.picking import Refusal
        from kenforma.ui.ref_geometry_emit import (
            KIND_TITLES, PART_REFUSAL, insert_reference_geometry_line,
        )

        if not self._reference_geometry_allowed():
            self._statusbar.show_error(PART_REFUSAL)
            return
        placement = self._ask_reference_geometry(kind)
        if placement is None:
            return
        if self._blocks_new_feature_name(getattr(placement, 'name', '') or ''):
            return
        before = self._editor.text()
        edit = insert_reference_geometry_line(
            before, placement.kind, placement.picks, name=placement.name)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        if edit.text == before:
            return
        label = KIND_TITLES.get(kind, 'Reference geometry').rstrip('…')
        error = self._apply_replace_spans(
            [(0, len(before), before, edit.text)],
            label=label,
            source_undo=self._feature_source_undo(),
        )
        if error:
            self._statusbar.show_error(error)
            return
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(edit.summary)
        self._run_now_after_edit()

    def _place_shell_from_menu(self) -> None:
        """Features ▸ Shell… — pick openings in the view."""
        self._place_shell_on_face(
            getattr(self, '_selected_face_identifier', '') or '')

    def _place_draft_on_face(self, identifier: str = '') -> None:
        """Write ``part.draft`` on ``identifier``, or say why not."""
        from kenforma.ui.draft_emit import apply_placement
        from kenforma.ui.picking import Refusal

        identifier = identifier or getattr(
            self, '_selected_face_identifier', '') or ''
        if getattr(self._mate_result, 'assembly', None) is not None:
            self._statusbar.show_error(
                'Drafts belong on a part. Open the part, then place one.')
            return
        if not identifier:
            self._statusbar.show_error(
                'Select a named face first — Draft writes '
                'part.draft on that handle.')
            return
        self._selected_face_identifier = identifier
        placement = self._ask_draft_place(identifier)
        if placement is None:
            return
        if self._blocks_new_feature_name(getattr(placement, 'name', '') or ''):
            return
        before = self._editor.text()
        edit = apply_placement(before, placement)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        from kenforma.ui._source_rewrite import is_noop, require_parses
        parsed = require_parses(edit.text)
        if isinstance(parsed, Refusal):
            self._statusbar.show_error(str(parsed))
            return
        if is_noop(before, edit.text):
            return
        self._editor.setText(edit.text)
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(edit.summary)
        self._run_now_after_edit()

    def _place_shell_on_face(self, identifier: str = '') -> None:
        """Open the shell dialog. ``identifier`` seeds the openings list."""
        identifier = identifier or getattr(
            self, '_selected_face_identifier', '') or ''
        if getattr(self._mate_result, 'assembly', None) is not None:
            self._statusbar.show_error(
                'Shells belong on a part. Open the part, then place one.')
            return
        if identifier:
            self._selected_face_identifier = identifier
        placement = self._ask_shell_place(identifier)
        if placement is None:
            return
        self._write_shell_placement(placement)

    def _write_shell_placement(self, placement) -> None:
        """Write one ``part.shell`` through ``replace_spans``."""
        from kenforma.ui.picking import Refusal
        from kenforma.ui.shell_emit import apply_placement, replacement_span

        if placement is None:
            return
        if self._blocks_new_feature_name(getattr(placement, 'name', '') or ''):
            return
        before = self._editor.text()
        edit = apply_placement(before, placement)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        span = replacement_span(before, edit.text)
        if span is None:
            return
        message = self._apply_replace_spans(
            [span],
            label=edit.summary or 'Place shell',
            source_undo=self._feature_source_undo(),
        )
        if message:
            self._statusbar.show_error(message)
            return
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(edit.summary)
        if not self._auto_is_on():
            self._run_now_after_edit()

    def _place_thicken_from_menu(self) -> None:
        """Features ▸ Thicken… — the selected named face."""
        self._place_thicken_on_face(
            getattr(self, '_selected_face_identifier', '') or '')

    def _place_offset_face_from_menu(self) -> None:
        """Features ▸ Offset Face… — the selected named face."""
        self._place_offset_face_on_face(
            getattr(self, '_selected_face_identifier', '') or '')

    def _place_delete_face_from_menu(self) -> None:
        """Features ▸ Delete Face… — the selected named face."""
        self._place_delete_face_on_face(
            getattr(self, '_selected_face_identifier', '') or '')

    def _place_thicken_on_face(self, identifier: str = '') -> None:
        """Write ``part.thicken`` on ``identifier``, or say why not."""
        from kenforma.ui.picking import Refusal
        from kenforma.ui.thicken_emit import apply_placement

        identifier = identifier or getattr(
            self, '_selected_face_identifier', '') or ''
        if getattr(self._mate_result, 'assembly', None) is not None:
            self._statusbar.show_error(
                'Thicken belongs on a part. Open the part, then place one.')
            return
        if not identifier:
            self._statusbar.show_error(
                'Select a named face first — Thicken writes '
                'part.thicken on that handle.')
            return
        self._selected_face_identifier = identifier
        placement = self._ask_thicken_place(identifier)
        if placement is None:
            return
        if self._blocks_new_feature_name(getattr(placement, 'name', '') or ''):
            return
        before = self._editor.text()
        edit = apply_placement(before, placement)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        self._write_face_op_edit(before, edit, label=edit.summary or 'Place thicken')

    def _place_offset_face_on_face(self, identifier: str = '') -> None:
        """Write ``part.offset_face`` on ``identifier``, or say why not."""
        from kenforma.ui.offset_face_emit import apply_placement
        from kenforma.ui.picking import Refusal

        identifier = identifier or getattr(
            self, '_selected_face_identifier', '') or ''
        if getattr(self._mate_result, 'assembly', None) is not None:
            self._statusbar.show_error(
                'Offset face belongs on a part. Open the part, then place one.')
            return
        if not identifier:
            self._statusbar.show_error(
                'Select a named face first — Offset Face writes '
                'part.offset_face on that handle.')
            return
        self._selected_face_identifier = identifier
        placement = self._ask_offset_face_place(identifier)
        if placement is None:
            return
        if self._blocks_new_feature_name(getattr(placement, 'name', '') or ''):
            return
        before = self._editor.text()
        edit = apply_placement(before, placement)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        self._write_face_op_edit(
            before, edit, label=edit.summary or 'Place offset face')

    def _place_delete_face_on_face(self, identifier: str = '') -> None:
        """Write ``part.delete_face`` on ``identifier``, or say why not."""
        from kenforma.ui.delete_face_emit import apply_placement
        from kenforma.ui.picking import Refusal

        identifier = identifier or getattr(
            self, '_selected_face_identifier', '') or ''
        if getattr(self._mate_result, 'assembly', None) is not None:
            self._statusbar.show_error(
                'Delete face belongs on a part. Open the part, then place one.')
            return
        if not identifier:
            self._statusbar.show_error(
                'Select a named face first — Delete Face writes '
                'part.delete_face on that handle.')
            return
        self._selected_face_identifier = identifier
        placement = self._ask_delete_face_place(identifier)
        if placement is None:
            return
        if self._blocks_new_feature_name(getattr(placement, 'name', '') or ''):
            return
        before = self._editor.text()
        edit = apply_placement(before, placement)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        self._write_face_op_edit(
            before, edit, label=edit.summary or 'Place delete face')

    def _write_face_op_edit(self, before: str, edit, *, label: str) -> None:
        """Write one face-op call through ``replace_spans`` (one undo)."""
        from kenforma.part.face_ops import FACE_OP_EDIT_NO_SPAN
        from kenforma.ui.hole_emit import replacement_span

        span = replacement_span(before, edit.text)
        if span is None:
            self._statusbar.show_error(FACE_OP_EDIT_NO_SPAN)
            return
        message = self._apply_replace_spans(
            [span],
            label=label,
            source_undo=self._feature_source_undo(),
        )
        if message:
            self._statusbar.show_error(message)
            return
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(edit.summary)
        if not self._auto_is_on():
            self._run_now_after_edit()
            self._note_face_op_after_run()

    def _set_face_op_omit_skip(self, result) -> None:
        """Do not record a 'built' omit for face-ops on a refused run."""
        from kenforma.part.face_ops import VIEWPORT_UNAVAILABLE_BY_KIND

        gl = getattr(self._viewport, '_gl_widget', None)
        compiler = getattr(gl, '_compiler', None)
        if compiler is None:
            return
        skip = set()
        if not getattr(result, 'success', False):
            part = getattr(result, 'part', None)
            for node in getattr(part, 'features', ()) or ():
                if getattr(node, 'kind', None) in VIEWPORT_UNAVAILABLE_BY_KIND:
                    skip.add(node.name)
        compiler.skip_viewport_omit_names = frozenset(skip)

    def _note_face_op_after_run(self, name: str = '') -> None:
        """Undrawn notice only after a successful build of this feature."""
        from kenforma.part.face_ops import VIEWPORT_UNAVAILABLE_BY_KIND

        result = getattr(self, '_mate_result', None)
        if result is None or not getattr(result, 'success', False):
            return
        feature_name = name
        if not feature_name:
            part = getattr(result, 'part', None)
            for node in reversed(list(getattr(part, 'features', ()) or ())):
                if getattr(node, 'kind', None) in VIEWPORT_UNAVAILABLE_BY_KIND:
                    feature_name = node.name
                    break
        self._note_viewport_omit(feature_name)

    def _place_datum_from_menu(self) -> None:
        """Drawing ▸ Mark as datum — the selected named face."""
        self._place_datum_on_face(
            getattr(self, '_selected_face_identifier', '') or '')

    def _place_datum_on_face(self, identifier: str = '') -> None:
        """Write ``part.named_face(...).as_datum`` on ``identifier``."""
        from kenforma.ui.datum_emit import apply_placement
        from kenforma.ui.picking import Refusal

        identifier = identifier or getattr(
            self, '_selected_face_identifier', '') or ''
        if getattr(self._mate_result, 'assembly', None) is not None:
            self._statusbar.show_error(
                'Datums belong on a part. Open the part, then mark one.')
            return
        if not identifier:
            self._statusbar.show_error(
                'Select a named face first — Mark as datum writes '
                'part.named_face(...).as_datum on that handle.')
            return
        self._selected_face_identifier = identifier
        placement = self._ask_datum_place(identifier)
        if placement is None:
            return
        edit = apply_placement(self._editor.text(), placement)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        self._editor.setText(edit.text)
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(edit.summary)
        self._run_now_after_edit()

    def _ask_datum_place(self, identifier: str):
        """The Mark-as-datum form. Tests replace this seam."""
        from kenforma.ui.datum_dialog import ask_datum_place
        from kenforma.ui.datum_emit import used_letters
        from kenforma.ui.datum_place import next_datum_letter

        try:
            letter = next_datum_letter(used_letters(self._editor.text()))
        except ValueError:
            letter = 'A'
        return ask_datum_place(self, identifier, letter=letter)

    def _place_tolerance_from_menu(self) -> None:
        """Drawing ▸ Declare tolerance — the selected named face."""
        self._place_tolerance_on_face(
            getattr(self, '_selected_face_identifier', '') or '')

    def _place_tolerance_on_face(self, identifier: str = '') -> None:
        """Write ``part.named_face(...).tolerance`` on ``identifier``."""
        from kenforma.ui.picking import Refusal
        from kenforma.ui.tolerance_emit import apply_placement

        identifier = identifier or getattr(
            self, '_selected_face_identifier', '') or ''
        if getattr(self._mate_result, 'assembly', None) is not None:
            self._statusbar.show_error(
                'Tolerances belong on a part. Open the part, then declare one.')
            return
        if not identifier:
            self._statusbar.show_error(
                'Select a named face first — Declare tolerance writes '
                'part.named_face(...).tolerance on that handle.')
            return
        self._selected_face_identifier = identifier
        placement = self._ask_tolerance_place(identifier)
        if placement is None:
            return
        edit = apply_placement(self._editor.text(), placement)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        self._editor.setText(edit.text)
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(edit.summary)
        self._run_now_after_edit()

    def _ask_tolerance_place(self, identifier: str):
        """The Declare-tolerance form. Tests replace this seam."""
        from kenforma.ui.tolerance_dialog import ask_tolerance_place
        from kenforma.ui.tolerance_place import default_characteristic

        return ask_tolerance_place(
            self, identifier,
            characteristic=default_characteristic(
                self._face_kind_for(identifier)))

    def _place_dimension_from_menu(self) -> None:
        """Drawing ▸ Declare dimension — the selected named face."""
        self._place_dimension_on_face(
            getattr(self, '_selected_face_identifier', '') or '')

    def _place_dimension_on_face(self, identifier: str = '') -> None:
        """Write ``part.named_face(...).dimension`` on ``identifier``."""
        from kenforma.ui.dimension_emit import apply_placement
        from kenforma.ui.picking import Refusal

        identifier = identifier or getattr(
            self, '_selected_face_identifier', '') or ''
        if getattr(self._mate_result, 'assembly', None) is not None:
            self._statusbar.show_error(
                'Dimensions belong on a part. Open the part, then declare one.')
            return
        if not identifier:
            self._statusbar.show_error(
                'Select a named face first — Declare dimension writes '
                'part.named_face(...).dimension on that handle.')
            return
        self._selected_face_identifier = identifier
        placement = self._ask_dimension_place(identifier)
        if placement is None:
            return
        edit = apply_placement(self._editor.text(), placement)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        self._editor.setText(edit.text)
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(edit.summary)
        self._run_now_after_edit()

    def _ask_dimension_place(self, identifier: str):
        """The Declare-dimension form. Tests replace this seam."""
        from kenforma.ui.dimension_dialog import ask_dimension_place
        from kenforma.ui.dimension_place import (
            SINGLE_FACE_KINDS, default_kind, default_nominal,
            suggest_to_face,
        )

        kind = default_kind(self._face_kind_for(identifier))
        others = self._other_named_faces(identifier)
        to = '' if kind in SINGLE_FACE_KINDS else suggest_to_face(
            identifier, others)
        return ask_dimension_place(
            self, identifier,
            kind=kind,
            nominal=default_nominal(
                kind, radius_mm=self._face_radius_mm_for(identifier)),
            to=to,
        )

    def _place_color_from_menu(self) -> None:
        """Features ▸ Paint this face — the selected named face."""
        self._place_color_on_face(
            getattr(self, '_selected_face_identifier', '') or '')

    def _place_color_on_face(self, identifier: str = '') -> None:
        """Write ``part.named_face(...).set_color`` on ``identifier``."""
        from kenforma.ui.color_emit import apply_placement
        from kenforma.ui.picking import Refusal

        identifier = identifier or getattr(
            self, '_selected_face_identifier', '') or ''
        if getattr(self._mate_result, 'assembly', None) is not None:
            self._statusbar.show_error(
                'Colours belong on a part. Open the part, then paint one.')
            return
        if not identifier:
            self._statusbar.show_error(
                'Select a named face first — Paint this face writes '
                'part.named_face(...).set_color on that handle.')
            return
        self._selected_face_identifier = identifier
        placement = self._ask_color_place(identifier)
        if placement is None:
            return
        edit = apply_placement(self._editor.text(), placement)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        self._editor.setText(edit.text)
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(edit.summary)
        self._run_now_after_edit()

    def _ask_color_place(self, identifier: str):
        """The Paint-this-face form. Tests replace this seam."""
        from kenforma.ui.color_dialog import ask_color_place
        from kenforma.ui.color_place import DEFAULT_HEX

        return ask_color_place(self, identifier, hex=DEFAULT_HEX)

    def _place_present_from_menu(self) -> None:
        """Drawing ▸ Place PMI here — the selected named face."""
        self._place_present_on_face(
            getattr(self, '_selected_face_identifier', '') or '')

    def _place_present_on_face(self, identifier: str = '') -> None:
        """Chain ``part.named_face(...).present_at`` on ``identifier``."""
        from kenforma.ui.picking import Refusal
        from kenforma.ui.present_emit import apply_placement

        identifier = identifier or getattr(
            self, '_selected_face_identifier', '') or ''
        if getattr(self._mate_result, 'assembly', None) is not None:
            self._statusbar.show_error(
                'Presentation belongs on a part. Open the part, then place PMI.')
            return
        if not identifier:
            self._statusbar.show_error(
                'Select a named face first — Place PMI here writes '
                'part.named_face(...).present_at on that handle.')
            return
        self._selected_face_identifier = identifier
        placement = self._ask_present_place(identifier)
        if placement is None:
            return
        edit = apply_placement(self._editor.text(), placement)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        self._editor.setText(edit.text)
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(edit.summary)
        self._run_now_after_edit()

    def _ask_present_place(self, identifier: str):
        """The Place-PMI-here form. Tests replace this seam."""
        from kenforma.ui.present_dialog import ask_present_place
        from kenforma.ui.present_place import default_text_point

        x, y, z = default_text_point(
            getattr(self, '_last_part', None), identifier)
        return ask_present_place(self, identifier, x=x, y=y, z=z)

    def _place_alias_from_menu(self) -> None:
        """Features ▸ Name this face — the selected named face."""
        self._place_alias_on_face(
            getattr(self, '_selected_face_identifier', '') or '')

    def _place_alias_on_face(self, identifier: str = '') -> None:
        """Write ``part.rename_face`` on ``identifier``."""
        from kenforma.ui.alias_emit import apply_placement
        from kenforma.ui.picking import Refusal

        identifier = identifier or getattr(
            self, '_selected_face_identifier', '') or ''
        if getattr(self._mate_result, 'assembly', None) is not None:
            self._statusbar.show_error(
                'Aliases belong on a part. Open the part, then name one.')
            return
        if not identifier:
            self._statusbar.show_error(
                'Select a named face first — Name this face writes '
                'part.rename_face on that handle.')
            return
        self._selected_face_identifier = identifier
        placement = self._ask_alias_place(identifier)
        if placement is None:
            return
        edit = apply_placement(self._editor.text(), placement)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        self._editor.setText(edit.text)
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(edit.summary)
        self._run_now_after_edit()

    def _ask_alias_place(self, identifier: str):
        """The Name-this-face form. Tests replace this seam."""
        from kenforma.ui.alias_dialog import ask_alias_place
        from kenforma.ui.alias_roles import (
            default_alias, suggest_role_aliases, taken_face_owners,
        )

        existing = self._face_alias_for(identifier)
        taken = taken_face_owners(
            identifier,
            rows=self._named_face_rows(),
            source=self._editor.text(),
        )
        kind = self._face_kind_for(identifier)
        return ask_alias_place(
            self, identifier,
            alias=existing or default_alias(
                identifier, taken=taken, kind=kind),
            suggestions=suggest_role_aliases(
                identifier, taken=taken, kind=kind),
            taken=taken,
            kind=kind,
        )

    def _named_face_rows(self) -> tuple:
        """Named-faces panel rows, or () when the panel is not loaded."""
        panel = getattr(self, '_named_face_panel', None)
        model = getattr(panel, 'model', None) if panel is not None else None
        if model is None or not hasattr(model, 'all_rows'):
            return ()
        return tuple(model.all_rows())

    def _place_nts_from_menu(self) -> None:
        """Drawing ▸ Mark as not to scale — the selected named face."""
        self._place_nts_on_face(
            getattr(self, '_selected_face_identifier', '') or '')

    def _place_nts_on_face(self, identifier: str = '') -> None:
        """Write ``not_to_scale=True`` on the last dimension on ``identifier``."""
        from kenforma.ui.nts_emit import apply_placement
        from kenforma.ui.picking import Refusal

        identifier = identifier or getattr(
            self, '_selected_face_identifier', '') or ''
        if getattr(self._mate_result, 'assembly', None) is not None:
            self._statusbar.show_error(
                'Not-to-scale belongs on a part. Open the part, then mark one.')
            return
        if not identifier:
            self._statusbar.show_error(
                'Select a named face first — Mark as not to scale writes '
                'not_to_scale=True on that handle.')
            return
        self._selected_face_identifier = identifier
        placement = self._ask_nts_place(identifier)
        if placement is None:
            return
        edit = apply_placement(self._editor.text(), placement)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        self._editor.setText(edit.text)
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(edit.summary)
        self._run_now_after_edit()

    def _ask_nts_place(self, identifier: str):
        """The Mark-as-not-to-scale form. Tests replace this seam."""
        from kenforma.ui.nts_dialog import ask_nts_place

        return ask_nts_place(self, identifier)

    def _place_sl_from_menu(self) -> None:
        """Drawing ▸ Mark as MAX / MIN — the selected named face."""
        self._place_sl_on_face(
            getattr(self, '_selected_face_identifier', '') or '')

    def _place_sl_on_face(self, identifier: str = '') -> None:
        """Write ``maximum=True`` / ``minimum=True`` on the last dimension."""
        from kenforma.ui.picking import Refusal
        from kenforma.ui.sl_emit import apply_placement

        identifier = identifier or getattr(
            self, '_selected_face_identifier', '') or ''
        if getattr(self._mate_result, 'assembly', None) is not None:
            self._statusbar.show_error(
                'Single-limit belongs on a part. Open the part, then mark one.')
            return
        if not identifier:
            self._statusbar.show_error(
                'Select a named face first — Mark as MAX / MIN writes '
                'maximum=True or minimum=True on that handle.')
            return
        self._selected_face_identifier = identifier
        placement = self._ask_sl_place(identifier)
        if placement is None:
            return
        edit = apply_placement(self._editor.text(), placement)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        self._editor.setText(edit.text)
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(edit.summary)
        self._run_now_after_edit()

    def _ask_sl_place(self, identifier: str):
        """The Mark-as-MAX/MIN form. Tests replace this seam."""
        from kenforma.ui.sl_dialog import ask_sl_place

        return ask_sl_place(self, identifier)

    def _place_nx_from_menu(self) -> None:
        """Drawing ▸ Mark as nX — the selected named face."""
        self._place_nx_on_face(
            getattr(self, '_selected_face_identifier', '') or '')

    def _place_nx_on_face(self, identifier: str = '') -> None:
        """Write ``places=N`` on the last dimension on ``identifier``."""
        from kenforma.ui.nx_emit import apply_placement
        from kenforma.ui.picking import Refusal

        identifier = identifier or getattr(
            self, '_selected_face_identifier', '') or ''
        if getattr(self._mate_result, 'assembly', None) is not None:
            self._statusbar.show_error(
                'Repetitive nX belongs on a part. Open the part, then mark one.')
            return
        if not identifier:
            self._statusbar.show_error(
                'Select a named face first — Mark as nX writes '
                'places=N on that handle.')
            return
        self._selected_face_identifier = identifier
        placement = self._ask_nx_place(identifier)
        if placement is None:
            return
        edit = apply_placement(self._editor.text(), placement)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        self._editor.setText(edit.text)
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(edit.summary)
        self._run_now_after_edit()

    def _ask_nx_place(self, identifier: str):
        """The Mark-as-nX form. Tests replace this seam."""
        from kenforma.ui.nx_dialog import ask_nx_place

        return ask_nx_place(self, identifier)

    def _place_st_from_menu(self) -> None:
        """Drawing ▸ Mark as ST — the selected named face."""
        self._place_st_on_face(
            getattr(self, '_selected_face_identifier', '') or '')

    def _place_st_on_face(self, identifier: str = '') -> None:
        """Write ``statistical=True`` on the last dimension on ``identifier``."""
        from kenforma.ui.picking import Refusal
        from kenforma.ui.st_emit import apply_placement

        identifier = identifier or getattr(
            self, '_selected_face_identifier', '') or ''
        if getattr(self._mate_result, 'assembly', None) is not None:
            self._statusbar.show_error(
                'Statistical belongs on a part. Open the part, then mark one.')
            return
        if not identifier:
            self._statusbar.show_error(
                'Select a named face first — Mark as ST writes '
                'statistical=True on that handle.')
            return
        self._selected_face_identifier = identifier
        placement = self._ask_st_place(identifier)
        if placement is None:
            return
        edit = apply_placement(self._editor.text(), placement)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        self._editor.setText(edit.text)
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(edit.summary)
        self._run_now_after_edit()

    def _ask_st_place(self, identifier: str):
        """The Mark-as-ST form. Tests replace this seam."""
        from kenforma.ui.st_dialog import ask_st_place

        return ask_st_place(self, identifier)

    def _place_al_from_menu(self) -> None:
        """Drawing ▸ Mark as arc length — the selected named face."""
        self._place_al_on_face(
            getattr(self, '_selected_face_identifier', '') or '')

    def _place_al_on_face(self, identifier: str = '') -> None:
        """Write ``arc_length=True`` on the last dimension on ``identifier``."""
        from kenforma.ui.al_emit import apply_placement
        from kenforma.ui.picking import Refusal

        identifier = identifier or getattr(
            self, '_selected_face_identifier', '') or ''
        if getattr(self._mate_result, 'assembly', None) is not None:
            self._statusbar.show_error(
                'Arc length belongs on a part. Open the part, then mark one.')
            return
        if not identifier:
            self._statusbar.show_error(
                'Select a named face first — Mark as arc length writes '
                'arc_length=True on that handle.')
            return
        self._selected_face_identifier = identifier
        placement = self._ask_al_place(identifier)
        if placement is None:
            return
        edit = apply_placement(self._editor.text(), placement)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        self._editor.setText(edit.text)
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(edit.summary)
        self._run_now_after_edit()

    def _ask_al_place(self, identifier: str):
        """The Mark-as-arc-length form. Tests replace this seam."""
        from kenforma.ui.al_dialog import ask_al_place

        return ask_al_place(self, identifier)

    def _place_sph_from_menu(self) -> None:
        """Drawing ▸ Mark as spherical — the selected named face."""
        self._place_sph_on_face(
            getattr(self, '_selected_face_identifier', '') or '')

    def _place_sph_on_face(self, identifier: str = '') -> None:
        """Write ``spherical=True`` on the last dimension on ``identifier``."""
        from kenforma.ui.picking import Refusal
        from kenforma.ui.sph_emit import apply_placement

        identifier = identifier or getattr(
            self, '_selected_face_identifier', '') or ''
        if getattr(self._mate_result, 'assembly', None) is not None:
            self._statusbar.show_error(
                'Spherical belongs on a part. Open the part, then mark one.')
            return
        if not identifier:
            self._statusbar.show_error(
                'Select a named face first — Mark as spherical writes '
                'spherical=True on that handle.')
            return
        self._selected_face_identifier = identifier
        placement = self._ask_sph_place(identifier)
        if placement is None:
            return
        edit = apply_placement(self._editor.text(), placement)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        self._editor.setText(edit.text)
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(edit.summary)
        self._run_now_after_edit()

    def _ask_sph_place(self, identifier: str):
        """The Mark-as-spherical form. Tests replace this seam."""
        from kenforma.ui.sph_dialog import ask_sph_place

        return ask_sph_place(self, identifier)

    def _place_cr_from_menu(self) -> None:
        """Drawing ▸ Mark as CR — the selected named face."""
        self._place_cr_on_face(
            getattr(self, '_selected_face_identifier', '') or '')

    def _place_cr_on_face(self, identifier: str = '') -> None:
        """Write ``controlled_radius=True`` on the last dimension on ``identifier``."""
        from kenforma.ui.cr_emit import apply_placement
        from kenforma.ui.picking import Refusal

        identifier = identifier or getattr(
            self, '_selected_face_identifier', '') or ''
        if getattr(self._mate_result, 'assembly', None) is not None:
            self._statusbar.show_error(
                'CR belongs on a part. Open the part, then mark one.')
            return
        if not identifier:
            self._statusbar.show_error(
                'Select a named face first — Mark as CR writes '
                'controlled_radius=True on that handle.')
            return
        self._selected_face_identifier = identifier
        placement = self._ask_cr_place(identifier)
        if placement is None:
            return
        edit = apply_placement(self._editor.text(), placement)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        self._editor.setText(edit.text)
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(edit.summary)
        self._run_now_after_edit()

    def _ask_cr_place(self, identifier: str):
        """The Mark-as-CR form. Tests replace this seam."""
        from kenforma.ui.cr_dialog import ask_cr_place

        return ask_cr_place(self, identifier)

    def _place_sq_from_menu(self) -> None:
        """Drawing ▸ Mark as square — the selected named face."""
        self._place_sq_on_face(
            getattr(self, '_selected_face_identifier', '') or '')

    def _place_sq_on_face(self, identifier: str = '') -> None:
        """Write ``square=True`` on the last dimension on ``identifier``."""
        from kenforma.ui.picking import Refusal
        from kenforma.ui.sq_emit import apply_placement

        identifier = identifier or getattr(
            self, '_selected_face_identifier', '') or ''
        if getattr(self._mate_result, 'assembly', None) is not None:
            self._statusbar.show_error(
                'Square belongs on a part. Open the part, then mark one.')
            return
        if not identifier:
            self._statusbar.show_error(
                'Select a named face first — Mark as square writes '
                'square=True on that handle.')
            return
        self._selected_face_identifier = identifier
        placement = self._ask_sq_place(identifier)
        if placement is None:
            return
        edit = apply_placement(self._editor.text(), placement)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        self._editor.setText(edit.text)
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(edit.summary)
        self._run_now_after_edit()

    def _ask_sq_place(self, identifier: str):
        """The Mark-as-square form. Tests replace this seam."""
        from kenforma.ui.sq_dialog import ask_sq_place

        return ask_sq_place(self, identifier)

    def _place_dp_from_menu(self) -> None:
        """Drawing ▸ Mark as deep — the selected named face."""
        self._place_dp_on_face(
            getattr(self, '_selected_face_identifier', '') or '')

    def _place_dp_on_face(self, identifier: str = '') -> None:
        """Write ``depth=True`` on the last dimension on ``identifier``."""
        from kenforma.ui.dp_emit import apply_placement
        from kenforma.ui.picking import Refusal

        identifier = identifier or getattr(
            self, '_selected_face_identifier', '') or ''
        if getattr(self._mate_result, 'assembly', None) is not None:
            self._statusbar.show_error(
                'Deep belongs on a part. Open the part, then mark one.')
            return
        if not identifier:
            self._statusbar.show_error(
                'Select a named face first — Mark as deep writes '
                'depth=True on that handle.')
            return
        self._selected_face_identifier = identifier
        placement = self._ask_dp_place(identifier)
        if placement is None:
            return
        edit = apply_placement(self._editor.text(), placement)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        self._editor.setText(edit.text)
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(edit.summary)
        self._run_now_after_edit()

    def _ask_dp_place(self, identifier: str):
        """The Mark-as-deep form. Tests replace this seam."""
        from kenforma.ui.dp_dialog import ask_dp_place

        return ask_dp_place(self, identifier)

    def _place_cb_from_menu(self) -> None:
        """Drawing ▸ Mark as counterbore — the selected named face."""
        self._place_cb_on_face(
            getattr(self, '_selected_face_identifier', '') or '')

    def _place_cb_on_face(self, identifier: str = '') -> None:
        """Write ``counterbore=True`` on the last dimension on ``identifier``."""
        from kenforma.ui.cb_emit import apply_placement
        from kenforma.ui.picking import Refusal

        identifier = identifier or getattr(
            self, '_selected_face_identifier', '') or ''
        if getattr(self._mate_result, 'assembly', None) is not None:
            self._statusbar.show_error(
                'Counterbore belongs on a part. Open the part, then mark one.')
            return
        if not identifier:
            self._statusbar.show_error(
                'Select a named face first — Mark as counterbore writes '
                'counterbore=True on that handle.')
            return
        self._selected_face_identifier = identifier
        placement = self._ask_cb_place(identifier)
        if placement is None:
            return
        edit = apply_placement(self._editor.text(), placement)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        self._editor.setText(edit.text)
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(edit.summary)
        self._run_now_after_edit()

    def _ask_cb_place(self, identifier: str):
        """The Mark-as-counterbore form. Tests replace this seam."""
        from kenforma.ui.cb_dialog import ask_cb_place

        return ask_cb_place(self, identifier)

    def _place_cs_from_menu(self) -> None:
        """Drawing ▸ Mark as countersink — the selected named face."""
        self._place_cs_on_face(
            getattr(self, '_selected_face_identifier', '') or '')

    def _place_cs_on_face(self, identifier: str = '') -> None:
        """Write ``countersink=True`` on the last dimension on ``identifier``."""
        from kenforma.ui.cs_emit import apply_placement
        from kenforma.ui.picking import Refusal

        identifier = identifier or getattr(
            self, '_selected_face_identifier', '') or ''
        if getattr(self._mate_result, 'assembly', None) is not None:
            self._statusbar.show_error(
                'Countersink belongs on a part. Open the part, then mark one.')
            return
        if not identifier:
            self._statusbar.show_error(
                'Select a named face first — Mark as countersink writes '
                'countersink=True on that handle.')
            return
        self._selected_face_identifier = identifier
        placement = self._ask_cs_place(identifier)
        if placement is None:
            return
        edit = apply_placement(self._editor.text(), placement)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        self._editor.setText(edit.text)
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(edit.summary)
        self._run_now_after_edit()

    def _ask_cs_place(self, identifier: str):
        """The Mark-as-countersink form. Tests replace this seam."""
        from kenforma.ui.cs_dialog import ask_cs_place

        return ask_cs_place(self, identifier)

    def _place_sf_from_menu(self) -> None:
        """Drawing ▸ Mark as spotface — the selected named face."""
        self._place_sf_on_face(
            getattr(self, '_selected_face_identifier', '') or '')

    def _place_sf_on_face(self, identifier: str = '') -> None:
        """Write ``spotface=True`` on the last dimension on ``identifier``."""
        from kenforma.ui.sf_emit import apply_placement
        from kenforma.ui.picking import Refusal

        identifier = identifier or getattr(
            self, '_selected_face_identifier', '') or ''
        if getattr(self._mate_result, 'assembly', None) is not None:
            self._statusbar.show_error(
                'Spotface belongs on a part. Open the part, then mark one.')
            return
        if not identifier:
            self._statusbar.show_error(
                'Select a named face first — Mark as spotface writes '
                'spotface=True on that handle.')
            return
        self._selected_face_identifier = identifier
        placement = self._ask_sf_place(identifier)
        if placement is None:
            return
        edit = apply_placement(self._editor.text(), placement)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        self._editor.setText(edit.text)
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(edit.summary)
        self._run_now_after_edit()

    def _ask_sf_place(self, identifier: str):
        """The Mark-as-spotface form. Tests replace this seam."""
        from kenforma.ui.sf_dialog import ask_sf_place

        return ask_sf_place(self, identifier)

    def _place_tp_from_menu(self) -> None:
        """Drawing ▸ Mark as taper — the selected named face."""
        self._place_tp_on_face(
            getattr(self, '_selected_face_identifier', '') or '')

    def _place_tp_on_face(self, identifier: str = '') -> None:
        """Write ``taper=True`` on the last dimension on ``identifier``."""
        from kenforma.ui.tp_emit import apply_placement
        from kenforma.ui.picking import Refusal

        identifier = identifier or getattr(
            self, '_selected_face_identifier', '') or ''
        if getattr(self._mate_result, 'assembly', None) is not None:
            self._statusbar.show_error(
                'Taper belongs on a part. Open the part, then mark one.')
            return
        if not identifier:
            self._statusbar.show_error(
                'Select a named face first — Mark as taper writes '
                'taper=True on that handle.')
            return
        self._selected_face_identifier = identifier
        placement = self._ask_tp_place(identifier)
        if placement is None:
            return
        edit = apply_placement(self._editor.text(), placement)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        self._editor.setText(edit.text)
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(edit.summary)
        self._run_now_after_edit()

    def _ask_tp_place(self, identifier: str):
        """The Mark-as-taper form. Tests replace this seam."""
        from kenforma.ui.tp_dialog import ask_tp_place

        return ask_tp_place(self, identifier)

    def _place_slo_from_menu(self) -> None:
        """Drawing ▸ Mark as slope — the selected named face."""
        self._place_slo_on_face(
            getattr(self, '_selected_face_identifier', '') or '')

    def _place_slo_on_face(self, identifier: str = '') -> None:
        """Write ``slope=True`` on the last dimension on ``identifier``."""
        from kenforma.ui.slo_emit import apply_placement
        from kenforma.ui.picking import Refusal

        identifier = identifier or getattr(
            self, '_selected_face_identifier', '') or ''
        if getattr(self._mate_result, 'assembly', None) is not None:
            self._statusbar.show_error(
                'Slope belongs on a part. Open the part, then mark one.')
            return
        if not identifier:
            self._statusbar.show_error(
                'Select a named face first — Mark as slope writes '
                'slope=True on that handle.')
            return
        self._selected_face_identifier = identifier
        placement = self._ask_slo_place(identifier)
        if placement is None:
            return
        edit = apply_placement(self._editor.text(), placement)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        self._editor.setText(edit.text)
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(edit.summary)
        self._run_now_after_edit()

    def _ask_slo_place(self, identifier: str):
        """The Mark-as-slope form. Tests replace this seam."""
        from kenforma.ui.slo_dialog import ask_slo_place

        return ask_slo_place(self, identifier)

    def _place_chf_from_menu(self) -> None:
        """Drawing ▸ Mark as chamfer — the selected named face."""
        self._place_chf_on_face(
            getattr(self, '_selected_face_identifier', '') or '')

    def _place_chf_on_face(self, identifier: str = '') -> None:
        """Write ``chamfer=True`` on the last dimension on ``identifier``."""
        from kenforma.ui.chf_emit import apply_placement
        from kenforma.ui.picking import Refusal

        identifier = identifier or getattr(
            self, '_selected_face_identifier', '') or ''
        if getattr(self._mate_result, 'assembly', None) is not None:
            self._statusbar.show_error(
                'Chamfer belongs on a part. Open the part, then mark one.')
            return
        if not identifier:
            self._statusbar.show_error(
                'Select a named face first — Mark as chamfer writes '
                'chamfer=True on that handle.')
            return
        self._selected_face_identifier = identifier
        placement = self._ask_chf_place(identifier)
        if placement is None:
            return
        edit = apply_placement(self._editor.text(), placement)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        self._editor.setText(edit.text)
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(edit.summary)
        self._run_now_after_edit()

    def _ask_chf_place(self, identifier: str):
        """The Mark-as-chamfer form. Tests replace this seam."""
        from kenforma.ui.chf_dialog import ask_chf_place

        return ask_chf_place(self, identifier)

    def _place_thr_from_menu(self) -> None:
        """Drawing ▸ Mark as thru — the selected named face."""
        self._place_thr_on_face(
            getattr(self, '_selected_face_identifier', '') or '')

    def _place_thr_on_face(self, identifier: str = '') -> None:
        """Write ``thru=True`` on the last dimension on ``identifier``."""
        from kenforma.ui.picking import Refusal
        from kenforma.ui.thr_emit import apply_placement

        identifier = identifier or getattr(
            self, '_selected_face_identifier', '') or ''
        if getattr(self._mate_result, 'assembly', None) is not None:
            self._statusbar.show_error(
                'Thru belongs on a part. Open the part, then mark one.')
            return
        if not identifier:
            self._statusbar.show_error(
                'Select a named face first — Mark as thru writes '
                'thru=True on that handle.')
            return
        self._selected_face_identifier = identifier
        placement = self._ask_thr_place(identifier)
        if placement is None:
            return
        edit = apply_placement(self._editor.text(), placement)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        self._editor.setText(edit.text)
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(edit.summary)
        self._run_now_after_edit()

    def _ask_thr_place(self, identifier: str):
        """The Mark-as-thru form. Tests replace this seam."""
        from kenforma.ui.thr_dialog import ask_thr_place

        return ask_thr_place(self, identifier)

    def _place_typ_from_menu(self) -> None:
        """Drawing ▸ Mark as TYP — the selected named face."""
        self._place_typ_on_face(
            getattr(self, '_selected_face_identifier', '') or '')

    def _place_typ_on_face(self, identifier: str = '') -> None:
        """Write ``typical=True`` on the last dimension on ``identifier``."""
        from kenforma.ui.picking import Refusal
        from kenforma.ui.typ_emit import apply_placement

        identifier = identifier or getattr(
            self, '_selected_face_identifier', '') or ''
        if getattr(self._mate_result, 'assembly', None) is not None:
            self._statusbar.show_error(
                'TYP belongs on a part. Open the part, then mark one.')
            return
        if not identifier:
            self._statusbar.show_error(
                'Select a named face first — Mark as TYP writes '
                'typical=True on that handle.')
            return
        self._selected_face_identifier = identifier
        placement = self._ask_typ_place(identifier)
        if placement is None:
            return
        edit = apply_placement(self._editor.text(), placement)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        self._editor.setText(edit.text)
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(edit.summary)
        self._run_now_after_edit()

    def _ask_typ_place(self, identifier: str):
        """The Mark-as-TYP form. Tests replace this seam."""
        from kenforma.ui.typ_dialog import ask_typ_place

        return ask_typ_place(self, identifier)

    def _place_eqsp_from_menu(self) -> None:
        """Drawing ▸ Mark as EQ SP — the selected named face."""
        self._place_eqsp_on_face(
            getattr(self, '_selected_face_identifier', '') or '')

    def _place_eqsp_on_face(self, identifier: str = '') -> None:
        """Write ``equally_spaced=True`` on the last dimension on ``identifier``."""
        from kenforma.ui.picking import Refusal
        from kenforma.ui.eqsp_emit import apply_placement

        identifier = identifier or getattr(
            self, '_selected_face_identifier', '') or ''
        if getattr(self._mate_result, 'assembly', None) is not None:
            self._statusbar.show_error(
                'EQ SP belongs on a part. Open the part, then mark one.')
            return
        if not identifier:
            self._statusbar.show_error(
                'Select a named face first — Mark as EQ SP writes '
                'equally_spaced=True on that handle.')
            return
        self._selected_face_identifier = identifier
        placement = self._ask_eqsp_place(identifier)
        if placement is None:
            return
        edit = apply_placement(self._editor.text(), placement)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        self._editor.setText(edit.text)
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(edit.summary)
        self._run_now_after_edit()

    def _ask_eqsp_place(self, identifier: str):
        """The Mark-as-EQ-SP form. Tests replace this seam."""
        from kenforma.ui.eqsp_dialog import ask_eqsp_place

        return ask_eqsp_place(self, identifier)

    def _place_cf_from_menu(self) -> None:
        """Drawing ▸ Mark as CF — the selected named face."""
        self._place_cf_on_face(
            getattr(self, '_selected_face_identifier', '') or '')

    def _place_cf_on_face(self, identifier: str = '') -> None:
        """Write ``continuous_feature=True`` on the last dimension on ``identifier``."""
        from kenforma.ui.picking import Refusal
        from kenforma.ui.cf_emit import apply_placement

        identifier = identifier or getattr(
            self, '_selected_face_identifier', '') or ''
        if getattr(self._mate_result, 'assembly', None) is not None:
            self._statusbar.show_error(
                'CF belongs on a part. Open the part, then mark one.')
            return
        if not identifier:
            self._statusbar.show_error(
                'Select a named face first — Mark as CF writes '
                'continuous_feature=True on that handle.')
            return
        self._selected_face_identifier = identifier
        placement = self._ask_cf_place(identifier)
        if placement is None:
            return
        edit = apply_placement(self._editor.text(), placement)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        self._editor.setText(edit.text)
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(edit.summary)
        self._run_now_after_edit()

    def _ask_cf_place(self, identifier: str):
        """The Mark-as-CF form. Tests replace this seam."""
        from kenforma.ui.cf_dialog import ask_cf_place

        return ask_cf_place(self, identifier)

    def _place_btw_from_menu(self) -> None:
        """Drawing ▸ Mark as between — the selected named face."""
        self._place_btw_on_face(
            getattr(self, '_selected_face_identifier', '') or '')

    def _place_btw_on_face(self, identifier: str = '') -> None:
        """Write ``between=True`` on the last dimension on ``identifier``."""
        from kenforma.ui.picking import Refusal
        from kenforma.ui.btw_emit import apply_placement

        identifier = identifier or getattr(
            self, '_selected_face_identifier', '') or ''
        if getattr(self._mate_result, 'assembly', None) is not None:
            self._statusbar.show_error(
                'Between belongs on a part. Open the part, then mark one.')
            return
        if not identifier:
            self._statusbar.show_error(
                'Select a named face first — Mark as between writes '
                'between=True on that handle.')
            return
        self._selected_face_identifier = identifier
        placement = self._ask_btw_place(identifier)
        if placement is None:
            return
        edit = apply_placement(self._editor.text(), placement)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        self._editor.setText(edit.text)
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(edit.summary)
        self._run_now_after_edit()

    def _ask_btw_place(self, identifier: str):
        """The Mark-as-between form. Tests replace this seam."""
        from kenforma.ui.btw_dialog import ask_btw_place

        return ask_btw_place(self, identifier)

    def _place_aa_from_menu(self) -> None:
        """Drawing ▸ Mark as all around — the selected named face."""
        self._place_aa_on_face(
            getattr(self, '_selected_face_identifier', '') or '')

    def _place_aa_on_face(self, identifier: str = '') -> None:
        """Write ``all_around=True`` on the last dimension on ``identifier``."""
        from kenforma.ui.picking import Refusal
        from kenforma.ui.aa_emit import apply_placement

        identifier = identifier or getattr(
            self, '_selected_face_identifier', '') or ''
        if getattr(self._mate_result, 'assembly', None) is not None:
            self._statusbar.show_error(
                'All around belongs on a part. Open the part, then mark one.')
            return
        if not identifier:
            self._statusbar.show_error(
                'Select a named face first — Mark as all around writes '
                'all_around=True on that handle.')
            return
        self._selected_face_identifier = identifier
        placement = self._ask_aa_place(identifier)
        if placement is None:
            return
        edit = apply_placement(self._editor.text(), placement)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        self._editor.setText(edit.text)
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(edit.summary)
        self._run_now_after_edit()

    def _ask_aa_place(self, identifier: str):
        """The Mark-as-all-around form. Tests replace this seam."""
        from kenforma.ui.aa_dialog import ask_aa_place

        return ask_aa_place(self, identifier)

    def _place_ao_from_menu(self) -> None:
        """Drawing ▸ Mark as all over — the selected named face."""
        self._place_ao_on_face(
            getattr(self, '_selected_face_identifier', '') or '')

    def _place_ao_on_face(self, identifier: str = '') -> None:
        """Write ``all_over=True`` on the last dimension on ``identifier``."""
        from kenforma.ui.picking import Refusal
        from kenforma.ui.ao_emit import apply_placement

        identifier = identifier or getattr(
            self, '_selected_face_identifier', '') or ''
        if getattr(self._mate_result, 'assembly', None) is not None:
            self._statusbar.show_error(
                'All over belongs on a part. Open the part, then mark one.')
            return
        if not identifier:
            self._statusbar.show_error(
                'Select a named face first — Mark as all over writes '
                'all_over=True on that handle.')
            return
        self._selected_face_identifier = identifier
        placement = self._ask_ao_place(identifier)
        if placement is None:
            return
        edit = apply_placement(self._editor.text(), placement)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        self._editor.setText(edit.text)
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(edit.summary)
        self._run_now_after_edit()

    def _ask_ao_place(self, identifier: str):
        """The Mark-as-all-over form. Tests replace this seam."""
        from kenforma.ui.ao_dialog import ask_ao_place

        return ask_ao_place(self, identifier)

    def _place_le_from_menu(self) -> None:
        """Drawing ▸ Mark as leader-elbow — the selected named face."""
        self._place_le_on_face(
            getattr(self, '_selected_face_identifier', '') or '')

    def _place_le_on_face(self, identifier: str = '') -> None:
        """Write ``all_around=True`` so the leader-elbow circle paints."""
        from kenforma.ui.picking import Refusal
        from kenforma.ui.le_emit import apply_placement

        identifier = identifier or getattr(
            self, '_selected_face_identifier', '') or ''
        if getattr(self._mate_result, 'assembly', None) is not None:
            self._statusbar.show_error(
                'Leader-elbow belongs on a part. Open the part, then mark one.')
            return
        if not identifier:
            self._statusbar.show_error(
                'Select a named face first — Mark as leader-elbow writes '
                'all_around=True on that handle.')
            return
        self._selected_face_identifier = identifier
        placement = self._ask_le_place(identifier)
        if placement is None:
            return
        edit = apply_placement(self._editor.text(), placement)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        self._editor.setText(edit.text)
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(edit.summary)
        self._run_now_after_edit()

    def _ask_le_place(self, identifier: str):
        """The Mark-as-leader-elbow form. Tests replace this seam."""
        from kenforma.ui.le_dialog import ask_le_place

        return ask_le_place(self, identifier)

    def _place_dc_from_menu(self) -> None:
        """Drawing ▸ Mark as double-circle — the selected named face."""
        self._place_dc_on_face(
            getattr(self, '_selected_face_identifier', '') or '')

    def _place_dc_on_face(self, identifier: str = '') -> None:
        """Write ``all_over=True`` so the all-over double circle paints."""
        from kenforma.ui.picking import Refusal
        from kenforma.ui.dc_emit import apply_placement

        identifier = identifier or getattr(
            self, '_selected_face_identifier', '') or ''
        if getattr(self._mate_result, 'assembly', None) is not None:
            self._statusbar.show_error(
                'Double-circle belongs on a part. Open the part, then mark one.')
            return
        if not identifier:
            self._statusbar.show_error(
                'Select a named face first — Mark as double-circle writes '
                'all_over=True on that handle.')
            return
        self._selected_face_identifier = identifier
        placement = self._ask_dc_place(identifier)
        if placement is None:
            return
        edit = apply_placement(self._editor.text(), placement)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        self._editor.setText(edit.text)
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(edit.summary)
        self._run_now_after_edit()

    def _ask_dc_place(self, identifier: str):
        """The Mark-as-double-circle form. Tests replace this seam."""
        from kenforma.ui.dc_dialog import ask_dc_place

        return ask_dc_place(self, identifier)

    def _place_cfh_from_menu(self) -> None:
        """Drawing ▸ Mark as CF hexagon — the selected named face."""
        self._place_cfh_on_face(
            getattr(self, '_selected_face_identifier', '') or '')

    def _place_cfh_on_face(self, identifier: str = '') -> None:
        """Write ``continuous_feature=True`` so the CF hexagon paints."""
        from kenforma.ui.picking import Refusal
        from kenforma.ui.cfh_emit import apply_placement

        identifier = identifier or getattr(
            self, '_selected_face_identifier', '') or ''
        if getattr(self._mate_result, 'assembly', None) is not None:
            self._statusbar.show_error(
                'CF hexagon belongs on a part. Open the part, then mark one.')
            return
        if not identifier:
            self._statusbar.show_error(
                'Select a named face first — Mark as CF hexagon writes '
                'continuous_feature=True on that handle.')
            return
        self._selected_face_identifier = identifier
        placement = self._ask_cfh_place(identifier)
        if placement is None:
            return
        edit = apply_placement(self._editor.text(), placement)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        self._editor.setText(edit.text)
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(edit.summary)
        self._run_now_after_edit()

    def _ask_cfh_place(self, identifier: str):
        """The Mark-as-CF-hexagon form. Tests replace this seam."""
        from kenforma.ui.cfh_dialog import ask_cfh_place

        return ask_cfh_place(self, identifier)

    def _place_btwe_from_menu(self) -> None:
        """Drawing ▸ Mark as between A/B — the selected named face."""
        self._place_btwe_on_face(
            getattr(self, '_selected_face_identifier', '') or '')

    def _place_btwe_on_face(self, identifier: str = '') -> None:
        """Write ``between_from`` / ``between_to`` so ↔ A/B paints."""
        from kenforma.ui.picking import Refusal
        from kenforma.ui.btwe_emit import apply_placement

        identifier = identifier or getattr(
            self, '_selected_face_identifier', '') or ''
        if getattr(self._mate_result, 'assembly', None) is not None:
            self._statusbar.show_error(
                'Between A/B belongs on a part. Open the part, then mark one.')
            return
        if not identifier:
            self._statusbar.show_error(
                'Select a named face first — Mark as between A/B writes '
                'between_from / between_to on that handle.')
            return
        self._selected_face_identifier = identifier
        placement = self._ask_btwe_place(identifier)
        if placement is None:
            return
        edit = apply_placement(self._editor.text(), placement)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        self._editor.setText(edit.text)
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(edit.summary)
        self._run_now_after_edit()

    def _ask_btwe_place(self, identifier: str):
        """The Mark-as-between-A/B form. Tests replace this seam."""
        from kenforma.ui.btwe_dialog import ask_btwe_place

        return ask_btwe_place(self, identifier)

    def _place_dtt_from_menu(self) -> None:
        """Drawing ▸ Mark as datum target — the selected named face."""
        self._place_dtt_on_face(
            getattr(self, '_selected_face_identifier', '') or '')

    def _place_dtt_on_face(self, identifier: str = '') -> None:
        """Write ``part.named_face(...).datum_target`` on ``identifier``."""
        from kenforma.ui.dtt_emit import apply_placement
        from kenforma.ui.picking import Refusal

        identifier = identifier or getattr(
            self, '_selected_face_identifier', '') or ''
        if getattr(self._mate_result, 'assembly', None) is not None:
            self._statusbar.show_error(
                'Datum targets belong on a part. Open the part, then mark one.')
            return
        if not identifier:
            self._statusbar.show_error(
                'Select a named face first — Mark as datum target writes '
                'part.named_face(...).datum_target on that handle.')
            return
        self._selected_face_identifier = identifier
        placement = self._ask_dtt_place(identifier)
        if placement is None:
            return
        edit = apply_placement(self._editor.text(), placement)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        self._editor.setText(edit.text)
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(edit.summary)
        self._run_now_after_edit()

    def _ask_dtt_place(self, identifier: str):
        """The Mark-as-datum-target form. Tests replace this seam."""
        from kenforma.ui.dtt_dialog import ask_dtt_place
        from kenforma.ui.dtt_emit import used_indexes
        from kenforma.ui.dtt_place import next_target_index

        index = next_target_index(used_indexes(self._editor.text(), identifier))
        return ask_dtt_place(self, identifier, index=index)

    def _place_cfc_from_menu(self) -> None:
        """Drawing ▸ Mark as composite FCF — the selected named face."""
        self._place_cfc_on_face(
            getattr(self, '_selected_face_identifier', '') or '')

    def _place_cfc_on_face(self, identifier: str = '') -> None:
        """Write ``composite=`` so the stacked FCF paints."""
        from kenforma.ui.cfc_emit import apply_placement
        from kenforma.ui.picking import Refusal

        identifier = identifier or getattr(
            self, '_selected_face_identifier', '') or ''
        if getattr(self._mate_result, 'assembly', None) is not None:
            self._statusbar.show_error(
                'Composite FCF belongs on a part. Open the part, then mark one.')
            return
        if not identifier:
            self._statusbar.show_error(
                'Select a named face first — Mark as composite FCF writes '
                'composite= on the last tolerance on that handle.')
            return
        self._selected_face_identifier = identifier
        placement = self._ask_cfc_place(identifier)
        if placement is None:
            return
        edit = apply_placement(self._editor.text(), placement)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        self._editor.setText(edit.text)
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(edit.summary)
        self._run_now_after_edit()

    def _ask_cfc_place(self, identifier: str):
        """The Mark-as-composite-FCF form. Tests replace this seam."""
        from kenforma.ui.cfc_dialog import ask_cfc_place
        from kenforma.ui.cfc_emit import default_lower_zone, last_tolerance_hint

        hint = last_tolerance_hint(self._editor.text(), identifier)
        return ask_cfc_place(
            self, identifier,
            zone=default_lower_zone(hint.zone),
            diametral=hint.diametral,
            datums=hint.datums[:1],
            upper=hint.zone,
        )

    def _place_mdt_from_menu(self) -> None:
        """Drawing ▸ Mark as movable datum target — the selected named face."""
        self._place_mdt_on_face(
            getattr(self, '_selected_face_identifier', '') or '')

    def _place_mdt_on_face(self, identifier: str = '') -> None:
        """Write ``datum_target(..., movable=True)`` on ``identifier``."""
        from kenforma.ui.mdt_emit import apply_placement
        from kenforma.ui.picking import Refusal

        identifier = identifier or getattr(
            self, '_selected_face_identifier', '') or ''
        if getattr(self._mate_result, 'assembly', None) is not None:
            self._statusbar.show_error(
                'Movable datum targets belong on a part. Open the part, '
                'then mark one.')
            return
        if not identifier:
            self._statusbar.show_error(
                'Select a named face first — Mark as movable datum '
                'target writes part.named_face(...).datum_target(..., '
                'movable=True) on that handle.')
            return
        self._selected_face_identifier = identifier
        placement = self._ask_mdt_place(identifier)
        if placement is None:
            return
        edit = apply_placement(self._editor.text(), placement)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        self._editor.setText(edit.text)
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(edit.summary)
        self._run_now_after_edit()

    def _ask_mdt_place(self, identifier: str):
        """The Mark-as-movable-datum-target form. Tests replace this seam."""
        from kenforma.ui.dtt_emit import used_indexes
        from kenforma.ui.dtt_place import next_target_index
        from kenforma.ui.mdt_dialog import ask_mdt_place

        index = next_target_index(used_indexes(self._editor.text(), identifier))
        return ask_mdt_place(self, identifier, index=index)

    def _place_env_from_menu(self) -> None:
        """Drawing ▸ Mark as envelope — the selected named face."""
        self._place_env_on_face(
            getattr(self, '_selected_face_identifier', '') or '')

    def _place_env_on_face(self, identifier: str = '') -> None:
        """Write ``envelope=True`` on the last feature-of-size dimension."""
        from kenforma.ui.env_emit import apply_placement
        from kenforma.ui.picking import Refusal

        identifier = identifier or getattr(
            self, '_selected_face_identifier', '') or ''
        if getattr(self._mate_result, 'assembly', None) is not None:
            self._statusbar.show_error(
                'Envelope belongs on a part. Open the part, then mark one.')
            return
        if not identifier:
            self._statusbar.show_error(
                'Select a named face first — Mark as envelope writes '
                'envelope=True on the last feature-of-size dimension '
                'on that handle.')
            return
        self._selected_face_identifier = identifier
        placement = self._ask_env_place(identifier)
        if placement is None:
            return
        edit = apply_placement(self._editor.text(), placement)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        self._editor.setText(edit.text)
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(edit.summary)
        self._run_now_after_edit()

    def _ask_env_place(self, identifier: str):
        """The Mark-as-envelope form. Tests replace this seam."""
        from kenforma.ui.env_dialog import ask_env_place

        return ask_env_place(self, identifier)

    def _place_fs_from_menu(self) -> None:
        """Drawing ▸ Mark as free state — the selected named face."""
        self._place_fs_on_face(
            getattr(self, '_selected_face_identifier', '') or '')

    def _place_fs_on_face(self, identifier: str = '') -> None:
        """Write ``free_state=True`` on the last size or angle."""
        from kenforma.ui.fs_emit import apply_placement
        from kenforma.ui.picking import Refusal

        identifier = identifier or getattr(
            self, '_selected_face_identifier', '') or ''
        if getattr(self._mate_result, 'assembly', None) is not None:
            self._statusbar.show_error(
                'Free state belongs on a part. Open the part, then mark one.')
            return
        if not identifier:
            self._statusbar.show_error(
                'Select a named face first — Mark as free state writes '
                'free_state=True on the last size or angle '
                'on that handle.')
            return
        self._selected_face_identifier = identifier
        placement = self._ask_fs_place(identifier)
        if placement is None:
            return
        edit = apply_placement(self._editor.text(), placement)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        self._editor.setText(edit.text)
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(edit.summary)
        self._run_now_after_edit()

    def _ask_fs_place(self, identifier: str):
        """The Mark-as-free-state form. Tests replace this seam."""
        from kenforma.ui.fs_dialog import ask_fs_place

        return ask_fs_place(self, identifier)

    def _place_prj_from_menu(self) -> None:
        """Drawing ▸ Mark as projected — the selected named face."""
        self._place_prj_on_face(
            getattr(self, '_selected_face_identifier', '') or '')

    def _place_prj_on_face(self, identifier: str = '') -> None:
        """Write ``projected=True`` on the last size or angle."""
        from kenforma.ui.prj_emit import apply_placement
        from kenforma.ui.picking import Refusal

        identifier = identifier or getattr(
            self, '_selected_face_identifier', '') or ''
        if getattr(self._mate_result, 'assembly', None) is not None:
            self._statusbar.show_error(
                'Projected belongs on a part. Open the part, then mark one.')
            return
        if not identifier:
            self._statusbar.show_error(
                'Select a named face first — Mark as projected writes '
                'projected=True on the last size or angle '
                'on that handle.')
            return
        self._selected_face_identifier = identifier
        placement = self._ask_prj_place(identifier)
        if placement is None:
            return
        edit = apply_placement(self._editor.text(), placement)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        self._editor.setText(edit.text)
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(edit.summary)
        self._run_now_after_edit()

    def _ask_prj_place(self, identifier: str):
        """The Mark-as-projected form. Tests replace this seam."""
        from kenforma.ui.prj_dialog import ask_prj_place

        return ask_prj_place(self, identifier)

    def _place_ind_from_menu(self) -> None:
        """Drawing ▸ Mark as independency — the selected named face."""
        self._place_ind_on_face(
            getattr(self, '_selected_face_identifier', '') or '')

    def _place_ind_on_face(self, identifier: str = '') -> None:
        """Write ``independency=True`` on the last feature-of-size dimension."""
        from kenforma.ui.ind_emit import apply_placement
        from kenforma.ui.picking import Refusal

        identifier = identifier or getattr(
            self, '_selected_face_identifier', '') or ''
        if getattr(self._mate_result, 'assembly', None) is not None:
            self._statusbar.show_error(
                'Independency belongs on a part. Open the part, then mark one.')
            return
        if not identifier:
            self._statusbar.show_error(
                'Select a named face first — Mark as independency writes '
                'independency=True on the last feature-of-size dimension '
                'on that handle.')
            return
        self._selected_face_identifier = identifier
        placement = self._ask_ind_place(identifier)
        if placement is None:
            return
        edit = apply_placement(self._editor.text(), placement)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        self._editor.setText(edit.text)
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(edit.summary)
        self._run_now_after_edit()

    def _ask_ind_place(self, identifier: str):
        """The Mark-as-independency form. Tests replace this seam."""
        from kenforma.ui.ind_dialog import ask_ind_place

        return ask_ind_place(self, identifier)

    def _place_tpl_from_menu(self) -> None:
        """Drawing ▸ Mark as tangent plane — the selected named face."""
        self._place_tpl_on_face(
            getattr(self, '_selected_face_identifier', '') or '')

    def _place_tpl_on_face(self, identifier: str = '') -> None:
        """Write ``tangent_plane=True`` on the last size or angle."""
        from kenforma.ui.tpl_emit import apply_placement
        from kenforma.ui.picking import Refusal

        identifier = identifier or getattr(
            self, '_selected_face_identifier', '') or ''
        if getattr(self._mate_result, 'assembly', None) is not None:
            self._statusbar.show_error(
                'Tangent plane belongs on a part. Open the part, then mark one.')
            return
        if not identifier:
            self._statusbar.show_error(
                'Select a named face first — Mark as tangent plane writes '
                'tangent_plane=True on the last size or angle '
                'on that handle.')
            return
        self._selected_face_identifier = identifier
        placement = self._ask_tpl_place(identifier)
        if placement is None:
            return
        edit = apply_placement(self._editor.text(), placement)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        self._editor.setText(edit.text)
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(edit.summary)
        self._run_now_after_edit()

    def _ask_tpl_place(self, identifier: str):
        """The Mark-as-tangent-plane form. Tests replace this seam."""
        from kenforma.ui.tpl_dialog import ask_tpl_place

        return ask_tpl_place(self, identifier)

    def _place_udp_from_menu(self) -> None:
        """Drawing ▸ Mark as unequally disposed — the selected named face."""
        self._place_udp_on_face(
            getattr(self, '_selected_face_identifier', '') or '')

    def _place_udp_on_face(self, identifier: str = '') -> None:
        """Write ``unequally_disposed=True`` on the last size or angle."""
        from kenforma.ui.udp_emit import apply_placement
        from kenforma.ui.picking import Refusal

        identifier = identifier or getattr(
            self, '_selected_face_identifier', '') or ''
        if getattr(self._mate_result, 'assembly', None) is not None:
            self._statusbar.show_error(
                'Unequally disposed belongs on a part. Open the part, then mark one.')
            return
        if not identifier:
            self._statusbar.show_error(
                'Select a named face first — Mark as unequally disposed writes '
                'unequally_disposed=True on the last size or angle '
                'on that handle.')
            return
        self._selected_face_identifier = identifier
        placement = self._ask_udp_place(identifier)
        if placement is None:
            return
        edit = apply_placement(self._editor.text(), placement)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        self._editor.setText(edit.text)
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(edit.summary)
        self._run_now_after_edit()

    def _ask_udp_place(self, identifier: str):
        """The Mark-as-unequally-disposed form. Tests replace this seam."""
        from kenforma.ui.udp_dialog import ask_udp_place

        return ask_udp_place(self, identifier)

    def _place_trl_from_menu(self) -> None:
        """Drawing ▸ Mark as translation — the selected named face."""
        self._place_trl_on_face(
            getattr(self, '_selected_face_identifier', '') or '')

    def _place_trl_on_face(self, identifier: str = '') -> None:
        """Write ``translation=True`` on the last size or angle."""
        from kenforma.ui.trl_emit import apply_placement
        from kenforma.ui.picking import Refusal

        identifier = identifier or getattr(
            self, '_selected_face_identifier', '') or ''
        if getattr(self._mate_result, 'assembly', None) is not None:
            self._statusbar.show_error(
                'Translation belongs on a part. Open the part, then mark one.')
            return
        if not identifier:
            self._statusbar.show_error(
                'Select a named face first — Mark as translation writes '
                'translation=True on the last size or angle '
                'on that handle.')
            return
        self._selected_face_identifier = identifier
        placement = self._ask_trl_place(identifier)
        if placement is None:
            return
        edit = apply_placement(self._editor.text(), placement)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        self._editor.setText(edit.text)
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(edit.summary)
        self._run_now_after_edit()

    def _ask_trl_place(self, identifier: str):
        """The Mark-as-translation form. Tests replace this seam."""
        from kenforma.ui.trl_dialog import ask_trl_place

        return ask_trl_place(self, identifier)

    def _place_ftl_from_menu(self) -> None:
        """Drawing ▸ Mark as FCF translation — the selected named face."""
        self._place_ftl_on_face(
            getattr(self, '_selected_face_identifier', '') or '')

    def _place_ftl_on_face(self, identifier: str = '') -> None:
        """Write ``translation=True`` on the last tolerance."""
        from kenforma.ui.ftl_emit import apply_placement
        from kenforma.ui.picking import Refusal

        identifier = identifier or getattr(
            self, '_selected_face_identifier', '') or ''
        if getattr(self._mate_result, 'assembly', None) is not None:
            self._statusbar.show_error(
                'FCF translation belongs on a part. Open the part, then mark one.')
            return
        if not identifier:
            self._statusbar.show_error(
                'Select a named face first — Mark as FCF translation writes '
                'translation=True on the last tolerance '
                'on that handle.')
            return
        self._selected_face_identifier = identifier
        placement = self._ask_ftl_place(identifier)
        if placement is None:
            return
        edit = apply_placement(self._editor.text(), placement)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        self._editor.setText(edit.text)
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(edit.summary)
        self._run_now_after_edit()

    def _ask_ftl_place(self, identifier: str):
        """The Mark-as-FCF-translation form. Tests replace this seam."""
        from kenforma.ui.ftl_dialog import ask_ftl_place

        return ask_ftl_place(self, identifier)

    def _place_fud_from_menu(self) -> None:
        """Drawing ▸ Mark as FCF unequally disposed — the selected named face."""
        self._place_fud_on_face(
            getattr(self, '_selected_face_identifier', '') or '')

    def _place_fud_on_face(self, identifier: str = '') -> None:
        """Write ``unequally_disposed=True`` on the last tolerance."""
        from kenforma.ui.fud_emit import apply_placement
        from kenforma.ui.picking import Refusal

        identifier = identifier or getattr(
            self, '_selected_face_identifier', '') or ''
        if getattr(self._mate_result, 'assembly', None) is not None:
            self._statusbar.show_error(
                'FCF unequally disposed belongs on a part. '
                'Open the part, then mark one.')
            return
        if not identifier:
            self._statusbar.show_error(
                'Select a named face first — Mark as FCF unequally '
                'disposed writes unequally_disposed=True on the last '
                'tolerance on that handle.')
            return
        self._selected_face_identifier = identifier
        placement = self._ask_fud_place(identifier)
        if placement is None:
            return
        edit = apply_placement(self._editor.text(), placement)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        self._editor.setText(edit.text)
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(edit.summary)
        self._run_now_after_edit()

    def _ask_fud_place(self, identifier: str):
        """The Mark-as-FCF-unequally-disposed form. Tests replace this seam."""
        from kenforma.ui.fud_dialog import ask_fud_place

        return ask_fud_place(self, identifier)

    def _place_fudo_from_menu(self) -> None:
        """Drawing ▸ Mark as FCF unequally disposed offset — selected face."""
        self._place_fudo_on_face(
            getattr(self, '_selected_face_identifier', '') or '')

    def _place_fudo_on_face(self, identifier: str = '') -> None:
        """Write ``unequally_disposed_offset=`` on the last tolerance."""
        from kenforma.ui.fudo_emit import apply_placement
        from kenforma.ui.picking import Refusal

        identifier = identifier or getattr(
            self, '_selected_face_identifier', '') or ''
        if getattr(self._mate_result, 'assembly', None) is not None:
            self._statusbar.show_error(
                'FCF unequally disposed offset belongs on a part. '
                'Open the part, then mark one.')
            return
        if not identifier:
            self._statusbar.show_error(
                'Select a named face first — Mark as FCF unequally '
                'disposed offset writes unequally_disposed_offset= '
                'on the last tolerance on that handle.')
            return
        self._selected_face_identifier = identifier
        placement = self._ask_fudo_place(identifier)
        if placement is None:
            return
        edit = apply_placement(self._editor.text(), placement)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        self._editor.setText(edit.text)
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(edit.summary)
        self._run_now_after_edit()

    def _ask_fudo_place(self, identifier: str):
        """The Mark-as-FCF-unequally-disposed-offset form. Tests replace this."""
        from kenforma.ui.fudo_dialog import ask_fudo_place

        return ask_fudo_place(self, identifier)

    def _place_ftp_from_menu(self) -> None:
        """Drawing ▸ Mark as FCF tangent plane — the selected named face."""
        self._place_ftp_on_face(
            getattr(self, '_selected_face_identifier', '') or '')

    def _place_ftp_on_face(self, identifier: str = '') -> None:
        """Write ``tangent_plane=True`` on the last tolerance."""
        from kenforma.ui.ftp_emit import apply_placement
        from kenforma.ui.picking import Refusal

        identifier = identifier or getattr(
            self, '_selected_face_identifier', '') or ''
        if getattr(self._mate_result, 'assembly', None) is not None:
            self._statusbar.show_error(
                'FCF tangent plane belongs on a part. '
                'Open the part, then mark one.')
            return
        if not identifier:
            self._statusbar.show_error(
                'Select a named face first — Mark as FCF tangent '
                'plane writes tangent_plane=True on the last '
                'tolerance on that handle.')
            return
        self._selected_face_identifier = identifier
        placement = self._ask_ftp_place(identifier)
        if placement is None:
            return
        edit = apply_placement(self._editor.text(), placement)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        self._editor.setText(edit.text)
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(edit.summary)
        self._run_now_after_edit()

    def _ask_ftp_place(self, identifier: str):
        """The Mark-as-FCF-tangent-plane form. Tests replace this seam."""
        from kenforma.ui.ftp_dialog import ask_ftp_place

        return ask_ftp_place(self, identifier)

    def _place_fdv_from_menu(self) -> None:
        """Drawing ▸ Mark as FCF derived — the selected named face."""
        self._place_fdv_on_face(
            getattr(self, '_selected_face_identifier', '') or '')

    def _place_fdv_on_face(self, identifier: str = '') -> None:
        """Write ``derived=True`` on the last tolerance."""
        from kenforma.ui.fdv_emit import apply_placement
        from kenforma.ui.picking import Refusal

        identifier = identifier or getattr(
            self, '_selected_face_identifier', '') or ''
        if getattr(self._mate_result, 'assembly', None) is not None:
            self._statusbar.show_error(
                'FCF derived belongs on a part. '
                'Open the part, then mark one.')
            return
        if not identifier:
            self._statusbar.show_error(
                'Select a named face first — Mark as FCF derived '
                'writes derived=True on the last '
                'tolerance on that handle.')
            return
        self._selected_face_identifier = identifier
        placement = self._ask_fdv_place(identifier)
        if placement is None:
            return
        edit = apply_placement(self._editor.text(), placement)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        self._editor.setText(edit.text)
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(edit.summary)
        self._run_now_after_edit()

    def _ask_fdv_place(self, identifier: str):
        """The Mark-as-FCF-derived form. Tests replace this seam."""
        from kenforma.ui.fdv_dialog import ask_fdv_place

        return ask_fdv_place(self, identifier)

    def _place_fub_from_menu(self) -> None:
        """Drawing ▸ Mark as FCF unit-basis — the selected named face."""
        self._place_fub_on_face(
            getattr(self, '_selected_face_identifier', '') or '')

    def _place_fub_on_face(self, identifier: str = '') -> None:
        """Write ``unit_basis=True`` on the last tolerance."""
        from kenforma.ui.fub_emit import apply_placement
        from kenforma.ui.picking import Refusal

        identifier = identifier or getattr(
            self, '_selected_face_identifier', '') or ''
        if getattr(self._mate_result, 'assembly', None) is not None:
            self._statusbar.show_error(
                'FCF unit-basis belongs on a part. '
                'Open the part, then mark one.')
            return
        if not identifier:
            self._statusbar.show_error(
                'Select a named face first — Mark as FCF unit-basis '
                'writes unit_basis=True on the last '
                'tolerance on that handle.')
            return
        self._selected_face_identifier = identifier
        placement = self._ask_fub_place(identifier)
        if placement is None:
            return
        edit = apply_placement(self._editor.text(), placement)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        self._editor.setText(edit.text)
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(edit.summary)
        self._run_now_after_edit()

    def _ask_fub_place(self, identifier: str):
        """The Mark-as-FCF-unit-basis form. Tests replace this seam."""
        from kenforma.ui.fub_dialog import ask_fub_place

        return ask_fub_place(self, identifier)

    def _place_fav_from_menu(self) -> None:
        """Drawing ▸ Mark as FCF average — the selected named face."""
        self._place_fav_on_face(
            getattr(self, '_selected_face_identifier', '') or '')

    def _place_fav_on_face(self, identifier: str = '') -> None:
        """Write ``average=True`` on the last tolerance."""
        from kenforma.ui.fav_emit import apply_placement
        from kenforma.ui.picking import Refusal

        identifier = identifier or getattr(
            self, '_selected_face_identifier', '') or ''
        if getattr(self._mate_result, 'assembly', None) is not None:
            self._statusbar.show_error(
                'FCF average belongs on a part. '
                'Open the part, then mark one.')
            return
        if not identifier:
            self._statusbar.show_error(
                'Select a named face first — Mark as FCF average '
                'writes average=True on the last '
                'tolerance on that handle.')
            return
        self._selected_face_identifier = identifier
        placement = self._ask_fav_place(identifier)
        if placement is None:
            return
        edit = apply_placement(self._editor.text(), placement)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        self._editor.setText(edit.text)
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(edit.summary)
        self._run_now_after_edit()

    def _ask_fav_place(self, identifier: str):
        """The Mark-as-FCF-average form. Tests replace this seam."""
        from kenforma.ui.fav_dialog import ask_fav_place

        return ask_fav_place(self, identifier)

    def _place_frf_from_menu(self) -> None:
        """Drawing ▸ Mark as FCF reference — the selected named face."""
        self._place_frf_on_face(
            getattr(self, '_selected_face_identifier', '') or '')

    def _place_frf_on_face(self, identifier: str = '') -> None:
        """Write ``reference=True`` on the last tolerance."""
        from kenforma.ui.frf_emit import apply_placement
        from kenforma.ui.picking import Refusal

        identifier = identifier or getattr(
            self, '_selected_face_identifier', '') or ''
        if getattr(self._mate_result, 'assembly', None) is not None:
            self._statusbar.show_error(
                'FCF reference belongs on a part. '
                'Open the part, then mark one.')
            return
        if not identifier:
            self._statusbar.show_error(
                'Select a named face first — Mark as FCF reference '
                'writes reference=True on the last '
                'tolerance on that handle.')
            return
        self._selected_face_identifier = identifier
        placement = self._ask_frf_place(identifier)
        if placement is None:
            return
        edit = apply_placement(self._editor.text(), placement)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        self._editor.setText(edit.text)
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(edit.summary)
        self._run_now_after_edit()

    def _ask_frf_place(self, identifier: str):
        """The Mark-as-FCF-reference form. Tests replace this seam."""
        from kenforma.ui.frf_dialog import ask_frf_place

        return ask_frf_place(self, identifier)

    def _place_fba_from_menu(self) -> None:
        """Drawing ▸ Mark as FCF basic — the selected named face."""
        self._place_fba_on_face(
            getattr(self, '_selected_face_identifier', '') or '')

    def _place_fba_on_face(self, identifier: str = '') -> None:
        """Write ``basic=True`` on the last tolerance."""
        from kenforma.ui.fba_emit import apply_placement
        from kenforma.ui.picking import Refusal

        identifier = identifier or getattr(
            self, '_selected_face_identifier', '') or ''
        if getattr(self._mate_result, 'assembly', None) is not None:
            self._statusbar.show_error(
                'FCF basic belongs on a part. '
                'Open the part, then mark one.')
            return
        if not identifier:
            self._statusbar.show_error(
                'Select a named face first — Mark as FCF basic '
                'writes basic=True on the last '
                'tolerance on that handle.')
            return
        self._selected_face_identifier = identifier
        placement = self._ask_fba_place(identifier)
        if placement is None:
            return
        edit = apply_placement(self._editor.text(), placement)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        self._editor.setText(edit.text)
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(edit.summary)
        self._run_now_after_edit()

    def _ask_fba_place(self, identifier: str):
        """The Mark-as-FCF-basic form. Tests replace this seam."""
        from kenforma.ui.fba_dialog import ask_fba_place

        return ask_fba_place(self, identifier)

    def _place_ref_from_menu(self) -> None:
        """Drawing ▸ Mark as reference — the selected named face."""
        self._place_ref_on_face(
            getattr(self, '_selected_face_identifier', '') or '')

    def _place_ref_on_face(self, identifier: str = '') -> None:
        """Write ``reference=True`` on the last dimension."""
        from kenforma.ui.ref_emit import apply_placement
        from kenforma.ui.picking import Refusal

        identifier = identifier or getattr(
            self, '_selected_face_identifier', '') or ''
        if getattr(self._mate_result, 'assembly', None) is not None:
            self._statusbar.show_error(
                'Reference belongs on a part. Open the part, then mark one.')
            return
        if not identifier:
            self._statusbar.show_error(
                'Select a named face first — Mark as reference writes '
                'reference=True on the last dimension '
                'on that handle.')
            return
        self._selected_face_identifier = identifier
        placement = self._ask_ref_place(identifier)
        if placement is None:
            return
        edit = apply_placement(self._editor.text(), placement)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        self._editor.setText(edit.text)
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(edit.summary)
        self._run_now_after_edit()

    def _ask_ref_place(self, identifier: str):
        """The Mark-as-reference form. Tests replace this seam."""
        from kenforma.ui.ref_dialog import ask_ref_place

        return ask_ref_place(self, identifier)

    def _place_bas_from_menu(self) -> None:
        """Drawing ▸ Mark as basic — the selected named face."""
        self._place_bas_on_face(
            getattr(self, '_selected_face_identifier', '') or '')

    def _place_bas_on_face(self, identifier: str = '') -> None:
        """Write ``basic=True`` on the last size or location dimension."""
        from kenforma.ui.bas_emit import apply_placement
        from kenforma.ui.picking import Refusal

        identifier = identifier or getattr(
            self, '_selected_face_identifier', '') or ''
        if getattr(self._mate_result, 'assembly', None) is not None:
            self._statusbar.show_error(
                'Basic belongs on a part. Open the part, then mark one.')
            return
        if not identifier:
            self._statusbar.show_error(
                'Select a named face first — Mark as basic writes '
                'basic=True on the last size or location dimension '
                'on that handle.')
            return
        self._selected_face_identifier = identifier
        placement = self._ask_bas_place(identifier)
        if placement is None:
            return
        edit = apply_placement(self._editor.text(), placement)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        self._editor.setText(edit.text)
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(edit.summary)
        self._run_now_after_edit()

    def _ask_bas_place(self, identifier: str):
        """The Mark-as-basic form. Tests replace this seam."""
        from kenforma.ui.bas_dialog import ask_bas_place

        return ask_bas_place(self, identifier)

    def _place_drv_from_menu(self) -> None:
        """Drawing ▸ Mark as derived — the selected named face."""
        self._place_drv_on_face(
            getattr(self, '_selected_face_identifier', '') or '')

    def _place_drv_on_face(self, identifier: str = '') -> None:
        """Write ``derived=True`` on the last size or location dimension."""
        from kenforma.ui.drv_emit import apply_placement
        from kenforma.ui.picking import Refusal

        identifier = identifier or getattr(
            self, '_selected_face_identifier', '') or ''
        if getattr(self._mate_result, 'assembly', None) is not None:
            self._statusbar.show_error(
                'Derived belongs on a part. Open the part, then mark one.')
            return
        if not identifier:
            self._statusbar.show_error(
                'Select a named face first — Mark as derived writes '
                'derived=True on the last size or location dimension '
                'on that handle.')
            return
        self._selected_face_identifier = identifier
        placement = self._ask_drv_place(identifier)
        if placement is None:
            return
        edit = apply_placement(self._editor.text(), placement)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        self._editor.setText(edit.text)
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(edit.summary)
        self._run_now_after_edit()

    def _ask_drv_place(self, identifier: str):
        """The Mark-as-derived form. Tests replace this seam."""
        from kenforma.ui.drv_dialog import ask_drv_place

        return ask_drv_place(self, identifier)

    def _place_ub_from_menu(self) -> None:
        """Drawing ▸ Mark as unit-basis — the selected named face."""
        self._place_ub_on_face(
            getattr(self, '_selected_face_identifier', '') or '')

    def _place_ub_on_face(self, identifier: str = '') -> None:
        """Write ``unit_basis=True`` on the last size or location dimension."""
        from kenforma.ui.picking import Refusal
        from kenforma.ui.ub_emit import apply_placement

        identifier = identifier or getattr(
            self, '_selected_face_identifier', '') or ''
        if getattr(self._mate_result, 'assembly', None) is not None:
            self._statusbar.show_error(
                'Unit-basis belongs on a part. Open the part, then mark one.')
            return
        if not identifier:
            self._statusbar.show_error(
                'Select a named face first — Mark as unit-basis writes '
                'unit_basis=True on the last size or location dimension '
                'on that handle.')
            return
        self._selected_face_identifier = identifier
        placement = self._ask_ub_place(identifier)
        if placement is None:
            return
        edit = apply_placement(self._editor.text(), placement)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        self._editor.setText(edit.text)
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(edit.summary)
        self._run_now_after_edit()

    def _ask_ub_place(self, identifier: str):
        """The Mark-as-unit-basis form. Tests replace this seam."""
        from kenforma.ui.ub_dialog import ask_ub_place

        return ask_ub_place(self, identifier)

    def _place_avg_from_menu(self) -> None:
        """Drawing ▸ Mark as average — the selected named face."""
        self._place_avg_on_face(
            getattr(self, '_selected_face_identifier', '') or '')

    def _place_avg_on_face(self, identifier: str = '') -> None:
        """Write ``average=True`` on the last size or location dimension."""
        from kenforma.ui.avg_emit import apply_placement
        from kenforma.ui.picking import Refusal

        identifier = identifier or getattr(
            self, '_selected_face_identifier', '') or ''
        if getattr(self._mate_result, 'assembly', None) is not None:
            self._statusbar.show_error(
                'Average belongs on a part. Open the part, then mark one.')
            return
        if not identifier:
            self._statusbar.show_error(
                'Select a named face first — Mark as average writes '
                'average=True on the last size or location dimension '
                'on that handle.')
            return
        self._selected_face_identifier = identifier
        placement = self._ask_avg_place(identifier)
        if placement is None:
            return
        edit = apply_placement(self._editor.text(), placement)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        self._editor.setText(edit.text)
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(edit.summary)
        self._run_now_after_edit()

    def _ask_avg_place(self, identifier: str):
        """The Mark-as-average form. Tests replace this seam."""
        from kenforma.ui.avg_dialog import ask_avg_place

        return ask_avg_place(self, identifier)

    def _place_mmc_from_menu(self) -> None:
        """Drawing ▸ Mark as MMC / LMC — the selected named face."""
        self._place_mmc_on_face(
            getattr(self, '_selected_face_identifier', '') or '')

    def _place_mmc_on_face(self, identifier: str = '') -> None:
        """Write ``modifier=Modifier.MMC`` / ``LMC`` on the last FCF zone."""
        from kenforma.ui.mmc_emit import apply_placement
        from kenforma.ui.picking import Refusal

        identifier = identifier or getattr(
            self, '_selected_face_identifier', '') or ''
        if getattr(self._mate_result, 'assembly', None) is not None:
            self._statusbar.show_error(
                'MMC / LMC belongs on a part. Open the part, then mark one.')
            return
        if not identifier:
            self._statusbar.show_error(
                'Select a named face first — Mark as MMC / LMC writes '
                'modifier=Modifier.MMC or modifier=Modifier.LMC on the '
                'last FCF zone on that handle.')
            return
        self._selected_face_identifier = identifier
        placement = self._ask_mmc_place(identifier)
        if placement is None:
            return
        edit = apply_placement(self._editor.text(), placement)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        self._editor.setText(edit.text)
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(edit.summary)
        self._run_now_after_edit()

    def _ask_mmc_place(self, identifier: str):
        """The Mark-as-MMC/LMC form. Tests replace this seam."""
        from kenforma.ui.mmc_dialog import ask_mmc_place

        return ask_mmc_place(self, identifier)

    def _place_dia_from_menu(self) -> None:
        """Drawing ▸ Mark as diametral — the selected named face."""
        self._place_dia_on_face(
            getattr(self, '_selected_face_identifier', '') or '')

    def _place_dia_on_face(self, identifier: str = '') -> None:
        """Write ``diametral=True`` on the last FCF zone."""
        from kenforma.ui.dia_emit import apply_placement
        from kenforma.ui.picking import Refusal

        identifier = identifier or getattr(
            self, '_selected_face_identifier', '') or ''
        if getattr(self._mate_result, 'assembly', None) is not None:
            self._statusbar.show_error(
                'Diametral belongs on a part. Open the part, then mark one.')
            return
        if not identifier:
            self._statusbar.show_error(
                'Select a named face first — Mark as diametral writes '
                'diametral=True on the last FCF zone on that handle.')
            return
        self._selected_face_identifier = identifier
        placement = self._ask_dia_place(identifier)
        if placement is None:
            return
        edit = apply_placement(self._editor.text(), placement)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        self._editor.setText(edit.text)
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(edit.summary)
        self._run_now_after_edit()

    def _ask_dia_place(self, identifier: str):
        """The Mark-as-diametral form. Tests replace this seam."""
        from kenforma.ui.dia_dialog import ask_dia_place

        return ask_dia_place(self, identifier)

    def _place_dmmc_from_menu(self) -> None:
        """Drawing ▸ Mark as datum MMC / LMC — the selected named face."""
        self._place_dmmc_on_face(
            getattr(self, '_selected_face_identifier', '') or '')

    def _place_dmmc_on_face(self, identifier: str = '') -> None:
        """Write DatumReference.modifier MMC / LMC on the last FCF datum."""
        from kenforma.ui.dmmc_emit import apply_placement
        from kenforma.ui.picking import Refusal

        identifier = identifier or getattr(
            self, '_selected_face_identifier', '') or ''
        if getattr(self._mate_result, 'assembly', None) is not None:
            self._statusbar.show_error(
                'Datum MMC / LMC belongs on a part. Open the part, '
                'then mark one.')
            return
        if not identifier:
            self._statusbar.show_error(
                'Select a named face first — Mark as datum MMC / LMC '
                'writes DatumReference.modifier MMC / LMC on the last '
                'FCF datum on that handle.')
            return
        self._selected_face_identifier = identifier
        placement = self._ask_dmmc_place(identifier)
        if placement is None:
            return
        edit = apply_placement(self._editor.text(), placement)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        self._editor.setText(edit.text)
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(edit.summary)
        self._run_now_after_edit()

    def _ask_dmmc_place(self, identifier: str):
        """The Mark-as-datum-MMC/LMC form. Tests replace this seam."""
        from kenforma.ui.dmmc_dialog import ask_dmmc_place

        return ask_dmmc_place(self, identifier)

    def _place_aro_from_menu(self) -> None:
        """Drawing ▸ Mark as arrows outside — the selected named face."""
        self._place_aro_on_face(
            getattr(self, '_selected_face_identifier', '') or '')

    def _place_aro_on_face(self, identifier: str = '') -> None:
        """Write ``arrows_outside=True`` on the last DeclaredDimension."""
        from kenforma.ui.aro_emit import apply_placement
        from kenforma.ui.picking import Refusal

        identifier = identifier or getattr(
            self, '_selected_face_identifier', '') or ''
        if getattr(self._mate_result, 'assembly', None) is not None:
            self._statusbar.show_error(
                'Arrows outside belongs on a part. Open the part, '
                'then mark one.')
            return
        if not identifier:
            self._statusbar.show_error(
                'Select a named face first — Mark as arrows outside '
                'writes arrows_outside=True on the last '
                'DeclaredDimension on that handle.')
            return
        self._selected_face_identifier = identifier
        placement = self._ask_aro_place(identifier)
        if placement is None:
            return
        edit = apply_placement(self._editor.text(), placement)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        self._editor.setText(edit.text)
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(edit.summary)
        self._run_now_after_edit()

    def _ask_aro_place(self, identifier: str):
        """The Mark-as-arrows-outside form. Tests replace this seam."""
        from kenforma.ui.aro_dialog import ask_aro_place

        return ask_aro_place(self, identifier)

    def _place_lim_from_menu(self) -> None:
        """Drawing ▸ Mark as limit — the selected named face."""
        self._place_lim_on_face(
            getattr(self, '_selected_face_identifier', '') or '')

    def _place_lim_on_face(self, identifier: str = '') -> None:
        """Write ``limit=True`` on the last DeclaredDimension."""
        from kenforma.ui.lim_emit import apply_placement
        from kenforma.ui.picking import Refusal

        identifier = identifier or getattr(
            self, '_selected_face_identifier', '') or ''
        if getattr(self._mate_result, 'assembly', None) is not None:
            self._statusbar.show_error(
                'Limit belongs on a part. Open the part, then mark one.')
            return
        if not identifier:
            self._statusbar.show_error(
                'Select a named face first — Mark as limit writes '
                'limit=True on the last DeclaredDimension on that handle.')
            return
        self._selected_face_identifier = identifier
        placement = self._ask_lim_place(identifier)
        if placement is None:
            return
        edit = apply_placement(self._editor.text(), placement)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        self._editor.setText(edit.text)
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(edit.summary)
        self._run_now_after_edit()

    def _ask_lim_place(self, identifier: str):
        """The Mark-as-limit form. Tests replace this seam."""
        from kenforma.ui.lim_dialog import ask_lim_place

        return ask_lim_place(self, identifier)

    def _place_udo_from_menu(self) -> None:
        """Drawing ▸ Mark as unequally disposed offset — selected face."""
        self._place_udo_on_face(
            getattr(self, '_selected_face_identifier', '') or '')

    def _place_udo_on_face(self, identifier: str = '') -> None:
        """Write ``unequally_disposed_offset=`` on the last size or angle."""
        from kenforma.ui.udo_emit import apply_placement
        from kenforma.ui.picking import Refusal

        identifier = identifier or getattr(
            self, '_selected_face_identifier', '') or ''
        if getattr(self._mate_result, 'assembly', None) is not None:
            self._statusbar.show_error(
                'Unequally disposed offset belongs on a part. '
                'Open the part, then mark one.')
            return
        if not identifier:
            self._statusbar.show_error(
                'Select a named face first — Mark as unequally '
                'disposed offset writes unequally_disposed_offset= '
                'on the last size or angle on that handle.')
            return
        self._selected_face_identifier = identifier
        placement = self._ask_udo_place(identifier)
        if placement is None:
            return
        edit = apply_placement(self._editor.text(), placement)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        self._editor.setText(edit.text)
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(edit.summary)
        self._run_now_after_edit()

    def _ask_udo_place(self, identifier: str):
        """The Mark-as-unequally-disposed-offset form. Tests replace this."""
        from kenforma.ui.udo_dialog import ask_udo_place

        return ask_udo_place(self, identifier)

    def _place_pm_from_menu(self) -> None:
        """Drawing ▸ Mark as plus-minus — the selected named face."""
        self._place_pm_on_face(
            getattr(self, '_selected_face_identifier', '') or '')

    def _place_pm_on_face(self, identifier: str = '') -> None:
        """Write ``plus_minus=`` on the last DeclaredDimension."""
        from kenforma.ui.picking import Refusal
        from kenforma.ui.pm_emit import apply_placement

        identifier = identifier or getattr(
            self, '_selected_face_identifier', '') or ''
        if getattr(self._mate_result, 'assembly', None) is not None:
            self._statusbar.show_error(
                'Plus-minus belongs on a part. Open the part, then mark one.')
            return
        if not identifier:
            self._statusbar.show_error(
                'Select a named face first — Mark as plus-minus '
                'writes plus_minus= on the last DeclaredDimension '
                'on that handle.')
            return
        self._selected_face_identifier = identifier
        placement = self._ask_pm_place(identifier)
        if placement is None:
            return
        edit = apply_placement(self._editor.text(), placement)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        self._editor.setText(edit.text)
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(edit.summary)
        self._run_now_after_edit()

    def _ask_pm_place(self, identifier: str):
        """The Mark-as-plus-minus form. Tests replace this seam."""
        from kenforma.ui.pm_dialog import ask_pm_place

        return ask_pm_place(self, identifier)

    def _place_apm_from_menu(self) -> None:
        """Drawing ▸ Mark as asymmetric plus/minus — the selected named face."""
        self._place_apm_on_face(
            getattr(self, '_selected_face_identifier', '') or '')

    def _place_apm_on_face(self, identifier: str = '') -> None:
        """Write ``plus=`` / ``minus=`` on the last DeclaredDimension."""
        from kenforma.ui.apm_emit import apply_placement
        from kenforma.ui.picking import Refusal

        identifier = identifier or getattr(
            self, '_selected_face_identifier', '') or ''
        if getattr(self._mate_result, 'assembly', None) is not None:
            self._statusbar.show_error(
                'Asymmetric plus/minus belongs on a part. Open the '
                'part, then mark one.')
            return
        if not identifier:
            self._statusbar.show_error(
                'Select a named face first — Mark as asymmetric '
                'plus/minus writes plus= / minus= on the last '
                'DeclaredDimension on that handle.')
            return
        self._selected_face_identifier = identifier
        placement = self._ask_apm_place(identifier)
        if placement is None:
            return
        edit = apply_placement(self._editor.text(), placement)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        self._editor.setText(edit.text)
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(edit.summary)
        self._run_now_after_edit()

    def _ask_apm_place(self, identifier: str):
        """The Mark-as-asymmetric-plus/minus form. Tests replace this."""
        from kenforma.ui.apm_dialog import ask_apm_place

        return ask_apm_place(self, identifier)

    def _place_dsz_from_menu(self) -> None:
        """Drawing ▸ Mark as diametral size — the selected named face."""
        self._place_dsz_on_face(
            getattr(self, '_selected_face_identifier', '') or '')

    def _place_dsz_on_face(self, identifier: str = '') -> None:
        """Write ``diametral=True`` on the last DeclaredDimension."""
        from kenforma.ui.dsz_emit import apply_placement
        from kenforma.ui.picking import Refusal

        identifier = identifier or getattr(
            self, '_selected_face_identifier', '') or ''
        if getattr(self._mate_result, 'assembly', None) is not None:
            self._statusbar.show_error(
                'Diametral size belongs on a part. Open the '
                'part, then mark one.')
            return
        if not identifier:
            self._statusbar.show_error(
                'Select a named face first — Mark as diametral '
                'size writes diametral=True on the last '
                'DeclaredDimension on that handle.')
            return
        self._selected_face_identifier = identifier
        placement = self._ask_dsz_place(identifier)
        if placement is None:
            return
        edit = apply_placement(self._editor.text(), placement)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        self._editor.setText(edit.text)
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(edit.summary)
        self._run_now_after_edit()

    def _ask_dsz_place(self, identifier: str):
        """The Mark-as-diametral-size form. Tests replace this seam."""
        from kenforma.ui.dsz_dialog import ask_dsz_place

        return ask_dsz_place(self, identifier)

    def _place_msz_from_menu(self) -> None:
        """Drawing ▸ Mark as MMC / LMC size — the selected named face."""
        self._place_msz_on_face(
            getattr(self, '_selected_face_identifier', '') or '')

    def _place_msz_on_face(self, identifier: str = '') -> None:
        """Write ``mmc=True`` / ``lmc=True`` on the last DeclaredDimension."""
        from kenforma.ui.msz_emit import apply_placement
        from kenforma.ui.picking import Refusal

        identifier = identifier or getattr(
            self, '_selected_face_identifier', '') or ''
        if getattr(self._mate_result, 'assembly', None) is not None:
            self._statusbar.show_error(
                'MMC / LMC size belongs on a part. Open the '
                'part, then mark one.')
            return
        if not identifier:
            self._statusbar.show_error(
                'Select a named face first — Mark as MMC / LMC '
                'size writes mmc=True or lmc=True on the last '
                'DeclaredDimension on that handle.')
            return
        self._selected_face_identifier = identifier
        placement = self._ask_msz_place(identifier)
        if placement is None:
            return
        edit = apply_placement(self._editor.text(), placement)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        self._editor.setText(edit.text)
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(edit.summary)
        self._run_now_after_edit()

    def _ask_msz_place(self, identifier: str):
        """The Mark-as-MMC/LMC-size form. Tests replace this seam."""
        from kenforma.ui.msz_dialog import ask_msz_place

        return ask_msz_place(self, identifier)

    def _place_sth_from_menu(self) -> None:
        """Drawing ▸ Mark as ST hexagon — the selected named face."""
        self._place_sth_on_face(
            getattr(self, '_selected_face_identifier', '') or '')

    def _place_sth_on_face(self, identifier: str = '') -> None:
        """Write ``statistical=True`` so the ST hexagon paints."""
        from kenforma.ui.sth_emit import apply_placement
        from kenforma.ui.picking import Refusal

        identifier = identifier or getattr(
            self, '_selected_face_identifier', '') or ''
        if getattr(self._mate_result, 'assembly', None) is not None:
            self._statusbar.show_error(
                'ST hexagon belongs on a part. Open the '
                'part, then mark one.')
            return
        if not identifier:
            self._statusbar.show_error(
                'Select a named face first — Mark as ST '
                'hexagon writes statistical=True on the last '
                'DeclaredDimension on that handle.')
            return
        self._selected_face_identifier = identifier
        placement = self._ask_sth_place(identifier)
        if placement is None:
            return
        edit = apply_placement(self._editor.text(), placement)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        self._editor.setText(edit.text)
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(edit.summary)
        self._run_now_after_edit()

    def _ask_sth_place(self, identifier: str):
        """The Mark-as-ST-hexagon form. Tests replace this seam."""
        from kenforma.ui.sth_dialog import ask_sth_place

        return ask_sth_place(self, identifier)

    def _place_ori_from_menu(self) -> None:
        """Drawing ▸ Mark as origin circle — the selected named face."""
        self._place_ori_on_face(
            getattr(self, '_selected_face_identifier', '') or '')

    def _place_ori_on_face(self, identifier: str = '') -> None:
        """Rewrite the last LINEAR to ORIGIN so the origin circle paints."""
        from kenforma.ui.ori_emit import apply_placement
        from kenforma.ui.picking import Refusal

        identifier = identifier or getattr(
            self, '_selected_face_identifier', '') or ''
        if getattr(self._mate_result, 'assembly', None) is not None:
            self._statusbar.show_error(
                'Origin circle belongs on a part. Open the '
                'part, then mark one.')
            return
        if not identifier:
            self._statusbar.show_error(
                'Select a named face first — Mark as origin '
                'circle writes DimensionKind.ORIGIN on the last '
                'DeclaredDimension on that handle.')
            return
        self._selected_face_identifier = identifier
        placement = self._ask_ori_place(identifier)
        if placement is None:
            return
        edit = apply_placement(self._editor.text(), placement)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        self._editor.setText(edit.text)
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(edit.summary)
        self._run_now_after_edit()

    def _ask_ori_place(self, identifier: str):
        """The Mark-as-origin-circle form. Tests replace this seam."""
        from kenforma.ui.ori_dialog import ask_ori_place

        return ask_ori_place(self, identifier)

    def _place_chn_from_menu(self) -> None:
        """Drawing ▸ Mark as chain form — the selected named face."""
        self._place_chn_on_face(
            getattr(self, '_selected_face_identifier', '') or '')

    def _place_chn_on_face(self, identifier: str = '') -> None:
        """Rewrite the last LINEAR to CHAIN so the chain form paints."""
        from kenforma.ui.chn_emit import apply_placement
        from kenforma.ui.picking import Refusal

        identifier = identifier or getattr(
            self, '_selected_face_identifier', '') or ''
        if getattr(self._mate_result, 'assembly', None) is not None:
            self._statusbar.show_error(
                'Chain form belongs on a part. Open the '
                'part, then mark one.')
            return
        if not identifier:
            self._statusbar.show_error(
                'Select a named face first — Mark as chain '
                'form writes DimensionKind.CHAIN on the last '
                'DeclaredDimension on that handle.')
            return
        self._selected_face_identifier = identifier
        placement = self._ask_chn_place(identifier)
        if placement is None:
            return
        edit = apply_placement(self._editor.text(), placement)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        self._editor.setText(edit.text)
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(edit.summary)
        self._run_now_after_edit()

    def _ask_chn_place(self, identifier: str):
        """The Mark-as-chain-form form. Tests replace this seam."""
        from kenforma.ui.chn_dialog import ask_chn_place

        return ask_chn_place(self, identifier)

    def _place_bsl_from_menu(self) -> None:
        """Drawing ▸ Mark as baseline form — the selected named face."""
        self._place_bsl_on_face(
            getattr(self, '_selected_face_identifier', '') or '')

    def _place_bsl_on_face(self, identifier: str = '') -> None:
        """Rewrite the last LINEAR to BASELINE so the baseline form paints."""
        from kenforma.ui.bsl_emit import apply_placement
        from kenforma.ui.picking import Refusal

        identifier = identifier or getattr(
            self, '_selected_face_identifier', '') or ''
        if getattr(self._mate_result, 'assembly', None) is not None:
            self._statusbar.show_error(
                'Baseline form belongs on a part. Open the '
                'part, then mark one.')
            return
        if not identifier:
            self._statusbar.show_error(
                'Select a named face first — Mark as baseline '
                'form writes DimensionKind.BASELINE on the last '
                'DeclaredDimension on that handle.')
            return
        self._selected_face_identifier = identifier
        placement = self._ask_bsl_place(identifier)
        if placement is None:
            return
        edit = apply_placement(self._editor.text(), placement)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        self._editor.setText(edit.text)
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(edit.summary)
        self._run_now_after_edit()

    def _ask_bsl_place(self, identifier: str):
        """The Mark-as-baseline-form form. Tests replace this seam."""
        from kenforma.ui.bsl_dialog import ask_bsl_place

        return ask_bsl_place(self, identifier)

    def _place_odn_from_menu(self) -> None:
        """Drawing ▸ Mark as ordinate form — the selected named face."""
        self._place_odn_on_face(
            getattr(self, '_selected_face_identifier', '') or '')

    def _place_odn_on_face(self, identifier: str = '') -> None:
        """Rewrite the last LINEAR to ORDINATE so the ordinate form paints."""
        from kenforma.ui.odn_emit import apply_placement
        from kenforma.ui.picking import Refusal

        identifier = identifier or getattr(
            self, '_selected_face_identifier', '') or ''
        if getattr(self._mate_result, 'assembly', None) is not None:
            self._statusbar.show_error(
                'Ordinate form belongs on a part. Open the '
                'part, then mark one.')
            return
        if not identifier:
            self._statusbar.show_error(
                'Select a named face first — Mark as ordinate '
                'form writes DimensionKind.ORDINATE on the last '
                'DeclaredDimension on that handle.')
            return
        self._selected_face_identifier = identifier
        placement = self._ask_odn_place(identifier)
        if placement is None:
            return
        edit = apply_placement(self._editor.text(), placement)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        self._editor.setText(edit.text)
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(edit.summary)
        self._run_now_after_edit()

    def _ask_odn_place(self, identifier: str):
        """The Mark-as-ordinate-form form. Tests replace this seam."""
        from kenforma.ui.odn_dialog import ask_odn_place

        return ask_odn_place(self, identifier)

    def _place_tld_from_menu(self) -> None:
        """Drawing ▸ Mark as through-line diameter — the selected named face."""
        self._place_tld_on_face(
            getattr(self, '_selected_face_identifier', '') or '')

    def _place_tld_on_face(self, identifier: str = '') -> None:
        """Rewrite the last DIAMETRAL to DIAMETER so the through-line paints."""
        from kenforma.ui.tld_emit import apply_placement
        from kenforma.ui.picking import Refusal

        identifier = identifier or getattr(
            self, '_selected_face_identifier', '') or ''
        if getattr(self._mate_result, 'assembly', None) is not None:
            self._statusbar.show_error(
                'Through-line diameter belongs on a part. Open the '
                'part, then mark one.')
            return
        if not identifier:
            self._statusbar.show_error(
                'Select a named face first — Mark as through-line '
                'diameter writes DimensionKind.DIAMETER on the last '
                'DeclaredDimension on that handle.')
            return
        self._selected_face_identifier = identifier
        placement = self._ask_tld_place(identifier)
        if placement is None:
            return
        edit = apply_placement(self._editor.text(), placement)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        self._editor.setText(edit.text)
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(edit.summary)
        self._run_now_after_edit()

    def _ask_tld_place(self, identifier: str):
        """The Mark-as-through-line-diameter form. Tests replace this seam."""
        from kenforma.ui.tld_dialog import ask_tld_place

        return ask_tld_place(self, identifier)

    def _place_hcs_from_menu(self) -> None:
        """Drawing ▸ Mark as hole callout — the selected named face."""
        self._place_hcs_on_face(
            getattr(self, '_selected_face_identifier', '') or '')

    def _place_hcs_on_face(self, identifier: str = '') -> None:
        """Rewrite the last DIAMETRAL to HOLE so the hole-callout stack paints."""
        from kenforma.ui.hcs_emit import apply_placement
        from kenforma.ui.picking import Refusal

        identifier = identifier or getattr(
            self, '_selected_face_identifier', '') or ''
        if getattr(self._mate_result, 'assembly', None) is not None:
            self._statusbar.show_error(
                'Hole callout belongs on a part. Open the '
                'part, then mark one.')
            return
        if not identifier:
            self._statusbar.show_error(
                'Select a named face first — Mark as hole '
                'callout writes DimensionKind.HOLE on the last '
                'DeclaredDimension on that handle.')
            return
        self._selected_face_identifier = identifier
        placement = self._ask_hcs_place(identifier)
        if placement is None:
            return
        edit = apply_placement(self._editor.text(), placement)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        self._editor.setText(edit.text)
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(edit.summary)
        self._run_now_after_edit()

    def _ask_hcs_place(self, identifier: str):
        """The Mark-as-hole-callout form. Tests replace this seam."""
        from kenforma.ui.hcs_dialog import ask_hcs_place

        return ask_hcs_place(self, identifier)

    def _place_aar_from_menu(self) -> None:
        """Drawing ▸ Mark as angular arc — the selected named face."""
        self._place_aar_on_face(
            getattr(self, '_selected_face_identifier', '') or '')

    def _place_aar_on_face(self, identifier: str = '') -> None:
        """Rewrite the last LINEAR to ANGULAR so the angular arc paints."""
        from kenforma.ui.aar_emit import apply_placement
        from kenforma.ui.picking import Refusal

        identifier = identifier or getattr(
            self, '_selected_face_identifier', '') or ''
        if getattr(self._mate_result, 'assembly', None) is not None:
            self._statusbar.show_error(
                'Angular arc belongs on a part. Open the '
                'part, then mark one.')
            return
        if not identifier:
            self._statusbar.show_error(
                'Select a named face first — Mark as angular '
                'arc writes DimensionKind.ANGULAR on the last '
                'DeclaredDimension on that handle.')
            return
        self._selected_face_identifier = identifier
        placement = self._ask_aar_place(identifier)
        if placement is None:
            return
        edit = apply_placement(self._editor.text(), placement)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        self._editor.setText(edit.text)
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(edit.summary)
        self._run_now_after_edit()

    def _ask_aar_place(self, identifier: str):
        """The Mark-as-angular-arc form. Tests replace this seam."""
        from kenforma.ui.aar_dialog import ask_aar_place

        return ask_aar_place(self, identifier)

    def _place_rad_from_menu(self) -> None:
        """Drawing ▸ Mark as radial — the selected named face."""
        self._place_rad_on_face(
            getattr(self, '_selected_face_identifier', '') or '')

    def _place_rad_on_face(self, identifier: str = '') -> None:
        """Rewrite the last DIAMETRAL to RADIAL so the circular leader letters R."""
        from kenforma.ui.rad_emit import apply_placement
        from kenforma.ui.picking import Refusal

        identifier = identifier or getattr(
            self, '_selected_face_identifier', '') or ''
        if getattr(self._mate_result, 'assembly', None) is not None:
            self._statusbar.show_error(
                'Radial belongs on a part. Open the '
                'part, then mark one.')
            return
        if not identifier:
            self._statusbar.show_error(
                'Select a named face first — Mark as radial '
                'writes DimensionKind.RADIAL on the last '
                'DeclaredDimension on that handle.')
            return
        self._selected_face_identifier = identifier
        placement = self._ask_rad_place(identifier)
        if placement is None:
            return
        edit = apply_placement(self._editor.text(), placement)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        self._editor.setText(edit.text)
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(edit.summary)
        self._run_now_after_edit()

    def _ask_rad_place(self, identifier: str):
        """The Mark-as-radial form. Tests replace this seam."""
        from kenforma.ui.rad_dialog import ask_rad_place

        return ask_rad_place(self, identifier)

    def _place_dlf_from_menu(self) -> None:
        """Drawing ▸ Mark as diametral form — the selected named face."""
        self._place_dlf_on_face(
            getattr(self, '_selected_face_identifier', '') or '')

    def _place_dlf_on_face(self, identifier: str = '') -> None:
        """Rewrite the last RADIAL to DIAMETRAL so the circular leader letters the diameter prefix."""
        from kenforma.ui.dlf_emit import apply_placement
        from kenforma.ui.picking import Refusal

        identifier = identifier or getattr(
            self, '_selected_face_identifier', '') or ''
        if getattr(self._mate_result, 'assembly', None) is not None:
            self._statusbar.show_error(
                'Diametral form belongs on a part. Open the '
                'part, then mark one.')
            return
        if not identifier:
            self._statusbar.show_error(
                'Select a named face first — Mark as diametral '
                'form writes DimensionKind.DIAMETRAL on the last '
                'DeclaredDimension on that handle.')
            return
        self._selected_face_identifier = identifier
        placement = self._ask_dlf_place(identifier)
        if placement is None:
            return
        edit = apply_placement(self._editor.text(), placement)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        self._editor.setText(edit.text)
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(edit.summary)
        self._run_now_after_edit()

    def _ask_dlf_place(self, identifier: str):
        """The Mark-as-diametral-form form. Tests replace this seam."""
        from kenforma.ui.dlf_dialog import ask_dlf_place

        return ask_dlf_place(self, identifier)

    def _place_lnf_from_menu(self) -> None:
        """Drawing ▸ Mark as linear form — the selected named face."""
        self._place_lnf_on_face(
            getattr(self, '_selected_face_identifier', '') or '')

    def _place_lnf_on_face(self, identifier: str = '') -> None:
        """Rewrite the last ORIGIN to LINEAR so the offset span paints."""
        from kenforma.ui.lnf_emit import apply_placement
        from kenforma.ui.picking import Refusal

        identifier = identifier or getattr(
            self, '_selected_face_identifier', '') or ''
        if getattr(self._mate_result, 'assembly', None) is not None:
            self._statusbar.show_error(
                'Linear form belongs on a part. Open the '
                'part, then mark one.')
            return
        if not identifier:
            self._statusbar.show_error(
                'Select a named face first — Mark as linear '
                'form writes DimensionKind.LINEAR on the last '
                'DeclaredDimension on that handle.')
            return
        self._selected_face_identifier = identifier
        placement = self._ask_lnf_place(identifier)
        if placement is None:
            return
        edit = apply_placement(self._editor.text(), placement)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        self._editor.setText(edit.text)
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(edit.summary)
        self._run_now_after_edit()

    def _ask_lnf_place(self, identifier: str):
        """The Mark-as-linear-form form. Tests replace this seam."""
        from kenforma.ui.lnf_dialog import ask_lnf_place

        return ask_lnf_place(self, identifier)

    def _place_ofs_from_menu(self) -> None:
        """Drawing ▸ Mark as offset span — the selected named face."""
        self._place_ofs_on_face(
            getattr(self, '_selected_face_identifier', '') or '')

    def _place_ofs_on_face(self, identifier: str = '') -> None:
        """Rewrite the last CHAIN to LINEAR so the offset span paints."""
        from kenforma.ui.ofs_emit import apply_placement
        from kenforma.ui.picking import Refusal

        identifier = identifier or getattr(
            self, '_selected_face_identifier', '') or ''
        if getattr(self._mate_result, 'assembly', None) is not None:
            self._statusbar.show_error(
                'Offset span belongs on a part. Open the '
                'part, then mark one.')
            return
        if not identifier:
            self._statusbar.show_error(
                'Select a named face first — Mark as offset '
                'span writes DimensionKind.LINEAR on the last '
                'DeclaredDimension on that handle.')
            return
        self._selected_face_identifier = identifier
        placement = self._ask_ofs_place(identifier)
        if placement is None:
            return
        edit = apply_placement(self._editor.text(), placement)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        self._editor.setText(edit.text)
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(edit.summary)
        self._run_now_after_edit()

    def _ask_ofs_place(self, identifier: str):
        """The Mark-as-offset-span form. Tests replace this seam."""
        from kenforma.ui.ofs_dialog import ask_ofs_place

        return ask_ofs_place(self, identifier)

    def _place_dln_from_menu(self) -> None:
        """Drawing ▸ Mark as dimension line — the selected named face."""
        self._place_dln_on_face(
            getattr(self, '_selected_face_identifier', '') or '')

    def _place_dln_on_face(self, identifier: str = '') -> None:
        """Rewrite the last BASELINE to LINEAR so the dimension line paints."""
        from kenforma.ui.dln_emit import apply_placement
        from kenforma.ui.picking import Refusal

        identifier = identifier or getattr(
            self, '_selected_face_identifier', '') or ''
        if getattr(self._mate_result, 'assembly', None) is not None:
            self._statusbar.show_error(
                'Dimension line belongs on a part. Open the '
                'part, then mark one.')
            return
        if not identifier:
            self._statusbar.show_error(
                'Select a named face first — Mark as dimension '
                'line writes DimensionKind.LINEAR on the last '
                'DeclaredDimension on that handle.')
            return
        self._selected_face_identifier = identifier
        placement = self._ask_dln_place(identifier)
        if placement is None:
            return
        edit = apply_placement(self._editor.text(), placement)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        self._editor.setText(edit.text)
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(edit.summary)
        self._run_now_after_edit()

    def _ask_dln_place(self, identifier: str):
        """The Mark-as-dimension-line form. Tests replace this seam."""
        from kenforma.ui.dln_dialog import ask_dln_place

        return ask_dln_place(self, identifier)

    def _place_ars_from_menu(self) -> None:
        """Drawing ▸ Mark as arrowed span — the selected named face."""
        self._place_ars_on_face(
            getattr(self, '_selected_face_identifier', '') or '')

    def _place_ars_on_face(self, identifier: str = '') -> None:
        """Rewrite the last ORDINATE to LINEAR so the arrowed span paints."""
        from kenforma.ui.ars_emit import apply_placement
        from kenforma.ui.picking import Refusal

        identifier = identifier or getattr(
            self, '_selected_face_identifier', '') or ''
        if getattr(self._mate_result, 'assembly', None) is not None:
            self._statusbar.show_error(
                'Arrowed span belongs on a part. Open the '
                'part, then mark one.')
            return
        if not identifier:
            self._statusbar.show_error(
                'Select a named face first — Mark as arrowed '
                'span writes DimensionKind.LINEAR on the last '
                'DeclaredDimension on that handle.')
            return
        self._selected_face_identifier = identifier
        placement = self._ask_ars_place(identifier)
        if placement is None:
            return
        edit = apply_placement(self._editor.text(), placement)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        self._editor.setText(edit.text)
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(edit.summary)
        self._run_now_after_edit()

    def _ask_ars_place(self, identifier: str):
        """The Mark-as-arrowed-span form. Tests replace this seam."""
        from kenforma.ui.ars_dialog import ask_ars_place

        return ask_ars_place(self, identifier)

    def _place_rml_from_menu(self) -> None:
        """Drawing ▸ Mark as rim leader — the selected named face."""
        self._place_rml_on_face(
            getattr(self, '_selected_face_identifier', '') or '')

    def _place_rml_on_face(self, identifier: str = '') -> None:
        """Rewrite the last DIAMETER to DIAMETRAL so the rim leader paints."""
        from kenforma.ui.rml_emit import apply_placement
        from kenforma.ui.picking import Refusal

        identifier = identifier or getattr(
            self, '_selected_face_identifier', '') or ''
        if getattr(self._mate_result, 'assembly', None) is not None:
            self._statusbar.show_error(
                'Rim leader belongs on a part. Open the '
                'part, then mark one.')
            return
        if not identifier:
            self._statusbar.show_error(
                'Select a named face first — Mark as rim '
                'leader writes DimensionKind.DIAMETRAL on the last '
                'DeclaredDimension on that handle.')
            return
        self._selected_face_identifier = identifier
        placement = self._ask_rml_place(identifier)
        if placement is None:
            return
        edit = apply_placement(self._editor.text(), placement)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        self._editor.setText(edit.text)
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(edit.summary)
        self._run_now_after_edit()

    def _ask_rml_place(self, identifier: str):
        """The Mark-as-rim-leader form. Tests replace this seam."""
        from kenforma.ui.rml_dialog import ask_rml_place

        return ask_rml_place(self, identifier)

    def _place_crl_from_menu(self) -> None:
        """Drawing ▸ Mark as circular leader — the selected named face."""
        self._place_crl_on_face(
            getattr(self, '_selected_face_identifier', '') or '')

    def _place_crl_on_face(self, identifier: str = '') -> None:
        """Rewrite the last HOLE to DIAMETRAL so the circular leader paints."""
        from kenforma.ui.crl_emit import apply_placement
        from kenforma.ui.picking import Refusal

        identifier = identifier or getattr(
            self, '_selected_face_identifier', '') or ''
        if getattr(self._mate_result, 'assembly', None) is not None:
            self._statusbar.show_error(
                'Circular leader belongs on a part. Open the '
                'part, then mark one.')
            return
        if not identifier:
            self._statusbar.show_error(
                'Select a named face first — Mark as circular '
                'leader writes DimensionKind.DIAMETRAL on the last '
                'DeclaredDimension on that handle.')
            return
        self._selected_face_identifier = identifier
        placement = self._ask_crl_place(identifier)
        if placement is None:
            return
        edit = apply_placement(self._editor.text(), placement)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        self._editor.setText(edit.text)
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(edit.summary)
        self._run_now_after_edit()

    def _ask_crl_place(self, identifier: str):
        """The Mark-as-circular-leader form. Tests replace this seam."""
        from kenforma.ui.crl_dialog import ask_crl_place

        return ask_crl_place(self, identifier)

    def _place_lsp_from_menu(self) -> None:
        """Drawing ▸ Mark as linear span — the selected named face."""
        self._place_lsp_on_face(
            getattr(self, '_selected_face_identifier', '') or '')

    def _place_lsp_on_face(self, identifier: str = '') -> None:
        """Rewrite the last ANGULAR to LINEAR so the linear span paints."""
        from kenforma.ui.lsp_emit import apply_placement
        from kenforma.ui.picking import Refusal

        identifier = identifier or getattr(
            self, '_selected_face_identifier', '') or ''
        if getattr(self._mate_result, 'assembly', None) is not None:
            self._statusbar.show_error(
                'Linear span belongs on a part. Open the '
                'part, then mark one.')
            return
        if not identifier:
            self._statusbar.show_error(
                'Select a named face first — Mark as linear '
                'span writes DimensionKind.LINEAR on the last '
                'DeclaredDimension on that handle.')
            return
        self._selected_face_identifier = identifier
        placement = self._ask_lsp_place(identifier)
        if placement is None:
            return
        edit = apply_placement(self._editor.text(), placement)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        self._editor.setText(edit.text)
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(edit.summary)
        self._run_now_after_edit()

    def _ask_lsp_place(self, identifier: str):
        """The Mark-as-linear-span form. Tests replace this seam."""
        from kenforma.ui.lsp_dialog import ask_lsp_place

        return ask_lsp_place(self, identifier)

    def _place_oah_from_menu(self) -> None:
        """Drawing ▸ Mark as origin arrowhead — the selected named face."""
        self._place_oah_on_face(
            getattr(self, '_selected_face_identifier', '') or '')

    def _place_oah_on_face(self, identifier: str = '') -> None:
        """Rewrite the last CHAIN to ORIGIN so the origin arrowhead paints."""
        from kenforma.ui.oah_emit import apply_placement
        from kenforma.ui.picking import Refusal

        identifier = identifier or getattr(
            self, '_selected_face_identifier', '') or ''
        if getattr(self._mate_result, 'assembly', None) is not None:
            self._statusbar.show_error(
                'Origin arrowhead belongs on a part. Open the '
                'part, then mark one.')
            return
        if not identifier:
            self._statusbar.show_error(
                'Select a named face first — Mark as origin '
                'arrowhead writes DimensionKind.ORIGIN on the last '
                'DeclaredDimension on that handle.')
            return
        self._selected_face_identifier = identifier
        placement = self._ask_oah_place(identifier)
        if placement is None:
            return
        edit = apply_placement(self._editor.text(), placement)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        self._editor.setText(edit.text)
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(edit.summary)
        self._run_now_after_edit()

    def _ask_oah_place(self, identifier: str):
        """The Mark-as-origin-arrowhead form. Tests replace this seam."""
        from kenforma.ui.oah_dialog import ask_oah_place

        return ask_oah_place(self, identifier)

    def _place_afl_from_menu(self) -> None:
        """Drawing ▸ Mark as adjacent-feature line — the selected named face."""
        self._place_afl_on_face(
            getattr(self, '_selected_face_identifier', '') or '')

    def _place_afl_on_face(self, identifier: str = '') -> None:
        """Rewrite the last BASELINE to CHAIN so #834 paints."""
        from kenforma.ui.afl_emit import apply_placement
        from kenforma.ui.picking import Refusal

        identifier = identifier or getattr(
            self, '_selected_face_identifier', '') or ''
        if getattr(self._mate_result, 'assembly', None) is not None:
            self._statusbar.show_error(
                'Adjacent-feature line belongs on a part. Open the '
                'part, then mark one.')
            return
        if not identifier:
            self._statusbar.show_error(
                'Select a named face first — Mark as adjacent-'
                'feature line writes DimensionKind.CHAIN on the last '
                'DeclaredDimension on that handle.')
            return
        self._selected_face_identifier = identifier
        placement = self._ask_afl_place(identifier)
        if placement is None:
            return
        edit = apply_placement(self._editor.text(), placement)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        self._editor.setText(edit.text)
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(edit.summary)
        self._run_now_after_edit()

    def _ask_afl_place(self, identifier: str):
        """The Mark-as-adjacent-feature-line form. Tests replace this seam."""
        from kenforma.ui.afl_dialog import ask_afl_place

        return ask_afl_place(self, identifier)

    def _place_sos_from_menu(self) -> None:
        """Drawing ▸ Mark as shared-origin stack — the selected named face."""
        self._place_sos_on_face(
            getattr(self, '_selected_face_identifier', '') or '')

    def _place_sos_on_face(self, identifier: str = '') -> None:
        """Rewrite the last ORDINATE to BASELINE so #830 paints."""
        from kenforma.ui.sos_emit import apply_placement
        from kenforma.ui.picking import Refusal

        identifier = identifier or getattr(
            self, '_selected_face_identifier', '') or ''
        if getattr(self._mate_result, 'assembly', None) is not None:
            self._statusbar.show_error(
                'Shared-origin stack belongs on a part. Open the '
                'part, then mark one.')
            return
        if not identifier:
            self._statusbar.show_error(
                'Select a named face first — Mark as shared-'
                'origin stack writes DimensionKind.BASELINE on the last '
                'DeclaredDimension on that handle.')
            return
        self._selected_face_identifier = identifier
        placement = self._ask_sos_place(identifier)
        if placement is None:
            return
        edit = apply_placement(self._editor.text(), placement)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        self._editor.setText(edit.text)
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(edit.summary)
        self._run_now_after_edit()

    def _ask_sos_place(self, identifier: str):
        """The Mark-as-shared-origin-stack form. Tests replace this seam."""
        from kenforma.ui.sos_dialog import ask_sos_place

        return ask_sos_place(self, identifier)

    def _place_ors_from_menu(self) -> None:
        """Drawing ▸ Mark as opposite-rim span — the selected named face."""
        self._place_ors_on_face(
            getattr(self, '_selected_face_identifier', '') or '')

    def _place_ors_on_face(self, identifier: str = '') -> None:
        """Rewrite the last HOLE to DIAMETER so #815 paints."""
        from kenforma.ui.ors_emit import apply_placement
        from kenforma.ui.picking import Refusal

        identifier = identifier or getattr(
            self, '_selected_face_identifier', '') or ''
        if getattr(self._mate_result, 'assembly', None) is not None:
            self._statusbar.show_error(
                'Opposite-rim span belongs on a part. Open the '
                'part, then mark one.')
            return
        if not identifier:
            self._statusbar.show_error(
                'Select a named face first — Mark as opposite-'
                'rim span writes DimensionKind.DIAMETER on the last '
                'DeclaredDimension on that handle.')
            return
        self._selected_face_identifier = identifier
        placement = self._ask_ors_place(identifier)
        if placement is None:
            return
        edit = apply_placement(self._editor.text(), placement)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        self._editor.setText(edit.text)
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(edit.summary)
        self._run_now_after_edit()

    def _ask_ors_place(self, identifier: str):
        """The Mark-as-opposite-rim-span form. Tests replace this seam."""
        from kenforma.ui.ors_dialog import ask_ors_place

        return ask_ors_place(self, identifier)

    def _face_alias_for(self, identifier: str) -> str:
        """The Named faces panel's current alias, if it has one."""
        panel = getattr(self, '_named_face_panel', None)
        model = getattr(panel, 'model', None) if panel is not None else None
        if model is None or not identifier:
            return ''
        row = model.row_for_identifier(identifier)
        return (getattr(row, 'alias', '') or '') if row is not None else ''

    def _other_named_faces(self, identifier: str) -> tuple:
        """Every named-face id the panel knows, except ``identifier``."""
        panel = getattr(self, '_named_face_panel', None)
        model = getattr(panel, 'model', None) if panel is not None else None
        if model is None:
            return ()
        return tuple(
            row.identifier for row in model.all_rows()
            if getattr(row, 'identifier', '')
            and row.identifier != identifier)

    def _face_radius_mm_for(self, identifier: str):
        """The Named faces panel's predicted radius, if it has one."""
        panel = getattr(self, '_named_face_panel', None)
        model = getattr(panel, 'model', None) if panel is not None else None
        row = None
        if model is not None and identifier:
            row = model.row_for_identifier(identifier)
        return getattr(row, 'radius_mm', None)

    def _face_kind_for(self, identifier: str) -> str:
        """The Named faces panel's kind for ``identifier``, if it has one."""
        stored = getattr(self, '_selected_face_kind', '') or ''
        if stored:
            return stored
        panel = getattr(self, '_named_face_panel', None)
        model = getattr(panel, 'model', None) if panel is not None else None
        row = None
        if model is not None and identifier:
            row = model.row_for_identifier(identifier)
        return getattr(row, 'kind', '') or ''

    def _ask_draft_place(self, identifier: str):
        """The Place-draft form. Tests replace this seam."""
        from kenforma.ui.draft_dialog import ask_draft_place

        return ask_draft_place(
            self, identifier, unit=self._file_angle_unit(),
            taken_names=self._feature_names_in_use())

    def _ask_shell_place(self, identifier: str):
        """Modeless Place-shell. Tests replace this seam."""
        from kenforma.ui.shell_dialog import open_shell_place

        open_shell_place(
            self, identifier, unit=self._file_length_unit(),
            taken_names=self._feature_names_in_use(),
            on_commit=self._write_shell_placement,
        )
        return None

    def _ask_thicken_place(self, identifier: str):
        """The Place-thicken form. Tests replace this seam."""
        from kenforma.ui.thicken_dialog import ask_thicken_place

        return ask_thicken_place(
            self, identifier, unit=self._file_length_unit(),
            taken_names=self._feature_names_in_use())

    def _ask_offset_face_place(self, identifier: str):
        """The Place-offset-face form. Tests replace this seam."""
        from kenforma.ui.offset_face_dialog import ask_offset_face_place

        return ask_offset_face_place(
            self, identifier, unit=self._file_length_unit(),
            taken_names=self._feature_names_in_use(),
            source=self._editor.text())

    def _ask_delete_face_place(self, identifier: str):
        """The Place-delete-face form. Tests replace this seam."""
        from kenforma.ui.delete_face_dialog import ask_delete_face_place

        return ask_delete_face_place(
            self, identifier, taken_names=self._feature_names_in_use())

    def _file_length_unit(self) -> str:
        """Canonical length kind for Place labels and writes, else mm."""
        from kenforma.ui._source_rewrite import display_length_unit

        return display_length_unit(self._editor.text())

    def _file_angle_unit(self) -> str:
        """Canonical angle kind for Place labels and writes, else degree."""
        from kenforma.ui._source_rewrite import display_angle_unit

        return display_angle_unit(self._editor.text())

    def _edit_selected_feature(self) -> None:
        """Features ▸ Edit Feature — same path as a tree double-click."""
        name = getattr(self, '_selected_feature_name', '') or ''
        self._edit_feature(name)

    def _move_selected_feature_up(self) -> None:
        """Features ▸ Move Up — swap with the previous feature."""
        name = getattr(self, '_selected_feature_name', '') or ''
        self._reorder_feature(name, -1)

    def _move_selected_feature_down(self) -> None:
        """Features ▸ Move Down — swap with the next feature."""
        name = getattr(self, '_selected_feature_name', '') or ''
        self._reorder_feature(name, 1)

    def _suppress_selected_feature(self) -> None:
        """Suppress or unsuppress the selected feature in the file.

        One ``replace_spans`` call, then a run. Assembly and an empty
        selection refuse, and the buffer stays.
        """
        from kenforma.ui.feature_suppress import apply_suppress, apply_unsuppress
        from kenforma.ui.picking import Refusal

        if getattr(self._mate_result, 'assembly', None) is not None:
            self._statusbar.show_error(
                'Suppress a feature in its part file, not in the assembly.')
            return
        name = getattr(self, '_selected_feature_name', '') or ''
        if not name:
            self._statusbar.show_error(
                'Select a feature in the feature tree first.')
            return
        part = getattr(self, '_last_part', None)
        feature = None
        if part is not None:
            for node in getattr(part, 'features', ()) or ():
                if getattr(node, 'name', None) == name:
                    feature = node
                    break
        ids = getattr(part, '_file_suppressed_ids', None) or set()
        file_suppressed = feature is not None and id(feature) in ids
        from kenforma.ui.feature_name import features_in_use
        source = self._editor.text()
        if file_suppressed:
            edit = apply_unsuppress(source, name)
        else:
            occurrence = 0
            if part is not None and feature is not None:
                occurrence = sum(
                    1 for node in part.features
                    if node is not feature
                    and getattr(node, 'name', None) == name
                    and part.features.index(node) < part.features.index(feature)
                )
            edit = apply_suppress(
                source, name, occurrence=occurrence,
                taken_names=features_in_use(part))
        if isinstance(edit, Refusal):
            self._statusbar.show_error(edit.message)
            return
        from kenforma.ui.source_undo import apply_replace_spans
        writer = getattr(getattr(self, '_editor', None), 'replace_spans', None)
        written = apply_replace_spans(
            writer,
            list(edit.edits),
            label='Suppress feature',
            source_undo=KenformaMainWindow._feature_source_undo(self),
        )
        if written:
            self._statusbar.show_error(written)
            return
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(edit.summary)
        self._run_now_after_edit()

    def _on_feature_suppress_requested(self, name: str) -> None:
        self._selected_feature_name = name or ''
        self._suppress_selected_feature()

    def _on_feature_reorder_requested(self, name: str, delta: int) -> None:
        """A feature-tree Move up / Move down."""
        self._selected_feature_name = name or ''
        self._reorder_feature(name, delta)

    def _reorder_feature(self, name: str, delta: int) -> None:
        """Swap ``name`` with its neighbour in the editor buffer.

        Editor ``setText`` then ``_run_now_after_edit`` — the Edit
        Feature write path, not ``Part._undo_stack`` and not chrome.
        A climb that would use a name before it is defined is a
        status line.
        """
        from kenforma.ui.feature_reorder import apply_reorder
        from kenforma.ui.picking import Refusal

        if getattr(self._mate_result, 'assembly', None) is not None:
            self._statusbar.show_error(
                'Reorder a feature in its part file, not in the assembly.')
            return
        name = name or getattr(self, '_selected_feature_name', '') or ''
        if name:
            self._selected_feature_name = name
        if not name:
            self._statusbar.show_error(
                'Select a feature in the feature tree first.')
            return
        edit = apply_reorder(self._editor.text(), name, delta, label=name)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        self._editor.setText(edit.text)
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(edit.summary)
        self._run_now_after_edit()

    def _feature_names_in_use(self) -> tuple:
        """Names on the part the tree is showing. Empty when there is none."""
        from kenforma.ui.feature_name import names_in_use
        return names_in_use(getattr(self, '_last_part', None))

    def _blocks_new_feature_name(self, name: str) -> bool:
        """True when a create must not write ``name``.

        A blank name is the kernel auto-name and is not a user name.
        A duplicate or a whitespace-only name is refused here so the
        editor buffer, the Part, and both undo stacks stay as they
        were. The dialog shows the same sentence inline; this is the
        backstop for a placement that already carries the name.
        """
        from kenforma.ui.feature_name import feature_name_message

        if name is None or name == '':
            return False
        message = feature_name_message(self._feature_names_in_use(), name)
        if message is None:
            return False
        self._statusbar.show_error(message)
        return True

    def _rename_selected_feature(self) -> None:
        """Features ▸ Rename Feature, and the command palette."""
        tree = getattr(self._viewport, '_feature_tree_widget', None)
        name = getattr(self, '_selected_feature_name', '') or ''
        if tree is None or not hasattr(tree, 'begin_rename') or not name:
            self._statusbar.show_error(
                'Select a feature in the feature tree first.')
            return
        if not tree.begin_rename(name):
            self._statusbar.show_error(
                f'{name} is not on the feature tree.')

    def _on_feature_rename_requested(self, old: str, new: str,
                                     occurrence: int) -> None:
        """A feature-tree rename that already passed the inline check."""
        self._rename_feature(old, new, occurrence)

    def _rename_feature(self, old: str, new: str, occurrence: int = 0) -> bool:
        """Rewrite one feature's name in the editor buffer.

        A duplicate, a blank name, or a rename to the name it already
        has does not call ``setText`` and does not run. That leaves
        ``Part._undo_stack`` and the chrome stack alone. A name that
        is free is the same write as Edit Feature.
        """
        from kenforma.ui.feature_name import (
            feature_name_message, rename_taken_names,
        )
        from kenforma.ui.feature_rename import apply_rename
        from kenforma.ui.picking import Refusal

        if getattr(self._mate_result, 'assembly', None) is not None:
            self._statusbar.show_error(
                'Rename a feature in its part file, not in the assembly.')
            return False
        old = '' if old is None else str(old)
        new = '' if new is None else str(new)
        if new == old:
            return False
        live = rename_taken_names(getattr(self, '_last_part', None))
        message = feature_name_message(
            tuple(item[0] for item in live), new, current=old or None)
        if message:
            self._statusbar.show_error(message)
            return False
        edit = apply_rename(
            self._editor.text(), old, new,
            occurrence=int(occurrence), taken_names=live)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return False
        if edit.text == self._editor.text():
            return False
        self._editor.setText(edit.text)
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._selected_feature_name = new
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(edit.summary)
        self._run_now_after_edit()
        return True

    def _on_feature_edit_requested(self, name: str) -> None:
        """A feature-tree Edit / double-click on an editable row."""
        self._selected_feature_name = name or ''
        self._edit_feature(name)

    def _edit_feature(self, name: str) -> bool:
        """Open the hole / extrude / fillet / revolve / chamfer /
        loft / draft / shell / sweep / mirror / pattern dialog and
        write back.

        Editor ``setText`` then ``_run_now_after_edit`` — the
        Place-hole write path, not ``Part._undo_stack`` and not
        chrome. A kind this slice cannot edit is a status line, not
        a stub dialog.
        """
        from kenforma.ui.feature_edit import (
            ChamferEdit, DeleteFaceEdit, DraftEdit, ExtrudeEdit, FilletEdit,
            HoleEdit, LoftEdit, MirrorEdit, OffsetFaceEdit,
            PatternCircularEdit, PatternLinearEdit, RevolveEdit, RibEdit,
            ShellEdit, SweepEdit, ThickenEdit,
            PatternCurveEdit, PatternFillEdit, PatternSketchEdit,
            apply_edit, edit_from_source, is_editable_feature,
        )
        from kenforma.ui.feature_name import features_in_use
        from kenforma.ui.picking import Refusal

        if getattr(self._mate_result, 'assembly', None) is not None:
            self._statusbar.show_error(
                'Edit a feature in its part file, not in the assembly.')
            return False
        name = name or getattr(self, '_selected_feature_name', '') or ''
        if name:
            self._selected_feature_name = name
        feature = self._selected_feature()
        if not name:
            self._statusbar.show_error(
                'Select a feature in the feature tree first.')
            return False
        # ``_selected_feature`` reads ``active_features``. A suppressed
        # or rolled-back sketch is still on ``part.features``; without
        # this lookup Edit Sketch fell through to the revolve refusal.
        if feature is None:
            part = getattr(self, '_last_part', None)
            for node in getattr(part, 'features', ()) or ():
                if getattr(node, 'name', None) != name:
                    continue
                if str(getattr(node, 'kind', '') or '') not in (
                        'sketch', 'wrapped_section'):
                    continue
                self._statusbar.show_error(str(Refusal(
                    f'{name} is suppressed or rolled back.',
                    'Unsuppress it or rebuild from it before Edit Sketch.')))
                return False
        if feature is not None and str(
                getattr(feature, 'kind', '') or '') in (
                'sketch', 'wrapped_section'):
            from kenforma.ui.sketch_reenter import placed_for_sketch_feature
            placed = placed_for_sketch_feature(
                getattr(self, '_last_part', None), feature)
            if isinstance(placed, Refusal):
                self._statusbar.show_error(str(placed))
                return False
            self._sitting_sketch_node = feature
            self._apply_sketch_plane(placed, feature=feature)
            return True
        if feature is not None and not is_editable_feature(feature):
            self._statusbar.show_error(
                f'{name} has no edit dialog yet — this slice edits '
                f'Part.hole, extrude / cut_extrude depth, fillet '
                f'radius, revolve angle, chamfer distance, loft, '
                f'draft angle, shell thickness, thicken, offset face, '
                f'delete face, sweep length, mirror, pattern, and rib.')
            return False

        unit = self._document_length_unit()
        part = getattr(self, '_last_part', None)
        live = features_in_use(getattr(self, '_last_part', None))
        if feature is not None and part is not None:
            feature._part_features = tuple(getattr(part, 'features', ()) or ())
        current = edit_from_source(
            self._editor.text(), name, feature, unit=unit, live=live)
        if isinstance(current, Refusal):
            self._statusbar.show_error(str(current))
            return False
        if isinstance(current, ExtrudeEdit):
            asked = self._ask_extrude_edit(current, unit=unit)
        elif isinstance(current, HoleEdit):
            asked = self._ask_hole_edit(current, unit=unit)
        elif isinstance(current, FilletEdit):
            asked = self._ask_fillet_edit(current, unit=unit)
        elif isinstance(current, RevolveEdit):
            asked = self._ask_revolve_edit(
                current, unit=getattr(current, 'angle_unit', 'degree'))
        elif isinstance(current, ChamferEdit):
            asked = self._ask_chamfer_edit(current, unit=unit)
        elif isinstance(current, LoftEdit):
            asked = self._ask_loft_edit(current, unit=unit)
        elif isinstance(current, DraftEdit):
            asked = self._ask_draft_edit(
                current, unit=getattr(current, 'angle_unit', 'degree'))
        elif isinstance(current, ShellEdit):
            asked = self._ask_shell_edit(current, unit=unit)
        elif isinstance(current, ThickenEdit):
            asked = self._ask_thicken_edit(current, unit=unit)
        elif isinstance(current, OffsetFaceEdit):
            asked = self._ask_offset_face_edit(current, unit=unit)
        elif isinstance(current, DeleteFaceEdit):
            asked = self._ask_delete_face_edit(current)
        elif isinstance(current, SweepEdit):
            asked = self._ask_sweep_edit(
                current, unit=unit, sketches=self._sweep_sketch_names())
        elif isinstance(current, MirrorEdit):
            asked = self._ask_mirror_edit(current, unit=unit)
        elif isinstance(current, PatternLinearEdit):
            asked = self._ask_pattern_linear_edit(current, unit=unit)
        elif isinstance(current, PatternCircularEdit):
            asked = self._ask_pattern_circular_edit(current, unit=unit)
        elif isinstance(current, PatternCurveEdit):
            asked = self._ask_pattern_curve_edit(current, unit=unit)
        elif isinstance(current, PatternSketchEdit):
            asked = self._ask_pattern_sketch_edit(current, unit=unit)
        elif isinstance(current, PatternFillEdit):
            asked = self._ask_pattern_fill_edit(current, unit=unit)
        elif isinstance(current, RibEdit):
            asked = self._ask_rib_edit(current, unit=unit)
        else:
            self._statusbar.show_error(
                f'{name} has no edit dialog yet — this slice edits '
                f'Part.hole, extrude / cut_extrude depth, fillet '
                f'radius, revolve angle, chamfer distance, loft, '
                f'draft angle, shell thickness, thicken, offset face, '
                f'delete face, sweep length, mirror, pattern, and rib.')
            return False
        if asked is None:
            return False
        apply_unit = unit
        if isinstance(asked, (RevolveEdit, DraftEdit)):
            apply_unit = getattr(asked, 'angle_unit', '') or ''
        before = self._editor.text()
        edit = apply_edit(
            before, asked, unit=apply_unit, live=live)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return False
        from kenforma.ui._source_rewrite import is_noop
        if is_noop(before, edit.text):
            return True
        if isinstance(asked, RibEdit):
            from kenforma.ui.picking import Refusal
            from kenforma.ui.rib_emit import RibValidateWarning
            checked = self._validate_rib_source(edit.text)
            if isinstance(checked, Refusal):
                self._statusbar.show_error(str(checked))
                return False
            self._editor.setText(edit.text)
            if edit.call_line:
                self._editor.go_to_line(edit.call_line)
            self._dirty = True
            self._update_title()
            if isinstance(checked, RibValidateWarning):
                summary = f'{edit.summary} — {checked}'
            else:
                summary = edit.summary
            self._run_now_after_edit()
            self._show_rib_status(summary, name)
            return True
        if isinstance(asked, (FilletEdit, ChamferEdit)):
            from kenforma.ui.rounding_emit import replacement_span
            before = self._editor.text()
            span = replacement_span(before, edit.text)
            if span is None:
                return True
            message = self._apply_replace_spans(
                [span],
                label=edit.summary or f'Edit {name}',
                source_undo=self._feature_source_undo(),
            )
            if message:
                self._statusbar.show_error(message)
                return False
            if edit.call_line:
                self._editor.go_to_line(edit.call_line)
            self._dirty = True
            self._update_title()
            self._statusbar.show_message(edit.summary)
            if not self._auto_is_on():
                self._run_now_after_edit()
            return True
        if isinstance(asked, (ThickenEdit, OffsetFaceEdit, DeleteFaceEdit)):
            from kenforma.part.face_ops import FACE_OP_EDIT_NO_SPAN
            from kenforma.ui.hole_emit import replacement_span
            before = self._editor.text()
            span = replacement_span(before, edit.text)
            if span is None:
                self._statusbar.show_error(FACE_OP_EDIT_NO_SPAN)
                return False
            message = self._apply_replace_spans(
                [span],
                label=edit.summary or f'Edit {name}',
                source_undo=self._feature_source_undo(),
            )
            if message:
                self._statusbar.show_error(message)
                return False
            if edit.call_line:
                self._editor.go_to_line(edit.call_line)
            self._dirty = True
            self._update_title()
            self._statusbar.show_message(edit.summary)
            if not self._auto_is_on():
                self._run_now_after_edit()
                self._note_face_op_after_run(name)
            return True
        if isinstance(asked, HoleEdit):
            if not self._replace_hole_source(edit.text, label='Hole Wizard'):
                return False
        elif isinstance(asked, SweepEdit):
            if not self._replace_sweep_source(edit.text, label='Sweep…'):
                return False
        elif isinstance(asked, ShellEdit):
            if not self._replace_shell_source(
                    edit.text, label=edit.summary or f'Edit {name}'):
                return False
        elif isinstance(asked, RevolveEdit):
            if not self._replace_revolve_source(
                    edit.text, label=edit.summary or f'Edit {name}'):
                return False
        elif isinstance(asked, (PatternCurveEdit, PatternSketchEdit,
                                PatternFillEdit)):
            if not self._replace_feature_source(
                    edit.text, label=edit.summary or f'Edit {name}'):
                return False
        else:
            self._editor.setText(edit.text)
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(edit.summary)
        self._run_now_after_edit()
        return True

    def _document_length_unit(self) -> str:
        """The length unit the open file already imports, else mm."""
        from kenforma.ui._source_rewrite import display_length_unit

        return display_length_unit(self._editor.text())

    def _ask_hole_edit(self, edit, *, unit: str = 'mm'):
        """The Edit-hole form. Tests replace this seam.

        The real wizard is modeless and writes on accept. Returning
        None lets that callback own the write. A test that returns a
        HoleEdit still goes through ``_edit_feature``.
        """
        from kenforma.ui.feature_edit import HoleEdit, apply_edit
        from kenforma.ui.hole_dialog import hole_dialog_for_edit
        from kenforma.ui.picking import Refusal
        from kenforma.ui.pick_session import start
        dialog = hole_dialog_for_edit(self, edit, unit=unit)

        def _commit():
            placement = dialog.placement()
            asked = HoleEdit(
                name=edit.name,
                kind=placement.kind,
                size=placement.size,
                through=placement.through,
                depth=placement.depth,
                thread=placement.thread or getattr(edit, 'thread', None),
                hand=placement.hand,
                face=getattr(edit, 'face', ''),
                fit=None if placement.kind == 'tapped' else placement.fit,
                center=placement.center,
            )
            result = apply_edit(self._editor.text(), asked, unit=unit)
            if isinstance(result, Refusal):
                self._statusbar.show_error(str(result))
                return
            if not self._replace_hole_source(result.text, label='Hole Wizard'):
                return
            if result.call_line:
                self._editor.go_to_line(result.call_line)
            self._dirty = True
            self._update_title()
            self._statusbar.show_message(result.summary)
            self._run_now_after_edit()

        start(dialog, pick_filter=dialog.filter_hit,
              on_preview=dialog.preview_hit, on_commit=_commit)
        dialog.show()
        return None

    def _ask_extrude_edit(self, edit, *, unit: str = 'mm'):
        """The Edit-extrude depth form. Tests replace this seam."""
        from kenforma.ui.extrude_dialog import ask_extrude_edit
        return ask_extrude_edit(self, edit, unit=unit)

    def _ask_rib_edit(self, edit, *, unit: str = 'mm'):
        """The Edit-rib form. Tests replace this seam."""
        from kenforma.ui.rib_dialog import ask_rib_edit
        return ask_rib_edit(self, edit, unit=unit)

    def _ask_fillet_edit(self, edit, *, unit: str = 'mm'):
        """The Edit-fillet radius form. Tests replace this seam."""
        from kenforma.ui.fillet_dialog import ask_fillet_edit
        return ask_fillet_edit(self, edit, unit=unit)

    def _ask_revolve_edit(self, edit, *, unit: str = 'degree'):
        """The Edit-revolve angle form. Tests replace this seam."""
        from kenforma.ui.revolve_dialog import ask_revolve_edit
        return ask_revolve_edit(self, edit, unit=unit)

    def _ask_chamfer_edit(self, edit, *, unit: str = 'mm'):
        """The Edit-chamfer distance form. Tests replace this seam."""
        from kenforma.ui.chamfer_dialog import ask_chamfer_edit
        return ask_chamfer_edit(self, edit, unit=unit)

    def _ask_loft_edit(self, edit, *, unit: str = 'mm', sketches=()):
        """The Edit-loft form. Tests replace this seam."""
        from kenforma.ui.loft_dialog import ask_loft_edit
        return ask_loft_edit(
            self, edit, unit=unit,
            sketches=sketches or self._sweep_sketch_names())

    def _ask_draft_edit(self, edit, *, unit: str = 'degree'):
        """The Edit-draft angle form. Tests replace this seam."""
        from kenforma.ui.draft_dialog import ask_draft_edit
        return ask_draft_edit(self, edit, unit=unit)

    def _ask_thicken_edit(self, edit, *, unit: str = 'mm'):
        """The Edit-thicken form. Tests replace this seam."""
        from kenforma.ui.thicken_dialog import ask_thicken_edit
        return ask_thicken_edit(self, edit, unit=unit)

    def _ask_offset_face_edit(self, edit, *, unit: str = 'mm'):
        """The Edit-offset-face form. Tests replace this seam."""
        from kenforma.ui.offset_face_dialog import ask_offset_face_edit
        return ask_offset_face_edit(
            self, edit, unit=unit, source=self._editor.text())

    def _ask_delete_face_edit(self, edit):
        """The Edit-delete-face form. Tests replace this seam."""
        from kenforma.ui.delete_face_dialog import ask_delete_face_edit
        return ask_delete_face_edit(self, edit)

    def _ask_shell_edit(self, edit, *, unit: str = 'mm'):
        """Modeless Edit-shell. Tests replace this seam."""
        from kenforma.ui.feature_edit import apply_edit
        from kenforma.ui.picking import Refusal
        from kenforma.ui.shell_dialog import open_shell_edit

        def _commit(asked):
            result = apply_edit(self._editor.text(), asked, unit=unit)
            if isinstance(result, Refusal):
                self._statusbar.show_error(str(result))
                return
            if not self._replace_shell_source(
                    result.text, label=result.summary or f'Edit {edit.name}'):
                return
            if result.call_line:
                self._editor.go_to_line(result.call_line)
            self._dirty = True
            self._update_title()
            self._statusbar.show_message(result.summary)
            if not self._auto_is_on():
                self._run_now_after_edit()

        open_shell_edit(self, edit, unit=unit, on_commit=_commit)
        return None

    def _ask_sweep_edit(self, edit, *, unit: str = 'mm', sketches=()):
        """The Edit-sweep form. Tests replace this seam."""
        from kenforma.ui.sweep_dialog import ask_sweep_edit
        return ask_sweep_edit(
            self, edit, unit=unit, sketches=sketches or self._sweep_sketch_names())

    def _ask_mirror_edit(self, edit, *, unit: str = 'mm'):
        """The Edit-mirror form. Tests replace this seam."""
        from kenforma.ui.mirror_dialog import ask_mirror_edit
        return ask_mirror_edit(self, edit, unit=unit)

    def _ask_pattern_linear_edit(self, edit, *, unit: str = 'mm'):
        """The Edit-linear-pattern spacing form. Tests replace this seam."""
        from kenforma.ui.pattern_dialog import ask_pattern_linear_edit
        return ask_pattern_linear_edit(self, edit, unit=unit)

    def _ask_pattern_circular_edit(self, edit, *, unit: str = 'degree'):
        """The Edit-circular-pattern count form. Tests replace this seam."""
        from kenforma.ui.pattern_dialog import ask_pattern_circular_edit
        return ask_pattern_circular_edit(self, edit, unit=unit)

    def _ask_pattern_curve_edit(self, edit, *, unit: str = 'mm'):
        """The Edit-curve-pattern count / align form. Tests replace this seam."""
        from kenforma.ui.pattern_dialog import ask_pattern_curve_edit
        return ask_pattern_curve_edit(self, edit, unit=unit)

    def _ask_pattern_sketch_edit(self, edit, *, unit: str = 'mm'):
        """The Edit-sketch-pattern confirm form. Tests replace this seam."""
        from kenforma.ui.pattern_dialog import ask_pattern_sketch_edit
        return ask_pattern_sketch_edit(self, edit, unit=unit)

    def _ask_pattern_fill_edit(self, edit, *, unit: str = 'mm'):
        """The Edit-fill-pattern spacing form. Tests replace this seam."""
        from kenforma.ui.pattern_dialog import ask_pattern_fill_edit
        return ask_pattern_fill_edit(self, edit, unit=unit)

    def _apply_sketch_plane(self, placed, feature=None) -> None:
        """Hand a placed frame to the viewport overlay."""
        from kenforma.ui.sketch_on_plane import pin_placed

        if getattr(self._viewport, 'sketch_plane', None) is not None:
            self._exit_sketch()
        placed = pin_placed(placed, feature) or placed
        part = getattr(self, '_last_part', None)
        viewport_part = getattr(self._viewport, '_part', None)
        if part is not None and viewport_part is not part:
            if feature is None or any(
                    feat is feature
                    for feat in getattr(part, 'features', ()) or ()):
                self._viewport._part = part
        ok = self._viewport.set_sketch_plane(placed, feature=feature)
        if not ok:
            self._publish_sitting_gone()
            return
        fn = str(getattr(placed, 'sketch_function', '') or '')
        if fn:
            n, _prev = getattr(self, '_sketch_entry_seq', (0, ''))
            self._sketch_entry_seq = (int(n) + 1, fn)
        note_select = getattr(self._viewport, 'note_dof_select', None)
        if note_select is not None:
            note_select()
        if placed.kind == 'face':
            self._highlight_face(placed.instance_name, placed.identifier)
        self._refresh_authoring_chrome()
        self._sketch_on_plane_action.setChecked(
            bool(self._sketch_on_plane.active))
        self._refresh_sketch_on_plane_actions()
        from kenforma.ui.sketch_normal_to import begin_entry
        begin_entry(self, placed)

    def _rebind_sitting_lineno(
            self, lineno: int, name: str = '', body_key=()) -> None:
        """Restamp an existing Edit Sketch pin. Does not re-resolve.

        Sketch on Plane stays unpinned. A stroke SourceEdit may name
        the unused last-on-plane ``@part.sketch`` assignment; minting
        that line would make Run treat a missing FeatureNode as
        SITTING_GONE.
        """
        from dataclasses import replace
        from kenforma.ui.picking import Refusal
        from kenforma.ui.sketch_emit import (
            _body_key_after_write, _function_def_at, _parse,
        )

        viewport = getattr(self, '_viewport', None)
        placed = getattr(viewport, 'sketch_plane', None)
        if placed is None:
            return
        existing = int(getattr(placed, 'sketch_lineno', 0) or 0)
        if existing < 1:
            return
        line = int(lineno or 0) or existing
        if line < 1:
            return
        text = ''
        editor = getattr(self, '_editor', None)
        if editor is not None:
            text = editor.text()
        key = tuple(body_key or ())
        if text:
            key = _body_key_after_write(text, line) or key
        stamped = str(name or '')
        if not stamped and text:
            parsed = _parse(text)
            if not isinstance(parsed, Refusal):
                node = _function_def_at(parsed, line)
                if node is not None:
                    stamped = str(getattr(node, 'name', '') or '')
        if not stamped:
            feat = getattr(viewport, '_sitting_feature', None)
            if feat is not None:
                params = getattr(feat, 'params', None) or {}
                stamped = str(
                    params.get('function') or getattr(feat, 'name', '') or '')
        updates = {'sketch_lineno': line}
        if stamped:
            updates['sketch_function'] = stamped
        if key:
            updates['sketch_body_key'] = key
        old_ident = (
            existing,
            tuple(getattr(placed, 'sketch_body_key', ()) or ()),
        )
        new_ident = (line, key) if key else old_ident
        from kenforma.ui.sketch_normal_to import rebind_user_sketch_visibility
        rebind_user_sketch_visibility(
            self, old_ident, new_ident,
            feat=getattr(viewport, '_sitting_feature', None),
            name=stamped)
        try:
            viewport._sketch_plane = replace(placed, **updates)
        except TypeError:
            return

    def _publish_sitting_gone(self) -> None:
        """Show the stale-pin refusal. Writes nothing."""
        from kenforma.ui.sketch_dof import SITTING_GONE

        message = getattr(self._viewport, '_sitting_gone', None) or SITTING_GONE
        status = getattr(self, '_statusbar', None)
        if status is not None:
            status.show_error(message)

    def _normal_to_sketch(self) -> None:
        """View ▸ Normal To. Looks at the sitting plane. No undo."""
        from kenforma.ui.sketch_normal_to import look_normal_to
        look_normal_to(self)

    def _toggle_auto_normal_to(self, on: bool) -> None:
        """View ▸ Auto Normal To. On by default. Stored in QSettings."""
        from kenforma.ui.sketch_normal_to import AUTO_NORMAL_TO_SETTING

        settings = self._settings()
        settings.setValue(AUTO_NORMAL_TO_SETTING, bool(on))
        settings.sync()

    def _finish_sketch_entry_camera(self) -> None:
        """Jump the 300 ms entry look to its end. Tests call this."""
        from kenforma.ui.sketch_normal_to import finish_entry_camera
        finish_entry_camera(self)

    def _restore_sketch_entry_view(self) -> bool:
        """Put the pre-entry camera and visibility back. No undo."""
        from kenforma.ui.sketch_normal_to import restore_entry
        return restore_entry(self)

    def _discard_sketch_entry_view(self) -> bool:
        """Drop the entry snapshot without restoring. New / Open."""
        from kenforma.ui.sketch_normal_to import discard_entry
        return discard_entry(self)

    def _reapply_sketch_entry_isolation(self) -> bool:
        """Keep hide/dim/ghost after a mid-sketch rerun."""
        from kenforma.ui.sketch_normal_to import reapply_isolation
        return reapply_isolation(self)

    def _consume_enter_for_sketch_tool(self) -> bool:
        """True when Enter belongs to a pending stroke, value box, or Move."""
        viewport = getattr(self, '_viewport', None)
        if viewport is None:
            return False
        if getattr(viewport, 'smart_dimension', False):
            commit = getattr(self, '_smart_dimension_commit', None)
            if callable(commit):
                commit()
            return True
        gl = self._gl()
        triad = getattr(gl, '_triad_session', None) if gl is not None else None
        if triad is not None and getattr(triad, 'active', False):
            self._commit_triad()
            return True
        if self._sketch_in_progress():
            return True
        if getattr(viewport, 'sketch_tool', '') == 'convert_entities':
            self._start_sketch_convert(require_selection=True)
            return True
        if getattr(viewport, 'sketch_tool', '') == 'close_to_model':
            self._start_sketch_close_to_model(require_selection=True)
            return True
        return False

    def _sync_sketch_draw_mode(self) -> None:
        """Drawing takes the left button only on a writable plane.

        Mate mode still owns the click: if it is on, drawing is off
        even when XY is sitting.
        """
        from kenforma.ui.sketch_draw import can_author

        drawable = can_author(getattr(self._viewport, 'sketch_plane', None))
        mate_on = bool(getattr(self, '_mate', None) and self._mate.active)
        if mate_on and getattr(self._viewport, 'set_constraint_kind', None):
            self._viewport.set_constraint_kind(None)
        if mate_on and getattr(self._viewport, 'set_trim_kind', None):
            self._viewport.set_trim_kind(None)
        if mate_on and getattr(self._viewport, 'set_corner_kind', None):
            self._viewport.set_corner_kind(None)
        was = bool(getattr(self._viewport, 'sketch_draw_mode', False))
        self._viewport.set_sketch_draw_mode(drawable and not mate_on)
        now = bool(getattr(self._viewport, 'sketch_draw_mode', False))
        if was != now:
            self._reset_sketch_history_depths(clear_shared=True)
        if drawable and not mate_on:
            self._refresh_overlay_lines()
        self._refresh_undo_redo_actions()

    def _set_sketch_flyout_tool(self, family: str) -> None:
        from kenforma.ui.sketch_flyouts import resolve_family
        if family == 'arc':
            viewport = getattr(self, '_viewport', None)
            session = (
                getattr(viewport, '_draw_session', None)
                if viewport is not None else None)
            toggle = getattr(session, 'toggle_chain_arc', None)
            if callable(toggle) and toggle():
                show = getattr(viewport, '_show_sketch_draft', None)
                if callable(show):
                    show(getattr(session, 'draft', None))
                hint = getattr(session, 'status_hint', '') or ''
                if hint:
                    self._statusbar.show_message(hint)
                return
        self._set_sketch_tool(
            resolve_family(family, self._settings(), letter=True))

    def _set_sketch_tool(self, tool: str) -> None:
        """Pin the left-button gesture to line/circle, arc, rectangle, polygon, slot, spline, or ellipse."""
        from kenforma.ui.sketch_draw import (
            TOOL_ARC, TOOL_CENTER_RECTANGLE, TOOL_CENTER_SLOT, TOOL_CENTERLINE,
            TOOL_CIRCLE, TOOL_DYNAMIC_MIRROR, TOOL_ELLIPSE, TOOL_LINE,
            TOOL_POINT, TOOL_POLYGON, TOOL_RECTANGLE, TOOL_REGULAR_POLYGON,
            TOOL_SELECT, TOOL_SLOT, TOOL_SPLINE, TOOL_TEXT,
        )
        from kenforma.ui.sketch_flyouts import remember, sync_sketch_toolbar

        if getattr(self._viewport, 'set_sketch_tool', None) is None:
            return
        if tool == TOOL_DYNAMIC_MIRROR:
            session = self._dynamic_mirror_session()
            if session.armed:
                session.disarm()
                self._sync_dynamic_mirror_overlay()
                remember(TOOL_SELECT, self._settings())
                self._shape_reset_length()
                self._leave_smart_dimension_ui()
                self._viewport.set_sketch_tool(TOOL_SELECT)
                self._refresh_sketch_on_plane_actions()
                sync_sketch_toolbar(self)
                from kenforma.ui.sketch_dynamic_mirror import STATUS_ENDED
                self._statusbar.show_message(STATUS_ENDED)
                return
        remember(tool, self._settings())
        self._shape_reset_length()
        self._leave_smart_dimension_ui()
        self._viewport.set_sketch_tool(tool)
        from kenforma.ui.sketch_draw import TRANSFORM_TOOLS
        session = getattr(self._viewport, '_draw_session', None)
        if session is not None and tool in TRANSFORM_TOOLS:
            session.selection = self._sketch_delete_targets()
        self._refresh_sketch_on_plane_actions()
        sync_sketch_toolbar(self)
        # sketch_tool stays the draw gesture; constraint kind is cleared
        # inside set_sketch_tool so auto remains the default path.
        if tool == TOOL_SELECT:
            self._statusbar.show_message('Select. The sketch stays up.')
        elif tool == TOOL_ARC:
            self._statusbar.show_message(
                'Arc: click-drag from the centre to the start, then '
                'click the end. Esc cancels.')
        elif tool == TOOL_LINE:
            self._statusbar.show_message(
                'Line: click-click or drag. Type a length and Enter. '
                'Esc or double-click ends the chain.')
        elif tool == TOOL_POINT:
            self._statusbar.show_message(
                'Point: click to place a sketch point. Esc ends.')
        elif tool == TOOL_CENTERLINE:
            self._statusbar.show_message(
                'Centerline: click-click or drag a construction line. '
                'Type a length and Enter. Esc or double-click ends the chain.')
        elif tool == TOOL_CIRCLE:
            self._statusbar.show_message(
                'Circle: click the centre, then click the radius. '
                'Esc cancels.')
        elif tool == TOOL_RECTANGLE:
            self._statusbar.show_message(
                'Rectangle: click-drag a corner to the opposite corner. '
                'Esc cancels.')
        elif tool == TOOL_CENTER_RECTANGLE:
            self._statusbar.show_message(
                'Center rectangle: click the centre, then a corner. '
                'Type a length for a square. Esc cancels.')
        elif tool == TOOL_POLYGON:
            self._statusbar.show_message(
                'Polygon: click three or more vertices, then click the '
                'first again to close. Esc cancels.')
        elif tool == TOOL_REGULAR_POLYGON:
            self._statusbar.show_message(
                'Regular polygon: click the centre, then a vertex or side. '
                'Type 3–32 for sides. Tab toggles inscribed/circumscribed. '
                'Type . then a length and Enter for the radius. Esc cancels.')
        elif tool == TOOL_SLOT:
            self._statusbar.show_message(
                'Slot: click-drag the two centres, then click off the '
                'centre-line for the half-width. Type the width and Enter. '
                'Esc cancels.')
        elif tool == TOOL_CENTER_SLOT:
            self._statusbar.show_message(
                'Centre-point slot: click the centre, then one end, then '
                'the half-width. Type a length and Enter. Esc cancels.')
        elif tool == TOOL_SPLINE:
            self._statusbar.show_message(
                'Spline: click interpolation points, then click the '
                'last again to finish or the first to close. Esc cancels.')
        elif tool == TOOL_ELLIPSE:
            self._statusbar.show_message(
                'Ellipse: click-drag from the centre to the major-axis '
                'end, then click off the axis for the half-width. Esc cancels.')
        elif tool == 'convert_entities':
            from kenforma.ui.sketch_convert import STATUS_CONVERT
            self._statusbar.show_message(STATUS_CONVERT)
            self._start_sketch_convert(require_selection=False)
        elif tool == 'close_to_model':
            from kenforma.ui.sketch_close_to_model import STATUS_CLOSE
            self._statusbar.show_message(STATUS_CLOSE)
            self._start_sketch_close_to_model(require_selection=False)
        elif tool == 'infinite_line':
            from kenforma.ui.sketch_flyouts import STATUS_INFINITE_LINE
            self._statusbar.show_message(STATUS_INFINITE_LINE)
        elif tool == TOOL_TEXT:
            from kenforma.ui.sketch_flyouts import STATUS_TEXT
            self._statusbar.show_message(STATUS_TEXT)
        elif tool == TOOL_DYNAMIC_MIRROR:
            from kenforma.ui.sketch_dynamic_mirror import STATUS_PICK
            self._statusbar.show_message(STATUS_PICK)
        else:
            from kenforma.ui.sketch_flyouts import tool_status_hint
            self._statusbar.show_message(tool_status_hint(tool) or (
                'Line / circle: drag a line, or click-radius a circle. '
                'Esc cancels.'))

    def _dynamic_mirror_session(self):
        viewport = getattr(self, '_viewport', None)
        if viewport is None:
            raise RuntimeError('Dynamic Mirror needs a viewport.')
        return viewport.dynamic_mirror_session()

    def _sync_dynamic_mirror_overlay(self) -> None:
        viewport = getattr(self, '_viewport', None)
        if viewport is None:
            return
        overlay = viewport._sketch_overlay()
        if overlay is None:
            return
        session = getattr(viewport, '_dynamic_mirror', None)
        setter = getattr(overlay, 'set_dynamic_mirror_axis', None)
        if setter is not None:
            setter(None if session is None else session.axis)
        from kenforma.ui.sketch_flyouts import sync_sketch_toolbar
        sync_sketch_toolbar(self)
        self._refresh_sketch_on_plane_actions()

    def _pick_dynamic_mirror_axis(self, entity) -> None:
        from kenforma.ui.picking import Refusal
        from kenforma.ui.sketch_dynamic_mirror import STATUS_ARMED
        from kenforma.ui.sketch_draw import TOOL_LINE
        from kenforma.ui.sketch_flyouts import sync_sketch_toolbar

        result = self._dynamic_mirror_session().arm(entity)
        if isinstance(result, Refusal):
            self._statusbar.show_error(str(result))
            return
        self._sync_dynamic_mirror_overlay()
        self._viewport.set_sketch_tool(TOOL_LINE)
        self._refresh_sketch_on_plane_actions()
        sync_sketch_toolbar(self)
        self._statusbar.show_message(STATUS_ARMED)

    def _shape_type_digit(self, digit: int) -> bool:
        """Type a regular-polygon side count. True when the tool ate it."""
        viewport = getattr(self, '_viewport', None)
        if viewport is None or getattr(viewport, 'sketch_tool', '') != (
                'regular_polygon'):
            return False
        session = getattr(viewport, '_draw_session', None)
        typer = getattr(session, 'type_digit', None)
        if not callable(typer):
            return False
        self._shape_reset_length()
        draft = typer(digit)
        show = getattr(viewport, '_show_sketch_draft', None)
        if callable(show):
            show(draft)
        n = getattr(session, 'n_sides', digit)
        form = 'inscribed' if getattr(session, 'inscribed', True) else (
            'circumscribed')
        self._statusbar.show_message(
            f'Regular polygon: {n} sides, {form}. Tab toggles the circle.')
        return True

    def _shape_toggle_inscribed(self) -> bool:
        """Tab: inscribed ↔ circumscribed on the regular polygon."""
        viewport = getattr(self, '_viewport', None)
        if viewport is None or getattr(viewport, 'sketch_tool', '') != (
                'regular_polygon'):
            return False
        session = getattr(viewport, '_draw_session', None)
        toggle = getattr(session, 'toggle_inscribed', None)
        if not callable(toggle):
            return False
        draft = toggle()
        show = getattr(viewport, '_show_sketch_draft', None)
        if callable(show):
            show(draft)
        form = 'inscribed' if getattr(session, 'inscribed', True) else (
            'circumscribed')
        n = getattr(session, 'n_sides', 6)
        self._statusbar.show_message(
            f'Regular polygon: {n} sides, {form}.')
        return True

    def _shape_reset_length(self) -> None:
        self._shape_length_buf = ''
        self._shape_length_mode = False

    def _shape_length_stage(self) -> bool:
        session = getattr(getattr(self, '_viewport', None), '_draw_session', None)
        return bool(session is not None and getattr(session, 'length_stage', False))

    def _shape_begin_length(self) -> bool:
        """``.`` starts a typed length so polygon digits stay N."""
        from kenforma.ui.sketch_draw import TYPED_LENGTH_TOOLS, TYPED_TRANSFORM_TOOLS

        viewport = getattr(self, '_viewport', None)
        if viewport is None:
            return False
        tool = getattr(viewport, 'sketch_tool', '')
        if tool not in TYPED_LENGTH_TOOLS and tool not in TYPED_TRANSFORM_TOOLS:
            return False
        if not self._shape_length_stage():
            return False
        already = bool(getattr(self, '_shape_length_mode', False))
        self._shape_length_mode = True
        buf = getattr(self, '_shape_length_buf', '') or ''
        if already and '.' not in buf:
            self._shape_length_buf = buf + '.'
        self._shape_show_length()
        return True

    def _shape_type_length_digit(self, digit: int) -> bool:
        """Append a typed length digit. False when digits still mean N."""
        from kenforma.ui.sketch_draw import TYPED_LENGTH_TOOLS, TYPED_TRANSFORM_TOOLS

        viewport = getattr(self, '_viewport', None)
        if viewport is None:
            return False
        tool = getattr(viewport, 'sketch_tool', '')
        mode = bool(getattr(self, '_shape_length_mode', False))
        if tool == 'regular_polygon':
            if not mode:
                return False
        elif tool in TYPED_LENGTH_TOOLS or tool in TYPED_TRANSFORM_TOOLS:
            if not self._shape_length_stage():
                return False
            self._shape_length_mode = True
        else:
            return False
        try:
            d = int(digit)
        except (TypeError, ValueError):
            return False
        if d < 0 or d > 9:
            return False
        buf = getattr(self, '_shape_length_buf', '') or ''
        self._shape_length_buf = buf + str(d)
        self._shape_show_length()
        return True

    def _shape_show_length(self) -> None:
        unit = self._file_length_unit()
        buf = getattr(self, '_shape_length_buf', '') or ''
        self._statusbar.show_message(f'Type a length ({unit}): {buf}')

    def _shape_commit_length(self) -> bool:
        """Enter: file-unit buffer → SI → ``apply_number`` → sketchDrawn."""
        import math

        from kenforma.ui.sketch_draw import TOOL_ROTATE, TOOL_SCALE
        from kenforma.ui.sketch_emit import _M_PER_UNIT, _RAD_PER_UNIT

        buf = getattr(self, '_shape_length_buf', '') or ''
        if not buf:
            return False
        viewport = getattr(self, '_viewport', None)
        session = getattr(viewport, '_draw_session', None) if viewport else None
        apply = getattr(session, 'apply_number', None)
        if not callable(apply):
            return False
        try:
            value = float(buf)
        except ValueError:
            return False
        if not math.isfinite(value):
            return False
        tool = getattr(viewport, 'sketch_tool', '') if viewport else ''
        if tool == TOOL_SCALE:
            stroke = apply(value)
        elif tool == TOOL_ROTATE:
            angle_unit = self._file_angle_unit() if hasattr(
                self, '_file_angle_unit') else 'degree'
            scale = _RAD_PER_UNIT.get(angle_unit, math.pi / 180.0)
            stroke = apply(value * scale)
        else:
            unit = self._file_length_unit()
            scale = _M_PER_UNIT.get(unit, 0.001)
            stroke = apply(value * scale)
        self._shape_reset_length()
        if stroke is not None:
            kind = getattr(stroke, 'kind', '')
            if kind in ('line', 'centerline'):
                # Typed end is the computed coordinate, not the last
                # mouse-release snap (that click only started the chain).
                viewport._snap_end_target = None
                viewport._snap_skip_end = True
            if bool(getattr(self, '_create_dimension', False)):
                self._typed_length_pending = buf
            viewport.sketchDrawn.emit(stroke)
        else:
            show = getattr(viewport, '_show_sketch_draft', None)
            if callable(show):
                show(getattr(session, 'draft', None))
        return True

    def _refresh_overlay_lines(self) -> None:
        """Re-read the sitting sketch's lines from the file (and the run)."""
        from kenforma.ui.picking import Refusal
        from kenforma.ui.sketch_constraint import (
            attach_sketch_geometry, overlay_entities,
        )

        if getattr(self._viewport, 'set_overlay_lines', None) is None:
            return
        placed = getattr(self._viewport, 'sketch_plane', None)
        if placed is None:
            self._viewport.set_overlay_lines(())
            self._viewport._overlay_source = None
            return
        source = self._editor.text()
        got = overlay_entities(source, placed)
        if isinstance(got, Refusal):
            self._viewport.set_overlay_lines(())
            self._viewport._overlay_source = None
            return
        self._viewport.set_overlay_lines(
            attach_sketch_geometry(got, self._sitting_live_sketch()))
        self._viewport._overlay_source = source
        overlay = self._viewport._sketch_overlay()
        if overlay is not None:
            session = getattr(self._viewport, '_dynamic_mirror', None)
            setter = getattr(overlay, 'set_dynamic_mirror_axis', None)
            if setter is not None:
                setter(None if session is None else session.axis)

    def _sitting_feature_pin(self):
        """The #3378 sitting FeatureNode, or None.

        Identity is assignment lineno on the placed plane
        (``pin_placed``), never the last sketch on the part (#3373).
        """
        viewport = getattr(self, '_viewport', None)
        if viewport is None:
            return None
        return getattr(viewport, '_sitting_feature', None)

    def _sitting_live_sketch(self):
        """The sitting sketch on the running part, or None.

        Overlay lines come from the file; the live sketch only fills
        UV for named constants the AST cannot evaluate. Attach uses
        this object, resolved through ``_sitting_feature_pin``. A
        miss — pinned or not — is None. Never the last sketch on
        the part (#3373).
        """
        from kenforma.ui.sketch_dof import sitting_sketch

        part = getattr(self, '_last_part', None)
        viewport = getattr(self, '_viewport', None)
        if part is None or viewport is None:
            return None
        placed = getattr(viewport, 'sketch_plane', None)
        if placed is None:
            return None
        return sitting_sketch(
            part, placed, feature=self._sitting_feature_pin())

    def _set_sketch_constraint_kind(self, kind: str) -> None:
        """Apply ``kind`` to the selection, or pick the missing entities."""
        from kenforma.ui.sketch_constraint import (
            CONSTRAINT_KINDS, prompt_for, take_for,
        )
        from kenforma.ui.sketch_entity_feedback import TIP_NOT_IN_BUILD

        if kind not in CONSTRAINT_KINDS:
            self._statusbar.show_message(TIP_NOT_IN_BUILD)
            return

        mate_on = bool(getattr(self, '_mate', None) and self._mate.active)
        if mate_on:
            self._statusbar.show_error(
                'Mate mode owns the click. Leave mate mode to constrain '
                'a sketch.')
            return
        self._leave_smart_dimension_ui()
        self._refresh_overlay_lines()
        selected = list(getattr(self._viewport, 'selected_overlay_lines', ()) or ())
        taken = take_for(kind, selected)
        if taken is not None:
            if getattr(self._viewport, 'set_trim_kind', None):
                self._viewport.set_trim_kind(None)
            self._write_sketch_constraint(kind, taken)
            return
        if getattr(self._viewport, 'set_constraint_kind', None) is None:
            return
        self._viewport.set_constraint_kind(kind)
        self._refresh_sketch_on_plane_actions()
        self._statusbar.show_message(
            prompt_for(kind, len(getattr(self._viewport, 'constraint_picks', ()))))

    def _on_sketch_constrained(self, payload) -> None:
        """A finished overlay pick — write it, or show why not."""
        from kenforma.ui.picking import Refusal

        if isinstance(payload, Refusal):
            self._statusbar.show_error(str(payload))
            return
        if not payload or len(payload) != 2:
            return
        kind, picks = payload
        self._write_sketch_constraint(kind, picks)

    def _write_sketch_constraint(self, kind, selected) -> None:
        """Write ``kind`` on ``selected`` into the buffer."""
        from kenforma.ui.picking import Refusal
        from kenforma.ui.sketch_constraint import apply_constraint

        placed = getattr(self._viewport, 'sketch_plane', None)
        edit = apply_constraint(self._editor.text(), placed, kind, selected)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        # Already-fixed Fix (and any other no-op SourceEdit) must not
        # dirty the title, push undo, or re-run — the buffer is unchanged.
        if getattr(edit, 'text', None) == self._editor.text():
            self._statusbar.show_message(edit.summary)
            return
        if not self._write_sketch_source_edit(
                edit, label=getattr(edit, 'summary', '') or 'Constraint'):
            return
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(edit.summary)
        if getattr(self._viewport, 'set_constraint_kind', None):
            self._viewport.set_constraint_kind(None)
        if getattr(self._viewport, 'set_selected_overlay_lines', None):
            self._viewport.set_selected_overlay_lines(())
        self._refresh_overlay_lines()
        self._refresh_sketch_on_plane_actions()
        note_constraint = getattr(self._viewport, 'note_dof_constraint', None)
        if note_constraint is not None:
            note_constraint()
        self._run_now_after_sketch_edit()

    def _leave_smart_dimension_ui(self) -> None:
        """Drop Dimension so another sketch tool can take the click."""
        self._stop_dimension_resolve()
        session = getattr(self, '_smart_session', None)
        if session is not None and hasattr(session, 'escape'):
            session.escape()
        viewport = getattr(self, '_viewport', None)
        if viewport is not None:
            if getattr(viewport, 'set_smart_dimension', None):
                viewport.set_smart_dimension(False)
            viewport._smart_session = None
        box = getattr(self, '_dimension_value', None)
        if box is not None:
            box.hide()
        prefix = getattr(self, '_dimension_prefix', None)
        if prefix is not None:
            prefix.hide()
        lock = getattr(self, '_dimension_lock', None)
        if lock is not None:
            lock.hide()
        self._smart_session = None
        self._hide_overdefine_notice()
        self._push_dimension_preview()

    def _start_smart_dimension(self, entity=None) -> bool:
        """D, or View ▸ Sketch on Plane ▸ Dimension. False with no plane.

        ``entity`` is the right-clicked overlay item and becomes the
        first Smart Dimension pick when the entity menu starts it.
        """
        from kenforma.ui.primary_chrome import CHORD_SKETCH_TOOLS
        from kenforma.ui.sketch_smart_dimension import SmartDimensionSession

        viewport = getattr(self, '_viewport', None)
        placed = getattr(viewport, 'sketch_plane', None) if viewport else None
        if placed is None or getattr(viewport, 'set_smart_dimension', None) is None:
            return False
        if getattr(viewport, 'set_sketch_plane_picking', None) is not None:
            viewport.set_sketch_plane_picking(False)
        self._refresh_overlay_lines()
        selected = list(getattr(viewport, 'selected_overlay_lines', ()) or ())
        if entity is True or entity is False:
            entity = None
        if entity is not None:
            key = getattr(entity, 'key', None)
            selected = [entity] + [
                item for item in selected
                if key is None or getattr(item, 'key', None) != key
            ]
        session = SmartDimensionSession(
            self._editor.text(), placed, self._sitting_live_sketch())
        self._note_dimension_view(session, selected)
        session.start(selected)
        self._smart_session = session
        viewport._smart_session = session
        viewport._smart_dimension_handler = self._smart_dimension_pointer
        viewport.set_smart_dimension(True)
        self._sync_dimension_box()
        self._refresh_sketch_on_plane_actions()
        self._statusbar.show_message(
            f'Dimension ({CHORD_SKETCH_TOOLS}). Esc leaves the tool.')
        self._show_dimension_status()
        return True

    def _note_dimension_view(self, session, selected) -> None:
        """Camera, selection, scroll, and chip already on screen."""
        scroll = 0
        bar = getattr(self._editor, 'verticalScrollBar', None)
        if callable(bar):
            try:
                scroll = int(bar().value())
            except (AttributeError, RuntimeError, TypeError, ValueError):
                scroll = 0
        camera = None
        gl = getattr(self._viewport, '_gl_widget', None)
        if gl is not None:
            camera = getattr(gl, '_camera', None)
        chip = str(getattr(self, '_sketch_chip', '') or '')
        session.note_view(
            camera=camera, selection=tuple(selected),
            scroll=scroll, chip=chip)

    def _smart_dimension_pointer(self, phase: str, event) -> None:
        import math

        from kenforma.ui.sketch_draw import uv_at_pixel
        from kenforma.ui.sketch_dimension_infer import (
            nogo_entities, px_per_m_from_steps,
        )
        from kenforma.ui.sketch_smart_dimension import choose_hover, overlay_hits

        session = getattr(self, '_smart_session', None)
        viewport = getattr(self, '_viewport', None)
        if session is None or viewport is None:
            return
        if phase != 'move':
            session.adopt(self._editor.text(), self._sitting_live_sketch())
        uv = viewport._uv_at_event(event)
        px_per_m = 0.0
        if uv is not None:
            placed = getattr(viewport, 'sketch_plane', None)
            frame = getattr(placed, 'frame', None)
            gl = getattr(viewport, '_gl_widget', None)
            camera = getattr(gl, '_camera', None) if gl is not None else None
            try:
                pos = event.position()
                width = float(gl.width())
                height = float(gl.height())
                eye = camera.position()
                target = camera.target
                fov = float(camera.fov)
                right = uv_at_pixel(
                    float(pos.x()) + 1.0, float(pos.y()),
                    width, height, eye, target, fov, frame)
                down = uv_at_pixel(
                    float(pos.x()), float(pos.y()) + 1.0,
                    width, height, eye, target, fov, frame)
                step_x = math.hypot(right[0] - uv[0], right[1] - uv[1])
                step_y = math.hypot(down[0] - uv[0], down[1] - uv[1])
                px_per_m = px_per_m_from_steps(step_x, step_y)
            except (AttributeError, RuntimeError, TypeError, ValueError):
                px_per_m = 0.0
            if not px_per_m:
                # Same 1 px/mm fallback as entity hover so a ghost can
                # infer when the camera step is not ready.
                px_per_m = viewport._sketch_px_per_m(uv)
        entities = list(getattr(viewport, 'overlay_entities', ()) or ())
        entities.extend(nogo_entities(self._sitting_live_sketch()))
        hits = overlay_hits(entities, uv, px_per_m)
        choice = choose_hover(
            hits, picked_keys=[getattr(item, 'key', '') for item in session.picks])
        was_value = session.state == 'value'
        session.pointer_px = viewport._event_pixel(event)
        note_hover = getattr(viewport, '_note_dimension_hover', None)
        if callable(note_hover) and phase == 'move':
            note_hover(event)
        if phase == 'right':
            session.right_click()
        elif phase == 'down':
            self._begin_dimension_label_drag(uv)
        elif phase == 'move':
            if getattr(self, '_label_drag', None) is None:
                session.move(choice, uv)
        elif getattr(self, '_label_drag', None) is not None:
            if self._finish_dimension_label_drag(uv):
                if hasattr(viewport, 'set_selected_overlay_lines'):
                    viewport.set_selected_overlay_lines(tuple(session.picks))
                self._sync_dimension_box()
                self._show_dimension_status()
                return
            session.press(choice, uv)
        else:
            from kenforma.ui.picking import Refusal
            from kenforma.ui.sketch_emit import SourceEdit

            session.press(choice, uv)
            if session.state == 'value' and not was_value:
                self._note_dimension_anchor(event)
            edit = getattr(session, 'last_edit', None)
            if isinstance(edit, SourceEdit) and not isinstance(edit, Refusal):
                self._apply_dimension_source(edit)
                self._show_overdefine_notice(
                    getattr(session, 'overdefine_notice', None))
        if hasattr(viewport, 'set_selected_overlay_lines'):
            viewport.set_selected_overlay_lines(tuple(session.picks))
        self._sync_dimension_box()
        self._show_dimension_status()

    def _show_dimension_status(self) -> None:
        """Refusal / field_warning, then the lock line, then the hint.

        A refusal (over-define, a bad number, reach, a commit that
        failed) outranks the held orientation lock. #3314 A3 / #3357 B1.
        """
        from kenforma.ui.sketch_smart_dimension import dimension_status_text

        session = getattr(self, '_smart_session', None)
        if session is None:
            return
        line = dimension_status_text(session)
        if line:
            self._statusbar.show_message(line)

    def _ensure_dimension_box(self) -> None:
        if getattr(self, '_dimension_value', None) is not None:
            return
        from PyQt6.QtCore import Qt
        from PyQt6.QtWidgets import QCheckBox, QLabel, QLineEdit

        prefix = QLabel(self._viewport)
        prefix.hide()
        box = QLineEdit(self._viewport)
        box.setObjectName('smart-dimension-value')
        box.hide()
        box.textChanged.connect(self._on_dimension_text)
        lock = QCheckBox(self._viewport)
        lock.setObjectName('smart-dimension-lock')
        lock.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        lock.hide()
        handler = getattr(self, '_on_dimension_lock_toggled', None)
        if callable(handler):
            lock.toggled.connect(handler)
        self._dimension_prefix = prefix
        self._dimension_value = box
        self._dimension_lock = lock

    def _note_dimension_anchor(self, event) -> None:
        """Viewport coordinates of the click that opened the value box."""
        viewport = getattr(self, '_viewport', None)
        if viewport is None:
            return
        pixel = viewport._event_pixel(event)
        if pixel is None:
            return
        x, y = int(pixel[0]), int(pixel[1])
        gl = getattr(viewport, '_gl_widget', None)
        if gl is not None and gl is not viewport:
            from PyQt6.QtCore import QPoint
            try:
                mapped = gl.mapTo(viewport, QPoint(x, y))
                x, y = int(mapped.x()), int(mapped.y())
            except (AttributeError, RuntimeError, TypeError):
                pass
        self._dimension_anchor = (x, y)

    def _note_dimension_anchor_from_preview(self) -> None:
        """Double-click on the 2D sketch tab: the click is the anchor."""
        viewport = getattr(self, '_viewport', None)
        if viewport is None:
            return
        from PyQt6.QtCore import QPoint

        for widget in (getattr(viewport, '_previews', {}) or {}).values():
            point = getattr(widget, '_dimension_click', None)
            if point is None or not hasattr(widget, 'mapTo'):
                continue
            try:
                mapped = widget.mapTo(
                    viewport, QPoint(int(point[0]), int(point[1])))
            except (AttributeError, RuntimeError, TypeError, ValueError):
                continue
            self._dimension_anchor = (int(mapped.x()), int(mapped.y()))
            widget._dimension_click = None
            return

    def _push_dimension_preview(self) -> None:
        """Hand the session's preview to the sketch overlay and repaint."""
        viewport = getattr(self, '_viewport', None)
        if viewport is None:
            return
        finder = getattr(viewport, '_sketch_overlay', None)
        overlay = finder() if callable(finder) else None
        if overlay is None or not hasattr(overlay, 'set_dimension_preview'):
            return
        session = getattr(self, '_smart_session', None)
        active = bool(getattr(viewport, 'smart_dimension', False))
        if session is None or not active or not hasattr(session, 'preview_state'):
            overlay.set_dimension_preview(None)
            return
        overlay.set_dimension_preview(session.preview_state())

    def _sync_dimension_box(self) -> None:
        from kenforma.ui.sketch_dimension_paint import place_value_box

        session = getattr(self, '_smart_session', None)
        self._ensure_dimension_box()
        box = self._dimension_value
        prefix = self._dimension_prefix
        lock = getattr(self, '_dimension_lock', None)
        if session is None or session.state != 'value':
            box.hide()
            prefix.hide()
            if lock is not None:
                lock.hide()
            self._push_dimension_preview()
            return
        opening = not box.isVisible()
        prefix.setText(session.value_prefix)
        prefix.setVisible(bool(session.value_prefix))
        prefix.adjustSize()
        self._dimension_quiet = True
        if box.text() != session.value_text:
            box.setText(session.value_text)
        self._dimension_quiet = False
        prefix_w = (prefix.width() + 4) if session.value_prefix else 0
        viewport = self._viewport
        anchor = getattr(self, '_dimension_anchor', None)
        if anchor is None:
            anchor = (max(viewport.width(), 1) // 2,
                      max(viewport.height(), 1) // 2)
        view_w = max(viewport.width(), 1)
        view_h = max(viewport.height(), 1)
        _prefix_x, top, field_x = place_value_box(
            anchor, prefix_width=prefix_w, field_width=160, field_height=24,
            view_width=view_w, view_height=view_h)
        if session.value_prefix:
            prefix.move(_prefix_x, top)
        box.move(field_x, top)
        box.resize(160, 24)
        box.show()
        box.raise_()
        if lock is not None:
            lock_w, lock_h = 20, 24
            lock_x = field_x + 160 + 4
            if lock_x + lock_w > view_w:
                lock_x = field_x - lock_w - 4
            if lock_x < 0:
                lock_x = max(0, field_x + 160 - lock_w)
            lock.move(lock_x, top)
            lock.resize(lock_w, lock_h)
            lock.show()
            lock.raise_()
        if opening:
            box.setFocus()
            box.selectAll()
        shower = getattr(self, '_show_dimension_status', None)
        if callable(shower):
            shower()
        self._show_dimension_field(session)
        self._push_dimension_preview()

    def _show_dimension_field(self, session) -> None:
        """Red outline on an invalid value; tooltip is warning or lock.

        A measurement (``session.value_readonly``) calls ``setReadOnly``
        so the caret cannot edit; other variants clear that flag.
        """
        from kenforma.ui.sketch_smart_dimension import LOCK_LINE, value_box_tooltip

        box = getattr(self, '_dimension_value', None)
        if box is None:
            return
        reason = ''
        readonly = False
        if session is not None:
            reason = getattr(session, 'field_warning', '') or ''
            readonly = bool(getattr(session, 'value_readonly', False))
        if reason:
            box.setStyleSheet(
                'QLineEdit#smart-dimension-value { border: 1px solid #e04545; }')
        else:
            box.setStyleSheet('')
        box.setReadOnly(readonly)
        box.setToolTip(value_box_tooltip(session) if session is not None else '')
        lock = getattr(self, '_dimension_lock', None)
        if lock is None:
            return
        locked = False
        if session is not None:
            locked = bool(
                getattr(session, 'locked', False)
                or getattr(session, '_locked', False))
        lock.blockSignals(True)
        try:
            lock.setChecked(locked)
        finally:
            lock.blockSignals(False)
        lock.setToolTip(LOCK_LINE if locked else 'Lock orientation')

    def _on_dimension_lock_toggled(self, checked: bool) -> None:
        """Value-box lock checkbox. Does not change when the box opens."""
        session = getattr(self, '_smart_session', None)
        if session is None:
            return
        setter = getattr(session, 'set_orientation_locked', None)
        if callable(setter):
            setter(bool(checked))
        shower = getattr(self, '_show_dimension_status', None)
        if callable(shower):
            shower()
        self._show_dimension_field(session)
        self._push_dimension_preview()

    def _dimension_resolve_timer(self):
        timer = getattr(self, '_dimension_timer', None)
        if timer is None:
            timer = QTimer(self)
            timer.setSingleShot(True)
            timer.timeout.connect(self._flush_dimension_resolve)
            self._dimension_timer = timer
        return timer

    def _stop_dimension_resolve(self) -> None:
        timer = getattr(self, '_dimension_timer', None)
        if timer is not None:
            timer.stop()

    def _arm_dimension_resolve(self, session) -> None:
        """One re-solve for a burst. ``resolve_wait_ms`` is the wait."""
        import math

        from kenforma.ui.sketch_smart_dimension import resolve_wait_ms

        now = time.perf_counter()
        previous = getattr(self, '_dimension_key_mono', None)
        idle_ms = 0.0 if previous is None else (now - previous) * 1000.0
        self._dimension_key_mono = now
        wait = resolve_wait_ms(float(session.last_solve_ms or 0.0), idle_ms)
        self._dimension_resolve_timer().start(max(0, int(math.ceil(wait))))

    def _flush_dimension_resolve(self) -> None:
        session = getattr(self, '_smart_session', None)
        if session is None or session.state != 'value':
            return
        session.set_value(session.value_text, solve=True)
        self._show_dimension_field(session)
        shower = getattr(self, '_show_dimension_status', None)
        if callable(shower):
            shower()
        self._push_dimension_preview()

    def _on_dimension_text(self, text: str) -> None:
        if getattr(self, '_dimension_quiet', False):
            return
        session = getattr(self, '_smart_session', None)
        if session is None or session.state != 'value':
            return
        session.set_value(text, solve=False)
        self._show_dimension_field(session)
        if session.parsed.reason:
            self._stop_dimension_resolve()
        else:
            self._arm_dimension_resolve(session)
        shower = getattr(self, '_show_dimension_status', None)
        if callable(shower):
            shower()
        self._push_dimension_preview()

    def _smart_dimension_escape(self) -> bool:
        viewport = getattr(self, '_viewport', None)
        if viewport is None or not getattr(viewport, 'smart_dimension', False):
            return False
        session = getattr(self, '_smart_session', None)
        if session is None:
            self._enter_sketch_select()
            return True
        self._stop_dimension_resolve()
        state = session.escape()
        if state == 'select':
            self._enter_sketch_select()
        else:
            self._statusbar.show_message(
                'Cancelled the dimension. Nothing was written.')
        self._sync_dimension_box()
        self._refresh_sketch_on_plane_actions()
        return True

    def _smart_dimension_tab(self, forward: bool = True) -> None:
        """Tab steps forward. Shift+Tab steps backward. UX ruling T2 (a)."""
        session = getattr(self, '_smart_session', None)
        if session is None:
            return
        session.tab(forward=forward)
        self._sync_dimension_box()
        self._show_dimension_status()

    def _smart_dimension_commit(self) -> None:
        from kenforma.ui.picking import Refusal

        session = getattr(self, '_smart_session', None)
        if session is None or session.state != 'value':
            return
        self._stop_dimension_resolve()
        session.adopt(self._editor.text(), self._sitting_live_sketch())
        box = getattr(self, '_dimension_value', None)
        if box is not None and box.isVisible():
            session.set_value(box.text())
        edit = session.commit()
        if isinstance(edit, Refusal):
            self._statusbar.show_message(str(edit))
            self._sync_dimension_box()
            return
        self._apply_dimension_source(edit)
        self._show_overdefine_notice(getattr(session, 'overdefine_notice', None))
        self._sync_dimension_box()
        self._refresh_sketch_on_plane_actions()
        self._restore_dimension_focus()

    def _smart_dimension_alt_enter(self) -> None:
        from kenforma.ui.picking import Refusal

        session = getattr(self, '_smart_session', None)
        if session is None:
            return
        self._stop_dimension_resolve()
        session.adopt(self._editor.text(), self._sitting_live_sketch())
        edit = session.alt_enter()
        if isinstance(edit, Refusal):
            self._statusbar.show_message(str(edit))
            return
        self._apply_dimension_source(edit)
        self._sync_dimension_box()

    def _smart_dimension_alt_r(self) -> None:
        session = getattr(self, '_smart_session', None)
        if session is None:
            return
        result = session.alt_r()
        from kenforma.ui.picking import Refusal
        if isinstance(result, Refusal):
            self._statusbar.show_message(str(result))
            return
        self._show_dimension_status()
        self._push_dimension_preview()

    def _show_overdefine_notice(self, notice) -> None:
        """Non-modal viewport notice. Never a dialog; never takes focus."""
        if notice is None or not getattr(notice, 'visible', False):
            self._hide_overdefine_notice()
            return
        bar = getattr(self, '_overdefine_notice', None)
        if bar is None:
            from kenforma.ui.sketch_dimension_notice import attach_overdefine_notice
            parent = getattr(self, '_viewport', None) or self
            bar = attach_overdefine_notice(
                parent, on_make_driving=self._make_dimension_driving)
            self._overdefine_notice = bar
        show = getattr(bar, 'show_notice', None)
        if callable(show):
            show(notice)
        else:
            bar.show()

    def _hide_overdefine_notice(self) -> None:
        bar = getattr(self, '_overdefine_notice', None)
        if bar is not None:
            bar.hide()

    def _make_dimension_driving(self) -> None:
        """One-click Make driving. One ``replace_spans`` undo step."""
        from kenforma.ui.picking import Refusal

        session = getattr(self, '_smart_session', None)
        if session is None:
            return
        session.adopt(self._editor.text(), self._sitting_live_sketch())
        report = self._existing_dof_report()
        edit = session.make_driving(report=report)
        if isinstance(edit, Refusal):
            self._statusbar.show_message(str(edit))
            return
        self._hide_overdefine_notice()
        self._apply_dimension_source(edit)
        self._show_overdefine_notice(getattr(session, 'overdefine_notice', None))

    def _existing_dof_report(self):
        """The DOF report the chip already has. Does not diagnose."""
        viewport = getattr(self, '_viewport', None)
        getter = getattr(viewport, 'dof_session', None) if viewport is not None else None
        session = getter() if callable(getter) else getter
        current = getattr(session, 'current_report', None)
        if not callable(current):
            return None
        return current()

    def _begin_dimension_label_drag(self, uv) -> bool:
        """True when the press is on a committed dimension label."""
        session = getattr(self, '_smart_session', None)
        if session is None or getattr(session, 'state', '') == 'value':
            self._label_drag = None
            return False
        if uv is None:
            self._label_drag = None
            return False
        sketch = self._sitting_live_sketch()
        if sketch is None:
            self._label_drag = None
            return False
        from kenforma.ui.dimension_drag import dimension_at
        from kenforma.ui.sketch_dimension import dimension_boxes

        report = self._existing_dof_report()
        findings = report.findings if report is not None else None
        boxes = dimension_boxes(sketch, findings=findings)
        box = dimension_at(boxes, float(uv[0]) * 1000.0, float(uv[1]) * 1000.0)
        if box is None:
            self._label_drag = None
            return False
        self._label_drag = {'box': box, 'start': uv}
        return True

    def _finish_dimension_label_drag(self, uv) -> bool:
        """Persist ``at=`` from drop − midpoint. True when a drag wrote."""
        import math

        drag = getattr(self, '_label_drag', None)
        self._label_drag = None
        if drag is None or uv is None:
            return False
        start = drag.get('start')
        box = drag.get('box')
        if start is None or box is None:
            return False
        if math.hypot(uv[0] - start[0], uv[1] - start[1]) < 1e-5:
            return False
        session = getattr(self, '_smart_session', None)
        length_unit = 'mm'
        if session is not None:
            from kenforma.ui.sketch_smart_dimension import _file_units
            length_unit, _angle = _file_units(session.source)
        from kenforma.ui.sketch_dimension_resolve import (
            call_line_for_box, label_offset_from_midpoint,
        )

        placed = getattr(getattr(self, '_viewport', None), 'sketch_plane', None)
        offset = label_offset_from_midpoint(uv, box, length_unit)
        call_line = call_line_for_box(
            self._editor.text(), placed, self._sitting_live_sketch(), box)
        self._persist_dimension_label(offset, call_line=call_line)
        return True

    def _persist_dimension_label(self, offset, *, call_line=None) -> None:
        """Write ``at=`` for a dragged label. One ``replace_spans`` step."""
        from kenforma.ui.picking import Refusal
        from kenforma.ui.sketch_dimension_resolve import set_at_keyword
        from kenforma.ui.sketch_smart_dimension import _file_units

        session = getattr(self, '_smart_session', None)
        source = self._editor.text()
        if session is not None:
            session.adopt(source, self._sitting_live_sketch())
            edit = session.move_label(offset, call_line=call_line)
        else:
            length_unit, _angle = _file_units(source)
            placed = getattr(
                getattr(self, '_viewport', None), 'sketch_plane', None)
            edit = set_at_keyword(
                source, offset, length_unit,
                placed=placed, call_line=call_line)
        if edit is None:
            return
        if isinstance(edit, Refusal):
            self._statusbar.show_message(str(edit))
            return
        self._apply_dimension_source(edit)

    def _editor_scroll(self) -> int:
        bar = getattr(self._editor, 'verticalScrollBar', None)
        if not callable(bar):
            return 0
        try:
            return int(bar().value())
        except (AttributeError, RuntimeError, TypeError, ValueError):
            return 0

    def _restore_editor_scroll(self, value: int) -> None:
        bar = getattr(self._editor, 'verticalScrollBar', None)
        if not callable(bar):
            return
        try:
            bar().setValue(int(value))
        except (AttributeError, RuntimeError, TypeError, ValueError):
            return

    def _restore_dimension_camera(self, pose) -> None:
        if pose is None:
            return
        from kenforma.ui.safe_camera import write_pose

        gl = getattr(self._viewport, '_gl_widget', None)
        camera = getattr(gl, '_camera', None) if gl is not None else None
        write_pose(camera, pose)

    def _apply_dimension_source(self, edit) -> None:
        """One undo step. ``setText`` would wipe the editor's history.

        The inserted spans are what ``replace_spans`` records. The
        editor scroll, the GL camera, and the overlay selection stay
        where they were (spec §4.2). A commit does not call
        ``go_to_line``.
        """
        before = self._editor.text()
        base = getattr(edit, 'base', None)
        if base is not None and base != before:
            self._statusbar.show_message(
                'The code at that span changed. Nothing was written.')
            return
        if edit.text == before:
            self._statusbar.show_message(getattr(edit, 'summary', '') or '')
            return
        self._hide_overdefine_notice()
        edits = tuple(getattr(edit, 'edits', ()) or ())
        if not edits:
            self._statusbar.show_message(
                'The code at that span changed. Nothing was written.')
            return
        scroll = self._editor_scroll()
        pose = self._viewport.current_camera_pose()
        selected = self._viewport.selected_overlay_lines
        if not self._write_sketch_source_edit(
                edit, label=getattr(edit, 'summary', '') or 'Dimension'):
            self._restore_editor_scroll(scroll)
            return
        self._restore_editor_scroll(scroll)
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(getattr(edit, 'summary', '') or 'Dimensioned.')
        self._refresh_overlay_lines()
        self._run_now_after_sketch_edit()
        self._refresh_overlay_lines()
        self._viewport.set_selected_overlay_lines(selected)
        self._restore_dimension_camera(pose)
        self._restore_editor_scroll(scroll)
        self._restore_dimension_focus()

    def _restore_dimension_focus(self) -> None:
        """Proof step 3: viewport or editor, not a feature-tree eye."""
        viewport = getattr(self, '_viewport', None)
        if viewport is not None and viewport.isVisible():
            viewport.setFocus(Qt.FocusReason.OtherFocusReason)
            focused = QApplication.focusWidget()
            if focused is viewport or viewport.hasFocus():
                return
            gl = getattr(viewport, '_gl_widget', None)
            if gl is not None:
                gl.setFocus(Qt.FocusReason.OtherFocusReason)
                if gl.hasFocus() or QApplication.focusWidget() is gl:
                    return
        editor = getattr(self, '_editor', None)
        if editor is not None:
            editor.setFocus(Qt.FocusReason.OtherFocusReason)

    def _on_sketch_dimension_edit(self, constraint_index: int,
                                  preview_sketch=None) -> None:
        """Double-click. The box opens on the source text."""
        from kenforma.ui.sketch_dimension import DIMENSIONED_KINDS
        from kenforma.ui.sketch_smart_dimension import (
            MSG_NOT_ONE_LINE, SmartDimensionSession,
        )

        placed = getattr(self._viewport, 'sketch_plane', None)
        if placed is None:
            self._statusbar.show_message(
                'Sit a sketch on a plane before editing a dimension.')
            return
        sketch = self._sitting_live_sketch()
        self._note_dimension_anchor_from_preview()
        if getattr(self, '_smart_session', None) is None:
            self._smart_session = SmartDimensionSession(
                self._editor.text(), placed, sketch)
        session = self._smart_session
        session.adopt(self._editor.text(), sketch)
        if not session.dimension_targets_match(preview_sketch):
            self._statusbar.show_message(MSG_NOT_ONE_LINE)
            return
        ordinal = None
        seen = 0
        for index, expr in enumerate(getattr(sketch, 'constraints', ()) or ()):
            kind = getattr(expr, 'kind', '')
            if kind not in DIMENSIONED_KINDS or getattr(expr, 'value', None) is None:
                continue
            if index == int(constraint_index):
                ordinal = seen
                break
            seen += 1
        if ordinal is None:
            self._statusbar.show_message('That dimension is not in the file.')
            return
        self._note_dimension_view(session, ())
        opened = session.begin_edit(ordinal)
        if opened is None:
            self._statusbar.show_message(session.notice or 'Nothing to edit.')
            return
        self._viewport.set_smart_dimension(True)
        self._sync_dimension_box()
        self._show_dimension_status()

    def _set_sketch_trim_kind(self, kind: str) -> None:
        """Pin the left button to trim, extend or split a sketch line or arc."""
        from kenforma.ui.sketch_trim import prompt_for

        mate_on = bool(getattr(self, '_mate', None) and self._mate.active)
        if mate_on:
            self._statusbar.show_error(
                'Mate mode owns the click. Leave mate mode to trim, '
                'extend or split a sketch.')
            return
        self._leave_smart_dimension_ui()
        sitting = getattr(self._viewport, 'sketch_plane', None)
        if sitting is None:
            self._statusbar.show_error(
                'Sit the sketch overlay on a plane first, then trim, '
                'extend or split a line or arc.')
            return
        self._refresh_overlay_lines()
        if getattr(self._viewport, 'set_trim_kind', None) is None:
            return
        self._viewport.set_trim_kind(kind)
        self._refresh_sketch_on_plane_actions()
        self._statusbar.show_message(prompt_for(kind))

    def _on_sketch_trimmed(self, payload) -> None:
        """A trim/extend/split click — write it, or show why not."""
        from kenforma.ui.picking import Refusal

        if isinstance(payload, Refusal):
            self._statusbar.show_error(str(payload))
            return
        if not payload or len(payload) != 3:
            return
        kind, line, uv = payload
        if kind == 'trim-stroke':
            self._write_power_trim(uv)
            return
        self._write_sketch_trim(kind, line, uv)

    def _trim_here_at_menu(self) -> None:
        """Trim the right-clicked segment at the menu UV. One undo step."""
        entity = getattr(self._viewport, 'last_menu_overlay', None)
        uv = getattr(self._viewport, 'last_menu_uv', None)
        if entity is None or uv is None:
            self._set_sketch_trim_kind('trim')
            return
        self._write_sketch_trim('trim', entity, uv)

    def _write_sketch_trim(self, kind, line, uv) -> None:
        """Rewrite the clicked line or arc into the buffer.

        The trim/extend/split kind stays on so a second line can
        be clicked without going back to the menu. Esc or another
        tool drops it.
        """
        from kenforma.ui.sketch_trim import (
            KIND_TRIM, apply_edit, resolve_trim_or_delete,
        )

        placed = getattr(self._viewport, 'sketch_plane', None)
        before = self._editor.text()
        run = getattr(self, '_sketch_run', None)
        if (run is None
                or getattr(self, '_sketch_run_source', None) != before
                or not getattr(run, 'success', False)
                or getattr(run, 'part', None) is None):
            run = None
        if kind == KIND_TRIM:
            edit = resolve_trim_or_delete(before, placed, uv, line, run=run)
        else:
            edit = apply_edit(before, placed, kind, uv, line, run=run)
        if self._after_sketch_write(before, edit, getattr(edit, 'summary', '') or kind):
            if getattr(self._viewport, 'set_selected_overlay_lines', None):
                self._viewport.set_selected_overlay_lines(())

    def _write_power_trim(self, samples) -> None:
        """One stroke, one ``replace_spans`` call."""
        from kenforma.ui.sketch_power_trim import apply_power_trim

        placed = getattr(self._viewport, 'sketch_plane', None)
        before = self._editor.text()
        edit = apply_power_trim(before, placed, samples)
        self._after_sketch_write(
            before, edit, getattr(edit, 'summary', '') or 'Power trim')

    def _after_sketch_write(self, before: str, edit, label: str) -> bool:
        """Commit one sketch edit. False when nothing was written.

        An unchanged buffer is a no-op: the file is not marked dirty
        and the part is not run again.
        """
        from kenforma.ui.picking import Refusal
        from kenforma.ui.sketch_power_trim import commit_sketch_edit

        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return False
        self._sketch_history_guard = True
        try:
            result = commit_sketch_edit(
                self._editor, before, edit.text,
                label=label,
                source_undo=getattr(self, '_source_undo', None))
        finally:
            self._sketch_history_guard = False
        if isinstance(result, str):
            self._statusbar.show_error(result)
            return False
        if result is None:
            return False
        if self._sketch_source_undo_active():
            self._sketch_undo_depth += 1
            self._sketch_redo_depth = 0
        self._refresh_undo_redo_actions()
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(edit.summary)
        self._refresh_overlay_lines()
        self._refresh_sketch_on_plane_actions()
        self._statusbar.hold_message()
        self._run_now_after_sketch_edit()
        return True

    def _setup_box_filter(self) -> None:
        """View ▸ Box-select — the same three modes the viewport bar has.

        Built here rather than in ``_setup_menu`` because the View menu
        only adds the actions. Same objects as the header bar so the
        two cannot disagree.
        """
        from kenforma.ui.box_select import (
            FILTER_AUTO, FILTER_EDGES, FILTER_FACES, FILTER_INSTANCES,
        )

        self._box_filter_actions = []
        for key, label, tip in (
            (FILTER_AUTO, '&Auto',
             'Box-select follows the picking model: instances, unless '
             'exactly one instance is already selected, then that '
             'part\'s faces'),
            (FILTER_INSTANCES, '&Instances',
             'Box-select grabs assembly instances, even if one is '
             'already selected'),
            (FILTER_FACES, '&Faces',
             'Box-select grabs named faces, without first selecting '
             'an instance'),
            (FILTER_EDGES, '&Edges',
             'Box or lasso selects visible edges'),
        ):
            action = QAction(label, self)
            action.setCheckable(True)
            action.setToolTip(tip)
            action.triggered.connect(
                lambda _checked=False, mode=key: self._set_box_filter(mode))
            self._box_filter_actions.append((key, action))
        through = QAction('Select &through', self)
        through.setCheckable(True)
        through.setToolTip(
            'Select through: a box or lasso also selects hidden bodies, '
            'faces, and edges behind the front ones. A click still picks '
            'only what you can see. Geometry cut away by the section '
            'plane stays unselectable.')
        through.triggered.connect(
            lambda checked=False: self._set_select_through(bool(checked)))
        self._select_through_action = through
        lasso = QAction('&Lasso', self)
        lasso.setCheckable(True)
        lasso.setToolTip('A freehand stroke instead of a rectangle')
        lasso.triggered.connect(
            lambda checked=False: self._set_lasso(bool(checked)))
        self._lasso_action = lasso
        bar = getattr(self._viewport, 'box_filter_bar', None)
        if bar is not None:
            bar.filterChanged.connect(self._on_box_filter_bar)
            bar.selectThroughChanged.connect(self._on_select_through_bar)
            bar.lassoChanged.connect(self._on_lasso_bar)
        self._refresh_box_filter_actions()

    def _box_filter_menu(self, parent):
        """Build the View ▸ Box-select submenu."""
        from kenforma.ui.qt_alive import add_owned_menu

        menu = add_owned_menu(parent, 'Box-&select', self)
        for _key, action in getattr(self, '_box_filter_actions', ()):
            menu.addAction(action)
        menu.addSeparator()
        if getattr(self, '_select_through_action', None) is not None:
            menu.addAction(self._select_through_action)
        if getattr(self, '_lasso_action', None) is not None:
            menu.addAction(self._lasso_action)
        menu.aboutToShow.connect(self._refresh_box_filter_actions)
        self._refresh_box_filter_actions()
        return menu

    def _refresh_box_filter_actions(self, *_args) -> None:
        current = getattr(self._viewport, 'box_filter', 'auto')
        if not isinstance(current, str):
            current = 'auto'
        for key, action in getattr(self, '_box_filter_actions', ()):
            action.setChecked(key == current)
        through = getattr(self, '_select_through_action', None)
        if through is not None:
            through.setChecked(bool(getattr(self._viewport, 'select_through', False)))
        lasso = getattr(self, '_lasso_action', None)
        if lasso is not None:
            lasso.setChecked(bool(getattr(self._viewport, 'lasso', False)))

    def _box_filter_status(self, mode: str) -> str:
        labels = {
            'auto': 'Box-select: auto — instances, or faces of the '
                    'one selected instance',
            'instances': 'Box-select: instances',
            'faces': 'Box-select: faces — no instance need be selected',
            'edges': 'Box-select: edges — visible edges only',
        }
        return labels.get(mode, f'Box-select: {mode}')

    def _on_box_filter_bar(self, mode: str) -> None:
        """The header bar moved. Mirror the menu and post the same line."""
        self._refresh_box_filter_actions()
        self._statusbar.show_message(self._box_filter_status(mode))

    def _on_select_through_bar(self, on: bool) -> None:
        self._refresh_box_filter_actions()
        self._statusbar.show_message(
            'Select through: on' if on else 'Select through: off — visible only')

    def _on_lasso_bar(self, on: bool) -> None:
        self._refresh_box_filter_actions()
        self._statusbar.show_message(
            'Lasso: freehand stroke' if on else 'Box: rectangle')

    def _set_box_filter(self, mode: str) -> None:
        """Pin the rubber-band from the View menu. Chrome, not a file edit."""
        if getattr(self._viewport, 'set_box_filter', None) is None:
            return
        self._viewport.set_box_filter(mode)
        self._refresh_box_filter_actions()
        self._statusbar.show_message(self._box_filter_status(mode))

    def _set_select_through(self, on: bool) -> None:
        if getattr(self._viewport, 'set_select_through', None) is None:
            return
        self._viewport.set_select_through(bool(on))
        self._refresh_box_filter_actions()
        self._statusbar.show_message(
            'Select through: on' if on else 'Select through: off — visible only')

    def _set_lasso(self, on: bool) -> None:
        if getattr(self._viewport, 'set_lasso', None) is None:
            return
        self._viewport.set_lasso(bool(on))
        self._refresh_box_filter_actions()
        self._statusbar.show_message(
            'Lasso: freehand stroke' if on else 'Box: rectangle')

    def _write_sketch_source_edit(self, edit, *, label: str) -> bool:
        """One ``replace_spans`` write. Not ``setText``.

        ``SourceEdit.edits`` is the batch when the emitter filled it.
        Otherwise ``text_change_span`` is the one smallest span. This
        is the same writer ``_open_sketch_on`` already uses. Named
        apart from ``_commit_source_edit`` (PR #2633): two defs with
        the same name would collapse on merge.
        """
        from kenforma.ui.sketch_plane_command import text_change_span

        before = self._editor.text()
        after = getattr(edit, 'text', None)
        if after is None or after == before:
            return True
        edits = tuple(getattr(edit, 'edits', ()) or ())
        if not edits:
            span = text_change_span(before, after)
            if span is None:
                return True
            edits = (span,)
        self._sketch_history_guard = True
        try:
            refused = self._apply_replace_spans(
                list(edits),
                label=label,
                source_undo=getattr(self, '_source_undo', None),
            )
        finally:
            self._sketch_history_guard = False
        if refused:
            self._statusbar.show_error(str(refused))
            return False
        if self._sketch_source_undo_active():
            self._sketch_undo_depth += 1
            self._sketch_redo_depth = 0
        self._refresh_undo_redo_actions()
        return True

    def _on_sketch_drawn(self, stroke) -> None:
        """A finished stroke — write it into the buffer."""
        typed_buf = getattr(self, '_typed_length_pending', None)
        self._typed_length_pending = None
        self._shape_reset_length()
        from kenforma.ui.picking import Refusal
        from kenforma.ui.sketch_emit import apply_perimeter_circle, apply_stroke
        from kenforma.ui.sketch_snap import (
            SNAP_OVERDEFINE_STATUS, SNAP_PENDING_CHIP,
            apply_snapped_stroke, check_snap_link,
            link_not_added_status,
        )
        from kenforma.ui.sketch_draw import TRANSFORM_TOOLS

        if getattr(stroke, 'kind', '') == 'text':
            self._commit_sketch_text(stroke)
            return
        if getattr(stroke, 'kind', '') in TRANSFORM_TOOLS:
            self._commit_sketch_transform(stroke)
            return
        placed = getattr(self._viewport, 'sketch_plane', None)
        snap_on = bool(getattr(self._viewport, 'sketch_snap', True))
        skip_start = bool(getattr(self._viewport, '_snap_skip_start', False))
        skip_end = bool(getattr(self._viewport, '_snap_skip_end', False))
        start_target = None if skip_start else getattr(
            self._viewport, '_snap_start_target', None)
        end_target = None if skip_end else getattr(
            self._viewport, '_snap_end_target', None)
        kind = getattr(stroke, 'kind', '')
        if kind in ('line', 'centerline') and getattr(
                self._viewport, '_chain_has_start', False):
            # Click-click: the committing press is at the end. Use
            # the snap captured on the chain-start click (or the
            # previous segment's end) as this start.
            start_target = getattr(
                self._viewport, '_chain_start_target', None)
        snapped_kinds = ('line', 'centerline', 'point')
        use_snap = (
            snap_on and kind in snapped_kinds
            and (start_target is not None or end_target is not None)
        )
        from kenforma.ui.sketch_dynamic_mirror import (
            MIRROR_STROKE_KINDS, apply_dynamic_mirror_stroke,
            snaps_for_stroke,
        )
        mirror = getattr(self._viewport, '_dynamic_mirror', None)
        if (mirror is not None and mirror.armed
                and kind in MIRROR_STROKE_KINDS):
            edit = apply_dynamic_mirror_stroke(
                self._editor.text(), placed, stroke, mirror.axis,
                snaps=snaps_for_stroke(stroke, start_target, end_target))
            status = getattr(edit, 'summary', '') or 'Sketch'
            pending = False
            status_error = False
        elif use_snap:
            linked = apply_snapped_stroke(
                self._editor.text(), placed, stroke,
                start_target, end_target, link=True,
                construction=kind == 'centerline')
            if isinstance(linked, Refusal):
                self._statusbar.show_error(str(linked))
                return
            checker = getattr(self, '_snap_link_check', None) or check_snap_link
            try:
                verdict = checker(linked.text, placed)
            except Exception:
                from kenforma.ui.sketch_snap import LinkCheck
                verdict = LinkCheck(
                    linked=False, pending=False, overdefined=True)
            status_error = False
            if getattr(verdict, 'error', ''):
                edit = apply_snapped_stroke(
                    self._editor.text(), placed, stroke,
                    start_target, end_target, link=False,
                    construction=kind == 'centerline')
                summary = getattr(edit, 'summary', '') or 'Sketch'
                status = link_not_added_status(
                    summary, verdict.error, end_target, start_target)
                pending = False
                status_error = True
            elif not getattr(verdict, 'linked', False):
                edit = apply_snapped_stroke(
                    self._editor.text(), placed, stroke,
                    start_target, end_target, link=False,
                    construction=kind == 'centerline')
                pending = bool(getattr(verdict, 'pending', False))
                if getattr(verdict, 'overdefined', False):
                    status = SNAP_OVERDEFINE_STATUS
                    pending = False
                elif pending:
                    status = SNAP_PENDING_CHIP
                else:
                    status = getattr(edit, 'summary', '') or 'Sketch'
            else:
                edit = linked
                pending = bool(getattr(verdict, 'pending', False))
                status = (
                    SNAP_PENDING_CHIP
                    if pending else
                    getattr(edit, 'summary', '') or 'Sketch'
                )
        else:
            if kind in snapped_kinds:
                edit = apply_snapped_stroke(
                    self._editor.text(), placed, stroke, None, None,
                    link=False, construction=kind == 'centerline')
            elif kind == 'perimeter_circle':
                has_snaps = any(getattr(stroke, 'snap_names', ()) or ())
                edit = apply_perimeter_circle(
                    self._editor.text(), placed, stroke,
                    link=snap_on and has_snaps,
                    checker=getattr(self, '_snap_link_check', None))
            elif kind == 'jog_line':
                from kenforma.ui.sketch_jog import (
                    apply_jog_stroke, jog_slot_refusal,
                )
                try:
                    edit = apply_jog_stroke(
                        self._editor.text(), placed, stroke)
                except Exception:
                    import logging
                    logging.getLogger('kenforma.mainwindow').exception(
                        'Jog Line slot failed')
                    edit = jog_slot_refusal()
            else:
                edit = apply_stroke(self._editor.text(), placed, stroke)
            status = getattr(edit, 'summary', '') or 'Sketch'
            pending = False
            status_error = False
        self._set_snap_dof_pending(pending)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        if typed_buf and bool(getattr(self, '_create_dimension', False)):
            from kenforma.ui.sketch_emit import SourceEdit
            from kenforma.ui.sketch_typed_dimension import (
                CREATE_DIMENSION_NO_TARGET,
                apply_typed_length_constraint,
            )

            dim = apply_typed_length_constraint(
                edit.text, placed, stroke, typed_buf,
                created=getattr(edit, 'created', ()))
            if dim is None:
                status = CREATE_DIMENSION_NO_TARGET
                status_error = True
            elif isinstance(dim, Refusal):
                status = dim.message
                status_error = True
            else:
                edit = SourceEdit(
                    text=dim.text,
                    call_line=dim.call_line,
                    summary=getattr(edit, 'summary', '') or dim.summary,
                    edits=(),
                    base=self._editor.text(),
                    created=getattr(edit, 'created', ()),
                )
        if not self._write_sketch_source_edit(
                edit, label=getattr(edit, 'summary', '') or 'Sketch'):
            return
        self._rebind_sitting_lineno(
            int(getattr(edit, 'sketch_lineno', 0) or 0),
            str(getattr(edit, 'sketch_function', '') or ''),
            getattr(edit, 'sketch_body_key', ()))
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._dirty = True
        self._update_title()
        if status_error:
            self._statusbar.show_error(status)
        else:
            self._statusbar.show_message(status)
        note_stroke = getattr(self._viewport, 'note_dof_stroke', None)
        if note_stroke is not None:
            note_stroke()
        # Paint from the file first: an unused ``@part.sketch`` never
        # enters ``part.features``, so the run cannot be the overlay.
        self._refresh_overlay_lines()
        self._sync_dynamic_mirror_overlay()
        session = getattr(self._viewport, '_draw_session', None)
        if kind in ('line', 'centerline', 'tangent_arc') and getattr(
                session, '_line_start', None) is not None:
            carried = end_target
            if carried is None:
                snapper = getattr(self._viewport, '_snap_uv', None)
                if callable(snapper):
                    _uv, carried = snapper(stroke.end, skip=False)
            self._viewport._chain_start_target = carried
            self._viewport._chain_has_start = True
            self._viewport._chain_committed = True
        else:
            self._viewport._chain_start_target = None
            self._viewport._chain_has_start = False
            self._viewport._chain_committed = False
        self._statusbar.hold_message()
        viewport = self._viewport
        viewport._keep_draw_session = True
        try:
            self._run_now_after_sketch_edit()
        finally:
            viewport._keep_draw_session = False
        self._refresh_overlay_lines()

    def _toggle_sketch_snap(self, on=None) -> None:
        """Checkable Snap. On by default. Stored per user in QSettings."""
        from kenforma.ui.sketch_snap import SNAP_OFF_STATUS, SKETCH_SNAP_SETTING

        action = getattr(self, '_sketch_snap_action', None)
        if on is None:
            current = bool(getattr(self._viewport, 'sketch_snap', True))
            on = not current
        on = bool(on)
        setter = getattr(self._viewport, 'set_sketch_snap', None)
        if callable(setter):
            setter(on)
        if action is not None and action.isChecked() != on:
            action.blockSignals(True)
            action.setChecked(on)
            action.blockSignals(False)
        self._settings().setValue(SKETCH_SNAP_SETTING, on)
        self._settings().sync()
        if not on:
            self._statusbar.show_message(SNAP_OFF_STATUS)

    def _toggle_create_dimension(self, on=None) -> None:
        """Session-only. Default off. Does not write QSettings."""
        from kenforma.ui.sketch_typed_dimension import (
            CREATE_DIMENSION_STATUS_OFF, CREATE_DIMENSION_STATUS_ON,
        )

        action = getattr(self, '_create_dimension_action', None)
        if on is None:
            on = not bool(getattr(self, '_create_dimension', False))
        on = bool(on)
        self._create_dimension = on
        if action is not None and action.isChecked() != on:
            action.blockSignals(True)
            action.setChecked(on)
            action.blockSignals(False)
        self._statusbar.show_message(
            CREATE_DIMENSION_STATUS_ON if on else CREATE_DIMENSION_STATUS_OFF)

    def _set_snap_dof_pending(self, on: bool) -> None:
        overlay = None
        getter = getattr(self._viewport, '_sketch_overlay', None)
        if callable(getter):
            overlay = getter()
        setter = getattr(overlay, 'set_snap_dof_pending', None) if overlay else None
        if callable(setter):
            setter(bool(on))

    def _on_sketch_snap_dragged(self, payload) -> None:
        """An existing endpoint dragged onto a snap target."""
        from kenforma.ui.picking import Refusal
        from kenforma.ui.sketch_snap import (
            SNAP_OVERDEFINE_STATUS, SNAP_PENDING_CHIP,
            apply_endpoint_drag, check_snap_link,
            link_not_added_status,
        )

        if not payload:
            return
        drag, skip = payload if isinstance(payload, tuple) else (payload, False)
        placed = getattr(self._viewport, 'sketch_plane', None)
        snap_on = bool(getattr(self._viewport, 'sketch_snap', True))
        link = bool(snap_on) and not skip
        edit = apply_endpoint_drag(
            self._editor.text(), placed, drag, link=link)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        status = getattr(edit, 'summary', '') or 'Sketch'
        pending = False
        status_error = False
        if link:
            checker = getattr(self, '_snap_link_check', None) or check_snap_link
            try:
                verdict = checker(edit.text, placed)
            except Exception:
                from kenforma.ui.sketch_snap import LinkCheck
                verdict = LinkCheck(
                    linked=False, pending=False, overdefined=True)
            if getattr(verdict, 'error', ''):
                edit = apply_endpoint_drag(
                    self._editor.text(), placed, drag, link=False)
                status = link_not_added_status(
                    getattr(edit, 'summary', '') or 'Sketch',
                    verdict.error,
                    getattr(drag, 'target', None),
                )
                status_error = True
            elif not getattr(verdict, 'linked', False):
                edit = apply_endpoint_drag(
                    self._editor.text(), placed, drag, link=False)
                if getattr(verdict, 'overdefined', False):
                    status = SNAP_OVERDEFINE_STATUS
                elif getattr(verdict, 'pending', False):
                    status = SNAP_PENDING_CHIP
                    pending = True
            elif getattr(verdict, 'pending', False):
                status = SNAP_PENDING_CHIP
                pending = True
        self._set_snap_dof_pending(pending)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        if not self._write_sketch_source_edit(
                edit, label=getattr(edit, 'summary', '') or 'Snap'):
            return
        self._dirty = True
        self._update_title()
        if status_error:
            self._statusbar.show_message(status, error=True)
        else:
            self._statusbar.show_message(status)
        note = getattr(self._viewport, 'note_dof_constraint', None)
        if note is not None:
            note()
        self._refresh_overlay_lines()
        self._statusbar.hold_message()
        self._run_now_after_sketch_edit()
        self._refresh_overlay_lines()

    def _act_on_sketch_canvas(self, key: str) -> bool:
        """Sketch right-click rows. True when ``key`` was one of them.

        Each live row calls the starter the View menu, the L/R/C/A/D/T/E
        chords, and the command palette already call. Disabled rows
        are not dispatched: the menu and the ring refuse them.
        """
        from kenforma.ui import context_menu as cm
        from kenforma.ui.sketch_relations import (
            KEY_DELETE_RELATION, KEY_SHOW_IN_RELATIONS,
        )

        tools = {
            cm.KEY_SKETCH_LINE: 'line',
            cm.KEY_SKETCH_POINT: 'point',
            cm.KEY_SKETCH_CENTERLINE: 'centerline',
            cm.KEY_SKETCH_RECTANGLE: 'rectangle',
            cm.KEY_SKETCH_CIRCLE: 'circle',
            cm.KEY_SKETCH_ARC: 'arc',
        }
        if key in tools:
            self._set_sketch_tool(tools[key])
            return True
        if key == cm.KEY_SKETCH_SMART_DIMENSION:
            self._start_smart_dimension(
                entity=getattr(self._viewport, 'last_menu_overlay', None))
            return True
        if key.startswith(cm.KEY_SKETCH_RELATION_PREFIX):
            self._set_sketch_constraint_kind(
                key[len(cm.KEY_SKETCH_RELATION_PREFIX):])
            return True
        if key == cm.KEY_SKETCH_TOGGLE_CONSTRUCTION:
            self._toggle_sketch_construction()
            return True
        if key == cm.KEY_SKETCH_MIRROR:
            self._start_sketch_mirror()
            return True
        if key in (
                cm.KEY_SKETCH_MOVE, cm.KEY_SKETCH_COPY, cm.KEY_SKETCH_ROTATE,
                cm.KEY_SKETCH_SCALE, cm.KEY_SKETCH_STRETCH):
            self._set_sketch_tool(key[len('sketch_'):])
            return True
        if key == cm.KEY_SKETCH_OFFSET:
            self._start_sketch_offset()
            return True
        if key == cm.KEY_SKETCH_REPLACE:
            self._start_sketch_replace()
            return True
        if key == cm.KEY_SKETCH_IMPORT_DXF:
            self._import_dxf(sitting_only=True)
            return True
        if key in (cm.KEY_SKETCH_FILLET, cm.KEY_SKETCH_CHAMFER):
            self._start_sketch_corner(
                'fillet' if key == cm.KEY_SKETCH_FILLET else 'chamfer')
            return True
        if key == cm.KEY_SKETCH_TRIM:
            self._trim_here_at_menu()
            return True
        if key == cm.KEY_SKETCH_EXIT:
            self._exit_sketch()
            return True
        if key == cm.KEY_SKETCH_SELECT:
            self._enter_sketch_select()
            return True
        if key == KEY_SHOW_IN_RELATIONS:
            hit = getattr(self._viewport, 'last_menu_relation', None) or (
                getattr(self._viewport, 'selected_relation', None))
            self._show_relations_panel(hit)
            return True
        if key == cm.KEY_SKETCH_CANCEL_SMART_DIMENSION:
            self._leave_smart_dimension_ui()
            self._refresh_sketch_on_plane_actions()
            return True
        if key == cm.KEY_SKETCH_CLEAR_SELECTIONS:
            session = getattr(self, '_smart_session', None)
            if session is not None and hasattr(session, 'clear_picks'):
                session.clear_picks()
                viewport = getattr(self, '_viewport', None)
                if (viewport is not None
                        and hasattr(viewport, 'set_selected_overlay_lines')):
                    viewport.set_selected_overlay_lines(())
                self._sync_dimension_box()
                self._show_dimension_status()
            return True
        if key == cm.KEY_SKETCH_END_CHAIN:
            self._enter_sketch_select()
            return True
        if key in (cm.KEY_SKETCH_DELETE, KEY_DELETE_RELATION):
            self._delete_sketch_entity()
            return True
        if key == cm.KEY_SKETCH_EDIT_VALUE:
            self._edit_sketch_dimension()
            return True
        if key == cm.KEY_SKETCH_DRIVING:
            self._statusbar.show_message(cm.TIP_SKETCH_DRIVING)
            return True
        return False

    def _on_dof_remove(self, finding) -> None:
        """Delete one conflicting constraint. One sketch undo step."""
        from kenforma.ui.picking import Refusal
        from kenforma.ui.sketch_dof import document_filename, remove_constraint

        source = self._editor.text()
        placed = getattr(self._viewport, 'sketch_plane', None)
        sketch = getattr(getattr(self._viewport, '_dof', None), 'sketch', None)
        filename = document_filename(getattr(self, '_file_path', None))
        edit = remove_constraint(
            source, finding, filename=filename, placed=placed, sketch=sketch)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        edits = tuple(getattr(edit, 'edits', ()) or ())
        if not edits:
            self._statusbar.show_error(str(edit))
            return
        if not self._write_sketch_source_edit(
                edit,
                label=getattr(edit, 'summary', '')
                or f'Remove {getattr(finding, "label", "")}'):
            return
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(getattr(edit, 'summary', '') or 'Removed.')
        note = getattr(self._viewport, 'note_dof_remove', None)
        if note is not None:
            note()
        self._run_now_after_sketch_edit()

    def _ensure_construction_on_sketch_toolbar(self) -> None:
        """Pin Construction on a Sketch toolbar when that bar exists."""
        action = getattr(self, '_sketch_construction_action', None)
        if action is None:
            return
        for bar in self.findChildren(QToolBar):
            title = f'{bar.objectName()} {bar.windowTitle()}'.lower()
            if 'sketch' not in title:
                continue
            if action not in bar.actions():
                bar.addAction(action)

    def _toggle_sketch_construction(self, want=None, entities=None) -> None:
        """Flip selected overlay entities between normal and construction.

        ``replace_spans`` is the only writer, so the toggle is one
        sketch undo step. ``want`` is True / False from the For
        construction checkbox; None toggles. ``entities`` is the dialog
        pick when refresh dropped the viewport selection.
        """
        from kenforma.ui.picking import Refusal
        from kenforma.ui.sketch_construction import toggle_construction

        # Qt flips a checkable QAction before this slot runs. Refresh
        # on every path so a refuse does not leave the checkmark wrong.
        try:
            session = getattr(self._viewport, '_draw_session', None)
            if (entities is None and session is not None
                    and getattr(session, 'line_chain_pending', lambda: False)()):
                session.set_construction(
                    want if want is not None
                    else not getattr(session, 'construction', False))
                return
            targets = entities if entities is not None else self._sketch_delete_targets()
            placed = getattr(self._viewport, 'sketch_plane', None)
            if not targets or placed is None:
                self._statusbar.show_error(
                    'Click a sketch line, arc, circle, or point first.')
                return
            edit = toggle_construction(
                self._editor.text(), placed, targets, want=want)
            if isinstance(edit, Refusal):
                self._statusbar.show_error(str(edit))
                return
            if getattr(edit, 'text', None) == getattr(edit, 'base', object()):
                return
            if not self._write_sketch_source_edit(
                    edit, label=getattr(edit, 'summary', '') or 'Construction'):
                return
            self._dirty = True
            self._update_title()
            self._statusbar.show_message(
                getattr(edit, 'summary', '') or 'Construction toggled.')
            self._refresh_overlay_lines()
            self._statusbar.hold_message()
            self._run_now_after_sketch_edit()
            self._refresh_overlay_lines()
        finally:
            self._refresh_sketch_on_plane_actions()

    def _commit_sketch_transform(self, stroke) -> None:
        """Write one transform call from a finished Move Entities gesture."""
        from kenforma.ui.picking import Refusal
        from kenforma.ui.sketch_transform_tool import (
            commit_transform, plan_from_clicks, transform_targets,
        )

        kind = getattr(stroke, 'kind', '')
        typed = None
        if 'typed' in (getattr(stroke, 'snap_kinds', ()) or ()):
            if kind == 'rotate':
                typed = float(getattr(stroke, 'start_angle', 0.0) or 0.0)
            elif kind == 'scale':
                typed = float(getattr(stroke, 'radius', 0.0) or 0.0)
        names = getattr(stroke, 'snap_names', ()) or ()
        points = getattr(stroke, 'points', ()) or ()
        plan = plan_from_clicks(
            kind, stroke.start, stroke.end, typed=typed,
            center_name=names[0] if names else '',
            reference=getattr(stroke, 'mid', None),
            box=points if kind == 'stretch' and len(points) == 2 else None)
        if isinstance(plan, Refusal):
            self._statusbar.show_error(str(plan))
            return
        entities = transform_targets(self._sketch_delete_targets())
        edit = commit_transform(
            self._editor.text(),
            getattr(self._viewport, 'sketch_plane', None),
            entities, plan)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        if not self._write_sketch_source_edit(
                edit, label=getattr(edit, 'summary', '') or 'Move Entities'):
            return
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(
            getattr(edit, 'summary', '') or 'Transformed.')
        self._refresh_overlay_lines()
        self._statusbar.hold_message()
        self._run_now_after_sketch_edit()
        self._refresh_overlay_lines()

    def _start_sketch_mirror(self) -> None:
        """Write ``mirror_entities(...)`` for the current selection. One undo."""
        from kenforma.ui.picking import Refusal
        from kenforma.ui.sketch_mirror import commit_mirror, mirror_targets

        got = mirror_targets(
            self._sketch_delete_targets(),
            getattr(self._viewport, 'last_menu_overlay', None))
        if isinstance(got, Refusal):
            self._statusbar.show_error(str(got)); return
        edit = commit_mirror(
            self._editor.text(), getattr(self._viewport, 'sketch_plane', None),
            *got)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit)); return
        if not self._write_sketch_source_edit(
                edit, label=getattr(edit, 'summary', '') or 'Mirror Entities'):
            return
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(getattr(edit, 'summary', '') or 'Mirrored.')
        self._viewport._last_menu_overlay = None
        if getattr(self._viewport, 'set_selected_overlay_lines', None):
            self._viewport.set_selected_overlay_lines(())
        self._refresh_overlay_lines()
        self._statusbar.hold_message()
        self._run_now_after_sketch_edit()
        self._refresh_overlay_lines()

    def _start_sketch_replace(self) -> None:
        """Write ``sk.replace_entity(...)`` for the current selection. One undo."""
        from kenforma.ui.picking import Refusal
        from kenforma.ui.sketch_replace import commit_replace, replace_targets

        got = replace_targets(
            self._sketch_delete_targets(),
            getattr(self._viewport, 'last_menu_overlay', None))
        if isinstance(got, Refusal):
            self._statusbar.show_error(str(got)); return
        edit = commit_replace(
            self._editor.text(), getattr(self._viewport, 'sketch_plane', None),
            *got)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit)); return
        if not self._write_sketch_source_edit(
                edit, label=getattr(edit, 'summary', '') or 'Replace Entity'):
            return
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(
            getattr(edit, 'summary', '') or 'Replaced.')
        self._viewport._last_menu_overlay = None
        if getattr(self._viewport, 'set_selected_overlay_lines', None):
            self._viewport.set_selected_overlay_lines(())
        self._refresh_overlay_lines()
        self._statusbar.hold_message()
        self._run_now_after_sketch_edit()
        self._refresh_overlay_lines()

    def _start_sketch_convert(self, *, require_selection: bool = True) -> None:
        """Project selected model edges into the sitting sketch. One undo."""
        from kenforma.ui.picking import Refusal
        from kenforma.ui.sketch_convert import (
            MSG_EMPTY_SELECTION, MSG_NO_SKETCH_PLANE, STATUS_CONVERTED,
            commit_convert, window_convert_selectors,
        )

        placed = getattr(self._viewport, 'sketch_plane', None)
        if placed is None:
            if require_selection:
                self._statusbar.show_error(MSG_NO_SKETCH_PLANE)
            return
        selectors = window_convert_selectors(self)
        if not selectors:
            if require_selection:
                self._statusbar.show_error(MSG_EMPTY_SELECTION)
            return
        edit = commit_convert(
            self._editor.text(), placed, selectors,
            part=getattr(self, '_last_part', None))
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        if not self._write_sketch_source_edit(
                edit, label=getattr(edit, 'summary', '') or 'Convert Entities'):
            return
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(
            getattr(edit, 'summary', '') or STATUS_CONVERTED)
        self._selected_edge_identifiers = ()
        self._selected_edge_identifier = ''
        self._selected_face_identifier = ''
        self._multi_edge_gesture = False
        selection = getattr(self, 'selection', None)
        if selection is not None and hasattr(selection, 'clear'):
            selection.clear()
        self._refresh_overlay_lines()
        self._statusbar.hold_message()
        self._run_now_after_sketch_edit()
        self._refresh_overlay_lines()

    def _start_sketch_close_to_model(self, *, require_selection: bool = True) -> None:
        """Write ``sk.close_to_model`` from the selected model edges. One undo."""
        from kenforma.ui.picking import Refusal
        from kenforma.ui.sketch_close_to_model import (
            MSG_EMPTY_SELECTION, MSG_NO_SKETCH_PLANE, STATUS_CLOSED,
            commit_close_to_model, window_close_selectors,
        )

        placed = getattr(self._viewport, 'sketch_plane', None)
        if placed is None:
            if require_selection:
                self._statusbar.show_error(MSG_NO_SKETCH_PLANE)
            return
        selectors = window_close_selectors(self)
        if not selectors:
            if require_selection:
                self._statusbar.show_error(MSG_EMPTY_SELECTION)
            return
        edit = commit_close_to_model(
            self._editor.text(), placed, selectors,
            part=getattr(self, '_last_part', None))
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        if not self._write_sketch_source_edit(
                edit, label=getattr(edit, 'summary', '') or 'Close Sketch to Model'):
            return
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(
            getattr(edit, 'summary', '') or STATUS_CLOSED)
        self._selected_edge_identifiers = ()
        self._selected_edge_identifier = ''
        self._selected_face_identifier = ''
        self._multi_edge_gesture = False
        selection = getattr(self, 'selection', None)
        if selection is not None and hasattr(selection, 'clear'):
            selection.clear()
        self._refresh_overlay_lines()
        self._statusbar.hold_message()
        self._run_now_after_sketch_edit()
        self._refresh_overlay_lines()

    def _start_sketch_offset(self) -> None:
        """Offset the selected chain. One dialog, one undo."""
        from kenforma.ui.picking import Refusal
        from kenforma.ui.sketch_offset import (
            DEFAULT_DISTANCE_M, MSG_EMPTY_SELECTION, commit_offset,
            default_side, file_length_unit, offset_targets, preview_polylines,
        )

        overlay = None
        try:
            targets = offset_targets(self._sketch_delete_targets())
            placed = getattr(self._viewport, 'sketch_plane', None)
            if not targets or placed is None:
                self._statusbar.show_error(MSG_EMPTY_SELECTION)
                return
            side = default_side(targets)
            unit = file_length_unit(self._editor.text())
            getter = getattr(self._viewport, '_sketch_overlay', None)
            overlay = getter() if getter is not None else None

            def on_change(distance_m, new_side):
                preview = preview_polylines(targets, distance_m, new_side)
                chains = () if isinstance(preview, Refusal) else preview
                if overlay is not None:
                    overlay.set_offset_preview(chains)
                return preview

            plan = self._ask_sketch_offset(
                distance_m=DEFAULT_DISTANCE_M, side=side, unit=unit,
                on_change=on_change)
            if plan is None:
                return
            edit = commit_offset(
                self._editor.text(), placed, targets,
                plan.distance_m, plan.side)
            if isinstance(edit, Refusal):
                self._statusbar.show_error(str(edit))
                return
            if not self._write_sketch_source_edit(
                    edit, label=getattr(edit, 'summary', '') or 'Offset Entities'):
                return
            self._dirty = True
            self._update_title()
            self._statusbar.show_message(
                getattr(edit, 'summary', '') or 'Offset entities.')
            self._refresh_overlay_lines()
            self._statusbar.hold_message()
            self._run_now_after_sketch_edit()
            self._refresh_overlay_lines()
        finally:
            if overlay is not None:
                overlay.set_offset_preview(())
            self._refresh_sketch_on_plane_actions()

    def _ask_sketch_offset(self, *, distance_m, side, unit, on_change):
        """The Offset Entities form. Tests replace this."""
        from kenforma.ui.sketch_offset_dialog import ask_offset

        return ask_offset(
            self, distance_m=distance_m, side=side, unit=unit,
            on_change=on_change)

    def _ask_sketch_text(self, **kwargs):
        """The Sketch Text form. Tests replace this."""
        from kenforma.ui.sketch_text_dialog import ask_text

        return ask_text(self, **kwargs)

    def _along_name_at(self, uv) -> str:
        """Curve name under ``uv`` for ``sk.text(along=...)``, else ''."""
        from kenforma.ui.sketch_constraint import (
            OverlayCircle, OverlayLine, OverlayPoint, OverlayText,
        )
        from kenforma.ui.sketch_entity_feedback import (
            entity_hover_at, overlay_kind,
        )

        vp = getattr(self, '_viewport', None)
        if vp is None or uv is None:
            return ''
        scale = 400.0
        getter = getattr(vp, '_sketch_px_per_m', None)
        if callable(getter):
            try:
                scale = float(getter(uv) or scale)
            except (TypeError, ValueError):
                pass
        hover = entity_hover_at(
            uv, getattr(vp, 'overlay_entities', ()) or (),
            px_per_m=scale)
        entity = getattr(hover, 'entity', None) if hover is not None else None
        if entity is None or isinstance(entity, (OverlayPoint, OverlayText)):
            return ''
        if overlay_kind(entity) not in ('line', 'arc', 'circle'):
            return ''
        if not isinstance(entity, (OverlayLine, OverlayCircle)):
            return ''
        return str(
            getattr(entity, 'write_name', '')
            or getattr(entity, 'name', '')
            or getattr(entity, 'kernel_name', '')
            or '')

    def _commit_sketch_text(self, stroke) -> None:
        """Dialog then one ``sk.text(...)`` write."""
        from kenforma.ui.picking import Refusal
        from kenforma.ui.sketch_emit import (
            DEFAULT_FONT, DEFAULT_TEXT_HEIGHT_M, apply_text,
        )

        placed = getattr(self._viewport, 'sketch_plane', None)
        uv = getattr(stroke, 'start', None) or (0.0, 0.0)
        along = self._along_name_at(uv)
        at = (0.0, 0.0) if along else uv
        params = self._ask_sketch_text(
            text='',
            height_m=DEFAULT_TEXT_HEIGHT_M,
            unit=self._file_length_unit(),
            font=DEFAULT_FONT,
            angle=0.0,
            along=along,
            construction=False,
            at=at,
        )
        if params is None:
            return
        params.setdefault('at', at)
        edit = apply_text(self._editor.text(), placed, params)
        self._apply_text_source_edit(edit)

    def _on_sketch_text_edit(self, entity) -> None:
        """Re-open Sketch Text on an existing overlay entity."""
        from kenforma.ui.sketch_constraint import OverlayText
        from kenforma.ui.sketch_emit import (
            DEFAULT_FONT, DEFAULT_TEXT_HEIGHT_M, apply_text_edit,
        )

        if not isinstance(entity, OverlayText):
            return
        placed = getattr(self._viewport, 'sketch_plane', None)
        at = entity.at_uv or (0.0, 0.0)
        params = self._ask_sketch_text(
            text=entity.content,
            height_m=entity.height if entity.height else DEFAULT_TEXT_HEIGHT_M,
            unit=self._file_length_unit(),
            font=entity.font or DEFAULT_FONT,
            angle=entity.angle,
            along=entity.along or '',
            construction=bool(entity.construction),
            at=at,
            name=entity.name or None,
        )
        if params is None:
            return
        params.setdefault('at', at)
        edit = apply_text_edit(self._editor.text(), placed, entity, params)
        self._apply_text_source_edit(edit)

    def _apply_text_source_edit(self, edit) -> None:
        from kenforma.ui.picking import Refusal

        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        if not self._write_sketch_source_edit(
                edit, label=getattr(edit, 'summary', '') or 'Sketch text'):
            return
        self._rebind_sitting_lineno(
            int(getattr(edit, 'sketch_lineno', 0) or 0),
            str(getattr(edit, 'sketch_function', '') or ''),
            getattr(edit, 'sketch_body_key', ()))
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(
            getattr(edit, 'summary', '') or 'Sketch text')
        self._refresh_overlay_lines()
        self._statusbar.hold_message()
        self._run_now_after_sketch_edit()
        self._refresh_overlay_lines()

    def _start_sketch_corner(self, kind: str) -> None:
        """Resolve a selected corner, or arm a pick session. One dialog, one undo."""
        from kenforma.ui.picking import Refusal
        from kenforma.ui.sketch_constraint import OverlayLine, OverlayPoint
        from kenforma.ui.sketch_corner import resolve_corner

        selected = self._sketch_delete_targets()
        pool = getattr(self._viewport, 'overlay_entities', ()) or ()
        pair = resolve_corner(selected, pool)
        placed = getattr(self._viewport, 'sketch_plane', None)
        if placed is None:
            self._statusbar.show_error(
                str(pair) if isinstance(pair, Refusal)
                else 'Select a corner point or two lines that meet.')
            return
        if not isinstance(pair, Refusal):
            self._apply_sketch_corner(kind, selected, pair, pool)
            return
        lines = [item for item in selected if isinstance(item, OverlayLine)]
        points = [item for item in selected if isinstance(item, OverlayPoint)]
        if len(lines) >= 2:
            self._statusbar.show_error(str(pair))
            if getattr(self._viewport, 'set_selected_overlay_lines', None):
                self._viewport.set_selected_overlay_lines(())
            self._viewport._last_menu_overlay = None
            self._arm_sketch_corner(kind, announce=False)
            return
        seed = lines[0] if len(lines) == 1 and not points else None
        self._arm_sketch_corner(kind, seed=seed)
        self._viewport._last_menu_overlay = None

    def _arm_sketch_corner(self, kind: str, seed=None, *, announce: bool = True) -> None:
        """Arm the Fillet / Chamfer pick session. A line seed waits for its partner."""
        from kenforma.ui.sketch_click import selection_key
        from kenforma.ui.sketch_corner import prompt_for

        self._leave_smart_dimension_ui()
        self._refresh_overlay_lines()
        if getattr(self._viewport, 'set_corner_kind', None) is None:
            return
        self._viewport.set_corner_kind(kind)
        session = getattr(self._viewport, '_corner_session', None)
        if seed is not None and session is not None:
            live = seed
            want = selection_key(seed)
            if want is not None:
                for item in getattr(self._viewport, 'overlay_entities', ()) or ():
                    if selection_key(item) == want:
                        live = item
                        break
            session.pick(live, pool=getattr(
                self._viewport, 'overlay_entities', ()) or ())
            self._viewport.set_selected_overlay_lines(session.picks)
        self._refresh_sketch_on_plane_actions()
        if announce:
            self._statusbar.show_message(
                prompt_for(kind, len(getattr(
                    self._viewport, 'corner_picks', ()))))

    def _on_sketch_corner_cancelled(self) -> None:
        """Right-click while Fillet / Chamfer is armed. Same exit as Esc."""
        self._enter_sketch_select()

    def _on_sketch_corner_picked(self, payload) -> None:
        """A finished Fillet / Chamfer pick — open the size dialog, or say why not."""
        from kenforma.ui.picking import Refusal
        from kenforma.ui.sketch_corner import resolve_corner

        if isinstance(payload, Refusal):
            self._statusbar.show_error(str(payload))
            return
        if not payload or len(payload) != 2:
            return
        kind, selected = payload
        pool = getattr(self._viewport, 'overlay_entities', ()) or ()
        pair = resolve_corner(selected, pool)
        if isinstance(pair, Refusal):
            self._statusbar.show_error(str(pair))
            return
        self._apply_sketch_corner(kind, selected, pair, pool)

    def _apply_sketch_corner(self, kind, selected, pair, pool) -> None:
        """The existing ask_corner flow. One dialog, one undo."""
        from kenforma.ui.picking import Refusal
        from kenforma.ui.sketch_corner import (
            DEFAULT_CHAMFER_M, DEFAULT_FILLET_M, CornerPlan, commit_corner,
            file_angle_unit, file_length_unit, preview_parts,
        )

        placed = getattr(self._viewport, 'sketch_plane', None)
        getter = getattr(self._viewport, '_sketch_overlay', None)
        overlay = getter() if getter is not None else None
        if placed is None:
            self._statusbar.show_error(
                'Select a corner point or two lines that meet.')
            return
        start_m = DEFAULT_FILLET_M if kind == 'fillet' else DEFAULT_CHAMFER_M

        def on_change(plan):
            preview = preview_parts(pair[0], pair[1], plan)
            if overlay is not None:
                if isinstance(preview, Refusal):
                    overlay.set_corner_preview(())
                else:
                    kept, cut, d1, d2 = preview
                    overlay.set_corner_preview(kept, cut=cut, d1=d1, d2=d2)

        try:
            on_change(CornerPlan(kind=kind, distance_m=start_m))
            plan = self._ask_sketch_corner(
                kind=kind, distance_m=start_m,
                unit=file_length_unit(self._editor.text()),
                angle_unit=file_angle_unit(self._editor.text()),
                on_change=on_change, walls=pair)
            if plan is None:
                self._statusbar.show_message('Select. The sketch stays up.')
                return
            edit = commit_corner(
                self._editor.text(), placed, selected, plan, pool=pool)
            if isinstance(edit, Refusal):
                self._statusbar.show_error(str(edit))
                return
            label = getattr(edit, 'summary', '') or 'Sketch Fillet'
            if not self._write_sketch_source_edit(edit, label=label):
                return
            self._dirty = True
            self._update_title()
            self._statusbar.show_message(label)
            self._refresh_overlay_lines()
            self._statusbar.hold_message()
            self._run_now_after_sketch_edit()
            self._refresh_overlay_lines()
        finally:
            if overlay is not None:
                overlay.set_corner_preview(())
            self._refresh_sketch_on_plane_actions()

    def _ask_sketch_corner(self, **kwargs):
        from kenforma.ui.sketch_corner_dialog import ask_corner
        return ask_corner(self, **kwargs)

    def _delete_sketch_entity(self) -> None:
        """Delete the right-clicked sketch entity. One undo step.

        ``replace_spans`` is the only writer. ``setText`` would drop
        the undo history, so this path does not call it.
        """
        from kenforma.ui.picking import Refusal
        from kenforma.ui.sketch_delete import delete_entities
        from kenforma.ui.sketch_relation_delete import (
            delete_relation, is_relation_target,
        )

        selected = tuple(getattr(
            self._viewport, 'selected_overlay_lines', ()) or ())
        if not selected:
            panel = getattr(self, '_relations_panel', None)
            dock = getattr(self, '_relations_dock', None)
            try:
                rows = (
                    panel.selected_rows()
                    if panel is not None and self._dock_is_open(dock)
                    else ())
            except (AttributeError, RuntimeError):
                rows = ()
            if rows:
                self._delete_panel_relations(rows)
                return

        targets = self._sketch_delete_targets()
        placed = getattr(self._viewport, 'sketch_plane', None)
        if not targets or placed is None:
            self._statusbar.show_error(
                'Click a sketch line, arc, circle, point, or dimension first.')
            return
        if len(targets) == 1 and is_relation_target(targets[0]):
            edit = delete_relation(self._editor.text(), placed, targets[0])
            if isinstance(edit, Refusal):
                self._statusbar.show_error(str(edit))
                return
            dock = getattr(self, '_relations_dock', None)
            if not self._dock_is_open(dock):
                from kenforma.ui.sketch_relations import panel_deleted_status
                summary = panel_deleted_status(1)
            else:
                summary = getattr(edit, 'summary', '') or 'Deleted relation.'
            if not self._write_sketch_source_edit(edit, label=summary):
                return
            self._dirty = True
            self._update_title()
            self._hold_deleted_status(summary)
            clearer = getattr(self._viewport, 'clear_relation_selection', None)
            if callable(clearer):
                clearer()
            self._refresh_overlay_lines()
            self._request_sitting_findings()
            self._run_now_after_sketch_edit()
            self._apply_current_sketch_status()
            return
        edit = delete_entities(self._editor.text(), placed, targets)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        edits = tuple(getattr(edit, 'edits', ()) or ())
        if not edits:
            self._statusbar.show_error(
                'That sketch entity is not in the file.')
            return
        if not self._write_sketch_source_edit(
                edit, label=getattr(edit, 'summary', '') or 'Delete'):
            return
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(getattr(edit, 'summary', '') or 'Deleted.')
        self._viewport._last_menu_overlay = None
        if getattr(self._viewport, 'set_selected_overlay_lines', None):
            self._viewport.set_selected_overlay_lines(())
        self._refresh_overlay_lines()
        self._run_now_after_sketch_edit()

    def _sketch_delete_targets(self) -> tuple:
        """The selection, or the entity under the click when nothing is selected."""
        selected = tuple(getattr(
            self._viewport, 'selected_overlay_lines', ()) or ())
        if selected:
            return selected
        relation = getattr(self._viewport, 'selected_relation', None)
        if relation is None:
            relation = getattr(self._viewport, 'last_menu_relation', None)
        if relation is not None:
            return (relation,)
        dimension = getattr(self._viewport, 'last_menu_dimension', None)
        if dimension is not None:
            return (dimension,)
        entity = getattr(self._viewport, 'last_menu_overlay', None)
        if entity is None:
            return ()
        return (entity,)

    def _edit_sketch_dimension(self) -> None:
        """Edit the one selected dimension. More than one names the prerequisite."""
        from kenforma.ui.context_menu import TIP_SKETCH_EDIT_ONE
        from kenforma.ui.sketch_click import OverlayDimension

        dims = [item for item in self._sketch_delete_targets()
                if isinstance(item, OverlayDimension)]
        if len(dims) != 1:
            self._statusbar.show_message(TIP_SKETCH_EDIT_ONE)
            return
        self._on_sketch_dimension_edit(dims[0].index)

    def _clear_sketch_on_plane(self) -> None:
        """Drop the overlay. The same exit as the confirm corner."""
        self._exit_sketch()

    def _sitting_sketch_name(self) -> str:
        """Feature name of the sitting sketch, or empty."""
        overlay = None
        getter = getattr(self._viewport, '_sketch_overlay', None)
        if callable(getter):
            try:
                overlay = getter()
            except (AttributeError, RuntimeError, TypeError):
                overlay = None
        finder = getattr(overlay, '_sitting_sketch_feature', None)
        feat = finder() if callable(finder) else None
        return str(getattr(feat, 'name', '') or '')

    def _idle_sketch_is_hidden(self, name: str) -> bool:
        """True when the named idle / unconsumed sketch is eye-hidden."""
        from kenforma.ui.sketch_normal_to import override_for_sketch

        if not name:
            return False
        part = getattr(self, '_last_part', None)
        for feat in getattr(part, 'features', ()) or ():
            if getattr(feat, 'kind', '') == 'sketch' and feat.name == name:
                shown = override_for_sketch(self, feat, name=name)
                if shown is None:
                    return not bool(getattr(feat, 'visible', True))
                return shown is False
        shown = override_for_sketch(self, name=name)
        return shown is False

    def _toggle_named_sketch_visibility(self, name: str) -> None:
        """Tree and viewport Show / Hide for one sketch (#3390)."""
        if not name:
            return
        from kenforma.ui.sketch_normal_to import (
            apply_idle_sketch_visibility,
            remember_user_sketch_visibility,
        )

        part = getattr(self, '_last_part', None)
        feat = None
        for node in getattr(part, 'features', ()) or ():
            if getattr(node, 'kind', '') == 'sketch' and node.name == name:
                feat = node
                break
        tree = getattr(self._viewport, '_feature_tree_widget', None)
        if tree is not None:
            target = feat
            if target is None:
                finder = getattr(tree, 'idle_row_named', None)
                target = finder(name) if callable(finder) else None
            toggle = getattr(tree, '_toggle_visibility', None)
            if target is not None and callable(toggle):
                toggle(target, tree._eye_button_for(target))
                return
        hidden = self._idle_sketch_is_hidden(name)
        ident = None
        for row in getattr(self._viewport, '_idle_sketches', ()) or ():
            if row and row[0] == name:
                ident = row[3] if len(row) > 3 else None
                break
        if ident is None:
            from kenforma.ui.sketch_normal_to import idle_sketch_tree_items

            for row in idle_sketch_tree_items(self, part):
                if row.name == name:
                    ident = row.ident
                    break
        remember_user_sketch_visibility(
            self, feat, hidden, ident=ident, name=name)
        apply_idle_sketch_visibility(self, part)

    def _exit_sketch(self) -> None:
        """Leave the sketch. Menu, ring west, confirm corner, and Enter.

        An entity still in progress is dropped and nothing is written
        for it. Completed geometry stays in the file. Menu, ring west,
        the confirm corner, and unconsumed Enter all come through here.
        Esc does not.
        """
        from kenforma.ui.sketch_on_plane import STOPPED
        from kenforma.ui.sketch_normal_to import snapshot_exit_sketch_aabb

        snapshot_exit_sketch_aabb(self)
        self._shape_reset_length()
        viewport = self._viewport
        if getattr(viewport, 'cancel_sketch_stroke', None) is not None:
            viewport.cancel_sketch_stroke()
        session = getattr(viewport, '_constraint_session', None)
        if session is not None and getattr(session, 'cancel', None):
            session.cancel()
        corner = getattr(viewport, '_corner_session', None)
        if corner is not None and getattr(corner, 'cancel', None):
            corner.cancel()
        self._leave_smart_dimension_ui()
        self._sketch_on_plane.stop()
        self._sitting_sketch_node = None
        self._set_toolbar_plane_targets(False)
        self._viewport.clear_sketch_plane()
        self._sketch_on_plane_action.setChecked(False)
        self._refresh_sketch_on_plane_actions()
        self._refresh_authoring_chrome()
        self._reset_sketch_history_depths(clear_shared=True)
        self._refresh_undo_redo_actions()
        self._restore_sketch_entry_view()
        self._statusbar.release_hold()
        self._statusbar.show_message(STOPPED)

    def _reset_sketch_history_depths(self, *, clear_shared: bool = False) -> None:
        """Sketch enter / exit: the floor is the buffer as it sits now."""
        self._sketch_undo_depth = 0
        self._sketch_redo_depth = 0
        if clear_shared:
            # Draw mode is already the new value. Enter remembers the
            # pre-sketch buffer; exit collapses a changed session to
            # one shared source snapshot. Chrome hide stays (#3336).
            if bool(getattr(self._viewport, 'sketch_draw_mode', False)):
                self._capture_sketch_session_source()
                self._clear_shared_history(chrome=False)
            else:
                self._commit_sketch_session_history()
        self._sketch_floor_seq = self._newer_peer_seq()

    def _capture_sketch_session_source(self) -> None:
        """Remember the buffer at sketch enter for a later session snapshot."""
        editor = getattr(self, '_editor', None)
        self._sketch_session_source = (
            editor.text() if editor is not None else '')

    def _commit_sketch_session_history(self) -> None:
        """Drop sketch-era source/typed; push one snapshot if the file moved."""
        before = getattr(self, '_sketch_session_source', None)
        if before is None:
            return
        self._sketch_session_source = None
        editor = getattr(self, '_editor', None)
        after = editor.text() if editor is not None else ''
        self._clear_shared_history(chrome=False)
        if editor is None or before == after:
            return
        self._push_sketch_session_source(before, after)

    def _push_sketch_session_source(self, before: str, after: str) -> None:
        """One feature source command whose QScintilla undo matches it.

        The buffer already holds ``after``. Rewriting it as one
        QScintilla step must not flip ``_dirty``: teardown sets that
        flag false before ``_exit_sketch``, and a save prompt there
        would hang offscreen.
        """
        editor = getattr(self, '_editor', None)
        if editor is None or before == after:
            return
        was_dirty = bool(getattr(self, '_dirty', False))
        self._sketch_history_guard = True
        try:
            blocker = getattr(editor, 'blockSignals', None)
            blocked = False
            if callable(blocker):
                blocker(True)
                blocked = True
            try:
                editor.setText(before)
                if not self._replace_feature_source(after, label='Sketch'):
                    editor.setText(after)
            finally:
                if blocked:
                    blocker(False)
        finally:
            self._sketch_history_guard = False
            self._dirty = was_dirty
            self._update_title()

    def _enter_sketch_select(self) -> None:
        """Drop the armed tool. The sketch stays."""
        from kenforma.ui.sketch_draw import TOOL_SELECT

        self._leave_smart_dimension_ui()
        if getattr(self._viewport, 'set_sketch_tool', None) is not None:
            self._viewport.set_sketch_tool(TOOL_SELECT)
        self._refresh_sketch_on_plane_actions()
        self._statusbar.show_message('Select. The sketch stays up.')

    def _sketch_in_progress(self) -> bool:
        """A stroke or a constraint pick that Esc should cancel only."""
        viewport = self._viewport
        session = getattr(viewport, '_draw_session', None)
        if session is not None and getattr(session, 'pending', False):
            return True
        picks = getattr(viewport, '_constraint_session', None)
        if picks is not None and getattr(picks, 'pending', False):
            return True
        corner = getattr(viewport, '_corner_session', None)
        return bool(corner is not None and getattr(corner, 'pending', False))

    def _sketch_escape_tool(self) -> str:
        """The armed tool name, or ``select`` when nothing is armed."""
        from kenforma.ui.sketch_esc import SELECT

        viewport = self._viewport
        if getattr(viewport, 'constraint_kind', None):
            return str(viewport.constraint_kind)
        if getattr(viewport, 'corner_kind', None):
            return str(viewport.corner_kind)
        if getattr(viewport, 'trim_kind', None):
            return str(viewport.trim_kind)
        if getattr(viewport, 'smart_dimension', False):
            return 'smart_dimension'
        tool = getattr(viewport, 'sketch_tool', None) or 'auto'
        return tool if tool else SELECT

    def _cancel_sketch_in_progress(self) -> None:
        """Drop the entity in progress. The tool stays armed."""
        self._shape_reset_length()
        viewport = self._viewport
        if getattr(viewport, 'cancel_sketch_stroke', None) is not None \
                and viewport.cancel_sketch_stroke():
            self._statusbar.show_message(
                'Cancelled the stroke. The tool stays armed.')
            return
        session = getattr(viewport, '_constraint_session', None)
        if session is not None and session.cancel():
            self._statusbar.show_message(
                'Cancelled the pick. The tool stays armed.')
            return
        corner = getattr(viewport, '_corner_session', None)
        if corner is not None and corner.cancel():
            if getattr(viewport, 'set_selected_overlay_lines', None):
                viewport.set_selected_overlay_lines(())
            self._statusbar.show_message(
                'Cancelled the pick. The tool stays armed.')

    def _cancel_sketch_on_plane(self) -> bool:
        """Esc drops one rung. It never leaves the sketch.

        An entity in progress is cancelled and the tool stays. The next
        Esc returns to Select. A sketch that is only waiting for a face
        still cancels that pick, because no sketch is sitting yet.
        """
        from kenforma.ui.sketch_esc import SELECT, sketch_escape

        plane = getattr(self._viewport, 'sketch_plane', None)
        if plane is None:
            if self._cancel_sketch_plane_pick():
                return True
            active = bool(getattr(self, '_sketch_on_plane', None)
                          and self._sketch_on_plane.active)
            if not active:
                return False
            self._sketch_on_plane.stop()
            self._sketch_on_plane_action.setChecked(False)
            self._refresh_sketch_on_plane_actions()
            self._refresh_authoring_chrome()
            return True
        before_progress = self._sketch_in_progress()
        before_tool = self._sketch_escape_tool()
        before_selected = bool(self._viewport.selected_overlay_lines) or bool(
            getattr(self._viewport, 'selected_relation', None))
        progress, tool, selected, open_ = sketch_escape(
            in_progress=before_progress, tool=before_tool,
            selected=before_selected, sketch_open=True)
        if not open_:
            return False
        if before_progress and not progress:
            self._cancel_sketch_in_progress()
            return True
        mirror = getattr(self._viewport, '_dynamic_mirror', None)
        if mirror is not None and mirror.armed:
            from kenforma.ui.sketch_dynamic_mirror import STATUS_ENDED
            from kenforma.ui.sketch_draw import TOOL_DYNAMIC_MIRROR
            mirror.disarm()
            self._sync_dynamic_mirror_overlay()
            if before_tool == TOOL_DYNAMIC_MIRROR:
                self._enter_sketch_select()
            else:
                from kenforma.ui.sketch_flyouts import sync_sketch_toolbar
                sync_sketch_toolbar(self)
                self._refresh_sketch_on_plane_actions()
            self._statusbar.show_message(STATUS_ENDED)
            return True
        # Item 6: the stroke and the constraint consume Esc first and
        # write nothing. The jump highlight clears on a later Esc,
        # still without writing, before the rest of the ladder.
        session = getattr(self._viewport, '_dof', None)
        listed = bool(getattr(session, 'list_open', False))
        if getattr(self._viewport, 'clear_dof_highlight', None) is not None \
                and self._viewport.clear_dof_highlight():
            end_cycle = getattr(self._viewport, 'end_dof_tab_cycle', None)
            if end_cycle is not None:
                end_cycle()
            if listed:
                self._statusbar.show_message('Closed the conflict list.')
            else:
                self._statusbar.show_message('Cleared the DOF highlight.')
            return True
        if before_tool != SELECT and tool == SELECT:
            self._enter_sketch_select()
            return True
        if before_selected and not selected:
            self._viewport.set_selected_overlay_lines(())
            clearer = getattr(self._viewport, 'clear_relation_selection', None)
            if callable(clearer):
                clearer()
            self._statusbar.show_message(
                'Selection cleared. The sketch stays up.')
            return True
        self._statusbar.show_message(
            "Esc doesn't leave the sketch. Use Exit Sketch.")
        return True

    # ── Sketch on plane: pick a plane or a flat face, then open ─────────────
    #
    # The context-menu item used to call _toggle_sketch_on_plane, which
    # only flipped SketchOnPlaneMode. That sits an overlay on a later
    # face click and writes nothing until a stroke. SolidWorks opens
    # the sketch. The pick state lives on SketchPlanePick, private to
    # this command, with the same start / offer_pick / commit / cancel
    # shape as #2629's pick_session so it can move there after merge.

    def _sketch_plane_session(self):
        session = getattr(self, '_sketch_plane_pick', None)
        if session is None:
            from kenforma.ui.sketch_plane_command import SketchPlanePick
            session = self._sketch_plane_pick = SketchPlanePick()
        return session

    def _sketch_plane_pick_active(self) -> bool:
        session = getattr(self, '_sketch_plane_pick', None)
        return bool(session is not None and session.active)

    def _start_sketch_on_plane(self) -> None:
        """Right-click Sketch on plane.

        A planar face or an origin plane that is already selected opens
        immediately. Otherwise the status bar asks for a pick, the
        three origin planes are shown, and Esc restores the previous
        status line without writing.
        """
        from kenforma.ui.sketch_on_plane import NEED_A_PART, NOT_A_PART
        from kenforma.ui.sketch_plane_command import (
            PROMPT, SketchPlaneOwner, classify_hit, stable_placed,
        )

        if getattr(self._mate_result, 'assembly', None) is not None:
            self._statusbar.show_error(NOT_A_PART)
            return
        part = getattr(self, '_last_part', None)
        if part is None:
            self._statusbar.show_error(NEED_A_PART)
            return

        chosen = self._preselected_sketch_plane(part)
        if chosen is not None:
            self._open_sketch_on(stable_placed(part, chosen))
            return

        label = getattr(self._statusbar, '_msg_label', None)
        previous = label.text() if label is not None else ''
        self._sketch_plane_status_before = previous
        self._sketch_plane_pending = None
        self._sketch_plane_took = False
        self._reveal_origin_planes(part)
        setter = getattr(self._viewport, 'set_sketch_plane_picking', None)
        if callable(setter):
            setter(True)

        owner = SketchPlaneOwner(self)
        self._sketch_plane_owner = owner

        def pick_filter(hit):
            kind, payload = classify_hit(hit, self._last_part)
            if kind == 'accept':
                self._sketch_plane_pending = stable_placed(
                    self._last_part, payload)
                return None
            if kind == 'refuse':
                self._sketch_plane_pending = None
                return payload or PROMPT
            self._sketch_plane_pending = None
            return PROMPT

        def on_preview(_hit):
            self._sketch_plane_took = True
            placed = self._sketch_plane_pending
            if getattr(placed, 'kind', None) == 'plane':
                self._preview_sketch_plane(placed)
            label = getattr(self._statusbar, '_msg_label', None)
            if label is not None and label.text() != PROMPT:
                self._statusbar.show_message(PROMPT)

        def on_commit():
            placed = getattr(self, '_sketch_plane_pending', None)
            self._sketch_plane_pending = None
            self._leave_sketch_plane_chrome()
            if placed is not None:
                self._open_sketch_on(placed)

        self._sketch_plane_session().start(
            owner,
            pick_filter=pick_filter,
            on_preview=on_preview,
            on_commit=on_commit,
        )
        self._statusbar.show_message(PROMPT)

    def _preselected_sketch_plane(self, part):
        """A planar face or origin plane already selected, or None."""
        from kenforma.ui.picking import Refusal
        from kenforma.ui.sketch_on_plane import (
            SketchOnPlane, place_on_datum, place_on_identifier,
            place_on_standard,
        )
        from kenforma.ui.sketch_plane_command import origin_plane_key

        key = getattr(self, '_selected_datum_key', '') or ''
        if not key:
            key = self._tree_origin_plane_key()
        if key:
            standard = origin_plane_key(key) or (
                key if key in ('xy', 'xz', 'yz') else '')
            if standard:
                placed = place_on_standard(standard)
            else:
                placed = place_on_datum(part, key)
            if isinstance(placed, SketchOnPlane):
                return placed
        identifier = getattr(self, '_selected_face_identifier', '') or ''
        if not identifier:
            return None
        placed = place_on_identifier(identifier, part)
        if isinstance(placed, SketchOnPlane):
            return placed
        if isinstance(placed, Refusal):
            return None
        return None

    def _tree_origin_plane_key(self) -> str:
        from kenforma.ui.sketch_plane_command import pick_key_for_plane

        tree = getattr(self._viewport, '_feature_tree_widget', None)
        widget = getattr(tree, '_tree', None)
        if widget is None:
            return ''
        item = widget.currentItem()
        if item is None:
            return ''
        try:
            from PyQt6.QtCore import Qt
            data = item.data(0, Qt.ItemDataRole.UserRole)
        except (AttributeError, RuntimeError, TypeError):
            return ''
        if not data or data[0] != 'plane':
            return ''
        return pick_key_for_plane(data[1])

    def _on_origin_plane_selected(self, key: str) -> None:
        self._selected_datum_key = key or ''
        if key:
            self._selected_face_identifier = ''

    def _on_sketch_datum_hovered(self, key: str) -> None:
        if not self._sketch_plane_pick_active() or not key:
            return
        session = self._sketch_plane_session()
        self._sketch_plane_took = False
        session.offer_pick(key)

    def _on_sketch_datum_picked(self, key: str) -> None:
        if getattr(self, '_new_part_picking', False):
            from kenforma.ui.picking import FacePick

            instance = getattr(self, '_selected_instance_name', '') or ''
            self._on_new_part_host_pick(FacePick(
                instance_name=instance,
                face_identifier=str(key or ''),
            ))
            return
        if self._sketch_plane_pick_active():
            self._click_sketch_plane(key)
            return
        if getattr(self, '_sketch_on_plane', None) is not None \
                and self._sketch_on_plane.active:
            self._open_toolbar_plane(key)

    def _on_sketch_plane_missed(self) -> None:
        """A click met no face and no drawn origin quad."""
        from kenforma.ui.sketch_plane_command import MISSED_PLANE

        picking = self._sketch_plane_pick_active()
        toolbar = (getattr(self, '_sketch_on_plane', None) is not None
                   and self._sketch_on_plane.active)
        if not picking and not toolbar:
            return
        self._statusbar.show_message(MISSED_PLANE)

    def _set_toolbar_plane_targets(self, on: bool) -> None:
        """Show the origin quads while the toolbar Sketch button is on.

        The right-click session owns the same flag. This does not
        steal it. Off restores the visibility that pick turned on.
        """
        if self._sketch_plane_pick_active():
            return
        if on:
            part = getattr(self, '_last_part', None)
            if part is not None:
                self._reveal_origin_planes(part)
            setter = getattr(self._viewport, 'set_sketch_plane_picking', None)
            if callable(setter):
                setter(True)
            return
        self._leave_sketch_plane_chrome()

    def _open_toolbar_plane(self, key: str) -> None:
        """A ray hit on a drawn quad, after the toolbar Sketch button."""
        from kenforma.ui.picking import Refusal
        from kenforma.ui.sketch_on_plane import (
            SketchOnPlane, place_on_datum, place_on_standard,
        )
        from kenforma.ui.sketch_plane_command import origin_plane_key

        standard = origin_plane_key(key) or (
            key if key in ('xy', 'xz', 'yz') else '')
        if standard:
            placed = place_on_standard(standard)
        else:
            placed = place_on_datum(getattr(self, '_last_part', None), key)
        if isinstance(placed, Refusal):
            self._statusbar.show_error(str(placed))
            return
        if not isinstance(placed, SketchOnPlane):
            return
        before = self._editor.text()
        self._open_sketch_on(placed)
        if self._editor.text() == before or self._sketch_plane_pick_active():
            return
        setter = getattr(self._viewport, 'set_sketch_plane_picking', None)
        if callable(setter):
            setter(False)

    def _hover_sketch_plane_face(self, hud) -> None:
        from kenforma.ui.picking import FacePick
        from kenforma.ui.sketch_plane_command import (
            NOT_FLAT, PROMPT, solid_in_front,
        )

        identifier = getattr(hud, 'identifier', '') or ''
        if not identifier:
            result = getattr(self._viewport, '_last_pick_result', None)
            if solid_in_front(result) and not getattr(result, 'face', None):
                self._sketch_plane_took = False
                self._sketch_plane_session().offer_pick(result)
                return
            label = getattr(self._statusbar, '_msg_label', None)
            if label is not None and label.text() == NOT_FLAT:
                self._statusbar.show_message(PROMPT)
            return
        hit = FacePick(
            getattr(hud, 'instance_name', '') or '', identifier)
        self._sketch_plane_took = False
        self._sketch_plane_session().offer_pick(hit)
        if getattr(self, '_sketch_plane_pending', None) is None:
            self._clear_hover_face()

    def _click_sketch_plane(self, hit) -> None:
        """A click while picking. A refusal stays in the mode."""
        from kenforma.ui.sketch_plane_command import classify_hit

        if not self._sketch_plane_pick_active():
            return
        kind, _payload = classify_hit(hit, getattr(self, '_last_part', None))
        if kind == 'miss':
            from kenforma.ui.sketch_plane_command import MISSED_PLANE
            self._statusbar.show_message(MISSED_PLANE)
            return
        session = self._sketch_plane_session()
        self._sketch_plane_took = False
        session.offer_pick(hit)
        if self._sketch_plane_took and session.active:
            session.commit()

    def _preview_sketch_plane(self, placed) -> None:
        if placed is None:
            return
        if getattr(placed, 'kind', None) == 'plane':
            ident = str(getattr(placed, 'identifier', '') or '')
            key = ident.lower() if ident.lower() in ('xy', 'xz', 'yz') else ident
            setter = getattr(self._viewport, '_set_hovered_datum', None)
            if callable(setter):
                setter(key)
            self._clear_hover_face()
            return
        self._highlight_face(
            getattr(placed, 'instance_name', '') or '',
            getattr(placed, 'identifier', '') or '')

    def _clear_hover_face(self) -> None:
        gl = self._gl()
        if gl is None or not hasattr(gl, 'clear_hover_face'):
            return
        try:
            gl.clear_hover_face()
        except (AttributeError, RuntimeError, TypeError):
            pass

    def _reveal_origin_planes(self, part) -> None:
        from kenforma.ui.sketch_overlay import (
            plane_is_visible, set_plane_visible,
        )

        saved = []
        planes = []
        for attr in ('XY_plane', 'XZ_plane', 'YZ_plane'):
            plane = getattr(part, attr, None)
            if plane is not None:
                planes.append(plane)
        planes.extend(getattr(part, 'datum_planes', ()) or ())
        for plane in planes:
            saved.append((plane, plane_is_visible(plane)))
            set_plane_visible(plane, True)
        self._origin_planes_before = saved
        overlay = None
        ask = getattr(self._viewport, '_sketch_overlay', None)
        if callable(ask):
            overlay = ask()
        if overlay is not None and hasattr(overlay, 'update'):
            try:
                overlay.update()
            except (AttributeError, RuntimeError):
                pass
        tree = getattr(self._viewport, '_feature_tree_widget', None)
        rebuild = getattr(tree, '_rebuild_tree', None)
        if callable(rebuild):
            try:
                rebuild()
            except (AttributeError, RuntimeError):
                pass

    def _restore_origin_planes(self) -> None:
        saved = getattr(self, '_origin_planes_before', None)
        self._origin_planes_before = None
        if not saved:
            return
        from kenforma.ui.sketch_overlay import set_plane_visible

        if isinstance(saved, dict):
            part = getattr(self, '_last_part', None)
            if part is None:
                return
            for attr, visible in saved.items():
                plane = getattr(part, attr, None)
                if plane is not None:
                    set_plane_visible(plane, bool(visible))
            return
        for plane, visible in saved:
            if plane is not None:
                set_plane_visible(plane, bool(visible))

    def _leave_sketch_plane_chrome(self) -> None:
        setter = getattr(self._viewport, 'set_sketch_plane_picking', None)
        if callable(setter):
            setter(False)
        self._restore_origin_planes()

    def _cancel_sketch_plane_pick(self) -> bool:
        """Esc while picking. No source write. Previous status returns."""
        if not self._sketch_plane_pick_active():
            return False
        self._sketch_plane_session().cancel()
        return True

    def _restore_sketch_plane_pick(self) -> None:
        """Owner cancel. The session has already ended."""
        previous = getattr(self, '_sketch_plane_status_before', '')
        self._sketch_plane_pending = None
        self._sketch_plane_took = False
        self._leave_sketch_plane_chrome()
        self._statusbar.show_message(previous)

    def _open_sketch_on(self, placed) -> None:
        """Write an empty sketch on ``placed`` and sit the overlay on it."""
        from kenforma.ui.picking import Refusal
        from kenforma.ui.sketch_emit import open_sketch
        from kenforma.ui.sketch_plane_command import stable_placed

        if placed is None:
            return
        placed = stable_placed(getattr(self, '_last_part', None), placed)
        edit = open_sketch(self._editor.text(), placed)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        from kenforma.ui.sketch_plane_command import text_change_span
        span = text_change_span(self._editor.text(), edit.text)
        if span is not None:
            start, end, expected, replacement = span
            refusal = self._apply_replace_spans(
                [(start, end, expected, replacement)],
                label='Sketch on plane',
                source_undo=self._feature_source_undo(),
            )
            if refusal:
                self._statusbar.show_error(refusal)
                return
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._dirty = True
        self._update_title()
        # load_part clears the overlay, so the run goes first and the
        # sitting frame is put back on the part that just rebuilt.
        self._run_now_after_sketch_edit()
        self._apply_sketch_plane(placed)
        self._statusbar.show_message(edit.summary)

    def _refresh_section_actions(self) -> None:
        """Enable what can act, tick what is on.

        Returns early before the actions exist: a selection can be
        reported while the docks are still being built, which is before
        :meth:`_setup_section_actions` has run.
        """
        if getattr(self, '_section_clear_action', None) is None:
            return
        cutting = getattr(self._viewport, 'section_plane', None) is not None
        self._section_face_action.setEnabled(
            bool(getattr(self, '_selected_face_identifier', ''))
            and getattr(self, '_last_part', None) is not None)
        self._section_drag_action.setEnabled(cutting)
        self._section_drag_action.setChecked(
            bool(getattr(self._viewport, 'section_drag_mode', False)))
        self._section_flip_action.setEnabled(cutting)
        self._section_clear_action.setEnabled(cutting)
        from kenforma.ui.drawing_context import sync_part_enabled
        sync_part_enabled(self, (
            self._section_face_action,
            self._section_drag_action,
            self._section_flip_action,
            self._section_clear_action,
        ))

    def _part_bbox(self):
        """The scene on screen, in metres, or None.

        A part uses ``bbox_si``. An assembly unions every drawn
        instance's world AABB: the unposed box transformed by
        ``instance_world_transform`` (instance pose × part pose),
        skipping featureless parts. Reads ``_viewport._assembly``,
        which load / clear keep current — not a leftover run result.
        None for a failed run, an empty assembly, and a Part old
        enough not to have ``bbox_si`` — every one of which means the
        same thing to a section: place the plane at the origin and let
        the user drag it.
        """
        from kenforma.ui.gl.compiler import (
            instance_world_transform, part_is_featureless,
        )
        from kenforma.ui.safe_camera import world_aabb

        # Current scene only. ``_mate_result.assembly`` can outlive
        # File → New / Close; ``_viewport._assembly`` is cleared there.
        assembly = getattr(getattr(self, '_viewport', None),
                           '_assembly', None)
        instances = getattr(assembly, 'instances', None) or ()
        if instances:
            lo = hi = None
            for inst in instances:
                part = getattr(inst, 'part', None)
                if part is None or part_is_featureless(part):
                    continue
                unposed = getattr(part, '_unposed_bbox_si', None)
                try:
                    box = unposed() if callable(unposed) else part.bbox_si()
                except (AttributeError, RuntimeError, TypeError, ValueError):
                    continue
                try:
                    transform = instance_world_transform(inst)
                except (AttributeError, RuntimeError, TypeError, ValueError):
                    transform = getattr(inst, 'transform', None)
                world = world_aabb(box[0], box[1], transform)
                if world is None:
                    continue
                wlo, whi = world
                if lo is None:
                    lo = [float(v) for v in wlo]
                    hi = [float(v) for v in whi]
                else:
                    lo = [min(a, b) for a, b in zip(lo, wlo)]
                    hi = [max(a, b) for a, b in zip(hi, whi)]
            if lo is not None:
                return (tuple(lo), tuple(hi))

        part = getattr(self, '_last_part', None)
        if part is None:
            return None
        try:
            return part.bbox_si()
        except (AttributeError, RuntimeError, TypeError, ValueError):
            return None

    def _section_by_key(self, key: str) -> None:
        """One of the three orthogonal planes, through the part."""
        from kenforma.ui.section_plane import (
            eye_of, facing_camera, plane_for_key,
        )

        plane = plane_for_key(key, self._part_bbox())
        if plane is None:                              # pragma: no cover
            return
        camera = getattr(getattr(self._viewport, '_gl_widget', None),
                         '_camera', None)
        plane = facing_camera(plane, eye_of(camera))
        self._apply_section(plane)

    def _section_by_face(self, identifier: str = '') -> None:
        """A section along a named face.

        The face's own frame gives both the normal and a point on it, so
        the cut lands exactly on the face and opens what is behind it.
        A face the binder cannot predict — and a cylinder, which gives
        an axis rather than a plane — is refused with the reason, not
        with a plane guessed from an axis.

        ``identifier`` defaults to the Named faces panel's selection,
        which is where the View menu's entry gets it. U2 step 3 passes
        the face **under the cursor** instead — the design note calls
        this the one line the context menu needed, and it is this
        argument.
        """
        from kenforma.geometry.face_frame import named_face_frame
        from kenforma.geometry.registry import FaceNotActiveError
        from kenforma.ui.section_plane import plane_from_frame

        identifier = identifier or getattr(
            self, '_selected_face_identifier', '')
        part = getattr(self, '_last_part', None)
        if not identifier or part is None:
            self._statusbar.show_error(
                'Select a face in the Named faces panel first — a section '
                'through one needs the face to say which way it points.')
            return
        try:
            frame = named_face_frame(part, identifier)
        except (FaceNotActiveError, KeyError, ValueError) as exc:
            # A face a later feature consumed — split, removed, absorbed,
            # merged. The registry's own message names the feature that
            # took it, which is the useful half and the reason this is
            # reported rather than swallowed.
            self._statusbar.show_error(str(exc))
            return
        plane = plane_from_frame(frame, label=identifier)
        if plane is None:
            self._statusbar.show_error(
                f'{identifier} is not a flat face this can cut along. '
                f'Pick a planar face, or use one of the three standard '
                f'planes.')
            return
        self._apply_section(plane)

    def _apply_section(self, plane) -> None:
        """Hand a plane to the viewport and say what happened."""
        from kenforma.ui.section_plane import describe

        if not self._viewport.set_section_plane(plane):
            self._statusbar.show_error(
                'The 3D view cannot section right now — it has no OpenGL '
                'surface yet. Run the part (F5) and try again.')
            self._refresh_section_actions()
            return
        self._statusbar.show_message(describe(plane))
        self._refresh_section_actions()

    def _toggle_section_drag(self) -> None:
        """Turn the drag-the-cut gesture on or off, and say so."""
        on = not getattr(self._viewport, 'section_drag_mode', False)
        self._viewport.set_section_drag_mode(on)
        on = bool(getattr(self._viewport, 'section_drag_mode', False))
        self._statusbar.show_message(
            'Drag up and down to move the cut along its normal. Orbiting '
            'is off while this is on.' if on else
            'Orbiting again.' if self._viewport.section_plane is not None
            else 'Set a cutting plane first — View ▸ Section.')
        self._refresh_section_actions()

    def _flip_section(self) -> None:
        """Keep the other half."""
        plane = getattr(self._viewport, 'section_plane', None)
        if plane is None:
            return
        self._apply_section(plane.flipped())

    def _clear_section(self) -> None:
        from kenforma.ui.section_plane import describe

        if self._viewport.clear_section():
            self._statusbar.show_message(describe(None))
        self._refresh_section_actions()

    def _on_section_changed(self, plane) -> None:
        """The viewport moved or dropped the cut — usually a drag.

        The status line rather than a dialog, and no file write of any
        kind: this is the signal a section produces, and its whole
        output is one line of text and a picture.
        """
        from kenforma.ui.section_plane import describe

        self._statusbar.show_message(describe(plane))
        self._refresh_section_actions()

    # ── Named-face inspector ──────────────────────────────────────────────────

    def _setup_named_face_dock(self):
        """Create the "Named faces" dock on the right edge.

        Right-hand dock area, next to the 3D viewport and opposite the
        feature tree that lives on the viewport's left edge. Visible by
        default so authors discover the face ids without reading the
        source; the choice is remembered in QSettings, so once it is
        closed it stays closed.
        """
        from kenforma.ui.named_face_panel import NamedFacePanel

        self._named_face_panel = NamedFacePanel(self)
        self._named_face_panel.status_message.connect(
            self._statusbar.show_message)
        self._named_face_panel.error_message.connect(
            self._statusbar.show_error)
        # U1 item 2: Copy puts an id on the clipboard, Insert puts it in
        # the file. The panel cannot do the second — it does not hold the
        # editor — so it asks.
        self._named_face_panel.insert_requested.connect(
            self._insert_face_identifier)
        # U1 item 2's other half, now that the GPU seat's
        # set_highlight_face has landed (#230): selecting a row lights
        # that face up in 3D.
        self._named_face_panel.selection_changed.connect(
            self._highlight_selected_row)

        dock = QDockWidget('Named faces', self)
        dock.setObjectName('namedFacesDock')
        dock.setAllowedAreas(Qt.DockWidgetArea.LeftDockWidgetArea
                             | Qt.DockWidgetArea.RightDockWidgetArea)
        dock.setWidget(self._named_face_panel)
        self.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, dock)
        self._named_face_dock = dock

        visible = self._settings().value('namedFacesVisible', True)
        if isinstance(visible, str):
            visible = visible.lower() not in ('false', '0', '')
        dock.setVisible(bool(visible))

        # The dock's own toggle action keeps the View-menu checkmark in
        # sync with the dock's close button for free. Connected after the
        # initial setVisible so restoring the stored value is not itself
        # recorded as a user choice.
        self._named_faces_action = dock.toggleViewAction()
        self._named_faces_action.setText('Named &Faces')
        self._named_faces_action.setShortcut(CHORD_NAMED_FACES)
        self._named_faces_action.toggled.connect(
            self._remember_named_face_visibility)

    def _reload_named_faces(self, part) -> None:
        """Re-list the inspector from a Part that changed outside a run
        (undo / redo)."""
        panel = getattr(self, '_named_face_panel', None)
        if panel is not None:
            if part is None:
                panel.clear()
            else:
                panel.load_part(part)
        self._refresh_draft_analysis()

    def _remember_named_face_visibility(self, visible: bool) -> None:
        self._settings().setValue('namedFacesVisible', bool(visible))

    def _setup_feature_dag_dock(self):
        """Create the Feature DAG dock, tabbed with Named faces.

        Same right-hand dock area as the face inspector: both describe
        the Part on screen, and a second column next to the already-
        flat feature tree would just repeat the list. Hidden behind
        the Named faces tab by default; View ▸ Feature DAG raises it.
        """
        from kenforma.ui.feature_dag_panel import FeatureDagPanel

        self._feature_dag_panel = FeatureDagPanel(self)
        self._feature_dag_panel.feature_selected.connect(
            self._on_dag_feature_selected)

        dock = QDockWidget('Feature DAG', self)
        dock.setObjectName('featureDagDock')
        dock.setAllowedAreas(Qt.DockWidgetArea.LeftDockWidgetArea
                             | Qt.DockWidgetArea.RightDockWidgetArea)
        dock.setWidget(self._feature_dag_panel)
        self.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, dock)
        if getattr(self, '_named_face_dock', None) is not None:
            self.tabifyDockWidget(self._named_face_dock, dock)
            self._named_face_dock.raise_()
        self._feature_dag_dock = dock

        visible = self._settings().value('featureDagVisible', True)
        if isinstance(visible, str):
            visible = visible.lower() not in ('false', '0', '')
        dock.setVisible(bool(visible))

        self._feature_dag_action = dock.toggleViewAction()
        self._feature_dag_action.setText('Feature &DAG')
        self._feature_dag_action.setShortcut(CHORD_FEATURE_DAG)
        self._feature_dag_action.toggled.connect(
            self._remember_feature_dag_visibility)

    def _reload_feature_dag(self, part) -> None:
        """Re-draw the DAG from a Part that changed outside a run
        (undo / redo)."""
        panel = getattr(self, '_feature_dag_panel', None)
        if panel is None:
            return
        if part is None:
            panel.clear()
        else:
            panel.load_part(part)

    def _remember_feature_dag_visibility(self, visible: bool) -> None:
        self._settings().setValue('featureDagVisible', bool(visible))

    def _setup_jarvis_dock(self):
        """Create the JARVIS dock, tabbed with Named faces.

        Offline named-tool / look-loop hook. Hidden behind the Named
        faces tab by default; View ▸ JARVIS raises it. The panel runs
        against a sandbox Part — it does not mutate the viewport and
        it does not call a planner. See ``docs/jarvis-tool-loop-2026-09-13.md``
        §8.
        """
        from kenforma.ui.jarvis_panel import JarvisPanel

        self._jarvis_panel = JarvisPanel(self)
        self._jarvis_panel.status_message.connect(
            self._statusbar.show_message)

        dock = QDockWidget('JARVIS', self)
        dock.setObjectName('jarvisDock')
        dock.setAllowedAreas(Qt.DockWidgetArea.LeftDockWidgetArea
                             | Qt.DockWidgetArea.RightDockWidgetArea)
        dock.setWidget(self._jarvis_panel)
        self.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, dock)
        if getattr(self, '_named_face_dock', None) is not None:
            self.tabifyDockWidget(self._named_face_dock, dock)
            self._named_face_dock.raise_()
        self._jarvis_dock = dock

        visible = self._settings().value('jarvisPanelVisible', True)
        if isinstance(visible, str):
            visible = visible.lower() not in ('false', '0', '')
        dock.setVisible(bool(visible))

        self._jarvis_action = dock.toggleViewAction()
        self._jarvis_action.setText('&JARVIS')
        self._jarvis_action.setShortcut(CHORD_JARVIS)
        self._jarvis_action.toggled.connect(
            self._remember_jarvis_visibility)

    def _remember_jarvis_visibility(self, visible: bool) -> None:
        self._settings().setValue('jarvisPanelVisible', bool(visible))

    def _setup_hour_path_dock(self):
        """Create the Hour path tour dock, tabbed with Named faces.

        Decision 4′ 0.1: the guided sample → sketch → extrude →
        boolean → drawing walk. Hidden behind the Named faces tab
        by default; Help → Hour path raises it and opens the sample.
        """
        from kenforma.ui.hour_path_panel import HourPathPanel

        self._hour_path_applied_boolean = False
        self._hour_path_drawing_binds_at_entry = True
        self._hour_path_panel = HourPathPanel(self)
        self._hour_path_panel.status_message.connect(
            self._statusbar.show_message)
        self._hour_path_panel.open_sample_requested.connect(
            self.open_hour_path_sample)
        self._hour_path_panel.open_drawing_requested.connect(
            self.open_hour_path_drawing)
        self._hour_path_panel.sketch_named_face_requested.connect(
            self._hour_path_sketch_named_face)
        self._hour_path_panel.extrude_requested.connect(
            self._hour_path_extrude)
        self._hour_path_panel.boolean_requested.connect(
            self._hour_path_boolean)
        self._hour_path_panel.finish_requested.connect(
            self._finish_hour_path)
        self.document_changed.connect(self._sync_hour_path_document)

        dock = QDockWidget('Hour path', self)
        dock.setObjectName('hourPathDock')
        dock.setAllowedAreas(Qt.DockWidgetArea.LeftDockWidgetArea
                             | Qt.DockWidgetArea.RightDockWidgetArea)
        dock.setWidget(self._hour_path_panel)
        self.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, dock)
        if getattr(self, '_named_face_dock', None) is not None:
            self.tabifyDockWidget(self._named_face_dock, dock)
            self._named_face_dock.raise_()
        self._hour_path_dock = dock

        from kenforma.ui.hour_path import (
            DONE_KEY, VISIBLE_KEY, coerce_setting_flag,
        )
        settings = self._settings()
        done = coerce_setting_flag(settings.value(DONE_KEY, False))
        visible = coerce_setting_flag(
            settings.value(VISIBLE_KEY, not done), default=not done)
        if done:
            visible = False
        dock.setVisible(bool(visible))

        self._hour_path_action = dock.toggleViewAction()
        self._hour_path_action.setText('&Hour path')
        self._hour_path_action.toggled.connect(
            self._remember_hour_path_visibility)

    def _pin_right_dock_size_policies(self) -> None:
        """Right docks keep their hint (~284). They do not eat leftover.

        After #3039 the 3D pane's minimum dropped from ~1031 to 480,
        so QMainWindow gave the extra ~200 px to the Hour path /
        Named faces stack (QA1 A1: 483 instead of 284). Maximum
        stops that; the central splitter is Expanding and takes it.
        """
        for name in (
            '_named_face_dock', '_feature_dag_dock', '_jarvis_dock',
            '_interference_dock', '_draft_analysis_dock',
            '_configuration_dock', '_explode_dock',
            '_pmi_dock', '_hour_path_dock', '_suggest_dock',
            '_drawing_check_dock', '_relations_dock',
        ):
            dock = getattr(self, name, None)
            if dock is None:
                continue
            dock.setSizePolicy(
                QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Expanding)
            inner = dock.widget()
            if inner is not None:
                inner.setSizePolicy(
                    QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Preferred)

    def _remember_hour_path_visibility(self, visible: bool) -> None:
        from kenforma.ui.hour_path import VISIBLE_KEY
        self._settings().setValue(VISIBLE_KEY, bool(visible))

    def _setup_interference_dock(self):
        """Create the Interference dock, tabbed with Named faces.

        Same right-hand dock area as the face inspector and the Feature
        DAG: an assembly finding belongs next to the other chrome that
        describes what is on screen, not in a second column. Hidden
        behind the Named faces tab by default; View ▸ Interference
        raises it. A run that finds pairs raises it too.
        """
        from kenforma.ui.interference_panel import InterferencePanel
        from kenforma.ui.clearance_panel import ClearancePanel, build_analysis_host
        from kenforma.ui.clearance_check import ClearanceChecker

        self._interference_panel = InterferencePanel(self)
        self._interference_panel.pair_selected.connect(
            self._on_clash_pair_selected)
        from kenforma.ui.interference_check import InterferenceChecker
        self._interference_checker = InterferenceChecker(
            self._interference_panel, parent=self)
        self._interference_checker.report_ready.connect(
            self._on_interference_report)
        self._interference_checker.job_finished.connect(
            lambda delivery: self._release_occ_job('interference', delivery))

        self._clearance_panel = ClearancePanel(self)
        self._clearance_panel.pair_selected.connect(
            self._on_clearance_pair_selected)
        self._clearance_checker = ClearanceChecker(
            self._clearance_panel, parent=self)
        self._clearance_checker.report_ready.connect(
            self._on_clearance_report)
        self._clearance_checker.job_finished.connect(
            lambda delivery: self._release_occ_job('clearance', delivery))

        host, mode, _stack = build_analysis_host(
            self._interference_panel, self._clearance_panel, parent=self)
        self._analysis_mode = mode
        mode.currentIndexChanged.connect(self._on_analysis_mode_changed)

        from kenforma.ui.clearance import DOCK_TITLE, OccWorkGate

        self._occ_work = OccWorkGate(on_error=self._on_occ_work_error)
        self._occ_jobs = {}
        self._clearance_from_pair_click = False

        dock = QDockWidget(DOCK_TITLE, self)
        dock.setObjectName('interferenceDock')
        dock.setAllowedAreas(Qt.DockWidgetArea.LeftDockWidgetArea
                             | Qt.DockWidgetArea.RightDockWidgetArea)
        dock.setWidget(host)
        self.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, dock)
        if getattr(self, '_named_face_dock', None) is not None:
            self.tabifyDockWidget(self._named_face_dock, dock)
            self._named_face_dock.raise_()
        self._interference_dock = dock

        visible = self._settings().value('interferenceVisible', True)
        if isinstance(visible, str):
            visible = visible.lower() not in ('false', '0', '')
        dock.setVisible(bool(visible))

        self._interference_action = dock.toggleViewAction()
        self._interference_action.setText('&Interference')
        self._interference_action.setShortcut(CHORD_INTERFERENCE)
        self._interference_action.toggled.connect(
            self._remember_interference_visibility)

    def _remember_interference_visibility(self, visible: bool) -> None:
        self._settings().setValue('interferenceVisible', bool(visible))

    def _setup_draft_analysis_dock(self):
        """Create the Draft analysis dock. Hidden until View ▸ Draft Analysis.

        Session-only: the overlay is not written to the part file and
        the dock visibility is not stored in QSettings. Unchecking
        (or closing the dock) restores ``compiler.draft_overlay`` to
        None.
        """
        from kenforma.ui.draft_analysis_panel import (
            ACTION_TOOLTIP, DraftAnalysisPanel,
        )

        self._draft_analysis_panel = DraftAnalysisPanel(self)
        self._draft_analysis_panel.settings_changed.connect(
            self._refresh_draft_analysis)
        self._draft_analysis_panel.pick_requested.connect(
            self._start_draft_analysis_pick)
        self._draft_analysis_panel.pick_cancelled.connect(
            self._cancel_draft_analysis_pick)

        dock = QDockWidget('Draft analysis', self)
        dock.setObjectName('draftAnalysisDock')
        dock.setAllowedAreas(Qt.DockWidgetArea.LeftDockWidgetArea
                             | Qt.DockWidgetArea.RightDockWidgetArea)
        dock.setWidget(self._draft_analysis_panel)
        self.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, dock)
        if getattr(self, '_named_face_dock', None) is not None:
            self.tabifyDockWidget(self._named_face_dock, dock)
            self._named_face_dock.raise_()
        dock.setVisible(False)
        self._draft_analysis_dock = dock

        action = QAction('&Draft Analysis', self)
        action.setCheckable(True)
        action.setChecked(False)
        action.setToolTip(ACTION_TOOLTIP)
        action.toggled.connect(self._toggle_draft_analysis)
        self._draft_analysis_action = action
        dock.visibilityChanged.connect(
            self._on_draft_analysis_dock_visibility)

    def _toggle_draft_analysis(self, on: bool) -> None:
        dock = getattr(self, '_draft_analysis_dock', None)
        if dock is None:
            return
        if on:
            dock.show()
            dock.raise_()
            self._refresh_draft_analysis()
            return
        self._clear_draft_analysis()
        if dock.isVisible():
            dock.hide()

    def _on_draft_analysis_dock_visibility(self, visible: bool) -> None:
        """Tab switch emits ``visibilityChanged(False)``; the dock is
        off only when it is hidden (``_dock_is_open``)."""
        del visible
        dock = getattr(self, '_draft_analysis_dock', None)
        on = self._dock_is_open(dock)
        action = getattr(self, '_draft_analysis_action', None)
        if action is not None and action.isChecked() != on:
            action.blockSignals(True)
            action.setChecked(on)
            action.blockSignals(False)
        if on:
            self._refresh_draft_analysis()
        else:
            self._clear_draft_analysis()

    def _start_draft_analysis_pick(self) -> None:
        """Arm pick mode, or cancel it on a second press."""
        from kenforma.ui.draft_analysis_panel import PICK_PROMPT

        if getattr(self, '_draft_analysis_picking', False):
            self._cancel_draft_analysis_pick()
            return
        self._draft_analysis_picking = True
        self._statusbar.show_message(PICK_PROMPT)

    def _cancel_draft_analysis_pick(self) -> bool:
        """Leave pick mode. True when a pick was armed."""
        from kenforma.ui.draft_analysis_panel import PICK_CANCELLED

        if not getattr(self, '_draft_analysis_picking', False):
            return False
        self._draft_analysis_picking = False
        self._statusbar.show_message(PICK_CANCELLED)
        return True

    def _on_draft_analysis_pick(self, payload) -> None:
        """A viewport click while draft-analysis pick is armed.

        PyQt6 aborts on an uncaught exception in a slot, so every
        refusal stays inside this method. An invalid pick keeps the
        previous overlay and stays in pick mode.
        """
        from kenforma.geometry.registry import FaceNotActiveError
        from kenforma.ui.draft_analysis_panel import (
            NEED_PART, PULL_FROM_FACE_MSG, log_refusal,
        )
        from kenforma.ui.picking import Refusal, as_face_pick

        try:
            pick = as_face_pick(payload)
            if isinstance(pick, Refusal):
                log_refusal(pick)
                self._statusbar.show_error(str(pick))
                return
            part = getattr(self, '_last_part', None)
            panel = getattr(self, '_draft_analysis_panel', None)
            if part is None or panel is None:
                log_refusal(NEED_PART)
                self._statusbar.show_error(NEED_PART)
                return
            try:
                panel.apply_picked_face(part, pick.face_identifier)
            except (TypeError, ValueError, FaceNotActiveError) as exc:
                log_refusal(exc)
                self._statusbar.show_error(str(exc))
                return
            self._draft_analysis_picking = False
            self._refresh_draft_analysis()
            self._statusbar.show_message(
                PULL_FROM_FACE_MSG.format(identifier=pick.face_identifier))
        except (TypeError, ValueError, FaceNotActiveError) as exc:
            log_refusal(exc)
            self._statusbar.show_error(str(exc))

    def _refresh_draft_analysis(self) -> None:
        """Re-run analysis and arm the overlay when the toggle is on.

        ``Part.draft_analysis`` raises ``TypeError`` / ``ValueError``
        on bad input. This slot must not let those escape — PyQt6
        aborts the process. Fail closed: show the error and clear
        the overlay. A picked face is re-read so a rebuild cannot
        freeze the pull vector.
        """
        from kenforma.analysis.clearance import AnalysisUnavailableError
        from kenforma.geometry.registry import FaceNotActiveError
        from kenforma.ui.draft_analysis_panel import log_refusal

        action = getattr(self, '_draft_analysis_action', None)
        if action is None or not action.isChecked():
            return
        panel = getattr(self, '_draft_analysis_panel', None)
        if panel is None:
            return
        part = getattr(self, '_last_part', None)
        if part is None:
            self._disarm_draft_overlay()
            return
        try:
            panel.sync_pull_from_part(part)
            analyze = getattr(panel, 'analyze', None)
            if callable(analyze):
                report = analyze(part)
            else:
                report = part.draft_analysis(pull=panel.pull, angle=panel.angle)
            panel.set_report(report)
            self._viewport.set_draft_overlay(report)
        except (TypeError, ValueError, FaceNotActiveError,
                AnalysisUnavailableError) as exc:
            log_refusal(exc)
            self._statusbar.show_error(str(exc))
            self._disarm_draft_overlay()

    def _disarm_draft_overlay(self) -> None:
        """Clear the legend and the compiler overlay. Pick stays as-is."""
        panel = getattr(self, '_draft_analysis_panel', None)
        if panel is not None:
            panel.clear()
        self._viewport.set_draft_overlay(None)

    def _clear_draft_analysis(self) -> None:
        """Disarm the overlay and empty the legend. Fail-closed."""
        self._draft_analysis_picking = False
        self._disarm_draft_overlay()

    def _setup_configuration_dock(self):
        """Create the Configuration manager dock, tabbed with Named faces.

        Same right-hand dock area as Interference and the face
        inspector: the live ``configuration_table`` belongs next to
        the other chrome that describes what is on screen. Hidden
        by default; View ▸ Configurations shows and raises it.
        """
        from kenforma.ui.configuration_panel import ConfigurationPanel

        self._configuration_panel = ConfigurationPanel(self)
        editor = getattr(self, '_editor', None)
        if editor is not None:
            self._configuration_panel.bind_source(editor.text)
        self._configuration_panel.bind_apply(
            self._apply_configuration_source)
        self._configuration_panel.activated.connect(
            self._on_configuration_changed)
        self._configuration_panel.added.connect(
            self._on_configuration_added)
        self._configuration_panel.status_message.connect(
            self._statusbar.show_message)

        dock = QDockWidget('Configurations', self)
        dock.setObjectName('configurationDock')
        dock.setAllowedAreas(Qt.DockWidgetArea.LeftDockWidgetArea
                             | Qt.DockWidgetArea.RightDockWidgetArea)
        dock.setWidget(self._configuration_panel)
        self.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, dock)
        if getattr(self, '_named_face_dock', None) is not None:
            self.tabifyDockWidget(self._named_face_dock, dock)
            self._named_face_dock.raise_()
        self._configuration_dock = dock

        visible = self._settings().value('configurationsVisible', False)
        if isinstance(visible, str):
            visible = visible.lower() not in ('false', '0', '')
        dock.setVisible(bool(visible))

        # Checkable show-and-raise: View ▸ Configurations raises the
        # dock when it is not the front tab, and hides it only when
        # it already is.
        self._configuration_action = QAction('&Configurations', self)
        self._configuration_action.setCheckable(True)
        self._configuration_action.setChecked(bool(visible))
        self._configuration_action.triggered.connect(
            self._show_configurations_dock)
        dock.visibilityChanged.connect(
            self._on_configuration_dock_visibility)

    def _remember_configuration_visibility(self, visible: bool) -> None:
        self._settings().setValue('configurationsVisible', bool(visible))

    def _configuration_tab_is_front(self) -> bool:
        """True when Configurations is the current tab (or the only pane)."""
        from PyQt6.QtWidgets import QTabBar
        dock = getattr(self, '_configuration_dock', None)
        if dock is None or dock.isHidden():
            return False
        title = dock.windowTitle()
        for bar in self.findChildren(QTabBar):
            for i in range(bar.count()):
                if bar.tabText(i) == title:
                    return bar.currentIndex() == i
        return bool(dock.isVisible())

    def _show_configurations_dock(self, checked=None) -> None:
        """View ▸ Configurations: raise if not front; hide only if front."""
        dock = getattr(self, '_configuration_dock', None)
        if dock is None:
            return
        if checked is False and self._configuration_tab_is_front():
            dock.hide()
            self._remember_configuration_visibility(False)
            return
        dock.show()
        dock.raise_()
        action = getattr(self, '_configuration_action', None)
        if action is not None and not action.isChecked():
            action.blockSignals(True)
            action.setChecked(True)
            action.blockSignals(False)
        self._remember_configuration_visibility(True)

    def _on_configuration_dock_visibility(self, visible: bool) -> None:
        action = getattr(self, '_configuration_action', None)
        if action is not None and action.isChecked() != bool(visible):
            action.blockSignals(True)
            action.setChecked(bool(visible))
            action.blockSignals(False)
        self._remember_configuration_visibility(bool(visible))

    def _apply_configuration_source(self, edit) -> bool:
        """Evaluate the proposed source, then one editor undo, then run."""
        before = self._editor.text()
        after = getattr(edit, 'text', None)
        if not isinstance(after, str):
            return False
        if after == before:
            return True

        def _refuse(shown: str) -> bool:
            panel = getattr(self, '_configuration_panel', None)
            if panel is not None:
                show = getattr(panel, '_show_caption', None)
                if callable(show):
                    show(shown)
            return False

        from kenforma.ui.runner import run_editor_buffer
        file_path = getattr(self, '_file_path', None)
        result = run_editor_buffer(
            after,
            file_path=None if file_path is None else str(file_path),
            should_cancel=self._make_cancel_callback(),
            _warm_document_id=getattr(self, '_warm_document_id', None),
        )
        if not result.success:
            errors = list(result.errors or ())
            return _refuse(errors[0] if errors else (
                'The configuration change did not run.'))
        label = getattr(edit, 'summary', '') or 'Configuration'
        if not self._replace_feature_source(after, label=label):
            shown = getattr(self, '_last_source_replace_error', None) or (
                'Could not write the configuration into the file.')
            return _refuse(shown)
        self._dirty = True
        self._update_title()
        self._run_now_after_edit()
        rebuilt = getattr(self, '_mate_result', None)
        if rebuilt is not None and not getattr(rebuilt, 'success', False):
            errors = list(getattr(rebuilt, 'errors', None) or ())
            return _refuse(errors[0] if errors else (
                'The configuration change did not run.'))
        return True

    def _on_configuration_changed(self, name: str) -> None:
        """A dock switch. Status is the panel's ``status_message``.

        A source apply already ran; only an in-memory fallback
        (no editor write) still needs a viewport rebuild.
        """
        panel = getattr(self, '_configuration_panel', None)
        if panel is not None:
            select = getattr(panel, 'select_row', None)
            if callable(select):
                select(name)
        if panel is not None and getattr(panel, 'uses_source_apply', False):
            return
        self._refresh_configuration_viewport()

    def _on_configuration_added(self, name: str) -> None:
        """Add… copied the active row. Select the new name."""
        panel = getattr(self, '_configuration_panel', None)
        if panel is not None:
            select = getattr(panel, 'select_row', None)
            if callable(select):
                select(name)
        self._refresh_undo_redo_actions()

    def _refresh_configuration_viewport(self) -> None:
        """Re-upload after a configuration switch. Camera stays put."""
        panel = getattr(self, '_configuration_panel', None)
        target = getattr(panel, 'target', None) if panel is not None else None
        assembly = getattr(self._viewport, '_assembly', None)
        if assembly is not None:
            self._reload_program_part(target)
        elif target is not None:
            self._last_part = target
            self._reload_program_part(target)
        self._reload_named_faces(getattr(self, '_last_part', None))
        self._reload_feature_dag(getattr(self, '_last_part', None))
        self._refresh_undo_redo_actions()

    def _update_configurations(self, result) -> None:
        """Fill or keep the Configuration dock from a RunResult.

        A failed run greys the last good list instead of clearing it.
        """
        panel = getattr(self, '_configuration_panel', None)
        if panel is None:
            return
        if not getattr(result, 'success', False):
            mark = getattr(panel, 'mark_last_good', None)
            if callable(mark):
                mark()
            else:
                panel.clear()
            return
        assembly = getattr(result, 'assembly', None)
        part = getattr(result, 'part', None)
        if assembly is not None:
            panel.load(assembly)
        elif part is not None:
            panel.load(part)
        else:
            panel.clear()

    def _reload_configurations(self, target=None) -> None:
        """Re-list after undo / redo, or from the run on screen."""
        panel = getattr(self, '_configuration_panel', None)
        if panel is None:
            return
        if target is None:
            viewport = getattr(self, '_viewport', None)
            target = (
                getattr(viewport, '_assembly', None)
                if viewport is not None else None)
            if target is None:
                target = getattr(self, '_last_part', None)
        if target is None:
            panel.clear()
        else:
            panel.load(target)

    def _setup_explode_dock(self):
        """Create the Exploded Views dock, tabbed with Named faces.

        Same right-hand dock area as Configurations: the live
        ``assembly.explode_views`` list belongs next to the other
        chrome that describes what is on screen. Hidden by default;
        View ▸ Exploded Views shows and raises it. Apply / clear /
        animate do not write the source. Auto Explode… inserts
        ``auto_explode`` after the last explode_view / mate line.
        """
        from kenforma.ui.explode_panel import ExplodePanel, PART_ONLY_TOOLTIP

        self._explode_panel = ExplodePanel(self)
        editor = getattr(self, '_editor', None)
        if editor is not None:
            self._explode_panel.bind_source(editor.text)
        self._explode_panel.bind_apply(self._apply_explode_source)
        self._explode_panel.bind_chrome(self._chrome_undo_stack())
        self._explode_panel.status_message.connect(
            self._statusbar.show_message)
        self._explode_panel.applied.connect(
            lambda _name: self._refresh_undo_redo_actions())
        self._explode_panel.cleared.connect(
            self._refresh_undo_redo_actions)

        dock = QDockWidget('Exploded Views', self)
        dock.setObjectName('explodeDock')
        dock.setAllowedAreas(Qt.DockWidgetArea.LeftDockWidgetArea
                             | Qt.DockWidgetArea.RightDockWidgetArea)
        dock.setWidget(self._explode_panel)
        self.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, dock)
        if getattr(self, '_named_face_dock', None) is not None:
            self.tabifyDockWidget(self._named_face_dock, dock)
            self._named_face_dock.raise_()
        self._explode_dock = dock

        visible = self._settings().value('explodedViewsVisible', False)
        if isinstance(visible, str):
            visible = visible.lower() not in ('false', '0', '')
        dock.setVisible(bool(visible))

        self._explode_action = QAction('&Exploded Views', self)
        self._explode_action.setCheckable(True)
        self._explode_action.setChecked(bool(visible))
        self._explode_action.triggered.connect(self._show_explode_dock)
        dock.visibilityChanged.connect(self._on_explode_dock_visibility)
        self._explode_part_only_tooltip = PART_ONLY_TOOLTIP

    def _explode_tab_is_front(self) -> bool:
        """True when Exploded Views is the current tab (or the only pane)."""
        from PyQt6.QtWidgets import QTabBar
        dock = getattr(self, '_explode_dock', None)
        if dock is None or dock.isHidden():
            return False
        title = dock.windowTitle()
        for bar in self.findChildren(QTabBar):
            for i in range(bar.count()):
                if bar.tabText(i) == title:
                    return bar.currentIndex() == i
        return bool(dock.isVisible())

    def _show_explode_dock(self, checked=None) -> None:
        """View ▸ Exploded Views: raise if not front; hide only if front."""
        dock = getattr(self, '_explode_dock', None)
        if dock is None:
            return
        if checked is False and self._explode_tab_is_front():
            dock.hide()
            self._remember_explode_visibility(False)
            return
        dock.show()
        dock.raise_()
        action = getattr(self, '_explode_action', None)
        if action is not None and not action.isChecked():
            action.blockSignals(True)
            action.setChecked(True)
            action.blockSignals(False)
        self._remember_explode_visibility(True)

    def _on_explode_dock_visibility(self, visible: bool) -> None:
        action = getattr(self, '_explode_action', None)
        if action is not None and action.isChecked() != bool(visible):
            action.blockSignals(True)
            action.setChecked(bool(visible))
            action.blockSignals(False)
        self._remember_explode_visibility(bool(visible))

    def _remember_explode_visibility(self, visible: bool) -> None:
        self._settings().setValue('explodedViewsVisible', bool(visible))

    def _set_explode_dock_enabled(self, enabled: bool, *, tooltip: str) -> None:
        dock = getattr(self, '_explode_dock', None)
        if dock is None:
            return
        dock.setEnabled(bool(enabled))
        dock.setToolTip('' if enabled else tooltip)
        action = getattr(self, '_explode_action', None)
        if action is not None:
            action.setToolTip('' if enabled else tooltip)

    def _apply_explode_source(self, edit) -> bool:
        """Write Auto Explode… into the buffer. Chrome owns the undo step."""
        editor = getattr(self, '_editor', None)
        after = getattr(edit, 'text', None)
        if editor is None or not isinstance(after, str):
            return False
        before = editor.text()
        if after == before:
            return True
        from kenforma.ui.hole_emit import replacement_span
        span = replacement_span(before, after)
        if span is None:
            return True
        writer = getattr(editor, 'replace_spans', None)
        if not callable(writer):
            return False
        label = getattr(edit, 'summary', '') or 'Auto explode'
        message = writer([span], label=label)
        if message:
            self._last_source_replace_error = message
            self._statusbar.show_error(message)
            panel = getattr(self, '_explode_panel', None)
            show = getattr(panel, '_show_caption', None) if panel else None
            if callable(show):
                show(message)
            return False
        self._last_source_replace_error = None
        self._dirty = True
        self._update_title()
        self._refresh_undo_redo_actions()
        return True

    def _update_explode_views(self, result) -> None:
        """Fill or disable the Exploded Views dock from a RunResult."""
        panel = getattr(self, '_explode_panel', None)
        if panel is None:
            return
        from kenforma.ui.explode_panel import PART_ONLY_TOOLTIP
        if not getattr(result, 'success', False):
            return
        assembly = getattr(result, 'assembly', None)
        part = getattr(result, 'part', None)
        if assembly is not None:
            self._set_explode_dock_enabled(True, tooltip='')
            panel.load(assembly)
            return
        if part is not None:
            self._set_explode_dock_enabled(False, tooltip=PART_ONLY_TOOLTIP)
            panel.load_part(part)
            return
        self._set_explode_dock_enabled(True, tooltip='')
        panel.clear()

    def _reload_explode_views(self, target=None) -> None:
        """Re-list after undo / redo, or from the run on screen."""
        panel = getattr(self, '_explode_panel', None)
        if panel is None:
            return
        from kenforma.ui.explode_panel import PART_ONLY_TOOLTIP
        if target is None:
            viewport = getattr(self, '_viewport', None)
            target = (
                getattr(viewport, '_assembly', None)
                if viewport is not None else None)
            if target is None:
                target = getattr(self, '_last_part', None)
        if target is None:
            self._set_explode_dock_enabled(True, tooltip='')
            panel.clear()
            return
        if getattr(target, 'instances', None) is not None:
            self._set_explode_dock_enabled(True, tooltip='')
            panel.load(target)
            return
        self._set_explode_dock_enabled(False, tooltip=PART_ONLY_TOOLTIP)
        panel.load_part(target)

    def _setup_pmi_dock(self):
        """Create the PMI dock, tabbed with Named faces.

        First D7 product-UI slice: the same ``Part.tolerances`` table
        STEP 4e writes and ``Drawing.declared_tolerances`` already
        reads (#580), listed next to the other chrome that describes
        what is on screen. Hidden behind the Named faces tab by
        default; View ▸ PMI raises it. The 3D overlay is
        View ▸ Presentation PMI — this dock is still the inspector.
        """
        from kenforma.ui.pmi_panel import PmiPanel

        self._pmi_panel = PmiPanel(self)
        self._pmi_panel.status_message.connect(
            self._statusbar.show_message)
        self._pmi_panel.insert_requested.connect(self._insert_pmi_snippet)
        self._pmi_panel.selection_changed.connect(
            self._highlight_selected_row)

        dock = QDockWidget('PMI', self)
        dock.setObjectName('pmiDock')
        dock.setAllowedAreas(Qt.DockWidgetArea.LeftDockWidgetArea
                             | Qt.DockWidgetArea.RightDockWidgetArea)
        dock.setWidget(self._pmi_panel)
        self.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, dock)
        if getattr(self, '_named_face_dock', None) is not None:
            self.tabifyDockWidget(self._named_face_dock, dock)
            self._named_face_dock.raise_()
        self._pmi_dock = dock
        self._pmi_session_hidden = False

        visible = self._settings().value('pmiVisible', True)
        if isinstance(visible, str):
            visible = visible.lower() not in ('false', '0', '')
        dock.setVisible(bool(visible))

        self._pmi_action = dock.toggleViewAction()
        self._pmi_action.setText('&PMI')
        self._pmi_action.setShortcut(CHORD_PMI)
        self._pmi_action.toggled.connect(self._remember_pmi_visibility)

    def _remember_pmi_visibility(self, visible: bool) -> None:
        if getattr(self, '_pmi_session_hidden', False):
            return
        self._settings().setValue('pmiVisible', bool(visible))

    def set_pmi_session_hidden(self, hidden: bool) -> None:
        """Sketch-entry hide of View ▸ PMI (Ctrl+Shift+T). Does not write pmiVisible."""
        self._pmi_session_hidden = bool(hidden)
        dock = getattr(self, '_pmi_dock', None)
        if dock is None:
            return
        action = getattr(self, '_pmi_action', None)
        if action is not None:
            action.blockSignals(True)
        try:
            if hidden:
                dock.setVisible(False)
            else:
                stored = self._settings().value('pmiVisible', True)
                if isinstance(stored, str):
                    stored = stored.lower() not in ('false', '0', '')
                dock.setVisible(bool(stored))
        finally:
            if action is not None:
                action.blockSignals(False)

    def _insert_pmi_snippet(self, snippet: str) -> None:
        """Put a FeatureControlFrame.of call where the cursor is."""
        if not snippet:
            return
        self._editor.insert(snippet)
        self._editor.setFocus()
        self._statusbar.show_message(f'Inserted PMI snippet: {snippet}')

    def _update_pmi(self, result) -> None:
        """Refresh the PMI inspector from a RunResult.

        A ``.kendraw`` prefers the drawing — that consume already
        joins ``Part.tolerances`` to the sheet frames. A part run
        lists the declarations as coverage ``part``. A failed run
        or an assembly with neither a part nor a drawing clears.
        """
        panel = getattr(self, '_pmi_panel', None)
        if panel is None:
            return
        if not getattr(result, 'success', False):
            panel.clear()
            return
        drawing = getattr(result, 'drawing', None)
        part = getattr(result, 'part', None)
        if drawing is None and part is None:
            panel.clear()
            return
        panel.load(part=part, drawing=drawing)

    def _setup_presentation_action(self):
        """View ▸ Presentation PMI — first 3D viewer slice.

        Leaders + filled Y14.2 arrows + labels from
        ``PresentationPlacement``, including author ``.present_at``.
        Hidden with the same checkable action the inspector uses.
        Not a claim that D7 is done.
        """
        action = QAction('Presentation P&MI', self)
        action.setCheckable(True)
        action.setShortcut(CHORD_PRESENTATION)
        visible = self._settings().value('presentationVisible', True)
        if isinstance(visible, str):
            visible = visible.lower() not in ('false', '0', '')
        action.setChecked(bool(visible))
        action.toggled.connect(self._toggle_presentation)
        # QAction.toggled does not fire when setChecked is a no-op
        # (already True, the default). Persist here so the key exists
        # after setup — the PMI dock's remember-on-visible shape.
        self._remember_presentation_visibility(bool(visible))
        self._presentation_action = action
        setter = getattr(self._viewport, 'set_presentation_visible', None)
        if callable(setter):
            setter(bool(visible))

    def _remember_presentation_visibility(self, visible: bool) -> None:
        self._settings().setValue('presentationVisible', bool(visible))

    def _toggle_presentation(self, visible: bool) -> None:
        self._remember_presentation_visibility(visible)
        setter = getattr(self._viewport, 'set_presentation_visible', None)
        if callable(setter):
            setter(bool(visible))
        reader = getattr(self._viewport, 'presentation_callouts', None)
        n = len(reader() if callable(reader) else ())
        if visible:
            self._statusbar.show_message(
                f'Showing {n} presentation callout{"s" if n != 1 else ""} in 3D'
                if n else
                'Presentation PMI on — no derived callouts on this run')
        else:
            self._statusbar.show_message('Presentation PMI hidden')

    def _update_presentation(self, result) -> None:
        """Refresh 3D presentation callouts from a RunResult."""
        if not hasattr(self._viewport, 'set_presentation_from_run'):
            return
        if not getattr(result, 'success', False):
            self._viewport.set_presentation_callouts(())
            return
        self._viewport.set_presentation_from_run(
            part=getattr(result, 'part', None),
            drawing=getattr(result, 'drawing', None),
        )

    def _setup_axis_triad_action(self):
        """View ▸ Show Axis Triad. On by default, remembered in QSettings.

        No keyboard chord. The triad is the corner widget, not a
        world-origin marker.
        """
        from kenforma.ui.axis_triad import (
            AXIS_TRIAD_MENU_LABEL, AXIS_TRIAD_VISIBLE_KEY, coerce_visible,
        )

        action = QAction(AXIS_TRIAD_MENU_LABEL, self)
        action.setCheckable(True)
        action.setToolTip(
            'Show the red, green, and blue X Y Z triad beside the '
            'ViewCube. World up is +Y.')
        visible = coerce_visible(
            self._settings().value(AXIS_TRIAD_VISIBLE_KEY, True),
            default=True,
        )
        # Checked before the slot is connected, so opening the window
        # does not write QSettings. Only the toggle persists.
        action.setChecked(bool(visible))
        action.toggled.connect(self._toggle_axis_triad)
        self._axis_triad_action = action
        setter = getattr(self._viewport, 'set_axis_triad_visible', None)
        if callable(setter):
            setter(bool(visible))

    def _remember_axis_triad_visibility(self, visible: bool) -> None:
        from kenforma.ui.axis_triad import AXIS_TRIAD_VISIBLE_KEY

        settings = self._settings()
        settings.setValue(AXIS_TRIAD_VISIBLE_KEY, bool(visible))
        settings.sync()

    def _toggle_axis_triad(self, visible: bool) -> None:
        self._remember_axis_triad_visibility(bool(visible))
        setter = getattr(self._viewport, 'set_axis_triad_visible', None)
        if callable(setter):
            setter(bool(visible))

    def _setup_sketch_dimensions_action(self):
        """View ▸ Sketch Dimensions. Off by default; sitting still shows them."""
        from kenforma.ui.sketch_dimension import (
            SKETCH_DIMENSIONS_MENU_LABEL, SKETCH_DIMENSIONS_MENU_TOOLTIP,
            SKETCH_DIMENSIONS_VISIBLE_KEY,
        )
        from kenforma.ui.sketch_relations import coerce_visible

        action = QAction(SKETCH_DIMENSIONS_MENU_LABEL, self)
        action.setCheckable(True)
        action.setToolTip(SKETCH_DIMENSIONS_MENU_TOOLTIP)
        visible = coerce_visible(
            self._settings().value(SKETCH_DIMENSIONS_VISIBLE_KEY, False),
            default=False,
        )
        action.setChecked(bool(visible))
        action.toggled.connect(self._toggle_sketch_dimensions)
        self._sketch_dimensions_action = action
        setter = getattr(self._viewport, 'set_sketch_dimensions_visible', None)
        if callable(setter):
            setter(bool(visible))

    def _remember_sketch_dimensions_visibility(self, visible: bool) -> None:
        from kenforma.ui.sketch_dimension import SKETCH_DIMENSIONS_VISIBLE_KEY

        settings = self._settings()
        settings.setValue(SKETCH_DIMENSIONS_VISIBLE_KEY, bool(visible))
        settings.sync()

    def _toggle_sketch_dimensions(self, visible: bool) -> None:
        self._remember_sketch_dimensions_visibility(bool(visible))
        setter = getattr(self._viewport, 'set_sketch_dimensions_visible', None)
        if callable(setter):
            setter(bool(visible))

    def _setup_sketches_visibility_actions(self) -> None:
        """View ▸ Sketches. One checkable Show / Hide All (#3416 item 2)."""
        from kenforma.ui.sketch_normal_to import SKETCHES_MENU_LABEL

        action = QAction(SKETCHES_MENU_LABEL, self)
        action.setCheckable(True)
        action.setToolTip('Show unconsumed sketches in the viewport')
        action.setChecked(True)
        action.toggled.connect(self._toggle_sketches_visible)
        self._sketches_visible_action = action
        self._sketches_show_all_action = action
        self._sketches_hide_all_action = action

    def _toggle_sketches_visible(self, visible: bool) -> None:
        from kenforma.ui.sketch_normal_to import set_all_sketch_visibility

        set_all_sketch_visibility(self, bool(visible))

    def _show_all_sketches(self) -> None:
        from kenforma.ui.sketch_normal_to import set_all_sketch_visibility

        set_all_sketch_visibility(self, True)
        self._sync_sketches_visible_action()

    def _hide_all_sketches(self) -> None:
        from kenforma.ui.sketch_normal_to import set_all_sketch_visibility

        set_all_sketch_visibility(self, False)
        self._sync_sketches_visible_action()

    def _sync_sketches_visible_action(self) -> None:
        from kenforma.ui.sketch_normal_to import unconsumed_sketches_visible

        action = getattr(self, '_sketches_visible_action', None)
        if action is None:
            return
        shown = unconsumed_sketches_visible(self)
        action.blockSignals(True)
        action.setChecked(bool(shown))
        action.blockSignals(False)

    def _setup_sketch_relations_action(self):
        """View ▸ Sketch Relations. On by default, remembered in QSettings."""
        from kenforma.ui.sketch_relations import (
            SKETCH_RELATIONS_MENU_LABEL, SKETCH_RELATIONS_VISIBLE_KEY,
            coerce_visible,
        )

        action = QAction(SKETCH_RELATIONS_MENU_LABEL, self)
        action.setCheckable(True)
        action.setToolTip(
            'Show relation glyphs on the sketch you are editing')
        visible = coerce_visible(
            self._settings().value(SKETCH_RELATIONS_VISIBLE_KEY, True),
            default=True,
        )
        action.setChecked(bool(visible))
        action.toggled.connect(self._toggle_sketch_relations)
        self._sketch_relations_action = action
        setter = getattr(self._viewport, 'set_sketch_relations_visible', None)
        if callable(setter):
            setter(bool(visible))
        signal = getattr(self._viewport, 'sketchRelationSelected', None)
        if signal is not None:
            try:
                signal.connect(self._on_sketch_relation_selected)
            except (AttributeError, RuntimeError, TypeError):
                pass

    def _remember_sketch_relations_visibility(self, visible: bool) -> None:
        from kenforma.ui.sketch_relations import SKETCH_RELATIONS_VISIBLE_KEY

        settings = self._settings()
        settings.setValue(SKETCH_RELATIONS_VISIBLE_KEY, bool(visible))
        settings.sync()

    def _toggle_sketch_relations(self, visible: bool) -> None:
        self._remember_sketch_relations_visibility(bool(visible))
        setter = getattr(self._viewport, 'set_sketch_relations_visible', None)
        if callable(setter):
            setter(bool(visible))

    def _on_sketch_relation_selected(self, hit) -> None:
        """Code-first: a glyph click jumps to the constrain() line."""
        lineno = int(getattr(hit, 'lineno', 0) or 0)
        editor = getattr(self, '_editor', None)
        goto = getattr(editor, 'go_to_line', None)
        if lineno > 0 and callable(goto):
            goto(lineno)
        if getattr(self, '_relations_syncing', False):
            return
        if hit is None:
            from kenforma.ui.sketch_relations import selected_entity_names
            dock = getattr(self, '_relations_dock', None)
            try:
                open_dock = self._dock_is_open(dock)
            except (AttributeError, RuntimeError, TypeError):
                open_dock = False
            if open_dock and selected_entity_names(self._viewport):
                return
        self._select_relations_panel_row(hit)

    def _setup_relations_dock(self):
        """Sketch ▸ Display/Delete Relations. Hidden until a sketch sits."""
        from kenforma.ui.primary_icons import icon_for
        from kenforma.ui.sketch_relation_panel import SketchRelationsPanel
        from kenforma.ui.sketch_relations import (
            ADD_RELATIONS_AUTOMATICALLY_LABEL, DISPLAY_DELETE_RELATIONS_LABEL,
            PANEL_TITLE, TIP_ADD_RELATIONS_AUTOMATICALLY,
        )
        from kenforma.ui.sketch_repair import (
            REPAIR_SKETCH_LABEL, TIP_REPAIR_SKETCH,
        )

        self._relations_syncing = False
        self._relations_panel = SketchRelationsPanel(self)
        self._relations_panel.row_hovered.connect(
            self._on_relations_panel_hover)
        self._relations_panel.entity_hovered.connect(
            self._on_relations_entity_hover)
        self._relations_panel.selection_changed.connect(
            self._on_relations_panel_selection)
        self._relations_panel.delete_requested.connect(
            self._delete_panel_relations)
        self._relations_panel.delete_all_requested.connect(
            self._delete_all_panel_relations)
        self._relations_panel.suppress_requested.connect(
            self._suppress_panel_relations)
        self._relations_panel.replace_requested.connect(
            self._replace_panel_relation)
        viewport = getattr(self, '_viewport', None)
        if viewport is not None:
            viewport._relations_findings_callback = (
                self._on_relations_findings_chrome)
        dock = QDockWidget(PANEL_TITLE, self)
        dock.setObjectName('relationsDock')
        dock.setAllowedAreas(Qt.DockWidgetArea.LeftDockWidgetArea
                             | Qt.DockWidgetArea.RightDockWidgetArea)
        dock.setWidget(self._relations_panel)
        self.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, dock)
        if getattr(self, '_named_face_dock', None) is not None:
            self.tabifyDockWidget(self._named_face_dock, dock)
        dock.setVisible(False)
        self._relations_dock = dock

        action = QAction(DISPLAY_DELETE_RELATIONS_LABEL, self)
        action.setIcon(icon_for('display_delete_relations'))
        action.setToolTip(DISPLAY_DELETE_RELATIONS_LABEL)
        action.setEnabled(False)
        action.triggered.connect(lambda: self._show_relations_panel())
        self._display_delete_relations_action = action

        add_auto = QAction(ADD_RELATIONS_AUTOMATICALLY_LABEL, self)
        add_auto.setIcon(icon_for('add_relations_automatically'))
        add_auto.setToolTip(TIP_ADD_RELATIONS_AUTOMATICALLY)
        add_auto.setEnabled(False)
        add_auto.triggered.connect(
            lambda: self._add_relations_automatically())
        self._add_relations_automatically_action = add_auto

        repair = QAction(REPAIR_SKETCH_LABEL, self)
        repair.setIcon(icon_for('repair_sketch'))
        repair.setToolTip(TIP_REPAIR_SKETCH)
        repair.setEnabled(False)
        repair.triggered.connect(lambda: self._repair_sketch())
        self._repair_sketch_action = repair

    def _ensure_relations_on_sketch_toolbar(self) -> None:
        action = getattr(self, '_display_delete_relations_action', None)
        tb = getattr(self, '_sketch_toolbar', None)
        if action is None or tb is None:
            return
        if action not in tb.actions():
            tb.addSeparator()
            tb.addAction(action)

    def _on_overlay_or_relation_selection_changed(self) -> None:
        self._refresh_sketch_entity_properties()
        self._refresh_relations_panel(keep_scope=True)

    def _relations_for_panel(self):
        from kenforma.ui.sketch_relations import (
            list_relations, unique_relations,
        )

        try:
            sketch = self._sitting_live_sketch()
        except (AttributeError, RuntimeError, TypeError):
            sketch = None
        source = ''
        editor = getattr(self, '_editor', None)
        if editor is not None:
            try:
                source = editor.text()
            except (AttributeError, RuntimeError, TypeError):
                source = ''
        placed = getattr(self._viewport, 'sketch_plane', None)
        if sketch is not None:
            return list_relations(
                sketch, self._relations_findings(sketch),
                source=source, placed=placed)
        overlay = None
        getter = getattr(self._viewport, '_sketch_overlay', None)
        if callable(getter):
            try:
                overlay = getter()
            except (AttributeError, RuntimeError, TypeError):
                overlay = None
        hits = getattr(overlay, 'relation_hits', ()) or ()
        from kenforma.ui.sketch_relation_edit import suppressed_relation_rows
        from kenforma.ui.sketch_relations import relation_source_key

        rows = list(unique_relations(hits)) + list(
            suppressed_relation_rows(source, placed, None))
        rows.sort(key=relation_source_key)
        return rows

    def _relations_findings(self, sketch):
        from kenforma.ui.sketch_relations import live_findings

        overlay = None
        getter = getattr(self._viewport, '_sketch_overlay', None)
        if callable(getter):
            try:
                overlay = getter()
            except (AttributeError, RuntimeError, TypeError):
                overlay = None
        lookup = getattr(overlay, '_sketch_dof_lookup', None)
        if not callable(lookup):
            return None
        try:
            session, report = lookup(sketch, suppressed=False)
        except (AttributeError, RuntimeError, TypeError, ValueError):
            return None
        return live_findings(session, report, sketch)

    def _sketch_status_overconstrained(self) -> bool:
        """True when the run or status bar still says the sketch is over-defined."""
        bar = getattr(self, '_statusbar', None)
        label = getattr(bar, '_msg_label', None)
        try:
            text = str(label.text() or '')
        except (AttributeError, RuntimeError, TypeError):
            text = ''
        lowered = text.lower()
        if 'overconstrained' in lowered or 'over-defined' in lowered:
            return True
        result = getattr(self, '_sketch_run', None)
        for warning in getattr(result, 'warnings', ()) or ():
            if 'overconstrained' in str(warning).lower():
                return True
        return False

    def _request_sitting_findings(self) -> None:
        """Arm a new K6 request after a SourceEdit or undo (issue 3464 S1)."""
        note = getattr(self._viewport, 'note_dof_remove', None)
        if callable(note):
            note()

    def _hold_deleted_status(self, summary: str) -> None:
        """Show a Deleted sentence and keep it over DOF for ~3 s."""
        from kenforma.ui.sketch_relations import PANEL_DELETED_HOLD_S

        self._statusbar.show_message(summary)
        self._statusbar.hold_message(
            over_warnings=True, over_dof_s=PANEL_DELETED_HOLD_S)

    def _apply_current_sketch_status(self) -> None:
        """Show the live DOF line after a relation edit. Never plain OK."""
        bar = getattr(self, '_statusbar', None)
        if bar is None:
            return
        holds = getattr(bar, 'holds_over_dof', None)
        if callable(holds) and holds():
            return
        if getattr(bar, '_hold_error', False):
            return
        try:
            current = str(bar._msg_label.text() or '')
        except (AttributeError, RuntimeError, TypeError):
            return
        if current.startswith('✗ '):
            return
        from kenforma.ui.sketch_relations import (
            holds_status_over_dof, sketch_status_after_relation_edit,
        )

        if holds_status_over_dof(current):
            return
        status = sketch_status_after_relation_edit(self)
        if status:
            bar.show_message(status)

    def _on_relations_findings_chrome(self) -> None:
        """Refresh the panel when live findings appear or go stale."""
        panel = getattr(self, '_relations_panel', None)
        if panel is None:
            return
        try:
            sketch = self._sitting_live_sketch()
        except (AttributeError, RuntimeError, TypeError):
            sketch = None
        findings = (
            self._relations_findings(sketch) if sketch is not None else None
        )
        prev = getattr(self, '_relations_findings_obj', _FINDINGS_UNSET)
        if prev is not _FINDINGS_UNSET and findings is prev:
            return
        self._relations_findings_obj = findings
        self._refresh_relations_panel(keep_scope=True)

    def _add_relations_automatically(self, *, chosen=None, preview=True) -> None:
        """Infer relations, preview, then write one undoable source edit.

        Proposals come from the current editor buffer, not the last-run
        sketch. Apply re-checks if the buffer changed during the preview.
        """
        from kenforma.ui.picking import Refusal
        from kenforma.ui.sketch_relations import (
            EMPTY_AUTO_RELATIONS, TIP_ADD_RELATIONS_NEED_SKETCH,
            apply_auto_relations, auto_relations_digest,
            live_sketch_from_source, propose_auto_relations,
        )

        placed = getattr(self._viewport, 'sketch_plane', None)
        if placed is None:
            self._statusbar.show_error(TIP_ADD_RELATIONS_NEED_SKETCH)
            return
        editor = getattr(self, '_editor', None)
        if editor is None:
            return
        try:
            source = editor.text()
        except (AttributeError, RuntimeError, TypeError):
            return
        digest = auto_relations_digest(source)
        try:
            fallback = self._sitting_live_sketch()
        except (AttributeError, RuntimeError, TypeError, ValueError):
            fallback = None
        sketch = live_sketch_from_source(source, placed, fallback=fallback)
        if isinstance(sketch, Refusal):
            self._statusbar.show_error(str(sketch))
            return
        if sketch is None:
            self._statusbar.show_error(TIP_ADD_RELATIONS_NEED_SKETCH)
            return
        if chosen is None:
            proposals = propose_auto_relations(sketch)
            if not proposals:
                self._statusbar.show_message(EMPTY_AUTO_RELATIONS)
                return
            if preview:
                from kenforma.ui.sketch_relation_panel import (
                    AddRelationsAutomaticallyDialog,
                )
                dialog = AddRelationsAutomaticallyDialog(proposals, self)
                if dialog.exec() != dialog.DialogCode.Accepted:
                    return
                chosen = dialog.checked_proposals()
            else:
                chosen = proposals
        chosen = tuple(chosen or ())
        if not chosen:
            self._statusbar.show_message(EMPTY_AUTO_RELATIONS)
            return
        try:
            source = editor.text()
        except (AttributeError, RuntimeError, TypeError):
            return
        edit = apply_auto_relations(
            source, placed, chosen, preview_digest=digest,
            fallback=fallback)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        summary = getattr(edit, 'summary', '') or 'Add relations'
        if getattr(edit, 'text', None) == source:
            self._statusbar.show_message(summary)
            return
        if not self._write_sketch_source_edit(edit, label=summary):
            return
        if getattr(edit, 'call_line', 0):
            goto = getattr(editor, 'go_to_line', None)
            if callable(goto):
                goto(edit.call_line)
        self._dirty = True
        self._update_title()
        self._hold_deleted_status(summary)
        self._refresh_overlay_lines()
        note = getattr(self._viewport, 'note_dof_constraint', None)
        if callable(note):
            note()
        request = getattr(self, '_request_sitting_findings', None)
        if callable(request):
            request()
        self._run_now_after_sketch_edit()
        self._apply_current_sketch_status()
        self._refresh_relations_panel(keep_scope=True)
        self._refresh_sketch_on_plane_actions()

    def _repair_sketch(self, *, preview=True) -> None:
        """List sketch defects, then write one undoable source edit."""
        from kenforma.ui.picking import Refusal
        from kenforma.ui.sketch_relations import live_sketch_from_source
        from kenforma.ui.sketch_repair import (
            EMPTY_REPAIR, TIP_REPAIR_NEED_SKETCH, apply_sketch_repair,
            list_repair_issues,
        )

        placed = getattr(self._viewport, 'sketch_plane', None)
        if placed is None:
            self._statusbar.show_error(TIP_REPAIR_NEED_SKETCH)
            return
        editor = getattr(self, '_editor', None)
        if editor is None:
            return
        try:
            source = editor.text()
        except (AttributeError, RuntimeError, TypeError):
            return
        try:
            fallback = self._sitting_live_sketch()
        except (AttributeError, RuntimeError, TypeError, ValueError):
            fallback = None
        sketch = live_sketch_from_source(source, placed, fallback=fallback)
        if isinstance(sketch, Refusal):
            self._statusbar.show_error(str(sketch))
            return
        if sketch is None:
            self._statusbar.show_error(TIP_REPAIR_NEED_SKETCH)
            return
        issues = list_repair_issues(sketch)
        if preview:
            from kenforma.ui.sketch_repair import RepairSketchDialog
            dialog = RepairSketchDialog(issues, self)
            if dialog.exec() != dialog.DialogCode.Accepted:
                return
        if not issues:
            self._statusbar.show_message(EMPTY_REPAIR)
            return
        try:
            source = editor.text()
        except (AttributeError, RuntimeError, TypeError):
            return
        edit = apply_sketch_repair(
            source, placed, issues, fallback=fallback)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        summary = getattr(edit, 'summary', '') or 'Repair sketch'
        if getattr(edit, 'text', None) == source:
            self._statusbar.show_message(summary)
            return
        if not self._write_sketch_source_edit(edit, label=summary):
            return
        if getattr(edit, 'call_line', 0):
            goto = getattr(editor, 'go_to_line', None)
            if callable(goto):
                goto(edit.call_line)
        self._dirty = True
        self._update_title()
        self._hold_deleted_status(summary)
        self._refresh_overlay_lines()
        note = getattr(self._viewport, 'note_dof_constraint', None)
        if callable(note):
            note()
        request = getattr(self, '_request_sitting_findings', None)
        if callable(request):
            request()
        self._run_now_after_sketch_edit()
        self._apply_current_sketch_status()
        self._refresh_relations_panel(keep_scope=True)
        self._refresh_sketch_on_plane_actions()

    def _show_relations_panel(self, hit=None) -> None:
        from kenforma.ui.sketch_relations import (
            default_scope, selected_entity_names,
        )

        if getattr(self._viewport, 'sketch_plane', None) is None:
            return
        dock = getattr(self, '_relations_dock', None)
        panel = getattr(self, '_relations_panel', None)
        if dock is None or panel is None:
            return
        names = selected_entity_names(self._viewport)
        if hit is not None and not names:
            names = frozenset(getattr(hit, 'entity_names', ()) or ())
        panel.set_scope(default_scope(names))
        dock.setVisible(True)
        dock.raise_()
        self._refresh_relations_panel(keep_scope=True, hit=hit)

    def _close_relations_panel(self) -> None:
        panel = getattr(self, '_relations_panel', None)
        if panel is not None:
            panel.clear()
        dock = getattr(self, '_relations_dock', None)
        if dock is not None:
            dock.setVisible(False)

    def _refresh_relations_panel(self, *, keep_scope=True, hit=None) -> None:
        from kenforma.ui.sketch_relations import (
            default_scope, selected_entity_names,
        )

        dock = getattr(self, '_relations_dock', None)
        panel = getattr(self, '_relations_panel', None)
        if dock is None or panel is None:
            return
        try:
            if not self._dock_is_open(dock):
                return
        except RuntimeError:
            return
        names = selected_entity_names(self._viewport)
        if not keep_scope:
            panel.set_scope(default_scope(names))
        stale = False
        overconstrained = False
        try:
            sketch = self._sitting_live_sketch()
        except (AttributeError, RuntimeError, TypeError):
            sketch = None
        if sketch is not None:
            stale = self._relations_findings(sketch) is None
            overconstrained = self._sketch_status_overconstrained()
        setter = getattr(panel, 'set_sketch_active', None)
        if callable(setter):
            setter(getattr(self._viewport, 'sketch_plane', None) is not None)
        panel.set_rows(
            self._relations_for_panel(),
            selected_names=names,
            findings_stale=stale,
            overconstrained=overconstrained,
        )
        target = hit
        if target is None:
            target = getattr(self._viewport, 'selected_relation', None)
        if target is not None:
            self._relations_syncing = True
            try:
                panel.select_relation(target)
            finally:
                self._relations_syncing = False
        self._sync_relations_replacement_pick(panel)

    def _sync_relations_replacement_pick(self, panel) -> None:
        """Canvas picks that are not on the selected row arm Replace."""
        from kenforma.ui.sketch_relations import selected_entity_names

        setter = getattr(panel, 'set_replacement_pick', None)
        if not callable(setter):
            return
        rows = panel.selected_rows() if panel is not None else ()
        names = set()
        if len(rows) == 1:
            names = set(getattr(rows[0], 'entity_names', ()) or ())
        fresh = [
            name for name in selected_entity_names(self._viewport)
            if name and name not in names]
        setter(fresh[0] if fresh else '')

    def _select_relations_panel_row(self, hit) -> None:
        dock = getattr(self, '_relations_dock', None)
        panel = getattr(self, '_relations_panel', None)
        if dock is None or panel is None:
            return
        try:
            if not self._dock_is_open(dock):
                return
        except RuntimeError:
            return
        self._relations_syncing = True
        try:
            panel.select_relation(hit)
        finally:
            self._relations_syncing = False

    def _on_relations_panel_hover(self, row) -> None:
        overlay = None
        getter = getattr(self._viewport, '_sketch_overlay', None)
        if callable(getter):
            try:
                overlay = getter()
            except (AttributeError, RuntimeError, TypeError):
                overlay = None
        setter = getattr(overlay, 'set_relation_hover', None)
        if callable(setter):
            setter(row)

    def _on_relations_entity_hover(self, name) -> None:
        overlay = None
        getter = getattr(self._viewport, '_sketch_overlay', None)
        if callable(getter):
            try:
                overlay = getter()
            except (AttributeError, RuntimeError, TypeError):
                overlay = None
        setter = getattr(overlay, 'set_relation_entity_hover', None)
        if callable(setter):
            setter(name)

    def _on_relations_panel_selection(self, rows) -> None:
        if getattr(self, '_relations_syncing', False):
            return
        self._relations_syncing = True
        try:
            hits = tuple(rows or ())
            setter = getattr(self._viewport, 'set_selected_relation', None)
            if callable(setter):
                setter(hits if hits else None)
            if hits:
                lineno = int(getattr(hits[0], 'lineno', 0) or 0)
                editor = getattr(self, '_editor', None)
                goto = getattr(editor, 'go_to_line', None)
                if lineno > 0 and callable(goto):
                    goto(lineno)
        finally:
            self._relations_syncing = False
        panel = getattr(self, '_relations_panel', None)
        if panel is not None:
            self._sync_relations_replacement_pick(panel)

    def _delete_all_panel_relations(self) -> None:
        """Delete all rows in the current filter view as one undo."""
        from kenforma.ui.sketch_relations import should_confirm_delete_all

        panel = getattr(self, '_relations_panel', None)
        rows = [
            row for row in (panel.visible_rows() if panel is not None else ())
            if not getattr(row, 'suppressed', False)
        ]
        kind = panel.type_kind() if panel is not None else ''
        status_fn = getattr(panel, 'status_kind', None)
        status = status_fn() if callable(status_fn) else ''
        if should_confirm_delete_all(len(rows), kind, status):
            if not self._confirm_delete_all_relations(len(rows)):
                return
        self._delete_panel_relations(rows)

    def _confirm_delete_all_relations(self, count: int) -> bool:
        from kenforma.ui.sketch_relations import (
            CONFIRM_DELETE_ALL_TITLE, confirm_delete_all_message,
        )

        answer = QMessageBox.question(
            self,
            CONFIRM_DELETE_ALL_TITLE,
            confirm_delete_all_message(count),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        return answer == QMessageBox.StandardButton.Yes

    def _delete_panel_relations(self, rows=None) -> None:
        """Panel Delete / Delete all: one undo, then re-solve.

        Reuses ``sketch_relation_delete.delete_relation`` and the
        chip's ``column`` / ``call_index``. Refused rows (loop,
        stale) are skipped and counted. Canvas chip Delete keeps
        ``Deleted Horizontal (L1)``.
        """
        from kenforma.ui.picking import Refusal
        from kenforma.ui.sketch_emit import SourceEdit
        from kenforma.ui.sketch_relation_delete import delete_relation
        from kenforma.ui.sketch_relations import panel_deleted_status

        panel = getattr(self, '_relations_panel', None)
        if rows is None:
            rows = panel.selected_rows() if panel is not None else ()
        rows = tuple(rows or ())
        placed = getattr(self._viewport, 'sketch_plane', None)
        if not rows or placed is None:
            return
        source = self._editor.text()
        current = source
        removed = 0
        skipped = 0
        last_refusal = None
        applied = []

        def _source_key(row):
            def _int(name, default):
                raw = getattr(row, name, default)
                if raw is None:
                    return default
                try:
                    return int(raw)
                except (TypeError, ValueError):
                    return default

            return (
                _int('lineno', 0),
                _int('column', -1),
                _int('arg_index', 0),
            )

        # Descending source order so a removed line / ';' call / arg
        # does not shift a later row's lineno, column, or arg_index.
        # Each call still goes through delete_relation (no second writer).
        for row in sorted(rows, key=_source_key, reverse=True):
            edit = delete_relation(current, placed, row)
            if isinstance(edit, Refusal):
                last_refusal = edit
                skipped += 1
                continue
            current = getattr(edit, 'text', current)
            removed += 1
            applied.append(row)
        if removed == 0:
            if last_refusal is not None:
                self._statusbar.show_error(str(last_refusal))
            return
        summary = panel_deleted_status(removed, skipped)
        first = min(applied, key=_source_key)
        edit = SourceEdit(
            text=current,
            call_line=int(getattr(first, 'lineno', 1) or 1),
            summary=summary,
            base=source,
        )
        if not self._write_sketch_source_edit(edit, label=summary):
            return
        self._dirty = True
        self._update_title()
        self._hold_deleted_status(summary)
        clearer = getattr(self._viewport, 'clear_relation_selection', None)
        if callable(clearer):
            clearer()
        self._refresh_overlay_lines()
        self._request_sitting_findings()
        self._run_now_after_sketch_edit()
        self._refresh_relations_panel(keep_scope=True)

    def _relations_refusal_status(self, refusal) -> None:
        """Show a Suppress / Replace refusal unless a real held error owns the bar."""
        from kenforma.ui.sketch_relations import PANEL_DELETED_HOLD_S

        bar = getattr(self, '_statusbar', None)
        if bar is None:
            return
        if getattr(bar, '_hold_error', False):
            return
        bar.show_message(str(refusal), error=True)
        bar.hold_message(over_warnings=True, over_dof_s=PANEL_DELETED_HOLD_S)

    def _apply_panel_relation_edits(self, rows, apply_one, *, label_fn):
        """Apply ``apply_one`` to each row as one undo, or refuse with no write."""
        from kenforma.ui.picking import Refusal
        from kenforma.ui.sketch_emit import SourceEdit
        from kenforma.ui.sketch_relations import PANEL_DELETED_HOLD_S

        try:
            panel = getattr(self, '_relations_panel', None)
            if rows is None:
                rows = panel.selected_rows() if panel is not None else ()
            rows = tuple(rows or ())
            placed = getattr(self._viewport, 'sketch_plane', None)
            if not rows or placed is None:
                return
            source = self._editor.text()
            current = source
            applied = []
            last_refusal = None

            def _source_key(row):
                def _int(name, default):
                    raw = getattr(row, name, default)
                    if raw is None:
                        return default
                    try:
                        return int(raw)
                    except (TypeError, ValueError):
                        return default

                return (
                    _int('lineno', 0),
                    _int('column', -1),
                    _int('arg_index', 0),
                )

            for row in sorted(rows, key=_source_key, reverse=True):
                edit = apply_one(current, placed, row)
                if isinstance(edit, Refusal):
                    last_refusal = edit
                    continue
                current = getattr(edit, 'text', current)
                applied.append((row, edit))
            if not applied:
                if last_refusal is not None:
                    self._relations_refusal_status(last_refusal)
                return
            summary = label_fn(applied)
            first = min((row for row, _edit in applied), key=_source_key)
            edit = SourceEdit(
                text=current,
                call_line=int(getattr(first, 'lineno', 1) or 1),
                summary=summary,
                base=source,
            )
            if not self._write_sketch_source_edit(edit, label=summary):
                return
            self._dirty = True
            self._update_title()
            self._statusbar.show_message(summary)
            self._statusbar.hold_message(
                over_warnings=True, over_dof_s=PANEL_DELETED_HOLD_S)
            self._refresh_overlay_lines()
            self._request_sitting_findings()
            self._run_now_after_sketch_edit()
            self._statusbar.show_message(summary)
            self._statusbar.hold_message(
                over_warnings=True, over_dof_s=PANEL_DELETED_HOLD_S)
            self._refresh_relations_panel(keep_scope=True)
        except Exception:
            return

    def _suppress_panel_relations(self, rows=None) -> None:
        """Panel Suppress: comment or uncomment, one undo, then re-solve."""
        try:
            from kenforma.ui.sketch_relation_edit import suppress_relations
            from kenforma.ui.sketch_relations import panel_suppress_status

            panel = getattr(self, '_relations_panel', None)
            if rows is None:
                rows = panel.selected_rows() if panel is not None else ()
            rows = tuple(rows or ())
            if not rows:
                return

            def _apply(current, placed, _row):
                return suppress_relations(current, placed, rows)

            def _label(applied):
                _row, edit = applied[0]
                summary = str(getattr(edit, 'summary', '') or '')
                return summary or panel_suppress_status(len(rows), 0)

            self._apply_panel_relation_edits(
                (rows[0],), _apply, label_fn=_label)
        except Exception:
            return

    def _replace_panel_relation(self) -> None:
        """Panel Replace: swap one operand of the selected row, one undo."""
        try:
            from kenforma.ui.picking import Refusal
            from kenforma.ui.sketch_relation_edit import (
                MSG_NO_REPLACEMENT, replace_relation,
            )
            from kenforma.ui.sketch_relations import (
                panel_replaced_status, selected_entity_names,
            )

            panel = getattr(self, '_relations_panel', None)
            rows = panel.selected_rows() if panel is not None else ()
            if len(rows) != 1:
                return
            row = rows[0]
            operand = ''
            getter = getattr(panel, 'selected_entity_name', None)
            if callable(getter):
                operand = getter() or ''
            if not operand:
                names = tuple(getattr(row, 'entity_names', ()) or ())
                operand = names[0] if names else ''
            picked = selected_entity_names(self._viewport)
            relation_names = set(getattr(row, 'entity_names', ()) or ())
            fresh = [
                name for name in picked if name and name not in relation_names]
            if not fresh:
                extra = ''
                getter = getattr(panel, 'replacement_pick', None)
                if callable(getter):
                    extra = getter() or ''
                if extra and extra not in relation_names:
                    fresh = [extra]
            if not fresh:
                self._relations_refusal_status(Refusal(MSG_NO_REPLACEMENT))
                return
            new_name = fresh[0]

            def _apply(current, placed, target):
                return replace_relation(
                    current, placed, target, new_name, operand_name=operand)

            def _label(applied):
                _row, edit = applied[0]
                summary = getattr(edit, 'summary', '') or ''
                if summary.startswith('Replaced '):
                    return panel_replaced_status(operand, new_name)
                return summary or panel_replaced_status(operand, new_name)

            self._apply_panel_relation_edits(
                (row,), _apply, label_fn=_label)
        except Exception:
            return

    def _setup_mate_distance_action(self):
        """View ▸ Mate distances — gap line + label on the 3D overlay.

        #658 already rewrites a named ``mate_distance`` by dragging.
        This is the picture of that gap. Hidden with the same checkable
        action presentation PMI uses. Not a triad.
        """
        action = QAction('Mate &distances', self)
        action.setCheckable(True)
        action.setShortcut(CHORD_MATE_DISTANCE)
        visible = self._settings().value('mateDistanceVisible', True)
        if isinstance(visible, str):
            visible = visible.lower() not in ('false', '0', '')
        action.setChecked(bool(visible))
        action.toggled.connect(self._toggle_mate_distance)
        self._remember_mate_distance_visibility(bool(visible))
        self._mate_distance_action = action
        setter = getattr(self._viewport, 'set_mate_distance_visible', None)
        if callable(setter):
            setter(bool(visible))

    def _remember_mate_distance_visibility(self, visible: bool) -> None:
        self._settings().setValue('mateDistanceVisible', bool(visible))

    def _toggle_mate_distance(self, visible: bool) -> None:
        self._remember_mate_distance_visibility(visible)
        setter = getattr(self._viewport, 'set_mate_distance_visible', None)
        if callable(setter):
            setter(bool(visible))
        reader = getattr(self._viewport, 'mate_distance_marks', None)
        n = len(reader() if callable(reader) else ())
        if visible:
            self._statusbar.show_message(
                f'Showing {n} mate-distance gap{"s" if n != 1 else ""} in 3D'
                if n else
                'Mate distances on — no distance mates on this run')
        else:
            self._statusbar.show_message('Mate distances hidden')

    def _update_mate_distance(self, result) -> None:
        """Refresh mate-distance marks from a RunResult."""
        setter = getattr(self._viewport, 'set_mate_distance_from_assembly', None)
        if not callable(setter):
            return
        if not getattr(result, 'success', False):
            setter(None)
            return
        setter(
            getattr(result, 'assembly', None),
            selected_name=self._selected_mate_name,
        )

    def _refresh_mate_distance_overlay(self) -> None:
        """Re-emphasise the selected mate without a new run."""
        setter = getattr(self._viewport, 'set_mate_distance_from_assembly', None)
        if not callable(setter):
            return
        assembly = getattr(self._mate_result, 'assembly', None)
        setter(assembly, selected_name=self._selected_mate_name)

    def _mate_distance_status(self, mate) -> str:
        """One-line status for the selected distance mate."""
        from kenforma.ui.mate_overlay import length_unit_name, mark_from_mate

        assembly = getattr(self._mate_result, 'assembly', None)
        mark = mark_from_mate(
            mate, unit=length_unit_name(assembly), selected=True)
        if mark is None:
            return 'distance mate'
        faces = ' — '.join(p for p in (mark.face_a, mark.face_b) if p)
        if faces:
            return f'{mark.label} between {faces}'
        return mark.label

    def _feature_tree_is_scrubbing(self) -> bool:
        """True during a yellow-bar drag or a history-strip scrub."""
        tree = getattr(getattr(self, '_viewport', None),
                       '_feature_tree_widget', None)
        if tree is None:
            return False
        if getattr(tree, 'is_timeline_scrubbing', False):
            return True
        return bool(getattr(tree, 'is_rollback_dragging', False))

    def _bind_interference_gestures(self) -> None:
        """Hear drag-start and drag-end once the feature tree exists."""
        tree = getattr(getattr(self, '_viewport', None),
                       '_feature_tree_widget', None)
        if tree is None or tree is self._interference_gesture_tree:
            return
        self._interference_gesture_tree = tree
        started = getattr(tree, 'rollback_gesture_started', None)
        finished = getattr(tree, 'rollback_gesture_finished', None)
        if started is not None:
            started.connect(self._on_rollback_scrub_started)
        if finished is not None:
            finished.connect(self._on_rollback_gesture_finished)

    def _schedule_interference(self, assembly, *, announce: bool) -> None:
        """Ask the pool after the assembly is already on screen.

        The panel says "verifying" until a full pass for this document
        revision lands. A rollback drag does not ask on every rebuild.
        The check runs once, after the gesture, and a scrub cancels
        whatever was in flight. Edit and re-run cancel the same way:
        workers are killed, the queue is drained, and a stale revision
        is not delivered.
        """
        self._bind_interference_gestures()
        checker = getattr(self, '_interference_checker', None)
        if checker is None or assembly is None:
            return
        if self._feature_tree_is_scrubbing():
            self._interference_deferred = True
            self._interference_announce = bool(announce)
            panel = getattr(self, '_interference_panel', None)
            mark = getattr(panel, 'mark_stale', None)
            if callable(mark):
                mark()
            return
        self._interference_deferred = False
        source = ''
        editor = getattr(self, '_editor', None)
        if editor is not None:
            source = editor.text()
        classification = self._clash_classification(assembly, source)
        path = getattr(self, '_file_path', None)
        file_path = None if path is None else str(path)
        def _start():
            rev = checker.schedule(
                assembly,
                announce=bool(announce),
                source=source,
                classification=classification,
                file_path=file_path,
                build_s=getattr(self, '_interference_build_s', None),
            )
            self._remember_occ_job('interference', rev)

        gate = getattr(self, '_occ_work', None)
        if gate is None:
            _start()
        else:
            gate.request('interference', _start)
        self._schedule_clearance(assembly, announce=bool(announce))

    def _clash_classification(self, assembly, source: str):
        from kenforma.runner import (
            Classification, detect_classification, most_restrictive,
        )

        level = detect_classification(source or '')
        extra = getattr(assembly, 'classification_level', None)
        if extra is not None:
            try:
                level = most_restrictive(level, extra)
            except (TypeError, ValueError):
                level = extra if extra is not None else level
        if level is None:
            level = Classification.UNCONTROLLED
        return level

    def _flush_deferred_interference(self) -> None:
        """One check, after a rollback drag, if the rebuild deferred it."""
        if not self._interference_deferred:
            return
        if self._feature_tree_is_scrubbing():
            return
        if self._run_in_progress:
            return
        assembly = getattr(self._viewport, '_assembly', None)
        self._schedule_interference(
            assembly, announce=self._interference_announce)

    def _on_rollback_scrub_started(self) -> None:
        """A bar drag or a strip scrub began.

        A click that never moves still cancels a running check. That
        cancel owes a re-check of the document on screen. A finished
        report is not cancelled: the gesture marks it stale and a
        no-move release puts the same report back.
        """
        checker = getattr(self, '_interference_checker', None)
        panel = getattr(self, '_interference_panel', None)
        running = checker is not None and bool(getattr(checker, 'is_running', False))
        report = getattr(panel, 'report', None) if panel is not None else None
        fresh = (
            report is not None
            and panel is not None
            and not panel.is_stale
            and not panel.is_checking
            and not running
        )
        self._interference_restore = None
        if running and checker is not None:
            self._interference_announce = bool(getattr(checker, 'announce', False))
            self._interference_deferred = True
            checker.invalidate()
        elif fresh:
            self._interference_deferred = False
            self._interference_restore = report
        elif report is not None:
            self._interference_deferred = True
            if checker is not None:
                self._interference_announce = bool(
                    getattr(checker, 'announce', False))
        else:
            self._interference_deferred = False
            if checker is not None:
                checker.invalidate()
        mark = getattr(panel, 'mark_stale', None)
        if callable(mark):
            mark()

    def _on_rollback_gesture_finished(self) -> None:
        """Mouse-up. Re-check, or put the finished report back.

        A rebuild that is still inside ``_run`` flushes itself. A
        no-move click has no rebuild, so this is the only place the
        owed check starts.
        """
        if self._run_in_progress:
            return
        if self._feature_tree_is_scrubbing():
            return
        restore = self._interference_restore
        self._interference_restore = None
        if restore is not None and not self._interference_deferred:
            self._restore_finished_interference(restore)
            return
        self._flush_deferred_interference()

    def _restore_finished_interference(self, report) -> None:
        """The gesture did not change the document. The report is current."""
        self._update_interference(report, has_assembly=True)
        apply = getattr(getattr(self, '_viewport', None),
                        'apply_clash_report', None)
        if callable(apply):
            apply(report)

    def _invalidate_interference(self) -> None:
        """Cancel an in-flight check. Leave the panel rows where they are.

        The checker's revision bumps and the pool kills workers that
        are still inside OCC. A delivery already queued names the old
        revision and is dropped. A settle that was still owed is
        dropped with the job: a flush posted before this cancel must
        not start a replacement.
        """
        self._interference_deferred = False
        self._interference_restore = None
        checker = getattr(self, '_interference_checker', None)
        if checker is not None:
            checker.invalidate(notify=True)

    def _drop_interference(self) -> None:
        """Cancel an in-flight check and clear the panel.

        File → New, Close, and Open. A delivery already queued names
        the old revision and does not refill the list, so a new
        document cannot show the previous report and a late pool
        result for a closed document is dropped.
        """
        gate = getattr(self, '_occ_work', None)
        if gate is not None:
            gate.drop_pending('interference')
            gate.drop_pending('clearance')
        self._invalidate_interference()
        panel = getattr(self, '_interference_panel', None)
        if panel is not None:
            panel.clear()
        checker = getattr(self, '_clearance_checker', None)
        if checker is not None:
            checker.invalidate()
        clearance = getattr(self, '_clearance_panel', None)
        if clearance is not None:
            clearance.clear()

    def _drop_configurations(self) -> None:
        """File → New, Close, Open: empty the Configuration dock."""
        panel = getattr(self, '_configuration_panel', None)
        if panel is not None:
            panel.clear()

    def _shutdown_interference(self) -> None:
        """Quit path. Kill a live pool and return. Do not wait for OCC."""
        self._drop_interference()
        checker = getattr(self, '_interference_checker', None)
        if checker is not None:
            checker.shutdown()
        clearance = getattr(self, '_clearance_checker', None)
        if clearance is not None:
            clearance.shutdown()

    def _on_interference_report(self, delivery) -> None:
        """Paint one delivery, if it still belongs to this document."""
        checker = getattr(self, '_interference_checker', None)
        if checker is None or delivery.revision != checker.revision:
            return
        assembly = getattr(self._viewport, '_assembly', None)
        if assembly is None or id(assembly) != delivery.assembly_id:
            return
        panel = getattr(self, '_interference_panel', None)
        if delivery.partial:
            if getattr(delivery, 'hits_changed', True):
                show = getattr(panel, 'show_partial', None)
                if callable(show):
                    show(
                        delivery.report, delivery.revision,
                        done=getattr(delivery, 'done', None),
                        total=getattr(delivery, 'total', None),
                    )
                self._apply_interference_marks(delivery.report)
            else:
                prog = getattr(panel, 'show_pair_progress', None)
                if callable(prog):
                    prog(
                        getattr(delivery, 'done', 0),
                        getattr(delivery, 'total', 0),
                    )
        else:
            self._update_interference(delivery.report, has_assembly=True)
            self._apply_interference_marks(delivery.report)
        if delivery.announce and not delivery.partial:
            self._announce_interference(delivery.report)

    def _apply_interference_marks(self, report) -> None:
        """Paint clash marks. Skip a progress tick that found no new hit."""
        apply = getattr(self._viewport, 'apply_clash_report', None)
        if callable(apply):
            apply(report)

    def _update_interference(self, report, *, has_assembly: bool) -> None:
        """Fill or clear the Interference dock from a clash report.

        A part run has no pairs. An assembly always gets the report
        the run just asked for — including the empty one, and including
        the unavailable one — so the panel cannot stay stale from the
        previous file.
        """
        panel = getattr(self, '_interference_panel', None)
        if panel is None:
            return
        if not has_assembly:
            panel.clear()
            self._update_clearance(None, has_assembly=False)
            return
        panel.load_report(report, has_assembly=True)
        if report is not None and (report.has_pairs or report.unavailable):
            dock = getattr(self, '_interference_dock', None)
            if dock is not None and self._dock_is_open(dock):
                dock.raise_()

    def _announce_interference(self, report) -> None:
        """Status-bar sentence after a successful assembly run.

        Quiet when the query ran and found nothing — the solve line
        already said the run succeeded. A finding, or a missing
        kernel, replaces that line so the user is not told "OK" while
        two solids share volume.
        """
        from kenforma.ui.interference import clash_notice

        message = clash_notice(report)
        if message:
            self._statusbar.show_message(message)

    def _on_clash_pair_selected(self, a: str, b: str) -> None:
        """A dock click — highlight those two instances in 3D."""
        self._select_analysis_pair(a, b, f'Interference: {a} ∩ {b}')

    def _on_clearance_pair_selected(self, a: str, b: str) -> None:
        from kenforma.ui.clearance import STATUS_PAIR
        self._select_analysis_pair(a, b, STATUS_PAIR.format(a=a, b=b))

    def _select_analysis_pair(self, a: str, b: str, message: str) -> None:
        self._clearance_from_pair_click = True
        self.selection.clear()
        self._clear_highlight()
        self.instance_selection.replace_all((a, b))
        self._selected_instance_name = b or a or ''
        self._push_multi_tint()
        self._statusbar.show_message(message)

    def _clearance_should_run(self) -> bool:
        from kenforma.ui.clearance import should_run_clearance

        mode = getattr(self, '_analysis_mode', None)
        dock = getattr(self, '_interference_dock', None)
        if mode is None or dock is None:
            return False
        return should_run_clearance(
            dock_visible=self._dock_is_open(dock),
            mode=str(mode.currentData() or ''),
        )

    def _schedule_clearance(self, assembly, *, announce: bool) -> None:
        from kenforma.ui.clearance import analysis_scope

        checker = getattr(self, '_clearance_checker', None)
        if checker is None or assembly is None:
            return
        if not self._clearance_should_run():
            return
        panel = getattr(self, '_clearance_panel', None)
        if self._feature_tree_is_scrubbing():
            mark = getattr(panel, 'mark_stale', None)
            if callable(mark):
                mark()
            return
        units = getattr(assembly, 'units', None) or getattr(assembly, '_units', None)
        selected = analysis_scope(
            tuple(self.instance_selection),
            from_pair_click=bool(
                getattr(self, '_clearance_from_pair_click', False)),
        )
        self._clearance_from_pair_click = False

        def _start():
            rev = checker.schedule(
                assembly, announce=bool(announce),
                selected=selected, units=units,
            )
            self._remember_occ_job('clearance', rev)

        gate = getattr(self, '_occ_work', None)
        if gate is None:
            _start()
        else:
            gate.request('clearance', _start)

    def _on_analysis_mode_changed(self, index: int) -> None:
        from kenforma.ui.clearance import MODE_CLEARANCE
        mode = getattr(self, '_analysis_mode', None)
        if mode is None or mode.itemData(int(index)) != MODE_CLEARANCE:
            return
        assembly = getattr(getattr(self, '_viewport', None), '_assembly', None)
        if assembly is not None:
            self._schedule_clearance(assembly, announce=False)

    def _on_occ_work_error(self, message: str) -> None:
        bar = getattr(self, '_statusbar', None)
        show = getattr(bar, 'show_message', None)
        if callable(show) and message:
            show(message)

    def _remember_occ_job(self, name: str, revision) -> None:
        gate = getattr(self, '_occ_work', None)
        jobs = getattr(self, '_occ_jobs', None)
        if gate is None or jobs is None or gate.job is None:
            return
        jobs[name] = (gate.job, int(revision))

    def _release_occ_job(self, name: str, delivery) -> None:
        if delivery is None or getattr(delivery, 'partial', False):
            return
        jobs = getattr(self, '_occ_jobs', None)
        if not jobs:
            return
        job = jobs.get(name)
        if job is None:
            return
        token, revision = job
        if int(delivery.revision) != int(revision):
            return
        jobs.pop(name, None)
        gate = getattr(self, '_occ_work', None)
        if gate is not None:
            gate.release(name, token)

    def _on_clearance_report(self, delivery) -> None:
        checker = getattr(self, '_clearance_checker', None)
        if checker is None or delivery.revision != checker.revision:
            return
        assembly = getattr(self._viewport, '_assembly', None)
        if assembly is None or id(assembly) != delivery.assembly_id:
            return
        if delivery.announce and delivery.report is not None:
            from kenforma.ui.clearance import clearance_notice
            message = clearance_notice(delivery.report)
            if message:
                self._statusbar.show_message(message)

    def _update_clearance(self, report, *, has_assembly: bool) -> None:
        panel = getattr(self, '_clearance_panel', None)
        if panel is None:
            return
        if not has_assembly:
            panel.clear()
            return
        panel.load_report(report, has_assembly=True)

    def _update_feature_dag(self, result) -> None:
        """Refresh the DAG from a RunResult.

        Same fill/clear rule as the Named faces inspector: a successful
        part run has one feature graph; an assembly or a failed run
        does not.
        """
        panel = getattr(self, '_feature_dag_panel', None)
        if panel is None:
            return
        part = getattr(result, 'part', None)
        if (getattr(result, 'assembly', None) is not None
                or not getattr(result, 'success', False)
                or part is None):
            panel.clear()
        else:
            panel.load_part(part)

    def _sync_feature_dag_selection(self, name: str) -> None:
        """A tree / viewport click — highlight the same node here."""
        panel = getattr(self, '_feature_dag_panel', None)
        if panel is None:
            return
        panel.select_feature(name)

    def _on_dag_feature_selected(self, name: str) -> None:
        """A DAG click — the same selection the feature tree already
        announces, plus the matching tree row when the tree exists."""
        self._on_feature_selected(name)
        tree = getattr(self._viewport, '_feature_tree_widget', None)
        if tree is not None:
            tree.select_feature(name)

    def _install_theme_menu(self, view_menu) -> None:
        """View ▸ Appearance ▸ Theme — Palette A default, B in QSettings."""
        from kenforma.ui.qt_alive import add_owned_menu
        from kenforma.ui.theme import (
            PALETTE_A, PALETTE_A_LABEL, PALETTE_B, PALETTE_B_LABEL,
            THEME_SETTING, current_theme, resolve_theme,
        )

        menu = add_owned_menu(view_menu, '&Theme', self)
        group = QActionGroup(self)
        group.setExclusive(True)
        stored = self._settings().value(THEME_SETTING, None)
        current = (resolve_theme(stored)
                   if stored is not None else current_theme())
        self._theme_actions = {}
        for palette, label in (
            (PALETTE_A, PALETTE_A_LABEL),
            (PALETTE_B, PALETTE_B_LABEL),
        ):
            action = QAction(label, self)
            action.setCheckable(True)
            action.setChecked(palette.name == current.name)
            action.triggered.connect(
                lambda _checked=False, name=palette.name: self._on_theme_chosen(name))
            group.addAction(action)
            menu.addAction(action)
            self._theme_actions[palette.name] = action
        self._theme_group = group

    def _on_theme_chosen(self, name: str) -> None:
        from kenforma.ui.theme import set_current_theme
        set_current_theme(name, settings=self._settings())

    def _pick_selection_tint(self) -> None:
        """View ▸ Appearance ▸ Selection Tint… — persist the face fill."""
        self._pick_emphasis_tint('selected_face', 'Selection Tint')

    def _pick_highlight_tint(self) -> None:
        """View ▸ Appearance ▸ Highlight Tint… — persist the hover fill."""
        self._pick_emphasis_tint('hover_face', 'Highlight Tint')

    def _pick_part_tint(self) -> None:
        """View ▸ Appearance ▸ Part Tint… — persist the whole-part fill."""
        self._pick_emphasis_tint('selected_part', 'Part Tint')

    def _pick_emphasis_tint(self, name: str, title: str) -> None:
        """One QColorDialog, then the same store the GL widget reads."""
        from PyQt6.QtWidgets import QColorDialog

        from kenforma.ui.emphasis import (
            apply_emphasis_settings, emphasis_rgb, qcolor_to_rgb,
            rgb_to_qcolor, store_emphasis_color,
        )

        current = emphasis_rgb(self._settings(), name)
        color = QColorDialog.getColor(rgb_to_qcolor(current), self, title)
        if not color.isValid():
            return
        store_emphasis_color(self._settings(), name, qcolor_to_rgb(color))
        gl = getattr(self._viewport, '_gl_widget', None)
        if gl is not None:
            apply_emphasis_settings(gl, self._settings())

    def _update_named_faces(self, result) -> None:
        """Refresh the inspector from a RunResult.

        Populated from ``result.part`` on a successful part run; cleared
        on an assembly result or a failed run, because neither has a
        single Part whose face registry the list could describe.
        """
        panel = getattr(self, '_named_face_panel', None)
        if panel is not None:
            part = getattr(result, 'part', None)
            if (getattr(result, 'assembly', None) is not None
                    or not getattr(result, 'success', False)
                    or part is None):
                panel.clear()
            else:
                panel.load_part(part)
        self._refresh_draft_analysis()

    # ── Suggest dimensions (Phase D4 deliverable) ─────────────────────────────

    def _setup_drawing_dock(self):
        """Create the "Suggest dimensions" dock, tabbed with Named faces.

        Both are reference panels for the file in the editor, so they
        share the right-hand dock area as tabs rather than each taking a
        slice of the viewport. Hidden by default: it only applies to
        .kendraw files, and Drawing → Suggest dimensions raises it.
        """
        from kenforma.ui.suggest_dimensions_panel import SuggestDimensionsPanel

        self._suggest_panel = SuggestDimensionsPanel(self)
        self._suggest_panel.insert_requested.connect(self._insert_suggestion)
        self._suggest_panel.rerun_requested.connect(self._rerun_suggestions)
        self._suggest_panel.status_message.connect(self._statusbar.show_message)
        self._suggest_panel.error_message.connect(self._on_suggest_error)

        dock = QDockWidget('Suggest dimensions', self)
        dock.setObjectName('suggestDimensionsDock')
        dock.setAllowedAreas(Qt.DockWidgetArea.LeftDockWidgetArea
                             | Qt.DockWidgetArea.RightDockWidgetArea)
        dock.setWidget(self._suggest_panel)
        self.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, dock)
        if getattr(self, '_named_face_dock', None) is not None:
            self.tabifyDockWidget(self._named_face_dock, dock)
        dock.setVisible(False)
        self._suggest_dock = dock

        self._suggest_view_action = dock.toggleViewAction()
        self._suggest_view_action.setText('Suggest &Dimensions Panel')

        self._suggest_action = QAction('&Suggest dimensions…', self)
        self._suggest_action.setShortcut(CHORD_SUGGEST)
        self._suggest_action.setToolTip(
            'Run the auto-dim pipeline on this .kendraw and list the '
            'dimension snippets it suggests'
        )
        self._suggest_action.triggered.connect(self._suggest_dimensions)

        # Draw on the primary toolbar is this same object — populated
        # after the menu is built, so the enabled state cannot drift.

        self.document_changed.connect(self._update_drawing_target)
        self._update_drawing_target(self._active_path())

    def _update_drawing_target(self, path=None) -> None:
        """Point the panel at the current document and enable or disable
        the Suggest action. Only ``.kendraw`` files can be auto-dimensioned."""
        panel = getattr(self, '_suggest_panel', None)
        if panel is None:
            return
        target = path if path is not None else self._file_path
        panel.set_kendraw_path(target)
        is_drawing = panel.kendraw_path is not None
        for name in ('_export_svg_action', '_export_pdf_action',
                     '_export_dxf2013_action', '_export_dwg_converter_action'):
            export_action = getattr(self, name, None)
            if export_action is None:
                continue
            export_action.setEnabled(is_drawing)
            if not is_drawing:
                export_action.setToolTip(
                    'Open a .kendraw drawing to export a sheet')
            elif name == '_export_dwg_converter_action':
                export_action.setToolTip(
                    'Via LibreDWG (dxf2dwg)')
            else:
                export_action.setToolTip('Render this drawing to a file')
        action = getattr(self, '_suggest_action', None)
        if action is not None:
            action.setEnabled(is_drawing)
            action.setToolTip(
                'Run the auto-dim pipeline on this .kendraw and list the '
                'dimension snippets it suggests'
                if is_drawing else
                'Open a .kendraw drawing to suggest dimensions'
            )
        from kenforma.ui.drawing_check_panel import update_check_drawing_enabled
        from kenforma.ui.drawing_context import (
            apply_command_context,
            refresh_drawing_configuration_combo,
        )
        update_check_drawing_enabled(self)
        apply_command_context(self)
        refresh_drawing_configuration_combo(self)
        self._refresh_insert_actions()

    def _suggest_dimensions(self) -> None:
        """Drawing → Suggest dimensions. Raise the dock and start a run."""
        panel = getattr(self, '_suggest_panel', None)
        if panel is None:
            return
        if panel.kendraw_path is None:
            self._statusbar.show_error(
                'Suggest dimensions works on .kendraw drawings — open one first.'
            )
            return
        dock = getattr(self, '_suggest_dock', None)
        if dock is not None:
            dock.setVisible(True)
            dock.raise_()
        panel.run()

    def _on_suggest_error(self, message: str) -> None:
        """Auto-dim failures and gate refusals: status bar plus the error
        panel, never a modal dialog."""
        self._statusbar.show_error(message)
        self._error_panel.show_error(message)
        self._shader_error_active = False

    def _apply_drawing_configuration(self, name) -> bool:
        """Rewrite ``load_part(..., configuration=)`` as one undo step.

        ``name is None`` is ``(active)``: the keyword is removed. A
        refused rewrite leaves the buffer, the combo, and the preview
        unchanged.
        """
        from kenforma.ui.configuration_panel import configuration_rows
        from kenforma.ui.drawing_configuration import apply_configuration
        from kenforma.ui.drawing_context import refresh_drawing_configuration_combo
        from kenforma.ui.drawing_preview_controller import (
            drawing_configuration_part,
            drawing_configuration_path,
        )
        from kenforma.ui.picking import Refusal

        editor = getattr(self, '_editor', None)
        if editor is None or not callable(getattr(editor, 'text', None)):
            return False
        source = editor.text()
        preview = getattr(getattr(self, '_viewport', None), 'drawing_preview', None)
        drawing = getattr(getattr(preview, 'result', None), 'drawing', None)
        part = drawing_configuration_part(drawing)
        names, _active = configuration_rows(part)
        path = drawing_configuration_path(drawing)
        edit = apply_configuration(source, name, path=path, names=names)
        if isinstance(edit, Refusal):
            bar = getattr(self, '_statusbar', None)
            if bar is not None and hasattr(bar, 'show_error'):
                bar.show_error(str(edit))
            refresh_drawing_configuration_combo(self)
            return False
        if edit.text == source:
            return True
        label = getattr(edit, 'summary', '') or 'Configuration'
        if not self._replace_feature_source(edit.text, label=label):
            refresh_drawing_configuration_combo(self)
            return False
        self._dirty = True
        self._update_title()
        run = getattr(self, '_run_now_after_edit', None)
        if callable(run):
            run()
        return True

    # ── Drawing preview ───────────────────────────────────────────────────────

    def _render_drawing_preview(self, drawing=None) -> None:
        """Render the open .kendraw to a scratch SVG, off the GUI thread.

        Called after a successful run, with the Drawing that run built
        (``RunResult.drawing``, since the kernel seat's #96). Passing it
        through means the .kendraw is executed once per F5 rather than
        twice — it used to be re-executed here purely to get back an
        object the run already had. The projection still costs what it
        costs, so this stays on a worker.
        """
        path = self._active_path()
        if path is None or path.suffix != '.kendraw':
            self._viewport.clear_drawing_preview()
            from kenforma.ui.drawing_check_panel import invalidate_check_basis
            invalidate_check_basis(self)
            return
        from kenforma.ui.drawing_rebuild_panel import schedule_preview_rebuild
        self._statusbar.show_message(f'Rendering {path.name}…')
        schedule_preview_rebuild(self, path, drawing)

    def open_rebuild_report(self) -> None:
        """Drawing → Check & Export → Rebuild report."""
        from kenforma.ui.drawing_rebuild_panel import open_rebuild_report
        open_rebuild_report(self)

    def open_drawing_check(self) -> None:
        """Drawing → Check Drawing. Raise the dock and run ``check``."""
        from kenforma.ui.drawing_check_panel import open_drawing_check
        open_drawing_check(self)

    def _setup_drawing_check_dock(self):
        """Create the Drawing check dock, tabbed with Suggest dimensions."""
        from kenforma.ui.drawing_check_panel import DrawingCheckPanel

        # Positive check signal: no basis until a build succeeds.
        self._drawing_check_basis = None
        self._drawing_check_panel = DrawingCheckPanel(self)
        dock = QDockWidget('Drawing check', self)
        dock.setObjectName('drawingCheckDock')
        dock.setAllowedAreas(Qt.DockWidgetArea.LeftDockWidgetArea
                             | Qt.DockWidgetArea.RightDockWidgetArea)
        dock.setWidget(self._drawing_check_panel)
        self.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, dock)
        sibling = getattr(self, '_suggest_dock', None)
        if sibling is None:
            sibling = getattr(self, '_named_face_dock', None)
        if sibling is not None:
            self.tabifyDockWidget(sibling, dock)
        dock.setVisible(False)
        self._drawing_check_dock = dock

        self._check_drawing_action = QAction('Check Drawing', self)
        self._check_drawing_action.setToolTip(
            'Open a .kendraw drawing to check it')
        self._check_drawing_action.triggered.connect(self.open_drawing_check)
        self._check_drawing_action.setEnabled(False)
        from kenforma.ui.drawing_check_panel import update_check_drawing_enabled
        update_check_drawing_enabled(self)

    def _on_drawing_rendered(self, result) -> None:
        """Show the sheet and account for anything it could not draw."""
        path = self._active_path()
        self._viewport.show_drawing_preview(result, kendraw_path=path)
        from kenforma.ui.drawing_context import (
            hook_drawing_strip,
            refresh_drawing_configuration_combo,
        )
        hook_drawing_strip(self)
        refresh_drawing_configuration_combo(self)
        self._connect_view_dragging()

        if not result.ok:
            message = result.error or 'the drawing did not render'
            text = f'Drawing preview: {message}'
            self._statusbar.show_error(text)
            # The detail carries the rest of the runner's message — often
            # the line telling the user what to install.
            self._error_panel.show_error(text, result.detail or '')
            self._shader_error_active = False
            # Recorded so the next clean render can clear exactly this
            # error and its status-bar line (#4359 UXC MED; Andrew
            # 2026-11-24 15:35 CT never-touch exception).
            self._drawing_preview_error = (
                text, self._error_panel._title.full_text(),
                self._error_panel._body.toPlainText())
            return

        # A clean render clears the previous render's own error. A
        # script Run's error, or another caller's message, stays put.
        shown = getattr(self, '_drawing_preview_error', None)
        self._drawing_preview_error = None
        if shown is not None:
            text, title, body = shown
            panel = self._error_panel
            if (panel._state == 'error'
                    and panel._title.full_text() == title
                    and panel._body.toPlainText() == body):
                panel.clear()
            label = getattr(self._statusbar, '_msg_label', None)
            if label is not None and label.text() == f'✗ {text}':
                self._statusbar.show_message('')

        # Skips are the point of the exercise: a sheet that renders with
        # three dimensions missing looks finished. List every reason.
        messages = [str(s) for s in result.skips]
        messages.extend(result.warnings)
        if messages:
            self._error_panel.show_warning(messages)
            self._shader_error_active = False
        self._error_panel.clear_if_showing(messages)

    # ── Drawing export ────────────────────────────────────────────────────────

    def _export_drawing(self, backend: str) -> None:
        """Export → SVG… / PDF… for the open .kendraw."""
        from kenforma.ui.drawing_preview_controller import export_drawing

        path = self._active_path()
        if path is None or path.suffix != '.kendraw':
            self._statusbar.show_error(
                'Export SVG and PDF work on .kendraw drawings — open one first.'
            )
            return

        suffix = {'dxf2013': 'dxf', 'kf1dwg': 'kf1dwg'}.get(backend, backend)
        title = (
            'Export DXF (R2013)' if backend == 'dxf2013'
            else f'Export {backend.upper()}')
        start = str(Path(self._export_dir()) / f'{path.stem}.{suffix}')
        chosen, _ = QFileDialog.getSaveFileName(
            self, title, start,
            f'{title} (*.{suffix});;All Files (*)'
        )
        if not chosen:
            return
        out = Path(chosen)
        if not out.suffix:
            out = out.with_suffix(f'.{suffix}')

        try:
            result = export_drawing(path, out, backend=backend)
        except Exception as e:
            # export_drawing reports through its result; anything raising
            # is a bug in kenforma rather than in the user's drawing.
            self._statusbar.show_error(str(e))
            self._error_panel.show_error(str(e))
            return

        if not result.ok:
            message = result.error or 'the drawing did not render'
            QMessageBox.critical(self, 'Export Failed', message)
            self._error_panel.show_error(f'Export {backend.upper()}: {message}')
            return

        self._remember_export_dir(out)
        note = ''
        if result.skips:
            # Written, but incomplete — say so here rather than only in
            # the error panel, since the user is about to send this file
            # to somebody.
            note = (f'\n\n{result.summary()} — the sheet is missing those '
                    f'annotations. See the error panel for each reason.')
            self._error_panel.show_warning([str(s) for s in result.skips])
        QMessageBox.information(
            self, 'Export Complete',
            f'Written to {result.path}{note}')

    def _export_dwg_via_converter(self) -> None:
        """Export → Export DWG… (via LibreDWG dxf2dwg)."""
        from kenforma.export.dwg_converter import (
            FEATURE_LABEL,
            converter_available,
            export_dxf_to_dwg,
            missing_converter_message,
        )
        from kenforma.ui.drawing_preview_controller import export_drawing

        path = self._active_path()
        if path is None or path.suffix != '.kendraw':
            self._statusbar.show_error(
                'Export SVG and PDF work on .kendraw drawings — open one first.'
            )
            return
        if not converter_available(for_export=True):
            chosen = QMessageBox.question(
                self, FEATURE_LABEL, missing_converter_message(),
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.Yes)
            if chosen == QMessageBox.StandardButton.Yes:
                self._export_drawing('dxf2013')
            return
        start = str(Path(self._export_dir()) / f'{path.stem}.dwg')
        chosen, _ = QFileDialog.getSaveFileName(
            self, FEATURE_LABEL, start,
            'DWG Files (*.dwg);;All Files (*)')
        if not chosen:
            return
        out = Path(chosen)
        if not out.suffix:
            out = out.with_suffix('.dwg')
        dxf = out.with_suffix('.dxf')
        try:
            result = export_drawing(path, dxf, backend='dxf2013')
            if not result.ok:
                QMessageBox.critical(
                    self, 'Export Failed',
                    result.error or 'the drawing did not render')
                return
            export_dxf_to_dwg(dxf, out)
        except Exception as exc:
            self._statusbar.show_error(str(exc))
            QMessageBox.critical(self, FEATURE_LABEL, str(exc))
            return
        self._remember_export_dir(out)
        QMessageBox.information(
            self, 'Export Complete', f'Written to {out}')

    def _setup_menu(self):
        from kenforma.ui.qt_alive import add_live_action, add_owned_menu
        from kenforma.ui.viewcube import NAMED_VIEW_SNAPS, named_view_action_attr

        mb = self.menuBar()

        def act(text, slot, shortcut=None):
            """Create a QAction and connect it — works across all PyQt6 versions."""
            a = QAction(text, self)
            if shortcut is not None:
                a.setShortcut(shortcut)
            a.triggered.connect(slot)
            return a

        def add(menu, action):
            add_live_action(menu, action)
            return action

        # File. Own the QMenu from birth — addMenu(title) is the
        # interned-wrapper crash in #3109 and hardware full 37094686485.
        fm = add_owned_menu(mb, '&File', self)
        fm.addAction(self._new_action)
        fm.addAction(self._open_action)
        fm.addAction(act('Open hour-path &sample',
                         self.open_hour_path_sample))
        fm.addAction(act('Open sample &bracket',
                         self.open_sample_bracket))
        fm.addSeparator()
        self._recent_menu = add_owned_menu(fm, 'Open &Recent', self)
        self._rebuild_recent_menu()
        fm.addSeparator()
        fm.addAction(self._insert_part_action)
        fm.addAction(self._insert_new_part_action)
        fm.aboutToShow.connect(self._refresh_insert_actions)
        im = add_owned_menu(fm, '&Import', self)
        im.addAction(self._import_dxf_action)
        add(im, act('Import &STEP…', self._import_step))
        add(im, act('Import &IGES…', self._import_iges))
        fm.addSeparator()
        fm.addAction(self._close_action)
        fm.addSeparator()
        fm.addAction(self._save_action)
        fm.addAction(act('Save &As', self.save_document_as, CHORD_SAVE_AS))
        fm.addSeparator()
        fm.addSeparator()
        fm.addAction(act('Set &Projects Directory…', self.set_projects_dir))
        fm.addSeparator()
        fm.addAction(act('E&xit',    self.close,            CHORD_QUIT))

        # Edit (Tier 5: undo / redo on the current Part)
        #
        # Menu and keyboard are *different* QActions. The menu stays
        # Program regardless of focus, and is disabled when the Part
        # stack is empty. The keyboard must still reach QScintilla
        # when the editor has focus — disabling the menu cannot be
        # allowed to kill Ctrl+Z in the buffer. One sequence, one
        # carrier: see tests/test_ui_shortcuts.py.
        edit_menu = add_owned_menu(mb, '&Edit', self)
        self._undo_action = act('&Undo', self._undo)
        self._redo_action = act('&Redo', self._redo)
        add(edit_menu, self._undo_action)
        add(edit_menu, self._redo_action)
        # Toolbar buttons are their own QActions. They share the
        # focus-split handler with Ctrl+Z; the menu stays Part.
        self._undo_toolbar_action = QAction('Undo', self)
        self._undo_toolbar_action.triggered.connect(self._undo_from_keyboard)
        self._redo_toolbar_action = QAction('Redo', self)
        self._redo_toolbar_action.triggered.connect(self._redo_from_keyboard)
        edit_menu.addSeparator()
        add(edit_menu, self._search_action)
        edit_menu.addSeparator()
        add(edit_menu, act('&Preferences…', self._show_preferences))
        # Refresh enabled/disabled state every time the Edit menu opens.
        edit_menu.aboutToShow.connect(self._refresh_undo_redo_actions)

        from kenforma.ui.shortcut_registry import (
            explicit_standard_chords, shortcut_sequences,
        )

        promised = explicit_standard_chords()
        self._undo_key_action = QAction(self)
        self._undo_key_action.setShortcuts(shortcut_sequences(
            promised['Undo'], QKeySequence.StandardKey.Undo,
        ))
        self._undo_key_action.triggered.connect(self._undo_from_keyboard)
        self.addAction(self._undo_key_action)
        # One action, both sheet chords. X11's StandardKey.Redo is only
        # Ctrl+Shift+Z, so Ctrl+Y has to be in the explicit list.
        self._redo_key_action = QAction(self)
        self._redo_key_action.setShortcuts(shortcut_sequences(
            promised['Redo'], QKeySequence.StandardKey.Redo,
        ))
        self._redo_key_action.triggered.connect(self._redo_from_keyboard)
        self.addAction(self._redo_key_action)
        self._refresh_undo_redo_actions()

        # Git
        gm = add_owned_menu(mb, '&Git', self)
        gm.addAction(self._commit_action)
        # No shortcut. Ctrl+Shift+P is the command-palette chord, and
        # a slip on it must not push.
        gm.addAction(act('Commit &Push…', self._commit_and_push))
        gm.addSeparator()
        gm.addAction(act('&Log',          self._show_git_log))

        # Run. No &R mnemonic: Alt+R is the Smart Dimension
        # driving ↔ reference toggle (#2993 item 4). Chord stays F5.
        rm = add_owned_menu(mb, 'Run', self)
        rm.addAction(self._run_action)
        rm.addAction(act('Run with &Solve', self._run_solve, CHORD_RUN_SOLVE))

        # Export
        em = add_owned_menu(mb, '&Export', self)
        add(em, act('Export &STEP…', self._export_step))
        add(em, act('Export &IGES…', self._export_iges))
        em.addSeparator()
        self._export_svg_action = act(
            'Export S&VG…', lambda: self._export_drawing('svg'))
        self._export_pdf_action = act(
            'Export &PDF…', lambda: self._export_drawing('pdf'))
        self._export_dxf2013_action = act(
            'Export DXF (R2013)…',
            lambda: self._export_drawing('dxf2013'))
        self._export_dwg_converter_action = act(
            'Export DWG…',
            self._export_dwg_via_converter)
        self._export_dwg_converter_action.setToolTip(
            'Via LibreDWG (dxf2dwg)')
        em.addAction(self._export_svg_action)
        em.addAction(self._export_pdf_action)
        em.addAction(self._export_dxf2013_action)
        em.addAction(self._export_dwg_converter_action)

        # View
        vm = add_owned_menu(mb, '&View', self)
        # CHORD_TOGGLE_VIEWPORT is one backslash. The sheet prints &#92;.
        vm.addAction(act(
            'Toggle &Viewport', self._toggle_viewport, CHORD_TOGGLE_VIEWPORT))
        # Checkable, next to the viewport toggle. Checked means the
        # editor pane is on screen at a real width. Window context so
        # Ctrl+E still fires while the editor itself has focus.
        self._code_editor_action = QAction('Show Code &Editor', self)
        self._code_editor_action.setCheckable(True)
        self._code_editor_action.setShortcut(CHORD_CODE_EDITOR)
        self._code_editor_action.setShortcutContext(
            Qt.ShortcutContext.WindowShortcut)
        self._sync_code_editor_action()
        self._code_editor_action.triggered.connect(
            self._on_code_editor_action)
        vm.addAction(self._code_editor_action)
        # The View menu is hidden while a drawing is open. A shortcut
        # that lives only on that menu then stops firing. The same
        # QAction on the window keeps Ctrl+E as the one binding.
        self.addAction(self._code_editor_action)
        vm.addAction(self._home_action)          # Home — known-good framing
        vm.addAction(self._fit_action)           # Fit — selection or scene
        vm.addAction(self._normal_to_action)     # Normal To — Ctrl+Shift+8
        standard = add_owned_menu(vm, 'Standard Views', self)
        for name in NAMED_VIEW_SNAPS:
            standard.addAction(getattr(self, named_view_action_attr(name)))
        vm.addAction(self._auto_normal_to_action)  # checkable; on by default
        vm.addAction(self._insert_face_action)   # Insert hovered face id
        vm.addSeparator()
        vm.addAction(self._axis_triad_action)    # checkable; on by default
        vm.addAction(self._sketch_relations_action)  # checkable; on by default
        vm.addAction(self._sketch_dimensions_action)  # checkable; off by default
        vm.addAction(self._sketches_visible_action)  # checkable Show/Hide All
        vm.addAction(self._mate_action)          # checkable; Ctrl+M
        vm.addAction(self._named_faces_action)   # checkable; Ctrl+Shift+F
        vm.addAction(self._feature_dag_action)   # checkable; Ctrl+Shift+E
        vm.addAction(self._jarvis_action)        # checkable; Ctrl+Shift+J
        vm.addAction(self._hour_path_action)     # checkable — Hour path tour
        vm.addAction(self._interference_action)  # checkable; Ctrl+Shift+I
        vm.addAction(self._draft_analysis_action)  # checkable — Draft Analysis
        vm.addAction(self._configuration_action)  # checkable — Configurations
        vm.addAction(self._explode_action)       # checkable — Exploded Views
        vm.addAction(self._pmi_action)           # checkable; Ctrl+Shift+T
        vm.addAction(self._presentation_action)  # checkable; Ctrl+Shift+3
        vm.addAction(self._mate_distance_action)  # checkable; Ctrl+Shift+4
        vm.addAction(self._suggest_view_action)  # checkable
        vm.addSeparator()
        appearance = add_owned_menu(vm, '&Appearance', self)
        appearance.addAction(act('&Selection Tint…', self._pick_selection_tint))
        appearance.addAction(act('&Highlight Tint…', self._pick_highlight_tint))
        appearance.addAction(act('&Part Tint…', self._pick_part_tint))
        self._install_theme_menu(appearance)
        vm.addSeparator()
        self._section_menu(vm)
        self._sketch_on_plane_menu(vm)
        self._box_filter_menu(vm)

        # Features — solid-creating prefix, then Hole and the rest.
        feat = add_owned_menu(mb, 'Fea&tures', self)
        feat.addAction(self._extrude_action)
        feat.addAction(self._rib_action)
        feat.addAction(self._sweep_action)
        feat.addAction(self._boundary_action)
        feat.addSeparator()
        feat.addAction(self._hole_action)
        feat.addAction(self._fillet_action)
        feat.addAction(self._chamfer_action)
        feat.addAction(act('&Draft…', self._place_draft_from_menu))
        feat.addAction(self._shell_action)
        feat.addAction(act('&Thicken…', self._place_thicken_from_menu))
        feat.addAction(act('&Offset Face…', self._place_offset_face_from_menu))
        feat.addAction(act('De&lete Face…', self._place_delete_face_from_menu))
        feat.addAction(act('&Paint this face…', self._place_color_from_menu))
        feat.addAction(act('&Name this face…', self._place_alias_from_menu))
        feat.addAction(act('&Edit Feature…', self._edit_selected_feature))
        feat.addAction(act('&Rename Feature…', self._rename_selected_feature))
        feat.addSeparator()
        feat.addAction(act('Move &Up', self._move_selected_feature_up))
        feat.addAction(act('Move &Down', self._move_selected_feature_down))
        feat.addAction(self._wrap_action)

        ins = add_owned_menu(mb, '&Insert', self)
        self._insert_menu = ins
        ref = add_owned_menu(ins, '&Reference Geometry', self)
        self._ref_geometry_menu = ref
        ref.addAction(self._ref_axis_action)
        ref.addAction(self._ref_point_action)
        ref.addAction(self._ref_csys_action)
        ref.addAction(self._ref_plane_points_action)
        ref.addAction(self._ref_plane_curve_action)
        ins.aboutToShow.connect(self._refresh_reference_geometry_actions)
        ref.aboutToShow.connect(self._refresh_reference_geometry_actions)
        self._refresh_reference_geometry_actions()

        am = add_owned_menu(mb, '&Assembly', self)
        am.addAction(self._insert_assembly_action)
        am.aboutToShow.connect(self._refresh_insert_actions)

        # Drawing
        dm = add_owned_menu(mb, '&Drawing', self)
        dm.addAction(self._suggest_action)
        dm.addAction(self._check_drawing_action)
        dm.addAction(act('&Mark as datum…', self._place_datum_from_menu))
        dm.addAction(act('Declare &tolerance…', self._place_tolerance_from_menu))
        dm.addAction(act('Declare &dimension…', self._place_dimension_from_menu))
        dm.addAction(act('Place &PMI here…', self._place_present_from_menu))
        dm.addAction(act('Mark as &not to scale…', self._place_nts_from_menu))
        dm.addAction(act('Mark as MAX / M&IN…', self._place_sl_from_menu))
        dm.addAction(act('Mark as n&X…', self._place_nx_from_menu))
        dm.addAction(act('Mark as &ST…', self._place_st_from_menu))
        dm.addAction(act('Mark as &arc length…', self._place_al_from_menu))
        dm.addAction(act('Mark as sphe&rical…', self._place_sph_from_menu))
        dm.addAction(act('Mark as &CR…', self._place_cr_from_menu))
        dm.addAction(act('Mark as s&quare…', self._place_sq_from_menu))
        dm.addAction(act('Mark as de&ep…', self._place_dp_from_menu))
        dm.addAction(act('Mark as counter&bore…', self._place_cb_from_menu))
        dm.addAction(act('Mark as countersin&k…', self._place_cs_from_menu))
        dm.addAction(act('Mark as spot&face…', self._place_sf_from_menu))
        dm.addAction(act('Mark as &taper…', self._place_tp_from_menu))
        dm.addAction(act('Mark as sl&ope…', self._place_slo_from_menu))
        dm.addAction(act('Mark as c&hamfer…', self._place_chf_from_menu))
        dm.addAction(act('Mark as thr&u…', self._place_thr_from_menu))
        dm.addAction(act('Mark as T&YP…', self._place_typ_from_menu))
        dm.addAction(act('Mark as E&Q SP…', self._place_eqsp_from_menu))
        dm.addAction(act('Mark as C&F…', self._place_cf_from_menu))
        dm.addAction(act('Mark as bet&ween…', self._place_btw_from_menu))
        dm.addAction(act('Mark as all arou&nd…', self._place_aa_from_menu))
        dm.addAction(act('Mark as all o&ver…', self._place_ao_from_menu))
        dm.addAction(act('Mark as leader-el&bow…', self._place_le_from_menu))
        dm.addAction(act('Mark as &double-circle…', self._place_dc_from_menu))
        dm.addAction(act('Mark as CF hexa&gon…', self._place_cfh_from_menu))
        dm.addAction(act('Mark as between A/&B…', self._place_btwe_from_menu))
        dm.addAction(act('Mark as datum targe&t…', self._place_dtt_from_menu))
        dm.addAction(act('Mark as com&posite FCF…', self._place_cfc_from_menu))
        dm.addAction(act('Mark as mo&vable datum target…',
                         self._place_mdt_from_menu))
        dm.addAction(act('Mark as enve&lope…', self._place_env_from_menu))
        dm.addAction(act('Mark as &free state…', self._place_fs_from_menu))
        dm.addAction(act('Mark as &projected…', self._place_prj_from_menu))
        dm.addAction(act('Mark as &independency…', self._place_ind_from_menu))
        dm.addAction(act('Mark as &tangent plane…', self._place_tpl_from_menu))
        dm.addAction(act('Mark as &unequally disposed…',
                         self._place_udp_from_menu))
        dm.addAction(act('Mark as &translation…', self._place_trl_from_menu))
        dm.addAction(act('Mark as &FCF translation…', self._place_ftl_from_menu))
        dm.addAction(act('Mark as FCF unequall&y disposed…',
                         self._place_fud_from_menu))
        dm.addAction(act('Mark as FCF unequally disposed of&fset…',
                         self._place_fudo_from_menu))
        dm.addAction(act('Mark as FCF t&angent plane…',
                         self._place_ftp_from_menu))
        dm.addAction(act('Mark as FCF d&erived…',
                         self._place_fdv_from_menu))
        dm.addAction(act('Mark as FCF un&it-basis…',
                         self._place_fub_from_menu))
        dm.addAction(act('Mark as FCF avera&ge…',
                         self._place_fav_from_menu))
        dm.addAction(act('Mark as FCF re&ference…',
                         self._place_frf_from_menu))
        dm.addAction(act('Mark as FCF ba&sic…',
                         self._place_fba_from_menu))
        dm.addAction(act('Mark as &reference…', self._place_ref_from_menu))
        dm.addAction(act('Mark as &basic…', self._place_bas_from_menu))
        dm.addAction(act('Mark as deri&ved…', self._place_drv_from_menu))
        dm.addAction(act('Mark as unit-&basis…', self._place_ub_from_menu))
        dm.addAction(act('Mark as a&verage…', self._place_avg_from_menu))
        dm.addAction(act('Mark as MMC / LM&C…', self._place_mmc_from_menu))
        dm.addAction(act('Mark as diamet&ral…', self._place_dia_from_menu))
        dm.addAction(act('Mark as datu&m MMC / LMC…',
                         self._place_dmmc_from_menu))
        dm.addAction(act('Mark as arrows outs&ide…',
                         self._place_aro_from_menu))
        dm.addAction(act('Mark as &limit…', self._place_lim_from_menu))
        dm.addAction(act('Mark as unequally disposed &offset…',
                         self._place_udo_from_menu))
        dm.addAction(act('Mark as plus-minu&s…',
                         self._place_pm_from_menu))
        dm.addAction(act('Mark as as&ymmetric plus/minus…',
                         self._place_apm_from_menu))
        dm.addAction(act('Mark as diametral si&ze…',
                         self._place_dsz_from_menu))
        dm.addAction(act('Mark as MMC / LMC s&ize…',
                         self._place_msz_from_menu))
        dm.addAction(act('Mark as ST he&xagon…',
                         self._place_sth_from_menu))
        dm.addAction(act('Mark as origin &circle…',
                         self._place_ori_from_menu))
        dm.addAction(act('Mark as c&hain form…',
                         self._place_chn_from_menu))
        dm.addAction(act('Mark as baselin&e form…',
                         self._place_bsl_from_menu))
        dm.addAction(act('Mark as o&rdinate form…',
                         self._place_odn_from_menu))
        dm.addAction(act('Mark as through-line &diameter…',
                         self._place_tld_from_menu))
        dm.addAction(act('Mark as hole &callout…',
                         self._place_hcs_from_menu))
        dm.addAction(act('Mark as angular &arc…',
                         self._place_aar_from_menu))
        dm.addAction(act('Mark as radia&l…',
                         self._place_rad_from_menu))
        dm.addAction(act('Mark as diametral for&m…',
                         self._place_dlf_from_menu))
        dm.addAction(act('Mark as &linear form…',
                         self._place_lnf_from_menu))
        dm.addAction(act('Mark as &offset span…',
                         self._place_ofs_from_menu))
        dm.addAction(act('Mark as dimension l&ine…',
                         self._place_dln_from_menu))
        dm.addAction(act('Mark as arro&wed span…',
                         self._place_ars_from_menu))
        dm.addAction(act('Mark as rim leade&r…',
                         self._place_rml_from_menu))
        dm.addAction(act('Mark as c&ircular leader…',
                         self._place_crl_from_menu))
        dm.addAction(act('Mark as linear spa&n…',
                         self._place_lsp_from_menu))
        dm.addAction(act('Mark as origin arro&whead…',
                         self._place_oah_from_menu))
        dm.addAction(act('Mark as ad&jacent-feature line…',
                         self._place_afl_from_menu))
        dm.addAction(act('Mark as shared-origin stac&k…',
                         self._place_sos_from_menu))
        dm.addAction(act('Mark as opposite-rim spa&n…',
                         self._place_ors_from_menu))

        # Help
        hm = add_owned_menu(mb, '&Help', self)
        from kenforma.ui.hour_path import HOUR_PATH_MENU
        hm.addAction(act(HOUR_PATH_MENU, self.start_hour_path_tour))
        hm.addAction(act('&Keyboard Shortcuts', self._show_shortcuts, CHORD_HELP))
        hm.addSeparator()
        hm.addAction(act('&OpenGL Diagnostics', self._show_gl_diagnostics))

        # Primary verbs exist now (sketch-on-plane, Suggest, Search).
        # Tags first, then the context pass, which also fills the toolbar.
        from kenforma.ui.drawing_context import (
            apply_command_context, install_command_tags,
        )
        install_command_tags(self)
        apply_command_context(self)

    def _setup_timers(self):
        # Debounce run — 500ms after last keystroke
        self._run_timer = QTimer(self)
        self._run_timer.setSingleShot(True)
        self._run_timer.timeout.connect(self._run_debounced)
        # Recovery does not wait on Auto. Auto off used to mean an
        # untitled document was never written anywhere.
        self._recovery_timer = QTimer(self)
        self._recovery_timer.setSingleShot(True)
        self._recovery_timer.timeout.connect(self._autosave_untitled)

    # ── Temp file management ──────────────────────────────────────────────────

    def _rerun_suggestions(self) -> None:
        """Save the buffer, then rebuild the suggestions.

        The save is the point when Auto is on. ``run_autodim`` reads
        the ``.kendraw`` **off disk**, and an insert only changed the
        editor's buffer — so re-running without writing first would
        autodim the file as it was, hand back the suggestion that has
        just been inserted, and look like a feature that does nothing.

        Auto off does not write and does not run. A stale on-disk
        file would re-offer an inserted block. Save, then refresh.
        """
        panel = getattr(self, '_suggest_panel', None)
        if panel is None or not panel.can_run:
            return
        if not self._auto_is_on():
            self._statusbar.show_message(
                'Auto is off — save to refresh suggestions')
            return
        self._autosave()
        panel.run()

    def _insert_suggestion(self, code: str) -> None:
        """Write an accepted auto-dim snippet at the natural ``.kendraw`` point.

        That is after the last ``d.annotate`` and before ``d.export`` —
        the paste the autodim CLI already describes, and the UX call
        ``docs/ui-backlog.md`` deferred because the caret is predictable
        while smart placement is convenient but surprising. A buffer
        that does not parse still gets the old cursor insert: text
        surgery on source we cannot read is how an editor eats
        someone's work.
        """
        if not code:
            return
        from kenforma.ui.picking import Refusal
        from kenforma.ui.suggest_insert import apply_snippet

        edit = apply_snippet(self._editor.text(), code)
        if isinstance(edit, Refusal):
            self._editor.insert(code)
            self._editor.setFocus()
            return
        self._editor.setText(edit.text)
        if edit.call_line >= 1:
            self._editor.setCursorPosition(edit.call_line - 1, 0)
            self._editor.ensureLineVisible(edit.call_line - 1)
        self._dirty = True
        self._update_title()
        self._editor.setFocus()
        if edit.summary:
            self._statusbar.show_message(edit.summary)

    def _projects_dir(self) -> Path:
        """
        Return the user's configured projects directory.
        Defaults to ~/kenforma-designs if not set.
        File → Save on a document that has no path yet starts here.
        Crash recovery does not.
        """
        s   = self._settings()
        raw = s.value('projectsDir', '')
        if raw:
            p = Path(raw)
            if p.exists():
                return p
        # Default: ~/kenforma-designs
        default = Path.home() / 'kenforma-designs'
        return default

    def _ensure_projects_dir(self) -> Path:
        """
        Ensure the projects directory exists and has a git repo.
        Creates it and runs git init if needed (silently).
        """
        d = self._projects_dir()
        d.mkdir(parents=True, exist_ok=True)

        # Init git repo if not already one
        if not (d / '.git').exists():
            try:
                gi = d / '.gitignore'
                if not gi.exists():
                    gi.write_text(
                        '# Kenforma projects\n'
                        '*.ITAR.kenforma\n'
                        'autosave/.DS_Store\n',
                        encoding='utf-8'
                    )
                subprocess.run(
                    ['git', 'init'],
                    cwd=str(d),
                    capture_output=True,
                )
                # Staged, not committed. `git init` has to stay — it is
                # what gives the Git menu somewhere to commit *to* — but
                # the commit that used to follow was one more the author
                # did not ask for, and Andrew's decision of 2026-09-09 is
                # that there are none. The .gitignore waits in the index
                # and goes in with their first real commit.
                subprocess.run(
                    ['git', 'add', '.gitignore'],
                    cwd=str(d),
                    capture_output=True,
                )
            except (FileNotFoundError, OSError, subprocess.SubprocessError):
                # FileNotFoundError: git binary not in PATH.
                # OSError: filesystem/permissions issue with cwd.
                # SubprocessError: subprocess module-level failures.
                # Autosave still works without git — just no version history.
                pass

        return d

    def _recovery_dir(self) -> Path:
        """Platform cache for untitled-document recovery. Not designs."""
        import os
        import sys

        from kenforma.ui.crash_recovery import recovery_directory
        return recovery_directory(
            home=Path.home(), platform=sys.platform, environ=os.environ,
        )

    def _unlink_quiet(self, path: Optional[Path]) -> None:
        """Remove ``path`` if it is a file. Never scans a directory.

        A missing file, or one the filesystem will not release, is not
        the user's problem to hear about — and it must not stop New,
        Open, Save, or Close. This only ever sees a path this session
        recorded in ``_recovery_file`` or ``_temp_path``. Files already
        in the designs folder are not those paths, and they stay.
        """
        if path is None or not path.is_file():
            return
        try:
            path.unlink()
        except OSError:
            pass

    def _is_open_document(self, path: Optional[Path]) -> bool:
        """True when ``path`` is the file the user has open.

        The hour-path retarget points ``_temp_path`` at the same copy
        ``_file_path`` names. That copy is the document. Save, New, and
        quit must not remove it.
        """
        saved = self._file_path
        if path is None or saved is None:
            return False
        try:
            return path.resolve() == saved.resolve()
        except OSError:
            return False

    def _drop_recovery(self) -> None:
        """Delete this session's recovery file, if it is not the open document.

        ``_recovery_file`` is the file this session wrote. Quit and Save
        remove it here. File → New clears ``_temp_path`` and then calls
        ``_new_temp_file``, which removes the same file. Forgetting the
        pointer is how every ``unsaved_*.kenforma`` was orphaned. No
        other path is considered.
        """
        recorded = self._recovery_file
        self._unlink_recorded(recorded)
        if self._temp_path is not None and self._temp_path != recorded:
            self._unlink_recorded(self._temp_path)
        self._recovery_file = None
        self._temp_path = None

    def _unlink_recorded(self, path: Optional[Path]) -> None:
        if path is None or self._is_open_document(path):
            return
        self._unlink_quiet(path)

    def _unused_recovery_path(self) -> Path:
        """A cache path this second does not already use.

        The stamp is one second, so a second call in that second used
        to pick the same ``unsaved_YYYYMMDD_HHMMSS.kenforma`` and
        collide with the file the first call had just written.
        """
        directory = self._recovery_dir()
        stamp = datetime.now().strftime('%Y%m%d_%H%M%S')
        path = directory / f'unsaved_{stamp}.kenforma'
        suffix = 2
        while path.exists() and suffix < 10000:
            path = directory / f'unsaved_{stamp}_{suffix}.kenforma'
            suffix += 1
        return path

    def _write_recovery(self, path: Path, text: str) -> Path:
        """Write ``text`` to ``path``. Never a zero-byte file.

        Returns the path actually written. When the cache directory
        cannot be created, that is an OS temp file with the same text,
        so a read-only cache does not drop the only copy of the work.
        """
        if not text:
            return path
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding='utf-8')
            return path
        except OSError:
            tmp = tempfile.NamedTemporaryFile(
                suffix='.kenforma', delete=False, mode='w', encoding='utf-8',
            )
            try:
                tmp.write(text)
            finally:
                tmp.close()
            return Path(tmp.name)

    def _new_temp_file(self, text: str = ''):
        """
        Point the untitled document at a recovery path.

        The name is ``unsaved_YYYYMMDD_HHMMSS.kenforma`` so File → Save
        can suggest it. The file is created only when ``text`` is
        non-empty, and it is created in the platform cache, not in the
        projects directory. A second call in the same second takes the
        next free name (``_2``, ``_3``, …) so it does not collide with
        the file the first call wrote.

        Empty ``text`` writes nothing. Startup, File → New, and
        File → Close all call this. It used to ``write_text('')`` into
        ``~/kenforma-designs``, and New dropped ``_temp_path`` without
        deleting the file, so every one of those actions left an
        ``unsaved_*.kenforma`` behind (Andrew, 2026-09-25). Passing
        source — a blank Part that already has text — stores that
        source in the cache and still does not touch the designs folder.

        The previous recovery file is deleted here, from
        ``_recovery_file``, which survives a caller clearing
        ``_temp_path`` first. That is the order File → New uses.
        """
        previous = self._recovery_file
        try:
            path = self._unused_recovery_path()
            if text:
                path = self._write_recovery(path, text)
                self._recovery_file = path
            else:
                self._recovery_file = None
            self._temp_path = path
        except OSError:
            # The cache path itself could not be built. With nothing to
            # write, keep the previous recovery file rather than
            # inventing an empty one. With text, the OS tempdir is the
            # same fallback _write_recovery uses.
            if not text:
                return
            tmp = tempfile.NamedTemporaryFile(
                suffix='.kenforma', delete=False, mode='w', encoding='utf-8',
            )
            try:
                tmp.write(text)
            finally:
                tmp.close()
            path = Path(tmp.name)
            self._temp_path = path
            self._recovery_file = path
        if previous is None or self._is_open_document(previous):
            return
        if previous != path or not text:
            # Same path and non-empty text means this call just wrote
            # that file. Anything else is the previous document's copy.
            self._unlink_quiet(previous)

    def _save_dialog_path(self) -> str:
        """Where File → Save As opens.

        A document that already has a path keeps the existing rule
        (its own folder, else the last folder, else projects). An
        untitled document gets the same folder plus a suggested file
        name. Suggesting the name does not create the file — the
        designs folder gains a file only when the user confirms Save.
        """
        directory = self._start_dir()
        if self._file_path is not None:
            return directory
        if self._temp_path is not None and self._temp_path.name:
            name = self._temp_path.name
        else:
            name = (
                f"unsaved_{datetime.now().strftime('%Y%m%d_%H%M%S')}.kenforma"
            )
        if not directory:
            return name
        return str(Path(directory) / name)

    def set_projects_dir(self):
        """File → Set Projects Directory… — where File → Save starts."""
        current = str(self._projects_dir())
        chosen  = QFileDialog.getExistingDirectory(
            self,
            'Set Projects Directory',
            current,
            QFileDialog.Option.ShowDirsOnly,
        )
        if not chosen:
            return
        self._settings().setValue('projectsDir', chosen)
        # Ensure git is set up in the new location
        self._ensure_projects_dir()
        QMessageBox.information(
            self,
            'Projects Directory',
            f'Projects directory set to:\n{chosen}\n\n'
            f'File → Save on a new document starts here.\n'
            f'Git is initialised if not already present.'
        )

    def _active_path(self) -> Optional[Path]:
        """The path we're actually writing to — real if saved, temp otherwise."""
        return self._file_path or self._temp_path


    # ── Document operations ───────────────────────────────────────────────────

    def new_document(self):
        """File → New — live blank Part, origin planes, tree rebuilt.

        A dirty buffer asks first. Startup calls
        :meth:`_begin_blank_document` directly so the first window
        does not prompt.
        """
        if not self._confirm_discard():
            return
        self._discard_sketch_entry_view()
        self._begin_blank_document()

    def _begin_blank_document(self) -> None:
        """Land origin, the three datum planes, and the default template.

        Not ``setText('')``. Not the hour-path teaching solid. The
        feature tree is rebuilt from this Part, so rows, selection,
        expansion, the rollback bar, badges, and ``_suppressed_names``
        from the previous document are gone.
        """
        from kenforma.ui.new_document import (
            BLANK_PART_SOURCE, NEW_PART_STATUS, blank_part,
        )
        self._drop_interference()
        self._drop_configurations()
        # Stop any pending auto-run timer before clearing.
        self._run_timer.stop()
        self._stop_error_panel_sync_timer()
        self._file_path = None
        self._temp_path = None
        try:
            self._last_part = None
            self._mate_result = None
            self._sketch_run = None
            self._sketch_run_source = None
        except AttributeError:
            pass
        self._clear_edit_debug()
        self._editor.clear_error_markers()
        self._error_panel.clear()
        # Before setText: clear() drops the previous tree. The
        # name-keyed scratchpad goes through the same helper Open
        # uses, so load_part cannot paint it onto the blank Part.
        self._reset_document_tree_state()
        self._viewport.clear()
        self._sketch_history_guard = True
        try:
            self._editor.setText(BLANK_PART_SOURCE)
        finally:
            self._sketch_history_guard = False
        self._replace_document_history()
        self._editor.repaint()          # force immediate visual update on Linux/Qt6
        self._new_temp_file(BLANK_PART_SOURCE)
        part = blank_part()
        self._last_part = part
        self._load_part_reporting_build_errors(part)
        self._reload_configurations(part)
        self._reload_explode_views(part)
        self._refresh_draft_analysis()
        # After the editor, not before: setText emits textChanged,
        # which runs _on_text_changed and sets _dirty back to True. The
        # flag was cleared first here, so a brand-new document came up
        # marked modified — a star in the title bar, and a "Save
        # changes?" prompt on the next close. The same signal arms the
        # recovery timer. _new_temp_file already wrote this blank Part
        # to the cache, so the timer must not write it again.
        self._recovery_timer.stop()
        self._dirty = False
        self._run_timer.stop()
        self._update_title()
        self.document_changed.emit(None)
        self._refresh_insert_actions()
        status = getattr(self, '_statusbar', None)
        if status is not None:
            status.show_message(NEW_PART_STATUS)
        self._refresh_undo_redo_actions()

    def close_document(self):
        """
        Close the current document and return to a blank state.
        Does not quit the application — use Exit for that.
        Ctrl+W (standard close shortcut on all platforms).
        """
        if not self._confirm_discard():
            return
        self._drop_interference()
        self._drop_configurations()
        # No commit: this is the sibling of closeEvent's 'session end'
        # call and goes with it (Andrew, 2026-09-08). It used to commit
        # the autosave file on the line before deleting it, so what it
        # left in the author's history was a file that no longer exists.
        # _drop_recovery keeps a path that is the open document.
        self._drop_recovery()
        self._editor.setText('')
        self._editor.clear_error_markers()
        self._file_path = None
        self._dirty     = False
        self._last_part = None
        self._mate_result = None
        self._sketch_run = None
        self._sketch_run_source = None
        self._clear_edit_debug()
        self._reset_document_tree_state()
        self._viewport.clear()
        self._refresh_draft_analysis()
        self._replace_document_history()
        self._error_panel.clear()
        self._new_temp_file()
        # setText('') armed recovery. The document is blank again.
        self._recovery_timer.stop()
        self._update_title()
        self.document_changed.emit(None)
        self._refresh_insert_actions()

    def _start_dir(self) -> str:
        """
        Starting directory for the Open and Save dialogs.

        Priority:
          1. Directory of the currently open file, if one is loaded.
          2. Directory most recently used in an Open/Save dialog —
             persisted via QSettings so it survives close + restart.
             Avoids the annoyance of every Open dialog after a close
             reverting to the autosaves directory.
          3. Projects directory fallback (the autosaves home).

        The rules themselves live in ``kenforma.ui._dialog_dirs`` so they
        can be tested without Qt; this method only supplies the values.
        """
        from kenforma.ui._dialog_dirs import document_start_dir
        return document_start_dir(
            current_file = self._file_path,
            stored       = self._settings().value('lastOpenDir', '', type=str),
            projects_dir = self._projects_dir(),
        )

    def _export_dir(self) -> str:
        """
        Starting directory for the STEP export dialog.

        Tracked separately from ``lastOpenDir``: STEP output rarely
        belongs beside the ``.kenforma`` that produced it, and letting an
        export reset the document memory would be worse still. Before
        there is a remembered export folder, falls back to the document
        start dir so a first export opens near the user's work rather
        than at the process's working directory.
        """
        from kenforma.ui._dialog_dirs import export_start_dir
        return export_start_dir(
            stored_export = self._settings().value('lastExportDir', '',
                                                   type=str),
            document_dir  = self._start_dir(),
        )

    def _remember_open_dir(self, path: Path) -> None:
        """Persist this file's parent directory as the start dir for
        future Open/Save dialogs. Called from every flow that lands
        a real file path on the model (open, save-as, etc.)."""
        self._remember_dir('lastOpenDir', path)

    def _remember_export_dir(self, path: Path) -> None:
        """Persist an export's parent directory, separately from the
        document directory. Called after a successful STEP export."""
        self._remember_dir('lastExportDir', path)

    def _remember_dir(self, key: str, path: Path) -> None:
        """Store ``path``'s parent under ``key``, or leave the key alone.

        ``dir_to_remember`` returns None when the path cannot be
        resolved — a broken symlink, an odd filesystem — and that is
        never worth failing an open or an export over.
        """
        from kenforma.ui._dialog_dirs import dir_to_remember
        resolved = dir_to_remember(path)
        if resolved is not None:
            self._settings().setValue(key, resolved)

    def open_document(self):
        if not self._confirm_discard():
            return
        path, _ = QFileDialog.getOpenFileName(
            self, 'Open Kenforma File', self._start_dir(),
            # .kendraw drawings are Python too and the editor opens them
            # unchanged; they were simply unreachable from this dialog.
            'Kenforma Files (*.kenforma *.kendraw);;'
            'Parts (*.kenforma);;Drawings (*.kendraw);;All Files (*)'
        )
        if path:
            self._load_file(Path(path))

    def save_document(self, *, modal: bool = True) -> Optional[str]:
        """File → Save / Ctrl+S.

        A document that already has a path is written, marked clean,
        and the title updated. A document with no path opens Save As,
        unless ``modal`` is false: Run uses that so an untitled
        document is neither saved nor prompted. Returns the write
        error, or None when there is nothing to report.
        """
        if self._file_path is None:
            if modal:
                self.save_document_as()
            return None
        return self._write_file(self._file_path, modal=modal)

    def save_document_as(self):
        path, _ = QFileDialog.getSaveFileName(
            self, 'Save Kenforma File', self._save_dialog_path(),
            'Kenforma Files (*.kenforma *.kendraw);;'
            'Parts (*.kenforma);;Drawings (*.kendraw);;All Files (*)'
        )
        if not path:
            return
        p = Path(path)
        if not p.suffix:
            p = p.with_suffix('.kenforma')

        # Promote temp → real path
        self._write_file(p)
        self._file_path = p
        from kenforma.ui.sketch_normal_to import persist_user_sketch_visibility
        persist_user_sketch_visibility(self)
        self._add_to_recent(p)
        self._remember_open_dir(p)

        # The recovery file has been promoted. _drop_recovery will not
        # delete a path that is the document just saved.
        self._drop_recovery()

        self._dirty = False
        self._update_title()
        self.document_changed.emit(p)
        self._refresh_insert_actions()

    def _load_file(self, path: Path):
        try:
            text = path.read_text(encoding='utf-8')
        except OSError as e:
            QMessageBox.critical(self, 'Open Error', str(e))
            return
        # The previous file's check must not land on this one.
        self._drop_interference()
        self._drop_configurations()
        # Decide before ``_file_path`` moves. A reload of the path
        # already open keeps the scratchpad: there is no revert
        # command and no file-watch, and ``_load_file`` of that same
        # path is the rerun F5 already does (``load_part`` writes
        # suppression and the rollback bar back by name). A different
        # path must drop that chrome first. ``load_part`` matches on
        # feature name, so a shared name would otherwise hide the
        # new file's feature.
        different_document = not self._is_open_document(path)
        if different_document:
            self._discard_sketch_entry_view()
            clearer = getattr(self._viewport, 'clear_sketch_plane', None)
            if callable(clearer):
                clearer()
        self._editor.setText(text)
        # The recovery file belongs to the document we are leaving.
        # Opening ``path`` must not delete ``path`` — that is the file
        # the user just asked for, and a recovery path can be opened
        # like any other .kenforma. _drop_recovery keeps a path that
        # is the open document, which this now is.
        self._file_path = path
        self._drop_recovery()
        self._dirty     = False
        self._clear_edit_debug()
        if different_document:
            self._reset_document_tree_state()
        self._replace_document_history()
        self._add_to_recent(path)
        self._remember_open_dir(path)
        self._update_title()
        self.document_changed.emit(path)
        self._run_now()
        self._refresh_insert_actions()
        self._refresh_undo_redo_actions()

    def _replace_document_history(self) -> None:
        """Drop shared Undo when New / Close / Open replaces the buffer."""
        self._sketch_session_source = None
        self._clear_shared_history()

    def _clear_shared_history(self, *, chrome: bool = True) -> None:
        getattr(getattr(self, '_source_undo', None), 'clear', lambda: None)()
        if chrome:
            getattr(self._chrome_undo_stack(), 'clear', lambda: None)()
        self._typed_seq = 0
        self._typed_redo_seq = 0
        self._typed_seq_stack = []
        self._typed_redo_stack = []
        self._typed_group_open = False

    def _clear_chrome_and_typed_redo(self) -> None:
        getattr(self._chrome_undo_stack(), 'clear_redo', lambda: None)()
        self._typed_redo_seq = 0
        self._typed_redo_stack = []
        # replace_spans emits textChanged before it pushes, so the
        # in-write refresh still sees an empty stack. Re-read after
        # the command is on the shared clock (Lead B7 / DXF Ctrl+Z).
        self._refresh_undo_redo_actions()

    def _clear_source_and_typed_redo(self) -> None:
        getattr(getattr(self, '_source_undo', None), 'clear_redo', lambda: None)()
        self._typed_redo_seq = 0
        self._typed_redo_stack = []
        self._clear_editor_redo()
        self._refresh_undo_redo_actions()

    def _clear_editor_redo(self) -> None:
        """Drop leftover QScintilla redo when a chrome push owns the clock.

        Scintilla has no redo-only clear. When the buffer has no undo
        left (the sketch-session leftover), ``SCI_EMPTYUNDOBUFFER``
        drops that redo. Remaining undo is left in place so a later
        typed group can still unwind; toolbar / keyboard redo then
        follow the shared clock, not ``isRedoAvailable``.
        """
        editor = getattr(self, '_editor', None)
        if editor is None:
            return
        redo = getattr(editor, 'isRedoAvailable', None)
        if not callable(redo) or not redo():
            return
        undo = getattr(editor, 'isUndoAvailable', None)
        if callable(undo) and undo():
            return
        send = getattr(editor, 'SendScintilla', None)
        empty = getattr(editor, 'SCI_EMPTYUNDOBUFFER', None)
        if not callable(send) or empty is None:
            return
        was = bool(getattr(self, '_sketch_history_guard', False))
        self._sketch_history_guard = True
        try:
            send(empty)
        finally:
            self._sketch_history_guard = was

    def _note_typed_history(self) -> None:
        """Stamp a typed QScintilla group on the shared clock (B7b)."""
        from PyQt6.QtCore import QTimer

        QTimer.singleShot(0, self._commit_typed_history)

    def _close_typed_group(self) -> None:
        if getattr(self, '_sketch_history_guard', False):
            return
        self._typed_group_open = False

    def _commit_typed_history(self) -> None:
        from kenforma.ui.undo_scope import next_history_seq

        if getattr(self, '_sketch_history_guard', False):
            return
        if self._source_command_matches(redo=False):
            return
        if not self._editor_history_available(redo=False):
            if self._typed_seq:
                self._typed_seq = 0
                self._typed_seq_stack = []
                self._refresh_undo_redo_actions()
            return
        getattr(getattr(self, '_source_undo', None), 'clear_redo', lambda: None)()
        getattr(self._chrome_undo_stack(), 'clear_redo', lambda: None)()
        self._typed_redo_seq = 0
        self._typed_redo_stack = []
        other = self._newer_peer_seq()
        new_group = (
            not self._typed_seq
            or other >= self._typed_seq
            or not getattr(self, '_typed_group_open', False))
        if new_group:
            if self._typed_seq:
                self._typed_seq_stack.append(self._typed_seq)
            self._typed_seq = next_history_seq()
        self._typed_group_open = True
        from PyQt6.QtCore import QTimer
        QTimer.singleShot(0, self._close_typed_group)
        if self._sketch_source_undo_active():
            self._sketch_undo_depth = 0
            self._sketch_redo_depth = 0
        self._refresh_undo_redo_actions()

    def _newer_peer_seq(self) -> int:
        other = 0
        stack = getattr(self, '_source_undo', None)
        peek = getattr(stack, 'peek_undo', None)
        source = peek() if callable(peek) else None
        other = max(other, int(getattr(source, 'seq', 0) or 0))
        chrome = self._chrome_undo_stack()
        peek_c = getattr(chrome, 'peek_undo', None)
        cmd = peek_c() if callable(peek_c) else None
        return max(other, int(getattr(cmd, 'seq', 0) or 0))

    def _apply_typed_editor_step(self, *, redo: bool = False) -> bool:
        """One QScintilla step that must not restamp or clear chrome redo."""
        from kenforma.ui.undo_scope import apply_editor_redo, apply_editor_undo

        apply = apply_editor_redo if redo else apply_editor_undo
        self._sketch_history_guard = True
        try:
            if not apply(getattr(self, '_editor', None)):
                return False
        finally:
            self._sketch_history_guard = False
        if redo:
            if self._typed_seq:
                self._typed_seq_stack.append(self._typed_seq)
            self._typed_seq = self._typed_redo_seq
            self._typed_redo_seq = (
                self._typed_redo_stack.pop() if self._typed_redo_stack else 0)
        else:
            if self._typed_redo_seq:
                self._typed_redo_stack.append(self._typed_redo_seq)
            self._typed_redo_seq = self._typed_seq
            self._typed_seq = (
                self._typed_seq_stack.pop() if self._typed_seq_stack else 0)
        # The buffer change refreshed the actions before the typed seq
        # moved; Redo now gates on that seq, so refresh again.
        self._refresh_undo_redo_actions()
        return True

    def _reset_document_tree_state(self) -> None:
        """Drop feature-name chrome before a different document loads.

        One helper. Every different-document opener goes through it
        (#3186 / GPU N3): File → New, File → Close, and every open
        path below. File → New and Close call it, then
        ``viewport.clear`` → ``FeatureTreePanel.clear``, which calls
        :meth:`~kenforma.ui.feature_tree.FeatureTreePanel.reset_document_state`
        again. Every open goes through :meth:`_load_file` and calls it
        when the path is not the file already open:

        * File → Open (``open_document``)
        * Open Recent (``_open_recent``)
        * command line / cold start (``_open_hour_path_file``, from
          ``KenformaApplication._open_startup_document``)
        * Ctrl+K / command palette (the Open action, harvested recent
          rows, and the hour-path sample / bracket / drawing rows)
        * assembly Open (``_open_instance``)

        A sitting sketch is the same kind of chrome. Open of a
        different file must leave it, or ``load_part`` would keep the
        previous camera (#3182 / GPU N3). A reload of the path already
        open does not call this helper, so a mid-sketch Run still sits.

        An active section is the same kind of chrome. Open of a
        different file must drop it, or ``load_part`` would re-apply
        the previous cut (#3214 F3). A reload of the path already
        open does not call this helper, so F5 still keeps the cut.

        The warm-start document token is reminted here so a later
        Assembly cannot inherit the previous document's seed.

        Crash-recovery files (``unsaved_*.kenforma``) have no separate
        opener: File → Open of one is ``_load_file``, the same as any
        other path. Open Recent is ``_open_recent`` → ``_load_file``.
        Both reset here when the path is not the file already open.

        There is no drag-and-drop opener. Expansion is row state, not
        a name map; the tree helper collapses it. The window's
        selected-feature name is cleared here because a gizmo drag
        looks the feature up by that name on whatever part is loaded.
        The selected mate and instance names are the same kind of
        chrome: ``_restore_mate_selection`` and
        ``_restore_instance_selection`` re-select by name after an
        assembly run, so a ``bolt`` picked in assembly A would light
        up in assembly B. A reload of the path already open does not
        call this helper, so that rerun still restores its own pick.
        """
        self._selected_feature_name = ''
        self._sitting_sketch_node = None
        self._selected_mate_name = ''
        self._selected_instance_name = ''
        from kenforma.ui.sketch_normal_to import (
            persist_user_sketch_visibility,
            switch_document_visibility,
        )
        viewport = getattr(self, '_viewport', None)
        persist_user_sketch_visibility(
            self, key=getattr(viewport, '_visibility_doc_key', None))
        import uuid as _uuid
        self._warm_document_id = _uuid.uuid4().hex
        switch_document_visibility(self, persist=False)
        viewport = getattr(self, '_viewport', None)
        if viewport is None:
            return
        if hasattr(viewport, '_focused_feature'):
            viewport._focused_feature = None
        arm = getattr(viewport, 'arm_camera_fit', None)
        if callable(arm):
            arm()
        if getattr(viewport, 'sketch_plane', None) is not None:
            self._exit_sketch()
        clearer = getattr(viewport, 'clear_section', None)
        if callable(clearer):
            clearer()
        tree = getattr(viewport, '_feature_tree_widget', None)
        reset = getattr(tree, 'reset_document_state', None)
        if callable(reset):
            reset()

    def _write_file(self, path: Path, *, modal: bool = True) -> Optional[str]:
        """Write the editor to ``path``. The one save Ctrl+S uses.

        Returns the error text when the write fails, or None on
        success. ``modal`` is Ctrl+S's report, a dialog. Run passes
        false: Auto-run fires on every pause in typing, and a dialog
        there would block the window. The same write, either way —
        clear dirty and refresh the title when this path is the open
        document.
        """
        from kenforma.ui.error_panel_sync import should_rearm_or_save
        # Closing: refuse the write. None is also the success
        # return; callers after Discard must not treat this as a save.
        if not should_rearm_or_save(self):
            return None
        try:
            path.write_text(self._editor.text(), encoding='utf-8')
        except OSError as e:
            if modal:
                QMessageBox.critical(self, 'Save Error', str(e))
            return str(e)
        if path == self._file_path:
            self._dirty = False
            self._update_title()
            from kenforma.ui.sketch_normal_to import persist_user_sketch_visibility
            persist_user_sketch_visibility(self)
        self._refresh_insert_actions()
        return None

    def _confirm_discard(self) -> bool:
        if not self._dirty:
            return True
        reply = QMessageBox.question(
            self, 'Unsaved Changes',
            'Save changes before continuing?',
            QMessageBox.StandardButton.Save    |
            QMessageBox.StandardButton.Discard |
            QMessageBox.StandardButton.Cancel,
        )
        if reply == QMessageBox.StandardButton.Save:
            self.save_document()
            return not self._dirty
        return reply == QMessageBox.StandardButton.Discard

    # ── Autosave ──────────────────────────────────────────────────────────────

    def _autosave(self):
        """Write the current content to the active path. Nothing else.

        **No commit.** Andrew's decision of 2026-09-09, and the same one
        that took the commit out of ``closeEvent`` in #274: no automatic
        git commits anywhere. This used to end with
        ``_git_commit('autosave', path)``, so every debounced run added
        a commit to whatever repository the open file happened to be in.

        The save itself stays, and is the whole point of autosave — work
        is not lost because it is on disk, not because it is in a commit
        nobody asked for.
        """
        from kenforma.ui.error_panel_sync import should_rearm_or_save
        if not should_rearm_or_save(self):
            return
        text = self._editor.text()
        if self._file_path is None:
            # Untitled. A saved document may be emptied on purpose;
            # a recovery file may not be created empty. Clearing the
            # editor drops the recovery file rather than truncating
            # it to zero bytes. The suggested Save name stays.
            if not text:
                recorded = self._recovery_file
                self._unlink_recorded(recorded)
                self._recovery_file = None
                if self._temp_path is not None and self._temp_path != recorded:
                    self._unlink_recorded(self._temp_path)
                return
            if self._temp_path is None:
                self._new_temp_file(text)
                return
            written = self._write_recovery(self._temp_path, text)
            self._temp_path = written
            self._recovery_file = written
            return
        try:
            self._file_path.write_text(text, encoding='utf-8')
        except OSError:
            return

    # ── Git integration ───────────────────────────────────────────────────────

    def _git_repo(self, path: Optional[Path]) -> Optional[Path]:
        """Walk up from path to find the nearest .git directory."""
        if path is None:
            return None
        check = path.parent
        for _ in range(10):
            if (check / '.git').exists():
                return check
            parent = check.parent
            if parent == check:
                break
            check = parent
        return None

    def _require_saved_for_commit(self) -> bool:
        """False, and a warning, when the document has never been saved.

        The recovery file lives in the cache, not in the designs
        repository. Committing it is a silent no-op or "Not inside a
        git repository." The document has to be saved first.
        """
        if self._file_path is not None:
            return True
        QMessageBox.warning(
            self, 'Git', 'Save the document before committing.')
        return False

    def _named_commit(self):
        """
        Ctrl+Shift+G — single-line commit message prompt.
        Saves first, then commits with the provided message.

        The only thing in this window that commits.
        """
        if not self._require_saved_for_commit():
            return
        msg, ok = QInputDialog.getText(
            self, 'Commit', 'Commit message:'
        )
        if not ok or not msg.strip():
            return
        self._autosave()
        path = self._active_path()
        repo = self._git_repo(path)
        if repo is None:
            return

        # One commit, always. This used to check whether the last commit
        # was an 'autosave' and amend it if so — a way of absorbing the
        # automatic commits autosave made, so a named commit did not sit
        # on top of a pile of them. Autosave does not commit any more
        # (Andrew, 2026-09-09), so there is nothing to absorb, and
        # amending would now rewrite whatever the author committed last.
        subprocess.run(
            ['git', 'add', str(path)],
            cwd=repo, capture_output=True
        )
        committed = subprocess.run(
            ['git', 'commit', '-m', msg.strip()],
            cwd=repo, capture_output=True, text=True,
            encoding='utf-8', errors='replace',
        )

        # Report what git did, not what was asked for. Committing an
        # unchanged file exits non-zero with "nothing to commit" on
        # stdout, and this used to say "Committed: <message>" anyway --
        # so the one case where the user most needs to know their
        # message went nowhere looked exactly like success.
        if committed.returncode == 0:
            self._statusbar.show_message(f'Committed: {msg.strip()[:50]}')
        else:
            self._statusbar.show_error(
                f'Nothing committed: {_git_refusal(committed)}')

    def _commit_and_push(self):
        """Commit with a message, then push that commit's upstream.

        Menu only — no shortcut. The push runs only when ``git commit``
        returns 0, and only to the remote and branch from
        ``git rev-parse --abbrev-ref @{u}``. A missing upstream, a
        failed commit, and a failed push each refuse through
        :func:`_git_refusal` and do not say "Pushed".
        """
        if not self._require_saved_for_commit():
            return
        msg, ok = QInputDialog.getText(
            self, 'Commit & Push', 'Commit message:'
        )
        if not ok or not msg.strip():
            return
        self._autosave()
        repo = self._git_repo(self._active_path())
        if repo is None:
            QMessageBox.warning(self, 'Git', 'Not inside a git repository.')
            return

        upstream_cmd = subprocess.run(
            ['git', 'rev-parse', '--abbrev-ref', '@{u}'],
            cwd=repo, capture_output=True, text=True,
            encoding='utf-8', errors='replace',
        )
        upstream = (upstream_cmd.stdout or '').strip()
        if upstream_cmd.returncode != 0 or '/' not in upstream:
            self._statusbar.show_error(
                f'No upstream: {_git_refusal(upstream_cmd)}')
            return

        remote, branch = upstream.split('/', 1)
        answer = QMessageBox.question(
            self,
            'Commit & Push',
            f'Commit and push to {upstream}?',
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return

        path = self._active_path()
        subprocess.run(['git', 'add', str(path)],
                       cwd=repo, capture_output=True)
        committed = subprocess.run(
            ['git', 'commit', '-m', msg.strip()],
            cwd=repo, capture_output=True, text=True,
            encoding='utf-8', errors='replace',
        )
        # Push is gated on this return code alone. A non-zero commit
        # (nothing to commit, a hook, no identity) does not push.
        if committed.returncode != 0:
            self._statusbar.show_error(
                f'Nothing committed: {_git_refusal(committed)}')
            return

        result = subprocess.run(
            ['git', 'push', remote, f'HEAD:{branch}'],
            cwd=repo, capture_output=True, text=True,
            encoding='utf-8', errors='replace',
        )
        if result.returncode != 0:
            self._statusbar.show_error(
                f'Push failed: {_git_refusal(result)}')
            return
        self._statusbar.show_message(f'Pushed to {upstream}')

    def _show_git_log(self):
        """Show recent commit history in a simple dialog."""
        repo = self._git_repo(self._active_path())
        if repo is None:
            QMessageBox.information(self, 'Git Log',
                                    'Not inside a git repository.')
            return
        result = subprocess.run(
            ['git', 'log', '--oneline', '-20'],
            cwd=repo, capture_output=True, text=True,
            encoding='utf-8', errors='replace',
        )
        log = result.stdout.strip() or '(no commits yet)'
        QMessageBox.information(self, 'Git Log (last 20)', log)

    # ── Run pipeline ──────────────────────────────────────────────────────────

    def _on_text_changed(self):
        if not getattr(self, '_sketch_history_guard', False):
            self._note_typed_history()
        self._dirty = True
        self._update_title()
        self._refresh_undo_redo_actions()
        self._hide_overdefine_notice()
        # The geometry on screen is the last build. A check still
        # running is about to be wrong, and a finished report is no
        # longer the current revision. Kill the job and mark the list
        # stale. The following run asks again.
        checker = getattr(self, '_interference_checker', None)
        if checker is not None:
            running = bool(getattr(checker, 'is_running', False))
            panel = getattr(self, '_interference_panel', None)
            had_rows = panel is not None and getattr(panel, 'report', None) is not None
            if running or had_rows:
                self._invalidate_interference()
                mark = getattr(panel, 'mark_stale', None)
                if callable(mark):
                    mark(checker.revision)
            clearance_checker = getattr(self, '_clearance_checker', None)
            clearance_panel = getattr(self, '_clearance_panel', None)
            if clearance_checker is not None:
                clearance_running = bool(
                    getattr(clearance_checker, 'is_running', False))
                had_clearance = (
                    clearance_panel is not None
                    and getattr(clearance_panel, 'report', None) is not None
                )
                if clearance_running or had_clearance:
                    clearance_checker.invalidate()
                    cmark = getattr(clearance_panel, 'mark_stale', None)
                    if callable(cmark):
                        cmark(clearance_checker.revision)
        # Recovery is independent of Auto. The timer may not exist yet:
        # the editor is connected before _setup_timers runs.
        recovery = getattr(self, '_recovery_timer', None)
        from kenforma.ui.error_panel_sync import should_rearm_or_save
        if should_rearm_or_save(self):
            if recovery is not None and self._file_path is None:
                recovery.start(500)
            # Only auto-run if the Auto checkbox is checked
            if getattr(self, '_auto_run_cb', None) and self._auto_run_cb.isChecked():
                self._run_timer.start(500)

    def _autosave_untitled(self) -> None:
        """Write recovery after typing pauses, when there is no saved file.

        A save that landed during the pause is left alone: ``_autosave``
        would otherwise write the saved path with Auto off.
        """
        if self._file_path is not None:
            return
        self._autosave()

    def _run_debounced(self):
        """Auto-run. A named file is saved inside ``_run``, like Ctrl+S.

        No second write here — ``_autosave`` would write the same file
        again and would not clear the dirty flag. Untitled recovery
        stays on ``_recovery_timer``.
        """
        from kenforma.ui.error_panel_sync import should_rearm_or_save
        if not should_rearm_or_save(self):
            return
        self._run(solve=False)

    def _run_now(self):
        self._run_timer.stop()
        from kenforma.ui.error_panel_sync import should_rearm_or_save
        if not should_rearm_or_save(self):
            return
        self._run(solve=False)

    def _run_now_after_edit(self) -> None:
        """Rebuild after a source write. Auto off does not save.

        Arms the same no-save flag #3087 / #3183 / #3221 use. F5 and
        File → Open still call :meth:`_run_now` and write a dirty
        named file.
        """
        from kenforma.ui.error_panel_sync import apply_auto_sync_without_save
        apply_auto_sync_without_save(self)
        self._run_now()

    def _run_now_after_sketch_edit(self) -> None:
        """Rebuild after a sketch write. Auto off does not save.

        Delegates to :meth:`_run_now_after_edit`. Sketch call sites
        stay on this name so they do not collide with #3143.
        """
        self._run_now_after_edit()

    def _run_solve(self):
        self._run_timer.stop()
        self._run(solve=True)

    def _stop_error_panel_sync_timer(self) -> None:
        """Drop a pending Ctrl+Z re-run. F5 and a new document own the panel."""
        timer = getattr(self, '_error_panel_sync_timer', None)
        if timer is None:
            return
        try:
            timer.stop()
        except RuntimeError:
            pass

    def _run(self, solve: bool = False):
        status = getattr(self, '_statusbar', None)
        hold_gen = getattr(status, '_hold_generation', 0)

        def _release_status_hold():
            # A skipped or superseded Run must not leave the one-shot
            # tool-message hold for the next clean Run (#3175). A hold
            # armed *during* this Run (a mid-Run draw) bumps the
            # generation; do not drop that newer message.
            if getattr(status, '_hold_generation', 0) != hold_gen:
                return
            release = getattr(status, 'release_hold', None)
            if callable(release):
                release()

        stop = getattr(self, '_stop_error_panel_sync_timer', None)
        if callable(stop):
            stop()
        from kenforma.ui.pick_session import close_for_run
        close_for_run()
        from kenforma.ui.runner import run_editor_buffer
        source = self._editor.text()
        # Re-entrancy first. Consuming the no-save flag here would
        # drop an undo-sync flush that arrived during a live Run
        # (#3087). Undo/redo during that Run sets
        # ``_rerun_after_source_edit`` instead; F5 does not.
        # Do not release a hold here: a mid-Run tool message may have
        # just armed one (UI B1).
        if self._run_in_progress:
            self._refresh_undo_redo_actions()
            return
        # A new Run supersedes the last checked drawing, before any
        # skipped or empty-buffer return and before the runner pumps
        # events. Only an accepted rebuild that renders ok restores it.
        from kenforma.ui.drawing_check_panel import invalidate_check_basis
        invalidate_check_basis(self)
        # Consume before the empty-buffer return so that sync cannot
        # leak the no-save flag to the next F5 or Auto Run.
        from kenforma.ui.error_panel_sync import (
            consume_sync_without_save,
            should_rearm_or_save,
        )
        skip_save = consume_sync_without_save(self)
        if not should_rearm_or_save(self):
            # A skipped Run must not leave the previous result for
            # Import to announce as this rebuild.
            self._mate_result = None
            self._refresh_undo_redo_actions()
            _release_status_hold()
            return
        if not source.strip():
            # Undo to an empty buffer must not leave a stale header.
            self._mate_result = None
            panel = getattr(self, '_error_panel', None)
            clear = getattr(panel, 'clear', None)
            if callable(clear):
                clear()
            self._refresh_undo_redo_actions()
            _release_status_hold()
            return
        self._run_in_progress     = True
        self._run_cancel_requested = False
        # Set before the try so a crash later in the handler can still
        # mention a save that already failed.
        save_error = None

        try:
            # Before the runner. It pumps the event loop, and a clash
            # delivery arriving mid-solve must not paint the assembly
            # this run is about to replace. The save below can pump too.
            self._invalidate_interference()
            # A dirty named document: Ctrl+S first, then build. A clean
            # one already matches the disk — File → Open and a second F5
            # must not write it back (read-only files, CRLF, mtime).
            # The build still uses the editor buffer when the save fails.
            # Untitled: no save and no Save As. source= runs the editor
            # buffer. The runner does not write the file either way.
            from kenforma.ui.error_panel_sync import should_rearm_or_save
            if (
                not skip_save
                and should_rearm_or_save(self)
                and self._file_path is not None
                and self._dirty
            ):
                save_error = self.save_document(modal=False)
            # Same runner configuration as before: default solves, this
            # window's cancel callback. run_editor_buffer passes
            # build_idle_sketches=True; a default KenformaRunner leaves
            # it off. After a successful exec the helper builds each
            # uncalled @part.sketch once, off the feature tree. The
            # click reads that map; it does not build.
            # Prepare's budget is max(300 s, 4 × this). The worker
            # re-runs the same source, so this is the build it has to
            # cover, plus B-rep writes the GUI did not do.
            build_started = time.perf_counter()
            result = run_editor_buffer(
                source,
                file_path=None if self._file_path is None else str(
                    self._file_path),
                should_cancel=self._make_cancel_callback(),
                _warm_document_id=getattr(self, '_warm_document_id', None),
            )
            self._last_run_source = source
            self._interference_build_s = time.perf_counter() - build_started
            # A Ctrl+Z mid-Run changed the buffer. This result is for
            # the old source; do not paint it as current (ok over bad).
            if self._editor.text() != source:
                panel = getattr(self, '_error_panel', None)
                mark = getattr(panel, 'mark_stale', None)
                if callable(mark):
                    mark()
                self._rerun_after_source_edit = True
            else:
                self._statusbar.update_from_result(result)
                self._error_panel.show_result(result)
                # Sitting uncalled sketches are idle: they never join
                # sketch_results, so Run can print OK while the canvas
                # still has leftover DOF. Replace that leftover OK with
                # the same sentence the canvas / ``dof_remaining_status``
                # use. A held tool summary is not OK, so it stays.
                if getattr(self._viewport, 'sketch_plane', None) is not None:
                    try:
                        current = str(self._statusbar._msg_label.text() or '')
                    except (AttributeError, RuntimeError, TypeError):
                        current = ''
                    if current == 'OK':
                        self._apply_current_sketch_status()
            # Any runner-driven panel update means a pending shader-error
            # display (if any) is no longer the most recent thing in the
            # panel. The next shader-compile-succeeded signal therefore
            # shouldn't clear an unrelated runtime result.
            self._shader_error_active = False
            # Kernel #3001 N7: a later Run owns the panel. Leave the
            # FeatureBuildError flag off so a successful reload does
            # not wipe a runtime sentence.
            self._build_error_active = False
            # Every Run of the same document keeps the camera once a
            # solid has been framed, part or assembly. File → New
            # does not count: it frames an empty document and leaves
            # the flag clear, so the first Run with geometry still
            # fits. Rollback and suppress rebuild through here.
            keep_camera = bool(getattr(
                self._viewport, 'document_camera_fitted', False))
            if result.assembly is not None:
                # The clash query is not on this path. The tree loads
                # unmarked; the pool fills the same panel and the same
                # marks as pairs arrive. clash_report=None is that load.
                self._viewport.load_assembly(
                    result.assembly,
                    solve_result=result.assembly_solve_result,
                    clash_report=None,
                    keep_camera=keep_camera,
                )
                self._restore_mate_selection()
                self._restore_instance_selection()
                self._schedule_interference(
                    result.assembly, announce=bool(result.success))
            elif result.part is not None:
                self._last_part = result.part
                if result.success:
                    self._sketch_run = result
                    self._sketch_run_source = source
                # First open and New frame at the iso. A later Run /
                # F5 of the same document keeps the user's camera.
                # #2658 keeps this keep_camera guard. Skip the
                # "… built; viewport preview unavailable" omit for
                # face-ops when this run refused — the compiler
                # records that notice for every
                # VIEWPORT_UNAVAILABLE_BY_KIND node in the tree.
                self._set_face_op_omit_skip(result)
                self._viewport.load_part(result.part, keep_camera=keep_camera)
                self._update_interference(None, has_assembly=False)
            else:
                self._update_interference(None, has_assembly=False)
            if getattr(self, '_fit_after_rebuild', False):
                self._fit_after_rebuild = False
                fit = getattr(self._viewport, 'fit_view', None)
                if callable(fit):
                    fit()
            # A highlight is geometry resolved against the run it came
            # from, and neither load_part nor load_assembly drops it —
            # they reset the selection and leave the face. So the window
            # drops it here, on both sides: the widget's, and its own
            # memo of what is lit, which otherwise skips the next
            # identical request as "already up" against a scene that is
            # no longer showing it.
            self._clear_highlight()
            self._update_named_faces(result)
            self._update_feature_dag(result)
            self._update_configurations(result)
            self._update_explode_views(result)
            self._update_pmi(result)
            self._update_presentation(result)
            reapply = getattr(self, '_reapply_sketch_entry_isolation', None)
            if callable(reapply):
                reapply()
            if getattr(self._viewport, 'sketch_plane', None) is not None:
                self._refresh_overlay_lines()
                self._refresh_sketch_on_plane_actions()
            from kenforma.ui.sketch_normal_to import apply_idle_sketch_visibility
            apply_idle_sketch_visibility(self)
            self._update_mate_distance(result)
            # Mate mode reads its instances and its "before" solve from
            # the run on screen, so a mate is always previewed against
            # what the user is actually looking at.
            self._mate_result = result
            if result.success:
                self._render_drawing_preview(getattr(result, 'drawing', None))
                self._warn_about_unbuilt(result)
                self._report_edit_debug(result)
            else:
                self._report_failed_feature(result)
                # A failed run leaves the last-good sheet on screen, but
                # the Check Drawing dock must not keep certifying it.
                from kenforma.ui.drawing_check_panel import invalidate_check_basis
                invalidate_check_basis(self)
            self.run_result_ready.emit(result)
            if result.success:
                self._maybe_complete_hour_path_drawing()
            if save_error and self._file_path is not None:
                # After every other status update, so a successful build
                # does not replace the reason the save failed.
                self._statusbar.show_error(
                    f"Couldn't save {self._file_path.name}: {save_error}. "
                    f"Built from the editor.")
        except Exception as e:
            # Deliberately broad: this is the top-level event handler for the
            # Run button. The KenformaRunner already converts user .kenforma
            # errors into RunResult.errors; anything that escapes here is a
            # bug in kenforma itself (viewport load, status bar update, etc.).
            # We surface it to the user instead of crashing the GUI.
            import logging
            logging.getLogger('kenforma.mainwindow').exception(
                "Unhandled exception in Run handler",
            )
            # Nothing built is fresh after a crashed run: no clean check.
            try:
                from kenforma.ui.drawing_check_panel import (
                    invalidate_check_basis,
                )
                invalidate_check_basis(self)
            except Exception:  # noqa: BLE001 — never mask the original
                logging.getLogger('kenforma.mainwindow').exception(
                    "Drawing check invalidation failed")
            message = str(e)
            if save_error and self._file_path is not None:
                message = (
                    f"{message} Couldn't save {self._file_path.name}: "
                    f"{save_error}. Built from the editor."
                )
            if self._editor.text() != source:
                panel = getattr(self, '_error_panel', None)
                mark = getattr(panel, 'mark_stale', None)
                if callable(mark):
                    mark()
                self._rerun_after_source_edit = True
            else:
                self._statusbar.show_error(message)
                self._error_panel.show_error(message)
            # Same rationale as the success path above.
            self._shader_error_active = False
            self._build_error_active = False
            panel = getattr(self, '_interference_panel', None)
            checking = (
                panel is not None
                and getattr(panel, 'is_checking', False)
            )
            finished = (
                panel is not None
                and getattr(panel, 'report', None) is not None
            )
            if checking or finished:
                self._invalidate_interference()
                mark = getattr(panel, 'mark_stale', None)
                if callable(mark):
                    mark()
        finally:
            # Always clear the in-progress flag so the next Run button click
            # works, even if an exception escaped the body above. The
            # cancel-requested flag is reset at the start of each run().
            # The hold is consumed by ``update_from_result`` when that
            # ran; this covers stale-buffer, exception, and any other
            # path that never reached it.
            _release_status_hold()
            self._run_in_progress = False
            if getattr(self, '_rerun_after_source_edit', False):
                self._rerun_after_source_edit = False
                from kenforma.ui.error_panel_sync import should_rearm_or_save
                if should_rearm_or_save(self):
                    sync = getattr(
                        self, '_sync_error_panel_after_source_edit', None)
                    if callable(sync):
                        sync()
            # A .kendraw run can enable a part action (Export STEP, a)
            # sketch tool). Put the drawing tags back. Outside a drawing
            # this is a no-op. Availability is the drawing's hit, so a
            # part run does not recompute it.
            from kenforma.ui.drawing_context import (
                reapply_drawing_suppression, refresh_verb_availability,
            )
            reapply_drawing_suppression(self)
            if getattr(self, '_drawing_context_on', False):
                import logging
                try:
                    refresh_verb_availability(self)
                except Exception:
                    logging.getLogger('kenforma.mainwindow').exception(
                        'drawing verb availability refresh failed')
            if (
                self._interference_deferred
                and not self._feature_tree_is_scrubbing()
            ):
                from PyQt6.QtCore import QTimer
                QTimer.singleShot(0, self._flush_deferred_interference)
            self._refresh_insert_actions()
            self._refresh_undo_redo_actions()

    def _warn_about_unbuilt(self, result) -> None:
        """Say which features the kernel did not build, after a good run.

        A part using a boolean runs,
        appears in the viewport and looks finished; the first thing to
        disagree is STEP export, which raises. That is the wrong moment
        to find out — an hour of modelling, and the refusal arrives at
        the point the user is handing the file to someone else.

        On the **success** path only, and as a warning rather than an
        error: the run did succeed, the syntax is accepted, and the
        rest of the part is real. Overwriting a failed run's errors
        with this would hide the thing the user actually has to fix
        first.
        """
        from kenforma.ui.unbuilt import notice, unbuilt_in_result

        subject = 'assembly' if getattr(result, 'assembly', None) is not None \
            else 'part'
        message = notice(unbuilt_in_result(result), subject=subject)
        if message:
            self._error_panel.show_warning([message])

    def _clear_edit_debug(self) -> None:
        """Drop the last rebuild snapshot.

        New / close / open must not compare two different files. The
        next successful part run becomes the new "before".
        """
        self._edit_debug_snapshot = None
        self._edit_debug_report = None
        self._edit_debug_jump = None
        self._apply_edit_debug_tree(None)

    def _report_edit_debug(self, result) -> None:
        """DeCAD prefix report on the success path.

        Status bar sentence plus marks on first-divergence / silent-
        interior rows. A click on either jumps to that feature. No
        comic strip.

        Assemblies are out of scope (one part, one tree). A first run
        after a clear is quiet. The notice is not a warning: the run
        succeeded, and overwriting ``_warn_about_unbuilt`` would hide
        the thing the user has to fix first.
        """
        from kenforma.ui.edit_debug import notice, report_rebuild

        part = getattr(result, 'part', None)
        if getattr(result, 'assembly', None) is not None:
            self._edit_debug_snapshot = None
            self._edit_debug_report = None
            self._edit_debug_jump = None
            self._apply_edit_debug_tree(None)
            return
        report, self._edit_debug_snapshot = report_rebuild(
            self._edit_debug_snapshot, part)
        message = notice(report)
        status = self._statusbar._msg_label.text()
        hold_error = bool(getattr(self._statusbar, '_hold_error', False))
        if (
            message
            and not hold_error
            and not status.startswith('✗ ')
            and 'Create dimension: not created' not in status
        ):
            self._statusbar.show_message(message)
        self._apply_edit_debug_tree(report)

    def _report_failed_feature(self, result) -> None:
        """DeCAD failed-feature mark on the error path.

        The first feature a run error names is the symptom. The last
        successful prefix report's silent-interior row, when it is a
        different name, is the cause. Overlay the red mark; do not
        discard the snapshot — the next good run still diffs against
        the last good tree. Assemblies stay out of scope.
        """
        from kenforma.ui.edit_debug import (
            failed_feature_name, failed_notice, known_feature_names,
            row_marks, with_failed_mark,
        )

        if getattr(result, 'assembly', None) is not None:
            return
        part = getattr(result, 'part', None) or getattr(self, '_last_part', None)
        names = known_feature_names(part, self._edit_debug_snapshot)
        failed = failed_feature_name(
            getattr(result, 'errors', None),
            getattr(result, 'exception', None),
            names=names,
        )
        if not failed:
            return
        self._edit_debug_jump = failed
        marks = with_failed_mark(row_marks(self._edit_debug_report), failed)
        tree = getattr(self._viewport, '_feature_tree_widget', None)
        if tree is not None:
            tree.set_edit_marks(marks)
        message = failed_notice(failed, self._edit_debug_report)
        if message:
            self._statusbar.show_message(message)
        setter = getattr(self._statusbar, 'set_message_clickable', None)
        if callable(setter):
            setter(True)

    def _apply_edit_debug_tree(self, report) -> None:
        """Paint the report onto the tree the author is already looking at."""
        from kenforma.ui.edit_debug import jump_target, row_marks

        self._edit_debug_report = report
        self._edit_debug_jump = jump_target(report)
        tree = getattr(self._viewport, '_feature_tree_widget', None)
        if tree is not None:
            tree.set_edit_marks(row_marks(report))
        clickable = bool(self._edit_debug_jump and report is not None)
        setter = getattr(self._statusbar, 'set_message_clickable', None)
        if callable(setter):
            setter(clickable)

    def _on_edit_mark_activated(self, name: str) -> None:
        """A DeCAD mark was clicked or activated — focus that row."""
        self._focus_feature(name)

    def _jump_to_edit_debug_feature(self) -> None:
        """Status-bar click: the failed feature, or first-divergence."""
        self._focus_feature(self._edit_debug_jump)

    def _focus_feature(self, name: str) -> None:
        """Select ``name`` in the tree and frame it in the viewport.

        The DeCAD jump. Tree without a camera is still a jump; a
        missing name is a no-op.
        """
        if not name:
            return
        viewport = getattr(self, '_viewport', None)
        if viewport is not None and hasattr(viewport, 'focus_feature'):
            viewport.focus_feature(name)
            return
        tree = getattr(viewport, '_feature_tree_widget', None)
        if tree is not None:
            tree.select_feature(name)

    # ── Export ────────────────────────────────────────────────────────────────

    def _with_wait_cursor(self, action):
        """Run ``action`` under the wait cursor; restore even on raise."""
        QApplication.setOverrideCursor(QCursor(Qt.CursorShape.WaitCursor))
        QApplication.processEvents()
        try:
            return action()
        finally:
            QApplication.restoreOverrideCursor()

    def _export_step_target(self):
        """The assembly in the viewport, else the last run part.

        An assembly leaves ``_last_part`` empty (or holding a leftover
        component). Export then has to prefer the viewport assembly so
        STEP writes located instances, not a single part.
        """
        viewport = getattr(self, '_viewport', None)
        assembly = (
            getattr(viewport, '_assembly', None) if viewport is not None
            else None)
        if assembly is not None:
            return assembly
        return getattr(self, '_last_part', None)

    def _confirm_export_overwrite(self, path: Path) -> bool:
        """Ask before writing over an existing file we just suffixed."""
        if not path.exists():
            return True
        answer = QMessageBox.question(
            self, 'Overwrite File',
            f'{path.name} already exists. Overwrite it?',
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        return answer == QMessageBox.StandardButton.Yes

    def _choose_export_path(self, title: str, suffix: str, filters: str,
                            target=None) -> Optional[Path]:
        """Save-dialog path with a default stem, suffix, and overwrite check.

        The native dialog confirms overwrite for the name the user
        typed. When we append ``suffix`` after the dialog, we confirm
        on that final name.
        """
        from kenforma.ui.export_path import (
            default_export_path, suffix_was_added, with_export_suffix,
        )
        stem = getattr(target, 'name', None) if target is not None else None
        start = str(default_export_path(self._export_dir(), stem, suffix))
        chosen, _ = QFileDialog.getSaveFileName(self, title, start, filters)
        if not chosen:
            return None
        final = with_export_suffix(chosen, suffix)
        if suffix_was_added(chosen, final) and not self._confirm_export_overwrite(
                final):
            return None
        return final

    def _export_step(self):
        # The package namespace, now that it re-exports the error types
        # (round seven). Reaching for them here used to raise ImportError
        # on every click, because kenforma.export's __all__ carried only
        # StepExporter and export_step; tests/test_ui_menu_imports.py
        # keeps every such import in this window resolvable.
        from kenforma.export import (
            export_step, ExportUnavailableError, ITARViolationError,
        )
        target = self._export_step_target()
        if target is None:
            QMessageBox.warning(self, 'Export', 'No part loaded. Run first.')
            return
        path = self._choose_export_path(
            'Export STEP', '.step',
            'STEP Files (*.step *.stp);;All Files (*)',
            target,
        )
        if path is None:
            return
        try:
            result = self._with_wait_cursor(lambda: export_step(target, path))
            if result.success:
                # Remember where exports go, separately from where
                # documents live — only on success, so a failed write to
                # an unwritable folder does not become the new default.
                self._remember_export_dir(Path(path))
                from kenforma.ui.export_path import export_written_message
                QMessageBox.information(
                    self, 'Export Complete',
                    export_written_message(
                        result.path, result.file_size_bytes),
                )
            else:
                QMessageBox.critical(self, 'Export Failed',
                                     '\n'.join(result.errors))
        except ITARViolationError as e:
            # Sibling of ExportUnavailableError, not a subclass, so it
            # needs its own arm — otherwise it escapes a Qt slot as a
            # traceback instead of telling the user why the export was
            # refused.
            QMessageBox.critical(self, 'Export Refused — Export Controlled',
                                 str(e))
        except ExportUnavailableError as e:
            QMessageBox.critical(self, 'Export Unavailable', str(e))

    def _export_iges(self):
        from kenforma.export import (
            export_iges, ExportUnavailableError, ITARViolationError,
        )
        target = self._export_step_target()
        if target is None:
            QMessageBox.warning(self, 'Export', 'No part loaded. Run first.')
            return
        path = self._choose_export_path(
            'Export IGES', '.igs',
            'IGES Files (*.igs *.iges);;All Files (*)',
            target,
        )
        if path is None:
            return
        try:
            result = self._with_wait_cursor(lambda: export_iges(target, path))
            if result.success:
                self._remember_export_dir(Path(path))
                from kenforma.ui.export_path import export_written_message
                QMessageBox.information(
                    self, 'Export Complete',
                    export_written_message(
                        result.path, result.file_size_bytes),
                )
            else:
                QMessageBox.critical(self, 'Export Failed',
                                     '\n'.join(result.errors))
        except ITARViolationError as e:
            QMessageBox.critical(self, 'Export Refused — Export Controlled',
                                 str(e))
        except ExportUnavailableError as e:
            QMessageBox.critical(self, 'Export Unavailable', str(e))

    def _import_path_for_source(self, path: Path) -> str:
        """Store a path relative to the open document when we can."""
        current = getattr(self, '_file_path', None)
        if current is None:
            return str(path)
        try:
            return str(Path(path).resolve().relative_to(
                Path(current).resolve().parent))
        except ValueError:
            return str(path)

    def _import_after_edit(self, edit, label: str) -> None:
        """Write the import call, rebuild, then announce only on success."""
        if not self._replace_feature_source(edit.text, label=label):
            return
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._dirty = True
        self._update_title()
        # A skipped or early-return Run must not announce the previous
        # rebuild as this import.
        self._mate_result = None
        QApplication.setOverrideCursor(QCursor(Qt.CursorShape.WaitCursor))
        QApplication.processEvents()
        try:
            self._run_now_after_edit()
        finally:
            QApplication.restoreOverrideCursor()
        result = getattr(self, '_mate_result', None)
        if result is not None and getattr(result, 'success', False):
            from kenforma.ui.import_emit import import_status_summary
            self._statusbar.show_message(
                import_status_summary(edit.summary, result))

    def _import_step(self):
        from kenforma.ui.import_emit import apply_import
        from kenforma.ui.picking import Refusal

        path, _ = QFileDialog.getOpenFileName(
            self, 'Import STEP', self._start_dir(),
            'STEP Files (*.step *.stp);;All Files (*)'
        )
        if not path:
            return
        stored = self._import_path_for_source(Path(path))
        edit = apply_import(self._editor.text(), stored)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        self._import_after_edit(edit, 'Import STEP')

    def _import_iges(self):
        from kenforma.ui.import_emit import apply_iges_import
        from kenforma.ui.picking import Refusal

        path, _ = QFileDialog.getOpenFileName(
            self, 'Import IGES', self._start_dir(),
            'IGES Files (*.igs *.iges);;All Files (*)'
        )
        if not path:
            return
        stored = self._import_path_for_source(Path(path))
        edit = apply_iges_import(self._editor.text(), stored)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        self._import_after_edit(edit, 'Import IGES')

    # ── View ──────────────────────────────────────────────────────────────────

    def _toggle_viewport(self):
        self._viewport.setVisible(not self._viewport.isVisible())

    def _reapply_main_splitter_policy(self) -> None:
        """Editor cannot collapse; viewport still can. Horizontal.

        ``restoreState`` writes the saved collapsible flag and
        orientation back over whatever we set at construction, so
        every restore ends by putting this policy back.
        """
        self._main_splitter.setOrientation(Qt.Orientation.Horizontal)
        # 240 is the drag floor. The pane's own hint is ~70
        # (KenformaEditor). An explicit minimum below a child's hint
        # replaces it; keep whichever is larger so a future wide child
        # cannot pin a fresh window to 240 by shrinking the central
        # widget. This is not the 560 px default: the handle can
        # still move down to 240. The viewport must not advertise a
        # 1000 px minimum, or a 1400 px window opens on this floor
        # and refuses a 320 px drag (#3039).
        floor = max(
            _EDITOR_PANE_MIN_WIDTH,
            self._left_pane.minimumSizeHint().width(),
        )
        self._left_pane.setMinimumWidth(floor)
        self._main_splitter.setCollapsible(0, False)

    def _apply_default_main_splitter(self) -> None:
        """The layout a new window uses. Both panes visible."""
        self._reapply_main_splitter_policy()
        self._editor_collapse_refused = False
        self._editor_pane_last_width = _EDITOR_PANE_DEFAULT_WIDTH
        self._left_pane.setVisible(True)
        self._viewport.setVisible(True)
        self._main_splitter.setSizes(
            [_EDITOR_PANE_DEFAULT_WIDTH, _EDITOR_PANE_DEFAULT_VIEWPORT])
        self._pending_splitter_state = None
        self._pending_editor_width = None
        self._fresh_splitter_default = True
        self._sync_code_editor_action()

    def _apply_pending_splitter_state(self) -> None:
        """Pin a saved editor width once the splitter has a real width.

        ``restoreState`` scales the blob to the current splitter width,
        so a saved 320 becomes ~402 in a 1400 px window. Apply the
        stored pixel width with ``setSizes`` instead.
        """
        splitter = getattr(self, '_main_splitter', None)
        if splitter is None or splitter.width() <= 0:
            return
        width = getattr(self, '_pending_editor_width', None)
        state = getattr(self, '_pending_splitter_state', None)
        if width is None and state is None:
            return
        from kenforma.ui.viewport import _VIEWPORT_MIN_WIDTH
        handle = splitter.handleWidth()
        if isinstance(width, int) and width >= _EDITOR_PANE_MIN_WIDTH:
            rest = splitter.width() - handle - width
            if rest >= _VIEWPORT_MIN_WIDTH:
                splitter.setSizes([width, rest])
                self._editor_pane_last_width = width
                self._pending_editor_width = None
                self._pending_splitter_state = None
                self._fresh_splitter_default = False
                return
        if state is None:
            self._pending_editor_width = None
            return
        self._left_pane.setMinimumWidth(0)
        splitter.setCollapsible(0, True)
        try:
            splitter.restoreState(state)
        finally:
            self._reapply_main_splitter_policy()
        self._pending_splitter_state = None
        self._pending_editor_width = None
        self._fresh_splitter_default = False
        sizes = list(splitter.sizes())
        if sizes and int(sizes[0]) <= 0:
            self._apply_default_main_splitter()
            return
        if sizes and int(sizes[0]) >= _EDITOR_PANE_MIN_WIDTH:
            self._editor_pane_last_width = int(sizes[0])

    def _ensure_fresh_editor_opening_width(self) -> None:
        """A fresh 1400 px window opens the editor at >= 480, not 365.

        ``setSizes([560, 840])`` scales down when the splitter is
        only ~1116 after the right dock. Without this the editor
        landed at 365 and the Box filter clipped (QA1 A1).
        """
        if not getattr(self, '_fresh_splitter_default', False):
            return
        splitter = getattr(self, '_main_splitter', None)
        if splitter is None or splitter.width() <= 0:
            return
        from kenforma.ui.viewport import _VIEWPORT_MIN_WIDTH
        handle = splitter.handleWidth()
        opening = _EDITOR_PANE_OPEN_WIDTH
        rest = splitter.width() - handle - opening
        if rest < _VIEWPORT_MIN_WIDTH:
            return
        sizes = list(splitter.sizes())
        if sizes and int(sizes[0]) >= opening:
            pass
        else:
            splitter.setSizes([opening, rest])
        self._pin_fresh_right_dock_width()
        self._fresh_splitter_default = False

    def _pin_fresh_right_dock_width(self) -> None:
        """Keep the right tab stack at ``_RIGHT_DOCK_DEFAULT_WIDTH`` (274).

        274 is the Hour path size hint. #3060 said ~284 for the
        leftover on main; this is that stack, not the leftover.
        """
        if not getattr(self, '_fresh_splitter_default', False):
            return
        dock = None
        for name in (
            '_hour_path_dock', '_named_face_dock', '_feature_dag_dock',
            '_jarvis_dock', '_pmi_dock', '_interference_dock',
            '_draft_analysis_dock',
            '_configuration_dock',
        ):
            candidate = getattr(self, name, None)
            if (candidate is None or candidate.isHidden()
                    or not candidate.isVisible() or candidate.x() < 0):
                continue
            dock = candidate
            break
        if dock is None:
            return
        self.resizeDocks(
            [dock], [_RIGHT_DOCK_DEFAULT_WIDTH], Qt.Orientation.Horizontal)

    def _restore_main_splitter_from_settings(self) -> None:
        """Put the saved splitter back, unless that would stick at zero.

        The minimum width is lifted only long enough to read the sizes
        the blob actually stored. With the minimum in force, Qt clamps
        a saved 0 up to 240 and the stuck layout would look legal.
        """
        settings = self._settings()
        raw_state = settings.value(_MAIN_SPLITTER_STATE_KEY, None)
        shown = _bool_setting(
            settings.value(_CODE_EDITOR_SHOWN_KEY, True), True)
        state = _byte_array_setting(raw_state)
        saved_width = _int_setting(
            settings.value(_MAIN_SPLITTER_EDITOR_WIDTH_KEY, None))
        if isinstance(saved_width, int) and saved_width >= _EDITOR_PANE_MIN_WIDTH:
            self._editor_pane_last_width = saved_width
        if raw_state is not None and state is None:
            self._apply_default_main_splitter()
            return
        if state is None:
            if not shown:
                self._left_pane.setVisible(False)
                self._fresh_splitter_default = False
                return
            self._fresh_splitter_default = True
            return
        self._left_pane.setMinimumWidth(0)
        self._main_splitter.setCollapsible(0, True)
        try:
            ok = bool(self._main_splitter.restoreState(state))
            sizes = list(self._main_splitter.sizes())
        except (TypeError, RuntimeError):
            ok = False
            sizes = []
        finally:
            self._reapply_main_splitter_policy()
        if not ok:
            self._apply_default_main_splitter()
            return
        left = int(sizes[0]) if sizes else 0
        right = int(sizes[1]) if sizes and len(sizes) > 1 else 0
        # A saved collapse is left at 0 with a real right pane. That
        # is not the pre-show scaled 320 (left > 0, under 240).
        if shown and left <= 0 and right > _EDITOR_PANE_MIN_WIDTH:
            self._apply_default_main_splitter()
            return
        if shown and left <= 0 and right <= 0:
            self._apply_default_main_splitter()
            return
        if shown and isinstance(saved_width, int) and (
                saved_width >= _EDITOR_PANE_MIN_WIDTH):
            self._pending_editor_width = saved_width
        if _splitter_sizes_are_unusable(sizes, shown):
            # restoreState succeeded. Before the first show, sizes()
            # can read under the 240 floor even when the blob is a
            # legal 320. Keep the blob for the first show; do not
            # treat this as a fresh default (that would force 480).
            self._pending_splitter_state = state
            self._fresh_splitter_default = False
            if shown:
                self._left_pane.setVisible(True)
            else:
                self._left_pane.setVisible(False)
            return
        if shown:
            self._left_pane.setVisible(True)
            if sizes and int(sizes[0]) >= _EDITOR_PANE_MIN_WIDTH:
                if self._pending_editor_width is None:
                    self._editor_pane_last_width = int(sizes[0])
            self._main_splitter.setSizes(
                [self._editor_pane_last_width, max(int(sizes[1]), 0)])
            self._fresh_splitter_default = False
        else:
            self._left_pane.setVisible(False)
            self._fresh_splitter_default = False

    def _editor_pane_has_real_width(self) -> bool:
        """Visible, and at least the minimum once the splitter is laid out.

        Before the window has a width, ``sizes()`` is the default
        widget size scaled down and is not a reason to uncheck the
        menu. A pane we did not hide counts as shown until then.
        """
        pane = getattr(self, '_left_pane', None)
        splitter = getattr(self, '_main_splitter', None)
        if pane is None or splitter is None or pane.isHidden():
            return False
        if splitter.width() < _EDITOR_PANE_MIN_WIDTH:
            return True
        sizes = splitter.sizes()
        if not sizes:
            return True
        return int(sizes[0]) >= _EDITOR_PANE_MIN_WIDTH

    def _sane_editor_width(self) -> int:
        """Last good width, else max(360, 40% of the splitter), never under the minimum."""
        last = int(getattr(self, '_editor_pane_last_width', 0) or 0)
        if last >= _EDITOR_PANE_MIN_WIDTH:
            return last
        total = self._main_splitter.width()
        if total <= 0:
            total = sum(self._main_splitter.sizes())
        share = int(total * 0.4) if total > 0 else 0
        return max(
            _EDITOR_PANE_MIN_WIDTH,
            _EDITOR_PANE_RESTORE_FLOOR,
            share,
        )

    def _remember_editor_width(self) -> None:
        if not self._editor_pane_has_real_width():
            return
        width = int(self._main_splitter.sizes()[0])
        if width >= _EDITOR_PANE_MIN_WIDTH:
            self._editor_pane_last_width = width

    def _sync_code_editor_action(self) -> None:
        action = getattr(self, '_code_editor_action', None)
        if action is None:
            return
        shown = self._editor_pane_has_real_width()
        if action.isChecked() == shown:
            return
        action.blockSignals(True)
        try:
            action.setChecked(shown)
        finally:
            action.blockSignals(False)

    def _on_main_splitter_moved(self, _pos: int, _index: int) -> None:
        self._fresh_splitter_default = False
        if self._editor_collapse_refused:
            self._sync_code_editor_action()
            return
        self._remember_editor_width()
        self._sync_code_editor_action()

    def _show_code_editor(self) -> None:
        self._editor_collapse_refused = False
        self._left_pane.setVisible(True)
        width = self._sane_editor_width()
        total = self._main_splitter.width()
        if total < width + 1:
            total = sum(self._main_splitter.sizes())
        if total < width + 1:
            total = width + _EDITOR_PANE_DEFAULT_VIEWPORT
        self._main_splitter.setSizes([width, max(total - width, 0)])
        self._editor_pane_last_width = width
        self._sync_code_editor_action()
        self._editor.setFocus()

    def _hide_code_editor(self) -> None:
        self._remember_editor_width()
        editor_focused = self._editor_is_focused()
        # Never leave both panes hidden. Ctrl+\ may have taken the
        # viewport already; hiding the editor then has to bring it back.
        if self._viewport.isHidden():
            self._viewport.setVisible(True)
        self._left_pane.setVisible(False)
        self._editor_collapse_refused = False
        self._sync_code_editor_action()
        if editor_focused:
            self._viewport.setFocus()

    def _on_code_editor_action(self, checked: bool = False) -> None:
        """View → Show Code Editor.

        Checking shows the pane at a real width. Unchecking hides it.
        A trigger while the pane is hidden, narrower than the minimum,
        or just refused a collapse to zero, shows it. The checkmark
        follows the pane, including when something else hides it.
        """
        if (self._editor_collapse_refused
                or not self._editor_pane_has_real_width()):
            self._show_code_editor()
            return
        if checked:
            self._show_code_editor()
            return
        self._hide_code_editor()

    def _save_main_splitter(self) -> None:
        """Remember the splitter and whether the editor was showing.

        Called only from the accept path of ``closeEvent``. Cancelling
        the close leaves the previous session's layout alone.
        """
        splitter = getattr(self, '_main_splitter', None)
        if splitter is None:
            return
        settings = self._settings()
        settings.setValue(_MAIN_SPLITTER_STATE_KEY, splitter.saveState())
        settings.setValue(
            _CODE_EDITOR_SHOWN_KEY, self._editor_pane_has_real_width())
        if self._editor_pane_has_real_width():
            width = int(splitter.sizes()[0])
        else:
            width = int(getattr(self, '_editor_pane_last_width', 0) or 0)
        if width >= _EDITOR_PANE_MIN_WIDTH:
            settings.setValue(_MAIN_SPLITTER_EDITOR_WIDTH_KEY, width)
        settings.sync()

    def showEvent(self, event):
        super().showEvent(event)
        # Layout has not run yet inside Show. Sync on the next turn,
        # once the splitter has its real width.
        first = not getattr(self, '_launch_focus_queued', False)
        self._launch_focus_queued = True
        QTimer.singleShot(0, self._sync_code_editor_action)
        QTimer.singleShot(0, self._apply_pending_splitter_state)
        QTimer.singleShot(0, self._ensure_fresh_editor_opening_width)
        # After those. setSizes / restoreState / resizeDocks can move
        # Qt's focus onto the StrongFocus viewport (or its GL child),
        # and Tab cannot recover — QScintilla consumes it. First show
        # only: unminimize must not yank the caret back from the 3D
        # view.
        if first:
            QTimer.singleShot(0, self._apply_launch_editor_focus)

    def _apply_launch_editor_focus(self) -> None:
        """Keep the caret in the editor after the first layout pass.

        The viewport and its GL child are StrongFocus. A saved hidden
        editor is left alone — the 3D view is then the first key.
        """
        editor = getattr(self, '_editor', None)
        pane = getattr(self, '_left_pane', None)
        if editor is None or pane is None:
            return
        try:
            if pane.isHidden() or not editor.isVisible():
                return
            editor.setFocus()
        except (AttributeError, RuntimeError, TypeError):
            return

    def eventFilter(self, obj, event):
        pane = getattr(self, '_left_pane', None)
        if (obj is pane and event.type() in (
                QEvent.Type.Show, QEvent.Type.Hide)):
            self._sync_code_editor_action()
        return super().eventFilter(obj, event)

    # ── Undo / redo (Tier 5) ──────────────────────────────────────────────────

    def _program_history_part(self, *, redo: bool = False):
        """Part whose program stack this direction reads.

        A part document is ``_last_part``. An assembly leaves that
        as the blank startup part, which cannot undo, and
        ``load_part`` would replace the assembly with that one
        component. The feature-tree component is tried first, then
        the other instances. Undo takes the first part with
        ``can_undo``. Redo takes the first with ``can_redo``. A
        tree part that can only redo must not hide another
        component's undo.
        """
        viewport = getattr(self, '_viewport', None)
        assembly = (
            getattr(viewport, '_assembly', None) if viewport is not None
            else None)
        if assembly is None:
            return getattr(self, '_last_part', None)
        tree = getattr(viewport, '_feature_tree_widget', None)
        tree_part = getattr(tree, '_part', None) if tree is not None else None
        parts = []
        if tree_part is not None:
            parts.append(tree_part)
        for inst in getattr(assembly, 'instances', ()) or ():
            part = getattr(inst, 'part', None)
            if part is not None and part not in parts:
                parts.append(part)
        want = 'can_redo' if redo else 'can_undo'
        for part in parts:
            if getattr(part, want, False):
                return part
        if getattr(assembly, want, False):
            return assembly
        return tree_part

    def _reload_program_part(self, part) -> None:
        """Re-upload after Edit ▸ Undo / Redo without moving the camera.

        An assembly stays an assembly. ``load_part`` would drop every
        other instance and frame that one component. The reload omits
        the solve result and the clash report so the viewport reuses
        the ones it already has for this assembly. The solids may
        have changed, so the clash dock is marked stale. The report
        stays on the tree.
        """
        viewport = self._viewport
        keep = bool(getattr(viewport, 'document_camera_fitted', False))
        assembly = getattr(viewport, '_assembly', None)
        if assembly is not None:
            viewport.load_assembly(assembly, keep_camera=keep)
            panel = getattr(self, '_interference_panel', None)
            mark = getattr(panel, 'mark_stale', None)
            if callable(mark):
                mark()
            clearance = getattr(self, '_clearance_panel', None)
            cmark = getattr(clearance, 'mark_stale', None)
            if callable(cmark):
                cmark()
            return
        self._load_part_reporting_build_errors(part, keep_camera=keep)

    def _load_part_reporting_build_errors(self, part, **kwargs) -> None:
        """``load_part`` with ``FeatureBuildError`` shown, not escaped.

        Run already catches it. Undo, redo, and File → New call
        ``load_part`` from a Qt slot, so the same error is written to
        the status line and the error panel here.
        """
        from kenforma.export.step import FeatureBuildError

        try:
            self._viewport.load_part(part, **kwargs)
        except FeatureBuildError as exc:
            message = str(exc)
            status = getattr(self, '_statusbar', None)
            if status is not None and hasattr(status, 'show_error'):
                status.show_error(message)
            panel = getattr(self, '_error_panel', None)
            show = getattr(panel, 'show_error', None)
            if callable(show):
                show(message)
            self._build_error_active = True
            return
        if getattr(self._viewport, '_sitting_gone', None):
            self._publish_sitting_gone()
        # Clear only a FeatureBuildError this helper posted. A runner
        # or script error, or a shader compile log, must stay.
        if (
            getattr(self, '_build_error_active', False)
            and not getattr(self, '_shader_error_active', False)
        ):
            panel = getattr(self, '_error_panel', None)
            clear = getattr(panel, 'clear', None)
            if callable(clear):
                clear()
        self._build_error_active = False

    def _sketch_source_undo_active(self) -> bool:
        """True while a sitting sketch owns Undo / Redo.

        A sketch being edited routes window Undo / Redo through the
        source / QScintilla stack, whether or not draw mode is on.
        ``sketch_draw_mode`` is only the left-button draw gesture.
        Feature-level ``Part._undo_stack`` stays off this path: a
        stroke or conflict-plate Remove already wrote through
        ``_write_sketch_source_edit``.
        """
        viewport = getattr(self, '_viewport', None)
        placed = getattr(viewport, 'sketch_plane', None)
        if placed is None:
            return False
        n, fn = getattr(self, '_sketch_entry_seq', (0, ''))
        if int(n or 0) < 1 or not fn:
            return True
        got = str(getattr(placed, 'sketch_function', '') or '')
        return fn == got

    def _source_command_matches(self, *, redo: bool = False) -> bool:
        stack = getattr(self, '_source_undo', None)
        editor = getattr(self, '_editor', None)
        if stack is None or editor is None:
            return False
        peek = getattr(stack, 'peek_redo' if redo else 'peek_undo', None)
        command = peek() if callable(peek) else None
        if command is None:
            return False
        field = 'before' if redo else 'after'
        return editor.text() == getattr(command, field, None)

    def _source_undo_available(self) -> bool:
        if self._source_command_matches(redo=False):
            return True
        return self._editor_history_available(redo=False)

    def _source_redo_available(self) -> bool:
        if self._source_command_matches(redo=True):
            return True
        return self._editor_history_available(redo=True)

    def _newest_history_kind(self, *, redo: bool = False):
        """Lead B7: undo highest seq; redo lowest seq (last undone)."""
        kind, _seq = self._history_step(redo=redo)
        return kind

    def _history_step(self, *, redo: bool = False):
        candidates = []
        if self._source_command_matches(redo=redo):
            stack = getattr(self, '_source_undo', None)
            peek = getattr(stack, 'peek_redo' if redo else 'peek_undo', None)
            source = peek() if callable(peek) else None
            if source is not None:
                src_seq = int(getattr(source, 'seq', 0) or 0)
                candidates.append(('source', src_seq))
        chrome = self._chrome_undo_stack()
        if chrome is not None:
            peek_c = getattr(chrome, 'peek_redo' if redo else 'peek_undo', None)
            chrome_cmd = peek_c() if callable(peek_c) else None
            ch_seq = int(getattr(chrome_cmd, 'seq', 0) or 0)
            if ch_seq:
                candidates.append(('chrome', ch_seq))
        typed = int(self._typed_redo_seq if redo else self._typed_seq)
        if typed and self._editor_history_available(redo=redo):
            candidates.append(('typed', typed))
        if not candidates:
            return None, 0
        pick = min(candidates, key=lambda row: row[1]) if redo else max(
            candidates, key=lambda row: row[1])
        return pick

    def _undo_newest_history(self, *, redo: bool = False) -> bool:
        kind = self._newest_history_kind(redo=redo)
        if kind == 'typed':
            if not self._apply_typed_editor_step(redo=redo):
                return False
            self._after_editor_buffer_history()
            return True
        if kind == 'source':
            if not self._source_undo_move(redo=redo):
                return False
            return True
        if kind == 'chrome':
            from kenforma.ui.undo_scope import (
                apply_chrome_redo, apply_chrome_undo,
            )
            apply = apply_chrome_redo if redo else apply_chrome_undo
            return bool(apply(self._chrome_undo_stack()))
        return False

    def _history_newer_than_sketch_floor(self) -> bool:
        if getattr(self, '_typed_seq', 0):
            return True
        if self._sketch_undo_depth > 0:
            return True
        kind, seq = self._history_step(redo=False)
        floor = int(getattr(self, '_sketch_floor_seq', 0) or 0)
        return bool(kind and seq > floor)

    def _sketch_floor_blocks_undo(self) -> bool:
        if not self._sketch_source_undo_active():
            return False
        if self._history_newer_than_sketch_floor():
            return False
        from kenforma.ui.undo_scope import SKETCH_UNDO_FLOOR
        status = getattr(self, '_statusbar', None)
        if status is not None:
            status.show_message(SKETCH_UNDO_FLOOR)
        self._refresh_undo_redo_actions()
        return True

    def _editor_history_available(self, *, redo: bool = False) -> bool:
        editor = getattr(self, '_editor', None)
        if editor is None:
            return False
        name = 'isRedoAvailable' if redo else 'isUndoAvailable'
        available = getattr(editor, name, None)
        if callable(available):
            return bool(available())
        return False

    def _apply_source_undo(self, *, redo: bool = False) -> bool:
        """One ``source_undo`` / QScintilla step. Not a third stack.

        ``source_undo_step`` consumes a matching ``SourceUndoStack``
        command when that stack exists. Otherwise this is the same
        ``apply_editor_undo`` / ``apply_editor_redo`` the editor-focus
        keyboard path already uses. The overlay is re-read from the
        file so a sitting sketch stays painted.
        """
        from kenforma.ui.editor import source_undo_step
        from kenforma.ui.undo_scope import (
            SKETCH_UNDO_FLOOR, apply_editor_redo, apply_editor_undo,
        )

        if self._sketch_source_undo_active():
            if not redo and self._sketch_undo_depth <= 0:
                status = getattr(self, '_statusbar', None)
                if status is not None:
                    status.show_message(SKETCH_UNDO_FLOOR)
                self._refresh_undo_redo_actions()
                return False
            if redo and self._sketch_redo_depth <= 0:
                self._refresh_undo_redo_actions()
                return False

        editor = getattr(self, '_editor', None)
        stack = getattr(self, '_source_undo', None)
        self._sketch_history_guard = True
        try:
            if source_undo_step(editor, stack, redo=redo):
                applied = True
            else:
                applied = (
                    apply_editor_redo(editor) if redo
                    else apply_editor_undo(editor))
        finally:
            self._sketch_history_guard = False
        if applied:
            if self._sketch_source_undo_active():
                if redo:
                    self._sketch_redo_depth = max(0, self._sketch_redo_depth - 1)
                    self._sketch_undo_depth += 1
                else:
                    self._sketch_undo_depth = max(0, self._sketch_undo_depth - 1)
                    self._sketch_redo_depth += 1
            self._after_source_history_step()
        return bool(applied)

    def _after_source_history_step(self) -> None:
        """Rebuild the overlay after a source undo/redo.

        Auto on still saves a dirty named file. Auto off arms the
        existing no-save flag so the rebuild does not write (#3183).
        """
        self._dirty = True
        self._update_title()
        self._refresh_overlay_lines()
        self._request_sitting_findings()
        bar = getattr(self, '_statusbar', None)
        if bar is not None:
            # Undo / redo drops a leftover Deleted clock hold so the
            # restored over-defined or DOF sentence can own the bar.
            stop = getattr(bar, '_stop_over_dof_timer', None)
            if callable(stop):
                stop()
            bar._hold_over_dof_until = None
            release = getattr(bar, 'release_hold', None)
            if callable(release):
                release()
        self._run_now_after_sketch_edit()
        self._apply_current_sketch_status()
        self._refresh_overlay_lines()
        self._refresh_relations_panel(keep_scope=True)
        self._refresh_undo_redo_actions()

    def _after_editor_buffer_history(self) -> None:
        """Editor buffer undo/redo: rebuild overlay when a sketch is sitting.

        ``load_part`` clears the overlay. Sketch-op undo already ends
        in :meth:`_after_source_history_step`. Typing zeroes the floor
        (#2602), so the same editor Ctrl+Z is a buffer step and used
        to only schedule the 150 ms error-panel Run, which left the
        overlay empty (Lead laptop on #3147).
        """
        if self._sketch_source_undo_active():
            self._after_source_history_step()
            return
        self._sync_error_panel_after_source_edit()

    def _feature_source_undo(self):
        """The shared stack, marked so Edit ▸ Undo consumes the write.

        Sketch strokes still push the unmarked stack so the sitting
        floor owns them after Exit Sketch. Extrude / Sweep / DXF /
        Hole / Shell / Suppress / Edit Feature / Datum plane /
        rounding / shell placement / Insert part / Sketch on
        plane go through :meth:`as_feature`.
        """
        stack = getattr(self, '_source_undo', None)
        mark = getattr(stack, 'as_feature', None)
        return mark() if callable(mark) else stack

    def _feature_source_history_available(self, *, redo: bool = False) -> bool:
        """True when the shared feature-write stack matches the buffer.

        Extrude, Sweep, DXF, and the other ``replace_spans`` writes
        push :attr:`_source_undo` with ``feature=True``. A matching
        top command means Edit ▸ Undo / viewport Ctrl+Z should rewind
        that write (file and model) instead of ``Part.undo``.
        Unmarked sketch strokes stay off this path.
        """
        stack = getattr(self, '_source_undo', None)
        editor = getattr(self, '_editor', None)
        if stack is None or editor is None:
            return False
        peek = getattr(stack, 'peek_redo' if redo else 'peek_undo', None)
        if not callable(peek):
            return False
        try:
            command = peek()
        except (AttributeError, RuntimeError, TypeError):
            return False
        if command is None or not getattr(command, 'feature', False):
            return False
        field = 'before' if redo else 'after'
        try:
            return editor.text() == getattr(command, field, None)
        except (AttributeError, RuntimeError, TypeError):
            return False

    def _source_undo_feature(self, *, redo: bool = False) -> bool:
        """A marked feature write undoes/redoes regardless of focus.

        Sitting-sketch strokes stay on the sketch floor. Outside a
        sitting sketch, Ctrl+Z / Ctrl+Shift+Z consume the same stack
        Edit ▸ Undo uses and rebuild so the file and the model move
        together.
        """
        if self._sketch_source_undo_active():
            return False
        if not self._feature_source_history_available(redo=redo):
            return False
        return bool(self._apply_source_undo(redo=redo))

    def _undo(self) -> None:
        """Undo the most recent *program* mutation on the current Part.

        In a sitting sketch this is one source / sketch-op step on
        the ``_write_sketch_source_edit`` stack, not ``Part.undo``,
        whether or not draw mode is on. Editor-applied feature writes
        (Extrude, Sweep, DXF, …) sit on the same ``_source_undo``
        stack: Edit ▸ Undo rewinds the file and rebuilds the model.
        Camera, docks, visibility and selection are chrome and are
        not on this stack — ``docs/decad-edit-debug-2026-09-13.md``.
        Edit ▸ Undo calls this. Viewport Ctrl+Z reaches this via
        :meth:`_undo_from_keyboard` (or :meth:`_source_undo_feature`
        first, when a marked feature write is on top).
        The 3D camera stays where it was, on a part and on an
        assembly.
        """
        if self._sketch_source_undo_active():
            viewport = getattr(self, '_viewport', None)
            session = getattr(viewport, '_draw_session', None)
            waiting_committed = (
                session is not None
                and getattr(session, 'line_chain_pending', lambda: False)()
                and getattr(session, 'draft', None) is None
                and bool(getattr(viewport, '_chain_committed', False))
            )
            if not waiting_committed:
                cancel = getattr(viewport, 'cancel_sketch_stroke', None)
                if callable(cancel) and cancel():
                    return
        if self._sketch_floor_blocks_undo():
            return
        if self._undo_newest_history(redo=False):
            return
        if self._sketch_source_undo_active():
            self._apply_source_undo()
            return
        if self._feature_source_history_available():
            self._apply_source_undo()
            return
        from kenforma.ui.undo_scope import apply_program_undo

        part = self._program_history_part()
        if not apply_program_undo(part):
            self._refresh_undo_redo_actions()
            return
        # Refresh the viewport with the rolled-back tree
        self._reload_program_part(part)
        self._reload_history_panels(part)
        self._refresh_undo_redo_actions()

    def _redo(self) -> None:
        """Re-apply the most recently undone program mutation."""
        if self._undo_newest_history(redo=True):
            return
        if self._sketch_source_undo_active():
            self._apply_source_undo(redo=True)
            return
        if self._feature_source_history_available(redo=True):
            self._apply_source_undo(redo=True)
            return
        from kenforma.ui.undo_scope import apply_program_redo

        part = self._program_history_part(redo=True)
        if not apply_program_redo(part):
            self._refresh_undo_redo_actions()
            return
        self._reload_program_part(part)
        self._reload_history_panels(part)
        self._refresh_undo_redo_actions()

    def _reload_history_panels(self, target) -> None:
        """Re-list docks after a program undo / redo.

        An assembly target refreshes the configuration list and
        leaves Named faces / Feature DAG empty (those docks are
        part-only). A Part refreshes all three.
        """
        if target is not None and getattr(target, 'instances', None) is not None:
            self._reload_named_faces(None)
            self._reload_feature_dag(None)
            self._reload_configurations(target)
            self._reload_explode_views(target)
            return
        self._reload_named_faces(target)
        self._reload_feature_dag(target)
        self._reload_configurations(target)
        self._reload_explode_views(target)

    def _editor_is_focused(self) -> bool:
        """True when Ctrl+Z should hit QScintilla, not the Part.

        The Edit menu does not ask this. Chrome widgets (the feature
        tree, docks) are not the editor: they go to the chrome stack
        when :meth:`_chrome_is_focused`. A toolbar Undo / Redo click
        must not steal this: see :meth:`_focus_widget_for_undo`.
        """
        from kenforma.ui.qt_alive import live_qt

        editor = live_qt(getattr(self, '_editor', None))
        if editor is None:
            return False
        try:
            focused = live_qt(self._focus_widget_for_undo())
            if focused is None:
                return False
            if focused is editor or editor.isAncestorOf(focused):
                return True
            return bool(editor.hasFocus())
        except (AttributeError, RuntimeError, TypeError):
            return False

    def _chrome_is_focused(self) -> bool:
        """True when Ctrl+Z should hit the chrome stack, not the Part.

        Feature tree (hide / ✓/✗), named-face dock, feature DAG.
        The editor and the GL viewport are not chrome: those stay
        QScintilla and Part. Conservative: unknown focus is Program
        so a stray widget cannot swallow viewport undo.
        """
        if self._editor_is_focused():
            return False
        focused = None
        try:
            focused = self._focus_widget_for_undo()
        except (AttributeError, RuntimeError, TypeError):
            focused = None
        for widget in self._chrome_focus_widgets():
            if widget is None:
                continue
            try:
                if widget.hasFocus():
                    return True
                if focused is not None and widget.isAncestorOf(focused):
                    return True
            except (AttributeError, RuntimeError, TypeError):
                continue
        return False

    def _chrome_focus_widgets(self):
        viewport = getattr(self, '_viewport', None)
        tree = getattr(viewport, '_feature_tree_widget', None)
        return (
            tree,
            getattr(self, '_named_face_dock', None),
            getattr(self, '_named_face_panel', None),
            getattr(self, '_feature_dag_dock', None),
            getattr(self, '_feature_dag_panel', None),
        )

    def _chrome_undo_stack(self):
        viewport = getattr(self, '_viewport', None)
        tree = getattr(viewport, '_feature_tree_widget', None)
        stack = getattr(tree, 'chrome_undo', None)
        if stack is not None and getattr(stack, 'on_push', None) is None:
            stack.on_push = self._clear_source_and_typed_redo
        return stack

    def _sync_error_panel_after_source_edit(self) -> None:
        """After editor undo or redo, the panel must match the source.

        Any source change from undo or redo marks an ``ok`` panel
        stale so it cannot keep saying the last Run is current, then
        coalesces to one Run after :data:`ERROR_PANEL_SYNC_MS`. A
        redo that brings a failed edit back used to skip the Run
        because the panel was no longer in error.

        During a live Run the flush would be dropped by the
        re-entry guard. Mark the in-flight result stale and restart
        after that Run finishes.
        """
        panel = getattr(self, '_error_panel', None)
        mark = getattr(panel, 'mark_stale', None)
        if callable(mark):
            mark()
        from kenforma.ui.error_panel_sync import (
            defer_resync_if_run_in_progress,
            mark_status_stale_like_panel,
            should_rearm_or_save,
        )
        mark_status_stale_like_panel(self)
        if not should_rearm_or_save(self):
            return
        if defer_resync_if_run_in_progress(self):
            return
        from PyQt6.QtCore import QTimer
        timer = getattr(self, '_error_panel_sync_timer', None)
        if timer is None:
            timer = QTimer(self)
            timer.setSingleShot(True)
            timer.setInterval(ERROR_PANEL_SYNC_MS)
            timer.timeout.connect(self._flush_error_panel_after_source_edit)
            self._error_panel_sync_timer = timer
        if not should_rearm_or_save(self):
            return
        timer.start()

    def _flush_error_panel_after_source_edit(self) -> None:
        # A flush that lands during a live Run must not call _run:
        # the re-entry guard would return, and consuming the no-save
        # flag there would lose Auto-off for the deferred re-sync.
        from kenforma.ui.error_panel_sync import (
            apply_auto_sync_without_save,
            defer_resync_if_run_in_progress,
            should_rearm_or_save,
        )
        if not should_rearm_or_save(self):
            return
        if defer_resync_if_run_in_progress(self):
            return
        # Auto off: a keystroke does not save, so undo/redo must not.
        # Auto on: main's Auto Run would save; this flush replaces it.
        apply_auto_sync_without_save(self)
        run = getattr(self, '_run_now', None)
        if callable(run):
            run()
        if self._sketch_source_undo_active():
            self._refresh_overlay_lines()

    def _history_from_editor_key(self, *, redo: bool = False) -> None:
        """Ctrl+Z / redo delivered to the editor widget.

        QScintilla accepts ShortcutOverride for Undo, so the window
        QAction never fires. :meth:`KenformaEditor.event` calls this
        on the real KeyPress instead. A real Ctrl+Z only reaches this
        widget when the editor has focus. Hardware full still missed
        the buffer when ``focusWidget()`` was None in an inactive
        window and ``_focus_widget_for_undo`` fell back to remembered
        viewport launch focus (#3043 / #3059; #3088).
        """
        self._history_key_from_editor = True
        try:
            if redo:
                self._redo_from_keyboard()
                return
            self._undo_from_keyboard()
        finally:
            self._history_key_from_editor = False

    def _history_key_arrived_on_editor(self) -> bool:
        """True while :meth:`_history_from_editor_key` is on the stack."""
        return bool(getattr(self, '_history_key_from_editor', False))

    def _undo_from_keyboard(self) -> None:
        """Ctrl+Z: newest source or chrome step, regardless of focus.

        Lead B7 / QA2 A1: one chronological history. A newer hide
        undoes before an older source write; tree, canvas, and
        editor focus do not pick the stack (#2772 split is gone).
        A sitting sketch with leftover sketch-op depth still uses
        :meth:`_apply_source_undo` even when the editor has focus
        (#3147). Typing zeroes that depth, so a later editor Ctrl+Z
        stays a buffer step (#2602).
        A chord that :meth:`KenformaEditor.event` already delivered
        stays a buffer step; do not re-ask ``focusWidget()``.
        """
        from kenforma.ui.undo_scope import (
            UndoScope, apply_chrome_undo, undo_target,
        )

        if self._cancel_active_triad():
            return
        floor = getattr(self, '_sketch_floor_blocks_undo', None)
        if callable(floor) and floor():
            return
        newest = getattr(self, '_undo_newest_history', None)
        if callable(newest) and newest(redo=False):
            return
        move = getattr(self, '_source_undo_move', None)
        if callable(move) and move(redo=False):
            sync = getattr(self, '_sync_error_panel_after_source_edit', None)
            if callable(sync):
                sync()
            return
        if self._source_undo_feature(redo=False):
            return

        from_editor = self._history_key_arrived_on_editor()
        target = undo_target(
            editor_focused=from_editor or self._editor_is_focused(),
            chrome_focused=(
                False if from_editor else self._chrome_is_focused()),
        )
        if target is UndoScope.EDITOR:
            if (self._sketch_source_undo_active()
                    and self._sketch_undo_depth > 0):
                self._apply_source_undo()
                return
            from kenforma.ui.editor import source_undo_step
            editor = getattr(self, '_editor', None)
            if source_undo_step(editor, getattr(self, '_source_undo', None)):
                self._after_editor_buffer_history()
                return
            if self._apply_typed_editor_step(redo=False):
                self._after_editor_buffer_history()
            return
        if target is UndoScope.CHROME:
            apply_chrome_undo(self._chrome_undo_stack())
            return
        self._undo()

    def _cancel_active_triad(self) -> bool:
        """Ctrl+Z while the triad is up cancels like Esc."""
        from kenforma.ui.triad_commit import MOVE_CANCELLED
        from kenforma.ui.triad_input import cancel_move

        host = getattr(self._viewport, '_triad_host', None)
        if host is None:
            host = getattr(self._viewport, '_gl_widget', None) or self._viewport
        session = getattr(host, '_triad_session', None)
        if session is None or not getattr(session, 'active', False):
            return False
        cancel_move(host)
        self._statusbar.show_message(MOVE_CANCELLED)
        try:
            host.update()
        except (AttributeError, RuntimeError):
            pass
        return True

    def _source_undo_move(self, *, redo: bool) -> bool:
        """Newest source command undoes/redoes regardless of focus."""
        from kenforma.ui.editor import source_undo_step

        editor = getattr(self, '_editor', None)
        stack = getattr(self, '_source_undo', None)
        if editor is None or stack is None:
            return False
        peek = getattr(stack, 'peek_redo' if redo else 'peek_undo', None)
        if not callable(peek):
            return False
        command = peek()
        if command is None:
            return False
        field = 'before' if redo else 'after'
        if editor.text() != getattr(command, field, None):
            return False
        sitting = getattr(self, '_sketch_source_undo_active', lambda: False)()
        feature = bool(getattr(command, 'feature', False))
        self._sketch_history_guard = True
        try:
            if not source_undo_step(editor, stack, redo=redo):
                return False
        finally:
            self._sketch_history_guard = False
        if sitting:
            if redo:
                self._sketch_undo_depth += 1
                self._sketch_redo_depth = max(0, self._sketch_redo_depth - 1)
            else:
                self._sketch_undo_depth = max(0, self._sketch_undo_depth - 1)
                self._sketch_redo_depth += 1
            self._after_source_history_step()
            return True
        # Feature writes (Sweep / DXF / Extrude) rebuild so the file
        # and the model move together. Unmarked source (a Move, a
        # failed fillet) only arms the deferred error-panel Run —
        # an immediate rebuild paints ok and breaks the stale pins.
        if feature:
            self._after_source_history_step()
            return True
        sync = getattr(self, '_sync_error_panel_after_source_edit', None)
        if callable(sync):
            sync()
        self._refresh_undo_redo_actions()
        return True

    def _redo_from_keyboard(self) -> None:
        """Ctrl+Shift+Z: the same split as :meth:`_undo_from_keyboard`.

        A sitting sketch with leftover redo depth uses
        :meth:`_apply_source_undo` even when the editor has focus
        (#3147).
        """
        from kenforma.ui.undo_scope import (
            UndoScope, apply_chrome_redo, undo_target,
        )

        newest = getattr(self, '_undo_newest_history', None)
        if callable(newest) and newest(redo=True):
            return
        move = getattr(self, '_source_undo_move', None)
        if callable(move) and move(redo=True):
            sync = getattr(self, '_sync_error_panel_after_source_edit', None)
            if callable(sync):
                sync()
            return
        if self._source_undo_feature(redo=True):
            return

        from_editor = self._history_key_arrived_on_editor()
        target = undo_target(
            editor_focused=from_editor or self._editor_is_focused(),
            chrome_focused=(
                False if from_editor else self._chrome_is_focused()),
        )
        if target is UndoScope.EDITOR:
            if (self._sketch_source_undo_active()
                    and self._sketch_redo_depth > 0):
                self._apply_source_undo(redo=True)
                return
            from kenforma.ui.editor import source_undo_step
            editor = getattr(self, '_editor', None)
            if source_undo_step(
                    editor, getattr(self, '_source_undo', None), redo=True):
                self._after_editor_buffer_history()
                return
            if self._apply_typed_editor_step(redo=True):
                self._after_editor_buffer_history()
            return
        if target is UndoScope.CHROME:
            apply_chrome_redo(self._chrome_undo_stack())
            return
        self._redo()

    def _on_focus_changed(self, old, now) -> None:
        """Toolbar Undo / Redo follow the focused pane."""
        from kenforma.ui.qt_alive import live_qt

        if getattr(self, '_closing', False) or live_qt(self) is None:
            return
        old = live_qt(old)
        now = live_qt(now)
        self._remember_undo_focus(old)
        self._remember_undo_focus(now)
        try:
            self._refresh_undo_redo_actions()
        except RuntimeError:
            return

    def _is_history_toolbar_widget(self, widget) -> bool:
        """True for Undo / Redo tool buttons and the command palette.

        Those widgets steal focus from the pane Undo should hit.
        Remembering the palette search field would undo the Part
        when Ctrl+K Undo runs after the editor had focus, and
        would hide Undo / Redo on each keystroke from the Part
        stack.

        Toolbar buttons are resolved fresh. A wrapper left over from
        ``populate_toolbar``'s ``clear()`` is not compared or walked.
        """
        from kenforma.ui.qt_alive import is_history_toolbar_widget, live_qt

        widget = live_qt(widget)
        if widget is None:
            return False
        pal = live_qt(getattr(self, '_command_palette', None))
        if pal is not None:
            try:
                if widget is pal or widget.window() is pal:
                    return True
            except (AttributeError, RuntimeError, TypeError):
                pass
        return is_history_toolbar_widget(self, widget)

    def _remember_undo_focus(self, widget) -> None:
        from kenforma.ui.qt_alive import live_qt

        widget = live_qt(widget)
        if widget is None or self._is_history_toolbar_widget(widget):
            return
        self._undo_focus_widget = widget

    def _focus_widget_for_undo(self):
        """Focus Undo should use: current, unless a history button stole it."""
        from kenforma.ui.qt_alive import live_qt

        try:
            current = live_qt(QApplication.focusWidget())
        except (AttributeError, RuntimeError, TypeError):
            current = None
        if current is not None and not self._is_history_toolbar_widget(current):
            return current
        return live_qt(getattr(self, '_undo_focus_widget', None))

    def _bind_editor_history_signals(self) -> None:
        """Document undo/redo availability, not a manual refresh schedule."""
        editor = getattr(self, '_editor', None)
        if editor is None:
            return
        for name in ('undoAvailable', 'redoAvailable'):
            signal = getattr(editor, name, None)
            if signal is not None and hasattr(signal, 'connect'):
                signal.connect(lambda *_: self._refresh_undo_redo_actions())

    def _bind_part_history(self, part) -> None:
        """Watch the part stack. ``Part._history_changed_hooks`` is internal."""
        old = getattr(self, '_history_bound_part', None)
        hook = self._on_part_history_changed
        if old is part:
            return
        if old is not None:
            hooks = getattr(old, '_history_changed_hooks', None)
            if isinstance(hooks, list):
                try:
                    hooks.remove(hook)
                except ValueError:
                    pass
        self._history_bound_part = part
        if part is None:
            return
        hooks = getattr(part, '_history_changed_hooks', None)
        if hooks is None:
            try:
                part._history_changed_hooks = []
                hooks = part._history_changed_hooks
            except (AttributeError, TypeError):
                return
        if not isinstance(hooks, list):
            return
        if hook not in hooks:
            hooks.append(hook)

    def _on_part_history_changed(self) -> None:
        if getattr(self, '_closing', False):
            return
        try:
            self._refresh_undo_redo_actions()
        except RuntimeError:
            return

    def _teardown_undo_focus_lifetime(self) -> None:
        """Drop focusChanged and Part hooks that would outlive this window."""
        self._undo_focus_widget = None
        unbind = getattr(self, '_bind_part_history', None)
        if callable(unbind):
            try:
                unbind(None)
            except (AttributeError, RuntimeError, TypeError):
                pass
        app = QApplication.instance()
        if app is None:
            return
        slot = getattr(self, '_on_focus_changed', None)
        if slot is None:
            return
        try:
            app.focusChanged.disconnect(slot)
        except (TypeError, RuntimeError):
            pass

    def _native_shortcut_text(self, action) -> str:
        from PyQt6.QtGui import QKeySequence

        if action is None:
            return ''
        sequences = []
        try:
            sequences = list(action.shortcuts())
        except (AttributeError, RuntimeError, TypeError):
            sequences = []
        if not sequences:
            try:
                shortcut = action.shortcut()
            except (AttributeError, RuntimeError, TypeError):
                shortcut = None
            if shortcut is not None:
                try:
                    if not shortcut.isEmpty():
                        sequences = [shortcut]
                except (AttributeError, RuntimeError, TypeError):
                    sequences = [shortcut]
        if not sequences:
            return ''
        return sequences[0].toString(QKeySequence.SequenceFormat.NativeText)

    def _history_step_name(self, *, redo: bool = False) -> str | None:
        """Label of the step ``_history_step`` will apply, if it has one.

        Undo names the newest seq, redo the oldest. A chrome step
        uses a label only when the command already has one; otherwise
        the tooltip stays the plain ``Undo (Ctrl+Z)`` / ``Redo (Ctrl+Y)``.
        """
        kind, _seq = self._history_step(redo=redo)
        if kind == 'chrome':
            chrome = self._chrome_undo_stack()
            peek_c = getattr(
                chrome, 'peek_redo' if redo else 'peek_undo', None)
            command = peek_c() if callable(peek_c) else None
            label = (
                getattr(command, 'label', None)
                if command is not None else None)
            if isinstance(label, str) and label.strip():
                return label.strip()
            return None
        if kind == 'typed':
            return None
        stack = getattr(self, '_source_undo', None)
        peek = getattr(stack, 'peek_redo' if redo else 'peek_undo', None)
        if callable(peek):
            try:
                command = peek()
            except (AttributeError, RuntimeError, TypeError):
                command = None
            label = getattr(command, 'label', None) if command is not None else None
            if isinstance(label, str) and label.strip():
                return label.strip()
        if kind is None:
            part = self._program_history_part(redo=redo)
            history = getattr(
                part, 'redo_history' if redo else 'undo_history', None)
            if history:
                label = history[-1]
                if isinstance(label, str) and label.strip():
                    return label.strip()
        return None

    def _apply_history_tooltips(self) -> None:
        undo_keys = self._native_shortcut_text(
            getattr(self, '_undo_key_action', None) or getattr(
                self, '_undo_action', None))
        redo_keys = self._native_shortcut_text(
            getattr(self, '_redo_key_action', None) or getattr(
                self, '_redo_action', None))
        undo_step = self._history_step_name(redo=False)
        redo_step = self._history_step_name(redo=True)
        menu_undo_tip = (
            f'Undo {undo_step}' if undo_step else f'Undo ({undo_keys})')
        menu_redo_tip = (
            f'Redo {redo_step}' if redo_step else f'Redo ({redo_keys})')
        if self._editor_is_focused():
            toolbar_undo_tip = f'Undo ({undo_keys})'
            toolbar_redo_tip = f'Redo ({redo_keys})'
        else:
            toolbar_undo_tip = menu_undo_tip
            toolbar_redo_tip = menu_redo_tip
        undo = getattr(self, '_undo_action', None)
        if undo is not None:
            undo.setToolTip(menu_undo_tip)
        redo = getattr(self, '_redo_action', None)
        if redo is not None:
            redo.setToolTip(menu_redo_tip)
        toolbar_undo = getattr(self, '_undo_toolbar_action', None)
        if toolbar_undo is not None:
            toolbar_undo.setToolTip(toolbar_undo_tip)
        toolbar_redo = getattr(self, '_redo_toolbar_action', None)
        if toolbar_redo is not None:
            toolbar_redo.setToolTip(toolbar_redo_tip)

    def _refresh_undo_redo_actions(self) -> None:
        """Enable / disable Undo and Redo from history-change signals.

        A sitting sketch follows the per-session depth floor, whether
        or not draw mode is on. Outside sketch edit the menu follows
        the Part. When the editor has focus the toolbar buttons also
        follow ``isUndoAvailable`` / ``isRedoAvailable``, with redo
        only when that redo is on the shared clock. The Undo key stays
        enabled so an empty program stack cannot swallow Ctrl+Z in the
        editor; the sitting-sketch floor gates only that key. The Redo
        key follows the menu so a chrome push cannot leave a phantom
        Ctrl+Y, and Ctrl+Y still redos in-sketch strokes at the floor.
        """
        from kenforma.ui.qt_alive import live_qt

        if getattr(self, '_closing', False) or live_qt(self) is None:
            return
        if getattr(self, '_undo_action', None) is None:
            return
        self._bind_part_history(self._program_history_part())
        from kenforma.ui.primary_chrome import history_enablement

        source_undo = (
            self._source_command_matches(redo=False)
            or bool(getattr(self, '_typed_seq', 0)))
        source_redo = (
            self._source_command_matches(redo=True)
            or bool(getattr(self, '_typed_redo_seq', 0)))
        chrome = self._chrome_undo_stack()
        chrome_undo = bool(chrome and getattr(chrome, 'can_undo', False))
        chrome_redo = bool(chrome and getattr(chrome, 'can_redo', False))
        if self._sketch_source_undo_active():
            part_undo = self._sketch_undo_depth > 0
            part_redo = self._sketch_redo_depth > 0
        else:
            undo_part = self._program_history_part()
            redo_part = self._program_history_part(redo=True)
            feature_undo = self._feature_source_history_available()
            feature_redo = self._feature_source_history_available(redo=True)
            part_undo = bool(
                undo_part and getattr(undo_part, 'can_undo', False)
            ) or feature_undo
            part_redo = bool(
                redo_part and getattr(redo_part, 'can_redo', False)
            ) or feature_redo
            stack = getattr(self, '_source_undo', None)
            peek_undo = getattr(stack, 'peek_undo', None)
            peek_redo = getattr(stack, 'peek_redo', None)
            source_undo = bool(
                source_undo
                or feature_undo
                or (callable(peek_undo) and peek_undo() is not None))
            source_redo = bool(
                source_redo
                or feature_redo
                or (callable(peek_redo) and peek_redo() is not None))
        menu_undo, menu_redo, toolbar_undo, toolbar_redo = history_enablement(
            part_undo=part_undo,
            part_redo=part_redo,
            editor_focused=self._editor_is_focused(),
            editor_undo=self._editor_history_available(redo=False),
            editor_redo=(
                self._editor_history_available(redo=True)
                and (
                    bool(getattr(self, '_typed_redo_seq', 0))
                    or self._source_command_matches(redo=True)
                )
            ),
            source_undo=source_undo,
            source_redo=source_redo,
            chrome_undo=chrome_undo,
            chrome_redo=chrome_redo,
        )
        floor = (
            self._sketch_source_undo_active()
            and not self._history_newer_than_sketch_floor())
        if floor:
            menu_undo = False
            toolbar_undo = False
        self._undo_action.setEnabled(menu_undo)
        self._redo_action.setEnabled(menu_redo)
        toolbar_undo_action = getattr(self, '_undo_toolbar_action', None)
        toolbar_redo_action = getattr(self, '_redo_toolbar_action', None)
        if toolbar_undo_action is not None:
            toolbar_undo_action.setEnabled(toolbar_undo)
        if toolbar_redo_action is not None:
            toolbar_redo_action.setEnabled(toolbar_redo)
        key = getattr(self, '_undo_key_action', None)
        if key is not None:
            key.setEnabled(not floor)
        redo_key = getattr(self, '_redo_key_action', None)
        if redo_key is not None:
            redo_key.setEnabled(menu_redo)
        self._apply_history_tooltips()
        from kenforma.ui.drawing_context import sync_part_enabled
        sync_part_enabled(self, (
            self._undo_action, self._redo_action,
            toolbar_undo_action, toolbar_redo_action,
        ))

    # ── Utilities ─────────────────────────────────────────────────────────────

    # ── Recent files ──────────────────────────────────────────────────────────

    _MAX_RECENT = 10

    def _settings(self) -> 'QSettings':
        # One factory for the whole UI. See kenforma/ui/settings.py.
        from kenforma.ui.settings import app_settings
        return app_settings()

    def _show_preferences(self) -> None:
        """Edit ▸ Preferences… — persist the interaction-scale switch."""
        from kenforma.ui.preferences import PreferencesDialog

        dialog = PreferencesDialog(self, store=self._settings())
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        dialog.save()
        viewport = getattr(self, '_viewport', None)
        apply = getattr(viewport, '_apply_interaction_scale_settings', None)
        gl = getattr(viewport, '_gl_widget', None) if viewport is not None else None
        if callable(apply) and gl is not None:
            apply(gl)
            updater = getattr(gl, 'update', None)
            if callable(updater):
                updater()

    def _recent_files(self) -> list:
        s     = self._settings()
        files = s.value('recentFiles', [])
        if isinstance(files, str):
            files = [files]
        return [f for f in (files or []) if Path(f).exists()]

    def _add_to_recent(self, path: Path) -> None:
        s     = self._settings()
        files = self._recent_files()
        p_str = str(path.resolve())
        files = [f for f in files if f != p_str]
        files.insert(0, p_str)
        files = files[:self._MAX_RECENT]
        s.setValue('recentFiles', files)
        self._rebuild_recent_menu()

    def _rebuild_recent_menu(self) -> None:
        if self._recent_menu is None:
            return
        self._recent_menu.clear()
        files = self._recent_files()
        if not files:
            act = self._recent_menu.addAction('(no recent files)')
            act.setEnabled(False)
        else:
            for i, f in enumerate(files):
                p     = Path(f)
                label = f'{p.name}  —  {p.parent.name}'
                act   = self._recent_menu.addAction(label)
                if i < 9:
                    act.setShortcut(f'Ctrl+{i+1}')
                act.setData(f)
                act.triggered.connect(
                    lambda checked=False, fp=f: self._open_recent(fp)
                )
            self._recent_menu.addSeparator()
            self._recent_menu.addAction('Clear Recent', self._clear_recent)
        from kenforma.ui.drawing_context import tag_recent_menu
        tag_recent_menu(self)

    def _open_recent(self, file_path: str) -> None:
        p = Path(file_path)
        if not p.exists():
            QMessageBox.warning(
                self, 'File Not Found',
                f'"{p.name}" no longer exists at:\n{file_path}'
            )
            self._rebuild_recent_menu()
            return
        if not self._confirm_discard():
            return
        self._load_file(p)

    def _clear_recent(self) -> None:
        self._settings().remove('recentFiles')
        self._rebuild_recent_menu()

    def _show_gl_diagnostics(self):
        """Help → OpenGL Diagnostics — check 3D viewport availability."""
        diag = self._viewport.gl_diagnostics()
        QMessageBox.information(self, 'OpenGL Diagnostics', diag)

    def open_hour_path_sample(self) -> None:
        """File → Open hour-path sample — the teaching pad ∪ boss."""
        from kenforma.ui.hour_path import hour_path_paths
        self._hour_path_applied_boolean = False
        if self._open_hour_path_file(hour_path_paths()['sample']):
            self._complete_hour_path_beat('sample')

    def open_sample_bracket(self) -> None:
        """File → Open sample bracket — the shipped L-bracket."""
        from kenforma.ui.hour_path import hour_path_paths
        self._open_hour_path_file(hour_path_paths()['bracket'])

    def open_hour_path_drawing(self) -> None:
        """Tour → Open drawing — strip shipped Pad.top dim; new dim only."""
        from kenforma.ui.hour_path import hour_path_paths
        if not self._open_hour_path_file(hour_path_paths()['drawing']):
            return
        self._prepare_hour_path_beat('drawing')
        self._maybe_complete_hour_path_drawing()

    def _open_hour_path_file(self, path: Path) -> bool:
        """Load a shipped tour file, or say why it is missing."""
        if not path.is_file():
            self._statusbar.show_error(f'{path} is not on disk.')
            return False
        if not self._confirm_discard():
            return False
        self._load_file(path)
        return True

    def start_hour_path_tour(self) -> None:
        """Help → Hour path — raise the dock; do not wipe progress."""
        from kenforma.ui.hour_path import (
            HOUR_PATH_SAMPLE, SAMPLE_VISIBLE, hour_path_paths,
        )

        dock = getattr(self, '_hour_path_dock', None)
        panel = getattr(self, '_hour_path_panel', None)
        if dock is not None:
            dock.setVisible(True)
            dock.raise_()
        if panel is not None:
            panel.unpark()
        if panel is not None and panel.tour.finished:
            self._statusbar.show_message(SAMPLE_VISIBLE)
            return
        path = getattr(self, '_file_path', None)
        on_sample = (
            path is not None
            and path.name == Path(HOUR_PATH_SAMPLE).name
        )
        if not on_sample:
            if self._open_hour_path_file(hour_path_paths()['sample']):
                if panel is not None and panel.tour.step.key == 'sample':
                    self._complete_hour_path_beat('sample')
                elif panel is not None:
                    self._prepare_hour_path_beat(panel.tour.step.key)
        elif panel is not None and panel.tour.step.key == 'sample':
            self._complete_hour_path_beat('sample')
        self._statusbar.show_message(SAMPLE_VISIBLE)

    def _hour_path_sketch_named_face(self, identifier: str = '') -> None:
        """Tour → Sketch Pad.top — sit the overlay on the named face."""
        from kenforma.ui.hour_path import SKETCH_FACE, SKETCH_ON_NAMED_FACE

        face = identifier or SKETCH_FACE
        if getattr(self, '_last_part', None) is None:
            self.open_hour_path_sample()
        if getattr(self, '_last_part', None) is None:
            self._statusbar.show_error(
                'Run the hour-path sample first (F5) so Pad.top exists.')
            return
        self._selected_face_identifier = face
        self._sketch_on_face(face)
        self._statusbar.show_message(SKETCH_ON_NAMED_FACE)
        if getattr(self, '_sketch_on_plane', None) is not None and \
                getattr(self._sketch_on_plane, 'current', None) is not None:
            self._complete_hour_path_beat('sketch')

    def _hour_path_extrude(self) -> None:
        """Tour → Extrude — complete only on a new Boss or depth change."""
        from kenforma.ui.feature_edit import ExtrudeEdit
        from kenforma.ui.hour_path import (
            EXTRUDE_FEATURE, EXTRUDE_THE_SKETCH,
            extrude_depth_token, has_boss_extrude, has_joined_boolean,
            insert_boss_extrude, is_teaching_boss, strip_teaching_tail,
        )

        if not self._ensure_hour_path_sample():
            return
        panel = getattr(self, '_hour_path_panel', None)
        if panel is not None:
            panel.unpark()
        source = self._editor.text()
        if is_teaching_boss(source):
            source = strip_teaching_tail(source, boss=True, joined=True)
            self._apply_hour_path_source(source)
        elif has_joined_boolean(source) and not has_boss_extrude(source):
            source = strip_teaching_tail(source, boss=False, joined=True)
            self._apply_hour_path_source(source)
        source = self._editor.text()
        before_depth = extrude_depth_token(source)
        if not has_boss_extrude(source):
            asked = self._ask_extrude_edit(
                ExtrudeEdit(name=EXTRUDE_FEATURE, depth=16.0), unit='mm')
            if asked is None:
                return
            depth = getattr(asked, 'depth', None)
            token = f'{depth} * mm' if depth is not None else '16.0 * mm'
            self._apply_hour_path_source(insert_boss_extrude(source, token))
            self._run_now_after_edit()
            if self._hour_path_run_ok() and has_boss_extrude(
                    self._editor.text()):
                self._statusbar.show_message(EXTRUDE_THE_SKETCH)
                self._complete_hour_path_beat('extrude')
            return
        self._selected_feature_name = EXTRUDE_FEATURE
        if not self._edit_feature(EXTRUDE_FEATURE):
            return
        after_depth = extrude_depth_token(self._editor.text())
        if (
            after_depth
            and after_depth != before_depth
            and self._hour_path_run_ok()
        ):
            self._statusbar.show_message(EXTRUDE_THE_SKETCH)
            self._complete_hour_path_beat('extrude')

    def _hour_path_boolean(self) -> None:
        """Tour → Boolean — Union only; D/I stay disabled on this part."""
        from kenforma.ui.hour_path import (
            REAL_BOOLEAN, apply_boolean_op, current_boolean_op,
            has_boss_extrude, has_joined_boolean,
            hour_path_boolean_completes, insert_boss_extrude,
            strip_teaching_tail,
        )

        if not self._ensure_hour_path_sample():
            return
        source = self._editor.text()
        if not has_boss_extrude(source):
            source = insert_boss_extrude(source, '16.0 * mm')
            self._apply_hour_path_source(source)
            self._run_now_after_edit()
            source = self._editor.text()
        if (
            has_joined_boolean(source)
            and not getattr(self, '_hour_path_applied_boolean', False)
        ):
            source = strip_teaching_tail(source, boss=False, joined=True)
            self._apply_hour_path_source(source)
            self._run_now_after_edit()
        current = current_boolean_op(self._editor.text()) or 'union'
        op = self._ask_boolean_edit(current)
        if not op:
            return
        source = self._editor.text()
        self._apply_hour_path_source(apply_boolean_op(source, op))
        self._run_now_after_edit()
        if not self._hour_path_run_ok():
            return
        after_op = current_boolean_op(self._editor.text())
        if hour_path_boolean_completes(
                after_op, getattr(self, '_last_part', None)):
            self._hour_path_applied_boolean = True
            self._statusbar.show_message(REAL_BOOLEAN)
            self._complete_hour_path_beat('boolean')

    def _ask_boolean_edit(self, current: str = 'union'):
        """Union enabled; Difference and Intersection disabled here."""
        from kenforma.ui.hour_path import (
            BOOLEAN_DISABLED_TOOLTIP, BOOLEAN_DISABLED_VERBS,
            BOOLEAN_VERBS, HOUR_PATH_BOOLEAN_OP,
        )

        op = (current or HOUR_PATH_BOOLEAN_OP).lower()
        if op != HOUR_PATH_BOOLEAN_OP:
            op = HOUR_PATH_BOOLEAN_OP
        from kenforma.ui.boolean_dialog import ask_boolean_edit
        return ask_boolean_edit(
            self, op, verbs=BOOLEAN_VERBS,
            disabled=BOOLEAN_DISABLED_VERBS,
            disabled_tooltip=BOOLEAN_DISABLED_TOOLTIP,
        )

    def _ensure_hour_path_sample(self) -> bool:
        from kenforma.ui.hour_path import HOUR_PATH_SAMPLE

        path = getattr(self, '_file_path', None)
        if path is not None and path.name == Path(HOUR_PATH_SAMPLE).name:
            return True
        self.open_hour_path_sample()
        return getattr(self, '_file_path', None) is not None

    def _apply_hour_path_source(self, text: str) -> None:
        if text == self._editor.text():
            return
        self._editor.setText(text)
        self._retarget_shipped_teaching_file()
        self._dirty = True
        self._update_title()

    def _retarget_shipped_teaching_file(self) -> None:
        """Strip/edit must not Save-clobber the shipped sample or sheet."""
        import tempfile
        from kenforma.ui.hour_path import hour_path_paths

        path = getattr(self, '_file_path', None)
        if path is None:
            return
        paths = hour_path_paths()
        shipped = {paths['sample'].resolve(), paths['drawing'].resolve()}
        try:
            resolved = path.resolve()
        except OSError:
            return
        if resolved not in shipped:
            return
        tmp = Path(tempfile.mkdtemp(prefix='kf-hour-path-')) / path.name
        tmp.write_text(self._editor.text(), encoding='utf-8')
        self._file_path = tmp
        self._temp_path = tmp

    def _prepare_hour_path_beat(self, key: str) -> None:
        """Strip teaching Boss/Joined / Pad.top dims so beats start honest."""
        from kenforma.ui.hour_path import (
            SKETCH_FACE, drawing_binds_face, strip_teaching_dims,
            strip_teaching_tail,
        )

        source = self._editor.text()
        if key in ('sketch', 'extrude'):
            text = strip_teaching_tail(source, boss=True, joined=True)
        elif key == 'boolean':
            text = strip_teaching_tail(source, boss=False, joined=True)
        elif key == 'drawing':
            text = strip_teaching_dims(source, SKETCH_FACE)
        else:
            return
        if text != source:
            self._apply_hour_path_source(text)
            self._run_now_after_edit()
        if key == 'drawing':
            self._hour_path_drawing_binds_at_entry = drawing_binds_face(
                self._editor.text(), SKETCH_FACE)

    def _maybe_complete_hour_path_drawing(self) -> None:
        """✓ only when a Pad.top dim was added this beat, not the shipped one."""
        from kenforma.ui.hour_path import SKETCH_FACE, drawing_binds_face

        panel = getattr(self, '_hour_path_panel', None)
        if panel is None or panel.tour.step.key != 'drawing':
            return
        if not self._hour_path_run_ok():
            return
        if not drawing_binds_face(self._editor.text(), SKETCH_FACE):
            return
        if getattr(self, '_hour_path_drawing_binds_at_entry', True):
            return
        self._complete_hour_path_beat('drawing')

    def _sync_hour_path_document(self, path) -> None:
        """H1-R4 — park the tour when the open file is not the sample."""
        from kenforma.ui.hour_path import HOUR_PATH_DRAWING, HOUR_PATH_SAMPLE

        panel = getattr(self, '_hour_path_panel', None)
        if panel is None:
            return
        # New / Close / startup emit None. That is an empty document,
        # not a different teaching file — reset rather than leave
        # "Hour path is parked" on a blank Part.
        if not path:
            panel.reset()
            return
        name = Path(path).name
        teaching = {
            Path(HOUR_PATH_SAMPLE).name,
            Path(HOUR_PATH_DRAWING).name,
        }
        if name in teaching:
            panel.unpark()
        else:
            panel.park()

    def _hour_path_run_ok(self) -> bool:
        result = getattr(self, '_mate_result', None)
        if result is None:
            return False
        return bool(getattr(result, 'success', False))

    def _complete_hour_path_beat(self, key: str) -> None:
        panel = getattr(self, '_hour_path_panel', None)
        if panel is None:
            return
        if panel.tour.step.key != key:
            return
        panel.complete_current(key)
        if panel.tour.step.key != key:
            self._prepare_hour_path_beat(panel.tour.step.key)
        if key == 'drawing' and panel.tour.finished:
            self._finish_hour_path()

    def _finish_hour_path(self) -> None:
        """Hide the dock and persist don't-show-again."""
        from kenforma.ui.hour_path import (
            DONE_KEY, HOUR_PATH_FINISHED, VISIBLE_KEY,
        )

        dock = getattr(self, '_hour_path_dock', None)
        if dock is not None:
            dock.setVisible(False)
        settings = self._settings()
        settings.setValue(VISIBLE_KEY, False)
        settings.setValue(DONE_KEY, True)
        self._statusbar.show_message(HOUR_PATH_FINISHED)

    def _show_first_hour(self):
        """Hour path writeup — dock Read more, not a second modal."""
        dock = getattr(self, '_hour_path_dock', None)
        panel = getattr(self, '_hour_path_panel', None)
        if dock is not None:
            dock.setVisible(True)
            dock.raise_()
        if panel is not None:
            panel.show_read_more(True)

    def _show_shortcuts(self):
        """Ctrl+? — keyboard shortcut reference dialog."""
        from kenforma.ui.drawing_context import shortcut_sheet_html

        dlg = QDialog(self)
        dlg.setWindowTitle('Keyboard Shortcuts — Kenforma')
        dlg.setMinimumSize(520, 580)
        dlg.setStyleSheet("""
            QDialog {
                background-color: #1e1e2e;
                color: #cdd6f4;
            }
            QTextEdit {
                background-color: #11111b;
                color: #cdd6f4;
                font-family: 'JetBrains Mono', monospace;
                font-size: 12px;
                border: none;
                padding: 12px;
            }
            QPushButton {
                background-color: #313244;
                color: #cdd6f4;
                border: none;
                border-radius: 4px;
                padding: 6px 20px;
            }
            QPushButton:hover { background-color: #45475a; }
        """)

        layout = QVBoxLayout(dlg)
        layout.setContentsMargins(0, 0, 0, 8)

        text = QTextEdit()
        text.setReadOnly(True)
        text.setHtml(shortcut_sheet_html(self))

        layout.addWidget(text)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(dlg.close)
        buttons.setStyleSheet("QDialogButtonBox { padding: 0 8px; }")
        layout.addWidget(buttons)

        dlg.exec()

    def _update_title(self):
        if self._file_path:
            name = self._file_path.name
        elif self._temp_path:
            name = f'unsaved ({self._temp_path.name})'
        else:
            name = 'Untitled'
        dirty = ' *' if self._dirty else ''
        self.setWindowTitle(f'{name}{dirty} — Kenforma')

    def closeEvent(self, event):
        """Ask about unsaved work, and nothing else.

        **Closing the window does not commit** — Andrew's decision of
        2026-09-08. It used to call ``_git_commit('session end')`` here,
        which meant every close shelled out to ``git add`` and ``git
        commit`` in whatever repository the file happened to sit in,
        with no way to say no and nothing on screen to say it had
        happened. Committing is a thing an author does on purpose, and
        the Git menu is where they do it.

        It also made the window untestable at the one moment a window is
        most worth testing. A fixture that merely added ``close()``
        aborted the interpreter — not a failed test, a dead process —
        and two test files worked around it by never closing their
        windows at all. Both close them now; ``TestClosingTheWindow``
        below asserts that no subprocess is started.
        """
        if self._confirm_discard():
            from kenforma.ui.error_panel_sync import (
                mark_closing,
                stop_run_and_sync_timers,
            )
            # Before this returns: a late Run finally must not
            # re-arm a timer or write. Set the flag first so a
            # pumped event during shutdown sees it (#3212).
            mark_closing(self)
            self._teardown_undo_focus_lifetime()
            stop_run_and_sync_timers(self)
            # A live clash pool must not outlive the window, and the
            # kill must return without waiting for OCC.
            self._shutdown_interference()
            # A rebuild in flight must not be joined: the projection
            # stops on its own cancel check.
            from kenforma.ui.drawing_rebuild_panel import (
                shutdown_preview_rebuild,
            )
            shutdown_preview_rebuild(self)
            async_worker = self.__dict__.get('_async_load_worker')
            if async_worker is not None:
                async_worker.shutdown()
            # Clean close, including Discard. The recovery file has
            # done its job. Cancel leaves it, so the work is still
            # on disk if the process dies before the next close.
            # _drop_recovery will not delete a path that is the open
            # document.
            self._drop_recovery()
            self._remove_viewport_key_filter()
            self._save_main_splitter()
            vp = getattr(self, '_viewport', None)
            shutdown = getattr(vp, '_shutdown_dof_for_close', None)
            if not callable(shutdown):
                shutdown = getattr(vp, '_shutdown_dof', None)
            if callable(shutdown):
                try:
                    shutdown()
                except RuntimeError:
                    pass
            event.accept()
        else:
            event.ignore()

    # ── Esc-cancel for long solves (Tier 5) ──────────────────────────────────

    def keyPressEvent(self, event):
        """Esc cancels a solve, or clears the selection.

        **A running solve wins.** Both are "stop what is happening", and
        the solve is the one the user is waiting on; a selection cleared
        instead of a solve cancelled would be an Esc that appeared to do
        nothing. The two never compete in practice — you cannot click a
        face while a solve is blocking — but the order is written down
        rather than left to which branch came first.

        With neither, Esc goes to Qt's default handler, as before: child
        widgets like the editor handle their own.
        """
        try:
            from PyQt6.QtCore import Qt
            if event.key() == Qt.Key.Key_Escape and self._run_in_progress:
                self._run_cancel_requested = True
                self._statusbar.show_message('Cancelling solve…')
                event.accept()
                return
            if event.key() == Qt.Key.Key_Escape and self._cancel_mate_mode():
                event.accept()
                return
            if (event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter)
                    and getattr(self, '_mate', None) is not None
                    and self._mate.snapping):
                self._commit_mate_snap()
                event.accept()
                return
            from kenforma.ui.viewport_keys import focus_in_dock
            if (event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter)
                    and self._sketch_canvas_active()
                    and not focus_in_dock()):
                if self._consume_enter_for_sketch_tool():
                    event.accept()
                    return
                self._exit_sketch()
                event.accept()
                return
            if event.key() == Qt.Key.Key_Escape \
                    and self._cancel_new_part_pick():
                event.accept()
                return
            if event.key() == Qt.Key.Key_Escape \
                    and self._cancel_draft_analysis_pick():
                event.accept()
                return
            if event.key() == Qt.Key.Key_Escape \
                    and self._cancel_sketch_plane_pick():
                event.accept()
                return
            if event.key() == Qt.Key.Key_Escape \
                    and self._smart_dimension_escape():
                event.accept()
                return
            if event.key() == Qt.Key.Key_Escape \
                    and self._cancel_sketch_on_plane():
                event.accept()
                return
            if (event.key() == Qt.Key.Key_Escape
                    and self._clear_selection(esc=True)):
                event.accept()
                return
            if (event.key() == Qt.Key.Key_Delete
                    and self._sketch_canvas_active()
                    and self._sketch_delete_targets()):
                from kenforma.ui.viewport_keys import focus_is_text_editing
                if not focus_is_text_editing():
                    self._delete_sketch_entity()
                    event.accept()
                    return
        except (ImportError, AttributeError):
            # PyQt6 missing or Key_Escape symbol gone (very stripped down
            # Qt). Fall through to the default handler.
            pass
        super().keyPressEvent(event)

    def _setup_viewport_key_filter(self) -> None:
        """Hold-M and the numpad view keys: one filter on the application."""
        from kenforma.ui.viewport_keys import ViewportKeyFilter

        if getattr(self, '_viewport_key_filter', None) is not None:
            return
        app = QApplication.instance()
        if app is None:
            return
        filt = ViewportKeyFilter(self)
        self._viewport_key_filter = filt
        app.installEventFilter(filt)

    def _remove_viewport_key_filter(self) -> None:
        filt = getattr(self, '_viewport_key_filter', None)
        self._viewport_key_filter = None
        if filt is None:
            return
        app = QApplication.instance()
        if app is None:
            return
        try:
            app.removeEventFilter(filt)
        except (AttributeError, RuntimeError):
            pass

    def _make_cancel_callback(self):
        """Build the should_cancel closure passed into KenformaRunner.

        The closure pumps the Qt event loop so Esc presses can land
        during a blocking solve (we don't run the solver on a worker
        thread), then returns the cancel flag. processEvents is rate-
        limited to once per solver iteration which is plenty for keyboard
        responsiveness without thrashing the event loop.
        """
        def should_cancel() -> bool:
            try:
                from PyQt6.QtWidgets import QApplication
                # Pump pending events, including the Esc keypress. This is
                # bounded by the solver's iteration rate (one call per
                # L-BFGS-B step), so it's safe to do every time.
                QApplication.processEvents()
            except (ImportError, AttributeError):
                # Qt not available or processEvents missing — degrade to
                # 'cancel only if the flag was set programmatically'.
                pass
            return self._run_cancel_requested
        return should_cancel


class _MainSplitter(QSplitter):
    """Horizontal splitter that will not give the code editor a zero width.

    Defined after ``KenformaMainWindow``. A menu-import test takes the
    first class in this file as the window, and a helper class above
    it would hide every menu slot.

    ``setCollapsible(0, False)`` plus a minimum width stop the handle.
    ``setSizes([0, …])`` is the same request from code, and from a
    session saved after the pane had already been dragged shut. Clamp
    that request, and remember it, so View → Show Code Editor can put
    a real width back instead of toggling the pane away.
    """

    def __init__(self, window):
        super().__init__(Qt.Orientation.Horizontal)
        self._window = window

    def setSizes(self, sizes):
        requested = list(sizes)
        refused = False
        if requested and self.count() > 0:
            pane = self.widget(0)
            hidden = pane is not None and pane.isHidden()
            if not hidden and int(requested[0]) < _EDITOR_PANE_MIN_WIDTH:
                refused = True
                requested[0] = _EDITOR_PANE_MIN_WIDTH
        if refused:
            # Before super(), so a synchronous splitterMoved does not
            # record the clamped width as the user's last good one
            # or clear the refusal.
            self._window._editor_collapse_refused = True
        super().setSizes(requested)
