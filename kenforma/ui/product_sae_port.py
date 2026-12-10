"""
kenforma.ui.product_sae_port
============================
Ctrl+K SAE Port… — spec, validation, emit.

No Qt. The dialog collects a :class:`SaePortSpec`; this module
validates an entry plane (a named face, XY, or offset XY), a
supported SAE dash size, optional center and direction, and an
optional name, then writes one ``part.sae_port`` through the
existing editor undo path. Preview never runs here. A later
rebuild error rolls the write back.
"""

from __future__ import annotations

import copy
import math
import re
from dataclasses import dataclass, replace
from typing import Optional

from kenforma.ui._numeric_text import decimal_comma_hint, normalize_numeric_text
from kenforma.ui._source_rewrite import ensure_unit_import
from kenforma.ui.feature_name import feature_name_message, names_in_use
from kenforma.ui.hole_emit import _last_part_line
from kenforma.ui.picking import Refusal
from kenforma.ui.product_extrude_conditions import (
    _bind_unit_expr,
    _canonical_length_name,
    current_source,
    document_length_unit,
    list_named_faces as named_faces_on_part,
    window_is_assembly,
)
from kenforma.ui.rebuild_after_edit import roll_back_edit, run_after_edit
from kenforma.ui.sketch_emit import SourceEdit, _parse, _part_name


KEY_SAE_PORT = 'sae_port'
TITLE_SAE_PORT = 'SAE Port…'
SAE_PORT_KEYWORDS = (
    'sae port', 'sae', 'hydraulic port', 'j1926', 'oring boss',
    'straight thread port', 'o-ring port', 'iso 11926', 'boss',
)

SAE_DASHES = (2, 3, 4, 5, 6, 8, 10, 12, 14, 16, 20, 24, 32)
SAE_SPECS = tuple(f'SAE-{n:02d}' for n in SAE_DASHES)
DEFAULT_SPEC = 'SAE-08'
PLANE_XY = 'xy'
PLANE_OFFSET = 'offset'
DIRECTIONS = ('', '+Z')
PLANE_TIP = (
    'Face the port enters through. Named faces sit first, then XY and Offset XY.'
)
CENTER_TIP = (
    'Port axis in the entry plane, measured from the face center.'
)
DIRECTION_TIP = (
    'Cut direction. −Z is into the part from the entry face.'
)
DIR_INTO_LABEL = '−Z'
DIR_UP_LABEL = '+Z'

ASSEMBLY_REFUSAL = 'Open a part document first.'
NEED_PLANE = 'Select the face the port enters through first.'
UNCHANGED = 'The feature was not added. The feature tree is unchanged.'
BAD_SPEC = (
    "Cannot parse SAE port spec '{name}'. Recognized forms: "
    "'SAE-08', '-8', '8', or integer 8."
)
BAD_CENTER = 'Center {axis} must be a number in {length_unit}.'
NEED_BOTH_CENTER = (
    'Type both Center X and Center Y, or leave both empty for (0, 0).'
)
BAD_DIRECTION = "direction= must be a cut_extrude direction string (e.g. '+Z' or '-Z')."
NO_PART = (
    'This file has no Part to add an SAE port to. '
    'SAE ports belong in the part file.'
)
RESERVED_FEATURE_NAME = "A feature name cannot be 'part'."
COMMA_HINT = 'Use a point for decimals: 2.5, not 2,5.'
BOSS_TOO_WIDE = (
    '{spec} needs a {boss} boss; this face is {face} wide.'
)
TOO_CLOSE_TO_EDGE = (
    '{spec} is too close to the edge of this face.'
)
PORT_TOO_DEEP = (
    '{spec} needs {depth} of material; this face is {thick} thick.'
)

_SI_PER_UNIT = {
    'mm': 0.001,
    'cm': 0.01,
    'meter': 1.0,
    'm': 1.0,
    'inch': 0.0254,
    'in': 0.0254,
}
_INCH_SI = 0.0254
# Extra stock around Ø O so the boss is not tangent to the outer loop.
_MIN_WALL_INCH = 0.05

_KERNEL_PREFIX = re.compile(
    r'^(?:Part\.sae_port(?:\([^)]*\))?|FeatureBuildError'
    r'|TypeError|ValueError)\s*:?\s*',
    re.IGNORECASE,
)

DEFAULT_OFFSET_BY_UNIT = {
    'mm': 25.0,
    'cm': 2.5,
    'meter': 0.025,
    'inch': 1.0,
}
DEFAULT_CENTER_BY_UNIT = {
    'mm': 25.0,
    'cm': 2.5,
    'meter': 0.025,
    'inch': 1.0,
}


