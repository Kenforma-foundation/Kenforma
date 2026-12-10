"""
tests/test_ui_mate_chrome.py
============================
Mate-mode chrome as the running app paints it: chip, cursor, tint,
Esc / Done / hold-release, and restore to SOLID.

Offscreen Qt. Decisions live in ``tests/test_mate_chrome.py``; this
file is the wiring — that latching paints MATE, that Esc returns
SOLID, and that a hold key-up cannot stick a latch.
"""

from __future__ import annotations

import pytest

from ._qt import require_editor_qt

require_editor_qt()

from PyQt6.QtWidgets import QApplication                     # noqa: E402

from kenforma.ui.mate_chrome import (                        # noqa: E402
    CURSOR_MATE,
    HOLD_STARTED,
    INDICATOR_MATE,
    INDICATOR_SOLID,
    LATCH_HARD,
    LATCH_HOLD,
    STARTED,
    STOPPED,
    TINT_MATE,
)
from kenforma.ui.picking import FacePick                     # noqa: E402

from .test_mate_wiring import window                         # noqa: E402

pytestmark = pytest.mark.display


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


def _chip(window):
    return window._viewport._mode_chip


def _done(window):
    return window._viewport._mode_done


class TestLatchChrome:

    def test_off_reads_solid(self, window):
        chrome = window._viewport.authoring_chrome
        assert chrome.indicator == INDICATOR_SOLID
        assert _chip(window).text() == INDICATOR_SOLID
        assert _done(window).isHidden()

    def test_ctrl_m_paints_mate_chip_tint_and_cursor(self, window):
        window._toggle_mate_mode()
        chrome = window._viewport.authoring_chrome
        assert window._mate.active
        assert chrome.indicator == INDICATOR_MATE
        assert chrome.cursor == CURSOR_MATE
        assert chrome.tint == TINT_MATE
        assert chrome.latch == LATCH_HARD
        assert _chip(window).text() == INDICATOR_MATE
        assert not _done(window).isHidden()
        assert STARTED in window._statusbar._msg_label.text()

    def test_esc_leaves_and_restores_solid(self, window):
        window._toggle_mate_mode()
        window._on_face_selected(FacePick('plate_bottom', 'Plate.top'))
        assert window._cancel_mate_mode() is True
        assert not window._mate.active
        assert window._mate.session.state == 'empty'
        assert window._viewport.authoring_chrome.indicator == INDICATOR_SOLID
        assert _chip(window).text() == INDICATOR_SOLID
        assert _done(window).isHidden()
        assert STOPPED in window._statusbar._msg_label.text()

    def test_done_is_the_same_exit(self, window):
        window._toggle_mate_mode()
        window._done_mate_mode()
        assert not window._mate.active
        assert window._viewport.authoring_chrome.indicator == INDICATOR_SOLID

    def test_esc_does_nothing_when_mate_is_off(self, window):
        assert window._cancel_mate_mode() is False
        assert window._viewport.authoring_chrome.indicator == INDICATOR_SOLID

    def test_a_second_toggle_restores_solid(self, window):
        window._toggle_mate_mode()
        window._toggle_mate_mode()
        assert not window._mate.active
        assert window._viewport.authoring_chrome.indicator == INDICATOR_SOLID


class TestHoldChrome:

    def test_hold_paints_mate_and_names_the_release(self, window):
        window._hold_mate_mode()
        assert window._mate.latch == LATCH_HOLD
        chrome = window._viewport.authoring_chrome
        assert chrome.indicator == INDICATOR_MATE
        assert chrome.hold
        assert chrome.tint == TINT_MATE
        assert HOLD_STARTED in window._statusbar._msg_label.text()

    def test_release_leaves_a_hold(self, window):
        window._hold_mate_mode()
        window._release_mate_hold()
        assert not window._mate.active
        assert window._viewport.authoring_chrome.indicator == INDICATOR_SOLID
        assert STOPPED in window._statusbar._msg_label.text()

    def test_release_does_not_drop_a_latch(self, window):
        window._toggle_mate_mode()
        window._release_mate_hold()
        assert window._mate.active
        assert window._mate.latch == LATCH_HARD
        assert window._viewport.authoring_chrome.indicator == INDICATOR_MATE

    def test_ctrl_m_while_holding_sticks(self, window):
        window._hold_mate_mode()
        window._toggle_mate_mode()
        assert window._mate.latch == LATCH_HARD
        window._release_mate_hold()
        assert window._mate.active
        window._cancel_mate_mode()
        assert not window._mate.active

    def test_hold_without_an_assembly_stays_solid(self, window):
        from kenforma.ui.mate_mode import NOT_AN_ASSEMBLY
        from .test_mate_preview import FakeResult

        window._mate_result = FakeResult()
        window._mate_result.assembly = None
        window._hold_mate_mode()
        assert not window._mate.active
        assert window._viewport.authoring_chrome.indicator == INDICATOR_SOLID
        assert NOT_AN_ASSEMBLY in window._statusbar._msg_label.text()


