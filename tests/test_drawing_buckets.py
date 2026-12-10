"""Drawing-context buckets. Qt-free, so the cloud tier runs them.

Pins the §4 table, the §7 blank palette, Q6's shared ≤12 cap, and the
context menus unit A owns. The live menu walk is
``tests/test_ui_drawing_context.py``.
"""

from __future__ import annotations

from pathlib import Path

from kenforma.ui.context_menu import (
    EDGE_IN_PART, EMPTY, FACE_IN_PART, MenuState, Target, entries_for,
    toolbar_entries,
)
from kenforma.ui.drawing_buckets import (
    ADVANCED_CAPTION_ID, ADVANCED_SECTION, CONTEXT_DRAWING, CONTEXT_PART,
    DRAWING_PALETTE_COUNT, DRAWING_TOOLBAR_KEYS, EVERYDAY_GROUPS,
    GROUP_LABELS, GROUP_ORDER, GROUP_VERB_LIMIT, MENU_LABELS,
    MORE_COMMANDS_STEM, PART_SUFFIX, TIER_OVERFLOW, TIER_PRIMARY,
    VISIBLE_TOGETHER_LIMIT, StripVerb, bucket_for_palette_key,
    builtin_strip_verbs, command_allowed_in_context, command_allowed_in_palette,
    drawing_menu_groups, drawing_palette_titles, drawing_toolbar_count,
    drawing_visibility,
    load_drawing_verbs, merged_strip_verbs, overflow_ids, palette_display_title,
    part_markup_keys, primary_ids, rendered_groups, split_group, verbs_for_menu,
    strip_verb_cap, tier_counts, visible_strip,
)
from kenforma.ui.drawing_preview_controller import (
    SHEET_TARGET_DIMENSION, SHEET_TARGET_SHEET, SHEET_TARGET_VIEW,
    sheet_menu_entries,
)
from kenforma.ui.mate_chrome import INDICATOR_DRAWING, viewport_indicator
from kenforma.ui.menu_walk import walk_menu
from kenforma.ui.primary_chrome import (
    PALETTE_COMMANDS, PALETTE_MODE_DRAWING, empty_query_commands,
)
from kenforma.ui.viewport_ring import ring_entries


class _Action:
    def __init__(self, text, children=(), separator=False):
        self._text = text
        self._children = list(children)
        self._separator = separator

    def text(self):
        return self._text

    def isSeparator(self):
        return self._separator

    def menu(self):
        return self if self._children else None

    def actions(self):
        return list(self._children)


def test_drawing_configuration_is_layout_chrome():
    row = bucket_for_palette_key('drawing_configuration')
    assert row is None
    from kenforma.ui.drawing_buckets import bucket_for, TIER_CHROME
    row = bucket_for('drawing:configuration')
    assert row is not None
    assert row.drawing_tier == TIER_CHROME
    assert row.drawing_bucket == 'layout'
    assert CONTEXT_DRAWING in row.contexts


def test_tier_counts_match_the_table():
    counts = tier_counts()
    # Rename Feature… and Suppress feature are hide-tier, the same
    # classification as Edit Feature…. box:Edges, box:Select through,
    # and box:Lasso are hide-tier too. Configurations is hide-tier
    # (View menu + palette, part/assembly only). Exploded Views is
    # hide-tier the same way.
    assert counts['hide'] == 182
    assert counts['primary'] == 7
    assert counts['overflow'] == 6
    assert counts['palette'] == 15
    assert counts['context'] == 11
    assert counts['app'] == 25
    # suggest:ai left with the embedded panel; rebuild_report and
    # check_drawing are the extra overflow rows. chrome + panel sit
    # outside the named tiers.
    # drawing:configuration is the extra chrome row for the load_part combo.
    # Insert Assembly… is the extra assembly-only app row (#3721).
    # Insert part… and Insert new part… are two assembly-only app rows.
    # Sweep… is the extra hide-tier row from the TJ-T6 build.
    # Normal To is hide-tier (View menu + palette + Ctrl+Shift+8).
    # Snap, Construction, Mirror, Offset, Import DXF, Fillet, Chamfer,
    # Rib are hide-tier. Regular Polygon, Centre-point Slot, and Centre
    # Rectangle sit next to the other draw tools in _SKETCH.
    # Import STEP, Import IGES, and Export IGES are part-or-assembly
    # app rows so they stay out of the drawing Ctrl+K reach list.
    # Exploded Views is the extra hide-tier row; Insert Assembly… is
    # the extra app row; drawing:configuration is the extra chrome row.
    # Insert ▸ Reference Geometry adds five hide-tier rows (axis, point,
    # CSys, plane through 3 points, plane normal to curve).
    assert sum(counts.values()) == 249


