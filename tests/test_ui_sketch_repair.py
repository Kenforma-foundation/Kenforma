"""Sketch ▸ Repair Sketch… — pure source writer plus offscreen Qt."""

from __future__ import annotations

from types import SimpleNamespace

from kenforma.sketch import SketchIssue
from kenforma.ui.command_palette import REPAIR_SKETCH_KEYWORDS
from kenforma.ui.picking import Refusal
from kenforma.ui.primary_chrome import PALETTE_COMMANDS
from kenforma.ui.sketch_on_plane import place_on_standard
from kenforma.ui.sketch_repair import (
    CANCEL_REPAIR_LABEL, EMPTY_REPAIR, ERROR_NO_SKETCH, FIX_ALL_LABEL,
    KEY_REPAIR_SKETCH, MSG_REPAIR_NO_SKETCH, MSG_REPAIR_NO_SKETCH_FIX,
    MSG_REPAIRED_MANY, MSG_REPAIRED_ONE, REPAIR_SKETCH_LABEL,
    REPAIR_SKETCH_PALETTE_TITLE, TIP_REPAIR_NEED_SKETCH, TIP_REPAIR_SKETCH,
    apply_sketch_repair, issue_caption, list_repair_issues,
)
from kenforma.units import execute_kenforma_source


GAPPED = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def profile(sk):
    A = sk.point(0.0 * mm, 0.0 * mm, name='A')
    B = sk.point(10.0 * mm, 0.0 * mm, name='B')
    C = sk.point(10.0 * mm, 10.0 * mm, name='C')
    D = sk.point(0.0 * mm, 10.0 * mm, name='D')
    E = sk.point(0.0 * mm, 0.005 * mm, name='E')
    bottom = sk.line(A, B, name='bottom')
    right = sk.line(B, C, name='right')
    top = sk.line(C, D, name='top')
    left = sk.line(D, E, name='left')
    return sk
'''

CLEAN = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def profile(sk):
    A = sk.point(0.0 * mm, 0.0 * mm, name='A')
    B = sk.point(10.0 * mm, 0.0 * mm, name='B')
    C = sk.point(10.0 * mm, 10.0 * mm, name='C')
    D = sk.point(0.0 * mm, 10.0 * mm, name='D')
    bottom = sk.line(A, B, name='bottom')
    right = sk.line(B, C, name='right')
    top = sk.line(C, D, name='top')
    left = sk.line(D, A, name='left')
    return sk
'''

DUPLICATE = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def profile(sk):
    A = sk.point(0.0 * mm, 0.0 * mm, name='A')
    B = sk.point(10.0 * mm, 0.0 * mm, name='B')
    L1 = sk.line(A, B, name='L1')
    L2 = sk.line(A, B, name='L2')
    sk.constrain(sk.horizontal(L2))
    return sk
