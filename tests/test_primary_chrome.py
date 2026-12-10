"""
tests/test_primary_chrome.py
============================
Seat 5 bet #3: icon+stem primary toolbar + Ctrl+K / viewport S palette.

Pins the chrome contract — ≤12 primary verbs, one-word stems,
palette empty state, and the shortcuts — so an Onshape-style
icon-only toolbar or a ribbon clone cannot land quietly.
Decision 5: only the strings that promise a behaviour. Palette is
Ctrl+K / viewport S. Save stays Ctrl+S. String drift on that split
is a must-fix, not a caption tweak.

No Qt. The window paints what ``primary_chrome`` names.

What is not in this slice
-------------------------
* Bets 4–5 (safe camera, named-face HUD).
* DualBrep / CADFS / chat-exec AI / ribbon feature-parity.
* A new solver. Palette rows bind tools already in the app.
"""

from kenforma.ui.mate_chrome import (
    INDICATOR_MATE,
    INDICATOR_SKETCH,
    INDICATOR_SOLID,
    MODE_MATE,
    MODE_SKETCH,
    MODE_SOLID,
)
from kenforma.ui.primary_chrome import (
    ALL_COMMANDS_KEY,
    ALL_COMMANDS_TITLE,
    ALWAYS_TIER,
    ALWAYS_TIER_ROWS,
    EMPTY_QUERY_LIMIT,
    MARK_AS_PREFIX,
    PALETTE_MODE_DRAWING,
    RECENT_COMMANDS_LIMIT,
    always_tier_install_markdown,
    always_tier_sheet_html,
    always_tier_table_from_html,
    always_tier_table_from_install,
    MODE_LABEL_FIRST,
    PALETTE_COMMANDS,
    PALETTE_EMPTY,
    PALETTE_HINT,
    PALETTE_PLACEHOLDER,
    PALETTE_TITLE,
    PRIMARY_HISTORY,
    PRIMARY_TOOLBAR,
    PRIMARY_TOOLBAR_LIMIT,
    SHEET_ALWAYS_TIER,
    SHEET_HOLD,
    SHEET_PALETTE,
    SHEET_PALETTE_ROW,
    SHEET_SAVE,
    SHEET_SAVE_ROW,
    SHEET_SEARCH,
    SHEET_SEARCH_ROW,
    SHEET_SEARCH_SCOPE,
    SHEET_STEMS,
    STEM_DIMENSION,
    STEM_DRAW,
    STEM_EXTRUDE,
    STEM_FILLET,
    STEM_HOLE,
    STEM_MATE,
    STEM_NEW,
    STEM_OPEN,
    STEM_RUN,
    STEM_SAVE,
    STEM_REDO,
    STEM_SEARCH,
    STEM_SHELL,
    STEM_SKETCH,
    STEM_UNDO,
    command_by_key,
    empty_query_commands,
    filter_commands,
    mode_indicators,
    mode_names,
    normalize_recent_keys,
    history_enablement,
    history_keys,
    history_stems,
    palette_authoring_mode,
    primary_keys,
    primary_stems,
    remember_recent_command,
    toolbar_with_history,
)


