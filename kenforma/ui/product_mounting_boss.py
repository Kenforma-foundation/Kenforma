"""
kenforma.ui.product_mounting_boss
=================================
Ctrl+K Mounting Boss… — source adapter. No Qt.

Authors one ``part.mounting_boss`` on a named planar face through
the existing ``_replace_feature_source`` / ``run_after_edit`` seams.
Preview never cuts the live Part; preflight runs on
``copy.deepcopy`` of the evaluated Part.
"""

from __future__ import annotations

import copy
import keyword
import math
import re
from dataclasses import dataclass
from typing import Optional

from kenforma.ui._numeric_text import (
    decimal_comma_hint,
    normalize_numeric_text,
)
from kenforma.ui.feature_name import feature_name_message, names_in_use
from kenforma.ui.hole_emit import _last_part_line, replacement_span
from kenforma.ui.picking import Refusal
from kenforma.ui.product_extrude_conditions import (
    _bind_unit_expr,
    _canonical_length_name,
    current_source,
    document_length_unit,
    list_named_faces,
    window_is_assembly,
)
from kenforma.ui.rebuild_after_edit import roll_back_edit, run_after_edit
from kenforma.ui.sketch_emit import SourceEdit, _parse, _part_name
from kenforma.ui.source_undo import apply_replace_spans


KEY_MOUNTING_BOSS = 'mounting_boss'
TITLE_MOUNTING_BOSS = 'Mounting Boss…'
MOUNTING_BOSS_KEYWORDS = (
    'mounting boss', 'boss', 'fastening', 'plastic', 'fin', 'standoff',
)

ASSEMBLY_REFUSAL = 'Open a part document first.'
NEED_FACE = 'Run the part first.'
UNCHANGED = 'The feature was not added. The feature tree is unchanged.'
BAD_LENGTH = '{field} must be a positive number in {length_unit}.'
BAD_AT = (
    'Boss position must be two numbers in {length_unit} '
    '(U and V on the face).'
)
BAD_FINS = (
    'Fins must be a non-negative integer (for example 4).'
)
ID_NOT_SMALLER = (
    'Inner diameter must be smaller than the outer diameter.'
)
NO_FIT = (
    'The boss does not sit on {face} at ({u}, {v}) {length_unit}. '
    'Move it so the whole disk stays on the face.'
)
NEED_FRAMED_FACE = (
    '{face} is not a flat face a mounting boss can sit on.'
)
INVALID_FEATURE_NAME = 'A feature name must be a Python identifier.'
RESERVED_FEATURE_NAME = "A feature name cannot be 'part'."

DEFAULT_FINS = 4
AT_ORIGIN_PICK = 'pick'
AT_ORIGIN_CENTRE = 'face centre'
FACE_LABEL = '&Face'
FINS_LABEL = 'Fi&ns'
NAME_LABEL = 'Nam&e'
_SEED_MM = ('20', '20', '10', '5', '6', '4')
_SEED_INCH = ('0.8', '0.8', '0.4', '0.2', '0.24', '4')

_KERNEL_PREFIX = re.compile(
    r'^Part\.mounting_boss(?::|\([^)]*\))\s*', re.I)
_ERROR_CODE = re.compile(
    r'\b(NONPOSITIVE_OD|NONPOSITIVE_ID|NONPOSITIVE_HEIGHT|'
    r'ID_NOT_SMALLER|FINS_NOT_INT|FINS_NEGATIVE|NULL_FINS|'
    r'OFF_FACE|OVERHANGING|NOT_PLANAR|NO_FACE|NO_OCC|'
    r'NO_SOLID|NO_OUTLINE|DISJOINT)\b')


@dataclass(frozen=True)
class MountingBossSpec:
    """Validated Mounting Boss form. ``fins`` defaults to 4."""

    face: str
    at_u: float
    at_v: float
    od: float
    inner: float
    height: float
    fins: int
    length_unit: str
    name: Optional[str] = None


def length_unit_label(unit: str) -> str:
    """Python identifier for a displayed length unit (``in`` → ``inch``)."""
    return _canonical_length_name(unit)


def bad_length_message(field: str, length_unit: str) -> str:
    return BAD_LENGTH.format(
        field=field, length_unit=length_unit_label(length_unit),
    )


