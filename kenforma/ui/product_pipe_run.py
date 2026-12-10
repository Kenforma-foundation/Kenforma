"""Ctrl+K "Pipe Run…": one ``part.pipe_run(...)`` line from a form.

The form owns no geometry rules of its own. Every refusal that is about
the run (too few points, a repeated point, a leg too short for its
bends, an elbow the size does not come in, a bend radius that would
fold the wall) comes from running the real :meth:`Part.pipe_run` on a
copy of the part, so the dialog can never accept a run the kernel
refuses or refuse one it accepts. Only text that is not a number is
refused here. A name another feature already holds is a host-part
warning when the kernel accepts it, not a form refusal. One edit, one
undo. Create only; flanges follow #4589.
"""
from __future__ import annotations

import ast
import copy
import math
import re
import warnings
from dataclasses import dataclass
from fractions import Fraction
from typing import Optional

from kenforma.ui._numeric_text import normalize_numeric_text
from kenforma.ui._source_rewrite import display_length_unit, quantity_text
from kenforma.ui.picking import Refusal
from kenforma.ui.product_extrude_conditions import (
    current_source,
    window_is_assembly,
)

KEY_PIPE_RUN = 'pipe_run'
TITLE_PIPE_RUN = 'Pipe Run\u2026'
KEYWORDS_PIPE_RUN = (
    'pipe run', 'piping run', 'pipe route', 'route pipe', 'elbow',
    'bent pipe', 'pipe path',
)
SUMMARY = 'Pipe run'
ELBOWS = ('LR', 'SR')
DEFAULT_NPS = 2
DEFAULT_SCHEDULE = 40
AUTO_PREFIX = 'PipeRun'

ASSEMBLY_REASON = (
    'Pipe Run adds to a part. This file is an assembly; '
    'open the part file to add a run.')
NO_SOURCE_REASON = 'Open a part file to add a pipe run.'
POINT_INVALID = 'Point {row} {axis} must be a number in {unit}.'
BEND_INVALID = (
    'Bend radius must be a number in {unit}, or empty to use the '
    'elbow radius.')
UNCHANGED = 'The file was not changed.'
NAME_SHADOWED = (
    "This file already uses the name 'pipe_size' for something else, "
    'so the run cannot name its pipe size. Rename it and try again.')

_AXES = ('X', 'Y', 'Z')
_SI_PER_UNIT = {
    'um': 1e-6, 'mm': 0.001, 'cm': 0.01, 'm': 1.0, 'meter': 1.0,
    'inch': 0.0254, 'in': 0.0254,
}
_KERNEL_PREFIX = re.compile(
    r'^(?:Part\.pipe_run|elbow_radius|fillet_route|validate_polyline)'
    r':\s*')


@dataclass(frozen=True)
class PipeRunSpec:
    points: tuple            # ((x, y, z), ...) floats in ``unit``
    nps: float
    schedule: object         # int or str, a kenforma.pipe table key
    elbow: str = 'LR'
    bend_radius: Optional[float] = None   # in ``unit``; None = elbow
    name: str = ''           # '' = the kernel's own PipeRun<n>
    unit: str = 'mm'


# -- size and schedule tables ------------------------------------------

def _table():
    from kenforma import pipe as _pipe
    return _pipe._TABLE


def nps_values() -> tuple:
    """Every NPS the kenforma.pipe table carries, smallest first."""
    return tuple(sorted({float(n) for n, _s in _table()}))


def nps_label(nps: float) -> str:
    frac = Fraction(float(nps)).limit_denominator(16)
    whole, rest = divmod(frac.numerator, frac.denominator)
    if rest == 0:
        return str(whole)
    part = f'{rest}/{frac.denominator}'
    return f'{whole}-{part}' if whole else part


def schedules_for(nps: float) -> tuple:
    """Every schedule the table carries at ``nps``, in table order."""
    from kenforma import pipe as _pipe
    found = [s for n, s in _table() if float(n) == float(nps)]
    return tuple(sorted(set(found), key=_pipe._sch_sort_key))


def schedule_label(schedule) -> str:
    return f'Sch {schedule}' if isinstance(schedule, int) else str(schedule)


def _nps_literal(nps: float) -> str:
    value = float(nps)
    return str(int(value)) if value.is_integer() else repr(value)


def _table_nps(nps: float):
    for n, _s in _table():
        if float(n) == float(nps):
            return n
    return nps


# -- parsing ------------------------------------------------------------

def unit_label(unit: str) -> str:
    if unit == 'um':
        return '\u00b5m'
    if unit == 'meter':
        return 'm'
    return 'in' if unit in ('inch', 'in') else (unit or 'mm')


def si_per_unit(unit: str) -> float:
    return _SI_PER_UNIT.get(unit or 'mm', 0.001)


def parse_number(text) -> Optional[float]:
    raw = normalize_numeric_text(str(text or '')).strip()
    if not raw:
        return None
    try:
        value = float(raw)
    except ValueError:
        return None
    return value if math.isfinite(value) else None


