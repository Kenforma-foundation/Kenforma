"""
kenforma.ui.product_clear_mate_override
=======================================
Ctrl+K Clear Mate Override… — source adapter. No Qt.

Always appends ``Assembly.clear_mate_override`` after the last
top-level statement (end of the script). Preview never mutates the
live assembly; preflight is ``copy.deepcopy``. After the write, a
KenformaRunner re-run must drop the chosen override or the edit
rolls back.
"""

from __future__ import annotations

import copy
import math
import os
from typing import Optional

from kenforma.assembly.configuration import (
    MATE_PARAM_ALIASES,
    is_config_id_key,
    mate_config_key,
    resolve_mate_param_key,
)
from kenforma.ui.configuration_emit import _assembly_name
from kenforma.ui.picking import Refusal
from kenforma.ui.product_extrude_conditions import (
    current_source,
    window_is_assembly,
)
from kenforma.ui.product_mate_configuration import (
    angle_unit_label,
    assembly_angle_unit,
    assembly_length_unit,
    current_assembly,
    length_unit_label,
    list_configuration_names,
)
from kenforma.ui.rebuild_after_edit import (
    ROLLBACK_EDIT_KEPT,
    run_after_edit,
    show_kept_edit,
    try_roll_back_edit,
)
from kenforma.ui.sketch_emit import SourceEdit, _parse
from kenforma.ui.source_undo import apply_replace_spans
from kenforma.ui.hole_emit import replacement_span


KEY_CLEAR_MATE_OVERRIDE = 'clear_mate_override'
TITLE = 'Clear Mate Override…'
KEYWORDS = (
    'clear mate override',
    'remove override',
    'delete override',
    'mate override',
    'reset mate',
)
GROUP = 'Assembly'
CTX = 'assembly'
OBJECT_NAME = 'clearMateOverrideDialog'
OK_TOOLTIP = 'Clear the selected override and rebuild.'

ASSEMBLY_ONLY = (
    'Clear Mate Override works on an assembly. Open an assembly document first.'
)
NEED_OVERRIDE = (
    'No configuration overrides a mate value. Override one first '
    '(Ctrl+K Configure Mate…).'
)
NEED_NAMED_MATE = (
    'This override is on an unnamed mate. Give the mate a name= in '
    'the script, then reopen Clear Mate Override…'
)
VERIFY_FAILED = (
    'The override is still set after {line!r} at line {lineno}. The '
    'edit was rolled back. Delete the override line by hand in the '
    'editor, or press OK to try again.'
)
UNCHANGED = (
    'The override was not cleared: {error} (line {lineno}). Fix that '
    'line, then press OK again.'
)
ADDED_LINE = 'Added {call} at line {line}.'

_PARAM_ORDER = ('offset', 'angle', 'radius')
_CKPT_ENV = 'KENFORMA_FEATURE_CHECKPOINTS'


def bind_clear_mate_override(window):
    """Zero-arg palette trigger. Imports the dialog only when fired."""

    def _run():
        from kenforma.ui.product_clear_dialog_base import (
            ComboClearDialog, ComboField, dialog_parent, open_clear_dialog,
        )
        reason = clear_mate_override_disabled_reason(window)
        assembly = current_assembly(window)
        dialog = ComboClearDialog(
            dialog_parent(window),
            window=window,
            object_name=OBJECT_NAME,
            title=TITLE,
            fields=(
                ComboField(
                    'Configuration', 'Configuration',
                    lambda so_far, a=assembly: configuration_combo_rows(a),
                ),
                ComboField(
                    'Override', 'Override',
                    lambda so_far, a=assembly: override_combo_rows(
                        a, so_far[0] if so_far else None),
                ),
            ),
            note_fn=lambda selection: '',
            apply_fn=apply_clear_mate_override_to_window,
            ok_tooltip=OK_TOOLTIP,
        )
        window._clear_mate_override_dialog = dialog
        open_clear_dialog(window, dialog, disabled_reason=reason)
    return _run


