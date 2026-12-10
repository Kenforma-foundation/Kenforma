"""
kenforma.ui.product_oring_groove
================================
Ctrl+K O-Ring Groove… — source adapter. No Qt.

Authors one ``part.oring_groove`` (face seal) or
``part.oring_groove_radial`` (male/female radial gland) through the
existing ``_replace_feature_source`` / ``_run_now_after_edit`` seams.
The o-ring body is not modelled. Preview never cuts the live Part;
preflight runs on ``copy.deepcopy`` of the evaluated Part.
"""

from __future__ import annotations

import copy
import math
from dataclasses import dataclass
from typing import Optional

from kenforma.geometry.face_frame import named_face_frame
from kenforma.geometry.registry import FaceNotActiveError
from kenforma.oring import oring_groove_spec, oring_spec
from kenforma.ui._numeric_text import (
    decimal_comma_hint,
    decimal_comma_pointed,
    normalize_numeric_text,
)
from kenforma.ui._source_rewrite import (
    ensure_unit_import,
    inspect_unit_bindings,
)
from kenforma.ui.feature_name import feature_name_message, names_in_use
from kenforma.ui.hole_emit import _last_part_line, replacement_span
from kenforma.ui.picking import Refusal
from kenforma.ui.product_extrude_conditions import (
    _canonical_length_name,
    current_source,
    document_length_unit,
    list_named_faces,
    list_solid_bodies,
    parse_finite,
    window_is_assembly,
)
from kenforma.ui.rebuild_after_edit import (
    ROLLBACK_EDIT_KEPT,
    run_after_edit,
    show_kept_edit,
    try_roll_back_edit,
)
from kenforma.ui.sketch_emit import SourceEdit, _parse, _part_name
from kenforma.ui.source_undo import apply_replace_spans


KEY_ORING_GROOVE = 'oring_groove'
TITLE_ORING_GROOVE = 'O-Ring Groove…'
ORING_GROOVE_KEYWORDS = (
    'o-ring', 'oring', 'seal', 'gland', 'groove', 'as568',
)

MODE_FACE = 'face'
MODE_RADIAL = 'radial'
DIR_INTO = '-Z'
DIR_UP = '+Z'
GLAND_MALE = 'male'
GLAND_FEMALE = 'female'
DEFAULT_SPEC = 'AS568-214'
SEED_SPECS = (
    'AS568-010', 'AS568-110', 'AS568-214', 'AS568-325', 'AS568-440',
)
CUT_INTO_LABEL = 'Into the part (−Z)'
CUT_UP_LABEL = 'Up (+Z)'
GLAND_MALE_LABEL = 'Shaft (male)'
GLAND_FEMALE_LABEL = 'Bore (female)'
SEAL_FACE_LABEL = 'Face seal'
SEAL_RADIAL_LABEL = 'Radial seal'

ASSEMBLY_REFUSAL = (
    'O-Ring Groove works on a part. Open a part document first.'
)
NEED_SOLID = (
    'O-Ring Groove needs a solid body. Run the part first.'
)
DISCLOSURE = (
    'Cuts the gland only (no o-ring body), about the part Z axis at '
    'X = Y = 0. Dimensions follow the Parker AS568 tables; corner radii '
    'are recorded, not modelled.'
)
UNCHANGED = 'The feature tree is unchanged.'
BAD_OFFSET = 'Face offset must be a number in {length_unit}.'
BAD_GROOVE_DIA = (
    'Groove diameter must be a positive number in {length_unit}, '
    'or empty for the o-ring midline.'
)
BAD_SEAL_DIA = 'Seal diameter must be a positive number in {length_unit}.'
BAD_CENTRE_Z = 'Groove centre Z must be a number in {length_unit}.'
DECIMAL_COMMA = 'Use a point for decimals: {pointed}, not {text}.'
MISS_SOLID = 'That groove does not meet the solid.'
MID_SLAB = 'A face-seal groove must sit on a face, not inside the solid.'
THROUGH_WALL = 'That gland is deeper than the remaining wall.'
NEED_CYLINDER = (
    'A radial groove needs a cylindrical face on the part Z axis.'
)
SPEC_INFO = (
    '{name} · CS {cs_mm:.2f} mm · ID {id_mm:.2f} mm · '
    'groove {width_mm:.2f} × {depth_mm:.2f} mm'
)

