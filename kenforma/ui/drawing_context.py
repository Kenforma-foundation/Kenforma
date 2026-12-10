"""Apply drawing-context command visibility.

The §4 table in :mod:`kenforma.ui.drawing_buckets` stays Qt-free. This
module is the only place that hides menus, rebuilds the Drawing menu,
and retargets F / Home. Part and assembly documents restore the
snapshot this module took, so those menus stay as they were.

Strip verbs from unit B are dispatched on ``kind``. An edit calls
``emit(source, target)`` and writes the returned source. An action
calls ``run(drawing, path=...)`` and leaves the source alone.
``available(drawing, target)`` greys a verb out before the click;
a ``Refusal`` from that, from ``emit``, or from ``ActionResult.refused``
is shown on the status line. A verb with no ``kind`` is the older
shape and is still called as ``emit()``.
"""

from __future__ import annotations

import html
import inspect
import logging
from dataclasses import dataclass
from pathlib import Path

_log = logging.getLogger(__name__)

from kenforma.ui.drawing_buckets import (
    ALL_CONTEXTS,
    CONTEXT_ASSEMBLY,
    CONTEXT_DRAWING,
    CONTEXT_PART,
    ADVANCED_CAPTION_ID,
    ADVANCED_SECTION,
    EVERYDAY_GROUPS,
    EXPERT_IDS,
    MENU_LABELS,
    MENU_TITLES,
    MORE_COMMANDS_STEM,
    PROP_COMMAND_ID,
    PROP_CONTEXTS,
    PROP_DRAWING,
    TIER_APP,
    TIER_HEADING,
    TIER_HIDE,
    TIER_OVERFLOW,
    TIER_PRIMARY,
    bucket_for,
    bucket_for_menu_label,
    drawing_visibility,
    drawing_menu_groups,
    expert_verbs_for_menu,
    merged_strip_verbs,
    qt_label,
    verb_caption,
    verbs_for_menu,
)
from kenforma.ui.menu_walk import menu_label, walk_menu
from kenforma.ui.qt_alive import (
    apply_history_action_no_focus,
    apply_no_focus,
    history_toolbar_actions,
    live_qt,
    qt_alive,
    toolbar_widget_for_action,
)

#: Top-level menus removed while a drawing is open (§3.6).
_HIDDEN_TOP_MENUS = frozenset({'View', 'Features', 'Insert'})

#: Submenus that only exist for the 3D view. Tagged hide so a new row
#: under them cannot leak into a drawing untagged.
_HIDE_SUBMENUS = frozenset({
    'Section', 'Sketch on Plane', 'Box-select', 'Reference Geometry',
})

_APP_MENUS = frozenset({
    'File', 'Edit', 'Git', 'Run', 'Export', 'Drawing', 'Help',
    'View', 'Features', 'Insert',
})

#: Sheet-ring keys the preview emits, and the strip ids that are not
#: already a window QAction with its own slot.
_DIRECT_VERBS = frozenset({
    'drawing_preview:move',
    'drawing_preview:fit',
    'drawing_preview:1to1',
    'viewport:tabs',
    'suggest:insert_all',
    'suggest:copy_all',
    'suggest_dimensions',
    'export_pdf',
    'export_svg',
    'rerender',
    'show_3d',
    'show_part_3d',
    'fit_sheet',
    'edit_sheet',
    'actual_size',
    'sheet_3d',
    'insert_all',
    'copy_all',
})


def ui_context(window) -> str:
    """``drawing`` when the open file is a ``.kendraw``, else assembly or part."""
    path = getattr(window, '_file_path', None)
    if path is not None:
        suffix = getattr(path, 'suffix', None)
        if suffix is None:
            suffix = str(path)
            suffix = suffix[suffix.rfind('.'):] if '.' in str(path) else ''
        if str(suffix).lower() == '.kendraw':
            return CONTEXT_DRAWING
    assembly = getattr(getattr(window, '_mate_result', None), 'assembly', None)
    if assembly is not None:
        return CONTEXT_ASSEMBLY
    return CONTEXT_PART


def _action_chord(action) -> str:
    try:
        shortcut = action.shortcut()
        return shortcut.toString() if shortcut else ''
    except RuntimeError:
        return ''


def _action_applies_in_drawing(action) -> bool:
    """Hide-tier and part-only rows do not apply while a drawing is open."""
    try:
        _bucket, tier = read_drawing(action.property(PROP_DRAWING))
        contexts = read_contexts(action.property(PROP_CONTEXTS))
    except RuntimeError:
        return False
    if tier == TIER_HIDE:
        return False
    if contexts is not None and CONTEXT_DRAWING not in contexts:
        return False
    return True


def chords_dead_while_drawing(window) -> frozenset[str]:
    """Chords a QAction still carries for a command that does not apply.

    A drawing must not advertise these on the Ctrl+? sheet. A chord
    that a live drawing command also carries stays.
    """
    live: set[str] = set()
    dead: set[str] = set()

    def take(action) -> None:
        chord = _action_chord(action)
        if not chord:
            return
        try:
            visible = bool(action.isVisible())
            enabled = bool(action.isEnabled())
        except RuntimeError:
            return
        if _action_applies_in_drawing(action) and visible and enabled:
            live.add(chord)
        elif not _action_applies_in_drawing(action):
            dead.add(chord)

    bar = getattr(window, 'menuBar', lambda: None)()
    if bar is not None:
        for action, _group in walk_menu(bar.actions(), ''):
            take(action)
    for action in getattr(window, 'actions', lambda: ())():
        take(action)
    return frozenset(dead - live)


def shortcut_sheet_html(window) -> str:
    """Ctrl+? HTML for the open document.

    Part and assembly paint the full registry. A drawing omits chords
    whose commands do not apply there, so the sheet does not show a
    stale binding.
    """
    from kenforma.ui.primary_chrome import HELP_CHORDS
    from kenforma.ui.shortcut_sheet import (
        SHORTCUT_SHEET_HTML, render_shortcut_sheet_html, shortcut_sheet_groups,
    )

    if ui_context(window) != CONTEXT_DRAWING:
        return SHORTCUT_SHEET_HTML
    omit = chords_dead_while_drawing(window)
    kept = tuple(row for row in HELP_CHORDS if row.chord not in omit)
    return render_shortcut_sheet_html(shortcut_sheet_groups(kept))


def read_contexts(raw):
    """Property value → frozenset, or None when the action is untagged."""
    if raw is None:
        return None
    if isinstance(raw, str):
        return frozenset(part for part in raw.split(',') if part)
    try:
        return frozenset(raw)
    except TypeError:
        return None


def read_drawing(raw) -> tuple:
    """Property value → ``(bucket or None, tier)``."""
    if isinstance(raw, (tuple, list)) and len(raw) >= 2:
        bucket = raw[0] or None
        return bucket, str(raw[1] or '')
    if isinstance(raw, str) and '|' in raw:
        bucket, tier = raw.split('|', 1)
        return (bucket or None), tier
    return None, ''


def tag_fields(action, command_id: str, contexts, bucket, tier: str) -> None:
    """Stamp the three QAction properties the palette and the tests read."""
    action.setProperty(PROP_COMMAND_ID, command_id)
    action.setProperty(PROP_CONTEXTS, tuple(sorted(contexts)))
    action.setProperty(
        PROP_DRAWING, (bucket or '', tier or TIER_APP),
    )


def tag_action(action, row) -> None:
    tag_fields(
        action, row.command_id, row.contexts,
        row.drawing_bucket, row.drawing_tier,
    )


def _already_tagged(action) -> bool:
    return bool(action.property(PROP_COMMAND_ID))


def _each_action(actions, group: str = ''):
    for action in actions:
        if not qt_alive(action):
            continue
        try:
            if action.isSeparator():
                continue
        except (AttributeError, RuntimeError):
            continue
        yield action, group
        submenu = live_qt(action.menu()) if hasattr(action, 'menu') else None
        if submenu is None:
            continue
        try:
            children = submenu.actions()
        except (AttributeError, RuntimeError, TypeError):
            continue
        yield from _each_action(children, menu_label(action))


def _drawing_menu(window):
    bar = live_qt(getattr(window, 'menuBar', lambda: None)())
    if bar is None:
        return None
    try:
        actions = list(bar.actions())
    except (AttributeError, RuntimeError, TypeError):
        return None
    for action in actions:
        if not qt_alive(action):
            continue
        try:
            menu = live_qt(action.menu())
        except (AttributeError, RuntimeError, TypeError):
            continue
        if menu is None:
            continue
        if menu_label(action) == 'Drawing':
            return menu
    return None