class TestDecision5Strings:
    """Behaviour promises, not every caption."""

    def test_the_palette_empty_state_is_stable(self):
        assert PALETTE_EMPTY == 'No matching commands'
        assert PALETTE_TITLE == 'Command'
        assert PALETTE_PLACEHOLDER == 'Command palette (Ctrl+K; Save stays Ctrl+S)'
        assert SHEET_PALETTE in PALETTE_PLACEHOLDER
        assert 'Save stays' in PALETTE_PLACEHOLDER
        assert SHEET_SAVE in PALETTE_PLACEHOLDER

    def test_the_shortcuts_name_both_invocations(self):
        assert SHEET_PALETTE == 'Ctrl+K'
        assert SHEET_SEARCH == 'S'
        assert SHEET_SAVE == 'Ctrl+S'
        assert SHEET_SEARCH != SHEET_SAVE
        assert SHEET_SEARCH_SCOPE == '3D view'
        assert SHEET_PALETTE in PALETTE_HINT
        assert SHEET_SEARCH in PALETTE_HINT
        assert SHEET_SAVE in PALETTE_HINT
        assert 'editor' in PALETTE_HINT
        assert 'Save stays' in PALETTE_HINT
        assert SHEET_PALETTE_ROW == 'Command palette'
        assert SHEET_SAVE_ROW == 'Save'
        assert '3D view' in SHEET_SEARCH_ROW

    def test_save_is_not_the_palette_chord(self):
        """Bet-name drift must not remap Save onto viewport S."""
        save = command_by_key('save')
        search = command_by_key('search')
        assert save is not None and save.shortcut == SHEET_SAVE
        assert search is not None and search.shortcut == SHEET_PALETTE
        assert save.shortcut != SHEET_SEARCH
        assert search.shortcut != SHEET_SAVE
        assert PALETTE_PLACEHOLDER != 'Type a command…'
        assert SHEET_PALETTE in PALETTE_PLACEHOLDER
        assert SHEET_SAVE in PALETTE_PLACEHOLDER
        assert 'Save stays' in PALETTE_PLACEHOLDER

    def test_always_tier_names_the_shipped_chords(self):
        assert SHEET_ALWAYS_TIER == 'Always-tier'
        assert SHEET_SEARCH in ALWAYS_TIER
        assert SHEET_SAVE in ALWAYS_TIER
        assert ALWAYS_TIER == tuple(key for key, _action in ALWAYS_TIER_ROWS)
        assert ALWAYS_TIER == (
            SHEET_PALETTE, SHEET_SEARCH, SHEET_SAVE,
            'Home', 'F', 'I', SHEET_HOLD,
        )
        save_keys = [key for key, action in ALWAYS_TIER_ROWS
                     if action.startswith(SHEET_SAVE_ROW)]
        assert save_keys == [SHEET_SAVE]

    def test_stems_are_one_word(self):
        for stem in primary_stems():
            assert ' ' not in stem
            assert stem
        assert SHEET_STEMS == 'icon + stem'

    def test_mode_chrome_stays_linguistic(self):
        """U2 label-first for Solid / Sketch / Mate is not stripped."""
        assert mode_names() == (MODE_SOLID, MODE_SKETCH, MODE_MATE)
        assert mode_indicators() == (
            INDICATOR_SOLID, INDICATOR_SKETCH, INDICATOR_MATE,
        )
        assert MODE_SOLID in MODE_LABEL_FIRST
        assert MODE_SKETCH in MODE_LABEL_FIRST
        assert MODE_MATE in MODE_LABEL_FIRST
        assert 'not icon-only' in MODE_LABEL_FIRST


class TestPrimaryToolbarCap:
    """≤12 high-frequency verbs. A thirteenth is a ribbon."""

    def test_there_are_at_most_twelve(self):
        assert len(PRIMARY_TOOLBAR) == PRIMARY_TOOLBAR_LIMIT
        assert PRIMARY_TOOLBAR_LIMIT == 12
        assert 'sketch_dimension' in primary_keys()
        assert 'shell' not in primary_keys()

    def test_the_hour_path_verbs_are_on_it(self):
        keys = primary_keys()
        for key in ('new', 'open', 'save', 'run', 'sketch',
                    'sketch_dimension', 'extrude', 'mate', 'draw', 'search'):
            assert key in keys

    def test_every_item_has_an_icon_key_and_a_stem(self):
        for item in PRIMARY_TOOLBAR:
            assert item.key
            assert item.stem == item.stem.strip()
            assert ' ' not in item.stem
            assert item.action_attr.startswith('_')

    def test_close_and_commit_are_not_primary(self):
        """Long tail — palette / menus, not a file-management ribbon."""
        assert 'close' not in primary_keys()
        assert 'commit' not in primary_keys()

    def test_the_stems_match_the_digest_examples(self):
        stems = primary_stems()
        assert STEM_SKETCH in stems
        assert STEM_EXTRUDE in stems
        assert STEM_MATE in stems
        assert STEM_DRAW in stems
        assert STEM_SEARCH in stems
        assert {STEM_NEW, STEM_OPEN, STEM_SAVE, STEM_RUN,
                STEM_HOLE, STEM_FILLET, STEM_DIMENSION} <= set(stems)
        assert STEM_SHELL not in stems
        shell = command_by_key('shell')
        assert shell is not None
        assert shell.title == 'Shell…'
        assert shell.group == 'Features'
        assert shell.stem == STEM_SHELL


