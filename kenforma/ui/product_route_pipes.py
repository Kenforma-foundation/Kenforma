"""
kenforma.ui.product_route_pipes
===============================
Ctrl+K Route Pipes… (parts): route a table of pipe lines around the
part with :func:`kenforma.routing.router.route_lines` and write one
frozen ``part.pipe_run(...)`` line per routed line, in one undo step.

Every line shares one pipe size, schedule, elbow and bend radius. Each
row is a start point and direction, then an end point and direction,
typed in the file's length unit. The only obstacle is the part's solid
bounding box (``part.bbox_si()``); a port inside that box grown by
half the pipe OD is refused. The lines also clear each other.
The router is asked for a 5 mm wall-to-wall gap first and, only when
that finds no route, for a zero gap (the pipes may touch); the note
says which. The written points are frozen numbers, not a live route
(Andrew, 2026-11-30 12:40 CT "Recs": output stays frozen pipe_run
points). Assemblies are not covered here.
"""

from __future__ import annotations

import copy
import re
import warnings
from dataclasses import dataclass
from typing import Optional

from kenforma.ui.picking import Refusal
from kenforma.ui.product_extrude_conditions import (
    current_source,
    window_is_assembly,
)
from kenforma.ui.product_pipe_run import (
    AUTO_PREFIX,
    AUTO_ROUTE_WALL_GAP_SI,
    PipeRunSpec,
    _od_radius_si,
    _solid_box_si,
    apply_pipe_run,
    auto_route_seed,
    file_unit,
    parse_bend,
    parse_number,
    plain_copy,
    route_text,
    si_per_unit,
    unit_label,
    window_part,
    _kernel_args,
)

KEY_ROUTE_PIPES = 'route_pipes'
TITLE_ROUTE_PIPES = 'Route Pipes\u2026'
KEYWORDS_ROUTE_PIPES = (
    'route pipes', 'route lines', 'pipe routing', 'auto route pipes',
    'several pipes', 'piping',
)
SUMMARY = 'Route pipes'
# The same wall gap as Pipe Run's Auto-route (l39_641, #4642).
GAP_MM = AUTO_ROUTE_WALL_GAP_SI * 1e3
DIRECTIONS = ('+X', '-X', '+Y', '-Y', '+Z', '-Z')
_DIR_VECTOR = {
    '+X': (1.0, 0.0, 0.0), '-X': (-1.0, 0.0, 0.0),
    '+Y': (0.0, 1.0, 0.0), '-Y': (0.0, -1.0, 0.0),
    '+Z': (0.0, 0.0, 1.0), '-Z': (0.0, 0.0, -1.0),
}

ASSEMBLY_REASON = (
    'Route Pipes adds pipe runs to a part. This file is an assembly; '
    'open the part file to route pipes.')
NO_SOURCE_REASON = 'Open a part file to route pipes.'
UNCHANGED = 'The file was not changed.'
DIR_TOOLTIP = (
    'The direction the pipe leaves each port along: +X, -X, +Y, -Y, '
    '+Z or -Z.')
POINT_INVALID = (
    'Line {row} {end} must be three numbers in {unit}: x, y, z.')
DIR_INVALID = (
    'Line {row} {end} direction must be +X, -X, +Y, -Y, +Z or -Z.')
NO_LINES = 'Add a line to route.'
ROUTE_TOO_CLOSE = (
    "Line {row}: the {end} point is within the pipe's radius "
    "({radius} {unit}) of the part's box. " + UNCHANGED)
ROUTE_NO_ROUTE = (
    'Route Pipes found no route for line {row} around the part and the '
    'other lines. Move its ends farther from the part, or change a '
    'port direction. ' + UNCHANGED)
ROUTE_PORTS_CLASH = (
    'Line {row} starts or ends on the port of line {other}. Move the '
    'ports apart. ' + UNCHANGED)
ROUTE_UNBUILDABLE = (
    'Route Pipes found a route for line {row} that the pipe run cannot '
    'build: {why} ' + UNCHANGED)
