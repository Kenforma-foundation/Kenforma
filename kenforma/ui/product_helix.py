"""
kenforma.ui.product_helix
=========================
Ctrl+K Helix… — spec, validation, emit.

No Qt. The dialog collects a :class:`HelixSpec`; this module
validates radius, pitch, turns, optional hand and end radius, and
an optional name, then writes one ``part.helix`` through the
existing editor undo path. Preview never runs here. A later
rebuild error rolls the write back.

Live selection of a circle sketch seeds the Radius-from combo and
the radius. A face, edge, or non-circle sketch does not fall back
to the first listed circle: the combo stays on
``None (type a radius)``. User-facing notes are plain English: no
``Part.helix:`` prefix and no kernel error-code tokens. The helix
itself is always a +Z path at the part origin; the combo is a
radius picker only.
"""

from __future__ import annotations

import copy
import math
import re
from dataclasses import dataclass, replace
from typing import Optional

from kenforma.ui._numeric_text import decimal_comma_hint, normalize_numeric_text
from kenforma.ui._source_rewrite import ensure_unit_import
from kenforma.ui.feature_name import feature_name_message, names_in_use
from kenforma.ui.hole_emit import _last_part_line
from kenforma.ui.picking import Refusal
from kenforma.ui.product_extrude_conditions import (
    _bind_unit_expr,
    _canonical_length_name,
    current_source,
    document_length_unit,
    window_is_assembly,
)
from kenforma.ui.rebuild_after_edit import roll_back_edit, run_after_edit
from kenforma.ui.sketch_emit import SourceEdit, _parse, _part_name


KEY_HELIX = 'helix'
TITLE_HELIX = 'Helix…'
HELIX_KEYWORDS = (
    'helix', 'coil', 'spring', 'spiral', 'pitch', 'turns',
    'sweep path',
)

HANDS = ('right', 'left')
DEFAULT_HAND = 'right'
DEFAULT_TURNS = 2.0

ASSEMBLY_REFUSAL = 'Open a part document first.'
UNCHANGED = 'The feature was not added. The feature tree is unchanged.'
NO_PART = (
    'This file has no Part to add a helix to. '
    'A helix path belongs in the part file.'
)
RESERVED_FEATURE_NAME = "A feature name cannot be 'part'."
COMMA_HINT = 'Use a point for decimals: 2.5, not 2,5.'
BAD_HAND = "Hand must be Right or Left."
NEED_RADIUS = 'Type a radius greater than 0.'
NEED_PITCH = 'Type a pitch greater than 0.'
NEED_TURNS = 'Type a number of turns greater than 0.'
END_RADIUS_SAME = (
    'Helix end radius must differ from the radius. Omit it for a cylinder.'
)
HELIX_POSITIVE = (
    'Helix radius, pitch, turns, and end radius must be greater than 0.'
)
HELIX_LENGTH = (
    'Helix radius, pitch, and end radius must be at least 1e-7 m.'
)
HELIX_CURVE = 'Helix length must be at least 1e-7 m.'
RADIUS_FROM_LABEL = 'Radius from'
# Alt+R is Radius (mm). Put the accelerator on the second word.
RADIUS_FROM_BUDDY = 'Radius f&rom'
NONE_RADIUS_ITEM = 'None (type a radius)'
HELIX_AXIS_NOTE = 'The helix starts at the origin on +Z.'

DEFAULT_RADIUS_BY_UNIT = {
    'mm': 20.0,
    'cm': 2.0,
    'meter': 0.02,
    'inch': 0.75,
}
DEFAULT_PITCH_BY_UNIT = {
    'mm': 15.0,
    'cm': 1.5,
    'meter': 0.015,
    'inch': 0.6,
}

SI_PER_UNIT = {
    'mm': 0.001,
    'cm': 0.01,
    'meter': 1.0,
    'm': 1.0,
    'inch': 0.0254,
    'in': 0.0254,
}

_KERNEL_PREFIX = re.compile(r'^Part\.helix(?::|\([^)]*\))\s*', re.I)
_ERROR_CODE = re.compile(r'\b(HELIX_[A-Z]+|END_RADIUS_SAME|HAND_VALUE)\b')