class TestHistoryGroupIsNotAVerb:
    """#2916: Undo / Redo sit immediately after Run, excluded from the cap.

    Mutants this pin refuses:
    * an extra stem in the group (``history_stems()`` is not
      ``(Undo, Redo)``);
    * the group counted in the verb limit (``undo`` lands in
      ``primary_keys()`` or ``PRIMARY_TOOLBAR_LIMIT`` is raised);
    * the group hidden in one mode (the UI sister test paints it
      in both part and sketch);
    * the group parked at the left end instead of beside Run.
    """

    def test_history_group_is_undo_redo_excluded_from_the_verb_limit(self):
        assert history_stems() == (STEM_UNDO, STEM_REDO)
        assert history_keys() == ('undo', 'redo')
        assert len(PRIMARY_HISTORY) == 2
        assert [item.stem for item in PRIMARY_HISTORY] == [
            STEM_UNDO, STEM_REDO,
        ]
        assert 'undo' not in primary_keys()
        assert 'redo' not in primary_keys()
        assert STEM_UNDO not in primary_stems()
        assert STEM_REDO not in primary_stems()
        assert PRIMARY_TOOLBAR_LIMIT == 12
        assert len(PRIMARY_TOOLBAR) <= PRIMARY_TOOLBAR_LIMIT
        # Counting history as verbs would break the cap.
        assert (
            len(PRIMARY_TOOLBAR) + len(PRIMARY_HISTORY)
            > PRIMARY_TOOLBAR_LIMIT
        )

    def test_history_group_sits_immediately_after_run(self):
        keys = [item.key for item in toolbar_with_history()]
        run = keys.index('run')
        assert keys[run + 1] == 'undo'
        assert keys[run + 2] == 'redo'
        assert keys[0] != 'undo'
        stems = [item.stem for item in toolbar_with_history()]
        assert stems[stems.index(STEM_RUN) + 1] == STEM_UNDO
        assert stems[stems.index(STEM_RUN) + 2] == STEM_REDO

    def test_run_undo_redo_sketch_separators(self):
        """#2918 UX 1 — Run | Undo Redo | Sketch."""
        items = toolbar_with_history()
        by_key = {item.key: item for item in items}
        assert by_key['run'].separator_after is True
        assert by_key['undo'].separator_after is False
        assert by_key['redo'].separator_after is True

    def test_history_tooltips_name_the_shortcut(self):
        from kenforma.ui.primary_chrome import CHORD_REDO, CHORD_UNDO

        by_key = {item.key: item for item in PRIMARY_HISTORY}
        assert by_key['undo'].shortcut == CHORD_UNDO
        assert by_key['redo'].shortcut == CHORD_REDO


class TestHistoryEnablement:
    """Toolbar / menu enabled flags track canUndo / canRedo without Qt."""

    def test_both_disabled_when_the_stacks_are_empty(self):
        assert history_enablement(part_undo=False, part_redo=False) == (
            False, False, False, False,
        )

    def test_part_can_undo_enables_menu_and_toolbar(self):
        assert history_enablement(part_undo=True, part_redo=False) == (
            True, False, True, False,
        )

    def test_part_can_redo_enables_menu_and_toolbar(self):
        assert history_enablement(part_undo=False, part_redo=True) == (
            False, True, False, True,
        )

    def test_source_peek_enables_toolbar_when_the_part_cannot(self):
        assert history_enablement(
            part_undo=False, part_redo=False,
            source_undo=True, source_redo=True,
        ) == (True, True, True, True)

    def test_editor_focus_uses_the_editor_stack_only(self):
        """Menu stays on the Part; toolbar follows the editor."""
        assert history_enablement(
            part_undo=True, part_redo=True,
            editor_focused=True,
            editor_undo=False, editor_redo=False,
            source_undo=True, source_redo=True,
        ) == (True, True, False, False)
        assert history_enablement(
            part_undo=False, part_redo=False,
            editor_focused=True,
            editor_undo=True, editor_redo=True,
        ) == (False, False, True, True)

    def test_after_undo_then_redo_the_flags_swap(self):
        after_undo = history_enablement(part_undo=False, part_redo=True)
        after_redo = history_enablement(part_undo=True, part_redo=False)
        assert after_undo == (False, True, False, True)
        assert after_redo == (True, False, True, False)