_SI_PER_UNIT = {
    'mm': 0.001,
    'cm': 0.01,
    'meter': 1.0,
    'inch': 0.0254,
}
_INCH_TO_M = 0.0254
_PLACE_EPS = 1e-6


@dataclass(frozen=True)
class ORingGrooveSpec:
    """Validated O-Ring Groove form. Face offset 0 is ``XY_plane``."""

    mode: str
    spec: str
    length_unit: str
    face_offset: Optional[float] = None
    direction: str = DIR_INTO
    bore_dia: Optional[float] = None
    gland_type: str = GLAND_MALE
    seal_dia: Optional[float] = None
    z_center: Optional[float] = None
    name: Optional[str] = None


def length_unit_label(unit: str) -> str:
    """Python identifier for a displayed length unit (``in`` → ``inch``)."""
    return _canonical_length_name(unit)


def bad_offset_message(length_unit: str) -> str:
    return BAD_OFFSET.format(length_unit=length_unit_label(length_unit))


def bad_groove_dia_message(length_unit: str) -> str:
    return BAD_GROOVE_DIA.format(length_unit=length_unit_label(length_unit))


def bad_seal_dia_message(length_unit: str) -> str:
    return BAD_SEAL_DIA.format(length_unit=length_unit_label(length_unit))


def bad_centre_z_message(length_unit: str) -> str:
    return BAD_CENTRE_Z.format(length_unit=length_unit_label(length_unit))


def decimal_comma_message(text: str) -> str:
    hint = decimal_comma_hint(text)
    if hint is not None:
        return hint
    pointed = normalize_numeric_text(text).replace(',', '.')
    return DECIMAL_COMMA.format(pointed=pointed, text=text)


def oring_groove_disabled_reason(window) -> str:
    """Grey-row sentence. Empty when the command can run."""
    if window is None:
        return NEED_SOLID
    if window_is_assembly(window):
        return ASSEMBLY_REFUSAL
    part = getattr(window, '_last_part', None)
    if part is None or not list_solid_bodies(part):
        return NEED_SOLID
    return ''


def oring_groove_command_enabled(window) -> bool:
    return not oring_groove_disabled_reason(window)


def parse_size_text(text: str) -> tuple[Optional[object], str]:
    """Resolved AS568 spec, or the ``oring_spec`` ValueError text."""
    raw = '' if text is None else str(text).strip()
    try:
        return oring_spec(raw), ''
    except ValueError as exc:
        return None, str(exc)


def spec_info_line(spec_text: str, mode: str) -> str:
    """Parker table summary for the info label, or empty on a bad size."""
    resolved, error = parse_size_text(spec_text)
    if error or resolved is None:
        return ''
    seal = 'static_radial' if mode == MODE_RADIAL else 'static_axial'
    try:
        groove = oring_groove_spec(spec_text, seal_type=seal)
    except ValueError:
        return ''
    return SPEC_INFO.format(
        name=resolved.name,
        cs_mm=resolved.cs_mm,
        id_mm=resolved.id_mm,
        width_mm=groove.groove_width_mm,
        depth_mm=groove.gland_depth_mm,
    )


def seed_face_offset_text(part, length_unit: str) -> str:
    """Part ``bbox_si`` max Z in the document unit. ``'0'`` when unknown."""
    getter = getattr(part, 'bbox_si', None) if part is not None else None
    if not callable(getter):
        return '0'
    try:
        _lo, hi = getter()
        max_z = float(hi[2])
    except Exception:
        return '0'
    if not math.isfinite(max_z):
        return '0'
    factor = _SI_PER_UNIT.get(length_unit_label(length_unit), 0.001)
    if factor <= 0.0:
        return '0'
    return _format_magnitude(max_z / factor)


