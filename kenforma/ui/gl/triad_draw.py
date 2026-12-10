"""
kenforma.ui.gl.triad_draw
=========================
Screen primitives and one core-profile draw for the assembly triad.

Primitives are logical Qt pixels. The GL path multiplies by the device
pixel ratio once. Hit testing uses the primitives and does not project
again. An inactive session, and a pick pass, return before any GL call.
"""

from __future__ import annotations

import logging
import math
from dataclasses import dataclass

import numpy as np

from kenforma.gpu.projection import (
    WorldProjector,
    metres_per_pixel,
)
from kenforma.gpu.view_basis import pole_safe_basis
from kenforma.ui.gl.camera import screen_up

ARROW_LOGICAL_PX = 80.0
MIN_LOGICAL_PX = 12.0
_PLANE_ALPHA = 0.35
#: Half-width of a ring stroke, logical pixels, each side of the polyline.
_RING_HALF_PX = 2.5
#: Plane quads sit in the positive quadrant, in units of the arrow length.
_PLANE_NEAR = 0.18
_PLANE_FAR = 0.42

_LOG = logging.getLogger(__name__)

COLOR = {
    'x': (0xE5 / 255.0, 0x39 / 255.0, 0x35 / 255.0),
    'y': (0x43 / 255.0, 0xA0 / 255.0, 0x47 / 255.0),
    'z': (0x1E / 255.0, 0x88 / 255.0, 0xE5 / 255.0),
}
HOVER = (1.0, 0xD5 / 255.0, 0x4F / 255.0)

_AXIS = {
    'x': np.array((1.0, 0.0, 0.0)),
    'y': np.array((0.0, 1.0, 0.0)),
    'z': np.array((0.0, 0.0, 1.0)),
}
_PLANES = {
    'xy': ('x', 'y'),
    'yz': ('y', 'z'),
    'zx': ('z', 'x'),
}

_VERT = """
#version 330 core
layout(location = 0) in vec2 aPos;
layout(location = 1) in vec4 aColor;
uniform vec2 uResolution;
out vec4 vColor;
void main() {
    vec2 ndc = vec2(
        aPos.x / uResolution.x * 2.0 - 1.0,
        1.0 - aPos.y / uResolution.y * 2.0);
    gl_Position = vec4(ndc, 0.0, 1.0);
    vColor = aColor;
}
"""

_FRAG = """
#version 330 core
in vec4 vColor;
out vec4 fragColor;
void main() {
    fragColor = vColor;
}
"""


@dataclass(frozen=True)
class TriadPrimitive:
    """One handle in logical Qt pixels."""

    key: str
    kind: str
    hittable: bool
    screen: tuple
    color: tuple
    anchor: tuple


