"""
tests/test_ui_sketch_relation_panel.py
======================================
Display/Delete Relations panel — Qt-free pins (chunk 3).

Strings, the 13-kind type filter, Selected/All scope, Fix listed,
dimensions omitted, and column/call_index on ';'-joined calls.
"""

from __future__ import annotations

from kenforma.color import ColorRegistry
from kenforma.sketch import ConstraintOrigin, Sketch, SketchPlane
from kenforma.units import UnitSystem, mm
from kenforma.ui.primary_chrome import PALETTE_COMMANDS
from kenforma.ui.sketch_dimension import WARNING_BADGE
from kenforma.ui.sketch_relations import (
    CONFIRM_DELETE_ALL, CONFIRM_DELETE_ALL_TITLE, DELETE_ALL_LABEL,
    DELETE_LABEL, DISPLAY_DELETE_RELATIONS_LABEL, EMPTY_ALL,
    EMPTY_DANGLING, EMPTY_OVER_DEFINING, EMPTY_SELECTED, EMPTY_STALE,
    EMPTY_SUPPRESSED,
    KEY_SHOW_IN_RELATIONS, KIND_DANGLING, KIND_OVER_DEFINING,
    KIND_SUPPRESSED,
    MSG_PANEL_DELETED_ONE, MSG_PANEL_PARTIAL_MANY, MSG_PANEL_PARTIAL_ONE,
    MSG_PANEL_REPLACED, MSG_PANEL_RESTORED_ONE, MSG_PANEL_SUPPRESSED_ONE,
    PANEL_DELETED_HOLD_S, PANEL_TITLE, RELATION_TITLES, REPLACE_LABEL,
    RelationRow, SCOPE_ALL, SCOPE_SELECTED, SHOW_IN_RELATIONS_LABEL,
    SPEC_RELATION_KINDS, STATUS_ALL, STATUS_DANGLING, STATUS_SATISFIED,
    STATUS_SUPPRESSED, SUPPRESS_LABEL, RESTORE_LABEL, TIP_DELETE,
    TIP_DELETE_ALL, TIP_REPLACE, TIP_REPLACE_NEED_PICK, TIP_RESTORE,
    TIP_SUPPRESS, TYPE_ALL,
    TYPE_OVER_DEFINING,
    confirm_delete_all_message, default_scope, delete_all_caption,
    dof_remaining_status, empty_message, filter_relations,
    findings_are_stale, holds_status_over_dof, list_relations,
    live_findings, panel_deleted_status, relation_identity,
    selected_entity_names, should_confirm_delete_all,
    sketch_status_after_relation_edit, spec_relation_kind,
    status_filter_kinds, suppress_action_label, suppress_action_tip,
    type_filter_kinds,
)


def _sketch():
    return Sketch(
        plane=SketchPlane.XY,
        units=UnitSystem('mm', 'degree'),
        registry=ColorRegistry(),
    )


def _stamp(expr, tag, line=10, column=0, call_index=0):
    expr.origin = ConstraintOrigin(
        file=f'{tag}.py',
        line=line,
        column=column,
        call_index=call_index,
        end_line=line,
        end_column=column + 20,
        span_digest=tag,
    )
    return expr


def _parallel_and_horizontal():
    sk = _sketch()
    a = sk.point(0.0 * mm, 0.0 * mm, name='A')
    b = sk.point(10.0 * mm, 0.0 * mm, name='B')
    c = sk.point(0.0 * mm, 4.0 * mm, name='C')
    d = sk.point(10.0 * mm, 4.0 * mm, name='D')
    l1 = sk.line(a, b, name='L1')
    l3 = sk.line(c, d, name='L3')
    sk.constrain(_stamp(sk.horizontal(l1), 'h1', line=12))
    sk.constrain(_stamp(sk.parallel(l1, l3), 'par', line=13))
    return sk


