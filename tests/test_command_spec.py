"""
tests/test_command_spec.py
==========================
The Ctrl+K palette reads one declarative CommandSpec registry.

No written spec existed beyond W380g (#2524, empty-query shortlist).
This pins the registry contract: every catalog row is a CommandSpec,
ids are unique, shortcuts do not collide in the same context, a
disabled predicate hides or greys a row, and fuzzy search still
finds the shipped commands.

No Qt. Decision 5 lives in ``tests/test_primary_chrome.py``.
"""

from kenforma.ui.primary_chrome import (
    COMMAND_REGISTRY,
    PALETTE_COMMANDS,
    SHARED_CONTEXT_CHORDS,
    CommandSpec,
    command_by_id,
    command_by_key,
    duplicate_registry_ids,
    filter_commands,
    registry_ids,
    shortcut_collisions,
    spec_is_enabled,
    spec_should_grey,
    spec_should_hide,
)
from kenforma.ui.shortcut_registry import CONTEXT_BRANCHES


#: Queries the live palette already answers. A registry edit that
#: drops haystack coverage of these stems is a behaviour change.
_EXISTING_HITS = (
    ('hole', 'hole'),
    ('wizard', 'hole'),
    ('extrude', 'extrude'),
    ('palette', 'search'),
    ('ctrl+k', 'search'),
    ('debounce', 'auto_run'),
    ('home', 'home'),
    ('save', 'save'),
    ('chamfer', 'chamfer'),
    ('union', 'hour_path'),
    ('config', 'configuration'),
    ('variant', 'configuration'),
    ('explode', 'explode'),
    ('exploded', 'explode'),
    ('animate', 'explode'),
    ('point', 'sketch_point'),
    ('centerline', 'sketch_centerline'),
    ('construction', 'sketch_centerline'),
    ('midpoint line', 'sketch_midpoint_line'),
    ('jog line', 'sketch_jog_line'),
    ('parallelogram', 'sketch_parallelogram'),
    ('center rectangle', 'sketch_center_rectangle'),
    ('centre rectangle', 'sketch_center_rectangle'),
    ('centre', 'sketch_center_rectangle'),
    ('3 point', 'sketch_three_point_arc'),
    ('tangent arc', 'sketch_tangent_arc'),
)


class TestRegistryIsCommandSpec:
    def test_the_palette_reads_one_registry(self):
        assert COMMAND_REGISTRY is PALETTE_COMMANDS
        assert COMMAND_REGISTRY
        for cmd in COMMAND_REGISTRY:
            assert isinstance(cmd, CommandSpec)
            assert cmd.id == cmd.key
            assert cmd.category == cmd.group
            assert cmd.id
            assert cmd.title

    def test_every_row_has_a_trigger_path(self):
        """``action_attr`` or ``handler`` — the palette can fire it."""
        for cmd in COMMAND_REGISTRY:
            assert cmd.action_attr or cmd.handler, cmd.id


class TestIdsAreUnique:
    def test_catalog_ids_are_unique(self):
        ids = registry_ids()
        assert ids
        assert duplicate_registry_ids() == ()
        assert len(ids) == len(set(ids))

    def test_command_by_id_matches_key(self):
        hole = command_by_id('hole')
        assert hole is command_by_key('hole')
        assert hole is not None
        assert hole.id == 'hole'
        assert hole.title == 'Hole Wizard'
        assert command_by_id('no-such-command') is None


class TestNoShortcutCollisions:
    def test_catalog_shortcuts_do_not_collide(self):
        assert shortcut_collisions() == []

    def test_shared_chords_match_the_shortcut_sheet_branches(self):
        assert SHARED_CONTEXT_CHORDS == frozenset(CONTEXT_BRANCHES)

    def test_shared_context_chords_are_not_collisions(self):
        """F / Home / S branch by 3D vs Drawing — same as the sheet."""
        assert 'F' in SHARED_CONTEXT_CHORDS
        left = CommandSpec('fit_a', 'Fit A', shortcut='F',
                           contexts=frozenset(('part', 'drawing')))
        right = CommandSpec('fit_b', 'Fit B', shortcut='F',
                            contexts=frozenset(('drawing',)))
        assert shortcut_collisions((left, right)) == []

    def test_same_chord_same_context_is_a_collision(self):
        left = CommandSpec('a', 'A', shortcut='Ctrl+L',
                           contexts=frozenset(('part',)))
        right = CommandSpec('b', 'B', shortcut='Ctrl+L',
                            contexts=frozenset(('part', 'assembly')))
        assert shortcut_collisions((left, right)) == [
            ('Ctrl+L', ('a', 'b')),
        ]

    def test_empty_shortcuts_are_ignored(self):
        rows = (
            CommandSpec('a', 'A', shortcut=''),
            CommandSpec('b', 'B', shortcut=''),
        )
        assert shortcut_collisions(rows) == []


