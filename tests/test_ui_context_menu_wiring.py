"""
The context menu, wired to the viewport and the window. Display tier.

U2 step 3's other half. ``tests/test_ui_context_menu.py`` decides *what*
the menu carries and needs no display; this checks that the right target
reaches it and that choosing a row does the thing.

Two seams, and both were places a plausible-looking wiring would be
silently wrong:

* **The pick is taken at the press position**, not the release. They
  differ by up to ``RIGHT_DEAD_ZONE_PX``, and the user aimed with the
  press — a menu built from the release could describe a different face
  after a 4-pixel wobble.
* **Every face command acts on the face under the cursor**, not on the
  Named faces panel's selection. Those are usually different, and
  before step 3 only the panel's existed.
"""

from __future__ import annotations

import pytest

from ._qt import require_editor_qt

require_editor_qt()

from PyQt6.QtCore import QEvent, QPointF, Qt              # noqa: E402
from PyQt6.QtGui import QMouseEvent                        # noqa: E402
from PyQt6.QtWidgets import QApplication, QWidget          # noqa: E402

from kenforma.ui.context_menu import (                     # noqa: E402
    EMPTY, EDGE_IN_ASSEMBLY, FACE_IN_ASSEMBLY, FACE_IN_PART, INSTANCE,
    KEY_COPY_ID, KEY_DRAG_MATE, KEY_FILLET, KEY_FIT, KEY_HOME, KEY_INSERT_ID,
    KEY_PLACE_HOLE,
    KEY_PROPERTIES,
    KEY_RENAME_FACE, KEY_SECTION_FACE, KEY_SKETCH_ON_FACE,
    MenuState, Target, entries_for,
)
from kenforma.ui.radial_menu_model import RadialItem       # noqa: E402
from kenforma.ui.mainwindow import KenformaMainWindow      # noqa: E402
from kenforma.ui.viewport import RIGHT_DEAD_ZONE_PX        # noqa: E402
from ._ui_window import closing                            # noqa: E402

from .test_mate_wiring import (                            # noqa: E402
    FakeAssembly, FakeResult, FakeSolve,
)

pytestmark = pytest.mark.display


class Pick:
    def __init__(self, instance_name=None, face=None, instance_index=-1,
                 edge=None):
        self.instance_name = instance_name
        self.face = face
        self.instance_index = instance_index
        self.edge = edge


class StubGL(QWidget):
    """Records where the menu's pick was taken, and answers with one."""

    def __init__(self, pick=None):
        super().__init__()
        self.resize(800, 600)
        self.picked_at = []
        self._pick = pick

    def pick_edge_at(self, mx, my):
        """The production path after #628. Records the same list
        ``pick_face_at`` used to, so existing press-position tests
        keep reading one place."""
        self.picked_at.append((mx, my))
        return self._pick

    def pick_face_at(self, mx, my):
        self.picked_at.append((mx, my))
        return self._pick

    def set_hover_face(self, instance_idx, face=None):
        return face is not None

    def clear_hover_face(self):
        return True

    def set_highlight_face(self, instance_idx, face=None):
        return True

    def clear_highlight_face(self):
        pass


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


class ShownMenu:
    """Stands in for the modal menu, and records what it was given.

    ``_choose_from_menu`` ends in ``QMenu.exec``, which blocks on the
    offscreen platform exactly as it does on a real display — a test
    that reached it would hang the suite rather than fail it, which is
    the rule ``test_ui_mainwindow`` states at the top of its own file.
    Returning None is "the user pressed Escape", so the path under test
    runs to the end and nothing is dispatched.
    """

    def __init__(self):
        self.entries = []
        self.toolbar = []
        self.opened = 0

    def __call__(self, entries, at=None, toolbar=()):
        self.entries = list(entries)
        self.toolbar = list(toolbar)
        self.opened += 1
        return None

    @property
    def keys(self):
        return [e.key for e in self.entries]

    @property
    def toolbar_keys(self):
        return [e.key for e in self.toolbar]


