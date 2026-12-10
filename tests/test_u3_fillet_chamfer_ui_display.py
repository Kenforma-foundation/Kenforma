"""
tests/test_u3_fillet_chamfer_ui_display.py
==========================================
Offscreen checks for the undrawn notice, the status line, and one undo.
"""

from __future__ import annotations

import pytest

from ._qt import require_editor_qt

require_editor_qt()

from PyQt6.QtWidgets import QApplication  # noqa: E402

from kenforma.part import Material, Part  # noqa: E402
from kenforma.ui.feature_tree import FeatureTreePanel  # noqa: E402
from kenforma.ui.mainwindow import KenformaMainWindow  # noqa: E402
from kenforma.ui.rounding_place import RoundingPlacement  # noqa: E402
from kenforma.units import UnitSystem, degree, inch, mm  # noqa: E402
from ._ui_window import closing  # noqa: E402


SENTENCE = 'Not drawn: Side (fillet): lateral_face'


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


@pytest.fixture
def window(qapp):
    win = KenformaMainWindow()
    yield win
    closing(win, destroy=True)


def _side_part():
    part = Part(units=UnitSystem(length=inch, angle=degree),
                name='omit', material=Material.aluminum())

    @part.sketch(part.XY_plane, name='sk')
    def sk_(sk):
        sk.polyline([
            (0 * inch, 0 * inch), (2 * inch, 0 * inch),
            (2 * inch, 2 * inch), (0 * inch, 2 * inch),
        ])
        return sk

    part.extrude(sk_, depth=1.0 * inch, name='Box')
    part.fillet('Box.side_0', radius=2.0 * mm, name='Side')
    return part


def test_the_omit_marker_is_its_own_channel_and_the_status_line_matches(
        qapp, window):
    """The notice is main's undrawn label, and the status line matches it."""
    from kenforma.ui.gl.compiler import GlslSdfCompiler
    from kenforma.ui.gl.viewport import _undrawn_notice_text

    part = _side_part()
    panel = FeatureTreePanel()
    panel.load_part(part)
    panel.set_edit_marks({'Side': 'first'})
    assert panel.edit_mark('Side') == 'first'
    compiler = GlslSdfCompiler()
    compiler.compile(part)
    assert _undrawn_notice_text(compiler.last_undrawn) == SENTENCE
    window._viewport._feature_tree_widget = panel

    class _GL:
        _compiler = compiler

    window._viewport._gl_widget = _GL()
    window._on_feature_selected('Side')
    assert window._statusbar._msg_label.text() == SENTENCE
    window._statusbar.show_message('cleared')
    window._on_feature_hovered('Side')
    assert window._statusbar._msg_label.text() == SENTENCE


def test_place_uses_replace_spans_once_and_undoes_in_one_step(window):
    source = (
        "from kenforma.units import mm\n"
        "from kenforma.part import Part\n"
        "part = Part(name='box')\n"
    )
    window._editor.setText(source)
    calls = []
    real = window._editor.replace_spans

    def wrapped(edits, *, label, source_undo=None):
        calls.append(label)
        return real(edits, label=label, source_undo=source_undo)

    window._editor.replace_spans = wrapped
    window._editor.setText = lambda *_a, **_k: (_ for _ in ()).throw(
        AssertionError('setText'))
    window._run_now = lambda: None
    window._commit_rounding_placement(RoundingPlacement(
        kind='fillet', edge='Box.top.edge_0', magnitude=2.0,
        tangent_chain=True))
    assert calls == ['Placed fillet 2.0 mm on Box.top.edge_0']
    assert 'tangent_chain=True' in window._editor.text()
    window._editor.undo()
    assert 'part.fillet' not in window._editor.text()


def test_auto_on_does_not_call_run_now(window):
    window._editor.setText(
        "from kenforma.units import mm\n"
        "from kenforma.part import Part\n"
        "part = Part(name='box')\n"
    )
    window._auto_run_cb.setChecked(True)
    window._ran = False
    window._run_now = lambda: setattr(window, '_ran', True)
    window._commit_rounding_placement(RoundingPlacement(
        kind='chamfer', edge='Box.top', magnitude=1.0))
    assert window._ran is False
    assert 'part.chamfer' in window._editor.text()
    assert 'tangent_chain' not in window._editor.text()


