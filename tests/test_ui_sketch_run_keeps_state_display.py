"""#3178 / #3148 / #3186 — Run while a sketch is open keeps the mode and the view.

Display-marked and listed in QUICK_XVFB_EXTRA so hardware quick's
xvfb step runs these pins on a PR. The GL widget is a QWidget host
with a real OrbitCamera; this file does not construct
KenformaGLViewport.

#3182 keeps the armed draw/Select tool and the Normal To camera.
#3186 extends that preserve to constraint, Trim, and Smart Dimension,
latches ``document_camera_fitted`` when a solid appears while sitting
(GPU N1), and pins the different-document open paths (GPU N3) plus
``load_assembly`` putting the sitting sketch back (QA2 N1).
"""

from __future__ import annotations

from pathlib import Path

import pytest

from ._qt import require_editor_qt
from ._ui_window import closing, without_gl

require_editor_qt()

from PyQt6.QtCore import QEvent, QPointF, QSettings, Qt  # noqa: E402
from PyQt6.QtGui import QKeyEvent, QMouseEvent  # noqa: E402
from PyQt6.QtWidgets import QApplication, QWidget  # noqa: E402

from kenforma.ui.gl.camera import OrbitCamera  # noqa: E402
from kenforma.ui.mainwindow import KenformaMainWindow  # noqa: E402
from kenforma.ui.safe_camera import read_pose  # noqa: E402
from kenforma.ui.sketch_constraint import (  # noqa: E402
    KIND_HORIZONTAL, OverlayLine, overlay_entities,
)
from kenforma.ui.sketch_draw import (  # noqa: E402
    TOOL_LINE, TOOL_SELECT, SketchStroke,
)
from kenforma.ui.sketch_trim import KIND_TRIM  # noqa: E402
from kenforma.ui.sketch_entity_feedback import DEFAULT_PX_PER_M  # noqa: E402
from kenforma.ui.sketch_normal_to import looks_along_plus_normal  # noqa: E402
from kenforma.ui.sketch_snap import SNAP_HIT_PX  # noqa: E402
from kenforma.ui.viewcube import home_angles  # noqa: E402

pytestmark = pytest.mark.display

_SOLID = """\
# Classification: UNCONTROLLED
from kenforma.units import UnitSystem, mm
from kenforma.part import Part, Material
from kenforma.color import ColorRegistry

part = Part(
    name='pad',
    units=UnitSystem('mm', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)

@part.sketch(part.XY_plane)
def profile(sk):
    side = 40.0 * mm
    zero = 0.0 * mm
    sk.polyline(
        [(zero, zero), (side, zero), (side, side), (zero, side)],
        name='outline',
    )
    return sk

part.extrude(profile, depth=8.0 * mm, name='Pad')
"""


class _CameraGL(QWidget):
    """Forwards keep_camera; frames at the iso when it is False."""

    def __init__(self):
        super().__init__()
        self._camera = OrbitCamera()
        self.keep_flags = []

    def load_part(self, part, *, keep_camera: bool = False):
        del part
        self.keep_flags.append(bool(keep_camera))
        if not keep_camera:
            self._camera.frame_empty_document()
        return False

    def load_assembly(self, assembly, *, keep_camera: bool = False):
        del assembly
        self.keep_flags.append(bool(keep_camera))
        if not keep_camera:
            self._camera.frame_empty_document()
        return False


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


@pytest.fixture
def window(qapp, tmp_path, monkeypatch):
    del qapp
    settings_file = tmp_path / 'kenforma.ini'
    projects = tmp_path / 'projects'
    projects.mkdir()
    (projects / '.git').mkdir()

    def _settings(self):
        return QSettings(str(settings_file), QSettings.Format.IniFormat)

    monkeypatch.setattr(KenformaMainWindow, '_settings', _settings)
    home = tmp_path / 'home'
    home.mkdir()
    monkeypatch.setattr(Path, 'home', classmethod(lambda cls: home))
    monkeypatch.delenv('XDG_CACHE_HOME', raising=False)
    monkeypatch.delenv('LOCALAPPDATA', raising=False)
    with without_gl():
        w = KenformaMainWindow()
    gl = _CameraGL()
    w._viewport._gl_widget = gl
    w._viewport._get_or_create_gl = lambda: gl
    w._run_timer.stop()
    recovery = getattr(w, '_recovery_timer', None)
    if recovery is not None:
        recovery.stop()
    yield w
    closing(w, destroy=True)