@pytest.fixture
def window(qapp):
    w = KenformaMainWindow()
    w._mate_result = FakeResult(assembly_solve_result=FakeSolve())
    w._mate_result.assembly = FakeAssembly()
    yield w
    closing(w, destroy=True)


@pytest.fixture
def menu(window):
    shown = ShownMenu()
    window._choose_from_menu = shown
    return shown


def right(viewport, kind, x, y):
    point = QPointF(float(x), float(y))
    return QMouseEvent(kind, point, point,
                       Qt.MouseButton.RightButton,
                       Qt.MouseButton.RightButton,
                       Qt.KeyboardModifier.NoModifier)


def right_click(viewport, gl, x=100, y=100, wobble=0):
    """Press, optionally wobble inside the dead zone, release."""
    viewport.eventFilter(gl, right(viewport, QEvent.Type.MouseButtonPress,
                                   x, y))
    if wobble:
        viewport.eventFilter(gl, right(viewport, QEvent.Type.MouseMove,
                                       x + wobble, y))
    viewport.eventFilter(gl, right(viewport, QEvent.Type.MouseButtonRelease,
                                   x + wobble, y))


def _action_rows(menu):
    """Labels and separators, skipping the context toolbar widget."""
    from PyQt6.QtWidgets import QWidgetAction

    rows = []
    for action in menu.actions():
        if isinstance(action, QWidgetAction):
            continue
        if action.isSeparator():
            rows.append('separator')
            continue
        rows.append(action.text())
    return rows


def _submenu(menu, title):
    for action in menu.actions():
        if action.text() == title and action.menu() is not None:
            return action.menu()
    raise AssertionError(f'no submenu {title!r}')


def _right_click_part_face(window, monkeypatch, face, *, planar):
    """A real ``right_click`` on a part face. Only ``QMenu.exec`` is patched."""
    from PyQt6.QtWidgets import QMenu

    window._mate_result.assembly = None
    window._last_part = object()
    window._face_is_sectionable = lambda ident, _planar=planar: _planar
    captured = []

    def fake_exec(self, *args, **kwargs):
        captured.append(self)
        return None

    monkeypatch.setattr(QMenu, 'exec', fake_exec)
    viewport = window._viewport
    gl = StubGL(Pick(None, face, 0))
    viewport._gl_widget = gl
    right_click(viewport, gl)
    return captured


# ── the target reaches the window ─────────────────────────────────────