def bad_od_message(length_unit: str) -> str:
    return bad_length_message('Outer diameter', length_unit)


def bad_id_message(length_unit: str) -> str:
    return bad_length_message('Inner diameter', length_unit)


def bad_height_message(length_unit: str) -> str:
    return bad_length_message('Height', length_unit)


def bad_at_message(length_unit: str) -> str:
    return BAD_AT.format(length_unit=length_unit_label(length_unit))


def bad_fins_message() -> str:
    return BAD_FINS


def id_not_smaller_message() -> str:
    return ID_NOT_SMALLER


def off_face_message(spec: MountingBossSpec) -> str:
    """Why-and-remedy sentence when the boss disk misses the face."""
    return NO_FIT.format(
        u=_format_magnitude(spec.at_u),
        v=_format_magnitude(spec.at_v),
        length_unit=length_unit_label(spec.length_unit),
        face=spec.face,
    )


def not_planar_message(face: str) -> str:
    return NEED_FRAMED_FACE.format(face=face)


def echo_number_text(text) -> str:
    """Strip-only echo of typed text. Never the folded parse form."""
    return ('' if text is None else str(text)).strip()


def seed_size_texts(length_unit: str) -> tuple[str, str, str, str, str, str]:
    """``(at_u, at_v, od, id, height, fins)`` seeds. UI only, not stored."""
    if length_unit_label(length_unit) == 'inch':
        return _SEED_INCH
    from kenforma.ui._unit_seed import mm_seed_texts
    return mm_seed_texts(_SEED_MM, length_unit, counts=(5,))


def list_boss_faces(part) -> tuple[str, ...]:
    """Named faces on the part that a mounting boss can target."""
    return list_named_faces(part)


def _iter_selection_face_ids(selection):
    """Face identifiers from a ``FaceSelection`` (pick order, oldest first)."""
    try:
        items = list(selection)
    except TypeError:
        return
    for item in items:
        if isinstance(item, (tuple, list)) and len(item) >= 2:
            ident = str(item[1] or '').strip()
        else:
            ident = str(
                getattr(item, 'identifier', None) or item or '').strip()
        if ident:
            yield ident


def _selection_face_identifiers(window) -> tuple[str, ...]:
    """Live faces: ``window.selection`` in pick order, then private handles."""
    if window is None:
        return ()
    out = []
    seen = set()
    selection = getattr(window, 'selection', None)
    if selection is not None and not isinstance(selection, (str, bytes)):
        for ident in _iter_selection_face_ids(selection):
            if ident not in seen:
                seen.add(ident)
                out.append(ident)
    if out:
        return tuple(out)
    picked = str(
        getattr(window, '_selected_face_identifier', '') or '').strip()
    if picked:
        return (picked,)
    names = getattr(window, '_selected_face_identifiers', None) or ()
    for name in names:
        ident = str(name or '').strip()
        if ident and ident not in seen:
            seen.add(ident)
            out.append(ident)
    return tuple(out)


def seed_face_identifier(part, window=None, selected: str = '') -> str:
    """Combo start: the live selection when it is listed, else the first face."""
    faces = list(list_boss_faces(part))
    if not faces:
        return ''
    picked = str(selected or '').strip()
    if not picked:
        live = _selection_face_identifiers(window)
        for name in reversed(live):
            if name in faces:
                picked = name
                break
    if picked in faces:
        return picked
    return faces[0]


def _pick_world_point(window):
    """Last click in world metres, or ``None``."""
    if window is None:
        return None
    result = getattr(window, '_last_pick_result', None)
    point = getattr(result, 'point', None)
    if point is not None:
        try:
            return tuple(float(v) for v in point[:3])
        except (TypeError, ValueError):
            pass
    viewport = getattr(window, '_viewport', None)
    if viewport is None:
        return None
    result = getattr(viewport, '_last_pick_result', None)
    point = getattr(result, 'point', None)
    if point is None:
        gl = getattr(viewport, '_gl', None)
        result = getattr(gl, '_last_pick_result', None) if gl is not None else None
        point = getattr(result, 'point', None)
    if point is None:
        return None
    try:
        return tuple(float(v) for v in point[:3])
    except (TypeError, ValueError):
        return None


