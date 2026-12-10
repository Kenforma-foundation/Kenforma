"""
tests/test_ui_hole_emit.py
==========================
Writing ``part.hole`` into the .kenforma source.

The viewport is an editor for the file, so the test of Place hole is
what the file says afterwards. The emit cases are pure Python. The
one-undo pin builds ``KenformaMainWindow`` (no OpenCASCADE) and is
``display``-marked so hardware quick's xvfb step collects it via
``quick_xvfb_files``.
"""

from __future__ import annotations

import ast

import pytest

from kenforma.ui.hole_emit import apply_placement, call_text
from kenforma.ui.hole_place import HolePlacement, normalize_thread_hand, wizard_hit
from kenforma.ui.picking import Refusal
from kenforma.ui.sketch_emit import SourceEdit


PART = '''\
from kenforma.units import mm
from kenforma.part import Part

THICK = 10.0 * mm

part = Part(name='plate')
Boss1 = part.extrude(profile, depth=THICK, name='Boss1')
'''

EMPTY = '''\
from kenforma.part import Part

part = Part(name='bare')
'''


def _place(**kwargs):
    defaults = dict(face='Boss1.top', kind='simple', size='M8', through=True)
    defaults.update(kwargs)
    return HolePlacement(**defaults)


def _edit(source=PART, placement=None):
    placement = placement or _place()
    got = apply_placement(source, placement)
    assert isinstance(got, SourceEdit), got
    ast.parse(got.text)
    return got


class TestTheCallLandsInTheFile:

    def test_it_writes_part_hole_on_the_face(self):
        got = _edit()
        assert 'part.hole(' in got.text
        assert "part.plane_from_face('Boss1.top')" in got.text
        assert "kind='simple'" in got.text
        assert "size='M8'" in got.text
        assert 'through=True' in got.text

    def test_it_sits_after_the_last_feature(self):
        got = _edit()
        assert got.text.index('part.extrude') < got.text.index('part.hole(')

    def test_a_second_hole_follows_the_first(self):
        first = _edit()
        second = _edit(first.text, _place(size='M6', face='Boss1.top'))
        assert second.text.count('part.hole(') == 2
        assert second.text.index("size='M8'") < second.text.index("size='M6'")

    def test_tapped_can_name_a_thread(self):
        got = _edit(placement=_place(kind='tapped', size='M8',
                                    thread='M8x1', through=False, depth=12.0))
        assert "kind='tapped'" in got.text
        assert "thread='M8x1'" in got.text
        assert 'depth=12.0 * mm' in got.text
        assert "hand='right'" in got.text

    def test_tapped_left_writes_hand(self):
        got = _edit(placement=_place(kind='tapped', size='M8',
                                    thread='M8x1', through=False, depth=12.0,
                                    hand='left'))
        assert "hand='left'" in got.text
        assert "hand='right'" not in got.text

    def test_simple_omits_the_right_hand_default(self):
        got = _edit()
        assert 'hand=' not in got.text.split('part.hole(')[1]

    def test_an_inch_file_writes_inch(self):
        source = PART.replace('mm', 'inch')
        got = _edit(source, _place(size='1/4-20'))
        assert '1/4-20' in got.text
        assert '* inch' in got.text.split('part.hole(')[1]

    def test_a_file_with_no_unit_gains_mm(self):
        got = _edit(EMPTY, _place(face='Slab.top'))
        assert 'from kenforma.units import mm' in got.text
        assert "plane_from_face('Slab.top')" in got.text

    def test_call_text_is_the_spelling(self):
        text = call_text('part', _place(), 'mm')
        assert text.startswith('part.hole(')
        assert 'center=(0.0 * mm, 0.0 * mm)' in text

    def test_call_text_writes_left_on_a_tap(self):
        text = call_text('part', _place(kind='tapped', hand='left',
                                       through=False, depth=12.0), 'mm')
        assert "hand='left'" in text
        assert "kind='tapped'" in text

    def test_a_typed_name_on_two_points_is_suffixed(self):
        got = apply_placement(PART, _place(
            name='Mount', points=((1.0, 2.0), (3.0, 4.0))))
        assert isinstance(got, SourceEdit)
        assert "name='Mount'" in got.text
        assert "name='Mount_2'" in got.text
        assert got.text.count("name='Mount'") == 1
        assert got.text.count('part.hole(') == 2

    def test_two_centres_are_two_calls_in_the_file_unit(self):
        got = _edit(placement=_place(
            points=((12.0, 0.0), (0.0, 8.0))))
        assert got.text.count('part.hole(') == 2
        assert 'center=(12.0 * mm, 0.0 * mm)' in got.text
        assert 'center=(0.0 * mm, 8.0 * mm)' in got.text

    def test_coarse_writes_fit_and_the_defaults_omit_it(self):
        coarse = _edit(placement=_place(fit='coarse', standard='ISO'))
        assert "fit='coarse'" in coarse.text
        medium = call_text('part', _place(fit='medium', standard='ISO'), 'mm')
        assert 'fit=' not in medium
        normal = call_text(
            'part', _place(size='1/4-20', fit='normal', standard='ANSI'),
            'inch')
        assert 'fit=' not in normal

    def test_an_edit_of_a_call_with_no_fit_still_omits_it(self):
        from kenforma.ui.feature_edit import HoleEdit, apply_edit, hole_edit_from_source
        source = _edit(placement=_place(name='Clearance')).text
        assert 'fit=' not in source.split('part.hole(')[1]
        current = hole_edit_from_source(source, 'Clearance')
        assert isinstance(current, HoleEdit)
        assert current.fit is None
        got = apply_edit(source, current)
        assert isinstance(got, SourceEdit), got
        assert 'fit=' not in got.text.split('part.hole(')[1]


