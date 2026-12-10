"""
Box-select wiring — display tier.

Three things, and each one is a row of the mouse-model table:

* a **left-drag** past the click tolerance emits ``boxSelected`` and
  does not face-pick;
* a **left-click** still face-picks and does not box-select;
* middle-orbit and right-pan are untouched (``tests/test_ui_orbit_bind.py``).

The window half: the hit list lands in ``FaceSelection`` or
``InstanceSelection``, Ctrl unions, an empty box clears, mate mode
ignores the rectangle. A lone part's faces are grabbed by projected
extent: a crossing drag that clips a face without covering its
origin still selects it, and a window that does not contain the
whole extent misses it. The filter bar switches Auto / Instances /
Faces so an assembly can face-filter without first selecting one. An assembly does the same for faces when
exactly one instance is already selected; zero or many stay
instance-grab.

The GL widget is stubbed the way ``tests/test_ui_orbit_bind.py`` stubs
the camera: the handlers are the real methods. A real
``QOpenGLWidget`` offscreen has no context and is the wrong instrument.
"""

from __future__ import annotations

import pytest

from ._qt import require_editor_qt

require_editor_qt()

from PyQt6.QtCore import QEvent, QPoint, QPointF, Qt, pyqtSignal  # noqa: E402
from PyQt6.QtGui import QCursor, QMouseEvent                  # noqa: E402
from PyQt6.QtWidgets import QApplication, QMenu, QWidget      # noqa: E402

from kenforma.ui.box_select import BoxHit                     # noqa: E402
from kenforma.ui.gl.viewport import KenformaGLViewport        # noqa: E402
from kenforma.ui.mainwindow import KenformaMainWindow         # noqa: E402
from kenforma.ui.picking import FacePick                      # noqa: E402
from kenforma.ui.viewport import RIGHT_HOLD_MS                # noqa: E402
from ._ui_window import closing, remember_built_gl_widget, reset_main_window            # noqa: E402

from .test_mate_wiring import FakeAssembly, FakeResult, FakeSolve  # noqa: E402

pytestmark = pytest.mark.display

MATE_PALETTE_HINT = '2 faces selected. Ctrl+M opens the mate palette.'
THREE_PLUS_HINT = '3 faces selected. Pick two for a mate.'
MATE_PAIR_PROMPT = (
    'plate_bottom.Plate.top and plate_top.Plate.bottom '
    'selected — choose a mate kind.')


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


class RecordingCamera:
    def __init__(self):
        self.orbits = []
        self.pans = []

    def orbit(self, daz, del_):
        self.orbits.append((daz, del_))

    def pan(self, dx, dy):
        self.pans.append((dx, dy))


class StubGL:
    """Real mouse handlers, recorded picks."""

    mousePressEvent = KenformaGLViewport.mousePressEvent
    mouseMoveEvent = KenformaGLViewport.mouseMoveEvent
    mouseReleaseEvent = KenformaGLViewport.mouseReleaseEvent
    use_loft_orbit_program = KenformaGLViewport.use_loft_orbit_program
    _drag_exceeds_click = KenformaGLViewport._drag_exceeds_click
    _show_box_band = KenformaGLViewport._show_box_band
    _ensure_box_band = KenformaGLViewport._ensure_box_band
    _hide_box_band = KenformaGLViewport._hide_box_band
    _CLICK_VS_DRAG_TOLERANCE_PX_SQ = (
        KenformaGLViewport._CLICK_VS_DRAG_TOLERANCE_PX_SQ)

    def __init__(self, box_hit=None):
        self._camera = RecordingCamera()
        self._last_mouse = QPoint()
        self._mouse_btn = None
        self._press_pos = None
        self._box_current = None
        self._box_band = None
        self._overlay = None
        self.updates = 0
        self.face_picks = []
        self.box_picks = []
        self.selected = []
        self._box_hit = box_hit if box_hit is not None else BoxHit()

    def update(self):
        self.updates += 1

    def emit_face_pick(self, mx, my):
        from kenforma.gpu.face_pick import PickResult
        self.face_picks.append((mx, my))
        return PickResult(0, 'arm', 'Boss.top')

    def emit_box_pick(self, x0, y0, x1, y1):
        self.box_picks.append((x0, y0, x1, y1))
        return self._box_hit

    def set_selected_instance(self, idx):
        self.selected.append(idx)


def mouse(kind, x, y, button, buttons=None, modifiers=None):
    pos = QPointF(float(x), float(y))
    if buttons is None:
        buttons = button if kind != QEvent.Type.MouseMove \
            else Qt.MouseButton.NoButton
    if modifiers is None:
        modifiers = Qt.KeyboardModifier.NoModifier
    return QMouseEvent(kind, pos, pos, button, buttons, modifiers)


def drag(stub, button, x0, y0, x1, y1, modifiers=None):
    stub.mousePressEvent(mouse(QEvent.Type.MouseButtonPress, x0, y0, button,
                               modifiers=modifiers))
    stub.mouseMoveEvent(mouse(QEvent.Type.MouseMove, x1, y1,
                              Qt.MouseButton.NoButton, button,
                              modifiers=modifiers))
    stub.mouseReleaseEvent(mouse(QEvent.Type.MouseButtonRelease, x1, y1,
                                 button, Qt.MouseButton.NoButton,
                                 modifiers=modifiers))


class TestTheGestureSplit:

    def test_a_left_drag_box_selects(self, qapp):
        stub = StubGL()
        drag(stub, Qt.MouseButton.LeftButton, 10, 10, 80, 60)
        assert stub.box_picks == [(10, 10, 80, 60)]
        assert stub.face_picks == []
        assert stub._camera.orbits == []
        assert stub._camera.pans == []

    def test_a_left_click_still_picks_the_face(self, qapp):
        stub = StubGL()
        drag(stub, Qt.MouseButton.LeftButton, 10, 10, 12, 11)
        assert stub.face_picks == [(12, 11)]
        assert stub.box_picks == []
        assert stub.selected == [0]

    def test_a_middle_drag_still_orbits(self, qapp):
        stub = StubGL()
        drag(stub, Qt.MouseButton.MiddleButton, 100, 100, 140, 80)
        assert stub._camera.orbits
        assert stub.box_picks == []

    def test_a_right_drag_still_pans(self, qapp):
        stub = StubGL()
        drag(stub, Qt.MouseButton.RightButton, 100, 100, 140, 80)
        assert stub._camera.pans
        assert stub.box_picks == []

    def test_a_left_drag_does_not_retrace_the_scene(self, qapp):
        """The band is a QWidget. Calling ``update`` here would be the
        old orbit path still running."""
        stub = StubGL()
        drag(stub, Qt.MouseButton.LeftButton, 10, 10, 80, 60)
        assert stub.updates == 0

    def test_right_hold_ms_is_still_250(self):
        assert RIGHT_HOLD_MS == 250

    def test_alt_left_drag_orbits_and_does_not_box_select(self, qapp):
        stub = StubGL()
        drag(stub, Qt.MouseButton.LeftButton, 10, 10, 80, 60,
             modifiers=Qt.KeyboardModifier.AltModifier)
        assert stub._camera.orbits
        assert stub._camera.pans == []
        assert stub.box_picks == []
        assert stub.face_picks == []

    def test_alt_left_click_does_not_pick(self, qapp):
        """The whole Alt+left gesture is orbit, including a short click."""
        stub = StubGL()
        drag(stub, Qt.MouseButton.LeftButton, 10, 10, 12, 11,
             modifiers=Qt.KeyboardModifier.AltModifier)
        assert stub.face_picks == []
        assert stub.box_picks == []
        assert stub.selected == []

    def test_ctrl_left_drag_still_box_selects(self, qapp):
        stub = StubGL()
        drag(stub, Qt.MouseButton.LeftButton, 10, 10, 80, 60,
             modifiers=Qt.KeyboardModifier.ControlModifier)
        assert stub.box_picks == [(10, 10, 80, 60)]
        assert stub.face_picks == []
        assert stub._camera.orbits == []


