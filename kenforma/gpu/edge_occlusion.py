"""
kenforma.gpu.edge_occlusion
===========================
Whether an edge under a pixel is the one the camera can see.

U8 (#2624) keeps a face click on the front surface: the pick buffer
stores the first hit, so a face hidden behind that surface is not
returned. An edge click has to apply the same rule itself. The edge
is a line, and the line can project into a pixel whose front surface
is a face in front of it. A back edge of a box, seen through the
front face, is that case.

This module is the test. It does not read a framebuffer and it does
not import OpenCASCADE. The ray is
:func:`kenforma.gpu.face_pick.camera_ray`, the same ray the face
click reconstructs.

Pixel radius
------------
``EDGE_PICK_PIXEL_RADIUS`` is **1**. Pixel ``i`` spans ``[i, i+1)``.
The clicked pixel is ``floor`` of the GL coordinate, and the search
is the 3×3 neighbourhood (Chebyshev distance of the floored
coordinates at most 1). That is the neighbourhood U8's edge sample
uses against the pick buffer.

Depth tolerance
---------------
``EDGE_PICK_DEPTH_TOLERANCE_M`` is **0.1 mm** (``1.0e-4`` m), the
same window face picking uses. One framebuffer pixel at eye distance
``t`` covers ``2 * t * tan(fov/2) / height`` metres. The window at a
sample is the greater of the 0.1 mm tolerance and **two** of those
footprints: a pixel centre on a tilted face sits off the edge by
about a pixel, and two footprints cover it. An occluder is closer by
the depth of the solid, which is more than that.

The candidate can sit up to about 1.5 px from the click, inside the
3×3. Depths are therefore not read on the clicked ray. For each
candidate the ray is cast through that edge's own closest projected
point, and both depths are metres along that ray. The edge is kept
when its depth is less than or equal to the front depth plus the
window — one-sided. An edge nearer than the first hit is in front of
it; ``abs`` would refuse that outline. No front surface means nothing
is in front of the edge, so the edge is kept. ``include_hidden=True``
skips the comparison and returns the edge the pixel projects onto,
which is the pre-occlusion answer used for X-ray and transparency.

Faces
-----
``faces`` must be convex or triangles. The hit test fans each face
from its first vertex, which is exact for a convex polygon and for a
triangle. A concave face has to be passed as tessellation triangles.
"""

from __future__ import annotations

import math

from kenforma.gpu.face_pick import camera_ray
from kenforma.gpu.view_basis import pole_safe_basis

__all__ = [
    'EDGE_PICK_DEPTH_TOLERANCE_M',
    'EDGE_PICK_PIXEL_RADIUS',
    'edge_depth_window_m',
    'pick_edge_at_pixel',
    'pixel_footprint_m',
    'project_to_pixel',
]


#: Chebyshev radius, in pixels, around the clicked pixel.
#:
#: 1 is the 3×3 neighbourhood. Pixel ``i`` spans ``[i, i+1)``.
EDGE_PICK_PIXEL_RADIUS = 1

#: Metres. 0.1 mm, the face-pick window. The depth comparison widens
#: this to two pixel footprints; it never narrows it.
EDGE_PICK_DEPTH_TOLERANCE_M = 1.0e-4

#: A ray this close to the eye has not left the camera.
_NEAR_M = 1.0e-8

#: Clip a segment to this depth before projecting it.
#:
#: ``project_to_pixel`` rejects a point at or behind the eye. Dropping
#: the whole edge when either endpoint fails that test makes a long
#: edge unpickable once the camera is inside a part. The span in front
#: of this plane still projects. The value sits just past the depth
#: ``project_to_pixel`` rejects.
_CLIP_NEAR_M = 1.0e-5

#: Screen distances this close, in pixels, are the same hit.
#:
#: A vertex is within this of every edge that meets there. Same job as
#: ``_DISTANCE_TIE_MM`` in :mod:`kenforma.gpu.edge_pick`: two different
#: curves is a refusal, not a name chosen by depth or by identifier.
_SCREEN_TIE_PX = 0.25