@dataclass(frozen=True)
class HelixSpec:
    """What Helix… will write."""

    radius: float = 20.0
    pitch: float = 15.0
    turns: float = DEFAULT_TURNS
    hand: str = DEFAULT_HAND
    end_radius: Optional[float] = None
    circle: str = ''
    name: str = ''
    length_unit: str = 'mm'


def length_unit_label(unit: str) -> str:
    return (unit or 'mm').strip() or 'mm'


def default_radius(length_unit: str = 'mm') -> float:
    return DEFAULT_RADIUS_BY_UNIT.get(length_unit, 20.0)


def default_radius_note(length_unit: str = 'mm') -> str:
    unit = length_unit_label(length_unit)
    return (
        f'Radius defaults to {default_radius(length_unit):g} {unit} '
        f'when no circle is selected.'
    )


def default_pitch(length_unit: str = 'mm') -> float:
    return DEFAULT_PITCH_BY_UNIT.get(length_unit, 15.0)


def echo_number_text(text) -> str:
    return ('' if text is None else str(text)).strip()


def bad_radius_message(length_unit: str = 'mm') -> str:
    return f'Radius must be a number in {length_unit_label(length_unit)}, greater than 0.'


def bad_pitch_message(length_unit: str = 'mm') -> str:
    return f'Pitch must be a number in {length_unit_label(length_unit)}, greater than 0.'


def bad_turns_message() -> str:
    return 'Turns must be a number greater than 0.'


def bad_end_radius_message(length_unit: str = 'mm') -> str:
    return (
        f'End radius must be a number in {length_unit_label(length_unit)}, '
        'greater than 0, or left empty for a cylinder.'
    )


def to_si_length(value, length_unit: str = 'mm') -> float:
    return float(value) * SI_PER_UNIT.get(length_unit or 'mm', 0.001)


def from_si_length(value_si, length_unit: str = 'mm') -> float:
    scale = SI_PER_UNIT.get(length_unit or 'mm', 0.001)
    if scale == 0:
        return float(value_si)
    return float(value_si) / scale


def list_circle_sketches(part) -> tuple[str, ...]:
    """Named sketches on ``part`` that contain at least one circle."""
    names = []
    features = getattr(part, '_features', ()) or ()
    for feature in features:
        if getattr(feature, 'kind', None) != 'sketch':
            continue
        name = str(getattr(feature, 'name', '') or '').strip()
        if not name:
            continue
        sketch = (getattr(feature, 'params', None) or {}).get('sketch')
        if _first_circle_radius_si(sketch) is None:
            continue
        names.append(name)
    return tuple(names)


def circle_radius_si(part, name: str) -> Optional[float]:
    ident = str(name or '').strip()
    if not ident or part is None:
        return None
    for feature in getattr(part, '_features', ()) or ():
        if getattr(feature, 'kind', None) != 'sketch':
            continue
        if str(getattr(feature, 'name', '') or '').strip() != ident:
            continue
        sketch = (getattr(feature, 'params', None) or {}).get('sketch')
        return _first_circle_radius_si(sketch)
    return None


def circle_radius_in_unit(part, name: str, length_unit: str = 'mm') -> Optional[float]:
    radius_si = circle_radius_si(part, name)
    if radius_si is None:
        return None
    return from_si_length(radius_si, length_unit)


def _first_circle_radius_si(sketch) -> Optional[float]:
    if sketch is None:
        return None
    entities = getattr(sketch, 'entities', None)
    if entities is None:
        entities = getattr(sketch, '_entities', None)
    try:
        rows = list(entities() if callable(entities) else (entities or ()))
    except Exception:
        return None
    for entity in rows:
        typ = type(entity).__name__
        if 'circle' not in typ.lower():
            continue
        radius = getattr(entity, 'radius', None)
        if radius is None:
            radius = getattr(entity, '_radius', None)
        if hasattr(radius, 'to'):
            try:
                radius = float(radius.to('meter').magnitude)
            except Exception:
                continue
        try:
            value = float(radius)
        except (TypeError, ValueError):
            continue
        if math.isfinite(value) and value > 0.0:
            return value
    return None


def _selection_sketch_names(window) -> tuple[str, ...]:
    if window is None:
        return ()
    names = []
    single = str(getattr(window, '_selected_sketch_name', '') or '').strip()
    if single:
        names.append(single)
    multi = getattr(window, '_selected_sketch_names', None)
    if isinstance(multi, (list, tuple)):
        for item in multi:
            text = str(item or '').strip()
            if text:
                names.append(text)
    # De-duplicate, keep order.
    seen = set()
    out = []
    for name in names:
        if name in seen:
            continue
        seen.add(name)
        out.append(name)
    return tuple(out)