def _gl(window):
    return window._viewport._gl_widget


def _new(window):
    window._dirty = False
    window.new_document()
    window._run_timer.stop()
    recovery = getattr(window, '_recovery_timer', None)
    if recovery is not None:
        recovery.stop()


def _sit_xy(window):
    window._sketch_on_standard('xy')
    window._finish_sketch_entry_camera()
    placed = window._viewport.sketch_plane
    assert placed is not None
    return placed


def _assert_normal(window, placed):
    cam = _gl(window)._camera
    assert looks_along_plus_normal(cam, placed.frame, atol=1e-6)


def _draw_line(window, start, end):
    window._on_sketch_drawn(SketchStroke('line', start, end))
    result = getattr(window, '_mate_result', None)
    assert result is not None and result.success
    assert result.part is not None


def _overlay_line_hit(window, *, index=0, t=0.30):
    """UV on an overlay line far enough from its ends for a click."""
    line = [
        item for item in overlay_entities(
            window._editor.text(), window._viewport.sketch_plane)
        if isinstance(item, OverlayLine)
    ][index]
    start = (float(line.start_uv[0]), float(line.start_uv[1]))
    end = (float(line.end_uv[0]), float(line.end_uv[1]))
    hit = (
        start[0] + t * (end[0] - start[0]),
        start[1] + t * (end[1] - start[1]),
    )
    span = ((end[0] - start[0]) ** 2 + (end[1] - start[1]) ** 2) ** 0.5
    assert t * span * DEFAULT_PX_PER_M > SNAP_HIT_PX
    return line, hit


def _click_overlay(window, hit):
    """One left press/release at ``hit`` UV. Same path as a real click."""
    viewport = window._viewport
    viewport._sketch_px_per_m = lambda _uv, _pos=None: DEFAULT_PX_PER_M
    viewport._uv_at_event = lambda _event: hit
    gl = viewport._gl_widget
    pos = QPointF(80.0, 80.0)
    press = QMouseEvent(
        QEvent.Type.MouseButtonPress, pos, pos,
        Qt.MouseButton.LeftButton, Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier)
    release = QMouseEvent(
        QEvent.Type.MouseButtonRelease, pos, pos,
        Qt.MouseButton.LeftButton, Qt.MouseButton.NoButton,
        Qt.KeyboardModifier.NoModifier)
    assert viewport.eventFilter(gl, press) is True
    assert viewport.eventFilter(gl, release) is True


def _click_uv(window, uv, pos):
    """One real left click at ``uv``. Goes through the draw session."""
    viewport = window._viewport
    viewport._sketch_px_per_m = lambda _uv, _pos=None: DEFAULT_PX_PER_M
    viewport._uv_at_event = lambda _event: uv
    gl = viewport._gl_widget
    press = QMouseEvent(
        QEvent.Type.MouseButtonPress, pos, pos,
        Qt.MouseButton.LeftButton, Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier)
    release = QMouseEvent(
        QEvent.Type.MouseButtonRelease, pos, pos,
        Qt.MouseButton.LeftButton, Qt.MouseButton.NoButton,
        Qt.KeyboardModifier.NoModifier)
    assert viewport.eventFilter(gl, press) is True
    assert viewport.eventFilter(gl, release) is True


