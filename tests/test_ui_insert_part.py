"""
tests/test_ui_insert_part.py
============================
Insert part… chrome, recents, naming, gates, and status copy.

No Qt. The dialog and the window live in
``test_ui_insert_part_dialog.py`` / the source-write file.
"""

from __future__ import annotations

from kenforma.ui.assembly_actions import (
    ACTION_FLEXIBLE, ACTION_HIDE, ACTION_ISOLATE,
    ACTION_MOVE, ACTION_OPEN, ACTION_TOGGLE_TRANSPARENCY,
    context_menu_entries, empty_space_entries,
)
from kenforma.ui.drawing_buckets import (
    CONTEXT_ASSEMBLY, CONTEXT_DRAWING, CONTEXT_PART, BY_PALETTE,
    command_allowed_in_context, command_allowed_in_palette,
)
from kenforma.ui.insert_part import (
    ACTION_INSERT_PART, ACTION_NEW_PART, BAD_COUNT, BAD_PATH,
    COUNT_MAX, COUNT_MIN, DIALOG_NOTE, EDGE_REFUSAL, HostSlot,
    ICON_INSERT, ICON_NEW_PART, INSERT_TITLE, KEYWORDS,
    NEW_PART_NOT_BUILT, NEW_PART_TITLE, NOT_AN_ASSEMBLY,
    NOT_A_NEW_ASSEMBLY, PALETTE_INSERT, PALETTE_NEW_PART, SELF_INSERT,
    UNSAVED_ASSEMBLY, UNSAVED_NEW_ASSEMBLY, bind_host_slot,
    canonical_refusal, classify_bind_id, existing_instance_names,
    first_sketch_plane_expr, insert_gate, insert_status,
    is_assembly_source, is_part_source, join_names, mint_instance_name,
    mint_instance_names, mint_part_stem, new_part_empty_status,
    new_part_gate, new_part_status, placed_status, planned_instance_name,
    recent_parts,
    relative_insert_path,
)
from kenforma.ui.primary_chrome import (
    HELP_CHORDS, PALETTE_COMMANDS, PRIMARY_TOOLBAR, command_by_key,
)


PART = """\
from kenforma.part import Part
part = Part(name='bracket')
"""

ASSEMBLY = """\
from kenforma.assembly import Assembly
assembly = Assembly(name='stack')
housing_1 = assembly.insert('housing.kenforma', name='housing_1')
"""


def test_is_part_and_assembly_source():
    assert is_part_source(PART)
    assert not is_assembly_source(PART)
    assert is_assembly_source(ASSEMBLY)
    assert not is_part_source(ASSEMBLY)


def test_recent_parts_omits_assemblies_and_self(tmp_path):
    part = tmp_path / 'bracket.kenforma'
    part.write_text(PART, encoding='utf-8')
    other = tmp_path / 'housing.kenforma'
    other.write_text(PART, encoding='utf-8')
    asm = tmp_path / 'stack.kenforma'
    asm.write_text(ASSEMBLY, encoding='utf-8')
    missing = tmp_path / 'gone.kenforma'
    remote = 'https://example.com/pin.kenforma'
    got = recent_parts(
        [str(asm), str(part), remote, str(missing), str(other), str(part)],
        assembly_path=str(asm),
        limit=10,
    )
    assert got == [str(part.resolve()), str(other.resolve())]


def test_mint_skips_names_already_bound():
    assert mint_instance_name('bracket', []) == 'bracket_1'
    assert mint_instance_name('bracket', ['bracket_1']) == 'bracket_2'
    assert mint_instance_names('bracket', 2, ['bracket_1']) == [
        'bracket_2', 'bracket_3']


def test_existing_instance_names_reads_insert():
    names = existing_instance_names(ASSEMBLY)
    assert 'housing_1' in names
    assert 'assembly' in names


def test_relative_insert_path_is_posix(tmp_path):
    asm = tmp_path / 'stack.kenforma'
    asm.write_text(ASSEMBLY, encoding='utf-8')
    part = tmp_path / 'parts' / 'bracket.kenforma'
    part.parent.mkdir()
    part.write_text(PART, encoding='utf-8')
    got = relative_insert_path(part, tmp_path)
    assert got == 'parts/bracket.kenforma'


def test_relative_insert_path_refuses_outside(tmp_path, tmp_path_factory):
    other = tmp_path_factory.mktemp('away') / 'bracket.kenforma'
    other.write_text(PART, encoding='utf-8')
    got = relative_insert_path(other, tmp_path)
    assert getattr(got, 'message', None) is not None


