"""
kenforma.ui.product_sketch_curves
=================================
Ctrl+K Style Spline… / Pierce… — typed forms over the shipped
``Sketch.style_spline`` and ``Sketch.pierce`` (#3625, #3633; no API
change).

Two commands share one backend (as Make Block / Insert Block do).
Style Spline… writes one ``sk.style_spline([...], degree=N, name=...)``
call from a capped table of typed X / Y control points, seeded from the
points picked in the sketch. Pierce… writes one
``sk.constrain(sk.pierce(P, '<edge>'))`` line that pins a named sketch
point to where a model edge crosses this sketch's plane; a picked model
edge seeds it. Both go through the window's one-undo-step sketch write,
after the edited file passes a build-only run.

Qt-free: discovery and ``bind_*`` import no dialog and build no widget.
"""

from __future__ import annotations

import ast
import math
from dataclasses import dataclass

from kenforma.ui._numeric_text import (
    decimal_comma_hint,
    normalize_numeric_text,
    other_unit_hint,
    unit_suffix_hint,
)
from kenforma.ui._source_rewrite import python_magnitude_literal, quantity_text
from kenforma.ui.picking import Refusal
from kenforma.ui.product_extrude_conditions import (
    current_source,
    window_is_assembly,
)
from kenforma.ui.product_sketch_pattern import (
    length_unit,
    overlay_pool,
    si_per_unit,
    spacing_in_unit,
    unit_label,
)
from kenforma.ui.sketch_constraint import (
    OverlayPoint,
    _already_fixed_names,
    _sitting_function,
    is_overlay_origin,
)
from kenforma.ui.sketch_draw import can_author
from kenforma.ui.sketch_emit import (
    SourceEdit,
    _append_to_sketch,
    _ensure_length_unit,
    _parse,
    _part_name,
)


STYLE = 'style'
PIERCE = 'pierce'
KEY_STYLE = 'sketch_style_spline'
KEY_PIERCE = 'sketch_pierce'
TITLE_STYLE = 'Style Spline…'
TITLE_PIERCE = 'Pierce…'
STYLE_KEYWORDS = (
    'style spline',
    'control polygon',
    'bezier curve',
)
PIERCE_KEYWORDS = (
    'pierce',
    'pierce relation',
)
OBJECT_NAME_STYLE = 'KenformaStyleSplineDialog'
OBJECT_NAME_PIERCE = 'KenformaPierceDialog'
OK_TOOLTIP_PIERCE = 'Pin this point where the edge crosses the sketch.'

#: Rows the control-point table shows before it scrolls.
TABLE_ROWS = 5
#: Most control points one form takes (degree 7 with 17 spans).
MAX_POINTS = 24
DEGREES = (3, 5, 7)
DEFAULT_DEGREE = 3
DEFAULT_PREFIX = 'SS'

NO_SKETCH = 'Open a sketch first.'
ASSEMBLY_REFUSAL = 'Style Spline and Pierce work in a part sketch.'
NEED_RUN = 'Run the file first (F5), then pick the edge.'
NO_POINTS = (
    'This sketch has no named points yet. Add a point to the sketch first, '
    'then run Pierce.')
NEED_NAME = 'Type a name for the spline.'
NAME_TAKEN = (
    "This sketch already has a spline named '{name}'. Type another name.")
TOO_FEW = (
    'A degree {degree} style spline needs at least {need} points; this has '
    '{have}.')
NEED_CELL = 'Type {axis} on point {n}.'
BAD_CELL = '{axis} on point {n} must be a number in {unit}.'
SAME_PLACE = (
    'Points {a} and {b} are in the same place. Move one of them or remove '
    'it.')
SAME_PLACE_KERNEL = (
    'Two neighbouring points are in the same place. Move one of them or '
    'remove it.')
TOO_MANY = 'A style spline here takes at most {most} points.'
STALE = (
    'The file changed while {title} was open. Cancel, then run it again.')
NOT_CHANGED = 'The sketch was not changed.'
NOT_BUILT = (
    'The sketch would not build with this {what}, so nothing was written.')
NEED_POINT = 'Pick the sketch point to pin.'
POINT_GONE = (
    'That point is no longer in this sketch. Cancel, then run Pierce again.')
POINT_FIXED = (
    "'{name}' is already fixed, so an edge cannot move it. Remove its fix "
    'first, or choose another point.')
POINT_PIERCED = (
    "'{name}' is already pinned to an edge. Remove that relation first, or "
    'choose another point.')