def test_drawing_group_primary_le_8():
    """Built-in primaries and the merged strip, with unit B loaded, stay ≤8.

    Insert all and Copy all are Ctrl+K-only, so they do not take
    Annotate slots. Surface finish, Balloon, and Hole callout stay
    primary.
    """
    for bucket in GROUP_ORDER:
        assert len(primary_ids(bucket)) <= GROUP_VERB_LIMIT
        assert len(overflow_ids(bucket)) <= GROUP_VERB_LIMIT
    merged = merged_strip_verbs()
    for bucket in GROUP_ORDER:
        primaries = [
            verb.id for verb in merged
            if verb.bucket == bucket and verb.tier == TIER_PRIMARY
        ]
        assert len(primaries) <= GROUP_VERB_LIMIT, (bucket, primaries)
    annotate = [
        verb.id for verb in merged
        if verb.bucket == 'annotate' and verb.tier == TIER_PRIMARY
    ]
    assert 'suggest:insert_all' not in annotate
    assert 'suggest:copy_all' not in annotate
    for verb_id in ('surface_finish', 'balloon', 'hole_callout'):
        assert verb_id in annotate, annotate


def test_empty_drawing_groups_not_rendered():
    """Tables and Sheet render once unit B's verbs are imported.

    An empty extra list is the window from before that module existed:
    those two groups stay hidden.
    """
    assert rendered_groups() == [
        'layout', 'annotate', 'tables', 'sheet', 'check_export',
    ]
    assert rendered_groups(merged_strip_verbs(extra=[])) == [
        'layout', 'annotate', 'check_export',
    ]


def test_drawing_toolbar_is_the_five_app_verbs():
    assert DRAWING_TOOLBAR_KEYS == ('new', 'open', 'save', 'run', 'search')
    assert len(DRAWING_TOOLBAR_KEYS) <= 12
    assert drawing_toolbar_count() == 5


def test_toolbar_plus_visible_verbs_stay_within_12():
    """Layout shows seven verbs beside the five-button toolbar."""
    cap = strip_verb_cap(drawing_toolbar_count())
    assert cap == 7
    shown = visible_strip()
    for bucket, (verbs, _more) in shown.items():
        assert len(verbs) <= GROUP_VERB_LIMIT
        assert len(verbs) <= cap
        assert drawing_toolbar_count() + len(verbs) <= VISIBLE_TOGETHER_LIMIT, bucket
    assert [verb.id for verb in shown['layout'][0]] == [
        'drawing_preview:move', 'drawing_preview:fit',
        'drawing_preview:1to1', 'viewport:tabs',
        'base_view', 'section_view', 'detail_view',
    ]
    assert [verb.label for verb in shown['annotate'][0]] == [
        'Suggest dimensions', 'Dimension', 'Note', 'GD&T', 'Datum',
        'Surface finish', 'Balloon',
    ]
    annotate_more = [verb.label for verb in shown['annotate'][1]]
    assert 'Insert all' not in annotate_more
    assert 'Copy all' not in annotate_more
    assert annotate_more[0] == 'Hole callout'


def test_least_used_verbs_move_to_more_past_twelve():
    """Eight primaries beside five toolbar buttons is 13. The tail goes
    to More…. MRU ids move to the front before that cut."""
    verbs = [
        StripVerb(f'v{i}', f'V{i}', 'layout', TIER_PRIMARY) for i in range(8)
    ]
    verbs.append(StripVerb('old', 'Old', 'layout', TIER_OVERFLOW))
    shown, more = split_group(verbs, toolbar_count=5)
    assert [verb.id for verb in shown] == [f'v{i}' for i in range(7)]
    assert [verb.id for verb in more] == ['v7', 'old']
    assert 5 + len(shown) <= VISIBLE_TOGETHER_LIMIT

    promoted, demoted = split_group(verbs, toolbar_count=5, mru_ids=('v7',))
    assert promoted[0].id == 'v7'
    assert [verb.id for verb in demoted] == ['v6', 'old']
    assert 5 + len(promoted) == 12


def test_a_full_group_fits_when_the_toolbar_leaves_room():
    verbs = [
        StripVerb(f'v{i}', f'V{i}', 'layout', TIER_PRIMARY) for i in range(8)
    ]
    shown, more = split_group(verbs, toolbar_count=4)
    assert len(shown) == 8
    assert more == []
    assert 4 + len(shown) == VISIBLE_TOGETHER_LIMIT


def test_blank_palette_drawing_is_the_eight_drawing_verbs():
    drawing = empty_query_commands(mode=PALETTE_MODE_DRAWING)
    assert [cmd.key for cmd in drawing] == [
        'draw', 'insert_all', 'edit_sheet', 'fit_sheet',
        'export_pdf', 'export_svg', 'save', 'run',
    ]
    assert len(drawing) <= 8
    seeded = empty_query_commands(
        recent_keys=['hole'], mode=PALETTE_MODE_DRAWING)
    assert [cmd.key for cmd in seeded] == [cmd.key for cmd in drawing]
    assert all(command_allowed_in_palette(cmd) for cmd in seeded)


def test_part_modes_keep_their_blank_palette():
    from kenforma.ui.primary_chrome import MODE_MATE, MODE_SKETCH, MODE_SOLID
    assert [c.key for c in empty_query_commands(mode=MODE_SOLID)] == [
        'extrude', 'hole', 'fillet', 'sketch', 'new', 'open', 'save', 'run',
    ]
    assert [c.key for c in empty_query_commands(mode=MODE_SKETCH)] == [
        'sketch', 'extrude', 'undo', 'redo', 'new', 'open', 'save', 'run',
    ]
    assert [c.key for c in empty_query_commands(mode=MODE_MATE)] == [
        'mate', 'interference', 'fit', 'home', 'new', 'open', 'save', 'run',
    ]


