"""
The wheel menu's three consumers — display tier.

The ring itself is tested in ``tests/test_ui_radial_menu.py`` and its
geometry without Qt in ``tests/test_ui_radial_menu_model.py``. What is
left is the wiring: that a right-click reaches it, that the entries
offered match the situation, and that choosing one does the thing.

Nothing here opens a real ring. ``popup`` runs a local event loop, and a
test that spins one offscreen hangs when something is wrong instead of
failing — so the tests drive the entries and the dispatch directly, and
``tests/test_ui_radial_menu.py`` covers the gesture itself.
"""

from __future__ import annotations

import pytest

from ._qt import require_editor_qt

require_editor_qt()

from PyQt6.QtCore import QEvent, QPoint, Qt                  # noqa: E402
from PyQt6.QtGui import QContextMenuEvent                    # noqa: E402
from PyQt6.QtWidgets import QApplication                     # noqa: E402

from kenforma.ui.drawing_preview import DrawingPreviewPanel  # noqa: E402
from kenforma.ui.drawing_preview_controller import (         # noqa: E402
    SHEET_ACTUAL_SIZE, SHEET_COPY_SNIPPET, SHEET_DRAG_DIMENSION,
    SHEET_EXPORT_PDF, SHEET_EXPORT_SVG, SHEET_FIT, SHEET_MOVE_VIEWS,
    SHEET_RERENDER, SHEET_SHOW_3D, SHEET_SHOW_PART_3D, SHEET_SUGGEST,
    SHEET_ZOOM_VIEW, DrawingRenderResult,
)
from kenforma.ui.mainwindow import KenformaMainWindow        # noqa: E402
from kenforma.ui.radial_menu_model import RadialItem         # noqa: E402
from kenforma.ui.viewport import KenformaViewport            # noqa: E402
from ._ui_window import closing

from .test_mate_wiring import (                              # noqa: E402
    FakeAssembly, FakeResult, FakeSolve,
)
from .test_ui_view_drag_wiring import (                      # noqa: E402
    BRACKET_TOP, SHEET_SVG, fake_drawing,
)

pytestmark = pytest.mark.display


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


@pytest.fixture(autouse=True)
def no_real_ring(monkeypatch):
    """Never open an actual ring in this file.

    ``popup`` runs a local event loop, so a real one offscreen hangs the
    run instead of failing it — and the first version of this file did
    exactly that, because the panel connects its own right-click to
    ``_open_ring``. Every test here records the call and answers None;
    the ones that need a choice re-patch on top. The gesture itself is
    covered in ``tests/test_ui_radial_menu.py``, without a loop.
    """
    from kenforma.ui import radial_menu

    opened = []
    monkeypatch.setattr(
        radial_menu, 'popup',
        lambda entries, at, parent=None: opened.append((list(entries), at)))
    return opened


_SHEET_KEYS = {
    SHEET_ACTUAL_SIZE, SHEET_COPY_SNIPPET, SHEET_DRAG_DIMENSION,
    SHEET_EXPORT_PDF, SHEET_EXPORT_SVG, SHEET_FIT, SHEET_MOVE_VIEWS,
    SHEET_RERENDER, SHEET_SHOW_3D, SHEET_SHOW_PART_3D, SHEET_SUGGEST,
    SHEET_ZOOM_VIEW,
}


def keys(entries):
    return [str(getattr(e, 'key', '')) for e in entries]


def _sheet_menu_ok(found):
    """A hit may land on the sheet, a view, or a dimension. Each list
    is at most eight, and every key is one the sheet menu owns."""
    assert 2 <= len(found) <= 8
    assert set(found) <= _SHEET_KEYS


def by_key(entries, key):
    return next(e for e in entries if getattr(e, 'key', None) == key)


# ── The drawing preview ───────────────────────────────────────────────────────

@pytest.fixture
def panel(qapp):
    p = DrawingPreviewPanel()
    p.resize(900, 600)
    yield p
    p.close()


def rendered(drawing=None):
    return DrawingRenderResult(ok=True, svg_text=SHEET_SVG, drawing=drawing)


def test_a_right_click_on_the_sheet_opens_a_ring(panel, no_real_ring):
    """All the way through: the event reaches the panel and the panel
    asks for a ring with the sheet's own entries in it."""
    panel.show_result(rendered(fake_drawing(BRACKET_TOP)))
    seen = []
    panel._view.menu_requested.connect(seen.append)

    at = QPoint(120, 90)
    panel._view.contextMenuEvent(QContextMenuEvent(
        QContextMenuEvent.Reason.Mouse, at,
        panel._view.viewport().mapToGlobal(at)))

    assert len(seen) == 1
    assert len(no_real_ring) == 1
    entries, _ = no_real_ring[0]
    _sheet_menu_ok(keys(entries))


