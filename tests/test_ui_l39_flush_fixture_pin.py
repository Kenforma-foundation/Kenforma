"""Pin the per-file DeferredDelete flush in the heavy l39 dialog files.

These l39 files each leave hundreds to thousands of deleteLater()
widgets per xdist worker without a flush (the #4469 crash class:
zombie widgets pile up until a quick-tier worker dies). Each now has
an autouse ``_flush_deferred_delete`` fixture that posts
DeferredDelete after every test. This text pin fails if one is
dropped or no longer flushes. No Qt, no timing.
"""
import ast
from pathlib import Path

import pytest

TESTS = Path(__file__).resolve().parent
FILES = (
    'test_ui_l39_shape_commit_meter.py',
    'test_ui_l39_shape_commit_um.py',
    'test_ui_l39_spin_trailing_zeros.py',
    'test_ui_l39_sweep_autoscale.py',
    'test_ui_l39_sweep_poly_seed_wrap.py',
    'test_ui_l39_sweep_live_fit.py',
    'test_ui_l39_sweep_chrome_stub.py',
)


def _fixture(tree):
    for node in tree.body:
        if (isinstance(node, ast.FunctionDef)
                and node.name == '_flush_deferred_delete'):
            return node
    return None


@pytest.mark.parametrize('name', FILES)
def test_file_flushes_deferred_delete_after_each_test(name):
    src = (TESTS / name).read_text(encoding='utf-8')
    fixture = _fixture(ast.parse(src))
    assert fixture is not None, f'{name}: _flush_deferred_delete missing'
    deco = ast.unparse(fixture.decorator_list[0]) if (
        fixture.decorator_list) else ''
    assert deco == 'pytest.fixture(autouse=True)', f'{name}: {deco!r}'
    body = ast.unparse(fixture)
    yield_at = body.find('yield')
    flush_at = body.find(
        'QCoreApplication.sendPostedEvents(None, '
        'QEvent.Type.DeferredDelete)')
    assert 0 <= yield_at < flush_at, f'{name}: no flush after yield'


# The two sweep files also build a real main window. closing() alone
# never deleteLater()s it, so the flush above can't reach it and each
# file left ~680 widgets and 46 hidden tops per run. destroy=True
# deletes the window and flushes in the fixture's own teardown.
WINDOW_FILES = (
    'test_ui_l39_sweep_autoscale.py',
    'test_ui_l39_sweep_poly_seed_wrap.py',
)


@pytest.mark.parametrize('name', WINDOW_FILES)
def test_window_fixture_destroys_the_window(name):
    src = (TESTS / name).read_text(encoding='utf-8')
    tree = ast.parse(src)
    window = next((node for node in tree.body
                   if isinstance(node, ast.FunctionDef)
                   and node.name == 'window'), None)
    assert window is not None, f'{name}: window fixture missing'
    calls = [ast.unparse(node) for node in ast.walk(window)
             if isinstance(node, ast.Call)
             and ast.unparse(node.func) == 'closing']
    assert calls == ['closing(built, destroy=True)'], f'{name}: {calls!r}'


# #4611 QA2 LOW: these two files also assert, after the flush, that no
# Place Sweep frame the test opened is still alive. That check lives in
# the same autouse fixture, so deleting the fixture removed both and
# the files stayed green. Pin the check here, outside the fixture.
FRAME_PIN_FILES = (
    'test_ui_l39_sweep_live_fit.py',
    'test_ui_l39_sweep_chrome_stub.py',
)


@pytest.mark.parametrize('name', FRAME_PIN_FILES)
def test_flush_then_no_live_place_frame(name):
    src = (TESTS / name).read_text(encoding='utf-8')
    tree = ast.parse(src)
    fixture = _fixture(tree)
    assert fixture is not None, f'{name}: _flush_deferred_delete missing'
    body = ast.unparse(fixture)
    before_at = body.find('before = _live_place_frames()')
    yield_at = body.find('yield')
    flush_at = body.find(
        'QCoreApplication.sendPostedEvents(None, '
        'QEvent.Type.DeferredDelete)')
    after_at = body.find('_live_place_frames()', flush_at)
    assert_at = body.find('assert leftover == []', flush_at)
    assert 0 <= before_at < yield_at < flush_at < after_at < assert_at, (
        f'{name}: frame check missing or out of order')
    helper = next((node for node in tree.body
                   if isinstance(node, ast.FunctionDef)
                   and node.name == '_live_place_frames'), None)
    assert helper is not None, f'{name}: _live_place_frames missing'
    text = ast.unparse(helper)
    assert 'QApplication.allWidgets()' in text, name
    assert 'isinstance(w, _PlaceFrame)' in text, name