def seed_radial_texts(part, length_unit: str) -> tuple[str, str]:
    """``(seal_dia, z_center)`` from the first Z-axis cylinder, or empty."""
    cylinders = _z_cylinders(part)
    if not cylinders:
        return '', ''
    _ident, frame = cylinders[0]
    factor = _SI_PER_UNIT.get(length_unit_label(length_unit), 0.001)
    if factor <= 0.0:
        return '', ''
    seal = 2.0 * float(frame.radius) / factor
    try:
        lo, hi = part.bbox_si()
        zmid = 0.5 * (float(lo[2]) + float(hi[2])) / factor
    except Exception:
        return _format_magnitude(seal), ''
    return _format_magnitude(seal), _format_magnitude(zmid)


def validate_oring_groove_input(
    *,
    mode: str,
    spec_text: str,
    offset_text: str = '',
    direction: str = DIR_INTO,
    groove_dia_text: str = '',
    gland_type: str = GLAND_MALE,
    seal_dia_text: str = '',
    z_center_text: str = '',
    name: str = '',
    length_unit: str = 'mm',
    part=None,
) -> tuple[Optional[ORingGrooveSpec], str, str]:
    """``(spec, error, field)``. ``field`` is size/offset/groove_diameter/…"""
    resolved, size_error = parse_size_text(spec_text)
    if size_error:
        return None, size_error, 'size'
    kind = MODE_RADIAL if str(mode or '').strip().lower() == MODE_RADIAL else (
        MODE_FACE)
    unit = length_unit or 'mm'
    feature_name = str(name or '').strip() or None
    name_error = feature_name_message(
        names_in_use(part), '' if feature_name is None else feature_name,
        allow_blank=True,
    )
    if name_error:
        return None, name_error, 'name'
    if kind == MODE_FACE:
        offset, offset_error = parse_length_text(
            offset_text, positive=False, empty_ok=False,
            bad_message=bad_offset_message(unit),
        )
        if offset_error:
            return None, offset_error, 'offset'
        bore_dia, groove_error = parse_length_text(
            groove_dia_text, positive=True, empty_ok=True,
            bad_message=bad_groove_dia_message(unit),
        )
        if groove_error:
            return None, groove_error, 'groove_diameter'
        travel = DIR_UP if str(direction or '').strip() == DIR_UP else DIR_INTO
        return ORingGrooveSpec(
            mode=MODE_FACE,
            spec=str(spec_text).strip(),
            length_unit=unit,
            face_offset=offset,
            direction=travel,
            bore_dia=bore_dia,
            name=feature_name,
        ), '', ''
    seal_dia, seal_error = parse_length_text(
        seal_dia_text, positive=True, empty_ok=False,
        bad_message=bad_seal_dia_message(unit),
    )
    if seal_error:
        return None, seal_error, 'seal_diameter'
    z_center, z_error = parse_length_text(
        z_center_text, positive=False, empty_ok=False,
        bad_message=bad_centre_z_message(unit),
    )
    if z_error:
        return None, z_error, 'centre_z'
    gland = GLAND_FEMALE if str(gland_type or '').strip() == GLAND_FEMALE else (
        GLAND_MALE)
    return ORingGrooveSpec(
        mode=MODE_RADIAL,
        spec=str(spec_text).strip(),
        length_unit=unit,
        gland_type=gland,
        seal_dia=seal_dia,
        z_center=z_center,
        name=feature_name,
    ), '', ''