def test_the_sheet_ring_offers_the_sheet_actions(panel):
    panel.show_result(rendered(fake_drawing(BRACKET_TOP)))
    panel._view._context_scene_pos = None
    found = keys(panel.menu_entries())
    assert found[0] == SHEET_MOVE_VIEWS
    assert SHEET_FIT in found and SHEET_ACTUAL_SIZE in found
    _sheet_menu_ok(found)


def test_move_views_is_disabled_with_a_reason_when_nothing_can_move(panel):
    """Disabled, not dropped: a ring teaches directions, and a menu
    whose items move with the situation teaches nothing."""
    panel.show_result(rendered())               # ok, but no Drawing behind it
    entry = by_key(panel.menu_entries(), SHEET_MOVE_VIEWS)
    assert entry.enabled is False
    assert 'F5' in entry.tooltip


def test_move_views_reads_as_checked_while_it_is_on(panel):
    panel.show_result(rendered(fake_drawing(BRACKET_TOP)))
    assert by_key(panel.menu_entries(), SHEET_MOVE_VIEWS).checked is False
    panel.set_move_mode(True)
    assert by_key(panel.menu_entries(), SHEET_MOVE_VIEWS).checked is True


def test_choosing_move_views_toggles_the_mode(panel):
    panel.show_result(rendered(fake_drawing(BRACKET_TOP)))
    panel.choose(SHEET_MOVE_VIEWS)
    assert panel.move_mode is True
    panel.choose(SHEET_MOVE_VIEWS)
    assert panel.move_mode is False


def test_choosing_actual_size_resets_the_zoom(panel):
    """Actual size is ``one_to_one_scale()``, from the screen physicalSize.

    That scale is 1.0 only when the platform reports no physical size
    (offscreen). A real display's millimetres are not a unit transform.
    """
    panel.show_result(rendered(fake_drawing(BRACKET_TOP)))
    panel._view.scale(2.0, 2.0)
    panel.choose(SHEET_ACTUAL_SIZE)
    assert panel._view.transform().m11() == pytest.approx(
        panel._view.one_to_one_scale())


def test_choosing_fit_changes_the_zoom_from_actual_size(panel):
    """Fit leaves actual size. Compare against ``one_to_one_scale()``.

    Same physicalSize dependence as actual size: 1.0 only when the
    platform reports no physical size.
    """
    panel.show_result(rendered(fake_drawing(BRACKET_TOP)))
    panel.choose(SHEET_ACTUAL_SIZE)
    panel.choose(SHEET_FIT)
    assert panel._view.transform().m11() != pytest.approx(
        panel._view.one_to_one_scale())


def test_an_unknown_key_does_nothing_rather_than_raising(panel):
    panel.show_result(rendered(fake_drawing(BRACKET_TOP)))
    panel.choose('not_a_key')
    assert panel.move_mode is False


# ── The 3D viewport ───────────────────────────────────────────────────────────

def test_a_right_click_on_the_gl_widget_becomes_a_signal(qapp):
    """An event filter, not a contextMenuEvent override: ui/gl/ is the
    GPU seat's directory and this needs no change to it.

    A *click* — press and release inside the dead zone — since U2 split
    the right button three ways. It is no longer Qt's own ContextMenu
    event, which fires on the press and is now suppressed: that event
    arriving while the same press was already panning was half of the
    defect Andrew reported.
    """
    from PyQt6.QtCore import QPointF
    from PyQt6.QtGui import QMouseEvent

    viewport = KenformaViewport()
    try:
        gl = viewport._gl_widget
        if gl is None:                          # pragma: no cover
            pytest.skip('no GL widget on this build')

        seen = []
        viewport.viewport_menu_requested.connect(seen.append)
        at = QPointF(40.0, 30.0)

        def press_or_release(kind):
            return QMouseEvent(kind, at,
                               QPointF(gl.mapToGlobal(at.toPoint())),
                               Qt.MouseButton.RightButton,
                               Qt.MouseButton.RightButton,
                               Qt.KeyboardModifier.NoModifier)

        assert viewport.eventFilter(
            gl, press_or_release(QEvent.Type.MouseButtonPress)) is True
        assert seen == [], 'the menu opened on the press, not the click'
        assert viewport.eventFilter(
            gl, press_or_release(QEvent.Type.MouseButtonRelease)) is True
        assert len(seen) == 1
    finally:
        viewport.deleteLater()