def test_three_real_clicks_write_two_chained_line_segments(window):
    """#3419: Line click-click survives the edit-triggered re-run.

    Each segment write runs ``_run_now_after_edit`` → ``load_part`` →
    ``clear_sketch_plane``, which used to ``session.cancel()``. Three
    real clicks must leave two chained segments, and Construction
    must still toggle mid-chain.
    """
    _new(window)
    _sit_xy(window)
    window._set_sketch_tool(TOOL_LINE)
    viewport = window._viewport
    viewport.set_sketch_snap(False)
    session = viewport._draw_session
    assert session is not None

    _click_uv(window, (0.00, 0.00), QPointF(40.0, 80.0))
    assert window._editor.text().count('sk.line(') == 0
    assert session.line_chain_pending() is True
    assert viewport._draw_session is session

    _click_uv(window, (0.04, 0.00), QPointF(120.0, 80.0))
    result = getattr(window, '_mate_result', None)
    assert result is not None and result.success
    assert window._editor.text().count('sk.line(') == 1
    assert viewport._draw_session is session
    assert session.line_chain_pending() is True

    window._sketch_construction_action.trigger()
    assert session.construction is True
    assert session.line_chain_pending() is True

    _click_uv(window, (0.04, 0.03), QPointF(120.0, 20.0))
    result = getattr(window, '_mate_result', None)
    assert result is not None and result.success
    text = window._editor.text()
    assert text.count('sk.line(') == 2
    assert 'sk.construction(' in text
    assert viewport._draw_session is session
    assert session.line_chain_pending() is True
    assert session.construction is True


def _overlay_lines_from_window(window):
    return [
        item for item in overlay_entities(
            window._editor.text(), window._viewport.sketch_plane)
        if isinstance(item, OverlayLine)
    ]


def _esc(window):
    esc = QKeyEvent(
        QEvent.Type.KeyPress, Qt.Key.Key_Escape,
        Qt.KeyboardModifier.NoModifier)
    window.keyPressEvent(esc)


def _dblclick_uv(window, uv, pos):
    viewport = window._viewport
    viewport._sketch_px_per_m = lambda _uv, _pos=None: DEFAULT_PX_PER_M
    viewport._uv_at_event = lambda _event: uv
    gl = viewport._gl_widget
    dbl = QMouseEvent(
        QEvent.Type.MouseButtonDblClick, pos, pos,
        Qt.MouseButton.LeftButton, Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier)
    assert viewport.eventFilter(gl, dbl) is True


def _arm_line_chain(window, *, snap):
    _new(window)
    _sit_xy(window)
    window._set_sketch_tool(TOOL_LINE)
    viewport = window._viewport
    viewport.set_sketch_snap(snap)
    session = viewport._draw_session
    assert session is not None
    return viewport, session


def test_three_real_clicks_with_snap_share_the_junction(window):
    """#3424 A2 / T1: snap-on chain — segment 2 starts at segment 1's end."""
    viewport, session = _arm_line_chain(window, snap=True)

    _click_uv(window, (0.01, 0.01), QPointF(40.0, 80.0))
    assert window._editor.text().count('sk.line(') == 0
    assert session.line_chain_pending() is True

    _click_uv(window, (0.05, 0.02), QPointF(120.0, 70.0))
    result = getattr(window, '_mate_result', None)
    assert result is not None and result.success
    assert window._editor.text().count('sk.line(') == 1
    assert viewport._draw_session is session
    assert session.line_chain_pending() is True

    _click_uv(window, (0.03, 0.05), QPointF(90.0, 20.0))
    result = getattr(window, '_mate_result', None)
    assert result is not None and result.success
    text = window._editor.text()
    assert text.count('sk.line(') == 2
    lines = _overlay_lines_from_window(window)
    assert len(lines) == 2
    assert lines[1].start_name == lines[0].end_name
    assert lines[1].start_name
    assert (
        'sk.coincident(' in text
        or text.count(lines[1].start_name) >= 2)
    assert viewport._draw_session is session
    assert session.line_chain_pending() is True