NEED_EDGE = (
    "Pick a model edge in the viewport, or type its name like "
    "'Box.top.edge_0'.")
NOT_AN_EDGE = (
    "'{text}' is not an edge name. Edge names look like 'Box.top.edge_0'; "
    'pick the edge in the viewport to fill it in.')
EDGE_GONE = (
    "The part has no edge '{edge}'. Pick an edge in the viewport, or run the "
    'file again (F5).')
EDGE_PARALLEL = (
    "'{edge}' runs parallel to this sketch, so it never crosses it. Pick an "
    'edge that goes through the sketch plane.')
EDGE_MISSES = (
    "'{edge}' does not reach this sketch's plane. Pick an edge that crosses "
    'it.')
NO_FRAME = (
    'This sketch is not on a plane Pierce can read. Sit it on XY, XZ, YZ or '
    'a flat face.')
STEP_NOTE = (
    "STEP export refuses a part that has a style spline until Kenforma's "
    'B-spline STEP export lands; the part still builds and shows.')
STEP_SHORT = 'STEP export refuses a part that has a style spline.'
OK_TOOLTIP_STYLE = 'Add this style spline to the sketch. ' + STEP_NOTE
COPIED_NOTE = (
    'Picked points are copied as coordinates: moving them later does not '
    'move this spline.')
#: Floor sample for the Name field (10 characters).
NAME_FLOOR_SAMPLE = 'guide_rail'

STYLE_READBACK = (
    "Adds style spline '{name}': degree {degree} through {count} control "
    '{points}, {spans} {span_word}. The curve follows the control points '
    'and only touches the first and last. OK adds it to the sketch (one '
    'undo step).')
PIERCE_READBACK = (
    "Pins '{name}' to where '{edge}' crosses this sketch, at ({x}, {y}) "
    '{unit}. OK adds the relation (one undo step).')


@dataclass(frozen=True)
class StyleSpec:
    name: str
    degree: int
    points_si: tuple


@dataclass(frozen=True)
class PierceSpec:
    point: str
    edge: str
    uv_si: tuple


# ── gates ────────────────────────────────────────────────────────────────

def _placed(window):
    return getattr(getattr(window, '_viewport', None), 'sketch_plane', None)


def sketch_disabled_reason(window) -> str:
    if window is None or window_is_assembly(window):
        return ASSEMBLY_REFUSAL
    if _placed(window) is None:
        return NO_SKETCH
    return ''


def style_command_enabled(window) -> bool:
    return sketch_disabled_reason(window) == ''


def pierce_disabled_reason(window) -> str:
    reason = sketch_disabled_reason(window)
    if reason:
        return reason
    if getattr(window, '_last_part', None) is None:
        return NEED_RUN
    if not named_points(window):
        return NO_POINTS
    return ''


def pierce_command_enabled(window) -> bool:
    return pierce_disabled_reason(window) == ''


# ── reading the file ─────────────────────────────────────────────────────

def _target(source, placed):
    tree = _parse(source or '')
    if isinstance(tree, Refusal):
        return None, None, None
    part = _part_name(tree)
    if part is None:
        return tree, None, None
    return tree, part, _sitting_function(tree, part, placed)


def _is_sk_method(node, method: str) -> bool:
    return (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and isinstance(node.func.value, ast.Name)
        and node.func.value.id == 'sk'
        and node.func.attr == method)


def style_spline_names(source, placed) -> tuple:
    """Names the kernel already holds: literal ``name=`` plus auto ``SSn``."""
    _tree, _part, target = _target(source, placed)
    if target is None:
        return ()
    literal, unnamed = [], 0
    for node in ast.walk(target):
        if not _is_sk_method(node, 'style_spline'):
            continue
        name = None
        for kw in node.keywords:
            if (kw.arg == 'name' and isinstance(kw.value, ast.Constant)
                    and isinstance(kw.value.value, str)):
                name = kw.value.value
        if name:
            literal.append(name)
        else:
            unnamed += 1
    auto = [f'{DEFAULT_PREFIX}{n}' for n in range(unnamed)]
    return tuple(dict.fromkeys(literal + auto))


def default_style_name(taken) -> str:
    taken = set(taken or ())
    n = 1
    while f'{DEFAULT_PREFIX}{n}' in taken:
        n += 1
    return f'{DEFAULT_PREFIX}{n}'


