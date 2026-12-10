"""
kenforma.ui.product_mate_configuration
======================================
Ctrl+K Configure Mate… — source adapter. No Qt.

Writes ``Assembly.set_mate_suppressed`` and/or
``Assembly.set_mate_override`` for one mate on one configuration
through the existing ``_replace_feature_source`` / ``run_after_edit``
seams. Placement reuses :mod:`kenforma.ui.configuration_emit`
(``top_level_insert_after``, ``later_override_conflict``,
``insert_after_line``, ``relocate_early_overrides``). Preflight is a
deepcopy of the live assembly plus those public APIs. It does not
import ``kenforma.export`` or evaluate B-rep.
"""

from __future__ import annotations

import ast
import copy
import math
from dataclasses import dataclass
from typing import Optional

from kenforma.assembly.configuration import (
    MATE_UNKNOWN,
    MATE_UNKNOWN_PARAM,
    resolve_mate_param_key,
)
from kenforma.ui._numeric_text import (
    decimal_comma_hint,
    normalize_numeric_text,
    unit_suffix_hint,
)
from kenforma.ui.configuration_emit import (
    INSERT_ATTRS,
    LATER_OVERRIDE,
    MATE_DEFINITION_ATTRS,
    MATE_OVERRIDE_ATTR,
    MATE_OVERRIDE_ATTRS,
    MATE_SUPPRESS_ATTR,
    NEED_LITERAL_ADD,
    _assembly_name,
    _attr_calls,
    _call_could_override,
    _delete_statement_lines,
    _require_single_host,
    insert_after_line,
    later_override_conflict,
    relocate_early_overrides,
    top_level_insert_after,
)
from kenforma.ui.product_component_configuration import wrap_code_tokens
from kenforma.ui.picking import Refusal
from kenforma.ui.product_extrude_conditions import (
    _bind_unit_expr,
    _canonical_angle_name,
    _canonical_length_name,
    current_source,
    window_is_assembly,
)
from kenforma.ui.rebuild_after_edit import (
    ROLLBACK_EDIT_KEPT,
    run_after_edit,
    show_kept_edit,
    try_roll_back_edit,
)
from kenforma.ui.sketch_emit import SourceEdit, _parse


KEY_MATE_CONFIGURATION = 'mate_configuration'
TITLE_MATE_CONFIGURATION = 'Configure Mate…'
MATE_CONFIGURATION_KEYWORDS = (
    'mate configuration',
    'configure mate',
    'suppress mate',
    'mate override',
    'configuration',
)
GROUP_MATE_CONFIGURATION = 'Assembly'
CTX_MATE_CONFIGURATION = 'assembly'

ASSEMBLY_ONLY = (
    'Configure Mate works on an assembly. Open an assembly document first.'
)
NEED_CONFIGURATION = (
    'Add a configuration first: right-click in the Configurations '
    'dock and choose Add….'
)
NEED_MATE = 'Add a mate first, then configure it.'
NO_PARAMETER = (
    '{mate} has no value to override. Choose Suppressed instead, or pick '
    'a Distance, Angle or Tangent mate.'
)
BAD_LENGTH = (
    'Value must be a number in {length_unit}. Type a distance such as 2.'
)
BAD_ANGLE = (
    'Value must be a number in {angle_unit}. Type an angle such as 30.'
)
BAD_RADIUS = 'Radius must be greater than 0 {length_unit}'
UNCHANGED = (
    'The configuration was not changed. Fix the error that follows, '
    'then press OK again.'
)

SUPPRESSED_KEEP = '(keep)'
SUPPRESSED_YES = 'Suppressed'
SUPPRESSED_NO = 'Not suppressed'
SUPPRESSED_CHOICES = (SUPPRESSED_KEEP, SUPPRESSED_YES, SUPPRESSED_NO)

SET_SUPPRESS = MATE_SUPPRESS_ATTR
SET_OVERRIDE = MATE_OVERRIDE_ATTR