READY = (
    'OK routes {n} around the part and the other lines, then adds one '
    'pipe run per line (one undo step).')
ROUTED = 'Routed {n} with a {gap} {unit} gap between pipe walls.'
ROUTED_TOUCHING = (
    'Routed {n}. There was no room for a {gap} {unit} gap, so some '
    'pipes may touch each other or the part\'s box.')

_LINE_PREFIX = re.compile(r'^route_lines:\s*line\s+(\d+):\s*')
_CLASH = re.compile(r"within line (\d+)'s port stub")


def lines_text(n: int) -> str:
    return '1 line' if int(n) == 1 else f'{int(n)} lines'


@dataclass(frozen=True)
class RoutePipesSpec:
    lines: tuple             # ((start xyz, start dir, end xyz, end dir), ...)
    nps: float
    schedule: object
    elbow: str = 'LR'
    bend_radius: Optional[float] = None   # in ``unit``; None = elbow
    prefix: str = ''         # '' = the kernel's own PipeRun<n>
    unit: str = 'mm'


@dataclass(frozen=True)
class RoutePipesEdit:
    source: str
    line: int
    note: str
    summary: str = SUMMARY


def parse_point_text(text):
    """``(x, y, z)`` floats from 'x, y, z' (commas or spaces), or None."""
    parts = [p for p in re.split(r'[,\s;]+', str(text or '').strip()) if p]
    if len(parts) != 3:
        return None
    values = []
    for part in parts:
        value = parse_number(part)
        if value is None:
            return None
        values.append(value)
    return tuple(values)


def parse_direction(text):
    """'+X' style key from '+x', 'x', '-Z', ...; None when not an axis."""
    raw = str(text or '').strip().upper().replace(' ', '')
    if raw in ('X', 'Y', 'Z'):
        raw = '+' + raw
    return raw if raw in _DIR_VECTOR else None


def parse_lines(rows, unit: str):
    """``(lines, error)``; each line is (start, start dir, end, end dir)."""
    label = unit_label(unit)
    out = []
    for r, row in enumerate(rows):
        cells = tuple(row) + ('',) * (4 - len(tuple(row)))
        start = parse_point_text(cells[0])
        if start is None:
            return (), POINT_INVALID.format(row=r + 1, end='start',
                                            unit=label)
        s_dir = parse_direction(cells[1])
        if s_dir is None:
            return (), DIR_INVALID.format(row=r + 1, end='start')
        end = parse_point_text(cells[2])
        if end is None:
            return (), POINT_INVALID.format(row=r + 1, end='end', unit=label)
        e_dir = parse_direction(cells[3])
        if e_dir is None:
            return (), DIR_INVALID.format(row=r + 1, end='end')
        out.append((start, s_dir, end, e_dir))
    return tuple(out), ''


def validate(rows, nps, schedule, elbow, bend_text, prefix_text, unit):
    """``(spec, error)``; parse-only, so it is cheap on every edit.

    Routing (and the kernel preflight of every routed run) happens on
    OK, in :func:`route`.
    """
    lines, error = parse_lines(rows, unit)
    if error:
        return None, error
    if not lines:
        return None, NO_LINES
    bend, error = parse_bend(bend_text, unit)
    if error:
        return None, error
    try:
        _od_radius_si(nps, schedule, elbow, bend, si_per_unit(unit))
    except Exception as exc:  # noqa: BLE001 - refusal is copy
        return None, plain_copy(exc)
    # The kernel's own size / schedule / bend-radius refusals, live, on
    # one straight probe run (routing waits for OK).
    probe = PipeRunSpec(((0.0, 0.0, 0.0), (1.0, 0.0, 0.0)), float(nps),
                        schedule, elbow, bend, '', unit or 'mm')
    error = preflight_runs((probe,), None)
    if error:
        return None, error[1]
    return RoutePipesSpec(lines, float(nps), schedule, elbow, bend,
                          str(prefix_text or '').strip(), unit or 'mm'), ''


