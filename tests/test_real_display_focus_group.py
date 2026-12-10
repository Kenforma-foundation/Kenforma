"""The real_display_focus group is on every keyboard and focus test.

A display test that sends keys or asks the window manager for focus
has to carry ``xdist_group('real_display_focus')``. ``--dist loadgroup``
then runs that group on one worker. A new test that calls
``present_active``, ``focus_for_keys``, or ``QTest.keyClick`` without
the marker fails here.
"""

from __future__ import annotations

from .real_display_focus import focus_test_ids, missing_group_ids

_REQUIRED = (
    'tests/test_ui_shortcuts.py::test_f5_runs_the_file_from_the_keyboard',
    'tests/test_ui_shortcuts.py::test_ctrl_m_enters_mate_mode_from_the_keyboard',
    'tests/test_ui_shortcuts.py::test_the_whole_gesture_writes_the_mate_into_the_editor',
    'tests/test_ui_shortcuts.py::test_the_preview_cleans_up_after_itself',
    'tests/test_ui_code_editor_pane.py::TestShowCodeEditor::test_focus_moves_with_the_pane',
    'tests/test_ui_code_editor_pane.py::TestShowCodeEditor::test_ctrl_e_fires_while_the_editor_has_focus',
)


def test_keyboard_and_focus_display_tests_share_one_xdist_group():
    ids = focus_test_ids()
    absent = [item for item in _REQUIRED if item not in ids]
    assert absent == []
    assert missing_group_ids() == []


def test_a_new_focus_test_without_the_group_is_caught(tmp_path):
    bare = tmp_path / 'test_bare_focus.py'
    bare.write_text(
        'import pytest\n'
        'pytestmark = pytest.mark.display\n'
        '\n'
        'def test_types_a_key(window):\n'
        '    present_active(window)\n',
        encoding='utf-8',
    )
    marked = tmp_path / 'test_marked_focus.py'
    marked.write_text(
        'import pytest\n'
        'pytestmark = pytest.mark.display\n'
        '\n'
        "@pytest.mark.xdist_group('real_display_focus')\n"
        'def test_types_a_key(window):\n'
        '    present_active(window)\n',
        encoding='utf-8',
    )
    assert missing_group_ids(tmp_path) == [
        'tests/test_bare_focus.py::test_types_a_key',
    ]