class TestPaletteFilter:
    """Discoverable, keyboard-first — viewport S / Linear Ctrl+K."""

    def test_empty_query_is_the_whole_catalog(self):
        """``filter_commands('')`` stays the full catalog.

        The blank palette field paints ``empty_query_commands``.
        "All commands…" uses this list so the rest stays reachable.
        """
        assert filter_commands('') == list(PALETTE_COMMANDS)
        assert filter_commands('   ') == list(PALETTE_COMMANDS)

    def test_no_hit_is_empty(self):
        assert filter_commands('xyzzy-not-a-command') == []

    def test_hole_is_findable(self):
        hits = filter_commands('hole')
        assert hits
        assert hits[0].key == 'hole'
        assert command_by_key('hole').shortcut == 'Ctrl+Shift+H'

    def test_boolean_reaches_the_hour_path(self):
        """Honest boolean is the tour, not a DualBrep ribbon."""
        keys = {cmd.key for cmd in filter_commands('union')}
        assert 'hour_path' in keys

    def test_hour_path_is_one_palette_stem(self):
        titles = [cmd.title for cmd in PALETTE_COMMANDS if cmd.title == 'Hour path']
        assert titles == ['Hour path']
        keys = [cmd.key for cmd in PALETTE_COMMANDS if cmd.title == 'Hour path']
        assert keys == ['hour_path']
        assert command_by_key('first_hour') is None
        assert command_by_key('hour_path_tour') is None

    def test_export_step_is_in_the_long_tail(self):
        hits = filter_commands('step')
        assert any(cmd.key == 'export_step' for cmd in hits)

    def test_export_iges_is_in_the_long_tail(self):
        hits = filter_commands('iges')
        assert any(cmd.key == 'export_iges' for cmd in hits)
        assert any(cmd.key == 'import_iges' for cmd in hits)

    def test_datum_is_in_the_long_tail(self):
        hits = filter_commands('datum')
        assert any(cmd.key == 'mark_datum' for cmd in hits)

    def test_search_finds_the_palette_itself(self):
        hits = filter_commands('palette')
        assert any(cmd.key == 'search' for cmd in hits)

    def test_home_and_fit_are_in_the_catalog(self):
        """Bet #4 recovery verbs — palette + View menu, not a ribbon."""
        from kenforma.ui.safe_camera import SHEET_FIT, SHEET_HOME

        home = command_by_key('home')
        fit = command_by_key('fit')
        assert home is not None and home.shortcut == SHEET_HOME
        assert fit is not None and fit.shortcut == SHEET_FIT
        assert any(cmd.key == 'home' for cmd in filter_commands('camera'))
        assert any(cmd.key == 'fit' for cmd in filter_commands('frame'))

    def test_insert_face_id_is_in_the_catalog(self):
        """Bet #5 one-key insert — palette + View menu, not a ribbon."""
        from kenforma.ui.named_face_hud import SHEET_INSERT

        cmd = command_by_key('insert_face')
        assert cmd is not None and cmd.shortcut == SHEET_INSERT
        assert any(cmd.key == 'insert_face' for cmd in filter_commands('hud'))
        assert any(cmd.key == 'insert_face'
                   for cmd in filter_commands('rename_face'))

    def test_parked_systems_are_not_catalogued(self):
        hay = ' '.join(cmd.haystack for cmd in PALETTE_COMMANDS)
        assert 'dualbrep' not in hay
        assert 'cadfs' not in hay
        assert 'sheet-metal' not in hay
        assert 'sync tech' not in hay


