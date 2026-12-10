"""
tests/test_mate_wiring.py
=========================
The mate gesture as the running app performs it: the View-menu entry,
the viewport's faceSelected reaching the state machine, the palette
choice, the preview, and the file the editor ends up holding.

Qt6 required, so the file carries the ``display`` marker and the
``require_editor_qt()`` guard. The decisions are tested without Qt in
tests/test_mate_mode.py; this file covers the wiring — that the signal
is connected, that the mode gates the click, and that accepting really
puts the mate in the editor and re-runs.

The runner is faked. There is no OpenCASCADE on the cloud tier, and a
mate flow that can only be exercised on the laptop is one that gets
exercised once. Listed in QUICK_XVFB_EXTRA so hardware quick's xvfb
step collects it.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from ._qt import require_editor_qt

require_editor_qt()

from PyQt6.QtCore import QSettings                           # noqa: E402
from PyQt6.QtWidgets import QApplication                     # noqa: E402

from kenforma.ui.mainwindow import KenformaMainWindow        # noqa: E402
from kenforma.ui.mate_controller import (                    # noqa: E402
    KIND_DISTANCE, KIND_PARALLEL, PaletteEntry,
)
from kenforma.ui.mate_mode import NOT_AN_ASSEMBLY            # noqa: E402
from kenforma.ui.picking import FacePick                     # noqa: E402
from ._ui_window import closing

from .test_mate_preview import (                             # noqa: E402
    BOLT_STACK, FakeResult, FakeRunner, FakeSolve,
)

pytestmark = pytest.mark.display

EXAMPLES = Path(__file__).parent.parent / 'examples'


# ── Fixtures ──────────────────────────────────────────────────────────────────

@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


class FakeNamedFace:
    """Enough of a NamedFace for named_face_model.rows_from_part."""

    def __init__(self, identifier, status='active'):
        self.identifier = identifier
        self.alias = ''
        self.status = status
        self.created_by = 'Plate'


class FakePart:
    def __init__(self, *identifiers):
        self.name = 'mount_plate'
        self._faces = [FakeNamedFace(i) for i in identifiers]

    def all_named_faces(self):
        return list(self._faces)


class FakeFaceRef:
    def __init__(self, point, normal):
        self.point_world = point
        self.normal_world = normal


#: Same six names ``PartInstance.face`` checks before named-face lookup.
_CANONICAL_FACE_NORMALS = {
    '+X': (1.0, 0.0, 0.0),
    '-X': (-1.0, 0.0, 0.0),
    '+Y': (0.0, 1.0, 0.0),
    '-Y': (0.0, -1.0, 0.0),
    '+Z': (0.0, 0.0, 1.0),
    '-Z': (0.0, 0.0, -1.0),
}


class FakeInstance:
    def __init__(self, name, part, z=0.0):
        self.name = name
        self.part = part
        self._z = z

    def face(self, identifier):
        """Match PartInstance.face: canonical directions, then named faces.

        An unknown identifier must raise, not invent a normal — otherwise
        face_row_for_instance synthesizes a planar row and a missing-face
        click is never refused.
        """
        if identifier in _CANONICAL_FACE_NORMALS:
            return FakeFaceRef(
                (0.0, 0.0, self._z), _CANONICAL_FACE_NORMALS[identifier])
        known = {
            getattr(face, 'identifier', None)
            for face in self.part.all_named_faces()
        }
        if identifier not in known:
            raise ValueError(
                f"PartInstance.face({identifier!r}): not a canonical "
                f"direction, and {self.part.name!r} has no face of that name "
                f"whose position can be predicted."
            )
        normal = (0.0, 0.0, 1.0) if 'top' in identifier else (0.0, 0.0, -1.0)
        return FakeFaceRef((0.0, 0.0, self._z), normal)


class FakeAssembly:
    """Two instances whose parts really answer all_named_faces().

    The face lookup refuses a face the run does not have, so a fake
    without one refuses every click — which is right, and would have
    made these tests pass against a mate flow that could never work.
    """

    def __init__(self):
        self.instances = [
            FakeInstance('plate_bottom', FakePart('Plate.top', 'Plate.bottom'),
                         z=0.0),
            FakeInstance('plate_top', FakePart('Plate.top', 'Plate.bottom'),
                         z=0.00635),
        ]


def test_fake_instance_face_accepts_canonical_names():
    """N2: PartInstance.face answers '+X'/'-Z' before named-face lookup."""
    inst = FakeInstance('plate_top', FakePart('Plate.top', 'Plate.bottom'))
    for name, normal in _CANONICAL_FACE_NORMALS.items():
        assert inst.face(name).normal_world == normal
    assert inst.face('Plate.top').normal_world == (0.0, 0.0, 1.0)
    assert inst.face('Plate.bottom').normal_world == (0.0, 0.0, -1.0)
    with pytest.raises(ValueError):
        inst.face('Nope.top')


@pytest.fixture
def window(qapp, tmp_path, monkeypatch):
    """A window holding bolt_stack, with a run result already in hand.

    The file is copied beside real parts so the preview's sibling-file
    run would resolve its inserts, exactly as it must on the laptop.

    QSettings go under ``tmp_path``. ``closeEvent`` writes the splitter
    and whether the editor was showing. A previous test that hid the
    editor would otherwise restore that hide on the next window, and
    launch focus would land on the viewport (#3089).
    """
    settings_file = tmp_path / 'settings.ini'

    def _settings(self):
        return QSettings(str(settings_file), QSettings.Format.IniFormat)

    monkeypatch.setattr(KenformaMainWindow, '_settings', _settings)
    w = KenformaMainWindow()
    path = EXAMPLES / 'bolt_stack.kenforma'
    w._file_path = path
    w._editor.setText(BOLT_STACK)
    w._mate_result = FakeResult(assembly_solve_result=FakeSolve())
    w._mate_result.assembly = FakeAssembly()
    w._mate_runner_factory = lambda: FakeRunner(
        FakeResult(assembly_solve_result=FakeSolve()))
    w._ran = []
    monkeypatch.setattr(w, '_run_now', lambda: w._ran.append(True))
    yield w
    # closing() clears the dirty flag first: closeEvent asks to save an
    # edited document, and that prompt is modal — under the offscreen
    # platform it blocks forever with no one to answer it. The prompt is
    # right; a test that leaves the document dirty is not.
    closing(w, destroy=True)


def entry(key, parameter=''):
    return PaletteEntry(key=key, label=key.capitalize(), enabled=True,
                        parameter=parameter)


def pick_two(window, monkeypatch):
    opened = []
    monkeypatch.setattr(window, '_open_mate_palette',
                        lambda: opened.append(True))
    window._on_face_selected(FacePick('plate_bottom', 'Plate.top'))
    window._on_face_selected(FacePick('plate_top', 'Plate.bottom'))
    return opened


# ── The menu entry ────────────────────────────────────────────────────────────

def _top_level_menus(window):
    """The menu bar's own menus, from the bar rather than by type.

    Two reasons this is not ``menuBar().findChildren(QMenu)``.

    The first is the defect in ``docs/flake-register.md`` §1: PyQt
    converts each child with sip, sip returns an already registered
    wrapper if one exists for that address, and the type check happens
    on the Python side afterwards — so a dead window's wrapper can come
    back from that call, and a stale ``QWidget``-family wrapper cannot
    safely be asked anything at all, not even its title.

    The second is that the old form obtained the class by calling
    ``menuBar().addMenu('x')`` — **adding a menu named "x" to the bar**
    every time it ran, twice per test, purely to take its type.
    """
    return [action.menu() for action in window.menuBar().actions()
            if action.menu() is not None]


def test_the_view_menu_offers_mate_mode(window):
    action = window._mate_action
    assert action.isCheckable()
    assert action.shortcut().toString() == 'Ctrl+M'
    titles = [m.title() for m in _top_level_menus(window)]
    assert any('View' in t for t in titles)


def test_the_entry_is_in_the_view_menu_itself(window):
    view_menu = next(m for m in _top_level_menus(window)
                     if '&View' in m.title())
    assert window._mate_action in view_menu.actions()


def test_mate_mode_starts_off(window):
    assert not window._mate.active
    assert not window._mate_action.isChecked()


def test_turning_it_on_without_an_assembly_refuses_and_stays_off(window):
    window._mate_result = FakeResult()          # a part, no assembly
    window._mate_result.assembly = None
    window._mate_action.setChecked(True)
    window._toggle_mate_mode()
    assert not window._mate.active
    assert not window._mate_action.isChecked()
    assert NOT_AN_ASSEMBLY in window._statusbar._msg_label.text()


def test_turning_it_on_with_an_assembly_works(window):
    window._toggle_mate_mode()
    assert window._mate.active and window._mate_action.isChecked()


def test_ctrl_m_prefills_the_selected_pair(window, monkeypatch):
    next_step = []
    monkeypatch.setattr(window, '_enter_mate_snap',
                        lambda: next_step.append('snap'))
    monkeypatch.setattr(window, '_open_mate_palette',
                        lambda: next_step.append('palette'))
    window.selection.replace('plate_bottom', 'Plate.top')
    window.selection.add('plate_top', 'Plate.bottom')
    window._toggle_mate_mode()
    assert window._mate.active
    assert [(p.instance_name, p.identifier) for p in window._mate.session.picks] == [
        ('plate_bottom', 'Plate.top'),
        ('plate_top', 'Plate.bottom'),
    ]
    assert next_step == ['snap']
    assert window._statusbar._msg_label.text() == (
        'plate_bottom.Plate.top and plate_top.Plate.bottom '
        'selected — choose a mate kind.')


def test_open_mate_palette_prefills_the_selected_pair(window, monkeypatch):
    from PyQt6.QtWidgets import QMenu

    window.selection.replace('plate_bottom', 'Plate.top')
    window.selection.add('plate_top', 'Plate.bottom')
    seen = []

    def fake_exec(self, *args, **kwargs):
        seen.append([(p.instance_name, p.identifier)
                     for p in window._mate.session.picks])
        return None

    monkeypatch.setattr(QMenu, 'exec', fake_exec)
    window._open_mate_palette()
    assert seen == [[
        ('plate_bottom', 'Plate.top'),
        ('plate_top', 'Plate.bottom'),
    ]]


# ── The click ─────────────────────────────────────────────────────────────────

def test_a_face_click_with_the_mode_off_changes_nothing(window):
    window._on_face_selected(FacePick('plate_bottom', 'Plate.top'))
    assert window._mate.session.state == 'empty'


def test_the_widgets_own_payload_class_reaches_the_state_machine(window,
                                                                 monkeypatch):
    """The viewport emits kenforma.gpu.face_pick.FacePick, not ours."""
    from kenforma.gpu.face_pick import FacePick as WidgetFacePick
    window._toggle_mate_mode()
    monkeypatch.setattr(window, '_open_mate_palette', lambda: None)
    window._on_face_selected(WidgetFacePick('plate_bottom', 'Plate.top'))
    assert window._mate.session.state == 'one'


def test_two_clicks_enter_drag_to_snap(window, monkeypatch):
    window._toggle_mate_mode()
    assert pick_two(window, monkeypatch) == []
    assert window._mate.ready
    assert window._mate.snapping


def test_one_click_does_not(window, monkeypatch):
    window._toggle_mate_mode()
    opened = []
    monkeypatch.setattr(window, '_open_mate_palette',
                        lambda: opened.append(True))
    window._on_face_selected(FacePick('plate_bottom', 'Plate.top'))
    assert opened == []


# ── Accepting ─────────────────────────────────────────────────────────────────

def test_accepting_puts_the_mate_in_the_editor_and_re_runs(window,
                                                           monkeypatch):
    window._toggle_mate_mode()
    pick_two(window, monkeypatch)
    window._apply_mate(entry(KIND_PARALLEL))

    text = window._editor.text()
    assert 'mate_parallel(' in text
    assert "plate_bottom.face('Plate.top')" in text
    assert text != BOLT_STACK
    assert window._ran == [True]                # the viewport shows the solve
    assert window._dirty


def test_accepting_keeps_the_latch_checked(window, monkeypatch):
    window._toggle_mate_mode()
    pick_two(window, monkeypatch)
    window._apply_mate(entry(KIND_PARALLEL))
    assert window._mate.active
    assert window._mate_action.isChecked()


def test_a_distance_mate_drags_then_writes_the_live_gap(window, monkeypatch):
    window._toggle_mate_mode()
    pick_two(window, monkeypatch)
    window._apply_mate(entry(KIND_DISTANCE, parameter='distance'))
    assert window._mate.snapping
    window._mate.drag_snap(1.27)
    window._commit_mate_snap()

    text = window._editor.text()
    assert 'GAP =' in text
    assert 'distance=GAP,' in text


def test_choosing_distance_does_not_write_until_snap_commits(
        window, monkeypatch):
    window._toggle_mate_mode()
    pick_two(window, monkeypatch)
    window._apply_mate(entry(KIND_DISTANCE, parameter='distance'))

    assert window._editor.text() == BOLT_STACK
    assert window._ran == []
    assert window._mate.active and window._mate.snapping


def test_an_untitled_assembly_is_refused_rather_than_previewed(
        window, monkeypatch):
    """The preview runs the candidate beside the original so relative
    insert() paths resolve. An untitled document's recovery file is in
    the cache, and sibling parts must not be looked up from there.
    ``_active_path()`` still names that cache file; the guard uses the
    saved path."""
    window._toggle_mate_mode()
    pick_two(window, monkeypatch)
    window._file_path = None
    assert window._temp_path is not None
    assert window._active_path() is not None
    window._apply_mate(entry(KIND_PARALLEL))

    assert window._editor.text() == BOLT_STACK
    assert window._statusbar._msg_label.text() == (
        '✗ Save the assembly before mating — the preview runs the file '
        'from beside its parts.')


def test_a_run_that_fails_leaves_the_file_alone_and_says_so(window,
                                                            monkeypatch):
    window._toggle_mate_mode()
    pick_two(window, monkeypatch)
    window._mate_runner_factory = lambda: FakeRunner(
        FakeResult(success=False, errors=['NameError: furlong']))
    window._apply_mate(entry(KIND_PARALLEL))

    assert window._editor.text() == BOLT_STACK
    assert window._ran == []
    assert window._mate.active


# ── The face lookup ───────────────────────────────────────────────────────────

def test_the_face_lookup_reads_the_run_on_screen(window):
    """An instance the current run does not have is not a face at all."""
    assert window._named_face_row('nope', 'Plate.top') is None


def test_the_face_lookup_is_empty_before_any_run(window):
    window._mate_result = None
    assert window._named_face_row('plate_bottom', 'Plate.top') is None