def _tag_menu_container(action) -> None:
    label = menu_label(action)
    if label in _HIDE_SUBMENUS:
        tag_fields(
            action, f'menu:{label}', frozenset({CONTEXT_PART, CONTEXT_ASSEMBLY}),
            None, TIER_HIDE,
        )
        return
    if label in _APP_MENUS or label == 'Open Recent':
        row = bucket_for('_recent_menu') if label == 'Open Recent' else None
        if row is not None and label == 'Open Recent':
            tag_action(action, row)
            return
        tag_fields(action, f'menu:{label}', ALL_CONTEXTS, None, TIER_APP)
        return
    tag_fields(
        action, f'untagged:{label}',
        frozenset({CONTEXT_PART, CONTEXT_ASSEMBLY}), None, TIER_HIDE,
    )


def _tag_leaf(action, group: str) -> None:
    if _already_tagged(action):
        return
    label = menu_label(action)
    row = bucket_for_menu_label(label, group)
    if row is not None:
        tag_action(action, row)
        return
    tag_fields(
        action, f'untagged:{group}:{label}',
        frozenset({CONTEXT_PART, CONTEXT_ASSEMBLY}), None, TIER_HIDE,
    )


def tag_recent_menu(window) -> None:
    """Tag File ▸ Open Recent after every rebuild.

    The placeholder stays hide-tier. Real files and Clear Recent stay
    app-global so a drawing can still reopen them. Callers that are
    already in drawing context apply the visibility rule immediately,
    because the new QActions were not in the snapshot.
    """
    menu = live_qt(getattr(window, '_recent_menu', None))
    if menu is None:
        return
    placeholder = bucket_for('recent_placeholder')
    try:
        recent_actions = list(menu.actions())
    except (AttributeError, RuntimeError, TypeError):
        return
    for action in recent_actions:
        try:
            if action.isSeparator():
                continue
        except (AttributeError, RuntimeError):
            continue
        label = menu_label(action)
        if label == '(no recent files)' and placeholder is not None:
            tag_action(action, placeholder)
        elif label == 'Clear Recent':
            tag_fields(action, 'clear_recent', ALL_CONTEXTS, None, TIER_APP)
        else:
            tag_fields(action, 'recent_file', ALL_CONTEXTS, None, TIER_APP)
        if getattr(window, '_drawing_context_on', False):
            _suppress_one(window, action)


def install_command_tags(window) -> None:
    """Tag every menu action once, and bind the drawing palette slots.

    Known window attributes win. Anything the table does not name is
    tagged hide for part and assembly only, so a new menu row fails
    closed in a drawing instead of leaking.
    """
    from kenforma.ui.drawing_buckets import BY_ATTR

    for attr, row in BY_ATTR.items():
        action = getattr(window, attr, None)
        if action is None or not hasattr(action, 'setProperty'):
            continue
        tag_action(action, row)

    recent = live_qt(getattr(window, '_recent_menu', None))
    if recent is not None:
        try:
            owner = live_qt(recent.menuAction())
        except (AttributeError, RuntimeError, TypeError):
            owner = None
        if owner is not None and not _already_tagged(owner):
            row = bucket_for('_recent_menu')
            if row is not None:
                tag_action(owner, row)
    tag_recent_menu(window)

    bar = live_qt(getattr(window, 'menuBar', lambda: None)())
    if bar is not None:
        for action, group in _each_action(bar.actions(), ''):
            if _already_tagged(action):
                continue
            if action.menu() is not None:
                _tag_menu_container(action)
            else:
                _tag_leaf(action, group)

    menu = _drawing_menu(window)
    if menu is not None and getattr(window, '_drawing_menu_part_actions', None) is None:
        window._drawing_menu_part_actions = list(menu.actions())
        window._drawing_menu_widget = menu

    _bind_palette_methods(window)
    _ensure_verb_actions(window)


def _bind_palette_methods(window) -> None:
    def insert_all():
        dispatch_verb(window, 'suggest:insert_all')

    def copy_all():
        dispatch_verb(window, 'suggest:copy_all')

    def edit_sheet():
        dispatch_verb(window, 'drawing_preview:move')

    def fit_sheet():
        dispatch_verb(window, 'drawing_preview:fit')

    def actual_size():
        dispatch_verb(window, 'drawing_preview:1to1')

    def sheet_3d():
        dispatch_verb(window, 'viewport:tabs')

    window._insert_all_from_palette = insert_all
    window._copy_all_from_palette = copy_all
    window._edit_sheet_from_palette = edit_sheet
    window._fit_sheet_from_palette = fit_sheet
    window._actual_size_from_palette = actual_size
    window._toggle_sheet_3d_from_palette = sheet_3d


def _ensure_verb_actions(window) -> None:
    """QActions for strip verbs, reusing the ones the menus already own."""
    store = getattr(window, '_drawing_verb_actions', None)
    if store is None:
        store = {}
        window._drawing_verb_actions = store
    created = getattr(window, '_drawing_created_verbs', None)
    if created is None:
        created = set()
        window._drawing_created_verbs = created

    found = dict(store)
    bar = getattr(window, 'menuBar', lambda: None)()
    if bar is not None:
        for action, _group in _each_action(bar.actions(), ''):
            command_id = action.property(PROP_COMMAND_ID)
            if command_id:
                found[str(command_id)] = action

    from PyQt6.QtGui import QAction

    for verb in merged_strip_verbs():
        action = found.get(verb.id)
        label = MENU_LABELS.get(verb.id, verb.label)
        caption = verb_caption(label)
        if action is None:
            action = QAction(caption, window)
            action.triggered.connect(
                lambda _checked=False, key=verb.id: dispatch_verb(window, key))
            row = bucket_for(verb.id)
            if row is not None:
                tag_action(action, row)
            else:
                tag_fields(
                    action, verb.id, frozenset({CONTEXT_DRAWING}),
                    verb.bucket, verb.tier,
                )
            created.add(verb.id)
        elif verb.id in MENU_LABELS or '&' in (verb.label or ''):
            action.setText(caption)
        tip = str(getattr(verb, 'tooltip', '') or '')
        if tip and not action.toolTip():
            action.setToolTip(plain_tooltip(tip))
        store[verb.id] = action
        found[verb.id] = action


def _remember(window, action) -> None:
    changes = window._drawing_chrome_changes
    key = id(action)
    if key in changes:
        return
    try:
        changes[key] = (
            action, action.isVisible(), action.isEnabled(), action.text(),
        )
    except RuntimeError:
        return


def _suppress_one(window, action) -> None:
    if not qt_alive(action):
        return
    try:
        label = menu_label(action)
        has_menu = action.menu() is not None
    except RuntimeError:
        return
    if has_menu:
        if label in _HIDDEN_TOP_MENUS:
            _remember(window, action)
            action.setVisible(False)
        return
    command_id = str(action.property(PROP_COMMAND_ID) or '')
    _bucket, tier = read_drawing(action.property(PROP_DRAWING))
    contexts = read_contexts(action.property(PROP_CONTEXTS))
    decision = drawing_visibility(tier, contexts)
    rename = command_id == '_hour_path_action'
    if decision is None and not rename:
        return
    _remember(window, action)
    if decision is not None:
        visible, enabled = decision
        action.setVisible(visible)
        if enabled is not None:
            action.setEnabled(enabled)
    if rename:
        action.setText('Hour path panel')


def _suppress_drawing_actions(window) -> None:
    bar = live_qt(getattr(window, 'menuBar', lambda: None)())
    if bar is not None:
        try:
            actions = bar.actions()
        except (AttributeError, RuntimeError, TypeError):
            actions = ()
        for action, _group in _each_action(actions, ''):
            _suppress_one(window, action)
    # Toolbar-only verbs (Extrude) are not in the menu bar. Tag-don't-fork
    # still has to disable them, or the part chord survives a drawing.
    from kenforma.ui.drawing_buckets import BY_ATTR
    for attr in BY_ATTR:
        action = getattr(window, attr, None)
        if qt_alive(action) and hasattr(action, 'setVisible'):
            _suppress_one(window, action)


def _place_verb(window, parent, verb, action) -> None:
    if not qt_alive(parent) or not qt_alive(action):
        return
    action.setVisible(True)
    if action.property(PROP_COMMAND_ID) not in (
            '_suggest_action', '_export_svg_action', '_export_pdf_action',
    ):
        # Suggest and export keep the enabled state
        # _update_drawing_target just set. Strip-only verbs
        # are always available once a drawing is open.
        if verb.id in getattr(window, '_drawing_created_verbs', ()):
            action.setEnabled(True)
    parent.addAction(action)