class TestEmptyQueryShortlist:
    """Blank Ctrl+K is a short list. Typing still searches everything."""

    def test_blank_field_is_at_most_eight_and_not_mark_as(self):
        rows = empty_query_commands()
        assert len(rows) == EMPTY_QUERY_LIMIT
        assert EMPTY_QUERY_LIMIT == 8
        assert len(PALETTE_COMMANDS) > EMPTY_QUERY_LIMIT
        assert rows != list(PALETTE_COMMANDS)
        assert all(not cmd.title.startswith(MARK_AS_PREFIX) for cmd in rows)
        assert all(cmd.key != ALL_COMMANDS_KEY for cmd in rows)
        assert ALL_COMMANDS_TITLE == 'All commands…'

    def test_part_sketch_mate_and_drawing_lead_with_that_mode(self):
        assert [c.key for c in empty_query_commands(mode=MODE_SOLID)] == [
            'extrude', 'hole', 'fillet', 'sketch',
            'new', 'open', 'save', 'run',
        ]
        assert [c.key for c in empty_query_commands(mode=MODE_SKETCH)] == [
            'sketch', 'extrude', 'undo', 'redo',
            'new', 'open', 'save', 'run',
        ]
        assert [c.key for c in empty_query_commands(mode=MODE_MATE)] == [
            'mate', 'interference', 'fit', 'home',
            'new', 'open', 'save', 'run',
        ]
        drawing = empty_query_commands(mode=PALETTE_MODE_DRAWING)
        assert [c.key for c in drawing] == [
            'draw', 'insert_all', 'edit_sheet', 'fit_sheet',
            'export_pdf', 'export_svg', 'save', 'run',
        ]
        assert all(not c.title.startswith(MARK_AS_PREFIX) for c in drawing)

    def test_authoring_mode_matches_the_viewport_chip(self):
        assert palette_authoring_mode() == MODE_SOLID
        assert palette_authoring_mode(sketch=True) == MODE_SKETCH
        assert palette_authoring_mode(mate=True, sketch=True) == MODE_MATE
        assert palette_authoring_mode(
            drawing=True, mate=True, sketch=True) == PALETTE_MODE_DRAWING

    def test_recents_come_first_and_dedupe(self):
        recent = remember_recent_command([], 'hole')
        recent = remember_recent_command(recent, 'fillet')
        recent = remember_recent_command(recent, 'hole')
        assert recent == ['hole', 'fillet']
        assert recent.count('hole') == 1
        rows = empty_query_commands(recent_keys=recent, mode=MODE_SOLID)
        assert [c.key for c in rows[:2]] == ['hole', 'fillet']
        assert rows[0].key == 'hole'
        assert [c.key for c in rows].count('hole') == 1
        assert [c.key for c in rows].count('fillet') == 1

    def test_remember_caps_and_ignores_the_all_commands_key(self):
        recent: list[str] = []
        for key in ('a', 'b', 'c', 'd', 'e', 'f', 'g', 'h', 'i'):
            recent = remember_recent_command(recent, key)
        assert recent == ['i', 'h', 'g', 'f', 'e', 'd', 'c', 'b']
        assert len(recent) == RECENT_COMMANDS_LIMIT
        assert remember_recent_command(recent, ALL_COMMANDS_KEY) == recent
        assert remember_recent_command(recent, '  ') == recent

    def test_qsettings_string_and_duplicates_normalize(self):
        assert normalize_recent_keys(None) == []
        assert normalize_recent_keys('') == []
        assert normalize_recent_keys('hole') == ['hole']
        assert normalize_recent_keys(
            ['hole', 'hole', ' fit ', ALL_COMMANDS_KEY, 'save']) == [
                'hole', 'fit', 'save']

    def test_a_mark_as_recent_does_not_appear_on_a_blank_query(self):
        rows = empty_query_commands(
            recent_keys=['mark_datum', 'save'], mode=MODE_SOLID)
        assert rows[0].key == 'save'
        assert 'mark_datum' not in [c.key for c in rows]
        assert all(not c.title.startswith(MARK_AS_PREFIX) for c in rows)

    def test_typing_still_searches_the_full_catalog(self):
        assert len(filter_commands('')) == len(PALETTE_COMMANDS)
        assert len(PALETTE_COMMANDS) > EMPTY_QUERY_LIMIT
        hits = filter_commands('datum')
        assert any(cmd.key == 'mark_datum' for cmd in hits)
        assert any(cmd.title.startswith(MARK_AS_PREFIX) for cmd in hits)
        assert len(filter_commands('Mark as')) >= 1
        # A typed query is not capped at the blank-field limit.
        wide = filter_commands('e')
        assert len(wide) > EMPTY_QUERY_LIMIT


