"""
kenforma.ui.product_pipe_flange
===============================
Ctrl+K Pipe Flange… — source adapter. No Qt.

Authors one ``part.flange`` for an ASME B16.5 slip-on flange (disc,
hub, bore, bolt circle, RF/FF/RTJ face) built about +Z at the origin.
Weld-neck, Class 400+, and placing the flange off the origin are out
of scope.
"""

from __future__ import annotations

import ast
import copy
import keyword
import math
from dataclasses import dataclass
from typing import Optional

from kenforma.flange import flange_spec
from kenforma.ui._numeric_text import (
    decimal_comma_hint,
    decimal_comma_pointed,
    normalize_numeric_text,
)
from kenforma.ui._source_rewrite import (
    canonical_unit_kind,
    ensure_unit_import,
    exported_unit_attr,
    inspect_unit_bindings,
    parse_source,
)
from kenforma.ui.feature_name import feature_name_message, names_in_use
from kenforma.ui.hole_emit import _last_part_line, replacement_span
from kenforma.ui.picking import Refusal
from kenforma.ui.product_extrude_conditions import (
    _canonical_length_name,
    current_source,
    document_length_unit,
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


KEY_PIPE_FLANGE = 'pipe_flange'
TITLE_PIPE_FLANGE = 'Pipe Flange…'
PIPE_FLANGE_KEYWORDS = (
    'flange', 'pipe', 'asme', 'b16.5', 'slip-on', 'slip on', 'rtj',
)

NPS_LABELS = (
    '1/2', '3/4', '1', '1-1/4', '1-1/2', '2', '2-1/2', '3', '3-1/2',
    '4', '5', '6', '8', '10', '12', '14', '16', '18', '20', '24',
)
PRESSURE_CLASSES = (150, 300)
FACE_CHOICES = (
    ('Raised face RF', 'RF'),
    ('Flat face FF', 'FF'),
    ('Ring joint RTJ', 'RTJ'),
)
DEFAULT_NPS = '4'
DEFAULT_PRESSURE_CLASS = 150
DEFAULT_FACE_TYPE = 'RF'
DEFAULT_BOLT_CLEARANCE_IN = 0.0625

ASSEMBLY_REFUSAL = (
    'Pipe Flange works on a part. Open a part document first.'
)
DISCLOSURE = (
    'Builds a complete slip-on flange about the Z axis at the origin: '
    'front face at Z = 0, hub toward −Z. Weld-neck and Class 400+ are '
    'not available.'
)
CLEARANCE_INVALID = (
    'Clearance must be 0 or a positive number in {length_unit}, or '
    'empty for the 1/16 in standard.'
)
DECIMAL_COMMA = 'Use a point for decimals: {pointed}, not {text}.'
RTJ_NPS_HALF_CLASS_150 = (
    'NPS 1/2 not available with RTJ for Class 150. '
    'Supported: 1, 1-1/4, 1-1/2, 2, 2-1/2, 3, 3-1/2, 4, 5, 6, 8, 10, '
    '12, 14, 16, 18, 20, 24.'
)
UNCHANGED = 'The feature tree is unchanged.'
INVALID_FEATURE_NAME = 'A feature name must be a Python identifier.'
RESERVED_FEATURE_NAME = "A feature name cannot be 'part'."


@dataclass(frozen=True)
class PipeFlangeSpec:
    """Validated Pipe Flange form. ``bolt_clearance`` is None for 1/16 in."""

    nps: str
    pressure_class: int
    face_type: str
    bolt_clearance: Optional[float]
    name: str
    length_unit: str


def length_unit_label(unit: str) -> str:
    """Python identifier for a displayed length unit (``in`` → ``inch``)."""
    return _canonical_length_name(unit)


def clearance_error_message(length_unit: str) -> str:
    return CLEARANCE_INVALID.format(length_unit=length_unit_label(length_unit))


def decimal_comma_message(text: str) -> str:
    hint = decimal_comma_hint(text)
    if hint is not None:
        return hint
    pointed = normalize_numeric_text(text).replace(',', '.')
    return DECIMAL_COMMA.format(pointed=pointed, text=text)


def pipe_flange_disabled_reason(window) -> str:
    """Grey-row sentence. Empty when the command can run."""
    if window is None:
        return ''
    if window_is_assembly(window):
        return ASSEMBLY_REFUSAL
    return ''


def pipe_flange_command_enabled(window) -> bool:
    return not pipe_flange_disabled_reason(window)


def parse_clearance_text(text, length_unit: str) -> tuple[Optional[float], str]:
    """``(None, '')`` is the 1/16 in standard. A refusal is the second item."""
    original = '' if text is None else str(text)
    raw = normalize_numeric_text(text)
    if not raw:
        return None, ''
    value = parse_finite(raw)
    if value is None or value < 0.0:
        pointed = decimal_comma_pointed(raw)
        if pointed is not None:
            parsed = parse_finite(pointed)
            if parsed is not None and parsed >= 0.0:
                return None, decimal_comma_message(original)
        return None, clearance_error_message(length_unit)
    return value, ''


def format_display_length(value: float) -> str:
    """Six significant digits, no exponent."""
    number = float(value)
    if not math.isfinite(number):
        return str(number)
    if number == 0.0:
        return '0'
    text = format(number, '.6g')
    if 'e' not in text.lower():
        return text
    order = math.floor(math.log10(abs(number)))
    decimals = max(0, 5 - order)
    return format(number, f'.{decimals}f').rstrip('0').rstrip('.') or '0'


def inches_to_document(inches: float, length_unit: str) -> float:
    """Convert a B16.5 inch chart value into the document length unit."""
    from kenforma.units import Q_, inch

    dest = length_unit_label(length_unit)
    return float(Q_(float(inches), inch).to(dest).magnitude)


def cut_hole_dia_inches(spec, bolt_clearance, length_unit: str) -> float:
    """Hole diameter the kernel cuts: chart hole plus extra clearance."""
    extra = DEFAULT_BOLT_CLEARANCE_IN
    if bolt_clearance is not None:
        from kenforma.units import Q_
        extra = float(
            Q_(float(bolt_clearance), length_unit_label(length_unit))
            .to('inch').magnitude
        )
    return float(spec.bolt_hole_dia) + extra


def flange_lookup_error(
    nps, pressure_class: int = DEFAULT_PRESSURE_CLASS, face_type: str = DEFAULT_FACE_TYPE,
) -> str:
    """``flange_spec`` / RTJ ring refusal, or empty when the combination is valid."""
    try:
        return _flange_lookup_error(nps, pressure_class, face_type)
    except Exception as exc:
        return _closed_copy(exc)


def _flange_lookup_error(nps, pressure_class, face_type) -> str:
    try:
        flange_spec(nps, pressure_class=pressure_class, face_type=face_type)
    except ValueError as exc:
        return _closed_copy(exc)
    if str(face_type or '').strip().upper() == 'RTJ':
        try:
            from kenforma.rtj import rtj_spec
            rtj_spec(nps, pressure_class=pressure_class)
        except ValueError:
            return _rtj_unavailable_message(nps, pressure_class)
        except Exception as exc:
            return _closed_copy(exc)
    return ''


def flange_spec_info_line(
    nps=DEFAULT_NPS,
    pressure_class: int = DEFAULT_PRESSURE_CLASS,
    face_type: str = DEFAULT_FACE_TYPE,
    *,
    length_unit: str = 'inch',
    spec=None,
    bolt_clearance: Optional[float] = None,
) -> str:
    """Live info line, or the lookup refusal verbatim.

    The hole diameter is the cut size (chart hole plus extra
    clearance, default 1/16 in), not the chart hole alone.
    """
    error = flange_lookup_error(nps, pressure_class, face_type)
    if error:
        return error
    if spec is None:
        spec = flange_spec(nps, pressure_class=pressure_class, face_type=face_type)
    od = format_display_length(inches_to_document(spec.flange_od, length_unit))
    bc = format_display_length(inches_to_document(spec.bolt_circle, length_unit))
    hole = format_display_length(inches_to_document(
        cut_hole_dia_inches(spec, bolt_clearance, length_unit), length_unit,
    ))
    bore = format_display_length(inches_to_document(spec.bore_dia, length_unit))
    return (
        f'OD {od} · bolt circle {bc} · {spec.n_bolts} × Ø{hole} holes · '
        f'bore {bore}'
    )


def pipe_flange_name_error(name, part=None) -> str:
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


def pipe_flange_unit_refusal(source: str, unit: str) -> str:
    """Rebound / shadow copy, or empty when the spelling may be emitted."""
    bound = _bind_clearance_unit(source, unit)
    if isinstance(bound, Refusal):
        return bound.message
    return ''


def validate_pipe_flange_input(
    *,
    nps: str,
    pressure_class,
    face_type: str,
    clearance_text: str = '',
    name: str = '',
    length_unit: str = 'mm',
    part=None,
    source: str = '',
) -> tuple[Optional[PipeFlangeSpec], str, str]:
    """``(spec, error, field)``. ``field`` is clearance / nps / class / face / name."""
    try:
        return _validate_pipe_flange_input(
            nps=nps,
            pressure_class=pressure_class,
            face_type=face_type,
            clearance_text=clearance_text,
            name=name,
            length_unit=length_unit,
            part=part,
            source=source,
        )
    except Exception as exc:
        return None, _closed_copy(exc), ''


def _validate_pipe_flange_input(
    *,
    nps: str,
    pressure_class,
    face_type: str,
    clearance_text: str,
    name: str,
    length_unit: str,
    part,
    source: str = '',
) -> tuple[Optional[PipeFlangeSpec], str, str]:
    label = str(nps or '').strip()
    try:
        klass = int(pressure_class)
    except (TypeError, ValueError):
        return None, flange_lookup_error(
            label or nps, DEFAULT_PRESSURE_CLASS, face_type or DEFAULT_FACE_TYPE,
        ) or 'face_type must be \'RF\', \'FF\', or \'RTJ\'', 'class'
    face = str(face_type or '').strip().upper() or DEFAULT_FACE_TYPE
    lookup = flange_lookup_error(label, klass, face)
    if lookup:
        field = 'face' if face == 'RTJ' else 'nps'
        return None, lookup, field
    clearance, clearance_error = parse_clearance_text(clearance_text, length_unit)
    if clearance_error:
        return None, clearance_error, 'clearance'
    name_error = pipe_flange_name_error(name, part)
    if name_error:
        return None, name_error, 'name'
    if clearance is not None and source:
        unit_error = pipe_flange_unit_refusal(
            source, length_unit_label(length_unit),
        )
        if unit_error:
            return None, unit_error, 'clearance'
    resolved = flange_spec(label, pressure_class=klass, face_type=face)
    return PipeFlangeSpec(
        nps=resolved.nps_label,
        pressure_class=int(resolved.pressure_class),
        face_type=resolved.face_type,
        bolt_clearance=clearance,
        name=str(name or '').strip(),
        length_unit=length_unit or 'mm',
    ), '', ''


def emit_pipe_flange_call(
    host: str,
    nps: str = DEFAULT_NPS,
    *,
    pressure_class: int = DEFAULT_PRESSURE_CLASS,
    face_type: str = DEFAULT_FACE_TYPE,
    bolt_clearance: Optional[float] = None,
    name: str = '',
    length_unit: str = 'mm',
) -> str:
    """One ``part.flange(...)`` statement. Clearance and name are optional."""
    parts = [
        f'{nps!r}',
        f'pressure_class={int(pressure_class)}',
        f'face_type={face_type!r}',
    ]
    if bolt_clearance is not None:
        parts.append(
            f'bolt_clearance={_format_magnitude(bolt_clearance)} * '
            f'{_unit_expr(length_unit)}'
        )
    if name:
        parts.append(f'name={name!r}')
    return f'{host}.flange({", ".join(parts)})'


def preflight_pipe_flange(part, spec: PipeFlangeSpec) -> str:
    """Run the exact call on a deepcopy. Empty if ok or deepcopy is impossible."""
    if part is None:
        return ''
    try:
        clone = copy.deepcopy(part)
    except Exception:
        return ''
    kwargs = {
        'pressure_class': spec.pressure_class,
        'face_type': spec.face_type,
    }
    if spec.bolt_clearance is not None:
        from kenforma.units import Q_
        kwargs['bolt_clearance'] = Q_(
            spec.bolt_clearance, length_unit_label(spec.length_unit),
        )
    if spec.name:
        kwargs['name'] = spec.name
    try:
        clone.flange(spec.nps, **kwargs)
    except Exception as exc:
        lookup = flange_lookup_error(
            spec.nps, spec.pressure_class, spec.face_type)
        return lookup or _closed_copy(exc)
    return ''


def apply_pipe_flange(
    source: str,
    spec: PipeFlangeSpec,
    *,
    part=None,
) -> 'SourceEdit | Refusal':
    """Insert one ``part.flange`` call after the last part line."""
    try:
        return _apply_pipe_flange(source, spec, part=part)
    except Exception as exc:
        return _closed_refusal(exc)


def _apply_pipe_flange(
    source: str,
    spec: PipeFlangeSpec,
    *,
    part=None,
) -> 'SourceEdit | Refusal':
    original = source
    checked, error, _field = validate_pipe_flange_input(
        nps=spec.nps,
        pressure_class=spec.pressure_class,
        face_type=spec.face_type,
        clearance_text=(
            '' if spec.bolt_clearance is None
            else _format_magnitude(spec.bolt_clearance)
        ),
        name=spec.name,
        length_unit=spec.length_unit,
        part=part,
        source=source,
    )
    if error:
        return Refusal(error, UNCHANGED)
    spec = checked or spec
    refused = preflight_pipe_flange(part, spec)
    if refused:
        return Refusal(refused, UNCHANGED)
    tree = _parse(source)
    if isinstance(tree, Refusal):
        return tree
    owner = _part_name(tree) or 'part'
    unit = spec.length_unit or document_length_unit(original, part)
    unit_expr = _canonical_length_name(unit)
    text = original
    if spec.bolt_clearance is not None:
        bound = _bind_clearance_unit(text, unit_expr)
        if isinstance(bound, Refusal):
            return bound
        text, unit_expr = bound
        tree = _parse(text)
        if isinstance(tree, Refusal):
            return tree
    call = emit_pipe_flange_call(
        owner,
        spec.nps,
        pressure_class=spec.pressure_class,
        face_type=spec.face_type,
        bolt_clearance=spec.bolt_clearance,
        name=spec.name,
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
        summary=_summary(spec),
        base=original,
    )


def apply_pipe_flange_to_window(
    window, spec: PipeFlangeSpec,
) -> 'SourceEdit | Refusal':
    """One ``_replace_feature_source`` write, then rerun."""
    if window_is_assembly(window):
        refused = Refusal(ASSEMBLY_REFUSAL, UNCHANGED)
        _show_window_error(window, refused)
        return refused
    source = current_source(window)
    part = getattr(window, '_last_part', None)
    edit = apply_pipe_flange(source, spec, part=part)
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


def bind_pipe_flange(window):
    """Zero-arg palette trigger. Imports the dialog only when fired."""

    def _run():
        from kenforma.ui.product_pipe_flange_dialog import (
            open_pipe_flange_dialog,
        )
        open_pipe_flange_dialog(window)
    return _run


def _bind_clearance_unit(source: str, unit: str):
    """Star docs stay accepted; rebound / shadow of a unit name still refuse."""
    try:
        return _bind_clearance_unit_inner(source, unit)
    except Exception as exc:
        return _closed_refusal(exc)


def _bind_clearance_unit_inner(source: str, unit: str):
    kind = canonical_unit_kind(unit) or exported_unit_attr(unit)
    exported = exported_unit_attr(kind or unit)
    tree = parse_source(source)
    if not isinstance(tree, Refusal) and _has_units_star_import(tree):
        # ``import *`` already binds every export. Never rewrite that line
        # to ``import *, mm``. A rebound or shadow is still refused.
        state = inspect_unit_bindings(source, tree=tree, identity_only=False)
        if isinstance(state, Refusal):
            return state
        for conflict in state.conflicts:
            if conflict.kind == 'star':
                continue
            return conflict.refusal(source)
        if exported is not None:
            return source, exported
        return source, unit
    return ensure_unit_import(source, unit)


def _has_units_star_import(tree) -> bool:
    for node in getattr(tree, 'body', ()) or ():
        if not (
            isinstance(node, ast.ImportFrom)
            and node.module == 'kenforma.units'
            and (node.level or 0) == 0
        ):
            continue
        if any(alias.name == '*' for alias in node.names):
            return True
    return False


def _rtj_unavailable_message(nps, pressure_class) -> str:
    """Readable RTJ list in table order, never a Python ``list`` repr."""
    from kenforma.rtj import _RING_FOR_CLASS_NPS

    try:
        klass = int(pressure_class)
    except (TypeError, ValueError):
        klass = pressure_class
    if klass not in _RING_FOR_CLASS_NPS:
        shown = ', '.join(str(key) for key in sorted(_RING_FOR_CLASS_NPS))
        return f'RTJ class {klass} not in v1 table. Supported: {shown}.'
    label = str(nps or '').strip() or str(nps)
    try:
        from kenforma.flange import _normalize_nps
        label = _normalize_nps(nps)
    except Exception:
        pass
    class_map = _RING_FOR_CLASS_NPS[klass]
    shown = ', '.join(size for size in NPS_LABELS if size in class_map)
    return (
        f'NPS {label} not available with RTJ for Class {klass}. '
        f'Supported: {shown}.'
    )


def _closed_copy(exc: BaseException) -> str:
    """Plain refusal copy when the helper raised with no usable message."""
    text = str(exc).strip()
    if not text or text == type(exc).__name__:
        return UNCHANGED
    return text


def _closed_refusal(exc: BaseException) -> Refusal:
    text = _closed_copy(exc)
    if text == UNCHANGED:
        return Refusal(UNCHANGED)
    return Refusal(text, UNCHANGED)


def _unit_expr(length_unit: str) -> str:
    """Keep the spelling ``ensure_unit_import`` returned (``m``, ``u.mm``, …)."""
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


def _summary(spec: PipeFlangeSpec) -> str:
    bits = [f"Pipe flange NPS {spec.nps} Class {spec.pressure_class} {spec.face_type}"]
    if spec.name:
        bits.append(spec.name)
    return ' '.join(bits)


def _show_window_error(window, refused: Refusal) -> None:
    bar = getattr(window, '_statusbar', None)
    show = getattr(bar, 'show_error', None)
    if callable(show):
        show(str(refused))


__all__ = (
    'ASSEMBLY_REFUSAL',
    'CLEARANCE_INVALID',
    'DECIMAL_COMMA',
    'DEFAULT_BOLT_CLEARANCE_IN',
    'DEFAULT_FACE_TYPE',
    'DEFAULT_NPS',
    'DEFAULT_PRESSURE_CLASS',
    'DISCLOSURE',
    'FACE_CHOICES',
    'INVALID_FEATURE_NAME',
    'KEY_PIPE_FLANGE',
    'NPS_LABELS',
    'PIPE_FLANGE_KEYWORDS',
    'PRESSURE_CLASSES',
    'PipeFlangeSpec',
    'RESERVED_FEATURE_NAME',
    'RTJ_NPS_HALF_CLASS_150',
    'TITLE_PIPE_FLANGE',
    'UNCHANGED',
    'apply_pipe_flange',
    'apply_pipe_flange_to_window',
    'bind_pipe_flange',
    'clearance_error_message',
    'cut_hole_dia_inches',
    'decimal_comma_message',
    'emit_pipe_flange_call',
    'flange_lookup_error',
    'flange_spec_info_line',
    'format_display_length',
    'inches_to_document',
    'length_unit_label',
    'parse_clearance_text',
    'pipe_flange_command_enabled',
    'pipe_flange_disabled_reason',
    'pipe_flange_name_error',
    'pipe_flange_unit_refusal',
    'preflight_pipe_flange',
    'validate_pipe_flange_input',
)