def parse_length_text(
    text,
    *,
    positive: bool,
    empty_ok: bool,
    bad_message: str,
) -> tuple[Optional[float], str]:
    """Finite length, decimal-comma hint, or the field's refusal."""
    original = '' if text is None else str(text)
    raw = normalize_numeric_text(text)
    if not raw:
        if empty_ok:
            return None, ''
        return None, bad_message
    value = parse_finite(raw, positive=positive)
    if value is not None:
        return value, ''
    pointed = decimal_comma_pointed(original)
    if pointed is not None and parse_finite(pointed, positive=positive) is not None:
        return None, decimal_comma_message(original)
    return None, bad_message


def preflight_oring_groove(part, spec: ORingGrooveSpec) -> str:
    """Run geometry then the exact API on a deepcopy. Empty when safe.

    Fail closed: missing part, deepcopy failure, or any exception
    (including one with an empty message) is a refusal.
    """
    if part is None or spec is None:
        return UNCHANGED
    try:
        geo = _geometry_preflight(part, spec)
        if geo:
            return geo
        clone = copy.deepcopy(part)
        _call_groove_on_part(clone, spec)
    except Exception as exc:
        return _exception_message(exc)
    return ''


def emit_oring_groove_call(
    spec: ORingGrooveSpec,
    *,
    host: str = 'part',
    length_unit: str = '',
) -> str:
    """One ``part.oring_groove`` / ``oring_groove_radial`` statement.

    Defaults (``direction='-Z'``, ``gland_type='male'``, empty name,
    empty groove diameter) are omitted. Hidden-mode fields are never
    emitted.
    """
    unit = _unit_expr(length_unit or spec.length_unit)
    if spec.mode == MODE_RADIAL:
        parts = [
            f'spec={spec.spec!r}',
            f'seal_dia={_format_magnitude(spec.seal_dia)} * {unit}',
            f'z_center={_format_magnitude(spec.z_center)} * {unit}',
        ]
        if spec.gland_type == GLAND_FEMALE:
            parts.append(f'gland_type={GLAND_FEMALE!r}')
        if spec.name:
            parts.append(f'name={spec.name!r}')
        return f'{host}.oring_groove_radial({", ".join(parts)})'
    if spec.face_offset is None or spec.face_offset == 0:
        plane = f'{host}.XY_plane'
    else:
        plane = (
            f'{host}.offset_plane({host}.XY_plane, '
            f'{_format_magnitude(spec.face_offset)} * {unit})'
        )
    parts = [f'plane={plane}', f'spec={spec.spec!r}']
    if spec.bore_dia is not None:
        parts.append(f'bore_dia={_format_magnitude(spec.bore_dia)} * {unit}')
    if spec.direction == DIR_UP:
        parts.append(f'direction={DIR_UP!r}')
    if spec.name:
        parts.append(f'name={spec.name!r}')
    return f'{host}.oring_groove({", ".join(parts)})'


def apply_oring_groove(
    source: str,
    spec: ORingGrooveSpec,
    *,
    part=None,
) -> 'SourceEdit | Refusal':
    """Insert one o-ring groove call after the last part line."""
    original = source
    clash = feature_name_message(
        names_in_use(part), spec.name or '', allow_blank=True)
    if clash:
        return _refuse(clash)
    pre = preflight_oring_groove(part, spec)
    if pre:
        return _refuse(pre)
    tree = _parse(source)
    if isinstance(tree, Refusal):
        return tree
    owner = _part_name(tree) or 'part'
    unit = spec.length_unit or document_length_unit(original, part)
    unit_expr = _canonical_length_name(unit)
    text = original
    if _call_needs_unit(spec):
        bound = _bind_length_unit(text, unit)
        if isinstance(bound, Refusal):
            return bound
        text, unit_expr = bound
        tree = _parse(text)
        if isinstance(tree, Refusal):
            return tree
    call = emit_oring_groove_call(spec, host=owner, length_unit=unit_expr)
    after = _last_part_line(tree, owner)
    lines = text.split('\n')
    if after <= 0:
        after = len(lines)
    new = [call]
    if after > 0 and after <= len(lines) and lines[after - 1].strip():
        new = [''] + new
    out = lines[:after] + new + lines[after:]
    call_line = after + 1 + (1 if new and new[0] == '' else 0)
    result = '\n'.join(out)
    if source.endswith('\n') and not result.endswith('\n'):
        result += '\n'
    elif text.endswith('\n') and not result.endswith('\n'):
        result += '\n'
    return SourceEdit(
        text=result,
        call_line=call_line,
        summary=f'O-Ring Groove {spec.spec}',
        base=original,
    )