def pierced_points(source, placed) -> tuple:
    """Point names that already carry ``sk.pierce(<name>, ...)``."""
    _tree, _part, target = _target(source, placed)
    if target is None:
        return ()
    found = []
    for node in ast.walk(target):
        if (_is_sk_method(node, 'pierce') and node.args
                and isinstance(node.args[0], ast.Name)):
            found.append(node.args[0].id)
    return tuple(found)


def fixed_points(source, placed) -> tuple:
    _tree, _part, target = _target(source, placed)
    if target is None:
        return ()
    return tuple(sorted(_already_fixed_names(target)))


# ── selection ────────────────────────────────────────────────────────────

def picked_entities(window) -> tuple:
    viewport = getattr(window, '_viewport', None)
    return tuple(getattr(viewport, 'selected_overlay_lines', ()) or ())


def _bound_names(source, placed):
    """Python names assigned in the sitting sketch function, or None."""
    _tree, _part, target = _target(source, placed)
    if target is None:
        return None
    return {
        node.id for node in ast.walk(target)
        if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store)}


def named_points(window) -> tuple:
    """Named, placed points of the sitting sketch, file order, no origin.

    Only points the file binds to a Python name: ``sk.pierce(P, ...)``
    refers to the point by that name, so ``sk.point(..., name='P')`` on
    its own line cannot be pinned from here.
    """
    bound = _bound_names(current_source(window), _placed(window))
    seen, found = set(), []
    for item in overlay_pool(window):
        if not isinstance(item, OverlayPoint) or is_overlay_origin(item):
            continue
        name = str(getattr(item, 'name', '') or '')
        if not name or name in seen or getattr(item, 'uv', None) is None:
            continue
        if bound is not None and name not in bound:
            continue
        seen.add(name)
        found.append(item)
    return tuple(found)


def seed_points(picked) -> tuple:
    """``(u, v)`` metres of each picked point, in pick order, no repeats."""
    found, seen = [], set()
    for item in picked or ():
        if (not isinstance(item, OverlayPoint) or is_overlay_origin(item)
                or getattr(item, 'uv', None) is None):
            continue
        uv = (float(item.uv[0]), float(item.uv[1]))
        if uv in seen:
            continue
        seen.add(uv)
        found.append(uv)
    return tuple(found)


def seed_point_name(picked, names) -> str:
    """The first picked point that is in the sketch, else the first point."""
    names = tuple(names or ())
    for item in picked or ():
        name = str(getattr(item, 'name', '') or '')
        if isinstance(item, OverlayPoint) and name in names:
            return name
    return names[0] if names else ''


def picked_edges(window) -> tuple:
    """Edge identifiers of the real window selection, pick order."""
    from kenforma.geometry.rounding_select import is_edge_identifier
    from kenforma.ui.sketch_convert import window_convert_selectors
    return tuple(
        ident for ident in window_convert_selectors(window)
        if is_edge_identifier(ident))


# ── parsing ──────────────────────────────────────────────────────────────

def parse_name(text, taken=()) -> tuple:
    name = ('' if text is None else str(text)).strip()
    if not name:
        return None, NEED_NAME
    if name in set(taken or ()):
        return None, NAME_TAKEN.format(name=name)
    return name, ''


def parse_cell(text, unit: str, axis: str, n: int) -> tuple:
    """Metres of one typed X / Y cell, or ``(None, plain reason)``."""
    hint = decimal_comma_hint('' if text is None else str(text))
    if hint is not None:
        return None, hint
    raw = normalize_numeric_text(text).strip()
    if not raw:
        return None, NEED_CELL.format(axis=axis, n=n)
    bad = BAD_CELL.format(axis=axis, n=n, unit=unit_label(unit))
    try:
        value = float(raw)
    except (TypeError, ValueError):
        suffix = unit_suffix_hint(text, unit_label(unit), same_unit_only=True)
        if suffix is None:
            suffix = other_unit_hint(text, axis, unit_label(unit))
        return None, suffix if suffix is not None else bad
    if not math.isfinite(value):
        return None, bad
    return value * si_per_unit(unit), ''


def number_text(value) -> str:
    value = float(value)
    return '0' if value == 0.0 else f'{value:g}'


def _in_unit(si, unit):
    return spacing_in_unit(float(si), unit) if float(si) else 0.0


def cell_text(si, unit) -> str:
    return number_text(_in_unit(si, unit))


# ── style spline: kernel dry run (throwaway sketch, nothing recorded) ────