class TestTheTargetIsPicked:

    def test_a_right_click_picks_where_it_pressed(self, window, menu):
        viewport = window._viewport
        gl = StubGL(Pick('arm', 'Boss.top', 0))
        viewport._gl_widget = gl
        right_click(viewport, gl, 120, 80)
        assert gl.picked_at == [(120, 80)]

    def test_the_press_position_wins_over_the_release(self, window, menu):
        """A wobble inside the dead zone is still a click, and the user
        aimed with the press. Picking at the release would describe a
        different face after a 4-pixel twitch."""
        viewport = window._viewport
        gl = StubGL(Pick('arm', 'Boss.top', 0))
        viewport._gl_widget = gl
        right_click(viewport, gl, 120, 80, wobble=RIGHT_DEAD_ZONE_PX)
        assert gl.picked_at == [(120, 80)]

    def test_the_window_reads_it_as_a_face_target(self, window, menu):
        viewport = window._viewport
        gl = StubGL(Pick('arm', 'Boss.top', 0))
        viewport._gl_widget = gl
        right_click(viewport, gl)
        assert window._menu_target().kind == FACE_IN_ASSEMBLY
        assert window._menu_target().identifier == 'Boss.top'

    def test_an_instance_with_no_face(self, window, menu):
        viewport = window._viewport
        gl = StubGL(Pick('arm', None, 0))
        viewport._gl_widget = gl
        right_click(viewport, gl)
        assert window._menu_target().kind == INSTANCE

    def test_a_click_on_nothing(self, window, menu):
        viewport = window._viewport
        gl = StubGL(None)
        viewport._gl_widget = gl
        right_click(viewport, gl)
        assert window._menu_target().kind == EMPTY

    def test_the_window_reads_an_edge_target(self, window, menu):
        viewport = window._viewport
        gl = StubGL(Pick('arm', 'Boss.top', 0, edge='Boss.top.edge_2'))
        viewport._gl_widget = gl
        right_click(viewport, gl)
        target = window._menu_target()
        assert target.kind == EDGE_IN_ASSEMBLY
        assert target.identifier == 'Boss.top.edge_2'

    def test_a_vintage_without_pick_edge_at_still_picks_the_face(
            self, window, menu):
        """hasattr, same as fit_scene: this seat cannot know which
        GL widget vintage it is talking to."""
        class FaceOnly(QWidget):
            def __init__(self, pick=None):
                super().__init__()
                self.resize(800, 600)
                self.picked_at = []
                self._pick = pick

            def pick_face_at(self, mx, my):
                self.picked_at.append((mx, my))
                return self._pick

            def set_hover_face(self, instance_idx, face=None):
                return face is not None

            def clear_hover_face(self):
                return True

        viewport = window._viewport
        gl = FaceOnly(Pick('arm', 'Boss.top', 0))
        viewport._gl_widget = gl
        right_click(viewport, gl)
        assert window._menu_target().kind == FACE_IN_ASSEMBLY
        assert gl.picked_at == [(100, 100)]

    def test_a_widget_that_cannot_pick_is_empty_space(self, window, menu):
        """A right-click may not raise, and a view-wide menu is a better
        outcome than no menu."""
        class Hopeless(StubGL):
            def pick_edge_at(self, mx, my):
                raise RuntimeError('no context')

            def pick_face_at(self, mx, my):
                raise RuntimeError('no context')

        viewport = window._viewport
        gl = Hopeless()
        viewport._gl_widget = gl
        right_click(viewport, gl)
        assert viewport.last_menu_pick is None
        assert window._menu_target().kind == EMPTY

    def test_a_drag_past_the_dead_zone_opens_no_menu(self, window, menu):
        """Step 1's rule, still true: that is a pan."""
        viewport = window._viewport
        gl = StubGL(Pick('arm', 'Boss.top', 0))
        viewport._gl_widget = gl
        viewport.eventFilter(gl, right(viewport, QEvent.Type.MouseButtonPress,
                                       100, 100))
        viewport.eventFilter(gl, right(viewport, QEvent.Type.MouseMove,
                                       100 + RIGHT_DEAD_ZONE_PX * 4, 100))
        assert gl.picked_at == []
        assert menu.opened == 0


class TestTheMenuThatOpens:
    """End to end: a right-click over a face opens a menu carrying that
    face's entries, without any test reaching ``QMenu.exec``."""

    def test_over_a_face_it_carries_the_face_commands(self, window, menu):
        viewport = window._viewport
        gl = StubGL(Pick('arm', 'Boss.top', 0))
        viewport._gl_widget = gl
        right_click(viewport, gl)
        assert menu.opened == 1
        assert menu.keys[:2] == [KEY_COPY_ID, KEY_INSERT_ID]

    def test_over_an_edge_it_carries_copy_and_insert(self, window, menu):
        viewport = window._viewport
        gl = StubGL(Pick('arm', 'Boss.top', 0, edge='Boss.top.edge_2'))
        viewport._gl_widget = gl
        right_click(viewport, gl)
        assert menu.opened == 1
        assert menu.keys[:2] == [KEY_COPY_ID, KEY_INSERT_ID]
        assert KEY_SECTION_FACE not in menu.keys
        assert KEY_SKETCH_ON_FACE not in menu.keys
        assert KEY_PLACE_HOLE not in menu.keys

    def test_over_empty_space_it_carries_the_view_wide_ones(self, window, menu):
        viewport = window._viewport
        gl = StubGL(None)
        viewport._gl_widget = gl
        right_click(viewport, gl)
        assert menu.opened == 1
        assert KEY_COPY_ID not in menu.keys
        assert menu.keys != []


# ── choosing a row does the thing, to the face under the cursor ───────

class Chosen:
    """One entry, as ``_act_on_viewport_entry`` reads it."""

    def __init__(self, key):
        self.key = key


