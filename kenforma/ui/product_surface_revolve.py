"""
kenforma.ui.product_surface_revolve
===================================
Ctrl+K Surface Revolve… — spec, validation, emit.

No Qt. The dialog collects a :class:`SurfaceRevolveSpec`; this module
validates the sketch, a finite angle in (0°, 360°], an axis in X/Y/Z,
and an optional name, then writes one ``part.surface_revolve`` through
the existing editor undo path. Preview never runs here. A later
rebuild error rolls the write back.
"""

from __future__ import annotations

import copy
import math
from dataclasses import dataclass, replace
from typing import Optional

from kenforma.part.surfaces import (
    SURFACE_REVOLVE_AXES,
    SURFACE_REVOLVE_BAD_ANGLE,
    SURFACE_REVOLVE_BAD_AXIS,
)
from kenforma.ui._numeric_text import decimal_comma_hint, normalize_numeric_text
from kenforma.ui._source_rewrite import ensure_unit_import
from kenforma.ui.extrude_emit import sketch_defs
from kenforma.ui.feature_name import feature_name_message, names_in_use
from kenforma.ui.hole_emit import _last_part_line
from kenforma.ui.picking import Refusal
from kenforma.ui.product_extrude_conditions import (
    _bind_unit_expr,
    _canonical_angle_name,
    current_source,
    document_angle_unit,
    list_sketches,
    parse_finite,
    window_is_assembly,
)
from kenforma.ui.product_revolve import (
    _live_sketch,
    _profile_polylines,
    _sketch_from_source,
)
from kenforma.ui.rebuild_after_edit import roll_back_edit, run_after_edit
from kenforma.ui.sketch_emit import SourceEdit, _parse, _part_name


KEY_SURFACE_REVOLVE = 'surface_revolve'
TITLE_SURFACE_REVOLVE = 'Surface Revolve…'
SURFACE_REVOLVE_KEYWORDS = (
    'surface', 'surface revolve', 'revolved surface', 'sheet', 'open body',
)

AXIS_X = 'X'
AXIS_Y = 'Y'
AXIS_Z = 'Z'
AXIS_OPTIONS = (AXIS_X, AXIS_Y, AXIS_Z)
DEFAULT_AXIS = AXIS_Z

ASSEMBLY_REFUSAL = 'Open a part document first.'
NEED_SKETCH = 'Add a sketch first.'
NEED_PROFILE = 'Draw a profile in the sketch first.'
PROFILE_CROSSES = 'The profile crosses itself.'
UNCHANGED = 'The feature was not added. The feature tree is unchanged.'
BAD_ANGLE = (
    'Surface revolve angle must be a number in {angle_unit}, '
    'greater than 0 and at most 360°.'
)
BAD_ANGLE_RAD = (
    'Surface revolve angle must be a number in {angle_unit}, '
    'greater than 0 and at most 2π (6.283185) {angle_unit}.'
)
BAD_AXIS = "Axis must be 'X', 'Y', or 'Z'."
BUILD_FAILED = "Couldn't build the surface: {reason}"
EMPTY_SURFACE = 'the evaluator stored no surface body'
NO_PART = (
    'This file has no Part to add a surface revolve to. '
    'Surface revolves belong in the part file.'
)
RESERVED_FEATURE_NAME = "A feature name cannot be 'part'."

FIELD_SKETCH = 'sketch'
FIELD_ANGLE = 'angle'
FIELD_AXIS = 'axis'
FIELD_NAME = 'name'

_FULL_TURN_DEG = 360.0
_FULL_TURN_RAD = 2.0 * math.pi

_PROFILE_ATTRS = (
    '_lines', '_polylines', '_circles', '_ellipses', '_arcs', '_style_splines',
)


@dataclass(frozen=True)
class SurfaceRevolveSpec:
    """What Surface Revolve… will write."""

    sketch_token: str
    sketch_lineno: int
    angle: Optional[float] = None
    axis: str = DEFAULT_AXIS
    name: str = ''
    angle_unit: str = 'degree'
    sketch_name: str = ''