def _hide_empty_separators(menu) -> None:
    """Drop a separator that has no visible command after it."""
    if not qt_alive(menu):
        return
    try:
        actions = list(menu.actions())
    except (AttributeError, RuntimeError, TypeError):
        return
    for index, action in enumerate(actions):
        try:
            if not action.isSeparator():
                continue
        except RuntimeError:
            continue
        visible_follow = False
        for later in actions[index + 1:]:
            try:
                if later.isSeparator():
                    break
                if later.isVisible():
                    visible_follow = True
                    break
            except RuntimeError:
                continue
        try:
            action.setVisible(visible_follow)
        except RuntimeError:
            continue


def _register_window_action(window, action) -> None:
    """Keep a shortcut alive while its original menu is hidden.

    ``setVisible(False)`` on a shared QAction turns its shortcut off.
    The View menu is hidden in a drawing, which does the same to a
    chord that lives only there. The code-editor action is already
    added to the window for that reason. Diagnostic rows follow it:
    the action stays visible and enabled, and the Drawing menu shows
    it under Advanced.
    """
    from PyQt6.QtCore import Qt

    try:
        action.setVisible(True)
        action.setShortcutContext(Qt.ShortcutContext.WindowShortcut)
    except RuntimeError:
        return
    try:
        if action not in window.actions():
            window.addAction(action)
    except RuntimeError:
        return


def _more_commands_action(window):
    """The palette's Ctrl+K action, captioned ``More commands…``.

    The Drawing menu adds that same QAction, so one shortcut owner
    answers Ctrl+K. A tab in the caption would become a second key
    equivalent on the macOS native menu bar. Leaving the drawing
    restores the part-menu caption.
    """
    action = getattr(window, '_search_action', None)
    if action is None:
        return None
    changes = getattr(window, '_drawing_chrome_changes', None)
    if isinstance(changes, dict) and id(action) not in changes:
        _remember(window, action)
    if action.text() != MORE_COMMANDS_STEM:
        action.setText(MORE_COMMANDS_STEM)
    return action


def _advanced_caption_action(window):
    """Heading caption. ``addSection`` draws no words under ``_QSS_DARK``.

    One action, shared by the submenus that have diagnostic rows. It
    is disabled, so it cannot be triggered, and Ctrl+K does not offer
    it. The font is a heading, separate from a greyed command.
    """
    action = getattr(window, '_drawing_advanced_caption', None)
    if action is not None:
        return action
    from PyQt6.QtGui import QAction, QFont

    action = QAction(ADVANCED_SECTION, window)
    action.setObjectName('drawing.advanced-caption')
    font = QFont()
    font.setPixelSize(11)
    font.setWeight(QFont.Weight.DemiBold)
    action.setFont(font)
    action.setEnabled(False)
    tag_fields(
        action, ADVANCED_CAPTION_ID, frozenset({CONTEXT_DRAWING}),
        '', TIER_HEADING,
    )
    window._drawing_advanced_caption = action
    return action


def _group_menu(window, menu, bucket: str):
    """Reuse one QMenu per group when that submenu is still live.

    ``QMenu.clear`` on the parent does not always delete a submenu, so
    the cache is a win on the common path. A later ``removeAction`` of
    an empty group, or a parent rebuild, can delete the C++ object
    while Python still holds the wrapper. Touching that wrapper is the
    same stale-wrapper crash as ``widgetForAction``.
    """
    from PyQt6.QtWidgets import QMenu

    cache = getattr(window, '_drawing_group_menus', None)
    if cache is None:
        cache = {}
        window._drawing_group_menus = cache
    submenu = live_qt(cache.get(bucket))
    if submenu is None:
        submenu = QMenu(menu)
        cache[bucket] = submenu
    try:
        submenu.clear()
        submenu.setTitle(qt_label(MENU_TITLES[bucket]))
        submenu.setToolTipsVisible(True)
        menu.addMenu(submenu)
    except RuntimeError:
        cache.pop(bucket, None)
        submenu = QMenu(menu)
        cache[bucket] = submenu
        submenu.setTitle(qt_label(MENU_TITLES[bucket]))
        submenu.setToolTipsVisible(True)
        menu.addMenu(submenu)
    return submenu


def _rebuild_drawing_menu(window) -> None:
    """Eleven everyday commands, then one submenu per group that still has verbs.

    Top level, with a separator between groups: Standard layout, Base
    view, Section, Detail; Suggest dimensions, Dimension, GD&T, Datum;
    Parts list, Balloon; Export PDF. Then Layout, Annotate, Sheet, and
    Check & Export. Tables is not a submenu. Title block, Add sheet,
    General notes, and Revision history sit under Sheet.

    Diagnostic rows are always on those submenus, under a separator and
    a disabled Advanced caption that cannot be triggered. ``addSection``
    draws no caption under the shipped stylesheet. Their QActions stay
    visible and enabled, and they are registered on the window, so the
    shortcuts still fire and Ctrl+K can run them. The palette's Ctrl+K
    action is the one More commands row at the end of the top level,
    behind a separator. Palette-tier and hide-tier rows are not added.
    Part context restores the flat snapshot.
    """
    menu = _drawing_menu(window)
    if menu is None:
        return
    if getattr(window, '_drawing_menu_rebuilding', False):
        return
    window._drawing_menu_rebuilding = True
    try:
        _rebuild_drawing_menu_body(window, menu)
    finally:
        window._drawing_menu_rebuilding = False


def _rebuild_drawing_menu_body(window, menu) -> None:
    # Tooltips show on Windows and Linux. The macOS native menu shows none.
    menu = live_qt(menu) or _drawing_menu(window)
    if menu is None:
        return
    try:
        menu.setToolTipsVisible(True)
    except RuntimeError:
        return
    _ensure_verb_actions(window)
    verbs = merged_strip_verbs()
    store = window._drawing_verb_actions
    by_id = {verb.id: verb for verb in verbs}
    expert_actions = []
    for command_id in EXPERT_IDS:
        action = store.get(command_id)
        if action is None:
            continue
        _register_window_action(window, action)
        expert_actions.append(action)
    window._drawing_expert_actions = expert_actions

    menu.clear()
    placed_group = False
    for group in EVERYDAY_GROUPS:
        rows = []
        for command_id in group:
            verb = by_id.get(command_id)
            action = store.get(command_id)
            if verb is None or action is None:
                continue
            rows.append((verb, action))
        if not rows:
            continue
        if placed_group:
            menu.addSeparator()
        for verb, action in rows:
            _place_verb(window, menu, verb, action)
        placed_group = True
    if placed_group:
        menu.addSeparator()

    for bucket in drawing_menu_groups(verbs):
        remaining = verbs_for_menu(verbs, bucket)
        submenu = _group_menu(window, menu, bucket)
        tag_fields(
            submenu.menuAction(), f'heading:{bucket}',
            frozenset({CONTEXT_DRAWING}), bucket, TIER_HEADING,
        )
        placed_primary = False
        separated = False
        placed = 0
        for verb in remaining:
            action = store.get(verb.id)
            if action is None:
                continue
            if (verb.tier == TIER_OVERFLOW and placed_primary
                    and not separated):
                submenu.addSeparator()
                separated = True
            _place_verb(window, submenu, verb, action)
            placed += 1
            if verb.tier == TIER_PRIMARY:
                placed_primary = True
        experts = [
            (verb, store[verb.id])
            for verb in expert_verbs_for_menu(verbs, bucket)
            if store.get(verb.id) is not None
        ]
        if experts:
            submenu.addSeparator()
            submenu.addAction(_advanced_caption_action(window))
            for verb, action in experts:
                _place_verb(window, submenu, verb, action)
                placed += 1
        if placed == 0:
            menu.removeAction(submenu.menuAction())
            continue
        _hide_empty_separators(submenu)

    more = _more_commands_action(window)
    if more is not None:
        menu.addSeparator()
        menu.addAction(more)

    window._drawing_menu_widget = menu
    refresh_verb_availability(window)


def _restore_part_drawing_menu(window) -> None:
    menu = live_qt(getattr(window, '_drawing_menu_widget', None))
    if menu is None:
        menu = _drawing_menu(window)
    actions = getattr(window, '_drawing_menu_part_actions', None)
    if menu is None or not actions:
        return
    try:
        menu.clear()
    except RuntimeError:
        menu = _drawing_menu(window)
        if menu is None:
            return
        try:
            menu.clear()
        except RuntimeError:
            return
    for action in actions:
        if not qt_alive(action):
            continue
        try:
            menu.addAction(action)
        except RuntimeError:
            continue