def apply_oring_groove_to_window(
    window, spec: ORingGrooveSpec,
) -> 'SourceEdit | Refusal':
    """One ``_replace_feature_source`` write, then rerun."""
    if window_is_assembly(window):
        refused = _refuse(ASSEMBLY_REFUSAL)
        _show_window_error(window, refused)
        return refused
    source = current_source(window)
    part = getattr(window, '_last_part', None)
    edit = apply_oring_groove(source, spec, part=part)
    if isinstance(edit, Refusal):
        _show_window_error(window, edit)
        return edit
    prior_dirty = bool(getattr(window, '_dirty', False))
    replace_fn = getattr(window, '_replace_feature_source', None)
    wrote = False
    if callable(replace_fn):
        ok = replace_fn(edit.text, label=edit.summary)
        if not ok:
            refused = _refuse(UNCHANGED)
            _show_window_error(window, refused)
            return refused
        wrote = True
    else:
        editor = getattr(window, '_editor', None)
        writer = getattr(editor, 'replace_spans', None)
        if callable(writer):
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
            restored = try_roll_back_edit(
                window, source, edit.text,
                prior_dirty=prior_dirty, rebuild=True)
            if not restored:
                refused = Refusal(ROLLBACK_EDIT_KEPT, outcome.message)
                show_kept_edit(window, refused)
                return refused
        refused = Refusal(UNCHANGED, outcome.message)
        _show_window_error(window, refused)
        return refused
    go = getattr(getattr(window, '_editor', None), 'go_to_line', None)
    if callable(go) and edit.call_line:
        go(edit.call_line)
    return edit


def bind_oring_groove(window):
    """Zero-arg palette trigger. Imports the dialog only when fired."""

    def _run():
        from kenforma.ui.product_oring_groove_dialog import (
            open_oring_groove_dialog,
        )
        open_oring_groove_dialog(window)
    return _run


def _call_needs_unit(spec: ORingGrooveSpec) -> bool:
    if spec.mode == MODE_RADIAL:
        return True
    if spec.bore_dia is not None:
        return True
    return spec.face_offset is not None and spec.face_offset != 0


def _bind_length_unit(source: str, unit: str):
    """Star docs stay accepted; a rebound or shadow in one still refuses.

    ``ensure_unit_import`` reports star-import first, which used to
    swallow ``mm = inch``. The non-star conflict loop runs before that
    swallow. Any exception, including an empty message, is a refusal.
    """
    try:
        ensured = ensure_unit_import(source, unit)
        if not isinstance(ensured, Refusal):
            return ensured
        if 'Star-import' not in str(ensured):
            return ensured
        rebound = _star_rebind_or_shadow(source)
        if rebound is not None:
            return rebound
        return source, _canonical_length_name(unit)
    except Exception as exc:
        return _refuse(_exception_message(exc))


def _star_rebind_or_shadow(source: str):
    """First non-star unit conflict in a star-import file, or None."""
    try:
        state = inspect_unit_bindings(source, identity_only=False)
    except Exception as exc:
        return _refuse(_exception_message(exc))
    if isinstance(state, Refusal):
        return state
    for conflict in getattr(state, 'conflicts', ()) or ():
        try:
            kind = getattr(conflict, 'kind', '')
            if kind == 'star':
                continue
            refused = conflict.refusal(source)
        except Exception as exc:
            return _refuse(_exception_message(exc))
        if isinstance(refused, Refusal):
            return refused
        return _refuse(str(refused) if refused else '')
    return None