def test_esc_after_two_segments_ends_the_chain(window):
    """#3424 T1: Esc ends the chain and writes no stray segment."""
    viewport, session = _arm_line_chain(window, snap=False)
    _click_uv(window, (0.00, 0.00), QPointF(40.0, 80.0))
    _click_uv(window, (0.04, 0.00), QPointF(120.0, 80.0))
    _click_uv(window, (0.04, 0.03), QPointF(120.0, 20.0))
    assert window._editor.text().count('sk.line(') == 2
    assert session.line_chain_pending() is True

    _esc(window)
    assert window._editor.text().count('sk.line(') == 2
    assert session.line_chain_pending() is False
    assert viewport._chain_committed is False


def test_double_click_after_two_segments_ends_the_chain(window):
    """#3424 T1: double-click ends the chain and writes no stray segment."""
    viewport, session = _arm_line_chain(window, snap=False)
    _click_uv(window, (0.00, 0.00), QPointF(40.0, 80.0))
    _click_uv(window, (0.04, 0.00), QPointF(120.0, 80.0))
    _click_uv(window, (0.04, 0.03), QPointF(120.0, 20.0))
    assert window._editor.text().count('sk.line(') == 2
    assert session.line_chain_pending() is True

    _dblclick_uv(window, (0.04, 0.03), QPointF(120.0, 20.0))
    assert window._editor.text().count('sk.line(') == 2
    assert session.line_chain_pending() is False
    assert viewport._chain_committed is False


def test_undo_removes_one_chained_segment_at_a_time(window):
    """#3424 T2: Ctrl+Z undoes the last segment, not only the waiting chain."""
    viewport, session = _arm_line_chain(window, snap=True)
    _click_uv(window, (0.01, 0.01), QPointF(40.0, 80.0))
    _click_uv(window, (0.05, 0.02), QPointF(120.0, 70.0))
    _click_uv(window, (0.03, 0.05), QPointF(90.0, 20.0))
    text = window._editor.text()
    assert text.count('sk.line(') == 2
    first = _overlay_lines_from_window(window)
    junction = first[1].start_name
    assert junction == first[0].end_name

    window._undo()
    text = window._editor.text()
    assert text.count('sk.line(') == 1
    remaining = _overlay_lines_from_window(window)
    assert len(remaining) == 1
    assert remaining[0].end_name == first[0].end_name
    live = viewport._draw_session
    assert live is not None
    assert live.line_chain_pending() is False
    assert viewport._chain_committed is False

    _click_uv(window, (0.02, 0.04), QPointF(60.0, 30.0))
    assert window._editor.text().count('sk.line(') == 1
    assert live.line_chain_pending() is True

    window._undo()
    assert window._editor.text().count('sk.line(') == 1
    window._undo()
    assert window._editor.text().count('sk.line(') == 0


def test_f5_mid_chain_starts_a_fresh_chain(window):
    """#3424 B1: F5 cancels the parked chain so the next click starts fresh."""
    viewport, session = _arm_line_chain(window, snap=False)
    _click_uv(window, (0.00, 0.00), QPointF(40.0, 80.0))
    _click_uv(window, (0.04, 0.00), QPointF(120.0, 80.0))
    assert window._editor.text().count('sk.line(') == 1
    assert session.line_chain_pending() is True

    window._run_now()
    result = getattr(window, '_mate_result', None)
    assert result is not None and result.success
    live = viewport._draw_session
    assert live is not None
    assert live is not session
    assert live.line_chain_pending() is False
    assert viewport._chain_committed is False

    _click_uv(window, (0.02, 0.03), QPointF(80.0, 40.0))
    assert window._editor.text().count('sk.line(') == 1
    assert live.line_chain_pending() is True