def _enter_drawing(window) -> None:
    menu = _drawing_menu(window)
    if menu is None:
        return
    if not getattr(window, '_drawing_context_on', False):
        window._drawing_context_on = True
        window._drawing_chrome_changes = {}
        if getattr(window, '_drawing_menu_part_actions', None) is None:
            try:
                window._drawing_menu_part_actions = [
                    action for action in menu.actions() if qt_alive(action)
                ]
            except (AttributeError, RuntimeError, TypeError):
                window._drawing_menu_part_actions = []
            window._drawing_menu_widget = menu
    # Every entry reapplies the tags. The first one records the
    # part-context snapshot; a later one (after _run or undo) forces
    # the same actions back down without rewriting that snapshot.
    _suppress_drawing_actions(window)
    _rebuild_drawing_menu(window)
    populate_toolbar(window, CONTEXT_DRAWING)
    hook_drawing_strip(window)
    refresh_drawing_configuration_combo(window)


def note_part_enabled(window, action, enabled: bool) -> None:
    """Remember the enabled state a refresher just chose.

    While a drawing is open the widget itself stays suppressed. The
    value stored here is what leave restores, so a run or an undo
    that happened during the drawing is not thrown away.
    """
    changes = getattr(window, '_drawing_chrome_changes', None)
    if not changes:
        return
    row = changes.get(id(action))
    if row is None:
        return
    stored, visible, _enabled, text = row
    changes[id(action)] = (stored, visible, bool(enabled), text)


def reapply_drawing_suppression(window) -> None:
    """Hide and disable drawing-suppressed actions again.

    No-op outside a drawing. Does not touch the part-context snapshot.
    """
    if not getattr(window, '_drawing_context_on', False):
        return
    _suppress_drawing_actions(window)


def sync_part_enabled(window, actions) -> None:
    """Fold a refresher's enabled flags into the snapshot, then re-hide."""
    for action in actions:
        if not qt_alive(action):
            continue
        try:
            note_part_enabled(window, action, bool(action.isEnabled()))
        except RuntimeError:
            continue
    reapply_drawing_suppression(window)


def _recompute_enabled(window) -> None:
    """Ask the window for the enabled state the open document wants.

    Sketch, section, and undo own their actions. Restoring the value
    from when the drawing was opened would ignore a run that happened
    in between.
    """
    for name in (
        '_refresh_sketch_on_plane_actions',
        '_refresh_section_actions',
        '_refresh_undo_redo_actions',
    ):
        fn = getattr(window, name, None)
        if callable(fn):
            fn()


def _leave_drawing(window) -> None:
    if not getattr(window, '_drawing_context_on', False):
        populate_toolbar(window, ui_context(window))
        return
    changes = getattr(window, '_drawing_chrome_changes', {}) or {}
    # Clear the flag before the refreshers run, or they would hide
    # the actions again.
    window._drawing_context_on = False
    for action, visible, enabled, text in changes.values():
        if not qt_alive(action):
            continue
        try:
            action.setText(text)
            action.setVisible(visible)
            action.setEnabled(enabled)
        except RuntimeError:
            continue
    window._drawing_chrome_changes = {}
    # Shared View-menu actions stay visible during a drawing so their
    # shortcuts fire while that menu is hidden. Leave puts them back
    # on the part menus and does not leave them hidden.
    for action in getattr(window, '_drawing_expert_actions', ()) or ():
        if not qt_alive(action):
            continue
        try:
            action.setVisible(True)
        except RuntimeError:
            continue
    window._drawing_expert_actions = []
    _restore_part_drawing_menu(window)
    populate_toolbar(window, ui_context(window))
    _recompute_enabled(window)
    refresh_drawing_configuration_combo(window)


def apply_command_context(window) -> None:
    """Show drawing chrome, or put the part menus back.

    No-op until the Drawing menu exists. ``_setup_drawing_dock`` runs
    before ``_setup_menu``, and the first document change happens then.
    """
    if _drawing_menu(window) is None:
        return
    if ui_context(window) == CONTEXT_DRAWING:
        _enter_drawing(window)
    else:
        _leave_drawing(window)


def populate_toolbar(window, context: str | None = None) -> None:
    """Icon + stem. A drawing keeps the five app verbs and their labels.

    Shared QActions are not hidden to drop a toolbar button: ``setVisible``
    would also pull them out of the menus. The bar is cleared and rebuilt.
    """
    from kenforma.ui.drawing_buckets import DRAWING_TOOLBAR_KEYS
    from kenforma.ui.primary_chrome import PRIMARY_TOOLBAR, toolbar_with_history
    from kenforma.ui.primary_icons import icon_for

    tb = live_qt(getattr(window, '_toolbar', None))
    if tb is None:
        return
    chosen = context if context is not None else ui_context(window)
    by_key = {item.key: item for item in PRIMARY_TOOLBAR}
    # History is not a creation verb. It sits immediately after Run
    # in every mode and is not filtered with the drawing five.
    if chosen == CONTEXT_DRAWING:
        verbs = tuple(
            by_key[key] for key in DRAWING_TOOLBAR_KEYS if key in by_key
        )
    else:
        verbs = PRIMARY_TOOLBAR
    items = toolbar_with_history(verbs)
    tb.clear()
    for item in items:
        action = getattr(window, item.action_attr, None)
        if action is None:
            continue
        action.setIcon(icon_for(item.key))
        action.setIconText(item.stem)
        if item.tooltip and not action.toolTip():
            action.setToolTip(item.tooltip)
        if chosen == CONTEXT_DRAWING:
            action.setVisible(True)
        tb.addAction(action)
        if item.action_attr in (
            '_undo_toolbar_action', '_redo_toolbar_action',
        ):
            apply_history_action_no_focus(tb, action)
        if item.separator_after:
            tb.addSeparator()
    _apply_history_button_focus(window)


def _apply_history_button_focus(window) -> None:
    """A toolbar click must not steal the pane Undo will target.

    History buttons are already ``NoFocus``. Apply again only through
    ``qt_alive`` — #3101 and CI 37156092458 segfault when sip still
    thinks a deleted or interned-stale button is live. Do not wrap
    ``QApplication.style()`` on this toolbar.
    """
    tb = live_qt(getattr(window, '_toolbar', None))
    if tb is None:
        return
    for action in history_toolbar_actions(window):
        apply_no_focus(toolbar_widget_for_action(tb, action))


def _preview(window):
    viewport = getattr(window, '_viewport', None)
    if viewport is None:
        return None
    return getattr(viewport, 'drawing_preview', None)


def _suggest_panel(window):
    return getattr(window, '_suggest_panel', None)


@dataclass(frozen=True)
class SheetFeatureHit:
    """A face or hole the strip can hand to an edit verb.

    The sheet hit-test still returns a view box or a dimension box.
    A face picked on the 3D tab, or a selected hole feature, is this
    instead. ``kind`` is ``face`` or ``hole``.

    This is not a policy for one verb. Balloon will take an
    AssemblyView face. That object is passed through as the hit, and
    ``available()`` accepts or refuses it.
    """

    kind: str
    face_id: str = ''
    feature: str = ''
    view: object = None


#: Fallback names when a refusal says the value comes from the caller
#: but its hint does not name the fields, and the verb has no
#: ``caller_fields``. Balloon's item is not one of these: the parts
#: list supplies it.
_CALLER_FIELDS = {
    'sheet': ('size', 'scale'),
    'title_block': ('title_block',),
    'surface_finish': ('kind',),
    'weld': ('weld', 'side'),
}

#: Combo boxes, filled from ``CallerField.choices(drawing, chosen)``.
_COMBO_FIELDS = frozenset({'instance', 'face', 'size', 'direction', 'primary', 'secondary'})


def caller_fields(verb, result) -> tuple:
    """Fields to ask for before retrying an edit, or ``()``.

    A verb that carries ``caller_fields`` (``CallerField`` rows from
    the drawing catalog) wins. Otherwise a hint that starts with
    ``Pass size and scale`` names the fields, and a caller-refusal for
    a known verb uses the pinned list.
    """
    hint = str(getattr(result, 'hint', '') or '')
    parsed = _fields_in_pass_hint(hint)
    described = _descriptor_fields(verb)
    if described and (parsed or _asks_caller(result)):
        if not parsed:
            return described
        wanted = set(parsed)
        chosen = tuple(
            field for field in described if _field_name(field) in wanted
        )
        return chosen or described
    if parsed:
        return parsed
    if not _asks_caller(result):
        return ()
    return _CALLER_FIELDS.get(str(getattr(verb, 'id', '') or ''), ())