def ready_note(spec: RoutePipesSpec) -> str:
    return READY.format(n=lines_text(len(spec.lines)))


def run_names(spec: RoutePipesSpec) -> tuple:
    if not spec.prefix:
        return (None,) * len(spec.lines)
    return tuple(f'{spec.prefix}{i + 1}' for i in range(len(spec.lines)))


def _line_index(message: str):
    match = _LINE_PREFIX.match(message)
    return (int(match.group(1)), message[match.end():]) if match else \
        (None, message)


def _route_error_copy(err) -> str:
    message = str(err).strip()
    index, rest = _line_index(message)
    row = (index + 1) if index is not None else 1
    code = getattr(err, 'code', '')
    clash = _CLASH.search(rest)
    if code == 'point' and clash:
        return ROUTE_PORTS_CLASH.format(row=row,
                                        other=int(clash.group(1)) + 1)
    # Every other router code needs a value the form already checks
    # (axis, positive radius / OD, finite point), so it reads as no route.
    return ROUTE_NO_ROUTE.format(row=row)


def route(spec: RoutePipesSpec, part=None):
    """``(run specs, note, '')`` or ``((), '', why)``. Pure: no writes.

    The ports must sit outside the part's solid box grown by half the
    pipe OD. ``route_lines`` runs with a 5 mm gap, then with no gap
    only when that finds no route. Each routed line becomes a
    :class:`PipeRunSpec` whose points are frozen numbers in the file
    unit.
    """
    from kenforma.routing.router import LineSpec, route_lines
    from kenforma.routing.weldment import RouteError
    scale = si_per_unit(spec.unit)
    od_si, radius_si = _od_radius_si(spec.nps, spec.schedule, spec.elbow,
                                     spec.bend_radius, scale)
    box = _solid_box_si(part) if part is not None else None
    if box is not None:
        half = 0.5 * od_si
        radius_text = route_text(half / scale)
        unit = unit_label(spec.unit)
        lo, hi = box
        for r, (start, _sd, end, _ed) in enumerate(spec.lines):
            for which, point in (('start', start), ('end', end)):
                point_si = tuple(v * scale for v in point)
                if all(l - half <= v <= h + half
                       for l, v, h in zip(lo, point_si, hi)):
                    return (), '', ROUTE_TOO_CLOSE.format(
                        row=r + 1, end=which, radius=radius_text,
                        unit=unit)
    lines = [LineSpec(tuple(v * scale for v in start), _DIR_VECTOR[s_dir],
                      tuple(v * scale for v in end), _DIR_VECTOR[e_dir],
                      radius_si, od_si)
             for start, s_dir, end, e_dir in spec.lines]
    obstacles = (box,) if box is not None else ()
    gap_si = AUTO_ROUTE_WALL_GAP_SI
    touching = False
    try:
        routed = route_lines(lines, obstacles_si=obstacles, gap_si=gap_si)
    except RouteError as err:
        if getattr(err, 'code', '') not in ('no_route', 'search_limit'):
            return (), '', _route_error_copy(err)
        try:
            routed = route_lines(lines, obstacles_si=obstacles, gap_si=0.0)
        except RouteError as err2:
            return (), '', _route_error_copy(err2)
        touching = True
    names = run_names(spec)
    runs = []
    for r, result in enumerate(routed):
        points = tuple(tuple(float(route_text(v / scale)) for v in p)
                       for p in result.points_si)
        runs.append(PipeRunSpec(points, spec.nps, spec.schedule, spec.elbow,
                                spec.bend_radius, names[r] or '', spec.unit))
    error = preflight_runs(runs, part if spec.prefix else None)
    if error:
        row, why = error
        return (), '', ROUTE_UNBUILDABLE.format(row=row, why=why)
    gap = f'{GAP_MM / (scale * 1e3):g}'
    template = ROUTED_TOUCHING if touching else ROUTED
    note = template.format(n=lines_text(len(runs)), gap=gap,
                           unit=unit_label(spec.unit))
    return tuple(runs), note, ''