def test_edit_round_trips_mode_and_one_undo(window, monkeypatch):
    from PyQt6.QtWidgets import QDialog
    source = (
        "from kenforma.units import mm, degree\n"
        "from kenforma.part import Part\n"
        "part = Part(name='plate')\n"
        "part.chamfer('Box.top.edge_0', distance=1.0 * mm, "
        "angle=30.0 * degree, flip=True, name='Lead')\n"
    )
    window._editor.setText(source)
    window._selected_feature_name = 'Lead'
    window._run_now = lambda: None
    calls = []
    real = window._editor.replace_spans

    def wrapped(edits, *, label, source_undo=None):
        calls.append(edits)
        return real(edits, label=label, source_undo=source_undo)

    window._editor.replace_spans = wrapped

    def accept(self):
        assert self._mode.currentText() == 'Distance and angle'
        assert self._second.text() == '30'
        assert self._flip.isChecked() is True
        self._mode.setCurrentIndex(0)
        return QDialog.DialogCode.Accepted

    monkeypatch.setattr(QDialog, 'exec', accept)
    assert window._edit_feature('Lead') is True
    assert len(calls) == 1
    text = window._editor.text()
    assert 'distance=1.0 * mm' in text
    assert 'angle' not in text.split('part.chamfer')[-1]
    assert 'flip' not in text.split('part.chamfer')[-1]
    window._editor.undo()
    assert window._editor.text() == source


def test_an_unchanged_fillet_chain_stays_byte_identical(window, monkeypatch):
    from PyQt6.QtWidgets import QDialog
    source = (
        "from kenforma.units import mm\n"
        "from kenforma.part import Part\n"
        "part = Part(name='plate')\n"
        "part.fillet('Box.top', radius=2.0 * mm, tangent_chain=False, "
        "name='Rim')\n"
    )
    window._editor.setText(source)
    window._selected_feature_name = 'Rim'
    window._run_now = lambda: None

    def keep(self):
        assert self._chain.isChecked() is False
        return QDialog.DialogCode.Accepted

    monkeypatch.setattr(QDialog, 'exec', keep)
    assert window._edit_feature('Rim') is True
    assert window._editor.text() == source

    def change_radius(self):
        assert self._chain.isChecked() is False
        self._radius.setText('3')
        return QDialog.DialogCode.Accepted

    monkeypatch.setattr(QDialog, 'exec', change_radius)
    assert window._edit_feature('Rim') is True
    assert 'tangent_chain=False' in window._editor.text()
    assert 'radius=3.0 * mm' in window._editor.text()
    window._editor.undo()
    assert window._editor.text() == source


def _top_part():
    part = Part(units=UnitSystem(length=inch, angle=degree),
                name='rim', material=Material.aluminum())

    @part.sketch(part.XY_plane, name='sk')
    def sk_(sk):
        sk.polyline([
            (0 * inch, 0 * inch), (2 * inch, 0 * inch),
            (2 * inch, 2 * inch), (0 * inch, 2 * inch),
        ])
        return sk

    part.extrude(sk_, depth=1.0 * inch, name='Box')
    part.fillet('Box.top', radius=2.0 * mm, name='Rim')
    return part


def _fake_gl(compiler, fail_with):
    from PyQt6.QtWidgets import QWidget
    state = {'n': 0}

    class FakeGL(QWidget):
        def __init__(self):
            super().__init__()
            self._compiler = compiler
            self._sdf_glsl = ''

        def load_part(self, loaded, *, keep_camera=False):
            state['n'] += 1
            if state['n'] == 1:
                raise fail_with
            self._sdf_glsl = self._compiler.compile(loaded)

        def isValid(self):
            return True

    return FakeGL()


def test_a_shader_error_does_not_strip_the_rounding(window):
    """A GL failure is not redrawn with the rounding stripped."""
    from kenforma.ui.gl.compiler import GlslSdfCompiler

    compiler = GlslSdfCompiler()
    fake = _fake_gl(compiler, RuntimeError('shader'))
    window._viewport._get_or_create_gl = lambda: fake
    window._viewport.load_part(_top_part())
    assert fake._sdf_glsl == ''
    window._viewport.load_part(_top_part())
    assert 'sdf_round_intersect' in fake._sdf_glsl


def test_a_value_error_does_not_strip_the_rounding(window):
    from kenforma.ui.gl.compiler import GlslSdfCompiler

    compiler = GlslSdfCompiler()
    fake = _fake_gl(compiler, ValueError('shader'))
    window._viewport._get_or_create_gl = lambda: fake
    window._viewport.load_part(_top_part())
    assert fake._sdf_glsl == ''
    window._viewport.load_part(_top_part())
    assert 'sdf_round_intersect' in fake._sdf_glsl


def test_a_feature_build_error_still_leaves_the_host_uncompiled(window):
    from kenforma.export.step import FeatureBuildError
    from kenforma.ui.gl.compiler import GlslSdfCompiler

    compiler = GlslSdfCompiler()
    fake = _fake_gl(compiler, FeatureBuildError('no'))
    window._viewport._get_or_create_gl = lambda: fake
    with pytest.raises(FeatureBuildError):
        window._viewport.load_part(_top_part())
    assert fake._sdf_glsl == ''


def test_features_menu_shares_the_chamfer_action(window):
    assert window._chamfer_action.text()
    found = False
    for action in window.menuBar().actions():
        menu = action.menu()
        if menu is None:
            continue
        if window._chamfer_action in menu.actions():
            found = True
    assert found