def _plain_style_error(exc, *, name: str = '') -> str:
    text = str(exc).strip()
    if text.startswith('Execution error:'):
        text = text[len('Execution error:'):].strip()
    if 'coincident consecutive control points' in text:
        return SAME_PLACE_KERNEL
    if 'already exists in sketch' in text:
        return NAME_TAKEN.format(name=name)
    return ''


def dry_style_spline(points_si, degree, name):
    """The kernel's ``SketchStyleSpline`` on a throwaway sketch, or Refusal."""
    from kenforma.sketch import Sketch
    from kenforma.units import meter
    sketch = Sketch(name='style_spline_preview')
    pts = [(float(x) * meter, float(y) * meter) for x, y in points_si]
    try:
        return sketch.style_spline(pts, degree=int(degree), name=name)
    except (ValueError, TypeError) as exc:
        return Refusal(
            _plain_style_error(exc, name=name)
            or NOT_BUILT.format(what='spline'))


def validate_style(rows, degree, name, unit, taken=()):
    """``(spec, plain reason)``. ``rows`` is ``((x_text, y_text), ...)``."""
    name, note = parse_name(name, taken)
    if name is None:
        return None, note
    degree = int(degree)
    if len(rows) > MAX_POINTS:
        return None, TOO_MANY.format(most=MAX_POINTS)
    points = []
    for n, (x_text, y_text) in enumerate(rows, 1):
        x, note = parse_cell(x_text, unit, 'X', n)
        if x is None:
            return None, note
        y, note = parse_cell(y_text, unit, 'Y', n)
        if y is None:
            return None, note
        points.append((x, y))
    if len(points) < degree + 1:
        return None, TOO_FEW.format(
            degree=degree, need=degree + 1, have=len(points))
    for i in range(len(points) - 1):
        a, b = points[i], points[i + 1]
        if math.hypot(b[0] - a[0], b[1] - a[1]) <= 1e-12:
            return None, SAME_PLACE.format(a=i + 1, b=i + 2)
    spec = StyleSpec(name, degree, tuple(points))
    made = dry_style_spline(spec.points_si, degree, name)
    if isinstance(made, Refusal):
        return None, str(made)
    return spec, ''


def preview_chains(spec) -> tuple:
    """Dashed ghost: the curve, then its control polygon (metres, uv)."""
    if spec is None:
        return ()
    made = dry_style_spline(spec.points_si, spec.degree, spec.name)
    if isinstance(made, Refusal):
        return ()
    curve = tuple((float(x), float(y)) for x, y in made.to_polyline())
    return (curve, tuple(spec.points_si))


def wrap_note_name(name: str) -> str:
    """Zero-width breaks so a long identifier wraps in the note."""
    name = str(name or '')
    if len(name) < 16:
        return name
    return '\u200b'.join(name)


def style_readback(spec, *, picked=False) -> str:
    count = len(spec.points_si)
    spans = count - spec.degree
    text = STYLE_READBACK.format(
        name=wrap_note_name(spec.name), degree=spec.degree, count=count,
        points='point' if count == 1 else 'points', spans=spans,
        span_word='span' if spans == 1 else 'spans')
    if picked:
        text += ' ' + COPIED_NOTE
    return text


# ── pierce: kernel dry run (resolve + intersect, nothing recorded) ───────

def plane_frame(placed):
    from kenforma.geometry.sketch_frame import sketch_plane_frame
    from kenforma.ui.sketch_convert import _frame_of
    from kenforma.ui.sketch_draw import plane_name, plane_offset_si
    frame = _frame_of(placed)
    if frame is not None:
        return frame
    name = plane_name(placed)
    if not name:
        return None
    return sketch_plane_frame(name, plane_offset_si(placed))


def dry_pierce(part, placed, edge, near_si=(0.0, 0.0)):
    """``(u, v)`` metres where ``edge`` crosses the sketch, or a Refusal."""
    from kenforma.geometry.model_curve import (
        PierceError, pierce_target_uv, resolve_model_curve)
    frame = plane_frame(placed)
    if frame is None:
        return Refusal(NO_FRAME)
    try:
        curve, _ident = resolve_model_curve(edge, part=part)
    except PierceError:
        return Refusal(EDGE_GONE.format(edge=edge))
    except Exception:  # noqa: BLE001 - no solid, no OCC, unknown edge
        return Refusal(EDGE_GONE.format(edge=edge))
    try:
        u, v = pierce_target_uv(
            curve, frame, near=(float(near_si[0]), float(near_si[1])))
    except PierceError as exc:
        text = {'parallel': EDGE_PARALLEL, 'no_cross': EDGE_MISSES}.get(
            getattr(exc, 'code', ''), EDGE_GONE)
        return Refusal(text.format(edge=edge))
    return float(u), float(v)