@dataclass(frozen=True)
class SaePortSpec:
    """What SAE Port… will write.

    ``plane`` is ``xy``, ``offset``, or a named-face identifier.
    """

    plane: str = PLANE_OFFSET
    offset: float = 1.0
    center_x: Optional[float] = None
    center_y: Optional[float] = None
    spec: str = DEFAULT_SPEC
    direction: str = ''
    name: str = ''
    length_unit: str = 'inch'


def length_unit_label(unit: str) -> str:
    """Sentence form: ``inch``, not ``in``, so copy is not 'in in'."""
    raw = (unit or 'mm').strip() or 'mm'
    if raw in ('in', 'inch'):
        return 'inch'
    if raw in ('m', 'meter', 'metre'):
        return 'meter'
    return raw


def field_length_unit(unit: str) -> str:
    """Compact unit on a field label: ``in`` for an inch document."""
    raw = (unit or 'mm').strip() or 'mm'
    if raw in ('in', 'inch'):
        return 'in'
    if raw in ('m', 'meter', 'metre'):
        return 'm'
    return raw


def display_length_unit(unit: str) -> str:
    return field_length_unit(unit)


def _si_per_unit(unit: str) -> float:
    return _SI_PER_UNIT.get((unit or 'mm').strip() or 'mm', 0.001)


def inches_to_unit(inches: float, unit: str) -> float:
    return (float(inches) * _INCH_SI) / _si_per_unit(unit)


def format_user_length(value: float, unit: str) -> str:
    """``2.75 in`` / ``2 in`` / ``10 mm`` — no trailing zeros on integers."""
    mag = round(float(value), 3)
    if abs(mag - round(mag)) < 1e-9:
        text = str(int(round(mag)))
    else:
        text = f'{mag:.3f}'.rstrip('0').rstrip('.')
    return f'{text} {display_length_unit(unit)}'


def default_offset(length_unit: str = 'inch') -> float:
    return DEFAULT_OFFSET_BY_UNIT.get(length_unit, 1.0)


def default_center(length_unit: str = 'inch') -> float:
    return DEFAULT_CENTER_BY_UNIT.get(length_unit, 1.0)


def echo_number_text(text) -> str:
    return ('' if text is None else str(text)).strip()


def list_sae_specs() -> tuple[str, ...]:
    return SAE_SPECS


def list_sae_spec_rows() -> tuple[tuple[str, str], ...]:
    """``(ident, 'SAE-08 · 3/4-16 UNF')`` rows from ``sae_port_spec``."""
    from kenforma.sae_port import sae_port_spec

    rows = []
    for ident in SAE_SPECS:
        resolved = sae_port_spec(ident)
        rows.append((ident, f'{ident} · {resolved.thread_spec}'))
    return tuple(rows)


def spec_readout_text(spec_name: str, length_unit: str) -> str:
    """Tap drill, thread depth, and spotface Ø × depth in document units."""
    canonical, error = canonicalize_sae_spec(spec_name)
    if error or not canonical:
        return ''
    from kenforma.sae_port import sae_port_spec

    resolved = sae_port_spec(canonical)
    unit = length_unit or 'mm'
    tap = format_user_length(
        inches_to_unit(resolved.tap_drill_dia, unit), unit)
    thread = format_user_length(
        inches_to_unit(resolved.thread_depth, unit), unit)
    spot_d = format_user_length(
        inches_to_unit(resolved.counterbore_dia, unit), unit)
    spot_k = format_user_length(
        inches_to_unit(resolved.counterbore_depth, unit), unit)
    return (
        f'Tap drill Ø {tap} · thread {thread} · '
        f'spotface Ø {spot_d} × {spot_k}'
    )


def list_named_faces(part) -> tuple[str, ...]:
    """Active named-face identifiers, sorted so the first item is stable."""
    return tuple(sorted(named_faces_on_part(part)))


def seed_face_identifier(part, window=None, selected: str = '') -> str:
    """Combo start: the live selection when it is listed, else the first face."""
    faces = list_named_faces(part)
    if not faces:
        return ''
    picked = str(selected or '').strip()
    if not picked and window is not None:
        picked = str(
            getattr(window, '_selected_face_identifier', '') or '').strip()
    if picked in faces:
        return picked
    return faces[0]


def seed_center_xy(
    part, plane: str = '', *, window=None, length_unit: str = 'mm',
) -> tuple[float, float]:
    """Picked UV on the entry plane, else the face centroid in face coords.

    Named-face UV matches ``plane_from_face`` / ``Part.sae_port(center=)``:
    the face center is ``(0, 0)``, not the sketch-loop corner.
    """
    if part is None:
        value = default_center(length_unit)
        return (value, value)
    picked = _picked_uv(part, plane, window, length_unit)
    if picked is not None:
        return picked
    ident = (plane or '').strip()
    if ident and ident not in (PLANE_XY, PLANE_OFFSET):
        loop, _thickness = entry_loop_and_thickness(part, ident, length_unit)
        if loop:
            centroid = _polygon_centroid(loop)
            if centroid is not None:
                return centroid
        return (0.0, 0.0)
    loop, _thickness = entry_loop_and_thickness(part, ident, length_unit)
    if loop:
        centroid = _polygon_centroid(loop)
        if centroid is not None:
            return centroid
    value = default_center(length_unit)
    return (value, value)


