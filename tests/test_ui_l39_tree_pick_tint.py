"""
tests/test_ui_l39_tree_pick_tint.py
===================================
#4241 F1: an assembly-tree pick moves the 3D whole-instance tint.

Before this, a tree click on instance A left the 3D tint on instance B
(the last 3D pick), so the viewport and the tree named two different
parts. Now the tint follows the tree row, a sub-assembly row drops a
stale tint, a feature-tree pick drops the instance tint and names the
feature on the status line (#4246 UXC F1), and the GL widget's
``partSelected`` is blocked while the tint moves (the tree already
shows the row).

Real KenformaMainWindow offscreen with a recording stand-in for the GL
widget (OpenGL is missing on the box, so no pixel pins; the pixels are
the GPU runner's job). Fails on main by assertion. No display marker.
"""

from __future__ import annotations

import os
from types import SimpleNamespace

import pytest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from ._qt import require_editor_qt  # noqa: E402

require_editor_qt()

from PyQt6.QtWidgets import QApplication  # noqa: E402

from kenforma.ui.mainwindow import KenformaMainWindow  # noqa: E402
from kenforma.ui.tree_pick_selection import share_tree_pick  # noqa: E402
from ._ui_window import closing, without_gl  # noqa: E402


class _RecordingGL:
    """The GL calls the window makes, and the tint they leave."""

    def __init__(self, selected: int = -1):
        self.calls: list = []
        self.selected = selected
        self.face = None
        self.blocked = False

    def blockSignals(self, on):  # noqa: N802 - Qt name
        was = self.blocked
        self.blocked = bool(on)
        self.calls.append(('block', bool(on)))
        return was

    def set_highlight_face(self, index, ident=None):
        self.calls.append(('face', index, ident))
        self.selected = 0 if index is None else index
        self.face = ident
        return True

    def clear_highlight_face(self):
        self.calls.append(('clear',))
        self.face = None

    def set_selected_instance(self, idx):
        self.calls.append(('tint', idx, self.blocked))
        self.selected = idx

    def set_selected_instance_count(self, n):
        self.calls.append(('count', n))

    def set_selected_list(self, items):
        self.calls.append(('list', list(items)))

    def set_multi_emphasis(self, on):
        self.calls.append(('multi', on))

    def update(self):
        pass


def _settle(qapp, n: int = 5):
    for _ in range(n):
        qapp.processEvents()


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


@pytest.fixture
def window(qapp, tmp_path, monkeypatch):
    settings_file = tmp_path / 'l39-tree-pick-tint.ini'

    def _settings(self):
        from PyQt6.QtCore import QSettings
        return QSettings(str(settings_file), QSettings.Format.IniFormat)

    monkeypatch.setattr(KenformaMainWindow, '_settings', _settings)
    with without_gl():
        built = KenformaMainWindow()
    built.resize(1400, 900)
    built.show()
    built._refresh_overlay_lines = lambda: None
    built._refresh_sketch_on_plane_actions = lambda: None
    built._render_drawing_preview = lambda *a, **k: None
    viewport = built._viewport
    viewport.load_part = lambda *a, **k: None
    viewport.load_assembly = lambda *a, **k: None
    built._auto_run_cb.setChecked(False)
    _settle(qapp)
    yield built
    closing(built, destroy=True)
    _settle(qapp)


def _assembly(window, selected=-1):
    gl = _RecordingGL(selected)
    window._viewport._gl_widget = gl
    asm = SimpleNamespace(
        instances=[SimpleNamespace(name='A'), SimpleNamespace(name='B')],
        subassemblies=[])
    window._mate_result = SimpleNamespace(assembly=asm)
    return gl, asm


def _tints(gl):
    return [c for c in gl.calls if c[0] == 'tint']


def _status(window):
    return window._statusbar._msg_label.text()


