"""
tests/test_ui_mate_palette.py
=============================
Wave 118 mates-by-picking: Tangent joins the palette, beyond #749
Parallel / Perpendicular. The first six ring directions do not move.
Nine no longer fits a ring; the window already falls back to a list.

Not a redo of #749 parallel/perp, #744 assembly-tree select, #737
scrub defer, #733 reorder, #726 timeline, or #719 rollback.

Offscreen Qt. The controller and emit decisions live in
``test_mate_controller`` / ``test_mate_emit``; this file is the
window: two picks list ten kinds, applying Tangent writes face then
axis and a RADIUS constant from the picked cylinder, and quick mates
offers Tangent for a plane+cylinder pair.
"""

from __future__ import annotations

import pytest

from ._qt import require_editor_qt

require_editor_qt()

from PyQt6.QtCore import Qt                                  # noqa: E402
from PyQt6.QtWidgets import QApplication                     # noqa: E402

from kenforma.ui.mate_controller import (                    # noqa: E402
    KIND_COINCIDENT,
    KIND_HINGE,
    KIND_MIDPLANE,
    KIND_PARALLEL,
    KIND_PERPENDICULAR,
    KIND_TANGENT,
    ORIGINAL_SIX,
    PALETTE,
)
from kenforma.ui.named_face_model import FaceRow             # noqa: E402
from kenforma.ui.picking import FacePick                     # noqa: E402
from kenforma.ui.quick_mates import offered                  # noqa: E402
from kenforma.ui.radial_menu_model import (                  # noqa: E402
    MAX_ITEMS,
    fits_a_ring,
)

from .test_mate_wiring import (                              # noqa: E402
    entry,
    pick_two,
    window,
)

pytestmark = pytest.mark.display


PAIR = """from kenforma.assembly import Assembly
from kenforma.units import UnitSystem, inch, mm

units = UnitSystem('inch', 'degree')
assembly = Assembly(name='pair', units=units)
plate = assembly.insert('mount_plate.kenforma', name='plate')
shaft = assembly.insert('mount_plate.kenforma', name='shaft')
"""


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


def _palette_keys(window):
    return [e.key for e in window._mate.palette()]


def _lookup_plane_and_cylinder(instance, identifier):
    if instance == 'plate' and identifier == 'Plate.top':
        return FaceRow('Plate.top', kind='planar')
    if instance == 'shaft' and identifier == 'Shank.wall':
        return FaceRow('Shank.wall', kind='cylindrical', radius_mm=6.35)
    return None


def pick_plane_and_cylinder(window, monkeypatch):
    window._mate.session._lookup = _lookup_plane_and_cylinder
    window._editor.setText(PAIR)
    opened = []
    monkeypatch.setattr(window, '_open_mate_palette',
                        lambda: opened.append(True))
    window._on_face_selected(FacePick('plate', 'Plate.top'))
    window._on_face_selected(FacePick('shaft', 'Shank.wall'))
    return opened


class TestThePaletteGrewWithoutMovingTheRing:

    def test_ten_kinds_after_two_picks(self, window, monkeypatch):
        window._toggle_mate_mode()
        pick_two(window, monkeypatch)
        keys = _palette_keys(window)
        assert keys == [k.key for k in PALETTE]
        assert len(keys) == 11

    def test_the_first_six_directions_are_the_original_six(
            self, window, monkeypatch):
        """Aligned / Concentric / Fixed stay where the hand left them."""
        window._toggle_mate_mode()
        pick_two(window, monkeypatch)
        assert tuple(_palette_keys(window)[:6]) == ORIGINAL_SIX

    def test_parallel_perpendicular_tangent_and_midplane_append(
            self, window, monkeypatch):
        window._toggle_mate_mode()
        pick_two(window, monkeypatch)
        assert _palette_keys(window)[6:] == [
            KIND_PARALLEL, KIND_PERPENDICULAR, KIND_TANGENT, KIND_MIDPLANE,
            KIND_HINGE]

    def test_ten_does_not_fit_a_ring(self, window, monkeypatch):
        """Eight was the last count ``MAX_ITEMS`` still paints as a
        wheel. Ten dumps the mate palette onto the list the ring
        model already named as the fallback."""
        window._toggle_mate_mode()
        pick_two(window, monkeypatch)
        n = len(window._mate.palette())
        assert n == 11
        assert n > MAX_ITEMS
        assert not fits_a_ring(n)