def center_origin_name(plane: str) -> str:
    if (plane or '').strip() in (PLANE_XY, PLANE_OFFSET, ''):
        return 'XY origin'
    return 'face center'


def port_fit_refusal(spec: SaePortSpec, *, part=None) -> str:
    """Dialog-only: Ø O plus a min wall in the outer loop, and P < thickness."""
    if part is None or spec is None:
        return ''
    canonical, error = canonicalize_sae_spec(spec.spec)
    if error or not canonical:
        return ''
    from kenforma.sae_port import sae_port_spec

    resolved = sae_port_spec(canonical)
    unit = spec.length_unit or 'mm'
    boss = inches_to_unit(resolved.counterbore_dia, unit)
    depth = inches_to_unit(resolved.bore_depth, unit)
    min_wall = inches_to_unit(_MIN_WALL_INCH, unit)
    loop, thickness = entry_loop_and_thickness(part, spec.plane, unit)
    if not loop:
        return ''
    cx = spec.center_x
    cy = spec.center_y
    if cx is None and cy is None:
        cx, cy = 0.0, 0.0
    if cx is None or cy is None:
        return ''
    xs = [p[0] for p in loop]
    ys = [p[1] for p in loop]
    width = max(xs) - min(xs)
    height = max(ys) - min(ys)
    face_span = min(width, height)
    if boss + 2.0 * min_wall > face_span + 1e-9:
        return BOSS_TOO_WIDE.format(
            spec=canonical,
            boss=format_user_length(boss, unit),
            face=format_user_length(face_span, unit),
        )
    radius = 0.5 * boss + min_wall
    if not _circle_inside_loop(loop, float(cx), float(cy), radius):
        return TOO_CLOSE_TO_EDGE.format(spec=canonical)
    if thickness is not None and depth > thickness + 1e-12:
        return PORT_TOO_DEEP.format(
            spec=canonical,
            depth=format_user_length(depth, unit),
            thick=format_user_length(thickness, unit),
        )
    return ''


def entry_loop_and_thickness(
    part, plane: str, length_unit: str,
) -> tuple[list[tuple[float, float]], Optional[float]]:
    """Outer loop in plane UV (document units) and material behind the face."""
    ident = (plane or '').strip()
    if not ident or ident in (PLANE_XY, PLANE_OFFSET):
        return _part_xy_loop_and_thickness(part, length_unit)
    loop, thickness = _named_face_loop_and_thickness(part, ident, length_unit)
    if loop:
        return loop, thickness
    return _part_xy_loop_and_thickness(part, length_unit)


def _picked_uv(part, plane, window, length_unit: str):
    if window is None or part is None:
        return None
    result = _last_pick_result(window)
    if result is None:
        return None
    face = (
        getattr(result, 'face', None)
        or getattr(result, 'face_identifier', None)
        or ''
    )
    point = getattr(result, 'point', None)
    if point is None:
        point = getattr(result, 'point_world', None)
    ident = (plane or '').strip()
    if not ident or ident in (PLANE_XY, PLANE_OFFSET):
        if point is None:
            return None
        try:
            u, v = float(point[0]), float(point[1])
        except (TypeError, ValueError, IndexError):
            return None
        scale = 1.0 / _si_per_unit(length_unit)
        return (u * scale, v * scale)
    if str(face) != ident:
        return None
    if point is None:
        return None
    uv = _world_point_to_plane_uv(part, ident, point)
    if uv is None:
        return None
    scale = 1.0 / _si_per_unit(length_unit)
    return (uv[0] * scale, uv[1] * scale)


def _last_pick_result(window):
    viewport = getattr(window, '_viewport', None)
    if viewport is not None:
        result = getattr(viewport, '_last_pick_result', None)
        if result is not None:
            return result
        gl = getattr(viewport, '_gl', None)
        if gl is not None:
            result = getattr(gl, '_last_pick_result', None)
            if result is not None:
                return result
    return getattr(window, '_last_pick_result', None)