def test_first_and_second_stroke_keep_normal_to_and_exit_restores(window):
    """#3148: File → New, sit XY, a real Run must not jump to iso."""
    _new(window)
    before = read_pose(_gl(window)._camera)
    placed = _sit_xy(window)
    _assert_normal(window, placed)
    assert window._viewport.document_camera_fitted is False

    _draw_line(window, (0.01, 0.0), (0.03, 0.02))
    _assert_normal(window, window._viewport.sketch_plane)
    assert window._viewport.document_camera_fitted is False
    assert _gl(window).keep_flags[-1] is True
    assert window._editor.text().count('sk.line(') == 1

    _draw_line(window, (0.04, 0.0), (0.06, 0.02))
    _assert_normal(window, window._viewport.sketch_plane)
    assert window._viewport.document_camera_fitted is False
    assert _gl(window).keep_flags[-1] is True
    assert window._editor.text().count('sk.line(') == 2

    window._exit_sketch()
    assert window._viewport.sketch_tool == 'auto'
    after = read_pose(_gl(window)._camera)
    assert after is not None and before is not None
    assert after.azimuth == before.azimuth
    assert after.elevation == before.elevation
    assert after.distance == before.distance
    assert tuple(after.target) == tuple(before.target)


def test_select_then_run_keeps_select_and_view(window):
    """#3178: Select, then Run — tool, view, and the next click stay put."""
    _new(window)
    placed = _sit_xy(window)
    _draw_line(window, (0.01, 0.0), (0.03, 0.02))
    window._set_sketch_tool(TOOL_SELECT)
    assert window._viewport.sketch_tool == TOOL_SELECT
    _assert_normal(window, placed)

    window._run_now()
    result = getattr(window, '_mate_result', None)
    assert result is not None and result.success
    assert window._viewport.sketch_tool == TOOL_SELECT
    _assert_normal(window, window._viewport.sketch_plane)
    assert _gl(window).keep_flags[-1] is True

    before = window._editor.text()
    line, hit = _overlay_line_hit(window)
    _click_overlay(window, hit)
    selected = [item.name for item in window._viewport.selected_overlay_lines]
    assert line.name in selected
    assert window._editor.text() == before
    assert window._editor.text().count('sk.line(') == 1


def test_first_run_without_sitting_still_frames_iso(window):
    """A first Run with no sketch sitting still frames at the iso."""
    _new(window)
    cam = _gl(window)._camera
    cam.azimuth = 0.0
    cam.elevation = 89.9
    cam.distance = 0.42
    window._editor.setText(_SOLID)
    window._run_timer.stop()
    window._run()
    result = getattr(window, '_mate_result', None)
    assert result is not None and result.success and result.part is not None
    assert window._viewport.sketch_plane is None
    assert _gl(window).keep_flags[-1] is False
    home_az, home_el = home_angles()
    assert cam.azimuth == pytest.approx(home_az)
    assert cam.elevation == pytest.approx(home_el)


def test_open_other_file_while_sitting_frames_iso(window, tmp_path):
    """A different document must still frame, even if a sketch was sitting."""
    _new(window)
    _sit_xy(window)
    cam = _gl(window)._camera
    assert looks_along_plus_normal(
        cam, window._viewport.sketch_plane.frame, atol=1e-6)
    other = tmp_path / 'pad.kenforma'
    other.write_text(_SOLID, encoding='utf-8')
    window._dirty = False
    window._load_file(other)
    window._run_timer.stop()
    result = getattr(window, '_mate_result', None)
    assert result is not None and result.success and result.part is not None
    assert window._viewport.sketch_plane is None
    assert _gl(window).keep_flags[-1] is False
    home_az, home_el = home_angles()
    assert cam.azimuth == pytest.approx(home_az)
    assert cam.elevation == pytest.approx(home_el)


def _arm_and_run(window, arm):
    """Arm a sketch mode, then a real Run. Product gates stay live."""
    arm()
    window._run_now()
    result = getattr(window, '_mate_result', None)
    assert result is not None and result.success