def screen_primitives(*, origin, eye, target, fov_deg, width, height, up,
                      dpr=1.0, hover=None, framebuffer_height=None):
    """Nine handles, or an empty list when the origin is behind the eye.

    ``framebuffer_height`` is device pixels. World length is
    ``80 * dpr * metres_per_pixel(depth, fov, framebuffer_height)``
    with ``depth = dot(origin - eye, fwd)``.
    """
    width = float(width)
    height = float(height)
    if width <= 0.0 or height <= 0.0:
        return []
    scale = float(dpr) if dpr and float(dpr) > 0.0 else 1.0
    if framebuffer_height is None:
        framebuffer_height = height * scale
    try:
        fwd, _right, _up = pole_safe_basis(eye, target, up)
    except (TypeError, ValueError):
        return []
    origin_v = np.asarray(origin, dtype=np.float64).reshape(3)
    eye_v = np.asarray(eye, dtype=np.float64).reshape(3)
    depth = float(np.dot(origin_v - eye_v, np.asarray(fwd, dtype=np.float64)))
    if depth <= 1e-9:
        return []
    world_len = (ARROW_LOGICAL_PX * scale * metres_per_pixel(
        depth, fov_deg, framebuffer_height))
    try:
        projector = WorldProjector(width, height, eye, target, fov_deg, up)
    except (TypeError, ValueError):
        return []
    origin_px = projector.project(origin_v)
    if origin_px is None:
        return []
    out = []
    for key, axis in _AXIS.items():
        tip = origin_v + axis * world_len
        tip_px = projector.project(tip)
        length = _px_distance(origin_px, tip_px)
        hittable = length is not None and length >= MIN_LOGICAL_PX
        points = ()
        if origin_px is not None and tip_px is not None:
            points = (origin_px, tip_px)
        out.append(TriadPrimitive(
            key=key, kind='arrow', hittable=hittable, screen=points,
            color=_color(key, hover), anchor=tuple(float(v) for v in origin_v)))
    ring_r = world_len * 0.65
    for key, axis_name in (('rx', 'x'), ('ry', 'y'), ('rz', 'z')):
        samples = _ring_samples(origin_v, _AXIS[axis_name], ring_r)
        projected = tuple(projector.project(point) for point in samples)
        extent = _shorter_extent(projected)
        hittable = extent is not None and extent >= MIN_LOGICAL_PX
        # None stays in the tuple so the stroke and the hit test break
        # where a sample is behind the eye.
        out.append(TriadPrimitive(
            key=key, kind='ring', hittable=hittable, screen=projected,
            color=_color(axis_name, hover, key),
            anchor=tuple(float(v) for v in origin_v)))
    for key, (a_name, b_name) in _PLANES.items():
        corners = _plane_corners(
            origin_v, _AXIS[a_name], _AXIS[b_name], world_len)
        projected = [projector.project(point) for point in corners]
        extent = _shorter_extent(projected)
        hittable = extent is not None and extent >= MIN_LOGICAL_PX
        points = tuple(point for point in projected if point is not None)
        out.append(TriadPrimitive(
            key=key, kind='plane', hittable=hittable, screen=points,
            color=_color(a_name, hover, key),
            anchor=tuple(float(v) for v in origin_v)))
    return out


def anchor_world(origin, key: str, world_len: float) -> np.ndarray:
    """World point a ray test aims at for one handle."""
    origin_v = np.asarray(origin, dtype=np.float64).reshape(3)
    if key in _AXIS:
        return origin_v + _AXIS[key] * float(world_len)
    if key in ('rx', 'ry', 'rz'):
        axis = _AXIS[key[1]]
        samples = _ring_samples(origin_v, axis, float(world_len) * 0.65)
        return samples[0]
    a_name, b_name = _PLANES[key]
    mid = (_PLANE_NEAR + _PLANE_FAR) * 0.5
    return origin_v + (_AXIS[a_name] + _AXIS[b_name]) * (float(world_len) * mid)


def draw_triad_gl(widget) -> None:
    """One viewport call. Inactive and pick passes touch no GL."""
    if not _should_draw(widget):
        return
    from OpenGL import GL as gl

    primitives = _primitives_for(widget)
    if not primitives:
        return
    dpr = _dpr(widget)
    width = max(1.0, float(widget.width()) * dpr)
    height = max(1.0, float(widget.height()) * dpr)
    vertices = _triangles(primitives, dpr)
    if vertices.size == 0:
        return
    program = _program(widget, gl)
    if program is None:
        return
    _draw(widget, gl, program, vertices, width, height)


def _should_draw(widget) -> bool:
    if getattr(widget, '_pick_mode', False):
        return False
    session = getattr(widget, '_triad_session', None)
    return bool(session is not None and getattr(session, 'active', False))


def _primitives_for(widget):
    camera = getattr(widget, '_camera', None)
    session = getattr(widget, '_triad_session', None)
    if camera is None or session is None:
        return []
    origin = getattr(session, 'origin', (0.0, 0.0, 0.0))
    eye = camera.position()
    dpr = _dpr(widget)
    return screen_primitives(
        origin=origin, eye=eye, target=camera.target,
        fov_deg=camera.fov, width=widget.width(), height=widget.height(),
        up=screen_up(camera), dpr=dpr, hover=getattr(session, 'hover', None),
        framebuffer_height=float(widget.height()) * dpr)


