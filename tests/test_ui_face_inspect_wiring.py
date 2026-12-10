"""
tests/test_ui_face_inspect_wiring.py
====================================
U1 item 2 as the running app performs it: a click in the viewport with
mate mode off, and the Named faces panel that answers it.

Qt6 required, so this carries the ``display`` marker. The decisions are
tested without Qt in ``tests/test_ui_face_inspect.py``; this covers the
wiring, which is where this feature's two neighbours both lost time — a
signal nobody connected, and a payload type nobody shared.

The case worth having is the **assembly** one. The panel is cleared on an
assembly result, because an assembly has no single Part whose registry
it could list — which left it empty exactly where face picking lives, so
"clicking in 3D selects the row" would have selected a row in an empty
list and reported success. A click names its instance, so the panel is
pointed at that instance's part first. Listed in QUICK_XVFB_EXTRA so
hardware quick's xvfb step collects it.

Behaviour mutant table (each turns the named pin red; not a source grep):

================  ========================================================  ==============================================
id                mutant                                                    pin
================  ========================================================  ==============================================
M1                FakeInstance.face invents a normal for ``Nope.top``       ``test_a_face_the_run_does_not_have_is_reported_as_an_error``
================  ========================================================  ==============================================
"""

from __future__ import annotations

import pytest

from ._qt import require_editor_qt

require_editor_qt()

from PyQt6.QtWidgets import QApplication                     # noqa: E402

from kenforma.ui.mainwindow import KenformaMainWindow        # noqa: E402
from kenforma.ui.named_face_model import (                   # noqa: E402
    face_row_for_instance,
)
from kenforma.ui.picking import FacePick                     # noqa: E402
from ._ui_window import closing

from .test_mate_wiring import (                              # noqa: E402
    FakeAssembly, FakeFaceRef, FakeInstance, FakeResult, FakeSolve,
)

pytestmark = pytest.mark.display


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


@pytest.fixture
def window(qapp):
    """A window holding an assembly run, mate mode off."""
    w = KenformaMainWindow()
    w._mate_result = FakeResult(assembly_solve_result=FakeSolve())
    w._mate_result.assembly = FakeAssembly()
    yield w
    closing(w, destroy=True)


def messages(window, monkeypatch):
    said = []
    monkeypatch.setattr(window._statusbar, 'show_message', said.append)
    return said


def errors(window, monkeypatch):
    said = []
    monkeypatch.setattr(window._statusbar, 'show_error', said.append)
    return said


# ── The click ─────────────────────────────────────────────────────────────────

def test_the_panel_is_empty_on_an_assembly_before_any_click(window):
    """The premise. If this stops being true the reload below is
    unnecessary, but the test that would notice is gone."""
    window._update_named_faces(window._mate_result)
    assert window._named_face_panel.current_part is None


def test_a_click_points_the_panel_at_the_clicked_instance(window):
    window._update_named_faces(window._mate_result)
    window._on_face_selected(FacePick('plate_top', 'Plate.bottom'))

    panel = window._named_face_panel
    assert panel.current_part is not None
    assert panel.selected_identifier() == 'Plate.bottom'


def test_a_click_names_the_face_in_the_status_bar(window, monkeypatch):
    said = messages(window, monkeypatch)
    window._on_face_selected(FacePick('plate_top', 'Plate.bottom'))
    assert said and 'plate_top · Plate.bottom' in said[-1]


def test_a_second_click_on_another_instance_follows_it(window):
    window._on_face_selected(FacePick('plate_top', 'Plate.bottom'))
    first = window._named_face_panel.current_part
    window._on_face_selected(FacePick('plate_bottom', 'Plate.top'))

    assert window._named_face_panel.current_part is not first
    assert window._named_face_panel.selected_identifier() == 'Plate.top'


def test_a_click_writes_nothing(window):
    """It asks; Copy and Insert answer. A stray click in the viewport
    must not be able to clobber a clipboard or an edit position."""
    before = window._editor.text()
    clipboard = QApplication.clipboard()
    clipboard.setText('untouched')

    window._on_face_selected(FacePick('plate_top', 'Plate.bottom'))

    assert window._editor.text() == before
    assert clipboard.text() == 'untouched'


def test_a_click_that_missed_says_nothing_at_all(window, monkeypatch):
    """Rotating the view produces misses; a red message for each would
    make the status bar useless."""
    said, bad = messages(window, monkeypatch), errors(window, monkeypatch)
    window._on_face_selected(None)
    assert said == [] and bad == []


