"""
#3183: with Auto off, sketch-op undo and editor-buffer undo do not save.

A sitting sketch's history step still re-runs for the overlay. Auto
off arms the existing no-save flag so ``_run`` skips ``save_document``.
Auto on still writes, as today.
"""

from __future__ import annotations

import pytest

from ._qt import require_editor_qt

require_editor_qt()

from PyQt6.QtWidgets import QApplication                     # noqa: E402

from kenforma.ui.editor import source_undo_step              # noqa: E402
from kenforma.ui.mainwindow import KenformaMainWindow        # noqa: E402
from kenforma.ui.sketch_draw import SketchStroke             # noqa: E402
from kenforma.ui.undo_scope import apply_editor_undo         # noqa: E402
from ._ui_auto_off_no_save import count_saves as _count_saves  # noqa: E402
from ._ui_window import closing, without_gl                  # noqa: E402


CLEAN = '''\
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm

part = Part(
    name='plate',
    units=UnitSystem('mm', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)

@part.sketch(part.XY_plane)
def profile(sk):
    return sk
'''


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


@pytest.fixture
def window(qapp, tmp_path, monkeypatch):
    settings_file = tmp_path / 'undo-auto-off.ini'

    def _settings(self):
        from PyQt6.QtCore import QSettings
        return QSettings(str(settings_file), QSettings.Format.IniFormat)

    monkeypatch.setattr(KenformaMainWindow, '_settings', _settings)
    with without_gl():
        built = KenformaMainWindow()
    built._refresh_overlay_lines = lambda: None
    built._refresh_sketch_on_plane_actions = lambda: None
    viewport = built._viewport
    viewport.load_part = lambda *a, **k: None
    viewport.load_assembly = lambda *a, **k: None
    viewport.note_dof_stroke = lambda: None
    viewport.note_dof_constraint = lambda: None
    yield built
    closing(built, destroy=True)


def _named_sitting_draw(window, tmp_path, *, auto):
    path = tmp_path / 'plate.kenforma'
    path.write_text(CLEAN, encoding='utf-8')
    window._file_path = path
    window._editor.setText(CLEAN)
    window._dirty = False
    window._update_title()
    window._last_part = object()
    window._auto_run_cb.setChecked(auto)
    window._sketch_on_standard('xy')
    assert window._viewport.sketch_plane is not None
    window._on_sketch_drawn(SketchStroke('line', (0.01, 0.0), (0.03, 0.02)))
    drawn = window._editor.text()
    assert drawn != CLEAN
    assert 'sk.line' in drawn or 'sk.point' in drawn
    return path, drawn


def _editor_buffer_undo(window) -> None:
    """The editor-buffer path: a sitting sketch with the floor zeroed."""
    window._sketch_undo_depth = 0
    if source_undo_step(window._editor, getattr(window, '_source_undo', None)):
        window._after_editor_buffer_history()
        return
    assert apply_editor_undo(window._editor)
    window._after_editor_buffer_history()


def _send_ctrl_z(editor) -> None:
    from PyQt6.QtCore import QEvent, Qt
    from PyQt6.QtGui import QKeyEvent
    from PyQt6.QtWidgets import QApplication

    mods = Qt.KeyboardModifier.ControlModifier
    for kind in (QEvent.Type.ShortcutOverride, QEvent.Type.KeyPress):
        QApplication.sendEvent(
            editor, QKeyEvent(kind, Qt.Key.Key_Z, mods, '', False, 1))


class TestAutoOffDrawDoesNotSave:
    """A draw with Auto off must not write a dirty named file."""

    def test_draw_leaves_the_file(self, window, tmp_path, monkeypatch):
        path = tmp_path / 'plate.kenforma'
        path.write_text(CLEAN, encoding='utf-8')
        window._file_path = path
        window._editor.setText(CLEAN)
        window._dirty = True
        window._update_title()
        window._last_part = object()
        window._auto_run_cb.setChecked(False)
        window._sketch_on_standard('xy')
        before = path.read_bytes()
        mtime = path.stat().st_mtime_ns
        saves = _count_saves(window, monkeypatch)
        window._on_sketch_drawn(SketchStroke('line', (0.01, 0.0), (0.03, 0.02)))
        assert window._editor.text() != CLEAN
        assert path.read_bytes() == before
        assert path.stat().st_mtime_ns == mtime
        assert saves == []
        assert window._dirty is True
        assert window.windowTitle().startswith('plate.kenforma *')