def parse_points(rows, unit: str):
    """``(points, error, (row, col))``. Empty or non-number cells refuse."""
    points = []
    for r, row in enumerate(rows):
        values = []
        for c, text in enumerate(tuple(row)[:3]):
            value = parse_number(text)
            if value is None:
                return (), POINT_INVALID.format(
                    row=r + 1, axis=_AXES[c], unit=unit_label(unit)), (r, c)
            values.append(value)
        points.append(tuple(values))
    return tuple(points), '', None


def parse_bend(text, unit: str):
    """``(radius or None, error)``. Empty is None: use the elbow radius."""
    if not str(text or '').strip():
        return None, ''
    value = parse_number(text)
    if value is None:
        return None, BEND_INVALID.format(unit=unit_label(unit))
    return value, ''


# -- the real call on a copy ---------------------------------------------

_ELBOW_SIZE = re.compile(
    r'^NPS (\S+) has no ASME B16\.9 (long|short)-radius elbow '
    r'\(NPS (\S+) to 24\)\.$')
ELBOW_SIZE_COPY = (
    'NPS {nps} has no ASME B16.9 {kind}-radius elbow. Pick an NPS from '
    '{lo} to 24, or type a Bend radius.')


def plain_copy(exc: BaseException) -> str:
    text = str(exc).strip() or type(exc).__name__
    text = _KERNEL_PREFIX.sub('', text)
    match = _ELBOW_SIZE.match(text)
    if match:
        nps, kind, lo = match.groups()
        try:
            nps = nps_label(float(nps))
        except ValueError:
            pass
        return ELBOW_SIZE_COPY.format(nps=nps, kind=kind, lo=lo)
    return text[:1].upper() + text[1:]


def _kernel_args(spec: PipeRunSpec):
    from kenforma.pipe import pipe_size
    from kenforma.units import Q_
    unit = spec.unit or 'mm'
    unit = 'meter' if unit == 'm' else ('inch' if unit == 'in' else unit)
    pts = [tuple(Q_(float(v), unit) for v in p) for p in spec.points]
    bend = (None if spec.bend_radius is None
            else Q_(float(spec.bend_radius), unit))
    pipe = pipe_size(_table_nps(spec.nps), spec.schedule)
    return pts, pipe, bend


def _scratch(part):
    if part is not None:
        try:
            return copy.deepcopy(part)
        except Exception:
            pass
    from kenforma.part import Part
    return Part(name='PipeRunCheck')


def _kernel_run(spec: PipeRunSpec, part=None) -> str:
    """Empty when ``Part.pipe_run`` accepts ``spec`` on a copy of ``part``."""
    try:
        pts, pipe, bend = _kernel_args(spec)
        scratch = _scratch(part)
        with warnings.catch_warnings():
            warnings.simplefilter('ignore')
            scratch.pipe_run(pts, pipe, elbow=spec.elbow,
                             bend_radius=bend, name=spec.name or None)
        return ''
    except Exception as exc:  # noqa: BLE001 - every refusal is copy
        return plain_copy(exc)


def run_feature_names(name: str) -> list[str]:
    """Feature names ``Part.pipe_run`` registers for ``name``.

    ``<name>_start`` is a datum plane; a clash there is the kernel's
    refusal (``preflight``), not a warning, so it is not listed.
    """
    name = str(name or '').strip()
    if not name:
        return []
    return [name, f'{name}_path', f'{name}_section']


def duplicate_name_note(part, name: str) -> str:
    """Present-tense warning from the host part, before OK.

    Covers the helper features the run registers (``<name>_path``,
    ``<name>_section``) as well as the bare name; a helper clash says
    the run adds them.
    Positions are 1-based among the host's features and never include
    the run that has not been inserted yet. Kind ids are plain words.
    """
    from kenforma.ui.product_name_warning import (
        duplicate_name_note as shared_note,
    )
    names = run_feature_names(name)
    return shared_note(part, names, noun='run', helpers=names[1:])


def preflight(spec: PipeRunSpec, part=None) -> str:
    """Empty when ``Part.pipe_run`` accepts ``spec`` on a copy of ``part``.

    Otherwise the kernel's own refusal, kernel prefix removed.
    """
    return _kernel_run(spec, part)


def auto_name(part) -> str:
    from kenforma.part.feature_names import next_auto_name
    try:
        return next_auto_name(part, AUTO_PREFIX) if part is not None \
            else f'{AUTO_PREFIX}1'
    except Exception:
        return f'{AUTO_PREFIX}1'


def name_error(part, name: str) -> str:
    # Duplicate names are a kernel warning, not a refusal: Part.pipe_run
    # accepts a name another (non-run) feature already holds.
    return ''