def test_status_conjunctions():
    assert insert_status(['bracket_1']) == 'Inserted bracket_1.'
    assert insert_status(['bracket_1', 'bracket_2']) == (
        'Inserted bracket_1 and bracket_2.')
    assert insert_status(['bracket_1', 'bracket_2', 'bracket_3']) == (
        'Inserted bracket_1, bracket_2, and bracket_3.')
    assert join_names(['a', 'b', 'c']) == 'a, b, and c'


def test_placed_status_copy():
    assert placed_status(
        1, ['bracket_2', 'bracket_3'], total=3) == (
        'Placed 1 of 3. bracket_2 and bracket_3 are at the origin.')
    assert placed_status(
        0, ['bracket_1', 'bracket_2', 'bracket_3'], total=3) == (
        'Placed 0 of 3. bracket_1, bracket_2, and bracket_3 '
        'are at the origin.')
    assert placed_status(2, ['bracket_3'], total=3) == (
        'Placed 2 of 3. bracket_3 is at the origin.')


def test_gates():
    assert insert_gate(is_assembly=True, file_path='/a.kenforma') == (
        True, '')
    assert insert_gate(is_assembly=False, file_path='/a.kenforma') == (
        False, NOT_AN_ASSEMBLY)
    assert insert_gate(is_assembly=True, file_path=None) == (
        False, UNSAVED_ASSEMBLY)
    enabled, reason = new_part_gate(
        is_assembly=True, file_path='/a.kenforma', built=False)
    assert enabled is False
    assert reason == NEW_PART_NOT_BUILT
    assert new_part_gate(
        is_assembly=True, file_path='/a.kenforma', built=True) == (
        True, '')
    assert new_part_gate(
        is_assembly=False, file_path='/a.kenforma', built=True) == (
        False, NOT_A_NEW_ASSEMBLY)
    assert new_part_gate(
        is_assembly=True, file_path=None, built=True) == (
        False, UNSAVED_NEW_ASSEMBLY)


def test_palette_keys_and_titles():
    insert = command_by_key(PALETTE_INSERT)
    new = command_by_key(PALETTE_NEW_PART)
    assert insert is not None
    assert new is not None
    assert insert.title == INSERT_TITLE
    assert new.title == NEW_PART_TITLE
    assert insert.action_attr == '_insert_part_action'
    assert new.action_attr == '_insert_new_part_action'
    for word in KEYWORDS:
        assert word in insert.keywords
        assert word in new.keywords
    assert CONTEXT_ASSEMBLY in insert.contexts
    assert CONTEXT_DRAWING not in insert.contexts


def test_buckets_are_assembly_only():
    insert = BY_PALETTE[PALETTE_INSERT]
    new = BY_PALETTE[PALETTE_NEW_PART]
    assert insert.contexts == frozenset({CONTEXT_ASSEMBLY})
    assert new.contexts == frozenset({CONTEXT_ASSEMBLY})
    assert command_allowed_in_palette(insert) is False
    assert command_allowed_in_context(insert, CONTEXT_DRAWING) is False
    assert command_allowed_in_context(insert, CONTEXT_PART) is True
    assert command_allowed_in_context(insert, CONTEXT_ASSEMBLY) is True


def test_empty_tree_rows_and_instance_menu_unchanged():
    rows = empty_space_entries()
    assert [e.key for e in rows] == [ACTION_INSERT_PART, ACTION_NEW_PART]
    assert [e.label for e in rows] == [INSERT_TITLE, NEW_PART_TITLE]
    assert rows[0].icon == ICON_INSERT
    assert rows[0].enabled is False
    assert rows[0].tooltip == UNSAVED_ASSEMBLY
    assert rows[1].icon == ICON_NEW_PART
    assert rows[1].enabled is False
    assert rows[1].tooltip == NEW_PART_NOT_BUILT
    assert context_menu_entries(None) == []

    saved = empty_space_entries(insert_enabled=True, insert_reason='')
    assert saved[0].enabled is True
    built = empty_space_entries(
        insert_enabled=True, insert_reason='',
        new_part_enabled=True, new_part_reason='')
    assert built[1].enabled is True
    assert built[1].tooltip == ''


def test_empty_tree_insert_disabled_when_unsaved():
    enabled, reason = insert_gate(is_assembly=True, file_path=None)
    assert enabled is False
    assert reason == UNSAVED_ASSEMBLY
    rows = empty_space_entries(
        insert_enabled=enabled, insert_reason=reason)
    insert = rows[0]
    assert insert.key == ACTION_INSERT_PART
    assert insert.enabled is False
    assert insert.tooltip == UNSAVED_ASSEMBLY
    assert rows[1].enabled is False
    assert rows[1].tooltip == NEW_PART_NOT_BUILT