def test_qts_own_context_menu_event_is_swallowed(qapp):
    """Turned off by policy, and swallowed here as well: a platform that
    sent one anyway would open a second menu behind the first."""
    viewport = KenformaViewport()
    try:
        gl = viewport._gl_widget
        if gl is None:                          # pragma: no cover
            pytest.skip('no GL widget on this build')
        seen = []
        viewport.viewport_menu_requested.connect(seen.append)
        at = QPoint(40, 30)
        handled = viewport.eventFilter(gl, QContextMenuEvent(
            QContextMenuEvent.Reason.Mouse, at, gl.mapToGlobal(at)))
        assert handled is True
        assert seen == []
    finally:
        viewport.deleteLater()


def test_another_widgets_context_menu_is_left_alone(qapp):
    viewport = KenformaViewport()
    try:
        seen = []
        viewport.viewport_menu_requested.connect(seen.append)
        at = QPoint(5, 5)
        viewport.eventFilter(viewport, QContextMenuEvent(
            QContextMenuEvent.Reason.Mouse, at, viewport.mapToGlobal(at)))
        assert seen == []
    finally:
        viewport.deleteLater()


def test_a_plain_event_is_not_mistaken_for_a_menu(qapp):
    viewport = KenformaViewport()
    try:
        seen = []
        viewport.viewport_menu_requested.connect(seen.append)
        viewport.eventFilter(viewport._gl_widget,
                             QEvent(QEvent.Type.MouseMove))
        assert seen == []
    finally:
        viewport.deleteLater()


# ── What the viewport ring offers ─────────────────────────────────────────────

@pytest.fixture
def window(qapp):
    w = KenformaMainWindow()
    yield w
    closing(w, destroy=True)


@pytest.fixture
def assembly_window(window):
    window._mate_result = FakeResult(assembly_solve_result=FakeSolve())
    window._mate_result.assembly = FakeAssembly()
    return window


def test_mate_mode_needs_an_assembly_and_says_so(window):
    entry = by_key(window._viewport_ring_entries(), 'mate_mode')
    assert entry.enabled is False
    assert 'F5' in entry.tooltip


def test_mate_mode_is_offered_once_there_is_an_assembly(assembly_window):
    entry = by_key(assembly_window._viewport_ring_entries(), 'mate_mode')
    assert entry.enabled is True
    assert entry.checked is False


def test_mate_mode_reads_as_checked_while_it_is_on(assembly_window):
    assembly_window._mate.start()
    assert by_key(assembly_window._viewport_ring_entries(),
                  'mate_mode').checked is True


def test_the_instance_actions_go_live_without_the_ring_changing_shape(
        assembly_window):
    """**Changed in U2 step 5.** They used to *join* the ring when a
    part was picked, which is what made the ring 2 items or 4. Now they
    are always there and picking a part turns them on, so no direction
    moves."""
    before = keys(assembly_window._viewport_ring_entries())
    dark = next(e for e in assembly_window._viewport_ring_entries()
                if e.key == 'toggle_transparency')
    assert not dark.enabled
    assert dark.tooltip == 'Click a part first'

    assembly_window._on_part_selected('plate_top')
    after = keys(assembly_window._viewport_ring_entries())
    assert after == before                      # the shape did not change
    live = next(e for e in assembly_window._viewport_ring_entries()
                if e.key == 'toggle_transparency')
    assert live.enabled


def test_the_ring_stays_within_the_counts_a_ring_suits(assembly_window):
    from kenforma.ui.radial_menu_model import MAX_ITEMS, MIN_ITEMS

    assembly_window._on_part_selected('plate_top')
    count = len(assembly_window._viewport_ring_entries())
    assert MIN_ITEMS <= count <= MAX_ITEMS


def test_a_selection_the_run_does_not_have_leaves_them_dark(assembly_window):
    """**Changed in U2 step 5**: the ring keeps its six directions, and
    a name the run does not have simply does not light the two that
    need an instance."""
    assembly_window._on_part_selected('a_part_that_left')
    entry = next(e for e in assembly_window._viewport_ring_entries()
                 if e.key == 'open')
    assert not entry.enabled