def test_rename_feature_stays_out_of_the_drawing_palette():
    """Rename Feature… is a part Features command, like Edit Feature….

    ``drawing_palette_titles(PALETTE_COMMANDS)`` must not list it. The
    solid (part) palette still does.
    """
    titles = drawing_palette_titles(PALETTE_COMMANDS)
    drawing_keys = [
        cmd.key for cmd in PALETTE_COMMANDS
        if command_allowed_in_palette(cmd) and palette_display_title(
            cmd.key, cmd.title, context=CONTEXT_DRAWING) in titles
    ]
    assert 'rename_feature' not in drawing_keys
    assert 'Rename Feature…' not in titles
    solid_keys = [
        cmd.key for cmd in PALETTE_COMMANDS
        if command_allowed_in_context(cmd, CONTEXT_PART)
    ]
    assert 'rename_feature' in solid_keys
    edit = bucket_for_palette_key('edit_feature')
    rename = bucket_for_palette_key('rename_feature')
    assert edit is not None and rename is not None
    assert rename.contexts == edit.contexts
    assert rename.drawing_tier == edit.drawing_tier


def test_all_commands_drawing_count():
    """Same number the live drawing window pins in the display test.

    A verb an empty sheet greys out is not in Ctrl+K, so the list stays 63.
    """
    titles = drawing_palette_titles(PALETTE_COMMANDS)
    assert len(titles) == DRAWING_PALETTE_COUNT
    assert DRAWING_PALETTE_COUNT == 63
    folded = [title.casefold() for title in titles]
    assert len(folded) == len(set(folded))
    assert '(no recent files)' not in titles
    for key in part_markup_keys():
        titled = palette_display_title(key, 'Declare dimension…', context=CONTEXT_DRAWING)
        assert titled.endswith(PART_SUFFIX)
    assert any(title.endswith(PART_SUFFIX) for title in titles)
    assert 'Export IGES…' not in titles
    assert 'Import IGES…' not in titles
    assert 'Import STEP…' not in titles


def test_drawing_verbs_missing_leaves_tables_and_sheet_hidden():
    """No unit-B list hides Tables and Sheet. The import does not."""
    from kenforma.drawing.commands import drawing_verbs
    assert [verb.id for verb in load_drawing_verbs()] == [
        verb.id for verb in drawing_verbs()
    ]
    assert rendered_groups(merged_strip_verbs(extra=[])) == [
        'layout', 'annotate', 'check_export',
    ]

    class _Verb:
        id = 'parts_list'
        label = 'Parts list'
        bucket = 'tables'
        tier = 'primary'

    groups = rendered_groups(merged_strip_verbs(extra=[_Verb()]))
    assert groups == ['layout', 'annotate', 'tables', 'check_export']
    assert 'Parts list' in [
        verb.label for verb in merged_strip_verbs(extra=[_Verb()])
        if verb.bucket == 'tables'
    ]


def test_walk_menu_recurses_and_skips_separators():
    buried = _Action('Mark as nX…')
    section = _Action('&Section', [buried, _Action('', separator=True)])
    view = _Action('&View', [section])
    found = list(walk_menu([view]))
    assert found == [(buried, 'Section')]
    assert GROUP_LABELS['check_export'] == 'Check & Export'
    assert set(GROUP_LABELS) == {
        'layout', 'annotate', 'tables', 'sheet', 'check_export',
    }


def test_hide_tier_is_neither_visible_nor_enabled():
    assert drawing_visibility('hide', frozenset({'part', 'assembly'})) == (False, False)
    assert drawing_visibility('palette', frozenset({'part', 'assembly', 'drawing'})) == (
        False, None)
    assert drawing_visibility('primary', frozenset({'drawing'})) is None
    assert drawing_visibility('', None) == (False, False)


def test_mode_chip_word_is_drawing_on_that_tab():
    class _Chrome:
        indicator = 'SOLID'
    assert viewport_indicator(_Chrome(), drawing_tab=True) == INDICATOR_DRAWING
    assert viewport_indicator(_Chrome(), drawing_tab=False) == 'SOLID'


def test_drawing_context_menus_le_8():
    state = MenuState(has_part=True, drawing_doc=True, can_fit=True, can_home=True)
    face = entries_for(Target(FACE_IN_PART, None, 'Plate.top'), state)
    edge = entries_for(Target(EDGE_IN_PART, None, 'Plate.top.edge_0'), state)
    empty = entries_for(Target(EMPTY), state)
    assert len(face) <= 8 and len(edge) <= 8 and len(empty) <= 8
    assert len(face) == 7 and len(edge) == 5 and len(empty) == 3
    labels = [entry.label for entry in face]
    assert 'Open part to edit' in labels
    assert not any(label.startswith('Mark as') for label in labels)
    assert toolbar_entries(Target(FACE_IN_PART, None, 'Plate.top'), state) == []
    assert ring_entries(state) == []

    for target in (SHEET_TARGET_SHEET, SHEET_TARGET_VIEW, SHEET_TARGET_DIMENSION):
        rows = sheet_menu_entries(
            has_sheet=True, move_mode=False, movable_views=1,
            resizable_dimensions=1, target=target)
        assert 1 <= len(rows) <= 8


