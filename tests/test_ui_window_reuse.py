"""
tests/test_ui_window_reuse.py
=============================
#3198: module-scoped KenformaMainWindow reuse, and the files that
must stay function-scoped.

No Qt. The reset helper is tested on a stand-in; the classification
maps are pinned against ``quick_xvfb_files``.
"""

from __future__ import annotations

from pathlib import Path

from tests._ui_window import (
    FUNCTION_SCOPED_WINDOW_FILES,
    REUSED_WINDOW_FILES,
    closing,
    is_reusable,
    mark_reusable,
    reset_main_window,
    unmark_reusable,
)
from tests.gl_viewport_files import quick_xvfb_files


REPO = Path(__file__).resolve().parent.parent


class _DummyWindow:
    """Enough of a main window for :func:`reset_main_window`."""

    def __init__(self):
        self._dirty = True
        self._closing = True
        self._last_part = object()
        self._mate_result = object()
        self._selected_face_identifier = 'Box.top'
        self._selected_feature_name = 'Boss1'
        self._undo_focus_widget = object()
        self._reran = True
        self._sketch_undo_depth = 3
        self._run_now = lambda: 'instance'
        self._chrome_undo_stack = lambda: _Chrome()
        self._run_timer = _Stop()
        self._recovery_timer = _Stop()
        self._error_panel_sync_timer = _Stop()
        self._sketch_on_plane = type('Sketch', (), {'active': False})()
        self._editor = _Editor()
        self._viewport = _Viewport()
        self._mate = _Mate()
        self._selection_bus = _Bus()
        self.closed = False

    def _chrome_undo_stack(self):
        return _Chrome()

    def _run_now(self):
        return 'class'

    def _exit_sketch(self):
        return None

    def _clear_selection(self):
        self._selected_face_identifier = None
        return False

    def close(self):
        self.closed = True


class _Stop:
    def stop(self):
        return None


class _Editor:
    def __init__(self):
        self.value = 'old'

    def setText(self, text):
        self.value = text

    def blockSignals(self, blocked):
        return False


class _Viewport:
    def __init__(self):
        self.cleared = False

    def clear_sketch_plane(self):
        self.cleared = True


class _Chrome:
    def __init__(self):
        self.cleared = False

    def clear(self):
        self.cleared = True


class _Mate:
    def __init__(self):
        self.active = True

    def stop(self):
        self.active = False


class _Bus:
    def __init__(self):
        self.messages = [object()]
        self._pending = object()
        self._hits = 4
        self._depth = 1


def test_reset_main_window_clears_overrides_and_editor():
    window = _DummyWindow()
    window._exit_sketch = lambda: None
    window._editor.setText = lambda text: None
    reset_main_window(window)
    assert window._dirty is False
    assert window._closing is False
    assert window._last_part is None
    assert window._mate_result is None
    assert window._selected_face_identifier is None
    assert window._selected_feature_name is None
    assert window._reran is False
    assert window._sketch_undo_depth == 0
    assert '_run_now' not in vars(window)
    assert '_chrome_undo_stack' not in vars(window)
    assert '_exit_sketch' not in vars(window)
    assert 'setText' not in vars(window._editor)
    assert window._editor.value == ''
    assert window._viewport.cleared is True
    assert window._mate.active is False
    assert '_selection_bus' not in vars(window)
    assert window.closed is False


def test_closing_a_reusable_window_resets_instead_of_destroying():
    window = _DummyWindow()
    mark_reusable(window)
    assert is_reusable(window)
    closing(window, destroy=True)
    assert window._last_part is None
    assert window.closed is False
    unmark_reusable(window)
    assert is_reusable(window) is False


def test_function_scoped_window_files_exist_and_have_reasons():
    assert FUNCTION_SCOPED_WINDOW_FILES
    for rel, reason in FUNCTION_SCOPED_WINDOW_FILES.items():
        assert (REPO / rel).is_file(), rel
        assert str(reason).strip(), rel


def test_reused_window_files_exist_and_do_not_overlap():
    assert REUSED_WINDOW_FILES == tuple(sorted(REUSED_WINDOW_FILES))
    assert len(REUSED_WINDOW_FILES) == len(set(REUSED_WINDOW_FILES))
    overlap = set(FUNCTION_SCOPED_WINDOW_FILES) & set(REUSED_WINDOW_FILES)
    assert overlap == set()
    for rel in REUSED_WINDOW_FILES:
        assert (REPO / rel).is_file(), rel
        text = (REPO / rel).read_text(encoding='utf-8')
        assert 'reset_main_window' in text, rel


def test_every_xvfb_window_constructor_is_classified():
    """Every xvfb file that builds a window is reused or documented."""
    classified = set(FUNCTION_SCOPED_WINDOW_FILES) | set(REUSED_WINDOW_FILES)
    missing = []
    for rel in quick_xvfb_files():
        text = (REPO / rel).read_text(encoding='utf-8')
        if 'KenformaMainWindow()' not in text and 'KenformaGLViewport()' not in text:
            continue
        if rel not in classified:
            missing.append(rel)
    assert missing == []
