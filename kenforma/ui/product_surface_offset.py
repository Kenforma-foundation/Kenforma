"""
kenforma.ui.product_surface_offset
==================================
Ctrl+K Surface Offset… — spec, validation, emit.

No Qt. The dialog collects a :class:`SurfaceOffsetSpec`; this module
validates a named face, a finite non-zero distance, and an optional
name, then writes one ``part.surface_offset`` through the existing
editor undo path. Preview never runs here. A later rebuild error
rolls the write back.
"""

from __future__ import annotations

import copy
import math
from dataclasses import dataclass, replace
from typing import Optional

from kenforma.part.surfaces import OFFSET_NO_FACE, OFFSET_NOT_PLANAR, OFFSET_ZERO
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
    parse_finite,
    window_is_assembly,
)
from kenforma.ui.rebuild_after_edit import roll_back_edit, run_after_edit
from kenforma.ui.sketch_emit import SourceEdit, _parse, _part_name


KEY_SURFACE_OFFSET = 'surface_offset'
TITLE_SURFACE_OFFSET = 'Surface Offset…'
SURFACE_OFFSET_KEYWORDS = (
    'surface', 'surface offset', 'offset surface', 'sheet', 'open body',
)

ASSEMBLY_REFUSAL = 'Open a part document first.'
NEED_FACE = 'Select a named face first.'
UNCHANGED = 'The feature was not added. The feature tree is unchanged.'
BAD_DISTANCE = 'Distance must be a non-zero number in {length_unit}.'
BUILD_FAILED = "Couldn't build the surface: {reason}"
EMPTY_SURFACE = 'the evaluator stored no surface body'
NO_PART = (
    'This file has no Part to add a surface offset to. '
    'Surface offsets belong in the part file.'
)
RESERVED_FEATURE_NAME = "A feature name cannot be 'part'."

FIELD_FACE = 'face'
FIELD_DISTANCE = 'distance'
FIELD_NAME = 'name'

DEFAULT_DISTANCE_BY_UNIT = {
    'mm': 5.0,
    'cm': 0.5,
    'meter': 0.005,
    'inch': 0.2,
}


@dataclass(frozen=True)
class SurfaceOffsetSpec:
    """What Surface Offset… will write."""

    face: str
    distance: Optional[float] = None
    name: str = ''
    length_unit: str = 'mm'


@dataclass(frozen=True)
class SurfaceOffsetCheck:
    refusal: Refusal
    field: str = ''


def length_unit_label(unit: str) -> str:
    return _canonical_length_name(unit)


def bad_distance_message(length_unit: str) -> str:
    return BAD_DISTANCE.format(length_unit=length_unit_label(length_unit))


def default_distance(length_unit: str = 'mm') -> float:
    key = length_unit_label(length_unit)
    if key in DEFAULT_DISTANCE_BY_UNIT:
        return DEFAULT_DISTANCE_BY_UNIT[key]
    return 5.0


def default_distance_text(length_unit: str = 'mm') -> str:
    return _source_number(default_distance(length_unit))


def echo_distance_text(text) -> str:
    return ('' if text is None else str(text)).strip()


def list_named_faces(part) -> tuple[str, ...]:
    """Active identifiers on the part's face registry, sorted."""
    if part is None:
        return ()
    registry = getattr(part, 'face_registry', None)
    if registry is None:
        return ()
    faces = getattr(registry, 'active_faces', None)
    if callable(faces):
        items = faces()
        return tuple(sorted(
            str(getattr(item, 'identifier', '') or '')
            for item in items
            if str(getattr(item, 'identifier', '') or '')
        ))
    return ()


def seed_face_identifier(part, window=None, selected: str = '') -> str:
    """Combo start: the live selection when it is listed, else the first face."""
    faces = list_named_faces(part)
    if not faces:
        return ''
    picked = str(selected or '').strip()
    if not picked and window is not None:
        picked = str(
            getattr(window, '_selected_face_identifier', '') or '').strip()
    if picked in faces:
        return picked
    return faces[0]


