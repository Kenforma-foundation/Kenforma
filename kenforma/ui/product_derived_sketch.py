"""
kenforma.ui.product_derived_sketch
==================================
Feature-local Derived Sketch… source adapter. No Qt.

Ctrl+K Derived Sketch… copies a 2-D sketch onto a reference plane,
offset plane, or planar face by authoring one
``part.derived_sketch('<source>', on=<target>[, name='<name>'])``
through the existing ``_replace_feature_source`` /
``_run_now_after_edit`` seams. The kernel live-link is unchanged:
every rebuild re-copies the source. Preview never pretends the copy
is independent geometry.

Live scoring is cheap (fields, names, selection). One full preflight
runs on OK through ``run_editor_buffer`` — the same runner the window
uses to rebuild — so ``__file__``, ``np``, and ``math`` match. Units go
through ``_canonical_length_name`` / ``_bind_unit_expr`` /
``ensure_unit_import`` so inch, m, and cm documents (and alias imports)
plain-exec without the runner.
"""

from __future__ import annotations

import ast
import math
import re
from dataclasses import dataclass, replace
from typing import Optional

from kenforma.ui._numeric_text import decimal_comma_hint, normalize_numeric_text
from kenforma.ui._source_rewrite import ensure_unit_import
from kenforma.ui.extrude_place import is_user_sketch
from kenforma.ui.feature_name import feature_name_message, names_in_use
from kenforma.ui.hole_emit import _last_part_line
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
from kenforma.ui.rebuild_after_edit import (
    ROLLBACK_EDIT_KEPT,
    run_after_edit,
    show_kept_edit,
    try_roll_back_edit,
)
from kenforma.ui.sketch_emit import SourceEdit, _parse, _part_name


KEY_DERIVED_SKETCH = 'derived_sketch'
TITLE_DERIVED_SKETCH = 'Derived Sketch…'
DERIVED_SKETCH_KEYWORDS = (
    'derived', 'sketch', 'copy', 'linked', 'shared', 'copy sketch',
)

ASSEMBLY_DISABLED = (
    'Derived Sketch works on a part. Open a part document first.'
)
NEED_SKETCH_DISABLED = (
    'Derived Sketch needs a sketch to copy. Add a sketch and run the part first.'
)
PREVIEW_TIP = (
    'Preview after OK: the copy appears in the viewport when the part rebuilds.'
)
UNCHANGED = 'The feature was not added. The feature tree is unchanged.'
EMPTY_SOURCE = 'That sketch has no profile to copy.'
NEED_FACE = 'Pick a planar face.'
FILE_CHANGED = 'The file changed while Derived Sketch… was open.'

_PLANES = ('XY', 'YZ', 'XZ')
_PROFILE_STORES = (
    '_lines', '_arcs', '_circles', '_ellipses', '_polylines',
    '_conics', '_parabolas', '_style_splines', '_curves',
)
_UNIT_IN_SENTENCE = {
    'in': 'inches', 'inch': 'inches',
    'mm': 'mm',
    'cm': 'cm',
    'm': 'metres', 'meter': 'metres', 'metre': 'metres',
}


@dataclass(frozen=True)
class SourceCandidate:
    """One 2-D sketch the dialog can copy."""

    name: str
    kind: str
    plane: str = ''


@dataclass(frozen=True)
class DerivedSketchSpec:
    """What Derived Sketch… will write."""

    source: str
    name: str
    target_kind: str = 'plane'
    plane: str = 'XY'
    offset: float = 0.0
    offset_text: str = '0'
    face: str = ''
    length_unit: str = 'mm'
    name_explicit: bool = False


def offset_unit_in_sentence(length_unit: str) -> str:
    """Spoken unit for the offset refusal. ``in`` becomes ``inches``."""
    key = (length_unit or 'mm').strip().lower()
    return _UNIT_IN_SENTENCE.get(key, key or 'mm')


def offset_not_finite_message(length_unit: str) -> str:
    spoken = offset_unit_in_sentence(length_unit)
    return f'Offset must be a number in {spoken}.'


