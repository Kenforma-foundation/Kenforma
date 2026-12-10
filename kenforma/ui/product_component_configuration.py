"""
kenforma.ui.product_component_configuration
===========================================
Ctrl+K Configure Component… — source adapter. No Qt.

Authors ``Assembly.set_component_configuration`` and/or
``Assembly.set_configuration_suppressed`` for one instance in one
assembly configuration through the existing
``_replace_feature_source`` / ``run_after_edit`` seams. Preflight is a
``copy.deepcopy`` of the last-run Assembly plus the real API calls.
"""

from __future__ import annotations

import ast
import copy
import re
from dataclasses import dataclass
from typing import Optional

from kenforma.assembly.configuration import (
    COMPONENT_PART_CONFIG_UNKNOWN,
    INSTANCE_UNKNOWN,
)
from kenforma.part.configuration import DEFAULT_CONFIGURATION_NAME
from kenforma.ui.configuration_emit import (
    LATER_OVERRIDE,
    NEED_LITERAL_ADD,
    _assembly_name,
    _attr_calls,
    _require_single_host,
    insert_after_line,
    later_override_conflict,
    relocate_early_overrides,
    top_level_insert_after,
)
from kenforma.ui.hole_emit import replacement_span
from kenforma.ui.picking import Refusal
from kenforma.ui.product_extrude_conditions import (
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
from kenforma.ui.source_undo import apply_replace_spans


KEY_COMPONENT_CONFIGURATION = 'component_configuration'
TITLE_COMPONENT_CONFIGURATION = 'Configure Component…'
COMPONENT_CONFIGURATION_KEYWORDS = (
    'component configuration',
    'configure component',
    'instance configuration',
    'suppress instance',
    'configuration',
)
GROUP_COMPONENT_CONFIGURATION = 'Assembly'
CTX_ASSEMBLY = 'assembly'

KEEP = '(keep)'
SUPPRESSED_LABEL = 'Suppressed'
NOT_SUPPRESSED_LABEL = 'Not suppressed'
_ZWSP = '\u200b'
_CODE_TOKEN = re.compile(r'[A-Za-z_][A-Za-z0-9_.]*\([^)]*\)')

COMPONENT_ATTR = 'set_component_configuration'
SUPPRESS_ATTR = 'set_configuration_suppressed'

ASSEMBLY_ONLY = (
    'Configure Component works on an assembly. '
    'Open an assembly document first.'
)
NEED_CONFIGURATION = (
    'Add a configuration first: right-click in the Configurations '
    'dock and choose Add….'
)
NEED_INSTANCE = 'Insert a part first, then configure it.'
UNSAVED_ASSEMBLY = 'Save the assembly first, then configure a component.'
INSTANCE_NOT_FOUND = (
    'No instance is named {name!r}. Pick one from the list.'
)
NOTHING_TO_WRITE = (
    'Pick a part configuration or choose Thin or Suppressed, then press OK.'
)
UNCHANGED = (
    'The configuration was not changed: {error}. The edit was rolled back. '
    'Close this dialog, then reopen Configure Component…'
)
NOT_WRITTEN = (
    'The configuration was not changed: {error}. Nothing was written. '
    'Close this dialog, then reopen Configure Component…'
)
NEED_LITERAL_ADD_REOPEN = (
    'Move add_configuration({name!r}) out of the helper function to the '
    'top level of the script, then reopen Configure Component…'
)
LATER_OVERRIDE_REOPEN = (
    'A later configuration override for {name!r} in {config!r} is not a '
    'top-level literal. Move it to top level, or delete it in the script, '
    'then reopen Configure Component…'
)
PART_CONFIG_UNKNOWN = (
    "{instance}'s part has no configuration named {name}. "
    'Pick one from the list.'
)
_DELETE_IT_THEN = ', or delete it, then'
_DELETE_IT_IN_SCRIPT_THEN = ', or delete it in the script, then'
_REOPEN_CONFIGURE_COMPONENT = 'then reopen Configure Component…'


@dataclass(frozen=True)
class ComponentConfigurationSpec:
    """Validated Configure Component form. ``None`` fields mean keep."""

    configuration: str
    instance: str
    part_configuration: Optional[str] = None
    suppressed: Optional[bool] = None


def window_assembly(window):
    """The last-run Assembly on ``window``, or ``None``."""
    result = getattr(window, '_mate_result', None)
    return getattr(result, 'assembly', None)


def list_configuration_names(assembly) -> list[str]:
    """Assembly configuration names, Default first when the table is empty."""
    if assembly is None:
        return []
    names = getattr(assembly, 'configurations', None) or ()
    return [str(name) for name in names]


def list_instance_names(assembly) -> list[str]:
    """Inserted instance names, in insert order."""
    if assembly is None:
        return []
    names = []
    for row in getattr(assembly, 'instances', ()) or ():
        name = getattr(row, 'name', None)
        if name:
            names.append(str(name))
    return names


def list_part_configuration_names(assembly, instance_name: str) -> list[str]:
    """Part configuration names on ``instance_name``, or empty."""
    inst = _instance_named(assembly, instance_name)
    part = getattr(inst, 'part', None) if inst is not None else None
    names = getattr(part, 'configurations', None) or ()
    return [str(name) for name in names]


def active_configuration_name(assembly) -> str:
    """Live active configuration, or Default."""
    name = getattr(assembly, 'active_configuration', None) if assembly else None
    return str(name or DEFAULT_CONFIGURATION_NAME)


def component_configuration_disabled_reason(window) -> str:
    """Grey-row sentence. Empty when the command can run."""
    if window is None or not window_is_assembly(window):
        return ASSEMBLY_ONLY
    assembly = window_assembly(window)
    if not list_instance_names(assembly):
        if getattr(window, '_file_path', None) is None:
            return UNSAVED_ASSEMBLY
        return NEED_INSTANCE
    if not list_configuration_names(assembly):
        return NEED_CONFIGURATION
    return ''


def component_configuration_command_enabled(window) -> bool:
    return not component_configuration_disabled_reason(window)


def validate_component_configuration_input(
    *,
    configuration: str,
    instance: str,
    part_configuration: str = KEEP,
    suppressed: str = KEEP,
) -> tuple[Optional[ComponentConfigurationSpec], str]:
    """``(spec, error)``. Empty error when the form can write."""
    config = str(configuration or '').strip()
    inst = str(instance or '').strip()
    part = str(part_configuration or KEEP).strip() or KEEP
    flag = str(suppressed or KEEP).strip() or KEEP
    if not config:
        return None, NEED_CONFIGURATION
    if not inst:
        return None, NEED_INSTANCE
    part_name = None if part == KEEP else part
    suppressed_flag = _parse_suppressed_choice(flag)
    if part_name is None and suppressed_flag is None:
        return None, NOTHING_TO_WRITE
    if part_name == KEEP:
        return None, NOTHING_TO_WRITE
    return ComponentConfigurationSpec(
        configuration=config,
        instance=inst,
        part_configuration=part_name,
        suppressed=suppressed_flag,
    ), ''


def unchanged_message(error: str) -> str:
    text = (error or '').strip() or 'rebuild failed'
    return UNCHANGED.format(error=text)


def not_written_message(error: str) -> str:
    text = (error or '').strip() or 'rebuild failed'
    return NOT_WRITTEN.format(error=text)


def _reopen_remedy(reason: str) -> str:
    """Localise a shared emit refusal so it ends by reopening this command."""
    suffix = NEED_LITERAL_ADD[NEED_LITERAL_ADD.rfind('then '):]
    if not reason.endswith(suffix):
        return reason
    text = reason[:-len(suffix)] + _REOPEN_CONFIGURE_COMPONENT
    if _DELETE_IT_THEN in text:
        text = text.replace(_DELETE_IT_THEN, _DELETE_IT_IN_SCRIPT_THEN, 1)
    return text


def emit_component_configuration_calls(
    spec: ComponentConfigurationSpec,
    *,
    host: str = 'asm',
) -> list[str]:
    """One or two public API statements. ``(keep)`` is never a value."""
    lines = []
    part_cfg = spec.part_configuration
    if part_cfg is not None and part_cfg != KEEP:
        lines.append(
            f'{host}.{COMPONENT_ATTR}('
            f'{spec.configuration!r}, {spec.instance!r}, '
            f'{part_cfg!r})'
        )
    if spec.suppressed is not None:
        lines.append(
            f'{host}.{SUPPRESS_ATTR}('
            f'{spec.configuration!r}, {spec.instance!r}, '
            f'{spec.suppressed})'
        )
    return lines


def preflight_component_configuration(
    assembly, spec: ComponentConfigurationSpec,
) -> Optional[Refusal]:
    """Run the real API on a deepcopy. ``None`` when safe.

    Must not import ``kenforma.export`` or call FeatureEvaluator.
    """
    if assembly is None or spec is None:
        return Refusal(not_written_message('the last run has no assembly'))
    try:
        clone = copy.deepcopy(assembly)
        part_cfg = spec.part_configuration
        if part_cfg is not None and part_cfg != KEEP:
            clone.set_component_configuration(
                spec.configuration, spec.instance, part_cfg)
        if spec.suppressed is not None:
            clone.set_configuration_suppressed(
                spec.configuration, spec.instance, spec.suppressed)
    except Exception as exc:
        return _map_kernel_refusal(exc, spec, assembly)
    return None


def apply_component_configuration(
    source: str,
    spec: ComponentConfigurationSpec,
    *,
    assembly=None,
) -> 'SourceEdit | Refusal':
    """Insert or replace the two public calls for ``spec``."""
    if spec.part_configuration == KEEP:
        spec = ComponentConfigurationSpec(
            configuration=spec.configuration,
            instance=spec.instance,
            part_configuration=None,
            suppressed=spec.suppressed,
        )
    if spec.part_configuration is None and spec.suppressed is None:
        return Refusal(NOTHING_TO_WRITE)
    pre = preflight_component_configuration(assembly, spec) if (
        assembly is not None) else None
    if isinstance(pre, Refusal):
        return pre
    tree = _parse(source)
    if isinstance(tree, Refusal):
        return tree
    checked = _require_single_host(tree)
    if isinstance(checked, Refusal):
        return Refusal(ASSEMBLY_ONLY)
    host, kind = checked
    if kind != 'assembly' or not _assembly_name(tree) or not host:
        return Refusal(ASSEMBLY_ONLY)
    names = (spec.instance,)
    reason = top_level_insert_after(source, spec.configuration, names)
    if reason:
        return Refusal(_reopen_remedy(reason))
    reason = later_override_conflict(source, spec.configuration, names)
    if reason:
        return Refusal(_reopen_remedy(reason))
    wanted = emit_component_configuration_calls(spec, host=host)
    if not wanted:
        return Refusal(NOTHING_TO_WRITE)
    existing = _existing_calls(tree, host, spec.configuration, spec.instance)
    wanted_comp = None
    wanted_supp = None
    for line in wanted:
        if f'.{COMPONENT_ATTR}(' in line:
            wanted_comp = line
        elif f'.{SUPPRESS_ATTR}(' in line:
            wanted_supp = line
    replacements = []
    inserts = []
    if wanted_comp:
        node = existing.get(COMPONENT_ATTR)
        if node is not None:
            replacements.append((node, wanted_comp))
        else:
            inserts.append(wanted_comp)
    if wanted_supp:
        node = existing.get(SUPPRESS_ATTR)
        if node is not None:
            replacements.append((node, wanted_supp))
        else:
            inserts.append(wanted_supp)
    text = source
    drop = [node for node, _line in replacements]
    anchor = insert_after_line(text, spec.configuration, names)
    text, relocated = relocate_early_overrides(text, drop, anchor)
    if relocated:
        inserts = list(wanted)
        replacements = []
        call_line = 0
    else:
        for node, line in sorted(
                replacements, key=lambda item: item[0].lineno or 0,
                reverse=True):
            text = _replace_statement(text, node, line)
        call_line = replacements[-1][0].lineno if replacements else 0
    if inserts:
        tree = _parse(text)
        if isinstance(tree, Refusal):
            return tree
        anchor = insert_after_line(text, spec.configuration, names)
        text, inserted_at = _insert_after(text, anchor, inserts)
        if not call_line:
            call_line = inserted_at
    return SourceEdit(
        text=text,
        call_line=call_line or 1,
        summary=f'Configured {spec.instance} in {spec.configuration}',
        base=source,
    )


def apply_component_configuration_to_window(
    window, spec: ComponentConfigurationSpec,
) -> 'SourceEdit | Refusal':
    """One ``_replace_feature_source`` write, then rerun."""
    if not window_is_assembly(window):
        refused = Refusal(ASSEMBLY_ONLY)
        _show_window_error(window, refused)
        return refused
    source = current_source(window)
    assembly = window_assembly(window)
    edit = apply_component_configuration(source, spec, assembly=assembly)
    if isinstance(edit, Refusal):
        _show_window_error(window, edit)
        return edit
    prior_dirty = bool(getattr(window, '_dirty', False))
    replace_fn = getattr(window, '_replace_feature_source', None)
    wrote = False
    if callable(replace_fn):
        ok = replace_fn(edit.text, label=edit.summary)
        if not ok:
            refused = Refusal(not_written_message(
                'the editor rejected the write'))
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
        refused = Refusal(unchanged_message(outcome.message))
        _show_window_error(window, refused)
        return refused
    go = getattr(getattr(window, '_editor', None), 'go_to_line', None)
    if callable(go) and edit.call_line:
        go(edit.call_line)
    return edit


def bind_component_configuration(window):
    """Zero-arg palette trigger. Imports the dialog only when fired."""

    def _run():
        from kenforma.ui.product_component_configuration_dialog import (
            open_component_configuration_dialog,
        )
        open_component_configuration_dialog(window)
    return _run


def wrap_code_tokens(text: str) -> str:
    """Insert a wrap opportunity after '(' and '.' in a code token."""
    if not text:
        return text

    def _break(match):
        token = match.group(0)
        return token.replace('.', '.' + _ZWSP).replace('(', '(' + _ZWSP)

    return _CODE_TOKEN.sub(_break, text)


def _parse_suppressed_choice(flag: str) -> Optional[bool]:
    if flag == KEEP:
        return None
    if flag == SUPPRESSED_LABEL:
        return True
    if flag == NOT_SUPPRESSED_LABEL:
        return False
    return None


def _instance_named(assembly, instance_name: str):
    if assembly is None or not instance_name:
        return None
    getter = getattr(assembly, 'get_instance', None)
    if callable(getter):
        try:
            return getter(instance_name)
        except Exception:
            pass
    for row in getattr(assembly, 'instances', ()) or ():
        if getattr(row, 'name', None) == instance_name:
            return row
    return None


def _map_kernel_refusal(exc, spec: ComponentConfigurationSpec, assembly=None) -> Refusal:
    text = '' if exc is None else str(exc).strip()
    if not text:
        return Refusal(not_written_message(
            'the configuration call failed without a message'))
    if spec.part_configuration is not None:
        kernel_part = COMPONENT_PART_CONFIG_UNKNOWN.format(
            instance=spec.instance, name=spec.part_configuration)
        if text == kernel_part:
            return Refusal(PART_CONFIG_UNKNOWN.format(
                instance=spec.instance, name=spec.part_configuration))
    kernel_inst = INSTANCE_UNKNOWN.format(name=spec.instance)
    if text == kernel_inst:
        if list_instance_names(assembly):
            return Refusal(INSTANCE_NOT_FOUND.format(name=spec.instance))
        return Refusal(NEED_INSTANCE)
    return Refusal(not_written_message(text))


def _const_str(node) -> Optional[str]:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    return None


def _call_pair(call) -> Optional[tuple[str, str]]:
    """``(configuration, instance)`` from a top-level API call."""
    config = None
    instance = None
    if call.args:
        if len(call.args) >= 1:
            config = _const_str(call.args[0])
        if len(call.args) >= 2:
            instance = _const_str(call.args[1])
    for kw in call.keywords:
        if kw.arg in ('name',) and config is None:
            config = _const_str(kw.value)
        elif kw.arg == 'instance' and instance is None:
            instance = _const_str(kw.value)
    if not config or not instance:
        return None
    return config, instance


def _existing_calls(tree, host: str, configuration: str, instance: str) -> dict:
    found = {}
    for attr in (COMPONENT_ATTR, SUPPRESS_ATTR):
        for node, call in _attr_calls(tree, host, {attr}):
            pair = _call_pair(call)
            if pair == (configuration, instance):
                found[attr] = node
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


def _show_window_error(window, refused: Refusal) -> None:
    bar = getattr(window, '_statusbar', None)
    show = getattr(bar, 'show_error', None)
    if callable(show):
        show(str(refused))


__all__ = (
    'ASSEMBLY_ONLY',
    'COMPONENT_ATTR',
    'COMPONENT_CONFIGURATION_KEYWORDS',
    'CTX_ASSEMBLY',
    'ComponentConfigurationSpec',
    'GROUP_COMPONENT_CONFIGURATION',
    'INSTANCE_NOT_FOUND',
    'KEEP',
    'KEY_COMPONENT_CONFIGURATION',
    'LATER_OVERRIDE',
    'NEED_CONFIGURATION',
    'NEED_INSTANCE',
    'NEED_LITERAL_ADD',
    'NOTHING_TO_WRITE',
    'NOT_SUPPRESSED_LABEL',
    'PART_CONFIG_UNKNOWN',
    'SUPPRESS_ATTR',
    'SUPPRESSED_LABEL',
    'TITLE_COMPONENT_CONFIGURATION',
    'UNCHANGED',
    'NOT_WRITTEN',
    'NEED_LITERAL_ADD_REOPEN',
    'LATER_OVERRIDE_REOPEN',
    'UNSAVED_ASSEMBLY',
    'active_configuration_name',
    'wrap_code_tokens',
    'apply_component_configuration',
    'apply_component_configuration_to_window',
    'bind_component_configuration',
    'component_configuration_command_enabled',
    'component_configuration_disabled_reason',
    'emit_component_configuration_calls',
    'list_configuration_names',
    'list_instance_names',
    'list_part_configuration_names',
    'not_written_message',
    'preflight_component_configuration',
    'unchanged_message',
    'validate_component_configuration_input',
    'window_assembly',
)