class TestAcceptKeepsTheLatch:

    def test_writing_a_mate_stays_mate_so_you_can_mate_again(
            self, window, monkeypatch):
        from kenforma.ui.mate_chrome import MATE_AGAIN
        from kenforma.ui.mate_controller import KIND_PARALLEL, PaletteEntry

        monkeypatch.setattr(window, '_open_mate_palette', lambda: None)
        window._toggle_mate_mode()
        window._on_face_selected(FacePick('plate_bottom', 'Plate.top'))
        window._on_face_selected(FacePick('plate_top', 'Plate.bottom'))
        window._apply_mate(PaletteEntry(
            key=KIND_PARALLEL, label='Parallel', enabled=True))
        assert window._mate.active
        assert window._viewport.authoring_chrome.indicator == INDICATOR_MATE
        assert _chip(window).text() == INDICATOR_MATE
        assert MATE_AGAIN in window._statusbar._msg_label.text()
        assert not _done(window).isHidden()


class TestFittsDoneAndFocus:

    def test_done_is_at_least_32px_while_latched(self, window):
        from kenforma.ui.mate_chrome import DONE_MIN_PX

        window._toggle_mate_mode()
        done = _done(window)
        assert done.text() == 'Done'
        assert done.minimumWidth() >= DONE_MIN_PX
        assert done.minimumHeight() >= DONE_MIN_PX

    def test_hold_m_off_the_view_flashes_and_names_the_focus(self, window):
        from kenforma.ui.mate_chrome import FOCUS_HINT

        flashed = []
        window._viewport.flash_mode_chip = lambda: flashed.append(True)
        window._mate_hold_needs_focus()
        assert flashed == [True]
        assert FOCUS_HINT in window._statusbar._msg_label.text()
        assert not window._mate.active