@dataclass(frozen=True)
class SurfaceRevolveCheck:
    """A refusal plus the field the dialog should focus, if any."""

    refusal: Refusal
    field: str = ''


def _is_radian(unit: str) -> bool:
    return (unit or 'degree').strip().lower() in ('radian', 'rad')


def angle_unit_label(unit: str) -> str:
    """Python identifier for a displayed angle unit."""
    return _canonical_angle_name(unit)


def bad_angle_message(angle_unit: str) -> str:
    unit = angle_unit_label(angle_unit)
    if _is_radian(unit):
        return BAD_ANGLE_RAD.format(angle_unit=unit)
    return BAD_ANGLE.format(angle_unit=unit)


def default_angle(angle_unit: str = 'degree') -> float:
    """UI seed: a full turn (360° / 2π rad). Not stored."""
    return _FULL_TURN_RAD if _is_radian(angle_unit) else _FULL_TURN_DEG


def default_angle_text(angle_unit: str = 'degree') -> str:
    return _source_number(default_angle(angle_unit))


def echo_angle_text(text) -> str:
    """Strip-only echo of typed angle. Never the folded parse form."""
    return ('' if text is None else str(text)).strip()


def surface_revolve_disabled_reason(window) -> str:
    """Grey-row sentence. Empty when the command can run."""
    if window is None:
        return NEED_SKETCH
    if window_is_assembly(window):
        return ASSEMBLY_REFUSAL
    source = current_source(window)
    part = getattr(window, '_last_part', None)
    options = list(list_sketches(source, part))
    if not options:
        return NEED_SKETCH
    if all(_option_has_profile(part, source, opt.token) is False
           for opt in options):
        return NEED_PROFILE
    return ''


def surface_revolve_command_enabled(window) -> bool:
    return surface_revolve_disabled_reason(window) == ''


def validate_surface_revolve_input(
    *,
    sketch_token: str = '',
    sketch_lineno: int = 0,
    angle_text='',
    axis: str = DEFAULT_AXIS,
    name: str = '',
    angle_unit: str = 'degree',
    sketch_name: str = '',
    part=None,
    source: str = '',
) -> tuple[Optional[SurfaceRevolveSpec], str, str]:
    """``(spec, error, field)``. ``field`` is sketch/angle/axis/name."""
    token = str(sketch_token or '').strip()
    lineno = int(sketch_lineno or 0)
    if not token or lineno < 1:
        return None, NEED_SKETCH, FIELD_SKETCH
    has_profile = _option_has_profile(part, source, token)
    if has_profile is False:
        return None, NEED_PROFILE, FIELD_SKETCH
    unit = angle_unit or 'degree'
    feature_name = str(name or '').strip()
    name_error = _name_error(feature_name, part)
    if name_error:
        return None, name_error, FIELD_NAME
    axis_name = (axis or DEFAULT_AXIS).strip().upper()
    if axis_name not in SURFACE_REVOLVE_AXES:
        return None, BAD_AXIS, FIELD_AXIS
    angle, angle_error = parse_angle_text(
        angle_text, angle_unit=unit, bad_message=bad_angle_message(unit))
    if angle_error:
        return None, angle_error, FIELD_ANGLE
    return SurfaceRevolveSpec(
        sketch_token=token,
        sketch_lineno=lineno,
        angle=angle,
        axis=axis_name,
        name=feature_name,
        angle_unit=unit,
        sketch_name=str(sketch_name or token),
    ), '', ''


def parse_angle_text(
    text, *, angle_unit: str, bad_message: str,
) -> tuple[Optional[float], str]:
    """Finite angle in (0, full turn], decimal-comma hint, or the refusal."""
    if text is None or isinstance(text, bool):
        return None, bad_message
    if isinstance(text, (int, float)):
        value = float(text)
        if _angle_in_range(value, angle_unit):
            return value, ''
        return None, bad_message
    original = str(text)
    raw = normalize_numeric_text(text)
    if not raw:
        return None, bad_message
    value = parse_finite(raw, positive=True)
    if value is not None and _angle_in_range(value, angle_unit):
        return value, ''
    hint = decimal_comma_hint(original)
    if hint is not None:
        return None, hint
    return None, bad_message