def test_constraint_then_run_keeps_constraint(window):
    """#3186: relation mode survives a real Run; the next click writes it."""
    _new(window)
    placed = _sit_xy(window)
    _draw_line(window, (0.01, 0.0), (0.03, 0.02))
    window._viewport.set_selected_overlay_lines(())
    _arm_and_run(
        window, lambda: window._set_sketch_constraint_kind(KIND_HORIZONTAL))
    assert window._viewport.constraint_kind == KIND_HORIZONTAL
    assert window._viewport.trim_kind is None
    assert window._viewport.smart_dimension is False
    _assert_normal(window, window._viewport.sketch_plane or placed)
    action = next(
        act for key, act in window._sketch_constraint_actions
        if key == KIND_HORIZONTAL)
    assert action.isChecked() is True

    before = window._editor.text()
    _line, hit = _overlay_line_hit(window)
    _click_overlay(window, hit)
    after = window._editor.text()
    assert after.count('sk.line(') == 1
    assert 'sk.constrain' in after
    assert 'sk.horizontal' in after
    assert after != before


def test_trim_then_run_keeps_trim(window):
    """#3186: Trim survives a real Run; the next click trims a span."""
    _new(window)
    placed = _sit_xy(window)
    _draw_line(window, (0.00, 0.00), (0.04, 0.00))
    _draw_line(window, (0.02, -0.02), (0.02, 0.02))
    _arm_and_run(window, lambda: window._set_sketch_trim_kind(KIND_TRIM))
    assert window._viewport.trim_kind == KIND_TRIM
    assert window._viewport.constraint_kind is None
    assert window._viewport.smart_dimension is False
    _assert_normal(window, window._viewport.sketch_plane or placed)
    action = next(
        act for key, act in window._sketch_trim_actions if key == KIND_TRIM)
    assert action.isChecked() is True

    before = window._editor.text()
    _line, hit = _overlay_line_hit(window, index=0, t=0.25)
    _click_overlay(window, hit)
    after = window._editor.text()
    assert after != before
    assert after.count('sk.line(') == 2
    assert window._viewport.trim_kind == KIND_TRIM


def test_smart_dimension_then_run_keeps_dimension(window):
    """#3186: Smart Dimension survives a real Run; the next click picks."""
    _new(window)
    placed = _sit_xy(window)
    _draw_line(window, (0.01, 0.0), (0.03, 0.02))
    assert window._start_smart_dimension() is True
    assert window._viewport.smart_dimension is True
    window._run_now()
    result = getattr(window, '_mate_result', None)
    assert result is not None and result.success
    assert window._viewport.smart_dimension is True
    assert window._viewport.constraint_kind is None
    assert window._viewport.trim_kind is None
    assert getattr(window, '_smart_session', None) is not None
    _assert_normal(window, window._viewport.sketch_plane or placed)
    action = getattr(window, '_sketch_dimension_action', None)
    assert action is not None and action.isChecked() is True

    before = window._editor.text()
    line, hit = _overlay_line_hit(window)
    # Stub UV and the camera so pointer scale is DEFAULT_PX_PER_M.
    # A live camera step against a stubbed UV inflates the hit radius.
    gl = window._viewport._gl_widget
    camera = gl._camera
    gl._camera = None
    try:
        _click_overlay(window, hit)
    finally:
        gl._camera = camera
    session = window._smart_session
    assert session is not None
    assert session.picks
    picked = session.picks[0]
    assert getattr(picked, 'name', None) == line.name
    assert window._editor.text().count('sk.line(') == before.count('sk.line(') == 1