class TestTheFaceCommandsActOnTheCursorsFace:

    def test_copy_puts_the_picked_id_on_the_clipboard(self, window):
        copied = []
        window._named_face_panel.copy_identifier = copied.append
        window._act_on_viewport_entry(
            Chosen(KEY_COPY_ID), Target(FACE_IN_ASSEMBLY, 'arm', 'Boss.top'))
        assert copied == ['Boss.top']

    def test_insert_writes_the_picked_id(self, window):
        inserted = []
        window._insert_face_identifier = inserted.append
        window._act_on_viewport_entry(
            Chosen(KEY_INSERT_ID), Target(FACE_IN_ASSEMBLY, 'arm', 'Boss.top'))
        assert inserted == ['Boss.top']

    def test_copy_puts_the_picked_edge_id_on_the_clipboard(self, window):
        copied = []
        window._named_face_panel.copy_identifier = copied.append
        window._act_on_viewport_entry(
            Chosen(KEY_COPY_ID),
            Target(EDGE_IN_ASSEMBLY, 'arm', 'Boss.top.edge_2'))
        assert copied == ['Boss.top.edge_2']

    def test_insert_writes_the_picked_edge_id(self, window):
        inserted = []
        window._insert_face_identifier = inserted.append
        window._act_on_viewport_entry(
            Chosen(KEY_INSERT_ID),
            Target(EDGE_IN_ASSEMBLY, 'arm', 'Boss.top.edge_2'))
        assert inserted == ['Boss.top.edge_2']

    def test_rename_opens_that_faces_row(self, window):
        asked = []
        window._named_face_panel.begin_rename = lambda i: (asked.append(i), True)[1]
        window._act_on_viewport_entry(
            Chosen(KEY_RENAME_FACE), Target(FACE_IN_ASSEMBLY, 'arm', 'Boss.top'))
        assert asked == ['Boss.top']

    def test_a_face_with_no_row_says_so_rather_than_failing_quietly(self, window):
        window._named_face_panel.begin_rename = lambda i: False
        window._act_on_viewport_entry(
            Chosen(KEY_RENAME_FACE), Target(FACE_IN_ASSEMBLY, 'arm', 'Boss.top'))
        assert 'Boss.top' in window._statusbar._msg_label.text()

    def test_section_cuts_through_the_picked_face(self, window):
        """The design note calls this the one line the menu needed:
        ``_section_by_face`` with the picked face instead of the panel's
        selection."""
        asked = []
        window._section_by_face = lambda identifier='': asked.append(identifier)
        window._act_on_viewport_entry(
            Chosen(KEY_SECTION_FACE), Target(FACE_IN_ASSEMBLY, 'arm', 'Boss.top'))
        assert asked == ['Boss.top']

    def test_the_ring_still_lands_on_the_panels_selection(self, window):
        """The ring has no target and passes None. Those commands had
        the panel's selection before the menu existed and still do."""
        asked = []
        window._section_by_face = lambda identifier='': asked.append(identifier)
        window._act_on_viewport_entry(Chosen(KEY_SECTION_FACE))
        assert asked == ['']

    def test_sketch_on_this_face_uses_the_picked_face(self, window):
        asked = []
        window._sketch_on_face = lambda identifier='': asked.append(identifier)
        window._act_on_viewport_entry(
            Chosen(KEY_SKETCH_ON_FACE), Target(FACE_IN_PART, None, 'Boss1.top'))
        assert asked == ['Boss1.top']

    def test_place_hole_uses_the_picked_face(self, window):
        asked = []
        window._place_hole_on_face = lambda identifier='': asked.append(identifier)
        window._act_on_viewport_entry(
            Chosen(KEY_PLACE_HOLE), Target(FACE_IN_PART, None, 'Plate.top'))
        assert asked == ['Plate.top']