def _angle_in_range(value: float, angle_unit: str) -> bool:
    if not math.isfinite(value) or value <= 0.0:
        return False
    limit = _FULL_TURN_RAD if _is_radian(angle_unit) else _FULL_TURN_DEG
    return value <= limit + 1e-12


def validate_spec(spec: SurfaceRevolveSpec, *, part=None, source: str = ''
                  ) -> Optional[Refusal]:
    checked = validate_spec_with_field(spec, part=part, source=source)
    if checked is None:
        return None
    return checked.refusal


def validate_spec_with_field(
    spec: SurfaceRevolveSpec, *, part=None, source: str = '',
) -> Optional[SurfaceRevolveCheck]:
    _built, error, field = validate_surface_revolve_input(
        sketch_token=spec.sketch_token,
        sketch_lineno=spec.sketch_lineno,
        angle_text=spec.angle,
        axis=spec.axis,
        name=spec.name,
        angle_unit=spec.angle_unit,
        sketch_name=spec.sketch_name,
        part=part,
        source=source,
    )
    if error:
        return SurfaceRevolveCheck(Refusal(error), field)
    return None


def preflight_surface_revolve(
    part, spec: SurfaceRevolveSpec, *, source: str = '',
    geometry: bool = True,
) -> str:
    """Run the exact API, then a cold OCC evaluate when *geometry*.

    A self-intersecting profile refuses with :data:`PROFILE_CROSSES`
    before the revolve. Empty when argument-safe and the result stores
    a surface body. A genuine evaluate error keeps its own sentence.
    Missing OpenCASCADE skips the body check. ``geometry=False``
    reuses a prior combo result and skips OCC.
    """
    if spec is None:
        return UNCHANGED
    if _profile_self_intersects(part, spec, source):
        return PROFILE_CROSSES
    try:
        host = _call_surface_revolve_on_part(part, spec, source=source)
    except Exception as exc:
        return _exception_message(exc, spec.angle_unit)
    if not geometry:
        return ''
    return _surface_body_refusal(host)


def format_surface_revolve_call(part: str, spec: SurfaceRevolveSpec) -> str:
    """The ``part.surface_revolve`` text this command writes.

    Kwarg order is exactly: angle, axis, name. ``axis`` is omitted
    for the Z default; ``angle`` is always written; ``name`` is
    omitted when blank.
    """
    args = [spec.sketch_token]
    args.append(f'angle={_qty(spec.angle, spec.angle_unit)}')
    axis = (spec.axis or DEFAULT_AXIS).strip().upper() or DEFAULT_AXIS
    if axis in (AXIS_X, AXIS_Y):
        args.append(f'axis={axis!r}')
    if (spec.name or '').strip():
        args.append(f'name={spec.name.strip()!r}')
    return f'{part}.surface_revolve({", ".join(args)})'