def test_part_face_menu_still_carries_mark_as():
    """Q4: part context is unchanged. Modifiers… is a later unit."""
    state = MenuState(has_part=True, drawing_doc=False)
    rows = entries_for(Target(FACE_IN_PART, None, 'Plate.top'), state)
    labels = []
    for entry in rows:
        nested = getattr(entry, 'entries', None)
        if getattr(entry, 'title', None) is not None and nested is not None:
            labels.extend(item.label for item in nested)
        else:
            labels.append(entry.label)
    assert 'Mark as nX…' in labels
    assert len(labels) > 8


def test_builtin_strip_verbs_are_labelled():
    for verb in builtin_strip_verbs():
        assert verb.label
        assert verb.tier in (TIER_PRIMARY, TIER_OVERFLOW)


def test_parts_list_is_top_level_and_revision_sits_under_sheet():
    verbs = merged_strip_verbs()
    assert EVERYDAY_GROUPS == (
        ('standard_layout', 'base_view', 'section_view', 'detail_view'),
        ('_suggest_action', 'dimension', 'gdt', 'datum_symbol'),
        ('parts_list', 'balloon'),
        ('_export_pdf_action',),
    )
    assert drawing_menu_groups(verbs) == [
        'layout', 'annotate', 'sheet', 'check_export',
    ]
    sheet = [verb.id for verb in verbs_for_menu(verbs, 'sheet')]
    assert sheet[-1] == 'units'
    assert 'revision_block' in sheet
    assert 'note' in sheet
    assert 'add_sheet' in sheet
    assert 'title_block' in sheet
    assert 'parts_list' not in sheet
    assert verbs_for_menu(verbs, 'tables') == []
    assert MENU_LABELS['note'] == 'General notes…'
    assert MENU_LABELS['revision_block'] == 'Revision history'
    assert MENU_LABELS['revise'] == 'Revise…'


def test_decision_5_labels_are_the_literals():
    """Decision 5: the words the user reads, not a renamed constant."""
    from kenforma.ui.primary_chrome import HELP_CHORDS

    root = Path(__file__).resolve().parents[1]
    buckets = (root / 'kenforma/ui/drawing_buckets.py').read_text(encoding='utf-8')
    assert "ADVANCED_SECTION = 'Advanced'" in buckets
    assert "MORE_COMMANDS_STEM = 'More commands…'" in buckets
    assert "ADVANCED_CAPTION_ID = 'drawing:advanced-caption'" in buckets
    assert ADVANCED_SECTION == 'Advanced'
    assert MORE_COMMANDS_STEM == 'More commands…'
    assert ADVANCED_CAPTION_ID == 'drawing:advanced-caption'
    context = (root / 'kenforma/ui/drawing_context.py').read_text(encoding='utf-8')
    assert "getattr(window, '_search_action', None)" in context
    assert list(GROUP_LABELS.values()) == [
        'Layout', 'Annotate', 'Tables', 'Sheet', 'Check & Export',
    ]
    drawing = [
        (row.group, row.chord, row.action)
        for row in HELP_CHORDS if row.group == 'Drawing'
    ]
    assert drawing == [
        ('Drawing', 'F', 'Fit the sheet'),
        ('Drawing', 'Ctrl+Shift+D', 'Suggest dimensions on the open drawing'),
        ('Drawing', 'Ctrl+K', 'Open the Command palette'),
    ]


# ── Unit B verb dispatch (fakes; B's module is not required) ─────────────────

class _Editor:
    def __init__(self, text='d = Drawing()\n'):
        self._text = text
        self.lines = []

    def text(self):
        return self._text

    def setText(self, text):
        self._text = text

    def go_to_line(self, line):
        self.lines.append(line)


class _Status:
    def __init__(self):
        self.messages = []
        self.errors = []

    def show_message(self, message):
        self.messages.append(message)

    def show_error(self, message):
        self.errors.append(message)


class _Host:
    def __init__(self, source='d = Drawing()\n', drawing=None):
        self._editor = _Editor(source)
        self._statusbar = _Status()
        self._dirty = False
        self._runs = []
        self._drawing_hit = None
        self._view_drag_panel = type('Panel', (), {})()
        self._view_drag_panel.result = type('Result', (), {'drawing': drawing})()

    def _run_now(self):
        self._runs.append(1)

    def _update_title(self):
        self._titled = True


def _verb(**kwargs):
    from types import SimpleNamespace
    base = dict(bucket='annotate', tier='primary', emit=None, run=None, kind='edit')
    base.update(kwargs)
    return SimpleNamespace(**base)


def _edit(text, summary='Inserted.', line=2):
    from types import SimpleNamespace
    return SimpleNamespace(text=text, call_line=line, summary=summary)


def _refusal(message, hint=''):
    from types import SimpleNamespace
    return SimpleNamespace(message=message, hint=hint)


