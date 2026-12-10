"""
#2922 — Smart Dimension from the UI, the way a user drives it.

Activate the tool from the toolbar / View menu action, the canvas
right-click row, or D. Click entities through the viewport event
filter (not ``session.press`` / ``_start_smart_dimension``). Place,
Enter through the key filter, and assert a driving constraint is
written and the sketch solves.

Offscreen Qt. The GL widget is a parented stub with a camera so
hit-testing has ``px_per_m``. No ``display`` marker: this is the
plain-tier repro, not the xvfb paint check.
"""

from __future__ import annotations

import math

import pytest

from ._qt import require_editor_qt
from ._ui_window import closing, without_gl

require_editor_qt()

from PyQt6.QtCore import QEvent, QPointF, Qt                       # noqa: E402
from PyQt6.QtGui import QKeyEvent, QMouseEvent                     # noqa: E402
from PyQt6.QtWidgets import QApplication, QWidget                  # noqa: E402

from kenforma.sketch import Sketch, SketchPlane                    # noqa: E402
from kenforma.ui.context_menu import (                             # noqa: E402
    EMPTY, KEY_SKETCH_SMART_DIMENSION, Target,
)
from kenforma.ui.mainwindow import KenformaMainWindow              # noqa: E402
from kenforma.ui.sketch_dimension_infer import (                   # noqa: E402
    MSG_DIAMETER, MSG_HV, MSG_PARALLEL, choose_hover, overlay_hits,
    px_per_m_from_steps,
)
from kenforma.ui.sketch_draw import uv_at_pixel                    # noqa: E402
from kenforma.ui.sketch_on_plane import place_on_standard          # noqa: E402
from kenforma.units import UnitSystem, degree, mm                  # noqa: E402


LINE_SRC = '''\
from kenforma.units import mm, degree
from kenforma.part import Part
part = Part(name="plate")
@part.sketch(part.XY_plane)
def sketch(sk):
    A = sk.point(0.0 * mm, 0.0 * mm, name="A")
    B = sk.point(50.0 * mm, 0.0 * mm, name="B")
    L1 = sk.line(A, B, name="L1")
    return sk
'''

POINTS_SRC = '''\
from kenforma.units import mm, degree
from kenforma.part import Part
part = Part(name="plate")
@part.sketch(part.XY_plane)
def sketch(sk):
    A = sk.point(10.0 * mm, 10.0 * mm, name="A")
    B = sk.point(40.0 * mm, 30.0 * mm, name="B")
    return sk
'''

ANGLE_SRC = '''\
from kenforma.units import mm, degree
from kenforma.part import Part
part = Part(name="plate")
@part.sketch(part.XY_plane)
def sketch(sk):
    A = sk.point(10.0 * mm, 10.0 * mm, name="A")
    B = sk.point(40.0 * mm, 10.0 * mm, name="B")
    C = sk.point(10.0 * mm, 40.0 * mm, name="C")
    L1 = sk.line(A, B, name="L1")
    L2 = sk.line(A, C, name="L2")
    return sk
'''

PARALLEL_SRC = '''\
from kenforma.units import mm, degree
from kenforma.part import Part
part = Part(name="plate")
@part.sketch(part.XY_plane)
def sketch(sk):
    A = sk.point(10.0 * mm, 10.0 * mm, name="A")
    B = sk.point(40.0 * mm, 10.0 * mm, name="B")
    C = sk.point(10.0 * mm, 25.0 * mm, name="C")
    D = sk.point(40.0 * mm, 25.0 * mm, name="D")
    L1 = sk.line(A, B, name="L1")
    L2 = sk.line(C, D, name="L2")
    return sk
'''

ARC_SRC = '''\
from kenforma.units import mm, degree
from kenforma.part import Part
part = Part(name="plate")
@part.sketch(part.XY_plane)
def sketch(sk):
    O = sk.point(20.0 * mm, 20.0 * mm, name="O")
    A1 = sk.arc(O, 10.0 * mm, 0.0 * degree, 90.0 * degree, name="A1")
    return sk
'''