def validate_pierce(window, point, edge, source=None):
    """``(spec, plain reason)`` for one point and one typed / picked edge."""
    from kenforma.geometry.rounding_select import is_edge_identifier
    source = current_source(window) if source is None else source
    placed = _placed(window)
    points = {str(getattr(p, 'name', '')): p for p in named_points(window)}
    if not point:
        return None, NEED_POINT
    if point not in points:
        return None, POINT_GONE
    if point in fixed_points(source, placed):
        return None, POINT_FIXED.format(name=point)
    if point in pierced_points(source, placed):
        return None, POINT_PIERCED.format(name=point)
    edge = ('' if edge is None else str(edge)).strip()
    if not edge:
        return None, NEED_EDGE
    if not is_edge_identifier(edge):
        return None, NOT_AN_EDGE.format(text=edge)
    near = tuple(points[point].uv)
    hit = dry_pierce(getattr(window, '_last_part', None), placed, edge, near)
    if isinstance(hit, Refusal):
        return None, str(hit)
    return PierceSpec(point, edge, hit), ''


def pierce_readback(spec, unit) -> str:
    return PIERCE_READBACK.format(
        name=spec.point, edge=spec.edge,
        x=number_text(_in_unit(spec.uv_si[0], unit)),
        y=number_text(_in_unit(spec.uv_si[1], unit)),
        unit=unit_label(unit))


def refusal_strings() -> tuple:
    return (
        NO_SKETCH, ASSEMBLY_REFUSAL, NEED_RUN, NO_POINTS, NEED_NAME,
        NAME_TAKEN.format(name='A long spline name for the outline'),
        TOO_FEW.format(degree=7, need=8, have=3),
        NEED_CELL.format(axis='X', n=12),
        BAD_CELL.format(axis='Y', n=12, unit='mm'),
        SAME_PLACE.format(a=11, b=12), SAME_PLACE_KERNEL, TOO_MANY.format(most=MAX_POINTS),
        STALE.format(title=TITLE_STYLE.rstrip('…')),
        STALE.format(title=TITLE_PIERCE.rstrip('…')),
        NOT_CHANGED, NOT_BUILT.format(what='spline'),
        NOT_BUILT.format(what='relation'), NEED_POINT, POINT_GONE,
        POINT_FIXED.format(name='P12'), POINT_PIERCED.format(name='P12'),
        NEED_EDGE, NOT_AN_EDGE.format(text='Box.top'),
        EDGE_GONE.format(edge='Bracket.outer_wall.edge_12'),
        EDGE_PARALLEL.format(edge='Bracket.outer_wall.edge_12'),
        EDGE_MISSES.format(edge='Bracket.outer_wall.edge_12'), NO_FRAME,
        style_readback(StyleSpec('SS12', 7, tuple(
            (float(i), float(i * i)) for i in range(12))), picked=True),
        pierce_readback(PierceSpec('P12', 'Bracket.outer_wall.edge_12',
                                   (0.12545, -0.04025)), 'mm'),
    )


# ── writes ───────────────────────────────────────────────────────────────

def _qty(value, unit: str, source: str) -> str:
    fragment = quantity_text(value, unit, source=source)
    if isinstance(fragment, Refusal):
        return f'{python_magnitude_literal(value)} * {unit}'
    return fragment


def emit_style_spline(source, placed, spec):
    if not can_author(placed):
        return Refusal(NO_SKETCH)
    tree, part, target = _target(source, placed)
    if target is None:
        return Refusal(NO_SKETCH)
    if spec.name in set(style_spline_names(source, placed)):
        return Refusal(NAME_TAKEN.format(name=spec.name))
    unit, text, tree = _ensure_length_unit(source, tree)
    target = _sitting_function(tree, part, placed)
    if target is None:
        return Refusal(NO_SKETCH)
    lines = ['sk.style_spline([']
    for x, y in spec.points_si:
        lines.append(
            f'    ({_qty(_in_unit(x, unit), unit, text)}, '
            f'{_qty(_in_unit(y, unit), unit, text)}),')
    lines.append(f'], degree={int(spec.degree)}, name={spec.name!r})')
    text, call_line = _append_to_sketch(text, target, lines)
    return SourceEdit(
        text=text, call_line=call_line - len(lines) + 1,
        summary=f"Added style spline '{spec.name}'.", base=source)