def _dpr(widget) -> float:
    ratio = getattr(widget, 'devicePixelRatio', None)
    if callable(ratio):
        try:
            value = float(ratio())
        except (TypeError, ValueError):
            value = 1.0
    else:
        value = 1.0
    return value if value > 0.0 else 1.0


def release_triad_gl(widget) -> None:
    """Forget triad GL names after the context is recreated.

    ``initializeGL`` calls this. Those names belonged to the previous
    context, which is already gone, so this does not delete them.
    """
    widget._triad_program = None
    widget._triad_vao = None
    widget._triad_vbo = None
    widget._triad_compile_failed = False


def _program(widget, gl):
    if getattr(widget, '_triad_compile_failed', False):
        return None
    program = getattr(widget, '_triad_program', None)
    if program:
        return program
    program, message = _compile(gl)
    if program:
        widget._triad_program = program
        return program
    widget._triad_compile_failed = True
    _LOG.debug('assembly triad shader was not compiled: %s', message)
    return None


def _compile(gl):
    def shader(kind, source):
        handle = gl.glCreateShader(kind)
        gl.glShaderSource(handle, source)
        gl.glCompileShader(handle)
        if gl.glGetShaderiv(handle, gl.GL_COMPILE_STATUS) != gl.GL_TRUE:
            message = _shader_log(gl, handle)
            gl.glDeleteShader(handle)
            return None, message
        return handle, ''

    vert, vert_log = shader(gl.GL_VERTEX_SHADER, _VERT)
    frag, frag_log = shader(gl.GL_FRAGMENT_SHADER, _FRAG)
    if vert is None or frag is None:
        if vert is not None:
            gl.glDeleteShader(vert)
        if frag is not None:
            gl.glDeleteShader(frag)
        return None, vert_log or frag_log or 'shader compile failed'
    program = gl.glCreateProgram()
    gl.glAttachShader(program, vert)
    gl.glAttachShader(program, frag)
    gl.glLinkProgram(program)
    gl.glDeleteShader(vert)
    gl.glDeleteShader(frag)
    if gl.glGetProgramiv(program, gl.GL_LINK_STATUS) != gl.GL_TRUE:
        message = _program_log(gl, program)
        gl.glDeleteProgram(program)
        return None, message or 'shader link failed'
    return program, ''


def _gl_int(value) -> int:
    """One integer from ``glGetIntegerv``. Zero unbinds."""
    if value is None:
        return 0
    try:
        return int(value)
    except TypeError:
        return int(value[0])


def _shader_log(gl, handle) -> str:
    try:
        log = gl.glGetShaderInfoLog(handle)
    except (AttributeError, TypeError, ValueError):
        return 'shader compile failed'
    return _log_text(log) or 'shader compile failed'


def _program_log(gl, program) -> str:
    try:
        log = gl.glGetProgramInfoLog(program)
    except (AttributeError, TypeError, ValueError):
        return 'shader link failed'
    return _log_text(log)


def _log_text(log) -> str:
    if isinstance(log, bytes):
        return log.decode('utf-8', 'replace').strip()
    return str(log or '').strip()