class TestTheSheetSourceAgrees:
    """Always-tier helper stays the INSTALL schema. Ctrl+? is the
    shorter user sheet. No Qt import."""

    def test_the_sheet_is_wired_to_the_schema(self):
        """INSTALL still paints the Always-tier helper. Ctrl+? is the
        shorter user sheet and does not paste that developer table."""
        from kenforma.ui.shortcut_sheet import (
            SHORTCUT_SHEET_HTML, shortcut_sheet_rows,
        )

        html = always_tier_sheet_html()
        assert SHEET_PALETTE in html
        assert SHEET_PALETTE_ROW in html
        assert SHEET_SEARCH_ROW in html
        assert SHEET_STEMS in html
        assert SHEET_ALWAYS_TIER in html
        assert 'types S in the editor' in html
        assert 'Save stays Ctrl+S' in html
        rows = dict(shortcut_sheet_rows())
        assert SHEET_PALETTE in rows
        assert 'S' in rows
        assert SHEET_SAVE in rows
        assert SHEET_ALWAYS_TIER not in SHORTCUT_SHEET_HTML


class TestAlwaysTierDocsAgree:
    """INSTALL.md and the Always-tier helper still share one table.
    Ctrl+? no longer pastes that table."""

    @staticmethod
    def _install():
        from pathlib import Path

        root = Path(__file__).resolve().parents[1]
        return (root / 'INSTALL.md').read_text(encoding='utf-8')

    def test_install_and_sheet_name_the_always_tier(self):
        install = self._install()
        html = always_tier_sheet_html()
        assert always_tier_table_from_html(html) == ALWAYS_TIER_ROWS
        assert always_tier_table_from_install(install) == ALWAYS_TIER_ROWS
        assert always_tier_table_from_install(
            always_tier_install_markdown()) == ALWAYS_TIER_ROWS
        from kenforma.ui.shortcut_sheet import SHORTCUT_SHEET_HTML
        assert SHEET_ALWAYS_TIER not in SHORTCUT_SHEET_HTML
        save_row = dict(ALWAYS_TIER_ROWS)[SHEET_SAVE]
        assert save_row.startswith(SHEET_SAVE_ROW)
        assert SHEET_SAVE == 'Ctrl+S'
        assert all(key != 'Cmd/Ctrl+S' for key, _action in ALWAYS_TIER_ROWS)

    def test_view_does_not_dump_always_tier_rows(self):
        from kenforma.ui.mate_chrome import SHEET_HOLD
        from kenforma.ui.shortcut_sheet import SHORTCUT_SHEET_HTML

        for key, action in ALWAYS_TIER_ROWS:
            # Always-tier actions are the long palette sentences. Ctrl+?
            # must not paste that table. Hold M is the exception: its
            # action is the binding, so the sheet repeats that sentence
            # and this check skips that one key.
            if key == SHEET_HOLD:
                continue
            assert (
                f'<tr><td>{key}</td><td>{action}</td></tr>'
                not in SHORTCUT_SHEET_HTML
            )

    def test_install_3d_pan_is_right_drag(self):
        install = self._install()
        start = install.find('### Viewport (3D)')
        end = install.find('### Viewport (sketch preview)')
        assert start != -1 and end > start
        block = install[start:end]
        assert '| Pan | Right drag |' in block
        assert '| Orbit | Middle drag |' in block
        assert '| Orbit (trackpad) | Alt+Left drag |' in block
        assert '| Box-select | Left drag |' in block
        assert '| Pan | Left drag |' not in block
        assert '| Fit to sketch | Right click |' not in block

    def test_ctrl_question_names_trackpad_orbit(self):
        """Trackpad orbit stays in INSTALL. Ctrl+? lists keyboard
        chords, so mouse drags are not rows on that sheet."""
        from kenforma.ui.shortcut_sheet import shortcut_sheet_rows

        install = self._install()
        start = install.find('### Viewport (3D)')
        end = install.find('### Viewport (sketch preview)')
        assert start != -1 and end > start
        block = install[start:end]
        assert '| Orbit (trackpad) | Alt+Left drag |' in block
        assert '| Orbit | Middle drag |' in block
        chords = [chord for chord, _action in shortcut_sheet_rows()]
        assert 'Middle drag' not in chords
        assert 'Alt+Left drag' not in chords
        assert 'Left drag' not in chords

    def test_install_hour_path_name_is_honest(self):
        install = self._install()
        assert 'Hour path after install' in install
        assert '### Step 4 — Hour path' in install
        assert '### Step 4 — First hour' not in install
        assert 'Help → Hour path tour' in install
        assert 'Help → First hour' in install
        assert 'first-hour path' not in install