def validate(rows, nps, schedule, elbow, bend_text, name_text, unit,
             part=None):
    """``(spec, error, field)``; ``field`` is 'points', 'bend', 'name',
    'run' or ''. ``run`` refusals are the kernel's. A duplicate non-run
    name is a host-part warning in ``error`` with a spec so Insert
    stays enabled."""
    points, error, _cell = parse_points(rows, unit)
    if error:
        return None, error, 'points'
    bend, error = parse_bend(bend_text, unit)
    if error:
        return None, error, 'bend'
    name = str(name_text or '').strip()
    error = name_error(part, name)
    if error:
        return None, error, 'name'
    spec = PipeRunSpec(points, float(nps), schedule, elbow, bend, name,
                       unit or 'mm')
    error = preflight(spec, part if name else None)
    if error:
        return None, error, 'run'
    notes = (through_solid_note(spec, part), duplicate_name_note(part, name))
    return spec, '\n'.join(n for n in notes if n), ''


THROUGH_SOLID = (
    "Points {a} to {b} run through the part's box, so the pipe "
    'may cut the part. Click Auto-route to go around it, or move the '
    'points.')
THROUGH_SOLID_MOVE = (
    "Points {a} to {b} run through the part's box, so the pipe "
    'may cut the part. Move the points.')
THROUGH_SOLID_PORT = (
    "Point {n} is closer to the part than the pipe's radius ({r:.4g} mm), "
    'so the pipe cuts the part there. Move point {n} at least {d:.4g} mm '
    'further from the part.')
THROUGH_SOLID_PORTS = (
    "Points {a} and {b} are closer to the part than the pipe's radius "
    '({r:.4g} mm), so the pipe cuts the part there. Move point {a} at '
    'least {da:.4g} mm and point {b} at least {db:.4g} mm further from '
    'the part.')
# Below this the pipe skin only touches the grown box (Auto-route's
# OD/2 fallback is tangent), which is not a crossing.
_CROSS_TOL_SI = 1e-9


def _segment_crosses_box(a, b, lo, hi) -> bool:
    """True when segment ``a``-``b`` enters the open AABB ``lo``-``hi``."""
    t0, t1 = 0.0, 1.0
    for p, q, l, h in zip(a, b, lo, hi):
        d = q - p
        if d == 0.0:
            if not l < p < h:
                return False
            continue
        u, v = (l - p) / d, (h - p) / d
        if u > v:
            u, v = v, u
        t0, t1 = max(t0, u), min(t1, v)
        if t0 >= t1:
            return False
    return True


def _port_move_mm(radius_si, dist_si) -> float:
    """Millimetres a port must move, rounded up, at least 0.01."""
    need_mm = max(0.0, (float(radius_si) - float(dist_si)) * 1000.0)
    return max(0.01, math.ceil(need_mm * 100.0 - 1e-9) / 100.0)


def _through_solid_port_copy(n, radius_si, dist_si) -> str:
    """Move-point copy when a kept port sits inside the grown box."""
    return THROUGH_SOLID_PORT.format(
        n=n, r=float(radius_si) * 1000.0,
        d=_port_move_mm(radius_si, dist_si))


def _through_solid_ports_copy(a, b, radius_si, dist_a, dist_b) -> str:
    """Move-point copy when both kept ports sit inside the grown box."""
    return THROUGH_SOLID_PORTS.format(
        a=a, b=b, r=float(radius_si) * 1000.0,
        da=_port_move_mm(radius_si, dist_a),
        db=_port_move_mm(radius_si, dist_b))


def _axis_exit_si(point, lo, hi) -> float:
    """Shortest axis-aligned move that leaves the open AABB, metres."""
    return max(0.0, min(
        min(v - l, h - v) for v, l, h in zip(point, lo, hi)))


def _auto_route_clears_through_solid(spec, part, lo, hi, scale) -> bool:
    """True when Auto-route's fill would no longer cross the grown box."""
    bend_text = ('' if spec.bend_radius is None
                 else route_text(spec.bend_radius))
    rows = tuple(tuple(route_text(v) for v in p) for p in spec.points)
    filled, _why = auto_route(
        rows, spec.nps, spec.schedule, spec.elbow, bend_text,
        spec.unit, part=part)
    if not filled:
        return False
    pts = [tuple(float(v) * scale for v in p) for p in filled]
    return not any(
        _segment_crosses_box(pts[k], pts[k + 1], lo, hi)
        for k in range(len(pts) - 1))


