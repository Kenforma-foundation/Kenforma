"""
kenforma.ui.primary_chrome
==========================
Icon+stem primary toolbar + command-palette contract, no Qt.

Seat 5 UX bet #3. U2 chose label-first because no icon set existed;
this is the *proposal that resolves that tension*, not inheritance
(research digest §0). Primary verbs get an icon plus a one-word
localizable stem. Long-tail tools go to ``Ctrl+K`` / viewport ``S``,
not a ribbon clone of the competitive matrix. Save stays
``Ctrl+S`` — that chord is not the palette.

Wiedenbeck: icon+label beats icon-only for novices. Onshape's
unlabelled toolbar is the anti-pattern. Mode chrome that U2 marked
label-first for honesty (Solid / Sketch / Mate) stays linguistic —
see :mod:`kenforma.ui.mate_chrome`.

No Qt. The window paints what this module names. Decision 5 pins
the behaviour strings here so tests do not need a display.

What this slice is
------------------
* ≤12 high-frequency toolbar verbs, each icon + 1-word stem.
* A separate always-visible history group (Undo / Redo) immediately
  after Run — not a creation verb, not counted in the cap.
* A searchable catalog of tools already in the app.
* ``Ctrl+K`` always; ``S`` only while the 3D view has focus
  (so the editor can still type the letter).

What this slice is not
----------------------
* A ribbon / feature-parity clone of the matrix.
* Icon-only chrome for novices, or icon-only mode chips.
* Named-face HUD (bet 5) lives in :mod:`kenforma.ui.named_face_hud`;
  this catalog lists its Insert command. Home / Fit live in
  :mod:`kenforma.ui.safe_camera`.
* DualBrep / CADFS / Sync clone / sheet-metal ribbons / chat-exec AI.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass

from kenforma.ui.mate_chrome import (
    INDICATOR_MATE,
    INDICATOR_SKETCH,
    INDICATOR_SOLID,
    MODE_MATE,
    MODE_SKETCH,
    MODE_SOLID,
    SHEET_HOLD,
    SHEET_HOLD_ACTION,
)
from kenforma.ui.named_face_hud import SHEET_INSERT, SHEET_INSERT_ROW
from kenforma.ui.safe_camera import (
    SHEET_FIT,
    SHEET_FIT_ROW,
    SHEET_HOME,
    SHEET_HOME_ROW,
    STEM_FIT,
    STEM_HOME,
)


#: Hard cap on *creation* verbs. Undo / Redo are history, not verbs,
#: and do not count toward this number. A thirteenth verb is a ribbon.
PRIMARY_TOOLBAR_LIMIT = 12

# ── One-word stems (localizable; icons stay stable across locales) ───────────

STEM_NEW = 'New'
STEM_OPEN = 'Open'
STEM_SAVE = 'Save'
STEM_RUN = 'Run'
STEM_SKETCH = 'Sketch'
STEM_DIMENSION = 'Dimension'
STEM_EXTRUDE = 'Extrude'
STEM_MATE = 'Mate'
STEM_HOLE = 'Hole'
STEM_FILLET = 'Fillet'
STEM_SHELL = 'Shell'
STEM_DRAW = 'Draw'
STEM_SEARCH = 'Search'
STEM_UNDO = 'Undo'
STEM_REDO = 'Redo'

# ── Decision 5 — strings that promise a behaviour ────────────────────────────

PALETTE_TITLE = 'Command'
PALETTE_EMPTY = 'No matching commands'
#: Blank Ctrl+K field: this many command rows, then "All commands…".
EMPTY_QUERY_LIMIT = 8
ALL_COMMANDS_TITLE = 'All commands…'
ALL_COMMANDS_KEY = 'palette_all_commands'
MARK_AS_PREFIX = 'Mark as'
RECENT_COMMANDS_LIMIT = 8
RECENT_COMMANDS_SETTING = 'commandPaletteRecents'
#: A ``.kendraw`` is a document kind, not a viewport chip.
PALETTE_MODE_DRAWING = 'Drawing'
PALETTE_PLACEHOLDER = 'Command palette (Ctrl+K; Save stays Ctrl+S)'
PALETTE_HINT = (
    'Ctrl+K opens the Command palette. S opens it while the 3D view '
    'has focus (the editor still types the letter). Save stays Ctrl+S.'
)
SHEET_PALETTE = 'Ctrl+K'
SHEET_SEARCH = 'S'
SHEET_SAVE = 'Ctrl+S'
SHEET_SEARCH_SCOPE = '3D view'
SHEET_STEMS = 'icon + stem'
MODE_LABEL_FIRST = (
    'Solid / Sketch / Mate stay words on the viewport chip — '
    'not icon-only. U2 kept those labels for mode honesty.'
)

# Shortcut-sheet phrases. The sheet is HTML in mainwindow; tests pin
# these words so a silent-palette regression cannot drop the keys.
SHEET_PALETTE_ROW = 'Command palette'
SHEET_SEARCH_ROW = 'Command palette over the 3D view'
SHEET_SAVE_ROW = 'Save'
SHEET_ALWAYS_TIER = 'Always-tier'

#: Shared Always-tier schema. INSTALL.md and Ctrl+? both paint these
#: rows. Palette is Ctrl+K / viewport S; Save stays Ctrl+S — one
#: shortcut string, not Cmd/Ctrl+S on the sheet and Ctrl+S on the pin.
ALWAYS_TIER_ROWS: tuple[tuple[str, str], ...] = (
    (SHEET_PALETTE,
     f'{SHEET_PALETTE_ROW} — long-tail tools ({SHEET_STEMS} toolbar stays ≤12)'),
    (SHEET_SEARCH,
     f'{SHEET_SEARCH_ROW} (types S in the editor; Save stays {SHEET_SAVE})'),
    (SHEET_SAVE, f'{SHEET_SAVE_ROW} — not the palette'),
    (SHEET_HOME, f'{SHEET_HOME_ROW} ({SHEET_SEARCH_SCOPE})'),
    (SHEET_FIT, f'{SHEET_FIT_ROW} ({SHEET_SEARCH_SCOPE})'),
    (SHEET_INSERT, f'{SHEET_INSERT_ROW} ({SHEET_SEARCH_SCOPE})'),
    (SHEET_HOLD, SHEET_HOLD_ACTION),
)
ALWAYS_TIER = tuple(key for key, _action in ALWAYS_TIER_ROWS)


@dataclass(frozen=True)
class HelpChord:
    """One Ctrl+? row. ``chord`` is the string the window binds."""

    group: str
    chord: str
    action: str


#: Keyboard chords. Ctrl+? and the window bindings share these strings.
#: New, Open, Save, Undo, and Redo are these strings on the action.
#: A platform StandardKey may add an extra binding; it is not the source
#: of the chord the sheet names.
CHORD_NEW = 'Ctrl+N'
CHORD_OPEN = 'Ctrl+O'
CHORD_CLOSE = 'Ctrl+W'
CHORD_SAVE = SHEET_SAVE
CHORD_SAVE_AS = 'Ctrl+Shift+S'
CHORD_QUIT = 'Ctrl+Q'
CHORD_COMMIT = 'Ctrl+Shift+G'
#: One backslash character. ``QKeySequence`` binds Key_Backslash.
#: A second backslash binds nothing, and a missing one paints ``Ctrl+``.
CHORD_TOGGLE_VIEWPORT = 'Ctrl+\\'
#: Show or hide the code editor. Ctrl+E is free: QScintilla's
#: "move to end of line" command is End, not Ctrl+E, and the editor
#: does not accept ShortcutOverride for Ctrl+E, so this still fires
#: while the editor has focus. Ctrl+Shift+L is QScintilla's delete-line
#: and is not used. Ctrl+B is box select. Ctrl+Shift+P is not a chord.
CHORD_CODE_EDITOR = 'Ctrl+E'
CHORD_PALETTE = SHEET_PALETTE
CHORD_PALETTE_VIEW = SHEET_SEARCH
CHORD_HOME = SHEET_HOME
CHORD_FIT = SHEET_FIT
CHORD_INSERT = SHEET_INSERT
CHORD_NAMED_FACES = 'Ctrl+Shift+F'
CHORD_FEATURE_DAG = 'Ctrl+Shift+E'
CHORD_JARVIS = 'Ctrl+Shift+J'
CHORD_INTERFERENCE = 'Ctrl+Shift+I'
CHORD_PMI = 'Ctrl+Shift+T'
CHORD_PRESENTATION = 'Ctrl+Shift+3'
CHORD_MATE_DISTANCE = 'Ctrl+Shift+4'
#: Ctrl+8 is Open Recent. Ctrl+Shift+8 is free.
CHORD_NORMAL_TO = 'Ctrl+Shift+8'
#: One sheet row for the sketch letters. ``primary_chrome`` does not
#: import the shortcut registry, so this string is the painted copy.
CHORD_SKETCH_TOOLS = 'L / R / C / A / D / T / E'
SKETCH_TOOLS_ACTION = (
    'Line, Rectangle, Circle, Arc, Dimension, Trim, Extend, while sketching'
)
#: Armed only while a sketch is sitting. Viewport S otherwise opens
#: the command palette (``CHORD_PALETTE_VIEW``). Same letter, two
#: contexts — see ``CONTEXT_BRANCHES``.
CHORD_SKETCH_SNAP = 'S'
SKETCH_SNAP_ACTION = 'Toggle snap, while sketching'
CHORD_RUN = 'F5'
CHORD_RUN_SOLVE = 'F6'
CHORD_MATE = 'Ctrl+M'
CHORD_HOLE = 'Ctrl+Shift+H'
CHORD_UNDO = 'Ctrl+Z'
CHORD_REDO = 'Ctrl+Y'
CHORD_REDO_ALT = 'Ctrl+Shift+Z'
CHORD_SUGGEST = 'Ctrl+Shift+D'
CHORD_SUPPRESS = 'Ctrl+Shift+B'
CHORD_HELP = 'Ctrl+?'
#: Open Recent binds these when the files exist. One row, not nine.
CHORD_RECENT = 'Ctrl+1 … Ctrl+9'
#: Keypad digits in :mod:`kenforma.ui.viewport_keys`. Main-row digits type.
CHORD_NUMPAD_VIEWS = 'Numpad 1 / 3 / 7 / 0'
NUMPAD_SHEET_ACTION = (
    'Front, Right, Top, or Isometric unless a text field has focus'
)
#: Menu key and Shift+F10 in :mod:`kenforma.ui.viewport_keys`.
CHORD_CONTEXT_MENU = 'Shift+F10 / Menu'
CONTEXT_MENU_SHEET_ACTION = 'Open the context menu for the selection'
#: The corner widget. A click, not a key. A literal, not a split of
#: SHEET_VIEWCUBE: a reword with no em dash must not raise at import.
CHORD_VIEWCUBE = 'ViewCube'
VIEWCUBE_SHEET_ACTION = (
    'Click Front, Top, Right, or any face, edge, or corner'
)

#: The only list Ctrl+? paints. Commit & Push is a Git menu item
#: with no chord: Ctrl+Shift+P is another editor's command palette,
#: and binding it here would push on a slip. Do not add it.
HELP_CHORDS: tuple[HelpChord, ...] = (
    HelpChord('File', CHORD_NEW, 'New document'),
    HelpChord('File', CHORD_OPEN, 'Open a file'),
    HelpChord('File', CHORD_RECENT, 'Open recent file 1–9'),
    HelpChord('File', CHORD_CLOSE, 'Close the document'),
    HelpChord('File', CHORD_SAVE, 'Save'),
    HelpChord('File', CHORD_SAVE_AS, 'Save as a new file'),
    HelpChord('File', CHORD_QUIT, 'Quit, after asking about unsaved work'),
    HelpChord('File', CHORD_COMMIT, 'Commit with a message you type'),
    HelpChord('View / Navigate', CHORD_TOGGLE_VIEWPORT,
              'Show or hide the 3D view'),
    HelpChord('View / Navigate', CHORD_CODE_EDITOR,
              'Show or hide the code editor'),
    HelpChord('View / Navigate', CHORD_PALETTE, 'Open the Command palette'),
    HelpChord('View / Navigate', CHORD_PALETTE_VIEW,
              'Open the Command palette while the 3D view is focused'),
    HelpChord('View / Navigate', CHORD_HOME,
              'Restore the camera in the 3D view, or fit the sheet on the Drawing tab'),
    HelpChord('View / Navigate', CHORD_FIT, 'Fit the model in the 3D view'),
    HelpChord('View / Navigate', CHORD_NORMAL_TO,
              'Look normal to the sitting sketch plane'),
    HelpChord('View / Navigate', CHORD_INSERT,
              'Insert the face id under the pointer in the 3D view'),
    HelpChord('View / Navigate', CHORD_CONTEXT_MENU, CONTEXT_MENU_SHEET_ACTION),
    HelpChord('View / Navigate', CHORD_NUMPAD_VIEWS, NUMPAD_SHEET_ACTION),
    HelpChord('View / Navigate', CHORD_VIEWCUBE, VIEWCUBE_SHEET_ACTION),
    HelpChord('View / Navigate', CHORD_NAMED_FACES,
              'Show or hide Named faces'),
    HelpChord('View / Navigate', CHORD_FEATURE_DAG,
              'Show or hide the Feature DAG panel'),
    HelpChord('View / Navigate', CHORD_JARVIS, 'Show or hide the JARVIS panel'),
    HelpChord('View / Navigate', CHORD_INTERFERENCE, 'Show or hide Interference'),
    HelpChord('View / Navigate', CHORD_PMI, 'Show or hide the PMI inspector'),
    HelpChord('View / Navigate', CHORD_PRESENTATION,
              'Show or hide 3D presentation labels'),
    HelpChord('View / Navigate', CHORD_MATE_DISTANCE,
              'Show or hide mate distances'),
    HelpChord('Sketch', CHORD_SKETCH_TOOLS, SKETCH_TOOLS_ACTION),
    HelpChord('Sketch', CHORD_SKETCH_SNAP, SKETCH_SNAP_ACTION),
    HelpChord('Model', CHORD_RUN, 'Run the script'),
    HelpChord('Model', CHORD_RUN_SOLVE, 'Run the script and solve constraints'),
    HelpChord('Model', CHORD_MATE, 'Turn mate mode on or off'),
    HelpChord('Model', SHEET_HOLD, SHEET_HOLD_ACTION),
    HelpChord('Model', CHORD_HOLE, 'Place a hole on the selected face'),
    HelpChord('Model', CHORD_SUPPRESS,
              'Suppress or unsuppress the selected feature'),
    HelpChord('Model', CHORD_UNDO, 'Undo the last edit in the focused pane'),
    HelpChord('Model', CHORD_REDO, 'Bring back the last undo'),
    HelpChord('Model', CHORD_REDO_ALT, 'Bring back the last undo'),
    HelpChord('Drawing', CHORD_FIT, 'Fit the sheet'),
    HelpChord('Drawing', CHORD_SUGGEST,
              'Suggest dimensions on the open drawing'),
    HelpChord('Drawing', CHORD_PALETTE, 'Open the Command palette'),
    HelpChord('Help', CHORD_HELP, 'Show this shortcut list'),
)


@dataclass(frozen=True)
class ToolbarItem:
    """One primary-toolbar verb: icon key + localizable stem."""

    key: str
    stem: str
    tooltip: str
    shortcut: str = ''
    action_attr: str = ''
    separator_after: bool = False
    #: Drawing-context tags. Defaults keep a command in every context;
    #: ``drawing_buckets`` fills the real values after the tuple is built.
    contexts: frozenset[str] = frozenset(('part', 'assembly', 'drawing'))
    drawing_bucket: str | None = None
    drawing_tier: str = 'app'


#: High-frequency verbs. File basics + hour-path / thought-speed
#: modeling + the palette itself. Close, Commit, Auto-run, and the
#: Drawing mark-as long tail live in the palette, not here.
PRIMARY_TOOLBAR: tuple[ToolbarItem, ...] = (
    ToolbarItem(
        key='new', stem=STEM_NEW,
        tooltip='New document',
        shortcut=CHORD_NEW, action_attr='_new_action',
    ),
    ToolbarItem(
        key='open', stem=STEM_OPEN,
        tooltip='Open a .kenforma or .kendraw',
        shortcut=CHORD_OPEN, action_attr='_open_action',
    ),
    ToolbarItem(
        key='save', stem=STEM_SAVE,
        tooltip='Save',
        shortcut=CHORD_SAVE, action_attr='_save_action',
        separator_after=True,
    ),
    ToolbarItem(
        key='run', stem=STEM_RUN,
        tooltip='Run (parse + execute)',
        shortcut=CHORD_RUN, action_attr='_run_action',
        separator_after=True,
    ),
    ToolbarItem(
        key='sketch', stem=STEM_SKETCH,
        tooltip='Sketch on a face — pick a planar face',
        action_attr='_sketch_on_plane_action',
    ),
    ToolbarItem(
        key='sketch_dimension', stem=STEM_DIMENSION,
        tooltip='Dimension (D)',
        action_attr='_sketch_dimension_action',
    ),
    ToolbarItem(
        key='extrude', stem=STEM_EXTRUDE,
        tooltip='Extruded Boss/Base — extrude the selected sketch',
        action_attr='_extrude_action',
    ),
    ToolbarItem(
        key='mate', stem=STEM_MATE,
        tooltip='Latch mate mode — pick two faces. Esc or Done leaves.',
        shortcut=CHORD_MATE, action_attr='_mate_action',
    ),
    ToolbarItem(
        key='hole', stem=STEM_HOLE,
        tooltip='Hole Wizard',
        shortcut=CHORD_HOLE, action_attr='_hole_action',
    ),
    ToolbarItem(
        key='fillet', stem=STEM_FILLET,
        tooltip='Place a fillet on the selected edge',
        action_attr='_fillet_action',
        separator_after=True,
    ),
    ToolbarItem(
        key='draw', stem=STEM_DRAW,
        tooltip='Suggest dimensions on the open .kendraw',
        shortcut=CHORD_SUGGEST, action_attr='_suggest_action',
    ),
    ToolbarItem(
        key='search', stem=STEM_SEARCH,
        tooltip=PALETTE_HINT,
        shortcut=CHORD_PALETTE, action_attr='_search_action',
    ),
)


#: Quick-access history. Always visible, immediately after Run, every
#: mode. Not in :data:`PRIMARY_TOOLBAR` and not counted in the verb cap.
PRIMARY_HISTORY: tuple[ToolbarItem, ...] = (
    ToolbarItem(
        key='undo', stem=STEM_UNDO,
        tooltip='Undo',
        shortcut=CHORD_UNDO, action_attr='_undo_toolbar_action',
    ),
    ToolbarItem(
        key='redo', stem=STEM_REDO,
        tooltip='Redo',
        shortcut=CHORD_REDO, action_attr='_redo_toolbar_action',
        separator_after=True,
    ),
)


@dataclass(frozen=True)
class CommandSpec:
    """One declarative catalog row the Ctrl+K palette reads.

    ``id`` / ``key`` is the stable identifier. ``category`` / ``group``
    is the menu heading. ``enabled`` is an optional predicate
    (``window -> bool``, or a window method name); empty defers to the
    live QAction. ``handler`` is a window method used when there is no
    ``action_attr``. ``hide_when_disabled`` drops a greyed row (Undo /
    Redo); otherwise a false predicate greys the row and blocks
    activation.
    """

    key: str
    title: str
    keywords: tuple[str, ...] = ()
    shortcut: str = ''
    group: str = ''
    action_attr: str = ''
    stem: str = ''
    #: Drawing-context tags. See :mod:`kenforma.ui.drawing_buckets`.
    contexts: frozenset[str] = frozenset(('part', 'assembly', 'drawing'))
    drawing_bucket: str | None = None
    drawing_tier: str = 'app'
    handler: str = ''
    enabled: Callable[..., bool] | str | None = None
    hide_when_disabled: bool = False

    @property
    def id(self) -> str:
        return self.key

    @property
    def category(self) -> str:
        return self.group

    @property
    def haystack(self) -> str:
        parts = (self.key, self.title, self.stem, self.shortcut,
                 self.group, *self.keywords)
        return ' '.join(p for p in parts if p).lower()


def _named_view_palette_commands() -> tuple[CommandSpec, ...]:
    """One Ctrl+K row per standard view. Labels come from the cube."""
    from kenforma.ui.viewcube import (
        ISO_SNAP, NAMED_VIEW_NUMPAD, NAMED_VIEW_SNAPS, VIEW_LABEL,
        named_view_action_attr, named_view_palette_key,
    )

    rows: list[CommandSpec] = []
    for name in NAMED_VIEW_SNAPS:
        label = VIEW_LABEL[name]
        if name == ISO_SNAP:
            keywords = ('view', 'snap', 'viewcube', 'orient', 'iso')
        else:
            keywords = (name, 'view', 'snap', 'viewcube', 'orient')
        rows.append(CommandSpec(
            named_view_palette_key(name), label, keywords,
            NAMED_VIEW_NUMPAD.get(name, ''),
            'View', named_view_action_attr(name), label,
            contexts=frozenset(('part', 'assembly')),
            enabled='_named_views_allowed',
        ))
    return tuple(rows)


def _sketch_flyout_palette_commands() -> tuple[CommandSpec, ...]:
    """One Ctrl+K row per Line / Rectangle / Arc flyout variant.

    Disabled rows stay findable and greyed, with the refusal in
    keywords so a search for the reason still hits.
    """
    from kenforma.ui.sketch_flyouts import (
        EXISTING_PALETTE_KEYS, PALETTE_HANDLER, family_palette_rows,
        flyout_palette_enabled,
    )

    rows: list[CommandSpec] = []
    for tool, title, keywords, disabled, reason in family_palette_rows():
        key = f'sketch_{tool}'
        if key in EXISTING_PALETTE_KEYS:
            continue
        extra = (reason.lower(),) if reason else ()
        rows.append(CommandSpec(
            key, title, keywords + extra, '',
            'Sketch on Plane',
            handler=PALETTE_HANDLER,
            stem=title,
            contexts=frozenset(('part',)),
            enabled=(
                (lambda _window: False) if disabled
                else flyout_palette_enabled),
        ))
    return tuple(rows)


#: Harvest / catalog aliases for Sketch ▸ Repair Sketch…. The palette
#: re-exports this as ``REPAIR_SKETCH_KEYWORDS``.
REPAIR_SKETCH_KEYWORDS = (
    'repair', 'gap', 'overlap', 'duplicate', 'zero-length', 'fix',
)

#: Long-tail tools already in the app. The window harvests live
#: QActions on top of this so a new menu row is discoverable without
#: a catalog edit. This tuple is the Qt-free surface Decision 5 and
#: the filter tests pin. It is the single CommandSpec registry the
#: Ctrl+K palette reads; menus and shortcuts with ``action_attr``
#: resolve through the same rows.
PALETTE_COMMANDS: tuple[CommandSpec, ...] = (
    CommandSpec('new', 'New', (STEM_NEW, 'document'), CHORD_NEW,
                'File', '_new_action', STEM_NEW),
    CommandSpec('open', 'Open', (STEM_OPEN, 'file'), CHORD_OPEN,
                'File', '_open_action', STEM_OPEN),
    CommandSpec('close', 'Close', ('close', 'blank'), CHORD_CLOSE,
                'File', '_close_action', 'Close'),
    CommandSpec('save', 'Save', (STEM_SAVE,), CHORD_SAVE,
                'File', '_save_action', STEM_SAVE),
    CommandSpec('save_as', 'Save As', ('save',), CHORD_SAVE_AS,
                'File', handler='save_document_as'),
    CommandSpec(
        'insert_part', 'Insert part…',
        ('insert', 'component', 'assembly', 'in context',
         'top-down', 'new component'),
        '', 'File', '_insert_part_action',
        contexts=frozenset(('assembly',)),
        handler='_insert_part'),
    CommandSpec(
        'new_part_in_context', 'Insert new part…',
        ('insert', 'component', 'assembly', 'in context',
         'top-down', 'new component'),
        '', 'File', '_insert_new_part_action',
        contexts=frozenset(('assembly',)),
        handler='_insert_new_part'),
    CommandSpec('open_hour_sample', 'Open hour-path sample',
                ('sample', 'tour', 'first hour'), '', 'File',
                handler='open_hour_path_sample'),
    CommandSpec('open_bracket', 'Open sample bracket',
                ('sample', 'bracket'), '', 'File',
                handler='open_sample_bracket'),
    CommandSpec('import_dxf', 'Import DXF…',
                ('dxf', 'import', 'sketch'), '',
                'File', '_import_dxf_action', handler='_import_dxf'),
    CommandSpec('import_iges', 'Import IGES…',
                ('iges', 'igs', 'import'), '',
                'File', handler='_import_iges'),
    CommandSpec('import_step', 'Import STEP…',
                ('step', 'stp', 'import'), '',
                'File', handler='_import_step'),
    CommandSpec('exit', 'Exit', ('quit',), CHORD_QUIT, 'File',
                handler='close'),
    CommandSpec('undo', 'Undo', ('edit',), CHORD_UNDO,
                'Edit', '_undo_toolbar_action', STEM_UNDO,
                handler='_undo_from_keyboard',
                hide_when_disabled=True),
    CommandSpec('redo', 'Redo', ('edit',), CHORD_REDO,
                'Edit', '_redo_toolbar_action', STEM_REDO,
                handler='_redo_from_keyboard',
                hide_when_disabled=True),
    CommandSpec('search', PALETTE_TITLE,
                (STEM_SEARCH, 'palette', 'raycast', 'fusion'),
                CHORD_PALETTE, 'Edit', '_search_action', STEM_SEARCH),
    CommandSpec('auto_run', 'Auto-run',
                ('auto', 'debounce', 'keystroke'), '', 'Run',
                handler='_toggle_auto_run_from_palette'),
    CommandSpec('run', 'Run', (STEM_RUN, 'execute', 'f5'), CHORD_RUN,
                'Run', '_run_action', STEM_RUN),
    CommandSpec('run_solve', 'Run with Solve', ('solve', 'constraints'),
                CHORD_RUN_SOLVE, 'Run', handler='_run_solve'),
    CommandSpec('commit', 'Commit…', ('git',), CHORD_COMMIT,
                'Git', '_commit_action'),
    # No chord. See HELP_CHORDS: Ctrl+Shift+P must not push.
    CommandSpec('commit_push', 'Commit Push…', ('git', 'push'),
                '', 'Git', handler='_commit_and_push'),
    CommandSpec('git_log', 'Log', ('git', 'history'), '', 'Git',
                handler='_show_git_log'),
    CommandSpec('export_step', 'Export STEP…',
                ('step', 'export', 'itar'), '', 'Export',
                handler='_export_step'),
    CommandSpec('export_iges', 'Export IGES…',
                ('iges', 'igs', 'export', 'itar'), '', 'Export',
                handler='_export_iges'),
    CommandSpec('export_svg', 'Export SVG…', ('svg', 'drawing'), '',
                'Export', '_export_svg_action'),
    CommandSpec('export_pdf', 'Export PDF…', ('pdf', 'drawing'), '',
                'Export', '_export_pdf_action'),
    CommandSpec('export_dxf_r2013', 'Export DXF (R2013)…',
                ('dxf', 'r2013', 'drawing'), '',
                'Export', '_export_dxf2013_action'),
    CommandSpec(
        'dwg_external_converter',
        'Export DWG…',
        ('dwg', 'libredwg', 'oda', 'converter'), '',
        'Export', '_export_dwg_converter_action'),
    CommandSpec('mate', 'Mate Two Faces',
                (STEM_MATE, 'assembly', 'latch'), CHORD_MATE,
                'View', '_mate_action', STEM_MATE),
    # No chord: the shortcut sheet stays at its cap. Not a toolbar
    # button — the primary bar stays at 12.
    CommandSpec('move', 'Move',
                ('move', 'triad', 'translate', 'rotate', 'assembly',
                 'part', 'body'),
                '', 'View',
                contexts=frozenset(('part', 'assembly')),
                handler='_start_triad_from_palette'),
    CommandSpec('sketch', 'Pick a Face',
                (STEM_SKETCH, 'plane', 'overlay'), '',
                'View', '_sketch_on_plane_action', STEM_SKETCH),
    CommandSpec('sketch_point', 'Point',
                ('point',), '',
                'Sketch on Plane', '_sketch_point_action', 'Point',
                contexts=frozenset(('part',))),
    CommandSpec('sketch_centerline', 'Centerline',
                ('centerline', 'construction'), '',
                'Sketch on Plane', '_sketch_centerline_action', 'Centerline',
                contexts=frozenset(('part',))),
    CommandSpec('sketch_dynamic_mirror', 'Dynamic Mirror',
                ('mirror', 'symmetric', 'axis', 'dynamic'), '',
                'Sketch on Plane', '_sketch_dynamic_mirror_action',
                'Dynamic Mirror',
                contexts=frozenset(('part',))),
    *_sketch_flyout_palette_commands(),
    CommandSpec('home', STEM_HOME,
                ('camera', 'reset', 'recover', 'viewcube', 'framing'),
                CHORD_HOME, 'View', '_home_action', STEM_HOME,
                handler='_activate_home'),
    CommandSpec('fit', STEM_FIT,
                ('zoom', 'frame', 'camera', 'recover', 'selection'),
                CHORD_FIT, 'View', '_fit_action', STEM_FIT,
                handler='_activate_fit'),
    CommandSpec('normal_to', 'Normal To',
                ('sketch', 'plane', 'look', 'orient', 'normal'),
                CHORD_NORMAL_TO, 'View', '_normal_to_action', 'Normal To',
                contexts=frozenset(('part', 'assembly'))),
    *_named_view_palette_commands(),
    CommandSpec('insert_face', 'Insert face id',
                ('named', 'hud', 'identifier', 'rename_face'),
                CHORD_INSERT, 'View', '_insert_face_action', 'Insert',
                handler='_insert_hud_face'),
    CommandSpec('named_faces', 'Named faces',
                ('faces', 'inspector'), CHORD_NAMED_FACES, 'View',
                '_named_faces_action'),
    CommandSpec(
        'sketch_relations', 'Show sketch relations',
        ('sketch', 'relations', 'glyphs', 'constraints', 'show'),
        '', 'View', '_sketch_relations_action',
        contexts=frozenset(('part', 'assembly'))),
    CommandSpec(
        'display_delete_relations', 'Display/Delete Relations',
        ('sketch', 'relations', 'display', 'delete', 'constraints',
         'panel'),
        '', 'Sketch on Plane', '_display_delete_relations_action',
        contexts=frozenset(('part', 'assembly'))),
    CommandSpec(
        'add_relations_automatically', 'Add Relations Automatically',
        ('sketch', 'relations', 'auto', 'constrain', 'fully define',
         'automatic', 'infer'),
        '', 'Sketch on Plane', '_add_relations_automatically_action',
        contexts=frozenset(('part', 'assembly'))),
    CommandSpec(
        'repair_sketch', 'Repair Sketch…',
        ('sketch', *REPAIR_SKETCH_KEYWORDS),
        '', 'Sketch on Plane', '_repair_sketch_action',
        contexts=frozenset(('part', 'assembly'))),
    CommandSpec(
        'sketch_dimensions', 'Show sketch dimensions',
        ('sketch', 'dimensions', 'smart', 'show', 'callout'),
        '', 'View', '_sketch_dimensions_action',
        contexts=frozenset(('part', 'assembly'))),
    CommandSpec('feature_dag', 'Feature DAG',
                ('dag', 'tree'), CHORD_FEATURE_DAG, 'View',
                '_feature_dag_action'),
    CommandSpec('jarvis', 'JARVIS',
                ('tools', 'sandbox'), CHORD_JARVIS, 'View',
                '_jarvis_action'),
    CommandSpec('hour_path', 'Hour path',
                ('tour', 'boolean', 'union', 'difference',
                 'intersection', '0.1', 'writeup', 'first hour',
                 'sample', 'extrude'), '', 'Help',
                handler='start_hour_path_tour'),
    CommandSpec('interference', 'Interference',
                ('clash', 'clearance', 'contact'), CHORD_INTERFERENCE, 'View',
                '_interference_action'),
    CommandSpec(
        'configuration', 'Configurations',
        ('configuration', 'config', 'variant', 'table', 'manager'),
        '', 'View', '_configuration_action',
        contexts=frozenset(('part', 'assembly'))),
    CommandSpec(
        'explode', 'Exploded Views',
        ('explode', 'exploded', 'collapse', 'animate', 'burst'),
        '', 'View', '_explode_action',
        contexts=frozenset(('part', 'assembly'))),
    CommandSpec('pmi', 'PMI inspector', ('pmi', 'gd&t'),
                CHORD_PMI, 'View', '_pmi_action'),
    CommandSpec('extrude', 'Extrude',
                (STEM_EXTRUDE, 'boss', 'base', 'extruded', 'cut'), '',
                'Features', '_extrude_action', STEM_EXTRUDE),
    CommandSpec(
        'sweep', 'Sweep…',
        ('helix', 'twist', 'spine', 'orientation', 'path', 'pipe',
         'spring', 'coil'),
        '', 'Features', '_sweep_action', 'Sweep'),
    CommandSpec('datum_plane', 'Datum plane',
                ('datum', 'plane', 'through axis'), '',
                'Features',
                contexts=frozenset(('part', 'assembly')),
                handler='_insert_datum_plane'),
    CommandSpec(
        'ref_axis', 'Axis…',
        ('reference', 'axis', 'datum', 'geometry'), '',
        'Insert', '_ref_axis_action',
        contexts=frozenset(('part', 'assembly')),
        handler='_insert_reference_axis',
        enabled='_reference_geometry_allowed'),
    CommandSpec(
        'ref_point', 'Point…',
        ('reference', 'point', 'centroid', 'geometry'), '',
        'Insert', '_ref_point_action',
        contexts=frozenset(('part', 'assembly')),
        handler='_insert_reference_point',
        enabled='_reference_geometry_allowed'),
    CommandSpec(
        'ref_csys', 'Coordinate System…',
        ('reference', 'coordinate', 'csys', 'frame', 'geometry'), '',
        'Insert', '_ref_csys_action',
        contexts=frozenset(('part', 'assembly')),
        handler='_insert_reference_csys',
        enabled='_reference_geometry_allowed'),
    CommandSpec(
        'ref_plane_points', 'Plane Through 3 Points…',
        ('reference', 'plane', 'three points', 'datum', 'geometry'), '',
        'Insert', '_ref_plane_points_action',
        contexts=frozenset(('part', 'assembly')),
        handler='_insert_reference_plane_points',
        enabled='_reference_geometry_allowed'),
    CommandSpec(
        'ref_plane_curve', 'Plane Normal to Curve…',
        ('reference', 'plane', 'normal', 'curve', 'datum', 'geometry'), '',
        'Insert', '_ref_plane_curve_action',
        contexts=frozenset(('part', 'assembly')),
        handler='_insert_reference_plane_curve',
        enabled='_reference_geometry_allowed'),
    CommandSpec('hole', 'Hole Wizard',
                (STEM_HOLE, 'drill', 'wizard'), CHORD_HOLE,
                'Features', '_hole_action', STEM_HOLE),
    CommandSpec('fillet', 'Fillet…',
                (STEM_FILLET, 'round'), '',
                'Features', '_fillet_action', STEM_FILLET),
    CommandSpec('chamfer', 'Chamfer…', ('edge',), '',
                'Features', '_chamfer_action',
                handler='_place_chamfer_from_menu'),
    CommandSpec('rib', 'Rib…',
                ('gusset', 'web', 'thickness'), '', 'Features',
                handler='_place_rib_from_menu'),
    CommandSpec('draft', 'Draft…', ('angle',), '', 'Features',
                handler='_place_draft_from_menu'),
    CommandSpec('shell', 'Shell…',
                (STEM_SHELL, 'hollow', 'thickness'), '',
                'Features', '_shell_action', STEM_SHELL),
    CommandSpec('thicken', 'Thicken…',
                ('thicken', 'sheet', 'coat'), '', 'Features',
                handler='_place_thicken_from_menu'),
    CommandSpec('offset_face', 'Offset Face…',
                ('offset', 'move face'), '', 'Features',
                handler='_place_offset_face_from_menu'),
    CommandSpec('delete_face', 'Delete Face…',
                ('delete face', 'defeaturing'), '', 'Features',
                handler='_place_delete_face_from_menu'),
    CommandSpec('paint_face', 'Paint this face…',
                ('color',), '', 'Features',
                handler='_place_color_from_menu'),
    CommandSpec('name_face', 'Name this face…',
                ('rename', 'alias'), '', 'Features',
                handler='_place_alias_from_menu'),
    CommandSpec('edit_feature', 'Edit Feature…',
                (STEM_EXTRUDE, 'hole', 'fillet'), '', 'Features',
                handler='_edit_selected_feature'),
    CommandSpec('rename_feature', 'Rename Feature…',
                ('rename', 'feature', 'name'), '', 'Features',
                handler='_rename_selected_feature'),
    CommandSpec('suppress_feature', 'Suppress feature',
                ('suppress', 'unsuppress'), CHORD_SUPPRESS, 'Features',
                handler='_suppress_selected_feature'),
    CommandSpec('draw', 'Suggest dimensions…',
                (STEM_DRAW, 'autodim', 'kendraw'), CHORD_SUGGEST,
                'Drawing', '_suggest_action', STEM_DRAW),
    CommandSpec('check_drawing', 'Check Drawing',
                ('check', 'findings', 'coverage', 'release'), '',
                'Drawing', '_check_drawing_action',
                handler='open_drawing_check'),
    CommandSpec('insert_all', 'Insert all',
                ('suggest', 'autodim', 'commit'), '', 'Drawing',
                handler='_insert_all_from_palette'),
    CommandSpec('copy_all', 'Copy all',
                ('suggest', 'clipboard'), '', 'Drawing',
                handler='_copy_all_from_palette'),
    CommandSpec('edit_sheet', 'Edit sheet',
                ('move', 'view', 'dimension'), '', 'Drawing',
                handler='_edit_sheet_from_palette'),
    CommandSpec('fit_sheet', 'Fit sheet',
                ('zoom', 'sheet'), CHORD_FIT, 'Drawing',
                handler='_fit_sheet_from_palette'),
    CommandSpec('actual_size', '1:1',
                ('zoom', 'actual', 'sheet'), '', 'Drawing',
                handler='_actual_size_from_palette'),
    CommandSpec('sheet_3d', 'Sheet | 3D',
                ('tab', 'reference'), '', 'Drawing',
                handler='_toggle_sheet_3d_from_palette'),
    CommandSpec('mark_datum', 'Mark as datum…',
                ('datum', 'y14'), '', 'Drawing',
                handler='_place_datum_from_menu'),
    CommandSpec('declare_tolerance', 'Declare tolerance…',
                ('tolerance', 'gdt', 'fcf'), '', 'Drawing',
                handler='_place_tolerance_from_menu'),
    CommandSpec('declare_dimension', 'Declare dimension…',
                ('dimension',), '', 'Drawing',
                handler='_place_dimension_from_menu'),
    CommandSpec('place_pmi', 'Place PMI here…',
                ('pmi', 'present'), '', 'Drawing',
                handler='_place_present_from_menu'),
    CommandSpec('shortcuts', 'Keyboard Shortcuts',
                ('help', 'keys'), CHORD_HELP, 'Help',
                handler='_show_shortcuts'),
)


def _copy_with_bucket(row, bucket):
    """Stamp §4 tags onto a toolbar item or palette row."""
    from dataclasses import replace

    if bucket is None:
        return row
    return replace(
        row,
        contexts=bucket.contexts,
        drawing_bucket=bucket.drawing_bucket,
        drawing_tier=bucket.drawing_tier,
    )


def _tag_toolbar(items):
    from kenforma.ui.drawing_buckets import bucket_for_toolbar_key
    return tuple(
        _copy_with_bucket(item, bucket_for_toolbar_key(item.key))
        for item in items
    )


def _tag_commands(commands):
    from kenforma.ui.drawing_buckets import bucket_for_palette_key
    return tuple(
        _copy_with_bucket(cmd, bucket_for_palette_key(cmd.key))
        for cmd in commands
    )


PRIMARY_TOOLBAR = _tag_toolbar(PRIMARY_TOOLBAR)
PRIMARY_HISTORY = _tag_toolbar(PRIMARY_HISTORY)
PALETTE_COMMANDS = _tag_commands(PALETTE_COMMANDS)
#: Same object as :data:`PALETTE_COMMANDS`. The Ctrl+K palette, and
#: menu / shortcut rows that carry ``action_attr``, read this registry.
COMMAND_REGISTRY: tuple[CommandSpec, ...] = PALETTE_COMMANDS

#: Chords that branch by context (3D vs Drawing). Not collisions.
SHARED_CONTEXT_CHORDS: frozenset[str] = frozenset(('F', 'Home', 'S'))


def primary_stems() -> tuple[str, ...]:
    """The stems the toolbar must show — one word each."""
    return tuple(item.stem for item in PRIMARY_TOOLBAR)


def primary_keys() -> tuple[str, ...]:
    return tuple(item.key for item in PRIMARY_TOOLBAR)


def history_stems() -> tuple[str, ...]:
    """Undo / Redo — the history group beside Run, not a verb."""
    return tuple(item.stem for item in PRIMARY_HISTORY)


def history_keys() -> tuple[str, ...]:
    """Undo / Redo keys — the history group beside Run, not a verb."""
    return tuple(item.key for item in PRIMARY_HISTORY)


def toolbar_with_history(
    verbs: tuple[ToolbarItem, ...] | None = None,
) -> tuple[ToolbarItem, ...]:
    """Primary verbs with Undo / Redo immediately after Run.

    History is not a creation verb and is not counted in the cap.
    """
    if verbs is None:
        verbs = PRIMARY_TOOLBAR
    items: list[ToolbarItem] = []
    for item in verbs:
        items.append(item)
        if item.key == 'run':
            items.extend(PRIMARY_HISTORY)
    return tuple(items)


def history_enablement(
    *,
    part_undo: bool,
    part_redo: bool,
    editor_focused: bool = False,
    editor_undo: bool = False,
    editor_redo: bool = False,
    source_undo: bool = False,
    source_redo: bool = False,
    chrome_undo: bool = False,
    chrome_redo: bool = False,
) -> tuple[bool, bool, bool, bool]:
    """Menu and toolbar Undo / Redo enabled flags from the live stacks.

    The menu follows the newest of Part / source / chrome (Lead B7).
    The toolbar follows the focused pane: the editor stacks when the
    editor has focus, otherwise the same newest-history mix.
    """
    menu_undo = bool(part_undo or source_undo or chrome_undo)
    menu_redo = bool(part_redo or source_redo or chrome_redo)
    if editor_focused:
        return menu_undo, menu_redo, bool(editor_undo), bool(editor_redo)
    return (
        menu_undo,
        menu_redo,
        bool(part_undo or source_undo or chrome_undo),
        bool(part_redo or source_redo or chrome_redo),
    )


#: Ranking-only titles. The displayed title stays in the haystack;
#: startswith / sort use these so existing top-1 prefixes hold.
_RANK_TITLE = {
    'component_linear_pattern': 'linear pattern…',
    'component_circular_pattern': 'polar pattern…',
    'delete_component': 'zz unlink body…',
    # Synthetic zz-token: a dictionary fragment (e.g. 'ground') is a
    # title-contains hit and steals other top-1 rows that already share
    # this haystack ('round' in 'ground component').
    'fix_component': 'zzqkxmnv…',
    # Path Mate… must not take 'pat' / 'path' from Hour path (p3970/p3971).
    'path_mate': 'mate path…',
    # Delete Whole Body… must sort after Move/Copy Body… on 'bod'/'body'
    # (UXC MED #4633/#4634). Displayed title stays; 'del' stays Delete Face….
    'delete_body': 'whole body delete…',
    # Extend Surface… must not take 'ext' from Extrude or 'row' from
    # Linear Sketch Pattern (mid-word hit on the 'grow surface' keyword).
    'surface_extend': 'surfaces extend…',
}


def filter_commands(
    query: str,
    commands: tuple[CommandSpec, ...] | list[CommandSpec] | None = None,
) -> list[CommandSpec]:
    """Match ``query`` against title / stem / shortcut / keywords.

    An empty query returns the catalog in definition order. That list
    is what "All commands…" paints. A blank palette field paints
    :func:`empty_query_commands` instead (at most
    :data:`EMPTY_QUERY_LIMIT` rows). No hit returns ``[]`` — the
    palette paints :data:`PALETTE_EMPTY`.

    ``centre`` folds to ``center`` in the query (and in the compared
    title / haystack) so both spellings rank the same row first.

    Component Linear Pattern… and Component Circular Pattern…
    rank on the Linear Pattern / polar-pattern family titles, not
    their displayed titles. Same class of ranking-key change as the
    Clear Datum prefix-family fix: the displayed title stays, the
    startswith / sort string changes, so existing top-1 prefixes
    hold ('comp…' → Configure Component…, 'pat' → Hour path).
    """
    catalog = list(commands if commands is not None else PALETTE_COMMANDS)
    needle = (query or '').strip().lower().replace('centre', 'center')
    if not needle:
        return catalog

    def rank(cmd: CommandSpec) -> tuple[int, str]:
        stem = cmd.stem.lower().replace('centre', 'center')
        displayed = cmd.title.lower().replace('centre', 'center')
        key = cmd.key.lower().replace('centre', 'center')
        hay = cmd.haystack.replace('centre', 'center')
        title = _RANK_TITLE.get(cmd.key, cmd.title).lower().replace(
            'centre', 'center')
        if stem == needle or displayed == needle or key == needle:
            return (0, title)
        if stem.startswith(needle) or title.startswith(needle):
            return (1, title)
        if needle in stem or needle in title:
            return (2, title)
        if needle in hay:
            return (3, title)
        return (9, title)

    hits = [
        cmd for cmd in catalog
        if needle in cmd.haystack.replace('centre', 'center')]
    hits.sort(key=rank)
    return hits


def command_by_key(key: str) -> CommandSpec | None:
    for cmd in PALETTE_COMMANDS:
        if cmd.key == key:
            return cmd
    return None


def command_by_id(command_id: str) -> CommandSpec | None:
    """Look up a catalog row by :attr:`CommandSpec.id` (same as ``key``)."""
    return command_by_key(command_id)


def registry_ids(commands: tuple[CommandSpec, ...] | list[CommandSpec] | None = None
                 ) -> tuple[str, ...]:
    catalog = commands if commands is not None else PALETTE_COMMANDS
    return tuple(cmd.id for cmd in catalog)


def duplicate_registry_ids(
    commands: tuple[CommandSpec, ...] | list[CommandSpec] | None = None,
) -> tuple[str, ...]:
    seen: set[str] = set()
    dupes: list[str] = []
    for command_id in registry_ids(commands):
        if command_id in seen and command_id not in dupes:
            dupes.append(command_id)
        seen.add(command_id)
    return tuple(dupes)


def shortcut_collisions(
    commands: tuple[CommandSpec, ...] | list[CommandSpec] | None = None,
    *,
    shared: frozenset[str] | None = None,
) -> list[tuple[str, tuple[str, str]]]:
    """Non-empty shortcuts used by two catalog ids in the same context.

    :data:`SHARED_CONTEXT_CHORDS` (F, Home, S) may be shared: they
    branch by 3D vs Drawing, the same rule as the shortcut sheet.
    """
    if shared is None:
        shared = SHARED_CONTEXT_CHORDS
    catalog = commands if commands is not None else PALETTE_COMMANDS
    by_chord: dict[str, list[CommandSpec]] = {}
    for cmd in catalog:
        chord = (cmd.shortcut or '').strip()
        if not chord or chord in shared:
            continue
        by_chord.setdefault(chord, []).append(cmd)
    collisions: list[tuple[str, tuple[str, str]]] = []
    for chord, specs in sorted(by_chord.items()):
        for index, left in enumerate(specs):
            for right in specs[index + 1:]:
                if left.contexts & right.contexts:
                    collisions.append((chord, (left.id, right.id)))
    return collisions


def spec_is_enabled(spec: CommandSpec, window=None, source=None) -> bool:
    """Run the spec's enabled predicate, else the live QAction."""
    pred = spec.enabled
    if callable(pred):
        try:
            return bool(pred(window))
        except Exception:
            return False
    if isinstance(pred, str) and pred:
        if window is None:
            return True
        fn = getattr(window, pred, None)
        if callable(fn):
            try:
                return bool(fn())
            except Exception:
                return False
        flag = getattr(window, pred, None)
        if isinstance(flag, bool):
            return flag
        return True
    if source is not None and hasattr(source, 'isEnabled'):
        try:
            return bool(source.isEnabled())
        except Exception:
            return True
    return True