def surface_offset_disabled_reason(window) -> str:
    if window is None:
        return NEED_FACE
    if window_is_assembly(window):
        return ASSEMBLY_REFUSAL
    part = getattr(window, '_last_part', None)
    if not list_named_faces(part):
        return NEED_FACE
    return ''


def surface_offset_command_enabled(window) -> bool:
    return surface_offset_disabled_reason(window) == ''


def validate_surface_offset_input(
    *,
    face: str = '',
    distance_text='',
    name: str = '',
    length_unit: str = 'mm',
    part=None,
    source: str = '',
) -> tuple[Optional[SurfaceOffsetSpec], str, str]:
    ident = str(face or '').strip()
    if not ident:
        return None, NEED_FACE, FIELD_FACE
    live = list_named_faces(part)
    if live and ident not in live:
        return None, NEED_FACE, FIELD_FACE
    unit = length_unit or 'mm'
    feature_name = str(name or '').strip()
    name_error = _name_error(feature_name, part)
    if name_error:
        return None, name_error, FIELD_NAME
    distance, distance_error = parse_distance_text(
        distance_text, bad_message=bad_distance_message(unit))
    if distance_error:
        return None, distance_error, FIELD_DISTANCE
    return SurfaceOffsetSpec(
        face=ident,
        distance=distance,
        name=feature_name,
        length_unit=unit,
    ), '', ''


def parse_distance_text(text, *, bad_message: str
                        ) -> tuple[Optional[float], str]:
    """Finite non-zero length, decimal-comma hint, or the field's refusal."""
    if text is None or isinstance(text, bool):
        return None, bad_message
    if isinstance(text, (int, float)):
        value = float(text)
        if math.isfinite(value) and value != 0.0:
            return value, ''
        return None, bad_message
    original = str(text)
    raw = normalize_numeric_text(text)
    if not raw:
        return None, bad_message
    value = parse_finite(raw, positive=False)
    if value is not None and value != 0.0:
        return value, ''
    hint = decimal_comma_hint(original)
    if hint is not None:
        return None, hint
    return None, bad_message


def validate_spec(spec: SurfaceOffsetSpec, *, part=None, source: str = ''
                  ) -> Optional[Refusal]:
    checked = validate_spec_with_field(spec, part=part, source=source)
    if checked is None:
        return None
    return checked.refusal


def validate_spec_with_field(
    spec: SurfaceOffsetSpec, *, part=None, source: str = '',
) -> Optional[SurfaceOffsetCheck]:
    _built, error, field = validate_surface_offset_input(
        face=spec.face,
        distance_text=spec.distance,
        name=spec.name,
        length_unit=spec.length_unit,
        part=part,
        source=source,
    )
    if error:
        return SurfaceOffsetCheck(Refusal(error), field)
    return None


def preflight_surface_offset(
    part, spec: SurfaceOffsetSpec, *, source: str = '',
    geometry: bool = True,
) -> str:
    if spec is None:
        return UNCHANGED
    try:
        host = _call_surface_offset_on_part(part, spec, source=source)
    except Exception as exc:
        return _exception_message(exc, spec.length_unit)
    if not geometry:
        return ''
    return _surface_body_refusal(host)


def format_surface_offset_call(part: str, spec: SurfaceOffsetSpec) -> str:
    """The ``part.surface_offset`` text this command writes.

    Argument order is exactly: face, distance, name. ``name`` is
    omitted when blank.
    """
    args = [repr(spec.face), _qty(spec.distance, spec.length_unit)]
    if (spec.name or '').strip():
        args.append(f'name={spec.name.strip()!r}')
    return f'{part}.surface_offset({", ".join(args)})'


def apply_surface_offset(
    source: str, spec: SurfaceOffsetSpec, *, part=None,
    geometry: bool = True,
) -> 'SourceEdit | Refusal':
    original = source
    refused = validate_spec(spec, part=part, source=original)
    if refused is not None:
        return refused
    parsed, err = parse_distance_text(
        spec.distance, bad_message=bad_distance_message(spec.length_unit or 'mm'))
    if err or parsed is None:
        return Refusal(err or bad_distance_message(spec.length_unit or 'mm'))
    spec = replace(spec, distance=parsed)
    pre = preflight_surface_offset(
        part, spec, source=original, geometry=geometry)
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
    after = _last_part_line(tree, owner)
    if after <= 0:
        return Refusal(NO_PART)

    block = format_surface_offset_call(owner, spec)
    lines = source.split('\n')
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
        summary=f'Surface offset {spec.face}',
        base=original,
    )