def through_solid_note(spec, part) -> str:
    """Warning when a straight leg's pipe enters the part's solid box.

    The obstacle is the same ``part.bbox_si()`` Auto-route routes
    around, grown by half the pipe OD (less a nanometre, so a leg whose
    skin only touches the box is clear). It is a warning, not a
    refusal: OK still writes the run, as before. Bends are not checked.
    Auto-route is offered only when its fill would clear the warning;
    every kept port inside the grown box is named in one move-point
    note, each with its own minimum move.
    """
    if spec is None or part is None:
        return ''
    box = _solid_box_si(part)
    if box is None:
        return ''
    scale = si_per_unit(spec.unit)
    try:
        od_si, _r = _od_radius_si(spec.nps, spec.schedule, spec.elbow,
                                  spec.bend_radius, scale)
    except Exception:
        return ''
    radius_si = 0.5 * od_si
    grow = radius_si - _CROSS_TOL_SI
    lo = tuple(v - grow for v in box[0])
    hi = tuple(v + grow for v in box[1])
    pts = [tuple(float(v) * scale for v in p) for p in spec.points]
    n = len(pts)
    first_cross = None
    for k in range(n - 1):
        if _segment_crosses_box(pts[k], pts[k + 1], lo, hi):
            first_cross = k
            break
    if first_cross is None:
        return ''
    inside_ports = []
    for j in ((0, n - 1) if n >= 2 else (0,)):
        if j in inside_ports:
            continue
        if _point_inside_box(pts[j], (lo, hi)):
            inside_ports.append(j)
    if inside_ports:
        # Shortest move that leaves the grown box along one axis; the
        # Euclidean box distance under-reports it at corners (#4652 r2).
        dists = [
            radius_si - _axis_exit_si(pts[j], lo, hi)
            for j in inside_ports]
        if len(inside_ports) == 1:
            return _through_solid_port_copy(
                inside_ports[0] + 1, radius_si, dists[0])
        # One sentence for both ends, so the note fits at 14 pt
        # DejaVu without crowding OK / Cancel (#4652 r3).
        return _through_solid_ports_copy(
            inside_ports[0] + 1, inside_ports[1] + 1, radius_si,
            dists[0], dists[1])
    a, b = first_cross + 1, first_cross + 2
    if _auto_route_clears_through_solid(spec, part, lo, hi, scale):
        return THROUGH_SOLID.format(a=a, b=b)
    return THROUGH_SOLID_MOVE.format(a=a, b=b)


def summary_line(spec: PipeRunSpec) -> str:
    """One plain line about the pipe the run will use."""
    try:
        from kenforma.pipe import pipe_size
        from kenforma.routing.weldment import elbow_radius
        pipe = pipe_size(_table_nps(spec.nps), spec.schedule)
        scale = 0.0254 / si_per_unit(spec.unit)
        od = float(pipe.OD) * scale
        if spec.bend_radius is None:
            radius = elbow_radius(pipe.nominal, spec.elbow) * scale
        else:
            radius = spec.bend_radius
    except Exception:
        return ''
    label = unit_label(spec.unit)
    return (f'NPS {nps_label(spec.nps)} {schedule_label(spec.schedule)}: '
            f'OD {od:.4g} {label}, bend radius {radius:.4g} {label}.')


# -- Auto-route ----------------------------------------------------------

AUTO_ROUTE_TEXT = '&Auto-route'
AUTO_ROUTE_TOOLTIP = (
    "Route from the first point to the last around the part's solid "
    'bounding box, the only obstacle. The first and last legs set the '
    'port directions. With 3 or more points, the 2nd and second-to-last '
    'points set only the turn directions. The pipe keeps a 5 mm gap '
    'from the box when there is room. Fills the points; nothing is '
    'written until OK.')
AUTO_ROUTE_KEPT = 'The points were not changed.'
AUTO_ROUTE_NO_PART = (
    'Auto-route needs the part to route around. Run the file first. '
    + AUTO_ROUTE_KEPT)
AUTO_ROUTE_NO_SOLID = (
    'Auto-route needs a solid in the part to route around, and the '
    'part has none yet. ' + AUTO_ROUTE_KEPT)
AUTO_ROUTE_AXIS = (
    'Auto-route needs the {leg} leg (points {a} to {b}) to run along '
    'X, Y or Z: it sets the {port} port direction. ' + AUTO_ROUTE_KEPT)
AUTO_ROUTE_NO_ROUTE = (
    'Auto-route found no route around the part. Move point 1 or '
    'point {last} farther from the part, or add a point after the '
    'start and before the end to set the turn directions. '
    + AUTO_ROUTE_KEPT)
AUTO_ROUTE_UNBUILDABLE = (
    'Auto-route found a route the pipe run cannot build: {why} '
    + AUTO_ROUTE_KEPT)
AUTO_ROUTE_INSIDE = (
    "Point {k} is inside the part's box. Move it outside "
    'the part. ' + AUTO_ROUTE_KEPT)
AUTO_ROUTE_TOO_CLOSE = (
    'Point {k} is too close to the part to turn. Move it farther '
    'from the part. ' + AUTO_ROUTE_KEPT)
AUTO_ROUTE_FILLED = 'Auto-route filled {n} points around the part.'
AUTO_ROUTE_REFILLED = (
    'Auto-route filled {n} points again for the new pipe size.')
AUTO_ROUTE_REFILLED_SCHEDULE = (
    'Auto-route filled {n} points again for the new schedule.')
AUTO_ROUTE_REFILLED_ELBOW = (
    'Auto-route filled {n} points again for the new elbow.')
AUTO_ROUTE_UNCHANGED_SCHEDULE = (
    'The route is unchanged for the new schedule.')
