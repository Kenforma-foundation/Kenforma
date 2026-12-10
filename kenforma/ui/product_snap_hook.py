"""
kenforma.ui.product_snap_hook
=============================
Ctrl+K Snap Hook… — source adapter. No Qt.

Authors one ``part.snap_hook`` on a named planar face through the
existing ``_replace_feature_source`` / ``run_after_edit`` seams.
Preview never cuts the live Part; preflight runs on
``copy.deepcopy`` of the evaluated Part.
"""

from __future__ import annotations

import copy
import keyword
import math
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
    shown_length_unit,
    window_is_assembly,
)
from kenforma.ui.rebuild_after_edit import roll_back_edit, run_after_edit
from kenforma.ui.sketch_emit import SourceEdit, _parse, _part_name
from kenforma.ui.source_undo import apply_replace_spans


KEY_SNAP_HOOK = 'snap_hook'
TITLE_SNAP_HOOK = 'Snap Hook…'
SNAP_HOOK_KEYWORDS = (
    'snap', 'snap fit', 'cantilever', 'clip', 'latch', 'fastening',
)

ASSEMBLY_REFUSAL = 'Open a part document first.'
NEED_FACE = 'Run the part first.'
UNCHANGED = 'The feature was not added. The feature tree is unchanged.'
BAD_LENGTH = '{field} must be a positive number in {length_unit}.'
BAD_AT = (
    'Hook position must be two numbers in {length_unit} '
    '(U and V on the face sketch).'
)
HOOK_NOT_BELOW = 'Hook height must be less than the body height.'
NO_FIT = (
    'The hook does not fit at ({u}, {v}) {length_unit} on {face}. '
    'Move it so the whole hook sits on the face.'
)
NEED_FRAMED_FACE = (
    '{face} is not a flat sketch face. '
    'Pick a flat face such as a top face.'
)
_OFF_FACE_KERNEL = 'Part.snap_hook(at=...) is not on face '
_NEEDS_FRAME_KERNEL = (
    'Part.snap_hook needs a framed planar face; {face!r} has no frame.'
)
_NOT_PLANAR_KERNEL = (
    'snap_hook needs a planar face; {face!r} is not planar.'
)
INVALID_FEATURE_NAME = 'A feature name must be a Python identifier.'
RESERVED_FEATURE_NAME = "A feature name cannot be 'part'."

_SEED_MM = ('4', '8', '2', '1.5')
_SEED_INCH = ('0.16', '0.32', '0.08', '0.06')


@dataclass(frozen=True)
class SnapHookSpec:
    """Validated Snap Hook form. ``hook_height`` None uses the API default."""

    face: str
    at_u: float
    at_v: float
    width: float
    height: float
    depth: float
    lip: float
    length_unit: str
    hook_height: Optional[float] = None
    name: Optional[str] = None


def length_unit_label(unit: str) -> str:
    """Python identifier for a displayed length unit (``in`` → ``inch``)."""
    return _canonical_length_name(unit)


def bad_length_message(field: str, length_unit: str) -> str:
    return BAD_LENGTH.format(
        field=field, length_unit=shown_length_unit(length_unit),
    )


def bad_at_message(length_unit: str) -> str:
    return BAD_AT.format(length_unit=shown_length_unit(length_unit))


def off_face_message(spec: SnapHookSpec) -> str:
    """Why-and-remedy sentence when the hook footprint misses the face."""
    return NO_FIT.format(
        u=_format_magnitude(spec.at_u),
        v=_format_magnitude(spec.at_v),
        length_unit=shown_length_unit(spec.length_unit),
        face=spec.face,
    )


def echoed_numeric_text(text) -> str:
    """Strip-only echo of typed text. Never the folded parse form."""
    return ('' if text is None else str(text)).strip()


def seed_size_texts(length_unit: str) -> tuple[str, str, str, str]:
    """``(width, height, depth, lip)`` seeds. UI only, not stored."""
    if length_unit_label(length_unit) == 'inch':
        return _SEED_INCH
    from kenforma.ui._unit_seed import mm_seed_texts
    return mm_seed_texts(_SEED_MM, length_unit)


def snap_hook_disabled_reason(window) -> str:
    """Grey-row sentence. Empty when the command can run."""
    if window is None:
        return NEED_FACE
    if window_is_assembly(window):
        return ASSEMBLY_REFUSAL
    part = getattr(window, '_last_part', None)
    if part is None or not list_named_faces(part):
        return NEED_FACE
    return ''