class TestWizardHit:

    def test_a_face_click_keeps_the_world_point(self):
        from types import SimpleNamespace
        hit = wizard_hit(
            SimpleNamespace(face_identifier='Slab.top', point=(0.01, 0.0, 0.02)),
            frame=object(),
        )
        assert hit.kind == 'face'
        assert hit.face == 'Slab.top'
        assert hit.uv == (0.0, 0.0)
        assert hit.world == (0.01, 0.0, 0.02)

    def test_a_later_emit_does_not_reuse_the_stashed_point(self):
        from types import SimpleNamespace
        stale = SimpleNamespace(
            face='Slab.top', point=(0.01, 0.0, 0.02), edge=None)
        hit = wizard_hit(
            SimpleNamespace(face_identifier='Slab.top', point=None, uv=None),
            last_pick=stale,
            frame=object(),
        )
        assert hit.uv is None
        assert hit.world is None

    def test_an_edge_click_stays_an_edge(self):
        from types import SimpleNamespace
        hit = wizard_hit(
            SimpleNamespace(face_identifier='Slab.top', point=(0.0, 0.0, 0.0)),
            last_pick=SimpleNamespace(
                face='Slab.top', point=(0.0, 0.0, 0.0),
                edge='Slab.top.edge_0'),
            frame=object(),
        )
        assert hit.kind == 'edge'


class TestRefusals:

    def test_no_part(self):
        got = apply_placement('x = 1\n', _place())
        assert isinstance(got, Refusal)
        assert 'no Part' in str(got)

    def test_unparseable(self):
        got = apply_placement('def (\n', _place())
        assert isinstance(got, Refusal)

    def test_empty_face(self):
        got = apply_placement(PART, None)
        assert isinstance(got, Refusal)
        assert 'No face' in str(got)


class TestThreadHand:

    def test_default_is_right(self):
        assert normalize_thread_hand(None) == 'right'
        assert _place().hand == 'right'

    def test_left_handed_alias(self):
        assert normalize_thread_hand(left_handed=True) == 'left'
        assert normalize_thread_hand('lh') == 'left'

    def test_unknown_is_refused(self):
        with pytest.raises(ValueError, match='Unknown thread hand'):
            HolePlacement(face='Slab.top', hand='clockwise')


@pytest.mark.display
@pytest.mark.xdist_group('real_display_focus')
def test_one_undo_restores_the_pre_commit_source():
    """One Hole Wizard commit is one Ctrl+Z.

    ``display`` so hardware quick's xvfb ``-v -rfEs`` step collects
    it (#3088). The file is in ``QUICK_XVFB_EXTRA``; it does
    not construct ``KenformaGLViewport``.
    """
    from ._qt import require_editor_qt
    require_editor_qt(allow_module_level=False)
    from PyQt6.QtCore import Qt
    from PyQt6.QtTest import QTest
    from PyQt6.QtWidgets import QApplication

    from kenforma.ui.mainwindow import KenformaMainWindow
    from ._ui_window import closing

    app = QApplication.instance() or QApplication([])
    assert app is not None
    window = KenformaMainWindow()
    try:
        window.show()
        window._editor.setText(PART)
        window._run_now = lambda: None
        window._write_hole_placement(_place(points=((1.0, 2.0), (3.0, 4.0))))
        assert window._editor.text().count('part.hole(') == 2
        # Hardware-full precondition: inactive window, focusWidget()
        # is None, editor.hasFocus() is False, remembered launch
        # focus is the viewport. Offscreen setFocus() does not
        # reproduce that (#3091 puts the caret back). The key still
        # arrives on the editor (#3088).
        window._editor_is_focused = lambda: False
        window._chrome_is_focused = lambda: False
        window._undo_focus_widget = window._viewport
        app.processEvents()
        QTest.keyClick(
            window._editor, Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier)
        app.processEvents()
        assert app.keyboardModifiers() == Qt.KeyboardModifier.ControlModifier
        assert window._editor.text() == PART
    finally:
        # keyClick(Ctrl+Z) leaves keyboardModifiers() == Ctrl on a
        # process-lifetime app (#4000 FU-3); release it before close,
        # including when the undo assert failed.
        QTest.keyRelease(window._editor, Qt.Key.Key_Control)
        app.processEvents()
        closing(window, destroy=True)
    assert app.keyboardModifiers() == Qt.KeyboardModifier.NoModifier


@pytest.mark.display
def test_fu2_release_current_gl_context_drops_a_current_context():
    """Hardware xvfb collects this file; the pin must not stay in l33-only."""
    from tests.test_ui_l33_harness_pins import (
        test_fu2_release_current_gl_context_drops_a_current_context as pin,
    )
    pin()


@pytest.mark.display
def test_fu2_leftover_context_does_not_break_stub_load_part():
    """Hardware xvfb collects this file; leftover current context pin."""
    from tests.test_ui_l33_harness_pins import (
        test_fu2_leftover_context_does_not_break_stub_load_part as pin,
    )
    pin()


@pytest.mark.display
def test_fu3_ctrl_keyclick_is_released():
    """Hardware xvfb collects this file; not real_display_focus."""
    from tests.test_ui_l33_harness_pins import (
        test_fu3_ctrl_keyclick_is_released as pin,
    )
    pin()