def test_edit_verb_applies_source_and_passes_the_hit():
    from kenforma.ui.drawing_context import dispatch_verb

    host = _Host()
    hit = type('ViewBox', (), {
        'index': 0, 'x_min': 0.0, 'y_min': 0.0, 'x_max': 10.0, 'y_max': 10.0,
    })()
    host._drawing_hit = hit
    seen = {}

    def emit(source, target=None, **options):
        seen['target'] = target
        seen['source'] = source
        return _edit(source + '# placed\n', 'Inserted a dimension.')

    dispatch_verb(host, 'dimension', verbs=[
        _verb(id='dimension', label='Dimension', emit=emit),
    ])
    assert seen['target'] is hit
    assert host._editor.text().endswith('# placed\n')
    assert host._editor.lines == [2]
    assert host._dirty is True
    assert host._runs == [1]
    assert host._statusbar.errors == []
    assert host._statusbar.messages == ['Inserted a dimension.']


def test_edit_refusal_changes_nothing():
    from kenforma.ui.drawing_context import dispatch_verb

    host = _Host(source='keep\n')

    def emit(source, target=None, **options):
        return _refusal('This verb needs a view.', 'Click the view.')

    dispatch_verb(host, 'datum', verbs=[
        _verb(id='datum', label='Datum', emit=emit),
    ])
    assert host._editor.text() == 'keep\n'
    assert host._dirty is False
    assert host._runs == []
    assert host._statusbar.messages == []
    assert 'This verb needs a view.' in host._statusbar.errors[0]


def test_source_span_is_the_edit_target_when_it_resolves():
    from kenforma.ui.drawing_context import dispatch_verb

    host = _Host(drawing=object())
    hit = object()
    host._drawing_hit = hit
    span = type('Span', (), {'text': 'front', 'start_line': 3})()
    seen = {}

    def emit(source, target=None, **options):
        seen['target'] = target
        return _edit(source)

    def span_for(source, drawing, item):
        assert item is hit
        assert source == host._editor.text()
        return span

    dispatch_verb(
        host, 'note',
        verbs=[_verb(id='note', label='Note', emit=emit)],
        span_for=span_for,
    )
    assert seen['target'] is span


def test_face_and_hole_hits_pass_through_when_span_refuses():
    from kenforma.ui.drawing_context import SheetFeatureHit, dispatch_verb

    def refuse_span(source, drawing, item):
        raise TypeError('not a view or dimension')

    for kind, hit in (
        ('face', type('ViewFace', (), {'view': 'front', 'geom_ref': 'top'})()),
        ('hole', type('ViewCircle', (), {'view': 'front', 'geom_ref': 'bore'})()),
    ):
        host = _Host(drawing=object())
        host._drawing_hit = hit
        seen = {}

        def emit(source, target=None, hit=hit, **options):
            seen['target'] = target
            return _edit(source)

        dispatch_verb(
            host, kind,
            verbs=[_verb(id=kind, label=kind, emit=emit)],
            span_for=refuse_span,
        )
        assert seen['target'] is hit

    host = _Host()
    host._selected_face_identifier = 'Plate.top'
    seen = {}

    def emit_face(source, target=None, **options):
        seen['target'] = target
        return _edit(source)

    dispatch_verb(host, 'surface_finish', verbs=[
        _verb(id='surface_finish', label='Surface finish', emit=emit_face,
              kind='edit'),
    ])
    assert isinstance(seen['target'], SheetFeatureHit)
    assert seen['target'].kind == 'face'
    assert seen['target'].face_id == 'Plate.top'

    host = _Host()
    host._selected_feature_name = 'hole_1'
    host._last_part = object()

    class _Feature:
        name = 'hole_1'
        params = {'hole_kind': 'through'}

    host._selected_feature = lambda: _Feature()
    seen = {}

    def emit_hole(source, target=None, **options):
        seen['target'] = target
        return _edit(source)

    dispatch_verb(host, 'hole_callout', verbs=[
        _verb(id='hole_callout', label='Hole callout', emit=emit_hole),
    ])
    assert isinstance(seen['target'], SheetFeatureHit)
    assert seen['target'].kind == 'hole'
    assert seen['target'].feature == 'hole_1'


def test_balloon_availability_sees_the_assembly_view_face():
    """Balloon's target is the hit. available() accepts or refuses it.

    The UI does not recast an AssemblyView face into a part face or
    a hole before that call.
    """
    from kenforma.ui.drawing_context import dispatch_verb

    face = type('AssemblyViewFace', (), {
        'view': 'asm',
        'kind': 'AssemblyView',
        'face_id': 'wing.top',
    })()
    host = _Host(source='d = Drawing()\n', drawing=object())
    host._drawing_hit = face
    seen = {}

    def available(drawing, target=None):
        seen['available'] = target
        return True

    def emit(source, target=None, **options):
        seen['emit'] = target
        return _edit(source + '# balloon\n', 'Placed a balloon.')

    dispatch_verb(host, 'balloon', verbs=[
        _verb(id='balloon', label='Balloon', emit=emit, available=available),
    ])
    assert seen['available'] is face
    assert type(seen['available']).__name__ == 'AssemblyViewFace'
    assert seen['available'].kind == 'AssemblyView'
    assert seen['available'].face_id == 'wing.top'
    assert seen['emit'] is face
    assert host._statusbar.errors == []

    host = _Host(source='d = Drawing()\n', drawing=object())
    host._drawing_hit = face
    emitted = []

    def refuse(drawing, target=None):
        assert target is face
        assert type(target).__name__ == 'AssemblyViewFace'
        return _refusal(
            'Balloon needs a face on an assembly view.',
            'A part face is not an assembly instance.',
        )

    def emit_no(source, target=None, **options):
        emitted.append(target)
        return _edit(source)

    dispatch_verb(host, 'balloon', verbs=[
        _verb(id='balloon', label='Balloon', emit=emit_no, available=refuse),
    ])
    assert emitted == []
    assert host._editor.text() == 'd = Drawing()\n'
    assert host._statusbar.errors == [
        'Balloon needs a face on an assembly view. '
        'A part face is not an assembly instance.',
    ]