def clear_mate_override_disabled_reason(window) -> str:
    """Grey-row sentence. Empty when the command can run."""
    if window is None or not window_is_assembly(window):
        return ASSEMBLY_ONLY
    assembly = current_assembly(window)
    if not configurations_with_mate_overrides(assembly):
        return NEED_OVERRIDE
    return ''


def clear_mate_override_command_enabled(window) -> bool:
    return not clear_mate_override_disabled_reason(window)


def configurations_with_mate_overrides(assembly) -> tuple[str, ...]:
    """Named rows whose ``mates`` bag is non-empty, active first."""
    names = []
    for name in list_configuration_names(assembly):
        bag = _mates_bag(assembly, name)
        if bag:
            names.append(name)
    active = getattr(assembly, 'active_configuration', None) if assembly else None
    if active in names:
        names.remove(active)
        names.insert(0, active)
    return tuple(names)


def configuration_combo_rows(assembly) -> tuple[tuple[str, str], ...]:
    """``(label, value)`` for Configuration. Value is the configuration name."""
    return tuple((name, name) for name in configurations_with_mate_overrides(assembly))


def override_combo_rows(assembly, configuration) -> tuple:
    """``(label, (mate_key, param_or_None))`` for the chosen configuration.

    One row per ``(mate, param)``. A mate with more than one override
    also gets ``'{mate} — all overrides'``.
    """
    if assembly is None or not configuration:
        return ()
    mates = _mates_bag(assembly, configuration)
    if not mates:
        return ()
    rows = []
    for key in _mate_keys_in_order(assembly, mates):
        bag = mates.get(key) or {}
        params = _params_in_order(bag)
        display = _mate_display_name(assembly, key)
        selected = _selection_mate(assembly, key)
        for public, stored, value in params:
            shown = _format_override_value(assembly, stored, value)
            rows.append((
                f'{display} — {public} = {shown}',
                (selected, public),
            ))
        if len(params) > 1:
            rows.append((f'{display} — all overrides', (selected, None)))
    return tuple(rows)


def emit_clear_mate_override_call(
    host: str, configuration: str, mate: str, param: Optional[str] = None,
) -> str:
    """One ``host.clear_mate_override`` statement."""
    if param is None:
        return f'{host}.clear_mate_override({configuration!r}, {mate!r})'
    return (
        f'{host}.clear_mate_override({configuration!r}, {mate!r}, {param!r})'
    )


def added_line_message(call: str, line: int) -> str:
    return ADDED_LINE.format(call=call, line=line)


def verify_failed_message(call: str, lineno: int) -> str:
    return VERIFY_FAILED.format(line=call, lineno=lineno)


def unchanged_message(error: str, lineno: int) -> str:
    text = (error or '').strip() or 'the rebuild did not finish'
    return UNCHANGED.format(error=text, lineno=lineno)


def preflight_clear_mate_override(
    assembly, configuration: str, mate: str, param: Optional[str],
) -> str:
    """Run the public API on a deepcopy. Empty when safe.

    Unnamed-mate keys refuse :data:`NEED_NAMED_MATE` before any write.
    Fail closed: missing assembly, deepcopy failure, or any exception
    is a refusal. Does not import ``kenforma.export``.
    """
    if is_config_id_key(mate) or not str(mate or '').strip():
        return NEED_NAMED_MATE
    if assembly is None or not str(configuration or '').strip():
        return 'the assembly was not available'
    try:
        clone = copy.deepcopy(assembly)
        clear = getattr(clone, 'clear_mate_override', None)
        if not callable(clear):
            return 'clear_mate_override is not available'
        if param is None:
            clear(configuration, mate)
        else:
            clear(configuration, mate, param)
    except Exception as exc:
        return str(exc).strip() or 'preflight failed'
    return ''


def plan_clear_mate_override(
    source: str,
    configuration: str,
    mate: str,
    param: Optional[str] = None,
) -> 'SourceEdit | Refusal':
    """Append ``host.clear_mate_override`` after the last top-level statement."""
    if is_config_id_key(mate) or not str(mate or '').strip():
        return Refusal(NEED_NAMED_MATE)
    tree = _parse(source)
    if isinstance(tree, Refusal):
        return tree
    host = _assembly_name(tree)
    if not host:
        return Refusal(ASSEMBLY_ONLY)
    call = emit_clear_mate_override_call(host, configuration, mate, param)
    body = source if (not source or source.endswith('\n')) else source + '\n'
    result = body + call + '\n'
    call_line = body.count('\n') + 1
    return SourceEdit(
        text=result,
        call_line=call_line,
        summary=added_line_message(call, call_line),
        base=source,
    )