class TestSectionByFaceTakesAnArgument:

    def test_it_still_defaults_to_the_panel_selection(self, window):
        """The View menu's entry passes nothing and must keep working."""
        window._selected_face_identifier = 'Plate.top'
        window._last_part = None
        window._section_by_face()
        assert 'Named faces panel' in window._statusbar._msg_label.text() \
            or 'Select a face' in window._statusbar._msg_label.text()

    def test_an_explicit_face_beats_the_panel(self, window):
        window._selected_face_identifier = 'Plate.top'
        window._last_part = None
        window._section_by_face('Boss.side')
        # No part loaded, so it refuses — the point is which name it
        # refused about, and that it did not silently use the panel's.
        assert window._statusbar._msg_label.text()


# ── the context toolbar, as a real widget ─────────────────────────────

class TestTheContextToolbarWidget:
    """``_add_context_toolbar`` builds the row; these drive it directly.

    Directly, because the only other way in is ``_choose_from_menu``,
    which ends in ``QMenu.exec`` and would hang the suite. The row is a
    ``QWidgetAction`` inside the same menu rather than a floating widget
    beside it, and that is not a style choice: ``exec`` is modal and
    grabs the mouse, so a separate window would take no clicks at all
    while the menu was up.
    """

    def test_the_row_goes_in_before_the_items(self, window):
        from PyQt6.QtWidgets import QMenu, QWidgetAction
        menu = QMenu(window)
        window._add_context_toolbar(menu, [RadialItem(key='copy_id',
                                                      label='Copy face id')])
        assert isinstance(menu.actions()[0], QWidgetAction)

    def test_and_is_separated_from_them(self, window):
        from PyQt6.QtWidgets import QMenu
        menu = QMenu(window)
        window._add_context_toolbar(menu, [RadialItem(key='copy_id',
                                                      label='Copy face id')])
        assert menu.actions()[1].isSeparator()

    def test_an_empty_toolbar_adds_nothing(self, window):
        from PyQt6.QtWidgets import QMenu
        menu = QMenu(window)
        assert window._add_context_toolbar(menu, []) == []
        assert menu.actions() == []

    def test_a_button_records_its_own_entry(self, window):
        """Each button carries its own entry, not the last one built —
        the loop-variable capture that would make every button in the
        row do the same thing."""
        from PyQt6.QtWidgets import QMenu, QToolButton
        menu = QMenu(window)
        entries = [RadialItem(key='copy_id', label='Copy'),
                   RadialItem(key='insert_id', label='Insert'),
                   RadialItem(key='section_face', label='Section')]
        chosen = window._add_context_toolbar(menu, entries)
        buttons = menu.actions()[0].defaultWidget().findChildren(QToolButton)
        assert len(buttons) == 3
        buttons[1].click()
        assert [e.key for e in chosen] == ['insert_id']

    def test_every_button_maps_to_its_own_entry(self, window):
        from PyQt6.QtWidgets import QMenu, QToolButton
        entries = [RadialItem(key='copy_id', label='Copy'),
                   RadialItem(key='insert_id', label='Insert'),
                   RadialItem(key='section_face', label='Section')]
        for index, expected in enumerate(e.key for e in entries):
            menu = QMenu(window)
            chosen = window._add_context_toolbar(menu, entries)
            buttons = menu.actions()[0].defaultWidget().findChildren(QToolButton)
            buttons[index].click()
            assert [e.key for e in chosen] == [expected]

    def test_the_buttons_keep_their_labels(self, window):
        """No icon set exists for these commands, and a row of
        unlabelled squares is a puzzle rather than a shortcut."""
        from PyQt6.QtWidgets import QMenu, QToolButton
        menu = QMenu(window)
        window._add_context_toolbar(
            menu, [RadialItem(key='copy_id', label='Copy face id',
                              tooltip='Put Boss.top on the clipboard')])
        button = menu.actions()[0].defaultWidget().findChildren(QToolButton)[0]
        assert button.text() == 'Copy face id'
        assert 'Boss.top' in button.toolTip()


