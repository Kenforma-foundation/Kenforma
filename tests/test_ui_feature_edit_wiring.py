"""
tests/test_ui_feature_edit_wiring.py
====================================
Open → edit → write-back for a hole, extrude, fillet, revolve,
chamfer, loft, draft, shell, sweep, mirror, or pattern, wired
to the window. Display tier.

The dialog is stubbed: this file checks that choosing Edit Feature
rewrites the existing ``part.hole`` / ``part.extrude`` /
``part.fillet`` / ``part.revolve`` / ``part.chamfer`` /
``part.loft`` / ``part.draft`` / ``part.shell`` / ``part.sweep``
/ ``part.mirror`` / ``part.pattern_linear`` /
``part.pattern_circular`` in the editor and asks for a re-run,
and that cancel writes nothing.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from ._qt import require_editor_qt

require_editor_qt()

from PyQt6.QtCore import QSettings  # noqa: E402
from PyQt6.QtWidgets import QApplication  # noqa: E402

from kenforma.ui.feature_edit import (
    ChamferEdit, DraftEdit, ExtrudeEdit, FilletEdit, HoleEdit,
    LoftEdit, MirrorEdit, PatternCircularEdit, PatternLinearEdit,
    RevolveEdit, ShellEdit, SweepEdit,
)
from kenforma.ui.mainwindow import KenformaMainWindow
from ._ui_window import closing, remember_built_gl_widget, reset_main_window

pytestmark = pytest.mark.display


NAMED = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plate')
part.hole(
    plane=part.plane_from_face('Slab.top'),
    center=(20.0 * mm, 20.0 * mm),
    kind='simple',
    size='M8',
    through=True,
    name='Clearance',
)
'''


class FakeFeature:
    def __init__(self, name='Clearance', kind='cut_extrude', **params):
        self.name = name
        self.kind = kind
        self.params = dict(
            hole_kind='simple', hole_size='M8', hole_through=True)
        self.params.update(params)


NAMED_EXTRUDE = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plate')
part.extrude(profile, depth=12.0 * mm, name='Boss1')
'''


class FakeExtrude:
    def __init__(self, name='Boss1', kind='extrude', **params):
        self.name = name
        self.kind = kind
        self.params = dict(depth_si=0.012)
        self.params.update(params)


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


@pytest.fixture(scope='module')
def shared_window(qapp, tmp_path_factory):
    settings_file = tmp_path_factory.mktemp('kf') / 'kenforma.ini'
    store = QSettings(str(settings_file), QSettings.Format.IniFormat)
    patch = pytest.MonkeyPatch()
    patch.setattr(KenformaMainWindow, '_settings', lambda self: store)
    win = KenformaMainWindow()
    remember_built_gl_widget(win)
    yield win
    closing(win, destroy=True)
    patch.undo()


@pytest.fixture
def window(shared_window):
    reset_main_window(shared_window)
    yield shared_window


def _load_hole(window):
    window._editor.setText(NAMED)
    window._last_part = SimpleNamespace(
        features=[FakeFeature()],
        active_features=[FakeFeature()],
    )
    window._selected_feature_name = 'Clearance'
    window._run_now = lambda: setattr(window, '_reran', True)
    window._reran = False


class TestOpenEditWriteBack:

    def test_the_menu_rewrites_the_existing_hole(self, window):
        _load_hole(window)
        window._ask_hole_edit = lambda edit, unit='mm': HoleEdit(
            name=edit.name, kind='simple', size='M6', through=True,
            hand=edit.hand, face=edit.face)
        window._edit_selected_feature()
        text = window._editor.text()
        assert "size='M6'" in text
        assert "size='M8'" not in text
        assert "name='Clearance'" in text
        assert "plane_from_face('Slab.top')" in text
        assert window._reran is True
        assert 'Edited Clearance' in window._statusbar._msg_label.text()

    def test_a_tree_signal_uses_the_same_path(self, window):
        _load_hole(window)
        window._ask_hole_edit = lambda edit, unit='mm': HoleEdit(
            name=edit.name, kind='countersink', size='M8', through=True,
            hand=edit.hand, face=edit.face)
        window._on_feature_edit_requested('Clearance')
        assert "kind='countersink'" in window._editor.text()
        assert window._reran is True

    def test_a_tapped_left_writes_hand(self, window):
        _load_hole(window)
        window._ask_hole_edit = lambda edit, unit='mm': HoleEdit(
            name=edit.name, kind='tapped', size='M8', through=False,
            depth=12.0, hand='left', face=edit.face)
        window._edit_selected_feature()
        text = window._editor.text()
        assert "kind='tapped'" in text
        assert "hand='left'" in text
        assert window._reran is True

    def test_cancel_writes_nothing(self, window):
        _load_hole(window)
        window._ask_hole_edit = lambda edit, unit='mm': None
        window._edit_selected_feature()
        assert window._editor.text() == NAMED
        assert window._reran is False

    def test_a_boolean_says_so(self, window):
        window._editor.setText(NAMED)
        fuse = FakeFeature('Join1', kind='fuse', hole_kind=None)
        fuse.params = {}
        window._last_part = SimpleNamespace(
            features=[fuse],
            active_features=[fuse],
        )
        window._selected_feature_name = 'Join1'
        window._run_now = lambda: setattr(window, '_reran', True)
        window._reran = False
        window._edit_selected_feature()
        assert 'no edit dialog' in window._statusbar._msg_label.text()
        assert window._editor.text() == NAMED
        assert window._reran is False


def _load_extrude(window):
    window._editor.setText(NAMED_EXTRUDE)
    window._last_part = SimpleNamespace(
        features=[FakeExtrude()],
        active_features=[FakeExtrude()],
    )
    window._selected_feature_name = 'Boss1'
    window._run_now = lambda: setattr(window, '_reran', True)
    window._reran = False


class TestOpenEditExtrudeWriteBack:

    def test_the_menu_rewrites_the_existing_depth(self, window):
        _load_extrude(window)
        window._ask_extrude_edit = lambda edit, unit='mm': ExtrudeEdit(
            name=edit.name, depth=20.0, call_kind='extrude')
        window._edit_selected_feature()
        text = window._editor.text()
        assert 'depth=20.0 * mm' in text
        assert 'depth=12.0 * mm' not in text
        assert "name='Boss1'" in text
        assert window._reran is True
        assert 'Edited Boss1' in window._statusbar._msg_label.text()

    def test_a_tree_signal_uses_the_same_path(self, window):
        _load_extrude(window)
        window._ask_extrude_edit = lambda edit, unit='mm': ExtrudeEdit(
            name=edit.name, depth=6.0, call_kind='extrude')
        window._on_feature_edit_requested('Boss1')
        assert 'depth=6.0 * mm' in window._editor.text()
        assert window._reran is True

    def test_cancel_writes_nothing(self, window):
        _load_extrude(window)
        window._ask_extrude_edit = lambda edit, unit='mm': None
        window._edit_selected_feature()
        assert window._editor.text() == NAMED_EXTRUDE
        assert window._reran is False

    def test_no_selection_says_so(self, window):
        window._selected_feature_name = ''
        window._last_part = None
        window._edit_selected_feature()
        assert 'feature tree' in window._statusbar._msg_label.text()


NAMED_FILLET = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plate')
part.fillet('Boss1.top', radius=2.0 * mm, name='Round1')
'''


class FakeFillet:
    def __init__(self, name='Round1', kind='fillet', **params):
        self.name = name
        self.kind = kind
        self.params = dict(radius_si=0.002)
        self.params.update(params)


NAMED_REVOLVE = '''\
from kenforma.units import mm, degree
from kenforma.part import Part

part = Part(name='hub')
part.revolve(hub_profile, axis=part.axis.Z, angle=360 * degree, name='Hub')
'''


class FakeRevolve:
    def __init__(self, name='Hub', kind='revolve', **params):
        self.name = name
        self.kind = kind
        self.params = dict(angle_deg=360.0)
        self.params.update(params)


def _load_fillet(window):
    window._editor.setText(NAMED_FILLET)
    window._last_part = SimpleNamespace(
        features=[FakeFillet()],
        active_features=[FakeFillet()],
    )
    window._selected_feature_name = 'Round1'
    window._run_now = lambda: setattr(window, '_reran', True)
    window._reran = False


def _load_revolve(window):
    window._editor.setText(NAMED_REVOLVE)
    window._last_part = SimpleNamespace(
        features=[FakeRevolve()],
        active_features=[FakeRevolve()],
    )
    window._selected_feature_name = 'Hub'
    window._run_now = lambda: setattr(window, '_reran', True)
    window._reran = False


class TestOpenEditFilletWriteBack:

    def test_the_menu_rewrites_the_existing_radius(self, window):
        _load_fillet(window)
        window._ask_fillet_edit = lambda edit, unit='mm': FilletEdit(
            name=edit.name, radius=4.0)
        window._edit_selected_feature()
        text = window._editor.text()
        assert 'radius=4.0 * mm' in text
        assert 'radius=2.0 * mm' not in text
        assert "name='Round1'" in text
        assert window._reran is True
        assert 'Edited Round1' in window._statusbar._msg_label.text()

    def test_the_dialog_is_fed_the_face(self, window):
        """Chrome: the form names the edges the radius applies to."""
        _load_fillet(window)
        seen = {}

        def ask(edit, unit='mm'):
            seen['selector'] = edit.selector
            return FilletEdit(name=edit.name, radius=4.0,
                              selector=edit.selector)

        window._ask_fillet_edit = ask
        window._edit_selected_feature()
        assert seen['selector'] == ('Boss1.top',)
        assert "part.fillet('Boss1.top'" in window._editor.text()

    def test_a_tree_signal_uses_the_same_path(self, window):
        _load_fillet(window)
        window._ask_fillet_edit = lambda edit, unit='mm': FilletEdit(
            name=edit.name, radius=1.0)
        window._on_feature_edit_requested('Round1')
        assert 'radius=1.0 * mm' in window._editor.text()
        assert window._reran is True

    def test_cancel_writes_nothing(self, window):
        _load_fillet(window)
        window._ask_fillet_edit = lambda edit, unit='mm': None
        window._edit_selected_feature()
        assert window._editor.text() == NAMED_FILLET
        assert window._reran is False

    def test_editing_a_fillet_shows_no_rib_notice(self, window):
        from kenforma.part.rib import VIEWPORT_PREVIEW_UNAVAILABLE

        _load_fillet(window)
        window._ask_fillet_edit = lambda edit, unit='mm': FilletEdit(
            name=edit.name, radius=4.0)
        window._edit_selected_feature()
        shown = window._statusbar._msg_label.text()
        assert VIEWPORT_PREVIEW_UNAVAILABLE not in shown
        assert 'Edited Round1' in shown


class TestOpenEditRevolveWriteBack:

    def test_the_menu_rewrites_the_existing_angle(self, window):
        _load_revolve(window)
        window._ask_revolve_edit = lambda edit, unit='degree': RevolveEdit(
            name=edit.name, angle=180.0, call_kind='revolve',
            angle_unit='degree')
        window._edit_selected_feature()
        text = window._editor.text()
        assert 'angle=180.0 * degree' in text
        assert 'angle=360 * degree' not in text
        assert "name='Hub'" in text
        assert window._reran is True
        assert 'Edited Hub' in window._statusbar._msg_label.text()

    def test_the_dialog_is_fed_the_sketch_and_axis(self, window):
        """Chrome: the form names the profile the angle applies to."""
        _load_revolve(window)
        seen = {}

        def ask(edit, unit='degree'):
            seen['sketch'] = edit.sketch
            seen['axis'] = edit.axis
            return RevolveEdit(
                name=edit.name, angle=180.0, call_kind='revolve',
                angle_unit='degree', sketch=edit.sketch, axis=edit.axis)

        window._ask_revolve_edit = ask
        window._edit_selected_feature()
        assert seen['sketch'] == 'hub_profile'
        assert seen['axis'] == 'part.axis.Z'
        assert 'part.revolve(hub_profile, axis=part.axis.Z' in window._editor.text()

    def test_a_tree_signal_uses_the_same_path(self, window):
        _load_revolve(window)
        window._ask_revolve_edit = lambda edit, unit='degree': RevolveEdit(
            name=edit.name, angle=90.0, call_kind='revolve',
            angle_unit='degree')
        window._on_feature_edit_requested('Hub')
        assert 'angle=90.0 * degree' in window._editor.text()
        assert window._reran is True

    def test_cancel_writes_nothing(self, window):
        _load_revolve(window)
        window._ask_revolve_edit = lambda edit, unit='degree': None
        window._edit_selected_feature()
        assert window._editor.text() == NAMED_REVOLVE
        assert window._reran is False


NAMED_CHAMFER = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plate')
part.chamfer('Boss1.top', distance=1.0 * mm, name='Break1')
'''


class FakeChamfer:
    def __init__(self, name='Break1', kind='chamfer', **params):
        self.name = name
        self.kind = kind
        self.params = dict(distance_si=0.001)
        self.params.update(params)


def _load_chamfer(window):
    window._editor.setText(NAMED_CHAMFER)
    window._last_part = SimpleNamespace(
        features=[FakeChamfer()],
        active_features=[FakeChamfer()],
    )
    window._selected_feature_name = 'Break1'
    window._run_now = lambda: setattr(window, '_reran', True)
    window._reran = False


class TestOpenEditChamferWriteBack:

    def test_the_menu_rewrites_the_existing_distance(self, window):
        _load_chamfer(window)
        window._ask_chamfer_edit = lambda edit, unit='mm': ChamferEdit(
            name=edit.name, distance=2.0)
        window._edit_selected_feature()
        text = window._editor.text()
        assert 'distance=2.0 * mm' in text
        assert 'distance=1.0 * mm' not in text
        assert "name='Break1'" in text
        assert window._reran is True
        assert 'Edited Break1' in window._statusbar._msg_label.text()

    def test_the_dialog_is_fed_the_face(self, window):
        _load_chamfer(window)
        seen = {}

        def ask(edit, unit='mm'):
            seen['selector'] = edit.selector
            return ChamferEdit(name=edit.name, distance=2.0,
                               selector=edit.selector)

        window._ask_chamfer_edit = ask
        window._edit_selected_feature()
        assert seen['selector'] == ('Boss1.top',)
        assert "part.chamfer('Boss1.top'" in window._editor.text()

    def test_a_tree_signal_uses_the_same_path(self, window):
        _load_chamfer(window)
        window._ask_chamfer_edit = lambda edit, unit='mm': ChamferEdit(
            name=edit.name, distance=0.5)
        window._on_feature_edit_requested('Break1')
        assert 'distance=0.5 * mm' in window._editor.text()
        assert window._reran is True

    def test_cancel_writes_nothing(self, window):
        _load_chamfer(window)
        window._ask_chamfer_edit = lambda edit, unit='mm': None
        window._edit_selected_feature()
        assert window._editor.text() == NAMED_CHAMFER
        assert window._reran is False


NAMED_LOFT = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='duct')
part.loft(inlet, outlet)
'''


class FakeLoft:
    def __init__(self, name='Loft1', kind='loft', **params):
        self.name = name
        self.kind = kind
        self.params = dict(sketches=['inlet', 'outlet'])
        self.params.update(params)


NAMED_DRAFT = '''\
from kenforma.units import mm, degree
from kenforma.part import Part

part = Part(name='plate')
part.draft('Boss.side_0', 5.0 * degree, name='Taper')
'''


class FakeDraft:
    def __init__(self, name='Taper', kind='draft', **params):
        self.name = name
        self.kind = kind
        self.params = dict(
            angle_si=0.08726646259971647,
            faces=['Boss.side_0'],
            direction='+Z',
        )
        self.params.update(params)


def _load_loft(window):
    window._editor.setText(NAMED_LOFT)
    window._last_part = SimpleNamespace(
        features=[FakeLoft()],
        active_features=[FakeLoft()],
    )
    window._selected_feature_name = 'Loft1'
    window._run_now = lambda: setattr(window, '_reran', True)
    window._reran = False


def _load_draft(window):
    window._editor.setText(NAMED_DRAFT)
    window._last_part = SimpleNamespace(
        features=[FakeDraft()],
        active_features=[FakeDraft()],
    )
    window._selected_feature_name = 'Taper'
    window._run_now = lambda: setattr(window, '_reran', True)
    window._reran = False


class TestOpenEditLoftWriteBack:

    def test_the_menu_pins_name_on_the_existing_loft(self, window):
        _load_loft(window)
        window._ask_loft_edit = lambda edit, unit='mm': LoftEdit(
            name=edit.name, sketches=edit.sketches)
        window._edit_selected_feature()
        text = window._editor.text()
        assert "name='Loft1'" in text
        assert 'part.loft(inlet, outlet' in text
        assert window._reran is True
        assert 'Edited Loft1' in window._statusbar._msg_label.text()

    def test_a_tree_signal_uses_the_same_path(self, window):
        _load_loft(window)
        window._ask_loft_edit = lambda edit, unit='mm': LoftEdit(
            name=edit.name)
        window._on_feature_edit_requested('Loft1')
        assert "name='Loft1'" in window._editor.text()
        assert window._reran is True

    def test_the_dialog_is_fed_the_sections(self, window):
        """Chrome: the form names the profiles the confirm leaves put."""
        _load_loft(window)
        seen = {}

        def ask(edit, unit='mm'):
            seen['sketches'] = edit.sketches
            seen['guides'] = edit.guides
            return LoftEdit(
                name=edit.name, sketches=edit.sketches, guides=edit.guides)

        window._ask_loft_edit = ask
        window._edit_selected_feature()
        assert seen['sketches'] == ('inlet', 'outlet')
        assert seen['guides'] == ()
        assert 'part.loft(inlet, outlet' in window._editor.text()

    def test_cancel_writes_nothing(self, window):
        _load_loft(window)
        window._ask_loft_edit = lambda edit, unit='mm': None
        window._edit_selected_feature()
        assert window._editor.text() == NAMED_LOFT
        assert window._reran is False


class TestOpenEditDraftWriteBack:

    def test_the_menu_rewrites_the_existing_angle(self, window):
        _load_draft(window)
        window._ask_draft_edit = lambda edit, unit='degree': DraftEdit(
            name=edit.name, angle=2.0, angle_unit='degree')
        window._edit_selected_feature()
        text = window._editor.text()
        assert '2.0 * degree' in text
        assert '5.0 * degree' not in text
        assert "name='Taper'" in text
        assert window._reran is True
        assert 'Edited Taper' in window._statusbar._msg_label.text()

    def test_a_tree_signal_uses_the_same_path(self, window):
        _load_draft(window)
        window._ask_draft_edit = lambda edit, unit='degree': DraftEdit(
            name=edit.name, angle=3.0, angle_unit='degree')
        window._on_feature_edit_requested('Taper')
        assert '3.0 * degree' in window._editor.text()
        assert window._reran is True

    def test_the_dialog_is_fed_the_faces(self, window):
        """Chrome: the form names the faces the angle applies to."""
        _load_draft(window)
        seen = {}

        def ask(edit, unit='degree'):
            seen['faces'] = edit.faces
            seen['direction'] = edit.direction
            seen['neutral'] = edit.neutral
            return DraftEdit(
                name=edit.name, angle=2.0, angle_unit='degree',
                faces=edit.faces, direction=edit.direction,
                neutral=edit.neutral)

        window._ask_draft_edit = ask
        window._edit_selected_feature()
        assert seen['faces'] == ('Boss.side_0',)
        assert seen['direction'] == '+Z'
        assert seen['neutral'] == ''
        assert "part.draft('Boss.side_0'" in window._editor.text()

    def test_cancel_writes_nothing(self, window):
        _load_draft(window)
        window._ask_draft_edit = lambda edit, unit='degree': None
        window._edit_selected_feature()
        assert window._editor.text() == NAMED_DRAFT
        assert window._reran is False


NAMED_SHELL = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plate')
part.shell(2.0 * mm, openings='Box.top', name='Skin')
'''


class FakeShell:
    def __init__(self, name='Skin', kind='shell', **params):
        self.name = name
        self.kind = kind
        self.params = dict(thickness_si=0.002, openings=['Box.top'])
        self.params.update(params)


def _load_shell(window):
    window._editor.setText(NAMED_SHELL)
    window._last_part = SimpleNamespace(
        features=[FakeShell()],
        active_features=[FakeShell()],
    )
    window._selected_feature_name = 'Skin'
    window._run_now = lambda: setattr(window, '_reran', True)
    window._reran = False


class TestOpenEditShellWriteBack:

    def test_the_menu_rewrites_the_existing_thickness(self, window):
        _load_shell(window)
        window._ask_shell_edit = lambda edit, unit='mm': ShellEdit(
            name=edit.name, thickness=4.0, openings=edit.openings,
            face_thickness=edit.face_thickness)
        window._edit_selected_feature()
        text = window._editor.text()
        assert '4.0 * mm' in text
        assert '2.0 * mm' not in text
        assert "name='Skin'" in text
        assert "openings='Box.top'" in text
        assert window._reran is True
        assert 'Edited Skin' in window._statusbar._msg_label.text()

    def test_a_tree_signal_uses_the_same_path(self, window):
        _load_shell(window)
        window._ask_shell_edit = lambda edit, unit='mm': ShellEdit(
            name=edit.name, thickness=1.0, openings=edit.openings,
            face_thickness=edit.face_thickness)
        window._on_feature_edit_requested('Skin')
        assert '1.0 * mm' in window._editor.text()
        assert window._reran is True

    def test_the_dialog_is_fed_the_openings(self, window):
        """Chrome: the form names the faces the thickness applies to."""
        _load_shell(window)
        seen = {}

        def ask(edit, unit='mm'):
            seen['openings'] = edit.openings
            seen['writable'] = edit.openings_writable
            seen['face_thickness'] = edit.face_thickness
            return ShellEdit(
                name=edit.name, thickness=4.0, openings=edit.openings,
                openings_writable=edit.openings_writable,
                face_thickness=edit.face_thickness,
                face_thickness_writable=edit.face_thickness_writable)

        window._ask_shell_edit = ask
        window._edit_selected_feature()
        assert seen['openings'] == ('Box.top',)
        assert seen['writable'] is True
        assert seen['face_thickness'] == ()
        assert "openings='Box.top'" in window._editor.text()

    def test_cancel_writes_nothing(self, window):
        _load_shell(window)
        window._ask_shell_edit = lambda edit, unit='mm': None
        window._edit_selected_feature()
        assert window._editor.text() == NAMED_SHELL
        assert window._reran is False


NAMED_SWEEP = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='pipe')
part.sweep(large_end, small_end, length=12.0 * mm, name='Reducer')
'''


class FakeSweep:
    def __init__(self, name='Reducer', kind='sweep', **params):
        self.name = name
        self.kind = kind
        self.params = dict(
            length_si=0.012,
            sketch_start='large_end',
            sketch_end='small_end',
        )
        self.params.update(params)


def _load_sweep(window):
    window._editor.setText(NAMED_SWEEP)
    window._last_part = SimpleNamespace(
        features=[FakeSweep()],
        active_features=[FakeSweep()],
    )
    window._selected_feature_name = 'Reducer'
    window._run_now = lambda: setattr(window, '_reran', True)
    window._reran = False


class TestOpenEditSweepWriteBack:

    def test_the_menu_rewrites_the_existing_length(self, window):
        _load_sweep(window)
        window._ask_sweep_edit = lambda edit, unit='mm', sketches=(): SweepEdit(
            name=edit.name, length=20.0, call_kind='sweep')
        window._edit_selected_feature()
        text = window._editor.text()
        assert 'length=20.0 * mm' in text
        assert 'length=12.0 * mm' not in text
        assert "name='Reducer'" in text
        assert window._reran is True
        assert 'Edited Reducer' in window._statusbar._msg_label.text()

    def test_the_dialog_is_fed_the_sections(self, window):
        """Chrome: the form names the profiles the length applies to."""
        _load_sweep(window)
        seen = {}

        def ask(edit, unit='mm', sketches=()):
            seen['start'] = edit.sketch_start
            seen['end'] = edit.sketch_end
            seen['spine'] = edit.spine
            return SweepEdit(
                name=edit.name, length=20.0, call_kind='sweep',
                sketch_start=edit.sketch_start, sketch_end=edit.sketch_end,
                spine=edit.spine)

        window._ask_sweep_edit = ask
        window._edit_selected_feature()
        assert seen['start'] == 'large_end'
        assert seen['end'] == 'small_end'
        assert seen['spine'] == ''
        assert 'part.sweep(large_end, small_end' in window._editor.text()

    def test_a_tree_signal_uses_the_same_path(self, window):
        _load_sweep(window)
        window._ask_sweep_edit = lambda edit, unit='mm', sketches=(): SweepEdit(
            name=edit.name, length=6.0, call_kind='sweep')
        window._on_feature_edit_requested('Reducer')
        assert 'length=6.0 * mm' in window._editor.text()
        assert window._reran is True

    def test_cancel_writes_nothing(self, window):
        _load_sweep(window)
        window._ask_sweep_edit = lambda edit, unit='mm', sketches=(): None
        window._edit_selected_feature()
        assert window._editor.text() == NAMED_SWEEP
        assert window._reran is False

    def test_edit_feature_opens_a_helix_sweep(self, window):
        helix_src = (
            "from kenforma.units import mm\n"
            "from kenforma.part import Part\n"
            "\n"
            "part = Part(name='coil')\n"
            "Helix = part.helix(radius=20.0 * mm, pitch=15.0 * mm, "
            "turns=2, hand='right', name='Helix')\n"
            "part.sweep(profile, path_feature=Helix, name='Coil')\n"
        )
        helix = SimpleNamespace(
            name='Helix', kind='helix',
            params=dict(radius_si=0.020, pitch_si=0.015, turns=2.0,
                        hand='right'),
        )
        sweep = FakeSweep(
            name='Coil', path_feature='Helix', sketch_start='profile')
        sweep._part_features = (helix, sweep)
        window._editor.setText(helix_src)
        window._last_part = SimpleNamespace(
            features=[helix, sweep], active_features=[helix, sweep])
        window._selected_feature_name = 'Coil'
        window._run_now = lambda: setattr(window, '_reran', True)
        window._reran = False
        seen = {}

        def ask(edit, unit='mm', sketches=()):
            seen['kind'] = edit.path_kind
            seen['radius'] = edit.helix_radius
            seen['pitch'] = edit.helix_pitch
            seen['turns'] = edit.helix_turns
            seen['hand'] = edit.helix_hand
            return None

        window._ask_sweep_edit = ask
        window._edit_selected_feature()
        assert seen['kind'] == 'helix'
        assert seen['radius'] == pytest.approx(20.0)
        assert seen['pitch'] == pytest.approx(15.0)
        assert seen['turns'] == pytest.approx(2.0)
        assert seen['hand'] == 'right'

    def test_edit_feature_opens_a_polyline_sweep(self, window):
        poly_src = (
            "from kenforma.units import mm\n"
            "from kenforma.part import Part\n"
            "\n"
            "part = Part(name='rail')\n"
            "Path = part.polyline_path(["
            "(0.0 * mm, 0.0 * mm, 0.0 * mm), "
            "(40.0 * mm, 0.0 * mm, 15.0 * mm)"
            "], name='Path')\n"
            "part.sweep(profile, path_feature=Path, name='Rail')\n"
        )
        path = SimpleNamespace(
            name='Path', kind='polyline_path',
            params=dict(points_si=((0.0, 0.0, 0.0), (0.040, 0.0, 0.015))),
        )
        sweep = FakeSweep(
            name='Rail', path_feature='Path', sketch_start='profile')
        sweep._part_features = (path, sweep)
        window._editor.setText(poly_src)
        window._last_part = SimpleNamespace(
            features=[path, sweep], active_features=[path, sweep])
        window._selected_feature_name = 'Rail'
        window._run_now = lambda: setattr(window, '_reran', True)
        window._reran = False
        seen = {}

        def ask(edit, unit='mm', sketches=()):
            seen['kind'] = edit.path_kind
            seen['points'] = edit.polyline_points
            return None

        window._ask_sweep_edit = ask
        window._edit_selected_feature()
        assert seen['kind'] == 'polyline'
        assert seen['points'][0] == pytest.approx((0.0, 0.0, 0.0))
        assert seen['points'][1] == pytest.approx((40.0, 0.0, 15.0))


NAMED_MIRROR = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plate')
part.mirror(Boss1, plane=part.YZ_plane)
'''


class FakeMirror:
    def __init__(self, name='Mir1', kind='mirror', **params):
        self.name = name
        self.kind = kind
        self.params = dict(feature='Boss1', plane='part.YZ_plane')
        self.params.update(params)


def _load_mirror(window):
    window._editor.setText(NAMED_MIRROR)
    window._last_part = SimpleNamespace(
        features=[FakeMirror()],
        active_features=[FakeMirror()],
    )
    window._selected_feature_name = 'Mir1'
    window._run_now = lambda: setattr(window, '_reran', True)
    window._reran = False


class TestOpenEditMirrorWriteBack:

    def test_the_menu_pins_name_on_the_existing_mirror(self, window):
        _load_mirror(window)
        window._ask_mirror_edit = lambda edit, unit='mm': MirrorEdit(
            name=edit.name, feature=edit.feature, plane=edit.plane)
        window._edit_selected_feature()
        text = window._editor.text()
        assert "name='Mir1'" in text
        assert 'part.mirror(Boss1' in text
        assert window._reran is True
        assert 'Edited Mir1' in window._statusbar._msg_label.text()

    def test_the_dialog_is_fed_the_seed(self, window):
        """Chrome: the form names the seed the confirm leaves put."""
        _load_mirror(window)
        seen = {}

        def ask(edit, unit='mm'):
            seen['feature'] = edit.feature
            seen['plane'] = edit.plane
            return MirrorEdit(
                name=edit.name, feature=edit.feature, plane=edit.plane)

        window._ask_mirror_edit = ask
        window._edit_selected_feature()
        assert seen['feature'] == 'Boss1'
        assert seen['plane'] == 'part.YZ_plane'
        assert 'part.mirror(Boss1' in window._editor.text()

    def test_a_tree_signal_uses_the_same_path(self, window):
        _load_mirror(window)
        window._ask_mirror_edit = lambda edit, unit='mm': MirrorEdit(
            name=edit.name)
        window._on_feature_edit_requested('Mir1')
        assert "name='Mir1'" in window._editor.text()
        assert window._reran is True

    def test_cancel_writes_nothing(self, window):
        _load_mirror(window)
        window._ask_mirror_edit = lambda edit, unit='mm': None
        window._edit_selected_feature()
        assert window._editor.text() == NAMED_MIRROR
        assert window._reran is False


NAMED_LINEAR = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plate')
part.pattern_linear(Cut1, direction='+X', spacing=20.0 * mm, count=4,
                    name='HolePattern')
'''


class FakeLinear:
    def __init__(self, name='HolePattern', kind='pattern_linear', **params):
        self.name = name
        self.kind = kind
        self.params = dict(
            feature='Cut1', direction='+X', spacing_si=0.020, count=4)
        self.params.update(params)


def _load_linear(window):
    window._editor.setText(NAMED_LINEAR)
    window._last_part = SimpleNamespace(
        features=[FakeLinear()],
        active_features=[FakeLinear()],
    )
    window._selected_feature_name = 'HolePattern'
    window._run_now = lambda: setattr(window, '_reran', True)
    window._reran = False


class TestOpenEditLinearWriteBack:

    def test_the_menu_rewrites_the_existing_spacing(self, window):
        _load_linear(window)
        window._ask_pattern_linear_edit = lambda edit, unit='mm': (
            PatternLinearEdit(name=edit.name, spacing=12.0))
        window._edit_selected_feature()
        text = window._editor.text()
        assert 'spacing=12.0 * mm' in text
        assert 'spacing=20.0 * mm' not in text
        assert "name='HolePattern'" in text
        assert window._reran is True
        assert 'Edited HolePattern' in window._statusbar._msg_label.text()

    def test_the_dialog_is_fed_the_seed(self, window):
        """Chrome: the form names the seed the spacing applies to."""
        _load_linear(window)
        seen = {}

        def ask(edit, unit='mm'):
            seen['feature'] = edit.feature
            seen['direction'] = edit.direction
            seen['count'] = edit.count
            return PatternLinearEdit(
                name=edit.name, spacing=12.0, feature=edit.feature,
                direction=edit.direction, count=edit.count)

        window._ask_pattern_linear_edit = ask
        window._edit_selected_feature()
        assert seen['feature'] == 'Cut1'
        assert seen['direction'] == '+X'
        assert seen['count'] == 4
        assert 'part.pattern_linear(Cut1' in window._editor.text()

    def test_a_tree_signal_uses_the_same_path(self, window):
        _load_linear(window)
        window._ask_pattern_linear_edit = lambda edit, unit='mm': (
            PatternLinearEdit(name=edit.name, spacing=8.0))
        window._on_feature_edit_requested('HolePattern')
        assert 'spacing=8.0 * mm' in window._editor.text()
        assert window._reran is True

    def test_cancel_writes_nothing(self, window):
        _load_linear(window)
        window._ask_pattern_linear_edit = lambda edit, unit='mm': None
        window._edit_selected_feature()
        assert window._editor.text() == NAMED_LINEAR
        assert window._reran is False


NAMED_CIRCULAR = '''\
from kenforma.units import mm, degree
from kenforma.part import Part

part = Part(name='flange')
part.pattern_circular(BoltCut, axis=part.axis.Z, count=6,
                      angle=360.0 * degree, name='BoltPattern')
'''


class FakeCircular:
    def __init__(self, name='BoltPattern', kind='pattern_circular', **params):
        self.name = name
        self.kind = kind
        self.params = dict(
            feature='BoltCut', axis='Z', count=6, angle_rad=6.283185)
        self.params.update(params)


def _load_circular(window):
    window._editor.setText(NAMED_CIRCULAR)
    window._last_part = SimpleNamespace(
        features=[FakeCircular()],
        active_features=[FakeCircular()],
    )
    window._selected_feature_name = 'BoltPattern'
    window._run_now = lambda: setattr(window, '_reran', True)
    window._reran = False


class TestOpenEditCircularWriteBack:

    def test_the_menu_rewrites_the_existing_count(self, window):
        _load_circular(window)
        window._ask_pattern_circular_edit = lambda edit, unit='degree': (
            PatternCircularEdit(name=edit.name, count=8))
        window._edit_selected_feature()
        text = window._editor.text()
        assert 'count=8' in text
        assert 'count=6' not in text
        assert "name='BoltPattern'" in text
        assert window._reran is True
        assert 'Edited BoltPattern' in window._statusbar._msg_label.text()

    def test_the_dialog_is_fed_the_seed(self, window):
        """Chrome: the form names the seed the count applies to."""
        _load_circular(window)
        seen = {}

        def ask(edit, unit='degree'):
            seen['feature'] = edit.feature
            seen['axis'] = edit.axis
            seen['angle'] = edit.angle
            return PatternCircularEdit(
                name=edit.name, count=8, feature=edit.feature,
                axis=edit.axis, angle=edit.angle)

        window._ask_pattern_circular_edit = ask
        window._edit_selected_feature()
        assert seen['feature'] == 'BoltCut'
        assert seen['axis'] == 'part.axis.Z'
        assert seen['angle'] == pytest.approx(360.0)
        assert 'part.pattern_circular(BoltCut' in window._editor.text()

    def test_a_tree_signal_uses_the_same_path(self, window):
        _load_circular(window)
        window._ask_pattern_circular_edit = lambda edit, unit='degree': (
            PatternCircularEdit(name=edit.name, count=4))
        window._on_feature_edit_requested('BoltPattern')
        assert 'count=4' in window._editor.text()
        assert window._reran is True

    def test_cancel_writes_nothing(self, window):
        _load_circular(window)
        window._ask_pattern_circular_edit = lambda edit, unit='degree': None
        window._edit_selected_feature()
        assert window._editor.text() == NAMED_CIRCULAR
        assert window._reran is False


class TestEditSketchSit:

    def test_edit_sketch_sits_the_existing_xy_plane(self, window):
        feature = SimpleNamespace(
            kind='sketch',
            name='profile',
            params={
                'plane': 'XY_plane',
                'plane_obj': SimpleNamespace(
                    source_face=None, name='XY_plane', offset=0.0,
                    plane=SimpleNamespace(value='XY')),
            },
        )
        window._last_part = SimpleNamespace(
            features=[feature],
            active_features=[feature],
        )
        sat = []
        window._apply_sketch_plane = (
            lambda placed, feature=None: sat.append((placed, feature)))
        window._on_feature_edit_requested('profile')
        assert len(sat) == 1
        assert sat[0][0].identifier == 'XY'
        assert sat[0][1] is feature

    def test_edit_sketch_on_a_suppressed_sketch_refuses(self, window):
        feature = SimpleNamespace(
            kind='sketch',
            name='profile',
            suppressed=True,
            params={
                'plane': 'XY_plane',
                'plane_obj': SimpleNamespace(
                    source_face=None, name='XY_plane', offset=0.0,
                    plane=SimpleNamespace(value='XY')),
            },
        )
        window._last_part = SimpleNamespace(
            features=[feature],
            active_features=[],
        )
        window._edit_feature('profile')
        text = window._statusbar._msg_label.text()
        assert 'profile is suppressed or rolled back.' in text
        assert 'Unsuppress it or rebuild from it before Edit Sketch.' in text
        assert 'revolve' not in text.lower()
        assert window._viewport.sketch_plane is None