@pytest.fixture(scope='module')
def shared_window(qapp):
    w = KenformaMainWindow()
    remember_built_gl_widget(w)
    yield w
    closing(w)


@pytest.fixture
def window(shared_window):
    reset_main_window(shared_window)
    w = shared_window
    w._mate_result = FakeResult(assembly_solve_result=FakeSolve())
    w._mate_result.assembly = FakeAssembly()
    yield w


class StubGLWidget(QWidget):
    """Enough of the GL widget for the window to highlight."""

    def __init__(self):
        super().__init__()
        self.highlight_calls = []
        self.highlight_cleared = 0
        self.selected = []
        self.selected_counts = []
        self.selected_lists = []
        self.multi_flags = []
        self.box_filter = 'auto'
        self.box_filters = []
        self.select_through = False
        self.lasso = False

    def set_highlight_face(self, instance_idx, face=None):
        self.highlight_calls.append((instance_idx, face))
        return True

    def clear_highlight_face(self):
        self.highlight_cleared += 1

    def set_selected_instance(self, idx):
        self.selected.append(idx)

    def set_selected_instance_count(self, n):
        self.selected_counts.append(n)

    def set_selected_list(self, indices):
        self.selected_lists.append(list(indices))

    def set_multi_emphasis(self, on):
        self.multi_flags.append(bool(on))

    def set_box_filter(self, mode):
        self.box_filter = mode
        self.box_filters.append(mode)

    def set_select_through(self, on):
        self.select_through = bool(on)

    def set_lasso(self, on):
        self.lasso = bool(on)


class RealEventGL(QWidget):
    """Real GL mouse handlers, canned two-face box hit, highlight sinks."""

    boxSelected = pyqtSignal(object)
    mousePressEvent = KenformaGLViewport.mousePressEvent
    mouseMoveEvent = KenformaGLViewport.mouseMoveEvent
    mouseReleaseEvent = KenformaGLViewport.mouseReleaseEvent
    use_loft_orbit_program = KenformaGLViewport.use_loft_orbit_program
    _drag_exceeds_click = KenformaGLViewport._drag_exceeds_click
    _show_box_band = KenformaGLViewport._show_box_band
    _ensure_box_band = KenformaGLViewport._ensure_box_band
    _hide_box_band = KenformaGLViewport._hide_box_band
    _CLICK_VS_DRAG_TOLERANCE_PX_SQ = (
        KenformaGLViewport._CLICK_VS_DRAG_TOLERANCE_PX_SQ)

    def __init__(self):
        super().__init__()
        self._camera = RecordingCamera()
        self._last_mouse = QPoint()
        self._mouse_btn = None
        self._press_pos = None
        self._box_current = None
        self._box_band = None
        self._overlay = None
        self.highlight_calls = []
        self.highlight_cleared = 0
        self.selected = []
        self.selected_counts = []
        self.selected_lists = []
        self.multi_flags = []

    def emit_box_pick(self, x0, y0, x1, y1):
        hit = BoxHit(faces=(
            ('plate_bottom', 'Plate.top'),
            ('plate_top', 'Plate.bottom'),
        ))
        self.boxSelected.emit(hit)
        return hit

    def set_highlight_face(self, instance_idx, face=None):
        self.highlight_calls.append((instance_idx, face))
        return True

    def clear_highlight_face(self):
        self.highlight_cleared += 1

    def set_selected_instance(self, idx):
        self.selected.append(idx)

    def set_selected_instance_count(self, n):
        self.selected_counts.append(n)

    def set_selected_list(self, indices):
        self.selected_lists.append(list(indices))

    def set_multi_emphasis(self, on):
        self.multi_flags.append(bool(on))


class QuickMateMenu:
    """Stands in for ``_choose_from_menu`` and records the offer.

    #3225 stopped selection from opening a modal menu. This stub stays
    so a regression that calls ``_choose_from_menu`` cannot reach
    ``QMenu.exec`` (hardware full run 36570072536 hung on that).
    Returning None is "the user pressed Escape".
    """

    def __init__(self):
        self.entries = []
        self.opened = 0

    def __call__(self, entries, at=None, toolbar=()):
        self.entries = list(entries)
        self.opened += 1
        return None

    @property
    def keys(self):
        return [e.key for e in self.entries]


@pytest.fixture
def menu(window):
    shown = QuickMateMenu()
    window._choose_from_menu = shown
    return shown


def assert_quick_mates_not_offered(qapp, window, menu, selected):
    """A box (or undo of one) must not open the modal offer."""
    qapp.processEvents()
    assert menu.opened == 0
    assert list(window.selection) == list(selected)


@pytest.fixture
def gl(window):
    stub = StubGLWidget()
    window._viewport._gl_widget = stub
    return stub


def click_modifier(window, modifier):
    window._viewport._last_click_modifiers = modifier