# ── Acting on a choice ────────────────────────────────────────────────────────

def test_choosing_mate_mode_turns_it_on_and_off(assembly_window):
    assembly_window._act_on_viewport_entry(RadialItem('mate_mode', 'Mate'))
    assert assembly_window._mate.active is True
    assembly_window._act_on_viewport_entry(RadialItem('mate_mode', 'Mate'))
    assert assembly_window._mate.active is False


def test_choosing_mate_mode_keeps_the_menu_entry_in_step(assembly_window):
    """The View menu's checkmark and the ring are the same state."""
    assembly_window._act_on_viewport_entry(RadialItem('mate_mode', 'Mate'))
    assert assembly_window._mate_action.isChecked() is True


def test_choosing_named_faces_toggles_the_dock(window):
    """isHidden, not isVisible: a child of a window nobody has shown
    reports isVisible() False however it was configured, so a toggle
    built on that reads the wrong state before the first show()."""
    dock = window._named_face_dock
    before = window._dock_is_open(dock)
    window._act_on_viewport_entry(RadialItem('named_faces', 'Named faces'))
    assert window._dock_is_open(dock) is not before
    window._act_on_viewport_entry(RadialItem('named_faces', 'Named faces'))
    assert window._dock_is_open(dock) is before


def test_the_named_faces_entry_reads_the_docks_real_state(window):
    window._named_face_dock.setVisible(False)
    assert by_key(window._viewport_ring_entries(),
                  'named_faces').checked is False
    window._named_face_dock.setVisible(True)
    assert by_key(window._viewport_ring_entries(),
                  'named_faces').checked is True


def test_choosing_transparent_goes_through_the_shared_action(assembly_window):
    from kenforma.ui.assembly_actions import (
        ACTION_TOGGLE_TRANSPARENCY, is_transparent,
    )

    assembly_window._on_part_selected('plate_top')
    instance = assembly_window._selected_instance()
    assert instance is not None
    assert is_transparent(instance) is False

    assembly_window._act_on_viewport_entry(
        RadialItem(ACTION_TOGGLE_TRANSPARENCY, 'Transparent'))
    assert is_transparent(instance) is True


def test_an_action_with_nothing_selected_does_nothing(assembly_window):
    from kenforma.ui.assembly_actions import ACTION_TOGGLE_TRANSPARENCY

    assembly_window._act_on_viewport_entry(
        RadialItem(ACTION_TOGGLE_TRANSPARENCY, 'Transparent'))
    assert assembly_window._selected_instance() is None


def test_an_unknown_key_is_ignored(assembly_window):
    assembly_window._act_on_viewport_entry(RadialItem('nonsense', 'X'))
    assert assembly_window._mate.active is False


# ── The mate palette: filtered list, not the ring ─────────────────────────────

def test_the_palette_lists_only_enabled_kinds(
        assembly_window, monkeypatch):
    """Ctrl+M lists the kinds the session enabled. The ring is not opened.

    Two planar faces: the axis mates and tangent are refused, so they
    are not grey rows on the list. They stay under the disclosure.
    """
    from PyQt6.QtWidgets import QMenu

    from kenforma.ui import radial_menu
    from kenforma.ui.mate_picker import WHY_NOT_LABEL
    from kenforma.ui.named_face_model import FaceRow
    from kenforma.ui.picking import FacePick

    ringed = []
    monkeypatch.setattr(radial_menu, 'popup',
                        lambda entries, where, parent=None: ringed.append(True))

    def planar(_instance, identifier):
        return FaceRow(identifier, kind='planar')

    assembly_window._mate.session._lookup = planar
    applied = []
    monkeypatch.setattr(assembly_window, '_apply_mate', applied.append)
    assembly_window._mate.start()
    assembly_window._mate.pick(FacePick('plate_bottom', 'Plate.top'))
    assembly_window._mate.pick(FacePick('plate_top', 'Plate.bottom'))

    opened = {}

    def fake_exec(self, *args, **kwargs):
        opened['menu'] = self
        for action, entry in self._mate_choices.items():
            if entry.key == 'coincident':
                return action
        return None

    monkeypatch.setattr(QMenu, 'exec', fake_exec, raising=False)
    assembly_window._open_mate_palette()

    menu = opened['menu']
    keys = [entry.key for entry in menu._mate_choices.values()]
    assert ringed == []
    assert 'coincident' in keys
    assert 'aligned' not in keys
    assert 'tangent' not in keys
    assert all(action.isEnabled() for action in menu._mate_choices)
    why = menu.findChild(QMenu, 'matePickerWhyNot')
    assert why is not None
    assert why.menuAction().text() == WHY_NOT_LABEL
    assert why.menuAction() not in menu._mate_choices
    assert any('Aligned' in action.text() for action in why.actions())
    assert all(not action.isEnabled() for action in why.actions())
    assert applied and applied[0].key == 'coincident'