MATE_PLACE_ATTRS = frozenset(INSERT_ATTRS | MATE_DEFINITION_ATTRS)

_KIND_PARAM = {
    'OFFSET': ('offset', 'length'),
    'DISTANCE': ('offset', 'length'),
    'ANGLE': ('angle', 'angle'),
    'TANGENT': ('radius', 'length'),
}


@dataclass(frozen=True)
class MateConfigurationSpec:
    """Validated Configure Mate form. ``None`` fields are not written."""

    configuration: str
    mate: str
    suppressed: Optional[bool]
    param: Optional[str]
    value: Optional[float]
    length_unit: str
    angle_unit: str


def length_unit_label(unit: str) -> str:
    """Python identifier for a displayed length unit (``in`` → ``inch``)."""
    return _canonical_length_name(unit)


def angle_unit_label(unit: str) -> str:
    """Python identifier for a displayed angle unit (``deg`` → ``degree``)."""
    return _canonical_angle_name(unit)


def assembly_length_unit(assembly) -> str:
    """Display length unit from ``Assembly._units``, else ``mm``."""
    return _assembly_unit_name(assembly, 'length', 'mm')


def assembly_angle_unit(assembly) -> str:
    """Display angle unit from ``Assembly._units``, else ``degree``."""
    return _assembly_unit_name(assembly, 'angle', 'degree')


def value_unit_label(param, length_unit: str, angle_unit: str) -> str:
    """Unit caption next to Value. Tangent is ``radius (mm)``."""
    if param == 'angle':
        return angle_unit_label(angle_unit)
    length = length_unit_label(length_unit)
    if param == 'radius':
        return f'radius ({length})'
    return length


def bad_length_message(length_unit: str) -> str:
    return BAD_LENGTH.format(length_unit=length_unit_label(length_unit))


def bad_angle_message(angle_unit: str) -> str:
    return BAD_ANGLE.format(angle_unit=angle_unit_label(angle_unit))


def bad_radius_message(length_unit: str) -> str:
    return BAD_RADIUS.format(length_unit=length_unit_label(length_unit))


def no_parameter_message(mate: str) -> str:
    return NO_PARAMETER.format(mate=mate)


def echoed_numeric_text(text) -> str:
    """Strip-only echo of typed text. Never the folded parse form."""
    return ('' if text is None else str(text)).strip()


def current_assembly(window):
    """Live assembly on ``window._mate_result``, or ``None``."""
    return getattr(getattr(window, '_mate_result', None), 'assembly', None)


def list_configuration_names(assembly) -> tuple[str, ...]:
    """Named rows on the assembly, in table order."""
    names = getattr(assembly, 'configurations', None) if assembly is not None else None
    if not names:
        return ()
    return tuple(str(name) for name in names if str(name).strip())


def list_named_mates(assembly) -> tuple[str, ...]:
    """Mate names the dialog can configure, in declaration order."""
    names = []
    for mate in getattr(assembly, 'mates', ()) or ():
        name = str(getattr(mate, 'name', '') or '').strip()
        if name:
            names.append(name)
    return tuple(names)


def default_mate_selection(names) -> str:
    """First mate in source order. Does not prefer a name such as ``gap``."""
    for name in names or ():
        text = str(name or '').strip()
        if text:
            return text
    return ''


def should_clear_stale_value(previous, current) -> bool:
    """True when the Value field would be read as a different parameter."""
    return previous != current


def mate_kind_name(mate) -> str:
    """``OFFSET`` / ``ANGLE`` / ``TANGENT`` / ``COINCIDENT`` / …"""
    kind = getattr(mate, 'kind', None)
    name = getattr(kind, 'name', None)
    if isinstance(name, str) and name.strip():
        return name.strip().upper()
    text = str(kind or '').strip().upper()
    if '.' in text:
        text = text.rsplit('.', 1)[-1]
    return text