class TestTheWindowAppliesTheHit:

    def test_faces_replace_the_selection(self, window, gl):
        click_modifier(window, Qt.KeyboardModifier.NoModifier)
        window._on_face_selected(FacePick('plate_bottom', 'Plate.top'))
        window._on_box_selected(BoxHit(
            faces=(('plate_top', 'Plate.bottom'),
                   ('plate_bottom', 'Plate.side'))))
        assert list(window.selection) == [
            ('plate_top', 'Plate.bottom'),
            ('plate_bottom', 'Plate.side'),
        ]
        assert gl.highlight_calls[-1] == (0, 'Plate.side')
        assert '2 faces selected' in window._statusbar._msg_label.text()

    def test_ctrl_box_unions_faces(self, qapp, window, gl, menu):
        click_modifier(window, Qt.KeyboardModifier.NoModifier)
        window._on_face_selected(FacePick('plate_bottom', 'Plate.top'))
        click_modifier(window, Qt.KeyboardModifier.ControlModifier)
        window._on_box_selected(BoxHit(
            faces=(('plate_bottom', 'Plate.top'),
                   ('plate_top', 'Plate.bottom'))))
        selected = [
            ('plate_bottom', 'Plate.top'),
            ('plate_top', 'Plate.bottom'),
        ]
        assert list(window.selection) == selected
        assert_quick_mates_not_offered(qapp, window, menu, selected)

    def test_instances_replace_and_clear_faces(self, window, gl):
        click_modifier(window, Qt.KeyboardModifier.NoModifier)
        window._on_face_selected(FacePick('plate_bottom', 'Plate.top'))
        window._on_box_selected(BoxHit(
            instances=((1, 'plate_top'), (0, 'plate_bottom'))))
        assert list(window.selection) == []
        assert list(window.instance_selection) == ['plate_top', 'plate_bottom']
        assert gl.selected[-1] == 0
        assert '2 instances selected' in window._statusbar._msg_label.text()

    def test_an_empty_box_clears(self, window, gl):
        click_modifier(window, Qt.KeyboardModifier.NoModifier)
        window._on_face_selected(FacePick('plate_bottom', 'Plate.top'))
        window._on_box_selected(BoxHit())
        assert len(window.selection) == 0
        assert 'Selection cleared' in window._statusbar._msg_label.text()

    def test_ctrl_empty_box_keeps_the_selection(self, window, gl):
        click_modifier(window, Qt.KeyboardModifier.NoModifier)
        window._on_face_selected(FacePick('plate_bottom', 'Plate.top'))
        click_modifier(window, Qt.KeyboardModifier.ControlModifier)
        window._on_box_selected(BoxHit())
        assert list(window.selection) == [('plate_bottom', 'Plate.top')]

    def test_mate_mode_ignores_the_box(self, window, gl):
        window._mate.start()
        click_modifier(window, Qt.KeyboardModifier.NoModifier)
        window._on_box_selected(BoxHit(
            faces=(('plate_bottom', 'Plate.top'),)))
        assert len(window.selection) == 0
        assert gl.highlight_calls == []

    def test_esc_clears_instance_selection_too(self, window, gl):
        from PyQt6.QtGui import QKeyEvent
        click_modifier(window, Qt.KeyboardModifier.NoModifier)
        window._on_box_selected(BoxHit(instances=((0, 'plate_bottom'),)))
        window.keyPressEvent(QKeyEvent(
            QEvent.Type.KeyPress, Qt.Key.Key_Escape,
            Qt.KeyboardModifier.NoModifier))
        assert len(window.instance_selection) == 0
        assert gl.selected[-1] == -1

    def test_one_instance_box_writes_the_count(self, window, gl):
        click_modifier(window, Qt.KeyboardModifier.NoModifier)
        window._on_box_selected(BoxHit(instances=((0, 'plate_bottom'),)))
        assert gl.selected_counts[-1] == 1

    def test_many_instance_box_writes_the_count(self, window, gl):
        click_modifier(window, Qt.KeyboardModifier.NoModifier)
        window._on_box_selected(BoxHit(
            instances=((0, 'plate_bottom'), (1, 'plate_top'))))
        assert gl.selected_counts[-1] == 2

    def test_many_instance_box_writes_the_multi_tint(self, window, gl):
        """Every grabbed instance is listed; the filter-bar count is
        still the separate write #536 already had."""
        click_modifier(window, Qt.KeyboardModifier.NoModifier)
        window._on_box_selected(BoxHit(
            instances=((0, 'plate_bottom'), (1, 'plate_top'))))
        assert gl.multi_flags[-1] is True
        assert gl.selected_lists[-1] == [0, 1]
        assert gl.selected_counts[-1] == 2
        assert gl.selected[-1] == 1

    def test_one_instance_box_keeps_single_select_chrome(self, window, gl):
        click_modifier(window, Qt.KeyboardModifier.NoModifier)
        window._on_box_selected(BoxHit(instances=((0, 'plate_bottom'),)))
        assert gl.multi_flags[-1] is False
        assert gl.selected_lists[-1] == [0]
        assert gl.selected_counts[-1] == 1

    def test_many_face_box_writes_multi_without_changing_the_count(
            self, qapp, window, gl, menu):
        """A multi-face box must not flip Auto off face-filter of the
        latest instance. set_highlight_face still writes count=1."""
        click_modifier(window, Qt.KeyboardModifier.NoModifier)
        window._on_box_selected(BoxHit(
            faces=(('plate_bottom', 'Plate.top'),
                   ('plate_top', 'Plate.bottom'))))
        selected = [
            ('plate_bottom', 'Plate.top'),
            ('plate_top', 'Plate.bottom'),
        ]
        assert gl.multi_flags[-1] is True
        assert gl.selected_lists[-1] == [0, 1]
        assert gl.selected_counts == []
        assert gl.highlight_calls[-1] == (1, 'Plate.bottom')
        assert list(window.selection) == selected
        assert_quick_mates_not_offered(qapp, window, menu, selected)

    def test_a_two_face_box_never_opens_a_modal_menu(
            self, qapp, window, gl, monkeypatch):
        def boom(*_a, **_k):
            raise AssertionError('box select must not open a modal menu')

        monkeypatch.setattr(QMenu, 'exec', boom)
        monkeypatch.setattr(KenformaMainWindow, '_choose_from_menu', boom)
        click_modifier(window, Qt.KeyboardModifier.NoModifier)
        window._on_box_selected(BoxHit(
            faces=(('plate_bottom', 'Plate.top'),
                   ('plate_top', 'Plate.bottom'))))
        qapp.processEvents()
        qapp.processEvents()
        timer = getattr(window, '_quick_mate_timer', None)
        assert timer is None or not timer.isActive()
        assert window._statusbar._msg_label.text() == MATE_PALETTE_HINT

    def test_undo_redo_of_a_two_face_box_does_not_offer_mates(
            self, qapp, window, gl, menu):
        from kenforma.ui.undo_scope import ChromeUndoStack

        stack = ChromeUndoStack()
        window._chrome_undo_stack = lambda: stack
        click_modifier(window, Qt.KeyboardModifier.NoModifier)
        window._on_box_selected(BoxHit(
            faces=(('plate_bottom', 'Plate.top'),
                   ('plate_top', 'Plate.bottom'))))
        assert stack.undo()
        assert stack.redo()
        qapp.processEvents()
        assert menu.opened == 0

    def test_a_box_cancels_a_pending_click_offer(
            self, qapp, window, gl, menu):
        click_modifier(window, Qt.KeyboardModifier.NoModifier)
        window._on_face_selected(FacePick('plate_bottom', 'Plate.top'))
        click_modifier(window, Qt.KeyboardModifier.ControlModifier)
        window._on_face_selected(FacePick('plate_top', 'Plate.bottom'))
        window._on_box_selected(BoxHit(
            faces=(('plate_bottom', 'Plate.top'),
                   ('plate_top', 'Plate.bottom'))))
        qapp.processEvents()
        assert menu.opened == 0

    def test_a_part_box_of_two_faces_says_selected_without_the_mate_hint(
            self, window, gl):
        window._mate_result.assembly = None
        click_modifier(window, Qt.KeyboardModifier.NoModifier)
        window._on_box_selected(BoxHit(
            faces=(('plate_bottom', 'Plate.top'),
                   ('plate_top', 'Plate.bottom'))))
        assert window._statusbar._msg_label.text() == '2 faces selected.'

    def test_one_face_box_keeps_single_select_chrome(self, window, gl):
        click_modifier(window, Qt.KeyboardModifier.NoModifier)
        window._on_box_selected(BoxHit(
            faces=(('plate_bottom', 'Plate.top'),)))
        assert gl.multi_flags[-1] is False
        assert gl.selected_lists[-1] == [0]

    def test_ctrl_click_two_faces_turns_multi_on(self, qapp, window, gl, menu):
        click_modifier(window, Qt.KeyboardModifier.NoModifier)
        window._on_face_selected(FacePick('plate_bottom', 'Plate.top'))
        click_modifier(window, Qt.KeyboardModifier.ControlModifier)
        window._on_face_selected(FacePick('plate_top', 'Plate.bottom'))
        selected = [
            ('plate_bottom', 'Plate.top'),
            ('plate_top', 'Plate.bottom'),
        ]
        assert gl.multi_flags[-1] is True
        assert gl.selected_lists[-1] == [0, 1]
        assert list(window.selection) == selected
        assert_quick_mates_not_offered(qapp, window, menu, selected)

    def test_a_ctrl_click_of_two_faces_never_opens_a_modal_menu(
            self, qapp, window, gl, monkeypatch):
        def boom(*_a, **_k):
            raise AssertionError('selection must not open a modal menu')

        monkeypatch.setattr(QMenu, 'exec', boom)
        monkeypatch.setattr(KenformaMainWindow, '_choose_from_menu', boom)
        click_modifier(window, Qt.KeyboardModifier.NoModifier)
        window._on_face_selected(FacePick('plate_bottom', 'Plate.top'))
        click_modifier(window, Qt.KeyboardModifier.ControlModifier)
        window._on_face_selected(FacePick('plate_top', 'Plate.bottom'))
        qapp.processEvents()
        qapp.processEvents()
        timer = getattr(window, '_quick_mate_timer', None)
        assert timer is None or not timer.isActive()
        assert window._statusbar._msg_label.text() == MATE_PALETTE_HINT

    def test_a_real_box_drag_never_opens_a_modal_menu(
            self, qapp, window, monkeypatch):
        def boom(*_a, **_k):
            raise AssertionError('selection must not open a modal menu')

        monkeypatch.setattr(QMenu, 'exec', boom)
        monkeypatch.setattr(KenformaMainWindow, '_choose_from_menu', boom)
        gl = RealEventGL()
        window._viewport._gl_widget = gl
        gl.boxSelected.connect(window._on_box_selected)
        drag(gl, Qt.MouseButton.LeftButton, 10, 10, 80, 60)
        qapp.processEvents()
        qapp.processEvents()
        assert list(window.selection) == [
            ('plate_bottom', 'Plate.top'),
            ('plate_top', 'Plate.bottom'),
        ]
        assert window._statusbar._msg_label.text() == MATE_PALETTE_HINT

    def test_ctrl_m_after_two_faces_prefills_and_takes_the_next_step(
            self, qapp, window, gl, monkeypatch):
        next_step = []
        monkeypatch.setattr(window, '_enter_mate_snap',
                            lambda: next_step.append('snap'))
        monkeypatch.setattr(window, '_open_mate_palette',
                            lambda: next_step.append('palette'))
        click_modifier(window, Qt.KeyboardModifier.NoModifier)
        window._on_face_selected(FacePick('plate_bottom', 'Plate.top'))
        click_modifier(window, Qt.KeyboardModifier.ControlModifier)
        window._on_face_selected(FacePick('plate_top', 'Plate.bottom'))
        window._mate_action.trigger()
        qapp.processEvents()
        assert window._mate.active
        assert window._mate_action.isChecked()
        picks = window._mate.session.picks
        assert [(p.instance_name, p.identifier) for p in picks] == [
            ('plate_bottom', 'Plate.top'),
            ('plate_top', 'Plate.bottom'),
        ]
        assert next_step == ['snap']
        assert window._statusbar._msg_label.text() == MATE_PAIR_PROMPT
        bar = getattr(window, '_selection_toolbar', None)
        assert bar is None or not bar.is_offered