#: Barycentric slack so a ray that runs along a polygon edge still
#: counts as a hit on that face. The edge and the face are one
#: surface; a strict interior test would call the boundary a miss
#: and then accept the back face as the front.
_BOUNDARY_EPS = 1.0e-8


def pixel_footprint_m(distance_m, fov_deg, height) -> float:
    """Metres one framebuffer pixel covers at ``distance_m`` from the eye.

    ``2 * t * tan(fov/2) / height``. ``height`` is the framebuffer
    height in pixels, the same divisor :func:`camera_ray` uses for
    its UV.
    """
    try:
        pixels = float(height)
        distance = abs(float(distance_m))
        half = math.tan(math.radians(float(fov_deg) * 0.5))
    except (TypeError, ValueError):
        return 0.0
    if pixels <= 0.0 or not math.isfinite(half) or not math.isfinite(distance):
        return 0.0
    return 2.0 * distance * half / pixels


def edge_depth_window_m(distance_m, fov_deg, height,
                        depth_tolerance_m: float = EDGE_PICK_DEPTH_TOLERANCE_M
                        ) -> float:
    """How far an edge depth may sit from the front surface, in metres.

    ``max(depth_tolerance_m, 2 * pixel_footprint_m)``. The tolerance
    defaults to 0.1 mm (``EDGE_PICK_DEPTH_TOLERANCE_M``). Only the
    footprint depends on ``distance_m``.
    """
    try:
        allowance = float(depth_tolerance_m)
    except (TypeError, ValueError):
        allowance = EDGE_PICK_DEPTH_TOLERANCE_M
    if not math.isfinite(allowance):
        allowance = EDGE_PICK_DEPTH_TOLERANCE_M
    return max(allowance, 2.0 * pixel_footprint_m(distance_m, fov_deg, height))


def project_to_pixel(point, *, width, height, cam_pos, cam_target, fov_deg):
    """GL pixel of a world point, or None when it is behind the eye.

    Origin is the framebuffer's bottom-left, matching
    :func:`camera_ray`. The basis is :func:`pole_safe_basis`, so a
    point built on that ray projects back onto it.
    """
    width_f = float(width)
    height_f = float(height)
    if width_f <= 0.0 or height_f <= 0.0:
        return None
    try:
        fwd, right, up = pole_safe_basis(cam_pos, cam_target)
        eye = _xyz(cam_pos)
        sample = _xyz(point)
    except (TypeError, ValueError):
        return None
    offset = _sub(sample, eye)
    depth = _dot(offset, _xyz(fwd))
    if depth <= 1.0e-9:
        return None
    scale = math.tan(math.radians(float(fov_deg) * 0.5))
    if scale <= 0.0 or not math.isfinite(scale):
        return None
    uv_x = _dot(offset, _xyz(right)) / (depth * scale)
    uv_y = _dot(offset, _xyz(up)) / (depth * scale)
    px = uv_x * height_f + width_f * 0.5
    py = uv_y * height_f + height_f * 0.5
    if not (math.isfinite(px) and math.isfinite(py)):
        return None
    return (px, py)