def apply_surface_offset_to_window(
    window, spec: SurfaceOffsetSpec, *, geometry: bool = True,
) -> 'SourceEdit | Refusal':
    if window_is_assembly(window):
        refused = Refusal(ASSEMBLY_REFUSAL)
        _show_window_error(window, refused)
        return refused
    source = current_source(window)
    part = getattr(window, '_last_part', None)
    edit = apply_surface_offset(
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


def bind_surface_offset(window):
    def _run():
        from kenforma.ui.product_surface_offset_dialog import (
            open_surface_offset_dialog,
        )
        open_surface_offset_dialog(window)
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
    value = float(magnitude)
    if not math.isfinite(value):
        return repr(value)
    if value.is_integer() and abs(value) < 1e15:
        return str(int(value))
    return repr(value)


def _qty(magnitude, unit: str) -> str:
    return f'{_source_number(magnitude)} * {unit}'


def _quantity(value: float, length_unit: str):
    from kenforma.units import cm, inch, meter, mm
    token = _canonical_length_name(length_unit)
    unit = {'mm': mm, 'inch': inch, 'cm': cm, 'meter': meter}.get(token, mm)
    return float(value) * unit


def _call_kwargs(spec: SurfaceOffsetSpec) -> dict:
    kwargs = {'d': _quantity(spec.distance, spec.length_unit)}
    if (spec.name or '').strip():
        kwargs['name'] = spec.name.strip()
    return kwargs


def _call_surface_offset_on_part(
    part, spec: SurfaceOffsetSpec, *, source: str = '',
):
    kwargs = _call_kwargs(spec)
    host = copy.deepcopy(part) if part is not None else None
    if host is None:
        if source:
            from kenforma.units import execute_kenforma_source
            try:
                namespace = execute_kenforma_source(source)
            except Exception as exc:
                raise TypeError(NEED_FACE) from exc
            host = namespace.get('part')
        if host is None:
            raise TypeError(NEED_FACE)
    host.surface_offset(spec.face, **kwargs)
    return host


def _evaluate_feature_tree_cold(part, *, posed: bool = False):
    from kenforma.export.step import FeatureEvaluator
    evaluator = FeatureEvaluator(part, posed=posed)
    result = evaluator.evaluate(use_cache=False)
    return evaluator, result


def _surface_body_refusal(part) -> str:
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
    return BUILD_FAILED.format(reason=text or UNCHANGED)


def _exception_message(exc, length_unit: str) -> str:
    text = '' if exc is None else str(exc).strip()
    if text == OFFSET_ZERO:
        return bad_distance_message(length_unit)
    if text == OFFSET_NO_FACE:
        return NEED_FACE
    if text.startswith("'") and 'planar face' in text:
        return text
    if OFFSET_NOT_PLANAR.split('{')[0] in text or 'planar face' in text:
        return text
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
    'BAD_DISTANCE',
    'FIELD_DISTANCE',
    'FIELD_FACE',
    'FIELD_NAME',
    'KEY_SURFACE_OFFSET',
    'NEED_FACE',
    'RESERVED_FEATURE_NAME',
    'SURFACE_OFFSET_KEYWORDS',
    'SurfaceOffsetCheck',
    'SurfaceOffsetSpec',
    'TITLE_SURFACE_OFFSET',
    'UNCHANGED',
    'apply_surface_offset',
    'apply_surface_offset_to_window',
    'bad_distance_message',
    'bind_surface_offset',
    'default_distance',
    'default_distance_text',
    'echo_distance_text',
    'format_surface_offset_call',
    'list_named_faces',
    'parse_distance_text',
    'preflight_surface_offset',
    'seed_face_identifier',
    'surface_offset_command_enabled',
    'surface_offset_disabled_reason',
    'validate_spec',
    'validate_spec_with_field',
    'validate_surface_offset_input',
)