def apply_surface_revolve(
    source: str, spec: SurfaceRevolveSpec, *, part=None,
    geometry: bool = True,
) -> 'SourceEdit | Refusal':
    """Write one surface-revolve call, or refuse without mutating ``source``."""
    original = source
    refused = validate_spec(spec, part=part, source=original)
    if refused is not None:
        return refused
    parsed_angle, angle_error = parse_angle_text(
        spec.angle,
        angle_unit=spec.angle_unit or 'degree',
        bad_message=bad_angle_message(spec.angle_unit or 'degree'),
    )
    if angle_error or parsed_angle is None:
        return Refusal(
            angle_error or bad_angle_message(spec.angle_unit or 'degree'))
    spec = replace(spec, angle=parsed_angle)
    pre = preflight_surface_revolve(
        part, spec, source=original, geometry=geometry)
    if pre:
        return _refuse(pre)

    tree = _parse(source)
    if isinstance(tree, Refusal):
        return tree
    owner = _part_name(tree)
    if owner is None:
        return Refusal(NO_PART)

    defs = sketch_defs(tree, owner)
    matches = [
        node for node in defs
        if int(getattr(node, 'lineno', 0) or 0) == int(spec.sketch_lineno)
        and str(getattr(node, 'name', '') or '') == spec.sketch_token
    ]
    if len(matches) != 1:
        return Refusal(NEED_SKETCH)

    angle_canon = _canonical_angle_name(
        spec.angle_unit or document_angle_unit(original, part))
    bound_ang = _bind_unit_expr(source, tree, angle_canon)
    if isinstance(bound_ang, Refusal):
        return bound_ang
    source, tree, angle_expr = bound_ang
    ensured_ang = ensure_unit_import(source, angle_canon)
    if isinstance(ensured_ang, Refusal):
        return ensured_ang
    source, angle_expr = ensured_ang
    tree = _parse(source)
    if isinstance(tree, Refusal):
        return tree
    spec = replace(spec, angle_unit=angle_expr)
    after = max(_last_part_line(tree, owner), int(spec.sketch_lineno))
    if after <= 0:
        return Refusal(NO_PART)

    block = format_surface_revolve_call(owner, spec)
    lines = source.split('\n')
    new = block.split('\n')
    if after > 0 and after <= len(lines) and lines[after - 1].strip():
        new = [''] + new
    out = lines[:after] + new + lines[after:]
    call_line = after + 1 + (1 if new and new[0] == '' else 0)
    text = '\n'.join(out)
    if source.endswith('\n') and not text.endswith('\n'):
        text += '\n'

    shown = spec.sketch_name or spec.sketch_token
    return SourceEdit(
        text=text,
        call_line=call_line,
        summary=f'Surface revolve {shown}',
        base=original,
    )


def apply_surface_revolve_to_window(
    window, spec: SurfaceRevolveSpec, *, geometry: bool = True,
) -> 'SourceEdit | Refusal':
    """One ``_replace_feature_source`` write, then rerun."""
    if window_is_assembly(window):
        refused = Refusal(ASSEMBLY_REFUSAL)
        _show_window_error(window, refused)
        return refused
    source = current_source(window)
    part = getattr(window, '_last_part', None)
    edit = apply_surface_revolve(
        source, spec, part=part, geometry=geometry)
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
        refused = Refusal(UNCHANGED, outcome.message)
        _show_window_error(window, refused)
        return refused
    go = getattr(getattr(window, '_editor', None), 'go_to_line', None)
    if callable(go) and edit.call_line:
        go(edit.call_line)
    return edit


def bind_surface_revolve(window):
    """Zero-arg palette trigger. Imports the dialog only when fired."""

    def _run():
        from kenforma.ui.product_surface_revolve_dialog import (
            open_surface_revolve_dialog,
        )
        open_surface_revolve_dialog(window)
    return _run


def _name_error(name: str, part) -> str:
    clash = feature_name_message(
        names_in_use(part), name, allow_blank=True)
    if clash:
        return clash
    if name == 'part':
        return RESERVED_FEATURE_NAME
    return ''


def _source_number(magnitude) -> str:
    """Integer when the magnitude is integral; otherwise a round-trip ``repr``."""
    value = float(magnitude)
    if not math.isfinite(value):
        return repr(value)
    if value.is_integer() and abs(value) < 1e15:
        return str(int(value))
    return repr(value)


def _qty(magnitude, unit: str) -> str:
    return f'{_source_number(magnitude)} * {unit}'


def _quantity(value: float, angle_unit: str):
    from kenforma.units import degree, radian
    if _is_radian(angle_unit):
        return float(value) * radian
    return float(value) * degree