def test_solid_appearing_while_sitting_latches_fitted(window):
    """#3186 / GPU N1: a solid while sitting latches fitted; Exit then Run keeps."""
    _new(window)
    placed = _sit_xy(window)
    _assert_normal(window, placed)
    assert window._viewport.document_camera_fitted is False

    window._editor.setText(_SOLID)
    window._run_timer.stop()
    window._run()
    result = getattr(window, '_mate_result', None)
    assert result is not None and result.success and result.part is not None
    assert window._viewport.sketch_plane is not None
    assert window._viewport.document_camera_fitted is True
    assert _gl(window).keep_flags[-1] is True
    _assert_normal(window, window._viewport.sketch_plane)

    window._exit_sketch()
    assert window._viewport.sketch_plane is None
    before = read_pose(_gl(window)._camera)
    window._run()
    after = read_pose(_gl(window)._camera)
    assert _gl(window).keep_flags[-1] is True
    assert after is not None and before is not None
    assert after.azimuth == before.azimuth
    assert after.elevation == before.elevation
    assert after.distance == before.distance
    assert tuple(after.target) == tuple(before.target)


def test_open_recent_while_sitting_frames_iso(window, tmp_path):
    """#3186 / GPU N3: Open Recent of another file still frames."""
    _new(window)
    _sit_xy(window)
    other = tmp_path / 'recent_pad.kenforma'
    other.write_text(_SOLID, encoding='utf-8')
    window._dirty = False
    window._add_to_recent(other)
    window._open_recent(str(other.resolve()))
    window._run_timer.stop()
    result = getattr(window, '_mate_result', None)
    assert result is not None and result.success and result.part is not None
    assert window._viewport.sketch_plane is None
    assert _gl(window).keep_flags[-1] is False
    cam = _gl(window)._camera
    home_az, home_el = home_angles()
    assert cam.azimuth == pytest.approx(home_az)
    assert cam.elevation == pytest.approx(home_el)


def test_open_recovery_file_while_sitting_frames_iso(window, tmp_path):
    """#3186 / GPU N3: opening a recovery path goes through the reset helper."""
    _new(window)
    _sit_xy(window)
    recovery = tmp_path / 'unsaved_20261004_120000.kenforma'
    recovery.write_text(_SOLID, encoding='utf-8')
    window._dirty = False
    window._load_file(recovery)
    window._run_timer.stop()
    result = getattr(window, '_mate_result', None)
    assert result is not None and result.success and result.part is not None
    assert window._viewport.sketch_plane is None
    assert _gl(window).keep_flags[-1] is False
    cam = _gl(window)._camera
    home_az, home_el = home_angles()
    assert cam.azimuth == pytest.approx(home_az)
    assert cam.elevation == pytest.approx(home_el)


_ASSEMBLY = """\
# Classification: UNCONTROLLED
from kenforma.units import UnitSystem, mm
from kenforma.assembly import Assembly

assembly = Assembly(
    name='empty_stack',
    units=UnitSystem('mm', 'degree'),
)
"""

_ASSEMBLY_WITH_PLATE = """\
# Classification: UNCONTROLLED
from kenforma.units import UnitSystem, mm
from kenforma.assembly import Assembly

assembly = Assembly(
    name='pad_stack',
    units=UnitSystem('mm', 'degree'),
)
plate = assembly.insert('plate.kenforma', name='plate')
"""


def _assert_sketch_left_clean(window):
    """Plane gone, default tool, iso camera — New / Close / other-file Open."""
    viewport = window._viewport
    assert viewport.sketch_plane is None
    assert viewport.sketch_tool == 'auto'
    assert viewport.constraint_kind is None
    assert viewport.trim_kind is None
    assert viewport.smart_dimension is False
    cam = _gl(window)._camera
    home_az, home_el = home_angles()
    assert cam.azimuth == pytest.approx(home_az)
    assert cam.elevation == pytest.approx(home_el)


def test_file_new_while_sitting_leaves_the_sketch(window):
    """#3186: File → New while sitting drops the plane, tool, and Normal To."""
    _new(window)
    _sit_xy(window)
    window._set_sketch_trim_kind(KIND_TRIM)
    window._dirty = False
    window.new_document()
    window._run_timer.stop()
    _assert_sketch_left_clean(window)
    assert _gl(window).keep_flags[-1] is False