# Gap between the pipe skin and the solid box (clearance is OD/2 + gap).
AUTO_ROUTE_WALL_GAP_SI = 0.005
AUTO_ROUTE_NO_GAP_TOUCHES = (
    'There is no room for a {gap:g} mm gap; the pipe touches '
    "the part's box.")
AUTO_ROUTE_NO_GAP_CUTS = (
    'There is no room for a {gap:g} mm gap; the pipe cuts into '
    "the part's box.")
AUTO_ROUTE_NO_GAP_PASSES = (
    'There is no room for a {gap:g} mm gap; the pipe passes '
    "{dist:.1f} mm from the part's box.")


def auto_route_no_gap(skin_gap_si: float) -> str:
    """Fallback copy from the built pipe's skin-to-box clearance.

    The millimetre figure in '5 mm gap' is ``AUTO_ROUTE_WALL_GAP_SI``.
    A clearance at or above that gap adds no note. Near-zero clearance
    is 'touches'; a negative clearance (the bend arcs bring the skin
    inside the box) is 'cuts into'; otherwise the measured distance is
    shown rounded down to 0.1 mm, so the note never prints a negative
    gap or 'passes 5.0 mm'.
    """
    want = AUTO_ROUTE_WALL_GAP_SI
    gap_mm = want * 1000
    if float(skin_gap_si) >= want - 1e-12:
        return ''
    if float(skin_gap_si) <= -5e-5:
        return AUTO_ROUTE_NO_GAP_CUTS.format(gap=gap_mm)
    if float(skin_gap_si) < 5e-5:
        return AUTO_ROUTE_NO_GAP_TOUCHES.format(gap=gap_mm)
    # Round down so 4.95-5 mm never reads 'passes 5.0 mm' (#4642 NIT).
    tenths = math.floor(float(skin_gap_si) * 1e4 + 1e-6) / 10
    return AUTO_ROUTE_NO_GAP_PASSES.format(gap=gap_mm, dist=tenths)


AUTO_ROUTE_REPLACED = (
    'It replaced {m} typed middle points. Cancel discards the whole '
    'run, typed points included.')
AUTO_ROUTE_REPLACED_ONE = (
    'It replaced 1 typed middle point. Cancel discards the whole '
    'run, typed points included.')
_ROUTE_PREFIX = re.compile(r'^route_line:\s*')
_SOLID_SPAN_SI = 2e-9


def _port_axis(a, b):
    """World axis from ``a`` toward ``b``, or None when not along one."""
    delta = [float(q) - float(p) for p, q in zip(a, b)]
    moving = [k for k, v in enumerate(delta) if v != 0.0]
    if len(moving) != 1:
        return None
    axis = [0.0, 0.0, 0.0]
    axis[moving[0]] = 1.0 if delta[moving[0]] > 0 else -1.0
    return tuple(axis)


def _dominant_axis(a, b):
    """Signed world axis of the largest |b − a| component, or None."""
    delta = [float(q) - float(p) for p, q in zip(a, b)]
    if not any(v != 0.0 for v in delta):
        return None
    k = max(range(len(delta)), key=lambda i: abs(delta[i]))
    axis = [0.0] * len(delta)
    axis[k] = 1.0 if delta[k] > 0 else -1.0
    return tuple(axis)


def _solid_box_si(part):
    """The part's solid AABB in metres, or None when it has no solid."""
    try:
        lo, hi = part.bbox_si()
        lo = tuple(float(v) for v in lo)
        hi = tuple(float(v) for v in hi)
    except Exception:
        return None
    if len(lo) != 3 or len(hi) != 3:
        return None
    if not all(math.isfinite(v) for v in lo + hi):
        return None
    if any(h - l <= _SOLID_SPAN_SI for l, h in zip(lo, hi)):
        return None
    return lo, hi


def _point_inside_box(point_si, box) -> bool:
    """True when ``point_si`` is strictly inside the AABB."""
    lo, hi = box
    return all(l < v < h for l, v, h in zip(lo, point_si, hi))


def _aabb_distance_si(point_si, box) -> float:
    """Euclidean distance from ``point_si`` to the AABB, in metres."""
    lo, hi = box
    d2 = 0.0
    for p, l, h in zip(point_si, lo, hi):
        if p < l:
            d2 += (l - p) ** 2
        elif p > h:
            d2 += (p - h) ** 2
    return d2 ** 0.5


def _pipe_skin_gap_si(points_si, radius_si, od_si, box, steps=120) -> float:
    """Min pipe-skin-to-box clearance along the filleted centreline, metres."""
    from kenforma.routing.weldment import fillet_route
    try:
        segs = fillet_route(points_si, radius_si)
    except Exception:
        segs = ()
    best = float('inf')
    if not segs:
        pts = [tuple(float(c) for c in p) for p in points_si]
        for a, b in zip(pts, pts[1:]):
            for i in range(steps + 1):
                t = i / steps
                p = tuple(x + (y - x) * t for x, y in zip(a, b))
                best = min(best, _aabb_distance_si(p, box))
        return best - 0.5 * float(od_si)
    for seg in segs:
        if seg.kind == 'arc':
            pts = _arc_samples(seg, steps)
        else:
            pts = [tuple(x + (y - x) * (i / steps)
                         for x, y in zip(seg.start, seg.end))
                   for i in range(steps + 1)]
        for p in pts:
            best = min(best, _aabb_distance_si(p, box))
    return best - 0.5 * float(od_si)