def _sketch_has_profile(sketch) -> bool:
    """True when *sketch* has geometry a surface revolve can spin."""
    if sketch is None:
        return False
    for name in _PROFILE_ATTRS:
        if getattr(sketch, name, None):
            return True
    texts = getattr(sketch, '_texts', None) or {}
    for item in texts.values():
        if (not getattr(item, 'construction', False)
                and getattr(item, 'profile_loops', None)):
            return True
    return False


def _option_has_profile(part, source: str, token: str):
    """True/False when resolved; ``None`` when the sketch is not in hand."""
    sketch = _live_sketch(part, token)
    if sketch is None and source:
        sketch = _sketch_from_source(source, token)
    if sketch is None:
        return None
    return _sketch_has_profile(sketch)


def _resolved_sketch(part, spec: SurfaceRevolveSpec, source: str):
    sketch = _live_sketch(part, spec.sketch_token)
    if sketch is None and source:
        sketch = _sketch_from_source(source, spec.sketch_token)
    return sketch


def _profile_self_intersects(part, spec: SurfaceRevolveSpec, source: str
                             ) -> bool:
    """True when the sketch profile has a proper 2D crossing."""
    sketch = _resolved_sketch(part, spec, source)
    if sketch is None:
        return False
    for polyline in _profile_polylines(sketch):
        points = list(getattr(polyline, 'points_si', None) or ())
        closed = getattr(polyline, 'closed', True) is not False
        if _chain_self_intersects(points, closed=closed):
            return True
    return False


def _chain_self_intersects(points, *, closed: bool) -> bool:
    pts = [(float(p[0]), float(p[1])) for p in (points or ())]
    if closed:
        from kenforma.part._fastening import polygon_self_intersects
        return polygon_self_intersects(pts)
    n = len(pts)
    if n < 4:
        return False
    segs = [(pts[i], pts[i + 1]) for i in range(n - 1)]
    for i, (a, b) in enumerate(segs):
        for c, d in segs[i + 2:]:
            if _segments_properly_cross(a, b, c, d):
                return True
    return False


def _segments_properly_cross(p, q, r, s) -> bool:
    def orient(ax, ay, bx, by, cx, cy):
        return (bx - ax) * (cy - ay) - (by - ay) * (cx - ax)

    d1 = orient(p[0], p[1], q[0], q[1], r[0], r[1])
    d2 = orient(p[0], p[1], q[0], q[1], s[0], s[1])
    d3 = orient(r[0], r[1], s[0], s[1], p[0], p[1])
    d4 = orient(r[0], r[1], s[0], s[1], q[0], q[1])
    return (d1 * d2 < 0.0) and (d3 * d4 < 0.0)


def _call_kwargs(spec: SurfaceRevolveSpec) -> dict:
    kwargs = {
        'angle': _quantity(spec.angle, spec.angle_unit),
        'axis': (spec.axis or DEFAULT_AXIS),
    }
    if (spec.name or '').strip():
        kwargs['name'] = spec.name.strip()
    return kwargs


def _call_surface_revolve_on_part(
    part, spec: SurfaceRevolveSpec, *, source: str = '',
):
    """Run ``Part.surface_revolve`` once. Returns the host part."""
    kwargs = _call_kwargs(spec)
    if source and spec.sketch_token:
        from kenforma.units import execute_kenforma_source

        try:
            namespace = execute_kenforma_source(source)
        except Exception as exc:
            raise TypeError(NEED_SKETCH) from exc
        host = namespace.get('part') or _part_from_namespace(namespace)
        if host is None:
            raise TypeError(NEED_SKETCH)
        func = namespace.get(spec.sketch_token)
        if callable(func):
            host.surface_revolve(func, **kwargs)
            return host
        sketch = getattr(func, '_last_sketch', None) if func is not None else None
        if sketch is None:
            raise TypeError(NEED_SKETCH)
        host.surface_revolve(sketch, **kwargs)
        return host
    host = copy.deepcopy(part) if part is not None else None
    sketch = _live_sketch(host, spec.sketch_token)
    if host is None or sketch is None:
        raise TypeError(NEED_SKETCH)
    host.surface_revolve(sketch, **kwargs)
    return host