class TestBoxSelectCoalesceOnTheWindow:
    """A box of N hits is one status message and one chrome undo."""

    def _many_faces(self, n):
        return tuple(
            ('plate_bottom' if i % 2 == 0 else 'plate_top', f'Face.{i}')
            for i in range(n))

    def test_many_faces_are_one_status_message(self, window, gl):
        msgs = []
        orig = window._statusbar.show_message

        def rec(m):
            msgs.append(m)
            return orig(m)

        window._statusbar.show_message = rec
        click_modifier(window, Qt.KeyboardModifier.NoModifier)
        window._on_box_selected(BoxHit(faces=self._many_faces(40)))
        assert [m for m in msgs if 'selected' in m] == [
            '40 faces selected. Pick two for a mate.']
        assert len(window.selection_bus.messages) == 1
        assert window.selection_bus.messages[0].n_hits == 40
        assert len(window.selection) == 40

    def test_many_faces_are_one_chrome_undo_step(self, window, gl):
        from kenforma.ui.undo_scope import ChromeUndoStack

        stack = ChromeUndoStack()
        window._chrome_undo_stack = lambda: stack
        click_modifier(window, Qt.KeyboardModifier.NoModifier)
        window._on_box_selected(BoxHit(faces=self._many_faces(40)))
        assert stack.kinds == ('selection',)
        assert len(window.selection) == 40
        assert stack.undo()
        assert len(window.selection) == 0
        assert 'Selection cleared' in window._statusbar._msg_label.text()
        assert stack.redo()
        assert len(window.selection) == 40
        assert window._statusbar._msg_label.text() == (
            '40 faces selected. Pick two for a mate.')

    def test_many_instances_are_one_undo_step(self, window, gl):
        from kenforma.ui.undo_scope import ChromeUndoStack

        stack = ChromeUndoStack()
        window._chrome_undo_stack = lambda: stack
        click_modifier(window, Qt.KeyboardModifier.NoModifier)
        rows = tuple((i % 2, f'part_{i}') for i in range(30))
        window._on_box_selected(BoxHit(instances=rows))
        assert stack.kinds == ('selection',)
        assert len(window.instance_selection) == 30
        assert len(window.selection_bus.messages) == 1
        assert window.selection_bus.messages[0].n_hits == 30
        assert stack.undo()
        assert len(window.instance_selection) == 0

    def test_mate_still_ignores_the_box(self, window, gl):
        from kenforma.ui.undo_scope import ChromeUndoStack

        stack = ChromeUndoStack()
        window._chrome_undo_stack = lambda: stack
        window._mate.start()
        click_modifier(window, Qt.KeyboardModifier.NoModifier)
        window._on_box_selected(BoxHit(faces=self._many_faces(10)))
        assert stack.kinds == ()
        assert window.selection_bus.messages == []
        assert len(window.selection) == 0