def _world_point_to_plane_uv(part, ident: str, point) -> Optional[tuple[float, float]]:
    try:
        px, py, pz = (float(v) for v in point[:3])
    except (TypeError, ValueError, IndexError):
        return None
    try:
        plane = part.plane_from_face(ident)
    except Exception:
        return None
    from kenforma.geometry.sketch_frame import sketch_plane_frame

    frame = sketch_plane_frame(plane)
    if frame is None:
        return None
    ox, oy, oz = frame.origin
    dx, dy, dz = px - ox, py - oy, pz - oz
    u = dx * frame.ax_x[0] + dy * frame.ax_x[1] + dz * frame.ax_x[2]
    v = dx * frame.ax_y[0] + dy * frame.ax_y[1] + dz * frame.ax_y[2]
    return (u, v)


def _named_face_loop_and_thickness(part, ident: str, length_unit: str):
    stem, suffix = _split_face_id(ident)
    feature = _feature_named(part, stem)
    if feature is None:
        return [], None
    kind = getattr(feature, 'kind', '')
    params = getattr(feature, 'params', None) or {}
    scale = 1.0 / _si_per_unit(length_unit)
    if kind not in ('extrude', 'cut_extrude'):
        return [], None
    pts = _sketch_points_si(part, params.get('sketch'))
    depth_si = float(params.get('depth_si') or 0.0)
    if not pts:
        return [], None
    sk_frame = _extrude_sketch_frame(part, params)

    def lift(x, y, along):
        if sk_frame is None:
            return (float(x), float(y), float(along))
        origin, ax, ay, normal = (
            sk_frame.origin, sk_frame.ax_x, sk_frame.ax_y, sk_frame.normal)
        return (
            origin[0] + x * ax[0] + y * ay[0] + along * normal[0],
            origin[1] + x * ax[1] + y * ay[1] + along * normal[1],
            origin[2] + x * ax[2] + y * ay[2] + along * normal[2],
        )

    def to_plane_uv(world_pts):
        loop = []
        for point in world_pts:
            uv = _world_point_to_plane_uv(part, ident, point)
            if uv is None:
                return []
            loop.append((uv[0] * scale, uv[1] * scale))
        return loop

    if suffix in ('top', 'bottom'):
        along = _cap_along_si(part, ident, sk_frame, depth_si, suffix)
        loop = to_plane_uv([lift(x, y, along) for x, y in pts])
        return loop, depth_si * scale
    if suffix.startswith('side_'):
        try:
            index = int(suffix.split('_', 1)[1])
        except (TypeError, ValueError):
            index = 0
        ring = list(pts)
        if len(ring) >= 2 and ring[0] == ring[-1]:
            ring = ring[:-1]
        if len(ring) < 2:
            return [], None
        a = ring[index % len(ring)]
        b = ring[(index + 1) % len(ring)]
        loop = to_plane_uv([
            lift(a[0], a[1], 0.0),
            lift(b[0], b[1], 0.0),
            lift(b[0], b[1], depth_si),
            lift(a[0], a[1], depth_si),
        ])
        thickness = _inward_width_si(ring, index) * scale
        return loop, thickness
    return [], None


def _extrude_sketch_frame(part, params):
    from kenforma.geometry.sketch_frame import sketch_plane_frame
    from kenforma.part.feature_names import lookup_sketch

    plane_obj = params.get('plane_obj') or params.get('plane')
    ref = params.get('sketch')
    if plane_obj is None and isinstance(ref, str):
        node = lookup_sketch(part, ref)
        if node is not None:
            plane_obj = node.params.get('plane_obj')
    if plane_obj is None:
        return None
    return sketch_plane_frame(plane_obj)


def _cap_along_si(part, ident, sk_frame, depth_si: float, suffix: str) -> float:
    if sk_frame is not None:
        try:
            from kenforma.geometry.face_frame import named_face_frame
            face_frame = named_face_frame(part, ident)
        except Exception:
            face_frame = None
        if face_frame is not None and face_frame.point is not None:
            dx = face_frame.point[0] - sk_frame.origin[0]
            dy = face_frame.point[1] - sk_frame.origin[1]
            dz = face_frame.point[2] - sk_frame.origin[2]
            return (
                dx * sk_frame.normal[0]
                + dy * sk_frame.normal[1]
                + dz * sk_frame.normal[2]
            )
    return depth_si if suffix == 'top' else 0.0


def _part_xy_loop_and_thickness(part, length_unit: str):
    bbox = None
    getter = getattr(part, 'bbox_si', None)
    if callable(getter):
        try:
            bbox = getter()
        except Exception:
            bbox = None
    if not bbox:
        return [], None
    lo, hi = bbox
    scale = 1.0 / _si_per_unit(length_unit)
    loop = [
        (float(lo[0]) * scale, float(lo[1]) * scale),
        (float(hi[0]) * scale, float(lo[1]) * scale),
        (float(hi[0]) * scale, float(hi[1]) * scale),
        (float(lo[0]) * scale, float(hi[1]) * scale),
    ]
    thickness = (float(hi[2]) - float(lo[2])) * scale
    return loop, thickness