def spec_should_hide(spec: CommandSpec, window=None, source=None) -> bool:
    """True when a disabled predicate should drop the palette row.

    A catalog row with no ``enabled`` predicate (Undo / Redo) keeps the
    old rule: hide only a *visible* greyed QAction. Hiding a QAction
    makes ``isEnabled()`` report false even when the command can still
    run from Ctrl+K.
    """
    if not spec.hide_when_disabled:
        return False
    if spec.enabled is None or spec.enabled == '':
        if source is not None and hasattr(source, 'isVisible'):
            try:
                return bool(source.isVisible()) and not bool(source.isEnabled())
            except Exception:
                return False
        return False
    return not spec_is_enabled(spec, window, source)


def spec_should_grey(spec: CommandSpec, window=None, source=None) -> bool:
    """True when a disabled predicate should paint the row grey.

    A catalog row with no ``enabled`` predicate keeps the current
    paint (Decision 5 / W380g). Only an explicit predicate greys.
    """
    if spec.enabled is None or spec.enabled == '':
        return False
    if spec.hide_when_disabled:
        return False
    return not spec_is_enabled(spec, window, source)


def is_mark_as_command(cmd: CommandSpec) -> bool:
    """Drawing "Mark as …" rows stay out of the blank-field shortlist."""
    return (cmd.title or '').startswith(MARK_AS_PREFIX)