def test_file_close_while_sitting_leaves_the_sketch(window):
    """#3186: File → Close while sitting drops the plane, tool, and Normal To."""
    _new(window)
    _sit_xy(window)
    window._viewport.set_selected_overlay_lines(())
    window._set_sketch_constraint_kind(KIND_HORIZONTAL)
    window._dirty = False
    window.close_document()
    _assert_sketch_left_clean(window)


def test_document_openers_go_through_reset_document_tree_state(
        window, tmp_path, monkeypatch):
    """#3186 / GPU N3: Open, Recent, recovery, New, and Close all reset."""
    from PyQt6.QtWidgets import QFileDialog

    calls = []
    original = window._reset_document_tree_state

    def wrapped():
        calls.append(True)
        return original()

    monkeypatch.setattr(window, '_reset_document_tree_state', wrapped)
    other = tmp_path / 'opener_pad.kenforma'
    other.write_text(_SOLID, encoding='utf-8')
    recovery = tmp_path / 'unsaved_20261004_130000.kenforma'
    recovery.write_text(_SOLID, encoding='utf-8')
    monkeypatch.setattr(
        QFileDialog, 'getOpenFileName',
        staticmethod(lambda *_a, **_k: (str(other), '')),
    )

    def sit():
        window._dirty = False
        _new(window)
        _sit_xy(window)
        window._dirty = False
        calls.clear()

    sit()
    window.open_document()
    window._run_timer.stop()
    assert calls == [True]
    assert window._viewport.sketch_plane is None

    sit()
    window._add_to_recent(other)
    window._open_recent(str(other.resolve()))
    window._run_timer.stop()
    assert calls == [True]
    assert window._viewport.sketch_plane is None

    sit()
    window._load_file(recovery)
    window._run_timer.stop()
    assert calls == [True]
    assert window._viewport.sketch_plane is None

    sit()
    window.new_document()
    window._run_timer.stop()
    assert calls == [True]
    _assert_sketch_left_clean(window)

    sit()
    window.close_document()
    assert calls == [True]
    _assert_sketch_left_clean(window)


def test_assembly_solid_while_sitting_latches_fitted(window, tmp_path):
    """#3186 / GPU N6: a component solid while sitting latches fitted."""
    folder = tmp_path / 'pad_stack'
    folder.mkdir()
    (folder / 'plate.kenforma').write_text(_SOLID, encoding='utf-8')
    asm = folder / 'stack.kenforma'
    asm.write_text(_ASSEMBLY_WITH_PLATE, encoding='utf-8')
    _new(window)
    placed = _sit_xy(window)
    _assert_normal(window, placed)
    assert window._viewport.document_camera_fitted is False
    window._file_path = asm
    window._editor.setText(_ASSEMBLY_WITH_PLATE)
    window._run_timer.stop()
    window._run_now()
    result = getattr(window, '_mate_result', None)
    assert result is not None and result.success
    assert result.assembly is not None
    assert result.assembly.n_instances == 1
    assert window._viewport.sketch_plane is not None
    assert window._viewport.document_camera_fitted is True
    assert _gl(window).keep_flags[-1] is True
    _assert_normal(window, window._viewport.sketch_plane)


def test_assembly_run_while_sitting_keeps_the_sketch(window):
    """#3186 / QA2 N1: load_assembly puts the sitting sketch and mode back."""
    _new(window)
    placed = _sit_xy(window)
    window._set_sketch_trim_kind(KIND_TRIM)
    assert window._viewport.trim_kind == KIND_TRIM
    window._editor.setText(_ASSEMBLY)
    window._run_timer.stop()
    window._run_now()
    result = getattr(window, '_mate_result', None)
    assert result is not None and result.success
    assert result.assembly is not None
    assert window._viewport.sketch_plane is not None
    assert window._viewport.trim_kind == KIND_TRIM
    _assert_normal(window, window._viewport.sketch_plane or placed)
    assert _gl(window).keep_flags[-1] is True