def _split_face_id(ident: str) -> tuple[str, str]:
    text = (ident or '').strip()
    for suffix in ('.top', '.bottom'):
        if text.endswith(suffix):
            return text[:-len(suffix)], suffix[1:]
    match = re.search(r'\.(side_\d+)$', text)
    if match:
        return text[:match.start()], match.group(1)
    if '.' in text:
        stem, suffix = text.rsplit('.', 1)
        return stem, suffix
    return text, ''


def _feature_named(part, name: str):
    if not name or part is None:
        return None
    getter = getattr(part, 'get_feature', None)
    if callable(getter):
        try:
            return getter(name)
        except Exception:
            pass
    for feature in getattr(part, '_features', ()) or ():
        if getattr(feature, 'name', None) == name:
            return feature
    return None


def _sketch_points_si(part, sketch_ref) -> list[tuple[float, float]]:
    sk = sketch_ref
    if isinstance(sk, str):
        from kenforma.part.feature_names import lookup_sketch

        node = lookup_sketch(part, sk)
        sk = node.params.get('sketch') if node is not None else None
    if sk is None:
        return []
    polylines = list((getattr(sk, '_polylines', None) or {}).values())
    if polylines:
        pts = list(getattr(polylines[0], 'points_si', ()) or [])
        return [(float(x), float(y)) for x, y in pts]
    xs, ys = [], []
    for circle in (getattr(sk, '_circles', None) or {}).values():
        cx = float(circle.center.x)
        cy = float(circle.center.y)
        radius = float(circle.radius)
        xs += [cx - radius, cx + radius]
        ys += [cy - radius, cy + radius]
    if not xs:
        for point in (getattr(sk, '_points', None) or {}).values():
            if getattr(point, 'name', '') == 'origin':
                continue
            xs.append(float(point.x))
            ys.append(float(point.y))
    if not xs:
        return []
    return [
        (min(xs), min(ys)),
        (max(xs), min(ys)),
        (max(xs), max(ys)),
        (min(xs), max(ys)),
    ]


def _inward_width_si(ring, index: int) -> float:
    if len(ring) < 3:
        return 0.0
    a = ring[index % len(ring)]
    b = ring[(index + 1) % len(ring)]
    edge_x, edge_y = b[0] - a[0], b[1] - a[1]
    length = math.hypot(edge_x, edge_y)
    if length <= 1e-18:
        return 0.0
    nx, ny = -edge_y / length, edge_x / length
    mid = ((a[0] + b[0]) * 0.5, (a[1] + b[1]) * 0.5)
    sample = (mid[0] + nx * 1e-6, mid[1] + ny * 1e-6)
    if not _point_in_poly(ring, sample[0], sample[1]):
        nx, ny = -nx, -ny
    widths = []
    for i, point in enumerate(ring):
        if i == index or i == (index + 1) % len(ring):
            continue
        widths.append((point[0] - a[0]) * nx + (point[1] - a[1]) * ny)
    return max(widths) if widths else 0.0


def _polygon_centroid(points) -> Optional[tuple[float, float]]:
    if not points:
        return None
    ring = list(points)
    if ring[0] != ring[-1]:
        ring.append(ring[0])
    area = 0.0
    cx = 0.0
    cy = 0.0
    for i in range(len(ring) - 1):
        x0, y0 = ring[i]
        x1, y1 = ring[i + 1]
        cross = x0 * y1 - x1 * y0
        area += cross
        cx += (x0 + x1) * cross
        cy += (y0 + y1) * cross
    if abs(area) < 1e-18:
        xs = [p[0] for p in points]
        ys = [p[1] for p in points]
        return ((min(xs) + max(xs)) * 0.5, (min(ys) + max(ys)) * 0.5)
    area *= 0.5
    return (cx / (6.0 * area), cy / (6.0 * area))


def _circle_inside_loop(loop, cx: float, cy: float, radius: float) -> bool:
    if radius < 0:
        return True
    if not _point_in_poly(loop, cx, cy):
        return False
    xs = [p[0] for p in loop]
    ys = [p[1] for p in loop]
    if (cx - radius < min(xs) - 1e-9 or cx + radius > max(xs) + 1e-9
            or cy - radius < min(ys) - 1e-9 or cy + radius > max(ys) + 1e-9):
        return False
    ring = list(loop)
    if ring[0] != ring[-1]:
        ring.append(ring[0])
    for i in range(len(ring) - 1):
        if _point_segment_distance(cx, cy, ring[i], ring[i + 1]) + 1e-9 < radius:
            return False
    return True