def apply_clear_mate_override(
    source: str,
    configuration: str,
    mate: str,
    param: Optional[str] = None,
    *,
    assembly=None,
) -> 'SourceEdit | Refusal':
    """Preflight, then append the clear call. No KenformaRunner here."""
    if is_config_id_key(mate) or not str(mate or '').strip():
        return Refusal(NEED_NAMED_MATE)
    edit = plan_clear_mate_override(source, configuration, mate, param)
    if isinstance(edit, Refusal):
        return edit
    pre = preflight_clear_mate_override(assembly, configuration, mate, param)
    if pre:
        if pre == NEED_NAMED_MATE:
            return Refusal(NEED_NAMED_MATE)
        return Refusal(unchanged_message(pre, edit.call_line))
    return edit


def apply_clear_mate_override_to_window(
    window, selection,
) -> 'SourceEdit | Refusal':
    """One ``_replace_feature_source`` write, seam rebuild, then verify."""
    if not window_is_assembly(window):
        refused = Refusal(ASSEMBLY_ONLY)
        _show_window_error(window, refused)
        return refused
    unpacked = _unpack_selection(selection)
    if unpacked is None:
        refused = Refusal(NEED_OVERRIDE)
        _show_window_error(window, refused)
        return refused
    configuration, mate, param = unpacked
    if is_config_id_key(mate) or not str(mate or '').strip():
        refused = Refusal(NEED_NAMED_MATE)
        _show_window_error(window, refused)
        return refused
    source = current_source(window)
    assembly = current_assembly(window)
    edit = apply_clear_mate_override(
        source, configuration, mate, param, assembly=assembly)
    if isinstance(edit, Refusal):
        _show_window_error(window, edit)
        return edit
    call = emit_clear_mate_override_call(
        _host_from_edit(edit, source), configuration, mate, param)
    lineno = edit.call_line
    prior_dirty = bool(getattr(window, '_dirty', False))
    replace_fn = getattr(window, '_replace_feature_source', None)
    wrote = False
    if callable(replace_fn):
        ok = replace_fn(edit.text, label=edit.summary)
        if not ok:
            refused = Refusal(unchanged_message(
                'the editor did not accept the edit', lineno))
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
        else:
            refused = Refusal(unchanged_message(
                'the editor did not accept the edit', lineno))
            _show_window_error(window, refused)
            return refused
    if hasattr(window, '_dirty'):
        window._dirty = True
    update = getattr(window, '_update_title', None)
    if callable(update):
        update()
    outcome = run_after_edit(window)
    if outcome.should_roll_back:
        return _roll_back(
            window, source, edit.text, prior_dirty, wrote,
            Refusal(unchanged_message(outcome.message, lineno)),
            kept_message=outcome.message)
    try:
        result = _verify_edited_source(
            edit.text, file_path=_file_path(window), use_cache=False)
    except Exception as exc:
        return _roll_back(
            window, source, edit.text, prior_dirty, wrote,
            Refusal(unchanged_message(str(exc).strip() or 'verify raised', lineno)))
    if result is None or not getattr(result, 'success', False):
        detail = _run_error(result) or 'the rebuild did not finish'
        return _roll_back(
            window, source, edit.text, prior_dirty, wrote,
            Refusal(unchanged_message(detail, lineno)))
    if _override_still_set(
            getattr(result, 'assembly', None), configuration, mate, param):
        return _roll_back(
            window, source, edit.text, prior_dirty, wrote,
            Refusal(verify_failed_message(call, lineno)))
    go = getattr(getattr(window, '_editor', None), 'go_to_line', None)
    if callable(go) and lineno:
        go(lineno)
    _show_window_ok(window, edit.summary)
    return edit