def _si_metres_to_unit(value_si: float, length_unit: str) -> float:
    from kenforma.units import cm, inch, meter, mm
    token = _canonical_length_name(length_unit)
    unit = {'mm': mm, 'inch': inch, 'cm': cm, 'meter': meter}.get(token, mm)
    return float((float(value_si) * meter).to(unit).magnitude)


def seed_at_texts(part, face: str, window, length_unit: str):
    """``(u, v, origin)`` in the kernel sketch-origin UV of ``face``.

    Origin is :data:`AT_ORIGIN_PICK` when the last click has a world
    point, otherwise :data:`AT_ORIGIN_CENTRE` (the named-face centroid
    mapped through ``face_uv_frame``). Empty strings when the face has
    no UV frame — the dialog then keeps the canned size seeds.
    """
    ident = str(face or '').strip()
    if not ident or part is None:
        return '', '', ''
    try:
        from kenforma.geometry.face_frame import named_face_frame
        from kenforma.geometry.mounting_boss import face_uv_frame, world_to_uv
        from kenforma.geometry.registry import FaceNotActiveError
    except ImportError:
        return '', '', ''
    try:
        uv_frame = face_uv_frame(part, ident)
    except FaceNotActiveError:
        return '', '', ''
    except Exception:
        uv_frame = None
    if uv_frame is None:
        return '', '', ''
    pick = _pick_world_point(window)
    if pick is not None:
        try:
            uv = world_to_uv(uv_frame, pick)
        except Exception:
            uv = None
        if uv is not None:
            u = _format_magnitude(_si_metres_to_unit(uv[0], length_unit))
            v = _format_magnitude(_si_metres_to_unit(uv[1], length_unit))
            return u, v, AT_ORIGIN_PICK
    centroid = None
    try:
        named = named_face_frame(part, ident)
    except FaceNotActiveError:
        named = None
    except Exception:
        named = None
    if named is not None:
        centroid = getattr(named, 'point', None)
    if centroid is None:
        return '', '', ''
    try:
        uv = world_to_uv(uv_frame, centroid)
    except Exception:
        return '', '', ''
    if uv is None:
        return '', '', ''
    u = _format_magnitude(_si_metres_to_unit(uv[0], length_unit))
    v = _format_magnitude(_si_metres_to_unit(uv[1], length_unit))
    return u, v, AT_ORIGIN_CENTRE


def mounting_boss_disabled_reason(window) -> str:
    """Grey-row sentence. Empty when the command can run."""
    if window is None:
        return NEED_FACE
    if window_is_assembly(window):
        return ASSEMBLY_REFUSAL
    part = getattr(window, '_last_part', None)
    if part is None or not list_boss_faces(part):
        return NEED_FACE
    return ''


def mounting_boss_command_enabled(window) -> bool:
    return not mounting_boss_disabled_reason(window)


def mounting_boss_name_error(name, part=None) -> str:
    """Duplicate, blank, non-identifier, or reserved ``part``. Empty if ok."""
    proposed = '' if name is None else str(name)
    message = feature_name_message(
        names_in_use(part), proposed, allow_blank=True,
    )
    if message:
        return message
    text = proposed.strip()
    if not text:
        return ''
    if not text.isidentifier() or keyword.iskeyword(text):
        return INVALID_FEATURE_NAME
    if text == 'part':
        return RESERVED_FEATURE_NAME
    return ''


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
    hint = decimal_comma_hint(original)
    if hint is not None:
        return None, hint
    value = None
    try:
        parsed = float(raw)
    except (TypeError, ValueError):
        parsed = None
    if parsed is not None and math.isfinite(parsed):
        value = parsed
    if value is not None:
        if positive and value <= 0.0:
            return None, bad_message
        return value, ''
    return None, bad_message


def parse_fins_text(text) -> tuple[Optional[int], str]:
    """Non-negative integer fin count. Empty means the API default (4)."""
    original = '' if text is None else str(text)
    raw = echo_number_text(original)
    if not raw:
        return DEFAULT_FINS, ''
    hint = decimal_comma_hint(original)
    if hint is not None:
        return None, hint
    if raw in ('True', 'False') or not re.fullmatch(r'[+-]?\d+', raw):
        return None, BAD_FINS
    try:
        value = int(raw)
    except (TypeError, ValueError):
        return None, BAD_FINS
    if value < 0:
        return None, BAD_FINS
    return value, ''