def test_a_face_the_run_does_not_have_is_reported_as_an_error(window,
                                                              monkeypatch):
    inst = next(
        i for i in window._mate_result.assembly.instances
        if i.name == 'plate_top'
    )
    # Mutant: FakeInstance.face inventing a normal for Nope.top
    # synthesizes a planar FaceRow, and inspect reports instead of
    # refusing. The lookup must stay absent (or raise) like the real
    # PartInstance.face.
    assert face_row_for_instance(inst, 'Nope.top') is None
    with pytest.raises(ValueError):
        inst.face('Nope.top')

    bad = errors(window, monkeypatch)
    window._on_face_selected(FacePick('plate_top', 'Nope.top'))
    assert bad == [
        "plate_top has no named face 'Nope.top' in the run on screen. "
        'The file has changed since the last run — press F5 and '
        'click again.',
    ]


def _invent_unknown_face(self, identifier):
    """The fixture bug: any identifier got a normal, including Nope.top."""
    normal = (0.0, 0.0, 1.0) if 'top' in identifier else (0.0, 0.0, -1.0)
    return FakeFaceRef((0.0, 0.0, self._z), normal)


def test_inventing_a_fake_face_turns_the_missing_face_pin_red(window,
                                                              monkeypatch):
    """M1: if FakeInstance.face invents a face again, the pin must fail."""
    saved = FakeInstance.face
    FakeInstance.face = _invent_unknown_face
    try:
        test_a_face_the_run_does_not_have_is_reported_as_an_error(
            window, monkeypatch)
    except AssertionError:
        return
    finally:
        FakeInstance.face = saved
    raise AssertionError(
        'inventing FakeInstance.face survived the missing-face pin')


def test_an_unnamed_face_asks_for_rename_face(window, monkeypatch):
    bad = errors(window, monkeypatch)
    window._on_face_selected(FacePick('plate_top', ''))
    assert bad and 'rename_face' in bad[0]


# ── Mate mode still owns the click when it is on ──────────────────────────────

def test_mate_mode_takes_the_click_when_it_is_active(window, monkeypatch):
    monkeypatch.setattr(window, '_open_mate_palette', lambda: None)
    window._mate.start()
    assert window._mate.active

    window._on_face_selected(FacePick('plate_bottom', 'Plate.top'))
    assert len(window._mate.session._picks) == 1


def test_the_inspector_does_not_run_while_mate_mode_is_on(window,
                                                          monkeypatch):
    """Two consumers of one signal; only one may act on a click."""
    monkeypatch.setattr(window, '_open_mate_palette', lambda: None)
    window._mate.start()
    called = []
    monkeypatch.setattr(window, '_report_face_identifier', called.append)

    window._on_face_selected(FacePick('plate_bottom', 'Plate.top'))
    assert called == []


# ── The panel's own half ──────────────────────────────────────────────────────

def test_selecting_an_identifier_the_panel_does_not_have_is_false(window):
    window._on_face_selected(FacePick('plate_top', 'Plate.bottom'))
    assert window._named_face_panel.select_identifier('Nope.top') is False
    assert window._named_face_panel.select_identifier('') is False


def test_a_filter_hiding_the_face_is_cleared_rather_than_ignored(window):
    """Selecting a row nobody can see and reporting success would look
    like the panel had ignored the click."""
    window._on_face_selected(FacePick('plate_top', 'Plate.bottom'))
    panel = window._named_face_panel
    panel._filter_box.setText('nothing matches this')
    assert panel.model.visible_rows() == []

    assert panel.select_identifier('Plate.bottom') is True
    assert panel.selected_identifier() == 'Plate.bottom'
    assert panel._filter_box.text() == ''


def test_insert_puts_the_identifier_where_the_cursor_is(window):
    window._editor.setText('mate = ')
    window._editor.setCursorPosition(0, len('mate = '))

    window._named_face_panel.insert_identifier('Boss1.top')
    assert window._editor.text() == 'mate = Boss1.top'


def test_insert_is_a_request_the_panel_cannot_answer_itself(window):
    """The panel does not hold the editor, so it emits; the window
    connects. A missing connect() is the bug this catches."""
    seen = []
    window._named_face_panel.insert_requested.connect(seen.append)
    window._named_face_panel.insert_identifier('Boss1.top')
    assert seen == ['Boss1.top']


def test_inserting_nothing_does_nothing(window):
    before = window._editor.text()
    window._named_face_panel.insert_identifier('')
    window._named_face_panel.insert_identifier(None)
    assert window._editor.text() == before


def test_copy_and_insert_stay_different_gestures(window):
    """Copying cannot move the author's text; inserting does. They must
    not share a name or a signal."""
    clipboard = QApplication.clipboard()
    clipboard.setText('untouched')
    before = window._editor.text()

    window._named_face_panel.insert_identifier('Boss1.top')
    assert clipboard.text() == 'untouched'

    window._editor.setText(before)
    window._named_face_panel.copy_identifier('Boss1.top')
    assert window._editor.text() == before
    assert clipboard.text() == 'Boss1.top'