def _point_in_poly(loop, x: float, y: float) -> bool:
    pts = list(loop)
    if len(pts) < 3:
        return False
    inside = False
    j = len(pts) - 1
    for i, (xi, yi) in enumerate(pts):
        xj, yj = pts[j]
        if ((yi > y) != (yj > y)
                and x < (xj - xi) * (y - yi) / ((yj - yi) or 1e-18) + xi):
            inside = not inside
        j = i
    return inside


def _point_segment_distance(px, py, a, b) -> float:
    ax, ay = a
    bx, by = b
    dx, dy = bx - ax, by - ay
    length2 = dx * dx + dy * dy
    if length2 <= 1e-24:
        return math.hypot(px - ax, py - ay)
    t = max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / length2))
    return math.hypot(px - (ax + t * dx), py - (ay + t * dy))


def canonicalize_sae_spec(text) -> tuple[str, str]:
    """Canonical ``SAE-08`` form, or ``('', error)``."""
    raw = '' if text is None else str(text).strip()
    if not raw:
        return '', BAD_SPEC.format(name='')
    try:
        from kenforma.sae_port import sae_port_spec
        resolved = sae_port_spec(raw)
    except Exception as exc:
        message = plain_error_text(exc)
        return '', message or BAD_SPEC.format(name=raw)
    return resolved.name, ''


def sae_port_disabled_reason(window) -> str:
    if window is None:
        return ASSEMBLY_REFUSAL
    if window_is_assembly(window):
        return ASSEMBLY_REFUSAL
    part = getattr(window, '_last_part', None)
    if part is None:
        return ASSEMBLY_REFUSAL
    return ''


def sae_port_command_enabled(window) -> bool:
    return sae_port_disabled_reason(window) == ''


def parse_length_text(text, *, bad_message: str) -> tuple[Optional[float], str]:
    original = '' if text is None else str(text)
    raw = normalize_numeric_text(text)
    if not raw:
        return None, ''
    hint = decimal_comma_hint(original)
    if hint is not None:
        return None, hint
    try:
        value = float(raw)
    except (TypeError, ValueError):
        return None, bad_message
    if not math.isfinite(value):
        return None, bad_message
    return value, ''


def _plane_is_datum(plane: str) -> bool:
    return plane in (PLANE_XY, PLANE_OFFSET)


def validate_sae_port_input(
    spec: SaePortSpec, *, part=None, source: str = '',
) -> Optional[Refusal]:
    plane = (spec.plane or '').strip()
    if not plane:
        return Refusal(NEED_PLANE)
    if not _plane_is_datum(plane):
        faces = list_named_faces(part)
        if faces and plane not in faces:
            return Refusal(NEED_PLANE)
    name = (spec.name or '').strip()
    if name.lower() == 'part':
        return Refusal(RESERVED_FEATURE_NAME)
    if name and part is not None:
        message = feature_name_message(
            names_in_use(part), name, allow_blank=True)
        if message:
            return Refusal(message)
    canonical, error = canonicalize_sae_spec(spec.spec)
    if error:
        return Refusal(error)
    if (spec.center_x is None) != (spec.center_y is None):
        return Refusal(NEED_BOTH_CENTER)
    direction = (spec.direction or '').strip()
    if direction and direction not in ('+Z', '-Z'):
        return Refusal(BAD_DIRECTION)
    if canonical != spec.spec:
        return None
    return None


def validate_spec(spec: SaePortSpec, *, part=None, source: str = ''):
    refused = validate_sae_port_input(spec, part=part, source=source)
    if refused is not None:
        return refused
    canonical, error = canonicalize_sae_spec(spec.spec)
    if error:
        return Refusal(error)
    return None


def format_sae_port_call(part: str, spec: SaePortSpec) -> str:
    """One ``part.sae_port`` call. Name, center and direction omitted when blank."""
    unit = spec.length_unit or 'inch'
    if spec.plane == PLANE_XY:
        plane = f'{part}.XY_plane'
    elif spec.plane == PLANE_OFFSET:
        plane = (
            f'{part}.offset_plane({part}.XY_plane, '
            f'offset={_qty(spec.offset, unit)})'
        )
    else:
        plane = f'{part}.plane_from_face({spec.plane!r})'
    args = [f'plane={plane}']
    if spec.center_x is not None and spec.center_y is not None:
        args.append(
            f'center=({_qty(spec.center_x, unit)}, {_qty(spec.center_y, unit)})'
        )
    args.append(f'spec={spec.spec!r}')
    if (spec.direction or '').strip():
        args.append(f'direction={spec.direction.strip()!r}')
    if (spec.name or '').strip():
        args.append(f'name={spec.name.strip()!r}')
    return f'{part}.sae_port({", ".join(args)})'