def preflight_runs(runs, part=None):
    """None when every run builds, one after another, on a copy of
    ``part``; else ``(1-based line, plain kernel copy)``."""
    scratch = None
    if part is not None:
        try:
            scratch = copy.deepcopy(part)
        except Exception:
            scratch = None
    if scratch is None:
        from kenforma.part import Part
        scratch = Part(name='RoutePipesCheck')
    for r, run in enumerate(runs):
        try:
            pts, pipe, bend = _kernel_args(run)
            with warnings.catch_warnings():
                warnings.simplefilter('ignore')
                scratch.pipe_run(pts, pipe, elbow=run.elbow,
                                 bend_radius=bend, name=run.name or None)
        except Exception as exc:  # noqa: BLE001 - every refusal is copy
            return r + 1, plain_copy(exc)
    return None


def apply_route_pipes(source: str, runs):
    """``(new_source, first call line)`` or a :class:`Refusal`.

    Each run is inserted after the last part statement, so the lines
    land in table order.
    """
    text = source
    first = None
    for run in runs:
        result = apply_pipe_run(text, run)
        if isinstance(result, Refusal):
            return result
        text, line = result
        if first is None:
            first = line
    return text, first or 1


def seed_line(part, nps, schedule, elbow, bend_text, unit):
    """One default row: ports either side of the solid box, or a plain
    300-unit run along X when the part has no solid."""
    seed = auto_route_seed(part, nps, schedule, elbow, bend_text, unit)
    if seed is None:
        seed = ((0.0, 0.0, 0.0), (300.0, 0.0, 0.0))
    start, end = seed
    return (point_text(start), '+X', point_text(end), '-X')


def point_text(point) -> str:
    return ', '.join(route_text(v) for v in point)


def next_line(rows, nps, schedule, elbow, bend_text, unit):
    """A new row: the last row moved along +Y by four pipe ODs plus
    two bend radii, so its ports clear the line above."""
    if not rows:
        return None
    last = tuple(rows[-1]) + ('',) * (4 - len(tuple(rows[-1])))
    start = parse_point_text(last[0])
    end = parse_point_text(last[2])
    if start is None or end is None:
        return (last[0], last[1], last[2], last[3])
    scale = si_per_unit(unit)
    bend, error = parse_bend(bend_text, unit)
    try:
        od_si, radius_si = _od_radius_si(nps, schedule, elbow,
                                         None if error else bend, scale)
        step = (4.0 * od_si + 2.0 * radius_si) / scale
    except Exception:
        step = 0.1 / scale
    moved = lambda p: (p[0], p[1] + step, p[2])  # noqa: E731
    return (point_text(moved(start)), last[1], point_text(moved(end)),
            last[3])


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


def apply_route_pipes_to_window(window, spec: RoutePipesSpec):
    """Route, preflight, then one ``_replace_feature_source`` write.

    A :class:`RoutePipesEdit` on success, else a :class:`Refusal`
    whose text is plain copy; a refusal writes nothing.
    """
    reason = disabled_reason(window)
    if reason:
        return Refusal(reason)
    runs, note, error = route(spec, window_part(window))
    if error:
        return Refusal(error)
    before = current_source(window)
    result = apply_route_pipes(before, runs)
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
    show = getattr(getattr(window, '_statusbar', None), 'show_message', None)
    if callable(show):
        show(note)
    return RoutePipesEdit(after, line, note)


def bind_route_pipes(window):
    """Zero-arg palette trigger. Imports the dialog only when fired."""

    def _run():
        from kenforma.ui.product_route_pipes_dialog import (
            open_route_pipes_dialog,
        )
        open_route_pipes_dialog(window)
    return _run


__all__ = [
    'AUTO_PREFIX', 'KEY_ROUTE_PIPES', 'TITLE_ROUTE_PIPES',
    'RoutePipesSpec', 'apply_route_pipes_to_window', 'bind_route_pipes',
    'file_unit', 'route', 'validate',
]