_CODE_TO_PLAIN = {
    'NONPOSITIVE_OD': bad_od_message('mm'),
    'NONPOSITIVE_ID': bad_id_message('mm'),
    'NONPOSITIVE_HEIGHT': bad_height_message('mm'),
    'ID_NOT_SMALLER': ID_NOT_SMALLER,
    'FINS_NOT_INT': BAD_FINS,
    'FINS_NEGATIVE': BAD_FINS,
    'NULL_FINS': BAD_FINS,
    'NO_FACE': NEED_FACE,
    'OFF_FACE': 'The boss does not sit on the face. Move it so the whole disk stays on the face.',
    'OVERHANGING': 'The boss does not sit on the face. Move it so the whole disk stays on the face.',
    'NOT_PLANAR': 'That is not a flat face a mounting boss can sit on.',
    'NO_OCC': UNCHANGED,
    'NO_SOLID': UNCHANGED,
    'NO_OUTLINE': 'The face outline cannot be resolved.',
    'DISJOINT': UNCHANGED,
}


def plain_error_text(text: str, *, length_unit: str = 'mm') -> str:
    """Strip kernel prefixes and error-code tokens from a note."""
    raw = '' if text is None else str(text).strip()
    if not raw:
        return UNCHANGED
    raw = _KERNEL_PREFIX.sub('', raw).strip() or raw
    if raw in _CODE_TO_PLAIN:
        mapped = _CODE_TO_PLAIN[raw]
        if raw == 'NONPOSITIVE_OD':
            return bad_od_message(length_unit)
        if raw == 'NONPOSITIVE_ID':
            return bad_id_message(length_unit)
        if raw == 'NONPOSITIVE_HEIGHT':
            return bad_height_message(length_unit)
        return mapped
    raw = _ERROR_CODE.sub(
        lambda m: _CODE_TO_PLAIN.get(m.group(1), ''), raw).strip()
    raw = _KERNEL_PREFIX.sub('', raw).strip() or raw
    if raw.startswith('Part.mounting_boss'):
        raw = raw.split(':', 1)[-1].strip() or raw
    return raw or UNCHANGED


def mounting_boss_refusal_strings(length_unit: str = 'mm') -> tuple[str, ...]:
    """Every live and apply refusal string the dialog can show."""
    from kenforma.ui._numeric_text import decimal_comma_hint as _hint
    comma = _hint('2,5') or 'Use a point for decimals: 2.5, not 2,5.'
    return (
        ASSEMBLY_REFUSAL,
        UNCHANGED,
        NEED_FACE,
        RESERVED_FEATURE_NAME,
        INVALID_FEATURE_NAME,
        comma,
        ID_NOT_SMALLER,
        BAD_FINS,
        bad_od_message(length_unit),
        bad_id_message(length_unit),
        bad_height_message(length_unit),
        bad_at_message(length_unit),
        NO_FIT.format(
            u='500', v='500',
            length_unit=length_unit_label(length_unit),
            face='Pad.top',
        ),
        NEED_FRAMED_FACE.format(face='Pad.side_0'),
    )