def _arc_samples(seg, steps):
    """Points along a ``RouteSegment`` arc, including the ends."""
    c = seg.center
    start = tuple(a - b for a, b in zip(seg.start, c))
    end = tuple(a - b for a, b in zip(seg.end, c))
    ax = (start[1] * end[2] - start[2] * end[1],
          start[2] * end[0] - start[0] * end[2],
          start[0] * end[1] - start[1] * end[0])
    nrm = math.sqrt(ax[0] * ax[0] + ax[1] * ax[1] + ax[2] * ax[2])
    if nrm < 1e-18:
        return (seg.start, seg.mid or seg.end, seg.end)
    axis = (ax[0] / nrm, ax[1] / nrm, ax[2] / nrm)
    out = []
    ang = float(seg.angle_rad)
    for i in range(steps + 1):
        t = i / steps
        out.append(_rodrigues(c, axis, start, ang * t))
    return tuple(out)


def _rodrigues(center, axis, vec, ang):
    ca, sa = math.cos(ang), math.sin(ang)
    kx = (axis[1] * vec[2] - axis[2] * vec[1],
          axis[2] * vec[0] - axis[0] * vec[2],
          axis[0] * vec[1] - axis[1] * vec[0])
    kdot = axis[0] * vec[0] + axis[1] * vec[1] + axis[2] * vec[2]
    return tuple(center[j] + vec[j] * ca + kx[j] * sa
                 + axis[j] * kdot * (1.0 - ca) for j in range(3))


def _port_too_close_k(start_si, end_si, n, box, limit):
    """1-based port index within ``limit`` of ``box``, else None."""
    if _aabb_distance_si(start_si, box) <= limit:
        return 1
    if _aabb_distance_si(end_si, box) <= limit:
        return n
    return None


def _od_radius_si(nps, schedule, elbow, bend, scale):
    """Pipe OD and bend radius in metres (bend field wins over elbow)."""
    from kenforma.pipe import pipe_size
    from kenforma.routing.weldment import elbow_radius
    pipe = pipe_size(_table_nps(nps), schedule)
    od_si = float(pipe.OD) * 0.0254
    radius_si = (float(bend) * scale if bend is not None
                 else elbow_radius(pipe.nominal, elbow) * 0.0254)
    return od_si, radius_si


def auto_route_replaced(m: int) -> str:
    """Success-note clause after a fill that dropped typed middle points."""
    if int(m) == 1:
        return AUTO_ROUTE_REPLACED_ONE
    return AUTO_ROUTE_REPLACED.format(m=m)


def auto_route_seed(part, nps, schedule, elbow, bend_text, unit):
    """Two default ports outside the solid box, or None when no solid.

    Point 1 is at ``x_min − (OD/2 + 2R)`` and point 2 at
    ``x_max + (OD/2 + 2R)``, on the bbox Y/Z centre, so the first
    Auto-route click has room to turn. Guide-only parts (no solid)
    return None and keep ``polyline_seed``.
    """
    box = _solid_box_si(part)
    if box is None:
        return None
    scale = si_per_unit(unit)
    bend, error = parse_bend(bend_text, unit)
    if error:
        return None
    try:
        od_si, radius_si = _od_radius_si(nps, schedule, elbow, bend, scale)
    except Exception:
        return None
    offset = 0.5 * od_si + 2.0 * radius_si
    lo, hi = box
    y_c = 0.5 * (lo[1] + hi[1])
    z_c = 0.5 * (lo[2] + hi[2])
    return (
        ((lo[0] - offset) / scale, y_c / scale, z_c / scale),
        ((hi[0] + offset) / scale, y_c / scale, z_c / scale),
    )


def route_text(value: float) -> str:
    """Cell text for a routed coordinate: no 6-digit rounding."""
    text = f'{round(float(value), 9):.12g}'
    return '0' if text in ('-0', '-0.0') else text