def _draw(widget, gl, program, vertices, width, height):
    depth = gl.glIsEnabled(gl.GL_DEPTH_TEST)
    blend = gl.glIsEnabled(gl.GL_BLEND)
    cull = gl.glIsEnabled(gl.GL_CULL_FACE)
    src_rgb = gl.glGetIntegerv(gl.GL_BLEND_SRC_RGB)
    dst_rgb = gl.glGetIntegerv(gl.GL_BLEND_DST_RGB)
    src_alpha = gl.glGetIntegerv(gl.GL_BLEND_SRC_ALPHA)
    dst_alpha = gl.glGetIntegerv(gl.GL_BLEND_DST_ALPHA)
    bound = gl.glGetIntegerv(gl.GL_CURRENT_PROGRAM)
    vao_bound = gl.glGetIntegerv(gl.GL_VERTEX_ARRAY_BINDING)
    array_buffer = gl.glGetIntegerv(gl.GL_ARRAY_BUFFER_BINDING)
    try:
        gl.glDisable(gl.GL_DEPTH_TEST)
        gl.glDisable(gl.GL_CULL_FACE)
        gl.glEnable(gl.GL_BLEND)
        gl.glBlendFunc(gl.GL_SRC_ALPHA, gl.GL_ONE_MINUS_SRC_ALPHA)
        gl.glUseProgram(program)
        loc = gl.glGetUniformLocation(program, 'uResolution')
        gl.glUniform2f(loc, float(width), float(height))
        vao = getattr(widget, '_triad_vao', None)
        vbo = getattr(widget, '_triad_vbo', None)
        if vao is None:
            vao = gl.glGenVertexArrays(1)
            vbo = gl.glGenBuffers(1)
            widget._triad_vao = vao
            widget._triad_vbo = vbo
        gl.glBindVertexArray(vao)
        gl.glBindBuffer(gl.GL_ARRAY_BUFFER, vbo)
        gl.glBufferData(
            gl.GL_ARRAY_BUFFER, vertices.nbytes, vertices, gl.GL_DYNAMIC_DRAW)
        gl.glEnableVertexAttribArray(0)
        gl.glVertexAttribPointer(0, 2, gl.GL_FLOAT, gl.GL_FALSE, 24, None)
        gl.glEnableVertexAttribArray(1)
        import ctypes
        gl.glVertexAttribPointer(
            1, 4, gl.GL_FLOAT, gl.GL_FALSE, 24, ctypes.c_void_p(8))
        gl.glDrawArrays(gl.GL_TRIANGLES, 0, vertices.shape[0])
    finally:
        gl.glBindVertexArray(vao_bound if vao_bound else 0)
        gl.glBindBuffer(gl.GL_ARRAY_BUFFER, _gl_int(array_buffer))
        gl.glUseProgram(bound if bound else 0)
        if depth:
            gl.glEnable(gl.GL_DEPTH_TEST)
        else:
            gl.glDisable(gl.GL_DEPTH_TEST)
        if blend:
            gl.glEnable(gl.GL_BLEND)
        else:
            gl.glDisable(gl.GL_BLEND)
        if cull:
            gl.glEnable(gl.GL_CULL_FACE)
        else:
            gl.glDisable(gl.GL_CULL_FACE)
        gl.glBlendFuncSeparate(
            _gl_int(src_rgb), _gl_int(dst_rgb),
            _gl_int(src_alpha), _gl_int(dst_alpha))


def _triangles(primitives, dpr: float) -> np.ndarray:
    rows = []
    for primitive in primitives:
        if not primitive.hittable:
            continue
        points = _device_points(primitive.screen, dpr)
        if primitive.kind == 'arrow' and _pair(points):
            rows.extend(_arrow_tris(points[0], points[1], primitive.color))
        elif primitive.kind == 'ring':
            rows.extend(_ring_tris(
                points, primitive.color, _RING_HALF_PX * dpr))
        elif primitive.kind == 'plane' and _quad_ready(points):
            rows.extend(_quad_tris(points[:4], primitive.color, _PLANE_ALPHA))
    if not rows:
        return np.zeros((0, 6), dtype=np.float32)
    return np.asarray(rows, dtype=np.float32)