def seed_circle_identifier(part, window=None, selected: str = '') -> str:
    """Combo start: a selected circle when it is listed, else none.

    A face, edge, or non-circle sketch is not a helix radius seed.
    Do not fall back to the first listed circle.
    """
    names = list(list_circle_sketches(part))
    if not names:
        return ''
    picked = str(selected or '').strip()
    if not picked:
        live = _selection_sketch_names(window)
        # Prefer a non-first listed item when the live selection has one.
        for name in reversed(live):
            if name in names:
                picked = name
                break
    if picked in names:
        return picked
    return ''


def helix_refusal_strings(length_unit: str = 'mm') -> tuple[str, ...]:
    """Every live and apply refusal string the dialog can show."""
    return (
        ASSEMBLY_REFUSAL,
        UNCHANGED,
        NO_PART,
        RESERVED_FEATURE_NAME,
        COMMA_HINT,
        BAD_HAND,
        NEED_RADIUS,
        NEED_PITCH,
        NEED_TURNS,
        END_RADIUS_SAME,
        HELIX_POSITIVE,
        HELIX_LENGTH,
        HELIX_CURVE,
        bad_radius_message(length_unit),
        bad_pitch_message(length_unit),
        bad_turns_message(),
        bad_end_radius_message(length_unit),
    )


def helix_disabled_reason(window) -> str:
    if window is None:
        return ASSEMBLY_REFUSAL
    if window_is_assembly(window):
        return ASSEMBLY_REFUSAL
    part = getattr(window, '_last_part', None)
    if part is None:
        return ASSEMBLY_REFUSAL
    return ''


def helix_command_enabled(window) -> bool:
    return helix_disabled_reason(window) == ''


def parse_length_text(text, *, bad_message: str) -> tuple[Optional[float], str]:
    original = '' if text is None else str(text)
    raw = normalize_numeric_text(text)
    if not raw:
        return None, ''
    hint = decimal_comma_hint(original)
    if hint is not None:
        return None, hint
    try:
        value = float(raw)
    except (TypeError, ValueError):
        return None, bad_message
    if not math.isfinite(value):
        return None, bad_message
    return value, ''


def parse_turns_text(text) -> tuple[Optional[float], str]:
    original = '' if text is None else str(text)
    raw = normalize_numeric_text(text)
    if not raw:
        return None, ''
    hint = decimal_comma_hint(original)
    if hint is not None:
        return None, hint
    try:
        value = float(raw)
    except (TypeError, ValueError):
        return None, bad_turns_message()
    if not math.isfinite(value):
        return None, bad_turns_message()
    return value, ''


_CODE_TO_PLAIN = {
    'HELIX_POSITIVE': HELIX_POSITIVE,
    'HELIX_LENGTH': HELIX_LENGTH,
    'HELIX_CURVE': HELIX_CURVE,
    'END_RADIUS_SAME': END_RADIUS_SAME,
    'HAND_VALUE': BAD_HAND,
    'HELIX_TYPE': 'Helix radius, pitch, turns, and end radius must be numbers, not bools.',
    'HELIX_KIND': 'Helix radius, pitch, turns, and end radius must be numbers.',
}


def plain_helix_message(text: str) -> str:
    """Strip kernel prefixes and error-code tokens from a note."""
    raw = '' if text is None else str(text).strip()
    if not raw:
        return UNCHANGED
    raw = _KERNEL_PREFIX.sub('', raw).strip() or raw
    if raw in _CODE_TO_PLAIN:
        return _CODE_TO_PLAIN[raw]
    raw = _ERROR_CODE.sub(
        lambda m: _CODE_TO_PLAIN.get(m.group(1), ''), raw).strip()
    return raw or UNCHANGED