CIRCLE_SRC = '''\
from kenforma.units import mm, degree
from kenforma.part import Part
part = Part(name="plate")
@part.sketch(part.XY_plane)
def sketch(sk):
    O = sk.point(20.0 * mm, 20.0 * mm, name="O")
    C1 = sk.circle(O, 10.0 * mm, name="C1")
    return sk
'''

SLANT_SRC = '''\
from kenforma.units import mm, degree
from kenforma.part import Part
part = Part(name="plate")
@part.sketch(part.XY_plane)
def sketch(sk):
    A = sk.point(10.0 * mm, 10.0 * mm, name="A")
    B = sk.point(40.0 * mm, 40.0 * mm, name="B")
    L1 = sk.line(A, B, name="L1")
    return sk
'''

HV_NOTICE = (
    'Horizontal and vertical are not available yet. '
    'Placing an aligned dimension.'
)


class _Camera:
    def __init__(self):
        import numpy as np
        self._pos = np.array([0.025, -0.12, 0.18], dtype=float)
        self.target = np.array([0.025, 0.0, 0.0], dtype=float)
        self.fov = 35.0

    def position(self):
        return self._pos


class _Overlay:
    def set_sketch_frame(self, frame, label='', feature=None):
        return None

    def clear_sketch_frame(self):
        return None

    def set_dimension_preview(self, state=None):
        return None

    def set_selected_names(self, names=()):
        return None

    def set_draft(self, draft=None):
        return None

    def clear_draft(self):
        return None

    def set_dynamic_mirror_axis(self, axis):
        return None

    def update(self):
        return None