class _LookDownCamera:
    """The same camera ``tests/test_ui_box_select.py`` uses: 200×100, 90°."""

    def position(self):
        return (0.0, 0.0, 1.0)

    target = (0.0, 0.0, 0.0)
    fov = 90.0


class _Sig:
    def __init__(self):
        self.hits = []

    def emit(self, hit):
        self.hits.append(hit)


class ExtentGL:
    """Real ``emit_box_pick`` / ``_box_targets``, no OpenGL context."""

    emit_box_pick = KenformaGLViewport.emit_box_pick
    _box_filter_mode = KenformaGLViewport._box_filter_mode
    _hit_kwargs = KenformaGLViewport._hit_kwargs
    _box_targets = KenformaGLViewport._box_targets
    _camera_for_box = KenformaGLViewport._camera_for_box
    _face_world_entries = KenformaGLViewport._face_world_entries

    def __init__(self, part):
        self._camera = _LookDownCamera()
        self._part_ref = part
        self._assembly_instances = []
        self.boxSelected = _Sig()

    def width(self):
        return 200

    def height(self):
        return 100


def _wide_plate():
    from kenforma.part import Material, Part
    from kenforma.units import UnitSystem, degree, mm

    part = Part(units=UnitSystem(length=mm, angle=degree),
                name='wide', material=Material.aluminum())

    @part.sketch(part.XY_plane, name='outline')
    def outline(sk):
        sk.polyline([
            (-500 * mm, -200 * mm), (500 * mm, -200 * mm),
            (500 * mm, 200 * mm), (-500 * mm, 200 * mm),
        ], name='p')
        return sk

    part.extrude(outline, depth=10 * mm, name='Plate')
    return part


def _clip_past_the_origin(gl, identifier='Plate.top'):
    """A rectangle that overlaps the face but does not cover its origin.

    Returns ``(x0, y0, x1, y1)`` in window order (left-to-right). The
    caller flips x for crossing.
    """
    from kenforma.ui.box_select import point_in_rect, normalize_rect

    top = next(t for t in gl._box_targets() if t.identifier == identifier)
    ox, oy = top.x, top.y
    xmin, ymin, xmax, ymax = top.box
    assert xmax > ox, 'the face must have width past its origin'
    mid = (ox + xmax) * 0.5
    x0, y0, x1, y1 = mid, ymin + 1.0, xmax + 10.0, ymax - 1.0
    assert not point_in_rect(ox, oy, normalize_rect(x0, y0, x1, y1))
    return x0, y0, x1, y1


class TestFaceExtentsThroughTheWidget:

    def test_crossing_grabs_a_face_whose_origin_is_outside(self, qapp):
        gl = ExtentGL(_wide_plate())
        x0, y0, x1, y1 = _clip_past_the_origin(gl)
        hit = gl.emit_box_pick(x1, y0, x0, y1)
        assert hit.crossing is True
        assert (None, 'Plate.top') in hit.faces

    def test_window_misses_when_it_does_not_contain_the_whole_extent(
            self, qapp):
        gl = ExtentGL(_wide_plate())
        x0, y0, x1, y1 = _clip_past_the_origin(gl)
        hit = gl.emit_box_pick(x0, y0, x1, y1)
        assert hit.crossing is False
        assert (None, 'Plate.top') not in hit.faces


class _Inst:
    """Enough of a PartInstance for ``_box_targets``."""

    def __init__(self, name, part, transform=None):
        self.name = name
        self.part = part
        self.transform = transform


class AssemblyExtentGL:
    """Real assembly ``_box_targets``, no OpenGL context."""

    emit_box_pick = KenformaGLViewport.emit_box_pick
    _hit_kwargs = KenformaGLViewport._hit_kwargs
    _box_targets = KenformaGLViewport._box_targets
    _camera_for_box = KenformaGLViewport._camera_for_box
    _face_world_entries = KenformaGLViewport._face_world_entries
    _face_targets_for_selected_instance = (
        KenformaGLViewport._face_targets_for_selected_instance)
    _instance_at = KenformaGLViewport._instance_at
    _box_selected_instance_count = (
        KenformaGLViewport._box_selected_instance_count)
    set_selected_instance = KenformaGLViewport.set_selected_instance
    set_selected_instance_count = KenformaGLViewport.set_selected_instance_count
    set_box_filter = KenformaGLViewport.set_box_filter
    _box_filter_mode = KenformaGLViewport._box_filter_mode
    _face_targets_for_assembly = (
        KenformaGLViewport._face_targets_for_assembly)

    def __init__(self, instances, bounds, selected=-1, selected_count=None):
        self._camera = _LookDownCamera()
        self._part_ref = None
        self._assembly_instances = instances
        self._assembly_bounds = bounds
        self._selected_instance = -1
        self._selected_instance_count = 0
        self._box_filter = 'auto'
        self._highlight_face = None
        self.boxSelected = _Sig()
        self.partSelected = _Sig()
        if selected >= 0:
            self._selected_instance = selected
            self._selected_instance_count = (
                1 if selected_count is None else selected_count)
        elif selected_count is not None:
            self._selected_instance_count = selected_count

    def width(self):
        return 200

    def height(self):
        return 100

    def update(self):
        pass


def _shifted(dx):
    return (
        (1.0, 0.0, 0.0, float(dx)),
        (0.0, 1.0, 0.0, 0.0),
        (0.0, 0.0, 1.0, 0.0),
        (0.0, 0.0, 0.0, 1.0),
    )


def _two_plates():
    from kenforma.ui.box_select import world_aabb

    left = _wide_plate()
    right = _wide_plate()
    right_T = _shifted(2.0)
    lo, hi = left.bbox_si()
    instances = [
        _Inst('plate_left', left, None),
        _Inst('plate_right', right, right_T),
    ]
    bounds = [
        world_aabb(lo, hi, None),
        world_aabb(lo, hi, right_T),
    ]
    return instances, bounds


def _window_around_instance(gl, name):
    """A left-to-right window that contains one instance's projected AABB."""
    from kenforma.ui.box_select import InstanceTarget

    inst = next(t for t in gl._box_targets()
                if isinstance(t, InstanceTarget) and t.name == name)
    return inst.x_min - 1.0, inst.y_min - 1.0, inst.x_max + 1.0, inst.y_max + 1.0