def validate_helix_input(
    spec: HelixSpec, *, part=None, source: str = '',
) -> Optional[Refusal]:
    if spec.radius is None or not math.isfinite(spec.radius) or spec.radius <= 0:
        return Refusal(bad_radius_message(spec.length_unit))
    if spec.pitch is None or not math.isfinite(spec.pitch) or spec.pitch <= 0:
        return Refusal(bad_pitch_message(spec.length_unit))
    if spec.turns is None or not math.isfinite(spec.turns) or spec.turns <= 0:
        return Refusal(bad_turns_message())
    hand = (spec.hand or DEFAULT_HAND).strip()
    if hand not in HANDS:
        return Refusal(BAD_HAND)
    if spec.end_radius is not None:
        if not math.isfinite(spec.end_radius) or spec.end_radius <= 0:
            return Refusal(bad_end_radius_message(spec.length_unit))
    name = (spec.name or '').strip()
    if name.lower() == 'part':
        return Refusal(RESERVED_FEATURE_NAME)
    if name and part is not None:
        message = feature_name_message(name, names_in_use(part))
        if message:
            return Refusal(plain_helix_message(message))
    unit = spec.length_unit or 'mm'
    radius_si = to_si_length(spec.radius, unit)
    pitch_si = to_si_length(spec.pitch, unit)
    end_si = (
        None if spec.end_radius is None
        else to_si_length(spec.end_radius, unit)
    )
    try:
        from kenforma.geometry.sweep_path import validate_helix

        validate_helix(radius_si, pitch_si, spec.turns, hand, end_radius=end_si)
    except Exception as exc:
        return Refusal(plain_helix_message(str(exc)))
    return None


def format_helix_call(part: str, spec: HelixSpec) -> str:
    """One ``part.helix`` call. Default hand and a blank name are omitted."""
    unit = spec.length_unit or 'mm'
    args = [
        f'radius={_qty(spec.radius, unit)}',
        f'pitch={_qty(spec.pitch, unit)}',
        f'turns={_source_number(spec.turns)}',
    ]
    hand = (spec.hand or DEFAULT_HAND).strip()
    if hand and hand != DEFAULT_HAND:
        args.append(f'hand={hand!r}')
    if spec.end_radius is not None:
        args.append(f'end_radius={_qty(spec.end_radius, unit)}')
    if (spec.name or '').strip():
        args.append(f'name={spec.name.strip()!r}')
    return f'{part}.helix({", ".join(args)})'


def preflight_helix(
    part, spec: HelixSpec, *, source: str = '', geometry: bool = True,
) -> str:
    if spec is None:
        return UNCHANGED
    refused = validate_helix_input(spec, part=part, source=source)
    if refused is not None:
        return plain_helix_message(str(refused))
    if not geometry:
        return ''
    try:
        _call_helix_on_part(part, spec, source=source)
    except Exception as exc:
        return _exception_message(exc)
    return ''


def apply_helix(
    source: str, spec: HelixSpec, *, part=None, geometry: bool = True,
) -> 'SourceEdit | Refusal':
    original = source
    refused = validate_helix_input(spec, part=part, source=original)
    if refused is not None:
        return refused
    pre = preflight_helix(part, spec, source=original, geometry=geometry)
    if pre:
        return _refuse(pre)

    tree = _parse(source)
    if isinstance(tree, Refusal):
        return tree
    owner = _part_name(tree)
    if owner is None:
        return Refusal(NO_PART)

    length_canon = _canonical_length_name(
        spec.length_unit or document_length_unit(original, part))
    bound_len = _bind_unit_expr(source, tree, length_canon)
    if isinstance(bound_len, Refusal):
        return bound_len
    source, tree, length_expr = bound_len
    ensured_len = ensure_unit_import(source, length_canon)
    if isinstance(ensured_len, Refusal):
        return ensured_len
    source, length_expr = ensured_len
    tree = _parse(source)
    if isinstance(tree, Refusal):
        return tree
    spec = replace(spec, length_unit=length_expr)

    block = format_helix_call(owner, spec)
    lines = source.split('\n')
    after = len(lines)
    while after > 0 and not lines[after - 1].strip():
        after -= 1
    if after <= 0:
        after = _last_part_line(tree, owner)
        if after <= 0:
            return Refusal(NO_PART)
    new = block.split('\n')
    if after > 0 and after <= len(lines) and lines[after - 1].strip():
        new = [''] + new
    out = lines[:after] + new + lines[after:]
    call_line = after + 1 + (1 if new and new[0] == '' else 0)
    text = '\n'.join(out)
    if source.endswith('\n') and not text.endswith('\n'):
        text += '\n'
    return SourceEdit(
        text=text,
        call_line=call_line,
        summary='Helix path',
        base=original,
    )