def _arrow_tris(start, end, color):
    sx, sy = start
    ex, ey = end
    dx, dy = ex - sx, ey - sy
    length = math.hypot(dx, dy) or 1.0
    px, py = -dy / length, dx / length
    width = 3.0
    neck = 0.72
    nx, ny = sx + dx * neck, sy + dy * neck
    shaft = _quad_tris(
        [(sx + px * width, sy + py * width),
         (nx + px * width, ny + py * width),
         (nx - px * width, ny - py * width),
         (sx - px * width, sy - py * width)],
        color, 1.0)
    head = _tri(
        (nx + px * width * 2.2, ny + py * width * 2.2),
        (ex, ey),
        (nx - px * width * 2.2, ny - py * width * 2.2),
        color, 1.0)
    return shaft + head


def _ring_tris(points, color, half):
    """One quad per segment, ±``half`` along the segment normal.

    A ``None`` sample is behind the eye. The band stops there instead
    of bridging the gap.
    """
    rows = []
    count = len(points)
    for index in range(count):
        start = points[index]
        end = points[(index + 1) % count]
        if start is None or end is None:
            continue
        rows.extend(_segment_band(start, end, half, color, 1.0))
    return rows


def _segment_band(start, end, half, color, alpha):
    sx, sy = start
    ex, ey = end
    dx, dy = ex - sx, ey - sy
    length = math.hypot(dx, dy)
    if length < 1e-9:
        return []
    px, py = -dy / length * half, dx / length * half
    return _quad_tris(
        [(sx + px, sy + py), (ex + px, ey + py),
         (ex - px, ey - py), (sx - px, sy - py)],
        color, alpha)


def _device_points(screen, dpr):
    points = []
    for point in screen:
        if point is None:
            points.append(None)
            continue
        points.append((float(point[0]) * dpr, float(point[1]) * dpr))
    return points


def _pair(points) -> bool:
    return (
        len(points) >= 2
        and points[0] is not None
        and points[1] is not None)


def _quad_ready(points) -> bool:
    return len(points) >= 4 and all(point is not None for point in points[:4])


def _quad_tris(points, color, alpha):
    a, b, c, d = points[:4]
    return _tri(a, b, c, color, alpha) + _tri(a, c, d, color, alpha)


def _tri(a, b, c, color, alpha):
    rgba = (color[0], color[1], color[2], alpha)
    return [(*a, *rgba), (*b, *rgba), (*c, *rgba)]


def _color(axis_key, hover, handle=None):
    token = axis_key if handle is None else handle
    if hover is not None and hover == token:
        return HOVER
    return COLOR[axis_key]


def _ring_samples(origin, axis, radius, count=24):
    axis = np.asarray(axis, dtype=np.float64)
    helper = np.array((0.0, 0.0, 1.0))
    if abs(float(np.dot(helper, axis))) > 0.9:
        helper = np.array((0.0, 1.0, 0.0))
    tangent = np.cross(axis, helper)
    tangent = tangent / np.linalg.norm(tangent)
    bitangent = np.cross(axis, tangent)
    samples = []
    for index in range(count):
        theta = 2.0 * math.pi * index / count
        samples.append(
            origin + radius * (math.cos(theta) * tangent
                               + math.sin(theta) * bitangent))
    return samples


def _plane_corners(origin, axis_a, axis_b, length):
    """Quad in the positive quadrant, from 0.18 to 0.42 of ``length``."""
    near = float(length) * _PLANE_NEAR
    far = float(length) * _PLANE_FAR
    return (
        origin + axis_a * far + axis_b * far,
        origin + axis_a * near + axis_b * far,
        origin + axis_a * near + axis_b * near,
        origin + axis_a * far + axis_b * near,
    )


def _px_distance(a, b):
    if a is None or b is None:
        return None
    return math.hypot(a[0] - b[0], a[1] - b[1])


def _shorter_extent(points):
    finite = [p for p in points if p is not None]
    if len(finite) < 2:
        return None
    xs = [p[0] for p in finite]
    ys = [p[1] for p in finite]
    return min(max(xs) - min(xs), max(ys) - min(ys))