def test_the_palette_hands_back_its_own_entry_not_the_ring_item(
        assembly_window, monkeypatch):
    """The caller dispatches on PaletteEntry — a menu that returned
    something else would push conversion into every consumer."""
    from PyQt6.QtWidgets import QMenu

    from kenforma.ui.mate_controller import PaletteEntry
    from kenforma.ui.named_face_model import FaceRow
    from kenforma.ui.picking import FacePick

    def planar(_instance, identifier):
        return FaceRow(identifier, kind='planar')

    assembly_window._mate.session._lookup = planar

    def fake_exec(self, *args, **kwargs):
        return next(action for action, entry in self._mate_choices.items()
                    if entry.key == 'distance')

    monkeypatch.setattr(QMenu, 'exec', fake_exec, raising=False)
    applied = []
    monkeypatch.setattr(assembly_window, '_apply_mate', applied.append)
    assembly_window._mate.start()
    assembly_window._mate.pick(FacePick('plate_bottom', 'Plate.top'))
    assembly_window._mate.pick(FacePick('plate_top', 'Plate.bottom'))

    assembly_window._open_mate_palette()

    assert isinstance(applied[0], PaletteEntry)
    assert applied[0].parameter == 'distance'


def test_dismissing_the_list_leaves_the_picks_alone(assembly_window,
                                                    monkeypatch):
    """Escape on the filtered list is not-now, not never."""
    from PyQt6.QtWidgets import QMenu

    from kenforma.ui.picking import FacePick

    said = []
    monkeypatch.setattr(assembly_window._statusbar, 'show_message',
                        said.append)
    monkeypatch.setattr(QMenu, 'exec', lambda self, *a, **k: None,
                        raising=False)
    assembly_window._mate.start()
    assembly_window._mate.pick(FacePick('plate_bottom', 'Plate.top'))
    assembly_window._mate.pick(FacePick('plate_top', 'Plate.bottom'))

    assembly_window._open_mate_palette()

    assert assembly_window._mate.ready is True
    assert said and 'selected' in said[-1]


def test_a_ring_is_not_opened_at_all_when_the_flag_is_off(assembly_window,
                                                          monkeypatch,
                                                          no_real_ring):
    """The QMenu path stays reachable for one release, so the flag must
    genuinely bypass the ring rather than merely style it.

    QMenu.exec also runs a local event loop, so it is replaced too —
    what is asserted is which of the two was reached."""
    from PyQt6.QtWidgets import QMenu

    monkeypatch.setenv('KENFORMA_RADIAL_MENU', '0')
    shown = []
    monkeypatch.setattr(QMenu, 'exec',
                        lambda self, *a: shown.append(True), raising=False)

    assembly_window._choose_from_ring(
        [RadialItem('a', 'A'), RadialItem('b', 'B')],
        at=QPoint(10, 10))

    assert no_real_ring == []
    assert shown == [True]


def test_an_empty_entry_list_opens_nothing(assembly_window):
    assert assembly_window._choose_from_ring([], at=QPoint(10, 10)) is None


def test_the_ring_is_placed_where_the_caller_says(assembly_window,
                                                  no_real_ring):
    assembly_window._choose_from_ring(
        [RadialItem('a', 'A'), RadialItem('b', 'B')], at=QPoint(321, 123))
    _, at = no_real_ring[0]
    assert (at.x(), at.y()) == (321, 123)


def test_the_viewport_ring_opens_where_the_click_landed(assembly_window,
                                                        no_real_ring):
    assembly_window._open_viewport_ring(QPoint(640, 480))
    _, at = no_real_ring[0]
    assert (at.x(), at.y()) == (640, 480)


def test_the_panels_ring_is_not_opened_when_the_flag_is_off(panel,
                                                            monkeypatch,
                                                            no_real_ring):
    monkeypatch.setenv('KENFORMA_RADIAL_MENU', '0')
    panel.show_result(rendered(fake_drawing(BRACKET_TOP)))
    panel._open_ring(QPoint(10, 10))
    assert no_real_ring == []