class TestAssemblyFaceFilterThroughTheWidget:

    def test_zero_selected_still_grabs_instances(self, qapp):
        gl = AssemblyExtentGL(*_two_plates())
        x0, y0, x1, y1 = _window_around_instance(gl, 'plate_left')
        hit = gl.emit_box_pick(x0, y0, x1, y1)
        assert hit.faces == ()
        assert (0, 'plate_left') in hit.instances
        assert (1, 'plate_right') not in hit.instances

    def test_many_selected_still_grabs_instances(self, qapp):
        instances, bounds = _two_plates()
        gl = AssemblyExtentGL(instances, bounds, selected=0, selected_count=2)
        x0, y0, x1, y1 = _window_around_instance(gl, 'plate_left')
        hit = gl.emit_box_pick(x0, y0, x1, y1)
        assert hit.faces == ()
        assert (0, 'plate_left') in hit.instances

    def test_one_selected_crossing_grabs_that_parts_faces(self, qapp):
        instances, bounds = _two_plates()
        gl = AssemblyExtentGL(instances, bounds, selected=0, selected_count=1)
        x0, y0, x1, y1 = _clip_past_the_origin(gl)
        hit = gl.emit_box_pick(x1, y0, x0, y1)
        assert hit.crossing is True
        assert ('plate_left', 'Plate.top') in hit.faces
        assert not any(name == 'plate_right' for name, _id in hit.faces)
        assert hit.instances == ()

    def test_one_selected_window_misses_a_partial_extent(self, qapp):
        instances, bounds = _two_plates()
        gl = AssemblyExtentGL(instances, bounds, selected=0, selected_count=1)
        x0, y0, x1, y1 = _clip_past_the_origin(gl)
        hit = gl.emit_box_pick(x0, y0, x1, y1)
        assert hit.crossing is False
        assert hit.faces == ()
        assert hit.instances == ()

    def test_one_selected_window_takes_the_whole_extent(self, qapp):
        instances, bounds = _two_plates()
        gl = AssemblyExtentGL(instances, bounds, selected=0, selected_count=1)
        top = next(t for t in gl._box_targets()
                   if t.identifier == 'Plate.top')
        hit = gl.emit_box_pick(top.x_min - 1, top.y_min - 1,
                               top.x_max + 1, top.y_max + 1)
        assert hit.crossing is False
        assert ('plate_left', 'Plate.top') in hit.faces
        assert hit.instances == ()

    def test_one_selected_does_not_name_the_other_instances_faces(
            self, qapp):
        instances, bounds = _two_plates()
        gl = AssemblyExtentGL(instances, bounds, selected=0, selected_count=1)
        hit = gl.emit_box_pick(0, 0, 200, 100)
        assert hit.faces
        assert all(name == 'plate_left' for name, _id in hit.faces)
        assert hit.instances == ()

    def test_a_click_opens_the_face_filter(self, qapp):
        """set_selected_instance writes count=1, the way a click does."""
        gl = AssemblyExtentGL(*_two_plates())
        gl.set_selected_instance(0)
        assert gl._box_selected_instance_count() == 1
        x0, y0, x1, y1 = _clip_past_the_origin(gl)
        hit = gl.emit_box_pick(x1, y0, x0, y1)
        assert ('plate_left', 'Plate.top') in hit.faces

    def test_a_multi_instance_count_keeps_instance_grab(self, qapp):
        """The window writes the real count after tinting the last one."""
        gl = AssemblyExtentGL(*_two_plates())
        gl.set_selected_instance(0)
        gl.set_selected_instance_count(2)
        assert gl._box_selected_instance_count() == 2
        x0, y0, x1, y1 = _window_around_instance(gl, 'plate_left')
        hit = gl.emit_box_pick(x0, y0, x1, y1)
        assert hit.faces == ()
        assert (0, 'plate_left') in hit.instances


class TestFilterBarSwitchesModes:
    """Chrome picks instance-grab vs face-filter without a pre-select."""

    def test_the_viewport_starts_on_auto(self, window):
        bar = window._viewport.box_filter_bar
        assert bar is not None
        assert bar.filter == 'auto'
        assert window._viewport.box_filter == 'auto'

    def test_clicking_faces_forwards_to_the_gl_widget(self, window, gl):
        bar = window._viewport.box_filter_bar
        bar.button('faces').click()
        assert bar.filter == 'faces'
        assert window._viewport.box_filter == 'faces'
        assert gl.box_filter == 'faces'

    def test_clicking_instances_then_auto_restores_the_count_filter(
            self, window, gl):
        bar = window._viewport.box_filter_bar
        bar.button('instances').click()
        assert window._viewport.box_filter == 'instances'
        bar.button('auto').click()
        assert window._viewport.box_filter == 'auto'
        assert gl.box_filter == 'auto'

    def test_the_view_menu_switches_the_bar(self, window, gl):
        window._set_box_filter('faces')
        assert window._viewport.box_filter == 'faces'
        assert window._viewport.box_filter_bar.filter == 'faces'
        checked = [key for key, act in window._box_filter_actions
                   if act.isChecked()]
        assert checked == ['faces']

    def test_faces_mode_grabs_faces_with_nothing_selected(self, qapp):
        gl = AssemblyExtentGL(*_two_plates())
        gl.set_box_filter('faces')
        # plate_right is +2 m in X — its projected extent sits past
        # the 200 px widget. The Faces filter still names it when the
        # rectangle covers that extent.
        hit = gl.emit_box_pick(-20, -20, 400, 120)
        assert hit.instances == ()
        names = {name for name, _identifier in hit.faces}
        assert names == {'plate_left', 'plate_right'}
        assert ('plate_left', 'Plate.top') in hit.faces
        assert ('plate_right', 'Plate.top') in hit.faces

    def test_faces_mode_crossing_still_uses_the_extent(self, qapp):
        """#521 / #533 extents are unchanged under the Faces filter."""
        from kenforma.ui.box_select import point_in_rect, normalize_rect

        gl = AssemblyExtentGL(*_two_plates())
        gl.set_box_filter('faces')
        top = next(t for t in gl._box_targets()
                   if t.identifier == 'Plate.top'
                   and t.instance_name == 'plate_left')
        ox, oy = top.x, top.y
        xmin, ymin, xmax, ymax = top.box
        mid = (ox + xmax) * 0.5
        x0, y0, x1, y1 = mid, ymin + 1.0, xmax + 10.0, ymax - 1.0
        assert not point_in_rect(ox, oy, normalize_rect(x0, y0, x1, y1))
        crossing = gl.emit_box_pick(x1, y0, x0, y1)
        assert crossing.crossing is True
        assert ('plate_left', 'Plate.top') in crossing.faces
        window_hit = gl.emit_box_pick(x0, y0, x1, y1)
        assert window_hit.crossing is False
        assert ('plate_left', 'Plate.top') not in window_hit.faces

    def test_instances_mode_stays_instance_grab_with_one_selected(self, qapp):
        instances, bounds = _two_plates()
        gl = AssemblyExtentGL(instances, bounds, selected=0, selected_count=1)
        gl.set_box_filter('instances')
        x0, y0, x1, y1 = _window_around_instance(gl, 'plate_left')
        hit = gl.emit_box_pick(x0, y0, x1, y1)
        assert hit.faces == ()
        assert (0, 'plate_left') in hit.instances

    def test_auto_with_nothing_selected_still_grabs_instances(self, qapp):
        gl = AssemblyExtentGL(*_two_plates())
        gl.set_box_filter('auto')
        x0, y0, x1, y1 = _window_around_instance(gl, 'plate_left')
        hit = gl.emit_box_pick(x0, y0, x1, y1)
        assert hit.faces == ()
        assert (0, 'plate_left') in hit.instances