def _asks_caller(result) -> bool:
    text = (
        f'{getattr(result, "message", "")} {getattr(result, "hint", "")}'
    ).casefold()
    if 'caller' in text:
        return True
    # View-edit verbs ask in plain words, not "come from the caller".
    return any(
        needle in text
        for needle in (
            'type the face name and a distance',
            'choose horizontal or vertical',
            'type all four edges',
        )
    )


def _fields_in_pass_hint(hint: str) -> tuple[str, ...]:
    text = hint.strip()
    if not text.casefold().startswith('pass '):
        return ()
    sentence = text.split('.', 1)[0][5:]
    fields = []
    for part in sentence.replace(' and ', ',').split(','):
        name = part.strip(' .')
        if name.isidentifier():
            fields.append(name)
    return tuple(fields)


def _export_verb(verb) -> bool:
    # TODO(#2562): an ``export`` flag on the descriptor, not the word
    # "export" in the id or the label.
    ident = f'{getattr(verb, "id", "")} {getattr(verb, "label", "")}'.casefold()
    return 'export' in ident


def _export_suffix(verb) -> str:
    # TODO(#2562): the file suffix belongs on the descriptor.
    ident = f'{getattr(verb, "id", "")} {getattr(verb, "label", "")}'.casefold()
    return 'dwg' if 'dwg' in ident else 'dxf'


def _findings_verb(verb) -> bool:
    # TODO(#2562): a findings flag on the descriptor, not "check" / "stale"
    # parsed out of the id and the label.
    ident = f'{getattr(verb, "id", "")} {getattr(verb, "label", "")}'.casefold()
    if 'export' in ident or 'release' in ident:
        return False
    return str(getattr(verb, 'id', '') or '') == 'check' or 'stale' in ident


def findings_text(result) -> str:
    """One line naming every finding, or ``No findings.``."""
    rows = []
    for item in tuple(getattr(result, 'findings', ()) or ()):
        kind = getattr(item, 'kind', '')
        body = getattr(item, 'item', item)
        rows.append(f'{kind}: {body}' if kind else str(body))
    if not rows:
        return 'No findings.'
    return '; '.join(rows)


def _descriptor_fields(verb) -> tuple:
    """Required ``CallerField`` rows on the verb, or ``()``."""
    if verb is None:
        return ()
    raw = getattr(verb, 'caller_fields', None) or ()
    fields = []
    for field in raw:
        if getattr(field, 'required', True) is False:
            continue
        fields.append(field)
    return tuple(fields)


def _field_name(field) -> str:
    if isinstance(field, str):
        return field
    return str(getattr(field, 'name', '') or '')


def _field_label(field) -> str:
    if isinstance(field, str):
        return field
    label = getattr(field, 'label', None)
    if label:
        return str(label)
    return _field_name(field)


def _choose_sentence(labels: list[str]) -> str:
    """Decision 5: the dialog sentence is the field labels."""
    if not labels:
        return ''
    if len(labels) == 1:
        return f'Choose {labels[0]}.'
    if len(labels) == 2:
        return f'Choose {labels[0]} and {labels[1]}.'
    head = ', '.join(labels[:-1])
    return f'Choose {head}, and {labels[-1]}.'


def _refusal_message(result) -> str:
    if result is None:
        return 'The verb returned nothing.'
    refused = getattr(result, 'refused', None)
    if refused not in (None, '') and refused is not result:
        return _refusal_message(refused)
    message = getattr(result, 'message', None)
    if message:
        return str(message)
    return str(result)


def _refusal_hint(result) -> str:
    if result is None:
        return ''
    refused = getattr(result, 'refused', None)
    if refused not in (None, '') and refused is not result:
        return _refusal_hint(refused)
    return str(getattr(result, 'hint', '') or '')


def refusal_tooltip_body(verb, decision) -> str:
    """Tooltip words. A ``Pass …`` hint is not the primary sentence.

    When the verb declares caller fields, the sentence is their
    labels (``Choose Instance and Face.``). The hint still follows,
    so a literal such as ``<revision>`` stays visible.
    """
    if decision is True:
        return ''
    message = _refusal_message(decision)
    hint = _refusal_hint(decision)
    labels = [label for label in (_field_label(field) for field in _descriptor_fields(verb)) if label]
    if labels and hint.casefold().startswith('pass '):
        primary = _choose_sentence(labels)
        parts = []
        for part in (message, primary, hint):
            if part and part not in parts:
                parts.append(part)
        return ' '.join(parts)
    return refusal_text(decision)


def plain_tooltip(text: str) -> str:
    """A tooltip Qt will not treat as a tag.

    ``<revision>`` is rich text to Qt and disappears. Escaping it
    inside ``<qt>`` keeps the brackets on screen.
    """
    if not text:
        return ''
    body = html.escape(text).replace('\n', '<br>')
    return f'<qt>{body}</qt>'


def _verb_for_id(verb_id):
    for item in _unit_b_verbs():
        if str(getattr(item, 'id', '') or '') == str(verb_id):
            return item
    return None


def tooltip_for(verb_id, decision) -> str:
    """Plain-text tooltip for one verb id in the current catalog."""
    if decision is True:
        tip = str(getattr(_verb_for_id(verb_id), 'tooltip', '') or '')
        return plain_tooltip(tip) if tip else ''
    return plain_tooltip(refusal_tooltip_body(_verb_for_id(verb_id), decision))


def refusal_text(result) -> str:
    """The reason to put in the status bar.

    ``ActionResult.refused`` is a ``Refusal`` or ``None``, the same
    type ``emit`` returns. The status line shows that message.
    """
    if result is None:
        return 'The verb returned nothing.'
    refused = getattr(result, 'refused', None)
    if refused not in (None, '') and refused is not result:
        return refusal_text(refused)
    message = getattr(result, 'message', None)
    if message:
        hint = str(getattr(result, 'hint', '') or '')
        if hint and hint not in str(message):
            return f'{message} {hint}'
        return str(message)
    return str(result)


def _is_refusal(result) -> bool:
    if result is None:
        return True
    if type(result).__name__ == 'Refusal':
        return True
    if getattr(result, 'refused', ''):
        return True
    return (
        getattr(result, 'text', None) is None
        and bool(getattr(result, 'message', None))
    )


def _tell(window, message: str, *, error: bool = False) -> None:
    bar = getattr(window, '_statusbar', None)
    if error and bar is not None and hasattr(bar, 'show_error'):
        bar.show_error(message)
        return
    if bar is not None and hasattr(bar, 'show_message'):
        bar.show_message(message)
        return


def _editor_source(window):
    editor = getattr(window, '_editor', None)
    if editor is None:
        return None
    text = getattr(editor, 'text', None)
    if not callable(text):
        return None
    return text()


def _drawing_object(window):
    preview = _preview(window)
    drawing = getattr(getattr(preview, 'result', None), 'drawing', None)
    if drawing is None:
        panel = getattr(window, '_view_drag_panel', None)
        drawing = getattr(getattr(panel, 'result', None), 'drawing', None)
    return _attach_editor_source(window, drawing)


def _attach_editor_source(window, drawing):
    """``available()`` reads ``kendraw_source`` before the saved file.

    The editor buffer is the drawing the user is looking at. A parts
    list typed and not yet saved has to grey Parts list the same way
    a saved one does.
    """
    if drawing is None:
        return None
    source = _editor_source(window)
    if not isinstance(source, str):
        return drawing
    try:
        drawing.kendraw_source = source
    except Exception:
        _log.exception('could not set drawing.kendraw_source from the editor')
    return drawing


def _imported_source_span():
    try:
        from kenforma.drawing.commands import source_span
    except ImportError:
        return None
    return source_span


def current_hit_target(window, *, span_for=None):
    """The hit an edit verb should receive.

    A sheet click is the dimension or the view under it. A selected
    hole or face is used when the sheet click did not land on either.
    When unit B's ``source_span`` can name that hit, the span is what
    ``emit`` receives. A face or hole it cannot span is passed through.
    """
    hit = _raw_hit(window)
    if hit is None:
        return None
    resolver = span_for if span_for is not None else _imported_source_span()
    if resolver is None:
        return hit
    source = _editor_source(window)
    drawing = _drawing_object(window)
    if not isinstance(source, str) or drawing is None:
        return hit
    try:
        span = resolver(source, drawing, hit)
    except Exception:
        _log.exception('source_span failed; the edit keeps the raw hit')
        return hit
    return hit if span is None else span