def normalize_recent_keys(raw, *, limit: int | None = RECENT_COMMANDS_LIMIT
                          ) -> list[str]:
    """Most-recent-first command keys, deduped.

    QSettings may hand back a list or, for one entry, a bare string.
    The "All commands…" key is not a command and is dropped.
    """
    if raw is None:
        return []
    if isinstance(raw, str):
        items = [raw] if raw.strip() else []
    else:
        try:
            items = list(raw)
        except TypeError:
            return []
    keys: list[str] = []
    for item in items:
        text = str(item).strip()
        if not text or text == ALL_COMMANDS_KEY or text in keys:
            continue
        keys.append(text)
        if limit is not None and len(keys) >= limit:
            break
    return keys


def remember_recent_command(recent, key: str, *,
                            limit: int = RECENT_COMMANDS_LIMIT) -> list[str]:
    """Put ``key`` first. A repeat moves; it does not appear twice."""
    keys = normalize_recent_keys(recent, limit=limit)
    text = (key or '').strip()
    if not text or text == ALL_COMMANDS_KEY:
        return keys
    keys = [item for item in keys if item != text]
    keys.insert(0, text)
    return keys[:limit]


def palette_authoring_mode(*, drawing: bool = False, mate: bool = False,
                           sketch: bool = False) -> str:
    """Which default list a blank palette should lead with.

    A ``.kendraw`` is drawing. Otherwise the viewport chip wins in the
    same order as :func:`kenforma.ui.mate_chrome.chrome_for`: mate,
    then sketch, then part (:data:`MODE_SOLID`).
    """
    if drawing:
        return PALETTE_MODE_DRAWING
    if mate:
        return MODE_MATE
    if sketch:
        return MODE_SKETCH
    return MODE_SOLID


