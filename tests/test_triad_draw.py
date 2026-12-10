"""Triad screen primitives. Plain tier: no GL context for the geometry."""

from __future__ import annotations

import inspect
import logging
import math
from pathlib import Path
from types import SimpleNamespace

import numpy as np

from kenforma.gpu.projection import metres_per_pixel
from kenforma.gpu.view_basis import pole_safe_basis
from kenforma.ui.gl.triad_draw import (
    ARROW_LOGICAL_PX,
    COLOR,
    HOVER,
    _arrow_tris,
    _gl_int,
    _plane_corners,
    _program,
    _ring_tris,
    _triangles,
    anchor_world,
    draw_triad_gl,
    release_triad_gl,
    screen_primitives,
)
from kenforma.ui.gl import triad_draw
from kenforma.ui.triad_math import pick_handle


def _view(origin=(0.0, 0.0, 0.0), eye=(1.2, -1.6, 0.9), up=(0.0, 0.0, 1.0)):
    return dict(
        origin=origin, eye=eye, target=(0.0, 0.0, 0.0), fov_deg=45.0,
        width=800.0, height=600.0, up=up, dpr=1.0)


def test_nine_handles_and_world_axes():
    primitives = screen_primitives(**_view())
    keys = [item.key for item in primitives]
    assert keys == ['x', 'y', 'z', 'rx', 'ry', 'rz', 'xy', 'yz', 'zx']
    assert [item.kind for item in primitives].count('arrow') == 3
    assert [item.kind for item in primitives].count('ring') == 3
    assert [item.kind for item in primitives].count('plane') == 3
    colors = {item.key: item.color for item in primitives}
    assert colors['x'] == COLOR['x'] == (0xE5 / 255, 0x39 / 255, 0x35 / 255)
    assert colors['y'] == COLOR['y']
    assert colors['z'] == COLOR['z']
    hovered = screen_primitives(**_view(), hover='y')
    assert next(item.color for item in hovered if item.key == 'y') == HOVER


def test_arrow_is_eighty_logical_pixels_off_axis_and_at_dpr_two():
    origin = (0.15, -0.05, 0.02)
    eye = (0.15, -2.0, 0.02)
    up = (0.0, 0.0, 1.0)
    for dpr in (1.0, 2.0):
        height = 600.0
        primitives = screen_primitives(
            origin=origin, eye=eye, target=(0.15, 0.0, 0.02), fov_deg=45.0,
            width=800.0, height=height, up=up, dpr=dpr,
            framebuffer_height=height * dpr)
        arrow = next(item for item in primitives if item.key == 'x')
        start, tip = arrow.screen
        length = math.hypot(tip[0] - start[0], tip[1] - start[1])
        assert abs(length - ARROW_LOGICAL_PX) < 1.5
    one = screen_primitives(
        origin=origin, eye=eye, target=(0.15, 0.0, 0.02), fov_deg=45.0,
        width=800.0, height=600.0, up=up, dpr=1.0, framebuffer_height=600.0)
    two = screen_primitives(
        origin=origin, eye=eye, target=(0.15, 0.0, 0.02), fov_deg=45.0,
        width=800.0, height=600.0, up=up, dpr=2.0, framebuffer_height=1200.0)
    # Device pixels are logical times dpr. Logical length stays 80,
    # so the device-pixel length doubles.
    def device(item, dpr):
        start, tip = item.screen
        return math.hypot(tip[0] - start[0], tip[1] - start[1]) * dpr
    assert abs(
        device(next(i for i in two if i.key == 'x'), 2.0)
        - 2.0 * device(next(i for i in one if i.key == 'x'), 1.0)) < 1.0


