"""
kenforma.ui.product_conic
=========================
Ctrl+K Conic… / Parabola… — typed forms over the shipped
``Sketch.conic`` / ``Sketch.parabola`` API (no API change).

Two commands share one backend (UXC ruling on l39_280, applied to
l39_281): no mode toggle. Points come from the live sketch selection in
real pick order; a picked point bound as ``NAME = sk.point(...)`` (or
the origin) is written by reference, every other point is written as a
new ``sk.point``. Parabola ends are signed distances from the axis, so
they sit on the curve by construction. OK writes once, through the
window's one-undo-step sketch write.

Qt-free: discovery and ``bind_*`` import no dialog and build no widget.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from kenforma.ui._numeric_text import decimal_comma_hint, normalize_numeric_text
from kenforma.ui._source_rewrite import display_length_unit
from kenforma.ui.picking import Refusal
from kenforma.ui.product_extrude_conditions import current_source, window_is_assembly
from kenforma.ui.sketch_emit import (  # noqa: F401 - re-exported copy
    CONIC_COLLINEAR,
    CONIC_RHO,
    CONIC_RHO_MAX,
    CONIC_RHO_MIN,
    CONIC_SAME_ENDS,
    PARABOLA_SAME_ENDS,
    PARABOLA_SAME_FOCUS,
    apply_conic,
    apply_parabola,
    parabola_end_points,
    picked_point_reference,
    refuse_conic,
    refuse_parabola,
)

KEY_CONIC = 'sketch_conic'
TITLE_CONIC = 'Conic…'
KEY_PARABOLA = 'sketch_parabola'
TITLE_PARABOLA = 'Parabola…'
CONIC_KEYWORDS = ('conic', 'rho', 'shoulder curve', 'sketch conic')
PARABOLA_KEYWORDS = ('parabola', 'parabolic', 'focus', 'sketch parabola')
OBJECT_NAME_CONIC = 'KenformaConicDialog'
OBJECT_NAME_PARABOLA = 'KenformaParabolaDialog'
OK_TOOLTIP_CONIC = 'Add the conic to the open sketch.'
OK_TOOLTIP_PARABOLA = 'Add the parabola to the open sketch.'

NO_SKETCH = 'Open a sketch first.'
ASSEMBLY_REFUSAL = 'Conic and Parabola draw in a part sketch.'
NOT_CHANGED = 'The sketch was not changed.'
NEED_NUMBER = 'Enter a number for {field}.'
EXTRA_PICKS_CONIC = 'Only the first three picked points are used.'
EXTRA_PICKS_PARABOLA = (
    'Parabola ends are set by distance; extra picked points are not used.')
PARABOLA_SIGN_HINT = (
    'Positive distances are to the left, looking from the vertex toward '
    'the focus.')
# UXC copy (#4301 r1): the picked-point button says what it does.
_UNLINK_TIP = 'Unlink from {name} and keep its coordinates as typed values'

RHO_DEFAULT = 0.5
RHO_STEP = 0.05
RHO_DECIMALS = 2
RHO_TOOLTIP = (
    'How full the shoulder is: low hugs the straight line from start to '
    'end, high hugs the apex.')
RHO_ELLIPTICAL = 'Elliptical'
RHO_PARABOLIC = 'Parabolic'
RHO_HYPERBOLIC = 'Hyperbolic'

#: Default span when nothing is picked, in display units.
_DEFAULT_SPAN = {
    'um': 20000.0, 'mm': 20.0, 'cm': 2.0, 'm': 0.02, 'meter': 0.02,
    'inch': 1.0, 'in': 1.0}
#: ``display_length_unit`` names a metre file ``'meter'`` (``import meter``
#: and ``meter as m``); without that key it fell back to millimetres.
_SI_PER_UNIT = {
    'um': 1e-6, 'mm': 0.001, 'cm': 0.01, 'm': 1.0, 'meter': 1.0,
    'inch': 0.0254, 'in': 0.0254}


@dataclass(frozen=True)
class SeedPoint:
    """One picked sketch point: display name, SI uv, and source ref."""

    name: str
    uv: tuple
    ref: str = ''


def need_number(field: str) -> str:
    return NEED_NUMBER.format(field=field)


def rho_type(rho: float) -> str:
    value = float(rho)
    if abs(value - 0.5) < 1e-9:
        return RHO_PARABOLIC
    return RHO_ELLIPTICAL if value < 0.5 else RHO_HYPERBOLIC


def length_unit(window) -> str:
    return display_length_unit(current_source(window))


def unit_label(unit: str) -> str:
    if unit == 'um':
        return '\u00b5m'
    if unit == 'meter':
        return 'm'
    return 'in' if unit in ('inch', 'in') else (unit or 'mm')


def si_per_unit(unit: str) -> float:
    return _SI_PER_UNIT.get(unit or 'mm', 0.001)


def default_span(unit: str) -> float:
    return _DEFAULT_SPAN.get(unit or 'mm', 20.0)


def format_length(si: float, unit: str) -> str:
    value = float(si) / si_per_unit(unit)
    text = f'{value:.6f}'.rstrip('0').rstrip('.')
    return '0' if text in ('', '-0') else text


def parse_length(text, field: str, unit: str) -> 'tuple[float | None, str]':
    """SI metres, or ``(None, note)`` naming the field."""
    raw = normalize_numeric_text(text)
    hint = decimal_comma_hint('' if text is None else str(text))
    if hint is not None:
        return None, hint
    try:
        value = float(raw)
    except (TypeError, ValueError):
        return None, need_number(field)
    if not math.isfinite(value):
        return None, need_number(field)
    return value * si_per_unit(unit), ''


def sketch_disabled_reason(window) -> str:
    if window is None or window_is_assembly(window):
        return ASSEMBLY_REFUSAL
    viewport = getattr(window, '_viewport', None)
    if getattr(viewport, 'sketch_plane', None) is None:
        return NO_SKETCH
    return ''


def sketch_command_enabled(window) -> bool:
    return sketch_disabled_reason(window) == ''


def seed_points(window) -> tuple:
    """Picked sketch points in real pick order (``selected_overlay_lines``)."""
    from kenforma.ui.sketch_constraint import OverlayPoint
    viewport = getattr(window, '_viewport', None)
    picked = tuple(getattr(viewport, 'selected_overlay_lines', ()) or ())
    placed = getattr(viewport, 'sketch_plane', None)
    source = current_source(window)
    out = []
    for entity in picked:
        if not isinstance(entity, OverlayPoint):
            continue
        uv = tuple(float(v) for v in entity.uv)
        name = str(entity.write_name or '')
        ref = picked_point_reference(source, placed, name) if name else ''
        out.append(SeedPoint(name or 'point', uv, name if ref else ''))
    return tuple(out)


def _span(a, b) -> float:
    return math.hypot(b[0] - a[0], b[1] - a[1])


def conic_defaults(seeds, unit: str) -> tuple:
    """``(start, end, apex, extra)``: seeds or uv, never a refusal state.

    The apex sits perpendicular off the start/end midpoint at half the
    start-to-end distance. A second pick on top of the first is not
    used as the end.
    """
    seeds = tuple(seeds)
    span = default_span(unit) * si_per_unit(unit)
    start = seeds[0] if seeds else (0.0, 0.0)
    s_uv = start.uv if isinstance(start, SeedPoint) else start
    rest = [p for p in seeds[1:] if _span(p.uv, s_uv) >= 1e-6]
    end = rest[0] if rest else (s_uv[0] + span, s_uv[1])
    e_uv = end.uv if isinstance(end, SeedPoint) else end
    mid = ((s_uv[0] + e_uv[0]) / 2.0, (s_uv[1] + e_uv[1]) / 2.0)
    dx, dy = e_uv[0] - s_uv[0], e_uv[1] - s_uv[1]
    derived = (mid[0] - dy / 2.0, mid[1] + dx / 2.0)
    apex = derived
    if len(rest) > 1 and refuse_conic(s_uv, e_uv, rest[1].uv, RHO_DEFAULT) is None:
        apex = rest[1]
    used = 1 + min(len(rest), 2)
    return start, end, apex, len(seeds) > used


def parabola_defaults(seeds, unit: str) -> tuple:
    """``(focus, vertex, start_u, end_u, extra)`` in SI; ends ±span/2."""
    seeds = tuple(seeds)
    span = default_span(unit) * si_per_unit(unit)
    focus = seeds[0] if seeds else (0.0, span / 4.0)
    f_uv = focus.uv if isinstance(focus, SeedPoint) else focus
    rest = [p for p in seeds[1:] if _span(p.uv, f_uv) >= 1e-6]
    vertex = rest[0] if rest else (f_uv[0], f_uv[1] - span / 4.0)
    return focus, vertex, -span / 2.0, span / 2.0, len(seeds) > 1 + min(len(rest), 1)


_GHOST_SPAN_PX = 4096.0


def _ghost_polyline(eval_at, corners) -> tuple:
    """Adaptive ghost polyline, the #4294 sampler the written curve uses.

    Built at the scale where the box around ``corners`` (which holds
    the curve) spans 4096 px, so the chord error stays <= 0.25 px at
    any zoom that shows the whole curve up to that size.
    """
    from kenforma.ui.sketch_overlay import _adaptive_uv_polyline
    xs = [float(p[0]) for p in corners]
    ys = [float(p[1]) for p in corners]
    span = math.hypot(max(xs) - min(xs), max(ys) - min(ys))
    scale = _GHOST_SPAN_PX / span if span > 0.0 else 0.0
    return tuple(_adaptive_uv_polyline(eval_at, scale))


def conic_preview(start_uv, end_uv, apex_uv, rho) -> tuple:
    from kenforma.sketch._conic import conic_eval
    if refuse_conic(start_uv, end_uv, apex_uv, rho) is not None:
        return ()
    rho = float(rho)

    def eval_at(t):
        return conic_eval(start_uv, apex_uv, end_uv, rho, t)

    return (_ghost_polyline(eval_at, (start_uv, apex_uv, end_uv)),)


def parabola_preview(focus_uv, vertex_uv, start_u, end_u) -> tuple:
    from kenforma.sketch._conic import parabola_eval
    if refuse_parabola(focus_uv, vertex_uv, start_u, end_u) is not None:
        return ()
    u0, u1 = float(start_u), float(end_u)

    def eval_at(t):
        return parabola_eval(focus_uv, vertex_uv, u0 + (u1 - u0) * t)

    return (_ghost_polyline(
        eval_at, (eval_at(0.0), eval_at(1.0), vertex_uv)),)


def refusal_strings(unit: str = 'mm') -> tuple:
    """Every note either form can show (for the note-clip pins)."""
    return (
        NO_SKETCH,
        ASSEMBLY_REFUSAL,
        NOT_CHANGED,
        need_number('Apex Y'),
        need_number('Start distance from axis'),
        EXTRA_PICKS_CONIC,
        EXTRA_PICKS_PARABOLA,
        CONIC_SAME_ENDS,
        CONIC_COLLINEAR,
        CONIC_RHO,
        PARABOLA_SAME_FOCUS,
        PARABOLA_SAME_ENDS,
        decimal_comma_hint('1,5') or need_number('Start X'),
    )


def _write(window, edit) -> 'object':
    if isinstance(edit, Refusal):
        return edit
    window._apply_text_source_edit(edit)
    if current_source(window) != edit.text:
        return Refusal(NOT_CHANGED)
    return edit


def apply_conic_to_window(window, spec) -> 'object':
    """``spec`` = ``((ref, uv) start, end, apex, rho)``; one undo step."""
    reason = sketch_disabled_reason(window)
    if reason:
        return Refusal(reason)
    start, end, apex, rho = spec
    placed = window._viewport.sketch_plane
    return _write(window, apply_conic(
        current_source(window), placed, start, end, apex, rho))


def apply_parabola_to_window(window, spec) -> 'object':
    """``spec`` = ``((ref, uv) focus, vertex, start_u, end_u)``."""
    reason = sketch_disabled_reason(window)
    if reason:
        return Refusal(reason)
    focus, vertex, start_u, end_u = spec
    placed = window._viewport.sketch_plane
    return _write(window, apply_parabola(
        current_source(window), placed, focus, vertex, start_u, end_u))


def parabola_ends(spec) -> tuple:
    focus, vertex, start_u, end_u = spec
    return parabola_end_points(focus[1], vertex[1], start_u, end_u)


def bind_conic(window):
    def _run():
        from kenforma.ui.product_conic_dialog import open_conic
        open_conic(window)
    return _run


def bind_parabola(window):
    def _run():
        from kenforma.ui.product_conic_dialog import open_parabola
        open_parabola(window)
    return _run
