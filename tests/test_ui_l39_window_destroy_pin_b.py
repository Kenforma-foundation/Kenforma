"""Window fixtures in the 'b' batch destroy their main window.

closing(built) alone never deleteLater()s the window, so each file left
one whole KenformaMainWindow (about 563 widgets and 41 hidden tops) alive
for the xdist worker, the #4469 crash class. closing(built, destroy=True)
deletes it and flushes DeferredDelete in the same teardown. AST only: no
Qt, no timing, no display marker.
"""
import ast
from pathlib import Path

import pytest

TESTS = Path(__file__).resolve().parent
FILES = (
    'test_ui_l39_replace_face_standing_pins.py',
    'test_ui_l39_sketch_pattern.py',
    'test_ui_l39_sweep_meter.py',
    'test_ui_l39_symmetric_mate.py',
    'test_ui_l39_thread_bolt.py',
    'test_ui_l39_tree_pick_selection.py',
    'test_ui_l39_tree_pick_tint.py',
    'test_ui_l39_vent.py',
    'test_ui_l39_width_mate.py',
)


def _closing_calls(tree):
    for node in ast.walk(tree):
        if (isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
                and node.func.id == 'closing' and node.args
                and isinstance(node.args[0], ast.Name)
                and node.args[0].id == 'built'):
            yield node


@pytest.mark.parametrize('name', FILES)
def test_built_window_is_closed_with_destroy_true(name):
    tree = ast.parse((TESTS / name).read_text(encoding='utf-8'))
    calls = list(_closing_calls(tree))
    assert calls, f'{name}: no closing(built) call'
    for call in calls:
        kws = {kw.arg: kw.value for kw in call.keywords}
        value = kws.get('destroy')
        assert isinstance(value, ast.Constant) and value.value is True, (
            f'{name}:{call.lineno}: closing(built) without destroy=True')