#: Mode verbs first, then the primary toolbar fills to eight.
#: ``search`` is omitted: the palette is already open.
_MODE_PROMOTED: dict[str, tuple[str, ...]] = {
    MODE_SOLID: ('extrude', 'hole', 'fillet', 'sketch'),
    MODE_SKETCH: ('sketch', 'extrude', 'undo', 'redo'),
    MODE_MATE: ('mate', 'interference', 'fit', 'home'),
    # §7: mode-scoped drawing defaults. Part declarations need a 3D face,
    # and New / Open are already on the toolbar.
    PALETTE_MODE_DRAWING: (
        'draw', 'insert_all', 'edit_sheet', 'fit_sheet',
        'export_pdf', 'export_svg', 'save', 'run',
    ),
}


def _promoted_keys(mode: str | None) -> tuple[str, ...]:
    if not mode:
        mode = MODE_SOLID
    return _MODE_PROMOTED.get(mode, _MODE_PROMOTED[MODE_SOLID])


def empty_query_commands(
    commands: tuple[CommandSpec, ...] | list[CommandSpec] | None = None,
    recent_keys=None,
    mode: str | None = None,
    *,
    limit: int = EMPTY_QUERY_LIMIT,
) -> list[CommandSpec]:
    """Rows for a blank palette field. At most ``limit``.

    Recent keys first (most recent first, deduped), then commands for
    ``mode``, then the primary toolbar, then the rest of the catalog.
    Titles that start with "Mark as" are left out; a typed query still
    finds them through :func:`filter_commands`.
    """
    catalog = list(commands if commands is not None else PALETTE_COMMANDS)
    by_key: dict[str, CommandSpec] = {}
    for cmd in catalog:
        by_key.setdefault(cmd.key, cmd)

    chosen: list[CommandSpec] = []
    seen: set[str] = set()

    drawing = mode == PALETTE_MODE_DRAWING
    if drawing:
        from kenforma.ui.drawing_buckets import command_allowed_in_palette

    def take(cmd: CommandSpec | None) -> None:
        if cmd is None or len(chosen) >= limit:
            return
        if cmd.key in seen or cmd.key == ALL_COMMANDS_KEY:
            return
        if is_mark_as_command(cmd):
            return
        # A part recent (Hole, Mate) must not lead a drawing's blank field.
        if drawing and not command_allowed_in_palette(cmd):
            return
        seen.add(cmd.key)
        chosen.append(cmd)

    for key in normalize_recent_keys(recent_keys, limit=None):
        take(by_key.get(key))
        if len(chosen) >= limit:
            return chosen
    for key in _promoted_keys(mode):
        take(by_key.get(key))
    for key in primary_keys():
        if key == 'search':
            continue
        take(by_key.get(key))
    for cmd in catalog:
        take(cmd)
        if len(chosen) >= limit:
            break
    return chosen