def _raw_hit(window):
    explicit = getattr(window, '_drawing_hit', None)
    if explicit is not None:
        return explicit
    preview = _preview(window)
    explicit = getattr(preview, '_drawing_hit', None) if preview is not None else None
    if explicit is not None:
        return explicit
    sheet = _sheet_hit(preview)
    if sheet is not None:
        return sheet
    return _selection_hit(window)


def _sheet_hit(preview):
    view = getattr(preview, '_view', None) if preview is not None else None
    pos = getattr(view, '_context_scene_pos', None) if view is not None else None
    if view is None or pos is None or getattr(view, '_item', None) is None:
        return None
    try:
        sheet = view._sheet_mm(pos)
    except (AttributeError, TypeError):
        _log.exception('sheet hit-test failed')
        return None
    from kenforma.ui.dimension_drag import dimension_at
    from kenforma.ui.view_drag import view_at

    dim = dimension_at(getattr(view, '_dimensions', ()), *sheet)
    if dim is not None:
        return dim
    return view_at(getattr(view, '_boxes', ()), *sheet)


def _selection_hit(window):
    feature = None
    getter = getattr(window, '_selected_feature', None)
    if callable(getter):
        try:
            feature = getter()
        except Exception:
            _log.exception('selected-feature lookup failed')
            feature = None
    params = getattr(feature, 'params', None) or {}
    name = str(
        getattr(window, '_selected_feature_name', '')
        or getattr(feature, 'name', '')
        or ''
    )
    face = str(getattr(window, '_selected_face_identifier', '') or '')
    if params.get('hole_kind') and name:
        return SheetFeatureHit('hole', face_id=face, feature=name)
    if face:
        return SheetFeatureHit('face', face_id=face)
    latest = getattr(getattr(window, '_selection', None), 'latest', None)
    if latest and len(latest) >= 2 and latest[1]:
        return SheetFeatureHit('face', face_id=str(latest[1]))
    return None


def _invoke_emit(emit, source, target, options):
    sig = inspect.signature(emit)
    params = sig.parameters
    has_var_kw = any(
        item.kind is inspect.Parameter.VAR_KEYWORD for item in params.values()
    )
    kwargs = {}
    if 'target' in params or has_var_kw:
        kwargs['target'] = target
    for key, value in options.items():
        if has_var_kw or key in params:
            kwargs[key] = value
    return emit(source, **kwargs)


def _field_choices(field, drawing, chosen) -> tuple[str, ...]:
    """Options for a combo, or ``()`` when the field is typed."""
    name = _field_name(field)
    if name not in _COMBO_FIELDS:
        return ()
    ask = getattr(field, 'choices', None)
    if not callable(ask):
        return ()
    try:
        got = ask(drawing, dict(chosen))
    except Exception:
        _log.exception('caller field choices failed for %s', name)
        return ()
    if not got:
        return ()
    return tuple(str(item) for item in got)


def _default_ask_values(window, verb, fields):
    try:
        from PyQt6.QtWidgets import QInputDialog, QWidget
    except ImportError:
        return None
    parent = window if isinstance(window, QWidget) else None
    title = str(getattr(verb, 'label', '') or getattr(verb, 'id', ''))
    drawing = _drawing_object(window)
    values = {}
    for field in fields:
        name = _field_name(field)
        if not name:
            continue
        label = _field_label(field)
        choices = _field_choices(field, drawing, values)
        if choices:
            text, ok = QInputDialog.getItem(
                parent, title, label, list(choices), 0, False)
        else:
            text, ok = QInputDialog.getText(parent, title, label)
        if not ok:
            return None
        values[name] = str(text).strip()
    return values


def _default_ask_path(window, verb):
    try:
        from PyQt6.QtWidgets import QFileDialog, QWidget
    except ImportError:
        return None
    suffix = _export_suffix(verb)
    stem = 'drawing'
    current = getattr(window, '_file_path', None)
    folder = ''
    export_dir = getattr(window, '_export_dir', None)
    if callable(export_dir):
        try:
            folder = str(export_dir() or '')
        except Exception:
            _log.exception('export directory lookup failed')
            folder = ''
    if current:
        stem = Path(current).stem
    start = str(Path(folder) / f'{stem}.{suffix}') if folder else f'{stem}.{suffix}'
    parent = window if isinstance(window, QWidget) else None
    title = str(getattr(verb, 'label', '') or f'Export {suffix.upper()}')
    chosen, _ = QFileDialog.getSaveFileName(
        parent, title, start,
        f'{suffix.upper()} Files (*.{suffix});;All Files (*)',
    )
    if not chosen:
        return None
    out = Path(chosen)
    if not out.suffix:
        out = out.with_suffix(f'.{suffix}')
    return str(out)


def _apply_source_edit(window, edit) -> None:
    editor = window._editor
    editor.setText(edit.text)
    go = getattr(editor, 'go_to_line', None)
    line = getattr(edit, 'call_line', None)
    if callable(go) and isinstance(line, int):
        go(line)
    window._dirty = True
    update = getattr(window, '_update_title', None)
    if callable(update):
        update()
    summary = getattr(edit, 'summary', '') or 'Updated the drawing.'
    _tell(window, summary)
    run = getattr(window, '_run_now_after_edit', None)
    if not callable(run):
        run = getattr(window, '_run_now', None)
    if callable(run):
        run()


def _dispatch_legacy(window, verb) -> bool:
    """``emit()`` / ``emit(window)`` for a verb that has no ``kind`` yet.

    Which call to make comes from the signature. A ``TypeError`` raised
    inside ``emit`` is that verb failing, not a reason to try the other
    shape.
    """
    emit = getattr(verb, 'emit', None)
    if not callable(emit):
        return False
    try:
        params = list(inspect.signature(emit).parameters.values())
    except (TypeError, ValueError):
        _log.exception('could not read a legacy emit signature')
        emit()
        return True
    needs_window = any(
        item.kind in (
            inspect.Parameter.POSITIONAL_ONLY,
            inspect.Parameter.POSITIONAL_OR_KEYWORD,
        ) and item.default is inspect.Parameter.empty
        for item in params
    )
    if needs_window:
        emit(window)
    else:
        emit()
    return True


def _unit_b_verbs():
    """The drawing-verb catalog, looked up at call time.

    Tests replace ``drawing_buckets.load_drawing_verbs``. Importing the
    function into this module would keep the original.
    """
    from kenforma.ui import drawing_buckets
    return list(drawing_buckets.load_drawing_verbs())


def _availability_decision(verb, drawing, target):
    """``True``, or the ``Refusal`` from ``verb.available``."""
    ask = getattr(verb, 'available', None)
    if not callable(ask):
        return True
    try:
        decision = ask(drawing, target)
    except Exception as exc:
        _log.exception('available() raised for %s', getattr(verb, 'id', verb))
        from types import SimpleNamespace
        return SimpleNamespace(message=str(exc), hint='')
    if decision is True:
        return True
    return decision


def availability_map(window, verbs=None) -> dict:
    """Verb id to ``True`` or a ``Refusal``, from ``available()``.

    The target is the hit as selected: a view box, a dimension, a
    face, a hole, or an AssemblyView face. It is not rewritten into
    a source span first, and no verb id picks a different shape.
    """
    catalog = list(verbs) if verbs is not None else _unit_b_verbs()
    drawing = _drawing_object(window)
    try:
        target = _raw_hit(window)
    except Exception:
        _log.exception('drawing hit lookup failed')
        target = None
    decisions = {}
    for verb in catalog:
        ident = str(getattr(verb, 'id', '') or '')
        if not ident:
            continue
        decisions[ident] = _availability_decision(verb, drawing, target)
    return decisions


def refresh_verb_availability(window, verbs=None) -> None:
    """Grey strip and menu verbs ``available()`` refuses.

    An enabled verb stays clickable. A refusal is the tooltip; the
    status line gets the same words if the verb is invoked anyway.
    """
    catalog = list(verbs) if verbs is not None else _unit_b_verbs()
    decisions = availability_map(window, catalog)
    window._drawing_availability = decisions
    by_id = {
        str(getattr(verb, 'id', '') or ''): verb for verb in catalog
    }
    store = getattr(window, '_drawing_verb_actions', {}) or {}
    # An empty map is "nothing is refused": re-enable every verb the
    # last map may have greyed. Skipping the loop left those buttons
    # disabled, and a disabled button never reaches dispatch.
    painted = decisions if decisions else {
        verb_id: True for verb_id in store
    }
    for verb_id, decision in painted.items():
        action = store.get(verb_id)
        if action is None:
            continue
        ok = decision is True
        verb = by_id.get(verb_id)
        if ok:
            body = str(getattr(verb, 'tooltip', '') or '')
        else:
            body = refusal_tooltip_body(verb, decision)
        try:
            action.setEnabled(ok)
            action.setToolTip(plain_tooltip(body) if body else '')
            action.setStatusTip(body)
        except RuntimeError:
            _log.exception('drawing verb action %s is gone', verb_id)
            continue
    preview = _preview(window)
    painter = getattr(preview, 'set_availability', None)
    if callable(painter):
        painter(decisions)