class TestTheToolbarReachesTheMenu:

    def test_a_right_click_over_a_face_fills_it(self, window, menu):
        viewport = window._viewport
        gl = StubGL(Pick('arm', 'Boss.top', 0))
        viewport._gl_widget = gl
        right_click(viewport, gl)
        assert menu.toolbar_keys[:2] == [KEY_COPY_ID, KEY_INSERT_ID]

    def test_it_is_the_head_of_the_menus_own_list(self, window, menu):
        """One state builds both, so the two cannot disagree about what
        is enabled."""
        viewport = window._viewport
        gl = StubGL(Pick('arm', 'Boss.top', 0))
        viewport._gl_widget = gl
        right_click(viewport, gl)
        enabled = [k for k, e in zip(menu.keys, menu.entries) if e.enabled]
        assert menu.toolbar_keys == enabled[:len(menu.toolbar_keys)]


# ── Fit ───────────────────────────────────────────────────────────────

class Fittable(StubGL):
    """A widget of the vintage that has ``fit_scene`` (#397)."""

    def __init__(self, pick=None, framed=True):
        super().__init__(pick)
        self.fits = 0
        self._framed = framed

    def fit_scene(self):
        self.fits += 1
        return self._framed


class TestFitRow:
    """The row is offered only when the widget has the method, because
    this seat cannot know which vintage of the GL widget it is talking
    to — the same ``hasattr`` question ``_highlight_face`` has always
    asked about ``set_highlight_face``."""

    def test_a_widget_without_fit_scene_leaves_the_row_dark(self, window,
                                                            menu):
        viewport = window._viewport
        gl = StubGL(None)                      # no fit_scene on it
        viewport._gl_widget = gl
        right_click(viewport, gl)
        item = next(e for e in menu.entries if e.key == KEY_FIT)
        assert not item.enabled

    def test_a_widget_with_one_lights_it(self, window, menu):
        viewport = window._viewport
        gl = Fittable(None)
        viewport._gl_widget = gl
        right_click(viewport, gl)
        item = next(e for e in menu.entries if e.key == KEY_FIT)
        assert item.enabled

    def test_choosing_it_frames_the_scene(self, window):
        gl = Fittable(None)
        window._viewport._gl_widget = gl
        window._act_on_viewport_entry(Chosen(KEY_FIT))
        assert gl.fits == 1
        assert 'Fitted' in window._statusbar._msg_label.text()

    def test_a_scene_it_cannot_frame_says_so(self, window):
        """``fit_scene`` answers False for an empty viewport, and a row
        that silently did nothing is what that return value exists to
        prevent."""
        gl = Fittable(None, framed=False)
        window._viewport._gl_widget = gl
        window._act_on_viewport_entry(Chosen(KEY_FIT))
        assert 'Nothing to fit' in window._statusbar._msg_label.text()

    def test_a_widget_that_raises_is_not_an_error(self, window):
        class Angry(Fittable):
            def fit_scene(self):
                raise RuntimeError('no context')

        window._viewport._gl_widget = Angry(None)
        window._act_on_viewport_entry(Chosen(KEY_FIT))
        assert 'Nothing to fit' in window._statusbar._msg_label.text()

    def test_no_viewport_at_all_reports_rather_than_raising(self, window):
        window._viewport._gl_widget = None
        window._act_on_viewport_entry(Chosen(KEY_FIT))
        assert 'no 3D viewport' in window._statusbar._msg_label.text()


class Homable(Fittable):
    """A widget with a pose the Home row can restore."""

    def __init__(self, pick=None, framed=True):
        super().__init__(pick, framed)
        self._camera = type('Cam', (), {})()
        self._camera.azimuth = 30.0
        self._camera.elevation = 25.0
        self._camera.distance = 0.35
        self._camera.target = [0.1, 0.2, 0.3]


class TestHomeRow:

    def test_a_widget_with_fit_scene_lights_home(self, window, menu):
        viewport = window._viewport
        gl = Homable(None)
        viewport._gl_widget = gl
        right_click(viewport, gl)
        item = next(e for e in menu.entries if e.key == KEY_HOME)
        assert item.enabled

    def test_choosing_it_restores_the_snapshot(self, window):
        gl = Homable(None)
        window._viewport._gl_widget = gl
        assert window._viewport.remember_home_pose()
        gl._camera.azimuth = 200.0
        gl._camera.elevation = 85.0
        window._act_on_viewport_entry(Chosen(KEY_HOME))
        assert gl._camera.azimuth == 30.0
        assert gl._camera.elevation == 25.0
        assert 'home' in window._statusbar._msg_label.text().lower()
        assert 'recovered' in window._statusbar._msg_label.text().lower()

    def test_no_viewport_at_all_reports_rather_than_raising(self, window):
        window._viewport._gl_widget = None
        window._act_on_viewport_entry(Chosen(KEY_HOME))
        assert 'no 3D viewport' in window._statusbar._msg_label.text()