def _unit_expr(length_unit: str) -> str:
    """Keep the spelling ``ensure_unit_import`` returned (``m``, ``mm``, …)."""
    raw = (length_unit or 'mm').strip() or 'mm'
    return raw


def _format_magnitude(value) -> str:
    number = float(value)
    if not math.isfinite(number):
        return repr(number)
    if number.is_integer():
        return str(int(number))
    text = repr(number)
    if text.endswith('.0'):
        return text[:-2]
    return text


def _quantity(value: float, length_unit: str):
    from kenforma.units import cm, inch, meter, mm
    token = _canonical_length_name(length_unit)
    unit = {'mm': mm, 'inch': inch, 'cm': cm, 'meter': meter}.get(token, mm)
    return float(value) * unit


def _call_groove_on_part(part, spec: ORingGrooveSpec) -> None:
    unit = spec.length_unit
    kwargs = {'spec': spec.spec}
    if spec.name:
        kwargs['name'] = spec.name
    if spec.mode == MODE_RADIAL:
        kwargs['seal_dia'] = _quantity(spec.seal_dia, unit)
        kwargs['z_center'] = _quantity(spec.z_center, unit)
        if spec.gland_type == GLAND_FEMALE:
            kwargs['gland_type'] = GLAND_FEMALE
        part.oring_groove_radial(**kwargs)
        return
    if spec.face_offset is None or spec.face_offset == 0:
        kwargs['plane'] = part.XY_plane
    else:
        kwargs['plane'] = part.offset_plane(
            part.XY_plane, _quantity(spec.face_offset, unit))
    if spec.bore_dia is not None:
        kwargs['bore_dia'] = _quantity(spec.bore_dia, unit)
    if spec.direction == DIR_UP:
        kwargs['direction'] = DIR_UP
    part.oring_groove(**kwargs)


def _geometry_preflight(part, spec: ORingGrooveSpec) -> str:
    """Refuse a groove that misses the solid, before any write."""
    lo, hi = _bbox_si(part)
    if lo is None or hi is None:
        return UNCHANGED
    unit = spec.length_unit
    ring, size_error = parse_size_text(spec.spec)
    if size_error or ring is None:
        return size_error or UNCHANGED
    seal = 'static_radial' if spec.mode == MODE_RADIAL else 'static_axial'
    try:
        groove = oring_groove_spec(spec.spec, seal_type=seal)
    except ValueError as exc:
        return str(exc) or UNCHANGED
    width_si = float(groove.groove_width) * _INCH_TO_M
    depth_si = float(groove.gland_depth) * _INCH_TO_M
    if spec.mode == MODE_RADIAL:
        return _radial_geometry(part, spec, lo, hi, depth_si, width_si)
    offset_si = _to_si(spec.face_offset, unit)
    if spec.bore_dia is None:
        bore_si = (float(ring.id) + float(ring.cs)) * _INCH_TO_M
    else:
        bore_si = _to_si(spec.bore_dia, unit)
    r_outer = bore_si / 2.0 + width_si / 2.0
    inradius = _xy_inradius(lo, hi)
    if r_outer > inradius + _PLACE_EPS:
        return MISS_SOLID
    on_top = abs(offset_si - hi[2]) <= _PLACE_EPS
    on_bot = abs(offset_si - lo[2]) <= _PLACE_EPS
    if not on_top and not on_bot:
        if lo[2] + _PLACE_EPS < offset_si < hi[2] - _PLACE_EPS:
            return MID_SLAB
        return MISS_SOLID
    into = spec.direction != DIR_UP
    if on_top and not into:
        return MISS_SOLID
    if on_bot and into:
        return MISS_SOLID
    remaining = hi[2] - lo[2]
    if depth_si > remaining + _PLACE_EPS:
        return THROUGH_WALL
    return ''