def pick_edge_at_pixel(edges, px, py, *, faces, width, height,
                       cam_pos, cam_target, fov_deg,
                       include_hidden: bool = False,
                       pixel_radius: int = EDGE_PICK_PIXEL_RADIUS,
                       depth_tolerance_m: float = EDGE_PICK_DEPTH_TOLERANCE_M):
    """``(identifier, reason)`` for the edge visible at one pixel.

    ``edges`` are ``(identifier, start_m, end_m)`` in world metres.
    ``faces`` must be convex or triangles: each is a sequence of
    ``(x, y, z)`` metres, wound either way. The hit test fans a face
    from its first vertex, which is exact for those shapes. A concave
    face has to be passed as tessellation triangles. The front surface
    is the closest hit on those polygons.

    ``px`` / ``py`` are GL pixels (origin bottom-left), the same
    frame as :func:`camera_ray`. The pixel radius is
    ``EDGE_PICK_PIXEL_RADIUS`` (1, the 3×3 neighbourhood; pixel ``i``
    spans ``[i, i+1)``). The depth tolerance is
    ``EDGE_PICK_DEPTH_TOLERANCE_M`` (0.1 mm), widened to two pixel
    footprints (``2 * t * tan(fov/2) / height`` metres each) by
    :func:`edge_depth_window_m`.

    For each candidate the ray is cast through that edge's own
    closest projected point ``(sx, sy)``, not through the clicked
    pixel. ``edge_t`` and the front depth are both metres along that
    ray. The edge is kept when ``edge_t <= front_t + window``
    (one-sided). An edge nearer than the first hit is in front of it.
    No front surface means nothing is in front, so the edge is kept.

    Several visible edges take the smallest screen distance. Two
    different curves within a quarter pixel of that distance are a
    refusal, the same rule as :func:`kenforma.gpu.edge_pick.pick_edge_at`
    at a corner: a click on a vertex shared by several edges is not a
    coin toss. Two names for the same curve take the lexicographically
    first identifier. A back edge farther than the window is not
    returned.

    ``include_hidden=True`` skips the depth test. The edge that
    projects into the pixel is returned even when a face is in front
    of it, which is the X-ray / transparency answer.
    """
    # Pixel radius 1 (3×3). Depth tolerance 0.1 mm, or two footprints.
    # The ray is the candidate's own (sx, sy), and the compare is
    # one-sided: edge_t <= front_t + window.
    radius = int(pixel_radius)
    kept = []
    hidden = []
    for ident, start, end in _iter_edges(edges):
        projected = _projected_segment(
            start, end, px, py, width, height, cam_pos, cam_target, fov_deg)
        if projected is None:
            continue
        sx, sy, screen_dist = projected
        if not _in_neighbourhood(sx, sy, px, py, radius):
            continue
        origin, direction = _pick_ray(
            sx, sy, width, height, cam_pos, cam_target, fov_deg)
        edge_t = _edge_depth(origin, direction, start, end)
        if edge_t is None:
            continue
        front_t = None if include_hidden else _front_depth(
            origin, direction, faces)
        window = edge_depth_window_m(
            edge_t, fov_deg, height, depth_tolerance_m)
        if _visible(edge_t, front_t, window, include_hidden):
            kept.append((
                screen_dist, edge_t, ident, _segment_key(start, end)))
        elif front_t is not None:
            hidden.append((screen_dist, edge_t, ident, front_t, window))

    if kept:
        return _choose_kept(kept)
    if hidden:
        hidden.sort()
        _dist, edge_t, ident, front_hit, window = hidden[0]
        return None, (
            f'{ident!r} is hidden behind the front surface: '
            f'edge depth {edge_t:.6f} m, front {front_hit:.6f} m, '
            f'window {window:.6f} m '
            f'(depth tolerance {float(depth_tolerance_m):.6f} m, '
            f'pixel radius {radius})'
        )
    return None, (
        'no edge projects into this pixel '
        f'(pixel radius {radius})'
    )


def _visible(edge_t, front_t, window, include_hidden) -> bool:
    """True when the edge is not behind the front surface.

    One-sided. An edge nearer than the first hit is in front of that
    hit; only an edge farther than ``front_t + window`` is hidden.
    """
    if include_hidden or front_t is None:
        return True
    return edge_t <= front_t + window