def normalize_number_text(text: str) -> str:
    """Same targeted fold as ``kenforma.ui._numeric_text.normalize_numeric_text``.

    Does not run NFKC. Superscripts stay as typed so ``'10²'`` is refused
    instead of becoming ``102``. Full-width and Arabic-Indic Nd digits
    fold to ASCII.
    """
    return normalize_numeric_text(text)


def offset_decimal_comma_message(text: str) -> Optional[str]:
    """#3891 point hint, or None. Existing copy; digits are already folded."""
    return decimal_comma_hint(normalize_number_text(text))


def default_derived_name(source: str) -> str:
    return f'Derived{source}'


def next_derived_name(part) -> str:
    """The kernel name a bare ``derived_sketch`` would receive. Does not consume it."""
    if part is None:
        return 'DerivedSketch1'
    getter = getattr(part, '_next_auto_name', None)
    if callable(getter):
        try:
            name = getter('DerivedSketch')
        except Exception:
            name = None
        if name:
            return str(name)
    from kenforma.part.feature_names import next_auto_name

    return next_auto_name(part, 'DerivedSketch')


def link_badge_text(source: str) -> str:
    return (
        f'Live-linked to {source}. Every rebuild re-copies it; '
        f'edit {source} to change this sketch. Deleting {source} is refused '
        f'while this sketch uses it.'
    )


def frame_summary_text(source: str, source_plane: str, target: str) -> str:
    return f'{source} on {source_plane} → {target}'


def format_offset_magnitude(value: float) -> str:
    number = float(value)
    if number == int(number) and math.isfinite(number):
        return str(int(number))
    text = f'{number:.12g}'
    return text


def _unit_token_for_emit(unit: str) -> str:
    """Bound expression (``u.inch``, ``m``) or a canonical ``kenforma.units`` name.

    ``in`` is a keyword and must become ``inch``. ``m`` after bind is the
    file's alias (``meter as m``) and must stay ``m`` — do not rewrite it
    to ``meter``.
    """
    raw = (unit or 'mm').strip() or 'mm'
    if '.' in raw:
        return raw
    key = raw.lower()
    if key in ('in',):
        return 'inch'
    if key in ('millimeter', 'millimetre'):
        return 'mm'
    if key in ('centimeter', 'centimetre'):
        return 'cm'
    if key in ('metre',):
        return 'meter'
    return raw


def format_target_expr(spec: DerivedSketchSpec, *, host: str = 'part') -> str:
    """The ``on=`` expression: plane, offset_plane, or a face string."""
    if spec.target_kind == 'face':
        return repr(spec.face)
    plane = spec.plane if spec.plane in _PLANES else 'XY'
    attr = f'{host}.{plane}_plane'
    offset = float(spec.offset)
    if offset == 0.0:
        return attr
    mag = format_offset_magnitude(offset)
    unit = _unit_token_for_emit(spec.length_unit)
    return f'{host}.offset_plane({attr}, {mag} * {unit})'


def format_derived_sketch_call(host: str, spec: DerivedSketchSpec) -> str:
    """One statement. ``on=`` is a keyword; ``name=`` only when the user typed it."""
    target = format_target_expr(spec, host=host)
    if spec.name_explicit and str(spec.name or '').strip():
        return (
            f'{host}.derived_sketch({spec.source!r}, on={target}, '
            f'name={spec.name!r})'
        )
    return f'{host}.derived_sketch({spec.source!r}, on={target})'


def target_summary(spec: DerivedSketchSpec) -> str:
    """Frame-summary target token, without the ``part.`` prefix."""
    if spec.target_kind == 'face':
        return spec.face
    plane = spec.plane if spec.plane in _PLANES else 'XY'
    offset = float(spec.offset)
    if offset == 0.0:
        return f'{plane}_plane'
    mag = format_offset_magnitude(offset)
    unit = _unit_token_for_emit(spec.length_unit)
    return f'offset_plane({plane}_plane, {mag} * {unit})'