def test_caller_values_are_prompted_then_applied():
    from kenforma.ui.drawing_context import dispatch_verb

    cases = (
        ('sheet', 'Sheet size & scale', ('size', 'scale'),
         {'size': 'A', 'scale': '1:1'}),
        ('title_block', 'Title block', ('title_block',),
         {'title_block': 'block.svg'}),
        ('surface_finish', 'Surface finish', ('kind',),
         {'kind': 'remove'}),
        ('weld', 'Weld', ('weld', 'side'),
         {'weld': 'fillet', 'side': 'arrow'}),
    )
    for verb_id, label, fields, values in cases:
        host = _Host(source='d = Drawing()\n')
        asked = {}

        def emit(source, target=None, values=values, **options):
            if any(options.get(key) != values[key] for key in values):
                names = ' and '.join(values)
                return _refusal(
                    f'{label} comes from the caller.',
                    f'Pass {names}.',
                )
            return _edit(source + f'# {verb_id}\n', f'Set {label}.')

        def ask(window, verb, got, values=values, fields=fields):
            asked['fields'] = got
            return dict(values)

        dispatch_verb(
            host, verb_id,
            verbs=[_verb(id=verb_id, label=label, emit=emit)],
            ask_values=ask,
        )
        assert asked['fields'] == fields, verb_id
        assert host._editor.text().endswith(f'# {verb_id}\n'), verb_id
        assert host._statusbar.errors == [], verb_id


def test_caller_prompt_cancel_applies_nothing():
    from kenforma.ui.drawing_context import dispatch_verb

    host = _Host(source='keep\n')

    def emit(source, target=None, **options):
        return _refusal(
            'Sheet size and scale come from the caller.',
            'Pass size and scale.',
        )

    dispatch_verb(
        host, 'sheet',
        verbs=[_verb(id='sheet', label='Sheet size & scale', bucket='sheet',
                     emit=emit)],
        ask_values=lambda window, verb, fields: None,
    )
    assert host._editor.text() == 'keep\n'
    assert host._runs == []
    assert 'come from the caller' in host._statusbar.errors[0]


def test_view_edit_refusals_are_plain_copy_and_still_prompt():
    """Missing values use the UX sentences, and still open caller fields."""
    from kenforma.drawing.commands import drawing_verbs
    from kenforma.ui.drawing_context import caller_fields, refusal_text

    source = (
        'from kenforma.drawing import Drawing, Sheet\n'
        'from kenforma.drawing.view.orthographic import (\n'
        '    OrthographicView as _OrthographicView)\n'
        'class _Part:\n'
        '    def bbox_si(self):\n'
        '        return ((0.0, 0.0, 0.0), (0.04, 0.03, 0.005))\n'
        'part = _Part()\n'
        'd = Drawing(sheet=Sheet.B(scale="1:1"))\n'
        'top = d.view(_OrthographicView('
        'part=part, projection="front", pos=(180.0, 150.0)))\n'
    )
    expected = {
        'auxiliary_view': (
            'Auxiliary view needs a face and a distance.',
            'Type the face name and a distance in mm.',
            ('face_name', 'distance'),
        ),
        'break_view': (
            'Break view needs a direction, a start, and an end.',
            'Choose Horizontal or Vertical, then type start and end in mm.',
            ('direction', 'start', 'end'),
        ),
        'crop_view': (
            'Crop view needs Left, Bottom, Right, and Top.',
            'Type all four edges in mm.',
            ('x_min', 'y_min', 'x_max', 'y_max'),
        ),
    }
    verbs = {verb.id: verb for verb in drawing_verbs()}
    for verb_id, (message, hint, names) in expected.items():
        verb = verbs[verb_id]
        refused = verb.emit(source, target='top')
        assert refused.message == message, verb_id
        assert refused.hint == hint, verb_id
        shown = refusal_text(refused)
        assert shown == f'{message} {hint}', verb_id
        assert 'pass ' not in shown.casefold(), verb_id
        assert 'caller' not in shown.casefold(), verb_id
        fields = caller_fields(verb, refused)
        got = tuple(
            getattr(field, 'name', field) for field in fields)
        assert got == names, verb_id