def auto_route(rows, nps, schedule, elbow, bend_text, unit, part=None):
    """``(rows, '')`` routed around the part's solid box, or ``((), why)``.

    Pure: the caller fills the table only on success, so a refusal
    leaves every typed point as it was. The ports are the first and
    last points. With 3 or more points the first leg sets the start
    direction and the last leg the arrival direction (both must be
    world axes). With exactly 2 points the dominant axis of
    (end − start) is used for both ports, so the default table is
    not refused as off-axis. The only obstacle is ``part.bbox_si()``,
    grown by half the pipe OD plus ``AUTO_ROUTE_WALL_GAP_SI``; when
    that finds no buildable route it routes again with half the OD
    alone (the pre-gap rule), so no run that used to fill now refuses. The routed points must pass the same
    ``Part.pipe_run`` preflight the form uses, so Auto-route never
    fills a run OK would refuse.
    """
    points, error, _cell = parse_points(rows, unit)
    if error:
        return (), error + ' ' + AUTO_ROUTE_KEPT
    if len(points) < 2:
        return (), AUTO_ROUTE_NO_ROUTE.format(last=max(len(points), 1))
    bend, error = parse_bend(bend_text, unit)
    if error:
        return (), error + ' ' + AUTO_ROUTE_KEPT
    if part is None:
        return (), AUTO_ROUTE_NO_PART
    n = len(points)
    if n == 2:
        start_dir = _dominant_axis(points[0], points[1])
        if start_dir is None:
            return (), AUTO_ROUTE_AXIS.format(leg='first', a=1, b=2,
                                              port='start')
        end_dir = tuple(-c for c in start_dir)
    else:
        start_dir = _port_axis(points[0], points[1])
        if start_dir is None:
            return (), AUTO_ROUTE_AXIS.format(leg='first', a=1, b=2,
                                              port='start')
        end_dir = _port_axis(points[-1], points[-2])
        if end_dir is None:
            return (), AUTO_ROUTE_AXIS.format(leg='last', a=n - 1, b=n,
                                              port='end')
    box = _solid_box_si(part)
    if box is None:
        return (), AUTO_ROUTE_NO_SOLID
    scale = si_per_unit(unit)
    start_si = tuple(v * scale for v in points[0])
    end_si = tuple(v * scale for v in points[-1])
    if _point_inside_box(start_si, box):
        return (), AUTO_ROUTE_INSIDE.format(k=1)
    if _point_inside_box(end_si, box):
        return (), AUTO_ROUTE_INSIDE.format(k=n)
    try:
        od_si, radius_si = _od_radius_si(nps, schedule, elbow, bend, scale)
    except Exception as exc:  # noqa: BLE001 - refusal is copy
        return (), plain_copy(exc) + ' ' + AUTO_ROUTE_KEPT
    from kenforma.routing.router import route_line
    from kenforma.routing.weldment import RouteError
    try:
        gapped = route_line(
            start_si, start_dir, end_si, end_dir,
            radius_si=radius_si, obstacles_si=(box,),
            clearance_si=0.5 * od_si + AUTO_ROUTE_WALL_GAP_SI)
    except RouteError:
        gapped = None
    if gapped is not None:
        out = tuple(tuple(route_text(v / scale) for v in p)
                    for p in gapped.points_si)
        spec, _error, _field = validate(out, nps, schedule, elbow,
                                        bend_text, '', unit, part=None)
        if spec is not None:
            return out, ''
    # No room for the wall gap: route touching the box, as before.
    try:
        routed = route_line(
            start_si, start_dir, end_si, end_dir,
            radius_si=radius_si, obstacles_si=(box,),
            clearance_si=0.5 * od_si)
    except RouteError as err:
        if getattr(err, 'code', '') in ('no_route', 'search_limit'):
            k = _port_too_close_k(
                start_si, end_si, n, box, 0.5 * od_si + radius_si)
            if k is not None:
                return (), AUTO_ROUTE_TOO_CLOSE.format(k=k)
            return (), AUTO_ROUTE_NO_ROUTE.format(last=n)
        why = _ROUTE_PREFIX.sub('', str(err).strip())
        why = why[:1].upper() + why[1:]
        return (), (why + ' ' + AUTO_ROUTE_KEPT).strip()
    out = tuple(tuple(route_text(v / scale) for v in p)
                for p in routed.points_si)
    spec, error, field = validate(out, nps, schedule, elbow, bend_text,
                                  '', unit, part=None)
    if spec is None:
        return (), AUTO_ROUTE_UNBUILDABLE.format(why=error)
    skin = _pipe_skin_gap_si(routed.points_si, radius_si, od_si, box)
    return out, auto_route_no_gap(skin)


# -- source --------------------------------------------------------------

def _q(value: float, unit: str, source: str) -> str:
    text = quantity_text(float(value), unit, source=source)
    if isinstance(text, Refusal) or not text:
        return f'{float(value)!r} * {unit}'
    return str(text)


def emit_pipe_run_call(spec: PipeRunSpec, owner: str = 'part',
                       source: str = '') -> str:
    unit = spec.unit or 'mm'
    pts = ', '.join(
        '(' + ', '.join(_q(v, unit, source) for v in p) + ')'
        for p in spec.points)
    sched = repr(spec.schedule)
    args = [f'[{pts}]',
            f'pipe_size({_nps_literal(spec.nps)}, {sched})']
    if spec.bend_radius is not None:
        args.append(f'bend_radius={_q(spec.bend_radius, unit, source)}')
    elif spec.elbow != 'LR':
        args.append(f'elbow={spec.elbow!r}')
    if spec.name:
        args.append(f'name={spec.name!r}')
    return f'{owner}.pipe_run(' + ', '.join(args) + ')'