class _StubGL(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.resize(800, 600)
        self._camera = _Camera()
        self._overlay = _Overlay()


class _Feat:
    kind = 'sketch'

    def __init__(self, sketch, *, name=None):
        self.name = name or getattr(sketch, 'name', None) or 'sketch'
        plane = getattr(sketch, 'plane', None)
        value = str(getattr(plane, 'value', plane) or 'XY')
        self.params = {
            'sketch': sketch,
            'plane': value,
            'plane_offset': 0.0,
            'function': self.name,
        }
        self.lineno = 0


class _Part:
    name = 'plate'

    def __init__(self, sketch):
        self.features = [_Feat(sketch)]


def _xy_live(units=None, name='plate'):
    return Sketch(
        SketchPlane.XY, units or UnitSystem('mm', 'degree'), name=name)


def _sketch_assignment_lineno(source):
    """Decorator line of the first ``@part.sketch`` — the assignment pin."""
    for index, line in enumerate(source.splitlines(), start=1):
        if line.lstrip().startswith('@part.sketch'):
            return index
    raise AssertionError('no @part.sketch assignment in source')


def _bind_sitting(window, sketch):
    """Sit the stub feature on the XY plane it declares. Pin it."""
    part = _Part(sketch)
    editor = getattr(window, '_editor', None)
    source = editor.text() if editor is not None else ''
    if source:
        feat = part.features[0]
        feat.lineno = _sketch_assignment_lineno(source)
        for line in source.splitlines():
            stripped = line.lstrip()
            if stripped.startswith('def '):
                feat.name = stripped[4:].split('(', 1)[0].strip()
                feat.params['function'] = feat.name
                break
    window._last_part = part
    window._viewport._part = part
    placed = place_on_standard('xy')
    assert window._viewport.set_sketch_plane(
        placed, feature=part.features[0]) is True
    return part


def _live_line():
    sk = _xy_live()
    a = sk.point(0.0 * mm, 0.0 * mm, name='A')
    b = sk.point(50.0 * mm, 0.0 * mm, name='B')
    line = sk.line(a, b, name='L1')
    sk.constrain(sk.fixed_point(a), sk.horizontal(line))
    return sk


def _live_points():
    sk = _xy_live()
    sk.point(10.0 * mm, 10.0 * mm, name='A')
    sk.point(40.0 * mm, 30.0 * mm, name='B')
    return sk


def _live_angle():
    sk = _xy_live()
    a = sk.point(10.0 * mm, 10.0 * mm, name='A')
    b = sk.point(40.0 * mm, 10.0 * mm, name='B')
    c = sk.point(10.0 * mm, 40.0 * mm, name='C')
    sk.line(a, b, name='L1')
    sk.line(a, c, name='L2')
    return sk


def _live_parallel():
    sk = _xy_live()
    a = sk.point(10.0 * mm, 10.0 * mm, name='A')
    b = sk.point(40.0 * mm, 10.0 * mm, name='B')
    c = sk.point(10.0 * mm, 25.0 * mm, name='C')
    d = sk.point(40.0 * mm, 25.0 * mm, name='D')
    sk.line(a, b, name='L1')
    sk.line(c, d, name='L2')
    return sk


def _live_arc():
    sk = _xy_live()
    o = sk.point(20.0 * mm, 20.0 * mm, name='O')
    sk.arc(o, 10.0 * mm, 0.0 * degree, 90.0 * degree, name='A1')
    return sk


def _live_circle():
    sk = _xy_live()
    o = sk.point(20.0 * mm, 20.0 * mm, name='O')
    sk.circle(o, 10.0 * mm, name='C1')
    return sk


def _live_slant():
    sk = _xy_live()
    a = sk.point(10.0 * mm, 10.0 * mm, name='A')
    b = sk.point(40.0 * mm, 40.0 * mm, name='B')
    sk.line(a, b, name='L1')
    return sk


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


@pytest.fixture
def window(qapp):
    with without_gl():
        w = KenformaMainWindow()
    w._run_now = lambda: None
    yield w
    closing(w, destroy=True)


def _mouse(gl, kind, x, y, button=Qt.MouseButton.LeftButton):
    pos = QPointF(float(x), float(y))
    buttons = (
        button if kind != QEvent.Type.MouseButtonRelease
        else Qt.MouseButton.NoButton)
    return QMouseEvent(
        kind, pos, pos, button, buttons, Qt.KeyboardModifier.NoModifier)


def _click(window, x, y):
    gl = window._viewport._gl_widget
    viewport = window._viewport
    viewport.eventFilter(gl, _mouse(gl, QEvent.Type.MouseButtonPress, x, y))
    return viewport.eventFilter(
        gl, _mouse(gl, QEvent.Type.MouseButtonRelease, x, y))


def _enter(window):
    gl = window._viewport._gl_widget
    event = QKeyEvent(
        QEvent.Type.KeyPress, Qt.Key.Key_Return,
        Qt.KeyboardModifier.NoModifier)
    return window._viewport_key_filter.eventFilter(gl, event)


def _d_key(window):
    gl = window._viewport._gl_widget
    event = QKeyEvent(
        QEvent.Type.KeyPress, Qt.Key.Key_D, Qt.KeyboardModifier.NoModifier)
    return window._viewport_key_filter.eventFilter(gl, event)


def _alt_r_event(window, kind=QEvent.Type.KeyPress):
    watched = window._viewport._gl_widget or window._viewport
    event = QKeyEvent(kind, Qt.Key.Key_R, Qt.KeyboardModifier.AltModifier)
    taken = window._viewport_key_filter.eventFilter(watched, event)
    return taken, event


def _move(window, x, y):
    gl = window._viewport._gl_widget
    return window._viewport.eventFilter(
        gl, _mouse(gl, QEvent.Type.MouseMove, x, y))


def _choice_at(window, x, y, picked=()):
    viewport = window._viewport
    gl = viewport._gl_widget
    placed = viewport.sketch_plane
    event = _mouse(gl, QEvent.Type.MouseMove, x, y)
    uv = viewport._uv_at_event(event)
    if uv is None:
        return None, None, None
    camera = gl._camera
    frame = placed.frame
    right = uv_at_pixel(
        float(x) + 1.0, float(y), 800.0, 600.0,
        camera.position(), camera.target, camera.fov, frame)
    down = uv_at_pixel(
        float(x), float(y) + 1.0, 800.0, 600.0,
        camera.position(), camera.target, camera.fov, frame)
    ppm = px_per_m_from_steps(
        math.hypot(right[0] - uv[0], right[1] - uv[1]),
        math.hypot(down[0] - uv[0], down[1] - uv[1]))
    hits = overlay_hits(list(viewport.overlay_entities or ()), uv, ppm)
    return uv, choose_hover(hits, picked_keys=list(picked)), ppm


def _pixel_for(window, kind, key, picked=(), step=4):
    for x in range(0, 800, step):
        for y in range(0, 600, step):
            _uv, choice, _ppm = _choice_at(window, x, y, picked=picked)
            hit = getattr(choice, 'hit', None)
            if hit is None:
                continue
            if hit.kind == kind and hit.key == key:
                return x, y
    raise AssertionError(f'no {kind} pixel for {key!r}')


def _point_uv(window, name):
    for entity in window._viewport.overlay_entities or ():
        if getattr(entity, 'key', '') == name and getattr(entity, 'uv', None):
            return entity.uv
    raise AssertionError(f'no overlay uv for {name!r}')


def _hv_empty_pixel(window, start_uv, end_uv, picked=()):
    from kenforma.ui.sketch_dimension_infer import _linear_variant

    for x in range(0, 800, 4):
        for y in range(0, 600, 4):
            uv, choice, _ppm = _choice_at(window, x, y, picked=picked)
            if uv is None:
                continue
            hit = getattr(choice, 'hit', None)
            if hit is not None and hit.kind != 'axis':
                continue
            if _linear_variant(start_uv, end_uv, uv) in (
                    'horizontal', 'vertical'):
                return x, y
    raise AssertionError('no empty H/V place pixel')


def _place_pixel(window, origin, picked=()):
    """A nearby second click, the way a user parks the dimension.

    Walks away from the pick. An axis under that click is the
    laptop-visible miss: a line on X through the origin shares the
    axis, so the place click used to pair instead of opening the box.
    """
    ox, oy = origin
    for dy in (8, 12, 16, 24, 36, 48, 64, 80):
        for x, y in ((ox, oy - dy), (ox, oy + dy), (ox + dy, oy), (ox - dy, oy)):
            if not (0 <= x < 800 and 0 <= y < 600):
                continue
            _uv, choice, _ppm = _choice_at(window, x, y, picked=picked)
            hit = getattr(choice, 'hit', None)
            if hit is None or hit.kind == 'axis':
                return x, y
    return ox, max(oy - 40, 0)


def _sit(window, source, sketch):
    gl = _StubGL(window._viewport)
    gl.show()
    window._viewport._gl_widget = gl
    window._editor.setText(source)
    _bind_sitting(window, sketch)
    window._sync_sketch_draw_mode()
    window._refresh_overlay_lines()
    window._refresh_sketch_on_plane_actions()
    assert window._viewport.sketch_plane is not None
    assert window._viewport.overlay_entities
    return gl


def _arm_from_menu(window):
    """View ▸ Sketch on Plane ▸ Dimension — the checkable QAction."""
    action = window._sketch_dimension_action
    assert action.isEnabled()
    action.trigger()
    QApplication.processEvents()
    assert window._viewport.smart_dimension is True
    assert window._smart_session is not None


def _commit_length_on_line(window):
    x, y = _pixel_for(window, 'line', 'L1')
    assert _click(window, x, y) is True
    session = window._smart_session
    assert [getattr(item, 'key', item) for item in session.picks] == ['L1']
    px, py = _place_pixel(window, (x, y), picked=['L1'])
    _click(window, px, py)
    assert session.state == 'value', (
        f'place click left state={session.state!r} notice={session.notice!r} '
        f'picks={[getattr(item, "key", item) for item in session.picks]}')
    assert session.value_text
    assert _enter(window) is True
    text = window._editor.text()
    assert 'sk.constrain(' in text
    assert 'sk.length(' in text
    assert session.converged is True
    assert window._viewport.smart_dimension is True
    return text


def test_menu_action_click_place_enter_writes_and_solves(window):
    """The #2922 repro. Menu Dimension, click a line, place, Enter."""
    _sit(window, LINE_SRC, _live_line())
    _arm_from_menu(window)
    _commit_length_on_line(window)


def test_toolbar_reaches_smart_dimension(window):
    """Andrew: reachable from the toolbar, then the same click path."""
    action = window._sketch_dimension_action
    assert action.toolTip() == 'Dimension (D)'
    window._refresh_sketch_on_plane_actions()
    assert action.isEnabled() is False
    _sit(window, LINE_SRC, _live_line())
    window._refresh_sketch_on_plane_actions()
    assert action in window._toolbar.actions()
    assert action.isEnabled()
    action.trigger()
    QApplication.processEvents()
    assert window._viewport.smart_dimension is True
    _commit_length_on_line(window)


def test_d_shortcut_starts_the_tool(window):
    _sit(window, LINE_SRC, _live_line())
    assert _d_key(window) is True
    assert window._viewport.smart_dimension is True
    _commit_length_on_line(window)


def test_right_click_menu_starts_the_tool(window):
    _sit(window, LINE_SRC, _live_line())
    entry = next(
        item for item in window._entries_for_target(Target(EMPTY))
        if item.key == KEY_SKETCH_SMART_DIMENSION)
    assert entry.enabled is True
    window._act_on_viewport_entry(entry)
    assert window._viewport.smart_dimension is True
    _commit_length_on_line(window)


def test_line_length(window):
    _sit(window, LINE_SRC, _live_line())
    _arm_from_menu(window)
    text = _commit_length_on_line(window)
    assert 'sk.length(L1)' in text.replace(' ', '')


def test_point_point_distance(window):
    _sit(window, POINTS_SRC, _live_points())
    _arm_from_menu(window)
    ax, ay = _pixel_for(window, 'point', 'A')
    _click(window, ax, ay)
    bx, by = _pixel_for(window, 'point', 'B', picked=['A'])
    _click(window, bx, by)
    session = window._smart_session
    assert {getattr(item, 'key', item) for item in session.picks} == {'A', 'B'}
    px, py = _place_pixel(window, (bx, by), picked=['A', 'B'])
    _click(window, px, py)
    assert session.state == 'value'
    assert _enter(window) is True
    text = window._editor.text().replace(' ', '')
    assert 'sk.constrain(' in window._editor.text()
    assert 'sk.distance(' in text
    assert session.converged is True


def test_two_line_angle(window):
    _sit(window, ANGLE_SRC, _live_angle())
    _arm_from_menu(window)
    x1, y1 = _pixel_for(window, 'line', 'L1')
    _click(window, x1, y1)
    x2, y2 = _pixel_for(window, 'line', 'L2', picked=['L1'])
    _click(window, x2, y2)
    session = window._smart_session
    assert {getattr(item, 'key', item) for item in session.picks} == {'L1', 'L2'}
    px, py = _place_pixel(window, (x2, y2), picked=['L1', 'L2'])
    _click(window, px, py)
    assert session.state == 'value'
    assert session.intent.kind == 'angle'
    assert _enter(window) is True
    assert 'sk.angle(' in window._editor.text()
    assert session.converged is True


def test_parallel_lines_stay_refused(window):
    """S2b. Distance between parallel lines names the reason and writes nothing."""
    _sit(window, PARALLEL_SRC, _live_parallel())
    _arm_from_menu(window)
    x1, y1 = _pixel_for(window, 'line', 'L1')
    _click(window, x1, y1)
    x2, y2 = _pixel_for(window, 'line', 'L2', picked=['L1'])
    _click(window, x2, y2)
    session = window._smart_session
    assert session.notice == MSG_PARALLEL
    assert 'sk.constrain(' not in window._editor.text()


def test_arc_radius(window):
    _sit(window, ARC_SRC, _live_arc())
    _arm_from_menu(window)
    x, y = _pixel_for(window, 'arc', 'A1')
    _click(window, x, y)
    session = window._smart_session
    assert [getattr(item, 'key', item) for item in session.picks] == ['A1']
    px, py = _place_pixel(window, (x, y), picked=['A1'])
    _click(window, px, py)
    assert session.state == 'value'
    assert session.intent.kind == 'radius'
    assert _enter(window) is True
    assert 'sk.radius(' in window._editor.text()
    assert session.converged is True


def test_circle_diameter(window):
    """Circles write radius until K3 (Lead D4). Diameter is not a Tab stop."""
    _sit(window, CIRCLE_SRC, _live_circle())
    _arm_from_menu(window)
    x, y = _pixel_for(window, 'circle', 'C1')
    _click(window, x, y)
    session = window._smart_session
    assert [getattr(item, 'key', item) for item in session.picks] == ['C1']
    px, py = _place_pixel(window, (x, y), picked=['C1'])
    _click(window, px, py)
    assert session.state == 'value'
    assert session.intent.kind == 'radius'
    assert session.intent.variants == ('radius',)
    session.tab()
    assert session.intent.kind == 'radius'
    assert session.intent.refusal == ''
    assert _enter(window) is True
    assert 'sk.radius(' in window._editor.text()
    assert 'sk.diameter(' not in window._editor.text()
    assert session.converged is True


def test_circle_diameter_stays_refused(window):
    """S2b K3. Forcing the diameter variant names the reason and writes radius."""
    from kenforma.ui.sketch_dimension_infer import infer
    from kenforma.ui.sketch_constraint import OverlayCircle

    circle = OverlayCircle(
        name='C1', center_name='O', radius=0.01,
        center_uv=(0.02, 0.02), kind='circle')
    intent = infer([circle], variant='diameter')
    assert intent.refusal == MSG_DIAMETER
    assert intent.factory == ''


def test_tool_stays_active_until_esc(window):
    _sit(window, LINE_SRC, _live_line())
    _arm_from_menu(window)
    _commit_length_on_line(window)
    assert window._viewport.smart_dimension is True
    assert window._smart_dimension_escape() is True
    assert window._viewport.smart_dimension is False


def test_leftover_plane_pick_does_not_eat_the_click(window):
    """Toolbar Sketch leaves ``sketch_plane_picking`` on. Dimension still clicks."""
    _sit(window, LINE_SRC, _live_line())
    window._viewport.set_sketch_plane_picking(True)
    _arm_from_menu(window)
    assert window._viewport.sketch_plane_picking is False
    _commit_length_on_line(window)


def test_slanted_line_then_axis_writes_the_angle(window):
    """X1. A line that is not on the axis pairs as the S2a line-to-axis angle."""
    _sit(window, SLANT_SRC, _live_slant())
    _arm_from_menu(window)
    x, y = _pixel_for(window, 'line', 'L1')
    _click(window, x, y)
    ax, ay = _pixel_for(window, 'axis', 'axis-Y', picked=['L1'], step=2)
    _click(window, ax, ay)
    session = window._smart_session
    keys = {getattr(item, 'key', item) for item in session.picks}
    assert 'L1' in keys
    assert any(getattr(item, 'name', '') == 'Y' for item in session.picks)
    assert session.intent.kind == 'angle'
    px, py = _place_pixel(window, (ax, ay), picked=['L1', 'axis-Y'])
    _click(window, px, py)
    assert session.state == 'value'
    assert _enter(window) is True
    assert 'sk.angle(' in window._editor.text()
    assert session.converged is True


def test_line_on_x_axis_place_click_on_axis_opens_length(window):
    """X1. Line on X plus the X axis refuses, so the in-hand length opens."""
    _sit(window, LINE_SRC, _live_line())
    _arm_from_menu(window)
    x, y = _pixel_for(window, 'line', 'L1')
    _click(window, x, y)
    ax, ay = _pixel_for(window, 'axis', 'axis-X', picked=['L1'], step=2)
    _click(window, ax, ay)
    session = window._smart_session
    assert session.state == 'value'
    assert session.intent.kind == 'length'
    assert [getattr(item, 'key', item) for item in session.picks] == ['L1']
    assert _enter(window) is True
    assert 'sk.length(' in window._editor.text()
    assert session.converged is True


def test_circle_then_axis_writes_the_distance(window):
    """X1. Circle then axis refuses pairing; the in-hand radial distance writes."""
    _sit(window, CIRCLE_SRC, _live_circle())
    _arm_from_menu(window)
    x, y = _pixel_for(window, 'circle', 'C1')
    _click(window, x, y)
    ax, ay = _pixel_for(window, 'axis', 'axis-Y', picked=['C1'], step=2)
    _click(window, ax, ay)
    session = window._smart_session
    assert session.state == 'value'
    assert session.intent.kind == 'radius'
    assert _enter(window) is True
    assert 'sk.radius(' in window._editor.text()
    assert session.converged is True


def test_hv_place_falls_back_to_aligned_with_notice(window):
    """F1. An H/V place keeps aligned and names the fallback."""
    _sit(window, POINTS_SRC, _live_points())
    _arm_from_menu(window)
    ax, ay = _pixel_for(window, 'point', 'A')
    _click(window, ax, ay)
    bx, by = _pixel_for(window, 'point', 'B', picked=['A'])
    _click(window, bx, by)
    session = window._smart_session
    start, end = _point_uv(window, 'A'), _point_uv(window, 'B')
    hx, hy = _hv_empty_pixel(window, start, end, picked=['A', 'B'])
    _move(window, hx, hy)
    assert session.intent.refusal != ''
    _click(window, hx, hy)
    assert session.state == 'value'
    assert session.intent.variant == 'aligned'
    assert session.notice == HV_NOTICE


def test_next_dimension_after_hv_fallback_infers_again(window):
    """F2. A later pick in the same session is not stuck on aligned."""
    _sit(window, POINTS_SRC, _live_points())
    _arm_from_menu(window)
    ax, ay = _pixel_for(window, 'point', 'A')
    _click(window, ax, ay)
    bx, by = _pixel_for(window, 'point', 'B', picked=['A'])
    _click(window, bx, by)
    session = window._smart_session
    start, end = _point_uv(window, 'A'), _point_uv(window, 'B')
    hx, hy = _hv_empty_pixel(window, start, end, picked=['A', 'B'])
    _move(window, hx, hy)
    _click(window, hx, hy)
    assert session.notice == HV_NOTICE
    assert _enter(window) is True
    assert session._variant == ''
    _click(window, ax, ay)
    _click(window, bx, by)
    _move(window, hx, hy)
    assert session.intent.refusal == MSG_HV
    assert session.intent.variant in ('horizontal', 'vertical')


def _run_menu(window):
    """The top-level Run menu and its menu-bar action."""
    from kenforma.ui.menu_walk import strip_mnemonics

    for action in window.menuBar().actions():
        menu = action.menu()
        if menu is None:
            continue
        if (
            strip_mnemonics(action.text()) == 'Run'
            or strip_mnemonics(menu.title()) == 'Run'
        ):
            return menu, action
    raise AssertionError('Run menu missing')


def test_alt_r_does_not_open_run_menu_while_dimensioning(window):
    """#2993 item 4. Alt+R is a reference toggle, not a Run mnemonic.

    Run's menu title and shared action have no ``&R``. Viewport-focused
    Alt+R during Smart Dimension calls the session toggle and does not
    activate Run. ShortcutOverride is still accepted so a leftover
    mnemonic cannot steal the chord. Returning True from the filter
    without accept() is not enough.
    """
    from kenforma.ui.primary_chrome import CHORD_RUN

    run_menu, run_bar = _run_menu(window)
    assert window._run_action.text() == 'Run'
    assert '&' not in window._run_action.text()
    assert run_bar.text() == 'Run'
    assert run_menu.title() == 'Run'
    assert window._run_action.shortcut().toString() == CHORD_RUN

    window._viewport.set_smart_dimension(True)
    watched = window._viewport._gl_widget or window._viewport
    watched.setFocus()
    box = getattr(window, '_dimension_value', None)
    if box is not None:
        assert box.hasFocus() is False

    ran = []
    window._run_now = lambda: ran.append('run')
    toggled = []
    window._smart_dimension_alt_r = lambda: toggled.append('ref')
    shown = []
    run_menu.aboutToShow.connect(lambda: shown.append('menu'))

    taken, override = _alt_r_event(window, QEvent.Type.ShortcutOverride)
    assert taken is True
    assert override.isAccepted()
    assert ran == []
    assert toggled == []
    assert shown == []
    taken, press = _alt_r_event(window, QEvent.Type.KeyPress)
    assert taken is True
    assert toggled == ['ref']
    assert ran == []
    assert shown == []
    assert run_menu.isVisible() is False
    window._viewport.set_smart_dimension(False)
    taken, idle = _alt_r_event(window, QEvent.Type.ShortcutOverride)
    assert taken is False
    assert not idle.isAccepted()