class TestOcclusionThroughTheWidget:
    """Hidden / occluded targets do not reach the hit. Filter bar unchanged."""

    def test_a_hidden_shell_is_not_an_instance_target(self, qapp):
        instances, bounds = _two_plates()
        instances[0].transparency = 0.0
        gl = AssemblyExtentGL(instances, bounds)
        from kenforma.ui.box_select import InstanceTarget
        names = [t.name for t in gl._box_targets()
                 if isinstance(t, InstanceTarget)]
        assert 'plate_left' not in names

    def test_the_back_face_of_a_plate_is_not_named(self, qapp):
        gl = ExtentGL(_wide_plate())
        hit = gl.emit_box_pick(0, 0, 200, 100)
        assert (None, 'Plate.top') in hit.faces
        assert (None, 'Plate.bottom') not in hit.faces


class CannedPickVisibleGL(AssemblyExtentGL):
    """``emit_box_pick`` sees a pick-buffer set without OpenGL."""

    def __init__(self, instances, bounds, visible, selected=-1,
                 selected_count=None):
        super().__init__(instances, bounds, selected=selected,
                         selected_count=selected_count)
        self._visible = visible
        self.visible_calls = []

    def _pick_visible_for_box(self, x0, y0, x1, y1, targets):
        self.visible_calls.append((x0, y0, x1, y1, len(targets)))
        return self._visible


class TestPickBufferThroughTheWidget:
    """emit_box_pick prefers the pick-buffer when one is supplied."""

    def test_a_covered_peek_is_dropped(self, qapp):
        from kenforma.ui.box_select import PickVisible

        instances, bounds = _two_plates()
        gl = CannedPickVisibleGL(
            instances, bounds, PickVisible(instances=frozenset({0})))
        hit = gl.emit_box_pick(0, 0, 200, 100)
        assert gl.visible_calls
        assert (0, 'plate_left') in hit.instances
        assert (1, 'plate_right') not in hit.instances

    def test_a_hole_keeps_the_instance_aabb_would_drop(self, qapp):
        from kenforma.ui.box_select import PickVisible

        instances, bounds = _two_plates()
        gl = CannedPickVisibleGL(
            instances, bounds, PickVisible(instances=frozenset({0, 1})))
        hit = gl.emit_box_pick(-20, -20, 400, 120)
        assert (0, 'plate_left') in hit.instances
        assert (1, 'plate_right') in hit.instances

    def test_no_readback_keeps_the_aabb_form(self, qapp):
        """ExtentGL has no _pick_visible_for_box — AABB still applies."""
        gl = ExtentGL(_wide_plate())
        assert getattr(gl, '_pick_visible_for_box', None) is None
        hit = gl.emit_box_pick(0, 0, 200, 100)
        assert (None, 'Plate.top') in hit.faces
        assert (None, 'Plate.bottom') not in hit.faces

    def test_filter_bar_is_unchanged_under_a_buffer(self, qapp):
        from kenforma.ui.box_select import PickVisible

        instances, bounds = _two_plates()
        gl = CannedPickVisibleGL(
            instances, bounds,
            PickVisible(faces=frozenset({
                ('plate_left', 'Plate.top'),
                ('plate_right', 'Plate.top'),
            })))
        gl.set_box_filter('faces')
        hit = gl.emit_box_pick(-20, -20, 400, 120)
        assert hit.instances == ()
        assert ('plate_left', 'Plate.top') in hit.faces
        assert ('plate_right', 'Plate.top') in hit.faces
        assert ('plate_left', 'Plate.bottom') not in hit.faces


def _status(window) -> str:
    return window._statusbar._msg_label.text()


def _action(window, key):
    return dict(window._box_filter_actions)[key]


class TestBoxSelectChromeMirrors:
    """The header bar and View ▸ Box-select post the same lines."""

    def test_edges_unchecks_faces_and_posts_the_status(self, window, gl):
        bar = window._viewport.box_filter_bar
        bar.button('faces').click()
        bar.button('edges').click()
        assert not bar.button('faces').isChecked()
        assert bar.button('edges').isChecked()
        assert _action(window, 'edges').isChecked()
        assert not _action(window, 'faces').isChecked()
        assert window._viewport.box_filter == 'edges'
        assert gl.box_filter == 'edges'
        assert _status(window) == 'Box-select: edges — visible edges only'
        assert bar.button('edges').toolTip() == 'Box or lasso selects visible edges'
        assert _action(window, 'edges').toolTip() == 'Box or lasso selects visible edges'

    def test_select_through_and_lasso_match_in_both_directions(self, window, gl):
        bar = window._viewport.box_filter_bar
        tip = (
            'Select through: a box or lasso also selects hidden bodies, '
            'faces, and edges behind the front ones. A click still picks '
            'only what you can see. Geometry cut away by the section '
            'plane stays unselectable.'
        )
        assert bar._through.text() == 'Select through'
        assert bar._through.toolTip() == tip
        assert window._select_through_action.toolTip() == tip

        bar._through.click()
        assert bar.select_through is True
        assert window._viewport.select_through is True
        assert gl.select_through is True
        assert window._select_through_action.isChecked()
        assert _status(window) == 'Select through: on'

        bar._through.click()
        assert bar.select_through is False
        assert window._viewport.select_through is False
        assert gl.select_through is False
        assert not window._select_through_action.isChecked()
        assert _status(window) == 'Select through: off — visible only'

        window._set_select_through(True)
        assert bar.select_through is True
        assert gl.select_through is True
        assert _status(window) == 'Select through: on'

        bar._lasso.click()
        assert bar.lasso is True
        assert window._viewport.lasso is True
        assert gl.lasso is True
        assert window._lasso_action.isChecked()
        assert _status(window) == 'Lasso: freehand stroke'

        bar._lasso.click()
        assert bar.lasso is False
        assert window._viewport.lasso is False
        assert gl.lasso is False
        assert _status(window) == 'Box: rectangle'

        window._set_lasso(True)
        assert bar.lasso is True
        assert gl.lasso is True
        assert _status(window) == 'Lasso: freehand stroke'


def _toolbar(window):
    return getattr(window, '_selection_toolbar', None)