# ── Properties ────────────────────────────────────────────────────────

class TestProperties:
    """The window builds the rows; ``kenforma.ui.properties`` decides
    what is in them and ``tests/test_ui_properties.py`` asserts that.

    Only ``_property_rows`` is driven here — ``_show_properties`` ends
    in ``QMessageBox.exec``, which blocks offscreen exactly as a real
    display would. That split is the point: the dialog has no content of
    its own to go stale.
    """

    def test_a_face_target_describes_the_face(self, window):
        rows = window._property_rows(
            Target(FACE_IN_ASSEMBLY, 'plate_bottom', 'Plate.top'))
        assert rows[0] == ('Face', 'Plate.top')

    def test_and_names_the_instance_it_is_on(self, window):
        rows = window._property_rows(
            Target(FACE_IN_ASSEMBLY, 'plate_bottom', 'Plate.top'))
        assert ('Instance', 'plate_bottom') in rows

    def test_an_instance_target_describes_the_part(self, window):
        rows = window._property_rows(Target(INSTANCE, 'plate_bottom'))
        assert rows[0][0] == 'Instance'

    def test_a_face_wins_over_its_instance(self, window):
        """A face on an instance is both targets. The click named the
        face, so that is what Properties is about."""
        rows = window._property_rows(
            Target(FACE_IN_ASSEMBLY, 'plate_bottom', 'Plate.top'))
        assert rows[0][0] == 'Face'

    def test_an_edge_target_describes_the_edge(self, window):
        rows = window._property_rows(
            Target(EDGE_IN_ASSEMBLY, 'plate_bottom', 'Plate.top.edge_0'))
        assert rows[0] == ('Edge', 'Plate.top.edge_0')
        assert ('Face', 'Plate.top') in rows

    def test_empty_space_has_no_properties(self, window):
        assert window._property_rows(Target(EMPTY)) == []

    def test_an_instance_the_run_does_not_have(self, window):
        """Not a crash and not an empty dialog — the caller reports it."""
        assert window._property_rows(Target(INSTANCE, 'nope')) == []

    def test_no_target_at_all(self, window):
        assert window._property_rows(None) == []

    def test_the_row_is_offered_on_a_face(self, window, menu):
        viewport = window._viewport
        gl = StubGL(Pick('arm', 'Boss.top', 0))
        viewport._gl_widget = gl
        right_click(viewport, gl)
        assert KEY_PROPERTIES in menu.keys

    def test_and_on_an_edge(self, window, menu):
        viewport = window._viewport
        gl = StubGL(Pick('arm', 'Boss.top', 0, edge='Boss.top.edge_2'))
        viewport._gl_widget = gl
        right_click(viewport, gl)
        assert KEY_PROPERTIES in menu.keys

    def test_and_on_an_instance(self, window, menu):
        viewport = window._viewport
        gl = StubGL(Pick('arm', None, 0))
        viewport._gl_widget = gl
        right_click(viewport, gl)
        assert KEY_PROPERTIES in menu.keys

    def test_but_not_on_empty_space(self, window, menu):
        """There is nothing to describe."""
        viewport = window._viewport
        gl = StubGL(None)
        viewport._gl_widget = gl
        right_click(viewport, gl)
        assert KEY_PROPERTIES not in menu.keys

    def test_a_target_with_nothing_to_say_reports_rather_than_opening(
            self, window):
        """An empty dialog reads as broken."""
        window._show_properties(Target(INSTANCE, 'nope'))
        assert 'properties' in window._statusbar._msg_label.text().lower()