class TestDragToSnapAfterSecondFace:

    def test_two_planar_faces_enter_snap_not_the_palette(self, window, monkeypatch):
        from kenforma.ui.mate_snap import SNAP_STARTED

        opened = []
        monkeypatch.setattr(window, '_open_mate_palette',
                            lambda: opened.append(True))
        window._toggle_mate_mode()
        window._on_face_selected(FacePick('plate_bottom', 'Plate.top'))
        window._on_face_selected(FacePick('plate_top', 'Plate.bottom'))
        assert opened == []
        assert window._mate.snapping
        assert SNAP_STARTED.split('.')[0] in window._statusbar._msg_label.text()
        assert window._viewport.mate_snap_mode
        kinds = [getattr(c, 'kind', '') for c in window._viewport.mate_corridors()]
        assert 'axis' in kinds
        assert 'face' in kinds
        assert 'ghost' in kinds
        assert 'gap' in kinds

    def test_distance_from_the_palette_enters_snap_before_commit(
            self, window, monkeypatch):
        from kenforma.ui.mate_controller import KIND_DISTANCE, PaletteEntry
        from kenforma.ui.mate_snap import SNAP_KIND_STARTED

        monkeypatch.setattr(window, '_open_mate_palette', lambda: None)
        window._toggle_mate_mode()
        window._on_face_selected(FacePick('plate_bottom', 'Plate.top'))
        window._on_face_selected(FacePick('plate_top', 'Plate.bottom'))
        window._apply_mate(PaletteEntry(
            key=KIND_DISTANCE, label='Distance', enabled=True,
            parameter='distance'))
        assert window._editor.text()  # unchanged until commit
        assert window._mate.snapping
        assert window._mate.snap.pinned_kind == KIND_DISTANCE
        assert SNAP_KIND_STARTED.split('.')[0] in (
            window._statusbar._msg_label.text())
        assert window._viewport._mode_commit is not None
        assert not window._viewport._mode_commit.isHidden()

    def test_two_faces_do_not_write_until_commit(self, window, monkeypatch):
        from kenforma.ui.mate_controller import KIND_COINCIDENT, PaletteEntry

        monkeypatch.setattr(window, '_open_mate_palette', lambda: None)
        before = window._editor.text()
        window._toggle_mate_mode()
        window._on_face_selected(FacePick('plate_bottom', 'Plate.top'))
        window._on_face_selected(FacePick('plate_top', 'Plate.bottom'))
        assert window._mate.snapping
        assert window._editor.text() == before
        window._apply_mate(PaletteEntry(
            key=KIND_COINCIDENT, label='Coincident', enabled=True),
            from_snap=False)
        assert window._editor.text() == before
        assert window._mate.snapping

    def test_esc_while_scrubbing_clears_the_pair_and_keeps_the_latch(
            self, window, monkeypatch):
        from kenforma.ui.mate_chrome import INDICATOR_MATE
        from kenforma.ui.mate_snap import PAIR_CLEARED

        monkeypatch.setattr(window, '_open_mate_palette', lambda: None)
        window._toggle_mate_mode()
        window._on_face_selected(FacePick('plate_bottom', 'Plate.top'))
        window._on_face_selected(FacePick('plate_top', 'Plate.bottom'))
        assert window._mate.snapping
        assert window._cancel_mate_mode() is True
        assert window._mate.active
        assert not window._mate.snapping
        assert window._mate.session.state == 'empty'
        assert window._viewport.authoring_chrome.indicator == INDICATOR_MATE
        assert PAIR_CLEARED in window._statusbar._msg_label.text()
        assert window._viewport._mode_commit.isHidden()

    def test_right_click_cancels_the_pair(self, window, monkeypatch):
        monkeypatch.setattr(window, '_open_mate_palette', lambda: None)
        window._toggle_mate_mode()
        window._on_face_selected(FacePick('plate_bottom', 'Plate.top'))
        window._on_face_selected(FacePick('plate_top', 'Plate.bottom'))
        assert window._mate.snapping
        window._cancel_mate_pair()
        assert window._mate.active
        assert not window._mate.snapping

    def test_a_wobble_is_not_a_commit_drag(self):
        from kenforma.ui.mate_snap import drag_past_commit_threshold

        assert not drag_past_commit_threshold(1.0, 1.0)
        assert drag_past_commit_threshold(8.0, 0.0)

    def test_failed_anchors_do_not_enter_or_write(self, window, monkeypatch):
        from kenforma.ui.mate_controller import KIND_COINCIDENT, PaletteEntry
        from kenforma.ui.mate_snap import SNAP_NEEDS_WORLD
        from .test_mate_wiring import BOLT_STACK

        for inst in window._mate_result.assembly.instances:
            inst.face = None
        opened = []
        monkeypatch.setattr(window, '_open_mate_palette',
                            lambda: opened.append(True))
        window._toggle_mate_mode()
        window._on_face_selected(FacePick('plate_bottom', 'Plate.top'))
        window._on_face_selected(FacePick('plate_top', 'Plate.bottom'))
        assert opened == [True]
        assert not window._mate.snapping
        window._commit_mate_snap()
        assert window._editor.text() == BOLT_STACK
        window._apply_mate(PaletteEntry(
            key=KIND_COINCIDENT, label='Coincident', enabled=True))
        assert not window._mate.snapping
        assert window._editor.text() == BOLT_STACK
        assert SNAP_NEEDS_WORLD in window._statusbar._msg_label.text()


class TestShortcutSheetPinsTheExits:

    def test_the_sheet_names_latch_hold_and_the_three_modes(self):
        from kenforma.ui.mate_chrome import SHEET_LATCH
        from kenforma.ui.shortcut_sheet import shortcut_sheet_rows

        from kenforma.ui.mate_chrome import SHEET_HOLD

        rows = dict(shortcut_sheet_rows())
        assert SHEET_LATCH in rows
        assert 'mate' in rows[SHEET_LATCH].lower()
        assert SHEET_HOLD in rows
        assert 'focus' in rows[SHEET_HOLD].lower()
        assert '3d view' in rows[SHEET_HOLD].lower()