class TestTreePickTint:
    def test_tree_pick_moves_the_tint_off_a_3d_face_pick(self, qapp, window):
        gl, asm = _assembly(window)
        window._select_picked_face('B', 'B.top')
        _settle(qapp)
        assert gl.selected == 1 and gl.face == 'B.top'
        gl.calls.clear()
        window._viewport.instance_selected.emit(asm.instances[0])
        _settle(qapp)
        assert gl.face is None
        assert gl.selected == 0, (
            f'tree picked A but the 3D tint stayed on index {gl.selected}')
        assert _tints(gl) == [('tint', 0, True)]
        assert gl.blocked is False

    def test_tree_pick_moves_a_stale_whole_instance_tint(self, qapp, window):
        gl, asm = _assembly(window, selected=1)
        window._viewport.instance_selected.emit(asm.instances[0])
        _settle(qapp)
        assert gl.selected == 0
        assert gl.calls == [('block', True), ('tint', 0, True),
                            ('block', False)]

    def test_sub_assembly_row_drops_the_stale_tint(self, qapp, window):
        gl, _asm = _assembly(window, selected=1)
        window._viewport.instance_selected.emit(SimpleNamespace(name='Sub'))
        _settle(qapp)
        assert window._selected_instance_name == 'Sub'
        assert gl.selected == -1
        assert _tints(gl) == [('tint', -1, True)]

    def test_feature_tree_pick_drops_the_instance_tint(self, qapp, window):
        gl, asm = _assembly(window)
        window._viewport.instance_selected.emit(asm.instances[1])
        _settle(qapp)
        assert gl.selected == 1
        assert _status(window) == 'Selected: B'
        gl.calls.clear()
        window._viewport.feature_selected.emit('TapA')
        _settle(qapp)
        assert window._selected_feature_name == 'TapA'
        assert gl.selected == -1, (
            f'feature TapA is the selection but instance index '
            f'{gl.selected} is still tinted')
        assert gl.calls == [('block', True), ('tint', -1, True),
                            ('block', False)]
        assert gl.blocked is False
        assert _status(window) == 'Selected: TapA'

    def test_feature_tree_pick_after_a_face_pick(self, qapp, window):
        gl, _asm = _assembly(window)
        window._select_picked_face('B', 'B.top')
        _settle(qapp)
        assert gl.selected == 1 and gl.face == 'B.top'
        gl.calls.clear()
        window._viewport.feature_selected.emit('TapA')
        _settle(qapp)
        assert gl.face is None
        assert gl.selected == -1
        assert _tints(gl) == [('tint', -1, True)]
        assert _status(window) == 'Selected: TapA'

    def test_tree_pick_after_a_feature_pick_tints_again(self, qapp, window):
        gl, asm = _assembly(window, selected=1)
        window._selected_instance_name = 'B'
        window._viewport.feature_selected.emit('TapA')
        _settle(qapp)
        assert gl.selected == -1
        window._viewport.instance_selected.emit(asm.instances[1])
        _settle(qapp)
        assert gl.selected == 1
        assert _status(window) == 'Selected: B'

    def test_bolt_tree_pick_drops_the_instance_tint(self, qapp, window):
        from kenforma.ui.product_thread_bolt import note_tree_pick
        gl, _asm = _assembly(window, selected=1)
        window._selected_instance_name = 'B'
        note_tree_pick(window, 'TapA')
        assert gl.selected == -1
        assert _tints(gl) == [('tint', -1, True)]
        assert _status(window) == 'Selected: TapA'

    def test_lost_row_changes_no_tint(self, qapp, window):
        gl, _asm = _assembly(window, selected=1)
        window._selected_instance_name = ''
        assert share_tree_pick(window, '') is False
        assert gl.calls == [] and gl.selected == 1


def test_bare_host_without_gl_is_a_no_op():
    host = SimpleNamespace(selection=None, _selected_instance_name='A',
                           _gl=lambda: None)
    assert share_tree_pick(host, 'A') is False


def test_bare_host_feature_pick_names_the_feature():
    said = []
    host = SimpleNamespace(
        selection=None, _selected_instance_name='B', _gl=lambda: None,
        _statusbar=SimpleNamespace(show_message=said.append))
    assert share_tree_pick(host, 'TapA') is False
    assert said == ['Selected: TapA']
    assert host._selected_instance_name == ''
    # The window names an assembly-tree row before it calls in.
    host._selected_instance_name = 'B'
    assert share_tree_pick(host, 'B') is False
    assert said == ['Selected: TapA']