def test_panel_strings_are_pinned():
    assert PANEL_TITLE == 'Relations'
    assert DISPLAY_DELETE_RELATIONS_LABEL == 'Display/Delete Relations'
    assert SHOW_IN_RELATIONS_LABEL == 'Show in Relations panel'
    assert KEY_SHOW_IN_RELATIONS == 'sketch_show_in_relations'
    assert SCOPE_SELECTED == 'Selected'
    assert SCOPE_ALL == 'All'
    assert TYPE_ALL == 'All types'
    assert TYPE_OVER_DEFINING == 'Over-defining'
    assert KIND_OVER_DEFINING == 'over_defining'
    assert STATUS_ALL == 'All statuses'
    assert STATUS_SATISFIED == 'Satisfied'
    assert STATUS_DANGLING == 'Dangling'
    assert KIND_DANGLING == 'dangling'
    assert KIND_SUPPRESSED == 'suppressed'
    assert DELETE_LABEL == 'Delete'
    assert DELETE_ALL_LABEL == 'Delete all'
    assert SUPPRESS_LABEL == 'Suppress'
    assert RESTORE_LABEL == 'Restore'
    assert REPLACE_LABEL == 'Replace'
    assert TIP_DELETE == 'Delete the selected relations (Del)'
    assert TIP_DELETE_ALL == 'Delete all relations in this list'
    assert TIP_SUPPRESS == 'Suppress or restore the selected relations'
    assert TIP_RESTORE == 'Restore the selected suppressed relations'
    assert TIP_REPLACE == 'Replace one operand of the selected relation'
    assert TIP_REPLACE_NEED_PICK == (
        'Pick a sketch entity that is not already on this row, then Replace.')
    assert STATUS_SUPPRESSED == 'Suppressed'
    assert EMPTY_ALL == 'No relations in this sketch.'
    assert EMPTY_SELECTED == 'No relations on the selection.'
    assert EMPTY_OVER_DEFINING == 'No over-defining relations.'
    assert EMPTY_DANGLING == 'No dangling relations.'
    assert EMPTY_SUPPRESSED == 'No suppressed relations.'
    assert EMPTY_STALE == 'Over-defining status out of date: press F5'
    assert empty_message(SCOPE_ALL) == EMPTY_ALL
    assert empty_message(SCOPE_SELECTED) == EMPTY_SELECTED
    assert empty_message(SCOPE_ALL, KIND_OVER_DEFINING) == EMPTY_OVER_DEFINING
    assert empty_message(SCOPE_SELECTED, KIND_OVER_DEFINING) == EMPTY_OVER_DEFINING
    assert empty_message(SCOPE_ALL, status=KIND_OVER_DEFINING) == EMPTY_OVER_DEFINING
    assert empty_message(SCOPE_ALL, status=KIND_DANGLING) == EMPTY_DANGLING
    assert empty_message(SCOPE_SELECTED, status=KIND_DANGLING) == EMPTY_DANGLING
    assert empty_message(SCOPE_ALL, status=KIND_SUPPRESSED) == EMPTY_SUPPRESSED
    assert empty_message(SCOPE_SELECTED, status=KIND_SUPPRESSED) == EMPTY_SUPPRESSED
    assert empty_message(SCOPE_ALL, KIND_SUPPRESSED) == EMPTY_SUPPRESSED
    assert empty_message(SCOPE_ALL, KIND_OVER_DEFINING, stale=True) == EMPTY_STALE
    assert empty_message(
        SCOPE_ALL, status=KIND_OVER_DEFINING, stale=True) == EMPTY_STALE
    assert empty_message(SCOPE_ALL, stale=True) == EMPTY_STALE
    assert MSG_PANEL_DELETED_ONE == 'Deleted 1 relation. Ctrl+Z to undo.'
    assert panel_deleted_status(1) == 'Deleted 1 relation. Ctrl+Z to undo.'
    assert panel_deleted_status(2) == 'Deleted 2 relations. Ctrl+Z to undo.'
    assert MSG_PANEL_PARTIAL_ONE == 'Deleted 1 relation. {m} could not be removed.'
    assert MSG_PANEL_PARTIAL_MANY == (
        'Deleted {n} relations. {m} could not be removed.')
    assert panel_deleted_status(1, 1) == 'Deleted 1 relation. 1 could not be removed.'
    assert panel_deleted_status(2, 1) == (
        'Deleted 2 relations. 1 could not be removed.')
    assert panel_deleted_status(1, 2) == 'Deleted 1 relation. 2 could not be removed.'
    assert delete_all_caption(0) == DELETE_ALL_LABEL
    assert delete_all_caption(1) == 'Delete all (1)'
    assert delete_all_caption(4) == 'Delete all (4)'
    assert should_confirm_delete_all(0, '') is False
    assert should_confirm_delete_all(4, '') is True
    assert should_confirm_delete_all(1, KIND_OVER_DEFINING) is True
    assert should_confirm_delete_all(2, KIND_OVER_DEFINING) is True
    assert should_confirm_delete_all(2, 'horizontal') is True
    assert should_confirm_delete_all(2, status=KIND_DANGLING) is True
    assert should_confirm_delete_all(1, status=KIND_DANGLING) is True
    assert should_confirm_delete_all(2, '', '') is True
    assert CONFIRM_DELETE_ALL_TITLE == 'Delete all'
    assert confirm_delete_all_message(3) == (
        'Delete 3 relations in this filtered list?')
    assert CONFIRM_DELETE_ALL == 'Delete {n} relations in this filtered list?'
    assert holds_status_over_dof(panel_deleted_status(2)) is True
    assert holds_status_over_dof(panel_deleted_status(1, 2)) is True
    assert holds_status_over_dof(MSG_PANEL_SUPPRESSED_ONE) is True
    assert holds_status_over_dof(MSG_PANEL_RESTORED_ONE) is True
    assert holds_status_over_dof('Restored 2 relations. Ctrl+Z to undo.') is True
    assert holds_status_over_dof(MSG_PANEL_REPLACED.format(old='L1', new='L2')) is True
    assert holds_status_over_dof(dof_remaining_status(9)) is False
    assert holds_status_over_dof('Added 1 relation. Ctrl+Z to undo.') is True
    assert holds_status_over_dof('Added configuration Default.') is False
    assert PANEL_DELETED_HOLD_S == 3.0
    assert MSG_PANEL_SUPPRESSED_ONE == 'Suppressed 1 relation. Ctrl+Z to undo.'
    assert MSG_PANEL_RESTORED_ONE == 'Restored 1 relation. Ctrl+Z to undo.'
    from kenforma.ui.sketch_relation_delete import (
        MSG_CHANGED, MSG_LOOP, MSG_NOT_FOUND, MSG_PARSE,
    )
    assert MSG_CHANGED == (
        'The constrain() line no longer matches; nothing was deleted.')
    assert MSG_LOOP == (
        'That relation was generated in a loop; nothing was deleted.')
    assert MSG_NOT_FOUND == 'That relation is not in the file.'
    assert MSG_PARSE == (
        'The edited file would not parse; nothing was deleted.')
    assert MSG_PANEL_REPLACED == 'Replaced {old} with {new}. Ctrl+Z to undo.'
    from kenforma.ui.sketch_relations import (
        MSG_PANEL_SUPPRESS_MIXED, MSG_PANEL_SUPPRESS_REFUSED_ONE,
        MSG_PANEL_SUPPRESS_REFUSED_MANY, overconstrained_status,
        panel_replaced_status,
        panel_suppress_refused_status, panel_suppress_status,
    )
    assert panel_suppress_status(1, 0) == MSG_PANEL_SUPPRESSED_ONE
    assert panel_suppress_status(0, 1) == MSG_PANEL_RESTORED_ONE
    assert panel_replaced_status('L1', 'L2') == (
        'Replaced L1 with L2. Ctrl+Z to undo.')
    assert MSG_PANEL_SUPPRESS_MIXED == (
        'Suppressed {n}, restored {m}. Ctrl+Z to undo.')
    assert panel_suppress_status(1, 1) == 'Suppressed 1, restored 1. Ctrl+Z to undo.'
    assert MSG_PANEL_SUPPRESS_REFUSED_ONE == (
        '1 selected relation could not be suppressed; nothing was changed.')
    assert MSG_PANEL_SUPPRESS_REFUSED_MANY == (
        '{m} selected relations could not be suppressed; nothing was changed.')
    assert panel_suppress_refused_status(1) == MSG_PANEL_SUPPRESS_REFUSED_ONE
    assert panel_suppress_refused_status(2) == (
        '2 selected relations could not be suppressed; nothing was changed.')
    assert dof_remaining_status(9) == (
        '⚠ 9 degree(s) of freedom remaining — sketch is underconstrained')
    assert overconstrained_status() == '⚠ Sketch may be overconstrained'


def test_sketch_status_after_relation_edit_names_nine_dof():
    """#3495: recompute DOF from the edited buffer, never OK or Deleted."""
    from types import SimpleNamespace

    source = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def profile(sk):
    A = sk.point(0.0 * mm, 0.0 * mm, name='A')
    B = sk.point(40.0 * mm, 0.0 * mm, name='B')
    C = sk.point(40.0 * mm, 20.0 * mm, name='C')
    D = sk.point(0.0 * mm, 20.0 * mm, name='D')
    L1 = sk.line(A, B, name='L1')
    L2 = sk.line(B, C, name='L2')
    L3 = sk.line(C, D, name='L3')
    L4 = sk.line(D, A, name='L4')
    E = sk.point(10.0 * mm, 5.0 * mm, name='E')
    F = sk.point(20.0 * mm, 5.0 * mm, name='F')
    L5 = sk.line(E, F, name='L5')
    sk.constrain(sk.horizontal(L1), sk.horizontal(L3), sk.vertical(L4))
    return sk