def _binds_pipe_size_otherwise(tree) -> bool:
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.ClassDef)) and \
                node.name == 'pipe_size':
            return True
        if isinstance(node, ast.Name) and node.id == 'pipe_size' and \
                isinstance(node.ctx, ast.Store):
            return True
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            for alias in node.names:
                bound = alias.asname or alias.name.split('.')[0]
                if bound != 'pipe_size':
                    continue
                if not (isinstance(node, ast.ImportFrom)
                        and node.module in ('kenforma.pipe', 'kenforma')
                        and alias.name == 'pipe_size'):
                    return True
    return False


def _ensure_pipe_size(source: str, tree) -> str:
    from kenforma.ui.sketch_emit import (
        _imported_names, _join, _last_import_line,
    )
    if 'pipe_size' in _imported_names(tree):
        return source
    line = 'from kenforma.pipe import pipe_size'
    after = _last_import_line(tree)
    lines = source.splitlines()
    if after <= 0:
        new = [line, ''] + lines
    else:
        new = lines[:after] + [line] + lines[after:]
    return _join(source, new)


def apply_pipe_run(source: str, spec: PipeRunSpec):
    """``(new_source, call_line)`` or a :class:`Refusal`."""
    from kenforma.ui.hole_emit import _last_part_line
    from kenforma.ui.sketch_emit import (
        _ensure_length_unit, _join, _parse, _part_name,
    )
    tree = _parse(source)
    if isinstance(tree, Refusal):
        return tree
    if _binds_pipe_size_otherwise(tree):
        return Refusal(NAME_SHADOWED)
    unit, text, tree = _ensure_length_unit(source, tree)
    if isinstance(unit, Refusal):
        return unit
    if tree is None or isinstance(tree, Refusal):
        tree = _parse(text)
        if isinstance(tree, Refusal):
            return tree
    text = _ensure_pipe_size(text, tree)
    tree = _parse(text)
    if isinstance(tree, Refusal):
        return tree
    owner = _part_name(tree) or 'part'
    after = _last_part_line(tree, owner)
    lines = text.splitlines()
    # ``_last_part_line`` only walks top-level statements and returns the
    # END line, so the call goes in at column 0 even when that statement
    # wraps onto an indented continuation line.
    call = emit_pipe_run_call(spec, owner, text)
    lines.insert(after, call)
    return _join(text, lines), after + 1


def file_unit(window) -> str:
    return display_length_unit(current_source(window))


def window_part(window):
    return getattr(window, '_last_part', None)


def disabled_reason(window) -> str:
    if window is None:
        return ''
    if window_is_assembly(window):
        return ASSEMBLY_REASON
    if not current_source(window).strip():
        return NO_SOURCE_REASON
    return ''


def command_enabled(window) -> bool:
    return not disabled_reason(window)


@dataclass(frozen=True)
class PipeRunEdit:
    text: str
    call_line: int
    summary: str = SUMMARY


def apply_pipe_run_to_window(window, spec: PipeRunSpec):
    """One ``_replace_feature_source`` write (one undo), then rerun.

    A :class:`PipeRunEdit` on success, else a :class:`Refusal` whose
    text is plain copy.
    """
    reason = disabled_reason(window)
    if reason:
        return Refusal(reason)
    error = name_error(window_part(window), spec.name)
    if error:
        return Refusal(error)
    error = preflight(spec, window_part(window) if spec.name else None)
    if error:
        return Refusal(error)
    before = current_source(window)
    result = apply_pipe_run(before, spec)
    if isinstance(result, Refusal):
        return result
    after, line = result
    from kenforma.ui.rebuild_after_edit import (
        ROLLBACK_EDIT_KEPT, run_after_edit, show_kept_edit,
        try_roll_back_edit,
    )
    prior_dirty = bool(getattr(window, '_dirty', False))
    if not window._replace_feature_source(after, label=SUMMARY):
        return Refusal(UNCHANGED)
    if hasattr(window, '_dirty'):
        window._dirty = True
    update = getattr(window, '_update_title', None)
    if callable(update):
        update()
    outcome = run_after_edit(window)
    if outcome.should_roll_back:
        restored = try_roll_back_edit(
            window, before, after, prior_dirty=prior_dirty, rebuild=True)
        if not restored:
            refused = Refusal(ROLLBACK_EDIT_KEPT, outcome.message)
            show_kept_edit(window, refused)
            return refused
        return Refusal(UNCHANGED, outcome.message)
    go = getattr(getattr(window, '_editor', None), 'go_to_line', None)
    if callable(go):
        go(line)
    return PipeRunEdit(after, line)


def bind_pipe_run(window):
    """Zero-arg palette trigger. Imports the dialog only when fired."""

    def _run():
        from kenforma.ui.product_pipe_run_dialog import (
            open_pipe_run_dialog,
        )
        open_pipe_run_dialog(window)
    return _run