def _part_from_namespace(namespace: dict):
    for value in namespace.values():
        if type(value).__name__ == 'Part' and hasattr(value, 'surface_revolve'):
            return value
    return None


def _evaluate_feature_tree_cold(part, *, posed: bool = False):
    """Local FeatureEvaluator with the B-rep cache off. Not a public hook."""
    from kenforma.export.step import FeatureEvaluator

    evaluator = FeatureEvaluator(part, posed=posed)
    result = evaluator.evaluate(use_cache=False)
    return evaluator, result


def _surface_body_refusal(part) -> str:
    """Cold evaluate. Empty bodies and genuine errors keep their own copy."""
    try:
        from kenforma.export._step.errors import (
            ExportUnavailableError, FeatureBuildError,
        )
        evaluator, _result = _evaluate_feature_tree_cold(part, posed=False)
    except ImportError:
        return ''
    except ExportUnavailableError:
        return ''
    except FeatureBuildError as exc:
        return _evaluate_error_message(exc)
    except Exception as exc:
        return _evaluate_error_message(exc)
    bodies = getattr(evaluator, '_surface_bodies', None) or {}
    shapes = [
        shape for shape in bodies.values()
        if shape is not None and not getattr(shape, 'IsNull', lambda: False)()
    ]
    if not shapes:
        return BUILD_FAILED.format(reason=EMPTY_SURFACE)
    return ''


def _evaluate_error_message(exc) -> str:
    text = '' if exc is None else str(exc).strip()
    lowered = text.lower()
    if 'pythonocc-core is required' in lowered or "no module named 'occ" in lowered:
        return ''
    if 'no profile' in lowered:
        return NEED_PROFILE
    return BUILD_FAILED.format(reason=text or UNCHANGED)


def _exception_message(exc, angle_unit: str) -> str:
    text = '' if exc is None else str(exc).strip()
    if text == SURFACE_REVOLVE_BAD_ANGLE:
        return bad_angle_message(angle_unit)
    if text == SURFACE_REVOLVE_BAD_AXIS:
        return BAD_AXIS
    if 'no profile' in text.lower():
        return NEED_PROFILE
    return text or UNCHANGED


def _refuse(message: str) -> Refusal:
    text = (message or '').strip() or UNCHANGED
    if text == UNCHANGED:
        return Refusal(UNCHANGED)
    return Refusal(text, UNCHANGED)


def _show_window_error(window, refused: Refusal) -> None:
    bar = getattr(window, '_statusbar', None)
    show = getattr(bar, 'show_error', None)
    if callable(show):
        show(str(refused))


__all__ = (
    'ASSEMBLY_REFUSAL',
    'AXIS_OPTIONS',
    'AXIS_X',
    'AXIS_Y',
    'AXIS_Z',
    'BAD_ANGLE',
    'BAD_AXIS',
    'BUILD_FAILED',
    'DEFAULT_AXIS',
    'EMPTY_SURFACE',
    'FIELD_ANGLE',
    'FIELD_AXIS',
    'FIELD_NAME',
    'FIELD_SKETCH',
    'KEY_SURFACE_REVOLVE',
    'NEED_PROFILE',
    'NEED_SKETCH',
    'PROFILE_CROSSES',
    'RESERVED_FEATURE_NAME',
    'SURFACE_REVOLVE_KEYWORDS',
    'SurfaceRevolveCheck',
    'SurfaceRevolveSpec',
    'TITLE_SURFACE_REVOLVE',
    'UNCHANGED',
    'apply_surface_revolve',
    'apply_surface_revolve_to_window',
    'bad_angle_message',
    'bind_surface_revolve',
    'default_angle',
    'default_angle_text',
    'echo_angle_text',
    'format_surface_revolve_call',
    'list_sketches',
    'parse_angle_text',
    'preflight_surface_revolve',
    'surface_revolve_command_enabled',
    'surface_revolve_disabled_reason',
    'validate_spec',
    'validate_spec_with_field',
    'validate_surface_revolve_input',
)