def _feature_sketch(feature):
    params = getattr(feature, 'params', None) or {}
    return params.get('sketch')


def sketch_has_profile(sketch) -> bool:
    """False for empty or construction-only sketches."""
    if sketch is None:
        return False
    for attr in _PROFILE_STORES:
        bucket = getattr(sketch, attr, None)
        if bucket:
            return True
    return False


def has_2d_sketch(part) -> bool:
    """True when the last run has a user 2-D sketch or a derived sketch."""
    if part is None:
        return False
    for feature in getattr(part, 'features', ()) or ():
        kind = str(getattr(feature, 'kind', '') or '')
        if kind == 'sketch_3d':
            continue
        if kind == 'derived_sketch' and sketch_has_profile(_feature_sketch(feature)):
            return True
        if is_user_sketch(feature) and sketch_has_profile(_feature_sketch(feature)):
            return True
    return False


def derived_sketch_disabled_reason(window) -> str:
    """Grey-row sentence. Empty when the command can run."""
    if window_is_assembly(window):
        return ASSEMBLY_DISABLED
    part = getattr(window, '_last_part', None) if window is not None else None
    if not has_2d_sketch(part):
        return NEED_SKETCH_DISABLED
    return ''


def derived_sketch_command_enabled(window) -> bool:
    return not derived_sketch_disabled_reason(window)


def _feature_plane_label(feature) -> str:
    params = getattr(feature, 'params', None) or {}
    on = params.get('on')
    if isinstance(on, str) and on:
        return on
    plane_obj = params.get('plane_obj')
    face = getattr(plane_obj, 'source_face', None)
    if isinstance(face, str) and face:
        return face
    plane = params.get('plane')
    if isinstance(plane, str) and plane:
        return plane
    return ''


def list_source_candidates(source: str, part=None) -> tuple[SourceCandidate, ...]:
    """Built user 2-D sketches, then derived sketches. Idle/empty/3-D omitted."""
    del source  # listing is from the last-run tree, not the AST.
    rows: list[SourceCandidate] = []
    seen: set[str] = set()
    features = tuple(getattr(part, 'features', ()) or ())
    for feature in features:
        if not is_user_sketch(feature):
            continue
        name = str(getattr(feature, 'name', '') or '')
        if not name or name in seen:
            continue
        if not sketch_has_profile(_feature_sketch(feature)):
            continue
        rows.append(SourceCandidate(
            name=name,
            kind='sketch',
            plane=_feature_plane_label(feature),
        ))
        seen.add(name)
    for feature in features:
        kind = str(getattr(feature, 'kind', '') or '')
        if kind != 'derived_sketch':
            continue
        name = str(getattr(feature, 'name', '') or '')
        if not name or name in seen:
            continue
        if not sketch_has_profile(_feature_sketch(feature)):
            continue
        rows.append(SourceCandidate(
            name=name,
            kind='derived_sketch',
            plane=_feature_plane_label(feature),
        ))
        seen.add(name)
    return tuple(rows)


def list_planar_faces(part) -> tuple[str, ...]:
    """Named faces whose ``named_face_frame(...).is_plane`` is true."""
    from kenforma.geometry.face_frame import named_face_frame

    names = []
    for ident in list_named_faces(part):
        try:
            frame = named_face_frame(part, ident)
        except Exception:
            continue
        if frame is not None and frame.is_plane:
            names.append(ident)
    return tuple(names)


def declared_names_in_source(source: str) -> tuple[str, ...]:
    """``name='…'`` literals in the file, including unused sketch names."""
    tree = _parse(source) if source else None
    if tree is None or isinstance(tree, Refusal):
        return ()
    found: list[str] = []
    seen: set[str] = set()
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        for kw in node.keywords:
            if kw.arg != 'name':
                continue
            value = kw.value
            if isinstance(value, ast.Constant) and isinstance(value.value, str):
                name = value.value
                if name and name not in seen:
                    seen.add(name)
                    found.append(name)
    return tuple(found)