def test_view_axis_depth_not_straight_line(origin_shift=0.4):
    eye = np.array((0.0, -2.0, 0.5))
    target = np.array((0.0, 0.0, 0.5))
    up = (0.0, 0.0, 1.0)
    origin = np.array((origin_shift, 0.0, 0.5))
    fwd, _r, _u = pole_safe_basis(eye, target, up)
    depth = float(np.dot(origin - eye, fwd))
    straight = float(np.linalg.norm(origin - eye))
    assert straight > depth + 0.01
    height = 600.0
    mpp_depth = metres_per_pixel(depth, 45.0, height)
    mpp_straight = metres_per_pixel(straight, 45.0, height)
    primitives = screen_primitives(
        origin=origin, eye=eye, target=target, fov_deg=45.0,
        width=800.0, height=height, up=up, dpr=1.0)
    arrow = next(item for item in primitives if item.key == 'x')
    length = math.hypot(
        arrow.screen[1][0] - arrow.screen[0][0],
        arrow.screen[1][1] - arrow.screen[0][1])
    assert abs(length - ARROW_LOGICAL_PX) < 1.5
    # A straight-line depth would have drawn a longer arrow.
    assert mpp_straight > mpp_depth * 1.01


def test_degenerate_and_behind_are_not_hittable():
    # Looking along +X, the X arrow is end-on.
    primitives = screen_primitives(
        origin=(0.0, 0.0, 0.0), eye=(-2.0, 0.0, 0.0), target=(0.0, 0.0, 0.0),
        fov_deg=45.0, width=800.0, height=600.0, up=(0.0, 0.0, 1.0))
    arrow = next(item for item in primitives if item.key == 'x')
    assert arrow.hittable is False
    behind = screen_primitives(
        origin=(0.0, 0.0, 0.0), eye=(0.0, -0.2, 0.0), target=(0.0, -1.0, 0.0),
        fov_deg=45.0, width=800.0, height=600.0, up=(0.0, 0.0, 1.0))
    assert behind == []


def test_inactive_and_pick_pass_make_no_gl_calls(monkeypatch):
    """Inactive and pick passes touch no GL name.

    ``draw_triad_gl`` imports ``OpenGL`` only after it has decided to
    draw. A recording stub in ``sys.modules`` is what that import
    binds, so the check runs where PyOpenGL is not installed. A call
    such as ``gl.glClear`` before the early return shows up in
    ``calls``.
    """
    import sys
    import types

    calls = []

    class GL:
        def __getattr__(self, name):
            def _record(*args, **kwargs):
                calls.append(name)
            return _record

    opengl = types.ModuleType('OpenGL')
    opengl.GL = GL()
    monkeypatch.setitem(sys.modules, 'OpenGL', opengl)
    monkeypatch.setitem(sys.modules, 'OpenGL.GL', opengl.GL)

    class Widget:
        _triad_session = None
        _pick_mode = False

    draw_triad_gl(Widget())
    assert calls == []

    class Session:
        active = True
        origin = (0.0, 0.0, 0.0)
        hover = None

    class Picking(Widget):
        _pick_mode = True
        _triad_session = Session()

    draw_triad_gl(Picking())
    assert calls == []


def _iso_view():
    """All three plane quads are on screen and clear of the strokes."""
    return dict(
        origin=(0.05, -0.02, 0.03), eye=(2.0, 2.0, 2.0),
        target=(0.0, 0.0, 0.0), fov_deg=45.0, width=800.0, height=600.0,
        up=(0.0, 0.0, 1.0), dpr=1.0)


def _midpoint(start, end):
    return ((start[0] + end[0]) * 0.5, (start[1] + end[1]) * 0.5)