class TestAutoOffUndoDoesNotSave:
    """Ctrl+Z in a sitting sketch must not write when Auto is off."""

    def test_sketch_op_undo_leaves_the_file(self, window, tmp_path, monkeypatch):
        path, drawn = _named_sitting_draw(window, tmp_path, auto=False)
        before = path.read_bytes()
        mtime = path.stat().st_mtime_ns
        saves = _count_saves(window, monkeypatch)
        window._undo()
        assert window._editor.text() != drawn
        assert path.read_bytes() == before
        assert path.stat().st_mtime_ns == mtime
        assert saves == []
        assert window._dirty is True
        assert window.windowTitle().startswith('plate.kenforma *')

    def test_editor_buffer_undo_leaves_the_file(
            self, window, tmp_path, monkeypatch):
        path, drawn = _named_sitting_draw(window, tmp_path, auto=False)
        before = path.read_bytes()
        mtime = path.stat().st_mtime_ns
        saves = _count_saves(window, monkeypatch)
        _editor_buffer_undo(window)
        assert window._editor.text() != drawn
        assert path.read_bytes() == before
        assert path.stat().st_mtime_ns == mtime
        assert saves == []
        assert window._dirty is True
        assert window.windowTitle().startswith('plate.kenforma *')

    def test_edit_menu_undo_and_ctrl_z_leave_the_file(
            self, window, tmp_path, monkeypatch):
        path, drawn = _named_sitting_draw(window, tmp_path, auto=False)
        before = path.read_bytes()
        mtime = path.stat().st_mtime_ns
        window._refresh_undo_redo_actions()
        window._undo_action.trigger()
        assert window._editor.text() != drawn
        assert path.read_bytes() == before
        assert path.stat().st_mtime_ns == mtime
        assert window.windowTitle().startswith('plate.kenforma *')
        window._redo()
        assert window._editor.text() == drawn
        assert path.read_bytes() == before
        _send_ctrl_z(window._editor)
        assert window._editor.text() != drawn
        assert path.read_bytes() == before
        assert path.stat().st_mtime_ns == mtime
        assert window._dirty is True
        assert window.windowTitle().startswith('plate.kenforma *')

    def test_undo_then_redo_leaves_the_file(self, window, tmp_path):
        path, drawn = _named_sitting_draw(window, tmp_path, auto=False)
        before = path.read_bytes()
        mtime = path.stat().st_mtime_ns
        window._undo()
        window._redo()
        assert window._editor.text() == drawn
        assert path.read_bytes() == before
        assert path.stat().st_mtime_ns == mtime
        assert window.windowTitle().startswith('plate.kenforma *')

    def test_f5_after_undo_saves_the_undone_buffer_once(
            self, window, tmp_path, monkeypatch):
        path, drawn = _named_sitting_draw(window, tmp_path, auto=False)
        window._undo()
        undone = window._editor.text()
        assert undone != drawn
        saves = _count_saves(window, monkeypatch)
        window._run_action.trigger()
        assert saves == [False]
        assert path.read_text(encoding='utf-8') == undone
        assert window._editor.text() == undone


class TestAutoOnUndoStillSaves:
    """Auto on is unchanged: the history step still writes."""

    def test_sketch_op_undo_saves(self, window, tmp_path, monkeypatch):
        path, drawn = _named_sitting_draw(window, tmp_path, auto=True)
        after_draw = path.read_bytes()
        saves = _count_saves(window, monkeypatch)
        window._undo()
        undone = window._editor.text()
        assert undone != drawn
        assert saves == [False]
        assert path.read_text(encoding='utf-8') == undone
        assert path.read_bytes() != after_draw

    def test_editor_buffer_undo_saves(self, window, tmp_path, monkeypatch):
        path, drawn = _named_sitting_draw(window, tmp_path, auto=True)
        after_draw = path.read_bytes()
        saves = _count_saves(window, monkeypatch)
        _editor_buffer_undo(window)
        undone = window._editor.text()
        assert undone != drawn
        assert saves == [False]
        assert path.read_text(encoding='utf-8') == undone
        assert path.read_bytes() != after_draw