def test_export_asks_for_a_path_and_does_not_edit():
    from kenforma.ui.drawing_context import dispatch_verb

    drawing = object()
    host = _Host(source='keep\n', drawing=drawing)
    seen = {}

    def run(got, *, path=None):
        seen['drawing'] = got
        seen['path'] = path
        return type('Action', (), {
            'summary': 'Exported DXF.',
            'findings': (),
            'path': path,
            'refused': '',
        })()

    dispatch_verb(
        host, 'export_dxf',
        verbs=[_verb(id='export_dxf', label='Export DXF', kind='action',
                     bucket='check_export', run=run)],
        ask_path=lambda window, verb: '/tmp/plate.dxf',
    )
    assert seen['drawing'] is drawing
    assert seen['path'] == '/tmp/plate.dxf'
    assert host._editor.text() == 'keep\n'
    assert host._runs == []
    assert '/tmp/plate.dxf' in host._statusbar.messages[0]
    assert host._statusbar.errors == []


def test_export_cancel_refuses_without_running():
    from kenforma.ui.drawing_context import dispatch_verb

    host = _Host(source='keep\n', drawing=object())
    ran = []

    def run(drawing, *, path=None):
        ran.append(path)

    dispatch_verb(
        host, 'export_dwg',
        verbs=[_verb(id='export_dwg', label='Export DWG', kind='action',
                     bucket='check_export', run=run)],
        ask_path=lambda window, verb: None,
    )
    assert ran == []
    assert host._editor.text() == 'keep\n'
    assert host._statusbar.errors == ['Export needs a path.']


def test_unavailable_verb_stays_grey_and_the_status_line_says_why():
    """``available()`` refuses before emit. The words are the Refusal."""
    from kenforma.ui.drawing_context import dispatch_verb

    host = _Host(source='keep\n')
    emitted = []

    def emit(source, target=None, **options):
        emitted.append(source)
        return _edit(source)

    def available(drawing, target=None):
        return _refusal(
            'A dimension needs two faces the caller chose.',
            'A view hit chooses the view, not the feature.',
        )

    dispatch_verb(host, 'dimension', verbs=[
        _verb(id='dimension', label='Dimension', emit=emit, available=available),
    ])
    assert emitted == []
    assert host._editor.text() == 'keep\n'
    assert host._statusbar.errors == [
        'A dimension needs two faces the caller chose. '
        'A view hit chooses the view, not the feature.',
    ]


def test_action_result_refused_is_a_refusal_or_none():
    """``ActionResult.refused`` is a Refusal or None, same as emit."""
    from kenforma.ui.drawing_context import dispatch_verb

    class Refusal:
        def __init__(self, message, hint=''):
            self.message = message
            self.hint = hint

        def __str__(self):
            return self.message

    host = _Host(source='keep\n', drawing=object())

    def run_ok(drawing, *, path=None):
        return type('ActionResult', (), {
            'summary': 'Wrote release LaTeX to /tmp/plate.tex.',
            'findings': (),
            'path': '/tmp/plate.tex',
            'refused': None,
        })()

    dispatch_verb(
        host, 'release',
        verbs=[_verb(id='release', label='Release', kind='action',
                     bucket='sheet', run=run_ok)],
    )
    assert host._statusbar.errors == []
    assert '/tmp/plate.tex' in host._statusbar.messages[0]

    host = _Host(source='keep\n', drawing=object())
    reason = Refusal(
        'Release needs a path.',
        'Pass path, or give the drawing a source_path to sit the LaTeX beside.',
    )

    def run_no(drawing, *, path=None):
        return type('ActionResult', (), {
            'summary': reason.message,
            'findings': (),
            'path': None,
            'refused': reason,
        })()

    dispatch_verb(
        host, 'release',
        verbs=[_verb(id='release', label='Release', kind='action',
                     bucket='sheet', run=run_no)],
    )
    assert host._editor.text() == 'keep\n'
    assert host._statusbar.errors == [
        'Release needs a path. Pass path, or give the drawing a '
        'source_path to sit the LaTeX beside.',
    ]


def test_unit_b_labels_are_the_literals():
    """Unit B's catalog words, not a renamed constant."""
    from kenforma.drawing import commands
    got = [(verb.id, verb.label) for verb in commands.drawing_verbs()]
    assert got == [
        ('base_view', 'Base view'),
        ('section_view', 'Section'),
        ('detail_view', 'Detail'),
        ('standard_layout', 'Standard layout'),
        ('assembly_view', 'Assembly view'),
        ('auxiliary_view', 'Auxiliary view…'),
        ('break_view', 'Break view…'),
        ('crop_view', 'Crop view…'),
        ('dimension', 'Dimension'),
        ('note', 'Note'),
        ('gdt', 'GD&T'),
        ('datum_symbol', 'Datum'),
        ('surface_finish', 'Surface finish'),
        ('balloon', 'Balloon'),
        ('hole_callout', 'Hole callout'),
        ('weld', 'Weld'),
        ('detail_callout', 'Detail callout'),
        ('parts_list', 'Parts list'),
        ('revision_block', 'Revision table'),
        ('add_sheet', 'Add sheet'),
        ('sheet', 'Sheet size & scale'),
        ('title_block', 'Title block'),
        ('revise', 'Revise'),
        ('units', 'Units…'),
        ('release', 'Release'),
        ('check', 'Check'),
        ('export_dxf', 'Export DXF'),
        ('export_dxf_r2013', 'Export DXF (R2013)…'),
        ('export_dwg', 'Export Kenforma DWG (KF1)'),
        ('export_dwg_converter', 'Export DWG…'),
        ('stale_part_refs', 'Stale part references'),
    ]