def param_for_mate(mate) -> Optional[tuple[str, str]]:
    """``(param, dim)`` for a Distance / Angle / Tangent mate, else ``None``.

    ``param`` is the public spelling ``offset`` / ``angle`` / ``radius``.
    ``dim`` is ``'length'`` or ``'angle'``.
    """
    return _KIND_PARAM.get(mate_kind_name(mate))


def find_named_mate(assembly, name: str):
    """First live mate named ``name``, or ``None``."""
    wanted = str(name or '').strip()
    if not wanted or assembly is None:
        return None
    for mate in getattr(assembly, 'mates', ()) or ():
        if str(getattr(mate, 'name', '') or '').strip() == wanted:
            return mate
    return None


def mate_configuration_disabled_reason(window) -> str:
    """Grey-row sentence. Empty when the command can run."""
    if window is None or not window_is_assembly(window):
        return ASSEMBLY_ONLY
    assembly = current_assembly(window)
    if not list_configuration_names(assembly):
        return NEED_CONFIGURATION
    if not list_named_mates(assembly):
        return NEED_MATE
    return ''


def mate_configuration_command_enabled(window) -> bool:
    return not mate_configuration_disabled_reason(window)


def parse_value_text(
    text,
    *,
    bad_message: str,
    empty_ok: bool = True,
    unit=None,
) -> tuple[Optional[float], str]:
    """Finite number, decimal-comma hint, or the field's refusal.

    Typed numbers go through ``normalize_numeric_text`` then ``float``
    and a finite check. Raw ``float()`` is not used: ``'1_0'`` must
    refuse. A number-plus-unit suffix still refuses; ``unit`` only
    names the field in the copy.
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
        return value, ''
    hint = decimal_comma_hint(original)
    if hint is not None:
        return None, hint
    if unit:
        suffix = unit_suffix_hint(original, unit)
        if suffix is not None:
            return None, suffix
    return None, bad_message


def radius_is_positive(value) -> bool:
    """Tangent radius must be a finite number greater than zero."""
    try:
        number = float(value)
    except (TypeError, ValueError):
        return False
    return math.isfinite(number) and number > 0


def _suppressed_from_choice(choice: str) -> Optional[bool]:
    text = ('' if choice is None else str(choice)).strip()
    if text == SUPPRESSED_YES:
        return True
    if text == SUPPRESSED_NO:
        return False
    return None


def validate_mate_configuration_input(
    *,
    configuration: str,
    mate: str,
    suppressed_choice: str = SUPPRESSED_KEEP,
    value_text: str = '',
    length_unit: str = 'mm',
    angle_unit: str = 'degree',
    assembly=None,
) -> tuple[Optional[MateConfigurationSpec], str, str]:
    """``(spec, error, field)``. ``field`` is configuration/mate/value."""
    if assembly is not None:
        length_unit = length_unit or assembly_length_unit(assembly)
        angle_unit = angle_unit or assembly_angle_unit(assembly)
    configs = list_configuration_names(assembly)
    config_name = str(configuration or '').strip()
    if not config_name or (assembly is not None and config_name not in configs):
        return None, NEED_CONFIGURATION, 'configuration'
    mates = list_named_mates(assembly)
    mate_name = str(mate or '').strip()
    if not mate_name or (assembly is not None and mate_name not in mates):
        return None, NEED_MATE, 'mate'
    live = find_named_mate(assembly, mate_name)
    param_dim = param_for_mate(live) if live is not None else None
    param = param_dim[0] if param_dim else None
    dim = param_dim[1] if param_dim else None
    suppressed = _suppressed_from_choice(suppressed_choice)
    typed = echoed_numeric_text(value_text)
    if typed and param is None:
        if suppressed is None:
            return None, no_parameter_message(mate_name), 'value'
        typed = ''
    unit_len = length_unit or 'mm'
    unit_ang = angle_unit or 'degree'
    value = None
    if typed:
        if dim == 'angle':
            bad = bad_angle_message(unit_ang)
            labelled = angle_unit_label(unit_ang)
        else:
            bad = bad_length_message(unit_len)
            labelled = length_unit_label(unit_len)
        try:
            value, error = parse_value_text(
                value_text, bad_message=bad, unit=labelled)
        except TypeError:
            value, error = parse_value_text(value_text, bad_message=bad)
        if error:
            return None, error, 'value'
        if param == 'radius' and value is not None and not radius_is_positive(value):
            return None, bad_radius_message(unit_len), 'value'
    if suppressed is None and value is None:
        return None, '', ''
    return MateConfigurationSpec(
        configuration=config_name,
        mate=mate_name,
        suppressed=suppressed,
        param=param if value is not None else None,
        value=value,
        length_unit=unit_len,
        angle_unit=unit_ang,
    ), '', ''


def _quantity(value: float, *, param: str, length_unit: str, angle_unit: str):
    from kenforma.units import cm, degree, inch, meter, mm, radian
    if param == 'angle':
        token = angle_unit_label(angle_unit)
        unit = {'degree': degree, 'radian': radian}.get(token, degree)
        return float(value) * unit
    token = length_unit_label(length_unit)
    unit = {'mm': mm, 'inch': inch, 'cm': cm, 'meter': meter}.get(token, mm)
    return float(value) * unit


def _map_preflight_error(message: str, spec: MateConfigurationSpec) -> str:
    text = (message or '').strip()
    if not text:
        return UNCHANGED
    if text == MATE_UNKNOWN.format(name=spec.mate):
        return NEED_MATE
    if spec.param:
        unknown = MATE_UNKNOWN_PARAM.format(mate=spec.mate, param=spec.param)
        if text == unknown:
            return no_parameter_message(spec.mate)
    if 'has no parameter' in text:
        return no_parameter_message(spec.mate)
    if text.startswith('No mate is named'):
        return NEED_MATE
    return text


def preflight_mate_configuration(assembly, spec: MateConfigurationSpec) -> str:
    """Run the public APIs on a deepcopy. Empty when safe.

    Fail closed: missing assembly, deepcopy failure, or any exception
    (including one with an empty message) is a refusal.
    """
    if assembly is None or spec is None:
        return UNCHANGED
    try:
        clone = copy.deepcopy(assembly)
        if spec.suppressed is not None:
            clone.set_mate_suppressed(
                spec.configuration, spec.mate, spec.suppressed)
        if spec.value is not None and spec.param:
            clone.set_mate_override(
                spec.configuration, spec.mate, spec.param,
                _quantity(
                    spec.value, param=spec.param,
                    length_unit=spec.length_unit,
                    angle_unit=spec.angle_unit,
                ),
            )
    except Exception as exc:
        return _map_preflight_error(_exception_message(exc), spec)
    return ''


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


def _unit_expr_for_param(spec: MateConfigurationSpec, bound: str = '') -> str:
    """Bound spelling (``mm``, ``u.degree``) for the override magnitude."""
    if spec.param == 'angle':
        raw = (bound or spec.angle_unit or 'degree').strip() or 'degree'
        if '.' in raw:
            return raw
        return angle_unit_label(raw)
    raw = (bound or spec.length_unit or 'mm').strip() or 'mm'
    if '.' in raw:
        return raw
    return length_unit_label(raw)


def emit_mate_suppress_call(
    spec: MateConfigurationSpec, *, host: str = 'assembly',
) -> str:
    """One ``host.set_mate_suppressed`` statement."""
    flag = 'True' if spec.suppressed else 'False'
    return (
        f'{host}.{SET_SUPPRESS}({spec.configuration!r}, {spec.mate!r}, '
        f'{flag})'
    )


def emit_mate_override_call(
    spec: MateConfigurationSpec,
    *,
    host: str = 'assembly',
    unit_expr: str = '',
) -> str:
    """One ``host.set_mate_override`` statement."""
    unit = _unit_expr_for_param(spec, unit_expr)
    mag = _format_magnitude(spec.value)
    return (
        f'{host}.{SET_OVERRIDE}({spec.configuration!r}, {spec.mate!r}, '
        f'{spec.param!r}, {mag} * {unit})'
    )


def emit_mate_configuration_calls(
    spec: MateConfigurationSpec,
    *,
    host: str = 'assembly',
    unit_expr: str = '',
) -> tuple[str, ...]:
    """Zero, one, or two statements in suppress-then-override order."""
    lines = []
    if spec.suppressed is not None:
        lines.append(emit_mate_suppress_call(spec, host=host))
    if spec.value is not None and spec.param:
        lines.append(emit_mate_override_call(
            spec, host=host, unit_expr=unit_expr))
    return tuple(lines)


def apply_mate_configuration(
    source: str,
    spec: MateConfigurationSpec,
    *,
    assembly=None,
) -> 'SourceEdit | Refusal':
    """Write suppress and/or override after add and mate definitions."""
    original = source
    if spec is None or (
            spec.suppressed is None and spec.value is None):
        return Refusal(UNCHANGED)
    pre = preflight_mate_configuration(assembly, spec)
    if pre:
        return Refusal(pre)
    tree = _parse(source)
    if isinstance(tree, Refusal):
        return tree
    checked = _require_single_host(tree)
    if isinstance(checked, Refusal):
        return Refusal(ASSEMBLY_ONLY)
    host, kind = checked
    if kind != 'assembly' or not _assembly_name(tree) or not host:
        return Refusal(ASSEMBLY_ONLY)
    names = (spec.mate,)
    reason = top_level_insert_after(
        source, spec.configuration, names, **_place_kwargs())
    if reason:
        return Refusal(reason)
    reason = later_override_conflict(
        source, spec.configuration, names, **_place_kwargs())
    if reason:
        return Refusal(reason)
    text = original
    unit_expr = ''
    if spec.value is not None and spec.param:
        if spec.param == 'angle':
            canon = angle_unit_label(spec.angle_unit)
        else:
            canon = length_unit_label(spec.length_unit)
        bound = _bind_unit_expr(text, tree, canon)
        if isinstance(bound, Refusal):
            return bound
        text, tree, unit_expr = bound
    wanted = emit_mate_configuration_calls(
        spec, host=host, unit_expr=unit_expr)
    if not wanted:
        return Refusal(UNCHANGED)
    existing = _existing_calls(
        tree, host, spec.configuration, spec.mate, spec.param)
    replacements = []
    extras = []
    inserts = []
    wanted_by_attr = {}
    for line in wanted:
        if f'.{SET_SUPPRESS}(' in line:
            wanted_by_attr[SET_SUPPRESS] = line
        elif f'.{SET_OVERRIDE}(' in line:
            wanted_by_attr[SET_OVERRIDE] = line
    for attr, line in wanted_by_attr.items():
        nodes = existing.get(attr) or ()
        if nodes:
            replacements.append((nodes[0], line))
            extras.extend(nodes[1:])
        else:
            inserts.append(line)
    drop = [node for node, _line in replacements] + extras
    anchor = insert_after_line(
        text, spec.configuration, names, **_place_kwargs())
    anchor = _anchor_past_unreplaced(tree, host, spec, drop, anchor)
    text, relocated = relocate_early_overrides(text, drop, anchor)
    if relocated:
        inserts = list(wanted)
        replacements = []
        call_line = 0
    else:
        if extras:
            text = _delete_statement_lines(text, extras)
        for node, line in sorted(
                replacements, key=lambda item: item[0].lineno or 0,
                reverse=True):
            text = _replace_statement(text, node, line)
        call_line = replacements[-1][0].lineno if replacements else 0
    if inserts:
        tree = _parse(text)
        if isinstance(tree, Refusal):
            return tree
        host = _assembly_name(tree) or host
        anchor = insert_after_line(
            text, spec.configuration, names, **_place_kwargs())
        anchor = _anchor_past_unreplaced(tree, host, spec, (), anchor)
        text, inserted_at = _insert_after(text, anchor, inserts)
        if not call_line:
            call_line = inserted_at
    bits = []
    if spec.suppressed is True:
        bits.append('suppressed')
    elif spec.suppressed is False:
        bits.append('unsuppressed')
    if spec.value is not None and spec.param:
        bits.append(spec.param)
    summary = (
        f'Configure mate {spec.mate} ({spec.configuration}'
        + (f', {", ".join(bits)}' if bits else '')
        + ')'
    )
    return SourceEdit(
        text=text,
        call_line=call_line or 1,
        summary=summary,
        base=original,
    )


def apply_mate_configuration_to_window(
    window, spec: MateConfigurationSpec,
) -> 'SourceEdit | Refusal':
    """One ``_replace_feature_source`` write, then rerun."""
    if not window_is_assembly(window):
        refused = Refusal(ASSEMBLY_ONLY)
        _show_window_error(window, refused)
        return refused
    source = current_source(window)
    assembly = current_assembly(window)
    edit = apply_mate_configuration(source, spec, assembly=assembly)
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


def bind_mate_configuration(window):
    """Zero-arg palette trigger. Imports the dialog only when fired."""

    def _run():
        from kenforma.ui.product_mate_configuration_dialog import (
            open_mate_configuration_dialog,
        )
        open_mate_configuration_dialog(window)
    return _run


def _place_kwargs() -> dict:
    return {
        'definition_attrs': MATE_PLACE_ATTRS,
        'override_attrs': MATE_OVERRIDE_ATTRS,
    }


def _anchor_past_unreplaced(tree, host, spec, drop, anchor: int) -> int:
    """Insert after later top-level clears / non-literal-param overrides.

    ``insert_after_line`` treats a top-level call with literal config and
    mate as replaceable, but ``_existing_calls`` only collects a
    ``set_mate_override`` whose param is a matching literal. A later
    ``clear_mate_override`` or ``set_mate_override(..., p, ...)`` would
    otherwise stay below the new line and silently win.
    """
    dropped = {id(node) for node in (drop or ())}
    last = int(anchor or 0)
    names = (spec.mate,)
    for node, call in _attr_calls(tree, host, MATE_OVERRIDE_ATTRS):
        if id(node) in dropped:
            continue
        if not _call_could_override(call, spec.configuration, names):
            continue
        last = max(last, node.end_lineno or node.lineno or 0)
    return last


def _assembly_unit_name(assembly, field: str, default: str) -> str:
    units = getattr(assembly, '_units', None) if assembly is not None else None
    unit = getattr(units, field, None) if units is not None else None
    if unit is None:
        return default
    try:
        text = f'{unit:~P}'.strip()
    except Exception:
        text = str(getattr(unit, 'name', '') or unit).strip()
    if field == 'angle':
        return angle_unit_label(text or default)
    return length_unit_label(text or default)


def _exception_message(exc) -> str:
    text = '' if exc is None else str(exc).strip()
    return text or UNCHANGED


def _show_window_error(window, refused: Refusal) -> None:
    bar = getattr(window, '_statusbar', None)
    show = getattr(bar, 'show_error', None)
    if callable(show):
        show(str(refused))


def _const_str(node) -> Optional[str]:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    return None


def _call_config_mate_param(call) -> tuple[Optional[str], Optional[str], Optional[str]]:
    config = None
    mate = None
    param = None
    if call.args:
        if len(call.args) >= 1:
            config = _const_str(call.args[0])
        if len(call.args) >= 2:
            mate = _const_str(call.args[1])
        if len(call.args) >= 3:
            param = _const_str(call.args[2])
    for kw in call.keywords:
        if kw.arg in ('name',) and config is None:
            config = _const_str(kw.value)
        elif kw.arg == 'mate' and mate is None:
            mate = _const_str(kw.value)
        elif kw.arg == 'param' and param is None:
            param = _const_str(kw.value)
    return config, mate, param


def _existing_calls(
    tree, host: str, configuration: str, mate: str, param: Optional[str],
) -> dict:
    found = {SET_SUPPRESS: [], SET_OVERRIDE: []}
    wanted_param = resolve_mate_param_key(param) if param else None
    for attr in (SET_SUPPRESS, SET_OVERRIDE):
        for node, call in _attr_calls(tree, host, {attr}):
            got_config, got_mate, got_param = _call_config_mate_param(call)
            if got_config != configuration or got_mate != mate:
                continue
            if attr == SET_OVERRIDE:
                if wanted_param is None:
                    continue
                stored = resolve_mate_param_key(got_param) if got_param else None
                if stored != wanted_param:
                    continue
            found[attr].append(node)
    return found


def _replace_statement(source: str, node, new_line: str) -> str:
    lines = source.split('\n')
    start = (node.lineno or 1) - 1
    end = node.end_lineno or node.lineno or 1
    indent = ''
    if 0 <= start < len(lines):
        raw = lines[start]
        indent = raw[:len(raw) - len(raw.lstrip())]
    out = lines[:start] + [indent + new_line] + lines[end:]
    text = '\n'.join(out)
    if source.endswith('\n') and not text.endswith('\n'):
        text += '\n'
    return text


def _insert_after(
    source: str, lineno: int, statements: list[str],
) -> tuple[str, int]:
    lines = source.split('\n')
    idx = max(0, int(lineno or 0))
    if idx > len(lines):
        idx = len(lines)
    block = list(statements)
    if idx > 0 and idx <= len(lines) and lines[idx - 1].strip():
        block = [''] + block
    if idx < len(lines) and lines[idx].strip():
        block = block + ['']
    out = lines[:idx] + block + lines[idx:]
    text = '\n'.join(out)
    if source.endswith('\n') and not text.endswith('\n'):
        text += '\n'
    call_line = idx + 1 + (1 if block and block[0] == '' else 0)
    return text, call_line


__all__ = (
    'ASSEMBLY_ONLY',
    'BAD_ANGLE',
    'BAD_LENGTH',
    'BAD_RADIUS',
    'CTX_MATE_CONFIGURATION',
    'GROUP_MATE_CONFIGURATION',
    'KEY_MATE_CONFIGURATION',
    'LATER_OVERRIDE',
    'MATE_CONFIGURATION_KEYWORDS',
    'MATE_PLACE_ATTRS',
    'MateConfigurationSpec',
    'NEED_CONFIGURATION',
    'NEED_LITERAL_ADD',
    'NEED_MATE',
    'NO_PARAMETER',
    'SUPPRESSED_CHOICES',
    'SUPPRESSED_KEEP',
    'SUPPRESSED_NO',
    'SUPPRESSED_YES',
    'TITLE_MATE_CONFIGURATION',
    'UNCHANGED',
    'angle_unit_label',
    'apply_mate_configuration',
    'apply_mate_configuration_to_window',
    'assembly_angle_unit',
    'assembly_length_unit',
    'bad_angle_message',
    'bad_length_message',
    'bad_radius_message',
    'bind_mate_configuration',
    'current_assembly',
    'current_source',
    'default_mate_selection',
    'echoed_numeric_text',
    'emit_mate_configuration_calls',
    'emit_mate_override_call',
    'emit_mate_suppress_call',
    'find_named_mate',
    'length_unit_label',
    'list_configuration_names',
    'list_named_mates',
    'mate_configuration_command_enabled',
    'mate_configuration_disabled_reason',
    'mate_kind_name',
    'no_parameter_message',
    'param_for_mate',
    'parse_value_text',
    'preflight_mate_configuration',
    'radius_is_positive',
    'should_clear_stale_value',
    'validate_mate_configuration_input',
    'value_unit_label',
    'wrap_code_tokens',
)