def test_plane_quads_sit_in_the_positive_quadrant():
    origin = np.zeros(3)
    corners = _plane_corners(
        origin, np.array((1.0, 0.0, 0.0)), np.array((0.0, 1.0, 0.0)), 1.0)
    for corner in corners:
        assert 0.18 - 1e-9 <= corner[0] <= 0.42 + 1e-9
        assert 0.18 - 1e-9 <= corner[1] <= 0.42 + 1e-9
        assert abs(corner[2]) < 1e-12
    centre = anchor_world(origin, 'xy', 1.0)
    assert np.allclose(centre, (0.30, 0.30, 0.0))
    assert np.allclose(anchor_world(origin, 'yz', 2.0), (0.0, 0.60, 0.60))
    assert np.allclose(anchor_world(origin, 'zx', 2.0), (0.60, 0.0, 0.60))


def test_clicks_land_on_the_handle_that_is_drawn():
    primitives = screen_primitives(**_iso_view())
    by_key = {item.key: item for item in primitives}
    assert all(item.hittable for item in primitives)

    for key in ('x', 'y', 'z'):
        start, tip = by_key[key].screen
        hit = pick_handle(primitives, *_midpoint(start, tip))
        assert hit is not None and hit.key == key

    for key in ('rx', 'ry', 'rz'):
        samples = by_key[key].screen
        assert all(point is not None for point in samples)
        hit = pick_handle(primitives, *_midpoint(samples[0], samples[1]))
        assert hit is not None and hit.key == key

    for key in ('xy', 'yz', 'zx'):
        corners = by_key[key].screen
        assert len(corners) == 4
        centre = (
            sum(corner[0] for corner in corners) / 4.0,
            sum(corner[1] for corner in corners) / 4.0,
        )
        hit = pick_handle(primitives, *centre)
        assert hit is not None and hit.key == key

    # A few pixels along Y, then along Z. The shared origin is not
    # claimed by X just because X is the first arrow.
    for key in ('y', 'z'):
        start, tip = by_key[key].screen
        dx, dy = tip[0] - start[0], tip[1] - start[1]
        length = math.hypot(dx, dy)
        hit = pick_handle(
            primitives,
            start[0] + dx / length * 6.0,
            start[1] + dy / length * 6.0)
        assert hit is not None and hit.key == key


def test_rings_are_stroked_bands_and_break_behind_the_eye():
    color = (0.0, 1.0, 0.0)
    square = ((0.0, 0.0), (40.0, 0.0), (40.0, 40.0), (0.0, 40.0))
    rows = _ring_tris(square, color, 2.5)
    assert len(rows) == 24
    band_y = [row[1] for row in rows[:6]]
    assert max(band_y) - min(band_y) == 5.0
    assert max(abs(value) for value in band_y) == 2.5

    broken = ((0.0, 0.0), (40.0, 0.0), None, (0.0, 40.0))
    assert len(_ring_tris(broken, color, 2.5)) == 12

    primitives = screen_primitives(**_iso_view())
    rings = [item for item in primitives if item.kind == 'ring']
    drawn = _triangles(rings, 1.0)
    assert len(drawn) == 3 * 24 * 6
    for ring in rings:
        samples = [point for point in ring.screen if point is not None]
        centroid = (
            sum(point[0] for point in samples) / len(samples),
            sum(point[1] for point in samples) / len(samples),
        )
        own = _triangles([ring], 1.0)
        for vertex in own:
            assert math.hypot(vertex[0] - centroid[0], vertex[1] - centroid[1]) > 20.0


def test_arrowhead_is_one_triangle():
    rows = _arrow_tris((10.0, 20.0), (90.0, 20.0), (1.0, 0.0, 0.0))
    assert len(rows) == 9
    head = {(round(row[0], 5), round(row[1], 5)) for row in rows[6:]}
    assert head == {(67.6, 26.6), (90.0, 20.0), (67.6, 13.4)}