def preflight_sae_port(
    part, spec: SaePortSpec, *, source: str = '', geometry: bool = True,
) -> str:
    if spec is None:
        return UNCHANGED
    fit = port_fit_refusal(spec, part=part)
    if fit:
        return fit
    try:
        _call_sae_port_on_part(part, spec, source=source)
    except Exception as exc:
        return _exception_message(exc)
    return ''


def apply_sae_port(
    source: str, spec: SaePortSpec, *, part=None, geometry: bool = True,
) -> 'SourceEdit | Refusal':
    original = source
    refused = validate_spec(spec, part=part, source=original)
    if refused is not None:
        return refused
    canonical, error = canonicalize_sae_spec(spec.spec)
    if error:
        return Refusal(error)
    spec = replace(spec, spec=canonical)
    fit = port_fit_refusal(spec, part=part)
    if fit:
        return Refusal(fit)
    pre = preflight_sae_port(part, spec, source=original, geometry=geometry)
    if pre:
        return _refuse(pre)

    tree = _parse(source)
    if isinstance(tree, Refusal):
        return tree
    owner = _part_name(tree)
    if owner is None:
        return Refusal(NO_PART)

    length_canon = _canonical_length_name(
        spec.length_unit or document_length_unit(original, part))
    bound_len = _bind_unit_expr(source, tree, length_canon)
    if isinstance(bound_len, Refusal):
        return bound_len
    source, tree, length_expr = bound_len
    ensured_len = ensure_unit_import(source, length_canon)
    if isinstance(ensured_len, Refusal):
        return ensured_len
    source, length_expr = ensured_len
    tree = _parse(source)
    if isinstance(tree, Refusal):
        return tree
    spec = replace(spec, length_unit=length_expr)
    after = _last_part_line(tree, owner)
    if after <= 0:
        return Refusal(NO_PART)

    block = format_sae_port_call(owner, spec)
    lines = source.split('\n')
    new = block.split('\n')
    if after > 0 and after <= len(lines) and lines[after - 1].strip():
        new = [''] + new
    out = lines[:after] + new + lines[after:]
    call_line = after + 1 + (1 if new and new[0] == '' else 0)
    text = '\n'.join(out)
    if source.endswith('\n') and not text.endswith('\n'):
        text += '\n'
    return SourceEdit(
        text=text,
        call_line=call_line,
        summary=f'SAE port {spec.spec}',
        base=original,
    )


def apply_sae_port_to_window(
    window, spec: SaePortSpec, *, geometry: bool = True,
) -> 'SourceEdit | Refusal':
    if window_is_assembly(window):
        refused = Refusal(ASSEMBLY_REFUSAL)
        _show_window_error(window, refused)
        return refused
    source = current_source(window)
    part = getattr(window, '_last_part', None)
    edit = apply_sae_port(source, spec, part=part, geometry=geometry)
    if isinstance(edit, Refusal):
        _show_window_error(window, edit)
        return edit
    prior_dirty = bool(getattr(window, '_dirty', False))
    replace_fn = getattr(window, '_replace_feature_source', None)
    wrote = False
    if callable(replace_fn):
        ok = replace_fn(edit.text, label=edit.summary)
        if not ok:
            refused = Refusal(UNCHANGED)
            _show_window_error(window, refused)
            return refused
        wrote = True
    else:
        editor = getattr(window, '_editor', None)
        writer = getattr(editor, 'replace_spans', None)
        if callable(writer):
            from kenforma.ui.hole_emit import replacement_span
            from kenforma.ui.source_undo import apply_replace_spans
            span = replacement_span(source, edit.text)
            if span is not None:
                stack = getattr(window, '_feature_source_undo', lambda: None)()
                apply_replace_spans(
                    writer, [span], label=edit.summary, source_undo=stack)
                wrote = True
        elif editor is not None and hasattr(editor, 'setText'):
            editor.setText(edit.text)
            wrote = True
    if hasattr(window, '_dirty'):
        window._dirty = True
    update = getattr(window, '_update_title', None)
    if callable(update):
        update()
    outcome = run_after_edit(window)
    if outcome.should_roll_back:
        if wrote:
            try:
                roll_back_edit(
                    window, source, edit.text,
                    prior_dirty=prior_dirty, rebuild=True)
            except Exception:
                pass
        refused = Refusal(UNCHANGED, plain_error_text(outcome.message))
        _show_window_error(window, refused)
        return refused
    go = getattr(getattr(window, '_editor', None), 'go_to_line', None)
    if callable(go) and edit.call_line:
        go(edit.call_line)
    return edit


def bind_sae_port(window):
    def _run():
        from kenforma.ui.product_sae_port_dialog import open_sae_port_dialog
        open_sae_port_dialog(window)
    return _run


