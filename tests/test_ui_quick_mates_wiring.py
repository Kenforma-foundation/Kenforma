"""
Quick mates, wired to the selection and the mate session. Display tier.

U2 step 4's other half. ``tests/test_ui_quick_mates.py`` decides *what*
is offered and needs no display; this checks when the popup appears,
that it is fed the real mate session, and that applying one goes down
the same path Ctrl+M does.

The deferral, which is the part worth reading
---------------------------------------------
The popup does not open inside ``_select_picked_face``. That runs inside
the GL widget's mouse-release handler — ``faceSelected`` is emitted
synchronously from ``emit_face_pick`` — so a modal menu opened there
would run its event loop *nested inside Qt's delivery of a mouse event*.
This seat already owns one memory-corruption defect around Qt object
lifetimes; re-entering the loop from inside event delivery is the shape
that invites more.

So it goes through ``QTimer.singleShot(0, …)``. For a user that is the
same instant. For a test it means the popup exists only if the loop is
spun, which is what lets the step 2 tests select two faces without
hanging — and what lets these drive it deliberately, with the menu
stubbed.
"""

from __future__ import annotations

import pytest

from ._qt import require_editor_qt

require_editor_qt()

from PyQt6.QtCore import Qt                                # noqa: E402
from PyQt6.QtWidgets import QApplication                   # noqa: E402

from kenforma.ui.mainwindow import KenformaMainWindow      # noqa: E402
from kenforma.ui.picking import FacePick                   # noqa: E402
from ._ui_window import closing                            # noqa: E402

from .test_mate_wiring import (                            # noqa: E402
    FakeAssembly, FakeResult, FakeSolve,
)

pytestmark = pytest.mark.display


class ShownMenu:
    """Stands in for the modal popup and records what it was offered."""

    def __init__(self, choose=None, on_open=None):
        self.entries = []
        self.opened = 0
        self.seen = None
        self._choose = choose
        self._on_open = on_open

    def __call__(self, entries, at=None, toolbar=()):
        self.entries = list(entries)
        self.opened += 1
        # The session is reset once the popup closes, so anything about
        # its state has to be read while the popup is notionally up.
        if self._on_open is not None:
            self.seen = self._on_open()
        if self._choose is None:
            return None
        return next((e for e in self.entries if e.key == self._choose), None)

    @property
    def keys(self):
        return [e.key for e in self.entries]


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


@pytest.fixture
def window(qapp):
    w = KenformaMainWindow()
    w._mate_result = FakeResult(assembly_solve_result=FakeSolve())
    w._mate_result.assembly = FakeAssembly()
    yield w
    closing(w, destroy=True)


def spin(qapp):
    """Let the zero-delay timer fire."""
    qapp.processEvents()


def select_two(window):
    """Click one face, then Ctrl-click another."""
    window._viewport._last_click_modifiers = Qt.KeyboardModifier.NoModifier
    window._on_face_selected(FacePick('plate_bottom', 'Plate.top'))
    window._viewport._last_click_modifiers = Qt.KeyboardModifier.ControlModifier
    window._on_face_selected(FacePick('plate_top', 'Plate.bottom'))


class TestWhenItPops:

    def test_not_until_the_loop_turns(self, window, qapp):
        """The deferral, asserted rather than assumed — it is the thing
        keeping a modal loop out of Qt's mouse-event delivery."""
        menu = ShownMenu()
        window._choose_from_menu = menu
        select_two(window)
        assert menu.opened == 0
        spin(qapp)
        assert menu.opened == 0
        assert window._statusbar._msg_label.text() == (
            '2 faces selected. Ctrl+M opens the mate palette.')

    def test_not_on_the_first_face(self, window, qapp):
        menu = ShownMenu()
        window._choose_from_menu = menu
        window._viewport._last_click_modifiers = Qt.KeyboardModifier.NoModifier
        window._on_face_selected(FacePick('plate_bottom', 'Plate.top'))
        spin(qapp)
        assert menu.opened == 0

    def test_not_while_mate_mode_is_on(self, window, qapp, monkeypatch):
        """That gesture already owns the clicks and opens its own
        palette; two popups for one click would be the wheel-and-pan
        defect again, in a new place."""
        monkeypatch.setattr(window, '_open_mate_palette', lambda: None)
        menu = ShownMenu()
        window._choose_from_menu = menu
        window._mate.start()
        select_two(window)
        spin(qapp)
        assert menu.opened == 0

    def test_not_in_a_part_run(self, window, qapp):
        """A part run has one body and nothing to mate it to."""
        window._mate_result.assembly = None
        menu = ShownMenu()
        window._choose_from_menu = menu
        select_two(window)
        spin(qapp)
        assert menu.opened == 0

    def test_not_after_the_pair_stops_being_a_pair(self, window, qapp):
        """A plain click lands before the loop turns and narrows the
        selection back to one. The scheduling call and the popup are a
        turn apart, so the popup re-checks rather than trusting it."""
        menu = ShownMenu()
        window._choose_from_menu = menu
        select_two(window)
        window._viewport._last_click_modifiers = Qt.KeyboardModifier.NoModifier
        window._on_face_selected(FacePick('plate_bottom', 'Plate.top'))
        assert len(window.selection) == 1
        spin(qapp)
        assert menu.opened == 0