def mode_indicators() -> tuple[str, str, str]:
    """Viewport chip words — linguistic, never replaced by glyphs."""
    return (INDICATOR_SOLID, INDICATOR_SKETCH, INDICATOR_MATE)


def mode_names() -> tuple[str, str, str]:
    return (MODE_SOLID, MODE_SKETCH, MODE_MATE)


def always_tier_sheet_html() -> str:
    """Ctrl+? Always-tier table — the same rows INSTALL.md paints."""
    rows = '\n'.join(
        f'<tr><td>{key}</td><td>{action}</td></tr>'
        for key, action in ALWAYS_TIER_ROWS
    )
    return f'<h3>{SHEET_ALWAYS_TIER}</h3>\n<table>\n{rows}\n</table>'


def always_tier_install_markdown() -> str:
    """INSTALL.md Always-tier table — the same rows Ctrl+? paints."""
    lines = ['| Shortcut | Action |', '|---|---|']
    for key, action in ALWAYS_TIER_ROWS:
        lines.append(f'| `{key}` | {action} |')
    return '\n'.join(lines)


def always_tier_table_from_html(html: str) -> tuple[tuple[str, str], ...]:
    """Rows of the Always-tier table only — not a later View dump."""
    match = re.search(
        rf'<h3>{re.escape(SHEET_ALWAYS_TIER)}</h3>\s*<table>(.*?)</table>',
        html,
        flags=re.IGNORECASE | re.DOTALL,
    )
    if match is None:
        return ()
    return tuple(re.findall(r'<tr><td>(.*?)</td><td>(.*?)</td></tr>', match.group(1)))