def _names_for_validation(part, source: str) -> tuple[str, ...]:
    taken = list(names_in_use(part) if part is not None else ())
    seen = set(taken)
    for name in declared_names_in_source(source):
        if name not in seen:
            taken.append(name)
            seen.add(name)
    return tuple(taken)


def _source_feature(part, name: str):
    if part is None or not name:
        return None
    for feature in getattr(part, 'features', ()) or ():
        if str(getattr(feature, 'name', '') or '') == name:
            return feature
    return None


def validate_derived_sketch(spec: DerivedSketchSpec, *, part=None,
                            source: str = '') -> Optional[tuple[str, str]]:
    """``(message, field)`` when OK must be refused. ``field`` is a widget key."""
    unit = spec.length_unit or 'mm'
    if spec.target_kind == 'face':
        if not str(spec.face or '').strip():
            return NEED_FACE, 'face'
    else:
        raw = normalize_number_text(
            '' if spec.offset_text is None else str(spec.offset_text))
        comma = offset_decimal_comma_message(raw)
        if comma is not None:
            return comma, 'offset'
        if raw == '':
            parsed = 0.0
        else:
            parsed = parse_finite(raw)
        if parsed is None:
            return offset_not_finite_message(unit), 'offset'
    if spec.name_explicit:
        names = _names_for_validation(part, source)
        message = feature_name_message(names, spec.name)
        if message is not None:
            return message, 'name'
        if str(spec.name or '').strip() == str(spec.source or '').strip():
            return f'{spec.name} cannot copy itself.', 'name'
    if spec.source:
        feature = _source_feature(part, spec.source)
        kind = str(getattr(feature, 'kind', '') or '') if feature else ''
        if kind == 'sketch_3d':
            return 'A 3-D sketch cannot be copied.', 'source'
        if feature is not None and not sketch_has_profile(_feature_sketch(feature)):
            return EMPTY_SOURCE, 'source'
    elif not spec.source:
        return NEED_SKETCH_DISABLED, 'source'
    return None


def _plain_kernel_message(exc: BaseException) -> str:
    """User-facing sentence. Never the raw ``Part.derived_sketch`` API text."""
    text = str(exc).strip()
    match = re.search(r"did not find sketch '([^']*)'", text)
    if match:
        return f"{match.group(1)} is not in this part."
    match = re.search(r"cannot derive from a 3D sketch \('([^']*)'\)", text)
    if match:
        return f"{match.group(1)} is a 3-D sketch and cannot be copied."
    if 'cannot derive from a 3D sketch' in text:
        return 'A 3-D sketch cannot be copied.'
    match = re.search(r"cannot derive '([^']*)' from itself", text)
    if match:
        return f"{match.group(1)} cannot copy itself."
    if 'from itself' in text:
        return 'A derived sketch cannot copy itself.'
    if 'chain cycles' in text:
        return 'That copy would loop back on itself.'
    match = re.search(r"Duplicate derived sketch name '([^']*)'", text)
    if match:
        return feature_name_message((match.group(1),), match.group(1)) or text
    if 'needs a reference plane or a planar face' in text:
        return 'Pick a reference plane or a planar face.'
    if 'does not resolve to a 2-D sketch' in text:
        return 'That sketch is not in this part.'
    if 'no profile to copy' in text.lower():
        return EMPTY_SOURCE
    if isinstance(exc, KeyError):
        ident = text.strip().strip("'\"")
        if ident:
            return f'{ident} is not on this part.'
    if (len(text) >= 2 and text[0] in "'\"" and text[-1] == text[0]
            and ' ' not in text[1:-1]):
        ident = text[1:-1]
        if ident:
            return f'{ident} is not on this part.'
    if 'Part.derived_sketch' in text or 'src_sketch=' in text:
        return 'That sketch cannot be copied onto that target.'
    if isinstance(exc, NameError):
        return 'The file is missing a name that line uses.'
    return text or type(exc).__name__ or UNCHANGED