'''


def _placed():
    return place_on_standard('xy')


def _sketch(source: str):
    ns = execute_kenforma_source(source)
    return ns['profile']()


def test_palette_row_is_repair_sketch():
    row = next(cmd for cmd in PALETTE_COMMANDS if cmd.key == KEY_REPAIR_SKETCH)
    assert row.title == REPAIR_SKETCH_LABEL == REPAIR_SKETCH_PALETTE_TITLE
    assert row.title == 'Repair Sketch…'
    assert row.action_attr == '_repair_sketch_action'
    assert row.shortcut == ''
    assert 'drawing' not in row.contexts
    assert row.keywords == ('sketch', *REPAIR_SKETCH_KEYWORDS)


def test_gapped_rectangle_lists_one_gap_and_writes_coincident():
    sketch = _sketch(GAPPED)
    issues = list_repair_issues(sketch)
    assert [item.kind for item in issues] == ['gap']
    edit = apply_sketch_repair(GAPPED, _placed(), issues)
    assert not isinstance(edit, Refusal), edit
    assert 'sk.coincident(' in edit.text
    assert edit.base == GAPPED
    assert len(edit.edits) == 1
    assert edit.text != GAPPED
    assert edit.summary == 'Repaired 1 sketch issue. Ctrl+Z to undo.'


def test_clean_source_is_a_noop_and_byte_identical():
    sketch = _sketch(CLEAN)
    assert list_repair_issues(sketch) == ()
    edit = apply_sketch_repair(CLEAN, _placed())
    assert not isinstance(edit, Refusal), edit
    assert edit.text == CLEAN
    assert edit.summary == 'No problems found'


def test_duplicate_write_is_one_replace_entity_call():
    issues = list_repair_issues(_sketch(DUPLICATE))
    assert [item.kind for item in issues] == ['duplicate']
    edit = apply_sketch_repair(DUPLICATE, _placed(), issues)
    assert not isinstance(edit, Refusal), edit
    assert edit.text.count('sk.replace_entity(L2, L1)') == 1
    assert len(edit.edits) == 1
    assert edit.summary == 'Repaired 1 sketch issue. Ctrl+Z to undo.'


def test_command_strings_are_pinned():
    import kenforma.ui.command_palette as palette_mod

    assert REPAIR_SKETCH_LABEL == 'Repair Sketch…'
    assert REPAIR_SKETCH_PALETTE_TITLE == 'Repair Sketch…'
    assert KEY_REPAIR_SKETCH == 'repair_sketch'
    assert TIP_REPAIR_SKETCH == (
        'Find gaps, overlaps, zero-length and duplicate entities, '
        'then fix them in one undo step.')
    assert TIP_REPAIR_NEED_SKETCH == 'Sit a sketch on a plane, then repair it.'
    assert EMPTY_REPAIR == 'No problems found'
    assert FIX_ALL_LABEL == 'Fix all'
    assert CANCEL_REPAIR_LABEL == 'Cancel'
    assert MSG_REPAIR_NO_SKETCH == 'This plane has no sketch to repair.'
    assert MSG_REPAIR_NO_SKETCH_FIX == 'Draw on the overlay first.'
    assert MSG_REPAIRED_ONE == 'Repaired 1 sketch issue. Ctrl+Z to undo.'
    assert MSG_REPAIRED_MANY == 'Repaired {n} sketch issues. Ctrl+Z to undo.'
    assert MSG_REPAIRED_MANY.format(n=2) == (
        'Repaired 2 sketch issues. Ctrl+Z to undo.')
    assert ERROR_NO_SKETCH == 'no_sketch'
    assert REPAIR_SKETCH_KEYWORDS == (
        'repair', 'gap', 'overlap', 'duplicate', 'zero-length', 'fix',
    )
    assert 'REPAIR_SKETCH_KEYWORDS' in palette_mod.__all__
    assert palette_mod.REPAIR_SKETCH_KEYWORDS is REPAIR_SKETCH_KEYWORDS
    assert issue_caption(
        SketchIssue(kind='gap', entities=('A', 'E'), location=(0.0, 0.0))
    ) == 'Gap: A, E'
    assert issue_caption(
        SketchIssue(kind='duplicate', entities=('L1', 'L2'), location=(0.0, 0.0))
    ) == 'Duplicate: L1, L2'
    assert issue_caption(
        SketchIssue(kind='overlap', entities=('L1', 'L2'), location=(0.0, 0.0))
    ) == 'Overlap: L1, L2'
    assert issue_caption(
        SketchIssue(kind='zero_length', entities=('Z',), location=(0.0, 0.0))
    ) == 'Zero-length: Z'


def test_no_sketch_refusal_uses_repair_sentence():
    no_sketch = apply_sketch_repair(
        "from kenforma.part import Part\npart = Part(name='plate')\n",
        _placed(),
    )
    assert isinstance(no_sketch, Refusal)
    assert no_sketch.error_code == 'no_sketch'
    assert no_sketch.message == MSG_REPAIR_NO_SKETCH == (
        'This plane has no sketch to repair.')
    assert no_sketch.fix == MSG_REPAIR_NO_SKETCH_FIX == (
        'Draw on the overlay first.')
    assert str(no_sketch) == (
        'This plane has no sketch to repair. Draw on the overlay first.')


def test_refusal_sentences_are_pinned():
    no_sketch = apply_sketch_repair(
        "from kenforma.part import Part\npart = Part(name='plate')\n",
        _placed(),
    )
    assert isinstance(no_sketch, Refusal)
    assert no_sketch.message == 'This plane has no sketch to repair.'
    assert no_sketch.fix == 'Draw on the overlay first.'
    assert str(no_sketch) == (
        'This plane has no sketch to repair. Draw on the overlay first.')
    assert MSG_REPAIR_NO_SKETCH == 'This plane has no sketch to repair.'
    assert MSG_REPAIR_NO_SKETCH_FIX == 'Draw on the overlay first.'

    no_plane = apply_sketch_repair(GAPPED, None)
    assert isinstance(no_plane, Refusal)
    assert str(no_plane) == (
        'nothing is not a planar face or reference plane a sketch '
        'can sit on. Sit the sketch on XY, XZ, YZ, an offset of those, or a '
        'named planar face, then repair it.')


def test_dialog_lists_the_issues():
    from ._qt import require_qt

    require_qt(allow_module_level=False)
    from PyQt6.QtWidgets import QApplication

    from kenforma.ui.sketch_repair import RepairSketchDialog

    QApplication.instance() or QApplication([])
    issues = (
        SketchIssue(kind='gap', entities=('A', 'E'), location=(0.0, 0.0)),
        SketchIssue(kind='duplicate', entities=('L1', 'L2'), location=(0.0, 0.0)),
    )
    dialog = RepairSketchDialog(issues)
    dialog.show()
    assert dialog.windowTitle() == REPAIR_SKETCH_LABEL
    assert dialog._list.count() == 2
    assert dialog._list.item(0).text() == 'Gap: A, E'
    assert dialog._list.item(1).text() == 'Duplicate: L1, L2'
    assert dialog._fix_all.text() == 'Fix all'
    assert dialog._cancel.text() == 'Cancel'
    assert dialog._fix_all.isEnabled() is True
    assert dialog._empty.isVisible() is False
    dialog.close()


def test_clean_dialog_shows_no_problems_found():
    from ._qt import require_qt

    require_qt(allow_module_level=False)
    from PyQt6.QtWidgets import QApplication

    from kenforma.ui.sketch_repair import RepairSketchDialog

    QApplication.instance() or QApplication([])
    dialog = RepairSketchDialog(())
    dialog.show()
    assert dialog._empty.text() == 'No problems found'
    assert dialog._empty.isVisible() is True
    assert dialog._fix_all.isEnabled() is False
    dialog.close()


def test_action_is_disabled_outside_a_sketch():
    from ._qt import require_editor_qt

    require_editor_qt(allow_module_level=False)
    from PyQt6.QtCore import QSettings
    from PyQt6.QtWidgets import QApplication

    from kenforma.ui.mainwindow import KenformaMainWindow
    from tests._ui_window import closing, remember_built_gl_widget

    QApplication.instance() or QApplication([])
    window = KenformaMainWindow()
    remember_built_gl_widget(window)
    try:
        action = window._repair_sketch_action
        assert action is not None
        assert action.text() == REPAIR_SKETCH_LABEL
        window._refresh_sketch_on_plane_actions()
        assert action.isEnabled() is False
        window._last_part = SimpleNamespace(features=())
        window._viewport.set_sketch_plane(_placed())
        window._refresh_sketch_on_plane_actions()
        assert action.isEnabled() is True
        window._viewport.clear_sketch_plane()
        window._refresh_sketch_on_plane_actions()
        assert action.isEnabled() is False
    finally:
        closing(window, destroy=True)
    del QSettings


def test_fix_all_is_one_undo_step_and_undo_restores_source():
    from ._qt import require_editor_qt

    require_editor_qt(allow_module_level=False)
    from PyQt6.QtWidgets import QApplication

    from kenforma.ui.mainwindow import KenformaMainWindow
    from tests._ui_window import closing, remember_built_gl_widget

    QApplication.instance() or QApplication([])
    window = KenformaMainWindow()
    remember_built_gl_widget(window)
    try:
        window._run_now = lambda: None
        window._run_now_after_sketch_edit = lambda: None
        window._editor.setText(GAPPED)
        window._viewport.set_sketch_plane(_placed())
        window._last_part = SimpleNamespace(features=())
        window._refresh_overlay_lines = lambda: None
        window._request_sitting_findings = lambda: None
        window._refresh_relations_panel = lambda **_k: None
        window._apply_current_sketch_status = lambda: None
        window._update_title = lambda: None
        original = window._editor.text()
        window._repair_sketch(preview=False)
        repaired = window._editor.text()
        assert repaired != original
        assert 'sk.coincident(' in repaired
        window._undo()
        assert window._editor.text() == original
    finally:
        closing(window, destroy=True)