def snap_hook_command_enabled(window) -> bool:
    return not snap_hook_disabled_reason(window)


def snap_hook_name_error(name, part=None) -> str:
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
    """Finite length, decimal-comma hint, or the field's refusal.

    Typed numbers go through ``normalize_numeric_text`` then ``float``
    and a finite check. Raw ``float()`` is not used: ``'1_0'`` must
    refuse.
    """
    original = '' if text is None else str(text)
    raw = normalize_numeric_text(text)
    if not raw:
        if empty_ok:
            return None, ''
        return None, bad_message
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
    hint = decimal_comma_hint(original)
    if hint is not None:
        return None, hint
    return None, bad_message


def validate_snap_hook_input(
    *,
    face: str,
    at_u_text: str,
    at_v_text: str,
    width_text: str,
    height_text: str,
    depth_text: str,
    lip_text: str,
    hook_height_text: str = '',
    name: str = '',
    length_unit: str = 'mm',
    part=None,
) -> tuple[Optional[SnapHookSpec], str, str]:
    """``(spec, error, field)``. ``field`` is face/at/width/height/…"""
    ident = str(face or '').strip()
    faces = list_named_faces(part)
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
    width, width_error = parse_length_text(
        width_text, positive=True, empty_ok=False,
        bad_message=bad_length_message('Width', unit),
    )
    if width_error:
        return None, width_error, 'width'
    height, height_error = parse_length_text(
        height_text, positive=True, empty_ok=False,
        bad_message=bad_length_message('Height', unit),
    )
    if height_error:
        return None, height_error, 'height'
    depth, depth_error = parse_length_text(
        depth_text, positive=True, empty_ok=False,
        bad_message=bad_length_message('Depth', unit),
    )
    if depth_error:
        return None, depth_error, 'depth'
    lip, lip_error = parse_length_text(
        lip_text, positive=True, empty_ok=False,
        bad_message=bad_length_message('Lip', unit),
    )
    if lip_error:
        return None, lip_error, 'lip'
    hook_height, hook_error = parse_length_text(
        hook_height_text, positive=True, empty_ok=True,
        bad_message=bad_length_message('Hook height', unit),
    )
    if hook_error:
        return None, hook_error, 'hook_height'
    if hook_height is not None and hook_height >= height:
        return None, HOOK_NOT_BELOW, 'hook_height'
    name_error = snap_hook_name_error(name, part)
    if name_error:
        return None, name_error, 'name'
    feature_name = str(name or '').strip() or None
    return SnapHookSpec(
        face=ident,
        at_u=at_u,
        at_v=at_v,
        width=width,
        height=height,
        depth=depth,
        lip=lip,
        length_unit=unit,
        hook_height=hook_height,
        name=feature_name,
    ), '', ''


def preflight_snap_hook(part, spec: SnapHookSpec) -> str:
    """Run the exact ``Part.snap_hook`` on a deepcopy. Empty when safe.

    Fail closed: missing part, deepcopy failure, or any exception
    (including one with an empty message) is a refusal. Hook height
    vs body height is refused here so the kernel is not called.
    """
    if part is None or spec is None:
        return UNCHANGED
    if spec.hook_height is not None and spec.hook_height >= spec.height:
        return HOOK_NOT_BELOW
    try:
        clone = copy.deepcopy(part)
        _call_snap_hook_on_part(clone, spec)
    except Exception as exc:
        return _map_kernel_preflight(spec, _exception_message(exc))
    return ''


def emit_snap_hook_call(
    spec: SnapHookSpec,
    *,
    host: str = 'part',
    length_unit: str = '',
) -> str:
    """One ``part.snap_hook`` statement.

    Face and ``at`` are positional. Width/height/depth/lip are
    keywords. ``hook_height=`` / ``name=`` only when set.
    """
    unit = _unit_expr(length_unit or spec.length_unit)
    at = (
        f'({_format_magnitude(spec.at_u)} * {unit}, '
        f'{_format_magnitude(spec.at_v)} * {unit})'
    )
    parts = [
        f'{spec.face!r}',
        at,
        f'width={_format_magnitude(spec.width)} * {unit}',
        f'height={_format_magnitude(spec.height)} * {unit}',
        f'depth={_format_magnitude(spec.depth)} * {unit}',
        f'lip={_format_magnitude(spec.lip)} * {unit}',
    ]
    if spec.hook_height is not None:
        parts.append(
            f'hook_height={_format_magnitude(spec.hook_height)} * {unit}')
    if spec.name:
        parts.append(f'name={spec.name!r}')
    return f'{host}.snap_hook({", ".join(parts)})'