def always_tier_table_from_install(text: str) -> tuple[tuple[str, str], ...]:
    """Rows of the INSTALL Always-tier markdown table only."""
    start = text.find(f'### {SHEET_ALWAYS_TIER}')
    rest = text[start:] if start != -1 else text
    if start == -1 and '| Shortcut | Action |' not in rest:
        return ()
    table_at = rest.find('| Shortcut | Action |')
    if table_at == -1:
        return ()
    rows: list[tuple[str, str]] = []
    for line in rest[table_at:].splitlines():
        if not line.startswith('|'):
            if rows:
                break
            continue
        cells = [cell.strip() for cell in line.strip().strip('|').split('|')]
        if len(cells) < 2:
            continue
        if cells[0] in {'Shortcut', '---'}:
            continue
        rows.append((cells[0].strip('`'), cells[1]))
    return tuple(rows)


__all__ = (
    'ALL_COMMANDS_KEY',
    'ALL_COMMANDS_TITLE',
    'ALWAYS_TIER',
    'ALWAYS_TIER_ROWS',
    'always_tier_install_markdown',
    'always_tier_sheet_html',
    'always_tier_table_from_html',
    'always_tier_table_from_install',
    'COMMAND_REGISTRY',
    'CHORD_CLOSE',
    'CHORD_CODE_EDITOR',
    'CHORD_COMMIT',
    'CHORD_CONTEXT_MENU',
    'CONTEXT_MENU_SHEET_ACTION',
    'CHORD_FEATURE_DAG',
    'CHORD_FIT',
    'CHORD_HELP',
    'CHORD_HOLE',
    'CHORD_HOME',
    'CHORD_INSERT',
    'CHORD_INTERFERENCE',
    'CHORD_JARVIS',
    'CHORD_MATE',
    'CHORD_MATE_DISTANCE',
    'CHORD_NAMED_FACES',
    'CHORD_NEW',
    'CHORD_NORMAL_TO',
    'CHORD_NUMPAD_VIEWS',
    'CHORD_OPEN',
    'CHORD_PALETTE',
    'CHORD_PALETTE_VIEW',
    'CHORD_PMI',
    'CHORD_PRESENTATION',
    'CHORD_QUIT',
    'CHORD_RECENT',
    'CHORD_REDO',
    'CHORD_REDO_ALT',
    'CHORD_RUN',
    'CHORD_RUN_SOLVE',
    'CHORD_SAVE',
    'CHORD_SKETCH_SNAP',
    'CHORD_SKETCH_TOOLS',
    'CHORD_SAVE_AS',
    'CHORD_SUGGEST',
    'CHORD_SUPPRESS',
    'CHORD_TOGGLE_VIEWPORT',
    'CHORD_UNDO',
    'CHORD_VIEWCUBE',
    'CommandSpec',
    'EMPTY_QUERY_LIMIT',
    'HELP_CHORDS',
    'HelpChord',
    'MARK_AS_PREFIX',
    'MODE_LABEL_FIRST',
    'PALETTE_COMMANDS',
    'PALETTE_MODE_DRAWING',
    'PALETTE_EMPTY',
    'PALETTE_HINT',
    'PALETTE_PLACEHOLDER',
    'PALETTE_TITLE',
    'PRIMARY_HISTORY',
    'PRIMARY_TOOLBAR',
    'PRIMARY_TOOLBAR_LIMIT',
    'RECENT_COMMANDS_LIMIT',
    'RECENT_COMMANDS_SETTING',
    'SHEET_ALWAYS_TIER',
    'SHEET_HOLD',
    'SHEET_PALETTE',
    'SHEET_PALETTE_ROW',
    'SHEET_SAVE',
    'SHEET_SAVE_ROW',
    'SHEET_SEARCH',
    'SKETCH_SNAP_ACTION',
    'SHEET_SEARCH_ROW',
    'SHEET_SEARCH_SCOPE',
    'SHEET_STEMS',
    'STEM_DIMENSION',
    'STEM_DRAW',
    'STEM_EXTRUDE',
    'STEM_FILLET',
    'STEM_FIT',
    'STEM_HOLE',
    'STEM_HOME',
    'STEM_MATE',
    'STEM_NEW',
    'STEM_OPEN',
    'STEM_RUN',
    'STEM_SAVE',
    'STEM_SEARCH',
    'STEM_SHELL',
    'STEM_SKETCH',
    'STEM_REDO',
    'STEM_UNDO',
    'ToolbarItem',
    'command_by_id',
    'command_by_key',
    'duplicate_registry_ids',
    'empty_query_commands',
    'filter_commands',
    'registry_ids',
    'SHARED_CONTEXT_CHORDS',
    'shortcut_collisions',
    'spec_is_enabled',
    'spec_should_grey',
    'spec_should_hide',
    'history_keys',
    'history_stems',
    'is_mark_as_command',
    'mode_indicators',
    'mode_names',
    'normalize_recent_keys',
    'palette_authoring_mode',
    'primary_keys',
    'primary_stems',
    'remember_recent_command',
)