def emit_pierce(source, placed, spec):
    if not can_author(placed):
        return Refusal(NO_SKETCH)
    tree, part, target = _target(source, placed)
    if target is None:
        return Refusal(NO_SKETCH)
    call = f'sk.constrain(sk.pierce({spec.point}, {spec.edge!r}))'
    text, call_line = _append_to_sketch(source, target, [call])
    return SourceEdit(
        text=text, call_line=call_line,
        summary=f"Pinned '{spec.point}' to '{spec.edge}'.", base=source)


def _plain_build_error(error: str, *, what: str, edge: str = '') -> str:
    text = str(error or '')
    if 'cannot be resolved' in text:
        return EDGE_GONE.format(edge=edge)
    if 'parallel to the sketch plane' in text:
        return EDGE_PARALLEL.format(edge=edge)
    if 'does not cross the sketch plane' in text:
        return EDGE_MISSES.format(edge=edge)
    return NOT_BUILT.format(what=what)


def preflight(window, edit, *, what: str, edge: str = '') -> str:
    """Build-only run of the edited file. '' when it builds."""
    from kenforma.ui.product_symmetric_mate import (
        _file_path_of, _first_error, _verify_edited_source)
    try:
        result = _verify_edited_source(
            edit.text, file_path=_file_path_of(window), use_cache=True)
    except Exception as exc:  # noqa: BLE001 - shown as a plain refusal
        return _plain_build_error(str(exc), what=what, edge=edge)
    if result is not None and getattr(result, 'success', False):
        return ''
    return _plain_build_error(_first_error(result), what=what, edge=edge)


def _write(window, edit, base, title, *, what, edge=''):
    reason = sketch_disabled_reason(window)
    if reason:
        return Refusal(reason)
    source = current_source(window)
    if base is not None and source != base:
        return Refusal(STALE.format(title=title.rstrip('…')))
    if isinstance(edit, Refusal):
        return edit
    refused = preflight(window, edit, what=what, edge=edge)
    if refused:
        return Refusal(refused)
    prior_dirty = bool(getattr(window, '_dirty', False))
    window._apply_text_source_edit(edit)
    after = current_source(window)
    if after != edit.text:
        if after != source:
            from kenforma.ui.rebuild_after_edit import try_roll_back_edit
            try_roll_back_edit(
                window, source, after, prior_dirty=prior_dirty, rebuild=True)
        return Refusal(NOT_CHANGED)
    return edit


def apply_style_to_window(window, spec, *, base=None):
    source = current_source(window)
    edit = None
    if not sketch_disabled_reason(window):
        edit = emit_style_spline(source, _placed(window), spec)
    return _write(window, edit, base, TITLE_STYLE, what='spline')


def apply_pierce_to_window(window, spec, *, base=None):
    source = current_source(window)
    edit = None
    if not sketch_disabled_reason(window):
        edit = emit_pierce(source, _placed(window), spec)
    return _write(window, edit, base, TITLE_PIERCE, what='relation',
                  edge=spec.edge)


def bind_style(window):
    def _run():
        from kenforma.ui.product_sketch_curves_dialog import (
            open_style_spline)
        open_style_spline(window)
    return _run


def bind_pierce(window):
    def _run():
        from kenforma.ui.product_sketch_curves_dialog import open_pierce
        open_pierce(window)
    return _run


__all__ = [
    'ASSEMBLY_REFUSAL', 'KEY_PIERCE', 'KEY_STYLE', 'MAX_POINTS',
    'NAME_FLOOR_SAMPLE', 'NO_POINTS',
    'NO_SKETCH', 'NEED_RUN', 'PIERCE_KEYWORDS', 'PierceSpec',
    'STEP_NOTE', 'STEP_SHORT', 'STYLE_KEYWORDS', 'StyleSpec', 'TABLE_ROWS',
    'TITLE_PIERCE',
    'TITLE_STYLE', 'apply_pierce_to_window', 'apply_style_to_window',
    'bind_pierce', 'bind_style', 'dry_pierce', 'dry_style_spline',
    'emit_pierce', 'emit_style_spline', 'length_unit', 'named_points',
    'overlay_pool', 'pierce_command_enabled', 'pierce_disabled_reason',
    'picked_edges', 'picked_entities', 'refusal_strings', 'seed_points',
    'sketch_disabled_reason', 'style_command_enabled', 'validate_pierce',
    'validate_style', 'wrap_note_name',
]