class TestDisabledPredicate:
    def test_hide_when_disabled_drops_the_row(self):
        hidden = CommandSpec(
            'gone', 'Gone',
            enabled=lambda _window: False,
            hide_when_disabled=True,
        )
        assert spec_is_enabled(hidden) is False
        assert spec_should_hide(hidden) is True
        assert spec_should_grey(hidden) is False

    def test_a_false_predicate_greys_when_not_hidden(self):
        grey = CommandSpec(
            'dim', 'Dim',
            enabled=lambda _window: False,
        )
        assert spec_is_enabled(grey) is False
        assert spec_should_hide(grey) is False
        assert spec_should_grey(grey) is True

    def test_an_enabled_predicate_stays_findable(self):
        live = CommandSpec(
            'live', 'Live',
            enabled=lambda _window: True,
        )
        assert spec_is_enabled(live) is True
        assert spec_should_hide(live) is False
        assert spec_should_grey(live) is False

    def test_catalog_rows_without_a_predicate_do_not_grey(self):
        """W380g paint stays: no explicit predicate, no grey."""
        hole = command_by_id('hole')
        assert hole is not None
        assert hole.enabled is None
        assert spec_should_grey(hole) is False
        undo = command_by_id('undo')
        assert undo is not None
        assert undo.hide_when_disabled is True
        assert undo.action_attr == '_undo_toolbar_action'
        assert undo.handler == '_undo_from_keyboard'
        redo = command_by_id('redo')
        assert redo is not None
        assert redo.action_attr == '_redo_toolbar_action'
        assert redo.handler == '_redo_from_keyboard'

    def test_a_raising_predicate_greys_not_crashes(self):
        def boom(_window):
            raise RuntimeError('predicate exploded')

        broken = CommandSpec('boom', 'Boom', enabled=boom)
        assert spec_is_enabled(broken) is False
        assert spec_should_grey(broken) is True
        assert spec_should_hide(broken) is False

        class BoomWindow:
            def boom(self):
                raise RuntimeError('predicate exploded')

        named = CommandSpec('boom2', 'Boom2', enabled='boom')
        host = BoomWindow()
        assert spec_is_enabled(named, host) is False
        assert spec_should_grey(named, host) is True
        assert spec_should_hide(named, host) is False