def test_shader_compile_failure_is_latched(caplog):
    created = []

    class GL:
        GL_VERTEX_SHADER = 1
        GL_FRAGMENT_SHADER = 2
        GL_COMPILE_STATUS = 3
        GL_TRUE = 1

        def glCreateShader(self, kind):
            created.append(kind)
            return len(created)

        def glShaderSource(self, handle, source):
            return None

        def glCompileShader(self, handle):
            return None

        def glGetShaderiv(self, handle, pname):
            return 0

        def glGetShaderInfoLog(self, handle):
            return b'compile failed'

        def glDeleteShader(self, handle):
            return None

    widget = SimpleNamespace()
    gl = GL()
    with caplog.at_level(logging.DEBUG, logger='kenforma.ui.gl.triad_draw'):
        assert _program(widget, gl) is None
        assert _program(widget, gl) is None
    assert created == [GL.GL_VERTEX_SHADER, GL.GL_FRAGMENT_SHADER]
    assert widget._triad_compile_failed is True
    matches = [
        record for record in caplog.records
        if 'assembly triad shader was not compiled' in record.message]
    assert len(matches) == 1
    assert matches[0].levelno == logging.DEBUG

    release_triad_gl(widget)
    assert widget._triad_compile_failed is False
    assert widget._triad_program is None
    assert _program(widget, gl) is None
    assert len(created) == 4


def test_context_recreate_drops_triad_names_without_deleting_them():
    source = inspect.getsource(release_triad_gl)
    assert 'glDelete' not in source
    viewport = Path(__file__).resolve().parents[1] / 'kenforma' / 'ui' / 'gl' / 'viewport.py'
    text = viewport.read_text(encoding='utf-8')
    body = text.split('def initializeGL', 1)[1].split('\n    def ', 1)[0]
    assert 'release_triad_gl(self)' in body
    widget = SimpleNamespace(
        _triad_program=4, _triad_vao=5, _triad_vbo=6,
        _triad_compile_failed=True)
    release_triad_gl(widget)
    assert widget._triad_program is None
    assert widget._triad_vao is None
    assert widget._triad_vbo is None


def test_blend_restore_keeps_rgb_factors_and_the_array_buffer():
    class GL:
        GL_DEPTH_TEST = 1
        GL_BLEND = 2
        GL_CULL_FACE = 3
        GL_BLEND_SRC_RGB = 10
        GL_BLEND_DST_RGB = 11
        GL_BLEND_SRC_ALPHA = 12
        GL_BLEND_DST_ALPHA = 13
        GL_CURRENT_PROGRAM = 14
        GL_VERTEX_ARRAY_BINDING = 15
        GL_ARRAY_BUFFER_BINDING = 16
        GL_ARRAY_BUFFER = 17
        GL_SRC_ALPHA = 18
        GL_ONE_MINUS_SRC_ALPHA = 19
        GL_FLOAT = 20
        GL_FALSE = 0
        GL_DYNAMIC_DRAW = 21
        GL_TRIANGLES = 22
        saved = {
            10: (0x0302,),
            11: (0x0303,),
            12: (0x0304,),
            13: (0x0305,),
            14: 9,
            15: 4,
            16: (7,),
        }

        def __init__(self):
            self.calls = []

        def glGetIntegerv(self, pname):
            return self.saved[pname]

        def glIsEnabled(self, cap):
            return False

        def glGenVertexArrays(self, count):
            return 11

        def glGenBuffers(self, count):
            return 12

        def glGetUniformLocation(self, program, name):
            return 1

        def __getattr__(self, name):
            def _record(*args, **kwargs):
                self.calls.append((name, args))
            return _record

    gl = GL()
    widget = SimpleNamespace()
    vertices = np.zeros((3, 6), dtype=np.float32)
    triad_draw._draw(widget, gl, 3, vertices, 100.0, 80.0)
    separate = [args for name, args in gl.calls if name == 'glBlendFuncSeparate']
    assert separate == [(0x0302, 0x0303, 0x0304, 0x0305)]
    buffers = [args for name, args in gl.calls if name == 'glBindBuffer']
    assert buffers[-1] == (GL.GL_ARRAY_BUFFER, 7)
    assert _gl_int(0) == 0
    assert _gl_int(None) == 0