def test_release_shows_latex_path_or_refusal():
    from kenforma.ui.drawing_context import dispatch_verb

    host = _Host(source='keep\n', drawing=object())
    asked = []

    def run_ok(drawing, *, path=None):
        asked.append(path)
        return type('Action', (), {
            'summary': 'Released the drawing.',
            'findings': (),
            'path': '/tmp/plate.tex',
            'refused': '',
        })()

    dispatch_verb(
        host, 'release',
        verbs=[_verb(id='release', label='Release', kind='action',
                     bucket='sheet', run=run_ok)],
        ask_path=lambda window, verb: asked.append('dialog'),
    )
    assert asked == [None]
    assert host._editor.text() == 'keep\n'
    assert '/tmp/plate.tex' in host._statusbar.messages[0]

    host = _Host(source='keep\n', drawing=object())

    def run_no(drawing, *, path=None):
        return type('Action', (), {
            'summary': 'Release refused.',
            'findings': (),
            'path': None,
            'refused': 'suspended datum',
        })()

    dispatch_verb(
        host, 'release',
        verbs=[_verb(id='release', label='Release', kind='action',
                     bucket='sheet', run=run_no)],
    )
    assert host._editor.text() == 'keep\n'
    assert host._statusbar.errors == ['suspended datum']
    assert host._runs == []


def test_check_and_stale_refs_show_findings():
    from types import SimpleNamespace

    from kenforma.ui.drawing_context import dispatch_verb

    host = _Host(source='keep\n', drawing=object())

    def run_check(drawing, *, path=None):
        return SimpleNamespace(
            summary='Checked the drawing.',
            findings=(
                SimpleNamespace(kind='unshown_dimensions', item='width'),
                SimpleNamespace(kind='placeholder_note', item='<note>'),
            ),
            path=None,
            refused='',
        )

    dispatch_verb(
        host, 'check',
        verbs=[_verb(id='check', label='Check', kind='action',
                     bucket='check_export', run=run_check)],
    )
    text = host._statusbar.messages[0]
    assert 'unshown_dimensions: width' in text
    assert 'placeholder_note: <note>' in text
    assert host._editor.text() == 'keep\n'

    host = _Host(source='keep\n', drawing=object())

    def run_stale(drawing, *, path=None):
        return SimpleNamespace(
            summary='Stale part references.',
            findings=(SimpleNamespace(kind='stale_part_refs', item='bolt.kenforma'),),
            path=None,
            refused='',
        )

    dispatch_verb(
        host, 'stale_part_refs',
        verbs=[_verb(id='stale_part_refs', label='Stale part references',
                     kind='action', bucket='check_export', tier='overflow',
                     run=run_stale)],
    )
    assert 'stale_part_refs: bolt.kenforma' in host._statusbar.messages[0]
    assert host._editor.text() == 'keep\n'

    host = _Host(source='keep\n', drawing=object())

    def run_clear(drawing, *, path=None):
        return SimpleNamespace(
            summary='Checked the drawing.', findings=(), path=None, refused='',
        )

    dispatch_verb(
        host, 'check',
        verbs=[_verb(id='check', label='Check', kind='action', run=run_clear)],
    )
    assert 'No findings.' in host._statusbar.messages[0]


def test_action_exception_is_a_status_refusal():
    from kenforma.ui.drawing_context import dispatch_verb

    host = _Host(source='keep\n', drawing=object())

    def run(drawing, *, path=None):
        raise RuntimeError('anchor unresolved')

    dispatch_verb(
        host, 'release',
        verbs=[_verb(id='release', label='Release', kind='action', run=run)],
    )
    assert host._editor.text() == 'keep\n'
    assert host._statusbar.errors == ['anchor unresolved']


def test_old_verb_without_kind_still_calls_emit():
    from kenforma.ui.drawing_context import dispatch_verb

    host = _Host(source='keep\n')
    seen = []
    bare = _verb(id='legacy', label='Legacy', kind=None, emit=lambda: seen.append('go'))
    dispatch_verb(host, 'legacy', verbs=[bare])
    assert seen == ['go']
    assert host._editor.text() == 'keep\n'

    def emit(window):
        seen.append(window)

    dispatch_verb(host, 'legacy-window', verbs=[
        _verb(id='legacy-window', label='Legacy window', kind=None, emit=emit),
    ])
    assert seen[-1] is host

    def emit_broken():
        raise TypeError('the sheet is missing')

    try:
        dispatch_verb(host, 'legacy-broken', verbs=[
            _verb(id='legacy-broken', label='Broken', kind=None,
                  emit=emit_broken),
        ])
    except TypeError as exc:
        assert str(exc) == 'the sheet is missing'
    else:
        raise AssertionError('a TypeError inside emit was swallowed')