def apply_snap_hook(
    source: str,
    spec: SnapHookSpec,
    *,
    part=None,
) -> 'SourceEdit | Refusal':
    """Insert one snap-hook call after the last part line."""
    original = source
    clash = snap_hook_name_error(spec.name or '', part)
    if clash:
        return _refuse(clash)
    pre = preflight_snap_hook(part, spec)
    if pre:
        return _refuse(pre)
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
    call = emit_snap_hook_call(spec, host=owner, length_unit=unit_expr)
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
        summary=f'Snap Hook {spec.face}',
        base=original,
    )


def apply_snap_hook_to_window(
    window, spec: SnapHookSpec,
) -> 'SourceEdit | Refusal':
    """One ``_replace_feature_source`` write, then rerun."""
    if window_is_assembly(window):
        refused = _refuse(ASSEMBLY_REFUSAL)
        _show_window_error(window, refused)
        return refused
    source = current_source(window)
    part = getattr(window, '_last_part', None)
    edit = apply_snap_hook(source, spec, part=part)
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


def bind_snap_hook(window):
    """Zero-arg palette trigger. Imports the dialog only when fired."""

    def _run():
        from kenforma.ui.product_snap_hook_dialog import (
            open_snap_hook_dialog,
        )
        open_snap_hook_dialog(window)
    return _run


def _unit_expr(length_unit: str) -> str:
    """Keep the spelling ``_bind_unit_expr`` returned (``m``, ``mm``, …)."""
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


def _call_snap_hook_on_part(part, spec: SnapHookSpec) -> None:
    unit = spec.length_unit
    kwargs = {
        'width': _quantity(spec.width, unit),
        'height': _quantity(spec.height, unit),
        'depth': _quantity(spec.depth, unit),
        'lip': _quantity(spec.lip, unit),
    }
    if spec.hook_height is not None:
        kwargs['hook_height'] = _quantity(spec.hook_height, unit)
    if spec.name:
        kwargs['name'] = spec.name
    at = (_quantity(spec.at_u, unit), _quantity(spec.at_v, unit))
    part.snap_hook(spec.face, at, **kwargs)


def _exception_message(exc) -> str:
    text = '' if exc is None else str(exc).strip()
    return text or UNCHANGED


def _map_kernel_preflight(spec: SnapHookSpec, text: str) -> str:
    """Replace footprint and frameless kernel sentences with why-and-remedy."""
    expected = f'{_OFF_FACE_KERNEL}{spec.face!r}.'
    if text == expected:
        return off_face_message(spec)
    if text == _NEEDS_FRAME_KERNEL.format(face=spec.face):
        return NEED_FRAMED_FACE.format(face=spec.face)
    if _NOT_PLANAR_KERNEL.format(face=spec.face) in text:
        return NEED_FRAMED_FACE.format(face=spec.face)
    return text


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
    'BAD_AT',
    'BAD_LENGTH',
    'HOOK_NOT_BELOW',
    'INVALID_FEATURE_NAME',
    'KEY_SNAP_HOOK',
    'NEED_FACE',
    'NEED_FRAMED_FACE',
    'NO_FIT',
    'RESERVED_FEATURE_NAME',
    'SNAP_HOOK_KEYWORDS',
    'SnapHookSpec',
    'TITLE_SNAP_HOOK',
    'UNCHANGED',
    'apply_snap_hook',
    'apply_snap_hook_to_window',
    'bad_at_message',
    'bad_length_message',
    'bind_snap_hook',
    'echoed_numeric_text',
    'emit_snap_hook_call',
    'length_unit_label',
    'off_face_message',
    'parse_length_text',
    'preflight_snap_hook',
    'seed_size_texts',
    'snap_hook_command_enabled',
    'snap_hook_disabled_reason',
    'snap_hook_name_error',
    'validate_snap_hook_input',
)