def _blocked_by_availability(window, verb, target) -> bool:
    """Show ``available()``'s refusal and skip the verb."""
    decision = _availability_decision(verb, _drawing_object(window), target)
    if decision is True:
        return False
    _tell(window, refusal_text(decision), error=True)
    return True


def _dispatch_action(window, verb, *, ask_path) -> None:
    run = getattr(verb, 'run', None)
    if not callable(run):
        _tell(window, f'{getattr(verb, "label", verb)} has no run.', error=True)
        return
    if _blocked_by_availability(window, verb, None):
        return
    drawing = _drawing_object(window)
    if drawing is None:
        _tell(window, 'Run the drawing (F5) so this can use it.', error=True)
        return
    path = None
    if _export_verb(verb):
        ask = ask_path or _default_ask_path
        path = ask(window, verb)
        if not path:
            _tell(window, 'Export needs a path.', error=True)
            return
    try:
        result = run(drawing, path=path)
    except Exception as exc:
        _tell(window, str(exc), error=True)
        return
    if _is_refusal(result):
        _tell(window, refusal_text(result), error=True)
        return
    summary = str(getattr(result, 'summary', '') or getattr(verb, 'label', ''))
    if _findings_verb(verb):
        _tell(window, f'{summary} {findings_text(result)}'.strip())
        _note_verb_use(window, str(getattr(verb, 'id', '') or ''))
        return
    written = getattr(result, 'path', None)
    if written and str(written) not in summary:
        _tell(window, f'{summary} {written}'.strip())
    elif summary:
        _tell(window, summary)
    _note_verb_use(window, str(getattr(verb, 'id', '') or ''))


def _dispatch_edit(window, verb, *, ask_values, span_for) -> None:
    emit = getattr(verb, 'emit', None)
    if not callable(emit):
        _tell(window, f'{getattr(verb, "label", verb)} has no emit.', error=True)
        return
    source = _editor_source(window)
    if not isinstance(source, str):
        _tell(window, 'This drawing has no source to edit.', error=True)
        return
    # available() sees the hit itself. A source span is only the
    # edit payload, and only after the verb has accepted the hit.
    raw = _raw_hit(window)
    if _blocked_by_availability(window, verb, raw):
        return
    target = current_hit_target(window, span_for=span_for)
    try:
        result = _invoke_emit(emit, source, target, {})
    except Exception as exc:
        _tell(window, str(exc), error=True)
        return
    if _is_refusal(result):
        fields = caller_fields(verb, result)
        if fields:
            ask = ask_values or _default_ask_values
            values = ask(window, verb, fields)
            if values is None:
                _tell(window, refusal_text(result), error=True)
                return
            try:
                result = _invoke_emit(emit, source, target, values)
            except Exception as exc:
                _tell(window, str(exc), error=True)
                return
    if _is_refusal(result):
        _tell(window, refusal_text(result), error=True)
        return
    text = getattr(result, 'text', None)
    if not isinstance(text, str):
        _tell(window, 'The verb did not return an edit.', error=True)
        return
    _apply_source_edit(window, result)
    _note_verb_use(window, str(getattr(verb, 'id', '') or ''))


def dispatch_verb(window, key: str, *, verbs=None, ask_path=None,
                  ask_values=None, span_for=None) -> None:
    """Run one strip or sheet-menu verb.

    ``kind='action'`` calls ``run`` and does not edit the source.
    ``kind='edit'`` calls ``emit(source, target)`` and applies the
    source edit, or shows a refusal. A verb with no ``kind`` is called
    the old way, ``emit()`` then ``emit(window)``. ``verbs`` replaces
    the unit B list so a test can pass fakes.
    """
    key = str(key or '')
    if key == 'revise' and verbs is None:
        from kenforma.ui.product_drawing_revision_dialog import (
            open_drawing_revision_dialog,
        )
        open_drawing_revision_dialog(window)
        _note_verb_use(window, 'revise')
        return
    catalog = _unit_b_verbs() if verbs is None else verbs
    for item in catalog:
        if str(getattr(item, 'id', '') or '') != key:
            continue
        kind = getattr(item, 'kind', None)
        if kind == 'action':
            _dispatch_action(window, item, ask_path=ask_path)
            return
        if kind == 'edit':
            _dispatch_edit(
                window, item, ask_values=ask_values, span_for=span_for)
            return
        if _dispatch_legacy(window, item):
            _note_verb_use(window, key)
            return
        break

    preview = _preview(window)
    viewport = getattr(window, '_viewport', None)

    if key == 'rebuild_report':
        open_report = getattr(window, 'open_rebuild_report', None)
        if callable(open_report):
            open_report()
        _note_verb_use(window, 'rebuild_report')
        return
    if key == 'check_drawing':
        open_check = getattr(window, 'open_drawing_check', None)
        if callable(open_check):
            open_check()
        _note_verb_use(window, 'check_drawing')
        return
    if key in ('drawing_preview:move', 'edit_sheet'):
        if preview is not None:
            preview.set_move_mode(not preview.move_mode)
        _note_verb_use(window, 'drawing_preview:move')
        return
    if key in ('drawing_preview:fit', 'fit_sheet'):
        if preview is not None:
            preview.fit_to_window()
        _note_verb_use(window, 'drawing_preview:fit')
        return
    if key in ('drawing_preview:1to1', 'actual_size'):
        if preview is not None:
            preview.reset_zoom()
        _note_verb_use(window, 'drawing_preview:1to1')
        return
    if key in ('viewport:tabs', 'sheet_3d'):
        toggle = getattr(viewport, 'toggle_sheet_and_3d', None)
        if callable(toggle):
            toggle()
        _note_verb_use(window, 'viewport:tabs')
        return
    if key == 'show_3d':
        active = getattr(viewport, 'drawing_tab_active', None)
        toggle = getattr(viewport, 'toggle_sheet_and_3d', None)
        if callable(active) and active() and callable(toggle):
            toggle()
        return
    if key == 'show_part_3d':
        active = getattr(viewport, 'drawing_tab_active', None)
        toggle = getattr(viewport, 'toggle_sheet_and_3d', None)
        if callable(active) and active() and callable(toggle):
            toggle()
        fit = getattr(window, '_fit_to_view', None)
        if callable(fit):
            fit()
        return
    if key in ('suggest:insert_all', 'insert_all'):
        panel = _suggest_panel(window)
        insert = getattr(panel, 'insert_all', None)
        if callable(insert):
            insert()
        _note_verb_use(window, 'suggest:insert_all')
        return
    if key in ('suggest:copy_all', 'copy_all'):
        panel = _suggest_panel(window)
        copy = getattr(panel, 'copy_all', None)
        if callable(copy):
            copy()
        _note_verb_use(window, 'suggest:copy_all')
        return
    if key in ('suggest_dimensions',):
        suggest = getattr(window, '_suggest_dimensions', None)
        if callable(suggest):
            suggest()
        _note_verb_use(window, '_suggest_action')
        return
    if key in ('rerender',):
        run = getattr(window, '_run_now', None)
        if callable(run):
            run()
        return
    if key in ('export_pdf',):
        export = getattr(window, '_export_drawing', None)
        if callable(export):
            export('pdf')
        _note_verb_use(window, '_export_pdf_action')
        return
    if key in ('export_svg',):
        export = getattr(window, '_export_drawing', None)
        if callable(export):
            export('svg')
        _note_verb_use(window, '_export_svg_action')
        return

    if key in _DIRECT_VERBS:
        return
    action = getattr(window, '_drawing_verb_actions', {}).get(key)
    if action is None or key in getattr(window, '_drawing_created_verbs', ()):
        return
    trigger = getattr(action, 'trigger', None)
    if callable(trigger):
        trigger()
    _note_verb_use(window, key)


def _note_verb_use(window, key: str) -> None:
    """MRU ids move to the front of the group's pinned order."""
    previous = tuple(getattr(window, '_drawing_verb_mru', ()) or ())
    mru = (key,) + tuple(item for item in previous if item != key)
    window._drawing_verb_mru = mru[:8]
    preview = _preview(window)
    if preview is not None and hasattr(preview, 'set_verb_mru'):
        preview.set_verb_mru(window._drawing_verb_mru)