class _Inst:
    name = 'bracket_1'
    source_path = None
    transparency = 1.0


def test_instance_menu_is_unchanged():
    keys = [e.key for e in context_menu_entries(_Inst())]
    assert keys == [
        ACTION_MOVE, ACTION_HIDE, ACTION_ISOLATE,
        ACTION_TOGGLE_TRANSPARENCY, ACTION_OPEN]
    assert ACTION_INSERT_PART not in keys
    assert ACTION_NEW_PART not in keys
    assert ACTION_FLEXIBLE not in keys


def test_no_toolbar_or_chord_growth():
    keys = [item.key for item in PRIMARY_TOOLBAR]
    assert PALETTE_INSERT not in keys
    assert PALETTE_NEW_PART not in keys
    assert len(PRIMARY_TOOLBAR) <= 12
    assert all('insert part' not in row.action.lower()
               for row in HELP_CHORDS)
    # 40 at the merge-base, plus Shift+F10 / Menu (#3153).
    assert len(HELP_CHORDS) == 41


def test_count_bounds():
    assert COUNT_MIN == 1
    assert COUNT_MAX == 99
    assert BAD_COUNT == 'Insert between 1 and 99 instances.'
    assert BAD_PATH == 'Pick an existing .kenforma part.'
    assert SELF_INSERT == 'That file is this assembly. Pick a part.'
    assert DIALOG_NOTE == (
        'Every new instance is identity (the origin). After OK the triad '
        'walks each new instance. Esc writes nothing.')
    assert 'triad' in DIALOG_NOTE
    assert 'Esc writes nothing' in DIALOG_NOTE


def test_bind_refusals_are_exact():
    assert classify_bind_id('Boss1.top.edge_0').message == EDGE_REFUSAL
    assert classify_bind_id('+Z').message == canonical_refusal('+Z')
    assert classify_bind_id('Boss1.occ_2').message.startswith('Boss1.occ_2')
    assert classify_bind_id('XY') == ('XY_plane', 'plane')
    assert classify_bind_id('Boss1.top') == ('Boss1.top', 'face')
    got = bind_host_slot(
        child_name='cover_1', host_name='cover_1',
        stable_id='Boss1.top', kind='face')
    assert got.message == (
        'cover_1 cannot bind itself. '
        'The host insert must precede the child.')


def test_new_part_status_and_first_sketch_expr():
    face = HostSlot('housing_1', 'Boss1.top', 'face')
    datum = HostSlot('housing_1', 'XY_plane', 'plane')
    assert new_part_status('cover_1') == 'Inserted cover_1.'
    assert new_part_status('cover_1', face) == (
        'Inserted cover_1 on housing_1 › Boss1.top.')
    assert new_part_empty_status('cover_1', face) == (
        'cover_1 is empty. Sketch on Boss1.top to give it a shape.')
    assert new_part_empty_status('cover_1', datum) == (
        'cover_1 is empty. Sketch on XY to give it a shape.')
    assert first_sketch_plane_expr('part', face) == (
        "part.plane_from_face(context['sketch_plane'], name='sketch_plane')")
    assert first_sketch_plane_expr('part', datum) == (
        "part.XY_plane, name='sketch_plane'")
    assert first_sketch_plane_expr('part') == (
        "part.XY_plane, name='sketch_plane'")


def test_mint_part_stem_skips_existing(tmp_path):
    assert mint_part_stem(tmp_path) == 'Part'
    (tmp_path / 'Part.kenforma').write_text('x', encoding='utf-8')
    assert mint_part_stem(tmp_path) == 'Part_2'


def test_mint_part_stem_reuses_blank_template_orphan(tmp_path):
    from kenforma.ui.new_document import blank_part_source

    dest = tmp_path / 'Part.kenforma'
    dest.write_text(blank_part_source('Part'), encoding='utf-8')
    assert mint_part_stem(tmp_path) == 'Part'
    (tmp_path / 'Part.kenforma').write_text('not a template', encoding='utf-8')
    assert mint_part_stem(tmp_path) == 'Part_2'
    (tmp_path / 'Part_2.kenforma').write_text(blank_part_source('Part'), encoding='utf-8')
    assert mint_part_stem(tmp_path) == 'Part_2'


def test_planned_instance_name_is_minted_once():
    assert planned_instance_name('Part', ASSEMBLY) == 'Part_1'
    taken = existing_instance_names(ASSEMBLY)
    assert planned_instance_name('housing', ASSEMBLY, taken) == 'housing_2'