def validate_mounting_boss_input(
    *,
    face: str,
    at_u_text: str,
    at_v_text: str,
    od_text: str,
    id_text: str,
    height_text: str,
    fins_text: str = '4',
    name: str = '',
    length_unit: str = 'mm',
    part=None,
) -> tuple[Optional[MountingBossSpec], str, str]:
    """``(spec, error, field)``. ``field`` is face/at/od/id/height/fins/name."""
    ident = str(face or '').strip()
    faces = list_boss_faces(part)
    if not ident or (part is not None and ident not in faces):
        return None, NEED_FACE, 'face'
    unit = length_unit or 'mm'
    at_u, at_u_error = parse_length_text(
        at_u_text, positive=False, empty_ok=False,
        bad_message=bad_at_message(unit),
    )
    if at_u_error:
        return None, at_u_error, 'at'
    at_v, at_v_error = parse_length_text(
        at_v_text, positive=False, empty_ok=False,
        bad_message=bad_at_message(unit),
    )
    if at_v_error:
        return None, at_v_error, 'at'
    od, od_error = parse_length_text(
        od_text, positive=True, empty_ok=False,
        bad_message=bad_od_message(unit),
    )
    if od_error:
        return None, od_error, 'od'
    inner, id_error = parse_length_text(
        id_text, positive=True, empty_ok=False,
        bad_message=bad_id_message(unit),
    )
    if id_error:
        return None, id_error, 'id'
    height, height_error = parse_length_text(
        height_text, positive=True, empty_ok=False,
        bad_message=bad_height_message(unit),
    )
    if height_error:
        return None, height_error, 'height'
    if inner is not None and od is not None and inner >= od:
        return None, ID_NOT_SMALLER, 'id'
    fins, fins_error = parse_fins_text(fins_text)
    if fins_error:
        return None, fins_error, 'fins'
    clash = mounting_boss_name_error(name, part)
    if clash:
        return None, clash, 'name'
    spec = MountingBossSpec(
        face=ident,
        at_u=float(at_u),
        at_v=float(at_v),
        od=float(od),
        inner=float(inner),
        height=float(height),
        fins=int(fins if fins is not None else DEFAULT_FINS),
        length_unit=unit,
        name=(str(name).strip() or None),
    )
    return spec, '', ''


def preflight_mounting_boss(part, spec: MountingBossSpec) -> str:
    """Run the exact ``Part.mounting_boss`` on a deepcopy. Empty when safe."""
    if part is None or spec is None:
        return UNCHANGED
    try:
        clone = copy.deepcopy(part)
        _call_mounting_boss_on_part(clone, spec)
    except Exception as exc:
        return _map_kernel_preflight(spec, _exception_message(exc))
    return ''


def format_mounting_boss_call(
    spec: MountingBossSpec,
    *,
    host: str = 'part',
    length_unit: str = '',
) -> str:
    """One ``part.mounting_boss`` statement.

    Face is ``host.named_face(...)``. ``at``, ``od``, ``id`` and
    ``height`` are positional. ``fins=`` is omitted at the default
    of 4. ``name=`` only when set.
    """
    unit = _unit_expr(length_unit or spec.length_unit)
    at = (
        f'({_format_magnitude(spec.at_u)} * {unit}, '
        f'{_format_magnitude(spec.at_v)} * {unit})'
    )
    parts = [
        f'{host}.named_face({spec.face!r})',
        at,
        f'{_format_magnitude(spec.od)} * {unit}',
        f'{_format_magnitude(spec.inner)} * {unit}',
        f'{_format_magnitude(spec.height)} * {unit}',
    ]
    if int(spec.fins) != DEFAULT_FINS:
        parts.append(f'fins={int(spec.fins)}')
    if spec.name:
        parts.append(f'name={spec.name!r}')
    return f'{host}.mounting_boss({", ".join(parts)})'


def apply_mounting_boss(
    source: str,
    spec: MountingBossSpec,
    *,
    part=None,
) -> 'SourceEdit | Refusal':
    """Insert one mounting-boss call after the last part line."""
    original = source
    clash = mounting_boss_name_error(spec.name or '', part)
    if clash:
        return _refuse(clash)
    pre = preflight_mounting_boss(part, spec)
    if pre:
        return _refuse(pre, length_unit=spec.length_unit)
    tree = _parse(source)
    if isinstance(tree, Refusal):
        return tree
    owner = _part_name(tree) or 'part'
    unit = spec.length_unit or document_length_unit(original, part)
    unit_expr = _canonical_length_name(unit)
    text = original
    bound = _bind_unit_expr(text, tree, unit_expr)
    if isinstance(bound, Refusal):
        return bound
    text, tree, unit_expr = bound
    call = format_mounting_boss_call(
        spec, host=owner, length_unit=unit_expr)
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
        summary=f'Mounting Boss {spec.face}',
        base=original,
    )