def _radial_geometry(part, spec, lo, hi, depth_si, width_si) -> str:
    cylinders = _z_cylinders(part)
    if not cylinders:
        return NEED_CYLINDER
    seal_si = _to_si(spec.seal_dia, spec.length_unit)
    z_si = _to_si(spec.z_center, spec.length_unit)
    matched = []
    for ident, frame in cylinders:
        dia = 2.0 * float(frame.radius)
        tol = max(_PLACE_EPS, 0.02 * max(dia, seal_si))
        if abs(dia - seal_si) <= tol:
            matched.append((ident, frame))
    if not matched:
        return MISS_SOLID
    half = width_si / 2.0
    if z_si - half < lo[2] - _PLACE_EPS or z_si + half > hi[2] + _PLACE_EPS:
        return MISS_SOLID
    if spec.gland_type != GLAND_FEMALE:
        radius = float(matched[0][1].radius)
        if depth_si > radius + _PLACE_EPS:
            return THROUGH_WALL
    return ''


def _z_cylinders(part) -> list:
    if part is None:
        return []
    rows = []
    for ident in list_named_faces(part):
        try:
            frame = named_face_frame(part, ident)
        except FaceNotActiveError:
            continue
        except Exception:
            continue
        if frame is None or not getattr(frame, 'is_cylinder', False):
            continue
        axis = frame.axis or (0.0, 0.0, 1.0)
        if abs(float(axis[2])) < 0.99:
            continue
        point = frame.point or (0.0, 0.0, 0.0)
        if abs(float(point[0])) > 1e-4 or abs(float(point[1])) > 1e-4:
            continue
        rows.append((ident, frame))
    return rows


def _bbox_si(part):
    getter = getattr(part, 'bbox_si', None)
    if not callable(getter):
        return None, None
    try:
        lo, hi = getter()
        return (
            tuple(float(v) for v in lo),
            tuple(float(v) for v in hi),
        )
    except Exception:
        return None, None


def _xy_inradius(lo, hi) -> float:
    if lo[0] >= 0.0 or hi[0] <= 0.0 or lo[1] >= 0.0 or hi[1] <= 0.0:
        return 0.0
    return min(-lo[0], hi[0], -lo[1], hi[1])


def _to_si(value, length_unit: str) -> float:
    factor = _SI_PER_UNIT.get(length_unit_label(length_unit), 0.001)
    return float(value) * factor


def _exception_message(exc) -> str:
    text = '' if exc is None else str(exc).strip()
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
    'CUT_INTO_LABEL',
    'CUT_UP_LABEL',
    'DECIMAL_COMMA',
    'DEFAULT_SPEC',
    'DIR_INTO',
    'DIR_UP',
    'DISCLOSURE',
    'GLAND_FEMALE',
    'GLAND_FEMALE_LABEL',
    'GLAND_MALE',
    'GLAND_MALE_LABEL',
    'KEY_ORING_GROOVE',
    'MID_SLAB',
    'MISS_SOLID',
    'MODE_FACE',
    'MODE_RADIAL',
    'NEED_CYLINDER',
    'NEED_SOLID',
    'ORING_GROOVE_KEYWORDS',
    'ORingGrooveSpec',
    'SEAL_FACE_LABEL',
    'SEAL_RADIAL_LABEL',
    'SEED_SPECS',
    'THROUGH_WALL',
    'TITLE_ORING_GROOVE',
    'UNCHANGED',
    'apply_oring_groove',
    'apply_oring_groove_to_window',
    'bad_centre_z_message',
    'bad_groove_dia_message',
    'bad_offset_message',
    'bad_seal_dia_message',
    'bind_oring_groove',
    'decimal_comma_message',
    'emit_oring_groove_call',
    'length_unit_label',
    'oring_groove_command_enabled',
    'oring_groove_disabled_reason',
    'parse_length_text',
    'parse_size_text',
    'preflight_oring_groove',
    'seed_face_offset_text',
    'seed_radial_texts',
    'spec_info_line',
    'validate_oring_groove_input',
)