def _verify_edited_source(
    source: str, *, file_path: str = '<unsaved>', use_cache: bool = False,
):
    """Re-run the edited source with cache and checkpoints off."""
    from kenforma.runner import KenformaRunner

    saved = os.environ.get(_CKPT_ENV)
    present = _CKPT_ENV in os.environ
    try:
        if not use_cache:
            os.environ[_CKPT_ENV] = '0'
        runner = KenformaRunner()
        path = file_path or '<unsaved>'
        if path != '<unsaved>':
            return runner.run(path, source=source)
        return runner.run_source(source)
    finally:
        if present:
            os.environ[_CKPT_ENV] = saved
        else:
            os.environ.pop(_CKPT_ENV, None)


def _override_still_set(assembly, configuration, mate, param) -> bool:
    """True when the chosen override is still on the re-run assembly."""
    if assembly is None:
        return True
    try:
        bag = _mates_bag(assembly, configuration)
    except Exception:
        return True
    key = _bag_key(assembly, mate)
    if param is None:
        return key in bag
    stored = resolve_mate_param_key(param) or param
    return stored in (bag.get(key) or {})


def _run_error(result) -> str:
    for item in list(getattr(result, 'errors', None) or ()):
        text = str(item).strip() if item is not None else ''
        if text:
            return text
    text = str(getattr(result, 'exception', '') or '').strip()
    return text


def _unpack_selection(selection):
    if not isinstance(selection, tuple) or len(selection) < 2:
        return None
    configuration = selection[0]
    override = selection[1]
    if isinstance(override, tuple) and len(override) >= 2:
        mate, param = override[0], override[1]
    else:
        return None
    if not configuration or not mate:
        return None
    return str(configuration), str(mate), param


def _mates_bag(assembly, name: str) -> dict:
    if assembly is None or not name:
        return {}
    try:
        table = assembly.configuration_overrides(name) or {}
    except Exception:
        return {}
    mates = table.get('mates') or {}
    return mates if isinstance(mates, dict) else {}


def _mate_keys_in_order(assembly, mates: dict) -> list:
    ordered = []
    seen = set()
    for mate in getattr(assembly, 'mates', ()) or ():
        key = mate_config_key(assembly, mate)
        if key in mates and key not in seen:
            ordered.append(key)
            seen.add(key)
    for key in mates:
        if key not in seen:
            ordered.append(key)
    return ordered


def _params_in_order(bag: dict) -> list:
    found = []
    seen = set()
    for public in _PARAM_ORDER:
        stored = resolve_mate_param_key(public)
        if stored in bag:
            found.append((public, stored, bag[stored]))
            seen.add(stored)
    for stored, value in bag.items():
        if stored in seen:
            continue
        public = _public_param(stored)
        found.append((public, stored, value))
    return found


def _public_param(stored: str) -> str:
    for public, key in MATE_PARAM_ALIASES.items():
        if key == stored:
            return public
    return stored


def _mate_display_name(assembly, key: str) -> str:
    for mate in getattr(assembly, 'mates', ()) or ():
        if mate_config_key(assembly, mate) == key:
            name = str(getattr(mate, 'name', '') or '').strip()
            return name or key
    return key


def _selection_mate(assembly, key: str) -> str:
    """Public mate name when the mate is named, else the config-id key."""
    return _named_mate_for_key(assembly, key) or key


def _named_mate_for_key(assembly, key: str) -> str:
    for mate in getattr(assembly, 'mates', ()) or ():
        if mate_config_key(assembly, mate) == key:
            return str(getattr(mate, 'name', '') or '').strip()
    return ''


def _bag_key(assembly, mate_name_or_key: str) -> str:
    """Lookup key in ``configuration_overrides()['mates']``."""
    if is_config_id_key(mate_name_or_key):
        return mate_name_or_key
    try:
        live = assembly.get_mate(mate_name_or_key)
    except Exception:
        return mate_name_or_key
    return mate_config_key(assembly, live) or mate_name_or_key