class TestSelectionContextToolbar:
    """#3232: non-blocking Mate bar, Ctrl+M prefill, 3+ status."""

    def test_two_face_box_offers_mate_without_a_modal_menu(
            self, qapp, window, gl, monkeypatch):
        def boom(*_a, **_k):
            raise AssertionError('toolbar must not open a modal menu')

        monkeypatch.setattr(QMenu, 'exec', boom)
        monkeypatch.setattr(KenformaMainWindow, '_choose_from_menu', boom)
        click_modifier(window, Qt.KeyboardModifier.NoModifier)
        window._on_box_selected(BoxHit(
            faces=(('plate_bottom', 'Plate.top'),
                   ('plate_top', 'Plate.bottom'))))
        qapp.processEvents()
        bar = _toolbar(window)
        assert bar is not None and bar.is_offered
        mate = bar.findChild(QWidget, 'selectionToolbarMate')
        assert mate is not None
        assert mate.text() == 'Mate'
        assert QWidget.mouseGrabber() is None
        assert window._statusbar._msg_label.text() == (
            '2 faces selected. Ctrl+M opens the mate palette.')

    def test_ctrl_click_two_faces_offers_mate(
            self, qapp, window, gl, monkeypatch):
        def boom(*_a, **_k):
            raise AssertionError('toolbar must not open a modal menu')

        monkeypatch.setattr(QMenu, 'exec', boom)
        click_modifier(window, Qt.KeyboardModifier.NoModifier)
        window._on_face_selected(FacePick('plate_bottom', 'Plate.top'))
        click_modifier(window, Qt.KeyboardModifier.ControlModifier)
        window._on_face_selected(FacePick('plate_top', 'Plate.bottom'))
        qapp.processEvents()
        bar = _toolbar(window)
        assert bar is not None and bar.is_offered

    def test_toolbar_does_not_steal_focus_and_keys_still_reach_the_window(
            self, qapp, window, gl):
        from PyQt6.QtGui import QKeyEvent

        window.show()
        window.setFocus()
        qapp.processEvents()
        click_modifier(window, Qt.KeyboardModifier.NoModifier)
        window._on_box_selected(BoxHit(
            faces=(('plate_bottom', 'Plate.top'),
                   ('plate_top', 'Plate.bottom'))))
        qapp.processEvents()
        bar = _toolbar(window)
        assert bar is not None and bar.is_offered
        assert not bar.hasFocus()
        focus = QApplication.focusWidget()
        assert focus is not bar
        mate = bar.findChild(QWidget, 'selectionToolbarMate')
        assert mate is None or focus is not mate
        window.keyPressEvent(QKeyEvent(
            QEvent.Type.KeyPress, Qt.Key.Key_Escape,
            Qt.KeyboardModifier.NoModifier))
        assert len(window.selection) == 0
        assert not bar.is_offered

    def test_a_later_click_still_replaces_the_selection(
            self, qapp, window, gl):
        click_modifier(window, Qt.KeyboardModifier.NoModifier)
        window._on_box_selected(BoxHit(
            faces=(('plate_bottom', 'Plate.top'),
                   ('plate_top', 'Plate.bottom'))))
        assert _toolbar(window) is not None and _toolbar(window).is_offered
        window._on_face_selected(FacePick('plate_bottom', 'Plate.top'))
        assert list(window.selection) == [('plate_bottom', 'Plate.top')]
        assert not _toolbar(window).is_offered

    def test_mate_button_toggles_mate_mode_and_prefills(
            self, qapp, window, gl, monkeypatch):
        next_step = []
        monkeypatch.setattr(window, '_enter_mate_snap',
                            lambda: next_step.append('snap'))
        monkeypatch.setattr(window, '_open_mate_palette',
                            lambda: next_step.append('palette'))
        click_modifier(window, Qt.KeyboardModifier.NoModifier)
        window._on_box_selected(BoxHit(
            faces=(('plate_bottom', 'Plate.top'),
                   ('plate_top', 'Plate.bottom'))))
        bar = _toolbar(window)
        mate = bar.findChild(QWidget, 'selectionToolbarMate')
        assert mate.text() == 'Mate'
        mate.click()
        qapp.processEvents()
        assert window._mate.active
        picks = window._mate.session.picks
        assert [(p.instance_name, p.identifier) for p in picks] == [
            ('plate_bottom', 'Plate.top'),
            ('plate_top', 'Plate.bottom'),
        ]
        assert next_step == ['snap']
        assert window._statusbar._msg_label.text() == MATE_PAIR_PROMPT
        assert not bar.is_offered

    def test_three_faces_use_the_pick_two_wording_and_hide_the_bar(
            self, window, gl):
        click_modifier(window, Qt.KeyboardModifier.NoModifier)
        window._on_box_selected(BoxHit(
            faces=(('plate_bottom', 'Plate.top'),
                   ('plate_top', 'Plate.bottom'),
                   ('plate_bottom', 'Plate.bottom'))))
        assert window._statusbar._msg_label.text() == THREE_PLUS_HINT
        bar = _toolbar(window)
        assert bar is None or not bar.is_offered

    def test_a_part_run_does_not_offer_mate(self, window, gl):
        window._mate_result.assembly = None
        click_modifier(window, Qt.KeyboardModifier.NoModifier)
        window._on_box_selected(BoxHit(
            faces=(('plate_bottom', 'Plate.top'),
                   ('plate_top', 'Plate.bottom'))))
        assert window._statusbar._msg_label.text() == '2 faces selected.'
        bar = _toolbar(window)
        assert bar is None or not bar.is_offered

    def test_dead_quick_mate_helpers_are_gone(self):
        assert not hasattr(KenformaMainWindow, '_schedule_quick_mates')
        assert not hasattr(KenformaMainWindow, '_offer_quick_mates')
        assert not hasattr(KenformaMainWindow, '_cancel_pending_quick_mates')

    def test_toolbar_moves_in_global_coordinates(
            self, qapp, window, gl, monkeypatch):
        from kenforma.ui.selection_toolbar import ACTION_MATE

        window.move(180, 90)
        window.show()
        qapp.processEvents()
        bar = window._ensure_selection_toolbar()
        at = QPoint(500, 400)
        bar.offer((ACTION_MATE,), at=at)
        assert bar.pos() == QPoint(516, 416)
        monkeypatch.setattr(QCursor, 'pos', staticmethod(lambda: at))
        bar._poll_away()
        assert bar.is_offered is True
        monkeypatch.setattr(
            QCursor, 'pos', staticmethod(lambda: QPoint(700, 400)))
        bar._poll_away()
        assert bar.is_offered is False

    def test_leave_after_hover_dismisses_the_bar(self, qapp, window, gl):
        from kenforma.ui.selection_toolbar import ACTION_MATE

        bar = window._ensure_selection_toolbar()
        bar.offer((ACTION_MATE,), at=QPoint(500, 400))
        assert bar.is_offered is True
        bar.leaveEvent(QEvent(QEvent.Type.Leave))
        assert bar.is_offered is False

    def test_part_run_ctrl_click_names_the_face(self, window, gl):
        from kenforma.ui.named_face_model import FaceRow

        window._named_face_row = (
            lambda inst, ident: FaceRow(identifier=ident, status='active'))
        window._mate_result.assembly = None
        click_modifier(window, Qt.KeyboardModifier.NoModifier)
        window._on_face_selected(FacePick('plate_bottom', 'Plate.top'))
        click_modifier(window, Qt.KeyboardModifier.ControlModifier)
        window._on_face_selected(FacePick('plate_top', 'Plate.bottom'))
        assert window._statusbar._msg_label.text() == (
            'plate_top · Plate.bottom (2 selected)')