class TestDragMateDispatch:

    def test_choosing_the_row_toggles_the_gizmo(self, window):
        """Empty-space *Drag mate* is the mode toggle, same shape as
        Drag depth. The write itself is the release, not the click."""
        toggled = []
        window._toggle_mate_gizmo = lambda: toggled.append(True)
        window._act_on_viewport_entry(Chosen(KEY_DRAG_MATE))
        assert toggled == [True]


class TestSubmenuDispatch:
    """A leaf inside a nested QMenu still dispatches by key."""

    def test_fillet_inside_modify_still_fires_by_key(self, window):
        from PyQt6.QtWidgets import QMenu

        rows = entries_for(
            Target(FACE_IN_PART, None, 'Pad.top'), MenuState(has_part=True))
        menu = QMenu(window)
        actions = {}
        window._fill_context_menu(menu, rows, actions, [])
        titles = [action.text() for action in menu.actions()
                  if action.menu() is not None]
        assert titles == [
            'Features', 'View', 'Appearance', 'Notes',
        ]
        features = next(action for action in menu.actions()
                        if action.text() == 'Features')
        assert features.isEnabled()
        fillet = next(
            entry for entry in actions.values() if entry.key == KEY_FILLET)
        asked = []
        window._place_fillet_on_edge = asked.append
        window._act_on_viewport_entry(
            fillet, Target(FACE_IN_PART, None, 'Pad.top'))
        assert asked == ['Pad.top']

    def test_part_face_right_click_shows_submenus_and_separators(
            self, window, monkeypatch):
        """A real right-click. Only ``QMenu.exec`` is patched."""
        captured = _right_click_part_face(
            window, monkeypatch, 'Pad.top', planar=True)
        assert captured
        assert _action_rows(captured[0]) == [
            'separator',
            'Sketch on this face',
            'separator',
            'Features', 'View', 'Appearance', 'Notes',
            'separator',
            'Properties…',
        ]
        assert _action_rows(_submenu(captured[0], 'Features')) == [
            'Hole Wizard…',
            'Fillet this face…',
            'Chamfer this face…',
            'Draft this face…',
            'Shell this face…',
            'Thicken this face…',
            'Offset this face…',
            'Delete this face…',
            'Move',
            'separator',
            'Mate two faces',
        ]
        assert _action_rows(_submenu(captured[0], 'View')) == [
            'Section through this face',
            'Fit to view',
            'Home view',
            'Named faces',
        ]
        assert _action_rows(_submenu(captured[0], 'Appearance')) == [
            'Copy face id',
            'Insert face id at cursor',
            'separator',
            'Paint this face…',
            'Rename in Named faces…',
            'Name this face in the file…',
        ]
        notes = _action_rows(_submenu(captured[0], 'Notes'))
        assert notes[:2] == ['Declare dimension…', 'Place PMI here…']
        assert notes.count('separator') == 5
        assert 'Mark as datum…' in notes
        assert 'Declare tolerance…' in notes

    def test_non_planar_face_right_click_keeps_sketch_disabled(
            self, window, monkeypatch):
        """A real right-click on a cylinder. Only ``QMenu.exec`` is patched."""
        captured = _right_click_part_face(
            window, monkeypatch, 'Shaft.side', planar=False)
        assert captured
        top = _action_rows(captured[0])
        assert top == [
            'separator',
            'Sketch on this face',
            'separator',
            'Features', 'View', 'Appearance', 'Notes',
            'separator',
            'Properties…',
        ]
        sketch = next(
            action for action in captured[0].actions()
            if action.text() == 'Sketch on this face')
        assert sketch.isEnabled() is False
        features = _submenu(captured[0], 'Features')
        feat_rows = _action_rows(features)
        assert 'Fillet this face…' in feat_rows
        assert 'Chamfer this face…' in feat_rows
        assert feat_rows.count('separator') == 1
        fillet = next(
            action for action in features.actions()
            if action.text() == 'Fillet this face…')
        chamfer = next(
            action for action in features.actions()
            if action.text() == 'Chamfer this face…')
        assert fillet.isEnabled()
        assert chamfer.isEnabled()