def _bind_length_unit(source: str, tree, canonical: str):
    """``(source, tree, expr)`` using ensure_unit_import then _bind_unit_expr."""
    prepared = ensure_unit_import(source, canonical)
    if isinstance(prepared, Refusal):
        source, tree, expr = _bind_unit_expr(source, tree, canonical)
        return source, tree, expr
    source, spelling = prepared
    parsed = _parse(source)
    if isinstance(parsed, Refusal):
        raise ValueError(parsed.message)
    tree = parsed
    if spelling and spelling != canonical and not spelling.endswith('.' + canonical):
        return source, tree, spelling
    source, tree, expr = _bind_unit_expr(source, tree, canonical)
    return source, tree, spelling or expr


def compose_derived_sketch(source: str, spec: DerivedSketchSpec, *, part=None
                           ) -> 'SourceEdit | Refusal':
    """Bind units and append one statement. Does not exec or write."""
    original = source
    try:
        tree = _parse(source)
        if isinstance(tree, Refusal):
            return Refusal(tree.message, tree.fix or UNCHANGED)
        owner = _part_name(tree)
        if owner is None:
            return Refusal(
                'This file has no Part to add a derived sketch to.',
                UNCHANGED,
            )
        bound_spec = spec
        if spec.target_kind != 'face' and float(spec.offset) != 0.0:
            unit = spec.length_unit or document_length_unit(source, part)
            canonical = _canonical_length_name(unit)
            source, tree, expr = _bind_length_unit(source, tree, canonical)
            bound_spec = replace(spec, length_unit=expr)
        after = _last_part_line(tree, owner)
        if after <= 0:
            return Refusal(
                f'{owner} = Part(...) was not found as a top-level assignment.',
                UNCHANGED,
            )
        block = format_derived_sketch_call(owner, bound_spec)
        lines = source.split('\n')
        new = [block]
        if after > 0 and after <= len(lines) and lines[after - 1].strip():
            new = [''] + new
        out = lines[:after] + new + lines[after:]
        call_line = after + 1 + (1 if new and new[0] == '' else 0)
        text = '\n'.join(out)
        if original.endswith('\n') and not text.endswith('\n'):
            text += '\n'
        label = (
            f'Derived sketch {spec.name.strip()}'
            if spec.name_explicit and str(spec.name or '').strip()
            else 'Derived sketch'
        )
        return SourceEdit(
            text=text,
            call_line=call_line,
            summary=label,
            base=original,
        )
    except Exception as exc:
        return Refusal(_plain_kernel_message(exc), UNCHANGED)


def _run_proposed_source(text: str, *, file_path: str | None = None
                         ) -> Optional[str]:
    """One window-style runner build. Plain refusal, or None. Fail closed."""
    try:
        from kenforma.ui.runner import run_editor_buffer

        path = str(file_path) if file_path else None
        result = run_editor_buffer(text, file_path=path)
    except Exception as exc:
        return _plain_kernel_message(exc) or UNCHANGED
    if result is None:
        return UNCHANGED
    try:
        success = getattr(result, 'success', None)
        errors = tuple(getattr(result, 'errors', None) or ())
        if success is False or (success is not True and errors):
            if not errors:
                return UNCHANGED
            first = errors[0]
            message = first if isinstance(first, str) else str(first)
            return _plain_kernel_message(Exception(message)) or UNCHANGED
        if success is not True and getattr(result, 'part', None) is None:
            return UNCHANGED
    except Exception as exc:
        return _plain_kernel_message(exc) or UNCHANGED
    return None


def preflight_derived_sketch(source: str, spec: DerivedSketchSpec, *, part=None,
                             file_path: str | None = None) -> Optional[str]:
    """Build a copy of ``source`` with the new call and run it. Fail closed.

    Uses the window runner (``run_editor_buffer``), not a bare exec, so
    injected names (``__file__``, ``np``, ``math``) match F5.
    """
    refused = validate_derived_sketch(spec, part=part, source=source)
    if refused is not None:
        return refused[0]
    composed = compose_derived_sketch(source, spec, part=part)
    if isinstance(composed, Refusal):
        return composed.message or UNCHANGED
    return _run_proposed_source(composed.text, file_path=file_path)