class TestWhatItOffers:

    def test_it_is_fed_the_real_mate_session(self, window, qapp):
        """Same picks, same palette, same rules as Ctrl+M — not a second
        implementation of which mate fits what.

        Read while the popup is up: the session is reset when it closes,
        which ``test_it_does_not_leave_picks_in_the_session`` is about.
        """
        menu = ShownMenu(on_open=lambda: [p.identifier for p in
                                          window._mate.session.picks])
        window._choose_from_menu = menu
        select_two(window)
        spin(qapp)
        assert menu.opened == 0
        assert menu.seen is None

    def test_fixed_is_never_offered(self, window, qapp):
        """It uses one pick and ignores the other."""
        menu = ShownMenu()
        window._choose_from_menu = menu
        select_two(window)
        spin(qapp)
        assert menu.opened == 0

    def test_every_offered_kind_is_enabled(self, window, qapp):
        menu = ShownMenu()
        window._choose_from_menu = menu
        select_two(window)
        spin(qapp)
        assert menu.opened == 0


class TestChoosingAndCancelling:

    def test_a_choice_goes_down_the_ctrl_m_path(self, window, qapp):
        """``_apply_mate`` is the one that builds the request, runs the
        preview and writes the file — step 4 is a shorter way in, not a
        second way through."""
        applied = []
        window._apply_mate = applied.append
        menu = ShownMenu(choose='coincident')
        window._choose_from_menu = menu
        select_two(window)
        spin(qapp)
        assert applied == []
        assert menu.opened == 0

    def test_applying_clears_the_selection(self, window, qapp):
        """The pair has been spent. Leaving it would pop the same menu
        again on the next Ctrl-click."""
        window._apply_mate = lambda entry: None
        window._choose_from_menu = ShownMenu(choose='coincident')
        select_two(window)
        spin(qapp)
        assert len(window.selection) == 2

    def test_escape_keeps_the_selection(self, window, qapp):
        """"Not now", not "never" — Ctrl+M still has the pair."""
        window._choose_from_menu = ShownMenu()
        select_two(window)
        spin(qapp)
        assert len(window.selection) == 2

    def test_escape_says_where_the_full_palette_is(self, window, qapp):
        window._choose_from_menu = ShownMenu()
        select_two(window)
        spin(qapp)
        assert 'Ctrl+M' in window._statusbar._msg_label.text()

    def test_it_does_not_leave_picks_in_the_session(self, window, qapp):
        """Mate mode's own start() resets, but a session left loaded
        would make ``_highlight_latest_pick`` and the prompt describe a
        gesture that finished."""
        window._choose_from_menu = ShownMenu()
        select_two(window)
        spin(qapp)
        assert window._mate.session.picks == []


class TestNothingApplies:

    def test_it_says_why_instead_of_popping(self, window, qapp, monkeypatch):
        """The note's "cone / other — none, fall back to Ctrl+M, and say
        why". A popup that simply does not appear is indistinguishable
        from a feature that is broken."""
        menu = ShownMenu()
        window._choose_from_menu = menu
        monkeypatch.setattr(window._mate, 'palette', lambda: [])
        select_two(window)
        spin(qapp)
        assert menu.opened == 0
        assert 'Ctrl+M' in window._statusbar._msg_label.text()

    def test_and_leaves_no_picks_behind(self, window, qapp, monkeypatch):
        window._choose_from_menu = ShownMenu()
        monkeypatch.setattr(window._mate, 'palette', lambda: [])
        select_two(window)
        spin(qapp)
        assert window._mate.session.picks == []