def _call_sae_port_on_part(part, spec: SaePortSpec, *, source: str = ''):
    host = copy.deepcopy(part) if part is not None else None
    if host is None:
        if source:
            from kenforma.units import execute_kenforma_source
            try:
                namespace = execute_kenforma_source(source)
            except Exception as exc:
                raise TypeError(ASSEMBLY_REFUSAL) from exc
            host = namespace.get('part')
        if host is None:
            raise TypeError(ASSEMBLY_REFUSAL)
    plane = host.XY_plane
    if spec.plane == PLANE_OFFSET:
        from kenforma.units import cm, inch, meter, mm
        mapping = {
            'mm': mm, 'inch': inch, 'in': inch,
            'cm': cm, 'm': meter, 'meter': meter,
        }
        qty = mapping.get(spec.length_unit or 'inch', inch)
        plane = host.offset_plane(host.XY_plane, offset=float(spec.offset) * qty)
    elif not _plane_is_datum(spec.plane):
        plane = host.plane_from_face(spec.plane)
    kwargs = {'plane': plane, 'spec': spec.spec}
    if spec.center_x is not None and spec.center_y is not None:
        from kenforma.units import cm, inch, meter, mm
        mapping = {
            'mm': mm, 'inch': inch, 'in': inch,
            'cm': cm, 'm': meter, 'meter': meter,
        }
        qty = mapping.get(spec.length_unit or 'inch', inch)
        kwargs['center'] = (float(spec.center_x) * qty, float(spec.center_y) * qty)
    if (spec.direction or '').strip():
        kwargs['direction'] = spec.direction.strip()
    if (spec.name or '').strip():
        kwargs['name'] = spec.name.strip()
    host.sae_port(**kwargs)
    return host


def _qty(magnitude, unit: str) -> str:
    return f'{_source_number(magnitude)} * {unit}'


def _source_number(magnitude) -> str:
    value = float(magnitude)
    if value.is_integer():
        return str(int(value)) if abs(value) < 1e12 else f'{value:.1f}'
    text = f'{value:.10g}'
    return text


def plain_error_text(exc) -> str:
    """User-facing sentence. Never the raw ``Part.sae_port`` API text."""
    if exc is None:
        return ''
    text = exc if isinstance(exc, str) else str(exc)
    text = text.strip()
    lowered = text.lower()
    if 'pythonocc-core is required' in lowered or "no module named 'occ" in lowered:
        return ''
    if 'Part.sae_port(plane=' in text or text.startswith('Part.sae_port(plane'):
        return NEED_PLANE
    if 'Part.sae_port(center=' in text:
        return BAD_CENTER.format(axis='X', length_unit='the document unit')
    stripped = _KERNEL_PREFIX.sub('', text, count=1).strip()
    return stripped or UNCHANGED


def _exception_message(exc) -> str:
    return plain_error_text(exc) or UNCHANGED


def _refuse(message: str) -> Refusal:
    return Refusal((message or '').strip() or UNCHANGED)


def _show_window_error(window, refused: Refusal) -> None:
    bar = getattr(window, '_statusbar', None)
    show = getattr(bar, 'show_error', None)
    if callable(show):
        show(str(refused))


__all__ = (
    'ASSEMBLY_REFUSAL',
    'BAD_CENTER',
    'BAD_DIRECTION',
    'BAD_SPEC',
    'BOSS_TOO_WIDE',
    'CENTER_TIP',
    'COMMA_HINT',
    'DEFAULT_SPEC',
    'DIRECTIONS',
    'DIRECTION_TIP',
    'DIR_INTO_LABEL',
    'DIR_UP_LABEL',
    'KEY_SAE_PORT',
    'NEED_BOTH_CENTER',
    'NEED_PLANE',
    'PLANE_OFFSET',
    'PLANE_TIP',
    'PLANE_XY',
    'PORT_TOO_DEEP',
    'RESERVED_FEATURE_NAME',
    'SAE_PORT_KEYWORDS',
    'SAE_SPECS',
    'TITLE_SAE_PORT',
    'TOO_CLOSE_TO_EDGE',
    'UNCHANGED',
    'SaePortSpec',
    'apply_sae_port',
    'apply_sae_port_to_window',
    'bind_sae_port',
    'canonicalize_sae_spec',
    'center_origin_name',
    'default_center',
    'default_offset',
    'display_length_unit',
    'echo_number_text',
    'entry_loop_and_thickness',
    'field_length_unit',
    'format_sae_port_call',
    'format_user_length',
    'length_unit_label',
    'list_named_faces',
    'list_sae_spec_rows',
    'list_sae_specs',
    'parse_length_text',
    'plain_error_text',
    'port_fit_refusal',
    'preflight_sae_port',
    'sae_port_command_enabled',
    'sae_port_disabled_reason',
    'seed_center_xy',
    'seed_face_identifier',
    'spec_readout_text',
    'validate_sae_port_input',
)