def _choose_kept(kept):
    """``(identifier, reason)`` among edges the depth test kept.

    Rows are ``(screen_dist, edge_t, ident, geom_key)``. The smallest
    screen distance wins. Two different curves within
    ``_SCREEN_TIE_PX`` of that distance are a refusal, matching
    :func:`kenforma.gpu.edge_pick.pick_edge_at`. Two names for one
    curve take the lexicographically first identifier.
    """
    kept.sort()
    best = kept[0][0]
    close = [row for row in kept if row[0] - best <= _SCREEN_TIE_PX]
    keys = {row[3] for row in close}
    if len(keys) > 1:
        names = ', '.join(sorted({row[2] for row in close}))
        return None, (
            'ambiguous: ' + names
            + ' are indistinguishable at this pixel'
        )
    return min(row[2] for row in close), None


def _segment_key(start, end):
    """Identity of a curve, ignoring direction and which face named it."""
    def quantise(point):
        return (round(point[0], 8), round(point[1], 8), round(point[2], 8))

    a = quantise(start)
    b = quantise(end)
    if a <= b:
        return (a, b)
    return (b, a)


def _pick_ray(px, py, width, height, cam_pos, cam_target, fov_deg):
    origin, direction = camera_ray(
        float(px), float(py), int(width), int(height),
        cam_pos, cam_target, float(fov_deg))
    return _xyz(origin), _xyz(direction)


def _projected_segment(start, end, px, py, width, height,
                       cam_pos, cam_target, fov_deg):
    clipped = _clip_to_near(start, end, cam_pos, cam_target)
    if clipped is None:
        return None
    start, end = clipped
    kwargs = dict(width=width, height=height, cam_pos=cam_pos,
                  cam_target=cam_target, fov_deg=fov_deg)
    a = project_to_pixel(start, **kwargs)
    b = project_to_pixel(end, **kwargs)
    if a is None or b is None:
        return None
    return _closest_screen(a[0], a[1], b[0], b[1], float(px), float(py))


def _clip_to_near(start, end, cam_pos, cam_target):
    """The portion of the segment in front of the eye, or None.

    Depth is measured the same way :func:`project_to_pixel` measures
    it. An endpoint behind ``_CLIP_NEAR_M`` is replaced by the
    intersection with that plane, so an edge that crosses the near
    plane still has a span that projects.
    """
    try:
        fwd, _right, _up = pole_safe_basis(cam_pos, cam_target)
    except (TypeError, ValueError):
        return None
    eye = _xyz(cam_pos)
    forward = _xyz(fwd)
    ds = _dot(_sub(start, eye), forward)
    de = _dot(_sub(end, eye), forward)
    near = _CLIP_NEAR_M
    if ds >= near and de >= near:
        return start, end
    if ds < near and de < near:
        return None
    span = de - ds
    if abs(span) <= 1.0e-18:
        return None
    t = (near - ds) / span
    if t < 0.0:
        t = 0.0
    elif t > 1.0:
        t = 1.0
    clipped = _add(start, _mul(_sub(end, start), t))
    if ds < near:
        return clipped, end
    return start, clipped


def _closest_screen(ax, ay, bx, by, px, py):
    abx = bx - ax
    aby = by - ay
    length_sq = abx * abx + aby * aby
    if length_sq <= 1.0e-18:
        return ax, ay, math.hypot(px - ax, py - ay)
    u = ((px - ax) * abx + (py - ay) * aby) / length_sq
    if u < 0.0:
        u = 0.0
    elif u > 1.0:
        u = 1.0
    sx = ax + abx * u
    sy = ay + aby * u
    return sx, sy, math.hypot(px - sx, py - sy)


def _in_neighbourhood(sx, sy, px, py, radius) -> bool:
    """True when ``(sx, sy)`` lies in the clicked pixel's square.

    Pixel ``i`` spans ``[i, i+1)``. The square's Chebyshev radius is
    ``EDGE_PICK_PIXEL_RADIUS`` by default, so radius 1 is the 3×3.
    """
    return max(
        abs(math.floor(sx) - math.floor(float(px))),
        abs(math.floor(sy) - math.floor(float(py))),
    ) <= int(radius)