'''
    window = SimpleNamespace(
        _editor=SimpleNamespace(text=lambda: source),
        _viewport=SimpleNamespace(
            _dof=SimpleNamespace(status_line='', current_report=lambda: None),
            sketch_plane=None,
        ),
        _sketch_run=None,
        _statusbar=None,
        _sitting_live_sketch=lambda: None,
        _sitting_feature_pin=lambda: None,
    )
    line = sketch_status_after_relation_edit(window)
    assert line == dof_remaining_status(9)
    assert 'Deleted' not in line
    assert line != 'OK'

    dropped_h = source.replace(
        'sk.constrain(sk.horizontal(L1), sk.horizontal(L3), sk.vertical(L4))',
        'sk.constrain(sk.horizontal(L3), sk.parallel(L1, L3), sk.vertical(L4))',
    )
    window._editor = SimpleNamespace(text=lambda: dropped_h)
    assert sketch_status_after_relation_edit(window) == line

    from kenforma.ui.sketch_relations import overconstrained_status
    window._viewport._dof.status_line = 'parallel(L1,L3): redundant'
    assert sketch_status_after_relation_edit(window) == overconstrained_status()


def test_dof_line_from_report_marks_unknown_at_zero():
    """#3586: a leftover of 0 with UNKNOWN entities is not a blank line."""
    from kenforma.solver.config import (
        ConstraintSystemStatus, EntityDof, EntityDofReport,
    )
    from kenforma.ui.sketch_relations import _dof_line_from_report

    report = EntityDofReport(
        by_id={
            'origin': EntityDof(0, ConstraintSystemStatus.WELL_CONSTRAINED),
            'arc': EntityDof(0, ConstraintSystemStatus.UNKNOWN),
        },
        total_dof=0,
        status=ConstraintSystemStatus.WELL_CONSTRAINED,
    )
    assert _dof_line_from_report(report) == '0 DOF left · 1 unknown'


def test_dof_warning_match_is_a_word_not_a_path_substring():
    """#3495 N3: 'dof' is a word; 'dofs' in a path must not become status."""
    from types import SimpleNamespace

    from kenforma.ui.sketch_relations import _dof_line_from_result

    path = SimpleNamespace(
        errors=(),
        sketch_results=(),
        warnings=['Wrote cache/dofs/part.step'],
    )
    assert _dof_line_from_result(path) == ''
    word = SimpleNamespace(
        errors=(),
        sketch_results=(),
        warnings=['2 dof remaining'],
    )
    assert _dof_line_from_result(word) == '⚠ 2 dof remaining'
    degrees = SimpleNamespace(
        errors=(),
        sketch_results=(),
        warnings=['9 degree(s) of freedom remaining'],
    )
    assert _dof_line_from_result(degrees) == (
        '⚠ 9 degree(s) of freedom remaining')
    from kenforma.ui.sketch_relations import dof_remaining_status
    full = SimpleNamespace(
        errors=(),
        sketch_results=(),
        warnings=['9 degree(s) of freedom remaining — '
                  'sketch is underconstrained'],
    )
    assert _dof_line_from_result(full) == dof_remaining_status(9)
    unknown = SimpleNamespace(
        errors=(),
        sketch_results=[SimpleNamespace(dof=0, unknown_entities=1)],
        warnings=(),
    )
    assert _dof_line_from_result(unknown) == '0 DOF left · 1 unknown'


def test_palette_row_is_display_delete_relations():
    row = next(
        cmd for cmd in PALETTE_COMMANDS
        if cmd.key == 'display_delete_relations')
    assert row.title == DISPLAY_DELETE_RELATIONS_LABEL
    assert row.action_attr == '_display_delete_relations_action'
    assert row.shortcut == ''
    assert 'drawing' not in row.contexts


def test_type_filter_is_the_shipped_allowlist_not_twelve_names():
    items = type_filter_kinds()
    assert items[0] == (TYPE_ALL, '')
    assert len(items) == 17
    kinds = [kind for _title, kind in items[1:]]
    titles = [title for title, kind in items[1:]]
    assert len(kinds) == 16
    assert 'collinear' in kinds
    assert {'merge', 'equal_curve_length', 'curvature'} <= set(kinds)
    assert set(kinds) == set(SPEC_RELATION_KINDS)
    assert kinds == list(RELATION_TITLES)
    assert titles == list(RELATION_TITLES.values())
    assert spec_relation_kind('equal_angle') == 'equal'
    assert KIND_OVER_DEFINING not in SPEC_RELATION_KINDS
    assert KIND_OVER_DEFINING not in kinds
    assert TYPE_OVER_DEFINING not in [title for title, _kind in items]


def test_status_filter_is_all_over_defining_dangling_suppressed():
    items = status_filter_kinds()
    assert items == (
        (STATUS_ALL, ''),
        (TYPE_OVER_DEFINING, KIND_OVER_DEFINING),
        (STATUS_DANGLING, KIND_DANGLING),
        (STATUS_SUPPRESSED, KIND_SUPPRESSED),
    )


def test_suppress_action_label_is_restore_when_all_selected_are_suppressed():
    live = RelationRow(
        relation_id=1,
        kind='horizontal',
        title='Horizontal',
        entity_names=('L1',),
        lineno=12,
        warning=False,
        letter='H',
    )
    suppressed = RelationRow(
        relation_id=2,
        kind='parallel',
        title='Parallel',
        entity_names=('L1', 'L3'),
        lineno=13,
        warning=False,
        letter='∥',
        suppressed=True,
    )
    assert suppress_action_label(()) == SUPPRESS_LABEL
    assert suppress_action_label((live,)) == SUPPRESS_LABEL
    assert suppress_action_label((live, suppressed)) == SUPPRESS_LABEL
    assert suppress_action_label((suppressed,)) == RESTORE_LABEL
    assert suppress_action_label((suppressed, suppressed)) == RESTORE_LABEL
    assert suppress_action_tip((suppressed,)) == TIP_RESTORE
    assert suppress_action_tip((live,)) == TIP_SUPPRESS


def test_list_relations_is_one_row_per_constraint():
    rows = list_relations(_parallel_and_horizontal())
    assert [row.kind for row in rows] == ['horizontal', 'parallel']
    by_kind = {row.kind: row for row in rows}
    assert by_kind['horizontal'].caption == 'Horizontal: L1'
    assert by_kind['parallel'].caption == 'Parallel: L1, L3'
    assert by_kind['parallel'].entity_names == ('L1', 'L3')
    assert by_kind['horizontal'].lineno == 12
    assert by_kind['parallel'].lineno == 13


def test_dimensions_are_not_listed_and_fix_is():
    sk = _sketch()
    a = sk.point(0.0 * mm, 0.0 * mm, name='A')
    b = sk.point(10.0 * mm, 0.0 * mm, name='B')
    l1 = sk.line(a, b, name='L1')
    sk.constrain(_stamp(sk.horizontal(l1), 'h', line=12))
    sk.constrain(_stamp(sk.length(l1) == 10.0 * mm, 'len', line=13))
    sk.constrain(_stamp(sk.fixed_point(a), 'fix', line=14))
    rows = list_relations(sk)
    assert [row.kind for row in rows] == ['horizontal', 'fixed_point']
    assert rows[1].title == 'Fixed'
    assert rows[1].caption == 'Fixed: A'


def test_scope_and_type_filter():
    rows = list_relations(_parallel_and_horizontal())
    assert [r.kind for r in filter_relations(
        rows, scope=SCOPE_ALL)] == ['horizontal', 'parallel']
    selected = filter_relations(
        rows, scope=SCOPE_SELECTED, selected_names=('L3',))
    assert [r.kind for r in selected] == ['parallel']
    none = filter_relations(
        rows, scope=SCOPE_SELECTED, selected_names=())
    assert none == []
    typed = filter_relations(rows, kind='horizontal')
    assert [r.kind for r in typed] == ['horizontal']
    warn = RelationRow(
        relation_id=1,
        kind='parallel',
        title='Parallel',
        entity_names=('L1', 'L3'),
        lineno=13,
        warning=True,
        letter='∥',
    )
    mixed = (rows[0], warn)
    over = filter_relations(mixed, kind=KIND_OVER_DEFINING)
    assert [r.kind for r in over] == ['parallel']
    assert filter_relations(rows, kind=KIND_OVER_DEFINING) == []
    over_selected = filter_relations(
        mixed, scope=SCOPE_SELECTED, selected_names=('L3',),
        kind=KIND_OVER_DEFINING)
    assert [r.kind for r in over_selected] == ['parallel']
    over_miss = filter_relations(
        mixed, scope=SCOPE_SELECTED, selected_names=('L2',),
        kind=KIND_OVER_DEFINING)
    assert over_miss == []
    over_status = filter_relations(mixed, status=KIND_OVER_DEFINING)
    assert [r.kind for r in over_status] == ['parallel']
    dangling_row = RelationRow(
        relation_id=2,
        kind='parallel',
        title='Parallel',
        entity_names=('L1', 'L3'),
        lineno=14,
        warning=False,
        letter='∥',
        dangling=True,
    )
    trio = (rows[0], warn, dangling_row)
    dangling = filter_relations(trio, status=KIND_DANGLING)
    assert [r.kind for r in dangling] == ['parallel']
    assert dangling[0].status == 'Dangling'
    and_over = filter_relations(
        trio, kind='parallel', status=KIND_OVER_DEFINING)
    assert [r.status for r in and_over] == ['Over-defining']
    and_scope = filter_relations(
        trio, scope=SCOPE_SELECTED, selected_names=('L3',),
        status=KIND_DANGLING, kind='parallel')
    assert and_scope == [dangling_row]
    suppressed_row = RelationRow(
        relation_id=3,
        kind='vertical',
        title='Vertical',
        entity_names=('L4',),
        lineno=15,
        warning=False,
        letter='V',
        suppressed=True,
    )
    quartet = trio + (suppressed_row,)
    only_suppressed = filter_relations(quartet, status=KIND_SUPPRESSED)
    assert only_suppressed == [suppressed_row]
    assert [row.status for row in only_suppressed] == [STATUS_SUPPRESSED]
    assert filter_relations(quartet, kind=KIND_SUPPRESSED) == [suppressed_row]
    assert filter_relations(rows, status=KIND_SUPPRESSED) == []
    assert default_scope(('L1',)) == SCOPE_SELECTED
    assert default_scope(()) == SCOPE_ALL


def test_semicolon_joined_calls_keep_column_and_call_index():
    sk = _sketch()
    a = sk.point(0.0 * mm, 0.0 * mm, name='A')
    b = sk.point(10.0 * mm, 0.0 * mm, name='B')
    c = sk.point(0.0 * mm, 4.0 * mm, name='C')
    d = sk.point(10.0 * mm, 4.0 * mm, name='D')
    l1 = sk.line(a, b, name='L1')
    l2 = sk.line(c, d, name='L2')
    sk.constrain(_stamp(
        sk.horizontal(l1), 'h0', line=20, column=4, call_index=0))
    sk.constrain(_stamp(
        sk.horizontal(l2), 'h1', line=20, column=36, call_index=1))
    rows = list_relations(sk)
    assert len(rows) == 2
    assert {row.kind for row in rows} == {'horizontal'}
    by_name = {row.entity_names: row for row in rows}
    assert by_name[('L1',)].column == 4
    assert by_name[('L1',)].call_index == 0
    assert by_name[('L2',)].column == 36
    assert by_name[('L2',)].call_index == 1


def test_relation_identity_ignores_renumbered_id():
    left = list_relations(_parallel_and_horizontal())[0]
    shifted = RelationRow(
        relation_id=left.relation_id + 3,
        kind=left.kind,
        title=left.title,
        entity_names=left.entity_names,
        lineno=left.lineno,
        warning=left.warning,
        letter=left.letter,
        arg_index=left.arg_index,
        column=left.column,
        call_index=left.call_index,
    )
    neighbour = list_relations(_parallel_and_horizontal())[1]
    assert relation_identity(left) == relation_identity(shifted)
    assert relation_identity(left) != relation_identity(neighbour)


def _four_arg_overdefined():
    """UX #3449 / #3464 fixture: one constrain(), one redundant extra.

    ``horizontal(L1)``, ``horizontal(L3)``, ``parallel(L1, L3)``,
    ``vertical(L4)`` share one origin. The parallel is the extra.
    """
    sk = _sketch()
    a = sk.point(0.0 * mm, 0.0 * mm, name='A')
    b = sk.point(40.0 * mm, 0.0 * mm, name='B')
    c = sk.point(0.0 * mm, 10.0 * mm, name='C')
    d = sk.point(40.0 * mm, 10.0 * mm, name='D')
    l1 = sk.line(a, b, name='L1')
    l3 = sk.line(c, d, name='L3')
    l4 = sk.line(a, c, name='L4')
    origin = ConstraintOrigin(
        file='four_arg.py',
        line=20,
        column=4,
        call_index=0,
        end_line=20,
        end_column=80,
        span_digest='four',
    )
    exprs = (
        sk.horizontal(l1),
        sk.horizontal(l3),
        sk.parallel(l1, l3),
        sk.vertical(l4),
    )
    for expr in exprs:
        expr.origin = origin
    sk.constrain(*exprs)
    return sk, origin


def test_dangling_row_caption_has_no_warning_badge():
    both = RelationRow(
        relation_id=0,
        kind='parallel',
        title='Parallel',
        entity_names=('L1', 'L3'),
        lineno=13,
        warning=True,
        letter='∥',
        dangling=True,
    )
    assert both.status == STATUS_DANGLING
    assert WARNING_BADGE not in both.caption
    assert both.caption == 'Parallel: L1, L3'


def test_display_delete_relations_icon_is_relation_glyph_with_x():
    from pathlib import Path

    source = (
        Path(__file__).resolve().parents[1]
        / 'kenforma' / 'ui' / 'primary_icons.py'
    ).read_text(encoding='utf-8')
    assert "elif key == 'display_delete_relations':" in source
    assert 'Relation glyph with a small x' in source


def test_warning_badge_on_a_redundant_row():
    from kenforma.solver.config import EntityDofFinding
    from kenforma.ui.sketch_relations import collect_relations, unique_relations

    sk = _parallel_and_horizontal()
    expr = sk.constraints[1]
    finding = EntityDofFinding(
        code='redundant', label='parallel(L1, L3)', origin=expr.origin)
    glyphs = collect_relations(sk, (finding,))
    rows = unique_relations(glyphs)
    warn = next(row for row in rows if row.kind == 'parallel')
    assert warn.warning is True
    assert warn.caption == f'Parallel: L1, L3 {WARNING_BADGE}'


def test_multi_arg_constrain_flags_only_the_redundant_argument():
    """#3464 B1: one 4-arg constrain, exactly one extra, only that row."""
    from kenforma.solver.config import EntityDofFinding
    from kenforma.ui.sketch_relations import collect_relations, unique_relations

    sk, origin = _four_arg_overdefined()
    assert [expr.kind for expr in sk.constraints] == [
        'horizontal', 'horizontal', 'parallel', 'vertical']
    assert all(expr.origin is origin for expr in sk.constraints)
    finding = EntityDofFinding(
        code='redundant', label='parallel(L1, L3)', origin=origin)
    rows = unique_relations(collect_relations(sk, (finding,)))
    assert [row.kind for row in rows] == [
        'horizontal', 'horizontal', 'parallel', 'vertical']
    assert [row.arg_index for row in rows] == [0, 1, 2, 3]
    assert [row.warning for row in rows] == [False, False, True, False]
    over = filter_relations(rows, kind=KIND_OVER_DEFINING)
    assert [row.kind for row in over] == ['parallel']
    assert over[0].entity_names == ('L1', 'L3')
    assert over[0].caption == f'Parallel: L1, L3 {WARNING_BADGE}'


def test_multi_arg_finding_arg_index_flags_that_argument():
    """#3464 B1: ``(origin, arg_index)`` names one argument of the call."""
    from types import SimpleNamespace

    sk, origin = _four_arg_overdefined()
    finding = SimpleNamespace(
        code='redundant',
        label='',
        origin=origin,
        arg_index=2,
    )
    rows = list_relations(sk, (finding,))
    assert [row.kind for row in rows] == [
        'horizontal', 'horizontal', 'parallel', 'vertical']
    assert [row.warning for row in rows] == [False, False, True, False]
    assert [row.arg_index for row in rows] == [0, 1, 2, 3]


def test_shared_origin_without_arg_identity_flags_nothing():
    """#3464 B1: if K6 cannot attribute below the call, flag nothing."""
    from kenforma.solver.config import EntityDofFinding

    sk, origin = _four_arg_overdefined()
    finding = EntityDofFinding(
        code='redundant', label='over-defined', origin=origin)
    rows = list_relations(sk, (finding,))
    assert len(rows) == 4
    assert [row.warning for row in rows] == [False, False, False, False]
    assert filter_relations(rows, kind=KIND_OVER_DEFINING) == []


def test_k6_four_arg_constrain_flags_only_the_parallel_extra():
    """#3464 B1: live K6 findings name the parallel, not the other args."""
    from kenforma.solver.solver import entity_dof

    sk, _origin = _four_arg_overdefined()
    report = entity_dof(sk)
    redundant = [
        item for item in report.findings if item.code == 'redundant']
    assert len(redundant) == 1
    assert redundant[0].label.startswith('parallel')
    rows = list_relations(sk, report.findings)
    assert [row.kind for row in rows] == [
        'horizontal', 'horizontal', 'parallel', 'vertical']
    assert [row.warning for row in rows] == [False, False, True, False]
    over = filter_relations(rows, kind=KIND_OVER_DEFINING)
    assert [row.kind for row in over] == ['parallel']
    assert over[0].arg_index == 2


def _four_arg_source() -> str:
    return (
        "from kenforma.units import mm\n"
        "from kenforma.part import Part\n"
        "\n"
        "part = Part(name='plate')\n"
        "\n"
        "@part.sketch(part.XY_plane)\n"
        "def profile(sk):\n"
        "    A = sk.point(0.0 * mm, 0.0 * mm, name='A')\n"
        "    B = sk.point(40.0 * mm, 0.0 * mm, name='B')\n"
        "    C = sk.point(0.0 * mm, 10.0 * mm, name='C')\n"
        "    D = sk.point(40.0 * mm, 10.0 * mm, name='D')\n"
        "    L1 = sk.line(A, B, name='L1')\n"
        "    L3 = sk.line(C, D, name='L3')\n"
        "    L4 = sk.line(A, C, name='L4')\n"
        "    sk.constrain(sk.horizontal(L1), sk.horizontal(L3), "
        "sk.parallel(L1, L3), sk.vertical(L4))\n"
        "    return sk\n"
    )


def test_delete_all_over_defining_removes_only_the_parallel():
    """T1: Delete all under Over-defining drops only the 4-arg extra."""
    from kenforma.solver.solver import entity_dof
    from kenforma.ui.picking import Refusal
    from kenforma.ui.sketch_on_plane import place_on_standard
    from kenforma.ui.sketch_relation_delete import delete_relation
    from kenforma.units import execute_kenforma_source

    source = _four_arg_source()
    runnable = source.rstrip() + '\n\nprofile()\n'
    ns = execute_kenforma_source(runnable)
    sketch = ns['part'].get_feature('profile').params['sketch']
    rows = list_relations(sketch, entity_dof(sketch).findings)
    assert [row.kind for row in rows] == [
        'horizontal', 'horizontal', 'parallel', 'vertical']
    assert [row.warning for row in rows] == [False, False, True, False]
    over = filter_relations(rows, kind=KIND_OVER_DEFINING)
    assert [row.kind for row in over] == ['parallel']
    assert over[0].arg_index == 2
    assert relation_identity(over[0]) == relation_identity(rows[2])
    kept = [relation_identity(row) for row in rows if not row.warning]
    assert [row[-1] for row in kept] == [0, 1, 3]

    placed = place_on_standard('xy')
    current = source
    for row in sorted(
            over, key=lambda item: (item.lineno, item.column, item.arg_index),
            reverse=True):
        edit = delete_relation(current, placed, row)
        assert not isinstance(edit, Refusal), edit
        current = edit.text
    expected = source.replace(
        'sk.constrain(sk.horizontal(L1), sk.horizontal(L3), '
        'sk.parallel(L1, L3), sk.vertical(L4))',
        'sk.constrain(sk.horizontal(L1), sk.horizontal(L3), '
        'sk.vertical(L4))',
    )
    assert current == expected
    after = execute_kenforma_source(current.rstrip() + '\n\nprofile()\n')
    remaining = list_relations(
        after['part'].get_feature('profile').params['sketch'])
    assert [(row.kind, row.entity_names, row.arg_index) for row in remaining] == [
        ('horizontal', ('L1',), 0),
        ('horizontal', ('L3',), 1),
        ('vertical', ('L4',), 2),
    ]
    assert relation_identity(remaining[0]) == kept[0]
    assert relation_identity(remaining[1]) == kept[1]
    assert all(row.kind != 'parallel' for row in remaining)


def test_ambiguous_duplicate_horizontal_label_flags_nothing():
    """T2: two identical horizontal(L1) args, label-only finding, flag none."""
    from kenforma.solver.config import EntityDofFinding

    sk = _sketch()
    a = sk.point(0.0 * mm, 0.0 * mm, name='A')
    b = sk.point(40.0 * mm, 0.0 * mm, name='B')
    l1 = sk.line(a, b, name='L1')
    origin = ConstraintOrigin(
        file='dup.py',
        line=12,
        column=4,
        call_index=0,
        end_line=12,
        end_column=40,
        span_digest='dup',
    )
    first = sk.horizontal(l1)
    second = sk.horizontal(l1)
    first.origin = origin
    second.origin = origin
    sk.constrain(first, second)
    finding = EntityDofFinding(
        code='redundant', label='horizontal(L1)', origin=origin)
    rows = list_relations(sk, (finding,))
    assert [row.kind for row in rows] == ['horizontal', 'horizontal']
    assert [row.entity_names for row in rows] == [('L1',), ('L1',)]
    assert [row.arg_index for row in rows] == [0, 1]
    assert [row.warning for row in rows] == [False, False]
    assert filter_relations(rows, kind=KIND_OVER_DEFINING) == []


def test_multi_arg_finding_expr_object_flags_that_argument():
    """QA2 N1: a finding that carries the constraint object, blank label."""
    from types import SimpleNamespace

    sk, origin = _four_arg_overdefined()
    extra = sk.constraints[2]
    assert extra.kind == 'parallel'
    for key in ('expr', 'constraint'):
        finding = SimpleNamespace(
            code='redundant', label='', origin=origin, **{key: extra})
        rows = list_relations(sk, (finding,))
        assert [row.warning for row in rows] == [False, False, True, False]


def test_kind_only_k6_label_flags_the_unique_sibling():
    """QA2 N3: kind-only ``parallel`` names the unique sibling."""
    from kenforma.solver.config import EntityDofFinding

    sk, origin = _four_arg_overdefined()
    finding = EntityDofFinding(
        code='redundant', label='parallel', origin=origin)
    rows = list_relations(sk, (finding,))
    assert [row.warning for row in rows] == [False, False, True, False]
    over = filter_relations(rows, kind=KIND_OVER_DEFINING)
    assert [row.kind for row in over] == ['parallel']
    ambiguous = EntityDofFinding(
        code='redundant', label='horizontal', origin=origin)
    assert [row.warning for row in list_relations(sk, (ambiguous,))] == [
        False, False, False, False]


def test_selected_entity_names_from_glyph_and_overlay():
    class _Rel:
        entity_names = ('L1', 'L3')
        entity_name = 'L1'

    class _Line:
        write_name = 'L2'
        name = 'L2'
        kernel_name = ''

    class _Viewport:
        selected_relation = _Rel()
        selected_overlay_lines = ()

    assert selected_entity_names(_Viewport()) == frozenset({'L1', 'L3'})

    class _Picked:
        selected_relation = None
        selected_overlay_lines = (_Line(),)

    assert selected_entity_names(_Picked()) == frozenset({'L2'})
    assert selected_entity_names(None) == frozenset()


def test_stale_findings_do_not_paint_over_defining_rows():
    """#3464 S1: a mismatched or missing report is out of date, not empty."""
    sitting, origin = _four_arg_overdefined()
    other, _ = _four_arg_overdefined()

    class _Session:
        def __init__(self, sketch):
            self.sketch = sketch

    class _Report:
        def __init__(self, items):
            self.findings = items

    from kenforma.solver.config import EntityDofFinding

    finding = EntityDofFinding(
        code='redundant', label='parallel(L1, L3)', origin=origin)
    report = _Report((finding,))
    live = live_findings(_Session(sitting), report, sitting)
    assert findings_are_stale(_Session(other), report, sitting) is True
    assert findings_are_stale(None, report, sitting) is True
    assert findings_are_stale(_Session(sitting), None, sitting) is True
    assert findings_are_stale(_Session(sitting), report, sitting) is False
    rows = list_relations(sitting, live)
    assert [row.warning for row in rows] == [False, False, True, False]
    stale_rows = list_relations(sitting, None)
    assert [row.warning for row in stale_rows] == [False, False, False, False]
    assert filter_relations(stale_rows, kind=KIND_OVER_DEFINING) == []
    assert empty_message(SCOPE_ALL, KIND_OVER_DEFINING, stale=True) == EMPTY_STALE


def _writer_source(body: str) -> str:
    return (
        "from kenforma.units import mm\n"
        "from kenforma.part import Part\n"
        "\n"
        "part = Part(name='plate')\n"
        "\n"
        "@part.sketch(part.XY_plane)\n"
        "def profile(sk):\n"
        "    A = sk.point(0.0 * mm, 0.0 * mm, name='A')\n"
        "    B = sk.point(10.0 * mm, 0.0 * mm, name='B')\n"
        "    C = sk.point(0.0 * mm, 4.0 * mm, name='C')\n"
        "    D = sk.point(10.0 * mm, 4.0 * mm, name='D')\n"
        "    L1 = sk.line(A, B, name='L1')\n"
        "    L2 = sk.line(C, D, name='L2')\n"
        f"{body}"
        "    return sk\n"
    )


def _writer_row(kind, names, lineno, **kwargs):
    return RelationRow(
        relation_id=0,
        kind=kind,
        title=kind.replace('_', ' ').title(),
        entity_names=names,
        lineno=lineno,
        warning=False,
        letter=kind[:1].upper(),
        **kwargs,
    )


def test_writer_suppress_comments_and_unsuppress_is_byte_identical():
    from kenforma.ui.picking import Refusal
    from kenforma.ui.sketch_on_plane import place_on_standard
    from kenforma.ui.sketch_relation_edit import suppress_relation
    from kenforma.units import execute_kenforma_source

    source = _writer_source("    sk.constrain(sk.horizontal(L1))\n")
    lineno = source.splitlines().index('    sk.constrain(sk.horizontal(L1))') + 1
    placed = place_on_standard('xy')
    row = _writer_row('horizontal', ('L1',), lineno, column=4, call_index=0)
    edit = suppress_relation(source, placed, row)
    assert not isinstance(edit, Refusal), edit
    assert '    # sk.constrain(sk.horizontal(L1))\n' in edit.text
    assert '    sk.constrain(sk.horizontal(L1))\n' not in edit.text
    ns = execute_kenforma_source(edit.text.rstrip() + '\n\nprofile()\n')
    sketch = ns['part'].get_feature('profile').params['sketch']
    assert not any(expr.kind == 'horizontal' for expr in sketch.constraints)
    listed = list_relations(sketch, source=edit.text, placed=placed)
    assert any(item.suppressed and item.kind == 'horizontal' for item in listed)
    off = suppress_relation(edit.text, placed, listed[-1])
    assert not isinstance(off, Refusal), off
    assert off.text == source
    assert off.summary.startswith('Restored ')


def test_writer_suppress_semicolon_and_multi_arg_round_trip():
    from kenforma.ui.picking import Refusal
    from kenforma.ui.sketch_on_plane import place_on_standard
    from kenforma.ui.sketch_relation_edit import suppress_relation

    placed = place_on_standard('xy')
    semi = _writer_source(
        "    sk.constrain(sk.horizontal(L1)); sk.constrain(sk.horizontal(L2))\n")
    lineno = semi.splitlines().index(
        '    sk.constrain(sk.horizontal(L1)); sk.constrain(sk.horizontal(L2))') + 1
    first = _writer_row('horizontal', ('L1',), lineno, column=4, call_index=0)
    semi_line = next(
        line for line in semi.splitlines()
        if 'sk.constrain(sk.horizontal(L2))' in line)
    second = _writer_row(
        'horizontal', ('L2',), lineno,
        column=semi_line.index('sk.constrain(sk.horizontal(L2))'),
        call_index=1)
    for row in (first, second):
        on = suppress_relation(semi, placed, row)
        assert not isinstance(on, Refusal), on
        listed = list_relations(None, source=on.text, placed=placed)
        marked = [item for item in listed if item.suppressed]
        assert marked
        off = suppress_relation(on.text, placed, marked[0])
        assert not isinstance(off, Refusal), off
        assert off.text == semi
        assert 'Restored' in off.summary

    multi = _writer_source(
        "    sk.constrain(sk.horizontal(L1), sk.vertical(L2))\n")
    mline = multi.splitlines().index(
        '    sk.constrain(sk.horizontal(L1), sk.vertical(L2))') + 1
    horiz = _writer_row('horizontal', ('L1',), mline, column=4, arg_index=0)
    vert = _writer_row('vertical', ('L2',), mline, column=4, arg_index=1)
    for row in (horiz, vert):
        on = suppress_relation(multi, placed, row)
        assert not isinstance(on, Refusal), on
        listed = list_relations(None, source=on.text, placed=placed)
        marked = [
            item for item in listed
            if item.suppressed and item.kind == row.kind]
        assert marked
        off = suppress_relation(on.text, placed, marked[0])
        assert not isinstance(off, Refusal), off
        assert off.text == multi
        assert off.summary.startswith('Restored')


def test_writer_replace_rewrites_only_that_name():
    from kenforma.ui.picking import Refusal
    from kenforma.ui.sketch_on_plane import place_on_standard
    from kenforma.ui.sketch_relation_edit import (
        MSG_INCOMPATIBLE, MSG_NO_ENTITY, MSG_NO_REPLACEMENT, replace_relation,
    )

    source = _writer_source(
        "    sk.constrain(sk.horizontal(L1))\n"
        "    sk.constrain(sk.vertical(L2))\n")
    lineno = source.splitlines().index('    sk.constrain(sk.horizontal(L1))') + 1
    placed = place_on_standard('xy')
    row = _writer_row('horizontal', ('L1',), lineno, column=4, call_index=0)
    edit = replace_relation(source, placed, row, 'L2', operand_name='L1')
    assert not isinstance(edit, Refusal), edit
    assert 'sk.constrain(sk.horizontal(L2))' in edit.text
    assert 'sk.constrain(sk.vertical(L2))' in edit.text
    refused = replace_relation(source, placed, row, 'A', operand_name='L1')
    assert isinstance(refused, Refusal)
    assert refused.message == MSG_INCOMPATIBLE
    assert source.count('sk.horizontal(L1)') == 1
    assert MSG_NO_ENTITY == (
        'That entity is not in this sketch; nothing was replaced.')
    assert MSG_NO_REPLACEMENT == (
        'Select a sketch entity to replace that operand.')
    missing = replace_relation(source, placed, row, 'L99', operand_name='L1')
    assert isinstance(missing, Refusal)
    assert missing.message == MSG_NO_ENTITY
    empty = replace_relation(source, placed, row, '', operand_name='L1')
    assert isinstance(empty, Refusal)
    assert empty.message == MSG_NO_REPLACEMENT

    multi = _writer_source(
        "    sk.constrain(sk.horizontal(L1), sk.vertical(L2))\n")
    mline = multi.splitlines().index(
        '    sk.constrain(sk.horizontal(L1), sk.vertical(L2))') + 1
    horiz = _writer_row(
        'horizontal', ('L1',), mline, column=4, arg_index=0)
    swapped = replace_relation(multi, placed, horiz, 'L2', operand_name='L1')
    assert not isinstance(swapped, Refusal), swapped
    assert swapped.text == multi.replace(
        'sk.constrain(sk.horizontal(L1), sk.vertical(L2))',
        'sk.constrain(sk.horizontal(L2), sk.vertical(L2))')
    vert = _writer_row('vertical', ('L2',), mline, column=4, arg_index=1)
    other = replace_relation(multi, placed, vert, 'L1', operand_name='L1')
    assert isinstance(other, Refusal)
    assert multi.count('sk.horizontal(L1)') == 1
    assert multi.count('sk.vertical(L2)') == 1

    # A2: L1 lives only on the sibling argument. C is a distinct name.
    sibling_src = _writer_source(
        "    sk.constrain(sk.horizontal(L1), sk.vertical(L2))\n")
    sline = sibling_src.splitlines().index(
        '    sk.constrain(sk.horizontal(L1), sk.vertical(L2))') + 1
    sibling_row = _writer_row(
        'vertical', ('L2',), sline, column=4, arg_index=1)
    before = sibling_src
    sibling = replace_relation(
        sibling_src, placed, sibling_row, 'C', operand_name='L1')
    assert isinstance(sibling, Refusal)
    assert sibling_src == before
    assert sibling_src.count('sk.horizontal(L1)') == 1
    assert sibling_src.count('sk.vertical(L2)') == 1
    assert 'sk.horizontal(C)' not in sibling_src
    assert 'sk.vertical(C)' not in sibling_src


def test_writer_suppress_relations_two_rows_one_undo():
    from kenforma.ui.picking import Refusal
    from kenforma.ui.sketch_on_plane import place_on_standard
    from kenforma.ui.sketch_relation_edit import suppress_relations
    from kenforma.ui.sketch_relations import panel_suppress_status

    placed = place_on_standard('xy')
    source = _writer_source(
        "    sk.constrain(sk.horizontal(L1))\n"
        "    sk.constrain(sk.vertical(L2))\n")
    h_line = source.splitlines().index('    sk.constrain(sk.horizontal(L1))') + 1
    v_line = source.splitlines().index('    sk.constrain(sk.vertical(L2))') + 1
    rows = (
        _writer_row('horizontal', ('L1',), h_line, column=4, call_index=0),
        _writer_row('vertical', ('L2',), v_line, column=4, call_index=0),
    )
    edit = suppress_relations(source, placed, rows)
    assert not isinstance(edit, Refusal), edit
    assert '    # sk.constrain(sk.horizontal(L1))\n' in edit.text
    assert '    # sk.constrain(sk.vertical(L2))\n' in edit.text
    assert edit.summary == panel_suppress_status(2, 0)
    listed = list_relations(None, source=edit.text, placed=placed)
    marked = [item for item in listed if item.suppressed]
    assert len(marked) == 2
    off = suppress_relations(edit.text, placed, marked)
    assert not isinstance(off, Refusal), off
    assert off.text == source
    assert off.summary == panel_suppress_status(0, 2)

    multi = _writer_source(
        "    sk.constrain(sk.horizontal(L1), sk.vertical(L2))\n")
    mline = multi.splitlines().index(
        '    sk.constrain(sk.horizontal(L1), sk.vertical(L2))') + 1
    both = (
        _writer_row('horizontal', ('L1',), mline, column=4, arg_index=0),
        _writer_row('vertical', ('L2',), mline, column=4, arg_index=1),
    )
    on = suppress_relations(multi, placed, both)
    assert not isinstance(on, Refusal), on
    expected = multi.replace(
        '    sk.constrain(sk.horizontal(L1), sk.vertical(L2))\n',
        '    # sk.constrain(sk.horizontal(L1), sk.vertical(L2))\n')
    assert on.text == expected
    marked = [
        item for item in list_relations(None, source=on.text, placed=placed)
        if item.suppressed]
    assert len(marked) == 2
    off = suppress_relations(on.text, placed, marked)
    assert not isinstance(off, Refusal), off
    assert off.text == multi


def test_writer_suppress_extracted_arg_has_no_trailing_comma_or_hash_n():
    from kenforma.ui.picking import Refusal
    from kenforma.ui.sketch_on_plane import place_on_standard
    from kenforma.ui.sketch_relation_edit import suppress_relation

    placed = place_on_standard('xy')
    source = _writer_source(
        "    sk.constrain(sk.horizontal(L1), sk.vertical(L2))\n")
    lineno = source.splitlines().index(
        '    sk.constrain(sk.horizontal(L1), sk.vertical(L2))') + 1
    horiz = _writer_row('horizontal', ('L1',), lineno, column=4, arg_index=0)
    edit = suppress_relation(source, placed, horiz)
    assert not isinstance(edit, Refusal), edit
    assert '# sk.constrain(sk.horizontal(L1))  # extracted 0\n' in edit.text
    assert '# sk.constrain(sk.horizontal(L1),)' not in edit.text
    assert '# sk.constrain(sk.horizontal(L1),)  #0' not in edit.text
    listed = list_relations(None, source=edit.text, placed=placed)
    marked = [
        item for item in listed
        if item.suppressed and item.kind == 'horizontal']
    assert marked
    off = suppress_relation(edit.text, placed, marked[0])
    assert not isinstance(off, Refusal), off
    assert off.text == source


def test_writer_suppress_semicolon_leaves_no_dangling_semicolon():
    from kenforma.ui.picking import Refusal
    from kenforma.ui.sketch_on_plane import place_on_standard
    from kenforma.ui.sketch_relation_edit import suppress_relation

    placed = place_on_standard('xy')
    source = _writer_source(
        "    sk.constrain(sk.horizontal(L1)); sk.constrain(sk.horizontal(L2))\n")
    lineno = source.splitlines().index(
        '    sk.constrain(sk.horizontal(L1)); sk.constrain(sk.horizontal(L2))') + 1
    semi_line = next(
        line for line in source.splitlines()
        if 'sk.constrain(sk.horizontal(L2))' in line)
    second = _writer_row(
        'horizontal', ('L2',), lineno,
        column=semi_line.index('sk.constrain(sk.horizontal(L2))'),
        call_index=1)
    edit = suppress_relation(source, placed, second)
    assert not isinstance(edit, Refusal), edit
    text = edit.text
    live = [
        line for line in text.splitlines()
        if line.strip().startswith('sk.constrain(')]
    assert live
    assert not any(line.rstrip().endswith(';') for line in live)
    assert 'sk.constrain(sk.horizontal(L1));' not in text
    assert '# sk.constrain(sk.horizontal(L2))  # joined' in text
    assert '# sk.constrain(sk.horizontal(L2));' not in text
    listed = list_relations(None, source=text, placed=placed)
    marked = [item for item in listed if item.suppressed]
    assert marked
    off = suppress_relation(text, placed, marked[0])
    assert not isinstance(off, Refusal), off
    assert off.text == source


def test_writer_restore_semicolon_trailer_keeps_following_constrain():
    """B1: a following same-indent constrain is not the leader sibling."""
    from kenforma.ui.picking import Refusal
    from kenforma.ui.sketch_on_plane import place_on_standard
    from kenforma.ui.sketch_relation_edit import suppress_relation

    placed = place_on_standard('xy')
    source = _writer_source(
        "    sk.constrain(sk.horizontal(L1)); sk.constrain(sk.horizontal(L2))\n"
        "    sk.constrain(sk.vertical(L2))\n")
    lineno = source.splitlines().index(
        '    sk.constrain(sk.horizontal(L1)); sk.constrain(sk.horizontal(L2))') + 1
    semi_line = next(
        line for line in source.splitlines()
        if 'sk.constrain(sk.horizontal(L2))' in line)
    second = _writer_row(
        'horizontal', ('L2',), lineno,
        column=semi_line.index('sk.constrain(sk.horizontal(L2))'),
        call_index=1)
    edit = suppress_relation(source, placed, second)
    assert not isinstance(edit, Refusal), edit
    text = edit.text
    assert '# sk.constrain(sk.horizontal(L2))  # joined' in text
    assert 'sk.constrain(sk.vertical(L2))' in text
    assert 'sk.constrain(sk.horizontal(L2)); sk.constrain(sk.vertical(L2))' not in text
    listed = list_relations(None, source=text, placed=placed)
    marked = [
        item for item in listed
        if item.suppressed and item.kind == 'horizontal'
        and item.entity_names == ('L2',)]
    assert marked
    off = suppress_relation(text, placed, marked[0])
    assert not isinstance(off, Refusal), off
    assert off.text == source
    assert (
        '    sk.constrain(sk.horizontal(L1)); sk.constrain(sk.horizontal(L2))\n'
        in off.text)
    assert '    sk.constrain(sk.vertical(L2))\n' in off.text
    assert 'sk.constrain(sk.horizontal(L2)); sk.constrain(sk.vertical(L2))' not in off.text


def test_writer_restore_tip_semi_trailer_with_following_constrain():
    """Tip ``# sk.constrain(b);`` still reattaches to the previous live call."""
    from kenforma.ui.picking import Refusal
    from kenforma.ui.sketch_on_plane import place_on_standard
    from kenforma.ui.sketch_relation_edit import suppress_relation

    placed = place_on_standard('xy')
    source = _writer_source(
        "    sk.constrain(sk.horizontal(L1))\n"
        "    # sk.constrain(sk.horizontal(L2));\n"
        "    sk.constrain(sk.vertical(L2))\n")
    lineno = source.splitlines().index(
        '    # sk.constrain(sk.horizontal(L2));') + 1
    row = _writer_row(
        'horizontal', ('L2',), lineno, column=4, call_index=0, suppressed=True)
    edit = suppress_relation(source, placed, row)
    assert not isinstance(edit, Refusal), edit
    assert (
        '    sk.constrain(sk.horizontal(L1)); sk.constrain(sk.horizontal(L2))\n'
        in edit.text)
    assert '    sk.constrain(sk.vertical(L2))\n' in edit.text
    assert 'sk.constrain(sk.horizontal(L2)); sk.constrain(sk.vertical(L2))' not in edit.text


def test_writer_restore_accepts_legacy_extracted_comment():
    from kenforma.ui.picking import Refusal
    from kenforma.ui.sketch_on_plane import place_on_standard
    from kenforma.ui.sketch_relation_edit import suppress_relation

    placed = place_on_standard('xy')
    source = _writer_source(
        "    # sk.constrain(sk.horizontal(L1),)  #0\n"
        "    sk.constrain(sk.vertical(L2))\n")
    lineno = source.splitlines().index(
        '    # sk.constrain(sk.horizontal(L1),)  #0') + 1
    row = _writer_row(
        'horizontal', ('L1',), lineno, column=4, arg_index=0, suppressed=True)
    edit = suppress_relation(source, placed, row)
    assert not isinstance(edit, Refusal), edit
    assert 'sk.constrain(sk.horizontal(L1), sk.vertical(L2))' in edit.text
    assert '# sk.constrain(sk.horizontal(L1),)' not in edit.text
