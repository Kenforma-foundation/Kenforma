"""
kenforma.ui.product_cosmetic_thread
===================================
Ctrl+K Cosmetic Thread… — source adapter. No Qt.

Tags an existing cylindrical face with ``part.cosmetic_thread``. The
solid does not change. Modelled ``Part.thread`` is out of scope.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from decimal import Decimal, ROUND_DOWN
from typing import Optional

from kenforma.geometry.face_frame import named_face_frame
from kenforma.geometry.registry import FaceNotActiveError
from kenforma.thread import thread_spec as lookup_thread_spec
from kenforma.ui._numeric_text import (
    decimal_comma_hint,
    decimal_comma_pointed,
    normalize_numeric_text,
)
from kenforma.ui.hole_emit import _last_part_line, replacement_span
from kenforma.ui.picking import Refusal
from kenforma.ui.product_extrude_conditions import (
    _bind_unit_expr,
    _canonical_length_name,
    current_source,
    document_length_unit,
    list_named_faces,
    parse_finite,
    window_is_assembly,
)
from kenforma.ui.rebuild_after_edit import roll_back_edit, run_after_edit
from kenforma.ui.sketch_emit import SourceEdit, _parse, _part_name
from kenforma.ui.source_undo import apply_replace_spans


KEY_COSMETIC_THREAD = 'cosmetic_thread'
TITLE_COSMETIC_THREAD = 'Cosmetic Thread…'
COSMETIC_THREAD_KEYWORDS = (
    'thread', 'cosmetic', 'tap', 'metric', 'unc', 'unf',
)
SEED_SPECS = (
    'M3x0.5', 'M4x0.7', 'M5x0.8', 'M6x1', 'M8x1.25', 'M10x1.5',
    '1/4-20', '5/16-18', '3/8-16',
)
HAND_RIGHT = 'right'
HAND_LEFT = 'left'

ASSEMBLY_REFUSAL = (
    'Cosmetic Thread works on a part. Open a part document first.'
)
NEED_CYLINDER = (
    'Cosmetic Thread needs a cylindrical face. '
    'Run the part with a hole or boss first.'
)
ALREADY_THREADED = (
    'Already threaded — remove the existing thread first.'
)
DISCLOSURE = (
    'Cosmetic: tags the face for drawings and STEP; '
    'no helical geometry is modelled or shown.'
)
UNCHANGED = 'The feature tree is unchanged.'
UNKNOWN_SPEC = 'Unknown thread spec {text}. Try M6x1 or 1/4-20.'
BAD_DEPTH = (
    'Depth must be a positive number in {length_unit}, or empty for Through.'
)
DEPTH_TOO_LONG = (
    'Depth must be at most {max_depth} {length_unit} '
    '(the length of {face}), or empty for Through.'
)
DECIMAL_COMMA = 'Use a point for decimals: {pointed}, not {text}.'
MISFIT_WARNING = (
    '{spec} does not fit this face (Ø {face_mm:.2f} mm). OK still applies it.'
)
FIT_INFO = (
    'Face Ø {face_mm:.2f} mm · {canonical} major Ø {major_mm:.2f} mm'
)

_INCH_TO_M = 0.0254
_MM_PER_M = 1000.0
_DEPTH_EPS = 1e-9
_SI_PER_UNIT = {
    'mm': 0.001,
    'cm': 0.01,
    'meter': 1.0,
    'inch': 0.0254,
}


@dataclass(frozen=True)
class ThreadCandidate:
    """One cylindrical named face the dialog can tag."""

    identifier: str
    enabled: bool
    tooltip: str
    radius_si: float
    internal: bool


@dataclass(frozen=True)
class CosmeticThreadSpec:
    """Validated Cosmetic Thread form. ``depth`` is None for Through."""

    face: str
    spec: str
    depth: Optional[float]
    hand: str
    length_unit: str


def length_unit_label(unit: str) -> str:
    """Python identifier for a displayed length unit (``in`` → ``inch``)."""
    return _canonical_length_name(unit)


def unknown_spec_message(text: str) -> str:
    return UNKNOWN_SPEC.format(text=text)


def bad_depth_message(length_unit: str) -> str:
    return BAD_DEPTH.format(length_unit=length_unit_label(length_unit))


def depth_too_long_message(
    max_depth: float, length_unit: str, face: str,
) -> str:
    return DEPTH_TOO_LONG.format(
        max_depth=_display_magnitude(max_depth),
        length_unit=length_unit_label(length_unit),
        face=face,
    )


def decimal_comma_message(text: str) -> str:
    hint = decimal_comma_hint(text)
    if hint is not None:
        return hint
    original = '' if text is None else str(text)
    pointed = original.replace(',', '.')
    return DECIMAL_COMMA.format(pointed=pointed, text=original)


def misfit_warning_message(spec: str, face_mm: float) -> str:
    return MISFIT_WARNING.format(spec=spec, face_mm=face_mm)


def fit_info_message(face_mm: float, canonical: str, major_mm: float) -> str:
    return FIT_INFO.format(
        face_mm=face_mm, canonical=canonical, major_mm=major_mm)


def cosmetic_thread_disabled_reason(window) -> str:
    """Grey-row sentence. Empty when the command can run."""
    if window is None:
        return NEED_CYLINDER
    if window_is_assembly(window):
        return ASSEMBLY_REFUSAL
    part = getattr(window, '_last_part', None)
    if part is None or not list_thread_candidates(part):
        return NEED_CYLINDER
    return ''


def cosmetic_thread_command_enabled(window) -> bool:
    return not cosmetic_thread_disabled_reason(window)


def list_thread_candidates(part) -> tuple[ThreadCandidate, ...]:
    """Cylindrical named faces. Already-threaded owners stay listed."""
    rows: list[ThreadCandidate] = []
    for ident in list_named_faces(part):
        try:
            frame = named_face_frame(part, ident)
        except FaceNotActiveError:
            continue
        if frame is None or not getattr(frame, 'is_cylinder', False):
            continue
        radius = float(getattr(frame, 'radius', 0.0) or 0.0)
        existing = _owner_thread_spec(part, ident)
        disabled = bool(existing)
        rows.append(ThreadCandidate(
            identifier=ident,
            enabled=not disabled,
            tooltip=ALREADY_THREADED if disabled else '',
            radius_si=radius,
            internal=_face_is_internal(part, ident, frame),
        ))
    return tuple(rows)


def face_diameter_mm(radius_si: float) -> float:
    return 2.0 * float(radius_si) * _MM_PER_M


def nearest_seed_spec(
    face_mm: float, *, internal: bool = False, length_unit: str = 'mm',
) -> str:
    """SEED_SPECS entry closest to ``face_mm``.

    Bosses (external) compare major diameter across the seed list.
    Holes compare tap-drill diameter. Millimetre documents search
    metric seeds so Ø5.0 → M6x1, Ø6.8 → M8x1.25, Ø8.5 → M10x1.5.
    Inch documents prefer UN seeds so a #7 (Ø5.105 mm) hole → 1/4-20.
    """
    prefer_un = length_unit_label(length_unit) == 'inch'
    best = '1/4-20' if (internal and prefer_un) else 'M6x1'
    best_dist = None
    for seed in SEED_SPECS:
        if internal:
            is_metric = seed.startswith('M')
            if prefer_un and is_metric:
                continue
            if not prefer_un and not is_metric:
                continue
        resolved, error = parse_spec_text(seed)
        if error or resolved is None:
            continue
        if internal:
            target = float(resolved.tap_drill_mm)
        else:
            target = float(resolved.major_dia) * 25.4
        dist = abs(target - float(face_mm))
        if best_dist is None or dist < best_dist:
            best_dist = dist
            best = seed
    return best


def parse_depth_text(text, length_unit: str) -> tuple[Optional[float], str]:
    """``(None, '')`` is Through. A refusal string is the second item."""
    original = '' if text is None else str(text)
    raw = normalize_numeric_text(text)
    if not raw:
        return None, ''
    value = parse_finite(raw, positive=True)
    if value is None:
        pointed = decimal_comma_pointed(raw)
        if pointed is not None and parse_finite(pointed, positive=True) is not None:
            return None, decimal_comma_message(original)
        return None, bad_depth_message(length_unit)
    return value, ''


def parse_spec_text(text: str):
    """Resolved thread spec, or a refusal message."""
    raw = '' if text is None else str(text).strip()
    if not raw:
        return None, unknown_spec_message(text if text is not None else '')
    try:
        return lookup_thread_spec(raw), ''
    except ValueError:
        return None, unknown_spec_message(raw)


def validate_cosmetic_thread_input(
    *,
    face: str,
    spec_text: str,
    depth_text: str,
    hand: str,
    length_unit: str,
    part=None,
) -> tuple[Optional[CosmeticThreadSpec], str, str, str]:
    """``(spec, error, field, warning)``. ``field`` is spec/depth/face."""
    ident = str(face or '').strip()
    if not ident:
        return None, NEED_CYLINDER, 'face', ''
    resolved, spec_error = parse_spec_text(spec_text)
    if spec_error:
        return None, spec_error, 'spec', ''
    depth, depth_error = parse_depth_text(depth_text, length_unit)
    if depth_error:
        return None, depth_error, 'depth', ''
    hand_token = HAND_LEFT if str(hand or '').strip().lower() == HAND_LEFT else (
        HAND_RIGHT)
    if part is not None:
        by_id = {row.identifier: row for row in list_thread_candidates(part)}
        row = by_id.get(ident)
        if row is None:
            return None, NEED_CYLINDER, 'face', ''
        if not row.enabled:
            return None, ALREADY_THREADED, 'face', ''
        if depth is not None:
            too_long = _depth_exceeds_face(part, ident, depth, length_unit)
            if too_long:
                return None, too_long, 'depth', ''
    spec = CosmeticThreadSpec(
        face=ident,
        spec=str(spec_text).strip(),
        depth=depth,
        hand=hand_token,
        length_unit=length_unit or 'mm',
    )
    warning = ''
    if part is not None and resolved is not None:
        warning = thread_fit_line(part, ident, spec.spec, resolved)[1]
    return spec, '', '', warning


def thread_fit_line(part, ident: str, spec_text: str, resolved=None
                    ) -> tuple[str, str]:
    """``(info, warning)``. Warning is empty when the spec fits."""
    try:
        frame = named_face_frame(part, ident)
    except FaceNotActiveError:
        return '', ''
    if frame is None or not getattr(frame, 'is_cylinder', False):
        return '', ''
    if resolved is None:
        resolved, error = parse_spec_text(spec_text)
        if error or resolved is None:
            return '', ''
    face_mm = face_diameter_mm(float(frame.radius or 0.0))
    info = fit_info_message(
        face_mm, resolved.name, float(resolved.major_dia) * 25.4)
    internal = _face_is_internal(part, ident, frame)
    if cosmetic_thread_fits(
            resolved, 2.0 * float(frame.radius or 0.0), internal=internal):
        return info, ''
    return info, misfit_warning_message(spec_text, face_mm)


def cosmetic_thread_fits(resolved, face_dia_si: float, *, internal: bool
                         ) -> bool:
    """Same 2% rule as ``Part.cosmetic_thread``."""
    if face_dia_si <= 0.0:
        return False
    limit = 0.02 * face_dia_si
    if internal:
        minor = float(resolved.minor_dia) * _INCH_TO_M
        tap = float(resolved.tap_drill) * _INCH_TO_M
        return (
            abs(minor - face_dia_si) <= limit
            or abs(tap - face_dia_si) <= limit
        )
    major = float(resolved.major_dia) * _INCH_TO_M
    return abs(major - face_dia_si) <= limit


def emit_cosmetic_thread_call(
    host: str,
    face: str,
    spec: str,
    *,
    depth: Optional[float] = None,
    hand: str = HAND_RIGHT,
    length_unit: str = 'mm',
) -> str:
    """One ``part.cosmetic_thread(...)`` statement. Right-hand omits hand=.

    ``length_unit`` is a document token (``in`` / ``m``) or an already
    bound expression (``inch`` / ``u.inch``). Display tokens are
    canonicalized so ``in`` is never emitted as a keyword.
    """
    parts = [f'{face!r}', f'spec={spec!r}']
    if depth is not None:
        parts.append(
            f'depth={_format_magnitude(depth)} * {_unit_expr(length_unit)}')
    if hand and hand != HAND_RIGHT:
        parts.append(f'hand={hand!r}')
    return f'{host}.cosmetic_thread({", ".join(parts)})'


def apply_cosmetic_thread(
    source: str,
    spec: CosmeticThreadSpec,
    *,
    part=None,
) -> 'SourceEdit | Refusal':
    """Insert one cosmetic-thread call after the last part line."""
    original = source
    checked, error, _field, _warning = validate_cosmetic_thread_input(
        face=spec.face,
        spec_text=spec.spec,
        depth_text='' if spec.depth is None else _format_magnitude(spec.depth),
        hand=spec.hand,
        length_unit=spec.length_unit,
        part=part,
    )
    if error:
        return Refusal(error, UNCHANGED)
    spec = checked or spec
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
    call = emit_cosmetic_thread_call(
        owner,
        spec.face,
        spec.spec,
        depth=spec.depth,
        hand=spec.hand,
        length_unit=unit_expr,
    )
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
        summary=f'Cosmetic thread {spec.spec}',
        base=original,
    )


def apply_cosmetic_thread_to_window(
    window, spec: CosmeticThreadSpec,
) -> 'SourceEdit | Refusal':
    """One ``_replace_feature_source`` write, then rerun. Roll back on fail."""
    if window_is_assembly(window):
        refused = Refusal(ASSEMBLY_REFUSAL, UNCHANGED)
        _show_window_error(window, refused)
        return refused
    source = current_source(window)
    part = getattr(window, '_last_part', None)
    edit = apply_cosmetic_thread(source, spec, part=part)
    if isinstance(edit, Refusal):
        _show_window_error(window, edit)
        return edit
    prior_dirty = bool(getattr(window, '_dirty', False))
    wrote = False
    replace_fn = getattr(window, '_replace_feature_source', None)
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
            span = replacement_span(source, edit.text)
            if span is not None:
                stack = getattr(window, '_feature_source_undo', lambda: None)()
                apply_replace_spans(
                    writer, [span], label=edit.summary, source_undo=stack)
                wrote = True
        elif editor is not None and hasattr(editor, 'setText'):
            editor.setText(edit.text)
            wrote = True
    go = getattr(getattr(window, '_editor', None), 'go_to_line', None)
    if callable(go) and edit.call_line:
        go(edit.call_line)
    if hasattr(window, '_dirty'):
        window._dirty = True
    update = getattr(window, '_update_title', None)
    if callable(update):
        update()
    outcome = run_after_edit(window)
    if outcome.should_roll_back:
        if wrote:
            try:
                signal = getattr(window, 'run_result_ready', None)
                real = callable(getattr(signal, 'connect', None))
                roll_back_edit(
                    window, source, edit.text,
                    prior_dirty=prior_dirty, rebuild=real)
            except Exception:
                pass
        refused = Refusal(UNCHANGED, outcome.message)
        _show_window_error(window, refused)
        return refused
    return edit


def bind_cosmetic_thread(window):
    """Zero-arg palette trigger. Imports the dialog only when fired."""

    def _run():
        from kenforma.ui.product_cosmetic_thread_dialog import (
            open_cosmetic_thread_dialog,
        )
        open_cosmetic_thread_dialog(window)
    return _run


def _unit_expr(length_unit: str) -> str:
    raw = (length_unit or 'mm').strip() or 'mm'
    if '.' in raw:
        return raw
    return _canonical_length_name(raw)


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


def _display_magnitude(value) -> str:
    """Three decimal places, truncated toward zero (safe side of a maximum)."""
    number = float(value)
    if not math.isfinite(number):
        return repr(number)
    if number == 0.0:
        return '0'
    shown = Decimal(repr(number)).quantize(
        Decimal('0.001'), rounding=ROUND_DOWN,
    )
    text = format(shown, 'f')
    if '.' in text:
        text = text.rstrip('0').rstrip('.')
    return text


def _si_per_unit(length_unit: str) -> float:
    return _SI_PER_UNIT.get(length_unit_label(length_unit), 0.001)


def _depth_to_si(depth: float, length_unit: str) -> Optional[float]:
    try:
        return float(depth) * _si_per_unit(length_unit)
    except (TypeError, ValueError):
        return None


def _si_to_document(si_meters: float, length_unit: str) -> float:
    factor = _si_per_unit(length_unit)
    if factor <= 0.0:
        return float(si_meters)
    return float(si_meters) / factor


def _face_length_si(part, ident: str) -> Optional[float]:
    getter = getattr(part, 'named_face', None)
    if not callable(getter):
        return None
    try:
        face = getter(ident)
    except Exception:
        return None
    node = _owner_node(part, ident)
    fn = getattr(part, '_cosmetic_face_length_si', None)
    if callable(fn) and node is not None:
        try:
            length = fn(face, node)
        except Exception:
            length = None
        if length is not None:
            try:
                value = float(length)
            except (TypeError, ValueError):
                value = None
            if value is not None and value > 0.0:
                return value
    params = getattr(node, 'params', None) or {}
    raw = params.get('depth_si')
    if raw is None:
        return None
    try:
        length = float(raw)
    except (TypeError, ValueError):
        return None
    return length if length > 0.0 else None


def _depth_exceeds_face(part, ident: str, depth: float, length_unit: str
                        ) -> str:
    face_len = _face_length_si(part, ident)
    if face_len is None:
        return ''
    depth_si = _depth_to_si(depth, length_unit)
    if depth_si is None:
        return ''
    if depth_si > face_len + _DEPTH_EPS:
        return depth_too_long_message(
            _si_to_document(face_len, length_unit), length_unit, ident)
    return ''


def _owner_node(part, ident: str):
    getter = getattr(part, 'named_face', None)
    if not callable(getter):
        return None
    try:
        face = getter(ident)
    except Exception:
        return None
    created = getattr(face, 'created_by', None)
    resolve = getattr(part, 'get_feature', None)
    if not created or not callable(resolve):
        return None
    try:
        return resolve(created)
    except Exception:
        return None


def _owner_thread_spec(part, ident: str):
    node = _owner_node(part, ident)
    params = getattr(node, 'params', None) or {}
    return params.get('thread_spec') or params.get('thread_spec_authored')


def _face_is_internal(part, ident: str, frame) -> bool:
    face_get = getattr(part, 'named_face', None)
    node = _owner_node(part, ident)
    fn = getattr(part, '_cosmetic_thread_is_internal', None)
    if not callable(face_get) or not callable(fn) or node is None:
        return False
    try:
        face = face_get(ident)
        return bool(fn(face, node, frame, label=ident))
    except Exception:
        return False


def _show_window_error(window, refused: Refusal) -> None:
    bar = getattr(window, '_statusbar', None)
    show = getattr(bar, 'show_error', None)
    if callable(show):
        show(str(refused))


__all__ = (
    'ALREADY_THREADED',
    'ASSEMBLY_REFUSAL',
    'COSMETIC_THREAD_KEYWORDS',
    'CosmeticThreadSpec',
    'DECIMAL_COMMA',
    'DEPTH_TOO_LONG',
    'DISCLOSURE',
    'HAND_LEFT',
    'HAND_RIGHT',
    'KEY_COSMETIC_THREAD',
    'NEED_CYLINDER',
    'SEED_SPECS',
    'TITLE_COSMETIC_THREAD',
    'ThreadCandidate',
    'UNCHANGED',
    'apply_cosmetic_thread',
    'apply_cosmetic_thread_to_window',
    'bad_depth_message',
    'bind_cosmetic_thread',
    'cosmetic_thread_command_enabled',
    'cosmetic_thread_disabled_reason',
    'cosmetic_thread_fits',
    'decimal_comma_message',
    'depth_too_long_message',
    'emit_cosmetic_thread_call',
    'face_diameter_mm',
    'fit_info_message',
    'length_unit_label',
    'list_thread_candidates',
    'misfit_warning_message',
    'nearest_seed_spec',
    'parse_depth_text',
    'parse_spec_text',
    'thread_fit_line',
    'unknown_spec_message',
    'validate_cosmetic_thread_input',
)