def _edge_depth(origin, direction, start, end):
    """Metres along the pick ray to the closest point of the segment.

    None when that point is behind the eye. A segment that runs along
    the ray (a depth edge seen end-on) uses the nearer endpoint, which
    is the end the camera actually sees.
    """
    point = _closest_point_on_segment(origin, direction, start, end)
    if point is None:
        return None
    depth = _dot(_sub(point, origin), direction)
    if not math.isfinite(depth) or depth <= _NEAR_M:
        return None
    return depth


def _closest_point_on_segment(origin, direction, start, end):
    edge = _sub(end, start)
    ray_to_start = _sub(origin, start)
    dd = _dot(direction, direction)
    bb = _dot(edge, edge)
    if bb <= 1.0e-24:
        return start
    bd = _dot(edge, direction)
    rd = _dot(ray_to_start, direction)
    rb = _dot(ray_to_start, edge)
    denom = dd * bb - bd * bd
    if abs(denom) <= 1.0e-16 * max(1.0, bb):
        return _nearer_endpoint(origin, direction, start, end)
    along = (dd * rb - bd * rd) / denom
    if along < 0.0:
        along = 0.0
    elif along > 1.0:
        along = 1.0
    return _add(start, _mul(edge, along))


def _nearer_endpoint(origin, direction, start, end):
    start_t = _dot(_sub(start, origin), direction)
    end_t = _dot(_sub(end, origin), direction)
    if start_t >= _NEAR_M and (end_t < _NEAR_M or start_t <= end_t):
        return start
    if end_t >= _NEAR_M:
        return end
    if start_t >= end_t:
        return start
    return end


def _front_depth(origin, direction, faces):
    """Closest positive ray hit on the polygons, or None."""
    best = None
    for corners in _iter_faces(faces):
        anchor = corners[0]
        for index in range(1, len(corners) - 1):
            hit = _ray_triangle(
                origin, direction, anchor, corners[index], corners[index + 1])
            if hit is None:
                continue
            if best is None or hit < best:
                best = hit
    return best


def _ray_triangle(origin, direction, v0, v1, v2):
    """Metres along ``direction`` to the triangle, edges included."""
    edge_u = _sub(v1, v0)
    edge_v = _sub(v2, v0)
    pvec = _cross(direction, edge_v)
    det = _dot(edge_u, pvec)
    if abs(det) <= 1.0e-14:
        return None
    inv = 1.0 / det
    offset = _sub(origin, v0)
    bary_u = _dot(offset, pvec) * inv
    if bary_u < -_BOUNDARY_EPS or bary_u > 1.0 + _BOUNDARY_EPS:
        return None
    qvec = _cross(offset, edge_u)
    bary_v = _dot(direction, qvec) * inv
    if (bary_v < -_BOUNDARY_EPS
            or bary_u + bary_v > 1.0 + _BOUNDARY_EPS):
        return None
    distance = _dot(edge_v, qvec) * inv
    if distance <= _NEAR_M:
        return None
    return distance


def _iter_edges(edges):
    for edge in edges:
        ident = edge[0]
        yield str(ident), _xyz(edge[1]), _xyz(edge[2])


def _iter_faces(faces):
    if not faces:
        return
    for face in faces:
        corners = tuple(_xyz(point) for point in face)
        if len(corners) >= 3:
            yield corners


def _xyz(value):
    return (float(value[0]), float(value[1]), float(value[2]))


def _add(a, b):
    return (a[0] + b[0], a[1] + b[1], a[2] + b[2])


def _sub(a, b):
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def _mul(vector, scale):
    return (vector[0] * scale, vector[1] * scale, vector[2] * scale)


def _dot(a, b):
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _cross(a, b):
    return (
        a[1] * b[2] - a[2] * b[1],
        a[2] * b[0] - a[0] * b[2],
        a[0] * b[1] - a[1] * b[0],
    )