def hook_drawing_strip(window) -> None:
    """Connect the drawing tab's strip once it exists."""
    preview = _preview(window)
    if preview is None:
        return
    if not getattr(preview, '_kenforma_verb_hooked', False):
        preview.verb_requested.connect(lambda key: dispatch_verb(window, key))
        preview._kenforma_verb_hooked = True
    source = getattr(preview, 'set_availability_source', None)
    if callable(source):
        source(lambda: availability_map(window))
    # Assigning ``preview._drawing_hit`` has to refresh, not only
    # ``window._drawing_hit``. The panel has no parent window of its
    # own when a test parks it on the viewport.
    preview._drawing_hit_refresh = window._note_drawing_hit_changed
    view = getattr(preview, '_view', None)
    if view is not None:
        # Right-click sets ``_context_scene_pos`` and then emits
        # menu_requested. The panel calls this before it builds the
        # ring, and again after the menu closes.
        view._before_menu = lambda: refresh_verb_availability(window)
    refresh = getattr(preview, 'refresh_availability', None)
    if callable(refresh):
        refresh()
    mru = getattr(window, '_drawing_verb_mru', ())
    if mru and hasattr(preview, 'set_verb_mru'):
        preview.set_verb_mru(mru)
    refresh_drawing_configuration_combo(window)


def activate_fit(window) -> None:
    """F fits the sheet on the Drawing tab, and the camera otherwise."""
    viewport = getattr(window, '_viewport', None)
    active = getattr(viewport, 'drawing_tab_active', None)
    if callable(active) and active():
        preview = _preview(window)
        if preview is not None:
            preview.fit_to_window()
            return
    fit = getattr(window, '_fit_to_view', None)
    if callable(fit):
        fit()


def activate_home(window) -> None:
    """Home fits the sheet on the Drawing tab, and restores the camera otherwise."""
    viewport = getattr(window, '_viewport', None)
    active = getattr(viewport, 'drawing_tab_active', None)
    if callable(active) and active():
        preview = _preview(window)
        if preview is not None:
            preview.fit_to_window()
            return
    home = getattr(window, '_go_home', None)
    if callable(home):
        home()


COMBO_OBJECT_NAME = 'drawingConfigurationCombo'
COMBO_HOST_NAME = 'drawingConfigurationRow'


def populate_configuration_combo(combo, names, current=None,
                                 missing=None) -> None:
    """Fill ``combo`` with ``'(active)'`` plus ``names``. Signals blocked.

    ``missing`` is a pinned name the part does not have. It is shown
    as a selected, disabled ``'<name> (missing)'`` row with a tooltip,
    and the combo stays enabled so ``(active)`` can unpin it.
    """
    from kenforma.ui.drawing_configuration import MISSING_SUFFIX, MISSING_TIP
    from kenforma.ui.drawing_preview_controller import (
        ACTIVE_CONFIGURATION,
        configuration_combo_enabled,
        configuration_combo_entries,
    )

    entries = configuration_combo_entries(names)
    enabled = configuration_combo_enabled(names)
    if not isinstance(missing, str) or not missing or missing in entries:
        missing = None
    if current in (None, ACTIVE_CONFIGURATION) or current not in entries:
        want = ACTIVE_CONFIGURATION
    else:
        want = current
    combo.blockSignals(True)
    try:
        combo.clear()
        combo.addItems(list(entries))
        if missing is not None:
            combo.addItem(missing + MISSING_SUFFIX)
            row = combo.count() - 1
            item = combo.model().item(row)
            if item is not None:
                item.setEnabled(False)
            combo.setCurrentIndex(row)
            combo.setToolTip(MISSING_TIP.format(name=missing))
            combo.setEnabled(True)
        else:
            index = combo.findText(want)
            combo.setCurrentIndex(index if index >= 0 else 0)
            combo.setToolTip('')
            combo.setEnabled(enabled)
    finally:
        combo.blockSignals(False)


def _combo_stylesheet() -> str:
    return """
        QComboBox {
            background: #313244;
            color: #cdd6f4;
            border: none;
            border-radius: 3px;
            padding: 3px 8px;
            font-size: 11px;
            min-width: 140px;
        }
        QComboBox:disabled {
            color: #6c7086;
            background: #181825;
        }
        QComboBox QAbstractItemView {
            background: #1e1e2e;
            color: #cdd6f4;
            selection-background-color: #313244;
        }
        QLabel#drawingConfigurationLabel {
            color: #a6adc8;
            font-size: 10px;
        }
    """


def _ensure_configuration_combo(window):
    """The drawing configuration combo, created once on the preview."""
    preview = _preview(window)
    if preview is None:
        return None
    combo = getattr(window, '_drawing_configuration_combo', None)
    if qt_alive(combo):
        host = getattr(window, '_drawing_configuration_host', None)
        if qt_alive(host) and host.parent() is preview:
            return combo
    try:
        from PyQt6.QtWidgets import QComboBox, QHBoxLayout, QLabel, QWidget
    except ImportError:
        return None

    host = QWidget(preview)
    host.setObjectName(COMBO_HOST_NAME)
    row = QHBoxLayout(host)
    row.setContentsMargins(6, 2, 6, 2)
    row.setSpacing(6)
    label = QLabel('Configuration')
    label.setObjectName('drawingConfigurationLabel')
    combo = QComboBox(host)
    combo.setObjectName(COMBO_OBJECT_NAME)
    combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToContents)
    combo.setStyleSheet(_combo_stylesheet())
    label.setStyleSheet(_combo_stylesheet())
    row.addWidget(label)
    row.addWidget(combo, 1)
    layout = preview.layout()
    if layout is not None:
        layout.insertWidget(1, host)
    combo.activated.connect(
        lambda _index=0, w=window: _choose_drawing_configuration(w))
    window._drawing_configuration_combo = combo
    window._drawing_configuration_host = host
    return combo


def refresh_drawing_configuration_combo(window) -> None:
    """Rebuild the combo from the loaded part, or hide it off a drawing."""
    in_drawing = getattr(window, '_drawing_context_on', False)
    host = getattr(window, '_drawing_configuration_host', None)
    if not in_drawing:
        if qt_alive(host):
            host.setVisible(False)
        return
    combo = _ensure_configuration_combo(window)
    if combo is None:
        return
    from kenforma.ui.configuration_panel import configuration_rows
    from kenforma.ui.drawing_preview_controller import (
        drawing_configuration_part,
        drawing_configuration_pin,
    )

    from kenforma.ui.drawing_configuration import (
        MISSING_TIP_WITH_NAMES,
        available_configuration_names,
        missing_configuration_pin,
    )

    drawing = _drawing_object(window)
    part = drawing_configuration_part(drawing)
    names, _active = configuration_rows(part)
    missing = None
    window._drawing_configuration_recovered = ()
    if part is None:
        result = getattr(_preview(window), 'result', None)
        error = getattr(result, 'error', None)
        missing = missing_configuration_pin(
            _editor_source(window), error)
        if missing is not None:
            names = available_configuration_names(result, missing)
            window._drawing_configuration_recovered = names
    populate_configuration_combo(
        combo, names, current=drawing_configuration_pin(drawing),
        missing=missing)
    if missing is not None and names:
        combo.setToolTip(MISSING_TIP_WITH_NAMES.format(name=missing))
    host = getattr(window, '_drawing_configuration_host', None)
    if qt_alive(host):
        host.setVisible(True)


def _choose_drawing_configuration(window) -> None:
    """User picked a combo row. Rewrite the matching ``load_part``."""
    combo = getattr(window, '_drawing_configuration_combo', None)
    if not qt_alive(combo):
        return
    from kenforma.ui.drawing_preview_controller import ACTIVE_CONFIGURATION

    text = combo.currentText()
    name = None if text == ACTIVE_CONFIGURATION else text
    recovered = getattr(window, '_drawing_configuration_recovered', ())
    if name in recovered:
        from kenforma.ui.drawing_configuration import apply_recovered_configuration
        apply_recovered_configuration(window, name, recovered)
        return
    apply = getattr(window, '_apply_drawing_configuration', None)
    if callable(apply):
        apply(name)


__all__ = (
    'activate_fit',
    'activate_home',
    'apply_command_context',
    'dispatch_verb',
    'hook_drawing_strip',
    'install_command_tags',
    'populate_configuration_combo',
    'populate_toolbar',
    'refresh_drawing_configuration_combo',
    'tag_recent_menu',
    'ui_context',
)