def apply_mounting_boss_to_window(
    window, spec: MountingBossSpec,
) -> 'SourceEdit | Refusal':
    """One ``_replace_feature_source`` write, then rerun."""
    if window_is_assembly(window):
        refused = _refuse(ASSEMBLY_REFUSAL)
        _show_window_error(window, refused)
        return refused
    source = current_source(window)
    part = getattr(window, '_last_part', None)
    edit = apply_mounting_boss(source, spec, part=part)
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


def bind_mounting_boss(window):
    """Zero-arg palette trigger. Imports the dialog only when fired."""

    def _run():
        from kenforma.ui.product_mounting_boss_dialog import (
            open_mounting_boss_dialog,
        )
        open_mounting_boss_dialog(window)
    return _run


def _unit_expr(length_unit: str) -> str:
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


def _call_mounting_boss_on_part(part, spec: MountingBossSpec) -> None:
    unit = spec.length_unit
    kwargs = {'fins': int(spec.fins)}
    if spec.name:
        kwargs['name'] = spec.name
    at = (_quantity(spec.at_u, unit), _quantity(spec.at_v, unit))
    part.mounting_boss(
        spec.face,
        at,
        _quantity(spec.od, unit),
        _quantity(spec.inner, unit),
        _quantity(spec.height, unit),
        **kwargs,
    )


def _exception_message(exc) -> str:
    text = '' if exc is None else str(exc).strip()
    return text or UNCHANGED


def _map_kernel_preflight(spec: MountingBossSpec, text: str) -> str:
    """Replace kernel sentences with why-and-remedy plain copy."""
    unit = spec.length_unit
    plain = plain_error_text(text, length_unit=unit)
    lowered = (text or '').lower()
    if 'not a planar face' in lowered or 'not planar' in lowered:
        return not_planar_message(spec.face)
    if 'overhangs face' in lowered or 'at= is off face' in lowered:
        return off_face_message(spec)
    if 'must be smaller than od' in lowered or 'smaller than od' in lowered:
        return ID_NOT_SMALLER
    if 'positive outer diameter' in lowered:
        return bad_od_message(unit)
    if 'positive inner diameter' in lowered:
        return bad_id_message(unit)
    if 'positive height' in lowered:
        return bad_height_message(unit)
    if 'non-negative integer' in lowered or 'produced no fin' in lowered:
        return BAD_FINS
    if 'face=...' in lowered and 'is required' in lowered:
        return NEED_FACE
    return plain_error_text(plain, length_unit=unit)


def _refuse(message: str, *, length_unit: str = 'mm') -> Refusal:
    return Refusal(plain_error_text(message, length_unit=length_unit) or UNCHANGED)


def _show_window_error(window, refused: Refusal) -> None:
    bar = getattr(window, '_statusbar', None)
    show = getattr(bar, 'show_error', None)
    if callable(show):
        show(plain_error_text(str(refused)))


__all__ = (
    'ASSEMBLY_REFUSAL',
    'AT_ORIGIN_CENTRE',
    'AT_ORIGIN_PICK',
    'FACE_LABEL',
    'FINS_LABEL',
    'NAME_LABEL',
    'BAD_FINS',
    'DEFAULT_FINS',
    'ID_NOT_SMALLER',
    'INVALID_FEATURE_NAME',
    'KEY_MOUNTING_BOSS',
    'MOUNTING_BOSS_KEYWORDS',
    'NEED_FACE',
    'RESERVED_FEATURE_NAME',
    'TITLE_MOUNTING_BOSS',
    'UNCHANGED',
    'MountingBossSpec',
    'apply_mounting_boss',
    'apply_mounting_boss_to_window',
    'bad_at_message',
    'bad_fins_message',
    'bad_height_message',
    'bad_id_message',
    'bad_od_message',
    'bind_mounting_boss',
    'echo_number_text',
    'format_mounting_boss_call',
    'id_not_smaller_message',
    'list_boss_faces',
    'mounting_boss_command_enabled',
    'mounting_boss_disabled_reason',
    'mounting_boss_refusal_strings',
    'parse_fins_text',
    'parse_length_text',
    'plain_error_text',
    'preflight_mounting_boss',
    'seed_at_texts',
    'seed_face_identifier',
    'seed_size_texts',
    'validate_mounting_boss_input',
)