#: Frozen user-visible catalog. A later edit that drops, renames, or
#: re-chords a row must update this pin on purpose.
_REGISTRY_SNAPSHOT = (
    ('new', 'New', 'Ctrl+N', ('assembly', 'drawing', 'part')),
    ('open', 'Open', 'Ctrl+O', ('assembly', 'drawing', 'part')),
    ('close', 'Close', 'Ctrl+W', ('assembly', 'drawing', 'part')),
    ('save', 'Save', 'Ctrl+S', ('assembly', 'drawing', 'part')),
    ('save_as', 'Save As', 'Ctrl+Shift+S', ('assembly', 'drawing', 'part')),
    ('insert_part', 'Insert part…', '', ('assembly',)),
    ('new_part_in_context', 'Insert new part…', '', ('assembly',)),
    ('open_hour_sample', 'Open hour-path sample', '', ('assembly', 'drawing', 'part')),
    ('open_bracket', 'Open sample bracket', '', ('assembly', 'drawing', 'part')),
    ('import_dxf', 'Import DXF…', '', ('assembly', 'part')),
    ('import_iges', 'Import IGES…', '', ('assembly', 'part')),
    ('import_step', 'Import STEP…', '', ('assembly', 'part')),
    ('exit', 'Exit', 'Ctrl+Q', ('assembly', 'drawing', 'part')),
    ('undo', 'Undo', 'Ctrl+Z', ('assembly', 'drawing', 'part')),
    ('redo', 'Redo', 'Ctrl+Y', ('assembly', 'drawing', 'part')),
    ('search', 'Command', 'Ctrl+K', ('assembly', 'drawing', 'part')),
    ('auto_run', 'Auto-run', '', ('assembly', 'drawing', 'part')),
    ('run', 'Run', 'F5', ('assembly', 'drawing', 'part')),
    ('run_solve', 'Run with Solve', 'F6', ('assembly', 'part')),
    ('commit', 'Commit…', 'Ctrl+Shift+G', ('assembly', 'drawing', 'part')),
    ('commit_push', 'Commit Push…', '', ('assembly', 'drawing', 'part')),
    ('git_log', 'Log', '', ('assembly', 'drawing', 'part')),
    ('export_step', 'Export STEP…', '', ('assembly', 'drawing', 'part')),
    ('export_iges', 'Export IGES…', '', ('assembly', 'part')),
    ('export_svg', 'Export SVG…', '', ('assembly', 'drawing', 'part')),
    ('export_pdf', 'Export PDF…', '', ('assembly', 'drawing', 'part')),
    ('export_dxf_r2013', 'Export DXF (R2013)…', '', ('assembly', 'drawing', 'part')),
    ('dwg_external_converter', 'Export DWG…', '', ('assembly', 'drawing', 'part')),
    ('mate', 'Mate Two Faces', 'Ctrl+M', ('assembly', 'part')),
    ('move', 'Move', '', ('assembly', 'part')),
    ('sketch', 'Pick a Face', '', ('assembly', 'part')),
    ('sketch_point', 'Point', '', ('part',)),
    ('sketch_centerline', 'Centerline', '', ('part',)),
    ('sketch_dynamic_mirror', 'Dynamic Mirror', '', ('part',)),
    ('sketch_line', 'Line', '', ('part',)),
    ('sketch_midpoint_line', 'Midpoint Line', '', ('part',)),
    ('sketch_jog_line', 'Jog Line', '', ('part',)),
    ('sketch_infinite_line', 'Infinite Line', '', ('part',)),
    ('sketch_rectangle', 'Corner Rectangle', '', ('part',)),
    ('sketch_center_rectangle', 'Center Rectangle', '', ('part',)),
    ('sketch_three_point_corner_rectangle', '3 Point Corner Rectangle', '',
     ('part',)),
    ('sketch_three_point_center_rectangle', '3 Point Center Rectangle', '',
     ('part',)),
    ('sketch_parallelogram', 'Parallelogram', '', ('part',)),
    ('sketch_circle', 'Circle', '', ('part',)),
    ('sketch_perimeter_circle', 'Perimeter Circle', '', ('part',)),
    ('sketch_arc', 'Centerpoint Arc', '', ('part',)),
    ('sketch_tangent_arc', 'Tangent Arc', '', ('part',)),
    ('sketch_three_point_arc', '3 Point Arc', '', ('part',)),
    ('sketch_move', 'Move Entities', '', ('part',)),
    ('sketch_copy', 'Copy Entities', '', ('part',)),
    ('sketch_rotate', 'Rotate Entities', '', ('part',)),
    ('sketch_scale', 'Scale Entities', '', ('part',)),
    ('sketch_stretch', 'Stretch Entities', '', ('part',)),
    ('sketch_text', 'Text', '', ('part',)),
    ('home', 'Home', 'Home', ('assembly', 'drawing', 'part')),
    ('fit', 'Fit', 'F', ('assembly', 'drawing', 'part')),
    ('normal_to', 'Normal To', 'Ctrl+Shift+8', ('assembly', 'part')),
    ('front', 'Front', 'Num 1', ('assembly', 'part')),
    ('back', 'Back', '', ('assembly', 'part')),
    ('left', 'Left', '', ('assembly', 'part')),
    ('right', 'Right', 'Num 3', ('assembly', 'part')),
    ('top', 'Top', 'Num 7', ('assembly', 'part')),
    ('bottom', 'Bottom', '', ('assembly', 'part')),
    ('isometric', 'Isometric', 'Num 0', ('assembly', 'part')),
    ('insert_face', 'Insert face id', 'I', ('assembly', 'drawing', 'part')),
    ('named_faces', 'Named faces', 'Ctrl+Shift+F', ('assembly', 'drawing', 'part')),
    ('sketch_relations', 'Show sketch relations', '', ('assembly', 'part')),
    ('display_delete_relations', 'Display/Delete Relations', '',
     ('assembly', 'part')),
    ('add_relations_automatically', 'Add Relations Automatically', '',
     ('assembly', 'part')),
    ('repair_sketch', 'Repair Sketch…', '',
     ('assembly', 'part')),
    ('sketch_dimensions', 'Show sketch dimensions', '', ('assembly', 'part')),
    ('feature_dag', 'Feature DAG', 'Ctrl+Shift+E', ('assembly', 'part')),
    ('jarvis', 'JARVIS', 'Ctrl+Shift+J', ('assembly', 'part')),
    ('hour_path', 'Hour path', '', ('assembly', 'drawing', 'part')),
    ('interference', 'Interference', 'Ctrl+Shift+I', ('assembly', 'part')),
    ('configuration', 'Configurations', '', ('assembly', 'part')),
    ('explode', 'Exploded Views', '', ('assembly', 'part')),
    ('pmi', 'PMI inspector', 'Ctrl+Shift+T', ('assembly', 'drawing', 'part')),
    ('extrude', 'Extrude', '', ('assembly', 'part')),
    ('sweep', 'Sweep…', '', ('assembly', 'part')),
    ('datum_plane', 'Datum plane', '', ('assembly', 'part')),
    ('ref_axis', 'Axis…', '', ('assembly', 'part')),
    ('ref_point', 'Point…', '', ('assembly', 'part')),
    ('ref_csys', 'Coordinate System…', '', ('assembly', 'part')),
    ('ref_plane_points', 'Plane Through 3 Points…', '', ('assembly', 'part')),
    ('ref_plane_curve', 'Plane Normal to Curve…', '', ('assembly', 'part')),
    ('hole', 'Hole Wizard', 'Ctrl+Shift+H', ('assembly', 'part')),
    ('fillet', 'Fillet…', '', ('assembly', 'part')),
    ('chamfer', 'Chamfer…', '', ('assembly', 'part')),
    ('rib', 'Rib…', '', ('assembly', 'part')),
    ('draft', 'Draft…', '', ('assembly', 'part')),
    ('shell', 'Shell…', '', ('assembly', 'part')),
    ('thicken', 'Thicken…', '', ('assembly', 'part')),
    ('offset_face', 'Offset Face…', '', ('assembly', 'part')),
    ('delete_face', 'Delete Face…', '', ('assembly', 'part')),
    ('paint_face', 'Paint this face…', '', ('assembly', 'part')),
    ('name_face', 'Name this face…', '', ('assembly', 'part')),
    ('edit_feature', 'Edit Feature…', '', ('assembly', 'part')),
    ('rename_feature', 'Rename Feature…', '', ('assembly', 'part')),
    ('suppress_feature', 'Suppress feature', 'Ctrl+Shift+B', ('assembly', 'part')),
    ('draw', 'Suggest dimensions…', 'Ctrl+Shift+D', ('assembly', 'drawing', 'part')),
    ('check_drawing', 'Check Drawing', '', ('drawing',)),
    ('insert_all', 'Insert all', '', ('drawing',)),
    ('copy_all', 'Copy all', '', ('drawing',)),
    ('edit_sheet', 'Edit sheet', '', ('drawing',)),
    ('fit_sheet', 'Fit sheet', 'F', ('drawing',)),
    ('actual_size', '1:1', '', ('drawing',)),
    ('sheet_3d', 'Sheet | 3D', '', ('drawing',)),
    ('mark_datum', 'Mark as datum…', '', ('assembly', 'drawing', 'part')),
    ('declare_tolerance', 'Declare tolerance…', '', ('assembly', 'drawing', 'part')),
    ('declare_dimension', 'Declare dimension…', '', ('assembly', 'drawing', 'part')),
    ('place_pmi', 'Place PMI here…', '', ('assembly', 'drawing', 'part')),
    ('shortcuts', 'Keyboard Shortcuts', 'Ctrl+?', ('assembly', 'drawing', 'part')),
)


class TestRegistrySnapshot:
    def test_id_title_shortcut_and_contexts_are_pinned(self):
        found = tuple(
            (cmd.id, cmd.title, cmd.shortcut, tuple(sorted(cmd.contexts)))
            for cmd in COMMAND_REGISTRY
        )
        assert found == _REGISTRY_SNAPSHOT


class TestFuzzySearchStillFindsExistingCommands:
    def test_known_queries_still_hit(self):
        for query, key in _EXISTING_HITS:
            hits = filter_commands(query)
            assert hits, query
            assert any(cmd.id == key for cmd in hits), (query, key)

    def test_a_miss_is_still_empty(self):
        assert filter_commands('xyzzy-not-a-command') == []