def _format_magnitude(value) -> str:
    number = float(value)
    if not math.isfinite(number):
        return repr(number)
    if math.isclose(number, round(number), abs_tol=1e-9):
        return str(int(round(number)))
    text = repr(number)
    if text.endswith('.0'):
        return text[:-2]
    return text


def _format_override_value(assembly, stored_key: str, stored) -> str:
    """``2 mm`` / ``30 degree`` from the SI value the configuration stores."""
    from kenforma.units import cm, degree, inch, meter, mm, radian

    if hasattr(stored, 'to') and hasattr(stored, 'magnitude'):
        number = float(stored.magnitude)
        if stored_key.endswith('_rad') or 'degree' in str(getattr(stored, 'units', '')):
            unit_name = angle_unit_label(assembly_angle_unit(assembly))
            unit = {'degree': degree, 'radian': radian}.get(unit_name, degree)
            mag = float(stored.to(unit).magnitude)
            return f'{_format_magnitude(mag)} {unit_name}'
        unit_name = length_unit_label(assembly_length_unit(assembly))
        unit = {'mm': mm, 'inch': inch, 'cm': cm, 'meter': meter}.get(unit_name, mm)
        mag = float(stored.to(unit).magnitude)
        return f'{_format_magnitude(mag)} {unit_name}'
    number = float(stored)
    if stored_key.endswith('_si'):
        unit_name = length_unit_label(assembly_length_unit(assembly))
        unit = {'mm': mm, 'inch': inch, 'cm': cm, 'meter': meter}.get(unit_name, mm)
        mag = float((number * meter).to(unit).magnitude)
        return f'{_format_magnitude(mag)} {unit_name}'
    if stored_key.endswith('_rad'):
        unit_name = angle_unit_label(assembly_angle_unit(assembly))
        unit = {'degree': degree, 'radian': radian}.get(unit_name, degree)
        mag = float((number * radian).to(unit).magnitude)
        return f'{_format_magnitude(mag)} {unit_name}'
    return _format_magnitude(number)


def _host_from_edit(edit, source: str) -> str:
    tree = _parse(edit.text if edit is not None else source)
    if isinstance(tree, Refusal):
        return 'assembly'
    return _assembly_name(tree) or 'assembly'


def _file_path(window) -> str:
    path = getattr(window, '_file_path', None)
    if path is None:
        return '<unsaved>'
    text = str(path)
    return text if text else '<unsaved>'


def _roll_back(window, before, after, prior_dirty, wrote, refused, *,
               kept_message=None):
    if wrote:
        restored = try_roll_back_edit(
            window, before, after, prior_dirty=prior_dirty, rebuild=True)
        if not restored:
            kept = Refusal(ROLLBACK_EDIT_KEPT, kept_message or str(refused))
            show_kept_edit(window, kept)
            return kept
    _show_window_error(window, refused)
    return refused


def _show_window_error(window, refused: Refusal) -> None:
    bar = getattr(window, '_statusbar', None)
    show = getattr(bar, 'show_error', None)
    if callable(show):
        show(str(refused))


def _show_window_ok(window, text: str) -> None:
    bar = getattr(window, '_statusbar', None)
    show = getattr(bar, 'show_message', None)
    if callable(show):
        show(text)


__all__ = (
    'ADDED_LINE',
    'ASSEMBLY_ONLY',
    'CTX',
    'GROUP',
    'KEY_CLEAR_MATE_OVERRIDE',
    'KEYWORDS',
    'NEED_NAMED_MATE',
    'NEED_OVERRIDE',
    'OBJECT_NAME',
    'OK_TOOLTIP',
    'TITLE',
    'UNCHANGED',
    'VERIFY_FAILED',
    'added_line_message',
    'apply_clear_mate_override',
    'apply_clear_mate_override_to_window',
    'bind_clear_mate_override',
    'clear_mate_override_command_enabled',
    'clear_mate_override_disabled_reason',
    'configuration_combo_rows',
    'configurations_with_mate_overrides',
    'emit_clear_mate_override_call',
    'override_combo_rows',
    'plan_clear_mate_override',
    'preflight_clear_mate_override',
    'unchanged_message',
    'verify_failed_message',
)