def apply_derived_sketch(source: str, spec: DerivedSketchSpec, *, part=None,
                         file_path: str | None = None
                         ) -> 'SourceEdit | Refusal':
    """Validate, preflight the current text, and append one statement."""
    refused = validate_derived_sketch(spec, part=part, source=source)
    if refused is not None:
        return Refusal(refused[0], UNCHANGED)
    composed = compose_derived_sketch(source, spec, part=part)
    if isinstance(composed, Refusal):
        return composed
    failure = _run_proposed_source(composed.text, file_path=file_path)
    if failure:
        if failure == UNCHANGED:
            return Refusal(UNCHANGED)
        return Refusal(UNCHANGED, failure)
    return composed


def apply_derived_sketch_to_window(window, spec: DerivedSketchSpec
                                   ) -> 'SourceEdit | Refusal':
    """One ``_replace_feature_source`` write, then one no-save rebuild.

    Preflight is the current editor text. A failed rebuild undoes that
    one write, restores the prior dirty flag, and does not report success.
    """
    if window_is_assembly(window):
        refused = Refusal(ASSEMBLY_DISABLED, UNCHANGED)
        _show_window_error(window, refused)
        return refused
    source = current_source(window)
    part = getattr(window, '_last_part', None)
    prior_dirty = bool(getattr(window, '_dirty', False))
    file_path = getattr(window, '_file_path', None)
    edit = apply_derived_sketch(
        source, spec, part=part, file_path=file_path)
    if isinstance(edit, Refusal):
        _show_window_error(window, edit)
        return edit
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
            restored = try_roll_back_edit(
                window, source, edit.text,
                prior_dirty=prior_dirty, rebuild=True)
            if not restored:
                refused = Refusal(ROLLBACK_EDIT_KEPT, outcome.message)
                show_kept_edit(window, refused)
                return refused
        detail = outcome.message
        if detail:
            detail = _plain_kernel_message(Exception(detail))
        refused = Refusal(UNCHANGED, detail)
        _show_window_error(window, refused)
        return refused
    go = getattr(getattr(window, '_editor', None), 'go_to_line', None)
    if callable(go) and edit.call_line:
        go(edit.call_line)
    return edit


def bind_derived_sketch(window):
    """Zero-arg palette trigger. Imports the dialog only when fired."""

    def _run():
        from kenforma.ui.product_derived_sketch_dialog import (
            open_derived_sketch_dialog,
        )
        open_derived_sketch_dialog(window)
    return _run


def _show_window_error(window, refused: Refusal) -> None:
    bar = getattr(window, '_statusbar', None)
    show = getattr(bar, 'show_error', None)
    if callable(show):
        show(str(refused))


__all__ = (
    'ASSEMBLY_DISABLED',
    'DERIVED_SKETCH_KEYWORDS',
    'DerivedSketchSpec',
    'EMPTY_SOURCE',
    'FILE_CHANGED',
    'KEY_DERIVED_SKETCH',
    'NEED_FACE',
    'NEED_SKETCH_DISABLED',
    'PREVIEW_TIP',
    'SourceCandidate',
    'TITLE_DERIVED_SKETCH',
    'UNCHANGED',
    'apply_derived_sketch',
    'apply_derived_sketch_to_window',
    'bind_derived_sketch',
    'compose_derived_sketch',
    'declared_names_in_source',
    'default_derived_name',
    'derived_sketch_command_enabled',
    'derived_sketch_disabled_reason',
    'document_length_unit',
    'format_derived_sketch_call',
    'format_target_expr',
    'frame_summary_text',
    'has_2d_sketch',
    'link_badge_text',
    'list_planar_faces',
    'list_source_candidates',
    'next_derived_name',
    'offset_decimal_comma_message',
    'offset_not_finite_message',
    'preflight_derived_sketch',
    'sketch_has_profile',
    'target_summary',
    'validate_derived_sketch',
)
