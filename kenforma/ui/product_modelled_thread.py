"""
kenforma.ui.product_modelled_thread
===================================
Ctrl+K Modelled Thread… — candidates, preflight, source emit. No Qt.

Writes one ``part.thread(...)`` after the last part line through the
existing ``_replace_feature_source`` / ``_run_now_after_edit`` seams.
Preflight is :func:`kenforma.part.thread.validate_host` (read-only).
v1 is right-hand only and has no runout.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from typing import Optional

from kenforma.ui._numeric_text import decimal_comma_hint, normalize_numeric_text
from kenforma.ui.hole_emit import _last_part_line
from kenforma.ui.picking import Refusal
from kenforma.ui.product_extrude_conditions import (
    _canonical_length_name,
    shown_length_unit,
    current_source,
    document_length_unit,
    list_named_faces,
    window_is_assembly,
    _show_window_error,
)
from kenforma.ui.rebuild_after_edit import roll_back_edit, run_after_edit
from kenforma.ui.sketch_emit import SourceEdit, _join, _parse, _part_name


KEY_MODELLED_THREAD = 'modelled_thread'
TITLE_MODELLED_THREAD = 'Modelled Thread…'
MODELLED_THREAD_KEYWORDS = (
    'thread', 'helix', 'helical', 'modelled', 'metric', 'unc',
)

ASSEMBLY_REFUSAL = (
    'Modelled Thread works on a part. Open a part document first.'
)
NEED_CYLINDER = (
    'Modelled Thread needs a cylindrical face. '
    'Run the part with a hole or boss first.'
)
DISCLOSURE = (
    'Modelled: cuts or adds a real helical V-thread. Right-hand only, '
    'no runout. The viewport shows the body after the run; no helix preview.'
)
COSMETIC_VS_GEOMETRY_TIP = (
    'Modelled Thread cuts or adds real helical geometry on a circular '
    'edge. Cosmetic Thread only stamps a specification on a cylinder and '
    'does not change the solid. v1 is right-hand only and has no runout. '
    'Length and offset use the document length unit.'
)
SEED_SPECS = (
    'M3x0.5', 'M4x0.7', 'M5x0.8', 'M6x1', 'M8x1.25', 'M10x1.5',
    '1/4-20', '5/16-18', '3/8-16',
)
METHODS = ('cut', 'extrude')
DEFAULT_METHOD = 'cut'
DEFAULT_FEATURE_NAME = 'Thread'
UNCHANGED = 'The modelled thread was not written.'
NO_PART = 'This file has no top-level Part binding.'
REPLACE_FAILED = 'Could not write the modelled thread into the file.'
UNKNOWN_SPEC = 'Unknown thread spec {text}. Try M6x1 or 1/4-20.'
BAD_LENGTH = 'Length must be a positive number in {length_unit}.'
BAD_OFFSET = 'Offset must be 0 or a positive number in {length_unit}.'
DECIMAL_COMMA = 'Use a point for decimals: {pointed}, not {text}.'
SPAN_TOO_LONG = (
    'Length plus offset must fit the cylinder '
    '({need} {length_unit} > {span} {length_unit}).'
)
FIT_INFO = (
    'Face Ø {face_mm:.2f} mm · {canonical} major Ø {major_mm:.2f} mm'
)

DEFAULT_LENGTH_BY_UNIT = {
    'mm': 10.0,
    'cm': 1.0,
    'm': 0.01,
    'meter': 0.01,
    'um': 10000.0,
    'inch': 0.4,
    'in': 0.4,
}

_SI_PER_UNIT = {
    'mm': 0.001,
    'cm': 0.01,
    'm': 1.0,
    'meter': 1.0,
    'inch': 0.0254,
    'in': 0.0254,
    'um': 1e-6,
}
_MM_PER_UNIT = {
    'mm': 1.0,
    'cm': 10.0,
    'meter': 1000.0,
    'inch': 25.4,
    'um': 0.001,
}
_SUBTRACTIVE_KINDS = frozenset({
    'cut_extrude', 'cut_revolve', 'cut_sweep', 'hole', 'thread_hole',
    'difference',
})
_SPAN_MM = re.compile(r'\(([0-9.]+) mm > ([0-9.]+) mm\)')


@dataclass(frozen=True)
class ThreadDraft:
    """One modelled-thread form, in document length units."""

    selector: str
    spec: str
    length: object
    method: str
    offset: object = 0
    name: str = ''
    length_unit: str = 'mm'


def length_unit_label(unit: str) -> str:
    """Python identifier for a displayed length unit (``in`` → ``inch``)."""
    return _canonical_length_name(unit)


def unknown_spec_message(text: str) -> str:
    return UNKNOWN_SPEC.format(text=text)


def bad_length_message(length_unit: str) -> str:
    return BAD_LENGTH.format(length_unit=shown_length_unit(length_unit))


def bad_offset_message(length_unit: str) -> str:
    return BAD_OFFSET.format(length_unit=shown_length_unit(length_unit))


def decimal_comma_message(text: str) -> str:
    hint = decimal_comma_hint(text)
    if hint is not None:
        return hint
    pointed = normalize_numeric_text(text).replace(',', '.')
    return DECIMAL_COMMA.format(pointed=pointed, text=text)


def span_exceeded_message(need, span, length_unit: str) -> str:
    return SPAN_TOO_LONG.format(
        need=source_number(need),
        span=source_number(span),
        length_unit=shown_length_unit(length_unit),
    )


def fit_line(face_mm: float, canonical: str, major_mm: float) -> str:
    return FIT_INFO.format(
        face_mm=face_mm, canonical=canonical, major_mm=major_mm)


def default_thread_length(unit: str = 'mm') -> float:
    """A sensible thread length for ``unit`` (10 mm / 0.4 inch)."""
    key = (unit or 'mm').strip().lower()
    if key in DEFAULT_LENGTH_BY_UNIT:
        return DEFAULT_LENGTH_BY_UNIT[key]
    return DEFAULT_LENGTH_BY_UNIT.get(canonical_length_unit(unit), 10.0)


def modelled_thread_disabled_reason(window) -> str:
    """Grey-row sentence. Empty when the command can run."""
    if window is None:
        return NEED_CYLINDER
    if window_is_assembly(window):
        return ASSEMBLY_REFUSAL
    part = getattr(window, '_last_part', None)
    if not list_cylinder_faces(part):
        return NEED_CYLINDER
    return ''


def modelled_thread_command_enabled(window) -> bool:
    return not modelled_thread_disabled_reason(window)


def list_cylinder_faces(part) -> tuple[str, ...]:
    """Named faces whose predicted frame is a cylinder."""
    from kenforma.geometry.face_frame import named_face_frame

    names = []
    for ident in list_named_faces(part):
        try:
            frame = named_face_frame(part, ident)
        except Exception:
            continue
        if frame is not None and frame.is_cylinder:
            names.append(ident)
    return tuple(names)


def cylinder_diameter_mm(part, face_id: str) -> Optional[float]:
    """Predicted cylinder diameter in millimetres, or ``None``."""
    from kenforma.geometry.face_frame import named_face_frame

    try:
        frame = named_face_frame(part, face_id)
    except Exception:
        return None
    if frame is None or not frame.is_cylinder or frame.radius is None:
        return None
    return 2.0 * float(frame.radius) * 1000.0


def cylinder_is_internal(part, face_id: str) -> bool:
    """True when the cylinder was produced by a subtractive feature."""
    named_get = getattr(part, 'named_face', None)
    if part is None or not face_id or not callable(named_get):
        return False
    try:
        named = named_get(face_id)
    except Exception:
        return False
    owner = getattr(named, 'created_by', None)
    getter = getattr(part, 'get_feature', None)
    node = None
    if owner and callable(getter):
        try:
            node = getter(owner)
        except Exception:
            node = None
    kind = getattr(node, 'kind', None) if node is not None else None
    return kind in _SUBTRACTIVE_KINDS


def circular_end_selectors(part, face_id: str) -> tuple[str, ...]:
    """The two circular end edges of ``face_id``, resolved from geometry.

    A boss uses the planar cap faces of the same body
    (``{body}.bottom.edge_0`` / ``{body}.top.edge_0``). A hole has no
    same-feature caps; the start ends are the circular rims of the
    wall (OCC) or ``{wall}.edge_0`` when edges cannot be enumerated.
    The wall seam is never listed when a circular rim exists.
    """
    ident = str(face_id or '').strip()
    if not ident:
        return ()
    caps = _cap_circular_selectors(part, ident)
    if len(caps) >= 2:
        return caps
    occ = _occ_circular_end_selectors(part, ident)
    if occ:
        return tuple(occ[:2])
    if caps:
        return caps
    return (f'{ident}.edge_0',)


def edge_selector_from(face: str, end: str) -> str:
    """Full circular-edge identifier for emit.

    ``end`` may already be a ``Face.edge_N`` selector (the dialog
    stores those). A bare ``edge_N`` token is joined onto ``face``.
    """
    token = str(end or '').strip()
    host = str(face or '').strip()
    if '.edge_' in token:
        return token
    if token.startswith('edge_'):
        return f'{host}.{token}' if host else token
    if host and token:
        return f'{host}.{token}'
    return token or (f'{host}.edge_0' if host else '')


def nearest_seed_spec(face_mm: float, *, internal: bool = False) -> str:
    """SEED_SPECS entry closest to ``face_mm``.

    Bosses (external) compare major diameter across the seed list.
    Holes compare tap-drill diameter of the metric seeds so Ø5.0 →
    M6x1, Ø6.8 → M8x1.25, Ø8.5 → M10x1.5 (UNC tap drills are closer
    to Ø5.0 than M6 and would steal the default).
    """
    from kenforma.thread import thread_spec

    best = 'M6x1'
    best_dist = None
    for seed in SEED_SPECS:
        if internal and not seed.startswith('M'):
            continue
        try:
            resolved = thread_spec(seed)
        except ValueError:
            continue
        if internal:
            target = float(resolved.tap_drill_mm)
        else:
            target = float(resolved.major_mm)
        dist = abs(target - float(face_mm))
        if best_dist is None or dist < best_dist:
            best_dist = dist
            best = seed
    return best


def canonical_length_unit(unit: str) -> str:
    return length_unit_label(unit)


def parse_positive_length(text) -> Optional[float]:
    """Finite number strictly greater than zero, else ``None``."""
    value = _parse_finite(text)
    if value is None or value <= 0.0:
        return None
    return value


def parse_nonnegative(text) -> Optional[float]:
    """Finite number ≥ 0, else ``None``. Empty is 0."""
    if text is None:
        return 0.0
    raw = str(text).strip()
    if not raw:
        return 0.0
    value = _parse_finite(raw)
    if value is None or value < 0.0:
        return None
    return value


def source_number(magnitude) -> str:
    """Python literal for a finite number. Never the raw user text."""
    value = _parse_finite(magnitude)
    if value is None:
        return '0'
    if value.is_integer() and abs(value) < 1e12:
        return str(int(value))
    text = repr(value)
    if text.endswith('.0'):
        return text[:-2]
    return text


def format_thread_call(
    host: str,
    selector: str,
    spec: str,
    length,
    method: str,
    *,
    offset=0,
    name: str = '',
    unit: str = 'mm',
) -> str:
    """One ``part.thread(...)`` statement. Omits ``offset`` when it is 0.

    ``unit`` is emitted as given — the spelling
    :func:`ensure_unit_import` returned (``m``, ``u.inch``, …).
    """
    unit_token = str(unit or 'mm').strip() or 'mm'
    args = [
        f'{selector!r}',
        f'spec={spec!r}',
        f'length={source_number(length)} * {unit_token}',
        f'method={method!r}',
    ]
    off = parse_nonnegative(offset)
    if off is not None and off != 0.0:
        args.append(f'offset={source_number(off)} * {unit_token}')
    label = str(name or '').strip()
    if label:
        args.append(f'name={label!r}')
    return f'{host}.thread({", ".join(args)})'


def resolve_spec(text: str):
    """``thread_spec`` numbers the same way ``Part.thread`` derives them."""
    from kenforma.constants import INCH_TO_METER
    from kenforma.part.thread import require_positive_pitch
    from kenforma.thread import thread_spec

    resolved = thread_spec(normalize_numeric_text(text))
    return {
        'resolved': resolved,
        'spec_name': resolved.name,
        'canonical': resolved.name,
        'major_si': float(resolved.major_dia * INCH_TO_METER),
        'pitch_si': require_positive_pitch(
            float(resolved.pitch * INCH_TO_METER)),
        'tap_si': float(resolved.tap_drill * INCH_TO_METER),
        'profile': resolved.profile,
        'major_mm': float(resolved.major_mm),
    }


def length_to_si(value, unit: str) -> float:
    scale = _SI_PER_UNIT.get(canonical_length_unit(unit), 0.001)
    return float(value) * scale


def emitted_feature_name(part, draft: ThreadDraft) -> str:
    """The feature name the emitted call will actually register."""
    label = str(draft.name or '').strip()
    if label:
        return label
    from kenforma.part.feature_names import next_auto_name
    if part is None:
        return 'Thread1'
    return next_auto_name(part, 'thread')


def validate_thread_draft(
    draft: ThreadDraft, part=None,
) -> Optional[tuple[str, str]]:
    """``(message, field)`` for spec / length / offset / name. ``None`` when clean."""
    unit = draft.length_unit or 'mm'
    spec_text = normalize_numeric_text(draft.spec)
    try:
        resolve_spec(spec_text)
    except ValueError:
        raw_spec = '' if draft.spec is None else str(draft.spec)
        return unknown_spec_message(raw_spec), 'spec'
    if decimal_comma_hint(draft.length) is not None:
        return decimal_comma_message(draft.length), 'length'
    if parse_positive_length(draft.length) is None:
        return bad_length_message(unit), 'length'
    if decimal_comma_hint(draft.offset) is not None:
        return decimal_comma_message(draft.offset), 'offset'
    if parse_nonnegative(draft.offset) is None:
        return bad_offset_message(unit), 'offset'
    if part is not None:
        from kenforma.ui.feature_name import feature_name_message, names_in_use
        clash = feature_name_message(
            names_in_use(part), draft.name, allow_blank=True)
        if clash:
            return clash, 'name'
    return None


def preflight_thread(part, draft: ThreadDraft) -> Optional[str]:
    """Read-only ``validate_host``. Returns user-facing text, or ``None``."""
    from kenforma.part.thread import normalize_method, validate_host

    numbers = resolve_spec(normalize_numeric_text(draft.spec))
    method = normalize_method(draft.method)
    length_m = length_to_si(
        parse_positive_length(draft.length), draft.length_unit)
    offset_m = length_to_si(
        parse_nonnegative(draft.offset) or 0.0, draft.length_unit)
    feature_name = emitted_feature_name(part, draft)
    try:
        validate_host(
            part, draft.selector,
            spec_name=numbers['spec_name'],
            major_si=numbers['major_si'],
            pitch_si=numbers['pitch_si'],
            tap_si=numbers['tap_si'],
            method=method,
            length_m=length_m,
            offset_m=offset_m,
            profile=numbers['profile'] or 'V60',
            feature_name=feature_name,
        )
    except ValueError as exc:
        return _user_facing_host_error(str(exc), draft)
    return None


def apply_thread(source: str, draft: ThreadDraft, *, part=None
                 ) -> 'SourceEdit | Refusal':
    """Author one ``part.thread`` call, or refuse without mutating source."""
    refused = validate_thread_draft(draft, part=part)
    if refused is not None:
        return Refusal(refused[0], UNCHANGED)
    host_error = preflight_thread(part, draft)
    if host_error:
        return Refusal(host_error, UNCHANGED)

    tree = _parse(source)
    if isinstance(tree, Refusal):
        return tree
    owner = _part_name(tree)
    if owner is None:
        return Refusal(NO_PART, UNCHANGED)

    unit = canonical_length_unit(
        draft.length_unit or document_length_unit(source, part))
    from kenforma.ui._source_rewrite import ensure_unit_import
    prepared = ensure_unit_import(source, unit)
    if isinstance(prepared, Refusal):
        return prepared
    text, spelling = prepared
    tree = _parse(text)
    if isinstance(tree, Refusal):
        return tree
    owner = _part_name(tree) or owner
    after = _last_part_line(tree, owner)
    if after <= 0:
        return Refusal(NO_PART, UNCHANGED)

    method = str(draft.method or DEFAULT_METHOD).strip().lower()
    if method not in METHODS:
        method = DEFAULT_METHOD
    length = parse_positive_length(draft.length)
    offset = parse_nonnegative(draft.offset)
    block = format_thread_call(
        owner, draft.selector, normalize_numeric_text(draft.spec),
        length, method,
        offset=offset, name=draft.name, unit=spelling,
    )
    lines = text.split('\n')
    new = [block]
    if after > 0 and after <= len(lines) and lines[after - 1].strip():
        new = [''] + new
    out = lines[:after] + new + lines[after:]
    call_line = after + 1 + (1 if new and new[0] == '' else 0)
    written = _join(text, out)
    label = emitted_feature_name(part, draft)
    return SourceEdit(
        text=written,
        call_line=call_line,
        summary=f'Modelled thread {label}',
        base=source,
    )


def apply_thread_to_window(window, draft: ThreadDraft
                           ) -> 'SourceEdit | Refusal':
    """One ``_replace_feature_source`` write, then one no-save rebuild."""
    if window_is_assembly(window):
        refused = Refusal(ASSEMBLY_REFUSAL, UNCHANGED)
        _show_window_error(window, refused)
        return refused
    source = current_source(window)
    part = getattr(window, '_last_part', None)
    prior_dirty = bool(getattr(window, '_dirty', False))
    edit = apply_thread(source, draft, part=part)
    if isinstance(edit, Refusal):
        _show_window_error(window, edit)
        return edit
    if not _write_edit_to_window(window, source, edit):
        refused = Refusal(UNCHANGED)
        _show_window_error(window, refused)
        return refused
    if hasattr(window, '_dirty'):
        window._dirty = True
    update = getattr(window, '_update_title', None)
    if callable(update):
        update()
    outcome = run_after_edit(window)
    if outcome.should_roll_back:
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


def bind_modelled_thread(window):
    """Zero-arg palette trigger. Imports the dialog only when fired."""

    def _run():
        from kenforma.ui.product_modelled_thread_dialog import (
            open_modelled_thread_dialog,
        )
        open_modelled_thread_dialog(window)
    return _run


def _parse_finite(text) -> Optional[float]:
    if isinstance(text, bool):
        return None
    if isinstance(text, (int, float)):
        value = float(text)
        return value if math.isfinite(value) else None
    raw = normalize_numeric_text(text)
    if not raw:
        return None
    if decimal_comma_hint(text) is not None:
        return None
    try:
        value = float(raw)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(value):
        return None
    return value


def _user_facing_host_error(kernel_text: str, draft: ThreadDraft) -> str:
    if kernel_text.startswith('Part.thread(offset+length)'):
        match = _SPAN_MM.search(kernel_text)
        if match is not None:
            need_mm = float(match.group(1))
            span_mm = float(match.group(2))
            unit = canonical_length_unit(draft.length_unit)
            mm_per = _MM_PER_UNIT.get(unit, 1.0)
            return span_exceeded_message(
                need_mm / mm_per, span_mm / mm_per, unit)
    return kernel_text


def _occ_circular_end_selectors(part, face_id: str) -> list[str]:
    """Circular edges of ``face_id`` that OCC can enumerate, in order."""
    if part is None:
        return []
    named_get = getattr(part, 'named_face', None)
    if not callable(named_get):
        return []
    try:
        named = named_get(face_id)
    except Exception:
        return []
    reason_fn = getattr(named, 'edges_unavailable_reason', None)
    if callable(reason_fn):
        try:
            if reason_fn():
                return []
        except Exception:
            return []
    try:
        edges = list(named.edges)
    except Exception:
        return []
    found = []
    for edge in edges:
        try:
            frame = edge.frame()
        except Exception:
            continue
        if frame is None or not getattr(frame, 'is_circle', False):
            continue
        ident = getattr(edge, 'identifier', None)
        if ident:
            found.append(str(ident))
    return found


def _cap_circular_selectors(part, face_id: str) -> tuple[str, ...]:
    from kenforma.geometry.face_frame import named_face_frame

    if part is None:
        return ()
    named_get = getattr(part, 'named_face', None)
    faces_get = getattr(part, 'named_faces', None)
    if not callable(named_get) or not callable(faces_get):
        return ()
    try:
        named = named_get(face_id)
    except Exception:
        return ()
    owner = getattr(named, 'created_by', None)
    caps = []
    for other in faces_get():
        if getattr(other, 'created_by', None) != owner:
            continue
        ident = getattr(other, 'identifier', '')
        if ident == face_id:
            continue
        try:
            frame = named_face_frame(part, ident)
        except Exception:
            continue
        if frame is None or not getattr(frame, 'is_plane', False):
            continue
        caps.append(f'{ident}.edge_0')
    return tuple(sorted(caps))


def _write_edit_to_window(window, source: str, edit: SourceEdit) -> bool:
    replace_fn = getattr(window, '_replace_feature_source', None)
    if callable(replace_fn):
        ok = replace_fn(edit.text, label=edit.summary)
        return bool(ok)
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
        return True
    if editor is not None and hasattr(editor, 'setText'):
        editor.setText(edit.text)
        return True
    return False


__all__ = (
    'ASSEMBLY_REFUSAL',
    'COSMETIC_VS_GEOMETRY_TIP',
    'DEFAULT_FEATURE_NAME',
    'DEFAULT_METHOD',
    'DISCLOSURE',
    'KEY_MODELLED_THREAD',
    'METHODS',
    'MODELLED_THREAD_KEYWORDS',
    'NEED_CYLINDER',
    'SEED_SPECS',
    'TITLE_MODELLED_THREAD',
    'UNCHANGED',
    'ThreadDraft',
    'apply_thread',
    'apply_thread_to_window',
    'bad_length_message',
    'bad_offset_message',
    'bind_modelled_thread',
    'canonical_length_unit',
    'circular_end_selectors',
    'cylinder_diameter_mm',
    'cylinder_is_internal',
    'decimal_comma_message',
    'default_thread_length',
    'edge_selector_from',
    'emitted_feature_name',
    'fit_line',
    'format_thread_call',
    'length_unit_label',
    'list_cylinder_faces',
    'modelled_thread_command_enabled',
    'modelled_thread_disabled_reason',
    'nearest_seed_spec',
    'parse_nonnegative',
    'parse_positive_length',
    'preflight_thread',
    'resolve_spec',
    'source_number',
    'span_exceeded_message',
    'unknown_spec_message',
    'validate_thread_draft',
)