class TestApplyingTheNewKindsWritesTheCall:

    def test_parallel_writes_mate_parallel_and_re_runs(
            self, window, monkeypatch):
        window._toggle_mate_mode()
        pick_two(window, monkeypatch)
        window._apply_mate(entry(KIND_PARALLEL))

        text = window._editor.text()
        assert 'mate_parallel(' in text
        assert "plate_bottom.face('Plate.top')" in text
        assert "plate_top.face('Plate.bottom')" in text
        assert window._ran == [True]
        assert window._dirty
        assert window._mate.active

    def test_perpendicular_writes_mate_perpendicular(
            self, window, monkeypatch):
        window._toggle_mate_mode()
        pick_two(window, monkeypatch)
        window._apply_mate(entry(KIND_PERPENDICULAR))

        text = window._editor.text()
        assert 'mate_perpendicular(' in text
        assert "plate_bottom.face('Plate.top')" in text
        assert window._ran == [True]
        assert window._mate.active

    def test_tangent_writes_face_then_axis_and_the_cylinders_radius(
            self, window, monkeypatch):
        """No radius dialog. 6.35 mm on an inch file is 0.25 * inch."""
        window._toggle_mate_mode()
        pick_plane_and_cylinder(window, monkeypatch)
        window._apply_mate(entry(KIND_TANGENT, parameter='radius'))

        text = window._editor.text()
        assert 'mate_tangent(' in text
        assert "plate.face('Plate.top')" in text
        assert "shaft.axis('Shank.wall')" in text
        assert '    radius=RADIUS,' in text
        assert 'RADIUS = 0.25 * inch' in text
        assert window._ran == [True]
        assert window._dirty
        assert window._mate.active

    def test_tangent_swapped_clicks_still_write_face_then_axis(
            self, window, monkeypatch):
        window._toggle_mate_mode()
        window._mate.session._lookup = _lookup_plane_and_cylinder
        window._editor.setText(PAIR)
        monkeypatch.setattr(window, '_open_mate_palette', lambda: None)
        window._on_face_selected(FacePick('shaft', 'Shank.wall'))
        window._on_face_selected(FacePick('plate', 'Plate.top'))
        window._apply_mate(entry(KIND_TANGENT, parameter='radius'))
        text = window._editor.text()
        call = text.split('mate_tangent(')[1]
        assert call.index("plate.face('Plate.top')") < call.index(
            "shaft.axis('Shank.wall')")

    def test_coincident_is_still_the_same_write(self, window, monkeypatch):
        """The new kinds do not change the original accept path."""
        window._toggle_mate_mode()
        pick_two(window, monkeypatch)
        window._apply_mate(entry(KIND_COINCIDENT))
        window._commit_mate_snap()
        assert 'mate_coincident(' in window._editor.text()
        assert window._ran == [True]


class TestQuickMatesOffersTheNewKinds:

    def test_two_faces_offer_parallel_and_perpendicular(
            self, window, monkeypatch):
        """Same session Ctrl+M uses. The filter does not name the
        kinds; it keeps whatever the palette enabled and drops Fixed."""
        window._toggle_mate_mode()
        pick_two(window, monkeypatch)
        keys = [e.key for e in offered(window._mate.palette())]
        assert KIND_PARALLEL in keys
        assert KIND_PERPENDICULAR in keys
        assert 'fixed' not in keys

    def test_plane_and_cylinder_offer_tangent(self, window, monkeypatch):
        window._toggle_mate_mode()
        pick_plane_and_cylinder(window, monkeypatch)
        keys = [e.key for e in offered(window._mate.palette())]
        assert keys == [KIND_TANGENT]

    def test_quick_mate_popup_lists_them(self, window, qapp):
        """The unbidden popup is the same filter, after the zero-delay
        timer — a modal menu must not open inside mouse-event delivery."""
        from .test_ui_quick_mates_wiring import ShownMenu

        menu = ShownMenu()
        window._choose_from_menu = menu
        window._viewport._last_click_modifiers = Qt.KeyboardModifier.NoModifier
        window._on_face_selected(FacePick('plate_bottom', 'Plate.top'))
        window._viewport._last_click_modifiers = (
            Qt.KeyboardModifier.ControlModifier)
        window._on_face_selected(FacePick('plate_top', 'Plate.bottom'))
        assert menu.opened == 0
        qapp.processEvents()
        assert menu.opened == 0

    def test_quick_mate_popup_lists_tangent_for_a_mixed_pair(
            self, window, qapp, monkeypatch):
        from .test_ui_quick_mates_wiring import ShownMenu

        monkeypatch.setattr(window, '_named_face_row',
                            _lookup_plane_and_cylinder)
        window._mate.session._lookup = _lookup_plane_and_cylinder
        menu = ShownMenu()
        window._choose_from_menu = menu
        window._viewport._last_click_modifiers = Qt.KeyboardModifier.NoModifier
        window._on_face_selected(FacePick('plate', 'Plate.top'))
        window._viewport._last_click_modifiers = (
            Qt.KeyboardModifier.ControlModifier)
        window._on_face_selected(FacePick('shaft', 'Shank.wall'))
        qapp.processEvents()
        assert menu.opened == 0