def apply_helix_to_window(
    window, spec: HelixSpec, *, geometry: bool = True,
) -> 'SourceEdit | Refusal':
    if window_is_assembly(window):
        refused = Refusal(ASSEMBLY_REFUSAL)
        _show_window_error(window, refused)
        return refused
    source = current_source(window)
    part = getattr(window, '_last_part', None)
    edit = apply_helix(source, spec, part=part, geometry=geometry)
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


def bind_helix(window):
    def _run():
        from kenforma.ui.product_helix_dialog import open_helix_dialog
        open_helix_dialog(window)
    return _run


def _call_helix_on_part(part, spec: HelixSpec, *, source: str = ''):
    host = copy.deepcopy(part) if part is not None else None
    if host is None:
        if source:
            from kenforma.units import execute_kenforma_source
            try:
                namespace = execute_kenforma_source(source)
            except Exception as exc:
                raise TypeError(ASSEMBLY_REFUSAL) from exc
            host = namespace.get('part')
        if host is None:
            raise TypeError(ASSEMBLY_REFUSAL)
    from kenforma.units import cm, inch, meter, mm
    mapping = {
        'mm': mm, 'inch': inch, 'in': inch, 'cm': cm, 'm': meter, 'meter': meter,
    }
    qty = mapping.get(spec.length_unit or 'mm', mm)
    kwargs = {
        'radius': float(spec.radius) * qty,
        'pitch': float(spec.pitch) * qty,
        'turns': float(spec.turns),
        'hand': (spec.hand or DEFAULT_HAND).strip() or DEFAULT_HAND,
    }
    if spec.end_radius is not None:
        kwargs['end_radius'] = float(spec.end_radius) * qty
    if (spec.name or '').strip():
        kwargs['name'] = spec.name.strip()
    host.helix(**kwargs)
    return host


def _qty(magnitude, unit: str) -> str:
    return f'{_source_number(magnitude)} * {unit}'


def _source_number(magnitude) -> str:
    value = float(magnitude)
    if value.is_integer():
        return str(int(value)) if abs(value) < 1e12 else f'{value:.1f}'
    text = f'{value:.10g}'
    return text


def _exception_message(exc) -> str:
    text = '' if exc is None else str(exc).strip()
    lowered = text.lower()
    if 'pythonocc-core is required' in lowered or "no module named 'occ" in lowered:
        return ''
    return plain_helix_message(text) if text else UNCHANGED


def _refuse(message: str) -> Refusal:
    return Refusal(plain_helix_message(message) or UNCHANGED)


def _show_window_error(window, refused: Refusal) -> None:
    bar = getattr(window, '_statusbar', None)
    show = getattr(bar, 'show_error', None)
    if callable(show):
        show(plain_helix_message(str(refused)))


__all__ = (
    'ASSEMBLY_REFUSAL',
    'BAD_HAND',
    'COMMA_HINT',
    'DEFAULT_HAND',
    'DEFAULT_TURNS',
    'END_RADIUS_SAME',
    'HELIX_CURVE',
    'HELIX_KEYWORDS',
    'HELIX_LENGTH',
    'HELIX_POSITIVE',
    'HELIX_AXIS_NOTE',
    'KEY_HELIX',
    'NONE_RADIUS_ITEM',
    'RADIUS_FROM_BUDDY',
    'RADIUS_FROM_LABEL',
    'NEED_PITCH',
    'NEED_RADIUS',
    'NEED_TURNS',
    'NO_PART',
    'RESERVED_FEATURE_NAME',
    'TITLE_HELIX',
    'UNCHANGED',
    'HelixSpec',
    'apply_helix',
    'apply_helix_to_window',
    'bad_end_radius_message',
    'bad_pitch_message',
    'bad_radius_message',
    'bad_turns_message',
    'bind_helix',
    'circle_radius_in_unit',
    'circle_radius_si',
    'default_pitch',
    'default_radius',
    'default_radius_note',
    'echo_number_text',
    'format_helix_call',
    'helix_command_enabled',
    'helix_disabled_reason',
    'helix_refusal_strings',
    'list_circle_sketches',
    'parse_length_text',
    'parse_turns_text',
    'plain_helix_message',
    'preflight_helix',
    'seed_circle_identifier',
    'to_si_length',
    'validate_helix_input',
)
